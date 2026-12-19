"""NAJDA API + WebSocket server.

    uvicorn najda.server:app --host 0.0.0.0 --port 8000

WebSocket  /ws?role=dashboard                  all events (sim.tick 5 Hz, thoughts, incident, alerts)
           /ws?role=vehicle&vehicle_id=phone-1  only alerts for that car (the driver app)
REST       see docs/CONTRACT.md
"""
from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pathlib import Path
from pydantic import BaseModel

from . import roads
from .config import load
from .models import DetectionIn
from .live import LiveIncidentIn, LiveRegistry, Position
from .orchestrator import Orchestrator
from .sim import Simulation

log = logging.getLogger("najda.server")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")


class Hub:
    def __init__(self):
        self.dashboards: set[WebSocket] = set()
        self.vehicles: dict[str, set[WebSocket]] = {}

    async def _send(self, ws: WebSocket, msg: dict) -> bool:
        try:
            await ws.send_text(json.dumps(msg, ensure_ascii=False))
            return True
        except Exception:
            return False

    async def publish(self, msg: dict) -> None:
        dead = [ws for ws in list(self.dashboards) if not await self._send(ws, msg)]
        for ws in dead:
            self.dashboards.discard(ws)

    async def to_vehicle(self, vehicle_id: str, msg: dict) -> None:
        for ws in list(self.vehicles.get(vehicle_id, ())):
            if not await self._send(ws, msg):
                self.vehicles[vehicle_id].discard(ws)


class World:
    """Everything that is reset together."""

    def __init__(self, hub: Hub):
        self.cfg = load()
        self.hub = hub
        self.commander_mode = "auto"         # "scripted" switches the model off (e.g. to save quota while filming the controllers)
        self.build()

    def build(self):
        self.sim = Simulation(roads.get_graph(self.cfg.graph_path), self.cfg)
        self.orch = Orchestrator(self.sim, self.hub, self.cfg, live_wind=self.cfg.live_wind)
        self.orch.llm.forced_off = self.commander_mode == "scripted"
        self.orch.background_events = True
        self.speed = 1.0


hub = Hub()
world = World(hub)
live = LiveRegistry()


async def sim_loop():
    dt = 1.0 / world.cfg.tick_hz
    since_tick, since_bcast = 0.0, 0.0
    while True:
        await asyncio.sleep(dt)
        try:   # one bad frame must never stop the simulation for the rest of the demo
            step = dt * world.speed
            world.sim.step(step)
            since_tick += step
            since_bcast += dt
            if since_tick >= 1.0:
                since_tick = 0.0
                try:
                    await world.orch.tick()
                except Exception:
                    log.exception("tick failed")
            if since_bcast >= 1.0 / world.cfg.broadcast_hz:
                since_bcast = 0.0
                zone = (world.orch.incident.triage.hazard_zone
                        if world.orch.incident and world.orch.incident.triage else None)
                for vid in [k for k, socks in hub.vehicles.items() if socks]:
                    nav = world.sim.nav_state(vid, zone)
                    if nav:
                        await hub.to_vehicle(vid, {"type": "nav", **nav})
                await hub.publish({"type": "sim.tick", "t": round(world.sim.t, 1),
                                   "network_down": world.orch.network_down,
                                   "vehicles": world.sim.snapshot()})
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("sim loop iteration failed, continuing")


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(sim_loop())
    yield
    task.cancel()


app = FastAPI(title="NAJDA", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _run(coro):
    """Agent pipelines may call the LLM; never block the HTTP response on them."""
    def done(f: asyncio.Task):
        if not f.cancelled() and f.exception():
            log.error("background task failed: %r", f.exception())
    asyncio.create_task(coro).add_done_callback(done)


# ----------------------------------------------------------------------- REST
from fastapi.staticfiles import StaticFiles  # noqa: E402
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")


@app.get("/driver")
def driver_page():
    """The driver 'app': open http://<laptop-ip>:8000/driver on any phone on the same Wi-Fi."""
    return FileResponse(Path(__file__).parent / "static" / "driver.html")


@app.get("/showcase")
def showcase_page():
    """Agent-by-agent scenes for the demo video: /showcase?scene=detect|verify|triage|dispatch|corridor|evac|orchestrator"""
    return FileResponse(Path(__file__).parent / "static" / "showcase.html")


@app.get("/cairo")
def cairo_page():
    """Public driver app on the real map: search, best route, and routes that avoid live incidents."""
    return FileResponse(Path(__file__).parent / "static" / "cairo.html")


# ------------------------------------------------------------- live (real map)
@app.get("/api/live/incidents")
def live_incidents():
    return [i.model_dump(mode="json") for i in live.incidents.values()]


@app.post("/api/live/incidents")
async def live_add(p: LiveIncidentIn):
    inc = live.add(p)
    await hub.publish({"type": "live.incident", "incident": inc.model_dump(mode="json")})
    return inc.model_dump(mode="json")


@app.delete("/api/live/incidents")
async def live_clear():
    live.clear()
    await hub.publish({"type": "live.cleared"})
    return {"ok": True}


@app.post("/api/live/position")
def live_position(p: Position):
    live.report(p)
    return {"ok": True}


@app.get("/api/live/positions")
def live_positions():
    return [p.model_dump(mode="json") for p in live.active_positions()]


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    from fastapi import Response
    return Response(status_code=204)


@app.get("/api/health")
def health():
    llm = world.orch.llm
    return {"ok": True, "commander": "llm" if llm.online else "scripted", "model": llm.label,
            "llm_calls": llm.calls, "llm_error": llm.last_error, "graph": world.sim.G.graph.get("name"),
            "telegram": world.orch.telegram.enabled, "telegram_error": world.orch.telegram.last_error}


@app.get("/api/map")
def map_data():
    """Static layers for the dashboard: roads, stations, hospitals, exits, cameras."""
    G = world.sim.G
    edges, seen = [], set()
    for u, v, d in G.edges(data=True):
        if (v, u) in seen:
            continue
        seen.add((u, v))
        edges.append({"coords": roads.route_coords(G, [u, v]), "name": d.get("name", ""),
                      "closed": d.get("closed", False)})
    places = world.sim.places

    def pt(node, name, kind):
        n = G.nodes[node]
        return {"name": name, "kind": kind, "lon": n["x"], "lat": n["y"]}
    pois = [pt(s["node"], name, "station") for name, s in places["stations"].items()]
    pois += [pt(n, name, "hospital") for name, n in places["hospitals"].items()]
    pois += [pt(n, name, "exit") for name, n in places["exits"].items()]
    sc = places["scenario"]
    pois.append(pt(sc["incident_node"], sc["camera_id"], "camera"))
    return {"edges": edges, "pois": pois, "center": [world.sim.proj.lon0, world.sim.proj.lat0],
            "real_roads": bool(G.graph.get("real")), "graph": G.graph.get("name"),
            "assumptions": {"baseline_report_delay_s": world.cfg.baseline_report_delay_s,
                            "congestion_factor": world.cfg.congestion_factor,
                            "corridor_factor": world.cfg.corridor_factor}}


@app.get("/api/state")
def state():
    o = world.orch
    return {"t": world.sim.t, "network_down": o.network_down,
            "incident": o.incident.model_dump(mode="json") if o.incident else None,
            "thoughts": [t.model_dump(mode="json") for t in o.thoughts[-200:]],
            "alerts": [a.model_dump(mode="json") for a in o.alerts[-200:]]}


@app.post("/api/scenario/trigger")
async def trigger():
    _run(world.orch.on_detection(world.orch.scripted_detection()))
    return {"ok": True}


@app.post("/api/detections")
async def detections(det: DetectionIn):
    """Called by vision/run_camera.py when YOLO sees fire/smoke/crash."""
    _run(world.orch.on_detection(det))
    return {"ok": True}


@app.post("/api/operator/approve")
async def approve():
    await world.orch.approve()
    return {"ok": True}


class LatLon(BaseModel):
    lat: float
    lon: float


@app.post("/api/operator/close_road")
async def close_road(p: LatLon):
    await world.orch.close_road(p.lat, p.lon)
    return {"ok": True}


class Flag(BaseModel):
    down: bool


@app.post("/api/operator/network")
async def network(f: Flag):
    await world.orch.set_network(f.down)
    return {"ok": True}


class Speed(BaseModel):
    speed: float


class Mode(BaseModel):
    mode: str


@app.post("/api/commander/mode")
def commander_mode(m: Mode):
    world.commander_mode = "scripted" if m.mode == "scripted" else "auto"
    world.orch.llm.forced_off = world.commander_mode == "scripted"
    return {"mode": world.commander_mode, "model": world.orch.llm.label}


@app.post("/api/sim/speed")
def speed(s: Speed):
    world.speed = max(0.25, min(s.speed, 8.0))
    return {"speed": world.speed}


@app.post("/api/reset")
async def reset():
    world.orch.shutdown()          # a pipeline still running from the last take must not leak into the new one
    world.build()
    await hub.publish({"type": "reset"})
    return {"ok": True}



# ------------------------------------------------------------------ hardware (ESP32 SMS alerter)
# firmware/najda_sms_alert polls GET /api/hardware/alert and texts a list of opted-in numbers
# through an SMS gateway app on a phone, then reports back with POST /api/hardware/sms_alert_sent.
# Both need the header X-Najda-Token = NAJDA_HW_TOKEN from .env; without that token set they are off.
# The board only gets an incident id after a human approved the dispatch (or NAJDA_AUTO_APPROVE),
# never for a raw detection or a false alarm, and only once per incident, even if the board restarts.
import hmac  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402

from fastapi import Header, HTTPException  # noqa: E402
from fastapi.responses import PlainTextResponse  # noqa: E402
from pydantic import Field  # noqa: E402

from .models import IncidentStatus  # noqa: E402

_HW_SMS_DONE: set[str] = set()          # incidents the board already texted (survives a board restart)
_INCIDENT_ID = re.compile(r"^INC-[A-Z0-9]{1,12}$")


def _hw_auth(token: str | None) -> None:
    want = os.getenv("NAJDA_HW_TOKEN", "")
    if len(want) < 16:
        raise HTTPException(503, "hardware endpoints are off: set NAJDA_HW_TOKEN (16+ characters) in .env")
    if not token or not hmac.compare_digest(token.encode(), want.encode()):
        raise HTTPException(401, "bad hardware token")


@app.get("/api/hardware/alert", response_class=PlainTextResponse)
def hardware_alert(x_najda_token: str | None = Header(default=None)):
    """Plain text for the board: the incident id to text about, or an empty body for nothing to do."""
    _hw_auth(x_najda_token)
    inc = world.orch.incident
    if not inc or inc.status not in (IncidentStatus.dispatched, IncidentStatus.on_scene):
        return ""
    return "" if inc.incident_id in _HW_SMS_DONE else inc.incident_id


class HardwareSmsEvent(BaseModel):
    incident_id: str = Field(default="", max_length=20)
    sent: int = Field(default=0, ge=0, le=100)
    total: int = Field(default=0, ge=0, le=100)
    manual: bool = False                  # the BOOT-button test on the board


@app.post("/api/hardware/sms_alert_sent")
async def hardware_sms_alert_sent(ev: HardwareSmsEvent, x_najda_token: str | None = Header(default=None)):
    _hw_auth(x_najda_token)
    if ev.sent > ev.total:
        raise HTTPException(422, "sent > total")
    if ev.manual:
        text = f"تجربة يدوية من البوردة: اتبعتت رسالة SMS لـ {ev.sent} من {ev.total} رقم."
    else:
        inc = world.orch.incident
        if not _INCIDENT_ID.match(ev.incident_id) or not inc or inc.incident_id != ev.incident_id:
            raise HTTPException(409, "not the current incident")
        _HW_SMS_DONE.add(ev.incident_id)
        text = f"اتبعت تنبيه SMS للناس اللي في المنطقة: وصل لـ {ev.sent} من {ev.total} رقم."
    await world.orch.think(agent="hardware", text_ar=text, level="action" if ev.sent else "warn",
                           kind="event", data={"sent": ev.sent, "total": ev.total, "manual": ev.manual})
    return {"ok": True}


class HardwareRfEvent(BaseModel):
    level: str = Field(pattern="^(safe|caution|danger)$")
    vehicle: str = Field(default="ambulance", pattern="^(ambulance|fire)$")
    id: int = Field(default=0, ge=0, le=255)
    dist: int = Field(default=0, ge=0, le=2000)


@app.post("/api/hardware/rf_alert")
async def hardware_rf_alert(ev: HardwareRfEvent, x_najda_token: str | None = Header(default=None)):
    """The Bluetooth car unit (rf/tools/laptop_car_unit.py) reports when its in-car warning changes."""
    _hw_auth(x_najda_token)
    v = ("إسعاف" if ev.vehicle == "ambulance" else "مطافي") + f" {ev.id}"
    if ev.level == "danger":
        text, lvl = f"عربية في الطريق سمعت إشارة {v} بالبلوتوث على بعد حوالي {ev.dist} متر: «وسّع يمين حالاً».", "warn"
    elif ev.level == "caution":
        text, lvl = f"عربية في الطريق التقطت إشارة {v} بالبلوتوث (حوالي {ev.dist} متر): «انتبه، إسعاف جاي وراك».", "info"
    else:
        text, lvl = f"{v} عدّت، والإنذار اللي في العربية اتشال.", "info"
    await world.orch.think(agent="rf", text_ar=text, level=lvl, kind="event",
                           data={"level": ev.level, "vehicle": ev.vehicle, "id": ev.id, "dist": ev.dist})
    return {"ok": True}

# ------------------------------------------------------------------ WebSocket
@app.websocket("/ws")
async def ws(websocket: WebSocket, role: str = "dashboard", vehicle_id: str | None = None):
    await websocket.accept()
    if role == "vehicle" and vehicle_id:
        hub.vehicles.setdefault(vehicle_id, set()).add(websocket)
        await websocket.send_text(json.dumps({"type": "hello", "vehicle_id": vehicle_id}))
    else:
        hub.dashboards.add(websocket)
        await websocket.send_text(json.dumps({"type": "hello", "state": state()}, ensure_ascii=False))
    try:
        while True:
            raw = await websocket.receive_text()       # optional commands over the socket
            try:
                msg = json.loads(raw)
                kind = msg.get("type")
                if kind == "operator.approve":
                    await world.orch.approve()
                elif kind == "operator.close_road":
                    await world.orch.close_road(float(msg["lat"]), float(msg["lon"]))
                elif kind == "operator.network":
                    await world.orch.set_network(bool(msg.get("down")))
                elif kind == "scenario.trigger":
                    _run(world.orch.on_detection(world.orch.scripted_detection()))
            except Exception:                          # a bad command must not drop the socket
                log.exception("bad websocket command ignored")
    except WebSocketDisconnect:
        pass
    finally:
        hub.dashboards.discard(websocket)
        if vehicle_id:
            hub.vehicles.get(vehicle_id, set()).discard(websocket)
