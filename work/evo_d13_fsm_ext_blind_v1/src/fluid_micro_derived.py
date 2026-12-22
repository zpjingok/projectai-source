"""CORE.FLUID_MICRO_DERIVED@v1 — All-11-MA price distances, R20 tick granularity, bar geometry, Kendall tau, vol stats, and D-75 session clock metadata.

Pure Python 3.9+ standard library only.
- Equal 11-MA support (zero hardcoded MA roles).
- rolling_dispersion(x, W) is DERIVED_ON_DEMAND only (no extra physical column).
- Session clock metadata fields are strictly CLOCK_METADATA_ONLY (V8_AUDIT_ONLY; banned from prediction).
"""

from __future__ import annotations

import bisect
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import MA_PERIODS_11

_PERIOD_SET = frozenset(MA_PERIODS_11)
_PERIOD_TO_BIT = {p: i for i, p in enumerate(MA_PERIODS_11)}


def _validate_direction(direction: int) -> int:
    d = int(direction)
    if d not in (1, -1):
        raise ValueError(f"INVALID_DIRECTION:{direction}")
    return d


# ---------------------------------------------------------------------------
# §7.1 Price-MA Relative Distances (All 11 MAs equal)
# ---------------------------------------------------------------------------

def price_ma_distance(
    *,
    high_int: int,
    low_int: int,
    close_int: int,
    ma_sum_int: Optional[int],
    period: int,
    direction: int,
    atr60_scaled: Optional[float],
) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """Return (dist_close, dist_extreme, dist_adverse) normalized by ATR60_raw."""
    p = int(period)
    if p not in _PERIOD_SET:
        raise ValueError(f"ILLEGAL_MA_PERIOD:{period}")
    s = _validate_direction(direction)
    if ma_sum_int is None or atr60_scaled is None or not math.isfinite(atr60_scaled) or atr60_scaled <= 0.0:
        return None, None, None
    fav_i = int(high_int) if s == 1 else int(low_int)
    adv_i = int(low_int) if s == 1 else int(high_int)
    denom = float(p) * float(atr60_scaled)
    dc = float(s * (p * int(close_int) - int(ma_sum_int))) / denom
    df = float(s * (p * fav_i - int(ma_sum_int))) / denom
    da = float(s * (p * adv_i - int(ma_sum_int))) / denom
    return dc, df, da


# ---------------------------------------------------------------------------
# §7.3 Bar Geometry & Open Gap
# ---------------------------------------------------------------------------

def bar_geometry_and_gap(
    *,
    open_int: int,
    high_int: int,
    low_int: int,
    close_int: int,
    prev_close_int: Optional[int],
    direction: int,
    atr60_scaled: Optional[float],
) -> Dict[str, Any]:
    """Compute signed gap_open_atr, bar_body_atr, and directed bar ratios (strict UNKNOWN_ZERO_RANGE on H==L)."""
    s = _validate_direction(direction)
    oi, hi, li, ci = int(open_int), int(high_int), int(low_int), int(close_int)
    rng = hi - li
    atr_ok = atr60_scaled is not None and math.isfinite(atr60_scaled) and atr60_scaled > 0.0

    gap_open = (float(s * (oi - int(prev_close_int))) / float(atr60_scaled)) if (atr_ok and prev_close_int is not None) else None
    body_atr = (float(s * (ci - oi)) / float(atr60_scaled)) if atr_ok else None

    if rng <= 0:
        return {
            "gap_open_atr": gap_open,
            "bar_body_atr": body_atr,
            "bar_body_to_range": None,
            "bar_close_pos_clv": None,
            "bar_upper_wick_ratio": None,
            "bar_lower_wick_ratio": None,
            "bar_geometry_status": "UNKNOWN_ZERO_RANGE",
        }

    rf = float(rng)
    body_ratio = float(s * (ci - oi)) / rf
    raw_clv = float(ci - li) / rf
    clv = raw_clv if s == 1 else (1.0 - raw_clv)
    raw_upper = float(hi - max(oi, ci)) / rf
    raw_lower = float(min(oi, ci) - li) / rf
    upper_wick = raw_upper if s == 1 else raw_lower
    lower_wick = raw_lower if s == 1 else raw_upper
    return {
        "gap_open_atr": gap_open,
        "bar_body_atr": body_atr,
        "bar_body_to_range": body_ratio,
        "bar_close_pos_clv": clv,
        "bar_upper_wick_ratio": upper_wick,
        "bar_lower_wick_ratio": lower_wick,
        "bar_geometry_status": "VALID",
    }


# ---------------------------------------------------------------------------
# §7.4 R33 Generalized Kendall tau_a Operator
# ---------------------------------------------------------------------------

def kendall(
    ma_sums_by_period: Dict[int, Optional[int]],
    ma_set: Sequence[int] = MA_PERIODS_11,
    direction: int = 1,
) -> Dict[str, Any]:
    """Exact integer Kendall tau_a over any valid subset S <= P (ties contribute 0; |V| < 2 -> None)."""
    s = _validate_direction(direction)
    ordered_set = sorted(int(p) for p in ma_set)
    for p in ordered_set:
        if p not in _PERIOD_SET:
            raise ValueError(f"ILLEGAL_MA_PERIOD:{p}")

    valid_ps: List[int] = []
    mask = 0
    for p in ordered_set:
        if ma_sums_by_period.get(p) is not None:
            valid_ps.append(p)
            mask |= 1 << _PERIOD_TO_BIT[p]

    m = len(valid_ps)
    pair_cnt = m * (m - 1) // 2
    if m < 2:
        return {
            "tau": None,
            "valid_ma_count": m,
            "valid_ma_mask": mask,
            "valid_pair_count": 0,
            "tied_pair_count": 0,
            "full_set_ready": False,
        }

    score = 0
    tied = 0
    for i in range(m):
        a = valid_ps[i]
        sa = int(ma_sums_by_period[a])  # type: ignore[arg-type]
        for j in range(i + 1, m):
            b = valid_ps[j]
            sb = int(ma_sums_by_period[b])  # type: ignore[arg-type]
            diff = s * (b * sa - a * sb)
            if diff > 0:
                score += 1
            elif diff < 0:
                score -= 1
            else:
                tied += 1

    return {
        "tau": float(score) / float(pair_cnt),
        "valid_ma_count": m,
        "valid_ma_mask": mask,
        "valid_pair_count": pair_cnt,
        "tied_pair_count": tied,
        "full_set_ready": m == len(ordered_set),
    }


# ---------------------------------------------------------------------------
# §7.5 R34 Generalized Volatility Operators (rank, median_ratio, rolling_dispersion)
# ---------------------------------------------------------------------------

def rank(values: Sequence[float], window: int) -> Optional[float]:
    """Causal rolling mid-rank (#(x_j < x_t) + 0.5 * #(x_j == x_t)) / W over full contiguous window."""
    w = int(window)
    if w < 1 or len(values) < w:
        return None
    win = values[-w:]
    cur = win[-1]
    lt = 0
    eq = 0
    for v in win:
        if v < cur:
            lt += 1
        elif v == cur:
            eq += 1
    return (float(lt) + 0.5 * float(eq)) / float(w)


def median_ratio(values: Sequence[float], window: int) -> Optional[float]:
    """Causal rolling ratio x_t / median(x_{t-W+1:t}) over full contiguous window."""
    w = int(window)
    if w < 1 or len(values) < w:
        return None
    sw = sorted(values[-w:])
    mid = w // 2
    med = float(sw[mid]) if (w % 2 == 1) else (0.5 * (float(sw[mid - 1]) + float(sw[mid])))
    if not math.isfinite(med) or med <= 0.0:
        return None
    return float(values[-1]) / med


def rolling_dispersion(values: Sequence[float], window: int) -> Optional[float]:
    """DERIVED_ON_DEMAND population standard deviation over full contiguous window W (not materialized)."""
    w = int(window)
    if w < 1 or len(values) < w:
        return None
    win = [float(v) for v in values[-w:]]
    mu = math.fsum(win) / float(w)
    var = math.fsum((v - mu) * (v - mu) for v in win) / float(w)
    return math.sqrt(max(0.0, var))


class SlidingIntWindowStats:
    """Exact O(W) list-bisect sliding window tracker for integer sum_tr60 mid-rank & median ratio."""

    def __init__(self, window: int) -> None:
        self.window = int(window)
        self.buf: List[int] = []
        self.sorted_vals: List[int] = []

    def reset(self) -> None:
        self.buf.clear()
        self.sorted_vals.clear()

    def push(self, val: int) -> None:
        v = int(val)
        self.buf.append(v)
        bisect.insort(self.sorted_vals, v)
        if len(self.buf) > self.window:
            old = self.buf.pop(0)
            idx = bisect.bisect_left(self.sorted_vals, old)
            del self.sorted_vals[idx]

    def current_rank(self) -> Optional[float]:
        if len(self.buf) < self.window:
            return None
        cur = self.buf[-1]
        lt = bisect.bisect_left(self.sorted_vals, cur)
        le = bisect.bisect_right(self.sorted_vals, cur)
        eq = le - lt
        return (float(lt) + 0.5 * float(eq)) / float(self.window)

    def current_median_ratio(self) -> Optional[float]:
        w = self.window
        if len(self.buf) < w:
            return None
        mid = w // 2
        med2 = (2 * self.sorted_vals[mid]) if (w % 2 == 1) else (self.sorted_vals[mid - 1] + self.sorted_vals[mid])
        if med2 <= 0:
            return None
        return (2.0 * float(self.buf[-1])) / float(med2)


# ---------------------------------------------------------------------------
# §7.7 Session Clock Metadata (D-75 CLOCK_METADATA_ONLY / V8_AUDIT_ONLY)
# ---------------------------------------------------------------------------

def compute_segment_session_metadata(
    segment_rows: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Compute session clock metadata purely from frozen session_kind, session_id, intra_bucket_30m, trading_date."""
    out: List[Dict[str, Any]] = []
    prev_td: Optional[str] = None
    prev_sk: Optional[str] = None
    partial_day = False
    partial_sess = False
    bars_sess = 0
    bars_day = 0

    for idx, r in enumerate(segment_rows):
        td = str(r["trading_date"])
        sk = str(r["session_kind"])
        ib = int(r["intra_bucket_30m"])
        is_night = sk == "NIGHT"

        if idx == 0:
            if ib == 0:
                partial_day = False
                partial_sess = False
                bars_day = 0
                bars_sess = 0
                is_open: Optional[bool] = True
                clock_st = "COMPLETE"
            else:
                partial_day = True
                partial_sess = True
                is_open = None
                clock_st = "PARTIAL_SESSION_START"
        elif td != prev_td:
            partial_day = ib != 0
            partial_sess = ib != 0
            bars_day = 0
            bars_sess = 0
            is_open = None if partial_sess else True
            clock_st = "PARTIAL_SESSION_START" if partial_sess else "COMPLETE"
        elif sk != prev_sk:
            # Contiguous same-session_kind interval changed inside same trading_date -> confirmed session open
            partial_sess = False
            bars_sess = 0
            if not partial_day:
                bars_day += 1
            is_open = True
            clock_st = "COMPLETE"
        else:
            if not partial_sess:
                bars_sess += 1
                is_open = False
                clock_st = "COMPLETE"
            else:
                is_open = None
                clock_st = "PARTIAL_SESSION_START"
            if not partial_day:
                bars_day += 1

        out.append(
            {
                "is_night_session": is_night,
                "bars_since_session_open": None if partial_sess else bars_sess,
                "bars_since_trading_day_open": None if partial_day else bars_day,
                "is_session_open_bar": is_open,
                "session_clock_status": clock_st,
            }
        )
        prev_td = td
        prev_sk = sk
    return out


# ---------------------------------------------------------------------------
# Table 2 Schema Specification
# ---------------------------------------------------------------------------

def fluid_micro_table_col_specs() -> List[Tuple[str, str]]:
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
        cols.append((f"dist_close_ma{p}_atr60", "float64"))
        cols.append((f"dist_extreme_ma{p}_atr60", "float64"))
        cols.append((f"dist_adverse_ma{p}_atr60", "float64"))
    cols.extend(
        [
            ("nu_fric_atr60", "float64"),
            ("gap_open_atr", "float64"),
            ("bar_body_atr", "float64"),
            ("bar_body_to_range", "float64"),
            ("bar_close_pos_clv", "float64"),
            ("bar_upper_wick_ratio", "float64"),
            ("bar_lower_wick_ratio", "float64"),
            ("bar_geometry_status", "string"),
            ("fan_kendall_tau_11", "float64"),
            ("valid_ma_count", "int32"),
            ("valid_ma_mask", "int32"),
            ("valid_pair_count", "int32"),
            ("tied_pair_count", "int32"),
            ("full_11_ready", "bool"),
            ("vol_ratio_14_60", "float64"),
            ("atr60_pct_rank_w240", "float64"),
            ("atr60_pct_rank_w600", "float64"),
            ("atr60_over_median_w600", "float64"),
            ("is_night_session", "bool"),
            ("bars_since_session_open", "int32"),
            ("bars_since_trading_day_open", "int32"),
            ("is_session_open_bar", "bool"),
            ("session_clock_status", "string"),
        ]
    )
    return cols
