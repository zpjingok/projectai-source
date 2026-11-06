"""ZPJ 2026-11-05 on p2701 60m long 2026-04-23 21:00: MA20/35/60 are fine; what costs points is the dynamic
relationship of MA3/MA5/MA10/MA20 over the 10 bars before the entry bar. Measure that window on all 7 reviewed
examples (bars t-10..t-1 plus t). Not a backtest."""
import datetime as dt
import itertools
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-04_20_学生归纳入场离场_claude"))
import kit  # noqa: E402

UTC = dt.timezone.utc
FAST = (3, 5, 10, 20)
rev = json.loads((HERE / "zpj_review.json").read_text(encoding="utf-8"))
res = []
for r in rev["reviews"]:
    if r["verdict"] == "so-so":
        continue
    d = kit.load(r["contract_id"], r["tf"])
    s = 1 if r["dir"] == "long" else -1
    t = int(np.where(d["T"] == int(dt.datetime.strptime(r["time"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()))[0][0])
    m, u0 = d["ma"], float(d["u"][t])
    w = range(t - 10, t)                                   # the 10 bars before the entry bar
    # 1. crossings among the 6 pairs of fast MAs inside the window (tangling)
    cross = 0
    for a, b in itertools.combinations(FAST, 2):
        sg = np.sign(s * (m[a][t - 11:t] - m[b][t - 11:t]))
        cross += int(np.sum(sg[1:] != sg[:-1]))
    # 2. bars in the window where the fast MAs are in perfect trend order 3>5>10>20
    order_ok = sum(all(s * (m[a][i] - m[b][i]) > 0 for a, b in zip(FAST, FAST[1:])) for i in w)
    # 3. MA3/MA5 below MA10 (bars) and below MA20 (bars)
    below10 = sum(s * (min(s * m[3][i], s * m[5][i]) * s - m[10][i]) < 0 for i in w)
    below20 = sum(s * (m[3][i] - m[20][i]) < 0 for i in w)
    # 4. fan width MA3-MA20: max in window vs at t-1 (how much it folded) and spread of MA3/5/10 (bundle tightness)
    fan = s * (m[3] - m[20]) / u0
    bundle = np.array([max(m[3][i], m[5][i], m[10][i]) - min(m[3][i], m[5][i], m[10][i]) for i in w]) / u0
    # 5. MA10 speed in the window and how many bars it was flat or against (<0.05u)
    v10 = s * np.diff(m[10][t - 11:t]) / u0
    v5 = s * np.diff(m[5][t - 11:t]) / u0
    res.append((r, {
        "pair crossings (6 pairs, 10 bars)": cross,
        "bars in order 3>5>10>20": order_ok,
        "bars MA3 below MA20": below20,
        "fan MA3-MA20 at t-1 / max in window": fan[t - 1] / np.nanmax(fan[t - 10:t]),
        "fan MA3-MA20 at t-1 (u)": fan[t - 1],
        "MA3/5/10 bundle width mean (u)": bundle.mean(),
        "MA10 bars flat/against": int(np.sum(v10 < 0.05)),
        "MA10 speed mean": v10.mean(),
        "MA5 speed mean": v5.mean(),
        "MA5 sign flips": int(np.sum(np.sign(v5[1:]) != np.sign(v5[:-1]))),
    }))
keys = list(res[0][1])
print(f"{'measure':40s} " + " ".join(f"{(r['verdict'] + ' ' + r['tf'] + ' ' + r['time'][5:10]):>17s}" for r, _ in res))
for k in keys:
    vals = [c[k] for _, c in res]
    ok = [c[k] for r, c in res if r["verdict"] == "ok"]
    bad = [c[k] for r, c in res if r["verdict"] == "bad"]
    flag = " <- bad outside ok range" if (min(bad) > max(ok) or max(bad) < min(ok)) else (
        " <- #1 (04-23) outside ok range" if (bad[0] > max(ok) or bad[0] < min(ok)) else "")
    print(f"{k:40s} " + " ".join(f"{v:17.2f}" if isinstance(v, float) else f"{v:17d}" for v in vals) + flag)
