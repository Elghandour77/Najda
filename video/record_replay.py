"""Record one real run for the web demo (docs/demo, GitHub Pages). Backend must be running on :8000.

    python video/record_replay.py            -> dashboard/public/replay.json

It resets the backend, triggers the tanker scenario, records every WebSocket message the dashboard would get,
approves the plan a few seconds after it is ready (that is where the web demo waits for the visitor's click),
speeds the simulation up after approval so the units arrive within about a minute, and stops after arrival.
Nothing is edited: the file is exactly what the backend sent, with coordinates rounded to 5 decimals.
"""
import asyncio
import json
import time
from pathlib import Path

import httpx
import websockets

API = "http://localhost:8000"
OUT = Path(__file__).resolve().parents[1] / "dashboard" / "public" / "replay.json"
SPEED_AFTER_APPROVAL = 3.0


def slim(msg: dict) -> dict:
    if msg.get("type") == "sim.tick":
        for v in msg["vehicles"]:
            v["lon"], v["lat"] = round(v["lon"], 5), round(v["lat"], 5)
            v.pop("heading", None)
    return msg


async def main():
    httpx.post(API + "/api/sim/speed", json={"speed": 1.0}, timeout=10)
    httpx.post(API + "/api/reset", timeout=30)
    await asyncio.sleep(2)
    health = httpx.get(API + "/api/health", timeout=10).json()
    mapdata = httpx.get(API + "/api/map", timeout=30).json()
    events, approve_at, status, t0 = [], None, None, None
    arrived_at = None
    async with websockets.connect(API.replace("http", "ws") + "/ws?role=dashboard", max_size=None) as ws:
        hello = json.loads(await ws.recv())
        first_tick = None
        while first_tick is None:
            m = json.loads(await ws.recv())
            if m["type"] == "sim.tick":
                first_tick = slim(m)
        httpx.post(API + "/api/scenario/trigger", timeout=10)
        t0 = time.time()
        print("triggered", flush=True)
        while True:
            m = json.loads(await asyncio.wait_for(ws.recv(), 30))
            dt = round(time.time() - t0, 2)
            if m["type"] == "reset":
                continue
            events.append([dt, slim(m)])
            if m["type"] == "incident.update" and m["incident"]:
                s = m["incident"]["status"]
                if s != status:
                    status = s
                    print(f"{dt:6.1f}s  {s}", flush=True)
                if s == "awaiting_approval" and approve_at is None:
                    approve_at = -1                       # approve 3 s later
                    ready_t = dt
                if s == "on_scene" and arrived_at is None:
                    arrived_at = dt
            if approve_at == -1 and dt - ready_t >= 3:
                approve_at = len(events)                  # the web demo pauses here until the visitor approves
                httpx.post(API + "/api/sim/speed", json={"speed": SPEED_AFTER_APPROVAL}, timeout=10)
                httpx.post(API + "/api/operator/approve", timeout=10)
                print(f"{dt:6.1f}s  approved (speed x{SPEED_AFTER_APPROVAL:g})", flush=True)
            if arrived_at is not None and dt - arrived_at > 20:
                break
            if dt > 420:
                print("timeout: stopping the recording", flush=True)
                break
    httpx.post(API + "/api/sim/speed", json={"speed": 1.0}, timeout=10)
    llm_used = any(e[1]["type"] == "agent.thought" and e[1]["thought"]["agent"] == "commander"
                   and e[1]["thought"].get("data", {}).get("mode") == "llm" for e in events)
    out = {"meta": {"recorded_at": time.strftime("%Y-%m-%d %H:%M"), "model": health.get("model"),
                    "commander": "llm" if llm_used else "scripted", "speed_after_approval": SPEED_AFTER_APPROVAL},
           "map": mapdata, "hello": hello, "first_tick": first_tick, "approve_index": approve_at, "events": events}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"saved {OUT} ({OUT.stat().st_size / 1e6:.1f} MB, {len(events)} events, commander={out['meta']['commander']}, "
          f"model={out['meta']['model']})", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
