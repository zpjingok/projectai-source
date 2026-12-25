"""Stage C Outcome Append (§4.2, §6) & Stage E Success-vs-Failure Matched Counterexamples (§7, §20 Tables 1-2).

Strict boundaries:
- ZERO rerunning or modification of Stage A-D frozen files.
- Outcome labels written ONLY to separate `private_local/causal_opportunity_outcomes_v1_1.parquet`
  bound 1:1 to frozen Pool B primary key (tf, run_id, bar_idx, direction).
- Pre-decision matching uses ONLY price/volatility covariates (zero MA, zero S-seq, zero active/rolloff,
  zero macro M1/M2/M3, zero future fields).
- Exact integer barrier touch for +4/-2 ATR over H=32 from next valid bar open, 100% mirror-symmetric.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.spatial import cKDTree
from scipy.stats import norm

from config import (
    ACTIVE_D10_SYMBOLS_1617,
    COMBO_PRIV_REL,
    CORE_PRIV_REL,
    CUTOFF_TS,
    MAIN_ADV_ATR,
    MAIN_FAV_ATR,
    MAIN_OUTCOME_H,
    MA_PERIODS,
    OUTCOME_HORIZONS,
    TIMEFRAMES,
    VERSION,
    WORK_ORDER,
    YEAR_2017_START_TS,
    safe_round,
    write_json,
)
from data_and_budget_audit import compute_exact_atr60_raw_int, load_d10_tick_table

OUTCOME_NAMES: Tuple[str, ...] = (
    "CENSORED",
    "SUCCESS_FIRST",
    "FAILURE_FIRST",
    "NEITHER",
    "AMBIGUOUS_SAME_BAR",
)
OUT_CENSORED = 0
OUT_SUCCESS = 1
OUT_FAILURE = 2
OUT_NEITHER = 3
OUT_AMBIGUOUS = 4


def _bh_fdr(pvals: np.ndarray) -> np.ndarray:
    """Standard Benjamini-Hochberg adjusted q-values."""
    m = len(pvals)
    if m == 0:
        return np.zeros(0, dtype=np.float64)
    p = np.asarray(pvals, dtype=np.float64)
    p_clean = np.where(np.isfinite(p), np.clip(p, 0.0, 1.0), 1.0)
    order = np.argsort(p_clean, kind="mergesort")
    ranked = p_clean[order]
    q_ranked = ranked * float(m) / np.arange(1, m + 1, dtype=np.float64)
    q_ranked = np.minimum.accumulate(q_ranked[::-1])[::-1]
    q_ranked = np.clip(q_ranked, 0.0, 1.0)
    out = np.empty(m, dtype=np.float64)
    out[order] = q_ranked
    return out


def _refractory_dedup_indices(bar_idxs: np.ndarray, min_gap: int = 32) -> np.ndarray:
    """Greedy refractory deduplication on ascending bar_idxs within one (run_id, direction)."""
    n = len(bar_idxs)
    keep = np.zeros(n, dtype=bool)
    last = -10**9
    for i in range(n):
        b = int(bar_idxs[i])
        if b - last >= min_gap:
            keep[i] = True
            last = b
    return keep


def _load_approved_run_ohlc_for_outcomes(
    repo_root: Path,
    pool_df: pd.DataFrame,
) -> Dict[str, Dict[str, np.ndarray]]:
    """Read approved 2016-2017 OHLC bars (strictly < 1514764800) and align 1:1 to Pool B run_ids."""
    tick_map = load_d10_tick_table(repo_root)
    # Build exact (tf, run_id) -> expected close_ts array from frozen Pool B (direction == +1)
    p_long = pool_df[pool_df["direction"] == 1].sort_values(["tf", "run_id", "bar_idx"])
    expected_ts_by_run: Dict[str, np.ndarray] = {}
    expected_tf_by_run: Dict[str, str] = {}
    for rid, g in p_long.groupby("run_id", sort=False):
        expected_ts_by_run[str(rid)] = g["close_ts"].to_numpy(dtype=np.int64)
        expected_tf_by_run[str(rid)] = str(g["tf"].iat[0])

    # Read 30m gap_break map strictly < CUTOFF_TS for exact parity with intake
    ob_path = repo_root / CORE_PRIV_REL / "pre20_snapshot/observed_bars.parquet"
    ob = pq.read_table(
        ob_path,
        columns=["symbol", "segment_id", "close_ts", "gap_break"],
        filters=[("close_ts", "<", CUTOFF_TS)],
    ).to_pandas()
    ob_gap_map = {
        (str(r.symbol), str(r.segment_id), int(r.close_ts) - 28800): bool(r.gap_break)
        for r in ob.itertuples(index=False)
    }

    run_ohlc: Dict[str, Dict[str, np.ndarray]] = {}
    for tf in TIMEFRAMES:
        p = repo_root / COMBO_PRIV_REL / f"bars_{tf}_1617.parquet"
        df = pq.read_table(
            p,
            columns=["symbol", "segment_id", "open_ts", "close_ts", "open", "high", "low", "close", "is_active"],
        ).to_pandas()
        assert int(df["close_ts"].max()) < CUTOFF_TS
        df = df.sort_values(["symbol", "segment_id", "open_ts"]).reset_index(drop=True)
        seg_act = df.groupby("segment_id")["is_active"].sum()
        zero_segs = set(seg_act[seg_act == 0].index.tolist())
        df = df[~df["segment_id"].isin(zero_segs)].reset_index(drop=True)

        for seg_id, g in df.groupby("segment_id", sort=False):
            g_r = g.reset_index(drop=True)
            sym = str(g_r["symbol"].iat[0])
            tk = tick_map[sym]
            o = g_r["open"].to_numpy(dtype=np.float64)
            h = g_r["high"].to_numpy(dtype=np.float64)
            l = g_r["low"].to_numpy(dtype=np.float64)
            c = g_r["close"].to_numpy(dtype=np.float64)
            cts = g_r["close_ts"].to_numpy(dtype=np.int64)
            is_act = g_r["is_active"].to_numpy(dtype=bool)

            oi = np.rint(o / tk).astype(np.int64)
            hi = np.rint(h / tk).astype(np.int64)
            li = np.rint(l / tk).astype(np.int64)
            ci = np.rint(c / tk).astype(np.int64)
            v_ok = (hi >= li) & (hi >= oi) & (hi >= ci) & (li <= oi) & (li <= ci) & (ci > 0)
            gb = np.zeros(len(g_r), dtype=bool)
            if tf == "30m":
                for k in range(len(g_r)):
                    gb[k] = ob_gap_map.get((sym, str(seg_id), int(cts[k])), False)
            st60, a60 = compute_exact_atr60_raw_int(oi, hi, li, ci, v_ok, gb, tk)
            valid_act = is_act & v_ok & (~gb) & np.isfinite(a60) & (st60 > 0)

            # Also compute strictly causal 20-bar range midpoint position & 1-bar candle geometry for Stage E/F!
            n_g = len(g_r)
            s_hi = pd.Series(hi.astype(np.float64))
            s_lo = pd.Series(li.astype(np.float64))
            hh20 = s_hi.rolling(20, min_periods=20).max().to_numpy(dtype=np.float64)
            ll20 = s_lo.rolling(20, min_periods=20).min().to_numpy(dtype=np.float64)
            mid20 = 0.5 * (hh20 + ll20)
            pos20_ticks = ci.astype(np.float64) - mid20  # signed for long; negate for short!

            # Split contiguous runs matching upstream run_id
            i = 0
            r_seq = 0
            while i < n_g:
                if not valid_act[i]:
                    i += 1
                    continue
                j = i
                while j < n_g and valid_act[j]:
                    j += 1
                rid = f"{tf}|{seg_id}|r{r_seq}"
                assert rid in expected_ts_by_run, f"Unexpected run_id {rid}"
                assert np.array_equal(cts[i:j], expected_ts_by_run[rid]), f"close_ts mismatch on {rid}"
                run_ohlc[rid] = {
                    "o_int": oi[i:j],
                    "h_int": hi[i:j],
                    "l_int": li[i:j],
                    "c_int": ci[i:j],
                    "sum_tr60_int": st60[i:j],
                    "atr60_raw": a60[i:j],
                    "close_ts": cts[i:j],
                    "tick_size": np.array([tk], dtype=np.float64),
                    "pos20_long_atr": ((pos20_ticks[i:j] * tk) / a60[i:j]).astype(np.float32),
                    # Full segment history for causal lookbacks in Stage F
                    "seg_bar_indices": np.arange(i, j, dtype=np.int64),
                    "seg_o_int": oi,
                    "seg_h_int": hi,
                    "seg_l_int": li,
                    "seg_c_int": ci,
                    "seg_valid": v_ok,
                    "seg_gb": gb,
                }
                r_seq += 1
                i = j

    assert len(run_ohlc) == len(expected_ts_by_run), "Not all Pool B runs matched!"
    return run_ohlc


def compute_run_outcomes_exact(
    o_int: np.ndarray,
    h_int: np.ndarray,
    l_int: np.ndarray,
    c_int: np.ndarray,
    sum_tr60_int: np.ndarray,
    close_ts: np.ndarray,
    s: int,
) -> Dict[str, np.ndarray]:
    """Compute exact integer +4/-2 ATR H=32 first-passage & auxiliary H=8/16/32/64 continuous labels for one run & direction.

    100% mirror-symmetric under (O, H, L, C) -> (-O, -L, -H, -C), s -> -s.
    Entry reference P_e = O[t+1]; ATR reference = ATR60_raw[t] = sum_tr60_int[t] / 60 ticks.
    """
    n = len(c_int)
    y_main = np.full(n, OUT_CENSORED, dtype=np.int8)
    fwd_ts_h32 = np.full(n, -1, dtype=np.int64)
    fwd_ts_h64 = np.full(n, -1, dtype=np.int64)

    # Auxiliary continuous outcomes
    mfe = {h: np.full(n, np.nan, dtype=np.float32) for h in OUTCOME_HORIZONS}
    mae = {h: np.full(n, np.nan, dtype=np.float32) for h in OUTCOME_HORIZONS}
    net = {h: np.full(n, np.nan, dtype=np.float32) for h in OUTCOME_HORIZONS}

    # First-passage bar offset (1..64, -1 if not reached within H=64 or censored)
    tt_levels = (2, 4, 6, 8, 12)
    tt = {lv: np.full(n, -1, dtype=np.int16) for lv in tt_levels}
    max_adv_before_4 = np.full(n, np.nan, dtype=np.float32)
    post_4_cont_32 = np.full(n, np.nan, dtype=np.float32)
    post_4_cont_64 = np.full(n, np.nan, dtype=np.float32)
    single_bar_dom_4 = np.zeros(n, dtype=bool)
    gap_dom_4 = np.zeros(n, dtype=bool)

    # Directed arrays: fav_k = s * H (long) or s * L (short); adv_k = s * L (long) or s * H (short)
    # Wait: for s = +1: fav = h_int, adv = l_int, entry = o_int;
    #   favorable excursion = fav - entry = h_int - o_int
    #   adverse excursion   = entry - adv = o_int - l_int
    # For s = -1: fav = -l_int, adv = -h_int, entry = -o_int;
    #   favorable excursion = fav - entry = o_int - l_int
    #   adverse excursion   = entry - adv = h_int - o_int
    if s == 1:
        e_arr = o_int
        fav_arr = h_int
        adv_arr = l_int
        c_dir = c_int
    else:
        e_arr = -o_int
        fav_arr = -l_int
        adv_arr = -h_int
        c_dir = -c_int

    # Bar-to-bar directed close increments and open-gap increments (for single-bar & gap domination)
    bar_move = np.zeros(n, dtype=np.int64)
    gap_move = np.zeros(n, dtype=np.int64)
    if n > 1:
        bar_move[1:] = c_dir[1:] - c_dir[:-1]
        gap_move[1:] = e_arr[1:] - c_dir[:-1]

    # Vectorize across step k = 1 .. 64!
    # At decision bar t, step k corresponds to bar t + k (for t < n - k).
    # First-passage tracking for +4/-2 ATR over k = 1..32
    first_fav4 = np.full(n, 999, dtype=np.int16)
    first_adv2 = np.full(n, 999, dtype=np.int16)
    first_lv = {lv: np.full(n, 999, dtype=np.int16) for lv in tt_levels}

    run_mfe = np.full(n, -1e18, dtype=np.float64)
    run_mae = np.full(n, -1e18, dtype=np.float64)
    run_mae_before4 = np.full(n, 0.0, dtype=np.float64)
    run_max_single_bar = np.zeros(n, dtype=np.int64)
    run_sum_gap_before4 = np.zeros(n, dtype=np.int64)
    post4_peak = np.full(n, -1e18, dtype=np.float64)

    max_k = min(64, n - 1)
    v_f = sum_tr60_int.astype(np.float64) / 60.0  # ATR in ticks

    for k in range(1, max_k + 1):
        m = n - k
        # Valid slice t = 0 .. m-1, target bar t + k = k .. n-1
        pe = e_arr[1 : m + 1] if k == 1 else e_arr[1 : m + 1]  # ALWAYS o_int[t+1]!
        # Wait: for t in 0..m-1, t+1 is in 1..m (length m)!
        fav_diff = fav_arr[k : k + m] - pe   # int64 ticks
        adv_diff = pe - adv_arr[k : k + m]   # int64 ticks
        vt = sum_tr60_int[:m]                # 60 * ATR_t in ticks

        fav_atr = fav_diff.astype(np.float64) / v_f[:m]
        adv_atr = adv_diff.astype(np.float64) / v_f[:m]

        # Running MFE / MAE (clipped >= 0 for standard excursion convention; also exact from entry open)
        run_mfe[:m] = np.maximum(run_mfe[:m], np.maximum(0.0, fav_atr))
        run_mae[:m] = np.maximum(run_mae[:m], np.maximum(0.0, adv_atr))

        # Before reaching +4 ATR diagnostics
        not_hit4 = first_lv[4][:m] == 999
        # Update single-bar & gap accumulators for bars strictly up to and including first +4 hit
        bm_k = bar_move[k : k + m]
        gm_k = gap_move[k : k + m] if k >= 2 else np.zeros(m, dtype=np.int64)
        run_max_single_bar[:m] = np.where(not_hit4, np.maximum(run_max_single_bar[:m], bm_k), run_max_single_bar[:m])
        run_sum_gap_before4[:m] = np.where(not_hit4, run_sum_gap_before4[:m] + gm_k, run_sum_gap_before4[:m])

        # Exact integer first-passage checks for 2, 4, 6, 8, 12 ATR
        for lv in tt_levels:
            hit = (first_lv[lv][:m] == 999) & (fav_diff * 60 >= lv * vt)
            first_lv[lv][:m] = np.where(hit, k, first_lv[lv][:m])

        # Track max adverse BEFORE hitting +4 ATR (note: if +4 hit at bar k, include adv up to k-1 cleanly)
        still_not4 = first_lv[4][:m] == 999
        run_mae_before4[:m] = np.where(still_not4, np.maximum(run_mae_before4[:m], np.maximum(0.0, adv_atr)), run_mae_before4[:m])

        # Post-+4 continuation (bars strictly after first +4 hit)
        already_hit4 = first_lv[4][:m] < k
        post4_peak[:m] = np.where(already_hit4, np.maximum(post4_peak[:m], fav_atr), post4_peak[:m])

        if k <= MAIN_OUTCOME_H:
            hit_f4 = (first_fav4[:m] == 999) & (fav_diff * 60 >= int(round(MAIN_FAV_ATR)) * vt)
            hit_a2 = (first_adv2[:m] == 999) & (adv_diff * 60 >= int(round(MAIN_ADV_ATR)) * vt)
            first_fav4[:m] = np.where(hit_f4, k, first_fav4[:m])
            first_adv2[:m] = np.where(hit_a2, k, first_adv2[:m])

        if k in OUTCOME_HORIZONS:
            ok_ts = close_ts[k : k + m] < CUTOFF_TS
            c_net = (c_dir[k : k + m] - pe).astype(np.float64) / v_f[:m]
            mfe[k][:m] = np.where(ok_ts, run_mfe[:m], np.nan).astype(np.float32)
            mae[k][:m] = np.where(ok_ts, run_mae[:m], np.nan).astype(np.float32)
            net[k][:m] = np.where(ok_ts, c_net, np.nan).astype(np.float32)

            if k == 32:
                fwd_ts_h32[:m] = np.where(ok_ts, close_ts[k : k + m], -1)
                f4 = first_fav4[:m]
                a2 = first_adv2[:m]
                st_arr = np.full(m, OUT_CENSORED, dtype=np.int8)
                st_arr[ok_ts & (f4 == 999) & (a2 == 999)] = OUT_NEITHER
                st_arr[ok_ts & (f4 < a2)] = OUT_SUCCESS
                st_arr[ok_ts & (a2 < f4)] = OUT_FAILURE
                st_arr[ok_ts & (f4 == a2) & (f4 < 999)] = OUT_AMBIGUOUS
                y_main[:m] = st_arr

                hit4_32 = ok_ts & (first_lv[4][:m] <= 32)
                max_adv_before_4[:m] = np.where(hit4_32, run_mae_before4[:m], np.nan).astype(np.float32)
                post_4_cont_32[:m] = np.where(hit4_32 & (post4_peak[:m] > -1e17), np.maximum(0.0, post4_peak[:m] - 4.0), np.where(hit4_32, 0.0, np.nan)).astype(np.float32)
                single_bar_dom_4[:m] = hit4_32 & (run_max_single_bar[:m] * 60 >= 2 * vt)  # single bar >= 2.0 ATR (50% of 4 ATR)
                gap_dom_4[:m] = hit4_32 & (run_sum_gap_before4[:m] * 60 >= 2 * vt)

            if k == 64:
                fwd_ts_h64[:m] = np.where(ok_ts, close_ts[k : k + m], -1)
                for lv in tt_levels:
                    tt[lv][:m] = np.where(ok_ts & (first_lv[lv][:m] <= 64), first_lv[lv][:m], -1).astype(np.int16)
                hit4_64 = ok_ts & (first_lv[4][:m] <= 64)
                post_4_cont_64[:m] = np.where(hit4_64 & (post4_peak[:m] > -1e17), np.maximum(0.0, post4_peak[:m] - 4.0), np.where(hit4_64, 0.0, np.nan)).astype(np.float32)

    return {
        "y_main_h32": y_main,
        "fwd_close_ts_h32": fwd_ts_h32,
        "fwd_close_ts_h64": fwd_ts_h64,
        "mfe_atr_h8": mfe[8],
        "mae_atr_h8": mae[8],
        "net_atr_h8": net[8],
        "mfe_atr_h16": mfe[16],
        "mae_atr_h16": mae[16],
        "net_atr_h16": net[16],
        "mfe_atr_h32": mfe[32],
        "mae_atr_h32": mae[32],
        "net_atr_h32": net[32],
        "mfe_atr_h64": mfe[64],
        "mae_atr_h64": mae[64],
        "net_atr_h64": net[64],
        "time_to_2atr": tt[2],
        "time_to_4atr": tt[4],
        "time_to_6atr": tt[6],
        "time_to_8atr": tt[8],
        "time_to_12atr": tt[12],
        "max_adv_before_4atr": max_adv_before_4,
        "post_4atr_cont_h32": post_4_cont_32,
        "post_4atr_cont_h64": post_4_cont_64,
        "single_bar_dom_4atr": single_bar_dom_4,
        "gap_dom_4atr": gap_dom_4,
    }


def _assign_natural_wave_ids(pool_df: pd.DataFrame, leg_inv: pd.DataFrame) -> np.ndarray:
    """Map each Pool B row to its enclosing W1-L natural wave_id (for same-wave anti-self-matching & wave clustering)."""
    w1l = leg_inv[leg_inv["scale_name"] == "W1-L"][["run_id", "start_extreme_at", "end_extreme_at", "wave_id"]]
    # Group W1-L intervals per run_id (sorted by start_extreme_at)
    w1l_by_run: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    for rid, g in w1l.groupby("run_id", sort=False):
        gs = g.sort_values("start_extreme_at")
        w1l_by_run[str(rid)] = (
            gs["start_extreme_at"].to_numpy(dtype=np.int64),
            gs["end_extreme_at"].to_numpy(dtype=np.int64),
            gs["wave_id"].astype(str).to_numpy(),
        )

    out_wid = np.full(len(pool_df), "NONE", dtype=object)
    bar_arr = pool_df["bar_idx"].to_numpy(dtype=np.int64)
    for rid, idx_arr in pool_df.groupby("run_id", sort=False).indices.items():
        idx = np.asarray(idx_arr, dtype=np.int64)
        rec = w1l_by_run.get(str(rid))
        if rec is None:
            continue
        starts, ends, wids = rec
        b = bar_arr[idx]
        pos = np.searchsorted(starts, b, side="right") - 1
        ok = (pos >= 0) & (b <= ends[np.maximum(pos, 0)])
        out_wid[idx[ok]] = wids[pos[ok]]
    return out_wid


def run_stage_c_outcome_append_and_stage_e(
    repo_root: Path,
    card_dir: Path,
) -> Tuple[pd.DataFrame, Dict[str, Dict[str, np.ndarray]], Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Append causal_opportunity_outcomes_v1_1.parquet (strictly separate from blind Pool B),
    build §20 Table 1 pool base rates, run Stage E matched counterexamples & dynamic feature differences.
    """
    priv = card_dir / "private_local"
    pool_df = pq.read_table(priv / "causal_opportunity_pool.parquet").to_pandas()
    leg_inv = pq.read_table(priv / "local_leg_inventory.parquet").to_pandas()
    run_ohlc = _load_approved_run_ohlc_for_outcomes(repo_root, pool_df)

    n_pool = len(pool_df)
    # Preallocate outcome table aligned 1:1 with pool_df row order!
    out_cols: Dict[str, np.ndarray] = {
        "y_main_h32": np.full(n_pool, OUT_CENSORED, dtype=np.int8),
        "fwd_close_ts_h32": np.full(n_pool, -1, dtype=np.int64),
        "fwd_close_ts_h64": np.full(n_pool, -1, dtype=np.int64),
        "mfe_atr_h8": np.full(n_pool, np.nan, dtype=np.float32),
        "mae_atr_h8": np.full(n_pool, np.nan, dtype=np.float32),
        "net_atr_h8": np.full(n_pool, np.nan, dtype=np.float32),
        "mfe_atr_h16": np.full(n_pool, np.nan, dtype=np.float32),
        "mae_atr_h16": np.full(n_pool, np.nan, dtype=np.float32),
        "net_atr_h16": np.full(n_pool, np.nan, dtype=np.float32),
        "mfe_atr_h32": np.full(n_pool, np.nan, dtype=np.float32),
        "mae_atr_h32": np.full(n_pool, np.nan, dtype=np.float32),
        "net_atr_h32": np.full(n_pool, np.nan, dtype=np.float32),
        "mfe_atr_h64": np.full(n_pool, np.nan, dtype=np.float32),
        "mae_atr_h64": np.full(n_pool, np.nan, dtype=np.float32),
        "net_atr_h64": np.full(n_pool, np.nan, dtype=np.float32),
        "time_to_2atr": np.full(n_pool, -1, dtype=np.int16),
        "time_to_4atr": np.full(n_pool, -1, dtype=np.int16),
        "time_to_6atr": np.full(n_pool, -1, dtype=np.int16),
        "time_to_8atr": np.full(n_pool, -1, dtype=np.int16),
        "time_to_12atr": np.full(n_pool, -1, dtype=np.int16),
        "max_adv_before_4atr": np.full(n_pool, np.nan, dtype=np.float32),
        "post_4atr_cont_h32": np.full(n_pool, np.nan, dtype=np.float32),
        "post_4atr_cont_h64": np.full(n_pool, np.nan, dtype=np.float32),
        "single_bar_dom_4atr": np.zeros(n_pool, dtype=bool),
        "gap_dom_4atr": np.zeros(n_pool, dtype=bool),
        "indep_t0_h32": np.zeros(n_pool, dtype=bool),
        "indep_t1_h32": np.zeros(n_pool, dtype=bool),
        "indep_t2_h32": np.zeros(n_pool, dtype=bool),
        "indep_t12_h32": np.zeros(n_pool, dtype=bool),
    }

    t1_arr = pool_df["t1_price_dir_confirm"].to_numpy(dtype=bool)
    t2_arr = pool_df["t2_local_struct_confirm"].to_numpy(dtype=bool)
    bar_arr = pool_df["bar_idx"].to_numpy(dtype=np.int64)

    for (rid, s), idx_arr in pool_df.groupby(["run_id", "direction"], sort=False).indices.items():
        idx = np.asarray(idx_arr, dtype=np.int64)
        # Ensure ascending bar_idx
        b_sub = bar_arr[idx]
        if not np.all(np.diff(b_sub) > 0):
            ord_i = np.argsort(b_sub, kind="mergesort")
            idx = idx[ord_i]
            b_sub = b_sub[ord_i]
        ro = run_ohlc[str(rid)]
        res = compute_run_outcomes_exact(
            ro["o_int"], ro["h_int"], ro["l_int"], ro["c_int"],
            ro["sum_tr60_int"], ro["close_ts"], int(s),
        )
        for k, arr in res.items():
            out_cols[k][idx] = arr[b_sub]

        # Independent opportunity deduplication (greedy 32-bar refractory per (run_id, direction))
        out_cols["indep_t0_h32"][idx[_refractory_dedup_indices(b_sub, 32)]] = True
        m_t1 = t1_arr[idx]
        if np.any(m_t1):
            out_cols["indep_t1_h32"][idx[m_t1][_refractory_dedup_indices(b_sub[m_t1], 32)]] = True
        m_t2 = t2_arr[idx]
        if np.any(m_t2):
            out_cols["indep_t2_h32"][idx[m_t2][_refractory_dedup_indices(b_sub[m_t2], 32)]] = True
        m_t12 = m_t1 | m_t2
        if np.any(m_t12):
            out_cols["indep_t12_h32"][idx[m_t12][_refractory_dedup_indices(b_sub[m_t12], 32)]] = True

    # Strict cross-year embargo flags (2016 maturity MUST end < 2017-01-01 UTC; 2017 maturity < 2018-01-01 UTC)
    yr_arr = pool_df["year_utc"].to_numpy(dtype=np.int16)
    f32 = out_cols["fwd_close_ts_h32"]
    f64 = out_cols["fwd_close_ts_h64"]
    split_h32 = np.full(n_pool, "CENSORED_OR_EMBARGO", dtype=object)
    split_h32[(yr_arr == 2016) & (f32 > 0) & (f32 < YEAR_2017_START_TS)] = "TRAIN_2016"
    split_h32[(yr_arr == 2017) & (f32 > 0) & (f32 < CUTOFF_TS)] = "TRANSFER_2017"
    split_h32[(yr_arr == 2016) & (f32 >= YEAR_2017_START_TS)] = "EMBARGO_CROSS_YEAR"

    # Verify zero < CUTOFF_TS leakage
    pos_f32 = f32[f32 > 0]
    pos_f64 = f64[f64 > 0]
    assert int(pos_f32.max()) < CUTOFF_TS and int(pos_f64.max()) < CUTOFF_TS

    # Map enclosing natural W1-L wave_id (descriptive tag Z for same-wave exclusion & clustering)
    w1l_wid = _assign_natural_wave_ids(pool_df, leg_inv)

    outcomes_df = pd.DataFrame({
        "tf": pool_df["tf"].astype(str),
        "symbol": pool_df["symbol"].astype(str),
        "run_id": pool_df["run_id"].astype(str),
        "bar_idx": pool_df["bar_idx"].to_numpy(dtype=np.int32),
        "close_ts": pool_df["close_ts"].to_numpy(dtype=np.int64),
        "year_utc": yr_arr,
        "direction": pool_df["direction"].to_numpy(dtype=np.int8),
        "w1l_wave_id": w1l_wid,
        "split_h32": split_h32,
        **out_cols,
    })
    outcomes_df.to_parquet(priv / "causal_opportunity_outcomes_v1_1.parquet", index=False)

    # --- Build §20 Table 1 Outcome Census (T0 / T1 / T2, both raw & independent H=32 deduplicated!) ---
    def _outcome_stats(mask: np.ndarray) -> Dict[str, Any]:
        y = out_cols["y_main_h32"][mask]
        n_all = int(len(y))
        n_cen = int(np.sum(y == OUT_CENSORED))
        n_suc = int(np.sum(y == OUT_SUCCESS))
        n_fai = int(np.sum(y == OUT_FAILURE))
        n_nei = int(np.sum(y == OUT_NEITHER))
        n_amb = int(np.sum(y == OUT_AMBIGUOUS))
        n_unc = n_all - n_cen
        n_dec = n_suc + n_fai
        # Conservative bound: AMBIGUOUS -> FAILURE; Optimistic bound: AMBIGUOUS -> SUCCESS
        cons_full = n_suc / float(max(n_unc, 1))
        opt_full = (n_suc + n_amb) / float(max(n_unc, 1))
        cons_dec = n_suc / float(max(n_dec + n_amb, 1))
        opt_dec = (n_suc + n_amb) / float(max(n_dec + n_amb, 1))
        m_suc = mask & (out_cols["y_main_h32"] == OUT_SUCCESS)
        return {
            "total_slots": n_all,
            "uncensored_n": n_unc,
            "censored_n": n_cen,
            "censored_rate": round(n_cen / float(max(n_all, 1)), 6),
            "success_first_n": n_suc,
            "failure_first_n": n_fai,
            "neither_n": n_nei,
            "ambiguous_same_bar_n": n_amb,
            "decided_n": n_dec,
            "base_rate_full_conservative": round(cons_full, 6),
            "base_rate_full_optimistic": round(opt_full, 6),
            "base_rate_decided_conservative": round(cons_dec, 6),
            "base_rate_decided_optimistic": round(opt_dec, 6),
            "neither_rate_of_uncensored": round(n_nei / float(max(n_unc, 1)), 6),
            "ambiguous_rate_of_uncensored": round(n_amb / float(max(n_unc, 1)), 6),
            "mfe_h32_mean": safe_round(np.nanmean(out_cols["mfe_atr_h32"][mask]), 4) if n_unc else None,
            "mae_h32_mean": safe_round(np.nanmean(out_cols["mae_atr_h32"][mask]), 4) if n_unc else None,
            "net_h32_mean": safe_round(np.nanmean(out_cols["net_atr_h32"][mask]), 4) if n_unc else None,
            "succ_max_adv_before_4atr_p50": safe_round(np.nanmedian(out_cols["max_adv_before_4atr"][m_suc]), 4) if n_suc else None,
            "succ_time_to_4atr_p50": safe_round(np.median(out_cols["time_to_4atr"][m_suc & (out_cols["time_to_4atr"] > 0)]), 2) if n_suc else None,
            "succ_post_4atr_cont_h32_p50": safe_round(np.nanmedian(out_cols["post_4atr_cont_h32"][m_suc]), 4) if n_suc else None,
            "succ_single_bar_dom_rate": round(float(np.mean(out_cols["single_bar_dom_4atr"][m_suc])), 6) if n_suc else None,
            "succ_gap_dom_rate": round(float(np.mean(out_cols["gap_dom_4atr"][m_suc])), 6) if n_suc else None,
        }

    tf_col = pool_df["tf"].astype(str).to_numpy()
    outcome_census: Dict[str, Any] = {
        "schema_version": "D13_CAUSAL_OUTCOME_CENSUS_V1_1",
        "work_order": WORK_ORDER,
        "revision": "V1.1-RESUME",
        "main_label_spec": "Next valid bar open entry, ATR60_raw(t), H=32, +4 ATR vs -2 ATR first-passage",
        "embargo_summary": {
            "train_2016_h32": int(np.sum(split_h32 == "TRAIN_2016")),
            "transfer_2017_h32": int(np.sum(split_h32 == "TRANSFER_2017")),
            "embargo_cross_year_dropped_h32": int(np.sum(split_h32 == "EMBARGO_CROSS_YEAR")),
            "censored_h32": int(np.sum(split_h32 == "CENSORED_OR_EMBARGO")),
            "max_fwd_close_ts_h32": int(pos_f32.max()),
            "max_fwd_close_ts_h64": int(pos_f64.max()),
        },
        "by_anchor_independent_h32": {},
        "by_anchor_all_raw_slots": {},
        "auxiliary_continuous_h8_16_32_64_t12_indep": {},
    }
    ind12 = out_cols["indep_t12_h32"]
    for h_val in OUTCOME_HORIZONS:
        mfe_h = out_cols[f"mfe_atr_h{h_val}"]
        mae_h = out_cols[f"mae_atr_h{h_val}"]
        net_h = out_cols[f"net_atr_h{h_val}"]
        ok_h = ind12 & np.isfinite(mfe_h) & np.isfinite(mae_h) & np.isfinite(net_h)
        n_ok = int(np.sum(ok_h))
        outcome_census["auxiliary_continuous_h8_16_32_64_t12_indep"][f"H{h_val}"] = {
            "n": n_ok,
            "mfe_mean": safe_round(np.mean(mfe_h[ok_h]), 4) if n_ok else None,
            "mfe_p50": safe_round(np.median(mfe_h[ok_h]), 4) if n_ok else None,
            "mae_mean": safe_round(np.mean(mae_h[ok_h]), 4) if n_ok else None,
            "mae_p50": safe_round(np.median(mae_h[ok_h]), 4) if n_ok else None,
            "net_mean": safe_round(np.mean(net_h[ok_h]), 4) if n_ok else None,
            "reach_2atr_rate": round(float(np.mean(mfe_h[ok_h] >= 2.0)), 6) if n_ok else None,
            "reach_4atr_rate": round(float(np.mean(mfe_h[ok_h] >= 4.0)), 6) if n_ok else None,
            "reach_6atr_rate": round(float(np.mean(mfe_h[ok_h] >= 6.0)), 6) if n_ok else None,
            "reach_8atr_rate": round(float(np.mean(mfe_h[ok_h] >= 8.0)), 6) if n_ok else None,
            "reach_12atr_rate": round(float(np.mean(mfe_h[ok_h] >= 12.0)), 6) if n_ok else None,
        }
    for aname, ind_col, raw_mask in (
        ("T0_ALL_BARS", "indep_t0_h32", np.ones(n_pool, dtype=bool)),
        ("T1_PRICE_DIRECTION_CONFIRM", "indep_t1_h32", t1_arr),
        ("T2_LOCAL_STRUCTURE_CONFIRM", "indep_t2_h32", t2_arr),
        ("T1_OR_T2_COMBINED", "indep_t12_h32", t1_arr | t2_arr),
    ):
        ind_m = out_cols[ind_col]
        outcome_census["by_anchor_independent_h32"][aname] = {
            "pooled_4tf": _outcome_stats(ind_m),
            "by_tf": {tf: _outcome_stats(ind_m & (tf_col == tf)) for tf in TIMEFRAMES},
        }
        outcome_census["by_anchor_all_raw_slots"][aname] = {
            "pooled_4tf": _outcome_stats(raw_mask),
            "by_tf": {tf: _outcome_stats(raw_mask & (tf_col == tf)) for tf in TIMEFRAMES},
        }

    # --- Stage E (§7): Automatic <=3:1 Success vs Similar Failure Matching ---
    # Derive strictly causal pre-decision price_pos20_atr (signed by direction) from approved OHLC!
    pos20_signed = np.full(n_pool, np.nan, dtype=np.float32)
    for (rid, s), idx_arr in pool_df.groupby(["run_id", "direction"], sort=False).indices.items():
        idx = np.asarray(idx_arr, dtype=np.int64)
        b_sub = bar_arr[idx]
        p20 = run_ohlc[str(rid)]["pos20_long_atr"][b_sub]
        pos20_signed[idx] = float(s) * p20

    match_cov_cols = ["atr60_pct_rank", "price_adv20_atr", "price_pb20_atr", "price_er20", "price_pos20_atr"]
    cov_mat = np.column_stack([
        pool_df["atr60_pct_rank"].to_numpy(dtype=np.float64),
        pool_df["price_adv20_atr"].to_numpy(dtype=np.float64),
        pool_df["price_pb20_atr"].to_numpy(dtype=np.float64),
        pool_df["price_er20"].to_numpy(dtype=np.float64),
        pos20_signed.astype(np.float64),
    ])
    cov_finite = np.all(np.isfinite(cov_mat), axis=1)

    # Match on independent T1 and independent T2 (distinct strata: anchor_type in {T1, T2}, tf, symbol, direction)
    # Using independent successes (indep_t1_h32 / indep_t2_h32) matched against up to 3 nearest failures
    # from the same (tf, symbol, direction, anchor_type) with |bar_idx_fail - bar_idx_succ| > 32 if same run_id
    # AND distinct w1l_wave_id AND standardized Euclidean distance <= 0.55 SD (caliper).
    CALIPER_SD = 0.55
    MAX_CONTROLS = 3

    matched_rows: List[Dict[str, Any]] = []
    unmatched_succ = 0
    total_elig_succ = 0
    succ_idxs_all: List[int] = []
    fail_idxs_all: List[int] = []
    pre_succ_idxs: List[int] = []
    pre_fail_idxs: List[int] = []
    pair_id_seq = 0

    sym_col = pool_df["symbol"].astype(str).to_numpy()
    rid_col = pool_df["run_id"].astype(str).to_numpy()
    dir_col = pool_df["direction"].to_numpy(dtype=np.int8)
    y_col = out_cols["y_main_h32"]

    for anchor_lbl, ind_flag, raw_flag in (
        ("T1_PRICE_DIR", out_cols["indep_t1_h32"], t1_arr),
        ("T2_LOCAL_STRUCT", out_cols["indep_t2_h32"], t2_arr),
    ):
        for tf in TIMEFRAMES:
            for sym in ACTIVE_D10_SYMBOLS_1617:
                for s in (1, -1):
                    base = (tf_col == tf) & (sym_col == sym) & (dir_col == s) & cov_finite
                    s_idx = np.flatnonzero(base & ind_flag & (y_col == OUT_SUCCESS))
                    # Allow any uncensored failure with the same anchor_type as candidate control pool,
                    # enforcing non-overlap among chosen controls and with the target success!
                    f_idx = np.flatnonzero(base & raw_flag & (y_col == OUT_FAILURE))
                    if len(s_idx) == 0:
                        continue
                    total_elig_succ += len(s_idx)
                    pre_succ_idxs.extend(s_idx.tolist())
                    pre_fail_idxs.extend(f_idx.tolist())
                    if len(f_idx) == 0:
                        unmatched_succ += len(s_idx)
                        continue

                    # Standardize strictly within stratum using pooled (s_idx U f_idx) mean/std
                    both = np.concatenate([s_idx, f_idx])
                    mu = np.mean(cov_mat[both], axis=0)
                    sd = np.std(cov_mat[both], axis=0)
                    sd = np.where(sd > 1e-9, sd, 1.0)
                    z_s = (cov_mat[s_idx] - mu) / sd
                    z_f = (cov_mat[f_idx] - mu) / sd

                    tree = cKDTree(z_f)
                    k_query = min(len(f_idx), 25)
                    dists, nn_pos = tree.query(z_s, k=k_query)
                    if k_query == 1:
                        dists = dists[:, None]
                        nn_pos = nn_pos[:, None]

                    for si_loc in range(len(s_idx)):
                        gi = int(s_idx[si_loc])
                        s_rid = rid_col[gi]
                        s_bar = int(bar_arr[gi])
                        s_wid = w1l_wid[gi]
                        picked: List[Tuple[int, float]] = []
                        picked_rids_bars: List[Tuple[str, int]] = []

                        for rank in range(k_query):
                            d_val = float(dists[si_loc, rank])
                            if not math.isfinite(d_val) or d_val > CALIPER_SD:
                                break
                            fi = int(f_idx[int(nn_pos[si_loc, rank])])
                            f_rid = rid_col[fi]
                            f_bar = int(bar_arr[fi])
                            f_wid = w1l_wid[fi]
                            # Hard anti-overlap & distinct natural-wave constraints
                            if f_rid == s_rid and abs(f_bar - s_bar) <= 32:
                                continue
                            if s_wid != "NONE" and f_wid == s_wid:
                                continue
                            # Also prevent picking two overlapping failures for the same success
                            if any(pr == f_rid and abs(pb - f_bar) <= 32 for pr, pb in picked_rids_bars):
                                continue
                            picked.append((fi, d_val))
                            picked_rids_bars.append((f_rid, f_bar))
                            if len(picked) >= MAX_CONTROLS:
                                break

                        if not picked:
                            unmatched_succ += 1
                            continue

                        pair_id_seq += 1
                        w_ctrl = 1.0 / float(len(picked))
                        succ_idxs_all.append(gi)
                        matched_rows.append({
                            "pair_id": pair_id_seq,
                            "role": "SUCCESS",
                            "match_weight": 1.0,
                            "match_dist_sd": 0.0,
                            "n_controls_matched": len(picked),
                            "anchor_type": anchor_lbl,
                            "pool_row_idx": gi,
                            "tf": tf,
                            "symbol": sym,
                            "run_id": s_rid,
                            "bar_idx": s_bar,
                            "close_ts": int(pool_df["close_ts"].iat[gi]),
                            "year_utc": int(yr_arr[gi]),
                            "direction": s,
                            "w1l_wave_id": s_wid,
                        })
                        for fi, d_val in picked:
                            fail_idxs_all.append(fi)
                            matched_rows.append({
                                "pair_id": pair_id_seq,
                                "role": "FAILURE",
                                "match_weight": w_ctrl,
                                "match_dist_sd": round(d_val, 6),
                                "n_controls_matched": len(picked),
                                "anchor_type": anchor_lbl,
                                "pool_row_idx": fi,
                                "tf": tf,
                                "symbol": sym,
                                "run_id": rid_col[fi],
                                "bar_idx": int(bar_arr[fi]),
                                "close_ts": int(pool_df["close_ts"].iat[fi]),
                                "year_utc": int(yr_arr[fi]),
                                "direction": s,
                                "w1l_wave_id": w1l_wid[fi],
                            })

    matched_df = pd.DataFrame(matched_rows)
    matched_df.to_parquet(priv / "matched_counterexamples.parquet", index=False)

    # Compute exact pre- vs post-matching SMD covariate balance (§8.3)
    m_s_df = matched_df[matched_df["role"] == "SUCCESS"]
    m_f_df = matched_df[matched_df["role"] == "FAILURE"]
    s_idx_m = m_s_df["pool_row_idx"].to_numpy(dtype=np.int64)
    f_idx_m = m_f_df["pool_row_idx"].to_numpy(dtype=np.int64)
    f_w_m = m_f_df["match_weight"].to_numpy(dtype=np.float64)

    def _weighted_smd(xs: np.ndarray, xf: np.ndarray, wf: np.ndarray) -> Tuple[float, float, float]:
        ms = float(np.mean(xs))
        vs = float(np.var(xs, ddof=1)) if len(xs) > 1 else 0.0
        w_sum = float(np.sum(wf))
        mf = float(np.sum(wf * xf) / max(w_sum, 1e-12))
        vf = float(np.sum(wf * (xf - mf) ** 2) / max(w_sum, 1e-12))
        denom = math.sqrt(0.5 * (vs + vf))
        smd = (ms - mf) / denom if denom > 1e-12 else 0.0
        return ms, mf, smd

    cov_balance = {}
    max_abs_smd = 0.0
    pre_s_arr = np.asarray(pre_succ_idxs, dtype=np.int64)
    pre_f_arr = np.asarray(pre_fail_idxs, dtype=np.int64)
    for ci, cname in enumerate(match_cov_cols):
        pre_ms, pre_mf, pre_smd = _weighted_smd(cov_mat[pre_s_arr, ci], cov_mat[pre_f_arr, ci], np.ones(len(pre_f_arr)))
        post_ms, post_mf, post_smd = _weighted_smd(cov_mat[s_idx_m, ci], cov_mat[f_idx_m, ci], f_w_m)
        max_abs_smd = max(max_abs_smd, abs(post_smd))
        cov_balance[cname] = {
            "pre_success_mean": round(pre_ms, 5),
            "pre_failure_mean": round(pre_mf, 5),
            "pre_smd": round(pre_smd, 5),
            "post_success_mean": round(post_ms, 5),
            "post_failure_mean": round(post_mf, 5),
            "post_smd": round(post_smd, 5),
            "meets_smd_le_010": bool(abs(post_smd) <= 0.10),
        }

    unique_fail_waves = int(m_f_df["w1l_wave_id"].nunique())
    unique_succ_waves = int(m_s_df["w1l_wave_id"].nunique())
    balance_json: Dict[str, Any] = {
        "schema_version": "D13_COUNTEREXAMPLE_BALANCE_V1_1",
        "work_order": WORK_ORDER,
        "revision": "V1.1-RESUME",
        "matching_protocol": {
            "exact_strata": ["anchor_type (T1 / T2)", "tf", "symbol", "direction"],
            "continuous_covariates_pre_decision_only": match_cov_cols,
            "excluded_from_matching": ["all 11-MA features", "S-sequences", "active/rolloff", "M1/M2/M3 macro", "all future fields"],
            "max_controls_per_success": MAX_CONTROLS,
            "caliper_standardized_euclidean": CALIPER_SD,
            "anti_overlap_rule": "distinct w1l_wave_id AND |bar_idx_fail - bar_idx_succ| > 32 if same run_id",
        },
        "eligible_independent_success_count": int(total_elig_succ),
        "matched_success_count": int(len(m_s_df)),
        "matched_failure_count": int(len(m_f_df)),
        "matched_unique_failure_rows": int(m_f_df["pool_row_idx"].nunique()),
        "unmatched_count": int(unmatched_succ),
        "match_coverage": round(len(m_s_df) / float(max(total_elig_succ, 1)), 6),
        "independent_wave_count": {
            "matched_success_unique_w1l_waves": unique_succ_waves,
            "matched_failure_unique_w1l_waves": unique_fail_waves,
        },
        "max_abs_post_smd": round(max_abs_smd, 5),
        "all_covariates_smd_le_010": bool(max_abs_smd <= 0.10),
        "covariate_balance": cov_balance,
        "by_tf_matched_success": {tf: int((m_s_df["tf"] == tf).sum()) for tf in TIMEFRAMES},
        "by_anchor_matched_success": {
            str(k): int(v) for k, v in sorted(m_s_df["anchor_type"].value_counts().to_dict().items())
        },
        "outcome_census_table1_pool_b": outcome_census,
    }

    # --- Stage E (§8.4, §20 Table 2): Bidirectional Dynamic Feature Differences ---
    # Load frozen bar-level Stage D & Stage B tables (READ-ONLY!) and align strictly to matched rows
    seq_df = pq.read_table(priv / "ma_temporal_sequences.parquet").to_pandas()
    m1_df = pq.read_table(priv / "macro_structure.parquet").to_pandas()
    m2_df = pq.read_table(priv / "macro_retracement.parquet").to_pandas()
    m3_df = pq.read_table(priv / "macro_path_fit.parquet").to_pandas()

    # Fast exact key map: (run_id, bar_idx) -> row index in seq_df/m1_df/m2_df/m3_df (all share identical 370,442 row order!)
    assert len(seq_df) == len(m1_df) == len(m2_df) == len(m3_df)
    key_df = pd.DataFrame({
        "run_id": seq_df["run_id"].astype(str),
        "bar_idx": seq_df["bar_idx"].to_numpy(dtype=np.int32),
        "bar_row": np.arange(len(seq_df), dtype=np.int64),
    })
    m_keys = matched_df[["run_id", "bar_idx"]].merge(key_df, on=["run_id", "bar_idx"], how="left", sort=False)
    bar_rows = m_keys["bar_row"].to_numpy(dtype=np.int64)
    assert np.all(bar_rows >= 0)
    m_dirs = matched_df["direction"].to_numpy(dtype=np.int8)
    is_long = m_dirs == 1

    # Construct full dynamic feature dictionary on matched rows (strictly mirror-symmetric for s = +1 / -1!)
    feat_arrays: Dict[str, Tuple[str, np.ndarray]] = {}  # feat_name -> (group, float64 array aligned to matched_df)

    # 1. All 11 MAs kinematics, R15-B states, active/rolloff R15-A, S-sequence A..G, age_vtp
    s_float = m_dirs.astype(np.float64)
    for p in MA_PERIODS:
        sl = s_float * seq_df[f"ma{p}_slope"].to_numpy(dtype=np.float64)[bar_rows]
        ac = s_float * seq_df[f"ma{p}_accel"].to_numpy(dtype=np.float64)[bar_rows]
        rl = s_float * seq_df[f"ma{p}_rol1"].to_numpy(dtype=np.float64)[bar_rows]
        # Mirror R15-B / R15-A from long codes:
        # For s = +1: POS_ACCEL=1, POS_DECEL=2, NEG_ACCEL=4, NEG_DECEL=5
        # For s = -1: POS_ACCEL corresponds to long NEG_ACCEL (4), POS_DECEL -> long NEG_DECEL (5),
        #             NEG_DECEL -> long POS_DECEL (2), etc.
        # Compute directly from exact slope & accel sign (0 ambiguity!)
        fin_sl = np.isfinite(sl)
        fin_ac = np.isfinite(ac)
        act_p = ac - rl  # exact active push in slope units!
        pos_sl = np.where(fin_sl, (sl > 0.0).astype(np.float64), np.nan)
        pos_reacc = np.where(fin_ac, ((sl > 0.0) & (ac > 0.0)).astype(np.float64), np.nan)
        pos_decel = np.where(fin_ac, ((sl > 0.0) & (ac < 0.0)).astype(np.float64), np.nan)
        neg_decel = np.where(fin_ac, ((sl < 0.0) & (ac > 0.0)).astype(np.float64), np.nan)
        act_dom = np.where(fin_ac, ((ac > 0.0) & (act_p > 0.0) & (rl <= 0.0)).astype(np.float64), np.nan)
        co_drv = np.where(fin_ac, ((ac > 0.0) & (act_p > 0.0) & (rl > 0.0)).astype(np.float64), np.nan)
        pas_rol = np.where(fin_ac, ((ac > 0.0) & (act_p <= 0.0) & (rl > 0.0)).astype(np.float64), np.nan)

        s20_l = seq_df[f"ma{p}_s20_long"].to_numpy(dtype=np.int8)[bar_rows]
        s20_s = seq_df[f"ma{p}_s20_short"].to_numpy(dtype=np.int8)[bar_rows]
        s20 = np.where(is_long, s20_l, s20_s)
        s20_ok = s20 > 0

        age_l = seq_df[f"ma{p}_age_vtp_long"].to_numpy(dtype=np.int16)[bar_rows]
        age_s = seq_df[f"ma{p}_age_vtp_short"].to_numpy(dtype=np.int16)[bar_rows]
        age = np.where(is_long, age_l, age_s)
        fresh_vtp_8 = np.where(age >= 0, ((age >= 0) & (age <= 8)).astype(np.float64), np.nan)
        age_log = np.where(age >= 0, np.log1p(np.maximum(age, 0).astype(np.float64)), np.nan)

        feat_arrays[f"MA{p}_slope_atr"] = ("11MA_KINEMATICS", sl)
        feat_arrays[f"MA{p}_accel_atr"] = ("11MA_KINEMATICS", ac)
        feat_arrays[f"MA{p}_rolloff_atr"] = ("ACTIVE_ROLLOFF", rl)
        feat_arrays[f"MA{p}_pos_slope_flag"] = ("11MA_KINEMATICS", pos_sl)
        feat_arrays[f"MA{p}_pos_reaccel_flag"] = ("11MA_KINEMATICS", pos_reacc)
        feat_arrays[f"MA{p}_pos_decel_flag"] = ("11MA_KINEMATICS", pos_decel)
        feat_arrays[f"MA{p}_neg_decel_flag"] = ("11MA_KINEMATICS", neg_decel)
        feat_arrays[f"MA{p}_active_dominant_flag"] = ("ACTIVE_ROLLOFF", act_dom)
        feat_arrays[f"MA{p}_co_driven_flag"] = ("ACTIVE_ROLLOFF", co_drv)
        feat_arrays[f"MA{p}_passive_rolloff_flag"] = ("ACTIVE_ROLLOFF", pas_rol)
        feat_arrays[f"MA{p}_S_A_cross_recover"] = ("S_SEQUENCE", np.where(s20_ok, (s20 == 1).astype(np.float64), np.nan))
        feat_arrays[f"MA{p}_S_B_noncross_reaccel"] = ("S_SEQUENCE", np.where(s20_ok, (s20 == 2).astype(np.float64), np.nan))
        feat_arrays[f"MA{p}_S_D_brief_refail"] = ("S_SEQUENCE", np.where(s20_ok, (s20 == 4).astype(np.float64), np.nan))
        feat_arrays[f"MA{p}_S_F_rolloff_recover"] = ("S_SEQUENCE", np.where(s20_ok, (s20 == 6).astype(np.float64), np.nan))
        feat_arrays[f"MA{p}_fresh_turn_pos_le8"] = ("TEMPORAL_ORDER", fresh_vtp_8)
        feat_arrays[f"MA{p}_log_age_turn_pos"] = ("TEMPORAL_ORDER", age_log)

    # 2. Cross-MA temporal lead/lag features (exact age comparisons across key pairs, fast<slow AND slow<fast!)
    age_cache = {}
    for p in MA_PERIODS:
        al = seq_df[f"ma{p}_age_vtp_long"].to_numpy(dtype=np.int16)[bar_rows]
        as_ = seq_df[f"ma{p}_age_vtp_short"].to_numpy(dtype=np.int16)[bar_rows]
        age_cache[p] = np.where(is_long, al, as_)

    for p_a, p_b in ((3, 5), (5, 10), (5, 20), (10, 20), (10, 35), (20, 35), (20, 60), (35, 60), (60, 120)):
        aa = age_cache[p_a]
        ab = age_cache[p_b]
        both_ok = (aa >= 0) & (ab >= 0) & (aa <= 60) & (ab <= 60)
        # Note: smaller age = happened MORE RECENTLY; larger age = happened EARLIER (LED!)
        feat_arrays[f"RELAY_MA{p_a}_led_MA{p_b}_pos"] = (
            "TEMPORAL_RELAY",
            np.where(both_ok, (aa > ab).astype(np.float64), np.nan),
        )
        feat_arrays[f"RELAY_MA{p_b}_led_MA{p_a}_pos"] = (
            "TEMPORAL_RELAY",
            np.where(both_ok, (ab > aa).astype(np.float64), np.nan),
        )

    # 3. Fan alignment count (number of MAs with positive slope out of 11) & ME & Macro Background
    pos_sl_stack = np.column_stack([feat_arrays[f"MA{p}_pos_slope_flag"][1] for p in MA_PERIODS])
    valid_ma_cnt = np.sum(np.isfinite(pos_sl_stack), axis=1)
    feat_arrays["FAN_aligned_slope_ratio_11ma"] = (
        "FAN_STRUCTURE",
        np.where(valid_ma_cnt > 0, np.nansum(pos_sl_stack, axis=1) / np.maximum(valid_ma_cnt, 1), np.nan),
    )
    pos_acc_stack = np.column_stack([feat_arrays[f"MA{p}_pos_reaccel_flag"][1] for p in MA_PERIODS])
    feat_arrays["FAN_reaccel_ratio_11ma"] = (
        "FAN_STRUCTURE",
        np.where(valid_ma_cnt > 0, np.nansum(pos_acc_stack, axis=1) / np.maximum(valid_ma_cnt, 1), np.nan),
    )

    # ME from pool_df
    p_rows = matched_df["pool_row_idx"].to_numpy(dtype=np.int64)
    me_vals = pool_df["me_code"].to_numpy(dtype=np.int8)[p_rows]
    feat_arrays["ME_clean_flag"] = ("ME_ACTIVITY", np.where(me_vals >= 0, (me_vals == 2).astype(np.float64), np.nan))
    feat_arrays["ME_spiky_flag"] = ("ME_ACTIVITY", np.where(me_vals >= 0, (me_vals == 0).astype(np.float64), np.nan))

    # Macro background M1/M2/M3 (strictly causal at decision bar t)
    d_m1m = s_float * m1_df["w1_m_macro_dir"].to_numpy(dtype=np.int8)[bar_rows]
    d_m1l = s_float * m1_df["w1_l_macro_dir"].to_numpy(dtype=np.int8)[bar_rows]
    d_m2_25 = s_float * m2_df["r25_macro_dir"].to_numpy(dtype=np.int8)[bar_rows]
    d_m2_40 = s_float * m2_df["r40_macro_dir"].to_numpy(dtype=np.int8)[bar_rows]
    d_m2_60 = s_float * m2_df["r60_macro_dir"].to_numpy(dtype=np.int8)[bar_rows]
    d_m3_20 = s_float * m3_df["w20_trend_dir"].to_numpy(dtype=np.int8)[bar_rows]
    d_m3_60 = s_float * m3_df["w60_trend_dir"].to_numpy(dtype=np.int8)[bar_rows]
    d_m3_120 = s_float * m3_df["w120_trend_dir"].to_numpy(dtype=np.int8)[bar_rows]

    feat_arrays["MACRO_M1_W1M_aligned"] = ("MACRO_BACKGROUND", (d_m1m == 1).astype(np.float64))
    feat_arrays["MACRO_M1_W1L_aligned"] = ("MACRO_BACKGROUND", (d_m1l == 1).astype(np.float64))
    feat_arrays["MACRO_M2_25_aligned"] = ("MACRO_BACKGROUND", (d_m2_25 == 1).astype(np.float64))
    feat_arrays["MACRO_M2_40_aligned"] = ("MACRO_BACKGROUND", (d_m2_40 == 1).astype(np.float64))
    feat_arrays["MACRO_M2_60_aligned"] = ("MACRO_BACKGROUND", (d_m2_60 == 1).astype(np.float64))
    feat_arrays["MACRO_M3_20_aligned"] = ("MACRO_BACKGROUND", (d_m3_20 == 1).astype(np.float64))
    feat_arrays["MACRO_M3_60_aligned"] = ("MACRO_BACKGROUND", (d_m3_60 == 1).astype(np.float64))
    feat_arrays["MACRO_M3_120_aligned"] = ("MACRO_BACKGROUND", (d_m3_120 == 1).astype(np.float64))
    feat_arrays["MACRO_M2_40_retr_ratio"] = ("MACRO_BACKGROUND", m2_df["r40_retr_ratio"].to_numpy(dtype=np.float64)[bar_rows])
    feat_arrays["MACRO_M2_40_adv_atr"] = ("MACRO_BACKGROUND", m2_df["r40_adv_atr"].to_numpy(dtype=np.float64)[bar_rows])
    feat_arrays["MACRO_M3_60_active_slope"] = ("MACRO_BACKGROUND", s_float * m3_df["w60_active_slope"].to_numpy(dtype=np.float64)[bar_rows])
    feat_arrays["MACRO_M3_60_fit_r2"] = ("MACRO_BACKGROUND", m3_df["w60_fit_r2"].to_numpy(dtype=np.float64)[bar_rows])
    feat_arrays["MACRO_3WAY_all_aligned"] = ("MACRO_BACKGROUND", ((d_m1l == 1) & (d_m2_40 == 1) & (d_m3_60 == 1)).astype(np.float64))
    feat_arrays["MACRO_3WAY_counter_majority"] = (
        "MACRO_BACKGROUND",
        (((d_m1l == -1).astype(int) + (d_m2_40 == -1).astype(int) + (d_m3_60 == -1).astype(int)) >= 2).astype(np.float64),
    )

    # Evaluate pair-level differences (Success_i - WeightedMean(Controls_i)) for every feature!
    # Pairing by pair_id ensures exact within-stratum paired inference & wave-level clustering!
    pair_ids = matched_df["pair_id"].to_numpy(dtype=np.int64)
    roles = matched_df["role"].to_numpy()
    weights = matched_df["match_weight"].to_numpy(dtype=np.float64)
    years_m = matched_df["year_utc"].to_numpy(dtype=np.int16)
    syms_m = matched_df["symbol"].astype(str).to_numpy()

    # Pre-group pair indices cleanly: since matched_df is ordered by pair_id (1 SUCCESS followed by k FAILURES)
    is_s_row = roles == "SUCCESS"
    s_pos = np.flatnonzero(is_s_row)
    n_pairs_tot = len(s_pos)
    pair_yr = years_m[s_pos]
    pair_sym = syms_m[s_pos]
    pair_tf = matched_df["tf"].astype(str).to_numpy()[s_pos]
    # Segment bounds for controls of pair i: s_pos[i]+1 .. s_pos[i+1]
    s_pos_end = np.concatenate([s_pos[1:], [len(matched_df)]])
    ctrl_counts = s_pos_end - s_pos - 1

    diff_records: List[Dict[str, Any]] = []
    raw_pvals: List[float] = []

    for fname, (fgrp, arr) in sorted(feat_arrays.items()):
        # Compute paired values fast via reduceat on controls!
        s_vals = arr[s_pos]
        # Build control averages per pair ignoring NaN
        f_vals = np.full(n_pairs_tot, np.nan, dtype=np.float64)
        # Fast vectorized reduceat on masked non-NaN controls
        ctrl_mask = ~is_s_row
        arr_fin = np.isfinite(arr)
        val_z = np.where(ctrl_mask & arr_fin, arr, 0.0)
        cnt_z = (ctrl_mask & arr_fin).astype(np.float64)
        cs_v = np.concatenate([[0.0], np.cumsum(val_z)])
        cs_c = np.concatenate([[0.0], np.cumsum(cnt_z)])
        sum_c = cs_v[s_pos_end] - cs_v[s_pos + 1]
        num_c = cs_c[s_pos_end] - cs_c[s_pos + 1]
        ok_p = np.isfinite(s_vals) & (num_c > 0.0)
        f_vals[ok_p] = sum_c[ok_p] / num_c[ok_p]

        n_ok = int(np.sum(ok_p))
        if n_ok < 100:
            raw_pvals.append(1.0)
            diff_records.append({
                "feature": fname,
                "group": fgrp,
                "n_pairs": n_ok,
                "sufficient_support": False,
                "success_mean": None,
                "failure_mean": None,
                "abs_diff": None,
                "cohens_d": None,
                "z_stat": None,
                "p_value_nominal": 1.0,
                "year_2016_diff": None,
                "year_2017_diff": None,
                "same_sign_16_17": False,
                "symbols_same_sign_of_6": 0,
            })
            continue

        sv = s_vals[ok_p]
        fv = f_vals[ok_p]
        dv = sv - fv
        ms = float(np.mean(sv))
        mf = float(np.mean(fv))
        md = float(np.mean(dv))
        sd_pool = math.sqrt(0.5 * (float(np.var(sv, ddof=1)) + float(np.var(fv, ddof=1))))
        d_eff = md / sd_pool if sd_pool > 1e-12 else 0.0
        se_d = float(np.std(dv, ddof=1)) / math.sqrt(float(n_ok))
        z_stat = md / se_d if se_d > 1e-12 else 0.0
        pval = float(2.0 * norm.sf(abs(z_stat)))

        m16 = ok_p & (pair_yr == 2016)
        m17 = ok_p & (pair_yr == 2017)
        d16 = float(np.mean(s_vals[m16] - f_vals[m16])) if np.sum(m16) >= 20 else float("nan")
        d17 = float(np.mean(s_vals[m17] - f_vals[m17])) if np.sum(m17) >= 20 else float("nan")
        same_yr = bool(math.isfinite(d16) and math.isfinite(d17) and (d16 * d17 > 0.0))

        sym_same = 0
        for sym in ACTIVE_D10_SYMBOLS_1617:
            msy = ok_p & (pair_sym == sym)
            if np.sum(msy) >= 10:
                dsy = float(np.mean(s_vals[msy] - f_vals[msy]))
                if dsy * md > 0.0:
                    sym_same += 1

        raw_pvals.append(pval)
        diff_records.append({
            "feature": fname,
            "group": fgrp,
            "n_pairs": n_ok,
            "sufficient_support": True,
            "success_mean": round(ms, 6),
            "failure_mean": round(mf, 6),
            "abs_diff": round(md, 6),
            "cohens_d": round(d_eff, 6),
            "z_stat": round(z_stat, 4),
            "p_value_nominal": pval,
            "year_2016_diff": safe_round(d16, 6),
            "year_2017_diff": safe_round(d17, 6),
            "same_sign_16_17": same_yr,
            "symbols_same_sign_of_6": sym_same,
        })

    qvals = _bh_fdr(np.asarray(raw_pvals, dtype=np.float64))
    for i, rec in enumerate(diff_records):
        rec["bh_fdr_q"] = round(float(qvals[i]), 6)

    supported = [r for r in diff_records if r["sufficient_support"] and r["cohens_d"] is not None]
    supported.sort(key=lambda x: (-abs(x["cohens_d"]), x["feature"]))

    matched_diff_json: Dict[str, Any] = {
        "schema_version": "D13_MATCHED_DIFFERENCE_V1_1",
        "work_order": WORK_ORDER,
        "revision": "V1.1-RESUME",
        "disclaimer": (
            "Matched counterexample analysis explains mechanism differences conditional on similar pre-decision "
            "price/volatility covariates. Matched win rates MUST NOT be treated as market base rates; "
            "predictive increments are evaluated strictly on full unbalanced Pool B in Stage F."
        ),
        "total_features_tested": len(diff_records),
        "sufficient_support_features": len(supported),
        "bh_fdr_q_le_005_count": int(sum(1 for r in supported if r["bh_fdr_q"] <= 0.05)),
        "bh_fdr_q_le_005_and_year_stable_count": int(
            sum(1 for r in supported if r["bh_fdr_q"] <= 0.05 and r["same_sign_16_17"] and r["symbols_same_sign_of_6"] >= 4)
        ),
        "top_30_by_abs_cohens_d": supported[:30],
        "all_features_retained": diff_records,
    }

    ev = card_dir / "evidence"
    write_json(ev / "counterexample_balance.json", balance_json)
    write_json(ev / "matched_difference.json", matched_diff_json)

    return outcomes_df, run_ohlc, outcome_census, balance_json, matched_diff_json
