// Calculations behind the dashboard, kept apart from the page: link budget, path-loss fit, CSV import, trial replay.
// Same formulas as rf/tools/link_budget.py and rf/tools/calibrate.py.
import { Tracker, CAUTION, DANGER } from "../najda_rf.js";
import { CFG } from "../model.js";

const C0 = 299792458, F = 2.44e9;
export const LAMBDA = C0 / F;
export const fspl = d => 20 * Math.log10((4 * Math.PI * d) / LAMBDA);          // Friis free-space loss, dB
export const SENS = { "1M": -97, coded: -105 };                                  // ESP32 BLE sensitivity, dBm (datasheet, approx.)

/** Mean received power at distance d with the log-distance model anchored by Friis at 1 m. */
export function rxPower(d, p) {
  return p.tx + p.gain - p.impl - fspl(1) - 10 * p.n * Math.log10(d) - p.body;
}
/** Distance where the mean power meets sensitivity + fade margin. */
export function maxRange(p) {
  const budget = p.tx + p.gain - p.impl - fspl(1) - p.body - (SENS[p.phy] + p.margin);
  return Math.pow(10, budget / (10 * p.n));
}

/** Least-squares fit of RSSI = P1m - 10 n log10(d) over every packet. points: [{d, rssi}] */
export function fitPathLoss(points) {
  const xs = points.map(p => -10 * Math.log10(p.d)), ys = points.map(p => p.rssi), N = xs.length;
  if (N < 3 || new Set(points.map(p => p.d)).size < 2) return null;
  const mx = xs.reduce((a, b) => a + b, 0) / N, my = ys.reduce((a, b) => a + b, 0) / N;
  let sxy = 0, sxx = 0;
  for (let i = 0; i < N; i++) { sxy += (xs[i] - mx) * (ys[i] - my); sxx += (xs[i] - mx) ** 2; }
  const n = sxy / sxx, p1m = my - n * mx;
  const res = ys.map((y, i) => y - (p1m + n * xs[i]));
  const sigma = Math.sqrt(res.reduce((a, r) => a + r * r, 0) / N);
  return { p1m, n, sigma, N };
}

/** Body loss = mean shortfall of in-car packets against the open-air fit. */
export function bodyLoss(fit, incar) {
  if (!fit || !incar.length) return null;
  return incar.reduce((a, p) => a + (fit.p1m - 10 * fit.n * Math.log10(p.d) - p.rssi), 0) / incar.length;
}

/**
 * Import measurements from a file: the logger's CSV (host_s,kind,ms,type,id,f1..), or raw ESP32 serial text (RF,...).
 * Returns [{t, rssi, type, id, seq, p1m}]. Distance and environment come from the file name (static_open_10m_...).
 */
export function parseLog(text) {
  const out = [];
  for (const line of text.split(/\r?\n/)) {
    const c = line.split(",");
    let i = c.indexOf("RF");
    if (i < 0) continue;
    const ms = +c[i + 1], type = +c[i + 2], id = +c[i + 3], seq = +c[i + 4], rssi = +c[i + 5];
    if (!Number.isFinite(rssi) || !Number.isFinite(ms)) continue;
    const p1m = c[i + 8] !== undefined && c[i + 8] !== "" && Number.isFinite(+c[i + 8]) && +c[i + 8] < 0 ? +c[i + 8] : CFG.P1M_DBM;
    const host = i === 1 ? +c[0] : ms / 1000;
    out.push({ t: host, rssi, type, id, seq, p1m });
  }
  return out;
}
export function metaFromName(name) {
  const d = /_([\d.]+)m[_.]/.exec(name), speed = /passby_([\d.]+)mps/.exec(name);
  return { distance: d ? +d[1] : null, incar: /incar/.test(name), passby: /passby/.test(name), speed: speed ? +speed[1] : null };
}

/**
 * Replay a trial's packets through the same tracker as the board (4 decisions per second) and score it against
 * the moment the vehicle passed. Returns decisions over time and the warning lead.
 */
export function replayTrial(packets, passAt) {
  const tr = new Tracker(); const step = 1 / CFG.DECIDE_HZ;
  if (!packets.length) return null;
  const t0 = packets[0].t, tEnd = packets[packets.length - 1].t + CFG.LOST_S;
  const times = [], levels = [], filt = [], trend = []; let i = 0;
  for (let now = t0 + step; now <= tEnd; now += step) {
    while (i < packets.length && packets[i].t <= now) { const p = packets[i]; tr.get(p.type || 1, p.id || 1, p.p1m ?? CFG.P1M_DBM).add(p.t, p.rssi); i++; }
    const { level, track } = tr.worst(now);
    times.push(now); levels.push(level); filt.push(track ? track.filt : null); trend.push(track ? track.kf.v : null);
  }
  const res = { times, levels, filt, trend, t0 };
  if (passAt != null) {
    const firstWarn = times.findIndex((t, k) => levels[k] >= CAUTION && t <= passAt + 1);
    const firstDanger = times.findIndex((t, k) => levels[k] >= DANGER && t <= passAt + 1);
    res.leadWarn = firstWarn >= 0 ? passAt - times[firstWarn] : null;
    res.leadDanger = firstDanger >= 0 ? passAt - times[firstDanger] : null;
    const after = times.findIndex((t, k) => t > passAt && levels[k] === 0);
    res.release = after >= 0 ? times[after] - passAt : null;
  }
  return res;
}

export const median = a => { const s = [...a].sort((x, y) => x - y); return s.length ? (s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2) : null; };
export const toHex = n => (n & 255).toString(16).padStart(2, "0").toUpperCase();
