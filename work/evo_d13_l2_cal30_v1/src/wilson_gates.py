"""Pure-stdlib exact Wilson 95% bounds and bottom-up verdict recomputation engine (R3 hardened)."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

from .binding import (
    COVERAGE_FAIL_MAX,
    COVERAGE_HOLD_MIN,
    COVERAGE_PASS_MIN,
    DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS,
    EFF_MAX_UPPER_BIAS,
    FORMAL_ENV_IDS,
    FORMAL_ENV_MAP,
    FORMAL_N_PER_ENV,
    FWER_FAIL_MIN,
    FWER_HOLD_MAX,
    FWER_PASS_MAX,
    POWER_FAIL_MAX,
    POWER_HOLD_MIN,
    POWER_PASS_MIN,
    WILSON_Z,
    ZERO_ARM_MAX_ABS_BIAS,
)


def wilson_ci_95(k: int, n: int, z: float = WILSON_Z) -> Tuple[float, float]:
    """Exact two-sided Wilson 95% confidence interval for k / n."""
    if n <= 0 or k < 0 or k > n:
        raise ValueError(f"INVALID_WILSON_INPUT: k={k}, n={n}")
    p = float(k) / float(n)
    z2 = z * z
    denom = 1.0 + z2 / float(n)
    center = p + z2 / (2.0 * float(n))
    half = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n))) / float(n))
    return ((center - half) / denom, (center + half) / denom)


def judge_fwer_count(k: int, n: int = FORMAL_N_PER_ENV) -> str:
    if n != FORMAL_N_PER_ENV:
        return "FAIL"
    if k <= FWER_PASS_MAX:
        return "PASS"
    if k <= FWER_HOLD_MAX:
        return "HOLD"
    return "FAIL"


def judge_coverage_count(k: int, n: int = FORMAL_N_PER_ENV) -> str:
    if n != FORMAL_N_PER_ENV:
        return "FAIL"
    if k >= COVERAGE_PASS_MIN:
        return "PASS"
    if k >= COVERAGE_HOLD_MIN:
        return "HOLD"
    return "FAIL"


def judge_power_count(k: int, n: int = FORMAL_N_PER_ENV) -> str:
    if n != FORMAL_N_PER_ENV:
        return "FAIL"
    if k >= POWER_PASS_MIN:
        return "PASS"
    if k >= POWER_HOLD_MIN:
        return "HOLD"
    return "FAIL"


def combine_verdicts(verdicts: Sequence[str]) -> str:
    """Strict precedence: FAIL strictly overrides HOLD, HOLD overrides PASS."""
    if not verdicts:
        return "FAIL"
    if any(v == "FAIL" for v in verdicts):
        return "FAIL"
    if any(v == "HOLD" for v in verdicts):
        return "HOLD"
    if all(v == "PASS" for v in verdicts):
        return "PASS"
    return "FAIL"


def evaluate_env_wilson_and_bias(
    *,
    env_id: str,
    scheme_metrics: Dict[str, Any],
) -> Dict[str, Any]:
    """Bottom-up deterministic evaluation of ONE environment under ONE cluster scheme (5d/10d/30d).

    Returns exact verdicts for FWER, coverage, power, bias, and overall environment status.
    """
    spec = FORMAL_ENV_MAP[env_id]
    n = int(scheme_metrics["n_replicates"])
    sub_verdicts: List[str] = []
    reasons: List[str] = []

    if n != FORMAL_N_PER_ENV:
        sub_verdicts.append("FAIL")
        reasons.append(f"MISSING_REPLICATES:{n}!={FORMAL_N_PER_ENV}")

    # 1. FWER / False positive check
    fwer_mode = spec["fwer_mode"]
    fwer_verdict = "NA"
    if fwer_mode == "FAMILY":
        k_fp = int(scheme_metrics["family_nominal_reject_count"])
        fwer_verdict = judge_fwer_count(k_fp, n)
        sub_verdicts.append(fwer_verdict)
        if fwer_verdict != "PASS":
            reasons.append(f"FWER_FAMILY:{k_fp}/{n}={fwer_verdict}")
    elif fwer_mode == "SLOT2_ONLY":
        k_fp = int(scheme_metrics["slot2_nominal_reject_count"])
        fwer_verdict = judge_fwer_count(k_fp, n)
        sub_verdicts.append(fwer_verdict)
        if fwer_verdict != "PASS":
            reasons.append(f"FWER_SLOT2:{k_fp}/{n}={fwer_verdict}")

    # 2. Coverage check (95% CI coverage across relevant arms)
    cov_verdict = "NA"
    if spec["check_coverage"]:
        k_cov = int(scheme_metrics["coverage_min_arm_count"])
        cov_verdict = judge_coverage_count(k_cov, n)
        sub_verdicts.append(cov_verdict)
        if cov_verdict != "PASS":
            reasons.append(f"COVERAGE:{k_cov}/{n}={cov_verdict}")

    # 3. Power check (delta nominal detection & 2*delta complete G1 promotion)
    power_mode = spec["power_mode"]
    power_verdict = "NA"
    if power_mode == "NOMINAL_BOTH":
        v1 = judge_power_count(int(scheme_metrics["slot1_nominal_reject_count"]), n)
        v2 = judge_power_count(int(scheme_metrics["slot2_nominal_reject_count"]), n)
        power_verdict = combine_verdicts([v1, v2])
        sub_verdicts.append(power_verdict)
        if power_verdict != "PASS":
            reasons.append(f"POWER_NOMINAL_BOTH:s1={scheme_metrics['slot1_nominal_reject_count']},s2={scheme_metrics['slot2_nominal_reject_count']}")
    elif power_mode == "FULL_G1_BOTH":
        v1 = judge_power_count(int(scheme_metrics["slot1_full_g1_promote_count"]), n)
        v2 = judge_power_count(int(scheme_metrics["slot2_full_g1_promote_count"]), n)
        power_verdict = combine_verdicts([v1, v2])
        sub_verdicts.append(power_verdict)
        if power_verdict != "PASS":
            reasons.append(f"POWER_FULL_G1_BOTH:s1={scheme_metrics['slot1_full_g1_promote_count']},s2={scheme_metrics['slot2_full_g1_promote_count']}")
    elif power_mode == "ASYM_S1_FULL_S2_NOM":
        v1 = judge_power_count(int(scheme_metrics["slot1_full_g1_promote_count"]), n)
        v2 = judge_power_count(int(scheme_metrics["slot2_nominal_reject_count"]), n)
        power_verdict = combine_verdicts([v1, v2])
        sub_verdicts.append(power_verdict)
        if power_verdict != "PASS":
            reasons.append(f"POWER_ASYM_S1:s1_g1={scheme_metrics['slot1_full_g1_promote_count']},s2_nom={scheme_metrics['slot2_nominal_reject_count']}")
    elif power_mode == "ASYM_S1_NOM_S2_FULL":
        v1 = judge_power_count(int(scheme_metrics["slot1_nominal_reject_count"]), n)
        v2 = judge_power_count(int(scheme_metrics["slot2_full_g1_promote_count"]), n)
        power_verdict = combine_verdicts([v1, v2])
        sub_verdicts.append(power_verdict)
        if power_verdict != "PASS":
            reasons.append(f"POWER_ASYM_S2:s1_nom={scheme_metrics['slot1_nominal_reject_count']},s2_g1={scheme_metrics['slot2_full_g1_promote_count']}")

    # 4. Zero-bias check (§5.1)
    bias_mode = spec["bias_mode"]
    bias_verdict = "NA"
    if bias_mode != "NONE":
        bias_ok = True
        b = scheme_metrics["bias_stats"]
        if bias_mode == "DOUBLE_ZERO":
            for arm_k in ("s1_X", "s1_Y", "s2_X", "s2_Y"):
                if abs(float(b[arm_k]["mean"])) > ZERO_ARM_MAX_ABS_BIAS or abs(float(b[arm_k]["median"])) > ZERO_ARM_MAX_ABS_BIAS:
                    bias_ok = False
                    reasons.append(f"ZERO_BIAS_FAIL:{arm_k}")
            for eff_k in ("s1_eff", "s2_eff"):
                if float(b[eff_k]["mean"]) > EFF_MAX_UPPER_BIAS or float(b[eff_k]["median"]) > EFF_MAX_UPPER_BIAS:
                    bias_ok = False
                    reasons.append(f"EFF_UPPER_BIAS_FAIL:{eff_k}")
        elif bias_mode == "Y_ZERO_ONLY":
            for arm_k in ("s1_Y", "s2_Y"):
                if abs(float(b[arm_k]["mean"])) > ZERO_ARM_MAX_ABS_BIAS or abs(float(b[arm_k]["median"])) > ZERO_ARM_MAX_ABS_BIAS:
                    bias_ok = False
                    reasons.append(f"Y_ZERO_BIAS_FAIL:{arm_k}")
        elif bias_mode == "X_ZERO_ONLY":
            for arm_k in ("s1_X", "s2_X"):
                if abs(float(b[arm_k]["mean"])) > ZERO_ARM_MAX_ABS_BIAS or abs(float(b[arm_k]["median"])) > ZERO_ARM_MAX_ABS_BIAS:
                    bias_ok = False
                    reasons.append(f"X_ZERO_BIAS_FAIL:{arm_k}")
        elif bias_mode == "SLOT2_Y_ZERO":
            if abs(float(b["s2_Y"]["mean"])) > ZERO_ARM_MAX_ABS_BIAS or abs(float(b["s2_Y"]["median"])) > ZERO_ARM_MAX_ABS_BIAS:
                bias_ok = False
                reasons.append("SLOT2_Y_ZERO_BIAS_FAIL")
        bias_verdict = "PASS" if bias_ok else "FAIL"
        sub_verdicts.append(bias_verdict)

    overall = combine_verdicts(sub_verdicts)
    return {
        "env_id": env_id,
        "fwer_verdict": fwer_verdict,
        "coverage_verdict": cov_verdict,
        "power_verdict": power_verdict,
        "bias_verdict": bias_verdict,
        "env_verdict": overall,
        "failure_reasons": reasons,
    }


def recompute_card_calibration_verdict(
    *,
    formal_by_scheme: Dict[str, Dict[str, Dict[str, Any]]],
    confirm_primary_5d: Dict[str, Dict[str, Any]],
    confirm_fallback_10d_triggered: bool,
    confirm_fallback_10d: Dict[str, Dict[str, Any]],
    base_rate_stress_020: Dict[str, Dict[str, Any]],
    base_rate_stress_050: Dict[str, Dict[str, Any]],
    stage_a_verdict: str,
    injection_all_passed: bool,
) -> Dict[str, Any]:
    """Bottom-up deterministic state machine computing final CALIBRATION_RESULT (§5.1, §6.2).

    FAIL strictly overrides HOLD.
    """
    if stage_a_verdict != "STAGE_A_PASS" or not injection_all_passed:
        return {
            "calibration_result": "NOT_RUN_BLOCKED_PREFLIGHT",
            "selected_sync_scheme": None,
            "fallback_10d_triggered": False,
        }

    eval_5d_formal = {eid: evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=formal_by_scheme["calendar_5d"][eid]) for eid in FORMAL_ENV_IDS}
    eval_10d_formal = {eid: evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=formal_by_scheme["calendar_10d"][eid]) for eid in FORMAL_ENV_IDS}

    v5_formal = combine_verdicts([eval_5d_formal[e]["env_verdict"] for e in FORMAL_ENV_IDS])
    v10_formal = combine_verdicts([eval_10d_formal[e]["env_verdict"] for e in FORMAL_ENV_IDS])

    # Check base rate stress on 5d and 10d
    def _eval_subset(tbl: Dict[str, Dict[str, Any]]) -> str:
        return combine_verdicts([evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=m)["env_verdict"] for eid, m in tbl.items()])

    # Primary 5d path
    if v5_formal == "PASS":
        eval_5d_confirm = {eid: evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=confirm_primary_5d[eid]) for eid in FORMAL_ENV_IDS}
        v5_confirm = combine_verdicts([eval_5d_confirm[e]["env_verdict"] for e in FORMAL_ENV_IDS])
        v5_br20 = _eval_subset(base_rate_stress_020)
        v5_br50 = _eval_subset(base_rate_stress_050)
        v_all = combine_verdicts([v5_formal, v5_confirm, v5_br20, v5_br50])
        if v_all == "PASS":
            return {
                "calibration_result": "CALIBRATION_PASS_5D_PRIMARY",
                "selected_sync_scheme": "calendar_5d",
                "fallback_10d_triggered": False,
                "formal_5d_verdict": v5_formal,
                "confirm_5d_verdict": v5_confirm,
                "base_rate_020_verdict": v5_br20,
                "base_rate_050_verdict": v5_br50,
            }
        if v_all == "HOLD":
            return {
                "calibration_result": "CALIBRATION_HOLD",
                "selected_sync_scheme": "calendar_5d",
                "fallback_10d_triggered": False,
                "formal_5d_verdict": v5_formal,
                "confirm_5d_verdict": v5_confirm,
                "base_rate_020_verdict": v5_br20,
                "base_rate_050_verdict": v5_br50,
            }
        return {
            "calibration_result": "CALIBRATION_FAIL",
            "selected_sync_scheme": "calendar_5d",
            "fallback_10d_triggered": False,
            "formal_5d_verdict": v5_formal,
            "confirm_5d_verdict": v5_confirm,
            "base_rate_020_verdict": v5_br20,
            "base_rate_050_verdict": v5_br50,
        }

    # Check if 5d failed ONLY due to dependence envs (N09..N13, P05..P06) and 10d passed all 25 formal envs
    non_dep_5d_ok = all(eval_5d_formal[e]["env_verdict"] == "PASS" for e in FORMAL_ENV_IDS if e not in DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS)
    dep_5d_failed = any(eval_5d_formal[e]["env_verdict"] != "PASS" for e in DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS)

    if non_dep_5d_ok and dep_5d_failed and v10_formal == "PASS" and confirm_fallback_10d_triggered:
        eval_10d_confirm = {eid: evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=confirm_fallback_10d[eid]) for eid in FORMAL_ENV_IDS}
        v10_confirm = combine_verdicts([eval_10d_confirm[e]["env_verdict"] for e in FORMAL_ENV_IDS])
        v10_br20 = _eval_subset(base_rate_stress_020)
        v10_br50 = _eval_subset(base_rate_stress_050)
        v_all = combine_verdicts([v10_formal, v10_confirm, v10_br20, v10_br50])
        if v_all == "PASS":
            return {
                "calibration_result": "CALIBRATION_PASS_10D_FALLBACK",
                "selected_sync_scheme": "calendar_10d",
                "fallback_10d_triggered": True,
                "formal_5d_verdict": v5_formal,
                "formal_10d_verdict": v10_formal,
                "confirm_10d_verdict": v10_confirm,
                "base_rate_020_verdict": v10_br20,
                "base_rate_050_verdict": v10_br50,
            }
        return {
            "calibration_result": "CALIBRATION_HOLD" if v_all == "HOLD" else "CALIBRATION_FAIL",
            "selected_sync_scheme": "calendar_10d",
            "fallback_10d_triggered": True,
            "formal_5d_verdict": v5_formal,
            "formal_10d_verdict": v10_formal,
            "confirm_10d_verdict": v10_confirm,
            "base_rate_020_verdict": v10_br20,
            "base_rate_050_verdict": v10_br50,
        }

    # Neither 5d nor 10d passed cleanly
    if v5_formal == "HOLD" and v10_formal != "FAIL":
        res = "CALIBRATION_HOLD"
    elif non_dep_5d_ok and dep_5d_failed and v10_formal != "PASS":
        res = "HOLD_DEPENDENCE" if v10_formal == "HOLD" else "CALIBRATION_FAIL"
    else:
        res = "CALIBRATION_FAIL"
    return {
        "calibration_result": res,
        "selected_sync_scheme": "calendar_5d",
        "fallback_10d_triggered": bool(confirm_fallback_10d_triggered),
        "formal_5d_verdict": v5_formal,
        "formal_10d_verdict": v10_formal,
    }
