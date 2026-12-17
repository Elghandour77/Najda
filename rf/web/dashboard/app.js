// NAJDA-RF dashboard. Every decision on this page is made by the same tracker and tree as the ESP32 car unit
// (../najda_rf.js + ../model.js, checked against the C++ by ../test_parity.mjs).
import { Tracker, parse, parseName, SAFE, CAUTION, DANGER } from "../najda_rf.js";
import { CFG, TREE } from "../model.js";
import { draw, C, LEVEL_COLOR } from "./charts.js";
import * as A from "./analysis.js";

const $ = id => document.getElementById(id);
const clock = () => performance.now() / 1000;
const WORD = ["آمن", "انتبه", "وسّع يمين"];
const SUB = ["بعيد أو بيبعد عنك", "عربية طوارئ جاية ناحيتك", "عربية الطوارئ وراك دلوقتي"];
const TYPE = { 1: "إسعاف", 2: "مطافي" };
const WARRAQ = { lat: 30.1104, lon: 31.20358 };           // Ring Road at Warraq (OpenStreetMap, motorway heading north)
const fmt = (v, d = 0) => (v == null || !Number.isFinite(v) ? "–" : v.toFixed(d));

// ---------------- saved data (this browser only) ----------------
const KEY = "najda-rf-v1";
const store = (() => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; } })();
store.calib ||= []; store.trials ||= []; store.cal ||= null;
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(store)); } catch { /* storage full or blocked */ } };
const effN = () => store.cal?.n ?? CFG.PATH_LOSS_N;
const effP1m = p1m => (store.cal && p1m === CFG.P1M_DBM ? Math.round(store.cal.p1m) : p1m);   // names carry no p1m
const estDist = tr => Math.pow(10, (tr.p1m - tr.filt) / (10 * effN()));

// ---------------- tabs ----------------
const renderers = {};
for (const b of document.querySelectorAll("#tabs button")) {
  b.onclick = () => {
    document.querySelectorAll("#tabs button").forEach(x => x.classList.toggle("on", x === b));
    document.querySelectorAll(".tab").forEach(t => t.classList.toggle("on", t.id === b.dataset.tab));
    renderers[b.dataset.tab]?.();
    for (const m of Object.values(maps)) m?.resize();
  };
}

// ---------------- sound ----------------
let actx, gain, muted = false, liveLevel = SAFE, lastVib = 0;
function audio() {
  if (actx) return;
  try {
    actx = new (window.AudioContext || window.webkitAudioContext)();
    const o = actx.createOscillator(); gain = actx.createGain(); gain.gain.value = 0;
    o.type = "square"; o.frequency.value = 2400; o.connect(gain).connect(actx.destination); o.start();
  } catch { actx = null; }
}
setInterval(() => {
  const ms = performance.now();
  const on = liveLevel === DANGER ? ms % 240 < 120 : liveLevel === CAUTION ? ms % 1200 < 150 : false;
  if (gain) gain.gain.setTargetAtTime(on && !muted ? 0.12 : 0, actx.currentTime, 0.005);
  if (navigator.vibrate && !muted && liveLevel > SAFE && ms - lastVib > (liveLevel === DANGER ? 480 : 1200)) {
    navigator.vibrate(liveLevel === DANGER ? [120, 120, 120] : 150); lastVib = ms;
  }
}, 20);
$("muteBtn").onclick = () => { muted = !muted; $("muteBtn").textContent = muted ? "الصوت: مكتوم" : "الصوت: شغال"; };

// ---------------- maps (MapLibre, Esri satellite) ----------------
const maps = {};
function makeMap(el, center, zoom) {
  if (!window.maplibregl) { $(el).innerHTML = '<div class="note" style="padding:14px">الخريطة محتاجة إنترنت.</div>'; return null; }
  const m = new maplibregl.Map({
    container: el, center: [center.lon, center.lat], zoom, attributionControl: { compact: true },
    style: { version: 8, sources: { sat: { type: "raster", tileSize: 256, maxzoom: 19,
      tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
      attribution: "Imagery © Esri, Maxar · Roads © OpenStreetMap" } },
      layers: [{ id: "sat", type: "raster", source: "sat", paint: { "raster-brightness-max": 0.7, "raster-saturation": -0.3 } }] },
  });
  m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
  return m;
}
function circle(lat, lon, r, n = 64) {
  const pts = [], dLat = r / 111320, dLon = r / (111320 * Math.cos((lat * Math.PI) / 180));
  for (let i = 0; i <= n; i++) { const a = (i / n) * 2 * Math.PI; pts.push([lon + dLon * Math.cos(a), lat + dLat * Math.sin(a)]); }
  return { type: "Feature", geometry: { type: "Polygon", coordinates: [pts] }, properties: {} };
}
function setGeo(m, id, data, paint, type = "fill") {
  if (!m || !m.isStyleLoaded()) return;
  const src = m.getSource(id);
  if (!src) { m.addSource(id, { type: "geojson", data }); m.addLayer({ id, type, source: id, paint }); return; }
  src.setData(data);
  for (const [k, v] of Object.entries(paint)) if (typeof v !== "object") m.setPaintProperty(id, k, v);   // colours follow the level
}
const fc = features => ({ type: "FeatureCollection", features });

// ---------------- live state ----------------
let tracker = new Tracker(), source = null, stopSource = () => {};
let recv = { lat: WARRAQ.lat, lon: WARRAQ.lon, real: false }, geoWatch = null;
const hist = [], decisions = [], pins = [];
let simTruth = null;                               // simulation only: where the vehicle really is
let lastLevel = SAFE;
const seqs = new Map();                            // per vehicle: packets heard

function onPacket(p, rssi) {
  const now = clock(), key = `${p.type}:${p.id}`;
  const p1m = effP1m(p.p1m);
  tracker.get(p.type, p.id, p1m).add(now, rssi);
  hist.push({ t: now, rssi, key });
  const s = seqs.get(key) || { n: 0 }; s.n++; seqs.set(key, s);
  rec.onPacket({ t: now, rssi, type: p.type, id: p.id, p1m });
}

function setSource(name, msg) {
  source = name;
  const pill = $("srcPill");
  pill.classList.toggle("live", !!name);
  pill.querySelector("em").textContent = name ? { laptop: "اللابتوب", serial: "ESP32 USB", ble: "بلوتوث الموبايل", sim: "محاكاة" }[name] : "مفيش مصدر";
  document.querySelectorAll("[data-src]").forEach(b => b.classList.toggle("on", b.dataset.src === name));
  $("srcMsg").textContent = msg || "";
}
function resetLive() { tracker = new Tracker(); hist.length = 0; decisions.length = 0; seqs.clear(); simTruth = null; lastLevel = SAFE; }
function logEvent(text, level) {
  const li = document.createElement("li");
  li.innerHTML = `<time>${new Date().toLocaleTimeString("en-GB")}</time><span class="dot" style="background:${LEVEL_COLOR[level ?? 0]}"></span><span>${text}</span>`;
  $("log").prepend(li);
  while ($("log").children.length > 60) $("log").lastChild.remove();
}
function watchGeo() {
  if (geoWatch != null || !navigator.geolocation) return;
  geoWatch = navigator.geolocation.watchPosition(
    pos => { recv = { lat: pos.coords.latitude, lon: pos.coords.longitude, real: true }; maps.live?.easeTo({ center: [recv.lon, recv.lat], zoom: 17 }); },
    () => { $("mapNote").textContent = "الموقع مش متاح، فبعرض الدائري عند الوراق · الدائرة = المسافة المقدّرة"; },
    { enableHighAccuracy: true });
}

// ---- sources ----
const SRC = {
  async laptop() {
    const url = "ws://127.0.0.1:8766";
    return new Promise(resolve => {
      let ws;
      try { ws = new WebSocket(url); } catch { setSource(null, "ماقدرتش أوصل للابتوب."); return resolve(); }
      ws.onopen = () => { setSource("laptop", "متوصل بـ laptop_car_unit · بيسمع البلوتوث"); stopSource = () => ws.close(); resolve(); };
      ws.onmessage = e => { const m = JSON.parse(e.data); if (m.k === "pkt") onPacket(m, m.rssi); };
      ws.onerror = () => { setSource(null, "اللابتوب مش شغال: افتح laptop_car_unit.bat الأول، أو افتح اللوحة من http://127.0.0.1:8765/dashboard/"); resolve(); };
      ws.onclose = () => { if (source === "laptop") setSource(null, "اتقفل الاتصال باللابتوب"); };
    });
  },
  async serial() {
    if (!navigator.serial) return setSource(null, "Web Serial محتاج Chrome أو Edge على الكمبيوتر.");
    let port;
    try { port = await navigator.serial.requestPort(); await port.open({ baudRate: 115200 }); }
    catch (e) { return setSource(null, "ماتوصلتش بالبوردة: " + e.message); }
    setSource("serial", "متوصل بجهاز العربية (ESP32) · بيقرا سطور RF");
    const reader = port.readable.pipeThrough(new TextDecoderStream()).getReader();
    let buf = "", alive = true;
    stopSource = async () => { alive = false; try { await reader.cancel(); await port.close(); } catch { /* already closed */ } };
    (async () => {
      while (alive) {
        const { value, done } = await reader.read().catch(() => ({ done: true }));
        if (done) break;
        buf += value; const lines = buf.split(/\r?\n/); buf = lines.pop();
        for (const l of lines) { const [pk] = A.parseLog(l); if (pk) onPacket(pk, pk.rssi); }
      }
    })();
  },
  async ble() {
    if (!navigator.bluetooth?.requestLEScan) {
      return setSource(null, "المتصفح ده مش بيسمع إشارات البلوتوث. استخدم Chrome على أندرويد وفعّل chrome://flags/#enable-experimental-web-platform-features");
    }
    try {
      const scan = await navigator.bluetooth.requestLEScan({ filters: [{ manufacturerData: [{ companyIdentifier: 0xFFFF }] }, { namePrefix: "NJD-" }], keepRepeatedDevices: true });
      const h = e => {
        const dv = e.manufacturerData?.get(0xFFFF);
        const p = (dv && parse(new Uint8Array(dv.buffer, dv.byteOffset, dv.byteLength))) || parseName(e.name);
        if (p && e.rssi != null) onPacket(p, e.rssi);
      };
      navigator.bluetooth.addEventListener("advertisementreceived", h);
      stopSource = () => { scan.stop(); navigator.bluetooth.removeEventListener("advertisementreceived", h); };
      setSource("ble", "بيسمع البلوتوث من الموبايل ده");
    } catch (e) { setSource(null, "ماقدرتش أبدأ: " + e.message); }
  },
  async sim() {
    const run = await (await fetch("../demo_run.json")).json();
    let t0 = clock(), i = 0, alive = true;
    const pk = { type: 1, id: 1, seq: 1, p1m: run.p1m };
    const tick = () => {
      if (!alive) return;
      const t = clock() - t0;
      while (i < run.pt.length && run.pt[i] <= t) { onPacket(pk, run.pr[i]); i++; }
      const gap = -run.start_behind + run.v_rel * t;
      simTruth = { gap, lateral: run.lateral };
      if (t > run.T + 5) { t0 = clock(); i = 0; logEvent("المحاكاة بتعيد من الأول", SAFE); }
      setTimeout(tick, 30);
    };
    tick();
    stopSource = () => { alive = false; simTruth = null; };
    setSource("sim", "محاكاة: إسعاف أسرع منك بـ 30 كم/س على الدائري (نفس نموذج القناة · مش إشارة حقيقية)");
  },
};
for (const b of document.querySelectorAll("[data-src]")) {
  b.onclick = async () => {
    audio(); try { await stopSource(); } catch { /* ignore */ } stopSource = () => {};
    resetLive();
    if (b.dataset.src === "stop") { setSource(null, ""); liveLevel = SAFE; return; }
    if (b.dataset.src !== "sim") watchGeo();
    await SRC[b.dataset.src]();
  };
}

// ---- decisions (4 per second, like the board) ----
setInterval(() => {
  const now = clock();
  if (!source) { liveLevel = SAFE; return; }
  const { level, track } = tracker.worst(now);
  const live = track && now - track.lastT < CFG.LOST_S;
  liveLevel = level;
  decisions.push({ t: now, level, filt: live ? track.filt : null, trend: live ? track.kf.v : null });
  while (decisions.length && now - decisions[0].t > 60) decisions.shift();
  while (hist.length && now - hist[0].t > 60) hist.shift();
  if (level !== lastLevel) {
    logEvent(`${WORD[level]}${track ? " · " + TYPE[track.type] + " " + track.id + " · RSSI " + fmt(track.filt) : ""}`, level);
    if (level > lastLevel) pins.push({ lat: recv.lat, lon: recv.lon, level, t: new Date() });
    lastLevel = level;
  }
  $("ring").className = "ring l" + level;
  $("word").textContent = source ? WORD[level] : "جاهز";
  $("who").textContent = live ? `${TYPE[track.type]} رقم ${track.id} · ${SUB[level]}` : "مفيش عربية طوارئ مسموعة";
  const f = live ? track.features(now) : null;
  $("kRssi").textContent = live ? fmt(track.filt) : "–";
  $("kDist").textContent = live ? "≈" + fmt(estDist(track)) : "–";
  $("kTrend").textContent = live ? (track.kf.v > 0 ? "+" : "") + fmt(track.kf.v, 1) : "–";
  $("kRate").textContent = f ? fmt(f.rate, 1) : "–";
  vehTable(now);
  rec.tick(now);
}, 1000 / CFG.DECIDE_HZ);

function vehTable(now) {
  const rows = [...tracker.tracks.values()].map(tr => {
    const s = seqs.get(`${tr.type}:${tr.id}`) || { n: 0 }, gone = now - tr.lastT > CFG.LOST_S;
    return `<tr><td>${TYPE[tr.type]} ${tr.id}</td><td><span class="dot" style="background:${LEVEL_COLOR[gone ? 0 : tr.level]}"></span>${gone ? "اختفى" : WORD[tr.level]}</td>
      <td class="num">${fmt(tr.filt)}</td><td class="num">${gone ? "–" : "≈" + fmt(estDist(tr))}</td><td class="num">${s.n}</td></tr>`;
  });
  $("vehTbl").querySelector("tbody").innerHTML = rows.join("") || '<tr><td colspan="5" style="color:var(--dim)">لسه مفيش</td></tr>';
}

// ---- live charts and map, 4 times a second ----
setInterval(() => {
  if (!$("live").classList.contains("on")) return;
  const now = clock(), x = [-30, 0];
  const H = hist.filter(h => now - h.t <= 30), D = decisions.filter(d => now - d.t <= 30);
  const ys = H.map(h => h.rssi), lo = Math.min(-100, ...ys) - 2, hi = Math.max(-40, ...ys) + 2;
  draw($("cRssi"), { x, y: [lo, hi], xFmt: v => (v === 0 ? "now" : v + " s"), yLabel: "dBm",
    series: [{ kind: "dots", xs: H.map(h => h.t - now), ys, color: "#8e8e93", r: 2, alpha: 0.7 },
             { kind: "line", xs: D.map(d => d.t - now), ys: D.map(d => d.filt), color: C.ink, width: 2 }],
    hlines: [{ y: -97, color: "#636366", label: "حساسية الاستقبال −97" }] });
  draw($("cBand"), { x, y: [0, 1], yFmt: () => "", xFmt: () => "", bands: [{ xs: D.map(d => d.t - now).concat([0]), levels: D.map(d => d.level), y0: 0, y1: 1 }] });
  const tr = D.map(d => d.trend).filter(v => v != null), m = Math.max(4, ...tr.map(Math.abs)) + 1;
  draw($("cTrend"), { x, y: [-m, m], xFmt: v => (v === 0 ? "now" : v + " s"), yLabel: "dB/s",
    series: [{ kind: "line", xs: D.map(d => d.t - now), ys: D.map(d => d.trend), color: C.blue, width: 1.8 }],
    hlines: [{ y: 0, color: "#636366", dash: [] }, { y: 1.41, color: C.caution, label: "حد «بيقرّب» في الموديل" }] });
  liveMap(now);
}, 250);

function liveMap(now) {
  const m = maps.live; if (!m || !m.isStyleLoaded()) return;
  const { track } = tracker.worst(now), live = track && now - track.lastT < CFG.LOST_S;
  const center = recv;
  setGeo(m, "est", fc(live ? [circle(center.lat, center.lon, Math.min(estDist(track), 400))] : []),
    { "fill-color": LEVEL_COLOR[liveLevel], "fill-opacity": 0.18, "fill-outline-color": LEVEL_COLOR[liveLevel] });
  setGeo(m, "danger", fc([circle(center.lat, center.lon, 25)]), { "line-color": C.danger, "line-width": 1.2, "line-dasharray": [2, 2] }, "line");
  const pts = [{ type: "Feature", geometry: { type: "Point", coordinates: [center.lon, center.lat] }, properties: { c: "#ffffff", r: 7 } }];
  for (const p of pins.slice(-30)) pts.push({ type: "Feature", geometry: { type: "Point", coordinates: [p.lon, p.lat] }, properties: { c: LEVEL_COLOR[p.level], r: 4 } });
  if (simTruth) {
    const lat = center.lat + simTruth.gap / 111320, lon = center.lon - simTruth.lateral / (111320 * Math.cos((center.lat * Math.PI) / 180));
    pts.push({ type: "Feature", geometry: { type: "Point", coordinates: [lon, lat] }, properties: { c: C.danger, r: 8 } });
  }
  setGeo(m, "pts", fc(pts), { "circle-color": ["get", "c"], "circle-radius": ["get", "r"], "circle-stroke-color": "#000", "circle-stroke-width": 1.5 }, "circle");
}

// ---------------- recording (static points for calibration, pass-bys for trials) ----------------
const rec = {
  mode: null, until: 0, start: 0, packets: [], passAt: null,
  onPacket(p) { if (this.mode) this.packets.push(p); },
  tick(now) {
    if (this.mode === "static") {
      const frac = Math.min(1, (now - this.start) / (this.until - this.start));
      $("recBar").style.width = (frac * 100).toFixed(0) + "%";
      $("recMsg").textContent = `بيسجّل… ${this.packets.length} رسالة`;
      if (now >= this.until) this.finishStatic();
    } else if (this.mode === "trial") {
      $("recMsg").textContent = `تعدية: ${this.packets.length} رسالة${this.passAt ? " · اتعلّمت لحظة العدّية" : ""}`;
    }
  },
  finishStatic() {
    const d = +$("recDist").value, incar = $("recIncar").checked;
    const rssi = this.packets.map(p => p.rssi);
    this.mode = null; $("recBar").style.width = "0";
    if (rssi.length < 5) { $("recMsg").textContent = "وصل أقل من 5 رسايل: قرّب الأجهزة أو اتأكد إن الإسعاف شغال."; return; }
    store.calib.push({ id: Date.now(), d, incar, src: source, name: `${source} ${new Date().toLocaleTimeString("en-GB")}`, rssi });
    save(); renderCalib();
    $("recMsg").textContent = `اتسجّل ${rssi.length} رسالة على ${d} م${incar ? " جوه العربية" : ""}. غيّر المسافة وسجّل تاني.`;
    logEvent(`قياس ${d} م: متوسط ${fmt(A.median(rssi))} dBm`, SAFE);
  },
};
$("recStatic").onclick = () => {
  if (!source) { $("recMsg").textContent = "اختار مصدر إشارة الأول."; return; }
  const now = clock(); Object.assign(rec, { mode: "static", start: now, until: now + +$("recSec").value, packets: [] });
};
$("trialStart").onclick = () => {
  if (!source) { $("recMsg").textContent = "اختار مصدر إشارة الأول."; return; }
  Object.assign(rec, { mode: "trial", start: clock(), packets: [], passAt: null });
  $("trialMark").disabled = false; $("trialStop").disabled = false; $("trialStart").disabled = true;
};
$("trialMark").onclick = () => { rec.passAt = clock(); logEvent("علّمت لحظة العدّية", CAUTION); };
$("trialStop").onclick = () => {
  const t0 = rec.start, pk = rec.packets.map(p => ({ ...p, t: p.t - t0 }));
  store.trials.push({ id: Date.now(), name: `تعدية ${new Date().toLocaleTimeString("en-GB")}`, src: source,
                      speed: +$("trialSpeed").value, passAt: rec.passAt != null ? rec.passAt - t0 : null, packets: pk });
  save(); rec.mode = null;
  $("trialMark").disabled = true; $("trialStop").disabled = true; $("trialStart").disabled = false;
  $("recMsg").textContent = `اتحفظت التعدية (${pk.length} رسالة). شوفها في «التجارب».`;
};

// ---------------- range calculator ----------------
// starting assumptions until calibration: dev-board antennas lose ~12 dB against ideal, n 2.3, 6 dB car body, 6 dB margin
const R = { tx: 9, gain: 0, impl: 12, n: 2.3, body: 6, margin: 6, kmh: 40, phy: "1M" };
const SL = [
  ["tx", "قوة الإرسال", -12, 9, 1, "dBm"], ["gain", "كسب الهوائيات (الاتنين)", 0, 10, 0.5, "dBi"],
  ["impl", "خسارة التنفيذ (بوردة/هوائي)", 0, 30, 1, "dB"], ["n", "معامل الفقد n", 1.6, 4, 0.05, ""],
  ["body", "خسارة جسم العربية", 0, 20, 0.5, "dB"], ["margin", "هامش الـ fading", 0, 15, 1, "dB"],
  ["kmh", "الإسعاف أسرع بـ", 10, 120, 5, "كم/س"]];
function buildSliders() {
  $("sliders").innerHTML = SL.map(([k, l, a, b, s, u]) =>
    `<div class="sl"><label>${l}</label><input type="range" id="sl_${k}" min="${a}" max="${b}" step="${s}" value="${R[k]}"><output id="o_${k}">${R[k]} ${u}</output></div>`).join("") +
    `<div class="row2" style="margin-top:6px"><button id="useCal" ${store.cal ? "" : "disabled"}>استخدم أرقام المعايرة</button></div>`;
  for (const [k, , , , , u] of SL) $("sl_" + k).oninput = e => { R[k] = +e.target.value; $("o_" + k).textContent = R[k] + " " + u; renderRange(); };
  for (const r of document.querySelectorAll("input[name=phy]")) r.onchange = e => { R.phy = e.target.value; renderRange(); };
  $("useCal").onclick = () => {
    if (!store.cal) return;
    R.n = +store.cal.n.toFixed(2); R.body = store.cal.body != null ? +store.cal.body.toFixed(1) : R.body;
    R.impl = Math.round(R.tx + R.gain - A.fspl(1) - store.cal.p1m);       // makes P1m equal to the measured one
    buildSliders(); renderRange();
  };
}
function renderRange() {
  const p = { ...R }, rng = A.maxRange(p), other = A.maxRange({ ...p, phy: p.phy === "1M" ? "coded" : "1M" });
  const warn = rng > 25 ? (rng - 25) / (p.kmh / 3.6) : 0;
  $("rRange").textContent = fmt(rng);
  $("rWarn").textContent = fmt(warn, 1);
  $("rP1").textContent = fmt(A.rxPower(1, p), 1);
  $("rangeNote").innerHTML = `${p.phy === "1M" ? "مع Long Range" : "مع BLE العادي"} المدى كان هيبقى <b>${fmt(other)} م</b>. ` +
    `عند 25 م الإشارة المتوقعة ${fmt(A.rxPower(25, p), 1)} dBm. كل الأرقام دي متوسطات: الإشارة الحقيقية بتتذبذب حواليها بحوالي ±${fmt(store.cal?.sigma ?? 5)} dB، وعشان كده فيه هامش fading. ` +
    `خسارة التنفيذ وجسم العربية و n افتراضات لحد ما القياس يحددهم.`;
  const ds = Array.from({ length: 120 }, (_, i) => Math.pow(10, (i / 119) * 3));
  draw($("cRange"), { x: [1, 1000], logX: true, y: [-115, -20], xLabel: "المسافة (م، لوغاريتمي)", yLabel: "dBm", xFmt: v => v,
    series: [{ kind: "line", xs: ds, ys: ds.map(d => A.rxPower(d, p)), color: C.ink, width: 2 },
             { kind: "line", xs: ds, ys: ds.map(d => A.rxPower(d, { ...p, body: 0 })), color: C.grey, width: 1.2, dash: [5, 4] }],
    hlines: [{ y: A.SENS[p.phy] + p.margin, color: C.caution, label: "حساسية + هامش" }, { y: A.SENS[p.phy], color: C.grey, label: "حساسية الاستقبال" }],
    vlines: [{ x: 25, color: C.danger, label: "25 م" }, { x: rng, color: C.caution, dash: [], label: fmt(rng) + " م" }] });
  const m = maps.range;
  if (m && m.isStyleLoaded()) {
    setGeo(m, "rng", fc([circle(WARRAQ.lat, WARRAQ.lon, rng)]), { "fill-color": C.caution, "fill-opacity": 0.12, "fill-outline-color": C.caution });
    setGeo(m, "oth", fc([circle(WARRAQ.lat, WARRAQ.lon, other)]), { "line-color": C.blue, "line-width": 1.2, "line-dasharray": [2, 2] }, "line");
    setGeo(m, "dz", fc([circle(WARRAQ.lat, WARRAQ.lon, 25)]), { "fill-color": C.danger, "fill-opacity": 0.35 });
  }
}
renderers.range = () => { buildSliders(); if (!maps.range) { maps.range = makeMap("mapRange", WARRAQ, 15.3); maps.range?.on("load", renderRange); } renderRange(); };

// ---------------- calibration ----------------
function calibFit() {
  const open = [], incar = [];
  for (const e of store.calib) for (const r of e.rssi) (e.incar ? incar : open).push({ d: e.d, rssi: r });
  const fit = A.fitPathLoss(open);
  return { fit, body: A.bodyLoss(fit, incar), open, incar };
}
function renderCalib() {
  $("calTbl").querySelector("tbody").innerHTML = [...store.calib].sort((a, b) => a.incar - b.incar || a.d - b.d).map(e =>
    `<tr><td class="num">${e.d} م</td><td>${e.incar ? "جوه عربية" : "مفتوح"}</td><td class="num">${e.rssi.length}</td><td class="num">${fmt(A.median(e.rssi), 1)}</td>
     <td>${e.name || e.src || ""}</td><td><button data-del="${e.id}" class="ghost">مسح</button></td></tr>`).join("") ||
    '<tr><td colspan="6" style="color:var(--dim)">مفيش قياسات لسه</td></tr>';
  for (const b of document.querySelectorAll("[data-del]")) b.onclick = () => { store.calib = store.calib.filter(e => e.id !== +b.dataset.del); save(); renderCalib(); };
  const { fit, body, open, incar } = calibFit();
  $("cP1").textContent = fit ? fmt(fit.p1m, 1) : "–"; $("cN").textContent = fit ? fmt(fit.n, 2) : "–";
  $("cBody").textContent = body != null ? fmt(body, 1) : "–";
  $("calApply").disabled = !fit;
  if (fit) {
    const p1 = Math.round(fit.p1m), hex = A.toHex(-p1);
    $("calOut").textContent =
`rf_config.h (جهاز العربية):
#define P1M_DBM      ${p1}
#define PATH_LOSS_N  ${fit.n.toFixed(2)}f
#define SHADOW_SIGMA ${fit.sigma.toFixed(1)}f

najda_rf_beacon.ino (الإسعاف):   #define P1M_ABS ${-p1}
Android nRF Connect data:        4E4A44020101${"01"}${hex}
iPhone name:                     NJD-A1-${-p1}

calib.json (python rf/ml/train.py --calib):
${JSON.stringify({ p1m: +fit.p1m.toFixed(1), n: +fit.n.toFixed(3), sigma: +fit.sigma.toFixed(2), body_loss_db: body != null ? +body.toFixed(1) : null })}

${fit.N} رسالة · σ = ${fit.sigma.toFixed(1)} dB${store.cal ? "\n(المعايرة مستخدمة في اللوحة)" : ""}`;
  } else $("calOut").textContent = "سجّل قياسات على 3 مسافات مختلفة على الأقل في المكان المفتوح.";
  const all = [...open, ...incar], ys = all.map(p => p.rssi);
  const ds = Array.from({ length: 60 }, (_, i) => Math.pow(10, (i / 59) * 2.2));
  const jit = d => d * Math.exp((Math.random() - 0.5) * 0.08);
  draw($("cCalib"), { x: [0.8, 160], logX: true, y: [Math.min(-100, ...ys) - 2, Math.max(-30, ...ys) + 2], xLabel: "المسافة (م)", yLabel: "RSSI dBm",
    series: [{ kind: "dots", xs: open.map(p => jit(p.d)), ys: open.map(p => p.rssi), color: "#aeaeb2", r: 1.8, alpha: 0.6 },
             { kind: "dots", xs: incar.map(p => jit(p.d)), ys: incar.map(p => p.rssi), color: C.danger, r: 1.8, alpha: 0.6 },
             ...(fit ? [{ kind: "line", xs: ds, ys: ds.map(d => fit.p1m - 10 * fit.n * Math.log10(d)), color: C.ink, width: 2 }] : []),
             ...(fit && body != null ? [{ kind: "line", xs: ds, ys: ds.map(d => fit.p1m - body - 10 * fit.n * Math.log10(d)), color: C.danger, width: 1.4 }] : []),
             { kind: "line", xs: ds, ys: ds.map(d => 9 - A.fspl(d)), color: C.grey, width: 1, dash: [5, 4] }],
    hlines: [{ y: -97, color: C.grey, label: "−97 dBm" }] });
}
$("calApply").onclick = () => {
  const { fit, body } = calibFit(); if (!fit) return;
  store.cal = { p1m: fit.p1m, n: fit.n, sigma: fit.sigma, body }; save(); renderCalib();
  logEvent(`المعايرة اتطبّقت: P1m ${fmt(fit.p1m, 1)} · n ${fmt(fit.n, 2)}`, SAFE);
};
$("calCopy").onclick = () => navigator.clipboard?.writeText($("calOut").textContent);
$("calClear").onclick = () => { if (confirmClear()) { store.calib = []; store.cal = null; save(); renderCalib(); } };
function confirmClear() { return store.calib.length < 3 || window.confirm("امسح كل القياسات؟"); }
renderers.calib = renderCalib;

// ---------------- importing files (calibration and trials) ----------------
async function importFiles(files) {
  const list = [...files], metas = {};
  for (const f of list.filter(f => f.name.endsWith(".json"))) { try { metas[f.name.replace(/\.json$/, "")] = JSON.parse(await f.text()); } catch { /* not ours */ } }
  let nc = 0, nt = 0;
  for (const f of list.filter(f => !f.name.endsWith(".json"))) {
    const pk = A.parseLog(await f.text()), base = f.name.replace(/\.(csv|txt)$/, ""), m = A.metaFromName(f.name), meta = metas[base] || {};
    if (!pk.length) continue;
    if (m.passby || meta.passby) {
      const t0 = pk[0].t;
      store.trials.push({ id: Date.now() + nt, name: base, src: "ملف", speed: meta.speed_mps ?? m.speed,
                          passAt: meta.pass_marks_s?.length ? meta.pass_marks_s[0] - t0 : null, packets: pk.map(p => ({ ...p, t: p.t - t0 })) });
      nt++;
    } else if ((meta.distance_m ?? m.distance) != null) {
      store.calib.push({ id: Date.now() + nc, d: meta.distance_m ?? m.distance, incar: meta.incar ?? m.incar, src: "ملف", name: base, rssi: pk.map(p => p.rssi) });
      nc++;
    }
  }
  save(); renderCalib(); renderTrials();
  return { nc, nt };
}
for (const [zone, input] of [["dropCalib", "fileCalib"], ["dropTrial", "fileTrial"]]) {
  const z = $(zone);
  z.ondragover = e => { e.preventDefault(); z.classList.add("over"); };
  z.ondragleave = () => z.classList.remove("over");
  z.ondrop = async e => { e.preventDefault(); z.classList.remove("over"); await importFiles(e.dataTransfer.files); };
  $(input).onchange = async e => { await importFiles(e.target.files); e.target.value = ""; };
}

// ---------------- trials ----------------
function renderTrials() {
  const box = $("trialList"); box.innerHTML = "";
  const leads = [], rels = [];
  for (const t of [...store.trials].reverse()) {
    const r = A.replayTrial(t.packets.map(p => ({ ...p, p1m: effP1m(p.p1m ?? CFG.P1M_DBM) })), t.passAt);
    if (!r) continue;
    if (r.leadWarn != null) leads.push(r.leadWarn); if (r.release != null) rels.push(r.release);
    const card = document.createElement("div"); card.className = "card trial";
    card.innerHTML = `<div class="meta"><b>${t.name}</b><span>${t.src || ""} · ${t.packets.length} رسالة${t.speed ? " · " + t.speed + " م/ث" : ""}</span>
      <div>التحذير قبل العدّية: <strong>${r.leadWarn != null ? fmt(r.leadWarn, 1) + " ث" : t.passAt == null ? "مفيش علامة عدّية" : "ماحصلش"}</strong></div>
      <div>«وسّع» قبل العدّية: <strong>${r.leadDanger != null ? fmt(r.leadDanger, 1) + " ث" : "–"}</strong></div>
      ${t.speed && r.leadWarn != null ? `<div>يعني على بعد حوالي <strong>${fmt(t.speed * r.leadWarn)} م</strong></div>` : ""}
      <div>البيب وقف بعدها بـ <strong>${r.release != null ? fmt(r.release, 1) + " ث" : "–"}</strong></div>
      <div class="row2"><button class="ghost" data-dl="${t.id}">تحميل CSV</button><button class="ghost" data-rm="${t.id}">مسح</button></div></div>
      <div><canvas class="chart tall"></canvas><canvas class="chart band"></canvas></div>`;
    box.appendChild(card);
    const [c1, c2] = card.querySelectorAll("canvas"), x = [r.times[0] - r.t0 - 0.5, r.times[r.times.length - 1] - r.t0];
    const ys = t.packets.map(p => p.rssi);
    const v = t.passAt != null ? [{ x: t.passAt, color: C.danger, dash: [], label: "العدّية" }] : [];
    requestAnimationFrame(() => {
      draw(c1, { x, y: [Math.min(-100, ...ys) - 2, Math.max(-40, ...ys) + 2], yLabel: "dBm", xFmt: v => v + " s",
        series: [{ kind: "dots", xs: t.packets.map(p => p.t), ys, color: "#8e8e93", r: 2, alpha: 0.7 },
                 { kind: "line", xs: r.times.map(q => q - r.t0), ys: r.filt, color: C.ink, width: 2 }], vlines: v });
      draw(c2, { x, y: [0, 1], xFmt: () => "", yFmt: () => "", bands: [{ xs: r.times.map(q => q - r.t0), levels: r.levels, y0: 0, y1: 1 }], vlines: v });
    });
  }
  for (const b of box.querySelectorAll("[data-rm]")) b.onclick = () => { store.trials = store.trials.filter(t => t.id !== +b.dataset.rm); save(); renderTrials(); };
  for (const b of box.querySelectorAll("[data-dl]")) b.onclick = () => {
    const t = store.trials.find(q => q.id === +b.dataset.dl);
    const csv = "host_s,kind,ms,type,id,f1,f2,f3,f4,f5\n" + t.packets.map(p => `${p.t.toFixed(3)},RF,${Math.round(p.t * 1000)},${p.type},${p.id},0,${p.rssi},,,${p.p1m}`).join("\n");
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" })); a.download = `passby_${t.speed || 0}mps_${t.id}.csv`; a.click();
  };
  if (!store.trials.length) box.innerHTML = '<div class="card note">مفيش تجارب لسه. من «مباشر»: اختار المصدر ← «ابدأ تعدية» ← حد يعدّي بالإسعاف ← «عدّى دلوقتي» لحظة ما يعدّي ← «خلّص».</div>';
  $("tN").textContent = store.trials.length;
  $("tLead").textContent = leads.length ? fmt(A.median(leads), 1) : "–";
  $("tOk").textContent = leads.length ? Math.round((100 * leads.filter(l => l >= 4).length) / store.trials.length) + "%" : "–";
  $("tRel").textContent = rels.length ? fmt(A.median(rels), 1) : "–";
}
renderers.trials = renderTrials;

// ---------------- model ----------------
const FEAT_AR = { mean_pathloss_db: "متوسط الفقد (آخر 2 ث)", std_db: "تذبذب الإشارة", slope_db_s: "ميل الإشارة",
                  rate_pps: "عدد الرسايل/ث", filt_pathloss_db: "الفقد بعد الفلتر", trend_db_s: "اتجاه الإشارة" };
const UNIT = { mean_pathloss_db: "dB", std_db: "dB", slope_db_s: "dB/s", rate_pps: "/ث", filt_pathloss_db: "dB", trend_db_s: "dB/s" };
// a branch whose leaves all give the same answer is one leaf (as in model.h)
function fold(n) {
  if (n.leaf != null) return n;
  const l = fold(n.l), r = fold(n.r);
  if (l.leaf != null && r.leaf != null && l.leaf === r.leaf) return { leaf: l.leaf, n: n.n };
  return { ...n, l, r };
}
function renderTree() {
  const W = 640, nodes = [], edges = [];
  let leafX = 0;
  (function walk(n, depth) {
    if (n.leaf != null) { const x = leafX++; nodes.push({ n, x, depth }); return x; }
    const xl = walk(n.l, depth + 1), xr = walk(n.r, depth + 1), x = (xl + xr) / 2;
    nodes.push({ n, x, depth }); edges.push([x, depth, xl, depth + 1, "نعم"], [x, depth, xr, depth + 1, "لا"]);
    return x;
  })(fold(TREE), 0);
  const maxD = Math.max(...nodes.map(q => q.depth)), cols = leafX, BW = 180, BH = 52, GY = 96;
  const X = x => 80 + (x / Math.max(cols - 1, 1)) * (W - 160), Y = d => 20 + d * GY;
  const H = Y(maxD) + BH + 10;
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" style="direction:ltr" font-family="IBM Plex Sans Arabic, sans-serif">`;
  for (const [x1, d1, x2, d2, lab] of edges) {
    svg += `<path d="M${X(x1)} ${Y(d1) + BH} C ${X(x1)} ${Y(d1) + BH + 24}, ${X(x2)} ${Y(d2) - 24}, ${X(x2)} ${Y(d2)}" fill="none" stroke="#48484a"/>`;
    svg += `<text x="${(X(x1) + X(x2)) / 2 + (x2 < x1 ? -10 : 10)}" y="${(Y(d1) + BH + Y(d2)) / 2}" fill="#8e8e93" font-size="11" text-anchor="middle">${lab}</text>`;
  }
  for (const { n, x, depth } of nodes) {
    const cx = X(x), y = Y(depth);
    if (n.leaf != null) {
      svg += `<rect x="${cx - 62}" y="${y}" width="124" height="${BH}" rx="12" fill="${LEVEL_COLOR[n.leaf]}" fill-opacity=".16" stroke="${LEVEL_COLOR[n.leaf]}"/>
              <text x="${cx}" y="${y + 23}" fill="#f5f5f7" font-size="15" font-weight="600" text-anchor="middle">${WORD[n.leaf]}</text>
              <text x="${cx}" y="${y + 41}" fill="#8e8e93" font-size="10.5" text-anchor="middle">${n.n.toLocaleString("en")} حالة تدريب</text>`;
    } else {
      svg += `<rect x="${cx - BW / 2}" y="${y}" width="${BW}" height="${BH}" rx="12" fill="#1c1c1f" stroke="#48484a"/>
              <text x="${cx}" y="${y + 22}" fill="#f5f5f7" font-size="12.5" text-anchor="middle">${FEAT_AR[n.f] || n.f}</text>
              <text x="${cx}" y="${y + 40}" fill="#64d2ff" font-size="12.5" text-anchor="middle">≤ ${n.thr} ${UNIT[n.f] || ""}</text>`;
    }
  }
  $("treeBox").innerHTML = svg + "</svg>";
}
async function renderModel() {
  renderTree();
  try {
    const m = await (await fetch("../data/metrics.json")).json();
    const rows = [["شجرة القرار (على الـ ESP32)", m.model], ["قاعدة فيزيائية من غير تعلّم", m.rule_distance_slope], ["حد RSSI ثابت (أول نسخة)", m.old_firmware_rssi_threshold]];
    $("simTbl").innerHTML = `<thead><tr><th>النظام</th><th>نبّه قبل 25 م</th><th>متوسط المهلة</th><th>إزعاج من غير لازمة</th><th>البيب بيقف بعد</th></tr></thead><tbody>` +
      rows.map(([n, r]) => `<tr><td>${n}</td><td class="num">${r.warned_before_25m_pct}%</td><td class="num">${r.median_warning_lead_s} ث</td><td class="num">${r.needless_alarm_pct}%</td><td class="num">${r.median_alarm_after_pass_s} ث</td></tr>`).join("") +
      `<tr><td style="color:var(--dim)">اللي الراديو سمح بيه</td><td class="num" style="color:var(--dim)">${m.model.audible_before_25m_pct}%</td><td></td><td></td><td></td></tr></tbody>`;
    $("simNote").textContent = `${m.test_runs} سيناريو اختبار · شجرة عمقها ${m.depth}`;
    const t = await (await fetch("../data/tradeoff.json")).json();
    const front = pts => { const s = [...pts].sort((a, b) => a[0] - b[0]); const f = []; let best = -1; for (const p of s) if (p[1] > best) { f.push(p); best = p[1]; } return f; };
    const ser = [["model", C.ink, "شجرة القرار"], ["rule", C.blue, "قاعدة فيزيائية"], ["old", C.grey, "حد RSSI ثابت"]].flatMap(([k, c]) => {
      const pts = t[k].map(p => [p.needless_alarm_pct, p.warned_before_25m_pct]), f = front(pts);
      return [{ kind: "dots", xs: pts.map(p => p[0]), ys: pts.map(p => p[1]), color: c, r: 2.5, alpha: 0.4 }, { kind: "line", xs: f.map(p => p[0]), ys: f.map(p => p[1]), color: c, width: 2 }];
    });
    draw($("cTrade"), { x: [0, 40], y: [0, 100], series: ser, xLabel: "إزعاج من غير لازمة (% من الوقت)", yLabel: "نبّه قبل 25 م %", xFmt: v => v + "%", yFmt: v => v + "%" });
    $("tradeLegend").innerHTML = [["شجرة القرار", C.ink], ["قاعدة فيزيائية", C.blue], ["حد RSSI ثابت", C.grey]].map(([n, c]) => `<span><i style="background:${c}"></i>${n}</span>`).join("");
  } catch { $("simNote").textContent = "ملفات النتايج مش موجودة: شغّل rf/ml/train.py و tradeoff.py"; }
}
renderers.model = renderModel;

// ---------------- product ----------------
function renderProduct() {
  const fit = calibFit().fit, distinct = new Set(store.calib.filter(e => !e.incar).map(e => e.d)).size;
  const leads = store.trials.map(t => A.replayTrial(t.packets.map(p => ({ ...p, p1m: effP1m(p.p1m ?? CFG.P1M_DBM) })), t.passAt)?.leadWarn).filter(v => v != null);
  const ok = leads.filter(l => l >= 4).length;
  const steps = [
    ["المحاكاة والتصميم", "نموذج القناة، الـ link budget، الموديل، والكود على البوردة والموبايل واللابتوب", "done", "خلصت"],
    ["القياس والمعايرة", "قياس RSSI على 8 مسافات + جوه عربية، ونطلّع P1m و n وخسارة جسم العربية", fit ? "done" : "now", fit ? `خلصت · n = ${fit.n.toFixed(2)}` : `${distinct} من 3+ مسافات`],
    ["تعديات مضبوطة", "20 تعدية بسرعات مختلفة في مكان فاضي. الهدف: تحذير ≥ 4 ث في أكتر من 80%", store.trials.length >= 5 && ok / store.trials.length >= 0.8 ? "done" : store.trials.length ? "now" : "",
     store.trials.length ? `${store.trials.length} تعدية · ${ok} فيها ≥ 4 ث` : "لسه"],
    ["سواقين حقيقيين", "10 سواقين: بيفهموا البيب؟ بيتحركوا يمين في أقل من 3 ث من غير شرح؟", "", "لسه"],
    ["تجربة ميدانية", "عربية إسعاف واحدة + 20–30 عربية أسطول لمدة شهر: وقت الوصول، والسواقين قفلوا الجهاز ولا لأ", "", "لسه"]];
  $("ladder").innerHTML = steps.map(([h, p, s, st], i) => `<div class="step ${s}"><div class="n">المرحلة ${i + 1}</div><h4>${h}</h4><p>${p}</p><div class="st">${s === "done" ? "✓ " : ""}${st}</div></div>`).join("");
  const layers = [
    ["الأساس · جاهز كنموذج", "جهاز صغير في العربية", "ESP32 + بازر + لمبتين، بيتشحن من الولاعة أو USB. من غير موبايل ولا pairing ولا نت.", "أساطيل التاكسي والأوبر والنقل والميكروباص"],
    ["جاهز على أندرويد", "الموبايل كجهاز عربية", "صفحة الويب بتسمع البلوتوث على Chrome أندرويد. على الآيفون محتاج تطبيق، والـ beacon بيبعت Service UUID عشان يسمع في الخلفية.", "اللي عايز يجرّب من غير جهاز"],
    ["من سيستم نجدة", "لافتات الطريق", "لافتة إلكترونية على الدائري تكتب «إسعاف قادم – وسّع يمين» لما نجدة تبعت الإسعاف.", "كل الناس على الطريق، من غير أي جهاز"],
    ["شراكة", "Waze وGoogle Maps", "الحادثة والطرق المقفولة تظهر في تطبيقات الملاحة اللي الناس بتستخدمها أصلًا.", "السواقين اللي معاهم موبايل"],
    ["شراكة · مرحلة متأخرة", "Cell Broadcast", "رسالة طوارئ لكل الموبايلات في المنطقة من غير تطبيق، عن طريق شركات المحمول.", "الكل في منطقة الحادثة"],
    ["المستقبل", "V2X", "المعيار العالمي اللي العربيات الجديدة بتنبّه بيه للطوارئ. BLE هو الحل الرخيص لعربيات النهارده.", "العربيات الجديدة"]];
  $("layers").innerHTML = layers.map(([tag, h, p, who]) => `<div class="layer"><div class="tag">${tag}</div><h4>${h}</h4><p>${p}</p><div class="who">${who}</div></div>`).join("");
  $("bom").innerHTML = `<thead><tr><th>القطعة</th><th>تقريبًا</th></tr></thead><tbody>` +
    [["ESP32-C3 (BLE 5 + Long Range)", "2–3 $"], ["بازر + لمبتين + مقاومات", "0.5 $"], ["منظّم 12V → 3.3V / USB-C", "0.5 $"], ["PCB صغيرة", "0.5 $"], ["علبة بلاستيك", "1 $"],
     ["<b>المجموع (مكونات)</b>", "<b>حوالي 5–6 $</b>"]].map(([a, b]) => `<tr><td>${a}</td><td class="num">${b}</td></tr>`).join("") +
    `<tr><td colspan="2" style="color:var(--dim)">أسعار تقريبية للكميات، من غير تصنيع وشحن وجمارك.</td></tr></tbody>`;
  $("risks").innerHTML = `<thead><tr><th>المشكلة</th><th>الحل</th></tr></thead><tbody>` +
    [["المدى جوه العربية محدود", "Long Range (Coded PHY) على ESP32-C3/S3، وهوائي أحسن على سقف الإسعاف"],
     ["حد يعمل إسعاف مزيّف", "رسالة موقّعة بمفتاح بتصدره هيئة الإسعاف، والجهاز يتجاهل أي رسالة مش موقّعة"],
     ["الإزعاج بيخلّي الناس تقفله", "الـ beacon يشتغل بس مع السارينة، والموديل متظبط على إزعاج قليل"],
     ["الإسعاف ورايا ولا في الناحية التانية؟", "اتجاه الإشارة (بيقرّب/بيبعد) + اتجاه الإسعاف من GPS في الرسالة"],
     ["الآيفون في الخلفية", "Service UUID ثابت في الـ beacon (اتضاف) + تطبيق iOS"],
     ["الموافقات", "شراكة مع هيئة الإسعاف والمرور، والتجربة الأولى على أسطول خاص"]].map(([a, b]) => `<tr><td>${a}</td><td>${b}</td></tr>`).join("") + "</tbody>";
}
renderers.product = renderProduct;

// ---------------- start ----------------
maps.live = makeMap("mapLive", WARRAQ, 17);
buildSliders(); renderCalib(); renderTrials();
if (["127.0.0.1", "localhost"].includes(location.hostname)) document.querySelector('[data-src="laptop"]').click();
window.addEventListener("resize", () => { for (const k of Object.keys(renderers)) if ($(k).classList.contains("on")) renderers[k](); });
