"""ONE command for the real demo video (Windows / macOS / Linux):

    python tools_make_real_demo.py --video media/fire.mp4

1. downloads Cairo's Ring Road + real fire stations/hospitals from OpenStreetMap
2. runs real AI detection (YOLO-World) on your fire video and renders the boxes
3. starts NAJDA on the real roads
4. records one clip per agent over satellite imagery and stitches them: video/out/agents_demo.mp4
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

import urllib.request

ROOT = Path(__file__).resolve().parent
PY = sys.executable


def run(*args, **kw):
    print(">", " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), check=True, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", help="real fire footage (mp4). Default: first .mp4 in media/")
    ap.add_argument("--lat", default="30.1150"); ap.add_argument("--lon", default="31.2200")
    ap.add_argument("--skip-install", action="store_true")
    a = ap.parse_args()

    if not a.skip_install:
        run(PY, "-m", "pip", "install", "-q", "-r", ROOT / "backend" / "requirements.txt",
            "osmnx", "ultralytics", "opencv-python", "playwright", "imageio-ffmpeg")
        run(PY, "-m", "pip", "install", "-q", "https://github.com/ultralytics/CLIP/archive/refs/heads/main.zip")   # no git needed
        run(PY, "-m", "playwright", "install", "chromium")

    graph = ROOT / "backend" / "data" / "real_road.graphml"
    run(PY, ROOT / "backend" / "scripts" / "build_real_road.py", "--lat", a.lat, "--lon", a.lon, "--out", graph)

    video = Path(a.video) if a.video else next((ROOT / "media").glob("*.mp4"), None)
    if video and video.exists():
        run(PY, ROOT / "vision" / "render_detection.py", "--video", video, cwd=ROOT / "vision")
    else:
        print("!! no fire video found (put one in media/): the camera scenes will use the illustration")

    env = dict(os.environ, NAJDA_GRAPH_PATH=str(graph))
    server = subprocess.Popen([PY, "-m", "uvicorn", "najda.server:app", "--port", "8000"], cwd=ROOT / "backend", env=env)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen("http://localhost:8000/api/health", timeout=2); break
            except Exception:
                time.sleep(1)
        run(PY, ROOT / "video" / "record_agents.py")
        print("\nDONE ->", ROOT / "video" / "out" / "agents_demo.mp4")
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
