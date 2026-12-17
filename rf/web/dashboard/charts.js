// Small canvas chart for the dashboard: lines, dots, step bands, reference lines, linear or log x. No dependencies.
const INK = "#f5f5f7", DIM = "#8e8e93", GRID = "rgba(255,255,255,.08)", AXIS = "rgba(255,255,255,.22)";
export const C = { safe: "#30d158", caution: "#ffd60a", danger: "#ff453a", blue: "#64d2ff", ink: INK, dim: DIM, grey: "#636366" };
export const LEVEL_COLOR = [C.safe, C.caution, C.danger];

function niceTicks(lo, hi, n = 5) {
  const span = hi - lo || 1, step0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => span / s <= n) || mag * 10;
  const out = []; for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(10));
  return out;
}

/**
 * draw(canvas, spec)
 * spec = { x: [lo, hi], y: [lo, hi], logX, xLabel, yLabel, xFmt, yFmt,
 *          series: [{ kind: "line"|"dots"|"step", xs, ys, color, width, dash, r, alpha }],
 *          hlines: [{ y, color, dash, label }], vlines: [{ x, color, dash, label }],
 *          bands: [{ xs, levels, y0, y1 }]   // a coloured strip of decisions }
 */
export function draw(canvas, spec) {
  const dpr = window.devicePixelRatio || 1, W = canvas.clientWidth, H = canvas.clientHeight;
  if (!W || !H) return;
  if (canvas.width !== W * dpr || canvas.height !== H * dpr) { canvas.width = W * dpr; canvas.height = H * dpr; }
  const g = canvas.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const pad = { l: 46, r: 12, t: 10, b: spec.xLabel ? 34 : 22 };
  const w = W - pad.l - pad.r, h = H - pad.t - pad.b;
  const lx = v => (spec.logX ? Math.log10(Math.max(v, 1e-9)) : v);
  const [x0, x1] = spec.x.map(lx), [y0, y1] = spec.y;
  const X = v => pad.l + ((lx(v) - x0) / (x1 - x0 || 1)) * w;
  const Y = v => pad.t + (1 - (v - y0) / (y1 - y0 || 1)) * h;
  g.font = "11px -apple-system, 'IBM Plex Sans Arabic', sans-serif"; g.textBaseline = "middle"; g.direction = "ltr";

  // grid and ticks
  g.strokeStyle = GRID; g.lineWidth = 1; g.fillStyle = DIM;
  for (const v of niceTicks(y0, y1, Math.max(2, Math.floor(h / 40)))) {
    g.beginPath(); g.moveTo(pad.l, Y(v)); g.lineTo(pad.l + w, Y(v)); g.stroke();
    g.textAlign = "right"; g.fillText(spec.yFmt ? spec.yFmt(v) : v, pad.l - 6, Y(v));
  }
  const xt = spec.logX ? [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].filter(v => v >= spec.x[0] && v <= spec.x[1])
                       : niceTicks(spec.x[0], spec.x[1], Math.max(2, Math.floor(w / 70)));
  g.textAlign = "center";
  for (const v of xt) { g.beginPath(); g.moveTo(X(v), pad.t); g.lineTo(X(v), pad.t + h); g.stroke(); g.fillText(spec.xFmt ? spec.xFmt(v) : v, X(v), pad.t + h + 11); }
  g.strokeStyle = AXIS; g.beginPath(); g.moveTo(pad.l, pad.t + h); g.lineTo(pad.l + w, pad.t + h); g.stroke();
  if (spec.xLabel) { g.fillStyle = DIM; g.fillText(spec.xLabel, pad.l + w / 2, H - 8); }
  if (spec.yLabel) { g.save(); g.translate(11, pad.t + h / 2); g.rotate(-Math.PI / 2); g.fillText(spec.yLabel, 0, 0); g.restore(); }

  g.save(); g.beginPath(); g.rect(pad.l, pad.t, w, h); g.clip();
  for (const b of spec.bands || []) {
    for (let i = 0; i < b.xs.length - 1; i++) {
      g.fillStyle = LEVEL_COLOR[b.levels[i]]; g.globalAlpha = b.alpha ?? 0.9;
      g.fillRect(X(b.xs[i]), Y(b.y1), Math.max(1, X(b.xs[i + 1]) - X(b.xs[i]) + 0.5), Y(b.y0) - Y(b.y1));
    }
    g.globalAlpha = 1;
  }
  for (const l of spec.hlines || []) {
    g.strokeStyle = l.color || DIM; g.setLineDash(l.dash || [4, 4]); g.beginPath(); g.moveTo(pad.l, Y(l.y)); g.lineTo(pad.l + w, Y(l.y)); g.stroke();
    g.setLineDash([]); if (l.label) { g.fillStyle = l.color || DIM; g.textAlign = "left"; g.fillText(l.label, pad.l + 4, Y(l.y) - 7); }
  }
  for (const l of spec.vlines || []) {
    g.strokeStyle = l.color || DIM; g.setLineDash(l.dash || [4, 4]); g.beginPath(); g.moveTo(X(l.x), pad.t); g.lineTo(X(l.x), pad.t + h); g.stroke();
    g.setLineDash([]); if (l.label) { g.fillStyle = l.color || DIM; g.textAlign = "left"; g.fillText(l.label, X(l.x) + 4, pad.t + 8); }
  }
  for (const s of spec.series || []) {
    g.strokeStyle = g.fillStyle = s.color || INK; g.globalAlpha = s.alpha ?? 1; g.lineWidth = s.width || 1.6; g.setLineDash(s.dash || []);
    if (s.kind === "dots") {
      const r = s.r || 1.8;
      for (let i = 0; i < s.xs.length; i++) { g.beginPath(); g.arc(X(s.xs[i]), Y(s.ys[i]), r, 0, 7); g.fill(); }
    } else {
      g.beginPath(); let started = false;
      for (let i = 0; i < s.xs.length; i++) {
        if (s.ys[i] == null || Number.isNaN(s.ys[i])) { started = false; continue; }
        const px = X(s.xs[i]), py = Y(s.ys[i]);
        if (!started) { g.moveTo(px, py); started = true; }
        else if (s.kind === "step") { g.lineTo(px, Y(s.ys[i - 1])); g.lineTo(px, py); }
        else g.lineTo(px, py);
      }
      g.stroke();
    }
    g.globalAlpha = 1; g.setLineDash([]);
  }
  g.restore();
}
