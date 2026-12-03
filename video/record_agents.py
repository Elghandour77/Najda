"""Record one short clip per scene from /showcase, then stitch them into one demo video.

    python video/record_agents.py            # backend must be running on :8000
Needs: pip install playwright httpx && playwright install chromium   (or set CHROME=/path/to/chrome), and ffmpeg.
Output: video/out/agents_demo.mp4 (+ one mp4 per agent)
"""
import asyncio, os, shutil, subprocess, sys
from pathlib import Path
import httpx
from playwright.async_api import async_playwright

API = os.getenv("NAJDA_API", "http://localhost:8000")
OUT = Path(__file__).parent / "out"
RAW = OUT / "raw"
CHROME = os.getenv("CHROME")  # optional: path to a Chrome binary


def ffmpeg_bin() -> str:
    """ffmpeg from PATH, or the one bundled with `pip install imageio-ffmpeg` (Windows-friendly)."""
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


async def launch(p):
    args = ["--no-sandbox", "--autoplay-policy=no-user-gesture-required"]
    if CHROME:
        return await p.chromium.launch(executable_path=CHROME, args=args)
    try:
        return await p.chromium.launch(channel="chrome", args=args)     # the user's installed Chrome
    except Exception:
        return await p.chromium.launch(args=args)                       # playwright's own Chromium


def post(path, **json):
    return httpx.post(API + path, json=json or None, timeout=10)


async def close_on_ambulance_route(_page):
    st = httpx.get(API + "/api/state").json()["incident"]
    u = next((x for x in st["dispatch"]["units"] if x["unit_type"] == "ambulance" and not x["arrived"]), st["dispatch"]["units"][0])
    k = min(5, len(u["route"]) - 2)
    a, b = u["route"][k], u["route"][k + 1]
    post("/api/operator/close_road", lat=(a[1] + b[1]) / 2, lon=(a[0] + b[0]) / 2)


MEDIA = Path(__file__).resolve().parents[1] / "backend" / "najda" / "static" / "media"


def trigger(real: bool = True):
    """real=True: the REAL detection from vision/render_detection.py (stock truck-fire clip) when it exists.
    real=False: the simulated scenario alert (fuel tanker on the Ring Road, no frame)."""
    meta_p = MEDIA / "camera_meta.json"
    if real and meta_p.exists():
        import json
        meta = json.loads(meta_p.read_text())
        cam = next(p for p in httpx.get(API + "/api/map").json()["pois"] if p["kind"] == "camera")
        if meta.get("boxes"):
            httpx.post(API + "/api/detections", json={"camera_id": meta.get("camera_id", cam["name"]), "lat": cam["lat"], "lon": cam["lon"],
                       "boxes": meta["boxes"], "frame_jpeg_b64": meta.get("frame_jpeg_b64")}, timeout=10)
            return
    post("/api/scenario/trigger")


# (scene, commander mode, steps). Steps run in order:
#   ("sleep", s) | ("trigger",) | ("until_tool", name, timeout) | ("until_status", status, timeout)
#   ("press",) on-screen approve click | ("approve",) | ("go",) phone starts driving | ("close",) | ("netdown",)
# The commander's real model ("auto") is used where its decisions are on screen; the controller scenes don't show
# the commander, so they use the scripted policy to save model quota.
SCENES = [
    ("detect",   "scripted", [("sleep", 4), ("trigger",), ("sleep", 10)]),
    ("verify",   "auto",     [("sleep", 1.5), ("trigger",), ("until_tool", "verify_frame", 60), ("sleep", 7)]),
    ("zone",     "auto",     [("sleep", 1), ("trigger",), ("until_tool", "set_hazard_zone", 90), ("sleep", 9)]),
    ("dispatch", "auto",     [("sleep", 1), ("trigger",), ("until_status", "awaiting_approval", 120), ("sleep", 4), ("press",),
                              ("until_tool", "notify_hospital", 60), ("sleep", 6)]),
    ("corridor", "scripted", [("sleep", 1), ("go",), ("sleep", 1), ("trigger",), ("until_status", "awaiting_approval", 30),
                              ("approve",), ("sleep", 30)]),
    ("evac",     "scripted", [("sleep", 1), ("go",), ("sleep", 1), ("trigger",), ("until_status", "awaiting_approval", 30),
                              ("approve",), ("sleep", 30)]),
    ("replan",   "auto",     [("sleep", 1), ("trigger",), ("until_status", "awaiting_approval", 120), ("approve",), ("sleep", 5),
                              ("close",), ("until_tool", "replan_routes", 60), ("sleep", 7), ("netdown",), ("sleep", 10)]),
]


def _state():
    return httpx.get(API + "/api/state", timeout=10).json()


async def _until(page, check, timeout):
    t0 = asyncio.get_event_loop().time()
    while asyncio.get_event_loop().time() - t0 < timeout:
        try:
            if check(_state()):
                return True
        except Exception:
            pass
        await page.wait_for_timeout(500)
    print("   (timed out waiting)")
    return False


async def record(p, scene, mode, steps):
    post("/api/commander/mode", mode=mode)
    post("/api/reset"); post("/api/sim/speed", speed=1.0)
    b = await launch(p)
    ctx = await b.new_context(viewport={"width": 1920, "height": 1080}, record_video_dir=str(RAW / scene),
                              record_video_size={"width": 1920, "height": 1080})
    page = await ctx.new_page()
    await page.goto(f"{API}/showcase?scene={scene}")
    await page.wait_for_timeout(1500)                 # let the map settle (trimmed later)
    for st in steps:
        act = st[0]
        if act == "sleep": await page.wait_for_timeout(int(st[1] * 1000))
        elif act == "trigger": trigger(real=scene in ("detect", "verify"))
        elif act == "approve": post("/api/operator/approve")
        elif act == "press": await page.evaluate("window.pressApprove()")
        elif act == "go": await page.frame_locator("#phoneFrame").locator("#go").click()
        elif act == "close": await close_on_ambulance_route(page)
        elif act == "netdown": post("/api/operator/network", down=True)
        elif act == "until_tool":
            await _until(page, lambda s: any(t.get("kind") == "tool_result" and t["data"].get("tool") == st[1] for t in s["thoughts"]), st[2])
        elif act == "until_status":
            await _until(page, lambda s: s["incident"] and s["incident"]["status"] == st[1], st[2])
    await ctx.close(); await b.close()
    webm = next((RAW / scene).glob("*.webm"))
    try:
        ff = ffmpeg_bin()
    except Exception:
        print("   no ffmpeg here: keeping", webm)
        return webm
    mp4 = OUT / f"{scene}.mp4"
    subprocess.run([ff, "-y", "-loglevel", "error", "-ss", "1.5", "-i", str(webm), "-vf", "fps=30",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", str(mp4)], check=True)
    return mp4


async def main():
    shutil.rmtree(RAW, ignore_errors=True); OUT.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[1:])
    clips = []
    async with async_playwright() as p:
        for scene, mode, steps in SCENES:
            if only and scene not in only:
                continue
            print("recording", scene, flush=True); clips.append(await record(p, scene, mode, steps))
            st = httpx.get(API + "/api/health").json()
            print("   commander:", st.get("commander"), st.get("model"), "| model calls so far:", st.get("llm_calls"),
                  "| last error:", st.get("llm_error"), flush=True)
    post("/api/commander/mode", mode="auto"); post("/api/reset")
    if any(c.suffix == ".webm" for c in clips):
        print("clips (webm) in", RAW); return
    lst = OUT / "list.txt"
    lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips if c.exists()))
    subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(OUT / "agents_demo.mp4")], check=True)
    print("done:", OUT / "agents_demo.mp4")


if __name__ == "__main__":
    asyncio.run(main())
