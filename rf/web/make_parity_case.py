"""Writes parity_case.json: simulated packets plus what the firmware's C++ (najda_rf.h) decides on them.
test_parity.mjs then runs the browser code on the same packets and compares."""
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ml"))
import sim  # noqa: E402

rng = np.random.default_rng(11)
nat = sim.Native(Path(__file__).resolve().parents[1] / "firmware" / "najda_rf_car", tag="parity")
cases = []
for _ in range(20):
    sc = sim.random_scenario(rng)
    pt, pr = sim.simulate_packets(sc, rng)
    T = sim.run_duration(sc)
    f, tf = nat.extract(pt, pr, T, sc.ch.p1m_sent)
    lv, tl = nat.levels(pt, pr, T, sc.ch.p1m_sent)
    cases.append({"p1m": round(sc.ch.p1m_sent), "T": T, "pt": pt.astype(np.float32).tolist(), "pr": pr.tolist(),
                  "feat_t": tf.tolist(), "feat": f.tolist(), "lv_t": tl.tolist(), "lv": lv.tolist()})
Path(__file__).with_name("parity_case.json").write_text(json.dumps(cases))
print(f"{len(cases)} runs, {sum(len(c['pt']) for c in cases)} packets")
