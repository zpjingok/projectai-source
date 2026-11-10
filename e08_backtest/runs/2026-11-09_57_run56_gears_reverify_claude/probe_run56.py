#!/usr/bin/env python3
"""
Run 57（Claude）复验 Run 56（antigravity「单图 10 均线三档齿轮」）的探针。
只 import run56_copy.py（Run 56 run.py 逐字节拷贝，sha256 前 12 位 416d9bde938f）和
run48_current_copy.py（Run 48 run.py 逐字节拷贝，79a4c708786d）的原函数，不改任何策略 / 引擎逻辑。
数据截点 CUT_WALL（北京墙钟；只保留截点前已收盘的 K），与 repro_with_cutoff.py 同口径。成本一律扣 2 tick 往返。

P0 自检：每个齿轮信号都必须通过下面复刻的"环境层"（C1）判断，否则复刻有误
P1 同环境随机入场：在齿轮的环境层（载体均线排列 / 斜率 / 不缠绕 / 不逆大河）成立的 K 上随机入场，
   同一止损规则、同一离场、同一冷却、同一小周期止损 ≥14 tick 过滤、按 (品种, 周期) 配同样笔数，SEEDS 个 seed
P2 同点反手：同一根 K、同一价格、方向相反（止损取另一端）
P3 Run 56 表 1 口径（10m~120m、分品种 Safe_Pyramiding）的逐品种 / 7 个没参与设计的品种 / 逐年 / 逐时段 / 逐档 / 多空
P4 同一截点、同一指标函数下和现役 Run 48（S3_K1_Stop14t_NoCRAll）正面比较
P5 进主干门槛（knowledge/DECISIONS.md D-16）：现役 + 齿轮合成一个分品种 Safe_Pyramiding 账户 vs 现役单独
P6 下钻对照：1d/2d 齿轮触发后 5 根内的 15m~60m 信号 vs 只要求最近已收盘 1d/2d 处在同向环境层（不要求触发）
输出 probe_results.json；报告由 make_report.py 从它生成。
"""

from __future__ import annotations

import bisect
import datetime as dt
import importlib.util
import json
import math
import os
import random
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter  # noqa: E402
import repro_with_cutoff  # noqa: E402

repro_with_cutoff.install()


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


r56 = _load("run56_copy", HERE / "run56_copy.py")
r48 = _load("run48_current_copy", HERE / "run48_current_copy.py")

SEEDS = int(os.environ.get("SEEDS", "40"))
SMALL = ("5m", "10m", "15m", "30m")
MIN_STOP = 14.0
SCAN_TFS = r56.ALL_SCAN_TFS
POOL_TFS = r56.DIRECT_SWING_TFS  # 10m~120m，Run 56 表 1 的账户池
UNSEEN = sorted({c for c, _n, _t in r56.UNIVERSE_INSTRUMENTS} - r56.SAMPLE_TRAIN_CODES)
LIVE_PAIRS = [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("60m", "15m"), ("120m", "10m")]


# ---------------------------------------------------------------------------------------------
# 环境层（C1）：逐行复刻 run56_copy.eval_single_chart_gear 第 208~293 行（loose_mode=False），到"逆大河"为止
# ---------------------------------------------------------------------------------------------
def c1_env_ok(prep: dict[str, Any], idx: int, side: int, gear: int) -> bool:
    M = prep["M"]
    A = prep["A"]
    if idx < 42 or not prep["valid"][idx]:
        return False
    at = A[idx]
    if at is None or at <= 0:
        return False
    if gear == 1:
        ctx_ps = (10, 20, 35)
    elif gear == 2:
        ctx_ps = (20, 35, 60)
    else:
        ctx_ps = (35, 60, 120)
    c0, c1, c2 = ctx_ps
    for p in (3, 5, 10, 20, 35):
        if M[p][idx] is None or M[p][idx - 5] is None:
            return False
    m_c0, m_c1 = M[c0][idx], M[c1][idx]
    if m_c0 is None or m_c1 is None or M[c0][idx - 3] is None or M[c1][idx - 5] is None:
        return False
    m_c2 = M[c2][idx] if (M[c2][idx] is not None and M[c2][idx - 5] is not None) else None
    slp3_c0 = side * (m_c0 - M[c0][idx - 3]) / at
    slp5_c1 = side * (m_c1 - M[c1][idx - 5]) / at
    d_now = side * (m_c0 - m_c1) / at
    d_prev3 = side * (M[c0][idx - 3] - M[c1][idx - 3]) / at
    floor_ma_p = c1
    if gear == 3 and (m_c2 is None or d_now <= 0.12):
        d_20_35 = side * (M[20][idx] - M[35][idx]) / at
        slp3_35 = side * (M[35][idx] - M[35][idx - 3]) / at
        if d_20_35 >= 0.35 and slp3_35 >= 0.45:
            floor_ma_p = 35
            d_now = d_20_35
            d_prev3 = d_20_35
            slp5_c1 = slp3_35
    if d_now <= 0.12:
        return False
    if m_c2 is not None and floor_ma_p == c1:
        slp5_c2 = side * (m_c2 - M[c2][idx - 5]) / at
        c2_aligned = (side * (m_c1 - m_c2) >= 0.0) and (slp5_c2 >= -0.05)
    else:
        c2_aligned = True
    if not c2_aligned and not (slp3_c0 >= 0.45 and slp5_c1 >= 0.25):
        return False
    min_slp_c0 = 0.32 if gear == 1 else 0.16
    min_slp_c1 = 0.22 if gear == 1 else 0.08
    if slp3_c0 < min_slp_c0 or slp5_c1 < min_slp_c1:
        return False
    if d_now < d_prev3 - 0.05:
        return False
    cross_cnt = 0
    for k in range(max(1, idx - 14), idx + 1):
        if M[c0][k] is not None and M[floor_ma_p][k] is not None and M[c0][k - 1] is not None and M[floor_ma_p][k - 1] is not None:
            d_curr = M[c0][k] - M[floor_ma_p][k]
            d_prev = M[c0][k - 1] - M[floor_ma_p][k - 1]
            if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                cross_cnt += 1
    if cross_cnt > 1:
        return False
    return r56.compute_single_chart_river_state(prep, idx, side) != "counter_river_headwind"


def env_side(prep: dict[str, Any], idx: int) -> int:
    for side in (1, -1):
        for g in (2, 3, 1):
            if c1_env_ok(prep, idx, side, g):
                return side
    return 0


# ---------------------------------------------------------------------------------------------
# 记录：与 run56_copy.main() 第 724~747 行同口径
# ---------------------------------------------------------------------------------------------
def make_rec(code: str, tf: str, s: dict[str, Any], sim: dict[str, Any], tick: float, src: str) -> dict[str, Any]:
    sec = r56.TF_SECONDS[tf]
    return {
        "code": code,
        "micro_tf": tf,
        "side": s["side"],
        "gear": s.get("gear", 2),
        "entry_idx": s["entry_idx"],
        "open_ts": int(s["entry_ts"]),
        "entry_close_ts": int(s["entry_ts"]) + sec,
        "exit_close_ts": int(sim["exit_ts"]) + sec,
        "breakeven_close_ts": (int(sim["breakeven_ts"]) + sec) if sim["breakeven_ts"] is not None else None,
        "gross_r": sim["ret_r"],
        "net_r": round(sim["ret_r"] - 2.0 * tick / s["risk"], 4),
        "stop_ticks": round(s["risk"] / tick, 2),
        "river_state": s.get("river_state"),
        "exit_reason": sim["exit_reason"],
        "src": src,
    }


def passes_stop(rec: dict[str, Any]) -> bool:
    return not (rec["micro_tf"] in SMALL and rec["stop_ticks"] < MIN_STOP)


def entry_at(prep, bars, idx: int, side: int, tick: float) -> dict[str, Any]:
    H, L, C, A = prep["H"], prep["L"], prep["C"], prep["A"]
    sl = (max(H[idx], H[idx - 1]) + tick) if side == -1 else (min(L[idx], L[idx - 1]) - tick)
    cm = C[idx]
    return {
        "side": side,
        "entry_idx": idx,
        "entry_ts": bars[idx]["time"],
        "entry_time": bars[idx].get("source_time", ""),
        "entry_p": cm,
        "risk": max(abs(cm - sl), 0.5 * A[idx]),
        "gear": 9,
        "river_state": None,
    }


def mstats(recs: list[dict[str, Any]], key: str = "net_r") -> dict[str, Any]:
    if not recs:
        return {"n": 0, "sum": 0.0, "mean": 0.0, "se": 0.0, "cluster_se": 0.0, "maxDD_R": 0.0, "win_rate": 0.0}
    return r56.acct_metrics_with_cluster_se(recs, key)


def week_key(rec: dict[str, Any]) -> tuple[str, str]:
    d = dt.datetime.fromtimestamp(int(rec["entry_close_ts"]), tz=dt.timezone.utc)
    y, w, _ = d.isocalendar()
    return rec["code"], f"{y}-W{w:02d}"


def year_of(rec: dict[str, Any]) -> int:
    return dt.datetime.fromtimestamp(int(rec["open_ts"]), tz=dt.timezone.utc).year


def summarize_seeds(strat_mean: float, rand_means: list[float]) -> dict[str, Any]:
    if len(rand_means) < 2:
        return {"strat_mean": round(strat_mean, 4), "rand_mean": None, "rand_sd": None, "z": None}
    mu, sd = statistics.mean(rand_means), statistics.stdev(rand_means)
    return {
        "strat_mean": round(strat_mean, 4),
        "rand_mean": round(mu, 4),
        "rand_sd": round(sd, 4),
        "z": round((strat_mean - mu) / sd, 2) if sd > 0 else None,
        "rand_beats_strat_seeds": sum(1 for m in rand_means if m >= strat_mean),
        "seeds": len(rand_means),
    }


def main() -> None:
    t0 = time.time()
    strat: dict[str, list[dict[str, Any]]] = defaultdict(list)      # tf -> Strict 记录（含未过滤）
    flips: dict[str, list[dict[str, Any]]] = defaultdict(list)      # tf -> 反手记录（与 strat 一一对应）
    env_pool: dict[tuple[str, str], list[tuple[int, int]]] = {}     # (code, tf) -> [(idx, side)]
    env_cache: dict[tuple[str, str], dict[int, dict[str, Any]]] = defaultdict(dict)
    loaded: dict[tuple[str, str], tuple[Any, Any, float]] = {}
    macro_env: dict[tuple[str, str], tuple[list[int], list[int]]] = {}  # (code, tf) -> (close_ts, env_side)
    raw_sig_macro: dict[str, dict[str, list[tuple[int, int, int]]]] = defaultdict(lambda: defaultdict(list))
    c1_mismatch = 0
    n_sig_checked = 0
    bar_counts: dict[str, int] = defaultdict(int)

    for code, _name, tick in r56.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        tick = float(tick)
        for tf in SCAN_TFS:
            try:
                raw = data_adapter.bars(ROOT, sym, tf, contract_id=f"tianqin:{sym}", copy_result=False)["bars"]
                bars = [b for b in raw if b.get("is_complete", True)]
                if len(bars) < 70:
                    continue
                prep = r56.prepare_series(bars)
            except Exception:
                continue
            bar_counts[tf] += len(bars)
            sec = r56.TF_SECONDS[tf]
            sigs = r56.generate_single_chart_signals(prep, bars, tf, tick, enabled_gears=(2, 3, 1), loose_mode=False)
            for s in sigs:
                n_sig_checked += 1
                if not c1_env_ok(prep, s["entry_idx"], s["side"], s["gear"]):
                    c1_mismatch += 1
                sim = r56.simulate_exit_x2(s, prep, bars, max_bars=48)
                rec = make_rec(code, tf, s, sim, tick, "gear")
                strat[tf].append(rec)
                fs = entry_at(prep, bars, s["entry_idx"], -s["side"], tick)
                fsim = r56.simulate_exit_x2(fs, prep, bars, max_bars=48)
                frec = make_rec(code, tf, fs, fsim, tick, "flip")
                frec["orig_passes_stop"] = passes_stop(rec)
                flips[tf].append(frec)
                if tf in ("1d", "2d"):
                    e_close = int(s["entry_ts"]) + sec
                    raw_sig_macro[code][tf].append((e_close, e_close + 5 * sec, s["side"]))
            n = prep["n"]
            O, H, L, A = prep["O"], prep["H"], prep["L"], prep["A"]
            sides = [0] * n
            for idx in range(65, n - 1):
                if not prep["valid"][idx] or A[idx] is None or A[idx] <= 0 or H[idx] <= L[idx]:
                    continue
                sides[idx] = env_side(prep, idx)
            env_pool[(code, tf)] = [(i, sd) for i, sd in enumerate(sides) if sd != 0]
            loaded[(code, tf)] = (prep, bars, tick)
            if tf in ("1d", "2d"):
                macro_env[(code, tf)] = ([int(b["time"]) + sec for b in bars], sides)
        print(f"[{time.time() - t0:6.0f}s] {code:9s} scanned", flush=True)

    # ---------------- P1 同环境随机 + P2 反手（信号层，逐周期） ----------------
    def env_rec(code: str, tf: str, idx: int, side: int) -> dict[str, Any]:
        cache = env_cache[(code, tf)]
        if idx not in cache:
            prep, bars, tick = loaded[(code, tf)]
            s = entry_at(prep, bars, idx, side, tick)
            sim = r56.simulate_exit_x2(s, prep, bars, max_bars=48)
            cache[idx] = make_rec(code, tf, s, sim, tick, "env_random")
        return cache[idx]

    def draw(code: str, tf: str, target: int, rng: random.Random) -> list[dict[str, Any]]:
        pool = env_pool.get((code, tf), [])
        if target <= 0 or not pool:
            return []
        n = loaded[(code, tf)][0]["n"]
        blocked = bytearray(n + 12)
        order = list(range(len(pool)))
        rng.shuffle(order)
        out: list[dict[str, Any]] = []
        for j in order:
            idx, side = pool[j]
            if blocked[idx]:
                continue
            for k in range(max(0, idx - 5), min(n, idx + 6)):
                blocked[k] = 1
            rec = env_rec(code, tf, idx, side)
            if passes_stop(rec):
                out.append(rec)
                if len(out) >= target:
                    break
        return out

    targets: dict[tuple[str, str], int] = defaultdict(int)
    for tf, recs in strat.items():
        for r in recs:
            if passes_stop(r):
                targets[(r["code"], tf)] += 1

    per_tf: dict[str, Any] = {}
    rand_pool_by_seed: list[list[dict[str, Any]]] = [[] for _ in range(SEEDS)]
    for tf in SCAN_TFS:
        srecs = [r for r in strat[tf] if passes_stop(r)]
        if not srecs:
            continue
        frecs = [f for f in flips[tf] if f["orig_passes_stop"]]
        rand_means, rand_sums = [], []
        for seed in range(SEEDS):
            rng = random.Random(1000 * seed + 7)
            picked: list[dict[str, Any]] = []
            for code in sorted({r["code"] for r in srecs}):
                picked.extend(draw(code, tf, targets[(code, tf)], rng))
            if picked:
                rand_means.append(sum(p["net_r"] for p in picked) / len(picked))
                rand_sums.append(sum(p["net_r"] for p in picked))
            if tf in POOL_TFS:
                rand_pool_by_seed[seed].extend(picked)
        ms = mstats(srecs)
        mf = mstats(frecs)
        per_tf[tf] = {
            "strategy_signal_level": {k: ms[k] for k in ("n", "sum", "mean", "cluster_se", "win_rate")},
            "flip_signal_level": {k: mf[k] for k in ("n", "sum", "mean", "cluster_se", "win_rate")},
            "env_random": summarize_seeds(ms["mean"], rand_means),
            "env_pool_bars": sum(len(env_pool.get((c, tf), [])) for c, _n, _t in r56.UNIVERSE_INSTRUMENTS),
            "bars_total": bar_counts[tf],
        }
        print(f"[{time.time() - t0:6.0f}s] P1/P2 {tf:4s} strat={ms['mean']:+.3f} (n={ms['n']}) "
              f"rand={per_tf[tf]['env_random'].get('rand_mean')} z={per_tf[tf]['env_random'].get('z')} flip={mf['mean']:+.3f}", flush=True)

    # ---------------- P3 Run 56 表 1 口径账户（10m~120m，分品种 Safe_Pyramiding） ----------------
    def pool_of(recs_by_tf: dict[str, list[dict[str, Any]]], river_pro: bool = False) -> list[dict[str, Any]]:
        out = []
        for tf in POOL_TFS:
            for r in recs_by_tf.get(tf, []):
                if not passes_stop(r):
                    continue
                if river_pro and tf in ("5m", "10m", "15m", "30m", "60m") and r["river_state"] != "all_aligned_with_river":
                    continue
                out.append(r)
        return out

    def breakdown(acct: list[dict[str, Any]]) -> dict[str, Any]:
        by_sym = defaultdict(list)
        by_year = defaultdict(list)
        by_period = defaultdict(list)
        by_gear = defaultdict(list)
        by_side = defaultdict(list)
        by_tf = defaultdict(list)
        for r in acct:
            by_sym[r["code"]].append(r["net_r"])
            by_year[str(year_of(r))].append(r["net_r"])
            by_period[r56.period_of(r["open_ts"])].append(r["net_r"])
            by_gear[f"Gear{r['gear']}"].append(r["net_r"])
            by_side["long" if r["side"] > 0 else "short"].append(r["net_r"])
            by_tf[r["micro_tf"]].append(r["net_r"])
        fold = lambda d: {k: r56.stats(v) for k, v in sorted(d.items())}  # noqa: E731
        sym_sums = sorted(((k, round(sum(v), 2)) for k, v in by_sym.items()), key=lambda x: -x[1])
        total = sum(s for _k, s in sym_sums)
        top3 = sum(s for _k, s in sym_sums[:3])
        return {
            "all": mstats(acct),
            "unseen7": mstats([r for r in acct if r["code"] in UNSEEN]),
            "seen8": mstats([r for r in acct if r["code"] not in UNSEEN]),
            "by_symbol_sum": dict(sym_sums),
            "top3_share_of_total": round(top3 / total, 3) if total else None,
            "symbols_positive": sum(1 for _k, s in sym_sums if s > 0),
            "by_year": fold(by_year),
            "by_period": fold(by_period),
            "by_gear": fold(by_gear),
            "by_side": fold(by_side),
            "by_tf": fold(by_tf),
        }

    acct_strict = r56.filter_safe_pyramiding_per_symbol(pool_of(strat))
    acct_pro = r56.filter_safe_pyramiding_per_symbol(pool_of(strat, river_pro=True))
    flips_pool = {tf: [f for f in flips[tf] if f["orig_passes_stop"]] for tf in POOL_TFS}
    acct_flip = r56.filter_safe_pyramiding_per_symbol([f for tf in POOL_TFS for f in flips_pool[tf]])
    rand_acct_sums, rand_acct_means = [], []
    for seed in range(SEEDS):
        acc = r56.filter_safe_pyramiding_per_symbol(rand_pool_by_seed[seed])
        if acc:
            rand_acct_sums.append(sum(r["net_r"] for r in acc))
            rand_acct_means.append(sum(r["net_r"] for r in acc) / len(acc))
    m_strict = mstats(acct_strict)
    p3 = {
        "SC_G123_Strict": breakdown(acct_strict),
        "SC_G123_RiverPro": breakdown(acct_pro),
        "flip_account": mstats(acct_flip),
        "env_random_account": {
            "sum": summarize_seeds(m_strict["sum"], rand_acct_sums),
            "mean": summarize_seeds(m_strict["mean"], rand_acct_means),
        },
    }
    print(f"[{time.time() - t0:6.0f}s] P3 strict acct n={m_strict['n']} sum={m_strict['sum']} "
          f"rand_sum={p3['env_random_account']['sum'].get('rand_mean')} z={p3['env_random_account']['sum'].get('z')}", flush=True)

    # ---------------- P4 / P5 现役 Run 48 正面比较 + 合并账户门槛 ----------------
    cands = []
    ml_errors = []
    for code, _name, tick in r48.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        sector = r48.get_symbol_sector_v51(sym)
        for mtf, utf in LIVE_PAIRS:
            try:
                ds_M, ds_m, pM, pm, mp = r48.load_pair_data(sym, f"tianqin:{sym}", mtf, utf)
                r48.ensure_long_mas_v46(pM, (120, 168, 300))
                mac_times = [b["time"] for b in ds_M]
                for tr in r48.generate_clean_signals(pM, pm, ds_M, ds_m, mp, "D3_Minimal_Combo", "F2_anti_chop", float(tick)):
                    T_closed = bisect.bisect_right(mac_times, ds_m[tr["entry_idx"]]["time"]) - 2
                    rv = r48.compute_macro_river_state_v49(pM, T_closed, tr["side"])
                    base = {**tr, **rv, "sym": sym, "symbol": sym, "sector": sector, "micro_tf": utf,
                            "pair": f"{mtf}->{utf}", "tick_size": float(tick)}
                    cands.append(r48.simulate_exit_with_daily_mtm_v51(base, pm, ds_m, 48, "none"))
            except Exception as exc:  # 记下来，不让一个品种拖垮整个探针
                ml_errors.append(f"{sym} {mtf}->{utf}: {type(exc).__name__}: {exc}")
    ml_acc_own, ml_heat = r48.filter_risk_budget_portfolio_v51(cands, scheme="A0_K1_1R", small_min_stop_ticks=MIN_STOP, skip_counter_river="all")
    ml_own_metrics = r48.compute_comprehensive_metrics_v51(ml_acc_own, ml_heat)

    def ml_rec(t: dict[str, Any]) -> dict[str, Any]:
        return {
            "code": t["sym"].split("@", 1)[1],
            "micro_tf": t["micro_tf"],
            "side": t["side"],
            "gear": 0,
            "open_ts": int(t["entry_close_ts"]) - r56.TF_SECONDS[t["micro_tf"]],
            "entry_close_ts": int(t["entry_close_ts"]),
            "exit_close_ts": int(t["exit_close_ts"]),
            "breakeven_close_ts": t.get("breakeven_close_ts"),
            "net_r": round(float(t["ret_r"]) - 2.0 * float(t["cost_1t_r"]), 4),
            "stop_ticks": float(t["stop_ticks"]),
            "pair": t["pair"],
            "src": "ML",
        }

    ml_eligible = [ml_rec(t) for t in cands
                   if not (t["micro_tf"] in SMALL and float(t["stop_ticks"]) < MIN_STOP)
                   and t.get("river_state") != "counter_river_headwind"]
    gear_pool = pool_of(strat)
    acc_ml = r56.filter_safe_pyramiding_per_symbol(ml_eligible)
    acc_comb = r56.filter_safe_pyramiding_per_symbol(ml_eligible + gear_pool)
    acc_gear = r56.filter_safe_pyramiding_per_symbol(gear_pool)

    def uid(r: dict[str, Any]) -> tuple:
        return (r["src"], r["code"], r["micro_tf"], r["entry_close_ts"], r["side"], r.get("pair", ""), r.get("gear"))

    ids_ml = {uid(r) for r in acc_ml}
    ids_comb = {uid(r) for r in acc_comb}
    added = [r for r in acc_comb if uid(r) not in ids_ml]
    displaced = [r for r in acc_ml if uid(r) not in ids_comb]
    clusters: dict[tuple[str, str], float] = defaultdict(float)
    for r in acc_comb:
        clusters[week_key(r)] += r["net_r"]
    for r in acc_ml:
        clusters[week_key(r)] -= r["net_r"]
    G = len(clusters)
    delta = sum(clusters.values())
    mu = delta / G if G else 0.0
    se_sum = math.sqrt(G / (G - 1) * sum((v - mu) ** 2 for v in clusters.values())) if G > 1 else 0.0
    delta_unseen = sum(v for (c, _w), v in clusters.items() if c in UNSEEN)
    delta_by_period = defaultdict(float)
    for r in acc_comb:
        delta_by_period[r56.period_of(r["open_ts"])] += r["net_r"]
    for r in acc_ml:
        delta_by_period[r56.period_of(r["open_ts"])] -= r["net_r"]
    m_ml, m_comb, m_gear = mstats(acc_ml), mstats(acc_comb), mstats(acc_gear)
    gate = {
        "affected_trades": len(added) + len(displaced),
        "added_gear_trades": len(added),
        "displaced_mainline_trades": len(displaced),
        "delta_sum_R": round(delta, 2),
        "delta_cluster_se_R": round(se_sum, 2),
        "z": round(delta / se_sum, 2) if se_sum else None,
        "delta_unseen7_R": round(delta_unseen, 2),
        "delta_by_period_R": {k: round(v, 2) for k, v in sorted(delta_by_period.items())},
        "dd_mainline_R": m_ml["maxDD_R"],
        "dd_combined_R": m_comb["maxDD_R"],
        "dd_ratio": round(m_comb["maxDD_R"] / m_ml["maxDD_R"], 3) if m_ml["maxDD_R"] else None,
    }
    gate["pass_n30"] = gate["affected_trades"] >= 30
    gate["pass_z2"] = bool(gate["z"] is not None and gate["z"] >= 2.0)
    gate["pass_unseen"] = gate["delta_unseen7_R"] > 0
    gate["pass_dd"] = bool(gate["dd_ratio"] is not None and gate["dd_ratio"] <= 1.2)
    gate["pass_all"] = all(gate[k] for k in ("pass_n30", "pass_z2", "pass_unseen", "pass_dd"))
    p45 = {
        "mainline_own_portfolio_metrics": {k: v for k, v in ml_own_metrics.items() if v is None or isinstance(v, (int, float, str))},
        "mainline_load_errors": ml_errors,
        "mainline_same_metric": m_ml,
        "mainline_breakdown": breakdown(acc_ml),
        "gears_alone_same_metric": m_gear,
        "combined_same_metric": m_comb,
        "gate_D16": gate,
        "mainline_candidates": len(cands),
        "mainline_eligible": len(ml_eligible),
    }
    print(f"[{time.time() - t0:6.0f}s] P4 ML n={m_ml['n']} sum={m_ml['sum']} dd={m_ml['maxDD_R']} | gears n={m_gear['n']} "
          f"sum={m_gear['sum']} dd={m_gear['maxDD_R']} | P5 delta={gate['delta_sum_R']} z={gate['z']} pass={gate['pass_all']}", flush=True)

    # ---------------- P6 下钻对照（Ultra_1d_2d） ----------------
    micro_pool = []
    for mtf in ("60m", "30m", "15m"):
        for r in strat[mtf]:
            if mtf in ("30m", "15m") and r["stop_ticks"] < MIN_STOP:
                continue
            micro_pool.append(r)

    def in_trigger_window(r: dict[str, Any]) -> bool:
        for utf in ("1d", "2d"):
            for w0, w1, ws in raw_sig_macro[r["code"]][utf]:
                if ws == r["side"] and w0 <= r["entry_close_ts"] <= w1:
                    return True
        return False

    def macro_env_aligned(r: dict[str, Any]) -> bool:
        for utf in ("1d", "2d"):
            key = (r["code"], utf)
            if key not in macro_env:
                continue
            closes, sides = macro_env[key]
            k = bisect.bisect_right(closes, r["entry_close_ts"]) - 1
            if k >= 0 and sides[k] == r["side"]:
                return True
        return False

    drill = [r for r in micro_pool if in_trigger_window(r)]
    env_al = [r for r in micro_pool if macro_env_aligned(r)]
    env_only = [r for r in env_al if not in_trigger_window(r)]
    neither = [r for r in micro_pool if not in_trigger_window(r) and not macro_env_aligned(r)]
    p6 = {}
    for label, recs in (("all_micro_15m_30m_60m", micro_pool), ("drill_after_1d2d_trigger", drill),
                        ("macro_env_aligned_1d_or_2d", env_al), ("env_aligned_but_no_trigger", env_only),
                        ("neither", neither)):
        acc = r56.filter_safe_pyramiding_per_symbol(recs)
        m = mstats(acc)
        p6[label] = {k: m[k] for k in ("n", "sum", "mean", "cluster_se", "maxDD_R", "win_rate")}
    print(f"[{time.time() - t0:6.0f}s] P6 drill={p6['drill_after_1d2d_trigger']['mean']} env_only={p6['env_aligned_but_no_trigger']['mean']}", flush=True)

    out = {
        "meta": {
            "run": 57,
            "agent": "claude",
            "target": "Run 56 antigravity (run56_copy.py sha256 416d9bde938f)",
            "mainline": "Run 48 run.py sha256 79a4c708786d, S3_K1_Stop14t_NoCRAll",
            "cut_wall_beijing": os.environ.get("CUT_WALL"),
            "seeds": SEEDS,
            "cost": "2 ticks round trip",
            "unseen_symbols": UNSEEN,
            "seconds": round(time.time() - t0, 1),
        },
        "P0_c1_replica_check": {"signals_checked": n_sig_checked, "mismatches": c1_mismatch},
        "P1_P2_per_tf_signal_level": per_tf,
        "P3_account_10m_120m": p3,
        "P4_P5_vs_mainline": p45,
        "P6_drilldown_control": p6,
    }
    (HERE / "probe_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"saved probe_results.json in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
