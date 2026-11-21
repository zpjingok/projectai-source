#!/usr/bin/env python3
"""
Run 72（Claude）看 ZPJ 11-11 实盘样本 STR-V2-0015/S-0364（烧碱 CZCE.SH701 5m 多，夜盘）。
只读样本。打印：5m 逐根 K + 均线 + ATR；更大周期（15m / 60m / 240m）当时的均线排列；
现有单图齿轮（Run 57 复验过的 run56_copy）在 3m / 5m / 10m / 15m 上附近有没有出信号、止损几 tick、因果 X-CH3 / X-0 会怎么走。
"""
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

TZ = dt.timezone(dt.timedelta(hours=8))
S = json.loads((ROOT / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples/S-0364.json").read_text(encoding="utf-8"))
PB = S["pullback_end_points"][0]["time"]
EX = S["exit_candles"]
W0 = int(dt.datetime(2026, 11, 11, 9, 0, tzinfo=dt.timezone.utc).timestamp())
W1 = int(dt.datetime(2026, 11, 11, 15, 0, tzinfo=dt.timezone.utc).timestamp())

spec = importlib.util.spec_from_file_location("r56", HERE.parent / "2026-11-09_57_run56_gears_reverify_claude" / "run56_copy.py")
r56 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r56)


def f(t):
    # 数据里的时间戳是"北京时间当 UTC 记"的墙上时钟，所以按 UTC 显示才是北京时间
    return dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%m-%d %H:%M")


def load(sym, tf):
    raw = data_adapter.bars(ROOT, sym, tf, limit=200000, contract_id=f"tianqin:{sym}", copy_result=False)["bars"]
    return [b for b in raw if b.get("is_complete", True)]


def ch3(side, e, ep, risk, pm):
    O, H, L, C, A, V = pm["O"], pm["H"], pm["L"], pm["C"], pm["A"], pm["valid"]
    sl = ep - side * risk
    best = 0.0
    for i in range(e + 1, pm["n"]):
        if not V[i]:
            continue
        if side * (O[i] - sl) <= 0:
            return side * (O[i] - ep) / risk, i, "gap"
        if (side == 1 and L[i] <= sl) or (side == -1 and H[i] >= sl):
            return side * (sl - ep) / risk, i, "sl"
        best = max(best, (H[i] - ep) if side == 1 else (ep - L[i]))
        if best < 2 * risk and i - e >= 48:
            return side * (C[i] - ep) / risk, i, "stag48"
        if best >= 3 * risk and A[i]:
            sl = max(sl, ep + best - 3 * A[i]) if side == 1 else min(sl, ep - best + 3 * A[i])
            if side * (C[i] - sl) <= 0:
                return side * (C[i] - ep) / risk, i, "chand"
    return side * (C[pm["n"] - 1] - ep) / risk, pm["n"] - 1, "open"


out = {"sample": "STR-V2-0015/S-0364", "pullback_end": f(PB), "exit_box": [f(EX["start_time"]), f(EX["end_time"]), EX["low"], EX["high"]]}

for sym in ("CZCE.SH701", "KQ.i@CZCE.SH"):
    print(f"\n===== {sym} =====")
    tick = 1.0
    # 1) 5m 逐根
    b5 = load(sym, "5m")
    p5 = core.prepare_series(b5, include_long_mas=True)
    idx = [i for i, b in enumerate(b5) if W0 <= int(b["time"]) <= W1]
    print(f"5m bars {len(b5)}, window {len(idx)}")
    print("open  |   O     H     L     C  | MA3   MA5  MA10  MA20  MA35  MA60  MA120 MA300 | ATR  | C-MA20/ATR")
    for i in idx:
        if int(b5[i]["time"]) < int(dt.datetime(2026, 11, 11, 13, 25, tzinfo=dt.timezone.utc).timestamp()):
            continue
        M, A = p5["M"], p5["A"][i] or 0
        ms = " ".join(f"{(M[p][i] or 0):6.1f}" for p in (3, 5, 10, 20, 35, 60, 120, 300) if p in M)
        tag = " <PB" if int(b5[i]["time"]) == PB else ""
        tag += " <EXbox" if EX["start_time"] <= int(b5[i]["time"]) <= EX["end_time"] else ""
        d20 = (p5["C"][i] - M[20][i]) / A if A and M[20][i] else 0
        print(f"{f(b5[i]['time'])} | {b5[i]['open']:6.0f}{b5[i]['high']:6.0f}{b5[i]['low']:6.0f}{b5[i]['close']:6.0f} | {ms} | {A:4.1f} | {d20:+.2f}{tag}")
    # 2) 大周期排列
    for tf in ("15m", "60m", "240m", "1d"):
        bb = load(sym, tf)
        pp = core.prepare_series(bb, include_long_mas=True)
        sec = core.TF_SECONDS.get(tf, 86400)
        k = max(i for i, b in enumerate(bb) if int(b["time"]) + sec <= PB)
        M, A = pp["M"], pp["A"][k] or 1
        order = sorted([p for p in (5, 10, 20, 35, 60, 120) if p in M and M[p][k]], key=lambda p: -M[p][k])
        sl20 = (M[20][k] - M[20][k - 5]) / A if M[20][k - 5] else 0
        print(f"{tf:>4} last closed {f(bb[k]['time'])}: C {pp['C'][k]:.0f}  MA order (high→low) {order}  MA20 slope5 {sl20:+.2f} ATR  C-MA20 {(pp['C'][k]-M[20][k])/A:+.2f} ATR")
    # 3) 现有单图齿轮在小周期附近有没有出信号
    for tf in ("3m", "5m", "10m", "15m"):
        bb = load(sym, tf)
        if len(bb) < 200:
            continue
        prep = r56.prepare_series(bb)
        cp = core.prepare_series(bb, include_long_mas=True)
        sec = core.TF_SECONDS[tf]
        near = []
        for s in r56.generate_single_chart_signals(prep, bb, tf, tick, enabled_gears=(2, 3, 1)):
            t = int(s["entry_ts"])
            if W0 <= t <= W1:
                st = s["risk"] / tick
                r, xi, why = ch3(int(s["side"]), int(s["entry_idx"]), float(s["entry_p"]), float(s["risk"]), cp)
                x0 = r56.simulate_exit_x2(s, prep, bb, max_bars=48)
                near.append(f"{f(t)} {'多' if s['side'] == 1 else '空'} 档{s['gear']} 入 {s['entry_p']:.0f} 止损 {st:.0f}t | X-CH3 {r:+.2f}R 出 {f(bb[xi]['time'])} ({why}) | X-0 {x0['ret_r']:+.2f}R")
        print(f"gears {tf}: " + ("; ".join(near) if near else "无信号"))
        out.setdefault(sym, {})[tf] = near
(HERE / "look_s0364_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
