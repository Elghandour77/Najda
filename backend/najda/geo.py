"""Small geometry helpers. We project lat/lon to local metres so Shapely buffers are in metres."""
from __future__ import annotations

import math

from shapely.affinity import rotate, scale, translate
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

R_EARTH = 6_371_000.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(a))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compass bearing from point 1 to point 2 (0 = north, 90 = east)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def angle_diff(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return 360 - d if d > 180 else d


class LocalProjection:
    """Equirectangular projection around an origin. Accurate to <0.5% over a few km."""

    def __init__(self, lat0: float, lon0: float):
        self.lat0, self.lon0 = lat0, lon0
        self.kx = math.cos(math.radians(lat0)) * 111_320.0
        self.ky = 110_540.0

    def to_xy(self, lat: float, lon: float) -> tuple[float, float]:
        return (lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky

    def to_ll(self, x: float, y: float) -> tuple[float, float]:
        return self.lat0 + y / self.ky, self.lon0 + x / self.kx

    # GeoJSON helpers ([lon, lat] order)
    def line(self, coords_lonlat: list[list[float]]) -> LineString:
        return LineString([self.to_xy(lat, lon) for lon, lat in coords_lonlat])

    def point(self, lat: float, lon: float) -> Point:
        return Point(*self.to_xy(lat, lon))

    def ring_lonlat(self, poly: Polygon) -> list[list[float]]:
        out = []
        for x, y in poly.exterior.coords:
            lat, lon = self.to_ll(x, y)
            out.append([round(lon, 6), round(lat, 6)])
        return out

    def polygon_from_ring(self, ring: list[list[float]]) -> Polygon:
        return Polygon([self.to_xy(lat, lon) for lon, lat in ring])


def hazard_zone(proj: LocalProjection, lat: float, lon: float, radius_m: float,
                wind_from_deg: float, wind_speed_ms: float) -> Polygon:
    """Isolation circle plus a downwind plume (ellipse) that grows with wind speed.

    The plume is a visual/decision aid for the demo, not a dispersion model.
    """
    cx, cy = proj.to_xy(lat, lon)
    circle = Point(cx, cy).buffer(radius_m, quad_segs=8)
    if wind_speed_ms <= 0.5:
        return circle
    downwind = (wind_from_deg + 180) % 360           # where the smoke goes
    length = radius_m * min(1.0 + wind_speed_ms / 4.0, 2.5)
    plume = Point(0, 0).buffer(1.0, quad_segs=8)
    plume = scale(plume, xfact=radius_m * 0.55, yfact=length)       # long along +y
    plume = translate(plume, 0, length * 0.75)
    plume = rotate(plume, -downwind, origin=(0, 0))                  # +y=north, rotate clockwise
    plume = translate(plume, cx, cy)
    return unary_union([circle, plume]).convex_hull
