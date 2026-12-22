"""Pure-stdlib exact Wilson 95% bounds, exact binomial tail probabilities,
and bottom-up V2 environment Wilson/bias verdict evaluation.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

from .constants import FORMAL_ENV_SPECS

WILSON_Z = 1.959963984540054
FORMAL_N = 2000
FWER_PASS_MAX = 126
FWER_HOLD_MAX = 152
COVERAGE_PASS_MIN = 1874
COVERAGE_HOLD_MIN = 1848
POWER_PASS_MIN = 1636
POWER_HOLD_MIN = 1565
ZERO_ARM_MAX_ABS_BIAS = 0.003
EFF_MAX_UPPER_BIAS = 0.003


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


def binomial_pmf_log(k: int, n: int, p: float) -> float:
    if p <= 0.0:
        return 0.0 if k == 0 else -math.inf
    if p >= 1.0:
        return 0.0 if k == n else -math.inf
    return (
        math.lgamma(n + 1)
        - math.lgamma(k + 1)
        - math.lgamma(n - k + 1)
        + k * math.log(p)
        + (n - k) * math.log(1.0 - p)
    )


def binomial_tail_ge(k_min: int, n: int, p: float) -> float:
    """Exact Pr(Binomial(n, p) >= k_min) using log-sum-exp via stdlib math.lgamma."""
    if k_min <= 0:
        return 1.0
    if k_min > n:
        return 0.0
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    logs = [binomial_pmf_log(k, n, p) for k in range(k_min, n + 1)]
    m = max(logs)
    if not math.isfinite(m):
        return 0.0
    total = sum(math.exp(x - m) for x in logs) * math.exp(m)
    return min(1.0, max(0.0, total))


def normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def normal_approx_power_one_sided(delta: float, se: float, alpha: float = 0.025) -> float:
    """Normal approximation Pr(Z > z_{1-alpha} - delta/se) for non-voting planning diagnostics."""
    if se <= 0.0:
        return 1.0 if delta > 0.0 else 0.0
    # Standard normal quantiles for alpha in {0.025, 0.05}
    z_crit = 1.959963984540054 if abs(alpha - 0.025) < 1e-9 else 1.6448536269514722
    return 1.0 - normal_cdf(z_crit - delta / se)


def normal_approx_mde_80(se: float, z_alpha: float = 1.959963984540054, z_power: float = 0.8416212335729143) -> float:
    return (z_alpha + z_power) * se


def judge_fwer_count(k: int, n: int = FORMAL_N) -> str:
    if n != FORMAL_N:
        return "FAIL"
    if k <= FWER_PASS_MAX:
        return "PASS"
    if k <= FWER_HOLD_MAX:
        return "HOLD"
    return "FAIL"


def judge_coverage_count(k: int, n: int = FORMAL_N) -> str:
    if n != FORMAL_N:
        return "FAIL"
    if k >= COVERAGE_PASS_MIN:
        return "PASS"
    if k >= COVERAGE_HOLD_MIN:
        return "HOLD"
    return "FAIL"


def judge_power_count(k: int, n: int = FORMAL_N) -> str:
    if n != FORMAL_N:
        return "FAIL"
    if k >= POWER_PASS_MIN:
        return "PASS"
    if k >= POWER_HOLD_MIN:
        return "HOLD"
    return "FAIL"


def combine_verdicts(verdicts: Sequence[str]) -> str:
    if not verdicts:
        return "FAIL"
    if any(v == "FAIL" for v in verdicts):
        return "FAIL"
    if any(v == "HOLD" for v in verdicts):
        return "HOLD"
    if all(v == "PASS" for v in verdicts):
        return "PASS"
    return "FAIL"


def evaluate_v2_scheme_slot(env_id: str, m: Dict[str, Any]) -> Dict[str, Any]:
    """Zero-shared-code bottom-up recomputation of V2 Wilson/bias verdict from raw counts."""
    spec = FORMAL_ENV_SPECS[env_id]
    n = int(m["n_replicates"])
    sub: List[str] = []
    reasons: List[str] = []

    if n != FORMAL_N:
        sub.append("FAIL")
        reasons.append(f"BAD_N:{n}")

    fm = spec["fwer_mode"]
    fwer_v = "NA"
    if fm == "FAMILY":
        k_fp = int(m["family_nominal_reject_count"])
        k_g1 = int(m.get("family_full_g1_promote_count", 0))
        fwer_v = combine_verdicts([judge_fwer_count(k_fp, n), judge_fwer_count(k_g1, n)])
        sub.append(fwer_v)
        if fwer_v != "PASS":
            reasons.append(f"FWER_FAMILY:nom={k_fp},g1={k_g1}/{n}={fwer_v}")
    elif fm == "SLOT1_ONLY":
        k_fp = int(m["slot1_nominal_reject_count"])
        k_g1 = int(m.get("slot1_full_g1_promote_count", 0))
        fwer_v = combine_verdicts([judge_fwer_count(k_fp, n), judge_fwer_count(k_g1, n)])
        sub.append(fwer_v)
        if fwer_v != "PASS":
            reasons.append(f"FWER_SLOT1:nom={k_fp},g1={k_g1}/{n}={fwer_v}")
    elif fm == "SLOT2_ONLY":
        k_fp = int(m["slot2_nominal_reject_count"])
        k_g1 = int(m.get("slot2_full_g1_promote_count", 0))
        fwer_v = combine_verdicts([judge_fwer_count(k_fp, n), judge_fwer_count(k_g1, n)])
        sub.append(fwer_v)
        if fwer_v != "PASS":
            reasons.append(f"FWER_SLOT2:nom={k_fp},g1={k_g1}/{n}={fwer_v}")

    cov_v = "NA"
    if spec["check_coverage"]:
        c4 = [int(x) for x in m["cond_coverage_counts_4arm"]]
        k_cov = min(c4)
        if int(m["cond_coverage_min_arm_count"]) != k_cov:
            sub.append("FAIL")
            reasons.append("COND_COVERAGE_MIN_MISMATCH")
        cov_v = judge_coverage_count(k_cov, n)
        sub.append(cov_v)
        if cov_v != "PASS":
            reasons.append(f"COND_COVERAGE:{k_cov}/{n}={cov_v}")

    pm = spec["power_mode"]
    pow_v = "NA"
    if pm == "NOMINAL_BOTH":
        s1, s2 = int(m["slot1_nominal_reject_count"]), int(m["slot2_nominal_reject_count"])
        pow_v = combine_verdicts([judge_power_count(s1, n), judge_power_count(s2, n)])
        sub.append(pow_v)
        if pow_v != "PASS":
            reasons.append(f"POWER_NOMINAL_BOTH:s1={s1},s2={s2}")
    elif pm == "FULL_G1_BOTH":
        s1, s2 = int(m["slot1_full_g1_promote_count"]), int(m["slot2_full_g1_promote_count"])
        pow_v = combine_verdicts([judge_power_count(s1, n), judge_power_count(s2, n)])
        sub.append(pow_v)
        if pow_v != "PASS":
            reasons.append(f"POWER_FULL_G1_BOTH:s1={s1},s2={s2}")
    elif pm == "ASYM_S1_FULL_S2_NOM":
        s1, s2 = int(m["slot1_full_g1_promote_count"]), int(m["slot2_nominal_reject_count"])
        pow_v = combine_verdicts([judge_power_count(s1, n), judge_power_count(s2, n)])
        sub.append(pow_v)
        if pow_v != "PASS":
            reasons.append(f"POWER_ASYM_S1:s1_g1={s1},s2_nom={s2}")
    elif pm == "ASYM_S1_NOM_S2_FULL":
        s1, s2 = int(m["slot1_nominal_reject_count"]), int(m["slot2_full_g1_promote_count"])
        pow_v = combine_verdicts([judge_power_count(s1, n), judge_power_count(s2, n)])
        sub.append(pow_v)
        if pow_v != "PASS":
            reasons.append(f"POWER_ASYM_S2:s1_nom={s1},s2_g1={s2}")

    bm = spec["bias_mode"]
    bias_v = "NA"
    if bm != "NONE":
        b = m["bias_stats"]
        ok = True
        if bm == "DOUBLE_ZERO":
            for ak in ("s1_X", "s1_Y", "s2_X", "s2_Y"):
                if abs(float(b[ak]["mean"])) > ZERO_ARM_MAX_ABS_BIAS or abs(float(b[ak]["median"])) > ZERO_ARM_MAX_ABS_BIAS:
                    ok = False
                    reasons.append(f"ZERO_BIAS_FAIL:{ak}")
            for ek in ("s1_eff", "s2_eff"):
                if float(b[ek]["mean"]) > EFF_MAX_UPPER_BIAS or float(b[ek]["median"]) > EFF_MAX_UPPER_BIAS:
                    ok = False
                    reasons.append(f"EFF_UPPER_BIAS_FAIL:{ek}")
        elif bm == "Y_ZERO_ONLY":
            for ak in ("s1_Y", "s2_Y"):
                if abs(float(b[ak]["mean"])) > ZERO_ARM_MAX_ABS_BIAS or abs(float(b[ak]["median"])) > ZERO_ARM_MAX_ABS_BIAS:
                    ok = False
                    reasons.append(f"Y_ZERO_BIAS_FAIL:{ak}")
        elif bm == "X_ZERO_ONLY":
            for ak in ("s1_X", "s2_X"):
                if abs(float(b[ak]["mean"])) > ZERO_ARM_MAX_ABS_BIAS or abs(float(b[ak]["median"])) > ZERO_ARM_MAX_ABS_BIAS:
                    ok = False
                    reasons.append(f"X_ZERO_BIAS_FAIL:{ak}")
        elif bm == "SLOT1_Y_ZERO":
            if abs(float(b["s1_Y"]["mean"])) > ZERO_ARM_MAX_ABS_BIAS or abs(float(b["s1_Y"]["median"])) > ZERO_ARM_MAX_ABS_BIAS:
                ok = False
                reasons.append("SLOT1_Y_ZERO_BIAS_FAIL")
        elif bm == "SLOT2_Y_ZERO":
            if abs(float(b["s2_Y"]["mean"])) > ZERO_ARM_MAX_ABS_BIAS or abs(float(b["s2_Y"]["median"])) > ZERO_ARM_MAX_ABS_BIAS:
                ok = False
                reasons.append("SLOT2_Y_ZERO_BIAS_FAIL")
        bias_v = "PASS" if ok else "FAIL"
        sub.append(bias_v)

    return {
        "env_id": env_id,
        "fwer_verdict": fwer_v,
        "coverage_verdict": cov_v,
        "power_verdict": pow_v,
        "bias_verdict": bias_v,
        "env_verdict": combine_verdicts(sub),
        "failure_reasons": reasons,
    }
