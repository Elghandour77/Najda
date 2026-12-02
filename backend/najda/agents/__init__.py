"""The NAJDA agents.

Each agent is a small module with plain functions that read the shared IncidentState and the
simulation, decide, and explain the decision in one Arabic line through `ctx.think(...)`.
The orchestrator (../orchestrator.py) decides which agent runs when.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Awaitable, Callable

from ..config import Config
from ..llm import LLM
from ..models import Alert
from ..sim import Simulation

ThinkFn = Callable[..., Awaitable[None]]
AlertFn = Callable[[Alert], Awaitable[None]]


@dataclass
class Ctx:
    sim: Simulation
    llm: LLM
    cfg: Config
    think: ThinkFn            # await ctx.think(agent, text_ar, level="info", data={}, facts=None)
    send_alert: AlertFn
    network_down: bool = False
