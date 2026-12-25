"""L11 Zero-Refit Stability Plateau Projection across ATR x DC x H (2 x 3 x 3 = 18 grid cells).

HARD INVARIANT (L11 / Y16 / LT18):
- ZERO refitting across grid cells (`refit_performed == False`).
- Uses ONLY the frozen OOS probability scores produced by the main-spec model trained on 2016-2017.
- Evaluates on all 18 cells: ATR in {atr14_raw, atr60_raw} x DC in {0.5, 1.0, 2.0} x H in {8, 16, 32}.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence

import numpy as np
from sklearn.metrics import roc_auc_score

from .binding import (
    ATR_SCALES_2,
    HORIZONS_3,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    WAVE_THETA_GRID_3,
    Y2018_START_TS,
    Y2019_START_TS,
)
from .price_waves import compute_l_price_b_segment


def build_18_cell_plateau_labels(
    *,
    bar_df: Any,
    static_cost_table: Dict[str, Dict[str, Any]],
) -> Dict[str, Dict[str, np.ndarray]]:
    """Precompute pure-price L-PRICE-B labels across all 18 (atr_scale, dc, H) grid cells."""
    n_total = len(bar_df)
    grid: Dict[str, Dict[str, np.ndarray]] = {}
    for atr_col in ATR_SCALES_2:
        for dc in WAVE_THETA_GRID_3:
            for h in HORIZONS_3:
                cid = f"{atr_col}__DC{int(round(dc * 10)):02d}__H{h}"
                grid[cid] = {
                    "mature": np.zeros(n_total, dtype=bool),
                    "maturity_ts": np.full(n_total, -1, dtype=np.int64),
                    "task_cont_pos": np.full(n_total, -1, dtype=np.int8),
                    "task_dir_pos": np.full(n_total, -1, dtype=np.int8),
                    "task_exhaust_pos": np.full(n_total, -1, dtype=np.int8),
                }

    for (sym, cid_c, sid), grp in bar_df.groupby(["symbol", "contract_id", "segment_id"], sort=True):
        pos = grp.index.to_numpy()
        b_idxs = grp["bar_idx_in_segment"].to_numpy(dtype=np.int64)
        c_ts = grp["close_ts"].to_numpy(dtype=np.int64)
        highs = grp["high_int"].to_numpy(dtype=np.float64) / float(PRICE_SCALE)
        lows = grp["low_int"].to_numpy(dtype=np.float64) / float(PRICE_SCALE)
        closes = grp["close_int"].to_numpy(dtype=np.float64) / float(PRICE_SCALE)
        gaps = grp["gap_break"].to_numpy(dtype=bool)
        valids = grp["valid_ohlc"].to_numpy(dtype=bool)
        cmeta = static_cost_table[str(sym)]
        cost_2t_px = (2.0 + float(cmeta["fee_max_ticks"]) * float(cmeta["fee_buffer_mult"])) * float(cmeta["tick"])

        for atr_col in ATR_SCALES_2:
            atrs = grp[atr_col].to_numpy(dtype=np.float64)
            for dc in WAVE_THETA_GRID_3:
                seg_b = compute_l_price_b_segment(
                    bar_idxs=b_idxs,
                    close_ts=c_ts,
                    highs=highs,
                    lows=lows,
                    closes=closes,
                    atrs=atrs,
                    gap_breaks=gaps,
                    valid_ohlcs=valids,
                    cost_2t_price=cost_2t_px,
                    horizons=HORIZONS_3,
                    dc_threshold=dc,
                )
                for h in HORIZONS_3:
                    key = f"{atr_col}__DC{int(round(dc * 10)):02d}__H{h}"
                    st = seg_b[h]["maturity_status"]
                    grid[key]["mature"][pos] = (st == "MATURE")
                    grid[key]["maturity_ts"][pos] = seg_b[h]["maturity_ts"]
                    grid[key]["task_cont_pos"][pos] = seg_b[h]["task_cont_pos"]
                    # For DIR sensitivity across dc: require net_atr > max(0, 0.25*(dc-1)) and > cost_2t
                    if dc == 1.0:
                        grid[key]["task_dir_pos"][pos] = seg_b[h]["task_dir_pos"]
                    else:
                        net_p = seg_b[h]["fwd_net_pos"]
                        with np.errstate(divide="ignore", invalid="ignore"):
                            cost_atr = np.where(np.isfinite(atrs) & (atrs > 0.0), cost_2t_px / atrs, np.nan)
                        thr = max(0.0, 0.25 * (dc - 0.5))
                        dir_p = np.full(len(pos), -1, dtype=np.int8)
                        ok = st == "MATURE"
                        dir_p[ok] = ((net_p[ok] > thr) & ((net_p[ok] - cost_atr[ok]) > 0.0)).astype(np.int8)
                        grid[key]["task_dir_pos"][pos] = dir_p
                    grid[key]["task_exhaust_pos"][pos] = seg_b[h]["task_exhaust_pos"]
    return grid


def project_candidate_zero_refit(
    *,
    trial_meta: Dict[str, Any],
    frozen_oos_scores: np.ndarray,
    oos_bar_positions: np.ndarray,
    bar_df: Any,
    plateau_grid: Dict[str, Dict[str, np.ndarray]],
    is_formal_candidate: bool,
) -> Dict[str, Any]:
    """Evaluate frozen OOS scores WITHOUT refitting across all 18 (ATR x DC x H) grid cells."""
    task_kind = str(trial_meta["task_kind"])
    label_key = {
        "TASK_CONT": "task_cont_pos",
        "TASK_DIR": "task_dir_pos",
        "TASK_EXHAUST": "task_exhaust_pos",
    }[task_kind]
    yr_arr = bar_df["year"].to_numpy(dtype=np.int32)[oos_bar_positions]
    cts_arr = bar_df["close_ts"].to_numpy(dtype=np.int64)[oos_bar_positions]

    cells: List[Dict[str, Any]] = []
    deltas: List[float] = []
    passed_cells = 0

    for atr_col in ATR_SCALES_2:
        for dc in WAVE_THETA_GRID_3:
            for h in HORIZONS_3:
                cid = f"{atr_col}__DC{int(round(dc * 10)):02d}__H{h}"
                g = plateau_grid[cid]
                mat = g["mature"][oos_bar_positions]
                mts = g["maturity_ts"][oos_bar_positions]
                y_all = g[label_key][oos_bar_positions]

                purged = (
                    mat
                    & (y_all >= 0)
                    & (
                        ((yr_arr == 2018) & (cts_arr >= Y2018_START_TS) & (mts < Y2019_START_TS))
                        | ((yr_arr == 2019) & (cts_arr >= Y2019_START_TS) & (mts < PRE20_CUTOFF_TS))
                    )
                )
                y_sub = y_all[purged]
                s_sub = frozen_oos_scores[purged]
                if len(y_sub) < 50 or len(np.unique(y_sub)) < 2:
                    auc_v = 0.5
                    delta_v = 0.0
                    cell_ok = False
                else:
                    auc_v = float(roc_auc_score(y_sub, s_sub))
                    delta_v = auc_v - 0.5
                    cell_ok = delta_v >= 0.010
                if cell_ok:
                    passed_cells += 1
                deltas.append(delta_v)
                cells.append(
                    {
                        "cell_id": cid,
                        "atr_scale": atr_col,
                        "dc_threshold": float(dc),
                        "horizon": int(h),
                        "n_eval": int(len(y_sub)),
                        "auc": round(auc_v, 6),
                        "delta_over_p0": round(delta_v, 6),
                        "cell_passed": cell_ok,
                    }
                )

    pass_rate = float(passed_cells) / float(len(cells))
    med_delta = float(np.median(deltas)) if deltas else 0.0
    worst_delta = float(min(deltas)) if deltas else 0.0
    best_delta = float(max(deltas)) if deltas else 0.0
    if not is_formal_candidate:
        verdict = "DIAGNOSTIC_ZERO_REFIT_CHECK_ONLY"
    elif pass_rate >= 0.60 and med_delta > 0.0:
        verdict = "STABLE_PLATEAU_CANDIDATE"
    else:
        verdict = "SINGLE_POINT_ARTIFACT_REJECTED"

    return {
        "trial_id": str(trial_meta["trial_id"]),
        "family": str(trial_meta["family"]),
        "spec_id": str(trial_meta["spec_id"]),
        "task_kind": task_kind,
        "is_formal_candidate": bool(is_formal_candidate),
        "refit_performed": False,
        "grid_cells_total": len(cells),
        "grid_cells_passed": passed_cells,
        "plateau_pass_rate": round(pass_rate, 6),
        "median_delta_over_p0": round(med_delta, 6),
        "worst_cell_delta_over_p0": round(worst_delta, 6),
        "best_cell_delta_over_p0": round(best_delta, 6),
        "plateau_verdict": verdict,
        "cells": cells,
    }


def run_l11_plateau_audit(
    *,
    bar_df: Any,
    static_cost_table: Dict[str, Dict[str, Any]],
    prediction_trials: Sequence[Dict[str, Any]],
    frozen_score_store: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Run L11 zero-refit plateau stability audit on main-spec passing TOP candidates (<= 3 per family)."""
    plateau_grid = build_18_cell_plateau_labels(bar_df=bar_df, static_cost_table=static_cost_table)

    # Select up to top 3 formal passing candidates per family
    by_fam: Dict[str, List[Dict[str, Any]]] = {}
    for tr in prediction_trials:
        if tr.get("passed_main_gate") and tr["trial_id"] in frozen_score_store:
            by_fam.setdefault(str(tr["family"]), []).append(tr)

    formal_reports: List[Dict[str, Any]] = []
    for fam in sorted(by_fam.keys()):
        top3 = sorted(by_fam[fam], key=lambda x: float(x["auc_oos"]), reverse=True)[:3]
        for tr in top3:
            fs = frozen_score_store[tr["trial_id"]]
            formal_reports.append(
                project_candidate_zero_refit(
                    trial_meta=tr,
                    frozen_oos_scores=fs["oos_scores"],
                    oos_bar_positions=fs["oos_positions"],
                    bar_df=bar_df,
                    plateau_grid=plateau_grid,
                    is_formal_candidate=True,
                )
            )

    # Always attach 1 clearly separated diagnostic zero-refit check on the highest-AUC non-formal trial if formal is empty
    diagnostic_reports: List[Dict[str, Any]] = []
    if not formal_reports:
        ranked = [tr for tr in prediction_trials if tr["trial_id"] in frozen_score_store]
        ranked.sort(key=lambda x: float(x["auc_oos"]), reverse=True)
        for tr in ranked[:2]:
            fs = frozen_score_store[tr["trial_id"]]
            diagnostic_reports.append(
                project_candidate_zero_refit(
                    trial_meta=tr,
                    frozen_oos_scores=fs["oos_scores"],
                    oos_bar_positions=fs["oos_positions"],
                    bar_df=bar_df,
                    plateau_grid=plateau_grid,
                    is_formal_candidate=False,
                )
            )

    stable_cnt = sum(1 for r in formal_reports if r["plateau_verdict"] == "STABLE_PLATEAU_CANDIDATE")
    rejected_cnt = sum(1 for r in formal_reports if r["plateau_verdict"] == "SINGLE_POINT_ARTIFACT_REJECTED")
    all_zero_refit = all(not r["refit_performed"] for r in formal_reports + diagnostic_reports)

    return {
        "schema_version": "D13_L_PLATEAU_STABILITY_V1",
        "refit_performed": False,
        "all_evaluations_zero_refit": all_zero_refit,
        "grid_definition": {
            "atr_scales": list(ATR_SCALES_2),
            "dc_thresholds": list(WAVE_THETA_GRID_3),
            "horizons": list(HORIZONS_3),
            "grid_cells_total": 18,
        },
        "formal_eligible_count": len(formal_reports),
        "stable_plateau_candidates": stable_cnt,
        "single_point_artifact_rejected": rejected_cnt,
        "formal_candidates": formal_reports,
        "diagnostic_zero_refit_checks": diagnostic_reports,
        "passed": all_zero_refit,
    }
