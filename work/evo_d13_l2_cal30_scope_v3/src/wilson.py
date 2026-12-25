"""Pure-stdlib exact dynamic-denominator Wilson 95% gates, §6.4 conditional drift envelope,
§7.5 long-block safety gates, and §13 bottom-up honest calibration verdict engine.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

from .constants import (
    ALL_SYNC_SCHEMES,
    CONFIRMATION_CELL_IDS,
    CONFIRMATION_CELL_MAP,
    DRIFT_P01_Y_BOUNDS,
    DRIFT_P06_Y_BOUNDS,
    DRIFT_ZERO_MAX_ABS,
    FOUR_ARM_NAMES,
    MANDATORY_STRESS_SYNCS,
    P01_MIN_NOMINAL_COUNT,
    P01_N_REPS,
    PRIMARY_SYNC,
    WILSON_COV_LOWER_MIN,
    WILSON_FWER_UPPER_MAX,
    WILSON_POWER_LOWER_MIN,
    ZERO_BIAS_COND_MAX_ABS,
)

WILSON_Z = 1.95996398454


def wilson_ci_95(k: int, n: int, z: float = WILSON_Z) -> Tuple[float, float]:
    """Exact two-sided Wilson 95% confidence interval for k / n."""
    if n <= 0 or k < 0 or k > n:
        raise ValueError(f"INVALID_WILSON_INPUT:k={k},n={n}")
    p = float(k) / float(n)
    z2 = z * z
    denom = 1.0 + z2 / float(n)
    center = p + z2 / (2.0 * float(n))
    half = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n))) / float(n))
    return ((center - half) / denom, (center + half) / denom)


def wilson_ci_95_rounded(k: int, n: int, digits: int = 8) -> List[float]:
    lo, hi = wilson_ci_95(k, n)
    return [round(lo, digits), round(hi, digits)]


def judge_power_dynamic(k: int, n: int) -> Tuple[str, List[float]]:
    """Dynamic-denominator power gate: PASS iff Wilson_lower >= 0.8000, HOLD iff Wilson_upper >= 0.8000, else FAIL."""
    lo, hi = wilson_ci_95(k, n)
    ci = [round(lo, 8), round(hi, 8)]
    if lo >= WILSON_POWER_LOWER_MIN:
        return "PASS", ci
    if hi >= WILSON_POWER_LOWER_MIN:
        return "HOLD", ci
    return "FAIL", ci


def judge_coverage_dynamic(k: int, n: int) -> Tuple[str, List[float]]:
    """Dynamic-denominator coverage gate: PASS iff Wilson_lower >= 0.9350, HOLD iff Wilson_lower >= 0.9100, else FAIL."""
    lo, hi = wilson_ci_95(k, n)
    ci = [round(lo, 8), round(hi, 8)]
    if lo >= WILSON_COV_LOWER_MIN:
        return "PASS", ci
    if lo >= 0.9100:
        return "HOLD", ci
    return "FAIL", ci


def judge_fwer_dynamic(k: int, n: int) -> Tuple[str, List[float]]:
    """Dynamic-denominator FWER gate: PASS iff Wilson_upper <= 0.0650, HOLD iff Wilson_upper <= 0.0800, else FAIL."""
    lo, hi = wilson_ci_95(k, n)
    ci = [round(lo, 8), round(hi, 8)]
    if hi <= WILSON_FWER_UPPER_MAX:
        return "PASS", ci
    if hi <= 0.0800:
        return "HOLD", ci
    return "FAIL", ci


def evaluate_drift_envelope(cell_id: str, drift_row: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic §6.4 quantitative conditional target drift envelope check."""
    spec = CONFIRMATION_CELL_MAP[cell_id]
    rule = spec["drift_rule"]
    tc = drift_row["theta_cond_given_g0_1_mean"]
    failures: List[str] = []

    if rule == "P01_Y_IN_0085_0115":
        lo, hi = DRIFT_P01_Y_BOUNDS
        for ak in ("s1_Y", "s2_Y"):
            v = float(tc[ak])
            if not (lo <= v <= hi):
                failures.append(f"{cell_id}:{ak}={v:.6f}_OUTSIDE_[{lo},{hi}]")
    elif rule == "P06_Y_IN_0170_0230":
        lo, hi = DRIFT_P06_Y_BOUNDS
        for ak in ("s1_Y", "s2_Y"):
            v = float(tc[ak])
            if not (lo <= v <= hi):
                failures.append(f"{cell_id}:{ak}={v:.6f}_OUTSIDE_[{lo},{hi}]")
    elif rule == "ZERO_ARMS_ABS_LE_0015":
        for ak in spec["zero_arms"]:
            v = float(tc[ak])
            if abs(v) > DRIFT_ZERO_MAX_ABS:
                failures.append(f"{cell_id}:{ak}=|{v:.6f}|>{DRIFT_ZERO_MAX_ABS}")
    elif rule == "DESCRIPTIVE_ONLY":
        pass
    else:
        raise ValueError(f"UNKNOWN_DRIFT_RULE:{rule}")

    return {
        "cell_id": cell_id,
        "rule": rule,
        "passed": len(failures) == 0,
        "failures": failures,
    }


def evaluate_all_scope_gates(
    *,
    p01_confirm: Dict[str, Any],
    joint_counts: Dict[str, Any],
    cond_cov: Dict[str, Any],
    cond_fp: Dict[str, Any],
    cond_pow: Dict[str, Any],
    cond_drift: Dict[str, Any],
    long_block: Dict[str, Any],
) -> Dict[str, Any]:
    """Bottom-up deterministic §7 + §6.4 + §13 verdict engine (reused verbatim by verify.py)."""
    hard_failures: List[str] = []
    hard_holds: List[str] = []
    safety_failures: List[str] = []
    safety_holds: List[str] = []
    drift_holds: List[str] = []
    long_block_safety_holds: List[str] = []

    # 1. SCOPE035:P01 independent 6,000-replicate nominal power gate (§7.1)
    p01_n = int(p01_confirm["n_replicates"])
    p01_s1 = int(p01_confirm["calendar_5d"]["slot1_nominal_count"])
    p01_s2 = int(p01_confirm["calendar_5d"]["slot2_nominal_count"])
    if p01_n != P01_N_REPS:
        hard_failures.append(f"P01_BAD_N:{p01_n}!={P01_N_REPS}")
    v_p01_s1, ci_p01_s1 = judge_power_dynamic(p01_s1, p01_n)
    v_p01_s2, ci_p01_s2 = judge_power_dynamic(p01_s2, p01_n)
    # Explicit exact count check: 4,861 passes, 4,860 fails/holds
    if p01_s1 < P01_MIN_NOMINAL_COUNT:
        if v_p01_s1 == "FAIL":
            hard_failures.append(f"P01_S1_NOM_FAIL:{p01_s1}/{p01_n}")
        else:
            hard_holds.append(f"P01_S1_NOM_HOLD:{p01_s1}/{p01_n}")
    if p01_s2 < P01_MIN_NOMINAL_COUNT:
        if v_p01_s2 == "FAIL":
            hard_failures.append(f"P01_S2_NOM_FAIL:{p01_s2}/{p01_n}")
        else:
            hard_holds.append(f"P01_S2_NOM_HOLD:{p01_s2}/{p01_n}")

    # 2. All 5 cells conditional coverage hard gate under calendar_5d (§7.1 & §7.2)
    cov_status_5d: Dict[str, Any] = {}
    for cid in CONFIRMATION_CELL_IDS:
        jc = joint_counts["cells"][cid]
        ns = int(jc["g0_support_count"])
        c4 = [int(x) for x in cond_cov["cells"][cid][PRIMARY_SYNC]["cond_coverage_in_g0_counts_4arm"]]
        arm_verdicts: List[str] = []
        for ai, ck in enumerate(c4):
            av, _ = judge_coverage_dynamic(ck, ns)
            arm_verdicts.append(av)
            if av == "FAIL":
                safety_failures.append(f"COV_5D_FAIL:{cid}:{FOUR_ARM_NAMES[ai]}={ck}/{ns}")
            elif av == "HOLD":
                safety_holds.append(f"COV_5D_HOLD:{cid}:{FOUR_ARM_NAMES[ai]}={ck}/{ns}")
        cov_status_5d[cid] = {"ns": ns, "counts_4arm": c4, "verdicts_4arm": arm_verdicts, "passed": all(v == "PASS" for v in arm_verdicts)}

    # 3. SCOPE020:N10 & SCOPE020:N13 conditional false promotion + conditional zero-bias hard gate (§7.2)
    fwer_status_5d: Dict[str, Any] = {}
    for cid in ("SCOPE020:N10", "SCOPE020:N13"):
        spec = CONFIRMATION_CELL_MAP[cid]
        ns = int(joint_counts["cells"][cid]["g0_support_count"])
        fp = cond_fp["cells"][cid][PRIMARY_SYNC]
        checks_k: List[Tuple[str, int]] = [
            ("family_nominal_in_g0", int(fp["family_nominal_in_g0_count"])),
            ("family_full_g1_in_g0", int(fp["family_full_g1_in_g0_count"])),
            ("slot1_nominal_in_g0", int(fp["slot1_nominal_in_g0_count"])),
            ("slot2_nominal_in_g0", int(fp["slot2_nominal_in_g0_count"])),
        ]
        # Zero-arm individual rejection rates inside G0=1
        arm_fp = fp["zero_arm_nominal_in_g0_counts"]
        for ak in spec["zero_arms"]:
            checks_k.append((f"arm_{ak}_in_g0", int(arm_fp[ak])))
        sub_v: List[str] = []
        for lbl, kval in checks_k:
            fv, _ = judge_fwer_dynamic(kval, ns)
            sub_v.append(fv)
            if fv == "FAIL":
                safety_failures.append(f"FWER_5D_FAIL:{cid}:{lbl}={kval}/{ns}")
            elif fv == "HOLD":
                safety_holds.append(f"FWER_5D_HOLD:{cid}:{lbl}={kval}/{ns}")
        # Conditional zero-bias check on true-zero arms inside G0=1 (<= 0.0015)
        bias_g0 = fp["zero_arm_bias_in_g0"]
        bias_ok = True
        for ak in spec["zero_arms"]:
            bm = abs(float(bias_g0[ak]["mean"]))
            bmed = abs(float(bias_g0[ak]["median"]))
            if bm > ZERO_BIAS_COND_MAX_ABS or bmed > ZERO_BIAS_COND_MAX_ABS:
                bias_ok = False
                safety_failures.append(f"ZERO_BIAS_5D_FAIL:{cid}:{ak}:mean={bm:.6f},med={bmed:.6f}")
        fwer_status_5d[cid] = {"ns": ns, "fwer_passed": all(v == "PASS" for v in sub_v), "bias_passed": bias_ok}

    # 4. SCOPE020:P06 conditional full G1 power hard gate (§7.3)
    p06_ns = int(joint_counts["cells"]["SCOPE020:P06"]["g0_support_count"])
    p06_pow = cond_pow["cells"]["SCOPE020:P06"][PRIMARY_SYNC]
    p06_s1_k = int(p06_pow["slot1_conditional_full_g1_count"])
    p06_s2_k = int(p06_pow["slot2_conditional_full_g1_count"])
    v_p06_s1, ci_p06_s1 = judge_power_dynamic(p06_s1_k, p06_ns)
    v_p06_s2, ci_p06_s2 = judge_power_dynamic(p06_s2_k, p06_ns)
    if v_p06_s1 == "FAIL":
        hard_failures.append(f"P06_S1_COND_G1_FAIL:{p06_s1_k}/{p06_ns}")
    elif v_p06_s1 == "HOLD":
        hard_holds.append(f"P06_S1_COND_G1_HOLD:{p06_s1_k}/{p06_ns}")
    if v_p06_s2 == "FAIL":
        hard_failures.append(f"P06_S2_COND_G1_FAIL:{p06_s2_k}/{p06_ns}")
    elif v_p06_s2 == "HOLD":
        hard_holds.append(f"P06_S2_COND_G1_HOLD:{p06_s2_k}/{p06_ns}")

    # 5. §6.4 Conditional target drift envelopes
    drift_by_cell: Dict[str, Any] = {}
    for cid in CONFIRMATION_CELL_IDS:
        dr_eval = evaluate_drift_envelope(cid, cond_drift["cells"][cid])
        drift_by_cell[cid] = dr_eval
        if not dr_eval["passed"]:
            drift_holds.extend(dr_eval["failures"])

    # 6. §7.5 Long-block (calendar_10d & calendar_30d) conditional safety hard gate
    lb_safety_by_scheme: Dict[str, Any] = {}
    for sc in MANDATORY_STRESS_SYNCS:
        sc_issues: List[str] = []
        for cid in CONFIRMATION_CELL_IDS:
            ns = int(joint_counts["cells"][cid]["g0_support_count"])
            c4 = [int(x) for x in long_block["v3_cells"][cid][sc]["cond_coverage_in_g0_counts_4arm"]]
            for ai, ck in enumerate(c4):
                av, _ = judge_coverage_dynamic(ck, ns)
                if av != "PASS":
                    sc_issues.append(f"LB_COV:{sc}:{cid}:{FOUR_ARM_NAMES[ai]}={ck}/{ns}={av}")
        for cid in ("SCOPE020:N10", "SCOPE020:N13"):
            ns = int(joint_counts["cells"][cid]["g0_support_count"])
            kf = int(long_block["v3_cells"][cid][sc]["family_nominal_in_g0_count"])
            fv, _ = judge_fwer_dynamic(kf, ns)
            if fv != "PASS":
                sc_issues.append(f"LB_FWER:{sc}:{cid}={kf}/{ns}={fv}")
        lb_safety_by_scheme[sc] = {"passed": len(sc_issues) == 0, "issues": sc_issues}
        long_block_safety_holds.extend(sc_issues)

    # §13 Honest precedence裁决
    if safety_failures:
        cal_result = "CONDITIONAL_SAFETY_FAIL"
    elif hard_failures:
        cal_result = "CALIBRATION_FAIL"
    elif safety_holds:
        cal_result = "CONDITIONAL_SAFETY_HOLD"
    elif drift_holds:
        cal_result = "CONDITIONAL_TARGET_HOLD"
    elif long_block_safety_holds:
        cal_result = "SCIENTIFIC_APPLICABILITY_HOLD"
    elif hard_holds:
        cal_result = "CALIBRATION_HOLD"
    else:
        cal_result = "CALIBRATION_PASS"

    return {
        "calibration_result": cal_result,
        "p01_6000_gate": {
            "n": p01_n,
            "s1_count": p01_s1,
            "s1_verdict": v_p01_s1,
            "s1_wilson_95": ci_p01_s1,
            "s2_count": p01_s2,
            "s2_verdict": v_p01_s2,
            "s2_wilson_95": ci_p01_s2,
            "passed": (p01_n == P01_N_REPS and p01_s1 >= P01_MIN_NOMINAL_COUNT and p01_s2 >= P01_MIN_NOMINAL_COUNT),
        },
        "p06_cond_full_g1_gate": {
            "ns": p06_ns,
            "s1_count": p06_s1_k,
            "s1_verdict": v_p06_s1,
            "s1_wilson_95": ci_p06_s1,
            "s2_count": p06_s2_k,
            "s2_verdict": v_p06_s2,
            "s2_wilson_95": ci_p06_s2,
            "passed": (v_p06_s1 == "PASS" and v_p06_s2 == "PASS"),
        },
        "coverage_5d_by_cell": cov_status_5d,
        "fwer_5d_by_cell": fwer_status_5d,
        "drift_by_cell": drift_by_cell,
        "long_block_safety_by_scheme": lb_safety_by_scheme,
        "long_dependence_review_required": len(long_block_safety_holds) > 0,
        "hard_failures": hard_failures,
        "hard_holds": hard_holds,
        "safety_failures": safety_failures,
        "safety_holds": safety_holds,
        "drift_holds": drift_holds,
        "long_block_safety_holds": long_block_safety_holds,
    }
