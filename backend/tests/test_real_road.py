"""The OpenStreetMap builder, tested on an osmnx-shaped copy of the synthetic road (no network needed)."""
import asyncio
import sys
from pathlib import Path

import networkx as nx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_real_road as brr  # noqa: E402

from najda import roads  # noqa: E402
from najda.config import Config  # noqa: E402


def fake_osmnx():
    S = roads.build_synthetic()
    M = nx.MultiDiGraph()
    for n, d in S.nodes(data=True):
        M.add_node(n, x=d["x"], y=d["y"])
    for u, v, d in S.edges(data=True):
        hw = "motorway" if d["main"] else ("motorway_link" if d["name"].startswith("مخرج") else "secondary")
        M.add_edge(u, v, length=d["length"], highway=hw, name="الطريق الدائري" if d["main"] else "", speed_kph=d["speed_kph"])
    return M, S


def test_builder_finds_ring_road_exits_and_scenario(tmp_path):
    M, S = fake_osmnx()
    inc = S.nodes["m24"]
    D = brr.to_najda_graph(M, inc["y"], inc["x"])
    assert sum(1 for *_, d in D.edges(data=True) if d["main"]) == 78
    feats = [{"amenity": "hospital", "name": "مستشفى الوراق", "lat": S.nodes["hosp_1"]["y"], "lon": S.nodes["hosp_1"]["x"]},
             {"amenity": "fire_station", "name": "مطافي الوراق", "lat": S.nodes["st_fire_1"]["y"], "lon": S.nodes["st_fire_1"]["x"]}]
    places = brr.build_places(D, inc["y"], inc["x"], feats)
    assert places["scenario"]["incident_node"] == "m24"
    assert len(places["exits"]) >= 4 and "مستشفى الوراق" in places["hospitals"]
    assert any(st["units"].get("ambulance") for st in places["stations"].values())
    out = tmp_path / "real_road.graphml"
    brr.save(D, places, out)
    G = roads.load_graph(str(out))
    assert G.graph["real"] and any(d["main"] for *_, d in G.edges(data=True))


def test_full_scenario_runs_on_the_built_graph(tmp_path):
    M, S = fake_osmnx()
    inc = S.nodes["m24"]
    D = brr.to_najda_graph(M, inc["y"], inc["x"])
    out = tmp_path / "real_road.graphml"
    brr.save(D, brr.build_places(D, inc["y"], inc["x"], []), out)
    from najda.runner import run_headless
    cfg = Config()
    cfg.graph_path = str(out)
    orch, bus = asyncio.run(run_headless(150, cfg=cfg))
    assert orch.incident.status.value == "on_scene"
    assert orch.alerts
