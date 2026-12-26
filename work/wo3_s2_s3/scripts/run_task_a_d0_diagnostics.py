#!/usr/bin/env python3
"""WO-3 Task A: Discriminative Diagnostic Experiments `D0-1`, `D0-2`, `D0-3` (`M_D0 = 3`).

Strictly implements `WO-3-S2-S3-20261225` Section 2 (consuming `M_D0 = 3` out of `M_S2_total = 15`):
- `D0-1` (`M = 1`, seed `2026122601`): Funnel concentration (`S1_EVAL_PASS_ONLY_PRIMARY`, `58,846` rows,
  `MODEL_149` with 10 `pair_*_state` -> 30 physical polarity binary indicators) vs paired random
  unconditional pool `P_rand` (`58,846` rows drawn from U25 dominant active contracts `<= dom_end_date`,
  `close_ts < 1577836800`, `obs_j >= 60`, excluding `±3` bars around passed signals, anti-right-censoring
  `t_rand <= t_end - 48` with Patch 6 audit disclosure, discrete tick-grid virtual stop
  `max(4*tick_size, round((risk_atr60_ratio * atr60_price_rand)/tick_size)*tick_size)`, `eval_pure_barrier_h48`,
  `W_max=10d` wave clusters + 4-fold `15d-Embargo` OOF `L2` `C=1.0` probe).
- `D0-2` (`M = 1`): Static score threshold cross-year drift (`Static_Train_InSample_Q35` and
  `Static_Train_InnerOOF_Q35`) vs inner 2-fold whole-cluster OOF warmed-up `W = 200` causal rolling
  quantile calibration (`Causal_Rolling_W200_Q35`) across `2017, 2018, 2019` `rolling_wf` (`L2`, `C=0.1`,
  all 197 features -> 217 physical-expanded base cols, `w_cand2_tag_equal_cluster_inv`, `p = 65%`).
- `D0-3` (`M = 1`): Nonlinear `2t` friction erosion across `friction_r_2t > 0.25` (`[4, 8) ticks`) vs
  `<= 0.25` (`>= 8 ticks`) and 4 fine tiers `[4,8), [8,12), [12,20), >=20 ticks` (gross vs net `2t`
  expectancy & filter delta).

Outputs:
- `work/wo3_s2_s3/tables/task_a_d0_diagnostics.csv`
- `work/wo3_s2_s3/evidence/task_a_d0_summary.json`
"""
from __future__ import annotations

import datetime as dt
import gc
import json
import os
import resource
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

for _k in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ[_k] = "1"

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = Path(__file__).resolve().parents[3]
U25_ROOT = REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_u25"
WO1_ROOT = REPO_ROOT / "work" / "wo1_s0pre_s0"
WO2_ROOT = REPO_ROOT / "work" / "wo2_s05_s1"
WO3_ROOT = REPO_ROOT / "work" / "wo3_s2_s3"
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"

for _p in (
    str(SCRIPTS_DIR),
    str(REPO_ROOT),
    str(REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"),
    str(WO1_ROOT / "scripts"),
    str(WO2_ROOT / "scripts"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import (  # noqa: E402
    FORBIDDEN_SYMBOLS_T5,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
)
from work.evo_d13_mt1_ext_v3_u25.src.u25_binding_and_loader import (  # noqa: E402
    load_u25_contract_stream,
)
from wo1_exec_engine import eval_pure_barrier_h48  # noqa: E402
from s1_feature_kernel import (  # noqa: E402
    ALL_197_FEATURE_COLS,
    MODEL_149_COLS,
    Pre20TradingCalendar,
)
from run_task_b_s1_pool import (  # noqa: E402
    assign_anchored_wave_clusters_w10,
    compute_neff_w10,
)
from wo3_s2_common import (  # noqa: E402
    InFoldLinearPreprocessor,
    apply_hash_tiebreaker,
    bh_fdr_adjust_with_total_m,
    calibrate_all_17_strata_cv4_purged,
    calibrate_all_17_strata_rolling_wf,
    compute_infold_cluster_inv_weights,
    expand_linear_feature_matrix,
    fit_binary_l2_logit,
    make_inner_whole_cluster_folds,
    predict_pos_prob,
    whole_cluster_bootstrap_two_sample_auc_diff,
    whole_cluster_paired_bootstrap_filter_delta,
)

D0_RANDOM_SEED = 2026122601
TARGET_TFS_5: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m")


def _peak_rss_mb() -> float:
    raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return round(raw / (1024.0 * 1024.0), 2)
    return round(raw / 1024.0, 2)


def _assign_cv4_purged_splits_for_pool(
    df_pool: pd.DataFrame,
    cal: Pre20TradingCalendar,
) -> Tuple[Dict[int, np.ndarray], Dict[str, Any]]:
    """Assign exact 4-fold `15d-Embargo` + whole-cluster `cv4_purged` roles (`2016..2019`)."""
    year_d_bounds: Dict[int, Tuple[int, int]] = {}
    for yr in (2016, 2017, 2018, 2019):
        yd = [idx for d, idx in cal.date_to_idx.items() if d.startswith(f"{yr}-")]
        year_d_bounds[yr] = (min(yd), max(yd))

    anchor_d = df_pool["wave_anchor_d_idx"].to_numpy(dtype=np.int64)
    anchor_yr = np.array([int(cal.dates[int(d)][:4]) for d in anchor_d], dtype=np.int32)
    e_d = df_pool["entry_d_idx"].to_numpy(dtype=np.int64)
    x_d = df_pool["exit_d_idx"].to_numpy(dtype=np.int64)
    cids = df_pool["wave_cluster_id"].to_numpy(dtype=np.int64)

    roles_by_yr: Dict[int, np.ndarray] = {}
    summary: Dict[str, Any] = {}
    test_hits = np.zeros(len(df_pool), dtype=np.int32)

    for yr in (2016, 2017, 2018, 2019):
        d_lo, d_hi = year_d_bounds[yr]
        forbid_lo, forbid_hi = d_lo - 15, d_hi + 15
        te_mask = (anchor_yr == yr)
        te_cids = set(cids[te_mask].tolist())

        in_emb = (e_d <= forbid_hi) & (x_d >= forbid_lo)
        sh_cl = np.isin(cids, list(te_cids))

        roles = np.full(len(df_pool), "TRAIN", dtype=object)
        roles[in_emb | sh_cl] = "PURGED_EMBARGO_15D"
        roles[te_mask] = "TEST"

        tr_cids = set(cids[roles == "TRAIN"].tolist())
        if not tr_cids.isdisjoint(te_cids):
            raise RuntimeError(f"PRAND_CV4_{yr}_CLUSTER_LEAKAGE")
        roles_by_yr[yr] = roles
        test_hits += (roles == "TEST").astype(np.int32)
        summary[f"Fold_CV4_{yr}"] = {
            "train": int(np.sum(roles == "TRAIN")),
            "test": int(np.sum(roles == "TEST")),
            "purged_embargo_15d": int(np.sum(roles == "PURGED_EMBARGO_15D")),
        }

    if not bool(np.all(test_hits == 1)):
        raise RuntimeError("PRAND_CV4_OOF_NOT_EXACT_PARTITION")
    return roles_by_yr, summary


def _run_d0_1_funnel_vs_unconditional(
    df_prim: pd.DataFrame,
    all_sig_ts_by_sct: Dict[Tuple[str, str, str], set[int]],
    risk_atr60_ratio_prim: np.ndarray,
    cal: Pre20TradingCalendar,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Execute `D0-1` (`M = 1`): paired random unconditional pool `P_rand` vs `S1_EVAL_PASS_ONLY_PRIMARY`."""
    t0 = time.perf_counter()
    n_prim = len(df_prim)
    rng = np.random.default_rng(D0_RANDOM_SEED)

    u25_binding = json.loads((U25_ROOT / "contract" / "MT1_SOURCE_BINDING_U25.json").read_text(encoding="utf-8"))
    u25_tables_root = U25_ROOT / "private_local" / "mt1_v3_tables"

    # Load dominant contract active dates per (symbol, contract_id)
    dom_dates_map: Dict[Tuple[str, str], set[str]] = {}
    dom_end_map: Dict[Tuple[str, str], str] = {}
    for sym in sorted(df_prim["symbol"].unique().tolist()):
        if sym in FORBIDDEN_SYMBOLS_T5:
            raise RuntimeError(f"FORBIDDEN_T5_SYMBOL:{sym}")
        sym_dir = sym.replace(".", "_")
        cq = json.loads((ARCHIVE_ROOT / "manifests" / "cont_quotes" / f"{sym_dir}.json").read_text(encoding="utf-8"))
        for row in cq:
            ds = str(row["date"])[:10]
            if "2016-01-01" <= ds <= "2019-12-31":
                cid = next((str(v) for k, v in row.items() if k != "date"), "")
                if cid:
                    dom_dates_map.setdefault((sym, cid), set()).add(ds)
    for sc_k, dset in dom_dates_map.items():
        dom_end_map[sc_k] = max(dset)

    # Pre-allocate P_rand arrays aligned 1-to-1 with df_prim[0..58845]
    X_rand_dict_f32: Dict[str, np.ndarray] = {
        col: np.full(n_prim, np.nan, dtype=np.float32) for col in MODEL_149_COLS
    }
    rand_entry_ts = np.zeros(n_prim, dtype=np.int64)
    rand_exit_ts = np.zeros(n_prim, dtype=np.int64)
    rand_entry_d_idx = np.zeros(n_prim, dtype=np.int64)
    rand_exit_d_idx = np.zeros(n_prim, dtype=np.int64)
    rand_y_garb = np.zeros(n_prim, dtype=np.int8)
    rand_y_fat = np.zeros(n_prim, dtype=np.int8)
    rand_mfe48 = np.zeros(n_prim, dtype=np.float32)
    rand_rc48 = np.zeros(n_prim, dtype=np.int8)
    rand_risk_ticks = np.zeros(n_prim, dtype=np.float64)
    rand_tier_code = np.zeros(n_prim, dtype=np.int8)  # 1=same_yr_le48, 2=same_yr_le24, 3=same_dom_cross_jan1_le48
    rand_filled = np.zeros(n_prim, dtype=bool)

    tier_disclosures: List[Dict[str, Any]] = []

    for tf in TARGET_TFS_5:
        sub_tf = df_prim[df_prim["tf"] == tf]
        if len(sub_tf) == 0:
            continue

        # Map (sym, cid, close_ts, side) -> list of paired primary positions [0..n_prim-1]
        wanted_u25: Dict[Tuple[str, str, int, int], List[int]] = {}

        for (sym, cid), grp_sc in sub_tf.groupby(["symbol", "contract_id"], sort=True):
            sym_s, cid_s = str(sym), str(cid)
            cdir_name = u25_binding["domestic_futures_u25"][sym_s]["contract_dir_map"][cid_s]
            st = load_u25_contract_stream(sym_s, cid_s, tf, cdir_name=cdir_name, repo_root=REPO_ROOT)

            dset = dom_dates_map[(sym_s, cid_s)]
            d_end = dom_end_map[(sym_s, cid_s)]

            # Cap stream strictly at td <= dom_end_date and close_ts < PRE20_CUTOFF_TS
            n_cap = 0
            bar_tds: List[str] = []
            bar_d_idxs: List[int] = []
            bar_in_dom: List[bool] = []
            for b_i in range(st.n_bars):
                cts_i = int(st.close_ts[b_i])
                if cts_i >= PRE20_CUTOFF_TS:
                    break
                td_i, didx_i = cal.bar_trading_date_and_idx(int(st.open_ts[b_i]), is_daily=False)
                if td_i > d_end:
                    break
                n_cap += 1
                bar_tds.append(td_i)
                bar_d_idxs.append(int(didx_i))
                bar_in_dom.append(td_i in dset)

            t_end = n_cap - 1
            if t_end < 60:
                raise RuntimeError(f"CONTRACT_TOO_SHORT_FOR_D01:{sym_s}:{cid_s}:{tf}:n_cap={n_cap}")

            cts_cap = st.close_ts[:n_cap]
            obs_cap = st.obs_idx_in_block[:n_cap]
            o_arr = st.open_int[:n_cap].astype(np.float64) / float(PRICE_SCALE)
            h_arr = st.high_int[:n_cap].astype(np.float64) / float(PRICE_SCALE)
            l_arr = st.low_int[:n_cap].astype(np.float64) / float(PRICE_SCALE)
            c_arr = st.close_int[:n_cap].astype(np.float64) / float(PRICE_SCALE)
            a60_arr = st.safe_atr60_int[:n_cap].astype(np.float64) / float(PRICE_SCALE)
            tk_sz = float(st.tick_size)

            # Exclude ±3 bars around ALL passed signals on (sym, cid, tf)
            sig_ts_set = all_sig_ts_by_sct.get((sym_s, cid_s, tf), set())
            excl = np.zeros(n_cap, dtype=bool)
            for idx_b in range(n_cap):
                if int(cts_cap[idx_b]) in sig_ts_set:
                    excl[max(0, idx_b - 3) : min(n_cap, idx_b + 4)] = True

            bar_yrs = np.array([int(td[:4]) for td in bar_tds], dtype=np.int32)
            in_dom_arr = np.asarray(bar_in_dom, dtype=bool)
            base_ok = (obs_cap >= 60) & (~excl) & np.isfinite(a60_arr) & (a60_arr > 0.0)
            idx_all = np.arange(n_cap, dtype=np.int64)

            for (yr_v, sd_v), grp_ys in grp_sc.groupby(["year", "side"], sort=True):
                yr_i, sd_i = int(yr_v), int(sd_v)
                prim_pos_list = grp_ys.index.to_numpy(dtype=np.int64)
                quota = int(prim_pos_list.size)

                # Tier 1a: in dominant dates, same year, <= t_end - 48
                c_t1a = idx_all[base_ok & in_dom_arr & (bar_yrs == yr_i) & (idx_all <= t_end - 48)]
                chosen_js: List[int] = []
                chosen_tiers: List[int] = []

                if c_t1a.size >= quota:
                    picks = rng.choice(c_t1a, size=quota, replace=False)
                    chosen_js.extend(int(x) for x in picks.tolist())
                    chosen_tiers.extend([1] * quota)
                else:
                    chosen_js.extend(int(x) for x in c_t1a.tolist())
                    chosen_tiers.extend([1] * int(c_t1a.size))
                    rem = quota - len(chosen_js)
                    used_set = set(chosen_js)

                    # Tier 1b: <= dom_end_date (warmup active segment), same year, <= t_end - 48
                    c_t1b = np.array(
                        [
                            int(i)
                            for i in idx_all[base_ok & (bar_yrs == yr_i) & (idx_all <= t_end - 48)]
                            if int(i) not in used_set
                        ],
                        dtype=np.int64,
                    )
                    take_1b = min(rem, int(c_t1b.size))
                    if take_1b > 0:
                        picks_1b = rng.choice(c_t1b, size=take_1b, replace=False)
                        chosen_js.extend(int(x) for x in picks_1b.tolist())
                        chosen_tiers.extend([1] * take_1b)
                        used_set.update(int(x) for x in picks_1b.tolist())
                        rem = quota - len(chosen_js)

                    # Tier 2 (Red-Team Patch 6): relax remaining shortfall to <= t_end - 24 within same year
                    if rem > 0:
                        c_t2 = np.array(
                            [
                                int(i)
                                for i in idx_all[base_ok & (bar_yrs == yr_i) & (idx_all <= t_end - 24)]
                                if int(i) not in used_set
                            ],
                            dtype=np.int64,
                        )
                        take_2 = min(rem, int(c_t2.size))
                        if take_2 > 0:
                            picks_2 = rng.choice(c_t2, size=take_2, replace=False)
                            chosen_js.extend(int(x) for x in picks_2.tolist())
                            chosen_tiers.extend([2] * take_2)
                            used_set.update(int(x) for x in picks_2.tolist())
                            rem = quota - len(chosen_js)
                            tier_disclosures.append(
                                {
                                    "tf": tf,
                                    "symbol": sym_s,
                                    "contract_id": cid_s,
                                    "year": yr_i,
                                    "side": sd_i,
                                    "tier": "tier2_same_year_le_tend_minus_24",
                                    "count": int(take_2),
                                    "dom_end_date": d_end,
                                }
                            )

                    # Tier 3: Jan-03..08 rollover contracts where entire `year` slice has < 24 bars;
                    # draw from same dominant active segment (`in_dom_arr`) strictly `<= t_end - 48` (0% right-censoring!)
                    if rem > 0:
                        c_t3 = np.array(
                            [
                                int(i)
                                for i in idx_all[base_ok & in_dom_arr & (idx_all <= t_end - 48)]
                                if int(i) not in used_set
                            ],
                            dtype=np.int64,
                        )
                        if c_t3.size < rem:
                            c_t3 = np.array(
                                [int(i) for i in idx_all[base_ok & (idx_all <= t_end - 48)] if int(i) not in used_set],
                                dtype=np.int64,
                            )
                        picks_3 = rng.choice(c_t3, size=rem, replace=(c_t3.size < rem))
                        chosen_js.extend(int(x) for x in picks_3.tolist())
                        chosen_tiers.extend([3] * rem)
                        tier_disclosures.append(
                            {
                                "tf": tf,
                                "symbol": sym_s,
                                "contract_id": cid_s,
                                "year": yr_i,
                                "side": sd_i,
                                "tier": "tier3_same_dom_cross_jan1_rollover_le_tend_minus_48",
                                "count": int(rem),
                                "dom_end_date": d_end,
                            }
                        )

                # Shuffle chosen_js deterministically before 1-to-1 pairing with prim_pos_list
                perm = rng.permutation(quota)
                for k_i in range(quota):
                    p_pos = int(prim_pos_list[k_i])
                    j_r = int(chosen_js[int(perm[k_i])])
                    tr_c = int(chosen_tiers[int(perm[k_i])])

                    atr60_p = float(a60_arr[j_r])
                    ratio_paired = float(risk_atr60_ratio_prim[p_pos])
                    rk_pts_r = max(4.0 * tk_sz, round((ratio_paired * atr60_p) / tk_sz) * tk_sz)
                    rk_ticks_r = rk_pts_r / tk_sz
                    if rk_ticks_r < 4.0 - 1e-9:
                        raise RuntimeError(f"PRAND_RISK_TICKS_LT_4:{rk_ticks_r}")
                    # Verify exact integer tick-grid alignment
                    if abs(rk_ticks_r - round(rk_ticks_r)) > 1e-9:
                        raise RuntimeError(f"PRAND_RISK_NOT_ON_TICK_GRID:{rk_ticks_r}")

                    c_r = float(c_arr[j_r])
                    sl_r = c_r - float(sd_i) * rk_pts_r
                    mfe48, yg_r, yf_r, rc48_r = eval_pure_barrier_h48(
                        o_arr, h_arr, l_arr, j_r, t_end, sd_i, c_r, sl_r, rk_pts_r, horizon=48
                    )
                    x_idx_r = min(t_end, j_r + 48)

                    cts_r = int(cts_cap[j_r])
                    rand_entry_ts[p_pos] = cts_r
                    rand_exit_ts[p_pos] = int(cts_cap[x_idx_r])
                    rand_entry_d_idx[p_pos] = int(bar_d_idxs[j_r])
                    rand_exit_d_idx[p_pos] = int(bar_d_idxs[x_idx_r])
                    rand_y_garb[p_pos] = np.int8(yg_r)
                    rand_y_fat[p_pos] = np.int8(yf_r)
                    rand_mfe48[p_pos] = np.float32(mfe48)
                    rand_rc48[p_pos] = np.int8(rc48_r)
                    rand_risk_ticks[p_pos] = rk_ticks_r
                    rand_tier_code[p_pos] = np.int8(tr_c)

                    wanted_u25.setdefault((sym_s, cid_s, cts_r, sd_i), []).append(p_pos)

            del st

        # Stream U25 `ext_v3_features.parquet` row-group by row-group for this TF (`RSS <= 500 MB`)
        pf_u25 = pq.ParquetFile(u25_tables_root / f"tf={tf}" / "ext_v3_features.parquet")
        key_cols_4 = ["symbol", "contract_id", "close_ts", "direction"]
        for rg_i in range(pf_u25.num_row_groups):
            t_k = pf_u25.read_row_group(rg_i, columns=key_cols_4)
            syms_c = t_k["symbol"].to_pylist()
            cids_c = t_k["contract_id"].to_pylist()
            cts_c = t_k["close_ts"].to_pylist()
            dir_c = t_k["direction"].to_pylist()
            del t_k

            hit_ridxs: List[int] = []
            hit_targets: List[List[int]] = []
            for r_i, (sv, cv, tv, dv) in enumerate(zip(syms_c, cids_c, cts_c, dir_c)):
                tlist = wanted_u25.get((str(sv), str(cv), int(tv), int(dv)))
                if tlist is not None:
                    hit_ridxs.append(r_i)
                    hit_targets.append(tlist)
            del syms_c, cids_c, cts_c, dir_c

            if hit_ridxs:
                t_m149 = pf_u25.read_row_group(rg_i, columns=list(MODEL_149_COLS)).take(
                    pa.array(hit_ridxs, type=pa.int64())
                )
                for col in MODEL_149_COLS:
                    vals_np = t_m149[col].to_numpy(zero_copy_only=False).astype(np.float32)
                    dst = X_rand_dict_f32[col]
                    for h_pos, p_list in enumerate(hit_targets):
                        v_h = vals_np[h_pos]
                        for p_pos in p_list:
                            dst[p_pos] = v_h
                for p_list in hit_targets:
                    for p_pos in p_list:
                        rand_filled[p_pos] = True
                del t_m149
            pa.default_memory_pool().release_unused()
        del pf_u25, wanted_u25
        gc.collect()

    if not bool(np.all(rand_filled)):
        n_miss = int(np.sum(~rand_filled))
        raise RuntimeError(f"PRAND_U25_FEATURE_JOIN_INCOMPLETE:missing={n_miss}")
    if int(np.max(rand_exit_ts)) >= PRE20_CUTOFF_TS:
        raise RuntimeError(f"PRAND_PRE20_BREACH:{int(np.max(rand_exit_ts))}")

    # Build P_rand wave clusters (W_max = 10d) & 4-fold 15d-Embargo CV4 splits
    rand_hids = [f"prand_{i:06d}_{df_prim['sample_hash_id'].iat[i][:10]}" for i in range(n_prim)]
    rand_cids, rand_anchors, n_cl_rand = assign_anchored_wave_clusters_w10(
        df_prim["sector_id"].tolist(),
        df_prim["side"].to_numpy(dtype=np.int64),
        rand_entry_ts,
        rand_exit_ts,
        rand_entry_d_idx,
        df_prim["symbol"].tolist(),
        df_prim["tf"].tolist(),
        ["UNCOND_PRAND"] * n_prim,
        rand_hids,
    )
    df_rand_meta = pd.DataFrame(
        {
            "wave_cluster_id": rand_cids,
            "wave_anchor_d_idx": rand_anchors,
            "entry_d_idx": rand_entry_d_idx,
            "exit_d_idx": rand_exit_d_idx,
        }
    )
    rand_cv4_roles, rand_cv4_summary = _assign_cv4_purged_splits_for_pool(df_rand_meta, cal)

    # Expand `MODEL_149` -> `169` physical polarity base matrix for BOTH S1_primary and P_rand
    X_rand_169, m149_exp_names = expand_linear_feature_matrix(X_rand_dict_f32, MODEL_149_COLS)
    del X_rand_dict_f32
    gc.collect()

    prim_mask_full = (
        pd.read_parquet(
            WO2_ROOT / "features" / "META_pot1_core5_eval_pass_only.parquet",
            columns=["is_near_miss", "is_non_overlapping_primary"],
        )
        .eval("is_near_miss == 0 and is_non_overlapping_primary == 1")
        .to_numpy()
    )
    df_x_s1_m149 = pd.read_parquet(
        WO2_ROOT / "features" / "X_pot1_core5_eval_pass_only.parquet",
        columns=list(MODEL_149_COLS),
    ).loc[prim_mask_full].reset_index(drop=True)
    X_s1_169, _ = expand_linear_feature_matrix(df_x_s1_m149, MODEL_149_COLS)
    del df_x_s1_m149
    pa.default_memory_pool().release_unused()
    gc.collect()

    assert X_s1_169.shape == (n_prim, 169) and X_rand_169.shape == (n_prim, 169)

    # Run identical 4-fold 15d-Embargo OOF L2 (C=1.0, cluster inverse multiplicity weighted) predicting Y_garbage
    y_s1_garb = df_prim["y_garbage"].to_numpy(dtype=np.int8)
    cids_s1 = df_prim["wave_cluster_id_primary"].to_numpy(dtype=np.int64)
    oof_s1_prob = np.full(n_prim, np.nan, dtype=np.float64)
    oof_rand_prob = np.full(n_prim, np.nan, dtype=np.float64)

    for yr in (2016, 2017, 2018, 2019):
        # S1 fold
        r_s1 = df_prim[f"cv4_{yr}_role"].to_numpy()
        tr_s1 = (r_s1 == "TRAIN")
        te_s1 = (r_s1 == "TEST")
        w_tr_s1 = compute_infold_cluster_inv_weights(cids_s1[tr_s1])
        prep_s1 = InFoldLinearPreprocessor.fit(X_s1_169[tr_s1], w_tr_s1)
        clf_s1 = fit_binary_l2_logit(prep_s1.transform(X_s1_169[tr_s1]), y_s1_garb[tr_s1], w_tr_s1, C=1.0)
        oof_s1_prob[te_s1] = predict_pos_prob(clf_s1, prep_s1.transform(X_s1_169[te_s1]))

        # P_rand fold
        r_rd = rand_cv4_roles[yr]
        tr_rd = (r_rd == "TRAIN")
        te_rd = (r_rd == "TEST")
        w_tr_rd = compute_infold_cluster_inv_weights(rand_cids[tr_rd])
        prep_rd = InFoldLinearPreprocessor.fit(X_rand_169[tr_rd], w_tr_rd)
        clf_rd = fit_binary_l2_logit(prep_rd.transform(X_rand_169[tr_rd]), rand_y_garb[tr_rd], w_tr_rd, C=1.0)
        oof_rand_prob[te_rd] = predict_pos_prob(clf_rd, prep_rd.transform(X_rand_169[te_rd]))

    del X_s1_169, X_rand_169
    gc.collect()

    boot_auc = whole_cluster_bootstrap_two_sample_auc_diff(
        y_s1_garb,
        oof_s1_prob,
        cids_s1,
        rand_y_garb,
        oof_rand_prob,
        rand_cids,
        n_boot=2000,
        seed=D0_RANDOM_SEED,
    )

    # Per-TF AUC breakdown
    tf_breakdown: Dict[str, Any] = {}
    for tf in TARGET_TFS_5:
        m_t = (df_prim["tf"].to_numpy() == tf)
        b_tf = whole_cluster_bootstrap_two_sample_auc_diff(
            y_s1_garb[m_t],
            oof_s1_prob[m_t],
            cids_s1[m_t],
            rand_y_garb[m_t],
            oof_rand_prob[m_t],
            rand_cids[m_t],
            n_boot=1000,
            seed=D0_RANDOM_SEED + 10,
        )
        tf_breakdown[tf] = {
            "n_samples": int(np.sum(m_t)),
            "s1_garbage_rate": round(float(np.mean(y_s1_garb[m_t])), 6),
            "prand_garbage_rate": round(float(np.mean(rand_y_garb[m_t])), 6),
            "auc_s1_m149": b_tf["auc_a"],
            "auc_prand": b_tf["auc_b"],
            "delta_auc": b_tf["delta_auc"],
            "p_one_sided_gt0": b_tf["p_one_sided_gt0"],
        }

    # Adjudication interpretation per Decision Section 3.1.1
    auc_s1 = float(boot_auc["auc_a"])
    auc_rd = float(boot_auc["auc_b"])
    d_auc = float(boot_auc["delta_auc"])
    if auc_s1 >= 0.560 and d_auc >= 0.025:
        d01_finding = "FUNNEL_CONCENTRATION_CONFIRMED (AUC_S1 >= 0.560 and Delta_AUC >= +0.025)"
    elif auc_s1 < 0.525 and auc_rd < 0.525:
        d01_finding = "CROSS_SECTION_GEOMETRY_WEAK_BLIND (Both AUCs < 0.525)"
    else:
        d01_finding = "MODERATE_SEPARABILITY_PARTIAL_DILUTION"

    d01_summary = {
        "ticket_id": "D0-1",
        "budget_tickets": 1,
        "random_seed": D0_RANDOM_SEED,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "n_paired_samples": n_prim,
        "linear_base_dim_after_pair_state_3state_expansion": len(m149_exp_names),
        "prand_sampling_audit": {
            "tier1_same_year_le_tend_minus_48_count": int(np.sum(rand_tier_code == 1)),
            "tier2_same_year_le_tend_minus_24_count": int(np.sum(rand_tier_code == 2)),
            "tier3_same_dom_cross_jan1_rollover_le_tend_minus_48_count": int(np.sum(rand_tier_code == 3)),
            "right_censored_48_count": int(np.sum(rand_rc48 == 1)),
            "right_censored_48_rate_pct": round(100.0 * float(np.mean(rand_rc48 == 1)), 6),
            "min_risk_ticks_rand": round(float(np.min(rand_risk_ticks)), 4),
            "median_risk_ticks_rand": round(float(np.median(rand_risk_ticks)), 4),
            "prand_y_garbage_rate": round(float(np.mean(rand_y_garb)), 6),
            "prand_y_fattail_barrier_rate": round(float(np.mean(rand_y_fat)), 6),
            "s1_y_garbage_rate": round(float(np.mean(y_s1_garb)), 6),
            "s1_y_fattail_barrier_rate": round(float(df_prim["y_fattail_barrier"].mean()), 6),
            "prand_neff_w10": int(n_cl_rand),
            "prand_cv4_splits": rand_cv4_summary,
            "tier_relaxation_disclosures": tier_disclosures,
        },
        "probe_comparison_cv4_purged_l2_c1": boot_auc,
        "tf_breakdown": tf_breakdown,
        "diagnostic_finding": d01_finding,
    }

    csv_rows: List[Dict[str, Any]] = [
        {
            "experiment_id": "D0-1",
            "eval_scheme": "cv4_purged_2016_2019",
            "slice_label": "ALL_5_60M_S1_vs_PRAND",
            "method_variant": "L2_C1_M149_Pair3State",
            "n_base": n_prim,
            "n_keep": n_prim,
            "keep_rate": 1.0,
            "keep_rate_dev_pp": 0.0,
            "auc_s1": boot_auc["auc_a"],
            "auc_prand": boot_auc["auc_b"],
            "delta_auc": boot_auc["delta_auc"],
            "base_garbage_rate": round(float(np.mean(y_s1_garb)), 6),
            "filt_or_comp_garbage_rate": round(float(np.mean(rand_y_garb)), 6),
            "delta_garbage_pp": "",
            "base_gross_r": round(float(df_prim["gross_r"].mean()), 6),
            "filt_gross_r": "",
            "delta_gross_r": "",
            "base_net_2t_r": round(float(df_prim["net_2t_r"].mean()), 6),
            "filt_net_2t_r": "",
            "delta_net_2t_r": "",
            "mean_friction_r_2t": round(float(df_prim["friction_r_2t"].mean()), 6),
            "p_value_primary": boot_auc["p_one_sided_gt0"],
            "p_value_two_sided": boot_auc["p_two_sided"],
            "ci95_low": boot_auc["ci95_delta_auc"][0],
            "ci95_high": boot_auc["ci95_delta_auc"][1],
        }
    ]
    for tf, r_tf in tf_breakdown.items():
        csv_rows.append(
            {
                "experiment_id": "D0-1_TF",
                "eval_scheme": "cv4_purged_2016_2019",
                "slice_label": f"TF_{tf}",
                "method_variant": "L2_C1_M149_Pair3State",
                "n_base": r_tf["n_samples"],
                "n_keep": r_tf["n_samples"],
                "keep_rate": 1.0,
                "keep_rate_dev_pp": 0.0,
                "auc_s1": r_tf["auc_s1_m149"],
                "auc_prand": r_tf["auc_prand"],
                "delta_auc": r_tf["delta_auc"],
                "base_garbage_rate": r_tf["s1_garbage_rate"],
                "filt_or_comp_garbage_rate": r_tf["prand_garbage_rate"],
                "delta_garbage_pp": "",
                "base_gross_r": "",
                "filt_gross_r": "",
                "delta_gross_r": "",
                "base_net_2t_r": "",
                "filt_net_2t_r": "",
                "delta_net_2t_r": "",
                "mean_friction_r_2t": "",
                "p_value_primary": r_tf["p_one_sided_gt0"],
                "p_value_two_sided": "",
                "ci95_low": "",
                "ci95_high": "",
            }
        )
    return d01_summary, csv_rows


def _fit_dual_l2_outer_and_inner_oof(
    X_tr: np.ndarray,
    y_garb_tr: np.ndarray,
    y_fat_tr: np.ndarray,
    w_tr: np.ndarray,
    cids_tr: np.ndarray,
    ts_tr: np.ndarray,
    X_te: np.ndarray,
    *,
    C: float = 0.1,
    compute_insample_train_scores: bool = False,
) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray]]:
    """Fit full-`TRAIN` dual-head L2 (`P_fat - P_garb`) + inner 2-fold whole-cluster OOF on `TRAIN`."""
    prep_outer = InFoldLinearPreprocessor.fit(X_tr, w_tr)
    Z_tr = prep_outer.transform(X_tr)
    Z_te = prep_outer.transform(X_te)

    clf_garb = fit_binary_l2_logit(Z_tr, y_garb_tr, w_tr, C=C)
    clf_fat = fit_binary_l2_logit(Z_tr, y_fat_tr, w_tr, C=C)

    s_te = predict_pos_prob(clf_fat, Z_te) - predict_pos_prob(clf_garb, Z_te)
    s_tr_insample: Optional[np.ndarray] = None
    if compute_insample_train_scores:
        s_tr_insample = predict_pos_prob(clf_fat, Z_tr) - predict_pos_prob(clf_garb, Z_tr)
    del Z_tr, Z_te

    # Inner 2-fold whole-cluster OOF within `TRAIN` (Red-Team Patch 4a)
    inner_folds = make_inner_whole_cluster_folds(cids_tr, ts_tr, n_splits=2)
    s_tr_ioof = np.empty(X_tr.shape[0], dtype=np.float64)
    for k in range(2):
        m_itr = (inner_folds != k)
        m_iva = (inner_folds == k)
        prep_in = InFoldLinearPreprocessor.fit(X_tr[m_itr], w_tr[m_itr])
        Z_itr = prep_in.transform(X_tr[m_itr])
        Z_iva = prep_in.transform(X_tr[m_iva])
        cg_in = fit_binary_l2_logit(Z_itr, y_garb_tr[m_itr], w_tr[m_itr], C=C)
        cf_in = fit_binary_l2_logit(Z_itr, y_fat_tr[m_itr], w_tr[m_itr], C=C)
        s_tr_ioof[m_iva] = predict_pos_prob(cf_in, Z_iva) - predict_pos_prob(cg_in, Z_iva)

    return s_te, s_tr_ioof, s_tr_insample


def _run_d0_2_and_d0_3(
    df_prim: pd.DataFrame,
    df_nm_prim: pd.DataFrame,
) -> Tuple[Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
    """Execute `D0-2` (`M = 1`) and `D0-3` (`M = 1`) using full 197->217 feature L2 (`C=0.1`) probe."""
    t0 = time.perf_counter()

    # Load primary rows of X_core5 (58,846 x 197) and X_nearmiss (5,527 x 197)
    c5_p_mask = (
        pd.read_parquet(
            WO2_ROOT / "features" / "META_pot1_core5_eval_pass_only.parquet",
            columns=["is_near_miss", "is_non_overlapping_primary"],
        )
        .eval("is_near_miss == 0 and is_non_overlapping_primary == 1")
        .to_numpy()
    )
    nm_p_mask = (
        pd.read_parquet(
            WO2_ROOT / "features" / "META_pot1_d3_nearmiss_train_only.parquet",
            columns=["is_non_overlapping_primary"],
        )["is_non_overlapping_primary"]
        .to_numpy()
        == 1
    )

    df_x_c5 = (
        pd.read_parquet(
            WO2_ROOT / "features" / "X_pot1_core5_eval_pass_only.parquet",
            columns=list(ALL_197_FEATURE_COLS),
        )
        .loc[c5_p_mask]
        .reset_index(drop=True)
    )
    df_x_nm = (
        pd.read_parquet(
            WO2_ROOT / "features" / "X_pot1_d3_nearmiss_train_only.parquet",
            columns=list(ALL_197_FEATURE_COLS),
        )
        .loc[nm_p_mask]
        .reset_index(drop=True)
    )

    X_c5_217, exp_217_names = expand_linear_feature_matrix(df_x_c5, ALL_197_FEATURE_COLS)
    X_nm_217, _ = expand_linear_feature_matrix(df_x_nm, ALL_197_FEATURE_COLS)
    del df_x_c5, df_x_nm
    pa.default_memory_pool().release_unused()
    gc.collect()

    assert X_c5_217.shape == (len(df_prim), 217)
    assert X_nm_217.shape == (len(df_nm_prim), 217)

    hids_c5 = df_prim["sample_hash_id"].tolist()

    # ------------------------------------------------------------------
    # Part 1: `rolling_wf` (`2017, 2018, 2019`) for `D0-2` (& `D0-3` WF view)
    # ------------------------------------------------------------------
    s_tilde_wf_test: Dict[int, np.ndarray] = {}
    s_tilde_wf_tr_ioof_c5: Dict[int, np.ndarray] = {}
    s_tilde_wf_tr_ins_c5: Dict[int, np.ndarray] = {}
    mask_wf_tr_c5: Dict[int, np.ndarray] = {}

    for yr in (2017, 2018, 2019):
        col = f"wf_{yr}_role"
        m_tr_c5 = (df_prim[col].to_numpy() == "TRAIN")
        m_te_c5 = (df_prim[col].to_numpy() == "TEST")
        m_tr_nm = (df_nm_prim[col].to_numpy() == "TRAIN")

        n_c5_tr = int(np.sum(m_tr_c5))
        X_tr = np.vstack([X_c5_217[m_tr_c5], X_nm_217[m_tr_nm]])
        yg_tr = np.concatenate(
            [
                df_prim.loc[m_tr_c5, "y_garbage"].to_numpy(dtype=np.int8),
                df_nm_prim.loc[m_tr_nm, "y_garbage"].to_numpy(dtype=np.int8),
            ]
        )
        yf_tr = np.concatenate(
            [
                df_prim.loc[m_tr_c5, "y_fattail_barrier"].to_numpy(dtype=np.int8),
                df_nm_prim.loc[m_tr_nm, "y_fattail_barrier"].to_numpy(dtype=np.int8),
            ]
        )
        w_tr = np.concatenate(
            [
                df_prim.loc[m_tr_c5, "w_cand2_tag_equal_cluster_inv"].to_numpy(dtype=np.float64),
                df_nm_prim.loc[m_tr_nm, "w_cand2_tag_equal_cluster_inv"].to_numpy(dtype=np.float64),
            ]
        )
        cid_tr = np.concatenate(
            [
                df_prim.loc[m_tr_c5, "wave_cluster_id_primary_with_nm"].to_numpy(dtype=np.int64),
                df_nm_prim.loc[m_tr_nm, "wave_cluster_id_primary_with_nm"].to_numpy(dtype=np.int64),
            ]
        )
        ts_tr = np.concatenate(
            [
                df_prim.loc[m_tr_c5, "entry_close_ts"].to_numpy(dtype=np.int64),
                df_nm_prim.loc[m_tr_nm, "entry_close_ts"].to_numpy(dtype=np.int64),
            ]
        )

        s_te_raw, s_tr_ioof_raw, s_tr_ins_raw = _fit_dual_l2_outer_and_inner_oof(
            X_tr,
            yg_tr,
            yf_tr,
            w_tr,
            cid_tr,
            ts_tr,
            X_c5_217[m_te_c5],
            C=0.1,
            compute_insample_train_scores=True,
        )
        assert s_tr_ins_raw is not None

        hids_te = [hids_c5[i] for i in np.flatnonzero(m_te_c5)]
        hids_tr_c5 = [hids_c5[i] for i in np.flatnonzero(m_tr_c5)]

        s_tilde_wf_test[yr] = apply_hash_tiebreaker(s_te_raw, hids_te)
        s_tilde_wf_tr_ioof_c5[yr] = apply_hash_tiebreaker(s_tr_ioof_raw[:n_c5_tr], hids_tr_c5)
        s_tilde_wf_tr_ins_c5[yr] = apply_hash_tiebreaker(s_tr_ins_raw[:n_c5_tr], hids_tr_c5)
        mask_wf_tr_c5[yr] = m_tr_c5

    # Calibrate (A) Static_Train_InSample_Q35, (B) Static_Train_InnerOOF_Q35, (C) Causal_Rolling_W200_Q35
    n_tot = len(df_prim)
    pass_static_ins = np.full(n_tot, -1, dtype=np.int8)
    pass_static_ioof = np.full(n_tot, -1, dtype=np.int8)

    for yr in (2017, 2018, 2019):
        m_tr = mask_wf_tr_c5[yr]
        m_te = (df_prim[f"wf_{yr}_role"].to_numpy() == "TEST")

        s_tr_ins_full = np.full(n_tot, np.nan, dtype=np.float64)
        s_tr_ins_full[m_tr] = s_tilde_wf_tr_ins_c5[yr]

        s_tr_ioof_full = np.full(n_tot, np.nan, dtype=np.float64)
        s_tr_ioof_full[m_tr] = s_tilde_wf_tr_ioof_c5[yr]

        s_te_full = np.full(n_tot, np.nan, dtype=np.float64)
        s_te_full[m_te] = s_tilde_wf_test[yr]

        for (_stg, _tf), grp in df_prim.groupby(["strategy_tag", "tf"], sort=True):
            g_idx = grp.index.to_numpy(dtype=np.int64)
            tr_idx = g_idx[m_tr[g_idx]]
            te_idx = g_idx[m_te[g_idx]]
            if te_idx.size == 0:
                continue
            q35_ins = float(np.quantile(s_tr_ins_full[tr_idx], 0.35))
            q35_ioof = float(np.quantile(s_tr_ioof_full[tr_idx], 0.35))
            pass_static_ins[te_idx] = (s_te_full[te_idx] >= q35_ins).astype(np.int8)
            pass_static_ioof[te_idx] = (s_te_full[te_idx] >= q35_ioof).astype(np.int8)

    wf_roll = calibrate_all_17_strata_rolling_wf(
        df_prim,
        s_tilde_wf_test,
        s_tilde_wf_tr_ioof_c5[2017],
        mask_wf_tr_c5[2017],
        window_size=200,
        min_ready=50,
    )
    pass_roll_wf = wf_roll["pass_p65"]
    wf_eval_mask = wf_roll["eval_mask"]

    # Summarize D0-2 across 2017, 2018, 2019 & 2017-2019 pooled
    csv_rows: List[Dict[str, Any]] = []
    d02_by_method: Dict[str, Dict[str, Any]] = {}
    cap3_1p2 = np.clip(df_prim["net_2t_r"].to_numpy(dtype=np.float64), -1.2, 3.0)
    cids_prim = df_prim["wave_cluster_id_primary"].to_numpy(dtype=np.int64)
    yg_prim = df_prim["y_garbage"].to_numpy(dtype=np.int8)
    rn_prim = df_prim["net_2t_r"].to_numpy(dtype=np.float64)
    gr_prim = df_prim["gross_r"].to_numpy(dtype=np.float64)

    method_masks = (
        ("Static_Train_InSample_Q35", pass_static_ins),
        ("Static_Train_InnerOOF_Q35", pass_static_ioof),
        ("Causal_Rolling_W200_Q35", pass_roll_wf),
    )

    for m_name, p_arr in method_masks:
        d02_by_method[m_name] = {"yearly": {}, "stratum_year_max_abs_dev_pp": 0.0}
        max_stratum_dev = 0.0
        for yr in (2017, 2018, 2019):
            ym = (df_prim[f"wf_{yr}_role"].to_numpy() == "TEST")
            b_y = whole_cluster_paired_bootstrap_filter_delta(
                cids_prim[ym],
                yg_prim[ym],
                rn_prim[ym],
                cap3_1p2[ym],
                p_arr[ym],
                gross_r=gr_prim[ym],
                n_boot=2000,
                seed=D0_RANDOM_SEED + yr,
            )
            dev_pp = round(100.0 * (b_y["keep_rate"] - 0.65), 4)
            b_y["keep_rate_dev_pp"] = dev_pp
            b_y["exceeds_10pp_band"] = bool(abs(dev_pp) > 10.0)
            b_y["within_3p5pp_band"] = bool(abs(dev_pp) <= 3.5)

            # Also measure worst stratum keep-rate drift in year `yr`
            st_devs: List[float] = []
            for (_stg, _tf), grp in df_prim.loc[ym].groupby(["strategy_tag", "tf"], sort=True):
                idx_g = grp.index.to_numpy(dtype=np.int64)
                kr_g = float(np.mean(p_arr[idx_g] == 1))
                st_devs.append(100.0 * abs(kr_g - 0.65))
            b_y["max_stratum_abs_keep_dev_pp"] = round(max(st_devs) if st_devs else 0.0, 4)
            max_stratum_dev = max(max_stratum_dev, b_y["max_stratum_abs_keep_dev_pp"])
            d02_by_method[m_name]["yearly"][str(yr)] = b_y

            csv_rows.append(
                {
                    "experiment_id": "D0-2",
                    "eval_scheme": f"rolling_wf_{yr}",
                    "slice_label": f"YEAR_{yr}",
                    "method_variant": m_name,
                    "n_base": b_y["n_base"],
                    "n_keep": b_y["n_keep"],
                    "keep_rate": b_y["keep_rate"],
                    "keep_rate_dev_pp": dev_pp,
                    "auc_s1": "",
                    "auc_prand": "",
                    "delta_auc": "",
                    "base_garbage_rate": b_y["base_garbage_rate"],
                    "filt_or_comp_garbage_rate": b_y["filt_garbage_rate"],
                    "delta_garbage_pp": b_y["delta_garbage_pp"],
                    "base_gross_r": b_y["base_gross_r"],
                    "filt_gross_r": b_y["filt_gross_r"],
                    "delta_gross_r": b_y["delta_gross_r"],
                    "base_net_2t_r": b_y["base_net_2t_r"],
                    "filt_net_2t_r": b_y["filt_net_2t_r"],
                    "delta_net_2t_r": b_y["delta_net_2t_r"],
                    "mean_friction_r_2t": round(float(df_prim.loc[ym, "friction_r_2t"].mean()), 6),
                    "p_value_primary": b_y["p_net_2t_gt0"],
                    "p_value_two_sided": "",
                    "ci95_low": b_y["ci95_delta_net_2t_r"][0],
                    "ci95_high": b_y["ci95_delta_net_2t_r"][1],
                }
            )

        b_all = whole_cluster_paired_bootstrap_filter_delta(
            cids_prim[wf_eval_mask],
            yg_prim[wf_eval_mask],
            rn_prim[wf_eval_mask],
            cap3_1p2[wf_eval_mask],
            p_arr[wf_eval_mask],
            gross_r=gr_prim[wf_eval_mask],
            n_boot=2000,
            seed=D0_RANDOM_SEED + 20172019,
        )
        dev_all_pp = round(100.0 * (b_all["keep_rate"] - 0.65), 4)
        b_all["keep_rate_dev_pp"] = dev_all_pp
        d02_by_method[m_name]["pooled_2017_2019"] = b_all
        d02_by_method[m_name]["stratum_year_max_abs_dev_pp"] = round(max_stratum_dev, 4)

        csv_rows.append(
            {
                "experiment_id": "D0-2",
                "eval_scheme": "rolling_wf_2017_2019",
                "slice_label": "POOLED_2017_2019",
                "method_variant": m_name,
                "n_base": b_all["n_base"],
                "n_keep": b_all["n_keep"],
                "keep_rate": b_all["keep_rate"],
                "keep_rate_dev_pp": dev_all_pp,
                "auc_s1": "",
                "auc_prand": "",
                "delta_auc": "",
                "base_garbage_rate": b_all["base_garbage_rate"],
                "filt_or_comp_garbage_rate": b_all["filt_garbage_rate"],
                "delta_garbage_pp": b_all["delta_garbage_pp"],
                "base_gross_r": b_all["base_gross_r"],
                "filt_gross_r": b_all["filt_gross_r"],
                "delta_gross_r": b_all["delta_gross_r"],
                "base_net_2t_r": b_all["base_net_2t_r"],
                "filt_net_2t_r": b_all["filt_net_2t_r"],
                "delta_net_2t_r": b_all["delta_net_2t_r"],
                "mean_friction_r_2t": round(float(df_prim.loc[wf_eval_mask, "friction_r_2t"].mean()), 6),
                "p_value_primary": b_all["p_net_2t_gt0"],
                "p_value_two_sided": "",
                "ci95_low": b_all["ci95_delta_net_2t_r"][0],
                "ci95_high": b_all["ci95_delta_net_2t_r"][1],
            }
        )

    # Whole-cluster paired bootstrap on keep-rate stability improvement:
    # max_y |keep_static_ins(y) - 0.65| - max_y |keep_rolling_w200(y) - 0.65| across 2017..2019
    cids_wf = cids_prim[wf_eval_mask]
    yrs_wf = df_prim.loc[wf_eval_mask, "year"].to_numpy(dtype=np.int32)
    p_ins_wf = (pass_static_ins[wf_eval_mask] == 1).astype(np.float64)
    p_ioof_wf = (pass_static_ioof[wf_eval_mask] == 1).astype(np.float64)
    p_rol_wf = (pass_roll_wf[wf_eval_mask] == 1).astype(np.float64)
    rn_wf = rn_prim[wf_eval_mask]

    _, cinv_wf = np.unique(cids_wf, return_inverse=True)
    n_cl_wf = int(cinv_wf.max()) + 1
    rng_d02 = np.random.default_rng(D0_RANDOM_SEED + 202)
    draws_wf = rng_d02.integers(0, n_cl_wf, size=(2000, n_cl_wf))

    # Pre-aggregate per-cluster counts by year (2017, 2018, 2019)
    max_dev_ins_boot = np.zeros(2000, dtype=np.float64)
    max_dev_ioof_boot = np.zeros(2000, dtype=np.float64)
    max_dev_rol_boot = np.zeros(2000, dtype=np.float64)
    for yr in (2017, 2018, 2019):
        ym_sub = (yrs_wf == yr).astype(np.float64)
        n_cy = np.bincount(cinv_wf, weights=ym_sub, minlength=n_cl_wf)
        ki_cy = np.bincount(cinv_wf, weights=ym_sub * p_ins_wf, minlength=n_cl_wf)
        ko_cy = np.bincount(cinv_wf, weights=ym_sub * p_ioof_wf, minlength=n_cl_wf)
        kr_cy = np.bincount(cinv_wf, weights=ym_sub * p_rol_wf, minlength=n_cl_wf)
        den_y = np.maximum(np.sum(n_cy[draws_wf], axis=1), 1.0)
        max_dev_ins_boot = np.maximum(max_dev_ins_boot, 100.0 * np.abs(np.sum(ki_cy[draws_wf], axis=1) / den_y - 0.65))
        max_dev_ioof_boot = np.maximum(max_dev_ioof_boot, 100.0 * np.abs(np.sum(ko_cy[draws_wf], axis=1) / den_y - 0.65))
        max_dev_rol_boot = np.maximum(max_dev_rol_boot, 100.0 * np.abs(np.sum(kr_cy[draws_wf], axis=1) / den_y - 0.65))

    drift_reduction_vs_ins_boot = max_dev_ins_boot - max_dev_rol_boot
    drift_reduction_vs_ioof_boot = max_dev_ioof_boot - max_dev_rol_boot
    p_d02_drift_vs_ins = float((1 + int(np.sum(drift_reduction_vs_ins_boot <= 0.0))) / 2001.0)
    p_d02_drift_vs_ioof = float((1 + int(np.sum(drift_reduction_vs_ioof_boot <= 0.0))) / 2001.0)

    # Also paired net-R difference between Rolling_W200 and Static_InSample
    nk_ins_c = np.bincount(cinv_wf, weights=p_ins_wf, minlength=n_cl_wf)
    rk_ins_c = np.bincount(cinv_wf, weights=rn_wf * p_ins_wf, minlength=n_cl_wf)
    nk_rol_c = np.bincount(cinv_wf, weights=p_rol_wf, minlength=n_cl_wf)
    rk_rol_c = np.bincount(cinv_wf, weights=rn_wf * p_rol_wf, minlength=n_cl_wf)
    rn_diff_rol_minus_ins_boot = (
        np.sum(rk_rol_c[draws_wf], axis=1) / np.maximum(np.sum(nk_rol_c[draws_wf], axis=1), 1.0)
        - np.sum(rk_ins_c[draws_wf], axis=1) / np.maximum(np.sum(nk_ins_c[draws_wf], axis=1), 1.0)
    )
    p_d02_netr_rol_gt_ins = float((1 + int(np.sum(rn_diff_rol_minus_ins_boot <= 0.0))) / 2001.0)

    obs_max_dev_ins = max(abs(d02_by_method["Static_Train_InSample_Q35"]["yearly"][str(y)]["keep_rate_dev_pp"]) for y in (2017, 2018, 2019))
    obs_max_dev_ioof = max(abs(d02_by_method["Static_Train_InnerOOF_Q35"]["yearly"][str(y)]["keep_rate_dev_pp"]) for y in (2017, 2018, 2019))
    obs_max_dev_rol = max(abs(d02_by_method["Causal_Rolling_W200_Q35"]["yearly"][str(y)]["keep_rate_dev_pp"]) for y in (2017, 2018, 2019))

    d02_summary: Dict[str, Any] = {
        "ticket_id": "D0-2",
        "budget_tickets": 1,
        "target_keep_rate": 0.65,
        "methods": d02_by_method,
        "max_yearly_abs_keep_rate_dev_pp": {
            "Static_Train_InSample_Q35": round(obs_max_dev_ins, 4),
            "Static_Train_InnerOOF_Q35": round(obs_max_dev_ioof, 4),
            "Causal_Rolling_W200_Q35": round(obs_max_dev_rol, 4),
        },
        "drift_stability_bootstrap": {
            "drift_reduction_pp_vs_static_insample": round(obs_max_dev_ins - obs_max_dev_rol, 4),
            "ci95_drift_reduction_pp_vs_insample": [
                round(float(x), 4) for x in np.quantile(drift_reduction_vs_ins_boot, [0.025, 0.975])
            ],
            "p_drift_reduction_vs_insample_gt0": round(p_d02_drift_vs_ins, 6),
            "drift_reduction_pp_vs_static_inner_oof": round(obs_max_dev_ioof - obs_max_dev_rol, 4),
            "ci95_drift_reduction_pp_vs_inner_oof": [
                round(float(x), 4) for x in np.quantile(drift_reduction_vs_ioof_boot, [0.025, 0.975])
            ],
            "p_drift_reduction_vs_inner_oof_gt0": round(p_d02_drift_vs_ioof, 6),
            "mean_net_r_diff_rolling_minus_static_insample": round(
                float(
                    d02_by_method["Causal_Rolling_W200_Q35"]["pooled_2017_2019"]["filt_net_2t_r"]
                    - d02_by_method["Static_Train_InSample_Q35"]["pooled_2017_2019"]["filt_net_2t_r"]
                ),
                6,
            ),
            "p_net_r_rolling_gt_static_insample": round(p_d02_netr_rol_gt_ins, 6),
        },
    }

    # ------------------------------------------------------------------
    # Part 2: `cv4_purged` (`2016..2019`) OOF + `D0-3` Friction Tiers
    # ------------------------------------------------------------------
    s_tilde_cv4_te: Dict[int, np.ndarray] = {}
    s_tilde_cv4_tr_ioof: Dict[int, np.ndarray] = {}

    for yr in (2016, 2017, 2018, 2019):
        col = f"cv4_{yr}_role"
        m_tr_c5 = (df_prim[col].to_numpy() == "TRAIN")
        m_te_c5 = (df_prim[col].to_numpy() == "TEST")
        m_tr_nm = (df_nm_prim[col].to_numpy() == "TRAIN")
        n_c5_tr = int(np.sum(m_tr_c5))

        X_tr = np.vstack([X_c5_217[m_tr_c5], X_nm_217[m_tr_nm]])
        yg_tr = np.concatenate(
            [
                df_prim.loc[m_tr_c5, "y_garbage"].to_numpy(dtype=np.int8),
                df_nm_prim.loc[m_tr_nm, "y_garbage"].to_numpy(dtype=np.int8),
            ]
        )
        yf_tr = np.concatenate(
            [
                df_prim.loc[m_tr_c5, "y_fattail_barrier"].to_numpy(dtype=np.int8),
                df_nm_prim.loc[m_tr_nm, "y_fattail_barrier"].to_numpy(dtype=np.int8),
            ]
        )
        w_tr = np.concatenate(
            [
                df_prim.loc[m_tr_c5, "w_cand2_tag_equal_cluster_inv"].to_numpy(dtype=np.float64),
                df_nm_prim.loc[m_tr_nm, "w_cand2_tag_equal_cluster_inv"].to_numpy(dtype=np.float64),
            ]
        )
        cid_tr = np.concatenate(
            [
                df_prim.loc[m_tr_c5, "wave_cluster_id_primary_with_nm"].to_numpy(dtype=np.int64),
                df_nm_prim.loc[m_tr_nm, "wave_cluster_id_primary_with_nm"].to_numpy(dtype=np.int64),
            ]
        )
        ts_tr = np.concatenate(
            [
                df_prim.loc[m_tr_c5, "entry_close_ts"].to_numpy(dtype=np.int64),
                df_nm_prim.loc[m_tr_nm, "entry_close_ts"].to_numpy(dtype=np.int64),
            ]
        )

        s_te_raw, s_tr_ioof_raw, _ = _fit_dual_l2_outer_and_inner_oof(
            X_tr, yg_tr, yf_tr, w_tr, cid_tr, ts_tr, X_c5_217[m_te_c5], C=0.1, compute_insample_train_scores=False
        )
        hids_te = [hids_c5[i] for i in np.flatnonzero(m_te_c5)]
        hids_tr_c5 = [hids_c5[i] for i in np.flatnonzero(m_tr_c5)]
        s_tilde_cv4_te[yr] = apply_hash_tiebreaker(s_te_raw, hids_te)
        s_tilde_cv4_tr_ioof[yr] = apply_hash_tiebreaker(s_tr_ioof_raw[:n_c5_tr], hids_tr_c5)

    del X_c5_217, X_nm_217
    gc.collect()

    cv4_cal = calibrate_all_17_strata_cv4_purged(
        df_prim, s_tilde_cv4_te, s_tilde_cv4_tr_ioof, window_size=200, min_ready=50
    )
    pass_roll_cv4 = cv4_cal["pass_p65"]

    fric_arr = df_prim["friction_r_2t"].to_numpy(dtype=np.float64)
    rt_arr = df_prim["risk_ticks_audit"].to_numpy(dtype=np.float64)

    bucket_specs: Tuple[Tuple[str, np.ndarray], ...] = (
        ("ALL_PRIMARY_GE4_TICKS", rt_arr >= 4.0 - 1e-9),
        ("HIGH_FRICTION_GT_025R_4_TO_8_TICKS", fric_arr > 0.25 + 1e-12),
        ("HEALTHY_FRICTION_LE_025R_GE_8_TICKS", fric_arr <= 0.25 + 1e-12),
        ("FINE_TIER_1_4_TO_8_TICKS", (rt_arr >= 4.0 - 1e-9) & (rt_arr < 8.0 - 1e-9)),
        ("FINE_TIER_2_8_TO_12_TICKS", (rt_arr >= 8.0 - 1e-9) & (rt_arr < 12.0 - 1e-9)),
        ("FINE_TIER_3_12_TO_20_TICKS", (rt_arr >= 12.0 - 1e-9) & (rt_arr < 20.0 - 1e-9)),
        ("FINE_TIER_4_GE_20_TICKS", rt_arr >= 20.0 - 1e-9),
    )

    d03_buckets_cv4: Dict[str, Any] = {}
    d03_buckets_wf: Dict[str, Any] = {}

    for scheme_name, eval_m, p_mask_scheme, dst_dict in (
        ("cv4_purged_2016_2019", np.ones(n_tot, dtype=bool), pass_roll_cv4, d03_buckets_cv4),
        ("rolling_wf_2017_2019", wf_eval_mask, pass_roll_wf, d03_buckets_wf),
    ):
        n_denom_scheme = int(np.sum(eval_m))
        for b_lbl, b_m in bucket_specs:
            m_sub = eval_m & b_m
            b_stat = whole_cluster_paired_bootstrap_filter_delta(
                cids_prim[m_sub],
                yg_prim[m_sub],
                rn_prim[m_sub],
                cap3_1p2[m_sub],
                p_mask_scheme[m_sub],
                gross_r=gr_prim[m_sub],
                n_boot=2000,
                seed=D0_RANDOM_SEED + 303,
            )
            b_stat["pool_share_pct"] = round(100.0 * float(b_stat["n_base"]) / max(1, n_denom_scheme), 4)
            b_stat["neff_w10"] = int(compute_neff_w10(df_prim.loc[m_sub]))
            b_stat["mean_friction_r_2t"] = round(float(np.mean(fric_arr[m_sub])), 6)
            b_stat["filt_mean_friction_r_2t"] = round(
                float(np.mean(fric_arr[m_sub & (p_mask_scheme == 1)])), 6
            )
            dst_dict[b_lbl] = b_stat

            csv_rows.append(
                {
                    "experiment_id": "D0-3",
                    "eval_scheme": scheme_name,
                    "slice_label": b_lbl,
                    "method_variant": "L2_C01_Dual_W200_p65",
                    "n_base": b_stat["n_base"],
                    "n_keep": b_stat["n_keep"],
                    "keep_rate": b_stat["keep_rate"],
                    "keep_rate_dev_pp": round(100.0 * (b_stat["keep_rate"] - 0.65), 4),
                    "auc_s1": "",
                    "auc_prand": "",
                    "delta_auc": "",
                    "base_garbage_rate": b_stat["base_garbage_rate"],
                    "filt_or_comp_garbage_rate": b_stat["filt_garbage_rate"],
                    "delta_garbage_pp": b_stat["delta_garbage_pp"],
                    "base_gross_r": b_stat["base_gross_r"],
                    "filt_gross_r": b_stat["filt_gross_r"],
                    "delta_gross_r": b_stat["delta_gross_r"],
                    "base_net_2t_r": b_stat["base_net_2t_r"],
                    "filt_net_2t_r": b_stat["filt_net_2t_r"],
                    "delta_net_2t_r": b_stat["delta_net_2t_r"],
                    "mean_friction_r_2t": b_stat["mean_friction_r_2t"],
                    "p_value_primary": b_stat["p_net_2t_gt0"],
                    "p_value_two_sided": "",
                    "ci95_low": b_stat["ci95_delta_net_2t_r"][0],
                    "ci95_high": b_stat["ci95_delta_net_2t_r"][1],
                }
            )

    # Whole-cluster bootstrap for net-2t expectancy gap between Healthy (<=0.25R) and High-Friction (>0.25R)
    _, cinv_all = np.unique(cids_prim, return_inverse=True)
    n_cl_all = int(cinv_all.max()) + 1
    m_hi = (fric_arr > 0.25 + 1e-12).astype(np.float64)
    m_lo = (fric_arr <= 0.25 + 1e-12).astype(np.float64)
    pm_cv4_f = (pass_roll_cv4 == 1).astype(np.float64)

    n_hi_c = np.bincount(cinv_all, weights=m_hi, minlength=n_cl_all)
    r_hi_c = np.bincount(cinv_all, weights=m_hi * rn_prim, minlength=n_cl_all)
    n_lo_c = np.bincount(cinv_all, weights=m_lo, minlength=n_cl_all)
    r_lo_c = np.bincount(cinv_all, weights=m_lo * rn_prim, minlength=n_cl_all)

    nk_hi_c = np.bincount(cinv_all, weights=m_hi * pm_cv4_f, minlength=n_cl_all)
    rk_hi_c = np.bincount(cinv_all, weights=m_hi * pm_cv4_f * rn_prim, minlength=n_cl_all)
    nk_lo_c = np.bincount(cinv_all, weights=m_lo * pm_cv4_f, minlength=n_cl_all)
    rk_lo_c = np.bincount(cinv_all, weights=m_lo * pm_cv4_f * rn_prim, minlength=n_cl_all)

    rng_d03 = np.random.default_rng(D0_RANDOM_SEED + 333)
    dr_all = rng_d03.integers(0, n_cl_all, size=(2000, n_cl_all))
    gap_base_boot = (
        np.sum(r_lo_c[dr_all], axis=1) / np.maximum(np.sum(n_lo_c[dr_all], axis=1), 1.0)
        - np.sum(r_hi_c[dr_all], axis=1) / np.maximum(np.sum(n_hi_c[dr_all], axis=1), 1.0)
    )
    gap_filt_boot = (
        np.sum(rk_lo_c[dr_all], axis=1) / np.maximum(np.sum(nk_lo_c[dr_all], axis=1), 1.0)
        - np.sum(rk_hi_c[dr_all], axis=1) / np.maximum(np.sum(nk_hi_c[dr_all], axis=1), 1.0)
    )
    p_d03_gap_base = float((1 + int(np.sum(gap_base_boot <= 0.0))) / 2001.0)
    p_d03_gap_filt = float((1 + int(np.sum(gap_filt_boot <= 0.0))) / 2001.0)

    obs_gap_base = float(
        d03_buckets_cv4["HEALTHY_FRICTION_LE_025R_GE_8_TICKS"]["base_net_2t_r"]
        - d03_buckets_cv4["HIGH_FRICTION_GT_025R_4_TO_8_TICKS"]["base_net_2t_r"]
    )
    obs_gap_filt = float(
        d03_buckets_cv4["HEALTHY_FRICTION_LE_025R_GE_8_TICKS"]["filt_net_2t_r"]
        - d03_buckets_cv4["HIGH_FRICTION_GT_025R_4_TO_8_TICKS"]["filt_net_2t_r"]
    )

    d03_summary: Dict[str, Any] = {
        "ticket_id": "D0-3",
        "budget_tickets": 1,
        "elapsed_sec_d02_d03": round(time.perf_counter() - t0, 2),
        "linear_base_dim_after_pair_state_3state_expansion": len(exp_217_names),
        "cv4_purged_2016_2019_buckets": d03_buckets_cv4,
        "rolling_wf_2017_2019_buckets": d03_buckets_wf,
        "friction_erosion_gap_bootstrap": {
            "healthy_minus_high_friction_base_net_2t_r": round(obs_gap_base, 6),
            "ci95_base_gap_net_2t_r": [round(float(x), 6) for x in np.quantile(gap_base_boot, [0.025, 0.975])],
            "p_healthy_gt_high_friction_base": round(p_d03_gap_base, 6),
            "healthy_minus_high_friction_filt_p65_net_2t_r": round(obs_gap_filt, 6),
            "ci95_filt_gap_net_2t_r": [round(float(x), 6) for x in np.quantile(gap_filt_boot, [0.025, 0.975])],
            "p_healthy_gt_high_friction_filt_p65": round(p_d03_gap_filt, 6),
        },
    }
    return d02_summary, d03_summary, csv_rows


def main() -> int:
    t_start = time.perf_counter()
    for d in ("tables", "evidence", "logs"):
        (WO3_ROOT / d).mkdir(parents=True, exist_ok=True)

    print("[Task A D0] Loading S1 primary evaluation & training META tables (M_D0 = 3)...", flush=True)
    df_c5_all = pd.read_parquet(WO2_ROOT / "features" / "META_pot1_core5_eval_pass_only.parquet")
    if not bool((df_c5_all["is_near_miss"] == 0).all()):
        raise RuntimeError("CORE5_EVAL_CONTAINS_NEAR_MISS")

    all_sig_ts_by_sct: Dict[Tuple[str, str, str], set[int]] = {}
    for r in df_c5_all[["symbol", "contract_id", "tf", "entry_close_ts"]].itertuples(index=False):
        all_sig_ts_by_sct.setdefault((str(r.symbol), str(r.contract_id), str(r.tf)), set()).add(
            int(r.entry_close_ts)
        )

    prim_mask_c5 = (df_c5_all["is_non_overlapping_primary"].to_numpy() == 1)
    df_prim = df_c5_all.loc[prim_mask_c5].copy().reset_index(drop=True)
    del df_c5_all

    df_nm_all = pd.read_parquet(WO2_ROOT / "features" / "META_pot1_d3_nearmiss_train_only.parquet")
    df_nm_prim = df_nm_all.loc[df_nm_all["is_non_overlapping_primary"] == 1].copy().reset_index(drop=True)
    del df_nm_all

    risk_atr60_prim = (
        pd.read_parquet(
            WO2_ROOT / "features" / "X_pot1_core5_eval_pass_only.parquet",
            columns=["risk_atr60_ratio"],
        )["risk_atr60_ratio"]
        .to_numpy(dtype=np.float64)[prim_mask_c5]
    )
    pa.default_memory_pool().release_unused()
    gc.collect()

    assert len(df_prim) == 58846 and len(df_nm_prim) == 5527
    cal = Pre20TradingCalendar()

    print(f"[Task A D0-1] Building paired unconditional P_rand (58,846 rows) & running M149 4-fold probe | RSS={_peak_rss_mb():.1f}MB", flush=True)
    d01_summary, rows_d01 = _run_d0_1_funnel_vs_unconditional(
        df_prim, all_sig_ts_by_sct, risk_atr60_prim, cal
    )
    print(
        f"  [D0-1 Done] AUC(S1_M149)={d01_summary['probe_comparison_cv4_purged_l2_c1']['auc_a']:.4f} "
        f"vs AUC(P_rand)={d01_summary['probe_comparison_cv4_purged_l2_c1']['auc_b']:.4f} "
        f"(Delta={d01_summary['probe_comparison_cv4_purged_l2_c1']['delta_auc']:+.4f}, "
        f"p={d01_summary['probe_comparison_cv4_purged_l2_c1']['p_one_sided_gt0']:.6f}) | RSS={_peak_rss_mb():.1f}MB",
        flush=True,
    )

    print("[Task A D0-2 & D0-3] Running static-vs-W200 rolling calibration & friction erosion diagnostics...", flush=True)
    d02_summary, d03_summary, rows_d02_d03 = _run_d0_2_and_d0_3(df_prim, df_nm_prim)

    # Unified 3-ticket D0 primary p-values registered into `M_S2_total = 15` ledger
    p_d0_1 = float(d01_summary["probe_comparison_cv4_purged_l2_c1"]["p_one_sided_gt0"])
    p_d0_2 = float(d02_summary["drift_stability_bootstrap"]["p_drift_reduction_vs_insample_gt0"])
    p_d0_3 = float(d03_summary["friction_erosion_gap_bootstrap"]["p_healthy_gt_high_friction_base"])

    q_3_d0 = bh_fdr_adjust_with_total_m([p_d0_1, p_d0_2, p_d0_3], m_total=3)
    q_15_interim = bh_fdr_adjust_with_total_m([p_d0_1, p_d0_2, p_d0_3], m_total=15)

    d0_ledger_3 = [
        {
            "ticket_index_in_s2_15": 1,
            "ticket_id": "D0-1_Funnel_vs_Unconditional_PRand",
            "hypothesis": "AUC(S1_M149) > AUC(P_rand) on 4-fold 15d-Embargo OOF",
            "stat_observed": d01_summary["probe_comparison_cv4_purged_l2_c1"]["delta_auc"],
            "p_raw": p_d0_1,
            "q_3_within_d0": round(q_3_d0[0], 6),
            "q_15_interim_conservative": round(q_15_interim[0], 6),
        },
        {
            "ticket_index_in_s2_15": 2,
            "ticket_id": "D0-2_Static_Drift_vs_Causal_Rolling_W200",
            "hypothesis": "Max yearly |keep_rate - 0.65| under Causal_Rolling_W200 < Static_Train_InSample_Q35",
            "stat_observed": d02_summary["drift_stability_bootstrap"]["drift_reduction_pp_vs_static_insample"],
            "p_raw": p_d0_2,
            "q_3_within_d0": round(q_3_d0[1], 6),
            "q_15_interim_conservative": round(q_15_interim[1], 6),
        },
        {
            "ticket_index_in_s2_15": 3,
            "ticket_id": "D0-3_Narrow_Stop_2t_Friction_Erosion",
            "hypothesis": "Mean net_2t_r(Friction_R <= 0.25) > Mean net_2t_r(Friction_R > 0.25)",
            "stat_observed": d03_summary["friction_erosion_gap_bootstrap"][
                "healthy_minus_high_friction_base_net_2t_r"
            ],
            "p_raw": p_d0_3,
            "q_3_within_d0": round(q_3_d0[2], 6),
            "q_15_interim_conservative": round(q_15_interim[2], 6),
        },
    ]

    all_csv_rows = rows_d01 + rows_d02_d03
    df_csv = pd.DataFrame(all_csv_rows)
    csv_fp = WO3_ROOT / "tables" / "task_a_d0_diagnostics.csv"
    df_csv.to_csv(csv_fp, index=False)

    elapsed_tot = round(time.perf_counter() - t_start, 2)
    peak_rss = _peak_rss_mb()
    if peak_rss > 1100.0:
        raise RuntimeError(f"RSS_CAP_EXCEEDED:{peak_rss}>1100.0")

    summary_json: Dict[str, Any] = {
        "work_order_id": "WO-3-S2-S3-20261225",
        "task": "Task_A_D0_Three_Pathology_Quantitative_Diagnostics",
        "executed_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_sec": elapsed_tot,
        "peak_rss_mb": peak_rss,
        "hardware_cap_audit": {
            "pure_cpu": True,
            "gpu_mps_hours": 0.0,
            "rss_cap_mb": 1100.0,
            "rss_within_cap": peak_rss <= 1100.0,
        },
        "scientific_budget_accounting": {
            "M_D0_consumed": 3,
            "M_S2_total_cap": 15,
            "M_S2_remaining_for_Task_C": 12,
            "M_exit_consumed": 0,
            "M1_FullSpectrum_SSL": 0,
            "Outer_2020_2023_K": 0,
            "d0_3_tickets_for_unified_q15": d0_ledger_3,
        },
        "D0_1_funnel_vs_unconditional": d01_summary,
        "D0_2_threshold_drift_vs_w200": d02_summary,
        "D0_3_narrow_stop_friction_erosion": d03_summary,
    }
    json_fp = WO3_ROOT / "evidence" / "task_a_d0_summary.json"
    json_fp.write_text(json.dumps(summary_json, indent=2, ensure_ascii=False), encoding="utf-8")

    print(
        f"[Task A D0] COMPLETE in {elapsed_tot:.2f}s | M_D0=3/15 | CSV rows={len(df_csv)} "
        f"| RSS={peak_rss:.1f}MB <= 1100MB",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
