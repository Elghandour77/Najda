"""Triage: how bad is it, how big is the danger zone, which units do we need.

The LLM never invents the radius. Radii come from the table below so the decision is auditable;
the LLM only writes the explanation.
"""
from __future__ import annotations

import logging

from ..geo import hazard_zone
from ..models import HazardType, IncidentState, Triage, UnitType, Wind
from . import Ctx

log = logging.getLogger("najda.triage")

HAZARD_RULES: dict[HazardType, dict] = {
    HazardType.fuel_tanker_fire: dict(
        severity=5, radius=800.0, units={UnitType.fire_truck: 2, UnitType.ambulance: 2},
        source="ERG (Emergency Response Guidebook) Guide 128: tank truck involved in a fire, isolate 800 m in all directions"),
    HazardType.vehicle_fire: dict(
        severity=3, radius=150.0, units={UnitType.fire_truck: 1, UnitType.ambulance: 1},
        source="Project default, to be reviewed with civil defence"),
    HazardType.collision: dict(
        severity=3, radius=100.0, units={UnitType.ambulance: 2},
        source="Project default, to be reviewed with ambulance service"),
    HazardType.unknown: dict(
        severity=2, radius=100.0, units={UnitType.ambulance: 1},
        source="Project default"),
}


async def fetch_wind(lat: float, lon: float, timeout: float = 3.0) -> Wind | None:
    """Live wind from Open-Meteo (free, no key). Returns None on any failure."""
    try:
        import httpx
        url = ("https://api.open-meteo.com/v1/forecast"
               f"?latitude={lat:.4f}&longitude={lon:.4f}"
               "&current=wind_speed_10m,wind_direction_10m&wind_speed_unit=ms")
        async with httpx.AsyncClient(timeout=timeout) as c:
            j = (await c.get(url)).json()["current"]
        return Wind(from_deg=float(j["wind_direction_10m"]), speed_ms=float(j["wind_speed_10m"]))
    except Exception as e:
        log.info("live wind unavailable, using default: %s", e)
        return None


async def triage(ctx: Ctx, inc: IncidentState, live_wind: bool = False) -> Triage:
    ht = inc.verdict.hazard_type if inc.verdict else HazardType.unknown
    rule = HAZARD_RULES[ht]
    wind = (await fetch_wind(inc.lat, inc.lon)) if live_wind else None
    wind = wind or Wind()

    poly = hazard_zone(ctx.sim.proj, inc.lat, inc.lon, rule["radius"], wind.from_deg, wind.speed_ms)
    t = Triage(hazard_type=ht, severity=rule["severity"], isolation_radius_m=rule["radius"], wind=wind,
               hazard_zone=ctx.sim.proj.ring_lonlat(poly), required_units=rule["units"],
               rule_source=rule["source"])

    units_txt = "، ".join(f"{n} {'مطافي' if u == UnitType.fire_truck else 'إسعاف'}" for u, n in rule["units"].items())
    fallback = (f"خطورة {t.severity} من 5. نطاق عزل {int(t.isolation_radius_m)} متر، والريح جاية من "
                f"{int(wind.from_deg)}° بسرعة {wind.speed_ms:.0f} م/ث فالدخان رايح الناحية التانية. محتاجين: {units_txt}.")
    t.reasoning_ar = await ctx.llm.narrate("triage", {
        "hazard": ht.value, "severity": t.severity, "radius_m": t.isolation_radius_m,
        "wind_from_deg": wind.from_deg, "wind_ms": wind.speed_ms, "units": {u.value: n for u, n in rule["units"].items()},
        "rule_source": rule["source"]}, fallback)
    await ctx.think("triage", t.reasoning_ar, level="action",
                    data={"severity": t.severity, "radius_m": t.isolation_radius_m, "rule_source": t.rule_source})
    return t
