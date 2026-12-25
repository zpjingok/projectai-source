"""Pure Python 3.9+ stdlib 01c session-bar aggregation and 30m -> 60m re-aggregation reconciliation.

Matches work/evo_ev01_01c_d10_v1/src/run_d10_01c.py::_aggregate_intraday_to_session_bars bit-for-bit:
- Sort ascending by raw datetime, deduplicate keeping last record for duplicate datetime.
- Normalize raw datetime unit (ns / us / ms / s) to UTC seconds once; add SHANGHAI_UTC_OFFSET_SEC once.
- Session boundary rule: is_new_day = (diff_sec >= 14400) & (480 <= prev_bj_mod_min <= 960), index 0 = False.
- Within each session, intra_idx = 0..L-1; bucket_idx = intra_idx // (tf_minutes // sub_minutes).
- Re-aggregating 30m bars to 60m groups strictly by (session_id, intra_bucket_30m // 2) with ZERO cross-session splicing.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import D_CUTOFF_SHANGHAI_SEC, SHANGHAI_UTC_OFFSET_SEC


def normalize_raw_datetime_to_utc_sec(raw_ts: int) -> int:
    v = int(raw_ts)
    av = abs(v)
    if av >= 10**15:
        return v // 1_000_000_000
    if av >= 10**12:
        return v // 1_000_000
    if av >= 10**10:
        return v // 1_000
    return v


def aggregate_subbars_to_session_bars_stdlib(
    raw_rows: Sequence[Tuple[int, float, float, float, float]],
    *,
    tf_minutes: int,
    sub_minutes: int,
) -> List[Dict[str, Any]]:
    """Pure-stdlib exact equivalent of 01c _aggregate_intraday_to_session_bars.

    raw_rows: sequence of (datetime_raw, open, high, low, close).
    Returns list of dicts with open_ts, close_ts, open, high, low, close,
    session_id, intra_bucket_idx, sub_bar_count, is_partial_tail_bucket.
    """
    m = int(tf_minutes)
    sm = int(sub_minutes)
    if m <= 0 or sm <= 0 or (m % sm) != 0:
        raise ValueError(f"INVALID_TF_SUB_MINUTES: tf={m}, sub={sm}")
    bars_per_bucket = m // sm
    sub_sec = sm * 60

    if not raw_rows:
        return []

    # Sort by datetime ascending; deduplicate keeping last (exact parity with pandas sort_values + drop_duplicates keep='last')
    indexed = sorted(enumerate(raw_rows), key=lambda x: (int(x[1][0]), x[0]))
    dedup: List[Tuple[int, float, float, float, float]] = []
    for _, row in indexed:
        if dedup and int(dedup[-1][0]) == int(row[0]):
            dedup[-1] = row
        else:
            dedup.append(row)

    n = len(dedup)
    secs = [normalize_raw_datetime_to_utc_sec(r[0]) for r in dedup]
    bj_mod_min = [((s + SHANGHAI_UTC_OFFSET_SEC) % 86400) // 60 for s in secs]

    session_ids = [0] * n
    cur_sess = 0
    for i in range(1, n):
        diff_sec = secs[i] - secs[i - 1]
        prev_mm = bj_mod_min[i - 1]
        if diff_sec >= 14400 and 480 <= prev_mm <= 960:
            cur_sess += 1
        session_ids[i] = cur_sess

    # Group by (session_id, intra_idx // bars_per_bucket)
    out: List[Dict[str, Any]] = []
    sess_start = 0
    while sess_start < n:
        sid = session_ids[sess_start]
        sess_end = sess_start + 1
        while sess_end < n and session_ids[sess_end] == sid:
            sess_end += 1
        sess_len = sess_end - sess_start
        n_buckets = (sess_len + bars_per_bucket - 1) // bars_per_bucket
        for b_idx in range(n_buckets):
            lo = sess_start + b_idx * bars_per_bucket
            hi = min(sess_end, lo + bars_per_bucket)
            first_sec = secs[lo]
            last_sec = secs[hi - 1]
            o_val = float(dedup[lo][1])
            h_val = max(float(dedup[j][2]) for j in range(lo, hi))
            l_val = min(float(dedup[j][3]) for j in range(lo, hi))
            c_val = float(dedup[hi - 1][4])
            cnt = hi - lo
            out.append(
                {
                    "open_ts": int(first_sec + SHANGHAI_UTC_OFFSET_SEC),
                    "close_ts": int(last_sec + sub_sec + SHANGHAI_UTC_OFFSET_SEC),
                    "open": o_val,
                    "high": h_val,
                    "low": l_val,
                    "close": c_val,
                    "session_id": int(sid),
                    "intra_bucket_idx": int(b_idx),
                    "sub_bar_count": int(cnt),
                    "is_partial_tail_bucket": bool(cnt < bars_per_bucket),
                }
            )
        sess_start = sess_end
    return out


def reaggregate_30m_to_60m_within_session(
    bars_30m: Sequence[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Re-aggregate 30m session bars into 60m bars strictly within each session_id.

    Groups by (session_id, intra_bucket_idx // 2). Never splices across sessions,
    never fabricates or deletes bars.
    Returns (bars_60m, bucket_stats).
    """
    if not bars_30m:
        return [], {
            "total_60m_bars": 0,
            "full_2child_60m_bars": 0,
            "tail_1child_60m_bars": 0,
            "partial_subbar_30m_children": 0,
            "input_30m_bars": 0,
        }

    out: List[Dict[str, Any]] = []
    full_2 = 0
    tail_1 = 0
    partial_30m = 0

    i = 0
    n = len(bars_30m)
    while i < n:
        b0 = bars_30m[i]
        sid = int(b0["session_id"])
        idx0 = int(b0["intra_bucket_idx"])
        g60 = idx0 // 2
        children = [b0]
        j = i + 1
        while j < n and int(bars_30m[j]["session_id"]) == sid and (int(bars_30m[j]["intra_bucket_idx"]) // 2) == g60:
            children.append(bars_30m[j])
            j += 1

        if len(children) not in (1, 2):
            raise ValueError(f"INVALID_30M_CHILDREN_COUNT_FOR_60M: session={sid} g60={g60} count={len(children)}")

        if len(children) == 2:
            full_2 += 1
        else:
            tail_1 += 1
        for ch in children:
            if ch.get("is_partial_tail_bucket"):
                partial_30m += 1

        out.append(
            {
                "open_ts": int(children[0]["open_ts"]),
                "close_ts": int(children[-1]["close_ts"]),
                "open": float(children[0]["open"]),
                "high": max(float(c["high"]) for c in children),
                "low": min(float(c["low"]) for c in children),
                "close": float(children[-1]["close"]),
                "session_id": sid,
                "intra_bucket_idx_60m": g60,
                "child_30m_count": len(children),
                "is_tail_1child_60m": len(children) == 1,
                "sub_bar_count": sum(int(c.get("sub_bar_count", 0)) for c in children),
                "child_30m_open_ts": [int(c["open_ts"]) for c in children],
                "child_30m_close_ts": [int(c["close_ts"]) for c in children],
            }
        )
        i = j

    stats = {
        "total_60m_bars": len(out),
        "full_2child_60m_bars": full_2,
        "tail_1child_60m_bars": tail_1,
        "partial_subbar_30m_children": partial_30m,
        "input_30m_bars": n,
    }
    return out, stats


def reconcile_reagg_60m_against_native_60m(
    *,
    symbol: str,
    contract_id: str,
    segment_key: str,
    native_60m: Sequence[Dict[str, Any]],
    reagg_60m: Sequence[Dict[str, Any]],
    dom_start_ts: int,
    dom_end_excl: int,
    cutoff_shanghai_sec: int = D_CUTOFF_SHANGHAI_SEC,
    float_tol: float = 1e-12,
) -> Dict[str, Any]:
    """Compare re-aggregated 30m->60m bars against native 01c 60m bars key-by-key."""
    nat = [b for b in native_60m if int(b["close_ts"]) < cutoff_shanghai_sec]
    rea = [b for b in reagg_60m if int(b["close_ts"]) < cutoff_shanghai_sec]

    unexplained_diffs: List[str] = []
    if len(nat) != len(rea):
        unexplained_diffs.append(f"len_mismatch: native={len(nat)} reagg={len(rea)}")

    n_cmp = min(len(nat), len(rea))
    active_native = 0
    active_reagg = 0
    active_full_2child = 0
    active_tail_1child = 0
    active_close_ts: List[int] = []
    tail_reasons: Dict[str, int] = {}

    for i in range(n_cmp):
        nb = nat[i]
        rb = rea[i]
        if int(nb["open_ts"]) != int(rb["open_ts"]) or int(nb["close_ts"]) != int(rb["close_ts"]):
            unexplained_diffs.append(
                f"ts_mismatch@{i}: nat=({nb['open_ts']},{nb['close_ts']}) rea=({rb['open_ts']},{rb['close_ts']})"
            )
            continue
        for fld in ("open", "high", "low", "close"):
            if abs(float(nb[fld]) - float(rb[fld])) > float_tol:
                unexplained_diffs.append(f"ohlc_mismatch@{i}.{fld}: nat={nb[fld]} rea={rb[fld]}")
        n_act = bool(dom_start_ts <= int(nb["open_ts"]) < dom_end_excl)
        r_act = bool(dom_start_ts <= int(rb["open_ts"]) < dom_end_excl)
        if n_act != r_act:
            unexplained_diffs.append(f"active_mismatch@{i}: nat={n_act} rea={r_act}")
        if n_act:
            active_native += 1
        if r_act:
            active_reagg += 1
            active_close_ts.append(int(rb["close_ts"]))
            if rb.get("is_tail_1child_60m"):
                active_tail_1child += 1
                end_min = (int(rb["close_ts"]) % 86400) // 60
                sub_cnt = int(rb.get("sub_bar_count", 0))
                reason = f"SESSION_TAIL_1X30M_CLOSE_{end_min // 60:02d}:{end_min % 60:02d}_SUBBARS_{sub_cnt}"
                tail_reasons[reason] = tail_reasons.get(reason, 0) + 1
            else:
                active_full_2child += 1

    return {
        "symbol": symbol,
        "contract_id": contract_id,
        "segment_key": segment_key,
        "native_60m_total": len(nat),
        "reagg_60m_total": len(rea),
        "active_60m_native": active_native,
        "active_60m_reagg": active_reagg,
        "active_60m_full_2child": active_full_2child,
        "active_60m_tail_1child": active_tail_1child,
        "active_60m_close_ts": active_close_ts,
        "tail_reasons": tail_reasons,
        "unexplained_diff_count": len(unexplained_diffs),
        "unexplained_diffs_sample": unexplained_diffs[:10],
    }
