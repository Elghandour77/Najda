from najda.geo import LocalProjection, angle_diff, bearing_deg, haversine_m, hazard_zone


def test_haversine_one_km_north():
    assert abs(haversine_m(30.0, 31.0, 30.009, 31.0) - 1000) < 5


def test_bearing_and_angle():
    assert abs(bearing_deg(30, 31, 30.01, 31) - 0) < 0.5
    assert abs(bearing_deg(30, 31, 30, 31.01) - 90) < 0.5
    assert angle_diff(350, 10) == 20


def test_projection_roundtrip():
    p = LocalProjection(30.1, 31.2)
    lat, lon = p.to_ll(*p.to_xy(30.105, 31.21))
    assert abs(lat - 30.105) < 1e-9 and abs(lon - 31.21) < 1e-9


def test_hazard_zone_contains_circle_and_plume_downwind():
    p = LocalProjection(30.1, 31.2)
    z = hazard_zone(p, 30.1, 31.2, 800, wind_from_deg=0, wind_speed_ms=6)   # wind from north -> plume south
    assert z.contains(p.point(30.1, 31.2))
    south = p.point(30.1 - 1100 / 110540, 31.2)
    north = p.point(30.1 + 1100 / 110540, 31.2)
    assert z.contains(south) and not z.contains(north)
