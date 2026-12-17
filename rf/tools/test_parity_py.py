"""python rf/tools/test_parity_py.py  (after python rf/web/make_parity_case.py): Python twin vs the firmware's C++."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from najda_rf import Track, parse_name, parse_payload  # noqa: E402
from najda_model import CFG  # noqa: E402
import numpy as np  # noqa: E402

assert parse_name("NJD-A1") == {"type": 1, "id": 1, "seq": 0, "p1m": int(CFG["P1M_DBM"])}
assert parse_name("NJD-F12-55")["p1m"] == -55 and parse_name("NJD-X1") is None and parse_name("iPhone") is None
assert parse_payload(bytes([78, 74, 68, 2, 1, 7, 9, 59])) == {"type": 1, "id": 7, "seq": 9, "p1m": -59}
cases = json.loads((Path(__file__).resolve().parents[1] / "web" / "parity_case.json").read_text())
worst = 0.0; diff = n_lv = 0
for c in cases:
    step = 1 / CFG["DECIDE_HZ"]
    tr, i, k = Track(1, 1, c["p1m"]), 0, 0
    s = 1
    while True:
        now = float(np.float32(s * step)); s += 1
        if now >= c["T"]:
            break
        while i < len(c["pt"]) and c["pt"][i] <= now:
            tr.add(c["pt"][i], c["pr"][i]); i += 1
        if tr.last_t < 0 or now - tr.last_t > CFG["LOST_S"]:
            continue
        f = tr.features(now)
        if f is None:
            continue
        if k >= len(c["feat"]):
            break
        worst = max(worst, max(abs(a - b) for a, b in zip(f, c["feat"][k]))); k += 1
    tr, i = Track(1, 1, c["p1m"]), 0
    for now, want in zip(c["lv_t"], c["lv"]):
        while i < len(c["pt"]) and c["pt"][i] <= now:
            tr.add(c["pt"][i], c["pr"][i]); i += 1
        n_lv += 1; diff += tr.decide(now) != want
print(f"max feature difference {worst:.2e}, level mismatches {diff} of {n_lv}")
assert worst < 0.05 and diff / n_lv < 0.002, "PARITY FAILED"
print("parity OK")
