#!/usr/bin/env python3
"""
Run 56：把现役 Run 48 策略拆成 "环境 × 触发 × 离场"，用朴素基线看每一层各值多少（Claude，2026-11-09）。
不调参、不改 Run 48 代码：只 import run48_copy.py（Run 48 run.py 逐字节拷贝，sha256 728fdb9b…）。

进场集合（全部用同一个止损：本根与前一根的高/低点 ± 1 tick，最小 0.5 ATR；收盘价进场）：
  E0_random      每 6 根取 1 根，方向随机（固定种子）            → 零参照
  E1_naive_trend 每 6 根取 1 根，方向 = 已收盘大周期 MA20 近 5 根斜率的符号 → 最朴素的"顺势"
  E2_env         Run 48 宏观环境门（D3_Strict 的 env_pool）里每 6 根取 1 根，方向 = 环境方向 → 策略的环境过滤
  E3_signal      Run 48 D3_Strict 真实信号                       → 环境 + 触发
离场：
  XT48   只有初始止损，第 48 根收盘平                           → 不管理
  XF2    初始止损 / +2R 止盈，最多 48 根                         → 固定盈亏比
  XS     现役 X2_stag48_unlim_runner（+2R 平半、保本、MA20 跟踪）
逐笔统计（不经仓位门控），成本 = 往返 2 tick，聚类标准误按 品种×周。
数据截到 CUT_WALL（默认 2026-11-10T03:00 北京墙钟），可原样复现。
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import math
import os
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter  # noqa: E402

CUT_WALL = os.environ.get("CUT_WALL", "2026-11-10T03:00")
_CUT = int(dt.datetime.fromisoformat(CUT_WALL).replace(tzinfo=dt.timezone.utc).timestamp())
_orig_bars = data_adapter.bars


def _cut_bars(*args, **kwargs):
    res = _orig_bars(*args, **kwargs)
    return {**res, "bars": [b for b in res["bars"] if int(b["time"]) < _CUT]}


data_adapter.bars = _cut_bars
_spec = importlib.util.spec_from_file_location("run48_copy", HERE / "run48_copy.py")
r48 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r48)

MAIN = sorted(d.name for d in (ROOT / "market-data" / "curated" / "tianqin").iterdir() if d.name.startswith("KQ.i@"))
PAIRS = [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("60m", "15m"), ("120m", "10m")]  # = live_monitor/config.json
CFG = r48.get_stage_configs()["D3_Strict_X2"]
STEP = 6


def naive_exit(tr: dict, pm: dict, max_bars: int, target_r: float | None) -> float:
    """初始止损（跳空按开盘、盘中按止损价，同根先算止损）+ 可选固定止盈 + 第 max_bars 根收盘平。返回 pnl（价格单位）。"""
    O, H, L, C, V, n = pm["O"], pm["H"], pm["L"], pm["C"], pm["valid"], pm["n"]
    side, ei, ep, risk = tr["side"], tr["entry_idx"], tr["entry_p"], tr["risk"]
    sl = ep - side * risk
    tp = ep + side * target_r * risk if target_r else None
    exit_p = ep
    for i in range(ei + 1, min(ei + max_bars, n - 1) + 1):
        if not V[i]:
            continue
        o, h, lo, c = O[i], H[i], L[i], C[i]
        if side * (o - sl) <= 0:
            exit_p = o
            break
        if tp is not None and side * (o - tp) >= 0:
            exit_p = o
            break
        if (side == 1 and lo <= sl) or (side == -1 and h >= sl):
            exit_p = sl
            break
        if tp is not None and ((side == 1 and h >= tp) or (side == -1 and lo <= tp)):
            exit_p = tp
            break
        exit_p = c
    return side * (exit_p - ep)


def make_trade(pm: dict, ds_m: list, idx: int, side: int, tick: float) -> dict | None:
    A, H, L, C = pm["A"], pm["H"], pm["L"], pm["C"]
    if not pm["valid"][idx] or not pm["valid"][idx - 1] or A[idx] is None or A[idx] <= 0:
        return None
    ep = C[idx]
    sl = (max(H[idx], H[idx - 1]) + tick) if side == -1 else (min(L[idx], L[idx - 1]) - tick)
    return {"side": side, "entry_idx": idx, "entry_ts": ds_m[idx]["time"], "entry_p": ep, "risk": max(abs(ep - sl), 0.5 * A[idx])}


def main() -> None:
    rows: dict[tuple[str, str, str], list] = defaultdict(list)  # (entry_set, exit, pair) -> [(cluster, gross_r, net2_r)]
    for sym in MAIN:
        tick = r48.get_symbol_tick(sym)
        rng = random.Random(f"{sym}-E0")
        for mtf, utf in PAIRS:
            pk = f"{mtf}->{utf}"
            ds_M, ds_m, pM, pm, mp = r48.load_pair_data(sym, f"tianqin:{sym}", mtf, utf)
            sigs, env_pool = r48.generate_signals_v46(pM, pm, ds_M, ds_m, mp, mtf, utf, CFG, tick)
            closed_macro = {}
            for T, idxs in mp.items():
                for i in idxs:
                    closed_macro[i] = T - 1
            M20 = pM["M"][20]
            sets: dict[str, list[tuple[int, int]]] = {"E0_random": [], "E1_naive_trend": [], "E2_env": [], "E3_signal": []}
            for i in range(70, pm["n"] - 1, STEP):
                T = closed_macro.get(i, -1)
                if T < 5 or M20[T] is None or M20[T - 5] is None:
                    continue
                sets["E0_random"].append((i, rng.choice((-1, 1))))
                slope = M20[T] - M20[T - 5]
                if slope != 0:
                    sets["E1_naive_trend"].append((i, 1 if slope > 0 else -1))
            seen = set()
            for i, side in env_pool:
                if i % STEP == 0 and i not in seen:
                    seen.add(i)
                    sets["E2_env"].append((i, side))
            sets["E3_signal"] = [(t["entry_idx"], t["side"]) for t in sigs]
            for es, cands in sets.items():
                for i, side in cands:
                    tr = make_trade(pm, ds_m, i, side, tick)
                    if tr is None:
                        continue
                    y, w, _ = dt.datetime.fromtimestamp(int(tr["entry_ts"]), dt.timezone.utc).isocalendar()
                    key = (sym, f"{y}-W{w:02d}")
                    risk = tr["risk"]
                    pnls = {
                        "XT48": naive_exit(tr, pm, 48, None),
                        "XF2": naive_exit(tr, pm, 48, 2.0),
                        "XS": r48.simulate_exit_v46(tr, pm, ds_m, 48, "X2_stag48_unlim_runner", "causal_ohlc")["pnl"],
                    }
                    for ex, pnl in pnls.items():
                        rows[(es, ex, pk)].append((key, pnl / risk, (pnl - 2 * tick) / risk))
            print(f"done {sym} {pk}", flush=True)

    def summarize(items: list) -> dict:
        n = len(items)
        g = sum(x[1] for x in items) / n
        net = [x[2] for x in items]
        m = sum(net) / n
        by = defaultdict(float)
        cnt = defaultdict(int)
        for k, _, v in items:
            by[k] += v - m
            cnt[k] += 1
        G = len(by)
        se = math.sqrt(G / (G - 1) * sum(v * v for v in by.values())) / n if G > 1 else 0.0
        return {"n": n, "gross_avgR": round(g, 3), "net2_avgR": round(m, 3), "net2_se": round(se, 3), "net2_sumR": round(sum(net), 1)}

    out: dict = {"cut_wall": CUT_WALL, "pairs": [f"{a}->{b}" for a, b in PAIRS], "cells": {}, "pooled": {}, "thick_60m_micro": {}, "thin_small_micro": {}}
    for (es, ex, pk), items in rows.items():
        out["cells"][f"{es}|{ex}|{pk}"] = summarize(items)
    for es in ("E0_random", "E1_naive_trend", "E2_env", "E3_signal"):
        for ex in ("XT48", "XF2", "XS"):
            allr = [x for pk in out["pairs"] for x in rows[(es, ex, pk)]]
            thick = [x for pk in ("240m->60m", "120m->60m") for x in rows[(es, ex, pk)]]
            thin = [x for pk in ("120m->30m", "60m->15m", "120m->10m") for x in rows[(es, ex, pk)]]
            out["pooled"][f"{es}|{ex}"] = summarize(allr)
            out["thick_60m_micro"][f"{es}|{ex}"] = summarize(thick)
            out["thin_small_micro"][f"{es}|{ex}"] = summarize(thin)
    (HERE / "decompose_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for grp in ("pooled", "thick_60m_micro", "thin_small_micro"):
        print(f"\n== {grp} ==")
        for k, v in out[grp].items():
            print(f"{k:24s} n={v['n']:6d} gross={v['gross_avgR']:+.3f} net2={v['net2_avgR']:+.3f}±{v['net2_se']:.3f} sum={v['net2_sumR']:+.1f}")


if __name__ == "__main__":
    main()
