"""Read ZPJ's exported labels (zpj_labels_*.json, newest wins per key) and measure, at the drawn bar (bars <= t only),
the things his notes name (2026-11-05):
- 07-08: MA10 and MA20 did not spread apart; MA5 did not change slope with this bar's rise.
- 02-06: many flat bars nearby = inactive market, he usually skips.
- 04-23 / 07-08: tangle stalled far above MA20 (tangle_where.py).
Not a backtest."""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "e08_backtest" / "runs" / "2026-11-04_20_学生归纳入场离场_claude"))
import kit  # noqa: E402

UTC = dt.timezone.utc


def latest_labels():
    out = {}
    for f in sorted(HERE.glob("zpj_labels_*.json")):
        for lab in json.loads(f.read_text(encoding="utf-8"))["labels"]:
            out[lab["key"]] = lab
    return out


def measures(d, s, t):
    m, u0, H, L, C = d["ma"], float(d["u"][t]), d["H"], d["L"], d["C"]
    v = {p: s * np.diff(m[p]) / u0 for p in (5, 10, 20)}       # v[p][i] = speed from bar i to i+1
    w = np.arange(t - 10, t)
    ext = L if s > 0 else H
    rng = (H - L) / u0
    return {
        "MA5 speed change at t (u/bar)": v[5][t - 1] - v[5][t - 2],
        "MA5 speed at t": v[5][t - 1],
        "MA10-MA20 gap change at t (u)": (v[10][t - 1] - v[20][t - 1]),
        "MA10-MA20 gap change last 3 (u)": float(np.sum(v[10][t - 3:t] - v[20][t - 3:t])),
        "closest to MA20 in 10 bars (u)": min(s * (ext[i] - m[20][i]) for i in w) / u0,
        "flat bars H=L in last 20": int(np.sum(H[t - 19:t + 1] == L[t - 19:t + 1])),
        "tiny bars range<0.2u in last 20": int(np.sum(rng[t - 19:t + 1] < 0.2)),
        "MA20 speed at t": v[20][t - 1],
    }


if __name__ == "__main__":
    labs = latest_labels()
    rows = []
    for k, lab in labs.items():
        cid = "tianqin:" + lab["contract"]
        d = kit.load(cid, lab["tf"])
        s = 1 if lab["dir"] == "long" else -1
        t = int(np.where(d["T"] == int(dt.datetime.strptime(lab["time"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()))[0][0])
        rows.append((lab, measures(d, s, t)))
    rows.sort(key=lambda x: {"ok": 0, "so-so": 1, "bad": 2}.get(x[0].get("verdict"), 3))
    head = [f"{(lab.get('verdict') or '-')[:5]} {lab['tf']} {lab['time'][5:10]}" for lab, _ in rows]
    print(f"{'measure':34s} " + " ".join(f"{h:>15s}" for h in head))
    for key in rows[0][1]:
        vals = [c[key] for _, c in rows]
        print(f"{key:34s} " + " ".join(f"{v:15.2f}" if isinstance(v, float) else f"{v:15d}" for v in vals))
