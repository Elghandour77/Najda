"""End-to-end check on a real machine (real model, real map tiles). Prints PASS/FAIL per item and writes
video/out/check/report.json. Backend must be running on :8000.

    python video/full_check.py
"""
import asyncio, json, time
from pathlib import Path
import httpx
from playwright.async_api import async_playwright

API = "http://localhost:8000"
OUT = Path(__file__).parent / "out" / "check"
RESULTS = []


def rec(name, ok, detail=""):
    RESULTS.append({"check": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + ("  | " + str(detail)[:300] if detail else ""), flush=True)


def st():
    return httpx.get(API + "/api/state", timeout=10).json()


def tools_called(s):
    return [t["data"].get("tool") for t in s["thoughts"] if t.get("kind") == "tool_call"]


def modes(s):
    return sorted({t["data"].get("mode") for t in s["thoughts"] if t["agent"] == "commander" and t.get("kind") == "say"} - {None})


async def until(check, timeout):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if check(st()):
                return round(time.time() - t0, 1)
        except Exception:
            pass
        await asyncio.sleep(0.5)
    return None


def cam():
    return next(p for p in httpx.get(API + "/api/map").json()["pois"] if p["kind"] == "camera")


async def scenario_false_alarm():
    httpx.post(API + "/api/reset")
    c = cam()
    httpx.post(API + "/api/detections", json={"camera_id": "CAM-TEST", "lat": c["lat"], "lon": c["lon"],
                                             "boxes": [{"label": "car", "conf": 0.9}]}, timeout=20)
    t = await until(lambda s: s["incident"] and s["incident"]["status"] in ("false_alarm", "awaiting_approval"), 150)
    s = st()
    status = s["incident"]["status"] if s["incident"] else None
    rec("false alarm: commander dismisses a car-only alert and moves nobody", status == "false_alarm" and "propose_dispatch" not in tools_called(s),
        f"status={status} in {t}s, tools={tools_called(s)}, mode={modes(s)}")


async def scenario_full():
    httpx.post(API + "/api/reset")
    httpx.post(API + "/api/scenario/trigger")
    t = await until(lambda s: s["incident"] and s["incident"]["status"] == "awaiting_approval", 180)
    s = st()
    inc = s["incident"]
    rec("tanker: plan ready and waiting for a human", t is not None, f"{t}s, mode={modes(s)}")
    if not inc or not inc.get("dispatch"):
        rec("tanker: dispatch plan exists", False); return
    units = inc["dispatch"]["units"]
    rec("tanker: plan covers ERG rule (2 fire + 2 ambulance)", sum(u["unit_type"] == "fire_truck" for u in units) >= 2 and sum(u["unit_type"] == "ambulance" for u in units) >= 2,
        [u["unit_id"] for u in units])
    rec("tanker: zone is 800 m (ERG Guide 128)", inc["triage"] and inc["triage"]["isolation_radius_m"] == 800, inc["triage"] and inc["triage"]["rule_source"])
    order = tools_called(s)
    rec("tanker: verify before zone before dispatch", "verify_frame" in order and order.index("verify_frame") < order.index("set_hazard_zone") < order.index("propose_dispatch"), order)
    httpx.post(API + "/api/operator/approve")
    t = await until(lambda s: s["incident"]["status"] in ("dispatched", "on_scene"), 10)
    rec("tanker: units move only after approval", t is not None)
    await asyncio.sleep(8)
    s = st()
    rec("controllers: cars told to move right", any(a["kind"] == "yield_right" for a in s["alerts"]), len(s["alerts"]))
    rec("controllers: cars sent to an exit", any(a["kind"] == "evacuate" for a in s["alerts"]))
    t = await until(lambda s: "notify_hospital" in tools_called(s), 60)
    rec("commander: hospital pre-alert after approval", t is not None)
    # road closure on an ambulance route
    s = st()
    u = next((x for x in s["incident"]["dispatch"]["units"] if x["unit_type"] == "ambulance" and not x["arrived"]), None)
    if u and len(u["route"]) > 3:
        k = min(3, len(u["route"]) - 2); a, b = u["route"][k], u["route"][k + 1]
        httpx.post(API + "/api/operator/close_road", json={"lat": (a[1] + b[1]) / 2, "lon": (a[0] + b[0]) / 2})
        t = await until(lambda s: tools_called(s).count("replan_routes") >= 1, 90)
        rec("re-planning: road closed -> commander calls replan_routes", t is not None, f"{t}s")
    else:
        rec("re-planning: road closed -> commander calls replan_routes", False, "no route to close")
    n0 = len(st()["alerts"])
    httpx.post(API + "/api/operator/network", json={"down": True})
    await asyncio.sleep(15)
    s = st()
    new = s["alerts"][n0:]
    rec("network down: only BLE alerts, within range", all(a["channel"] == "ble" and a["distance_m"] <= 80 for a in new if a["kind"] == "yield_right"),
        f"{len(new)} new alerts, channels={sorted({a['channel'] for a in new})}")
    t = await until(lambda s: s["incident"]["status"] == "on_scene", 240)
    rec("first unit reaches the scene", t is not None, f"+{t}s after the network test")
    s = st()
    rec("commander ran on the real model", "llm" in modes(s), f"modes={modes(s)}, health={httpx.get(API + '/api/health').json()}")
    (OUT / "tanker_thoughts.json").write_text(json.dumps([(t["agent"], t["kind"], t["text_ar"]) for t in s["thoughts"]], ensure_ascii=False, indent=0), encoding="utf-8")


async def pages():
    async with async_playwright() as p:
        try:
            b = await p.chromium.launch(channel="chrome")
        except Exception:
            b = await p.chromium.launch()
        urls = ["/driver?vid=phone-1", "/cairo"] + [f"/showcase?scene={x}" for x in
                                                     ("detect", "verify", "zone", "dispatch", "corridor", "evac", "replan")]
        for u in urls:
            pg = await b.new_page(viewport={"width": 1600, "height": 900})
            errs = []
            pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: errs.append(str(e)))
            await pg.goto(API + u); await pg.wait_for_timeout(5000)
            await pg.screenshot(path=str(OUT / (u.strip("/").replace("?", "_").replace("=", "-") + ".png")))
            rec(f"page loads without JS errors: {u}", not errs, errs[:3])
            await pg.close()
        await b.close()


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    h = httpx.get(API + "/api/health").json()
    rec("server up", h.get("ok"), h)
    httpx.post(API + "/api/commander/mode", json={"mode": "auto"})
    await pages()
    await scenario_false_alarm()
    await scenario_full()
    httpx.post(API + "/api/reset")
    (OUT / "report.json").write_text(json.dumps(RESULTS, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{sum(r['ok'] for r in RESULTS)}/{len(RESULTS)} checks passed")


asyncio.run(main())
