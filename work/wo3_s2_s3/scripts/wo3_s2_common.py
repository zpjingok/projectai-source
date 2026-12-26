#!/usr/bin/env python3
"""WO-3 Shared S2 / D0 Zero-Leakage Preprocessing, Causal W=200 Calibration,
and Whole-Cluster Paired Bootstrap Library.

NOTE (Gate W3-4 Blind Isolation):
This module is strictly for S2 / D0 entry-filtering and diagnostic scripts ONLY.
It NEVER reads, imports, or references any S3 candidate exit script or S3 output.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

PAIR_STATE_10_COLS: Tuple[str, ...] = (
    "pair_3_5_state",
    "pair_5_10_state",
    "pair_10_20_state",
    "pair_20_35_state",
    "pair_35_50_state",
    "pair_50_60_state",
    "pair_60_120_state",
    "pair_120_168_state",
    "pair_168_300_state",
    "pair_300_600_state",
)
PAIR_STATE_10_SET = frozenset(PAIR_STATE_10_COLS)


# ---------------------------------------------------------------------------
# 1. Red-Team Patch 3: `pair_*_state` 3-State Physical Polarity Expansion
# ---------------------------------------------------------------------------


def expand_linear_feature_matrix(
    df_or_dict: Any,
    feature_cols: Sequence[str],
) -> Tuple[np.ndarray, List[str]]:
    """Expand nominal `pair_*_state` columns into 3 physical polarity binary indicators.

    For each `pair_A_B_state` present in `feature_cols`, removes the raw int8 scalar
    and inserts 3 zero-DOF binary float32 columns:
      - `pair_A_B_is_s_relay`:        `state == 3`
      - `pair_A_B_is_ordered_cruise`: `state in {1, 5}`
      - `pair_A_B_is_broken_truerev`: `state in {0, 7}`
    (`state < 0` unready -> all three are `0.0`).

    Dimensions:
      - `MODEL_149` (149 cols) -> `169` base columns
      - `ALL_197` (197 cols)   -> `217` base columns
      - `SAS48_Dual` (60 cols) -> `60` base columns (contains 0 nominal state cols)
    """
    out_cols: List[np.ndarray] = []
    out_names: List[str] = []

    for col in feature_cols:
        arr = np.asarray(df_or_dict[col])
        if col in PAIR_STATE_10_SET:
            st = arr.astype(np.int8, copy=False)
            prefix = col[:-6]  # strip "_state"
            is_s_relay = ((st == 3)).astype(np.float32)
            is_ord_cruise = ((st == 1) | (st == 5)).astype(np.float32)
            is_brk_rev = ((st == 0) | (st == 7)).astype(np.float32)
            out_cols.extend([is_s_relay, is_ord_cruise, is_brk_rev])
            out_names.extend(
                [
                    f"{prefix}_is_s_relay",
                    f"{prefix}_is_ordered_cruise",
                    f"{prefix}_is_broken_truerev",
                ]
            )
        else:
            out_cols.append(arr.astype(np.float32, copy=False))
            out_names.append(str(col))

    if not out_cols:
        return np.empty((0, 0), dtype=np.float32), []
    mat = np.column_stack(out_cols).astype(np.float32, copy=False)
    return mat, out_names


def _weighted_median_1d(vals: np.ndarray, weights: np.ndarray) -> float:
    """Compute exact weighted median on finite 1D values (`0.0` if empty or non-positive weights)."""
    if vals.size == 0:
        return 0.0
    w_sum = float(np.sum(weights))
    if w_sum <= 0.0:
        return float(np.median(vals))
    order = np.argsort(vals, kind="mergesort")
    v_s = vals[order]
    w_s = weights[order]
    cdf = np.cumsum(w_s, dtype=np.float64) / w_sum
    idx = int(np.searchsorted(cdf, 0.5, side="left"))
    idx = min(max(0, idx), int(v_s.size) - 1)
    return float(v_s[idx])


@dataclass
class InFoldLinearPreprocessor:
    """Zero-leakage in-fold linear feature preprocessor (Section 4.1).

    Strictly fit on `(X_train, w_train)` ONLY:
    1. Identifies columns with missing (`NaN` / non-finite) values in `X_train` and appends
       `isnan_<col>` binary indicators (`0.0` or `1.0`).
    2. Fills all missing values using `X_train` weighted medians (`0.0` fallback if all-NaN).
    3. Standardizes by `X_train` weighted mean & weighted std, sets zero-variance (`std <= 1e-12`)
       columns to `0.0`, and clips z-scores to `[-8.0, +8.0]`.
    """

    nan_col_indices: np.ndarray
    medians: np.ndarray
    means: np.ndarray
    inv_stds: np.ndarray
    clip_bound: float = 8.0

    @classmethod
    def fit(
        cls,
        X_train: np.ndarray,
        w_train: Optional[np.ndarray] = None,
        *,
        clip_bound: float = 8.0,
    ) -> "InFoldLinearPreprocessor":
        X64 = np.asarray(X_train, dtype=np.float64)
        n_samples, n_base = X64.shape
        if w_train is None:
            w = np.ones(n_samples, dtype=np.float64)
        else:
            w = np.asarray(w_train, dtype=np.float64)
            w = np.where(np.isfinite(w) & (w > 0.0), w, 0.0)
            if float(np.sum(w)) <= 0.0:
                w = np.ones(n_samples, dtype=np.float64)

        nonfin = ~np.isfinite(X64)
        nan_cols = np.flatnonzero(np.any(nonfin, axis=0)).astype(np.int64)
        medians = np.zeros(n_base, dtype=np.float64)

        X_imp = X64.copy()
        for j in range(n_base):
            nf_j = nonfin[:, j]
            if not bool(np.any(nf_j)):
                # Still compute weighted median in case test fold has a rare NaN in col j
                medians[j] = _weighted_median_1d(X64[:, j], w)
            else:
                fin_mask = ~nf_j
                if bool(np.any(fin_mask)):
                    med_j = _weighted_median_1d(X64[fin_mask, j], w[fin_mask])
                else:
                    med_j = 0.0
                medians[j] = med_j
                X_imp[nf_j, j] = med_j

        if nan_cols.size > 0:
            ind_blk = nonfin[:, nan_cols].astype(np.float64)
            X_full = np.hstack([X_imp, ind_blk])
        else:
            X_full = X_imp

        w_norm = w / float(np.sum(w))
        means = np.sum(X_full * w_norm[:, None], axis=0)
        diff = X_full - means[None, :]
        vars_w = np.sum((diff * diff) * w_norm[:, None], axis=0)
        stds = np.sqrt(np.maximum(vars_w, 0.0))
        inv_stds = np.where(stds > 1e-12, 1.0 / stds, 0.0)

        return cls(
            nan_col_indices=nan_cols,
            medians=medians,
            means=means,
            inv_stds=inv_stds,
            clip_bound=float(clip_bound),
        )

    def transform(self, X: np.ndarray) -> np.ndarray:
        X64 = np.asarray(X, dtype=np.float64)
        nonfin = ~np.isfinite(X64)
        X_imp = X64.copy()
        if bool(np.any(nonfin)):
            rows_nf, cols_nf = np.where(nonfin)
            X_imp[rows_nf, cols_nf] = self.medians[cols_nf]

        if self.nan_col_indices.size > 0:
            ind_blk = nonfin[:, self.nan_col_indices].astype(np.float64)
            X_full = np.hstack([X_imp, ind_blk])
        else:
            X_full = X_imp

        Z = (X_full - self.means[None, :]) * self.inv_stds[None, :]
        np.clip(Z, -self.clip_bound, self.clip_bound, out=Z)
        return Z


# ---------------------------------------------------------------------------
# 2. Deterministic L2 / ElasticNet Logistic Heads & Inner Whole-Cluster OOF
# ---------------------------------------------------------------------------


def normalize_fold_weights(w: np.ndarray) -> np.ndarray:
    """Normalize positive sample weights inside a fold so mean weight == 1.0 (`sum == N`)."""
    w64 = np.asarray(w, dtype=np.float64)
    w64 = np.where(np.isfinite(w64) & (w64 > 0.0), w64, 0.0)
    s = float(np.sum(w64))
    if s <= 0.0:
        return np.ones_like(w64, dtype=np.float64)
    return w64 * (float(w64.size) / s)


def compute_infold_cluster_inv_weights(cluster_ids: np.ndarray) -> np.ndarray:
    """Pure wave-cluster inverse multiplicity weight `w_i = 1 / |C(i)|` normalized to mean `1.0`."""
    cids = np.asarray(cluster_ids, dtype=np.int64)
    if cids.size == 0:
        return np.empty(0, dtype=np.float64)
    _, inv, counts = np.unique(cids, return_inverse=True, return_counts=True)
    raw = 1.0 / counts[inv].astype(np.float64)
    return normalize_fold_weights(raw)


def fit_binary_l2_logit(
    Z_train: np.ndarray,
    y_train: np.ndarray,
    w_train: np.ndarray,
    *,
    C: float = 0.1,
    max_iter: int = 200,
) -> LogisticRegression:
    y_int = np.asarray(y_train, dtype=np.int32)
    w_norm = normalize_fold_weights(w_train)
    clf = LogisticRegression(
        C=float(C),
        solver="newton-cholesky",
        max_iter=int(max_iter),
        tol=1e-5,
    )
    clf.fit(Z_train, y_int, sample_weight=w_norm)
    return clf


def fit_binary_elasticnet_logit(
    Z_train: np.ndarray,
    y_train: np.ndarray,
    w_train: np.ndarray,
    *,
    C: float = 0.05,
    l1_ratio: float = 0.5,
    max_iter: int = 500,
    seed: int = 2026122603,
) -> LogisticRegression:
    y_int = np.asarray(y_train, dtype=np.int32)
    w_norm = normalize_fold_weights(w_train)
    clf = LogisticRegression(
        C=float(C),
        l1_ratio=float(l1_ratio),
        solver="saga",
        max_iter=int(max_iter),
        tol=1e-4,
        random_state=int(seed),
    )
    clf.fit(Z_train, y_int, sample_weight=w_norm)
    return clf


def predict_pos_prob(clf: LogisticRegression, Z_eval: np.ndarray) -> np.ndarray:
    classes = list(clf.classes_)
    pos_idx = classes.index(1)
    return clf.predict_proba(Z_eval)[:, pos_idx].astype(np.float64)


def make_inner_whole_cluster_folds(
    cluster_ids: np.ndarray,
    entry_ts: np.ndarray,
    n_splits: int = 2,
) -> np.ndarray:
    """Partition `TRAIN` rows into `n_splits` whole-cluster folds with ZERO cluster leakage.

    Clusters are sorted deterministically by `(min_entry_ts, cluster_id)` and interleaved (`rank % n_splits`)
    so every inner fold spans all historical years and strata evenly while keeping 100% of each wave cluster
    inside a single inner fold.
    """
    cids = np.asarray(cluster_ids, dtype=np.int64)
    ts = np.asarray(entry_ts, dtype=np.int64)
    n = cids.size
    if n == 0:
        return np.empty(0, dtype=np.int32)

    df_tmp = pd.DataFrame({"cid": cids, "ts": ts})
    grp = df_tmp.groupby("cid", sort=True)["ts"].min()
    ordered_cids = sorted(grp.index.tolist(), key=lambda c: (int(grp.loc[c]), int(c)))
    if len(ordered_cids) < n_splits:
        raise RuntimeError(f"TOO_FEW_CLUSTERS_FOR_INNER_SPLIT:{len(ordered_cids)}<{n_splits}")

    cid_to_fold = {int(c): int(r % n_splits) for r, c in enumerate(ordered_cids)}
    folds = np.array([cid_to_fold[int(c)] for c in cids], dtype=np.int32)

    # Hard zero-leakage assertion across inner folds
    for k in range(n_splits):
        c_tr = set(cids[folds != k].tolist())
        c_va = set(cids[folds == k].tolist())
        if not c_tr.isdisjoint(c_va):
            raise RuntimeError("INNER_WHOLE_CLUSTER_SPLIT_LEAKAGE")
    return folds


# ---------------------------------------------------------------------------
# 3. Red-Team Patch 4a: Hash Tie-Breaker & Strict `< t` W=200 Causal Calibrator
# ---------------------------------------------------------------------------


def apply_hash_tiebreaker(scores: np.ndarray, sample_hash_ids: Sequence[str]) -> np.ndarray:
    """Section 4.2.2 deterministic hash tie-breaker (`1e-12` scale in float64)."""
    s64 = np.asarray(scores, dtype=np.float64)
    denom = float(16**12)
    offsets = np.array(
        [(int(str(h)[:12], 16) / denom) - 0.5 for h in sample_hash_ids],
        dtype=np.float64,
    )
    return s64 + 1e-12 * offsets


def _cold_start_padded_buffer(
    buf_list: List[float],
    sorted_prior_scores: np.ndarray,
    min_ready: int = 50,
) -> np.ndarray:
    """Section 4.2.1 cold-start padding: when `|B| < 50`, pad `50 - |B|` mid-quantiles from `TRAIN` inner-OOF."""
    m = len(buf_list)
    if m >= min_ready:
        return np.asarray(buf_list, dtype=np.float64)
    k_pad = min_ready - m
    if sorted_prior_scores.size == 0:
        if m == 0:
            return np.zeros(min_ready, dtype=np.float64)
        return np.asarray(buf_list, dtype=np.float64)
    q_grid = (np.arange(k_pad, dtype=np.float64) + 0.5) / float(k_pad)
    pad_vals = np.quantile(sorted_prior_scores, q_grid)
    if m == 0:
        return pad_vals
    return np.concatenate([pad_vals, np.asarray(buf_list, dtype=np.float64)])


def calibrate_stratum_causal_w200_stream(
    eval_entry_ts: np.ndarray,
    eval_symbols: Sequence[str],
    eval_trading_dates: Sequence[str],
    eval_sides: np.ndarray,
    eval_hash_ids: Sequence[str],
    eval_s_tilde: np.ndarray,
    *,
    prior_inner_oof_s_tilde: np.ndarray,
    warmup_entry_ts: Optional[np.ndarray] = None,
    warmup_symbols: Optional[Sequence[str]] = None,
    warmup_trading_dates: Optional[Sequence[str]] = None,
    warmup_sides: Optional[np.ndarray] = None,
    warmup_hash_ids: Optional[Sequence[str]] = None,
    warmup_s_tilde: Optional[np.ndarray] = None,
    window_size: int = 200,
    min_ready: int = 50,
) -> Dict[str, np.ndarray]:
    """Strict `< t` causal rolling `W = 200` quantile calibration within ONE `(strategy_tag, tf)` stratum.

    Guarantees (verified by Gate W3-1):
    1. Warmup buffer (if provided, e.g. `2016` inner-OOF in `rolling_wf`) must satisfy `max(warmup_ts) < min(eval_ts)`
       and pushes deduplicated `(symbol, entry_trading_date, side)` historical signals chronologically.
    2. At each distinct timestamp `t` in `eval_entry_ts`:
       - FIRST computes `(q35, q25, q50)` strictly from `buffer` (`t_entry < t`) + cold-start inner-OOF padding
         if `len(buffer) < 50`, and assigns `pass_p65`, `pass_p75`, `pass_p50` for all signals at `t`.
       - AFTER all signals at `t` are evaluated, pushes deduplicated `(symbol, entry_trading_date, side)`
         signals at `t` into `buffer` in deterministic `(symbol, side, sample_hash_id)` order.
    3. Tampering any `eval_s_tilde` at timestamps `> t*` produces `0.0` bit-for-bit change at `<= t*`.
    """
    n_ev = int(eval_s_tilde.size)
    q35_out = np.empty(n_ev, dtype=np.float64)
    q25_out = np.empty(n_ev, dtype=np.float64)
    q50_out = np.empty(n_ev, dtype=np.float64)
    p65_out = np.zeros(n_ev, dtype=np.int8)
    p75_out = np.zeros(n_ev, dtype=np.int8)
    p50_out = np.zeros(n_ev, dtype=np.int8)
    buf_len_before = np.zeros(n_ev, dtype=np.int32)

    if n_ev == 0:
        return {
            "q35_threshold": q35_out,
            "q25_threshold": q25_out,
            "q50_threshold": q50_out,
            "pass_p65": p65_out,
            "pass_p75": p75_out,
            "pass_p50": p50_out,
            "buffer_len_before": buf_len_before,
        }

    prior_sorted = np.sort(np.asarray(prior_inner_oof_s_tilde, dtype=np.float64))
    buf: Deque[float] = deque(maxlen=int(window_size))
    seen_dedup: set[Tuple[str, str, int]] = set()

    # Optional chronological warmup stream (strictly < min(eval_entry_ts))
    if warmup_s_tilde is not None and len(warmup_s_tilde) > 0:
        assert warmup_entry_ts is not None and warmup_symbols is not None
        assert warmup_trading_dates is not None and warmup_sides is not None and warmup_hash_ids is not None
        min_ev_ts = int(np.min(eval_entry_ts))
        max_wu_ts = int(np.max(warmup_entry_ts))
        if max_wu_ts >= min_ev_ts:
            raise RuntimeError(f"WARMUP_NOT_STRICTLY_BEFORE_EVAL:max_wu={max_wu_ts}>=min_ev={min_ev_ts}")
        wu_order = sorted(
            range(len(warmup_s_tilde)),
            key=lambda k: (
                int(warmup_entry_ts[k]),
                str(warmup_symbols[k]),
                int(warmup_sides[k]),
                str(warmup_hash_ids[k]),
            ),
        )
        for k in wu_order:
            dkey = (str(warmup_symbols[k]), str(warmup_trading_dates[k]), int(warmup_sides[k]))
            if dkey not in seen_dedup:
                seen_dedup.add(dkey)
                buf.append(float(warmup_s_tilde[k]))

    # Group evaluation indices by exact timestamp t and process in strictly ascending t
    ts_groups: Dict[int, List[int]] = {}
    for idx in range(n_ev):
        ts_groups.setdefault(int(eval_entry_ts[idx]), []).append(idx)

    for ts_val in sorted(ts_groups.keys()):
        idxs_at_t = ts_groups[ts_val]
        eff_arr = _cold_start_padded_buffer(list(buf), prior_sorted, min_ready=int(min_ready))
        q25_t, q35_t, q50_t = np.quantile(eff_arr, [0.25, 0.35, 0.50])
        cur_blen = len(buf)

        # Step 1: Evaluate all arrivals at timestamp t against strictly `< t` buffer
        for idx in idxs_at_t:
            sv = float(eval_s_tilde[idx])
            q35_out[idx] = float(q35_t)
            q25_out[idx] = float(q25_t)
            q50_out[idx] = float(q50_t)
            p65_out[idx] = np.int8(1 if sv >= q35_t else 0)
            p75_out[idx] = np.int8(1 if sv >= q25_t else 0)
            p50_out[idx] = np.int8(1 if sv >= q50_t else 0)
            buf_len_before[idx] = np.int32(cur_blen)

        # Step 2: Push deduplicated arrivals at timestamp t into buffer in deterministic order
        idxs_push = sorted(
            idxs_at_t,
            key=lambda k: (str(eval_symbols[k]), int(eval_sides[k]), str(eval_hash_ids[k])),
        )
        for idx in idxs_push:
            dkey = (str(eval_symbols[idx]), str(eval_trading_dates[idx]), int(eval_sides[idx]))
            if dkey not in seen_dedup:
                seen_dedup.add(dkey)
                buf.append(float(eval_s_tilde[idx]))

    return {
        "q35_threshold": q35_out,
        "q25_threshold": q25_out,
        "q50_threshold": q50_out,
        "pass_p65": p65_out,
        "pass_p75": p75_out,
        "pass_p50": p50_out,
        "buffer_len_before": buf_len_before,
    }


def calibrate_all_17_strata_rolling_wf(
    df_prim: pd.DataFrame,
    s_tilde_test_2017_2019: Dict[int, np.ndarray],
    s_tilde_2016_inner_oof: np.ndarray,
    mask_2016_train_prim: np.ndarray,
    *,
    window_size: int = 200,
    min_ready: int = 50,
) -> Dict[str, np.ndarray]:
    """Calibrate `2017 -> 2018 -> 2019` `rolling_wf` stream across all 17 `(strategy_tag, tf)` strata.

    `s_tilde_test_2017_2019[yr]` contains `s_tilde` for `df_prim[df_prim[f"wf_{yr}_role"] == "TEST"]`.
    `s_tilde_2016_inner_oof` contains `Fold_WF_2017` inner 2-fold whole-cluster OOF `s_tilde` for
    `df_prim[mask_2016_train_prim]`.
    Returns arrays indexed over the full `len(df_prim)` (`NaN`/`-1` on `2016` non-test rows).
    """
    n_tot = len(df_prim)
    q35_all = np.full(n_tot, np.nan, dtype=np.float64)
    q25_all = np.full(n_tot, np.nan, dtype=np.float64)
    q50_all = np.full(n_tot, np.nan, dtype=np.float64)
    p65_all = np.full(n_tot, -1, dtype=np.int8)
    p75_all = np.full(n_tot, -1, dtype=np.int8)
    p50_all = np.full(n_tot, -1, dtype=np.int8)
    blen_all = np.full(n_tot, -1, dtype=np.int32)

    # Map 2017..2019 TEST scores into a combined array over df_prim
    s_ev_full = np.full(n_tot, np.nan, dtype=np.float64)
    ev_mask = np.zeros(n_tot, dtype=bool)
    for yr in (2017, 2018, 2019):
        m_y = (df_prim[f"wf_{yr}_role"].to_numpy() == "TEST")
        s_ev_full[m_y] = s_tilde_test_2017_2019[yr]
        ev_mask |= m_y

    s_wu_full = np.full(n_tot, np.nan, dtype=np.float64)
    s_wu_full[mask_2016_train_prim] = s_tilde_2016_inner_oof

    for (_stg, _tf), grp in df_prim.groupby(["strategy_tag", "tf"], sort=True):
        g_idx = grp.index.to_numpy(dtype=np.int64)
        wu_idx = g_idx[mask_2016_train_prim[g_idx]]
        ev_idx = g_idx[ev_mask[g_idx]]
        if ev_idx.size == 0:
            continue

        res = calibrate_stratum_causal_w200_stream(
            eval_entry_ts=df_prim["entry_close_ts"].to_numpy(dtype=np.int64)[ev_idx],
            eval_symbols=df_prim["symbol"].iloc[ev_idx].tolist(),
            eval_trading_dates=df_prim["entry_trading_date"].iloc[ev_idx].tolist(),
            eval_sides=df_prim["side"].to_numpy(dtype=np.int64)[ev_idx],
            eval_hash_ids=df_prim["sample_hash_id"].iloc[ev_idx].tolist(),
            eval_s_tilde=s_ev_full[ev_idx],
            prior_inner_oof_s_tilde=s_wu_full[wu_idx],
            warmup_entry_ts=df_prim["entry_close_ts"].to_numpy(dtype=np.int64)[wu_idx],
            warmup_symbols=df_prim["symbol"].iloc[wu_idx].tolist(),
            warmup_trading_dates=df_prim["entry_trading_date"].iloc[wu_idx].tolist(),
            warmup_sides=df_prim["side"].to_numpy(dtype=np.int64)[wu_idx],
            warmup_hash_ids=df_prim["sample_hash_id"].iloc[wu_idx].tolist(),
            warmup_s_tilde=s_wu_full[wu_idx],
            window_size=window_size,
            min_ready=min_ready,
        )
        q35_all[ev_idx] = res["q35_threshold"]
        q25_all[ev_idx] = res["q25_threshold"]
        q50_all[ev_idx] = res["q50_threshold"]
        p65_all[ev_idx] = res["pass_p65"]
        p75_all[ev_idx] = res["pass_p75"]
        p50_all[ev_idx] = res["pass_p50"]
        blen_all[ev_idx] = res["buffer_len_before"]

    return {
        "eval_mask": ev_mask,
        "s_tilde_eval": s_ev_full,
        "q35_threshold": q35_all,
        "q25_threshold": q25_all,
        "q50_threshold": q50_all,
        "pass_p65": p65_all,
        "pass_p75": p75_all,
        "pass_p50": p50_all,
        "buffer_len_before": blen_all,
    }


def calibrate_all_17_strata_cv4_purged(
    df_prim: pd.DataFrame,
    s_tilde_test_by_fold: Dict[int, np.ndarray],
    s_tilde_train_inner_oof_by_fold: Dict[int, np.ndarray],
    *,
    window_size: int = 200,
    min_ready: int = 50,
) -> Dict[str, np.ndarray]:
    """Calibrate 4-fold `cv4_purged` (`2016..2019`) OOF predictions across all 17 `(strategy_tag, tf)` strata.

    Each fold's `TEST` stream is calibrated strictly causally (`< t`) within that fold, using ONLY that fold's
    `TRAIN` inner 2-fold whole-cluster OOF scores as the `50 - |B|` cold-start prior distribution (zero In-Sample!).
    """
    n_tot = len(df_prim)
    s_oof = np.full(n_tot, np.nan, dtype=np.float64)
    q35_all = np.full(n_tot, np.nan, dtype=np.float64)
    q25_all = np.full(n_tot, np.nan, dtype=np.float64)
    q50_all = np.full(n_tot, np.nan, dtype=np.float64)
    p65_all = np.full(n_tot, -1, dtype=np.int8)
    p75_all = np.full(n_tot, -1, dtype=np.int8)
    p50_all = np.full(n_tot, -1, dtype=np.int8)
    blen_all = np.full(n_tot, -1, dtype=np.int32)

    for yr in (2016, 2017, 2018, 2019):
        role_arr = df_prim[f"cv4_{yr}_role"].to_numpy()
        te_mask = (role_arr == "TEST")
        tr_mask = (role_arr == "TRAIN")

        s_te_fold = np.full(n_tot, np.nan, dtype=np.float64)
        s_te_fold[te_mask] = s_tilde_test_by_fold[yr]
        s_oof[te_mask] = s_tilde_test_by_fold[yr]

        s_tr_ioof = np.full(n_tot, np.nan, dtype=np.float64)
        s_tr_ioof[tr_mask] = s_tilde_train_inner_oof_by_fold[yr]

        for (_stg, _tf), grp in df_prim.groupby(["strategy_tag", "tf"], sort=True):
            g_idx = grp.index.to_numpy(dtype=np.int64)
            te_idx = g_idx[te_mask[g_idx]]
            tr_idx = g_idx[tr_mask[g_idx]]
            if te_idx.size == 0:
                continue
            res = calibrate_stratum_causal_w200_stream(
                eval_entry_ts=df_prim["entry_close_ts"].to_numpy(dtype=np.int64)[te_idx],
                eval_symbols=df_prim["symbol"].iloc[te_idx].tolist(),
                eval_trading_dates=df_prim["entry_trading_date"].iloc[te_idx].tolist(),
                eval_sides=df_prim["side"].to_numpy(dtype=np.int64)[te_idx],
                eval_hash_ids=df_prim["sample_hash_id"].iloc[te_idx].tolist(),
                eval_s_tilde=s_te_fold[te_idx],
                prior_inner_oof_s_tilde=s_tr_ioof[tr_idx],
                window_size=window_size,
                min_ready=min_ready,
            )
            q35_all[te_idx] = res["q35_threshold"]
            q25_all[te_idx] = res["q25_threshold"]
            q50_all[te_idx] = res["q50_threshold"]
            p65_all[te_idx] = res["pass_p65"]
            p75_all[te_idx] = res["pass_p75"]
            p50_all[te_idx] = res["pass_p50"]
            blen_all[te_idx] = res["buffer_len_before"]

    assert bool(np.all(np.isfinite(s_oof))), "CV4_OOF_INCOMPLETE"
    return {
        "s_tilde_oof": s_oof,
        "q35_threshold": q35_all,
        "q25_threshold": q25_all,
        "q50_threshold": q50_all,
        "pass_p65": p65_all,
        "pass_p75": p75_all,
        "pass_p50": p50_all,
        "buffer_len_before": blen_all,
    }


# ---------------------------------------------------------------------------
# 4. Exact Vectorized Whole-Cluster Bootstrap (`B = 2,000`) & BH-FDR
# ---------------------------------------------------------------------------


def _prebuild_exact_auc_rank_buckets(
    y: np.ndarray,
    scores: np.ndarray,
    cluster_ids: np.ndarray,
) -> Tuple[int, np.ndarray, np.ndarray, np.ndarray, bool]:
    """Pre-sort `(scores, y, cluster_ids)` descending for fast exact cluster-weighted Mann-Whitney AUC."""
    y_i = np.asarray(y, dtype=np.int8)
    s_f = np.asarray(scores, dtype=np.float64)
    c_i = np.asarray(cluster_ids, dtype=np.int64)
    _, c_inv = np.unique(c_i, return_inverse=True)
    n_cl = int(c_inv.max()) + 1

    # Sort descending by score
    order = np.argsort(-s_f, kind="mergesort")
    s_desc = s_f[order]
    y_desc = y_i[order].astype(np.float64)
    c_desc = c_inv[order]

    has_ties = bool(np.any(np.diff(s_desc) == 0.0))
    return n_cl, s_desc, y_desc, c_desc, has_ties


def _cluster_weighted_auc_batch(
    mult_mat: np.ndarray,
    s_desc: np.ndarray,
    y_desc: np.ndarray,
    c_desc: np.ndarray,
    has_ties: bool,
) -> np.ndarray:
    """Compute exact weighted ROC-AUC for a batch `[B_chunk, N_clusters]` of bootstrap cluster multiplicities."""
    # w: [B_chunk, N]
    w = mult_mat[:, c_desc]
    w1 = w * y_desc[None, :]
    w0 = w * (1.0 - y_desc[None, :])
    tot1 = np.sum(w1, axis=1)
    tot0 = np.sum(w0, axis=1)
    denom = np.maximum(tot1 * tot0, 1e-18)

    if not has_ties:
        cum_w1 = np.cumsum(w1, axis=1)
        # Since w0 * w1 == 0 elementwise (y_desc is 0 or 1), cum_w1 at y==0 equals strictly higher-score w1 sum!
        num = np.sum(w0 * cum_w1, axis=1)
        return num / denom

    # Exact tie handling via unique score group reduction (`np.add.reduceat`)
    chg = np.empty(s_desc.size, dtype=bool)
    chg[0] = True
    chg[1:] = s_desc[1:] != s_desc[:-1]
    grp_starts = np.flatnonzero(chg)
    W1 = np.add.reduceat(w1, grp_starts, axis=1)
    W0 = np.add.reduceat(w0, grp_starts, axis=1)
    cum_W1 = np.cumsum(W1, axis=1)
    prev_W1 = cum_W1 - W1
    num = np.sum(W0 * (prev_W1 + 0.5 * W1), axis=1)
    return num / denom


def whole_cluster_bootstrap_two_sample_auc_diff(
    y_a: np.ndarray,
    scores_a: np.ndarray,
    clusters_a: np.ndarray,
    y_b: np.ndarray,
    scores_b: np.ndarray,
    clusters_b: np.ndarray,
    *,
    n_boot: int = 2000,
    seed: int = 2026122601,
    chunk_size: int = 100,
) -> Dict[str, Any]:
    """Exact `B = 2,000` whole-cluster bootstrap for `AUC(A) - AUC(B)` (`H1: AUC(A) > AUC(B)`)."""
    auc_a = float(roc_auc_score(y_a, scores_a))
    auc_b = float(roc_auc_score(y_b, scores_b))
    delta_obs = auc_a - auc_b

    n_ca, sa, ya, ca, ties_a = _prebuild_exact_auc_rank_buckets(y_a, scores_a, clusters_a)
    n_cb, sb, yb, cb, ties_b = _prebuild_exact_auc_rank_buckets(y_b, scores_b, clusters_b)

    # Sanity check exact identity on uniform weights (mult == 1) against sklearn
    chk_a = float(_cluster_weighted_auc_batch(np.ones((1, n_ca), dtype=np.float64), sa, ya, ca, ties_a)[0])
    chk_b = float(_cluster_weighted_auc_batch(np.ones((1, n_cb), dtype=np.float64), sb, yb, cb, ties_b)[0])
    if abs(chk_a - auc_a) > 1e-12 or abs(chk_b - auc_b) > 1e-12:
        raise RuntimeError(f"FAST_AUC_IDENTITY_MISMATCH:{chk_a} vs {auc_a}, {chk_b} vs {auc_b}")

    rng = np.random.default_rng(int(seed))
    boot_a = np.empty(n_boot, dtype=np.float64)
    boot_b = np.empty(n_boot, dtype=np.float64)

    for lo in range(0, n_boot, chunk_size):
        hi = min(n_boot, lo + chunk_size)
        bs = hi - lo
        draw_a = rng.integers(0, n_ca, size=(bs, n_ca))
        mult_a = np.zeros((bs, n_ca), dtype=np.float64)
        rows_a = np.arange(bs)[:, None]
        np.add.at(mult_a, (rows_a, draw_a), 1.0)
        boot_a[lo:hi] = _cluster_weighted_auc_batch(mult_a, sa, ya, ca, ties_a)

        draw_b = rng.integers(0, n_cb, size=(bs, n_cb))
        mult_b = np.zeros((bs, n_cb), dtype=np.float64)
        rows_b = np.arange(bs)[:, None]
        np.add.at(mult_b, (rows_b, draw_b), 1.0)
        boot_b[lo:hi] = _cluster_weighted_auc_batch(mult_b, sb, yb, cb, ties_b)

    boot_diff = boot_a - boot_b
    p_one_sided_gt0 = float((1 + int(np.sum(boot_diff <= 0.0))) / float(n_boot + 1))
    p_one_sided_lt0 = float((1 + int(np.sum(boot_diff >= 0.0))) / float(n_boot + 1))
    p_two_sided = min(1.0, 2.0 * min(p_one_sided_gt0, p_one_sided_lt0))

    return {
        "auc_a": round(auc_a, 6),
        "auc_b": round(auc_b, 6),
        "delta_auc": round(delta_obs, 6),
        "n_clusters_a": n_ca,
        "n_clusters_b": n_cb,
        "se_auc_a": round(float(np.std(boot_a, ddof=1)), 6),
        "se_auc_b": round(float(np.std(boot_b, ddof=1)), 6),
        "se_delta_auc": round(float(np.std(boot_diff, ddof=1)), 6),
        "ci95_auc_a": [round(float(x), 6) for x in np.quantile(boot_a, [0.025, 0.975])],
        "ci95_auc_b": [round(float(x), 6) for x in np.quantile(boot_b, [0.025, 0.975])],
        "ci95_delta_auc": [round(float(x), 6) for x in np.quantile(boot_diff, [0.025, 0.975])],
        "p_one_sided_gt0": round(p_one_sided_gt0, 6),
        "p_two_sided": round(p_two_sided, 6),
        "n_boot": int(n_boot),
    }


def whole_cluster_paired_bootstrap_filter_delta(
    cluster_ids: np.ndarray,
    y_garbage: np.ndarray,
    net_2t_r: np.ndarray,
    net_r_cap3: np.ndarray,
    pass_mask: np.ndarray,
    *,
    gross_r: Optional[np.ndarray] = None,
    n_boot: int = 2000,
    seed: int = 2026122601,
) -> Dict[str, Any]:
    """Exact `B = 2,000` whole-cluster paired bootstrap for filter deltas vs full denominator."""
    cids = np.asarray(cluster_ids, dtype=np.int64)
    yg = np.asarray(y_garbage, dtype=np.float64)
    rn = np.asarray(net_2t_r, dtype=np.float64)
    rc = np.asarray(net_r_cap3, dtype=np.float64)
    pm = (np.asarray(pass_mask) == 1).astype(np.float64)
    gr = np.asarray(gross_r, dtype=np.float64) if gross_r is not None else np.zeros_like(rn)

    _, c_inv = np.unique(cids, return_inverse=True)
    n_cl = int(c_inv.max()) + 1

    n_b_c = np.bincount(c_inv, minlength=n_cl).astype(np.float64)
    g_b_c = np.bincount(c_inv, weights=yg, minlength=n_cl)
    rn_b_c = np.bincount(c_inv, weights=rn, minlength=n_cl)
    rc_b_c = np.bincount(c_inv, weights=rc, minlength=n_cl)
    gr_b_c = np.bincount(c_inv, weights=gr, minlength=n_cl)

    n_k_c = np.bincount(c_inv, weights=pm, minlength=n_cl)
    g_k_c = np.bincount(c_inv, weights=yg * pm, minlength=n_cl)
    rn_k_c = np.bincount(c_inv, weights=rn * pm, minlength=n_cl)
    rc_k_c = np.bincount(c_inv, weights=rc * pm, minlength=n_cl)
    gr_k_c = np.bincount(c_inv, weights=gr * pm, minlength=n_cl)

    n_tot = float(np.sum(n_b_c))
    n_keep = float(np.sum(n_k_c))
    keep_rate = n_keep / max(1.0, n_tot)

    base_garb = float(np.sum(g_b_c)) / max(1.0, n_tot)
    filt_garb = float(np.sum(g_k_c)) / max(1.0, n_keep)
    d_garb = filt_garb - base_garb

    base_rn = float(np.sum(rn_b_c)) / max(1.0, n_tot)
    filt_rn = float(np.sum(rn_k_c)) / max(1.0, n_keep)
    d_rn = filt_rn - base_rn

    base_rc = float(np.sum(rc_b_c)) / max(1.0, n_tot)
    filt_rc = float(np.sum(rc_k_c)) / max(1.0, n_keep)
    d_rc = filt_rc - base_rc

    base_gr = float(np.sum(gr_b_c)) / max(1.0, n_tot)
    filt_gr = float(np.sum(gr_k_c)) / max(1.0, n_keep)
    d_gr = filt_gr - base_gr

    rng = np.random.default_rng(int(seed))
    draws = rng.integers(0, n_cl, size=(int(n_boot), n_cl))

    nb_s = np.maximum(np.sum(n_b_c[draws], axis=1), 1.0)
    nk_s = np.maximum(np.sum(n_k_c[draws], axis=1), 1.0)

    boot_d_garb = (np.sum(g_k_c[draws], axis=1) / nk_s) - (np.sum(g_b_c[draws], axis=1) / nb_s)
    boot_d_rn = (np.sum(rn_k_c[draws], axis=1) / nk_s) - (np.sum(rn_b_c[draws], axis=1) / nb_s)
    boot_d_rc = (np.sum(rc_k_c[draws], axis=1) / nk_s) - (np.sum(rc_b_c[draws], axis=1) / nb_s)
    boot_d_gr = (np.sum(gr_k_c[draws], axis=1) / nk_s) - (np.sum(gr_b_c[draws], axis=1) / nb_s)

    p_garb_lt0 = float((1 + int(np.sum(boot_d_garb >= 0.0))) / float(n_boot + 1))
    p_rn_gt0 = float((1 + int(np.sum(boot_d_rn <= 0.0))) / float(n_boot + 1))
    p_rc_gt0 = float((1 + int(np.sum(boot_d_rc <= 0.0))) / float(n_boot + 1))
    p_gr_gt0 = float((1 + int(np.sum(boot_d_gr <= 0.0))) / float(n_boot + 1))

    return {
        "n_base": int(round(n_tot)),
        "n_keep": int(round(n_keep)),
        "n_clusters": n_cl,
        "keep_rate": round(keep_rate, 6),
        "base_garbage_rate": round(base_garb, 6),
        "filt_garbage_rate": round(filt_garb, 6),
        "delta_garbage_rate": round(d_garb, 6),
        "delta_garbage_pp": round(100.0 * d_garb, 4),
        "ci95_delta_garbage_pp": [round(100.0 * float(x), 4) for x in np.quantile(boot_d_garb, [0.025, 0.975])],
        "p_garbage_lt0": round(p_garb_lt0, 6),
        "base_net_2t_r": round(base_rn, 6),
        "filt_net_2t_r": round(filt_rn, 6),
        "delta_net_2t_r": round(d_rn, 6),
        "ci95_delta_net_2t_r": [round(float(x), 6) for x in np.quantile(boot_d_rn, [0.025, 0.975])],
        "p_net_2t_gt0": round(p_rn_gt0, 6),
        "base_net_r_cap3": round(base_rc, 6),
        "filt_net_r_cap3": round(filt_rc, 6),
        "delta_net_r_cap3": round(d_rc, 6),
        "ci95_delta_net_r_cap3": [round(float(x), 6) for x in np.quantile(boot_d_rc, [0.025, 0.975])],
        "p_cap3_gt0": round(p_rc_gt0, 6),
        "base_gross_r": round(base_gr, 6),
        "filt_gross_r": round(filt_gr, 6),
        "delta_gross_r": round(d_gr, 6),
        "ci95_delta_gross_r": [round(float(x), 6) for x in np.quantile(boot_d_gr, [0.025, 0.975])],
        "p_gross_gt0": round(p_gr_gt0, 6),
    }


def bh_fdr_adjust_with_total_m(p_values: Sequence[float], m_total: int) -> List[float]:
    """Benjamini-Hochberg FDR adjustment against conservative ledger size `m_total >= len(p_values)`.

    Implements `q_M(r) = min_{j >= r} min(1.0, (m_total / j) * p_(j))` where `p_(1) <= ... <= p_(k)`.
    Note: when `k = len(p_values) < m_total` (e.g. Stage 1 interim `k = 3` before the remaining 12 S2
    models run), treating unobserved `m_total - k` tests conservatively as `p = 1.0` yields the exact
    same formula `min_{j in r..k} min(1.0, (m_total / j) * p_(j))`.
    """
    p_arr = np.asarray(p_values, dtype=np.float64)
    k = int(p_arr.size)
    if k == 0:
        return []
    if m_total < k:
        raise ValueError(f"m_total ({m_total}) must be >= len(p_values) ({k})")

    order = np.argsort(p_arr, kind="mergesort")
    p_sorted = p_arr[order]
    ranks = np.arange(1, k + 1, dtype=np.float64)
    raw_q = (float(m_total) / ranks) * p_sorted
    # Reverse cumulative minimum + cap at 1.0
    q_sorted = np.minimum(1.0, np.minimum.accumulate(raw_q[::-1])[::-1])
    q_out = np.empty(k, dtype=np.float64)
    q_out[order] = q_sorted
    return [float(x) for x in q_out]
