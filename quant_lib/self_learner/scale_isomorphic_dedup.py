"""Causal Cross-Timeframe Scale-Isomorphic Physical Wave Deduplication Lock.

Merges multi-timeframe / multi-gear signals describing the same underlying physical price wave
(e.g. `30m MA(10,20,35)` vs `60m MA(5,10,20)`) under strict bar-close causality (`D-75`, zero clock),
anchor-locked cluster bounds (zero transitive scale/time drift), and input-order invariance.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from .exit_learner import normalize_underlying_symbol

_TF_UNIT_MINUTES: dict[str, int] = {"m": 1, "h": 60, "d": 1440, "w": 10080}


@dataclass(frozen=True)
class WaveClusterAssignment:
    wave_cluster_id: int
    is_cluster_primary: bool
    dedup_reason: str
    tf_minutes: int
    physical_slow_min: int


def parse_timeframe_minutes(tf: str | int | float | None) -> int:
    """Convert timeframe token (`'5m'`, `'30m'`, `'60m'`, `'1h'`, `'H4'`, `'240m'`, `'1d'`, or minutes) to minutes."""
    if tf is None:
        return 0
    if isinstance(tf, (int, float)):
        return max(0, int(round(float(tf))))
    s = str(tf).strip().lower()
    if not s:
        return 0
    if s.isdigit():
        return int(s)
    if s[0] in _TF_UNIT_MINUTES and s[1:].isdigit():  # MT4 style e.g. 'M30', 'H1', 'H4', 'D1'
        return int(s[1:]) * _TF_UNIT_MINUTES[s[0]]
    if s[-1] in _TF_UNIT_MINUTES and s[:-1].isdigit():
        return int(s[:-1]) * _TF_UNIT_MINUTES[s[-1]]
    return 0


def are_signals_scale_isomorphic(
    tf_min_a: int,
    slow_a: int,
    close_ts_a: int,
    tf_min_b: int,
    slow_b: int,
    close_ts_b: int,
    *,
    scale_ratio_range: tuple[float, float] = (0.5, 2.0),
    time_window_mult: float = 2.0,
) -> bool:
    """True iff two same-symbol same-direction signals share equivalent slow-MA scale and overlapping trigger window."""
    if tf_min_a <= 0 or tf_min_b <= 0 or slow_a <= 0 or slow_b <= 0:
        return False
    ratio = float(tf_min_a * slow_a) / float(tf_min_b * slow_b)
    lo_r, hi_r = float(scale_ratio_range[0]), float(scale_ratio_range[1])
    if not (lo_r - 1e-12 <= ratio <= hi_r + 1e-12):
        return False
    max_dt_sec = float(time_window_mult) * float(max(tf_min_a, tf_min_b) * 60)
    return abs(int(close_ts_a) - int(close_ts_b)) <= max_dt_sec + 1e-9


def assign_causal_wave_clusters(
    signals: Sequence[Any],
    *,
    scale_ratio_range: tuple[float, float] = (0.5, 2.0),
    time_window_mult: float = 2.0,
    min_stop_ticks: float = 10.0,
) -> list[WaveClusterAssignment]:
    """Assign causal `wave_cluster_id` and select micro-stop primary entry per physical wave (zero look-ahead)."""
    n = len(signals)
    if n == 0:
        return []

    meta: list[tuple[str, int, int, int, int, float | None, float, float]] = []
    for sig in signals:
        sym = normalize_underlying_symbol(getattr(sig, "contract_code", None) or getattr(sig, "symbol", ""))
        sgn = int(getattr(sig, "direction", 0))
        t_close = int(getattr(sig, "decision_close_ts", getattr(sig, "entry_ts", 0)))
        tf_m = parse_timeframe_minutes(getattr(sig, "timeframe", ""))
        fms = getattr(sig, "ma_fms", (10, 20, 35)) or (10, 20, 35)
        slow_p = int(fms[2]) if len(fms) >= 3 else 35
        st_ticks = getattr(sig, "initial_stop_ticks", None)
        st_val = float(st_ticks) if st_ticks is not None else None
        risk_sig = float(getattr(sig, "initial_risk_sigma", 1.0))
        score = float(getattr(sig, "entry_edge_score", 0.0))
        meta.append((sym, sgn, t_close, tf_m, slow_p, st_val, risk_sig, score))

    def _pref_key(i: int) -> tuple[int, int, float, int, float, int]:
        _, _, _, tf_m, slow_p, st_val, r_sig, sc = meta[i]
        stop_ok = 0 if (st_val is None or st_val >= float(min_stop_ticks) - 1e-12) else 1
        tf_rank = tf_m if tf_m > 0 else 10**9
        tight_rank = st_val if st_val is not None else r_sig
        return (stop_ok, tf_rank, tight_rank, slow_p, -sc, i)

    order = sorted(range(n), key=lambda i: (meta[i][2], meta[i][0], meta[i][1]) + _pref_key(i))
    out: list[WaveClusterAssignment | None] = [None] * n
    anchors: dict[tuple[str, int], list[tuple[int, int, int, int]]] = {}  # (sym, sgn) -> [(t_close, tf_m, slow_p, cid)]
    max_tf_by_key: dict[tuple[str, int], int] = {}
    next_cid = 1

    p = 0
    while p < n:
        sym, sgn, t_close, _, _, _, _, _ = meta[order[p]]
        q = p + 1
        while q < n and meta[order[q]][2] == t_close and meta[order[q]][0] == sym and meta[order[q]][1] == sgn:
            q += 1
        batch = order[p:q]  # Already ordered by micro-stop preference `_pref_key`!
        key = (sym, sgn)
        prior_anchors = anchors.setdefault(key, [])
        max_prior_tf = max_tf_by_key.get(key, 0)
        intra_anchors: list[tuple[int, int, int, int]] = []

        for orig_i in batch:
            _, _, tc, tf_m, slow_p, _, _, _ = meta[orig_i]
            phys_s = tf_m * slow_p
            matched_prior = 0
            if tf_m > 0 and prior_anchors:
                max_possible_dt = float(time_window_mult) * float(max(tf_m, max_prior_tf) * 60) + 1e-9
                for a_tc, a_tf, a_slow, a_cid in reversed(prior_anchors):
                    if tc - a_tc > max_possible_dt:
                        break
                    if are_signals_scale_isomorphic(
                        tf_m, slow_p, tc, a_tf, a_slow, a_tc,
                        scale_ratio_range=scale_ratio_range, time_window_mult=time_window_mult,
                    ):
                        matched_prior = a_cid
                        break
            if matched_prior > 0:
                out[orig_i] = WaveClusterAssignment(matched_prior, False, "lagged_same_wave_duplicate", tf_m, phys_s)
                continue

            matched_intra = 0
            if tf_m > 0:
                for a_tc, a_tf, a_slow, a_cid in intra_anchors:
                    if are_signals_scale_isomorphic(
                        tf_m, slow_p, tc, a_tf, a_slow, a_tc,
                        scale_ratio_range=scale_ratio_range, time_window_mult=time_window_mult,
                    ):
                        matched_intra = a_cid
                        break
            if matched_intra > 0:
                out[orig_i] = WaveClusterAssignment(matched_intra, False, "intra_close_suboptimal_scale", tf_m, phys_s)
            else:
                cid = next_cid
                next_cid += 1
                out[orig_i] = WaveClusterAssignment(cid, True, "primary", tf_m, phys_s)
                if tf_m > 0:
                    intra_anchors.append((tc, tf_m, slow_p, cid))
                    if tf_m > max_prior_tf:
                        max_prior_tf = tf_m

        if intra_anchors:
            prior_anchors.extend(intra_anchors)
            max_tf_by_key[key] = max_prior_tf
        p = q

    return [a for a in out if a is not None]
