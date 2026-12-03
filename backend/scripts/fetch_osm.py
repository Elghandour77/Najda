"""Download the real roads, fire stations and hospitals around a point from OpenStreetMap (Overpass API).
Standard library only, so it runs before anything is installed.

    python backend/scripts/fetch_osm.py                     # Ring Road, El-Warraq (Giza)
    python backend/scripts/fetch_osm.py --lat 30.06 --lon 31.33 --dist 4000

Writes backend/data/osm_roads.osm (XML) and backend/data/osm_places.json.
build_real_road.py --from-osm turns them into NAJDA's road graph.
"""
import argparse
import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path

SERVERS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
           "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
ROADS = "motorway|trunk|primary|secondary|tertiary|unclassified|motorway_link|trunk_link|primary_link|secondary_link|tertiary_link"


def bbox(lat, lon, d):
    dlat = d / 110540
    dlon = d / (111320 * math.cos(math.radians(lat)))
    return f"{lat - dlat:.5f},{lon - dlon:.5f},{lat + dlat:.5f},{lon + dlon:.5f}"


def overpass(q: str) -> bytes:
    last = None
    for url in SERVERS:
        for attempt in range(2):
            try:
                data = urllib.parse.urlencode({"data": q}).encode()
                req = urllib.request.Request(url, data=data, headers={"User-Agent": "NAJDA-hackathon/1.0"})
                return urllib.request.urlopen(req, timeout=180).read()
            except Exception as e:
                last = e
                print(f"  {url} failed ({e}), retrying ...", flush=True)
                time.sleep(3)
    raise SystemExit(f"Overpass unreachable: {last}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lat", type=float, default=30.1150)
    ap.add_argument("--lon", type=float, default=31.2200)
    ap.add_argument("--dist", type=int, default=4000)
    a = ap.parse_args()
    out = Path(__file__).resolve().parents[1] / "data"
    out.mkdir(parents=True, exist_ok=True)
    bb = bbox(a.lat, a.lon, a.dist)
    print("roads from OpenStreetMap ...", flush=True)
    xml = overpass(f'[out:xml][timeout:150];(way["highway"~"^({ROADS})$"]({bb}););(._;>;);out body;')
    (out / "osm_roads.osm").write_bytes(xml)
    print(f"  {len(xml)/1e6:.1f} MB", flush=True)
    print("fire stations and hospitals ...", flush=True)
    j = json.loads(overpass(f'[out:json][timeout:90];nwr["amenity"~"^(fire_station|hospital)$"]'
                            f'({bbox(a.lat, a.lon, a.dist + 1500)});out center tags;'))
    feats = []
    for e in j.get("elements", []):
        t = e.get("tags", {})
        c = e.get("center") or {"lat": e.get("lat"), "lon": e.get("lon")}
        name = t.get("name:ar") or t.get("name")
        if name and c.get("lat"):
            feats.append({"amenity": t["amenity"], "name": name, "lat": c["lat"], "lon": c["lon"]})
    (out / "osm_places.json").write_text(json.dumps({"lat": a.lat, "lon": a.lon, "dist": a.dist, "features": feats},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  {len(feats)} places. done.", flush=True)


if __name__ == "__main__":
    main()
