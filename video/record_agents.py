"""Record one short clip per agent from /showcase, then stitch them into one demo video.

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


def trigger():
    """Use the REAL detection from vision/render_detection.py when it exists, else the scripted one."""
    meta_p = MEDIA / "camera_meta.json"
    if meta_p.exists():
        import json
        meta = json.loads(meta_p.read_text())
        cam = next(p for p in httpx.get(API + "/api/map").json()["pois"] if p["kind"] == "camera")
        if meta.get("boxes"):
            httpx.post(API + "/api/detections", json={"camera_id": meta.get("camera_id", cam["name"]), "lat": cam["lat"], "lon": cam["lon"],
                       "boxes": meta["boxes"], "frame_jpeg_b64": meta.get("frame_jpeg_b64")}, timeout=10)
            return
    post("/api/scenario/trigger")


# (scene, seconds, [(at_s, action)])  actions: "trigger", "approve", "press", "go", "close", "netdown", "netup"
SCENES = [
    ("detect", 14, [(5.0, "trigger")]),
    ("verify", 14, [(1.5, "trigger")]),
    ("triage", 15, [(1.5, "trigger")]),
    ("dispatch", 19, [(1.5, "trigger"), (8.0, "press")]),
    ("corridor", 22, [(1.0, "go"), (2.0, "trigger"), (2.6, "approve")]),
    ("evac", 22, [(1.0, "go"), (2.0, "trigger"), (2.6, "approve")]),
    ("orchestrator", 22, [(1.0, "trigger"), (1.6, "approve"), (7.0, "close"), (14.0, "netdown")]),
]


async def record(p, scene, seconds, actions):
    post("/api/reset"); post("/api/sim/speed", speed=1.6)
    b = await launch(p)
    ctx = await b.new_context(viewport={"width": 1920, "height": 1080}, record_video_dir=str(RAW / scene),
                              record_video_size={"width": 1920, "height": 1080})
    page = await ctx.new_page()
    await page.goto(f"{API}/showcase?scene={scene}")
    await page.wait_for_timeout(1200)                 # let the map settle (trimmed later)
    t = 0.0
    for at, act in sorted(actions):
        await page.wait_for_timeout(int((at - t) * 1000)); t = at
        if act == "trigger": trigger()
        elif act == "approve": post("/api/operator/approve")
        elif act == "press": await page.evaluate("window.pressApprove()")
        elif act == "go": await page.frame_locator("#phoneFrame").locator("#go").click()
        elif act == "close": await close_on_ambulance_route(page)
        elif act == "netdown": post("/api/operator/network", down=True)
        elif act == "netup": post("/api/operator/network", down=False)
    await page.wait_for_timeout(int((seconds - t) * 1000))
    await ctx.close(); await b.close()
    webm = next((RAW / scene).glob("*.webm"))
    mp4 = OUT / f"{scene}.mp4"
    # drop the first 1.2 s (page load), fade in/out
    subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-ss", "1.2", "-i", str(webm),
                    "-vf", f"fade=t=in:st=0:d=0.4,fade=t=out:st={seconds - 0.5:.2f}:d=0.5,fps=30",
                    "-t", str(seconds), "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", str(mp4)], check=True)
    return mp4


async def main():
    shutil.rmtree(RAW, ignore_errors=True); OUT.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[1:])
    clips = []
    async with async_playwright() as p:
        for scene, secs, acts in SCENES:
            if only and scene not in only:
                clips.append(OUT / f"{scene}.mp4"); continue
            print("recording", scene); clips.append(await record(p, scene, secs, acts))
    post("/api/reset")
    lst = OUT / "list.txt"
    lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips if c.exists()))
    subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(OUT / "agents_demo.mp4")], check=True)
    print("done:", OUT / "agents_demo.mp4")


if __name__ == "__main__":
    asyncio.run(main())
