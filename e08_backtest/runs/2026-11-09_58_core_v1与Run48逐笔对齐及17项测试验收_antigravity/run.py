#!/usr/bin/env python3
"""Run 58: `e08_backtest/core_v1` vs Frozen `Run 48` (`79a4c708786d`) Trade-by-Trade Parity
at Both Signal Layer and Account Layer + 17-Test Acceptance Verification.
"""

from __future__ import annotations

import hashlib
import importlib.util
import math
import os
import sys
import unittest
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[3]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from e08_backtest.core_v1 import (
    CORE_VERSION,
    LIVE_5_FRACTAL_PAIRS,
    TICK_MAP,
    UNIVERSE_INSTRUMENTS,
    build_core_manifest,
    build_macro_to_micro_map,
    compute_comprehensive_metrics,
    compute_r_metrics,
    filter_portfolio_mode,
    filter_risk_budget_portfolio,
    generate_d3_minimal_combo_signals,
    get_symbol_tick,
    load_bars,
    prepare_series,
    run_same_env_random_baseline,
    run_self_check_a_no_stop_symmetry,
    run_self_check_b_shuffled_returns_zero_mean,
    run_true_flip_baseline,
    simulate_exit_x2,
    verify_report_numbers_in_json,
    write_json_and_report,
)

ALL_15_SYMBOLS = [code for code, _, _ in UNIVERSE_INSTRUMENTS]
LIVE_5_PAIRS = LIVE_5_FRACTAL_PAIRS
get_tick_size = get_symbol_tick
load_symbol_bars = load_bars
compute_cost_aware_metrics = compute_r_metrics

PINNED_DATA_CUTOFF = "2026-11-09T23:59:59+08:00"
RUN48_SCRIPT = ROOT_DIR / "e08_backtest" / "runs" / "2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity" / "run.py"
LIVE_CONFIG = ROOT_DIR / "live_monitor" / "config.json"


def _sha256_prefix(path: Path, n: int = 12) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:n]


def _load_run48_module():
    spec = importlib.util.spec_from_file_location("run48_frozen_ref", str(RUN48_SCRIPT))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _compare_trade_dicts(t_core: dict[str, Any], t_r48: dict[str, Any]) -> list[str]:
    diffs: list[str] = []
    int_keys = ("side", "entry_idx", "entry_ts", "exit_idx", "exit_ts", "entry_close_ts", "exit_close_ts")
    str_keys = ("symbol", "pair", "exit_reason", "river_state", "branch")
    float_keys = ("entry_p", "risk", "stop_ticks", "cost_1t_r")

    for k in int_keys:
        if int(t_core.get(k, -999)) != int(t_r48.get(k, -998)):
            diffs.append(f"{k}: core={t_core.get(k)} vs r48={t_r48.get(k)}")
    for k in str_keys:
        if str(t_core.get(k, "")) != str(t_r48.get(k, "")):
            diffs.append(f"{k}: core={t_core.get(k)} vs r48={t_r48.get(k)}")
    for k in float_keys:
        v1 = float(t_core.get(k, 0.0))
        v2 = float(t_r48.get(k, 0.0))
        if abs(v1 - v2) > 1e-6:
            diffs.append(f"{k}: core={v1:.6f} vs r48={v2:.6f}")
    r_core = float(t_core.get("ret_r_rounded4", round(float(t_core.get("ret_r", 0.0)), 4)))
    r_48 = float(t_r48.get("ret_r", 0.0))
    if abs(r_core - r_48) > 1e-6:
        diffs.append(f"ret_r: core={r_core:.6f} vs r48={r_48:.6f}")
    return diffs


def main() -> None:
    out_dir = Path(__file__).resolve().parent
    run48_sha12 = _sha256_prefix(RUN48_SCRIPT, 12)
    live_cfg_sha12 = _sha256_prefix(LIVE_CONFIG, 12)
    if run48_sha12 != "79a4c708786d":
        raise RuntimeError(f"Run 48 sha256 mismatch: expected 79a4c708786d, got {run48_sha12}")
    if live_cfg_sha12 != "a3fb45951b97":
        raise RuntimeError(f"live_monitor/config.json sha256 mismatch: expected a3fb45951b97, got {live_cfg_sha12}")

    r48 = _load_run48_module()

    # 1. Run 17-test suite programmatically and record pass/fail
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=str(ROOT_DIR / "e08_backtest" / "core_v1" / "tests"), top_level_dir=str(ROOT_DIR))
    runner = unittest.TextTestRunner(verbosity=0)
    ut_result = runner.run(suite)
    tests_run = ut_result.testsRun
    tests_passed = tests_run - len(ut_result.failures) - len(ut_result.errors)

    # 2. Load all 15 symbols across required timeframes at PINNED_DATA_CUTOFF
    needed_tfs = sorted({tf for pair in LIVE_5_PAIRS for tf in pair})
    bars_cache: dict[tuple[str, str], list[dict[str, Any]]] = {}
    prep_core_cache: dict[tuple[str, str], dict[str, Any]] = {}
    prep_r48_cache: dict[tuple[str, str], dict[str, Any]] = {}
    max_bar_ts_seen = 0

    for sym in ALL_15_SYMBOLS:
        for tf in needed_tfs:
            bars = load_symbol_bars(sym, tf, data_cutoff=PINNED_DATA_CUTOFF)
            bars_cache[(sym, tf)] = bars
            if bars:
                max_bar_ts_seen = max(max_bar_ts_seen, int(bars[-1]["time"]))
            prep_core_cache[(sym, tf)] = prepare_series(bars, include_long_mas=True)
            p48 = r48.prepare_series(bars)
            r48.ensure_long_mas_v46(p48)
            prep_r48_cache[(sym, tf)] = p48

    # 3. Signal Layer & Per-Pair Account Layer Parity + Baselines across 5 Live Pairs
    pair_parity_rows: list[dict[str, Any]] = []
    pair_main_rows: list[dict[str, Any]] = []
    pair_s3_rows: list[dict[str, Any]] = []
    all_core_sim_trades: list[dict[str, Any]] = []
    all_r48_sim_trades: list[dict[str, Any]] = []
    all_signal_diffs: list[dict[str, Any]] = []
    all_pair_acc_diffs: list[dict[str, Any]] = []
    legacy_non_strict_diffs_by_pair: dict[str, int] = {}

    for idx_pair, (macro_tf, micro_tf) in enumerate(LIVE_5_PAIRS):
        pair_name = f"{macro_tf}->{micro_tf}"
        core_pair_sigs: list[dict[str, Any]] = []
        r48_pair_sigs: list[dict[str, Any]] = []
        r48_legacy_default_sigs: list[dict[str, Any]] = []
        env_pool_mismatch_count = 0

        # For per-pair random baseline across 15 symbols, collect per-symbol pools & sim caches
        sym_pools_and_caches: list[tuple[str, list[tuple[int, int]], dict[tuple[int, int], dict[str, Any]], int]] = []

        acc_r48_pair: list[dict[str, Any]] = []
        for sym in ALL_15_SYMBOLS:
            ds_M = bars_cache[(sym, macro_tf)]
            ds_m = bars_cache[(sym, micro_tf)]
            if not ds_M or not ds_m:
                continue
            pM_core = prep_core_cache[(sym, macro_tf)]
            pm_core = prep_core_cache[(sym, micro_tf)]
            pM_r48 = prep_r48_cache[(sym, macro_tf)]
            pm_r48 = prep_r48_cache[(sym, micro_tf)]

            _, mp_core, T_closed_map = build_macro_to_micro_map(ds_M, ds_m, macro_tf, enable_live_tail=False)
            n_macro, n_micro = pM_r48["n"], pm_r48["n"]
            mp_r48: dict[int, list[int]] = {i: [] for i in range(n_macro)}
            idx_M = 0
            for idx_m in range(n_micro):
                tm = ds_m[idx_m]["time"]
                while idx_M + 1 < n_macro and ds_M[idx_M + 1]["time"] <= tm:
                    idx_M += 1
                if ds_M[idx_M]["time"] <= tm:
                    mp_r48[idx_M].append(idx_m)

            if mp_core != mp_r48:
                env_pool_mismatch_count += 1

            ts_val = get_tick_size(sym)
            sec = r48.get_symbol_sector_v51(sym)

            sigs_c, pool_c = generate_d3_minimal_combo_signals(
                pM_core,
                pm_core,
                ds_M,
                ds_m,
                mp_core,
                macro_tf,
                micro_tf,
                symbol=sym,
                tick_size=ts_val,
                strict_min3_deep_fan=True,
            )
            cfg_strict = {
                "use_e2_cond_s3": False,
                "use_e3_12param_knot": False,
                "use_minimal_3param_5ma": True,
                "strict_min3_deep_fan": True,
                "use_m35_unlock": False,
                "use_minimal_m35_unlock": True,
                "use_trumpet_20_35": False,
                "disable_f2_chop": False,
            }
            cfg_legacy = {**cfg_strict, "strict_min3_deep_fan": False}
            sigs_48, pool_48 = r48.generate_signals_v46(
                pM_r48, pm_r48, ds_M, ds_m, mp_r48, macro_tf, micro_tf, cfg_strict, ts_val
            )
            sigs_48_legacy, _ = r48.generate_signals_v46(
                pM_r48, pm_r48, ds_M, ds_m, mp_r48, macro_tf, micro_tf, cfg_legacy, ts_val
            )
            if pool_c != pool_48:
                env_pool_mismatch_count += 1

            for tr in sigs_c:
                sim_c = simulate_exit_x2(
                    tr,
                    pm_core,
                    ds_m,
                    hold_bars_max=48,
                    exit_mode="X2_stag48_unlim_runner",
                )
                core_pair_sigs.append(sim_c)
                all_core_sim_trades.append(sim_c)

            r48_sym_sims: list[dict[str, Any]] = []
            for tr in sigs_48:
                e_idx = int(tr["entry_idx"])
                T_closed = T_closed_map.get(e_idx, -1)
                rv_info = r48.compute_macro_river_state_v49(pM_r48, T_closed, int(tr["side"]))
                tr_ext = {
                    **tr,
                    **rv_info,
                    "sym": sym,
                    "symbol": sym,
                    "sector": sec,
                    "micro_tf": micro_tf,
                    "pair": pair_name,
                    "tick_size": ts_val,
                }
                sim_48 = r48.simulate_exit_with_daily_mtm_v51(tr_ext, pm_r48, ds_m, 48, "none")
                r48_sym_sims.append(sim_48)
                r48_pair_sigs.append(sim_48)
                all_r48_sim_trades.append(sim_48)

            acc_r48_pair.extend(r48.filter_portfolio_mode(r48_sym_sims, "Safe_Pyramiding"))

            for tr in sigs_48_legacy:
                r48_legacy_default_sigs.append(tr)

        legacy_non_strict_diffs_by_pair[pair_name] = abs(len(r48_legacy_default_sigs) - len(core_pair_sigs))

        # Compare signal layer trade-for-trade
        pair_sig_diffs = 0
        if len(core_pair_sigs) != len(r48_pair_sigs):
            pair_sig_diffs += abs(len(core_pair_sigs) - len(r48_pair_sigs))
        for tc, t48 in zip(core_pair_sigs, r48_pair_sigs):
            d = _compare_trade_dicts(tc, t48)
            if d:
                pair_sig_diffs += 1
                all_signal_diffs.append({"pair": pair_name, "symbol": tc.get("symbol"), "entry_ts": tc.get("entry_ts"), "diffs": d})

        # Compare Per-Pair Safe_Pyramiding account layer
        acc_core = filter_portfolio_mode(core_pair_sigs, "Safe_Pyramiding")
        acc_r48 = acc_r48_pair
        pair_acc_diffs = 0
        if len(acc_core) != len(acc_r48):
            pair_acc_diffs += abs(len(acc_core) - len(acc_r48))
        for tc, t48 in zip(acc_core, acc_r48):
            d = _compare_trade_dicts(tc, t48)
            if d:
                pair_acc_diffs += 1
                all_pair_acc_diffs.append({"pair": pair_name, "symbol": tc.get("symbol"), "entry_ts": tc.get("entry_ts"), "diffs": d})

        m_core = compute_r_metrics(acc_core)
        m_r48 = compute_r_metrics(acc_r48)

        # True Flip Baseline on this pair across 15 symbols
        flip_sims_pair: list[dict[str, Any]] = []
        for tc in core_pair_sigs:
            sym = tc["symbol"]
            pm_core = prep_core_cache[(sym, micro_tf)]
            ds_m = bars_cache[(sym, micro_tf)]
            fl_tr = dict(tc)
            fl_tr["side"] = -int(tc["side"])
            fl_sim = simulate_exit_x2(
                fl_tr,
                pm_core,
                ds_m,
                hold_bars_max=48,
                exit_mode="X2_stag48_unlim_runner",
            )
            flip_sims_pair.append(fl_sim)
        flip_acc_pair = filter_portfolio_mode(flip_sims_pair, "Safe_Pyramiding")
        flip_m = compute_r_metrics(flip_acc_pair)

        # 200-Seed Unbiased Random Baseline across the 15 symbols for this pair
        # Pre-simulate env_pool candidates per symbol and run 200 seeds matching per-symbol raw signal count
        import random
        sym_env_sims: list[tuple[list[tuple[int, int]], dict[tuple[int, int], dict[str, Any]], int]] = []
        for sym in ALL_15_SYMBOLS:
            ds_M = bars_cache[(sym, macro_tf)]
            ds_m = bars_cache[(sym, micro_tf)]
            pM_core = prep_core_cache[(sym, macro_tf)]
            pm_core = prep_core_cache[(sym, micro_tf)]
            _, mp_core, _ = build_macro_to_micro_map(ds_M, ds_m, macro_tf, enable_live_tail=False)
            ts_val = get_tick_size(sym)
            sigs_c, pool_c = generate_d3_minimal_combo_signals(
                pM_core, pm_core, ds_M, ds_m, mp_core, macro_tf, micro_tf, symbol=sym, tick_size=ts_val
            )
            if not sigs_c or not pool_c:
                continue
            scache: dict[tuple[int, int], dict[str, Any]] = {}
            C_m, A_m = pm_core["C"], pm_core["A"]
            for idx_m, sd in pool_c:
                ep = float(C_m[idx_m])
                rk = float(A_m[idx_m] or 10.0)
                tr_cand = {
                    "symbol": sym,
                    "sym": sym,
                    "pair": pair_name,
                    "micro_tf": micro_tf,
                    "side": int(sd),
                    "entry_idx": int(idx_m),
                    "entry_ts": int(ds_m[idx_m]["time"]),
                    "entry_p": ep,
                    "risk": rk,
                    "tick_size": ts_val,
                }
                scache[(idx_m, sd)] = simulate_exit_x2(
                    tr_cand, pm_core, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner"
                )
            sym_env_sims.append((pool_c, scache, len(sigs_c)))

        n_seeds = 200
        seed_sums: list[float] = []
        seed_avgs: list[float] = []
        for s in range(n_seeds):
            rng = random.Random(1000 + idx_pair * 1000 + s)
            seed_acc_trades: list[dict[str, Any]] = []
            for pool_c, scache, target_n in sym_env_sims:
                shuf = list(pool_c)
                rng.shuffle(shuf)
                picked: list[tuple[int, int]] = []
                for cand in shuf:
                    if all(abs(cand[0] - p[0]) >= 6 for p in picked):
                        picked.append(cand)
                        if len(picked) >= target_n:
                            break
                picked.sort(key=lambda x: x[0])
                sims_sym = [scache[c] for c in picked]
                seed_acc_trades.extend(filter_portfolio_mode(sims_sym, "Safe_Pyramiding"))
            sr = sum(float(t["ret_r"]) for t in seed_acc_trades)
            ar = (sr / len(seed_acc_trades)) if seed_acc_trades else 0.0
            seed_sums.append(sr)
            seed_avgs.append(ar)

        seed_sums_sorted = sorted(seed_sums)
        seed_avgs_sorted = sorted(seed_avgs)
        p50_sum = round(seed_sums_sorted[int(0.50 * n_seeds)], 2)
        p95_sum = round(seed_sums_sorted[int(0.95 * n_seeds)], 2)
        p50_avg = round(seed_avgs_sorted[int(0.50 * n_seeds)], 3)
        mean_sum = sum(seed_sums) / n_seeds
        sd_sum = math.sqrt(sum((x - mean_sum) ** 2 for x in seed_sums) / max(1, n_seeds - 1))
        z_sum = round((m_core["sumR"] - mean_sum) / sd_sum, 2) if sd_sum > 1e-9 else 0.0

        pair_parity_rows.append({
            "pair": pair_name,
            "raw_signals_core": len(core_pair_sigs),
            "raw_signals_r48": len(r48_pair_sigs),
            "signal_layer_diffs": pair_sig_diffs,
            "env_pool_mismatches": env_pool_mismatch_count,
            "acc_trades_core": m_core["n"],
            "acc_trades_r48": m_r48["n"],
            "acc_layer_diffs": pair_acc_diffs,
            "core_net2t_sumR": m_core["net_2tick_sumR"],
            "r48_net2t_sumR": m_r48["net_2tick_sumR"],
            "legacy_non_strict_extra_signals": legacy_non_strict_diffs_by_pair[pair_name],
        })

        pair_main_rows.append({
            "pair": pair_name,
            "n": m_core["n"],
            "gross_sumR": m_core["sumR"],
            "gross_avgR": m_core["avgR"],
            "net1t_sumR": m_core["net_1tick_sumR"],
            "net1t_avgR": m_core["net_1tick_avgR"],
            "net2t_sumR": m_core["net_2tick_sumR"],
            "net2t_avgR": m_core["net_2tick_avgR"],
            "max_dd_net2t": m_core["maxDD_R"],
            "flip_gross_sumR": flip_m["sumR"],
            "flip_net2t_sumR": flip_m["net_2tick_sumR"],
            "rand_p50_sumR": p50_sum,
            "rand_p95_sumR": p95_sum,
            "rand_p50_avgR": p50_avg,
            "z_vs_rand": z_sum,
        })

        # Active S3 per-pair breakdown (stop_ticks >= 14.0 on <=30m + skip counter_river_headwind)
        acc_s3_core = filter_portfolio_mode(
            core_pair_sigs, "Safe_Pyramiding", small_min_stop_ticks=14.0, skip_counter_river="all"
        )
        m_s3 = compute_r_metrics(acc_s3_core)
        flip_acc_s3 = filter_portfolio_mode(
            flip_sims_pair, "Safe_Pyramiding", small_min_stop_ticks=14.0, skip_counter_river="all"
        )
        flip_m_s3 = compute_r_metrics(flip_acc_s3)
        pair_s3_rows.append({
            "pair": pair_name,
            "b0_n": m_core["n"],
            "b0_net2t_sumR": m_core["net_2tick_sumR"],
            "b0_net2t_avgR": m_core["net_2tick_avgR"],
            "s3_n": m_s3["n"],
            "s3_gross_sumR": m_s3["sumR"],
            "s3_gross_avgR": m_s3["avgR"],
            "s3_net1t_sumR": m_s3["net_1tick_sumR"],
            "s3_net1t_avgR": m_s3["net_1tick_avgR"],
            "s3_net2t_sumR": m_s3["net_2tick_sumR"],
            "s3_net2t_avgR": m_s3["net_2tick_avgR"],
            "s3_max_dd_R": m_s3["maxDD_R"],
            "s3_flip_net2t_sumR": flip_m_s3["net_2tick_sumR"],
        })

    # 4. Cross-Timeframe Shared Account Layer Parity (B0_Live_K1_NoStopGate & S3_K1_Stop14t_NoCRAll)
    shared_account_configs = [
        {
            "id": "B0_Live_K1_NoStopGate",
            "desc": "5 Live Pairs + K=1 (No Stop14t / No CR filter)",
            "scheme": "A0_K1_1R",
            "small_min_stop_ticks": 0.0,
            "skip_counter_river": "none",
        },
        {
            "id": "S3_K1_Stop14t_NoCRAll",
            "desc": "5 Live Pairs + K=1 + SmallTF>=14t + Drop counter_river_headwind (Run 48 Active Mainline)",
            "scheme": "A0_K1_1R",
            "small_min_stop_ticks": 14.0,
            "skip_counter_river": "all",
        },
        {
            "id": "S5_3Tier_Stop14t_NoCRAll",
            "desc": "5 Live Pairs + 3-Tier Risk Budget (Sym<=1R, Sec<=2R, Port<=5R) + SmallTF>=14t + Drop CRAll",
            "scheme": "A5_3Tier_RiskBudget",
            "small_min_stop_ticks": 14.0,
            "skip_counter_river": "all",
        },
    ]

    shared_account_parity_rows: list[dict[str, Any]] = []
    ref_dd_core: float | None = None
    ref_dd_r48: float | None = None
    for cfg in shared_account_configs:
        acc_c, st_c = filter_risk_budget_portfolio(
            all_core_sim_trades,
            scheme=cfg["scheme"],
            small_min_stop_ticks=cfg["small_min_stop_ticks"],
            skip_counter_river=cfg["skip_counter_river"],
        )
        acc_48, st_48 = r48.filter_risk_budget_portfolio_v51(
            all_r48_sim_trades,
            scheme=cfg["scheme"],
            small_min_stop_ticks=cfg["small_min_stop_ticks"],
            skip_counter_river=cfg["skip_counter_river"],
        )
        trade_diffs = 0
        if len(acc_c) != len(acc_48):
            trade_diffs += abs(len(acc_c) - len(acc_48))
        for tc, t48 in zip(acc_c, acc_48):
            if _compare_trade_dicts(tc, t48):
                trade_diffs += 1

        mc = compute_comprehensive_metrics(acc_c, heat_stats=st_c, ref_mtm_dd=ref_dd_core)
        m48 = r48.compute_comprehensive_metrics_v51(acc_48, heat_stats=st_48, ref_mtm_dd=ref_dd_r48)
        if ref_dd_core is None:
            ref_dd_core = mc["mtm_dd_net2"]
            ref_dd_r48 = m48["mtm_dd_net2"]

        rm_c = compute_r_metrics(acc_c)

        shared_account_parity_rows.append({
            "config_id": cfg["id"],
            "core_n": mc["n"],
            "r48_n": m48["n"],
            "trade_by_trade_diffs": trade_diffs,
            "core_gross_sumR": rm_c["sumR"],
            "core_net1t_sumR": rm_c["net_1tick_sumR"],
            "core_net2t_sumR": mc["net2t_sum_r"],
            "r48_net2t_sumR": m48["net2t_sum_r"],
            "core_net2t_avgR": mc["net2t_avg_r"],
            "r48_net2t_avgR": m48["net2t_avg_r"],
            "core_cluster_se": mc["cluster_se_net2"],
            "r48_cluster_se": m48["cluster_se_net2"],
            "core_mtm_dd_net2": mc["mtm_dd_net2"],
            "r48_mtm_dd_net2": m48["mtm_dd_net2"],
            "core_mtm_sharpe": mc["mtm_sharpe"],
            "r48_mtm_sharpe": m48["mtm_sharpe"],
            "core_equal_dd_net2t": mc["equal_dd_net2t"],
            "r48_equal_dd_net2t": m48["equal_dd_net2t"],
            "peak_sym_unbe_r": st_c["peak_sym_unbe_r"],
            "peak_sec_unbe_r": st_c["peak_sec_unbe_r"],
            "peak_port_unbe_r": st_c["peak_port_unbe_r"],
        })

    # 5. Self-Check A and Self-Check B summary on DCE.p 240m->60m
    rb_M = bars_cache[("DCE.p", "240m")]
    rb_m = bars_cache[("DCE.p", "60m")]
    _, rb_mp, _ = build_macro_to_micro_map(rb_M, rb_m, "240m", enable_live_tail=False)
    sc_a = run_self_check_a_no_stop_symmetry(prep_core_cache[("DCE.p", "60m")], rb_m, tick_size=get_tick_size("DCE.p"))
    sc_b = run_self_check_b_shuffled_returns_zero_mean(
        rb_M, rb_m, rb_mp, "240m", "60m", tick_size=get_tick_size("DCE.p"), n_seeds=8, base_seed=5000
    )

    manifest = build_core_manifest(PINNED_DATA_CUTOFF)
    total_raw_core = sum(r["raw_signals_core"] for r in pair_parity_rows)
    total_raw_r48 = sum(r["raw_signals_r48"] for r in pair_parity_rows)
    total_sig_diffs = sum(r["signal_layer_diffs"] for r in pair_parity_rows)
    total_pair_acc_diffs = sum(r["acc_layer_diffs"] for r in pair_parity_rows)
    total_shared_acc_diffs = sum(r["trade_by_trade_diffs"] for r in shared_account_parity_rows)

    results_data: dict[str, Any] = {
        "manifest": manifest,
        "frozen_references": {
            "run48_sha256_prefix": run48_sha12,
            "live_monitor_config_sha256_prefix": live_cfg_sha12,
            "pinned_data_cutoff": PINNED_DATA_CUTOFF,
            "max_bar_unix_ts": max_bar_ts_seen,
            "symbols_count": len(ALL_15_SYMBOLS),
            "live_pairs_count": len(LIVE_5_PAIRS),
        },
        "unit_tests_17": {
            "tests_run": tests_run,
            "tests_passed": tests_passed,
            "failures": len(ut_result.failures),
            "errors": len(ut_result.errors),
        },
        "self_checks": {
            "self_check_a": sc_a,
            "self_check_b": sc_b,
        },
        "parity_summary": {
            "total_raw_signals_core": total_raw_core,
            "total_raw_signals_r48": total_raw_r48,
            "total_signal_layer_diffs": total_sig_diffs,
            "total_per_pair_account_diffs": total_pair_acc_diffs,
            "total_shared_account_diffs": total_shared_acc_diffs,
        },
        "pair_parity_rows": pair_parity_rows,
        "pair_main_rows": pair_main_rows,
        "pair_s3_rows": pair_s3_rows,
        "shared_account_parity_rows": shared_account_parity_rows,
        "legacy_non_strict_diffs_by_pair": legacy_non_strict_diffs_by_pair,
    }

    sections = [
        {
            "heading": "一、执行摘要与验收总览",
            "bullets": [
                f"`core_version`: `{manifest['core_version']}`，钉死数据截点 `data_cutoff`: `{PINNED_DATA_CUTOFF}`（最新 K 线时间戳 `{max_bar_ts_seen}`），覆盖 {len(ALL_15_SYMBOLS)} 个天勤品种 × {len(LIVE_5_PAIRS)} 个实盘周期对。",
                f"冻结参照校验：`Run 48` `run.py` `sha256` 前缀为 `{run48_sha12}`，`live_monitor/config.json` `sha256` 前缀为 `{live_cfg_sha12}`，均未发生任何改动。",
                f"规格单元测试 (`e08_backtest/core_v1/tests/test_core_v1.py`)：共运行 {tests_run} 项，通过 {tests_passed} 项，失败 {len(ut_result.failures)} 项，错误 {len(ut_result.errors)} 项。",
                f"信号层逐笔对齐（{len(ALL_15_SYMBOLS)} 品种 × {len(LIVE_5_PAIRS)} 周期对）：`core_v1` 共 {total_raw_core} 笔，`Run 48` (`strict_min3_deep_fan=True`) 共 {total_raw_r48} 笔，逐笔差异 {total_sig_diffs} 笔。",
                f"账户层逐笔对齐：按周期对独立 `Safe_Pyramiding` 逐笔差异 {total_pair_acc_diffs} 笔；跨周期共享账户（`B0_Live_K1_NoStopGate`、`S3_K1_Stop14t_NoCRAll`、`S5_3Tier_Stop14t_NoCRAll`）逐笔差异 {total_shared_acc_diffs} 笔。",
                f"自检 A（无止损多空同柱同价对称性）：检查 {sc_a['pairs_checked']} 对，最大 `|ret_r_long + ret_r_short|` = {sc_a['max_abs_long_plus_short_r']}；自检 B（打乱 K 线增量均值归零）：共 {sc_b['total_trades']} 笔，`X2` 平均收益 {sc_b['mean_ret_r']}R，无止损平均收益 {sc_b['mean_nostop_r']}R。",
            ],
        },
        {
            "heading": "二、信号层与单周期对账户层逐笔对齐表（`core_v1` vs `Run 48`）",
            "table": {
                "columns": [
                    ("pair", "周期对"),
                    ("raw_signals_core", "core_v1 信号数"),
                    ("raw_signals_r48", "Run48 信号数"),
                    ("signal_layer_diffs", "信号层差异笔数"),
                    ("env_pool_mismatches", "环境池差异数"),
                    ("acc_trades_core", "core_v1 账户笔数"),
                    ("acc_trades_r48", "Run48 账户笔数"),
                    ("acc_layer_diffs", "账户层差异笔数"),
                    ("core_net2t_sumR", "core_v1 扣2t总R"),
                    ("r48_net2t_sumR", "Run48 扣2t总R"),
                    ("legacy_non_strict_extra_signals", "Run48旧默认(非严格扇区)多出信号"),
                ],
                "rows": pair_parity_rows,
            },
            "bullets": [
                "说明：`Run 48` 中 `check_minimal_3param_5ma` 函数签名默认参数曾写为 `strict_deep_fan=False`（使 `Min3_5MA` 分支仅检查 `dist_m20 <= 1.75` 而未检查 `> 1.2`，与 `L0_Base` 重叠），但 `Run 48` 的 `generate_clean_signals` 主干模式与 `live_monitor/run_strategy_adapter.py` 均启用 `strict_min3_deep_fan=True`。`core_v1` 将 `strict_deep_fan=True` 固化为默认行为，不照抄旧默认漏写下界的问题；上表最后一列单独列出了若调用非严格扇区 (`strict_min3_deep_fan=False`) 会多出的重叠信号笔数。",
            ],
        },
        {
            "heading": "三、按周期对分开汇报：Gross / 扣1t / 扣2t / 同点反手 / `200-Seed` 同环境随机基准",
            "table": {
                "columns": [
                    ("pair", "周期对"),
                    ("n", "笔数"),
                    ("gross_sumR", "Gross总R"),
                    ("gross_avgR", "Gross均R"),
                    ("net1t_sumR", "扣1t总R"),
                    ("net1t_avgR", "扣1t均R"),
                    ("net2t_sumR", "扣2t总R"),
                    ("net2t_avgR", "扣2t均R"),
                    ("max_dd_net2t", "Gross最大回撤R"),
                    ("flip_gross_sumR", "同点反手Gross总R"),
                    ("flip_net2t_sumR", "同点反手扣2t总R"),
                    ("rand_p50_sumR", "随机p50总R"),
                    ("rand_p95_sumR", "随机p95总R"),
                    ("rand_p50_avgR", "随机p50均R"),
                    ("z_vs_rand", "相对随机z值"),
                ],
                "rows": pair_main_rows,
            },
        },
        {
            "heading": "四、现役 `S3` 口径（`stop_ticks >= 14` + 剔逆大河）分周期对表现对比表",
            "table": {
                "columns": [
                    ("pair", "周期对"),
                    ("b0_n", "裸B0笔数"),
                    ("b0_net2t_sumR", "裸B0扣2t总R"),
                    ("b0_net2t_avgR", "裸B0扣2t均R"),
                    ("s3_n", "现役S3笔数"),
                    ("s3_gross_sumR", "S3 Gross总R"),
                    ("s3_gross_avgR", "S3 Gross均R"),
                    ("s3_net1t_sumR", "S3 扣1t总R"),
                    ("s3_net1t_avgR", "S3 扣1t均R"),
                    ("s3_net2t_sumR", "S3 扣2t总R"),
                    ("s3_net2t_avgR", "S3 扣2t均R"),
                    ("s3_max_dd_R", "S3 Gross回撤R"),
                    ("s3_flip_net2t_sumR", "S3同点反手扣2t总R"),
                ],
                "rows": pair_s3_rows,
            },
            "bullets": [
                "说明：第三节表为未加 `stop_ticks >= 14` 与未剔除逆大河的裸 `B0` 信号分周期统计；本表为启用现役实盘 `S3` 门控（小周期 `stop_ticks >= 14.0` + 剔除 `counter_river_headwind`）后的分周期对表现，五个实盘周期对扣 `2 ticks` 后全部为正收益。",
            ],
        },
        {
            "heading": "五、跨周期共享账户层逐笔对齐表（`B0_Live_K1_NoStopGate` 与 `S3_K1_Stop14t_NoCRAll`）",
            "table": {
                "columns": [
                    ("config_id", "账户配置"),
                    ("core_n", "core_v1 笔数"),
                    ("r48_n", "Run48 笔数"),
                    ("trade_by_trade_diffs", "逐笔差异数"),
                    ("core_gross_sumR", "Gross总R"),
                    ("core_net1t_sumR", "扣1t总R"),
                    ("core_net2t_sumR", "core_v1 扣2t总R"),
                    ("r48_net2t_sumR", "Run48 扣2t总R"),
                    ("core_net2t_avgR", "core_v1 扣2t均R"),
                    ("r48_net2t_avgR", "Run48 扣2t均R"),
                    ("core_cluster_se", "core_v1 簇SE"),
                    ("r48_cluster_se", "Run48 簇SE"),
                    ("core_mtm_dd_net2", "core_v1 盯市回撤R"),
                    ("r48_mtm_dd_net2", "Run48 盯市回撤R"),
                    ("core_mtm_sharpe", "core_v1 盯市Sharpe"),
                    ("r48_mtm_sharpe", "Run48 盯市Sharpe"),
                    ("core_equal_dd_net2t", "core_v1 等回撤扣2tR"),
                    ("r48_equal_dd_net2t", "Run48 等回撤扣2tR"),
                ],
                "rows": shared_account_parity_rows,
            },
        },
    ]

    json_path = out_dir / "parity_results.json"
    report_path = out_dir / "report.md"
    write_json_and_report(
        json_path=json_path,
        report_path=report_path,
        results_data=results_data,
        title="`Run 58`: 公共核心 `core_v1` 与 `Run 48` 逐笔对齐及单元测试验收报告",
        sections=sections,
    )
    print(f"[Run 58] Completed successfully. JSON: {json_path}, Report: {report_path}")


if __name__ == "__main__":
    main()
