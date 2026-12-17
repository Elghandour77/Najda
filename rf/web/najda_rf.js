// JavaScript twin of rf/firmware/najda_rf_car/najda_rf.h, so a phone can be the in-car unit.
// Same filter, same features, same confirmation logic; the tree and settings come from model.js (written by rf/ml/train.py).
// rf/web/test_parity.mjs checks it against the C++ on the same packets.
import { CFG, modelPredict } from "./model.js";

export const SAFE = 0, CAUTION = 1, DANGER = 2;
const WIN_MAX = 96;

// payload after the 0xFFFF company id: 'N' 'J' 'D' ver type id seq p1m
export function parse(bytes) {
  if (bytes.length < 8 || bytes[0] !== 78 || bytes[1] !== 74 || bytes[2] !== 68 || bytes[3] !== 2) return null;
  const type = bytes[4];
  if (type !== 1 && type !== 2) return null;
  return { type, id: bytes[5], seq: bytes[6], p1m: -bytes[7] };
}

// a phone beacon names itself: "NJD-A1" (ambulance 1) or "NJD-F12-55" (fire truck 12, -55 dBm at 1 m)
export function parseName(name) {
  const m = /^NJD-([AF])(\d{1,3})(?:-(\d{2,3}))?$/.exec(name || "");
  if (!m || +m[2] < 1 || +m[2] > 250) return null;
  return { type: m[1] === "A" ? 1 : 2, id: +m[2], seq: 0, p1m: m[3] ? -m[3] : CFG.P1M_DBM };
}

export function distanceM(rssi, p1m, n = CFG.PATH_LOSS_N) {
  return Math.pow(10, (p1m - rssi) / (10 * n));
}

class Kalman {   // level r (dBm) and trend v (dB/s), constant-velocity model
  constructor() { this.init = false; }
  update(z, dt) {
    if (!this.init) { Object.assign(this, { r: z, v: 0, P00: CFG.KF_R, P01: 0, P11: CFG.KF_V0, init: true }); return this.r; }
    this.r += this.v * dt;
    const dt2 = dt * dt, dt3 = dt2 * dt, Q = CFG.KF_Q, R = CFG.KF_R;
    const n00 = this.P00 + 2 * dt * this.P01 + dt2 * this.P11 + Q * dt3 / 3;
    const n01 = this.P01 + dt * this.P11 + Q * dt2 / 2;
    const n11 = this.P11 + Q * dt;
    const S = n00 + R, k0 = n00 / S, k1 = n01 / S, e = z - this.r;
    this.r += k0 * e; this.v += k1 * e;
    this.P00 = (1 - k0) * n00; this.P01 = (1 - k0) * n01; this.P11 = n11 - k1 * n01;
    return this.r;
  }
}

export class Track {
  constructor(type, id, p1m) {
    Object.assign(this, { type, id, p1m, kf: new Kalman(), t: [], r: [], lastT: -1, filt: -100,
                          level: SAFE, cand: SAFE, candN: 0, lastSeq: -1 });
  }
  add(now, rssi) {
    const dt = this.lastT < 0 ? 0.05 : now - this.lastT;
    this.lastT = now;
    this.filt = this.kf.update(rssi, dt);
    this.t.push(now); this.r.push(rssi);
    if (this.t.length > WIN_MAX) { this.t.shift(); this.r.shift(); }
  }
  features(now) {
    let sx = 0, sy = 0, sxx = 0, sxy = 0, syy = 0, n = 0;
    for (let k = this.t.length - 1; k >= 0; k--) {
      const dt = now - this.t[k];
      if (dt > CFG.WIN_S) break;
      const x = -dt, y = this.r[k];
      sx += x; sy += y; sxx += x * x; sxy += x * y; syy += y * y; n++;
    }
    if (n < CFG.MIN_PACKETS) return null;
    const m = sy / n, v = syy / n - m * m, den = n * sxx - sx * sx;
    return { mean: this.p1m - m, std: v > 0 ? Math.sqrt(v) : 0, slope: den > 1e-6 ? (n * sxy - sx * sy) / den : 0,
             rate: n / CFG.WIN_S, filt: this.p1m - this.filt, trend: this.kf.v || 0 };
  }
  decide(now) {
    if (this.lastT < 0 || now - this.lastT > CFG.LOST_S) { this.level = SAFE; this.candN = 0; return this.level; }
    const f = this.features(now);
    if (!f) return this.level;
    const want = modelPredict([f.mean, f.std, f.slope, f.rate, f.filt, f.trend]);
    if (want === this.level) { this.candN = 0; return this.level; }
    if (want === this.cand) this.candN++; else { this.cand = want; this.candN = 1; }
    const need = want > this.level ? CFG.CONFIRM_UP : CFG.CONFIRM_DOWN;
    if (this.candN >= need) { this.level = want; this.candN = 0; }
    return this.level;
  }
}

export class Tracker {
  constructor() { this.tracks = new Map(); }
  get(type, id, p1m) {
    const key = `${type}:${id}`;
    if (!this.tracks.has(key)) this.tracks.set(key, new Track(type, id, p1m));
    const tr = this.tracks.get(key); tr.p1m = p1m; return tr;
  }
  // highest level over all vehicles heard; on a tie, the one with the strongest signal
  worst(now) {
    let best = null;
    for (const tr of this.tracks.values()) {
      tr.decide(now);
      if (!best || tr.level > best.level || (tr.level === best.level && tr.filt > best.filt)) best = tr;
    }
    return { level: best ? best.level : SAFE, track: best };
  }
}
