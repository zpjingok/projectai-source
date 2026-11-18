#!/usr/bin/env python3
"""
Run 143 (Audit Follow-up · Quasi-OOS Pre2025 on 15m/30m & Remove LowCost6 Hardcoded List):
  Part 1 — Quasi-OOS Pre2025 Test (`15m`, `30m`, `15m+30m`, exact frozen rules, zero parameter tuning):
    1) `PG_A2_Base` vs `PG_A2_Char1v1_R2` vs `PG_A2_Char1v2_R2` (All 15 symbols, >=14t, W25, StepBE)
    2) `NR_P1_B3B_Base` vs `NR_P1_B3B_X1d` (both LowCost6 and All15_PhysGateOnly >=8t & cr<=18%)
    3) `ZP_SubV_Base` vs `ZP_SubV_Skip510` (both LowCost6 and All15_PhysGateOnly >=8t & cr<=18%)

  Part 2 — Unfiltered Universe Test on Ultra-Short (`3m/5m/10m NR-P1`, `5m/10m ZP`):
    Compares `LowCost6` vs `All15_PhysGateOnly` vs `Other9_PhysGateOnly`
    under identical causal cost gate (`stop_ticks >= 8.0 and cr_d57 <= 0.18`).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
LIVE_DIR = PROJECT_ROOT / "live_monitor"
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"
RUN131_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore"
RUN132_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore"
RUN133_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore"
RUN134_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore"
RUN135_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore"
RUN138_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore"
RUN139_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore"
RUN141_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore"

for p in (
    PROJECT_ROOT, LIVE_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN128_DIR,
    RUN131_DIR, RUN132_DIR, RUN133_DIR, RUN134_DIR, RUN135_DIR, RUN138_DIR, RUN139_DIR, RUN141_DIR,
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131  # noqa: E402
import run133_subvalley_reset_and_shadow_d65_benchmark_explore as r133  # noqa: E402
import run134_ma35_60_pool1_three_branches_and_youth_window_explore as r134  # noqa: E402
import run135_pool1_v2_and_pool123_stack_relay_explore as r135  # noqa: E402
import run138_terminal_ma_wobble_and_pg120_ablation_explore as r138  # noqa: E402
import run139_terminal_wobble_slow_s_reentry_explore as r139  # noqa: E402
import run141_char1_v2_queue_pinch_patch_explore as r141  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

core = r123.core
CUTOFF_STR = r131.CUTOFF_STR
CUTOFF_TS = r131.CUTOFF_TS
SPLIT_2025_TS = r131.SPLIT_2025_TS
LOWCOST6_ROOTS = set(r131.LOWCOST6_ROOTS)

for _idx, _tf in enumerate(("30m", "15m", "10m", "5m", "3m")):
    core.QUALITY_PRIO[f"Single:{_tf}"] = _idx
    core.QUALITY_PRIO[f"P1B3B:{_tf}"] = _idx
    core.QUALITY_PRIO[f"SubV:{_tf}"] = _idx

LOAD_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m")


def _prepare_ch(bars: List[Dict[str, Any]], prep: Dict[str, Any]) -> Dict[str, Any]:
    ch = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
    r131._ensure_ma3(ch)
    r134._ensure_ma50(ch)
    for p_l in (120, 168, 300):
        ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
    return ch


def run_self_checks() -> Dict[str, Any]:
    """Verify causal truncation (0 diff) & mirror symmetry (0 diff) on 15m data."""
    sym = "KQ.i@DCE.p"
    bars = sorted(core.load_bars(sym, "15m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-900:]

    def _build(bs: List[Dict[str, Any]]) -> Dict[str, Any]:
        pr = core.prepare_series(bs, include_long_mas=True)
        core.ensure_long_mas(pr, (50, 120, 168, 300, 600))
        return _prepare_ch(bs, pr)

    ch_full = _build(bars)
    p_full = {
        "c1_510": r138.compute_pair_terminal_arrays(ch_full, 5, 10, -1)["char1"],
        "pa_510": r141.compute_patched_terminal_arrays(ch_full, 5, 10, -1)["patch_a"],
    }
    p_full["nr_b3b"] = np.array([int(sg["j"]) for sg in r135.scan_pool_v2(ch_full, 2.0, -1, p_sub=5, p_in=10, p_anchor=20, p_spine=35, p_slow=50, p_outer=60, min_j=125) if sg.get("branch") == "B3B" and sg.get("youth_strict")], dtype=np.int64)

    rng = np.random.default_rng(143)
    ks = sorted(int(k) for k in rng.choice(np.arange(150, len(bars) - 5), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        ch_t = _build(sub)
        if not np.array_equal(p_full["c1_510"][: k + 1], r138.compute_pair_terminal_arrays(ch_t, 5, 10, -1)["char1"]):
            trunc_diffs += 1
        if not np.array_equal(p_full["pa_510"][: k + 1], r141.compute_patched_terminal_arrays(ch_t, 5, 10, -1)["patch_a"]):
            trunc_diffs += 1
        sub_b3b = np.array([int(sg["j"]) for sg in r135.scan_pool_v2(ch_t, 2.0, -1, p_sub=5, p_in=10, p_anchor=20, p_spine=35, p_slow=50, p_outer=60, min_j=125) if sg.get("branch") == "B3B" and sg.get("youth_strict")], dtype=np.int64)
        if not np.array_equal(p_full["nr_b3b"][p_full["nr_b3b"] <= k], sub_b3b):
            trunc_diffs += 1

    mir = [{"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])} for b in bars]
    ch_m = _build(mir)
    sym_diffs = 0
    if not np.array_equal(p_full["c1_510"], r138.compute_pair_terminal_arrays(ch_m, 5, 10, +1)["char1"]):
        sym_diffs += 1
    if not np.array_equal(p_full["pa_510"], r141.compute_patched_terminal_arrays(ch_m, 5, 10, +1)["patch_a"]):
        sym_diffs += 1
    mir_b3b = np.array([int(sg["j"]) for sg in r135.scan_pool_v2(ch_m, 2.0, +1, p_sub=5, p_in=10, p_anchor=20, p_spine=35, p_slow=50, p_outer=60, min_j=125) if sg.get("branch") == "B3B" and sg.get("youth_strict")], dtype=np.int64)
    if not np.array_equal(p_full["nr_b3b"], mir_b3b):
        sym_diffs += 1

    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}")
    return {"truncation_points": len(ks), "truncation_diffs": trunc_diffs, "symmetry_diffs": sym_diffs}


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    sec = core.get_symbol_sector(sym)
    tick = float(cost_info["tick"])
    is_lc6 = root in LOWCOST6_ROOTS
    gear_to_pair = {1: (5, 10), 2: (10, 20), 3: (20, 35)}

    tf_meta: Dict[str, Tuple[int, int]] = {}
    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        n = len(bars)
        if n < 140:
            continue
        tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        tf_meta[tf] = (int(tc[0]), int(tc[-1]))
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        ch = _prepare_ch(bars, prep)

        pa_v2: Dict[Tuple[int, int, int], Dict[str, np.ndarray]] = {}
        for pf, ps in ((5, 10), (10, 20), (20, 35)):
            for sd in (1, -1):
                pa_v2[(pf, ps, sd)] = r141.compute_patched_terminal_arrays(ch, pf, ps, sd)

        # -----------------------------------------------------------------
        # A. Gear A2 (Run 130 / 139 / 141) on 15m and 30m (All 15 symbols)
        # -----------------------------------------------------------------
        if tf in ("15m", "30m"):
            sg_sigs = ssl._scan_single_chart_gear(prep, bars, tf, sym, sym, sec, tick, min_sig_idx=65)
            skipped_v1: List[Tuple[int, int, int]] = []
            skipped_v2: List[Tuple[int, int, int]] = []
            for sg in sg_sigs:
                if sg.get("river_state") != "inside_river_tangle":
                    continue
                gear = int(sg.get("gear", 0))
                if gear not in (1, 2):
                    continue
                j_e = int(sg["entry_idx"])
                if j_e >= n - 1:
                    continue
                rk = float(sg["risk"])
                if rk / tick + 1e-9 < 14.0:
                    continue
                atr_j = float(ch["atr_eff"][j_e])
                sl_p = float(sg["sl_p"])
                if not (atr_j > 0.0 and abs(float(sg["entry_p"]) - sl_p) <= 2.5 * atr_j):
                    continue
                sd = int(sg["side"])
                ex = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
                rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"Single:{tf}", "side": sd, "entry_close_ts": int(tc[j_e]), **ex}
                pools[f"PG_A2_Base|{tf}"].append(rec)
                pools["PG_A2_Base|15m30m"].append(rec)

                pf, ps = gear_to_pair[gear]
                pa = pa_v2[(pf, ps, sd)]
                f_v1 = bool(pa["char1_v1"][j_e] or pa["char1_v1"][j_e - 1])
                f_v2 = bool(pa["patch_a"][j_e] or pa["patch_a"][j_e - 1])
                if not f_v1:
                    pools[f"PG_A2_v1_R2|{tf}"].append(rec)
                    pools["PG_A2_v1_R2|15m30m"].append(rec)
                else:
                    skipped_v1.append((j_e, sd, gear))
                if not f_v2:
                    pools[f"PG_A2_v2_R2|{tf}"].append(rec)
                    pools["PG_A2_v2_R2|15m30m"].append(rec)
                else:
                    skipped_v2.append((j_e, sd, gear))

            for lbl, sk in (("PG_A2_v1_R2", skipped_v1), ("PG_A2_v2_R2", skipped_v2)):
                re_sigs = r139.scan_slow_s_reentry_candidates(prep, ch, bars, pa_v2, tf, sym, sym, sec, tick, sk, mode="R2_BufferResetBreak")
                for rsg in re_sigs:
                    jr = int(rsg["entry_idx"])
                    if jr >= n - 1:
                        continue
                    rk_r = float(rsg["risk"])
                    if rk_r / tick + 1e-9 < 14.0:
                        continue
                    atr_r = float(ch["atr_eff"][jr])
                    sl_r = float(rsg["sl_p"])
                    if not (atr_r > 0.0 and abs(float(rsg["entry_p"]) - sl_r) <= 2.5 * atr_r):
                        continue
                    sd_r = int(rsg["side"])
                    ex_r = r128.sim_xch3_stepbe_causal(ch, jr, n - 1, sd_r, sl_r, rk_r, cost_info, tc, step_be=True)
                    rec_r = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"Single:{tf}", "side": sd_r, "entry_close_ts": int(tc[jr]), **ex_r}
                    pools[f"{lbl}|{tf}"].append(rec_r)
                    pools[f"{lbl}|15m30m"].append(rec_r)

        # -----------------------------------------------------------------
        # B. NR_P1_B3B_Youth (`>=8t & cr_d57<=0.18`) across ALL 15 symbols
        # -----------------------------------------------------------------
        for sd in (1, -1):
            wob_comb = pa_v2[(5, 10, sd)]["char1_v1"] | pa_v2[(10, 20, sd)]["char1_v1"]
            for sg in r135.scan_pool_v2(ch, tick, sd, p_sub=5, p_in=10, p_anchor=20, p_spine=35, p_slow=50, p_outer=60, min_j=125):
                if str(sg.get("branch")) != "B3B" or not bool(sg.get("youth_strict")):
                    continue
                rk = float(sg["risk"])
                cr_d57 = float(cost_info["d57_price"]) / max(rk, 1e-9)
                if float(sg["stop_ticks"]) + 1e-9 < 8.0 or cr_d57 > 0.18 + 1e-9:
                    continue
                j_e = int(sg["j"])
                if j_e >= n - 1:
                    continue
                sl_p = float(sg["sl_p"])
                ex_b = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
                ex_x = r138.sim_xch3_with_terminal_exit(ch, wob_comb, j_e, n - 1, sd, sl_p, rk, cost_info, tc, exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=True)
                rb = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"P1B3B:{tf}", "side": sd, "entry_close_ts": int(tc[j_e]), **ex_b}
                rx = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"P1B3B:{tf}", "side": sd, "entry_close_ts": int(tc[j_e]), **ex_x}

                # Group memberships: tf-specific (15m / 30m / 15m30m / 3m10m) x (LC6 / All15 / Other9)
                univs = ["All15"] + (["LC6"] if is_lc6 else ["Other9"])
                tf_buckets = [tf]
                if tf in ("15m", "30m"):
                    tf_buckets.append("15m30m")
                if tf in ("3m", "5m", "10m"):
                    tf_buckets.append("3m10m")
                for u in univs:
                    for tb in tf_buckets:
                        pools[f"NR_Base|{tb}|{u}"].append(rb)
                        pools[f"NR_X1d|{tb}|{u}"].append(rx)

        # -----------------------------------------------------------------
        # C. ZP_SubV_FirstResume (`5m, 10m, 15m, 30m`; `>=8t & cr_d57<=0.18`)
        # -----------------------------------------------------------------
        if tf in ("5m", "10m", "15m", "30m"):
            for sd in (1, -1):
                c1_510 = pa_v2[(5, 10, sd)]["char1_v1"]
                for sg in r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125):
                    rk = float(sg["risk"])
                    cr_d57 = float(cost_info["d57_price"]) / max(rk, 1e-9)
                    if float(sg["stop_ticks"]) + 1e-9 < 8.0 or cr_d57 > 0.18 + 1e-9:
                        continue
                    j_e = int(sg["j"])
                    if j_e >= n - 1:
                        continue
                    sl_p = float(sg["sl_p"])
                    ex_b = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
                    rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"SubV:{tf}", "side": sd, "entry_close_ts": int(tc[j_e]), **ex_b}
                    skip510 = bool(c1_510[j_e] or c1_510[j_e - 1])
                    univs = ["All15"] + (["LC6"] if is_lc6 else ["Other9"])
                    tf_buckets = [tf]
                    if tf in ("15m", "30m"):
                        tf_buckets.append("15m30m")
                    if tf in ("5m", "10m"):
                        tf_buckets.append("5m10m")
                    for u in univs:
                        for tb in tf_buckets:
                            pools[f"ZP_Base|{tb}|{u}"].append(rec)
                            if not skip510:
                                pools[f"ZP_Skip510|{tb}|{u}"].append(rec)

    return {"root": root, "is_lc6": is_lc6, "tf_meta": tf_meta, "pools": dict(pools)}


def _eval_pack(raw: List[Dict[str, Any]], t0: int) -> Dict[str, Any]:
    if not raw:
        return {"Full": {"n_trades": 0}, "Pre2025": {"n_trades": 0}, "Design_2025_2026": {"n_trades": 0}, "fwd_n": 0, "fwd_wr_pct": 0.0, "fwd_sum_2t_r": 0.0}
    t_min = min(t0, min(int(t["entry_close_ts"]) for t in raw))
    fn, fwr, f2r = r131._forward_sum_2t(raw)
    return {
        "Full": r131._eval_split(raw, t_min, CUTOFF_TS),
        "Pre2025": r131._eval_split(raw, t_min, SPLIT_2025_TS - 1) if t_min < SPLIT_2025_TS else {"n_trades": 0},
        "Design_2025_2026": r131._eval_split(raw, max(t_min, SPLIT_2025_TS), CUTOFF_TS),
        "fwd_n": fn,
        "fwd_wr_pct": fwr,
        "fwd_sum_2t_r": f2r,
    }


def _fmt_sp(sp: Dict[str, Any]) -> str:
    if sp.get("n_trades", 0) == 0:
        return "`0笔`"
    d57 = sp["net_d57"]
    n2t = sp["net2t"]
    return f"`{sp['n_trades']}t / {sp['span_years']:.2f}y · D57 {d57['ann_ret_pct']:+.1f}% / 2t {n2t['sum_r']:+.1f}R · DD {d57['max_dd_pct']:.1f}% · Eq15 {d57['eq15_ann_pct']:+.1f}% · PF {d57['profit_factor']:.2f}`"


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    sc = run_self_checks()
    print(f"[Run 143] Self-check PASS: {json.dumps(sc, ensure_ascii=False)}")

    cost_table = r123.load_full_cost_table()
    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    with Pool(processes=min(8, os.cpu_count() or 4, len(tasks))) as pool:
        outs = pool.map(process_symbol_worker, tasks)

    all_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    tf_ranges: Dict[str, Dict[str, Any]] = {}
    for w in outs:
        for tf, (lo_ts, hi_ts) in w["tf_meta"].items():
            cur = tf_ranges.setdefault(tf, {"min_ts": lo_ts, "max_ts": hi_ts, "n_syms": 0})
            cur["min_ts"] = min(cur["min_ts"], lo_ts)
            cur["max_ts"] = max(cur["max_ts"], hi_ts)
            cur["n_syms"] += 1
        for k, lst in w["pools"].items():
            all_pools[k].extend(lst)

    # Evaluate every pool using matched baseline start time within the same (family, tf_bucket, univ)
    eval_table: Dict[str, Any] = {}
    t0_map: Dict[str, int] = {}
    for k, raw in all_pools.items():
        if raw:
            t0_map[k] = min(int(t["entry_close_ts"]) for t in raw)
    for k in sorted(all_pools.keys()):
        parts = k.split("|")
        base_k = "|".join([parts[0].replace("_v1_R2", "_Base").replace("_v2_R2", "_Base").replace("_X1d", "_Base").replace("_Skip510", "_Base")] + parts[1:])
        bt0 = t0_map.get(base_k, t0_map.get(k, CUTOFF_TS))
        eval_table[k] = _eval_pack(all_pools[k], bt0)

    elapsed = round(time.time() - t0, 1)
    out_doc = {
        "run": "143",
        "cutoff_str": CUTOFF_STR,
        "script_sha256": script_sha,
        "elapsed_sec": elapsed,
        "self_checks": sc,
        "tf_ranges": tf_ranges,
        "eval_table": eval_table,
    }
    (RUN_DIR / "results_run143.json").write_text(json.dumps(out_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    # Build report.md cleanly from eval_table
    lines = [
        "# Run 143 报告：冻结策略 `15m/30m Pre2025` 准样本外 & 去 `LowCost6` 品种名单检验",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{CUTOFF_STR}` · **脚本 SHA256**：`{script_sha}` · **耗时**：`{elapsed}s` · **QuasiOOS Look Count**：`1`",
        f"- **因果与对称自检 (`PASS`)**：`15m` `{sc['truncation_points']}` 点截断差=`{sc['truncation_diffs']}` / 对称差=`{sc['symmetry_diffs']}`",
        "",
        "## 一、Part 1：`15m / 30m` 跨期 `Pre2025 (<2025-01-01)` 准样本外检验（零改参数）",
        "| 策略 · 周期 · 品种域 | `Full` 全历史 | `Pre2025 (<2025-01-01)` 准样本外 | `Design_2025_2026` | 前向 `11-09` (`N/2tR`) |",
        "| :--- | :--- | :--- | :--- | :---: |",
    ]
    part1_keys = [
        "PG_A2_Base|15m", "PG_A2_v1_R2|15m", "PG_A2_v2_R2|15m",
        "PG_A2_Base|30m", "PG_A2_v1_R2|30m", "PG_A2_v2_R2|30m",
        "PG_A2_Base|15m30m", "PG_A2_v1_R2|15m30m", "PG_A2_v2_R2|15m30m",
        "NR_Base|15m|LC6", "NR_X1d|15m|LC6", "NR_Base|15m|All15", "NR_X1d|15m|All15",
        "NR_Base|30m|LC6", "NR_X1d|30m|LC6", "NR_Base|30m|All15", "NR_X1d|30m|All15",
        "NR_Base|15m30m|LC6", "NR_X1d|15m30m|LC6", "NR_Base|15m30m|All15", "NR_X1d|15m30m|All15",
        "ZP_Base|15m|LC6", "ZP_Skip510|15m|LC6", "ZP_Base|15m|All15", "ZP_Skip510|15m|All15",
        "ZP_Base|30m|LC6", "ZP_Skip510|30m|LC6", "ZP_Base|30m|All15", "ZP_Skip510|30m|All15",
        "ZP_Base|15m30m|LC6", "ZP_Skip510|15m30m|LC6", "ZP_Base|15m30m|All15", "ZP_Skip510|15m30m|All15",
    ]
    for k in part1_keys:
        v = eval_table.get(k) or {"Full": {"n_trades": 0}, "Pre2025": {"n_trades": 0}, "Design_2025_2026": {"n_trades": 0}, "fwd_n": 0, "fwd_sum_2t_r": 0.0}
        lines.append(f"| `{k}` | {_fmt_sp(v['Full'])} | {_fmt_sp(v['Pre2025'])} | {_fmt_sp(v['Design_2025_2026'])} | `{v['fwd_n']} / {v['fwd_sum_2t_r']:+.2f}R` |")

    lines.extend([
        "",
        "## 二、Part 2：去掉 `LowCost6` 硬编码名单 vs 仅卡事前物理成本门槛（`>=8t & cr_d57 <= 18%`）",
        "| 策略 · 周期 · 品种域 | 笔数 | `D-57` 年化 (`均R`) | `2t` 年化 (`SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / 盈亏比 | `PF` | 前向 `11-09` (`N/2tR`) |",
        "| :--- | ---: | :---: | :---: | ---: | ---: | :---: | ---: | :---: |",
    ])
    part2_keys = [
        "NR_Base|3m10m|LC6", "NR_Base|3m10m|All15", "NR_Base|3m10m|Other9",
        "NR_X1d|3m10m|LC6", "NR_X1d|3m10m|All15", "NR_X1d|3m10m|Other9",
        "NR_Base|3m|LC6", "NR_Base|3m|All15", "NR_Base|5m|LC6", "NR_Base|5m|All15", "NR_Base|10m|LC6", "NR_Base|10m|All15",
        "ZP_Base|5m10m|LC6", "ZP_Base|5m10m|All15", "ZP_Base|5m10m|Other9",
        "ZP_Skip510|5m10m|LC6", "ZP_Skip510|5m10m|All15", "ZP_Skip510|5m10m|Other9",
        "ZP_Base|5m|LC6", "ZP_Base|5m|All15", "ZP_Base|10m|LC6", "ZP_Base|10m|All15",
    ]
    for k in part2_keys:
        v = eval_table.get(k) or {"Full": {"n_trades": 0}, "fwd_n": 0, "fwd_sum_2t_r": 0.0}
        sp = v["Full"]
        if sp.get("n_trades", 0) == 0:
            lines.append(f"| `{k}` | `0` | — | — | — | — | — | — | `0 / +0.00R` |")
        else:
            d57, n2t = sp["net_d57"], sp["net2t"]
            lines.append(
                f"| `{k}` | `{sp['n_trades']}` | **`{d57['ann_ret_pct']:+.2f}%`** (`{d57['avg_r']:+.3f}`) | "
                f"`{n2t['ann_ret_pct']:+.2f}%` (`{n2t['sum_r']:+.1f}R`) | `{d57['max_dd_pct']:.1f}%` | "
                f"**`{d57['eq15_ann_pct']:+.2f}%`** | `{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | `{d57['profit_factor']:.2f}` | "
                f"`{v['fwd_n']} / {v['fwd_sum_2t_r']:+.2f}R` |"
            )

    (RUN_DIR / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[Run 143] Completed in {elapsed}s -> {RUN_DIR / 'report.md'}")


if __name__ == "__main__":
    main()
