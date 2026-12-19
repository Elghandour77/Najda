"""The laptop as the in-car unit: listens over Bluetooth, runs the same filter and tree as the ESP32, and beeps.
It also serves the NAJDA-RF dashboard at http://127.0.0.1:8765/dashboard/ and streams every packet to it live.

    pip install bleak websockets
    python rf/tools/laptop_car_unit.py              # live
    python rf/tools/laptop_car_unit.py --debug      # also list every Bluetooth device heard (to find the iPhone)
    python rf/tools/laptop_car_unit.py --distance 5 --seconds 30   # record a static run for calibrate.py

The ambulance can be the ESP32 beacon, Android nRF Connect (manufacturer data), or an iPhone with nRF Connect
advertising the local name NJD-A1 (iPhones cannot send manufacturer data).
"""
import argparse
import asyncio
import csv
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from najda_model import CFG  # noqa: E402
from najda_rf import CAUTION, DANGER, SAFE, Tracker, distance_m, parse_name, parse_payload  # noqa: E402

DATA = Path(__file__).resolve().parents[1] / "data"
STATUS = DATA / "laptop_live.txt"      # last status line, rewritten every second (for remote monitoring)
WORDS = {SAFE: ("SAFE", "\033[92m"), CAUTION: ("CAUTION", "\033[93m"), DANGER: ("DANGER", "\033[91m")}
level = SAFE
muted = False


def sound_loop():
    """Beep like the board: DANGER 120 ms on / 120 off, CAUTION one beep every 1.2 s."""
    try:
        import winsound
        beep = lambda ms: winsound.Beep(2400, ms)  # noqa: E731
    except ImportError:
        beep = lambda ms: (sys.stdout.write("\a"), sys.stdout.flush(), time.sleep(ms / 1000))  # noqa: E731
    while True:
        if muted or level == SAFE:
            time.sleep(0.05)
        elif level == DANGER:
            beep(120); time.sleep(0.12)
        else:
            beep(150); time.sleep(1.05)


async def main():
    global level
    ap = argparse.ArgumentParser()
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--distance", type=float, help="record a static run at this distance (m)")
    ap.add_argument("--incar", action="store_true")
    ap.add_argument("--seconds", type=float, default=0, help="stop after this many seconds (0 = run until Ctrl+C)")
    ap.add_argument("--no-dashboard", action="store_true", help="do not serve or open the dashboard")
    ap.add_argument("--no-popup", action="store_true", help="do not show the on-screen alert window")
    a = ap.parse_args()
    from bleak import BleakScanner

    os.system("")  # turn on colours in the Windows console
    tracker = Tracker(); t0 = time.monotonic(); seen = set(); packets = 0
    DATA.mkdir(parents=True, exist_ok=True); STATUS.with_name("laptop_devices.txt").write_text("", encoding="utf-8")
    last_status = 0.0
    writer = fh = out = None
    if a.distance is not None:
        DATA.mkdir(parents=True, exist_ok=True)
        out = DATA / f"static_{'incar' if a.incar else 'open'}_{a.distance:g}m_laptop_{time.strftime('%H%M%S')}.csv"
        fh = out.open("w", newline=""); writer = csv.writer(fh)
        writer.writerow(["host_s", "kind", "ms", "type", "id", "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8"])

    heard = [time.monotonic()]     # last time ANY advertisement arrived (for the scanner watchdog)

    def on_adv(device, adv):
        nonlocal packets
        heard[0] = time.monotonic()
        now = time.monotonic() - t0
        name = adv.local_name or device.name
        if device.address not in seen:
            seen.add(device.address)
            with STATUS.with_name("laptop_devices.txt").open("a", encoding="utf-8") as fd:
                fd.write(f"{now:7.1f}s {device.address} name={name!r} rssi={adv.rssi} md={dict(adv.manufacturer_data)}\n")
            if a.debug:
                print(f"  heard {device.address}  name={name!r}  rssi={adv.rssi}")
        md = adv.manufacturer_data.get(0xFFFF)
        p = parse_payload(bytes(md)) if md else None
        p = p or parse_name(name)
        if not p or adv.rssi is None:
            return
        tr = tracker.get(p["type"], p["id"], p["p1m"])
        tr.add(now, adv.rssi); packets += 1
        if clients:
            msg = json.dumps({"k": "pkt", "src": "laptop", "type": p["type"], "id": p["id"], "seq": p["seq"],
                              "rssi": adv.rssi, "p1m": p["p1m"], "name": name or ""})
            for c in list(clients):
                asyncio.ensure_future(_send(c, msg, clients))
        if writer:
            writer.writerow([f"{now:.3f}", "RF", int(now * 1000), p["type"], p["id"], p["seq"], adv.rssi,
                             f"{tr.filt:.1f}", f"{distance_m(tr.filt, tr.p1m):.1f}"])

    threading.Thread(target=sound_loop, daemon=True).start()
    popup = None if a.no_popup else start_popup()
    last_popup = None
    report = najda_reporter(); last_level = SAFE; last_vehicle = {"vehicle": "ambulance", "id": 1}
    if report:
        print("linked to the NAJDA dashboard (warnings show in «عقل نجدة»)")
    clients = set()
    if not a.no_dashboard:
        clients = await start_dashboard()
    scanner = BleakScanner(detection_callback=on_adv, scanning_mode="active")
    await scanner.start()
    print("NAJDA-RF laptop car unit: listening. Ctrl+C to stop.\n")
    try:
        while True:
            await asyncio.sleep(1 / CFG["DECIDE_HZ"])
            if time.monotonic() - heard[0] > 12:
                # Windows sometimes stops delivering advertisements (e.g. after a phone connects to the laptop):
                # restart the scan instead of sitting deaf.
                print("\n(bluetooth scan went quiet - restarting it)")
                try:
                    await scanner.stop()
                except Exception:
                    pass
                await asyncio.sleep(0.5)
                scanner = BleakScanner(detection_callback=on_adv, scanning_mode="active")
                await scanner.start()
                heard[0] = time.monotonic()
            now = time.monotonic() - t0
            level, tr = tracker.worst(now)
            live = tr is not None and now - tr.last_t < CFG["LOST_S"]
            en, col = WORDS[level]
            if live:
                f = tr.features(now)
                vehicle = ("ambulance" if tr.type == 1 else "fire truck") + f" {tr.id}"
                line = (f"{col}{en:8s}\033[0m {vehicle:14s} RSSI {tr.filt:6.1f} dBm   trend {tr.kf.v:+5.1f} dB/s   "
                        f"~{distance_m(tr.filt, tr.p1m):5.0f} m   {f[3] if f else 0:4.1f} pkt/s")
            else:
                line = f"{col}{en:8s}\033[0m no emergency vehicle heard ({packets} packets so far)"
            print("\r" + line + " " * 6, end="", flush=True)
            shown_level = level if live else SAFE
            if report and shown_level != last_level:
                last_level = shown_level
                if shown_level != SAFE:
                    last_vehicle = dict(vehicle="ambulance" if tr.type == 1 else "fire", id=tr.id)
                    ev = dict(last_vehicle, level=shown_level,
                              dist=max(5, round(distance_m(tr.filt, tr.p1m) / 5) * 5))
                else:
                    ev = dict(last_vehicle, level=SAFE, dist=0)
                report(ev)
            if popup:
                shown = level if live else SAFE
                msg = {"level": shown}
                if shown != SAFE:
                    msg.update(vehicle="ambulance" if tr.type == 1 else "fire", id=tr.id,
                               dist=round(distance_m(tr.filt, tr.p1m) / 5) * 5)
                if msg != last_popup:
                    last_popup = msg
                    try:
                        popup.stdin.write(json.dumps(msg) + "\n"); popup.stdin.flush()
                    except (OSError, ValueError):
                        popup = None
            if now - last_status > 1:
                last_status = now
                clean = re.sub("\x1b\\[[0-9;]*m", "", line)
                STATUS.write_text(time.strftime("%H:%M:%S") + " " + clean + "\n", encoding="utf-8")
            if a.seconds and now > a.seconds:
                break
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await scanner.stop()
        if popup:
            try:
                popup.stdin.close()
            except OSError:
                pass
        if fh:
            fh.close()
            out.with_suffix(".json").write_text(json.dumps({"distance_m": a.distance, "incar": a.incar,
                                                            "receiver": "laptop", "packets": packets}))
            print(f"\nsaved {out} ({packets} packets)")


def najda_reporter():
    """Tell the main NAJDA backend (run.bat, :8000) when the in-car warning changes, so it shows in «عقل نجدة».
    Uses NAJDA_HW_TOKEN from the project's .env; without it, or without the backend, it stays silent."""
    import urllib.request
    token = os.getenv("NAJDA_HW_TOKEN", "")
    env = Path(__file__).resolve().parents[2] / ".env"
    if not token and env.exists():
        for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().startswith("NAJDA_HW_TOKEN="):
                token = line.split("=", 1)[1].strip().strip('"')
    url = os.getenv("NAJDA_BACKEND", "http://127.0.0.1:8000") + "/api/hardware/rf_alert"
    if len(token) < 16:
        return None

    def send(msg):
        body = {"level": {0: "safe", 1: "caution", 2: "danger"}.get(msg["level"], msg["level"]), "vehicle": msg.get("vehicle", "ambulance"), "id": int(msg.get("id", 0)) & 255,
                "dist": max(0, min(2000, int(msg.get("dist", 0))))}
        def go():
            try:
                req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                             headers={"Content-Type": "application/json", "X-Najda-Token": token})
                urllib.request.urlopen(req, timeout=2).close()
            except Exception:
                pass
        threading.Thread(target=go, daemon=True).start()
    return send


def start_popup():
    """The on-screen alert (alert_popup.py) in its own process, so the window never blocks Bluetooth."""
    import subprocess
    try:
        return subprocess.Popen([sys.executable, str(Path(__file__).with_name("alert_popup.py"))],
                                stdin=subprocess.PIPE, text=True, encoding="utf-8")
    except OSError as e:
        print(f"(no alert window: {e})")
        return None


async def _send(ws, msg, clients):
    try:
        await ws.send(msg)
    except Exception:
        clients.discard(ws)


async def start_dashboard():
    """HTTP for the dashboard files (rf/web) on :8765 and a WebSocket feed on :8766, both on this computer only."""
    import functools
    import http.server
    import webbrowser
    web = Path(__file__).resolve().parents[1] / "web"
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    handler = functools.partial(Quiet, directory=str(web))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 8765), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    clients = set()
    try:
        import websockets
    except ImportError:
        print("websockets not installed: pip install websockets (dashboard will not get live packets)")
        return clients

    async def feed(ws, *_):
        clients.add(ws)
        await ws.send(json.dumps({"k": "hello", "src": "laptop", "cfg": CFG}))
        try:
            async for _ in ws:
                pass
        finally:
            clients.discard(ws)

    await websockets.serve(feed, "127.0.0.1", 8766)
    url = "http://127.0.0.1:8765/dashboard/"
    print(f"dashboard: {url}")
    webbrowser.open(url)
    return clients


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception:
        import traceback
        DATA.mkdir(parents=True, exist_ok=True)
        (DATA / "laptop_error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise
