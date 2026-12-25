"""Causal Online Wave Key Assignment & Wave-Key Spoofing Guard (`D1.2 §3.1, §7.1, EV30 L429-437`).

Pure Python 3.9.6 standard library ONLY.
Rules:
  - Execution & risk gating MUST strictly use `causal_wave_key` constructed online using ONLY events
    with `signal_close_ts <= t_now` (zero lookahead; prefix-invariant under any future mutation).
  - Post-hoc merged wave keys (`posthoc_wave_key`, e.g. merging full-segment chains via future bridges)
    are allowed ONLY for offline statistics / reporting and NEVER for online execution gating.
  - Scale-isomorphic causal linking: same `(symbol, contract_id, side)`, causal arrival `dt <= 2 * max(tf_a, tf_b)`
    (capped by wave episode horizon `32 * primary_tf_sec`), and stop-scale ratio in `[0.5, 2.0]` (if known).
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple


TF_SECONDS_MAP: Dict[str, int] = {
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
}

TF_PRIORITY: Dict[str, int] = {"240m": 0, "60m": 1, "30m": 2}


def assign_causal_online_wave_keys(
    signals: Sequence[Dict[str, Any]],
    *,
    time_window_mult: float = 2.0,
    scale_ratio_range: Tuple[float, float] = (0.5, 2.0),
    episode_horizon_bars: int = 32,
) -> List[Dict[str, Any]]:
    """Assign deterministic, strictly causal online wave keys (`causal_wave_key`) in chronological order.

    Every event's `causal_wave_key` depends ONLY on events at timestamps `<= t_now` (and earlier
    deterministic tie-break order at `== t_now`). Zero lookahead!
    """
    ordered = sorted(
        signals,
        key=lambda r: (
            int(r["signal_close_ts"]),
            TF_PRIORITY.get(str(r.get("timeframe", "")), 9),
            str(r["symbol"]),
            str(r["event_uid"]),
        ),
    )

    # Track active causal wave heads per `(symbol, contract_id, side)`
    active_heads: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = defaultdict(list)
    wave_seq_by_sym: Dict[str, int] = defaultdict(int)
    assignments: List[Dict[str, Any]] = []

    r_lo, r_hi = float(scale_ratio_range[0]), float(scale_ratio_range[1])

    for sig in ordered:
        sym = str(sig["symbol"])
        cid = str(sig.get("contract_id") or sym)
        side = int(sig["side"])
        t_now = int(sig["signal_close_ts"])
        tf_str = str(sig.get("timeframe") or "60m")
        tf_sec = TF_SECONDS_MAP.get(tf_str, 3600)
        stop_d = float(Decimal(str(sig["stop_dist_px"]))) if sig.get("stop_dist_px") else None

        key = (sym, cid, side)
        matched_head: Optional[Dict[str, Any]] = None

        # Search existing causal waves for `(sym, cid, side)` strictly created at `<= t_now`
        # Keep only waves whose episode horizon has not expired
        live_heads: List[Dict[str, Any]] = []
        for hd in active_heads[key]:
            if t_now <= hd["episode_end_ts"]:
                live_heads.append(hd)
        active_heads[key] = live_heads

        for hd in reversed(live_heads):
            dt_since_last = t_now - hd["last_ts"]
            max_link_dt = int(round(time_window_mult * max(tf_sec, hd["primary_tf_sec"])))
            if dt_since_last < 0 or dt_since_last > max_link_dt:
                continue
            if stop_d is not None and hd["primary_stop_d"] is not None and hd["primary_stop_d"] > 0.0:
                ratio = stop_d / hd["primary_stop_d"]
                if not (r_lo - 1e-12 <= ratio <= r_hi + 1e-12):
                    continue
            matched_head = hd
            break

        if matched_head is None:
            wave_seq_by_sym[sym] += 1
            wkey = "CW|%s|%s|%d|%d|W%05d" % (sym, cid, side, t_now, wave_seq_by_sym[sym])
            matched_head = {
                "causal_wave_key": wkey,
                "primary_event_uid": str(sig["event_uid"]),
                "primary_ts": t_now,
                "primary_tf": tf_str,
                "primary_tf_sec": tf_sec,
                "primary_stop_d": stop_d,
                "episode_end_ts": t_now + episode_horizon_bars * tf_sec,
                "last_ts": t_now,
                "member_count": 1,
            }
            active_heads[key].append(matched_head)
            is_primary = True
        else:
            matched_head["last_ts"] = t_now
            matched_head["member_count"] += 1
            is_primary = False

        assignments.append(
            {
                "event_uid": str(sig["event_uid"]),
                "symbol": sym,
                "contract_id": cid,
                "timeframe": tf_str,
                "side": side,
                "signal_close_ts": t_now,
                "natural_wave_id": str(sig.get("natural_wave_id") or ""),
                "causal_wave_key": matched_head["causal_wave_key"],
                "primary_event_uid": matched_head["primary_event_uid"],
                "is_causal_wave_primary": is_primary,
                "causal_wave_seq_in_wave": matched_head["member_count"],
                "episode_end_ts": matched_head["episode_end_ts"],
            }
        )

    return assignments


def compute_posthoc_merged_wave_keys(
    assignments: Sequence[Dict[str, Any]],
    *,
    bridge_gap_sec: int = 86400,
) -> Dict[str, str]:
    """Offline-only post-hoc wave clustering (merges adjacent same-symbol same-side waves within 24h
    using full-series lookahead). STRICTLY FORBIDDEN in online execution; used ONLY to prove
    causal vs post-hoc divergence in `evidence/causal_wave_map.json`.
    """
    by_key: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = defaultdict(list)
    for a in assignments:
        by_key[(a["symbol"], a["contract_id"], int(a["side"]))].append(a)
    out: Dict[str, str] = {}
    for (sym, cid, side), rows in sorted(by_key.items()):
        rows_s = sorted(rows, key=lambda r: (int(r["signal_close_ts"]), r["event_uid"]))
        grp_idx = 0
        prev_ts: Optional[int] = None
        for r in rows_s:
            ts = int(r["signal_close_ts"])
            if prev_ts is None or (ts - prev_ts) > bridge_gap_sec:
                grp_idx += 1
            out[r["event_uid"]] = "PH|%s|%s|%d|G%05d" % (sym, cid, side, grp_idx)
            prev_ts = ts
    return out


def verify_causal_prefix_invariance(
    signals: Sequence[Dict[str, Any]],
    *,
    split_ts: int,
) -> Dict[str, Any]:
    """Prove online causal wave assignment is 100% prefix-invariant when future events (`> split_ts`)
    are appended, mutated, or deleted (`D1.2 §3.1 & EV30`).
    """
    prefix_only = [s for s in signals if int(s["signal_close_ts"]) <= int(split_ts)]
    a_full = assign_causal_online_wave_keys(signals)
    a_pref = assign_causal_online_wave_keys(prefix_only)
    full_prefix_map = {x["event_uid"]: x["causal_wave_key"] for x in a_full if int(x["signal_close_ts"]) <= int(split_ts)}
    pref_map = {x["event_uid"]: x["causal_wave_key"] for x in a_pref}
    mismatches = [uid for uid in sorted(pref_map.keys()) if full_prefix_map.get(uid) != pref_map[uid]]
    return {
        "split_ts": int(split_ts),
        "prefix_events_checked": len(pref_map),
        "future_events_present_in_full": len(signals) - len(prefix_only),
        "mismatches_count": len(mismatches),
        "prefix_invariant": len(mismatches) == 0 and len(pref_map) > 0,
    }
