"""LC5-EVO-D1.2.1 / CAL-REV1-R2 — Synthetic Statistical Calibrator v2 (canonical receipt hash).

Pure Python 3.9.6 standard library ONLY (zero third-party imports).
Preserves 100% of v1 statistical thresholds & D1_2_1_ANTIGRAVITY.md §7.1–§7.5 semantics:
  - Pre-registered specification & 3-stage pairwise-disjoint SHA-256 -> uint64 seed derivation
  - Directional monotonicity & boundary reachability pre-check
  - Scalar symmetric bisection centered at 1.000 (max 14 iters), precision-only adaptive ladder
    [256, 512, 1024, 2048, 4096] (stop when rel_SE <= 0.025), best-point retention with earliest tie-break
  - Single independent confirm gate (variance-sized multiple of 256, min 256; rel_SE <= 0.010, |r-1| <= 0.020)
  - Formal injection drift audit (|r-1| <= 0.025 -> INJECTION_DRIFT_HOLD; NEVER masks FAIL or INVALID)
  - True bivariate coherent joint calibration (alternating component-wise bisection, max 4 cycles;
    rejects unknown coherence, single-param ratio mismatch, or separate marginal runs -> HOLD_JOINT_UNVERIFIED)
  - Preserved Control-N3_v3 exact N=2,000 two-sided 95% Wilson CI gates (z = 1.95996398454)

Remediations added in CAL-REV1-R1:
  - BLK-CAL-CLOUD-03: Frozen AuthorizedFormalRunManifest (external manifest_sha256 trust root,
    normalized (card_id, env_id) whitelist, single bound lock_dir) + atomic (card_id, env_id)
    Slot Lock (O_CREAT | O_EXCL | O_WRONLY + fsync) keyed STRICTLY by normalized (card_id, env_id)
    ONLY, alongside the full input lock; fail-closed on conflicts, crashes, or corrupt locks.
  - BLK-CAL-CODEX-04: Strictly read-only (0 draws) 4-way identity binding in verify_formal_replay:
    Frozen AuthorizedFormalRunManifest <-> (card_id, env_id) atomic Slot Lock <->
    full input lock (lock_key / inputs_sha256) <-> formal receipt (+ optional external summary binding).
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import os
import pathlib
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple


# =============================================================================================
# Frozen CAL-REV1 Constants (100% Preserved from v1; D1_2_1_ANTIGRAVITY.md §7.1–§7.4)
# =============================================================================================

TARGET_CENTER: float = 1.0
MAX_BISECTION_ITERS: int = 14
PRECISION_LADDER: Tuple[int, ...] = (256, 512, 1024, 2048, 4096)
SEARCH_REL_SE_MAX: float = 0.025
SEARCH_EARLY_STOP_TOL: float = 0.015

CONFIRM_REL_SE_MAX: float = 0.010
CONFIRM_RATIO_TOL: float = 0.020
CONFIRM_MIN_ROUNDS: int = 256
CONFIRM_ROUND_MULTIPLE: int = 256

FORMAL_N: int = 2000
FORMAL_DRIFT_TOL: float = 0.025

JOINT_MAX_CYCLES: int = 4

WILSON_Z_95: float = 1.95996398454
NULL_FP_THRESHOLD: float = 0.075
POWER_THRESHOLD: float = 0.800

VALID_STAGES: Tuple[str, ...] = ("search", "confirm", "formal")

_SLOT_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")


# =============================================================================================
# Structured Exceptions
# =============================================================================================

class SeedCollisionError(ValueError):
    """Raised on any cross-stage seed overlap, duplicate registration, or historical seed reuse."""

    code: str = "SEED_COLLISION"


class FormalLockRerunError(RuntimeError):
    """Raised when attempting to re-execute a formal run whose prior slot/input lock already exists."""

    code: str = "FORMAL_LOCK_RERUN_BLOCKED"


class FormalManifestError(PermissionError):
    """Raised when AuthorizedFormalRunManifest validation, slot whitelist, or lock_dir binding fails."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__("[%s]: %s" % (code, detail))
        self.code = code
        self.detail = detail


class ConfirmReuseError(RuntimeError):
    """Raised if a caller attempts to invoke the single-use confirm gate more than once."""

    code: str = "CONFIRM_RERUN_BLOCKED"


# =============================================================================================
# Exact Control-N3_v3 N = 2,000 Wilson 95% Gates (§7.4)
# =============================================================================================

def wilson_ci_95(k: int, n: int, z: float = WILSON_Z_95) -> Tuple[float, float]:
    """Exact two-sided 95% Wilson score interval."""
    if not isinstance(k, int) or isinstance(k, bool) or not isinstance(n, int) or isinstance(n, bool):
        raise ValueError("k and n must be strict integers")
    if n <= 0 or k < 0 or k > n:
        raise ValueError("Invalid binomial counts: k=%s, n=%s" % (k, n))
    p = float(k) / float(n)
    z2 = z * z
    denom = 1.0 + z2 / float(n)
    center = (p + z2 / (2.0 * float(n))) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n))) / float(n))
    lo = max(0.0, center - half)
    hi = min(1.0, center + half)
    return lo, hi


def evaluate_null_gate_2000(k: int, n: int, expected_n: int = FORMAL_N) -> Dict[str, Any]:
    """Null FP gate at threshold 0.075 (N=2,000 exact: <=126 PASS, 127..173 HOLD, >=174 FAIL)."""
    if (
        not isinstance(n, int)
        or isinstance(n, bool)
        or not isinstance(k, int)
        or isinstance(k, bool)
        or n != expected_n
        or k < 0
        or k > n
    ):
        return {
            "gate_type": "NULL_FP_0.075",
            "k": k,
            "n": n,
            "expected_n": expected_n,
            "rate": None,
            "wilson_lo": None,
            "wilson_hi": None,
            "threshold": NULL_FP_THRESHOLD,
            "verdict": "INVALID",
            "reason": "MISSING_OR_INVALID_ROUNDS_NO_BACKFILL",
        }
    lo, hi = wilson_ci_95(k, n, WILSON_Z_95)
    if hi <= NULL_FP_THRESHOLD:
        verdict = "PASS"
    elif lo > NULL_FP_THRESHOLD:
        verdict = "FAIL"
    else:
        verdict = "HOLD"
    return {
        "gate_type": "NULL_FP_0.075",
        "k": k,
        "n": n,
        "expected_n": expected_n,
        "rate": float(k) / float(n),
        "wilson_lo": lo,
        "wilson_hi": hi,
        "threshold": NULL_FP_THRESHOLD,
        "verdict": verdict,
        "reason": "WILSON_95_NULL_GATE",
    }


def evaluate_power_gate_2000(k: int, n: int, expected_n: int = FORMAL_N) -> Dict[str, Any]:
    """Power gate at threshold 0.800 (N=2,000 exact: >=1636 PASS, 1565..1635 HOLD, <=1564 FAIL)."""
    if (
        not isinstance(n, int)
        or isinstance(n, bool)
        or not isinstance(k, int)
        or isinstance(k, bool)
        or n != expected_n
        or k < 0
        or k > n
    ):
        return {
            "gate_type": "POWER_0.800",
            "k": k,
            "n": n,
            "expected_n": expected_n,
            "rate": None,
            "wilson_lo": None,
            "wilson_hi": None,
            "threshold": POWER_THRESHOLD,
            "verdict": "INVALID",
            "reason": "MISSING_OR_INVALID_ROUNDS_NO_BACKFILL",
        }
    lo, hi = wilson_ci_95(k, n, WILSON_Z_95)
    if lo >= POWER_THRESHOLD:
        verdict = "PASS"
    elif hi < POWER_THRESHOLD:
        verdict = "FAIL"
    else:
        verdict = "HOLD"
    return {
        "gate_type": "POWER_0.800",
        "k": k,
        "n": n,
        "expected_n": expected_n,
        "rate": float(k) / float(n),
        "wilson_lo": lo,
        "wilson_hi": hi,
        "threshold": POWER_THRESHOLD,
        "verdict": verdict,
        "reason": "WILSON_95_POWER_GATE",
    }


def evaluate_formal_env_gates(
    env_kind: str,
    k_nom: int,
    k_pro: int,
    n_rounds: int,
    expected_n: int = FORMAL_N,
) -> Dict[str, Any]:
    """Bind primary and informational Wilson 95% gates per Control-N3_v3 semantics."""
    if env_kind == "null":
        primary = evaluate_null_gate_2000(k_nom, n_rounds, expected_n)
        info = evaluate_null_gate_2000(k_pro, n_rounds, expected_n)
        primary_kind = "FALSE_POSITIVE_NOMINAL_REJECTION"
        info_kind = "FALSE_FULL_PROMOTION"
    elif env_kind == "power_delta":
        primary = evaluate_power_gate_2000(k_nom, n_rounds, expected_n)
        info = evaluate_power_gate_2000(k_pro, n_rounds, expected_n)
        primary_kind = "POWER_NOMINAL_REJECTION_AT_DELTA"
        info_kind = "FULL_PROMOTION_AT_DELTA"
    elif env_kind == "power_2delta":
        primary = evaluate_power_gate_2000(k_pro, n_rounds, expected_n)
        info = evaluate_power_gate_2000(k_nom, n_rounds, expected_n)
        primary_kind = "FULL_PROMOTION_AT_2DELTA"
        info_kind = "NOMINAL_REJECTION_AT_2DELTA"
    else:
        raise ValueError("Unknown env_kind: %s" % env_kind)
    return {
        "env_kind": env_kind,
        "n_rounds": n_rounds,
        "nominal_reject_count": k_nom,
        "full_promotion_count": k_pro,
        "binding_gate_kind": primary_kind,
        "binding_gate": primary,
        "informational_gate_kind": info_kind,
        "informational_gate": info,
        "raw_gate_verdict": primary["verdict"],
    }


# =============================================================================================
# Pre-registration & 3-Stage Pairwise-Disjoint Seed Derivation (§7.1)
# =============================================================================================

@dataclass(frozen=True)
class CalibrationSpec:
    card: str
    env: str
    target_vec: Tuple[float, ...]
    bounds: Tuple[Tuple[float, float], ...]
    monotone_direction: Tuple[int, ...]
    seed_root: str
    component_names: Tuple[str, ...] = ("effect",)
    max_total_search_draws: int = 32768
    max_confirm_draws: int = 8192
    forbidden_historical_seeds: Tuple[int, ...] = ()
    joint_mode: bool = False
    coherence_certified: bool = True

    def validate(self) -> Optional[Tuple[str, str]]:
        """Validate pre-registration invariants; returns (verdict, reason) on refusal, else None."""
        if not self.card or not self.env or not self.seed_root:
            return ("HOLD", "MISSING_PREREGISTRATION_IDENTITY")
        if len(self.target_vec) == 0:
            return ("HOLD", "EMPTY_TARGET_VECTOR")
        if self.joint_mode:
            if not self.coherence_certified:
                return ("HOLD_JOINT_UNVERIFIED", "COHERENCE_UNVERIFIED")
            if len(self.target_vec) != 2:
                return ("HOLD_JOINT_UNVERIFIED", "JOINT_REQUIRES_TWO_TARGETS")
            if len(self.bounds) != 2:
                return ("HOLD_JOINT_UNVERIFIED", "SINGLE_PARAM_CANNOT_CALIBRATE_TWO_TARGETS")
            if len(self.monotone_direction) != 2 or len(self.component_names) != 2:
                return ("HOLD_JOINT_UNVERIFIED", "JOINT_DIMENSION_MISMATCH")
        else:
            if len(self.target_vec) != 1 or len(self.bounds) != 1 or len(self.monotone_direction) != 1:
                return ("HOLD", "SCALAR_DIMENSION_MISMATCH")
        for t in self.target_vec:
            if not isinstance(t, (int, float)) or isinstance(t, bool) or not math.isfinite(float(t)):
                return ("HOLD", "NONFINITE_TARGET")
            if float(t) <= 0.0:
                return ("HOLD", "NONPOSITIVE_TARGET")
        for lo, hi in self.bounds:
            if (
                not isinstance(lo, (int, float))
                or not isinstance(hi, (int, float))
                or isinstance(lo, bool)
                or isinstance(hi, bool)
                or not math.isfinite(float(lo))
                or not math.isfinite(float(hi))
                or float(lo) >= float(hi)
            ):
                return ("HOLD", "INVALID_OR_UNBOUNDED_BOUNDS")
        for d in self.monotone_direction:
            if d not in (-1, 1):
                return ("HOLD", "INVALID_MONOTONE_DIRECTION")
        if self.max_total_search_draws < PRECISION_LADDER[0] or self.max_confirm_draws < CONFIRM_MIN_ROUNDS:
            return ("HOLD", "INVALID_DRAW_BUDGET")
        return None

    def to_prereg_dict(self) -> Dict[str, Any]:
        return {
            "card": self.card,
            "env": self.env,
            "target_vec": [float(x) for x in self.target_vec],
            "bounds": [[float(a), float(b)] for a, b in self.bounds],
            "monotone_direction": [int(d) for d in self.monotone_direction],
            "seed_root": self.seed_root,
            "component_names": list(self.component_names),
            "joint_mode": bool(self.joint_mode),
            "coherence_certified": bool(self.coherence_certified),
            "max_total_search_draws": int(self.max_total_search_draws),
            "max_confirm_draws": int(self.max_confirm_draws),
        }


def derive_seed(
    card: str,
    env: str,
    seed_root: str,
    stage: str,
    iteration: int,
    draw: int,
    component: str = "all",
) -> int:
    """Domain-separated SHA-256 -> uint64 deterministic seed derivation."""
    if stage not in VALID_STAGES:
        raise ValueError("Invalid stage: %s" % stage)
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


class SeedRegistry:
    """Enforces pairwise-disjoint 3-stage seed isolation and blocks historical seed reuse."""

    def __init__(self, forbidden_historical_seeds: Iterable[int] = ()) -> None:
        self.forbidden_seeds: Set[int] = {int(s) for s in forbidden_historical_seeds}
        self.seeds_by_stage: Dict[str, Set[int]] = {s: set() for s in VALID_STAGES}

    def register(self, stage: str, seed: int, context: str = "") -> int:
        if stage not in VALID_STAGES:
            raise ValueError("Invalid stage: %s" % stage)
        s = int(seed)
        if s in self.forbidden_seeds:
            raise SeedCollisionError("SEED_COLLISION: historical formal seed reused (%s)" % context)
        for other_stage, existing in self.seeds_by_stage.items():
            if s in existing:
                if other_stage == stage:
                    raise SeedCollisionError(
                        "SEED_COLLISION: duplicate seed within stage '%s' (%s)" % (stage, context)
                    )
                raise SeedCollisionError(
                    "SEED_COLLISION: cross-stage collision between '%s' and '%s' (%s)"
                    % (other_stage, stage, context)
                )
        self.seeds_by_stage[stage].add(s)
        return s

    def derive_and_register(
        self,
        spec: CalibrationSpec,
        stage: str,
        iteration: int,
        draw: int,
        component: str = "all",
    ) -> int:
        seed = derive_seed(spec.card, spec.env, spec.seed_root, stage, iteration, draw, component)
        return self.register(stage, seed, "%s:%s:iter=%d:draw=%d:comp=%s" % (spec.card, stage, iteration, draw, component))

    def assert_pairwise_disjoint(self) -> Dict[str, Any]:
        s_search = self.seeds_by_stage["search"]
        s_confirm = self.seeds_by_stage["confirm"]
        s_formal = self.seeds_by_stage["formal"]
        inter_sc = s_search & s_confirm
        inter_sf = s_search & s_formal
        inter_cf = s_confirm & s_formal
        if inter_sc or inter_sf or inter_cf:
            raise SeedCollisionError(
                "SEED_COLLISION: non-empty stage intersections (sc=%d, sf=%d, cf=%d)"
                % (len(inter_sc), len(inter_sf), len(inter_cf))
            )

        def _commit(vals: Set[int]) -> str:
            h = hashlib.sha256()
            for v in sorted(vals):
                h.update(str(v).encode("ascii") + b"\n")
            return h.hexdigest()

        return {
            "pairwise_disjoint": True,
            "counts": {
                "search": len(s_search),
                "confirm": len(s_confirm),
                "formal": len(s_formal),
                "total": len(s_search) + len(s_confirm) + len(s_formal),
            },
            "intersections": {
                "search_confirm": 0,
                "search_formal": 0,
                "confirm_formal": 0,
            },
            "stage_commitments_sha256": {
                "search": _commit(s_search),
                "confirm": _commit(s_confirm),
                "formal": _commit(s_formal),
            },
            "forbidden_historical_count": len(self.forbidden_seeds),
        }


# =============================================================================================
# Sample Precision Statistics & Adaptive Precision-Only Escalation (§7.1)
# =============================================================================================

def compute_precision_stats(values: Sequence[float], target: float) -> Dict[str, Any]:
    """Compute sample mean, ddof=1 SD, SE, relative SE vs target, ratio, and |r - 1.000|."""
    n = len(values)
    if n < 2:
        raise ValueError("Precision stats require n >= 2")
    if not math.isfinite(target) or target <= 0.0:
        raise ValueError("Target must be finite and positive")
    for v in values:
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(float(v)):
            return {
                "n": n,
                "finite": False,
                "mean": None,
                "sample_sd": None,
                "se": None,
                "rel_se": None,
                "ratio": None,
                "abs_rel_err": None,
            }
    mean = math.fsum(values) / float(n)
    sq_sum = math.fsum((float(v) - mean) ** 2 for v in values)
    sample_sd = math.sqrt(sq_sum / float(n - 1))
    se = sample_sd / math.sqrt(float(n))
    rel_se = se / abs(float(target))
    ratio = mean / float(target)
    abs_rel_err = abs(ratio - TARGET_CENTER)
    return {
        "n": n,
        "finite": True,
        "mean": mean,
        "sample_sd": sample_sd,
        "se": se,
        "rel_se": rel_se,
        "ratio": ratio,
        "abs_rel_err": abs_rel_err,
    }


def size_confirm_rounds(sample_sd: float, target: float, rel_se_max: float = CONFIRM_REL_SE_MAX) -> int:
    """Compute confirm sample size from search sample variance: ceil to multiple of 256, min 256."""
    if not math.isfinite(sample_sd) or sample_sd < 0.0 or not math.isfinite(target) or target <= 0.0:
        raise ValueError("Invalid sample_sd or target for confirm sizing")
    if sample_sd == 0.0:
        return CONFIRM_MIN_ROUNDS
    n_needed = math.ceil((sample_sd / (rel_se_max * abs(target))) ** 2)
    mult = int(math.ceil(float(n_needed) / float(CONFIRM_ROUND_MULTIPLE)))
    return max(CONFIRM_MIN_ROUNDS, mult * CONFIRM_ROUND_MULTIPLE)


def evaluate_scalar_point_adaptive(
    eval_draw_fn: Callable[[float, int], float],
    spec: CalibrationSpec,
    registry: SeedRegistry,
    iteration: int,
    param: float,
    budget_remaining: int,
    ladder: Sequence[int] = PRECISION_LADDER,
    rel_se_max: float = SEARCH_REL_SE_MAX,
    component_label: str = "c0",
) -> Dict[str, Any]:
    """Evaluate a scalar candidate point with precision-only adaptive escalation."""
    target = float(spec.target_vec[0])
    values: List[float] = []
    precision_trace: List[Dict[str, Any]] = []
    draws_used = 0

    for rung_n in ladder:
        add_n = int(rung_n) - len(values)
        if add_n > budget_remaining - draws_used:
            return {
                "status": "HOLD_BUDGET_EXHAUSTED",
                "param": float(param),
                "iteration": int(iteration),
                "draws_used": draws_used,
                "stats": precision_trace[-1] if precision_trace else None,
                "precision_trace": precision_trace,
            }
        start_draw = len(values)
        for d in range(start_draw, start_draw + add_n):
            seed = registry.derive_and_register(spec, "search", iteration, d, component_label)
            val = float(eval_draw_fn(float(param), seed))
            values.append(val)
            draws_used += 1
        st = compute_precision_stats(values, target)
        st["rung_n"] = int(rung_n)
        st["met_precision"] = bool(st["finite"] and st["rel_se"] <= rel_se_max)
        precision_trace.append(st)
        if not st["finite"]:
            return {
                "status": "HOLD_NONFINITE_EFFECT",
                "param": float(param),
                "iteration": int(iteration),
                "draws_used": draws_used,
                "stats": st,
                "precision_trace": precision_trace,
            }
        if st["met_precision"]:
            return {
                "status": "OK",
                "param": float(param),
                "iteration": int(iteration),
                "draws_used": draws_used,
                "stats": st,
                "precision_trace": precision_trace,
            }

    return {
        "status": "HOLD_PRECISION_UNMET",
        "param": float(param),
        "iteration": int(iteration),
        "draws_used": draws_used,
        "stats": precision_trace[-1],
        "precision_trace": precision_trace,
    }


# =============================================================================================
# Scalar Calibration: Precheck + Bisection + Best-Point + Single Confirm (§7.1–§7.2)
# =============================================================================================

def calibrate_scalar(
    spec: CalibrationSpec,
    eval_draw_fn: Callable[[float, int], float],
    registry: Optional[SeedRegistry] = None,
    max_iters: int = MAX_BISECTION_ITERS,
    ladder: Sequence[int] = PRECISION_LADDER,
) -> Dict[str, Any]:
    """Full scalar search + single independent confirm gate."""
    reg = registry if registry is not None else SeedRegistry(spec.forbidden_historical_seeds)
    invalid = spec.validate()
    if invalid is not None:
        return {
            "verdict": invalid[0],
            "reason": invalid[1],
            "preregistration": spec.to_prereg_dict(),
            "precheck": None,
            "iterations": [],
            "selected_point": None,
            "confirm": None,
            "search_draws_total": 0,
            "confirm_draws_total": 0,
        }

    lo0, hi0 = float(spec.bounds[0][0]), float(spec.bounds[0][1])
    direction = int(spec.monotone_direction[0])
    comp = spec.component_names[0]
    budget_rem = int(spec.max_total_search_draws)
    search_draws_total = 0

    ev_lo = evaluate_scalar_point_adaptive(
        eval_draw_fn, spec, reg, 0, lo0, budget_rem, ladder=ladder, component_label=comp
    )
    search_draws_total += ev_lo["draws_used"]
    budget_rem -= ev_lo["draws_used"]
    if ev_lo["status"] != "OK":
        return {
            "verdict": "HOLD",
            "reason": "PRECHECK_LO_" + ev_lo["status"],
            "preregistration": spec.to_prereg_dict(),
            "precheck": {"lo": ev_lo, "hi": None},
            "iterations": [],
            "selected_point": None,
            "confirm": None,
            "search_draws_total": search_draws_total,
            "confirm_draws_total": 0,
        }

    ev_hi = evaluate_scalar_point_adaptive(
        eval_draw_fn, spec, reg, 1, hi0, budget_rem, ladder=ladder, component_label=comp
    )
    search_draws_total += ev_hi["draws_used"]
    budget_rem -= ev_hi["draws_used"]
    if ev_hi["status"] != "OK":
        return {
            "verdict": "HOLD",
            "reason": "PRECHECK_HI_" + ev_hi["status"],
            "preregistration": spec.to_prereg_dict(),
            "precheck": {"lo": ev_lo, "hi": ev_hi},
            "iterations": [],
            "selected_point": None,
            "confirm": None,
            "search_draws_total": search_draws_total,
            "confirm_draws_total": 0,
        }

    r_lo = float(ev_lo["stats"]["ratio"])
    r_hi = float(ev_hi["stats"]["ratio"])
    se_lo = float(ev_lo["stats"]["rel_se"])
    se_hi = float(ev_hi["stats"]["rel_se"])

    precheck = {
        "lo": ev_lo,
        "hi": ev_hi,
        "monotone_direction": direction,
        "ratio_lo": r_lo,
        "ratio_hi": r_hi,
    }

    if (r_hi - r_lo) * float(direction) <= 0.0:
        return {
            "verdict": "HOLD",
            "reason": "PRECHECK_NON_MONOTONE",
            "preregistration": spec.to_prereg_dict(),
            "precheck": precheck,
            "iterations": [],
            "selected_point": None,
            "confirm": None,
            "search_draws_total": search_draws_total,
            "confirm_draws_total": 0,
        }

    if direction == 1:
        min_r, min_se = r_lo, se_lo
        max_r, max_se = r_hi, se_hi
    else:
        min_r, min_se = r_hi, se_hi
        max_r, max_se = r_lo, se_lo

    if TARGET_CENTER < min_r - WILSON_Z_95 * min_se or TARGET_CENTER > max_r + WILSON_Z_95 * max_se:
        return {
            "verdict": "HOLD",
            "reason": "PRECHECK_TARGET_UNREACHABLE_AT_BOUNDS",
            "preregistration": spec.to_prereg_dict(),
            "precheck": precheck,
            "iterations": [],
            "selected_point": None,
            "confirm": None,
            "search_draws_total": search_draws_total,
            "confirm_draws_total": 0,
        }

    cur_lo, cur_hi = lo0, hi0
    iterations: List[Dict[str, Any]] = []
    best_point: Optional[Dict[str, Any]] = None
    early_stopped = False

    for step in range(1, min(int(max_iters), MAX_BISECTION_ITERS) + 1):
        mid = 0.5 * (cur_lo + cur_hi)
        ev = evaluate_scalar_point_adaptive(
            eval_draw_fn, spec, reg, step + 1, mid, budget_rem, ladder=ladder, component_label=comp
        )
        search_draws_total += ev["draws_used"]
        budget_rem -= ev["draws_used"]
        rec = {
            "bisection_iter": step,
            "seed_iteration": step + 1,
            "param": mid,
            "lo": cur_lo,
            "hi": cur_hi,
            "status": ev["status"],
            "draws_used": ev["draws_used"],
            "stats": ev["stats"],
            "precision_trace": ev["precision_trace"],
        }
        iterations.append(rec)

        if ev["status"] != "OK":
            return {
                "verdict": "HOLD",
                "reason": "SEARCH_" + ev["status"],
                "preregistration": spec.to_prereg_dict(),
                "precheck": precheck,
                "iterations": iterations,
                "selected_point": best_point,
                "confirm": None,
                "search_draws_total": search_draws_total,
                "confirm_draws_total": 0,
            }

        st = ev["stats"]
        if best_point is None or float(st["abs_rel_err"]) < float(best_point["stats"]["abs_rel_err"]):
            best_point = rec

        if float(st["rel_se"]) <= SEARCH_REL_SE_MAX and float(st["abs_rel_err"]) <= SEARCH_EARLY_STOP_TOL:
            early_stopped = True
            break

        ratio = float(st["ratio"])
        if direction == 1:
            if ratio < TARGET_CENTER:
                cur_lo = mid
            else:
                cur_hi = mid
        else:
            if ratio < TARGET_CENTER:
                cur_hi = mid
            else:
                cur_lo = mid

    assert best_point is not None

    confirm_res = run_single_confirm_scalar(spec, best_point, eval_draw_fn, reg)
    final_verdict = "READY_FOR_FORMAL" if confirm_res["verdict"] == "PASS" else "HOLD"
    final_reason = confirm_res["reason"]

    return {
        "verdict": final_verdict,
        "reason": final_reason,
        "early_stopped": early_stopped,
        "preregistration": spec.to_prereg_dict(),
        "precheck": precheck,
        "iterations": iterations,
        "selected_point": best_point,
        "final_iter_point": iterations[-1],
        "selected_differs_from_final": best_point["bisection_iter"] != iterations[-1]["bisection_iter"],
        "confirm": confirm_res,
        "search_draws_total": search_draws_total,
        "confirm_draws_total": confirm_res["draws_used"],
    }


def run_single_confirm_scalar(
    spec: CalibrationSpec,
    selected_point: Dict[str, Any],
    eval_draw_fn: Callable[[float, int], float],
    registry: SeedRegistry,
) -> Dict[str, Any]:
    """Single independent confirm gate sized from search point variance (rel_SE <= 0.010, |r-1| <= 0.020)."""
    if len(registry.seeds_by_stage["confirm"]) > 0:
        raise ConfirmReuseError("CONFIRM_RERUN_BLOCKED: confirm stage already executed for this registry")

    target = float(spec.target_vec[0])
    search_sd = float(selected_point["stats"]["sample_sd"])
    n_confirm = size_confirm_rounds(search_sd, target, CONFIRM_REL_SE_MAX)
    if n_confirm > int(spec.max_confirm_draws):
        return {
            "verdict": "HOLD",
            "reason": "CONFIRM_BUDGET_EXCEEDED",
            "param": float(selected_point["param"]),
            "planned_n": n_confirm,
            "max_confirm_draws": int(spec.max_confirm_draws),
            "draws_used": 0,
            "stats": None,
        }

    param = float(selected_point["param"])
    comp = spec.component_names[0]
    vals: List[float] = []
    for d in range(n_confirm):
        seed = registry.derive_and_register(spec, "confirm", 0, d, comp)
        vals.append(float(eval_draw_fn(param, seed)))

    st = compute_precision_stats(vals, target)
    if not st["finite"]:
        verdict, reason = "HOLD", "CONFIRM_NONFINITE_EFFECT"
    elif float(st["rel_se"]) > CONFIRM_REL_SE_MAX:
        verdict, reason = "HOLD", "CONFIRM_PRECISION_UNMET"
    elif float(st["abs_rel_err"]) > CONFIRM_RATIO_TOL:
        verdict, reason = "HOLD", "CONFIRM_DRIFT_HOLD"
    else:
        verdict, reason = "PASS", "CONFIRM_PASS"

    return {
        "verdict": verdict,
        "reason": reason,
        "param": param,
        "planned_n": n_confirm,
        "draws_used": n_confirm,
        "stats": st,
    }


# =============================================================================================
# BLK-CAL-CLOUD-03 & BLK-CAL-CODEX-04:
# Frozen AuthorizedFormalRunManifest + Atomic (card_id, env_id) Slot Lock + 4-Way Replay
# =============================================================================================

def _round_vec_12(vals: Sequence[float]) -> List[float]:
    return [round(float(x), 12) for x in vals]


def normalize_slot_token(raw: str, field_name: str = "id") -> str:
    """Validate and normalize a slot token to canonical uppercase ASCII [A-Z0-9_.-]."""
    if not isinstance(raw, str) or isinstance(raw, bool):
        raise FormalManifestError("INVALID_SLOT_TOKEN", "%s must be a non-empty string" % field_name)
    stripped = raw.strip()
    if not stripped or not _SLOT_TOKEN_RE.match(stripped):
        raise FormalManifestError("INVALID_SLOT_TOKEN", "Invalid %s token: %r" % (field_name, raw))
    return stripped.upper()


def normalize_slot_identity(card_id: str, env_id: str) -> Tuple[str, str]:
    """Return normalized (CARD_ID, ENV_ID) tuple."""
    return normalize_slot_token(card_id, "card_id"), normalize_slot_token(env_id, "env_id")


def compute_slot_key(card_id: str, env_id: str) -> Tuple[str, str]:
    """Compute atomic Slot Lock key STRICTLY from normalized (card_id, env_id) ONLY.

    By contract (BLK-CAL-CLOUD-03), the slot key and filename MUST NEVER depend on
    seed_root, locked_param, target_vec, formal_n, timestamp, or retry count.
    """
    norm_card, norm_env = normalize_slot_identity(card_id, env_id)
    payload = {
        "schema": "cal_rev1_slot_lock_v2",
        "card_id": norm_card,
        "env_id": norm_env,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    return "slot_" + digest[:24], digest


def compute_formal_lock_key(
    card: str,
    env: str,
    seed_root: str,
    target_vec: Sequence[float],
    locked_param: Sequence[float],
    formal_n: int = FORMAL_N,
) -> Tuple[str, str]:
    """Return (lock_key, canonical_inputs_sha256) for full input lock binding."""
    payload = {
        "schema": "cal_rev1_formal_lock_v2",
        "card": str(card),
        "env": str(env),
        "seed_root": str(seed_root),
        "target_vec": _round_vec_12(target_vec),
        "locked_param": _round_vec_12(locked_param),
        "formal_n": int(formal_n),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    return "formal_" + digest[:24], digest


def _validate_relpath(lock_dir_relpath: str) -> str:
    if not isinstance(lock_dir_relpath, str) or not lock_dir_relpath.strip():
        raise FormalManifestError("INVALID_LOCK_DIR_RELPATH", "lock_dir_relpath must be non-empty")
    clean = lock_dir_relpath.strip().replace("\\", "/")
    if clean.startswith("/") or ".." in clean.split("/"):
        raise FormalManifestError("INVALID_LOCK_DIR_RELPATH", "lock_dir_relpath must be safe relative path")
    parts = [p for p in clean.split("/") if p and p != "."]
    if not parts:
        raise FormalManifestError("INVALID_LOCK_DIR_RELPATH", "lock_dir_relpath cannot be empty")
    return "/".join(parts)


@dataclass(frozen=True)
class AuthorizedFormalRunManifest:
    """Frozen manifest binding approved (card_id, env_id) slots and single lock_dir."""

    manifest_id: str
    lock_dir_relpath: str
    approved_slots: Tuple[Tuple[str, str], ...]
    bound_lock_dir: Optional[str] = None
    schema_version: str = "cal_rev1_authorized_formal_manifest_v2"

    def __post_init__(self) -> None:
        if not isinstance(self.manifest_id, str) or not self.manifest_id.strip():
            raise FormalManifestError("INVALID_MANIFEST_ID", "manifest_id must be non-empty")
        _validate_relpath(self.lock_dir_relpath)
        if not self.approved_slots:
            raise FormalManifestError("EMPTY_MANIFEST_SLOTS", "approved_slots must be non-empty")
        seen_norm: Set[Tuple[str, str]] = set()
        for entry in self.approved_slots:
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise FormalManifestError("INVALID_SLOT_ENTRY", "Slot entry must be a 2-tuple (card, env)")
            raw_c, raw_e = entry
            if not isinstance(raw_c, str) or not isinstance(raw_e, str):
                raise FormalManifestError("INVALID_SLOT_ENTRY", "Slot card/env must be strings")
            if raw_c != raw_c.strip() or raw_e != raw_e.strip():
                raise FormalManifestError("ALIAS_SLOT_IN_MANIFEST", "Manifest slot contains leading/trailing spaces")
            norm = normalize_slot_identity(raw_c, raw_e)
            if norm in seen_norm:
                raise FormalManifestError("DUPLICATE_NORMALIZED_SLOT", "Duplicate normalized slot in manifest: %s" % (norm,))
            seen_norm.add(norm)

    @classmethod
    def create(
        cls,
        manifest_id: str,
        lock_dir_relpath: str,
        approved_slots: Sequence[Tuple[str, str]],
        bound_lock_dir: Optional[pathlib.Path] = None,
    ) -> "AuthorizedFormalRunManifest":
        rel = _validate_relpath(lock_dir_relpath)
        normed = sorted(
            [(str(c), str(e)) for c, e in approved_slots],
            key=lambda pair: normalize_slot_identity(pair[0], pair[1]),
        )
        bound_str = str(pathlib.Path(bound_lock_dir).resolve()) if bound_lock_dir is not None else None
        return cls(
            manifest_id=str(manifest_id).strip(),
            lock_dir_relpath=rel,
            approved_slots=tuple(normed),
            bound_lock_dir=bound_str,
        )

    def canonical_dict(self) -> Dict[str, Any]:
        slot_rows: List[Dict[str, str]] = []
        for raw_c, raw_e in sorted(self.approved_slots, key=lambda pair: normalize_slot_identity(pair[0], pair[1])):
            nc, ne = normalize_slot_identity(raw_c, raw_e)
            skey, ssha = compute_slot_key(raw_c, raw_e)
            slot_rows.append(
                {
                    "card": raw_c,
                    "env": raw_e,
                    "norm_card": nc,
                    "norm_env": ne,
                    "slot_key": skey,
                    "slot_sha256": ssha,
                }
            )
        return {
            "schema_version": self.schema_version,
            "manifest_id": self.manifest_id,
            "lock_dir_relpath": _validate_relpath(self.lock_dir_relpath),
            "bound_lock_dir": self.bound_lock_dir,
            "approved_slots": slot_rows,
        }

    def canonical_sha256(self) -> str:
        raw = json.dumps(self.canonical_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def require_approved_slot(self, card: str, env: str) -> Tuple[str, str, str, str]:
        """Validate (card, env) against frozen whitelist; rejects unregistered slots & aliases fail-closed."""
        if not isinstance(card, str) or not isinstance(env, str) or card != card.strip() or env != env.strip():
            raise FormalManifestError("ALIAS_OR_MALFORMED_SLOT", "Slot card/env contains whitespace or invalid type")
        norm_c, norm_e = normalize_slot_identity(card, env)
        for raw_c, raw_e in self.approved_slots:
            if normalize_slot_identity(raw_c, raw_e) == (norm_c, norm_e):
                if raw_c != card or raw_e != env:
                    raise FormalManifestError(
                        "ALIAS_SLOT_REJECTED",
                        "Non-canonical alias (%r, %r) rejected for approved slot (%r, %r)"
                        % (card, env, raw_c, raw_e),
                    )
                skey, ssha = compute_slot_key(card, env)
                return norm_c, norm_e, skey, ssha
        raise FormalManifestError(
            "UNREGISTERED_FORMAL_SLOT",
            "Slot (%r, %r) is not in frozen AuthorizedFormalRunManifest '%s'" % (card, env, self.manifest_id),
        )


def _write_file_atomic_excl(path: pathlib.Path, payload: bytes, already_exists_msg: str) -> pathlib.Path:
    """Create a write-once file atomically via O_CREAT | O_EXCL | O_WRONLY and fsync."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise FormalLockRerunError(already_exists_msg)
    try:
        view = memoryview(payload)
        written = 0
        while written < len(payload):
            n = os.write(fd, view[written:])
            if n <= 0:
                raise OSError("Short write on atomic lock file")
            written += n
        os.fsync(fd)
    finally:
        os.close(fd)
    return path


def canonicalize_for_receipt_hash(obj: Any) -> Any:
    """Build a hash-only view. Never round the persisted receipt."""
    if isinstance(obj, bool):
        return obj
    if obj is None or type(obj) in (int, str):
        return obj
    if type(obj) is float:
        if not math.isfinite(obj):
            raise ValueError("Non-finite float forbidden in receipt hash")
        q = round(obj, 12)
        if q == 0.0:
            q = 0.0
        return f"{q:.12f}"
    if type(obj) is dict:
        if any(type(k) is not str for k in obj):
            raise TypeError("Receipt keys must be strings")
        return {k: canonicalize_for_receipt_hash(v) for k, v in obj.items()}
    if type(obj) in (list, tuple):
        return type(obj)(canonicalize_for_receipt_hash(v) for v in obj)
    raise TypeError("Unsupported receipt value")


def _receipt_digest(receipt: Dict[str, Any]) -> str:
    body = {k: v for k, v in receipt.items() if k != "receipt_sha256"}
    view = canonicalize_for_receipt_hash(body)
    return hashlib.sha256(json.dumps(view, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _has_decimal_text(obj: Any) -> bool:
    """Reject float-to-text substitutions in structured statistics before replay."""
    if isinstance(obj, dict):
        return any(_has_decimal_text(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_has_decimal_text(v) for v in obj)
    if isinstance(obj, str) and "." in obj:
        whole, fraction = obj.split(".", 1)
        return whole.lstrip("-").isdigit() and len(fraction) == 12 and fraction.isdigit()
    return False


class FormalLockStore:
    """Atomic manifest-bound Slot Lock + Input Lock + Receipt store with 4-way read-only verification."""

    def __init__(
        self,
        lock_dir: pathlib.Path,
        manifest: AuthorizedFormalRunManifest,
        expected_manifest_sha256: str,
    ) -> None:
        self.lock_dir = pathlib.Path(lock_dir).resolve()
        self.manifest = manifest
        self.expected_manifest_sha256 = str(expected_manifest_sha256)

        actual_msha = manifest.canonical_sha256()
        if actual_msha != self.expected_manifest_sha256:
            raise FormalManifestError(
                "MANIFEST_SHA256_MISMATCH",
                "External frozen manifest_sha256 mismatch: expected=%s actual=%s"
                % (self.expected_manifest_sha256, actual_msha),
            )

        # Enforce single bound lock_dir (cannot switch lock_dir for the same manifest)
        rel_parts = pathlib.Path(_validate_relpath(manifest.lock_dir_relpath)).parts
        if len(self.lock_dir.parts) < len(rel_parts) or self.lock_dir.parts[-len(rel_parts):] != rel_parts:
            raise FormalManifestError(
                "MANIFEST_LOCK_DIR_MISMATCH",
                "lock_dir does not match manifest lock_dir_relpath '%s'" % manifest.lock_dir_relpath,
            )
        if manifest.bound_lock_dir is not None:
            if self.lock_dir != pathlib.Path(manifest.bound_lock_dir).resolve():
                raise FormalManifestError(
                    "MANIFEST_LOCK_DIR_MISMATCH",
                    "lock_dir switching blocked for pinned manifest '%s'" % manifest.manifest_id,
                )

    def _manifest_file(self) -> pathlib.Path:
        return self.lock_dir / "authorized_manifest.lock.json"

    def _slot_lock_file(self, slot_key: str) -> pathlib.Path:
        return self.lock_dir / ("%s.slot.lock.json" % slot_key)

    def _lock_file(self, lock_key: str) -> pathlib.Path:
        return self.lock_dir / ("%s.lock.json" % lock_key)

    def _receipt_file(self, lock_key: str) -> pathlib.Path:
        return self.lock_dir / ("%s.receipt.json" % lock_key)

    def ensure_manifest_bound_on_disk(self) -> pathlib.Path:
        """Persist immutable authorized_manifest.lock.json once, or verify byte/hash match if already present."""
        mpath = self._manifest_file()
        doc = self.manifest.canonical_dict()
        doc["manifest_sha256"] = self.expected_manifest_sha256
        payload = (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode("utf-8")
        self.lock_dir.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(str(mpath), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                os.write(fd, payload)
                os.fsync(fd)
            finally:
                os.close(fd)
        except FileExistsError:
            try:
                disk_doc = json.loads(mpath.read_text(encoding="utf-8"))
            except Exception as exc:
                raise FormalManifestError("ONDISK_MANIFEST_CORRUPT", "Corrupt on-disk manifest: %s" % exc)
            body = {k: v for k, v in disk_doc.items() if k != "manifest_sha256"}
            recomp = hashlib.sha256(
                json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            if (
                disk_doc.get("manifest_sha256") != self.expected_manifest_sha256
                or recomp != self.expected_manifest_sha256
            ):
                raise FormalManifestError(
                    "ONDISK_MANIFEST_TAMPERED",
                    "On-disk authorized_manifest.lock.json does not match external frozen manifest_sha256",
                )
        return mpath

    def acquire_formal_locks(
        self,
        *,
        card: str,
        env: str,
        env_kind: str,
        seed_root: str,
        locked_param: Sequence[float],
        target_vec: Sequence[float],
        formal_n: int,
    ) -> Dict[str, Any]:
        """Atomically acquire (1) (card_id, env_id) Slot Lock and (2) full Input Lock BEFORE any draw."""
        # 1. Fail-closed manifest whitelist & alias check BEFORE any lock or draw
        norm_c, norm_e, slot_key, slot_sha = self.manifest.require_approved_slot(card, env)
        self.ensure_manifest_bound_on_disk()

        lock_key, inputs_sha = compute_formal_lock_key(
            card, env, seed_root, target_vec, locked_param, formal_n=int(formal_n)
        )
        rounded_param = _round_vec_12(locked_param)
        rounded_target = _round_vec_12(target_vec)

        # 2. Atomic (card_id, env_id) Slot Lock (keyed STRICTLY by normalized card/env ONLY!)
        slot_payload_obj = {
            "schema": "cal_rev1_slot_lock_v2",
            "status": "SLOT_LOCKED_PRIOR_TO_EXECUTION",
            "manifest_sha256": self.expected_manifest_sha256,
            "slot_key": slot_key,
            "slot_sha256": slot_sha,
            "card": card,
            "env": env,
            "norm_card": norm_c,
            "norm_env": norm_e,
            "lock_key": lock_key,
            "inputs_sha256": inputs_sha,
            "seed_root": str(seed_root),
            "locked_param": rounded_param,
            "target_vec": rounded_target,
            "formal_n": int(formal_n),
        }
        slot_bytes = (json.dumps(slot_payload_obj, sort_keys=True, indent=2) + "\n").encode("utf-8")
        slot_path = _write_file_atomic_excl(
            self._slot_lock_file(slot_key),
            slot_bytes,
            "FORMAL_LOCK_RERUN_BLOCKED: atomic (card_id, env_id) slot lock already exists for %s (%s, %s)"
            % (slot_key, norm_c, norm_e),
        )

        # 3. Atomic full Input Lock (bound to manifest + slot_key + inputs_sha256)
        input_payload_obj = {
            "schema": "cal_rev1_formal_lock_v2",
            "status": "LOCKED_PRIOR_TO_EXECUTION",
            "manifest_sha256": self.expected_manifest_sha256,
            "slot_key": slot_key,
            "slot_sha256": slot_sha,
            "lock_key": lock_key,
            "inputs_sha256": inputs_sha,
            "card": card,
            "env": env,
            "norm_card": norm_c,
            "norm_env": norm_e,
            "env_kind": str(env_kind),
            "seed_root": str(seed_root),
            "locked_param": rounded_param,
            "target_vec": rounded_target,
            "formal_n": int(formal_n),
        }
        input_bytes = (json.dumps(input_payload_obj, sort_keys=True, indent=2) + "\n").encode("utf-8")
        input_path = _write_file_atomic_excl(
            self._lock_file(lock_key),
            input_bytes,
            "FORMAL_LOCK_RERUN_BLOCKED: prior input lock already exists for %s" % lock_key,
        )

        return {
            "manifest_sha256": self.expected_manifest_sha256,
            "slot_key": slot_key,
            "slot_sha256": slot_sha,
            "norm_card": norm_c,
            "norm_env": norm_e,
            "lock_key": lock_key,
            "inputs_sha256": inputs_sha,
            "slot_lock_path": str(slot_path),
            "input_lock_path": str(input_path),
        }

    def write_receipt_once(self, lock_key: str, receipt: Dict[str, Any]) -> Tuple[pathlib.Path, str]:
        """Atomically persist immutable formal receipt once (never overwrites)."""
        receipt_path = self._receipt_file(lock_key)
        receipt_sha = _receipt_digest(receipt)
        wrapped = dict(receipt)
        wrapped["receipt_sha256"] = receipt_sha
        payload = (json.dumps(wrapped, sort_keys=True, indent=2) + "\n").encode("utf-8")
        _write_file_atomic_excl(
            receipt_path,
            payload,
            "FORMAL_LOCK_RERUN_BLOCKED: receipt already exists for %s" % lock_key,
        )
        return receipt_path, receipt_sha

    def verify_formal_replay(
        self,
        *,
        card: str,
        env: str,
        lock_key: str,
        expected_inputs_sha256: str,
        expected_locked_param: Sequence[float],
        expected_target_vec: Sequence[float],
        expected_formal_n: int = FORMAL_N,
        expected_manifest_sha256: Optional[str] = None,
        external_summary_binding: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Strictly read-only (0 draws) 4-way identity binding verification (BLK-CAL-CODEX-04).

        Cross-verifies:
          Party 1: Frozen AuthorizedFormalRunManifest (external manifest_sha256 + on-disk manifest + slot whitelist)
          Party 2: Atomic (card_id, env_id) Slot Lock
          Party 3: Full Input Lock (lock_key / inputs_sha256)
          Party 4: Formal Receipt (receipt_sha256, identity fields, Wilson 95% gate, drift, + optional external summary)
        """
        def _fail(reason: str) -> Dict[str, Any]:
            return {
                "replay_ok": False,
                "reason": reason,
                "four_way_binding_verified": False,
                "draws_executed_during_replay": 0,
            }

        exp_msha = self.expected_manifest_sha256 if expected_manifest_sha256 is None else str(expected_manifest_sha256)
        if exp_msha != self.manifest.canonical_sha256():
            return _fail("EXTERNAL_MANIFEST_SHA256_MISMATCH")

        try:
            norm_c, norm_e, exp_slot_key, exp_slot_sha = self.manifest.require_approved_slot(card, env)
        except FormalManifestError as exc:
            return _fail("MANIFEST_SLOT_REJECTED:" + exc.code)

        # Party 1: On-disk manifest bound to external frozen manifest_sha256
        mpath = self._manifest_file()
        if not mpath.exists() or not mpath.is_file():
            return _fail("MISSING_ONDISK_MANIFEST")
        try:
            disk_manifest = json.loads(mpath.read_text(encoding="utf-8"))
            if not isinstance(disk_manifest, dict):
                return _fail("CORRUPT_ONDISK_MANIFEST")
        except Exception:
            return _fail("CORRUPT_ONDISK_MANIFEST")
        disk_mbody = {k: v for k, v in disk_manifest.items() if k != "manifest_sha256"}
        recomp_msha = hashlib.sha256(
            json.dumps(disk_mbody, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if disk_manifest.get("manifest_sha256") != exp_msha or recomp_msha != exp_msha:
            return _fail("ONDISK_MANIFEST_SHA256_MISMATCH")
        if disk_manifest.get("lock_dir_relpath") != _validate_relpath(self.manifest.lock_dir_relpath):
            return _fail("ONDISK_MANIFEST_LOCK_DIR_MISMATCH")
        disk_slots = disk_manifest.get("approved_slots", [])
        if not any(
            isinstance(s, dict)
            and s.get("card") == card
            and s.get("env") == env
            and s.get("norm_card") == norm_c
            and s.get("norm_env") == norm_e
            and s.get("slot_key") == exp_slot_key
            and s.get("slot_sha256") == exp_slot_sha
            for s in disk_slots
        ):
            return _fail("ONDISK_MANIFEST_SLOT_MISSING")

        exp_param_r = _round_vec_12(expected_locked_param)
        exp_target_r = _round_vec_12(expected_target_vec)
        exp_n = int(expected_formal_n)

        # Party 2: Atomic (card_id, env_id) Slot Lock
        slot_path = self._slot_lock_file(exp_slot_key)
        if not slot_path.exists() or not slot_path.is_file():
            return _fail("MISSING_SLOT_LOCK")
        try:
            slot_data = json.loads(slot_path.read_text(encoding="utf-8"))
            if not isinstance(slot_data, dict):
                return _fail("CORRUPT_SLOT_LOCK")
        except Exception:
            return _fail("CORRUPT_SLOT_LOCK")

        if (
            slot_data.get("manifest_sha256") != exp_msha
            or slot_data.get("slot_key") != exp_slot_key
            or slot_data.get("slot_sha256") != exp_slot_sha
            or slot_data.get("card") != card
            or slot_data.get("env") != env
            or slot_data.get("norm_card") != norm_c
            or slot_data.get("norm_env") != norm_e
            or slot_data.get("lock_key") != lock_key
            or slot_data.get("inputs_sha256") != expected_inputs_sha256
            or slot_data.get("formal_n") != exp_n
            or type(slot_data.get("formal_n")) is not int
            or not isinstance(slot_data.get("locked_param"), list)
            or not isinstance(slot_data.get("target_vec"), list)
            or _round_vec_12(slot_data["locked_param"]) != exp_param_r
            or _round_vec_12(slot_data["target_vec"]) != exp_target_r
        ):
            return _fail("SLOT_LOCK_IDENTITY_MISMATCH")

        # Party 3: Full Input Lock
        lock_path = self._lock_file(lock_key)
        if not lock_path.exists() or not lock_path.is_file():
            return _fail("MISSING_INPUT_LOCK")
        try:
            lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
            if not isinstance(lock_data, dict):
                return _fail("CORRUPT_INPUT_LOCK")
        except Exception:
            return _fail("CORRUPT_INPUT_LOCK")

        if (
            lock_data.get("manifest_sha256") != exp_msha
            or lock_data.get("slot_key") != exp_slot_key
            or lock_data.get("slot_sha256") != exp_slot_sha
            or lock_data.get("lock_key") != lock_key
            or lock_data.get("inputs_sha256") != expected_inputs_sha256
            or lock_data.get("card") != card
            or lock_data.get("env") != env
            or lock_data.get("norm_card") != norm_c
            or lock_data.get("norm_env") != norm_e
            or lock_data.get("seed_root") != slot_data.get("seed_root")
            or lock_data.get("formal_n") != exp_n
            or type(lock_data.get("formal_n")) is not int
            or not isinstance(lock_data.get("locked_param"), list)
            or not isinstance(lock_data.get("target_vec"), list)
            or _round_vec_12(lock_data["locked_param"]) != exp_param_r
            or _round_vec_12(lock_data["target_vec"]) != exp_target_r
        ):
            return _fail("INPUT_LOCK_IDENTITY_MISMATCH")

        recomp_lkey, recomp_isha = compute_formal_lock_key(
            lock_data["card"],
            lock_data["env"],
            lock_data["seed_root"],
            lock_data["target_vec"],
            lock_data["locked_param"],
            formal_n=lock_data["formal_n"],
        )
        if recomp_lkey != lock_key or recomp_isha != expected_inputs_sha256:
            return _fail("INPUT_LOCK_KEY_RECOMPUTE_MISMATCH")

        # Party 4: Formal Receipt (+ optional external summary binding)
        receipt_path = self._receipt_file(lock_key)
        if not receipt_path.exists() or not receipt_path.is_file():
            return _fail("MISSING_RECEIPT_FOR_OCCUPIED_SLOT")
        try:
            receipt_data = json.loads(receipt_path.read_text(encoding="utf-8"))
            if not isinstance(receipt_data, dict):
                return _fail("CORRUPT_RECEIPT")
        except Exception:
            return _fail("CORRUPT_RECEIPT")

        saved_sha = receipt_data.get("receipt_sha256")
        body = {k: v for k, v in receipt_data.items() if k != "receipt_sha256"}
        try:
            recomp_sha = _receipt_digest(body)
        except (TypeError, ValueError):
            return _fail("RECEIPT_SHA256_MISMATCH")
        if saved_sha != recomp_sha or any(
            _has_decimal_text(body.get(key)) for key in (
                "target_vec", "locked_param", "component_mean_effects", "component_stats",
                "binding_gate", "informational_gate", "injection_drift",
            )
        ):
            return _fail("RECEIPT_SHA256_MISMATCH")

        # Strict 4-way identity binding across receipt body
        if body.get("manifest_sha256") != exp_msha:
            return _fail("RECEIPT_MANIFEST_SHA256_MISMATCH")
        if body.get("slot_key") != exp_slot_key or body.get("slot_sha256") != exp_slot_sha:
            return _fail("RECEIPT_SLOT_KEY_MISMATCH")
        if body.get("lock_key") != lock_key or body.get("inputs_sha256") != expected_inputs_sha256:
            return _fail("RECEIPT_INPUTS_SHA256_MISMATCH")
        if (
            body.get("card") != card
            or body.get("env") != env
            or body.get("norm_card") != norm_c
            or body.get("norm_env") != norm_e
        ):
            return _fail("RECEIPT_CARD_ENV_MISMATCH")
        if body.get("seed_root") != slot_data.get("seed_root"):
            return _fail("RECEIPT_SEED_ROOT_MISMATCH")
        if body.get("n_rounds") != exp_n or type(body.get("n_rounds")) is not int:
            return _fail("RECEIPT_FORMAL_N_MISMATCH")
        if (
            not isinstance(body.get("locked_param"), list)
            or not isinstance(body.get("target_vec"), list)
            or _round_vec_12(body["locked_param"]) != exp_param_r
            or _round_vec_12(body["target_vec"]) != exp_target_r
        ):
            return _fail("RECEIPT_PARAM_OR_TARGET_MISMATCH")

        # Recompute lock_key & inputs_sha256 directly from receipt fields (blocks recomputed-receipt forgery!)
        rec_lkey, rec_isha = compute_formal_lock_key(
            body["card"],
            body["env"],
            body["seed_root"],
            body["target_vec"],
            body["locked_param"],
            formal_n=body["n_rounds"],
        )
        if rec_lkey != lock_key or rec_isha != expected_inputs_sha256:
            return _fail("RECEIPT_CANONICAL_INPUTS_RECOMPUTE_MISMATCH")

        # Recompute gate and drift verdict from saved raw counts and component means
        try:
            env_kind = body["env_kind"]
            k_nom = body["nominal_reject_count"]
            k_pro = body["full_promotion_count"]
            n_rounds = body["n_rounds"]
            recomp_gates = evaluate_formal_env_gates(env_kind, k_nom, k_pro, n_rounds, expected_n=FORMAL_N)
            drift_check = evaluate_formal_injection_drift(
                body["component_mean_effects"],
                body["target_vec"],
                tol=FORMAL_DRIFT_TOL,
                enforce_drift=bool(body.get("enforce_injection_drift", True)),
            )
            recomp_final = combine_gate_and_drift_verdict(recomp_gates["raw_gate_verdict"], drift_check)
        except Exception:
            return _fail("RECEIPT_STATISTICAL_FIELDS_INVALID")

        verdict_match = (
            recomp_gates["raw_gate_verdict"] == body.get("raw_gate_verdict")
            and recomp_final["verdict"] == body.get("verdict")
            and drift_check["drift_ok"] == body.get("injection_drift", {}).get("drift_ok")
        )
        if not verdict_match:
            return _fail("REPLAY_VERDICT_MISMATCH")

        # Optional external summary.json binding verification
        if external_summary_binding is not None:
            if not isinstance(external_summary_binding, dict):
                return _fail("EXTERNAL_SUMMARY_BINDING_INVALID")
            ext_checks = [
                ("manifest_sha256", exp_msha),
                ("slot_key", exp_slot_key),
                ("lock_key", lock_key),
                ("inputs_sha256", expected_inputs_sha256),
                ("receipt_sha256", saved_sha),
            ]
            for fld, exp_val in ext_checks:
                if external_summary_binding.get(fld) != exp_val:
                    return _fail("EXTERNAL_SUMMARY_MISMATCH:" + fld)
            if "formal_verdict" in external_summary_binding and external_summary_binding["formal_verdict"] != body["verdict"]:
                return _fail("EXTERNAL_SUMMARY_MISMATCH:formal_verdict")
            if "formal_n_rounds" in external_summary_binding and external_summary_binding["formal_n_rounds"] != n_rounds:
                return _fail("EXTERNAL_SUMMARY_MISMATCH:formal_n_rounds")

        return {
            "replay_ok": True,
            "reason": "REPLAY_VERIFIED_4WAY_READ_ONLY",
            "four_way_binding_verified": True,
            "manifest_sha256": exp_msha,
            "slot_key": exp_slot_key,
            "slot_sha256": exp_slot_sha,
            "lock_key": lock_key,
            "inputs_sha256": expected_inputs_sha256,
            "receipt_sha256": saved_sha,
            "recomputed_verdict": recomp_final["verdict"],
            "saved_verdict": body["verdict"],
            "draws_executed_during_replay": 0,
        }


def evaluate_formal_injection_drift(
    component_mean_effects: Sequence[float],
    target_vec: Sequence[float],
    tol: float = FORMAL_DRIFT_TOL,
    enforce_drift: bool = True,
) -> Dict[str, Any]:
    """Audit |mean_effect_j / target_j - 1.000| <= 0.025 for every controlled component."""
    if not enforce_drift or len(target_vec) == 0:
        return {
            "enforced": False,
            "tol": tol,
            "components": [],
            "max_abs_rel_err": 0.0,
            "drift_ok": True,
        }
    if len(component_mean_effects) != len(target_vec):
        return {
            "enforced": True,
            "tol": tol,
            "components": [],
            "max_abs_rel_err": None,
            "drift_ok": False,
            "error": "COMPONENT_LENGTH_MISMATCH",
        }
    comp_rows: List[Dict[str, Any]] = []
    max_err = 0.0
    all_ok = True
    for idx, (m_val, t_val) in enumerate(zip(component_mean_effects, target_vec)):
        if not math.isfinite(float(m_val)) or not math.isfinite(float(t_val)) or float(t_val) <= 0.0:
            comp_rows.append(
                {
                    "index": idx,
                    "mean_effect": m_val,
                    "target": t_val,
                    "ratio": None,
                    "abs_rel_err": None,
                    "ok": False,
                }
            )
            all_ok = False
            continue
        r = float(m_val) / float(t_val)
        err = abs(r - TARGET_CENTER)
        ok = err <= tol
        if err > max_err:
            max_err = err
        if not ok:
            all_ok = False
        comp_rows.append(
            {
                "index": idx,
                "mean_effect": float(m_val),
                "target": float(t_val),
                "ratio": r,
                "abs_rel_err": err,
                "ok": ok,
            }
        )
    return {
        "enforced": True,
        "tol": tol,
        "components": comp_rows,
        "max_abs_rel_err": max_err,
        "drift_ok": all_ok,
    }


def combine_gate_and_drift_verdict(raw_gate_verdict: str, drift_audit: Dict[str, Any]) -> Dict[str, Any]:
    """Combine Wilson gate verdict and injection drift audit without EVER masking FAIL or INVALID."""
    drift_ok = bool(drift_audit.get("drift_ok", True))
    if raw_gate_verdict == "INVALID":
        return {
            "verdict": "INVALID",
            "reason": "FORMAL_GATE_INVALID_PRESERVED",
            "drift_flagged": not drift_ok,
        }
    if raw_gate_verdict == "FAIL":
        return {
            "verdict": "FAIL",
            "reason": "FAIL_PRESERVED_WITH_DRIFT_FLAGGED" if not drift_ok else "FORMAL_GATE_FAIL",
            "drift_flagged": not drift_ok,
        }
    if not drift_ok:
        return {
            "verdict": "INJECTION_DRIFT_HOLD",
            "reason": "FORMAL_INJECTION_DRIFT_EXCEEDS_0.025",
            "drift_flagged": True,
        }
    return {
        "verdict": raw_gate_verdict,
        "reason": "FORMAL_GATE_" + raw_gate_verdict,
        "drift_flagged": False,
    }


def run_formal_single(
    spec: CalibrationSpec,
    env_kind: str,
    locked_param: Sequence[float],
    eval_formal_draw_fn: Callable[[Tuple[float, ...], int], Tuple[Tuple[float, ...], bool, bool]],
    lock_store: FormalLockStore,
    registry: SeedRegistry,
    n_rounds: int = FORMAL_N,
    enforce_injection_drift: bool = True,
) -> Dict[str, Any]:
    """Execute a single formal N=2,000 run guarded by AuthorizedFormalRunManifest + atomic Slot Lock."""
    param_tuple = tuple(float(x) for x in locked_param)
    # 1. Atomic manifest-validated Slot Lock + Input Lock BEFORE any formal draw
    lock_info = lock_store.acquire_formal_locks(
        card=spec.card,
        env=spec.env,
        env_kind=env_kind,
        seed_root=spec.seed_root,
        locked_param=param_tuple,
        target_vec=spec.target_vec,
        formal_n=int(n_rounds),
    )

    # 2. Execute exact draws with formal-stage disjoint seeds (on crash/abort, locks remain intact!)
    n_comp = len(spec.target_vec)
    comp_values: List[List[float]] = [[] for _ in range(n_comp)]
    k_nom = 0
    k_pro = 0
    for d in range(int(n_rounds)):
        seed = registry.derive_and_register(spec, "formal", 0, d, "formal_all")
        eff_vec, rej_nom, rej_pro = eval_formal_draw_fn(param_tuple, seed)
        if len(eff_vec) != n_comp:
            raise ValueError("Formal draw returned wrong component length")
        for j in range(n_comp):
            comp_values[j].append(float(eff_vec[j]))
        if bool(rej_nom):
            k_nom += 1
        if bool(rej_pro):
            k_pro += 1

    # 3. Compute exact statistics, Wilson 95% gate, and drift audit
    comp_stats = [
        compute_precision_stats(comp_values[j], float(spec.target_vec[j]))
        for j in range(n_comp)
    ]
    comp_means = [float(st["mean"]) for st in comp_stats]
    gates = evaluate_formal_env_gates(env_kind, k_nom, k_pro, int(n_rounds), expected_n=FORMAL_N)
    drift = evaluate_formal_injection_drift(
        comp_means,
        spec.target_vec,
        tol=FORMAL_DRIFT_TOL,
        enforce_drift=enforce_injection_drift,
    )
    combined = combine_gate_and_drift_verdict(gates["raw_gate_verdict"], drift)

    receipt = {
        "manifest_sha256": lock_info["manifest_sha256"],
        "slot_key": lock_info["slot_key"],
        "slot_sha256": lock_info["slot_sha256"],
        "lock_key": lock_info["lock_key"],
        "inputs_sha256": lock_info["inputs_sha256"],
        "card": spec.card,
        "env": spec.env,
        "norm_card": lock_info["norm_card"],
        "norm_env": lock_info["norm_env"],
        "seed_root": spec.seed_root,
        "env_kind": env_kind,
        "locked_param": list(param_tuple),
        "target_vec": [float(x) for x in spec.target_vec],
        "n_rounds": int(n_rounds),
        "nominal_reject_count": k_nom,
        "full_promotion_count": k_pro,
        "binding_gate_kind": gates["binding_gate_kind"],
        "binding_gate": gates["binding_gate"],
        "informational_gate_kind": gates["informational_gate_kind"],
        "informational_gate": gates["informational_gate"],
        "raw_gate_verdict": gates["raw_gate_verdict"],
        "component_mean_effects": comp_means,
        "component_stats": comp_stats,
        "enforce_injection_drift": bool(enforce_injection_drift),
        "injection_drift": drift,
        "verdict": combined["verdict"],
        "verdict_reason": combined["reason"],
        "drift_flagged": combined["drift_flagged"],
    }
    _, receipt_sha = lock_store.write_receipt_once(lock_info["lock_key"], receipt)
    out = dict(receipt)
    out["receipt_sha256"] = receipt_sha
    return out


# =============================================================================================
# True Bivariate Coherent Joint Calibration (§7.3)
# =============================================================================================

def evaluate_joint_point_adaptive(
    eval_joint_draw_fn: Callable[[float, float, int], Tuple[float, float]],
    spec: CalibrationSpec,
    registry: SeedRegistry,
    iteration: int,
    theta0: float,
    theta1: float,
    budget_remaining: int,
    ladder: Sequence[int] = PRECISION_LADDER,
    rel_se_max: float = SEARCH_REL_SE_MAX,
) -> Dict[str, Any]:
    """Evaluate a 2-parameter joint point in a single coherent trial with precision-only ladder."""
    t0, t1 = float(spec.target_vec[0]), float(spec.target_vec[1])
    vals0: List[float] = []
    vals1: List[float] = []
    precision_trace: List[Dict[str, Any]] = []
    draws_used = 0

    for rung_n in ladder:
        add_n = int(rung_n) - len(vals0)
        if add_n > budget_remaining - draws_used:
            return {
                "status": "HOLD_BUDGET_EXHAUSTED",
                "theta": [float(theta0), float(theta1)],
                "iteration": int(iteration),
                "draws_used": draws_used,
                "stats": precision_trace[-1] if precision_trace else None,
                "precision_trace": precision_trace,
            }
        start_draw = len(vals0)
        for d in range(start_draw, start_draw + add_n):
            seed = registry.derive_and_register(spec, "search", iteration, d, "joint")
            e0, e1 = eval_joint_draw_fn(float(theta0), float(theta1), seed)
            vals0.append(float(e0))
            vals1.append(float(e1))
            draws_used += 1
        s0 = compute_precision_stats(vals0, t0)
        s1 = compute_precision_stats(vals1, t1)
        finite = bool(s0["finite"] and s1["finite"])
        max_rel_se = max(float(s0["rel_se"]), float(s1["rel_se"])) if finite else None
        max_abs_err = max(float(s0["abs_rel_err"]), float(s1["abs_rel_err"])) if finite else None
        met = bool(finite and max_rel_se <= rel_se_max)
        row = {
            "rung_n": int(rung_n),
            "finite": finite,
            "c0": s0,
            "c1": s1,
            "max_rel_se": max_rel_se,
            "max_abs_rel_err": max_abs_err,
            "met_precision": met,
        }
        precision_trace.append(row)
        if not finite:
            return {
                "status": "HOLD_NONFINITE_EFFECT",
                "theta": [float(theta0), float(theta1)],
                "iteration": int(iteration),
                "draws_used": draws_used,
                "stats": row,
                "precision_trace": precision_trace,
            }
        if met:
            return {
                "status": "OK",
                "theta": [float(theta0), float(theta1)],
                "iteration": int(iteration),
                "draws_used": draws_used,
                "stats": row,
                "precision_trace": precision_trace,
            }

    return {
        "status": "HOLD_PRECISION_UNMET",
        "theta": [float(theta0), float(theta1)],
        "iteration": int(iteration),
        "draws_used": draws_used,
        "stats": precision_trace[-1],
        "precision_trace": precision_trace,
    }


def evaluate_marginal_only_submission(
    marginal_c0: Dict[str, Any],
    marginal_c1: Dict[str, Any],
) -> Dict[str, Any]:
    """Explicitly reject two separate marginal runs masquerading as a joint calibration."""
    return {
        "verdict": "HOLD_JOINT_UNVERIFIED",
        "reason": "SEPARATE_MARGINAL_RUNS_NOT_JOINT",
        "joint_verified": False,
        "marginal_diagnostics_only": {
            "c0_marginal_verdict": marginal_c0.get("verdict"),
            "c1_marginal_verdict": marginal_c1.get("verdict"),
            "warning": "Separate marginal runs cannot establish simultaneous joint attainment in the same trial.",
        },
    }


def calibrate_joint_bivariate(
    spec: CalibrationSpec,
    eval_joint_draw_fn: Callable[[float, float, int], Tuple[float, float]],
    registry: Optional[SeedRegistry] = None,
    max_cycles: int = JOINT_MAX_CYCLES,
    inner_bisection_iters: int = 10,
    ladder: Sequence[int] = PRECISION_LADDER,
) -> Dict[str, Any]:
    """Alternating component-wise bisection (max 4 cycles) on a coherent 2-parameter fixture."""
    reg = registry if registry is not None else SeedRegistry(spec.forbidden_historical_seeds)
    invalid = spec.validate()
    if invalid is not None:
        return {
            "verdict": "HOLD_JOINT_UNVERIFIED",
            "reason": invalid[1],
            "joint_verified": False,
            "preregistration": spec.to_prereg_dict(),
            "cycles": [],
            "selected_point": None,
            "confirm": None,
            "marginal_diagnostics_only": None,
            "search_draws_total": 0,
            "confirm_draws_total": 0,
        }

    budget_rem = int(spec.max_total_search_draws)
    search_draws_total = 0
    seed_iter_counter = 0

    theta = [
        0.5 * (float(spec.bounds[0][0]) + float(spec.bounds[0][1])),
        0.5 * (float(spec.bounds[1][0]) + float(spec.bounds[1][1])),
    ]
    best_point: Optional[Dict[str, Any]] = None
    cycle_traces: List[Dict[str, Any]] = []
    early_stopped = False

    def _next_iter_id() -> int:
        nonlocal seed_iter_counter
        val = seed_iter_counter
        seed_iter_counter += 1
        return val

    for cyc in range(1, min(int(max_cycles), JOINT_MAX_CYCLES) + 1):
        cyc_evals: List[Dict[str, Any]] = []
        for coord in (0, 1):
            lo_c, hi_c = float(spec.bounds[coord][0]), float(spec.bounds[coord][1])
            dir_c = int(spec.monotone_direction[coord])

            t_lo = [theta[0], theta[1]]
            t_lo[coord] = lo_c
            ev_lo = evaluate_joint_point_adaptive(
                eval_joint_draw_fn, spec, reg, _next_iter_id(), t_lo[0], t_lo[1], budget_rem, ladder=ladder
            )
            search_draws_total += ev_lo["draws_used"]
            budget_rem -= ev_lo["draws_used"]

            t_hi = [theta[0], theta[1]]
            t_hi[coord] = hi_c
            ev_hi = evaluate_joint_point_adaptive(
                eval_joint_draw_fn, spec, reg, _next_iter_id(), t_hi[0], t_hi[1], budget_rem, ladder=ladder
            )
            search_draws_total += ev_hi["draws_used"]
            budget_rem -= ev_hi["draws_used"]

            if ev_lo["status"] != "OK" or ev_hi["status"] != "OK":
                return {
                    "verdict": "HOLD_JOINT_UNVERIFIED",
                    "reason": "JOINT_PRECHECK_PRECISION_OR_BUDGET_HOLD",
                    "joint_verified": False,
                    "preregistration": spec.to_prereg_dict(),
                    "cycles": cycle_traces,
                    "selected_point": best_point,
                    "confirm": None,
                    "marginal_diagnostics_only": None,
                    "search_draws_total": search_draws_total,
                    "confirm_draws_total": 0,
                }

            ckey = "c%d" % coord
            r_lo = float(ev_lo["stats"][ckey]["ratio"])
            r_hi = float(ev_hi["stats"][ckey]["ratio"])
            se_lo = float(ev_lo["stats"][ckey]["rel_se"])
            se_hi = float(ev_hi["stats"][ckey]["rel_se"])
            if (r_hi - r_lo) * float(dir_c) <= 0.0:
                return {
                    "verdict": "HOLD_JOINT_UNVERIFIED",
                    "reason": "JOINT_COORD_%d_NON_MONOTONE" % coord,
                    "joint_verified": False,
                    "preregistration": spec.to_prereg_dict(),
                    "cycles": cycle_traces,
                    "selected_point": best_point,
                    "confirm": None,
                    "marginal_diagnostics_only": {"c0_ratio_lo": ev_lo["stats"]["c0"]["ratio"], "c1_ratio_lo": ev_lo["stats"]["c1"]["ratio"]},
                    "search_draws_total": search_draws_total,
                    "confirm_draws_total": 0,
                }
            min_r, min_se = (r_lo, se_lo) if dir_c == 1 else (r_hi, se_hi)
            max_r, max_se = (r_hi, se_hi) if dir_c == 1 else (r_lo, se_lo)
            if TARGET_CENTER < min_r - WILSON_Z_95 * min_se or TARGET_CENTER > max_r + WILSON_Z_95 * max_se:
                return {
                    "verdict": "HOLD_JOINT_UNVERIFIED",
                    "reason": "JOINT_COORD_%d_UNREACHABLE" % coord,
                    "joint_verified": False,
                    "preregistration": spec.to_prereg_dict(),
                    "cycles": cycle_traces,
                    "selected_point": best_point,
                    "confirm": None,
                    "marginal_diagnostics_only": {
                        "coord": coord,
                        "min_ratio": min_r,
                        "max_ratio": max_r,
                        "c0_hi_ratio": ev_hi["stats"]["c0"]["ratio"],
                        "c1_hi_ratio": ev_hi["stats"]["c1"]["ratio"],
                    },
                    "search_draws_total": search_draws_total,
                    "confirm_draws_total": 0,
                }

            cur_lo, cur_hi = lo_c, hi_c
            best_coord_rec: Optional[Dict[str, Any]] = None
            for step in range(1, min(int(inner_bisection_iters), MAX_BISECTION_ITERS) + 1):
                mid = 0.5 * (cur_lo + cur_hi)
                cand_t = [theta[0], theta[1]]
                cand_t[coord] = mid
                ev = evaluate_joint_point_adaptive(
                    eval_joint_draw_fn, spec, reg, _next_iter_id(), cand_t[0], cand_t[1], budget_rem, ladder=ladder
                )
                search_draws_total += ev["draws_used"]
                budget_rem -= ev["draws_used"]
                rec = {
                    "cycle": cyc,
                    "coord": coord,
                    "inner_iter": step,
                    "theta": cand_t,
                    "status": ev["status"],
                    "draws_used": ev["draws_used"],
                    "stats": ev["stats"],
                    "precision_trace": ev["precision_trace"],
                }
                cyc_evals.append(rec)
                if ev["status"] != "OK":
                    return {
                        "verdict": "HOLD_JOINT_UNVERIFIED",
                        "reason": "JOINT_SEARCH_" + ev["status"],
                        "joint_verified": False,
                        "preregistration": spec.to_prereg_dict(),
                        "cycles": cycle_traces,
                        "selected_point": best_point,
                        "confirm": None,
                        "marginal_diagnostics_only": None,
                        "search_draws_total": search_draws_total,
                        "confirm_draws_total": 0,
                    }

                c_err = float(ev["stats"][ckey]["abs_rel_err"])
                if best_coord_rec is None or c_err < float(best_coord_rec["stats"][ckey]["abs_rel_err"]):
                    best_coord_rec = rec

                g_err = float(ev["stats"]["max_abs_rel_err"])
                if best_point is None or g_err < float(best_point["stats"]["max_abs_rel_err"]):
                    best_point = rec

                if float(ev["stats"][ckey]["rel_se"]) <= SEARCH_REL_SE_MAX and c_err <= 0.005:
                    break

                r_c = float(ev["stats"][ckey]["ratio"])
                if dir_c == 1:
                    if r_c < TARGET_CENTER:
                        cur_lo = mid
                    else:
                        cur_hi = mid
                else:
                    if r_c < TARGET_CENTER:
                        cur_hi = mid
                    else:
                        cur_lo = mid

            assert best_coord_rec is not None
            theta[coord] = float(best_coord_rec["theta"][coord])

        cycle_traces.append({"cycle": cyc, "theta_end": [theta[0], theta[1]], "eval_count": len(cyc_evals)})
        if (
            best_point is not None
            and float(best_point["stats"]["max_rel_se"]) <= SEARCH_REL_SE_MAX
            and float(best_point["stats"]["max_abs_rel_err"]) <= 0.008
        ):
            early_stopped = True
            break

    assert best_point is not None
    if float(best_point["stats"]["max_abs_rel_err"]) > CONFIRM_RATIO_TOL:
        return {
            "verdict": "HOLD_JOINT_UNVERIFIED",
            "reason": "JOINT_TARGET_NOT_SIMULTANEOUSLY_ATTAINED",
            "joint_verified": False,
            "early_stopped": early_stopped,
            "preregistration": spec.to_prereg_dict(),
            "cycles": cycle_traces,
            "selected_point": best_point,
            "confirm": None,
            "marginal_diagnostics_only": {
                "c0_ratio": best_point["stats"]["c0"]["ratio"],
                "c1_ratio": best_point["stats"]["c1"]["ratio"],
                "max_abs_rel_err": best_point["stats"]["max_abs_rel_err"],
            },
            "search_draws_total": search_draws_total,
            "confirm_draws_total": 0,
        }

    if len(reg.seeds_by_stage["confirm"]) > 0:
        raise ConfirmReuseError("CONFIRM_RERUN_BLOCKED: joint confirm already executed")

    t0, t1 = float(spec.target_vec[0]), float(spec.target_vec[1])
    n0 = size_confirm_rounds(float(best_point["stats"]["c0"]["sample_sd"]), t0, CONFIRM_REL_SE_MAX)
    n1 = size_confirm_rounds(float(best_point["stats"]["c1"]["sample_sd"]), t1, CONFIRM_REL_SE_MAX)
    n_confirm = max(n0, n1)
    if n_confirm > int(spec.max_confirm_draws):
        return {
            "verdict": "HOLD_JOINT_UNVERIFIED",
            "reason": "JOINT_CONFIRM_BUDGET_EXCEEDED",
            "joint_verified": False,
            "preregistration": spec.to_prereg_dict(),
            "cycles": cycle_traces,
            "selected_point": best_point,
            "confirm": {"verdict": "HOLD_JOINT_UNVERIFIED", "planned_n": n_confirm, "draws_used": 0},
            "marginal_diagnostics_only": None,
            "search_draws_total": search_draws_total,
            "confirm_draws_total": 0,
        }

    sel_t0, sel_t1 = float(best_point["theta"][0]), float(best_point["theta"][1])
    c_vals0: List[float] = []
    c_vals1: List[float] = []
    for d in range(n_confirm):
        seed = reg.derive_and_register(spec, "confirm", 0, d, "joint")
        e0, e1 = eval_joint_draw_fn(sel_t0, sel_t1, seed)
        c_vals0.append(float(e0))
        c_vals1.append(float(e1))

    cs0 = compute_precision_stats(c_vals0, t0)
    cs1 = compute_precision_stats(c_vals1, t1)
    finite = bool(cs0["finite"] and cs1["finite"])
    max_rel_se = max(float(cs0["rel_se"]), float(cs1["rel_se"])) if finite else None
    max_abs_err = max(float(cs0["abs_rel_err"]), float(cs1["abs_rel_err"])) if finite else None

    if not finite:
        c_verdict, c_reason = "HOLD_JOINT_UNVERIFIED", "JOINT_CONFIRM_NONFINITE"
    elif max_rel_se > CONFIRM_REL_SE_MAX:
        c_verdict, c_reason = "HOLD_JOINT_UNVERIFIED", "JOINT_CONFIRM_PRECISION_UNMET"
    elif max_abs_err > CONFIRM_RATIO_TOL:
        c_verdict, c_reason = "HOLD_JOINT_UNVERIFIED", "JOINT_CONFIRM_DRIFT_HOLD"
    else:
        c_verdict, c_reason = "PASS", "JOINT_CONFIRM_PASS"

    confirm_obj = {
        "verdict": c_verdict,
        "reason": c_reason,
        "theta": [sel_t0, sel_t1],
        "planned_n": n_confirm,
        "draws_used": n_confirm,
        "c0": cs0,
        "c1": cs1,
        "max_rel_se": max_rel_se,
        "max_abs_rel_err": max_abs_err,
    }
    return {
        "verdict": "READY_FOR_FORMAL" if c_verdict == "PASS" else "HOLD_JOINT_UNVERIFIED",
        "reason": c_reason,
        "joint_verified": bool(c_verdict == "PASS"),
        "early_stopped": early_stopped,
        "preregistration": spec.to_prereg_dict(),
        "cycles": cycle_traces,
        "selected_point": best_point,
        "confirm": confirm_obj,
        "marginal_diagnostics_only": {
            "c0_confirm_ratio": cs0["ratio"],
            "c1_confirm_ratio": cs1["ratio"],
            "note": "Marginal component ratios reported separately alongside joint verdict.",
        },
        "search_draws_total": search_draws_total,
        "confirm_draws_total": n_confirm,
    }
