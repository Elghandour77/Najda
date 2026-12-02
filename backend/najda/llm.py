"""Thin wrapper around Claude. Every call has a deterministic fallback, so the demo never
depends on the internet in the hall. Set ANTHROPIC_API_KEY to turn the LLM on.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time

from .config import Config
from .models import HazardType, VlmVerdict

log = logging.getLogger("najda.llm")

NARRATOR_SYSTEM = (
    "أنت صوت تفكير نظام نجدة لإدارة طوارئ الطرق في مصر. "
    "اكتب سطر واحد بالعامية المصرية الواضحة (أقل من 22 كلمة) بيوصف القرار اللي الوكيل خده وسببه، "
    "بالأرقام اللي في الحقائق بس. ممنوع تخترع أرقام أو أماكن. من غير إيموجي ومن غير مقدمات."
)

VERIFY_SYSTEM = (
    "You verify road-camera alerts for an emergency system in Egypt. "
    "Look at the frame and answer ONLY with JSON: "
    '{"confirmed": bool, "hazard_type": "fuel_tanker_fire"|"vehicle_fire"|"collision"|"unknown", '
    '"confidence": 0..1, "description_ar": "<one short Egyptian-Arabic sentence>"}. '
    "confirmed=true only if you can see fire, heavy smoke, or a crash on the road."
)


class LLM:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.client = None
        self._down_until = 0.0      # circuit breaker: after a failed call, skip the LLM for a while
        if cfg.anthropic_key:
            try:
                from anthropic import AsyncAnthropic
                self.client = AsyncAnthropic(api_key=cfg.anthropic_key, max_retries=0, timeout=cfg.llm_timeout_s)
            except Exception as e:  # pragma: no cover
                log.warning("anthropic unavailable: %s", e)

    @property
    def online(self) -> bool:
        return self.client is not None and time.monotonic() >= self._down_until

    async def _complete(self, system: str, content, max_tokens: int = 200) -> str | None:
        if not self.client or time.monotonic() < self._down_until:
            return None
        try:
            msg = await asyncio.wait_for(
                self.client.messages.create(model=self.cfg.llm_model, max_tokens=max_tokens,
                                            system=system, messages=[{"role": "user", "content": content}]),
                timeout=self.cfg.llm_timeout_s)
            return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
        except Exception as e:
            log.warning("LLM call failed, using fallback for the next 60 s: %r", e)
            self._down_until = time.monotonic() + 60
            return None

    async def narrate(self, agent: str, facts: dict, fallback: str) -> str:
        """One Arabic line explaining an agent's decision. Falls back to the template."""
        if not (self.cfg.narrate_with_llm and self.client):
            return fallback
        out = await self._complete(NARRATOR_SYSTEM,
                                   f"الوكيل: {agent}\nالحقائق: {json.dumps(facts, ensure_ascii=False)}\n"
                                   f"صياغة مقترحة: {fallback}", max_tokens=120)
        lines = out.splitlines() if out else []
        return lines[0].strip() if lines and lines[0].strip() else fallback

    async def verify_frame(self, jpeg_b64: str, yolo_labels: list[str]) -> VlmVerdict | None:
        if not self.client:
            return None
        content = [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": jpeg_b64}},
            {"type": "text", "text": f"YOLO labels on this frame: {yolo_labels}. Verify."},
        ]
        out = await self._complete(VERIFY_SYSTEM, content, max_tokens=200)
        if not out:
            return None
        m = re.search(r"\{.*\}", out, re.S)
        if not m:
            return None
        try:
            j = json.loads(m.group(0))
            ht = j.get("hazard_type", "unknown")
            return VlmVerdict(confirmed=bool(j.get("confirmed")),
                              hazard_type=HazardType(ht) if ht in HazardType._value2member_map_ else HazardType.unknown,
                              confidence=float(j.get("confidence", 0)),
                              description_ar=str(j.get("description_ar", "")), source="claude")
        except Exception as e:
            log.warning("bad VLM json: %s (%s)", out, e)
            return None
