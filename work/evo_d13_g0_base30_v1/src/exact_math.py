"""Exact integer price scaling, RC2.1 §3.3 additive mirror, tick scaling,
causal clock visibility, complete 11-MA readiness (4 levels), and relay hierarchy.

Pure Python 3.9+ standard library only. Zero cross-contract splicing, zero backfill.
"""

from __future__ import annotations

import decimal
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    MA_LAYERS,
    MA_PAIRS,
    MA_PERIODS,
    MA_READINESS_OFFSETS,
    PRICE_SCALE,
    RELAY_TIER_RANK,
    RELAY_TIERS_DESC,
)


class ExactMathError(ValueError):
    """Raised on invalid price scaling, cross-contract splice, or clock violation."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def scale_price_exact(val: float, price_scale: int = PRICE_SCALE, _cache: Optional[Dict[float, int]] = None) -> int:
    """Convert finite positive price to exact integer units and assert zero rounding residual."""
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ExactMathError("INVALID_PRICE_TYPE", type(val).__name__)
    fv = float(val)
    if _cache is not None and fv in _cache:
        return _cache[fv]
    if not math.isfinite(fv) or fv <= 0.0:
        raise ExactMathError("NON_POSITIVE_OR_NON_FINITE_PRICE", repr(val))
    dec = decimal.Decimal(str(fv))
    scaled = dec * decimal.Decimal(price_scale)
    iv = int(scaled.to_integral_value(rounding=decimal.ROUND_HALF_EVEN))
    if decimal.Decimal(iv) != scaled:
        raise ExactMathError("NONZERO_ROUNDING_RESIDUAL", f"val={val!r} scale={price_scale}")
    if float(decimal.Decimal(iv) / decimal.Decimal(price_scale)) != fv:
        raise ExactMathError("BINARY64_ROUNDTRIP_MISMATCH", f"val={val!r} iv={iv}")
    if _cache is not None:
        _cache[fv] = iv
    return iv


def scale_ohlc_series_exact(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    *,
    price_scale: int = PRICE_SCALE,
) -> Tuple[List[int], List[int], List[int], List[int], List[bool]]:
    """Scale OHLC arrays to exact ints (zero residual); returns (o_int, h_int, l_int, c_int, ohlc_valid)."""
    n = len(closes)
    if not (len(opens) == n and len(highs) == n and len(lows) == n):
        raise ExactMathError("OHLC_LENGTH_MISMATCH", f"n={n}")
    cache: Dict[float, int] = {}
    o_int: List[int] = [0] * n
    h_int: List[int] = [0] * n
    l_int: List[int] = [0] * n
    c_int: List[int] = [0] * n
    valid: List[bool] = [True] * n
    for i in range(n):
        ov, hv, lv, cv = opens[i], highs[i], lows[i], closes[i]
        try:
            oi = scale_price_exact(ov, price_scale, cache)
            hi = scale_price_exact(hv, price_scale, cache)
            li = scale_price_exact(lv, price_scale, cache)
            ci = scale_price_exact(cv, price_scale, cache)
        except ExactMathError as exc:
            if exc.code == "NONZERO_ROUNDING_RESIDUAL":
                raise
            o_int[i] = h_int[i] = l_int[i] = c_int[i] = 0
            valid[i] = False
            continue
        if hi < li:
            valid[i] = False
        o_int[i] = oi
        h_int[i] = hi
        l_int[i] = li
        c_int[i] = ci
    return o_int, h_int, l_int, c_int, valid


def additive_mirror_ohlc_int(
    o_int: Sequence[int],
    h_int: Sequence[int],
    l_int: Sequence[int],
    c_int: Sequence[int],
    pivot_int: int,
) -> Tuple[List[int], List[int], List[int], List[int], List[bool]]:
    """RC2.1 §3.3 positive-domain additive mirror: O'=2P-O, C'=2P-C, H'=2P-L, L'=2P-H."""
    n = len(c_int)
    two_p = 2 * int(pivot_int)
    mo: List[int] = [0] * n
    mh: List[int] = [0] * n
    ml: List[int] = [0] * n
    mc: List[int] = [0] * n
    valid: List[bool] = [False] * n
    for i in range(n):
        oi = two_p - int(o_int[i])
        ci = two_p - int(c_int[i])
        hi = two_p - int(l_int[i])
        li = two_p - int(h_int[i])
        ok = oi > 0 and ci > 0 and hi > 0 and li > 0 and hi >= li
        mo[i], mh[i], ml[i], mc[i], valid[i] = oi, hi, li, ci, ok
    return mo, mh, ml, mc, valid


def scale_ohlc_and_tick_int(
    o_int: Sequence[int],
    h_int: Sequence[int],
    l_int: Sequence[int],
    c_int: Sequence[int],
    tick_int: int,
    factor_num: int,
    factor_den: int = 1,
) -> Tuple[List[int], List[int], List[int], List[int], int]:
    """Exact rational scaling of OHLC and tick_int by factor_num/factor_den (for T07 scale invariance)."""
    if factor_num <= 0 or factor_den <= 0:
        raise ExactMathError("INVALID_SCALE_FACTOR", f"{factor_num}/{factor_den}")

    def _s(v: int) -> int:
        prod = int(v) * factor_num
        if prod % factor_den != 0:
            raise ExactMathError("NON_EXACT_TICK_SCALING", f"{v}*{factor_num}/{factor_den}")
        return prod // factor_den

    return (
        [_s(x) for x in o_int],
        [_s(x) for x in h_int],
        [_s(x) for x in l_int],
        [_s(x) for x in c_int],
        _s(tick_int),
    )


def is_causally_visible(
    *,
    close_ts: int,
    available_at: int,
    decision_ts: int,
    release_seq: Optional[int] = None,
    decision_release_seq: Optional[int] = None,
) -> Tuple[bool, str]:
    """Strict causal visibility gate (T04):
    - Rejects unclosed bar (close_ts > decision_ts) and late-published bar (available_at > decision_ts).
    - Rejects impossible available_at < close_ts.
    - Same-second tie (available_at == decision_ts): conservatively deferred unless release_seq is provably <= decision_release_seq.
    """
    ct = int(close_ts)
    av = int(available_at)
    dt_s = int(decision_ts)
    if av < ct:
        raise ExactMathError("AVAILABLE_BEFORE_CLOSE", f"available_at={av} < close_ts={ct}")
    if ct > dt_s:
        return False, "UNCLOSED_BAR_INTERCEPTED"
    if av > dt_s:
        return False, "LATE_PUBLISHED_INTERCEPTED"
    if av == dt_s:
        if release_seq is None or decision_release_seq is None:
            return False, "SAME_SECOND_UNPROVEN_ORDER_CONSERVATIVELY_DEFERRED"
        if int(release_seq) > int(decision_release_seq):
            return False, "SAME_SECOND_LATER_RELEASE_SEQ_DEFERRED"
    return True, "VISIBLE"


def guard_single_contract_series(contract_ids: Sequence[str]) -> str:
    uniq = set(str(c) for c in contract_ids)
    if len(uniq) > 1:
        raise ExactMathError("CROSS_CONTRACT_SPLICE_FORBIDDEN", f"contracts={sorted(uniq)}")
    return next(iter(uniq), "")


@dataclass
class Complete11MAResult:
    n: int
    streak_valid: List[int]
    # ma_sums[N][i] = exact integer sum of last N valid closes if streak_valid[i] >= N else None
    ma_sums: Dict[int, List[Optional[int]]]
    # readiness[N][level_name][i] -> bool
    readiness: Dict[int, Dict[str, List[bool]]]
    # pair_ready[pair_name][i] -> bool (value readiness)
    pair_ready: Dict[str, List[bool]]
    # pair_ready_d2[pair_name][i] -> bool (d2_history32 readiness)
    pair_ready_d2: Dict[str, List[bool]]
    # layer_ready[layer_name][i] -> bool (value readiness)
    layer_ready: Dict[str, List[bool]]
    layer_ready_d2: Dict[str, List[bool]]
    all_11_value_ready: List[bool]
    all_11_history32_ready: List[bool]
    all_11_d1_ready: List[bool]
    all_11_d2_ready: List[bool]
    ma300_solo_without_ma600: List[bool]
    relay_tier: List[str]
    relay_tier_d2: List[str]
    late_publish_blocked: List[bool]


def compute_complete_11ma_and_relay(
    *,
    c_int: Sequence[int],
    valid_ohlc: Sequence[bool],
    gap_break: Sequence[bool],
    contract_ids: Optional[Sequence[str]] = None,
    is_placeholder_or_halt: Optional[Sequence[bool]] = None,
    close_ts: Optional[Sequence[int]] = None,
    available_at: Optional[Sequence[int]] = None,
    decision_ts: Optional[Sequence[int]] = None,
    release_seq: Optional[Sequence[Optional[int]]] = None,
    decision_release_seq: Optional[Sequence[Optional[int]]] = None,
) -> Complete11MAResult:
    """Compute exact 11-MA sums, 4-level readiness masks, pairs, layers, and relay ladder.

    Causal rules:
    - Single contract only (raises ExactMathError on cross-contract splice).
    - Unexplained trading-day gap break resets streak_valid to 0 before bar i (bar i starts streak=1 if valid).
    - Invalid OHLC or placeholder/halt bar does NOT advance streak_valid (sets streak_valid[i] = 0 and resets streak).
    - Confirmed real limit-locked trading bar has valid_ohlc=True and is_placeholder_or_halt=False, so it advances streak_valid.
    - Late-published bar (available_at > decision_ts or unproven same-second order when decision_ts supplied) cannot trigger
      an upgrade at decision_ts (strictly deferred until published).
    """
    if contract_ids is not None:
        guard_single_contract_series(contract_ids)

    n = len(c_int)
    if len(valid_ohlc) != n or len(gap_break) != n:
        raise ExactMathError("MA_INPUT_LEN_MISMATCH", f"n={n}")

    streak_valid: List[int] = [0] * n
    ma_sums: Dict[int, List[Optional[int]]] = {p: [None] * n for p in MA_PERIODS}
    readiness: Dict[int, Dict[str, List[bool]]] = {
        p: {lvl: [False] * n for lvl in MA_READINESS_OFFSETS} for p in MA_PERIODS
    }
    late_blocked: List[bool] = [False] * n

    run_c: List[int] = []
    running_sums: Dict[int, int] = {p: 0 for p in MA_PERIODS}

    for i in range(n):
        is_brk = bool(gap_break[i])
        is_ph = bool(is_placeholder_or_halt[i]) if is_placeholder_or_halt is not None else False
        is_ok = bool(valid_ohlc[i]) and (not is_ph)

        if is_brk or not is_ok:
            run_c.clear()
            for p in MA_PERIODS:
                running_sums[p] = 0
            if not is_ok:
                streak_valid[i] = 0
                continue

        ci = int(c_int[i])
        run_c.append(ci)
        st = len(run_c)
        streak_valid[i] = st

        # Check causal publication visibility if decision_ts is explicitly provided
        vis_ok = True
        if decision_ts is not None and close_ts is not None and available_at is not None:
            vis_ok, _ = is_causally_visible(
                close_ts=int(close_ts[i]),
                available_at=int(available_at[i]),
                decision_ts=int(decision_ts[i]),
                release_seq=release_seq[i] if release_seq is not None else None,
                decision_release_seq=decision_release_seq[i] if decision_release_seq is not None else None,
            )
            if not vis_ok:
                late_blocked[i] = True

        # Effective streak visible at decision_ts (if current bar is late-published, only prior published streak is visible)
        eff_st = (st - 1) if not vis_ok else st

        for p in MA_PERIODS:
            running_sums[p] += ci
            if st > p:
                running_sums[p] -= run_c[st - 1 - p]
            if vis_ok and st >= p:
                ma_sums[p][i] = running_sums[p]
            elif (not vis_ok) and eff_st >= p and i > 0:
                # Prior already-published MA value stays available; current unpublished bar does NOT advance readiness
                ma_sums[p][i] = ma_sums[p][i - 1]
            for lvl, off in MA_READINESS_OFFSETS.items():
                if eff_st >= p + off:
                    readiness[p][lvl][i] = True

    pair_ready: Dict[str, List[bool]] = {}
    pair_ready_d2: Dict[str, List[bool]] = {}
    for pname, ps in MA_PAIRS.items():
        pair_ready[pname] = [all(readiness[p]["ma_value_ready"][i] for p in ps) for i in range(n)]
        pair_ready_d2[pname] = [all(readiness[p]["ma_d2_history32_ready"][i] for p in ps) for i in range(n)]

    layer_ready: Dict[str, List[bool]] = {}
    layer_ready_d2: Dict[str, List[bool]] = {}
    for lname, ps in MA_LAYERS.items():
        layer_ready[lname] = [all(readiness[p]["ma_value_ready"][i] for p in ps) for i in range(n)]
        layer_ready_d2[lname] = [all(readiness[p]["ma_d2_history32_ready"][i] for p in ps) for i in range(n)]

    all_11_val = [all(readiness[p]["ma_value_ready"][i] for p in MA_PERIODS) for i in range(n)]
    all_11_h32 = [all(readiness[p]["ma_history32_ready"][i] for p in MA_PERIODS) for i in range(n)]
    all_11_d1 = [all(readiness[p]["ma_d1_history32_ready"][i] for p in MA_PERIODS) for i in range(n)]
    all_11_d2 = [all(readiness[p]["ma_d2_history32_ready"][i] for p in MA_PERIODS) for i in range(n)]

    ma300_solo = [
        bool(readiness[300]["ma_value_ready"][i] and (not readiness[600]["ma_value_ready"][i]))
        for i in range(n)
    ]

    relay_tier: List[str] = ["UNKNOWN"] * n
    relay_tier_d2: List[str] = ["UNKNOWN"] * n
    for i in range(n):
        for tname, ps, _ in RELAY_TIERS_DESC:
            if all(readiness[p]["ma_value_ready"][i] for p in ps):
                relay_tier[i] = tname
                break
        for tname, ps, _ in RELAY_TIERS_DESC:
            if all(readiness[p]["ma_d2_history32_ready"][i] for p in ps):
                relay_tier_d2[i] = tname
                break

    return Complete11MAResult(
        n=n,
        streak_valid=streak_valid,
        ma_sums=ma_sums,
        readiness=readiness,
        pair_ready=pair_ready,
        pair_ready_d2=pair_ready_d2,
        layer_ready=layer_ready,
        layer_ready_d2=layer_ready_d2,
        all_11_value_ready=all_11_val,
        all_11_history32_ready=all_11_h32,
        all_11_d1_ready=all_11_d1,
        all_11_d2_ready=all_11_d2,
        ma300_solo_without_ma600=ma300_solo,
        relay_tier=relay_tier,
        relay_tier_d2=relay_tier_d2,
        late_publish_blocked=late_blocked,
    )


def extract_segment_relay_events(
    *,
    symbol: str,
    contract_id: str,
    segment_id: str,
    open_ts: Sequence[int],
    close_ts: Sequence[int],
    active_mask: Sequence[bool],
    gap_break: Sequence[bool],
    ma_res: Complete11MAResult,
    prev_segment_end_tier: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Extract chronological relay transition events strictly on active decision bars of one segment."""
    events: List[Dict[str, Any]] = []
    first_ready_by_tier: Dict[str, Optional[Dict[str, Any]]] = {
        tname: None for tname, _, _ in RELAY_TIERS_DESC
    }
    ever_reached_tiers: set[str] = set()
    had_downgrade_since: set[str] = set()

    n_upgrades = 0
    n_downgrades = 0
    n_re_ready = 0
    n_roll_step_downs = 0
    active_bars_seen = 0
    prev_tier: Optional[str] = None

    for i in range(ma_res.n):
        if not active_mask[i]:
            continue
        cur_tier = ma_res.relay_tier[i]
        cur_rank = RELAY_TIER_RANK[cur_tier]

        # Track first ready time for every tier whose required pair is ready
        for tname, ps, trank in RELAY_TIERS_DESC:
            if first_ready_by_tier[tname] is None and all(ma_res.readiness[p]["ma_value_ready"][i] for p in ps):
                first_ready_by_tier[tname] = {
                    "bar_idx_in_segment": i,
                    "active_bar_offset": active_bars_seen,
                    "open_ts": int(open_ts[i]),
                    "close_ts": int(close_ts[i]),
                }

        if prev_tier is None:
            # First active bar of this dominant contract segment
            ev_type = "SEGMENT_ENTRY"
            prev_end_rank = RELAY_TIER_RANK.get(prev_segment_end_tier or "UNKNOWN", 0)
            is_roll_drop = (prev_segment_end_tier is not None) and (cur_rank < prev_end_rank)
            if is_roll_drop:
                n_roll_step_downs += 1
            events.append(
                {
                    "symbol": symbol,
                    "contract_id": contract_id,
                    "segment_id": segment_id,
                    "bar_idx_in_segment": i,
                    "active_bar_offset": active_bars_seen,
                    "open_ts": int(open_ts[i]),
                    "close_ts": int(close_ts[i]),
                    "event_type": ev_type,
                    "from_tier": prev_segment_end_tier if prev_segment_end_tier is not None else "NONE",
                    "to_tier": cur_tier,
                    "from_rank": prev_end_rank if prev_segment_end_tier is not None else -1,
                    "to_rank": cur_rank,
                    "is_re_ready": False,
                    "caused_by_gap_break": bool(gap_break[i]),
                    "caused_by_rollover": bool(is_roll_drop),
                    "ma300_solo_without_ma600": bool(ma_res.ma300_solo_without_ma600[i]),
                }
            )
            if cur_tier != "UNKNOWN":
                ever_reached_tiers.add(cur_tier)
        elif cur_tier != prev_tier:
            prev_rank = RELAY_TIER_RANK[prev_tier]
            if cur_rank > prev_rank:
                is_rr = cur_tier in had_downgrade_since
                n_upgrades += 1
                if is_rr:
                    n_re_ready += 1
                    had_downgrade_since.discard(cur_tier)
                ev_type = "RE_READY" if is_rr else "UPGRADE"
                ever_reached_tiers.add(cur_tier)
            else:
                n_downgrades += 1
                ev_type = "DOWNGRADE"
                for t_reached in ever_reached_tiers:
                    if RELAY_TIER_RANK[t_reached] > cur_rank:
                        had_downgrade_since.add(t_reached)
            events.append(
                {
                    "symbol": symbol,
                    "contract_id": contract_id,
                    "segment_id": segment_id,
                    "bar_idx_in_segment": i,
                    "active_bar_offset": active_bars_seen,
                    "open_ts": int(open_ts[i]),
                    "close_ts": int(close_ts[i]),
                    "event_type": ev_type,
                    "from_tier": prev_tier,
                    "to_tier": cur_tier,
                    "from_rank": prev_rank,
                    "to_rank": cur_rank,
                    "is_re_ready": bool(ev_type == "RE_READY"),
                    "caused_by_gap_break": bool(gap_break[i]),
                    "caused_by_rollover": False,
                    "ma300_solo_without_ma600": bool(ma_res.ma300_solo_without_ma600[i]),
                }
            )

        prev_tier = cur_tier
        active_bars_seen += 1

    seg_summary = {
        "active_bars": active_bars_seen,
        "entry_tier": events[0]["to_tier"] if events else "UNKNOWN",
        "exit_tier": prev_tier if prev_tier is not None else "UNKNOWN",
        "upgrades": n_upgrades,
        "downgrades": n_downgrades,
        "re_ready": n_re_ready,
        "roll_step_downs": n_roll_step_downs,
        "first_ready_by_tier": first_ready_by_tier,
    }
    return events, seg_summary


def naive_reference_ma_readiness(
    closes_int: Sequence[int],
    period: int,
) -> Dict[str, List[Any]]:
    """Direct O(N*period) reference oracle for T05 verification (pure stdlib)."""
    n = len(closes_int)
    vals: List[Optional[float]] = [None] * n
    d1: List[Optional[float]] = [None] * n
    d2: List[Optional[float]] = [None] * n
    for i in range(n):
        if i >= period - 1:
            vals[i] = sum(closes_int[i - period + 1 : i + 1]) / float(period)
        if i >= 1 and vals[i] is not None and vals[i - 1] is not None:
            d1[i] = vals[i] - vals[i - 1]
        if i >= 2 and d1[i] is not None and d1[i - 1] is not None:
            d2[i] = d1[i] - d1[i - 1]

    val_ok = [vals[i] is not None for i in range(n)]
    h32_ok = [i >= 31 and all(vals[j] is not None for j in range(i - 31, i + 1)) for i in range(n)]
    d1_ok = [i >= 31 and all(d1[j] is not None for j in range(i - 31, i + 1)) for i in range(n)]
    d2_ok = [i >= 31 and all(d2[j] is not None for j in range(i - 31, i + 1)) for i in range(n)]
    return {
        "ma_value_ready": val_ok,
        "ma_history32_ready": h32_ok,
        "ma_d1_history32_ready": d1_ok,
        "ma_d2_history32_ready": d2_ok,
    }
