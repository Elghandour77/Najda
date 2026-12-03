"""Runtime configuration. Every value can be overridden with an env var NAJDA_<NAME>."""
from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path


def _load_dotenv() -> None:
    """KEY=VALUE lines from najda/.env or backend/.env (no extra dependency). Real env vars win."""
    here = Path(__file__).resolve().parent
    for p in (here.parent.parent / ".env", here.parent / ".env"):
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if v.strip() and not os.getenv(k.strip()):
                    os.environ[k.strip()] = v.strip().strip('"').strip("'")


_load_dotenv()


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
    live_wind: bool = True               # Open-Meteo wind in the server (tests run offline with the default wind)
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

    # --- Incident Commander (LLM) ----------------------------------------------
    llm_provider: str = "auto"           # auto | anthropic | gemini | openai | scripted
    llm_model: str = ""                  # empty = provider default (see llm_backend)
    llm_base_url: str = ""               # for openai-compatible servers (Groq, OpenRouter, Ollama ...)
    llm_reasoning: str = "low"           # Gemini thinking level via reasoning_effort
    llm_timeout_s: float = 30.0
    commander_max_steps: int = 10        # tool-use rounds per event before the commander must stop

    def __post_init__(self):
        for f in fields(self):
            setattr(self, f.name, _env(f.name, getattr(self, f.name)))

    def llm_backend(self) -> tuple[str, str, str, str]:
        """(kind, key, base_url, model). kind is 'anthropic', 'openai' or 'none'."""
        p = self.llm_provider.lower()
        ant, gem, oai = os.getenv("ANTHROPIC_API_KEY"), os.getenv("GEMINI_API_KEY"), os.getenv("OPENAI_API_KEY")
        if p == "scripted":
            return "none", "", "", ""
        if p in ("anthropic",) or (p == "auto" and ant):
            if ant:
                return "anthropic", ant, "", self.llm_model or "claude-sonnet-5-5"
        if p in ("gemini",) or (p == "auto" and gem):
            if gem:
                from .llm import GEMINI_BASE
                return "openai", gem, GEMINI_BASE, self.llm_model or "gemini-3.5-flash,gemini-3.5-flash-lite,gemini-3-flash-preview,gemini-3.1-flash-lite,gemini-flash-latest"
        if p in ("openai",) or (p == "auto" and oai):
            if oai:
                return "openai", oai, self.llm_base_url or "https://api.openai.com/v1", self.llm_model or "gpt-4o-mini"
        return "none", "", "", ""


def load() -> Config:
    return Config()
