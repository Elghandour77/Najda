"""Dispatch: pick the fastest available units, pre-alert a hospital, wait for a human 'go'."""
from __future__ import annotations

import math

from .. import roads
from ..models import Dispatch, IncidentState, Metrics, UnitAssignment, UnitType
from . import Ctx

UNIT_AR = {UnitType.ambulance: "إسعاف", UnitType.fire_truck: "مطافي"}


def _target(ctx: Ctx, inc: IncidentState) -> str:
    return ctx.sim.incident_node or roads.nearest_node(ctx.sim.G, inc.lat, inc.lon)


def plan(ctx: Ctx, inc: IncidentState) -> Dispatch:
    sim, G, cfg = ctx.sim, ctx.sim.G, ctx.cfg
    target = _target(ctx, inc)
    chosen: list[UnitAssignment] = []
    for utype, count in inc.triage.required_units.items():
        options = []
        for v in sim.vehicles.values():
            if v.kind != utype.value or v.state != "idle":
                continue
            path = roads.route(G, v.route[-1], target, emergency=True, corridor=True,
                               corridor_factor=cfg.corridor_factor)
            if not path:
                continue
            eta = roads.route_time_s(G, path, emergency=True, corridor=True, corridor_factor=cfg.corridor_factor)
            options.append((eta, v, path))
        options.sort(key=lambda o: o[0])
        for eta, v, path in options[:count]:
            chosen.append(UnitAssignment(unit_id=v.id, unit_type=utype, station=v.station or "",
                                         eta_s=round(eta, 1), route=roads.route_coords(G, path)))

    hospital, best = None, math.inf
    for name, node in sim.places.get("hospitals", {}).items():
        p = roads.route(G, target, node, emergency=True, corridor=True)
        if p:
            t = roads.route_time_s(G, p, emergency=True, corridor=True)
            if t < best:
                hospital, best = name, t
    return Dispatch(units=chosen, hospital=hospital)


async def propose(ctx: Ctx, inc: IncidentState) -> Dispatch:
    d = plan(ctx, inc)
    parts = [f"{UNIT_AR[u.unit_type]} {u.unit_id} من {u.station} (توصل في {u.eta_s/60:.1f} دقيقة)" for u in d.units]
    fallback = "الخطة: " + "، ".join(parts) + (f". والمستشفى الأقرب {d.hospital}." if d.hospital else ".") + \
               " مستني موافقة المشغّل."
    text = await ctx.llm.narrate("dispatch", {"units": [u.model_dump(exclude={"route"}) for u in d.units],
                                              "hospital": d.hospital}, fallback)
    await ctx.think("dispatch", text, level="action",
                    data={"units": [u.model_dump() for u in d.units], "hospital": d.hospital,
                          "needs_approval": True})
    return d


def execute(ctx: Ctx, inc: IncidentState) -> None:
    """Send the units. Called by the orchestrator only after approval."""
    target = _target(ctx, inc)
    for u in inc.dispatch.units:
        start = ctx.sim.vehicles[u.unit_id].route[-1]
        path = roads.route(ctx.sim.G, start, target, emergency=True, corridor=True,
                           corridor_factor=ctx.cfg.corridor_factor)
        if path:
            ctx.sim.dispatch_unit(u.unit_id, path)
            u.route = roads.route_coords(ctx.sim.G, path)


def compute_metrics(ctx: Ctx, inc: IncidentState, detect_to_dispatch_s: float) -> Metrics | None:
    """Simulation comparison for the first ambulance. Clearly an estimate from the traffic model."""
    G, cfg = ctx.sim.G, ctx.cfg
    amb = next((u for u in inc.dispatch.units if u.unit_type == UnitType.ambulance), None) or \
        (inc.dispatch.units[0] if inc.dispatch.units else None)
    if not amb:
        return None
    path = ctx.sim.vehicles[amb.unit_id].route
    base = roads.route_time_s(G, path, emergency=True, corridor=False)
    najda = roads.route_time_s(G, path, emergency=True, corridor=True, corridor_factor=cfg.corridor_factor)
    return Metrics(baseline_report_delay_s=cfg.baseline_report_delay_s,
                   najda_detect_to_dispatch_s=round(detect_to_dispatch_s, 1),
                   baseline_travel_s=round(base, 1), najda_travel_s=round(najda, 1),
                   baseline_total_s=round(cfg.baseline_report_delay_s + base, 1),
                   najda_total_s=round(detect_to_dispatch_s + najda, 1))
