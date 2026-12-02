"""Runtime configuration. Every value can be overridden with an env var NAJDA_<NAME>."""
from __future__ import annotations

import os
from dataclasses import dataclass, field, fields


def _env(name: str, default):
    raw = os.getenv(f"NAJDA_{name.upper()}")
    if raw is None:
        return default
    if isinstance(default, bool):
        return raw.lower() in ("1", "true", "yes", "on")
    return type(default)(raw)


@dataclass
class Config:
    # --- simulation -------------------------------------------------------
    tick_hz: float = 5.0                 # sim steps per second
    broadcast_hz: float = 5.0            # dashboard refresh rate
    n_cars: int = 46
    graph_path: str = ""                 # GraphML from scripts/fetch_graph.py; empty = synthetic road
    seed: int = 7

    # --- agents -----------------------------------------------------------
    auto_approve: bool = False           # True = no human click needed (tests / rehearsal)
    corridor_lookahead_m: float = 1500.0 # how far ahead of the ambulance we clear the road
    corridor_width_m: float = 30.0       # half-width of the corridor buffer
    evac_lookahead_m: float = 600.0      # warn cars whose next N metres enter the hazard zone
    ble_range_m: float = 80.0            # simulated BLE range when "network down"

    # --- traffic model (simulation assumptions, shown on the dashboard) ----
    congestion_radius_m: float = 1200.0  # queue that builds up behind the incident
    congestion_factor: float = 0.30      # speed multiplier inside the queue
    corridor_factor: float = 0.85        # emergency speed multiplier when cars yield
    baseline_report_delay_s: float = 180.0  # ASSUMPTION: time until someone calls 123/180

    # --- LLM ----------------------------------------------------------------
    llm_model: str = "claude-sonnet-5-5"
    llm_timeout_s: float = 8.0
    narrate_with_llm: bool = True        # Arabic thoughts written by the LLM (falls back to templates)

    def __post_init__(self):
        for f in fields(self):
            setattr(self, f.name, _env(f.name, getattr(self, f.name)))

    @property
    def anthropic_key(self) -> str | None:
        return os.getenv("ANTHROPIC_API_KEY")


def load() -> Config:
    return Config()
