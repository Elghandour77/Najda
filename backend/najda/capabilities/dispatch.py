"""Unit and hospital ranking, dispatch execution, simulation metrics."""
from __future__ import annotations

import math

from .. import roads
from ..models import IncidentState, Metrics, UnitType


def rank_units(sim, cfg, target: str, utype: UnitType, limit: int = 4) -> list[dict]:
    """Every idle unit of this type, fastest first, with its route on the live road graph."""
    G, out = sim.G, []
    for v in sim.vehicles.values():
        if v.kind != utype.value or v.state != "idle":
            continue
        path = roads.route(G, v.route[-1], target, emergency=True, corridor=True, corridor_factor=cfg.corridor_factor)
        if not path:
            continue
        eta = roads.route_time_s(G, path, emergency=True, corridor=True, corridor_factor=cfg.corridor_factor)
        out.append({"unit_id": v.id, "unit_type": utype.value, "station": v.station or "", "eta_s": round(eta, 1),
                    "path": path})
    out.sort(key=lambda o: o["eta_s"])
    return out[:limit]


def rank_hospitals(sim, target: str) -> list[dict]:
    out = []
    for name, node in sim.places.get("hospitals", {}).items():
        p = roads.route(sim.G, target, node, emergency=True, corridor=True)
        if p:
            out.append({"hospital": name, "eta_s": round(roads.route_time_s(sim.G, p, emergency=True, corridor=True), 1)})
    return sorted(out, key=lambda o: o["eta_s"]) or [{"hospital": None, "eta_s": math.inf}]


def execute(sim, cfg, inc: IncidentState, target: str) -> None:
    """Send the approved units. Only the orchestrator calls this, and only after a human approves."""
    for u in inc.dispatch.units:
        start = sim.vehicles[u.unit_id].route[-1]
        path = roads.route(sim.G, start, target, emergency=True, corridor=True, corridor_factor=cfg.corridor_factor)
        if path:
            sim.dispatch_unit(u.unit_id, path)
            u.route = roads.route_coords(sim.G, path)


def compute_metrics(sim, cfg, inc: IncidentState, detect_to_dispatch_s: float) -> Metrics | None:
    """Simulation comparison for the first ambulance. An estimate from the traffic model, labelled as such."""
    amb = next((u for u in inc.dispatch.units if u.unit_type == UnitType.ambulance), None) or \
        (inc.dispatch.units[0] if inc.dispatch.units else None)
    if not amb:
        return None
    path = sim.vehicles[amb.unit_id].route
    base = roads.route_time_s(sim.G, path, emergency=True, corridor=False)
    najda = roads.route_time_s(sim.G, path, emergency=True, corridor=True, corridor_factor=cfg.corridor_factor)
    return Metrics(baseline_report_delay_s=cfg.baseline_report_delay_s,
                   najda_detect_to_dispatch_s=round(detect_to_dispatch_s, 1),
                   baseline_travel_s=round(base, 1), najda_travel_s=round(najda, 1),
                   baseline_total_s=round(cfg.baseline_report_delay_s + base, 1),
                   najda_total_s=round(detect_to_dispatch_s + najda, 1))
