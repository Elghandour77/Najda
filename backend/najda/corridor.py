"""Corridor: clear the road ahead of every responding unit.

Every second: take the next `corridor_lookahead_m` metres of the unit's route, buffer it, and ask
every car inside it that drives the same way to pull right. Each car is asked once per unit.
When the network is down, only cars inside BLE range of the unit hear it (the beacon on the roof).
"""
from __future__ import annotations

from .arabic import count_cars
from .geo import angle_diff, bearing_deg
from .models import Alert, AlertKind, IncidentState
from .ctx import Ctx

UNIT_AR = {"ambulance": "عربية إسعاف", "fire_truck": "عربية مطافي"}


def _rounded(m: float) -> int:
    return int(round(m / 50.0) * 50) or 50


async def step(ctx: Ctx, inc: IncidentState) -> list[Alert]:
    sim, cfg = ctx.sim, ctx.cfg
    alerts: list[Alert] = []
    for unit in [v for v in sim.vehicles.values() if v.emergency and v.state == "responding"]:
        ahead = sim.path_ahead(unit, cfg.corridor_lookahead_m)
        if ahead is None:
            continue
        zone = ahead.buffer(cfg.corridor_width_m)
        unit_pt = sim.xy(unit)
        for car in sim.vehicles.values():
            if car.kind not in ("car",) or unit.id in car.alerted_by or car.state == "evacuating":
                continue
            p = sim.xy(car)
            if not zone.contains(p):
                continue
            # direction of the corridor at the car's position
            s = ahead.project(p)
            a, b = ahead.interpolate(max(s - 5, 0)), ahead.interpolate(min(s + 5, ahead.length))
            la, lo = sim.proj.to_ll(a.x, a.y)
            lb, lob = sim.proj.to_ll(b.x, b.y)
            if angle_diff(car.heading, bearing_deg(la, lo, lb, lob)) > 60:
                continue                                   # other carriageway
            dist = unit_pt.distance(p)
            channel = "network"
            if ctx.network_down:
                if dist > cfg.ble_range_m:
                    continue                               # will be caught when the unit gets closer
                channel = "ble"
            car.alerted_by.add(unit.id)
            if car.state != "queued":
                car.state = "yielding"
            car.yield_until = sim.t + 25
            alerts.append(Alert(vehicle_id=car.id, kind=AlertKind.yield_right, unit_id=unit.id,
                                distance_m=round(dist), channel=channel,
                                text_ar=f"{UNIT_AR[unit.kind]} جاية وراك على بعد {_rounded(dist)} متر. افسح يمين."))
    if alerts:
        inc.corridor_notified = sorted(set(inc.corridor_notified) | {a.vehicle_id for a in alerts})
        via = "بلوتوث" if ctx.network_down else "الشبكة"
        await ctx.think("corridor", f"فتحت الطريق: بعت لـ{count_cars(len(alerts))} يفسحوا يمين عن طريق {via}.",
                        data={"vehicles": [a.vehicle_id for a in alerts], "channel": alerts[0].channel})
    for a in alerts:
        await ctx.send_alert(a)
    return alerts
