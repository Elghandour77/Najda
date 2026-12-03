"""The Incident Commander's tools.

Every tool is ordinary, testable code. The commander (an LLM) decides WHICH tool to call, in WHAT order and
with WHICH arguments; the tool does the work and returns facts. Safety rules live here, not in the prompt:
  * the danger radius comes from the hazard rule table, the commander cannot pass a number;
  * propose_dispatch checks that the units exist, are idle and cover what the rule requires;
  * no tool moves a unit: dispatch happens only after the human operator approves.
Each tool returns (result for the model, one Arabic line for the dashboard).
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

from .arabic import count_cars
from .capabilities import dispatch as dsp
from .capabilities import hazard as hz
from .capabilities import verify as vf
from .models import Dispatch, HazardType, IncidentStatus, UnitAssignment, UnitType, Wind
from . import roads

if TYPE_CHECKING:
    from .orchestrator import Orchestrator

HAZARDS = [h.value for h in HazardType]
UNIT_AR = {"ambulance": "إسعاف", "fire_truck": "مطافي"}

SPECS: list[dict] = [
    {"name": "verify_frame",
     "description": "Check the camera's key frame with the vision model (falls back to a rule on the detector labels "
                    "when there is no frame or no model). Returns confirmed, hazard_type, confidence and which method was used.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "dismiss_alert",
     "description": "Close the alert as a false alarm. Nobody is dispatched and the operator is told why.",
     "parameters": {"type": "object", "properties": {"reason_ar": {"type": "string", "description": "short Egyptian-Arabic reason"}},
                    "required": ["reason_ar"]}},
    {"name": "get_hazard_rule",
     "description": "The written rule for a hazard type: severity, isolation distance, units required and the source document.",
     "parameters": {"type": "object", "properties": {"hazard_type": {"type": "string", "enum": HAZARDS}},
                    "required": ["hazard_type"]}},
    {"name": "get_wind",
     "description": "Current wind at the incident from Open-Meteo, or a stated default if the weather service is unreachable.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "set_hazard_zone",
     "description": "Draw the danger zone from the hazard rule and the latest wind reading, stretched downwind. "
                    "You cannot choose the radius. Starts warning cars that are about to drive into it once units are approved.",
     "parameters": {"type": "object", "properties": {"hazard_type": {"type": "string", "enum": HAZARDS}},
                    "required": ["hazard_type"]}},
    {"name": "rank_units",
     "description": "Idle units of one type, fastest first, with arrival time on the live road graph (traffic and closed roads included).",
     "parameters": {"type": "object", "properties": {"unit_type": {"type": "string", "enum": ["ambulance", "fire_truck"]}},
                    "required": ["unit_type"]}},
    {"name": "rank_hospitals",
     "description": "Hospitals ordered by travel time from the incident.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "propose_dispatch",
     "description": "Send a dispatch plan to the human operator. Units do NOT move until the operator approves. "
                    "The plan must cover the units the hazard rule requires.",
     "parameters": {"type": "object", "properties": {
         "unit_ids": {"type": "array", "items": {"type": "string"}},
         "hospital": {"type": "string"},
         "reason_ar": {"type": "string", "description": "one short Egyptian-Arabic sentence for the operator"}},
         "required": ["unit_ids", "hospital", "reason_ar"]}},
    {"name": "notify_hospital",
     "description": "Send a pre-arrival alert to a hospital (casualty type and expected arrival).",
     "parameters": {"type": "object", "properties": {"hospital": {"type": "string"},
                                                     "message_ar": {"type": "string"}},
                    "required": ["hospital", "message_ar"]}},
    {"name": "replan_routes",
     "description": "Recompute routes for every responding unit and every evacuating car on the current road graph.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "get_status",
     "description": "Current incident status: units and arrival times, cars warned, network state.",
     "parameters": {"type": "object", "properties": {}}},
]


class ToolError(Exception):
    """A rule was broken. The message goes back to the commander so it can correct itself."""


class Toolbox:
    def __init__(self, o: "Orchestrator"):
        self.o = o
        self.wind: Wind | None = None
        self.wind_source = "default"

    # ---------------------------------------------------------------- dispatcher
    async def run(self, name: str, args: dict) -> tuple[dict, str, bool]:
        fn = getattr(self, "t_" + name, None)
        if fn is None:
            return {"error": f"unknown tool {name}"}, f"أداة مش معروفة: {name}", False
        try:
            res, line = await fn(**(args or {}))
            return res, line, True
        except ToolError as e:
            return {"error": str(e)}, f"مرفوض: {e}", False
        except TypeError as e:
            return {"error": f"bad arguments: {e}"}, "مرفوض: arguments غلط", False

    @property
    def inc(self):
        return self.o.incident

    # ---------------------------------------------------------------- perception
    async def t_verify_frame(self):
        d = self.inc.detection
        verdict = await vf.vision_verdict(self.o.llm, d) if self.o.llm.online else None
        verdict = verdict or vf.rule_verdict(d)
        self.inc.verdict = verdict
        if verdict.confirmed:
            self.inc.status = IncidentStatus.verified
            self.inc.lat, self.inc.lon = self.o.sim.trigger_incident(self.o.incident_node)
        await self.o.push_incident()
        how = "موديل الرؤية" if verdict.source == "vision_model" else "قاعدة على تصنيفات YOLO"
        line = (f"مؤكد ({how}، ثقة {verdict.confidence:.0%}): {verdict.description_ar}" if verdict.confirmed
                else f"مش مؤكد ({how}): {verdict.description_ar}")
        return {"confirmed": verdict.confirmed, "hazard_type": verdict.hazard_type.value,
                "confidence": verdict.confidence, "description": verdict.description_ar,
                "method": verdict.source}, line

    async def t_dismiss_alert(self, reason_ar: str = ""):
        if self.inc.dispatch:
            raise ToolError("a dispatch plan already exists; a false alarm can only be closed before dispatch")
        self.inc.status = IncidentStatus.false_alarm
        await self.o.push_incident()
        return {"ok": True, "status": "false_alarm"}, f"اتقفل كإنذار كاذب: {reason_ar}"

    # ---------------------------------------------------------------- hazard
    async def t_get_hazard_rule(self, hazard_type: str):
        ht = _hazard(hazard_type)
        r = hz.HAZARD_RULES[ht]
        units = {u.value: n for u, n in r["units"].items()}
        txt = "، ".join(f"{n} {UNIT_AR[u]}" for u, n in units.items())
        return ({"hazard_type": ht.value, "severity": r["severity"], "isolation_radius_m": r["radius"],
                 "required_units": units, "source": r["source"]},
                f"القاعدة: خطورة {r['severity']}/5، عزل {int(r['radius'])} متر، محتاجين {txt}. المصدر: {r['source'].split(':')[0]}.")

    async def t_get_wind(self):
        w = await hz.fetch_wind(self.inc.lat, self.inc.lon) if self.o.live_wind else None
        self.wind, self.wind_source = (w, "open-meteo") if w else (Wind(), "default (weather service not used)")
        src = "Open-Meteo مباشر" if w else "قيمة افتراضية"
        return ({"from_deg": self.wind.from_deg, "speed_ms": self.wind.speed_ms, "source": self.wind_source},
                f"الريح جاية من {int(self.wind.from_deg)}° بسرعة {self.wind.speed_ms:.0f} م/ث ({src}).")

    async def t_set_hazard_zone(self, hazard_type: str):
        if not (self.inc.verdict and self.inc.verdict.confirmed):
            raise ToolError("verify the frame first; the zone is drawn only for a confirmed incident")
        ht = _hazard(hazard_type)
        wind = self.wind or Wind()
        t = hz.make_triage(self.o.sim.proj, self.inc.lat, self.inc.lon, ht, wind)
        t.reasoning_ar = f"نطاق عزل {int(t.isolation_radius_m)} متر ممدود مع الريح."
        self.inc.triage = t
        self.inc.status = IncidentStatus.triaged
        await self.o.push_incident()
        zone = self.o.sim.proj.polygon_from_ring(t.hazard_zone)
        inside = sum(1 for v in self.o.sim.vehicles.values() if v.kind == "car" and zone.contains(self.o.sim.xy(v)))
        return ({"isolation_radius_m": t.isolation_radius_m, "stretched_downwind": True,
                 "cars_inside_now": inside, "wind_source": self.wind_source},
                f"رسمت منطقة الخطر: {int(t.isolation_radius_m)} متر ممدودة مع الريح. جواها دلوقتي {count_cars(inside)}.")

    # ---------------------------------------------------------------- resources
    async def t_rank_units(self, unit_type: str):
        ut = UnitType(unit_type)
        opts = dsp.rank_units(self.o.sim, self.o.cfg, self.o.target_node(), ut)
        res = [{"unit_id": u["unit_id"], "station": u["station"], "eta_min": round(u["eta_s"] / 60, 1)} for u in opts]
        txt = "، ".join(f"{u['unit_id']} ({u['eta_min']} د)" for u in res[:3]) or "مفيش وحدات فاضية"
        return {"unit_type": ut.value, "options": res}, f"{UNIT_AR[ut.value]} متاحة الأسرع الأول: {txt}."

    async def t_rank_hospitals(self):
        opts = dsp.rank_hospitals(self.o.sim, self.o.target_node())
        res = [{"hospital": h["hospital"], "eta_min": round(h["eta_s"] / 60, 1)} for h in opts if h["hospital"]]
        return {"hospitals": res}, "المستشفيات: " + ("، ".join(f"{h['hospital']} ({h['eta_min']} د)" for h in res) or "مفيش")

    async def t_propose_dispatch(self, unit_ids: list[str], hospital: str = "", reason_ar: str = ""):
        inc, sim, cfg = self.inc, self.o.sim, self.o.cfg
        if not inc.triage:
            raise ToolError("set the hazard zone first")
        if inc.status in (IncidentStatus.dispatched, IncidentStatus.on_scene):
            raise ToolError("units are already dispatched")
        chosen, need = [], dict(inc.triage.required_units)
        for uid in dict.fromkeys(unit_ids):
            v = sim.vehicles.get(uid)
            if not v or v.kind not in ("ambulance", "fire_truck"):
                raise ToolError(f"{uid} is not a unit")
            if v.state != "idle":
                raise ToolError(f"{uid} is not available")
            ut = UnitType(v.kind)
            opt = next((u for u in dsp.rank_units(sim, cfg, self.o.target_node(), ut, limit=99) if u["unit_id"] == uid), None)
            if not opt:
                raise ToolError(f"{uid} has no route to the incident")
            chosen.append(UnitAssignment(unit_id=uid, unit_type=ut, station=opt["station"], eta_s=opt["eta_s"],
                                         route=roads.route_coords(sim.G, opt["path"])))
            need[ut] = need.get(ut, 0) - 1
        missing = {u.value: n for u, n in need.items() if n > 0}
        if missing:
            raise ToolError(f"the hazard rule requires more units: {missing}")
        names = [h["hospital"] for h in dsp.rank_hospitals(sim, self.o.target_node()) if h["hospital"]]
        if hospital and hospital not in names:
            raise ToolError(f"unknown hospital {hospital}; choose one of {names}")
        inc.dispatch = Dispatch(units=chosen, hospital=hospital or (names[0] if names else None))
        inc.status = IncidentStatus.awaiting_approval
        await self.o.push_incident()
        parts = "، ".join(f"{UNIT_AR[u.unit_type.value]} {u.unit_id} ({u.eta_s/60:.1f} د)" for u in chosen)
        return ({"status": "awaiting_operator_approval", "units": [u.unit_id for u in chosen],
                 "hospital": inc.dispatch.hospital},
                f"الخطة اتبعتت للمشغّل: {parts}، والمستشفى {inc.dispatch.hospital}. مستنية موافقة. {reason_ar}".strip())

    async def t_notify_hospital(self, hospital: str, message_ar: str = ""):
        if not self.inc.dispatch or not self.inc.dispatch.approved:
            raise ToolError("notify the hospital after the operator approves the dispatch")
        return {"sent": True, "hospital": hospital}, f"تنبيه مسبق لـ {hospital}: {message_ar}"

    async def t_replan_routes(self):
        changed, n_evac = await self.o.replan_routes()
        def m(x):
            return None if x == float("inf") else round(x / 60, 1)
        res = {"units_rerouted": [{"unit_id": u, "old_route_eta_min": m(a), "old_route_blocked": m(a) is None,
                                   "new_eta_min": m(b)} for u, a, b in changed], "evacuating_cars_rerouted": n_evac}
        if changed:
            line = "، ".join(f"{u} على طريق تاني (الوصول {b/60:.1f} د" +
                            ("، القديم اتقفل)" if m(a) is None else f" بدل {a/60:.1f})") for u, a, b in changed)
        else:
            line = "طريق الوحدات زي ما هو"
        return res, line + (f"، و{count_cars(n_evac)} بيخرجوا اتعدّل طريقهم." if n_evac else ".")

    async def t_get_status(self):
        inc, sim = self.inc, self.o.sim
        units = []
        for u in (inc.dispatch.units if inc.dispatch else []):
            v = sim.vehicles[u.unit_id]
            units.append({"unit_id": u.unit_id, "state": v.state, "arrived": u.arrived})
        res = {"status": inc.status.value, "units": units, "cars_told_to_yield": len(inc.corridor_notified),
               "cars_rerouted": len(inc.evacuated), "network_down": self.o.network_down,
               "alert_channel": "BLE beacon on each unit (about 80 m)" if self.o.network_down else "mobile network"}
        return res, (f"الحالة: {len(units)} وحدات، {count_cars(len(inc.corridor_notified))} فسحوا، "
                     f"{count_cars(len(inc.evacuated))} اتحولوا. القناة: {'BLE' if self.o.network_down else 'الشبكة'}.")


def _hazard(v: str) -> HazardType:
    if v not in HazardType._value2member_map_:
        raise ToolError(f"hazard_type must be one of {HAZARDS}")
    return HazardType(v)


def for_model(res: dict) -> str:
    return json.dumps(res, ensure_ascii=False, default=str)
