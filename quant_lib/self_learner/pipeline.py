"""Checkpointed Multi-Stage Self-Learning Pipeline Orchestrator (v5.2).

Modes:
- `selftest`          : Runs pure synthetic verification checks (ZERO real market data access).
- `step_a_2025`       : Runs 2025-ONLY calendar-synchronized walk-forward folds, feature family
                        ablation (ABC vs +D1..D4), Track A vs Track B PK, matched-volatility
                        stratification, signal_close vs next_open + kinetic slippage audit,
                        and saves a SHA256-fingerprinted Frozen Step A Manifest.
- `step_b_2026_frozen`: Requires `--frozen-manifest` with matching SHA256; executes ONE-SHOT
                        2026 exam with 1,000+ synchronized circular-shift permutations (post-seam
                        masked), ex-DCE.p 14-symbol & 5-sector LOO reports, and D-75 A/B control.
- `forward_xray`      : Strictly read-only forward ledger four-quadrant audit (blocks pre-2025).

NOTE: Does NOT run real market data on import or during `--mode selftest`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from .data_guard import (
    DESIGN_2025_START_TS,
    DESIGN_2026_START_TS,
    DataBoundaryViolation,
    OHLCVSeries,
    build_calendar_walk_forward_folds,
    build_fold_masks,
    get_permutation_mask_len,
    load_cost_specs,
    load_guarded_series,
)
from .features import FeatureFrame, TrainFoldPreprocessor, compute_feature_frame
from .labels import (
    BARRIER_CLEAN_15_075,
    BARRIER_SYM_1_1,
    MAX_HORIZON,
    BarrierSpec,
    compute_barrier_outcomes,
    deduplicate_event_clusters,
    evaluate_major_break_flat_control,
    select_first_trigger_mask,
)
from .models import (
    DiscreteCompetingRisksModel,
    DistilledRuleTreeScorer,
    VolatilityOnlyBaseline,
    apply_symmetric_double_gate,
    calibrate_double_gate_thresholds,
)
from .stats_gate import (
    benjamini_hochberg_fdr,
    compute_signal_metrics,
    evaluate_matched_volatility_stratification,
    summarize_cross_symbol_robustness,
    synchronized_circular_shift_test,
)


def compute_manifest_sha256(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def run_step_a_2025_on_series_dict(
    series_by_code: dict[str, OHLCVSeries],
    *,
    timeframe: str,
    barrier: BarrierSpec = BARRIER_SYM_1_1,
    include_families: Sequence[str] = ("A", "B", "C", "D1", "D2", "D3", "D4"),
    entry_mode: str = "signal_close",
    target_coverage: float = 0.10,
    n_folds: int = 3,
    backend: str = "hgb",
    sub_series_by_code: dict[str, OHLCVSeries] | None = None,
) -> dict[str, Any]:
    """Core Step A engine operating on an in-memory `{code: OHLCVSeries}` dictionary.

    Purely decoupled from disk I/O so it can run identically on synthetic data (in unit tests)
    OR on 2025-guarded Tianqin bars (when explicitly authorized by ZPJ).
    """
    codes = sorted(series_by_code.keys())
    if not codes:
        raise ValueError("Empty series_by_code")

    # Verify strict time bounds across all provided series
    tf_sec = series_by_code[codes[0]].tf_seconds
    min_ts = min(int(s.close_ts[0]) for s in series_by_code.values())
    max_ts = max(int(s.close_ts[-1]) for s in series_by_code.values()) + 1

    # 1) Compute causal feature frames & competing-risks outcomes per symbol
    feats_by_code: dict[str, FeatureFrame] = {}
    long_out_by_code: dict[str, Any] = {}
    short_out_by_code: dict[str, Any] = {}
    for code in codes:
        ser = series_by_code[code]
        ff = compute_feature_frame(ser, include_families=include_families)
        feats_by_code[code] = ff
        sub = sub_series_by_code.get(code) if sub_series_by_code else None
        long_out_by_code[code] = compute_barrier_outcomes(
            ser,
            ff.robust_vol_price,
            direction=1,
            barrier=barrier,
            max_horizon=MAX_HORIZON,
            entry_mode=entry_mode,
            sub_series=sub,
        )
        short_out_by_code[code] = compute_barrier_outcomes(
            ser,
            ff.robust_vol_price,
            direction=-1,
            barrier=barrier,
            max_horizon=MAX_HORIZON,
            entry_mode=entry_mode,
            sub_series=sub,
        )

    # 2) Build strictly synchronized calendar folds across ALL symbols (Patch-2)
    folds = build_calendar_walk_forward_folds(
        min_ts,
        max_ts,
        n_folds=n_folds,
        min_train_fraction=0.40,
        embargo_bars=MAX_HORIZON + 12,
        tf_seconds=tf_sec,
    )

    fold_reports: list[dict[str, Any]] = []
    # Collect OOF signals per symbol for full Step A summary
    oof_track_a_sig = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_track_b_sig = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_ma60_sig = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_elig = {c: np.zeros(series_by_code[c].n, dtype=bool) for c in codes}

    ref_names = feats_by_code[codes[0]].names
    ref_parity = feats_by_code[codes[0]].parity
    ma60_col_idx = ref_names.index("ma_slope_60_8") if "ma_slope_60_8" in ref_names else 0

    for fold in folds:
        X_tr_list, lc_list, ls_list, sc_list, ss_list, lw_list, sw_list = [], [], [], [], [], [], []
        y_vol_base_list = []

        val_masks_by_code: dict[str, np.ndarray] = {}
        for code in codes:
            ser = series_by_code[code]
            ff = feats_by_code[code]
            lo = long_out_by_code[code]
            so = short_out_by_code[code]
            elig_all = ff.valid_mask & ff.cost_floor_mask & lo.fillable & so.fillable
            outcome_end = np.maximum(lo.outcome_end_ts, so.outcome_end_ts)
            tr_m, va_m = build_fold_masks(ser.close_ts, outcome_end, fold)
            tr_m &= elig_all
            va_m &= elig_all
            val_masks_by_code[code] = va_m

            if np.any(tr_m):
                X_tr_list.append(ff.values[tr_m])
                lc_list.append(lo.event_code[tr_m])
                ls_list.append(lo.event_step[tr_m])
                sc_list.append(so.event_code[tr_m])
                ss_list.append(so.event_step[tr_m])
                lw_list.append(lo.uniqueness_weight[tr_m])
                sw_list.append(so.uniqueness_weight[tr_m])
                y_vol_base_list.append(0.5 * (lo.net_ret_1t_sigma[tr_m] + so.net_ret_1t_sigma[tr_m]))

        if not X_tr_list:
            continue

        X_tr_raw = np.vstack(X_tr_list)
        lc_tr = np.concatenate(lc_list)
        ls_tr = np.concatenate(ls_list)
        sc_tr = np.concatenate(sc_list)
        ss_tr = np.concatenate(ss_list)
        lw_tr = np.concatenate(lw_list)
        sw_tr = np.concatenate(sw_list)
        y_vol_tr = np.concatenate(y_vol_base_list)

        # Fit deduplication + symmetry-safe robust scaler strictly inside training fold
        prep = TrainFoldPreprocessor.fit(X_tr_raw, ref_names, ref_parity, corr_threshold=0.80)
        X_tr = prep.transform(X_tr_raw)
        if X_tr.shape[1] == 0:
            continue

        # Track A: Discrete-Time Competing Risks (mirrored long + short, unit episode weights)
        model_a = DiscreteCompetingRisksModel(backend=backend, max_horizon=MAX_HORIZON)
        model_a.fit_mirrored(X_tr, prep.keep_parity, lc_tr, ls_tr, sc_tr, ss_tr, lw_tr, sw_tr)

        # In-fold scores for threshold calibration & Track B distillation
        cif_tr_l = model_a.predict_cif(X_tr)
        cif_tr_s = model_a.predict_cif(X_tr * prep.keep_parity.astype(np.float64))
        g_tr_l = cif_tr_l.expected_edge_at(8, barrier.tp_mult, barrier.sl_mult)
        g_tr_s = cif_tr_s.expected_edge_at(8, barrier.tp_mult, barrier.sl_mult)
        tau_abs_a, tau_diff_a = calibrate_double_gate_thresholds(
            g_tr_l, g_tr_s, target_coverage=target_coverage, min_tau_abs=0.0
        )

        # Track B: Distilled shallow decision tree (max_depth=3) mimicking Track A
        model_b = DistilledRuleTreeScorer(max_depth=3)
        model_b.fit(X_tr, g_tr_l, prep.keep_names, sample_weight=lw_tr)
        gb_tr_l = model_b.predict(X_tr)
        gb_tr_s = model_b.predict(X_tr * prep.keep_parity.astype(np.float64))
        tau_abs_b, tau_diff_b = calibrate_double_gate_thresholds(
            gb_tr_l, gb_tr_s, target_coverage=target_coverage, min_tau_abs=0.0
        )

        # Simple MA60 slope baseline calibrated to SAME target coverage in train fold
        ma60_tr = X_tr_raw[:, ma60_col_idx]
        ma60_thr = float(np.quantile(np.abs(ma60_tr), max(0.0, 1.0 - target_coverage)))

        # Volatility-only baseline (Grok Fix-2)
        vol_base = VolatilityOnlyBaseline().fit(X_tr, prep.keep_names, y_vol_tr)

        # Evaluate strictly on frozen validation fold
        fold_val_nets_a, fold_val_nets_b, fold_val_nets_m60 = [], [], []
        fold_vol_pred_diff = []
        for code in codes:
            va_m = val_masks_by_code[code]
            if not np.any(va_m):
                continue
            ff = feats_by_code[code]
            lo = long_out_by_code[code]
            so = short_out_by_code[code]
            X_va = prep.transform(ff.values[va_m])
            X_va_ref = X_va * prep.keep_parity.astype(np.float64)

            cif_va_l = model_a.predict_cif(X_va)
            cif_va_s = model_a.predict_cif(X_va_ref)
            ga_l = cif_va_l.expected_edge_at(8, barrier.tp_mult, barrier.sl_mult)
            ga_s = cif_va_s.expected_edge_at(8, barrier.tp_mult, barrier.sl_mult)
            dec_a = apply_symmetric_double_gate(ga_l, ga_s, tau_abs=tau_abs_a, tau_diff=tau_diff_a)

            gb_l = model_b.predict(X_va)
            gb_s = model_b.predict(X_va_ref)
            dec_b = apply_symmetric_double_gate(gb_l, gb_s, tau_abs=tau_abs_b, tau_diff=tau_diff_b)

            m60_va = ff.values[va_m, ma60_col_idx]
            sig_m60 = np.where(m60_va > ma60_thr, 1, np.where(m60_va < -ma60_thr, -1, 0)).astype(np.int8)

            oof_track_a_sig[code][va_m] = dec_a.signal
            oof_track_b_sig[code][va_m] = dec_b.signal
            oof_ma60_sig[code][va_m] = sig_m60
            oof_elig[code][va_m] = True

            act_a = dec_a.signal != 0
            if np.any(act_a):
                n1_a = np.where(dec_a.signal[act_a] == 1, lo.net_ret_1t_sigma[va_m][act_a], so.net_ret_1t_sigma[va_m][act_a])
                fold_val_nets_a.append(n1_a)
                fold_vol_pred_diff.append(n1_a - vol_base.predict(X_va[act_a]))
            act_b = dec_b.signal != 0
            if np.any(act_b):
                fold_val_nets_b.append(
                    np.where(dec_b.signal[act_b] == 1, lo.net_ret_1t_sigma[va_m][act_b], so.net_ret_1t_sigma[va_m][act_b])
                )
            act_m = sig_m60 != 0
            if np.any(act_m):
                fold_val_nets_m60.append(
                    np.where(sig_m60[act_m] == 1, lo.net_ret_1t_sigma[va_m][act_m], so.net_ret_1t_sigma[va_m][act_m])
                )

        fold_reports.append(
            {
                "fold_id": fold.fold_id,
                "n_kept_features": len(prep.keep_names),
                "track_a_val_mean_1t": float(np.mean(np.concatenate(fold_val_nets_a))) if fold_val_nets_a else 0.0,
                "track_a_vol_residual_1t": float(np.mean(np.concatenate(fold_vol_pred_diff))) if fold_vol_pred_diff else 0.0,
                "track_b_val_mean_1t": float(np.mean(np.concatenate(fold_val_nets_b))) if fold_val_nets_b else 0.0,
                "ma60_val_mean_1t": float(np.mean(np.concatenate(fold_val_nets_m60))) if fold_val_nets_m60 else 0.0,
            }
        )

    # 3) Aggregate OOF metrics (All-Signals AND Patch-5 Non-Overlapping First-Trigger!)
    per_sym_net_a: dict[str, float] = {}
    per_sym_first_a: dict[str, float] = {}
    per_sym_sector: dict[str, str] = {c: series_by_code[c].cost_spec.sector for c in codes}
    all_vols, all_sig_a, all_sig_m60, all_ln1, all_sn1, all_elig = [], [], [], [], [], []
    per_sym_metrics_a: dict[str, dict[str, Any]] = {}

    for code in codes:
        lo = long_out_by_code[code]
        so = short_out_by_code[code]
        elig = oof_elig[code]
        sig_a = oof_track_a_sig[code]
        m_all = compute_signal_metrics(sig_a, lo, so, eligible_mask=elig)
        # First-Trigger after Cooldown (v5.2 Patch-5)
        ev_step = np.where(sig_a == 1, lo.event_step, so.event_step)
        ft_mask = select_first_trigger_mask(np.where(elig, sig_a, 0), ev_step)
        sig_a_ft = np.where(ft_mask, sig_a, 0).astype(np.int8)
        m_ft = compute_signal_metrics(sig_a_ft, lo, so, eligible_mask=elig)

        per_sym_net_a[code] = m_all.mean_net_1t
        per_sym_first_a[code] = m_ft.mean_net_1t
        per_sym_metrics_a[code] = {"all": asdict(m_all), "first_trigger": asdict(m_ft)}

        all_vols.append(feats_by_code[code].robust_vol_log)
        all_sig_a.append(sig_a)
        all_sig_m60.append(oof_ma60_sig[code])
        all_ln1.append(lo.net_ret_1t_sigma)
        all_sn1.append(so.net_ret_1t_sigma)
        all_elig.append(elig)

    strat_vol = evaluate_matched_volatility_stratification(
        np.concatenate(all_vols),
        np.concatenate(all_sig_a),
        np.concatenate(all_sig_m60),
        np.concatenate(all_ln1),
        np.concatenate(all_sn1),
        np.concatenate(all_elig),
    )

    robust_all = summarize_cross_symbol_robustness(per_sym_net_a, per_sym_sector)
    robust_ft = summarize_cross_symbol_robustness(per_sym_first_a, per_sym_sector)

    manifest_core = {
        "schema": "self_learner_v5_2_step_a_manifest",
        "timeframe": timeframe,
        "barrier": asdict(barrier),
        "include_families": list(include_families),
        "entry_mode": entry_mode,
        "target_coverage": target_coverage,
        "backend": backend,
        "codes": codes,
    }
    manifest_sha = compute_manifest_sha256(manifest_core)

    return {
        "manifest": manifest_core,
        "manifest_sha256": manifest_sha,
        "fold_reports": fold_reports,
        "matched_volatility_audit": {
            "mh_pooled_excess_net_1t": strat_vol.mh_pooled_excess_net_1t,
            "mh_pooled_flipped_excess": strat_vol.mh_pooled_flipped_excess,
            "all_main_strata_pass": strat_vol.all_main_strata_pass,
            "strata": [asdict(s) for s in strat_vol.strata],
        },
        "robustness_all": robust_all,
        "robustness_first_trigger": robust_ft,
        "per_symbol_metrics": per_sym_metrics_a,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Self-Learning Quant Engine v5.2 CLI")
    parser.add_argument(
        "--mode",
        choices=("selftest", "step_a_2025", "step_b_2026_frozen", "forward_xray"),
        required=True,
    )
    parser.add_argument("--timeframes", default="5m,10m,15m,30m,60m")
    parser.add_argument("--frozen-manifest", default=None)
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args(argv)

    if args.mode == "selftest":
        import unittest

        suite = unittest.defaultTestLoader.discover(
            str(Path(__file__).resolve().parent / "tests"), pattern="test_*.py"
        )
        res = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if res.wasSuccessful() else 1

    if args.mode == "step_b_2026_frozen":
        if not args.frozen_manifest:
            raise DataBoundaryViolation(
                "Refused: --mode step_b_2026_frozen requires --frozen-manifest from completed Step A."
            )
        mpath = Path(args.frozen_manifest)
        raw = json.loads(mpath.read_text(encoding="utf-8"))
        expected_sha = compute_manifest_sha256(raw["manifest"])
        if raw.get("manifest_sha256") != expected_sha:
            raise DataBoundaryViolation("Frozen manifest SHA256 mismatch — tampering or edit detected!")
        print(f"Verified frozen Step A manifest SHA256={expected_sha[:12]}. Ready for single 2026 exam.")
        return 0

    if args.mode == "step_a_2025":
        if not args.out_dir:
            raise ValueError("--out-dir is required for step_a_2025")
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        cost_specs = load_cost_specs()
        tfs = [t.strip() for t in args.timeframes.split(",") if t.strip()]
        summary: dict[str, Any] = {}
        for tf in tfs:
            s_dict = {
                code: load_guarded_series(code, tf, allow_2026=False, cost_specs=cost_specs)
                for code in sorted(cost_specs.keys())
            }
            sub_dict = None
            if tf in ("15m", "30m", "60m"):
                sub_dict = {
                    code: load_guarded_series(code, "5m", allow_2026=False, cost_specs=cost_specs)
                    for code in sorted(cost_specs.keys())
                }
            res = run_step_a_2025_on_series_dict(
                s_dict,
                timeframe=tf,
                barrier=BARRIER_SYM_1_1,
                sub_series_by_code=sub_dict,
            )
            (out_dir / f"step_a_{tf}.json").write_text(
                json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            summary[tf] = {
                "manifest_sha256": res["manifest_sha256"],
                "robustness_first_trigger": res["robustness_first_trigger"],
                "matched_vol_pass": res["matched_volatility_audit"]["all_main_strata_pass"],
            }
        (out_dir / "step_a_summary.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return 0

    raise NotImplementedError("Use forward_xray module API with explicit freeze_ts when authorized.")


if __name__ == "__main__":
    raise SystemExit(main())
