import asyncio

from najda import roads
from najda.config import Config
from najda.models import DetectionIn, IncidentStatus, YoloBox
from najda.orchestrator import MemoryBus, Orchestrator
from najda.runner import close_on_route, run_headless
from najda.sim import Simulation


def test_full_scenario_reaches_scene_and_warns_phones():
    orch, bus = asyncio.run(run_headless(180))
    inc = orch.incident
    assert inc.status == IncidentStatus.on_scene
    assert inc.metrics.najda_total_s < inc.metrics.baseline_total_s
    kinds = {m["alert"]["kind"] for m in bus.vehicle_msgs.get("phone-1", [])}
    assert "yield_right" in kinds and "evacuate" in kinds
    agents = {t.agent for t in orch.thoughts}
    assert {"detection", "verify", "triage", "dispatch", "corridor", "evacuation"} <= agents


def test_waits_for_human_approval():
    cfg = Config()
    cfg.auto_approve = False
    sim = Simulation(roads.build_synthetic(), cfg)
    orch = Orchestrator(sim, MemoryBus(), cfg)
    asyncio.run(orch.on_detection(orch.scripted_detection()))
    assert orch.incident.status == IncidentStatus.awaiting_approval
    assert all(sim.vehicles[u.unit_id].state == "idle" for u in orch.incident.dispatch.units)
    asyncio.run(orch.approve())
    assert orch.incident.status == IncidentStatus.dispatched
    assert all(sim.vehicles[u.unit_id].state == "responding" for u in orch.incident.dispatch.units)


def test_false_alarm_stops_pipeline():
    cfg = Config()
    sim = Simulation(roads.build_synthetic(), cfg)
    orch = Orchestrator(sim, MemoryBus(), cfg)
    n = sim.G.nodes["m24"]
    det = DetectionIn(camera_id="CAM-X", lat=n["y"], lon=n["x"], boxes=[YoloBox(label="car", conf=0.9)])
    asyncio.run(orch.on_detection(det))
    assert orch.incident.status == IncidentStatus.false_alarm
    assert orch.incident.dispatch is None and sim.incident_node is None


def test_road_closure_reroutes_unit():
    closed = {}

    async def act(o):
        await close_on_route(o)
        closed["edges"] = list(o.incident.closed_roads)

    orch, _ = asyncio.run(run_headless(150, actions={40.0: act}))
    assert closed["edges"]
    assert any("أعدت التخطيط" in t.text_ar or "طريق الوحدات" in t.text_ar for t in orch.thoughts)
    assert orch.incident.status == IncidentStatus.on_scene


def test_network_down_uses_ble_only_near_unit():
    async def down(o):
        await o.set_network(True)

    orch, _ = asyncio.run(run_headless(120, actions={2.0: down}))
    assert orch.alerts, "expected BLE alerts"
    assert all(a.channel == "ble" and a.distance_m <= orch.cfg.ble_range_m for a in orch.alerts)
