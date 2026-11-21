#!/usr/bin/env python3
"""
Run 54 debug 探针（Claude）：只 import run48_current_copy.py（Run 48 run.py 逐字节拷贝；前 1588 行与 run_v48_frozen.py 相同），
不改任何策略/引擎逻辑。可选 CUT_WALL=北京墙钟 截断数据（与 repro_with_cutoff.py 同口径）。

P1 逐品种成绩单（报告第六节没有数据来源，这里实算）
P2 D3_Strict_X2 的 200-seed 随机：精确 均值/SD/z（Run 48 只存了中位数加总）
P3 无时钟/滞涨模式在数据末尾仍未平仓的单（按最后收盘浮盈计入）
P4 simulate_exit_with_daily_mtm_v51 与 simulate_exit_v46(X2_stag48_unlim_runner) 是否真的逐笔等价
P5 --recheck 的大河状态用了未收盘的大周期 K（T+1）；改用已收盘 T（= 实盘适配器口径）重算 B0~S7
P6 离场变体之间的配对差（同一批信号逐笔相减，按 品种×周 聚类标准误）
P7 成本：实盘离场 Stag48 下逐周期 2 / 3 tick 往返成本后的净 R
"""

from __future__ import annotations

import bisect
import datetime as dt
import importlib.util
import json
import math
import os
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter  # noqa: E402

if os.environ.get("CUT_WALL"):
    _CUT = int(dt.datetime.fromisoformat(os.environ["CUT_WALL"]).replace(tzinfo=dt.timezone.utc).timestamp())
    _orig_bars = data_adapter.bars

    def _cut_bars(*args, **kwargs):
        res = _orig_bars(*args, **kwargs)
        return {**res, "bars": [b for b in res["bars"] if int(b["time"]) < _CUT]}

    data_adapter.bars = _cut_bars

_spec = importlib.util.spec_from_file_location("run48_current_copy", HERE / "run48_current_copy.py")
r48 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r48)

CURATED = ROOT / "market-data" / "curated" / "tianqin"
MAIN = sorted(d.name for d in CURATED.iterdir() if d.name.startswith("KQ.i@"))
APPENDIX = ["KQ.i@SHFE.sn"]
PAIRS = [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("120m", "10m"), ("60m", "15m"), ("60m", "10m")]
LIVE_PAIRS = {"240m->60m", "120m->60m", "120m->30m", "60m->15m", "120m->10m"}
CFGS = r48.get_stage_configs()
PER_SYMBOL_STAGES = ["L0_Base_X2", "D3_Strict_X2", "D3_Strict_X2_Stag48_UnlimRunner", "D3_Strict_X2_Stag36_UnlimRunner", "D3_Strict_X2_Unlim9999"]
SH = dt.timezone.utc  # bar["time"] 是北京墙钟按 UTC 编码


def week_key(sym: str, ts: int) -> tuple[str, str]:
    y, w, _ = dt.datetime.fromtimestamp(int(ts), SH).isocalendar()
    return sym, f"{y}-W{w:02d}"


def cluster_sum_se(rows: list[tuple[tuple[str, str], float]]) -> tuple[float, float, int]:
    """总和及其聚类标准误（按 key 聚类，组间独立）。"""
    by: dict[tuple[str, str], float] = defaultdict(float)
    for k, v in rows:
        by[k] += v
    tot = sum(by.values())
    g = len(by)
    if g < 2:
        return tot, 0.0, g
    mean_c = tot / g
    var = sum((v - mean_c) ** 2 for v in by.values()) * g / (g - 1)
    return tot, math.sqrt(var), g


def random_seed_sums(env_pool, pm, ds_m, target_n, exit_mode, tick) -> list[float]:
    """逐行照抄 r48.run_random_baseline_200seeds 的抽样，只是把 200 个 sumR 全部返回（原函数只返回分位数）。"""
    H, L, C, A = pm["H"], pm["L"], pm["C"], pm["A"]
    cache = {}
    for idx_m, side in env_pool:
        if (idx_m, side) in cache:
            continue
        at = A[idx_m] or 1.0
        ep = C[idx_m]
        sl = (max(H[idx_m], H[idx_m - 1]) + tick) if side == -1 else (min(L[idx_m], L[idx_m - 1]) - tick)
        rk = max(abs(ep - sl), 0.5 * at)
        tr = {"side": side, "entry_idx": idx_m, "entry_ts": ds_m[idx_m]["time"], "entry_p": ep, "risk": rk}
        cache[(idx_m, side)] = r48.simulate_exit_v46(tr, pm, ds_m, 48, exit_mode, "causal_ohlc")
    out = []
    for seed in range(200):
        rng = random.Random(1000 + seed)
        sh = list(env_pool)
        rng.shuffle(sh)
        picked = []
        for cand in sh:
            if all(abs(cand[0] - p[0]) >= 6 for p in picked):
                picked.append(cand)
                if len(picked) >= target_n:
                    break
        picked.sort(key=lambda x: x[0])
        acc = r48.filter_portfolio_mode([cache[c] for c in picked], "Safe_Pyramiding")
        out.append(sum(t["ret_r"] for t in acc))
    return out


def main() -> None:
    res: dict[str, Any] = {"cut_wall": os.environ.get("CUT_WALL"), "main_symbols": MAIN}
    per_symbol: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(lambda: {"n": 0, "sumR": 0.0}))
    per_symbol_pair: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    rand_pair: dict[str, dict[str, float]] = defaultdict(lambda: {"strat": 0.0, "mean": 0.0, "var": 0.0, "p50sum": 0.0})
    open_end: dict[str, dict[str, float]] = defaultdict(lambda: {"n": 0, "mtm_R": 0.0, "locked_R": 0.0, "total_R": 0.0})
    paired: dict[str, list] = defaultdict(list)
    cost_rows: dict[str, dict[str, float]] = defaultdict(lambda: {"n": 0, "gross": 0.0, "net2": 0.0, "net3": 0.0, "stop_ticks": []})
    v51_cmp = {"n": 0, "mismatch": 0, "sum_v46": 0.0, "sum_v51": 0.0, "reasons": defaultdict(int)}

    for sym in MAIN + APPENDIX:
        tick = r48.get_symbol_tick(sym)
        for mtf, utf in PAIRS:
            pk = f"{mtf}->{utf}"
            ds_M, ds_m, pM, pm, mp = r48.load_pair_data(sym, f"tianqin:{sym}", mtf, utf)
            sims_by_stage: dict[str, list] = {}
            for stg in PER_SYMBOL_STAGES:
                cfg = CFGS[stg]
                sigs, env_pool = r48.generate_signals_v46(pM, pm, ds_M, ds_m, mp, mtf, utf, cfg, tick)
                sims = [r48.simulate_exit_v46(t, pm, ds_m, 48, cfg["exit"], "causal_ohlc") for t in sigs]
                sims_by_stage[stg] = sims
                safe = r48.filter_portfolio_mode(sims, "Safe_Pyramiding")
                m = r48.compute_r_metrics(safe)
                per_symbol_pair[sym][f"{pk}|{stg}"] = {"n": m["n"], "sumR": m["sumR"]}
                per_symbol[sym][stg]["n"] += m["n"]
                per_symbol[sym][stg]["sumR"] += m["sumR"]
                if sym not in MAIN:
                    continue
                if stg in ("D3_Strict_X2_Stag48_UnlimRunner", "D3_Strict_X2_Stag36_UnlimRunner", "D3_Strict_X2_Unlim9999"):
                    for s in safe:
                        open_end[stg]["total_R"] += s["ret_r"]
                        if s["exit_reason"] == "time":  # 上限 9999 根 → 只可能是数据到头还没平
                            bf = s["best_fav_r"]
                            locked = (0.5 * 2.0 + 0.5 * (max(0.3, 0.55 * bf) if bf >= 4.0 else 0.3)) if bf >= 2.0 else -1.0
                            open_end[stg]["n"] += 1
                            open_end[stg]["mtm_R"] += s["ret_r"]
                            open_end[stg]["locked_R"] += locked
                if stg == "D3_Strict_X2_Stag48_UnlimRunner":
                    for s in safe:
                        c = cost_rows[pk]
                        c["n"] += 1
                        c["gross"] += s["ret_r"]
                        c["net2"] += (s["pnl"] - 2 * tick) / s["risk"]
                        c["net3"] += (s["pnl"] - 3 * tick) / s["risk"]
                        c["stop_ticks"].append(s["risk"] / tick)
                if stg == "D3_Strict_X2":
                    ms = m
                    seeds = random_seed_sums(env_pool, pm, ds_m, ms["n"], cfg["exit"], tick)
                    mu = sum(seeds) / len(seeds)
                    var = sum((x - mu) ** 2 for x in seeds) / (len(seeds) - 1)
                    rp = rand_pair[pk]
                    rp["strat"] += ms["sumR"]
                    rp["mean"] += mu
                    rp["var"] += var
                    rp["p50sum"] += sorted(seeds)[100]
                    # P4: v51 与 v46 Stag48 逐笔比较（同一批 D3_Strict 信号）
                    for t in sigs:
                        a = r48.simulate_exit_v46(t, pm, ds_m, 48, "X2_stag48_unlim_runner", "causal_ohlc")
                        b = r48.simulate_exit_with_daily_mtm_v51({**t, "micro_tf": utf, "tick_size": tick}, pm, ds_m, 48, "none")
                        v51_cmp["n"] += 1
                        v51_cmp["sum_v46"] += a["ret_r"]
                        v51_cmp["sum_v51"] += b["ret_r"]
                        if abs(a["ret_r"] - b["ret_r"]) > 1e-3:
                            v51_cmp["mismatch"] += 1
                            v51_cmp["reasons"][f"{a['exit_reason']}->{b['exit_reason']}"] += 1
            # P6: 同一批 D3_Strict 信号，离场变体逐笔配对差（不经仓位门控）
            if sym in MAIN:
                base = sims_by_stage["D3_Strict_X2"]
                for alt in ("D3_Strict_X2_Stag48_UnlimRunner", "D3_Strict_X2_Stag36_UnlimRunner", "D3_Strict_X2_Unlim9999"):
                    for a, b in zip(base, sims_by_stage[alt]):
                        assert a["entry_idx"] == b["entry_idx"]
                        paired[alt].append((week_key(sym, a["entry_ts"]), b["ret_r"] - a["ret_r"]))
        print(f"done {sym}", flush=True)

    res["P1_per_symbol"] = {s: {k: {"n": v["n"], "sumR": round(v["sumR"], 2)} for k, v in d.items()} for s, d in per_symbol.items()}
    res["P1_per_symbol_pair"] = per_symbol_pair
    res["P2_random_pooled"] = {
        pk: {"strat_sumR": round(v["strat"], 2), "rand_mean_sumR": round(v["mean"], 2), "rand_sd_sumR": round(math.sqrt(v["var"]), 2),
             "z": round((v["strat"] - v["mean"]) / math.sqrt(v["var"]), 2) if v["var"] > 0 else None, "rand_sum_p50": round(v["p50sum"], 2)}
        for pk, v in rand_pair.items()
    }
    res["P3_open_at_data_end"] = {k: {kk: round(vv, 2) for kk, vv in v.items()} for k, v in open_end.items()}
    res["P4_v51_vs_v46"] = {**{k: (round(v, 2) if isinstance(v, float) else v) for k, v in v51_cmp.items() if k != "reasons"}, "reasons": dict(v51_cmp["reasons"])}
    res["P6_paired_vs_X2_48"] = {}
    for alt, rows in paired.items():
        tot, se, g = cluster_sum_se(rows)
        res["P6_paired_vs_X2_48"][alt] = {"n_signals": len(rows), "sum_diff_R": round(tot, 2), "cluster_se_R": round(se, 2), "z": round(tot / se, 2) if se else None, "clusters": g}
    res["P7_cost_stag48"] = {}
    for pk, c in cost_rows.items():
        st = sorted(c["stop_ticks"])
        res["P7_cost_stag48"][pk] = {"n": c["n"], "gross_R": round(c["gross"], 1), "net_2tick_R": round(c["net2"], 1), "net_3tick_R": round(c["net3"], 1),
                                    "median_stop_ticks": round(st[len(st) // 2], 1) if st else None, "live": pk in LIVE_PAIRS}

    # P5: --recheck 大河状态 T+1（原版）vs T（已收盘，实盘口径）
    res["P5_recheck_river_lookahead"] = recheck_river_variants()
    (HERE / "probe_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("saved probe_results.json")


def recheck_river_variants() -> dict[str, Any]:
    """复刻 r48.run_forward_recheck_1_3_6m 的候选生成（逐行同逻辑），只多一个 T_closed 偏移参数。"""
    out: dict[str, Any] = {}
    cands = {0: [], -1: []}
    max_bar_ts = 0
    for code, _name, tick in r48.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        sec = r48.get_symbol_sector_v51(sym)
        for mtf, utf in [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("60m", "15m"), ("120m", "10m"), ("60m", "10m")]:
            try:
                ds_M, ds_m, pM, pm, mp = r48.load_pair_data(sym, f"tianqin:{sym}", mtf, utf)
            except Exception:
                continue
            if not ds_m:
                continue
            max_bar_ts = max(max_bar_ts, int(ds_m[-1]["time"]))
            r48.ensure_long_mas_v46(pM, (120, 168, 300))
            mac_times = [b["time"] for b in ds_M]
            raw = r48.generate_clean_signals(pM, pm, ds_M, ds_m, mp, "D3_Minimal_Combo", "F2_anti_chop", float(tick))
            for tr in raw:
                T_closed = bisect.bisect_right(mac_times, ds_m[tr["entry_idx"]]["time"]) - 1
                base = {**tr, "sym": sym, "symbol": sym, "sector": sec, "micro_tf": utf, "pair": f"{mtf}->{utf}", "tick_size": float(tick)}
                sim = None
                for off in (0, -1):
                    rv = r48.compute_macro_river_state_v49(pM, T_closed + off, tr["side"])
                    if sim is None:
                        sim = r48.simulate_exit_with_daily_mtm_v51({**base, **rv}, pm, ds_m, 48, "none")
                    cands[off].append({**sim, **rv})
    schemes = [("B0", "A0_K1_1R", 0.0, "none"), ("S1", "A0_K1_1R", 14.0, "none"), ("S2", "A0_K1_1R", 14.0, "surge"), ("S3", "A0_K1_1R", 14.0, "all"),
               ("S5", "A5_3Tier_RiskBudget", 14.0, "none"), ("S6", "A5_3Tier_RiskBudget", 14.0, "surge"), ("S7", "A5_3Tier_RiskBudget", 14.0, "all")]
    for off, label in ((0, "orig_T_plus_1_lookahead"), (-1, "causal_T_closed")):
        out[label] = {}
        for name, sch, mst, cr in schemes:
            acc, heat = r48.filter_risk_budget_portfolio_v51(cands[off], scheme=sch, small_min_stop_ticks=mst, skip_counter_river=cr)
            out[label][name] = {
                "full": r48.compute_comprehensive_metrics_v51(acc, heat),
                "last6m": r48.compute_comprehensive_metrics_v51(acc, heat, min_entry_ts=max_bar_ts - 180 * 86400),
            }
        n_cr = sum(1 for c in cands[off] if c["river_state"] == "counter_river_headwind")
        out[label]["n_counter_river"] = n_cr
    out["n_state_changed"] = sum(1 for a, b in zip(cands[0], cands[-1]) if a["river_state"] != b["river_state"])
    out["n_cands"] = len(cands[0])
    return out


if __name__ == "__main__":
    main()
