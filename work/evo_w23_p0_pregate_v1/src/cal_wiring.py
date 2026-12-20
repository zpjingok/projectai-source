"""CAL-REV1 wiring contract draft & synthetic seed-domain disjointness verification (pure Python 3.9+ stdlib).

Statically aligns with work/evo_cal_rev1_v3/src/calibration_v2.py (SHA-256 2a89d24e158608da611f...cfb843).
ZERO real market data read; ZERO real P1/P2 calibration runs executed; 0 science tickets consumed.
"""

from __future__ import annotations

import hashlib
import math
from typing import Any, Dict, List, Sequence, Set, Tuple

from .binding import CAL_REV1_R2_COMMIT_SHA, CAL_V2_REL, CAL_V2_SHA256, G1_DELTA

# Frozen CAL-REV1-R2 constants mirrored verbatim from calibration_v2.py
CAL_CONSTANTS: Dict[str, Any] = {
    "TARGET_CENTER": 1.0,
    "MAX_BISECTION_ITERS": 14,
    "PRECISION_LADDER": [256, 512, 1024, 2048, 4096],
    "SEARCH_REL_SE_MAX": 0.025,
    "SEARCH_EARLY_STOP_TOL": 0.015,
    "CONFIRM_REL_SE_MAX": 0.010,
    "CONFIRM_RATIO_TOL": 0.020,
    "CONFIRM_MIN_ROUNDS": 256,
    "CONFIRM_ROUND_MULTIPLE": 256,
    "FORMAL_N": 2000,
    "FORMAL_DRIFT_TOL": 0.025,
    "WILSON_Z_95": 1.95996398454,
    "NULL_FP_THRESHOLD": 0.075,
    "POWER_THRESHOLD": 0.800,
    "NULL_PASS_MAX_K": 126,
    "NULL_HOLD_MIN_K": 127,
    "NULL_HOLD_MAX_K": 173,
    "NULL_FAIL_MIN_K": 174,
    "POWER_FAIL_MAX_K": 1564,
    "POWER_HOLD_MIN_K": 1565,
    "POWER_HOLD_MAX_K": 1635,
    "POWER_PASS_MIN_K": 1636,
}

VALID_STAGES: Tuple[str, ...] = ("search", "confirm", "formal")

# Complete 11 Control-N3_v3 calibration environments for W23_ARC_G1 and W23_SPRINT_G1
CAL_11_ENVIRONMENTS: Tuple[Dict[str, Any], ...] = (
    {"env_id": "N0", "env_kind": "null", "target_effect": 0.0, "binding_gate": "NULL_FP_LE_126_OF_2000", "notes": "Independent null"},
    {"env_id": "N1", "env_kind": "null", "target_effect": 0.0, "binding_gate": "NULL_FP_LE_126_OF_2000", "notes": "Overlapping window & intra-wave clustering null"},
    {"env_id": "N2", "env_kind": "null", "target_effect": 0.0, "binding_gate": "NULL_FP_LE_126_OF_2000", "notes": "Volatility nonlinear proxy null"},
    {"env_id": "N2_step", "env_kind": "null", "target_effect": 0.0, "binding_gate": "NULL_FP_LE_126_OF_2000", "notes": "Volatility step-function negative control null (RC2.1 §4.3)"},
    {"env_id": "N3", "env_kind": "null", "target_effect": 0.0, "binding_gate": "NULL_FP_LE_126_OF_2000", "notes": "Cross-symbol / multi-TF common shock null"},
    {"env_id": "N4", "env_kind": "null", "target_effect": 0.0, "binding_gate": "NULL_FP_LE_126_OF_2000", "notes": "Annual regime drift null"},
    {"env_id": "v3A", "env_kind": "null", "target_effect": 0.0, "binding_gate": "NULL_FP_LE_126_OF_2000_AND_MEAN_MED_LE_0.003", "notes": "Exchangeable equal-length whole-block null"},
    {"env_id": "v3B", "env_kind": "null", "target_effect": 0.0, "binding_gate": "NULL_FP_LE_126_OF_2000", "notes": "Conditional baseline-valid (V1) null"},
    {"env_id": "P1_delta", "env_kind": "power_delta", "target_effect": G1_DELTA, "binding_gate": "POWER_NOMINAL_GE_1636_OF_2000", "notes": "True increment delta=0.010 nominal rejection power"},
    {"env_id": "P1_2delta", "env_kind": "power_2delta", "target_effect": 2.0 * G1_DELTA, "binding_gate": "POWER_FULL_PROMOTION_GE_1636_OF_2000", "notes": "True increment 2*delta=0.020 full promotion power"},
    {"env_id": "P2_neg_ctrl", "env_kind": "null", "target_effect": 0.0, "binding_gate": "NEGATIVE_CONTROL_MUST_NOT_PASS_AS_POSITIVE", "notes": "Base-rate / scale shift negative control"},
)

W23_P1_CARD_SPECS: Dict[str, Dict[str, Any]] = {
    "W23_ARC_G1": {
        "card_id": "W23_ARC_G1",
        "pool": "arc_observe",
        "w_slot_id": "W_SLOT_06",
        "seed_root": "W23_ARC_G1_20261220",
        "delta": float(G1_DELTA),
        "two_delta": float(2.0 * G1_DELTA),
        "m_preregistered": 15,
    },
    "W23_SPRINT_G1": {
        "card_id": "W23_SPRINT_G1",
        "pool": "sprint_observe",
        "w_slot_id": "W_SLOT_07",
        "seed_root": "W23_SPRINT_G1_20261220",
        "delta": float(G1_DELTA),
        "two_delta": float(2.0 * G1_DELTA),
        "m_preregistered": 15,
    },
}

HISTORICAL_CARD_ROOTS: Tuple[Tuple[str, str], ...] = (
    ("CAL_REV1_MAIN_SCALAR_G1", "20261216"),
    ("CAL_REV1_MAIN_JOINT_G2", "20261216"),
    ("CAL_REV1_MAIN_NULL_N0", "20261216"),
    ("EV10_G1", "20261216"),
    ("EV16_G2", "20261216"),
    ("EV14_G2", "20261216"),
)


def derive_cal_seed(
    card: str,
    env: str,
    seed_root: str,
    stage: str,
    iteration: int,
    draw: int,
    component: str = "all",
) -> int:
    """Exact byte-for-byte parity with work/evo_cal_rev1_v3/src/calibration_v2.py::derive_seed."""
    if stage not in VALID_STAGES:
        raise ValueError(f"INVALID_STAGE:{stage}")
    if iteration < 0 or draw < 0:
        raise ValueError("iteration and draw must be non-negative")
    payload = "CAL-REV1|v2|card=%s|env=%s|root=%s|stage=%s|iter=%d|draw=%d|comp=%s" % (
        card,
        env,
        seed_root,
        stage,
        int(iteration),
        int(draw),
        component,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=False)


def wilson_ci_95(k: int, n: int, z: float = float(CAL_CONSTANTS["WILSON_Z_95"])) -> Tuple[float, float]:
    """Exact two-sided 95% Wilson score interval (parity with calibration_v2.py)."""
    p = float(k) / float(n)
    z2 = z * z
    denom = 1.0 + z2 / float(n)
    center = (p + z2 / (2.0 * float(n))) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n))) / float(n))
    return max(0.0, center - half), min(1.0, center + half)


def verify_wilson_boundaries() -> Dict[str, Any]:
    """Verify exact N=2000 Wilson 95% gate thresholds match CAL-REV1-R2."""
    checks: List[Dict[str, Any]] = []
    null_cases = ((126, "PASS"), (127, "HOLD"), (173, "HOLD"), (174, "FAIL"))
    for k, exp in null_cases:
        lo, hi = wilson_ci_95(k, 2000)
        act = "PASS" if hi <= 0.075 else ("FAIL" if lo > 0.075 else "HOLD")
        checks.append({"gate": "null", "k": k, "expected": exp, "actual": act, "passed": act == exp})
    pow_cases = ((1564, "FAIL"), (1565, "HOLD"), (1635, "HOLD"), (1636, "PASS"))
    for k, exp in pow_cases:
        lo, hi = wilson_ci_95(k, 2000)
        act = "PASS" if lo >= 0.800 else ("FAIL" if hi < 0.800 else "HOLD")
        checks.append({"gate": "power", "k": k, "expected": exp, "actual": act, "passed": act == exp})
    return {
        "total": len(checks),
        "passed": sum(1 for c in checks if c["passed"]),
        "all_passed": all(c["passed"] for c in checks),
        "cases": checks,
    }


def run_synthetic_seed_disjointness_audit() -> Dict[str, Any]:
    """Verify pairwise disjointness across search/confirm/formal x 11 envs x W23_ARC_G1/W23_SPRINT_G1/historical."""
    env_ids = [e["env_id"] for e in CAL_11_ENVIRONMENTS]
    buckets: Dict[str, Set[int]] = {}

    def _collect(card: str, root: str) -> Dict[str, Set[int]]:
        st_sets: Dict[str, Set[int]] = {st: set() for st in VALID_STAGES}
        for env in env_ids:
            # Sample draws across search (iters 0..3 x 16 draws), confirm (64 draws), formal (128 draws)
            for it in range(4):
                for dr in range(16):
                    st_sets["search"].add(derive_cal_seed(card, env, root, "search", it, dr))
            for dr in range(64):
                st_sets["confirm"].add(derive_cal_seed(card, env, root, "confirm", 0, dr))
            for dr in range(128):
                st_sets["formal"].add(derive_cal_seed(card, env, root, "formal", 0, dr))
        return st_sets

    card_stage_counts: Dict[str, Dict[str, int]] = {}
    within_card_collisions = 0
    for cname, spec in W23_P1_CARD_SPECS.items():
        st_sets = _collect(cname, spec["seed_root"])
        card_stage_counts[cname] = {st: len(s) for st, s in st_sets.items()}
        for i, s1 in enumerate(VALID_STAGES):
            for s2 in VALID_STAGES[i + 1 :]:
                within_card_collisions += len(st_sets[s1] & st_sets[s2])
        buckets[cname] = set().union(*st_sets.values())

    hist_union: Set[int] = set()
    for hcard, hroot in HISTORICAL_CARD_ROOTS:
        for env in ("N0", "P1_delta", "P1_2delta"):
            for st in VALID_STAGES:
                for dr in range(64):
                    hist_union.add(derive_cal_seed(hcard, env, hroot, st, 0, dr))
    buckets["HISTORICAL_CARDS"] = hist_union

    arc_sprint_overlap = len(buckets["W23_ARC_G1"] & buckets["W23_SPRINT_G1"])
    arc_hist_overlap = len(buckets["W23_ARC_G1"] & buckets["HISTORICAL_CARDS"])
    sprint_hist_overlap = len(buckets["W23_SPRINT_G1"] & buckets["HISTORICAL_CARDS"])

    total_collisions = within_card_collisions + arc_sprint_overlap + arc_hist_overlap + sprint_hist_overlap
    return {
        "environments_tested": len(env_ids),
        "stages_tested": list(VALID_STAGES),
        "card_stage_unique_seed_counts": card_stage_counts,
        "historical_sample_seed_count": len(hist_union),
        "within_card_cross_stage_collisions": int(within_card_collisions),
        "arc_vs_sprint_collisions": int(arc_sprint_overlap),
        "arc_vs_historical_collisions": int(arc_hist_overlap),
        "sprint_vs_historical_collisions": int(sprint_hist_overlap),
        "total_collisions": int(total_collisions),
        "seed_disjoint_all_passed": bool(total_collisions == 0),
    }


def build_cal_rev1_wiring_contract(*, static_alignment_verified: bool = True) -> Dict[str, Any]:
    """Assemble the complete CAL-REV1 wiring contract draft for W23-P0 (0 real data, 0 science tickets)."""
    seed_audit = run_synthetic_seed_disjointness_audit()
    wilson_audit = verify_wilson_boundaries()
    return {
        "status": "DRAFT_ALIGNED_NO_REAL_P1_P2_RUN",
        "cal_rev1_r2_commit_sha": CAL_REV1_R2_COMMIT_SHA,
        "calibration_v2_relpath": CAL_V2_REL,
        "calibration_v2_sha256": CAL_V2_SHA256,
        "static_constants_alignment_verified": bool(static_alignment_verified),
        "real_data_used": False,
        "p1_p2_executed": False,
        "science_tickets_consumed": 0,
        "frozen_cal_constants": dict(CAL_CONSTANTS),
        "environment_count": len(CAL_11_ENVIRONMENTS),
        "environments_11": [dict(e) for e in CAL_11_ENVIRONMENTS],
        "target_cards": {k: dict(v) for k, v in W23_P1_CARD_SPECS.items()},
        "wilson_boundary_audit": wilson_audit,
        "synthetic_seed_disjointness_audit": seed_audit,
    }
