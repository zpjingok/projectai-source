"""ZPJ 2026-11-05: 'MA10 flat too long -> it will break MA20's rise; MA20 turns down or goes flat'.
SMA arithmetic makes this computable at the drawn bar: MA_p moves by (C_new - C_{t+1-p})/p, and the closes that
will drop out of the window are already on the chart. So, if price simply stays at the drawn close:
  runway_p = how many bars MA_p keeps rising before it stops (old closes catch up with today's close)
  vfreeze_p = MA_p's average speed over the next 5 bars in that frozen world (u/bar)
Plus how long MA10 has already been flat. Uses bars <= t only. Not a backtest."""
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
FLAT = 0.05      # |MA10 speed| below 0.05u per bar counts as flat


def runway(C, s, t, p, horizon=40):
    """Bars until MA_p stops rising (in direction s) if every future close equals C[t]."""
    for h in range(1, horizon + 1):
        old = C[t + h - p]                     # close leaving the window at step h (index <= t while h <= p)
        if t + h - p > t:
            return h                           # window is all frozen closes: speed 0
        if s * (C[t] - old) <= 0:
            return h
    return horizon


def vfreeze(C, s, t, p, u, k=5):
    return float(np.mean([s * (C[t] - C[t + h - p]) / p for h in range(1, k + 1)]) / u)


def flat_run(m, s, t, u):
    v = s * np.diff(m) / u[1:]
    n = 0
    while t - 1 - n >= 0 and abs(v[t - 1 - n]) < FLAT:
        n += 1
    return n


def longest_flat(m, s, t, u, look=30):
    v = s * np.diff(m) / u[1:]
    best = cur = 0
    for i in range(t - look, t):
        cur = cur + 1 if abs(v[i - 1]) < FLAT or v[i - 1] < 0 else 0
        best = max(best, cur)
    return best


rev = json.loads((HERE / "zpj_review.json").read_text(encoding="utf-8"))
print("At t-1 (the bar before the drawn big K) and over the last 30 bars:")
print(f"{'example':42s} {'verdict':7s} {'MA10 longest flat/against (30)':>30s} {'MA20 runway@t-1':>15s} {'MA20 v min/peak (30)':>20s} {'MA20 v frozen5@t-1':>18s}")
for r in rev["reviews"]:
    d = kit.load(r["contract_id"], r["tf"])
    s = 1 if r["dir"] == "long" else -1
    t = int(np.where(d["T"] == int(dt.datetime.strptime(r["time"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()))[0][0])
    C, u, m = d["C"], d["u"], d["ma"]
    v20 = s * np.diff(m[20]) / u[1:]
    seg = v20[t - 31:t - 1]
    print(f"{r['contract_id'].split(':')[1] + ' ' + r['tf'] + ' ' + r['dir'] + ' ' + r['time']:42s} {r['verdict']:7s} "
          f"{longest_flat(m[10], s, t, u):30d} {runway(C, s, t - 1, 20):15d} {np.min(seg) / np.max(seg):20.2f} {vfreeze(C, s, t - 1, 20, u[t - 1]):18.3f}")
print()
print("At the drawn bar t:")
print(f"{'example':42s} {'verdict':7s} {'MA10 flat':>9s} {'MA10 runway':>11s} {'MA20 runway':>11s} {'MA20 v now':>10s} {'MA20 v frozen5':>14s} {'MA35 runway':>11s}")
for r in rev["reviews"]:
    d = kit.load(r["contract_id"], r["tf"])
    s = 1 if r["dir"] == "long" else -1
    t = int(np.where(d["T"] == int(dt.datetime.strptime(r["time"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()))[0][0])
    C, u, m = d["C"], d["u"], d["ma"]
    v20 = s * (m[20][t] - m[20][t - 1]) / u[t]
    print(f"{r['contract_id'].split(':')[1] + ' ' + r['tf'] + ' ' + r['dir'] + ' ' + r['time']:42s} {r['verdict']:7s} "
          f"{flat_run(m[10], s, t, u):9d} {runway(C, s, t, 10):11d} {runway(C, s, t, 20):11d} {v20:10.3f} {vfreeze(C, s, t, 20, u[t]):14.3f} {runway(C, s, t, 35):11d}")
