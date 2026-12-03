"""Headless run of the full scenario (no server, no browser). Used by the CLI and the tests.

    python -m najda.runner                # 240 simulated seconds, prints the agents' thoughts
    python -m najda.runner --close-road   # also closes a road on the ambulance's way at t=40 s
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Awaitable, Callable

from . import roads
from .config import Config
from .orchestrator import MemoryBus, Orchestrator
from .sim import Simulation

Action = Callable[[Orchestrator], Awaitable[None]]


async def run_headless(seconds: float = 240, cfg: Config | None = None, trigger_at: float = 3.0,
                       actions: dict[float, Action] | None = None, verbose: bool = False):
    cfg = cfg or Config()
    cfg.auto_approve = True
    sim = Simulation(roads.get_graph(cfg.graph_path), cfg)
    bus = MemoryBus()
    orch = Orchestrator(sim, bus, cfg)
    pending = dict(sorted((actions or {}).items()))
    dt = 1.0 / cfg.tick_hz
    next_tick, triggered, shown = 1.0, False, 0
    while sim.t < seconds:
        sim.step(dt)
        if not triggered and sim.t >= trigger_at:
            triggered = True
            await orch.on_detection(orch.scripted_detection())
        for t_at in [t for t in pending if t <= sim.t]:
            await pending.pop(t_at)(orch)
        if sim.t >= next_tick:
            next_tick += 1.0
            await orch.tick()
        if verbose:
            for th in orch.thoughts[shown:]:
                print(f"[t={th.data.get('sim_t', 0):6.1f}s] {th.agent:<10} {th.kind:<11} {th.text_ar}")
            shown = len(orch.thoughts)
    return orch, bus


async def close_on_route(orch: Orchestrator):
    """Close the first main-road edge ahead of the first responding ambulance."""
    for u in orch.incident.dispatch.units:
        v = orch.sim.vehicles[u.unit_id]
        if v.state != "responding":
            continue
        rest = orch.sim.remaining_route(v)
        for a, b in zip(rest, rest[1:]):
            if orch.sim.G[a][b].get("main") and b != orch.sim.incident_node:
                na, nb = orch.sim.G.nodes[a], orch.sim.G.nodes[b]
                await orch.close_road((na["y"] + nb["y"]) / 2, (na["x"] + nb["x"]) / 2)
                return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=240)
    ap.add_argument("--close-road", action="store_true")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    actions = {40.0: close_on_route} if a.close_road else None
    orch, bus = asyncio.run(run_headless(a.seconds, actions=actions, verbose=True))
    inc = orch.incident
    print("\n--- summary ---")
    print("status:", inc.status.value)
    if inc.metrics:
        m = inc.metrics
        print(f"simulation: without NAJDA ~{m.baseline_total_s/60:.1f} min | with NAJDA ~{m.najda_total_s/60:.1f} min"
              f" | actual arrival {m.actual_arrival_s}s")
    print("alerts:", len(orch.alerts), "| phones:", {k: len(v) for k, v in bus.vehicle_msgs.items() if k.startswith('phone')})


if __name__ == "__main__":
    main()
