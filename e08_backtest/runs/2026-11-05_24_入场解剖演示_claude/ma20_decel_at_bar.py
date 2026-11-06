"""ZPJ 2026-11-05: on the two 'not good' 60m examples the MA20 slowdown was already visible ON the drawn bar
(he would have stood aside). Look for a number at bar t (bars <= t only) that separates them from the 5 'ok' ones.
Prints the MA20 / MA10 speed path into the bar and several candidate measures. Not a backtest."""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-04_20_学生归纳入场离场_claude"))
import kit  # noqa: E402

UTC = dt.timezone.utc
rev = json.loads((HERE / "zpj_review.json").read_text(encoding="utf-8"))
rows = []
for r in rev["reviews"]:
    d = kit.load(r["contract_id"], r["tf"])
    s = 1 if r["dir"] == "long" else -1
    t = int(np.where(d["T"] == int(dt.datetime.strptime(r["time"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()))[0][0])
    m, u0, C = d["ma"], float(d["u"][t]), d["C"]
    v = {p: np.r_[np.nan, s * np.diff(m[p]) / u0] for p in (5, 10, 20, 35, 60)}
    path20 = v[20][t - 9:t + 1]
    path10 = v[10][t - 9:t + 1]
    c = {
        "v20_t": v[20][t],
        "v20_t/max10": v[20][t] / np.nanmax(v[20][t - 10:t]),
        "v20 mean last5 / prev5": np.nanmean(v[20][t - 4:t + 1]) / np.nanmean(v[20][t - 9:t - 4]),
        "v20 slope of path (10 bars)": np.polyfit(np.arange(10), path20, 1)[0],
        "v20_t / v35_t": v[20][t] / v[35][t],
        "v20_t / v60_t": v[20][t] / v[60][t],
        "(MA20-MA60) change 10 bars (u)": s * ((m[20][t] - m[60][t]) - (m[20][t - 10] - m[60][t - 10])) / u0,
        "(MA10-MA20) change 10 bars (u)": s * ((m[10][t] - m[20][t]) - (m[10][t - 10] - m[20][t - 10])) / u0,
        "v10 mean last10 (pre-bar)": np.nanmean(v[10][t - 10:t]),
        "MA20 move/last-20-bar price range": s * (m[20][t] - m[20][t - 20]) / (d["H"][t - 19:t + 1].max() - d["L"][t - 19:t + 1].min()),
    }
    rows.append((r, c, path20, path10))

keys = list(rows[0][1].keys())
for k in keys:
    ok = [c[k] for r, c, *_ in rows if r["verdict"] == "ok"]
    bad = [c[k] for r, c, *_ in rows if r["verdict"] == "bad"]
    sep = "SEPARATES" if (max(bad) < min(ok) or min(bad) > max(ok)) else ""
    print(f"{k:36s} ok {min(ok):+7.3f}..{max(ok):+7.3f}   bad {bad[0]:+7.3f}, {bad[1]:+7.3f}   {sep}")
print()
for r, c, p20, p10 in rows:
    print(f"{r['verdict']:6s} {r['tf']:4s} {r['time']}  MA20 speed t-9..t: {' '.join(f'{x:+.2f}' for x in p20)}")
    print(f"{'':6s} {'':4s} {'':16s}  MA10 speed t-9..t: {' '.join(f'{x:+.2f}' for x in p10)}")
