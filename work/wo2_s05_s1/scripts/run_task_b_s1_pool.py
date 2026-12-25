#!/usr/bin/env python3
"""WO-2 Task B (S1-Pool) & Section 4.5 Frozen Split Masks Builder.

Strictly implements WO-2 Sections 3.1, 3.2, 3.3, and 4.5 (M = 0, GPU = 0h):
1. W_max = 10 trading-day bounded-anchor anti-percolation wave clustering
   (`assign_anchored_wave_clusters_w10`), curing 974-day single-linkage percolation.
2. Same-track non-overlapping primary mask (`is_non_overlapping_primary`, `burst_seq_rank`)
   within each `(strategy_tag, symbol, tf, side)` sorted by `(entry_close_ts, sample_hash_id)`.
3. Dual comparison despam & 5m support audit tables:
   - `work/wo2_s05_s1/tables/s1_despam_and_tf_support.csv`
   - `work/wo2_s05_s1/tables/s1_5m_wta_onset_symbol_breakdown.csv`
   - `work/wo2_s05_s1/tables/pot2_deferred_registry.csv`
4. Three unlabeled topological candidate training weight families (`0` label reads!):
   - `w_cand1_cluster_inv` (+ `_all`)
   - `w_cand2_tag_equal_cluster_inv` (+ `_core5_only`, `_all`)
   - `w_cand3_sqrt_dampened` (+ `_all`)
5. Physically isolated pool & META tables:
   - `work/wo2_s05_s1/pools/pot1_core5_eval_pass_only.parquet` (`is_near_miss == 0` 100%)
   - `work/wo2_s05_s1/pools/pot1_d3_nearmiss_train_only.parquet` (`is_near_miss == 1` 100%)
   - `work/wo2_s05_s1/pools/pot1_high_purity_benchmark.parquet` (`P-H05` + `S-E2_2L3L`, 601 rows)
   (Plus identical `META_*.parquet` copies under `work/wo2_s05_s1/features/` per Section 4.5.)
6. Pre-frozen dual validation split masks (`rolling_wf` 2017-2019 & `cv4_purged` 2016-2019
   with 15-trading-day embargo + whole wave-cluster boundary isolation).
"""
from __future__ import annotations

import datetime as dt
import gc
import hashlib
import json
import math
import resource
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
WO1_ROOT = REPO_ROOT / "work" / "wo1_s0pre_s0"
WO2_ROOT = REPO_ROOT / "work" / "wo2_s05_s1"
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"

for _p in (
    str(REPO_ROOT),
    str(REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"),
    str(WO1_ROOT / "scripts"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from src.binding_mt1_v3 import FORBIDDEN_SYMBOLS_T5, PRE20_CUTOFF_TS  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402
from wo1_exec_engine import (  # noqa: E402
    Pre20TradingCalendar,
    eval_entry_ma_alignment,
    eval_pure_barrier_h48,
    load_contract_pre20_bars_by_tf,
    precompute_ma_context_flags,
    resolve_pre20_contract_dir,
    simulate_shadow_exit_s23,
)

POT1_CORE5_TAGS: Tuple[str, ...] = (
    "Run48_D3_All",
    "WTA-Onset_ZC3T_Slope",
    "F-SB1_StepBE",
    "U3-Wave_Tiered",
    "cand_cascade_v2_p3_fs3_swing_60m_1d",
)
POT1_BENCHMARK_TAGS: Tuple[str, ...] = (
    "P-H05",
    "S-E2_2L3L",
)
POT2_DEFERRED_TAG: str = "cand_highwr_evo3_ds4_3m_1d"
TARGET_TFS_5: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m")

# Shanghai wall-clock epoch seconds (matching open_ts / close_ts convention where 2020-01-01 00:00:00 == 1577836800)
SH_WALLCLOCK_JAN1_TS: Dict[int, int] = {
    yr: int(dt.datetime(yr, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
    for yr in (2016, 2017, 2018, 2019, 2020)
}
assert SH_WALLCLOCK_JAN1_TS[2020] == PRE20_CUTOFF_TS


# ---------------------------------------------------------------------------
# Section 3.1: Bounded-Anchor Anti-Percolation Wave Clustering (W_max = 10d)
# ---------------------------------------------------------------------------


def assign_anchored_wave_clusters_w10(
    sector_ids: Sequence[str],
    sides: np.ndarray,
    entry_ts: np.ndarray,
    exit_ts: np.ndarray,
    entry_d_idx: np.ndarray,
    symbols: Sequence[str],
    tfs: Sequence[str],
    strategy_tags: Sequence[str],
    sample_hash_ids: Sequence[str],
    *,
    w_max_days: int = 10,
    local_gap_days: int = 3,
) -> Tuple[np.ndarray, np.ndarray, int]:
    """Deterministic bounded-anchor wave clustering (`W_max = 10` trading days).

    Returns:
      cluster_ids: int64[N] globally unique 0..n_clusters-1
      cluster_anchor_d_idx: int64[N] anchor trading day index of each row's cluster
      n_clusters: int total number of distinct wave clusters
    """
    n = len(sector_ids)
    if n == 0:
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64), 0

    cluster_ids = np.full(n, -1, dtype=np.int64)
    cluster_anchors = np.full(n, -1, dtype=np.int64)

    channels: Dict[Tuple[str, int], List[int]] = {}
    for i in range(n):
        channels.setdefault((str(sector_ids[i]), int(sides[i])), []).append(i)

    next_cid = 0
    for (_sec, _sd), idxs in sorted(channels.items()):
        # Section 3.1.2 strict deterministic ascending order
        idxs_sorted = sorted(
            idxs,
            key=lambda k: (
                int(entry_ts[k]),
                int(exit_ts[k]),
                str(symbols[k]),
                str(tfs[k]),
                str(strategy_tags[k]),
                str(sample_hash_ids[k]),
            ),
        )
        i0 = idxs_sorted[0]
        cur_cid = next_cid
        next_cid += 1
        anchor_d = int(entry_d_idx[i0])
        last_d = anchor_d
        max_x_ts = int(exit_ts[i0])

        cluster_ids[i0] = cur_cid
        cluster_anchors[i0] = anchor_d

        for k in idxs_sorted[1:]:
            e_ts = int(entry_ts[k])
            x_ts = int(exit_ts[k])
            e_d = int(entry_d_idx[k])

            if e_d < last_d:
                raise RuntimeError(
                    f"NON_MONOTONIC_TRADING_DAY_IN_CHANNEL:e_d={e_d}<last_d={last_d} at ts={e_ts}"
                )

            local_conn = (e_ts <= max_x_ts) or ((e_d - last_d) <= local_gap_days)
            span_ok = (e_d - anchor_d) <= w_max_days

            if local_conn and span_ok:
                last_d = max(last_d, e_d)
                if x_ts > max_x_ts:
                    max_x_ts = x_ts
            else:
                cur_cid = next_cid
                next_cid += 1
                anchor_d = e_d
                last_d = e_d
                max_x_ts = x_ts

            cluster_ids[k] = cur_cid
            cluster_anchors[k] = anchor_d

    # Post-condition invariant check: every cluster span <= w_max_days
    df_chk = pd.DataFrame({"cid": cluster_ids, "d": entry_d_idx})
    spans = df_chk.groupby("cid")["d"].agg(lambda s: int(s.max() - s.min()))
    max_span_obs = int(spans.max()) if len(spans) > 0 else 0
    if max_span_obs > w_max_days:
        raise RuntimeError(f"W10_SPAN_INVARIANT_BREACH:max_span={max_span_obs}>{w_max_days}")

    return cluster_ids, cluster_anchors, next_cid


def compute_neff_w10(df: pd.DataFrame) -> int:
    if len(df) == 0:
        return 0
    _, _, n_cl = assign_anchored_wave_clusters_w10(
        df["sector_id"].tolist(),
        df["side"].to_numpy(dtype=np.int64),
        df["entry_close_ts"].to_numpy(dtype=np.int64),
        df["exit_close_ts"].to_numpy(dtype=np.int64),
        df["entry_d_idx"].to_numpy(dtype=np.int64),
        df["symbol"].tolist(),
        df["tf"].tolist(),
        df["strategy_tag"].tolist(),
        df["sample_hash_id"].tolist(),
    )
    return int(n_cl)


# ---------------------------------------------------------------------------
# Section 3.2: Same-Track Non-Overlapping Primary Mask
# ---------------------------------------------------------------------------


def assign_non_overlapping_primary_mask(df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
    """Compute (`is_non_overlapping_primary`, `burst_seq_rank`) per `(strategy_tag, symbol, tf, side)`."""
    n = len(df)
    is_prim = np.zeros(n, dtype=np.int8)
    burst_rank = np.zeros(n, dtype=np.int32)
    if n == 0:
        return is_prim, burst_rank

    e_ts = df["entry_close_ts"].to_numpy(dtype=np.int64)
    x_ts = df["exit_close_ts"].to_numpy(dtype=np.int64)
    hids = df["sample_hash_id"].tolist()
    tags = df["strategy_tag"].tolist()
    syms = df["symbol"].tolist()
    tfs = df["tf"].tolist()
    sides = df["side"].to_numpy(dtype=np.int64)

    tracks: Dict[Tuple[str, str, str, int], List[int]] = {}
    for i in range(n):
        tracks.setdefault((str(tags[i]), str(syms[i]), str(tfs[i]), int(sides[i])), []).append(i)

    for _tkey, idxs in tracks.items():
        idxs_s = sorted(idxs, key=lambda k: (int(e_ts[k]), str(hids[k])))
        active_primary_exit_ts = -1
        cur_rank = 0
        for k in idxs_s:
            if int(e_ts[k]) > active_primary_exit_ts:
                is_prim[k] = 1
                cur_rank = 1
                burst_rank[k] = 1
                active_primary_exit_ts = int(x_ts[k])
            else:
                is_prim[k] = 0
                cur_rank += 1
                burst_rank[k] = cur_rank

    return is_prim, burst_rank


# ---------------------------------------------------------------------------
# Deterministic `sample_hash_id` Generator
# ---------------------------------------------------------------------------


def assign_deterministic_sample_hash_ids(df: pd.DataFrame) -> List[str]:
    """Assign globally deterministic 24-hex SHA-256 `sample_hash_id`."""
    seen_counts: Dict[str, int] = {}
    out: List[str] = []
    for r in df.itertuples(index=False):
        base_key = (
            f"{int(r.is_near_miss)}|{r.strategy_tag}|{r.symbol}|"
            f"{r.contract_id}|{r.tf}|{int(r.entry_close_ts)}|{int(r.side)}"
        )
        cnt = seen_counts.get(base_key, 0)
        seen_counts[base_key] = cnt + 1
        full_key = base_key if cnt == 0 else f"{base_key}|dup{cnt}"
        hid = hashlib.sha256(full_key.encode("utf-8")).hexdigest()[:24]
        out.append(hid)
    if len(set(out)) != len(out):
        raise RuntimeError("SAMPLE_HASH_ID_COLLISION_DETECTED")
    return out


# ---------------------------------------------------------------------------
# Section 3.2.3: Three Unlabeled Topological Candidate Training Weights
# ---------------------------------------------------------------------------


def compute_unlabeled_candidate_weights(
    df_joint: pd.DataFrame,
    *,
    primary_only: bool,
    core5_only_flag: bool = False,
    cluster_col: str,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute (w_cand1_cluster_inv, w_cand2_tag_equal_cluster_inv, w_cand3_sqrt_dampened).

    ZERO label columns are accessed; depends purely on (is_near_miss, is_non_overlapping_primary,
    strategy_tag, wave_cluster_id). Normalized so active samples have mean == 1.0 (inactive == 0.0).
    """
    n = len(df_joint)
    w1 = np.zeros(n, dtype=np.float64)
    w2 = np.zeros(n, dtype=np.float64)
    w3 = np.zeros(n, dtype=np.float64)

    is_nm = df_joint["is_near_miss"].to_numpy(dtype=np.int8)
    is_pr = df_joint["is_non_overlapping_primary"].to_numpy(dtype=np.int8)
    tags = df_joint["strategy_tag"].to_numpy(dtype=object)
    cids = df_joint[cluster_col].to_numpy(dtype=np.int64)

    active = np.ones(n, dtype=bool)
    if primary_only:
        active &= (is_pr == 1)
    if core5_only_flag:
        active &= (is_nm == 0)

    n_act = int(np.sum(active))
    if n_act == 0:
        return w1, w2, w3

    act_idx = np.flatnonzero(active)
    prior_disc = np.where(is_nm[act_idx] == 1, 0.5, 1.0)

    # 1) w_cand1_cluster_inv: pure wave-cluster inverse multiplicity (with 0.5 prior discount on near-miss)
    c_act = cids[act_idx]
    _, inv_map, c_counts = np.unique(c_act, return_inverse=True, return_counts=True)
    raw_w1 = prior_disc / c_counts[inv_map].astype(np.float64)
    w1[act_idx] = raw_w1 * (float(n_act) / float(np.sum(raw_w1)))

    # Within-tag wave-cluster inverse multiplicity for w_cand2 & w_cand3
    t_act = tags[act_idx]
    unique_tags = sorted(set(str(x) for x in t_act.tolist()))
    n_tags = len(unique_tags)

    tag_raw_within: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    tag_eff_counts: Dict[str, float] = {}
    for tg in unique_tags:
        m_t = (t_act == tg)
        pos_t = act_idx[m_t]
        disc_t = prior_disc[m_t]
        c_t = c_act[m_t]
        _, inv_t, cnt_t = np.unique(c_t, return_inverse=True, return_counts=True)
        rw_t = disc_t / cnt_t[inv_t].astype(np.float64)
        tag_raw_within[tg] = (pos_t, rw_t)
        # Effective count for sqrt dampening (sum of prior-discounted samples in tag)
        tag_eff_counts[tg] = float(np.sum(disc_t))

    # 2) w_cand2_tag_equal_cluster_inv: each of the 5 strategy_tags gets exact 1/n_tags (20%) share
    share_per_tag = float(n_act) / float(n_tags)
    for tg in unique_tags:
        pos_t, rw_t = tag_raw_within[tg]
        s_rw = float(np.sum(rw_t))
        if s_rw > 0.0:
            w2[pos_t] = rw_t * (share_per_tag / s_rw)

    # 3) w_cand3_sqrt_dampened: tag total share proportional to sqrt(N_tag) * within-tag cluster_inv
    sqrt_sum = sum(math.sqrt(max(1.0, v)) for v in tag_eff_counts.values())
    for tg in unique_tags:
        pos_t, rw_t = tag_raw_within[tg]
        s_rw = float(np.sum(rw_t))
        tag_budget = float(n_act) * (math.sqrt(max(1.0, tag_eff_counts[tg])) / sqrt_sum)
        if s_rw > 0.0:
            w3[pos_t] = rw_t * (tag_budget / s_rw)

    return w1, w2, w3


# ---------------------------------------------------------------------------
# Section 4.5: Pre-Frozen Dual Validation Split Masks (`rolling_wf` & `cv4_purged`)
# ---------------------------------------------------------------------------


def assign_dual_validation_splits(
    df_core5: pd.DataFrame,
    df_nm: pd.DataFrame,
    cal: Pre20TradingCalendar,
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, Any]]:
    """Assign exact Section 4.5 `rolling_wf` (2017-2019) & `cv4_purged` (2016-2019) role masks.

    Guarantees:
    - Near-miss rows NEVER receive role == 'TEST' in any fold.
    - `rolling_wf` Fold Y: TRAIN requires `year < Y` AND `exit_close_ts < Jan1(Y)` AND `exit_d_idx < d_start(Y)`;
      cross-year open trades are marked `'PURGED_CROSS_YEAR_OPEN'`.
    - `cv4_purged` Fold Y: whole `wave_cluster_id` (and `wave_cluster_id_with_nm`) assigned to its anchor year;
      TRAIN purges any sample sharing cluster ID with TEST or whose `[entry_d_idx, exit_d_idx]` intersects
      `[d_start(Y) - 15, d_end(Y) + 15]`.
    """
    year_d_bounds: Dict[int, Tuple[int, int]] = {}
    for yr in (2016, 2017, 2018, 2019):
        yd = [idx for d, idx in cal.date_to_idx.items() if d.startswith(f"{yr}-")]
        year_d_bounds[yr] = (min(yd), max(yd))

    def _d_idx_to_year(d_idx: int) -> int:
        ds = cal.dates[int(d_idx)]
        return int(ds[:4])

    c5 = df_core5.copy()
    nm = df_nm.copy()

    split_summary: Dict[str, Any] = {
        "year_trading_day_bounds": {str(k): {"d_start": v[0], "d_end": v[1]} for k, v in year_d_bounds.items()},
        "rolling_wf": {},
        "cv4_purged": {},
    }

    # 1. Economic Main Gate: rolling_wf (2017, 2018, 2019)
    for test_yr in (2017, 2018, 2019):
        jan1_ts = SH_WALLCLOCK_JAN1_TS[test_yr]
        d_start_y = year_d_bounds[test_yr][0]
        col = f"wf_{test_yr}_role"

        for sub_df, is_nearmiss_pool in ((c5, False), (nm, True)):
            ey = sub_df["year"].to_numpy(dtype=np.int32)
            x_ts = sub_df["exit_close_ts"].to_numpy(dtype=np.int64)
            x_d = sub_df["exit_d_idx"].to_numpy(dtype=np.int64)
            roles = np.full(len(sub_df), "FUTURE_UNUSED", dtype=object)

            pre_m = ey < test_yr
            clean_close = pre_m & (x_ts < jan1_ts) & (x_d < d_start_y)
            cross_open = pre_m & (~clean_close)
            roles[clean_close] = "TRAIN"
            roles[cross_open] = "PURGED_CROSS_YEAR_OPEN"

            if is_nearmiss_pool:
                roles[ey == test_yr] = "EXCLUDED_NEARMISS_IN_TEST_YEAR"
            else:
                roles[ey == test_yr] = "TEST"

            sub_df[col] = roles

        # Verify zero leakage
        assert int(np.sum(nm[col] == "TEST")) == 0
        tr_c5 = c5[c5[col] == "TRAIN"]
        tr_nm = nm[nm[col] == "TRAIN"]
        if len(tr_c5) > 0:
            assert int(tr_c5["exit_close_ts"].max()) < jan1_ts
        if len(tr_nm) > 0:
            assert int(tr_nm["exit_close_ts"].max()) < jan1_ts

        split_summary["rolling_wf"][f"Fold_WF_{test_yr}"] = {
            "test_year": test_yr,
            "jan1_cutoff_ts": jan1_ts,
            "core5_train_all": int(np.sum(c5[col] == "TRAIN")),
            "core5_train_primary": int(np.sum((c5[col] == "TRAIN") & (c5["is_non_overlapping_primary"] == 1))),
            "core5_purged_cross_year_all": int(np.sum(c5[col] == "PURGED_CROSS_YEAR_OPEN")),
            "core5_test_all": int(np.sum(c5[col] == "TEST")),
            "core5_test_primary": int(np.sum((c5[col] == "TEST") & (c5["is_non_overlapping_primary"] == 1))),
            "nearmiss_train_all": int(np.sum(nm[col] == "TRAIN")),
            "nearmiss_train_primary": int(np.sum((nm[col] == "TRAIN") & (nm["is_non_overlapping_primary"] == 1))),
            "nearmiss_purged_cross_year_all": int(np.sum(nm[col] == "PURGED_CROSS_YEAR_OPEN")),
            "nearmiss_test_count": 0,
        }

    # 2. Statistical Main Gate: cv4_purged (2016, 2017, 2018, 2019) with 15-trading-day Embargo & whole-cluster lock
    c5_anchor_yr = np.array([_d_idx_to_year(d) for d in c5["wave_anchor_d_idx"].to_numpy(dtype=np.int64)], dtype=np.int32)
    c5["wave_anchor_year"] = c5_anchor_yr
    nm_anchor_yr = np.array([_d_idx_to_year(d) for d in nm["wave_anchor_d_idx_with_nm"].to_numpy(dtype=np.int64)], dtype=np.int32)
    nm["wave_anchor_year"] = nm_anchor_yr

    for test_yr in (2016, 2017, 2018, 2019):
        d_start_y, d_end_y = year_d_bounds[test_yr]
        forbid_lo = d_start_y - 15
        forbid_hi = d_end_y + 15
        col = f"cv4_{test_yr}_role"

        # Whole-cluster assignment to test fold by cluster anchor year
        test_mask_c5 = (c5_anchor_yr == test_yr)
        test_cids_pure = set(c5.loc[test_mask_c5, "wave_cluster_id"].to_numpy(dtype=np.int64).tolist())
        test_cids_joint = set(c5.loc[test_mask_c5, "wave_cluster_id_with_nm"].to_numpy(dtype=np.int64).tolist())

        # Core5 roles
        e_d5 = c5["entry_d_idx"].to_numpy(dtype=np.int64)
        x_d5 = c5["exit_d_idx"].to_numpy(dtype=np.int64)
        cid5_pure = c5["wave_cluster_id"].to_numpy(dtype=np.int64)
        cid5_joint = c5["wave_cluster_id_with_nm"].to_numpy(dtype=np.int64)

        in_embargo_5 = (e_d5 <= forbid_hi) & (x_d5 >= forbid_lo)
        share_cluster_5 = np.isin(cid5_pure, list(test_cids_pure)) | np.isin(cid5_joint, list(test_cids_joint))

        roles5 = np.full(len(c5), "TRAIN", dtype=object)
        roles5[in_embargo_5 | share_cluster_5] = "PURGED_EMBARGO_15D"
        roles5[test_mask_c5] = "TEST"
        c5[col] = roles5

        # Near-miss roles (NEVER TEST!)
        e_dnm = nm["entry_d_idx"].to_numpy(dtype=np.int64)
        x_dnm = nm["exit_d_idx"].to_numpy(dtype=np.int64)
        cidnm_joint = nm["wave_cluster_id_with_nm"].to_numpy(dtype=np.int64)
        nm_in_test_yr = (nm_anchor_yr == test_yr) | (nm["year"].to_numpy(dtype=np.int32) == test_yr)
        in_embargo_nm = (e_dnm <= forbid_hi) & (x_dnm >= forbid_lo)
        share_cluster_nm = np.isin(cidnm_joint, list(test_cids_joint))

        roles_nm = np.full(len(nm), "TRAIN", dtype=object)
        roles_nm[in_embargo_nm | share_cluster_nm] = "PURGED_EMBARGO_15D"
        roles_nm[nm_in_test_yr] = "EXCLUDED_NEARMISS_IN_TEST_FOLD"
        nm[col] = roles_nm

        # Hard zero-leakage assertions
        assert int(np.sum(nm[col] == "TEST")) == 0
        tr5_cids = set(c5.loc[c5[col] == "TRAIN", "wave_cluster_id"].tolist())
        te5_cids = set(c5.loc[c5[col] == "TEST", "wave_cluster_id"].tolist())
        assert tr5_cids.isdisjoint(te5_cids), f"CV4_{test_yr}_CLUSTER_LEAKAGE"

        tr_joint_cids = set(c5.loc[c5[col] == "TRAIN", "wave_cluster_id_with_nm"].tolist()) | set(
            nm.loc[nm[col] == "TRAIN", "wave_cluster_id_with_nm"].tolist()
        )
        te_joint_cids = set(c5.loc[c5[col] == "TEST", "wave_cluster_id_with_nm"].tolist())
        assert tr_joint_cids.isdisjoint(te_joint_cids), f"CV4_{test_yr}_JOINT_CLUSTER_LEAKAGE"

        # Assert 15-day embargo holds on every TRAIN row in both Core5 and NearMiss
        for tr_sub in (c5[c5[col] == "TRAIN"], nm[nm[col] == "TRAIN"]):
            if len(tr_sub) > 0:
                bad = (tr_sub["entry_d_idx"] <= forbid_hi) & (tr_sub["exit_d_idx"] >= forbid_lo)
                assert not bool(np.any(bad)), f"CV4_{test_yr}_15D_EMBARGO_VIOLATION"

        split_summary["cv4_purged"][f"Fold_CV4_{test_yr}"] = {
            "test_year": test_yr,
            "embargo_d_range": [int(forbid_lo), int(forbid_hi)],
            "core5_train_all": int(np.sum(c5[col] == "TRAIN")),
            "core5_train_primary": int(np.sum((c5[col] == "TRAIN") & (c5["is_non_overlapping_primary"] == 1))),
            "core5_purged_embargo_all": int(np.sum(c5[col] == "PURGED_EMBARGO_15D")),
            "core5_test_all": int(np.sum(c5[col] == "TEST")),
            "core5_test_primary": int(np.sum((c5[col] == "TEST") & (c5["is_non_overlapping_primary"] == 1))),
            "nearmiss_train_all": int(np.sum(nm[col] == "TRAIN")),
            "nearmiss_train_primary": int(np.sum((nm[col] == "TRAIN") & (nm["is_non_overlapping_primary"] == 1))),
            "nearmiss_purged_or_excluded_all": int(np.sum(nm[col] != "TRAIN")),
            "nearmiss_test_count": 0,
        }

    # Verify every Core5 sample is TEST in exactly one of the 4 CV4 folds (100% OOF coverage!)
    test_hits = sum((c5[f"cv4_{yr}_role"] == "TEST").astype(np.int32) for yr in (2016, 2017, 2018, 2019))
    assert bool(np.all(test_hits == 1)), "CV4_OOF_PARTITION_NOT_EXACT_1_PER_SAMPLE"

    return c5, nm, split_summary


# ---------------------------------------------------------------------------
# Audit Table Builders (`s1_despam_and_tf_support.csv` & `5m` Breakdown)
# ---------------------------------------------------------------------------


def _summarize_slice_despam(pool_group: str, tag_label: str, tf_label: str, sub: pd.DataFrame) -> Dict[str, Any]:
    n_all = int(len(sub))
    sub_p = sub[sub["is_non_overlapping_primary"] == 1]
    n_prim = int(len(sub_p))
    keep_ratio = (float(n_prim) / float(n_all)) if n_all > 0 else 0.0
    neff_all = compute_neff_w10(sub) if n_all > 0 else 0
    neff_prim = compute_neff_w10(sub_p) if n_prim > 0 else 0

    def _m(s: pd.Series) -> Any:
        return round(float(s.mean()), 6) if len(s) > 0 else ""

    return {
        "pool_group": pool_group,
        "strategy_tag": tag_label,
        "tf": tf_label,
        "n_raw_all": n_all,
        "n_primary_non_overlap": n_prim,
        "primary_keep_ratio": round(keep_ratio, 6) if n_all > 0 else "",
        "n_eff_w10_all": neff_all,
        "n_eff_w10_primary": neff_prim,
        "winrate_net_2t_all": round(float((sub["net_2t_r"] > 0.0).mean()), 6) if n_all > 0 else "",
        "winrate_net_2t_primary": round(float((sub_p["net_2t_r"] > 0.0).mean()), 6) if n_prim > 0 else "",
        "mean_net_r_2t_all": _m(sub["net_2t_r"]),
        "mean_net_r_2t_primary": _m(sub_p["net_2t_r"]),
        "mean_net_r_cap3_primary": _m(sub_p["net_r_cap3"]),
        "y_garbage_rate_all": _m(sub["y_garbage"]),
        "y_garbage_rate_primary": _m(sub_p["y_garbage"]),
        "y_fattail_barrier_rate_all": _m(sub["y_fattail_barrier"]),
        "y_fattail_barrier_rate_primary": _m(sub_p["y_fattail_barrier"]),
        "y_fattail_realized_net_rate_all": _m(sub["y_fattail_realized"]),
        "y_fattail_realized_net_rate_primary": _m(sub_p["y_fattail_realized"]),
        "median_friction_r_2t_primary": round(float(sub_p["friction_r_2t"].median()), 6) if n_prim > 0 else "",
        "p90_friction_r_2t_primary": round(float(sub_p["friction_r_2t"].quantile(0.90)), 6) if n_prim > 0 else "",
        "n_symbols_covered_primary": int(sub_p["symbol"].nunique()) if n_prim > 0 else 0,
        "n_35k_symbols_covered_primary": int(sub_p.loc[sub_p["in_35k_subpool"] == 1, "symbol"].nunique()) if n_prim > 0 else 0,
    }


def main() -> int:
    t0 = time.perf_counter()
    for d in ("pools", "features", "tables", "evidence", "logs", "scripts"):
        (WO2_ROOT / d).mkdir(parents=True, exist_ok=True)

    print("[Task B] Loading WO-1 verified PRE20 symbol universe & per-symbol caches...", flush=True)
    univ_df = pd.read_csv(WO1_ROOT / "tables" / "task_b_symbol_universe.csv")
    res_df = univ_df[univ_df["in_research_pool"] == 1].copy()
    assert len(res_df) == 25

    sym_specs: Dict[str, Dict[str, Any]] = {}
    for _, r in res_df.iterrows():
        sym = str(r["symbol"])
        if sym in FORBIDDEN_SYMBOLS_T5:
            raise RuntimeError(f"FORBIDDEN_T5_SYMBOL:{sym}")
        sym_specs[sym] = {
            "tick_size": float(r["tick_size"]),
            "contract_unit": float(r["contract_unit"]),
            "sector_id": str(r["sector_id"]),
            "in_35k_subpool": int(r["in_35k_tradable_subpool"]),
        }

    tr_parts: List[pd.DataFrame] = []
    nm_parts: List[pd.DataFrame] = []
    for sym in sorted(sym_specs.keys()):
        sd = sym.replace(".", "_")
        tp = WO1_ROOT / "evidence" / "_sym_trades" / f"{sd}.parquet"
        np_p = WO1_ROOT / "evidence" / "_sym_nearmiss" / f"{sd}.parquet"
        if tp.is_file():
            tr_parts.append(pd.read_parquet(tp))
        if np_p.is_file():
            nm_parts.append(pd.read_parquet(np_p))

    tr_all = pd.concat(tr_parts, ignore_index=True)
    nm_raw_all = pd.concat(nm_parts, ignore_index=True)

    # Global PRE20 & T5 firewall checks on loaded inputs
    assert tr_all["symbol"].isin(FORBIDDEN_SYMBOLS_T5).sum() == 0
    assert nm_raw_all["symbol"].isin(FORBIDDEN_SYMBOLS_T5).sum() == 0
    assert int(tr_all["entry_close_ts"].max()) < PRE20_CUTOFF_TS
    assert int(tr_all["exit_close_ts"].max()) < PRE20_CUTOFF_TS
    assert int(nm_raw_all["entry_close_ts"].max()) < PRE20_CUTOFF_TS
    assert float(tr_all["risk_ticks_audit"].min()) >= 4.0 - 1e-12
    assert float(nm_raw_all["risk_ticks_audit"].min()) >= 4.0 - 1e-12

    # 1. Deferred Pot-2 Registry (`cand_highwr_evo3_ds4_3m_1d`) — isolated without mixing into Pot-1
    df_pot2 = tr_all[tr_all["strategy_tag"] == POT2_DEFERRED_TAG].copy()
    pot2_rows = [
        {
            "pot_id": "Pot-2_ShortLock_Deferred",
            "strategy_family": "RESERVE",
            "strategy_tag": POT2_DEFERRED_TAG,
            "status": "DEFERRED_ISOLATED_FROM_POT1",
            "n_raw_ge4_pre20": int(len(df_pot2)),
            "active_tfs": ",".join(sorted(df_pot2["tf"].unique().tolist())),
            "winrate_net_2t": round(float((df_pot2["net_2t_r"] > 0.0).mean()), 6),
            "mean_net_r_2t": round(float(df_pot2["net_2t_r"].mean()), 6),
            "y_garbage_rate": round(float(df_pot2["y_garbage"].mean()), 6),
            "y_fattail_barrier_rate": round(float(df_pot2["y_fattail_barrier"].mean()), 6),
            "y_fattail_realized_net_rate": round(float(df_pot2["y_fattail_realized"].mean()), 6),
            "isolation_reason": "High-WR (+0.65R DS4 short profit-lock) heterogeneous payoff profile; deferred to Pot-2 per Cloud L3 verdict.",
        }
    ]
    pd.DataFrame(pot2_rows).to_csv(WO2_ROOT / "tables" / "pot2_deferred_registry.csv", index=False)
    del df_pot2

    # 2. Extract Pot-1_Core5 (5 seats), HighPurity_Benchmark (2 seats), and 1:1 Capped Run48 Near-Miss (5,924)
    df_core5 = tr_all[tr_all["strategy_tag"].isin(POT1_CORE5_TAGS)].copy().reset_index(drop=True)
    df_bench = tr_all[tr_all["strategy_tag"].isin(POT1_BENCHMARK_TAGS)].copy().reset_index(drop=True)

    r48_pass = df_core5[df_core5["strategy_tag"] == "Run48_D3_All"]
    pass_quota: Dict[Tuple[str, str, int], int] = {}
    for k, cnt in r48_pass.groupby(["symbol", "tf", "year"]).size().items():
        pass_quota[(str(k[0]), str(k[1]), int(k[2]))] = int(cnt)

    nm_sorted = nm_raw_all.copy()
    nm_sorted["abs_margin"] = nm_sorted["gate_margin"].abs()
    nm_sorted = nm_sorted.sort_values(
        ["symbol", "tf", "year", "abs_margin", "entry_close_ts", "contract_id", "side"],
        kind="mergesort",
    ).reset_index(drop=True)
    keep_nm = np.zeros(len(nm_sorted), dtype=bool)
    used_q: Dict[Tuple[str, str, int], int] = {}
    for pos, r in enumerate(nm_sorted.itertuples(index=False)):
        qk = (str(r.symbol), str(r.tf), int(r.year))
        lim = pass_quota.get(qk, 0)
        cur = used_q.get(qk, 0)
        if cur < lim:
            keep_nm[pos] = True
            used_q[qk] = cur + 1
    df_nm_cap = nm_sorted[keep_nm].drop(columns=["abs_margin"]).copy().reset_index(drop=True)
    assert len(df_nm_cap) == 5924, f"EXPECTED_5924_CAPPED_NEARMISS_GOT_{len(df_nm_cap)}"
    del tr_all, nm_raw_all, nm_sorted
    gc.collect()

    print(
        f"[Task B] Filtered raw pools: Core5={len(df_core5):,} | NearMiss_1to1={len(df_nm_cap):,} | HighPurityBench={len(df_bench):,}",
        flush=True,
    )

    # 3. Enrich exact bar geometry (`exit_d_idx`, `p_entry_raw`, `p_stop_init`, `risk_points`) & full X-0 exit for NearMiss
    cal = Pre20TradingCalendar()

    def _init_geom_cols(n: int) -> Dict[str, Any]:
        return {
            "tick_size": np.zeros(n, dtype=np.float64),
            "risk_points": np.zeros(n, dtype=np.float64),
            "p_entry_raw": np.zeros(n, dtype=np.float64),
            "p_stop_init": np.zeros(n, dtype=np.float64),
            "entry_trading_date": [""] * n,
            "exit_trading_date": [""] * n,
            "exit_d_idx": np.full(n, -1, dtype=np.int64),
        }

    g_core5 = _init_geom_cols(len(df_core5))
    g_bench = _init_geom_cols(len(df_bench))

    n_nm = len(df_nm_cap)
    nm_full: Dict[str, Any] = {
        "strategy_family": ["SHADOW_NEARMISS"] * n_nm,
        "strategy_tag": ["Run48_D3_All"] * n_nm,
        "in_35k_subpool": np.zeros(n_nm, dtype=np.int64),
        "exit_idx": np.full(n_nm, -1, dtype=np.int64),
        "exit_close_ts": np.full(n_nm, -1, dtype=np.int64),
        "entry_d_idx": np.full(n_nm, -1, dtype=np.int64),
        "exit_d_idx": np.full(n_nm, -1, dtype=np.int64),
        "entry_trading_date": [""] * n_nm,
        "exit_trading_date": [""] * n_nm,
        "tick_size": np.zeros(n_nm, dtype=np.float64),
        "risk_points": np.zeros(n_nm, dtype=np.float64),
        "p_entry_raw": np.zeros(n_nm, dtype=np.float64),
        "p_stop_init": np.zeros(n_nm, dtype=np.float64),
        "friction_r_2t": np.zeros(n_nm, dtype=np.float64),
        "stop_rmb": np.zeros(n_nm, dtype=np.float64),
        "gross_r": np.zeros(n_nm, dtype=np.float64),
        "net_2t_r_recomp": np.zeros(n_nm, dtype=np.float64),
        "net_r_cap3": np.zeros(n_nm, dtype=np.float64),
        "mfe_alive_48": np.zeros(n_nm, dtype=np.float64),
        "y_garbage_recomp": np.zeros(n_nm, dtype=np.int64),
        "y_fattail_barrier_recomp": np.zeros(n_nm, dtype=np.int64),
        "y_fattail_realized": np.zeros(n_nm, dtype=np.int64),
        "is_right_censored_48": np.zeros(n_nm, dtype=np.int64),
        "bars_held": np.zeros(n_nm, dtype=np.int64),
        "is_counter_ma120_240": np.zeros(n_nm, dtype=np.int64),
        "is_pro_ma20_35": np.zeros(n_nm, dtype=np.int64),
        "exit_reason": [""] * n_nm,
    }

    # Index row indices per (symbol, contract_id)
    c5_by_sc: Dict[Tuple[str, str], List[int]] = {}
    for idx, r in enumerate(df_core5.itertuples(index=False)):
        c5_by_sc.setdefault((str(r.symbol), str(r.contract_id)), []).append(idx)

    bn_by_sc: Dict[Tuple[str, str], List[int]] = {}
    for idx, r in enumerate(df_bench.itertuples(index=False)):
        bn_by_sc.setdefault((str(r.symbol), str(r.contract_id)), []).append(idx)

    nm_by_sc: Dict[Tuple[str, str], List[int]] = {}
    for idx, r in enumerate(df_nm_cap.itertuples(index=False)):
        nm_by_sc.setdefault((str(r.symbol), str(r.contract_id)), []).append(idx)

    print("[Task B] Resolving contract bar geometry & replaying X-0 exits on 5,924 near-misses...", flush=True)
    for sym in sorted(sym_specs.keys()):
        spec = sym_specs[sym]
        tk = float(spec["tick_size"])
        c_unit = float(spec["contract_unit"])
        in35 = int(spec["in_35k_subpool"])
        sym_dir = sym.replace(".", "_")

        cq_fp = ARCHIVE_ROOT / "manifests" / "cont_quotes" / f"{sym_dir}.json"
        fc_dir = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / sym_dir
        cq = json.loads(cq_fp.read_text(encoding="utf-8"))
        dom_dates_by_cid: Dict[str, List[str]] = {}
        for row in cq:
            ds = str(row["date"])[:10]
            if "2016-01-01" <= ds <= "2019-12-31":
                cid = next((str(v) for k, v in row.items() if k != "date"), "")
                if cid:
                    dom_dates_by_cid.setdefault(cid, []).append(ds)

        needed_cids = {
            cid
            for cid in dom_dates_by_cid
            if ((sym, cid) in c5_by_sc) or ((sym, cid) in bn_by_sc) or ((sym, cid) in nm_by_sc)
        }
        for cid in sorted(needed_cids):
            dlist = dom_dates_by_cid[cid]
            cdir = resolve_pre20_contract_dir(fc_dir, cid, min(dlist))
            if cdir is None:
                raise RuntimeError(f"CONTRACT_DIR_NOT_FOUND:{sym}:{cid}")
            bars_by_tf, _, mx_cts = load_contract_pre20_bars_by_tf(
                sym, cid, cdir, set(dlist), max(dlist), cal
            )
            if mx_cts >= PRE20_CUTOFF_TS:
                raise RuntimeError(f"PRE20_CUTOFF_BREACH:{sym}:{cid}:{mx_cts}")

            # Populate Core5 & Benchmark exact bar geometry
            for sub_df, g_dict, idx_list in (
                (df_core5, g_core5, c5_by_sc.get((sym, cid), [])),
                (df_bench, g_bench, bn_by_sc.get((sym, cid), [])),
            ):
                for r_i in idx_list:
                    tf = str(sub_df.at[r_i, "tf"])
                    e_idx = int(sub_df.at[r_i, "entry_idx"])
                    x_idx = int(sub_df.at[r_i, "exit_idx"])
                    e_cts = int(sub_df.at[r_i, "entry_close_ts"])
                    x_cts = int(sub_df.at[r_i, "exit_close_ts"])
                    sd_i = int(sub_df.at[r_i, "side"])
                    rtk = float(sub_df.at[r_i, "risk_ticks_audit"])

                    bs = bars_by_tf[tf]
                    if int(bs[e_idx]["close_ts"]) != e_cts or int(bs[x_idx]["close_ts"]) != x_cts:
                        raise RuntimeError(f"BAR_ALIGNMENT_MISMATCH:{sym}:{cid}:{tf}:{e_idx}/{x_idx}")
                    if int(bs[e_idx]["d_idx"]) != int(sub_df.at[r_i, "entry_d_idx"]):
                        raise RuntimeError(f"ENTRY_D_IDX_MISMATCH:{sym}:{cid}:{tf}:{e_idx}")

                    p_ent = float(bs[e_idx]["close"])
                    rk_pts = rtk * tk
                    p_sl = p_ent - float(sd_i) * rk_pts

                    g_dict["tick_size"][r_i] = tk
                    g_dict["risk_points"][r_i] = rk_pts
                    g_dict["p_entry_raw"][r_i] = p_ent
                    g_dict["p_stop_init"][r_i] = p_sl
                    g_dict["entry_trading_date"][r_i] = str(bs[e_idx]["trading_date"])
                    g_dict["exit_trading_date"][r_i] = str(bs[x_idx]["trading_date"])
                    g_dict["exit_d_idx"][r_i] = int(bs[x_idx]["d_idx"])

            # Populate Near-Miss full X-0 exit + H=48 barrier verification
            nm_idxs = nm_by_sc.get((sym, cid), [])
            if nm_idxs:
                prep_cache: Dict[str, Tuple[Dict[str, Any], Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray], Dict[str, np.ndarray]]] = {}
                for r_i in nm_idxs:
                    tf = str(df_nm_cap.at[r_i, "tf"])
                    e_idx = int(df_nm_cap.at[r_i, "entry_idx"])
                    e_cts = int(df_nm_cap.at[r_i, "entry_close_ts"])
                    sd_i = int(df_nm_cap.at[r_i, "side"])
                    rtk = float(df_nm_cap.at[r_i, "risk_ticks_audit"])

                    bs = bars_by_tf[tf]
                    t_end = len(bs) - 1
                    if int(bs[e_idx]["close_ts"]) != e_cts:
                        raise RuntimeError(f"NM_BAR_ALIGNMENT_MISMATCH:{sym}:{cid}:{tf}:{e_idx}")

                    if tf not in prep_cache:
                        pr = core.prepare_series(bs, include_long_mas=False)
                        o_a = np.array([float(b["open"]) for b in bs], dtype=np.float64)
                        h_a = np.array([float(b["high"]) for b in bs], dtype=np.float64)
                        l_a = np.array([float(b["low"]) for b in bs], dtype=np.float64)
                        c_a = np.array([float(b["close"]) for b in bs], dtype=np.float64)
                        maf = precompute_ma_context_flags(bs)
                        prep_cache[tf] = (pr, (o_a, h_a, l_a, c_a), maf)

                    pr, (o_a, h_a, l_a, _c_a), maf = prep_cache[tf]
                    p_ent = float(bs[e_idx]["close"])
                    rk_pts = rtk * tk
                    p_sl = p_ent - float(sd_i) * rk_pts

                    mfe_48, yg, yfb, is_rc48 = eval_pure_barrier_h48(
                        o_a, h_a, l_a, e_idx, t_end, sd_i, p_ent, p_sl, rk_pts, horizon=48
                    )
                    x_res = simulate_shadow_exit_s23(
                        "X-0", e_idx, t_end, sd_i, p_ent, p_sl, rk_pts, tk, pr
                    )
                    x_idx = min(max(e_idx + 1, int(x_res["exit_idx"])), t_end)
                    net_r = float(x_res["net_2t_r"])
                    is_cnt, is_pro = eval_entry_ma_alignment(maf, e_idx, sd_i)

                    # Reconcile against WO-1 cached values
                    if yg != int(df_nm_cap.at[r_i, "y_garbage"]) or yfb != int(df_nm_cap.at[r_i, "y_fattail_barrier"]):
                        raise RuntimeError(f"NM_LABEL_RECONCILE_MISMATCH:{sym}:{cid}:{tf}:{e_idx}")
                    if abs(net_r - float(df_nm_cap.at[r_i, "net_2t_r"])) > 1e-9:
                        raise RuntimeError(f"NM_NET_R_RECONCILE_MISMATCH:{sym}:{cid}:{tf}:{e_idx}")

                    nm_full["in_35k_subpool"][r_i] = in35
                    nm_full["exit_idx"][r_i] = x_idx
                    nm_full["exit_close_ts"][r_i] = int(bs[x_idx]["close_ts"])
                    nm_full["entry_d_idx"][r_i] = int(bs[e_idx]["d_idx"])
                    nm_full["exit_d_idx"][r_i] = int(bs[x_idx]["d_idx"])
                    nm_full["entry_trading_date"][r_i] = str(bs[e_idx]["trading_date"])
                    nm_full["exit_trading_date"][r_i] = str(bs[x_idx]["trading_date"])
                    nm_full["tick_size"][r_i] = tk
                    nm_full["risk_points"][r_i] = rk_pts
                    nm_full["p_entry_raw"][r_i] = p_ent
                    nm_full["p_stop_init"][r_i] = p_sl
                    nm_full["friction_r_2t"][r_i] = (2.0 * tk) / rk_pts
                    nm_full["stop_rmb"][r_i] = rk_pts * c_unit
                    nm_full["gross_r"][r_i] = float(x_res["gross_r"])
                    nm_full["net_2t_r_recomp"][r_i] = net_r
                    nm_full["net_r_cap3"][r_i] = min(max(net_r, -1.5), 3.0)
                    nm_full["mfe_alive_48"][r_i] = mfe_48
                    nm_full["y_garbage_recomp"][r_i] = yg
                    nm_full["y_fattail_barrier_recomp"][r_i] = yfb
                    nm_full["y_fattail_realized"][r_i] = 1 if net_r >= 3.0 else 0
                    nm_full["is_right_censored_48"][r_i] = is_rc48
                    nm_full["bars_held"][r_i] = x_idx - e_idx
                    nm_full["is_counter_ma120_240"][r_i] = is_cnt
                    nm_full["is_pro_ma20_35"][r_i] = is_pro
                    nm_full["exit_reason"][r_i] = str(x_res["exit_reason"])

        gc.collect()

    # Attach enriched columns onto Core5, Benchmark, and NearMiss DataFrames
    for sub_df, g_dict, pool_name in (
        (df_core5, g_core5, "POT1_CORE5_EVAL_PASS_ONLY"),
        (df_bench, g_bench, "POT1_HIGH_PURITY_BENCHMARK"),
    ):
        for k, v in g_dict.items():
            sub_df[k] = v
        assert int(np.min(sub_df["exit_d_idx"])) >= 0
        sub_df["is_near_miss"] = np.int8(0)
        sub_df["in_s1_eval_pass_only"] = np.int8(1 if pool_name == "POT1_CORE5_EVAL_PASS_ONLY" else 0)
        sub_df["in_s1_train_nearmiss"] = np.int8(0)
        sub_df["in_high_purity_benchmark"] = np.int8(1 if pool_name == "POT1_HIGH_PURITY_BENCHMARK" else 0)
        sub_df["failed_gate_name"] = ""
        sub_df["gate_margin"] = np.nan
        sub_df["pool_id"] = pool_name

    df_nm = pd.DataFrame({
        "strategy_family": nm_full["strategy_family"],
        "strategy_tag": nm_full["strategy_tag"],
        "symbol": df_nm_cap["symbol"],
        "sector_id": df_nm_cap["sector_id"],
        "in_35k_subpool": nm_full["in_35k_subpool"],
        "contract_id": df_nm_cap["contract_id"],
        "tf": df_nm_cap["tf"],
        "year": df_nm_cap["year"],
        "side": df_nm_cap["side"],
        "entry_idx": df_nm_cap["entry_idx"],
        "exit_idx": nm_full["exit_idx"],
        "entry_close_ts": df_nm_cap["entry_close_ts"],
        "exit_close_ts": nm_full["exit_close_ts"],
        "entry_d_idx": nm_full["entry_d_idx"],
        "exit_d_idx": nm_full["exit_d_idx"],
        "entry_trading_date": nm_full["entry_trading_date"],
        "exit_trading_date": nm_full["exit_trading_date"],
        "tick_size": nm_full["tick_size"],
        "risk_points": nm_full["risk_points"],
        "p_entry_raw": nm_full["p_entry_raw"],
        "p_stop_init": nm_full["p_stop_init"],
        "risk_ticks_audit": df_nm_cap["risk_ticks_audit"],
        "friction_r_2t": nm_full["friction_r_2t"],
        "stop_rmb": nm_full["stop_rmb"],
        "gross_r": nm_full["gross_r"],
        "net_2t_r": nm_full["net_2t_r_recomp"],
        "net_r_cap3": nm_full["net_r_cap3"],
        "mfe_alive_48": nm_full["mfe_alive_48"],
        "y_garbage": nm_full["y_garbage_recomp"],
        "y_fattail_barrier": nm_full["y_fattail_barrier_recomp"],
        "y_fattail_realized": nm_full["y_fattail_realized"],
        "is_right_censored_48": nm_full["is_right_censored_48"],
        "bars_held": nm_full["bars_held"],
        "is_counter_ma120_240": nm_full["is_counter_ma120_240"],
        "is_pro_ma20_35": nm_full["is_pro_ma20_35"],
        "exit_reason": nm_full["exit_reason"],
        "is_near_miss": np.int8(1),
        "in_s1_eval_pass_only": np.int8(0),
        "in_s1_train_nearmiss": np.int8(1),
        "in_high_purity_benchmark": np.int8(0),
        "failed_gate_name": df_nm_cap["failed_gate_name"].astype(str),
        "gate_margin": df_nm_cap["gate_margin"].astype(np.float64),
        "pool_id": "POT1_D3_NEARMISS_TRAIN_ONLY",
    })
    assert int(np.min(df_nm["exit_d_idx"])) >= 0
    assert int(np.max(df_nm["exit_close_ts"])) < PRE20_CUTOFF_TS

    # Deterministic canonical sort before assigning sample_hash_id
    sort_cols = ["symbol", "tf", "entry_close_ts", "contract_id", "side", "strategy_tag", "exit_close_ts"]
    df_core5 = df_core5.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)
    df_nm = df_nm.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)
    df_bench = df_bench.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)

    df_core5["sample_hash_id"] = assign_deterministic_sample_hash_ids(df_core5)
    df_nm["sample_hash_id"] = assign_deterministic_sample_hash_ids(df_nm)
    df_bench["sample_hash_id"] = assign_deterministic_sample_hash_ids(df_bench)

    all_hids = (
        df_core5["sample_hash_id"].tolist()
        + df_nm["sample_hash_id"].tolist()
        + df_bench["sample_hash_id"].tolist()
    )
    assert len(set(all_hids)) == len(all_hids), "GLOBAL_SAMPLE_HASH_ID_COLLISION"

    # 4. Section 3.2: Same-track `is_non_overlapping_primary` & `burst_seq_rank`
    for sub_df in (df_core5, df_nm, df_bench):
        isp, brk = assign_non_overlapping_primary_mask(sub_df)
        sub_df["is_non_overlapping_primary"] = isp
        sub_df["burst_seq_rank"] = brk

    # 5. Section 3.1: W_max = 10d Anti-Percolation Wave Clustering + Monotonicity Audit
    cids_c5, anc_c5, n_cl_c5_all = assign_anchored_wave_clusters_w10(
        df_core5["sector_id"].tolist(),
        df_core5["side"].to_numpy(dtype=np.int64),
        df_core5["entry_close_ts"].to_numpy(dtype=np.int64),
        df_core5["exit_close_ts"].to_numpy(dtype=np.int64),
        df_core5["entry_d_idx"].to_numpy(dtype=np.int64),
        df_core5["symbol"].tolist(),
        df_core5["tf"].tolist(),
        df_core5["strategy_tag"].tolist(),
        df_core5["sample_hash_id"].tolist(),
    )
    df_core5["wave_cluster_id"] = cids_c5
    df_core5["wave_anchor_d_idx"] = anc_c5

    # Primary-only W10 cluster IDs inside Core5 (-1 for non-primary rows)
    df_c5_prim = df_core5[df_core5["is_non_overlapping_primary"] == 1]
    cids_c5_p, _, n_cl_c5_prim = assign_anchored_wave_clusters_w10(
        df_c5_prim["sector_id"].tolist(),
        df_c5_prim["side"].to_numpy(dtype=np.int64),
        df_c5_prim["entry_close_ts"].to_numpy(dtype=np.int64),
        df_c5_prim["exit_close_ts"].to_numpy(dtype=np.int64),
        df_c5_prim["entry_d_idx"].to_numpy(dtype=np.int64),
        df_c5_prim["symbol"].tolist(),
        df_c5_prim["tf"].tolist(),
        df_c5_prim["strategy_tag"].tolist(),
        df_c5_prim["sample_hash_id"].tolist(),
    )
    w_prim_col = np.full(len(df_core5), -1, dtype=np.int64)
    w_prim_col[df_core5["is_non_overlapping_primary"].to_numpy() == 1] = cids_c5_p
    df_core5["wave_cluster_id_primary"] = w_prim_col

    # NearMiss internal W10 cluster IDs + Joint (Core5 + NearMiss) W10 cluster IDs
    cids_nm, anc_nm, n_cl_nm_all = assign_anchored_wave_clusters_w10(
        df_nm["sector_id"].tolist(),
        df_nm["side"].to_numpy(dtype=np.int64),
        df_nm["entry_close_ts"].to_numpy(dtype=np.int64),
        df_nm["exit_close_ts"].to_numpy(dtype=np.int64),
        df_nm["entry_d_idx"].to_numpy(dtype=np.int64),
        df_nm["symbol"].tolist(),
        df_nm["tf"].tolist(),
        df_nm["strategy_tag"].tolist(),
        df_nm["sample_hash_id"].tolist(),
    )
    df_nm["wave_cluster_id"] = cids_nm
    df_nm["wave_anchor_d_idx"] = anc_nm
    df_nm["wave_cluster_id_primary"] = np.full(len(df_nm), -1, dtype=np.int64)
    df_nm_p = df_nm[df_nm["is_non_overlapping_primary"] == 1]
    if len(df_nm_p) > 0:
        c_nmp, _, _ = assign_anchored_wave_clusters_w10(
            df_nm_p["sector_id"].tolist(),
            df_nm_p["side"].to_numpy(dtype=np.int64),
            df_nm_p["entry_close_ts"].to_numpy(dtype=np.int64),
            df_nm_p["exit_close_ts"].to_numpy(dtype=np.int64),
            df_nm_p["entry_d_idx"].to_numpy(dtype=np.int64),
            df_nm_p["symbol"].tolist(),
            df_nm_p["tf"].tolist(),
            df_nm_p["strategy_tag"].tolist(),
            df_nm_p["sample_hash_id"].tolist(),
        )
        df_nm.loc[df_nm["is_non_overlapping_primary"] == 1, "wave_cluster_id_primary"] = c_nmp

    # Benchmark W10 clusters
    cids_bn, anc_bn, n_cl_bn = assign_anchored_wave_clusters_w10(
        df_bench["sector_id"].tolist(),
        df_bench["side"].to_numpy(dtype=np.int64),
        df_bench["entry_close_ts"].to_numpy(dtype=np.int64),
        df_bench["exit_close_ts"].to_numpy(dtype=np.int64),
        df_bench["entry_d_idx"].to_numpy(dtype=np.int64),
        df_bench["symbol"].tolist(),
        df_bench["tf"].tolist(),
        df_bench["strategy_tag"].tolist(),
        df_bench["sample_hash_id"].tolist(),
    )
    df_bench["wave_cluster_id"] = cids_bn
    df_bench["wave_anchor_d_idx"] = anc_bn
    df_bench["wave_cluster_id_primary"] = cids_bn

    # Joint Core5 + NearMiss W10 clusters (for training weights & joint CV4 purge lock)
    df_joint = pd.concat([df_core5, df_nm], ignore_index=True)
    cids_j, anc_j, n_cl_joint_all = assign_anchored_wave_clusters_w10(
        df_joint["sector_id"].tolist(),
        df_joint["side"].to_numpy(dtype=np.int64),
        df_joint["entry_close_ts"].to_numpy(dtype=np.int64),
        df_joint["exit_close_ts"].to_numpy(dtype=np.int64),
        df_joint["entry_d_idx"].to_numpy(dtype=np.int64),
        df_joint["symbol"].tolist(),
        df_joint["tf"].tolist(),
        df_joint["strategy_tag"].tolist(),
        df_joint["sample_hash_id"].tolist(),
    )
    df_joint["wave_cluster_id_with_nm"] = cids_j
    df_joint["wave_anchor_d_idx_with_nm"] = anc_j

    df_joint_p = df_joint[df_joint["is_non_overlapping_primary"] == 1]
    cids_jp, _, n_cl_joint_prim = assign_anchored_wave_clusters_w10(
        df_joint_p["sector_id"].tolist(),
        df_joint_p["side"].to_numpy(dtype=np.int64),
        df_joint_p["entry_close_ts"].to_numpy(dtype=np.int64),
        df_joint_p["exit_close_ts"].to_numpy(dtype=np.int64),
        df_joint_p["entry_d_idx"].to_numpy(dtype=np.int64),
        df_joint_p["symbol"].tolist(),
        df_joint_p["tf"].tolist(),
        df_joint_p["strategy_tag"].tolist(),
        df_joint_p["sample_hash_id"].tolist(),
    )
    jp_col = np.full(len(df_joint), -1, dtype=np.int64)
    jp_col[df_joint["is_non_overlapping_primary"].to_numpy() == 1] = cids_jp
    df_joint["wave_cluster_id_primary_with_nm"] = jp_col

    # 6. Section 3.2.3: Compute Three Unlabeled Candidate Weight Columns
    w1_p, w2_p, w3_p = compute_unlabeled_candidate_weights(
        df_joint, primary_only=True, core5_only_flag=False, cluster_col="wave_cluster_id_primary_with_nm"
    )
    _, w2_c5_p, _ = compute_unlabeled_candidate_weights(
        df_joint, primary_only=True, core5_only_flag=True, cluster_col="wave_cluster_id_primary"
    )
    w1_a, w2_a, w3_a = compute_unlabeled_candidate_weights(
        df_joint, primary_only=False, core5_only_flag=False, cluster_col="wave_cluster_id_with_nm"
    )

    df_joint["w_cand1_cluster_inv"] = w1_p
    df_joint["w_cand2_tag_equal_cluster_inv"] = w2_p
    df_joint["w_cand2_core5_only_primary"] = w2_c5_p
    df_joint["w_cand3_sqrt_dampened"] = w3_p
    df_joint["w_cand1_cluster_inv_all"] = w1_a
    df_joint["w_cand2_tag_equal_cluster_inv_all"] = w2_a
    df_joint["w_cand3_sqrt_dampened_all"] = w3_a

    n_c5 = len(df_core5)
    df_core5 = df_joint.iloc[:n_c5].copy().reset_index(drop=True)
    df_nm = df_joint.iloc[n_c5:].copy().reset_index(drop=True)
    assert int((df_core5["is_near_miss"] == 0).sum()) == len(df_core5)
    assert int((df_nm["is_near_miss"] == 1).sum()) == len(df_nm)

    # Benchmark placeholder weight columns (uniform 1.0 on primary for schema parity)
    df_bench["wave_cluster_id_with_nm"] = df_bench["wave_cluster_id"]
    df_bench["wave_anchor_d_idx_with_nm"] = df_bench["wave_anchor_d_idx"]
    df_bench["wave_cluster_id_primary_with_nm"] = df_bench["wave_cluster_id_primary"]
    for wc in (
        "w_cand1_cluster_inv",
        "w_cand2_tag_equal_cluster_inv",
        "w_cand2_core5_only_primary",
        "w_cand3_sqrt_dampened",
        "w_cand1_cluster_inv_all",
        "w_cand2_tag_equal_cluster_inv_all",
        "w_cand3_sqrt_dampened_all",
    ):
        df_bench[wc] = 1.0

    # 7. Section 4.5: Assign Pre-Frozen Dual Validation Split Masks
    df_core5, df_nm, split_summary = assign_dual_validation_splits(df_core5, df_nm, cal)
    df_bench["wave_anchor_year"] = df_bench["year"].astype(np.int32)
    for yr in (2017, 2018, 2019):
        df_bench[f"wf_{yr}_role"] = np.where(df_bench["year"] == yr, "BENCHMARK_EVAL", "BENCHMARK_OTHER_YEAR")
    for yr in (2016, 2017, 2018, 2019):
        df_bench[f"cv4_{yr}_role"] = np.where(df_bench["year"] == yr, "BENCHMARK_EVAL", "BENCHMARK_OTHER_YEAR")

    # 8. Section 3.1.4 & Gate 4 Anti-Percolation Monotonicity Assertions
    per_tag_neff_all: Dict[str, int] = {}
    per_tag_neff_prim: Dict[str, int] = {}
    for tg in POT1_CORE5_TAGS:
        st_a = df_core5[df_core5["strategy_tag"] == tg]
        st_p = st_a[st_a["is_non_overlapping_primary"] == 1]
        per_tag_neff_all[tg] = compute_neff_w10(st_a)
        per_tag_neff_prim[tg] = compute_neff_w10(st_p)

    max_single_tag_neff_all = max(per_tag_neff_all.values())
    max_single_tag_neff_prim = max(per_tag_neff_prim.values())
    assert n_cl_c5_all > max_single_tag_neff_all, (
        f"ANTI_PERCOLATION_MONOTONICITY_BREACH_ALL:{n_cl_c5_all}<={max_single_tag_neff_all}"
    )
    assert n_cl_c5_prim > max_single_tag_neff_prim, (
        f"ANTI_PERCOLATION_MONOTONICITY_BREACH_PRIM:{n_cl_c5_prim}<={max_single_tag_neff_prim}"
    )

    neff_ge8_all = compute_neff_w10(df_core5[df_core5["risk_ticks_audit"] >= 8.0])
    neff_ge8_prim = compute_neff_w10(
        df_core5[(df_core5["is_non_overlapping_primary"] == 1) & (df_core5["risk_ticks_audit"] >= 8.0)]
    )

    # 9. Build `tables/s1_despam_and_tf_support.csv` & `tables/s1_5m_wta_onset_symbol_breakdown.csv`
    despam_rows: List[Dict[str, Any]] = []
    for tg in POT1_CORE5_TAGS:
        sub_tg = df_core5[df_core5["strategy_tag"] == tg]
        for tf_i in TARGET_TFS_5:
            despam_rows.append(_summarize_slice_despam("Pot-1_Core5_Seat", tg, tf_i, sub_tg[sub_tg["tf"] == tf_i]))
        despam_rows.append(_summarize_slice_despam("Pot-1_Core5_Seat", tg, "ALL_5_60M", sub_tg))

    for tf_i in TARGET_TFS_5:
        despam_rows.append(
            _summarize_slice_despam("Pot-1_Core5_Union", "POT1_CORE5_UNION_PASS_ONLY", tf_i, df_core5[df_core5["tf"] == tf_i])
        )
    despam_rows.append(_summarize_slice_despam("Pot-1_Core5_Union", "POT1_CORE5_UNION_PASS_ONLY", "ALL_5_60M", df_core5))

    for tf_i in TARGET_TFS_5:
        despam_rows.append(
            _summarize_slice_despam("Pot-1_NearMiss_TrainOnly", "Run48_D3_All_NearMiss_1to1", tf_i, df_nm[df_nm["tf"] == tf_i])
        )
    despam_rows.append(
        _summarize_slice_despam("Pot-1_NearMiss_TrainOnly", "Run48_D3_All_NearMiss_1to1", "ALL_5_60M", df_nm)
    )

    for tg in POT1_BENCHMARK_TAGS:
        sub_b = df_bench[df_bench["strategy_tag"] == tg]
        for tf_i in TARGET_TFS_5:
            despam_rows.append(_summarize_slice_despam("Pot-1_HighPurity_Benchmark", tg, tf_i, sub_b[sub_b["tf"] == tf_i]))
        despam_rows.append(_summarize_slice_despam("Pot-1_HighPurity_Benchmark", tg, "ALL_5_60M", sub_b))
    despam_rows.append(
        _summarize_slice_despam("Pot-1_HighPurity_Benchmark", "HIGH_PURITY_BENCHMARK_UNION", "ALL_5_60M", df_bench)
    )

    pd.DataFrame(despam_rows).to_csv(WO2_ROOT / "tables" / "s1_despam_and_tf_support.csv", index=False)

    # Detailed 5m support breakdown for WTA-Onset_ZC3T_Slope
    wta_5m = df_core5[(df_core5["strategy_tag"] == "WTA-Onset_ZC3T_Slope") & (df_core5["tf"] == "5m")]
    wta_10m = df_core5[(df_core5["strategy_tag"] == "WTA-Onset_ZC3T_Slope") & (df_core5["tf"] == "10m")]
    core5_10m = df_core5[df_core5["tf"] == "10m"]

    sym_5m_rows: List[Dict[str, Any]] = []
    for sym in sorted(sym_specs.keys()):
        sp = sym_specs[sym]
        ss = wta_5m[wta_5m["symbol"] == sym]
        ss_p = ss[ss["is_non_overlapping_primary"] == 1]
        na = int(len(ss))
        np_c = int(len(ss_p))
        sym_5m_rows.append({
            "row_type": "SYMBOL_5M",
            "symbol": sym,
            "sector_id": sp["sector_id"],
            "in_35k_subpool": sp["in_35k_subpool"],
            "n_raw_all": na,
            "n_primary_non_overlap": np_c,
            "primary_keep_ratio": round(float(np_c) / float(na), 6) if na > 0 else 0.0,
            "n_eff_w10_primary": compute_neff_w10(ss_p) if np_c > 0 else 0,
            "winrate_net_2t_primary": round(float((ss_p["net_2t_r"] > 0.0).mean()), 6) if np_c > 0 else "",
            "mean_net_r_2t_primary": round(float(ss_p["net_2t_r"].mean()), 6) if np_c > 0 else "",
            "y_garbage_rate_primary": round(float(ss_p["y_garbage"].mean()), 6) if np_c > 0 else "",
            "y_fattail_barrier_rate_primary": round(float(ss_p["y_fattail_barrier"].mean()), 6) if np_c > 0 else "",
            "y_fattail_realized_net_rate_primary": round(float(ss_p["y_fattail_realized"].mean()), 6) if np_c > 0 else "",
            "median_risk_ticks_primary": round(float(ss_p["risk_ticks_audit"].median()), 3) if np_c > 0 else "",
            "median_friction_r_2t_primary": round(float(ss_p["friction_r_2t"].median()), 6) if np_c > 0 else "",
            "p90_friction_r_2t_primary": round(float(ss_p["friction_r_2t"].quantile(0.90)), 6) if np_c > 0 else "",
        })

    for rtype, lbl, sub_ref in (
        ("SUMMARY_5M_ALL25", "WTA-Onset_5m_ALL25", wta_5m),
        ("SUMMARY_5M_35K17", "WTA-Onset_5m_35K17", wta_5m[wta_5m["in_35k_subpool"] == 1]),
        ("REF_10M_WTA_ALL25", "WTA-Onset_10m_ALL25", wta_10m),
        ("REF_10M_CORE5_ALL25", "Pot1_Core5_10m_ALL25", core5_10m),
    ):
        sp_r = sub_ref[sub_ref["is_non_overlapping_primary"] == 1]
        na = int(len(sub_ref))
        np_c = int(len(sp_r))
        sym_5m_rows.append({
            "row_type": rtype,
            "symbol": lbl,
            "sector_id": "ALL",
            "in_35k_subpool": 1 if "35K" in rtype else -1,
            "n_raw_all": na,
            "n_primary_non_overlap": np_c,
            "primary_keep_ratio": round(float(np_c) / float(na), 6) if na > 0 else 0.0,
            "n_eff_w10_primary": compute_neff_w10(sp_r) if np_c > 0 else 0,
            "winrate_net_2t_primary": round(float((sp_r["net_2t_r"] > 0.0).mean()), 6) if np_c > 0 else "",
            "mean_net_r_2t_primary": round(float(sp_r["net_2t_r"].mean()), 6) if np_c > 0 else "",
            "y_garbage_rate_primary": round(float(sp_r["y_garbage"].mean()), 6) if np_c > 0 else "",
            "y_fattail_barrier_rate_primary": round(float(sp_r["y_fattail_barrier"].mean()), 6) if np_c > 0 else "",
            "y_fattail_realized_net_rate_primary": round(float(sp_r["y_fattail_realized"].mean()), 6) if np_c > 0 else "",
            "median_risk_ticks_primary": round(float(sp_r["risk_ticks_audit"].median()), 3) if np_c > 0 else "",
            "median_friction_r_2t_primary": round(float(sp_r["friction_r_2t"].median()), 6) if np_c > 0 else "",
            "p90_friction_r_2t_primary": round(float(sp_r["friction_r_2t"].quantile(0.90)), 6) if np_c > 0 else "",
        })

    pd.DataFrame(sym_5m_rows).to_csv(WO2_ROOT / "tables" / "s1_5m_wta_onset_symbol_breakdown.csv", index=False)

    # 10. Persist Physically Isolated Pool & META Parquet Tables
    # Put `sample_hash_id` as first column
    def _reorder_meta(d: pd.DataFrame) -> pd.DataFrame:
        cols = ["sample_hash_id"] + [c for c in d.columns if c != "sample_hash_id"]
        return d[cols]

    df_core5 = _reorder_meta(df_core5)
    df_nm = _reorder_meta(df_nm)
    df_bench = _reorder_meta(df_bench)

    p_core5 = WO2_ROOT / "pools" / "pot1_core5_eval_pass_only.parquet"
    p_nm = WO2_ROOT / "pools" / "pot1_d3_nearmiss_train_only.parquet"
    p_bench = WO2_ROOT / "pools" / "pot1_high_purity_benchmark.parquet"

    m_core5 = WO2_ROOT / "features" / "META_pot1_core5_eval_pass_only.parquet"
    m_nm = WO2_ROOT / "features" / "META_pot1_d3_nearmiss_train_only.parquet"
    m_bench = WO2_ROOT / "features" / "META_pot1_high_purity_benchmark.parquet"

    for dst, df_out in (
        (p_core5, df_core5),
        (p_nm, df_nm),
        (p_bench, df_bench),
        (m_core5, df_core5),
        (m_nm, df_nm),
        (m_bench, df_bench),
    ):
        df_out.to_parquet(dst, index=False, compression="zstd")

    # Weight distribution summary (zero label reads!)
    df_joint_final = pd.concat([df_core5, df_nm], ignore_index=True)
    weight_summary: Dict[str, Any] = {}
    for wcol, prim_flag in (
        ("w_cand1_cluster_inv", True),
        ("w_cand2_tag_equal_cluster_inv", True),
        ("w_cand2_core5_only_primary", True),
        ("w_cand3_sqrt_dampened", True),
        ("w_cand1_cluster_inv_all", False),
        ("w_cand2_tag_equal_cluster_inv_all", False),
        ("w_cand3_sqrt_dampened_all", False),
    ):
        act = df_joint_final[df_joint_final[wcol] > 0.0]
        tot_w = float(act[wcol].sum())
        tag_shares = {
            f"{tg}{'_NEARMISS' if nm_f == 1 else '_PASS'}": round(100.0 * float(grp[wcol].sum()) / max(1e-12, tot_w), 3)
            for (tg, nm_f), grp in act.groupby(["strategy_tag", "is_near_miss"])
        }
        weight_summary[wcol] = {
            "primary_only": prim_flag,
            "n_active": int(len(act)),
            "mean_active": round(float(act[wcol].mean()), 6),
            "min_active": round(float(act[wcol].min()), 6),
            "median_active": round(float(act[wcol].median()), 6),
            "p95_active": round(float(act[wcol].quantile(0.95)), 6),
            "max_active": round(float(act[wcol].max()), 6),
            "share_pct_by_tag": tag_shares,
        }

    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 * 1024.0)
    elapsed = round(time.perf_counter() - t0, 2)
    task_b_summary = {
        "work_order_id": "WO-2-S05-S1-20261225",
        "task": "Task_B_S1_Pool_and_Splits",
        "executed_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_sec": elapsed,
        "peak_rss_mb": round(rss_mb, 2),
        "strict_max_entry_close_ts": int(max(df_core5["entry_close_ts"].max(), df_nm["entry_close_ts"].max(), df_bench["entry_close_ts"].max())),
        "strict_max_exit_close_ts": int(max(df_core5["exit_close_ts"].max(), df_nm["exit_close_ts"].max(), df_bench["exit_close_ts"].max())),
        "all_strictly_pre20": True,
        "t5_symbols_rows": 0,
        "pool_counts": {
            "pot1_core5_eval_pass_only_raw": int(len(df_core5)),
            "pot1_core5_eval_pass_only_primary": int((df_core5["is_non_overlapping_primary"] == 1).sum()),
            "pot1_core5_is_near_miss_zero_pct": 100.0,
            "pot1_d3_nearmiss_train_only_raw": int(len(df_nm)),
            "pot1_d3_nearmiss_train_only_primary": int((df_nm["is_non_overlapping_primary"] == 1).sum()),
            "pot1_high_purity_benchmark_raw": int(len(df_bench)),
            "pot1_high_purity_benchmark_primary": int((df_bench["is_non_overlapping_primary"] == 1).sum()),
        },
        "anti_percolation_w10": {
            "w_max_trading_days": 10,
            "core5_neff_all": int(n_cl_c5_all),
            "core5_neff_primary": int(n_cl_c5_prim),
            "core5_neff_ge8_all": int(neff_ge8_all),
            "core5_neff_ge8_primary": int(neff_ge8_prim),
            "per_tag_neff_all": per_tag_neff_all,
            "per_tag_neff_primary": per_tag_neff_prim,
            "nearmiss_neff_all": int(n_cl_nm_all),
            "joint_core5_plus_nm_neff_all": int(n_cl_joint_all),
            "joint_core5_plus_nm_neff_primary": int(n_cl_joint_prim),
            "benchmark_neff_all": int(n_cl_bn),
            "monotonicity_core5_gt_max_single_tag_all": bool(n_cl_c5_all > max_single_tag_neff_all),
            "monotonicity_core5_gt_max_single_tag_primary": bool(n_cl_c5_prim > max_single_tag_neff_prim),
        },
        "candidate_weights_summary": weight_summary,
        "dual_validation_splits": split_summary,
    }
    (WO2_ROOT / "evidence" / "task_b_pool_summary.json").write_text(
        json.dumps(task_b_summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        f"[Task B] COMPLETE in {elapsed}s | Core5 raw={len(df_core5):,} prim={(df_core5['is_non_overlapping_primary']==1).sum():,} "
        f"(N_eff_all={n_cl_c5_all:,}, N_eff_prim={n_cl_c5_prim:,}) | NearMiss={len(df_nm):,} | Bench={len(df_bench):,} | rss={rss_mb:.1f}MB",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
