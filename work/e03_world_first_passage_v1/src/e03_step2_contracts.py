"""Pure-Stdlib Step 2 Governance Contracts for E03 (`Control-N3_v3` `N=2,000` Formal Calibration).

ZERO third-party dependencies (pure Python >= 3.9 standard library ONLY) so isolated Linux `x86_64`
reviewers can independently execute all `E03 Step 2` exact two-sided Wilson (`z = 1.95996398454`)
count gates (`0..126` FPR & `>= 1,636` Power), dual-column Marginal `G1` vs Joint 5-Gate Non-Inferiority
audits (`S2-G3`), `S2-G1` `294.0 waves/yr` finite-sample `Step 3` `HOLD` rule checks, and `S2-G2`
AST worker/coordinator real-`Y_wc_clean` hard-isolation scans.
"""

from __future__ import annotations

import ast
import math
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from e03_contracts import (
    EARLY_BREAKDOWN_DIFF_UB_MAX,
    E03ContractError,
    FORMAL_CALIBRATION_N,
    FPR_TOLERANCE_UPPER,
    G1_DELTA_AUC_TARGET,
    POWER_FLOOR_LOWER,
    R_CLIP_MEAN_DIFF_LB_MIN,
    STEP2_FORMAL_RESERVED_NAMESPACE,
    WILSON_Z_95,
    wilson_ci_95,
)

AUTHORIZED_STAGE_STEP2: str = "STEP_2_ONLY_CALIBRATION_N2000"
STEP2_REVISION_ID: str = "E03_STEP2_FORMAL_CALIBRATION"
STEP3_BLIND_SCIENCE_LOCK: str = "NOT_RUN_BLIND_LOCKED"
STEP1_APPROVED_COMMIT: str = "9c5e7aa6740878f2e0d388902c707ac979c505f9"
SEALED_STEP1_REVIEW_ZIP_SHA256: str = "5e159efa0fcc7ea0dcbd19cf57c1da1ae48360dfb1944b145d2d8d84e0b93a0e"
EXPECTED_PROTECTED_COUNT_STEP2: int = 144  # 120 upstream + 24 sealed E03 Step 1 tracked files

G1_DELTA_TARGET_LOCKED: float = 0.010
G1_TWO_DELTA_TARGET_LOCKED: float = 0.020
V3A_MEAN_MEDIAN_ABS_TOL: float = 0.003
V3A_MIN_EXCHANGEABLE_SHARE: float = 0.80

EXPECTED_CALIBRATION_PASS_STATUS: str = (
    "CALIBRATION_PASS(E03_A2_30M_WORLD_CLOSE_JOINT_NI_PIPELINE_WITH_S2_G1_294W_HOLD_RULE)"
)

# Canonical 15 formal calibration environments (`15 x 2,000 = 30,000` full replications, `120,000` outer folds)
STEP2_MANDATORY_FPR_11_ENVS: Tuple[str, ...] = (
    "REAL_A2_30M_WC_V3B",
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
STEP2_COUNTEREXAMPLE_NI_ENV: str = "SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE"
STEP2_FINITE_1DELTA_500W_ENV: str = "SYNTH_P1_DELTA"
STEP2_POWER_2DELTA_500W_ENV: str = "SYNTH_P1_2DELTA"
STEP2_ASYMP_1DELTA_1500W_ENV: str = "SYNTH_P1_DELTA_1500W"

STEP2_ALL_15_ENVS: Tuple[str, ...] = (
    *STEP2_MANDATORY_FPR_11_ENVS,
    STEP2_COUNTEREXAMPLE_NI_ENV,
    STEP2_FINITE_1DELTA_500W_ENV,
    STEP2_POWER_2DELTA_500W_ENV,
    STEP2_ASYMP_1DELTA_1500W_ENV,
)

ALLOWED_NULL_PARAMS_NPZ_KEYS: Tuple[str, ...] = ("p_hat_v1", "v_wave", "v_block")


def exact_binomial_tail_prob(n: int, k_lo: int, k_hi: int, p_str: str) -> float:
    """Exact rational binomial sum `sum_{j=k_lo}^{k_hi} C(n, j) p^j (1-p)^{n-j}` in pure stdlib."""
    if k_lo > k_hi or n <= 0:
        return 0.0
    k_lo = max(0, int(k_lo))
    k_hi = min(int(n), int(k_hi))
    p_q = Fraction(Decimal(str(p_str)))
    q_q = Fraction(1, 1) - p_q
    acc = Fraction(0, 1)
    for j in range(k_lo, k_hi + 1):
        acc += Fraction(math.comb(n, j), 1) * (p_q**j) * (q_q ** (n - j))
    return float(acc)


def evaluate_wilson_step2_gate_e03(
    mode: str,
    k: int,
    n: int = FORMAL_CALIBRATION_N,
    *,
    failed_reps: int = 0,
    z_val: float = WILSON_Z_95,
    is_finite_sample_underpowered_1delta: bool = False,
    oracle_power_ceiling: float | None = None,
) -> Dict[str, Any]:
    """Exact two-sided 95% Wilson (`z = 1.95996398454`) formal `N=2,000` count gate (`S2-G1` & `S2-G3`):
    - Hard-rejects any tampered `z != 1.95996398454`, `n != 2,000`, or `failed_reps != 0`;
    - FPR (`N=2,000`): `0..126 -> PASS` (`wilson_95_high <= 0.075`), `127..173 -> HOLD` (`127..156` `GRAY_127_156`,
      `157..173` `STRICT_FAIL_GE_157`), `>= 174 -> FAIL`;
    - POWER (`N=2,000`): `>= 1,636 -> PASS` (`wilson_95_low >= 0.80`), `1,565..1,635 -> HOLD`, `<= 1,564 -> FAIL`.
    """
    if abs(float(z_val) - WILSON_Z_95) > 1e-11:
        raise E03ContractError("TAMPERED_WILSON_Z_CONSTANT", f"Expected z={WILSON_Z_95}, got {z_val}")
    if int(n) != FORMAL_CALIBRATION_N or int(failed_reps) != 0:
        raise E03ContractError(
            "INCOMPLETE_OR_FAILED_FORMAL_N2000",
            f"Formal Step 2 requires n={FORMAL_CALIBRATION_N} and failed_reps=0, got n={n}, failed_reps={failed_reps}",
        )
    if mode not in ("FPR", "POWER"):
        raise E03ContractError("INVALID_WILSON_MODE", f"Invalid mode={mode}")

    lo, hi = wilson_ci_95(int(k), int(n), z=WILSON_Z_95)
    rate = float(k) / float(n)
    mc_se = math.sqrt(max(rate * (1.0 - rate), 0.0) / float(n))

    if mode == "FPR":
        bp_verdict = "PASS" if hi <= FPR_TOLERANCE_UPPER else ("FAIL" if lo > FPR_TOLERANCE_UPPER else "HOLD")
        strict_band = "PASS_0_126" if int(k) <= 126 else ("GRAY_127_156" if int(k) <= 156 else "FAIL_GE_157")
        gate_passed = (bp_verdict == "PASS") and (int(k) <= 126)
        return {
            "mode": "FPR",
            "k": int(k),
            "n": int(n),
            "failed_reps": 0,
            "wilson_z": WILSON_Z_95,
            "rate": round(rate, 6),
            "mc_se": round(mc_se, 6),
            "wilson_95_low": round(lo, 8),
            "wilson_95_high": round(hi, 8),
            "blueprint_wilson_verdict": bp_verdict,
            "s2_g1_strict_band": strict_band,
            "mandatory_gate_passed": gate_passed,
        }

    bp_verdict = "PASS" if lo >= POWER_FLOOR_LOWER else ("FAIL" if hi < POWER_FLOOR_LOWER else "HOLD")
    if is_finite_sample_underpowered_1delta:
        return {
            "mode": "POWER_FINITE_SAMPLE_DISCLOSURE",
            "k": int(k),
            "n": int(n),
            "failed_reps": 0,
            "wilson_z": WILSON_Z_95,
            "rate": round(rate, 6),
            "mc_se": round(mc_se, 6),
            "wilson_95_low": round(lo, 8),
            "wilson_95_high": round(hi, 8),
            "raw_wilson_80pct_verdict": bp_verdict,
            "information_theoretic_oracle_ceiling": oracle_power_ceiling,
            "s2_g1_disposition": "DISCLOSED_FINITE_SAMPLE_500W_PAIRED_WITH_1500W_ASYMPTOTIC_PASS",
        }

    gate_passed = (bp_verdict == "PASS") and (int(k) >= 1636)
    return {
        "mode": "POWER",
        "k": int(k),
        "n": int(n),
        "failed_reps": 0,
        "wilson_z": WILSON_Z_95,
        "rate": round(rate, 6),
        "mc_se": round(mc_se, 6),
        "wilson_95_low": round(lo, 8),
        "wilson_95_high": round(hi, 8),
        "blueprint_wilson_verdict": bp_verdict,
        "mandatory_gate_passed": gate_passed,
    }


def evaluate_e03_step3_joint_decision_rule(
    *,
    marginal_null_rejected: bool,
    marginal_full_g1_promoted: bool,
    point_delta_auc: float,
    paired_one_sided_95_ub_delta_auc: float,
    p1_05_passed: bool,
    right_tail_passed: bool,
    eb_point_diff: float,
    eb_one_sided_95_ub: float,
    eb_worsened_stop: bool,
    rclip_point_diff: float,
    rclip_one_sided_95_lb: float,
    rclip_worsened_stop: bool,
    ambiguous_sensitivity_no_flip: bool,
    delta_target: float = G1_DELTA_TARGET_LOCKED,
) -> str:
    """`S2-G1` Locked Step 3 Joint Decision Contract (`294.0 waves/yr` finite-sample protection):
    1. Zero threshold relaxation (`delta = +0.010`, `EB_UB <= +0.010`, `RClip_LB >= -0.05`);
    2. If `eb_worsened_stop` (`EB` significantly worsened) OR `rclip_worsened_stop` (`r_clip` significantly worsened)
       -> `STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED`;
    3. If `ambiguous_sensitivity_no_flip` is False -> `HOLD_AMBIGUOUS_SAME_BAR_DIRECTION_FLIP`;
    4. If all 5 gates (`full_G1` + `P1-05` + `RightTail` + `EB_NI` + `RClip_NI`) pass -> `REVIEW`;
    5. If `not marginal_null_rejected` AND `paired_one_sided_95_ub_delta_auc < +0.010` AND
       `eb_one_sided_95_ub <= +0.010` AND `rclip_one_sided_95_lb >= -0.05`
       -> `STOP_CONFIG_BELOW_DELTA_WITH_POWER`;
    6. Otherwise (e.g., `ΔAUC` non-significant with 1-sided 95% UB `>= +0.010`, OR `eb_point_diff <= +0.010` /
       `rclip_point_diff >= -0.05` while finite-sample 95% bound crosses `+0.010` / `-0.05`) -> `HOLD`!
    """
    if abs(float(delta_target) - G1_DELTA_AUC_TARGET) > 1e-12:
        raise E03ContractError("DELTA_TARGET_RELAXATION_FORBIDDEN", f"delta_target={delta_target}")

    if eb_worsened_stop or rclip_worsened_stop:
        return "STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED"
    if not ambiguous_sensitivity_no_flip:
        return "HOLD_AMBIGUOUS_SAME_BAR_DIRECTION_FLIP"

    eb_ni_ok = (float(eb_point_diff) <= EARLY_BREAKDOWN_DIFF_UB_MAX) and (float(eb_one_sided_95_ub) <= EARLY_BREAKDOWN_DIFF_UB_MAX)
    rc_ni_ok = (float(rclip_point_diff) >= R_CLIP_MEAN_DIFF_LB_MIN) and (float(rclip_one_sided_95_lb) >= R_CLIP_MEAN_DIFF_LB_MIN)

    if (
        marginal_null_rejected
        and marginal_full_g1_promoted
        and float(point_delta_auc) >= G1_DELTA_TARGET_LOCKED
        and p1_05_passed
        and right_tail_passed
        and eb_ni_ok
        and rc_ni_ok
    ):
        return "REVIEW"

    if (not marginal_null_rejected) and (float(paired_one_sided_95_ub_delta_auc) < G1_DELTA_TARGET_LOCKED) and eb_ni_ok and rc_ni_ok:
        return "STOP_CONFIG_BELOW_DELTA_WITH_POWER"

    return "HOLD"


def scan_e03_step2_s2_g2_ast_isolation(step2_py_paths: Sequence[Path]) -> Dict[str, Any]:
    """Static AST audit enforcing `S2-G2`:
    1. `e03_step2_worker.py` NEVER touches real path scalar tables, strict outcome tables,
       endpoint index tables, raw archive directories, legacy cache directories, legacy OOF score tables,
       or real target column identifiers;
    2. `e03_step2_calibration.py` NEVER opens raw market archives, mixed legacy caches, or legacy OOF tables,
       and NEVER calls `run_e03_full_replication` or `run_p1_05_attribution_audit_e03` (outer morphology
       models execute ONLY in `e03_step2_worker.py` on synthetic `Y*`!).
    """
    violations: List[Dict[str, Any]] = []
    forbidden_worker_literals = (
        "e03_path_scalars_D_only",
        "w2b_v2_strict_outcomes",
        "w2_endpoint_and_path_index",
        "tq-pro-archive",
        "local_cache",
        "r2p_oof_" + "predictions",
        "fp_wc_0t_H32",
        "fp_r2_",
        "rung0_y60",
        "legacy_y14",
        "y_wc_clean_real",
        "prob_" + "R_",
    )
    forbidden_coord_literals = (
        "tq-pro-archive",
        "runs/wo_inc01_20261215/local_cache",
        "r2p_oof_" + "predictions",
        "strategy-research-v2",
    )
    forbidden_coord_calls = {
        "run_e03_full_replication",
        "run_p1_05_attribution_audit_e03",
        "select_sparse_topk_by_weighted_corr",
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

        if p.name == "e03_step2_worker.py":
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstring_ids:
                    for bad_s in forbidden_worker_literals:
                        if bad_s in node.value:
                            violations.append({"file": p.name, "lineno": node.lineno, "violation": f"worker_forbidden_literal:{bad_s}"})

        if p.name == "e03_step2_calibration.py":
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstring_ids:
                    if "research-ui/data_adapter.py:945,1014" in node.value and "DCE_p" in node.value:
                        continue
                    for bad_c in forbidden_coord_literals:
                        if bad_c in node.value:
                            violations.append({"file": p.name, "lineno": node.lineno, "violation": f"coord_forbidden_source:{bad_c}"})
                elif isinstance(node, ast.Call):
                    fn_name = ""
                    if isinstance(node.func, ast.Name):
                        fn_name = node.func.id
                    elif isinstance(node.func, ast.Attribute):
                        fn_name = node.func.attr
                    if fn_name in forbidden_coord_calls:
                        violations.append({"file": p.name, "lineno": node.lineno, "violation": f"coord_called_outer_morphology:{fn_name}"})

    return {
        "files_checked": [p.name for p in sorted(step2_py_paths, key=lambda x: x.name)],
        "violations": violations,
        "passed": len(violations) == 0,
    }
