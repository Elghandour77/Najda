"""Traffic simulation: cars, the burning tanker, emergency units, and two cars that stand in for real phones.

Deliberately simple (kinematic, no lane model). Its only job is to make the agents' decisions
visible on the map and to produce honest *simulation* numbers for the demo.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

import networkx as nx
from shapely.geometry import LineString, Point

from . import roads
from .config import Config
from .geo import LocalProjection, bearing_deg, haversine_m
from .models import VehicleSnap


@dataclass
class Vehicle:
    id: str
    kind: str                       # car | tanker | ambulance | fire_truck
    route: list[str]
    speed_ms: float                 # cruise speed for normal cars; ignored for emergency (edge-based)
    seg: int = 0
    pos_m: float = 0.0
    state: str = "normal"
    is_phone: bool = False
    station: str | None = None
    yield_until: float = 0.0
    alerted_by: set[str] = field(default_factory=set)   # unit ids that already asked this car to yield
    evac_notified: bool = False
    corridor_active: bool = False
    arrived_at: float | None = None

    # derived every step
    lat: float = 0.0
    lon: float = 0.0
    heading: float = 0.0

    @property
    def emergency(self) -> bool:
        return self.kind in ("ambulance", "fire_truck")

    def edge(self) -> tuple[str, str] | None:
        if self.seg + 1 >= len(self.route):
            return None
        return self.route[self.seg], self.route[self.seg + 1]


class Simulation:
    def __init__(self, G: nx.DiGraph, cfg: Config):
        self.G = G
        self.cfg = cfg
        self.proj: LocalProjection = roads.projection_for(G)
        self.rng = random.Random(cfg.seed)
        self.t = 0.0
        self.vehicles: dict[str, Vehicle] = {}
        self.incident_node: str | None = None
        self.places = G.graph["places"]
        self._spawn_units()
        self._spawn_traffic(cfg.n_cars)
        self._spawn_phones()
        self._update_positions()

    # ------------------------------------------------------------------ spawn
    def _random_route(self, start: str) -> list[str]:
        ends = [e for e in self.places["scenario"]["spawn_ends"] if e != start]
        for _ in range(6):
            r = roads.route(self.G, start, self.rng.choice(ends))
            if r and len(r) > 1:
                return r
        return [start]

    def _spawn_traffic(self, n: int):
        pois = {st["node"] for st in self.places["stations"].values()} | set(self.places["hospitals"].values())
        road_nodes = [x for x in self.G.nodes if self.G.out_degree(x) > 0 and x not in pois]
        main_nodes = [x for x in road_nodes if any(d.get("main") for _, _, d in self.G.out_edges(x, data=True))] or road_nodes
        for i in range(n):
            start = self.rng.choice(main_nodes if self.rng.random() < 0.7 else road_nodes)   # most traffic on the main road
            r = self._random_route(start)
            v = Vehicle(id=f"car-{i:02d}", kind="car", route=r, speed_ms=self.rng.uniform(11, 20))
            if len(r) > 1:
                v.pos_m = self.rng.uniform(0, self.G[r[0]][r[1]]["length"] * 0.9)
            self.vehicles[v.id] = v

    def _spawn_phones(self):
        for pid, spec in self.places["scenario"].get("phone_vehicles", {}).items():
            r = roads.route(self.G, spec["start"], spec["towards"]) or [spec["start"]]
            self.vehicles[pid] = Vehicle(id=pid, kind="car", route=r, speed_ms=spec["speed_ms"], is_phone=True)

    def _spawn_units(self):
        k = 0
        for st_name, st in self.places["stations"].items():
            for utype, count in st["units"].items():
                for _ in range(count):
                    k += 1
                    uid = f"{'AMB' if utype == 'ambulance' else 'FIRE'}-{k:02d}"
                    self.vehicles[uid] = Vehicle(id=uid, kind=utype, route=[st["node"]], speed_ms=0,
                                                 state="idle", station=st_name)

    # --------------------------------------------------------------- incident
    def trigger_incident(self, node: str | None = None) -> tuple[float, float]:
        """Put a burning tanker at `node` (default: the scenario's incident node) and build the queue."""
        node = node or self.places["scenario"]["incident_node"]
        self.incident_node = node
        nd = self.G.nodes[node]
        self.vehicles["tanker-01"] = Vehicle(id="tanker-01", kind="tanker", route=[node], speed_ms=0, state="burning")
        # queue builds up around the incident
        for u, v, d in self.G.edges(data=True):
            mid_lat = (self.G.nodes[u]["y"] + self.G.nodes[v]["y"]) / 2
            mid_lon = (self.G.nodes[u]["x"] + self.G.nodes[v]["x"]) / 2
            if d.get("main") and haversine_m(mid_lat, mid_lon, nd["y"], nd["x"]) < self.cfg.congestion_radius_m:
                d["congestion"] = self.cfg.congestion_factor
        self._update_positions()
        return nd["y"], nd["x"]

    def close_edge(self, u: str, v: str):
        for a, b in ((u, v), (v, u)):
            if self.G.has_edge(a, b):
                self.G[a][b]["closed"] = True

    # ------------------------------------------------------------- commands
    def dispatch_unit(self, uid: str, path: list[str]):
        v = self.vehicles[uid]
        v.route, v.seg, v.pos_m, v.state = path, 0, 0.0, "responding"
        v.corridor_active = True

    def reroute(self, vid: str, new_tail: list[str]):
        """Replace the rest of the vehicle's route, starting from the end of its current edge."""
        v = self.vehicles[vid]
        e = v.edge()
        if not new_tail:
            return
        if e is None:
            v.route, v.seg, v.pos_m = new_tail, 0, 0.0
            return
        if new_tail[0] != e[1]:
            raise ValueError(f"reroute for {vid} must start at its next node {e[1]}, got {new_tail[0]}")
        v.route = v.route[: v.seg + 1] + new_tail

    def next_node(self, v: Vehicle) -> str:
        e = v.edge()
        return e[1] if e else v.route[-1]

    # ------------------------------------------------------------------ step
    def step(self, dt: float):
        self.t += dt
        for v in self.vehicles.values():
            self._move(v, dt)
        self._update_positions()

    def _move(self, v: Vehicle, dt: float):
        if v.state in ("idle", "burning", "on_scene"):
            return
        e = v.edge()
        if e is None:
            if v.emergency:
                v.state, v.arrived_at = "on_scene", self.t
            else:
                v.route, v.seg, v.pos_m = self._random_route(v.route[-1]), 0, 0.0
                if v.state == "evacuating":
                    v.state = "normal"
            return
        d = self.G[e[0]][e[1]]
        if v.emergency:
            speed = roads.edge_speed_ms(d, emergency=True, corridor=v.corridor_active,
                                        corridor_factor=self.cfg.corridor_factor)
        else:
            speed = min(v.speed_ms, d["speed_kph"] / 3.6) * d["congestion"]
            if v.state == "yielding" and self.t < v.yield_until:
                speed *= 0.35
            elif v.state == "yielding":
                v.state = "normal"
        if d.get("closed") and not v.emergency:
            speed = 0.0

        new_pos = v.pos_m + speed * dt
        # normal cars queue in front of the fire
        if (not v.emergency and v.state != "evacuating" and self.incident_node
                and e[1] == self.incident_node):
            stop_at = d["length"] - 45 - 9 * self._queue_index(v, e)
            if new_pos >= stop_at:
                new_pos = max(v.pos_m, stop_at)
                v.state = "queued"
        v.pos_m = new_pos
        while v.edge() and v.pos_m >= self.G[v.route[v.seg]][v.route[v.seg + 1]]["length"]:
            v.pos_m -= self.G[v.route[v.seg]][v.route[v.seg + 1]]["length"]
            v.seg += 1

    def _queue_index(self, v: Vehicle, e) -> int:
        ahead = [o for o in self.vehicles.values()
                 if o is not v and o.state == "queued" and o.edge() == e and o.pos_m > v.pos_m]
        return len(ahead)

    def _update_positions(self):
        for v in self.vehicles.values():
            e = v.edge()
            if e is None:
                n = self.G.nodes[v.route[-1]]
                v.lat, v.lon = n["y"], n["x"]
                continue
            a, b = self.G.nodes[e[0]], self.G.nodes[e[1]]
            L = self.G[e[0]][e[1]]["length"] or 1.0
            f = min(max(v.pos_m / L, 0.0), 1.0)
            v.lat = a["y"] + (b["y"] - a["y"]) * f
            v.lon = a["x"] + (b["x"] - a["x"]) * f
            v.heading = bearing_deg(a["y"], a["x"], b["y"], b["x"])

    # ---------------------------------------------------------------- queries
    def xy(self, v: Vehicle) -> Point:
        return self.proj.point(v.lat, v.lon)

    def path_ahead(self, v: Vehicle, meters: float) -> LineString | None:
        """Polyline (local metres) from the vehicle's position along its route for `meters`."""
        pts = [self.proj.to_xy(v.lat, v.lon)]
        left = meters
        e = v.edge()
        if e is None:
            return None
        L = self.G[e[0]][e[1]]["length"]
        left -= max(L - v.pos_m, 0)
        pts.append(self.proj.to_xy(self.G.nodes[e[1]]["y"], self.G.nodes[e[1]]["x"]))
        i = v.seg + 1
        while left > 0 and i + 1 < len(v.route):
            u, w = v.route[i], v.route[i + 1]
            pts.append(self.proj.to_xy(self.G.nodes[w]["y"], self.G.nodes[w]["x"]))
            left -= self.G[u][w]["length"]
            i += 1
        return LineString(pts) if len(pts) > 1 else None

    def remaining_route(self, v: Vehicle) -> list[str]:
        e = v.edge()
        return v.route[v.seg + 1:] if e else [v.route[-1]]

    # ------------------------------------------------------------- navigation
    def nav_state(self, vid: str, zone_ring: list | None = None) -> dict | None:
        """What the driver page needs for turn-by-turn: position, route ahead, next instruction, ETA."""
        v = self.vehicles.get(vid)
        if not v:
            return None
        e = v.edge()
        coords = [[round(v.lon, 6), round(v.lat, 6)]]
        dist_total, eta, instr, instr_dist, road = 0.0, 0.0, None, None, ""
        if e:
            d0 = self.G[e[0]][e[1]]
            road = d0.get("name", "")
            first = max(d0["length"] - v.pos_m, 0)
            dist_total, eta = first, first / max(roads.edge_speed_ms(d0), 1)
            for a, b in zip(v.route[v.seg + 1:], v.route[v.seg + 2:]):
                d = self.G[a][b]
                if instr is None and d.get("name", "").startswith("مخرج"):
                    instr, instr_dist = d["name"], dist_total
                dist_total += d["length"]
                eta += d["length"] / max(roads.edge_speed_ms(d), 1)
            for n in v.route[v.seg + 1:]:
                coords.append([round(self.G.nodes[n]["x"], 6), round(self.G.nodes[n]["y"], 6)])
        units = [{"id": u.id, "kind": u.kind, "lon": round(u.lon, 6), "lat": round(u.lat, 6)}
                 for u in self.vehicles.values()
                 if u.kind in ("ambulance", "fire_truck", "tanker") and u.state in ("responding", "on_scene", "burning")]
        return {"me": {"lon": round(v.lon, 6), "lat": round(v.lat, 6), "heading": round(v.heading, 1), "state": v.state,
                       "speed_kmh": round(v.speed_ms * 3.6) if v.state not in ("queued",) else 0},
                "route": coords, "road": road, "remaining_m": round(dist_total), "eta_s": round(eta),
                "next_exit": instr, "next_exit_m": round(instr_dist) if instr_dist is not None else None,
                "units": units, "zone": zone_ring}

    def snapshot(self) -> list[dict]:
        out = []
        for v in self.vehicles.values():
            lat, lon = v.lat, v.lon
            if v.state == "yielding":   # visual: pull to the right of the heading by ~7 m
                rad = math.radians(v.heading + 90)
                lat += 7 * math.cos(rad) / 110_540
                lon += 7 * math.sin(rad) / (111_320 * math.cos(math.radians(lat)))
            path = None
            if v.state in ("evacuating", "responding") or v.is_phone:
                ahead = self.remaining_route(v)[:40]
                path = [[round(lon, 6), round(lat, 6)]] + [[round(self.G.nodes[n]["x"], 6), round(self.G.nodes[n]["y"], 6)] for n in ahead]
            out.append(VehicleSnap(id=v.id, kind=v.kind, lon=round(lon, 6), lat=round(lat, 6),
                                   heading=round(v.heading, 1), state=v.state,
                                   is_phone=v.is_phone, path=path).model_dump(exclude_none=True))
        return out
