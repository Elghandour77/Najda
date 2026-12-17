"""Record what the in-car ESP32 hears (its serial CSV) into rf/data/.

Static calibration, one file per distance (receiver and beacon both outdoors, 1 m high, nothing between):
    python rf/tools/rf_logger.py --port COM5 --distance 1 --seconds 30
    python rf/tools/rf_logger.py --port COM5 --distance 2 ... 5, 10, 20, 30, 50, 80
Same distances with the receiver inside a car (doors shut) to measure the car-body loss:
    python rf/tools/rf_logger.py --port COM5 --distance 10 --incar
Drive-by (one teammate walks or drives the beacon past at steady speed; press Enter the moment it passes):
    python rf/tools/rf_logger.py --port COM5 --passby --speed 4.2 --seconds 60

Needs:  pip install pyserial
"""
import argparse
import csv
import sys
import threading
import time
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True, help="COM5 on Windows, /dev/ttyUSB0 on Linux")
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--distance", type=float, help="metres between beacon and receiver (static run)")
    ap.add_argument("--incar", action="store_true", help="receiver inside a closed car")
    ap.add_argument("--passby", action="store_true", help="moving run; press Enter when the beacon passes")
    ap.add_argument("--speed", type=float, help="beacon speed in m/s for a pass-by run (km/h / 3.6)")
    ap.add_argument("--note", default="")
    a = ap.parse_args()
    import serial  # pyserial

    DATA.mkdir(parents=True, exist_ok=True)
    if a.passby:
        name = f"passby_{a.speed or 0:.1f}mps_{time.strftime('%H%M%S')}"
    elif a.distance is not None:
        name = f"static_{'incar' if a.incar else 'open'}_{a.distance:g}m_{time.strftime('%H%M%S')}"
    else:
        sys.exit("give --distance for a static run or --passby for a moving one")
    out = DATA / f"{name}.csv"

    marks = []
    if a.passby:
        def wait_enter():
            while True:
                input(); marks.append(time.time()); print(f"  marked pass at {time.strftime('%H:%M:%S')}")
        threading.Thread(target=wait_enter, daemon=True).start()

    port = serial.Serial(a.port, 115200, timeout=0.2)
    time.sleep(1.5); port.reset_input_buffer()
    t0 = time.time(); n_rf = 0
    with out.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["host_s", "kind", "ms", "type", "id", "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8"])
        print(f"recording {out.name} for {a.seconds:.0f} s ... (Ctrl+C to stop early)")
        try:
            while time.time() - t0 < a.seconds:
                line = port.readline().decode(errors="ignore").strip()
                if not line.startswith(("RF,", "LV,")):
                    if line:
                        print("  board:", line)
                    continue
                parts = line.split(",")
                w.writerow([f"{time.time() - t0:.3f}", *parts])
                if parts[0] == "RF":
                    n_rf += 1
                    if n_rf % 50 == 0:
                        print(f"  {n_rf} packets, last RSSI {parts[5]} dBm")
        except KeyboardInterrupt:
            pass
    meta = {"distance_m": a.distance, "incar": a.incar, "passby": a.passby, "speed_mps": a.speed,
            "pass_marks_s": [round(m - t0, 3) for m in marks], "note": a.note, "packets": n_rf,
            "seconds": round(time.time() - t0, 1)}
    out.with_suffix(".json").write_text(__import__("json").dumps(meta, indent=2))
    print(f"saved {out} ({n_rf} packets, {n_rf / max(meta['seconds'], 1):.1f} per second)")
    if n_rf == 0:
        print("no packets: is the beacon on, the right COM port chosen, and the car unit flashed?")


if __name__ == "__main__":
    main()
