"""The Incident Commander: NAJDA's one LLM agent.

It wakes up on events (camera alert, operator approval, road closed, network down), reasons about the
incident, and acts only through tools (tools.py). The loop is a LangGraph graph:

        ┌─────────┐  tool calls   ┌───────┐
  event │  agent  │ ────────────> │ tools │
  ────> │ (LLM)   │ <──────────── │       │
        └─────────┘    results    └───────┘
             │ no more tool calls (or step limit)
             v
            END

It keeps one conversation per incident, so it remembers what it decided earlier.
Without a model key (or when the model fails) the same loop runs a scripted policy that calls the same
tools in a fixed order. The dashboard always says which one is running.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, TypedDict

from langgraph.graph import END, StateGraph

from .llm import Reply
from .models import HazardType
from .tools import SPECS, Toolbox, for_model

if TYPE_CHECKING:
    from .orchestrator import Orchestrator

log = logging.getLogger("najda.commander")

SYSTEM = """You are the Incident Commander of NAJDA, an emergency-response system for roads in Greater Cairo, Egypt.
You run one incident at a time. You act ONLY through the tools you are given; you never invent facts or numbers.

Priorities, in order:
1. Never dispatch on an unverified alert: call verify_frame first. If it is not confirmed, call dismiss_alert.
2. For a confirmed incident: get the hazard rule and the wind, draw the hazard zone, rank the units the rule
   requires and the hospitals, then call propose_dispatch. A human operator approves every dispatch; you cannot move units.
3. After approval: pre-alert the chosen hospital.
4. When the world changes (road closed, network down), use replan_routes or get_status and explain what changes.
The corridor and evacuation controllers run by themselves every second once units are approved; you do not drive them.

Style: before calling tools, write ONE short line in Egyptian Arabic (at most 18 words) saying what you are about to do and why.
Use only numbers that tools returned. Call independent tools in the same step. When the event is handled, stop calling
tools and write one short Egyptian-Arabic line that sums up the situation."""


class TurnState(TypedDict):
    messages: list[dict]
    start: int          # index of this event's first message
    steps: int
    reply: Reply | None


class Commander:
    def __init__(self, o: "Orchestrator"):
        self.o = o
        self.tools = Toolbox(o)
        self.messages: list[dict] = []
        self.graph = self._build()

    @property
    def mode(self) -> str:
        return "llm" if self.o.llm.online else "scripted"

    # ------------------------------------------------------------------ graph
    def _build(self):
        async def agent(s: TurnState):
            reply = await self.o.llm.chat(SYSTEM, s["messages"], SPECS) if self.o.llm.online else None
            source = "llm"
            if reply is None:
                reply, source = scripted_policy(s["messages"][s["start"]:], self.o), "scripted"
            msg = {"role": "assistant", "text": reply.text, "tool_calls": reply.tool_calls, "raw": reply.raw}
            if reply.text:
                await self.o.think("commander", reply.text, level="action" if reply.tool_calls else "info",
                                   data={"mode": source, "model": self.o.llm.label if source == "llm" else "scripted policy"})
            return {"messages": s["messages"] + [msg], "steps": s["steps"] + 1, "reply": reply}

        async def tools(s: TurnState):
            out = []
            for call in s["reply"].tool_calls:
                await self.o.think("commander", call["name"] + _args(call["args"]), kind="tool_call",
                                   data={"tool": call["name"], "args": call["args"]})
                res, line, ok = await self.tools.run(call["name"], call["args"])
                await self.o.think("tool", line, kind="tool_result", level="info" if ok else "warn",
                                   data={"tool": call["name"], "ok": ok, "result": res})
                out.append({"role": "tool", "id": call["id"], "name": call["name"], "content": for_model(res)})
            return {"messages": s["messages"] + out}

        def route(s: TurnState):
            if s["reply"] and s["reply"].tool_calls and s["steps"] < self.o.cfg.commander_max_steps:
                return "tools"
            return END

        g = StateGraph(TurnState)
        g.add_node("agent", agent)
        g.add_node("tools", tools)
        g.set_entry_point("agent")
        g.add_conditional_edges("agent", route, {"tools": "tools", END: END})
        g.add_edge("tools", "agent")
        return g.compile()

    # ------------------------------------------------------------------ events
    async def handle(self, event: str):
        start = len(self.messages)
        msgs = self.messages + [{"role": "user", "content": event}]
        s = await self.graph.ainvoke({"messages": msgs, "start": start, "steps": 0, "reply": None},
                                     {"recursion_limit": 4 * self.o.cfg.commander_max_steps + 4})
        self.messages = s["messages"]
        r = s["reply"]
        if r and r.tool_calls:        # step limit hit while the model still wanted tools: close the turn cleanly
            self.messages.append({"role": "user", "content": "Step limit reached for this event. Stop and summarise."})
            await self.o.think("system", "الـ Commander وصل للحد الأقصى من الخطوات للحدث ده.", level="warn")


def _args(a: dict) -> str:
    if not a:
        return "()"
    parts = []
    for k, v in a.items():
        if k.endswith("_ar"):
            continue                              # free text is shown in the tool's result line instead
        v = ",".join(map(str, v)) if isinstance(v, list) else str(v)
        parts.append(f"{k}=\u2068{v[:40]}\u2069")   # isolate Arabic values inside the LTR call line
    return "(" + ", ".join(parts) + ")"


# ---------------------------------------------------------------------- scripted policy
def scripted_policy(turn: list[dict], o: "Orchestrator") -> Reply:
    """The fallback when no model is available: the same tools in a fixed, safe order.
    `turn` holds this event's messages so far; the next step depends on which tools already answered."""
    import json
    event = turn[0]["content"] if turn else ""
    done: dict[str, dict] = {}
    for m in turn:
        if m["role"] == "tool":
            try:
                done[m["name"]] = json.loads(m["content"])
            except Exception:
                done[m["name"]] = {}

    def call(name, **args):
        return {"id": f"s_{name}_{len(done)}_{len(args)}", "name": name, "args": args}

    if event.startswith("EVENT camera_alert"):
        if "verify_frame" not in done:
            return Reply("هتأكد من الكادر الأول قبل ما أحرّك أي حد.", [call("verify_frame")])
        v = done["verify_frame"]
        if not v.get("confirmed"):
            if "dismiss_alert" not in done:
                return Reply("الكادر مش مأكد حادثة. هقفل التنبيه ومش هحرك وحدات.",
                             [call("dismiss_alert", reason_ar="الموديل مأكدش وجود نار أو تصادم")])
            return Reply("التنبيه اتقفل كإنذار كاذب.", [])
        ht = v.get("hazard_type", HazardType.unknown.value)
        if "get_hazard_rule" not in done:
            return Reply("الحادثة مؤكدة. بجيب قاعدة الخطر والريح عشان أحدد المنطقة.",
                         [call("get_hazard_rule", hazard_type=ht), call("get_wind")])
        if "set_hazard_zone" not in done:
            return Reply("برسم منطقة الخطر من القاعدة والريح.", [call("set_hazard_zone", hazard_type=ht)])
        need = done["get_hazard_rule"].get("required_units", {})
        if "rank_units" not in done:
            calls = [call("rank_units", unit_type=u) for u in need] + [call("rank_hospitals")]
            for i, c in enumerate(calls):
                c["id"] += f"_{i}"
            return Reply("بدوّر على أسرع وحدات فاضية وأقرب مستشفى.", calls)
        if "propose_dispatch" not in done:
            ids = []
            for m in turn:
                if m["role"] == "tool" and m["name"] == "rank_units":
                    r = json.loads(m["content"])
                    ids += [u["unit_id"] for u in r.get("options", [])[:need.get(r.get("unit_type"), 0)]]
            hs = done.get("rank_hospitals", {}).get("hospitals", [])
            return Reply("ببعت الخطة للمشغّل يوافق عليها.",
                         [call("propose_dispatch", unit_ids=ids, hospital=hs[0]["hospital"] if hs else "",
                               reason_ar="أسرع الوحدات المتاحة حسب القاعدة.")])
        return Reply("الخطة عند المشغّل. مستني موافقته.", [])

    if event.startswith("EVENT dispatch_approved"):
        if "notify_hospital" not in done and o.incident and o.incident.dispatch and o.incident.dispatch.hospital:
            return Reply("الوحدات اتحركت. هنبّه المستشفى.",
                         [call("notify_hospital", hospital=o.incident.dispatch.hospital,
                               message_ar="حالات حروق وإصابات جاية من حادثة على الدائري.")])
        return Reply("الوحدات في الطريق والممر شغال.", [])

    if event.startswith("EVENT road_closed"):
        if "replan_routes" not in done:
            return Reply("طريق اتقفل. بعيد حساب طرق الوحدات واللي بيخرجوا.", [call("replan_routes")])
        return Reply("الطرق اتحدّثت.", [])

    if event.startswith("EVENT network"):
        if "get_status" not in done:
            return Reply("حالة الشبكة اتغيرت. بشوف الوضع.", [call("get_status")])
        down = done["get_status"].get("network_down")
        return Reply("الشبكة واقعة: تحذيرات الممر بتوصل بالـ BLE من الوحدة للعربيات القريبة بس." if down
                     else "الشبكة رجعت.", [])

    return Reply("", [])
