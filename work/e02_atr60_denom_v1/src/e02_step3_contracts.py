"""Pure-Stdlib Step 3 Governance & Scientific Verdict Contracts for E02 (`WO-R2-ATR60-02 A` · Path 1A).

Zero third-party dependencies (pure Python standard library only) so cloud Linux x86_64 can
independently verify all Step 3 `OBS-01b` integer-tick rational `/14` and `/60` boundary arbitrations,
`m=10` Holm-Bonferroni block diagnostics, primary `m=1` scientific verdict rules (`G1 + P1-05 + Right-Tail
+ S2-G1 294w/yr underpowered rule`), and `BLUEPRINT_RC2.md` §10 downstream transition eligibility.
"""

from __future__ import annotations

import math
from decimal import Decimal
from fractions import Fraction
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from e02_contracts import (
    E02ContractError,
    FILL_BRIDGE_G0_STATUS,
    HISTORICAL_INCIDENT_ID,
    PURE_MORPH_BLOCK_NAMES_PURE,
)
from e02_step2_contracts import (
    G1_DELTA_TARGET_LOCKED,
    OBS01B_NARROW_BAND_TOL,
)

AUTHORIZED_STAGE_STEP3 = "STEP_3_SINGLE_SHOT_OUTER_UNBLIND_CLOSURE"
STEP3_REVISION_ID = "E02_STEP3_OUTER_UNBLIND_CLOSURE"
PARENT_STEP2_COMMIT = "62434ca5212607b941dd4940dbafd3926ace77fe"
SEALED_STEP2_REVIEW_ZIP_SHA256 = "8ee896d89d2156db879e151c114f5cc604f13717e34075228aa2f83c9087b601"
SEALED_STEP1_V1_REVIEW_ZIP_SHA256 = "9b69a8287a6c1b97afe16b5962fc2dcd2a4446a228834d226b7ed00ed0eb8ea7"
SEALED_STEP1_REV2_REVIEW_ZIP_SHA256 = "1ecbc69551daec9cd80cf31bf4610755106463f09fac7e91a197f4616f80966c"
SEALED_LOCAL_JOIN_SHA256 = "c40462440ba25e87d31d67c214e2d2465cb94038361adb385279ce09fd837e3c"
SEALED_LOCAL_A2_BLIND_NPZ_SHA256 = "484792c44281b11c0c9e16cd5fd94e1450d4985adea4de8c431e318aa39910f0"

STEP3_BOOTSTRAP_DRAWS: int = 20000
STEP3_BOOT_SEED: int = 20261216
HOLM_BLOCK10_M: int = 10
P1_05_PROXY_THRESHOLD: float = 0.005
P1_05_RETENTION_MIN: float = 0.60
G1_L1O_RETENTION_MIN: float = 0.60
G1_MIN_POSITIVE_YEARS: int = 3
RIGHT_TAIL_TOP_FRAC: float = 0.10
RIGHT_TAIL_ALERT_BUDGET_FRAC: float = 0.30
RIGHT_TAIL_RECALL_DIFF_LB_MIN: float = -0.05
RIGHT_TAIL_RECALL_RETENTION_MIN: float = 0.90

ALLOWED_STEP3_SCIENCE_VERDICTS = frozenset(
    {"REVIEW", "STRONG_EVIDENCE", "STOP_CONFIG", "KNOWLEDGE_ONLY", "HOLD", "INVALID"}
)


def _exact_decimal_fraction(val: float | str) -> Fraction:
    return Fraction(Decimal(str(val)))


def arbitrate_y_obs01b_denom_n(
    *,
    mfe_ticks_int: int,
    sum_tr_n_ticks_int: int,
    denom_n: int,
    tick_size: float | str,
    cost_2t_price: float | str,
    atr_n_f64: float,
    threshold_str: str = "3/2",
    narrow_band_tol: float = OBS01B_NARROW_BAND_TOL,
) -> Dict[str, Any]:
    """OBS-01b exact integer-tick rational boundary arbiter for BOTH `Y14` (`denom_n=14`) and `Y60` (`denom_n=60`).

    Never converts pre-divided `/14` or `/60` float64 ATR back to a Fraction; constructs exact rational
    `atr_q = Fraction(int(sum_tr_n_ticks_int), int(denom_n)) * Fraction(Decimal(str(tick_size)))`.
    """
    if int(denom_n) <= 0 or int(sum_tr_n_ticks_int) <= 0 or float(atr_n_f64) <= 0.0:
        raise E02ContractError(
            "NONPOSITIVE_OBS01B_SCALE",
            f"denom_n={denom_n}, sum_tr_n_ticks={sum_tr_n_ticks_int}, atr_n_f64={atr_n_f64}",
        )

    tk_f = float(tick_size)
    c2_f = float(cost_2t_price)
    ratio_f64 = (float(int(mfe_ticks_int)) * tk_f - c2_f) / float(atr_n_f64)
    thr_f64 = float(Fraction(threshold_str))
    margin_f64 = abs(ratio_f64 - thr_f64)
    y_f64 = 1 if ratio_f64 >= thr_f64 else 0

    in_narrow = margin_f64 <= float(narrow_band_tol)
    if not in_narrow:
        return {
            "denom_n": int(denom_n),
            "y": y_f64,
            "y_f64_raw": y_f64,
            "narrow_band_hit": False,
            "f64_boundary_flipped": False,
            "ratio_f64": ratio_f64,
            "abs_margin_from_1p5": margin_f64,
        }

    tk_q = _exact_decimal_fraction(tick_size)
    c2_q = _exact_decimal_fraction(cost_2t_price)
    mfe_q = Fraction(int(mfe_ticks_int), 1) * tk_q
    atr_q = Fraction(int(sum_tr_n_ticks_int), int(denom_n)) * tk_q
    ratio_q = (mfe_q - c2_q) / atr_q
    thr_q = Fraction(threshold_str)
    y_exact = 1 if ratio_q >= thr_q else 0
    return {
        "denom_n": int(denom_n),
        "y": y_exact,
        "y_f64_raw": y_f64,
        "narrow_band_hit": True,
        "f64_boundary_flipped": y_exact != y_f64,
        "ratio_f64": ratio_f64,
        "exact_rational_ratio_str": f"{ratio_q.numerator}/{ratio_q.denominator}",
        "abs_margin_from_1p5": margin_f64,
    }


def holm_bonferroni_adjust(
    p_values_by_name: Mapping[str, float],
    *,
    alpha: float = 0.05,
    expected_m: int | None = None,
) -> Dict[str, Dict[str, Any]]:
    """Exact deterministic Holm-Bonferroni step-down FWER adjuster (`BLUEPRINT_RC2.md` §4.2 L252).

    Ties in `p` are broken deterministically by item name ASCII ascending.
    """
    items = sorted(((float(p), str(k)) for k, p in p_values_by_name.items()), key=lambda t: (t[0], t[1]))
    m = len(items)
    if expected_m is not None and m != int(expected_m):
        raise E02ContractError("HOLM_FAMILY_SIZE_MISMATCH", f"Expected m={expected_m}, got {m}")
    if m == 0:
        raise E02ContractError("HOLM_EMPTY_FAMILY", "Cannot run Holm-Bonferroni on empty family")

    out: Dict[str, Dict[str, Any]] = {}
    running_max_adj = 0.0
    rejected_chain_alive = True
    for rank_0, (p_raw, name) in enumerate(items):
        if not math.isfinite(p_raw) or p_raw < 0.0 or p_raw > 1.0:
            raise E02ContractError("HOLM_INVALID_P", f"Invalid p={p_raw} for {name}")
        denom = m - rank_0
        thr_step = float(alpha) / float(denom)
        adj_p = min(1.0, max(running_max_adj, p_raw * float(denom)))
        running_max_adj = adj_p
        if rejected_chain_alive and p_raw <= thr_step:
            rej = True
        else:
            rej = False
            rejected_chain_alive = False
        out[name] = {
            "family_m": m,
            "holm_rank": rank_0 + 1,
            "p_raw_one_sided": p_raw,
            "holm_step_threshold": round(thr_step, 8),
            "p_holm_adjusted": round(adj_p, 8),
            "holm_rejected_alpha_0p05": rej,
        }
    return out


def evaluate_e02_step3_science_verdict(
    *,
    calibration_passed: bool,
    boot_valid_95pct_ok: bool,
    mean_4yr_delta_auc: float,
    decision_one_sided_95_bonf_low: float,
    conservative_p_one_sided: float,
    conservative_two_sided_95_high: float,
    conservative_one_sided_95_high: float,
    brier_not_worse: bool,
    n_positive_years: int,
    within_sym_yr_tf_delta_auc: float,
    leave_top1_symbol_retention: float,
    p1_05_strong_proxy_hold: bool,
    p1_05_v1_underfit_flag: bool,
    p1_05_spline_retains_60pct_and_lb_pos: bool,
    p1_05_tree_retains_60pct_and_lb_pos: bool,
    p1_05_within_tf_q5_positive: bool,
    right_tail_passed: bool,
    delta_target: float = G1_DELTA_TARGET_LOCKED,
) -> Dict[str, Any]:
    """Deterministic single-source-of-truth Step 3 primary (`m=1`, `A2 30m Train Y60 -> Eval Y60`) verdict engine.

    Strictly implements `BLUEPRINT_RC2.md` §4.2, §05 E02, `S2-G1` (`294 waves/yr` finite-sample protection),
    and `S3-G1` (both two-sided 95% and one-sided 95% conservative upper bounds disclosed; `STOP_CONFIG` ONLY
    if conservative paired two-sided 95% upper bound `< +0.010`, else `HOLD_UNDERPOWERED_AT_1DELTA_294W`).
    """
    dt = float(delta_target)
    if abs(dt - G1_DELTA_TARGET_LOCKED) > 1e-12:
        raise E02ContractError("DELTA_TARGET_TAMPERED", f"delta_target must stay 0.010, got {dt}")

    null_rejected = bool(
        calibration_passed
        and boot_valid_95pct_ok
        and float(conservative_p_one_sided) <= 0.05
        and float(decision_one_sided_95_bonf_low) > 0.0
    )
    within_stratum_pos = bool(math.isfinite(within_sym_yr_tf_delta_auc) and float(within_sym_yr_tf_delta_auc) > 0.0)
    full_g1_passed = bool(
        null_rejected
        and float(mean_4yr_delta_auc) >= dt
        and bool(brier_not_worse)
        and int(n_positive_years) >= G1_MIN_POSITIVE_YEARS
        and within_stratum_pos
        and float(leave_top1_symbol_retention) >= G1_L1O_RETENTION_MIN
    )
    p1_05_passed = bool(
        (not bool(p1_05_strong_proxy_hold))
        and bool(p1_05_spline_retains_60pct_and_lb_pos)
        and bool(p1_05_tree_retains_60pct_and_lb_pos)
        and bool(p1_05_within_tf_q5_positive)
    )

    two_sided_ub_lt_delta = bool(math.isfinite(conservative_two_sided_95_high) and float(conservative_two_sided_95_high) < dt)
    one_sided_ub_lt_delta = bool(math.isfinite(conservative_one_sided_95_high) and float(conservative_one_sided_95_high) < dt)

    if (not calibration_passed) or (not boot_valid_95pct_ok):
        verdict = "HOLD"
        reason = "HOLD_CALIBRATION_OR_BOOTSTRAP_VALIDITY_NOT_MET"
    elif full_g1_passed:
        if p1_05_strong_proxy_hold:
            verdict = "HOLD"
            reason = "HOLD_STRONG_CONTROL_PROXY_GE_0P005"
        elif not p1_05_passed:
            verdict = "HOLD"
            reason = "HOLD_P1_05_VOL_UNDERFIT_OR_INSUFFICIENT_STRONG_CONTROL_RETENTION"
        elif not right_tail_passed:
            verdict = "HOLD"
            reason = "HOLD_RIGHT_TAIL_PROTECTION_BREACH_OR_WIDE_CI"
        elif float(decision_one_sided_95_bonf_low) > dt:
            verdict = "STRONG_EVIDENCE"
            reason = "STRONG_EVIDENCE_ONE_SIDED_LB_GT_0P010_AND_ALL_GATES_PASSED"
        else:
            verdict = "REVIEW"
            reason = "REVIEW_G1_P1_05_AND_RIGHT_TAIL_ALL_PASSED"
    else:
        if not null_rejected:
            if two_sided_ub_lt_delta:
                verdict = "STOP_CONFIG"
                reason = (
                    "STOP_CONFIG_NULL_NOT_REJECTED_AND_PAIRED_95_UPPER_LT_0P010_AND_V1_UNDERFIT_FLAG"
                    if p1_05_v1_underfit_flag
                    else "STOP_CONFIG_NULL_NOT_REJECTED_AND_PAIRED_95_UPPER_LT_0P010"
                )
            else:
                verdict = "HOLD"
                reason = "HOLD_UNDERPOWERED_AT_1DELTA_294W"
        else:
            if p1_05_strong_proxy_hold:
                verdict = "HOLD"
                reason = "HOLD_STRONG_CONTROL_PROXY_GE_0P005"
            elif two_sided_ub_lt_delta:
                verdict = "STOP_CONFIG"
                reason = "STOP_CONFIG_STATISTICALLY_POS_BUT_PAIRED_95_UPPER_LT_0P010"
            else:
                verdict = "HOLD"
                reason = "HOLD_BELOW_FULL_G1_THRESHOLD_OR_ROBUSTNESS_AND_UPPER_GE_0P010"

    if verdict not in ALLOWED_STEP3_SCIENCE_VERDICTS:
        raise E02ContractError("UNEXPECTED_SCIENCE_VERDICT", verdict)

    return {
        "science_verdict": verdict,
        "science_verdict_reason_code": reason,
        "delta_target_locked": dt,
        "null_rejected_alpha_0p05": null_rejected,
        "full_g1_passed": full_g1_passed,
        "within_sym_yr_tf_positive": within_stratum_pos,
        "p1_05_passed": p1_05_passed,
        "p1_05_v1_underfit_flag": bool(p1_05_v1_underfit_flag),
        "p1_05_strong_proxy_hold": bool(p1_05_strong_proxy_hold),
        "right_tail_passed": bool(right_tail_passed),
        "conservative_two_sided_95_high": float(conservative_two_sided_95_high),
        "conservative_one_sided_95_high": float(conservative_one_sided_95_high),
        "two_sided_95_upper_lt_0p010": two_sided_ub_lt_delta,
        "one_sided_95_upper_lt_0p010": one_sided_ub_lt_delta,
        "upper_bounds_agree_on_0p010": two_sided_ub_lt_delta == one_sided_ub_lt_delta,
    }


def build_blueprint_s10_downstream_matrix(
    *,
    e02_science_verdict: str,
    fill_bridge_g0_status: str = FILL_BRIDGE_G0_STATUS,
) -> List[Dict[str, Any]]:
    """Construct objective `BLUEPRINT_RC2.md` §10 downstream work-order eligibility table (`S3-G3`).

    Note: Per `BLUEPRINT_RC2.md` §05 E02 L349 & §10, even if `E02` yields `STOP_CONFIG` or `HOLD`,
    it NEVER vetoes `E03` (first-passage path test) or independent discovery lines `W20 / U20 / R20 / H20`.
    `A31-A35 / V41` remain hard-blocked while `FILL_BRIDGE_G0` is unsigned; `X20` requires an independent
    path/price increment first; `A1` attachment NEVER triggers tuning/rescue.
    """
    fill_signed = fill_bridge_g0_status == "FILL_BRIDGE_G0_PASS"
    e02_pos = e02_science_verdict in ("REVIEW", "STRONG_EVIDENCE")
    return [
        {
            "work_order": "E03",
            "line": "R2_DENOMINATOR_AND_PATH",
            "eligible_to_apply_after_e02_acceptance": True,
            "status": "ELIGIBLE_TO_APPLY_PENDING_ZPJ_ORDER",
            "blueprint_s10_basis": (
                "BLUEPRINT_RC2 §05 E02 L349 & §10: E02 outcome (whether REVIEW, HOLD, or STOP_CONFIG) NEVER vetoes E03 "
                "WORLD_CLOSE 4-state first-passage path verification; E02+E03 jointly diagnose whether path outperforms endpoint."
            ),
        },
        {
            "work_order": "E04",
            "line": "R2_POST_EXIT_DRIFT",
            "eligible_to_apply_after_e02_acceptance": True,
            "status": "ELIGIBLE_TO_APPLY_PENDING_ZPJ_ORDER",
            "blueprint_s10_basis": (
                "BLUEPRINT_RC2 §02 & §10: E04 depends only on E01 verified exit keys & paths; independent of E02 endpoint increment."
            ),
        },
        {
            "work_order": "W20",
            "line": "W_FIRST_CONTRACTION_CENSUS",
            "eligible_to_apply_after_e02_acceptance": True,
            "status": "ELIGIBLE_TO_APPLY_PENDING_ZPJ_ORDER",
            "blueprint_s10_basis": (
                "BLUEPRINT_RC2 §02 & §10: Independent all-bar contraction census (G0 + measurability only) using E01 Layer-1 adapter."
            ),
        },
        {
            "work_order": "U20",
            "line": "U_ALLBAR_BASELINE",
            "eligible_to_apply_after_e02_acceptance": True,
            "status": "ELIGIBLE_TO_APPLY_PENDING_ZPJ_ORDER",
            "blueprint_s10_basis": (
                "BLUEPRINT_RC2 §02 & §10: Independent all-bar world baseline using E01 Layer-1 clock/prefix interface."
            ),
        },
        {
            "work_order": "R20",
            "line": "R_REPRESENTATION_INTERFACE",
            "eligible_to_apply_after_e02_acceptance": True,
            "status": "ELIGIBLE_TO_APPLY_PENDING_ZPJ_ORDER",
            "blueprint_s10_basis": (
                "BLUEPRINT_RC2 §02 & §10: Independent representation pipeline using E01 clock/isolation interface (CPU only until R21)."
            ),
        },
        {
            "work_order": "H20",
            "line": "H_HANDDRAWN_ANCHOR_AUDIT",
            "eligible_to_apply_after_e02_acceptance": True,
            "status": "ELIGIBLE_TO_APPLY_UNDER_ADDENDUM_REV1_1",
            "blueprint_s10_basis": (
                "BLUEPRINT_RC2 §06 H20 & ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1: Independent hand-drawn anchor census & blind-Y bucketing "
                "(skipping A24 2024 before load, <=t dimensionless templates only)."
            ),
        },
        {
            "work_order": "X20",
            "line": "CANDIDATE_FREEZE_BRIDGE",
            "eligible_to_apply_after_e02_acceptance": False,
            "status": "BLOCKED_PENDING_E03_OR_INDEPENDENT_PRICE_INCREMENT",
            "blueprint_s10_basis": (
                "BLUEPRINT_RC2 §02 & §10: E02 tests unilateral H32 endpoint only; even if E02 were positive "
                f"(e02_positive={e02_pos}), direct entry promotion requires E03 path/breakdown clearance or independent W/U/R/H increment."
            ),
        },
        {
            "work_order": "A31-A35_AND_V41",
            "line": "EXECUTION_AND_PORTFOLIO_BACKTEST",
            "eligible_to_apply_after_e02_acceptance": fill_signed,
            "status": "BLOCKED_BY_UNSIGNED_FILL_BRIDGE_G0" if not fill_signed else "ELIGIBLE_AFTER_X20",
            "blueprint_s10_basis": (
                f"E01/E02 hard constraint: FILL_BRIDGE_G0={fill_bridge_g0_status}; core_v2 fill-bridge remediation & X20 required first."
            ),
        },
    ]
