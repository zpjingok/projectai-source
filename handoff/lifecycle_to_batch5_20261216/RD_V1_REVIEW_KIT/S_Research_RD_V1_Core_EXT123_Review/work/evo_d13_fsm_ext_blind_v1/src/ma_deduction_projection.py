"""CORE.MA_DEDUCTION_PROJECTION@v1 — Known rollout prices, deduction thresholds, flat-price projection, and R28 pair operators.

Pure Python 3.9+ standard library only.
- Equal treatment across all 11 periods in P = {3,5,10,20,35,50,60,120,168,300,600}; zero hardcoded MA roles.
- Distinguishes O_raw_{a,b} = s*Delta(MA_a - MA_b)/ATR60 from O_CORE_{a,b} = a * O_raw_{a,b}.
- Gaussian reference Phi(-D_{p,k}/sqrt(k)) is DERIVED_ON_DEMAND only (never materialized into Parquet).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    AUTHORIZED_ADJACENT_PAIRS_10,
    DEDUCTION_HORIZONS_3,
    MA_PERIODS_11,
)

_PERIOD_SET = frozenset(MA_PERIODS_11)


def _validate_period(p: int) -> int:
    pi = int(p)
    if pi not in _PERIOD_SET:
        raise ValueError(f"ILLEGAL_MA_PERIOD:{p}")
    return pi


def _validate_pair(a: int, b: int) -> Tuple[int, int]:
    ai, bi = _validate_period(a), _validate_period(b)
    if ai >= bi:
        raise ValueError(f"ILLEGAL_MA_PAIR_ORDER:({ai},{bi})")
    return ai, bi


def _validate_direction(direction: int) -> int:
    d = int(direction)
    if d not in (1, -1):
        raise ValueError(f"INVALID_DIRECTION:{direction}")
    return d


# ---------------------------------------------------------------------------
# R28 Arbitrary Legal MA Pair Operators (gap_atr, opening_raw_atr, opening_period_scaled_atr)
# ---------------------------------------------------------------------------

def gap_atr(
    closes_int: Sequence[int],
    a: int,
    b: int,
    direction: int,
    atr60_scaled: Optional[float],
) -> Optional[float]:
    """G_{a,b}(t) = s*(MA_a(t) - MA_b(t)) / A_t for any legal pair a < b in P."""
    ai, bi = _validate_pair(a, b)
    s = _validate_direction(direction)
    st = len(closes_int)
    if st < bi or atr60_scaled is None or not math.isfinite(atr60_scaled) or atr60_scaled <= 0.0:
        return None
    sa = sum(closes_int[st - ai : st])
    sb = sum(closes_int[st - bi : st])
    g_int = s * (bi * sa - ai * sb)
    return float(g_int) / (float(ai * bi) * float(atr60_scaled))


def opening_raw_atr(
    closes_int: Sequence[int],
    a: int,
    b: int,
    direction: int,
    atr60_scaled: Optional[float],
) -> Optional[float]:
    """O^{raw}_{a,b}(t) = s * Delta(MA_a(t) - MA_b(t)) / A_t (new EXT general operator)."""
    ai, bi = _validate_pair(a, b)
    s = _validate_direction(direction)
    st = len(closes_int)
    if st < bi + 1 or atr60_scaled is None or not math.isfinite(atr60_scaled) or atr60_scaled <= 0.0:
        return None
    cur_sa = sum(closes_int[st - ai : st])
    prev_sa = sum(closes_int[st - 1 - ai : st - 1])
    cur_sb = sum(closes_int[st - bi : st])
    prev_sb = sum(closes_int[st - 1 - bi : st - 1])
    dg_int = s * (bi * (cur_sa - prev_sa) - ai * (cur_sb - prev_sb))
    return float(dg_int) / (float(ai * bi) * float(atr60_scaled))


def opening_period_scaled_atr(
    closes_int: Sequence[int],
    a: int,
    b: int,
    direction: int,
    atr60_scaled: Optional[float],
) -> Optional[float]:
    """O^{CORE}_{a,b}(t) = a * O^{raw}_{a,b}(t) = s * a * Delta(MA_a - MA_b) / A_t (CORE_V1 scale)."""
    ai, bi = _validate_pair(a, b)
    s = _validate_direction(direction)
    st = len(closes_int)
    if st < bi + 1 or atr60_scaled is None or not math.isfinite(atr60_scaled) or atr60_scaled <= 0.0:
        return None
    cur_sa = sum(closes_int[st - ai : st])
    prev_sa = sum(closes_int[st - 1 - ai : st - 1])
    cur_sb = sum(closes_int[st - bi : st])
    prev_sb = sum(closes_int[st - 1 - bi : st - 1])
    dg_int = s * (bi * (cur_sa - prev_sa) - ai * (cur_sb - prev_sb))
    return float(dg_int) / (float(bi) * float(atr60_scaled))


# ---------------------------------------------------------------------------
# §6 Deduction & Flat-Price Mechanical Projection Operators
# ---------------------------------------------------------------------------

def classify_projected_cross(g0_int: Optional[int], gk_int: Optional[int]) -> str:
    """Exact 9-state + UNKNOWN classification preserving original side, projected side, and exact zero."""
    if g0_int is None or gk_int is None:
        return "UNKNOWN"
    s0 = 1 if g0_int > 0 else (-1 if g0_int < 0 else 0)
    sk = 1 if gk_int > 0 else (-1 if gk_int < 0 else 0)
    table = {
        (1, 1): "ORDERED_STAY_ORDERED",
        (1, 0): "ORDERED_TO_TOUCH",
        (1, -1): "ORDERED_CROSS_INVERTED",
        (-1, -1): "INVERTED_STAY_INVERTED",
        (-1, 0): "INVERTED_TO_TOUCH",
        (-1, 1): "INVERTED_CROSS_ORDERED",
        (0, 1): "TOUCH_TO_ORDERED",
        (0, -1): "TOUCH_TO_INVERTED",
        (0, 0): "TOUCH_STAY_TOUCH",
    }
    return table[(s0, sk)]


def deduction_projection(
    closes_int: Sequence[int],
    period: int,
    horizon: int,
    direction: int,
    atr60_scaled: Optional[float],
    *,
    atr_status: str = "OK",
) -> Dict[str, Any]:
    """Parameterized deduction threshold D_{p,k} and flat-price mechanical projection MA_hat_{p,t+k}.

    Uses ONLY causal prices <= t (zero future prices).
    """
    p = _validate_period(period)
    k = int(horizon)
    if k < 1:
        raise ValueError(f"INVALID_HORIZON:{horizon}")
    s = _validate_direction(direction)
    st = len(closes_int)

    if st < p:
        return {
            "period": p,
            "horizon": k,
            "deduct_threshold_atr60": None,
            "deduct_diff_int_num": None,
            "status": "UNKNOWN_K_GT_P" if k > p else "UNKNOWN_INSUFFICIENT_WARMUP",
            "projected_ma_sum_int": None,
        }

    ci = int(closes_int[-1])
    sum_p = sum(closes_int[st - p : st])
    h = min(k, p)
    sum_rollout_h = sum(closes_int[st - p : st - p + h])
    proj_sum_int = (p * ci) if k >= p else (sum_p + h * ci - sum_rollout_h)

    if k > p:
        return {
            "period": p,
            "horizon": k,
            "deduct_threshold_atr60": None,
            "deduct_diff_int_num": None,
            "status": "UNKNOWN_K_GT_P",
            "projected_ma_sum_int": proj_sum_int,
        }

    diff_num = s * (sum_rollout_h - k * ci)
    if atr_status == "ZERO":
        return {
            "period": p,
            "horizon": k,
            "deduct_threshold_atr60": None,
            "deduct_diff_int_num": diff_num,
            "status": "UNKNOWN_ZERO_ATR_DENOMINATOR",
            "projected_ma_sum_int": proj_sum_int,
        }
    if atr60_scaled is None or not math.isfinite(atr60_scaled) or atr60_scaled <= 0.0:
        return {
            "period": p,
            "horizon": k,
            "deduct_threshold_atr60": None,
            "deduct_diff_int_num": diff_num,
            "status": "UNKNOWN_INSUFFICIENT_WARMUP" if atr_status == "WARMUP" else "UNKNOWN_ZERO_ATR_DENOMINATOR",
            "projected_ma_sum_int": proj_sum_int,
        }

    d_pk = float(diff_num) / (float(k) * float(atr60_scaled))
    status = "VALID_PARTIAL_ROLLOUT" if k < p else "VALID_FULL_REPLACEMENT_BOUNDARY"
    return {
        "period": p,
        "horizon": k,
        "deduct_threshold_atr60": d_pk,
        "deduct_diff_int_num": diff_num,
        "status": status,
        "projected_ma_sum_int": proj_sum_int,
    }


def projected_gap_contraction(
    closes_int: Sequence[int],
    a: int,
    b: int,
    horizon: int,
    direction: int,
    atr60_scaled: Optional[float],
    *,
    atr_status: str = "OK",
) -> Dict[str, Any]:
    """Parameterized flat-price mechanical gap contraction |G_0| - |G_k| for any legal pair a < b."""
    ai, bi = _validate_pair(a, b)
    k = int(horizon)
    if k < 1:
        raise ValueError(f"INVALID_HORIZON:{horizon}")
    s = _validate_direction(direction)
    st = len(closes_int)
    if st < bi:
        return {
            "pair": (ai, bi),
            "horizon": k,
            "contraction_atr60": None,
            "projected_cross_state": "UNKNOWN",
            "g0_int": None,
            "gk_int": None,
        }
    ci = int(closes_int[-1])
    sa0 = sum(closes_int[st - ai : st])
    sb0 = sum(closes_int[st - bi : st])
    ha = min(k, ai)
    hb = min(k, bi)
    sak = (ai * ci) if k >= ai else (sa0 + ha * ci - sum(closes_int[st - ai : st - ai + ha]))
    sbk = (bi * ci) if k >= bi else (sb0 + hb * ci - sum(closes_int[st - bi : st - bi + hb]))
    g0_int = s * (bi * sa0 - ai * sb0)
    gk_int = s * (bi * sak - ai * sbk)
    cross_st = classify_projected_cross(g0_int, gk_int)

    atr_ok = (atr_status == "OK") and atr60_scaled is not None and math.isfinite(atr60_scaled) and atr60_scaled > 0.0
    contraction = (float(abs(g0_int) - abs(gk_int)) / (float(ai * bi) * float(atr60_scaled))) if atr_ok else None
    return {
        "pair": (ai, bi),
        "horizon": k,
        "contraction_atr60": contraction,
        "projected_cross_state": cross_st,
        "g0_int": g0_int,
        "gk_int": gk_int,
    }


def gaussian_deduction_ref(d_pk: Optional[float], horizon: int) -> Optional[float]:
    """DERIVED_ON_DEMAND Gaussian reference coordinate Phi(-D_{p,k}/sqrt(k)).

    RAW_INFORMATION_INCREMENT = 0; DETERMINISTIC_TRANSFORM = TRUE;
    MODEL_COMPLEXITY_INCREMENT = MODEL_DEPENDENT; MARKET_PROBABILITY_CALIBRATED = FALSE.
    """
    if d_pk is None or not math.isfinite(d_pk):
        return None
    k = int(horizon)
    if k < 1:
        raise ValueError(f"INVALID_HORIZON:{horizon}")
    z = -float(d_pk) / math.sqrt(float(k))
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


# ---------------------------------------------------------------------------
# Fast O(1) Streaming Segment Computer for Table 1 Materialization
# ---------------------------------------------------------------------------

def deduction_table_col_specs() -> List[Tuple[str, str]]:
    cols: List[Tuple[str, str]] = [
        ("bar_id", "string"),
        ("symbol", "string"),
        ("symbol_group", "string"),
        ("contract_id", "string"),
        ("segment_id", "string"),
        ("bar_idx_in_segment", "int64"),
        ("close_ts", "int64"),
        ("available_at", "int64"),
        ("decision_at", "int64"),
        ("year", "int32"),
    ]
    for p in MA_PERIODS_11:
        for k in DEDUCTION_HORIZONS_3:
            cols.append((f"deduct_threshold_atr60_ma{p}_k{k}", "float64"))
            cols.append((f"deduct_status_ma{p}_k{k}", "string"))
    for k in DEDUCTION_HORIZONS_3:
        cols.append((f"rollout_directional_share_k{k}", "float64"))
        cols.append((f"rollout_eligible_count_k{k}", "int32"))
        cols.append((f"rollout_directional_count_k{k}", "int32"))
        cols.append((f"rollout_equal_count_k{k}", "int32"))
    for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
        for k in DEDUCTION_HORIZONS_3:
            cols.append((f"projected_absolute_gap_contraction_{a}_{b}_k{k}", "float64"))
            cols.append((f"projected_cross_state_{a}_{b}_k{k}", "string"))
    return cols


def compute_deduction_row_from_prefix(
    *,
    prefix_c: Sequence[int],
    st: int,
    ci: int,
    atr60_scaled: Optional[float],
    atr_status: str,
    direction: int = 1,
) -> Dict[str, Any]:
    """O(1) per-slot deduction & flat-price projection using contiguous close prefix sums (prefix_c[0]=0)."""
    s = _validate_direction(direction)
    atr_ok = (atr_status == "OK") and atr60_scaled is not None and atr60_scaled > 0.0
    row: Dict[str, Any] = {}

    ma_sum_cur: Dict[int, Optional[int]] = {}
    proj_sum: Dict[Tuple[int, int], Optional[int]] = {}
    elig_cnt = {k: 0 for k in DEDUCTION_HORIZONS_3}
    dir_cnt = {k: 0 for k in DEDUCTION_HORIZONS_3}
    eq_cnt = {k: 0 for k in DEDUCTION_HORIZONS_3}

    for p in MA_PERIODS_11:
        if st >= p:
            sp = prefix_c[st] - prefix_c[st - p]
            ma_sum_cur[p] = sp
        else:
            sp = None
            ma_sum_cur[p] = None

        for k in DEDUCTION_HORIZONS_3:
            if k > p:
                row[f"deduct_threshold_atr60_ma{p}_k{k}"] = None
                row[f"deduct_status_ma{p}_k{k}"] = "UNKNOWN_K_GT_P"
                proj_sum[(p, k)] = (p * ci) if sp is not None else None
                continue
            if sp is None:
                row[f"deduct_threshold_atr60_ma{p}_k{k}"] = None
                row[f"deduct_status_ma{p}_k{k}"] = "UNKNOWN_INSUFFICIENT_WARMUP"
                proj_sum[(p, k)] = None
                continue
            # sum of rollout bars C[t-p+1 .. t-p+k] = prefix_c[st - p + k] - prefix_c[st - p]
            sum_out = prefix_c[st - p + k] - prefix_c[st - p]
            proj_sum[(p, k)] = (p * ci) if k == p else (sp + k * ci - sum_out)
            diff_num = s * (sum_out - k * ci)
            if atr_ok:
                assert atr60_scaled is not None
                row[f"deduct_threshold_atr60_ma{p}_k{k}"] = float(diff_num) / (float(k) * float(atr60_scaled))
                row[f"deduct_status_ma{p}_k{k}"] = "VALID_PARTIAL_ROLLOUT" if k < p else "VALID_FULL_REPLACEMENT_BOUNDARY"
                elig_cnt[k] += 1
                if diff_num < 0:
                    dir_cnt[k] += 1
                elif diff_num == 0:
                    eq_cnt[k] += 1
            else:
                row[f"deduct_threshold_atr60_ma{p}_k{k}"] = None
                row[f"deduct_status_ma{p}_k{k}"] = "UNKNOWN_ZERO_ATR_DENOMINATOR" if atr_status == "ZERO" else "UNKNOWN_INSUFFICIENT_WARMUP"

    for k in DEDUCTION_HORIZONS_3:
        ec = elig_cnt[k]
        dc = dir_cnt[k]
        qc = eq_cnt[k]
        row[f"rollout_eligible_count_k{k}"] = ec
        row[f"rollout_directional_count_k{k}"] = dc
        row[f"rollout_equal_count_k{k}"] = qc
        row[f"rollout_directional_share_k{k}"] = (float(dc) / float(ec)) if ec > 0 else None

    for a, b in AUTHORIZED_ADJACENT_PAIRS_10:
        sa0 = ma_sum_cur[a]
        sb0 = ma_sum_cur[b]
        for k in DEDUCTION_HORIZONS_3:
            if sa0 is None or sb0 is None:
                row[f"projected_absolute_gap_contraction_{a}_{b}_k{k}"] = None
                row[f"projected_cross_state_{a}_{b}_k{k}"] = "UNKNOWN"
                continue
            sak = proj_sum[(a, k)]
            sbk = proj_sum[(b, k)]
            assert sak is not None and sbk is not None
            g0_int = s * (b * sa0 - a * sb0)
            gk_int = s * (b * sak - a * sbk)
            row[f"projected_cross_state_{a}_{b}_k{k}"] = classify_projected_cross(g0_int, gk_int)
            if atr_ok:
                assert atr60_scaled is not None
                row[f"projected_absolute_gap_contraction_{a}_{b}_k{k}"] = float(abs(g0_int) - abs(gk_int)) / (float(a * b) * float(atr60_scaled))
            else:
                row[f"projected_absolute_gap_contraction_{a}_{b}_k{k}"] = None

    return row
