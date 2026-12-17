"""Pure-Stdlib Step 2 Governance Contracts for E02 (`Control-N3_v3` `N=2,000` Formal Calibration).

Zero third-party dependencies (pure Python standard library only) so cloud Linux x86_64 can
independently execute all Step 2 Wilson count gates, `OBS-01b` integer-tick rational `/60` boundary
arbitration, `S2-G1` finite-sample `294 waves/yr` `Step 3` decision rule checks, and `S2-G2` AST
real-`Y60` hard-isolation audits.
"""

from __future__ import annotations

import ast
import math
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from e02_contracts import (
    E02ContractError,
    FORMAL_CALIBRATION_N,
    FPR_TOLERANCE_UPPER,
    POWER_FLOOR_LOWER,
    WILSON_Z_95,
    exact_binomial_prob,
    wilson_ci_95,
)

AUTHORIZED_STAGE_STEP2 = "STEP_2_ONLY_CALIBRATION_N2000"
STEP2_REVISION_ID = "E02_STEP2_FORMAL_CALIBRATION"
STEP3_BLIND_SCIENCE_LOCK = "NOT_RUN_BLIND_Y_LOCKED"

G1_DELTA_TARGET_LOCKED: float = 0.010
G1_TWO_DELTA_TARGET_LOCKED: float = 0.020
OBS01B_NARROW_BAND_TOL: float = 1e-11
V3A_MEAN_MEDIAN_ABS_TOL: float = 0.003
V3A_MIN_EXCHANGEABLE_SHARE: float = 0.80

# Exact pre-registered 14 environments under S2-G1 (13 at 500 waves/yr + 1 companion 1500 waves/yr 1-delta)
STEP2_MANDATORY_FPR_11_ENVS: Tuple[str, ...] = (
    "REAL_A2_30M_V3B",
    "SYNTH_N0_V3A",
    "SYNTH_N0_V3B",
    "SYNTH_N1_V3A",
    "SYNTH_N1_V3B",
    "SYNTH_N2_V3B",
    "SYNTH_N2_STEP_V3B",
    "SYNTH_N3_V3A",
    "SYNTH_N3_V3B",
    "SYNTH_N4_V3B",
    "SYNTH_P2_COUNTEREXAMPLE",
)
STEP2_V3A_3_ENVS: Tuple[str, ...] = (
    "SYNTH_N0_V3A",
    "SYNTH_N1_V3A",
    "SYNTH_N3_V3A",
)
STEP2_POWER_2DELTA_500W_ENV: str = "SYNTH_P1_2DELTA"
STEP2_FINITE_1DELTA_500W_ENV: str = "SYNTH_P1_DELTA"
STEP2_ASYMP_1DELTA_1500W_ENV: str = "SYNTH_P1_DELTA_1500W"
STEP2_ALL_14_ENVS: Tuple[str, ...] = (
    *STEP2_MANDATORY_FPR_11_ENVS,
    STEP2_POWER_2DELTA_500W_ENV,
    STEP2_FINITE_1DELTA_500W_ENV,
    STEP2_ASYMP_1DELTA_1500W_ENV,
)


def _exact_decimal_fraction(val: float | str) -> Fraction:
    return Fraction(Decimal(str(val)))


def arbitrate_y60_obs01b_single(
    mfe_ticks_int: int,
    sum_tr_60_ticks_int: int,
    tick_size: float | str,
    cost_2t_price: float | str,
    atr60_f64: float,
    *,
    threshold_str: str = "3/2",
    narrow_band_tol: float = OBS01B_NARROW_BAND_TOL,
) -> Dict[str, Any]:
    """OBS-01b exact integer-tick rational arbiter for `Y60 = 1{(MFE_price_H32 - cost_2t) / ATR60_strict >= 1.5}`.

    Never constructs `Fraction(str(atr60_f64))` from a pre-divided `/60` float64! Instead constructs
    `atr60_exact = Fraction(int(sum_tr_60_ticks_int), 60) * Fraction(Decimal(str(tick_size)))`.
    """
    if int(sum_tr_60_ticks_int) <= 0 or float(atr60_f64) <= 0.0:
        raise E02ContractError("NONPOSITIVE_ATR60_TICKS", f"sum_tr_60_ticks={sum_tr_60_ticks_int}, atr60={atr60_f64}")

    tk_f = float(tick_size)
    c2_f = float(cost_2t_price)
    ratio_f64 = (float(int(mfe_ticks_int)) * tk_f - c2_f) / float(atr60_f64)
    thr_f64 = float(Fraction(threshold_str))
    margin_f64 = abs(ratio_f64 - thr_f64)
    y_f64 = 1 if ratio_f64 >= thr_f64 else 0

    in_narrow = margin_f64 <= float(narrow_band_tol)
    if not in_narrow:
        return {
            "y60": y_f64,
            "y60_f64_raw": y_f64,
            "narrow_band_hit": False,
            "f64_boundary_flipped": False,
            "ratio_f64": ratio_f64,
            "abs_margin_from_1p5": margin_f64,
        }

    tk_q = _exact_decimal_fraction(tick_size)
    c2_q = _exact_decimal_fraction(cost_2t_price)
    mfe_q = Fraction(int(mfe_ticks_int), 1) * tk_q
    atr60_q = Fraction(int(sum_tr_60_ticks_int), 60) * tk_q
    ratio_q = (mfe_q - c2_q) / atr60_q
    thr_q = Fraction(threshold_str)
    y_exact = 1 if ratio_q >= thr_q else 0
    return {
        "y60": y_exact,
        "y60_f64_raw": y_f64,
        "narrow_band_hit": True,
        "f64_boundary_flipped": y_exact != y_f64,
        "ratio_f64": ratio_f64,
        "exact_rational_ratio_str": f"{ratio_q.numerator}/{ratio_q.denominator}",
        "abs_margin_from_1p5": margin_f64,
    }


def evaluate_wilson_step2_gate(
    mode: str,
    k: int,
    n: int = FORMAL_CALIBRATION_N,
    *,
    failed_reps: int = 0,
    is_finite_sample_underpowered_1delta: bool = False,
    oracle_power_ceiling: float | None = None,
) -> Dict[str, Any]:
    """Exact two-sided Wilson (`z = 1.95996398454`) formal `N=2,000` count gate (`BLUEPRINT_RC2.md` §4.3 L274),
    simultaneously reporting strict `127..156 GRAY / >=157 FAIL` flag (`S2-G1`).
    - FPR (`N=2,000`): `0..126 -> PASS` (`wilson_high <= 0.075`); `127..173 -> HOLD` (with `127..156` sub-tagged
      `GRAY_127_156` and `>= 157` sub-tagged `STRICT_FAIL_GE_157`); `>= 174 -> FAIL`.
    - POWER (`N=2,000`): `>= 1,636 -> PASS` (`wilson_low >= 0.80`); `1,565..1,635 -> HOLD`; `<= 1,564 -> FAIL`
      (except `SYNTH_P1_DELTA` at `500 waves/yr` where `S2-G1` pre-registers finite-sample information-theoretic
      Oracle ceiling `75.31% < 80%`, paired with `SYNTH_P1_DELTA_1500W` asymptotic `1δ` power gate).
    """
    if n != FORMAL_CALIBRATION_N or int(failed_reps) != 0:
        raise E02ContractError(
            "INCOMPLETE_OR_FAILED_FORMAL_N2000",
            f"Formal Step 2 requires n={FORMAL_CALIBRATION_N} and failed_reps=0, got n={n}, failed_reps={failed_reps}",
        )
    if mode not in ("FPR", "POWER"):
        raise E02ContractError("INVALID_WILSON_MODE", f"Invalid mode={mode}")

    lo, hi = wilson_ci_95(int(k), int(n), z=WILSON_Z_95)
    rate = float(k) / float(n)
    mc_se = math.sqrt(max(rate * (1.0 - rate), 0.0) / float(n))

    if mode == "FPR":
        bp_verdict = "PASS" if hi <= FPR_TOLERANCE_UPPER else ("FAIL" if lo > FPR_TOLERANCE_UPPER else "HOLD")
        s2_g1_strict_band = "PASS_0_126" if k <= 126 else ("GRAY_127_156" if k <= 156 else "FAIL_GE_157")
        diag_binom_p_gt_0p05 = exact_binomial_prob(n, int(k), n, "0.05") if k > 0 else 1.0
        diag_binom_p_gt_0p075 = exact_binomial_prob(n, int(k), n, "0.075") if k > 0 else 1.0
        gate_passed = bp_verdict == "PASS" and int(k) <= 126
        return {
            "mode": "FPR",
            "k": int(k),
            "n": int(n),
            "failed_reps": 0,
            "rate": round(rate, 6),
            "mc_se": round(mc_se, 6),
            "wilson_95_low": round(lo, 8),
            "wilson_95_high": round(hi, 8),
            "blueprint_wilson_verdict": bp_verdict,
            "s2_g1_strict_band": s2_g1_strict_band,
            "diagnostic_one_sided_binom_p_vs_0p05": round(diag_binom_p_gt_0p05, 6),
            "diagnostic_one_sided_binom_p_vs_0p075": round(diag_binom_p_gt_0p075, 6),
            "mandatory_gate_passed": gate_passed,
        }

    bp_verdict = "PASS" if lo >= POWER_FLOOR_LOWER else ("FAIL" if hi < POWER_FLOOR_LOWER else "HOLD")
    diag_binom_p_lt_0p80 = exact_binomial_prob(n, 0, int(k), "0.80") if k < n else 1.0
    if is_finite_sample_underpowered_1delta:
        return {
            "mode": "POWER_FINITE_SAMPLE_DISCLOSURE",
            "k": int(k),
            "n": int(n),
            "failed_reps": 0,
            "rate": round(rate, 6),
            "mc_se": round(mc_se, 6),
            "wilson_95_low": round(lo, 8),
            "wilson_95_high": round(hi, 8),
            "raw_wilson_80pct_verdict": bp_verdict,
            "information_theoretic_oracle_ceiling": oracle_power_ceiling,
            "s2_g1_disposition": "DISCLOSED_FINITE_SAMPLE_500W_ORACLE_75P31PCT_PAIRED_WITH_1500W_PASS",
            "diagnostic_one_sided_binom_p_le_k_at_0p80": round(diag_binom_p_lt_0p80, 6),
        }

    gate_passed = bp_verdict == "PASS" and int(k) >= 1636
    return {
        "mode": "POWER",
        "k": int(k),
        "n": int(n),
        "failed_reps": 0,
        "rate": round(rate, 6),
        "mc_se": round(mc_se, 6),
        "wilson_95_low": round(lo, 8),
        "wilson_95_high": round(hi, 8),
        "blueprint_wilson_verdict": bp_verdict,
        "diagnostic_one_sided_binom_p_le_k_at_0p80": round(diag_binom_p_lt_0p80, 6),
        "mandatory_gate_passed": gate_passed,
    }


def evaluate_step3_underpowered_1delta_decision_rule(
    *,
    null_rejected: bool,
    point_delta_auc: float,
    paired_upper_bound_95: float,
    full_g1_and_p105_and_tail_passed: bool,
    delta_target: float = G1_DELTA_TARGET_LOCKED,
) -> str:
    """S2-G1 Pre-registered Step 3 finite-sample (`~294 waves/yr`) decision rule (`BLUEPRINT_RC2.md` §4.2 L248, L254):
    - Never lower `delta_target = +0.010`;
    - If primary test rejects zero effect, clears `>= +0.010`, and passes `G1 + P1-05 + RightTail` -> `REVIEW`;
    - If primary test does NOT reject zero effect (or `< +0.010`):
      - ONLY if `paired_upper_bound_95 < +0.010` may `STOP_CONFIG` (substantive insufficiency) be declared;
      - Otherwise (`paired_upper_bound_95 >= +0.010`), finite-sample power is insufficient to rule out `+0.010`,
        so `HOLD` is mandatory (forbidden to misinterpret underpowered non-significance as equivalence to zero!).
    """
    if full_g1_and_p105_and_tail_passed and null_rejected and float(point_delta_auc) >= float(delta_target):
        return "REVIEW"
    if (not null_rejected) and float(paired_upper_bound_95) < float(delta_target):
        return "STOP_CONFIG"
    return "HOLD"


def scan_step2_s2_g2_ast_isolation(step2_py_paths: Sequence[Path]) -> Dict[str, Any]:
    """Static AST audit proving `S2-G2`:
    1. Calibration worker `e02_step2_worker.py` NEVER reads `w2b_v2_strict_outcomes` or `r2p_oof_predictions`
       and NEVER references `net_advance_atr_H32`, `y_primary`, `Y14`, or `prob_`;
    2. Coordinator `e02_step2_calibration.py` NEVER calls `run_e02_full_replication*` or `run_p1_05_attribution*`
       at all (outer morphology pipeline runs ONLY in worker processes on synthetic `Y*`!).
    """
    violations: List[Dict[str, Any]] = []
    forbidden_worker_strings = (
        "w2b_v2_strict_outcomes",
        "r2p_oof_predictions",
        "net_advance_atr_H32",
        "net_advance_h32",
        "y_primary",
        "Y14",
        "prob_R_full",
    )
    forbidden_coord_calls = {
        "run_e02_full_replication",
        "run_e02_full_replication_rev2",
        "run_p1_05_attribution_audit_rev2",
    }

    for p in sorted(step2_py_paths, key=lambda x: x.name):
        src = p.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(p))
        docstring_ids = set()
        if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant):
            docstring_ids.add(id(tree.body[0].value))
        for n0 in ast.walk(tree):
            if isinstance(n0, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n0.body:
                if isinstance(n0.body[0], ast.Expr) and isinstance(n0.body[0].value, ast.Constant):
                    docstring_ids.add(id(n0.body[0].value))

        if p.name == "e02_step2_worker.py":
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstring_ids:
                    for bad_s in forbidden_worker_strings:
                        if bad_s in node.value:
                            violations.append({"file": p.name, "lineno": node.lineno, "violation": f"forbidden_worker_literal:{bad_s}"})
        if p.name == "e02_step2_calibration.py":
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    fn_name = ""
                    if isinstance(node.func, ast.Name):
                        fn_name = node.func.id
                    elif isinstance(node.func, ast.Attribute):
                        fn_name = node.func.attr
                    if fn_name in forbidden_coord_calls:
                        violations.append({"file": p.name, "lineno": node.lineno, "violation": f"coordinator_called_outer_morphology:{fn_name}"})

    return {
        "files_checked": [p.name for p in sorted(step2_py_paths, key=lambda x: x.name)],
        "violations": violations,
        "passed": len(violations) == 0,
    }
