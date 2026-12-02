"""Evacuation: cars about to drive into the hazard zone get the nearest safe exit, by voice."""
from __future__ import annotations

import math

from .. import roads
from ..arabic import count_cars
from ..geo import haversine_m
from ..models import Alert, AlertKind, IncidentState
from . import Ctx


def _rounded(m: float) -> int:
    return int(round(m / 50.0) * 50) or 50


def _ramp_end(G, exit_node: str, exit_name: str) -> str | None:
    """The node at the far end of the exit ramp (the ramp edge carries the exit's name)."""
    for nb in G.successors(exit_node):
        if G[exit_node][nb].get("name") == exit_name:
            return nb
    return None


def _forward_weight(ctx: Ctx, heading: float, zone):
    """Travel time, but never through the hazard zone and never back against the car's own heading
    on the same road (no U-turns on a highway)."""
    from ..geo import angle_diff, bearing_deg
    G, proj = ctx.sim.G, ctx.sim.proj
    base = roads.travel_time_weight(avoid=zone, proj=proj, G=G)

    def w(u, v, d):
        t = base(u, v, d)
        if t is None:
            return None
        a, b = G.nodes[u], G.nodes[v]
        if d.get("name") == G.graph.get("main_road_name", "الطريق الدائري") and \
                angle_diff(bearing_deg(a["y"], a["x"], b["y"], b["x"]), heading) > 100:
            return None
        return t
    return w


def best_exit(ctx: Ctx, start: str, zone, heading: float | None = None) -> tuple[str, list[str]] | None:
    """Fastest safe exit AHEAD of the car: drive forward to the exit, take the ramp, then continue on
    the far side to the nearest road end that avoids the zone."""
    import networkx as nx
    sim, G = ctx.sim, ctx.sim.G
    w = _forward_weight(ctx, heading, zone) if heading is not None else roads.travel_time_weight(avoid=zone, proj=sim.proj, G=G)
    best, best_t = None, math.inf
    for name, node in sim.places["exits"].items():
        n = G.nodes[node]
        if zone.contains(sim.proj.point(n["y"], n["x"])):
            continue
        ramp = _ramp_end(G, node, name)
        if ramp is None:
            continue
        try:
            p1 = nx.shortest_path(G, start, node, weight=w) if start != node else [start]
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            continue
        t = sum(w(a, b, G[a][b]) for a, b in zip(p1, p1[1:]))
        if t >= best_t:
            continue
        # once off the highway, stay off it: no ramps back onto the main road
        main = G.graph.get("main_road_name", "الطريق الدائري")
        base = roads.travel_time_weight(avoid=zone, proj=sim.proj, G=G)

        def off_main(u, v, d, base=base, main=main):
            if d.get("name") == main or str(d.get("name", "")).startswith("مخرج"):
                return None
            return base(u, v, d)
        tail, tail_t = None, math.inf
        for e in sim.places["scenario"]["spawn_ends"]:
            try:
                p2 = nx.shortest_path(G, ramp, e, weight=off_main)
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                continue
            t2 = roads.route_time_s(G, p2)
            if t2 < tail_t:
                tail, tail_t = p2, t2
        best, best_t = (name, p1 + (tail or [ramp])), t
    return best


async def step(ctx: Ctx, inc: IncidentState) -> list[Alert]:
    if ctx.network_down or not inc.triage:
        return []                                  # evacuation needs the network; BLE only says "make way"
    sim, cfg = ctx.sim, ctx.cfg
    zone = sim.proj.polygon_from_ring(inc.triage.hazard_zone)
    alerts: list[Alert] = []
    for car in sim.vehicles.values():
        if car.kind != "car" or car.evac_notified or car.state == "queued":
            continue
        ahead = sim.path_ahead(car, cfg.evac_lookahead_m)
        if ahead is None or not ahead.intersects(zone):
            continue
        nxt = sim.next_node(car)
        found = best_exit(ctx, nxt, zone, heading=car.heading)
        dist = haversine_m(car.lat, car.lon, inc.lat, inc.lon)
        car.evac_notified = True
        if not found:
            alerts.append(Alert(vehicle_id=car.id, kind=AlertKind.hazard_ahead, distance_m=round(dist),
                                text_ar=f"خطر: حريقة على بعد {_rounded(dist)} متر قدامك. هدّي واقف على جنب."))
            continue
        exit_name, path = found
        sim.reroute(car.id, path)
        car.state = "evacuating"
        alerts.append(Alert(vehicle_id=car.id, kind=AlertKind.evacuate, distance_m=round(dist), exit_name=exit_name,
                            text_ar=f"تنبيه: حريقة على بعد {_rounded(dist)} متر قدامك. اطلع من {exit_name}."))
    if alerts:
        inc.evacuated = sorted(set(inc.evacuated) | {a.vehicle_id for a in alerts})
        exits = sorted({a.exit_name for a in alerts if a.exit_name})
        await ctx.think("evacuation", f"حوّلت {count_cars(len(alerts))} بعيد عن منطقة الخطر"
                        + (f" على {('، '.join(exits))}." if exits else "."), level="action",
                        data={"vehicles": [a.vehicle_id for a in alerts], "exits": exits})
    for a in alerts:
        await ctx.send_alert(a)
    return alerts


async def replan(ctx: Ctx, inc: IncidentState) -> int:
    """After a road closure: give every evacuating car a fresh route."""
    if not inc.triage:
        return 0
    zone = ctx.sim.proj.polygon_from_ring(inc.triage.hazard_zone)
    n = 0
    for car in ctx.sim.vehicles.values():
        if car.state != "evacuating":
            continue
        found = best_exit(ctx, ctx.sim.next_node(car), zone, heading=car.heading)
        if found:
            ctx.sim.reroute(car.id, found[1])
            n += 1
    return n
