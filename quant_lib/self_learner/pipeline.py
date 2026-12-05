"""End-to-End Checkpointed Self-Learning Pipeline Orchestrator (v5.6 — Cross-Market Final).

v5.6 Finalization:
- Dual-backend Step A (`--backend both`, default): runs `logistic` (linear) and `hgb` (depth-3
  nonlinear multi-MA resonance) side-by-side on identical folds with `logistic_vs_hgb_comparison`.
- Configurable `--train-start-year` (default `2025`, Constitution Iron Rule 8; `< 2025` requires
  explicit `--allow-pre2025-train` confirmation; Step A ALWAYS hard-blocks `>= 2026-01-01`).
- Adds `--mode zero_shot_oob` for zero-refit cross-symbol / cross-market evaluation (unseen
  domestic futures, external CSV/Parquet, or local MT4 SQLite) with exact symmetric `s_sym`
  quintile monotonicity & coverage diagnostics.
- Uses standalone `FeatureFrame.ma60_slope_8` for `MA60` baseline (decoupled from Family A),
  and warms `5m` sub-bars with `>= 120` prefix bars so day-0 limit-lock anchors are intact.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

import joblib
import numpy as np
from scipy.stats import spearmanr

from e08_backtest.core_v1.data import UNIVERSE_INSTRUMENTS
from e08_backtest.core_v1.timeline import epoch_shanghai_wall_clock, format_wall_clock_iso

from .data_guard import (
    DESIGN_2025_START_TS,
    DESIGN_2026_START_TS,
    DESIGN_2027_START_TS,
    MAX_WARMUP_BARS,
    MT4_2025_START_UTC,
    MT4_2025H2_START_UTC,
    MT4_DEFAULT_SPECS,
    MT4_FORBIDDEN_TRAIN_SYMBOLS,
    DataBoundaryViolation,
    OHLCVSeries,
    build_calendar_walk_forward_folds,
    build_fold_masks,
    load_cost_specs,
    load_external_ohlc_series,
    load_forward_diagnostic_series,
    load_guarded_series,
    load_mt4_sqlite_series,
    normalize_code,
    parse_external_file_symbol_and_tf,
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
    train_start_year: int = 2025


def save_frozen_step_a_bundle(bundle: FrozenStepABundle, out_dir: Path, prefix: str = "frozen") -> Path:
    """Serialize FrozenStepABundle + SHA256-tamper-checked manifest JSON."""
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = out_dir / f"{prefix}_bundle.joblib"
    joblib.dump(bundle, bundle_path, compress=3)
    bundle_sha = compute_file_sha256(bundle_path)

    manifest_core = {
        "schema": bundle.schema,
        "timeframe": bundle.timeframe,
        "train_start_year": int(bundle.train_start_year),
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
    ma60_tr: np.ndarray,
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

    _ = ma60_col_idx
    fin_m60 = ma60_tr[np.isfinite(ma60_tr)]
    ma60_thr = float(np.quantile(np.abs(fin_m60), max(0.0, 1.0 - target_coverage))) if fin_m60.size > 0 else float("inf")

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


def _parse_cutoff_utc_excl(cutoff_text: str) -> int:
    """Parse `--data-cutoff` into an exclusive UTC upper epoch bound (`< cutoff_utc_excl`)."""
    txt = str(cutoff_text).strip()
    if len(txt) == 10 and txt[4] == "-" and txt[7] == "-":
        d = dt.date.fromisoformat(txt)
        return int(dt.datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=dt.timezone.utc).timestamp()) + 1
    parsed = dt.datetime.fromisoformat(txt)
    if parsed.tzinfo is not None:
        parsed_utc = parsed.astimezone(dt.timezone.utc)
    else:
        parsed_utc = parsed.replace(tzinfo=dt.timezone.utc)
    return int(parsed_utc.timestamp()) + 1


def _build_decision_elig_mask(
    series: OHLCVSeries,
    ff: FeatureFrame,
    *,
    entry_mode: str,
    max_horizon: int = MAX_HORIZON,
) -> np.ndarray:
    """Strictly bar-t close-known decision eligibility (ZERO bar t+1 fillability peek)."""
    n = series.n
    ew = (
        np.asarray(series.eval_window_mask, dtype=bool)
        if series.eval_window_mask is not None
        else np.ones(n, dtype=bool)
    )
    idx = np.arange(n, dtype=np.int64)
    elig = ew & ff.valid_mask & ff.cost_floor_mask & (idx < (n - int(max_horizon)))
    if entry_mode == "signal_close":
        elig = elig & (~series.is_limit_lock)
    return elig


def _filter_exec_signals(raw_sig: np.ndarray, lo: Any, so: Any) -> np.ndarray:
    """Filter bar-t close decisions by single-side bar-(t+1) fillability without erasing opposite-side fills."""
    return np.where(
        raw_sig == 1,
        np.where(lo.fillable, 1, 0),
        np.where(raw_sig == -1, np.where(so.fillable, -1, 0), 0),
    ).astype(np.int8)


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
    out_raw_a: dict[str, np.ndarray] = {}
    out_raw_b: dict[str, np.ndarray] = {}
    out_raw_3c: dict[str, np.ndarray] = {}
    out_raw_m60: dict[str, np.ndarray] = {}
    out_s_sym_a: dict[str, np.ndarray] = {}
    out_vol_pmove: dict[str, np.ndarray] = {}
    out_q_edge: dict[str, np.ndarray] = {}

    for code in sorted(series_by_code.keys()):
        n = series_by_code[code].n
        raw_a = np.zeros(n, dtype=np.int8)
        raw_b = np.zeros(n, dtype=np.int8)
        raw_3c = np.zeros(n, dtype=np.int8)
        raw_m60 = np.zeros(n, dtype=np.int8)
        s_sym_a = np.full(n, np.nan, dtype=np.float64)
        v_pm = np.full(n, np.nan, dtype=np.float64)
        q_ed = np.full(n, np.nan, dtype=np.float64)

        m = masks_by_code[code]
        lo = long_by_code[code]
        so = short_by_code[code]
        if np.any(m):
            ff = feats_by_code[code]
            X_ev = prep.transform(ff.values[m])
            X_ev_ref = X_ev * prep.keep_parity.astype(np.float64)
            # v5.7: Strictly bar-t close-known ex-ante cost (NEVER peeks o[t+1] in next_open mode!)
            c1_ex_l = lo.exante_cost_1t_sigma[m]
            c1_ex_s = so.exante_cost_1t_sigma[m]

            ga_l, _ = model_a.predict_net_edge(
                X_ev, horizon=eval_horizon, tp_mult=barrier.tp_mult, sl_mult=barrier.sl_mult, cost_sigma=c1_ex_l
            )
            ga_s, _ = model_a.predict_net_edge(
                X_ev_ref, horizon=eval_horizon, tp_mult=barrier.tp_mult, sl_mult=barrier.sl_mult, cost_sigma=c1_ex_s
            )
            dec_a = apply_symmetric_double_gate(
                ga_l, ga_s, tau_abs=fitted["tau_abs_a"], tau_diff=fitted["tau_diff_a"]
            )
            raw_a[m] = dec_a.signal
            s_sym_a[m] = dec_a.s_sym

            gb_l = model_b.predict(X_ev)
            gb_s = model_b.predict(X_ev_ref)
            dec_b = apply_symmetric_double_gate(
                gb_l, gb_s, tau_abs=fitted["tau_abs_b"], tau_diff=fitted["tau_diff_b"]
            )
            raw_b[m] = dec_b.signal

            g3_l = model_3c.predict_net_edge(
                X_ev, tp_mult=barrier.tp_mult, sl_mult=barrier.sl_mult, cost_sigma=c1_ex_l
            )
            g3_s = model_3c.predict_net_edge(
                X_ev_ref, tp_mult=barrier.tp_mult, sl_mult=barrier.sl_mult, cost_sigma=c1_ex_s
            )
            dec_3c = apply_symmetric_double_gate(
                g3_l, g3_s, tau_abs=fitted["tau_abs_3c"], tau_diff=fitted["tau_diff_3c"]
            )
            raw_3c[m] = dec_3c.signal

            m60_v = ff.ma60_slope_8[m] if ff.ma60_slope_8 is not None else ff.values[m, ma60_col_idx]
            thr = fitted["ma60_thr"]
            raw_m60[m] = np.where(m60_v > thr, 1, np.where(m60_v < -thr, -1, 0)).astype(np.int8)

            v_pm[m] = vol_base.predict_move_prob(X_ev)
            qm_l, qae_l = q_layer.predict(X_ev)
            qm_s, qae_s = q_layer.predict(X_ev_ref)
            q_ed[m] = np.where(dec_a.signal == 1, qm_l - qae_l, np.where(dec_a.signal == -1, qm_s - qae_s, np.nan))

        out_raw_a[code] = raw_a
        out_raw_b[code] = raw_b
        out_raw_3c[code] = raw_3c
        out_raw_m60[code] = raw_m60
        out_sig_a[code] = _filter_exec_signals(raw_a, lo, so)
        out_sig_b[code] = _filter_exec_signals(raw_b, lo, so)
        out_sig_3c[code] = _filter_exec_signals(raw_3c, lo, so)
        out_sig_m60[code] = _filter_exec_signals(raw_m60, lo, so)
        out_s_sym_a[code] = s_sym_a
        out_vol_pmove[code] = v_pm
        out_q_edge[code] = q_ed

    return {
        "track_a": out_sig_a,
        "track_b": out_sig_b,
        "three_class": out_sig_3c,
        "ma60": out_sig_m60,
        "raw_track_a": out_raw_a,
        "raw_track_b": out_raw_b,
        "raw_three_class": out_raw_3c,
        "raw_ma60": out_raw_m60,
        "s_sym_a": out_s_sym_a,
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
    n_folds: int | None = None,
    backend: str = "logistic",
    sub_series_by_code: dict[str, OHLCVSeries] | None = None,
    data_cutoff: str | None = None,
    train_start_year: int = 2025,
    train_end_year: int | None = None,
) -> tuple[dict[str, Any], FrozenStepABundle]:
    """Run synchronized walk-forward Step A (default 2025; >= 2026 strictly excluded) and freeze bundle.

    Enforces MT4 Protocol Iron Red Lines 2 & 3 at function entry:
    - `USDCNH` is physically blacklisted from any trend training pool.
    - Domestic futures & MT4 global symbols can NEVER be pooled in the same Step A fit.
    """
    codes = sorted(series_by_code.keys())
    if not codes:
        raise ValueError("Empty series_by_code")
    if any(normalize_code(c).upper() in MT4_FORBIDDEN_TRAIN_SYMBOLS for c in codes):
        raise DataBoundaryViolation(
            "USDCNH is strictly forbidden in trend training pools (MT4 Protocol Iron Red Line 2)!"
        )
    mt4_syms = [c for c in codes if normalize_code(c).upper() in MT4_DEFAULT_SPECS]
    is_mt4_pool = bool(mt4_syms)
    if is_mt4_pool and len(mt4_syms) < len(codes):
        dom_syms = [c for c in codes if c not in mt4_syms]
        raise DataBoundaryViolation(
            f"Cross-market pooling forbidden (MT4 Protocol Iron Red Line 3): cannot mix MT4 {mt4_syms} with domestic {dom_syms} in Step A!"
        )
    eff_end_year = (2024 if is_mt4_pool else 2025) if train_end_year is None else int(train_end_year)
    if not (int(train_start_year) <= eff_end_year <= 2025):
        raise DataBoundaryViolation(
            f"Invalid Step A year span [{train_start_year}, {eff_end_year}] (must satisfy start <= end <= 2025)"
        )
    use_n_folds = (4 if (eff_end_year - int(train_start_year)) >= 2 else 3) if n_folds is None else int(n_folds)

    tf_sec = series_by_code[codes[0]].tf_seconds
    warmup_bars_per_symbol: dict[str, int] = {}
    eval_bars_per_symbol: dict[str, int] = {}
    actual_min_open_ts_per_symbol: dict[str, int] = {}
    actual_max_open_ts_per_symbol: dict[str, int] = {}
    actual_eval_span_per_symbol: dict[str, dict[str, Any]] = {}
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
        s_min_o = int(s.open_ts[ew][0])
        s_max_o = int(s.open_ts[ew][-1])
        actual_min_open_ts_per_symbol[c] = s_min_o
        actual_max_open_ts_per_symbol[c] = s_max_o
        actual_eval_span_per_symbol[c] = {
            "start_open_ts": s_min_o,
            "end_open_ts": s_max_o,
            "start_iso": format_wall_clock_iso(s_min_o),
            "end_iso": format_wall_clock_iso(s_max_o),
            "warmup_bars": warmup_bars_per_symbol[c],
            "eval_bars": eval_bars_per_symbol[c],
        }
        eval_close_mins.append(int(s.close_ts[ew][0]))
        eval_close_maxs.append(int(s.close_ts[ew][-1]))
        eval_open_mins.append(s_min_o)
        eval_open_maxs.append(s_max_o)

    # Strictly derive calendar walk-forward folds from OFFICIAL eval window (NEVER 2024 warmup prefix!)
    min_ts = min(eval_close_mins)
    max_ts = max(eval_close_maxs) + 1
    actual_min_open_ts = min(eval_open_mins)
    actual_max_open_ts = max(eval_open_maxs)

    # v5.7.1 Function-level boundary hard-lock (guards direct API callers against pre-start, >=2026, or MT4 C3+ leakage)
    if is_mt4_pool:
        req_min_ts = int(dt.datetime(int(train_start_year), 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
        req_max_ts = MT4_2025H2_START_UTC if eff_end_year == 2025 else int(
            dt.datetime(eff_end_year + 1, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp()
        )
    else:
        req_min_ts = int(epoch_shanghai_wall_clock(f"{int(train_start_year)}-01-01 00:00:00"))
        req_max_ts = DESIGN_2026_START_TS if eff_end_year >= 2025 else int(
            epoch_shanghai_wall_clock(f"{eff_end_year + 1}-01-01 00:00:00")
        )
    if actual_min_open_ts < req_min_ts or actual_max_open_ts >= req_max_ts:
        raise DataBoundaryViolation(
            f"Step A series open_ts [{actual_min_open_ts}, {actual_max_open_ts}] violates "
            f"[{req_min_ts}, {req_max_ts}) for [{train_start_year}, {eff_end_year}]"
        )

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
        n_folds=use_n_folds,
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
        Xs, lcs, lss, scs, sss, lws, sws, lgrs, sgrs, c1ls, c1ss, mfel, mael, mfes, maes, m60s = (
            [] for _ in range(16)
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
            c1ls.append(lo.exante_cost_1t_sigma[m])
            c1ss.append(so.exante_cost_1t_sigma[m])
            for hh in horizons:
                lc_h_map[hh].append(lo.event_code_by_h[hh][m])
                sc_h_map[hh].append(so.event_code_by_h[hh][m])
                lgr_h_map[hh].append(lo.gross_ret_by_h[hh][m])
                sgr_h_map[hh].append(so.gross_ret_by_h[hh][m])
            mfel.append(lo.mfe_max_h[m])
            mael.append(lo.mae_max_h[m])
            mfes.append(so.mfe_max_h[m])
            maes.append(so.mae_max_h[m])
            m60s.append(ff.ma60_slope_8[m] if ff.ma60_slope_8 is not None else ff.values[m, ma60_col_idx])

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
            _cat(m60s),
        )

    # v5.7: Physical decoupling of bar-t close decision eligibility vs paired training fillability
    decision_elig_by_code = {
        c: _build_decision_elig_mask(series_by_code[c], feats_by_code[c], entry_mode=entry_mode)
        for c in codes
    }
    train_elig_by_code = {
        c: decision_elig_by_code[c] & long_by_code[c].fillable & short_by_code[c].fillable
        for c in codes
    }

    for fold in folds:
        tr_masks: dict[str, np.ndarray] = {}
        va_masks: dict[str, np.ndarray] = {}
        for c in codes:
            ser, lo, so = series_by_code[c], long_by_code[c], short_by_code[c]
            out_end = np.maximum(lo.outcome_end_ts, so.outcome_end_ts)
            tm, vm = build_fold_masks(ser.close_ts, out_end, fold)
            tr_masks[c] = tm & train_elig_by_code[c]
            va_masks[c] = vm & decision_elig_by_code[c]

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
    full_pool = _collect_pool(train_elig_by_code)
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
        schema="self_learner_v5_7_frozen_bundle",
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
        train_start_year=int(train_start_year),
    )

    report = {
        "schema": "self_learner_v5_7_step_a_report",
        "timeframe": timeframe,
        "train_start_year": int(train_start_year),
        "n_folds": use_n_folds,
        "data_cutoff": data_cutoff,
        "actual_min_open_ts": actual_min_open_ts,
        "actual_max_open_ts": actual_max_open_ts,
        "train_symbols": list(codes),
        "actual_min_open_ts_per_symbol": actual_min_open_ts_per_symbol,
        "actual_max_open_ts_per_symbol": actual_max_open_ts_per_symbol,
        "actual_eval_span_per_symbol": actual_eval_span_per_symbol,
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


def run_step_a_both_backends_on_series_dict(
    series_by_code: dict[str, OHLCVSeries],
    *,
    timeframe: str,
    barrier: BarrierSpec = BARRIER_SYM_1_1,
    include_families: Sequence[str] = ALL_FAMILIES,
    entry_mode: str = "signal_close",
    eval_horizon: int = 8,
    horizons: tuple[int, ...] = HORIZONS,
    target_coverage: float = 0.10,
    n_folds: int | None = None,
    sub_series_by_code: dict[str, OHLCVSeries] | None = None,
    data_cutoff: str | None = None,
    train_start_year: int = 2025,
    train_end_year: int | None = None,
) -> dict[str, Any]:
    """Run BOTH `logistic` (linear) and `hgb` (nonlinear depth-3 tree) side-by-side on identical folds."""
    reports: dict[str, dict[str, Any]] = {}
    bundles: dict[str, FrozenStepABundle] = {}
    comparison: dict[str, Any] = {}
    eh_key = str(eval_horizon)
    for bk in ("logistic", "hgb"):
        rep, bnd = run_step_a_2025_on_series_dict(
            series_by_code,
            timeframe=timeframe,
            barrier=barrier,
            include_families=include_families,
            entry_mode=entry_mode,
            eval_horizon=eval_horizon,
            horizons=horizons,
            target_coverage=target_coverage,
            n_folds=n_folds,
            backend=bk,
            sub_series_by_code=sub_series_by_code,
            data_cutoff=data_cutoff,
            train_start_year=train_start_year,
            train_end_year=train_end_year,
        )
        reports[bk] = rep
        bundles[bk] = bnd
        ta_h = rep["track_a"]["by_horizon"][eh_key]
        va = rep["track_a"]["matched_volatility_audit"]
        comparison[bk] = {
            "n_signals_all": ta_h["n_signals_all"],
            "n_signals_first_trigger": ta_h["n_signals_first_trigger"],
            "all_mean_net_1t": ta_h["robustness_all"]["all_mean"],
            "ex_palm_oil_14_mean": ta_h["robustness_all"]["ex_palm_oil_14_mean"],
            "first_trigger_mean_net_1t": ta_h["robustness_first_trigger"]["all_mean"],
            "all_main_strata_pass": va["all_main_strata_pass"],
            "mh_pooled_excess_net_1t": va["mh_pooled_excess_net_1t"],
            "track_b_rules_text": rep["track_b_rules_text"],
        }
    return {
        "reports": reports,
        "bundles": bundles,
        "logistic_vs_hgb_comparison": comparison,
    }


def _compute_symmetric_quintile_monotonicity(
    s_sym_all: np.ndarray,
    long_ret_all: np.ndarray,
    short_ret_all: np.ndarray,
) -> dict[str, Any]:
    """Symmetric quintile monotonicity audit on `s_sym = g_long - g_short` (Q1 most bearish -> Q5 most bullish).

    v5.7: Marks constant/tied/empty-bucket score distributions as `valid=False` with `None` metrics
    (NEVER fills empty quintiles with `0.0`!).
    """
    fin = np.isfinite(s_sym_all) & np.isfinite(long_ret_all) & np.isfinite(short_ret_all)
    s = s_sym_all[fin]
    rl = long_ret_all[fin]
    rs = short_ret_all[fin]
    if s.size < 25:
        return {
            "valid": False,
            "reason": "insufficient_bars",
            "n_bars": int(s.size),
            "quintiles": [],
            "q5_minus_q1_long_spread": None,
            "spearman_rho": None,
        }
    if np.unique(np.round(s, 12)).size < 5:
        return {
            "valid": False,
            "reason": "insufficient_distinct_scores",
            "n_bars": int(s.size),
            "quintiles": [],
            "q5_minus_q1_long_spread": None,
            "spearman_rho": None,
        }

    edges = np.quantile(s, [0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
    quintiles: list[dict[str, Any]] = []
    q_means_long: list[float] = []
    for qi in range(5):
        lo_e, hi_e = float(edges[qi]), float(edges[qi + 1])
        if qi < 4:
            mask_q = (s >= lo_e) & (s < hi_e)
        else:
            mask_q = (s >= lo_e) & (s <= hi_e)
        nq = int(np.sum(mask_q))
        if nq == 0:
            return {
                "valid": False,
                "reason": "empty_quintile_bucket",
                "n_bars": int(s.size),
                "quintiles": [],
                "q5_minus_q1_long_spread": None,
                "spearman_rho": None,
            }
        ml = float(np.mean(rl[mask_q]))
        ms = float(np.mean(rs[mask_q]))
        q_means_long.append(ml)
        quintiles.append(
            {
                "quintile": qi + 1,
                "n_bars": nq,
                "mean_s_sym": float(np.mean(s[mask_q])),
                "mean_long_net_1t": ml,
                "mean_short_net_1t": ms,
            }
        )
    q_arr = np.asarray(q_means_long, dtype=np.float64)
    if float(np.ptp(q_arr)) <= 1e-12:
        rho = None
    else:
        rho_res = spearmanr(np.arange(1, 6, dtype=np.float64), q_arr)
        rho = float(rho_res.statistic) if np.isfinite(rho_res.statistic) else None
    return {
        "valid": True,
        "reason": "ok",
        "n_bars": int(s.size),
        "quintiles": quintiles,
        "q5_minus_q1_long_spread": float(q_means_long[4] - q_means_long[0]),
        "spearman_rho": rho,
    }


def run_zero_shot_oob_on_series_dict(
    bundle: FrozenStepABundle,
    series_oob_by_code: dict[str, OHLCVSeries],
    *,
    sub_series_oob_by_code: dict[str, OHLCVSeries] | None = None,
    n_perms: int = 500,
    seed: int = 20260101,
    data_cutoff: str | None = None,
) -> dict[str, Any]:
    """Zero-refit, zero-retune Zero-Shot Out-of-Bucket (cross-symbol / cross-market) exam (v5.7)."""
    codes = sorted(series_oob_by_code.keys())
    if not codes:
        raise ValueError("Empty series_oob_by_code")
    # v5.7 Hard exclusion: in-universe training symbols can NEVER re-enter Zero-Shot OOB exam!
    overlap = sorted(set(codes) & set(bundle.codes))
    if overlap:
        raise DataBoundaryViolation(
            f"Zero-Shot OOB forbids in-universe training symbols; overlap detected: {overlap}"
        )
    feats_by_code, long_by_code, short_by_code = _prepare_symbol_features_and_outcomes(
        series_oob_by_code,
        barrier=bundle.barrier,
        include_families=bundle.include_families,
        entry_mode=bundle.entry_mode,
        horizons=bundle.horizons,
        sub_series_by_code=sub_series_oob_by_code,
    )
    if tuple(feats_by_code[codes[0]].names) != bundle.ref_feature_names:
        raise DataBoundaryViolation("Zero-Shot OOB feature schema mismatch against FrozenStepABundle!")

    elig_by_code = {
        c: _build_decision_elig_mask(series_oob_by_code[c], feats_by_code[c], entry_mode=bundle.entry_mode)
        for c in codes
    }
    total_elig = sum(int(np.sum(m)) for m in elig_by_code.values())
    if total_elig == 0:
        raise DataBoundaryViolation("No eligible bars found in Zero-Shot OOB series!")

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
        series_oob_by_code,
        feats_by_code,
        long_by_code,
        short_by_code,
        elig_by_code,
        ma60_col_idx=bundle.ma60_col_idx,
        barrier=bundle.barrier,
        eval_horizon=bundle.eval_horizon,
    )
    agg_a = _aggregate_evaluation_block(
        scored["track_a"], scored["ma60"], series_oob_by_code, feats_by_code, long_by_code, short_by_code, elig_by_code,
        horizons=bundle.horizons, eval_horizon=bundle.eval_horizon, run_permutation=(n_perms > 0), n_perms=n_perms, seed=seed,
    )
    agg_b = _aggregate_evaluation_block(
        scored["track_b"], scored["ma60"], series_oob_by_code, feats_by_code, long_by_code, short_by_code, elig_by_code,
        horizons=bundle.horizons, eval_horizon=bundle.eval_horizon, run_permutation=False,
    )
    agg_m60 = _aggregate_evaluation_block(
        scored["ma60"], scored["ma60"], series_oob_by_code, feats_by_code, long_by_code, short_by_code, elig_by_code,
        horizons=bundle.horizons, eval_horizon=bundle.eval_horizon, run_permutation=False,
    )

    # v5.7: Primary within-symbol equal-weighted quintiles (immune to cross-market Simpson's paradox)
    # + secondary pooled diagnostic
    per_symbol_quintiles: dict[str, dict[str, Any]] = {}
    for c in codes:
        ec = elig_by_code[c]
        per_symbol_quintiles[c] = _compute_symmetric_quintile_monotonicity(
            scored["s_sym_a"][c][ec],
            long_by_code[c].net_ret_1t_by_h[bundle.eval_horizon][ec],
            short_by_code[c].net_ret_1t_by_h[bundle.eval_horizon][ec],
        )
    valid_q_syms = [c for c in codes if per_symbol_quintiles[c]["valid"]]
    valid_spreads = [
        float(per_symbol_quintiles[c]["q5_minus_q1_long_spread"])
        for c in valid_q_syms
        if per_symbol_quintiles[c]["q5_minus_q1_long_spread"] is not None
    ]
    valid_rhos = [
        float(per_symbol_quintiles[c]["spearman_rho"])
        for c in valid_q_syms
        if per_symbol_quintiles[c]["spearman_rho"] is not None
    ]
    within_symbol_quintile_summary = {
        "n_symbols_total": len(codes),
        "n_valid_symbols": len(valid_q_syms),
        "valid_symbols": valid_q_syms,
        "mean_q5_minus_q1_long_spread": float(np.mean(valid_spreads)) if valid_spreads else None,
        "mean_spearman_rho": float(np.mean(valid_rhos)) if valid_rhos else None,
    }

    s_sym_cat = np.concatenate([scored["s_sym_a"][c][elig_by_code[c]] for c in codes])
    rl_cat = np.concatenate([long_by_code[c].net_ret_1t_by_h[bundle.eval_horizon][elig_by_code[c]] for c in codes])
    rs_cat = np.concatenate([short_by_code[c].net_ret_1t_by_h[bundle.eval_horizon][elig_by_code[c]] for c in codes])
    pooled_quintile = _compute_symmetric_quintile_monotonicity(s_sym_cat, rl_cat, rs_cat)

    n_sig_a = sum(int(np.sum(elig_by_code[c] & (scored["track_a"][c] != 0))) for c in codes)
    coverage = float(n_sig_a) / float(max(1, total_elig))

    return {
        "schema": "self_learner_v5_7_zero_shot_oob_exam",
        "timeframe": bundle.timeframe,
        "backend": bundle.backend,
        "data_cutoff": data_cutoff,
        "eval_symbols": codes,
        "total_eligible_bars": total_elig,
        "track_a_coverage": coverage,
        "within_symbol_quintile_summary": within_symbol_quintile_summary,
        "per_symbol_quintiles": per_symbol_quintiles,
        "pooled_quintile_diagnostic": pooled_quintile,
        "quintile_monotonicity": pooled_quintile,
        "track_a": agg_a,
        "track_b": agg_b,
        "ma60_baseline": agg_m60,
    }


def run_step_a_ablation_suite(
    series_by_code: dict[str, OHLCVSeries],
    *,
    timeframe: str,
    barrier: BarrierSpec = BARRIER_SYM_1_1,
    eval_horizon: int = 8,
    backend: str = "logistic",
    sub_series_by_code: dict[str, OHLCVSeries] | None = None,
    data_cutoff: str | None = None,
    train_start_year: int = 2025,
) -> dict[str, Any]:
    """Run full Step A ablation: ABC -> +D1..D4 -> Base(A..D) -> +E1..E4 -> +E5..E6 -> ALL(A..E) close/next_open."""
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
            train_start_year=train_start_year,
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
        & _build_decision_elig_mask(series_2026_by_code[c], feats_by_code[c], entry_mode=bundle.entry_mode)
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
        "schema": "self_learner_v5_7_step_b_2026_exam",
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
    train_start_year: int = 2025,
    allow_pre2025_train: bool = False,
) -> dict[str, OHLCVSeries] | None:
    """Load 5m sub-bars per symbol with warmup prefix, gracefully returning None where unavailable."""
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
                train_start_year=train_start_year,
                allow_pre2025_train=allow_pre2025_train,
            )
        except (DataBoundaryViolation, FileNotFoundError):
            continue
    return out if out else None


def _load_optional_mt4_subbar_dict(
    sqlite_path: Path,
    symbols: Sequence[str],
    *,
    tick: float | None,
    fee_ticks: float | None,
    eval_start_ts: int | None,
    eval_end_ts: int | None,
    warmup_bars: int,
    allow_full_unbounded: bool = False,
    frozen_manifest_sha: str | None = None,
    allow_mt4_2026: bool = False,
    allow_h1_warmup: bool = False,
) -> dict[str, OHLCVSeries] | None:
    """Load optional 5m sub-bars from MT4 SQLite under identical vault locks, returning None where unavailable."""
    out: dict[str, OHLCVSeries] = {}
    for sym in symbols:
        try:
            ser = load_mt4_sqlite_series(
                sqlite_path,
                sym,
                "5m",
                tick=tick,
                fee_ticks=fee_ticks,
                eval_start_ts=eval_start_ts,
                eval_end_ts=eval_end_ts,
                warmup_bars=warmup_bars,
                allow_full_unbounded=allow_full_unbounded,
                frozen_manifest_sha=frozen_manifest_sha,
                allow_mt4_2026=allow_mt4_2026,
                allow_h1_warmup=allow_h1_warmup,
            )
            out[ser.code] = ser
        except DataBoundaryViolation:
            continue
    return out if out else None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Self-Learning Quant Engine v5.7.1 CLI")
    parser.add_argument(
        "--mode",
        choices=("selftest", "step_a_2025", "zero_shot_oob", "step_b_2026_frozen", "forward_xray"),
        required=True,
    )
    parser.add_argument("--timeframes", default="30m,60m")
    parser.add_argument("--backend", choices=("logistic", "hgb", "both"), default="both")
    parser.add_argument("--barrier", choices=("sym_1_1", "clean_15_075", "both"), default="sym_1_1")
    parser.add_argument("--families", default="all_abcde", help="'all_abcde', 'base_abcd', or comma list e.g. 'A,B,C,D1,E1'")
    parser.add_argument("--entry-mode", choices=("signal_close", "next_open"), default="signal_close")
    parser.add_argument("--eval-horizon", type=int, choices=(3, 5, 8, 12), default=8)
    parser.add_argument(
        "--train-start-year",
        type=int,
        default=2025,
        help="Step A start year (default 2025 per Constitution Iron Rule 8; <2025 requires --allow-pre2025-train)",
    )
    parser.add_argument(
        "--allow-pre2025-train",
        action="store_true",
        help="Explicit opt-in required when --train-start-year < 2025",
    )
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
    parser.add_argument(
        "--train-symbols",
        default=None,
        help="Optional comma-separated domestic codes for step_a_2025; defaults strictly to 15 UNIVERSE_INSTRUMENTS",
    )
    parser.add_argument(
        "--allow-unbounded-mt4",
        action="store_true",
        help="Explicit opt-in to run --mt4-sqlite without --eval-start-date/--eval-end-date (D-69 safeguard)",
    )
    parser.add_argument(
        "--allow-mt4-2026",
        action="store_true",
        help="Explicit opt-in to unlock MT4 C4+C5 (2026+) final vault (ALSO requires verified --frozen-manifest)",
    )
    parser.add_argument(
        "--allow-h1-warmup",
        action="store_true",
        help="Explicit opt-in to allow read-only pre-2021 (H1) warmup bars during MT4 Stage 1",
    )
    parser.add_argument(
        "--allow-mt4-c2-train",
        action="store_true",
        help="Explicit opt-in for 5m/10m Stage S1 to extend MT4 Step A training through C2 (<2025-07-01 UTC)",
    )
    parser.add_argument("--frozen-manifest", default=None)
    parser.add_argument("--eval-symbols", default=None, help="Comma-separated unseen domestic symbols for zero_shot_oob")
    parser.add_argument("--external-ohlc-dir", default=None, help="Directory of external CSV/Parquet OHLC files")
    parser.add_argument("--mt4-sqlite", default=None, help="Path to local MT4 closed_bars.sqlite3 for zero_shot_oob")
    parser.add_argument("--mt4-symbols", default=None, help="Comma-separated MT4 symbols e.g. 'XAUUSD,OILUSD'")
    parser.add_argument("--external-tick", type=float, default=None, help="Optional override tick for external/MT4 symbols")
    parser.add_argument("--external-fee-ticks", type=float, default=None, help="Optional override fee ticks for external/MT4")
    parser.add_argument("--eval-start-date", default=None, help="Optional YYYY-MM-DD start for zero_shot_oob")
    parser.add_argument("--eval-end-date", default=None, help="Optional YYYY-MM-DD end for zero_shot_oob")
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

    sub_wb = min(MAX_WARMUP_BARS, max(120, int(args.warmup_bars))) if int(args.warmup_bars) > 0 else 120

    if args.mode == "step_a_2025":
        if not args.out_dir:
            raise ValueError("--out-dir is required for step_a_2025")
        if args.mt4_sqlite and args.train_symbols:
            raise DataBoundaryViolation(
                "Cannot combine --train-symbols (domestic) and --mt4-sqlite in Step A (MT4 Protocol Iron Red Line 3)!"
            )
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        cost_specs = load_cost_specs()
        tfs = [t.strip() for t in args.timeframes.split(",") if t.strip()]
        barriers = _resolve_barriers(args.barrier)
        fams = _resolve_families(args.families)
        backends = ("logistic", "hgb") if args.backend == "both" else (args.backend,)

        is_mt4_step_a = bool(args.mt4_sqlite)
        if is_mt4_step_a:
            if not args.mt4_symbols or not args.eval_start_date or not args.eval_end_date:
                raise DataBoundaryViolation(
                    "MT4 standalone Step A requires --mt4-symbols, --eval-start-date, and --eval-end-date!"
                )
            codes_sorted = sorted({normalize_code(x).upper() for x in args.mt4_symbols.split(",") if x.strip()})
            if any(c in MT4_FORBIDDEN_TRAIN_SYMBOLS for c in codes_sorted):
                raise DataBoundaryViolation(
                    "USDCNH is strictly forbidden in MT4 Step A training (Iron Red Line 2)!"
                )
            d0 = dt.date.fromisoformat(str(args.eval_start_date).strip()[:10])
            d1 = dt.date.fromisoformat(str(args.eval_end_date).strip()[:10])
            mt4_start_utc = int(dt.datetime(d0.year, d0.month, d0.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
            mt4_end_utc = min(
                int(dt.datetime(d1.year, d1.month, d1.day, 23, 59, 59, tzinfo=dt.timezone.utc).timestamp()) + 1,
                _parse_cutoff_utc_excl(args.data_cutoff),
            )
            mt4_train_cap = MT4_2025H2_START_UTC if args.allow_mt4_c2_train else MT4_2025_START_UTC
            if mt4_end_utc > mt4_train_cap:
                raise DataBoundaryViolation(
                    f"MT4 Step A training upper bound ({mt4_end_utc}) exceeds allowed vault cap ({mt4_train_cap}); "
                    "C2~C5 are locked exams (pass --allow-mt4-c2-train only after 5m/10m C1 cost gate passes)."
                )
            eff_train_start_year = int(d0.year)
            eff_train_end_year: int | None = int(d1.year)
            c2_train_sha = "mt4_c2_authorized_train" if args.allow_mt4_c2_train else None
        else:
            if args.train_symbols:
                codes_sorted = sorted({normalize_code(x) for x in args.train_symbols.split(",") if x.strip()})
            else:
                codes_sorted = sorted({normalize_code(c) for c, _, _ in UNIVERSE_INSTRUMENTS})
            eff_train_start_year = int(args.train_start_year)
            eff_train_end_year = 2025

        summary: dict[str, Any] = {
            "schema": "self_learner_v5_7_step_a_summary",
            "market_pool": "mt4_standalone" if is_mt4_step_a else "domestic_futures",
            "train_start_year": eff_train_start_year,
            "train_end_year": eff_train_end_year,
            "train_symbols": codes_sorted,
            "data_cutoff": args.data_cutoff,
            "warmup_bars": int(args.warmup_bars),
            "backends": list(backends),
            "runs": {},
        }
        for tf in tfs:
            if is_mt4_step_a:
                s_dict = {
                    code: load_mt4_sqlite_series(
                        Path(args.mt4_sqlite),
                        code,
                        tf,
                        tick=args.external_tick,
                        fee_ticks=args.external_fee_ticks,
                        eval_start_ts=mt4_start_utc,
                        eval_end_ts=mt4_end_utc,
                        warmup_bars=args.warmup_bars,
                        frozen_manifest_sha=c2_train_sha,
                        allow_mt4_2026=False,
                        allow_h1_warmup=args.allow_h1_warmup,
                    )
                    for code in codes_sorted
                }
                sub_dict = (
                    _load_optional_mt4_subbar_dict(
                        Path(args.mt4_sqlite),
                        codes_sorted,
                        tick=args.external_tick,
                        fee_ticks=args.external_fee_ticks,
                        eval_start_ts=mt4_start_utc,
                        eval_end_ts=mt4_end_utc,
                        warmup_bars=sub_wb,
                        frozen_manifest_sha=c2_train_sha,
                        allow_mt4_2026=False,
                        allow_h1_warmup=args.allow_h1_warmup,
                    )
                    if tf in ("15m", "30m", "60m", "240m")
                    else None
                )
            else:
                s_dict = {
                    code: load_guarded_series(
                        code,
                        tf,
                        allow_2026=False,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=args.warmup_bars,
                        train_start_year=eff_train_start_year,
                        allow_pre2025_train=args.allow_pre2025_train,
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
                        warmup_bars=sub_wb,
                        train_start_year=eff_train_start_year,
                        allow_pre2025_train=args.allow_pre2025_train,
                    )
                    if tf in ("15m", "30m", "60m", "240m")
                    else None
                )
            for bar_spec in barriers:
                key = f"{tf}__{bar_spec.name}"
                sub_out = out_dir / tf / bar_spec.name
                sub_out.mkdir(parents=True, exist_ok=True)
                if args.run_ablation:
                    ab_by_bk: dict[str, Any] = {}
                    for bk in backends:
                        ab = run_step_a_ablation_suite(
                            s_dict,
                            timeframe=tf,
                            barrier=bar_spec,
                            eval_horizon=args.eval_horizon,
                            backend=bk,
                            sub_series_by_code=sub_dict,
                            data_cutoff=args.data_cutoff,
                            train_start_year=eff_train_start_year,
                        )
                        ab_summary: dict[str, Any] = {}
                        for lbl, rep in ab["ablation_reports"].items():
                            mpath = save_frozen_step_a_bundle(
                                ab["bundles"][lbl], sub_out / bk / lbl, prefix=f"step_a_{tf}_{bk}_{lbl}"
                            )
                            (sub_out / bk / lbl / f"step_a_{tf}_{bk}_{lbl}_report.json").write_text(
                                json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8"
                            )
                            ab_summary[lbl] = {
                                "frozen_manifest": str(mpath),
                                "track_a_eval_h": rep["track_a"]["by_horizon"][str(args.eval_horizon)],
                            }
                        ab_by_bk[bk] = ab_summary
                    summary["runs"][key] = {"mode": "ablation", "by_backend": ab_by_bk}
                elif args.backend == "both":
                    both_res = run_step_a_both_backends_on_series_dict(
                        s_dict,
                        timeframe=tf,
                        barrier=bar_spec,
                        include_families=fams,
                        entry_mode=args.entry_mode,
                        eval_horizon=args.eval_horizon,
                        sub_series_by_code=sub_dict,
                        data_cutoff=args.data_cutoff,
                        train_start_year=eff_train_start_year,
                        train_end_year=eff_train_end_year,
                    )
                    manifests: dict[str, str] = {}
                    for bk in ("logistic", "hgb"):
                        mpath = save_frozen_step_a_bundle(
                            both_res["bundles"][bk], sub_out / bk, prefix=f"step_a_{tf}_{bar_spec.name}_{bk}"
                        )
                        (sub_out / bk / f"step_a_{tf}_{bar_spec.name}_{bk}_report.json").write_text(
                            json.dumps(both_res["reports"][bk], indent=2, ensure_ascii=False), encoding="utf-8"
                        )
                        manifests[bk] = str(mpath)
                    summary["runs"][key] = {
                        "mode": "both_backends",
                        "families": list(fams),
                        "entry_mode": args.entry_mode,
                        "frozen_manifests": manifests,
                        "logistic_vs_hgb_comparison": both_res["logistic_vs_hgb_comparison"],
                    }
                else:
                    bk = backends[0]
                    rep, bundle = run_step_a_2025_on_series_dict(
                        s_dict,
                        timeframe=tf,
                        barrier=bar_spec,
                        include_families=fams,
                        entry_mode=args.entry_mode,
                        eval_horizon=args.eval_horizon,
                        backend=bk,
                        sub_series_by_code=sub_dict,
                        data_cutoff=args.data_cutoff,
                        train_start_year=eff_train_start_year,
                        train_end_year=eff_train_end_year,
                    )
                    mpath = save_frozen_step_a_bundle(bundle, sub_out, prefix=f"step_a_{tf}_{bar_spec.name}_{bk}")
                    (sub_out / f"step_a_{tf}_{bar_spec.name}_{bk}_report.json").write_text(
                        json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8"
                    )
                    summary["runs"][key] = {
                        "mode": "single",
                        "backend": bk,
                        "families": list(fams),
                        "entry_mode": args.entry_mode,
                        "frozen_manifest": str(mpath),
                        "track_a_eval_h": rep["track_a"]["by_horizon"][str(args.eval_horizon)],
                    }
        (out_dir / "step_a_summary.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return 0

    if args.mode == "zero_shot_oob":
        if not args.frozen_manifest or not args.out_dir:
            raise DataBoundaryViolation("--frozen-manifest and --out-dir are required for zero_shot_oob")
        bundle, msha = load_verified_frozen_bundle(Path(args.frozen_manifest))
        cost_specs = load_cost_specs()
        # UTC boundaries for external/MT4 server epochs + mandatory `--data-cutoff` hard upper clamp (v5.7)
        cutoff_utc_excl = _parse_cutoff_utc_excl(args.data_cutoff)
        ev_start_utc: int | None = None
        if args.eval_start_date:
            d0 = dt.date.fromisoformat(str(args.eval_start_date).strip()[:10])
            ev_start_utc = int(dt.datetime(d0.year, d0.month, d0.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
        ev_end_utc: int | None = None
        if args.eval_end_date:
            d1 = dt.date.fromisoformat(str(args.eval_end_date).strip()[:10])
            ev_end_utc = int(dt.datetime(d1.year, d1.month, d1.day, 23, 59, 59, tzinfo=dt.timezone.utc).timestamp()) + 1
        eff_end_utc = cutoff_utc_excl if ev_end_utc is None else min(ev_end_utc, cutoff_utc_excl)
        # Dual guard for MT4: keep mandatory explicit date lock when not overridden, AND always clamp <= --data-cutoff!
        mt4_end_utc = None if (ev_end_utc is None and not args.allow_unbounded_mt4) else eff_end_utc

        oob_dict: dict[str, OHLCVSeries] = {}
        if args.eval_symbols:
            for raw_sym in [x.strip() for x in args.eval_symbols.split(",") if x.strip()]:
                ser = load_guarded_series(
                    raw_sym,
                    bundle.timeframe,
                    allow_2026=False,
                    data_cutoff=args.data_cutoff,
                    cost_specs=cost_specs,
                    warmup_bars=args.warmup_bars,
                    train_start_year=args.train_start_year,
                    allow_pre2025_train=args.allow_pre2025_train,
                )
                oob_dict[ser.code] = ser
        if args.external_ohlc_dir:
            ext_dir = Path(args.external_ohlc_dir)
            for fp in sorted(list(ext_dir.glob("*.csv")) + list(ext_dir.glob("*.parquet"))):
                sym_clean, file_tf = parse_external_file_symbol_and_tf(fp.stem)
                if file_tf is not None and file_tf != bundle.timeframe:
                    continue
                ser = load_external_ohlc_series(
                    fp,
                    sym_clean,
                    bundle.timeframe,
                    tick=args.external_tick,
                    fee_ticks=args.external_fee_ticks,
                    eval_start_ts=ev_start_utc,
                    eval_end_ts=eff_end_utc,
                    warmup_bars=args.warmup_bars,
                )
                oob_dict[ser.code] = ser
        sub_oob_dict: dict[str, OHLCVSeries] | None = None
        if args.mt4_sqlite and args.mt4_symbols:
            mt4_list = [x.strip() for x in args.mt4_symbols.split(",") if x.strip()]
            for ms in mt4_list:
                ser = load_mt4_sqlite_series(
                    Path(args.mt4_sqlite),
                    ms,
                    bundle.timeframe,
                    tick=args.external_tick,
                    fee_ticks=args.external_fee_ticks,
                    eval_start_ts=ev_start_utc,
                    eval_end_ts=mt4_end_utc,
                    warmup_bars=args.warmup_bars,
                    allow_full_unbounded=args.allow_unbounded_mt4,
                    frozen_manifest_sha=msha,
                    allow_mt4_2026=args.allow_mt4_2026,
                    allow_h1_warmup=args.allow_h1_warmup,
                )
                oob_dict[ser.code] = ser
            if bundle.timeframe in ("15m", "30m", "60m", "240m"):
                sub_oob_dict = _load_optional_mt4_subbar_dict(
                    Path(args.mt4_sqlite),
                    mt4_list,
                    tick=args.external_tick,
                    fee_ticks=args.external_fee_ticks,
                    eval_start_ts=ev_start_utc,
                    eval_end_ts=mt4_end_utc,
                    warmup_bars=sub_wb,
                    allow_full_unbounded=args.allow_unbounded_mt4,
                    frozen_manifest_sha=msha,
                    allow_mt4_2026=args.allow_mt4_2026,
                    allow_h1_warmup=args.allow_h1_warmup,
                )
        if not oob_dict:
            raise ValueError("zero_shot_oob requires --eval-symbols, --external-ohlc-dir, or --mt4-sqlite + --mt4-symbols")

        exam = run_zero_shot_oob_on_series_dict(
            bundle, oob_dict, sub_series_oob_by_code=sub_oob_dict, n_perms=args.n_perms, data_cutoff=args.data_cutoff
        )
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"zero_shot_oob_{bundle.timeframe}_{bundle.backend}_exam.json"
        out_path.write_text(json.dumps(exam, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Zero-Shot OOB exam written to {out_path} (verified manifest SHA={msha[:12]})")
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
                warmup_bars=sub_wb,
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
