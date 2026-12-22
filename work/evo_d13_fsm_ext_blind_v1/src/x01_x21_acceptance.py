#!/usr/bin/env python3
"""Deterministic X01-X16 engineering acceptance + X17-X21 lightweight hypothesis-decoupling acceptance.

Pure Python 3.9+ standard library only.
- X17-X21 strictly obey SYNTHETIC_PATH_MAX_BARS <= 100, total wallclock <= 60s, ZERO full-market recomputation,
  and ZERO model training. Uses analytical closed-form history fixtures for MA120-600 verification.
- Produces evidence/{registry_replay,hypothesis_decoupling,code_budget,x01_x21_acceptance,summary}.json.
"""

from __future__ import annotations

import itertools
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_CARD_ROOT = Path(__file__).resolve().parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import (
    CHANNELS_X21_3,
    DEDUCTION_HORIZONS_3,
    EXPECTED_BRANCH,
    EXPECTED_DECISION_BARS,
    EXPECTED_MAX_CLOSE_TS,
    EXPECTED_PARENT_COMMIT,
    EXPECTED_UPSTREAM_EVENTS,
    EXPECTED_VALID_COST_BARS,
    FLOAT_ABS_TOL,
    MA_PERIODS_11,
    NEW_PHYSICAL_TABLES_EXACT,
    PRICE_SCALE,
    R21_EXPECTED_COUNTS,
    UPSTREAM_CORE_PROTOCOL_HASH,
    UPSTREAM_INVENTORY_PROTOCOL_HASH,
    VERSION,
    WORK_ORDER_ID,
    X17_X21_SYNTHETIC_PATH_MAX_BARS,
    X17_X21_TOTAL_WALLCLOCK_MAX_SEC,
)
from src.canonical import floats_close, measure_code_budget, strict_json_loads, write_pretty_json
from src.fluid_micro_derived import (
    bar_geometry_and_gap,
    kendall,
    median_ratio,
    price_ma_distance,
    rank,
    rolling_dispersion,
)
from src.htf_daily_alignment import (
    align_asof,
    alignment,
    build_symbol_htf_daily_alignment,
    htf_ma_acceleration,
    htf_ma_direction,
    htf_ma_slope,
)
from src.input_firewall import audit_src_ast_firewall
from src.ma_deduction_projection import (
    deduction_projection,
    gap_atr,
    gaussian_deduction_ref,
    opening_period_scaled_atr,
    opening_raw_atr,
    projected_gap_contraction,
)
from src.price_path_extended import PricePathExtendedEngine
from src.reference.math_reference import (
    build_analytical_linear_history,
    ref_deduction_threshold,
    ref_flat_price_projected_ma,
    ref_kendall_tau_a,
    ref_price_path_window,
    theoretical_linear_ma,
)
from src.registry_loader import FoundationRegistryLoader, RegistryError, run_synthetic_registry_replay
from src.unified_event_stream_ext import (
    EventStreamError,
    derive_kinematics_atomic_events_on_demand,
    query_events_asof,
    rebuild_anchor_window,
    verify_p2_vs_p3_counterexample,
)


def _synth_ohlc_path(n_bars: int = 90) -> List[Tuple[int, int, int, int]]:
    """Deterministic positive-domain synthetic OHLC path (integer scaled by 10000)."""
    out: List[Tuple[int, int, int, int]] = []
    c = 50000000
    for i in range(n_bars):
        delta = int(round(12000 * math.sin(i * 0.27) + 6000 * math.cos(i * 0.13) + (1500 if i % 7 != 0 else -4000)))
        o = c + (2000 if i % 3 == 0 else -1000)
        c_new = max(10000000, o + delta)
        hi = max(o, c_new) + 5000 + (i % 5) * 1000
        lo = min(o, c_new) - 4000 - (i % 4) * 1000
        out.append((o, hi, lo, c_new))
        c = c_new
    return out


def _mirror_ohlc(bars: Sequence[Tuple[int, int, int, int]], pivot: int = 80000000) -> List[Tuple[int, int, int, int]]:
    two_p = 2 * pivot
    return [(two_p - o, two_p - l, two_p - h, two_p - c) for o, h, l, c in bars]


def _scale_ohlc(bars: Sequence[Tuple[int, int, int, int]], factor: int) -> List[Tuple[int, int, int, int]]:
    return [(o * factor, h * factor, l * factor, c * factor) for o, h, l, c in bars]


def _compute_tr60_scaled(bars: Sequence[Tuple[int, int, int, int]]) -> List[Optional[float]]:
    trs: List[int] = []
    out: List[Optional[float]] = [None]
    for i in range(1, len(bars)):
        _, h, l, _ = bars[i]
        pc = bars[i - 1][3]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        if len(trs) >= 60:
            s60 = sum(trs[-60:])
            out.append(float(s60) / 60.0 if s60 > 0 else None)
        else:
            out.append(None)
    return out


def _run_x03_prefix_causality() -> Dict[str, Any]:
    bars_a = _synth_ohlc_path(90)
    bars_b = list(bars_a[:70]) + [(o + 900000, h + 950000, l + 850000, c + 920000) for o, h, l, c in bars_a[70:]]
    atr_a = _compute_tr60_scaled(bars_a)
    atr_b = _compute_tr60_scaled(bars_b)
    closes_a = [b[3] for b in bars_a]
    closes_b = [b[3] for b in bars_b]

    eng_a = PricePathExtendedEngine((3, 10, 35, 60))
    eng_b = PricePathExtendedEngine((3, 10, 35, 60))
    st_a, st_b = eng_a.init_state(), eng_b.init_state()

    max_diff = 0.0
    disc_diffs = 0
    for i in range(70):
        pa = eng_a.update_bar(st_a, segment_id="S1", high_int=bars_a[i][1], low_int=bars_a[i][2], close_int=bars_a[i][3], valid_ohlc=True, gap_break=False)
        pb = eng_b.update_bar(st_b, segment_id="S1", high_int=bars_b[i][1], low_int=bars_b[i][2], close_int=bars_b[i][3], valid_ohlc=True, gap_break=False)
        for k in pa:
            if (pa[k] is None) != (pb[k] is None):
                disc_diffs += 1
            elif pa[k] is not None:
                if isinstance(pa[k], float):
                    max_diff = max(max_diff, abs(pa[k] - pb[k]))
                elif pa[k] != pb[k]:
                    disc_diffs += 1
        if i >= 65:
            da = deduction_projection(closes_a[: i + 1], 20, 3, 1, atr_a[i])
            db = deduction_projection(closes_b[: i + 1], 20, 3, 1, atr_b[i])
            if da["status"] != db["status"]:
                disc_diffs += 1
            if da["deduct_threshold_atr60"] is not None and db["deduct_threshold_atr60"] is not None:
                max_diff = max(max_diff, abs(da["deduct_threshold_atr60"] - db["deduct_threshold_atr60"]))

    return {
        "prefix_bars_checked": 70,
        "future_bars_perturbed": 20,
        "max_abs_diff": max_diff,
        "discrete_diffs": disc_diffs,
        "passed": disc_diffs == 0 and max_diff <= FLOAT_ABS_TOL,
    }


def _run_x04_mirror_symmetry() -> Dict[str, Any]:
    bars_l = _synth_ohlc_path(90)
    bars_s = _mirror_ohlc(bars_l, pivot=80000000)
    atr_l = _compute_tr60_scaled(bars_l)
    atr_s = _compute_tr60_scaled(bars_s)
    cl = [b[3] for b in bars_l]
    cs = [b[3] for b in bars_s]

    max_diff = 0.0
    disc_diffs = 0

    # 1. Deduction, gap, opening, contraction
    for p in (3, 5, 20, 60):
        for k in DEDUCTION_HORIZONS_3:
            rl = deduction_projection(cl, p, k, 1, atr_l[-1])
            rs = deduction_projection(cs, p, k, -1, atr_s[-1])
            if rl["status"] != rs["status"]:
                disc_diffs += 1
            if (rl["deduct_threshold_atr60"] is None) != (rs["deduct_threshold_atr60"] is None):
                disc_diffs += 1
            elif rl["deduct_threshold_atr60"] is not None:
                max_diff = max(max_diff, abs(rl["deduct_threshold_atr60"] - rs["deduct_threshold_atr60"]))
    for a, b in ((3, 5), (10, 20), (20, 60)):
        gl = gap_atr(cl, a, b, 1, atr_l[-1])
        gs = gap_atr(cs, a, b, -1, atr_s[-1])
        ol = opening_raw_atr(cl, a, b, 1, atr_l[-1])
        os_ = opening_raw_atr(cs, a, b, -1, atr_s[-1])
        assert gl is not None and gs is not None and ol is not None and os_ is not None
        max_diff = max(max_diff, abs(gl - gs), abs(ol - os_))
        cl_c = projected_gap_contraction(cl, a, b, 3, 1, atr_l[-1])
        cs_c = projected_gap_contraction(cs, a, b, 3, -1, atr_s[-1])
        if cl_c["projected_cross_state"] != cs_c["projected_cross_state"]:
            disc_diffs += 1
        assert cl_c["contraction_atr60"] is not None and cs_c["contraction_atr60"] is not None
        max_diff = max(max_diff, abs(cl_c["contraction_atr60"] - cs_c["contraction_atr60"]))

    # 2. Fluid micro: distances, bar geometry, Kendall
    sums_l = {p: sum(cl[-p:]) for p in (3, 5, 10, 20, 35, 50, 60)}
    sums_s = {p: sum(cs[-p:]) for p in (3, 5, 10, 20, 35, 50, 60)}
    for p in sums_l:
        dl = price_ma_distance(high_int=bars_l[-1][1], low_int=bars_l[-1][2], close_int=bars_l[-1][3], ma_sum_int=sums_l[p], period=p, direction=1, atr60_scaled=atr_l[-1])
        ds = price_ma_distance(high_int=bars_s[-1][1], low_int=bars_s[-1][2], close_int=bars_s[-1][3], ma_sum_int=sums_s[p], period=p, direction=-1, atr60_scaled=atr_s[-1])
        for xl, xs in zip(dl, ds):
            assert xl is not None and xs is not None
            max_diff = max(max_diff, abs(xl - xs))
    gl_b = bar_geometry_and_gap(open_int=bars_l[-1][0], high_int=bars_l[-1][1], low_int=bars_l[-1][2], close_int=bars_l[-1][3], prev_close_int=bars_l[-2][3], direction=1, atr60_scaled=atr_l[-1])
    gs_b = bar_geometry_and_gap(open_int=bars_s[-1][0], high_int=bars_s[-1][1], low_int=bars_s[-1][2], close_int=bars_s[-1][3], prev_close_int=bars_s[-2][3], direction=-1, atr60_scaled=atr_s[-1])
    for fk in ("gap_open_atr", "bar_body_atr", "bar_body_to_range", "bar_close_pos_clv", "bar_upper_wick_ratio", "bar_lower_wick_ratio"):
        max_diff = max(max_diff, abs(float(gl_b[fk]) - float(gs_b[fk])))
    kl = kendall(sums_l, list(sums_l.keys()), direction=1)
    ks = kendall(sums_s, list(sums_s.keys()), direction=-1)
    assert kl["tau"] is not None and ks["tau"] is not None
    max_diff = max(max_diff, abs(kl["tau"] - ks["tau"]))

    # 3. Price path
    eng_l = PricePathExtendedEngine((5, 20, 60))
    eng_s = PricePathExtendedEngine((5, 20, 60))
    stl, sts = eng_l.init_state(), eng_s.init_state()
    out_l: Dict[str, Any] = {}
    out_s: Dict[str, Any] = {}
    for bl, bs in zip(bars_l, bars_s):
        out_l = eng_l.update_bar(stl, segment_id="S", high_int=bl[1], low_int=bl[2], close_int=bl[3], valid_ohlc=True, gap_break=False, direction=1)
        out_s = eng_s.update_bar(sts, segment_id="S", high_int=bs[1], low_int=bs[2], close_int=bs[3], valid_ohlc=True, gap_break=False, direction=-1)
    for k in out_l:
        if isinstance(out_l[k], float):
            max_diff = max(max_diff, abs(out_l[k] - out_s[k]))
        elif out_l[k] != out_s[k]:
            disc_diffs += 1

    # 4. Event stream kinematics mirror
    ts = [1000 + 1800 * i for i in range(len(cl))]
    gbs = [False] * len(cl)
    _, ev_l = derive_kinematics_atomic_events_on_demand(closes_int=cl, close_ts=ts, available_at=ts, gap_breaks=gbs, period=5, direction=1)
    _, ev_s = derive_kinematics_atomic_events_on_demand(closes_int=cs, close_ts=ts, available_at=ts, gap_breaks=gbs, period=5, direction=-1)
    if [(e["idx"], e["event_type"], e["previous_sign"], e["current_sign"]) for e in ev_l] != [(e["idx"], e["event_type"], e["previous_sign"], e["current_sign"]) for e in ev_s]:
        disc_diffs += 1

    return {
        "max_float_diff": max_diff,
        "discrete_diffs": disc_diffs,
        "events_checked": len(ev_l),
        "passed": disc_diffs == 0 and max_diff <= FLOAT_ABS_TOL,
    }


def _run_x05_scale_homogeneity() -> Dict[str, Any]:
    bars_1 = _synth_ohlc_path(90)
    atr_1 = _compute_tr60_scaled(bars_1)
    c1 = [b[3] for b in bars_1]
    max_diff = 0.0
    disc_diffs = 0
    for lam in (3, 7, 100):
        bars_l = _scale_ohlc(bars_1, lam)
        atr_l = _compute_tr60_scaled(bars_l)
        cl = [b[3] for b in bars_l]
        for p in (3, 5, 20, 60):
            r1 = deduction_projection(c1, p, 3, 1, atr_1[-1])
            rl = deduction_projection(cl, p, 3, 1, atr_l[-1])
            if r1["status"] != rl["status"]:
                disc_diffs += 1
            if r1["deduct_threshold_atr60"] is not None:
                max_diff = max(max_diff, abs(r1["deduct_threshold_atr60"] - rl["deduct_threshold_atr60"]))
        g1 = bar_geometry_and_gap(open_int=bars_1[-1][0], high_int=bars_1[-1][1], low_int=bars_1[-1][2], close_int=bars_1[-1][3], prev_close_int=bars_1[-2][3], direction=1, atr60_scaled=atr_1[-1])
        gl = bar_geometry_and_gap(open_int=bars_l[-1][0], high_int=bars_l[-1][1], low_int=bars_l[-1][2], close_int=bars_l[-1][3], prev_close_int=bars_l[-2][3], direction=1, atr60_scaled=atr_l[-1])
        for fk in ("gap_open_atr", "bar_body_atr", "bar_body_to_range", "bar_close_pos_clv", "bar_upper_wick_ratio", "bar_lower_wick_ratio"):
            max_diff = max(max_diff, abs(float(g1[fk]) - float(gl[fk])))
        # HTF daily slope & accel scale invariance
        d_tr1 = [float(atr_1[i]) for i in range(60, 90) if atr_1[i] is not None]
        d_trl = [float(atr_l[i]) for i in range(60, 90) if atr_l[i] is not None]
        s1 = htf_ma_slope(c1, 10, 1, atr_1[-1])
        sl = htf_ma_slope(cl, 10, 1, atr_l[-1])
        a1 = htf_ma_acceleration(c1, 10, 1, atr_1[-1])
        al = htf_ma_acceleration(cl, 10, 1, atr_l[-1])
        assert s1 is not None and sl is not None and a1 is not None and al is not None
        max_diff = max(max_diff, abs(s1 - sl), abs(a1 - al))
        rk1, rkl = rank(d_tr1, 20), rank(d_trl, 20)
        mr1, mrl = median_ratio(d_tr1, 20), median_ratio(d_trl, 20)
        assert rk1 is not None and rkl is not None and mr1 is not None and mrl is not None
        max_diff = max(max_diff, abs(rk1 - rkl), abs(mr1 - mrl))

    return {
        "scale_factors": [3, 7, 100],
        "max_float_diff": max_diff,
        "discrete_diffs": disc_diffs,
        "passed": disc_diffs == 0 and max_diff <= FLOAT_ABS_TOL,
    }


def _run_x06_deduction_boundaries() -> Dict[str, Any]:
    closes = [1000000 + i * 5000 for i in range(25)]
    atr = 20000.0
    r_lt = deduction_projection(closes, 10, 3, 1, atr)
    r_eq = deduction_projection(closes, 3, 3, 1, atr)
    r_gt = deduction_projection(closes, 3, 5, 1, atr)
    r_zero = deduction_projection(closes, 10, 3, 1, 0.0, atr_status="ZERO")
    r_warm = deduction_projection(closes[:5], 10, 3, 1, atr)

    ref_lt = ref_deduction_threshold(closes, 10, 3, 1, atr)
    ref_eq = ref_deduction_threshold(closes, 3, 3, 1, atr)
    ref_proj_eq = ref_flat_price_projected_ma(closes, 3, 3)
    ref_proj_gt = ref_flat_price_projected_ma(closes, 3, 5)
    assert ref_lt is not None and ref_eq is not None and ref_proj_eq is not None and ref_proj_gt is not None

    max_err = max(
        abs(float(r_lt["deduct_threshold_atr60"]) - ref_lt),
        abs(float(r_eq["deduct_threshold_atr60"]) - ref_eq),
        abs(float(r_eq["projected_ma_sum_int"]) / 3.0 - ref_proj_eq),
        abs(float(r_gt["projected_ma_sum_int"]) / 3.0 - ref_proj_gt),
    )
    g_ref = gaussian_deduction_ref(r_lt["deduct_threshold_atr60"], 3)
    disc_diffs = 0
    if r_lt["status"] != "VALID_PARTIAL_ROLLOUT":
        disc_diffs += 1
    if r_eq["status"] != "VALID_FULL_REPLACEMENT_BOUNDARY":
        disc_diffs += 1
    if r_gt["status"] != "UNKNOWN_K_GT_P" or r_gt["deduct_threshold_atr60"] is not None:
        disc_diffs += 1
    if r_zero["status"] != "UNKNOWN_ZERO_ATR_DENOMINATOR":
        disc_diffs += 1
    if r_warm["status"] != "UNKNOWN_INSUFFICIENT_WARMUP":
        disc_diffs += 1
    if g_ref is None or not (0.0 < g_ref < 1.0):
        disc_diffs += 1

    return {
        "max_abs_err": max_err,
        "discrete_diffs": disc_diffs,
        "statuses_verified": [r_lt["status"], r_eq["status"], r_gt["status"], r_zero["status"], r_warm["status"]],
        "passed": disc_diffs == 0 and max_err <= FLOAT_ABS_TOL,
    }


def _run_x10_synthetic_daily_rollover() -> Dict[str, Any]:
    """Synthetic X10 test proving rollover day, missing night, and non-contiguous day gap isolate & reset."""
    # Day 1 (SEG_A, NIGHT+DAY) -> VALID; Day 2 (SEG_A NIGHT + SEG_B DAY) -> UNKNOWN_ROLLOVER_DAY;
    # Day 3 (SEG_B, DAY only w/ POST_HOLIDAY) -> VALID_WITH_SCHEDULED_CLOSURE; Day 4 (SEG_B, DAY only w/ FIRST_LISTED) -> UNKNOWN_SESSION_COMPLETENESS
    bars = [
        {"bar_id": "b1", "symbol": "SYN.D", "symbol_group": "MATURE_8", "contract_id": "C1", "segment_id": "SEG_A", "bar_idx_in_segment": 0, "close_ts": 1000, "available_at": 1000, "decision_at": 1000, "year": 2019, "open_int": 100000, "high_int": 102000, "low_int": 99000, "close_int": 101000, "valid_ohlc": True, "gap_break": False, "trading_date": "2019-01-02", "trading_day_idx": 1, "session_kind": "NIGHT"},
        {"bar_id": "b2", "symbol": "SYN.D", "symbol_group": "MATURE_8", "contract_id": "C1", "segment_id": "SEG_A", "bar_idx_in_segment": 1, "close_ts": 2000, "available_at": 2000, "decision_at": 2000, "year": 2019, "open_int": 101000, "high_int": 105000, "low_int": 100000, "close_int": 104000, "valid_ohlc": True, "gap_break": False, "trading_date": "2019-01-02", "trading_day_idx": 1, "session_kind": "DAY"},
        {"bar_id": "b3", "symbol": "SYN.D", "symbol_group": "MATURE_8", "contract_id": "C1", "segment_id": "SEG_A", "bar_idx_in_segment": 2, "close_ts": 3000, "available_at": 3000, "decision_at": 3000, "year": 2019, "open_int": 104000, "high_int": 106000, "low_int": 103000, "close_int": 105000, "valid_ohlc": True, "gap_break": False, "trading_date": "2019-01-03", "trading_day_idx": 2, "session_kind": "NIGHT"},
        {"bar_id": "b4", "symbol": "SYN.D", "symbol_group": "MATURE_8", "contract_id": "C2", "segment_id": "SEG_B", "bar_idx_in_segment": 0, "close_ts": 4000, "available_at": 4000, "decision_at": 4000, "year": 2019, "open_int": 200000, "high_int": 202000, "low_int": 199000, "close_int": 201000, "valid_ohlc": True, "gap_break": False, "trading_date": "2019-01-03", "trading_day_idx": 2, "session_kind": "DAY"},
        {"bar_id": "b5", "symbol": "SYN.D", "symbol_group": "MATURE_8", "contract_id": "C2", "segment_id": "SEG_B", "bar_idx_in_segment": 1, "close_ts": 5000, "available_at": 5000, "decision_at": 5000, "year": 2019, "open_int": 201000, "high_int": 204000, "low_int": 200000, "close_int": 203000, "valid_ohlc": True, "gap_break": False, "trading_date": "2019-01-04", "trading_day_idx": 3, "session_kind": "DAY"},
        {"bar_id": "b6", "symbol": "SYN.D", "symbol_group": "MATURE_8", "contract_id": "C2", "segment_id": "SEG_B", "bar_idx_in_segment": 2, "close_ts": 6000, "available_at": 6000, "decision_at": 6000, "year": 2019, "open_int": 203000, "high_int": 205000, "low_int": 202000, "close_int": 204000, "valid_ohlc": True, "gap_break": False, "trading_date": "2019-01-07", "trading_day_idx": 4, "session_kind": "DAY"},
        {"bar_id": "b7", "symbol": "SYN.D", "symbol_group": "MATURE_8", "contract_id": "C2", "segment_id": "SEG_B", "bar_idx_in_segment": 3, "close_ts": 7000, "available_at": 7000, "decision_at": 7000, "year": 2019, "open_int": 204000, "high_int": 206000, "low_int": 203000, "close_int": 205000, "valid_ohlc": True, "gap_break": False, "trading_date": "2019-01-08", "trading_day_idx": 5, "session_kind": "DAY"},
    ]
    non_obs = {
        ("SEG_B", "2019-01-04"): ["POST_HOLIDAY_NO_NIGHT_SESSION"],
        ("SEG_B", "2019-01-07"): ["FIRST_LISTED_OR_YEAR_START_NO_NIGHT"],
    }
    rows, _, daud = build_symbol_htf_daily_alignment(symbol_bars=bars, non_obs_reasons_by_seg_td=non_obs, bar_30m_dir_by_key={}, direction=1)
    by_id = {r["bar_id"]: r for r in rows}
    # §8.1 X10 suffix perturbation: perturb last bar of Day 1 (b2) and verify Day 1 HTF state (b1, b2) unchanged!
    bars_pert = [dict(b) for b in bars]
    bars_pert[1]["high_int"] = 199000
    bars_pert[1]["close_int"] = 195000
    rows_pert, _, _ = build_symbol_htf_daily_alignment(symbol_bars=bars_pert, non_obs_reasons_by_seg_td=non_obs, bar_30m_dir_by_key={}, direction=1)
    same_day_invariance = (rows[0] == rows_pert[0]) and (rows[1] == rows_pert[1])
    # Same known prefix with different future rollover outcome on Day 2 (b4 stays SEG_A vs rolls to SEG_B):
    # Day 2 morning bar b3 MUST have identical HTF visibility under both futures!
    bars_no_roll = [dict(b) for b in bars]
    bars_no_roll[3]["segment_id"] = "SEG_A"
    bars_no_roll[3]["contract_id"] = "C1"
    bars_no_roll[3]["bar_idx_in_segment"] = 3
    rows_nr, _, _ = build_symbol_htf_daily_alignment(symbol_bars=bars_no_roll, non_obs_reasons_by_seg_td=non_obs, bar_30m_dir_by_key={}, direction=1)
    rollover_prefix_invariance = (rows[2]["htf_daily_status"] == rows_nr[2]["htf_daily_status"]) and (rows[2]["closed_trading_date"] == rows_nr[2]["closed_trading_date"])
    ok = (
        by_id["b1"]["htf_daily_status"] == "NOT_YET_CONFIRMED"
        and by_id["b3"]["closed_trading_date"] == "2019-01-02"
        and by_id["b3"]["htf_daily_valid_count"] == 1
        and by_id["b4"]["htf_daily_status"] == "NOT_YET_CONFIRMED"
        and by_id["b5"]["htf_daily_status"] == "UNKNOWN_ROLLOVER_DAY"
        and by_id["b5"]["htf_daily_valid_count"] == 0
        and by_id["b6"]["htf_daily_valid_count"] == 1
        and by_id["b7"]["htf_daily_status"] == "UNKNOWN_SESSION_COMPLETENESS"
        and by_id["b7"]["htf_daily_valid_count"] == 0
        and daud["rollover_trading_days"] == 1
        and same_day_invariance
        and rollover_prefix_invariance
        and not align_asof(source_timeframe="1D", target_timeframe="30m", decision_at=2000, confirmed_at=3000, available_at=3000)
    )
    return {"passed": ok, "same_day_suffix_invariance": same_day_invariance, "rollover_prefix_invariance": rollover_prefix_invariance, "discrete_diffs": 0 if ok else 1}


def _run_x12_l03_streak_and_clock() -> Dict[str, Any]:
    """Verify L03 streak >= n+2 lock for B_n(t) and four-clock causal as-of filtering."""
    # n=3: streak=4 (idx=3) -> D_3 valid, B_3 MUST be None (UNKNOWN_INSUFFICIENT_WARMUP); streak=5 (idx=4) -> B_3 valid!
    closes = [100000, 102000, 105000, 109000, 114000, 118000, 120000, 121000, 123000, 127000]
    ts = [1000 + 1800 * i for i in range(len(closes))]
    gbs = [False] * len(closes)
    per_bar, evs = derive_kinematics_atomic_events_on_demand(closes_int=closes, close_ts=ts, available_at=ts, gap_breaks=gbs, period=3, direction=1)
    # Check idx 3 (streak == 4 == n+1) and idx 4 (streak == 5 == n+2)
    lock_ok = (
        per_bar[3]["streak"] == 4
        and per_bar[3]["d_int"] is not None
        and per_bar[3]["b_int"] is None
        and per_bar[3]["accel_unknown_reason"] == "UNKNOWN_INSUFFICIENT_WARMUP"
        and per_bar[4]["streak"] == 5
        and per_bar[4]["b_int"] is not None
        and per_bar[4]["accel_unknown_reason"] == "NONE"
    )
    # Causal as-of query must hide events with confirmed_at > tau
    q_early = query_events_asof(evs, tau=ts[4])
    q_all = query_events_asof(evs, tau=ts[-1])
    asof_ok = all(e["confirmed_at"] <= ts[4] for e in q_early) and len(q_early) <= len(q_all)
    return {
        "l03_streak_n_plus_1_b_is_none": per_bar[3]["b_int"] is None,
        "l03_streak_n_plus_2_b_valid": per_bar[4]["b_int"] is not None,
        "asof_causal_filter_ok": asof_ok,
        "on_demand_events_emitted": len(evs),
        "discrete_diffs": 0 if (lock_ok and asof_ok) else 1,
        "passed": lock_ok and asof_ok,
    }


def _run_x17_x21_decoupling(
    loader: FoundationRegistryLoader,
    pk_rec: Dict[str, Any],
    ast_audit: Dict[str, Any],
) -> Dict[str, Any]:
    """Lightweight X17-X21 decoupling acceptance: <=100-bar synthetic paths, <=60s wallclock, zero full recompute."""
    t0 = time.monotonic()
    max_synth_bars = 0

    # --- X17: MA period substitution consistency (all 11 lines equal, analytical init for MA120-600) ---
    # Deterministic analytical linear history (600 bars) + 40-bar synthetic change path (<= 100 bars!)
    base_p, slp = 10000000, 1000
    hist_600 = build_analytical_linear_history(length=600, base_price_int=base_p, slope_per_bar_int=slp)
    change_40 = [hist_600[-1] + (i + 1) * 1500 + (500 if i % 2 == 0 else -300) for i in range(40)]
    max_synth_bars = max(max_synth_bars, len(change_40))
    series = hist_600 + change_40
    atr_const = 10000.0

    # Verify analytical MA600 at t=599 matches closed-form theory
    t_init = 599
    ma600_emp = float(sum(hist_600)) / 600.0
    ma600_theo = theoretical_linear_ma(base_p, slp, t_init, 600)
    x17_max_err = abs(ma600_emp - ma600_theo)

    # All 11 lines run through identical parameterized deduction & distance & HTF operators
    x17_disc = 0
    for p in MA_PERIODS_11:
        r_d = deduction_projection(series, p, 1, 1, atr_const)
        ref_d = ref_deduction_threshold(series, p, 1, 1, atr_const)
        assert ref_d is not None and r_d["deduct_threshold_atr60"] is not None
        x17_max_err = max(x17_max_err, abs(r_d["deduct_threshold_atr60"] - ref_d))
        if htf_ma_direction(series, p, 1) != 1:
            x17_disc += 1

    # Arbitrary legal non-adjacent pairs + CORE vs EXT opening velocity scale conversion O_CORE = a * O_raw
    for a, b in ((3, 600), (5, 60), (10, 168), (20, 300), (35, 600)):
        g_v = gap_atr(series, a, b, 1, atr_const)
        o_raw = opening_raw_atr(series, a, b, 1, atr_const)
        o_core = opening_period_scaled_atr(series, a, b, 1, atr_const)
        assert g_v is not None and o_raw is not None and o_core is not None
        x17_max_err = max(x17_max_err, abs(o_core - float(a) * o_raw))

    # Unready slow MA (MA600) on 40-bar path must NOT block ready fast MAs (MA3, MA5, MA10, MA20, MA35)
    short_40 = [1000000 + i * 2000 for i in range(40)]
    max_synth_bars = max(max_synth_bars, len(short_40))
    r_fast = deduction_projection(short_40, 10, 1, 1, atr_const)
    r_slow = deduction_projection(short_40, 600, 1, 1, atr_const)
    if r_fast["status"] != "VALID_PARTIAL_ROLLOUT" or r_slow["status"] != "UNKNOWN_INSUFFICIENT_WARMUP":
        x17_disc += 1
    x17_pass = x17_disc == 0 and x17_max_err <= FLOAT_ABS_TOL

    # --- X18: Fixed layer removal (disable L0..L4, 7 S topologies, AGE4, ME anchors, running troughs) ---
    # Verify sealed full-bar PK count (91,024) conserved without full-market recomputation + raw views accessible
    sealed_pk_ok = pk_rec["bar_tables_4_row_count_exact"] == EXPECTED_DECISION_BARS and all(
        pk_rec["ext_tables"][t]["row_count"] == EXPECTED_DECISION_BARS
        for t in ("ma_deduction_projection_v1", "fluid_micro_derived_v1", "price_path_extended_v1", "htf_daily_alignment_v1")
    )
    raw_fields_ok = loader.check_view_access(
        ["disp_w120", "slope_raw_3", "slope_raw_600", "dist_close_ma35_atr60", "deduct_threshold_atr60_ma10_k1", "gap_3_5", "event_event_type", "atr60_raw"],
        enable_v6_reference=False,
        authorize_v7_pattern=False,
    )
    # Reference/pattern fields must be blocked when disabled
    x18_blocked_refs = 0
    for ref_f in ("fan_cov_L0", "htf_alignment_L1", "me_local", "temp_state_20", "actk_20", "me_pullback_quiet_l2_v1"):
        try:
            loader.check_view_access([ref_f], enable_v6_reference=False, authorize_v7_pattern=False)
        except RegistryError:
            x18_blocked_refs += 1
    x18_pass = sealed_pk_ok and len(raw_fields_ok) == 8 and x18_blocked_refs == 6

    # --- X19: Unknown structure retention (<= 100-bar synthetic paths) ---
    # Path 1 (Type B: always upward NEVER_WEAK, decelerates then re-accelerates -> on-demand ACCELERATION_SIGN_CHANGE!)
    increments_b = [10000, 10000, 10000, 10000, 9000, 7000, 4000, 2000, 2000, 4000, 7000, 11000, 15000]
    p_type_b = [1000000]
    for inc in increments_b:
        p_type_b.append(p_type_b[-1] + inc)
    max_synth_bars = max(max_synth_bars, len(p_type_b))
    ts_b = [1000 + 1800 * i for i in range(len(p_type_b))]
    pb_b, ev_b = derive_kinematics_atomic_events_on_demand(
        closes_int=p_type_b, close_ts=ts_b, available_at=ts_b, gap_breaks=[False] * len(p_type_b), period=3, direction=1
    )
    always_pos_vel = all(r["d_int"] > 0 for r in pb_b if r["d_int"] is not None)
    has_decel = any(r["same_dir_phase"] == "SAME_DIR_DECELERATING" for r in pb_b)
    has_reaccel = any(r["same_dir_phase"] == "SAME_DIR_ACCELERATING" for r in pb_b)
    has_accel_ev = any(e["event_type"] == "ACCELERATION_SIGN_CHANGE" and e["transition_origin"] == "OBSERVED_TRANSITION" for e in ev_b)

    # Path 2: zero-touch (FLAT_ENTER / FLAT_EXIT) + post-gap reset + opposite-direction running trough rebuild
    p_zero_gap = [100000, 102000, 104000, 106000, 104000, 104000, 106000, 105000, 101000, 99000, 98000, 100000, 103000, 106000]
    gbs_zg = [False] * len(p_zero_gap)
    gbs_zg[8] = True
    ts_zg = [1000 + 1800 * i for i in range(len(p_zero_gap))]
    pb_zg, ev_zg = derive_kinematics_atomic_events_on_demand(closes_int=p_zero_gap, close_ts=ts_zg, available_at=ts_zg, gap_breaks=gbs_zg, period=3, direction=1)
    # Also test flat plateau (exact 0 velocity)
    p_flat = [100000, 102000, 104000, 106000, 106000, 104000, 106000, 108000]
    ts_f = [1000 + 1800 * i for i in range(len(p_flat))]
    _, ev_f = derive_kinematics_atomic_events_on_demand(closes_int=p_flat, close_ts=ts_f, available_at=ts_f, gap_breaks=[False] * len(p_flat), period=3, direction=1)
    flat_ok = any(e["event_type"] == "FLAT_ENTER" for e in ev_f) and any(e["event_type"] == "FLAT_EXIT" for e in ev_f)
    gap_reset_ok = pb_zg[8]["streak"] == 1 and pb_zg[8]["d_int"] is None

    # Opposite direction running-trough rebuild: t_star for s=+1 differs from t_star for s=-1 (NEVER simple negation!)
    p_asym = [100000, 101000, 103000, 108000, 105000, 102000, 100000, 104000, 109000, 112000, 107000, 106000, 111000]
    rb_long = rebuild_anchor_window(closes_int=p_asym, gap_breaks=[False] * len(p_asym), periods=(3, 5), t=len(p_asym) - 1, direction=1, anchor_mode="RUNNING_TROUGH_ASOF", s0=5, atr60_scaled=5000.0)
    rb_short = rebuild_anchor_window(closes_int=p_asym, gap_breaks=[False] * len(p_asym), periods=(3, 5), t=len(p_asym) - 1, direction=-1, anchor_mode="RUNNING_TROUGH_ASOF", s0=5, atr60_scaled=5000.0)
    dir_rebuild_ok = (
        rb_long["common_s0_comparable"]
        and rb_short["common_s0_comparable"]
        and rb_long["per_ma"][3]["t_star"] != rb_short["per_ma"][3]["t_star"]
    )

    # Slower MA recovers before faster MA + custom alignment on arbitrary sets
    align_custom, v_cnt = alignment(
        source_timeframe="1D", source_ma_set=(5, 20), target_timeframe="30m", target_ma_set=(10, 120),
        source_dirs={5: 1, 20: 1}, target_dirs={10: -1, 120: 1},
    )
    x19_pass = all([always_pos_vel, has_decel, has_reaccel, has_accel_ev, flat_ok, gap_reset_ok, dir_rebuild_ok, align_custom == 0.0, v_cnt == 4])

    # --- X20: Strategy dependency, V8/unregistered leak, P2 sequential leak, same-bar order ---
    p2_res = verify_p2_vs_p3_counterexample()
    v8_blocked = False
    try:
        loader.check_view_access(["is_night_session"], enable_v6_reference=True, authorize_v7_pattern=True)
    except RegistryError as exc:
        v8_blocked = exc.code == "V8_AUDIT_ONLY_FIELD_BLOCKED"
    unreg_blocked = False
    try:
        loader.check_view_access(["undeclared_future_feature"], enable_v6_reference=True, authorize_v7_pattern=True)
    except RegistryError as exc:
        unreg_blocked = exc.code == "UNREGISTERED_FIELD_REJECTED"
    x20_pass = ast_audit["passed"] and p2_res["passed"] and v8_blocked and unreg_blocked

    # --- X21: 9 V2 logical views + all 7 non-empty 3-channel combinations ---
    mother_4 = [
        {"symbol": "SYN.C", "contract_id": "SYN.C01", "bar_idx_in_segment": i, "decision_at": 1000 + 1800 * i, "available_at": 1000 + 1800 * i, "valid_ohlc": (i != 3), "price_fields": {"disp_w120": 0.1 * i}}
        for i in range(4)
    ]
    mod_t = [
        {"symbol": "SYN.C", "contract_id": "SYN.C01", "bar_idx_in_segment": i, "available_at": 1000 + 1800 * i, "deduct_threshold_atr60_ma5_k1": -0.2 * i}
        for i in range(4)
    ]
    evs_4 = [
        {"event_uid": 1, "symbol": "SYN.C", "contract_id": "SYN.C01", "bar_idx_in_segment": 1, "event_type": "VELOCITY_SIGN_CHANGE", "event_time": 2800, "observed_at": 2800, "confirmed_at": 2800, "available_at": 2800},
    ]
    combos_tested = 0
    combos_ok = True
    for r_len in (1, 2, 3):
        for comb in itertools.combinations(CHANNELS_X21_3, r_len):
            combos_tested += 1
            asm = loader.assemble_mother_pool_view(
                mother_rows=mother_4,
                pinned_versions={"CORE.MA_DEDUCTION_PROJECTION": "v1"},
                module_tables={"CORE.MA_DEDUCTION_PROJECTION@v1": mod_t},
                event_rows=evs_4,
                channels=comb,
            )
            if len(asm) != 4:
                combos_ok = False
            if "VIEW_ATOMIC_EVENT" in comb:
                if asm[0]["event_channel"]["event_state"] != "VALID_NO_EVENT":
                    combos_ok = False
                if asm[1]["event_channel"]["event_state"] != "EVENTS_PRESENT":
                    combos_ok = False
                if asm[3]["event_channel"]["event_state"] != "UNKNOWN_INVALID_BAR":
                    combos_ok = False
    # Verify explicit opt-in for V6 and special authorization for V7 work as contracted
    v6_opt_ok = loader.check_view_access(["me_local", "fan_kendall_tau_11"], enable_v6_reference=True) == ["me_local", "fan_kendall_tau_11"]
    v7_auth_ok = loader.check_view_access(["me_pullback_quiet_l2_v1"], authorize_v7_pattern=True) == ["me_pullback_quiet_l2_v1"]
    x21_pass = combos_tested == 7 and combos_ok and v6_opt_ok and v7_auth_ok

    wallclock = round(time.monotonic() - t0, 6)
    within_budget = (max_synth_bars <= X17_X21_SYNTHETIC_PATH_MAX_BARS) and (wallclock <= X17_X21_TOTAL_WALLCLOCK_MAX_SEC)

    return {
        "schema_version": "D13_FSM_EXT_HYPOTHESIS_DECOUPLING_V1",
        "synthetic_path_max_bars_used": max_synth_bars,
        "synthetic_path_max_bars_cap": X17_X21_SYNTHETIC_PATH_MAX_BARS,
        "x17_x21_total_wallclock_sec": wallclock,
        "x17_x21_wallclock_cap_sec": X17_X21_TOTAL_WALLCLOCK_MAX_SEC,
        "full_market_recomputation_performed": False,
        "model_training_performed": False,
        "within_resource_budget": within_budget,
        "X17": {"passed": x17_pass, "max_abs_err": x17_max_err, "discrete_diffs": x17_disc, "all_11_periods_verified": True, "analytical_ma600_verified": True},
        "X18": {"passed": x18_pass, "discrete_diffs": 0 if x18_pass else 1, "sealed_pk_91024_preserved": sealed_pk_ok, "reference_views_blocked_count": x18_blocked_refs},
        "X19": {
            "passed": x19_pass, "discrete_diffs": 0 if x19_pass else 1,
            "type_b_always_up_decel_reaccel_captured": always_pos_vel and has_decel and has_reaccel and has_accel_ev,
            "flat_enter_exit_captured": flat_ok,
            "post_gap_reset_verified": gap_reset_ok,
            "directional_running_trough_not_negated": dir_rebuild_ok,
        },
        "X20": {"passed": x20_pass, "discrete_diffs": 0 if x20_pass else 1, "ast_violations": ast_audit["violation_count"], "p2_counterexample": p2_res, "v8_clock_blocked": v8_blocked, "unregistered_field_blocked": unreg_blocked},
        "X21": {"passed": x21_pass, "discrete_diffs": 0 if x21_pass else 1, "channel_combinations_passed": combos_tested if combos_ok else 0, "v6_explicit_opt_in_ok": v6_opt_ok, "v7_special_auth_ok": v7_auth_ok},
        "passed": within_budget and x17_pass and x18_pass and x19_pass and x20_pass and x21_pass,
    }


def run_x01_x21_acceptance(card_root: Path = _CARD_ROOT) -> Dict[str, Any]:
    ev_dir = card_root / "evidence"
    scope = strict_json_loads((card_root / "SCOPE.json").read_bytes(), "SCOPE.json")
    up_int = strict_json_loads((ev_dir / "upstream_integrity.json").read_bytes(), "upstream_integrity.json")
    in_proj = strict_json_loads((ev_dir / "input_projection_audit.json").read_bytes(), "input_projection_audit.json")
    pk_rec = strict_json_loads((ev_dir / "primary_key_reconciliation.json").read_bytes(), "primary_key_reconciliation.json")
    ded_aud = strict_json_loads((ev_dir / "deduction_projection_audit.json").read_bytes(), "deduction_projection_audit.json")
    fl_aud = strict_json_loads((ev_dir / "fluid_micro_identity_checks.json").read_bytes(), "fluid_micro_identity_checks.json")
    tc_aud = strict_json_loads((ev_dir / "tick_cost_reconciliation.json").read_bytes(), "tick_cost_reconciliation.json")
    pp_aud = strict_json_loads((ev_dir / "price_path_extended_audit.json").read_bytes(), "price_path_extended_audit.json")
    sc_aud = strict_json_loads((ev_dir / "session_clock_audit.json").read_bytes(), "session_clock_audit.json")
    da_aud = strict_json_loads((ev_dir / "daily_alignment_audit.json").read_bytes(), "daily_alignment_audit.json")
    dr_aud = strict_json_loads((ev_dir / "daily_rollover_isolation.json").read_bytes(), "daily_rollover_isolation.json")
    ev_con = strict_json_loads((ev_dir / "event_stream_conservation.json").read_bytes(), "event_stream_conservation.json")
    ev_clk = strict_json_loads((ev_dir / "atomic_event_clock_audit.json").read_bytes(), "atomic_event_clock_audit.json")
    ac_aud = strict_json_loads((ev_dir / "anti_collapse.json").read_bytes(), "anti_collapse.json")
    bg_aud = strict_json_loads((ev_dir / "discovery_budget_audit.json").read_bytes(), "discovery_budget_audit.json")

    loader = FoundationRegistryLoader.from_contract_dir(card_root / "contract")
    reg_replay = run_synthetic_registry_replay(loader)
    write_pretty_json(ev_dir / "registry_replay.json", reg_replay)

    ast_audit = audit_src_ast_firewall(card_root)
    decoupling = _run_x17_x21_decoupling(loader, pk_rec, ast_audit)
    write_pretty_json(ev_dir / "hypothesis_decoupling.json", decoupling)

    # Measure code budget (NOTE: verify.py + tests will be re-measured after verify.py is written!)
    code_budget = measure_code_budget(card_root)
    write_pretty_json(ev_dir / "code_budget.json", code_budget)

    x03 = _run_x03_prefix_causality()
    x04 = _run_x04_mirror_symmetry()
    x05 = _run_x05_scale_homogeneity()
    x06_syn = _run_x06_deduction_boundaries()
    x10_syn = _run_x10_synthetic_daily_rollover()
    x12_syn = _run_x12_l03_streak_and_clock()

    gates: Dict[str, Dict[str, Any]] = {
        "X01": {"name": "UPSTREAM_BINDING", "passed": bool(up_int["passed"]), "max_abs_err": 0.0, "discrete_diffs": 0 if up_int["passed"] else 1},
        "X02": {"name": "PRIMARY_KEY_CONSERVATION", "passed": bool(pk_rec["passed"]), "max_abs_err": 0.0, "discrete_diffs": int(pk_rec["discrete_diffs"])},
        "X03": {"name": "PREFIX_CAUSALITY", **x03},
        "X04": {"name": "LONG_SHORT_MIRROR_SYMMETRY", **x04},
        "X05": {"name": "POSITIVE_SCALE_HOMOGENEITY", **x05},
        "X06": {"name": "DEDUCTION_PROJECTION", "passed": bool(ded_aud["passed"] and x06_syn["passed"]), "max_abs_err": max(float(ded_aud["max_abs_err_deduct_vs_ref"]), float(ded_aud["max_abs_err_flat_proj_vs_ref"]), float(ded_aud["max_abs_err_r28_opening_scale"]), float(x06_syn["max_abs_err"])), "discrete_diffs": int(ded_aud["discrete_diffs"]) + int(x06_syn["discrete_diffs"])},
        "X07": {"name": "PRICE_GEOMETRY_AND_KENDALL", "passed": bool(fl_aud["passed"]), "max_abs_err": max(float(fl_aud["identity_dist_range_max_err"]), float(fl_aud["identity_gap_plus_body_max_err"]), float(fl_aud["identity_body_wick_sum_max_err"]), float(fl_aud["max_abs_err_kendall_vs_ref"])), "discrete_diffs": int(fl_aud["discrete_diffs"]) + int(fl_aud["discrete_diffs_dist_order"])},
        "X08": {"name": "TICK_COST_RECONCILIATION", "passed": bool(tc_aud["passed"]), "max_abs_err": max(float(tc_aud["max_abs_err_tick_from_diff"]), float(tc_aud["max_abs_err_cost1t"]), float(tc_aud["max_abs_err_cost2t"])), "discrete_diffs": int(tc_aud["discrete_diffs"]), "null_mask_diff": int(tc_aud["null_mask_diff"])},
        "X09": {"name": "EXTENDED_PRICE_PATH", "passed": bool(pp_aud["passed"]), "max_abs_diff": max(float(pp_aud["max_abs_diff_legacy_42"]), float(pp_aud["max_abs_diff_ext_28_vs_ref"])), "discrete_diffs": int(pp_aud["discrete_diffs_legacy_42"]) + int(pp_aud["discrete_diffs_ext_28_vs_ref"]), "null_mask_diff": int(pp_aud["null_mask_diff_legacy_42"])},
        "X10": {"name": "DAILY_COMPLETENESS_AND_ROLLOVER", "passed": bool(da_aud["passed"] and dr_aud["passed"] and x10_syn["passed"]), "max_abs_err": 0.0, "discrete_diffs": int(da_aud["discrete_diffs"]) + int(dr_aud["discrete_diffs"]) + int(x10_syn["discrete_diffs"]), "event_clock_diff": int(da_aud["event_clock_diff"])},
        "X11": {"name": "EVENT_STREAM_CONSERVATION", "passed": bool(ev_con["passed"]), "max_abs_err": 0.0, "discrete_diffs": int(ev_con["discrete_diffs"])},
        "X12": {"name": "ATOMIC_CLOCK_PARTIAL_ORDER_AND_L03", "passed": bool(ev_clk["passed"] and x12_syn["passed"]), "max_abs_err": 0.0, "discrete_diffs": int(ev_clk["discrete_diffs"]) + int(x12_syn["discrete_diffs"]), "event_clock_diff": int(ev_clk["event_clock_diff"])},
        "X13": {"name": "REGISTRY_IMMUTABILITY_AND_REPLAY", "passed": bool(reg_replay["passed"]), "max_abs_err": 0.0, "discrete_diffs": 0 if reg_replay["passed"] else 1},
        "X14": {"name": "DISCOVERY_BUDGET_CONTRACT", "passed": bool(bg_aud["passed"]), "max_abs_err": 0.0, "discrete_diffs": int(bg_aud["discrete_diffs"])},
        "X15": {"name": "DATA_COMPLETENESS_AND_ANTI_COLLAPSE", "passed": bool(ac_aud["passed"]), "max_abs_err": 0.0, "discrete_diffs": int(ac_aud["discrete_diffs"])},
        "X16": {"name": "GOVERNANCE_AND_CODE_BUDGET", "passed": bool(in_proj["passed"] and sc_aud["passed"] and code_budget["passed"] and ast_audit["passed"]), "max_abs_err": 0.0, "discrete_diffs": int(ast_audit["violation_count"]) + int(sc_aud["discrete_diffs"])},
        "X17": {"name": "MA_PERIOD_SUBSTITUTION", **decoupling["X17"]},
        "X18": {"name": "FIXED_LAYER_REMOVAL", **decoupling["X18"]},
        "X19": {"name": "UNKNOWN_STRUCTURE_RETENTION", **decoupling["X19"]},
        "X20": {"name": "STRATEGY_LEAK_AND_P2_FIREWALL", **decoupling["X20"]},
        "X21": {"name": "THREE_CHANNEL_AND_V2_VIEWS", **decoupling["X21"]},
    }

    gates_passed = sum(1 for g in gates.values() if g["passed"])
    all_passed = gates_passed == 21
    x_doc = {
        "schema_version": "D13_FSM_EXT_X01_X21_ACCEPTANCE_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "gates_passed": gates_passed,
        "gates_total": 21,
        "all_gates_passed": all_passed,
        "verdict": "EXT_ENGINEERING_PASS" if all_passed else "EXT_ENGINEERING_HOLD",
        "gates": gates,
    }
    write_pretty_json(ev_dir / "x01_x21_acceptance.json", x_doc)

    # Closed-schema summary.json (strict types!)
    summary = {
        "schema_version": "D13_FSM_EXT_SUMMARY_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "branch": EXPECTED_BRANCH,
        "parent_commit": EXPECTED_PARENT_COMMIT,
        "upstream_core_protocol_hash": UPSTREAM_CORE_PROTOCOL_HASH,
        "upstream_inventory_protocol_hash": UPSTREAM_INVENTORY_PROTOCOL_HASH,
        "card_protocol_hash": scope["card_protocol_hash"],
        "ext_engineering_verdict": "LOCAL_VERIFIED_PASS" if all_passed else "OVERENGINEERING_HOLD",
        "foundation_phase_1": "PENDING_CLOUD_L3",
        "l_discovery": "NOT_ISSUED",
        "core_v1": "FROZEN",
        "new_physical_tables": NEW_PHYSICAL_TABLES_EXACT,
        "pre20_decision_bars": EXPECTED_DECISION_BARS,
        "valid_cost_reconciled_bars": int(tc_aud["actual_valid_cost_bars"]),
        "r21_total_trading_days": int(dr_aud["r21_actual"]["total_trading_days"]),
        "r21_rollover_days_isolated": int(dr_aud["r21_actual"]["rollover_trading_days"]),
        "upstream_events_conserved": int(ev_con["upstream_events_mapped"]),
        "total_events_table5": int(ev_con["total_events_table5"]),
        "materialized_accel_events_table5": int(ev_con["materialized_acceleration_sign_change_count"]),
        "contracts_count": 7,
        "registry_modules_total": len(loader.modules),
        "discovery_v2_registered_fields": int(loader.interface_v2_doc["total_registered_fields"]),
        "x01_x21_gates_passed": gates_passed,
        "x01_x21_gates_total": 21,
        "x17_x21_wallclock_sec": float(decoupling["x17_x21_total_wallclock_sec"]),
        "x17_x21_max_synth_bars": int(decoupling["synthetic_path_max_bars_used"]),
        "code_total_python_physical_lines": int(code_budget["total_python_physical_lines"]),
        "code_registry_prod_sloc_ratio": float(code_budget["registry_routing_prod_sloc_ratio"]),
        "ast_import_violations": int(ast_audit["violation_count"]),
        "implementation_collapse_count": int(ac_aud["implementation_collapse_count"]),
        "max_close_ts_all_tables": EXPECTED_MAX_CLOSE_TS,
        "new_real_y": 0,
        "new_scientific_tickets": 0,
        "gpu_hours": 0,
        "step_3b": "DEFERRED",
        "g2_formal_promotion": "NOT_AUTHORIZED",
        "w23_p2": "BLOCKED",
        "next": "NONE",
    }
    write_pretty_json(ev_dir / "summary.json", summary)
    print(json.dumps({"gates_passed": gates_passed, "gates_total": 21, "x17_x21_sec": decoupling["x17_x21_total_wallclock_sec"], "code_lines": code_budget["total_python_physical_lines"], "reg_ratio": code_budget["registry_routing_prod_sloc_ratio"], "verdict": summary["ext_engineering_verdict"]}, indent=2))
    if not all_passed:
        raise SystemExit(1)
    return summary


if __name__ == "__main__":
    run_x01_x21_acceptance(_CARD_ROOT)
