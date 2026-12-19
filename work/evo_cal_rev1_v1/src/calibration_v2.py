"""LC5-EVO-D1.2.1 / CAL-REV1 — Synthetic Statistical Calibrator v2.

Pure Python 3.9.6 standard library ONLY (zero third-party imports).
Implements every clause of D1_2_1_ANTIGRAVITY.md §7.1–§7.5:
  - Pre-registered specification & 3-stage pairwise-disjoint SHA-256 -> uint64 seed derivation
  - Directional monotonicity & boundary reachability pre-check
  - Scalar symmetric bisection centered at 1.000 (max 14 iters), precision-only adaptive ladder
    [256, 512, 1024, 2048, 4096] (stop when rel_SE <= 0.025), best-point retention with earliest tie-break
  - Single independent confirm gate (variance-sized multiple of 256, min 256; rel_SE <= 0.010, |r-1| <= 0.020)
  - Single formal N=2,000 run with atomic write-once prior anti-rerun lock + read-only verify_formal_replay
  - Formal injection drift audit (|r-1| <= 0.025 -> INJECTION_DRIFT_HOLD; NEVER masks FAIL or INVALID)
  - True bivariate coherent joint calibration (alternating component-wise bisection, max 4 cycles;
    rejects unknown coherence, single-param ratio mismatch, or separate marginal runs -> HOLD_JOINT_UNVERIFIED)
  - Preserved Control-N3_v3 exact N=2,000 two-sided 95% Wilson CI gates (z = 1.95996398454)
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import math
import os
import pathlib
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple


# =============================================================================================
# Frozen CAL-REV1 Constants (D1_2_1_ANTIGRAVITY.md §7.1–§7.4)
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


# =============================================================================================
# Structured Exceptions
# =============================================================================================

class SeedCollisionError(ValueError):
    """Raised on any cross-stage seed overlap, duplicate registration, or historical seed reuse."""

    code: str = "SEED_COLLISION"


class FormalLockRerunError(RuntimeError):
    """Raised when attempting to re-execute a formal run whose prior persistent lock already exists."""

    code: str = "FORMAL_LOCK_RERUN_BLOCKED"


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

    # 1. Directional monotonicity & boundary reachability pre-check (search iters 0 and 1)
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

    # 2. Symmetric bisection (max 14 iters, search iters 2 .. max_iters+1)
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
        # Strictly '<' guarantees earliest iteration wins ties!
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

    # 3. Single independent confirm gate (§7.2)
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
# Persistent Anti-Rerun Formal Lock & Formal N = 2,000 Runner (§7.2)
# =============================================================================================

def compute_formal_lock_key(
    card: str,
    env: str,
    seed_root: str,
    target_vec: Sequence[float],
    locked_param: Sequence[float],
    formal_n: int = FORMAL_N,
) -> Tuple[str, str]:
    """Return (lock_key, canonical_inputs_sha256) for atomic prior formal locking."""
    payload = {
        "schema": "cal_rev1_formal_lock_v2",
        "card": str(card),
        "env": str(env),
        "seed_root": str(seed_root),
        "target_vec": [round(float(x), 12) for x in target_vec],
        "locked_param": [round(float(x), 12) for x in locked_param],
        "formal_n": int(formal_n),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    return "formal_" + digest[:24], digest


class FormalLockStore:
    """Atomic write-once prior lock store on disk; survives restarts and blocks all reruns."""

    def __init__(self, lock_dir: pathlib.Path) -> None:
        self.lock_dir = pathlib.Path(lock_dir)

    def _lock_file(self, lock_key: str) -> pathlib.Path:
        return self.lock_dir / ("%s.lock.json" % lock_key)

    def _receipt_file(self, lock_key: str) -> pathlib.Path:
        return self.lock_dir / ("%s.receipt.json" % lock_key)

    def acquire_prior_lock(self, lock_key: str, inputs_sha256: str, metadata: Dict[str, Any]) -> pathlib.Path:
        """Atomically create a write-once prior lock file BEFORE executing formal draws."""
        self.lock_dir.mkdir(parents=True, exist_ok=True)
        lock_path = self._lock_file(lock_key)
        header = {
            "lock_key": lock_key,
            "inputs_sha256": inputs_sha256,
            "status": "LOCKED_PRIOR_TO_EXECUTION",
            "metadata": metadata,
        }
        payload = (json.dumps(header, sort_keys=True, indent=2) + "\n").encode("utf-8")
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise FormalLockRerunError(
                "FORMAL_LOCK_RERUN_BLOCKED: prior lock already exists for %s" % lock_key
            )
        try:
            os.write(fd, payload)
            os.fsync(fd)
        finally:
            os.close(fd)
        return lock_path

    def write_receipt_once(self, lock_key: str, receipt: Dict[str, Any]) -> pathlib.Path:
        """Atomically persist immutable formal receipt once (never overwrites)."""
        receipt_path = self._receipt_file(lock_key)
        canonical = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode("utf-8")
        wrapped = dict(receipt)
        wrapped["receipt_sha256"] = hashlib.sha256(canonical).hexdigest()
        payload = (json.dumps(wrapped, sort_keys=True, indent=2) + "\n").encode("utf-8")
        try:
            fd = os.open(str(receipt_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise FormalLockRerunError(
                "FORMAL_LOCK_RERUN_BLOCKED: receipt already exists for %s" % lock_key
            )
        try:
            os.write(fd, payload)
            os.fsync(fd)
        finally:
            os.close(fd)
        return receipt_path

    def verify_formal_replay(
        self,
        lock_key: str,
        expected_inputs_sha256: str,
    ) -> Dict[str, Any]:
        """Strictly read-only replay verification: checks prior lock, receipt hash, Wilson gate, and drift."""
        lock_path = self._lock_file(lock_key)
        receipt_path = self._receipt_file(lock_key)
        if not lock_path.exists() or not receipt_path.exists():
            return {
                "replay_ok": False,
                "reason": "MISSING_LOCK_OR_RECEIPT",
                "draws_executed_during_replay": 0,
            }
        lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
        receipt_data = json.loads(receipt_path.read_text(encoding="utf-8"))

        if lock_data.get("inputs_sha256") != expected_inputs_sha256:
            return {
                "replay_ok": False,
                "reason": "LOCK_INPUTS_HASH_MISMATCH",
                "draws_executed_during_replay": 0,
            }
        saved_sha = receipt_data.get("receipt_sha256")
        body = {k: v for k, v in receipt_data.items() if k != "receipt_sha256"}
        recomp_sha = hashlib.sha256(
            json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if saved_sha != recomp_sha:
            return {
                "replay_ok": False,
                "reason": "RECEIPT_SHA256_MISMATCH",
                "draws_executed_during_replay": 0,
            }

        # Recompute gate and drift verdict from saved raw counts and component means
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

        verdict_match = (
            recomp_gates["raw_gate_verdict"] == body["raw_gate_verdict"]
            and recomp_final["verdict"] == body["verdict"]
            and drift_check["drift_ok"] == body["injection_drift"]["drift_ok"]
        )
        return {
            "replay_ok": bool(verdict_match),
            "reason": "REPLAY_VERIFIED_READ_ONLY" if verdict_match else "REPLAY_VERDICT_MISMATCH",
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
    """Execute a single formal N=2,000 run guarded by an atomic prior persistent lock."""
    param_tuple = tuple(float(x) for x in locked_param)
    lock_key, inputs_sha = compute_formal_lock_key(
        spec.card, spec.env, spec.seed_root, spec.target_vec, param_tuple, formal_n=int(n_rounds)
    )
    # 1. Atomic write-once prior lock BEFORE any formal draw
    lock_store.acquire_prior_lock(
        lock_key,
        inputs_sha,
        {
            "card": spec.card,
            "env": spec.env,
            "env_kind": env_kind,
            "n_rounds": int(n_rounds),
        },
    )

    # 2. Execute exact draws with formal-stage disjoint seeds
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
        "lock_key": lock_key,
        "inputs_sha256": inputs_sha,
        "card": spec.card,
        "env": spec.env,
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
    lock_store.write_receipt_once(lock_key, receipt)
    return receipt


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

            # Coordinate boundary reachability & monotonicity pre-check holding other coord fixed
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

                # Global best point minimizes max_j |r_j - 1.000| (earliest tie-break)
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
    # Check whether joint search actually attained joint closeness before confirm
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

    # Joint single independent confirm gate (§7.3)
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
