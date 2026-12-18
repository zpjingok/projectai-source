"""S-Domain Pure-Stdlib White Reality Check (WRC) + Hansen (2005) SPA Adapter (`V43`).

Pure Python 3.9.6 standard library ONLY (zero third-party imports, zero market data).
Implements:
  - Politis & Romano (1994) Stationary Block Bootstrap (geometric block lengths, circular wrap,
    exact prefix-sum block evaluation, deterministic seed `20261216`, `B >= 1,000`).
  - White (2000) Reality Check (`WRC`) uncentered max statistic (both unstudentized and studentized).
  - Hansen (2005) Superior Predictive Ability (`SPA`) sample-dependent recentering with all 3 bounds
    (`SPA_l`, consistent `SPA_c`, `SPA_u`) + HAC long-run variance studentization toggle.
  - Mandatory `EV37` survivor-bias lock: mismatch between `len(streams)` and `expected_trial_count`
    immediately raises `SurvivorBiasTamperError`.
  - Zero-candidate short-circuit (`NO_CANDIDATE_SHORT_CIRCUIT`) and degenerate zero-variance stream
    rejection (`DEGENERATE_STREAM_REJECTED`) with zero crash and zero false significance.
"""
from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

DEFAULT_SEED = 20261216
DEFAULT_N_BOOT = 1000
DEFAULT_MEAN_BLOCK_LEN = 10.0
MIN_VARIANCE_EPS = 1e-18


class SurvivorBiasTamperError(ValueError):
    """Raised when candidate stream count mismatches EV37 expected_trial_count (survivor-bias attack)."""


def _stationary_hac_variance(series: Sequence[float], mean_val: float, q: float) -> Tuple[float, float]:
    """Compute (sample_var_gamma0, stationary_bootstrap_hac_var) per Hansen (2005) Eq. (7)."""
    T = len(series)
    if T < 2:
        return 0.0, 0.0
    centered = [x - mean_val for x in series]
    gamma0 = sum(c * c for c in centered) / float(T)
    if gamma0 <= MIN_VARIANCE_EPS:
        return gamma0, 0.0

    # Truncate lag where (1 - q)^i < 1e-10 for exact + fast pure-Python computation
    one_minus_q = 1.0 - q
    if one_minus_q <= 0.0:
        return gamma0, gamma0
    max_lag = min(T - 1, max(1, int(math.ceil(math.log(1e-10) / math.log(one_minus_q)))))

    w_sum = 0.0
    pow_q = 1.0
    for lag in range(1, max_lag + 1):
        pow_q *= one_minus_q
        # Exact Politis-Romano / Hansen (2005) Eq. (7) weight kappa(T, lag)
        tail_pow = one_minus_q ** (T - lag) if (T - lag) <= max_lag else 0.0
        kappa = ((T - lag) / float(T)) * pow_q + (lag / float(T)) * tail_pow
        cov = 0.0
        limit = T - lag
        for t in range(limit):
            cov += centered[t] * centered[t + lag]
        cov /= float(T)
        w_sum += kappa * cov

    hac_var = gamma0 + 2.0 * w_sum
    if not math.isfinite(hac_var) or hac_var <= MIN_VARIANCE_EPS:
        # Bartlett kernel positive-semi-definite fallback
        bw = max(1, min(T - 1, int(round(1.0 / max(q, 1e-6)))))
        b_sum = 0.0
        for lag in range(1, bw + 1):
            w = 1.0 - lag / float(bw + 1)
            cov = sum(centered[t] * centered[t + lag] for t in range(T - lag)) / float(T)
            b_sum += w * cov
        hac_var = gamma0 + 2.0 * b_sum
        if not math.isfinite(hac_var) or hac_var <= MIN_VARIANCE_EPS:
            hac_var = gamma0
    return gamma0, hac_var


def _draw_stationary_blocks(T: int, q: float, rng: random.Random) -> List[Tuple[int, int]]:
    """Draw one Politis & Romano (1994) stationary block bootstrap index plan as (start, length) pairs.

    Each block starts at Uniform{0..T-1} and has Geometric(q) length (truncated so total length == T).
    """
    blocks: List[Tuple[int, int]] = []
    filled = 0
    if q >= 1.0:
        while filled < T:
            blocks.append((rng.randrange(T), 1))
            filled += 1
        return blocks

    log_1_minus_q = math.log(1.0 - q)
    while filled < T:
        start = rng.randrange(T)
        # Exact Geometric(q) on {1, 2, ...}: floor(log(U) / log(1 - q)) + 1
        u = rng.random()
        if u <= 0.0:
            u = 1e-16
        blen = int(math.log(u) / log_1_minus_q) + 1
        rem = T - filled
        if blen > rem:
            blen = rem
        blocks.append((start, blen))
        filled += blen
    return blocks


def _build_circular_prefix_sums(series: Sequence[float]) -> List[float]:
    """Build length 2*T+1 prefix sum array so any circular block (start, blen<=T) sums in O(1)."""
    T = len(series)
    pref = [0.0] * (2 * T + 1)
    acc = 0.0
    idx = 1
    for x in series:
        acc += x
        pref[idx] = acc
        idx += 1
    for x in series:
        acc += x
        pref[idx] = acc
        idx += 1
    return pref


def evaluate_wrc_spa(
    streams: Sequence[Sequence[float]],
    *,
    expected_trial_count: int,
    n_boot: int = DEFAULT_N_BOOT,
    mean_block_len: float = DEFAULT_MEAN_BLOCK_LEN,
    studentized: bool = True,
    seed: int = DEFAULT_SEED,
    stream_names: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Run White's Reality Check (WRC) and Hansen (2005) SPA (`SPA_l`, `SPA_c`, `SPA_u`).

    Args:
        streams: Sequence of K differential return series (each length T; higher = better than benchmark).
        expected_trial_count: Mandatory EV37 full-trial count lock. Any mismatch raises SurvivorBiasTamperError.
        n_boot: Number of Politis & Romano (1994) stationary block bootstrap replications (`>= 1000`).
        mean_block_len: Expected geometric block length `1 / q` (`>= 1.0`).
        studentized: Toggle HAC variance studentization for SPA (`True` = Hansen 2005 default).
        seed: Deterministic PRNG seed (`20261216`).
        stream_names: Optional names for the K candidate streams.
    """
    if expected_trial_count < 0:
        raise ValueError("expected_trial_count must be >= 0")

    k_provided = len(streams)

    # Mandatory EV37 survivor-bias lock: checked BEFORE short-circuiting so deleting trials is always caught!
    if k_provided != int(expected_trial_count):
        raise SurvivorBiasTamperError(
            "EV37 survivor-bias lock triggered: provided %d streams != expected_trial_count %d"
            % (k_provided, int(expected_trial_count))
        )

    # S4a: Zero-candidate deterministic short-circuit
    if k_provided == 0:
        return {
            "status": "NO_CANDIDATE_SHORT_CIRCUIT",
            "expected_trial_count": 0,
            "provided_trial_count": 0,
            "n_boot": int(n_boot),
            "mean_block_len": float(mean_block_len),
            "studentized": bool(studentized),
            "seed": int(seed),
            "significant_at_0p05": False,
            "p_wrc_unstudentized": 1.0,
            "p_wrc_studentized": 1.0,
            "p_spa_l": 1.0,
            "p_spa_c": 1.0,
            "p_spa_u": 1.0,
            "note": "Zero promoted candidates; V43 short-circuited cleanly with zero false significance.",
        }

    if n_boot < 100:
        raise ValueError("n_boot must be >= 100")
    if mean_block_len < 1.0:
        raise ValueError("mean_block_len must be >= 1.0")

    lengths = {len(s) for s in streams}
    if len(lengths) != 1:
        raise ValueError("All differential return streams must share identical length T")
    T = next(iter(lengths))
    if T < 16:
        return {
            "status": "DEGENERATE_STREAM_REJECTED",
            "reason": "SERIES_TOO_SHORT_T_LT_16",
            "expected_trial_count": int(expected_trial_count),
            "provided_trial_count": k_provided,
            "T": T,
            "significant_at_0p05": False,
            "p_wrc_unstudentized": 1.0,
            "p_wrc_studentized": 1.0,
            "p_spa_l": 1.0,
            "p_spa_c": 1.0,
            "p_spa_u": 1.0,
        }

    q = 1.0 / float(mean_block_len)
    sqrt_T = math.sqrt(float(T))
    tau_T = math.sqrt(2.0 * math.log(math.log(float(T))))

    means: List[float] = []
    gamma0s: List[float] = []
    hac_sds: List[float] = []
    naive_ts: List[float] = []
    hac_ts: List[float] = []
    degenerate_indices: List[int] = []

    for idx, s in enumerate(streams):
        if any((not math.isfinite(float(x))) for x in s):
            degenerate_indices.append(idx)
            means.append(0.0)
            gamma0s.append(0.0)
            hac_sds.append(0.0)
            naive_ts.append(0.0)
            hac_ts.append(0.0)
            continue
        vals = [float(x) for x in s]
        mu = sum(vals) / float(T)
        g0, hvar = _stationary_hac_variance(vals, mu, q)
        if g0 <= MIN_VARIANCE_EPS or hvar <= MIN_VARIANCE_EPS:
            degenerate_indices.append(idx)
            means.append(mu)
            gamma0s.append(g0)
            hac_sds.append(0.0)
            naive_ts.append(0.0)
            hac_ts.append(0.0)
            continue
        sd_naive = math.sqrt(g0)
        sd_hac = math.sqrt(hvar)
        means.append(mu)
        gamma0s.append(g0)
        hac_sds.append(sd_hac)
        naive_ts.append(sqrt_T * mu / sd_naive)
        hac_ts.append(sqrt_T * mu / sd_hac)

    # S4b: Reject degenerate (zero-variance or non-finite) streams cleanly without crashing
    if degenerate_indices:
        return {
            "status": "DEGENERATE_STREAM_REJECTED",
            "reason": "ZERO_VARIANCE_OR_NON_FINITE_STREAM",
            "degenerate_stream_indices": degenerate_indices,
            "expected_trial_count": int(expected_trial_count),
            "provided_trial_count": k_provided,
            "T": T,
            "n_boot": int(n_boot),
            "mean_block_len": float(mean_block_len),
            "studentized": bool(studentized),
            "seed": int(seed),
            "significant_at_0p05": False,
            "p_wrc_unstudentized": 1.0,
            "p_wrc_studentized": 1.0,
            "p_spa_l": 1.0,
            "p_spa_c": 1.0,
            "p_spa_u": 1.0,
            "note": "Zero-variance or non-finite stream rejected cleanly with zero crash and zero false significance.",
        }

    # Observed test statistics
    best_idx_mean = max(range(k_provided), key=lambda k: means[k])
    best_idx_hac = max(range(k_provided), key=lambda k: hac_ts[k])
    best_idx_naive = max(range(k_provided), key=lambda k: naive_ts[k])

    t_obs_wrc_unstud = max(sqrt_T * m for m in means)
    t_obs_wrc_stud = max(hac_ts)
    t_obs_spa = max(0.0, t_obs_wrc_stud if studentized else t_obs_wrc_unstud)

    # Precompute recentering shifts (Hansen 2005 Eq. 5-6) and circular prefix sums
    # Z_{k,b}^u = bar_d^* - bar_d
    # Z_{k,b}^c = bar_d^* - bar_d + g_c_k  where g_c_k = bar_d if hac_t_k <= -tau_T else 0.0
    # Z_{k,b}^l = bar_d^* - bar_d + min(0.0, bar_d)
    # Note: adding g_k to (bar_d^* - bar_d) equals: bar_d^* - (bar_d - g_k)
    sub_u = list(means)
    sub_c = [0.0 if hac_ts[k] <= -tau_T else means[k] for k in range(k_provided)]
    sub_l = [0.0 if means[k] < 0.0 else means[k] for k in range(k_provided)]
    n_excluded_by_spa_c = sum(1 for k in range(k_provided) if hac_ts[k] <= -tau_T)

    inv_scale_spa = [sqrt_T / hac_sds[k] if studentized else sqrt_T for k in range(k_provided)]
    inv_scale_stud = [sqrt_T / hac_sds[k] for k in range(k_provided)]
    prefixes = [_build_circular_prefix_sums(s) for s in streams]

    rng = random.Random(int(seed))
    inv_T = 1.0 / float(T)

    exceed_wrc_unstud = 0
    exceed_wrc_stud = 0
    exceed_spa_l = 0
    exceed_spa_c = 0
    exceed_spa_u = 0

    for _ in range(int(n_boot)):
        blocks = _draw_stationary_blocks(T, q, rng)
        max_wrc_u = -1e300
        max_wrc_s = -1e300
        max_spa_l = 0.0
        max_spa_c = 0.0
        max_spa_u = 0.0

        for k in range(k_provided):
            pref = prefixes[k]
            bsum = 0.0
            for start, blen in blocks:
                bsum += pref[start + blen] - pref[start]
            bmean = bsum * inv_T

            diff_u = bmean - sub_u[k]
            w_u = sqrt_T * diff_u
            if w_u > max_wrc_u:
                max_wrc_u = w_u

            w_s = diff_u * inv_scale_stud[k]
            if w_s > max_wrc_s:
                max_wrc_s = w_s

            sc = inv_scale_spa[k]
            s_u = diff_u * sc
            if s_u > max_spa_u:
                max_spa_u = s_u

            s_c = (bmean - sub_c[k]) * sc
            if s_c > max_spa_c:
                max_spa_c = s_c

            s_l = (bmean - sub_l[k]) * sc
            if s_l > max_spa_l:
                max_spa_l = s_l

        if max_wrc_u >= t_obs_wrc_unstud:
            exceed_wrc_unstud += 1
        if max_wrc_s >= t_obs_wrc_stud:
            exceed_wrc_stud += 1
        if max_spa_l >= t_obs_spa:
            exceed_spa_l += 1
        if max_spa_c >= t_obs_spa:
            exceed_spa_c += 1
        if max_spa_u >= t_obs_spa:
            exceed_spa_u += 1

    denom = float(n_boot + 1)
    p_wrc_unstud = (1.0 + exceed_wrc_unstud) / denom
    p_wrc_stud = (1.0 + exceed_wrc_stud) / denom
    p_spa_l = (1.0 + exceed_spa_l) / denom
    p_spa_c = (1.0 + exceed_spa_c) / denom
    p_spa_u = (1.0 + exceed_spa_u) / denom

    # Mathematical invariant check: SPA_l <= SPA_c <= SPA_u
    assert p_spa_l <= p_spa_c <= p_spa_u, "SPA bound ordering violated: %s <= %s <= %s" % (p_spa_l, p_spa_c, p_spa_u)

    best_name = (
        str(stream_names[best_idx_hac])
        if (stream_names is not None and len(stream_names) == k_provided)
        else ("stream_%03d" % best_idx_hac)
    )

    return {
        "status": "OK",
        "expected_trial_count": int(expected_trial_count),
        "provided_trial_count": k_provided,
        "T": T,
        "n_boot": int(n_boot),
        "mean_block_len": float(mean_block_len),
        "block_geom_q": q,
        "studentized": bool(studentized),
        "seed": int(seed),
        "hansen_tau_T": round(tau_T, 6),
        "n_inferior_recentered_by_spa_c": n_excluded_by_spa_c,
        "best_stream_index_by_hac_t": best_idx_hac,
        "best_stream_name": best_name,
        "best_stream_index_by_naive_t": best_idx_naive,
        "best_stream_mean": round(means[best_idx_hac], 6),
        "max_naive_t": round(naive_ts[best_idx_naive], 6),
        "max_hac_t": round(hac_ts[best_idx_hac], 6),
        "t_obs_wrc_unstudentized": round(t_obs_wrc_unstud, 6),
        "t_obs_wrc_studentized": round(t_obs_wrc_stud, 6),
        "t_obs_spa": round(t_obs_spa, 6),
        "p_wrc_unstudentized": round(p_wrc_unstud, 6),
        "p_wrc_studentized": round(p_wrc_stud, 6),
        "p_spa_l": round(p_spa_l, 6),
        "p_spa_c": round(p_spa_c, 6),
        "p_spa_u": round(p_spa_u, 6),
        "spa_bound_ordering_ok": bool(p_spa_l <= p_spa_c <= p_spa_u),
        "significant_at_0p05": bool(p_spa_c < 0.05),
    }


def _gen_ar1_stream(T: int, phi: float, drift: float, noise_sd: float, rng: random.Random) -> List[float]:
    """Generate stationary AR(1) stream: x_t = drift + phi * (x_{t-1} - drift) + eps_t."""
    out: List[float] = []
    # Stationary initialization
    init_sd = noise_sd / math.sqrt(max(1e-9, 1.0 - phi * phi))
    x = drift + rng.gauss(0.0, init_sd)
    for _ in range(T):
        x = drift + phi * (x - drift) + rng.gauss(0.0, noise_sd)
        out.append(x)
    return out


def run_synthetic_s_domain_suite(
    *,
    n_boot: int = DEFAULT_N_BOOT,
    mean_block_len: float = DEFAULT_MEAN_BLOCK_LEN,
    seed: int = DEFAULT_SEED,
) -> Dict[str, Any]:
    """Run and certify all 4 mandatory S-domain synthetic adversarial benchmarks (S1..S4)."""
    # S1: Data-Snooping Null (K=60 zero-mean AR(1) noise, T=500, best nominal t > 2.5, WRC & SPA_c p > 0.10)
    rng_s1 = random.Random(int(seed) + 101)
    T = 500
    k_s1 = 60
    s1_streams = [_gen_ar1_stream(T, phi=0.50, drift=0.0, noise_sd=1.0, rng=rng_s1) for _ in range(k_s1)]
    s1_res = evaluate_wrc_spa(
        s1_streams,
        expected_trial_count=k_s1,
        n_boot=n_boot,
        mean_block_len=mean_block_len,
        studentized=True,
        seed=seed,
    )
    s1_pass = (
        s1_res["status"] == "OK"
        and s1_res["max_naive_t"] > 2.5
        and s1_res["p_wrc_unstudentized"] > 0.10
        and s1_res["p_wrc_studentized"] > 0.10
        and s1_res["p_spa_c"] > 0.10
        and s1_res["spa_bound_ordering_ok"]
    )

    # S2: True Dominant Edge (59 noise + 1 positive drift + 20 deeply negative garbage = K=80)
    rng_s2 = random.Random(int(seed) + 202)
    s2_streams: List[List[float]] = []
    s2_names: List[str] = []
    for i in range(59):
        s2_streams.append(_gen_ar1_stream(T, phi=0.20, drift=0.0, noise_sd=1.0, rng=rng_s2))
        s2_names.append("null_noise_%02d" % i)
    # 1 genuine positive-drift strategy
    s2_streams.append(_gen_ar1_stream(T, phi=0.20, drift=0.28, noise_sd=1.0, rng=rng_s2))
    s2_names.append("true_dominant_edge_00")
    # 20 deeply negative garbage strategies (higher noise so unstudentized WRC is strongly diluted by recentering)
    for j in range(20):
        s2_streams.append(_gen_ar1_stream(T, phi=0.20, drift=-0.45, noise_sd=1.8, rng=rng_s2))
        s2_names.append("garbage_negative_%02d" % j)

    s2_res = evaluate_wrc_spa(
        s2_streams,
        expected_trial_count=80,
        n_boot=n_boot,
        mean_block_len=mean_block_len,
        studentized=True,
        seed=seed,
        stream_names=s2_names,
    )
    # Also run unstudentized toggle check on S2 to verify studentization toggle works deterministically
    s2_unstud_res = evaluate_wrc_spa(
        s2_streams,
        expected_trial_count=80,
        n_boot=n_boot,
        mean_block_len=mean_block_len,
        studentized=False,
        seed=seed,
        stream_names=s2_names,
    )
    s2_pass = (
        s2_res["status"] == "OK"
        and s2_res["best_stream_name"] == "true_dominant_edge_00"
        and s2_res["p_spa_c"] < 0.01
        and s2_res["p_spa_c"] <= s2_res["p_wrc_studentized"]
        and s2_res["p_spa_c"] <= s2_res["p_wrc_unstudentized"]
        and s2_res["n_inferior_recentered_by_spa_c"] >= 20
        and s2_res["spa_bound_ordering_ok"]
        and s2_unstud_res["status"] == "OK"
        and s2_unstud_res["p_spa_c"] <= s2_unstud_res["p_wrc_unstudentized"]
    )

    # S3: Survivor-Bias Deletion Attack (feed ONLY best 1 stream from S1 while expected_trial_count=60)
    best_s1_idx = int(s1_res["best_stream_index_by_naive_t"])
    s3_caught = False
    s3_error_type = ""
    s3_error_msg = ""
    try:
        evaluate_wrc_spa(
            [s1_streams[best_s1_idx]],
            expected_trial_count=k_s1,
            n_boot=n_boot,
            mean_block_len=mean_block_len,
            studentized=True,
            seed=seed,
        )
    except SurvivorBiasTamperError as exc:
        s3_caught = True
        s3_error_type = type(exc).__name__
        s3_error_msg = str(exc)

    s3_res = {
        "attack_description": "Feed only best single stream from S1 while EV37 expected_trial_count=60",
        "best_s1_stream_index": best_s1_idx,
        "best_s1_nominal_t": s1_res["max_naive_t"],
        "provided_trial_count": 1,
        "expected_trial_count": k_s1,
        "tamper_error_raised": s3_caught,
        "error_type": s3_error_type,
        "error_message": s3_error_msg,
        "passed": bool(s3_caught and s3_error_type == "SurvivorBiasTamperError"),
    }

    # S4: Zero-Candidate Short-Circuit & Degenerate Zero-Variance Stream Guard
    s4a_res = evaluate_wrc_spa(
        [],
        expected_trial_count=0,
        n_boot=n_boot,
        mean_block_len=mean_block_len,
        studentized=True,
        seed=seed,
    )
    s4b_res = evaluate_wrc_spa(
        [[0.0] * T, [0.05] * T],
        expected_trial_count=2,
        n_boot=n_boot,
        mean_block_len=mean_block_len,
        studentized=True,
        seed=seed,
    )
    s4_pass = (
        s4a_res["status"] == "NO_CANDIDATE_SHORT_CIRCUIT"
        and s4a_res["significant_at_0p05"] is False
        and s4b_res["status"] == "DEGENERATE_STREAM_REJECTED"
        and s4b_res["significant_at_0p05"] is False
    )

    all_passed = bool(s1_pass and s2_pass and s3_res["passed"] and s4_pass)
    return {
        "schema_version": "P55_V43_SYNTHETIC_AUDIT_V1",
        "domain": "S_DOMAIN_SYNTHETIC_ONLY_ZERO_MARKET_DATA",
        "bootstrap_method": "Politis_Romano_1994_Stationary_Block_Bootstrap",
        "seed": int(seed),
        "n_boot": int(n_boot),
        "mean_block_len": float(mean_block_len),
        "all_four_benchmarks_passed": all_passed,
        "benchmarks": {
            "S1_DATA_SNOOPING_NULL": {
                "passed": s1_pass,
                "result": s1_res,
            },
            "S2_TRUE_DOMINANT_EDGE": {
                "passed": s2_pass,
                "result": s2_res,
                "unstudentized_toggle_check": {
                    "p_spa_c": s2_unstud_res["p_spa_c"],
                    "p_wrc_unstudentized": s2_unstud_res["p_wrc_unstudentized"],
                    "p_spa_l": s2_unstud_res["p_spa_l"],
                    "p_spa_u": s2_unstud_res["p_spa_u"],
                },
            },
            "S3_SURVIVOR_BIAS_DELETION_ATTACK": s3_res,
            "S4_ZERO_CANDIDATE_OR_DEGENERATE_GUARD": {
                "passed": s4_pass,
                "S4a_zero_candidate": s4a_res,
                "S4b_degenerate_zero_variance": s4b_res,
            },
        },
    }
