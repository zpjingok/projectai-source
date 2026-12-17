"""Pure-Stdlib Step 3 Governance, Ambiguity Flip, Holm-Bonferroni & Scientific Verdict Contracts for E03.

Zero third-party dependencies (pure Python standard library only) so cloud Linux `x86_64` can
independently verify all `E03 Step 3` guardrails (`S3-G1 .. S3-G5` & `E03-G1 .. E03-G5`):
- Exact `m=10` Holm-Bonferroni step-down adjuster for 10-block morphology diagnostics;
- Exact `AMBIGUOUS_SAME_BAR` direction-flip detector across `{drop, as_pos_1, as_neg_0}`;
- Single-source-of-truth `evaluate_e03_step3_science_verdict` locked directly onto Step 2's
  verified `evaluate_e03_step3_joint_decision_rule` (`LOCKED_STEP3_DECISION_RULE_STR`);
- `BLUEPRINT_RC2.md` §10 downstream transition eligibility matrix (`FILL_BRIDGE_G0` hard block);
- Static AST scanner for `S3-G5` zero-archive-reopen, zero-legacy-OOF, and `HAZ-E03-01` isolation.
"""

from __future__ import annotations

import ast
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from e03_contracts import (
    ALERT_BUDGET_FRACTION,
    EARLY_BREAKDOWN_DIFF_UB_MAX,
    E03ContractError,
    EXPECTED_LEDGER_318_SHA256,
    EXPECTED_LEDGER_HEAD317_SHA256,
    EXPECTED_LEDGER_LINE_COUNT,
    FILL_BRIDGE_G0_STATUS,
    G1_DELTA_AUC_TARGET,
    HISTORICAL_INCIDENT_ID,
    P1_05_PROXY_HOLD_THRESHOLD,
    P1_05_STRONG_RETENTION_MIN,
    R_CLIP_MEAN_DIFF_LB_MIN,
    RIGHT_TAIL_RECALL_DIFF_LB_MIN,
    RIGHT_TAIL_RECALL_RETENTION_MIN,
)
from e03_step2_contracts import (
    EXPECTED_CALIBRATION_PASS_STATUS,
    G1_DELTA_TARGET_LOCKED,
    SEALED_STEP1_REVIEW_ZIP_SHA256,
    STEP1_APPROVED_COMMIT,
    evaluate_e03_step3_joint_decision_rule,
)

AUTHORIZED_STAGE_STEP3: str = "STEP_3_SINGLE_SHOT_OUTER_UNBLIND_CLOSURE"
STEP3_REVISION_ID: str = "E03_STEP3_OUTER_UNBLIND_CLOSURE"
STEP2_APPROVED_COMMIT: str = "c5cd953f14ed9b160f7334e2df5d1e62a08b705b"
SEALED_STEP2_REVIEW_ZIP_SHA256: str = "6053fc0678770a075eaaadaf62bf192fa165376715573fcc5f7d5b2c503dc29b"
SEALED_LOCAL_SCALARS_PARQUET_SHA256: str = "77b212f388e0913fe156523f718d2ece4b2ab1cf27555e03c73f655c911779e6"
EXPECTED_PROTECTED_COUNT_STEP3: int = 165  # 144 from Step 2 + 21 newly sealed Step 2 tracked files

STEP3_BOOTSTRAP_DRAWS: int = 20000
STEP3_BOOT_SEED: int = 20261216
HOLM_BLOCK10_M: int = 10
G1_L1O_RETENTION_MIN: float = 0.60
G1_MIN_POSITIVE_YEARS: int = 3

ALLOWED_E03_SCIENCE_VERDICTS: frozenset[str] = frozenset(
    {"REVIEW", "STRONG_EVIDENCE", "STOP_CONFIG", "KNOWLEDGE_ONLY", "HOLD", "INVALID"}
)

FIVE_RUNGS_BRIDGE_KEYS: Tuple[str, ...] = (
    "Rung0_Legacy_Y14_Unilateral_O_t1_2t",
    "Rung0_E02_Y60_Unilateral_O_t1_2t",
    "Rung1_FP_R2_NEXT_2T",
    "Rung2_FP_R2_NEXT_1T",
    "Rung2b_Aux_FP_R2_NEXT_FEE0SLIP",
    "Rung3_FP_R2_NEXT_0T",
    "Rung4_Primary_FP_WORLD_CLOSE_0T",
)

AMBIGUITY_5_MODES_KEYS: Tuple[str, ...] = (
    "mode_1_drop_ambiguous",
    "mode_2_ambiguous_as_pos_1",
    "mode_3_ambiguous_as_neg_0_primary",
    "mode_4_resolved_only_clean_vs_eb",
    "mode_5_decile_and_top30_4state_contingency",
)


def holm_bonferroni_adjust(
    p_values_by_name: Mapping[str, float],
    *,
    alpha: float = 0.05,
    expected_m: int | None = None,
) -> Dict[str, Dict[str, Any]]:
    """Deterministic Holm-Bonferroni step-down FWER adjuster (`BLUEPRINT_RC2.md` §4.2 L252)."""
    items = sorted(((float(p), str(k)) for k, p in p_values_by_name.items()), key=lambda t: (t[0], t[1]))
    m = len(items)
    if expected_m is not None and m != int(expected_m):
        raise E03ContractError("HOLM_FAMILY_SIZE_MISMATCH", f"Expected m={expected_m}, got {m}")
    if m == 0:
        raise E03ContractError("HOLM_EMPTY_FAMILY", "Cannot run Holm-Bonferroni on empty family")

    out: Dict[str, Dict[str, Any]] = {}
    running_max_adj = 0.0
    chain_alive = True
    for rank_0, (p_raw, name) in enumerate(items):
        if not math.isfinite(p_raw) or p_raw < 0.0 or p_raw > 1.0:
            raise E03ContractError("HOLM_INVALID_P", f"Invalid p={p_raw} for {name}")
        denom = m - rank_0
        thr_step = float(alpha) / float(denom)
        adj_p = min(1.0, max(running_max_adj, p_raw * float(denom)))
        running_max_adj = adj_p
        if chain_alive and p_raw <= thr_step:
            rej = True
        else:
            rej = False
            chain_alive = False
        out[name] = {
            "family_m": m,
            "holm_rank": rank_0 + 1,
            "p_raw_one_sided": p_raw,
            "holm_step_threshold": round(thr_step, 8),
            "p_holm_adjusted": round(adj_p, 8),
            "holm_rejected_alpha_0p05": rej,
        }
    return out


def evaluate_ambiguity_direction_flip(
    *,
    mode_drop_delta_auc: float,
    mode_pos1_delta_auc: float,
    mode_neg0_delta_auc: float,
    zero_eps: float = 1e-12,
) -> Dict[str, Any]:
    """`E03-G2 / S3-G2` hard gate: check whether `ΔAUC` sign flips across the 3 `AMBIGUOUS_SAME_BAR` treatments
    (① drop ambiguous, ② ambiguous = 1, ③ ambiguous = 0 [primary]). Any direction flip forces `HOLD`!
    """
    vals = {
        "mode_1_drop_ambiguous": float(mode_drop_delta_auc),
        "mode_2_ambiguous_as_pos_1": float(mode_pos1_delta_auc),
        "mode_3_ambiguous_as_neg_0_primary": float(mode_neg0_delta_auc),
    }
    for k, v in vals.items():
        if not math.isfinite(v):
            raise E03ContractError("NONFINITE_AMBIGUITY_DELTA", f"{k}={v}")

    def _sgn(x: float) -> int:
        if x > zero_eps:
            return 1
        if x < -zero_eps:
            return -1
        return 0

    signs = {k: _sgn(v) for k, v in vals.items()}
    unique_signs = set(signs.values())
    has_pos = 1 in unique_signs
    has_neg = -1 in unique_signs
    flipped = bool(has_pos and has_neg)
    max_shift = max(abs(v - vals["mode_3_ambiguous_as_neg_0_primary"]) for v in vals.values())

    return {
        "deltas_by_mode": {k: round(v, 6) for k, v in vals.items()},
        "signs_by_mode": signs,
        "direction_flipped": flipped,
        "ambiguous_sensitivity_no_flip": not flipped,
        "max_abs_delta_shift_vs_primary": round(max_shift, 8),
    }


def evaluate_e03_step3_science_verdict(
    *,
    calibration_passed: bool,
    boot_valid_95pct_ok: bool,
    mean_4yr_delta_auc: float,
    decision_one_sided_95_bonf_low: float,
    conservative_one_sided_95_high: float,
    conservative_two_sided_95_high: float,
    conservative_p_one_sided: float,
    brier_not_worse: bool,
    n_positive_years: int,
    within_sym_yr_tf_delta_auc: float,
    leave_top1_symbol_retention: float,
    ambiguous_sensitivity_no_flip: bool,
    p1_05_strong_proxy_hold: bool,
    p1_05_v1_underfit_flag: bool,
    p1_05_spline_retains_60pct_and_lb_pos: bool,
    p1_05_tree_retains_60pct_and_lb_pos: bool,
    p1_05_within_tf_q5_positive: bool,
    right_tail_passed: bool,
    eb_ni_passed_both_modes: bool,
    eb_worsened_stop_any_mode: bool,
    eb_worst_point_diff: float,
    eb_worst_one_sided_95_ub: float,
    rclip_ni_passed_both_modes: bool,
    rclip_worsened_stop_any_mode: bool,
    rclip_worst_point_diff: float,
    rclip_worst_one_sided_95_lb: float,
    intrawave_first_signal_neg_late_warning: bool = False,
    delta_target: float = G1_DELTA_TARGET_LOCKED,
) -> Dict[str, Any]:
    """Single-source-of-truth `E03 Step 3` (`A2 30m WORLD_CLOSE`, `m=1`) 5-gate joint scientific verdict engine.

    Directly invokes Step 2's locked `evaluate_e03_step3_joint_decision_rule` (`S2-G1 / S3-G3`), guaranteeing
    100% consistency between Step 2 calibration and Step 3 unblind adjudication:
    1. Zero threshold relaxation (`delta = +0.010`, `EB_UB <= +1.0pp`, `R_clip_LB >= -0.05 ATR60`);
    2. Early-Breakdown or Truncated-Endpoint worsening -> `STOP_CONFIG`;
    3. `AMBIGUOUS_SAME_BAR` direction flip -> `HOLD`;
    4. All 5 gates (`G1 + P1-05 + RightTail + EB_NI + RClip_NI`) pass (and no late-trigger-only warning)
       -> `STRONG_EVIDENCE` (if 1-sided 95% LB `> +0.010`) else `REVIEW`;
    5. Null not rejected AND paired 1-sided/2-sided 95% UB `< +0.010` AND NI passed -> `STOP_CONFIG`;
    6. Otherwise (finite-sample 294w/yr underpowered or wide NI CI) -> `HOLD`!
    """
    dt = float(delta_target)
    if abs(dt - G1_DELTA_AUC_TARGET) > 1e-12:
        raise E03ContractError("DELTA_TARGET_TAMPERED", f"delta_target must remain 0.010, got {dt}")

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
        and bool(ambiguous_sensitivity_no_flip)
    )
    p1_05_passed = bool(
        (not bool(p1_05_strong_proxy_hold))
        and bool(p1_05_spline_retains_60pct_and_lb_pos)
        and bool(p1_05_tree_retains_60pct_and_lb_pos)
        and bool(p1_05_within_tf_q5_positive)
    )

    eb_ni_ok_calc = bool(
        eb_ni_passed_both_modes
        and float(eb_worst_point_diff) <= EARLY_BREAKDOWN_DIFF_UB_MAX
        and float(eb_worst_one_sided_95_ub) <= EARLY_BREAKDOWN_DIFF_UB_MAX
    )
    rc_ni_ok_calc = bool(
        rclip_ni_passed_both_modes
        and float(rclip_worst_point_diff) >= R_CLIP_MEAN_DIFF_LB_MIN
        and float(rclip_worst_one_sided_95_lb) >= R_CLIP_MEAN_DIFF_LB_MIN
    )

    locked_core_rule = evaluate_e03_step3_joint_decision_rule(
        marginal_null_rejected=null_rejected,
        marginal_full_g1_promoted=full_g1_passed,
        point_delta_auc=float(mean_4yr_delta_auc),
        paired_one_sided_95_ub_delta_auc=float(conservative_one_sided_95_high),
        p1_05_passed=p1_05_passed,
        right_tail_passed=bool(right_tail_passed),
        eb_point_diff=float(eb_worst_point_diff),
        eb_one_sided_95_ub=float(eb_worst_one_sided_95_ub),
        eb_worsened_stop=bool(eb_worsened_stop_any_mode),
        rclip_point_diff=float(rclip_worst_point_diff),
        rclip_one_sided_95_lb=float(rclip_worst_one_sided_95_lb),
        rclip_worsened_stop=bool(rclip_worsened_stop_any_mode),
        ambiguous_sensitivity_no_flip=bool(ambiguous_sensitivity_no_flip),
        delta_target=dt,
    )

    two_sided_ub_lt_delta = bool(math.isfinite(conservative_two_sided_95_high) and float(conservative_two_sided_95_high) < dt)
    one_sided_ub_lt_delta = bool(math.isfinite(conservative_one_sided_95_high) and float(conservative_one_sided_95_high) < dt)

    if (not calibration_passed) or (not boot_valid_95pct_ok):
        verdict = "HOLD"
        reason = "HOLD_CALIBRATION_OR_BOOTSTRAP_VALIDITY_NOT_MET"
    elif locked_core_rule == "STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED":
        verdict = "STOP_CONFIG"
        reason = "STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED"
    elif locked_core_rule == "HOLD_AMBIGUOUS_SAME_BAR_DIRECTION_FLIP":
        verdict = "HOLD"
        reason = "HOLD_AMBIGUOUS_SAME_BAR_DIRECTION_FLIP"
    elif locked_core_rule == "REVIEW":
        if intrawave_first_signal_neg_late_warning:
            verdict = "HOLD"
            reason = "HOLD_LATE_TRIGGER_ONLY_FIRST_SIGNAL_NEGATIVE_WARNING"
        elif float(decision_one_sided_95_bonf_low) > dt:
            verdict = "STRONG_EVIDENCE"
            reason = "STRONG_EVIDENCE_ALL_5_GATES_AND_ONE_SIDED_LB_GT_0P010"
        else:
            verdict = "REVIEW"
            reason = "REVIEW_ALL_5_GATES_NONINFERIOR_PASSED"
    elif locked_core_rule == "STOP_CONFIG_BELOW_DELTA_WITH_POWER":
        verdict = "STOP_CONFIG"
        reason = (
            "STOP_CONFIG_BELOW_DELTA_WITH_POWER_AND_V1_UNDERFIT_FLAG"
            if p1_05_v1_underfit_flag
            else "STOP_CONFIG_BELOW_DELTA_WITH_POWER"
        )
    else:
        verdict = "HOLD"
        if p1_05_strong_proxy_hold:
            reason = "HOLD_STRONG_CONTROL_PROXY_GE_0P005"
        elif (not null_rejected) and (not one_sided_ub_lt_delta):
            reason = "HOLD_UNDERPOWERED_AT_1DELTA_294W"
        elif not (eb_ni_ok_calc and rc_ni_ok_calc):
            reason = "HOLD_NONINFERIORITY_CI_WIDE_AT_294W"
        elif full_g1_passed and not p1_05_passed:
            reason = "HOLD_P1_05_STRONG_CONTROL_RETENTION_FAILED"
        elif full_g1_passed and not right_tail_passed:
            reason = "HOLD_RIGHT_TAIL_PROTECTION_NOT_MET"
        else:
            reason = "HOLD_BELOW_FULL_5GATE_PROMOTION_BAR"

    if verdict not in ALLOWED_E03_SCIENCE_VERDICTS:
        raise E03ContractError("UNEXPECTED_E03_VERDICT", verdict)

    return {
        "science_verdict": verdict,
        "science_verdict_reason_code": reason,
        "step2_locked_core_rule_output": locked_core_rule,
        "delta_target_locked": dt,
        "null_rejected_alpha_0p05": null_rejected,
        "full_g1_passed": full_g1_passed,
        "within_sym_yr_tf_positive": within_stratum_pos,
        "ambiguous_sensitivity_no_flip": bool(ambiguous_sensitivity_no_flip),
        "p1_05_passed": p1_05_passed,
        "p1_05_v1_underfit_flag": bool(p1_05_v1_underfit_flag),
        "p1_05_strong_proxy_hold": bool(p1_05_strong_proxy_hold),
        "right_tail_passed": bool(right_tail_passed),
        "eb_ni_passed_both_modes": eb_ni_ok_calc,
        "eb_worsened_stop_any_mode": bool(eb_worsened_stop_any_mode),
        "rclip_ni_passed_both_modes": rc_ni_ok_calc,
        "rclip_worsened_stop_any_mode": bool(rclip_worsened_stop_any_mode),
        "intrawave_first_signal_neg_late_warning": bool(intrawave_first_signal_neg_late_warning),
        "conservative_one_sided_95_high": round(float(conservative_one_sided_95_high), 6),
        "conservative_two_sided_95_high": round(float(conservative_two_sided_95_high), 6),
        "one_sided_95_upper_lt_0p010": one_sided_ub_lt_delta,
        "two_sided_95_upper_lt_0p010": two_sided_ub_lt_delta,
    }


def build_e03_blueprint_s10_downstream_matrix(
    *,
    e03_science_verdict: str,
    fill_bridge_g0_status: str = FILL_BRIDGE_G0_STATUS,
) -> List[Dict[str, Any]]:
    """Objective `BLUEPRINT_RC2.md` §10 downstream transition eligibility matrix after `E03` completion."""
    fill_signed = fill_bridge_g0_status == "FILL_BRIDGE_G0_PASS"
    e03_review = e03_science_verdict in ("REVIEW", "STRONG_EVIDENCE")
    return [
        {
            "work_order": "X20",
            "line": "R2_CANDIDATE_FREEZE_BRIDGE",
            "eligible_to_apply_after_e03_acceptance": bool(e03_review),
            "status": (
                "ELIGIBLE_TO_APPLY_PENDING_ZPJ_ORDER_MUST_PASS_X20_AND_D85"
                if e03_review
                else "BLOCKED_E03_NOT_REVIEW_NO_DIRECT_ENTRY_MORPHOLOGY_PROMOTION"
            ),
            "blueprint_s10_basis": (
                "BLUEPRINT_RC2 §05 E03 L358 & §10: X20 requires REVIEW/STRONG_EVIDENCE on E03 5-gate joint non-inferiority; "
                "even if REVIEW, still forbidden from distillation until X20 & D-85 pass."
            ),
        },
        {
            "work_order": "E04",
            "line": "R2_POST_EXIT_DRIFT",
            "eligible_to_apply_after_e03_acceptance": True,
            "status": "ELIGIBLE_TO_APPLY_PENDING_D86_OR_ZPJ_ORDER",
            "blueprint_s10_basis": (
                "BLUEPRINT_RC2 §02 & §10: E04 post-exit drift depends only on E01 verified exit keys & paths; "
                "independent of E02/E03 entry-filter increment."
            ),
        },
        {
            "work_order": "W20",
            "line": "W_FIRST_CONTRACTION_CENSUS",
            "eligible_to_apply_after_e03_acceptance": True,
            "status": "ELIGIBLE_TO_APPLY_PENDING_D86_OR_ZPJ_ORDER",
            "blueprint_s10_basis": (
                "BLUEPRINT_RC2 §02 & §10: Independent all-bar contraction census using E01 Layer-1 adapter; unaffected by E03 verdict."
            ),
        },
        {
            "work_order": "U20",
            "line": "U_UNCONDITIONAL_60M_BIG_MOVE_CENSUS",
            "eligible_to_apply_after_e03_acceptance": True,
            "status": "ELIGIBLE_TO_APPLY_PENDING_D86_OR_ZPJ_ORDER",
            "blueprint_s10_basis": (
                "BLUEPRINT_RC2 §02 & §10: Independent unconditional 60m all-bar census; unaffected by E03 verdict."
            ),
        },
        {
            "work_order": "R20",
            "line": "R_REGIME_STRUCTURE_CENSUS",
            "eligible_to_apply_after_e03_acceptance": True,
            "status": "ELIGIBLE_TO_APPLY_PENDING_D86_OR_ZPJ_ORDER",
            "blueprint_s10_basis": (
                "BLUEPRINT_RC2 §02 & §10: Independent regime census; unaffected by E03 verdict."
            ),
        },
        {
            "work_order": "H20",
            "line": "H_HAND_DRAWN_ANCHOR_CENSUS",
            "eligible_to_apply_after_e03_acceptance": True,
            "status": "ELIGIBLE_TO_APPLY_REQUIRES_ZPJ_ORDER_AND_ADDENDUM_REV1_1",
            "blueprint_s10_basis": (
                "ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1: requires ZPJ authorization for 2025-2026 <=t geometric template extraction (A24 skipped)."
            ),
        },
        {
            "work_order": "A31_A35_AND_V41",
            "line": "ACCOUNT_BACKTEST_AND_REAL_EXECUTION",
            "eligible_to_apply_after_e03_acceptance": bool(fill_signed and e03_review),
            "status": (
                "HARD_BLOCKED_BY_UNSIGNED_FILL_BRIDGE_G0"
                if not fill_signed
                else ("ELIGIBLE_PENDING_X20_AND_ZPJ" if e03_review else "BLOCKED_E03_NOT_REVIEW")
            ),
            "blueprint_s10_basis": (
                "E01/E02/E03 Governance Lock: FILL_BRIDGE_G0 remains BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED "
                "until independent zero-2026 core_v2 remediation is signed off."
            ),
        },
    ]


def scan_e03_step3_haz01_and_isolation_ast(step3_py_paths: Sequence[Path]) -> Dict[str, Any]:
    """Static AST audit for `E03 Step 3`:
    - Zero raw archive, mixed legacy cache, hand-drawn sample directory, or legacy OOF score reads in Step 3 code;
    - Verifies `INC-E01-S2-01` footnote exception ONLY for the exact documented string.
    """
    violations: List[Dict[str, Any]] = []
    forbidden_sources = (
        "tq-pro-archive",
        "runs/wo_inc01_20261215/local_cache",
        "r2p_oof_" + "predictions",
        "strategy-research-v2",
    )

    for p in sorted(step3_py_paths, key=lambda x: x.name):
        src = p.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(p))
        docstring_ids = set()
        if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant):
            docstring_ids.add(id(tree.body[0].value))
        for n0 in ast.walk(tree):
            if isinstance(n0, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n0.body:
                if isinstance(n0.body[0], ast.Expr) and isinstance(n0.body[0].value, ast.Constant):
                    docstring_ids.add(id(n0.body[0].value))

        if p.name in ("e03_step3_unblind.py",):
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstring_ids:
                    if "research-ui/data_adapter.py:945,1014" in node.value and "DCE_p" in node.value:
                        continue
                    for bad_s in forbidden_sources:
                        if bad_s in node.value:
                            violations.append({"file": p.name, "lineno": node.lineno, "violation": f"step3_forbidden_source:{bad_s}"})

    return {
        "files_checked": [p.name for p in sorted(step3_py_paths, key=lambda x: x.name)],
        "violations": violations,
        "passed": len(violations) == 0,
    }


__all__ = [
    "ALERT_BUDGET_FRACTION",
    "ALLOWED_E03_SCIENCE_VERDICTS",
    "AMBIGUITY_5_MODES_KEYS",
    "AUTHORIZED_STAGE_STEP3",
    "EARLY_BREAKDOWN_DIFF_UB_MAX",
    "EXPECTED_CALIBRATION_PASS_STATUS",
    "EXPECTED_LEDGER_318_SHA256",
    "EXPECTED_LEDGER_HEAD317_SHA256",
    "EXPECTED_LEDGER_LINE_COUNT",
    "EXPECTED_PROTECTED_COUNT_STEP3",
    "FILL_BRIDGE_G0_STATUS",
    "FIVE_RUNGS_BRIDGE_KEYS",
    "G1_DELTA_TARGET_LOCKED",
    "G1_L1O_RETENTION_MIN",
    "G1_MIN_POSITIVE_YEARS",
    "HISTORICAL_INCIDENT_ID",
    "HOLM_BLOCK10_M",
    "P1_05_PROXY_HOLD_THRESHOLD",
    "P1_05_STRONG_RETENTION_MIN",
    "R_CLIP_MEAN_DIFF_LB_MIN",
    "RIGHT_TAIL_RECALL_DIFF_LB_MIN",
    "RIGHT_TAIL_RECALL_RETENTION_MIN",
    "SEALED_LOCAL_SCALARS_PARQUET_SHA256",
    "SEALED_STEP1_REVIEW_ZIP_SHA256",
    "SEALED_STEP2_REVIEW_ZIP_SHA256",
    "STEP1_APPROVED_COMMIT",
    "STEP2_APPROVED_COMMIT",
    "STEP3_BOOTSTRAP_DRAWS",
    "STEP3_BOOT_SEED",
    "STEP3_REVISION_ID",
    "build_e03_blueprint_s10_downstream_matrix",
    "evaluate_ambiguity_direction_flip",
    "evaluate_e03_step3_science_verdict",
    "holm_bonferroni_adjust",
    "scan_e03_step3_haz01_and_isolation_ast",
]
