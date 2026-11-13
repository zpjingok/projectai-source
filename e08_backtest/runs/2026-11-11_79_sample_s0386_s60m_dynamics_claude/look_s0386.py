#!/usr/bin/env python3
"""Run 79 (Claude): ZPJ's sample STR-V2-0012/S-0386 (CZCE.OI701, short) on the session-glued 60m ("60分拼", s60m).
Read-only look at how MA10 and MA20 move around his judgment point, to put the S-trend into plain rules.
Also: does the existing single-chart gear fire near that point, on s60m and on the native clock-cut 60m?
No backtest. All "side" numbers are signed so that positive = with the trade (short here)."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter  # noqa: E402
import e08_backtest.core_v1 as core  # noqa: E402

spec = importlib.util.spec_from_file_location("r56", HERE.parent / "2026-11-09_57_run56_gears_reverify_claude" / "run56_copy.py")
r56 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r56)

SYM = "CZCE.OI701"
S = json.loads(next((ROOT / "strategy-research-v2").glob("STR-V2-0012*/系统记录/samples/S-0386.json")).read_text(encoding="utf-8"))
J = int(S["main_judgment_time"])
SIDE = 1 if S["direction"] == "long" else -1
f = lambda t: dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%m-%d %H:%M")
T0 = int(dt.datetime(2026, 10, 29, 0, 0, tzinfo=dt.timezone.utc).timestamp())
T1 = int(dt.datetime(2026, 11, 7, 0, 0, tzinfo=dt.timezone.utc).timestamp())
FAST, SLOW = 10, 20
out = {"sample": "STR-V2-0012/S-0386", "symbol": SYM, "side": SIDE, "judgment": f(J)}

for tf, label in (("s60m", "60分拼（和行情软件一致）"), ("60m", "原生 60m（按钟点切）")):
    bb = [b for b in data_adapter.bars(ROOT, SYM, tf, limit=200000, contract_id=f"tianqin:{SYM}", copy_result=False)["bars"] if b.get("is_complete", True)]
    p = core.prepare_series(bb, include_long_mas=True)
    M, A, C = p["M"], p["A"], p["C"]
    print(f"\n===== {label}: {len(bb)} bars")
    print("time        |     C | MA5     MA10    MA20    MA35   | 快线斜率 慢线斜率 | 间距/ATR | C离快线/ATR")
    rows = []
    for i, b in enumerate(bb):
        t = int(b["time"])
        if not (T0 <= t <= T1) or not A[i] or M[35][i] is None:
            continue
        a = A[i]
        sf = SIDE * (M[FAST][i] - M[FAST][i - 1]) / a
        ss = SIDE * (M[SLOW][i] - M[SLOW][i - 1]) / a
        gap = SIDE * (M[FAST][i] - M[SLOW][i]) / a
        dp = SIDE * (C[i] - M[FAST][i]) / a
        rows.append({"t": t, "i": i, "sf": sf, "ss": ss, "gap": gap})
        print(f"{f(t)} | {C[i]:6.0f} | {M[5][i]:7.1f} {M[FAST][i]:7.1f} {M[SLOW][i]:7.1f} {M[35][i]:7.1f} | {sf:+.3f}  {ss:+.3f} | {gap:+.2f} | {dp:+.2f}" + ("  <判断点" if t == J else ""))
    # phases, measured mechanically, looking back from the judgment bar
    k = next(n for n, r in enumerate(rows) if r["t"] >= J)
    back = rows[:k + 1]
    # the pullback = the last stretch before J where the fast slope was against the trade
    j = k
    while j >= 0 and back[j]["sf"] >= 0:
        j -= 1
    end_pb = j
    while j >= 0 and back[j]["sf"] < 0:
        j -= 1
    start_pb = j + 1
    pb = back[start_pb:end_pb + 1]
    pre = back[max(0, start_pb - 12):start_pb]
    summ = {
        "pullback_bars": len(pb), "pullback_from": f(pb[0]["t"]) if pb else None, "pullback_to": f(pb[-1]["t"]) if pb else None,
        "bars_from_pullback_end_to_judgment": k - end_pb,
        "gap_peak_before_pullback": round(max(r["gap"] for r in pre), 2) if pre else None,
        "gap_min_in_pullback_to_J": round(min(r["gap"] for r in back[start_pb:k + 1]), 2) if pb else None,
        "slow_slope_min_in_pullback_to_J": round(min(r["ss"] for r in back[start_pb:k + 1]), 3) if pb else None,
        "slow_slope_at_J": round(back[k]["ss"], 3), "fast_slope_at_J": round(back[k]["sf"], 3),
        "fast_slope_most_against": round(min(r["sf"] for r in pb), 3) if pb else None,
        "gap_at_J": round(back[k]["gap"], 2),
        "gap_min_after_J_8bars": round(min(r["gap"] for r in rows[k:k + 9]), 2),
    }
    if summ["gap_peak_before_pullback"] and summ["gap_min_in_pullback_to_J"] is not None:
        summ["gap_kept_share"] = round(summ["gap_min_in_pullback_to_J"] / summ["gap_peak_before_pullback"], 2)
    print("summary:", json.dumps(summ, ensure_ascii=False))
    # existing single-chart gear on this series
    prep = r56.prepare_series(bb)
    sig = []
    for s in r56.generate_single_chart_signals(prep, bb, "60m", 1.0, enabled_gears=(2, 3, 1)):
        t = int(s["entry_ts"])
        if T0 <= t <= T1:
            sig.append(f"{f(t)} {'多' if s['side'] == 1 else '空'} 档{s['gear']} 入 {s['entry_p']:.0f} 止损 {s['risk']:.0f} 点")
    print("现成单图齿轮在这段的信号:", sig or "无")
    out[tf] = {"summary": summ, "gear_signals": sig}
(HERE / "look_s0386_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
