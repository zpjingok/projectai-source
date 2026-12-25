"""Pure-stdlib exact Wilson 95% bounds, Stage D zero-discretion decision state machine,
and Stage E/F bottom-up verdict recomputation engine (V2 / R3 hardened).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

from .binding import (
    BUDGET_CAPS_L,
    COVERAGE_FAIL_MAX,
    COVERAGE_HOLD_MIN,
    COVERAGE_PASS_MIN,
    DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS,
    DEV_N_PER_CELL,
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
    STAGE_D_CELLS,
    STAGE_D_COND_COV_MIN,
    STAGE_D_NOM_POWER_MIN,
    STAGE_D_POWER_GATE_ITEMS,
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


def evaluate_stage_d_feasibility(
    *,
    engineering_preconditions_pass: bool,
    dev_cells_metrics: Dict[str, Dict[str, Any]],
    resource_projection: Dict[str, Any],
) -> Dict[str, Any]:
    """Zero-discretion deterministic Stage D automatic GO / HOLD decision engine (§7.3, §7.4).

    Precedence:
      1. ENGINEERING_BLOCKED (if engineering preconditions fail)
      2. POWER_FEASIBILITY_HOLD (if any of the 8 delta nominal items < 780/1000)
      3. COVERAGE_FEASIBILITY_HOLD (if any of the 15 voting cells x 4 arms < 925/1000)
      4. RESOURCE_FEASIBILITY_HOLD (if projected wall > 9.6h or CPU > 57.6 core-h or RSS > 16 GiB)
      5. GO_FORMAL
    All failing gates are always enumerated even when a higher-precedence gate failed.
    """
    voting_cov_cells = [c["cell_id"] for c in STAGE_D_CELLS if c["voting_coverage"]]
    cov_failures: List[str] = []
    min_cov_count = DEV_N_PER_CELL
    min_cov_item = ""

    for cid in voting_cov_cells:
        if cid not in dev_cells_metrics:
            cov_failures.append(f"MISSING_CELL:{cid}")
            min_cov_count = 0
            continue
        m = dev_cells_metrics[cid]
        if int(m["n_replicates"]) != DEV_N_PER_CELL:
            cov_failures.append(f"BAD_N:{cid}:{m['n_replicates']}")
            min_cov_count = 0
            continue
        c4 = [int(x) for x in m["cond_coverage_counts_4arm"]]
        if len(c4) != 4:
            cov_failures.append(f"BAD_4ARM:{cid}")
            min_cov_count = 0
            continue
        for arm_idx, cnt in enumerate(c4):
            if cnt < min_cov_count:
                min_cov_count = cnt
                min_cov_item = f"{cid}:arm{arm_idx}"
            if cnt < STAGE_D_COND_COV_MIN:
                cov_failures.append(f"{cid}:arm{arm_idx}={cnt}<{STAGE_D_COND_COV_MIN}")

    coverage_gate_pass = len(cov_failures) == 0

    power_failures: List[str] = []
    power_items_detail: Dict[str, Dict[str, Any]] = {}
    for cid, slot_key in STAGE_D_POWER_GATE_ITEMS:
        fld = "slot1_holm_nominal_count" if slot_key == "slot1" else "slot2_holm_nominal_count"
        item_key = f"{cid}_{slot_key.upper()}_NOM"
        if cid not in dev_cells_metrics or int(dev_cells_metrics[cid]["n_replicates"]) != DEV_N_PER_CELL:
            power_failures.append(f"MISSING_OR_BAD_N:{item_key}")
            power_items_detail[item_key] = {"count": 0, "n": 0, "threshold": STAGE_D_NOM_POWER_MIN, "passed": False}
            continue
        cnt = int(dev_cells_metrics[cid][fld])
        ok = cnt >= STAGE_D_NOM_POWER_MIN
        lo, hi = wilson_ci_95(cnt, DEV_N_PER_CELL)
        power_items_detail[item_key] = {
            "cell_id": cid,
            "slot": slot_key,
            "count": cnt,
            "n": DEV_N_PER_CELL,
            "rate": round(float(cnt) / float(DEV_N_PER_CELL), 6),
            "wilson_95": [round(lo, 6), round(hi, 6)],
            "threshold": STAGE_D_NOM_POWER_MIN,
            "passed": ok,
        }
        if not ok:
            power_failures.append(f"{item_key}={cnt}<{STAGE_D_NOM_POWER_MIN}")

    power_gate_pass = len(power_failures) == 0

    proj_wall = float(resource_projection["projected_total_wall_hours"])
    proj_cpu = float(resource_projection["projected_total_cpu_core_hours"])
    peak_rss = float(resource_projection["peak_process_tree_rss_gib"])
    res_failures: List[str] = []
    if proj_wall > BUDGET_CAPS_L["stage_d_projected_wall_hours_max"]:
        res_failures.append(f"WALL:{proj_wall:.4f}>{BUDGET_CAPS_L['stage_d_projected_wall_hours_max']}")
    if proj_cpu > BUDGET_CAPS_L["stage_d_projected_cpu_core_hours_max"]:
        res_failures.append(f"CPU:{proj_cpu:.4f}>{BUDGET_CAPS_L['stage_d_projected_cpu_core_hours_max']}")
    if peak_rss > BUDGET_CAPS_L["ram_peak_gib_max"]:
        res_failures.append(f"RSS:{peak_rss:.4f}>{BUDGET_CAPS_L['ram_peak_gib_max']}")
    resource_gate_pass = len(res_failures) == 0

    if not engineering_preconditions_pass:
        verdict = "ENGINEERING_BLOCKED"
    elif not power_gate_pass:
        verdict = "POWER_FEASIBILITY_HOLD"
    elif not coverage_gate_pass:
        verdict = "COVERAGE_FEASIBILITY_HOLD"
    elif not resource_gate_pass:
        verdict = "RESOURCE_FEASIBILITY_HOLD"
    else:
        verdict = "GO_FORMAL"

    secondary_blocks: List[str] = []
    if verdict == "POWER_FEASIBILITY_HOLD":
        if not coverage_gate_pass:
            secondary_blocks.append("COVERAGE_GATE_ALSO_FAILED")
        if not resource_gate_pass:
            secondary_blocks.append("RESOURCE_GATE_ALSO_FAILED")
    elif verdict == "COVERAGE_FEASIBILITY_HOLD" and not resource_gate_pass:
        secondary_blocks.append("RESOURCE_GATE_ALSO_FAILED")

    return {
        "stage_d_verdict": verdict,
        "engineering_preconditions_pass": bool(engineering_preconditions_pass),
        "coverage_gate_pass": coverage_gate_pass,
        "power_gate_pass": power_gate_pass,
        "resource_gate_pass": resource_gate_pass,
        "min_conditional_coverage_count": min_cov_count,
        "min_conditional_coverage_item": min_cov_item,
        "coverage_failures": cov_failures,
        "power_items": power_items_detail,
        "power_failures": power_failures,
        "resource_failures": res_failures,
        "secondary_blockers": secondary_blocks,
        "go_formal": verdict == "GO_FORMAL",
    }


def evaluate_env_wilson_and_bias(
    *,
    env_id: str,
    scheme_metrics: Dict[str, Any],
) -> Dict[str, Any]:
    """Bottom-up deterministic evaluation of ONE formal environment (N=2,000) under ONE cluster scheme."""
    spec = FORMAL_ENV_MAP[env_id]
    n = int(scheme_metrics["n_replicates"])
    sub_verdicts: List[str] = []
    reasons: List[str] = []

    if n != FORMAL_N_PER_ENV:
        sub_verdicts.append("FAIL")
        reasons.append(f"MISSING_REPLICATES:{n}!={FORMAL_N_PER_ENV}")

    # 1. FWER / False positive check (supports FAMILY, SLOT1_ONLY for N14B, SLOT2_ONLY for N14)
    fwer_mode = spec["fwer_mode"]
    fwer_verdict = "NA"
    if fwer_mode == "FAMILY":
        k_fp = int(scheme_metrics["family_nominal_reject_count"])
        k_g1_fp = int(scheme_metrics.get("family_full_g1_promote_count", 0))
        fwer_verdict = combine_verdicts([judge_fwer_count(k_fp, n), judge_fwer_count(k_g1_fp, n)])
        sub_verdicts.append(fwer_verdict)
        if fwer_verdict != "PASS":
            reasons.append(f"FWER_FAMILY:nom={k_fp},g1={k_g1_fp}/{n}={fwer_verdict}")
    elif fwer_mode == "SLOT1_ONLY":
        k_fp = int(scheme_metrics["slot1_nominal_reject_count"])
        k_g1_fp = int(scheme_metrics.get("slot1_full_g1_promote_count", 0))
        fwer_verdict = combine_verdicts([judge_fwer_count(k_fp, n), judge_fwer_count(k_g1_fp, n)])
        sub_verdicts.append(fwer_verdict)
        if fwer_verdict != "PASS":
            reasons.append(f"FWER_SLOT1:nom={k_fp},g1={k_g1_fp}/{n}={fwer_verdict}")
    elif fwer_mode == "SLOT2_ONLY":
        k_fp = int(scheme_metrics["slot2_nominal_reject_count"])
        k_g1_fp = int(scheme_metrics.get("slot2_full_g1_promote_count", 0))
        fwer_verdict = combine_verdicts([judge_fwer_count(k_fp, n), judge_fwer_count(k_g1_fp, n)])
        sub_verdicts.append(fwer_verdict)
        if fwer_verdict != "PASS":
            reasons.append(f"FWER_SLOT2:nom={k_fp},g1={k_g1_fp}/{n}={fwer_verdict}")

    # 2. 4-arm conditional coverage check (§6.1, §6.7.4)
    cov_verdict = "NA"
    if spec["check_coverage"]:
        c4 = [int(x) for x in scheme_metrics["cond_coverage_counts_4arm"]]
        k_cov = min(c4)
        if int(scheme_metrics["cond_coverage_min_arm_count"]) != k_cov:
            sub_verdicts.append("FAIL")
            reasons.append("COND_COVERAGE_MIN_MISMATCH")
        cov_verdict = judge_coverage_count(k_cov, n)
        sub_verdicts.append(cov_verdict)
        if cov_verdict != "PASS":
            reasons.append(f"COND_COVERAGE:{k_cov}/{n}={cov_verdict}")

    # 3. Power check (delta Holm nominal & 2*delta complete G1 promotion)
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

    # 4. Zero-bias & IUT upper-bias check (§8.4)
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
        elif bias_mode == "SLOT1_Y_ZERO":
            if abs(float(b["s1_Y"]["mean"])) > ZERO_ARM_MAX_ABS_BIAS or abs(float(b["s1_Y"]["median"])) > ZERO_ARM_MAX_ABS_BIAS:
                bias_ok = False
                reasons.append("SLOT1_Y_ZERO_BIAS_FAIL")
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


def select_confirm_scheme_from_formal(formal_by_scheme: Dict[str, Dict[str, Dict[str, Any]]]) -> Dict[str, Any]:
    """Freeze CONFIRM scheme ONCE before opening CONFIRM based strictly on completed FORMAL (§8.1)."""
    eval_5d = {eid: evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=formal_by_scheme["calendar_5d"][eid]) for eid in FORMAL_ENV_IDS}
    eval_10d = {eid: evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=formal_by_scheme["calendar_10d"][eid]) for eid in FORMAL_ENV_IDS}
    v5 = combine_verdicts([eval_5d[e]["env_verdict"] for e in FORMAL_ENV_IDS])
    v10 = combine_verdicts([eval_10d[e]["env_verdict"] for e in FORMAL_ENV_IDS])

    non_dep_5d_ok = all(eval_5d[e]["env_verdict"] == "PASS" for e in FORMAL_ENV_IDS if e not in DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS)
    dep_5d_fail = any(eval_5d[e]["env_verdict"] != "PASS" for e in DEPENDENCE_FALLBACK_TRIGGER_ENV_IDS)
    if v5 != "PASS" and non_dep_5d_ok and dep_5d_fail and v10 == "PASS":
        return {"selected_confirm_scheme": "calendar_10d", "fallback_10d_triggered": True, "formal_5d_verdict": v5, "formal_10d_verdict": v10}
    return {"selected_confirm_scheme": "calendar_5d", "fallback_10d_triggered": False, "formal_5d_verdict": v5, "formal_10d_verdict": v10}


def recompute_formal_calibration_verdict(
    *,
    formal_by_scheme: Dict[str, Dict[str, Dict[str, Any]]],
    confirm_by_selected_scheme: Dict[str, Dict[str, Any]],
    selected_confirm_scheme: str,
    fallback_10d_triggered: bool,
    base_rate_stress_020: Dict[str, Dict[str, Any]],
    base_rate_stress_050: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Bottom-up final verdict for FULL_FORMAL mode (§8.1, §8.5)."""
    sel_check = select_confirm_scheme_from_formal(formal_by_scheme)
    if sel_check["selected_confirm_scheme"] != selected_confirm_scheme or bool(sel_check["fallback_10d_triggered"]) != bool(fallback_10d_triggered):
        raise ValueError(f"CONFIRM_SCHEME_FREEZE_MISMATCH:{selected_confirm_scheme}!={sel_check['selected_confirm_scheme']}")

    eval_formal = {eid: evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=formal_by_scheme[selected_confirm_scheme][eid]) for eid in FORMAL_ENV_IDS}
    eval_confirm = {eid: evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=confirm_by_selected_scheme[eid]) for eid in FORMAL_ENV_IDS}
    eval_br20 = {eid: evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=m) for eid, m in base_rate_stress_020.items()}
    eval_br50 = {eid: evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=m) for eid, m in base_rate_stress_050.items()}

    vf = combine_verdicts([eval_formal[e]["env_verdict"] for e in FORMAL_ENV_IDS])
    vc = combine_verdicts([eval_confirm[e]["env_verdict"] for e in FORMAL_ENV_IDS])
    v20 = combine_verdicts([eval_br20[e]["env_verdict"] for e in eval_br20])
    v50 = combine_verdicts([eval_br50[e]["env_verdict"] for e in eval_br50])
    v_all = combine_verdicts([vf, vc, v20, v50])

    if v_all == "PASS":
        res = "CALIBRATION_PASS_10D_FALLBACK" if fallback_10d_triggered else "CALIBRATION_PASS_5D_PRIMARY"
    elif v_all == "HOLD":
        res = "CALIBRATION_HOLD"
    else:
        res = "CALIBRATION_FAIL"

    return {
        "calibration_result": res,
        "selected_sync_scheme": selected_confirm_scheme,
        "fallback_10d_triggered": bool(fallback_10d_triggered),
        "formal_5d_verdict": sel_check["formal_5d_verdict"],
        "formal_10d_verdict": sel_check["formal_10d_verdict"],
        "formal_selected_verdict": vf,
        "confirm_selected_verdict": vc,
        "base_rate_020_verdict": v20,
        "base_rate_050_verdict": v50,
    }
