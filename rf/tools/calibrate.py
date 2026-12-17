"""Fit the path-loss model to your static measurements and write it into the firmware.

    python rf/tools/calibrate.py                  # reads rf/data/static_open_*.csv (+ static_incar_*.csv if any)
    python rf/tools/calibrate.py --tx 9           # beacon TX power used, for the Friis comparison line

Model (least squares over every packet):  RSSI(d) = P1m - 10 n log10(d) + X,  X ~ N(0, sigma^2)
Car-body loss = mean of (open-air model - measured RSSI) over the in-car files.
Writes rf/data/calib.json, rewrites the CALIBRATION block in najda_rf_car/rf_config.h,
prints the P1M_ABS value for the beacon sketch, and saves rf/docs/figs/calibration.png.
"""
import argparse
import csv
import json
import math
import re
from pathlib import Path

import numpy as np

RF = Path(__file__).resolve().parents[1]
DATA, FIGS = RF / "data", RF / "docs" / "figs"
CFG = RF / "firmware" / "najda_rf_car" / "rf_config.h"
F_HZ, C = 2.44e9, 299_792_458.0


def load(pattern):
    """{distance: [rssi, ...]} from the logger's static files."""
    out = {}
    for f in sorted(DATA.glob(pattern)):
        meta = json.loads(f.with_suffix(".json").read_text()) if f.with_suffix(".json").exists() else {}
        d = meta.get("distance_m") or float(re.search(r"_([\d.]+)m_", f.name).group(1))
        with f.open() as fh:
            for row in csv.DictReader(fh):
                if row["kind"] == "RF":
                    out.setdefault(d, []).append(float(row["f2"]))   # RF,ms,type,id,seq,rssi -> f1 = seq, f2 = rssi
    return out


def fspl_db(d):
    return 20 * math.log10(4 * math.pi * d * F_HZ / C)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tx", type=float, default=9.0, help="beacon TX power, dBm")
    a = ap.parse_args()
    open_ = load("static_open_*.csv")
    if len(open_) < 3:
        raise SystemExit("need static_open files at 3 or more distances (see rf_logger.py)")
    d = np.concatenate([[k] * len(v) for k, v in open_.items()]); r = np.concatenate(list(open_.values()))
    A = np.column_stack([np.ones_like(d), -10 * np.log10(d)])
    (p1m, n), *_ = np.linalg.lstsq(A, r, rcond=None)
    sigma = float(np.std(r - A @ np.array([p1m, n])))
    print(f"{len(r)} packets at {len(open_)} distances")
    print(f"P1m = {p1m:.1f} dBm   n = {n:.2f}   sigma = {sigma:.1f} dB")
    print("distance   median RSSI   model   packets")
    for k in sorted(open_):
        print(f"{k:7.1f} m  {np.median(open_[k]):9.1f}   {p1m - 10 * n * math.log10(k):7.1f}   {len(open_[k]):6d}")
    friis_p1m = a.tx - fspl_db(1.0)   # 0 dBi antennas, no losses
    print(f"Friis free space with {a.tx:g} dBm and 0 dBi antennas would give P1m = {friis_p1m:.1f} dBm "
          f"(measured is {friis_p1m - p1m:.1f} dB lower: antenna gain/pattern, body, matching losses)")

    body = None
    incar = load("static_incar_*.csv")
    if incar:
        diffs = [p1m - 10 * n * math.log10(k) - np.mean(v) for k, v in incar.items()]
        body = float(np.mean(diffs))
        print(f"car-body loss = {body:.1f} dB (mean over {len(incar)} distances)")

    calib = {"p1m": round(float(p1m), 1), "n": round(float(n), 3), "sigma": round(sigma, 2),
             "body_loss_db": None if body is None else round(body, 1), "tx_dbm": a.tx,
             "distances_m": sorted(open_), "packets": int(len(r))}
    (DATA / "calib.json").write_text(json.dumps(calib, indent=2))

    cfg = CFG.read_text()
    block = (f"#define P1M_DBM      {round(p1m)}      // RSSI at 1 m from the beacon, dBm (measured)\n"
             f"#define PATH_LOSS_N  {n:.2f}f     // path-loss exponent (measured)\n"
             f"#define SHADOW_SIGMA {sigma:.1f}f     // spread of RSSI around the model, dB (measured)\n")
    cfg = re.sub(r"(// ---- CALIBRATION.*?\n)(.*?)(// ---- END CALIBRATION)", lambda m: m.group(1) + block + m.group(3), cfg, flags=re.S)
    CFG.write_text(cfg)
    print(f"updated {CFG.name}. In najda_rf_beacon.ino set  #define P1M_ABS {abs(round(p1m))}")

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    fig, ax = plt.subplots(figsize=(6.4, 4))
    for k, v in open_.items():
        ax.scatter(np.full(len(v), k) * np.exp(np.random.uniform(-.04, .04, len(v))), v, s=3, c="#aaa")
    xs = np.logspace(0, math.log10(max(open_) * 1.3), 100)
    ax.plot(xs, p1m - 10 * n * np.log10(xs), c="black", lw=1.6, label=f"fit: P1m {p1m:.0f} dBm, n = {n:.2f}")
    ax.plot(xs, friis_p1m - 20 * np.log10(xs), c="black", ls="--", lw=1, label="Friis free space (n = 2, 0 dBi)")
    if incar:
        for k, v in incar.items():
            ax.scatter([k] * len(v), v, s=3, c="#d33", alpha=.3)
        ax.plot(xs, p1m - body - 10 * n * np.log10(xs), c="#d33", lw=1, label=f"inside a car (-{body:.0f} dB)")
    ax.axhline(-97, c="#888", lw=.8, ls=":"); ax.text(1.05, -96, "ESP32 sensitivity -97 dBm", fontsize=8, color="#666")
    ax.set_xscale("log"); ax.set_xlabel("distance (m, log scale)"); ax.set_ylabel("RSSI (dBm)"); ax.legend(frameon=False)
    FIGS.mkdir(parents=True, exist_ok=True); fig.tight_layout(); fig.savefig(FIGS / "calibration.png", dpi=160)
    print(f"saved {FIGS / 'calibration.png'}; next: python rf/ml/train.py --calib rf/data/calib.json")


if __name__ == "__main__":
    main()
