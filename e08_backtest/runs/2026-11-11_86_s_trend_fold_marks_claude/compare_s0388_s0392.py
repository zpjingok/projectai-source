#!/usr/bin/env python3
"""Run 86 (Claude): ZPJ's pair for "nice vs not nice" MA10: STR-V2-0012/S-0388 (OI701 60m, nice) and
STR-V2-0012/S-0392 (OI701 30m, not nice). Read-only. Prints MA10 bar by bar over the stretch he drew on MA10,
and a few ways of measuring how smooth that stretch is. No backtest."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import statistics as S
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter  # noqa: E402

spec = importlib.util.spec_from_file_location("r56", HERE.parent / "2026-11-09_57_run56_gears_reverify_claude" / "run56_copy.py")
r56 = importlib.util.module_from_spec(spec); spec.loader.exec_module(r56)
f = lambda t: dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%m-%d %H:%M")
out = {}
for sid, label in (("S-0388", "nice"), ("S-0392", "not nice")):
    d = json.loads(next((ROOT / "strategy-research-v2").glob(f"STR-V2-0012*/系统记录/samples/{sid}.json")).read_text(encoding="utf-8"))
    sym = d["contract_id"].split(":", 1)[1]; tf = d["timeframe"]; side = 1 if d["direction"] == "long" else -1
    bb = [b for b in data_adapter.bars(ROOT, sym, tf, limit=200000, contract_id=d["contract_id"], copy_result=False)["bars"] if b.get("is_complete", True)]
    P = r56.prepare_series(bb)
    M, A, C = P["M"], P["A"], P["C"]
    seg = next(s for s in d["ma_segments"] if int(s["period"]) == 10)
    J = int(d["main_judgment_time"])
    idx = [i for i, b in enumerate(bb) if int(seg["start_time"]) <= int(b["time"]) <= int(seg["end_time"])]
    a0 = S.median([A[i] for i in idx])   # one ATR for the whole stretch so the numbers are comparable bar to bar
    print(f"\n===== STR-V2-0012/{sid} ({label}) {sym} {tf} {'long' if side == 1 else 'short'}  MA10 stretch {f(seg['start_time'])} ~ {f(seg['end_time'])}  ({len(idx)} bars, ATR {a0:.1f})")
    print("time        |     C |   MA10 | MA10 speed | change of speed | MA20 speed | gap MA10-MA20")
    v, acc = [], []
    for i in idx:
        s10 = side * (M[10][i] - M[10][i - 1]) / a0
        s10p = side * (M[10][i - 1] - M[10][i - 2]) / a0
        s20 = side * (M[20][i] - M[20][i - 1]) / a0
        v.append(s10); acc.append(s10 - s10p)
        print(f"{f(bb[i]['time'])} | {C[i]:6.0f} | {M[10][i]:7.1f} | {s10:+.3f} | {s10 - s10p:+.3f} | {s20:+.3f} | {side * (M[10][i] - M[20][i]) / a0:+.2f}" + ("  <判断点" if int(bb[i]["time"]) == J else ""))
    sg = [1 if x > 0.02 else -1 if x < -0.02 else 0 for x in v]; sg2 = [x for x in sg if x]
    turns = sum(1 for x, y in zip(sg2, sg2[1:]) if x != y)
    asg = [1 if x > 0.03 else -1 if x < -0.03 else 0 for x in acc]; asg2 = [x for x in asg if x]
    wiggles = sum(1 for x, y in zip(asg2, asg2[1:]) if x != y)   # how often the line switches between speeding up and slowing down
    path = sum(abs(x) for x in v); net = abs(sum(v))
    res = {"bars": len(idx), "direction_changes": turns, "speedup_slowdown_switches": wiggles, "switches_per_10_bars": round(10 * wiggles / len(idx), 2),
           "mean_abs_change_of_speed": round(S.mean(abs(x) for x in acc), 3), "max_abs_change_of_speed": round(max(abs(x) for x in acc), 3),
           "mean_abs_speed": round(S.mean(abs(x) for x in v), 3), "jerk_ratio": round(S.mean(abs(x) for x in acc) / S.mean(abs(x) for x in v), 2),
           "wasted_path_share": round(1 - net / path, 2) if path else None,
           "longest_run_same_bend": max(len(list(g)) for g in __import__("itertools").groupby(asg2)) if asg2 else 0}
    out[sid] = {"label": label, "symbol": sym, "tf": tf, **res}
    print("summary:", json.dumps(res, ensure_ascii=False))
(HERE / "compare_s0388_s0392.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
