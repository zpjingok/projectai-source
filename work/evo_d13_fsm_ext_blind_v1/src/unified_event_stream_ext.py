"""CORE.UNIFIED_EVENT_STREAM_EXT@v1 — Lossless upstream event mapping, velocity/pair/fan/HTF/validity events,
on-demand acceleration phase operator (L03), arbitrary s0 anchor rebuild (V1.1 §6), and P2 V2 control (V1.1 §7).

Pure Python 3.9+ standard library only.
- Materializes upstream 239,498 events (with exact transition_origin) + EXT_V1 velocity/pair/fan/HTF/validity events.
- Keeps ACCELERATION_SIGN_CHANGE & same-direction accel/decel phase STRICTLY DERIVED_ON_DEMAND (L03) with
  hard streak >= n + 2 boundary lock for B_n(t).
- Enforces four-clock inequality and SAME_BAR_ORDER = UNRESOLVED.
"""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    EVENT_SUBJECT_TYPES_5,
    MA_PERIODS_11,
    P2_FORBIDDEN_SEQUENTIAL_FIELDS,
    TRANSITION_ORIGINS_4,
)
from .canonical import canonical_dumps, sgn_int

_PERIOD_SET = frozenset(MA_PERIODS_11)
_SUBJECT_SET = frozenset(EVENT_SUBJECT_TYPES_5)
_ORIGIN_SET = frozenset(TRANSITION_ORIGINS_4)


class EventStreamError(ValueError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


# ---------------------------------------------------------------------------
# §10.4 Four-Clock Inequality & Causal As-Of Query
# ---------------------------------------------------------------------------

def assert_four_clock(ev: Dict[str, Any]) -> None:
    et = int(ev["event_time"])
    ob = int(ev["observed_at"])
    cf = int(ev["confirmed_at"])
    av = int(ev["available_at"])
    if not (et <= ob <= cf <= av):
        raise EventStreamError("FOUR_CLOCK_VIOLATION", f"{et},{ob},{cf},{av}")
    st = str(ev.get("subject_type", ""))
    if st not in _SUBJECT_SET:
        raise EventStreamError("INVALID_SUBJECT_TYPE", st)
    to = str(ev.get("transition_origin", ""))
    if to not in _ORIGIN_SET:
        raise EventStreamError("INVALID_TRANSITION_ORIGIN", to)


def query_events_asof(
    events: Sequence[Dict[str, Any]],
    tau: int,
    *,
    observed_transitions_only: bool = False,
) -> List[Dict[str, Any]]:
    """Causal query confirmed_at <= tau AND available_at <= tau (V1.1 §5 optional origin filter)."""
    t_q = int(tau)
    out: List[Dict[str, Any]] = []
    for ev in events:
        assert_four_clock(ev)
        if int(ev["confirmed_at"]) <= t_q and int(ev["available_at"]) <= t_q:
            if observed_transitions_only and ev["transition_origin"] != "OBSERVED_TRANSITION":
                continue
            out.append(ev)
    return out


# ---------------------------------------------------------------------------
# L03 / V1.1 §3 DERIVED_ON_DEMAND Integer Kinematics & Acceleration Events
# ---------------------------------------------------------------------------

def derive_kinematics_atomic_events_on_demand(
    *,
    closes_int: Sequence[Optional[int]],
    close_ts: Sequence[int],
    available_at: Sequence[int],
    gap_breaks: Sequence[bool],
    period: int,
    direction: int = 1,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Pure-integer on-demand D_n(t), B_n(t), same-direction phase, and velocity/acceleration events.

    Enforces L03 streak >= n + 2 boundary lock:
      - streak == n + 1 -> D_n valid, B_n MUST be None (UNKNOWN_INSUFFICIENT_WARMUP).
      - streak >= n + 2 -> B_n valid, same-direction accel/decel phase computed via D_n * B_n.
      - ACCELERATION_SIGN_CHANGE is NEVER materialized into Table 5; only produced here on demand.
    """
    n = int(period)
    if n not in _PERIOD_SET:
        raise EventStreamError("ILLEGAL_MA_PERIOD", str(period))
    s = int(direction)
    if s not in (1, -1):
        raise EventStreamError("INVALID_DIRECTION", str(direction))

    run_c: List[int] = []
    prev_d: Optional[int] = None
    prev_d_sign: Optional[int] = None
    prev_b_sign: Optional[int] = None
    had_gap = False

    per_bar: List[Dict[str, Any]] = []
    events: List[Dict[str, Any]] = []

    for idx, c_val in enumerate(closes_int):
        gb = bool(gap_breaks[idx])
        ct = int(close_ts[idx])
        av = int(available_at[idx])

        if gb or c_val is None:
            run_c.clear()
            prev_d = None
            prev_d_sign = None
            prev_b_sign = None
            if gb:
                had_gap = True
            if c_val is None:
                per_bar.append(
                    {
                        "idx": idx,
                        "streak": 0,
                        "d_int": None,
                        "b_int": None,
                        "same_dir_phase": "UNKNOWN_INVALID_OHLC",
                        "accel_unknown_reason": "UNKNOWN_INVALID_OHLC",
                    }
                )
                continue

        ci = int(c_val)
        run_c.append(ci)
        st = len(run_c)

        d_int: Optional[int] = None
        b_int: Optional[int] = None
        phase = "UNKNOWN_INSUFFICIENT_WARMUP"
        accel_reason = "UNKNOWN_INSUFFICIENT_WARMUP"

        if st >= n + 1:
            d_int = s * (ci - run_c[st - 1 - n])
            cur_d_sign = sgn_int(d_int)
            if prev_d_sign is not None:
                if prev_d_sign in (1, -1) and cur_d_sign == 0:
                    events.append(
                        {
                            "idx": idx, "ma_period": n, "direction_s": s,
                            "event_type": "FLAT_ENTER", "subject_type": "MA_LINE", "subject_id": f"MA_{n}",
                            "previous_sign": prev_d_sign, "current_sign": 0,
                            "transition_origin": "OBSERVED_TRANSITION",
                            "event_time": ct, "observed_at": ct, "confirmed_at": ct, "available_at": av,
                        }
                    )
                elif prev_d_sign == 0 and cur_d_sign in (1, -1):
                    events.append(
                        {
                            "idx": idx, "ma_period": n, "direction_s": s,
                            "event_type": "FLAT_EXIT", "subject_type": "MA_LINE", "subject_id": f"MA_{n}",
                            "previous_sign": 0, "current_sign": cur_d_sign,
                            "transition_origin": "OBSERVED_TRANSITION",
                            "event_time": ct, "observed_at": ct, "confirmed_at": ct, "available_at": av,
                        }
                    )
                elif prev_d_sign * cur_d_sign < 0:
                    events.append(
                        {
                            "idx": idx, "ma_period": n, "direction_s": s,
                            "event_type": "VELOCITY_SIGN_CHANGE", "subject_type": "MA_LINE", "subject_id": f"MA_{n}",
                            "previous_sign": prev_d_sign, "current_sign": cur_d_sign,
                            "transition_origin": "OBSERVED_TRANSITION",
                            "event_time": ct, "observed_at": ct, "confirmed_at": ct, "available_at": av,
                        }
                    )

            # L03 hard lock: B_n(t) strictly requires streak >= n + 2!
            if st >= n + 2 and prev_d is not None:
                b_int = d_int - prev_d
                accel_reason = "NONE"
                cur_b_sign = sgn_int(b_int)
                if cur_d_sign != 0 and prev_d_sign == cur_d_sign:
                    prod = d_int * b_int
                    if prod > 0:
                        phase = "SAME_DIR_ACCELERATING"
                    elif prod < 0:
                        phase = "SAME_DIR_DECELERATING"
                    else:
                        phase = "SAME_DIR_CONSTANT_SPEED"
                else:
                    phase = "ZERO_OR_SIGN_FLIP"

                if prev_b_sign is not None and cur_b_sign != prev_b_sign:
                    events.append(
                        {
                            "idx": idx, "ma_period": n, "direction_s": s,
                            "event_type": "ACCELERATION_SIGN_CHANGE", "subject_type": "MA_LINE", "subject_id": f"MA_{n}",
                            "previous_sign": prev_b_sign, "current_sign": cur_b_sign,
                            "transition_origin": "OBSERVED_TRANSITION",
                            "event_time": ct, "observed_at": ct, "confirmed_at": ct, "available_at": av,
                        }
                    )
                prev_b_sign = cur_b_sign
            else:
                # streak == n + 1 -> D_n valid, B_n MUST be None / UNKNOWN_INSUFFICIENT_WARMUP
                b_int = None
                phase = "UNKNOWN_INSUFFICIENT_WARMUP"
                accel_reason = "UNKNOWN_INSUFFICIENT_WARMUP"
                prev_b_sign = None

            prev_d = d_int
            prev_d_sign = cur_d_sign
        else:
            prev_d = None
            prev_d_sign = None
            prev_b_sign = None

        per_bar.append(
            {
                "idx": idx,
                "streak": st,
                "d_int": d_int,
                "b_int": b_int,
                "same_dir_phase": phase,
                "accel_unknown_reason": accel_reason,
                "had_gap_before": had_gap,
            }
        )
    return per_bar, events


# ---------------------------------------------------------------------------
# V1.1 §6 Arbitrary Causal Observation Anchor & Direction Rebuild
# ---------------------------------------------------------------------------

def rebuild_anchor_window(
    *,
    closes_int: Sequence[Optional[int]],
    gap_breaks: Sequence[bool],
    periods: Sequence[int],
    t: int,
    direction: int,
    anchor_mode: str,
    s0: Optional[int] = None,
    fixed_k: int = 1,
    atr60_scaled: Optional[float] = None,
) -> Dict[str, Any]:
    """Deterministic causal anchor rebuild supporting FIXED_CAUSAL_K, RUNNING_TROUGH_ASOF, EXPLICIT_CAUSAL_WINDOW.

    Enforces:
    - Exact gap_break reset inside [s0 - n, t].
    - Never negates a pre-selected opposite-direction running trough (re-solves argmin for direction s).
    - Discloses common s0 comparability across MAs explicitly.
    """
    s = int(direction)
    if s not in (1, -1):
        raise EventStreamError("INVALID_DIRECTION", str(direction))
    if anchor_mode not in ("FIXED_CAUSAL_K", "RUNNING_TROUGH_ASOF", "EXPLICIT_CAUSAL_WINDOW"):
        raise EventStreamError("INVALID_ANCHOR_MODE", anchor_mode)
    ti = int(t)
    if ti < 0 or ti >= len(closes_int):
        raise EventStreamError("INVALID_TARGET_INDEX", str(ti))
    atr_ok = atr60_scaled is not None and math.isfinite(atr60_scaled) and atr60_scaled > 0.0

    # Find latest gap_break or invalid close at or before ti
    last_reset = 0
    reset_reason = "NONE"
    for idx in range(ti + 1):
        if gap_breaks[idx]:
            last_reset = idx
            reset_reason = "GAP_BREAK_RESET"
        if closes_int[idx] is None:
            last_reset = idx + 1
            reset_reason = "INVALID_OHLC_RESET"

    per_ma: Dict[int, Dict[str, Any]] = {}
    effective_s0_by_ma: Dict[int, Optional[int]] = {}

    for p in periods:
        n = int(p)
        if n not in _PERIOD_SET:
            raise EventStreamError("ILLEGAL_MA_PERIOD", str(p))

        if anchor_mode == "FIXED_CAUSAL_K":
            k = int(fixed_k)
            req_start = ti - n - k
            if k < 1 or req_start < last_reset:
                per_ma[n] = {"rwin_state": "UNKNOWN", "s0": None, "t_star": None, "k": None, "actk": None, "rolk": None, "totk": None, "reset_reason": reset_reason}
                effective_s0_by_ma[n] = None
                continue
            ct, ctk, ctn, ctnk = int(closes_int[ti]), int(closes_int[ti - k]), int(closes_int[ti - n]), int(closes_int[ti - n - k])  # type: ignore[arg-type]
            i_num = s * (ct - ctk)
            r_num = -s * (ctn - ctnk)
            t_num = i_num + r_num
            den = float(n) * float(atr60_scaled) if atr_ok else None
            per_ma[n] = {
                "rwin_state": "FIXED_K_WINDOW",
                "s0": ti - k,
                "t_star": ti - k,
                "k": k,
                "actk": (float(i_num) / den) if den else None,
                "rolk": (float(r_num) / den) if den else None,
                "totk": (float(t_num) / den) if den else None,
                "reset_reason": reset_reason,
            }
            effective_s0_by_ma[n] = ti - k
            continue

        # RUNNING_TROUGH_ASOF or EXPLICIT_CAUSAL_WINDOW
        eff_s0 = (last_reset + n) if s0 is None else int(s0)
        if eff_s0 < last_reset + n or eff_s0 > ti:
            per_ma[n] = {"rwin_state": "UNKNOWN", "s0": None, "t_star": None, "k": None, "actk": None, "rolk": None, "totk": None, "lifecycle": "UNKNOWN", "reset_reason": reset_reason}
            effective_s0_by_ma[n] = None
            continue

        # Exact directed argmin over [eff_s0 .. ti] (latest tie wins!)
        best_val: Optional[int] = None
        t_star = eff_s0
        lstate = "UNKNOWN"
        for j in range(eff_s0, ti + 1):
            dj = s * (int(closes_int[j]) - int(closes_int[j - n]))  # type: ignore[arg-type]
            if best_val is None or dj <= best_val:
                best_val = dj
                t_star = j
            if lstate == "UNKNOWN":
                lstate = "NEVER_WEAK" if dj > 0 else "WEAK_UNRECOVERED"
            elif lstate == "NEVER_WEAK" and dj <= 0:
                lstate = "WEAK_UNRECOVERED"
            elif lstate == "WEAK_UNRECOVERED" and dj > 0:
                lstate = "RECOVERED"
            elif lstate == "RECOVERED" and dj <= 0:
                lstate = "RECOVERED_THEN_FAILED"
            elif lstate == "RECOVERED_THEN_FAILED" and dj > 0:
                lstate = "RECOVERED"

        k_len = (ti - t_star) if anchor_mode == "RUNNING_TROUGH_ASOF" else (ti - eff_s0)
        anchor_pt = t_star if anchor_mode == "RUNNING_TROUGH_ASOF" else eff_s0
        if k_len == 0:
            i_num = r_num = t_num = 0
            rwin = "AT_RUNNING_TROUGH" if anchor_mode == "RUNNING_TROUGH_ASOF" else "FIXED_K_WINDOW"
        else:
            ct = int(closes_int[ti])  # type: ignore[arg-type]
            ca = int(closes_int[anchor_pt])  # type: ignore[arg-type]
            ctn = int(closes_int[ti - n])  # type: ignore[arg-type]
            can = int(closes_int[anchor_pt - n])  # type: ignore[arg-type]
            i_num = s * (ct - ca)
            r_num = -s * (ctn - can)
            t_num = i_num + r_num
            rwin = "RECOVERING_FROM_TROUGH" if anchor_mode == "RUNNING_TROUGH_ASOF" else "FIXED_K_WINDOW"

        den = float(n) * float(atr60_scaled) if atr_ok else None
        per_ma[n] = {
            "rwin_state": rwin,
            "s0": eff_s0,
            "t_star": anchor_pt,
            "k": k_len,
            "actk": (float(i_num) / den) if den else None,
            "rolk": (float(r_num) / den) if den else None,
            "totk": (float(t_num) / den) if den else None,
            "lifecycle": lstate,
            "reset_reason": reset_reason,
        }
        effective_s0_by_ma[n] = eff_s0

    valid_s0s = {v for v in effective_s0_by_ma.values() if v is not None}
    return {
        "anchor_mode": anchor_mode,
        "requested_s0": s0,
        "t": ti,
        "direction": s,
        "reset_reason": reset_reason,
        "common_s0_comparable": len(valid_s0s) <= 1,
        "per_ma": per_ma,
    }


# ---------------------------------------------------------------------------
# V1.1 §7 & L04 T38: P2 Unordered Control V2 + Anti-Leakage Counterexample
# ---------------------------------------------------------------------------

def compute_p2_unordered_v2(
    *,
    history_rows: Sequence[Dict[str, Optional[float]]],
    terminal_row: Dict[str, Optional[float]],
    channels: Sequence[str],
    cross_channel_pairs: Sequence[Tuple[str, str]] = (),
) -> Dict[str, Any]:
    """Strictly order-invariant P2 summary; physically rejects sequential-leakage fields (T38)."""
    for ch in channels:
        if ch in P2_FORBIDDEN_SEQUENTIAL_FIELDS:
            raise EventStreamError("P2_SEQUENTIAL_LEAK_FIELD_REJECTED", ch)
    for r in list(history_rows) + [terminal_row]:
        for k in r.keys():
            if k in P2_FORBIDDEN_SEQUENTIAL_FIELDS:
                raise EventStreamError("P2_SEQUENTIAL_LEAK_FIELD_REJECTED", k)

    per_ch: Dict[str, Dict[str, Any]] = {}
    for ch in channels:
        tv = terminal_row.get(ch)
        vals = sorted(float(r[ch]) for r in history_rows if r.get(ch) is not None and math.isfinite(float(r[ch])))
        n_v = len(vals)
        if n_v > 0:
            mu = math.fsum(vals) / float(n_v)
            sq = sorted((v - mu) * (v - mu) for v in vals)
            std = math.sqrt(math.fsum(sq) / float(n_v))
            nonpos = float(sum(1 for v in vals if v <= 0.0)) / float(n_v)
            mn, mx = vals[0], vals[-1]
        else:
            mu = std = nonpos = mn = mx = None
        per_ch[ch] = {
            "terminal_value": None if tv is None else float(tv),
            "history_valid_count": n_v,
            "history_missing_count": len(history_rows) - n_v,
            "history_mean": mu,
            "history_std": std,
            "history_min": mn,
            "history_max": mx,
            "history_nonpos_share": nonpos,
        }

    cross_joint: Dict[str, Dict[str, Any]] = {}
    for ca, cb in cross_channel_pairs:
        bv = bm = same_sgn = 0
        prods: List[float] = []
        for r in history_rows:
            va, vb = r.get(ca), r.get(cb)
            a_ok = va is not None and math.isfinite(float(va))
            b_ok = vb is not None and math.isfinite(float(vb))
            if a_ok and b_ok:
                bv += 1
                fa, fb = float(va), float(vb)
                if (fa > 0.0 and fb > 0.0) or (fa <= 0.0 and fb <= 0.0):
                    same_sgn += 1
                prods.append(fa * fb)
            elif not a_ok and not b_ok:
                bm += 1
        prods.sort()
        cross_joint[f"{ca}__x__{cb}"] = {
            "both_valid_count": bv,
            "both_missing_count": bm,
            "instantaneous_concordance": (float(same_sgn) / float(bv)) if bv > 0 else None,
            "mean_cross_product": (math.fsum(prods) / float(bv)) if bv > 0 else None,
        }
    return {
        "control_tier": "P2_UNORDERED_V2",
        "terminal_bar_fixed": True,
        "per_channel": per_ch,
        "cross_channel_joint": cross_joint,
    }


def verify_p2_vs_p3_counterexample() -> Dict[str, Any]:
    """Deterministic V1.1 §7 counterexample: identical multiset & terminal bar, distinct event order."""
    # Path A: MA3 weakens first (bar 0), MA10 weakens later (bar 2); Path B: reverse order!
    bar_x = {"v_ma3": -1.0, "v_ma10": 1.0}
    bar_y = {"v_ma3": 1.0, "v_ma10": -1.0}
    bar_z = {"v_ma3": 0.5, "v_ma10": 0.5}
    term = {"v_ma3": 1.5, "v_ma10": 1.2}
    path_a = [bar_x, bar_z, bar_y]
    path_b = [bar_y, bar_z, bar_x]

    p2_a = compute_p2_unordered_v2(history_rows=path_a, terminal_row=term, channels=("v_ma3", "v_ma10"), cross_channel_pairs=(("v_ma3", "v_ma10"),))
    p2_b = compute_p2_unordered_v2(history_rows=path_b, terminal_row=term, channels=("v_ma3", "v_ma10"), cross_channel_pairs=(("v_ma3", "v_ma10"),))

    def _p3_first_weak_order(hist: Sequence[Dict[str, float]]) -> Tuple[int, int]:
        t3 = next(i for i, r in enumerate(hist) if r["v_ma3"] <= 0.0)
        t10 = next(i for i, r in enumerate(hist) if r["v_ma10"] <= 0.0)
        return (t3, t10)

    p3_a = _p3_first_weak_order(path_a)
    p3_b = _p3_first_weak_order(path_b)

    # Also verify joint permutation invariance under random seed
    rng = random.Random(20200101)
    perm = list(path_a)
    rng.shuffle(perm)
    p2_perm = compute_p2_unordered_v2(history_rows=perm, terminal_row=term, channels=("v_ma3", "v_ma10"), cross_channel_pairs=(("v_ma3", "v_ma10"),))

    # Also verify forbidden sequential field rejection
    leak_blocked = False
    try:
        compute_p2_unordered_v2(
            history_rows=[dict(bar_x, recovery_age=2.0)],
            terminal_row=dict(term, recovery_age=3.0),
            channels=("v_ma3", "recovery_age"),
        )
    except EventStreamError as exc:
        leak_blocked = exc.code == "P2_SEQUENTIAL_LEAK_FIELD_REJECTED"

    return {
        "p2_a_equals_p2_b": p2_a == p2_b,
        "p2_joint_perm_exact": p2_a == p2_perm,
        "p3_a_order": list(p3_a),
        "p3_b_order": list(p3_b),
        "p3_a_differs_from_p3_b": p3_a != p3_b,
        "forbidden_sequential_field_blocked": leak_blocked,
        "passed": (p2_a == p2_b) and (p2_a == p2_perm) and (p3_a != p3_b) and leak_blocked,
    }


# ---------------------------------------------------------------------------
# Table 5 Finalization & Schema
# ---------------------------------------------------------------------------

def finalize_event_stream_rows(raw_events: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Assign deterministic event_uid, event_seq_id, enforce L03 no-accel-materialization, mark same-bar UNRESOLVED."""
    # Sort canonically by (symbol, contract_id, bar_idx_in_segment, confirmed_at, source_version, source_module,
    # subject_type, subject_id, event_type, source_event_uid or -1)
    sorted_evs = sorted(
        raw_events,
        key=lambda e: (
            str(e["symbol"]),
            str(e["contract_id"]),
            int(e["bar_idx_in_segment"]),
            int(e["confirmed_at"]),
            str(e["source_version"]),
            str(e["source_module"]),
            str(e["subject_type"]),
            str(e["subject_id"]),
            str(e["event_type"]),
            -1 if e.get("source_event_uid") is None else int(e["source_event_uid"]),
        ),
    )

    bar_counts: Dict[Tuple[str, str, int], int] = {}
    for e in sorted_evs:
        k = (str(e["symbol"]), str(e["contract_id"]), int(e["bar_idx_in_segment"]))
        bar_counts[k] = bar_counts.get(k, 0) + 1

    final_rows: List[Dict[str, Any]] = []
    same_bar_multi_events = 0
    for seq, e in enumerate(sorted_evs, start=1):
        if str(e["event_type"]) == "ACCELERATION_SIGN_CHANGE":
            raise EventStreamError("L03_FORBIDDEN_MATERIALIZED_ACCEL_EVENT", str(e["subject_id"]))
        assert_four_clock(e)
        k = (str(e["symbol"]), str(e["contract_id"]), int(e["bar_idx_in_segment"]))
        multi = bar_counts[k] >= 2
        if multi:
            same_bar_multi_events += 1
        payload_obj = dict(e.get("payload") or {})
        payload_obj["same_bar_order"] = "UNRESOLVED" if multi else "SINGLE_EVENT_BAR"
        final_rows.append(
            {
                "event_uid": seq,
                "source_event_uid": None if e.get("source_event_uid") is None else int(e["source_event_uid"]),
                "source_module": str(e["source_module"]),
                "source_version": str(e["source_version"]),
                "symbol": str(e["symbol"]),
                "contract_id": str(e["contract_id"]),
                "segment_id": str(e["segment_id"]),
                "bar_idx_in_segment": int(e["bar_idx_in_segment"]),
                "event_bar_idx": int(e["event_bar_idx"]),
                "confirmation_bar_idx": int(e["confirmation_bar_idx"]),
                "timeframe": str(e["timeframe"]),
                "parent_timeframe": None if e.get("parent_timeframe") is None else str(e["parent_timeframe"]),
                "subject_type": str(e["subject_type"]),
                "subject_id": str(e["subject_id"]),
                "event_type": str(e["event_type"]),
                "direction_s": int(e["direction_s"]),
                "transition_origin": str(e["transition_origin"]),
                "event_seq_id": seq,
                "event_time": int(e["event_time"]),
                "observed_at": int(e["observed_at"]),
                "confirmed_at": int(e["confirmed_at"]),
                "available_at": int(e["available_at"]),
                "payload_schema_version": "EXT_EVENT_PAYLOAD_V1",
                "payload": canonical_dumps(payload_obj),
                "unknown_reason": str(e.get("unknown_reason", "NONE")),
            }
        )

    multi_bars = sum(1 for v in bar_counts.values() if v >= 2)
    stats = {
        "total_events": len(final_rows),
        "distinct_bars_with_events": len(bar_counts),
        "same_bar_multi_event_bars": multi_bars,
        "same_bar_multi_event_rows": same_bar_multi_events,
        "same_bar_order_policy": "UNRESOLVED",
    }
    return final_rows, stats


def unified_event_table_col_specs() -> List[Tuple[str, str]]:
    return [
        ("event_uid", "int64"),
        ("source_event_uid", "int64"),
        ("source_module", "string"),
        ("source_version", "string"),
        ("symbol", "string"),
        ("contract_id", "string"),
        ("segment_id", "string"),
        ("bar_idx_in_segment", "int64"),
        ("event_bar_idx", "int64"),
        ("confirmation_bar_idx", "int64"),
        ("timeframe", "string"),
        ("parent_timeframe", "string"),
        ("subject_type", "string"),
        ("subject_id", "string"),
        ("event_type", "string"),
        ("direction_s", "int8"),
        ("transition_origin", "string"),
        ("event_seq_id", "int64"),
        ("event_time", "int64"),
        ("observed_at", "int64"),
        ("confirmed_at", "int64"),
        ("available_at", "int64"),
        ("payload_schema_version", "string"),
        ("payload", "string"),
        ("unknown_reason", "string"),
    ]
