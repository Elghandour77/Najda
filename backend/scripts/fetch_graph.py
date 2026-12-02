"""Download a real road graph from OpenStreetMap and save it for NAJDA.

    pip install osmnx
    python scripts/fetch_graph.py --north 30.125 --south 30.080 --east 31.245 --west 31.195 --out data/ring_road.graphml
    NAJDA_GRAPH_PATH=data/ring_road.graphml uvicorn najda.server:app

It also writes data/ring_road.places.json with stations/hospitals/exits/scenario left as TODO:
open the dashboard, click the map to read node ids, and fill them in (same keys as roads.build_synthetic()).
"""
import argparse
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    for k in ("north", "south", "east", "west"):
        ap.add_argument(f"--{k}", type=float, required=True)
    ap.add_argument("--out", default="data/ring_road.graphml")
    a = ap.parse_args()

    import osmnx as ox
    G = ox.graph_from_bbox(bbox=(a.west, a.south, a.east, a.north), network_type="drive", simplify=True)
    G = ox.add_edge_speeds(G)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    ox.save_graphml(G, out)
    places = out.with_suffix(".places.json")
    if not places.exists():
        places.write_text(json.dumps({
            "stations": {"TODO مطافي": {"node": "<node id>", "units": {"fire_truck": 2}},
                         "TODO إسعاف": {"node": "<node id>", "units": {"ambulance": 2}}},
            "hospitals": {"TODO مستشفى": "<node id>"},
            "exits": {"TODO مخرج": "<node id>"},
            "scenario": {"incident_node": "<node id>", "camera_id": "CAM-01",
                         "phone_vehicles": {"phone-1": {"start": "<node id>", "towards": "<node id>", "speed_ms": 9}},
                         "spawn_ends": ["<node id>", "<node id>"]},
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved {out} ({len(G.nodes)} nodes) and {places}")


if __name__ == "__main__":
    main()
