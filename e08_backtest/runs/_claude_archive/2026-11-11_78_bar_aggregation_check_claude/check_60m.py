#!/usr/bin/env python3
"""Run 78 (Claude): is the workbench 60m bar cut differently from ZPJ's trading app?
Sample STR-V2-0012/S-0386 (CZCE.OI701, 60m, short). Read-only.

Two ways to make a 60m bar:
  clock   = what tianqin gives and the workbench/backtests use: one bar per clock hour (10:00-11:00, 11:00-12:00, ...).
  session = what ZPJ says his app does: glue four consecutive 15m bars, counted inside each session block
            (night session, then day session), so the 10:15-10:30 break and the lunch break are skipped.
Check: the app screenshot header reads MA3 9911.00, MA5 9871.60, MA35 9908.43, MA50 10001.84, MA60 10045.68.
Whichever series reproduces those numbers is the one the app uses.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter  # noqa: E402

SYM = "CZCE.OI701"
APP = {3: 9911.00, 5: 9871.60, 35: 9908.43, 50: 10001.84, 60: 10045.68}
f = lambda t: dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%m-%d %H:%M")  # epochs are Beijing wall clock stored as UTC


def load(tf):
    raw = data_adapter.bars(ROOT, SYM, tf, limit=200000, contract_id=f"tianqin:{SYM}", copy_result=False)["bars"]
    return [b for b in raw if b.get("is_complete", True)]


def sma(vals, n, i):
    return sum(vals[i - n + 1:i + 1]) / n if i >= n - 1 else None


b15 = load("15m")
b60 = load("60m")

# session aggregation: a new block starts whenever the gap to the previous 15m bar is longer than 4 hours
# (night -> day, day -> next night). The lunch break (11:30-13:30) and the 10:15-10:30 break do NOT start a new block.
# Inside a block, glue bars in fours; the last group of a block may be short (14:15-15:00 = 3 bars).
blocks, cur = [], []
for b in b15:
    if cur and int(b["time"]) - int(cur[-1]["time"]) > 4 * 3600:
        blocks.append(cur); cur = []
    cur.append(b)
if cur:
    blocks.append(cur)
sess = []
for blk in blocks:
    for k in range(0, len(blk), 4):
        g = blk[k:k + 4]
        sess.append({"time": int(g[0]["time"]), "open": g[0]["open"], "high": max(x["high"] for x in g), "low": min(x["low"] for x in g),
                     "close": g[-1]["close"], "n15": len(g), "end": int(g[-1]["time"]) + 900})

out = {"symbol": SYM, "app_header": APP}
for name, series in (("clock (workbench / tianqin)", b60), ("session (4 x 15m, breaks skipped)", sess)):
    C = [float(b["close"]) for b in series]
    print(f"\n=== {name}: {len(series)} bars, last {f(series[-1]['time'])}")
    # bars per trading day over the last 20 days
    days = {}
    for b in series[-200:]:
        d = dt.datetime.fromtimestamp(int(b["time"]), dt.timezone.utc)
        key = (d + dt.timedelta(hours=6)).date()  # night session (21:00+) belongs to the next trading day
        days[key] = days.get(key, 0) + 1
    full = sorted(days.values())
    print("bars per trading day (median of recent days):", full[len(full) // 2])
    print("bar start times on the last full day:", [f(b["time"])[6:] for b in series[-14:]])
    best = None
    for i in range(len(series) - 12, len(series)):
        m = {n: sma(C, n, i) for n in APP}
        if any(v is None for v in m.values()):
            continue
        err = max(abs(m[n] - APP[n]) for n in APP)
        if best is None or err < best[0]:
            best = (err, i, m)
        print(f"  {f(series[i]['time'])} C {C[i]:.0f} | " + " ".join(f"MA{n} {m[n]:.2f}" for n in APP) + f" | max diff vs app {err:.2f}")
    out[name] = {"bars": len(series), "best_match_time": f(series[best[1]]["time"]), "max_abs_diff": round(best[0], 4), "mas": {str(n): round(v, 2) for n, v in best[2].items()}}
    print(f"best match: {f(series[best[1]]['time'])}, max diff {best[0]:.2f}")

# MA10 / MA20 side by side around the sample's judgment point (11-05 09:00)
S = json.loads(next((ROOT / "strategy-research-v2").glob("STR-V2-0012*/系统记录/samples/S-0386.json")).read_text(encoding="utf-8"))
J = int(S["main_judgment_time"])
print(f"\njudgment point {f(J)}; MA10 / MA20 in each series from 11-03 to 11-06:")
for name, series in (("clock", b60), ("session", sess)):
    C = [float(b["close"]) for b in series]
    print(f"--- {name}")
    for i, b in enumerate(series):
        t = int(b["time"])
        if J - 2 * 86400 <= t <= J + 86400:
            m10, m20 = sma(C, 10, i), sma(C, 20, i)
            print(f"  {f(t)} C {C[i]:.0f} MA10 {m10:.1f} MA20 {m20:.1f} gap {m10 - m20:+.1f}" + ("  <J" if t == J else ""))
(HERE / "check_60m_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
