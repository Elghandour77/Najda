"""Model access for the Incident Commander.

Two real back-ends, both called over plain HTTPS with httpx:
  * Anthropic Messages API (ANTHROPIC_API_KEY)
  * any OpenAI-compatible chat API (GEMINI_API_KEY uses Google's endpoint; OPENAI_API_KEY + NAJDA_LLM_BASE_URL
    covers Groq, OpenRouter, a local Ollama, ...)

Messages use one neutral format inside NAJDA:
  {"role": "user", "content": str}
  {"role": "assistant", "text": str, "tool_calls": [{"id", "name", "args"}], "raw": <provider message>}
  {"role": "tool", "id": str, "name": str, "content": str}

No key, or a failed call: `LLM.online` is False and the commander runs its scripted policy instead
(and says so on the dashboard). Nothing in the demo silently pretends to be a model.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass, field

import httpx

from .config import Config

log = logging.getLogger("najda.llm")

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
_LAST_GOOD: dict[str, str] = {}      # base url -> the model that answered last time (survives a demo reset)


@dataclass
class Reply:
    text: str = ""
    tool_calls: list[dict] = field(default_factory=list)   # [{"id", "name", "args"}]
    raw: dict | None = None                                 # provider message, echoed back verbatim


class LLM:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.kind, self.key, self.base, models = cfg.llm_backend()
        self.models = [m.strip() for m in models.split(",") if m.strip()]   # tried in order when one is overloaded
        good = _LAST_GOOD.get(self.base or self.kind)
        self.model = good if good in self.models else (self.models[0] if self.models else "")
        self._down_until = 0.0
        self.last_error: str | None = None
        self.calls = 0
        self.forced_off = False

    # ------------------------------------------------------------------ state
    @property
    def configured(self) -> bool:
        return self.kind != "none"

    @property
    def online(self) -> bool:
        return self.configured and not self.forced_off and time.monotonic() >= self._down_until

    @property
    def label(self) -> str:
        return f"{self.model}" if self.configured else "scripted policy (no model key)"

    def _fail(self, e: Exception | str):
        self.last_error = str(e)[:300]
        log.warning("LLM call failed, commander falls back to its scripted policy for 60 s: %s", self.last_error)
        self._down_until = time.monotonic() + 60

    # ------------------------------------------------------------------ chat with tools
    async def chat(self, system: str, messages: list[dict], tools: list[dict], max_tokens: int = 700) -> Reply | None:
        if not self.online:
            return None
        last = None
        for model in [self.model] + [m for m in self.models if m != self.model]:
            try:
                async with httpx.AsyncClient(timeout=self.cfg.llm_timeout_s) as c:
                    self.model = model
                    if self.kind == "anthropic":
                        r = await self._anthropic(c, system, messages, tools, max_tokens)
                    else:
                        r = await self._openai(c, system, messages, tools, max_tokens)
                self.calls += 1
                _LAST_GOOD[self.base or self.kind] = model
                return r
            except Exception as e:
                last = e
                if any(k in str(e) for k in ("HTTP 401", "HTTP 403")):
                    break                                   # bad key: no other model will work either
                log.warning("model %s failed (%s), trying the next one", model, (str(e) or repr(e))[:160])
        self._fail(last)
        return None

    async def _anthropic(self, c, system, messages, tools, max_tokens) -> Reply:
        out: list[dict] = []
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["content"]})
            elif m["role"] == "assistant":
                blocks = ([{"type": "text", "text": m["text"]}] if m.get("text") else []) + [
                    {"type": "tool_use", "id": t["id"], "name": t["name"], "input": t["args"]} for t in m["tool_calls"]]
                out.append({"role": "assistant", "content": blocks or [{"type": "text", "text": "."}]})
            else:   # tool result -> user turn of tool_result blocks (consecutive results share one turn)
                block = {"type": "tool_result", "tool_use_id": m["id"], "content": m["content"]}
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
        body = {"model": self.model, "max_tokens": max_tokens, "system": system, "messages": out,
                "tools": [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                          for t in tools]}
        resp = await c.post("https://api.anthropic.com/v1/messages", json=body,
                            headers={"x-api-key": self.key, "anthropic-version": "2023-06-01"})
        resp.raise_for_status()
        j = resp.json()
        text = "".join(b.get("text", "") for b in j["content"] if b["type"] == "text").strip()
        calls = [{"id": b["id"], "name": b["name"], "args": b.get("input") or {}}
                 for b in j["content"] if b["type"] == "tool_use"]
        return Reply(text=text, tool_calls=calls)

    async def _openai(self, c, system, messages, tools, max_tokens) -> Reply:
        out: list[dict] = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["content"]})
            elif m["role"] == "assistant":
                if m.get("raw"):
                    out.append(m["raw"])          # verbatim: keeps provider fields such as Gemini thought signatures
                else:
                    out.append({"role": "assistant", "content": m.get("text") or None,
                                "tool_calls": [{"id": t["id"], "type": "function",
                                                "function": {"name": t["name"], "arguments": json.dumps(t["args"])}}
                                               for t in m["tool_calls"]] or None})
            else:
                out.append({"role": "tool", "tool_call_id": m["id"], "content": m["content"]})
        body = {"model": self.model, "messages": out, "max_tokens": max_tokens,
                "tools": [{"type": "function", "function": t} for t in tools]}
        if self.base.startswith(GEMINI_BASE):
            body["reasoning_effort"] = self.cfg.llm_reasoning
        resp = await c.post(self.base.rstrip("/") + "/chat/completions", json=body,
                            headers={"Authorization": f"Bearer {self.key}"})
        if resp.status_code >= 400:
            raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
        msg = resp.json()["choices"][0]["message"]
        calls = []
        for tc in msg.get("tool_calls") or []:
            if not tc.get("id"):
                tc["id"] = "call_" + uuid.uuid4().hex[:8]
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append({"id": tc["id"], "name": tc["function"]["name"], "args": args})
        raw = {k: v for k, v in msg.items() if k in ("role", "content", "tool_calls", "extra_content")}
        raw["role"] = "assistant"
        return Reply(text=(msg.get("content") or "").strip(), tool_calls=calls, raw=raw)

    # ------------------------------------------------------------------ vision (frame verification)
    async def vision_json(self, system: str, prompt: str, jpeg_b64: str) -> dict | None:
        """Ask the model about one camera frame; expects a JSON object back."""
        if not self.online:
            return None
        try:
            async with httpx.AsyncClient(timeout=self.cfg.llm_timeout_s) as c:
                if self.kind == "anthropic":
                    body = {"model": self.model, "max_tokens": 300, "system": system, "messages": [{"role": "user", "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": jpeg_b64}},
                        {"type": "text", "text": prompt}]}]}
                    resp = await c.post("https://api.anthropic.com/v1/messages", json=body,
                                        headers={"x-api-key": self.key, "anthropic-version": "2023-06-01"})
                    resp.raise_for_status()
                    text = "".join(b.get("text", "") for b in resp.json()["content"] if b["type"] == "text")
                else:
                    body = {"model": self.model, "max_tokens": 400, "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": [{"type": "text", "text": prompt},
                                                     {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + jpeg_b64}}]}]}
                    if self.base.startswith(GEMINI_BASE):
                        body["reasoning_effort"] = self.cfg.llm_reasoning
                    resp = await c.post(self.base.rstrip("/") + "/chat/completions", json=body,
                                        headers={"Authorization": f"Bearer {self.key}"})
                    if resp.status_code >= 400:
                        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
                    text = resp.json()["choices"][0]["message"].get("content") or ""
            self.calls += 1
            s, e = text.find("{"), text.rfind("}")
            return json.loads(text[s:e + 1]) if s >= 0 and e > s else None
        except Exception as e:      # a failed image call does not switch the commander off; verify falls back to rules
            self.last_error = str(e)[:300]
            log.warning("vision call failed: %s", self.last_error)
            return None
