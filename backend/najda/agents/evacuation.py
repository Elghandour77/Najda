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


def best_exit(ctx: Ctx, start: str, zone) -> tuple[str, list[str]] | None:
    """Fastest route from `start` to any exit that is outside the zone, then on to a safe end."""
    sim, G = ctx.sim, ctx.sim.G
    best, best_t = None, math.inf
    ends = sim.places["scenario"]["spawn_ends"]
    for name, node in sim.places["exits"].items():
        n = G.nodes[node]
        if zone.contains(sim.proj.point(n["y"], n["x"])):
            continue
        p1 = roads.route(G, start, node, avoid=zone, proj=sim.proj)
        if not p1:
            continue
        # after the exit, keep going to the closest road end that also avoids the zone
        tail = None
        for e in ends:
            p2 = roads.route(G, node, e, avoid=zone, proj=sim.proj)
            if p2 and (tail is None or roads.route_time_s(G, p2) < roads.route_time_s(G, tail)):
                tail = p2
        path = p1 + (tail[1:] if tail else [])
        t = roads.route_time_s(G, p1)
        if t < best_t:
            best, best_t = (name, path), t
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
        found = best_exit(ctx, nxt, zone)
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
        found = best_exit(ctx, ctx.sim.next_node(car), zone)
        if found:
            ctx.sim.reroute(car.id, found[1])
            n += 1
    return n
