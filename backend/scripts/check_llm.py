"""Check that the Incident Commander can reach its model: one tool call, and the model list if that fails."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx  # noqa: E402

from najda.config import Config  # noqa: E402
from najda.llm import LLM  # noqa: E402


async def main():
    cfg = Config()
    llm = LLM(cfg)
    print("backend:", llm.kind, "| model:", llm.model or "-", flush=True)
    if not llm.configured:
        print("NO KEY: put GEMINI_API_KEY=... in najda\\.env")
        return
    r = await llm.chat("Answer in one short Egyptian-Arabic line, then call the tool.",
                       [{"role": "user", "content": "قول أهلا واطلب حالة الريح."}],
                       [{"name": "get_wind", "description": "current wind", "parameters": {"type": "object", "properties": {}}}])
    if r:
        print("OK  text:", r.text, "| tool calls:", [c["name"] for c in r.tool_calls], flush=True)
        return
    print("FAILED:", llm.last_error, flush=True)
    if llm.kind == "openai":
        async with httpx.AsyncClient(timeout=20) as c:
            resp = await c.get(llm.base.rstrip("/") + "/models", headers={"Authorization": f"Bearer {llm.key}"})
            print("models status", resp.status_code)
            try:
                names = [m["id"] for m in resp.json().get("data", [])]
                print("models:", json.dumps([n for n in names if "flash" in n or "pro" in n]))
            except Exception:
                print(resp.text[:500])


asyncio.run(main())
