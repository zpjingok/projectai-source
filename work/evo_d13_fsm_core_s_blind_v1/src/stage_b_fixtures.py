"""Deterministic zero-private-data E01..E08 acceptance suite (100% pure Python 3.9+ stdlib).

Produces complete per-case deterministic inputs & outputs in evidence/e01_e09_acceptance.json
so verify.py --public can independently recompute and deep-compare EVERY item (NB-L3-INV01-01).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    AUTHORIZED_ADJACENT_PAIRS_10,
    CORE_MODULES_7,
    FLOAT_ABS_TOL,
    FLOAT_REL_TOL,
    FORBIDDEN_INPUT_COLUMNS,
    LEGACY_FSM_IDS_12,
    MA_PERIODS_11,
    PRICE_PATH_HORIZONS_6,
    PRICE_SCALE,
    UNKNOWN_REASONS_8,
)
from .canonical import floats_close
from .core.contracts import (
    CausalContext,
    CoreConfig,
    CoreContractError,
    VisibleBar,
    additive_mirror_bars,
    scale_bars_exact,
    validate_input_projection,
    validate_namespace_disjoint,
)
from .core.ma_contribution import (
    SINGLE_BAR_ACTIVE_RANK_DISCLOSURE,
    classify_r15a,
    evaluate_r14_running_trough,
)
from .core.ma_kinematics import classify_r15b
from .core.ma_relation import MARelationModule, classify_r16_relation
from .core.pipeline import CorePipeline
from .core.temporal_events import (
    assert_event_clock_inequality,
    classify_window_propagation_topology,
    query_events_asof,
    reconstruct_window_from_causal_s0,
)
from .core.unordered_control import UnorderedControlP2


def make_synthetic_ohlc_bars(
    n_bars: int = 660,
    *,
    base_price_int: int = 50000000,
    tick_int: int = 10000,
    gap_break_idx: Optional[int] = None,
    invalid_idx: Optional[int] = None,
    flat_zero_tr_span: Optional[Tuple[int, int]] = None,
) -> List[VisibleBar]:
    """Generate deterministic integer OHLC bar series with realistic multi-scale oscillations (pure stdlib)."""
    bars: List[VisibleBar] = []
    c_prev = base_price_int
    start_ts = 1500000000
    for i in range(n_bars):
        # Deterministic integer wave combining fast, medium, and slow frequencies
        step_ticks = (
            int(round(6.0 * math.sin(i * 0.27)))
            + int(round(4.0 * math.cos(i * 0.07)))
            + (2 if (i % 19) < 10 else -2)
        )
        if i == 0:
            step_ticks = 0
        if flat_zero_tr_span is not None and flat_zero_tr_span[0] <= i <= flat_zero_tr_span[1]:
            o_i = h_i = l_i = c_i = c_prev
        else:
            o_i = c_prev + ((i % 3) - 1) * tick_int
            c_i = max(100 * tick_int, c_prev + step_ticks * tick_int)
            hi_pad = (2 + (i % 4)) * tick_int
            lo_pad = (2 + ((i + 1) % 3)) * tick_int
            h_i = max(o_i, c_i) + hi_pad
            l_i = min(o_i, c_i) - lo_pad
        c_prev = c_i
        is_inv = invalid_idx is not None and i == invalid_idx
        is_gb = gap_break_idx is not None and i == gap_break_idx
        ot = start_ts + i * 1800
        ct = ot + 1800
        bars.append(
            VisibleBar(
                symbol="SYNTH.TEST",
                contract_id="SYNTH.TEST1905",
                segment_id="SYNTH_SEG_001",
                bar_idx_in_segment=i,
                timeframe_minutes=30,
                open_ts=ot,
                close_ts=ct,
                available_at=ct,
                decision_at=ct,
                release_seq="UNKNOWN",
                open_int=None if is_inv else o_i,
                high_int=None if is_inv else h_i,
                low_int=None if is_inv else l_i,
                close_int=None if is_inv else c_i,
                price_scale=PRICE_SCALE,
                tick_size=float(tick_int) / float(PRICE_SCALE),
                valid_ohlc=not is_inv,
                gap_break=is_gb,
                is_placeholder_or_halt=is_inv,
                active_mask=(i >= 620),
                decision_eligible=(i >= 620) and (not is_inv),
                bar_role="ACTIVE_MAIN" if i >= 620 else "OWN_PRE_MAIN_GE2016",
                tick_int=tick_int,
            )
        )
    return bars


def _max_nested_diff(a: Any, b: Any) -> Tuple[float, int]:
    """Recursively compare (Layer A, Layer B, Layer C) returning (max_float_diff, discrete_diff_count)."""
    if a is None and b is None:
        return 0.0, 0
    if (a is None) != (b is None):
        return 0.0, 1
    if isinstance(a, bool) or isinstance(b, bool):
        return 0.0, (0 if (type(a) is bool and type(b) is bool and a == b) else 1)
    if isinstance(a, int) and isinstance(b, int):
        return 0.0, (0 if a == b else 1)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        fa, fb = float(a), float(b)
        if not (math.isfinite(fa) and math.isfinite(fb)):
            return float("inf"), 1
        d = abs(fa - fb)
        return (d, 0) if floats_close(fa, fb, FLOAT_ABS_TOL, FLOAT_REL_TOL) else (d, 1)
    if isinstance(a, str) and isinstance(b, str):
        return 0.0, (0 if a == b else 1)
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a.keys()) != set(b.keys()):
            return 0.0, 1
        mf = 0.0
        dd = 0
        for k in a:
            f_i, d_i = _max_nested_diff(a[k], b[k])
            if f_i > mf:
                mf = f_i
            dd += d_i
        return mf, dd
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return 0.0, 1
        mf = 0.0
        dd = 0
        for x, y in zip(a, b):
            f_i, d_i = _max_nested_diff(x, y)
            if f_i > mf:
                mf = f_i
            dd += d_i
        return mf, dd
    return 0.0, (0 if a == b else 1)


def _strip_directional_event_sign(events: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Strip direction_s (which flips +1 <-> -1) when comparing additive-mirror event streams."""
    out = []
    for ev in events:
        c = dict(ev)
        c.pop("direction_s", None)
        out.append(c)
    return out


def _strip_limit_lock_dir(layer_b: Dict[str, Any]) -> Dict[str, Any]:
    """Under additive mirror, LIMIT_LOCK_UP <-> LIMIT_LOCK_DOWN swaps symmetrically."""
    out = dict(layer_b)
    if "CORE.MARKET_ACTIVITY" in out:
        ma = dict(out["CORE.MARKET_ACTIVITY"])
        ld = ma.get("me_limit_lock_direction")
        if ld == "LIMIT_LOCK_UP":
            ma["me_limit_lock_direction"] = "LIMIT_LOCK_DOWN"
        elif ld == "LIMIT_LOCK_DOWN":
            ma["me_limit_lock_direction"] = "LIMIT_LOCK_UP"
        out["CORE.MARKET_ACTIVITY"] = ma
    return out


def _strip_absolute_price_scale_fields(layer_a: Dict[str, Any]) -> Dict[str, Any]:
    """Remove price-unit fields (atr14_raw, atr14_safe, atr60_raw_computed) when checking dimensionless scale invariance."""
    out = dict(layer_a)
    if "CORE.PRICE_PATH_MINIMAL" in out:
        pp = dict(out["CORE.PRICE_PATH_MINIMAL"])
        pp.pop("atr60_raw_computed", None)
        out["CORE.PRICE_PATH_MINIMAL"] = pp
    if "CORE.MARKET_ACTIVITY" in out:
        ma = dict(out["CORE.MARKET_ACTIVITY"])
        ma.pop("atr14_raw", None)
        ma.pop("atr14_safe", None)
        out["CORE.MARKET_ACTIVITY"] = ma
    return out


def run_e01_e08_deterministic_suite() -> Dict[str, Any]:
    """Execute E01..E08 on deterministic zero-private-data fixtures and return rich verifiable details."""
    cfg = CoreConfig()
    pipe = CorePipeline()
    ctx_long = CausalContext(direction_s=1)
    ctx_short = CausalContext(direction_s=-1)

    gates: Dict[str, Dict[str, Any]] = {}

    # ------------------------------------------------------------------
    # E01: Namespace isolation & forbidden input column / pair rejection
    # ------------------------------------------------------------------
    validate_namespace_disjoint(CORE_MODULES_7)
    disjoint_ok = len(set(CORE_MODULES_7).intersection(set(LEGACY_FSM_IDS_12))) == 0
    forbidden_rejected: Dict[str, bool] = {}
    for col in sorted(FORBIDDEN_INPUT_COLUMNS):
        try:
            validate_input_projection(["symbol", "close_int", col])
            forbidden_rejected[col] = False
        except CoreContractError:
            forbidden_rejected[col] = True

    unauth_pairs_rejected: Dict[str, bool] = {}
    for bad_pair in ((3, 10), (5, 20), (10, 60), (20, 600), (3, 600)):
        try:
            MARelationModule.assert_authorized_pair(bad_pair[0], bad_pair[1])
            unauth_pairs_rejected[f"{bad_pair[0]}_{bad_pair[1]}"] = False
        except CoreContractError:
            unauth_pairs_rejected[f"{bad_pair[0]}_{bad_pair[1]}"] = True

    ma250_rejected = False
    try:
        CoreConfig(ma_periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 250, 600))
    except CoreContractError:
        ma250_rejected = True

    e01_pass = (
        disjoint_ok
        and all(forbidden_rejected.values())
        and all(unauth_pairs_rejected.values())
        and ma250_rejected
    )
    gates["E01"] = {
        "gate_id": "E01",
        "name": "Namespace & Input Projection Isolation",
        "passed": e01_pass,
        "detail": {
            "core_modules_7": list(CORE_MODULES_7),
            "legacy_core_disjoint": disjoint_ok,
            "forbidden_columns_tested": len(forbidden_rejected),
            "forbidden_columns_blocked": sum(1 for v in forbidden_rejected.values() if v),
            "unauthorized_pairs_tested": len(unauth_pairs_rejected),
            "unauthorized_pairs_blocked": sum(1 for v in unauth_pairs_rejected.values() if v),
            "ma250_substitution_blocked": ma250_rejected,
        },
    }

    # ------------------------------------------------------------------
    # E02: Prefix truncation causality (zero lookahead / zero backfill)
    # ------------------------------------------------------------------
    bars_full = make_synthetic_ohlc_bars(660)
    full_out = pipe.run_segment_batch(bars_full, ctx_long, cfg)
    cut_points = (65, 180, 320, 625)
    e02_max_f = 0.0
    e02_disc_diffs = 0
    e02_cut_checks: List[Dict[str, Any]] = []
    for cut in cut_points:
        pref_out = pipe.run_segment_batch(bars_full[: cut + 1], ctx_long, cfg)
        mf, dd = _max_nested_diff(pref_out, full_out[: cut + 1])
        e02_max_f = max(e02_max_f, mf)
        e02_disc_diffs += dd
        e02_cut_checks.append({"cut_idx": cut, "max_float_diff": mf, "discrete_diffs": dd, "passed": dd == 0 and mf <= FLOAT_ABS_TOL})

    gates["E02"] = {
        "gate_id": "E02",
        "name": "Prefix Truncation Zero-Lookahead Causality",
        "passed": e02_disc_diffs == 0 and e02_max_f <= FLOAT_ABS_TOL,
        "detail": {
            "total_bars": len(bars_full),
            "cut_points": list(cut_points),
            "max_float_diff": e02_max_f,
            "discrete_diffs": e02_disc_diffs,
            "cuts": e02_cut_checks,
        },
    }

    # ------------------------------------------------------------------
    # E03: Streaming update() vs Batch exact equivalence
    # ------------------------------------------------------------------
    st = pipe.init_state()
    stream_out = []
    for b in bars_full:
        st, la, lb, lc = pipe.update(st, b, ctx_long, cfg)
        stream_out.append((la, lb, lc))
    e03_mf, e03_dd = _max_nested_diff(stream_out, full_out)
    gates["E03"] = {
        "gate_id": "E03",
        "name": "Streaming update() vs Batch Exact Equivalence",
        "passed": e03_dd == 0 and e03_mf <= FLOAT_ABS_TOL,
        "detail": {
            "bars_checked": len(bars_full),
            "max_float_diff": e03_mf,
            "discrete_diffs": e03_dd,
        },
    }

    # ------------------------------------------------------------------
    # E04: Additive Long/Short Mirror Symmetry (O'=2P-O, H'=2P-L, L'=2P-H, C'=2P-C, s'=-s)
    # ------------------------------------------------------------------
    pivot_int = 100000000
    bars_mirror = additive_mirror_bars(bars_full, pivot_int)
    mirror_out = pipe.run_segment_batch(bars_mirror, ctx_short, cfg)
    e04_mf = 0.0
    e04_dd = 0
    for (la1, lb1, lc1), (la2, lb2, lc2) in zip(full_out, mirror_out):
        f1, d1 = _max_nested_diff(la1, la2)
        f2, d2 = _max_nested_diff(lb1, _strip_limit_lock_dir(lb2))
        f3, d3 = _max_nested_diff(_strip_directional_event_sign(lc1), _strip_directional_event_sign(lc2))
        e04_mf = max(e04_mf, f1, f2, f3)
        e04_dd += d1 + d2 + d3
    gates["E04"] = {
        "gate_id": "E04",
        "name": "Additive Long/Short Mirror Symmetry",
        "passed": e04_dd == 0 and e04_mf <= FLOAT_ABS_TOL,
        "detail": {
            "pivot_int": pivot_int,
            "bars_checked": len(bars_full),
            "max_float_diff": e04_mf,
            "discrete_diffs": e04_dd,
        },
    }

    # ------------------------------------------------------------------
    # E05: Positive Scale Invariance (lambda in {3, 7, 100})
    # ------------------------------------------------------------------
    scale_factors = (3, 7, 100)
    e05_checks: List[Dict[str, Any]] = []
    e05_mf = 0.0
    e05_dd = 0
    for lam in scale_factors:
        scaled_bars = scale_bars_exact(bars_full, lam)
        scaled_out = pipe.run_segment_batch(scaled_bars, ctx_long, cfg)
        smf = 0.0
        sdd = 0
        for (la1, lb1, lc1), (la2, lb2, lc2) in zip(full_out, scaled_out):
            f1, d1 = _max_nested_diff(_strip_absolute_price_scale_fields(la1), _strip_absolute_price_scale_fields(la2))
            # Exclude raw integer numerators d_int/b_int/g_int/dg_int which scale linearly by lambda
            lb1_s = dict(lb1)
            lb2_s = dict(lb2)
            lb1_s["CORE.MA_KINEMATICS"] = {k: v for k, v in lb1["CORE.MA_KINEMATICS"].items() if k not in ("d_int", "b_int")}
            lb2_s["CORE.MA_KINEMATICS"] = {k: v for k, v in lb2["CORE.MA_KINEMATICS"].items() if k not in ("d_int", "b_int")}
            lb1_s["CORE.MA_RELATION"] = {k: v for k, v in lb1["CORE.MA_RELATION"].items() if k not in ("g_int", "dg_int")}
            lb2_s["CORE.MA_RELATION"] = {k: v for k, v in lb2["CORE.MA_RELATION"].items() if k not in ("g_int", "dg_int")}
            f2, d2 = _max_nested_diff(lb1_s, lb2_s)
            f3, d3 = _max_nested_diff(lc1, lc2)
            smf = max(smf, f1, f2, f3)
            sdd += d1 + d2 + d3
        e05_mf = max(e05_mf, smf)
        e05_dd += sdd
        e05_checks.append({"factor": lam, "max_float_diff": smf, "discrete_diffs": sdd, "passed": sdd == 0 and smf <= FLOAT_ABS_TOL})

    gates["E05"] = {
        "gate_id": "E05",
        "name": "Positive Scale Invariance (3x, 7x, 100x)",
        "passed": e05_dd == 0 and e05_mf <= FLOAT_ABS_TOL,
        "detail": {
            "factors": list(scale_factors),
            "max_float_diff": e05_mf,
            "discrete_diffs": e05_dd,
            "checks": e05_checks,
        },
    }

    # ------------------------------------------------------------------
    # E06: R14-R16 Small-Integer Counterexample Suite (22 exact deterministic cases)
    # ------------------------------------------------------------------
    e06_cases: List[Dict[str, Any]] = []

    # CE01: R15-B all 9 cells
    mapped_9 = {f"({dv}, {bv})": classify_r15b(dv, bv) for dv in (-1, 0, 1) for bv in (-1, 0, 1)}
    e06_cases.append({"case_id": "CE01_R15B_ALL_9_CELLS_EXACT", "passed": len(set(mapped_9.values())) == 9 and "UNKNOWN" not in mapped_9.values(), "detail": {"mapped_cells": mapped_9}})

    # CE02: R15-B UNKNOWN on invalid
    e06_cases.append({"case_id": "CE02_R15B_UNKNOWN_ON_INVALID", "passed": classify_r15b(None, 1) == "UNKNOWN" and classify_r15b(1, None) == "UNKNOWN", "detail": {"none_d": classify_r15b(None, 1), "none_b": classify_r15b(1, None)}})

    # CE03: R15-B additive mirror
    c_ce3 = [100, 102, 101, 103, 109]
    c_ce3_m = [2000 - x for x in c_ce3]
    d_l = c_ce3[4] - c_ce3[1]
    b_l = d_l - (c_ce3[3] - c_ce3[0])
    d_s = -(c_ce3_m[4] - c_ce3_m[1])
    b_s = d_s - (-(c_ce3_m[3] - c_ce3_m[0]))
    e06_cases.append({"case_id": "CE03_R15B_ADDITIVE_MIRROR_EXACT", "passed": d_l == d_s == 7 and b_l == b_s == 4 and classify_r15b(d_l, b_l) == "POS_ACCELERATING", "detail": {"d_long": d_l, "d_short": d_s, "b_long": b_l, "b_short": b_s, "state": classify_r15b(d_l, b_l)}})

    # CE04: R15-A all 7 states
    r15a_cases = [
        (5, 0, "ACTIVE_DOMINANT"),
        (5, -2, "ACTIVE_DOMINANT"),
        (3, 4, "CO_DRIVEN"),
        (0, 5, "PASSIVE_ROLLOFF_ONLY"),
        (-1, 6, "PASSIVE_ROLLOFF_ONLY"),
        (2, -2, "COUNTERACTED_ACTIVE_POS"),
        (2, -5, "COUNTERACTED_ACTIVE_POS"),
        (-2, 2, "COUNTERACTED_ACTIVE_NEG"),
        (-5, 2, "COUNTERACTED_ACTIVE_NEG"),
        (0, 0, "NON_RECOVERING"),
        (-3, -1, "NON_RECOVERING"),
        (None, 3, "UNKNOWN"),
    ]
    r15a_ok = all(classify_r15a(iv, rv) == exp for iv, rv, exp in r15a_cases)
    e06_cases.append({"case_id": "CE04_R15A_ALL_7_STATES_EXACT", "passed": r15a_ok, "detail": {"cases_checked": len(r15a_cases)}})

    # CE05: Counteracted distinction
    c_pos = classify_r15a(3, -5)
    c_neg = classify_r15a(-5, 3)
    e06_cases.append({"case_id": "CE05_R15A_COUNTERACTED_DISTINCTION", "passed": c_pos == "COUNTERACTED_ACTIVE_POS" and c_neg == "COUNTERACTED_ACTIVE_NEG" and c_pos != c_neg, "detail": {"active_pos_suppressed": c_pos, "active_neg_overwhelms_rolloff": c_neg}})

    # CE06: Passive rolloff echo
    e06_cases.append({"case_id": "CE06_R15A_PASSIVE_ROLLOFF_ECHO", "passed": classify_r15a(-1, 6) == "PASSIVE_ROLLOFF_ONLY", "detail": {"i_num": -1, "r_num": 6, "t_num": 5, "state": classify_r15a(-1, 6)}})

    # CE07: 1-bar algebraic identity
    c_ce7 = [10, 13, 12, 14, 13]
    a_ce7 = 2.0
    n_ce7 = 3
    i_1 = (c_ce7[4] - c_ce7[3]) / (n_ce7 * a_ce7)
    r_1 = -(c_ce7[1] - c_ce7[0]) / (n_ce7 * a_ce7)
    t_1 = i_1 + r_1
    ma_t = sum(c_ce7[2:5]) / 3.0
    ma_t1 = sum(c_ce7[1:4]) / 3.0
    ma_t2 = sum(c_ce7[0:3]) / 3.0
    d2_direct = ((ma_t - ma_t1) - (ma_t1 - ma_t2)) / a_ce7
    err_ce7 = abs(t_1 - d2_direct)
    e06_cases.append({"case_id": "CE07_IDENTITY_1BAR_CONTRIBUTION", "passed": err_ce7 <= FLOAT_ABS_TOL, "detail": {"I": i_1, "R": r_1, "T": t_1, "direct_d2_over_A": d2_direct, "abs_err": err_ce7}})

    # CE08-CE12: R14 running trough tie-break, mirror, unsigned bug refutation, k=0, incomplete history
    c_r14 = [100, 105, 102, 103, 100, 99, 98, 106]
    # n=3: D_3 at j=3..7 -> j=3: +3, j=4: -5, j=5: -3, j=6: -5 (TIE -> max argmin t*=6!), j=7: +6
    # At t=7, k=1: i_num = 106-98 = +8, r_num = -(100-103) = +3, t_num = +11 -> CO_DRIVEN!
    r14_tie = evaluate_r14_running_trough(c_int=c_r14, n_p=3, s=1, s0=3, t=7, atr60_scaled=2.0)
    e06_cases.append({"case_id": "CE08_R14_TIE_BREAK_MAX_ARGMIN", "passed": r14_tie["t_star"] == 6 and r14_tie["window_length"] == 1 and r14_tie["contribution_regime_state"] == "CO_DRIVEN" and r14_tie["recovery_window_state"] == "RECOVERING_FROM_TROUGH", "detail": r14_tie})

    c_r14_m = [2000 - x for x in c_r14]
    r14_short = evaluate_r14_running_trough(c_int=c_r14_m, n_p=3, s=-1, s0=3, t=7, atr60_scaled=2.0)
    e06_cases.append({"case_id": "CE09_R14_DIRECTED_SIGN_S_MIRROR", "passed": r14_tie == r14_short, "detail": {"long": r14_tie, "short_mirror": r14_short}})

    # Unsigned bug refutation on mirrored short series: unsigned min(c'[j]-c'[j-3]) selects j=7 (-6) instead of j=6 (+5)!
    min_unsigned = min(c_r14_m[j] - c_r14_m[j - 3] for j in range(3, 8))
    wrong_t_star = max(j for j in range(3, 8) if (c_r14_m[j] - c_r14_m[j - 3]) == min_unsigned)
    e06_cases.append({"case_id": "CE10_R14_UNSIGNED_TROUGH_BUG_REFUTED", "passed": r14_short["t_star"] == 6 and wrong_t_star == 7, "detail": {"correct_signed_t_star": r14_short["t_star"], "wrong_unsigned_t_star": wrong_t_star}})

    r14_k0 = evaluate_r14_running_trough(c_int=c_r14, n_p=3, s=1, s0=3, t=6, atr60_scaled=2.0)
    e06_cases.append({"case_id": "CE11_R14_K_EQ_0_AT_RUNNING_TROUGH", "passed": r14_k0["window_length"] == 0 and r14_k0["recovery_window_state"] == "AT_RUNNING_TROUGH" and r14_k0["active_k_contribution"] == 0.0 and r14_k0["rolloff_k_contribution"] == 0.0 and r14_k0["total_k_recovery"] == 0.0, "detail": r14_k0})

    r14_inc1 = evaluate_r14_running_trough(c_int=c_r14, n_p=3, s=1, s0=2, t=7, atr60_scaled=2.0)
    r14_inc2 = evaluate_r14_running_trough(c_int=c_r14, n_p=3, s=1, s0=3, t=7, atr60_scaled=2.0, valid_mask=[True, False, True, True, True, True, True, True])
    e06_cases.append({"case_id": "CE12_R14_INCOMPLETE_HISTORY_UNKNOWN", "passed": r14_inc1["recovery_window_state"] == "UNKNOWN" and r14_inc2["recovery_window_state"] == "UNKNOWN", "detail": {"s0_lt_n": r14_inc1["recovery_window_state"], "invalid_gap_in_span": r14_inc2["recovery_window_state"]}})

    # CE13: k-bar telescope identity on shared A_t (A_t=2.0 != A_{t-k}=5.0, non-zero slope at t-k)
    c_ce13 = [10, 12, 11, 13, 14, 16]
    ik_13 = (c_ce13[5] - c_ce13[3]) / (3.0 * 2.0)
    rk_13 = -(c_ce13[2] - c_ce13[0]) / (3.0 * 2.0)
    tk_13 = ik_13 + rk_13
    rhs_13 = ((c_ce13[5] - c_ce13[2]) / 3.0 - (c_ce13[3] - c_ce13[0]) / 3.0) / 2.0
    wrong_dv_13 = ((c_ce13[5] - c_ce13[2]) / (3.0 * 2.0)) - ((c_ce13[3] - c_ce13[0]) / (3.0 * 5.0))
    e06_cases.append({"case_id": "CE13_IDENTITY_KBAR_TELESCOPE_SHARED_AT", "passed": abs(tk_13 - rhs_13) <= FLOAT_ABS_TOL and abs(tk_13 - wrong_dv_13) > 0.05, "detail": {"T_k": tk_13, "rhs_tele": rhs_13, "abs_err": abs(tk_13 - rhs_13), "wrong_delta_v_with_atr_drift": wrong_dv_13}})

    # Helper to run small-int R16 pair (3, 5) via exact G_int formula on synthetic closes
    def _run_small_r16(closes: Sequence[int], a: int, b: int, s_dir: int) -> List[Dict[str, Any]]:
        prev_side = 0
        touch_dur = 0
        prev_g: Optional[int] = None
        cc = 0
        trc = 0
        out_rows: List[Dict[str, Any]] = []
        for idx in range(len(closes)):
            if idx < b - 1:
                out_rows.append({"t": idx, "g_int": None, "state": "UNKNOWN", "event": "NONE", "previous_nonzero_side": prev_side, "touch_duration": touch_dur, "cross_count": cc, "touch_return_count": trc})
                continue
            sa = sum(closes[idx - a + 1 : idx + 1])
            sb = sum(closes[idx - b + 1 : idx + 1])
            g = s_dir * (b * sa - a * sb)
            dg = None if prev_g is None else (g - prev_g)
            st_r = classify_r16_relation(g, dg)
            ev = "NONE"
            if g == 0:
                touch_dur += 1
            elif g > 0:
                if prev_side == -1:
                    ev = "CROSS_TO_ORDERED"
                    cc += 1
                elif prev_side == 1 and prev_g == 0:
                    ev = "TOUCH_RETURN_ORDERED"
                    trc += 1
                prev_side = 1
                touch_dur = 0
            else:
                if prev_side == 1:
                    ev = "CROSS_TO_INVERTED"
                    cc += 1
                elif prev_side == -1 and prev_g == 0:
                    ev = "TOUCH_RETURN_INVERTED"
                    trc += 1
                prev_side = -1
                touch_dur = 0
            prev_g = g
            out_rows.append({"t": idx, "g_int": g, "state": st_r, "event": ev, "previous_nonzero_side": prev_side, "touch_duration": touch_dur, "cross_count": cc, "touch_return_count": trc})
        return out_rows

    # CE14: Cross via TOUCH (- -> 0 -> +)
    r16_14 = _run_small_r16([12, 10, 10, 10, 15], 2, 3, 1)
    e06_cases.append({"case_id": "CE14_R16_CROSS_VIA_TOUCH", "passed": r16_14[2]["g_int"] == -4 and r16_14[3]["g_int"] == 0 and r16_14[4]["g_int"] == 5 and r16_14[4]["event"] == "CROSS_TO_ORDERED" and r16_14[4]["cross_count"] == 1 and r16_14[4]["touch_return_count"] == 0, "detail": {"t2": r16_14[2], "t3": r16_14[3], "t4": r16_14[4]}})

    # CE15: Touch return ORDERED (+ -> 0 -> +), cross_count == 0
    r16_15 = _run_small_r16([4, 10, 10, 10, 12], 2, 3, 1)
    e06_cases.append({"case_id": "CE15_R16_TOUCH_RETURN_NOT_CROSS", "passed": r16_15[2]["g_int"] == 12 and r16_15[3]["g_int"] == 0 and r16_15[4]["g_int"] == 2 and r16_15[4]["event"] == "TOUCH_RETURN_ORDERED" and r16_15[4]["cross_count"] == 0 and r16_15[4]["touch_return_count"] == 1, "detail": {"t2": r16_15[2], "t3": r16_15[3], "t4": r16_15[4]}})

    # CE16: Touch return INVERTED (- -> 0 -> -), cross_count == 0
    r16_16 = _run_small_r16([16, 10, 10, 10, 8], 2, 3, 1)
    e06_cases.append({"case_id": "CE16_R16_TOUCH_RETURN_INVERTED_SYMMETRIC", "passed": r16_16[2]["g_int"] == -12 and r16_16[3]["g_int"] == 0 and r16_16[4]["g_int"] == -2 and r16_16[4]["event"] == "TOUCH_RETURN_INVERTED" and r16_16[4]["cross_count"] == 0 and r16_16[4]["touch_return_count"] == 1, "detail": {"t2": r16_16[2], "t3": r16_16[3], "t4": r16_16[4]}})

    # CE17: Initial zero side emits NO cross
    r16_17 = _run_small_r16([10, 10, 10, 13], 2, 3, 1)
    e06_cases.append({"case_id": "CE17_R16_INIT_ZERO_SIDE_NO_FAKE_CROSS", "passed": r16_17[2]["previous_nonzero_side"] == 0 and r16_17[3]["event"] == "NONE" and r16_17[3]["previous_nonzero_side"] == 1 and r16_17[3]["cross_count"] == 0, "detail": {"t2": r16_17[2], "t3": r16_17[3]}})

    # CE18: Cross bar rejects abs gap diff (-10 -> +2)
    st_18 = classify_r16_relation(2, 2 - (-10))
    e06_cases.append({"case_id": "CE18_R16_CROSS_BAR_REJECTS_ABS_GAP_DIFF", "passed": st_18 == "ORDERED_WIDENING", "detail": {"t2_g": -10, "t3_g": 2, "signed_dg": 12, "naive_abs_diff": abs(2) - abs(-10), "state": st_18}})

    # CE19: Exact integer zero (no float ghost cross)
    c_19 = [100001] * 60
    g_19 = 60 * sum(c_19[-3:]) - 3 * sum(c_19)
    e06_cases.append({"case_id": "CE19_R16_EXACT_INT_ZERO_NO_FLOAT_GHOST", "passed": g_19 == 0 and classify_r16_relation(g_19, 0) == "TOUCH", "detail": {"g_int": g_19, "state": classify_r16_relation(g_19, 0)}})

    # CE20: 5-state roundtrip append-only + clock inequality + query_events_asof
    d_seq = [{3: 5}, {3: 3}, {3: 0}, {3: -2}, {3: 4}, {3: -1}, {3: 6}]
    ts_seq = [1000 + 1800 * i for i in range(len(d_seq))]
    # Track bar-by-bar states via reconstruct_window_from_causal_s0
    states_trace = []
    for end_i in range(len(d_seq)):
        rec = reconstruct_window_from_causal_s0(
            d_int_by_bar=d_seq,
            close_ts_by_bar=ts_seq,
            available_at_by_bar=ts_seq,
            s0=0,
            t=end_i,
            direction_s=1,
            periods=(3,),
        )
        states_trace.append(rec["lifecycle_states"][3])
    full_rec = reconstruct_window_from_causal_s0(
        d_int_by_bar=d_seq,
        close_ts_by_bar=ts_seq,
        available_at_by_bar=ts_seq,
        s0=0,
        t=len(d_seq) - 1,
        direction_s=1,
        periods=(3,),
    )
    asof_mid = query_events_asof(full_rec["events"], ts_seq[4])
    ce20_ok = (
        states_trace
        == [
            "NEVER_WEAK",
            "NEVER_WEAK",
            "WEAK_UNRECOVERED",
            "WEAK_UNRECOVERED",
            "RECOVERED",
            "RECOVERED_THEN_FAILED",
            "RECOVERED",
        ]
        and len(full_rec["events"]) == 4
        and len(asof_mid) == 2
        and full_rec["events"][-1]["roundtrip_cycle_index"] == 2
    )
    e06_cases.append({"case_id": "CE20_TEMPORAL_5STATE_ROUNDTRIP_APPEND_ONLY", "passed": ce20_ok, "detail": {"states_trace": states_trace, "event_count": len(full_rec["events"]), "asof_mid_count": len(asof_mid), "final_roundtrip_cycle": full_rec["events"][-1]["roundtrip_cycle_index"]}})

    # CE21: 11-column single-bar active rank-1 collinearity
    la_last = full_out[-1][0]
    sci = la_last["CORE.PRICE_PATH_MINIMAL"]["signed_close_increment"]
    act1_map = la_last["CORE.MA_CONTRIBUTION"]["active_1bar_contribution"]
    max_rank1_res = max(abs(float(n_p) * float(act1_map[n_p]) - float(sci)) for n_p in MA_PERIODS_11)
    e06_cases.append({"case_id": "CE21_IDENTITY_ACTIVE_1BAR_RANK1_COLLINEARITY", "passed": max_rank1_res <= FLOAT_ABS_TOL, "detail": {"true_linear_dof": 1, "max_collinearity_residual": max_rank1_res, "ma_periods": list(MA_PERIODS_11)}})

    # CE22: Positive 7x scale invariance spot check
    sc7_check = next(c for c in e05_checks if c["factor"] == 7)
    e06_cases.append({"case_id": "CE22_IDENTITY_SCALE_INVARIANCE_7X", "passed": sc7_check["passed"], "detail": {"max_abs_err": sc7_check["max_float_diff"]}})

    gates["E06"] = {
        "gate_id": "E06",
        "name": "R14-R16 Small-Integer Boundary & Counterexample Suite (22/22)",
        "passed": all(c["passed"] for c in e06_cases),
        "detail": {
            "total_cases": len(e06_cases),
            "passed_cases": sum(1 for c in e06_cases if c["passed"]),
            "cases": e06_cases,
        },
    }

    # ------------------------------------------------------------------
    # E07: Four Exact Algebraic Identities across full synthetic segment (660 bars)
    # ------------------------------------------------------------------
    id1_max_err = 0.0  # I_{n,t} + R_{n,t} == acceleration_atr_raw
    id2_max_err = 0.0  # k-bar telescoping on shared A_t (fixed k=5)
    id3_max_err = 0.0  # n * I_{n,t} == signed_close_increment (rank-1)
    id4_max_err = 0.0  # V_n(t) == n * v_n(t) & A_n^scaled == n * a_n

    ctx_k5 = CausalContext(direction_s=1, anchor_mode="FIXED_CAUSAL_K", fixed_k=5)
    k5_out = pipe.run_segment_batch(bars_full, ctx_k5, cfg)

    for idx in range(620, len(bars_full)):
        la = full_out[idx][0]
        la_k5 = k5_out[idx][0]
        sci_i = la["CORE.PRICE_PATH_MINIMAL"]["signed_close_increment"]
        atr60_i = la["CORE.PRICE_PATH_MINIMAL"]["atr60_raw_computed"]
        assert sci_i is not None and atr60_i is not None
        for n_p in MA_PERIODS_11:
            v_raw = la["CORE.MA_KINEMATICS"]["slope_atr_raw"][n_p]
            v_p30 = la["CORE.MA_KINEMATICS"]["velocity_pool30"][n_p]
            a_raw = la["CORE.MA_KINEMATICS"]["acceleration_atr_raw"][n_p]
            a_sc = la["CORE.MA_KINEMATICS"]["acceleration_period_scaled"][n_p]
            i1 = la["CORE.MA_CONTRIBUTION"]["active_1bar_contribution"][n_p]
            r1 = la["CORE.MA_CONTRIBUTION"]["rolloff_1bar_contribution"][n_p]
            t1 = la["CORE.MA_CONTRIBUTION"]["total_1bar_change"][n_p]
            assert v_raw is not None and v_p30 is not None and a_raw is not None and a_sc is not None
            assert i1 is not None and r1 is not None and t1 is not None
            id1_max_err = max(id1_max_err, abs((i1 + r1) - a_raw), abs(t1 - a_raw))
            id3_max_err = max(id3_max_err, abs(float(n_p) * i1 - sci_i))
            id4_max_err = max(id4_max_err, abs(v_p30 - float(n_p) * v_raw), abs(a_sc - float(n_p) * a_raw))

            ik = la_k5["CORE.MA_CONTRIBUTION"]["active_k_contribution"][n_p]
            rk = la_k5["CORE.MA_CONTRIBUTION"]["rolloff_k_contribution"][n_p]
            tk = la_k5["CORE.MA_CONTRIBUTION"]["total_k_recovery"][n_p]
            if ik is not None and rk is not None and tk is not None:
                # Direct telescoping RHS using shared A_t = atr60_i * PRICE_SCALE
                ci_t = bars_full[idx].close_int
                ci_tn = bars_full[idx - n_p].close_int
                ci_tk = bars_full[idx - 5].close_int
                ci_tnk = bars_full[idx - 5 - n_p].close_int
                assert ci_t is not None and ci_tn is not None and ci_tk is not None and ci_tnk is not None
                rhs = float((ci_t - ci_tn) - (ci_tk - ci_tnk)) / (float(n_p) * atr60_i * float(PRICE_SCALE))
                id2_max_err = max(id2_max_err, abs((ik + rk) - rhs), abs(tk - rhs))

    # Also verify P2 whole-bar joint permutation invariance vs single-channel shuffle rejection
    p2_channels = ("V3", "V5", "V20", "G3_5")
    p2_hist = []
    for idx in range(630, 645):
        la = full_out[idx][0]
        p2_hist.append(
            {
                "V3": la["CORE.MA_KINEMATICS"]["velocity_pool30"][3],
                "V5": la["CORE.MA_KINEMATICS"]["velocity_pool30"][5],
                "V20": la["CORE.MA_KINEMATICS"]["velocity_pool30"][20],
                "G3_5": la["CORE.MA_RELATION"]["gap_atr"][(3, 5)],
            }
        )
    # Inject a whole-bar missing mask row to verify missing masks move with their bar
    p2_hist[3] = {"V3": None, "V5": None, "V20": None, "G3_5": None}
    la_term = full_out[645][0]
    p2_term = {
        "V3": la_term["CORE.MA_KINEMATICS"]["velocity_pool30"][3],
        "V5": la_term["CORE.MA_KINEMATICS"]["velocity_pool30"][5],
        "V20": la_term["CORE.MA_KINEMATICS"]["velocity_pool30"][20],
        "G3_5": la_term["CORE.MA_RELATION"]["gap_atr"][(3, 5)],
    }
    p2_check = UnorderedControlP2.verify_rejects_single_channel_shuffle(
        p2_hist,
        p2_term,
        p2_channels,
        [("V3", "V5"), ("V3", "G3_5"), ("V5", "V20")],
    )

    e07_pass = (
        id1_max_err <= FLOAT_ABS_TOL
        and id2_max_err <= FLOAT_ABS_TOL
        and id3_max_err <= FLOAT_ABS_TOL
        and id4_max_err <= FLOAT_ABS_TOL
        and sc7_check["passed"]
        and p2_check["joint_permutation_bit_exact"]
        and p2_check["single_channel_shuffle_breaks_joint_coupling"]
    )
    gates["E07"] = {
        "gate_id": "E07",
        "name": "Four Exact Algebraic Identities + Rank-1 + P2 Joint Permutation",
        "passed": e07_pass,
        "detail": {
            "identity_1bar_max_err": id1_max_err,
            "identity_kbar_telescope_max_err": id2_max_err,
            "identity_rank1_active_max_err": id3_max_err,
            "identity_dual_velocity_scale_max_err": id4_max_err,
            "identity_scale_7x_max_err": sc7_check["max_float_diff"],
            "single_bar_active_rank_disclosure": SINGLE_BAR_ACTIVE_RANK_DISCLOSURE,
            "p2_joint_permutation_check": p2_check,
        },
    }

    # ------------------------------------------------------------------
    # E08: Warmup Ladder, gap_break Reset, Zero-ATR Lock, Non-Gating Fan, 8 UNKNOWN_*
    # ------------------------------------------------------------------
    # 8a. Warmup exact edges on clean series
    # MA3 slope ready at idx=3 (streak=4), accel/9-cell at idx=4 (streak=5), continuous needs streak>=61 (idx>=60)
    w_checks = {
        "ma3_d_int_none_at_idx2": full_out[2][1]["CORE.MA_KINEMATICS"]["d_int"][3] is None,
        "ma3_d_int_valid_at_idx3": full_out[3][1]["CORE.MA_KINEMATICS"]["d_int"][3] is not None,
        "ma3_sign_unknown_at_idx3": full_out[3][1]["CORE.MA_KINEMATICS"]["kinematics_sign_state"][3] == "UNKNOWN",
        "ma3_sign_valid_at_idx4": full_out[4][1]["CORE.MA_KINEMATICS"]["kinematics_sign_state"][3] != "UNKNOWN",
        "atr60_none_at_idx59": full_out[59][0]["CORE.PRICE_PATH_MINIMAL"]["atr60_raw_computed"] is None,
        "atr60_valid_at_idx60": full_out[60][0]["CORE.PRICE_PATH_MINIMAL"]["atr60_raw_computed"] is not None,
        "fan_non_gating_l0_ready_when_l4_unknown_at_idx60": (
            full_out[60][1]["CORE.FAN_STRUCTURE"]["fan_layer_coverage_state"]["L0"] == "READY"
            and full_out[60][1]["CORE.FAN_STRUCTURE"]["fan_layer_coverage_state"]["L4"] == "UNKNOWN"
        ),
        "ma600_d_int_none_at_idx599": full_out[599][1]["CORE.MA_KINEMATICS"]["d_int"][600] is None,
        "ma600_d_int_valid_at_idx600": full_out[600][1]["CORE.MA_KINEMATICS"]["d_int"][600] is not None,
        "me_bg_none_at_idx83": full_out[83][0]["CORE.MARKET_ACTIVITY"]["me_bg"] is None,
        "me_bg_valid_at_idx84": full_out[84][0]["CORE.MARKET_ACTIVITY"]["me_bg"] is not None,
    }

    # 8b. gap_break reset at idx=120
    bars_gb = make_synthetic_ohlc_bars(190, gap_break_idx=120)
    gb_out = pipe.run_segment_batch(bars_gb, ctx_long, cfg)
    w_checks["gap_break_resets_streak_to_1_at_idx120"] = gb_out[120][1]["CORE.PRICE_PATH_MINIMAL"]["streak_valid"] == 1
    w_checks["gap_break_sets_ma3_unknown_at_idx120"] = gb_out[120][1]["CORE.MA_KINEMATICS"]["kinematics_sign_state"][3] == "UNKNOWN"
    w_checks["gap_break_reason_tagged"] = gb_out[120][1]["CORE.MA_KINEMATICS"]["unknown_reason"][3] == "UNKNOWN_GAP_BREAK_RESET"
    w_checks["gap_break_recovers_atr60_at_idx180"] = (
        gb_out[179][0]["CORE.PRICE_PATH_MINIMAL"]["atr60_raw_computed"] is None
        and gb_out[180][0]["CORE.PRICE_PATH_MINIMAL"]["atr60_raw_computed"] is not None
    )

    # 8c. Invalid/placeholder bar at idx=90
    bars_inv = make_synthetic_ohlc_bars(100, invalid_idx=90)
    inv_out = pipe.run_segment_batch(bars_inv, ctx_long, cfg)
    w_checks["invalid_bar_maps_to_unknown_invalid"] = (
        inv_out[90][1]["CORE.MA_KINEMATICS"]["kinematics_sign_state"][3] == "UNKNOWN"
        and inv_out[90][1]["CORE.MA_KINEMATICS"]["unknown_reason"][3] == "UNKNOWN_INVALID_OHLC_OR_PLACEHOLDER"
    )

    # 8d. Zero-TR flat span (idx 10..80 -> 71 identical bars => sum_tr60 == 0 at idx=75)
    bars_zero = make_synthetic_ohlc_bars(90, flat_zero_tr_span=(10, 80))
    zero_out = pipe.run_segment_batch(bars_zero, ctx_long, cfg)
    w_checks["zero_atr_returns_null_not_inf_at_idx75"] = (
        zero_out[75][0]["CORE.MA_KINEMATICS"]["velocity_pool30"][3] is None
        and zero_out[75][1]["CORE.MA_KINEMATICS"]["unknown_reason"][3] == "UNKNOWN_ZERO_ATR_DENOMINATOR"
    )
    w_checks["all_8_unknown_reasons_registered"] = len(UNKNOWN_REASONS_8) == 8

    # Compact verifiable snapshot of bars_full[650] for verify.py independent recomputation
    b650_la, b650_lb, _ = full_out[650]
    bar650_snapshot = {
        "bar_idx": 650,
        "velocity_pool30": {str(p): b650_la["CORE.MA_KINEMATICS"]["velocity_pool30"][p] for p in MA_PERIODS_11},
        "slope_atr_raw": {str(p): b650_la["CORE.MA_KINEMATICS"]["slope_atr_raw"][p] for p in MA_PERIODS_11},
        "kinematics_sign_state": {str(p): b650_lb["CORE.MA_KINEMATICS"]["kinematics_sign_state"][p] for p in MA_PERIODS_11},
        "contribution_regime_state": {str(p): b650_lb["CORE.MA_CONTRIBUTION"]["contribution_regime_state"][p] for p in MA_PERIODS_11},
        "gap_atr": {f"{a}_{b}": b650_la["CORE.MA_RELATION"]["gap_atr"][(a, b)] for a, b in AUTHORIZED_ADJACENT_PAIRS_10},
        "opening_velocity_atr": {f"{a}_{b}": b650_la["CORE.MA_RELATION"]["opening_velocity_atr"][(a, b)] for a, b in AUTHORIZED_ADJACENT_PAIRS_10},
        "pair_relation_state": {f"{a}_{b}": b650_lb["CORE.MA_RELATION"]["pair_relation_state"][(a, b)] for a, b in AUTHORIZED_ADJACENT_PAIRS_10},
        "temporal_lifecycle_state": {str(p): b650_lb["CORE.TEMPORAL_EVENTS"]["temporal_lifecycle_state"][p] for p in MA_PERIODS_11},
        "fan_layer_coverage_state": dict(b650_lb["CORE.FAN_STRUCTURE"]["fan_layer_coverage_state"]),
        "signed_close_increment": b650_la["CORE.PRICE_PATH_MINIMAL"]["signed_close_increment"],
        "efficiency_ratio_10": b650_la["CORE.PRICE_PATH_MINIMAL"]["efficiency_ratio"][10],
        "me_activity_state": b650_lb["CORE.MARKET_ACTIVITY"]["me_activity_state"],
    }

    gates["E08"] = {
        "gate_id": "E08",
        "name": "Warmup Ladder, gap_break Reset, Zero-ATR & 8 UNKNOWN_* Reasons",
        "passed": all(w_checks.values()),
        "detail": {
            "checks": w_checks,
            "unknown_taxonomy_8": list(UNKNOWN_REASONS_8),
            "deterministic_bar650_snapshot": bar650_snapshot,
        },
    }

    return gates
