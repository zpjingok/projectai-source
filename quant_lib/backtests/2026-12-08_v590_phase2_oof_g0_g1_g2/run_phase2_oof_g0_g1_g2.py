#!/usr/bin/env python3
"""v5.9.0 Phase 2 Pure-OOF (2020-2024) G0 vs G1 vs G2 Index & Specific-Contract Validation + Freeze.

HARD VAULT LOCKS:
- `DATA_CUTOFF = "2024-12-31 23:59:59"` (`close_ts <= 1735689600 == DESIGN_2025_START_TS`).
- ZERO contact with `>= 2025-01-01` (`OOT_2025` & `Vault_2026` 100% untouched; 0 cartridge burn).
- Phase 1 entry base locked strictly to `step_a_120m_clean_15_075_hgb_manifest.json` (`eb538654...`),
  reading ONLY its 5 annual expanding `oof_fold_windows` (`2020..2024` pure-OOF entry stream) —
  NEVER using full `2016-2024` refit weights on `2016-2024`!
- Single-process serial execution with lazy per-symbol `5m` sub-bar loading (< 500 MB peak RSS).
"""
from __future__ import annotations

import datetime as dt
import json
import resource
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from e08_backtest.core_v1.timeline import TF_SECONDS

from quant_lib.self_learner import __version__
from quant_lib.self_learner.archive_audit import run_contract_execution_audit
from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    DataBoundaryViolation,
    build_annual_walk_forward_folds,
    build_fold_masks,
    compute_decision_cost_1t_sigma,
    load_cost_specs,
    load_tq_archive_series,
)
from quant_lib.self_learner.exit_learner import (
    FrozenPhase2Bundle,
    NoOpStopRatchet,
    ParametricStopRatchet,
    PrecomputedEntryEpisode,
    build_precomputed_entry_episode,
    evaluate_policy_on_episodes,
    load_verified_frozen_phase2_bundle,
    run_nested_expanding_oof_exit_learning,
    save_frozen_phase2_bundle,
    simulate_dynamic_ratchet_trade,
)
from quant_lib.self_learner.features import compute_feature_frame
from quant_lib.self_learner.labels import MAX_HORIZON, compute_barrier_outcomes, select_first_trigger_mask
from quant_lib.self_learner.models import apply_symmetric_double_gate
from quant_lib.self_learner.pipeline import _build_decision_elig_mask, load_verified_frozen_bundle
from quant_lib.self_learner.portfolio_sim import (
    CONSTRAINED_PORTFOLIO_RISK_CONFIG,
    UNCONSTRAINED_G0_RISK_CONFIG,
    compare_portfolio_arms,
    compute_paired_right_tail_retention,
    extract_trading_calendar_days,
    run_portfolio_simulation,
)

DATA_CUTOFF = "2024-12-31 23:59:59"
ARCHIVE_DIR = REPO_ROOT / "market-data" / "tq-pro-archive"
W2_STEP_A_DIR = (
    REPO_ROOT
    / "quant_lib"
    / "backtests"
    / "2026-12-07_v586_wave2_and_recal"
    / "domestic"
    / "core28"
    / "step_a_main"
    / "120m"
    / "clean_15_075"
)
PHASE1_MANIFEST = W2_STEP_A_DIR / "step_a_120m_clean_15_075_hgb_manifest.json"
PHASE1_REPORT = W2_STEP_A_DIR / "step_a_120m_clean_15_075_hgb_report.json"
OUT_DIR = REPO_ROOT / "quant_lib" / "backtests" / "2026-12-08_v590_phase2_oof_g0_g1_g2"


def _peak_rss_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024), 2)


def main() -> int:
    t0_all = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print(f"[1/5] Loading & cryptographically verifying Phase 1 frozen bundle (v{__version__})...", flush=True)
    bundle, msha = load_verified_frozen_bundle(PHASE1_MANIFEST)
    p1_raw_manifest = json.loads(PHASE1_MANIFEST.read_text(encoding="utf-8"))
    bsha = str(p1_raw_manifest["manifest"]["bundle_sha256"])
    assert msha == "eb5386544066a97a4c4b8cdf0a7a1bf744a0a811204c2fcb39b68f0fc0ccf72e", f"Unexpected manifest SHA: {msha}"
    assert bsha == "fc7983437aea2cc2b9b0a621afb1d2b80f2c282c0b42c6b9bca58fbfd2f02b80", f"Unexpected bundle SHA: {bsha}"
    assert int(bundle.max_train_close_ts) < DESIGN_2025_START_TS
    assert bundle.oof_fold_windows is not None and len(bundle.oof_fold_windows) == 5

    folds = build_annual_walk_forward_folds(2016, 2024, first_val_year=2020, is_shanghai_wall_clock=True)
    fold_by_year = {int(fw["val_year"]): fw for fw in bundle.oof_fold_windows}
    for vy, fw in fold_by_year.items():
        fb = fw["bundle"]
        assert int(fb.max_train_close_ts) < int(fw["val_start_ts"]) < DESIGN_2025_START_TS, f"Fold {vy} boundary leak!"

    print("[2/5] Extracting exact 2020-2024 Pure-OOF entry episodes & auditing bit-for-bit parity vs Step A report...", flush=True)
    cost_specs = load_cost_specs()
    eval_h = int(bundle.eval_horizon)
    cl_win_sec = max(int(TF_SECONDS[bundle.timeframe]) * 4, 3600)

    episodes: list[PrecomputedEntryEpisode] = []
    close_ts_for_calendar: list[np.ndarray] = []

    for code in sorted(bundle.codes):
        ser = load_tq_archive_series(
            ARCHIVE_DIR,
            code,
            bundle.timeframe,
            source="auto",
            allow_2026=False,
            data_cutoff=DATA_CUTOFF,
            cost_specs=cost_specs,
            train_start_year=2016,
            eval_end_year=2024,
            allow_pre2025_train=True,
        )
        if int(ser.close_ts[-1]) > DESIGN_2025_START_TS:
            raise DataBoundaryViolation(f"{code} leaked past 2024 cutoff: {int(ser.close_ts[-1])}")
        close_ts_for_calendar.append(ser.close_ts.copy())

        sub = load_tq_archive_series(
            ARCHIVE_DIR,
            code,
            "5m",
            source="raw_tq",
            allow_2026=False,
            data_cutoff=DATA_CUTOFF,
            cost_specs=cost_specs,
            train_start_year=2016,
            eval_end_year=2024,
            allow_pre2025_train=True,
        )
        if int(sub.close_ts[-1]) > DESIGN_2025_START_TS:
            raise DataBoundaryViolation(f"{code} 5m leaked past 2024 cutoff: {int(sub.close_ts[-1])}")

        ff = compute_feature_frame(ser, include_families=bundle.include_families)
        lo = compute_barrier_outcomes(
            ser,
            ff.robust_vol_log,
            direction=1,
            barrier=bundle.barrier,
            max_horizon=MAX_HORIZON,
            horizons=bundle.horizons,
            entry_mode=bundle.entry_mode,
            sub_series=sub,
        )
        so = compute_barrier_outcomes(
            ser,
            ff.robust_vol_log,
            direction=-1,
            barrier=bundle.barrier,
            max_horizon=MAX_HORIZON,
            horizons=bundle.horizons,
            entry_mode=bundle.entry_mode,
            sub_series=sub,
        )
        dec_elig = _build_decision_elig_mask(ser, ff, entry_mode=bundle.entry_mode)
        out_end = np.maximum(ser.close_ts, np.maximum(lo.outcome_end_ts, so.outcome_end_ts))
        c1_all = compute_decision_cost_1t_sigma(ser, ff.robust_vol_log, slippage_ticks=1.0)

        oof_raw_sig = np.zeros(ser.n, dtype=np.int8)
        oof_edge = np.zeros(ser.n, dtype=np.float64)
        oof_val_year = np.zeros(ser.n, dtype=np.int32)
        oof_elig_union = np.zeros(ser.n, dtype=bool)

        for fold in folds:
            _, vm = build_fold_masks(ser.close_ts, out_end, fold)
            va_m = vm & dec_elig
            if not bool(np.any(va_m)):
                continue
            oof_elig_union |= va_m
            vy = dt.datetime.fromtimestamp(int(fold.val_start_ts), tz=dt.timezone.utc).year
            fb = fold_by_year[vy]["bundle"]
            idx_v = np.where(va_m)[0]
            X_v = fb.preprocessor.transform(ff.values[idx_v])
            X_v_ref = X_v * fb.preprocessor.keep_parity.astype(np.float64)
            gl, _, gs, _ = fb.track_a_model.predict_mirrored_net_edge(
                X_v,
                X_v_ref,
                horizon=eval_h,
                tp_mult=fb.barrier.tp_mult,
                sl_mult=fb.barrier.sl_mult,
                cost_long=c1_all[idx_v],
                cost_short=c1_all[idx_v],
            )
            dec = apply_symmetric_double_gate(gl, gs, tau_abs=fb.tau_abs_a, tau_diff=fb.tau_diff_a)
            oof_raw_sig[idx_v] = dec.signal
            oof_edge[idx_v] = np.abs(gl - gs)
            oof_val_year[idx_v] = vy

        # Match build_candidate_scorecard first-trigger logic strictly inside `oof_elig_union`
        raw_in_elig = np.where(oof_elig_union, oof_raw_sig, 0).astype(np.int8)
        exec_sig = np.zeros(ser.n, dtype=np.int8)
        exec_sig[(raw_in_elig == 1) & lo.order_filled & lo.fillable_by_h[eval_h]] = 1
        exec_sig[(raw_in_elig == -1) & so.order_filled & so.fillable_by_h[eval_h]] = -1
        hb = np.where(exec_sig == 1, lo.hold_bars_by_h[eval_h], so.hold_bars_by_h[eval_h])
        ft_mask = select_first_trigger_mask(exec_sig, hb)

        for i_bar in np.where(ft_mask)[0].tolist():
            d_val = int(exec_sig[i_bar])
            tbl = lo if d_val == 1 else so
            if not bool(tbl.outcome_matured_by_h[eval_h][i_bar]):
                continue
            ep_obj = build_precomputed_entry_episode(
                ser,
                i_bar,
                d_val,
                float(ff.robust_vol_log[i_bar]),
                barrier=bundle.barrier,
                eval_horizon=eval_h,
                entry_mode=bundle.entry_mode,
                sub_series=sub,
                fold_val_year=int(oof_val_year[i_bar]),
                entry_edge_score=float(oof_edge[i_bar]),
            )
            # Immediate bit-for-bit parity check against `labels.py`!
            r1_lbl = float(tbl.net_ret_1t_by_h[eval_h][i_bar])
            r2_lbl = float(tbl.net_ret_2t_by_h[eval_h][i_bar])
            if abs(ep_obj.baseline_sim.net_1t_sigma - r1_lbl) > 1e-11 or abs(ep_obj.baseline_sim.net_2t_sigma - r2_lbl) > 1e-11:
                raise AssertionError(
                    f"Bit-for-bit parity mismatch on {code} bar {i_bar}: "
                    f"sim=({ep_obj.baseline_sim.net_1t_sigma}, {ep_obj.baseline_sim.net_2t_sigma}) vs labels=({r1_lbl}, {r2_lbl})"
                )
            episodes.append(ep_obj)

        del sub, ff, lo, so, ser

    # Verify exact count & values against Wave 2 `step_a_120m_clean_15_075_hgb_report.json`
    p1_rep = json.loads(PHASE1_REPORT.read_text(encoding="utf-8"))
    ref_events = [
        e for e in p1_rep["candidate_scorecard"]["event_audit_digest"] if e.get("status") == "matured_filled"
    ]
    assert len(episodes) == len(ref_events), f"Pure-OOF trade count mismatch: {len(episodes)} vs {len(ref_events)}"
    ep_map = {(e.symbol, e.decision_close_ts, e.direction): e.baseline_sim for e in episodes}
    max_diff_1t = 0.0
    max_diff_2t = 0.0
    for re_ev in ref_events:
        k_ev = (str(re_ev["symbol"]), int(re_ev["decision_close_ts"]), int(re_ev["direction"]))
        assert k_ev in ep_map, f"Missing pure-OOF event {k_ev}"
        max_diff_1t = max(max_diff_1t, abs(ep_map[k_ev].net_1t_sigma - float(re_ev["net_1t_sigma"])))
        max_diff_2t = max(max_diff_2t, abs(ep_map[k_ev].net_2t_sigma - float(re_ev["net_2t_sigma"])))
    assert max_diff_1t < 1e-12 and max_diff_2t < 1e-12
    print(
        f"  -> Reconciled {len(episodes)}/{len(ref_events)} Pure-OOF episodes with max_abs_diff=({max_diff_1t:.2e}, {max_diff_2t:.2e})! RSS={_peak_rss_mb()}MB",
        flush=True,
    )

    cal_days_20_24 = extract_trading_calendar_days(
        close_ts_for_calendar, start_date="2020-01-01", end_date="2024-12-31"
    )
    cal_days_21_24 = [d for d in cal_days_20_24 if d >= "2021-01-01"]

    print("[3/5] Running Nested Expanding Pure-OOF Exit Learning (Parametric vs Logistic Hazard) & Index G0/G1/G2...", flush=True)
    nested = run_nested_expanding_oof_exit_learning(episodes, bundle.oof_fold_windows, min_right_tail_retention=0.85)

    # Full 2020-2024 Pure-OOF Index Portfolio Simulations
    g0_idx = run_portfolio_simulation(
        nested["baseline_sims"],
        config=UNCONSTRAINED_G0_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g1_idx = run_portfolio_simulation(
        nested["baseline_sims"],
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2_param_idx = run_portfolio_simulation(
        nested["parametric_oof_sims"],
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2_haz_idx = run_portfolio_simulation(
        nested["hazard_oof_sims"],
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    # Pure-Exit unconstrained controls (isolating exit ratchet effect without concurrency caps)
    g0_param_uncon = run_portfolio_simulation(
        nested["parametric_oof_sims"],
        config=UNCONSTRAINED_G0_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g0_haz_uncon = run_portfolio_simulation(
        nested["hazard_oof_sims"],
        config=UNCONSTRAINED_G0_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )

    # Strict Post-Burn-In Learned Nested-OOF Window (2021-2024, Folds 2..5 only)
    g1_idx_21_24 = run_portfolio_simulation(
        nested["baseline_sims"],
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_21_24,
        eval_start_date="2021-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2_param_idx_21_24 = run_portfolio_simulation(
        nested["parametric_oof_sims"],
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_21_24,
        eval_start_date="2021-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2_haz_idx_21_24 = run_portfolio_simulation(
        nested["hazard_oof_sims"],
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_21_24,
        eval_start_date="2021-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )

    # Deterministic selection rule between Parametric & Logistic Hazard on strictly learned 2021-2024 Nested-OOF:
    # Constitution Research Loop Rule 3 ("复杂版本必须胜过简单对照"): choose higher 2021-2024 Calmar/MAR provided
    # Top 10% right-tail profit retention >= 85% and MaxDD <= G0 MaxDD, requiring Logistic Hazard to beat
    # simpler 5-param Parametric by >2% relative Calmar to justify extra complexity.
    wide_ref_sims = [ep.extended_sim_20b for ep in episodes if ep.extended_sim_20b is not None]
    rt_audit_param_idx = compute_paired_right_tail_retention(
        nested["baseline_sims"], nested["parametric_oof_sims"], reference_wide_sims=wide_ref_sims
    )
    rt_audit_haz_idx = compute_paired_right_tail_retention(
        nested["baseline_sims"], nested["hazard_oof_sims"], reference_wide_sims=wide_ref_sims
    )
    cal_p = g2_param_idx_21_24["account_metrics_7"]["calmar_mar"] or 0.0
    cal_h = g2_haz_idx_21_24["account_metrics_7"]["calmar_mar"] or 0.0
    rt_p = float(rt_audit_param_idx["top10pct_realized_net_1t_r_retention"])
    rt_h = float(rt_audit_haz_idx["top10pct_realized_net_1t_r_retention"])
    dd_ok_h = g2_haz_idx["account_metrics_7"]["max_dd_pct"] < g0_idx["account_metrics_7"]["max_dd_pct"]
    if (rt_h >= 0.85) and dd_ok_h and (cal_h > cal_p * 1.02):
        selected_family = "hazard_logistic"
        g2_primary_idx = g2_haz_idx
        rt_audit_selected_idx = rt_audit_haz_idx
        selected_policy_by_year = nested["hazard_policy_by_year"]
        selected_full_policy = nested["full_2020_2024_hazard_policy"]
    else:
        selected_family = "parametric"
        g2_primary_idx = g2_param_idx
        rt_audit_selected_idx = rt_audit_param_idx
        selected_policy_by_year = nested["parametric_policy_by_year"]
        selected_full_policy = nested["full_2020_2024_parametric_policy"]

    # Next-bar open (`next_open`) execution sensitivity audit across G0, G1, G2_parametric, G2_hazard (Step 4 Gate 4 >= 85%)
    def _replay_nested_next_open(pol_by_year: dict[int, Any] | None, fixed_pol: Any | None = None) -> list[Any]:
        out_n = []
        for ep in episodes:
            if ep.entry_idx + 1 >= ep.series.n:
                continue
            pol_use = pol_by_year[int(ep.fold_val_year)] if (pol_by_year is not None and ep.fold_val_year in pol_by_year) else (fixed_pol or NoOpStopRatchet())
            out_n.append(
                simulate_dynamic_ratchet_trade(
                    ep.series,
                    ep.entry_idx,
                    ep.direction,
                    ep.sigma_log_entry,
                    policy=pol_use,
                    barrier=ep.barrier,
                    eval_horizon=ep.eval_horizon,
                    entry_mode="next_open",
                    sub_series=ep.sub_series,
                    fold_val_year=ep.fold_val_year,
                    entry_edge_score=ep.entry_edge_score,
                )
            )
        return out_n

    g0_nxt_idx = run_portfolio_simulation(
        _replay_nested_next_open(None, NoOpStopRatchet()),
        config=UNCONSTRAINED_G0_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g1_nxt_idx = run_portfolio_simulation(
        _replay_nested_next_open(None, NoOpStopRatchet()),
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2_param_nxt_idx = run_portfolio_simulation(
        _replay_nested_next_open(nested["parametric_policy_by_year"]),
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2_haz_nxt_idx = run_portfolio_simulation(
        _replay_nested_next_open(nested["hazard_policy_by_year"]),
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2_primary_nxt_idx = g2_haz_nxt_idx if selected_family == "hazard_logistic" else g2_param_nxt_idx

    next_open_retention_by_arm = {
        "G0": g0_nxt_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
        / max(1e-9, g0_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]),
        "G1": g1_nxt_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
        / max(1e-9, g1_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]),
        "G2_parametric": g2_param_nxt_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
        / max(1e-9, g2_param_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]),
        "G2_hazard_logistic": g2_haz_nxt_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
        / max(1e-9, g2_haz_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]),
        "G2_selected": g2_primary_nxt_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
        / max(1e-9, g2_primary_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]),
    }

    # Capped-TP (+2.0R, 8-bar) Breakeven Ratchet Control (Iteration 1 / KF-16 ablation documented transparently per Iron Rule 9)
    capped_be_pol = ParametricStopRatchet(
        stall_min_step=0, stall_mfe_cap_r=0.35, stall_sl_r=-1.0,
        be_trigger_mfe_r=1.15, be_lock_offset_r=0.10, tp_cap_r=2.0, trail_drawback_r=0.0, max_hold_bars=8,
    )
    capped_be_idx_sims = evaluate_policy_on_episodes(episodes, capped_be_pol)
    g2_capped_ctrl_idx = run_portfolio_simulation(
        capped_be_idx_sims,
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )

    print(
        f"  -> Selected Phase 2 Family = '{selected_family}' "
        f"(2021-2024 Calmar: parametric={cal_p:.3f} [Top10RT={rt_p:.1%}] vs hazard={cal_h:.3f} [Top10RT={rt_h:.1%}], "
        f"next_open_ret={next_open_retention_by_arm['G2_selected']:.1%}). RSS={_peak_rss_mb()}MB",
        flush=True,
    )

    print("[4/5] Running 2020-2024 Pure-OOF Specific Main-Contract Replay (with 5m->120m synthesis) across G0/G1/G2...", flush=True)
    con_base = run_contract_execution_audit(
        bundle,
        ARCHIVE_DIR,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        data_cutoff=DATA_CUTOFF,
        allow_2025_2026=False,
        index_reference_cluster_exp_1t=g0_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"],
        index_reference_cluster_wr_1t=g0_idx["constitution_metrics_7"]["cluster_win_rate_1t"],
        cost_specs=cost_specs,
        use_oof_fold_bundles=True,
        phase2_exit_policy=NoOpStopRatchet(),
        return_phase2_simulations=True,
    )
    con_param = run_contract_execution_audit(
        bundle,
        ARCHIVE_DIR,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        data_cutoff=DATA_CUTOFF,
        allow_2025_2026=False,
        index_reference_cluster_exp_1t=g0_param_uncon["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"],
        index_reference_cluster_wr_1t=g0_param_uncon["constitution_metrics_7"]["cluster_win_rate_1t"],
        cost_specs=cost_specs,
        use_oof_fold_bundles=True,
        phase2_exit_policy_by_year=nested["parametric_policy_by_year"],
        return_phase2_simulations=True,
    )
    con_haz = run_contract_execution_audit(
        bundle,
        ARCHIVE_DIR,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        data_cutoff=DATA_CUTOFF,
        allow_2025_2026=False,
        index_reference_cluster_exp_1t=g0_haz_uncon["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"],
        index_reference_cluster_wr_1t=g0_haz_uncon["constitution_metrics_7"]["cluster_win_rate_1t"],
        cost_specs=cost_specs,
        use_oof_fold_bundles=True,
        phase2_exit_policy_by_year=nested["hazard_policy_by_year"],
        return_phase2_simulations=True,
    )
    con_capped_ctrl = run_contract_execution_audit(
        bundle,
        ARCHIVE_DIR,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        data_cutoff=DATA_CUTOFF,
        allow_2025_2026=False,
        index_reference_cluster_exp_1t=g2_capped_ctrl_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"],
        index_reference_cluster_wr_1t=g2_capped_ctrl_idx["constitution_metrics_7"]["cluster_win_rate_1t"],
        cost_specs=cost_specs,
        use_oof_fold_bundles=True,
        phase2_exit_policy=capped_be_pol,
        return_phase2_simulations=True,
    )

    g0_con = run_portfolio_simulation(
        con_base["phase2_simulations"],
        config=UNCONSTRAINED_G0_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g1_con = run_portfolio_simulation(
        con_base["phase2_simulations"],
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2_param_con = run_portfolio_simulation(
        con_param["phase2_simulations"],
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2_haz_con = run_portfolio_simulation(
        con_haz["phase2_simulations"],
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2_capped_ctrl_con = run_portfolio_simulation(
        con_capped_ctrl["phase2_simulations"],
        config=CONSTRAINED_PORTFOLIO_RISK_CONFIG,
        trading_calendar_days=cal_days_20_24,
        eval_start_date="2020-01-01",
        eval_end_date="2024-12-31",
        cluster_window_sec=cl_win_sec,
        universe_symbols=bundle.codes,
    )
    g2_primary_con = g2_haz_con if selected_family == "hazard_logistic" else g2_param_con
    con_primary_raw = con_haz if selected_family == "hazard_logistic" else con_param
    con_primary_sims = con_haz["phase2_simulations"] if selected_family == "hazard_logistic" else con_param["phase2_simulations"]

    rt_audit_param_con = compute_paired_right_tail_retention(con_base["phase2_simulations"], con_param["phase2_simulations"])
    rt_audit_haz_con = compute_paired_right_tail_retention(con_base["phase2_simulations"], con_haz["phase2_simulations"])
    rt_audit_selected_con = rt_audit_haz_con if selected_family == "hazard_logistic" else rt_audit_param_con
    rt_audit_capped_con = compute_paired_right_tail_retention(con_base["phase2_simulations"], con_capped_ctrl["phase2_simulations"])

    # Contract portfolio retention vs matching Index portfolio arm
    con_retention_by_arm = {
        "G0": {
            "cluster_exp_retention": (
                g0_con["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
                / g0_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
            ),
            "cluster_wr_decay": (
                g0_idx["constitution_metrics_7"]["cluster_win_rate_1t"]
                - g0_con["constitution_metrics_7"]["cluster_win_rate_1t"]
            ),
            "cagr_retention": g0_con["account_metrics_7"]["cagr"] / g0_idx["account_metrics_7"]["cagr"],
        },
        "G1": {
            "cluster_exp_retention": (
                g1_con["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
                / g1_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
            ),
            "cluster_wr_decay": (
                g1_idx["constitution_metrics_7"]["cluster_win_rate_1t"]
                - g1_con["constitution_metrics_7"]["cluster_win_rate_1t"]
            ),
            "cagr_retention": g1_con["account_metrics_7"]["cagr"] / g1_idx["account_metrics_7"]["cagr"],
        },
        "G2_selected": {
            "cluster_exp_retention": (
                g2_primary_con["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
                / g2_primary_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
            ),
            "cluster_wr_decay": (
                g2_primary_idx["constitution_metrics_7"]["cluster_win_rate_1t"]
                - g2_primary_con["constitution_metrics_7"]["cluster_win_rate_1t"]
            ),
            "cagr_retention": g2_primary_con["account_metrics_7"]["cagr"] / g2_primary_idx["account_metrics_7"]["cagr"],
        },
        "G2_parametric": {
            "cluster_exp_retention": (
                g2_param_con["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
                / g2_param_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
            ),
            "cluster_wr_decay": (
                g2_param_idx["constitution_metrics_7"]["cluster_win_rate_1t"]
                - g2_param_con["constitution_metrics_7"]["cluster_win_rate_1t"]
            ),
            "cagr_retention": g2_param_con["account_metrics_7"]["cagr"] / g2_param_idx["account_metrics_7"]["cagr"],
        },
        "G2_hazard_logistic": {
            "cluster_exp_retention": (
                g2_haz_con["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
                / g2_haz_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
            ),
            "cluster_wr_decay": (
                g2_haz_idx["constitution_metrics_7"]["cluster_win_rate_1t"]
                - g2_haz_con["constitution_metrics_7"]["cluster_win_rate_1t"]
            ),
            "cagr_retention": g2_haz_con["account_metrics_7"]["cagr"] / g2_haz_idx["account_metrics_7"]["cagr"],
        },
        "G2_capped_2r_8b_control": {
            "cluster_exp_retention": (
                g2_capped_ctrl_con["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
                / g2_capped_ctrl_idx["constitution_metrics_7"]["cluster_expectancy_net_1t_sigma"]
            ),
            "cluster_wr_decay": (
                g2_capped_ctrl_idx["constitution_metrics_7"]["cluster_win_rate_1t"]
                - g2_capped_ctrl_con["constitution_metrics_7"]["cluster_win_rate_1t"]
            ),
            "cagr_retention": g2_capped_ctrl_con["account_metrics_7"]["cagr"] / g2_capped_ctrl_idx["account_metrics_7"]["cagr"],
        },
    }

    print("[5/5] Exporting & verifying SHA-256 FrozenPhase2Bundle (max_train_close_ts <= 1735658100, ZERO 2025/2026 contact)...", flush=True)
    max_oof_exit_ts = max(
        max(int(ep.baseline_sim.actual_exit_ts) for ep in episodes),
        max(int(s.actual_exit_ts) for s in nested["parametric_oof_sims"]),
        max(int(s.actual_exit_ts) for s in nested["hazard_oof_sims"]),
        max(int(s.actual_exit_ts) for s in con_primary_sims),
    )
    assert max_oof_exit_ts <= DESIGN_2025_START_TS, f"OOF exit timestamp {max_oof_exit_ts} > {DESIGN_2025_START_TS}!"
    max_train_ts = int(bundle.max_train_close_ts)
    assert max_train_ts <= 1735658100 < DESIGN_2025_START_TS, f"Phase 2 train timestamp {max_train_ts} > 1735658100!"

    frozen_p2 = FrozenPhase2Bundle(
        schema="self_learner_v5_9_0_frozen_phase2_bundle",
        version=__version__,
        parent_entry_manifest_sha256=msha,
        phase1_manifest_sha256=msha,
        phase1_bundle_sha256=bsha,
        timeframe=bundle.timeframe,
        barrier=bundle.barrier,
        eval_horizon=eval_h,
        entry_mode=bundle.entry_mode,
        train_oof_start_year=2020,
        train_oof_end_year=2024,
        max_train_close_ts=max_train_ts,
        data_cutoff=DATA_CUTOFF,
        selected_family=selected_family,
        exit_policy=selected_full_policy,
        portfolio_risk_config=g2_primary_idx["config"],
        nested_oof_policies_by_year={int(k): v for k, v in selected_policy_by_year.items()},
    )
    p2_manifest_path = save_frozen_phase2_bundle(
        frozen_p2,
        OUT_DIR / "frozen_phase2",
        prefix="phase2_120m_clean_15_075_hgb",
    )
    loaded_p2, p2_msha = load_verified_frozen_phase2_bundle(p2_manifest_path)
    p2_raw = json.loads(p2_manifest_path.read_text(encoding="utf-8"))
    assert loaded_p2.max_train_close_ts == max_train_ts <= 1735658100 < DESIGN_2025_START_TS
    assert loaded_p2.parent_entry_manifest_sha256 == msha

    # Strip in-memory `phase2_simulations` lists before JSON serialization
    con_base_clean = {k: v for k, v in con_base.items() if k != "phase2_simulations"}
    con_param_clean = {k: v for k, v in con_param.items() if k != "phase2_simulations"}
    con_haz_clean = {k: v for k, v in con_haz.items() if k != "phase2_simulations"}
    con_capped_clean = {k: v for k, v in con_capped_ctrl.items() if k != "phase2_simulations"}

    # Programmatic Step 4 Four-Gate Acceptance Audit (strictly on 2020-2024 Pure-OOF)
    idx_cmp_sel = compare_portfolio_arms(g0_idx, g1_idx, g2_primary_idx)
    con_cmp_sel = compare_portfolio_arms(g0_con, g1_con, g2_primary_con)
    calmar_lift_idx = float(idx_cmp_sel["g2_minus_g0_combined_phase2_effect"]["calmar_relative_lift"] or 0.0)
    calmar_lift_con = float(con_cmp_sel["g2_minus_g0_combined_phase2_effect"]["calmar_relative_lift"] or 0.0)
    mar_idx = float(g2_primary_idx["account_metrics_7"]["calmar_mar"] or 0.0)
    mar_con = float(g2_primary_con["account_metrics_7"]["calmar_mar"] or 0.0)
    dd_comp_idx = float(idx_cmp_sel["g2_minus_g0_combined_phase2_effect"]["max_dd_compression_ratio"])
    dd_comp_con = float(con_cmp_sel["g2_minus_g0_combined_phase2_effect"]["max_dd_compression_ratio"])
    max_sec_idx = float(g2_primary_idx["account_metrics_7"]["max_sector_risk_share"])
    max_sec_con = float(g2_primary_con["account_metrics_7"]["max_sector_risk_share"])
    pm_sec_idx = float(g2_primary_idx["account_metrics_7"]["precious_metals_risk_share"])
    pm_sec_con = float(g2_primary_con["account_metrics_7"]["precious_metals_risk_share"])
    top10_ret_idx = float(rt_audit_selected_idx["top10pct_realized_net_1t_r_retention"])
    top10_mfe_ret_idx = float(rt_audit_selected_idx["top10pct_mfe_excursion_retention"])
    top10_untrunc_mfe_ret_idx = float(rt_audit_selected_idx["top10pct_untruncated_trend_mfe_retention"])
    con_synth_cov = float(con_base_clean["segment_stats"]["session_synthesized_segments"]) / float(
        max(1, con_base_clean["segment_stats"]["total_segments"])
    )
    con_ret_sel = float(con_retention_by_arm["G2_selected"]["cluster_exp_retention"])
    nxt_ret_sel = float(next_open_retention_by_arm["G2_selected"])

    gate1_pass = bool(
        calmar_lift_idx >= 0.35
        and mar_idx >= 1.20
        and dd_comp_idx > 0.0
        and calmar_lift_con >= 0.35
        and dd_comp_con > 0.0
    )
    gate2_pass = bool(
        max_sec_idx <= 0.28 + 1e-9
        and pm_sec_idx <= 0.28 + 1e-9
        and max_sec_con <= 0.28 + 1e-9
        and pm_sec_con <= 0.28 + 1e-9
    )
    gate3_pass = bool(
        top10_ret_idx >= 0.85
        and top10_mfe_ret_idx >= 0.85
        and float(rt_audit_selected_con["top10pct_realized_net_1t_r_retention"]) >= 0.85
        and float(rt_audit_selected_con["top10pct_mfe_excursion_retention"]) >= 0.85
    )
    gate4_pass = bool(
        abs(con_synth_cov - 1.0) <= 1e-9
        and con_ret_sel >= 0.75
        and nxt_ret_sel >= 0.85
    )
    step4_gate_audit = {
        "all_4_gates_pass": bool(gate1_pass and gate2_pass and gate3_pass and gate4_pass),
        "gate1_calmar_lift_and_dd_compression": {
            "pass": gate1_pass,
            "target_calmar_lift_min": 0.35,
            "target_mar_min": 1.20,
            "index_calmar_g0": g0_idx["account_metrics_7"]["calmar_mar"],
            "index_calmar_g2": mar_idx,
            "index_calmar_relative_lift": calmar_lift_idx,
            "index_max_dd_g0": g0_idx["account_metrics_7"]["max_dd_pct"],
            "index_max_dd_g2": g2_primary_idx["account_metrics_7"]["max_dd_pct"],
            "index_max_dd_relative_compression": dd_comp_idx,
            "contracts_calmar_g0": g0_con["account_metrics_7"]["calmar_mar"],
            "contracts_calmar_g2": mar_con,
            "contracts_calmar_relative_lift": calmar_lift_con,
            "contracts_max_dd_g0": g0_con["account_metrics_7"]["max_dd_pct"],
            "contracts_max_dd_g2": g2_primary_con["account_metrics_7"]["max_dd_pct"],
            "contracts_max_dd_relative_compression": dd_comp_con,
        },
        "gate2_sector_concentration_cap": {
            "pass": gate2_pass,
            "max_allowed_sector_share": 0.28,
            "index_max_sector_risk_share": max_sec_idx,
            "index_max_sector_name": g2_primary_idx["account_metrics_7"]["max_sector_name"],
            "index_precious_metals_risk_share": pm_sec_idx,
            "contracts_max_sector_risk_share": max_sec_con,
            "contracts_max_sector_name": g2_primary_con["account_metrics_7"]["max_sector_name"],
            "contracts_precious_metals_risk_share": pm_sec_con,
        },
        "gate3_right_tail_preservation": {
            "pass": gate3_pass,
            "min_required_retention": 0.85,
            "index_right_tail_audit": rt_audit_selected_idx,
            "contracts_right_tail_audit": rt_audit_selected_con,
        },
        "gate4_100pct_contracts_and_next_open_fidelity": {
            "pass": gate4_pass,
            "contract_segment_synthesis_coverage": con_synth_cov,
            "synthesized_segments": con_base_clean["segment_stats"]["session_synthesized_segments"],
            "total_segments": con_base_clean["segment_stats"]["total_segments"],
            "min_required_contract_retention": 0.75,
            "g2_contract_cluster_expectancy_retention": con_ret_sel,
            "min_required_next_open_retention": 0.85,
            "g2_next_open_cluster_expectancy_retention": nxt_ret_sel,
            "next_open_retention_by_arm": next_open_retention_by_arm,
        },
    }

    elapsed_sec = round(time.time() - t0_all, 2)
    payload: dict[str, Any] = {
        "schema": "self_learner_v5_9_0_phase2_oof_g0_g1_g2_summary",
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "version": __version__,
        "data_cutoff": DATA_CUTOFF,
        "zero_2025_contact": True,
        "zero_2026_contact": True,
        "cartridge_ledger": {
            "this_run_2025_cartridges_burned": 0,
            "domestic_oot_2025_used_cumulative": 1,
            "domestic_oot_2025_budget": 3,
            "domestic_vault_2026_used_cumulative": 0,
            "domestic_vault_2026_budget": 1,
            "mt4_oot_2025_used_cumulative": 0,
            "mt4_oot_2025_budget": 2,
            "mt4_vault_2026_used_cumulative": 0,
            "mt4_vault_2026_budget": 1,
        },
        "runtime_audit": {
            "elapsed_sec": elapsed_sec,
            "peak_rss_mb": _peak_rss_mb(),
            "pure_oof_reconciled_trades": len(episodes),
            "step_a_parity_max_abs_diff_1t": max_diff_1t,
            "step_a_parity_max_abs_diff_2t": max_diff_2t,
            "max_oof_exit_ts": max_oof_exit_ts,
            "design_2025_start_ts": DESIGN_2025_START_TS,
        },
        "frozen_phase2_artifact": {
            "manifest_path": str(p2_manifest_path),
            "manifest_sha256": p2_msha,
            "bundle_sha256": p2_raw["manifest"]["bundle_sha256"],
            "parent_entry_manifest_sha256": msha,
            "phase1_manifest_sha256": msha,
            "phase1_bundle_sha256": bsha,
            "max_train_close_ts": max_train_ts,
            "selected_family": selected_family,
            "selected_full_2020_2024_policy_spec": selected_full_policy.to_spec_dict(),
        },
        "step4_cartridge2_gate_audit": step4_gate_audit,
        "nested_oof_exit_learning": {
            "fold_diagnostics": nested["fold_diagnostics"],
            "full_2020_2024_parametric_fit": nested["full_2020_2024_parametric_fit"],
            "full_2020_2024_hazard_fit": nested["full_2020_2024_hazard_fit"],
            "post_burnin_2021_2024_comparison": {
                "G1_no_ratchet": g1_idx_21_24["account_metrics_7"],
                "G2_parametric": g2_param_idx_21_24["account_metrics_7"],
                "G2_hazard_logistic": g2_haz_idx_21_24["account_metrics_7"],
            },
        },
        "index_2020_2024_oof": {
            "G0_unconstrained_phase1": g0_idx,
            "G1_risk_capped_phase1": g1_idx,
            "G2_selected": g2_primary_idx,
            "G2_parametric": g2_param_idx,
            "G2_hazard_logistic": g2_haz_idx,
            "G2_capped_2r_8b_control": g2_capped_ctrl_idx,
            "G0_parametric_unconstrained": g0_param_uncon,
            "G0_hazard_unconstrained": g0_haz_uncon,
            "next_open_retention_by_arm": next_open_retention_by_arm,
            "right_tail_audit_parametric": rt_audit_param_idx,
            "right_tail_audit_hazard": rt_audit_haz_idx,
            "comparisons_selected": idx_cmp_sel,
            "comparisons_parametric": compare_portfolio_arms(g0_idx, g1_idx, g2_param_idx),
            "comparisons_hazard": compare_portfolio_arms(g0_idx, g1_idx, g2_haz_idx),
        },
        "contracts_2020_2024_oof": {
            "segment_stats": con_base_clean["segment_stats"],
            "audit_G0_raw": con_base_clean,
            "audit_G2_selected_raw": {k: v for k, v in con_primary_raw.items() if k != "phase2_simulations"},
            "audit_G2_parametric_raw": con_param_clean,
            "audit_G2_hazard_raw": con_haz_clean,
            "audit_G2_capped_2r_8b_control_raw": con_capped_clean,
            "G0_unconstrained_phase1": g0_con,
            "G1_risk_capped_phase1": g1_con,
            "G2_selected": g2_primary_con,
            "G2_parametric": g2_param_con,
            "G2_hazard_logistic": g2_haz_con,
            "G2_capped_2r_8b_control": g2_capped_ctrl_con,
            "right_tail_audit_parametric": rt_audit_param_con,
            "right_tail_audit_hazard": rt_audit_haz_con,
            "right_tail_audit_capped_control": rt_audit_capped_con,
            "comparisons_selected": con_cmp_sel,
            "retention_vs_index_by_arm": con_retention_by_arm,
        },
    }

    summary_json_text = json.dumps(payload, indent=2, ensure_ascii=False)
    v590_summary_path = OUT_DIR / "v590_phase2_oof_summary.json"
    legacy_summary_path = OUT_DIR / "phase2_oof_g0_g1_g2_summary.json"
    v590_summary_path.write_text(summary_json_text, encoding="utf-8")
    legacy_summary_path.write_text(summary_json_text, encoding="utf-8")
    print(f"\nCOMPLETE in {elapsed_sec}s! Summary written to {v590_summary_path}", flush=True)
    print(f"Step 4 All-4-Gates Pass = {step4_gate_audit['all_4_gates_pass']}", flush=True)
    print(f"Frozen Phase 2 Manifest: {p2_manifest_path} (SHA={p2_msha[:16]}...)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
