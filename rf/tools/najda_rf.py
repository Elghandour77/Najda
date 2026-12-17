"""Python twin of rf/firmware/najda_rf_car/najda_rf.h for the laptop car unit. Same filter, features, tree and
confirmation; rf/tools/test_parity_py.py checks it against the C++ on the same packets.

Two ways a beacon identifies itself:
  manufacturer data (ESP32 beacon, Android nRF Connect): company 0xFFFF, bytes 'N' 'J' 'D' 2 type id seq p1m
  local name (iPhone, which cannot send manufacturer data): "NJD-A1" or "NJD-A1-59"
      A = ambulance, F = fire truck, then the vehicle id, then optionally -RSSI at 1 m (59 means -59 dBm)
"""
import math
import re

from najda_model import CFG, model_predict

SAFE, CAUTION, DANGER = 0, 1, 2
WIN_MAX = 96
_NAME = re.compile(r"^NJD-([AF])(\d{1,3})(?:-(\d{2,3}))?$")


def parse_payload(b: bytes):
    if len(b) < 8 or b[0:4] != b"NJD\x02" or b[4] not in (1, 2):
        return None
    return {"type": b[4], "id": b[5], "seq": b[6], "p1m": -b[7]}


def parse_name(name):
    m = _NAME.match(name or "")
    if not m:
        return None
    return {"type": 1 if m.group(1) == "A" else 2, "id": int(m.group(2)), "seq": 0,
            "p1m": -int(m.group(3)) if m.group(3) else int(CFG["P1M_DBM"])}


def distance_m(rssi, p1m, n=CFG["PATH_LOSS_N"]):
    return 10 ** ((p1m - rssi) / (10 * n))


class Kalman:  # level r (dBm) and trend v (dB/s)
    def __init__(self):
        self.init = False
        self.r = self.v = 0.0

    def update(self, z, dt):
        Q, R = CFG["KF_Q"], CFG["KF_R"]
        if not self.init:
            self.r, self.v, self.P00, self.P01, self.P11, self.init = float(z), 0.0, R, 0.0, CFG["KF_V0"], True
            return self.r
        self.r += self.v * dt
        dt2 = dt * dt; dt3 = dt2 * dt
        n00 = self.P00 + 2 * dt * self.P01 + dt2 * self.P11 + Q * dt3 / 3
        n01 = self.P01 + dt * self.P11 + Q * dt2 / 2
        n11 = self.P11 + Q * dt
        S = n00 + R; k0 = n00 / S; k1 = n01 / S; e = z - self.r
        self.r += k0 * e; self.v += k1 * e
        self.P00, self.P01, self.P11 = (1 - k0) * n00, (1 - k0) * n01, n11 - k1 * n01
        return self.r


class Track:
    def __init__(self, type_, id_, p1m):
        self.type, self.id, self.p1m = type_, id_, p1m
        self.kf = Kalman(); self.t, self.r = [], []
        self.last_t = -1.0; self.filt = -100.0
        self.level = self.cand = SAFE; self.cand_n = 0

    def add(self, now, rssi):
        dt = 0.05 if self.last_t < 0 else now - self.last_t
        self.last_t = now
        self.filt = self.kf.update(rssi, dt)
        self.t.append(now); self.r.append(float(rssi))
        if len(self.t) > WIN_MAX:
            self.t.pop(0); self.r.pop(0)

    def features(self, now):
        sx = sy = sxx = sxy = syy = 0.0; n = 0
        for ti, ri in zip(reversed(self.t), reversed(self.r)):
            dt = now - ti
            if dt > CFG["WIN_S"]:
                break
            x = -dt; sx += x; sy += ri; sxx += x * x; sxy += x * ri; syy += ri * ri; n += 1
        if n < CFG["MIN_PACKETS"]:
            return None
        m = sy / n; var = syy / n - m * m; den = n * sxx - sx * sx
        return [self.p1m - m, math.sqrt(var) if var > 0 else 0.0, (n * sxy - sx * sy) / den if den > 1e-6 else 0.0,
                n / CFG["WIN_S"], self.p1m - self.filt, self.kf.v]

    def decide(self, now):
        if self.last_t < 0 or now - self.last_t > CFG["LOST_S"]:
            self.level = SAFE; self.cand_n = 0
            return self.level
        f = self.features(now)
        if f is None:
            return self.level
        want = model_predict(f)
        if want == self.level:
            self.cand_n = 0
            return self.level
        if want == self.cand:
            self.cand_n += 1
        else:
            self.cand, self.cand_n = want, 1
        need = CFG["CONFIRM_UP"] if want > self.level else CFG["CONFIRM_DOWN"]
        if self.cand_n >= need:
            self.level, self.cand_n = want, 0
        return self.level


class Tracker:
    def __init__(self):
        self.tracks = {}

    def get(self, type_, id_, p1m):
        tr = self.tracks.setdefault((type_, id_), Track(type_, id_, p1m))
        tr.p1m = p1m
        return tr

    def worst(self, now):
        best = None
        for tr in self.tracks.values():
            tr.decide(now)
            if best is None or tr.level > best.level or (tr.level == best.level and tr.filt > best.filt):
                best = tr
        return (best.level if best else SAFE), best
