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
from typing import Any, Callable, Sequence

import joblib
import numpy as np
from scipy.stats import spearmanr

from e08_backtest.core_v1.data import UNIVERSE_INSTRUMENTS
from e08_backtest.core_v1.timeline import epoch_shanghai_wall_clock, format_wall_clock_iso

from .archive_audit import run_contract_execution_audit, run_etf_t1_long_transfer_probe
from .data_guard import (
    ARCHIVE_BROAD_ETFS_6,
    ARCHIVE_CORE_28,
    ARCHIVE_CORE_EX_GOLD_OIL_25,
    ARCHIVE_GOLD_SILVER_2,
    ARCHIVE_NEW_LISTINGS_HOLDOUT_6,
    ARCHIVE_STRESS_PROBES_3,
    DESIGN_2025_START_TS,
    DESIGN_2026_START_TS,
    DESIGN_2027_START_TS,
    MAX_WARMUP_BARS,
    MT4_2021_START_UTC,
    MT4_2025_START_UTC,
    MT4_2025H2_START_UTC,
    MT4_DEFAULT_SPECS,
    MT4_FORBIDDEN_TRAIN_SYMBOLS,
    DataBoundaryViolation,
    OHLCVSeries,
    build_annual_walk_forward_folds,
    build_calendar_walk_forward_folds,
    build_fold_masks,
    compute_archive_panel_weights,
    compute_decision_cost_1t_sigma,
    load_cost_specs,
    load_external_ohlc_series,
    load_forward_diagnostic_series,
    load_guarded_series,
    load_mt4_sqlite_series,
    load_tq_archive_series,
    normalize_code,
    parse_external_file_symbol_and_tf,
    slice_ohlc_series_to_close_cutoff,
)
from .features import (
    ALL_FAMILIES,
    ALL_FAMILIES_WITH_F,
    BASE_ABCD_FAMILIES,
    FSM_F_FAMILIES,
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
    build_candidate_scorecard,
    compute_prob_calibration_and_brier,
    compute_signal_metrics,
    evaluate_matched_volatility_stratification,
    infer_trading_day_shift_seconds,
    summarize_cross_symbol_robustness,
    synchronized_calendar_block_bootstrap,
    synchronized_circular_shift_test,
    white_reality_check_stationary_bootstrap,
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
    train_end_year: int = 2025
    max_train_close_ts: int = 0
    ma60_thr_matched: float | None = None
    oof_fold_bundles: dict[int, Any] | None = None
    oof_fold_windows: list[dict[str, Any]] | None = None


# v5.9.0: Ensure canonical pickle module path even when pipeline.py is executed via `-m quant_lib.self_learner.pipeline`
if __name__ == "__main__":
    import sys as _sys_mod

    _sys_mod.modules.setdefault("quant_lib.self_learner.pipeline", _sys_mod.modules[__name__])
FrozenStepABundle.__module__ = "quant_lib.self_learner.pipeline"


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
        "train_end_year": int(bundle.train_end_year),
        "max_train_close_ts": int(bundle.max_train_close_ts),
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

    import sys as _sys_mod

    main_mod = _sys_mod.modules.get("__main__")
    injected_main_attr = False
    if main_mod is not None and not hasattr(main_mod, "FrozenStepABundle"):
        setattr(main_mod, "FrozenStepABundle", FrozenStepABundle)
        injected_main_attr = True
    try:
        bundle = joblib.load(bundle_path)
    finally:
        if injected_main_attr and main_mod is not None:
            try:
                delattr(main_mod, "FrozenStepABundle")
            except AttributeError:
                pass
    if not isinstance(bundle, FrozenStepABundle):
        raise DataBoundaryViolation("Loaded joblib object is not a FrozenStepABundle")
    return bundle, expected_msha


def _resolve_subbar_tf(tf: str, *, use_archive: bool = False) -> str | None:
    """Resolve intra-bar dual-touch arbitration sub-bar timeframe (v5.8.5 adds 120m + archive 15m/10m -> 1m)."""
    if tf in ("240m", "120m", "60m", "30m"):
        return "5m"
    if tf == "15m":
        return "1m" if use_archive else "5m"
    if tf == "10m":
        return "1m" if use_archive else None
    return None


def _wrap_sliced_sub_provider(
    sub_series_by_code: dict[str, OHLCVSeries] | None,
    sub_series_provider: Callable[[str], OHLCVSeries | None] | None,
    *,
    max_close_ts: int | None = None,
    data_cutoff: str | None = None,
) -> tuple[Callable[[str], OHLCVSeries | None] | None, set[str]]:
    """Return a cutoff-enforced lazy sub-series getter + tracker set (minimizes 8GB M1 peak RAM)."""
    if sub_series_by_code is None and sub_series_provider is None:
        return None, set()
    has_cut = bool(data_cutoff and str(data_cutoff).strip())
    loaded_codes: set[str] = set()

    def _get(code: str) -> OHLCVSeries | None:
        nk = normalize_code(code)
        sub: OHLCVSeries | None = None
        if sub_series_by_code is not None and nk in sub_series_by_code:
            sub = sub_series_by_code[nk]
        elif sub_series_provider is not None:
            sub = sub_series_provider(nk)
        if sub is None:
            return None
        sym_bound = max_close_ts
        if has_cut:
            c_b = _parse_cutoff_close_ts(str(data_cutoff), is_shanghai_wall_clock=_is_domestic_wall_clock_code(nk))
            sym_bound = c_b if sym_bound is None else min(int(sym_bound), int(c_b))
        if sym_bound is not None:
            try:
                sub = slice_ohlc_series_to_close_cutoff(sub, int(sym_bound))
            except DataBoundaryViolation:
                return None
        loaded_codes.add(nk)
        return sub

    return _get, loaded_codes


def _build_step_a_wf_folds(
    min_ts: int,
    max_ts: int,
    train_start_year: int,
    eff_end_year: int,
    *,
    is_mt4_pool: bool,
    n_folds: int | None,
    tf_sec: int,
) -> list[Any]:
    """Select annual 5-fold expanding WF for Split v2 2016-2024 domestic pool, or standard calendar WF."""
    if (
        (not is_mt4_pool)
        and int(train_start_year) == 2016
        and int(eff_end_year) == 2024
        and (n_folds is None or int(n_folds) == 5)
    ):
        return build_annual_walk_forward_folds(
            2016,
            2024,
            first_val_year=2020,
            is_shanghai_wall_clock=True,
            embargo_bars=MAX_HORIZON + 12,
            tf_seconds=tf_sec,
        )
    use_n_folds = (4 if (eff_end_year - int(train_start_year)) >= 2 else 3) if n_folds is None else int(n_folds)
    return build_calendar_walk_forward_folds(
        min_ts,
        max_ts,
        n_folds=use_n_folds,
        min_train_fraction=0.40,
        embargo_bars=MAX_HORIZON + 12,
        tf_seconds=tf_sec,
    )


def _prepare_symbol_features_and_outcomes(
    series_by_code: dict[str, OHLCVSeries],
    *,
    barrier: BarrierSpec,
    include_families: Sequence[str],
    entry_mode: str,
    horizons: tuple[int, ...],
    sub_series_by_code: dict[str, OHLCVSeries] | None = None,
    sub_series_provider: Callable[[str], OHLCVSeries | None] | None = None,
) -> tuple[dict[str, FeatureFrame], dict[str, Any], dict[str, Any]]:
    feats_by_code: dict[str, FeatureFrame] = {}
    long_by_code: dict[str, Any] = {}
    short_by_code: dict[str, Any] = {}
    for code in sorted(series_by_code.keys()):
        ser = series_by_code[code]
        ff = compute_feature_frame(ser, include_families=include_families)
        if sub_series_by_code is not None and code in sub_series_by_code:
            sub = sub_series_by_code.get(code)
        elif sub_series_provider is not None:
            sub = sub_series_provider(code)
        else:
            sub = None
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
        del sub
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
    ga_l, _, ga_s, _ = model_a.predict_mirrored_net_edge(
        X_tr,
        X_tr_ref,
        horizon=eval_horizon,
        tp_mult=barrier.tp_mult,
        sl_mult=barrier.sl_mult,
        cost_long=c1_l,
        cost_short=c1_s,
    )
    tau_abs_a, tau_diff_a = calibrate_double_gate_thresholds(
        ga_l, ga_s, target_coverage=target_coverage, min_tau_abs=0.0
    )
    # v5.8.6: Strictly fold-causal Track A train trigger rate for matched-coverage MA60 benchmark
    tr_dec_a = apply_symmetric_double_gate(ga_l, ga_s, tau_abs=tau_abs_a, tau_diff=tau_diff_a)
    cov_tr_a = (
        float(np.clip(np.mean(tr_dec_a.signal != 0), 1e-4, 0.50))
        if tr_dec_a.signal.size > 0
        else float(target_coverage)
    )

    # Track B: Mirrored shallow distilled tree fitted on GROSS returns; real target-market cost deducted at inference (v5.8.4 Patch 5)
    model_b = DistilledRuleTreeScorer(max_depth=3)
    model_b.fit_mirrored(X_tr, prep.keep_parity, lgr_h, sgr_h, prep.keep_names, lw, sw)
    gb_l = model_b.predict(X_tr) - c1_l
    gb_s = model_b.predict(X_tr_ref) - c1_s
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

    # Honest quantile layer (median MFE vs median MAE) with side-specific fill weights (v5.8.4 Patch 1)
    q_layer = QuantileHonestyLayer().fit_mirrored(
        X_tr, prep.keep_parity, mfe_l, mae_l, mfe_s, mae_s, long_weight=lw, short_weight=sw
    )

    # Patch 2A (v5.8.3): Align VolatilityOnlyBaseline target strictly to one-sided barrier hit probability
    # matching `stats_gate.compute_prob_calibration_and_brier` (exact parity on asymmetric 1.5:0.75 barriers!)
    X_vb = np.vstack([X_tr, X_tr_ref])
    y_move_one_sided = np.concatenate([(lc_h != 0).astype(np.int8), (sc_h != 0).astype(np.int8)])
    w_vb = np.concatenate([lw, sw])
    vol_base = VolatilityOnlyBaseline().fit(
        X_vb, prep.keep_names, prep.keep_parity, y_move_one_sided, sample_weight=w_vb
    )

    _ = ma60_col_idx
    fin_m60 = ma60_tr[np.isfinite(ma60_tr)]
    ma60_thr = float(np.quantile(np.abs(fin_m60), max(0.0, 1.0 - target_coverage))) if fin_m60.size > 0 else float("inf")
    ma60_thr_matched = (
        float(np.quantile(np.abs(fin_m60), max(0.0, 1.0 - cov_tr_a)))
        if fin_m60.size > 0
        else float("inf")
    )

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
        "ma60_thr_matched": ma60_thr_matched,
        "track_a_train_coverage": cov_tr_a,
    }


_DOMESTIC_PREFIXES = ("SHFE.", "DCE.", "CZCE.", "INE.", "GFEX.", "CFFEX.")


def _is_domestic_wall_clock_code(code: str) -> bool:
    nc = normalize_code(code).upper()
    return any(nc.startswith(p) for p in _DOMESTIC_PREFIXES)


def _parse_cutoff_close_ts(cutoff_text: str, *, is_shanghai_wall_clock: bool = False) -> int:
    """Parse `--data-cutoff` into inclusive bar-CLOSE timestamp bound (`close_ts <= cutoff_close_ts`, v5.8.4).

    - When `is_shanghai_wall_clock=True` (domestic Tianqin wall-clock epoch series), explicit `+08:00`
      strings preserve their Shanghai wall-clock literal time instead of subtracting 8 hours to UTC!
    - External / MT4 real-UTC series (`is_shanghai_wall_clock=False`) convert timezone-aware strings to UTC.
    """
    txt = str(cutoff_text).strip()
    if len(txt) == 10 and txt[4] == "-" and txt[7] == "-":
        d = dt.date.fromisoformat(txt)
        return int(dt.datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=dt.timezone.utc).timestamp()) + 1
    parsed = dt.datetime.fromisoformat(txt)
    if parsed.tzinfo is not None:
        if is_shanghai_wall_clock:
            sh_tz = dt.timezone(dt.timedelta(hours=8))
            parsed_sh = parsed.astimezone(sh_tz)
            parsed_utc = parsed_sh.replace(tzinfo=dt.timezone.utc)
        else:
            parsed_utc = parsed.astimezone(dt.timezone.utc)
    else:
        parsed_utc = parsed.replace(tzinfo=dt.timezone.utc)
    ts_val = int(parsed_utc.timestamp())
    if parsed_utc.hour == 23 and parsed_utc.minute == 59 and parsed_utc.second == 59:
        return ts_val + 1
    return ts_val


def _parse_cutoff_utc_excl(cutoff_text: str, *, is_shanghai_wall_clock: bool = False) -> int:
    """Backward-compatible wrapper returning close-timestamp upper bound (`close_ts <= bound`)."""
    return _parse_cutoff_close_ts(cutoff_text, is_shanghai_wall_clock=is_shanghai_wall_clock)


def _normalize_and_slice_series_dict(
    series_by_code: dict[str, OHLCVSeries],
    sub_series_by_code: dict[str, OHLCVSeries] | None = None,
    *,
    max_close_ts: int | None = None,
    data_cutoff: str | None = None,
) -> tuple[dict[str, OHLCVSeries], dict[str, OHLCVSeries] | None]:
    """Normalize dict keys via `normalize_code` (blocking alias/contract-month collisions) and slice `close_ts <= bound` (v5.8.4)."""
    has_cut_txt = bool(data_cutoff and str(data_cutoff).strip())
    norm_s: dict[str, OHLCVSeries] = {}
    for raw_k, ser in series_by_code.items():
        nk = normalize_code(raw_k)
        if nk in norm_s:
            raise DataBoundaryViolation(
                f"Duplicate normalized symbol key '{nk}' in series dict (alias collision, e.g. '{raw_k}')!"
            )
        sym_bound = max_close_ts
        if has_cut_txt:
            c_b = _parse_cutoff_close_ts(str(data_cutoff), is_shanghai_wall_clock=_is_domestic_wall_clock_code(nk))
            sym_bound = c_b if sym_bound is None else min(int(sym_bound), int(c_b))
        norm_s[nk] = slice_ohlc_series_to_close_cutoff(ser, int(sym_bound)) if sym_bound is not None else ser

    norm_sub: dict[str, OHLCVSeries] | None = None
    if sub_series_by_code is not None:
        sub_out: dict[str, OHLCVSeries] = {}
        for raw_k, sub_s in sub_series_by_code.items():
            if sub_s is None:
                continue
            nk = normalize_code(raw_k)
            if nk in sub_out:
                raise DataBoundaryViolation(f"Duplicate normalized sub-series key '{nk}'!")
            sym_bound_sub = max_close_ts
            if has_cut_txt:
                c_b_s = _parse_cutoff_close_ts(str(data_cutoff), is_shanghai_wall_clock=_is_domestic_wall_clock_code(nk))
                sym_bound_sub = c_b_s if sym_bound_sub is None else min(int(sym_bound_sub), int(c_b_s))
            if sym_bound_sub is not None:
                try:
                    sub_out[nk] = slice_ohlc_series_to_close_cutoff(sub_s, int(sym_bound_sub))
                except DataBoundaryViolation:
                    continue
            else:
                sub_out[nk] = sub_s
        norm_sub = sub_out if sub_out else None
    return norm_s, norm_sub


def _compute_dual_execution_scorecards(
    raw_sig_by_code: dict[str, np.ndarray],
    series_by_code: dict[str, OHLCVSeries],
    feats_by_code: dict[str, FeatureFrame],
    long_by_code: dict[str, Any],
    short_by_code: dict[str, Any],
    elig_by_code: dict[str, np.ndarray],
    *,
    barrier: BarrierSpec,
    primary_entry_mode: str,
    eval_horizon: int,
    horizons: tuple[int, ...],
    sub_series_by_code: dict[str, OHLCVSeries] | None = None,
    sub_series_provider: Callable[[str], OHLCVSeries | None] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build primary 3-denominator candidate scorecard + side-by-side `signal_close` vs `next_open` sensitivity (v5.8.3 Patch 4B/4C)."""
    sc_primary = build_candidate_scorecard(
        raw_sig_by_code,
        long_by_code,
        short_by_code,
        series_by_code,
        elig_by_code,
        horizon=eval_horizon,
        entry_mode=primary_entry_mode,
    )
    alt_mode = "next_open" if primary_entry_mode == "signal_close" else "signal_close"
    codes = sorted(series_by_code.keys())
    long_alt: dict[str, Any] = {}
    short_alt: dict[str, Any] = {}
    for c in codes:
        if sub_series_by_code is not None and c in sub_series_by_code:
            sub_c = sub_series_by_code.get(c)
        elif sub_series_provider is not None:
            sub_c = sub_series_provider(c)
        else:
            sub_c = None
        sig_log = feats_by_code[c].robust_vol_log
        long_alt[c] = compute_barrier_outcomes(
            series_by_code[c], sig_log, direction=1, barrier=barrier,
            max_horizon=MAX_HORIZON, horizons=horizons, entry_mode=alt_mode, sub_series=sub_c,
        )
        short_alt[c] = compute_barrier_outcomes(
            series_by_code[c], sig_log, direction=-1, barrier=barrier,
            max_horizon=MAX_HORIZON, horizons=horizons, entry_mode=alt_mode, sub_series=sub_c,
        )
        del sub_c
    sc_alt = build_candidate_scorecard(
        raw_sig_by_code,
        long_alt,
        short_alt,
        series_by_code,
        elig_by_code,
        horizon=eval_horizon,
        entry_mode=alt_mode,
    )
    sc_close, sc_next = (sc_primary, sc_alt) if primary_entry_mode == "signal_close" else (sc_alt, sc_primary)
    exp_c = float(sc_close["matured_filled_events"].get("expectancy_net_1t_sigma", 0.0))
    exp_n = float(sc_next["matured_filled_events"].get("expectancy_net_1t_sigma", 0.0))
    ret_ratio: float | None = float(exp_n / exp_c) if abs(exp_c) > 1e-12 else None
    cl_c = float(sc_close["cluster_equal_weighted"].get("cluster_expectancy_net_1t_sigma", 0.0))
    cl_n = float(sc_next["cluster_equal_weighted"].get("cluster_expectancy_net_1t_sigma", 0.0))
    cl_ret_ratio: float | None = float(cl_n / cl_c) if abs(cl_c) > 1e-12 else None
    exec_sens = {
        "primary_entry_mode": primary_entry_mode,
        "signal_close": sc_close,
        "next_open": sc_next,
        "next_open_expectancy_retention": ret_ratio,
        "next_open_cluster_expectancy_retention": cl_ret_ratio,
    }
    return sc_primary, exec_sens


def _build_can_score_now_mask(
    series: OHLCVSeries,
    ff: FeatureFrame,
    *,
    entry_mode: str,
) -> np.ndarray:
    """State 1 (`can_score_now`): strictly bar <= t close-known live scoring eligibility.

    ZERO truncation of the live tail (`n - max_horizon .. n - 1`) and ZERO peek at bar `t+1`.
    """
    n = series.n
    ew = (
        np.asarray(series.eval_window_mask, dtype=bool)
        if series.eval_window_mask is not None
        else np.ones(n, dtype=bool)
    )
    elig = ew & ff.valid_mask & ff.cost_floor_mask
    if entry_mode == "signal_close":
        elig = elig & (~series.is_limit_lock)
    return elig


def _build_decision_elig_mask(
    series: OHLCVSeries,
    ff: FeatureFrame,
    *,
    entry_mode: str,
    max_horizon: int = MAX_HORIZON,
) -> np.ndarray:
    """Matured historical evaluation eligibility: `can_score_now` AND forward `max_horizon` matured
    (still ZERO bar t+1 fillability peek; single-side fill filter is applied post-decision)."""
    idx = np.arange(series.n, dtype=np.int64)
    return _build_can_score_now_mask(series, ff, entry_mode=entry_mode) & (idx < (series.n - int(max_horizon)))


def predict_frozen_bundle_live(
    bundle: FrozenStepABundle,
    series: OHLCVSeries,
) -> dict[str, Any]:
    """Strictly causal live bar-by-bar inference on a FrozenStepABundle (v5.8).

    NEVER calls `compute_barrier_outcomes`, NEVER reads bar `t+1`, and NEVER drops the latest
    `max_horizon` live tail bars — guarantees exact bit-for-bit parity (`< 1e-13`) between
    streaming `series[:t+1]` and historical batch scoring at bar `t`.
    """
    ff = compute_feature_frame(series, include_families=bundle.include_families)
    if tuple(ff.names) != bundle.ref_feature_names:
        raise DataBoundaryViolation("Live inference feature schema mismatch against FrozenStepABundle!")

    n = series.n
    can_score = _build_can_score_now_mask(series, ff, entry_mode=bundle.entry_mode)
    dec_cost = compute_decision_cost_1t_sigma(series, ff.robust_vol_log, slippage_ticks=1.0)

    g_long_a = np.full(n, np.nan, dtype=np.float64)
    g_short_a = np.full(n, np.nan, dtype=np.float64)
    s_sym_a = np.full(n, np.nan, dtype=np.float64)
    sig_a = np.zeros(n, dtype=np.int8)
    sig_b = np.zeros(n, dtype=np.int8)
    sig_3c = np.zeros(n, dtype=np.int8)
    sig_m60 = np.zeros(n, dtype=np.int8)
    p_move_l = np.full(n, np.nan, dtype=np.float64)
    p_move_s = np.full(n, np.nan, dtype=np.float64)
    p_dir_l = np.full(n, np.nan, dtype=np.float64)
    p_dir_s = np.full(n, np.nan, dtype=np.float64)
    vol_pm = np.full(n, np.nan, dtype=np.float64)
    q_edge = np.full(n, np.nan, dtype=np.float64)

    if np.any(can_score):
        prep = bundle.preprocessor
        X_ev = prep.transform(ff.values[can_score])
        X_ev_ref = X_ev * prep.keep_parity.astype(np.float64)
        c1 = dec_cost[can_score]
        h_idx = int(bundle.eval_horizon) - 1

        ga_l, cif_l, ga_s, cif_s = bundle.track_a_model.predict_mirrored_net_edge(
            X_ev,
            X_ev_ref,
            horizon=bundle.eval_horizon,
            tp_mult=bundle.barrier.tp_mult,
            sl_mult=bundle.barrier.sl_mult,
            cost_long=c1,
            cost_short=c1,
        )
        dec_a = apply_symmetric_double_gate(
            ga_l, ga_s, tau_abs=bundle.tau_abs_a, tau_diff=bundle.tau_diff_a
        )
        g_long_a[can_score] = ga_l
        g_short_a[can_score] = ga_s
        s_sym_a[can_score] = dec_a.s_sym
        sig_a[can_score] = dec_a.signal
        p_move_l[can_score] = cif_l.p_move[:, h_idx]
        p_move_s[can_score] = cif_s.p_move[:, h_idx]
        p_dir_l[can_score] = cif_l.p_dir_given_move[:, h_idx]
        p_dir_s[can_score] = cif_s.p_dir_given_move[:, h_idx]

        gb_l = bundle.track_b_model.predict(X_ev) - c1
        gb_s = bundle.track_b_model.predict(X_ev_ref) - c1
        dec_b = apply_symmetric_double_gate(
            gb_l,
            gb_s,
            tau_abs=bundle.tau_abs_b,
            tau_diff=bundle.tau_diff_b,
            allow_tie_at_positive_threshold=True,
        )
        sig_b[can_score] = dec_b.signal

        g3_l = bundle.three_class_model.predict_net_edge(
            X_ev, tp_mult=bundle.barrier.tp_mult, sl_mult=bundle.barrier.sl_mult, cost_sigma=c1
        )
        g3_s = bundle.three_class_model.predict_net_edge(
            X_ev_ref, tp_mult=bundle.barrier.tp_mult, sl_mult=bundle.barrier.sl_mult, cost_sigma=c1
        )
        dec_3c = apply_symmetric_double_gate(
            g3_l, g3_s, tau_abs=bundle.tau_abs_3c, tau_diff=bundle.tau_diff_3c
        )
        sig_3c[can_score] = dec_3c.signal

        m60_v = ff.ma60_slope_8[can_score] if ff.ma60_slope_8 is not None else ff.values[can_score, bundle.ma60_col_idx]
        sig_m60[can_score] = np.where(
            m60_v > bundle.ma60_thr, 1, np.where(m60_v < -bundle.ma60_thr, -1, 0)
        ).astype(np.int8)

        vol_pm[can_score] = bundle.vol_move_baseline.predict_move_prob(X_ev)
        qm_l, qae_l = bundle.quantile_layer.predict(X_ev)
        qm_s, qae_s = bundle.quantile_layer.predict(X_ev_ref)
        q_edge[can_score] = np.where(
            dec_a.signal == 1, qm_l - qae_l, np.where(dec_a.signal == -1, qm_s - qae_s, np.nan)
        )

    last_i = n - 1
    latest = (
        {
            "bar_idx": last_i,
            "open_ts": int(series.open_ts[last_i]),
            "close_ts": int(series.close_ts[last_i]),
            "can_score_now": bool(can_score[last_i]),
            "decision_cost_1t_sigma": float(dec_cost[last_i]) if np.isfinite(dec_cost[last_i]) else None,
            "g_long_a": float(g_long_a[last_i]) if np.isfinite(g_long_a[last_i]) else None,
            "g_short_a": float(g_short_a[last_i]) if np.isfinite(g_short_a[last_i]) else None,
            "s_sym_a": float(s_sym_a[last_i]) if np.isfinite(s_sym_a[last_i]) else None,
            "intended_signal_a": int(sig_a[last_i]),
            "intended_signal_b": int(sig_b[last_i]),
            "intended_signal_3c": int(sig_3c[last_i]),
            "intended_signal_m60": int(sig_m60[last_i]),
            "p_move_long": float(p_move_l[last_i]) if np.isfinite(p_move_l[last_i]) else None,
            "p_move_short": float(p_move_s[last_i]) if np.isfinite(p_move_s[last_i]) else None,
            "p_dir_long": float(p_dir_l[last_i]) if np.isfinite(p_dir_l[last_i]) else None,
            "p_dir_short": float(p_dir_s[last_i]) if np.isfinite(p_dir_s[last_i]) else None,
        }
        if n > 0
        else None
    )
    return {
        "can_score_now": can_score,
        "decision_cost_1t_sigma": dec_cost,
        "g_long_a": g_long_a,
        "g_short_a": g_short_a,
        "s_sym_a": s_sym_a,
        "intended_signal_a": sig_a,
        "intended_signal_b": sig_b,
        "intended_signal_3c": sig_3c,
        "intended_signal_m60": sig_m60,
        "p_move_long": p_move_l,
        "p_move_short": p_move_s,
        "p_dir_long": p_dir_l,
        "p_dir_short": p_dir_s,
        "vol_pred_pmove": vol_pm,
        "quantile_mfe_minus_mae": q_edge,
        "latest": latest,
    }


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
    out_sig_m60_matched: dict[str, np.ndarray] = {}
    out_raw_a: dict[str, np.ndarray] = {}
    out_raw_b: dict[str, np.ndarray] = {}
    out_raw_3c: dict[str, np.ndarray] = {}
    out_raw_m60: dict[str, np.ndarray] = {}
    out_raw_m60_matched: dict[str, np.ndarray] = {}
    out_g_long_a: dict[str, np.ndarray] = {}
    out_g_short_a: dict[str, np.ndarray] = {}
    out_gross_long_a: dict[str, np.ndarray] = {}
    out_gross_short_a: dict[str, np.ndarray] = {}
    out_s_sym_a: dict[str, np.ndarray] = {}
    out_p_move_l: dict[str, np.ndarray] = {}
    out_p_move_s: dict[str, np.ndarray] = {}
    out_p_dir_l: dict[str, np.ndarray] = {}
    out_p_dir_s: dict[str, np.ndarray] = {}
    out_vol_pmove: dict[str, np.ndarray] = {}
    out_q_edge: dict[str, np.ndarray] = {}

    h_idx = int(eval_horizon) - 1
    for code in sorted(series_by_code.keys()):
        n = series_by_code[code].n
        raw_a = np.zeros(n, dtype=np.int8)
        raw_b = np.zeros(n, dtype=np.int8)
        raw_3c = np.zeros(n, dtype=np.int8)
        raw_m60 = np.zeros(n, dtype=np.int8)
        raw_m60_matched = np.zeros(n, dtype=np.int8)
        g_long_a_arr = np.full(n, np.nan, dtype=np.float64)
        g_short_a_arr = np.full(n, np.nan, dtype=np.float64)
        gross_long_a_arr = np.full(n, np.nan, dtype=np.float64)
        gross_short_a_arr = np.full(n, np.nan, dtype=np.float64)
        s_sym_a = np.full(n, np.nan, dtype=np.float64)
        p_move_l_arr = np.full(n, np.nan, dtype=np.float64)
        p_move_s_arr = np.full(n, np.nan, dtype=np.float64)
        p_dir_l_arr = np.full(n, np.nan, dtype=np.float64)
        p_dir_s_arr = np.full(n, np.nan, dtype=np.float64)
        v_pm = np.full(n, np.nan, dtype=np.float64)
        q_ed = np.full(n, np.nan, dtype=np.float64)

        m = masks_by_code[code]
        lo = long_by_code[code]
        so = short_by_code[code]
        if np.any(m):
            ff = feats_by_code[code]
            X_ev = prep.transform(ff.values[m])
            X_ev_ref = X_ev * prep.keep_parity.astype(np.float64)
            # v5.8: Canonical bar-t close-known decision cost (exact parity with `predict_frozen_bundle_live`)
            c1_ex_l = compute_decision_cost_1t_sigma(series_by_code[code], ff.robust_vol_log, slippage_ticks=1.0)[m]
            c1_ex_s = c1_ex_l

            ga_l, cif_l, ga_s, cif_s = model_a.predict_mirrored_net_edge(
                X_ev,
                X_ev_ref,
                horizon=eval_horizon,
                tp_mult=barrier.tp_mult,
                sl_mult=barrier.sl_mult,
                cost_long=c1_ex_l,
                cost_short=c1_ex_s,
            )
            dec_a = apply_symmetric_double_gate(
                ga_l, ga_s, tau_abs=fitted["tau_abs_a"], tau_diff=fitted["tau_diff_a"]
            )
            raw_a[m] = dec_a.signal
            g_long_a_arr[m] = ga_l
            g_short_a_arr[m] = ga_s
            gross_long_a_arr[m] = ga_l + c1_ex_l
            gross_short_a_arr[m] = ga_s + c1_ex_s
            s_sym_a[m] = dec_a.s_sym
            p_move_l_arr[m] = cif_l.p_move[:, h_idx]
            p_move_s_arr[m] = cif_s.p_move[:, h_idx]
            p_dir_l_arr[m] = cif_l.p_dir_given_move[:, h_idx]
            p_dir_s_arr[m] = cif_s.p_dir_given_move[:, h_idx]

            gb_l = model_b.predict(X_ev) - c1_ex_l
            gb_s = model_b.predict(X_ev_ref) - c1_ex_s
            dec_b = apply_symmetric_double_gate(
                gb_l,
                gb_s,
                tau_abs=fitted["tau_abs_b"],
                tau_diff=fitted["tau_diff_b"],
                allow_tie_at_positive_threshold=True,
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
            thr_m = fitted.get("ma60_thr_matched", thr)
            if thr_m is None:
                thr_m = thr
            raw_m60_matched[m] = np.where(m60_v > thr_m, 1, np.where(m60_v < -thr_m, -1, 0)).astype(np.int8)

            v_pm[m] = vol_base.predict_move_prob(X_ev)
            qm_l, qae_l = q_layer.predict(X_ev)
            qm_s, qae_s = q_layer.predict(X_ev_ref)
            q_ed[m] = np.where(dec_a.signal == 1, qm_l - qae_l, np.where(dec_a.signal == -1, qm_s - qae_s, np.nan))

        out_raw_a[code] = raw_a
        out_raw_b[code] = raw_b
        out_raw_3c[code] = raw_3c
        out_raw_m60[code] = raw_m60
        out_raw_m60_matched[code] = raw_m60_matched
        out_sig_a[code] = _filter_exec_signals(raw_a, lo, so)
        out_sig_b[code] = _filter_exec_signals(raw_b, lo, so)
        out_sig_3c[code] = _filter_exec_signals(raw_3c, lo, so)
        out_sig_m60[code] = _filter_exec_signals(raw_m60, lo, so)
        out_sig_m60_matched[code] = _filter_exec_signals(raw_m60_matched, lo, so)
        out_g_long_a[code] = g_long_a_arr
        out_g_short_a[code] = g_short_a_arr
        out_gross_long_a[code] = gross_long_a_arr
        out_gross_short_a[code] = gross_short_a_arr
        out_s_sym_a[code] = s_sym_a
        out_p_move_l[code] = p_move_l_arr
        out_p_move_s[code] = p_move_s_arr
        out_p_dir_l[code] = p_dir_l_arr
        out_p_dir_s[code] = p_dir_s_arr
        out_vol_pmove[code] = v_pm
        out_q_edge[code] = q_ed

    return {
        "track_a": out_sig_a,
        "track_b": out_sig_b,
        "three_class": out_sig_3c,
        "ma60": out_sig_m60,
        "ma60_matched": out_sig_m60_matched,
        "raw_track_a": out_raw_a,
        "raw_track_b": out_raw_b,
        "raw_three_class": out_raw_3c,
        "raw_ma60": out_raw_m60,
        "raw_ma60_matched": out_raw_m60_matched,
        "g_long_a": out_g_long_a,
        "g_short_a": out_g_short_a,
        "gross_long_a": out_gross_long_a,
        "gross_short_a": out_gross_short_a,
        "s_sym_a": out_s_sym_a,
        "p_move_long": out_p_move_l,
        "p_move_short": out_p_move_s,
        "p_dir_long": out_p_dir_l,
        "p_dir_short": out_p_dir_s,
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
        pooled_n1_all: list[np.ndarray] = []

        for c in codes:
            lo, so = long_by_code[c], short_by_code[c]
            elig = elig_by_code[c]
            sig = sig_by_code[c]
            m_all = compute_signal_metrics(
                sig, lo, so, eligible_mask=elig, horizon=h, cluster_ids=cluster_ids_by_code[c]
            )
            act_c = elig & (sig != 0)
            if np.any(act_c):
                n1_l_h = lo.net_ret_1t_by_h[h] if h in lo.net_ret_1t_by_h else lo.net_ret_1t_sigma
                n1_s_h = so.net_ret_1t_by_h[h] if h in so.net_ret_1t_by_h else so.net_ret_1t_sigma
                r_c = np.where(sig[act_c] == 1, n1_l_h[act_c], n1_s_h[act_c])
                r_c_fin = r_c[np.isfinite(r_c)]
                if r_c_fin.size > 0:
                    pooled_n1_all.append(r_c_fin)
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

        ex_top5_sum = 0.0
        if pooled_n1_all:
            cat_n1 = np.sort(np.concatenate(pooled_n1_all))
            k_drop = max(0, int(np.floor(0.05 * cat_n1.size)))
            ex_top5_sum = float(np.sum(cat_n1[: cat_n1.size - k_drop]))

        h_block: dict[str, Any] = {
            "n_signals_all": n_sig_tot,
            "n_signals_first_trigger": n_ft_tot,
            "ex_top5pct_net_1t_sum": ex_top5_sum,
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

    # Per-symbol causal within-(symbol, tertile) volatility stratification at `eval_horizon` (v5.8.3 Patch 4A)
    strat = evaluate_matched_volatility_stratification(
        np.concatenate([feats_by_code[c].causal_vol_pct for c in codes]),
        np.concatenate([sig_by_code[c] for c in codes]),
        np.concatenate([baseline_by_code[c] for c in codes]),
        np.concatenate([long_by_code[c].net_ret_1t_by_h[eval_horizon] for c in codes]),
        np.concatenate([short_by_code[c].net_ret_1t_by_h[eval_horizon] for c in codes]),
        np.concatenate([elig_by_code[c] for c in codes]),
        symbol_codes=np.concatenate([np.full(series_by_code[c].n, c, dtype=object) for c in codes]),
    )

    return {
        "total_unique_event_clusters": total_unique_clusters,
        "by_horizon": by_horizon,
        "matched_volatility_audit": {
            "eval_horizon": eval_horizon,
            "comparable": strat.comparable,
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
    sub_series_provider: Callable[[str], OHLCVSeries | None] | None = None,
    data_cutoff: str | None = None,
    train_start_year: int = 2025,
    train_end_year: int | None = None,
    panel_balance_mode: str = "none",
    capture_oof_fold_bundles: bool = True,
) -> tuple[dict[str, Any], FrozenStepABundle]:
    """Run synchronized walk-forward Step A (default 2025; >= 2026 strictly excluded) and freeze bundle.

    Enforces MT4 Protocol Iron Red Lines 2 & 3 at function entry:
    - `USDCNH` is physically blacklisted from any trend training pool.
    - Domestic futures & MT4 global symbols can NEVER be pooled in the same Step A fit.
    """
    if panel_balance_mode not in ("none", "archive_v2"):
        raise ValueError(f"Unsupported panel_balance_mode '{panel_balance_mode}'; expected 'none' or 'archive_v2'")
    # Patch 3B / v5.8.4 Patch 4: Normalize symbol keys & slice `close_ts <= data_cutoff` with Shanghai wall-clock awareness!
    series_by_code, sub_series_by_code = _normalize_and_slice_series_dict(
        series_by_code, sub_series_by_code, data_cutoff=data_cutoff
    )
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
    # v5.8.4 Patch 4.2: Slice unclosed cross-midnight boundary bars (`close_ts <= req_max_ts`) so Step B never deadlocks!
    if max(eval_close_maxs) > req_max_ts:
        series_by_code, sub_series_by_code = _normalize_and_slice_series_dict(
            series_by_code, sub_series_by_code, max_close_ts=req_max_ts
        )
        eval_close_mins, eval_close_maxs, eval_open_mins, eval_open_maxs = [], [], [], []
        for c in codes:
            s = series_by_code[c]
            ew = np.asarray(s.eval_window_mask, dtype=bool) if s.eval_window_mask is not None else np.ones(s.n, dtype=bool)
            if not np.any(ew):
                raise DataBoundaryViolation(f"Symbol {c} has zero bars with close_ts <= {req_max_ts}!")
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
        min_ts = min(eval_close_mins)
        max_ts = max(eval_close_maxs) + 1
        actual_min_open_ts = min(eval_open_mins)
        actual_max_open_ts = max(eval_open_maxs)
    if max(eval_close_maxs) > req_max_ts:
        raise DataBoundaryViolation(
            f"Step A close_ts ({max(eval_close_maxs)}) leaked past req_max_ts ({req_max_ts})!"
        )

    sub_getter, sub_loaded_codes = _wrap_sliced_sub_provider(
        sub_series_by_code, sub_series_provider, max_close_ts=req_max_ts, data_cutoff=data_cutoff
    )
    feats_by_code, long_by_code, short_by_code = _prepare_symbol_features_and_outcomes(
        series_by_code,
        barrier=barrier,
        include_families=include_families,
        entry_mode=entry_mode,
        horizons=horizons,
        sub_series_provider=sub_getter,
    )

    ref_names = list(feats_by_code[codes[0]].names)
    ref_parity = feats_by_code[codes[0]].parity.copy()
    ma60_col_idx = ref_names.index("ma_slope_60_8") if "ma_slope_60_8" in ref_names else 0

    folds = _build_step_a_wf_folds(
        min_ts,
        max_ts,
        int(train_start_year),
        eff_end_year,
        is_mt4_pool=is_mt4_pool,
        n_folds=n_folds,
        tf_sec=tf_sec,
    )
    use_n_folds = len(folds)

    oof_a = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_raw_a = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_b = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_3c = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_m60 = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_m60_matched = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_elig = {c: np.zeros(series_by_code[c].n, dtype=bool) for c in codes}
    oof_pm_l = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
    oof_pm_s = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
    oof_pd_l = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
    oof_pd_s = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
    oof_vpm_map = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
    oof_vol_pmove: list[float] = []
    oof_q_edges: list[float] = []
    fold_reports: list[dict[str, Any]] = []
    oof_fold_windows: list[dict[str, Any]] = []
    oof_fold_bundles_by_year: dict[int, FrozenStepABundle] = {}

    def _collect_pool(masks: dict[str, np.ndarray]) -> tuple[Any, ...]:
        pw_by_code: dict[str, np.ndarray] | None = None
        if panel_balance_mode == "archive_v2":
            pw_by_code, _ = compute_archive_panel_weights(series_by_code, masks)
        return _collect_pool_from_frames(
            codes,
            masks,
            feats_by_code,
            long_by_code,
            short_by_code,
            horizons,
            ma60_col_idx,
            panel_weights_by_code=pw_by_code,
        )

    # v5.8.4 Patch 1: Keep all ex-ante eligible episodes where at least one side can mature;
    # single-side t+1 limit-lock crashes enter via side-specific sample weights (NEVER drop via lo.fillable & so.fillable!)
    decision_elig_by_code = {
        c: _build_decision_elig_mask(series_by_code[c], feats_by_code[c], entry_mode=entry_mode)
        for c in codes
    }
    train_elig_by_code = {
        c: decision_elig_by_code[c] & (long_by_code[c].fillable | short_by_code[c].fillable)
        for c in codes
    }

    for fold in folds:
        tr_masks: dict[str, np.ndarray] = {}
        va_masks: dict[str, np.ndarray] = {}
        for c in codes:
            ser, lo, so = series_by_code[c], long_by_code[c], short_by_code[c]
            out_end = np.maximum(ser.close_ts, np.maximum(lo.outcome_end_ts, so.outcome_end_ts))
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
            oof_raw_a[c][vm] = scored["raw_track_a"][c][vm]
            oof_b[c][vm] = scored["track_b"][c][vm]
            oof_3c[c][vm] = scored["three_class"][c][vm]
            oof_m60[c][vm] = scored["ma60"][c][vm]
            oof_m60_matched[c][vm] = scored["ma60_matched"][c][vm]
            oof_elig[c][vm] = True
            oof_pm_l[c][vm] = scored["p_move_long"][c][vm]
            oof_pm_s[c][vm] = scored["p_move_short"][c][vm]
            oof_pd_l[c][vm] = scored["p_dir_long"][c][vm]
            oof_pd_s[c][vm] = scored["p_dir_short"][c][vm]
            oof_vpm_map[c][vm] = scored["vol_pred_pmove"][c][vm]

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

        if capture_oof_fold_bundles:
            tr_close_maxs = [int(series_by_code[c].close_ts[tr_masks[c]].max()) for c in codes if np.any(tr_masks[c])]
            fold_max_tr_close = max(tr_close_maxs) if tr_close_maxs else int(fold.train_end_ts)
            dt_v0 = dt.datetime.fromtimestamp(int(fold.val_start_ts), tz=dt.timezone.utc)
            dt_v1 = dt.datetime.fromtimestamp(int(fold.val_end_ts), tz=dt.timezone.utc)
            is_exact_cal_year = (
                dt_v0.month == 1
                and dt_v0.day == 1
                and dt_v0.hour == 0
                and dt_v1.year == dt_v0.year + 1
                and dt_v1.month == 1
                and dt_v1.day == 1
                and dt_v1.hour == 0
            )
            val_year_opt = int(dt_v0.year) if is_exact_cal_year else None
            fold_bnd = FrozenStepABundle(
                schema="self_learner_v5_8_6_oof_fold_bundle",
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
                preprocessor=fitted["prep"],
                track_a_model=fitted["model_a"],
                track_b_model=fitted["model_b"],
                three_class_model=fitted["model_3c"],
                quantile_layer=fitted["q_layer"],
                vol_move_baseline=fitted["vol_base"],
                tau_abs_a=fitted["tau_abs_a"],
                tau_diff_a=fitted["tau_diff_a"],
                tau_abs_b=fitted["tau_abs_b"],
                tau_diff_b=fitted["tau_diff_b"],
                tau_abs_3c=fitted["tau_abs_3c"],
                tau_diff_3c=fitted["tau_diff_3c"],
                ma60_thr=fitted["ma60_thr"],
                ma60_thr_matched=fitted["ma60_thr_matched"],
                track_b_rules_text="",
                data_cutoff=data_cutoff,
                train_start_year=int(train_start_year),
                train_end_year=(val_year_opt - 1) if val_year_opt is not None else int(eff_end_year),
                max_train_close_ts=int(fold_max_tr_close),
            )
            oof_fold_windows.append(
                {
                    "fold_id": int(fold.fold_id),
                    "val_year": val_year_opt,
                    "val_start_ts": int(fold.val_start_ts),
                    "val_end_ts": int(fold.val_end_ts),
                    "train_end_ts": int(fold.train_end_ts),
                    "max_train_close_ts": int(fold_max_tr_close),
                    "bundle": fold_bnd,
                }
            )
            if val_year_opt is not None:
                oof_fold_bundles_by_year[val_year_opt] = fold_bnd

        fold_reports.append(
            {
                "fold_id": fold.fold_id,
                "n_kept_features": len(fitted["prep"].keep_names),
                "track_a_train_coverage": float(fitted["track_a_train_coverage"]),
                "ma60_thr_fixed10": float(fitted["ma60_thr"]),
                "ma60_thr_matched": float(fitted["ma60_thr_matched"]),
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
    agg_m60_matched = _aggregate_evaluation_block(
        oof_m60_matched, oof_m60_matched, series_by_code, feats_by_code, long_by_code, short_by_code, oof_elig,
        horizons=horizons, eval_horizon=eval_horizon, run_permutation=False,
    )
    prob_cal_oof = compute_prob_calibration_and_brier(
        oof_a, oof_pm_l, oof_pm_s, oof_pd_l, oof_pd_s, long_by_code, short_by_code, oof_elig,
        horizon=eval_horizon, vol_pred_pmove_by_code=oof_vpm_map,
    )
    day_shift_sec = infer_trading_day_shift_seconds(codes, is_mt4_pool=is_mt4_pool)
    blk_boot_oof = synchronized_calendar_block_bootstrap(
        oof_a,
        {c: long_by_code[c].net_ret_1t_by_h[eval_horizon] for c in codes},
        {c: short_by_code[c].net_ret_1t_by_h[eval_horizon] for c in codes},
        {c: series_by_code[c].close_ts for c in codes},
        oof_elig,
        block_days=10,
        n_boot=500,
        day_shift_seconds=day_shift_sec,
    )
    daily_net_a, daily_ex_m60, daily_ex_m60_matched, daily_bucket_audit = _compute_daily_opportunity_series_v586(
        oof_a,
        oof_m60,
        long_by_code,
        short_by_code,
        series_by_code,
        oof_elig,
        eval_horizon=eval_horizon,
        m60_matched_sig_by_code=oof_m60_matched,
        day_shift_seconds=day_shift_sec,
    )
    scorecard_oof, exec_sens_oof = _compute_dual_execution_scorecards(
        oof_raw_a,
        series_by_code,
        feats_by_code,
        long_by_code,
        short_by_code,
        oof_elig,
        barrier=barrier,
        primary_entry_mode=entry_mode,
        eval_horizon=eval_horizon,
        horizons=horizons,
        sub_series_provider=sub_getter,
    )

    # Fit FULL-dev FrozenStepABundle (zero 2026 exposure)
    panel_balance_audit: dict[str, Any] | None = None
    if panel_balance_mode == "archive_v2":
        _, panel_balance_audit = compute_archive_panel_weights(series_by_code, train_elig_by_code)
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
        schema="self_learner_v5_8_frozen_bundle",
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
        ma60_thr_matched=full_fit["ma60_thr_matched"],
        track_b_rules_text=full_fit["model_b"].export_rules_text(preprocessor=full_fit["prep"]),
        data_cutoff=data_cutoff,
        train_start_year=int(train_start_year),
        train_end_year=int(eff_end_year),
        max_train_close_ts=int(max_ts - 1),
        oof_fold_bundles=oof_fold_bundles_by_year if oof_fold_bundles_by_year else None,
        oof_fold_windows=oof_fold_windows if oof_fold_windows else None,
    )

    report = {
        "schema": "self_learner_v5_8_step_a_report",
        "timeframe": timeframe,
        "train_start_year": int(train_start_year),
        "train_end_year": int(eff_end_year),
        "max_train_close_ts": int(max_ts - 1),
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
        "subbar_5m_available_symbols": int(len(sub_loaded_codes)),
        "panel_balance_mode": panel_balance_mode,
        "panel_balance_audit": panel_balance_audit,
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
        "ma60_matched_baseline": agg_m60_matched,
        "probability_calibration": prob_cal_oof,
        "candidate_scorecard": scorecard_oof,
        "execution_sensitivity": exec_sens_oof,
        "calendar_block_bootstrap": blk_boot_oof,
        "daily_bucketing_audit": daily_bucket_audit,
        "daily_net_1t_by_day": daily_net_a,
        "daily_excess_vs_ma60_by_day": daily_ex_m60,
        "daily_excess_vs_ma60_fixed10_by_day": daily_ex_m60,
        "daily_excess_vs_ma60_matched_by_day": daily_ex_m60_matched,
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
    sub_series_provider: Callable[[str], OHLCVSeries | None] | None = None,
    data_cutoff: str | None = None,
    train_start_year: int = 2025,
    train_end_year: int | None = None,
    panel_balance_mode: str = "none",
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
            sub_series_provider=sub_series_provider,
            data_cutoff=data_cutoff,
            train_start_year=train_start_year,
            train_end_year=train_end_year,
            panel_balance_mode=panel_balance_mode,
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


def _compute_symbol_silence_diagnostics(
    ser: OHLCVSeries,
    ff: FeatureFrame,
    lo: Any,
    so: Any,
    elig: np.ndarray,
    exec_sig_a: np.ndarray,
    exec_sig_m60: np.ndarray,
    gross_l_a: np.ndarray,
    gross_s_a: np.ndarray,
    s_sym_a: np.ndarray,
    *,
    bundle: FrozenStepABundle,
    ref_cost_sigma: float = 0.05,
) -> dict[str, Any]:
    """Read-only negative-control / silence probe diagnostics (v5.8 — e.g. USDCNH H3+C1).

    Separates mechanical `cost_floor_mask` blocking from true OHLC chop recognition (via fixed
    low-friction `ref_cost_sigma=0.05` counterfactual) and computes equal-frequency Top-K `MA60`
    residual-loss matching without altering any model weights or thresholds.
    """
    n = ser.n
    idx = np.arange(n, dtype=np.int64)
    ew = np.asarray(ser.eval_window_mask, dtype=bool) if ser.eval_window_mask is not None else np.ones(n, dtype=bool)
    valid_matured = ew & ff.valid_mask & (idx < (n - int(MAX_HORIZON)))
    if bundle.entry_mode == "signal_close":
        valid_matured = valid_matured & (~ser.is_limit_lock)
    n_vm = int(np.sum(valid_matured))
    n_cf_pass = int(np.sum(valid_matured & ff.cost_floor_mask))
    cost_floor_pass_rate = float(n_cf_pass) / float(max(1, n_vm))

    n_e = int(np.sum(elig))
    c1_e = lo.exante_cost_1t_sigma[elig]
    c1_fin = c1_e[np.isfinite(c1_e)]
    med_c1 = float(np.median(c1_fin)) if c1_fin.size > 0 else None

    act_a = elig & (exec_sig_a != 0)
    act_m60 = elig & (exec_sig_m60 != 0)
    n_a = int(np.sum(act_a))
    n_m60 = int(np.sum(act_m60))
    cov_a = float(n_a) / float(max(1, n_e))
    cov_m60 = float(n_m60) / float(max(1, n_e))
    shrink_vs_m60 = float(cov_a / cov_m60) if cov_m60 > 1e-12 else None

    # Fixed low-friction reference coverage (separates spread-size blocking from pure chop recognition!)
    ref_raw = np.zeros(n, dtype=np.int8)
    if n_e > 0:
        gl_ref = gross_l_a[elig] - float(ref_cost_sigma)
        gs_ref = gross_s_a[elig] - float(ref_cost_sigma)
        dec_ref = apply_symmetric_double_gate(
            gl_ref, gs_ref, tau_abs=bundle.tau_abs_a, tau_diff=bundle.tau_diff_a
        )
        ref_raw[elig] = dec_ref.signal
    ref_exec = _filter_exec_signals(ref_raw, lo, so)
    n_ref = int(np.sum(elig & (ref_exec != 0)))
    ref_cov = float(n_ref) / float(max(1, n_e))

    max_gross = np.maximum(gross_l_a[elig], gross_s_a[elig]) if n_e > 0 else np.empty(0, dtype=np.float64)
    mg_fin = max_gross[np.isfinite(max_gross)]
    mean_gross_edge = float(np.mean(mg_fin)) if mg_fin.size > 0 else None

    ss_e = s_sym_a[elig] if n_e > 0 else np.empty(0, dtype=np.float64)
    ss_fin = ss_e[np.isfinite(ss_e)]
    mean_abs_s_sym = float(np.mean(np.abs(ss_fin))) if ss_fin.size > 0 else None

    h = int(bundle.eval_horizon)
    n1_l = lo.net_ret_1t_by_h[h]
    n1_s = so.net_ret_1t_by_h[h]

    res_net_1t: float | None = None
    if n_a > 0:
        ra = np.where(exec_sig_a[act_a] == 1, n1_l[act_a], n1_s[act_a])
        ra_fin = ra[np.isfinite(ra)]
        res_net_1t = float(np.mean(ra_fin)) if ra_fin.size > 0 else None

    m60_frozen_net_1t: float | None = None
    if n_m60 > 0:
        rm = np.where(exec_sig_m60[act_m60] == 1, n1_l[act_m60], n1_s[act_m60])
        rm_fin = rm[np.isfinite(rm)]
        m60_frozen_net_1t = float(np.mean(rm_fin)) if rm_fin.size > 0 else None

    # Equal-frequency Top-K MA60 residual loss control (K = n_a)
    m60_topk_net_1t: float | None = None
    if n_a > 0 and n_e > 0:
        m60_slope = ff.ma60_slope_8 if ff.ma60_slope_8 is not None else ff.values[:, bundle.ma60_col_idx]
        cand_idx = np.where(elig & np.isfinite(m60_slope) & (m60_slope != 0.0))[0]
        if cand_idx.size > 0:
            cand_dir = np.where(m60_slope[cand_idx] > 0.0, 1, -1).astype(np.int8)
            cand_fill = np.where(cand_dir == 1, lo.fillable[cand_idx], so.fillable[cand_idx])
            cand_idx = cand_idx[cand_fill]
            cand_dir = cand_dir[cand_fill]
            if cand_idx.size > 0:
                order = np.argsort(-np.abs(m60_slope[cand_idx]), kind="mergesort")
                k_take = min(n_a, int(order.size))
                top_idx = cand_idx[order[:k_take]]
                top_dir = cand_dir[order[:k_take]]
                rtk = np.where(top_dir == 1, n1_l[top_idx], n1_s[top_idx])
                rtk_fin = rtk[np.isfinite(rtk)]
                m60_topk_net_1t = float(np.mean(rtk_fin)) if rtk_fin.size > 0 else None

    delta_vs_topk = (
        float(res_net_1t - m60_topk_net_1t)
        if (res_net_1t is not None and m60_topk_net_1t is not None)
        else None
    )

    return {
        "n_valid_matured_bars": n_vm,
        "n_eligible_bars": n_e,
        "cost_floor_pass_rate": cost_floor_pass_rate,
        "median_cost_1t_sigma": med_c1,
        "actual_net_coverage": cov_a,
        "ma60_coverage": cov_m60,
        "shrinkage_vs_ma60": shrink_vs_m60,
        "ref_friction_sigma": float(ref_cost_sigma),
        "ref_friction_coverage": ref_cov,
        "mean_gross_edge_sigma": mean_gross_edge,
        "mean_abs_s_sym": mean_abs_s_sym,
        "residual_n_trades": n_a,
        "residual_net_1t_mean": res_net_1t,
        "ma60_frozen_n_trades": n_m60,
        "ma60_frozen_net_1t_mean": m60_frozen_net_1t,
        "ma60_top_k_matched_net_1t_mean": m60_topk_net_1t,
        "residual_minus_ma60_topk_net_1t": delta_vs_topk,
    }


def run_zero_shot_oob_on_series_dict(
    bundle: FrozenStepABundle,
    series_oob_by_code: dict[str, OHLCVSeries],
    *,
    sub_series_oob_by_code: dict[str, OHLCVSeries] | None = None,
    sub_series_provider: Callable[[str], OHLCVSeries | None] | None = None,
    n_perms: int = 500,
    seed: int = 20260101,
    data_cutoff: str | None = None,
    allow_pre2025_eval: bool = False,
    allow_2026_eval: bool = False,
) -> dict[str, Any]:
    """Zero-refit, zero-retune Zero-Shot Out-of-Bucket (cross-symbol / cross-market) exam (v5.8.4)."""
    series_oob_by_code, sub_series_oob_by_code = _normalize_and_slice_series_dict(
        series_oob_by_code, sub_series_oob_by_code, data_cutoff=data_cutoff
    )
    codes = sorted(series_oob_by_code.keys())
    if not codes:
        raise ValueError("Empty series_oob_by_code")
    # v5.7 / v5.8.4 Hard normalized exclusion (strips domestic contract months e.g. DCE.p2505 -> DCE.p!)
    train_norm_set = {normalize_code(bc) for bc in bundle.codes}
    overlap = sorted(set(codes) & train_norm_set)
    if overlap:
        raise DataBoundaryViolation(
            f"Zero-Shot OOB forbids in-universe training symbols; overlap detected: {overlap}"
        )
    # v5.8.4 Patch 4.5: Default closed-book vault locks (<2025 Val_Pre2025 / <2021 MT4 H1 and >=2026 future)
    for c in codes:
        s = series_oob_by_code[c]
        ew = np.asarray(s.eval_window_mask, dtype=bool) if s.eval_window_mask is not None else np.ones(s.n, dtype=bool)
        if not np.any(ew):
            raise DataBoundaryViolation(f"Zero-Shot OOB symbol {c} has empty eval_window_mask!")
        min_open_c = int(s.open_ts[ew][0])
        max_close_c = int(s.close_ts[ew][-1])
        is_dom_c = _is_domestic_wall_clock_code(c)
        if not allow_pre2025_eval:
            floor_ts_c = DESIGN_2025_START_TS if is_dom_c else MT4_2021_START_UTC
            if min_open_c < floor_ts_c:
                raise DataBoundaryViolation(
                    f"Zero-Shot OOB symbol {c} touches locked historical vault (open_ts={min_open_c} < {floor_ts_c}); "
                    "pass allow_pre2025_eval=True only with explicit authorization."
                )
        if not allow_2026_eval and max_close_c > DESIGN_2026_START_TS:
            raise DataBoundaryViolation(
                f"Zero-Shot OOB symbol {c} leaks into >=2026 vault (close_ts={max_close_c} > {DESIGN_2026_START_TS}); "
                "pass allow_2026_eval=True only with explicit authorization."
            )
    sub_oob_getter, sub_oob_loaded = _wrap_sliced_sub_provider(
        sub_series_oob_by_code, sub_series_provider, data_cutoff=data_cutoff
    )
    feats_by_code, long_by_code, short_by_code = _prepare_symbol_features_and_outcomes(
        series_oob_by_code,
        barrier=bundle.barrier,
        include_families=bundle.include_families,
        entry_mode=bundle.entry_mode,
        horizons=bundle.horizons,
        sub_series_provider=sub_oob_getter,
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
    prob_cal_oob = compute_prob_calibration_and_brier(
        scored["track_a"],
        scored["p_move_long"],
        scored["p_move_short"],
        scored["p_dir_long"],
        scored["p_dir_short"],
        long_by_code,
        short_by_code,
        elig_by_code,
        horizon=bundle.eval_horizon,
        vol_pred_pmove_by_code=scored["vol_pred_pmove"],
    )
    scorecard_oob, exec_sens_oob = _compute_dual_execution_scorecards(
        scored["raw_track_a"],
        series_oob_by_code,
        feats_by_code,
        long_by_code,
        short_by_code,
        elig_by_code,
        barrier=bundle.barrier,
        primary_entry_mode=bundle.entry_mode,
        eval_horizon=bundle.eval_horizon,
        horizons=bundle.horizons,
        sub_series_provider=sub_oob_getter,
    )

    # v5.8 Read-only negative-control / silence probe diagnostics per symbol
    per_symbol_silence: dict[str, dict[str, Any]] = {}
    for c in codes:
        per_symbol_silence[c] = _compute_symbol_silence_diagnostics(
            series_oob_by_code[c],
            feats_by_code[c],
            long_by_code[c],
            short_by_code[c],
            elig_by_code[c],
            scored["track_a"][c],
            scored["ma60"][c],
            scored["gross_long_a"][c],
            scored["gross_short_a"][c],
            scored["s_sym_a"][c],
            bundle=bundle,
        )
    shrink_vals = [
        float(per_symbol_silence[c]["shrinkage_vs_ma60"])
        for c in codes
        if per_symbol_silence[c]["shrinkage_vs_ma60"] is not None
    ]
    silence_summary = {
        "mean_cost_floor_pass_rate": float(np.mean([per_symbol_silence[c]["cost_floor_pass_rate"] for c in codes])),
        "mean_actual_net_coverage": float(np.mean([per_symbol_silence[c]["actual_net_coverage"] for c in codes])),
        "mean_ma60_coverage": float(np.mean([per_symbol_silence[c]["ma60_coverage"] for c in codes])),
        "mean_shrinkage_vs_ma60": float(np.mean(shrink_vals)) if shrink_vals else None,
        "mean_ref_friction_coverage": float(np.mean([per_symbol_silence[c]["ref_friction_coverage"] for c in codes])),
    }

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
        "schema": "self_learner_v5_8_zero_shot_oob_exam",
        "timeframe": bundle.timeframe,
        "backend": bundle.backend,
        "data_cutoff": data_cutoff,
        "eval_symbols": codes,
        "subbar_5m_available_symbols": int(len(sub_oob_loaded)),
        "total_eligible_bars": total_elig,
        "track_a_coverage": coverage,
        "within_symbol_quintile_summary": within_symbol_quintile_summary,
        "per_symbol_quintiles": per_symbol_quintiles,
        "pooled_quintile_diagnostic": pooled_quintile,
        "quintile_monotonicity": pooled_quintile,
        "probability_calibration": prob_cal_oob,
        "candidate_scorecard": scorecard_oob,
        "execution_sensitivity": exec_sens_oob,
        "silence_diagnostics_summary": silence_summary,
        "per_symbol_silence_diagnostics": per_symbol_silence,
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
    sub_series_provider: Callable[[str], OHLCVSeries | None] | None = None,
    data_cutoff: str | None = None,
    train_start_year: int = 2025,
    train_end_year: int | None = None,
    n_folds: int | None = None,
    panel_balance_mode: str = "none",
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
            sub_series_provider=sub_series_provider,
            data_cutoff=data_cutoff,
            train_start_year=train_start_year,
            train_end_year=train_end_year,
            n_folds=n_folds,
            panel_balance_mode=panel_balance_mode,
        )
        results[label] = rep
        bundles[label] = bnd
    return {"ablation_reports": results, "bundles": bundles}


def run_step_b_2026_on_series_dict(
    bundle: FrozenStepABundle,
    series_2026_by_code: dict[str, OHLCVSeries],
    *,
    sub_series_2026_by_code: dict[str, OHLCVSeries] | None = None,
    sub_series_provider: Callable[[str], OHLCVSeries | None] | None = None,
    eval_min_ts: int = DESIGN_2026_START_TS,
    eval_max_ts: int = DESIGN_2027_START_TS,
    n_perms: int = 1000,
    is_24x7: bool = False,
    seed: int = 20261203,
    data_cutoff: str | None = None,
) -> dict[str, Any]:
    """TRUE One-Shot Step B Out-of-Time Exam: ZERO refitting, ZERO threshold changes (v5.8.2).

    Hard-masks scored evaluation bars exclusively to `eval_min_ts <= open_ts < eval_max_ts`
    and enforces strict temporal separation `eval_min_ts >= bundle.max_train_close_ts` so
    training bars can NEVER overlap the closed-book exam window.
    """
    if int(getattr(bundle, "max_train_close_ts", 0)) > 0 and int(eval_min_ts) < int(bundle.max_train_close_ts):
        raise DataBoundaryViolation(
            f"Step B OOT exam eval_min_ts ({int(eval_min_ts)}) overlaps frozen training window "
            f"(max_train_close_ts={int(bundle.max_train_close_ts)})!"
        )
    # Patch 3B / v5.8.4 Patch 4: Normalize keys & slice `close_ts <= min(eval_max_ts, data_cutoff)` with wall-clock awareness!
    series_2026_by_code, sub_series_2026_by_code = _normalize_and_slice_series_dict(
        series_2026_by_code, sub_series_2026_by_code, max_close_ts=int(eval_max_ts), data_cutoff=data_cutoff
    )
    sub_b_getter, sub_b_loaded = _wrap_sliced_sub_provider(
        sub_series_2026_by_code, sub_series_provider, max_close_ts=int(eval_max_ts), data_cutoff=data_cutoff
    )
    codes = sorted(series_2026_by_code.keys())
    feats_by_code, long_by_code, short_by_code = _prepare_symbol_features_and_outcomes(
        series_2026_by_code,
        barrier=bundle.barrier,
        include_families=bundle.include_families,
        entry_mode=bundle.entry_mode,
        horizons=bundle.horizons,
        sub_series_provider=sub_b_getter,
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
    prob_cal_26 = compute_prob_calibration_and_brier(
        scored["track_a"],
        scored["p_move_long"],
        scored["p_move_short"],
        scored["p_dir_long"],
        scored["p_dir_short"],
        long_by_code,
        short_by_code,
        elig_by_code,
        horizon=bundle.eval_horizon,
        vol_pred_pmove_by_code=scored["vol_pred_pmove"],
    )
    scorecard_26, exec_sens_26 = _compute_dual_execution_scorecards(
        scored["raw_track_a"],
        series_2026_by_code,
        feats_by_code,
        long_by_code,
        short_by_code,
        elig_by_code,
        barrier=bundle.barrier,
        primary_entry_mode=bundle.entry_mode,
        eval_horizon=bundle.eval_horizon,
        horizons=bundle.horizons,
        sub_series_provider=sub_b_getter,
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
        "schema": "self_learner_v5_8_step_b_2026_exam",
        "timeframe": bundle.timeframe,
        "data_cutoff": data_cutoff,
        "frozen_step_a_data_cutoff": bundle.data_cutoff,
        "frozen_train_end_year": int(getattr(bundle, "train_end_year", 2025)),
        "frozen_max_train_close_ts": int(getattr(bundle, "max_train_close_ts", 0)),
        "eval_window_mode": "mt4_24x7" if is_24x7 else "domestic",
        "eval_symbols": codes,
        "subbar_5m_available_symbols": int(len(sub_b_loaded)),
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
        "probability_calibration": prob_cal_26,
        "candidate_scorecard": scorecard_26,
        "execution_sensitivity": exec_sens_26,
        "d75_major_break_flat_control": {
            "mean_forced_flat_fraction": float(np.mean(d75_forced_fracs)) if d75_forced_fracs else 0.0,
            "robustness_1t": summarize_cross_symbol_robustness(d75_per_sym_net_1t, per_sym_sector),
        },
    }


def _compute_daily_opportunity_series_v586(
    exec_sig_by_code: dict[str, np.ndarray],
    m60_sig_by_code: dict[str, np.ndarray],
    long_by_code: dict[str, Any],
    short_by_code: dict[str, Any],
    series_by_code: dict[str, OHLCVSeries],
    elig_by_code: dict[str, np.ndarray],
    *,
    eval_horizon: int,
    active_days_mask_by_code: dict[str, np.ndarray] | None = None,
    m60_matched_sig_by_code: dict[str, np.ndarray] | None = None,
    day_shift_seconds: int | None = None,
    merge_micro_days: bool = True,
) -> tuple[dict[str, float], dict[str, float], dict[str, float], dict[str, Any]]:
    """Compute trading-day aligned opportunity-weighted Track A net return and excess vs MA60 (v5.8.6).

    v5.8.6 statistical calibration:
    1) Buckets bars into market trading days via `(close_ts + day_shift_seconds) // 86400`:
       - Domestic futures: `-4 * 3600` (Shanghai 04:00 dead zone; Fri night 00:00-02:30 joins Friday, 0 Sat micro-days)
       - MT4 NY+7 broker server time: `-1` (Fri 20:00->Sat 00:00 H4 joins Friday, 0 Sat micro-days)
    2) Zero-drop micro-day fallback merge: any active day whose total opportunity count is below
       `max(3, 0.10 * median_daily_opp)` merges its numerator AND denominator into the nearest
       preceding active normal trading day (or next normal day if first), keeping 100% of trades.
    3) Emits BOTH fixed-10% `daily_ex_fixed10` AND fold-causal matched-coverage `daily_ex_matched`.
    """
    codes_sorted = sorted(elig_by_code.keys())
    shift_sec = (
        int(day_shift_seconds)
        if day_shift_seconds is not None
        else infer_trading_day_shift_seconds(codes_sorted)
    )

    all_active_days: set[str] = set()
    window_opp_by_day: dict[str, int] = {}
    if active_days_mask_by_code is not None:
        for c in sorted(active_days_mask_by_code.keys()):
            am = np.asarray(active_days_mask_by_code[c], dtype=bool)
            if not np.any(am):
                continue
            dids_a = (series_by_code[c].close_ts[am] + shift_sec) // 86400
            u_d, c_d = np.unique(dids_a, return_counts=True)
            for did, cnt in zip(u_d.tolist(), c_d.tolist()):
                dk = dt.datetime.fromtimestamp(int(did) * 86400, tz=dt.timezone.utc).strftime("%Y-%m-%d")
                all_active_days.add(dk)
                window_opp_by_day[dk] = window_opp_by_day.get(dk, 0) + int(cnt)

    opp_by_day: dict[str, int] = {}
    sum_a_by_day: dict[str, float] = {}
    sum_m_by_day: dict[str, float] = {}
    sum_mm_by_day: dict[str, float] = {}

    for c in codes_sorted:
        elig = np.asarray(elig_by_code[c], dtype=bool)
        if not np.any(elig):
            continue
        ts = series_by_code[c].close_ts
        sa = exec_sig_by_code[c]
        sm = m60_sig_by_code[c]
        smm = m60_matched_sig_by_code[c] if (m60_matched_sig_by_code is not None and c in m60_matched_sig_by_code) else sm
        lo_c, so_c = long_by_code[c], short_by_code[c]
        uns_l_map = getattr(lo_c, "unsettled_at_cutoff_by_h", None)
        uns_s_map = getattr(so_c, "unsettled_at_cutoff_by_h", None)
        mtm_l_map = getattr(lo_c, "unsettled_mtm_net_1t_by_h", None)
        mtm_s_map = getattr(so_c, "unsettled_mtm_net_1t_by_h", None)
        rl_base = lo_c.net_ret_1t_by_h[eval_horizon]
        rs_base = so_c.net_ret_1t_by_h[eval_horizon]
        if uns_l_map is not None and mtm_l_map is not None and eval_horizon in uns_l_map:
            rl = np.where(uns_l_map[eval_horizon], mtm_l_map[eval_horizon], rl_base)
        else:
            rl = rl_base
        if uns_s_map is not None and mtm_s_map is not None and eval_horizon in uns_s_map:
            rs = np.where(uns_s_map[eval_horizon], mtm_s_map[eval_horizon], rs_base)
        else:
            rs = rs_base

        e_idx = np.where(elig)[0]
        day_ids = (ts[e_idx] + shift_sec) // 86400
        for ii, did in zip(e_idx.tolist(), day_ids.tolist()):
            d_key = dt.datetime.fromtimestamp(int(did) * 86400, tz=dt.timezone.utc).strftime("%Y-%m-%d")
            all_active_days.add(d_key)
            opp_by_day[d_key] = opp_by_day.get(d_key, 0) + 1
            if sa[ii] != 0:
                rv = float(rl[ii] if sa[ii] == 1 else rs[ii])
                if np.isfinite(rv):
                    sum_a_by_day[d_key] = sum_a_by_day.get(d_key, 0.0) + rv
            if sm[ii] != 0:
                mv = float(rl[ii] if sm[ii] == 1 else rs[ii])
                if np.isfinite(mv):
                    sum_m_by_day[d_key] = sum_m_by_day.get(d_key, 0.0) + mv
            if smm[ii] != 0:
                mmv = float(rl[ii] if smm[ii] == 1 else rs[ii])
                if np.isfinite(mmv):
                    sum_mm_by_day[d_key] = sum_mm_by_day.get(d_key, 0.0) + mmv

    n_days_before_merge = len(all_active_days)
    total_opp_before = sum(opp_by_day.values())
    merged_micro_days: list[str] = []

    if merge_micro_days and len(all_active_days) >= 2:
        activity_map = window_opp_by_day if (active_days_mask_by_code is not None and window_opp_by_day) else opp_by_day
        pos_counts = [cnt for cnt in activity_map.values() if cnt > 0]
        if len(pos_counts) >= 2:
            med_opp = float(np.median(pos_counts))
            micro_thr = max(3.0, 0.10 * med_opp)
            days_sorted = sorted(all_active_days)
            normal_days = [d for d in days_sorted if activity_map.get(d, 0) >= micro_thr]
            if normal_days:
                import bisect

                for d in days_sorted:
                    act_cnt = activity_map.get(d, 0)
                    if act_cnt < micro_thr:
                        pos_i = bisect.bisect_left(normal_days, d)
                        target_d = normal_days[pos_i - 1] if pos_i > 0 else normal_days[0]
                        if d in opp_by_day:
                            opp_by_day[target_d] = opp_by_day.get(target_d, 0) + opp_by_day.pop(d)
                        if d in sum_a_by_day:
                            sum_a_by_day[target_d] = sum_a_by_day.get(target_d, 0.0) + sum_a_by_day.pop(d)
                        if d in sum_m_by_day:
                            sum_m_by_day[target_d] = sum_m_by_day.get(target_d, 0.0) + sum_m_by_day.pop(d)
                        if d in sum_mm_by_day:
                            sum_mm_by_day[target_d] = sum_mm_by_day.get(target_d, 0.0) + sum_mm_by_day.pop(d)
                        all_active_days.discard(d)
                        merged_micro_days.append(d)

    daily_a: dict[str, float] = {}
    daily_ex_f10: dict[str, float] = {}
    daily_ex_matched: dict[str, float] = {}
    for d_key in sorted(all_active_days):
        n_opp_d = opp_by_day.get(d_key, 0)
        if n_opp_d <= 0:
            daily_a[d_key] = 0.0
            daily_ex_f10[d_key] = 0.0
            daily_ex_matched[d_key] = 0.0
        else:
            denom = float(n_opp_d)
            va = sum_a_by_day.get(d_key, 0.0) / denom
            vm = sum_m_by_day.get(d_key, 0.0) / denom
            vmm = sum_mm_by_day.get(d_key, 0.0) / denom
            daily_a[d_key] = float(va)
            daily_ex_f10[d_key] = float(va - vm)
            daily_ex_matched[d_key] = float(va - vmm)

    day_audit = {
        "day_shift_seconds": int(shift_sec),
        "n_days_before_merge": int(n_days_before_merge),
        "n_days_after_merge": int(len(daily_a)),
        "n_micro_days_merged": int(len(merged_micro_days)),
        "total_opportunities_preserved": int(sum(opp_by_day.values())),
        "zero_opportunities_dropped": bool(sum(opp_by_day.values()) == total_opp_before),
    }
    return daily_a, daily_ex_f10, daily_ex_matched, day_audit


def _compute_daily_opportunity_net_series(
    exec_sig_by_code: dict[str, np.ndarray],
    m60_sig_by_code: dict[str, np.ndarray],
    long_by_code: dict[str, Any],
    short_by_code: dict[str, Any],
    series_by_code: dict[str, OHLCVSeries],
    elig_by_code: dict[str, np.ndarray],
    *,
    eval_horizon: int,
    active_days_mask_by_code: dict[str, np.ndarray] | None = None,
    day_shift_seconds: int | None = None,
    merge_micro_days: bool = True,
) -> tuple[dict[str, float], dict[str, float]]:
    """Backward-compatible 2-tuple wrapper over `_compute_daily_opportunity_series_v586`."""
    daily_a, daily_ex_f10, _, _ = _compute_daily_opportunity_series_v586(
        exec_sig_by_code,
        m60_sig_by_code,
        long_by_code,
        short_by_code,
        series_by_code,
        elig_by_code,
        eval_horizon=eval_horizon,
        active_days_mask_by_code=active_days_mask_by_code,
        day_shift_seconds=day_shift_seconds,
        merge_micro_days=merge_micro_days,
    )
    return daily_a, daily_ex_f10


def _validate_step_a_pool_and_bounds(
    series_by_code: dict[str, OHLCVSeries],
    *,
    train_start_year: int,
    train_end_year: int | None,
) -> tuple[list[str], bool, int, int, int, int, int]:
    """Shared Step A pool guardrails (USDCNH ban, no domestic/MT4 mixing, year bounds)."""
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

    eval_close_mins, eval_close_maxs, eval_open_mins, eval_open_maxs = [], [], [], []
    for c in codes:
        s = series_by_code[c]
        ew = np.asarray(s.eval_window_mask, dtype=bool) if s.eval_window_mask is not None else np.ones(s.n, dtype=bool)
        if not np.any(ew):
            raise DataBoundaryViolation(f"Symbol {c} has zero bars inside eval_window_mask!")
        eval_close_mins.append(int(s.close_ts[ew][0]))
        eval_close_maxs.append(int(s.close_ts[ew][-1]))
        eval_open_mins.append(int(s.open_ts[ew][0]))
        eval_open_maxs.append(int(s.open_ts[ew][-1]))

    min_ts = min(eval_close_mins)
    max_ts = max(eval_close_maxs) + 1
    actual_min_open = min(eval_open_mins)
    actual_max_open = max(eval_open_maxs)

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
    if actual_min_open < req_min_ts or actual_max_open >= req_max_ts:
        raise DataBoundaryViolation(
            f"Step A series open_ts [{actual_min_open}, {actual_max_open}] violates "
            f"[{req_min_ts}, {req_max_ts}) for [{train_start_year}, {eff_end_year}]"
        )
    if max(eval_close_maxs) > req_max_ts:
        for c in list(codes):
            series_by_code[c] = slice_ohlc_series_to_close_cutoff(series_by_code[c], req_max_ts)
        eval_close_mins, eval_close_maxs, eval_open_mins, eval_open_maxs = [], [], [], []
        for c in codes:
            s = series_by_code[c]
            ew = np.asarray(s.eval_window_mask, dtype=bool) if s.eval_window_mask is not None else np.ones(s.n, dtype=bool)
            if not np.any(ew):
                raise DataBoundaryViolation(f"Symbol {c} has zero bars with close_ts <= {req_max_ts}!")
            eval_close_mins.append(int(s.close_ts[ew][0]))
            eval_close_maxs.append(int(s.close_ts[ew][-1]))
            eval_open_mins.append(int(s.open_ts[ew][0]))
            eval_open_maxs.append(int(s.open_ts[ew][-1]))
        min_ts = min(eval_close_mins)
        max_ts = max(eval_close_maxs) + 1
        actual_min_open = min(eval_open_mins)
        actual_max_open = max(eval_open_maxs)
    return codes, is_mt4_pool, eff_end_year, min_ts, max_ts, actual_min_open, actual_max_open


def _collect_pool_from_frames(
    codes: Sequence[str],
    masks: dict[str, np.ndarray],
    feats_by_code: dict[str, FeatureFrame],
    long_by_code: dict[str, Any],
    short_by_code: dict[str, Any],
    horizons: tuple[int, ...],
    ma60_col_idx: int,
    *,
    panel_weights_by_code: dict[str, np.ndarray] | None = None,
) -> tuple[Any, ...]:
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
        pw_m = panel_weights_by_code[c][m] if (panel_weights_by_code is not None and c in panel_weights_by_code) else 1.0
        Xs.append(ff.values[m])
        lcs.append(lo.event_code[m])
        lss.append(lo.event_step[m])
        scs.append(so.event_code[m])
        sss.append(so.event_step[m])
        lws.append(
            lo.uniqueness_weight[m]
            * lo.order_filled[m].astype(np.float64)
            * (~lo.unsettled_at_cutoff[m]).astype(np.float64)
            * pw_m
        )
        sws.append(
            so.uniqueness_weight[m]
            * so.order_filled[m].astype(np.float64)
            * (~so.unsettled_at_cutoff[m]).astype(np.float64)
            * pw_m
        )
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


def run_pullback_fsm_nested_ablation_on_series_dict(
    series_by_code: dict[str, OHLCVSeries],
    *,
    timeframe: str,
    barrier: BarrierSpec = BARRIER_SYM_1_1,
    base_families: Sequence[str] = ALL_FAMILIES,
    entry_mode: str = "signal_close",
    eval_horizon: int = 8,
    horizons: tuple[int, ...] = HORIZONS,
    target_coverage: float = 0.25,
    n_folds: int | None = None,
    backend: str = "logistic",
    sub_series_by_code: dict[str, OHLCVSeries] | None = None,
    sub_series_provider: Callable[[str], OHLCVSeries | None] | None = None,
    data_cutoff: str | None = None,
    train_start_year: int = 2025,
    train_end_year: int | None = None,
    train_on_opp_only: bool = True,
    panel_balance_mode: str = "none",
) -> dict[str, Any]:
    """Controlled 3-stage nested pullback-reclaim ablation on the EXACT SAME causal opportunities (v5.8.1).

    Fixed causal opportunity mask across ALL 3 nested models:
      `opp_mask = decision_elig & (abs(fsm_reclaim_trigger) > 0.5)`
    (NEVER filters `ordinal == 1` and NEVER conditions on whether future pullbacks later occur!)
    Compares:
      - `M0_base_geometry`: `base_families` (no F1 state machine)
      - `M1_age_and_depth`: `M0 + fsm_regime_age_norm + fsm_pullback_max_depth`
      - `M2_full_sequence`: `M1 + fsm_pullback_ordinal`
    """
    if panel_balance_mode not in ("none", "archive_v2"):
        raise ValueError(f"Unsupported panel_balance_mode '{panel_balance_mode}'")
    series_by_code, sub_series_by_code = _normalize_and_slice_series_dict(
        series_by_code, sub_series_by_code, data_cutoff=data_cutoff
    )
    codes, is_mt4_pool, eff_end_year, min_ts, max_ts, _, _ = _validate_step_a_pool_and_bounds(
        series_by_code, train_start_year=train_start_year, train_end_year=train_end_year
    )
    tf_sec = series_by_code[codes[0]].tf_seconds
    full_fams = tuple(dict.fromkeys(list(base_families) + ["F1"]))

    sub_f_getter, _ = _wrap_sliced_sub_provider(
        sub_series_by_code, sub_series_provider, max_close_ts=max_ts - 1, data_cutoff=data_cutoff
    )
    feats_full, long_by_code, short_by_code = _prepare_symbol_features_and_outcomes(
        series_by_code,
        barrier=barrier,
        include_families=full_fams,
        entry_mode=entry_mode,
        horizons=horizons,
        sub_series_provider=sub_f_getter,
    )
    full_names = list(feats_full[codes[0]].names)
    rec_idx = full_names.index("fsm_reclaim_trigger")

    dec_elig_by_code: dict[str, np.ndarray] = {}
    opp_mask_by_code: dict[str, np.ndarray] = {}
    for c in codes:
        dec_m = _build_decision_elig_mask(series_by_code[c], feats_full[c], entry_mode=entry_mode)
        dec_elig_by_code[c] = dec_m
        rec_v = feats_full[c].values[:, rec_idx]
        opp_mask_by_code[c] = dec_m & np.isfinite(rec_v) & (np.abs(rec_v) > 0.5)

    total_opps = sum(int(np.sum(m)) for m in opp_mask_by_code.values())
    if total_opps == 0:
        raise DataBoundaryViolation("No causal pullback-reclaim opportunities (`fsm_reclaim_trigger != 0`) found!")

    folds = _build_step_a_wf_folds(
        min_ts,
        max_ts,
        int(train_start_year),
        eff_end_year,
        is_mt4_pool=is_mt4_pool,
        n_folds=n_folds,
        tf_sec=tf_sec,
    )

    # Define nested feature-column subsets on identical FeatureFrames (exclude constant trigger column from model X)
    m0_cols = [i for i, nm in enumerate(full_names) if feats_full[codes[0]].families[nm] != "F1"]
    m1_cols = m0_cols + [full_names.index("fsm_regime_age_norm"), full_names.index("fsm_pullback_max_depth")]
    m2_cols = m1_cols + [full_names.index("fsm_pullback_ordinal")]
    stage_specs = (
        ("M0_base_geometry", m0_cols),
        ("M1_age_and_depth", m1_cols),
        ("M2_full_sequence", m2_cols),
    )

    stage_reports: dict[str, dict[str, Any]] = {}
    for stage_name, keep_cols in stage_specs:
        feats_sub = {c: feats_full[c].subset_columns(keep_cols) for c in codes}
        ref_names = list(feats_sub[codes[0]].names)
        ref_parity = feats_sub[codes[0]].parity.copy()
        ma60_col_idx = ref_names.index("ma_slope_60_8") if "ma_slope_60_8" in ref_names else 0

        oof_a = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
        oof_m60 = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
        oof_m60_matched = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
        oof_elig = {c: np.zeros(series_by_code[c].n, dtype=bool) for c in codes}
        oof_val_window = {c: np.zeros(series_by_code[c].n, dtype=bool) for c in codes}
        oof_pm_l = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
        oof_pm_s = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
        oof_pd_l = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
        oof_pd_s = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
        oof_vpm_map = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}

        for fold in folds:
            tr_masks: dict[str, np.ndarray] = {}
            va_masks: dict[str, np.ndarray] = {}
            va_full_masks: dict[str, np.ndarray] = {}
            for c in codes:
                ser, lo, so = series_by_code[c], long_by_code[c], short_by_code[c]
                out_end = np.maximum(ser.close_ts, np.maximum(lo.outcome_end_ts, so.outcome_end_ts))
                tm, vm = build_fold_masks(ser.close_ts, out_end, fold)
                base_tr = opp_mask_by_code[c] if train_on_opp_only else dec_elig_by_code[c]
                tr_masks[c] = tm & base_tr & (lo.fillable | so.fillable)
                va_masks[c] = vm & opp_mask_by_code[c]
                va_full_masks[c] = vm & dec_elig_by_code[c]

            pw_f = compute_archive_panel_weights(series_by_code, tr_masks)[0] if panel_balance_mode == "archive_v2" else None
            pool = _collect_pool_from_frames(
                codes, tr_masks, feats_sub, long_by_code, short_by_code, horizons, ma60_col_idx, panel_weights_by_code=pw_f
            )
            if pool[0].shape[0] < 10:
                continue
            for c in codes:
                oof_val_window[c][va_full_masks[c]] = True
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
                feats_sub,
                long_by_code,
                short_by_code,
                va_masks,
                ma60_col_idx=ma60_col_idx,
                barrier=barrier,
                eval_horizon=eval_horizon,
            )
            for c in codes:
                vm = va_masks[c]
                if not np.any(vm):
                    continue
                oof_a[c][vm] = scored["track_a"][c][vm]
                oof_m60[c][vm] = scored["ma60"][c][vm]
                oof_m60_matched[c][vm] = scored["ma60_matched"][c][vm]
                oof_elig[c][vm] = True
                oof_pm_l[c][vm] = scored["p_move_long"][c][vm]
                oof_pm_s[c][vm] = scored["p_move_short"][c][vm]
                oof_pd_l[c][vm] = scored["p_dir_long"][c][vm]
                oof_pd_s[c][vm] = scored["p_dir_short"][c][vm]
                oof_vpm_map[c][vm] = scored["vol_pred_pmove"][c][vm]

        agg_a = _aggregate_evaluation_block(
            oof_a, oof_m60, series_by_code, feats_sub, long_by_code, short_by_code, oof_elig,
            horizons=horizons, eval_horizon=eval_horizon, run_permutation=False,
        )
        prob_cal = compute_prob_calibration_and_brier(
            oof_a, oof_pm_l, oof_pm_s, oof_pd_l, oof_pd_s, long_by_code, short_by_code, oof_elig,
            horizon=eval_horizon, vol_pred_pmove_by_code=oof_vpm_map,
        )
        day_shift_sec_f = infer_trading_day_shift_seconds(codes, is_mt4_pool=is_mt4_pool)
        blk_boot = synchronized_calendar_block_bootstrap(
            oof_a,
            {c: long_by_code[c].net_ret_1t_by_h[eval_horizon] for c in codes},
            {c: short_by_code[c].net_ret_1t_by_h[eval_horizon] for c in codes},
            {c: series_by_code[c].close_ts for c in codes},
            oof_elig,
            block_days=10,
            n_boot=500,
            day_shift_seconds=day_shift_sec_f,
        )
        daily_a, daily_ex, daily_ex_matched, day_audit_f = _compute_daily_opportunity_series_v586(
            oof_a,
            oof_m60,
            long_by_code,
            short_by_code,
            series_by_code,
            oof_elig,
            eval_horizon=eval_horizon,
            active_days_mask_by_code=oof_val_window,
            m60_matched_sig_by_code=oof_m60_matched,
            day_shift_seconds=day_shift_sec_f,
        )
        stage_reports[stage_name] = {
            "n_features": len(ref_names),
            "feature_names": ref_names,
            "n_oof_opportunities": int(sum(int(np.sum(m)) for m in oof_elig.values())),
            "track_a": agg_a,
            "probability_calibration": prob_cal,
            "calendar_block_bootstrap": blk_boot,
            "daily_bucketing_audit": day_audit_f,
            "daily_net_1t_by_day": daily_a,
            "daily_excess_vs_ma60_by_day": daily_ex,
            "daily_excess_vs_ma60_fixed10_by_day": daily_ex,
            "daily_excess_vs_ma60_matched_by_day": daily_ex_matched,
        }

    def _diff_opt(a: float | None, b: float | None) -> float | None:
        return float(a - b) if (a is not None and b is not None) else None

    ov0 = stage_reports["M0_base_geometry"]["probability_calibration"]["overall"]
    ov1 = stage_reports["M1_age_and_depth"]["probability_calibration"]["overall"]
    ov2 = stage_reports["M2_full_sequence"]["probability_calibration"]["overall"]

    return {
        "schema": "self_learner_v5_8_pullback_fsm_nested_ablation",
        "timeframe": timeframe,
        "train_symbols": codes,
        "barrier": asdict(barrier),
        "entry_mode": entry_mode,
        "eval_horizon": eval_horizon,
        "backend": backend,
        "train_start_year": int(train_start_year),
        "train_end_year": eff_end_year,
        "train_on_opp_only": bool(train_on_opp_only),
        "data_cutoff": data_cutoff,
        "total_causal_opportunities": total_opps,
        "opportunities_per_symbol": {c: int(np.sum(opp_mask_by_code[c])) for c in codes},
        "nested_deltas": {
            "delta_bs_dir_m0_to_m2": _diff_opt(ov0["bs_dir_given_move"], ov2["bs_dir_given_move"]),
            "delta_bs_dir_m1_to_m2": _diff_opt(ov1["bs_dir_given_move"], ov2["bs_dir_given_move"]),
            "delta_bs_move_m0_to_m2": _diff_opt(ov0["bs_move"], ov2["bs_move"]),
            "delta_bs_move_m1_to_m2": _diff_opt(ov1["bs_move"], ov2["bs_move"]),
            "delta_net_1t_per_opp_m0_to_m2": float(ov2["net_1t_per_opportunity"] - ov0["net_1t_per_opportunity"]),
            "delta_net_1t_per_opp_m1_to_m2": float(ov2["net_1t_per_opportunity"] - ov1["net_1t_per_opportunity"]),
        },
        "stages": stage_reports,
    }


def run_loso_walk_forward_on_series_dict(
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
    sub_series_provider: Callable[[str], OHLCVSeries | None] | None = None,
    data_cutoff: str | None = None,
    train_start_year: int = 2025,
    train_end_year: int | None = None,
    block_days: int = 10,
    n_boot: int = 500,
    panel_balance_mode: str = "none",
) -> dict[str, Any]:
    """Pre-Fit Leave-One-Sector-Out Walk-Forward (`LOSO-WF`) with Synchronized Calendar-Block Bootstrap (v5.8.1).

    For every `(fold, sector S)`, physically removes ALL symbols in sector `S` BEFORE fitting
    `TrainFoldPreprocessor`, `DiscreteCompetingRisksModel`, and double-gate thresholds, then scores
    sector `S` strictly out-of-sector AND out-of-time.
    """
    if panel_balance_mode not in ("none", "archive_v2"):
        raise ValueError(f"Unsupported panel_balance_mode '{panel_balance_mode}'")
    series_by_code, sub_series_by_code = _normalize_and_slice_series_dict(
        series_by_code, sub_series_by_code, data_cutoff=data_cutoff
    )
    codes, is_mt4_pool, eff_end_year, min_ts, max_ts, actual_min_open, actual_max_open = _validate_step_a_pool_and_bounds(
        series_by_code, train_start_year=train_start_year, train_end_year=train_end_year
    )
    sector_by_code = {c: series_by_code[c].cost_spec.sector for c in codes}
    sectors = sorted(set(sector_by_code.values()))
    if len(sectors) < 2:
        raise ValueError(f"LOSO-WF requires >= 2 distinct sectors, got {sectors}")

    tf_sec = series_by_code[codes[0]].tf_seconds
    sub_l_getter, _ = _wrap_sliced_sub_provider(
        sub_series_by_code, sub_series_provider, max_close_ts=max_ts - 1, data_cutoff=data_cutoff
    )
    feats_by_code, long_by_code, short_by_code = _prepare_symbol_features_and_outcomes(
        series_by_code,
        barrier=barrier,
        include_families=include_families,
        entry_mode=entry_mode,
        horizons=horizons,
        sub_series_provider=sub_l_getter,
    )
    ref_names = list(feats_by_code[codes[0]].names)
    ref_parity = feats_by_code[codes[0]].parity.copy()
    ma60_col_idx = ref_names.index("ma_slope_60_8") if "ma_slope_60_8" in ref_names else 0

    folds = _build_step_a_wf_folds(
        min_ts,
        max_ts,
        int(train_start_year),
        eff_end_year,
        is_mt4_pool=is_mt4_pool,
        n_folds=n_folds,
        tf_sec=tf_sec,
    )
    use_n_folds = len(folds)
    decision_elig_by_code = {
        c: _build_decision_elig_mask(series_by_code[c], feats_by_code[c], entry_mode=entry_mode)
        for c in codes
    }
    train_elig_by_code = {
        c: decision_elig_by_code[c] & (long_by_code[c].fillable | short_by_code[c].fillable)
        for c in codes
    }

    oof_a = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_raw_a = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_b = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_3c = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_m60 = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_m60_matched = {c: np.zeros(series_by_code[c].n, dtype=np.int8) for c in codes}
    oof_elig = {c: np.zeros(series_by_code[c].n, dtype=bool) for c in codes}
    oof_pm_l = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
    oof_pm_s = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
    oof_pd_l = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
    oof_pd_s = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}
    oof_vpm_map = {c: np.full(series_by_code[c].n, np.nan, dtype=np.float64) for c in codes}

    loso_audit_rows: list[dict[str, Any]] = []
    for fold in folds:
        fold_tm: dict[str, np.ndarray] = {}
        fold_vm: dict[str, np.ndarray] = {}
        for c in codes:
            ser, lo, so = series_by_code[c], long_by_code[c], short_by_code[c]
            out_end = np.maximum(ser.close_ts, np.maximum(lo.outcome_end_ts, so.outcome_end_ts))
            tm, vm = build_fold_masks(ser.close_ts, out_end, fold)
            fold_tm[c] = tm & train_elig_by_code[c]
            fold_vm[c] = vm & decision_elig_by_code[c]

        for held_sec in sectors:
            train_codes = [c for c in codes if sector_by_code[c] != held_sec]
            val_codes = [c for c in codes if sector_by_code[c] == held_sec]
            tr_masks_s = {c: (fold_tm[c] if c in train_codes else np.zeros(series_by_code[c].n, dtype=bool)) for c in codes}
            va_masks_s = {c: (fold_vm[c] if c in val_codes else np.zeros(series_by_code[c].n, dtype=bool)) for c in codes}

            pw_s = compute_archive_panel_weights(series_by_code, tr_masks_s)[0] if panel_balance_mode == "archive_v2" else None
            pool = _collect_pool_from_frames(
                codes, tr_masks_s, feats_by_code, long_by_code, short_by_code, horizons, ma60_col_idx, panel_weights_by_code=pw_s
            )
            if pool[0].shape[0] < 20:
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
                {c: series_by_code[c] for c in val_codes},
                {c: feats_by_code[c] for c in val_codes},
                {c: long_by_code[c] for c in val_codes},
                {c: short_by_code[c] for c in val_codes},
                {c: va_masks_s[c] for c in val_codes},
                ma60_col_idx=ma60_col_idx,
                barrier=barrier,
                eval_horizon=eval_horizon,
            )
            for c in val_codes:
                vm = va_masks_s[c]
                if not np.any(vm):
                    continue
                oof_a[c][vm] = scored["track_a"][c][vm]
                oof_raw_a[c][vm] = scored["raw_track_a"][c][vm]
                oof_b[c][vm] = scored["track_b"][c][vm]
                oof_3c[c][vm] = scored["three_class"][c][vm]
                oof_m60[c][vm] = scored["ma60"][c][vm]
                oof_m60_matched[c][vm] = scored["ma60_matched"][c][vm]
                oof_elig[c][vm] = True
                oof_pm_l[c][vm] = scored["p_move_long"][c][vm]
                oof_pm_s[c][vm] = scored["p_move_short"][c][vm]
                oof_pd_l[c][vm] = scored["p_dir_long"][c][vm]
                oof_pd_s[c][vm] = scored["p_dir_short"][c][vm]
                oof_vpm_map[c][vm] = scored["vol_pred_pmove"][c][vm]

            loso_audit_rows.append(
                {
                    "fold_id": fold.fold_id,
                    "held_out_sector": held_sec,
                    "train_symbols": train_codes,
                    "val_symbols": val_codes,
                    "n_train_rows": int(pool[0].shape[0]),
                }
            )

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
    prob_cal = compute_prob_calibration_and_brier(
        oof_a, oof_pm_l, oof_pm_s, oof_pd_l, oof_pd_s, long_by_code, short_by_code, oof_elig,
        horizon=eval_horizon, vol_pred_pmove_by_code=oof_vpm_map,
    )
    day_shift_sec_l = infer_trading_day_shift_seconds(codes, is_mt4_pool=is_mt4_pool)
    blk_boot = synchronized_calendar_block_bootstrap(
        oof_a,
        {c: long_by_code[c].net_ret_1t_by_h[eval_horizon] for c in codes},
        {c: short_by_code[c].net_ret_1t_by_h[eval_horizon] for c in codes},
        {c: series_by_code[c].close_ts for c in codes},
        oof_elig,
        block_days=block_days,
        n_boot=n_boot,
        day_shift_seconds=day_shift_sec_l,
    )
    daily_a, daily_ex, daily_ex_matched, day_audit_l = _compute_daily_opportunity_series_v586(
        oof_a,
        oof_m60,
        long_by_code,
        short_by_code,
        series_by_code,
        oof_elig,
        eval_horizon=eval_horizon,
        m60_matched_sig_by_code=oof_m60_matched,
        day_shift_seconds=day_shift_sec_l,
    )
    scorecard_loso, exec_sens_loso = _compute_dual_execution_scorecards(
        oof_raw_a,
        series_by_code,
        feats_by_code,
        long_by_code,
        short_by_code,
        oof_elig,
        barrier=barrier,
        primary_entry_mode=entry_mode,
        eval_horizon=eval_horizon,
        horizons=horizons,
        sub_series_provider=sub_l_getter,
    )

    per_sector_summary: dict[str, dict[str, Any]] = {}
    for sec in sectors:
        sec_codes = [c for c in codes if sector_by_code[c] == sec]
        r_list = []
        n_opp_sec = 0
        for c in sec_codes:
            em = oof_elig[c]
            n_opp_sec += int(np.sum(em))
            act = em & (oof_a[c] != 0)
            if np.any(act):
                rl = long_by_code[c].net_ret_1t_by_h[eval_horizon][act]
                rs = short_by_code[c].net_ret_1t_by_h[eval_horizon][act]
                rv = np.where(oof_a[c][act] == 1, rl, rs)
                r_list.append(rv[np.isfinite(rv)])
        r_cat = np.concatenate(r_list) if r_list else np.empty(0, dtype=np.float64)
        sc_sec = build_candidate_scorecard(
            {c: oof_raw_a[c] for c in sec_codes},
            {c: long_by_code[c] for c in sec_codes},
            {c: short_by_code[c] for c in sec_codes},
            {c: series_by_code[c] for c in sec_codes},
            {c: oof_elig[c] for c in sec_codes},
            horizon=eval_horizon,
            entry_mode=entry_mode,
            include_event_digest=False,
            n_boot=200,
        )
        cw_sec = sc_sec.get("cluster_equal_weighted", {})
        per_sector_summary[sec] = {
            "symbols": sec_codes,
            "n_opportunities": n_opp_sec,
            "n_filled_trades": int(r_cat.size),
            "net_1t_per_filled_trade": float(np.mean(r_cat)) if r_cat.size > 0 else 0.0,
            "net_1t_per_opportunity": float(np.sum(r_cat)) / float(max(1, n_opp_sec)),
            "n_matured_events": int(sc_sec.get("matured_filled_events", {}).get("n_matured_filled_events", 0)),
            "n_clusters": int(cw_sec.get("n_clusters", 0)),
            "cluster_net_win_rate_1t": cw_sec.get("cluster_net_win_rate_1t"),
            "cluster_expectancy_net_1t_sigma": cw_sec.get("cluster_expectancy_net_1t_sigma"),
            "cluster_expectancy_net_2t_sigma": cw_sec.get("cluster_expectancy_net_2t_sigma"),
            "cluster_ex_top5pct_expectancy_1t_sigma": cw_sec.get("cluster_ex_top5pct_expectancy_1t_sigma"),
        }

    return {
        "schema": "self_learner_v5_8_loso_wf_report",
        "timeframe": timeframe,
        "train_start_year": int(train_start_year),
        "train_end_year": eff_end_year,
        "n_folds": use_n_folds,
        "sectors": sectors,
        "train_symbols": codes,
        "data_cutoff": data_cutoff,
        "actual_min_open_ts": actual_min_open,
        "actual_max_open_ts": actual_max_open,
        "barrier": asdict(barrier),
        "include_families": list(include_families),
        "entry_mode": entry_mode,
        "eval_horizon": eval_horizon,
        "backend": backend,
        "loso_fold_sector_audit": loso_audit_rows,
        "per_sector_loso_summary": per_sector_summary,
        "track_a": agg_a,
        "track_b": agg_b,
        "three_class": agg_3c,
        "ma60_baseline": agg_m60,
        "probability_calibration": prob_cal,
        "candidate_scorecard": scorecard_loso,
        "execution_sensitivity": exec_sens_loso,
        "calendar_block_bootstrap": blk_boot,
        "daily_bucketing_audit": day_audit_l,
        "daily_net_1t_by_day": daily_a,
        "daily_excess_vs_ma60_by_day": daily_ex,
        "daily_excess_vs_ma60_fixed10_by_day": daily_ex,
        "daily_excess_vs_ma60_matched_by_day": daily_ex_matched,
    }


def _build_wrc_cohort_meta(
    report: dict[str, Any],
    *,
    validation_scheme: str,
) -> tuple[str, str, dict[str, Any]]:
    """Build strict homogeneous WRC cohort key preventing apples-vs-oranges or cross-span zero-fill mixing (v5.8.2)."""
    schema = str(report.get("schema") or "")
    opp_domain = (
        "pullback_reclaim"
        if (validation_scheme == "pullback_fsm_ablation" or schema == "self_learner_v5_8_pullback_fsm_nested_ablation")
        else "all_eligible_bars"
    )
    syms_sorted = sorted(str(x) for x in (report.get("train_symbols") or []))
    syms_sha12 = compute_dict_sha256({"train_symbols": syms_sorted})[:12]
    tsy = report.get("train_start_year")
    tey = report.get("train_end_year")
    dcut = report.get("data_cutoff")
    cohort = {
        "opportunity_domain": opp_domain,
        "train_symbols_sha12": syms_sha12,
        "train_start_year": int(tsy) if tsy is not None else None,
        "train_end_year": int(tey) if tey is not None else None,
        "data_cutoff": str(dcut) if dcut is not None else None,
    }
    cohort_key = (
        f"{opp_domain}__{syms_sha12}__"
        f"{cohort['train_start_year']}_{cohort['train_end_year']}__"
        f"{cohort['data_cutoff'] or 'none'}"
    )
    return opp_domain, cohort_key, cohort


def append_experiment_trial_ledger(
    ledger_path: Path,
    report: dict[str, Any],
    *,
    validation_scheme: str = "standard",
    label: str | None = None,
) -> dict[str, Any]:
    """Append one immutable experiment record with explicit homogeneous WRC cohort key (v5.8.2)."""
    lp = Path(ledger_path)
    lp.parent.mkdir(parents=True, exist_ok=True)
    opp_domain, cohort_key, wrc_cohort = _build_wrc_cohort_meta(
        report, validation_scheme=validation_scheme
    )
    sig_payload = {
        "schema": report.get("schema"),
        "validation_scheme": validation_scheme,
        "opportunity_domain": opp_domain,
        "timeframe": report.get("timeframe"),
        "barrier": report.get("barrier"),
        "include_families": report.get("include_families"),
        "entry_mode": report.get("entry_mode"),
        "eval_horizon": report.get("eval_horizon"),
        "backend": report.get("backend"),
        "train_start_year": report.get("train_start_year"),
        "train_end_year": report.get("train_end_year"),
        "train_symbols": report.get("train_symbols"),
        "data_cutoff": report.get("data_cutoff"),
        "label": label,
    }
    cfg_sha = compute_dict_sha256(sig_payload)
    pc_ov = report.get("probability_calibration", {}).get("overall", {})
    eh_key = str(report.get("eval_horizon", 8))
    ta_eh = report.get("track_a", {}).get("by_horizon", {}).get(eh_key, {})
    entry = {
        "recorded_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config_sha256": cfg_sha,
        "label": label or f"{validation_scheme}__{report.get('timeframe')}__{report.get('backend')}",
        "opportunity_domain": opp_domain,
        "wrc_cohort_key": cohort_key,
        "wrc_cohort": wrc_cohort,
        "config": sig_payload,
        "oof_all_mean_net_1t": ta_eh.get("robustness_all", {}).get("all_mean"),
        "oof_net_1t_per_opportunity": pc_ov.get("net_1t_per_opportunity"),
        "oof_bs_move": pc_ov.get("bs_move"),
        "oof_delta_bs_move_vs_base": pc_ov.get("delta_bs_move_vs_base"),
        "oof_bs_dir_given_move": pc_ov.get("bs_dir_given_move"),
        "oof_delta_bs_dir_vs_base": pc_ov.get("delta_bs_dir_vs_base"),
        "daily_bucketing_audit": report.get("daily_bucketing_audit"),
        "daily_net_1t_by_day": report.get("daily_net_1t_by_day", {}),
        "daily_excess_vs_ma60_by_day": report.get("daily_excess_vs_ma60_by_day", {}),
        "daily_excess_vs_ma60_matched_by_day": report.get("daily_excess_vs_ma60_matched_by_day"),
    }
    with lp.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def _evaluate_homogeneous_wrc_group(
    entries: list[dict[str, Any]],
    *,
    avg_block_len: float,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    all_days = sorted(
        {
            d
            for e in entries
            for d in list(e.get("daily_net_1t_by_day", {}).keys())
            + list(e.get("daily_excess_vs_ma60_by_day", {}).keys())
            + list((e.get("daily_excess_vs_ma60_matched_by_day") or {}).keys())
        }
    )
    m = len(entries)
    t = len(all_days)
    mat_zero = np.zeros((m, t), dtype=np.float64)
    mat_ma60 = np.zeros((m, t), dtype=np.float64)
    has_all_matched = all(isinstance(e.get("daily_excess_vs_ma60_matched_by_day"), dict) for e in entries)
    mat_ma60_matched = np.zeros((m, t), dtype=np.float64) if has_all_matched else None
    for r_i, e in enumerate(entries):
        dz = e.get("daily_net_1t_by_day", {})
        dm = e.get("daily_excess_vs_ma60_by_day", {})
        dmm = e.get("daily_excess_vs_ma60_matched_by_day") or {}
        for c_i, d_key in enumerate(all_days):
            mat_zero[r_i, c_i] = float(dz.get(d_key, 0.0))
            mat_ma60[r_i, c_i] = float(dm.get(d_key, 0.0))
            if mat_ma60_matched is not None:
                mat_ma60_matched[r_i, c_i] = float(dmm.get(d_key, 0.0))

    wrc_zero = white_reality_check_stationary_bootstrap(
        mat_zero, avg_block_len=avg_block_len, n_boot=n_boot, seed=seed
    )
    wrc_ma60 = white_reality_check_stationary_bootstrap(
        mat_ma60, avg_block_len=avg_block_len, n_boot=n_boot, seed=seed + 1
    )
    if mat_ma60_matched is not None:
        wrc_ma60_matched = white_reality_check_stationary_bootstrap(
            mat_ma60_matched, avg_block_len=avg_block_len, n_boot=n_boot, seed=seed + 2
        )
    else:
        wrc_ma60_matched = {
            "valid": False,
            "reason": "missing_daily_excess_vs_ma60_matched_by_day_on_some_entries",
            "n_trials": m,
            "n_days": t,
            "best_trial_idx": None,
            "wrc_p_value": None,
            "studentized_wrc_p_value": None,
            "hansen_spa_p_value": None,
            "raw_wrc_p_value": None,
        }
    b0 = wrc_zero.get("best_trial_idx")
    bm = wrc_ma60.get("best_trial_idx")
    bmm = wrc_ma60_matched.get("best_trial_idx")
    trial_labels = [str(e.get("label") or "") for e in entries]
    return {
        "valid": bool(wrc_zero.get("valid")),
        "n_trials": m,
        "n_days": t,
        "trial_labels": trial_labels,
        "opportunity_domain": entries[0].get("opportunity_domain"),
        "wrc_cohort": entries[0].get("wrc_cohort"),
        "best_vs_zero_config_sha256": entries[b0]["config_sha256"] if b0 is not None else None,
        "best_vs_zero_label": entries[b0]["label"] if b0 is not None else None,
        "best_vs_ma60_config_sha256": entries[bm]["config_sha256"] if bm is not None else None,
        "best_vs_ma60_label": entries[bm]["label"] if bm is not None else None,
        "best_vs_ma60_matched_config_sha256": entries[bmm]["config_sha256"] if bmm is not None else None,
        "best_vs_ma60_matched_label": entries[bmm]["label"] if bmm is not None else None,
        "vs_zero": wrc_zero,
        "vs_ma60": wrc_ma60,
        "vs_ma60_fixed10": wrc_ma60,
        "vs_ma60_matched": wrc_ma60_matched,
    }


def evaluate_trial_ledger_wrc(
    ledger_path: Path,
    *,
    cohort_key: str | None = None,
    avg_block_len: float = 5.0,
    n_boot: int = 2000,
    seed: int = 20261205,
) -> dict[str, Any]:
    """Read `experiment_trial_ledger.jsonl` and run cohort-isolated White's Reality Check (v5.8.2).

    Strictly groups trials by `wrc_cohort_key` (same symbol pool, year span, data_cutoff, and
    opportunity domain) so heterogeneous opportunity denominators (`all_eligible_bars` vs
    `pullback_reclaim`) or different calendar spans are NEVER pooled or zero-padded together!
    """
    lp = Path(ledger_path)
    if not lp.is_file():
        raise FileNotFoundError(f"Trial ledger not found: {lp}")
    entries: list[dict[str, Any]] = []
    for line in lp.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s:
            entries.append(json.loads(s))
    if not entries:
        return {
            "valid": False,
            "mixed_cohorts_refused": False,
            "n_total_trials": 0,
            "n_cohorts": 0,
            "cohort_keys": [],
            "by_cohort": {},
            "vs_zero": None,
            "vs_ma60": None,
        }

    grouped: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        ck = e.get("wrc_cohort_key")
        if not ck:
            cfg = e.get("config", {})
            _, ck, _ = _build_wrc_cohort_meta(cfg, validation_scheme=str(cfg.get("validation_scheme") or "standard"))
        grouped.setdefault(str(ck), []).append(e)

    if cohort_key is not None:
        if cohort_key not in grouped:
            raise KeyError(f"Requested WRC cohort_key '{cohort_key}' not found in {lp}; available={sorted(grouped.keys())}")
        res_c = _evaluate_homogeneous_wrc_group(
            grouped[cohort_key], avg_block_len=avg_block_len, n_boot=n_boot, seed=seed
        )
        return {
            **res_c,
            "cohort_key": cohort_key,
            "mixed_cohorts_refused": False,
            "n_total_trials": len(entries),
            "n_cohorts": 1,
            "cohort_keys": [cohort_key],
            "by_cohort": {cohort_key: res_c},
        }

    by_cohort: dict[str, dict[str, Any]] = {}
    for idx_c, ck in enumerate(sorted(grouped.keys())):
        by_cohort[ck] = _evaluate_homogeneous_wrc_group(
            grouped[ck], avg_block_len=avg_block_len, n_boot=n_boot, seed=seed + idx_c * 17
        )

    cohort_keys = sorted(by_cohort.keys())
    if len(cohort_keys) == 1:
        only = by_cohort[cohort_keys[0]]
        return {
            **only,
            "cohort_key": cohort_keys[0],
            "mixed_cohorts_refused": False,
            "n_total_trials": len(entries),
            "n_cohorts": 1,
            "cohort_keys": cohort_keys,
            "by_cohort": by_cohort,
        }

    return {
        "valid": False,
        "mixed_cohorts_refused": True,
        "reason": "heterogeneous_cohorts_evaluated_independently_in_by_cohort",
        "n_total_trials": len(entries),
        "n_cohorts": len(cohort_keys),
        "cohort_keys": cohort_keys,
        "by_cohort": by_cohort,
        "vs_zero": None,
        "vs_ma60": None,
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
    if s == "all_abcdef":
        return ALL_FAMILIES_WITH_F
    if s == "base_abcd":
        return BASE_ABCD_FAMILIES
    parts = tuple(p.strip() for p in s.split(",") if p.strip())
    if not parts:
        raise ValueError("Empty --families specification")
    invalid = [p for p in parts if p not in ALL_FAMILIES_WITH_F]
    if invalid:
        raise ValueError(f"Unknown feature families: {invalid}. Allowed: {ALL_FAMILIES_WITH_F}")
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
    eval_end_year: int | None = None,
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
                eval_end_year=eval_end_year,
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


def _make_tq_archive_subbar_provider(
    archive_root: Path,
    sub_tf: str,
    *,
    allow_2026: bool,
    frozen_manifest_sha: str | None,
    data_cutoff: str,
    cost_specs: dict[str, Any],
    warmup_bars: int,
    train_start_year: int = 2025,
    eval_end_year: int | None = None,
    allow_pre2025_train: bool = False,
    eval_start_ts: int | None = None,
    eval_end_ts: int | None = None,
) -> Callable[[str], OHLCVSeries | None]:
    """Create a lazy per-symbol sub-bar loader (`raw_tq` 5m or 1m) so 28-symbol runs stay within 8GB M1 RAM."""
    def _load(code: str) -> OHLCVSeries | None:
        try:
            return load_tq_archive_series(
                archive_root,
                code,
                sub_tf,
                source="raw_tq",
                allow_2026=allow_2026,
                frozen_manifest_sha=frozen_manifest_sha,
                data_cutoff=data_cutoff,
                cost_specs=cost_specs,
                warmup_bars=warmup_bars,
                train_start_year=train_start_year,
                eval_end_year=eval_end_year,
                allow_pre2025_train=allow_pre2025_train,
                eval_start_ts=eval_start_ts,
                eval_end_ts=eval_end_ts,
            )
        except (DataBoundaryViolation, FileNotFoundError):
            return None

    return _load


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Self-Learning Quant Engine v5.8.6 CLI")
    parser.add_argument(
        "--mode",
        choices=(
            "selftest",
            "step_a_2025",
            "zero_shot_oob",
            "step_b_2026_frozen",
            "step_b_oot_frozen",
            "forward_xray",
            "contract_audit",
            "etf_t1_probe",
        ),
        required=True,
    )
    parser.add_argument("--timeframes", default="30m,60m")
    parser.add_argument("--backend", choices=("logistic", "hgb", "both"), default="both")
    parser.add_argument("--barrier", choices=("sym_1_1", "clean_15_075", "both"), default="sym_1_1")
    parser.add_argument("--families", default="all_abcde", help="'all_abcde', 'all_abcdef', 'base_abcd', or comma list e.g. 'A,B,C,F1'")
    parser.add_argument(
        "--validation-scheme",
        choices=("standard", "loso_wf", "pullback_fsm_ablation"),
        default="standard",
        help="Validation protocol for step_a_2025: standard WF, pre-fit LOSO-WF, or M0/M1/M2 pullback FSM ablation",
    )
    parser.add_argument(
        "--trial-ledger",
        default=None,
        help="Optional path to shared append-only experiment_trial_ledger.jsonl (defaults to out_dir/experiment_trial_ledger.jsonl)",
    )
    parser.add_argument("--entry-mode", choices=("signal_close", "next_open"), default="signal_close")
    parser.add_argument("--eval-horizon", type=int, choices=(3, 5, 8, 12), default=8)
    parser.add_argument("--n-folds", type=int, default=None, help="Optional Walk-Forward fold count override")
    parser.add_argument(
        "--tq-archive-dir",
        default=None,
        help="Read-only path to market-data/tq-pro-archive/ (v5.8.5 Parquet bridge)",
    )
    parser.add_argument(
        "--archive-source",
        choices=("auto", "session_bars", "raw_tq"),
        default="auto",
        help="Parquet bar source under --tq-archive-dir (auto: session_bars for 10m/30m/60m/120m/240m, raw_tq for 5m/15m/1d)",
    )
    parser.add_argument(
        "--train-preset",
        choices=("core_28", "core_ex_gold_oil_25"),
        default=None,
        help="Optional Split v2 domestic training universe preset (core_28, core_ex_gold_oil_25)",
    )
    parser.add_argument(
        "--eval-preset",
        choices=("holdout_6", "probes_3", "etfs_6", "core_ex_gold_oil_25", "gold_silver_2"),
        default=None,
        help="Optional Split v2 evaluation preset (holdout_6, probes_3, etfs_6, core_ex_gold_oil_25, gold_silver_2)",
    )
    parser.add_argument(
        "--panel-balance",
        choices=("auto", "none", "archive_v2"),
        default="auto",
        help="Two-level panel balance weighting (auto -> archive_v2 when --tq-archive-dir is set, else none)",
    )
    parser.add_argument(
        "--index-ref-report",
        default=None,
        help="Optional Step A index report JSON for contract_audit retention/decay comparison",
    )
    parser.add_argument(
        "--use-oof-folds",
        action="store_true",
        help="Use per-fold strictly out-of-sample OOF bundles stored inside FrozenStepABundle during contract_audit (v5.8.6)",
    )
    parser.add_argument(
        "--train-start-year",
        type=int,
        default=2025,
        help="Step A start year (default 2025 per Constitution Iron Rule 8; <2025 requires --allow-pre2025-train)",
    )
    parser.add_argument(
        "--train-end-year",
        type=int,
        default=None,
        help="Step A domestic upper year <= 2025 (defaults to 2025; e.g. 2024 for Split v2 2016-2024 dev -> 2025 OOT-1)",
    )
    parser.add_argument(
        "--eval-year",
        type=int,
        choices=(2025, 2026),
        default=2026,
        help="Domestic Step B OOT exam year (default 2026; 2025 requires frozen bundle train_end_year <= 2024)",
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
        "--allow-2025-oot",
        action="store_true",
        help="Explicit opt-in to unlock authorized domestic 2025 OOT bridge exam (strictly <= 2025-12-31; NEVER unlocks 2026)",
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
    archive_root: Path | None = Path(args.tq_archive_dir) if args.tq_archive_dir else None
    eff_panel_balance = (
        ("archive_v2" if archive_root is not None else "none")
        if args.panel_balance == "auto"
        else str(args.panel_balance)
    )

    if args.mode == "step_a_2025":
        if not args.out_dir:
            raise ValueError("--out-dir is required for step_a_2025")
        if args.mt4_sqlite and (args.train_symbols or args.train_preset or archive_root is not None):
            raise DataBoundaryViolation(
                "Cannot combine domestic (--train-symbols/--train-preset/--tq-archive-dir) and --mt4-sqlite in Step A (MT4 Protocol Iron Red Line 3)!"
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
            elif args.train_preset == "core_28":
                codes_sorted = sorted({normalize_code(c) for c in ARCHIVE_CORE_28})
            elif args.train_preset == "core_ex_gold_oil_25":
                codes_sorted = sorted({normalize_code(c) for c in ARCHIVE_CORE_EX_GOLD_OIL_25})
            else:
                codes_sorted = sorted({normalize_code(c) for c, _, _ in UNIVERSE_INSTRUMENTS})
            eff_train_start_year = int(args.train_start_year)
            eff_train_end_year = 2025 if args.train_end_year is None else int(args.train_end_year)
            if not (eff_train_start_year <= eff_train_end_year <= 2025):
                raise DataBoundaryViolation(
                    f"Domestic Step A year span [{eff_train_start_year}, {eff_train_end_year}] invalid (must satisfy start <= end <= 2025)"
                )

        ledger_path = Path(args.trial_ledger) if args.trial_ledger else (out_dir / "experiment_trial_ledger.jsonl")
        summary: dict[str, Any] = {
            "schema": "self_learner_v5_8_step_a_summary",
            "validation_scheme": args.validation_scheme,
            "trial_ledger": str(ledger_path),
            "market_pool": (
                "mt4_standalone"
                if is_mt4_step_a
                else ("domestic_tq_archive" if archive_root is not None else "domestic_futures")
            ),
            "panel_balance_mode": (str(args.panel_balance) if (is_mt4_step_a and args.panel_balance != "auto") else ("none" if is_mt4_step_a else eff_panel_balance)),
            "train_start_year": eff_train_start_year,
            "train_end_year": eff_train_end_year,
            "train_symbols": codes_sorted,
            "data_cutoff": args.data_cutoff,
            "warmup_bars": int(args.warmup_bars),
            "backends": list(backends),
            "runs": {},
        }
        for tf in tfs:
            sub_dict: dict[str, OHLCVSeries] | None = None
            sub_provider: Callable[[str], OHLCVSeries | None] | None = None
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
                sub_tf = _resolve_subbar_tf(tf, use_archive=False)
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
                    if sub_tf == "5m"
                    else None
                )
            elif archive_root is not None:
                s_dict = {
                    code: load_tq_archive_series(
                        archive_root,
                        code,
                        tf,
                        source=args.archive_source,
                        allow_2026=False,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=args.warmup_bars,
                        train_start_year=eff_train_start_year,
                        eval_end_year=eff_train_end_year,
                        allow_pre2025_train=args.allow_pre2025_train,
                    )
                    for code in codes_sorted
                }
                sub_tf = _resolve_subbar_tf(tf, use_archive=True)
                if sub_tf is not None:
                    sub_provider = _make_tq_archive_subbar_provider(
                        archive_root,
                        sub_tf,
                        allow_2026=False,
                        frozen_manifest_sha=None,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=sub_wb,
                        train_start_year=eff_train_start_year,
                        eval_end_year=eff_train_end_year,
                        allow_pre2025_train=args.allow_pre2025_train,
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
                        eval_end_year=eff_train_end_year,
                        allow_pre2025_train=args.allow_pre2025_train,
                    )
                    for code in codes_sorted
                }
                sub_tf = _resolve_subbar_tf(tf, use_archive=False)
                sub_dict = (
                    _load_optional_subbar_dict(
                        codes_sorted,
                        allow_2026=False,
                        frozen_manifest_sha=None,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=sub_wb,
                        train_start_year=eff_train_start_year,
                        eval_end_year=eff_train_end_year,
                        allow_pre2025_train=args.allow_pre2025_train,
                    )
                    if sub_tf == "5m"
                    else None
                )
            run_pb = (
                str(args.panel_balance)
                if (is_mt4_step_a and args.panel_balance != "auto")
                else ("none" if is_mt4_step_a else eff_panel_balance)
            )
            for bar_spec in barriers:
                key = f"{tf}__{bar_spec.name}"
                sub_out = out_dir / tf / bar_spec.name
                sub_out.mkdir(parents=True, exist_ok=True)
                if args.validation_scheme == "loso_wf":
                    loso_by_bk: dict[str, Any] = {}
                    for bk in backends:
                        rep_l = run_loso_walk_forward_on_series_dict(
                            s_dict,
                            timeframe=tf,
                            barrier=bar_spec,
                            include_families=fams,
                            entry_mode=args.entry_mode,
                            eval_horizon=args.eval_horizon,
                            n_folds=args.n_folds,
                            backend=bk,
                            sub_series_by_code=sub_dict,
                            sub_series_provider=sub_provider,
                            data_cutoff=args.data_cutoff,
                            train_start_year=eff_train_start_year,
                            train_end_year=eff_train_end_year,
                            panel_balance_mode=run_pb,
                        )
                        (sub_out / f"loso_wf_{tf}_{bar_spec.name}_{bk}_report.json").write_text(
                            json.dumps(rep_l, indent=2, ensure_ascii=False), encoding="utf-8"
                        )
                        append_experiment_trial_ledger(
                            ledger_path, rep_l, validation_scheme="loso_wf", label=f"loso_wf__{key}__{bk}"
                        )
                        loso_by_bk[bk] = {
                            "per_sector_loso_summary": rep_l["per_sector_loso_summary"],
                            "calendar_block_bootstrap": rep_l["calendar_block_bootstrap"],
                            "probability_calibration_overall": rep_l["probability_calibration"]["overall"],
                        }
                    summary["runs"][key] = {"mode": "loso_wf", "by_backend": loso_by_bk}
                elif args.validation_scheme == "pullback_fsm_ablation":
                    fsm_by_bk: dict[str, Any] = {}
                    for bk in backends:
                        rep_f = run_pullback_fsm_nested_ablation_on_series_dict(
                            s_dict,
                            timeframe=tf,
                            barrier=bar_spec,
                            base_families=tuple(f for f in fams if f != "F1"),
                            entry_mode=args.entry_mode,
                            eval_horizon=args.eval_horizon,
                            n_folds=args.n_folds,
                            backend=bk,
                            sub_series_by_code=sub_dict,
                            sub_series_provider=sub_provider,
                            data_cutoff=args.data_cutoff,
                            train_start_year=eff_train_start_year,
                            train_end_year=eff_train_end_year,
                            panel_balance_mode=run_pb,
                        )
                        (sub_out / f"pullback_fsm_ablation_{tf}_{bar_spec.name}_{bk}_report.json").write_text(
                            json.dumps(rep_f, indent=2, ensure_ascii=False), encoding="utf-8"
                        )
                        for st_name, st_rep in rep_f["stages"].items():
                            stage_payload = {
                                "schema": rep_f["schema"],
                                "timeframe": rep_f["timeframe"],
                                "train_symbols": rep_f["train_symbols"],
                                "train_start_year": rep_f["train_start_year"],
                                "train_end_year": rep_f["train_end_year"],
                                "barrier": rep_f["barrier"],
                                "include_families": [st_name],
                                "entry_mode": rep_f["entry_mode"],
                                "eval_horizon": rep_f["eval_horizon"],
                                "backend": rep_f["backend"],
                                "data_cutoff": rep_f["data_cutoff"],
                                "track_a": st_rep["track_a"],
                                "probability_calibration": st_rep["probability_calibration"],
                                "daily_bucketing_audit": st_rep.get("daily_bucketing_audit"),
                                "daily_net_1t_by_day": st_rep["daily_net_1t_by_day"],
                                "daily_excess_vs_ma60_by_day": st_rep["daily_excess_vs_ma60_by_day"],
                                "daily_excess_vs_ma60_matched_by_day": st_rep.get("daily_excess_vs_ma60_matched_by_day"),
                            }
                            append_experiment_trial_ledger(
                                ledger_path,
                                stage_payload,
                                validation_scheme="pullback_fsm_ablation",
                                label=f"pullback_fsm__{key}__{bk}__{st_name}",
                            )
                        fsm_by_bk[bk] = rep_f["nested_deltas"]
                    summary["runs"][key] = {"mode": "pullback_fsm_ablation", "by_backend": fsm_by_bk}
                elif args.run_ablation:
                    ab_by_bk: dict[str, Any] = {}
                    for bk in backends:
                        ab = run_step_a_ablation_suite(
                            s_dict,
                            timeframe=tf,
                            barrier=bar_spec,
                            eval_horizon=args.eval_horizon,
                            backend=bk,
                            sub_series_by_code=sub_dict,
                            sub_series_provider=sub_provider,
                            data_cutoff=args.data_cutoff,
                            train_start_year=eff_train_start_year,
                            train_end_year=eff_train_end_year,
                            n_folds=args.n_folds,
                            panel_balance_mode=run_pb,
                        )
                        ab_summary: dict[str, Any] = {}
                        for lbl, rep in ab["ablation_reports"].items():
                            mpath = save_frozen_step_a_bundle(
                                ab["bundles"][lbl], sub_out / bk / lbl, prefix=f"step_a_{tf}_{bk}_{lbl}"
                            )
                            (sub_out / bk / lbl / f"step_a_{tf}_{bk}_{lbl}_report.json").write_text(
                                json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8"
                            )
                            append_experiment_trial_ledger(
                                ledger_path, rep, validation_scheme="ablation", label=f"ablation__{key}__{bk}__{lbl}"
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
                        n_folds=args.n_folds,
                        sub_series_by_code=sub_dict,
                        sub_series_provider=sub_provider,
                        data_cutoff=args.data_cutoff,
                        train_start_year=eff_train_start_year,
                        train_end_year=eff_train_end_year,
                        panel_balance_mode=run_pb,
                    )
                    manifests: dict[str, str] = {}
                    for bk in ("logistic", "hgb"):
                        mpath = save_frozen_step_a_bundle(
                            both_res["bundles"][bk], sub_out / bk, prefix=f"step_a_{tf}_{bar_spec.name}_{bk}"
                        )
                        (sub_out / bk / f"step_a_{tf}_{bar_spec.name}_{bk}_report.json").write_text(
                            json.dumps(both_res["reports"][bk], indent=2, ensure_ascii=False), encoding="utf-8"
                        )
                        append_experiment_trial_ledger(
                            ledger_path, both_res["reports"][bk], validation_scheme="standard", label=f"step_a__{key}__{bk}"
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
                        n_folds=args.n_folds,
                        backend=bk,
                        sub_series_by_code=sub_dict,
                        sub_series_provider=sub_provider,
                        data_cutoff=args.data_cutoff,
                        train_start_year=eff_train_start_year,
                        train_end_year=eff_train_end_year,
                        panel_balance_mode=run_pb,
                    )
                    mpath = save_frozen_step_a_bundle(bundle, sub_out, prefix=f"step_a_{tf}_{bar_spec.name}_{bk}")
                    (sub_out / f"step_a_{tf}_{bar_spec.name}_{bk}_report.json").write_text(
                        json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8"
                    )
                    append_experiment_trial_ledger(
                        ledger_path, rep, validation_scheme="standard", label=f"step_a__{key}__{bk}"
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
        sub_oob_map: dict[str, OHLCVSeries] = {}
        sub_oob_provider: Callable[[str], OHLCVSeries | None] | None = None
        raw_eval_syms: list[str] = []
        if args.eval_symbols:
            raw_eval_syms.extend([x.strip() for x in args.eval_symbols.split(",") if x.strip()])
        elif args.eval_preset == "holdout_6":
            raw_eval_syms.extend(ARCHIVE_NEW_LISTINGS_HOLDOUT_6)
        elif args.eval_preset == "probes_3":
            raw_eval_syms.extend(ARCHIVE_STRESS_PROBES_3)
        elif args.eval_preset == "core_ex_gold_oil_25":
            raw_eval_syms.extend(ARCHIVE_CORE_EX_GOLD_OIL_25)
        elif args.eval_preset == "gold_silver_2":
            raw_eval_syms.extend(ARCHIVE_GOLD_SILVER_2)

        if raw_eval_syms:
            dom_eval_codes: list[str] = []
            for raw_sym in raw_eval_syms:
                if archive_root is not None:
                    ser = load_tq_archive_series(
                        archive_root,
                        raw_sym,
                        bundle.timeframe,
                        source=args.archive_source,
                        allow_2026=False,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=args.warmup_bars,
                        train_start_year=args.train_start_year,
                        eval_end_year=args.train_end_year,
                        allow_pre2025_train=args.allow_pre2025_train,
                        eval_start_ts=ev_start_utc,
                        eval_end_ts=ev_end_utc,
                    )
                else:
                    ser = load_guarded_series(
                        raw_sym,
                        bundle.timeframe,
                        allow_2026=False,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=args.warmup_bars,
                        train_start_year=args.train_start_year,
                        eval_end_year=args.train_end_year,
                        allow_pre2025_train=args.allow_pre2025_train,
                    )
                    # Patch 3B (v5.8.3): Honor `--eval-start-date` / `--eval-end-date` on domestic zero_shot_oob!
                    if ev_start_utc is not None or ev_end_utc is not None:
                        ew_new = np.asarray(ser.eval_window_mask, dtype=bool).copy()
                        if ev_start_utc is not None:
                            ew_new &= ser.open_ts >= int(ev_start_utc)
                        if ev_end_utc is not None:
                            ew_new &= ser.close_ts <= int(ev_end_utc)
                        ser = OHLCVSeries(
                            symbol=ser.symbol,
                            code=ser.code,
                            timeframe=ser.timeframe,
                            tf_seconds=ser.tf_seconds,
                            open_ts=ser.open_ts,
                            close_ts=ser.close_ts,
                            open=ser.open,
                            high=ser.high,
                            low=ser.low,
                            close=ser.close,
                            is_limit_lock=ser.is_limit_lock,
                            cost_spec=ser.cost_spec,
                            limit_lock_dir=ser.limit_lock_dir,
                            eval_window_mask=ew_new,
                        )
                oob_dict[ser.code] = ser
                dom_eval_codes.append(ser.code)
            if dom_eval_codes:
                dom_sub_tf = _resolve_subbar_tf(bundle.timeframe, use_archive=(archive_root is not None))
                if archive_root is not None and dom_sub_tf is not None:
                    sub_oob_provider = _make_tq_archive_subbar_provider(
                        archive_root,
                        dom_sub_tf,
                        allow_2026=False,
                        frozen_manifest_sha=None,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=sub_wb,
                        train_start_year=args.train_start_year,
                        eval_end_year=args.train_end_year,
                        allow_pre2025_train=args.allow_pre2025_train,
                        eval_start_ts=ev_start_utc,
                        eval_end_ts=ev_end_utc,
                    )
                elif dom_sub_tf == "5m":
                    dom_subs = _load_optional_subbar_dict(
                        dom_eval_codes,
                        allow_2026=False,
                        frozen_manifest_sha=None,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=sub_wb,
                        train_start_year=args.train_start_year,
                        eval_end_year=args.train_end_year,
                        allow_pre2025_train=args.allow_pre2025_train,
                    )
                    if dom_subs:
                        sub_oob_map.update(dom_subs)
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
            if _resolve_subbar_tf(bundle.timeframe, use_archive=False) == "5m":
                mt4_subs = _load_optional_mt4_subbar_dict(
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
                if mt4_subs:
                    sub_oob_map.update(mt4_subs)
        sub_oob_dict: dict[str, OHLCVSeries] | None = sub_oob_map if sub_oob_map else None
        if not oob_dict:
            raise ValueError("zero_shot_oob requires --eval-symbols, --eval-preset, --external-ohlc-dir, or --mt4-sqlite + --mt4-symbols")

        exam = run_zero_shot_oob_on_series_dict(
            bundle,
            oob_dict,
            sub_series_oob_by_code=sub_oob_dict,
            sub_series_provider=sub_oob_provider,
            n_perms=args.n_perms,
            data_cutoff=args.data_cutoff,
            allow_pre2025_eval=bool(args.allow_pre2025_train),
            allow_2026_eval=bool(args.allow_mt4_2026),
        )
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"zero_shot_oob_{bundle.timeframe}_{bundle.backend}_exam.json"
        out_path.write_text(json.dumps(exam, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Zero-Shot OOB exam written to {out_path} (verified manifest SHA={msha[:12]})")
        return 0

    if args.mode in ("step_b_2026_frozen", "step_b_oot_frozen"):
        if not args.frozen_manifest or not args.out_dir:
            raise DataBoundaryViolation(f"--frozen-manifest and --out-dir are required for {args.mode}")
        bundle, msha = load_verified_frozen_bundle(Path(args.frozen_manifest))
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        if args.mt4_sqlite:
            if not args.eval_start_date or not args.eval_end_date:
                raise DataBoundaryViolation(
                    f"MT4 {args.mode} requires explicit --eval-start-date and --eval-end-date!"
                )
            d0 = dt.date.fromisoformat(str(args.eval_start_date).strip()[:10])
            d1 = dt.date.fromisoformat(str(args.eval_end_date).strip()[:10])
            ev_start_utc = int(dt.datetime(d0.year, d0.month, d0.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
            ev_end_utc = int(dt.datetime(d1.year, d1.month, d1.day, 23, 59, 59, tzinfo=dt.timezone.utc).timestamp()) + 1
            eff_end_utc = min(ev_end_utc, _parse_cutoff_utc_excl(args.data_cutoff))
            if int(getattr(bundle, "max_train_close_ts", 0)) > 0 and ev_start_utc < int(bundle.max_train_close_ts):
                raise DataBoundaryViolation(
                    f"MT4 Step B OOT eval_start_ts ({ev_start_utc}) overlaps frozen training window "
                    f"(max_train_close_ts={int(bundle.max_train_close_ts)})!"
                )
            target_syms = (
                sorted({normalize_code(x).upper() for x in args.mt4_symbols.split(",") if x.strip()})
                if args.mt4_symbols
                else list(bundle.codes)
            )
            unknown_syms = sorted(set(target_syms) - set(bundle.codes))
            if unknown_syms:
                raise DataBoundaryViolation(
                    f"{args.mode} evaluates frozen in-universe symbols only; unseen symbols {unknown_syms} must use zero_shot_oob!"
                )
            s_oot_dict: dict[str, OHLCVSeries] = {
                ms: load_mt4_sqlite_series(
                    Path(args.mt4_sqlite),
                    ms,
                    bundle.timeframe,
                    tick=args.external_tick,
                    fee_ticks=args.external_fee_ticks,
                    eval_start_ts=ev_start_utc,
                    eval_end_ts=eff_end_utc,
                    warmup_bars=args.warmup_bars,
                    frozen_manifest_sha=msha,
                    allow_mt4_2026=args.allow_mt4_2026,
                    allow_h1_warmup=args.allow_h1_warmup,
                )
                for ms in target_syms
            }
            sub_oot = (
                _load_optional_mt4_subbar_dict(
                    Path(args.mt4_sqlite),
                    target_syms,
                    tick=args.external_tick,
                    fee_ticks=args.external_fee_ticks,
                    eval_start_ts=ev_start_utc,
                    eval_end_ts=eff_end_utc,
                    warmup_bars=sub_wb,
                    frozen_manifest_sha=msha,
                    allow_mt4_2026=args.allow_mt4_2026,
                    allow_h1_warmup=args.allow_h1_warmup,
                )
                if _resolve_subbar_tf(bundle.timeframe, use_archive=False) == "5m"
                else None
            )
            exam = run_step_b_2026_on_series_dict(
                bundle,
                s_oot_dict,
                sub_series_2026_by_code=sub_oot,
                eval_min_ts=ev_start_utc,
                eval_max_ts=eff_end_utc,
                n_perms=args.n_perms,
                is_24x7=True,
                data_cutoff=args.data_cutoff,
            )
            out_path = out_dir / f"step_b_oot_mt4_{bundle.timeframe}_{bundle.barrier.name}_exam.json"
            out_path.write_text(json.dumps(exam, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"Step B MT4 OOT exam written to {out_path} (verified manifest SHA={msha[:12]})")
            return 0

        cost_specs = load_cost_specs()
        eval_year = int(args.eval_year)
        sub_oot_dom: dict[str, OHLCVSeries] | None = None
        sub_oot_provider: Callable[[str], OHLCVSeries | None] | None = None
        if eval_year == 2025:
            if int(getattr(bundle, "train_end_year", 2025)) >= 2025:
                raise DataBoundaryViolation(
                    f"Domestic --eval-year 2025 denied: frozen bundle train_end_year={bundle.train_end_year} already includes 2025!"
                )
            ev_min_ts = DESIGN_2025_START_TS
            ev_max_ts = DESIGN_2026_START_TS
            if int(getattr(bundle, "max_train_close_ts", 0)) > 0 and ev_min_ts < int(bundle.max_train_close_ts):
                raise DataBoundaryViolation(
                    f"Domestic --eval-year 2025 overlaps frozen max_train_close_ts={bundle.max_train_close_ts}!"
                )
            if archive_root is not None:
                s_oot_dom = {
                    code: load_tq_archive_series(
                        archive_root,
                        code,
                        bundle.timeframe,
                        source=args.archive_source,
                        allow_2026=False,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=args.warmup_bars,
                        train_start_year=2025,
                        eval_end_year=2025,
                    )
                    for code in bundle.codes
                }
                sub_tf_25 = _resolve_subbar_tf(bundle.timeframe, use_archive=True)
                if sub_tf_25 is not None:
                    sub_oot_provider = _make_tq_archive_subbar_provider(
                        archive_root,
                        sub_tf_25,
                        allow_2026=False,
                        frozen_manifest_sha=None,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=sub_wb,
                        train_start_year=2025,
                        eval_end_year=2025,
                    )
            else:
                s_oot_dom = {
                    code: load_guarded_series(
                        code,
                        bundle.timeframe,
                        allow_2026=False,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=args.warmup_bars,
                        train_start_year=2025,
                        eval_end_year=2025,
                    )
                    for code in bundle.codes
                }
                sub_oot_dom = (
                    _load_optional_subbar_dict(
                        bundle.codes,
                        allow_2026=False,
                        frozen_manifest_sha=None,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=sub_wb,
                        train_start_year=2025,
                        eval_end_year=2025,
                    )
                    if _resolve_subbar_tf(bundle.timeframe, use_archive=False) == "5m"
                    else None
                )
        else:
            ev_min_ts = DESIGN_2026_START_TS
            ev_max_ts = DESIGN_2027_START_TS
            if archive_root is not None:
                s_oot_dom = {
                    code: load_tq_archive_series(
                        archive_root,
                        code,
                        bundle.timeframe,
                        source=args.archive_source,
                        allow_2026=True,
                        frozen_manifest_sha=msha,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=args.warmup_bars,
                    )
                    for code in bundle.codes
                }
                sub_tf_26 = _resolve_subbar_tf(bundle.timeframe, use_archive=True)
                if sub_tf_26 is not None:
                    sub_oot_provider = _make_tq_archive_subbar_provider(
                        archive_root,
                        sub_tf_26,
                        allow_2026=True,
                        frozen_manifest_sha=msha,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=sub_wb,
                    )
            else:
                s_oot_dom = {
                    code: load_guarded_series(
                        code,
                        bundle.timeframe,
                        allow_2026=True,
                        frozen_manifest_sha=msha,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=args.warmup_bars,
                    )
                    for code in bundle.codes
                }
                sub_oot_dom = (
                    _load_optional_subbar_dict(
                        bundle.codes,
                        allow_2026=True,
                        frozen_manifest_sha=msha,
                        data_cutoff=args.data_cutoff,
                        cost_specs=cost_specs,
                        warmup_bars=sub_wb,
                    )
                    if _resolve_subbar_tf(bundle.timeframe, use_archive=False) == "5m"
                    else None
                )

        exam = run_step_b_2026_on_series_dict(
            bundle,
            s_oot_dom,
            sub_series_2026_by_code=sub_oot_dom,
            sub_series_provider=sub_oot_provider,
            eval_min_ts=ev_min_ts,
            eval_max_ts=ev_max_ts,
            n_perms=args.n_perms,
            data_cutoff=args.data_cutoff,
        )
        out_path = out_dir / f"step_b_{eval_year}_{bundle.timeframe}_{bundle.barrier.name}_exam.json"
        out_path.write_text(json.dumps(exam, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Step B {eval_year} exam written to {out_path} (verified manifest SHA={msha[:12]})")
        return 0

    if args.mode == "contract_audit":
        if not args.frozen_manifest or not args.out_dir or archive_root is None:
            raise DataBoundaryViolation("--frozen-manifest, --tq-archive-dir, and --out-dir are required for contract_audit")
        bundle, msha = load_verified_frozen_bundle(Path(args.frozen_manifest))
        ref_exp: float | None = None
        ref_wr: float | None = None
        if args.index_ref_report:
            ref_obj = json.loads(Path(args.index_ref_report).read_text(encoding="utf-8"))
            cw = (ref_obj.get("candidate_scorecard") or {}).get("cluster_equal_weighted") or {}
            if "cluster_expectancy_net_1t_sigma" in cw:
                ref_exp = float(cw["cluster_expectancy_net_1t_sigma"])
            if "cluster_net_win_rate_1t" in cw:
                ref_wr = float(cw["cluster_net_win_rate_1t"])
        syms_opt = (
            [normalize_code(x) for x in args.eval_symbols.split(",") if x.strip()]
            if args.eval_symbols
            else None
        )
        eff_ca_end = args.eval_end_date or "2024-12-31"
        if args.allow_2025_oot and (not args.allow_mt4_2026):
            if str(eff_ca_end)[:10] > "2025-12-31" or _parse_cutoff_close_ts(args.data_cutoff, is_shanghai_wall_clock=True) > DESIGN_2026_START_TS:
                raise DataBoundaryViolation(
                    f"--allow-2025-oot strictly locks <= 2025-12-31 and NEVER unlocks 2026 vault "
                    f"(got eval_end_date={eff_ca_end}, data_cutoff={args.data_cutoff})!"
                )
        rep_ca = run_contract_execution_audit(
            bundle,
            archive_root,
            symbols=syms_opt,
            eval_start_date=args.eval_start_date or "2016-01-01",
            eval_end_date=eff_ca_end,
            data_cutoff=args.data_cutoff,
            allow_2025_2026=bool(args.allow_mt4_2026 or args.allow_2025_oot),
            index_reference_cluster_exp_1t=ref_exp,
            index_reference_cluster_wr_1t=ref_wr,
            use_oof_fold_bundles=bool(args.use_oof_folds),
        )
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"contract_audit_{bundle.timeframe}_{bundle.barrier.name}_{bundle.backend}.json"
        out_path.write_text(json.dumps(rep_ca, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Contract execution audit written to {out_path} (verified manifest SHA={msha[:12]})")
        return 0

    if args.mode == "etf_t1_probe":
        if not args.frozen_manifest or not args.out_dir or archive_root is None:
            raise DataBoundaryViolation("--frozen-manifest, --tq-archive-dir, and --out-dir are required for etf_t1_probe")
        bundle, msha = load_verified_frozen_bundle(Path(args.frozen_manifest))
        etf_list = (
            [normalize_code(x) for x in args.eval_symbols.split(",") if x.strip()]
            if args.eval_symbols
            else list(ARCHIVE_BROAD_ETFS_6)
        )
        eff_etf_end = args.eval_end_date or "2024-12-31"
        if args.allow_2025_oot and (not args.allow_mt4_2026):
            if str(eff_etf_end)[:10] > "2025-12-31" or _parse_cutoff_close_ts(args.data_cutoff, is_shanghai_wall_clock=True) > DESIGN_2026_START_TS:
                raise DataBoundaryViolation(
                    f"--allow-2025-oot strictly locks <= 2025-12-31 and NEVER unlocks 2026 vault "
                    f"(got eval_end_date={eff_etf_end}, data_cutoff={args.data_cutoff})!"
                )
        rep_etf = run_etf_t1_long_transfer_probe(
            bundle,
            archive_root,
            etf_symbols=etf_list,
            eval_start_date=args.eval_start_date or "2018-01-01",
            eval_end_date=eff_etf_end,
            data_cutoff=args.data_cutoff,
            allow_2025_2026=bool(args.allow_mt4_2026 or args.allow_2025_oot),
        )
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"etf_t1_probe_{bundle.timeframe}_{bundle.barrier.name}_{bundle.backend}.json"
        out_path.write_text(json.dumps(rep_etf, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"ETF T+1 long transfer probe written to {out_path} (verified manifest SHA={msha[:12]})")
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
        fx_cutoff_ts = _parse_cutoff_close_ts(args.data_cutoff, is_shanghai_wall_clock=True)
        cost_specs = load_cost_specs()

        all_trades = []
        per_file_locks: dict[str, Any] = {}
        for jf in sorted(inc_dir.glob("*.json")):
            tr_list, lk = parse_incubator_json_guarded(
                jf, min_freeze_ts=min_freeze_ts, ts_anchor=args.ts_anchor, cutoff_ts=fx_cutoff_ts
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
            all_trades, _provider, min_freeze_ts=min_freeze_ts, cutoff_ts=fx_cutoff_ts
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
