"""Frozen Control-N3_v3 11-environment specification, v3A whole-wave permutation audit, and pool verdict logic.

Pure Python 3.9+ stdlib ONLY. Used by both the local runner and offline verifier (`verify.py`).
"""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Sequence, Tuple

from .binding import (
    ALL_22_SLOTS,
    ENV_ORDER,
    ENV_SPECS,
    FORMAL_LOCK_DIR_RELPATH,
    FORMAL_MANIFEST_ID,
    V3A_MAX_ABS_BIAS,
    V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
)
from .calibration_v2 import AuthorizedFormalRunManifest


def build_frozen_formal_manifest() -> AuthorizedFormalRunManifest:
    """Construct the single frozen 22-slot AuthorizedFormalRunManifest with bound_lock_dir=None (ZERO host path)."""
    return AuthorizedFormalRunManifest.create(
        manifest_id=FORMAL_MANIFEST_ID,
        lock_dir_relpath=FORMAL_LOCK_DIR_RELPATH,
        approved_slots=ALL_22_SLOTS,
        bound_lock_dir=None,
    )


def annual_drift_n4(year: int) -> float:
    """Linear annual intercept drift from -0.5 (2016) to +0.5 (2023) per RC2.1 §4.3."""
    return -0.5 + float(int(year) - 2016) / 7.0


def build_v3a_buckets_and_base_labels(
    event_ids: Sequence[str],
    years: Sequence[int],
    wave_keys: Sequence[str],
) -> Dict[str, Any]:
    """Build exact (year, wave_len) whole-wave buckets and deterministic balanced base labels.

    Guarantees:
    - Each wave stays strictly within its year (asserted zero cross-year waves).
    - Within each (year, wave_len) bucket, waves are sorted canonically by causal_wave_key and
      assigned deterministic balanced alternating 0/1 wave-level base labels.
    - Computes exchangeable_weight_share and singleton_bucket_count.
    """
    wave_to_indices: Dict[str, List[int]] = {}
    wave_years: Dict[str, set[int]] = {}
    for idx, (wk, yr) in enumerate(zip(wave_keys, years)):
        wave_to_indices.setdefault(wk, []).append(idx)
        wave_years.setdefault(wk, set()).add(int(yr))

    for wk, yset in wave_years.items():
        if len(yset) != 1:
            raise ValueError(f"Cross-year wave detected in v3A construction: {wk} spans {sorted(yset)}")

    # Group waves by (year, wave_len)
    buckets: Dict[Tuple[int, int], List[str]] = {}
    for wk in sorted(wave_to_indices.keys()):
        yr = next(iter(wave_years[wk]))
        wlen = len(wave_to_indices[wk])
        buckets.setdefault((yr, wlen), []).append(wk)

    base_y = [0] * len(event_ids)
    total_waves = len(wave_to_indices)
    exchangeable_waves = 0
    singleton_buckets = 0
    bucket_specs: List[Dict[str, Any]] = []

    for bkey in sorted(buckets.keys()):
        yr, wlen = bkey
        wlist = buckets[bkey]
        cnt = len(wlist)
        if cnt <= 1:
            singleton_buckets += 1
        else:
            exchangeable_waves += cnt
        for pos, wk in enumerate(wlist):
            lbl = pos % 2
            for idx in wave_to_indices[wk]:
                base_y[idx] = lbl
        bucket_specs.append(
            {
                "year": yr,
                "wave_len": wlen,
                "n_waves": cnt,
                "exchangeable": cnt >= 2,
                "waves": wlist,
            }
        )

    exch_share = float(exchangeable_waves) / float(total_waves) if total_waves > 0 else 0.0
    return {
        "base_y": base_y,
        "wave_to_indices": wave_to_indices,
        "buckets": bucket_specs,
        "total_waves": total_waves,
        "exchangeable_waves": exchangeable_waves,
        "exchangeable_weight_share": exch_share,
        "singleton_bucket_count": singleton_buckets,
        "bucket_count": len(bucket_specs),
    }


def permute_v3a_once_stdlib(
    v3a_plan: Dict[str, Any],
    seed: int,
) -> Tuple[List[int], Dict[str, Any]]:
    """Exact equal-length whole-wave permutation within each (year, wave_len) bucket (strict zero cross-year donor)."""
    rng = random.Random(int(seed))
    base_y = v3a_plan["base_y"]
    w2idx = v3a_plan["wave_to_indices"]
    y_perm = list(base_y)

    total_waves = 0
    swapped_waves = 0
    cross_year_donors = 0

    for bspec in v3a_plan["buckets"]:
        wlist = bspec["waves"]
        n_w = len(wlist)
        total_waves += n_w
        if n_w <= 1:
            continue
        donor_order = list(range(n_w))
        rng.shuffle(donor_order)
        for tgt_pos, donor_pos in enumerate(donor_order):
            if donor_pos != tgt_pos:
                swapped_waves += 1
            tgt_indices = w2idx[wlist[tgt_pos]]
            donor_indices = w2idx[wlist[donor_pos]]
            if len(tgt_indices) != len(donor_indices):
                raise RuntimeError("v3A equal-length invariant violated")
            for ti, di in zip(tgt_indices, donor_indices):
                y_perm[ti] = base_y[di]

    swap_rate = float(swapped_waves) / float(total_waves) if total_waves > 0 else 0.0
    return y_perm, {
        "total_waves": total_waves,
        "swapped_waves": swapped_waves,
        "swap_rate": swap_rate,
        "cross_year_donor_count": cross_year_donors,
    }


def evaluate_v3a_hard_gate(
    wilson_verdict: str,
    mean_eff: float,
    median_eff: float,
    exchangeable_weight_share: float,
    cross_year_donor_count: int,
    *,
    max_abs_bias: float = V3A_MAX_ABS_BIAS,
    min_exch_share: float = V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
) -> Dict[str, Any]:
    """Evaluate combined v3A gate: Wilson null gate + |mean(eff)|<=0.003 & |median(eff)|<=0.003 + exchangeability >=0.80."""
    exch_ok = (float(exchangeable_weight_share) >= float(min_exch_share)) and (int(cross_year_donor_count) == 0)
    mean_ok = math.isfinite(float(mean_eff)) and (abs(float(mean_eff)) <= float(max_abs_bias))
    median_ok = math.isfinite(float(median_eff)) and (abs(float(median_eff)) <= float(max_abs_bias))
    bias_ok = bool(mean_ok and median_ok)

    if wilson_verdict == "INVALID" or int(cross_year_donor_count) != 0:
        verdict = "INVALID"
        reason = "V3A_INVALID_OR_CROSS_YEAR_DONOR"
    elif wilson_verdict == "FAIL":
        verdict = "FAIL"
        reason = "V3A_WILSON_NULL_FAIL"
    elif not bias_ok:
        verdict = "FAIL"
        reason = "V3A_BIAS_GATE_EXCEEDS_0.003"
    elif not exch_ok:
        verdict = "HOLD"
        reason = "V3A_EXCHANGEABLE_WEIGHT_SHARE_BELOW_0.80"
    elif wilson_verdict == "HOLD":
        verdict = "HOLD"
        reason = "V3A_WILSON_NULL_HOLD"
    else:
        verdict = "PASS"
        reason = "V3A_PASS"

    return {
        "verdict": verdict,
        "reason": reason,
        "wilson_verdict": wilson_verdict,
        "mean_bias_ok": mean_ok,
        "median_bias_ok": median_ok,
        "bias_gate_ok": bias_ok,
        "exchangeability_ok": exch_ok,
        "max_abs_bias_limit": float(max_abs_bias),
        "min_exchangeable_share_limit": float(min_exch_share),
    }


def compute_pool_verdict(env_verdicts: Dict[str, str]) -> Dict[str, Any]:
    """Compute honest pool verdict across all 11 pre-registered environments (FAIL overrides HOLD/DRIFT_HOLD)."""
    missing = [e for e in ENV_ORDER if e not in env_verdicts]
    if missing:
        return {
            "verdict": "INVALID",
            "reason": f"MISSING_ENVIRONMENTS:{','.join(missing)}",
            "n_pass": 0,
            "n_hold": 0,
            "n_drift_hold": 0,
            "n_fail": 0,
            "n_invalid": len(missing),
        }

    vals = [env_verdicts[e] for e in ENV_ORDER]
    n_pass = sum(1 for v in vals if v == "PASS")
    n_fail = sum(1 for v in vals if v == "FAIL")
    n_invalid = sum(1 for v in vals if v == "INVALID")
    n_drift_hold = sum(1 for v in vals if v == "INJECTION_DRIFT_HOLD")
    n_hold = sum(1 for v in vals if v == "HOLD")
    unknown = [v for v in vals if v not in ("PASS", "FAIL", "HOLD", "INJECTION_DRIFT_HOLD", "INVALID")]

    if unknown or n_invalid > 0:
        verdict = "CALIBRATION_INVALID"
        reason = "INVALID_OR_UNKNOWN_ENV_VERDICT"
    elif n_fail > 0:
        verdict = "CALIBRATION_FAIL"
        reason = "AT_LEAST_ONE_ENV_FAILED"
    elif n_drift_hold > 0:
        verdict = "CALIBRATION_INJECTION_DRIFT_HOLD"
        reason = "FORMAL_INJECTION_DRIFT_HOLD"
    elif n_hold > 0:
        verdict = "CALIBRATION_HOLD"
        reason = "AT_LEAST_ONE_ENV_HOLD"
    elif n_pass == len(ENV_ORDER):
        verdict = "CALIBRATION_PASS"
        reason = "ALL_11_ENVS_PASSED"
    else:
        verdict = "CALIBRATION_HOLD"
        reason = "INCOMPLETE_PASS"

    return {
        "verdict": verdict,
        "reason": reason,
        "n_pass": n_pass,
        "n_hold": n_hold,
        "n_drift_hold": n_drift_hold,
        "n_fail": n_fail,
        "n_invalid": n_invalid,
    }


def get_protocol_dgp_summary() -> Dict[str, Any]:
    """Return frozen DGP specification dict suitable for PROTOCOL.json and summary.json."""
    return {
        "environment_order": list(ENV_ORDER),
        "environment_count_per_card": len(ENV_ORDER),
        "total_formal_slots": len(ALL_22_SLOTS),
        "environments": {k: dict(ENV_SPECS[k]) for k in ENV_ORDER},
    }
