"""Batch 1.5r2 D2.1 Branch 0 Single-Factor Ablation (V0-V5), W1 Linked Eval, Effective N Audit, & 3-Level Bootstrap.

Strict single-factor ladder (zero merged changes, zero post-hoc S0 tuning):
- V0 : Original Batch 1.5 triplets, 224D S1, uncentered, unstandardized (exact <1e-12 parity with D2_TRIPLET.json)
- V1a: Original triplets, 224D S1, centered on unsigned <=2019 rank_w256 mean
- V1b: Original triplets, 224D S1, centered on s_ref-aligned <=2019 rank_w256 mean (legal protocol bugfix)
- V2 : Original triplets, 224D S1, V1b centered + standardized by s_ref-aligned rank_w256 std (eps=1e-8)
- V3 : Original triplets, 64D S1 (tested pair (MA_p, MA_q) only), V1b centered + V2 standardized
- V4 : One-shot symmetric triplets (SEED=20261215, 50/50 Q balance per (pair,TF), L2<=0.15, |L2_qp-L2_qn|<=0.02,
       |g_P-g_Q|<=1, |g_N-g_Q|<=1), 224D S1 (V1b centered + V2 standardized)
- V5 : Same V4 symmetric triplets, 64D S1 (tested pair (MA_p, MA_q) only, V1b centered + V2 standardized)

Also evaluates on BOTH V0 and V4 cohorts:
- S0_terminal_83d_dir, S2_pretrained_M3 (3 seeds + mean), S3_pretrained_M3 (3 seeds + mean + V1b odd-16D check),
  S2/S3_init_M3, W1_full (W64/W128/W256), W1_no_order (W128), W1_ablate_B (W128), W1_block_B_only (W128),
  W1_pair_scoped (W128), and W1_no_order_pair_scoped (W128).

Exports cloud-recomputable anonymized proofs:
- recompute_evidence_r2/d2_triplets_v0_v5_proof.parquet
- recompute_evidence_r2/d2_rank4096_m3_embeddings.npz
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch

from ..batch1 import arm_worker_r4 as w
from ..batch1.diagnostics_temporal_r4 import (
    confirmed_turn_pos,
    discover_pretrained_arm_dirs,
    load_verified_model,
)
from ..batch15.d2_process_and_geometry import (
    A2_PAIRS,
    MIN_TURN_GAP,
    NON_OVERLAP_BARS,
    SEEDS,
    TARGET_TRIPLETS_PER_PAIR,
    TERMINAL_L2_LIMIT,
    W1_WINDOWS,
    _cosine_dist_batch,
    _direction_unify_r4_bar,
    _empirical_quantiles_01,
    _match_disjoint_triplets,
    _unit_rows,
)
from ..batch15.isolated_data import (
    CUTOFF_2020_SHANGHAI,
    load_private_r4_mapping_guarded,
    read_package_parquet_guarded,
)
from ..batch15.w1_grammar import (
    BLOCK_F_HORIZONS,
    MA_POOL_W1,
    RAIL_PAIRS,
    W1_SCHEMA,
    compute_s_ref_from_r4_features,
    compute_w1_series_base,
    extract_w1_at_bar,
    w1_rows_to_matrix,
)
from .common_r2 import (
    B1_OUT,
    B15_OUT,
    OUT_R2,
    RECOMPUTE_DIR_R2,
    ROOT,
    SEED_R2,
    append_ledger_r2,
    enforce_cpu_only_and_isolate_logs,
    record_data_access_r2,
    sha256_file,
    write_json,
)

V4_L2_LIMIT = 0.15
V4_L2_DIFF_LIMIT = 0.02
V4_GAP_DIFF_LIMIT = 1
V4_HARD_STOP_MIN_PAIR = 600
V4_TARGET_PER_PAIR = 1200
BOOT_DRAWS_R2 = 2000
RANDOM_SEED_B15 = 20261214

MA_TO_SLICE_IDX = {p: i for i, p in enumerate(MA_POOL_W1)}


def _hash12(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def deterministic_boot_seed(cohort: str, space: str, kind: str = "win") -> int:
    """Order-independent deterministic 32-bit seed shared between producer and cloud verifier."""
    h = hashlib.sha256(f"{SEED_R2}|{cohort}|{space}|{kind}".encode("utf-8")).digest()
    return int.from_bytes(h[:4], "little")


def get_w1_pair_scoped_columns(p_ma: int, q_ma: int, *, include_order_and_timing: bool) -> list[str]:
    """Deterministic frozen pair-scoped W1 column list for (p_ma, q_ma)."""
    cols: list[str] = []
    for m in (p_ma, q_ma):
        cols.extend([f"a_vcur_{m}", f"a_accel2b_{m}", f"a_accel_state_{m}"])
    if (p_ma, q_ma) == (5, 10):
        cols.extend(W1_SCHEMA["block_a_subwave"])
    if (p_ma, q_ma) in RAIL_PAIRS:
        pre = f"rail_{p_ma}_{q_ma}"
        cols.extend([c for c in W1_SCHEMA["block_c_rail"] if c.startswith(pre + "_")])
    if {p_ma, q_ma}.issubset({5, 10, 20}):
        cols.extend([c for c in W1_SCHEMA["block_d_fan"] if c.startswith("fan_short_")])
    if {p_ma, q_ma}.issubset({20, 60, 120}):
        cols.extend([c for c in W1_SCHEMA["block_d_fan"] if c.startswith("fan_long_")])
    for m in (p_ma, q_ma):
        for k in BLOCK_F_HORIZONS:
            if k < m:
                cols.extend([f"f_prob_{m}_{k}", f"f_tdm_{m}_{k}", f"f_relief_{m}_{k}"])
    if include_order_and_timing:
        for m in (p_ma, q_ma):
            cols.extend([
                f"a_turn_conf_{m}",
                f"a_onset_age_{m}",
                f"a_confirm_age_{m}",
                f"a_impulse_{m}",
                f"a_pre_slope_{m}",
            ])
        cols.extend([f"b_dtau_{p_ma}_{q_ma}", f"b_order_sign_{p_ma}_{q_ma}"])
    return cols


def get_w1_ablate_b_columns() -> list[str]:
    b_set = set(W1_SCHEMA["block_b_order"])
    return [c for c in W1_SCHEMA["w1_full"] if c not in b_set]


def match_symmetric_disjoint_triplets_v4(
    cands: list[dict[str, Any]],
    qvecs: np.ndarray,
    *,
    l2_limit: float = V4_L2_LIMIT,
    l2_diff_limit: float = V4_L2_DIFF_LIMIT,
    gap_diff_limit: int = V4_GAP_DIFF_LIMIT,
    target: int = V4_TARGET_PER_PAIR,
    seed: int = SEED_R2,
) -> tuple[list[tuple[int, int, int, float, float, int, int, bool]], dict[str, Any]]:
    """One-shot symmetric disjoint (Q, P, N) matcher with exact 50/50 Query balance per (pair, TF).

    NEVER tune parameters after viewing S0.
    Each committed round in a TF adds ONE triplet with Q in p_first AND ONE triplet with Q in q_first,
    guaranteeing exact 1:1 balance inside every (pair, TF) stratum with zero unilateral backfill.
    """
    rng = np.random.default_rng(seed)
    pool_a_by_tf: dict[str, list[int]] = defaultdict(list)
    pool_b_by_tf: dict[str, list[int]] = defaultdict(list)
    for i, c in enumerate(cands):
        if c["is_p_first"]:
            pool_a_by_tf[c["timeframe"]].append(i)
        else:
            pool_b_by_tf[c["timeframe"]].append(i)

    tfs = sorted(set(pool_a_by_tf.keys()) | set(pool_b_by_tf.keys()))
    used = np.zeros(len(cands), dtype=bool)
    triplets: list[tuple[int, int, int, float, float, int, int, bool]] = []
    fail_reasons: dict[str, int] = defaultdict(int)
    tf_counts: dict[str, dict[str, int]] = {tf: {"q_p_first": 0, "q_q_first": 0} for tf in tfs}

    tf_state: dict[str, dict[str, Any]] = {}
    for tf in tfs:
        ia = np.asarray(pool_a_by_tf[tf], dtype=np.int64)
        ib = np.asarray(pool_b_by_tf[tf], dtype=np.int64)
        rng.shuffle(ia)
        rng.shuffle(ib)
        tf_state[tf] = {
            "ia": ia,
            "ib": ib,
            "qa": qvecs[ia],
            "qb": qvecs[ib],
            "sa": np.array([cands[k]["symbol"] for k in ia]),
            "sb": np.array([cands[k]["symbol"] for k in ib]),
            "ga": np.array([cands[k]["abs_gap"] for k in ia], dtype=np.int32),
            "gb": np.array([cands[k]["abs_gap"] for k in ib], dtype=np.int32),
            "cur_a": 0,
            "cur_b": 0,
        }

    def _find_one(st: dict[str, Any], q_from_a: bool, used_mask: np.ndarray) -> tuple[int, int, int, float, float, int, int, bool] | None:
        if q_from_a:
            cur_k, idx_same, q_same, s_same, g_same = "cur_a", st["ia"], st["qa"], st["sa"], st["ga"]
            idx_opp, q_opp, s_opp, g_opp = st["ib"], st["qb"], st["sb"], st["gb"]
        else:
            cur_k, idx_same, q_same, s_same, g_same = "cur_b", st["ib"], st["qb"], st["sb"], st["gb"]
            idx_opp, q_opp, s_opp, g_opp = st["ia"], st["qa"], st["sa"], st["ga"]

        while st[cur_k] < len(idx_same):
            pos_q = st[cur_k]
            st[cur_k] += 1
            iq = int(idx_same[pos_q])
            if used_mask[iq]:
                continue
            vq = q_same[pos_q]
            sq = s_same[pos_q]
            gq = int(g_same[pos_q])

            avail_p = (~used_mask[idx_same]) & (s_same != sq) & (np.abs(g_same - gq) <= gap_diff_limit)
            if not np.any(avail_p):
                fail_reasons["no_P_within_gap_and_cross_sym"] += 1
                continue
            p_cand_loc = np.flatnonzero(avail_p)
            dp = np.linalg.norm(q_same[p_cand_loc] - vq[None, :], axis=1)
            ok_p = dp <= l2_limit
            if not np.any(ok_p):
                fail_reasons["no_P_within_L2_015"] += 1
                continue
            p_loc = p_cand_loc[ok_p]
            dp = dp[ok_p]
            gp = g_same[p_loc]

            avail_n = (~used_mask[idx_opp]) & (s_opp != sq) & (np.abs(g_opp - gq) <= gap_diff_limit)
            if not np.any(avail_n):
                fail_reasons["no_N_within_gap_and_cross_sym"] += 1
                continue
            n_cand_loc = np.flatnonzero(avail_n)
            dn = np.linalg.norm(q_opp[n_cand_loc] - vq[None, :], axis=1)
            ok_n = dn <= l2_limit
            if not np.any(ok_n):
                fail_reasons["no_N_within_L2_015"] += 1
                continue
            n_loc = n_cand_loc[ok_n]
            dn = dn[ok_n]
            gn = g_opp[n_loc]

            # Dual-end symmetric caliper: |L2(Q,P) - L2(Q,N)| <= 0.02; minimize diff_l2 + 0.01 * |g_P - g_N|
            diff_l2 = np.abs(dp[:, None] - dn[None, :])
            valid_pair = diff_l2 <= l2_diff_limit
            if not np.any(valid_pair):
                fail_reasons["no_PN_within_L2_diff_002"] += 1
                continue
            score = np.where(valid_pair, diff_l2 + 0.01 * np.abs(gp[:, None] - gn[None, :]), np.inf)
            flat_best = int(np.argmin(score))
            bi, bj = divmod(flat_best, len(n_loc))
            ip = int(idx_same[p_loc[bi]])
            in_ = int(idx_opp[n_loc[bj]])
            return (
                iq,
                ip,
                in_,
                float(dp[bi]),
                float(dn[bj]),
                abs(int(gp[bi]) - gq),
                abs(int(gn[bj]) - gq),
                bool(q_from_a),
            )
        return None

    active_tfs = [tf for tf in tfs if len(tf_state[tf]["ia"]) >= 3 and len(tf_state[tf]["ib"]) >= 3]
    while active_tfs and len(triplets) + 2 <= target:
        next_active = []
        for tf in active_tfs:
            if len(triplets) + 2 > target:
                break
            st = tf_state[tf]
            trip_a = _find_one(st, True, used)
            if trip_a is None:
                continue
            # Tentatively mark trip_a endpoints used so trip_b is strictly disjoint
            used[trip_a[0]] = True
            used[trip_a[1]] = True
            used[trip_a[2]] = True
            trip_b = _find_one(st, False, used)
            if trip_b is None:
                # Roll back trip_a to preserve exact 50/50 balance inside this (pair, TF) stratum
                used[trip_a[0]] = False
                used[trip_a[1]] = False
                used[trip_a[2]] = False
                fail_reasons["rolled_back_unpaired_side_balance"] += 1
                continue
            used[trip_b[0]] = True
            used[trip_b[1]] = True
            used[trip_b[2]] = True
            triplets.append(trip_a)
            triplets.append(trip_b)
            tf_counts[tf]["q_p_first"] += 1
            tf_counts[tf]["q_q_first"] += 1
            if st["cur_a"] < len(st["ia"]) and st["cur_b"] < len(st["ib"]):
                next_active.append(tf)
        active_tfs = next_active

    n_q_a = sum(1 for t in triplets if t[7])
    n_q_b = sum(1 for t in triplets if not t[7])
    l2_diffs = [abs(t[3] - t[4]) for t in triplets]
    stats = {
        "n_pool_total": len(cands),
        "n_pool_p_first": sum(len(v) for v in pool_a_by_tf.values()),
        "n_pool_q_first": sum(len(v) for v in pool_b_by_tf.values()),
        "n_triplets_matched": len(triplets),
        "n_q_p_first": n_q_a,
        "n_q_q_first": n_q_b,
        "exact_50_50_balance_overall": bool(n_q_a == n_q_b),
        "exact_50_50_balance_per_tf": bool(all(v["q_p_first"] == v["q_q_first"] for v in tf_counts.values())),
        "per_tf_counts": tf_counts,
        "n_unique_windows_used": int(used.sum()),
        "strict_disjoint_3x_check": bool(int(used.sum()) == 3 * len(triplets)),
        "target_met_ge_1000": bool(len(triplets) >= 1000),
        "above_hard_stop_600": bool(len(triplets) >= V4_HARD_STOP_MIN_PAIR),
        "mean_l2_qp": float(np.mean([t[3] for t in triplets])) if triplets else math.nan,
        "mean_l2_qn": float(np.mean([t[4] for t in triplets])) if triplets else math.nan,
        "max_l2_qp": float(np.max([t[3] for t in triplets])) if triplets else math.nan,
        "max_l2_qn": float(np.max([t[4] for t in triplets])) if triplets else math.nan,
        "mean_abs_l2_diff_qp_qn": float(np.mean(l2_diffs)) if l2_diffs else math.nan,
        "max_abs_l2_diff_qp_qn": float(np.max(l2_diffs)) if l2_diffs else math.nan,
        "mean_abs_gap_diff_qp": float(np.mean([t[5] for t in triplets])) if triplets else math.nan,
        "mean_abs_gap_diff_qn": float(np.mean([t[6] for t in triplets])) if triplets else math.nan,
        "max_abs_gap_diff_qp": int(max([t[5] for t in triplets], default=0)),
        "max_abs_gap_diff_qn": int(max([t[6] for t in triplets], default=0)),
        "unmatched_query_reasons": dict(fail_reasons),
    }
    return triplets, stats


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra

    def n_components(self) -> int:
        return len({self.find(i) for i in range(len(self.parent))})


def _interval_overlap_components(
    intervals: list[tuple[int, int, int]],
    *,
    min_iou: float = 0.0,
) -> int:
    """Count connected components of intervals (node_id, start_ts, end_ts) within one group.

    Uses sorted sweep-line (exact for both intersection>0 and IoU>=min_iou).
    """
    if not intervals:
        return 0
    m = len(intervals)
    uf = _UnionFind(m)
    order = sorted(range(m), key=lambda i: (intervals[i][1], intervals[i][2]))
    active: list[tuple[int, int, int]] = []  # (local_idx, start_ts, end_ts)
    for idx in order:
        _, s_cur, e_cur = intervals[idx]
        next_active = []
        for a_idx, s_a, e_a in active:
            if e_a >= s_cur:
                next_active.append((a_idx, s_a, e_a))
                if min_iou <= 0.0:
                    uf.union(a_idx, idx)
                else:
                    inter = min(e_a, e_cur) - max(s_a, s_cur)
                    union_len = max(e_a, e_cur) - min(s_a, s_cur)
                    if union_len > 0 and (float(inter) / float(union_len)) >= min_iou - 1e-12:
                        uf.union(a_idx, idx)
        next_active.append((idx, s_cur, e_cur))
        active = next_active
    return uf.n_components()


def compute_effective_n_5dim(df_cohort: pd.DataFrame) -> dict[str, Any]:
    """Pure 5-dimensional effective sample size audit (executable identically locally and in clean cloud export)."""
    n_trip = int(len(df_cohort))
    # Collect all 3*N endpoint occurrences (triplet_row_idx, role, fi, bar_idx, sym_hash, tf, win_start, win_end, win_hash)
    endpoints: list[tuple[int, str, int, int, str, str, int, int, str]] = []
    for ti, row in enumerate(df_cohort.itertuples(index=False)):
        endpoints.append((ti, "Q", int(row.q_fi), int(row.q_bar_idx), str(row.q_sym_hash), str(row.timeframe), int(row.q_win_start_ts), int(row.q_win_end_ts), str(row.q_win_hash)))
        endpoints.append((ti, "P", int(row.p_fi), int(row.p_bar_idx), str(row.p_sym_hash), str(row.timeframe), int(row.p_win_start_ts), int(row.p_win_end_ts), str(row.p_win_hash)))
        endpoints.append((ti, "N", int(row.n_fi), int(row.n_bar_idx), str(row.n_sym_hash), str(row.timeframe), int(row.n_win_start_ts), int(row.n_win_end_ts), str(row.n_win_hash)))

    # Dim 1: Nominal counts & unique windows
    uniq_win_hashes = sorted({ep[8] for ep in endpoints})
    per_pair_nom = {str(pk): int(cnt) for pk, cnt in df_cohort.groupby("pair").size().items()}

    # Dim 2: Same (symbol, timeframe) W128 (<128 bars) & W256 (<256 bars) connected components
    by_fi: dict[int, list[tuple[int, int, int]]] = defaultdict(list)  # fi -> [(ep_idx, bar_idx, triplet_idx)]
    for ep_i, ep in enumerate(endpoints):
        by_fi[ep[2]].append((ep_i, ep[3], ep[0]))

    def _bar_overlap_counts(thresh: int) -> dict[str, Any]:
        uf_ep = _UnionFind(len(endpoints))
        uf_tr = _UnionFind(n_trip)
        n_overlap_ep_pairs = 0
        for fi, items in by_fi.items():
            items_s = sorted(items, key=lambda x: x[1])
            for k in range(1, len(items_s)):
                prev_ep, prev_b, prev_t = items_s[k - 1]
                cur_ep, cur_b, cur_t = items_s[k]
                if cur_b - prev_b < thresh:
                    uf_ep.union(prev_ep, cur_ep)
                    uf_tr.union(prev_t, cur_t)
                    n_overlap_ep_pairs += 1
        ep_comps = uf_ep.n_components()
        tr_comps = uf_tr.n_components()
        return {
            "endpoint_independent_clusters": int(ep_comps),
            "endpoint_overlap_fraction": float(1.0 - ep_comps / max(len(endpoints), 1)),
            "triplet_independent_clusters": int(tr_comps),
            "adjacent_overlaps_detected": int(n_overlap_ep_pairs),
        }

    dim2_w128 = _bar_overlap_counts(128)
    dim2_w256 = _bar_overlap_counts(256)

    # Dim 3: Cross-pair same (symbol, timeframe) physical interval [win_start_ts, win_end_ts] clusters
    # Deduplicate to unique endpoint windows first so we measure physical wave clusters cleanly
    uniq_ep_map: dict[str, tuple[int, str, str, int, int]] = {}
    for ep in endpoints:
        if ep[8] not in uniq_ep_map:
            uniq_ep_map[ep[8]] = (ep[2], ep[4], ep[5], ep[6], ep[7])
    by_fi_iv: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    by_sym_iv: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
    for uid_i, (_, (fi, sym_h, tf, ws, we)) in enumerate(sorted(uniq_ep_map.items())):
        by_fi_iv[fi].append((uid_i, ws, we))
        by_sym_iv[sym_h].append((uid_i, ws, we))

    dim3_any = sum(_interval_overlap_components(v, min_iou=0.0) for v in by_fi_iv.values())
    dim3_iou25 = sum(_interval_overlap_components(v, min_iou=0.25) for v in by_fi_iv.values())

    # Dim 4: Same symbol cross-timeframe physical interval overlap clusters
    dim4_any = sum(_interval_overlap_components(v, min_iou=0.0) for v in by_sym_iv.values())
    dim4_iou25 = sum(_interval_overlap_components(v, min_iou=0.25) for v in by_sym_iv.values())

    # Also compute triplet-level Q-only cross-pair and cross-TF natural wave clusters
    q_by_fi: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    q_by_sym: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
    for ti, row in enumerate(df_cohort.itertuples(index=False)):
        q_by_fi[int(row.q_fi)].append((ti, int(row.q_win_start_ts), int(row.q_win_end_ts)))
        q_by_sym[str(row.q_sym_hash)].append((ti, int(row.q_win_start_ts), int(row.q_win_end_ts)))
    q_dim3_any = sum(_interval_overlap_components(v, min_iou=0.0) for v in q_by_fi.values())
    q_dim3_iou25 = sum(_interval_overlap_components(v, min_iou=0.25) for v in q_by_fi.values())
    q_dim4_any = sum(_interval_overlap_components(v, min_iou=0.0) for v in q_by_sym.values())
    q_dim4_iou25 = sum(_interval_overlap_components(v, min_iou=0.25) for v in q_by_sym.values())

    # Dim 5: Unique (symbol, 30d_block) & global 30d_calendar_block counts
    uniq_sym_blk_q = int(df_cohort["sym_blk_q"].nunique())
    uniq_sym_blk_all = len(
        set(df_cohort["sym_blk_q"].tolist())
        | set(df_cohort["sym_blk_p"].tolist())
        | set(df_cohort["sym_blk_n"].tolist())
    )
    uniq_cal_blk_max = int(df_cohort["cal_blk_max"].nunique())
    uniq_cal_blk_all = len(
        {int(t) // (30 * 86400) for t in df_cohort["q_win_end_ts"].tolist()}
        | {int(t) // (30 * 86400) for t in df_cohort["p_win_end_ts"].tolist()}
        | {int(t) // (30 * 86400) for t in df_cohort["n_win_end_ts"].tolist()}
    )

    return {
        "dim1_nominal": {
            "n_triplets_total": n_trip,
            "per_pair_triplets": per_pair_nom,
            "n_endpoint_slots_3x": 3 * n_trip,
            "n_unique_endpoint_windows_global": len(uniq_win_hashes),
            "cross_pair_window_reuse_count": 3 * n_trip - len(uniq_win_hashes),
        },
        "dim2_within_series_bar_overlap": {
            "W128_lt_128_bars": dim2_w128,
            "W256_lt_256_bars": dim2_w256,
        },
        "dim3_cross_pair_same_sym_tf_interval_overlap": {
            "all_unique_endpoints_any_inter_clusters": int(dim3_any),
            "all_unique_endpoints_iou_ge_025_clusters": int(dim3_iou25),
            "query_only_any_inter_clusters": int(q_dim3_any),
            "query_only_iou_ge_025_clusters": int(q_dim3_iou25),
        },
        "dim4_cross_tf_same_symbol_interval_overlap": {
            "all_unique_endpoints_any_inter_clusters": int(dim4_any),
            "all_unique_endpoints_iou_ge_025_clusters": int(dim4_iou25),
            "query_only_any_inter_clusters": int(q_dim4_any),
            "query_only_iou_ge_025_clusters": int(q_dim4_iou25),
        },
        "dim5_block_clusters": {
            "unique_sym_30d_blocks_Q": uniq_sym_blk_q,
            "unique_sym_30d_blocks_QPN_union": int(uniq_sym_blk_all),
            "unique_global_30d_calendar_blocks_max_ts": uniq_cal_blk_max,
            "unique_global_30d_calendar_blocks_QPN_union": int(uniq_cal_blk_all),
        },
    }


def bootstrap_macro_3levels(
    df_cohort: pd.DataFrame,
    val_col_by_row: np.ndarray,
    *,
    draws: int = BOOT_DRAWS_R2,
    seed: int = SEED_R2,
) -> dict[str, Any]:
    """Compute equal-weight 4-pair macro mean with ALL 3 cluster-robust Bootstrap CIs + conservative envelope.

    1. BS_Q_SYM30D      : single-end (symbol_Q, 30d_block_Q) cluster resampling (legacy comparability)
    2. BS_3WAY_SYM30D   : 3-way Rademacher wild cluster multiplier bootstrap across S_i = {blk_Q, blk_P, blk_N}
                          (exact PSD multi-way cluster variance accounting for Q, P, N sharing across pairs)
    3. BS_GLOBAL_CAL30D : global 30-day calendar-block resampling on max(ts_Q, ts_P, ts_N) // (30*86400)
                          (cross-symbol macro regime resonance robust)
    """
    pairs = sorted(df_cohort["pair"].unique().tolist())
    n_pairs = len(pairs)
    pair_arr = df_cohort["pair"].to_numpy()
    pair_indices = {pk: np.flatnonzero(pair_arr == pk) for pk in pairs}
    per_pair_means = {pk: float(np.mean(val_col_by_row[ix])) for pk, ix in pair_indices.items()}
    obs_macro = float(np.mean(list(per_pair_means.values())))

    # --- Level 1: BS_Q_SYM30D ---
    cl_q = df_cohort["sym_blk_q"].to_numpy()
    uniq_q = sorted(set(cl_q.tolist()))
    q_to_id = {c: i for i, c in enumerate(uniq_q)}
    n_cq = len(uniq_q)
    q_pair_sum = np.zeros((n_pairs, n_cq), dtype=np.float64)
    q_pair_cnt = np.zeros((n_pairs, n_cq), dtype=np.float64)
    for pi, pk in enumerate(pairs):
        ix = pair_indices[pk]
        cids = np.array([q_to_id[c] for c in cl_q[ix]], dtype=np.int64)
        np.add.at(q_pair_sum[pi], cids, val_col_by_row[ix])
        np.add.at(q_pair_cnt[pi], cids, 1.0)

    rng1 = np.random.default_rng(seed + 101)
    boot_q = np.empty(draws, dtype=np.float64)
    for b in range(draws):
        picks = rng1.integers(0, n_cq, size=n_cq)
        mult = np.bincount(picks, minlength=n_cq).astype(np.float64)
        s = q_pair_sum @ mult
        c = q_pair_cnt @ mult
        ok = c > 0
        boot_q[b] = float(np.mean(s[ok] / c[ok]))
    ci_q = [float(v) for v in np.quantile(boot_q, [0.025, 0.975])]

    # --- Level 2: BS_3WAY_SYM30D (3-way Rademacher wild cluster multiplier over unique {blk_Q, blk_P, blk_N}) ---
    bq_list = df_cohort["sym_blk_q"].tolist()
    bp_list = df_cohort["sym_blk_p"].tolist()
    bn_list = df_cohort["sym_blk_n"].tolist()
    uniq_3 = sorted(set(bq_list) | set(bp_list) | set(bn_list))
    u3_to_id = {c: i for i, c in enumerate(uniq_3)}
    n_c3 = len(uniq_3)
    # Cluster score vector: S_u = sum_{i: u in {blk_Q, blk_P, blk_N}} (r_i / (n_pairs * n_pair(i)))
    cluster_scores = np.zeros(n_c3, dtype=np.float64)
    for pk in pairs:
        ix = pair_indices[pk]
        mu_pk = per_pair_means[pk]
        denom = float(n_pairs * len(ix))
        for r_i in ix.tolist():
            contrib = (float(val_col_by_row[r_i]) - mu_pk) / denom
            for cid_str in {bq_list[r_i], bp_list[r_i], bn_list[r_i]}:
                cluster_scores[u3_to_id[cid_str]] += contrib
    rng2 = np.random.default_rng(seed + 202)
    # Vectorized 2000 Rademacher multiplier draws: T* = obs_macro + G @ cluster_scores
    g_mat = rng2.choice(np.array([-1.0, 1.0]), size=(draws, n_c3))
    boot_3way = obs_macro + g_mat @ cluster_scores
    ci_3way = [float(v) for v in np.quantile(boot_3way, [0.025, 0.975])]
    se_3way_analytic = float(np.sqrt(np.sum(cluster_scores * cluster_scores)))

    # --- Level 3: BS_GLOBAL_CAL30D ---
    cal_arr = df_cohort["cal_blk_max"].to_numpy()
    uniq_cal = sorted(set(cal_arr.tolist()))
    cal_to_id = {c: i for i, c in enumerate(uniq_cal)}
    n_cal = len(uniq_cal)
    cal_pair_sum = np.zeros((n_pairs, n_cal), dtype=np.float64)
    cal_pair_cnt = np.zeros((n_pairs, n_cal), dtype=np.float64)
    for pi, pk in enumerate(pairs):
        ix = pair_indices[pk]
        cids = np.array([cal_to_id[c] for c in cal_arr[ix]], dtype=np.int64)
        np.add.at(cal_pair_sum[pi], cids, val_col_by_row[ix])
        np.add.at(cal_pair_cnt[pi], cids, 1.0)

    rng3 = np.random.default_rng(seed + 303)
    boot_cal = np.empty(draws, dtype=np.float64)
    for b in range(draws):
        picks = rng3.integers(0, n_cal, size=n_cal)
        mult = np.bincount(picks, minlength=n_cal).astype(np.float64)
        s = cal_pair_sum @ mult
        c = cal_pair_cnt @ mult
        ok = c > 0
        boot_cal[b] = float(np.mean(s[ok] / c[ok]))
    ci_cal = [float(v) for v in np.quantile(boot_cal, [0.025, 0.975])]

    cons_lo = float(min(ci_3way[0], ci_cal[0]))
    cons_hi = float(max(ci_3way[1], ci_cal[1]))

    return {
        "macro_value": obs_macro,
        "per_pair": per_pair_means,
        "BS_Q_SYM30D": {"n_clusters": int(n_cq), "ci_low": ci_q[0], "ci_high": ci_q[1]},
        "BS_3WAY_SYM30D": {
            "n_clusters": int(n_c3),
            "ci_low": ci_3way[0],
            "ci_high": ci_3way[1],
            "analytic_se": se_3way_analytic,
        },
        "BS_GLOBAL_CAL30D": {"n_clusters": int(n_cal), "ci_low": ci_cal[0], "ci_high": ci_cal[1]},
        "conservative_ci_low": cons_lo,
        "conservative_ci_high": cons_hi,
    }


def _load_pre2020_ohlc_bases_r2(store: w.Store, meta: dict[str, dict[str, str]]) -> tuple[list[Any], list[np.ndarray]]:
    bases = []
    close_ts_list = []
    total_rows = 0
    max_ts = 0
    syms_seen = set()
    for fi, npz_name in enumerate(store.files):
        info = meta[npz_name]
        df = read_package_parquet_guarded(
            info["source"],
            cutoff_shanghai=CUTOFF_2020_SHANGHAI,
            module="D2_R2_BRANCH0",
            expected_symbol=info["symbol"],
            log_access=False,
        )
        n_pre = len(df)
        assert n_pre <= len(store.x[fi])
        if n_pre == 0:
            assert len(store.ends[fi]) == 0
            bases.append(None)
            close_ts_list.append(np.empty(0, dtype=np.int64))
            continue
        if len(store.ends[fi]) > 0:
            assert int(store.ends[fi].max()) < n_pre
        base = compute_w1_series_base(
            df["open"].to_numpy(np.float64),
            df["high"].to_numpy(np.float64),
            df["low"].to_numpy(np.float64),
            df["close"].to_numpy(np.float64),
        )
        cts = df["close_ts"].to_numpy(np.int64)
        bases.append(base)
        close_ts_list.append(cts)
        total_rows += n_pre
        max_ts = max(max_ts, int(cts.max()))
        syms_seen.add(info["symbol"])

    record_data_access_r2(
        module="D2_R2_BRANCH0_pre2020_corpus",
        source="runs/kaggle_batch0_20261212/package/* (279 files)",
        symbols=sorted(syms_seen),
        max_ts=max_ts,
        cutoff_enforced=f"shanghai_ts<{CUTOFF_2020_SHANGHAI}",
        pushdown_filter=f"[('close_ts', '<', {CUTOFF_2020_SHANGHAI})]",
        rows_read=total_rows,
    )
    return bases, close_ts_list


def _export_rank4096_m3_embeddings_npz(
    store: w.Store,
    meta: dict[str, dict[str, str]],
    arm_dirs: dict[str, dict[int, Path]],
) -> dict[str, Any]:
    """Export anonymized float32 M3 rank4096 embeddings (zero OHLC) so cloud verifier recomputes full D2.4 geometry."""
    rank_pairs = store.rank_pairs
    x_rank, m_rank = store.windows(rank_pairs)
    s_ref_rank = compute_s_ref_from_r4_features(x_rank[:, 127, :], m_rank[:, 127, :]).astype(np.int8)

    sym_tf_list = [meta[store.files[int(fi)]]["sym_tf"] for fi, _ in rank_pairs]
    sym_list = [meta[store.files[int(fi)]]["symbol"] for fi, _ in rank_pairs]
    tf_list = [meta[store.files[int(fi)]]["timeframe"] for fi, _ in rank_pairs]

    # Deterministic integer bijection of hashed labels (exact NMI invariance, zero raw symbol strings)
    def _encode_hashed(vals: list[str]) -> np.ndarray:
        hs = [_hash12(v) for v in vals]
        uniq = {h: i for i, h in enumerate(sorted(set(hs)))}
        return np.array([uniq[h] for h in hs], dtype=np.int32)

    arrays: dict[str, np.ndarray] = {
        "s_ref_rank": s_ref_rank,
        "sym_tf_codes": _encode_hashed(sym_tf_list),
        "sym_codes": _encode_hashed(sym_list),
        "tf_codes": _encode_hashed(tf_list),
    }
    for sd in SEEDS:
        ad = Path(arm_dirs["M3"][sd])
        z = np.load(ad / "rank_raw.npy", allow_pickle=False).astype(np.float32)
        assert np.array_equal(np.load(ad / "rank_index.npy", allow_pickle=False), rank_pairs)
        arrays[f"z_M3_s{sd}"] = z

    RECOMPUTE_DIR_R2.mkdir(parents=True, exist_ok=True)
    npz_path = RECOMPUTE_DIR_R2 / "d2_rank4096_m3_embeddings.npz"
    np.savez_compressed(npz_path, **arrays)
    return {
        "file": str(npz_path.relative_to(ROOT)),
        "bytes": int(npz_path.stat().st_size),
        "sha256": sha256_file(npz_path),
        "n_windows": int(len(rank_pairs)),
        "seeds": list(SEEDS),
    }


def run_d2_branch0_ablation_r2(*, write_ledger: bool = True) -> tuple[dict[str, Any], dict[str, Any]]:
    enforce_cpu_only_and_isolate_logs(2)
    t0 = time.perf_counter()

    meta = load_private_r4_mapping_guarded(module="D2_R2_BRANCH0")
    arm_dirs = discover_pretrained_arm_dirs()
    gen = json.loads((B1_OUT / "first_arm_generation_v2.json").read_text(encoding="utf-8"))
    store = w.Store(B1_OUT / "upload_candidate_r4", "M3", gen["config"]["expected_dataset_fingerprint"])
    bases, close_ts_list = _load_pre2020_ohlc_bases_r2(store, meta)

    # 1. Export anonymized M3 rank4096 embeddings for full D2.4 cloud recomputation
    emb_export_info = _export_rank4096_m3_embeddings_npz(store, meta, arm_dirs)

    # 2. Compute <=2019 rank4096 reference stats (S0, S1 unsigned V1a, S1 s_ref-aligned V1b & V2 std, W1 W64/W128/W256)
    rank_pairs = store.rank_pairs
    x_rank_m3, m_rank_m3 = store.windows(rank_pairs)
    s_ref_rank_ohlc = np.array([int(bases[int(fi)].s_ref[int(e)]) for fi, e in rank_pairs], dtype=np.int8)
    rank_w256_mask = np.array([
        int(e) >= 255 and bases[int(fi)].valid_atr[int(e) - 255 : int(e) + 1].all() and int(bases[int(fi)].s_ref[int(e)]) != 0
        for fi, e in rank_pairs
    ], dtype=bool)
    rank_w256_pairs = rank_pairs[rank_w256_mask]
    s_ref_r256 = s_ref_rank_ohlc[rank_w256_mask]

    x_r256_last_dir = _direction_unify_r4_bar(x_rank_m3[rank_w256_mask, 127, :83], s_ref_r256)
    s0_mu = x_r256_last_dir.mean(axis=0)
    s0_sd = np.where(x_r256_last_dir.std(axis=0) > 1e-8, x_r256_last_dir.std(axis=0), 1.0)

    # S1 reference stats on rank_w256 (3,942 valid W256 windows with s_ref != 0)
    s1_rk_unsigned = np.empty((len(rank_w256_pairs), 32 * len(MA_POOL_W1)), dtype=np.float64)
    s1_rk_aligned = np.empty_like(s1_rk_unsigned)
    for ri, ((fi, e), sg) in enumerate(zip(rank_w256_pairs.tolist(), s_ref_r256.tolist())):
        b = bases[int(fi)]
        vec_u = np.concatenate([b.v_star[p][int(e) - 31 : int(e) + 1] for p in MA_POOL_W1])
        s1_rk_unsigned[ri] = vec_u
        s1_rk_aligned[ri] = float(sg) * vec_u

    s1_mu_1a_unsigned = s1_rk_unsigned.mean(axis=0)
    s1_mu_1b_aligned = s1_rk_aligned.mean(axis=0)
    s1_sd_1b_raw = s1_rk_aligned.std(axis=0)
    s1_sd_1b_aligned = np.where(s1_sd_1b_raw > 1e-8, s1_sd_1b_raw, 1.0)

    w1_ref_stats: dict[int, dict[str, np.ndarray]] = {}
    for win_len in W1_WINDOWS:
        rows_ref = [extract_w1_at_bar(bases[int(fi)], int(e), window=win_len) for fi, e in rank_w256_pairs]
        X_ref, _ = w1_rows_to_matrix(rows_ref, W1_SCHEMA["w1_full"])
        mu_w = np.nanmean(X_ref, axis=0)
        mu_w = np.where(np.isfinite(mu_w), mu_w, 0.0)
        sd_w = np.nanstd(X_ref, axis=0)
        sd_w = np.where(np.isfinite(sd_w) & (sd_w > 1e-8), sd_w, 1.0)
        w1_ref_stats[win_len] = {"mu": mu_w, "sd": sd_w}

    # 3. Extract identical <=2019 W256 eligible candidate pool across all 4 MA pairs
    pair_cands: dict[str, list[dict[str, Any]]] = {}
    pair_qvecs: dict[str, np.ndarray] = {}
    v0_triplets: dict[str, list[tuple[int, int, int, float, float, int, int]]] = {}
    v0_match_stats: dict[str, dict[str, Any]] = {}
    v4_triplets: dict[str, list[tuple[int, int, int, float, float, int, int, bool]]] = {}
    v4_match_stats: dict[str, dict[str, Any]] = {}

    for p_ma, q_ma in A2_PAIRS:
        pkey = f"{p_ma}_{q_ma}"
        cands_p: list[dict[str, Any]] = []
        raw_vecs_by_tf: dict[str, list[np.ndarray]] = defaultdict(list)
        cand_idx_by_tf: dict[str, list[int]] = defaultdict(list)

        for fi, npz_name in enumerate(store.files):
            ends = store.ends[fi]
            if len(ends) == 0:
                continue
            base = bases[fi]
            row_ok_83 = store.m[fi].all(axis=1)
            bad83 = np.r_[0, np.cumsum(~row_ok_83)]
            bad_atr = np.r_[0, np.cumsum(~base.valid_atr)]
            e256 = ends[ends >= 255]
            if len(e256) == 0:
                continue
            ok_win = ((bad83[e256 + 1] - bad83[e256 - 127]) == 0) & ((bad_atr[e256 + 1] - bad_atr[e256 - 255]) == 0)
            good = e256[ok_win]
            if len(good) == 0:
                continue
            s_ref_g = base.s_ref[good]
            nz = s_ref_g != 0
            good = good[nz]
            s_ref_g = s_ref_g[nz]
            if len(good) == 0:
                continue

            idx34 = good[:, None] - np.arange(33, -1, -1)[None, :]
            sgn = s_ref_g[:, None].astype(np.float64)
            u_p = confirmed_turn_pos(sgn * base.v_star[p_ma][idx34])
            u_q = confirmed_turn_pos(sgn * base.v_star[q_ma][idx34])
            ok_turn = (u_p >= 0) & (u_q >= 0) & (np.abs(u_p - u_q) >= MIN_TURN_GAP)
            if not np.any(ok_turn):
                continue

            good, s_ref_g, u_p, u_q = good[ok_turn], s_ref_g[ok_turn], u_p[ok_turn], u_q[ok_turn]
            sym = meta[npz_name]["symbol"]
            tf = meta[npz_name]["timeframe"]
            cts = close_ts_list[fi]
            last_e = -10**9
            for e, sg, up_i, uq_i in zip(good.tolist(), s_ref_g.tolist(), u_p.tolist(), u_q.tolist()):
                if e - last_e < NON_OVERLAP_BARS:
                    continue
                atr_e = float(base.atr14[e])
                mp_e = float(base.ma_rel[p_ma][e])
                mq_e = float(base.ma_rel[q_ma][e])
                c_e = float(base.c_rel[e])
                vp_e = float(base.v_star[p_ma][e])
                vq_e = float(base.v_star[q_ma][e])
                vec5 = np.array([
                    sg * (c_e - mp_e) / atr_e,
                    sg * (c_e - mq_e) / atr_e,
                    sg * (mp_e - mq_e) / atr_e,
                    sg * vp_e,
                    sg * vq_e,
                ], dtype=np.float64)
                if not np.isfinite(vec5).all():
                    continue
                last_e = e
                cidx = len(cands_p)
                cands_p.append({
                    "fi": int(fi),
                    "end": int(e),
                    "symbol": sym,
                    "timeframe": tf,
                    "win_start_ts": int(cts[e - 127]),
                    "close_ts": int(cts[e]),
                    "time_block": f"{sym}|blk{int(cts[e]) // (30 * 86400)}",
                    "s_ref": int(sg),
                    "u_p": int(up_i),
                    "u_q": int(uq_i),
                    "is_p_first": bool(up_i < uq_i),
                    "abs_gap": int(abs(up_i - uq_i)),
                })
                raw_vecs_by_tf[tf].append(vec5)
                cand_idx_by_tf[tf].append(cidx)

        qvecs = np.zeros((len(cands_p), 5), dtype=np.float64)
        for tf, vlist in raw_vecs_by_tf.items():
            qv = _empirical_quantiles_01(np.vstack(vlist))
            for loc_i, cidx in enumerate(cand_idx_by_tf[tf]):
                qvecs[cidx] = qv[loc_i]

        pair_cands[pkey] = cands_p
        pair_qvecs[pkey] = qvecs

        # Original V0 triplets (exact reproduction of batch15/d2_process_and_geometry.py)
        t_v0, s_v0 = _match_disjoint_triplets(
            cands_p, qvecs, l2_limit=TERMINAL_L2_LIMIT, target=TARGET_TRIPLETS_PER_PAIR,
            seed=RANDOM_SEED_B15 + p_ma * 100 + q_ma,
        )
        v0_triplets[pkey] = t_v0
        v0_match_stats[pkey] = s_v0

        # New V4 one-shot symmetric triplets (frozen seed=SEED_R2, zero tuning!)
        t_v4, s_v4 = match_symmetric_disjoint_triplets_v4(
            cands_p, qvecs, l2_limit=V4_L2_LIMIT, l2_diff_limit=V4_L2_DIFF_LIMIT,
            gap_diff_limit=V4_GAP_DIFF_LIMIT, target=V4_TARGET_PER_PAIR,
            seed=SEED_R2 + p_ma * 100 + q_ma,
        )
        v4_triplets[pkey] = t_v4
        v4_match_stats[pkey] = s_v4

    # Hard stop check #4: V4 min pair triplets >= 600
    v4_min_pair = min(s["n_triplets_matched"] for s in v4_match_stats.values())
    if v4_min_pair < V4_HARD_STOP_MIN_PAIR:
        raise RuntimeError(
            f"HARD STOP TRIGGERED (Section C.13 #4): V4 symmetric triplet count fell below 600: "
            f"{ {k: v['n_triplets_matched'] for k, v in v4_match_stats.items()} }"
        )

    # 4. Collect union of unique (fi, end, s_ref) windows across BOTH V0 and V4 cohorts
    unique_keys: list[tuple[int, int, int]] = []
    key_to_uid: dict[tuple[int, int, int], int] = {}

    def _register_uid(c: dict[str, Any]) -> int:
        k = (c["fi"], c["end"], c["s_ref"])
        if k not in key_to_uid:
            key_to_uid[k] = len(unique_keys)
            unique_keys.append(k)
        return key_to_uid[k]

    def _build_cohort_frame(cohort_name: str, trip_map: dict[str, list[tuple]]) -> tuple[pd.DataFrame, dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]]:
        rows = []
        uids_by_pair: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        for p_ma, q_ma in A2_PAIRS:
            pkey = f"{p_ma}_{q_ma}"
            cands_p = pair_cands[pkey]
            qs, ps, ns = [], [], []
            for ti, t in enumerate(trip_map[pkey]):
                iq, ip, in_, l2_qp, l2_qn = int(t[0]), int(t[1]), int(t[2]), float(t[3]), float(t[4])
                cq, cp, cn = cands_p[iq], cands_p[ip], cands_p[in_]
                uq, up, un = _register_uid(cq), _register_uid(cp), _register_uid(cn)
                qs.append(uq)
                ps.append(up)
                ns.append(un)
                rows.append({
                    "cohort": cohort_name,
                    "pair": pkey,
                    "triplet_idx": ti,
                    "q_uid": uq,
                    "p_uid": up,
                    "n_uid": un,
                    "q_win_hash": _hash12(f"{cq['fi']}|{cq['end']}"),
                    "p_win_hash": _hash12(f"{cp['fi']}|{cp['end']}"),
                    "n_win_hash": _hash12(f"{cn['fi']}|{cn['end']}"),
                    "q_sym_hash": _hash12(cq["symbol"]),
                    "p_sym_hash": _hash12(cp["symbol"]),
                    "n_sym_hash": _hash12(cn["symbol"]),
                    "timeframe": cq["timeframe"],
                    "s_ref": int(cq["s_ref"]),
                    "q_is_p_first": bool(cq["is_p_first"]),
                    "q_fi": int(cq["fi"]),
                    "p_fi": int(cp["fi"]),
                    "n_fi": int(cn["fi"]),
                    "q_bar_idx": int(cq["end"]),
                    "p_bar_idx": int(cp["end"]),
                    "n_bar_idx": int(cn["end"]),
                    "q_win_start_ts": int(cq["win_start_ts"]),
                    "q_win_end_ts": int(cq["close_ts"]),
                    "p_win_start_ts": int(cp["win_start_ts"]),
                    "p_win_end_ts": int(cp["close_ts"]),
                    "n_win_start_ts": int(cn["win_start_ts"]),
                    "n_win_end_ts": int(cn["close_ts"]),
                    "gap_q": int(cq["abs_gap"]),
                    "gap_p": int(cp["abs_gap"]),
                    "gap_n": int(cn["abs_gap"]),
                    "l2_qp": l2_qp,
                    "l2_qn": l2_qn,
                    "sym_blk_q": _hash12(cq["time_block"]),
                    "sym_blk_p": _hash12(cp["time_block"]),
                    "sym_blk_n": _hash12(cn["time_block"]),
                    "cal_blk_max": int(max(cq["close_ts"], cp["close_ts"], cn["close_ts"]) // (30 * 86400)),
                })
            uids_by_pair[pkey] = (np.asarray(qs, dtype=np.int64), np.asarray(ps, dtype=np.int64), np.asarray(ns, dtype=np.int64))
        return pd.DataFrame(rows), uids_by_pair

    df_v0, _ = _build_cohort_frame("V0", v0_triplets)
    df_v4, _ = _build_cohort_frame("V4", v4_triplets)

    n_uniq = len(unique_keys)
    uniq_pairs_arr = np.array([(fi, e) for fi, e, _ in unique_keys], dtype=np.int64)
    uniq_sref_arr = np.array([sg for _, _, sg in unique_keys], dtype=np.int8)

    # 5. Compute feature representations on all unique windows
    X_u_m3, M_u_m3 = store.windows(uniq_pairs_arr)
    S0_raw = _direction_unify_r4_bar(X_u_m3[:, 127, :83], uniq_sref_arr)
    S0_unit = _unit_rows((S0_raw - s0_mu[None, :]) / s0_sd[None, :])

    S1_mat = np.empty((n_uniq, 32 * len(MA_POOL_W1)), dtype=np.float64)
    for uid, (fi, e, sg) in enumerate(unique_keys):
        b = bases[fi]
        S1_mat[uid] = np.concatenate([float(sg) * b.v_star[p][e - 31 : e + 1] for p in MA_POOL_W1])

    S1_V0_unit = _unit_rows(S1_mat)
    S1_V1a_unit = _unit_rows(S1_mat - s1_mu_1a_unsigned[None, :])
    S1_V1b_unit = _unit_rows(S1_mat - s1_mu_1b_aligned[None, :])
    S1_std_224 = (S1_mat - s1_mu_1b_aligned[None, :]) / s1_sd_1b_aligned[None, :]
    S1_V2_unit = _unit_rows(S1_std_224)

    # Pair-specific 64D unit matrices (for V3 on V0 cohort and V5 on V4 cohort)
    S1_64_by_pair: dict[str, np.ndarray] = {}
    for p_ma, q_ma in A2_PAIRS:
        ip, iq = MA_TO_SLICE_IDX[p_ma], MA_TO_SLICE_IDX[q_ma]
        cols_64 = list(range(ip * 32, (ip + 1) * 32)) + list(range(iq * 32, (iq + 1) * 32))
        S1_64_by_pair[f"{p_ma}_{q_ma}"] = _unit_rows(S1_std_224[:, cols_64])

    # Frozen M3 pretrained + init encoders (112D S2 & 128D S3 + S3 odd-16D centering comparison)
    m3_spaces: dict[str, np.ndarray] = {}
    s3_centering_diag: dict[str, Any] = {}
    for which in ("pretrained", "init"):
        for sd in SEEDS:
            ad = Path(arm_dirs["M3"][sd])
            model = load_verified_model(ad, which, "M3", sd)
            if which == "pretrained":
                z_rk = np.load(ad / "rank_raw.npy", allow_pickle=False)
            else:
                z_rk_list = []
                with torch.no_grad():
                    for i in range(0, len(x_rank_m3), 128):
                        z_rk_list.append(model(torch.from_numpy(x_rank_m3[i : i + 128]), torch.from_numpy(m_rank_m3[i : i + 128]))[0].cpu().numpy())
                z_rk = np.concatenate(z_rk_list, axis=0)

            z_rk_even_mu = z_rk[:, :112].mean(axis=0, dtype=np.float64)
            z_rk_al_4096 = np.concatenate([z_rk[:, :112].astype(np.float64), s_ref_rank_ohlc[:, None] * z_rk[:, 112:].astype(np.float64)], axis=1)
            z_rk_al_mu_4096 = z_rk_al_4096.mean(axis=0)
            z_rk_al_mu_r256 = z_rk_al_4096[rank_w256_mask].mean(axis=0)
            z_rk_unsigned_mu_4096 = z_rk.mean(axis=0, dtype=np.float64)

            zs = []
            with torch.no_grad():
                for i in range(0, n_uniq, 128):
                    zs.append(model(torch.from_numpy(X_u_m3[i : i + 128]), torch.from_numpy(M_u_m3[i : i + 128]))[0].cpu().numpy())
            Z = np.concatenate(zs, axis=0)
            Z_al_raw = np.concatenate([Z[:, :112].astype(np.float64), uniq_sref_arr[:, None] * Z[:, 112:].astype(np.float64)], axis=1)

            m3_spaces[f"S2_{which}_M3_s{sd}"] = _unit_rows(Z[:, :112].astype(np.float64) - z_rk_even_mu[None, :])
            m3_spaces[f"S3_{which}_M3_s{sd}"] = _unit_rows(Z_al_raw - z_rk_al_mu_4096[None, :])
            if which == "pretrained":
                m3_spaces[f"S3_v1b_r256_M3_s{sd}"] = _unit_rows(Z_al_raw - z_rk_al_mu_r256[None, :])
                m3_spaces[f"S3_unsigned_mu_M3_s{sd}"] = _unit_rows(Z_al_raw - z_rk_unsigned_mu_4096[None, :])
                s3_centering_diag[f"seed{sd}"] = {
                    "odd16_mu_aligned_4096_l2": float(np.linalg.norm(z_rk_al_mu_4096[112:])),
                    "odd16_mu_aligned_r256_l2": float(np.linalg.norm(z_rk_al_mu_r256[112:])),
                    "odd16_mu_unsigned_4096_l2": float(np.linalg.norm(z_rk_unsigned_mu_4096[112:])),
                    "max_abs_diff_aligned4096_vs_r256_mu": float(np.max(np.abs(z_rk_al_mu_4096 - z_rk_al_mu_r256))),
                    "max_abs_diff_aligned4096_vs_unsigned_mu": float(np.max(np.abs(z_rk_al_mu_4096[112:] - z_rk_unsigned_mu_4096[112:]))),
                }

    # W1 white-box spaces at W64, W128, W256 (including new pair-scoped W1 & W1_ablate_B!)
    full_cols = W1_SCHEMA["w1_full"]
    col_to_idx = {c: i for i, c in enumerate(full_cols)}
    w1_zstd: dict[int, np.ndarray] = {}
    for win_len in W1_WINDOWS:
        rows_u = [extract_w1_at_bar(bases[fi], e, window=win_len, side_override=sg) for fi, e, sg in unique_keys]
        X_u, _ = w1_rows_to_matrix(rows_u, full_cols)
        Z_std = (X_u - w1_ref_stats[win_len]["mu"][None, :]) / w1_ref_stats[win_len]["sd"][None, :]
        w1_zstd[win_len] = np.where(np.isfinite(Z_std), np.clip(Z_std, -8.0, 8.0), 0.0)

    def _w1_sub_unit(win_len: int, cols: list[str]) -> np.ndarray:
        c_idx = [col_to_idx[c] for c in cols]
        return _unit_rows(w1_zstd[win_len][:, c_idx])

    w1_global_spaces: dict[str, np.ndarray] = {
        "W1_full_W128": _w1_sub_unit(128, W1_SCHEMA["w1_full"]),
        "W1_no_order_W128": _w1_sub_unit(128, W1_SCHEMA["w1_no_order"]),
        "W1_ablate_B_W128": _w1_sub_unit(128, get_w1_ablate_b_columns()),
        "W1_block_B_only_W128": _w1_sub_unit(128, W1_SCHEMA["block_b_order"]),
        "W1_full_W64": _w1_sub_unit(64, W1_SCHEMA["w1_full"]),
        "W1_full_W256": _w1_sub_unit(256, W1_SCHEMA["w1_full"]),
    }
    w1_pair_scoped_full_by_pair: dict[str, np.ndarray] = {}
    w1_pair_scoped_no_order_by_pair: dict[str, np.ndarray] = {}
    pair_scoped_dims: dict[str, dict[str, int]] = {}
    for p_ma, q_ma in A2_PAIRS:
        pk = f"{p_ma}_{q_ma}"
        cf = get_w1_pair_scoped_columns(p_ma, q_ma, include_order_and_timing=True)
        cn = get_w1_pair_scoped_columns(p_ma, q_ma, include_order_and_timing=False)
        w1_pair_scoped_full_by_pair[pk] = _w1_sub_unit(128, cf)
        w1_pair_scoped_no_order_by_pair[pk] = _w1_sub_unit(128, cn)
        pair_scoped_dims[pk] = {"W1_pair_scoped_W128": len(cf), "W1_no_order_pair_scoped_W128": len(cn)}

    # 6. Evaluate every space on V0 cohort AND V4 cohort, storing paired distances into proof parquet
    def _eval_cohort(df_c: pd.DataFrame, cohort_name: str, seed_off: int) -> tuple[dict[str, Any], pd.DataFrame]:
        qu = df_c["q_uid"].to_numpy(dtype=np.int64)
        pu = df_c["p_uid"].to_numpy(dtype=np.int64)
        nu = df_c["n_uid"].to_numpy(dtype=np.int64)
        pair_arr = df_c["pair"].to_numpy()
        out_df = df_c.copy()

        def _dists_global(U: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            return _cosine_dist_batch(U[qu], U[pu]), _cosine_dist_batch(U[qu], U[nu])

        def _dists_per_pair(U_map: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
            dqp = np.empty(len(df_c), dtype=np.float64)
            dqn = np.empty(len(df_c), dtype=np.float64)
            for p_ma, q_ma in A2_PAIRS:
                pk = f"{p_ma}_{q_ma}"
                m = pair_arr == pk
                U = U_map[pk]
                dqp[m] = _cosine_dist_batch(U[qu[m]], U[pu[m]])
                dqn[m] = _cosine_dist_batch(U[qu[m]], U[nu[m]])
            return dqp, dqn

        space_defs: list[tuple[str, tuple[np.ndarray, np.ndarray]]] = [
            ("S0_terminal_83d_dir", _dists_global(S0_unit)),
        ]
        if cohort_name == "V0":
            space_defs.extend([
                ("S1_V0_224d_uncentered", _dists_global(S1_V0_unit)),
                ("S1_V1a_224d_unsigned_centered", _dists_global(S1_V1a_unit)),
                ("S1_V1b_224d_aligned_centered", _dists_global(S1_V1b_unit)),
                ("S1_V2_224d_aligned_std", _dists_global(S1_V2_unit)),
                ("S1_V3_64d_pair_aligned_std", _dists_per_pair(S1_64_by_pair)),
            ])
        else:
            space_defs.extend([
                ("S1_V4_224d_uncentered_ref", _dists_global(S1_V0_unit)),
                ("S1_V4_224d_aligned_centered_ref", _dists_global(S1_V1b_unit)),
                ("S1_V4_224d_aligned_std", _dists_global(S1_V2_unit)),
                ("S1_V5_64d_pair_aligned_std", _dists_per_pair(S1_64_by_pair)),
            ])

        for sp_k, U in m3_spaces.items():
            space_defs.append((sp_k, _dists_global(U)))
        for sp_k, U in w1_global_spaces.items():
            space_defs.append((sp_k, _dists_global(U)))
        space_defs.append(("W1_pair_scoped_W128", _dists_per_pair(w1_pair_scoped_full_by_pair)))
        space_defs.append(("W1_no_order_pair_scoped_W128", _dists_per_pair(w1_pair_scoped_no_order_by_pair)))

        wins_by_space: dict[str, np.ndarray] = {}
        evals: dict[str, Any] = {}
        for idx_sp, (sp_name, (dqp, dqn)) in enumerate(space_defs):
            w_arr = (dqp < dqn).astype(np.float64) + 0.5 * (dqp == dqn).astype(np.float64)
            wins_by_space[sp_name] = w_arr
            out_df[f"dqp__{sp_name}"] = dqp.astype(np.float64)
            out_df[f"dqn__{sp_name}"] = dqn.astype(np.float64)

        w_s0 = wins_by_space["S0_terminal_83d_dir"]
        for sp_name, _ in space_defs:
            w_arr = wins_by_space[sp_name]
            bs_val = bootstrap_macro_3levels(
                df_c, w_arr, draws=BOOT_DRAWS_R2, seed=deterministic_boot_seed(cohort_name, sp_name, "win")
            )
            entry = {"win_rate": bs_val}
            if sp_name != "S0_terminal_83d_dir":
                entry["delta_vs_S0"] = bootstrap_macro_3levels(
                    df_c, w_arr - w_s0, draws=BOOT_DRAWS_R2, seed=deterministic_boot_seed(cohort_name, sp_name, "delta_s0")
                )
            evals[sp_name] = entry

        # 3-seed averaged win indicators (exact paired 3-seed average across {17, 43, 89})
        for grp_name, sp_keys in (
            ("S2_pretrained_M3_3seed_avg", [f"S2_pretrained_M3_s{sd}" for sd in SEEDS]),
            ("S3_pretrained_M3_3seed_avg", [f"S3_pretrained_M3_s{sd}" for sd in SEEDS]),
            ("S3_v1b_r256_M3_3seed_avg", [f"S3_v1b_r256_M3_s{sd}" for sd in SEEDS]),
            ("S3_unsigned_mu_M3_3seed_avg", [f"S3_unsigned_mu_M3_s{sd}" for sd in SEEDS]),
            ("S2_init_M3_3seed_avg", [f"S2_init_M3_s{sd}" for sd in SEEDS]),
            ("S3_init_M3_3seed_avg", [f"S3_init_M3_s{sd}" for sd in SEEDS]),
        ):
            w_avg = np.mean([wins_by_space[k] for k in sp_keys], axis=0)
            wins_by_space[grp_name] = w_avg
            evals[grp_name] = {
                "win_rate": bootstrap_macro_3levels(
                    df_c, w_avg, draws=BOOT_DRAWS_R2, seed=deterministic_boot_seed(cohort_name, grp_name, "win")
                ),
                "delta_vs_S0": bootstrap_macro_3levels(
                    df_c, w_avg - w_s0, draws=BOOT_DRAWS_R2, seed=deterministic_boot_seed(cohort_name, grp_name, "delta_s0")
                ),
            }

        # Paired S3 - S2 for M3 3-seed average
        evals["S3_minus_S2_pretrained_M3_3seed_avg"] = bootstrap_macro_3levels(
            df_c,
            wins_by_space["S3_pretrained_M3_3seed_avg"] - wins_by_space["S2_pretrained_M3_3seed_avg"],
            draws=BOOT_DRAWS_R2,
            seed=deterministic_boot_seed(cohort_name, "S3_minus_S2_pretrained_M3_3seed_avg", "delta"),
        )

        # Paired single-factor step deltas for V0 ladder
        step_deltas = {}
        if cohort_name == "V0":
            for lbl, a_k, b_k in (
                ("V1a_minus_V0", "S1_V1a_224d_unsigned_centered", "S1_V0_224d_uncentered"),
                ("V1b_minus_V0", "S1_V1b_224d_aligned_centered", "S1_V0_224d_uncentered"),
                ("V2_minus_V1b", "S1_V2_224d_aligned_std", "S1_V1b_224d_aligned_centered"),
                ("V3_minus_V2", "S1_V3_64d_pair_aligned_std", "S1_V2_224d_aligned_std"),
                ("V3_minus_V0", "S1_V3_64d_pair_aligned_std", "S1_V0_224d_uncentered"),
            ):
                step_deltas[lbl] = bootstrap_macro_3levels(
                    df_c, wins_by_space[a_k] - wins_by_space[b_k], draws=BOOT_DRAWS_R2, seed=deterministic_boot_seed(cohort_name, lbl, "step")
                )
        else:
            step_deltas["V5_minus_V4"] = bootstrap_macro_3levels(
                df_c,
                wins_by_space["S1_V5_64d_pair_aligned_std"] - wins_by_space["S1_V4_224d_aligned_std"],
                draws=BOOT_DRAWS_R2,
                seed=deterministic_boot_seed(cohort_name, "V5_minus_V4", "step"),
            )
            step_deltas["V4_aligned_std_minus_V4_uncentered"] = bootstrap_macro_3levels(
                df_c,
                wins_by_space["S1_V4_224d_aligned_std"] - wins_by_space["S1_V4_224d_uncentered_ref"],
                draws=BOOT_DRAWS_R2,
                seed=deterministic_boot_seed(cohort_name, "V4_aligned_std_minus_V4_uncentered", "step"),
            )

        return {"spaces": evals, "step_deltas": step_deltas}, out_df

    res_v0, proof_v0 = _eval_cohort(df_v0, "V0", seed_off=0)
    res_v4, proof_v4 = _eval_cohort(df_v4, "V4", seed_off=2000)

    # 7. HARD STOP CHECK #3: Verify exact < 1e-12 reproduction of Batch 1.5 D2_TRIPLET.json!
    orig_d2 = json.loads((B15_OUT / "D2_TRIPLET.json").read_text(encoding="utf-8"))
    orig_w1 = json.loads((B15_OUT / "W1_GRAMMAR.json").read_text(encoding="utf-8"))
    repro_checks = {
        "S0_macro_err": abs(res_v0["spaces"]["S0_terminal_83d_dir"]["win_rate"]["macro_value"] - orig_d2["spaces"]["S0_terminal_83d_dir"]["macro_avg"]["macro_win_rate"]),
        "S1_V0_macro_err": abs(res_v0["spaces"]["S1_V0_224d_uncentered"]["win_rate"]["macro_value"] - orig_d2["spaces"]["S1_slope_traj32_224d"]["macro_avg"]["macro_win_rate"]),
        "S1_V0_per_pair_max_err": max(
            abs(res_v0["spaces"]["S1_V0_224d_uncentered"]["win_rate"]["per_pair"][pk] - orig_d2["spaces"]["S1_slope_traj32_224d"]["per_pair"][pk]["win_rate"])
            for pk in ("5_10", "10_20", "20_60", "60_120")
        ),
        "S2_M3_3seed_err": abs(res_v0["spaces"]["S2_pretrained_M3_3seed_avg"]["win_rate"]["macro_value"] - orig_d2["layer_3seed_summaries"]["S2_M3_3seed_mean"]["macro_win_rate_mean"]),
        "S3_M3_3seed_err": abs(res_v0["spaces"]["S3_pretrained_M3_3seed_avg"]["win_rate"]["macro_value"] - orig_d2["layer_3seed_summaries"]["S3_M3_3seed_mean"]["macro_win_rate_mean"]),
        "W1_full_W128_err": abs(res_v0["spaces"]["W1_full_W128"]["win_rate"]["macro_value"] - orig_w1["anti_self_proof_comparison_W128"]["W1_full_W128"]["macro_win_rate"]),
        "W1_no_order_W128_err": abs(res_v0["spaces"]["W1_no_order_W128"]["win_rate"]["macro_value"] - orig_w1["anti_self_proof_comparison_W128"]["W1_no_order_W128"]["macro_win_rate"]),
    }
    max_repro_err = float(max(repro_checks.values()))
    if max_repro_err >= 1e-12:
        raise RuntimeError(f"HARD STOP TRIGGERED (Section C.13 #3): V0 reproduction error {max_repro_err} >= 1e-12: {repro_checks}")

    # 8. Export combined anonymized proof parquet (V0 + V4, zero OHLC, zero raw symbol names)
    # Drop uid columns (internal indices) while keeping all hashed IDs, timestamps, gaps, L2, blocks, and distances
    drop_int = ["q_uid", "p_uid", "n_uid"]
    proof_comb = pd.concat([proof_v0.drop(columns=drop_int), proof_v4.drop(columns=drop_int)], ignore_index=True)
    proof_path = RECOMPUTE_DIR_R2 / "d2_triplets_v0_v5_proof.parquet"
    proof_comb.to_parquet(proof_path, index=False)

    # Save V4 triplet window embeddings locally (local_only/) for P2-B1 nonlinear triplet probe without re-encoding!
    local_v4_npz = OUT_R2 / "local_only" / "v4_triplet_features_cache.npz"
    local_v4_npz.parent.mkdir(parents=True, exist_ok=True)
    # Collect unique uids used by V4
    v4_uids = sorted(set(df_v4["q_uid"].tolist()) | set(df_v4["p_uid"].tolist()) | set(df_v4["n_uid"].tolist()))
    uid_to_loc = {u: i for i, u in enumerate(v4_uids)}
    v4_uid_arr = np.asarray(v4_uids, dtype=np.int64)
    np.savez_compressed(
        local_v4_npz,
        v4_q_loc=np.array([uid_to_loc[u] for u in df_v4["q_uid"].tolist()], dtype=np.int32),
        v4_p_loc=np.array([uid_to_loc[u] for u in df_v4["p_uid"].tolist()], dtype=np.int32),
        v4_n_loc=np.array([uid_to_loc[u] for u in df_v4["n_uid"].tolist()], dtype=np.int32),
        v4_pairs=df_v4["pair"].to_numpy(dtype="U16"),
        v4_sym_q=df_v4["q_sym_hash"].to_numpy(dtype="U16"),
        S0_std=((S0_raw[v4_uid_arr] - s0_mu[None, :]) / s0_sd[None, :]).astype(np.float32),
        S1_std=S1_std_224[v4_uid_arr].astype(np.float32),
        S3_pre_s17=m3_spaces["S3_pretrained_M3_s17"][v4_uid_arr].astype(np.float32),
        S3_pre_s43=m3_spaces["S3_pretrained_M3_s43"][v4_uid_arr].astype(np.float32),
        S3_pre_s89=m3_spaces["S3_pretrained_M3_s89"][v4_uid_arr].astype(np.float32),
        S3_init_s17=m3_spaces["S3_init_M3_s17"][v4_uid_arr].astype(np.float32),
        S3_init_s43=m3_spaces["S3_init_M3_s43"][v4_uid_arr].astype(np.float32),
        S3_init_s89=m3_spaces["S3_init_M3_s89"][v4_uid_arr].astype(np.float32),
    )

    # 9. 5-Dimensional Effective N Audit on BOTH V0 and V4
    eff_n_v0 = compute_effective_n_5dim(df_v0)
    eff_n_v4 = compute_effective_n_5dim(df_v4)

    # Cross-cohort deltas (V4 - V2 and V5 - V3)
    cross_cohort = {
        "V4_224d_minus_V2_224d": float(
            res_v4["spaces"]["S1_V4_224d_aligned_std"]["win_rate"]["macro_value"]
            - res_v0["spaces"]["S1_V2_224d_aligned_std"]["win_rate"]["macro_value"]
        ),
        "V5_64d_minus_V3_64d": float(
            res_v4["spaces"]["S1_V5_64d_pair_aligned_std"]["win_rate"]["macro_value"]
            - res_v0["spaces"]["S1_V3_64d_pair_aligned_std"]["win_rate"]["macro_value"]
        ),
        "S0_V4_minus_S0_V0": float(
            res_v4["spaces"]["S0_terminal_83d_dir"]["win_rate"]["macro_value"]
            - res_v0["spaces"]["S0_terminal_83d_dir"]["win_rate"]["macro_value"]
        ),
    }

    ladder_summary = {
        "V0_224d_uncentered_orig_triplets": res_v0["spaces"]["S1_V0_224d_uncentered"],
        "V1a_224d_unsigned_centered_orig_triplets": res_v0["spaces"]["S1_V1a_224d_unsigned_centered"],
        "V1b_224d_aligned_centered_orig_triplets": res_v0["spaces"]["S1_V1b_224d_aligned_centered"],
        "V2_224d_aligned_std_orig_triplets": res_v0["spaces"]["S1_V2_224d_aligned_std"],
        "V3_64d_pair_aligned_std_orig_triplets": res_v0["spaces"]["S1_V3_64d_pair_aligned_std"],
        "V4_224d_aligned_std_sym_triplets": res_v4["spaces"]["S1_V4_224d_aligned_std"],
        "V5_64d_pair_aligned_std_sym_triplets": res_v4["spaces"]["S1_V5_64d_pair_aligned_std"],
    }

    elapsed = round(time.perf_counter() - t0, 2)
    ablation_out = {
        "module": "D2_BRANCH0_ABLATION_V0_V5",
        "status": "PASS",
        "seconds": elapsed,
        "gpu_hours_used": 0.0,
        "prose_vs_baseline_json_reconciliation": {
            "work_order_prose_S1_cited": 0.5650,
            "actual_committed_D2_TRIPLET_S1": float(orig_d2["spaces"]["S1_slope_traj32_224d"]["macro_avg"]["macro_win_rate"]),
            "reproduced_V0_S1": float(res_v0["spaces"]["S1_V0_224d_uncentered"]["win_rate"]["macro_value"]),
            "v0_repro_abs_err_vs_committed_json": float(repro_checks["S1_V0_macro_err"]),
            "note": "Exact <1e-12 parity verified against committed d114684a runs/kaggle_batch15_20261214/D2_TRIPLET.json (0.5835416666666666).",
        },
        "v0_exact_reproduction_checks": repro_checks,
        "v0_max_repro_err": max_repro_err,
        "rank_w256_reference_stats": {
            "n_valid_rank_w256_windows": int(len(rank_w256_pairs)),
            "s1_mu_1a_unsigned_l2_norm": float(np.linalg.norm(s1_mu_1a_unsigned)),
            "s1_mu_1b_aligned_l2_norm": float(np.linalg.norm(s1_mu_1b_aligned)),
            "s1_sd_1b_min": float(np.min(s1_sd_1b_raw)),
            "s1_sd_1b_max": float(np.max(s1_sd_1b_raw)),
            "s1_sd_1b_max_to_min_ratio": float(np.max(s1_sd_1b_raw) / max(float(np.min(s1_sd_1b_raw)), 1e-12)),
        },
        "s3_odd16_centering_check": s3_centering_diag,
        "w1_pair_scoped_dimensions": pair_scoped_dims,
        "triplet_construction": {
            "V0_original": v0_match_stats,
            "V4_symmetric_one_shot": {
                "seed_base": SEED_R2,
                "calipers_frozen_one_shot": {
                    "l2_limit": V4_L2_LIMIT,
                    "l2_diff_limit": V4_L2_DIFF_LIMIT,
                    "gap_diff_limit": V4_GAP_DIFF_LIMIT,
                    "post_hoc_s0_tuning_performed": False,
                },
                "min_pair_triplets": int(v4_min_pair),
                "per_pair": v4_match_stats,
            },
        },
        "single_factor_ladder_V0_to_V5": ladder_summary,
        "cross_cohort_deltas": cross_cohort,
        "V0_cohort_all_spaces": res_v0,
        "V4_cohort_all_spaces": res_v4,
        "recompute_evidence_files": {
            "d2_triplets_v0_v5_proof": {
                "file": str(proof_path.relative_to(ROOT)),
                "rows": int(len(proof_comb)),
                "columns": int(len(proof_comb.columns)),
                "bytes": int(proof_path.stat().st_size),
                "sha256": sha256_file(proof_path),
            },
            "d2_rank4096_m3_embeddings": emb_export_info,
        },
    }

    eff_n_out = {
        "module": "D2_EFFECTIVE_N_AND_BOOTSTRAP_AUDIT",
        "status": "PASS",
        "bootstrap_draws": BOOT_DRAWS_R2,
        "bootstrap_methods": {
            "BS_Q_SYM30D": "Single-end (symbol_Q, 30d_block_Q) cluster resampling (legacy comparator)",
            "BS_3WAY_SYM30D": "3-way Rademacher wild cluster multiplier bootstrap across S_i={sym_blk_Q, sym_blk_P, sym_blk_N} (guaranteed PSD)",
            "BS_GLOBAL_CAL30D": "Global 30-day calendar-block resampling on max(ts_Q, ts_P, ts_N)//(30*86400) (cross-symbol macro resonance robust)",
            "conservative_decision_rule": "min(BS_3WAY_SYM30D.ci_low, BS_GLOBAL_CAL30D.ci_low)",
        },
        "effective_n_5dim": {
            "V0_original": eff_n_v0,
            "V4_symmetric": eff_n_v4,
        },
        "key_spaces_3level_bootstrap_V4": {
            k: res_v4["spaces"][k]
            for k in (
                "S0_terminal_83d_dir",
                "S1_V4_224d_aligned_std",
                "S1_V5_64d_pair_aligned_std",
                "S2_pretrained_M3_3seed_avg",
                "S3_pretrained_M3_3seed_avg",
                "W1_full_W128",
                "W1_no_order_W128",
                "W1_ablate_B_W128",
                "W1_pair_scoped_W128",
                "W1_no_order_pair_scoped_W128",
                "W1_full_W64",
                "W1_full_W256",
            )
        },
        "key_spaces_3level_bootstrap_V0": {
            k: res_v0["spaces"][k]
            for k in (
                "S0_terminal_83d_dir",
                "S1_V0_224d_uncentered",
                "S1_V1a_224d_unsigned_centered",
                "S1_V1b_224d_aligned_centered",
                "S1_V2_224d_aligned_std",
                "S1_V3_64d_pair_aligned_std",
                "S2_pretrained_M3_3seed_avg",
                "S3_pretrained_M3_3seed_avg",
                "W1_full_W128",
                "W1_no_order_W128",
                "W1_pair_scoped_W128",
                "W1_no_order_pair_scoped_W128",
            )
        },
        "recompute_evidence_file": str(proof_path.relative_to(ROOT)),
        "recompute_evidence_sha256": sha256_file(proof_path),
    }

    p_abl = write_json(OUT_R2 / "D2_BRANCH0_ABLATION_V0_V5.json", ablation_out)
    p_eff = write_json(OUT_R2 / "D2_EFFECTIVE_N_AND_BOOTSTRAP_AUDIT.json", eff_n_out)

    if write_ledger:
        row = append_ledger_r2(
            "B15R2_D2_BRANCH0_ABLATION_V0_V5",
            "PASS",
            {
                "seconds": elapsed,
                "v0_max_repro_err": max_repro_err,
                "V0": res_v0["spaces"]["S1_V0_224d_uncentered"]["win_rate"]["macro_value"],
                "V1a": res_v0["spaces"]["S1_V1a_224d_unsigned_centered"]["win_rate"]["macro_value"],
                "V1b": res_v0["spaces"]["S1_V1b_224d_aligned_centered"]["win_rate"]["macro_value"],
                "V2": res_v0["spaces"]["S1_V2_224d_aligned_std"]["win_rate"]["macro_value"],
                "V3": res_v0["spaces"]["S1_V3_64d_pair_aligned_std"]["win_rate"]["macro_value"],
                "V4": res_v4["spaces"]["S1_V4_224d_aligned_std"]["win_rate"]["macro_value"],
                "V5": res_v4["spaces"]["S1_V5_64d_pair_aligned_std"]["win_rate"]["macro_value"],
                "S0_V4": res_v4["spaces"]["S0_terminal_83d_dir"]["win_rate"]["macro_value"],
                "S3_M3_V4": res_v4["spaces"]["S3_pretrained_M3_3seed_avg"]["win_rate"]["macro_value"],
                "W1_full_V4": res_v4["spaces"]["W1_full_W128"]["win_rate"]["macro_value"],
                "W1_no_order_V4": res_v4["spaces"]["W1_no_order_W128"]["win_rate"]["macro_value"],
                "W1_pair_scoped_V4": res_v4["spaces"]["W1_pair_scoped_W128"]["win_rate"]["macro_value"],
                "W1_no_order_pair_scoped_V4": res_v4["spaces"]["W1_no_order_pair_scoped_W128"]["win_rate"]["macro_value"],
                "v4_min_pair_triplets": int(v4_min_pair),
                "report_ablation": str(p_abl.relative_to(OUT_R2)),
                "report_effective_n": str(p_eff.relative_to(OUT_R2)),
            },
            track="d2_branch0_r2",
        )
        ablation_out["trial_id"] = row["trial_id"]
        eff_n_out["trial_id"] = row["trial_id"]
        write_json(p_abl, ablation_out)
        write_json(p_eff, eff_n_out)

    return ablation_out, eff_n_out


if __name__ == "__main__":
    abl, eff = run_d2_branch0_ablation_r2()
    print(json.dumps({
        "status": abl["status"],
        "trial_id": abl.get("trial_id"),
        "seconds": abl["seconds"],
        "v0_max_repro_err": abl["v0_max_repro_err"],
        "ladder_macro": {k: round(v["win_rate"]["macro_value"], 4) for k, v in abl["single_factor_ladder_V0_to_V5"].items()},
        "V4_S0": round(abl["V4_cohort_all_spaces"]["spaces"]["S0_terminal_83d_dir"]["win_rate"]["macro_value"], 4),
        "V4_S3_M3": round(abl["V4_cohort_all_spaces"]["spaces"]["S3_pretrained_M3_3seed_avg"]["win_rate"]["macro_value"], 4),
        "V4_W1_full": round(abl["V4_cohort_all_spaces"]["spaces"]["W1_full_W128"]["win_rate"]["macro_value"], 4),
        "V4_W1_no_order": round(abl["V4_cohort_all_spaces"]["spaces"]["W1_no_order_W128"]["win_rate"]["macro_value"], 4),
        "V4_W1_pair_scoped": round(abl["V4_cohort_all_spaces"]["spaces"]["W1_pair_scoped_W128"]["win_rate"]["macro_value"], 4),
        "V4_W1_no_order_pair_scoped": round(abl["V4_cohort_all_spaces"]["spaces"]["W1_no_order_pair_scoped_W128"]["win_rate"]["macro_value"], 4),
    }, indent=2, ensure_ascii=False))
