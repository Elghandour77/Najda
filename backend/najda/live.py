"""Live (real-world) layer: incidents on the real map of Cairo/Egypt and the phones that report GPS.

The simulation keeps its own world; this registry is what the public driver app (/cairo) reads to route
people around danger. An operator (or the demo button in the app) adds an incident at real coordinates,
and NAJDA's triage rules turn it into a hazard zone.
"""
from __future__ import annotations

import time
import uuid

from pydantic import BaseModel, Field

from .capabilities.hazard import HAZARD_RULES
from .geo import LocalProjection, hazard_zone
from .models import HazardType, Wind


class LiveIncidentIn(BaseModel):
    lat: float
    lon: float
    hazard_type: HazardType = HazardType.fuel_tanker_fire
    note: str = ""


class LiveIncident(BaseModel):
    id: str = Field(default_factory=lambda: "LIVE-" + uuid.uuid4().hex[:5].upper())
    lat: float
    lon: float
    hazard_type: HazardType
    severity: int
    radius_m: float
    zone: list[list[float]]              # polygon ring [[lon, lat], ...]
    note: str = ""
    created_at: float = Field(default_factory=time.time)


class Position(BaseModel):
    id: str
    lat: float
    lon: float
    heading: float | None = None
    speed_ms: float | None = None
    ts: float = Field(default_factory=time.time)


class LiveRegistry:
    def __init__(self):
        self.incidents: dict[str, LiveIncident] = {}
        self.positions: dict[str, Position] = {}

    def add(self, p: LiveIncidentIn, wind: Wind | None = None) -> LiveIncident:
        rule = HAZARD_RULES[p.hazard_type]
        wind = wind or Wind()
        proj = LocalProjection(p.lat, p.lon)
        poly = hazard_zone(proj, p.lat, p.lon, rule["radius"], wind.from_deg, wind.speed_ms)
        inc = LiveIncident(lat=p.lat, lon=p.lon, hazard_type=p.hazard_type, severity=rule["severity"],
                           radius_m=rule["radius"], zone=proj.ring_lonlat(poly), note=p.note)
        self.incidents[inc.id] = inc
        return inc

    def clear(self):
        self.incidents.clear()

    def report(self, pos: Position):
        self.positions[pos.id] = pos

    def active_positions(self, max_age_s: float = 60) -> list[Position]:
        now = time.time()
        return [p for p in self.positions.values() if now - p.ts <= max_age_s]
