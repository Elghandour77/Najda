"""Build NAJDA's world from the REAL map: Cairo's Ring Road from OpenStreetMap, with real fire stations and
hospitals, exits found automatically, and the scenario placed on the road.

    pip install osmnx
    python scripts/build_real_road.py                       # default: Ring Road, north Cairo
    python scripts/build_real_road.py --lat 30.06 --lon 31.33 --dist 3500
    # then run the backend with:  NAJDA_GRAPH_PATH=data/real_road.graphml   (run_real.bat does this for you)

Writes data/real_road.graphml and data/real_road.places.json.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

import networkx as nx

RING = re.compile(r"الدائري|Ring", re.I)
MAIN_HIGHWAYS = {"motorway", "trunk"}


def _first(v):
    return v[0] if isinstance(v, list) else v


def _hav(a_lat, a_lon, b_lat, b_lon):
    R = 6371000.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def to_najda_graph(Gm, lat: float, lon: float) -> nx.DiGraph:
    """osmnx MultiDiGraph -> NAJDA DiGraph with `main` marking the Ring Road (or the motorway if no name matches)."""
    D = nx.DiGraph()
    for n, d in Gm.nodes(data=True):
        D.add_node(str(n), x=float(d["x"]), y=float(d["y"]))
    ring_named = any(RING.search(str(_first(d.get("name", "")) or "")) for *_, d in Gm.edges(data=True))
    for u, v, d in Gm.edges(data=True):
        u, v = str(u), str(v)
        length = float(d.get("length") or _hav(D.nodes[u]["y"], D.nodes[u]["x"], D.nodes[v]["y"], D.nodes[v]["x"]))
        if D.has_edge(u, v) and D[u][v]["length"] <= length:
            continue
        hw = str(_first(d.get("highway", "")) or "")
        name = str(_first(d.get("name", "")) or "")
        main = hw in MAIN_HIGHWAYS and (bool(RING.search(name)) if ring_named else hw == "motorway")
        speed = d.get("speed_kph") or (90 if main else 50)
        D.add_edge(u, v, length=length, speed_kph=float(_first(speed)), name=name, highway=hw, main=main)
    # keep the part where every node can reach every other one
    D = D.subgraph(max(nx.strongly_connected_components(D), key=len)).copy()
    return D


def _nearest(D, lat, lon, pred=lambda n: True):
    best, bd = None, math.inf
    for n, d in D.nodes(data=True):
        if not pred(n):
            continue
        dist = _hav(lat, lon, d["y"], d["x"])
        if dist < bd:
            best, bd = n, dist
    return best


def _is_main_node(D, n):
    return any(d.get("main") for *_, d in D.out_edges(n, data=True)) or any(d.get("main") for *_, d in D.in_edges(n, data=True))


def _walk(D, n, meters, forward=True):
    """Follow the main road forward (or backward) for about `meters`."""
    done, seen = 0.0, {n}
    while done < meters:
        nxt = [(v, D[n][v]) for v in D.successors(n)] if forward else [(u, D[u][n]) for u in D.predecessors(n)]
        nxt = [(m, d) for m, d in nxt if d.get("main") and m not in seen]
        if not nxt:
            break
        m, d = nxt[0]
        done += d["length"]; seen.add(m); n = m
    return n


def build_places(D: nx.DiGraph, lat: float, lon: float, features: list[dict]) -> dict:
    incident = _nearest(D, lat, lon, lambda n: _is_main_node(D, n))
    inc = D.nodes[incident]

    # exits: main-road nodes with an off-ramp (a non-main edge leaving the main road)
    cands = []
    for m in D.nodes:
        if not _is_main_node(D, m):
            continue
        for x in D.successors(m):
            e = D[m][x]
            if not e.get("main") and (e.get("highway", "").endswith("_link") or e.get("highway") in ("primary", "secondary", "trunk")):
                cands.append((_hav(inc["y"], inc["x"], D.nodes[m]["y"], D.nodes[m]["x"]), m, x))
                break
    cands.sort()
    exits = {}
    for k, (_, m, x) in enumerate(cands[:8], 1):
        name = f"مخرج {k}"
        D[m][x]["name"] = name                 # the evacuation agent finds the ramp by this name
        exits[name] = m

    # stations and hospitals: real ones from OpenStreetMap when available
    off_main = lambda n: not _is_main_node(D, n)
    fire = sorted((f for f in features if f["amenity"] == "fire_station"), key=lambda f: _hav(inc["y"], inc["x"], f["lat"], f["lon"]))[:2]
    not_er = re.compile(r"الوحدة الصحية|عيون|Eye|Dental|أسنان|One Day", re.I)    # no emergency department
    hosp = sorted((f for f in features if f["amenity"] == "hospital" and not not_er.search(f["name"])), key=lambda f: _hav(inc["y"], inc["x"], f["lat"], f["lon"]))[:2]

    def fallback(dist_m, bearing):
        b = math.radians(bearing)
        return {"lat": inc["y"] + dist_m * math.cos(b) / 110540, "lon": inc["x"] + dist_m * math.sin(b) / (111320 * math.cos(math.radians(inc["y"])))}
    if not fire:
        fire = [dict(fallback(2000, 300), name="مطافي 1", amenity="fire_station"), dict(fallback(2600, 120), name="مطافي 2", amenity="fire_station")]
    if not hosp:
        hosp = [dict(fallback(1800, 30), name="مستشفى 1", amenity="hospital"), dict(fallback(2400, 210), name="مستشفى 2", amenity="hospital")]

    stations, hospitals, used = {}, {}, set()

    def node_for(f):
        n = _nearest(D, f["lat"], f["lon"], lambda n: off_main(n) and n not in used)
        used.add(n)
        return n
    for i, f in enumerate(fire):
        stations[f["name"]] = {"node": node_for(f), "units": {"fire_truck": 2 if i == 0 else 1}}
    for i, h in enumerate(hosp):
        n = node_for(h)
        hospitals[h["name"]] = n
        stations[f"إسعاف {h['name']}"] = {"node": n, "units": {"ambulance": 2 if i == 0 else 1}}

    # two cars that stand in for real phones: upstream of the fire, driving towards it
    p1, p2 = _walk(D, incident, 1500, forward=False), _walk(D, incident, 1100, forward=False)
    towards = _walk(D, incident, 2200, forward=True)
    # road ends for traffic: the farthest nodes in 8 directions
    ends = []
    for sector in range(8):
        best, bd = None, -1
        for n, d in D.nodes(data=True):
            ang = (math.degrees(math.atan2(d["x"] - inc["x"], d["y"] - inc["y"])) + 360) % 360
            if int(ang // 45) != sector:
                continue
            dist = _hav(inc["y"], inc["x"], d["y"], d["x"])
            if dist > bd:
                best, bd = n, dist
        if best:
            ends.append(best)
    return {
        "stations": stations, "hospitals": hospitals, "exits": exits,
        "scenario": {"incident_node": incident, "camera_id": "CAM-RR-01",
                     "phone_vehicles": {"phone-1": {"start": p1, "towards": towards, "speed_ms": 9.0},
                                        "phone-2": {"start": p2, "towards": towards, "speed_ms": 11.0}},
                     "spawn_ends": ends},
    }


def save(D: nx.DiGraph, places: dict, out: Path):
    out.parent.mkdir(parents=True, exist_ok=True)
    H = nx.DiGraph()
    for n, d in D.nodes(data=True):
        H.add_node(n, x=d["x"], y=d["y"])
    for u, v, d in D.edges(data=True):
        H.add_edge(u, v, length=d["length"], speed_kph=d["speed_kph"], name=d.get("name", ""), highway=d.get("highway", ""),
                   main=str(bool(d.get("main"))))
    nx.write_graphml(H, out)
    out.with_suffix(".places.json").write_text(json.dumps(places, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lat", type=float, default=30.1150, help="centre of the scenario (a point on the Ring Road)")
    ap.add_argument("--lon", type=float, default=31.2200)   # El-Warraq, where the Ring Road crosses the Nile
    ap.add_argument("--dist", type=int, default=3200, help="metres around the centre")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "data" / "real_road.graphml"))
    ap.add_argument("--from-osm", help="use files from fetch_osm.py (osm_roads.osm + osm_places.json in this folder)")
    a = ap.parse_args()

    import osmnx as ox
    if a.from_osm:
        folder = Path(a.from_osm)
        meta = json.loads((folder / "osm_places.json").read_text(encoding="utf-8"))
        Gm = ox.graph_from_xml(folder / "osm_roads.osm", simplify=True, retain_all=False)
        dlat, dlon = a.dist / 110540, a.dist / (111320 * math.cos(math.radians(a.lat)))
        Gm = ox.truncate.truncate_graph_bbox(Gm, (a.lon - dlon, a.lat - dlat, a.lon + dlon, a.lat + dlat))
        try:
            Gm = ox.add_edge_speeds(Gm)
        except Exception:
            pass
        D = to_najda_graph(Gm, a.lat, a.lon)
        places = build_places(D, a.lat, a.lon, meta["features"])
        save(D, places, Path(a.out))
        print(f"saved {a.out}: {D.number_of_nodes()} nodes, {D.number_of_edges()} edges, "
              f"{len(places['exits'])} exits, stations: {', '.join(places['stations'])}")
        return
    print("downloading roads from OpenStreetMap ...")
    Gm = ox.graph_from_point((a.lat, a.lon), dist=a.dist, network_type="drive", simplify=True)
    try:
        Gm = ox.add_edge_speeds(Gm)
    except Exception:
        pass
    D = to_najda_graph(Gm, a.lat, a.lon)
    if not any(d.get("main") for *_, d in D.edges(data=True)):
        raise SystemExit("no Ring Road / motorway found here: pass --lat/--lon of a point on the Ring Road")
    print("downloading fire stations and hospitals ...")
    feats = []
    try:
        gdf = ox.features_from_point((a.lat, a.lon), tags={"amenity": ["fire_station", "hospital"]}, dist=a.dist + 1500)
        for _, r in gdf.iterrows():
            c = r.geometry.centroid
            name = r.get("name:ar") if isinstance(r.get("name:ar"), str) else (r.get("name") if isinstance(r.get("name"), str) else None)
            if name:
                feats.append({"amenity": r["amenity"], "name": name, "lat": c.y, "lon": c.x})
    except Exception as e:
        print("no stations/hospitals from OSM, using placeholders:", e)
    places = build_places(D, a.lat, a.lon, feats)
    save(D, places, Path(a.out))
    print(f"saved {a.out}: {D.number_of_nodes()} nodes, {D.number_of_edges()} edges, "
          f"{len(places['exits'])} exits, stations: {', '.join(places['stations'])}")


if __name__ == "__main__":
    main()
