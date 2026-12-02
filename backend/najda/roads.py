"""Road network: synthetic Ring-Road stretch (works offline) or a real OSM GraphML.

Graph conventions (nx.DiGraph):
  node attrs: y (lat), x (lon), name (optional)
  edge attrs: length (m), speed_kph, name, closed (bool), congestion (speed multiplier, 1 = free flow)
  G.graph["places"]: {"stations": {...}, "hospitals": {...}, "exits": {...}, "scenario": {...}}
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

import networkx as nx
from shapely.geometry import LineString, Polygon

from .geo import LocalProjection, haversine_m

# --------------------------------------------------------------------------- #
# Synthetic network
# --------------------------------------------------------------------------- #
# A straight-ish 4.5 km stretch heading NE, a parallel service road ~250 m to the NW,
# ramps ("exits") every 8 nodes, two fire stations, one ambulance point, two hospitals.
# Names are deliberately generic: this is a simulation, not a map of the real Ring Road.
A = (30.0855, 31.2060)   # (lat, lon) start of main road
B = (30.1180, 31.2400)   # end of main road
N_MAIN = 40
RAMP_EVERY = 8


def _add_road(G: nx.DiGraph, u, v, name: str, speed_kph: float, two_way: bool = True, main: bool = False):
    lu, lv = G.nodes[u], G.nodes[v]
    length = haversine_m(lu["y"], lu["x"], lv["y"], lv["x"])
    attrs = dict(length=length, speed_kph=speed_kph, name=name, closed=False, congestion=1.0, main=main)
    G.add_edge(u, v, **attrs)
    if two_way:
        G.add_edge(v, u, **attrs)


def build_synthetic() -> nx.DiGraph:
    G = nx.DiGraph()
    dlat, dlon = (B[0] - A[0]) / (N_MAIN - 1), (B[1] - A[1]) / (N_MAIN - 1)
    # unit normal pointing north-west (service road side), in degrees, ~250 m
    off_lat, off_lon = 0.00165, -0.00170

    for i in range(N_MAIN):
        lat, lon = A[0] + dlat * i, A[1] + dlon * i
        G.add_node(f"m{i}", y=lat, x=lon)
        G.add_node(f"s{i}", y=lat + off_lat, x=lon + off_lon)
    for i in range(N_MAIN - 1):
        _add_road(G, f"m{i}", f"m{i+1}", "الطريق الدائري", 90, main=True)
        _add_road(G, f"s{i}", f"s{i+1}", "طريق الخدمة", 50)

    exits = {}
    for k, i in enumerate(range(0, N_MAIN, RAMP_EVERY)):
        _add_road(G, f"m{i}", f"s{i}", f"مخرج {k+1}", 40)
        exits[f"مخرج {k+1}"] = f"m{i}"
    _add_road(G, f"m{N_MAIN-1}", f"s{N_MAIN-1}", f"مخرج {len(exits)+1}", 40)
    exits[f"مخرج {len(exits)+1}"] = f"m{N_MAIN-1}"

    def poi(node_id: str, attach: str, dlat_: float, dlon_: float, name: str):
        a = G.nodes[attach]
        G.add_node(node_id, y=a["y"] + dlat_, x=a["x"] + dlon_, name=name)
        _add_road(G, attach, node_id, f"مدخل {name}", 30)

    poi("st_fire_1", "s3", 0.0012, -0.0010, "مطافي 1")
    poi("st_amb_1", "s6", 0.0010, -0.0008, "نقطة إسعاف 1")
    poi("st_fire_2", "s36", 0.0011, -0.0011, "مركز طوارئ 2")
    poi("hosp_1", "s30", 0.0014, -0.0012, "مستشفى 1")
    poi("hosp_2", "s12", 0.0013, -0.0012, "مستشفى 2")

    G.graph["places"] = {
        "stations": {
            "مطافي 1": {"node": "st_fire_1", "units": {"fire_truck": 2}},
            "نقطة إسعاف 1": {"node": "st_amb_1", "units": {"ambulance": 2}},
            "مركز طوارئ 2": {"node": "st_fire_2", "units": {"fire_truck": 1, "ambulance": 1}},
        },
        "hospitals": {"مستشفى 1": "hosp_1", "مستشفى 2": "hosp_2"},
        "exits": exits,
        "scenario": {
            "incident_node": "m24",        # where the tanker catches fire
            "camera_id": "CAM-RR-24",
            "phone_vehicles": {             # real phones in the demo map to these cars
                "phone-1": {"start": "m10", "towards": f"m{N_MAIN-1}", "speed_ms": 9.0},
                "phone-2": {"start": "m14", "towards": f"m{N_MAIN-1}", "speed_ms": 11.0},
            },
            "spawn_ends": ["m0", f"m{N_MAIN-1}", "s0", f"s{N_MAIN-1}"],
        },
    }
    G.graph["name"] = "synthetic-ring-road"
    G.graph["real"] = False
    return G


# --------------------------------------------------------------------------- #
# Real OSM graph
# --------------------------------------------------------------------------- #
def load_graph(path: str) -> nx.DiGraph:
    """Load a GraphML saved by scripts/fetch_graph.py plus its places JSON (same name, .places.json)."""
    raw = nx.read_graphml(path)
    G = nx.DiGraph()
    for n, d in raw.nodes(data=True):
        G.add_node(str(n), y=float(d["y"]), x=float(d["x"]), name=d.get("name", ""))
    for u, v, d in raw.edges(data=True):
        u, v = str(u), str(v)
        if G.has_edge(u, v):
            continue
        length = float(d.get("length") or haversine_m(G.nodes[u]["y"], G.nodes[u]["x"], G.nodes[v]["y"], G.nodes[v]["x"]))
        speed = d.get("speed_kph") or d.get("maxspeed") or 50
        try:
            speed = float(str(speed).strip("[]'\" ").split(",")[0])
        except ValueError:
            speed = 50.0
        G.add_edge(u, v, length=length, speed_kph=speed, name=str(d.get("name", "") or ""), closed=False, congestion=1.0,
                   main=str(d.get("main", "False")).lower() in ("true", "1"))
    places_path = Path(path).with_suffix(".places.json")
    if not places_path.exists():
        raise FileNotFoundError(f"{places_path} missing: see scripts/fetch_graph.py")
    G.graph["places"] = json.loads(places_path.read_text(encoding="utf-8"))
    G.graph["name"] = Path(path).stem
    G.graph["real"] = True
    return G


def get_graph(graph_path: str = "") -> nx.DiGraph:
    if graph_path and os.path.exists(graph_path):
        return load_graph(graph_path)
    return build_synthetic()


# --------------------------------------------------------------------------- #
# Routing helpers
# --------------------------------------------------------------------------- #
def edge_speed_ms(d: dict, emergency: bool = False, corridor: bool = False, corridor_factor: float = 0.85) -> float:
    base = d["speed_kph"] / 3.6
    if emergency:
        base *= 1.3                                  # sirens: faster than the limit
        factor = max(d["congestion"], corridor_factor) if corridor else d["congestion"]
        return base * factor
    return base * d["congestion"]


def travel_time_weight(emergency: bool = False, corridor: bool = False, corridor_factor: float = 0.85,
                       avoid: Polygon | None = None, proj: LocalProjection | None = None, G=None):
    def w(u, v, d):
        if d.get("closed"):
            return None                              # networkx: None = edge not traversable
        if avoid is not None and proj is not None and G is not None:
            seg = LineString([proj.to_xy(G.nodes[u]["y"], G.nodes[u]["x"]),
                              proj.to_xy(G.nodes[v]["y"], G.nodes[v]["x"])])
            if seg.intersects(avoid):
                return None
        return d["length"] / max(edge_speed_ms(d, emergency, corridor, corridor_factor), 0.5)
    return w


def route(G: nx.DiGraph, src: str, dst: str, **kw) -> list[str] | None:
    try:
        return nx.shortest_path(G, src, dst, weight=travel_time_weight(G=G, **kw))
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return None


def route_time_s(G: nx.DiGraph, path: list[str], **kw) -> float:
    w = travel_time_weight(G=G, **{k: v for k, v in kw.items() if k in ("emergency", "corridor", "corridor_factor")})
    total = 0.0
    for u, v in zip(path, path[1:]):
        t = w(u, v, G[u][v])
        total += t if t is not None else math.inf
    return total


def route_coords(G: nx.DiGraph, path: list[str]) -> list[list[float]]:
    return [[round(G.nodes[n]["x"], 6), round(G.nodes[n]["y"], 6)] for n in path]


def nearest_node(G: nx.DiGraph, lat: float, lon: float, exclude_prefix: tuple[str, ...] = ()) -> str:
    best, best_d = None, math.inf
    for n, d in G.nodes(data=True):
        if exclude_prefix and n.startswith(exclude_prefix):
            continue
        dist = haversine_m(lat, lon, d["y"], d["x"])
        if dist < best_d:
            best, best_d = n, dist
    return best


def nearest_edge(G: nx.DiGraph, lat: float, lon: float, proj: LocalProjection) -> tuple[str, str]:
    p = proj.point(lat, lon)
    best, best_d = None, math.inf
    for u, v in G.edges():
        seg = LineString([proj.to_xy(G.nodes[u]["y"], G.nodes[u]["x"]),
                          proj.to_xy(G.nodes[v]["y"], G.nodes[v]["x"])])
        dist = seg.distance(p)
        if dist < best_d:
            best, best_d = (u, v), dist
    return best


def projection_for(G: nx.DiGraph) -> LocalProjection:
    ys = [d["y"] for _, d in G.nodes(data=True)]
    xs = [d["x"] for _, d in G.nodes(data=True)]
    return LocalProjection(sum(ys) / len(ys), sum(xs) / len(xs))
