#!/usr/bin/env python3
"""Run 79 (Claude), addendum: ZPJ's samples STR-V2-0015/S-0387 (OI701 60分, MA10/MA20) and S-0389 (OI701 120分, MA5/MA10),
same move as STR-V2-0012/S-0386. Read-only: bar table around his pullback-end point, what the entry bar looks like
(body, wicks), whether the existing gear fires, and what three exits would have done on this one trade. No backtest."""
from __future__ import annotations

import datetime as dt
import importlib.util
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

SYM, SIDE = "CZCE.OI701", -1
f = lambda t: dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%m-%d %H:%M")
J = int(dt.datetime(2026, 11, 5, 9, 0, tzinfo=dt.timezone.utc).timestamp())
T0 = int(dt.datetime(2026, 11, 2, 0, 0, tzinfo=dt.timezone.utc).timestamp())

for tf, pf, ps in (("s60m", 10, 20), ("s120m", 5, 10)):
    bb = [b for b in data_adapter.bars(ROOT, SYM, tf, limit=200000, contract_id=f"tianqin:{SYM}", copy_result=False)["bars"] if b.get("is_complete", True)]
    P = r56.prepare_series(bb)
    O, H, L, C, M, A, n = P["O"], P["H"], P["L"], P["C"], P["M"], P["A"], P["n"]
    print(f"\n===== {tf}  快线 MA{pf} / 慢线 MA{ps}  ({len(bb)} bars, last {f(bb[-1]['time'])})")
    print("time        |     O      H      L      C | 实体/ATR 上影/全长 下影/全长 | MA3     MA5     MA%-2d    MA%-2d  | 快线速度 慢线速度 间距/ATR" % (pf, ps))
    e = None
    for i, b in enumerate(bb):
        t = int(b["time"])
        if t < T0 or not A[i]:
            continue
        a = A[i]; rng = max(H[i] - L[i], 1e-9)
        body = (C[i] - O[i]) / a
        up = (H[i] - max(O[i], C[i])) / rng; dn = (min(O[i], C[i]) - L[i]) / rng
        vf = SIDE * (M[pf][i] - M[pf][i - 1]) / a; vs = SIDE * (M[ps][i] - M[ps][i - 1]) / a
        gap = SIDE * (M[pf][i] - M[ps][i]) / a
        if t == J:
            e = i
        print(f"{f(t)} | {O[i]:6.0f} {H[i]:6.0f} {L[i]:6.0f} {C[i]:6.0f} | {body:+.2f}  {up:.2f}  {dn:.2f} | {M[3][i]:7.1f} {M[5][i]:7.1f} {M[pf][i]:7.1f} {M[ps][i]:7.1f} | {vf:+.3f} {vs:+.3f} {gap:+.2f}" + ("  <ZPJ 回调结束点" if t == J else ""))
    # gear signals in the window
    sig = [f"{f(s['entry_ts'])} {'多' if s['side'] == 1 else '空'} 档{s['gear']} 入 {s['entry_p']:.0f} 止损 {s['risk']:.0f} 点"
           for s in r56.generate_single_chart_signals(P, bb, "60m", 1.0, enabled_gears=(2, 3, 1)) if int(s["entry_ts"]) >= T0]
    print("现成齿轮的信号:", sig or "无")
    if e is None:
        continue
    # one trade: short at the close of ZPJ's bar, stop above the high of that bar and the bar before (+1 tick)
    ep = C[e]; sl = max(H[e], H[e - 1]) + 1.0; risk = sl - ep
    print(f"假设在 {f(bb[e]['time'])} 收盘 {ep:.0f} 做空，止损 {sl:.0f}（{risk:.0f} 点 = {risk / A[e]:.2f} ATR）:")
    done = {}
    best = 0.0; stop = sl
    for i in range(e + 1, n):
        a = A[i]
        if "ma35" not in done and H[i] >= sl:
            done.setdefault("ma35", (i, sl, "打止损"))
        if "ma35" not in done and M[3][i] > M[5][i] and M[3][i - 1] <= M[5][i - 1]:
            done["ma35"] = (i, C[i], "MA3 上穿 MA5")
        if "goodk" not in done and H[i] >= sl:
            done.setdefault("goodk", (i, sl, "打止损"))
        if "goodk" not in done and (C[i] - O[i]) / a >= 1.0:
            done["goodk"] = (i, C[i], "反向大阳（实体 ≥ 1 ATR）")
        if "ch3" not in done:
            if H[i] >= stop:
                done["ch3"] = (i, stop, "吊灯 / 止损")
            else:
                best = max(best, ep - L[i])
                if best >= 3 * risk:
                    stop = min(stop, ep - best + 3 * a)
                    if C[i] >= stop:
                        done["ch3"] = (i, C[i], "吊灯收盘")
    for k, name in (("ma35", "MA3 反穿 MA5"), ("goodk", "反向好 K"), ("ch3", "吊灯（到 3R 后离最好价 3 ATR）")):
        if k in done:
            i, px, why = done[k]
            print(f"  {name}: {f(bb[i]['time'])} 出 {px:.0f}（{why}），{(ep - px):+.0f} 点 = {(ep - px) / risk:+.2f}R，拿了 {i - e} 根")
        else:
            print(f"  {name}: 到数据末尾还没出，现价 {C[n - 1]:.0f}，浮动 {(ep - C[n - 1]) / risk:+.2f}R，已拿 {n - 1 - e} 根")
