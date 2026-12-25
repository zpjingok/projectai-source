"""Stage P2 step 2b: ISOLATED read-only scorer (invoked STRICTLY ONCE) for Package 04 / EV16.

Reads ONLY:
  * sealed d_only_local/ev16_outer_forecasts.parquet (SHA-256 verified against forecasts_manifest_ev16.json)
  * sealed u20_mother_pool.parquet & u20_outer_forecasts.parquet (SHA-256 verified)
  * local d_only_local/ev16_bar_panel.parquet & ev16_shock_rows.parquet (for 1..32 post-shock decomposition paths)
Never refits, never rewrites forecasts.

Produces:
  1. evidence/p2_ev16_scores.json          (B = 20,000 paired block bootstrap, ablations, no-clock, LOSO, ambig non-flip, CP-3 m_U=6 Holm)
  2. evidence/ev16_decompositions.json     (3 mandatory tables: first_vs_final, shock_vs_final, path_after_peak + signed-gap conservation + D8_entry>=1.5 AP/pi & Q80 diagnostic)
  3. evidence/ledger_detail_ev16_final.json
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import datetime as dt
import hashlib
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Tuple

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_k] = "1"

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.data import require_repo_root  # noqa: E402
from core_v2.guards import AUDIT_CONTROLLER, install_runtime_audit_hook  # noqa: E402
import ev16_core as ec  # noqa: E402

REPO_ROOT = require_repo_root()
POOL_REL = ec.U20_REL + "/d_only_local/u20_mother_pool.parquet"
U20F_REL = ec.U20_REL + "/d_only_local/u20_outer_forecasts.parquet"
PKG03_FAM_REL = ec.PKG03_REL + "/evidence/family_manifest.json"
_CTX: Dict[str, Any] = {}


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _init(ctx: Dict[str, Any]) -> None:
    _CTX.update(ctx)


def _boot_job(job: Tuple[str, str, str, int]) -> Tuple[str, Dict[str, Any]]:
    from u20_models_np import paired_block_bootstrap_g2_p2
    name, cand, base, seed = job
    c = _CTX
    r = paired_block_bootstrap_g2_p2(
        c["years"], c["y_fp"], c["P"][cand], c["P"][base], c["w"], c["schemes"],
        B=ec.P2_BOOTSTRAP_B, seed=seed, val_years=ec.OUTER_VAL_YEARS,
        active_ovr_classes=ec.ACTIVE_OVR_CLASSES, n_classes=4, m_bonf=ec.FAMILY_M_U,
    )
    r["candidate"] = cand
    r["baseline"] = base
    return name, r


def holm(pvals: Dict[str, float], alpha: float = ec.ALPHA_FAMILY) -> Dict[str, Any]:
    items = sorted(pvals.items(), key=lambda kv: (kv[1], kv[0]))
    m = len(items)
    out = {}
    still = True
    for i, (k, p) in enumerate(items):
        thr = alpha / float(m - i)
        rej = bool(still and p <= thr)
        if not rej:
            still = False
        out[k] = {"p": p, "rank": i + 1, "holm_threshold": thr, "holm_reject": rej, "bonf_threshold": alpha / float(m)}
    return {"m": m, "alpha": alpha, "slots": out}


def _stats_bucket(mask, d32, d8, r32, fb_bar, rec_bar, pk_bar, term, w) -> Dict[str, Any]:
    import numpy as np
    n = int(np.sum(mask))
    if n == 0:
        return {"n": 0}
    d32_m = d32[mask]
    d8_m = d8[mask]
    r32_m = r32[mask]
    fb_m = fb_bar[mask]
    rc_m = rec_bar[mask]
    pk_m = pk_bar[mask]
    tm_m = term[mask]
    w_m = w[mask]
    breached = fb_m > 0
    rec_ok = rc_m > 0
    unrec = rc_m == -1
    return {
        "n": n,
        "w_sum": float(np.sum(w_m)),
        "mean_r_h32": float(np.nanmean(r32_m)),
        "mean_d8_entry": float(np.nanmean(d8_m)),
        "q95_d8_entry": float(np.nanquantile(d8_m, 0.95)),
        "mean_d32": float(np.nanmean(d32_m)),
        "median_d32": float(np.nanmedian(d32_m)),
        "worst5pct_d32_q95": float(np.nanquantile(d32_m, 0.95)),
        "median_peak_bar": float(np.nanmedian(pk_m[pk_m > 0])) if np.any(pk_m > 0) else None,
        "mean_peak_bar": float(np.nanmean(pk_m[pk_m > 0])) if np.any(pk_m > 0) else None,
        "breach_1A_count": int(np.sum(breached)),
        "breach_1A_rate": float(np.mean(breached)),
        "first_breach_bar_median": float(np.median(fb_m[breached])) if np.any(breached) else None,
        "first_breach_bar_mean": float(np.mean(fb_m[breached])) if np.any(breached) else None,
        "recovered_count": int(np.sum(rec_ok)),
        "recovery_bar_median": float(np.median(rc_m[rec_ok])) if np.any(rec_ok) else None,
        "recovery_bar_mean": float(np.mean(rc_m[rec_ok])) if np.any(rec_ok) else None,
        "unrecovered_count": int(np.sum(unrec)),
        "unrecovered_rate_of_breached": float(np.sum(unrec) / np.sum(breached)) if np.any(breached) else None,
        "unrecovered_rate_of_all": float(np.mean(unrec)),
        "term_counts": {"UP": int(np.sum(tm_m == 0)), "FLAT": int(np.sum(tm_m == 1)), "DOWN": int(np.sum(tm_m == 2))},
        "term_rates": {"UP": float(np.mean(tm_m == 0)), "FLAT": float(np.mean(tm_m == 1)), "DOWN": float(np.mean(tm_m == 2))},
    }


def compute_decompositions(
    pool_s, srows_df, panel_df, outer_df, q80_thresholds: Dict[str, Dict[str, float]], w_full_shock,
) -> Dict[str, Any]:
    """Compute all 3 mandatory decomposition tables + signed-gap conservation + D8_entry >= 1.5 AP/pi & Q80 diagnostic."""
    import numpy as np

    # Build fast lookup from (contract_key, bar_idx) -> future 1..32 bar arrays from ev16_bar_panel.parquet
    ck_arr = panel_df["contract_key"].to_numpy(np.int64)
    order = np.argsort(ck_arr, kind="mergesort")
    starts = np.searchsorted(ck_arr[order], np.arange(int(ck_arr.max()) + 1), side="left")
    ends = np.searchsorted(ck_arr[order], np.arange(int(ck_arr.max()) + 1), side="right")
    p_H = panel_df["high"].to_numpy(np.float64)[order]
    p_L = panel_df["low"].to_numpy(np.float64)[order]
    p_C = panel_df["close"].to_numpy(np.float64)[order]
    p_A = panel_df["atr60"].to_numpy(np.float64)[order]

    n_all = len(srows_df)
    fw8_r = np.full(n_all, np.nan, dtype=np.float64)
    first_breach_1a = np.zeros(n_all, dtype=np.int64)
    first_breach_1p5a = np.zeros(n_all, dtype=np.int64)
    post_peak_min_r = np.full(n_all, np.nan, dtype=np.float64)
    post_peak_dd = np.full(n_all, np.nan, dtype=np.float64)
    past_strong_trend = np.zeros(n_all, dtype=bool)

    r_ck = srows_df["contract_key"].to_numpy(np.int64)
    r_bi = srows_df["bar_idx"].to_numpy(np.int64)
    r_sd = srows_df["side"].to_numpy(np.int64)
    r_pkb = pool_s["peak_bar"].to_numpy(np.int64)
    r_pkr = pool_s["peak_r"].to_numpy(np.float64)
    r_comp = pool_s["h32_complete_window"].to_numpy(bool)

    for i in range(n_all):
        ck = int(r_ck[i])
        st_i, en_i = int(starts[ck]), int(ends[ck])
        H_c = p_H[st_i:en_i]
        L_c = p_L[st_i:en_i]
        C_c = p_C[st_i:en_i]
        bi = int(r_bi[i])
        sd = int(r_sd[i])
        sf = float(sd)
        A_i = float(p_A[st_i + bi])
        ct = float(C_c[bi])
        # EV12 causal past 32-bar strong trend: |C_{t-1} - C_{t-33}|/A >= 2.0 and net/path >= 0.5
        if bi >= 33:
            net_pre = abs(float(C_c[bi - 1]) - float(C_c[bi - 33]))
            pth_pre = float(np.sum(np.abs(np.diff(C_c[bi - 33: bi]))))
            if (net_pre / A_i) >= 2.0 and pth_pre > 0.0 and (net_pre / pth_pre) >= 0.5:
                past_strong_trend[i] = True
        rem = (len(C_c) - 1) - bi
        if rem >= 8:
            fw8_r[i] = sf * (float(C_c[bi + 8]) - ct) / A_i
        if r_comp[i] and rem >= 32:
            fut_d = L_c[bi + 1: bi + 33] if sd == 1 else H_c[bi + 1: bi + 33]
            dn32 = sf * (ct - fut_d) / A_i
            b1 = np.flatnonzero(dn32 >= 1.0)
            if b1.size > 0:
                first_breach_1a[i] = int(b1[0]) + 1
            b15 = np.flatnonzero(dn32 >= 1.5)
            if b15.size > 0:
                first_breach_1p5a[i] = int(b15[0]) + 1
            pk_b = int(r_pkb[i])
            if 1 <= pk_b < 32:
                # Bars strictly after peak_bar: offsets pk_b..31 (1-based pk_b+1..32)
                after_d = fut_d[pk_b:32]
                mn_r = float(np.min(sf * (after_d - ct) / A_i))
                post_peak_min_r[i] = mn_r
                post_peak_dd[i] = max(0.0, float(r_pkr[i]) - mn_r)
            elif pk_b == 32:
                post_peak_min_r[i] = float(r_pkr[i])
                post_peak_dd[i] = 0.0

    # Signed-gap conservation check (D1.2 §5 L331) on ALL shock rows with >= 8 bars
    g_gap = pool_s["g_gap"].to_numpy(np.float64)
    h_post = pool_s["h_post_open"].to_numpy(np.float64)
    d8_ent = pool_s["D8_entry"].to_numpy(np.float64)
    fin8 = np.isfinite(g_gap) & np.isfinite(h_post) & np.isfinite(d8_ent)
    clipped_err = np.abs(np.maximum(0.0, g_gap[fin8] + h_post[fin8]) - d8_ent[fin8])
    pos_d8 = fin8 & (d8_ent > 0.0)
    direct_pos_err = np.abs((g_gap[pos_d8] + h_post[pos_d8]) - d8_ent[pos_d8])
    ge15_d8 = fin8 & (d8_ent >= 1.5)
    direct_ge15_err = np.abs((g_gap[ge15_d8] + h_post[ge15_d8]) - d8_ent[ge15_d8])
    gap_conservation = {
        "n_rows_checked_all_fin8": int(np.sum(fin8)),
        "max_abs_err_max0_g_plus_h_vs_D8_entry": float(np.max(clipped_err)) if clipped_err.size else 0.0,
        "n_rows_d8_gt_0": int(np.sum(pos_d8)),
        "max_abs_err_direct_g_plus_h_vs_D8_entry_when_d8_gt_0": float(np.max(direct_pos_err)) if direct_pos_err.size else 0.0,
        "n_rows_d8_ge_1p5": int(np.sum(ge15_d8)),
        "max_abs_err_direct_g_plus_h_vs_D8_entry_when_d8_ge_1p5": float(np.max(direct_ge15_err)) if direct_ge15_err.size else 0.0,
        "pass_lt_1e_12": bool(
            (float(np.max(clipped_err)) < 1e-12)
            and (float(np.max(direct_pos_err)) < 1e-12)
            and (float(np.max(direct_ge15_err)) < 1e-12)
        ),
        "p1_04_overnight_gap_vs_post_open_outer": {},
    }

    def _build_split_tables(split_mask, split_name: str) -> Dict[str, Any]:
        # Separate right-censored vs complete non-straddling within this split
        sc_m = split_mask & pool_s["h32_complete_window"].to_numpy(bool) & (~pool_s["block_32_straddles_fold"].to_numpy(bool))
        rc_m = split_mask & (~pool_s["h32_complete_window"].to_numpy(bool))
        st_m = split_mask & pool_s["h32_complete_window"].to_numpy(bool) & pool_s["block_32_straddles_fold"].to_numpy(bool)

        y_fp = pool_s["y_fp_4state"].to_numpy(np.int64)
        y_tm = pool_s["y_term_3state"].to_numpy(np.int64)
        r32 = pool_s["r_h32"].to_numpy(np.float64)
        d32 = pool_s["D32"].to_numpy(np.float64)
        dd8 = pool_s["DD8_peak"].to_numpy(np.float64)
        pk_r = pool_s["peak_r"].to_numpy(np.float64)
        pk_b = pool_s["peak_bar"].to_numpy(np.int64)
        rec_b = pool_s["recovery_bar"].to_numpy(np.int64)
        d8_sh = srows_df["bar_shock_d8_recomp"].to_numpy(np.float64)
        cpos = srows_df["shock_close_pos"].to_numpy(np.float64)
        fwick = srows_df["shock_fav_wick_atr"].to_numpy(np.float64)

        # ---- Table 1: first_vs_final ----
        fp_names = {0: "CLEAN_ADVANCE", 1: "EARLY_BREAKDOWN", 2: "UNRESOLVED_DRIFT", 3: "AMBIGUOUS_SAME_BAR"}
        fp_x_term = {}
        for c_id, c_nm in fp_names.items():
            fp_x_term[c_nm] = _stats_bucket(sc_m & (y_fp == c_id), d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock)

        fw_bins = {
            "STRONG_CONT_ge_1p0A": sc_m & (fw8_r >= 1.0),
            "MILD_CONT_0_to_1p0A": sc_m & (fw8_r >= 0.0) & (fw8_r < 1.0),
            "MILD_REV_m1p0_to_0": sc_m & (fw8_r > -1.0) & (fw8_r < 0.0),
            "STRONG_REV_le_m1p0A": sc_m & (fw8_r <= -1.0),
        }
        fw_x_term = {}
        for b_nm, b_m in fw_bins.items():
            entry = _stats_bucket(b_m, d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock)
            entry["fp_4state_counts"] = {nm: int(np.sum(b_m & (y_fp == cid))) for cid, nm in fp_names.items()}
            fw_x_term[b_nm] = entry

        # ---- Table 2: shock_vs_final ----
        tiers = {
            "T1_1p5_to_2p0": (d8_sh >= 1.5) & (d8_sh < 2.0),
            "T2_2p0_to_3p0": (d8_sh >= 2.0) & (d8_sh < 3.0),
            "T3_ge_3p0": d8_sh >= 3.0,
        }
        cpos_bins = {
            "CLOSE_STRONG_ge_0p6": cpos >= 0.6,
            "CLOSE_MID_0p0_to_0p6": (cpos >= 0.0) & (cpos < 0.6),
            "CLOSE_FADE_lt_0p0": cpos < 0.0,
        }
        tier_tbl = {}
        tier_x_cpos = {}
        for tn, tm in tiers.items():
            tier_tbl[tn] = _stats_bucket(sc_m & tm, d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock)
            tier_x_cpos[tn] = {}
            for cn, cm in cpos_bins.items():
                tier_x_cpos[tn][cn] = _stats_bucket(sc_m & tm & cm, d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock)

        wick_med = float(np.median(fwick[sc_m])) if np.any(sc_m) else 0.0
        wick_tbl = {
            "LOW_FAV_WICK_le_med": _stats_bucket(sc_m & (fwick <= wick_med), d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
            "HIGH_FAV_WICK_gt_med": _stats_bucket(sc_m & (fwick > wick_med), d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
            "fav_wick_median_atr60": wick_med,
        }

        adverse_tbl = {
            "D8_entry_ge_1p5": _stats_bucket(sc_m & (d8_ent >= 1.5), d32, d8_ent, r32, first_breach_1p5a, rec_b, pk_b, y_tm, w_full_shock),
            "D8_entry_lt_1p5": _stats_bucket(sc_m & (d8_ent < 1.5), d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
            "DD8_peak_ge_1p5_appendix_T08": _stats_bucket(sc_m & (dd8 >= 1.5), d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
            "D8_ge_1p5_AND_term_UP_swept_winner_T07": _stats_bucket(sc_m & (d8_ent >= 1.5) & (y_tm == 0), d32, d8_ent, r32, first_breach_1p5a, rec_b, pk_b, y_tm, w_full_shock),
            "past_strong_trend_subset": {
                "all": _stats_bucket(sc_m & past_strong_trend, d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
                "D8_entry_ge_1p5": _stats_bucket(sc_m & past_strong_trend & (d8_ent >= 1.5), d32, d8_ent, r32, first_breach_1p5a, rec_b, pk_b, y_tm, w_full_shock),
                "D8_entry_lt_1p5": _stats_bucket(sc_m & past_strong_trend & (d8_ent < 1.5), d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
            },
            "p1_04_gap_vs_post_open": {
                "g_gap_ge_1p5_count": int(np.sum(sc_m & (g_gap >= 1.5))),
                "h_post_open_ge_1p5_count": int(np.sum(sc_m & (h_post >= 1.5))),
                "D8_entry_ge_1p5_count": int(np.sum(sc_m & (d8_ent >= 1.5))),
                "g_gap_mean": float(np.nanmean(g_gap[sc_m])),
                "h_post_open_mean": float(np.nanmean(h_post[sc_m])),
            },
        }

        # ---- Table 3: path_after_peak ----
        pk_bins = {
            "peak_bar_1_to_4": sc_m & (pk_b >= 1) & (pk_b <= 4),
            "peak_bar_5_to_8": sc_m & (pk_b >= 5) & (pk_b <= 8),
            "peak_bar_9_to_16": sc_m & (pk_b >= 9) & (pk_b <= 16),
            "peak_bar_17_to_32": sc_m & (pk_b >= 17) & (pk_b <= 32),
        }
        pk_bin_tbl = {k: _stats_bucket(m, d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock) for k, m in pk_bins.items()}

        # 4 evolution regimes (mutually exclusive hierarchical partition + residual so counts sum to 100%)
        m_up_break = sc_m & (pk_r >= 1.0) & (post_peak_min_r < 0.0)
        m_up_pull_above = sc_m & (~m_up_break) & (pk_r >= 1.0) & (post_peak_dd >= 1.0) & (post_peak_min_r >= 0.0)
        m_dn_rec = sc_m & (~m_up_break) & (~m_up_pull_above) & (first_breach_1a > 0) & (rec_b > 0)
        m_dn_unrec = sc_m & (~m_up_break) & (~m_up_pull_above) & (first_breach_1a > 0) & (rec_b == -1)
        m_other = sc_m & (~m_up_break) & (~m_up_pull_above) & (~m_dn_rec) & (~m_dn_unrec)
        # Also non-exclusive overlapping flags for direct D1.2 §5 inspection
        regimes_exclusive = {
            "up_then_break_origin": _stats_bucket(m_up_break, d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
            "up_then_pullback_above_origin": _stats_bucket(m_up_pull_above, d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
            "down_then_recover": _stats_bucket(m_dn_rec, d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
            "down_unrecovered": _stats_bucket(m_dn_unrec, d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
            "other_clean_or_mild": _stats_bucket(m_other, d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
        }
        regimes_marginal = {
            "any_up_ge1A_then_break_origin": _stats_bucket(sc_m & (pk_r >= 1.0) & (post_peak_min_r < 0.0), d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
            "any_up_ge1A_then_pullback_ge1A_above_origin": _stats_bucket(sc_m & (pk_r >= 1.0) & (post_peak_dd >= 1.0) & (post_peak_min_r >= 0.0), d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
            "any_breach_1A_then_recover": _stats_bucket(sc_m & (first_breach_1a > 0) & (rec_b > 0), d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
            "any_breach_1A_unrecovered": _stats_bucket(sc_m & (first_breach_1a > 0) & (rec_b == -1), d32, d8_ent, r32, first_breach_1a, rec_b, pk_b, y_tm, w_full_shock),
        }

        return {
            "split": split_name,
            "denominator_summary": {
                "total_shock_bars_in_split": int(np.sum(split_mask)),
                "scorable_complete_non_straddling": int(np.sum(sc_m)),
                "right_censored_lt32_excluded": int(np.sum(rc_m)),
                "fold_straddling_excluded": int(np.sum(st_m)),
                "right_censored_rate": float(np.sum(rc_m) / max(1, int(np.sum(split_mask)))),
            },
            "first_vs_final": {
                "fp_4state_x_term_3state": fp_x_term,
                "first_wave_8bar_x_term_3state": fw_x_term,
            },
            "shock_vs_final": {
                "shock_intensity_tier_x_term_3state": tier_tbl,
                "shock_tier_x_close_pos_x_term_3state": tier_x_cpos,
                "shock_fav_wick_split_x_term_3state": wick_tbl,
                "adverse_reversal_D8_ge_1p5_x_term_3state": adverse_tbl,
            },
            "path_after_peak": {
                "peak_bar_buckets": pk_bin_tbl,
                "evolution_regimes_exclusive_partition": regimes_exclusive,
                "evolution_regimes_marginal": regimes_marginal,
                "partition_sum_check": int(sum(v["n"] for v in regimes_exclusive.values())) == int(np.sum(sc_m)),
            },
        }

    yrs_all = pool_s["year"].to_numpy(np.int64)
    outer_tables = _build_split_tables(yrs_all >= 2020, "outer_2020_2023")
    train_tables = _build_split_tables(yrs_all <= 2019, "train_2016_2019")
    full_tables = _build_split_tables(np.ones(n_all, dtype=bool), "full_2016_2023")
    gap_conservation["p1_04_overnight_gap_vs_post_open_outer"] = outer_tables["shock_vs_final"]["adverse_reversal_D8_ge_1p5_x_term_3state"]["p1_04_gap_vs_post_open"]

    # ---- D1.2 §5 EV16 D8_entry >= 1.5 AP / pi & Q80 diagnostic (DIAGNOSTIC_ONLY_NO_EXTRA_SLOT) ----
    ou_ru = outer_df["row_uid"].to_numpy(np.int64)
    idx_map = {int(r): i for i, r in enumerate(srows_df["row_uid"].to_numpy(np.int64))}
    ou_pos = np.array([idx_map[int(r)] for r in ou_ru], dtype=np.int64)
    ou_yrs = outer_df["year"].to_numpy(np.int64)
    ou_w = w_full_shock[ou_pos]
    ou_d8 = d8_ent[ou_pos]
    ou_y_d8 = (ou_d8 >= 1.5).astype(np.int64)

    diag_arms = {}
    for tag in ("B_shock_d8_diag", "C_shock_d8_diag"):
        p_arr = outer_df["p_%s_g1" % tag].to_numpy(np.float64)
        per_yr = {}
        ap_ratios, q80_lifts, aps, pis = [], [], [], []
        for vy in ec.OUTER_VAL_YEARS:
            m = ou_yrs == vy
            ym = ou_y_d8[m]
            pm = p_arr[m]
            wm = ou_w[m]
            pi_y = float(np.dot(wm, ym) / np.sum(wm))
            ap_y = float(ec.weighted_ap_grouped_pure(ym.tolist(), pm.tolist(), wm.tolist()))
            ap_pi = ap_y / pi_y if pi_y > 0.0 else float("nan")
            thr = float(q80_thresholds[tag][str(vy)])
            q80_m = pm >= thr
            q80_cov = float(np.sum(wm[q80_m]) / np.sum(wm))
            q80_rate = float(np.dot(wm[q80_m], ym[q80_m]) / np.sum(wm[q80_m])) if np.any(q80_m) else float("nan")
            q80_lift = q80_rate / pi_y if (pi_y > 0.0 and math.isfinite(q80_rate)) else float("nan")
            q80_rec = float(np.dot(wm[q80_m], ym[q80_m]) / np.dot(wm, ym)) if np.dot(wm, ym) > 0.0 else float("nan")
            q80_fp = float(np.dot(wm[q80_m], 1 - ym[q80_m]) / np.dot(wm, 1 - ym)) if np.dot(wm, 1 - ym) > 0.0 else float("nan")
            per_yr[str(vy)] = {
                "n": int(np.sum(m)), "base_rate_pi": pi_y, "ap": ap_y, "ap_over_pi": ap_pi,
                "q80_oof_threshold": thr, "q80_coverage": q80_cov, "q80_adverse_rate": q80_rate,
                "q80_lift_over_pi": q80_lift, "q80_recall": q80_rec, "q80_false_alarm_rate": q80_fp,
            }
            pis.append(pi_y); aps.append(ap_y); ap_ratios.append(ap_pi); q80_lifts.append(q80_lift)
        diag_arms[tag] = {
            "per_year": per_yr,
            "mean_4yr_pi": float(np.mean(pis)),
            "mean_4yr_ap": float(np.mean(aps)),
            "mean_4yr_ap_over_pi": float(np.mean(ap_ratios)),
            "worst_year_ap_over_pi": float(np.min(ap_ratios)),
            "mean_4yr_q80_lift_over_pi": float(np.mean(q80_lifts)),
            "worst_year_q80_lift_over_pi": float(np.min(q80_lifts)),
        }

    c_d = diag_arms["C_shock_d8_diag"]
    b_d = diag_arms["B_shock_d8_diag"]
    d8_diag = {
        "role": "DIAGNOSTIC_ONLY_NO_EXTRA_SLOT",
        "consumes_voting_slot": False,
        "family_m_U_unchanged": ec.FAMILY_M_U,
        "target": "D8_entry >= 1.5 on triggered D8_shock >= 1.5 outer endpoints (2020..2023)",
        "arms": diag_arms,
        "delta_mean_4yr_ap_C_minus_B": c_d["mean_4yr_ap"] - b_d["mean_4yr_ap"],
        "action_handoff_reference_checks": {
            "ap_over_pi_ge_1p25": bool(c_d["mean_4yr_ap_over_pi"] >= 1.25),
            "q80_lift_ge_1p50": bool(c_d["mean_4yr_q80_lift_over_pi"] >= 1.50),
            "ap_beats_B_shock_baseline": bool(c_d["mean_4yr_ap"] > b_d["mean_4yr_ap"]),
            "all_action_handoff_refs_met": bool(
                c_d["mean_4yr_ap_over_pi"] >= 1.25
                and c_d["mean_4yr_q80_lift_over_pi"] >= 1.50
                and c_d["mean_4yr_ap"] > b_d["mean_4yr_ap"]
            ),
        },
    }

    return {
        "schema_version": "EV16_DECOMPOSITIONS_V1",
        "signed_gap_conservation_D1_2_L331": gap_conservation,
        "outer_2020_2023": outer_tables,
        "train_2016_2019": train_tables,
        "full_2016_2023": full_tables,
        "d8_entry_adverse_risk_diagnostic": d8_diag,
    }


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    out_path = SANDBOX_DIR / "evidence/p2_ev16_scores.json"
    if out_path.exists():
        raise SystemExit("REFUSED: isolated scorer already ran once for EV16")
    man = json.loads((SANDBOX_DIR / "evidence/forecasts_manifest_ev16.json").read_text(encoding="utf-8"))
    fpath = REPO_ROOT / man["forecasts_parquet"]["path"]
    if _sha(fpath) != man["forecasts_parquet"]["sha256"]:
        raise SystemExit("forecast SHA mismatch")
    for rel, exp in (
        (POOL_REL, ec.U20_MOTHER_POOL_SHA256),
        (U20F_REL, ec.U20_OUTER_FORECASTS_SHA256),
        (PKG03_FAM_REL, ec.PKG03_FAMILY_MANIFEST_SHA256),
    ):
        if _sha(REPO_ROOT / rel) != exp:
            raise SystemExit("upstream SHA mismatch: " + rel)

    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=ec.SANDBOX_REL, proc_tag="score_p2_isolated_ev16", is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(),
        allowed_metadata_rels=(POOL_REL, U20F_REL, PKG03_FAM_REL),
        allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"),
        allow_subprocess_spawn=True, mode="production",
    )
    import numpy as np
    import pandas as pd
    from u20_models_np import fit_l2_logistic_irls, stratified_4yr_g2_test, weighted_auc_np

    f = pd.read_parquet(fpath)
    srows = pd.read_parquet(SANDBOX_DIR / "d_only_local/ev16_shock_rows.parquet")
    panel = pd.read_parquet(SANDBOX_DIR / "d_only_local/ev16_bar_panel.parquet")
    pool_cols = [
        "row_uid", "year", "symbol", "h32_complete_window", "block_32_straddles_fold",
        "d10_block_32_uid", "sync_30d_block_id", "symbol_30d_block_key",
        "y_fp_4state", "y_term_3state", "r_h32", "D8_entry", "D32", "g_gap", "h_post_open",
        "DD8_peak", "peak_r", "peak_bar", "recovery_bar", "first_hit_bar",
    ]
    pool_all = pd.read_parquet(REPO_ROOT / POOL_REL, columns=pool_cols)
    u20f = pd.read_parquet(REPO_ROOT / U20F_REL)

    # Slice pool to triggered shock rows (4,424) and compute exact shock-subset wave weights
    s_ru = srows["row_uid"].to_numpy(np.int64)
    pool_s = pool_all.set_index("row_uid").loc[s_ru].reset_index()
    b32_s = pool_s["d10_block_32_uid"].to_numpy(np.int64)
    sc_s = pool_s["h32_complete_window"].to_numpy(bool) & (~pool_s["block_32_straddles_fold"].to_numpy(bool))
    uniq_b, inv_b = np.unique(b32_s, return_inverse=True)
    cnt_b = np.bincount(inv_b, weights=sc_s.astype(np.float64), minlength=len(uniq_b))
    w_full_shock = np.where(sc_s, 1.0 / np.maximum(cnt_b[inv_b], 1.0), 0.0)

    # Align outer forecast rows
    ru = f["row_uid"].to_numpy(np.int64)
    idx_map = {int(r): i for i, r in enumerate(s_ru)}
    ou_pos = np.array([idx_map[int(r)] for r in ru], dtype=np.int64)
    w = w_full_shock[ou_pos]
    years = pool_s["year"].to_numpy(np.int64)[ou_pos]
    y_fp = pool_s["y_fp_4state"].to_numpy(np.int64)[ou_pos]
    if not bool(np.all(y_fp >= 0)):
        raise SystemExit("censored outcome inside scored rows")
    _, s30 = np.unique(pool_s["symbol_30d_block_key"].to_numpy()[ou_pos], return_inverse=True)
    schemes = {
        "block_32": b32_s[ou_pos],
        "symbol_x_30d": s30.astype(np.int64),
        "sync_30d": pool_s["sync_30d_block_id"].to_numpy(np.int64)[ou_pos],
    }
    sym = pool_s["symbol"].to_numpy()[ou_pos]

    # Collect probability matrices (4 cols each)
    P: Dict[str, np.ndarray] = {}
    g2_arms = sorted({c[2:].rsplit("_g2_c", 1)[0] for c in f.columns if "_g2_c" in c})
    for arm in g2_arms:
        P[arm] = np.column_stack([f["p_%s_g2_c%d" % (arm, k)].to_numpy(np.float64) for k in range(4)])
    u20m = u20f.set_index("row_uid").loc[ru]
    P["U20_V1_sliced"] = np.column_stack([u20m["p_V1_g2_c%d" % k].to_numpy(np.float64) for k in range(4)])

    # B = 20,000 paired block bootstrap (primary C_shock vs B_shock + pure-D-75 no_clock sensitivity)
    jobs = [
        ("primary_C_shock_vs_B_shock", "C_shock", "B_shock", ec.SEED_ROOT + 401),
        ("no_clock_C_shock_vs_B_shock", "C_shock_no_clock", "B_shock_no_clock", ec.SEED_ROOT + 402),
    ]
    ctx = {"years": years, "y_fp": y_fp, "w": w, "schemes": schemes, "P": P}
    spawn = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=2, mp_context=spawn, initializer=_init, initargs=(ctx,)) as ex:
        boots = dict(ex.map(_boot_job, jobs))

    def g2_an(cand: str, base: str, y_override=None) -> Dict[str, Any]:
        yt = y_fp if y_override is None else y_override
        r = stratified_4yr_g2_test(
            years, yt, P[cand], P[base], w, schemes, val_years=ec.OUTER_VAL_YEARS,
            active_ovr_classes=ec.ACTIVE_OVR_CLASSES, m_bonf=ec.FAMILY_M_U, n_classes=4,
        )
        r["per_class_delta_auc"] = {str(k): v for k, v in r["per_class_delta_auc"].items()}
        rare = {}
        for k in ec.RARE_DISCLOSED_CLASSES:
            ds = []
            for v in ec.OUTER_VAL_YEARS:
                m = years == v
                yc = (yt[m] == k).astype(np.int64)
                ds.append(weighted_auc_np(yc, P[cand][m][:, k], w[m]) - weighted_auc_np(yc, P[base][m][:, k], w[m]))
            rare[str(k)] = {
                "mean_4yr_delta_auc": float(np.nanmean(ds)) if any(math.isfinite(x) for x in ds) else None,
                "per_year": [float(x) if math.isfinite(x) else None for x in ds],
                "n_events": int(np.sum(yt == k)),
            }
        r["rare_classes_disclosed_SUBBRANCH_05"] = rare
        r.update({"candidate": cand, "baseline": base})
        return r

    ablations = {
        "C_shock_vs_B_shock": g2_an("C_shock", "B_shock"),
        "C_shock_5m_only_vs_B_shock": g2_an("C_shock_5m_only", "B_shock"),
        "C_shock_pre_only_vs_B_shock": g2_an("C_shock_pre_only", "B_shock"),
        "C_shock_no_clock_vs_B_shock_no_clock": g2_an("C_shock_no_clock", "B_shock_no_clock"),
        "B_shock_vs_B_shock_no_clock": g2_an("B_shock", "B_shock_no_clock"),
        "C_shock_vs_U20_V1_sliced": g2_an("C_shock", "U20_V1_sliced"),
        "B_shock_vs_U20_V1_sliced": g2_an("B_shock", "U20_V1_sliced"),
    }

    # Ambiguous-same-bar non-flip check (both recodings: 3 -> 0 and 3 -> 1)
    y_amb_clean = np.where(y_fp == 3, 0, y_fp)
    y_amb_break = np.where(y_fp == 3, 1, y_fp)
    an_amb_clean = g2_an("C_shock", "B_shock", y_override=y_amb_clean)
    an_amb_break = g2_an("C_shock", "B_shock", y_override=y_amb_break)

    # LOSO (leave-one-symbol-out, no refit)
    pb = boots["primary_C_shock_vs_B_shock"]
    full_dm = float(pb["point_delta_macro_ovr_auc"])
    loso_per = {}
    for s_nm in sorted(set(sym.tolist())):
        m = sym != s_nm
        ds = []
        for v in ec.OUTER_VAL_YEARS:
            mm = m & (years == v)
            ds.append(float(np.mean([
                weighted_auc_np((y_fp[mm] == k).astype(np.int64), P["C_shock"][mm][:, k], w[mm])
                - weighted_auc_np((y_fp[mm] == k).astype(np.int64), P["B_shock"][mm][:, k], w[mm])
                for k in ec.ACTIVE_OVR_CLASSES
            ])))
        d_val = float(np.mean(ds))
        loso_per[s_nm] = {"delta_without_symbol": d_val, "retention": (d_val / full_dm) if full_dm > 0.0 else None}
    rets = [v["retention"] for v in loso_per.values() if v["retention"] is not None]
    min_ret = min(rets) if (rets and full_dm > 0.0) else None
    loso = {
        "full_delta_macro": full_dm, "per_symbol": loso_per, "min_retention": min_ret,
        "pass_ge_0p60": bool(full_dm > 0.0 and min_ret is not None and min_ret >= ec.LOSO_RETENTION_MIN),
    }

    # 10-bin reliability + calibration slope for active classes [0, 1]
    rel = {}
    for k in (0, 1):
        pk = P["C_shock"][:, k]
        yk = (y_fp == k).astype(np.int64)
        qs = np.quantile(pk, np.linspace(0.0, 1.0, 11))
        bins = np.clip(np.searchsorted(qs, pk, side="right") - 1, 0, 9)
        tab = []
        for bi in range(10):
            m = bins == bi
            tab.append({
                "bin": bi, "w": float(w[m].sum()),
                "mean_pred": float(np.average(pk[m], weights=w[m])) if w[m].sum() > 0 else None,
                "obs_rate": float(np.average(yk[m], weights=w[m])) if w[m].sum() > 0 else None,
            })
        lg = np.log(np.clip(pk, 1e-6, 1.0 - 1e-6) / np.clip(1.0 - pk, 1e-6, 1.0))
        b0, beta = fit_l2_logistic_irls(lg.reshape(-1, 1), yk, w, C=1e6)
        rel["class_%d" % k] = {"ten_bin_reliability": tab, "calibration_slope": float(beta[0]), "calibration_intercept": float(b0)}

    # Slot p-value & G2 gates
    dm = float(pb["point_delta_macro_ovr_auc"])
    bs = float(pb["point_brier_skill_4state"])
    p_slot = float(max(
        pb["conservative_3scheme"]["delta_macro_ovr_auc_max_p_one_sided"],
        pb["conservative_3scheme"]["brier_skill_4state_max_p_one_sided"],
    ))
    amb_non_flip = bool(
        ((an_amb_clean["delta_macro_ovr_auc"] >= 0.0) == (dm >= 0.0))
        and ((an_amb_break["delta_macro_ovr_auc"] >= 0.0) == (dm >= 0.0))
    )
    gates = {
        "delta_macro_ovr_auc_ge_0p020": bool(dm >= ec.G2_DELTA_AUC),
        "brier_skill_ge_0p020": bool(bs >= ec.G2_DELTA_BS),
        "no_active_class_drop_gt_0p010": bool(pb["min_active_class_delta_auc"] >= ec.G2_MIN_CLS_FLOOR),
        "bonferroni_m6_lb_macro_gt_0": bool(pb["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"] > 0.0),
        "bonferroni_m6_lb_brier_gt_0": bool(pb["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"] > 0.0),
        "loso_retention_ge_0p60": loso["pass_ge_0p60"],
        "ambiguous_same_bar_non_flip": amb_non_flip,
    }

    # Complete CP-3 m_U = 6 Holm / Bonferroni table
    pkg03_fam = json.loads((REPO_ROOT / PKG03_FAM_REL).read_text(encoding="utf-8"))
    slot_p_map = {s["card"]: float(s["p_value"]) for s in pkg03_fam["voting_slots"]}
    slot_p_map["EV16"] = p_slot
    hres = holm(slot_p_map)
    all_gates = all(gates.values())
    holm_ok = hres["slots"]["EV16"]["holm_reject"]
    slot_verdict = "G2_SLOT_PASS" if (all_gates and holm_ok) else "G2_SLOT_FAIL"
    final_status = "EV16_PASS_PENDING_REVIEW" if slot_verdict == "G2_SLOT_PASS" else "EV16_FAIL_PENDING_REVIEW"

    # Compute 3 mandatory decompositions + D8_entry diagnostic
    decomp = compute_decompositions(pool_s, srows, panel, f, man["q80_oof_thresholds_by_year"], w_full_shock)
    decomp_path = SANDBOX_DIR / "evidence/ev16_decompositions.json"
    decomp_path.write_text(json.dumps(decomp, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    decomp_sha = _sha(decomp_path)

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    res = {
        "schema_version": "EV16_P2_SCORES_V1",
        "card": "EV16",
        "slot_id": "U_SLOT_04_EV16",
        "scored_once": True,
        "bootstrap_B": ec.P2_BOOTSTRAP_B,
        "outer_scorable_endpoints": int(len(f)),
        "outer_unique_block_32": int(len(np.unique(schemes["block_32"]))),
        "outer_4state_counts": {str(k): int(np.sum(y_fp == k)) for k in range(4)},
        "forecasts_sha256": man["forecasts_parquet"]["sha256"],
        "decompositions_sha256": decomp_sha,
        "bootstraps": boots,
        "ablations": ablations,
        "ambiguous_same_bar_sensitivity": {
            "n_ambiguous_outer": int(np.sum(y_fp == 3)),
            "ambig_as_clean_delta_macro": float(an_amb_clean["delta_macro_ovr_auc"]),
            "ambig_as_breakdown_delta_macro": float(an_amb_break["delta_macro_ovr_auc"]),
            "non_flip": amb_non_flip,
        },
        "loso": loso,
        "reliability": rel,
        "gates": gates,
        "slot_p_value": p_slot,
        "cp3_master_holm_m6": {"p_values": slot_p_map, "holm": hres},
        "slot_verdict": slot_verdict,
        "final_status": final_status,
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "total_cpu_seconds": round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + ruc.ru_utime + ruc.ru_stime, 3),
        "completed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence/file_access_trace.jsonl", append=True)
    res["audit_summary"] = AUDIT_CONTROLLER.summary()
    out_path.write_text(json.dumps(res, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    ssha = _sha(out_path)

    nc_b = boots["no_clock_C_shock_vs_B_shock"]
    key_m = {
        "point_delta_macro_ovr_auc": dm,
        "point_brier_skill": bs,
        "min_active_class_delta_auc": float(pb["min_active_class_delta_auc"]),
        "lb_macro_bonf_m6": float(pb["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"]),
        "lb_brier_bonf_m6": float(pb["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"]),
        "no_clock_delta_macro": float(nc_b["point_delta_macro_ovr_auc"]),
        "no_clock_brier_skill": float(nc_b["point_brier_skill_4state"]),
        "d8_diag_C_ap_over_pi": decomp["d8_entry_adverse_risk_diagnostic"]["arms"]["C_shock_d8_diag"]["mean_4yr_ap_over_pi"],
        "d8_diag_C_q80_lift": decomp["d8_entry_adverse_risk_diagnostic"]["arms"]["C_shock_d8_diag"]["mean_4yr_q80_lift_over_pi"],
    }
    detail = {
        "work_order_id": "CP-3 / 3C / Package 04",
        "card": "EV16",
        "slot_id": "U_SLOT_04_EV16",
        "final_status": final_status,
        "slot_verdict": slot_verdict,
        "slot_p_value": p_slot,
        "gates": gates,
        "key_metrics": key_m,
        "family_m_U": 6,
        "cp3_master_holm_p_values": slot_p_map,
        "p2_bootstrap_B": ec.P2_BOOTSTRAP_B,
        "outer_scorable_endpoints": int(len(f)),
        "outer_unique_block_32": int(len(np.unique(schemes["block_32"]))),
        "forecasts_sha256": man["forecasts_parquet"]["sha256"],
        "p2_scores_sha256": ssha,
        "decompositions_sha256": decomp_sha,
        "mother_pool_sha256": ec.U20_MOTHER_POOL_SHA256,
        "historical_incident": "INC-E01-S2-01",
    }
    (SANDBOX_DIR / "evidence/ledger_detail_ev16_final.json").write_text(json.dumps(detail, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({
            "seq": 5, "stage": "P2_STEP2B_ISOLATED_SCORING_EV16_B20000", "status": final_status,
            "timestamp_utc": res["completed_at_utc"], "wall_seconds": res["wall_seconds"],
            "total_cpu_seconds": res["total_cpu_seconds"], "p2_scores_sha256": ssha, "decompositions_sha256": decomp_sha,
        }, sort_keys=True) + "\n")
    print(json.dumps({
        "card": "EV16", "slot_verdict": slot_verdict, "slot_p": p_slot,
        "gates": gates, "key_metrics": key_m,
        "gap_conservation_pass": decomp["signed_gap_conservation_D1_2_L331"]["pass_lt_1e_12"],
        "wall_seconds": res["wall_seconds"],
    }, indent=2, default=float))


if __name__ == "__main__":
    main()
