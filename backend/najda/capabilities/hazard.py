"""Hazard rules and the danger zone.

The isolation radius always comes from HAZARD_RULES, never from a language model, so every zone on the
map can be traced back to a written source. Wind only stretches the zone downwind.
"""
from __future__ import annotations

import logging

from ..geo import hazard_zone
from ..models import HazardType, Triage, UnitType, Wind

log = logging.getLogger("najda.hazard")

HAZARD_RULES: dict[HazardType, dict] = {
    HazardType.fuel_tanker_fire: dict(
        severity=5, radius=800.0, units={UnitType.fire_truck: 2, UnitType.ambulance: 2},
        source="ERG 2024, Guide 128: if a tank truck is involved in a fire, isolate 800 m in all directions"),
    HazardType.vehicle_fire: dict(
        severity=3, radius=150.0, units={UnitType.fire_truck: 1, UnitType.ambulance: 1},
        source="NAJDA project default (to be reviewed with civil defence)"),
    HazardType.collision: dict(
        severity=3, radius=100.0, units={UnitType.ambulance: 2},
        source="NAJDA project default (to be reviewed with the ambulance service)"),
    HazardType.unknown: dict(
        severity=2, radius=100.0, units={UnitType.ambulance: 1},
        source="NAJDA project default"),
}


async def fetch_wind(lat: float, lon: float, timeout: float = 3.0) -> Wind | None:
    """Live wind from Open-Meteo (free, no key). None on any failure."""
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


def make_triage(proj, lat: float, lon: float, ht: HazardType, wind: Wind) -> Triage:
    rule = HAZARD_RULES[ht]
    poly = hazard_zone(proj, lat, lon, rule["radius"], wind.from_deg, wind.speed_ms)
    return Triage(hazard_type=ht, severity=rule["severity"], isolation_radius_m=rule["radius"], wind=wind,
                  hazard_zone=proj.ring_lonlat(poly), required_units=rule["units"], rule_source=rule["source"])
