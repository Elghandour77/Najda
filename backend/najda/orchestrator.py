"""The orchestrator: owns the simulation clock, the incident and the human controls.

  events ──> Incident Commander (commander.py, one LLM agent with tools)
  every simulated second ──> corridor controller + evacuation controller (deterministic, no LLM)
  operator ──> approve dispatch / close a road / cut the network

The orchestrator itself makes no decisions about the incident. It turns things that happen into events for
the commander, executes the dispatch only after a human approves, and runs the two controllers.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Protocol

from . import corridor, evacuation, roads
from .capabilities import dispatch as dsp
from .commander import Commander
from .config import Config
from .ctx import Ctx
from .llm import LLM
from .notify import Telegram
from .models import (AgentThought, Alert, DetectionIn, HazardType, IncidentState, IncidentStatus, YoloBox)
from .sim import Simulation

log = logging.getLogger("najda.orchestrator")


class Bus(Protocol):
    async def publish(self, msg: dict) -> None: ...
    async def to_vehicle(self, vehicle_id: str, msg: dict) -> None: ...


class MemoryBus:
    """Collects everything; used by the CLI and the tests."""

    def __init__(self):
        self.messages: list[dict] = []
        self.vehicle_msgs: dict[str, list[dict]] = {}

    async def publish(self, msg: dict) -> None:
        self.messages.append(msg)

    async def to_vehicle(self, vehicle_id: str, msg: dict) -> None:
        self.vehicle_msgs.setdefault(vehicle_id, []).append(msg)


class Orchestrator:
    def __init__(self, sim: Simulation, bus: Bus, cfg: Config, llm: LLM | None = None, live_wind: bool = False):
        self.sim, self.bus, self.cfg = sim, bus, cfg
        self.llm = llm or LLM(cfg)
        self.live_wind = live_wind
        self.incident: IncidentState | None = None
        self.thoughts: list[AgentThought] = []
        self.alerts: list[Alert] = []
        self.ctx = Ctx(sim=sim, llm=self.llm, cfg=cfg, think=self.think, send_alert=self.deliver)
        self._created_sim_t = 0.0
        self.incident_node: str | None = None
        self.commander = Commander(self)
        self._lock = asyncio.Lock()
        self._turn = asyncio.Lock()        # one commander turn at a time (it keeps one conversation)
        self.background_events = False      # server: operator clicks return at once, the commander thinks after
        self._tasks: set[asyncio.Task] = set()
        self.telegram = Telegram.from_env()  # off unless TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set
        self._dead = False          # set on reset: this orchestrator must stop talking to the dashboard

    # ------------------------------------------------------------- plumbing
    def shutdown(self):
        self._dead = True

    async def think(self, agent: str, text_ar: str, level: str = "info", data: dict | None = None, kind: str = "say"):
        if self._dead:
            return
        data = dict(data or {})
        data.setdefault("sim_t", round(self.sim.t, 1))
        t = AgentThought(agent=agent, text_ar=text_ar, level=level, data=data, kind=kind)
        self.thoughts.append(t)
        await self.bus.publish({"type": "agent.thought", "thought": t.model_dump(mode="json")})

    async def deliver(self, alert: Alert):
        if self._dead:
            return
        self.alerts.append(alert)
        msg = {"type": "alert", "alert": alert.model_dump(mode="json")}
        await self.bus.publish(msg)                       # dashboard shows every alert
        await self.bus.to_vehicle(alert.vehicle_id, msg)  # the phone (if any) speaks it

    async def push_incident(self):
        if self.incident and not self._dead:
            await self.bus.publish({"type": "incident.update", "incident": self.incident.model_dump(mode="json")})
            self.telegram.on_incident(self.incident)

    @property
    def network_down(self) -> bool:
        return self.ctx.network_down

    def target_node(self) -> str:
        return self.sim.incident_node or self.incident_node or roads.nearest_node(self.sim.G, self.incident.lat, self.incident.lon)

    async def _event_soon(self, text: str):
        """Operator actions must not wait for the model: in the server the event is handled in the background."""
        if not self.background_events:
            await self._event(text)
            return
        t = asyncio.create_task(self._event(text))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def _event(self, text: str):
        """Hand an event to the commander. A failure never leaves a half-built incident behind."""
        try:
            async with self._turn:
                if self._dead:
                    return False
                await self.commander.handle(text)
        except Exception:
            log.exception("commander failed on %s", text[:40])
            if not self._dead:
                await self.think("system", "حصلت مشكلة في تشغيل الـ Commander. جرّب تاني.", level="warn")
            return False
        return True

    # --------------------------------------------------------------- inputs
    async def on_detection(self, det: DetectionIn) -> IncidentState | None:
        async with self._lock:
            best: dict[str, float] = {}
            for b in det.boxes:
                best[b.label] = max(b.conf, best.get(b.label, 0.0))
            labels = "، ".join(f"{k} {v:.0%}" for k, v in sorted(best.items(), key=lambda kv: -kv[1])) or "إشارة"
            if self.incident and self.incident.status != IncidentStatus.false_alarm:
                await self.think("detector", f"{det.camera_id}: {labels}. نفس الحادثة المفتوحة.", kind="event")
                return self.incident
            self.incident_node = roads.nearest_node(self.sim.G, det.lat, det.lon, exclude_prefix=("st_", "hosp_"))
            n = self.sim.G.nodes[self.incident_node]
            self.incident = IncidentState(lat=n["y"], lon=n["x"], camera_id=det.camera_id, detection=det)
            self.commander = Commander(self)          # one conversation per incident
            self._created_sim_t = self.sim.t
            await self.think("detector", f"YOLO على {det.camera_id}: {labels}. بصحّي الـ Commander.", kind="event",
                             data={"camera_id": det.camera_id, "boxes": [b.model_dump() for b in det.boxes]})
            await self.push_incident()
        boxes = ", ".join(f"{b.label} {b.conf:.2f}" for b in det.boxes) or "none"
        ok = await self._event(
            f"EVENT camera_alert: camera {det.camera_id} on {self._road_name()} reported [{boxes}]. "
            f"Key frame {'available' if det.frame_jpeg_b64 else 'not available'}. Incident {self.incident.incident_id}.")
        if self._dead:
            return None
        if not ok and self.incident and self.incident.status in (IncidentStatus.detected, IncidentStatus.verified,
                                                                 IncidentStatus.triaged):
            self.incident = None
            await self.bus.publish({"type": "incident.update", "incident": None})
            return None
        if self.incident.status == IncidentStatus.awaiting_approval and self.cfg.auto_approve:
            await self.approve(by="auto")
        return self.incident

    def _road_name(self) -> str:
        names = [d.get("name") for _, _, d in self.sim.G.edges(self.incident_node, data=True) if d.get("name")]
        return names[0] if names else "the ring road"

    def scripted_detection(self) -> DetectionIn:
        """The demo scenario: a fuel tanker on fire in front of camera CAM-RR-24."""
        sc = self.sim.places["scenario"]
        n = self.sim.G.nodes[sc["incident_node"]]
        return DetectionIn(camera_id=sc["camera_id"], lat=n["y"], lon=n["x"],
                           boxes=[YoloBox(label="fire", conf=0.91), YoloBox(label="smoke", conf=0.84),
                                  YoloBox(label="truck", conf=0.88)],
                           hint_hazard=HazardType.fuel_tanker_fire)

    async def approve(self, by: str = "operator"):
        inc = self.incident
        if not inc or inc.status != IncidentStatus.awaiting_approval:
            return
        dsp.execute(self.sim, self.cfg, inc, self.target_node())
        inc.dispatch.approved = True
        inc.dispatch.approved_at = self.sim.t
        inc.status = IncidentStatus.dispatched
        inc.metrics = dsp.compute_metrics(self.sim, self.cfg, inc, self.sim.t - self._created_sim_t)
        who = "المشغّل وافق على الخطة" if by == "operator" else "موافقة تلقائية (وضع الاختبار)"
        await self.think("operator", f"{who}. الوحدات اتحركت، والـ controllers بدأوا.", level="action", kind="event")
        await self.push_incident()
        await self._event_soon("EVENT dispatch_approved by the operator. Units are moving; the corridor and evacuation "
                          "controllers are now running.")

    async def close_road(self, lat: float, lon: float):
        u, v = roads.nearest_edge(self.sim.G, lat, lon, self.sim.proj)
        self.sim.close_edge(u, v)
        coords = roads.route_coords(self.sim.G, [u, v])
        if self.incident:
            self.incident.closed_roads.append(coords)
        name = self.sim.G[u][v].get("name", "") or "طريق"
        await self.think("operator", f"قفلت طريق ({name}).", level="warn", data={"edge": coords}, kind="event")
        if self.incident and self.incident.status in (IncidentStatus.dispatched, IncidentStatus.on_scene):
            await self._event_soon(f"EVENT road_closed: the operator closed a segment of {name}. Units may be affected.")

    async def set_network(self, down: bool):
        self.ctx.network_down = down
        await self.think("system", "شبكة الموبايل وقعت." if down else "شبكة الموبايل رجعت.", level="warn", kind="event")
        if self.incident and self.incident.status in (IncidentStatus.dispatched, IncidentStatus.on_scene):
            await self._event_soon("EVENT network_down: the mobile network is down in the area." if down
                              else "EVENT network_up: the mobile network is back.")

    async def replan_routes(self) -> tuple[list[tuple[str, float, float]], int]:
        """Used by the commander's replan_routes tool."""
        inc = self.incident
        if not inc or inc.status not in (IncidentStatus.dispatched, IncidentStatus.on_scene):
            return [], 0
        G, changed = self.sim.G, []
        for u in inc.dispatch.units:
            v = self.sim.vehicles[u.unit_id]
            if v.state != "responding":
                continue
            nxt = self.sim.next_node(v)
            path = roads.route(G, nxt, v.route[-1], emergency=True, corridor=True,
                               corridor_factor=self.cfg.corridor_factor)
            old_eta = roads.route_time_s(G, self.sim.remaining_route(v), emergency=True, corridor=True,
                                         corridor_factor=self.cfg.corridor_factor)
            if path and path != self.sim.remaining_route(v):
                self.sim.reroute(v.id, path)
                u.route = roads.route_coords(G, v.route[v.seg:])
                u.eta_s = round(roads.route_time_s(G, path, emergency=True, corridor=True,
                                                   corridor_factor=self.cfg.corridor_factor), 1)
                changed.append((u.unit_id, old_eta, u.eta_s))
        n_evac = await evacuation.replan(self.ctx, inc)
        await self.push_incident()
        return changed, n_evac

    # ------------------------------------------------------------- live loop
    async def tick(self):
        """Call once per simulated second."""
        inc = self.incident
        if not inc or inc.status not in (IncidentStatus.dispatched, IncidentStatus.on_scene):
            return
        await corridor.step(self.ctx, inc)
        await evacuation.step(self.ctx, inc)
        arrived = [u for u in inc.dispatch.units
                   if not u.arrived and self.sim.vehicles[u.unit_id].state == "on_scene"]
        for u in arrived:
            u.arrived = True
            if inc.status != IncidentStatus.on_scene:
                inc.status = IncidentStatus.on_scene
                if inc.metrics:
                    inc.metrics.actual_arrival_s = round(self.sim.t - self._created_sim_t, 1)
            await self.think("system", f"{u.unit_id} وصلت موقع الحادثة.", level="action", kind="event")
        if arrived:
            await self.push_incident()

    def reset_state(self):
        self.incident = None
        self.thoughts.clear()
        self.alerts.clear()
        self.ctx.network_down = False
