"""The orchestrator: one brain that owns the incident and decides which agent runs when.

Decision pipeline (LangGraph):   verify ──confirmed?──> triage ──> plan_dispatch ──> (wait for human)
                                    └── false alarm ──> END
Live loop (every sim second):    corridor + evacuation agents, arrivals, re-planning on road closures.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Protocol, TypedDict

from langgraph.graph import END, StateGraph

from . import roads
from .agents import Ctx, corridor, detection, dispatch, evacuation, triage
from .arabic import count_cars
from .config import Config
from .llm import LLM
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


class PipelineState(TypedDict):
    incident: IncidentState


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
        self._node: str | None = None
        self._pipeline = self._build_pipeline()
        self._lock = asyncio.Lock()
        self._dead = False          # set on reset: this orchestrator must stop talking to the dashboard

    # ------------------------------------------------------------- plumbing
    def shutdown(self):
        self._dead = True

    async def think(self, agent: str, text_ar: str, level: str = "info", data: dict | None = None):
        if self._dead:
            return
        data = dict(data or {})
        data.setdefault("sim_t", round(self.sim.t, 1))
        t = AgentThought(agent=agent, text_ar=text_ar, level=level, data=data)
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

    @property
    def network_down(self) -> bool:
        return self.ctx.network_down

    # ------------------------------------------------------------- pipeline
    def _build_pipeline(self):
        ctx = self.ctx

        async def verify_node(s: PipelineState):
            inc = s["incident"]
            inc.verdict = await detection.verify(ctx, inc)
            inc.status = IncidentStatus.verified if inc.verdict.confirmed else IncidentStatus.false_alarm
            if inc.verdict.confirmed:                     # the simulated world now has a fire + a queue
                inc.lat, inc.lon = self.sim.trigger_incident(self._node)
            await self.push_incident()
            return {"incident": inc}

        async def triage_node(s: PipelineState):
            inc = s["incident"]
            inc.triage = await triage.triage(ctx, inc, live_wind=self.live_wind)
            inc.status = IncidentStatus.triaged
            await self.push_incident()
            return {"incident": inc}

        async def plan_node(s: PipelineState):
            inc = s["incident"]
            inc.dispatch = await dispatch.propose(ctx, inc)
            inc.status = IncidentStatus.awaiting_approval
            await self.push_incident()
            return {"incident": inc}

        g = StateGraph(PipelineState)
        g.add_node("verify", verify_node)
        g.add_node("triage", triage_node)
        g.add_node("plan_dispatch", plan_node)
        g.set_entry_point("verify")
        g.add_conditional_edges("verify", lambda s: "triage" if s["incident"].verdict.confirmed else END,
                                {"triage": "triage", END: END})
        g.add_edge("triage", "plan_dispatch")
        g.add_edge("plan_dispatch", END)
        return g.compile()

    # --------------------------------------------------------------- inputs
    async def on_detection(self, det: DetectionIn) -> IncidentState | None:
        async with self._lock:
            if self.incident and self.incident.status not in (IncidentStatus.false_alarm,):
                await self.think("orchestrator", f"إشارة تانية من {det.camera_id} لنفس الحادثة، متابعين.")
                return self.incident
            self._node = roads.nearest_node(self.sim.G, det.lat, det.lon, exclude_prefix=("st_", "hosp_"))
            n = self.sim.G.nodes[self._node]
            self.incident = IncidentState(lat=n["y"], lon=n["x"], camera_id=det.camera_id, detection=det)
            self._created_sim_t = self.sim.t
            await self.think("orchestrator", f"فتحت بلاغ {self.incident.incident_id}. بشغّل الوكلاء.", level="action")
            await self.push_incident()
        try:
            result = await self._pipeline.ainvoke({"incident": self.incident})
        except Exception:
            # Never leave a half-built incident behind: it would block every later trigger until reset.
            log.exception("pipeline failed")
            if not self._dead:
                self.incident = None
                await self.bus.publish({"type": "incident.update", "incident": None})
                await self.think("orchestrator", "حصلت مشكلة في تشغيل الوكلاء. جرّب تشغيل السيناريو تاني.", level="warn")
            return None
        if self._dead:
            return None
        self.incident = result["incident"]
        if self.incident.status == IncidentStatus.awaiting_approval and self.cfg.auto_approve:
            await self.approve(by="auto")
        return self.incident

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
        dispatch.execute(self.ctx, inc)
        inc.dispatch.approved = True
        inc.dispatch.approved_at = self.sim.t
        inc.status = IncidentStatus.dispatched
        inc.metrics = dispatch.compute_metrics(self.ctx, inc, self.sim.t - self._created_sim_t)
        who = "المشغّل وافق" if by == "operator" else "موافقة تلقائية (وضع التجربة)"
        await self.think("operator", f"{who}. الوحدات اتحركت.", level="action")
        if inc.dispatch.hospital:
            await self.think("dispatch", f"بعت تنبيه مسبق لـ {inc.dispatch.hospital}: حالات حروق وإصابات جاية.",
                             level="action")
        await self.push_incident()

    async def close_road(self, lat: float, lon: float):
        u, v = roads.nearest_edge(self.sim.G, lat, lon, self.sim.proj)
        self.sim.close_edge(u, v)
        coords = roads.route_coords(self.sim.G, [u, v])
        if self.incident:
            self.incident.closed_roads.append(coords)
        await self.think("operator", f"طريق اتقفل ({self.sim.G[u][v].get('name', '')}).", level="warn",
                         data={"edge": coords})
        await self.replan()

    async def set_network(self, down: bool):
        self.ctx.network_down = down
        await self.think("orchestrator", "الشبكة وقعت. التحذيرات هتوصل بالبلوتوث من الإسعاف نفسه."
                         if down else "الشبكة رجعت.", level="warn")

    async def replan(self):
        inc = self.incident
        if not inc or inc.status not in (IncidentStatus.dispatched, IncidentStatus.on_scene):
            return
        G, changed = self.sim.G, []
        for u in inc.dispatch.units:
            v = self.sim.vehicles[u.unit_id]
            if v.state != "responding":
                continue
            nxt = self.sim.next_node(v)
            path = roads.route(G, nxt, v.route[-1], emergency=True, corridor=True,
                               corridor_factor=self.cfg.corridor_factor)
            if path and path != self.sim.remaining_route(v):
                old_eta = u.eta_s
                self.sim.reroute(v.id, path)
                u.route = roads.route_coords(G, v.route[v.seg:])
                u.eta_s = round(roads.route_time_s(G, path, emergency=True, corridor=True,
                                                   corridor_factor=self.cfg.corridor_factor), 1)
                changed.append((u.unit_id, old_eta, u.eta_s))
        n_evac = await evacuation.replan(self.ctx, inc)
        if not changed and n_evac:
            await self.think("orchestrator", f"طريق الوحدات زي ما هو. عدّلت طريق {count_cars(n_evac)} من اللي بيخرجوا.")
        if changed:
            txt = "، ".join(f"{uid} على طريق تاني (الوصول {new/60:.1f} دقيقة)" for uid, _, new in changed)
            await self.think("orchestrator", f"أعدت التخطيط: {txt}" + (f"، و{count_cars(n_evac)} من اللي بيخرجوا اتعدّل طريقهم." if n_evac else "."),
                             level="action")
        await self.push_incident()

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
            await self.think("orchestrator", f"{u.unit_id} وصلت موقع الحادثة.", level="action")
        if arrived:
            await self.push_incident()

    def reset_state(self):
        self.incident = None
        self.thoughts.clear()
        self.alerts.clear()
        self.ctx.network_down = False
