"""Physics-based simulator of what the in-car ESP32 hears from an approaching emergency vehicle,
and the exact feature pipeline of the firmware (rf/firmware/najda_rf_car/najda_rf.h), so a model trained here
runs unchanged on the board.

Channel model (per received BLE advertisement, 2.4 GHz):
    RSSI = P1m - 10 n log10(d) - L_body + S(x) + F + quantisation
      P1m     received power at 1 m (beacon TX power, antennas, cable losses)
      n       path-loss exponent (2 = free space; higher with ground reflection and clutter)
      L_body  extra loss because the receiver sits inside a car (metal body, tinted glass)
      S(x)    log-normal shadowing: Gaussian in dB, correlated over distance (AR(1), decorrelation ~10 m)
      F       small-scale fading per packet (Rician, K-factor per run; each advert hops channel 37/38/39)
A packet is heard if RSSI >= receiver sensitivity and the scanner was listening (duty-cycle loss).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, asdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
CFG_H = HERE.parent / "firmware" / "najda_rf_car" / "rf_config.h"

# Alert zones (ground truth for training). Change here and in the report together.
DANGER_M = 25.0      # vehicle within 25 m: move right now
CAUTION_M = 60.0     # approaching and within 60 m: get ready
APPROACH_MPS = 0.5   # range rate below -0.5 m/s counts as approaching


def firmware_params() -> dict:
    """Read the #defines the firmware uses, so Python and C++ never drift apart."""
    p = {}
    for line in CFG_H.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] == "#define":
            p[parts[1]] = float(parts[2].rstrip("f"))
    return p


FW = firmware_params()


@dataclass
class Channel:
    p1m: float = -52.0        # dBm at 1 m (+9 dBm ESP32 beacon, PCB antennas)
    n: float = 2.3
    body_loss: float = 6.0    # dB
    shadow_sigma: float = 5.0
    shadow_decorr_m: float = 10.0
    k_factor: float = 4.0     # Rician K (linear)
    sensitivity: float = -97.0
    p1m_sent: float = -52.0   # what the beacon says its 1 m power is (its own calibration, about 1.5 dB off)
    p_listen: float = 0.8     # chance the scanner is listening when an advert arrives


@dataclass
class Scenario:
    v_rel: float              # m/s, how much faster the emergency vehicle drives than the car
    lateral: float            # m, lane offset
    start_behind: float       # m
    duration: float           # s
    ch: Channel


def random_channel(rng, calib: dict | None = None) -> Channel:
    """Draw one run's radio conditions. With calib (from calibrate.py) the draws stay near your measurements."""
    ch = _draw_channel(rng, calib)
    ch.p1m_sent = round(ch.p1m + rng.normal(0, 1.5))
    return ch


def _draw_channel(rng, calib):
    if calib:
        body = calib.get("body_loss_db")
        return Channel(p1m=rng.normal(calib["p1m"], 2.0), n=float(np.clip(rng.normal(calib["n"], 0.15), 1.6, 4.0)),
                       body_loss=rng.uniform(0, 12) if body is None else float(np.clip(rng.normal(body, 2.0), 0, 20)), shadow_sigma=float(np.clip(rng.normal(calib["sigma"], 0.8), 2, 9)),
                       k_factor=rng.uniform(1, 10), p_listen=rng.uniform(0.6, 0.95))
    return Channel(p1m=rng.normal(-52, 4), n=rng.uniform(1.9, 3.0), body_loss=rng.uniform(0, 12),
                   shadow_sigma=rng.uniform(3, 7), k_factor=rng.uniform(1, 10), p_listen=rng.uniform(0.6, 0.95))


def random_scenario(rng, calib=None) -> Scenario:
    kind = rng.random()
    if kind < 0.75:     # emergency vehicle overtakes the car (the main case)
        v = rng.uniform(1.5, 17.0)                      # 5-60 km/h faster
        return Scenario(v, rng.uniform(0, 10), rng.uniform(120, 220), 0, random_channel(rng, calib))
    if kind < 0.9:      # crawling traffic: barely faster
        return Scenario(rng.uniform(0.2, 1.5), rng.uniform(0, 8), rng.uniform(40, 120), 0, random_channel(rng, calib))
    # parked / opposite carriageway far away: never close
    return Scenario(rng.uniform(-3, 3), rng.uniform(25, 60), rng.uniform(-80, 80), 0, random_channel(rng, calib))


def geometry(sc: Scenario, t: np.ndarray):
    """Along-road gap x(t) (negative = behind the car) and distance d(t), range rate dd/dt."""
    x = -sc.start_behind + sc.v_rel * t
    d = np.sqrt(x * x + sc.lateral ** 2 + 0.5 ** 2)
    dd = sc.v_rel * x / d
    return x, np.maximum(d, 1.0), dd


def run_duration(sc: Scenario) -> float:
    if sc.v_rel > 0.2 and sc.start_behind > 0:
        return min((sc.start_behind + 60) / sc.v_rel, 240.0)  # until it is 60 m past the car
    return 60.0


def simulate_packets(sc: Scenario, rng):
    """Times (s) and integer RSSI (dBm) of the adverts the car unit actually receives."""
    T = run_duration(sc)
    gaps = rng.uniform(0.020, 0.040, size=int(T / 0.020) + 10) + rng.uniform(0, 0.010, size=int(T / 0.020) + 10)
    t = np.cumsum(gaps); t = t[t < T]
    _, d, _ = geometry(sc, t)
    ch = sc.ch
    # correlated shadowing along the travelled distance: AR(1) with rho = exp(-step / decorrelation)
    from scipy.signal import lfilter
    step = max(abs(sc.v_rel), 0.3) * 0.03
    rho = math.exp(-step / ch.shadow_decorr_m)
    w = rng.normal(0, ch.shadow_sigma * math.sqrt(1 - rho * rho), size=d.size)
    w[0] = rng.normal(0, ch.shadow_sigma)
    s = lfilter([1.0], [1.0, -rho], w)
    # Rician fading, unit mean power
    K = ch.k_factor
    los = math.sqrt(K / (K + 1)); sc_ = math.sqrt(1 / (2 * (K + 1)))
    h = (los + sc_ * rng.normal(size=d.size)) + 1j * (sc_ * rng.normal(size=d.size))
    fade = 10 * np.log10(np.abs(h) ** 2 + 1e-12)
    rssi = ch.p1m - 10 * ch.n * np.log10(d) - ch.body_loss + s + fade
    heard = (rssi >= ch.sensitivity + rng.normal(0, 1, size=d.size)) & (rng.random(d.size) < ch.p_listen)
    return t[heard], np.round(rssi[heard]).astype(int)


def truth_level(d: np.ndarray, dd: np.ndarray) -> np.ndarray:
    lv = np.zeros(d.shape, dtype=int)
    lv[(d < CAUTION_M) & (dd < -APPROACH_MPS)] = 1
    lv[d < DANGER_M] = 2
    return lv


class Native:
    """The firmware's najda_rf.h compiled for this PC (native/track_lib.cpp). model_dir picks which model.h is inside."""

    def __init__(self, model_dir: Path | None = None, tag="fw"):
        import ctypes, subprocess
        car = HERE.parent / "firmware" / "najda_rf_car"
        out = HERE / "native" / f"track_{tag}.so"
        inc = ["-include", str(model_dir / "model.h")] if model_dir else []   # wins over the firmware's own model.h
        subprocess.run(["g++", "-O2", "-shared", "-fPIC", *inc, "-I", str(car),
                        str(HERE / "native" / "track_lib.cpp"), "-o", str(out)], check=True)
        self.lib = ctypes.CDLL(str(out))
        f, i, u = ctypes.POINTER(ctypes.c_float), ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte)
        self.lib.extract.argtypes = [f, f, i, ctypes.c_float, ctypes.c_float, ctypes.c_float, f, f, i]
        self.lib.levels.argtypes = [f, f, i, ctypes.c_float, ctypes.c_float, ctypes.c_float, u, f, i]
        self.ct = ctypes

    def _ptr(self, a, t):
        return a.ctypes.data_as(self.ct.POINTER(t))

    def extract(self, pt, pr, T, p1m, step=None):
        step = step or 1.0 / FW["DECIDE_HZ"]
        pt = np.ascontiguousarray(pt, np.float32); pr = np.ascontiguousarray(pr, np.float32)
        m = int(T / step) + 2
        feats = np.zeros((m, 6), np.float32); times = np.zeros(m, np.float32)
        k = self.lib.extract(self._ptr(pt, self.ct.c_float), self._ptr(pr, self.ct.c_float), len(pt), round(p1m), T, step,
                             self._ptr(feats, self.ct.c_float), self._ptr(times, self.ct.c_float), m)
        return feats[:k], times[:k]

    def levels(self, pt, pr, T, p1m, step=None):
        step = step or 1.0 / FW["DECIDE_HZ"]
        pt = np.ascontiguousarray(pt, np.float32); pr = np.ascontiguousarray(pr, np.float32)
        m = int(T / step) + 2
        out = np.zeros(m, np.uint8); times = np.zeros(m, np.float32)
        k = self.lib.levels(self._ptr(pt, self.ct.c_float), self._ptr(pr, self.ct.c_float), len(pt), round(p1m), T, step,
                            self._ptr(out, self.ct.c_ubyte), self._ptr(times, self.ct.c_float), m)
        return out[:k].astype(int), times[:k]


def save_calib(path: Path, **kw):
    path.write_text(json.dumps(kw, indent=2))
