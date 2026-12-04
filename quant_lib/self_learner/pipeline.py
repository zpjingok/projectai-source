"""End-to-End Checkpointed Self-Learning Pipeline Orchestrator (v5.5 — Read-Only Warmup + Family E).

v5.5 Upgrades (ZPJ Authorized Option B):
- Authorized Read-Only Warmup Prefix (`--warmup-bars`, default 700, hard max 700):
  * Walk-forward calendar fold boundaries and reported `[actual_min_open_ts, actual_max_open_ts]`
    are computed strictly over `series.eval_window_mask == True` (NEVER shifted into 2024 warmup).
  * Records `warmup_bars_per_symbol` & `eval_bars_per_symbol` transparently in reports.
- Panoramic Multi-Scale `Family E (E1..E6)` integration & ablation switches:
  * Exposes `--families` (`all_abcde`, `base_abcd`, or comma-separated list).
  * `run_step_a_ablation_suite` compares `ABC`, `+D1..D4`, `Base(A..D)`, `+E1..E4`, `+E5..E6`,
    `ALL(A..E) signal_close`, and `ALL(A..E) next_open`.
- Graceful handling of missing 2025 `5m` sub-bars: per-symbol fallback to `None` (worst-case SL
  with explicit `ambiguity_rate` & `subbar_5m_available_symbols` telemetry) instead of crashing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

import joblib
import numpy as np

from e08_backtest.core_v1.timeline import epoch_shanghai_wall_clock

from .data_guard import (
    DESIGN_2025_START_TS,
    DESIGN_2026_START_TS,
    DESIGN_2027_START_TS,
    MAX_WARMUP_BARS,
    DataBoundaryViolation,
    OHLCVSeries,
    build_calendar_walk_forward_folds,
    build_fold_masks,
    load_cost_specs,
    load_forward_diagnostic_series,
    load_guarded_series,
)
from .features import (
    ALL_FAMILIES,
    BASE_ABCD_FAMILIES,
    FeatureFrame,
    TrainFoldPreprocessor,
    compute_feature_frame,
)
from .forward_xray import analyze_forward_trades_on_series, parse_incubator_json_guarded
from .labels import (
    BARRIER_CLEAN_15_075,
    BARRIER_SYM_1_1,
    HORIZONS,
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
    FixedHorizonThreeClassModel,
    QuantileHonestyLayer,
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


def compute_dict_sha256(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class FrozenStepABundle:
    """Complete frozen 2025 artifact required for zero-refit one-shot Step B 2026 exam."""

    schema: str
    timeframe: str
    barrier: BarrierSpec
    include_families: tuple[str, ...]
    entry_mode: str
    eval_horizon: int
    horizons: tuple[int, ...]
    target_coverage: float
    backend: str
    codes: tuple[str, ...]
    ref_feature_names: tuple[str, ...]
    ref_parity: np.ndarray
    ma60_col_idx: int
    preprocessor: TrainFoldPreprocessor
    track_a_model: DiscreteCompetingRisksModel
    track_b_model: DistilledRuleTreeScorer
    three_class_model: FixedHorizonThreeClassModel
    quantile_layer: QuantileHonestyLayer
    vol_move_baseline: VolatilityOnlyBaseline
    tau_abs_a: float
    tau_diff_a: float
    tau_abs_b: float
    tau_diff_b: float
    tau_abs_3c: float
    tau_diff_3c: float
    ma60_thr: float
    track_b_rules_text: str
    data_cutoff: str | None = None


def save_frozen_step_a_bundle(bundle: FrozenStepABundle, out_dir: Path, prefix: str = "frozen") -> Path:
    """Serialize FrozenStepABundle + SHA256-tamper-checked manifest JSON."""
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = out_dir / f"{prefix}_bundle.joblib"
    joblib.dump(bundle, bundle_path, compress=3)
    bundle_sha = compute_file_sha256(bundle_path)

    manifest_core = {
        "schema": bundle.schema,
        "timeframe": bundle.timeframe,
        "data_cutoff": bundle.data_cutoff,
        "barrier": asdict(bundle.barrier),
        "include_families": list(bundle.include_families),
        "entry_mode": bundle.entry_mode,
        "eval_horizon": bundle.eval_horizon,
        "horizons": list(bundle.horizons),
        "target_coverage": bundle.target_coverage,
        "backend": bundle.backend,
        "codes": list(bundle.codes),
        "kept_features": list(bundle.preprocessor.keep_names),
        "tau_abs_a": bundle.tau_abs_a,
        "tau_diff_a": bundle.tau_diff_a,
        "tau_abs_b": bundle.tau_abs_b,
        "tau_diff_b": bundle.tau_diff_b,
        "tau_abs_3c": bundle.tau_abs_3c,
        "tau_diff_3c": bundle.tau_diff_3c,
        "ma60_thr": bundle.ma60_thr,
        "bundle_file": bundle_path.name,
        "bundle_sha256": bundle_sha,
    }
    manifest_sha = compute_dict_sha256(manifest_core)
    envelope = {
        "manifest": manifest_core,
        "manifest_sha256": manifest_sha,
        "track_b_rules_text": bundle.track_b_rules_text,
    }
    manifest_path = out_dir / f"{prefix}_manifest.json"
    manifest_path.write_text(json.dumps(envelope, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest_path


def load_verified_frozen_bundle(manifest_path: Path) -> tuple[FrozenStepABundle, str]:
    """Load and cryptographically verify both manifest JSON and binary joblib bundle."""
    if not manifest_path.is_file():
        raise DataBoundaryViolation(f"Frozen manifest not found: {manifest_path}")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_core = raw.get("manifest")
    if not isinstance(manifest_core, dict):
        raise DataBoundaryViolation("Malformed frozen manifest JSON")
    expected_msha = compute_dict_sha256(manifest_core)
    if raw.get("manifest_sha256") != expected_msha:
        raise DataBoundaryViolation("Frozen manifest SHA256 mismatch — tampering detected!")

    bundle_path = manifest_path.parent / str(manifest_core["bundle_file"])
    if not bundle_path.is_file():
        raise DataBoundaryViolation(f"Frozen binary bundle missing: {bundle_path}")
    actual_bsha = compute_file_sha256(bundle_path)
    if manifest_core.get("bundle_sha256") != actual_bsha:
        raise DataBoundaryViolation("Frozen binary bundle SHA256 mismatch — tampering detected!")

    bundle = joblib.load(bundle_path)
    if not isinstance(bundle, FrozenStepABundle):
        raise DataBoundaryViolation("Loaded joblib object is not a FrozenStepABundle")
    return bundle, expected_msha


def _prepare_symbol_features_and_outcomes(
    series_by_code: dict[str, OHLCVSeries],
    *,
    barrier: BarrierSpec,
    include_families: Sequence[str],
    entry_mode: str,
    horizons: tuple[int, ...],
    sub_series_by_code: dict[str, OHLCVSeries] | None = None,
) -> tuple[dict[str, FeatureFrame], dict[str, Any], dict[str, Any]]:
    feats_by_code: dict[str, FeatureFrame] = {}
    long_by_code: dict[str, Any] = {}
    short_by_code: dict[str, Any] = {}
    for code in sorted(series_by_code.keys()):
        ser = series_by_code[code]
        ff = compute_feature_frame(ser, include_families=include_families)
        sub = sub_series_by_code.get(code) if sub_series_by_code else None
        feats_by_code[code] = ff
        long_by_code[code] = compute_barrier_outcomes(
            ser,
            ff.robust_vol_log,
            direction=1,
            barrier=barrier,
            max_horizon=MAX_HORIZON,
            horizons=horizons,
            entry_mode=entry_mode,
            sub_series=sub,
        )
        short_by_code[code] = compute_barrier_outcomes(
            ser,
            ff.robust_vol_log,
            direction=-1,
            barrier=barrier,
            max_horizon=MAX_HORIZON,
            horizons=horizons,
            entry_mode=entry_mode,
            sub_series=sub,
        )
    return feats_by_code, long_by_code, short_by_code


def _fit_models_on_pool(
    X_raw: np.ndarray,
    lc: np.ndarray,
    ls: np.ndarray,
    sc: np.ndarray,
    ss: np.ndarray,
    lw: np.ndarray,
    sw: np.ndarray,
    lgr: np.ndarray,
    sgr: np.ndarray,
    c1_l: np.ndarray,
    c1_s: np.ndarray,
    lc_by_h: dict[int, np.ndarray],
    sc_by_h: dict[int, np.ndarray],
    lgr_by_h: dict[int, np.ndarray],
    sgr_by_h: dict[int, np.ndarray],
    mfe_l: np.ndarray,
    mae_l: np.ndarray,
    mfe_s: np.ndarray,
    mae_s: np.ndarray,
    *,
    ref_names: list[str],
    ref_parity: np.ndarray,
    ma60_col_idx: int,
    barrier: BarrierSpec,
    eval_horizon: int,
    target_coverage: float,
    backend: str,
) -> dict[str, Any]:
    """Fit preprocessor + Track A/B + 3-Class + Quantile + VolMove + MA60 strictly inside train pool."""
    prep = TrainFoldPreprocessor.fit(X_raw, ref_names, ref_parity, corr_threshold=0.80)
    X_tr = prep.transform(X_raw)
    X_tr_ref = X_tr * prep.keep_parity.astype(np.float64)

    lc_h = lc_by_h[eval_horizon]
    sc_h = sc_by_h[eval_horizon]
    lgr_h = lgr_by_h[eval_horizon]
    sgr_h = sgr_by_h[eval_horizon]

    # Track A: Discrete-Time Competing Risks (horizon-aligned intercept-enabled timeout residual, mirrored)
    model_a = DiscreteCompetingRisksModel(backend=backend, max_horizon=MAX_HORIZON)
    model_a.fit_mirrored(
        X_tr,
        prep.keep_parity,
        lc,
        ls,
        sc,
        ss,
        lw,
        sw,
        long_gross_ret=lgr,
        short_gross_ret=sgr,
        long_code_by_h=lc_by_h,
        short_code_by_h=sc_by_h,
        long_gross_by_h=lgr_by_h,
        short_gross_by_h=sgr_by_h,
    )
    ga_l, _ = model_a.predict_net_edge(
        X_tr, horizon=eval_horizon, tp_mult=barrier.tp_mult, sl_mult=barrier.sl_mult, cost_sigma=c1_l
    )
    ga_s, _ = model_a.predict_net_edge(
        X_tr_ref, horizon=eval_horizon, tp_mult=barrier.tp_mult, sl_mult=barrier.sl_mult, cost_sigma=c1_s
    )
    tau_abs_a, tau_diff_a = calibrate_double_gate_thresholds(
        ga_l, ga_s, target_coverage=target_coverage, min_tau_abs=0.0
    )

    # Track B: Mirrored shallow distilled tree
    model_b = DistilledRuleTreeScorer(max_depth=3)
    model_b.fit_mirrored(X_tr, prep.keep_parity, ga_l, ga_s, prep.keep_names, lw, sw)
    gb_l = model_b.predict(X_tr)
    gb_s = model_b.predict(X_tr_ref)
    tau_abs_b, tau_diff_b = calibrate_double_gate_thresholds(
        gb_l, gb_s, target_coverage=target_coverage, min_tau_abs=0.0
    )

    # Direct rival: Fixed-Horizon 3-Class classifier at `eval_horizon` WITH timeout residual (v5.4 [CE-1])
    model_3c = FixedHorizonThreeClassModel()
    model_3c.fit_mirrored(
        X_tr, prep.keep_parity, lc_h, sc_h, lw, sw, long_gross_h=lgr_h, short_gross_h=sgr_h
    )
    g3_l = model_3c.predict_net_edge(X_tr, tp_mult=barrier.tp_mult, sl_mult=barrier.sl_mult, cost_sigma=c1_l)
    g3_s = model_3c.predict_net_edge(X_tr_ref, tp_mult=barrier.tp_mult, sl_mult=barrier.sl_mult, cost_sigma=c1_s)
    tau_abs_3c, tau_diff_3c = calibrate_double_gate_thresholds(
        g3_l, g3_s, target_coverage=target_coverage, min_tau_abs=0.0
    )

    # Honest quantile layer (median MFE vs median MAE)
    q_layer = QuantileHonestyLayer().fit_mirrored(
        X_tr, prep.keep_parity, mfe_l, mae_l, mfe_s, mae_s, sample_weight=0.5 * (lw + sw)
    )

    # Direction-agnostic volatility move-rate baseline (v5.3 Audit Fix #4)
    y_move = ((lc_h != 0) | (sc_h != 0)).astype(np.int8)
    vol_base = VolatilityOnlyBaseline().fit(
        X_tr, prep.keep_names, prep.keep_parity, y_move, sample_weight=0.5 * (lw + sw)
    )

    ma60_tr = X_raw[:, ma60_col_idx]
    ma60_thr = float(np.quantile(np.abs(ma60_tr), max(0.0, 1.0 - target_coverage)))

    return {
        "prep": prep,
        "model_a": model_a,
        "model_b": model_b,
        "model_3c": model_3c,
        "q_layer": q_layer,
        "vol_base": vol_base,
        "tau_abs_a": tau_abs_a,
        "tau_diff_a": tau_diff_a,
        "tau_abs_b": tau_abs_b,
        "tau_diff_b": tau_diff_b,
        "tau_abs_3c": tau_abs_3c,
        "tau_diff_3c": tau_diff_3c,
        "ma60_thr": ma60_thr,
    }


def _score_symbols_with_fitted(
    fitted: dict[str, Any],
    series_by_code: dict[str, OHLCVSeries],
    feats_by_code: dict[str, FeatureFrame],
    long_by_code: dict[str, Any],
    short_by_code: dict[str, Any],
    masks_by_code: dict[str, np.ndarray],
    *,
    ma60_col_idx: int,
    barrier: BarrierSpec,
    eval_horizon: int,
) -> dict[str, dict[str, np.ndarray]]:
    prep: TrainFoldPreprocessor = fitted["prep"]
    model_a: DiscreteCompetingRisksModel = fitted["model_a"]
    model_b: DistilledRuleTreeScorer = fitted["model_b"]
    model_3c: FixedHorizonThreeClassModel = fitted["model_3c"]
    q_layer: QuantileHonestyLayer = fitted["q_layer"]
    vol_base: VolatilityOnlyBaseline = fitted["vol_base"]

    out_sig_a: dict[str, np.ndarray] = {}
    out_sig_b: dict[str, np.ndarray] = {}
    out_sig_3c: dict[str, np.ndarray] = {}
    out_sig_m60: dict[str, np.ndarray] = {}
    out_vol_pmove: dict[str, np.ndarray] = {}
    out_q_edge: dict[str, np.ndarray] = {}

    for code in sorted(series_by_code.keys()):
        n = series_by_code[code].n
        sig_a = np.zeros(n, dtype=np.int8)
        sig_b = np.zeros(n, dtype=np.int8)
        sig_3c = np.zeros(n, dtype=np.int8)
        sig_m60 = np.zeros(n, dtype=np.int8)
        v_pm = np.full(n, np.nan, dtype=np.float64)
        q_ed = np.full(n, np.nan, dtype=np.float64)

        m = masks_by_code[code]
        if np.any(m):
            ff = feats_by_code[code]
            lo = long_by_code[code]
            so = short_by_code[code]
            X_ev = prep.transform(ff.values[m])
            X_ev_ref = X_ev * prep.keep_parity.astype(np.float64)

            ga_l, _ = model_a.predict_net_edge(
                X_ev, horizon=eval_horizon, tp_mult=barrier.tp_mult, sl_mult=barrier.sl_mult, cost_sigma=lo.cost_1t_sigma[m]
            )
            ga_s, _ = model_a.predict_net_edge(
                X_ev_ref, horizon=eval_horizon, tp_mult=barrier.tp_mult, sl_mult=barrier.sl_mult, cost_sigma=so.cost_1t_sigma[m]
            )
            dec_a = apply_symmetric_double_gate(
                ga_l, ga_s, tau_abs=fitted["tau_abs_a"], tau_diff=fitted["tau_diff_a"]
            )
            sig_a[m] = dec_a.signal

            gb_l = model_b.predict(X_ev)
            gb_s = model_b.predict(X_ev_ref)
            dec_b = apply_symmetric_double_gate(
                gb_l, gb_s, tau_abs=fitted["tau_abs_b"], tau_diff=fitted["tau_diff_b"]
            )
            sig_b[m] = dec_b.signal

            g3_l = model_3c.predict_net_edge(
                X_ev, tp_mult=barrier.tp_mult, sl_mult=barrier.sl_mult, cost_sigma=lo.cost_1t_sigma[m]
            )
            g3_s = model_3c.predict_net_edge(
                X_ev_ref, tp_mult=barrier.tp_mult, sl_mult=barrier.sl_mult, cost_sigma=so.cost_1t_sigma[m]
            )
            dec_3c = apply_symmetric_double_gate(
                g3_l, g3_s, tau_abs=fitted["tau_abs_3c"], tau_diff=fitted["tau_diff_3c"]
            )
            sig_3c[m] = dec_3c.signal

            m60_v = ff.values[m, ma60_col_idx]
            thr = fitted["ma60_thr"]
            sig_m60[m] = np.where(m60_v > thr, 1, np.where(m60_v < -thr, -1, 0)).astype(np.int8)

            v_pm[m] = vol_base.predict_move_prob(X_ev)
            qm_l, qae_l = q_layer.predict(X_ev)
            qm_s, qae_s = q_layer.predict(X_ev_ref)
            q_ed[m] = np.where(dec_a.signal == 1, qm_l - qae_l, np.where(dec_a.signal == -1, qm_s - qae_s, np.nan))

        out_sig_a[code] = sig_a
        out_sig_b[code] = sig_b
        out_sig_3c[code] = sig_3c
        out_sig_m60[code] = sig_m60
        out_vol_pmove[code] = v_pm
        out_q_edge[code] = q_ed

    return {
        "track_a": out_sig_a,
        "track_b": out_sig_b,
        "three_class": out_sig_3c,
        "ma60": out_sig_m60,
        "vol_pred_pmove": out_vol_pmove,
        "quantile_mfe_minus_mae": out_q_edge,
    }


def _aggregate_evaluation_block(
    sig_by_code: dict[str, np.ndarray],
    baseline_by_code: dict[str, np.ndarray],
    series_by_code: dict[str, OHLCVSeries],
    feats_by_code: dict[str, FeatureFrame],
    long_by_code: dict[str, Any],
    short_by_code: dict[str, Any],
    elig_by_code: dict[str, np.ndarray],
    *,
    horizons: tuple[int, ...],
    eval_horizon: int,
    run_permutation: bool = False,
    n_perms: int = 1000,
    seed: int = 20251203,
) -> dict[str, Any]:
    codes = sorted(series_by_code.keys())
    tf_sec = series_by_code[codes[0]].tf_seconds
    per_sym_sector = {c: series_by_code[c].cost_spec.sector for c in codes}

    # Build cross-symbol event-cluster IDs across ALL active triggers
    all_ts, all_dirs, offsets = [], [], {}
    cursor = 0
    for c in codes:
        act = elig_by_code[c] & (sig_by_code[c] != 0)
        idx = np.where(act)[0]
        offsets[c] = (cursor, cursor + idx.size, idx)
        if idx.size > 0:
            all_ts.append(series_by_code[c].close_ts[idx])
            all_dirs.append(sig_by_code[c][idx])
        cursor += idx.size

    cluster_ids_by_code: dict[str, np.ndarray] = {c: np.full(series_by_code[c].n, -1, dtype=np.int64) for c in codes}
    total_unique_clusters = 0
    if all_ts:
        cids_flat = deduplicate_event_clusters(
            np.concatenate(all_ts),
            np.concatenate(all_dirs),
            cluster_window_sec=max(tf_sec * 4, 3600),
        )
        total_unique_clusters = int(np.unique(cids_flat).size)
        for c in codes:
            lo_o, hi_o, idx = offsets[c]
            if idx.size > 0:
                cluster_ids_by_code[c][idx] = cids_flat[lo_o:hi_o]

    # Multi-horizon summary across (3, 5, 8, 12)
    by_horizon: dict[str, Any] = {}
    perm_pvals_h: list[float] = []
    perm_keys_h: list[str] = []

    for h in horizons:
        per_sym_all: dict[str, float] = {}
        per_sym_ft: dict[str, float] = {}
        p_move_list, p_dir_list, n_sig_tot, n_ft_tot = [], [], 0, 0
        post_disp_list: list[float] = []

        for c in codes:
            lo, so = long_by_code[c], short_by_code[c]
            elig = elig_by_code[c]
            sig = sig_by_code[c]
            m_all = compute_signal_metrics(
                sig, lo, so, eligible_mask=elig, horizon=h, cluster_ids=cluster_ids_by_code[c]
            )
            # v5.4 [CE-7]: Strictly horizon-isolated hold_bars_by_h[h] for First-Trigger cooldown!
            hb_l = lo.hold_bars_by_h[h] if h in lo.hold_bars_by_h else lo.hold_bars
            hb_s = so.hold_bars_by_h[h] if h in so.hold_bars_by_h else so.hold_bars
            hb = np.where(sig == 1, hb_l, hb_s)
            ft_m = select_first_trigger_mask(np.where(elig, sig, 0), hb)
            sig_ft = np.where(ft_m, sig, 0).astype(np.int8)
            m_ft = compute_signal_metrics(sig_ft, lo, so, eligible_mask=elig, horizon=h)

            if m_all.n_signals > 0:
                per_sym_all[c] = m_all.mean_net_1t
                p_move_list.append(m_all.p_move)
                p_dir_list.append(m_all.p_dir_given_move)
                post_disp_list.append(m_all.median_post_disp_8_24)
            if m_ft.n_signals > 0:
                per_sym_ft[c] = m_ft.mean_net_1t
            n_sig_tot += m_all.n_signals
            n_ft_tot += m_ft.n_signals

        h_block: dict[str, Any] = {
            "n_signals_all": n_sig_tot,
            "n_signals_first_trigger": n_ft_tot,
            "mean_p_move": float(np.mean(p_move_list)) if p_move_list else 0.0,
            "mean_p_dir_given_move": float(np.mean(p_dir_list)) if p_dir_list else 0.5,
            "median_post_disp_8_24": float(np.median(post_disp_list)) if post_disp_list else 0.0,
            "robustness_all": summarize_cross_symbol_robustness(per_sym_all, per_sym_sector),
            "robustness_first_trigger": summarize_cross_symbol_robustness(per_sym_ft, per_sym_sector),
        }

        if run_permutation:
            perm = synchronized_circular_shift_test(
                sig_by_code,
                {c: long_by_code[c].net_ret_1t_by_h[h] for c in codes},
                {c: short_by_code[c].net_ret_1t_by_h[h] for c in codes},
                elig_by_code,
                symbol_timestamps={c: series_by_code[c].open_ts for c in codes},
                seam_mask_bars=2 * h,
                n_perms=n_perms,
                seed=seed + h,
            )
            h_block["permutation"] = asdict(perm)
            perm_pvals_h.append(perm.p_value)
            perm_keys_h.append(str(h))

        by_horizon[str(h)] = h_block

    if run_permutation and perm_pvals_h:
        qvals = benjamini_hochberg_fdr(perm_pvals_h)
        for key, qv in zip(perm_keys_h, qvals):
            by_horizon[key]["permutation"]["bh_q_value"] = float(qv)

    # Per-symbol causal volatility stratification at `eval_horizon` (v5.3 Audit Fix #6)
    strat = evaluate_matched_volatility_stratification(
        np.concatenate([feats_by_code[c].causal_vol_pct for c in codes]),
        np.concatenate([sig_by_code[c] for c in codes]),
        np.concatenate([baseline_by_code[c] for c in codes]),
        np.concatenate([long_by_code[c].net_ret_1t_by_h[eval_horizon] for c in codes]),
        np.concatenate([short_by_code[c].net_ret_1t_by_h[eval_horizon] for c in codes]),
        np.concatenate([elig_by_code[c] for c in codes]),
    )

    return {
        "total_unique_event_clusters": total_unique_clusters,
        "by_horizon": by_horizon,
        "matched_volatility_audit": {
            "eval_horizon": eval_horizon,
            "mh_pooled_excess_net_1t": strat.mh_pooled_excess_net_1t,
            "mh_pooled_flipped_excess": strat.mh_pooled_flipped_excess,
            "all_main_strata_pass": strat.all_main_strata_pass,
            "strata": [asdict(s) for s in strat.strata],
        },
    }


def run_step_a_2025_on_series_dict(
    series_by_code: dict[str, OHLCVSeries],
    *,
    timeframe: str,
    barrier: BarrierSpec = BARRIER_SYM_1_1,
    include_families: Sequence[str] = ALL_FAMILIES,
    entry_mode: str = "signal_close",
    eval_horizon: int = 8,
    horizons: tuple[int, ...] = HORIZONS,
    target_coverage: float = 0.10,
    n_folds: int = 3,
    backend: str = "logistic",
    sub_series_by_code: dict[str, OHLCVSeries] | None = None,
    data_cutoff: str | None = None,
) -> tuple[dict[str, Any], FrozenStepABundle]:
    """Run 2025-ONLY synchronized walk-forward Step A and build full-2025 FrozenStepABundle."""
    codes = sorted(series_by_code.keys())
    if not codes:
        raise ValueError("Empty series_by_code")

    tf_sec = series_by_code[codes[0]].tf_seconds
    warmup_bars_per_symbol: dict[str, int] = {}
    eval_bars_per_symbol: dict[str, int] = {}
    eval_close_mins: list[int] = []
    eval_close_maxs: list[int] = []
    eval_open_mins: list[int] = []
    eval_open_maxs: list[int] = []
    for c in codes:
        s = series_by_code[c]
        ew = np.asarray(s.eval_window_mask, dtype=bool) if s.eval_window_mask is not None else np.ones(s.n, dtype=bool)
        if not np.any(ew):
            raise DataBoundaryViolation(f"Symbol {c} has zero bars inside eval_window_mask!")
        warmup_bars_per_symbol[c] = int(np.sum(~ew))
        eval_bars_per_symbol[c] = int(np.sum(ew))
        eval_close_mins.append(int(s.close_ts[ew][0]))
        eval_close_maxs.append(int(s.close_ts[ew][-1]))
        eval_open_mins.append(int(s.open_ts[ew][0]))
        eval_open_maxs.append(int(s.open_ts[ew][-1]))

    # Strictly derive calendar walk-forward folds from OFFICIAL eval window (NEVER 2024 warmup prefix!)
    min_ts = min(eval_close_mins)
    max_ts = max(eval_close_maxs) + 1
    actual_min_open_ts = min(eval_open_mins)
    actual_max_open_ts = max(eval_open_maxs)

    feats_by_code, long_by_code, short_by_code = _prepare_symbol_features_and_outcomes(
        series_by_code,
        barrier=barrier,
        include_families=include_families,
        entry_mode=entry_mode,
        horizons=horizons,
        sub_series_by_code=sub_series_by_code,
    )

    ref_names = list(feats_by_code[codes[0]].names)
    ref_parity = feats_by_code[codes[0]].parity.copy()
    ma60_col_idx = ref_names.index("ma_slope_60_8") if "ma_slope_60_8" in ref_names else 0

    folds = build_calendar_walk_forward_folds(
        min_ts,
        max_ts,
        n_folds=n_folds,
        min_train_fraction=0.40,
        embargo_bars=MAX_HORIZON + 12,
        tf_seconds=tf_sec,
    )

    oof_a = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_b = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_3c = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_m60 = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_elig = {c: np.zeros(series_by_code[c].n, dtype=bool) for c in codes}
    oof_vol_pmove: list[float] = []
    oof_q_edges: list[float] = []
    fold_reports: list[dict[str, Any]] = []

    def _collect_pool(masks: dict[str, np.ndarray]) -> tuple[Any, ...]:
        Xs, lcs, lss, scs, sss, lws, sws, lgrs, sgrs, c1ls, c1ss, mfel, mael, mfes, maes = (
            [] for _ in range(15)
        )
        lc_h_map: dict[int, list[np.ndarray]] = {hh: [] for hh in horizons}
        sc_h_map: dict[int, list[np.ndarray]] = {hh: [] for hh in horizons}
        lgr_h_map: dict[int, list[np.ndarray]] = {hh: [] for hh in horizons}
        sgr_h_map: dict[int, list[np.ndarray]] = {hh: [] for hh in horizons}
        for c in codes:
            m = masks[c]
            if not np.any(m):
                continue
            ff, lo, so = feats_by_code[c], long_by_code[c], short_by_code[c]
            Xs.append(ff.values[m])
            lcs.append(lo.event_code[m])
            lss.append(lo.event_step[m])
            scs.append(so.event_code[m])
            sss.append(so.event_step[m])
            lws.append(lo.uniqueness_weight[m])
            sws.append(so.uniqueness_weight[m])
            lgrs.append(lo.gross_ret_sigma[m])
            sgrs.append(so.gross_ret_sigma[m])
            c1ls.append(lo.cost_1t_sigma[m])
            c1ss.append(so.cost_1t_sigma[m])
            for hh in horizons:
                lc_h_map[hh].append(lo.event_code_by_h[hh][m])
                sc_h_map[hh].append(so.event_code_by_h[hh][m])
                lgr_h_map[hh].append(lo.gross_ret_by_h[hh][m])
                sgr_h_map[hh].append(so.gross_ret_by_h[hh][m])
            mfel.append(lo.mfe_max_h[m])
            mael.append(lo.mae_max_h[m])
            mfes.append(so.mfe_max_h[m])
            maes.append(so.mae_max_h[m])

        def _cat(lst: list[np.ndarray]) -> np.ndarray:
            return np.concatenate(lst) if lst else np.empty(0)

        return (
            _cat(Xs),
            _cat(lcs),
            _cat(lss),
            _cat(scs),
            _cat(sss),
            _cat(lws),
            _cat(sws),
            _cat(lgrs),
            _cat(sgrs),
            _cat(c1ls),
            _cat(c1ss),
            {hh: _cat(lc_h_map[hh]) for hh in horizons},
            {hh: _cat(sc_h_map[hh]) for hh in horizons},
            {hh: _cat(lgr_h_map[hh]) for hh in horizons},
            {hh: _cat(sgr_h_map[hh]) for hh in horizons},
            _cat(mfel),
            _cat(mael),
            _cat(mfes),
            _cat(maes),
        )

    elig_all_by_code = {
        c: feats_by_code[c].valid_mask
        & feats_by_code[c].cost_floor_mask
        & long_by_code[c].fillable
        & short_by_code[c].fillable
        for c in codes
    }

    for fold in folds:
        tr_masks: dict[str, np.ndarray] = {}
        va_masks: dict[str, np.ndarray] = {}
        for c in codes:
            ser, lo, so = series_by_code[c], long_by_code[c], short_by_code[c]
            out_end = np.maximum(lo.outcome_end_ts, so.outcome_end_ts)
            tm, vm = build_fold_masks(ser.close_ts, out_end, fold)
            tr_masks[c] = tm & elig_all_by_code[c]
            va_masks[c] = vm & elig_all_by_code[c]

        pool = _collect_pool(tr_masks)
        if pool[0].size == 0:
            continue
        fitted = _fit_models_on_pool(
            *pool,
            ref_names=ref_names,
            ref_parity=ref_parity,
            ma60_col_idx=ma60_col_idx,
            barrier=barrier,
            eval_horizon=eval_horizon,
            target_coverage=target_coverage,
            backend=backend,
        )
        scored = _score_symbols_with_fitted(
            fitted,
            series_by_code,
            feats_by_code,
            long_by_code,
            short_by_code,
            va_masks,
            ma60_col_idx=ma60_col_idx,
            barrier=barrier,
            eval_horizon=eval_horizon,
        )

        f_a_rets, f_b_rets, f_m60_rets = [], [], []
        for c in codes:
            vm = va_masks[c]
            if not np.any(vm):
                continue
            oof_a[c][vm] = scored["track_a"][c][vm]
            oof_b[c][vm] = scored["track_b"][c][vm]
            oof_3c[c][vm] = scored["three_class"][c][vm]
            oof_m60[c][vm] = scored["ma60"][c][vm]
            oof_elig[c][vm] = True

            lo_h = long_by_code[c].net_ret_1t_by_h[eval_horizon][vm]
            so_h = short_by_code[c].net_ret_1t_by_h[eval_horizon][vm]
            sa = scored["track_a"][c][vm]
            sb = scored["track_b"][c][vm]
            sm = scored["ma60"][c][vm]
            if np.any(sa != 0):
                f_a_rets.append(np.where(sa[sa != 0] == 1, lo_h[sa != 0], so_h[sa != 0]))
                vp = scored["vol_pred_pmove"][c][vm][sa != 0]
                qe = scored["quantile_mfe_minus_mae"][c][vm][sa != 0]
                oof_vol_pmove.extend(vp[np.isfinite(vp)].tolist())
                oof_q_edges.extend(qe[np.isfinite(qe)].tolist())
            if np.any(sb != 0):
                f_b_rets.append(np.where(sb[sb != 0] == 1, lo_h[sb != 0], so_h[sb != 0]))
            if np.any(sm != 0):
                f_m60_rets.append(np.where(sm[sm != 0] == 1, lo_h[sm != 0], so_h[sm != 0]))

        fold_reports.append(
            {
                "fold_id": fold.fold_id,
                "n_kept_features": len(fitted["prep"].keep_names),
                "track_a_val_mean_1t": float(np.mean(np.concatenate(f_a_rets))) if f_a_rets else 0.0,
                "track_b_val_mean_1t": float(np.mean(np.concatenate(f_b_rets))) if f_b_rets else 0.0,
                "ma60_val_mean_1t": float(np.mean(np.concatenate(f_m60_rets))) if f_m60_rets else 0.0,
            }
        )

    # Aggregate OOF performance for ALL tracks
    agg_a = _aggregate_evaluation_block(
        oof_a, oof_m60, series_by_code, feats_by_code, long_by_code, short_by_code, oof_elig,
        horizons=horizons, eval_horizon=eval_horizon, run_permutation=False,
    )
    agg_b = _aggregate_evaluation_block(
        oof_b, oof_m60, series_by_code, feats_by_code, long_by_code, short_by_code, oof_elig,
        horizons=horizons, eval_horizon=eval_horizon, run_permutation=False,
    )
    agg_3c = _aggregate_evaluation_block(
        oof_3c, oof_m60, series_by_code, feats_by_code, long_by_code, short_by_code, oof_elig,
        horizons=horizons, eval_horizon=eval_horizon, run_permutation=False,
    )
    agg_m60 = _aggregate_evaluation_block(
        oof_m60, oof_m60, series_by_code, feats_by_code, long_by_code, short_by_code, oof_elig,
        horizons=horizons, eval_horizon=eval_horizon, run_permutation=False,
    )

    # Fit FULL-2025 FrozenStepABundle (zero 2026 exposure)
    full_pool = _collect_pool(elig_all_by_code)
    if full_pool[0].size == 0:
        raise RuntimeError("No eligible 2025 bars to fit FrozenStepABundle")
    full_fit = _fit_models_on_pool(
        *full_pool,
        ref_names=ref_names,
        ref_parity=ref_parity,
        ma60_col_idx=ma60_col_idx,
        barrier=barrier,
        eval_horizon=eval_horizon,
        target_coverage=target_coverage,
        backend=backend,
    )
    bundle = FrozenStepABundle(
        schema="self_learner_v5_5_frozen_bundle",
        timeframe=timeframe,
        barrier=barrier,
        include_families=tuple(include_families),
        entry_mode=entry_mode,
        eval_horizon=eval_horizon,
        horizons=horizons,
        target_coverage=target_coverage,
        backend=backend,
        codes=tuple(codes),
        ref_feature_names=tuple(ref_names),
        ref_parity=ref_parity,
        ma60_col_idx=ma60_col_idx,
        preprocessor=full_fit["prep"],
        track_a_model=full_fit["model_a"],
        track_b_model=full_fit["model_b"],
        three_class_model=full_fit["model_3c"],
        quantile_layer=full_fit["q_layer"],
        vol_move_baseline=full_fit["vol_base"],
        tau_abs_a=full_fit["tau_abs_a"],
        tau_diff_a=full_fit["tau_diff_a"],
        tau_abs_b=full_fit["tau_abs_b"],
        tau_diff_b=full_fit["tau_diff_b"],
        tau_abs_3c=full_fit["tau_abs_3c"],
        tau_diff_3c=full_fit["tau_diff_3c"],
        ma60_thr=full_fit["ma60_thr"],
        track_b_rules_text=full_fit["model_b"].export_rules_text(),
        data_cutoff=data_cutoff,
    )

    report = {
        "schema": "self_learner_v5_5_step_a_report",
        "timeframe": timeframe,
        "data_cutoff": data_cutoff,
        "actual_min_open_ts": actual_min_open_ts,
        "actual_max_open_ts": actual_max_open_ts,
        "warmup_bars_per_symbol": warmup_bars_per_symbol,
        "eval_bars_per_symbol": eval_bars_per_symbol,
        "subbar_5m_available_symbols": (
            sum(1 for c in codes if sub_series_by_code.get(c) is not None)
            if sub_series_by_code is not None
            else 0
        ),
        "barrier": asdict(barrier),
        "include_families": list(include_families),
        "entry_mode": entry_mode,
        "eval_horizon": eval_horizon,
        "backend": backend,
        "fold_reports": fold_reports,
        "honesty_diagnostics": {
            "vol_baseline_mean_pred_pmove_on_track_a": float(np.mean(oof_vol_pmove)) if oof_vol_pmove else 0.0,
            "quantile_mean_mfe_minus_mae_on_track_a": float(np.mean(oof_q_edges)) if oof_q_edges else 0.0,
        },
        "track_a": agg_a,
        "track_b": agg_b,
        "three_class": agg_3c,
        "ma60_baseline": agg_m60,
        "frozen_kept_features": list(bundle.preprocessor.keep_names),
        "track_b_rules_text": bundle.track_b_rules_text,
    }
    return report, bundle


def run_step_a_ablation_suite(
    series_by_code: dict[str, OHLCVSeries],
    *,
    timeframe: str,
    barrier: BarrierSpec = BARRIER_SYM_1_1,
    eval_horizon: int = 8,
    backend: str = "logistic",
    sub_series_by_code: dict[str, OHLCVSeries] | None = None,
    data_cutoff: str | None = None,
) -> dict[str, Any]:
    """Run full 2025-only ablation: ABC -> +D1..D4 -> Base(A..D) -> +E1..E4 -> +E5..E6 -> ALL(A..E) close/next_open."""
    configs = [
        ("ABC_signal_close", ("A", "B", "C"), "signal_close"),
        ("ABC_D1_signal_close", ("A", "B", "C", "D1"), "signal_close"),
        ("ABC_D2_signal_close", ("A", "B", "C", "D2"), "signal_close"),
        ("ABC_D3_signal_close", ("A", "B", "C", "D3"), "signal_close"),
        ("ABC_D4_signal_close", ("A", "B", "C", "D4"), "signal_close"),
        ("Base_ABCD_signal_close", BASE_ABCD_FAMILIES, "signal_close"),
        ("ABCD_E14_signal_close", BASE_ABCD_FAMILIES + ("E1", "E2", "E3", "E4"), "signal_close"),
        ("ABCD_E56_signal_close", BASE_ABCD_FAMILIES + ("E5", "E6"), "signal_close"),
        ("ALL_ABCDE_signal_close", ALL_FAMILIES, "signal_close"),
        ("ALL_ABCDE_next_open", ALL_FAMILIES, "next_open"),
    ]
    results: dict[str, Any] = {}
    bundles: dict[str, FrozenStepABundle] = {}
    for label, fams, emode in configs:
        rep, bnd = run_step_a_2025_on_series_dict(
            series_by_code,
            timeframe=timeframe,
            barrier=barrier,
            include_families=fams,
            entry_mode=emode,
            eval_horizon=eval_horizon,
            backend=backend,
            sub_series_by_code=sub_series_by_code,
            data_cutoff=data_cutoff,
        )
        results[label] = rep
        bundles[label] = bnd
    return {"ablation_reports": results, "bundles": bundles}


def run_step_b_2026_on_series_dict(
    bundle: FrozenStepABundle,
    series_2026_by_code: dict[str, OHLCVSeries],
    *,
    sub_series_2026_by_code: dict[str, OHLCVSeries] | None = None,
    eval_min_ts: int = DESIGN_2026_START_TS,
    eval_max_ts: int = DESIGN_2027_START_TS,
    n_perms: int = 1000,
    is_24x7: bool = False,
    seed: int = 20261203,
    data_cutoff: str | None = None,
) -> dict[str, Any]:
    """TRUE One-Shot Step B 2026 Exam: ZERO refitting, ZERO threshold changes (v5.4).

    Hard-masks scored evaluation bars exclusively to `eval_min_ts <= open_ts < eval_max_ts`
    (default `[2026-01-01, 2027-01-01)`) so neither 2025 warmup nor 2027+ bars can leak into Step B.
    """
    codes = sorted(series_2026_by_code.keys())
    feats_by_code, long_by_code, short_by_code = _prepare_symbol_features_and_outcomes(
        series_2026_by_code,
        barrier=bundle.barrier,
        include_families=bundle.include_families,
        entry_mode=bundle.entry_mode,
        horizons=bundle.horizons,
        sub_series_by_code=sub_series_2026_by_code,
    )
    if tuple(feats_by_code[codes[0]].names) != bundle.ref_feature_names:
        raise DataBoundaryViolation("2026 feature schema mismatch against FrozenStepABundle!")

    elig_by_code = {
        c: (series_2026_by_code[c].open_ts >= int(eval_min_ts))
        & (series_2026_by_code[c].open_ts < int(eval_max_ts))
        & (
            np.asarray(series_2026_by_code[c].eval_window_mask, dtype=bool)
            if series_2026_by_code[c].eval_window_mask is not None
            else np.ones(series_2026_by_code[c].n, dtype=bool)
        )
        & feats_by_code[c].valid_mask
        & feats_by_code[c].cost_floor_mask
        & long_by_code[c].fillable
        & short_by_code[c].fillable
        for c in codes
    }
    if not any(bool(np.any(m)) for m in elig_by_code.values()):
        raise DataBoundaryViolation("No eligible 2026 bars found >= eval_min_ts for Step B exam!")
    fitted_view = {
        "prep": bundle.preprocessor,
        "model_a": bundle.track_a_model,
        "model_b": bundle.track_b_model,
        "model_3c": bundle.three_class_model,
        "q_layer": bundle.quantile_layer,
        "vol_base": bundle.vol_move_baseline,
        "tau_abs_a": bundle.tau_abs_a,
        "tau_diff_a": bundle.tau_diff_a,
        "tau_abs_b": bundle.tau_abs_b,
        "tau_diff_b": bundle.tau_diff_b,
        "tau_abs_3c": bundle.tau_abs_3c,
        "tau_diff_3c": bundle.tau_diff_3c,
        "ma60_thr": bundle.ma60_thr,
    }
    scored = _score_symbols_with_fitted(
        fitted_view,
        series_2026_by_code,
        feats_by_code,
        long_by_code,
        short_by_code,
        elig_by_code,
        ma60_col_idx=bundle.ma60_col_idx,
        barrier=bundle.barrier,
        eval_horizon=bundle.eval_horizon,
    )

    agg_a = _aggregate_evaluation_block(
        scored["track_a"], scored["ma60"], series_2026_by_code, feats_by_code, long_by_code, short_by_code, elig_by_code,
        horizons=bundle.horizons, eval_horizon=bundle.eval_horizon, run_permutation=True, n_perms=n_perms, seed=seed,
    )
    agg_b = _aggregate_evaluation_block(
        scored["track_b"], scored["ma60"], series_2026_by_code, feats_by_code, long_by_code, short_by_code, elig_by_code,
        horizons=bundle.horizons, eval_horizon=bundle.eval_horizon, run_permutation=True, n_perms=n_perms, seed=seed + 100,
    )
    agg_3c = _aggregate_evaluation_block(
        scored["three_class"], scored["ma60"], series_2026_by_code, feats_by_code, long_by_code, short_by_code, elig_by_code,
        horizons=bundle.horizons, eval_horizon=bundle.eval_horizon, run_permutation=False,
    )
    agg_m60 = _aggregate_evaluation_block(
        scored["ma60"], scored["ma60"], series_2026_by_code, feats_by_code, long_by_code, short_by_code, elig_by_code,
        horizons=bundle.horizons, eval_horizon=bundle.eval_horizon, run_permutation=False,
    )

    # D-75 Order-Time-Known Major-Break Flat A/B Control on Track A
    d75_per_sym_net_1t: dict[str, float] = {}
    d75_forced_fracs: list[float] = []
    for c in codes:
        ser = series_2026_by_code[c]
        ctrl_l = evaluate_major_break_flat_control(ser, long_by_code[c], is_24x7=is_24x7)
        ctrl_s = evaluate_major_break_flat_control(ser, short_by_code[c], is_24x7=is_24x7)
        sig = scored["track_a"][c]
        ok = elig_by_code[c] & (sig != 0) & np.where(sig == 1, ctrl_l["allowed_mask"], ctrl_s["allowed_mask"])
        if np.any(ok):
            n1 = np.where(sig[ok] == 1, ctrl_l["net_ret_1t_sigma"][ok], ctrl_s["net_ret_1t_sigma"][ok])
            ff = np.where(sig[ok] == 1, ctrl_l["forced_flat_mask"][ok], ctrl_s["forced_flat_mask"][ok])
            fin = n1[np.isfinite(n1)]
            if fin.size > 0:
                d75_per_sym_net_1t[c] = float(np.mean(fin))
                d75_forced_fracs.append(float(np.mean(ff)))

    per_sym_sector = {c: series_2026_by_code[c].cost_spec.sector for c in codes}
    return {
        "schema": "self_learner_v5_5_step_b_2026_exam",
        "timeframe": bundle.timeframe,
        "data_cutoff": data_cutoff,
        "frozen_step_a_data_cutoff": bundle.data_cutoff,
        "eval_min_ts": int(eval_min_ts),
        "eval_max_ts": int(eval_max_ts),
        "barrier": asdict(bundle.barrier),
        "include_families": list(bundle.include_families),
        "entry_mode": bundle.entry_mode,
        "eval_horizon": bundle.eval_horizon,
        "backend": bundle.backend,
        "track_a": agg_a,
        "track_b": agg_b,
        "three_class": agg_3c,
        "ma60_baseline": agg_m60,
        "d75_major_break_flat_control": {
            "mean_forced_flat_fraction": float(np.mean(d75_forced_fracs)) if d75_forced_fracs else 0.0,
            "robustness_1t": summarize_cross_symbol_robustness(d75_per_sym_net_1t, per_sym_sector),
        },
    }


def _resolve_barriers(barrier_arg: str) -> list[BarrierSpec]:
    if barrier_arg == "sym_1_1":
        return [BARRIER_SYM_1_1]
    if barrier_arg == "clean_15_075":
        return [BARRIER_CLEAN_15_075]
    if barrier_arg == "both":
        return [BARRIER_SYM_1_1, BARRIER_CLEAN_15_075]
    raise ValueError(f"Unknown barrier spec '{barrier_arg}'")


def _resolve_families(families_arg: str) -> tuple[str, ...]:
    s = families_arg.strip()
    if s == "all_abcde":
        return ALL_FAMILIES
    if s == "base_abcd":
        return BASE_ABCD_FAMILIES
    parts = tuple(p.strip() for p in s.split(",") if p.strip())
    if not parts:
        raise ValueError("Empty --families specification")
    invalid = [p for p in parts if p not in ALL_FAMILIES]
    if invalid:
        raise ValueError(f"Unknown feature families: {invalid}. Allowed: {ALL_FAMILIES}")
    return parts


def _load_optional_subbar_dict(
    codes: Sequence[str],
    *,
    allow_2026: bool,
    frozen_manifest_sha: str | None,
    data_cutoff: str,
    cost_specs: dict[str, Any],
    warmup_bars: int,
) -> dict[str, OHLCVSeries] | None:
    """Load 5m sub-bars per symbol, gracefully returning None for symbols lacking 2025 5m history."""
    out: dict[str, OHLCVSeries] = {}
    for code in codes:
        try:
            out[code] = load_guarded_series(
                code,
                "5m",
                allow_2026=allow_2026,
                frozen_manifest_sha=frozen_manifest_sha,
                data_cutoff=data_cutoff,
                cost_specs=cost_specs,
                warmup_bars=warmup_bars,
            )
        except (DataBoundaryViolation, FileNotFoundError):
            continue
    return out if out else None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Self-Learning Quant Engine v5.5 CLI")
    parser.add_argument(
        "--mode",
        choices=("selftest", "step_a_2025", "step_b_2026_frozen", "forward_xray"),
        required=True,
    )
    parser.add_argument("--timeframes", default="30m,60m")
    parser.add_argument("--backend", choices=("logistic", "hgb"), default="logistic")
    parser.add_argument("--barrier", choices=("sym_1_1", "clean_15_075", "both"), default="sym_1_1")
    parser.add_argument("--families", default="all_abcde", help="'all_abcde', 'base_abcd', or comma list e.g. 'A,B,C,D1,E1'")
    parser.add_argument("--entry-mode", choices=("signal_close", "next_open"), default="signal_close")
    parser.add_argument("--eval-horizon", type=int, choices=(3, 5, 8, 12), default=8)
    parser.add_argument(
        "--warmup-bars",
        type=int,
        default=MAX_WARMUP_BARS,
        help=f"Read-only pre-window indicator warmup bars in [0, {MAX_WARMUP_BARS}]",
    )
    parser.add_argument("--run-ablation", action="store_true")
    parser.add_argument(
        "--data-cutoff",
        default=None,
        help="Mandatory pinned data cutoff (e.g. '2025-12-31 23:59:59' or '2026-12-03 15:00:00', Iron Rule 7)",
    )
    parser.add_argument("--frozen-manifest", default=None)
    parser.add_argument("--incubator-dir", default=None, help="Directory of incubator forward JSON ledgers")
    parser.add_argument(
        "--min-freeze-date",
        default=None,
        help="Mandatory minimum forward freeze date (e.g. '2026-11-09') for forward_xray",
    )
    parser.add_argument("--ts-anchor", choices=("open", "close"), default="open")
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--n-perms", type=int, default=1000)
    args = parser.parse_args(argv)

    if args.mode == "selftest":
        import unittest

        suite = unittest.defaultTestLoader.discover(
            str(Path(__file__).resolve().parent / "tests"), pattern="test_*.py"
        )
        res = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if res.wasSuccessful() else 1

    if not args.data_cutoff or not str(args.data_cutoff).strip():
        raise ValueError("--data-cutoff is mandatory for real-data runs (Constitution Iron Rule 7)")

    if args.mode == "step_a_2025":
        if not args.out_dir:
            raise ValueError("--out-dir is required for step_a_2025")
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        cost_specs = load_cost_specs()
        tfs = [t.strip() for t in args.timeframes.split(",") if t.strip()]
        barriers = _resolve_barriers(args.barrier)
        fams = _resolve_families(args.families)
        summary: dict[str, Any] = {
            "schema": "self_learner_v5_5_step_a_summary",
            "data_cutoff": args.data_cutoff,
            "warmup_bars": int(args.warmup_bars),
            "runs": {},
        }
        codes_sorted = sorted(cost_specs.keys())
        for tf in tfs:
            s_dict = {
                code: load_guarded_series(
                    code,
                    tf,
                    allow_2026=False,
                    data_cutoff=args.data_cutoff,
                    cost_specs=cost_specs,
                    warmup_bars=args.warmup_bars,
                )
                for code in codes_sorted
            }
            sub_dict = (
                _load_optional_subbar_dict(
                    codes_sorted,
                    allow_2026=False,
                    frozen_manifest_sha=None,
                    data_cutoff=args.data_cutoff,
                    cost_specs=cost_specs,
                    warmup_bars=0,
                )
                if tf in ("15m", "30m", "60m")
                else None
            )
            for bar_spec in barriers:
                key = f"{tf}__{bar_spec.name}"
                sub_out = out_dir / tf / bar_spec.name
                sub_out.mkdir(parents=True, exist_ok=True)
                if args.run_ablation:
                    ab = run_step_a_ablation_suite(
                        s_dict,
                        timeframe=tf,
                        barrier=bar_spec,
                        eval_horizon=args.eval_horizon,
                        backend=args.backend,
                        sub_series_by_code=sub_dict,
                        data_cutoff=args.data_cutoff,
                    )
                    ab_summary: dict[str, Any] = {}
                    for lbl, rep in ab["ablation_reports"].items():
                        mpath = save_frozen_step_a_bundle(ab["bundles"][lbl], sub_out / lbl, prefix=f"step_a_{tf}_{lbl}")
                        (sub_out / lbl / f"step_a_{tf}_{lbl}_report.json").write_text(
                            json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8"
                        )
                        ab_summary[lbl] = {
                            "frozen_manifest": str(mpath),
                            "track_a_eval_h": rep["track_a"]["by_horizon"][str(args.eval_horizon)],
                        }
                    summary["runs"][key] = {"mode": "ablation", "variants": ab_summary}
                else:
                    rep, bundle = run_step_a_2025_on_series_dict(
                        s_dict,
                        timeframe=tf,
                        barrier=bar_spec,
                        include_families=fams,
                        entry_mode=args.entry_mode,
                        eval_horizon=args.eval_horizon,
                        backend=args.backend,
                        sub_series_by_code=sub_dict,
                        data_cutoff=args.data_cutoff,
                    )
                    mpath = save_frozen_step_a_bundle(bundle, sub_out, prefix=f"step_a_{tf}_{bar_spec.name}")
                    (sub_out / f"step_a_{tf}_{bar_spec.name}_report.json").write_text(
                        json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8"
                    )
                    summary["runs"][key] = {
                        "mode": "single",
                        "families": list(fams),
                        "entry_mode": args.entry_mode,
                        "frozen_manifest": str(mpath),
                        "track_a_eval_h": rep["track_a"]["by_horizon"][str(args.eval_horizon)],
                    }
        (out_dir / "step_a_summary.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return 0

    if args.mode == "step_b_2026_frozen":
        if not args.frozen_manifest or not args.out_dir:
            raise DataBoundaryViolation("--frozen-manifest and --out-dir are required for step_b_2026_frozen")
        bundle, msha = load_verified_frozen_bundle(Path(args.frozen_manifest))
        cost_specs = load_cost_specs()
        s26_dict: dict[str, OHLCVSeries] = {}
        for code in bundle.codes:
            s26_dict[code] = load_guarded_series(
                code,
                bundle.timeframe,
                allow_2026=True,
                frozen_manifest_sha=msha,
                data_cutoff=args.data_cutoff,
                cost_specs=cost_specs,
                warmup_bars=args.warmup_bars,
            )
        sub26 = (
            _load_optional_subbar_dict(
                bundle.codes,
                allow_2026=True,
                frozen_manifest_sha=msha,
                data_cutoff=args.data_cutoff,
                cost_specs=cost_specs,
                warmup_bars=0,
            )
            if bundle.timeframe in ("15m", "30m", "60m")
            else None
        )
        exam = run_step_b_2026_on_series_dict(
            bundle,
            s26_dict,
            sub_series_2026_by_code=sub26,
            n_perms=args.n_perms,
            data_cutoff=args.data_cutoff,
        )
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"step_b_2026_{bundle.timeframe}_{bundle.barrier.name}_exam.json"
        out_path.write_text(json.dumps(exam, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Step B 2026 exam written to {out_path} (verified manifest SHA={msha[:12]})")
        return 0

    if args.mode == "forward_xray":
        if not args.incubator_dir or not args.min_freeze_date or not args.out_dir:
            raise ValueError(
                "--incubator-dir, --min-freeze-date, and --out-dir are required for forward_xray"
            )
        inc_dir = Path(args.incubator_dir)
        if not inc_dir.is_dir():
            raise FileNotFoundError(f"Incubator directory not found: {inc_dir}")
        min_freeze_ts = int(epoch_shanghai_wall_clock(f"{str(args.min_freeze_date).strip()[:10]} 00:00:00"))
        cost_specs = load_cost_specs()

        all_trades = []
        per_file_locks: dict[str, Any] = {}
        for jf in sorted(inc_dir.glob("*.json")):
            tr_list, lk = parse_incubator_json_guarded(
                jf, min_freeze_ts=min_freeze_ts, ts_anchor=args.ts_anchor
            )
            per_file_locks[jf.name] = lk
            all_trades.extend(tr_list)

        series_cache: dict[tuple[str, str], OHLCVSeries | None] = {}

        def _provider(code: str, tf: str) -> OHLCVSeries | None:
            key = (code, tf)
            if key not in series_cache:
                try:
                    series_cache[key] = load_forward_diagnostic_series(
                        code, tf, data_cutoff=args.data_cutoff, cost_specs=cost_specs
                    )
                except (KeyError, FileNotFoundError, DataBoundaryViolation):
                    series_cache[key] = None
            return series_cache[key]

        xray_rep = analyze_forward_trades_on_series(
            all_trades, _provider, min_freeze_ts=min_freeze_ts
        )
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": "self_learner_v5_4_forward_xray_report",
            "data_cutoff": args.data_cutoff,
            "min_freeze_date": args.min_freeze_date,
            "min_freeze_ts": min_freeze_ts,
            "ts_anchor": args.ts_anchor,
            "per_file_lock_stats": per_file_locks,
            "xray": xray_rep,
        }
        out_path = out_dir / "forward_xray_report.json"
        out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Forward X-Ray written to {out_path} (analyzed={xray_rep['analyzed_count']})")
        return 0

    raise ValueError(f"Unsupported mode: {args.mode}")


if __name__ == "__main__":
    raise SystemExit(main())
