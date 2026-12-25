"""Batch 1.5 Stage 1 (D2) + Stage 2 (W1.7) shared-endpoint evaluation.

Modules produced:
1. D2_TRIPLET.json + W1_GRAMMAR.json + W1_WINDOW_SENSITIVITY.json:
   - D2.1 Direction unification s_ref = sign(v*_60 + 0.5*v*_120) (fallback v*_120, else 0)
   - D2.2 A'' shared-query hard-negative triplets on (5,10), (10,20), (20,60), (60,120)
     (<=2019, same TF, cross-symbol, terminal (p,q) quantile L2 < 0.15, non-overlapping >=32b,
     strict 1-to-1 disjoint window usage -> zero pseudo-duplication)
   - Evaluates S0 (dir-unified terminal 83D), S1 (32-bar directed v*_p trajectory),
     S2 (frozen 112D even), S3 (frozen 128D direction-aligned), W1-full, W1-no-order,
     per-block W1 ablations, and W64/W128/W256 sensitivity on IDENTICAL shared endpoints!
2. D2_ORDER_PROBE.json:
   - D2.3 B' same-cohort mechanical lag baseline using 5 independent OHLC-valid IAAFT
     surrogates on identical (series_id, bar_idx) endpoint intersections.
3. D2_GEOMETRY.json:
   - D2.4 Intrinsic clustering stability on fixed 4,096 rank windows comparing 112D vs 128D,
     SVD 99% (primary) & 99.9% (reference), 20-init n_init=1 single-encoder KMeans ARI,
     n_init=10 cross-seed KMeans ARI, Ward hierarchical ARI, Linear CKA, Top-20 kNN Jaccard,
     mutual-kNN20 edge Jaccard, and NMI(Cluster, Symbol x TF).
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
from scipy.stats import ks_2samp
from sklearn.cluster import AgglomerativeClustering, KMeans
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import adjusted_rand_score, balanced_accuracy_score, normalized_mutual_info_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ..batch1 import arm_worker_r4 as w
from ..batch1.adapter_r4 import features89
from ..batch1.diagnostics_temporal_r4 import (
    confirmed_turn_pos,
    discover_pretrained_arm_dirs,
    knn_jaccard_stats,
    linear_cka,
    load_verified_model,
    topk_knn_indices,
)
from .common import (
    BATCH1_OUT,
    OUT,
    RANDOM_SEED_BASE,
    RECOMPUTE_DIR,
    ROOT,
    append_ledger,
    enforce_cpu_only,
    sha256_file,
    write_json,
)
from .isolated_data import (
    CUTOFF_2020_SHANGHAI,
    load_private_r4_mapping_guarded,
    read_package_parquet_guarded,
)
from .w1_grammar import (
    MA_POOL_W1,
    W1_SCHEMA,
    compute_s_ref_from_r4_features,
    compute_w1_series_base,
    extract_w1_at_bar,
    w1_rows_to_matrix,
)

A2_PAIRS: tuple[tuple[int, int], ...] = ((5, 10), (10, 20), (20, 60), (60, 120))
B_PRIME_TRIPLETS: tuple[tuple[int, int, int], ...] = (
    (5, 10, 20),
    (10, 20, 35),
    (20, 35, 50),
    (35, 50, 60),
    (60, 120, 168),
)
IAAFT_SEEDS: tuple[int, ...] = (202612141, 202612142, 202612143, 202612144, 202612145)
LEVELS = ("M0", "M1", "M3")
SEEDS = (17, 43, 89)
W1_WINDOWS = (64, 128, 256)
TERMINAL_L2_LIMIT = 0.15
MIN_TURN_GAP = 2
NON_OVERLAP_BARS = 32
TARGET_TRIPLETS_PER_PAIR = 1200


def _direction_unify_r4_bar(x83: np.ndarray, s_ref: np.ndarray) -> np.ndarray:
    """Apply exact CONTRACT permutation & parity to terminal 83D vector when s_ref == -1."""
    perm = np.asarray(w.CONTRACT["permutation"][:83], dtype=np.int64)
    par = np.asarray(w.CONTRACT["parity"][:83], dtype=np.float64)
    out = x83.astype(np.float64).copy()
    neg = s_ref < 0
    if np.any(neg):
        out[neg] = out[neg][:, perm] * par[None, :]
    return out


def _empirical_quantiles_01(mat: np.ndarray) -> np.ndarray:
    """Column-wise empirical rank quantiles in (0, 1) using average ranks for ties."""
    n, d = mat.shape
    if n == 0:
        return np.empty((0, d), dtype=np.float64)
    out = np.empty((n, d), dtype=np.float64)
    for j in range(d):
        col = mat[:, j]
        order = np.argsort(col, kind="mergesort")
        sv = col[order]
        ranks = np.empty(n, dtype=np.float64)
        i = 0
        while i < n:
            k = i + 1
            while k < n and sv[k] == sv[i]:
                k += 1
            ranks[order[i:k]] = 0.5 * (i + k - 1)
            i = k
        out[:, j] = (ranks + 0.5) / float(n)
    return out


def _cosine_dist_batch(U_a: np.ndarray, U_b: np.ndarray) -> np.ndarray:
    return 1.0 - np.sum(U_a * U_b, axis=1)


def _unit_rows(X: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(X, axis=1, keepdims=True)
    return X / np.maximum(norms, 1e-12)


def _triplet_win_stats(
    d_qp: np.ndarray,
    d_qn: np.ndarray,
    clusters: np.ndarray,
    *,
    draws: int = 2000,
    seed: int = RANDOM_SEED_BASE,
) -> dict[str, Any]:
    wins = (d_qp < d_qn).astype(np.float64) + 0.5 * (d_qp == d_qn).astype(np.float64)
    obs = float(wins.mean()) if len(wins) else math.nan
    uniq_c = np.unique(clusters)
    c_idx = [np.flatnonzero(clusters == c) for c in uniq_c]
    n_c = len(uniq_c)
    rng = np.random.default_rng(seed)
    boot = np.empty(draws, dtype=np.float64)
    for b in range(draws):
        picks = rng.integers(0, n_c, size=n_c)
        ix = np.concatenate([c_idx[p] for p in picks])
        boot[b] = float(wins[ix].mean())
    ci_lo, ci_hi = [float(v) for v in np.quantile(boot, [0.025, 0.975])]
    return {
        "n_triplets": int(len(wins)),
        "n_clusters": int(n_c),
        "win_rate": obs,
        "ci_low": ci_lo,
        "ci_high": ci_hi,
        "mean_d_qp": float(d_qp.mean()),
        "mean_d_qn": float(d_qn.mean()),
        "tie_rate": float(np.mean(d_qp == d_qn)),
    }


def _macro_win_bootstrap(
    pair_wins_map: dict[str, tuple[np.ndarray, np.ndarray]],
    *,
    draws: int = 2000,
    seed: int = RANDOM_SEED_BASE + 19,
) -> dict[str, Any]:
    """Equal-weight macro average across all 4 pairs with paired cluster bootstrap CI."""
    all_clusters = sorted({c for _, cl in pair_wins_map.values() for c in cl.tolist()})
    c_to_id = {c: i for i, c in enumerate(all_clusters)}
    n_c = len(all_clusters)
    pair_lists = {}
    for pk, (w_arr, cl_arr) in pair_wins_map.items():
        by_c: list[np.ndarray] = [np.empty(0, dtype=np.float64) for _ in range(n_c)]
        tmp: dict[int, list[float]] = defaultdict(list)
        for val, c in zip(w_arr.tolist(), cl_arr.tolist()):
            tmp[c_to_id[c]].append(val)
        for cid, vals in tmp.items():
            by_c[cid] = np.asarray(vals, dtype=np.float64)
        pair_lists[pk] = by_c

    obs = float(np.mean([w_arr.mean() for w_arr, _ in pair_wins_map.values()]))
    rng = np.random.default_rng(seed)
    boot = np.empty(draws, dtype=np.float64)
    for b in range(draws):
        picks = rng.integers(0, n_c, size=n_c)
        p_means = []
        for pk, by_c in pair_lists.items():
            parts = [by_c[p] for p in picks if by_c[p].size > 0]
            p_means.append(float(np.concatenate(parts).mean()) if parts else math.nan)
        boot[b] = float(np.nanmean(p_means))
    ci_lo, ci_hi = [float(v) for v in np.quantile(boot, [0.025, 0.975])]
    return {
        "n_pairs": len(pair_wins_map),
        "n_clusters": int(n_c),
        "macro_win_rate": obs,
        "ci_low": ci_lo,
        "ci_high": ci_hi,
    }


def _macro_delta_bootstrap(
    cand_map: dict[str, tuple[np.ndarray, np.ndarray]],
    base_map: dict[str, tuple[np.ndarray, np.ndarray]],
    *,
    draws: int = 2000,
    seed: int = RANDOM_SEED_BASE + 23,
) -> dict[str, Any]:
    """Paired cluster bootstrap for equal-weight macro-average (cand - base) win-rate delta."""
    all_clusters = sorted({c for _, cl in cand_map.values() for c in cl.tolist()})
    c_to_id = {c: i for i, c in enumerate(all_clusters)}
    n_c = len(all_clusters)
    diff_lists = {}
    for pk in cand_map:
        wc, cl = cand_map[pk]
        wb, _ = base_map[pk]
        d_arr = wc - wb
        by_c: list[np.ndarray] = [np.empty(0, dtype=np.float64) for _ in range(n_c)]
        tmp: dict[int, list[float]] = defaultdict(list)
        for val, c in zip(d_arr.tolist(), cl.tolist()):
            tmp[c_to_id[c]].append(val)
        for cid, vals in tmp.items():
            by_c[cid] = np.asarray(vals, dtype=np.float64)
        diff_lists[pk] = by_c

    obs = float(np.mean([cand_map[pk][0].mean() - base_map[pk][0].mean() for pk in cand_map]))
    rng = np.random.default_rng(seed)
    boot = np.empty(draws, dtype=np.float64)
    for b in range(draws):
        picks = rng.integers(0, n_c, size=n_c)
        p_means = []
        for pk, by_c in diff_lists.items():
            parts = [by_c[p] for p in picks if by_c[p].size > 0]
            p_means.append(float(np.concatenate(parts).mean()) if parts else math.nan)
        boot[b] = float(np.nanmean(p_means))
    ci_lo, ci_hi = [float(v) for v in np.quantile(boot, [0.025, 0.975])]
    return {
        "delta_macro_win_rate": obs,
        "ci_low": ci_lo,
        "ci_high": ci_hi,
    }


def _match_disjoint_triplets(
    cands: list[dict[str, Any]],
    qvecs: np.ndarray,
    *,
    l2_limit: float = TERMINAL_L2_LIMIT,
    target: int = TARGET_TRIPLETS_PER_PAIR,
    seed: int = RANDOM_SEED_BASE,
) -> tuple[list[tuple[int, int, int, float, float, int, int]], dict[str, Any]]:
    """Greedy strictly 1-to-1 disjoint matching of (Q, P, N) triplets within same TF & cross-symbol."""
    rng = np.random.default_rng(seed)
    pool_a_by_tf: dict[str, list[int]] = defaultdict(list)
    pool_b_by_tf: dict[str, list[int]] = defaultdict(list)
    for i, c in enumerate(cands):
        if c["is_p_first"]:
            pool_a_by_tf[c["timeframe"]].append(i)
        else:
            pool_b_by_tf[c["timeframe"]].append(i)

    # Round-robin across timeframes for balanced representation
    tfs = sorted(pool_a_by_tf.keys())
    used = np.zeros(len(cands), dtype=bool)
    triplets: list[tuple[int, int, int, float, float, int, int]] = []
    fail_reasons: dict[str, int] = defaultdict(int)

    # Precompute arrays per TF for fast vectorized L2 distance lookup
    tf_arrays = {}
    for tf in tfs:
        ia = np.asarray(pool_a_by_tf[tf], dtype=np.int64)
        ib = np.asarray(pool_b_by_tf[tf], dtype=np.int64)
        rng.shuffle(ia)
        tf_arrays[tf] = {
            "ia": ia,
            "ib": ib,
            "qa": qvecs[ia],
            "qb": qvecs[ib],
            "sa": np.array([cands[k]["symbol"] for k in ia]),
            "sb": np.array([cands[k]["symbol"] for k in ib]),
            "ga": np.array([cands[k]["abs_gap"] for k in ia], dtype=np.int32),
            "gb": np.array([cands[k]["abs_gap"] for k in ib], dtype=np.int32),
            "cursor": 0,
        }

    active_tfs = [tf for tf in tfs if len(tf_arrays[tf]["ia"]) >= 2 and len(tf_arrays[tf]["ib"]) >= 1]
    while active_tfs and len(triplets) < target:
        next_active = []
        for tf in active_tfs:
            if len(triplets) >= target:
                break
            st = tf_arrays[tf]
            ia = st["ia"]
            matched_one = False
            while st["cursor"] < len(ia):
                pos_q = st["cursor"]
                st["cursor"] += 1
                iq = int(ia[pos_q])
                if used[iq]:
                    continue
                vq = st["qa"][pos_q]
                sq = st["sa"][pos_q]
                gq = int(st["ga"][pos_q])

                # Candidate P in Pool A: unused, cross-symbol, L2 < l2_limit
                avail_a = (~used[ia]) & (st["sa"] != sq)
                if not np.any(avail_a):
                    fail_reasons["no_avail_P_cross_symbol"] += 1
                    continue
                d_a = np.linalg.norm(st["qa"] - vq[None, :], axis=1)
                ok_p = avail_a & (d_a < l2_limit)
                if not np.any(ok_p):
                    fail_reasons["no_P_within_L2_015"] += 1
                    continue

                # Candidate N in Pool B: unused, cross-symbol, L2 < l2_limit
                ib = st["ib"]
                avail_b = (~used[ib]) & (st["sb"] != sq)
                if not np.any(avail_b):
                    fail_reasons["no_avail_N_cross_symbol"] += 1
                    continue
                d_b = np.linalg.norm(st["qb"] - vq[None, :], axis=1)
                ok_n = avail_b & (d_b < l2_limit)
                if not np.any(ok_n):
                    fail_reasons["no_N_within_L2_015"] += 1
                    continue

                # Best P and best N matching |u_p - u_q| closely while minimizing L2 distance
                p_idx_local = np.flatnonzero(ok_p)
                p_scores = np.abs(st["ga"][p_idx_local] - gq) + 5.0 * d_a[p_idx_local]
                best_p_loc = int(p_idx_local[int(np.argmin(p_scores))])
                ip = int(ia[best_p_loc])

                n_idx_local = np.flatnonzero(ok_n)
                n_scores = np.abs(st["gb"][n_idx_local] - gq) + 5.0 * d_b[n_idx_local]
                best_n_loc = int(n_idx_local[int(np.argmin(n_scores))])
                in_ = int(ib[best_n_loc])

                used[iq] = True
                used[ip] = True
                used[in_] = True
                triplets.append((
                    iq,
                    ip,
                    in_,
                    float(d_a[best_p_loc]),
                    float(d_b[best_n_loc]),
                    abs(int(st["ga"][best_p_loc]) - gq),
                    abs(int(st["gb"][best_n_loc]) - gq),
                ))
                matched_one = True
                break
            if matched_one or st["cursor"] < len(ia):
                next_active.append(tf)
        active_tfs = next_active

    stats = {
        "n_pool_total": len(cands),
        "n_pool_p_first": sum(len(v) for v in pool_a_by_tf.values()),
        "n_pool_q_first": sum(len(v) for v in pool_b_by_tf.values()),
        "n_triplets_matched": len(triplets),
        "n_unique_windows_used": int(used.sum()),
        "strict_disjoint_3x_check": int(used.sum()) == 3 * len(triplets),
        "target_met_ge_1000": len(triplets) >= 1000,
        "mean_l2_qp": float(np.mean([t[3] for t in triplets])) if triplets else math.nan,
        "mean_l2_qn": float(np.mean([t[4] for t in triplets])) if triplets else math.nan,
        "max_l2_qp": float(np.max([t[3] for t in triplets])) if triplets else math.nan,
        "max_l2_qn": float(np.max([t[4] for t in triplets])) if triplets else math.nan,
        "mean_abs_gap_diff_qp": float(np.mean([t[5] for t in triplets])) if triplets else math.nan,
        "mean_abs_gap_diff_qn": float(np.mean([t[6] for t in triplets])) if triplets else math.nan,
        "unmatched_query_reasons": dict(fail_reasons),
    }
    return triplets, stats


def _load_pre2020_ohlc_bases(store: w.Store, meta: dict[str, dict[str, str]]) -> tuple[list[Any], list[np.ndarray]]:
    """Load <=2019 OHLC via isolated pushdown reader aligned 1-to-1 with r4 NPZ pretrain prefix."""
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
            module="D2_W1",
            expected_symbol=info["symbol"],
            log_access=False,
        )
        n_pre = len(df)
        assert n_pre <= len(store.x[fi]), f"OHLC len {n_pre} > NPZ len {len(store.x[fi])} for {npz_name}"
        if n_pre == 0:
            assert len(store.ends[fi]) == 0, f"Nonempty pre2020 ends for empty <=2019 OHLC file {npz_name}"
            bases.append(None)
            close_ts_list.append(np.empty(0, dtype=np.int64))
            continue
        if len(store.ends[fi]) > 0:
            assert int(store.ends[fi].max()) < n_pre, f"End index exceeds <=2019 OHLC len for {npz_name}"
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

    from .common import record_data_access
    record_data_access(
        module="D2_W1_pre2020_corpus",
        source="runs/kaggle_batch0_20261212/package/* (279 files)",
        symbols=sorted(syms_seen),
        max_ts=max_ts,
        cutoff_enforced=f"shanghai_ts<{CUTOFF_2020_SHANGHAI}",
        pushdown_filter=f"[('close_ts', '<', {CUTOFF_2020_SHANGHAI})]",
        rows_read=total_rows,
    )
    return bases, close_ts_list


def run_d2_triplet_and_w1(
    store: w.Store,
    meta: dict[str, dict[str, str]],
    bases: list[Any],
    close_ts_list: list[np.ndarray],
    arm_dirs: dict[str, dict[int, Path]],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Execute D2.2 A'' shared-query triplets + W1.7 W64/W128/W256 & W1-full/W1-no-order on IDENTICAL endpoints."""
    t0 = time.perf_counter()

    # 1. Verify D2.1 s_ref exact consistency between OHLC v*_p and NPZ features89 on fixed 4096 rank windows
    rank_pairs = store.rank_pairs
    x_rank_m3, m_rank_m3 = store.windows(rank_pairs)
    s_ref_rank_npz = compute_s_ref_from_r4_features(x_rank_m3[:, 127, :], m_rank_m3[:, 127, :])
    s_ref_rank_ohlc = np.array([int(bases[int(fi)].s_ref[int(e)]) for fi, e in rank_pairs], dtype=np.int8)
    s_ref_agree = float(np.mean(s_ref_rank_npz == s_ref_rank_ohlc))
    n_rank_dir_undef = int((s_ref_rank_ohlc == 0).sum())

    # Reference pool stats for S0 (direction-unified terminal 83D) and W1 (at W64/W128/W256) on valid rank4096 subset (e>=255)
    rank_w256_mask = np.array([
        int(e) >= 255 and bases[int(fi)].valid_atr[int(e) - 255 : int(e) + 1].all() and int(bases[int(fi)].s_ref[int(e)]) != 0
        for fi, e in rank_pairs
    ], dtype=bool)
    rank_w256_pairs = rank_pairs[rank_w256_mask]
    s_ref_r256 = s_ref_rank_ohlc[rank_w256_mask]

    x_r256_last_dir = _direction_unify_r4_bar(x_rank_m3[rank_w256_mask, 127, :83], s_ref_r256)
    s0_mu = x_r256_last_dir.mean(axis=0)
    s0_sd = np.where(x_r256_last_dir.std(axis=0) > 1e-8, x_r256_last_dir.std(axis=0), 1.0)

    # W1 MA60/MA120 capture completeness + reference pool standardization across W64, W128, W256 (shared endpoints!)
    w1_ref_stats: dict[int, dict[str, Any]] = {}
    w1_capture_rates: dict[str, Any] = {}
    for win_len in W1_WINDOWS:
        rows_ref = [extract_w1_at_bar(bases[int(fi)], int(e), window=win_len) for fi, e in rank_w256_pairs]
        X_ref, V_ref = w1_rows_to_matrix(rows_ref, W1_SCHEMA["w1_full"])
        mu_w = np.nanmean(X_ref, axis=0)
        mu_w = np.where(np.isfinite(mu_w), mu_w, 0.0)
        sd_w = np.nanstd(X_ref, axis=0)
        sd_w = np.where(np.isfinite(sd_w) & (sd_w > 1e-8), sd_w, 1.0)
        w1_ref_stats[win_len] = {"mu": mu_w, "sd": sd_w}

        c60 = np.array([r["a_turn_conf_60"] for r in rows_ref], dtype=np.float64)
        c120 = np.array([r["a_turn_conf_120"] for r in rows_ref], dtype=np.float64)
        rail20 = np.mean([r["rail_10_20_support"] for r in rows_ref])
        rail35 = np.mean([r["rail_20_35_support"] for r in rows_ref])
        rail60 = np.mean([r["rail_35_60_support"] for r in rows_ref])
        sub_b = np.array([r["subwave_bucket"] for r in rows_ref])
        w1_capture_rates[f"W{win_len}"] = {
            "n_shared_rank_windows": int(len(rank_w256_pairs)),
            "ma60_turn_capture_rate": float(np.mean(c60 > 0.5)),
            "ma120_turn_capture_rate": float(np.mean(c120 > 0.5)),
            "ma60_and_ma120_both_capture_rate": float(np.mean((c60 > 0.5) & (c120 > 0.5))),
            "steady_rail_rate_10_20": float(rail20),
            "steady_rail_rate_20_35": float(rail35),
            "steady_rail_rate_35_60": float(rail60),
            "subwave_bucket_dist": {str(k): int(np.sum(sub_b == k)) for k in (0, 1, 2, 3)},
        }

    # 2. Extract eligible non-overlapping turning-order candidates for all 4 A'' pairs (shared W256 eligibility!)
    pair_triplets: dict[str, list[tuple[int, int, int, float, float, int, int]]] = {}
    pair_cands: dict[str, list[dict[str, Any]]] = {}
    pair_match_stats: dict[str, dict[str, Any]] = {}
    dir_undef_total = 0
    eligible_w256_total = 0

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
        e256 = e256[ok_win]
        eligible_w256_total += int(len(e256))
        dir_undef_total += int(np.sum(base.s_ref[e256] == 0))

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

            # Confirmed turn u_p, u_q in last 32 bars [e-31 .. e] (slice [e-33 .. e] len 34)
            idx34 = good[:, None] - np.arange(33, -1, -1)[None, :]
            sgn = s_ref_g[:, None].astype(np.float64)
            d_p = sgn * base.v_star[p_ma][idx34]
            d_q = sgn * base.v_star[q_ma][idx34]
            u_p = confirmed_turn_pos(d_p)  # increasing bar index in [0..31]; u_p < u_q => p turned first
            u_q = confirmed_turn_pos(d_q)
            ok_turn = (u_p >= 0) & (u_q >= 0) & (np.abs(u_p - u_q) >= MIN_TURN_GAP)
            if not np.any(ok_turn):
                continue

            good = good[ok_turn]
            s_ref_g = s_ref_g[ok_turn]
            u_p = u_p[ok_turn]
            u_q = u_q[ok_turn]

            # Causal non-overlapping deduplication >= 32 bars within each series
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
                    "fi": fi,
                    "end": e,
                    "symbol": sym,
                    "timeframe": tf,
                    "close_ts": int(cts[e]),
                    "time_block": f"{sym}|blk{int(cts[e]) // (30 * 86400)}",
                    "s_ref": int(sg),
                    "u_p": int(up_i),
                    "u_q": int(uq_i),
                    "tau_p": int(31 - up_i),
                    "tau_q": int(31 - uq_i),
                    "is_p_first": bool(up_i < uq_i),
                    "abs_gap": int(abs(up_i - uq_i)),
                })
                raw_vecs_by_tf[tf].append(vec5)
                cand_idx_by_tf[tf].append(cidx)

        qvecs = np.zeros((len(cands_p), 5), dtype=np.float64)
        for tf, vlist in raw_vecs_by_tf.items():
            mat = np.vstack(vlist)
            qv = _empirical_quantiles_01(mat)
            for loc_i, cidx in enumerate(cand_idx_by_tf[tf]):
                qvecs[cidx] = qv[loc_i]

        trips, mstats = _match_disjoint_triplets(
            cands_p,
            qvecs,
            l2_limit=TERMINAL_L2_LIMIT,
            target=TARGET_TRIPLETS_PER_PAIR,
            seed=RANDOM_SEED_BASE + p_ma * 100 + q_ma,
        )
        pair_cands[pkey] = cands_p
        pair_triplets[pkey] = trips
        pair_match_stats[pkey] = mstats

    # 3. Collect all unique (fi, end, s_ref) windows referenced across all 4 pairs' triplets
    unique_keys: list[tuple[int, int, int]] = []
    key_to_uid: dict[tuple[int, int, int], int] = {}
    triplet_uid_arrays: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}

    for p_ma, q_ma in A2_PAIRS:
        pkey = f"{p_ma}_{q_ma}"
        cands_p = pair_cands[pkey]
        trips = pair_triplets[pkey]
        q_uids, p_uids, n_uids, clusters = [], [], [], []
        for iq, ip, in_, _, _, _, _ in trips:
            for idx_item, target_list in ((iq, q_uids), (ip, p_uids), (in_, n_uids)):
                c = cands_p[idx_item]
                k = (c["fi"], c["end"], c["s_ref"])
                if k not in key_to_uid:
                    key_to_uid[k] = len(unique_keys)
                    unique_keys.append(k)
                target_list.append(key_to_uid[k])
            clusters.append(cands_p[iq]["time_block"])
        triplet_uid_arrays[pkey] = (
            np.asarray(q_uids, dtype=np.int64),
            np.asarray(p_uids, dtype=np.int64),
            np.asarray(n_uids, dtype=np.int64),
            np.asarray(clusters),
        )

    n_uniq = len(unique_keys)
    uniq_pairs_arr = np.array([(fi, e) for fi, e, _ in unique_keys], dtype=np.int64)
    uniq_sref_arr = np.array([sg for _, _, sg in unique_keys], dtype=np.int8)

    # 4. Build S0 (dir-unified terminal 83D) and S1 (32-bar directed v*_p trajectory across MA_POOL_W1 = 224D)
    X_u_m3, M_u_m3 = store.windows(uniq_pairs_arr)
    S0_raw = _direction_unify_r4_bar(X_u_m3[:, 127, :83], uniq_sref_arr)
    S0_unit = _unit_rows((S0_raw - s0_mu[None, :]) / s0_sd[None, :])

    S1_mat = np.empty((n_uniq, 32 * len(MA_POOL_W1)), dtype=np.float64)
    for uid, (fi, e, sg) in enumerate(unique_keys):
        base = bases[fi]
        cols_32 = [float(sg) * base.v_star[p][e - 31 : e + 1] for p in MA_POOL_W1]
        S1_mat[uid] = np.concatenate(cols_32)
    S1_unit = _unit_rows(S1_mat)

    # Also evaluate S1_pair_only (32 x 2 = 64D for just the tested pair (p,q)) as diagnostic complement
    # Compute all S0, S1, S2, S3, and W1 spaces
    space_results: dict[str, Any] = {}
    recompute_rows: list[dict[str, Any]] = []

    def _eval_space_unit(space_name: str, U: np.ndarray, record_recompute: bool = False) -> tuple[dict[str, Any], dict[str, tuple[np.ndarray, np.ndarray]]]:
        per_pair = {}
        wins_map = {}
        for p_ma, q_ma in A2_PAIRS:
            pkey = f"{p_ma}_{q_ma}"
            qu, pu, nu, cl = triplet_uid_arrays[pkey]
            if len(qu) == 0:
                per_pair[pkey] = {"status": "EMPTY", "n_triplets": 0}
                continue
            d_qp = _cosine_dist_batch(U[qu], U[pu])
            d_qn = _cosine_dist_batch(U[qu], U[nu])
            per_pair[pkey] = _triplet_win_stats(d_qp, d_qn, cl, seed=RANDOM_SEED_BASE + p_ma * 10 + q_ma)
            wins_arr = (d_qp < d_qn).astype(np.float64) + 0.5 * (d_qp == d_qn).astype(np.float64)
            wins_map[pkey] = (wins_arr, cl)
            if record_recompute:
                for ti in range(len(qu)):
                    cl_hash = hashlib.sha256(str(cl[ti]).encode("utf-8")).hexdigest()[:12]
                    recompute_rows.append({
                        "space": space_name,
                        "pair": pkey,
                        "triplet_idx": ti,
                        "cluster_hash": cl_hash,
                        "d_qp": float(d_qp[ti]),
                        "d_qn": float(d_qn[ti]),
                    })
        macro = _macro_win_bootstrap(wins_map) if len(wins_map) == len(A2_PAIRS) else {"status": "INCOMPLETE_PAIRS"}
        return {"per_pair": per_pair, "macro_avg": macro}, wins_map

    s0_res, s0_wins = _eval_space_unit("S0_terminal_83d_dir", S0_unit, record_recompute=True)
    s1_res, s1_wins = _eval_space_unit("S1_slope_traj32_224d", S1_unit, record_recompute=True)
    space_results["S0_terminal_83d_dir"] = s0_res
    space_results["S1_slope_traj32_224d"] = s1_res

    # Evaluate S2 (frozen 112D even) and S3 (frozen 128D dir-aligned) across all 9 pretrained + M3 init controls
    encoder_wins: dict[str, dict[str, tuple[np.ndarray, np.ndarray]]] = {}
    for lvl in LEVELS:
        n_ch = w.SLICES[lvl]
        X_lvl = X_u_m3[:, :, :n_ch]
        M_lvl = M_u_m3[:, :, :n_ch]
        for sd in SEEDS:
            ad = Path(arm_dirs[lvl][sd])
            which_list = ("pretrained", "init") if lvl == "M3" else ("pretrained",)
            for which in which_list:
                model = load_verified_model(ad, which, lvl, sd)
                # Center on fixed 4096 rank windows (no fitting on triplets!)
                if which == "pretrained":
                    z_rk = np.load(ad / "rank_raw.npy", allow_pickle=False)
                else:
                    z_rk_list = []
                    with torch.no_grad():
                        for i in range(0, len(x_rank_m3), 128):
                            z_rk_list.append(
                                model(
                                    torch.from_numpy(x_rank_m3[i : i + 128, :, :n_ch]),
                                    torch.from_numpy(m_rank_m3[i : i + 128, :, :n_ch]),
                                )[0].cpu().numpy()
                            )
                    z_rk = np.concatenate(z_rk_list, axis=0)

                z_rk_even_mu = z_rk[:, :112].mean(axis=0, dtype=np.float64)
                z_rk_al = np.concatenate([z_rk[:, :112].astype(np.float64), s_ref_rank_ohlc[:, None] * z_rk[:, 112:].astype(np.float64)], axis=1)
                z_rk_al_mu = z_rk_al.mean(axis=0)

                zs = []
                with torch.no_grad():
                    for i in range(0, n_uniq, 128):
                        zs.append(
                            model(
                                torch.from_numpy(X_lvl[i : i + 128]),
                                torch.from_numpy(M_lvl[i : i + 128]),
                            )[0].cpu().numpy()
                        )
                Z = np.concatenate(zs, axis=0)
                Z_s2 = _unit_rows(Z[:, :112].astype(np.float64) - z_rk_even_mu[None, :])
                Z_s3 = _unit_rows(
                    np.concatenate([Z[:, :112].astype(np.float64), uniq_sref_arr[:, None] * Z[:, 112:].astype(np.float64)], axis=1)
                    - z_rk_al_mu[None, :]
                )

                tag = f"{which}_{lvl}_s{sd}"
                rec_rc = (lvl == "M3" and which == "pretrained")
                r_s2, w_s2 = _eval_space_unit(f"S2_{tag}", Z_s2, record_recompute=rec_rc)
                r_s3, w_s3 = _eval_space_unit(f"S3_{tag}", Z_s3, record_recompute=rec_rc)
                r_s2["delta_vs_S0"] = _macro_delta_bootstrap(w_s2, s0_wins)
                r_s3["delta_vs_S0"] = _macro_delta_bootstrap(w_s3, s0_wins)
                r_s3["delta_vs_S2"] = _macro_delta_bootstrap(w_s3, w_s2)
                space_results[f"S2_{tag}"] = r_s2
                space_results[f"S3_{tag}"] = r_s3
                encoder_wins[f"S2_{tag}"] = w_s2
                encoder_wins[f"S3_{tag}"] = w_s3

    # 3-seed macro summaries per layer for S2 and S3
    layer_summaries: dict[str, Any] = {}
    for lvl in LEVELS:
        for sp_prefix in ("S2", "S3"):
            keys_3 = [f"{sp_prefix}_pretrained_{lvl}_s{sd}" for sd in SEEDS]
            macros = [space_results[k]["macro_avg"]["macro_win_rate"] for k in keys_3]
            d_s0 = [space_results[k]["delta_vs_S0"]["delta_macro_win_rate"] for k in keys_3]
            per_p = {
                f"{p}_{q}": float(np.mean([space_results[k]["per_pair"][f"{p}_{q}"]["win_rate"] for k in keys_3]))
                for p, q in A2_PAIRS
            }
            layer_summaries[f"{sp_prefix}_{lvl}_3seed_mean"] = {
                "macro_win_rate_mean": float(np.mean(macros)),
                "macro_win_rate_per_seed": {str(sd): space_results[f"{sp_prefix}_pretrained_{lvl}_s{sd}"]["macro_avg"]["macro_win_rate"] for sd in SEEDS},
                "delta_vs_S0_mean": float(np.mean(d_s0)),
                "per_pair_mean": per_p,
            }

    # 5. Evaluate W1 white-box grammar at W64, W128, W256 on IDENTICAL shared triplet windows!
    w1_by_window: dict[str, Any] = {}
    full_cols = W1_SCHEMA["w1_full"]
    col_to_idx = {c: i for i, c in enumerate(full_cols)}

    w1_block_subsets = {
        "W1_full": W1_SCHEMA["w1_full"],
        "W1_no_order": W1_SCHEMA["w1_no_order"],
        "block_A_kin": W1_SCHEMA["block_a_kin"],
        "block_A_subwave": W1_SCHEMA["block_a_subwave"],
        "block_A_timing": W1_SCHEMA["block_a_timing"],
        "block_B_order": W1_SCHEMA["block_b_order"],
        "block_C_rail": W1_SCHEMA["block_c_rail"],
        "block_D_fan": W1_SCHEMA["block_d_fan"],
        "block_F_exitwin": W1_SCHEMA["block_f_exitwin"],
    }

    for win_len in W1_WINDOWS:
        t_w = time.perf_counter()
        rows_u = [extract_w1_at_bar(bases[fi], e, window=win_len, side_override=sg) for fi, e, sg in unique_keys]
        X_u, _ = w1_rows_to_matrix(rows_u, full_cols)
        mu_w = w1_ref_stats[win_len]["mu"]
        sd_w = w1_ref_stats[win_len]["sd"]
        Z_std = (X_u - mu_w[None, :]) / sd_w[None, :]
        Z_std = np.where(np.isfinite(Z_std), np.clip(Z_std, -8.0, 8.0), 0.0)

        sub_evals = {}
        for sub_name, cols_sub in w1_block_subsets.items():
            c_idx = [col_to_idx[c] for c in cols_sub]
            U_sub = _unit_rows(Z_std[:, c_idx])
            rec_rc = (win_len == 128 and sub_name in ("W1_full", "W1_no_order"))
            res_sub, wins_sub = _eval_space_unit(f"{sub_name}_W{win_len}", U_sub, record_recompute=rec_rc)
            res_sub["n_features"] = len(cols_sub)
            res_sub["delta_vs_S0"] = _macro_delta_bootstrap(wins_sub, s0_wins)
            res_sub["delta_vs_S1"] = _macro_delta_bootstrap(wins_sub, s1_wins)
            sub_evals[sub_name] = res_sub

        # Pair-specific masked no-order (drops ONLY tested pair's p/q timing & order features while keeping other MAs)
        pair_masked_per_pair = {}
        pair_masked_wins = {}
        for p_ma, q_ma in A2_PAIRS:
            pkey = f"{p_ma}_{q_ma}"
            drop_tokens = {
                f"a_turn_conf_{p_ma}", f"a_onset_age_{p_ma}", f"a_confirm_age_{p_ma}", f"a_impulse_{p_ma}", f"a_pre_slope_{p_ma}",
                f"a_turn_conf_{q_ma}", f"a_onset_age_{q_ma}", f"a_confirm_age_{q_ma}", f"a_impulse_{q_ma}", f"a_pre_slope_{q_ma}",
                f"b_dtau_{p_ma}_{q_ma}", f"b_order_sign_{p_ma}_{q_ma}",
                "b_sig_code", "b_sig_slow_mid_fast", "b_sig_fast_surge", "b_sig_sync_ignition",
            }
            keep_idx = [i for i, c in enumerate(full_cols) if c not in drop_tokens]
            U_pm = _unit_rows(Z_std[:, keep_idx])
            qu, pu, nu, cl = triplet_uid_arrays[pkey]
            d_qp = _cosine_dist_batch(U_pm[qu], U_pm[pu])
            d_qn = _cosine_dist_batch(U_pm[qu], U_pm[nu])
            pair_masked_per_pair[pkey] = _triplet_win_stats(d_qp, d_qn, cl, seed=RANDOM_SEED_BASE + 500 + p_ma)
            w_arr = (d_qp < d_qn).astype(np.float64) + 0.5 * (d_qp == d_qn).astype(np.float64)
            pair_masked_wins[pkey] = (w_arr, cl)
        sub_evals["W1_pair_masked_no_order"] = {
            "per_pair": pair_masked_per_pair,
            "macro_avg": _macro_win_bootstrap(pair_masked_wins),
            "delta_vs_S0": _macro_delta_bootstrap(pair_masked_wins, s0_wins),
            "note": "Drops tested pair (p,q) turning ages/impulses/order & EventOrderSignature while retaining non-tested lines.",
        }

        w1_by_window[f"W{win_len}"] = {
            "window": win_len,
            "seconds": round(time.perf_counter() - t_w, 2),
            "capture_and_activation_on_rank4096": w1_capture_rates[f"W{win_len}"],
            "a2_evaluations": sub_evals,
        }

    # Load historical Batch 1 A' for preservation
    old_a_prime = json.loads((BATCH1_OUT / "temporal_diagnostics_r4.json").read_text(encoding="utf-8"))["diag_A_prime"]

    # Export anonymized triplet distances for Muse cloud recomputation
    RECOMPUTE_DIR.mkdir(parents=True, exist_ok=True)
    rc_path = RECOMPUTE_DIR / "d2_triplet_distances.parquet"
    pd.DataFrame(recompute_rows).to_parquet(rc_path, index=False)

    d2_triplet_out = {
        "module": "D2_TRIPLET",
        "status": "PASS",
        "seconds": round(time.perf_counter() - t0, 2),
        "direction_unification": {
            "formula": "s_ref = sign(v*_60(t) + 0.5*v*_120(t)); fallback sign(v*_120(t)); else 0 (direction_undefined)",
            "v_star_formula": "((MA_p(t) - MA_p(t-1)) / ATR14(t)) * sqrt(p/20)",
            "rank4096_ohlc_vs_npz_exact_agreement": s_ref_agree,
            "rank4096_direction_undefined_count": n_rank_dir_undef,
            "corpus_w256_eligible_total": eligible_w256_total,
            "corpus_w256_direction_undefined_total": dir_undef_total,
        },
        "triplet_construction": {
            "pairs": [list(p) for p in A2_PAIRS],
            "terminal_l2_limit": TERMINAL_L2_LIMIT,
            "min_turn_gap_bars": MIN_TURN_GAP,
            "series_non_overlap_bars": NON_OVERLAP_BARS,
            "strict_disjoint_1to1_windows": True,
            "shared_w256_eligibility": True,
            "unique_encoded_windows_total": n_uniq,
            "per_pair_stats": pair_match_stats,
        },
        "layer_3seed_summaries": layer_summaries,
        "spaces": space_results,
        "historical_batch1_A_prime_preserved": {
            "pooled_core3_models": {k: v["pooled_core3"] for k, v in old_a_prime["models"].items()},
        },
        "recompute_evidence_file": str(rc_path.relative_to(ROOT)),
        "recompute_evidence_sha256": sha256_file(rc_path),
    }

    w1_grammar_out = {
        "module": "W1_GRAMMAR",
        "status": "PASS",
        "primary_window": 128,
        "schema_counts": {k: len(v) for k, v in W1_SCHEMA.items()},
        "schema_columns": W1_SCHEMA,
        "w128_summary": w1_by_window["W128"],
        "anti_self_proof_comparison_W128": {
            "S0_terminal_83d": s0_res["macro_avg"],
            "S1_slope_traj32": s1_res["macro_avg"],
            "W1_full_W128": w1_by_window["W128"]["a2_evaluations"]["W1_full"]["macro_avg"],
            "W1_full_delta_vs_S0": w1_by_window["W128"]["a2_evaluations"]["W1_full"]["delta_vs_S0"],
            "W1_no_order_W128": w1_by_window["W128"]["a2_evaluations"]["W1_no_order"]["macro_avg"],
            "W1_no_order_delta_vs_S0": w1_by_window["W128"]["a2_evaluations"]["W1_no_order"]["delta_vs_S0"],
            "W1_pair_masked_no_order_W128": w1_by_window["W128"]["a2_evaluations"]["W1_pair_masked_no_order"]["macro_avg"],
            "W1_pair_masked_delta_vs_S0": w1_by_window["W128"]["a2_evaluations"]["W1_pair_masked_no_order"]["delta_vs_S0"],
        },
        "block_f_caveat": "F_{p,k} is a mechanical null conditional probability under known exit queue, NOT a validated future return probability. F_5,5 is explicitly k_ge_p_degenerate (NaN).",
    }

    w1_window_out = {
        "module": "W1_WINDOW_SENSITIVITY",
        "status": "PASS",
        "windows_compared": list(W1_WINDOWS),
        "shared_endpoints_verified": True,
        "by_window": w1_by_window,
        "note": "Sensitivity analysis only; NEVER select best-performing window post hoc to replace W128.",
    }
    return d2_triplet_out, w1_grammar_out, w1_window_out


def _iaaft_permutation(series_r: np.ndarray, rng: np.random.Generator, n_iter: int = 20) -> np.ndarray:
    """Iterative Amplitude Adjusted Fourier Transform returning an EXACT permutation of series_r indices.

    Preserves exact marginal distribution (100% exact permutation) and closely matches power spectrum & linear ACF.
    """
    x = np.asarray(series_r, dtype=np.float64)
    n = len(x)
    sort_idx = np.argsort(x, kind="mergesort")
    x_sorted = x[sort_idx]
    target_amp = np.abs(np.fft.rfft(x))

    # Initialize with random permutation
    perm = rng.permutation(n)
    y = x[perm].copy()
    for _ in range(n_iter):
        fy = np.fft.rfft(y)
        phase = np.angle(fy)
        y_spec = np.fft.irfft(target_amp * np.exp(1j * phase), n=n)
        rank_order = np.argsort(np.argsort(y_spec, kind="mergesort"), kind="mergesort")
        y = x_sorted[rank_order]

    # Map final sorted positions back to exact original indices
    final_rank = np.argsort(np.argsort(y, kind="mergesort"), kind="mergesort")
    return sort_idx[final_rank]


def generate_ohlc_iaaft_surrogate(df: pd.DataFrame, seed: int) -> tuple[pd.DataFrame, dict[str, float]]:
    """Construct strictly OHLC-valid IAAFT surrogate on <=2019 series + return preservation diagnostics."""
    o = df["open"].to_numpy(np.float64)
    h = df["high"].to_numpy(np.float64)
    l = df["low"].to_numpy(np.float64)
    c = df["close"].to_numpy(np.float64)
    rng = np.random.default_rng(seed)

    r_close = np.log(c[1:] / c[:-1])
    gap = np.log(o[1:] / c[:-1])
    oc = r_close - gap
    top = np.maximum(o[1:], c[1:])
    bot = np.minimum(o[1:], c[1:])
    uw = np.log(np.maximum(h[1:], top) / top)
    lw = np.log(bot / np.minimum(l[1:], bot))

    perm = _iaaft_permutation(r_close, rng, n_iter=20)
    r_new = r_close[perm]
    log_c = math.log(c[0]) + np.r_[0.0, np.cumsum(r_new)]
    c_new = np.exp(log_c)
    o_new = np.empty_like(o)
    h_new = np.empty_like(h)
    l_new = np.empty_like(l)
    o_new[0], h_new[0], l_new[0] = o[0], h[0], l[0]
    o_new[1:] = c_new[:-1] * np.exp(gap[perm])
    t_new = np.maximum(o_new[1:], c_new[1:])
    b_new = np.minimum(o_new[1:], c_new[1:])
    h_new[1:] = t_new * np.exp(uw[perm])
    l_new[1:] = b_new * np.exp(-lw[perm])

    # Preservation diagnostics (honest numeric checks: amplitude, ACF 1..10, log-power spectrum)
    ks_stat = float(ks_2samp(r_close, r_new).statistic)

    def _acf(arr: np.ndarray, max_lag: int = 10) -> np.ndarray:
        xc = arr - arr.mean()
        v = float(np.dot(xc, xc))
        if v <= 1e-18:
            return np.zeros(max_lag)
        return np.array([float(np.dot(xc[:-lag], xc[lag:]) / v) for lag in range(1, max_lag + 1)])

    acf_r = _acf(r_close, 10)
    acf_s = _acf(r_new, 10)
    acf_mae = float(np.mean(np.abs(acf_r - acf_s)))
    p_r = np.log(np.abs(np.fft.rfft(r_close)) ** 2 + 1e-18)
    p_s = np.log(np.abs(np.fft.rfft(r_new)) ** 2 + 1e-18)
    spec_mae = float(np.mean(np.abs(p_r - p_s)))
    spec_corr = float(np.corrcoef(p_r, p_s)[0, 1]) if np.std(p_r) > 0 and np.std(p_s) > 0 else 0.0

    # Strict OHLC validity assertions
    assert np.all(l_new > 0) and np.all(h_new >= np.maximum(o_new, c_new) - 1e-12) and np.all(l_new <= np.minimum(o_new, c_new) + 1e-12)
    out_df = pd.DataFrame({
        "open": o_new,
        "high": h_new,
        "low": l_new,
        "close": c_new,
    })
    return out_df, {
        "ks_stat_marginal_ret": ks_stat,
        "acf10_mae": acf_mae,
        "log_spectrum_mae": spec_mae,
        "log_spectrum_corr": spec_corr,
    }


def _extract_turning_events_for_series(
    x83: np.ndarray,
    valid83: np.ndarray,
    base: Any,
    p_ma: int,
    q_ma: int,
) -> dict[int, tuple[int, int]]:
    """Return dict bar_idx -> (label_p_first, s_ref) for all eligible W128 bars in a <=2019 series."""
    n = len(x83)
    if n < 160:
        return {}
    row_ok = valid83[:, :83].all(axis=1)
    bad83 = np.r_[0, np.cumsum(~row_ok)]
    ends = np.arange(155, n, dtype=np.int64)
    ok_win = (bad83[ends + 1] - bad83[ends - 127]) == 0
    good = ends[ok_win]
    if len(good) == 0:
        return {}
    s_ref_g = base.s_ref[good]
    nz = s_ref_g != 0
    good = good[nz]
    s_ref_g = s_ref_g[nz]
    if len(good) == 0:
        return {}
    idx34 = good[:, None] - np.arange(33, -1, -1)[None, :]
    sgn = s_ref_g[:, None].astype(np.float64)
    d_p = sgn * base.v_star[p_ma][idx34]
    d_q = sgn * base.v_star[q_ma][idx34]
    u_p = confirmed_turn_pos(d_p)
    u_q = confirmed_turn_pos(d_q)
    ok_t = (u_p >= 0) & (u_q >= 0) & (np.abs(u_p - u_q) >= MIN_TURN_GAP)
    out = {}
    for e, sg, up_i, uq_i in zip(good[ok_t].tolist(), s_ref_g[ok_t].tolist(), u_p[ok_t].tolist(), u_q[ok_t].tolist()):
        out[int(e)] = (int(up_i < uq_i), int(sg))
    return out


def _group_probe_oof_preds(X: np.ndarray, y: np.ndarray, symbols: np.ndarray, n_splits: int = 5) -> np.ndarray:
    gkf = GroupKFold(n_splits=min(n_splits, len(set(symbols))))
    preds = np.empty(len(y), dtype=np.int32)
    for tr, te in gkf.split(X, y, groups=symbols):
        clf = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000, random_state=42))
        clf.fit(X[tr], y[tr])
        preds[te] = clf.predict(X[te])
    return preds


def _paired_net_bprime_bootstrap(
    y_r: np.ndarray,
    p_m_r: np.ndarray,
    p_b_r: np.ndarray,
    y_n: np.ndarray,
    p_m_n: np.ndarray,
    p_b_n: np.ndarray,
    clusters: np.ndarray,
    *,
    draws: int = 1000,
    seed: int = RANDOM_SEED_BASE,
) -> dict[str, Any]:
    uniq = np.unique(clusters)
    c_idx = [np.flatnonzero(clusters == c) for c in uniq]
    n_c = len(uniq)
    rng = np.random.default_rng(seed)
    deltas = []
    for _ in range(draws):
        picks = rng.integers(0, n_c, size=n_c)
        ix = np.concatenate([c_idx[p] for p in picks])
        yr, yn = y_r[ix], y_n[ix]
        if yr.min() == yr.max() or yn.min() == yn.max():
            continue
        dr = balanced_accuracy_score(yr, p_m_r[ix]) - balanced_accuracy_score(yr, p_b_r[ix])
        dn = balanced_accuracy_score(yn, p_m_n[ix]) - balanced_accuracy_score(yn, p_b_n[ix])
        deltas.append(dr - dn)
    ba_mr = float(balanced_accuracy_score(y_r, p_m_r))
    ba_br = float(balanced_accuracy_score(y_r, p_b_r))
    ba_mn = float(balanced_accuracy_score(y_n, p_m_n))
    ba_bn = float(balanced_accuracy_score(y_n, p_b_n))
    obs = (ba_mr - ba_br) - (ba_mn - ba_bn)
    arr = np.asarray(deltas, dtype=np.float64)
    return {
        "ba_model_real": ba_mr,
        "ba_bar_real": ba_br,
        "ba_model_null": ba_mn,
        "ba_bar_null": ba_bn,
        "real_gain_vs_bar": ba_mr - ba_br,
        "null_gain_vs_bar": ba_mn - ba_bn,
        "delta_bprime_net": obs,
        "ci_low": float(np.quantile(arr, 0.025)) if len(arr) >= 20 else math.nan,
        "ci_high": float(np.quantile(arr, 0.975)) if len(arr) >= 20 else math.nan,
        "valid_draws": int(len(arr)),
    }


def run_d2_b_prime_same_cohort(
    meta: dict[str, dict[str, str]],
    arm_dirs: dict[str, dict[int, Path]],
) -> dict[str, Any]:
    """D2.3 B' exact same-endpoint-intersection mechanical lag baseline with 5 IAAFT surrogate seeds."""
    t0 = time.perf_counter()

    # Select 2 timeframes per symbol (prefer 15m and 30m, fallback 60m) for rich endpoint intersection across all 28 symbols
    by_sym_tfs: dict[str, list[tuple[int, str, str]]] = defaultdict(list)
    tf_pref = {"15m": 0, "30m": 1, "60m": 2, "10m": 3, "120m": 4}
    for _, info in sorted(meta.items()):
        tf = info["timeframe"]
        if tf in tf_pref:
            by_sym_tfs[info["symbol"]].append((tf_pref[tf], info["source"], tf))

    real_series = []
    for sym, items in sorted(by_sym_tfs.items()):
        items.sort(key=lambda z: z[0])
        for _, src, tf in items[:2]:
            df = read_package_parquet_guarded(src, cutoff_shanghai=CUTOFF_2020_SHANGHAI, module="D2_B_prime", expected_symbol=sym, log_access=False)
            if len(df) < 1200 or (df["low"] <= 0).any():
                continue
            try:
                xr, vr = features89(df)
            except Exception:
                continue
            base_r = compute_w1_series_base(
                df["open"].to_numpy(np.float64),
                df["high"].to_numpy(np.float64),
                df["low"].to_numpy(np.float64),
                df["close"].to_numpy(np.float64),
            )
            real_series.append({
                "symbol": sym,
                "timeframe": tf,
                "df": df,
                "close_ts": df["close_ts"].to_numpy(np.int64),
                "x83": xr[:, :83].astype(np.float32),
                "v83": vr[:, :83].astype(bool),
                "base": base_r,
            })

    # Pre-extract real events for each target triplet
    real_events_by_tkey: dict[str, list[dict[int, tuple[int, int]]]] = {}
    real_dedup_counts: dict[str, int] = {}
    for p_ma, q_ma, r_ma in B_PRIME_TRIPLETS:
        tkey = f"{p_ma}_{q_ma}_{r_ma}"
        ev_list = []
        tot_dedup = 0
        for rs in real_series:
            emap = _extract_turning_events_for_series(rs["x83"], rs["v83"], rs["base"], p_ma, q_ma)
            ev_list.append(emap)
            last_e = -10**9
            for e in sorted(emap.keys()):
                if e - last_e >= NON_OVERLAP_BARS:
                    tot_dedup += 1
                    last_e = e
        real_events_by_tkey[tkey] = ev_list
        real_dedup_counts[tkey] = tot_dedup

    # Load all M3 models (init + pretrained x 3 seeds)
    m3_models: dict[str, torch.nn.Module] = {}
    for sd in SEEDS:
        ad = Path(arm_dirs["M3"][sd])
        m3_models[f"init_M3_s{sd}"] = load_verified_model(ad, "init", "M3", sd)
        m3_models[f"pre_M3_s{sd}"] = load_verified_model(ad, "pretrained", "M3", sd)

    # Evaluate across 5 pre-fixed independent IAAFT surrogate seeds
    per_seed_quality: list[dict[str, Any]] = []
    per_triplet_by_null_seed: dict[str, list[dict[str, Any]]] = {f"{p}_{q}_{r}": [] for p, q, r in B_PRIME_TRIPLETS}

    for ns_idx, null_seed in enumerate(IAAFT_SEEDS):
        null_series = []
        qual_list = []
        for si, rs in enumerate(real_series):
            df_n, qdiag = generate_ohlc_iaaft_surrogate(rs["df"], seed=null_seed + si * 31)
            try:
                xn, vn = features89(df_n)
            except Exception:
                null_series.append(None)
                continue
            base_n = compute_w1_series_base(
                df_n["open"].to_numpy(np.float64),
                df_n["high"].to_numpy(np.float64),
                df_n["low"].to_numpy(np.float64),
                df_n["close"].to_numpy(np.float64),
            )
            null_series.append({"x83": xn[:, :83].astype(np.float32), "v83": vn[:, :83].astype(bool), "base": base_n})
            qual_list.append(qdiag)

        per_seed_quality.append({
            "null_seed": null_seed,
            "n_valid_series": len(qual_list),
            "n_total_series": len(real_series),
            "mean_ks_marginal_ret": float(np.mean([q["ks_stat_marginal_ret"] for q in qual_list])),
            "mean_acf10_mae": float(np.mean([q["acf10_mae"] for q in qual_list])),
            "mean_log_spectrum_mae": float(np.mean([q["log_spectrum_mae"] for q in qual_list])),
            "mean_log_spectrum_corr": float(np.mean([q["log_spectrum_corr"] for q in qual_list])),
        })

        for p_ma, q_ma, r_ma in B_PRIME_TRIPLETS:
            tkey = f"{p_ma}_{q_ma}_{r_ma}"
            shared_rows = []
            for si, rs in enumerate(real_series):
                ns_obj = null_series[si]
                if ns_obj is None:
                    continue
                rmap = real_events_by_tkey[tkey][si]
                if not rmap:
                    continue
                nmap = _extract_turning_events_for_series(ns_obj["x83"], ns_obj["v83"], ns_obj["base"], p_ma, q_ma)
                inter = sorted(set(rmap.keys()) & set(nmap.keys()))
                last_e = -10**9
                for e in inter:
                    if e - last_e >= NON_OVERLAP_BARS:
                        yr_v, sgr_v = rmap[e]
                        yn_v, sgn_v = nmap[e]
                        shared_rows.append((si, e, yr_v, sgr_v, yn_v, sgn_v, rs["symbol"], f"{rs['symbol']}|blk{int(rs['close_ts'][e]) // (60 * 86400)}"))
                        last_e = e

            cov = float(len(shared_rows) / max(real_dedup_counts[tkey], 1))
            y_r = np.array([r[2] for r in shared_rows], dtype=np.int32)
            y_n = np.array([r[4] for r in shared_rows], dtype=np.int32)
            syms = np.array([r[6] for r in shared_rows])
            clusters = np.array([r[7] for r in shared_rows])
            n_pos_r, n_neg_r = int((y_r == 1).sum()), int((y_r == 0).sum())
            n_pos_n, n_neg_n = int((y_n == 1).sum()), int((y_n == 0).sum())
            n_syms = len(set(syms.tolist()))

            if min(n_pos_r, n_neg_r, n_pos_n, n_neg_n) < 50 or n_syms < 5:
                per_triplet_by_null_seed[tkey].append({
                    "null_seed": null_seed,
                    "status": "BASELINE_UNVERIFIED_LOW_COVERAGE",
                    "n_shared_endpoints": len(shared_rows),
                    "real_dedup_total": real_dedup_counts[tkey],
                    "intersection_coverage": cov,
                    "n_symbols": n_syms,
                    "real_counts": [n_neg_r, n_pos_r],
                    "null_counts": [n_neg_n, n_pos_n],
                })
                continue

            # Deterministically cap at 2500 shared endpoints for CPU runtime
            if len(shared_rows) > 2500:
                rng_sub = np.random.default_rng(null_seed + p_ma)
                pick = sorted(rng_sub.choice(len(shared_rows), 2500, replace=False).tolist())
                shared_rows = [shared_rows[i] for i in pick]
                y_r = np.array([r[2] for r in shared_rows], dtype=np.int32)
                y_n = np.array([r[4] for r in shared_rows], dtype=np.int32)
                syms = np.array([r[6] for r in shared_rows])
                clusters = np.array([r[7] for r in shared_rows])

            sgr = np.array([r[3] for r in shared_rows], dtype=np.int8)
            sgn = np.array([r[5] for r in shared_rows], dtype=np.int8)
            X_r = np.stack([real_series[r[0]]["x83"][r[1] - 127 : r[1] + 1] for r in shared_rows])
            M_r = np.stack([real_series[r[0]]["v83"][r[1] - 127 : r[1] + 1] for r in shared_rows])
            X_n = np.stack([null_series[r[0]]["x83"][r[1] - 127 : r[1] + 1] for r in shared_rows])
            M_n = np.stack([null_series[r[0]]["v83"][r[1] - 127 : r[1] + 1] for r in shared_rows])

            # Direction-unified terminal bar 83D baseline (same direction info as models!)
            bar_r = _direction_unify_r4_bar(X_r[:, 127, :], sgr)
            bar_n = _direction_unify_r4_bar(X_n[:, 127, :], sgn)
            pred_bar_r = _group_probe_oof_preds(bar_r, y_r, syms)
            pred_bar_n = _group_probe_oof_preds(bar_n, y_n, syms)

            model_evals = {}
            for mkey, model in m3_models.items():
                zr_list, zn_list = [], []
                with torch.no_grad():
                    for i in range(0, len(X_r), 128):
                        zr_list.append(model(torch.from_numpy(X_r[i : i + 128]), torch.from_numpy(M_r[i : i + 128]))[0].cpu().numpy())
                        zn_list.append(model(torch.from_numpy(X_n[i : i + 128]), torch.from_numpy(M_n[i : i + 128]))[0].cpu().numpy())
                Zr = np.concatenate(zr_list, axis=0)
                Zn = np.concatenate(zn_list, axis=0)

                for dim_tag, feat_r, feat_n in (
                    ("112d", Zr[:, :112], Zn[:, :112]),
                    ("128d", np.concatenate([Zr[:, :112], sgr[:, None] * Zr[:, 112:]], axis=1), np.concatenate([Zn[:, :112], sgn[:, None] * Zn[:, 112:]], axis=1)),
                ):
                    pm_r = _group_probe_oof_preds(feat_r, y_r, syms)
                    pm_n = _group_probe_oof_preds(feat_n, y_n, syms)
                    model_evals[f"{mkey}_{dim_tag}"] = _paired_net_bprime_bootstrap(
                        y_r, pm_r, pred_bar_r, y_n, pm_n, pred_bar_n, clusters,
                        draws=1000, seed=null_seed + p_ma * 10 + (0 if dim_tag == "112d" else 1),
                    )

            per_triplet_by_null_seed[tkey].append({
                "null_seed": null_seed,
                "status": "EVALUATED",
                "n_shared_endpoints_used": len(shared_rows),
                "real_dedup_total": real_dedup_counts[tkey],
                "intersection_coverage": cov,
                "n_symbols": n_syms,
                "real_counts": [int((y_r == 0).sum()), int((y_r == 1).sum())],
                "null_counts": [int((y_n == 0).sum()), int((y_n == 1).sum())],
                "models": model_evals,
            })

    # Aggregate across the 5 surrogate seeds per triplet & model
    summary_by_triplet: dict[str, Any] = {}
    for p_ma, q_ma, r_ma in B_PRIME_TRIPLETS:
        tkey = f"{p_ma}_{q_ma}_{r_ma}"
        runs_t = per_triplet_by_null_seed[tkey]
        eval_runs = [r for r in runs_t if r["status"] == "EVALUATED"]
        if len(eval_runs) < 3:
            summary_by_triplet[tkey] = {
                "status": "BASELINE_UNVERIFIED",
                "n_evaluated_null_seeds": len(eval_runs),
                "per_null_seed": runs_t,
            }
            continue

        agg_models = {}
        all_mkeys = list(eval_runs[0]["models"].keys())
        for mk in all_mkeys:
            dnets = [r["models"][mk]["delta_bprime_net"] for r in eval_runs]
            rgains = [r["models"][mk]["real_gain_vs_bar"] for r in eval_runs]
            ngains = [r["models"][mk]["null_gain_vs_bar"] for r in eval_runs]
            ci_los = [r["models"][mk]["ci_low"] for r in eval_runs]
            ci_his = [r["models"][mk]["ci_high"] for r in eval_runs]
            agg_models[mk] = {
                "delta_bprime_net_mean": float(np.mean(dnets)),
                "delta_bprime_net_std_across_nulls": float(np.std(dnets, ddof=1)) if len(dnets) > 1 else 0.0,
                "delta_bprime_net_min": float(np.min(dnets)),
                "delta_bprime_net_max": float(np.max(dnets)),
                "real_gain_vs_bar_mean": float(np.mean(rgains)),
                "null_gain_vs_bar_mean": float(np.mean(ngains)),
                "mean_ci_low": float(np.mean(ci_los)),
                "mean_ci_high": float(np.mean(ci_his)),
            }

        # 3-seed encoder average summary for pre_M3_128d, pre_M3_112d, init_M3_128d, init_M3_112d
        enc_agg = {}
        for grp, keys3 in (
            ("pre_M3_128d_3seed_mean", [f"pre_M3_s{sd}_128d" for sd in SEEDS]),
            ("pre_M3_112d_3seed_mean", [f"pre_M3_s{sd}_112d" for sd in SEEDS]),
            ("init_M3_128d_3seed_mean", [f"init_M3_s{sd}_128d" for sd in SEEDS]),
            ("init_M3_112d_3seed_mean", [f"init_M3_s{sd}_112d" for sd in SEEDS]),
        ):
            enc_agg[grp] = {
                "delta_bprime_net": float(np.mean([agg_models[k]["delta_bprime_net_mean"] for k in keys3])),
                "real_gain_vs_bar": float(np.mean([agg_models[k]["real_gain_vs_bar_mean"] for k in keys3])),
                "null_gain_vs_bar": float(np.mean([agg_models[k]["null_gain_vs_bar_mean"] for k in keys3])),
                "mean_ci_low": float(np.mean([agg_models[k]["mean_ci_low"] for k in keys3])),
                "mean_ci_high": float(np.mean([agg_models[k]["mean_ci_high"] for k in keys3])),
            }

        summary_by_triplet[tkey] = {
            "status": "VERIFIED",
            "n_evaluated_null_seeds": len(eval_runs),
            "mean_shared_endpoints": float(np.mean([r["n_shared_endpoints_used"] for r in eval_runs])),
            "mean_intersection_coverage": float(np.mean([r["intersection_coverage"] for r in eval_runs])),
            "encoder_3seed_summary": enc_agg,
            "per_model_across_nulls": agg_models,
            "per_null_seed": runs_t,
        }

    verified_all = all(v["status"] == "VERIFIED" for v in summary_by_triplet.values())
    return {
        "module": "D2_ORDER_PROBE",
        "status": "PASS" if verified_all else "PARTIAL_OR_UNVERIFIED",
        "seconds": round(time.perf_counter() - t0, 2),
        "null_generator": {
            "method": "OHLC-valid 20-iter IAAFT surrogate on log(C_t/C_{t-1}) with exact matched (gap, oc, uw, lw) tuple permutation",
            "preservation_claim": "Exact marginal distribution of bar log-return tuples; APPROXIMATE power spectrum and linear ACF(1..10) preservation (never claimed exact); destroys nonlinear phase-coupled cascade order.",
            "n_null_seeds": len(IAAFT_SEEDS),
            "null_seeds": list(IAAFT_SEEDS),
            "n_series": len(real_series),
            "quality_by_null_seed": per_seed_quality,
        },
        "triplets": summary_by_triplet,
    }


def _svd_project(Z: np.ndarray, var_thresh: float, max_dim: int = 128) -> tuple[np.ndarray, dict[str, Any]]:
    Xc = Z.astype(np.float64) - Z.mean(axis=0, dtype=np.float64)
    _, S, Vt = np.linalg.svd(Xc, full_matrices=False)
    var = S ** 2
    cumvar = np.cumsum(var) / max(float(np.sum(var)), 1e-18)
    k_need = int(np.searchsorted(cumvar, var_thresh) + 1)
    k = min(max_dim, k_need, len(S))
    proj = Xc @ Vt[:k].T

    n_tr = int(0.8 * len(Xc))
    mu_tr = Z[:n_tr].mean(axis=0, dtype=np.float64)
    _, _, Vt_tr = np.linalg.svd(Z[:n_tr].astype(np.float64) - mu_tr, full_matrices=False)
    X_val = Z[n_tr:].astype(np.float64) - mu_tr
    rec_val = (X_val @ Vt_tr[:k].T) @ Vt_tr[:k]
    val_var = float(1.0 - np.sum((X_val - rec_val) ** 2) / max(float(np.sum(X_val ** 2)), 1e-18))
    return proj, {
        "dim": int(k),
        "var_thresh": float(var_thresh),
        "explained_variance": float(cumvar[k - 1]),
        "train80_val20_explained_variance": val_var,
    }


def run_d2_geometry(
    store: w.Store,
    meta: dict[str, dict[str, str]],
    arm_dirs: dict[str, dict[int, Path]],
) -> dict[str, Any]:
    """D2.4 Intrinsic clustering stability on fixed 4096 rank windows (112D vs 128D, 99% & 99.9% SVD)."""
    t0 = time.perf_counter()
    rank_pairs = store.rank_pairs
    x_rank, m_rank = store.windows(rank_pairs)
    s_ref_rank = compute_s_ref_from_r4_features(x_rank[:, 127, :], m_rank[:, 127, :])
    n_dir_undef = int((s_ref_rank == 0).sum())

    sym_tf = np.array([meta[store.files[int(fi)]]["sym_tf"] for fi, _ in rank_pairs])
    sym_only = np.array([meta[store.files[int(fi)]]["symbol"] for fi, _ in rank_pairs])
    tf_only = np.array([meta[store.files[int(fi)]]["timeframe"] for fi, _ in rank_pairs])

    # Export anonymized cluster labels for Muse cloud recomputation
    sym_tf_hash = [hashlib.sha256(s.encode("utf-8")).hexdigest()[:12] for s in sym_tf.tolist()]
    export_df = pd.DataFrame({"window_idx": np.arange(len(rank_pairs), dtype=np.int32), "sym_tf_hash": sym_tf_hash})

    results: dict[str, Any] = {}
    for var_tag, var_thr in (("svd99_primary", 0.99), ("svd999_reference", 0.999)):
        results[var_tag] = {}
        for space_tag in ("112D_even", "128D_aligned"):
            results[var_tag][space_tag] = {}
            for lvl in LEVELS:
                projs: dict[int, np.ndarray] = {}
                svd_info: dict[str, Any] = {}
                knns: dict[int, np.ndarray] = {}
                km10_labels: dict[int, np.ndarray] = {}
                ward_labels: dict[int, np.ndarray] = {}
                intrinsic_20: dict[str, Any] = {}
                nmi_km: dict[str, Any] = {}
                nmi_ward: dict[str, Any] = {}

                for sd in SEEDS:
                    ad = Path(arm_dirs[lvl][sd])
                    z = np.load(ad / "rank_raw.npy", allow_pickle=False)
                    assert np.array_equal(np.load(ad / "rank_index.npy", allow_pickle=False), rank_pairs)
                    if space_tag == "112D_even":
                        Z_in = z[:, :112].astype(np.float64)
                    else:
                        Z_in = np.concatenate([z[:, :112].astype(np.float64), s_ref_rank[:, None].astype(np.float64) * z[:, 112:].astype(np.float64)], axis=1)

                    proj, sinfo = _svd_project(Z_in, var_thresh=var_thr, max_dim=128)
                    U = _unit_rows(proj)
                    projs[sd] = proj
                    svd_info[str(sd)] = sinfo
                    knns[sd] = topk_knn_indices(U, k=20)

                    # 20 independent KMeans(n_clusters=32, n_init=1) single-encoder intrinsic stability
                    runs_20 = []
                    for j in range(20):
                        km1 = KMeans(n_clusters=32, n_init=1, random_state=RANDOM_SEED_BASE + j * 17 + sd).fit(U)
                        runs_20.append(km1.labels_)
                    pair_aris = [
                        float(adjusted_rand_score(runs_20[a], runs_20[b]))
                        for a in range(20)
                        for b in range(a + 1, 20)
                    ]
                    intrinsic_20[str(sd)] = {
                        "n_inits": 20,
                        "n_pairs": len(pair_aris),
                        "median_ari": float(np.median(pair_aris)),
                        "mean_ari": float(np.mean(pair_aris)),
                        "p25_ari": float(np.quantile(pair_aris, 0.25)),
                        "p75_ari": float(np.quantile(pair_aris, 0.75)),
                        "min_ari": float(np.min(pair_aris)),
                        "max_ari": float(np.max(pair_aris)),
                    }

                    # Canonical KMeans(n_init=10)
                    km10 = KMeans(n_clusters=32, n_init=10, random_state=RANDOM_SEED_BASE).fit(U)
                    km10_labels[sd] = km10.labels_
                    nmi_km[str(sd)] = {
                        "sym_tf": float(normalized_mutual_info_score(km10.labels_, sym_tf)),
                        "symbol": float(normalized_mutual_info_score(km10.labels_, sym_only)),
                        "timeframe": float(normalized_mutual_info_score(km10.labels_, tf_only)),
                    }

                    # Deterministic Ward hierarchical clustering
                    ward = AgglomerativeClustering(n_clusters=32, linkage="ward").fit(U)
                    ward_labels[sd] = ward.labels_
                    nmi_ward[str(sd)] = {
                        "sym_tf": float(normalized_mutual_info_score(ward.labels_, sym_tf)),
                        "symbol": float(normalized_mutual_info_score(ward.labels_, sym_only)),
                        "timeframe": float(normalized_mutual_info_score(ward.labels_, tf_only)),
                    }

                    if var_tag == "svd99_primary" and lvl == "M3":
                        export_df[f"km10_{space_tag}_M3_s{sd}"] = km10.labels_.astype(np.int16)
                        export_df[f"ward_{space_tag}_M3_s{sd}"] = ward.labels_.astype(np.int16)

                pairwise = {}
                ckas, jaccs, mut_jaccs, km_aris, wd_aris = [], [], [], [], []
                for s1, s2 in ((17, 43), (17, 89), (43, 89)):
                    pk = f"{s1}_vs_{s2}"
                    cka = linear_cka(projs[s1], projs[s2])
                    js = knn_jaccard_stats(knns[s1], knns[s2])
                    kari = float(adjusted_rand_score(km10_labels[s1], km10_labels[s2]))
                    wari = float(adjusted_rand_score(ward_labels[s1], ward_labels[s2]))
                    pairwise[pk] = {
                        "linear_cka": cka,
                        "knn20": js,
                        "kmeans32_ninit10_ari": kari,
                        "ward32_ari": wari,
                    }
                    ckas.append(cka)
                    jaccs.append(js["per_window_top20_jaccard_median"])
                    mut_jaccs.append(js["mutual_knn20_edge_jaccard"])
                    km_aris.append(kari)
                    wd_aris.append(wari)

                intr_meds = [v["median_ari"] for v in intrinsic_20.values()]
                results[var_tag][space_tag][lvl] = {
                    "svd_info": svd_info,
                    "single_encoder_20init_intrinsic_ari": intrinsic_20,
                    "pairwise_cross_seed": pairwise,
                    "summary": {
                        "single_encoder_20init_ari_median": float(np.median(intr_meds)),
                        "single_encoder_20init_ari_min": float(np.min(intr_meds)),
                        "cross_seed_kmeans32_ari_median": float(np.median(km_aris)),
                        "cross_seed_ward32_ari_median": float(np.median(wd_aris)),
                        "linear_cka_median": float(np.median(ckas)),
                        "linear_cka_min": float(np.min(ckas)),
                        "top20_jaccard_median": float(np.median(jaccs)),
                        "mutual_knn20_edge_jaccard_median": float(np.median(mut_jaccs)),
                        "nmi_kmeans_sym_tf_median": float(np.median([v["sym_tf"] for v in nmi_km.values()])),
                        "nmi_ward_sym_tf_median": float(np.median([v["sym_tf"] for v in nmi_ward.values()])),
                        "nmi_kmeans_per_seed": nmi_km,
                        "nmi_ward_per_seed": nmi_ward,
                    },
                }

    RECOMPUTE_DIR.mkdir(parents=True, exist_ok=True)
    geo_rc_p = RECOMPUTE_DIR / "d2_geometry_cluster_labels.parquet"
    export_df.to_parquet(geo_rc_p, index=False)

    return {
        "module": "D2_GEOMETRY",
        "status": "PASS",
        "seconds": round(time.perf_counter() - t0, 2),
        "rank_windows": int(len(rank_pairs)),
        "rank4096_s_ref_undefined_count": n_dir_undef,
        "unique_sym_tf": int(len(set(sym_tf.tolist()))),
        "results": results,
        "recompute_evidence_file": str(geo_rc_p.relative_to(ROOT)),
        "recompute_evidence_sha256": sha256_file(geo_rc_p),
    }


def run_d2_and_w1_all() -> dict[str, Any]:
    enforce_cpu_only(2)
    meta = load_private_r4_mapping_guarded(module="D2_W1")
    arm_dirs = discover_pretrained_arm_dirs()
    gen = json.loads((BATCH1_OUT / "first_arm_generation_v2.json").read_text(encoding="utf-8"))
    store = w.Store(BATCH1_OUT / "upload_candidate_r4", "M3", gen["config"]["expected_dataset_fingerprint"])

    bases, close_ts_list = _load_pre2020_ohlc_bases(store, meta)

    # 1) D2.2 A'' + W1.7 shared endpoints
    d2_trip, w1_gram, w1_win = run_d2_triplet_and_w1(store, meta, bases, close_ts_list, arm_dirs)
    p_trip = write_json(OUT / "D2_TRIPLET.json", d2_trip)
    r_trip = append_ledger(
        "B15_D2_TRIPLET_A2",
        d2_trip["status"],
        {
            "seconds": d2_trip["seconds"],
            "S0_macro": d2_trip["spaces"]["S0_terminal_83d_dir"]["macro_avg"]["macro_win_rate"],
            "S1_macro": d2_trip["spaces"]["S1_slope_traj32_224d"]["macro_avg"]["macro_win_rate"],
            "S2_M3_3seed_macro": d2_trip["layer_3seed_summaries"]["S2_M3_3seed_mean"]["macro_win_rate_mean"],
            "S3_M3_3seed_macro": d2_trip["layer_3seed_summaries"]["S3_M3_3seed_mean"]["macro_win_rate_mean"],
            "report": str(p_trip.relative_to(OUT)),
        },
        track="stage1_d2",
    )
    d2_trip["trial_id"] = r_trip["trial_id"]
    write_json(p_trip, d2_trip)

    p_w1g = write_json(OUT / "W1_GRAMMAR.json", w1_gram)
    p_w1w = write_json(OUT / "W1_WINDOW_SENSITIVITY.json", w1_win)
    r_w1 = append_ledger(
        "B15_W1_GRAMMAR_AND_WINDOWS",
        w1_gram["status"],
        {
            "W1_full_W128_macro": w1_gram["anti_self_proof_comparison_W128"]["W1_full_W128"]["macro_win_rate"],
            "W1_no_order_W128_macro": w1_gram["anti_self_proof_comparison_W128"]["W1_no_order_W128"]["macro_win_rate"],
            "W1_pair_masked_W128_macro": w1_gram["anti_self_proof_comparison_W128"]["W1_pair_masked_no_order_W128"]["macro_win_rate"],
            "report_grammar": str(p_w1g.relative_to(OUT)),
            "report_windows": str(p_w1w.relative_to(OUT)),
        },
        track="stage2_w1",
    )
    w1_gram["trial_id"] = r_w1["trial_id"]
    w1_win["trial_id"] = r_w1["trial_id"]
    write_json(p_w1g, w1_gram)
    write_json(p_w1w, w1_win)

    # Free heavy OHLC bases before B' and geometry
    del bases, close_ts_list

    # 2) D2.4 Intrinsic clustering stability
    d2_geo = run_d2_geometry(store, meta, arm_dirs)
    p_geo = write_json(OUT / "D2_GEOMETRY.json", d2_geo)
    m3_99_128 = d2_geo["results"]["svd99_primary"]["128D_aligned"]["M3"]["summary"]
    m3_99_112 = d2_geo["results"]["svd99_primary"]["112D_even"]["M3"]["summary"]
    r_geo = append_ledger(
        "B15_D2_GEOMETRY",
        d2_geo["status"],
        {
            "seconds": d2_geo["seconds"],
            "M3_128D_svd99_intrinsic20_ari": m3_99_128["single_encoder_20init_ari_median"],
            "M3_128D_svd99_cross_km_ari": m3_99_128["cross_seed_kmeans32_ari_median"],
            "M3_128D_svd99_cross_ward_ari": m3_99_128["cross_seed_ward32_ari_median"],
            "M3_128D_svd99_jaccard20": m3_99_128["top20_jaccard_median"],
            "M3_128D_svd99_cka": m3_99_128["linear_cka_median"],
            "M3_128D_svd99_nmi_km": m3_99_128["nmi_kmeans_sym_tf_median"],
            "M3_112D_svd99_intrinsic20_ari": m3_99_112["single_encoder_20init_ari_median"],
            "report": str(p_geo.relative_to(OUT)),
        },
        track="stage1_d2",
    )
    d2_geo["trial_id"] = r_geo["trial_id"]
    write_json(p_geo, d2_geo)

    # 3) D2.3 B' same-cohort IAAFT baseline
    d2_bp = run_d2_b_prime_same_cohort(meta, arm_dirs)
    p_bp = write_json(OUT / "D2_ORDER_PROBE.json", d2_bp)
    r_bp = append_ledger(
        "B15_D2_ORDER_PROBE_IAAFT",
        d2_bp["status"],
        {
            "seconds": d2_bp["seconds"],
            "triplets_verified": {k: v["status"] for k, v in d2_bp["triplets"].items()},
            "report": str(p_bp.relative_to(OUT)),
        },
        track="stage1_d2",
    )
    d2_bp["trial_id"] = r_bp["trial_id"]
    write_json(p_bp, d2_bp)

    return {"triplet": d2_trip, "w1_grammar": w1_gram, "w1_windows": w1_win, "geometry": d2_geo, "order_probe": d2_bp}


if __name__ == "__main__":
    out = run_d2_and_w1_all()
    print(json.dumps({
        "D2_TRIPLET": out["triplet"]["layer_3seed_summaries"],
        "W1_ANTI_SELF_PROOF": out["w1_grammar"]["anti_self_proof_comparison_W128"],
        "D2_GEO_M3_128_SVD99": out["geometry"]["results"]["svd99_primary"]["128D_aligned"]["M3"]["summary"],
        "D2_B_PRIME_STATUS": {k: v["status"] for k, v in out["order_probe"]["triplets"].items()},
    }, indent=2, ensure_ascii=False))
