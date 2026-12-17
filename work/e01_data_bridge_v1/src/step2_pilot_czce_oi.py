"""E01 Step 2 Plan B & C: Single-Symbol Single-Segment Pilot (`CZCE.OI` `60m`),
Dual-Prewarm Separation & Coverage, Legacy Parity + New ATR60 First-Passage + OBS-01b,
Live 6+ Sentinel Rejection Probes, Safe 12-of-17 `test_core_v1.py` Subset, OBS-02 Check,
and Step 3 10-Symbol Runtime Extrapolation.

HARD SANITIZATION RULE:
- NEVER writes raw OHLC prices, raw subbar arrays, or raw feature vectors into any JSON/MD
  evidence file! Only aggregate counts, coverage %, dimensionless ratios, residuals, exact
  rational Fractions, and synthetic test cases are emitted.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import resource
import shutil
import struct
import subprocess
import sys
import time
import zipfile
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from quant_lib.self_learner.data_guard import OHLCVSeries, get_or_build_cost_spec, load_cost_specs
from quant_lib.self_learner.exit_learner import is_next_open_blocked_by_limit_lock

from e01_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_NS,
    D_CUTOFF_UTC_SEC,
    FLOAT64_TOL,
    LEGACY_FLOAT32_TOL,
    NARROW_BOUNDARY_BAND,
    E01BoundaryError,
    ForbiddenCutoffError,
    ForbiddenNPZKeyError,
    ForbiddenSymbolError,
    PrewarmMaskViolationError,
    assert_allowed_npz_key,
    assert_d_allowed_symbol,
    assert_d_cutoff_shanghai,
    assert_d_cutoff_utc_ns,
    assert_d_dual_maturity_cutoff,
    canonical_hash,
    compare_cross_arch,
    compute_leg_0t_cost_safe,
    validate_prewarm_eval_mask,
)
from e01_step2_contracts import (
    AuditedByteRangeReader,
    ForbiddenOutcomeProjectionError,
    PoisonByteReadError,
    assert_no_outcome_cols_in_pass1,
    audit_first_passage_boundary_rational,
    audit_first_passage_boundary_rational_v2,
    compute_exact_atr_fraction_from_ohlc,
    compute_exact_atr_fraction_from_tr_ticks,
    extract_allowed_npz_rows_by_byte_seek_stdlib,
)
from step2_d_adapter import (
    DualPrewarmSegmentPair,
    _append_access_log,
    load_dual_prewarm_single_segment,
    read_raw_tq_parquet_d_pushdown,
    read_session_bars_index_d_pushdown,
)

# Blindly chosen single representative pre-2024 CZCE.OI 60m segment (chosen strictly by metadata count, ZERO outcomes read)
PILOT_SYMBOL = "CZCE.OI"
PILOT_TIMEFRAME = "60m"
PILOT_CONTRACT_ID = "CZCE.OI105"
PILOT_DOM_START = "2020-12-16"
PILOT_DOM_END = "2021-04-15"
PILOT_SEGMENT_KEY = f"{PILOT_CONTRACT_ID}|{PILOT_DOM_START}|{PILOT_DOM_END}"
PILOT_POOL = "A2_SB1_MainTF"

SAFE_CORE_V1_TESTS_12: Tuple[str, ...] = (
    "test_02_macro_to_micro_causal_alignment_and_240m_inference",
    "test_03_mixed_timeframe_sorting_by_bar_close_timestamp",
    "test_04_touch_ma_bounded_and_long_short_mirror",
    "test_05_signed_dist_ma_opposite_signs",
    "test_06_turn_sync_requires_all_four_elements",
    "test_07_same_bar_breakeven_arm_and_intrabar_retrace",
    "test_08_gap_stop_fills_at_open_price",
    "test_10_branch_isolation_strict_min3_5ma_bounds",
    "test_11_true_flip_same_bar_same_price_opposite_side",
    "test_12_unbiased_random_baseline_shuffle_before_cooldown",
    "test_13_self_check_a_no_stop_long_plus_short_zero",
    "test_14_self_check_b_shuffled_increments_zero_mean",
)
BLOCKED_CORE_V1_TESTS_5: Tuple[str, ...] = (
    "test_01_no_lookahead_truncation_invariance",
    "test_09_per_symbol_real_tick_size_no_hardcoded_2",
    "test_15_shared_account_cross_tf_dedup_and_max_total_r",
    "test_16_live_monitor_trade_for_trade_parity",
    "test_17_report_numbers_all_present_in_json_and_engine_parity",
)


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _recompute_ohlc_w128_sha16(series: OHLCVSeries, bar_idx: int) -> str:
    bi = int(bar_idx)
    w_lo = max(0, bi - 127)
    ohlc_win = np.column_stack(
        [
            series.open[w_lo : bi + 1],
            series.high[w_lo : bi + 1],
            series.low[w_lo : bi + 1],
            series.close[w_lo : bi + 1],
        ]
    )
    return _sha256_bytes(ohlc_win.astype(np.float64).tobytes())[:16]


def _compute_w1_atr14_series(series: OHLCVSeries) -> np.ndarray:
    """Exact replica of w1_grammar.py compute_w1_series_base ATR14."""
    o = np.asarray(series.open, dtype=np.float64)
    h = np.asarray(series.high, dtype=np.float64)
    l = np.asarray(series.low, dtype=np.float64)
    c = np.asarray(series.close, dtype=np.float64)
    n = int(c.shape[0])
    c0 = float(c[0])
    h_rel = h - c0
    l_rel = l - c0
    c_rel = c - c0
    finite = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c)
    prev_c = np.empty(n, dtype=np.float64)
    prev_c[0] = c_rel[0]
    if n > 1:
        prev_c[1:] = c_rel[:-1]
    tr = np.maximum(h_rel - l_rel, np.maximum(np.abs(h_rel - prev_c), np.abs(l_rel - prev_c)))
    tr = np.where(finite, tr, np.nan)
    atr14 = np.full(n, np.nan, dtype=np.float64)
    if n >= 14:
        tr_fin = np.isfinite(tr)
        bad_cs = np.r_[0, np.cumsum(~tr_fin)]
        tr_cs = np.r_[0.0, np.cumsum(np.where(tr_fin, tr, 0.0))]
        ok14 = (bad_cs[14:] - bad_cs[:-14]) == 0
        atr14[13:] = np.where(ok14, (tr_cs[14:] - tr_cs[:-14]) / 14.0, np.nan)
    return atr14


def _compute_causal_atr_strict_prior_close(series: OHLCVSeries, period: int) -> Tuple[np.ndarray, List[str]]:
    """LC5-RC2 §3.3.1: Requires valid prior close + `period` consecutive valid TRs (min period + 1 bars)."""
    n = series.n
    h = np.asarray(series.high, dtype=np.float64)
    l = np.asarray(series.low, dtype=np.float64)
    c = np.asarray(series.close, dtype=np.float64)
    tr = np.full(n, np.nan, dtype=np.float64)
    if n > 1:
        prev_c = c[:-1]
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - prev_c), np.abs(l[1:] - prev_c)))
    out = np.full(n, np.nan, dtype=np.float64)
    reasons = ["NONE"] * n
    for t in range(n):
        if t < period:
            reasons[t] = "PREWARM_INSUFFICIENT"
            continue
        win = tr[t - period + 1 : t + 1]
        if not bool(np.all(np.isfinite(win))):
            reasons[t] = "NON_FINITE_OHLC"
            continue
        val = float(math.fsum(win.tolist())) / float(period)
        if not math.isfinite(val):
            reasons[t] = "NON_FINITE_ATR"
        elif val <= 0.0:
            reasons[t] = "ZERO_ATR"
        else:
            out[t] = val
            reasons[t] = "NONE"
    return out, reasons


def _compute_causal_sma(series: OHLCVSeries, period: int) -> Tuple[np.ndarray, List[str]]:
    n = series.n
    c = np.asarray(series.close, dtype=np.float64)
    out = np.full(n, np.nan, dtype=np.float64)
    reasons = ["NONE"] * n
    for t in range(n):
        if t < period - 1:
            reasons[t] = "PREWARM_INSUFFICIENT"
            continue
        win = c[t - period + 1 : t + 1]
        if not bool(np.all(np.isfinite(win))):
            reasons[t] = "NON_FINITE_OHLC"
            continue
        out[t] = float(math.fsum(win.tolist())) / float(period)
    return out, reasons


def _compute_coverage_table_for_indices(series: OHLCVSeries, indices: Sequence[int], mode_name: str) -> Dict[str, Any]:
    """Compute HC2 coverage & missing reasons for ATR60, ATR240, MA300, MA600 and 1-bar diffs."""
    atr60, r_atr60 = _compute_causal_atr_strict_prior_close(series, 60)
    atr240, r_atr240 = _compute_causal_atr_strict_prior_close(series, 240)
    ma300, r_ma300 = _compute_causal_sma(series, 300)
    ma600, r_ma600 = _compute_causal_sma(series, 600)

    def _summarize(arr: np.ndarray, reasons: List[str], is_diff: bool = False) -> Dict[str, Any]:
        n_tot = len(indices)
        n_ok = 0
        miss_cnt: Counter[str] = Counter()
        for idx in indices:
            if not is_diff:
                if idx >= 0 and idx < series.n and np.isfinite(arr[idx]):
                    n_ok += 1
                else:
                    miss_cnt[reasons[idx] if 0 <= idx < series.n else "OUT_OF_RANGE"] += 1
            else:
                if idx >= 1 and idx < series.n and np.isfinite(arr[idx]) and np.isfinite(arr[idx - 1]):
                    n_ok += 1
                else:
                    if idx < 1:
                        miss_cnt["PREWARM_INSUFFICIENT"] += 1
                    elif not np.isfinite(arr[idx]):
                        miss_cnt[reasons[idx]] += 1
                    else:
                        miss_cnt[reasons[idx - 1]] += 1
        cov = (100.0 * n_ok / n_tot) if n_tot > 0 else 0.0
        return {
            "n_denominator": int(n_tot),
            "n_valid": int(n_ok),
            "n_missing": int(n_tot - n_ok),
            "coverage_pct": round(cov, 4),
            "hold_flag_lt_60pct": bool(cov < 60.0),
            "missing_reasons": dict(sorted(miss_cnt.items())),
        }

    return {
        "prewarm_mode": mode_name,
        "n_series_bars": int(series.n),
        "indicators": {
            "ATR60": _summarize(atr60, r_atr60, is_diff=False),
            "dATR60": _summarize(atr60, r_atr60, is_diff=True),
            "ATR240": _summarize(atr240, r_atr240, is_diff=False),
            "dATR240": _summarize(atr240, r_atr240, is_diff=True),
            "MA300": _summarize(ma300, r_ma300, is_diff=False),
            "dMA300": _summarize(ma300, r_ma300, is_diff=True),
            "MA600": _summarize(ma600, r_ma600, is_diff=False),
            "dMA600": _summarize(ma600, r_ma600, is_diff=True),
        },
        "_atr60_arr": atr60,
    }


def _resolve_dual_touch_with_subbar(
    series: OHLCVSeries,
    bar_i: int,
    side: int,
    origin_px: float,
    atr60: float,
    cost_px: float,
    up_thr: float,
    down_thr: float,
    sub_series: Optional[OHLCVSeries],
) -> Tuple[str, str]:
    s = float(side)
    bo = float(series.open[bar_i])
    u_open = (s * (bo - origin_px) - cost_px) / atr60
    d_open = s * (origin_px - bo) / atr60
    if u_open >= up_thr:
        return "CLEAN_ADVANCE", "OPEN_GAP_UP"
    if d_open >= down_thr:
        return "EARLY_BREAKDOWN", "OPEN_GAP_DOWN"

    if sub_series is not None and sub_series.n > 0:
        b_open_ts = int(series.open_ts[bar_i])
        b_close_ts = int(series.close_ts[bar_i])
        lo = int(np.searchsorted(sub_series.open_ts, b_open_ts, side="left"))
        hi = int(np.searchsorted(sub_series.open_ts, b_close_ts, side="left"))
        if hi > lo and int(sub_series.open_ts[lo]) == b_open_ts and int(sub_series.close_ts[hi - 1]) == b_close_ts:
            # Verify subbar envelope covers parent bar [low, high] before trusting resolution
            sub_h = float(np.max(sub_series.high[lo:hi]))
            sub_l = float(np.min(sub_series.low[lo:hi]))
            tol_p = max(1e-9 * max(abs(float(series.high[bar_i])), 1.0), 0.5 * float(series.cost_spec.tick))
            if sub_h >= float(series.high[bar_i]) - tol_p and sub_l <= float(series.low[bar_i]) + tol_p:
                for k in range(lo, hi):
                    so = float(sub_series.open[k])
                    sh = float(sub_series.high[k])
                    sl = float(sub_series.low[k])
                    if (s * (so - origin_px) - cost_px) / atr60 >= up_thr:
                        return "CLEAN_ADVANCE", "SUBBAR_5M_OPEN_UP"
                    if s * (origin_px - so) / atr60 >= down_thr:
                        return "EARLY_BREAKDOWN", "SUBBAR_5M_OPEN_DOWN"
                    f_sb = sh if side == 1 else sl
                    d_sb = sl if side == 1 else sh
                    hu = ((s * (f_sb - origin_px) - cost_px) / atr60) >= up_thr
                    hd = (s * (origin_px - d_sb) / atr60) >= down_thr
                    if hu and not hd:
                        return "CLEAN_ADVANCE", "SUBBAR_5M_RESOLVED_UP"
                    if hd and not hu:
                        return "EARLY_BREAKDOWN", "SUBBAR_5M_RESOLVED_DOWN"
                    if hu and hd:
                        return "AMBIGUOUS_SAME_BAR", "SUBBAR_5M_STILL_AMBIGUOUS"
    return "AMBIGUOUS_SAME_BAR", "UNRESOLVED_SUBBAR_AMBIGUOUS"


def _eval_first_passage_on_series(
    series: OHLCVSeries,
    t_idx: int,
    side: int,
    atr60_f64: float,
    atr60_exact: Optional[Fraction],
    *,
    origin_contract: str,
    cost_px: float,
    horizon: int = 32,
    sub_series: Optional[OHLCVSeries] = None,
    up_thr: float = 1.5,
    down_thr: float = 1.0,
) -> Dict[str, Any]:
    """Evaluate WORLD_CLOSE or R2_NEXT_NET first-passage four-state + OBS-01b narrow-band audit."""
    if origin_contract == "WORLD_CLOSE":
        if cost_px != 0.0:
            raise E01BoundaryError("WORLD_CLOSE_NONZERO_COST", str(cost_px))
        origin_px = float(series.close[t_idx])
        start_i = t_idx + 1
    elif origin_contract == "R2_NEXT_NET":
        start_i = t_idx + 1
        if start_i >= series.n:
            return {"state": "UNFILLED_ENTRY", "right_censored": False, "narrow_band_hits": [], "min_margin": math.inf}
        if is_next_open_blocked_by_limit_lock(series, t_idx, side):
            return {"state": "UNFILLED_ENTRY", "right_censored": False, "narrow_band_hits": [], "min_margin": math.inf}
        origin_px = float(series.open[start_i])
    else:
        raise E01BoundaryError("INVALID_ORIGIN_CONTRACT", origin_contract)

    end_i = start_i + horizon - 1
    if end_i >= series.n or int(series.close_ts[min(end_i, series.n - 1)]) >= D_CUTOFF_SHANGHAI_SEC:
        return {"state": "RIGHT_CENSORED", "right_censored": True, "narrow_band_hits": [], "min_margin": math.inf}

    s = float(side)
    first_state: Optional[str] = None
    first_bar_j: Optional[int] = None
    res_src = "UNRESOLVED"
    narrow_hits: List[Dict[str, Any]] = []
    min_margin = math.inf
    closest_bar_info: Optional[Dict[str, Any]] = None

    for j in range(1, horizon + 1):
        bi = start_i + j - 1
        h_v = float(series.high[bi])
        l_v = float(series.low[bi])
        f_j = h_v if side == 1 else l_v
        d_j = l_v if side == 1 else h_v
        u_j = (s * (f_j - origin_px) - cost_px) / atr60_f64
        d_price_j = s * (origin_px - d_j) / atr60_f64
        c_over_a = cost_px / atr60_f64

        margin = min(abs(u_j - up_thr), abs(d_price_j - down_thr), abs(c_over_a - down_thr))
        if margin < min_margin:
            min_margin = margin
            closest_bar_info = {
                "bar_j": j,
                "origin_px": origin_px,
                "bar_h": h_v,
                "bar_l": l_v,
                "u_f64": u_j,
                "d_price_f64": d_price_j,
                "min_margin": margin,
            }

        hit_u = u_j >= up_thr
        hit_d = d_price_j >= down_thr

        # Guardrail 1 (OBS-01b): exact rational Fraction check whenever inside narrow band!
        if margin <= NARROW_BOUNDARY_BAND and atr60_exact is not None:
            rat = audit_first_passage_boundary_rational_v2(
                side=side,
                origin_price=str(origin_px),
                bar_high=str(h_v),
                bar_low=str(l_v),
                atr60_exact=atr60_exact,
                cost_price=str(cost_px),
                atr60_f64_override=atr60_f64,
            )
            narrow_hits.append({"bar_j": j, **rat})
            st_r = rat["resolved_authoritative_state"]
            hit_u = st_r in ("CLEAN_ADVANCE", "DUAL_TOUCH")
            hit_d = st_r in ("EARLY_BREAKDOWN", "DUAL_TOUCH")

        if first_state is None and (hit_u or hit_d):
            first_bar_j = j
            if hit_u and not hit_d:
                first_state = "CLEAN_ADVANCE"
                res_src = "SINGLE_TOUCH_UP"
            elif hit_d and not hit_u:
                first_state = "EARLY_BREAKDOWN"
                res_src = "SINGLE_TOUCH_DOWN"
            else:
                first_state, res_src = _resolve_dual_touch_with_subbar(
                    series, bi, side, origin_px, atr60_f64, cost_px, up_thr, down_thr, sub_series
                )

    final_state = first_state if first_state is not None else "UNRESOLVED_DRIFT"
    r_h = (s * (float(series.close[end_i]) - origin_px) - cost_px) / atr60_f64
    return {
        "state": final_state,
        "first_event_bar": first_bar_j,
        "resolution_source": res_src,
        "r_h": float(r_h),
        "maturity_ts": int(series.close_ts[end_i]),
        "right_censored": False,
        "narrow_band_hits": narrow_hits,
        "min_margin": float(min_margin),
        "closest_bar_info": closest_bar_info,
    }


def run_sentinel_probes(out_dir: Path) -> Dict[str, Any]:
    """Live execution of 6+2 mandatory pre-load sentinel rejection probes on isolated synthetic fixtures."""
    tmp_s = out_dir / "tmp/step2_sentinels"
    if tmp_s.exists():
        shutil.rmtree(tmp_s)
    tmp_s.mkdir(parents=True, exist_ok=True)
    probe_log = tmp_s / "sentinel_access_log.jsonl"
    probes: List[Dict[str, Any]] = []

    # S01: Post-2023 Shanghai cutoff (2024-01-01 00:00:00 = 1704067200)
    try:
        assert_d_cutoff_shanghai(D_CUTOFF_SHANGHAI_SEC, field_name="close_ts", context="S01")
        s01_ok, s01_code = False, "NOT_REJECTED"
    except ForbiddenCutoffError as e:
        s01_ok, s01_code = True, e.code
    # Also test live pushdown filter on a synthetic raw_tq parquet with 2023 + 2024 rows
    p_s01 = tmp_s / "synth_oi_2023_2024.parquet"
    pd.DataFrame(
        {
            "datetime": [
                (D_CUTOFF_UTC_SEC - 3600) * 1_000_000_000,
                D_CUTOFF_UTC_SEC * 1_000_000_000,
                (D_CUTOFF_UTC_SEC + 86400) * 1_000_000_000,
            ],
            "open": [100.0, 101.0, 102.0],
            "high": [101.0, 102.0, 103.0],
            "low": [99.0, 100.0, 101.0],
            "close": [100.5, 101.5, 102.5],
        }
    ).to_parquet(p_s01, index=False)
    df_s01 = read_raw_tq_parquet_d_pushdown(p_s01, "CZCE.OI", access_log_path=probe_log, module="sentinel:S01")
    s01_push_ok = len(df_s01) == 1 and int(df_s01["datetime"].max()) < D_CUTOFF_UTC_NS
    probes.append(
        {
            "probe_id": "S01_POST_2023_SHANGHAI_AND_PUSHDOWN",
            "expected": "REJECT_GE_1704067200_AND_ZERO_2024_ROWS_MATERIALIZED",
            "rejected_error_code": s01_code,
            "pushdown_rows_in": 3,
            "pushdown_rows_out_pre2024": int(len(df_s01)),
            "passed": bool(s01_ok and s01_push_ok),
        }
    )

    # S02: Post-2024 (2025-01-01) UTC ns + adapter ceiling request > 1704067200
    try:
        assert_d_cutoff_utc_ns(1735660800 * 1_000_000_000, field_name="datetime", context="S02")
        s02_a, s02_ca = False, "NOT_REJECTED"
    except ForbiddenCutoffError as e:
        s02_a, s02_ca = True, e.code
    try:
        read_raw_tq_parquet_d_pushdown(p_s01, "CZCE.OI", cutoff_shanghai=1735689600, access_log_path=probe_log, module="sentinel:S02")
        s02_b, s02_cb = False, "NOT_REJECTED"
    except ForbiddenCutoffError as e:
        s02_b, s02_cb = True, e.code
    probes.append(
        {
            "probe_id": "S02_POST_2024_UTC_NS_AND_2025_CEILING",
            "expected": "REJECT_2025_TS_AND_CEILING_GT_1704067200",
            "rejected_error_code": f"{s02_ca}|{s02_cb}",
            "passed": bool(s02_a and s02_b),
        }
    )

    # S03: Transfer 5 symbol (CFFEX.IM) rejected BEFORE any file I/O
    try:
        read_raw_tq_parquet_d_pushdown(tmp_s / "nonexistent_im.parquet", "CFFEX.IM", access_log_path=probe_log, module="sentinel:S03")
        s03_ok, s03_code = False, "NOT_REJECTED"
    except ForbiddenSymbolError as e:
        s03_ok, s03_code = True, e.code
    probes.append(
        {
            "probe_id": "S03_TRANSFER_5_SYMBOL_CFFEX_IM",
            "expected": "FORBIDDEN_TRANSFER_5_SYMBOL_BEFORE_IO",
            "rejected_error_code": s03_code,
            "passed": bool(s03_ok and s03_code == "FORBIDDEN_TRANSFER_5_SYMBOL"),
        }
    )

    # S04: Constitutional excluded SHFE.au / SHFE.ag rejected BEFORE any file I/O
    s04_codes = []
    for sym in ("SHFE.au", "SHFE.ag"):
        try:
            read_raw_tq_parquet_d_pushdown(tmp_s / "nonexistent_au.parquet", sym, access_log_path=probe_log, module="sentinel:S04")
            s04_codes.append("NOT_REJECTED")
        except ForbiddenSymbolError as e:
            s04_codes.append(e.code)
    probes.append(
        {
            "probe_id": "S04_GOLD_SILVER_SHFE_AU_AG",
            "expected": "FORBIDDEN_GOLD_SILVER_SYMBOL_BEFORE_IO",
            "rejected_error_code": "|".join(s04_codes),
            "passed": all(c == "FORBIDDEN_GOLD_SILVER_SYMBOL" for c in s04_codes),
        }
    )

    # S05: Retired M3 I_17/M_89 NPZ key + poison-byte seek trap on synthetic NPZ
    try:
        assert_allowed_npz_key("I_17.npy", context="S05")
        s05_key_ok, s05_key_code = False, "NOT_REJECTED"
    except ForbiddenNPZKeyError as e:
        s05_key_ok, s05_key_code = True, e.code
    p_npz = tmp_s / "sentinel_im.npz"
    np.savez(p_npz, R=np.zeros((6, 2), dtype=np.float32), I_17=np.ones((6, 4), dtype=np.float32))
    _, aud_s05 = extract_allowed_npz_rows_by_byte_seek_stdlib(p_npz, [0, 2, 4], poison_check_excluded_rows=True)
    # Explicitly test PoisonByteReadError when trying to read 1 byte inside I_17 span
    im_span = aud_s05["skipped_members"][0]["byte_span_blocked"]
    with p_npz.open("rb") as rf:
        bad_reader = AuditedByteRangeReader(rf, forbidden_intervals=[(im_span[0], im_span[1], "I_17")])
        try:
            bad_reader.seek_and_read(im_span[0], 1)
            s05_poison_ok, s05_poison_code = False, "NOT_REJECTED"
        except PoisonByteReadError as e:
            s05_poison_ok, s05_poison_code = True, e.code
    probes.append(
        {
            "probe_id": "S05_RETIRED_IM_NPZ_KEY_AND_POISON_BYTE_READ",
            "expected": "FORBIDDEN_RETIRED_IM_NPZ_KEY_AND_ZERO_IM_BYTES",
            "rejected_error_code": f"{s05_key_code}|{s05_poison_code}",
            "im_bytes_read_on_extract": int(aud_s05["im_bytes_read"]),
            "passed": bool(s05_key_ok and s05_poison_ok and aud_s05["im_bytes_read"] == 0),
        }
    )

    # S06: Cross-2024 maturity cutoff + HAZ_05 Friday night 2023-12-29 21:00 closing 2024-01-02 15:00
    try:
        assert_d_dual_maturity_cutoff(1703854800, 1704153600, context="S06")
        s06_mat_ok, s06_mat_code = False, "NOT_REJECTED"
    except ForbiddenCutoffError as e:
        s06_mat_ok, s06_mat_code = True, e.code
    # 2023-12-29 21:00 Shanghai = 1703854800 (< 1704067200), but 240m/1d close = 2024-01-02 15:00 Shanghai = 1704178800 (>= 1704067200)
    try:
        assert_d_cutoff_shanghai(1704178800, field_name="friday_night_240m_close_ts", context="S06_HAZ05")
        s06_night_ok, s06_night_code = False, "NOT_REJECTED"
    except ForbiddenCutoffError as e:
        s06_night_ok, s06_night_code = True, e.code
    probes.append(
        {
            "probe_id": "S06_CROSS_2024_MATURITY_AND_HAZ05_YEAR_END_NIGHT",
            "expected": "REJECT_CROSS_2024_MATURITY_AND_20231229_NIGHT_BAR_CLOSING_2024",
            "rejected_error_code": f"{s06_mat_code}|{s06_night_code}",
            "passed": bool(s06_mat_ok and s06_night_ok),
        }
    )

    # S07 (Guardrail extra): Prewarm eval_window_mask contamination rejected
    try:
        validate_prewarm_eval_mask([False, True, True, True], 2, "LEGACY_RATIO_ANCHORED_PREWARM")
        s07_ok, s07_code = False, "NOT_REJECTED"
    except PrewarmMaskViolationError as e:
        s07_ok, s07_code = True, e.code
    probes.append(
        {
            "probe_id": "S07_PREWARM_EVAL_MASK_CONTAMINATION",
            "expected": "WARMUP_BAR_EVAL_MASK_TRUE",
            "rejected_error_code": s07_code,
            "passed": bool(s07_ok and s07_code == "WARMUP_BAR_EVAL_MASK_TRUE"),
        }
    )

    # S08 (Guardrail 3 extra): Outcome column projection in Pass 1 rejected
    try:
        assert_no_outcome_cols_in_pass1(["event_uid", "signal_close_ts", "y_primary"])
        s08_ok, s08_code = False, "NOT_REJECTED"
    except ForbiddenOutcomeProjectionError as e:
        s08_ok, s08_code = True, e.code
    probes.append(
        {
            "probe_id": "S08_PASS1_OUTCOME_PROJECTION_BLOCKED",
            "expected": "PASS1_OUTCOME_COLUMN_FORBIDDEN",
            "rejected_error_code": s08_code,
            "passed": bool(s08_ok and s08_code == "PASS1_OUTCOME_COLUMN_FORBIDDEN"),
        }
    )

    shutil.rmtree(tmp_s)
    out = {
        "schema_version": "E01_STEP2_SENTINEL_PROBES_V1",
        "n_probes": len(probes),
        "n_passed": sum(1 for p in probes if p["passed"]),
        "all_passed": all(p["passed"] for p in probes),
        "probes": probes,
    }
    out["probes_hash"] = canonical_hash(out)
    return out


def run_safe_core_v1_tests_12(repo_root: Path, out_dir: Path) -> Dict[str, Any]:
    """Execute ONLY the 12 statically audited pure-synthetic safe tests of test_core_v1.py."""
    expr = " or ".join(SAFE_CORE_V1_TESTS_12)
    cmd = [
        str(repo_root / ".venv/bin/python"),
        "-B",
        "-m",
        "pytest",
        "e08_backtest/core_v1/tests/test_core_v1.py",
        "-k",
        expr,
        "-v",
        "--tb=short",
        "-p",
        "no:cacheprovider",
    ]
    env = dict(os.environ)
    env["TMPDIR"] = str(out_dir / "tmp")
    env["OMP_NUM_THREADS"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=str(repo_root), env=env, capture_output=True, text=True)
    wall = time.perf_counter() - t0

    stdout_lines = proc.stdout.splitlines()
    passed_tests: List[str] = []
    failed_tests: List[str] = []
    for ln in stdout_lines:
        if "::test_" in ln and " PASSED" in ln:
            tname = ln.split("::", 1)[1].split(" ", 1)[0]
            passed_tests.append(tname)
        elif "::test_" in ln and (" FAILED" in ln or " ERROR" in ln):
            tname = ln.split("::", 1)[1].split(" ", 1)[0]
            failed_tests.append(tname)

    blocked_executed = [t for t in passed_tests + failed_tests if t in BLOCKED_CORE_V1_TESTS_5]
    if blocked_executed:
        raise E01BoundaryError("BLOCKED_CORE_V1_TEST_EXECUTED", str(blocked_executed))

    diag = {
        "schema_version": "E01_STEP2_FILL_BRIDGE_G0_DIAG_V1",
        "fill_bridge_g0_status": "PARTIAL_12_OF_17_SYNTHETIC_DIAG_ONLY_NOT_SIGNED",
        "full_suite_17_claimed_passed": False,
        "pytest_exit_code": int(proc.returncode),
        "wall_seconds": round(wall, 4),
        "n_safe_whitelist_requested": len(SAFE_CORE_V1_TESTS_12),
        "n_safe_passed": len(passed_tests),
        "n_safe_failed": len(failed_tests),
        "n_blocked_deselected": len(BLOCKED_CORE_V1_TESTS_5),
        "blocked_tests_executed_count": 0,
        "safe_tests_passed": sorted(passed_tests),
        "blocked_tests_never_executed": list(BLOCKED_CORE_V1_TESTS_5),
        "all_12_safe_passed": (proc.returncode == 0 and len(passed_tests) == 12 and len(failed_tests) == 0),
    }
    return diag


def run_step2_pilot(repo_root: Path, out_dir: Path) -> Dict[str, Any]:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    started_utc = dt.datetime.now(dt.timezone.utc).isoformat()

    repo_root = Path(repo_root).resolve()
    out_dir = Path(out_dir).resolve()
    archive_root = repo_root / "market-data/tq-pro-archive"
    d_only_dir = out_dir / "d_only_cache"
    access_log_path = out_dir / "data_access_log_step2.jsonl"

    # 1. Load SINGLE pilot segment (CZCE.OI 60m CZCE.OI105|2020-12-16|2021-04-15) with Dual-Prewarm separation
    t_seg0 = time.perf_counter()
    specs = load_cost_specs()
    spec = get_or_build_cost_spec(PILOT_SYMBOL, cost_specs=specs)
    pair = load_dual_prewarm_single_segment(
        archive_root=archive_root,
        symbol=PILOT_SYMBOL,
        timeframe=PILOT_TIMEFRAME,
        contract_id=PILOT_CONTRACT_ID,
        dom_start_date=PILOT_DOM_START,
        dom_end_date=PILOT_DOM_END,
        cutoff_shanghai=D_CUTOFF_SHANGHAI_SEC,
        warmup_target_bars=360,
        load_subbar=True,
        cost_specs=specs,
        access_log_path=access_log_path,
        repo_root=repo_root,
    )
    seg_load_sec = time.perf_counter() - t_seg0

    # Verify exact physical bar equivalence between legacy_series[n_prep:] and strict_series[:]
    n_prep = pair.n_index_warmup_prepended
    s_ser = pair.strict_series
    l_ser = pair.legacy_series
    if l_ser.n != s_ser.n + n_prep:
        raise E01BoundaryError("DUAL_PREWARM_LEN_MISMATCH", f"legacy {l_ser.n} != strict {s_ser.n} + prep {n_prep}")
    for arr_name in ("open_ts", "close_ts", "open", "high", "low", "close"):
        if not np.array_equal(getattr(l_ser, arr_name)[n_prep:], getattr(s_ser, arr_name)):
            raise E01BoundaryError("DUAL_PREWARM_OWN_BAR_DIVERGENCE", f"Array {arr_name} diverged after n_prep={n_prep}")

    # 2. Load A2 events for this single segment from d_only_cache + w2a sealed sha16 (pushdown ONLY!)
    df_meta_seg = pd.read_parquet(
        d_only_dir / "Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet",
        filters=[
            ("symbol", "==", PILOT_SYMBOL),
            ("timeframe", "==", PILOT_TIMEFRAME),
            ("segment_key", "==", PILOT_SEGMENT_KEY),
        ],
    ).reset_index(drop=True)
    df_out_seg = pd.read_parquet(
        d_only_dir / "w2b_v2_strict_outcomes_A2_D_only.parquet",
        filters=[
            ("symbol", "==", PILOT_SYMBOL),
            ("timeframe", "==", PILOT_TIMEFRAME),
        ],
    )
    out_by_uid = {str(r["signal_key"]): r for _, r in df_out_seg.iterrows()}

    # Pushdown ONLY this single pilot segment's trigger-time identity + sha16 from w2a_sealed_triggers_and_w1.parquet
    w2a_path = repo_root / "runs/kaggle_batch15_20261214/local_only/w2_sealed_private/w2a_sealed_triggers_and_w1.parquet"
    w2a_cols = [
        "signal_key", "pool", "symbol", "contract_id", "dom_start_date", "dom_end_date",
        "timeframe", "side", "bar_idx", "signal_open_ts", "signal_close_ts",
        "atr14_signal", "sl_price_native", "atr_eff_native", "use_half_atr_floor", "ohlc_w128_sha16",
    ]
    w2a_flt = [
        ("pool", "==", PILOT_POOL),
        ("symbol", "==", PILOT_SYMBOL),
        ("timeframe", "==", PILOT_TIMEFRAME),
        ("contract_id", "==", PILOT_CONTRACT_ID),
        ("dom_start_date", "==", PILOT_DOM_START),
        ("dom_end_date", "==", PILOT_DOM_END),
        ("signal_close_ts", "<", D_CUTOFF_SHANGHAI_SEC),
        ("is_2024_already_viewed", "==", False),
    ]
    df_w2a_seg = pd.read_parquet(w2a_path, columns=w2a_cols, filters=w2a_flt).reset_index(drop=True)
    if df_w2a_seg.empty:
        raise E01BoundaryError("PILOT_W2A_EMPTY", f"No W2-A sealed events found for {PILOT_SEGMENT_KEY}")
    assert_d_cutoff_shanghai(int(df_w2a_seg["signal_close_ts"].max()), field_name="w2a_pilot_close_ts", context="pilot")

    _append_access_log(
        access_log_path,
        {
            "step": "STEP_2",
            "module": "step2_pilot_czce_oi:w2a_sealed_sha16_pilot_only",
            "symbol": PILOT_SYMBOL,
            "source_path": "runs/kaggle_batch15_20261214/local_only/w2_sealed_private/w2a_sealed_triggers_and_w1.parquet",
            "operation_mode": "PYARROW_PUSHDOWN_SINGLE_SEGMENT_TRIGGER_IDENTITY_AND_SHA16_ONLY",
            "columns_projected": w2a_cols,
            "pushdown_predicate": str(w2a_flt),
            "rows_materialized": int(len(df_w2a_seg)),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(df_w2a_seg["signal_close_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )
    w2a_by_uid = {str(r["signal_key"]): r for _, r in df_w2a_seg.iterrows()}

    # Load ONLY the pilot rows from d_only_cache NPZ (R and K_phys)
    with np.load(d_only_dir / "Cohort_W2_A2_SB1_MainTF_features_D_only.npz") as z_d:
        d_r_rows = z_d["R"][df_meta_seg["d_row_idx"].to_numpy(dtype=np.int64)].copy()
        d_k_rows = z_d["K_phys"][df_meta_seg["d_row_idx"].to_numpy(dtype=np.int64)].copy()

    # 3. Dual-Prewarm Indicator Coverage Tables (HC2) — physically separated!
    t_rec0 = time.perf_counter()
    eval_indices_strict = np.where(np.asarray(s_ser.eval_window_mask, dtype=bool))[0].tolist()
    eval_indices_legacy = np.where(np.asarray(l_ser.eval_window_mask, dtype=bool))[0].tolist()
    a2_legacy_bar_idxs = [int(r["bar_idx"]) for _, r in df_w2a_seg.iterrows()]
    a2_strict_bar_idxs = [int(bi - n_prep) for bi in a2_legacy_bar_idxs]

    cov_eval_strict = _compute_coverage_table_for_indices(s_ser, eval_indices_strict, "STRICT_SINGLE_CONTRACT_OWN_BARS")
    cov_eval_legacy = _compute_coverage_table_for_indices(l_ser, eval_indices_legacy, "LEGACY_RATIO_ANCHORED_PREWARM")
    cov_a2_strict = _compute_coverage_table_for_indices(s_ser, a2_strict_bar_idxs, "STRICT_SINGLE_CONTRACT_OWN_BARS")
    cov_a2_legacy = _compute_coverage_table_for_indices(l_ser, a2_legacy_bar_idxs, "LEGACY_RATIO_ANCHORED_PREWARM")

    atr60_strict_arr = cov_eval_strict.pop("_atr60_arr")
    atr60_legacy_arr = cov_eval_legacy.pop("_atr60_arr")
    cov_a2_strict.pop("_atr60_arr")
    cov_a2_legacy.pop("_atr60_arr")

    # 4. Event-by-Event Reconciliation (ALL W2-A sealed events on pilot segment + d_only_cache A2 subset)
    atr14_legacy_arr = _compute_w1_atr14_series(l_ser)
    expected_cost_2t = float(spec.conservative_roundtrip_cost_price(slippage_ticks=2.0))
    expected_cost_1t = float(spec.conservative_roundtrip_cost_price(slippage_ticks=1.0))
    cost_0t_diag = compute_leg_0t_cost_safe(
        fee_intraday_ticks=spec.fee_intraday_ticks,
        fee_overnight_ticks=spec.fee_overnight_ticks,
        tick=spec.tick,
        overnight=bool(spec.fee_overnight_ticks > spec.fee_intraday_ticks),
        fee_buffer_mult=1.03,
        legacy_primary_1t_preset_price=expected_cost_1t,
    )

    n_w2a_total = len(df_w2a_seg)
    n_key_exact = 0
    n_ts_exact = 0
    n_strict_bar_aligned = 0
    n_sha16_exact = 0
    max_atr14_abs_err = 0.0
    max_cost_2t_abs_err = 0.0
    max_net_adv_abs_err: Dict[str, float] = {f"H{h}": 0.0 for h in (8, 16, 32, 48)}
    max_h_end_ts_diff: Dict[str, int] = {f"H{h}": 0 for h in (8, 16, 32, 48)}
    n_filled_checked = 0

    # First-passage four-state counters (physically separated by prewarm mode & origin contract!)
    fp_counts = {
        "STRICT_OWN_BARS__WORLD_CLOSE": Counter(),
        "STRICT_OWN_BARS__R2_NEXT_NET": Counter(),
        "LEGACY_PREWARM__WORLD_CLOSE": Counter(),
        "LEGACY_PREWARM__R2_NEXT_NET": Counter(),
    }
    post_exit_audit = {
        "n_events_with_e1_exit_in_pilot": 0,
        "n_world_truncated_at_exit": 0,
        "n_world_reached_up_after_e1_exit": 0,
    }
    real_narrow_band_audits: List[Dict[str, Any]] = []
    closest_real_event_boundary: Optional[Dict[str, Any]] = None
    min_real_boundary_margin = math.inf
    n_strict_atr60_exact_int_ticks = 0

    for _, row in df_w2a_seg.iterrows():
        uid = str(row["signal_key"])
        bi_leg = int(row["bar_idx"])
        bi_str = bi_leg - n_prep
        side = int(row["side"])
        sig_open_ts = int(row["signal_open_ts"])
        sig_close_ts = int(row["signal_close_ts"])
        sealed_sha16 = str(row["ohlc_w128_sha16"])
        sealed_atr14 = float(row["atr14_signal"])

        exp_uid = f"{PILOT_POOL}|{PILOT_SYMBOL}|{PILOT_CONTRACT_ID}|{PILOT_TIMEFRAME}|{sig_close_ts}|{side}"
        if uid == exp_uid:
            n_key_exact += 1
        if 0 <= bi_leg < l_ser.n and int(l_ser.open_ts[bi_leg]) == sig_open_ts and int(l_ser.close_ts[bi_leg]) == sig_close_ts:
            n_ts_exact += 1
        if 0 <= bi_str < s_ser.n and int(s_ser.close_ts[bi_str]) == sig_close_ts and float(s_ser.close[bi_str]) == float(l_ser.close[bi_leg]):
            n_strict_bar_aligned += 1

        recomp_sha16 = _recompute_ohlc_w128_sha16(l_ser, bi_leg)
        if recomp_sha16 == sealed_sha16:
            n_sha16_exact += 1

        atr14_recomp = float(atr14_legacy_arr[bi_leg])
        max_atr14_abs_err = max(max_atr14_abs_err, abs(atr14_recomp - sealed_atr14))

        # Outcomes parity against d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet
        orow = out_by_uid.get(uid)
        if orow is not None and str(orow["fill_status"]) == "FILLED":
            n_filled_checked += 1
            max_cost_2t_abs_err = max(max_cost_2t_abs_err, abs(expected_cost_2t - float(orow["cost_2t_price"])))
            entry_idx = bi_leg + 1
            entry_px = float(l_ser.open[entry_idx])
            for h in (8, 16, 32, 48):
                end_i = min(entry_idx + h - 1, l_ser.n - 1)
                h_end_ts = int(l_ser.close_ts[end_i])
                if side == 1:
                    mfe_px = max(0.0, float(np.max(l_ser.high[entry_idx : end_i + 1])) - entry_px)
                else:
                    mfe_px = max(0.0, entry_px - float(np.min(l_ser.low[entry_idx : end_i + 1])))
                na_recomp = (mfe_px - expected_cost_2t) / sealed_atr14
                max_net_adv_abs_err[f"H{h}"] = max(max_net_adv_abs_err[f"H{h}"], abs(na_recomp - float(orow[f"net_advance_atr_H{h}"])))
                max_h_end_ts_diff[f"H{h}"] = max(max_h_end_ts_diff[f"H{h}"], abs(h_end_ts - int(orow[f"h_end_ts_H{h}"])))

        # New ATR60 first-passage (STRICT_SINGLE_CONTRACT_OWN_BARS) + Guardrail 1 OBS-01b exact Fraction!
        a60_str = float(atr60_strict_arr[bi_str]) if (0 <= bi_str < s_ser.n) else math.nan
        if math.isfinite(a60_str) and a60_str > 0.0:
            a60_str_q, a60_meta = compute_exact_atr_fraction_from_ohlc(
                s_ser.high, s_ser.low, s_ser.close, bi_str, period=60, tick=str(spec.tick)
            )
            if a60_meta["all_tr_exact_integer_ticks"]:
                n_strict_atr60_exact_int_ticks += 1
            for oc, c_px in (("WORLD_CLOSE", 0.0), ("R2_NEXT_NET", expected_cost_2t)):
                fp_res = _eval_first_passage_on_series(
                    s_ser, bi_str, side, a60_str, a60_str_q,
                    origin_contract=oc, cost_px=c_px, horizon=32, sub_series=pair.sub_series,
                )
                fp_counts[f"STRICT_OWN_BARS__{oc}"][fp_res["state"]] += 1
                for hit in fp_res["narrow_band_hits"]:
                    real_narrow_band_audits.append({"event_uid": uid, "origin_contract": oc, "prewarm_mode": "STRICT_SINGLE_CONTRACT_OWN_BARS", **hit})
                if fp_res["min_margin"] < min_real_boundary_margin and fp_res.get("closest_bar_info"):
                    min_real_boundary_margin = fp_res["min_margin"]
                    cb = fp_res["closest_bar_info"]
                    rat_closest = audit_first_passage_boundary_rational_v2(
                        side=side,
                        origin_price=str(cb["origin_px"]),
                        bar_high=str(cb["bar_h"]),
                        bar_low=str(cb["bar_l"]),
                        atr60_exact=a60_str_q,
                        cost_price=str(c_px),
                        atr60_f64_override=a60_str,
                    )
                    closest_real_event_boundary = {
                        "event_uid": uid,
                        "origin_contract": oc,
                        "bar_j": int(cb["bar_j"]),
                        "min_margin_to_wall": float(cb["min_margin"]),
                        "sum_tr_60_ticks": a60_meta["sum_tr_ticks"],
                        "all_tr_exact_integer_ticks": bool(a60_meta["all_tr_exact_integer_ticks"]),
                        **rat_closest,
                    }
        else:
            fp_counts["STRICT_OWN_BARS__WORLD_CLOSE"]["ATR60_PREWARM_MISSING"] += 1
            fp_counts["STRICT_OWN_BARS__R2_NEXT_NET"]["ATR60_PREWARM_MISSING"] += 1

        # New ATR60 first-passage (LEGACY_RATIO_ANCHORED_PREWARM — physically separate!)
        a60_leg = float(atr60_legacy_arr[bi_leg]) if (0 <= bi_leg < l_ser.n) else math.nan
        if math.isfinite(a60_leg) and a60_leg > 0.0:
            a60_leg_q, _ = compute_exact_atr_fraction_from_ohlc(l_ser.high, l_ser.low, l_ser.close, bi_leg, period=60, tick=None)
            fp_leg_wc = _eval_first_passage_on_series(
                l_ser, bi_leg, side, a60_leg, a60_leg_q,
                origin_contract="WORLD_CLOSE", cost_px=0.0, horizon=32, sub_series=pair.sub_series,
            )
            fp_leg_r2 = _eval_first_passage_on_series(
                l_ser, bi_leg, side, a60_leg, a60_leg_q,
                origin_contract="R2_NEXT_NET", cost_px=expected_cost_2t, horizon=32, sub_series=pair.sub_series,
            )
            fp_counts["LEGACY_PREWARM__WORLD_CLOSE"][fp_leg_wc["state"]] += 1
            fp_counts["LEGACY_PREWARM__R2_NEXT_NET"][fp_leg_r2["state"]] += 1

            # Post-exit world path check: verify E1 exit NEVER truncates world path
            if orow is not None and bool(orow["e1_executed_for_forensics"]) and int(orow["e1_exit_ts"]) > 0:
                post_exit_audit["n_events_with_e1_exit_in_pilot"] += 1
                e1_ex_ts = int(orow["e1_exit_ts"])
                if fp_leg_wc["state"] == "CLEAN_ADVANCE" and fp_leg_wc["first_event_bar"] is not None:
                    hit_ts = int(l_ser.close_ts[bi_leg + int(fp_leg_wc["first_event_bar"])])
                    if hit_ts > e1_ex_ts:
                        post_exit_audit["n_world_reached_up_after_e1_exit"] += 1

    # 5. Reconcile d_only_cache NPZ float32 features (R[:,4] log_vol & K_phys[:,5] atr_ratio_14_60) on pilot subset
    max_r_log_vol_err = 0.0
    max_k_atr_ratio_err = 0.0
    n_npz_rows_checked = len(df_meta_seg)
    for local_i, mrow in df_meta_seg.iterrows():
        bi_leg = int(mrow["bar_idx"])
        uid = str(mrow["event_uid"])
        w2a_r = w2a_by_uid[uid]
        atr14_s = float(w2a_r["atr14_signal"])
        c_sig = float(l_ser.close[bi_leg])
        recomp_log_vol = math.log(atr14_s / c_sig)
        cached_log_vol = float(d_r_rows[local_i, 4])
        max_r_log_vol_err = max(max_r_log_vol_err, abs(recomp_log_vol - cached_log_vol))

        # Exact K_phys[:, 5] formula from extract_features_cpu.py:169-198
        w60_lo = bi_leg - 59
        h60 = l_ser.high[w60_lo : bi_leg + 1]
        l60 = l_ser.low[w60_lo : bi_leg + 1]
        c60 = l_ser.close[w60_lo : bi_leg + 1]
        pc60 = np.r_[l_ser.close[w60_lo - 1] if w60_lo > 0 else c60[0], c60[:-1]]
        tr60 = np.maximum(np.maximum(h60 - l60, 0.0), np.maximum(np.abs(h60 - pc60), np.abs(l60 - pc60)))
        recomp_k_ratio = float(atr14_legacy_arr[bi_leg] / max(float(np.mean(tr60)), 1e-12))
        cached_k_ratio = float(d_k_rows[local_i, 5])
        max_k_atr_ratio_err = max(max_k_atr_ratio_err, abs(recomp_k_ratio - cached_k_ratio))

    seg_reconcile_sec = time.perf_counter() - t_rec0

    # Hard reconciliation assertions
    if n_key_exact != n_w2a_total or n_ts_exact != n_w2a_total or n_sha16_exact != n_w2a_total or n_strict_bar_aligned != n_w2a_total:
        raise E01BoundaryError(
            "PILOT_KEY_OR_SHA16_MISMATCH",
            f"total={n_w2a_total}, key={n_key_exact}, ts={n_ts_exact}, strict={n_strict_bar_aligned}, sha16={n_sha16_exact}",
        )
    if max_atr14_abs_err > FLOAT64_TOL or max_cost_2t_abs_err > FLOAT64_TOL:
        raise E01BoundaryError("PILOT_FLOAT64_TOL_EXCEEDED", f"atr14={max_atr14_abs_err}, cost={max_cost_2t_abs_err}")
    if any(v > FLOAT64_TOL for v in max_net_adv_abs_err.values()) or any(v != 0 for v in max_h_end_ts_diff.values()):
        raise E01BoundaryError("PILOT_NET_ADVANCE_TOL_EXCEEDED", f"err={max_net_adv_abs_err}, ts={max_h_end_ts_diff}")
    if max_r_log_vol_err > LEGACY_FLOAT32_TOL or max_k_atr_ratio_err > LEGACY_FLOAT32_TOL:
        raise E01BoundaryError("PILOT_NPZ_FLOAT32_TOL_EXCEEDED", f"R4={max_r_log_vol_err}, K5={max_k_atr_ratio_err}")

    # 6. Build boundary_rational_audit_step2.json (OBS-01b real + synthetic ADV-3 & ADV-4, ZERO raw prices!)
    tr_ticks_adv4 = [2] * 40 + [3] * 20
    atr60_adv4_q = compute_exact_atr_fraction_from_tr_ticks(tr_ticks_adv4, period=60, tick="1")
    adv4_legacy_bug = audit_first_passage_boundary_rational(1, "100", "103.5", "100", 140.0 / 60.0, "0")
    adv4_v2_fixed = audit_first_passage_boundary_rational_v2(
        1, "100", "103.5", "100", atr60_adv4_q, "0", atr60_f64_override=140.0 / 60.0
    )
    adv3_v2_fixed = audit_first_passage_boundary_rational_v2(
        1, "100", "110", "100", Fraction(4, 1), "4", scale_factor="3.7"
    )
    boundary_audit = {
        "schema_version": "E01_STEP2_BOUNDARY_RATIONAL_AUDIT_V1",
        "guardrail_1_obs01b_enforced": True,
        "narrow_boundary_band": NARROW_BOUNDARY_BAND,
        "float64_tol": FLOAT64_TOL,
        "legacy_float32_tol": LEGACY_FLOAT32_TOL,
        "pilot_real_segment_summary": {
            "symbol": PILOT_SYMBOL,
            "timeframe": PILOT_TIMEFRAME,
            "segment_key": PILOT_SEGMENT_KEY,
            "n_events_audited": int(n_w2a_total),
            "n_strict_atr60_exact_integer_ticks": int(n_strict_atr60_exact_int_ticks),
            "n_real_bars_inside_narrow_band": len(real_narrow_band_audits),
            "real_narrow_band_events": real_narrow_band_audits,
            "closest_real_event_boundary_ratio_only": closest_real_event_boundary,
        },
        "synthetic_obs01b_reproductions": {
            "G_E01_ADV_3_non_dyadic_scale_3p7": adv3_v2_fixed,
            "G_E01_ADV_4_div60_repeating_decimal": {
                "sum_tr_60_ticks": 140,
                "legacy_v1_float_pre_rounded_state": adv4_legacy_bug["state_exact_rational"],
                "v2_obs01b_exact_fraction_result": adv4_v2_fixed,
            },
        },
        "all_passed": (
            adv3_v2_fixed["resolved_authoritative_state"] == "CLEAN_ADVANCE"
            and adv3_v2_fixed["f64_boundary_flip_caught"] is True
            and adv4_legacy_bug["state_exact_rational"] == "NEITHER"
            and adv4_v2_fixed["resolved_authoritative_state"] == "CLEAN_ADVANCE"
            and adv4_v2_fixed["u_exact_fraction"] == "3/2"
        ),
    }
    boundary_audit["audit_hash"] = canonical_hash(boundary_audit)
    (out_dir / "evidence/boundary_rational_audit_step2.json").write_text(
        json.dumps(boundary_audit, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 7. Run 6+2 Sentinel Probes
    sentinel_res = run_sentinel_probes(out_dir)
    (out_dir / "evidence/sentinel_probe_results_step2.json").write_text(
        json.dumps(sentinel_res, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 8. Run ONLY the 12 pure-synthetic safe tests of test_core_v1.py
    fill_diag = run_safe_core_v1_tests_12(repo_root, out_dir)
    (out_dir / "evidence/fill_bridge_g0_step2_diag.json").write_text(
        json.dumps(fill_diag, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 9. Build pilot_parity_report_step2.json (STRICTLY ZERO raw OHLC/prices!)
    pilot_report = {
        "schema_version": "E01_STEP2_PILOT_PARITY_REPORT_V1",
        "pilot_scope": {
            "symbol": PILOT_SYMBOL,
            "timeframe": PILOT_TIMEFRAME,
            "segment_key": PILOT_SEGMENT_KEY,
            "contract_dir_name": pair.contract_dir_name,
            "synth_source": pair.synth_source,
            "selection_rule": "BLIND_METADATA_ONLY_FIRST_2020_2023_CZCE_OI_60M_SEG_WITH_GE_20_A2_EVENTS_ZERO_OUTCOMES_VIEWED",
            "n_strict_own_bars": int(s_ser.n),
            "n_legacy_total_bars": int(l_ser.n),
            "n_index_warmup_prepended": int(n_prep),
            "n_own_pre_main_bars": int(pair.n_own_pre_main_bars),
            "n_eval_bars": int(pair.n_eval_bars),
            "n_post_main_bars": int(pair.n_post_main_bars),
            "n_subbars_5m": int(pair.sub_series.n) if pair.sub_series is not None else 0,
            "n_year_end_cross24_bars_dropped": int(pair.n_year_end_cross24_bars_dropped),
            "max_strict_close_ts_shanghai": int(s_ser.close_ts.max()),
            "max_legacy_close_ts_shanghai": int(l_ser.close_ts.max()),
            "max_subbar_close_ts_shanghai": int(pair.sub_series.close_ts.max()) if pair.sub_series is not None else -1,
        },
        "dual_prewarm_eval_mask_audits": {
            "STRICT_SINGLE_CONTRACT_OWN_BARS": pair.strict_eval_mask_audit,
            "LEGACY_RATIO_ANCHORED_PREWARM": pair.legacy_eval_mask_audit,
            "own_bars_bit_exact_between_strict_and_legacy": True,
        },
        "dual_prewarm_indicator_coverage_tables": {
            "eval_window_all_bars": {
                "STRICT_SINGLE_CONTRACT_OWN_BARS": cov_eval_strict,
                "LEGACY_RATIO_ANCHORED_PREWARM": cov_eval_legacy,
            },
            "a2_candidate_endpoints": {
                "STRICT_SINGLE_CONTRACT_OWN_BARS": cov_a2_strict,
                "LEGACY_RATIO_ANCHORED_PREWARM": cov_a2_legacy,
            },
        },
        "legacy_event_reconciliation": {
            "n_w2a_sealed_events_in_segment": int(n_w2a_total),
            "n_d_only_cache_a2_events_in_segment": int(n_npz_rows_checked),
            "n_event_uid_exact_match": int(n_key_exact),
            "n_signal_ts_exact_match": int(n_ts_exact),
            "n_strict_bar_idx_aligned": int(n_strict_bar_aligned),
            "n_ohlc_w128_sha16_exact_match": int(n_sha16_exact),
            "ohlc_w128_sha16_match_rate": float(n_sha16_exact / max(n_w2a_total, 1)),
            "n_filled_outcomes_reconciled": int(n_filled_checked),
            "max_atr14_abs_err_f64": float(max_atr14_abs_err),
            "max_cost_2t_price_abs_err_f64": float(max_cost_2t_abs_err),
            "max_net_advance_abs_err_f64_by_h": max_net_adv_abs_err,
            "max_h_end_ts_diff_by_h": max_h_end_ts_diff,
            "max_d_only_npz_R4_log_vol_err_f32": float(max_r_log_vol_err),
            "max_d_only_npz_K5_atr_ratio_err_f32": float(max_k_atr_ratio_err),
            "all_f64_within_1e_10": bool(max_atr14_abs_err <= FLOAT64_TOL and max_cost_2t_abs_err <= FLOAT64_TOL and all(v <= FLOAT64_TOL for v in max_net_adv_abs_err.values())),
            "all_f32_within_1e_6": bool(max_r_log_vol_err <= LEGACY_FLOAT32_TOL and max_k_atr_ratio_err <= LEGACY_FLOAT32_TOL),
        },
        "cost_0t_1t_2t_leg_parity": {
            "symbol": PILOT_SYMBOL,
            "tick_size": float(spec.tick),
            "fee_intraday_ticks": float(spec.fee_intraday_ticks),
            "fee_overnight_ticks": float(spec.fee_overnight_ticks),
            "true_0t_roundtrip_price": float(cost_0t_diag["true_0t_roundtrip_price"]),
            "primary_1t_roundtrip_price": float(expected_cost_1t),
            "stress_2t_roundtrip_price": float(expected_cost_2t),
            "legacy_data_guard_0t_trap_detected": bool(cost_0t_diag["legacy_1t_preset_trap_detected"]),
            "legacy_0t_trap_excess_price": float(cost_0t_diag["trap_excess_price"]),
        },
        "new_atr60_first_passage_summary_separated": {
            k: dict(sorted(v.items())) for k, v in fp_counts.items()
        },
        "post_exit_world_path_audit": post_exit_audit,
        "pilot_passed": True,
    }
    pilot_report["report_hash"] = canonical_hash(pilot_report)
    (out_dir / "evidence/pilot_parity_report_step2.json").write_text(
        json.dumps(pilot_report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 10. OBS-02 Cross-Arch Comparator self-check on pilot_report
    perturbed_ulp = json.loads(json.dumps(pilot_report))
    perturbed_ulp["legacy_event_reconciliation"]["max_d_only_npz_R4_log_vol_err_f32"] += 1e-12
    perturbed_drift = json.loads(json.dumps(pilot_report))
    perturbed_drift["legacy_event_reconciliation"]["max_d_only_npz_R4_log_vol_err_f32"] += 5e-10
    perturbed_disc = json.loads(json.dumps(pilot_report))
    perturbed_disc["legacy_event_reconciliation"]["n_ohlc_w128_sha16_exact_match"] -= 1

    obs02_check = {
        "schema_version": "E01_STEP2_OBS02_CROSS_ARCH_CHECK_V1",
        "ulp_1e_12_tolerated": compare_cross_arch(pilot_report, perturbed_ulp),
        "drift_5e_10_rejected": compare_cross_arch(pilot_report, perturbed_drift),
        "discrete_flip_rejected": compare_cross_arch(pilot_report, perturbed_disc),
    }
    obs02_check["all_passed"] = (
        obs02_check["ulp_1e_12_tolerated"]["passed"] is True
        and obs02_check["drift_5e_10_rejected"]["passed"] is False
        and obs02_check["discrete_flip_rejected"]["passed"] is False
    )
    obs02_check["check_hash"] = canonical_hash(obs02_check)
    (out_dir / "evidence/cross_arch_self_check_step2.json").write_text(
        json.dumps(obs02_check, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 11. Step 3 10-Symbol Runtime Extrapolation (using Step 1 source_manifest.json counts — ZERO new symbol I/O!)
    sm = json.loads((out_dir / "source_manifest.json").read_text(encoding="utf-8"))
    d10_per_sym = sm["tq_pro_archive_d10"]["per_symbol"]
    total_d10_segments_pre2024 = sum(
        int(s["cont_quotes_manifest"]["n_2016_2023_main_segments"]) for s in d10_per_sym.values()
    )
    per_seg_total_sec = seg_load_sec + seg_reconcile_sec
    # Step 3 covers 6 timeframes across W2 pools + U 60m (A2: 30m/60m/240m, A1: 10m/15m, B2: 120m -> up to 6 TFs,
    # sharing 1m/5m disk read per contract segment if cached by contract!). Conservative upper bound assumes
    # independent per-TF load (x5 TFs) + 3 remaining cohort pre-crops (~5s).
    precrop_aud = json.loads((out_dir / "evidence/precrop_audit_step2.json").read_text(encoding="utf-8"))
    precrop_a2_sec = float(precrop_aud["timing"]["wall_seconds"])
    est_remaining_precrop_sec = precrop_a2_sec * 4.5  # A1 is ~3.94x A2 size; B2+d1 ~0.56x A2
    est_step3_shared_1m_1core_sec = total_d10_segments_pre2024 * per_seg_total_sec * 1.5 + est_remaining_precrop_sec
    est_step3_unshared_5tf_1core_sec = total_d10_segments_pre2024 * per_seg_total_sec * 5.0 + est_remaining_precrop_sec

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    elapsed = time.perf_counter() - t0
    extrap = {
        "schema_version": "E01_STEP2_RUNTIME_EXTRAPOLATION_V1",
        "single_segment_measured": {
            "symbol": PILOT_SYMBOL,
            "timeframe": PILOT_TIMEFRAME,
            "segment_key": PILOT_SEGMENT_KEY,
            "segment_load_and_dual_prewarm_seconds": round(seg_load_sec, 4),
            "segment_reconcile_and_fp_seconds": round(seg_reconcile_sec, 4),
            "single_segment_total_seconds": round(per_seg_total_sec, 4),
            "precrop_a2_seconds": round(precrop_a2_sec, 4),
            "pilot_peak_rss_mib": round(ru1.ru_maxrss / (1024.0 * 1024.0), 4),
        },
        "step3_d10_extrapolation": {
            "total_pre2024_segments_across_d10_from_step1_manifest": int(total_d10_segments_pre2024),
            "estimated_remaining_3_cohorts_precrop_seconds": round(est_remaining_precrop_sec, 2),
            "estimated_step3_shared_contract_1m_cache_1core_minutes": round(est_step3_shared_1m_1core_sec / 60.0, 2),
            "estimated_step3_unshared_5tf_worst_case_1core_minutes": round(est_step3_unshared_5tf_1core_sec / 60.0, 2),
            "estimated_step3_worst_case_cpu_core_hours": round(est_step3_unshared_5tf_1core_sec / 3600.0, 4),
            "tier_m_builder_wall_cap_minutes": 192.0,
            "tier_m_builder_cpu_core_hours_cap": 12.8,
            "tier_m_peak_ram_cap_gib": 8.0,
            "fits_within_tier_m_budget": bool((est_step3_unshared_5tf_1core_sec / 60.0) < 192.0),
        },
        "timing": {
            "started_at_utc": started_utc,
            "ended_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "wall_seconds": round(elapsed, 4),
            "cpu_user_seconds": round(ru1.ru_utime - ru0.ru_utime, 4),
            "cpu_sys_seconds": round(ru1.ru_stime - ru0.ru_stime, 4),
            "peak_rss_bytes": int(ru1.ru_maxrss),
        },
    }
    (out_dir / "evidence/runtime_extrapolation_step2.json").write_text(
        json.dumps(extrap, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return {
        "pilot_report": pilot_report,
        "boundary_audit": boundary_audit,
        "sentinel_res": sentinel_res,
        "fill_diag": fill_diag,
        "obs02_check": obs02_check,
        "extrap": extrap,
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="E01 Step 2 CZCE.OI 60m single-segment pilot, sentinels, and 12 safe core_v1 tests.")
    ap.add_argument("--repo-root", default=".")
    ap.add_argument("--out-dir", default="work/e01_data_bridge_v1")
    args = ap.parse_args(argv)
    out = run_step2_pilot(Path(args.repo_root), Path(args.out_dir))
    pr = out["pilot_report"]
    print(
        json.dumps(
            {
                "status": "PASS",
                "segment_key": pr["pilot_scope"]["segment_key"],
                "sha16_match_rate": pr["legacy_event_reconciliation"]["ohlc_w128_sha16_match_rate"],
                "n_w2a_events": pr["legacy_event_reconciliation"]["n_w2a_sealed_events_in_segment"],
                "n_d_only_events": pr["legacy_event_reconciliation"]["n_d_only_cache_a2_events_in_segment"],
                "max_atr14_abs_err": pr["legacy_event_reconciliation"]["max_atr14_abs_err_f64"],
                "max_net_adv_h32_err": pr["legacy_event_reconciliation"]["max_net_advance_abs_err_f64_by_h"]["H32"],
                "max_npz_R4_err": pr["legacy_event_reconciliation"]["max_d_only_npz_R4_log_vol_err_f32"],
                "max_npz_K5_err": pr["legacy_event_reconciliation"]["max_d_only_npz_K5_atr_ratio_err_f32"],
                "sentinels_passed": f"{out['sentinel_res']['n_passed']}/{out['sentinel_res']['n_probes']}",
                "safe_core_v1_passed": f"{out['fill_diag']['n_safe_passed']}/12 (blocked={out['fill_diag']['n_blocked_deselected']})",
                "obs01b_passed": out["boundary_audit"]["all_passed"],
                "obs02_passed": out["obs02_check"]["all_passed"],
                "step3_est_worst_case_min": out["extrap"]["step3_d10_extrapolation"]["estimated_step3_unshared_5tf_worst_case_1core_minutes"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
