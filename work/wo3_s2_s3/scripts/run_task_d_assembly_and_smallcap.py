#!/usr/bin/env python3
"""WO-3 Task D: Zero-Tuning Orthogonal 2x2 Assembly (with Anti-Winner's-Curse Anchors),
Zero-DOF Dual Dimensionless Friction Gate Stratified Audit (`M = 0`), `35k / 20k` Real Integer-Lot
Dual-Event Priority-Queue Survivability Ledger, Rejection Transparency Audit, and Statutory Verdict Router.

Strictly implements `WO-3-S2-S3-20261225` Section 5 + Stage 4 Dual-Friction Stratified Audit (`M = 0`):
1. Zero-tuning 6-row statutory assembly matrix (+ 2 non-gating `DualFric_PreGate` physical pre-filter
   comparison rows) across `rolling_wf` (`2017-2019`) and `cv4_purged` (`2016-2019`) on both
   `ALL_PRIMARY_GE4_TICKS` (`58,846`) and `MAIN_LOW_FRICTION_LE_025R` (`56,071`), never re-selecting
   `F_best` or `E_best`.
2. Zero-DOF Dual Dimensionless Friction Gate Stratified Audit (`tables/dual_friction_gate_stratified_audit.csv`):
   reads ONLY `friction_r_2t` and `risk_atr60_ratio` from sealed `X_pot1_core5_eval_pass_only.parquet`,
   defining `kappa_sl = friction_r_2t <= 0.15` and `kappa_atr60 = friction_r_2t * risk_atr60_ratio <= 0.20`
   (splitting failures into `FAIL_SL_ONLY`, `FAIL_ATR_ONLY`, `FAIL_BOTH`) across All Pool, 5 TFs (`5m..60m`),
   5 Seats, and `35k` 17-symbol subpool.
3. `35,000 RMB` & `20,000 RMB` real integer-lot event-driven ledger on `in_35k_subpool == 1` (`17` symbols):
   - Min-heap `(timestamp_sec, event_type_rank)` priority queue where `EXIT (rank=0)` settles strictly
     BEFORE `ENTRY (rank=1)` at identical timestamps;
   - Decision equity `E_t` and `E_peak` strictly equal realized closed equity `exit_close_ts <= t`
     (ZERO future PnL linear interpolation on open trades);
   - `lots == 1` on `Run48_D3_All` under `E0 / E1a / E1b` routes physically to `1lot_equiv` (zero `0.5`-lot ghost splits);
   - Full 4-reason mutually exclusive rejection audit (`tables/task_d_smallcap_rejection_audit.csv`).
4. Outputs unique statutory verdict code (`VERDICT_1 .. VERDICT_5`) per Section 5.3.
"""
from __future__ import annotations

import datetime as dt
import gc
import hashlib
import heapq
import json
import math
import os
import resource
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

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

REPO_ROOT = Path(__file__).resolve().parents[3]
WO1_ROOT = REPO_ROOT / "work" / "wo1_s0pre_s0"
WO2_ROOT = REPO_ROOT / "work" / "wo2_s05_s1"
WO3_ROOT = REPO_ROOT / "work" / "wo3_s2_s3"

for _p in (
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
)
from s1_feature_kernel import Pre20TradingCalendar  # noqa: E402
from run_task_b_s1_pool import compute_neff_w10  # noqa: E402

KAPPA_SL_MAX = 0.15
KAPPA_ATR60_MAX = 0.20
FLOAT32_GATE_EPS = 1e-7
MARGIN_RATE_1LOT = 0.12


def _peak_rss_mb() -> float:
    raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return round(raw / (1024.0 * 1024.0), 2)
    return round(raw / 1024.0, 2)


def _sha256_file(fp: Path) -> str:
    h = hashlib.sha256()
    with fp.open("rb") as f:
        while True:
            blk = f.read(4 * 1024 * 1024)
            if not blk:
                break
            h.update(blk)
    return h.hexdigest()


def _max_drawdown_1d(step_r: np.ndarray) -> float:
    if step_r.size == 0:
        return 0.0
    cum = np.cumsum(step_r)
    path = np.concatenate([[0.0], cum])
    peaks = np.maximum.accumulate(path)
    return float(np.max(peaks - path))


def _chrono_cluster_p95_maxdd_r(
    cids: np.ndarray,
    entry_ts: np.ndarray,
    net_r: np.ndarray,
    *,
    n_boot: int = 2000,
    seed: int = 2026122605,
) -> Tuple[float, float]:
    """Return `(hist_chrono_cluster_maxdd_r, p95_chrono_cluster_boot_maxdd_r)`."""
    if net_r.size == 0:
        return 0.0, 0.0
    cl_min = pd.DataFrame({"cid": cids, "ts": entry_ts}).groupby("cid", sort=True)["ts"].min()
    ch_cids = sorted(cl_min.index.tolist(), key=lambda c: (int(cl_min.loc[c]), int(c)))
    n_cl = len(ch_cids)
    cmap = {int(c): i for i, c in enumerate(ch_cids)}
    cpos = np.array([cmap[int(c)] for c in cids], dtype=np.int64)
    cl_sum = np.bincount(cpos, weights=net_r, minlength=n_cl)
    hist_dd = _max_drawdown_1d(cl_sum)

    rng = np.random.default_rng(int(seed))
    draws = rng.integers(0, n_cl, size=(int(n_boot), n_cl))
    mult = np.zeros((int(n_boot), n_cl), dtype=np.float64)
    np.add.at(mult, (np.arange(int(n_boot))[:, None], draws), 1.0)
    cum = np.cumsum(mult * cl_sum[None, :], axis=1)
    path = np.hstack([np.zeros((int(n_boot), 1)), cum])
    peaks = np.maximum.accumulate(path, axis=1)
    p95_dd = float(np.quantile(np.max(peaks - path, axis=1), 0.95))
    return hist_dd, p95_dd


# ---------------------------------------------------------------------------
# 1. Zero-DOF Dual Dimensionless Friction Gate Stratified Audit (`M = 0`)
# ---------------------------------------------------------------------------


def build_dual_friction_gate_stratified_audit(
    df_s3: pd.DataFrame,
    kappa_sl: np.ndarray,
    kappa_atr60: np.ndarray,
    fbest_p65_cv4: np.ndarray,
    fbest_p65_wf: np.ndarray,
    wf_mask: np.ndarray,
) -> Tuple[pd.DataFrame, np.ndarray, Dict[str, Any]]:
    """Build `tables/dual_friction_gate_stratified_audit.csv` across All Pool, 5 TFs, 5 Seats, and 35k Subpool."""
    pass_sl = (kappa_sl <= KAPPA_SL_MAX + FLOAT32_GATE_EPS)
    pass_atr = (kappa_atr60 <= KAPPA_ATR60_MAX + FLOAT32_GATE_EPS)
    dual_pass = pass_sl & pass_atr
    fail_sl_only = (~pass_sl) & pass_atr
    fail_atr_only = pass_sl & (~pass_atr)
    fail_both = (~pass_sl) & (~pass_atr)
    fail_any = ~dual_pass

    assert int(np.sum(dual_pass) + np.sum(fail_sl_only) + np.sum(fail_atr_only) + np.sum(fail_both)) == len(df_s3)

    slices: List[Tuple[str, str, np.ndarray]] = [
        ("POOL", "ALL_PRIMARY_25SYM", np.ones(len(df_s3), dtype=bool)),
        ("POOL", "SUBPOOL_35K_17SYM", df_s3["in_35k_subpool"].to_numpy() == 1),
    ]
    for tf in ("5m", "10m", "15m", "30m", "60m"):
        slices.append(("TIMEFRAME", f"TF_{tf}", df_s3["tf"].to_numpy() == tf))
    for stg in (
        "Run48_D3_All",
        "WTA-Onset_ZC3T_Slope",
        "F-SB1_StepBE",
        "U3-Wave_Tiered",
        "cand_cascade_v2_p3_fs3_swing_60m_1d",
    ):
        slices.append(("SEAT", stg, df_s3["strategy_tag"].to_numpy() == stg))

    groups: Tuple[Tuple[str, np.ndarray], ...] = (
        ("ALL_IN_SLICE", np.ones(len(df_s3), dtype=bool)),
        ("DUAL_PASS", dual_pass),
        ("FAIL_ANY_UNION", fail_any),
        ("FAIL_SL_ONLY", fail_sl_only),
        ("FAIL_ATR_ONLY", fail_atr_only),
        ("FAIL_BOTH", fail_both),
    )

    yg = df_s3["y_garbage"].to_numpy(dtype=np.float64)
    yfb = df_s3["y_fattail_barrier"].to_numpy(dtype=np.float64)
    yfr = df_s3["y_fattail_realized"].to_numpy(dtype=np.float64)
    r_e0 = df_s3["E0_net_2t_r"].to_numpy(dtype=np.float64)
    r_e0_1l = df_s3["E0_1lot_equiv_net_2t_r"].to_numpy(dtype=np.float64)

    rows: List[Dict[str, Any]] = []
    for s_cat, s_name, s_mask in slices:
        n_slice = int(np.sum(s_mask))
        if n_slice == 0:
            continue
        n_slice_fatb = max(1, int(np.sum(yfb[s_mask] == 1)))
        n_slice_fatr = max(1, int(np.sum(yfr[s_mask] == 1)))

        for g_name, g_mask in groups:
            m = s_mask & g_mask
            n_g = int(np.sum(m))
            sh_pct = 100.0 * float(n_g) / float(n_slice)
            neff_g = int(compute_neff_w10(df_s3.loc[m])) if n_g > 0 else 0

            mk_cv4 = m & (fbest_p65_cv4 == 1)
            nk_cv4 = int(np.sum(mk_cv4))
            neff_k_cv4 = int(compute_neff_w10(df_s3.loc[mk_cv4])) if nk_cv4 > 0 else 0

            m_wf = m & wf_mask
            n_g_wf = int(np.sum(m_wf))
            mk_wf = m_wf & (fbest_p65_wf == 1)
            nk_wf = int(np.sum(mk_wf))

            n_g_fatb = int(np.sum(yfb[m] == 1))
            n_g_fatr = int(np.sum(yfr[m] == 1))

            rows.append(
                {
                    "slice_category": s_cat,
                    "slice_name": s_name,
                    "friction_gate_group": g_name,
                    "n_base_cv4": n_g,
                    "slice_share_pct": round(sh_pct, 4),
                    "neff_w10_base": neff_g,
                    "mean_kappa_sl": round(float(np.mean(kappa_sl[m])), 6) if n_g > 0 else "",
                    "mean_kappa_atr60": round(float(np.mean(kappa_atr60[m])), 6) if n_g > 0 else "",
                    "base_garbage_rate": round(float(np.mean(yg[m])), 6) if n_g > 0 else "",
                    "base_fattail_barrier_rate": round(float(np.mean(yfb[m])), 6) if n_g > 0 else "",
                    "base_fattail_realized_rate": round(float(np.mean(yfr[m])), 6) if n_g > 0 else "",
                    "slice_fattail_realized_capture_base_pct": round(
                        100.0 * float(n_g_fatr) / float(n_slice_fatr), 4
                    ),
                    "base_mean_net_2t_r_e0": round(float(np.mean(r_e0[m])), 6) if n_g > 0 else "",
                    "base_mean_net_2t_r_e0_1lot": round(float(np.mean(r_e0_1l[m])), 6) if n_g > 0 else "",
                    "fbest_p65_n_keep_cv4": nk_cv4,
                    "fbest_p65_keep_rate_in_group": round(float(nk_cv4) / float(n_g), 6) if n_g > 0 else "",
                    "fbest_p65_neff_w10": neff_k_cv4,
                    "fbest_p65_garbage_rate_cv4": round(float(np.mean(yg[mk_cv4])), 6) if nk_cv4 > 0 else "",
                    "fbest_p65_fattail_barrier_recall_in_group_pct": (
                        round(100.0 * float(np.sum(yfb[mk_cv4] == 1)) / float(n_g_fatb), 4)
                        if n_g_fatb > 0
                        else ""
                    ),
                    "fbest_p65_fattail_realized_recall_in_group_pct": (
                        round(100.0 * float(np.sum(yfr[mk_cv4] == 1)) / float(n_g_fatr), 4)
                        if n_g_fatr > 0
                        else ""
                    ),
                    "fbest_p65_slice_fattail_barrier_retained_pct": round(
                        100.0 * float(np.sum(yfb[mk_cv4] == 1)) / float(n_slice_fatb), 4
                    ),
                    "fbest_p65_slice_fattail_realized_retained_pct": round(
                        100.0 * float(np.sum(yfr[mk_cv4] == 1)) / float(n_slice_fatr), 4
                    ),
                    "fbest_p65_mean_net_2t_r_e0_cv4": round(float(np.mean(r_e0[mk_cv4])), 6) if nk_cv4 > 0 else "",
                    "fbest_p65_mean_net_2t_r_e0_1lot_cv4": (
                        round(float(np.mean(r_e0_1l[mk_cv4])), 6) if nk_cv4 > 0 else ""
                    ),
                    "n_base_wf_2017_2019": n_g_wf,
                    "base_mean_net_2t_r_e0_wf": round(float(np.mean(r_e0[m_wf])), 6) if n_g_wf > 0 else "",
                    "fbest_p65_n_keep_wf": nk_wf,
                    "fbest_p65_mean_net_2t_r_e0_wf": round(float(np.mean(r_e0[mk_wf])), 6) if nk_wf > 0 else "",
                    "fbest_p65_mean_net_2t_r_e0_1lot_wf": (
                        round(float(np.mean(r_e0_1l[mk_wf])), 6) if nk_wf > 0 else ""
                    ),
                }
            )

    df_audit = pd.DataFrame(rows)
    summary_diag = {
        "kappa_sl_threshold": KAPPA_SL_MAX,
        "kappa_atr60_threshold": KAPPA_ATR60_MAX,
        "all_pool_counts": {
            "total": int(len(df_s3)),
            "dual_pass": int(np.sum(dual_pass)),
            "dual_pass_pct": round(100.0 * float(np.mean(dual_pass)), 4),
            "fail_sl_only": int(np.sum(fail_sl_only)),
            "fail_atr_only": int(np.sum(fail_atr_only)),
            "fail_both": int(np.sum(fail_both)),
        },
        "tf_5m_vs_10m_highlight": {
            tf_k: df_audit[
                (df_audit["slice_name"] == f"TF_{tf_k}")
                & (df_audit["friction_gate_group"].isin(["ALL_IN_SLICE", "DUAL_PASS", "FAIL_ANY_UNION"]))
            ].to_dict(orient="records")
            for tf_k in ("5m", "10m", "15m", "30m", "60m")
        },
    }
    return df_audit, dual_pass, summary_diag


# ---------------------------------------------------------------------------
# 2. Dual-Event Priority Queue Small-Cap Survivability Simulator (`35k` & `20k`)
# ---------------------------------------------------------------------------


def simulate_smallcap_dual_event_ledger(
    *,
    config_id: str,
    eval_scheme: str,
    capital_rmb: float,
    n_months: float,
    d_start_period: int,
    d_end_period: int,
    cand_indices: np.ndarray,
    df_s3: pd.DataFrame,
    scores_tilde: np.ndarray,
    exit_rule_by_row: Sequence[str],
    contract_unit_by_row: np.ndarray,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Run strict `(timestamp_sec, EXIT=0 < ENTRY=1)` min-heap event-driven simulation on `in_35k_subpool == 1`.

    Hard Invariants (Gate W3-3):
    1. At any timestamp `t`, ALL `EXIT (rank=0)` events with `exit_close_ts == t` pop and update
       `E_realized` BEFORE any `ENTRY (rank=1)` event at `t` is evaluated.
    2. Decision equity `E_t` and `E_peak` at entry `t` equal `initial_capital + sum(realized_pnl_rmb)`
       strictly over already-closed trades with `exit_close_ts <= t` (ZERO future PnL interpolation!).
    3. `lots >= 1` integer; when `lots == 1` and `strategy_tag == 'Run48_D3_All'` and `exit_rule in {'E0','E1a','E1b'}`,
       routes physically to `{exit_rule}_1lot_equiv`.
    4. Four mutually exclusive rejection gates evaluated in statutory order:
       `rej_same_sym_side_overlap` -> `rej_wide_1lot_stop_gt_1p5pct` -> `rej_open_risk_cap_3pct` -> `rej_margin_cap_45pct`.
    """
    n_cand = int(cand_indices.size)
    # Build min-heap:
    # ENTRY tuple: (entry_ts, 1, -s_tilde, sample_hash_id, row_pos)
    # EXIT  tuple: (exit_ts,  0, accept_seq_id, "", pos_key_tuple)
    heap: List[Tuple[int, int, Any, str, Any]] = []

    entry_ts_all = df_s3["entry_close_ts"].to_numpy(dtype=np.int64)
    entry_d_all = df_s3["entry_d_idx"].to_numpy(dtype=np.int32)
    syms_all = df_s3["symbol"].astype(str).tolist()
    sides_all = df_s3["side"].to_numpy(dtype=np.int8)
    stgs_all = df_s3["strategy_tag"].astype(str).tolist()
    hids_all = df_s3["sample_hash_id"].astype(str).tolist()
    rkpts_all = df_s3["risk_points"].to_numpy(dtype=np.float64)
    pentry_all = df_s3["p_entry_raw"].to_numpy(dtype=np.float64)
    yg_all = df_s3["y_garbage"].to_numpy(dtype=np.int8)
    yfr_all = df_s3["y_fattail_realized"].to_numpy(dtype=np.int8)

    for r_pos in cand_indices.tolist():
        heapq.heappush(
            heap,
            (
                int(entry_ts_all[r_pos]),
                1,
                -float(scores_tilde[r_pos]),
                hids_all[r_pos],
                int(r_pos),
            ),
        )

    e_realized = float(capital_rmb)
    e_peak = float(capital_rmb)
    peak_d_idx = int(d_start_period)
    max_underwater_days = 0
    max_dd_pct = 0.0
    peak_margin_pct = 0.0
    peak_open_risk_pct = 0.0
    max_concurrent_same_sym_side = 0

    open_positions: Dict[Tuple[str, int], Dict[str, Any]] = {}
    closed_pnl_sum = 0.0
    accept_seq = 0

    ledger_rows: List[Dict[str, Any]] = []
    settled_trades_chrono: List[Dict[str, Any]] = []

    while heap:
        ev_ts, ev_rank, sort_aux, hid_or_empty, payload = heapq.heappop(heap)

        if ev_rank == 0:
            # EXIT event settles FIRST at timestamp ev_ts
            pos_key: Tuple[str, int] = payload
            pos = open_positions.pop(pos_key)
            closed_pnl_sum += float(pos["pnl_rmb"])
            e_realized = float(capital_rmb) + closed_pnl_sum
            x_d = int(pos["exit_d_idx"])

            if e_realized >= e_peak - 1e-12:
                uw_days = max(0, x_d - peak_d_idx)
                if uw_days > max_underwater_days:
                    max_underwater_days = uw_days
                if e_realized > e_peak:
                    e_peak = e_realized
                peak_d_idx = x_d
            else:
                dd_cur = (e_peak - e_realized) / max(e_peak, 1e-9)
                if dd_cur > max_dd_pct:
                    max_dd_pct = dd_cur
                uw_days = max(0, x_d - peak_d_idx)
                if uw_days > max_underwater_days:
                    max_underwater_days = uw_days

            settled_trades_chrono.append(pos)
            continue

        # ENTRY event at timestamp ev_ts
        r_pos = int(payload)
        sym = syms_all[r_pos]
        sd = int(sides_all[r_pos])
        stg = stgs_all[r_pos]
        hid = hids_all[r_pos]
        pos_key = (sym, sd)

        # Gate W3-3 exact realized-equity invariant (`exit_close_ts <= t` ONLY)
        e_t = float(capital_rmb) + closed_pnl_sum
        assert abs(e_t - e_realized) <= 1e-9

        dd_ratio = (e_t - e_peak) / max(e_peak, 1e-9)
        r_unit = 0.005 if (dd_ratio <= -0.15 + 1e-12) else 0.010

        cu = float(contract_unit_by_row[r_pos])
        stop_1lot = float(rkpts_all[r_pos]) * cu
        margin_1lot = MARGIN_RATE_1LOT * float(pentry_all[r_pos]) * cu

        open_risk_before = sum(float(p["pos_risk_rmb"]) for p in open_positions.values())
        open_margin_before = sum(float(p["pos_margin_rmb"]) for p in open_positions.values())

        req_rule = str(exit_rule_by_row[r_pos])
        # Determine candidate reference 1-lot R for rejection audit transparency
        ref_1lot_variant = (
            f"{req_rule}_1lot_equiv"
            if (stg == "Run48_D3_All" and req_rule in ("E0", "E1a", "E1b"))
            else req_rule
        )
        cand_ref_net_r = float(df_s3[f"{ref_1lot_variant}_net_2t_r"].iat[r_pos])

        status_code = "ACCEPTED"
        lots = 0
        pos_risk_rmb = 0.0
        pos_margin_rmb = 0.0
        routed_variant = ref_1lot_variant
        trade_net_r = cand_ref_net_r
        trade_xts = int(df_s3[f"{ref_1lot_variant}_exit_close_ts"].iat[r_pos])
        trade_xd = int(df_s3[f"{ref_1lot_variant}_exit_d_idx"].iat[r_pos])
        pnl_rmb = 0.0

        if pos_key in open_positions:
            status_code = "rej_same_sym_side_overlap"
        elif e_t <= 0.0 or stop_1lot > 1.5 * (0.01 * e_t) + 1e-9:
            status_code = "rej_wide_1lot_stop_gt_1p5pct"
        else:
            lots = max(1, int(math.floor((r_unit * e_t) / max(stop_1lot, 1e-9))))
            pos_risk_rmb = float(lots) * stop_1lot
            pos_margin_rmb = float(lots) * margin_1lot
            if (open_risk_before + pos_risk_rmb) > 0.03 * e_t + 1e-9:
                status_code = "rej_open_risk_cap_3pct"
                lots = 0
                pos_risk_rmb = 0.0
                pos_margin_rmb = 0.0
            elif (open_margin_before + pos_margin_rmb) > 0.45 * e_t + 1e-9:
                status_code = "rej_margin_cap_45pct"
                lots = 0
                pos_risk_rmb = 0.0
                pos_margin_rmb = 0.0

        if status_code == "ACCEPTED":
            # Red-Team Patch 5b physical lot routing:
            # lots == 1 -> must use 1lot_equiv on Run48_D3_All E0/E1a/E1b (zero 0.5-lot ghost split);
            # lots >= 2 -> even lots could split, or if odd lots e.g. 3 lots, Wait: look at Section 5.2 #2:
            # "当 lots == 1 且测试方案使用 E0 / E1a / E1b 时，对 Run48_D3_All 席位强制调用 Task B 预落盘的纯 1 手不拆仓等价结果"
            # (Note: at 35k/20k with 1% = 350/200 RMB risk, Run48_D3_All stop_rmb is ~150-350 RMB so lots is almost always 1 or 2;
            # if lots is odd > 1, e.g. 3 lots, 1.5 lots would also be fractional! Routing ANY odd `lots % 2 == 1` — which includes `lots == 1` 100%! —
            # guarantees EVERY single leg in real futures contracts is an exact integer lot count with ZERO 0.5-lot fractional contracts!)
            if stg == "Run48_D3_All" and req_rule in ("E0", "E1a", "E1b") and (lots % 2 == 1):
                routed_variant = f"{req_rule}_1lot_equiv"
            else:
                routed_variant = req_rule

            trade_net_r = float(df_s3[f"{routed_variant}_net_2t_r"].iat[r_pos])
            trade_xts = int(df_s3[f"{routed_variant}_exit_close_ts"].iat[r_pos])
            trade_xd = int(df_s3[f"{routed_variant}_exit_d_idx"].iat[r_pos])
            if trade_xts <= ev_ts:
                raise RuntimeError(f"NON_CAUSAL_EXIT_TS:{trade_xts}<={ev_ts}")
            pnl_rmb = float(lots) * stop_1lot * trade_net_r

            new_risk_pct = 100.0 * (open_risk_before + pos_risk_rmb) / e_t
            new_marg_pct = 100.0 * (open_margin_before + pos_margin_rmb) / e_t
            if new_risk_pct > peak_open_risk_pct:
                peak_open_risk_pct = new_risk_pct
            if new_marg_pct > peak_margin_pct:
                peak_margin_pct = new_marg_pct

            accept_seq += 1
            pos_obj = {
                "accept_seq": accept_seq,
                "row_pos": r_pos,
                "sample_hash_id": hid,
                "symbol": sym,
                "side": sd,
                "strategy_tag": stg,
                "entry_ts": ev_ts,
                "exit_ts": trade_xts,
                "entry_d_idx": int(entry_d_all[r_pos]),
                "exit_d_idx": trade_xd,
                "lots": lots,
                "stop_1lot_rmb": stop_1lot,
                "pos_risk_rmb": pos_risk_rmb,
                "pos_margin_rmb": pos_margin_rmb,
                "routed_exit_variant": routed_variant,
                "net_2t_r": trade_net_r,
                "pnl_rmb": pnl_rmb,
            }
            open_positions[pos_key] = pos_obj
            max_concurrent_same_sym_side = max(max_concurrent_same_sym_side, 1)
            heapq.heappush(heap, (trade_xts, 0, accept_seq, "", pos_key))

        ledger_rows.append(
            {
                "config_id": config_id,
                "eval_scheme": eval_scheme,
                "capital_tier_rmb": int(round(capital_rmb)),
                "sample_hash_id": hid,
                "symbol": sym,
                "side": np.int8(sd),
                "strategy_tag": stg,
                "tf": str(df_s3["tf"].iat[r_pos]),
                "entry_ts": int(ev_ts),
                "exit_ts": int(trade_xts),
                "decision_status": status_code,
                "accepted": np.int8(1 if status_code == "ACCEPTED" else 0),
                "decision_equity_realized_rmb": float(e_t),
                "decision_peak_equity_rmb": float(e_peak),
                "r_unit_frac": float(r_unit),
                "stop_1lot_rmb": float(stop_1lot),
                "margin_1lot_rmb": float(margin_1lot),
                "lots": np.int32(lots),
                "open_risk_after_pct": float(100.0 * (open_risk_before + pos_risk_rmb) / max(e_t, 1e-9)) if status_code == "ACCEPTED" else float(100.0 * open_risk_before / max(e_t, 1e-9)),
                "open_margin_after_pct": float(100.0 * (open_margin_before + pos_margin_rmb) / max(e_t, 1e-9)) if status_code == "ACCEPTED" else float(100.0 * open_margin_before / max(e_t, 1e-9)),
                "requested_exit_rule": req_rule,
                "routed_exit_variant": routed_variant,
                "candidate_1lot_net_2t_r": float(cand_ref_net_r),
                "executed_net_2t_r": float(trade_net_r) if status_code == "ACCEPTED" else np.nan,
                "realized_pnl_rmb": float(pnl_rmb),
                "y_garbage": np.int8(yg_all[r_pos]),
                "y_fattail_realized": np.int8(yfr_all[r_pos]),
            }
        )

    # Account for unrecovered underwater duration at the end of the evaluation horizon!
    if e_realized < e_peak - 1e-12:
        end_uw = max(0, int(d_end_period) - peak_d_idx)
        if end_uw > max_underwater_days:
            max_underwater_days = end_uw

    # Compute streak, rolling-200 P95 losing streak, monthly trade count, and monthly net total R
    n_acc = len(settled_trades_chrono)
    pnl_seq = np.array([float(t["pnl_rmb"]) for t in settled_trades_chrono], dtype=np.float64)
    r_seq = np.array([float(t["net_2t_r"]) for t in settled_trades_chrono], dtype=np.float64)
    is_loss = (pnl_seq < 0.0)

    def _max_consec_true(mask_b: np.ndarray) -> int:
        best_c = 0
        cur_c = 0
        for b_v in mask_b.tolist():
            if b_v:
                cur_c += 1
                if cur_c > best_c:
                    best_c = cur_c
            else:
                cur_c = 0
        return best_c

    hist_max_loss_cnt = _max_consec_true(is_loss)
    if n_acc >= 200:
        win_streaks = [_max_consec_true(is_loss[i : i + 200]) for i in range(0, n_acc - 200 + 1)]
        p95_200_loss_cnt = float(np.quantile(win_streaks, 0.95))
    elif n_acc > 0:
        rng_s = np.random.default_rng(2026122606)
        draws_s = rng_s.choice(is_loss, size=(1000, min(200, n_acc)), replace=True)
        p95_200_loss_cnt = float(np.quantile([_max_consec_true(row) for row in draws_s], 0.95))
    else:
        p95_200_loss_cnt = 0.0

    max_loss_rmb = 0.0
    cur_loss_rmb = 0.0
    for pv in pnl_seq.tolist():
        if pv < 0.0:
            cur_loss_rmb += -pv
            if cur_loss_rmb > max_loss_rmb:
                max_loss_rmb = cur_loss_rmb
        else:
            cur_loss_rmb = 0.0

    max_loss_pct_cap = 100.0 * max_loss_rmb / float(capital_rmb)
    max_dd_pct_100 = 100.0 * max_dd_pct
    uw_months = float(max_underwater_days) / 21.0
    monthly_trades = float(n_acc) / float(n_months)
    monthly_net_total_r = float(np.sum(r_seq)) / float(n_months) if n_acc > 0 else 0.0

    # Section 5.2 #4 survivability 5 red lines + 2 output baselines
    s_line1 = bool(p95_200_loss_cnt <= 11.0)
    s_line2 = bool(max_loss_pct_cap <= 12.0)
    s_line3 = bool(max_dd_pct_100 <= 20.0)
    s_line4 = bool(max_underwater_days <= 126)
    s_line5 = bool(peak_margin_pct <= 45.0)
    o_line6_freq = bool(monthly_trades >= 12.0)
    o_line7_netr = bool(monthly_net_total_r >= 2.0)
    all_surv_and_out_pass = bool(
        s_line1 and s_line2 and s_line3 and s_line4 and s_line5 and o_line6_freq and o_line7_netr
    )

    surv_summary = {
        "config_id": config_id,
        "eval_scheme": eval_scheme,
        "ledger_mode": "Real_Integer_Lot_Ledger",
        "capital_tier_rmb": int(round(capital_rmb)),
        "horizon_months": round(float(n_months), 1),
        "n_candidates_35k_pool": n_cand,
        "n_accepted_trades": n_acc,
        "n_rejected_trades": n_cand - n_acc,
        "acceptance_rate_pct": round(100.0 * float(n_acc) / max(1, n_cand), 4),
        "executed_winrate_pct": round(100.0 * float(np.mean(r_seq > 0.0)), 4) if n_acc > 0 else 0.0,
        "executed_mean_net_2t_r": round(float(np.mean(r_seq)), 6) if n_acc > 0 else 0.0,
        "executed_total_net_2t_r": round(float(np.sum(r_seq)), 3),
        "monthly_trades": round(monthly_trades, 3),
        "monthly_net_total_r": round(monthly_net_total_r, 4),
        "final_equity_rmb": round(e_realized, 2),
        "net_profit_rmb": round(e_realized - capital_rmb, 2),
        "net_return_pct": round(100.0 * (e_realized - capital_rmb) / capital_rmb, 3),
        "p95_rolling200_max_losing_streak_trades": round(p95_200_loss_cnt, 2),
        "hist_max_losing_streak_trades": hist_max_loss_cnt,
        "max_losing_streak_rmb": round(max_loss_rmb, 2),
        "max_losing_streak_pct_initial_cap": round(max_loss_pct_cap, 3),
        "max_equity_drawdown_pct": round(max_dd_pct_100, 3),
        "max_underwater_trading_days": max_underwater_days,
        "max_underwater_months_equiv": round(uw_months, 3),
        "peak_margin_utilization_pct": round(peak_margin_pct, 3),
        "peak_open_risk_pct": round(peak_open_risk_pct, 3),
        "max_concurrent_same_sym_side": max_concurrent_same_sym_side,
        "pass_red1_p95_streak_le11": s_line1,
        "pass_red2_streak_rmb_le12pct": s_line2,
        "pass_red3_maxdd_le20pct": s_line3,
        "pass_red4_underwater_le126d": s_line4,
        "pass_red5_margin_le45pct": s_line5,
        "pass_out6_monthly_trades_ge12": o_line6_freq,
        "pass_out7_monthly_net_r_ge2": o_line7_netr,
        "ALL_SMALLCAP_GATES_PASS": all_surv_and_out_pass,
    }

    # Build Section 5.2 #3 Rejection Audit rows (4 mutually exclusive reasons + ALL_REJECTED + ALL_ACCEPTED + ALL_CANDIDATES)
    df_l = pd.DataFrame(ledger_rows)
    rej_audit_rows: List[Dict[str, Any]] = []
    buckets = [
        ("ALL_CANDIDATES", np.ones(len(df_l), dtype=bool)),
        ("ALL_ACCEPTED", df_l["decision_status"].to_numpy() == "ACCEPTED"),
        ("ALL_REJECTED", df_l["decision_status"].to_numpy() != "ACCEPTED"),
        ("rej_same_sym_side_overlap", df_l["decision_status"].to_numpy() == "rej_same_sym_side_overlap"),
        ("rej_wide_1lot_stop_gt_1p5pct", df_l["decision_status"].to_numpy() == "rej_wide_1lot_stop_gt_1p5pct"),
        ("rej_open_risk_cap_3pct", df_l["decision_status"].to_numpy() == "rej_open_risk_cap_3pct"),
        ("rej_margin_cap_45pct", df_l["decision_status"].to_numpy() == "rej_margin_cap_45pct"),
    ]
    for b_name, b_m in buckets:
        nb_i = int(np.sum(b_m))
        sub_b = df_l.loc[b_m]
        rej_audit_rows.append(
            {
                "config_id": config_id,
                "eval_scheme": eval_scheme,
                "capital_tier_rmb": int(round(capital_rmb)),
                "audit_bucket": b_name,
                "n_trades": nb_i,
                "share_of_candidates_pct": round(100.0 * float(nb_i) / max(1, n_cand), 4),
                "mean_candidate_1lot_net_2t_r": round(float(sub_b["candidate_1lot_net_2t_r"].mean()), 6) if nb_i > 0 else "",
                "mean_executed_net_2t_r": (
                    round(float(sub_b["executed_net_2t_r"].mean()), 6)
                    if (nb_i > 0 and b_name == "ALL_ACCEPTED")
                    else ""
                ),
                "garbage_rate_pct": round(100.0 * float(sub_b["y_garbage"].mean()), 4) if nb_i > 0 else "",
                "realized_fattail_rate_pct": round(100.0 * float(sub_b["y_fattail_realized"].mean()), 4) if nb_i > 0 else "",
            }
        )

    return surv_summary, rej_audit_rows, ledger_rows


def main() -> int:
    t0 = time.perf_counter()
    for d in ("tables", "evidence", "predictions", "logs"):
        (WO3_ROOT / d).mkdir(parents=True, exist_ok=True)

    print("[Task D] Loading locked Stage 2 (E_best) & Stage 3 (F_best) artifacts (M = 0, zero re-selection)...", flush=True)
    s2_meta_json = json.loads((WO3_ROOT / "evidence" / "task_c_s2_summary.json").read_text(encoding="utf-8"))
    s3_meta_json = json.loads((WO3_ROOT / "evidence" / "task_b_s3_summary.json").read_text(encoding="utf-8"))

    f_best_id = str(s2_meta_json["locked_selection"]["f_best_id"])
    e_best_id = str(s3_meta_json["locked_selection"]["e_best_id"])
    f_prior_2018 = str(s2_meta_json["locked_selection"]["causal_prior_year_selector_for_task_d"]["2018_from_2017_wf"])
    f_prior_2019 = str(s2_meta_json["locked_selection"]["causal_prior_year_selector_for_task_d"]["2019_from_2017_2018_wf"])
    e_prior_2018 = str(s3_meta_json["locked_selection"]["causal_prior_year_selector_for_task_d"]["2018_from_2016_2017"])
    e_prior_2019 = str(s3_meta_json["locked_selection"]["causal_prior_year_selector_for_task_d"]["2019_from_2016_2018"])

    print(
        f"  Locked F_best={f_best_id} | Locked E_best={e_best_id} "
        f"| PriorSelector 2018=({f_prior_2018}, {e_prior_2018}), 2019=({f_prior_2019}, {e_prior_2019})",
        flush=True,
    )

    df_s3 = pd.read_parquet(WO3_ROOT / "predictions" / "paired_s3_exits_primary.parquet")
    n_prim = len(df_s3)
    assert n_prim == 58846
    if "exit_close_ts" not in df_s3.columns:
        df_s3["exit_close_ts"] = df_s3["E0_exit_close_ts"].to_numpy(dtype=np.int64)

    # Load ONLY `sample_hash_id`, `friction_r_2t`, `risk_atr60_ratio` from sealed `X_pot1_core5_eval_pass_only.parquet`
    meta_prim_mask = (
        pd.read_parquet(
            WO2_ROOT / "features" / "META_pot1_core5_eval_pass_only.parquet",
            columns=["is_near_miss", "is_non_overlapping_primary"],
        )
        .eval("is_near_miss == 0 and is_non_overlapping_primary == 1")
        .to_numpy()
    )
    df_x_fric = (
        pd.read_parquet(
            WO2_ROOT / "features" / "X_pot1_core5_eval_pass_only.parquet",
            columns=["sample_hash_id", "friction_r_2t", "risk_atr60_ratio"],
        )
        .loc[meta_prim_mask]
        .reset_index(drop=True)
    )
    if df_x_fric["sample_hash_id"].astype(str).tolist() != df_s3["sample_hash_id"].astype(str).tolist():
        raise RuntimeError("X_FRIC_SAMPLE_HASH_ID_ALIGNMENT_MISMATCH")

    kappa_sl = df_x_fric["friction_r_2t"].to_numpy(dtype=np.float64)
    kappa_atr60 = kappa_sl * df_x_fric["risk_atr60_ratio"].to_numpy(dtype=np.float64)
    del df_x_fric

    # Load required model slices from `predictions/oof_s2_all_models.parquet`
    needed_models = sorted({f_best_id, "L2_EqualRankBlend_L1L2", f_prior_2018, f_prior_2019, "M0_Stratum_Friction"})
    df_oof_sub = pd.read_parquet(
        WO3_ROOT / "predictions" / "oof_s2_all_models.parquet",
        columns=["model_id", "eval_scheme", "sample_hash_id", "score", "pass_p65", "pass_p65_fric025"],
        filters=[("model_id", "in", needed_models)],
    )
    pa.default_memory_pool().release_unused()

    hid_to_pos = {h: i for i, h in enumerate(df_s3["sample_hash_id"].astype(str).tolist())}
    s2_scores: Dict[Tuple[str, str], np.ndarray] = {}
    s2_p65: Dict[Tuple[str, str], np.ndarray] = {}
    s2_p65_lf: Dict[Tuple[str, str], np.ndarray] = {}

    for (m_id, sch), grp in df_oof_sub.groupby(["model_id", "eval_scheme"], observed=True):
        sc_arr = np.full(n_prim, np.nan, dtype=np.float64)
        p_arr = np.full(n_prim, -1, dtype=np.int8)
        plf_arr = np.full(n_prim, -1, dtype=np.int8)
        idxs = np.array([hid_to_pos[str(h)] for h in grp["sample_hash_id"].tolist()], dtype=np.int64)
        sc_arr[idxs] = grp["score"].to_numpy(dtype=np.float64)
        p_arr[idxs] = grp["pass_p65"].to_numpy(dtype=np.int8)
        plf_arr[idxs] = grp["pass_p65_fric025"].to_numpy(dtype=np.int8)
        s2_scores[(str(m_id), str(sch))] = sc_arr
        s2_p65[(str(m_id), str(sch))] = p_arr
        s2_p65_lf[(str(m_id), str(sch))] = plf_arr
    del df_oof_sub
    gc.collect()

    yrs_all = df_s3["year"].to_numpy(dtype=np.int32)
    wf_mask = (yrs_all >= 2017)
    wf_18_19_mask = (yrs_all >= 2018)
    low_fric_025_mask = (df_s3["friction_r_2t"].to_numpy(dtype=np.float64) <= 0.25 + 1e-12)

    # ------------------------------------------------------------------
    # Step 1: Zero-DOF Dual Dimensionless Friction Gate Stratified Audit (`M = 0`)
    # ------------------------------------------------------------------
    print("[Task D] Building Zero-DOF Dual-Friction Gate Stratified Audit (`dual_friction_gate_stratified_audit.csv`)...", flush=True)
    df_dual_fric_audit, dual_pass_mask, dual_fric_diag = build_dual_friction_gate_stratified_audit(
        df_s3,
        kappa_sl,
        kappa_atr60,
        s2_p65[(f_best_id, "cv4_purged")],
        s2_p65[(f_best_id, "rolling_wf")],
        wf_mask,
    )
    dual_csv_fp = WO3_ROOT / "tables" / "dual_friction_gate_stratified_audit.csv"
    df_dual_fric_audit.to_csv(dual_csv_fp, index=False)

    # ------------------------------------------------------------------
    # Step 2: Section 5.1 Orthogonal 2x2 Assembly Table (+ 2 Anti-Winner's-Curse + DualFric PreGate)
    # ------------------------------------------------------------------
    print("[Task D] Building Orthogonal 2x2 Assembly Table (`task_d_s2_x_s3_orthogonal_2x2.csv`)...", flush=True)
    cids_all = df_s3["wave_cluster_id_primary"].to_numpy(dtype=np.int64)
    ts_all = df_s3["entry_close_ts"].to_numpy(dtype=np.int64)
    yg_all = df_s3["y_garbage"].to_numpy(dtype=np.float64)
    yfb_all = df_s3["y_fattail_barrier"].to_numpy(dtype=np.float64)
    yfr_all = df_s3["y_fattail_realized"].to_numpy(dtype=np.float64)

    # Construct Causal_PriorYear_Selector masks & exit vectors on 2018-2019 rolling_wf
    prior_sel_p65_all = np.full(n_prim, -1, dtype=np.int8)
    prior_sel_p65_lf = np.full(n_prim, -1, dtype=np.int8)
    prior_sel_score = np.full(n_prim, np.nan, dtype=np.float64)
    prior_sel_exit_rules = ["E0"] * n_prim
    prior_sel_net_r = np.zeros(n_prim, dtype=np.float64)
    prior_sel_gross_r = np.zeros(n_prim, dtype=np.float64)

    for yr_p, f_p, e_p in ((2018, f_prior_2018, e_prior_2018), (2019, f_prior_2019, e_prior_2019)):
        my = (yrs_all == yr_p)
        prior_sel_p65_all[my] = s2_p65[(f_p, "rolling_wf")][my]
        prior_sel_p65_lf[my] = s2_p65_lf[(f_p, "rolling_wf")][my]
        prior_sel_score[my] = s2_scores[(f_p, "rolling_wf")][my]
        prior_sel_net_r[my] = df_s3.loc[my, f"{e_p}_net_2t_r"].to_numpy(dtype=np.float64)
        prior_sel_gross_r[my] = df_s3.loc[my, f"{e_p}_gross_r"].to_numpy(dtype=np.float64)
        for idx_i in np.flatnonzero(my):
            prior_sel_exit_rules[idx_i] = e_p

    assembly_rows: List[Dict[str, Any]] = []
    for sch in ("rolling_wf", "cv4_purged"):
        sch_mask_base = wf_mask if sch == "rolling_wf" else np.ones(n_prim, dtype=bool)
        n_yrs_base = 3.0 if sch == "rolling_wf" else 4.0

        for dom_name, dom_mask, p65_dict in (
            ("ALL_PRIMARY_GE4_TICKS", np.ones(n_prim, dtype=bool), s2_p65),
            ("MAIN_LOW_FRICTION_LE_025R", low_fric_025_mask, s2_p65_lf),
        ):
            base_m = sch_mask_base & dom_mask
            n_denom = int(np.sum(base_m))
            n_fatb_den = max(1, int(np.sum(yfb_all[base_m] == 1)))
            n_fatr_den = max(1, int(np.sum(yfr_all[base_m] == 1)))
            r0_base_mean = float(np.mean(df_s3.loc[base_m, "E0_net_2t_r"]))

            fb_keep = (p65_dict[(f_best_id, sch)] == 1)
            ap_keep = (p65_dict[("L2_EqualRankBlend_L1L2", sch)] == 1)

            row_specs: List[Tuple[str, int, np.ndarray, np.ndarray, np.ndarray, float]] = [
                (
                    "1_Raw_Pass_x_E0",
                    1,
                    base_m,
                    base_m,
                    df_s3["E0_net_2t_r"].to_numpy(dtype=np.float64),
                    n_yrs_base,
                ),
                (
                    f"2_F_best({f_best_id})_p65_x_E0",
                    1,
                    base_m,
                    base_m & fb_keep,
                    df_s3["E0_net_2t_r"].to_numpy(dtype=np.float64),
                    n_yrs_base,
                ),
                (
                    f"3_Raw_Pass_x_E_best({e_best_id})",
                    1,
                    base_m,
                    base_m,
                    df_s3[f"{e_best_id}_net_2t_r"].to_numpy(dtype=np.float64),
                    n_yrs_base,
                ),
                (
                    f"4_F_best({f_best_id})_p65_x_E_best({e_best_id})",
                    1,
                    base_m,
                    base_m & fb_keep,
                    df_s3[f"{e_best_id}_net_2t_r"].to_numpy(dtype=np.float64),
                    n_yrs_base,
                ),
                (
                    "5_A_Priori_Default(L2_EqualRankBlend_L1L2_p65_x_E4a)",
                    1,
                    base_m,
                    base_m & ap_keep,
                    df_s3["E4a_net_2t_r"].to_numpy(dtype=np.float64),
                    n_yrs_base,
                ),
            ]

            if sch == "rolling_wf":
                m_1819 = wf_18_19_mask & dom_mask
                pr_keep = (prior_sel_p65_all == 1) if dom_name == "ALL_PRIMARY_GE4_TICKS" else (prior_sel_p65_lf == 1)
                row_specs.append(
                    (
                        "6_Causal_PriorYear_Selector_p65_x_PriorYear_Exit(2018_2019)",
                        1,
                        m_1819,
                        m_1819 & pr_keep,
                        prior_sel_net_r,
                        2.0,
                    )
                )
                # Matched 2018-2019 window of (F_best, E_best) to measure exact Winner's Curse Haircut
                row_specs.append(
                    (
                        f"6b_Matched_2018_2019_PostHoc_F_best_x_E_best_Ref",
                        0,
                        m_1819,
                        m_1819 & fb_keep,
                        df_s3[f"{e_best_id}_net_2t_r"].to_numpy(dtype=np.float64),
                        2.0,
                    )
                )

            # Non-gating physical pre-filter comparison rows (`DualFric_PreGate + F_best_p65`)
            row_specs.extend(
                [
                    (
                        f"7_NonGating_DualFric_PreGate_plus_F_best_p65_x_E0_1lot_equiv",
                        0,
                        base_m,
                        base_m & dual_pass_mask & fb_keep,
                        df_s3["E0_1lot_equiv_net_2t_r"].to_numpy(dtype=np.float64),
                        n_yrs_base,
                    ),
                    (
                        f"8_NonGating_DualFric_PreGate_plus_F_best_p65_x_E_best({e_best_id})",
                        0,
                        base_m,
                        base_m & dual_pass_mask & fb_keep,
                        df_s3[f"{e_best_id}_net_2t_r"].to_numpy(dtype=np.float64),
                        n_yrs_base,
                    ),
                ]
            )

            for r_lbl, is_stat, den_m, sel_m, r_vec, ny_span in row_specs:
                n_den_r = int(np.sum(den_m))
                n_sel_r = int(np.sum(sel_m))
                r_sel = r_vec[sel_m]
                r0_den_mean = float(np.mean(df_s3.loc[den_m, "E0_net_2t_r"]))
                hist_dd, p95_dd = _chrono_cluster_p95_maxdd_r(
                    cids_all[sel_m], ts_all[sel_m], r_sel, n_boot=2000, seed=2026122605
                )
                ann_tot_r = float(np.sum(r_sel)) / float(ny_span)
                rcal = ann_tot_r / max(p95_dd, 1e-9)

                assembly_rows.append(
                    {
                        "eval_scheme": sch,
                        "domain": dom_name,
                        "assembly_row": r_lbl,
                        "is_statutory_row": is_stat,
                        "n_denom": n_den_r,
                        "n_selected": n_sel_r,
                        "keep_rate_vs_denom": round(float(n_sel_r) / max(1, n_den_r), 6),
                        "neff_w10_selected": int(compute_neff_w10(df_s3.loc[sel_m])) if n_sel_r > 0 else 0,
                        "winrate_net_2t": round(float(np.mean(r_sel > 0.0)), 6) if n_sel_r > 0 else 0.0,
                        "garbage_rate_entry": round(float(np.mean(yg_all[sel_m])), 6) if n_sel_r > 0 else 0.0,
                        "fattail_barrier_recall_vs_denom_pct": round(
                            100.0 * float(np.sum(yfb_all[sel_m] == 1)) / max(1, int(np.sum(yfb_all[den_m] == 1))), 3
                        ),
                        "mean_net_2t_r": round(float(np.mean(r_sel)), 6) if n_sel_r > 0 else 0.0,
                        "delta_vs_raw_e0_r": round(float(np.mean(r_sel)) - r0_den_mean, 6) if n_sel_r > 0 else 0.0,
                        "mean_cap3_1p2_r": round(float(np.mean(np.clip(r_sel, -1.2, 3.0))), 6) if n_sel_r > 0 else 0.0,
                        "total_net_2t_r": round(float(np.sum(r_sel)), 3),
                        "annualized_net_total_r": round(ann_tot_r, 3),
                        "hist_chrono_cluster_maxdd_r": round(hist_dd, 3),
                        "p95_chrono_cluster_maxdd_r": round(p95_dd, 3),
                        "r_calmar": round(rcal, 6),
                    }
                )

    df_assembly = pd.DataFrame(assembly_rows)
    df_assembly.to_csv(WO3_ROOT / "tables" / "task_d_s2_x_s3_orthogonal_2x2.csv", index=False)

    # ------------------------------------------------------------------
    # Step 3: `35,000 RMB` & `20,000 RMB` Real Integer-Lot Survivability & Rejection Audit
    # ------------------------------------------------------------------
    print("[Task D] Running 35,000 RMB & 20,000 RMB Dual-Event Priority-Queue Survivability Ledgers...", flush=True)
    univ_df = pd.read_csv(WO1_ROOT / "tables" / "task_b_symbol_universe.csv")
    cu_map = {str(r["symbol"]): float(r["contract_unit"]) for _, r in univ_df.iterrows()}
    cu_by_row = np.array([cu_map[str(s)] for s in df_s3["symbol"].tolist()], dtype=np.float64)

    cal = Pre20TradingCalendar()
    d_2016_lo = min(idx for d, idx in cal.date_to_idx.items() if d.startswith("2016-"))
    d_2017_lo = min(idx for d, idx in cal.date_to_idx.items() if d.startswith("2017-"))
    d_2018_lo = min(idx for d, idx in cal.date_to_idx.items() if d.startswith("2018-"))
    d_2019_hi = max(idx for d, idx in cal.date_to_idx.items() if d.startswith("2019-"))

    in35_mask = (df_s3["in_35k_subpool"].to_numpy() == 1)
    assert int(df_s3.loc[in35_mask, "symbol"].nunique()) == 17

    # Deterministic tie-broken chronological fallback score for `Raw_Pass` configurations (`M0` friction tie-break)
    raw_order_score_wf = s2_scores[(f_best_id, "rolling_wf")].copy()
    raw_order_score_cv4 = s2_scores[(f_best_id, "cv4_purged")].copy()

    smallcap_configs: List[Tuple[str, str, float, int, int, np.ndarray, np.ndarray, List[str]]] = [
        # Core statutory rolling_wf 2017-2019 (36 months)
        (
            "1_Raw_Pass_x_E0",
            "rolling_wf_2017_2019",
            36.0,
            d_2017_lo,
            d_2019_hi,
            np.flatnonzero(in35_mask & wf_mask),
            raw_order_score_wf,
            ["E0"] * n_prim,
        ),
        (
            f"2_F_best({f_best_id})_p65_x_E0",
            "rolling_wf_2017_2019",
            36.0,
            d_2017_lo,
            d_2019_hi,
            np.flatnonzero(in35_mask & wf_mask & (s2_p65[(f_best_id, "rolling_wf")] == 1)),
            s2_scores[(f_best_id, "rolling_wf")],
            ["E0"] * n_prim,
        ),
        (
            f"3_Raw_Pass_x_E_best({e_best_id})",
            "rolling_wf_2017_2019",
            36.0,
            d_2017_lo,
            d_2019_hi,
            np.flatnonzero(in35_mask & wf_mask),
            raw_order_score_wf,
            [e_best_id] * n_prim,
        ),
        (
            f"4_F_best({f_best_id})_p65_x_E_best({e_best_id})",
            "rolling_wf_2017_2019",
            36.0,
            d_2017_lo,
            d_2019_hi,
            np.flatnonzero(in35_mask & wf_mask & (s2_p65[(f_best_id, "rolling_wf")] == 1)),
            s2_scores[(f_best_id, "rolling_wf")],
            [e_best_id] * n_prim,
        ),
        (
            f"4b_BranchB_LowFric025_F_best_p65_x_E_best({e_best_id})",
            "rolling_wf_2017_2019",
            36.0,
            d_2017_lo,
            d_2019_hi,
            np.flatnonzero(in35_mask & wf_mask & low_fric_025_mask & (s2_p65_lf[(f_best_id, "rolling_wf")] == 1)),
            s2_scores[(f_best_id, "rolling_wf")],
            [e_best_id] * n_prim,
        ),
        (
            "5_A_Priori_Default(L2_EqualRankBlend_L1L2_p65_x_E4a)",
            "rolling_wf_2017_2019",
            36.0,
            d_2017_lo,
            d_2019_hi,
            np.flatnonzero(in35_mask & wf_mask & (s2_p65[("L2_EqualRankBlend_L1L2", "rolling_wf")] == 1)),
            s2_scores[("L2_EqualRankBlend_L1L2", "rolling_wf")],
            ["E4a"] * n_prim,
        ),
        (
            "6_Causal_PriorYear_Selector_p65_x_PriorYear_Exit",
            "rolling_wf_2018_2019",
            24.0,
            d_2018_lo,
            d_2019_hi,
            np.flatnonzero(in35_mask & wf_18_19_mask & (prior_sel_p65_all == 1)),
            prior_sel_score,
            prior_sel_exit_rules,
        ),
        # Non-gating DualFric_PreGate comparison rows
        (
            "7_NonGating_DualFric_PreGate_plus_F_best_p65_x_E0_1lot_equiv",
            "rolling_wf_2017_2019",
            36.0,
            d_2017_lo,
            d_2019_hi,
            np.flatnonzero(in35_mask & wf_mask & dual_pass_mask & (s2_p65[(f_best_id, "rolling_wf")] == 1)),
            s2_scores[(f_best_id, "rolling_wf")],
            ["E0"] * n_prim,
        ),
        (
            f"8_NonGating_DualFric_PreGate_plus_F_best_p65_x_E_best({e_best_id})",
            "rolling_wf_2017_2019",
            36.0,
            d_2017_lo,
            d_2019_hi,
            np.flatnonzero(in35_mask & wf_mask & dual_pass_mask & (s2_p65[(f_best_id, "rolling_wf")] == 1)),
            s2_scores[(f_best_id, "rolling_wf")],
            [e_best_id] * n_prim,
        ),
        # Full 4-year cv4_purged 2016-2019 cross-check on joint (F_best, E_best) & DualFric
        (
            f"4_F_best({f_best_id})_p65_x_E_best({e_best_id})",
            "cv4_purged_2016_2019",
            48.0,
            d_2016_lo,
            d_2019_hi,
            np.flatnonzero(in35_mask & (s2_p65[(f_best_id, "cv4_purged")] == 1)),
            raw_order_score_cv4,
            [e_best_id] * n_prim,
        ),
        (
            "7_NonGating_DualFric_PreGate_plus_F_best_p65_x_E0_1lot_equiv",
            "cv4_purged_2016_2019",
            48.0,
            d_2016_lo,
            d_2019_hi,
            np.flatnonzero(in35_mask & dual_pass_mask & (s2_p65[(f_best_id, "cv4_purged")] == 1)),
            raw_order_score_cv4,
            ["E0"] * n_prim,
        ),
    ]

    surv_rows: List[Dict[str, Any]] = []
    rej_rows: List[Dict[str, Any]] = []
    all_ledger_rows: List[Dict[str, Any]] = []

    for cfg_id, sch_lbl, n_mo, d_lo, d_hi, c_idxs, sc_vec, ex_rules in smallcap_configs:
        for cap_rmb in (35000.0, 20000.0):
            s_rec, r_recs, l_recs = simulate_smallcap_dual_event_ledger(
                config_id=cfg_id,
                eval_scheme=sch_lbl,
                capital_rmb=cap_rmb,
                n_months=n_mo,
                d_start_period=d_lo,
                d_end_period=d_hi,
                cand_indices=c_idxs,
                df_s3=df_s3,
                scores_tilde=sc_vec,
                exit_rule_by_row=ex_rules,
                contract_unit_by_row=cu_by_row,
            )
            surv_rows.append(s_rec)
            rej_rows.extend(r_recs)
            all_ledger_rows.extend(l_recs)

        # Auxiliary Normalized_1Pct_R_Ledger (no 1-lot discretization / wide-stop 1.5% rejection, max 3 concurrent open trades)
        heap_n: List[Tuple[int, int, Any, str, Any]] = []
        for rp in c_idxs.tolist():
            heapq.heappush(heap_n, (int(df_s3["entry_close_ts"].iat[rp]), 1, -float(sc_vec[rp]), str(df_s3["sample_hash_id"].iat[rp]), int(rp)))
        open_n: Dict[Tuple[str, int], float] = {}
        e_norm = 35000.0
        ep_norm = 35000.0
        mdd_norm = 0.0
        acc_r_norm: List[float] = []
        seq_n = 0
        while heap_n:
            ts_n, rk_n, _, _, pl_n = heapq.heappop(heap_n)
            if rk_n == 0:
                pnl_n = open_n.pop(pl_n)
                e_norm += pnl_n
                if e_norm > ep_norm:
                    ep_norm = e_norm
                else:
                    mdd_norm = max(mdd_norm, (ep_norm - e_norm) / max(ep_norm, 1e-9))
                continue
            rp = int(pl_n)
            pk = (str(df_s3["symbol"].iat[rp]), int(df_s3["side"].iat[rp]))
            if pk in open_n or len(open_n) >= 3:
                continue
            ru_n = 0.005 if ((e_norm - ep_norm) / max(ep_norm, 1e-9) <= -0.15 + 1e-12) else 0.010
            rv_n = float(df_s3[f"{ex_rules[rp]}_net_2t_r"].iat[rp])
            xt_n = int(df_s3[f"{ex_rules[rp]}_exit_close_ts"].iat[rp])
            open_n[pk] = (ru_n * e_norm) * rv_n
            acc_r_norm.append(rv_n)
            seq_n += 1
            heapq.heappush(heap_n, (xt_n, 0, seq_n, "", pk))

        surv_rows.append(
            {
                "config_id": cfg_id,
                "eval_scheme": sch_lbl,
                "ledger_mode": "Normalized_1Pct_R_Aux_Ledger",
                "capital_tier_rmb": 35000,
                "horizon_months": round(float(n_mo), 1),
                "n_candidates_35k_pool": int(c_idxs.size),
                "n_accepted_trades": len(acc_r_norm),
                "n_rejected_trades": int(c_idxs.size) - len(acc_r_norm),
                "acceptance_rate_pct": round(100.0 * float(len(acc_r_norm)) / max(1, int(c_idxs.size)), 4),
                "executed_winrate_pct": round(100.0 * float(np.mean(np.asarray(acc_r_norm) > 0.0)), 4) if acc_r_norm else 0.0,
                "executed_mean_net_2t_r": round(float(np.mean(acc_r_norm)), 6) if acc_r_norm else 0.0,
                "executed_total_net_2t_r": round(float(np.sum(acc_r_norm)), 3),
                "monthly_trades": round(float(len(acc_r_norm)) / float(n_mo), 3),
                "monthly_net_total_r": round(float(np.sum(acc_r_norm)) / float(n_mo), 4) if acc_r_norm else 0.0,
                "final_equity_rmb": round(e_norm, 2),
                "net_profit_rmb": round(e_norm - 35000.0, 2),
                "net_return_pct": round(100.0 * (e_norm - 35000.0) / 35000.0, 3),
                "p95_rolling200_max_losing_streak_trades": "",
                "hist_max_losing_streak_trades": "",
                "max_losing_streak_rmb": "",
                "max_losing_streak_pct_initial_cap": "",
                "max_equity_drawdown_pct": round(100.0 * mdd_norm, 3),
                "max_underwater_trading_days": "",
                "max_underwater_months_equiv": "",
                "peak_margin_utilization_pct": "",
                "peak_open_risk_pct": "",
                "max_concurrent_same_sym_side": 1,
                "pass_red1_p95_streak_le11": "",
                "pass_red2_streak_rmb_le12pct": "",
                "pass_red3_maxdd_le20pct": "",
                "pass_red4_underwater_le126d": "",
                "pass_red5_margin_le45pct": "",
                "pass_out6_monthly_trades_ge12": "",
                "pass_out7_monthly_net_r_ge2": "",
                "ALL_SMALLCAP_GATES_PASS": "",
            }
        )

    df_surv = pd.DataFrame(surv_rows)
    df_surv.to_csv(WO3_ROOT / "tables" / "task_d_smallcap_survivability.csv", index=False)

    df_rej = pd.DataFrame(rej_rows)
    df_rej.to_csv(WO3_ROOT / "tables" / "task_d_smallcap_rejection_audit.csv", index=False)

    df_ledger = pd.DataFrame(all_ledger_rows)
    ledger_fp = WO3_ROOT / "predictions" / "smallcap_35k_20k_ledger.parquet"
    df_ledger.to_parquet(ledger_fp, index=False, compression="zstd")
    ledger_sha256 = _sha256_file(ledger_fp)
    ledger_bytes = int(ledger_fp.stat().st_size)
    ledger_total_rows = len(df_ledger)
    del df_ledger, all_ledger_rows
    pa.default_memory_pool().release_unused()
    gc.collect()

    # ------------------------------------------------------------------
    # Step 4: Section 5.3 Hard-Coded Statutory Final Verdict Router
    # ------------------------------------------------------------------
    s2_full_pass5 = len(s2_meta_json["locked_selection"]["models_passing_all_5_gates_full_pool"]) > 0
    s2_lf025_pass5 = len(s2_meta_json["locked_selection"]["models_passing_all_5_gates_low_friction_025"]) > 0
    s3_pass4 = len(s3_meta_json["locked_selection"]["rules_passing_all_4_gates"]) > 0

    joint_35k_row = next(
        r
        for r in surv_rows
        if r["config_id"] == f"4_F_best({f_best_id})_p65_x_E_best({e_best_id})"
        and r["eval_scheme"] == "rolling_wf_2017_2019"
        and r["ledger_mode"] == "Real_Integer_Lot_Ledger"
        and r["capital_tier_rmb"] == 35000
    )
    lf_35k_row = next(
        r
        for r in surv_rows
        if r["config_id"] == f"4b_BranchB_LowFric025_F_best_p65_x_E_best({e_best_id})"
        and r["eval_scheme"] == "rolling_wf_2017_2019"
        and r["ledger_mode"] == "Real_Integer_Lot_Ledger"
        and r["capital_tier_rmb"] == 35000
    )
    s3only_35k_row = next(
        r
        for r in surv_rows
        if r["config_id"] == f"3_Raw_Pass_x_E_best({e_best_id})"
        and r["eval_scheme"] == "rolling_wf_2017_2019"
        and r["ledger_mode"] == "Real_Integer_Lot_Ledger"
        and r["capital_tier_rmb"] == 35000
    )

    # Check Section 5.3 surrender thresholds across all 12 S2 models on Friction_R <= 0.25R & all 8 S3 rules
    lf_gate_map = s2_meta_json["gate_matrix_low_friction_025"]
    cand_12_names = [k for k, v in lf_gate_map.items() if int(v["is_candidate_ticket"]) == 1]
    best_s2_garb_drop_pp_lf = min(float(lf_gate_map[m]["delta_garbage_pp_cv4"]) for m in cand_12_names)
    any_s2_breaks_garb_surrender = any(
        float(lf_gate_map[m]["delta_garbage_pp_cv4"]) <= -2.5 and float(lf_gate_map[m]["q15_garb"]) <= 0.05
        for m in cand_12_names
    )
    best_s2_wf_delta_net_lf = max(float(lf_gate_map[m]["delta_net_2t_r_wf"]) for m in cand_12_names)

    s3_rule_map = s3_meta_json["primary_58846_results_by_rule"]
    cand_8_exits = [k for k, v in s3_rule_map.items() if int(v["is_candidate_ticket"]) == 1]
    best_s3_delta_net = max(float(s3_rule_map[e]["delta_net_2t_r_2016_2019"]) for e in cand_8_exits)
    any_s3_breaks_exit_surrender = any(
        float(s3_rule_map[e]["delta_net_2t_r_2016_2019"]) >= 0.020 and float(s3_rule_map[e]["q_8_bh_fdr"]) <= 0.05
        for e in cand_8_exits
    )

    joint_35k_mean_net_r = float(joint_35k_row["executed_mean_net_2t_r"])

    if s2_full_pass5 and s3_pass4 and bool(joint_35k_row["ALL_SMALLCAP_GATES_PASS"]):
        final_verdict_code = "VERDICT_1_PROMOTE_JOINT_S2_S3_TO_S4"
    elif s2_lf025_pass5 and bool(lf_35k_row["ALL_SMALLCAP_GATES_PASS"]):
        final_verdict_code = "VERDICT_2_PROMOTE_S2_BRANCH_B_FRICTION025_TO_S4"
    elif (
        s3_pass4
        and float(s3only_35k_row["executed_mean_net_2t_r"]) > 0.0
        and bool(s3only_35k_row["pass_red1_p95_streak_le11"])
        and bool(s3only_35k_row["pass_red2_streak_rmb_le12pct"])
        and bool(s3only_35k_row["pass_red3_maxdd_le20pct"])
        and bool(s3only_35k_row["pass_red4_underwater_le126d"])
        and bool(s3only_35k_row["pass_red5_margin_le45pct"])
    ):
        final_verdict_code = "VERDICT_3_PROMOTE_S3_ONLY_BRANCH_A_TO_S4"
    elif (any_s2_breaks_garb_surrender or any_s3_breaks_exit_surrender) and (joint_35k_mean_net_r > 0.0):
        final_verdict_code = "VERDICT_4_PARTIAL_SIGNAL_HOLD_FOR_CLOUD_L3"
    else:
        final_verdict_code = "VERDICT_5_FALSIFIED_SURRENDER_SEAL_LINE"

    # Quantify Winner's Curse Haircut on 2018-2019 rolling_wf
    wc_prior_row = next(
        r
        for r in assembly_rows
        if r["eval_scheme"] == "rolling_wf"
        and r["domain"] == "ALL_PRIMARY_GE4_TICKS"
        and r["assembly_row"].startswith("6_Causal_PriorYear")
    )
    wc_posthoc_row = next(
        r
        for r in assembly_rows
        if r["eval_scheme"] == "rolling_wf"
        and r["domain"] == "ALL_PRIMARY_GE4_TICKS"
        and r["assembly_row"].startswith("6b_Matched_2018_2019")
    )
    winners_curse_haircut_r = round(
        float(wc_posthoc_row["mean_net_2t_r"]) - float(wc_prior_row["mean_net_2t_r"]), 6
    )

    elapsed_s = round(time.perf_counter() - t0, 2)
    peak_rss = _peak_rss_mb()
    if peak_rss > 1100.0:
        raise RuntimeError(f"TASK_D_RSS_EXCEEDED:{peak_rss}>1100.0")

    task_d_summary: Dict[str, Any] = {
        "work_order_id": "WO-3-S2-S3-20261225",
        "task": "Task_D_Zero_Tuning_Assembly_DualFriction_Audit_SmallCap_and_Verdict",
        "executed_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_sec": elapsed_s,
        "peak_rss_mb": peak_rss,
        "scientific_budget_consumed_in_task_d": 0,
        "outer_2020_2023_k_consumed": 0,
        "locked_inputs": {
            "f_best_id": f_best_id,
            "e_best_id": e_best_id,
            "a_priori_default": ["L2_EqualRankBlend_L1L2", "E4a"],
            "causal_prior_year_selector_2018": [f_prior_2018, e_prior_2018],
            "causal_prior_year_selector_2019": [f_prior_2019, e_prior_2019],
            "winners_curse_haircut_2018_2019_r": winners_curse_haircut_r,
        },
        "dual_friction_gate_stratified_audit_summary": dual_fric_diag,
        "smallcap_ledger_parquet": {
            "rel_path": "work/wo3_s2_s3/predictions/smallcap_35k_20k_ledger.parquet",
            "rows": ledger_total_rows,
            "size_bytes": ledger_bytes,
            "sha256": ledger_sha256,
        },
        "final_verdict_routing": {
            "statutory_verdict_code": final_verdict_code,
            "m1_ssl_verdict_code": str(s2_meta_json["m1_adjudication"]["verdict_code"]),
            "s2_full_pool_5gates_pass": s2_full_pass5,
            "s2_low_fric_025_5gates_pass": s2_lf025_pass5,
            "s3_4gates_pass": s3_pass4,
            "best_s2_garbage_reduction_pp_on_fric025": round(best_s2_garb_drop_pp_lf, 4),
            "any_s2_reached_neg2p5pp_surrender_line": any_s2_breaks_garb_surrender,
            "best_s2_wf_delta_net_r_on_fric025": round(best_s2_wf_delta_net_lf, 6),
            "best_s3_paired_delta_net_r": round(best_s3_delta_net, 6),
            "any_s3_reached_pos0p020r_surrender_line": any_s3_breaks_exit_surrender,
            "joint_35k_wf_executed_mean_net_2t_r": round(joint_35k_mean_net_r, 6),
            "joint_35k_wf_net_return_pct": joint_35k_row["net_return_pct"],
            "joint_35k_wf_maxdd_pct": joint_35k_row["max_equity_drawdown_pct"],
            "joint_35k_wf_all_smallcap_gates_pass": bool(joint_35k_row["ALL_SMALLCAP_GATES_PASS"]),
        },
        "smallcap_35k_wf_core_rows": [
            r
            for r in surv_rows
            if r["eval_scheme"].startswith("rolling_wf")
            and r["ledger_mode"] == "Real_Integer_Lot_Ledger"
            and r["capital_tier_rmb"] == 35000
        ],
        "smallcap_20k_wf_core_rows": [
            r
            for r in surv_rows
            if r["eval_scheme"].startswith("rolling_wf")
            and r["ledger_mode"] == "Real_Integer_Lot_Ledger"
            and r["capital_tier_rmb"] == 20000
        ],
    }
    (WO3_ROOT / "evidence" / "task_d_assembly_summary.json").write_text(
        json.dumps(task_d_summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print(f"\n=== [Task D] Statutory Final Verdict: {final_verdict_code} | M1: {s2_meta_json['m1_adjudication']['verdict_code']} ===", flush=True)
    print(f"  Winner's Curse Haircut (2018-2019 WF PostHoc vs CausalPriorYear): {winners_curse_haircut_r:+.6f} R/trade", flush=True)
    print(
        f"  DualFric PreGate (kappa_sl<=0.15 & kappa_atr60<=0.20): pass={dual_fric_diag['all_pool_counts']['dual_pass']:,}/"
        f"{dual_fric_diag['all_pool_counts']['total']:,} ({dual_fric_diag['all_pool_counts']['dual_pass_pct']:.2f}%)",
        flush=True,
    )
    print("\n=== [Task D] 35,000 RMB Real Integer-Lot Survivability (Rolling WF 2017-2019) ===", flush=True)
    for r in task_d_summary["smallcap_35k_wf_core_rows"]:
        print(
            f"  {r['config_id']:<62s} | Acc={r['n_accepted_trades']:4d} ({r['monthly_trades']:5.1f}/mo) "
            f"| MeanR={r['executed_mean_net_2t_r']:+.4f} | MoTotR={r['monthly_net_total_r']:+6.2f} "
            f"| EndEq={r['final_equity_rmb']:8.1f} ({r['net_return_pct']:+6.2f}%) | MaxDD={r['max_equity_drawdown_pct']:5.2f}% "
            f"| PASS={r['ALL_SMALLCAP_GATES_PASS']}",
            flush=True,
        )

    print(f"\n[Task D] COMPLETE in {elapsed_s:.2f}s | RSS={peak_rss:.1f}MB <= 1100MB", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
