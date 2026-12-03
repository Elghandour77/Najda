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
    assert {"detector", "commander", "tool", "corridor", "evacuation"} <= agents
    tools = [t.data["tool"] for t in orch.thoughts if t.kind == "tool_call"]
    assert tools.index("verify_frame") < tools.index("set_hazard_zone") < tools.index("propose_dispatch")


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
    assert any(t.kind == "tool_call" and t.data["tool"] == "replan_routes" for t in orch.thoughts)
    assert orch.incident.status == IncidentStatus.on_scene


def test_network_down_uses_ble_only_near_unit():
    async def down(o):
        await o.set_network(True)

    orch, _ = asyncio.run(run_headless(120, actions={2.0: down}))
    assert orch.alerts, "expected BLE alerts"
    assert all(a.channel == "ble" and a.distance_m <= orch.cfg.ble_range_m for a in orch.alerts)


def test_evacuation_takes_an_exit_ahead_and_stays_off_the_highway():
    orch, _ = asyncio.run(run_headless(90))
    v = orch.sim.vehicles["phone-1"]
    rest = v.route[v.seg:]
    ramp = [i for i, (a, b) in enumerate(zip(rest, rest[1:])) if a.startswith("m") and b.startswith("s")]
    assert ramp, "phone-1 should leave the main road through a ramp"
    exit_idx = int(rest[ramp[0]][1:])
    assert exit_idx > 10, "the exit must be ahead of where phone-1 started (m10), no U-turn"
    after = rest[ramp[0] + 1:]
    assert not any(n.startswith("m") for n in after), "after the ramp it stays on the service road"


def test_commander_failure_frees_the_incident(monkeypatch):
    from najda.tools import Toolbox

    async def boom(*a, **k):
        raise RuntimeError("tool crashed")
    monkeypatch.setattr(Toolbox, "t_set_hazard_zone", boom)
    cfg = Config()
    sim = Simulation(roads.build_synthetic(), cfg)
    orch = Orchestrator(sim, MemoryBus(), cfg)
    assert asyncio.run(orch.on_detection(orch.scripted_detection())) is None
    assert orch.incident is None                      # the next trigger is not blocked
    assert any("مشكلة" in t.text_ar for t in orch.thoughts)


def test_shutdown_silences_an_old_orchestrator():
    cfg = Config()
    bus = MemoryBus()
    orch = Orchestrator(Simulation(roads.build_synthetic(), cfg), bus, cfg)
    orch.shutdown()
    asyncio.run(orch.think("system", "x"))
    assert bus.messages == []
