"""Operating curves: for each system, sweep its sensitivity and record (needless alarms %, overtakes warned before 25 m %).
A system is better if its curve sits higher at the same needless-alarm level. Run after train.py.
Output: rf/docs/figs/tradeoff.png and rf/ml/tradeoff.json"""
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim, train  # noqa: E402
from sklearn.tree import DecisionTreeClassifier  # noqa: E402

HERE = Path(__file__).resolve().parent
runs = train.make_runs(500, 3, None)                 # fresh runs, not used for training or model choice
nat = sim.Native(tag="feat")
X, y, g = train.dataset(train.make_runs(1500, 1, None), nat)
counts = np.bincount(y, minlength=3)
out = {"model": [], "rule": [], "old": []}

for depth in (3, 4, 5):
    for alpha in (0.0, 0.25, 0.5, 0.75, 1.0, 1.25):
        w = (counts.sum() / (3 * counts)) ** alpha
        clf = DecisionTreeClassifier(max_depth=depth, min_samples_leaf=150, class_weight=dict(enumerate(w)), random_state=0).fit(X, y)
        d = HERE / "native" / f"sweep_{depth}_{alpha}"; d.mkdir(exist_ok=True)
        (d / "model.h").write_text(train.tree_to_c(clf))
        r = train.score(runs, sim.Native(d, tag=f"sweep_{depth}_{alpha}").levels)
        out["model"].append({"depth": depth, "alpha": alpha, **{k: r[k] for k in ("needless_alarm_pct", "warned_before_25m_pct", "median_warning_lead_s")}})
for body in (0, 2, 4, 6, 8, 10, 12, 14):
    d = HERE / "native" / f"rule_{body}"; d.mkdir(exist_ok=True)
    (d / "model.h").write_text((HERE / "baseline_rule.h").read_text().replace("body = 6.0f", f"body = {body}.0f"))
    r = train.score(runs, sim.Native(d, tag=f"rule_{body}").levels)
    out["rule"].append({"body_db": body, **{k: r[k] for k in ("needless_alarm_pct", "warned_before_25m_pct", "median_warning_lead_s")}})
for thr in (-95, -92, -89, -86, -83, -80, -77, -74):
    def old(pt, pr, T, p1m=None, thr=thr):
        step = 0.25; t = np.arange(step, T, step, dtype=np.float32); strong = pt[pr >= thr]
        if not len(strong):
            return np.zeros(len(t), int), t
        idx = np.searchsorted(strong, t, side="right"); last = np.where(idx > 0, strong[np.maximum(idx - 1, 0)], -1e9)
        return np.where(t - last <= 1.0, 2, 0), t
    r = train.score(runs, old)
    out["old"].append({"threshold_dbm": thr, **{k: r[k] for k in ("needless_alarm_pct", "warned_before_25m_pct", "median_warning_lead_s")}})
(HERE / "tradeoff.json").write_text(json.dumps(out, indent=1))
(HERE.parent / "web" / "data").mkdir(exist_ok=True)
(HERE.parent / "web" / "data" / "tradeoff.json").write_text(json.dumps(out))
for p in (HERE / "native").glob("track_sweep_*.so"): p.unlink()
for p in (HERE / "native").glob("track_rule_*.so"): p.unlink()

import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
fig, ax = plt.subplots(figsize=(6.4, 4.2))
def front(pts):
    pts = sorted(pts, key=lambda p: p[0]); f, best = [], -1
    for p in pts:
        if p[1] > best: f.append(p); best = p[1]
    return np.array(f)
for key, lab, st in (("model", "decision tree on the ESP32", dict(c="black", marker="o")),
                     ("rule", "physics rule (path-loss distance)", dict(c="#777", marker="s")),
                     ("old", "RSSI threshold (first sketch)", dict(c="#bbb", marker="^"))):
    pts = [(p["needless_alarm_pct"], p["warned_before_25m_pct"]) for p in out[key]]
    a = np.array(pts); ax.scatter(a[:, 0], a[:, 1], s=14, alpha=.35, **st)
    f = front(pts); ax.plot(f[:, 0], f[:, 1], lw=1.6, label=lab, **st)
ax.set_xlabel("needless alarms: vehicle > 60 m and not coming (% of time)")
ax.set_ylabel("overtakes warned before 25 m (%)"); ax.set_xlim(0, 40); ax.set_ylim(0, 100)
ax.legend(frameon=False, loc="lower right"); fig.tight_layout(); fig.savefig(HERE.parent / "docs" / "figs" / "tradeoff.png", dpi=160)
for k in out:
    print(k, [(p["needless_alarm_pct"], p["warned_before_25m_pct"]) for p in out[k]])
