"""Component 6: Control-N3_v3 (strict equal-length whole-group v3A, conditional-null v3B),
symmetric refit & re-selection pipeline, exact Wilson 95% decision gate & binomial math,
and unique drill ID / seed namespace guard.

Pure Python standard library implementation for LC5-RC2 E00 (WO-00 Rev.2).
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from contracts import (
    ContractViolationError,
    DomainCutoffViolationError,
    DuplicateKeyError,
    LeakageViolationError,
    SchemaViolationError,
    canonical_hash,
    check_unique_keys,
)
from vol_baselines_b0_b1 import (
    BASELINE_CONTRACT_R2,
    ModelRow,
    ShallowTreeConfig,
    ShallowTreeControlAdapter,
    VolBaselineTransform,
    apply_ridge_residual,
    fit_weighted_l2_logistic,
    fit_weighted_ridge_residualizer,
    weighted_auc,
    weighted_brier,
    weighted_corr,
)

WILSON_Z_95: float = 1.95996398454
FORMAL_CALIBRATION_N: int = 2000
FPR_TOLERANCE_UPPER: float = 0.075
POWER_FLOOR_LOWER: float = 0.80

SMOKE_SEED_ROOT: int = 20261216
SMOKE_NAMESPACE: str = "E00_SMOKE"
FORMAL_RESERVED_NAMESPACE: str = "FORMAL_N2000_RESERVED_DO_NOT_RUN"

ALL_SCENARIOS: Tuple[str, ...] = ("N0", "N1", "N2", "N2_STEP", "N3", "N4", "P1", "P2")
V3A_EXCHANGEABLE_SCENARIOS: frozenset = frozenset({"N0", "N1", "N3"})
V3B_APPLICABLE_SCENARIOS: frozenset = frozenset({"N0", "N1", "N2", "N2_STEP", "N3", "N4", "P1", "P2"})
COUNTEREXAMPLE_ONLY_SCENARIOS: frozenset = frozenset({"P2"})


def wilson_ci_95(k: int, n: int, z: float = WILSON_Z_95) -> Tuple[float, float]:
    """Exact two-sided Wilson 95% confidence interval with unrounded z=1.95996398454."""
    if n <= 0 or k < 0 or k > n:
        raise SchemaViolationError("INVALID_WILSON_COUNTS", f"Invalid k={k}, n={n}")
    p = float(k) / float(n)
    z2 = z * z
    denom = 1.0 + z2 / float(n)
    center = p + z2 / (2.0 * float(n))
    half = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n))) / float(n))
    return (center - half) / denom, (center + half) / denom


def exact_binomial_prob(n: int, low: int, high: int, p_str: str) -> float:
    """Exact binomial probability P(low <= X <= high) using exact integer combinatorics and Fraction."""
    if low > high or low < 0 or high > n:
        raise SchemaViolationError("INVALID_BINOM_RANGE", f"Invalid range [{low},{high}] for n={n}")
    a, b = Fraction(p_str).as_integer_ratio()
    num = sum(math.comb(n, i) * (a ** i) * ((b - a) ** (n - i)) for i in range(low, high + 1))
    return float(Fraction(num, b ** n))


def compute_rc2_math_reference_table() -> Dict[str, Any]:
    """Independently compute every exact number in RC2_DECISIONS.md Section 3."""
    def cutoffs_for_n(n: int) -> List[int]:
        cis = [wilson_ci_95(k, n) for k in range(n + 1)]
        fpr_pass_max = max(i for i, (_, u) in enumerate(cis) if u <= FPR_TOLERANCE_UPPER)
        fpr_fail_min = min(i for i, (l, _) in enumerate(cis) if l > FPR_TOLERANCE_UPPER)
        pwr_fail_max = max(i for i, (_, u) in enumerate(cis) if u < POWER_FLOOR_LOWER)
        pwr_pass_min = min(i for i, (l, _) in enumerate(cis) if l >= POWER_FLOOR_LOWER)
        return [fpr_pass_max, fpr_fail_min, pwr_fail_max, pwr_pass_min]

    q_step = math.erfc(1.3 / math.sqrt(2.0)) / 2.0
    r2_plain_ols = math.exp(-(1.3 ** 2)) * (1.0 + (1.3 ** 2) / 2.0) / (2.0 * math.pi * q_step * (1.0 - q_step))

    table = {
        "wilson_z_95": WILSON_Z_95,
        "wilson_10_of_200_upper": wilson_ci_95(10, 200)[1],
        "pass_200_true_0p05_k_le_7": exact_binomial_prob(200, 0, 7, "0.05"),
        "onesided_p_200_k_ge_18_true_0p05": exact_binomial_prob(200, 18, 200, "0.05"),
        "onesided_p_200_k_ge_19_true_0p05": exact_binomial_prob(200, 19, 200, "0.05"),
        "detect_200_k_ge_19_true_0p10": exact_binomial_prob(200, 19, 200, "0.10"),
        "pass_1000_true_0p05_wilson_pass": exact_binomial_prob(1000, 0, 58, "0.05"),
        "pass_2000_true_0p05_k_le_126": exact_binomial_prob(2000, 0, 126, "0.05"),
        "fail_2000_true_0p10_k_ge_174": exact_binomial_prob(2000, 174, 2000, "0.10"),
        "power_2000_true_0p85_k_ge_1636": exact_binomial_prob(2000, 1636, 2000, "0.85"),
        "step_neg1p3_plain_ols_r2": r2_plain_ols,
        "floors": {str(n): cutoffs_for_n(n) for n in (200, 1000, 2000)},
    }
    return table


def evaluate_formal_calibration_gate(
    mode: str,
    k: int,
    n: int,
    rep_ids: Optional[Sequence[str]] = None,
    environments: Optional[Sequence[str]] = None,
    failed_reps: int = 0,
    exchangeable_ok: bool = True,
    is_math_fixture: bool = False,
    is_positive_control_valid: bool = True,
) -> Dict[str, Any]:
    """Single hard Wilson 95% formal calibration decision gate per LC5-RC2 §4.3.

    Strictly forbids formal PASS for N != 2000, missing/failed/duplicate reps, pooled environments,
    non-exchangeable v3A claims, counterexample P2 masquerading as positive control, or math fixtures
    masquerading as empirical calibration evidence.
    """
    if mode not in ("FPR", "POWER"):
        raise SchemaViolationError("INVALID_GATE_MODE", f"mode must be FPR or POWER, got {mode}")

    low, high = wilson_ci_95(k, n)
    p_hat = float(k) / float(n)
    mc_se = math.sqrt(p_hat * (1.0 - p_hat) / float(n))
    diag_p = (
        exact_binomial_prob(n, k, n, "0.05")
        if mode == "FPR"
        else exact_binomial_prob(n, 0, k, "0.80")
    )

    rejection_reasons: List[str] = []
    if n != FORMAL_CALIBRATION_N:
        rejection_reasons.append(f"NON_FORMAL_N:{n}_REQUIRED_{FORMAL_CALIBRATION_N}")
    if failed_reps > 0:
        rejection_reasons.append(f"INCOMPLETE_FAILED_REPS:{failed_reps}")
    if rep_ids is not None:
        if len(rep_ids) != n:
            rejection_reasons.append(f"REP_ID_COUNT_MISMATCH:{len(rep_ids)}_NE_{n}")
        if len(set(rep_ids)) != len(rep_ids):
            rejection_reasons.append("DUPLICATE_REP_IDS_DETECTED")
    if environments is not None:
        unique_envs = sorted(set(environments))
        if len(unique_envs) != 1:
            rejection_reasons.append(f"POOLED_ENVIRONMENTS_FORBIDDEN:{unique_envs}")
    if not exchangeable_ok:
        rejection_reasons.append("NON_EXCHANGEABLE_SCENARIO_HOLD")
    if mode == "POWER" and not is_positive_control_valid:
        rejection_reasons.append("COUNTEREXAMPLE_CANNOT_BE_POSITIVE_CONTROL")

    # Raw Wilson mathematical boundary decision (applicable to N=2000 cutoffs)
    if mode == "FPR":
        if high <= FPR_TOLERANCE_UPPER:
            math_boundary_verdict = "PASS"
        elif low > FPR_TOLERANCE_UPPER:
            math_boundary_verdict = "FAIL"
        else:
            math_boundary_verdict = "HOLD"
    else:
        if low >= POWER_FLOOR_LOWER:
            math_boundary_verdict = "PASS"
        elif high < POWER_FLOOR_LOWER:
            math_boundary_verdict = "FAIL"
        else:
            math_boundary_verdict = "HOLD"

    # Formal empirical verdict: CANNOT be CALIBRATION_PASS if any integrity or math-fixture guard triggers
    if is_math_fixture:
        formal_verdict = "MATH_FIXTURE_ONLY_NOT_EMPIRICAL_EVIDENCE"
        formal_pass_allowed = False
    elif rejection_reasons:
        if any(
            r.startswith(("DUPLICATE_REP_IDS", "POOLED_ENVIRONMENTS", "INCOMPLETE_FAILED_REPS", "REP_ID_COUNT_MISMATCH", "COUNTEREXAMPLE"))
            for r in rejection_reasons
        ):
            formal_verdict = "INVALID"
        else:
            formal_verdict = "HOLD"
        formal_pass_allowed = False
    else:
        formal_verdict = f"CALIBRATION_{math_boundary_verdict}" if math_boundary_verdict == "PASS" else math_boundary_verdict
        formal_pass_allowed = math_boundary_verdict == "PASS"

    return {
        "mode": mode,
        "k": k,
        "n": n,
        "rate": p_hat,
        "wilson_low": low,
        "wilson_high": high,
        "mc_se": mc_se,
        "diagnostic_exact_binom_p": diag_p,
        "math_boundary_verdict": math_boundary_verdict,
        "formal_verdict": formal_verdict,
        "formal_pass_allowed": formal_pass_allowed,
        "is_math_fixture": is_math_fixture,
        "rejection_reasons": rejection_reasons,
    }


def derive_drill_seed(
    scenario: str,
    rep_idx: int,
    seed_root: int = SMOKE_SEED_ROOT,
    namespace: str = SMOKE_NAMESPACE,
    allow_formal_namespace: bool = False,
) -> Tuple[str, int]:
    """Derive deterministic drill_id and 64-bit integer seed; blocks formal reserved namespace in E00."""
    if not allow_formal_namespace and (
        namespace == FORMAL_RESERVED_NAMESPACE or namespace.upper().startswith("FORMAL")
    ):
        raise ContractViolationError(
            "FORMAL_SEED_NAMESPACE_LOCKED",
            f"Namespace '{namespace}' is reserved for separately authorized formal calibration and forbidden in E00.",
        )
    if rep_idx <= 0:
        raise SchemaViolationError("INVALID_REP_IDX", f"rep_idx must be >= 1, got {rep_idx}")
    drill_id = f"{namespace}_{scenario}_R{rep_idx:02d}"
    digest = hashlib.sha256(f"{seed_root}|{namespace}|{scenario}|{rep_idx}".encode("utf-8")).digest()
    seed_int = int.from_bytes(digest[:8], "big")
    return drill_id, seed_int


def _seeded_derangement_or_perm(items: List[str], rng: random.Random) -> List[str]:
    """Deterministic seeded permutation of length >= 2; tries to maximize swaps (derangement when possible)."""
    n = len(items)
    if n <= 1:
        return list(items)
    perm = list(items)
    rng.shuffle(perm)
    # If identical to identity on small n, rotate by 1 deterministically so permutation moves items
    if all(a == b for a, b in zip(items, perm)):
        perm = perm[1:] + perm[:1]
    return perm


def run_v3a_equal_length_permutation(
    rows: Sequence[Dict[str, Any]],
    seed: int,
    allowed_cutoff_ts: int,
    stratum_fn: Callable[[Dict[str, Any]], str],
    scenario_is_exchangeable: bool = True,
    min_exchangeable_weight_share: float = 0.80,
) -> Dict[str, Any]:
    """Control-N3_v3A: strict 1-to-1 equal-length whole-group permutation with full donor traceability.

    Hard rules:
    - Domain & maturity cutoff enforced BEFORE building donor graph.
    - Groups are ONLY mapped 1-to-1 within exact (stratum, group_len) buckets.
    - Internal order inside every group is preserved verbatim (zero slicing/padding/concatenation).
    - If scenario is non-exchangeable or exchangeable weight share < 80%, returns honest HOLD.
    """
    check_unique_keys(rows, lambda r: r["event_id"], "v3a_input_rows")
    for r in rows:
        if r.get("domain", "S") != "S":
            raise DomainCutoffViolationError(
                "V3A_FORBIDDEN_DOMAIN", f"Row {r['event_id']} domain={r.get('domain')} forbidden in v3A."
            )
        if int(r["signal_close_ts"]) >= allowed_cutoff_ts or int(r["maturity_at_ts"]) >= allowed_cutoff_ts:
            raise DomainCutoffViolationError(
                "V3A_POST_CUTOFF_DONOR",
                f"Row {r['event_id']} exceeds allowed_cutoff_ts={allowed_cutoff_ts}.",
            )

    # Group rows by group_id, preserving chronological/internal order
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(r["group_id"], []).append(r)
    for gid in groups:
        groups[gid].sort(key=lambda r: (int(r["bar_idx"]), int(r["signal_close_ts"]), str(r["event_id"])))

    # Validate each group belongs to a single stratum
    buckets: Dict[Tuple[str, int], List[str]] = {}
    group_weight: Dict[str, float] = {}
    for gid, members in sorted(groups.items()):
        strata = {stratum_fn(m) for m in members}
        if len(strata) != 1:
            raise SchemaViolationError(
                "MIXED_STRATUM_GROUP", f"Group {gid} spans multiple strata {sorted(strata)}."
            )
        st = next(iter(strata))
        g_len = len(members)
        buckets.setdefault((st, g_len), []).append(gid)
        group_weight[gid] = math.fsum(float(m["weight"]) for m in members)

    rng = random.Random(seed)
    donor_map_by_group: Dict[str, str] = {}
    singleton_buckets = 0
    total_weight = math.fsum(group_weight.values())
    exchangeable_weight = 0.0
    unswapped_weight = 0.0
    swapped_groups = 0

    for (st, g_len), gids in sorted(buckets.items()):
        gids_sorted = sorted(gids)
        b_size = len(gids_sorted)
        if b_size == 1:
            singleton_buckets += 1
            donor_map_by_group[gids_sorted[0]] = gids_sorted[0]
            unswapped_weight += group_weight[gids_sorted[0]]
        else:
            perm = _seeded_derangement_or_perm(gids_sorted, rng)
            for rec_gid, don_gid in zip(gids_sorted, perm):
                donor_map_by_group[rec_gid] = don_gid
                exchangeable_weight += group_weight[rec_gid]
                if rec_gid != don_gid:
                    swapped_groups += 1
                else:
                    unswapped_weight += group_weight[rec_gid]

    exchangeable_share = (exchangeable_weight / total_weight) if total_weight > 0.0 else 0.0
    unswapped_share = (unswapped_weight / total_weight) if total_weight > 0.0 else 1.0
    effective_swap_rate = (swapped_groups / len(groups)) if groups else 0.0

    # Construct permuted labels + row-by-row donor trace
    permuted_labels: Dict[str, int] = {}
    donor_trace: List[Dict[str, Any]] = []
    for rec_gid, rec_members in sorted(groups.items()):
        don_gid = donor_map_by_group[rec_gid]
        don_members = groups[don_gid]
        st = stratum_fn(rec_members[0])
        b_size = len(buckets[(st, len(rec_members))])
        for pos, (rm, dm) in enumerate(zip(rec_members, don_members)):
            permuted_labels[rm["event_id"]] = int(dm["y"])
            donor_trace.append(
                {
                    "recipient_event_id": rm["event_id"],
                    "recipient_group_id": rec_gid,
                    "recipient_year": int(rm["year"]),
                    "recipient_stratum": st,
                    "donor_event_id": dm["event_id"],
                    "donor_group_id": don_gid,
                    "donor_year": int(dm["year"]),
                    "donor_stratum": stratum_fn(dm),
                    "donor_maturity_at_ts": int(dm["maturity_at_ts"]),
                    "bucket_len": len(rec_members),
                    "bucket_size": b_size,
                    "row_pos_in_group": pos,
                    "donor_row_pos_in_group": pos,
                    "swapped": rec_gid != don_gid,
                    "assigned_y": int(dm["y"]),
                }
            )

    if not scenario_is_exchangeable:
        status = "HOLD_NON_EXCHANGEABLE_SCENARIO"
    elif exchangeable_share < min_exchangeable_weight_share:
        status = "HOLD_LOW_EXCHANGEABILITY"
    else:
        status = "OK"

    return {
        "control_type": "v3A",
        "status": status,
        "seed": seed,
        "n_rows": len(rows),
        "n_groups": len(groups),
        "singleton_bucket_count": singleton_buckets,
        "effective_swap_rate": effective_swap_rate,
        "exchangeable_weight_share": exchangeable_share,
        "unswapped_weight_share": unswapped_share,
        "permuted_labels": permuted_labels,
        "donor_trace": donor_trace,
        "donor_trace_hash": canonical_hash(donor_trace),
    }


def audit_v3a_donor_trace(
    donor_trace: Sequence[Dict[str, Any]],
    allowed_cutoff_ts: int,
    expected_event_ids: Set[str],
    expected_group_lengths: Dict[str, int],
) -> Dict[str, Any]:
    """Independent structural audit of a v3A donor trace; catches reslicing, wrong-year, future, missing/dup donors."""
    errors: List[Dict[str, Any]] = []

    rec_ids = [t["recipient_event_id"] for t in donor_trace]
    don_ids = [t["donor_event_id"] for t in donor_trace]
    if len(set(rec_ids)) != len(rec_ids):
        errors.append({"code": "DUPLICATE_RECIPIENT_EVENT", "detail": "Duplicate recipient_event_id in donor_trace."})
    if len(set(don_ids)) != len(don_ids):
        errors.append({"code": "DUPLICATE_DONOR_EVENT", "detail": "Donor event reused (not 1-to-1 bijection)."})
    if set(rec_ids) != expected_event_ids:
        missing = sorted(expected_event_ids - set(rec_ids))[:5]
        extra = sorted(set(rec_ids) - expected_event_ids)[:5]
        errors.append({"code": "EVENT_SET_MISMATCH", "missing": missing, "extra": extra})

    by_rec_group: Dict[str, List[Dict[str, Any]]] = {}
    for row in donor_trace:
        by_rec_group.setdefault(row["recipient_group_id"], []).append(row)
        if int(row["donor_maturity_at_ts"]) >= allowed_cutoff_ts:
            errors.append(
                {
                    "code": "FUTURE_OR_POST_CUTOFF_DONOR",
                    "recipient_event_id": row["recipient_event_id"],
                    "donor_event_id": row["donor_event_id"],
                    "donor_maturity_at_ts": row["donor_maturity_at_ts"],
                    "allowed_cutoff_ts": allowed_cutoff_ts,
                }
            )
        if row["recipient_stratum"] != row["donor_stratum"]:
            errors.append(
                {
                    "code": "WRONG_STRATUM_OR_YEAR_DONOR",
                    "recipient_event_id": row["recipient_event_id"],
                    "recipient_stratum": row["recipient_stratum"],
                    "donor_stratum": row["donor_stratum"],
                }
            )

    for rec_gid, members in by_rec_group.items():
        don_gids = {m["donor_group_id"] for m in members}
        if len(don_gids) != 1:
            errors.append(
                {
                    "code": "RIBBON_RESLICE_DETECTED",
                    "recipient_group_id": rec_gid,
                    "mixed_donor_groups": sorted(don_gids),
                }
            )
        don_gid = next(iter(don_gids))
        exp_rec_len = expected_group_lengths.get(rec_gid)
        exp_don_len = expected_group_lengths.get(don_gid)
        if exp_rec_len != len(members) or exp_don_len != exp_rec_len:
            errors.append(
                {
                    "code": "UNEQUAL_GROUP_LENGTH_DETECTED",
                    "recipient_group_id": rec_gid,
                    "donor_group_id": don_gid,
                    "rec_len": len(members),
                    "exp_rec_len": exp_rec_len,
                    "exp_don_len": exp_don_len,
                }
            )
        for m in members:
            if m["row_pos_in_group"] != m["donor_row_pos_in_group"]:
                errors.append(
                    {
                        "code": "INTERNAL_ORDER_BROKEN",
                        "recipient_event_id": m["recipient_event_id"],
                        "rec_pos": m["row_pos_in_group"],
                        "don_pos": m["donor_row_pos_in_group"],
                    }
                )

    return {"passed": len(errors) == 0, "error_count": len(errors), "errors": errors[:20]}


def _normal_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def run_v3b_conditional_null(
    rows: Sequence[Dict[str, Any]],
    baseline_probs: Dict[str, float],
    seed: int,
    v_wave: float,
    v_block: float,
    v_indiv: float,
    allowed_cutoff_ts: int,
) -> Dict[str, Any]:
    """Control-N3_v3B: conditional null keeping B, X, and timestamps fixed; Y* = 1{Phi(Z) < p}."""
    if min(v_wave, v_block, v_indiv) < 0.0 or abs((v_wave + v_block + v_indiv) - 1.0) > 1e-12:
        raise SchemaViolationError(
            "INVALID_V3B_VARIANCE_SHARES",
            f"Variance shares must be >=0 and sum to 1, got ({v_wave}, {v_block}, {v_indiv}).",
        )
    check_unique_keys(rows, lambda r: r["event_id"], "v3b_input_rows")
    for r in rows:
        if r.get("domain", "S") != "S":
            raise DomainCutoffViolationError("V3B_FORBIDDEN_DOMAIN", f"Row {r['event_id']} domain disallowed.")
        if int(r["signal_close_ts"]) >= allowed_cutoff_ts or int(r["maturity_at_ts"]) >= allowed_cutoff_ts:
            raise DomainCutoffViolationError("V3B_POST_CUTOFF_ROW", f"Row {r['event_id']} exceeds cutoff.")

    rng = random.Random(seed)
    sw = math.sqrt(v_wave)
    sb = math.sqrt(v_block)
    si = math.sqrt(v_indiv)

    wave_eps: Dict[str, float] = {}
    block_eps: Dict[str, float] = {}
    null_labels: Dict[str, int] = {}
    trace_sample: List[Dict[str, Any]] = []

    p_vals: List[float] = []
    y_vals: List[int] = []
    resids_by_wave: Dict[str, List[float]] = {}
    max_run = 0
    cur_run = 0

    for idx, r in enumerate(rows):
        eid = r["event_id"]
        wid = r["wave_id"]
        bid = r["sync_block_id"]
        p_i = float(baseline_probs[eid])
        if not (0.0 <= p_i <= 1.0):
            raise SchemaViolationError("INVALID_BASELINE_PROB", f"p_i={p_i} out of [0,1] for {eid}")
        if wid not in wave_eps:
            wave_eps[wid] = rng.gauss(0.0, 1.0)
        if bid not in block_eps:
            block_eps[bid] = rng.gauss(0.0, 1.0)
        e_indiv = rng.gauss(0.0, 1.0)
        z_i = sw * wave_eps[wid] + sb * block_eps[bid] + si * e_indiv
        u_i = _normal_cdf(z_i)
        y_star = 1 if u_i < p_i else 0

        null_labels[eid] = y_star
        p_vals.append(p_i)
        y_vals.append(y_star)
        resids_by_wave.setdefault(wid, []).append(float(y_star) - p_i)
        if y_star == 1:
            cur_run += 1
            if cur_run > max_run:
                max_run = cur_run
        else:
            cur_run = 0
        if idx < 40:
            trace_sample.append(
                {
                    "event_id": eid,
                    "wave_id": wid,
                    "sync_block_id": bid,
                    "p_base": p_i,
                    "z_latent": z_i,
                    "y_star": y_star,
                }
            )

    # Diagnostic empirical within-wave residual correlation
    pair_prods: List[float] = []
    all_res = [float(y) - p for y, p in zip(y_vals, p_vals)]
    var_res = math.fsum(v * v for v in all_res) / max(len(all_res), 1)
    for rlist in resids_by_wave.values():
        m = len(rlist)
        if m >= 2:
            for a in range(m):
                for b in range(a + 1, m):
                    pair_prods.append(rlist[a] * rlist[b])
    emp_wave_icc = (math.fsum(pair_prods) / len(pair_prods) / var_res) if (pair_prods and var_res > 1e-12) else 0.0

    mean_p = math.fsum(p_vals) / max(len(p_vals), 1)
    mean_y = math.fsum(y_vals) / max(len(y_vals), 1)
    return {
        "control_type": "v3B",
        "status": "OK",
        "seed": seed,
        "variance_shares": {"v_wave": v_wave, "v_block": v_block, "v_indiv": v_indiv},
        "n_rows": len(rows),
        "n_waves": len(wave_eps),
        "n_sync_blocks": len(block_eps),
        "mean_baseline_p": mean_p,
        "mean_y_star": mean_y,
        "base_rate_abs_diff": abs(mean_y - mean_p),
        "empirical_wave_residual_icc": emp_wave_icc,
        "max_positive_run_length": max_run,
        "null_labels": null_labels,
        "trace_sample": trace_sample,
        "null_labels_hash": canonical_hash(null_labels),
    }


def _select_c_inner_cv(
    train_rows: Sequence[ModelRow],
    x_train: Sequence[Sequence[float]],
    y_train: Sequence[int],
    w_train: Sequence[float],
    feature_names: Sequence[str],
    c_grid: Sequence[float],
    contract_name: str,
    outer_fold_name: str,
) -> Tuple[float, Dict[str, float]]:
    """Select regularization C strictly on expanding inner folds by wave-weighted Brier (smaller C wins ties)."""
    years = sorted({r.year for r in train_rows})
    # Inner validation years: from 3rd training year onward (e.g., 2018..v-1)
    inner_val_years = years[2:] if len(years) >= 3 else years[-1:]
    scores_by_c: Dict[str, float] = {}
    best_c = sorted(c_grid)[0]
    best_brier = float("inf")

    for c_val in sorted(c_grid):
        fold_briers: List[float] = []
        for iv_yr in inner_val_years:
            tr_idx = [i for i, r in enumerate(train_rows) if r.year < iv_yr]
            va_idx = [i for i, r in enumerate(train_rows) if r.year == iv_yr]
            if not tr_idx or not va_idx:
                continue
            y_tr = [y_train[i] for i in tr_idx]
            if len(set(y_tr)) < 2:
                continue
            model = fit_weighted_l2_logistic(
                x_rows=[x_train[i] for i in tr_idx],
                y=y_tr,
                sample_weights=[w_train[i] for i in tr_idx],
                c_reg=c_val,
                feature_names=feature_names,
                fit_fold=f"{outer_fold_name}_INNER_{iv_yr}",
                contract_name=contract_name,
            )
            preds = model.predict_proba([x_train[i] for i in va_idx])
            fold_briers.append(
                weighted_brier([y_train[i] for i in va_idx], preds, [w_train[i] for i in va_idx])
            )
        mean_brier = (math.fsum(fold_briers) / len(fold_briers)) if fold_briers else 0.25
        scores_by_c[str(c_val)] = mean_brier
        # Strictly smaller C wins ties (only replace if strictly better by > 1e-12)
        if mean_brier < best_brier - 1e-12:
            best_brier = mean_brier
            best_c = c_val
    return best_c, scores_by_c


def run_symmetric_pipeline_once(
    rows: Sequence[ModelRow],
    y_by_event: Dict[str, int],
    cand_col_names: Sequence[str],
    outer_val_years: Sequence[int] = (2020, 2021, 2022, 2023),
    c_grid: Sequence[float] = (0.01, 0.1, 1.0),
    top_k: int = 3,
    contract: str = BASELINE_CONTRACT_R2,
    include_spline_and_tree: bool = False,
    force_bug_frozen_topk: Optional[Sequence[str]] = None,
    force_bug_asymmetric_base_c: Optional[float] = None,
) -> Dict[str, Any]:
    """Run full symmetric per-outer-fold baseline V1 vs V1+TopK candidate pipeline.

    Every fold fits V1 preprocessing strictly on training fold, tunes C symmetrically over c_grid
    for both baseline and candidate, residualizes candidates against V1 via Ridge, re-selects
    Top-K from scratch (tie-break by full column name), and evaluates frozen models on outer fold.
    """
    fold_results: List[Dict[str, Any]] = []
    annual_delta_aucs: List[float] = []
    annual_base_aucs: List[float] = []
    annual_cand_aucs: List[float] = []
    annual_spline_delta_aucs: List[float] = []
    annual_tree_delta_aucs: List[float] = []
    annual_proxy_delta_aucs: List[float] = []
    val_base_probs_oof: Dict[str, float] = {}

    base_grid = [force_bug_asymmetric_base_c] if force_bug_asymmetric_base_c is not None else list(c_grid)
    cand_grid = list(c_grid)

    for val_yr in outer_val_years:
        fold_name = f"OUTER_{val_yr}"
        train_rows = [
            ModelRow(
                event_id=r.event_id,
                year=r.year,
                symbol=r.symbol,
                tf=r.tf,
                wave_id=r.wave_id,
                overlap_group_id=r.overlap_group_id,
                b=r.b,
                q=r.q,
                weight=r.weight,
                cand_features=r.cand_features,
                y=y_by_event[r.event_id],
                fold_role="TRAIN",
            )
            for r in rows
            if r.year < val_yr
        ]
        val_rows = [
            ModelRow(
                event_id=r.event_id,
                year=r.year,
                symbol=r.symbol,
                tf=r.tf,
                wave_id=r.wave_id,
                overlap_group_id=r.overlap_group_id,
                b=r.b,
                q=r.q,
                weight=r.weight,
                cand_features=r.cand_features,
                y=y_by_event[r.event_id],
                fold_role="VAL",
            )
            for r in rows
            if r.year == val_yr
        ]

        y_tr = [int(r.y) for r in train_rows]  # type: ignore[arg-type]
        w_tr = [float(r.weight) for r in train_rows]
        y_va = [int(r.y) for r in val_rows]  # type: ignore[arg-type]
        w_va = [float(r.weight) for r in val_rows]

        # 1. Fit preprocessor strictly on training fold
        prep = VolBaselineTransform(contract=contract, fit_fold=fold_name, outer_val_year=val_yr)
        prep.fit(train_rows, cand_col_names=cand_col_names)

        v1_names, x_v1_tr = prep.transform_v1(train_rows)
        _, x_v1_va = prep.transform_v1(val_rows)

        # 2. Tune baseline V1 C strictly on inner CV
        base_c, base_c_briers = _select_c_inner_cv(
            train_rows, x_v1_tr, y_tr, w_tr, v1_names, base_grid, f"{contract}_V1", fold_name
        )
        m_v1 = fit_weighted_l2_logistic(x_v1_tr, y_tr, w_tr, base_c, v1_names, fold_name, f"{contract}_V1")
        p_v1_tr = m_v1.predict_proba(x_v1_tr)
        p_v1_va = m_v1.predict_proba(x_v1_va)
        for r, pv in zip(val_rows, p_v1_va):
            val_base_probs_oof[r.event_id] = pv

        # 3. Residualize candidate columns against V1 on training fold & re-select Top-K
        _, x_cand_tr_all = prep.transform_candidates(train_rows, cand_col_names)
        _, x_cand_va_all = prep.transform_candidates(val_rows, cand_col_names)

        if force_bug_frozen_topk is not None:
            selected_cols = list(force_bug_frozen_topk)
            selection_recomputed = False
            col_scores = {}
        else:
            y_resid = [float(yi) - pi for yi, pi in zip(y_tr, p_v1_tr)]
            col_scores = {}
            for ci, cname in enumerate(cand_col_names):
                col_vec = [row[ci] for row in x_cand_tr_all]
                icpt, coefs = fit_weighted_ridge_residualizer(x_v1_tr, col_vec, w_tr, alpha=1.0)
                c_res = apply_ridge_residual(x_v1_tr, col_vec, icpt, coefs)
                col_scores[cname] = abs(weighted_corr(c_res, y_resid, w_tr))
            # Deterministic tie-break by full column name ascending
            ranked = sorted(cand_col_names, key=lambda cn: (-col_scores[cn], cn))
            selected_cols = ranked[: min(top_k, len(ranked))]
            selection_recomputed = True

        sel_indices = [list(cand_col_names).index(c) for c in selected_cols]
        cand_names = v1_names + selected_cols
        x_full_tr = [b_row + [c_row[i] for i in sel_indices] for b_row, c_row in zip(x_v1_tr, x_cand_tr_all)]
        x_full_va = [b_row + [c_row[i] for i in sel_indices] for b_row, c_row in zip(x_v1_va, x_cand_va_all)]

        # 4. Tune candidate model C with SAME c_grid budget
        cand_c, cand_c_briers = _select_c_inner_cv(
            train_rows, x_full_tr, y_tr, w_tr, cand_names, cand_grid, f"{contract}_V1_PLUS_X", fold_name
        )
        m_full = fit_weighted_l2_logistic(x_full_tr, y_tr, w_tr, cand_c, cand_names, fold_name, f"{contract}_V1_PLUS_X")
        p_full_va = m_full.predict_proba(x_full_va)

        auc_base = weighted_auc(y_va, p_v1_va, w_va) or 0.5
        auc_cand = weighted_auc(y_va, p_full_va, w_va) or 0.5
        delta_auc = auc_cand - auc_base
        brier_base = weighted_brier(y_va, p_v1_va, w_va)
        brier_cand = weighted_brier(y_va, p_full_va, w_va)

        annual_base_aucs.append(auc_base)
        annual_cand_aucs.append(auc_cand)
        annual_delta_aucs.append(delta_auc)

        extra_controls: Dict[str, Any] = {}
        if include_spline_and_tree:
            # P1-05: V1_spline, V_vol_tree, and TF x threshold proxy negative control
            sp_names, x_sp_tr = prep.transform_v1_spline(train_rows)
            _, x_sp_va = prep.transform_v1_spline(val_rows)
            sp_c, _ = _select_c_inner_cv(train_rows, x_sp_tr, y_tr, w_tr, sp_names, cand_grid, "V1_SPLINE", fold_name)
            m_sp = fit_weighted_l2_logistic(x_sp_tr, y_tr, w_tr, sp_c, sp_names, fold_name, "V1_SPLINE")
            p_sp_va = m_sp.predict_proba(x_sp_va)

            x_sp_cand_tr = [b_row + [c_row[i] for i in sel_indices] for b_row, c_row in zip(x_sp_tr, x_cand_tr_all)]
            x_sp_cand_va = [b_row + [c_row[i] for i in sel_indices] for b_row, c_row in zip(x_sp_va, x_cand_va_all)]
            sp_cand_c, _ = _select_c_inner_cv(
                train_rows, x_sp_cand_tr, y_tr, w_tr, sp_names + selected_cols, cand_grid, "V1_SPLINE_PLUS_X", fold_name
            )
            m_sp_cand = fit_weighted_l2_logistic(
                x_sp_cand_tr, y_tr, w_tr, sp_cand_c, sp_names + selected_cols, fold_name, "V1_SPLINE_PLUS_X"
            )
            auc_sp = weighted_auc(y_va, p_sp_va, w_va) or 0.5
            auc_sp_cand = weighted_auc(y_va, m_sp_cand.predict_proba(x_sp_cand_va), w_va) or 0.5
            annual_spline_delta_aucs.append(auc_sp_cand - auc_sp)

            # Shallow tree parity check (smoke budget: 12 trees, identical depth=3, min_leaf=20, lr=0.05, l2=10, seed=17)
            tree_cfg = ShallowTreeConfig(max_depth=3, n_estimators=12, min_samples_leaf=20, learning_rate=0.05, l2_reg=10.0, seed=17)
            ShallowTreeControlAdapter.assert_same_budget_parity(tree_cfg, tree_cfg)
            tr_years = [r.year for r in train_rows]
            t_base = ShallowTreeControlAdapter(tree_cfg, "V_VOL_TREE", fold_name).fit(
                x_v1_tr, y_tr, w_tr, v1_names, train_years=tr_years, outer_val_year=val_yr
            )
            t_cand = ShallowTreeControlAdapter(tree_cfg, "V_VOL_TREE_PLUS_X", fold_name).fit(
                x_full_tr, y_tr, w_tr, cand_names, train_years=tr_years, outer_val_year=val_yr
            )
            auc_tb = weighted_auc(y_va, t_base.predict_proba(x_v1_va), w_va) or 0.5
            auc_tc = weighted_auc(y_va, t_cand.predict_proba(x_full_va), w_va) or 0.5
            annual_tree_delta_aucs.append(auc_tc - auc_tb)

            # Proxy neg control (exp(q), q<p20, TF*q, TF*step) added to V1
            px_names, x_px_tr = prep.transform_proxy_neg_controls(train_rows)
            _, x_px_va = prep.transform_proxy_neg_controls(val_rows)
            x_v1px_tr = [b_row + p_row for b_row, p_row in zip(x_v1_tr, x_px_tr)]
            x_v1px_va = [b_row + p_row for b_row, p_row in zip(x_v1_va, x_px_va)]
            m_px = fit_weighted_l2_logistic(x_v1px_tr, y_tr, w_tr, base_c, v1_names + px_names, fold_name, "V1_PLUS_PROXY")
            auc_px = weighted_auc(y_va, m_px.predict_proba(x_v1px_va), w_va) or 0.5
            annual_proxy_delta_aucs.append(auc_px - auc_base)

            extra_controls = {
                "auc_v1_spline": auc_sp,
                "auc_v1_spline_plus_x": auc_sp_cand,
                "delta_auc_spline": auc_sp_cand - auc_sp,
                "auc_vol_tree": auc_tb,
                "auc_vol_tree_plus_x": auc_tc,
                "delta_auc_tree": auc_tc - auc_tb,
                "auc_v1_plus_proxy_neg_ctrl": auc_px,
                "delta_auc_proxy_vs_v1": auc_px - auc_base,
                "proxy_underfit_flag_ge_0p005": (auc_px - auc_base) >= 0.005,
                "tree_base_manifest": t_base.adapter_manifest(),
                "tree_cand_manifest": t_cand.adapter_manifest(),
            }

        fold_results.append(
            {
                "fold": fold_name,
                "val_year": val_yr,
                "fit_train_years": sorted({r.year for r in train_rows}),
                "n_train": len(train_rows),
                "n_val": len(val_rows),
                "base_c_grid": base_grid,
                "cand_c_grid": cand_grid,
                "base_selected_c": base_c,
                "cand_selected_c": cand_c,
                "base_inner_briers": base_c_briers,
                "cand_inner_briers": cand_c_briers,
                "selection_recomputed": selection_recomputed,
                "selected_cols": selected_cols,
                "col_abs_resid_corrs": col_scores,
                "prep_manifest_hash": prep.frozen_manifest()["manifest_hash"],
                "auc_v1": auc_base,
                "auc_v1_plus_x": auc_cand,
                "delta_auc": delta_auc,
                "brier_v1": brier_base,
                "brier_v1_plus_x": brier_cand,
                "extra_controls": extra_controls,
            }
        )

    mean_delta = math.fsum(annual_delta_aucs) / max(len(annual_delta_aucs), 1)
    mean_base = math.fsum(annual_base_aucs) / max(len(annual_base_aucs), 1)
    mean_cand = math.fsum(annual_cand_aucs) / max(len(annual_cand_aucs), 1)

    return {
        "input_y_hash": canonical_hash({k: int(v) for k, v in sorted(y_by_event.items())}),
        "mean_auc_v1": mean_base,
        "mean_auc_v1_plus_x": mean_cand,
        "mean_delta_auc": mean_delta,
        "mean_delta_auc_spline": (math.fsum(annual_spline_delta_aucs) / len(annual_spline_delta_aucs)) if annual_spline_delta_aucs else None,
        "mean_delta_auc_tree": (math.fsum(annual_tree_delta_aucs) / len(annual_tree_delta_aucs)) if annual_tree_delta_aucs else None,
        "mean_delta_auc_proxy_vs_v1": (math.fsum(annual_proxy_delta_aucs) / len(annual_proxy_delta_aucs)) if annual_proxy_delta_aucs else None,
        "folds": fold_results,
        "val_base_probs_oof": val_base_probs_oof,
    }


def audit_pipeline_symmetry(run_output: Dict[str, Any]) -> Dict[str, Any]:
    """Audit pipeline execution trace for frozen Top-K, asymmetric C grid, or val leakage in fit."""
    errors: List[Dict[str, Any]] = []
    for f in run_output["folds"]:
        if not f.get("selection_recomputed", False):
            errors.append({"code": "FROZEN_TOPK_CHEAT", "fold": f["fold"]})
        if f.get("base_c_grid") != f.get("cand_c_grid"):
            errors.append(
                {
                    "code": "ASYMMETRIC_C_BUDGET",
                    "fold": f["fold"],
                    "base_c_grid": f.get("base_c_grid"),
                    "cand_c_grid": f.get("cand_c_grid"),
                }
            )
        if len(f.get("base_c_grid", [])) < 2:
            errors.append({"code": "INSUFFICIENT_C_GRID", "fold": f["fold"]})
        val_yr = int(f["val_year"])
        for ty in f.get("fit_train_years", []):
            if int(ty) >= val_yr:
                errors.append({"code": "VALIDATION_LEAKAGE_IN_FIT", "fold": f["fold"], "leaked_year": ty})
    return {"passed": len(errors) == 0, "error_count": len(errors), "errors": errors}
