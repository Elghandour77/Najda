"""The commander with a fake model: the model chooses the tools, the tools enforce the rules."""
import asyncio

from najda import roads
from najda.config import Config
from najda.llm import Reply
from najda.models import IncidentStatus
from najda.orchestrator import MemoryBus, Orchestrator
from najda.sim import Simulation


class FakeLLM:
    """Replays a list of replies, one per model call, and records what it was shown."""
    online, configured, label, calls, last_error = True, True, "fake-model", 0, None

    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    async def chat(self, system, messages, tools):
        self.seen.append(list(messages))
        return self.replies.pop(0) if self.replies else Reply("خلصت.", [])

    async def vision_json(self, *a, **k):
        return None


def call(name, i, **args):
    return {"id": f"c{i}", "name": name, "args": args}


def make(replies):
    cfg = Config()
    cfg.llm_provider = "scripted"
    sim = Simulation(roads.build_synthetic(), cfg)
    orch = Orchestrator(sim, MemoryBus(), cfg, llm=FakeLLM(replies))
    return orch


def tool_results(orch):
    return [(t.data["tool"], t.data["ok"]) for t in orch.thoughts if t.kind == "tool_result"]


def test_model_cannot_dispatch_before_the_zone_and_must_cover_the_rule():
    orch = make([
        Reply("هبعت إسعاف على طول.", [call("propose_dispatch", 1, unit_ids=["AMB-06"], hospital="", reason_ar="x")]),
        Reply("هتأكد الأول.", [call("verify_frame", 2)]),
        Reply("منطقة الخطر.", [call("get_hazard_rule", 3, hazard_type="fuel_tanker_fire"),
                               call("set_hazard_zone", 4, hazard_type="fuel_tanker_fire")]),
        Reply("إسعاف واحدة تكفي.", [call("propose_dispatch", 5, unit_ids=["AMB-06"], hospital="", reason_ar="x")]),
        Reply("هزوّد حسب القاعدة.", [call("propose_dispatch", 6, unit_ids=["AMB-06", "AMB-03", "FIRE-05", "FIRE-01"],
                                         hospital="", reason_ar="x")]),
        Reply("الخطة عند المشغّل.", []),
    ])
    asyncio.run(orch.on_detection(orch.scripted_detection()))
    res = tool_results(orch)
    assert res[0] == ("propose_dispatch", False)          # refused: no verified incident / no zone yet
    assert ("propose_dispatch", False) in res[3:]           # refused: the rule needs 2 + 2
    assert res[-1] == ("propose_dispatch", True)
    assert orch.incident.status == IncidentStatus.awaiting_approval
    assert all(orch.sim.vehicles[u.unit_id].state == "idle" for u in orch.incident.dispatch.units)  # nothing moves yet
    # the model saw the refusal and its reason
    last_seen = orch.llm.seen[-1]
    assert any(m["role"] == "tool" and "requires more units" in m["content"] for m in last_seen)


def test_model_can_dismiss_a_false_alarm():
    orch = make([Reply("أتأكد.", [call("verify_frame", 1)]),
                 Reply("مش حادثة.", [call("dismiss_alert", 2, reason_ar="غروب شمس")]),
                 Reply("اتقفل.", [])])
    from najda.models import DetectionIn, YoloBox
    n = orch.sim.G.nodes["m24"]
    asyncio.run(orch.on_detection(DetectionIn(camera_id="CAM-X", lat=n["y"], lon=n["x"],
                                              boxes=[YoloBox(label="car", conf=0.9)])))
    assert orch.incident.status == IncidentStatus.false_alarm
    assert orch.sim.incident_node is None


def test_model_failure_mid_turn_falls_back_to_the_scripted_policy():
    class Flaky(FakeLLM):
        async def chat(self, *a):
            if self.replies:
                return self.replies.pop(0)
            self.online = False         # the model went away
            return None
    cfg = Config()
    sim = Simulation(roads.build_synthetic(), cfg)
    orch = Orchestrator(sim, MemoryBus(), cfg, llm=Flaky([Reply("أتأكد.", [call("verify_frame", 1)])]))
    asyncio.run(orch.on_detection(orch.scripted_detection()))
    assert orch.incident.status == IncidentStatus.awaiting_approval
    modes = {t.data.get("mode") for t in orch.thoughts if t.agent == "commander" and t.kind == "say"}
    assert modes == {"llm", "scripted"}


def test_openai_messages_keep_the_provider_message_verbatim():
    """Gemini needs its own fields (thought signatures) echoed back; we keep the raw assistant message."""
    from najda.llm import LLM
    import json
    sent = {}

    class Resp:
        status_code = 200

        def __init__(self, j):
            self._j = j

        def json(self):
            return self._j

    class Client:
        async def post(self, url, json=None, headers=None):
            sent["body"] = json
            return Resp({"choices": [{"message": {"role": "assistant", "content": "ok", "tool_calls": [
                {"id": "", "type": "function", "function": {"name": "get_wind", "arguments": "{}"},
                 "extra_content": {"google": {"thought_signature": "SIG"}}}]}}]})

    cfg = Config()
    llm = LLM(cfg)
    llm.kind, llm.base, llm.model, llm.key = "openai", "https://generativelanguage.googleapis.com/v1beta/openai", "m", "k"
    msgs = [{"role": "user", "content": "EVENT"},
            {"role": "assistant", "text": "", "tool_calls": [], "raw": {"role": "assistant", "content": None,
             "tool_calls": [{"id": "a", "type": "function", "function": {"name": "verify_frame", "arguments": "{}"},
                             "extra_content": {"google": {"thought_signature": "OLD"}}}]}},
            {"role": "tool", "id": "a", "name": "verify_frame", "content": "{}"}]
    r = asyncio.run(llm._openai(Client(), "sys", msgs, [{"name": "get_wind", "description": "", "parameters": {}}], 100))
    assert sent["body"]["messages"][2]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "OLD"
    assert sent["body"]["messages"][3] == {"role": "tool", "tool_call_id": "a", "content": "{}"}
    assert r.tool_calls[0]["name"] == "get_wind" and r.tool_calls[0]["id"]
    assert r.raw["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "SIG"
    assert sent["body"]["reasoning_effort"] == "low"


def test_rule_uses_the_strongest_box_per_label():
    from najda.capabilities.verify import rule_verdict
    from najda.models import DetectionIn, YoloBox
    d = DetectionIn(camera_id="C", lat=0, lon=0, boxes=[YoloBox(label="smoke", conf=0.69), YoloBox(label="truck", conf=0.58),
                                                        YoloBox(label="smoke", conf=0.09)])
    v = rule_verdict(d)
    assert v.confirmed and v.confidence == 0.69


def test_operator_click_does_not_wait_for_the_model():
    import time

    class Slow(FakeLLM):
        async def chat(self, *a):
            await asyncio.sleep(1.5)
            return Reply("تمام.", [])

    async def go():
        cfg = Config()
        sim = Simulation(roads.build_synthetic(), cfg)
        orch = Orchestrator(sim, MemoryBus(), cfg, llm=Slow([]))
        orch.llm.online = False                      # scripted planning, then a slow model for the approval event
        await orch.on_detection(orch.scripted_detection())
        orch.llm.online = True
        orch.background_events = True
        t0 = time.time()
        await orch.approve()
        took = time.time() - t0
        await asyncio.sleep(1.8)                     # the commander finishes in the background
        return took, orch
    took, orch = asyncio.run(go())
    assert took < 0.5
    assert orch.incident.status.value == "dispatched"
