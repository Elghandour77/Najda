// node rf/web/test_parity.mjs  (after python rf/web/make_parity_case.py)
import { readFileSync } from "fs";
import { Track } from "./najda_rf.js";
import { CFG } from "./model.js";
const cases = JSON.parse(readFileSync(new URL("./parity_case.json", import.meta.url)));
let worstFeat = 0, levelDiff = 0, levelN = 0;
for (const c of cases) {
  const step = 1 / CFG.DECIDE_HZ;
  // features
  let tr = new Track(1, 1, c.p1m), i = 0, k = 0;
  for (let s = 1; ; s++) {
    const now = Math.fround(s * step); if (now >= c.T) break;   // C++ steps in float
    while (i < c.pt.length && c.pt[i] <= now) { tr.add(c.pt[i], c.pr[i]); i++; }
    if (tr.lastT < 0 || now - tr.lastT > CFG.LOST_S) continue;
    const f = tr.features(now); if (!f) continue;
    const want = c.feat[k++]; if (!want) break;
    const got = [f.mean, f.std, f.slope, f.rate, f.filt, f.trend];
    for (let j = 0; j < 6; j++) worstFeat = Math.max(worstFeat, Math.abs(got[j] - want[j]));
  }
  // levels
  tr = new Track(1, 1, c.p1m); i = 0;
  c.lv_t.forEach((now, n) => {
    while (i < c.pt.length && c.pt[i] <= now) { tr.add(c.pt[i], c.pr[i]); i++; }
    levelN++; if (tr.decide(now) !== c.lv[n]) levelDiff++;
  });
}
console.log(`max feature difference ${worstFeat.toExponential(2)}, level mismatches ${levelDiff} of ${levelN}`);
if (worstFeat > 0.05 || levelDiff / levelN > 0.002) { console.log("PARITY FAILED"); process.exit(1); }
console.log("parity OK");
