"""Proof run with the real model: screenshots + the commander's full log (for the proposal).

    python video/proof_shots.py        # backend running on :8000 with a model key in .env
Writes video/out/proof/*.png and proof_log.json
"""
import asyncio, json, time
from pathlib import Path
import httpx
from playwright.async_api import async_playwright

API = "http://localhost:8000"
OUT = Path(__file__).parent / "out" / "proof"
MEDIA = Path(__file__).resolve().parents[1] / "backend" / "najda" / "static" / "media"


def state():
    return httpx.get(API + "/api/state", timeout=10).json()


async def wait(pg, check, timeout):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if check(state()):
                return True
        except Exception:
            pass
        await pg.wait_for_timeout(500)
    return False


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    log = {}
    httpx.post(API + "/api/commander/mode", json={"mode": "auto"})
    async with async_playwright() as p:
        try:
            b = await p.chromium.launch(channel="chrome")
        except Exception:
            b = await p.chromium.launch()
        # 1) real detection on the stock clip -> vision check
        httpx.post(API + "/api/reset")
        pg = await b.new_page(viewport={"width": 1920, "height": 1080})
        await pg.goto(API + "/showcase?scene=verify"); await pg.wait_for_timeout(4000)
        meta = json.loads((MEDIA / "camera_meta.json").read_text())
        cam = next(x for x in httpx.get(API + "/api/map").json()["pois"] if x["kind"] == "camera")
        t0 = time.time()
        httpx.post(API + "/api/detections", json={"camera_id": meta["camera_id"], "lat": cam["lat"], "lon": cam["lon"],
                                                 "boxes": meta["boxes"], "frame_jpeg_b64": meta["frame_jpeg_b64"]}, timeout=20)
        ok = await wait(pg, lambda s: any(t.get("kind") == "tool_result" and t["data"].get("tool") == "verify_frame" for t in s["thoughts"]), 90)
        await pg.wait_for_timeout(4000)
        await pg.screenshot(path=str(OUT / "verify.png"))
        done = await wait(pg, lambda s: s["incident"] and s["incident"]["status"] in ("awaiting_approval", "false_alarm"), 150)
        st = state()
        log["real_clip"] = {"seconds_to_plan": round(time.time() - t0, 1), "status": st["incident"]["status"] if st["incident"] else None,
                            "health": httpx.get(API + "/api/health").json(),
                            "thoughts": [(t["agent"], t["kind"], t["text_ar"], t["data"].get("mode")) for t in st["thoughts"]]}
        await pg.close()
        # 2) simulated tanker alert -> plan -> screenshot at approval
        httpx.post(API + "/api/reset")
        pg = await b.new_page(viewport={"width": 1920, "height": 1080})
        await pg.goto(API + "/showcase?scene=dispatch"); await pg.wait_for_timeout(5000)
        t0 = time.time()
        httpx.post(API + "/api/scenario/trigger")
        await wait(pg, lambda s: s["incident"] and s["incident"]["status"] == "awaiting_approval", 150)
        t_plan = round(time.time() - t0, 1)
        await pg.wait_for_timeout(6000)
        await pg.screenshot(path=str(OUT / "dispatch.png"))
        await pg.evaluate("window.pressApprove()")
        await wait(pg, lambda s: any(t.get("kind") == "tool_result" and t["data"].get("tool") == "notify_hospital" for t in s["thoughts"]), 60)
        st = state()
        log["tanker"] = {"seconds_to_plan": t_plan, "status": st["incident"]["status"], "health": httpx.get(API + "/api/health").json(),
                         "thoughts": [(t["agent"], t["kind"], t["text_ar"], t["data"].get("mode")) for t in st["thoughts"]]}
        await pg.close(); await b.close()
    (OUT / "proof_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    print("done", {k: (v["status"], v["seconds_to_plan"], v["health"].get("commander"), v["health"].get("model"), v["health"].get("llm_error")) for k, v in log.items()})


asyncio.run(main())
