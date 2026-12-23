"""Stage C (§6): Strictly outcome-blind causal opportunity pool (Pool B: T0 / T1 / T2)
with horizon censoring audit (< 1514764800) and causal pre-decision covariates.

NOTE (Budget Guard §9.2): While Stage E/F are paused pending ZPJ budget ruling,
ZERO future price outcomes (SUCCESS_FIRST/FAILURE_FIRST/MFE/MAE/NET) are computed or exposed.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

from config import (
    CUTOFF_TS,
    OUTCOME_HORIZONS,
    TIMEFRAMES,
    VERSION,
    WORK_ORDER,
    write_json,
)
from data_and_budget_audit import ContinuousRun


def compute_t1_t2_anchors_run(
    c_int: np.ndarray,
    w1s_waves: List[Tuple[int, int, int, int, int, str]],
    w1m_waves: List[Tuple[int, int, int, int, int, str]],
) -> Dict[int, Dict[str, np.ndarray]]:
    """Compute strictly causal T1 (W1-S/W1-M first confirmation) and T2 (local structure breakout) masks.

    100% causal (uses strictly bars <= t) and 100% mirror-symmetric under c_int -> -c_int, s -> -s.
    Allows immediate failure after breakout; zero future conditions.
    """
    n = len(c_int)
    c_list = c_int.tolist()
    res: Dict[int, Dict[str, np.ndarray]] = {}

    for s in (1, -1):
        t1_w1s = np.zeros(n, dtype=bool)
        t1_w1m = np.zeros(n, dtype=bool)
        t2_w1s = np.zeros(n, dtype=bool)
        t2_w1m = np.zeros(n, dtype=bool)

        for d_w, _, sc, _, _, _ in w1s_waves:
            if d_w == s and 0 <= sc < n:
                t1_w1s[sc] = True
        for d_w, _, sc, _, _, _ in w1m_waves:
            if d_w == s and 0 <= sc < n:
                t1_w1m[sc] = True

        # T2: after a confirmed same-direction wave ends (confirmed at ec >= 0), its end_extreme_at (d_idx)
        # is a causally known local high/low and a pullback has been confirmed. Record the FIRST bar t > ec
        # where s * C[t] > s * C[d_idx] (exact integer breakout), then disarm until next confirmed peak.
        for waves_src, out_arr in ((w1s_waves, t2_w1s), (w1m_waves, t2_w1m)):
            arm_at: Dict[int, int] = {}
            for d_w, _, _, d_idx, ec, _ in waves_src:
                if d_w == s and ec >= 0 and ec < n:
                    # Causally confirmed at bar ec: reference extreme price is c_int[d_idx]
                    arm_at[ec] = c_list[d_idx]
            armed = False
            ref_level = 0
            for t in range(n):
                if armed and (s * c_list[t] > s * ref_level):
                    out_arr[t] = True
                    armed = False
                if t in arm_at:
                    armed = True
                    ref_level = arm_at[t]

        res[s] = {
            "t1_w1s": t1_w1s,
            "t1_w1m": t1_w1m,
            "t1_any": t1_w1s | t1_w1m,
            "t2_w1s": t2_w1s,
            "t2_w1m": t2_w1m,
            "t2_any": t2_w1s | t2_w1m,
        }
    return res


def compute_causal_price_covariates_run(
    run: ContinuousRun,
) -> Dict[str, np.ndarray]:
    """Compute strictly causal pre-decision price covariates (20-bar advance, pullback, ER) using own-contract history."""
    seg_c = run.seg_c_int
    seg_ok = run.seg_valid_ohlc
    seg_gb = run.seg_gap_break
    m = len(seg_c)

    # Streak of valid non-gap bars in segment
    streak = np.zeros(m, dtype=np.int32)
    st = 0
    for i in range(m):
        if (not seg_ok[i]) or seg_gb[i]:
            st = 0
            if not seg_ok[i]:
                continue
            st = 1
        else:
            st += 1
        streak[i] = st

    seg_cf = seg_c.astype(np.float64) * run.tick_size
    # 20-bar signed close change (long direction; multiply by s for direction s)
    adv20_long = np.full(m, np.nan, dtype=np.float64)
    pb20_long = np.full(m, np.nan, dtype=np.float64)
    pb20_short = np.full(m, np.nan, dtype=np.float64)
    er20 = np.full(m, np.nan, dtype=np.float64)

    dc_abs = np.zeros(m, dtype=np.float64)
    dc_abs[1:] = np.abs(seg_cf[1:] - seg_cf[:-1])
    cs_dc = np.concatenate([[0.0], np.cumsum(dc_abs)])

    s_ser = pd.Series(seg_cf)
    rmax20 = s_ser.rolling(20, min_periods=20).max().to_numpy(dtype=np.float64)
    rmin20 = s_ser.rolling(20, min_periods=20).min().to_numpy(dtype=np.float64)

    idx_ok = np.flatnonzero(streak >= 21)
    if len(idx_ok) > 0:
        adv20_long[idx_ok] = seg_cf[idx_ok] - seg_cf[idx_ok - 20]
        pb20_long[idx_ok] = rmax20[idx_ok] - seg_cf[idx_ok]
        pb20_short[idx_ok] = seg_cf[idx_ok] - rmin20[idx_ok]
        path20 = cs_dc[idx_ok + 1] - cs_dc[idx_ok - 19]
        er_vals = np.zeros_like(path20, dtype=np.float64)
        np.divide(np.abs(adv20_long[idx_ok]), path20, out=er_vals, where=path20 > 0.0)
        er20[idx_ok] = er_vals

    r_idx = run.seg_bar_indices
    atr = run.atr60_raw
    return {
        "adv20_long_atr": (adv20_long[r_idx] / atr).astype(np.float32),
        "pb20_long_atr": (pb20_long[r_idx] / atr).astype(np.float32),
        "pb20_short_atr": (pb20_short[r_idx] / atr).astype(np.float32),
        "price_er20": er20[r_idx].astype(np.float32),
    }


def run_stage_c_blind_causal_pool(
    tf_runs: Dict[str, List[ContinuousRun]],
    atlas_tables: Dict[str, pd.DataFrame],
    run_macro_cache: Dict[str, Dict[str, np.ndarray]],
    card_dir: Path,
) -> Dict[str, Any]:
    """Build strictly outcome-blind Pool B (`private_local/causal_opportunity_pool.parquet`) & return census."""
    nw = atlas_tables["natural_waves"]
    w1_by_rs: Dict[Tuple[str, str], List[Tuple[int, int, int, int, int, str]]] = {}
    for r in nw.itertuples(index=False):
        sc = str(r.scale_name)
        if sc in ("W1-S", "W1-M"):
            w1_by_rs.setdefault((str(r.run_id), sc), []).append(
                (int(r.direction), int(r.start_extreme_at), int(r.start_confirmed_at),
                 int(r.end_extreme_at), int(r.end_confirmed_at), str(r.censoring_status))
            )

    chunks: List[pd.DataFrame] = []
    census_by_tf: Dict[str, Any] = {}

    for tf in TIMEFRAMES:
        tf_t0 = 0
        tf_t1_s = tf_t1_m = tf_t1_any = 0
        tf_t2_s = tf_t2_m = tf_t2_any = 0
        tf_unc = {f"h{h}": 0 for h in OUTCOME_HORIZONS}
        tf_t1_unc32 = 0
        tf_t2_unc32 = 0

        for run in tf_runs[tf]:
            n = len(run.c_int)
            w1s = w1_by_rs.get((run.run_id, "W1-S"), [])
            w1m = w1_by_rs.get((run.run_id, "W1-M"), [])
            anc = compute_t1_t2_anchors_run(run.c_int, w1s, w1m)
            covs = compute_causal_price_covariates_run(run)
            mc = run_macro_cache[run.run_id]

            bar_idx = np.arange(n, dtype=np.int32)
            # Pure time-index horizon censoring flags (ZERO future prices touched!)
            unc_flags = {}
            for h in OUTCOME_HORIZONS:
                u = np.zeros(n, dtype=bool)
                if n > h:
                    # Entry is next bar open (t+1), H bars window ends at t+h (inclusive) -> check t+h < n and close_ts[t+h] < CUTOFF_TS
                    u[: n - h] = run.close_ts[h:] < CUTOFF_TS
                unc_flags[h] = u

            yr_utc = pd.to_datetime(run.close_ts, unit="s", utc=True).year.to_numpy(dtype=np.int16)

            for s in (1, -1):
                a_s = anc[s]
                tf_t0 += n
                tf_t1_s += int(a_s["t1_w1s"].sum())
                tf_t1_m += int(a_s["t1_w1m"].sum())
                tf_t1_any += int(a_s["t1_any"].sum())
                tf_t2_s += int(a_s["t2_w1s"].sum())
                tf_t2_m += int(a_s["t2_w1m"].sum())
                tf_t2_any += int(a_s["t2_any"].sum())
                for h in OUTCOME_HORIZONS:
                    tf_unc[f"h{h}"] += int(unc_flags[h].sum())
                tf_t1_unc32 += int((a_s["t1_any"] & unc_flags[32]).sum())
                tf_t2_unc32 += int((a_s["t2_any"] & unc_flags[32]).sum())

                chunks.append(pd.DataFrame({
                    "tf": np.full(n, tf, dtype=object),
                    "symbol": np.full(n, run.symbol, dtype=object),
                    "run_id": np.full(n, run.run_id, dtype=object),
                    "bar_idx": bar_idx,
                    "close_ts": run.close_ts,
                    "year_utc": yr_utc,
                    "direction": np.full(n, s, dtype=np.int8),
                    "t0_all_bars": np.ones(n, dtype=bool),
                    "t1_w1s": a_s["t1_w1s"],
                    "t1_w1m": a_s["t1_w1m"],
                    "t1_price_dir_confirm": a_s["t1_any"],
                    "t2_w1s": a_s["t2_w1s"],
                    "t2_w1m": a_s["t2_w1m"],
                    "t2_local_struct_confirm": a_s["t2_any"],
                    "uncensored_h8": unc_flags[8],
                    "uncensored_h16": unc_flags[16],
                    "uncensored_h32": unc_flags[32],
                    "uncensored_h64": unc_flags[64],
                    "atr60_raw": run.atr60_raw.astype(np.float32),
                    "atr60_pct_rank": run.atr60_pct_rank.astype(np.float32),
                    "price_adv20_atr": (float(s) * covs["adv20_long_atr"]).astype(np.float32),
                    "price_pb20_atr": (covs["pb20_long_atr"] if s == 1 else covs["pb20_short_atr"]).astype(np.float32),
                    "price_er20": covs["price_er20"],
                    "me_code": run.me_code,
                    "m1_w1l_aligned": (s * mc["m1_w1l_dir"]).astype(np.int8),
                    "m2_40_aligned": (s * mc["m2_40_dir"]).astype(np.int8),
                    "m3_60_aligned": (s * mc["m3_60_dir"]).astype(np.int8),
                }))

        census_by_tf[tf] = {
            "t0_all_bars_directed_slots": tf_t0,
            "t1_w1s_count": tf_t1_s,
            "t1_w1m_count": tf_t1_m,
            "t1_price_dir_confirm_count": tf_t1_any,
            "t1_uncensored_h32_count": tf_t1_unc32,
            "t2_w1s_count": tf_t2_s,
            "t2_w1m_count": tf_t2_m,
            "t2_local_struct_confirm_count": tf_t2_any,
            "t2_uncensored_h32_count": tf_t2_unc32,
            "t0_uncensored_by_horizon": tf_unc,
        }

    pool_df = pd.concat(chunks, ignore_index=True)
    priv = card_dir / "private_local"
    priv.mkdir(parents=True, exist_ok=True)
    pool_df.to_parquet(priv / "causal_opportunity_pool.parquet", index=False)

    return {
        "schema_version": "D13_LOCAL_LEG_STAGE_C_BLIND_POOL_CENSUS_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "outcome_columns_populated": False,
        "outcome_pause_reason": "PAUSED_PENDING_ZPJ_BUDGET_RULING_PER_SEC_9_2",
        "total_pool_b_directed_rows": int(len(pool_df)),
        "by_tf": census_by_tf,
    }
