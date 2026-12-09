"""Cross-Timeframe Scale-Isomorphic Mapping & Physical Wave Cluster Deduplication (`scale_isomorphic_dedup.py`, v6.1).

Directly reuses the audited causal deduplication core from `quant_lib.self_learner.scale_isomorphic_dedup`
and adds Section 3 helpers:
- `physical_span_tuple(timeframe, fms)` -> `(TF_min * f, TF_min * m, TF_min * s)`
- `aggregate_wave_cluster_means(assignments, values, timestamps)` -> independent `WaveCluster_id`
  cluster-mean series for unbiased WRC / SPA / bootstrap inference (no multi-TF degree-of-freedom inflation).
"""
from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from ..scale_isomorphic_dedup import (
    WaveClusterAssignment,
    are_signals_scale_isomorphic,
    assign_causal_wave_clusters,
    parse_timeframe_minutes,
)


def physical_span_tuple(timeframe: str | int | float, fms: Sequence[int]) -> tuple[int, int, int]:
    """Compute physical equivalent duration tuple `T_phys = (TF_min * f, TF_min * m, TF_min * s)`."""
    tf_m = parse_timeframe_minutes(timeframe)
    if len(fms) < 3:
        raise ValueError(f"Expected 3-tuple (f, m, s), got {fms!r}")
    return (tf_m * int(fms[0]), tf_m * int(fms[1]), tf_m * int(fms[2]))


def aggregate_wave_cluster_means(
    assignments: Sequence[WaveClusterAssignment],
    values: Sequence[float] | np.ndarray,
    close_ts: Sequence[int] | np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Collapse per-signal outcomes to unique `WaveCluster_id` means for WRC / SPA / paired bootstrap.

    Returns `(cluster_ids, cluster_mean_values, cluster_first_close_ts)` ordered by `cluster_first_close_ts`.
    """
    n = len(assignments)
    vals = np.asarray(values, dtype=np.float64)
    if vals.shape[0] != n:
        raise ValueError(f"Length mismatch: {n} assignments vs {vals.shape[0]} values")
    if n == 0:
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64), np.empty(0, dtype=np.int64)

    ts_arr = np.arange(n, dtype=np.int64) if close_ts is None else np.asarray(close_ts, dtype=np.int64)
    buckets: dict[int, list[float]] = {}
    ts_min: dict[int, int] = {}
    for a, v, t in zip(assignments, vals, ts_arr):
        cid = int(a.wave_cluster_id)
        buckets.setdefault(cid, []).append(float(v))
        if cid not in ts_min or int(t) < ts_min[cid]:
            ts_min[cid] = int(t)

    cids = sorted(buckets.keys(), key=lambda c: (ts_min[c], c))
    out_cids = np.array(cids, dtype=np.int64)
    out_means = np.array([float(np.mean(buckets[c])) for c in cids], dtype=np.float64)
    out_ts = np.array([ts_min[c] for c in cids], dtype=np.int64)
    return out_cids, out_means, out_ts


__all__ = [
    "WaveClusterAssignment",
    "parse_timeframe_minutes",
    "are_signals_scale_isomorphic",
    "assign_causal_wave_clusters",
    "physical_span_tuple",
    "aggregate_wave_cluster_means",
]
