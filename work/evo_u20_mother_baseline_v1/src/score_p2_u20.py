"""Stage `P2` Step 2b — Physically Isolated Read-Only Outer Scorer (`src/score_p2_u20.py`).

Invoked ONCE on sealed `d_only_local/u20_outer_forecasts.parquet` (SHA-256 verified against
`evidence/forecasts_manifest.json`) paired against `2020..2023` `path_truth` from
`d_only_local/u20_mother_pool.parquet` (SHA-256 verified against `evidence/mother_pool_manifest.json`).

Computes:
  - Full `B = 20,000` paired block bootstrap across ALL 3 schemes (`block_32`, `symbol x 30d`, `sync 30d`)
    for `U1 vs V1`, `U1 vs V0`, and `V1 vs V0` on BOTH `G1` (binary CLEAN_ADVANCE) and `G2` (4-state softmax).
  - Point estimates, conservative lowest one-sided Bonferroni 95% LB (`1 - 0.05/6`), max centered p-value,
    per-fold (`2020..2023`) breakdown, 10-bin reliability/calibration slope, leave-top-symbol-out retention,
    and ambiguous-same-bar sensitivity bounds (`ambig_as_neg` / `ambig_as_pos` / `drop_ambig`).
  - Writes `evidence/p2_u20_scores.json` and `evidence/u20_baseline_anchor.json`.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
REPO_ROOT = SANDBOX_DIR.parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import AUDIT_CONTROLLER, install_runtime_audit_hook  # noqa: E402
from u20_core import (  # noqa: E402
    D10_SYMBOLS,
    FAMILY_M_U,
    FP_AMBIGUOUS_SAME_BAR,
    FP_STATE_NAMES,
    OUTER_VAL_YEARS,
    P2_BOOTSTRAP_B,
    SEED_ROOT,
    canonical_hash,
    sha256_file,
)


def _rss_bytes() -> int:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(ru) if sys.platform == "darwin" else int(ru) * 1024


def _reliability_10bin(y: Any, p: Any, w: Any, np_mod: Any) -> Dict[str, Any]:
    edges = np_mod.linspace(0.0, 1.0, 11)
    bins = []
    for i in range(10):
        lo, hi = float(edges[i]), float(edges[i + 1])
        m = (p >= lo) & (p <= hi if i == 9 else p < hi)
        wm = w[m]
        ws = float(np_mod.sum(wm))
        if ws > 0.0:
            bins.append(
                {
                    "bin": i,
                    "lo": round(lo, 2),
                    "hi": round(hi, 2),
                    "n_rows": int(np_mod.sum(m)),
                    "sum_w": round(ws, 4),
                    "mean_pred": float(np_mod.dot(wm, p[m]) / ws),
                    "mean_obs": float(np_mod.dot(wm, y[m]) / ws),
                }
            )
        else:
            bins.append({"bin": i, "lo": round(lo, 2), "hi": round(hi, 2), "n_rows": 0, "sum_w": 0.0, "mean_pred": None, "mean_obs": None})
    # Weighted calibration slope & intercept on logit(p) -> y (OLS approximation for diagnostics)
    ws_tot = max(float(np_mod.sum(w)), 1e-15)
    p_bar = float(np_mod.dot(w, p) / ws_tot)
    y_bar = float(np_mod.dot(w, y) / ws_tot)
    var_p = float(np_mod.dot(w, (p - p_bar) ** 2) / ws_tot)
    cov_py = float(np_mod.dot(w, (p - p_bar) * (y - y_bar)) / ws_tot)
    slope = cov_py / var_p if var_p > 1e-15 else 0.0
    return {"mean_pred": p_bar, "mean_obs": y_bar, "calibration_slope_prob": slope, "bins": bins}


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)

    scores_out_path = SANDBOX_DIR / "evidence" / "p2_u20_scores.json"
    if scores_out_path.exists():
        raise RuntimeError("SINGLE-UNBLIND LOCK: evidence/p2_u20_scores.json already exists! Re-scoring forbidden.")

    p1_doc = json.loads((SANDBOX_DIR / "evidence" / "p1_calibration_n3v3.json").read_text(encoding="utf-8"))
    if p1_doc.get("p1_verdict") != "CALIBRATION_PASS":
        raise RuntimeError("HARD GATE BLOCKED SCORING: P1 != CALIBRATION_PASS")

    fc_manifest = json.loads((SANDBOX_DIR / "evidence" / "forecasts_manifest.json").read_text(encoding="utf-8"))
    mp_manifest = json.loads((SANDBOX_DIR / "evidence" / "mother_pool_manifest.json").read_text(encoding="utf-8"))
    p0_doc = json.loads((SANDBOX_DIR / "evidence" / "p0_blind_precheck.json").read_text(encoding="utf-8"))

    install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel="work/evo_u20_mother_baseline_v1",
        proc_tag="score_p2_u20_step2b_readonly",
        is_subprocess=False,
        parent_os_pid=os.getpid(),
        allowed_parquet_rels=(),
        allowed_metadata_rels=(),
        allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=(),
        allow_subprocess_spawn=False,
        mode="production",
    )

    import numpy as np  # noqa: E402
    import pandas as pd  # noqa: E402

    from u20_models_np import (  # noqa: E402
        paired_block_bootstrap_g1_p2,
        paired_block_bootstrap_g2_p2,
        weighted_auc_np,
        weighted_brier_binary_np,
        weighted_brier_multiclass_np,
    )

    fc_pq = SANDBOX_DIR / "d_only_local" / "u20_outer_forecasts.parquet"
    mp_pq = SANDBOX_DIR / "d_only_local" / "u20_mother_pool.parquet"
    if sha256_file(fc_pq) != fc_manifest["forecasts_parquet"]["sha256"]:
        raise RuntimeError("FORECASTS SHA-256 MISMATCH BEFORE SCORING!")
    if sha256_file(mp_pq) != mp_manifest["worker_result"]["mother_pool_parquet"]["sha256"]:
        raise RuntimeError("MOTHER POOL SHA-256 MISMATCH BEFORE SCORING!")

    df_fc = pd.read_parquet(fc_pq)
    df_mp = pd.read_parquet(
        mp_pq,
        columns=[
            "row_uid",
            "symbol",
            "year",
            "d10_block_32_uid",
            "sync_30d_block_id",
            "symbol_30d_block_key",
            "y_fp_4state",
            "y_clean_adv",
            "y_clean_adv_ambig_up",
            "y_term_3state",
            "r_h32",
            "D8_entry",
            "D32",
        ],
    )

    # Strict exact 1-to-1 inner join on row_uid (zero missing, zero duplicate)
    df = df_fc.merge(df_mp, on=["row_uid", "symbol", "year", "d10_block_32_uid", "sync_30d_block_id", "symbol_30d_block_key"], how="inner")
    if len(df) != len(df_fc):
        raise RuntimeError("Forecast-to-truth row_uid join mismatch: %d != %d" % (len(df), len(df_fc)))

    years = df["year"].to_numpy(dtype=np.int64)
    syms = df["symbol"].to_numpy()
    b32 = df["d10_block_32_uid"].to_numpy(dtype=np.int64)
    sync30 = df["sync_30d_block_id"].to_numpy(dtype=np.int64)
    _, sym30 = np.unique(df["symbol_30d_block_key"].to_numpy(), return_inverse=True)
    sym30 = sym30.astype(np.int64)

    # Exact fixed wave weights 1/n_wave within outer scorable block_32
    _, inv_b = np.unique(b32, return_inverse=True)
    b_cnt = np.bincount(inv_b)
    w = 1.0 / np.maximum(b_cnt[inv_b].astype(np.float64), 1.0)

    y_g1 = df["y_clean_adv"].to_numpy(dtype=np.int64)
    y_g1_aup = df["y_clean_adv_ambig_up"].to_numpy(dtype=np.int64)
    y_g2 = df["y_fp_4state"].to_numpy(dtype=np.int64)
    assert bool(np.all(y_g1 >= 0)) and bool(np.all(y_g2 >= 0))

    p_v0_g1 = df["p_V0_g1"].to_numpy(dtype=np.float64)
    p_v1_g1 = df["p_V1_g1"].to_numpy(dtype=np.float64)
    p_u1_g1 = df["p_U1_g1"].to_numpy(dtype=np.float64)

    P_v0_g2 = np.column_stack([df[f"p_V0_g2_c{c}"].to_numpy(dtype=np.float64) for c in range(4)])
    P_v1_g2 = np.column_stack([df[f"p_V1_g2_c{c}"].to_numpy(dtype=np.float64) for c in range(4)])
    P_u1_g2 = np.column_stack([df[f"p_U1_g2_c{c}"].to_numpy(dtype=np.float64) for c in range(4)])

    schemes = {"block_32": b32, "symbol_x_30d": sym30, "sync_30d": sync30}
    active_ovr = tuple(int(c) for c in p0_doc["subbranch_05_train_2016_2019_class_counts"]["active_ovr_classes"])

    # Outer 2020..2023 class counts
    outer_class_counts = {
        "pooled_2020_2023": {FP_STATE_NAMES[c]: int(np.sum(y_g2 == c)) for c in (0, 1, 2, 3)},
        "by_year": {
            str(yr): {FP_STATE_NAMES[c]: int(np.sum(y_g2[years == yr] == c)) for c in (0, 1, 2, 3)}
            for yr in OUTER_VAL_YEARS
        },
        "active_ovr_classes_prelocked_from_p0": list(active_ovr),
    }

    # 1. G1 B=20,000 paired block bootstrap for U1 vs V1, U1 vs V0, V1 vs V0
    g1_u1_vs_v1 = paired_block_bootstrap_g1_p2(years, y_g1, p_u1_g1, p_v1_g1, w, schemes, B=P2_BOOTSTRAP_B, seed=SEED_ROOT + 8001, m_bonf=FAMILY_M_U)
    g1_u1_vs_v0 = paired_block_bootstrap_g1_p2(years, y_g1, p_u1_g1, p_v0_g1, w, schemes, B=P2_BOOTSTRAP_B, seed=SEED_ROOT + 8002, m_bonf=FAMILY_M_U)
    g1_v1_vs_v0 = paired_block_bootstrap_g1_p2(years, y_g1, p_v1_g1, p_v0_g1, w, schemes, B=P2_BOOTSTRAP_B, seed=SEED_ROOT + 8003, m_bonf=FAMILY_M_U)

    # 2. G2 B=20,000 paired block bootstrap for U1 vs V1, U1 vs V0, V1 vs V0
    g2_u1_vs_v1 = paired_block_bootstrap_g2_p2(years, y_g2, P_u1_g2, P_v1_g2, w, schemes, B=P2_BOOTSTRAP_B, seed=SEED_ROOT + 9001, active_ovr_classes=active_ovr, m_bonf=FAMILY_M_U)
    g2_u1_vs_v0 = paired_block_bootstrap_g2_p2(years, y_g2, P_u1_g2, P_v0_g2, w, schemes, B=P2_BOOTSTRAP_B, seed=SEED_ROOT + 9002, active_ovr_classes=active_ovr, m_bonf=FAMILY_M_U)
    g2_v1_vs_v0 = paired_block_bootstrap_g2_p2(years, y_g2, P_v1_g2, P_v0_g2, w, schemes, B=P2_BOOTSTRAP_B, seed=SEED_ROOT + 9003, active_ovr_classes=active_ovr, m_bonf=FAMILY_M_U)

    # 3. Leave-top-symbol-out retention (G1 U1-V1 & G2 U1-V1)
    def _mean_4yr_g1_diff(mask: np.ndarray) -> float:
        vals = []
        for yr in OUTER_VAL_YEARS:
            m = mask & (years == yr)
            vals.append(weighted_auc_np(y_g1[m], p_u1_g1[m], w[m]) - weighted_auc_np(y_g1[m], p_v1_g1[m], w[m]))
        return float(np.mean(vals))

    def _mean_4yr_g2_diff(mask: np.ndarray) -> Dict[str, float]:
        dm_yr, bsc_yr, bsb_yr = [], [], []
        for yr in OUTER_VAL_YEARS:
            m = mask & (years == yr)
            dc = [
                weighted_auc_np((y_g2[m] == c).astype(np.int64), P_u1_g2[m, c], w[m])
                - weighted_auc_np((y_g2[m] == c).astype(np.int64), P_v1_g2[m, c], w[m])
                for c in active_ovr
            ]
            dm_yr.append(float(np.mean(dc)))
            bsc_yr.append(weighted_brier_multiclass_np(y_g2[m], P_u1_g2[m], w[m], 4))
            bsb_yr.append(weighted_brier_multiclass_np(y_g2[m], P_v1_g2[m], w[m], 4))
        mb = float(np.mean(bsb_yr))
        mc = float(np.mean(bsc_yr))
        return {"delta_macro_ovr_auc": float(np.mean(dm_yr)), "brier_skill": (1.0 - mc / mb) if mb > 1e-15 else 0.0}

    full_g1_d = g1_u1_vs_v1["point_delta_auc"]
    full_g2_dm = g2_u1_vs_v1["point_delta_macro_ovr_auc"]
    full_g2_bs = g2_u1_vs_v1["point_brier_skill_4state"]

    loso_g1: Dict[str, Any] = {}
    loso_g2: Dict[str, Any] = {}
    for sym in D10_SYMBOLS:
        m_ex = syms != sym
        d1 = _mean_4yr_g1_diff(m_ex)
        d2 = _mean_4yr_g2_diff(m_ex)
        loso_g1[sym] = {
            "delta_auc_excluding_symbol": d1,
            "retention_ratio": (d1 / full_g1_d) if abs(full_g1_d) > 1e-12 else None,
        }
        loso_g2[sym] = {
            "delta_macro_ovr_auc_excluding_symbol": d2["delta_macro_ovr_auc"],
            "brier_skill_excluding_symbol": d2["brier_skill"],
            "macro_auc_retention_ratio": (d2["delta_macro_ovr_auc"] / full_g2_dm) if abs(full_g2_dm) > 1e-12 else None,
            "brier_skill_retention_ratio": (d2["brier_skill"] / full_g2_bs) if abs(full_g2_bs) > 1e-12 else None,
        }
    top_contrib_g1_sym = min(D10_SYMBOLS, key=lambda s: loso_g1[s]["delta_auc_excluding_symbol"])
    top_contrib_g2_sym = min(D10_SYMBOLS, key=lambda s: loso_g2[s]["delta_macro_ovr_auc_excluding_symbol"])

    # 4. Ambiguous-same-bar sensitivity bounds (all-down [primary], all-up, drop-ambiguous)
    def _eval_g1_y_variant(y_var: np.ndarray, mask_var: np.ndarray) -> Dict[str, float]:
        d_u1_v1 = []
        d_u1_v0 = []
        d_v1_v0 = []
        for yr in OUTER_VAL_YEARS:
            m = mask_var & (years == yr)
            av0 = weighted_auc_np(y_var[m], p_v0_g1[m], w[m])
            av1 = weighted_auc_np(y_var[m], p_v1_g1[m], w[m])
            au1 = weighted_auc_np(y_var[m], p_u1_g1[m], w[m])
            d_u1_v1.append(au1 - av1)
            d_u1_v0.append(au1 - av0)
            d_v1_v0.append(av1 - av0)
        return {
            "delta_auc_U1_minus_V1": float(np.mean(d_u1_v1)),
            "delta_auc_U1_minus_V0": float(np.mean(d_u1_v0)),
            "delta_auc_V1_minus_V0": float(np.mean(d_v1_v0)),
        }

    all_m = np.ones(len(y_g1), dtype=bool)
    no_ambig_m = y_g2 != FP_AMBIGUOUS_SAME_BAR
    ambig_sens = {
        "n_ambiguous_same_bar_outer_2020_2023": int(np.sum(~no_ambig_m)),
        "primary_ambig_as_down_0": _eval_g1_y_variant(y_g1, all_m),
        "sensitivity_ambig_as_up_1": _eval_g1_y_variant(y_g1_aup, all_m),
        "sensitivity_drop_ambig": _eval_g1_y_variant(y_g1, no_ambig_m),
    }
    s_down = ambig_sens["primary_ambig_as_down_0"]["delta_auc_U1_minus_V1"]
    s_up = ambig_sens["sensitivity_ambig_as_up_1"]["delta_auc_U1_minus_V1"]
    ambig_sens["sign_flipped_between_ambig_bounds_U1_vs_V1"] = bool((s_down > 0) != (s_up > 0)) if (abs(s_down) > 1e-9 and abs(s_up) > 1e-9) else False

    # 5. 10-bin reliability diagnostics for V0, V1, U1 (G1)
    rel_g1 = {
        "V0": _reliability_10bin(y_g1.astype(np.float64), p_v0_g1, w, np),
        "V1": _reliability_10bin(y_g1.astype(np.float64), p_v1_g1, w, np),
        "U1": _reliability_10bin(y_g1.astype(np.float64), p_u1_g1, w, np),
    }

    wall_s = time.perf_counter() - t0
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu_s = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)

    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence" / "file_access_trace.jsonl", append=True)

    scores_doc = {
        "schema_version": "U20_P2_OUTER_SCORES_V1",
        "scored_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "single_unblind_scoring_pass": True,
        "bootstrap_B": P2_BOOTSTRAP_B,
        "family_m_U": FAMILY_M_U,
        "forecasts_parquet_sha256": fc_manifest["forecasts_parquet"]["sha256"],
        "mother_pool_parquet_sha256": mp_manifest["worker_result"]["mother_pool_parquet"]["sha256"],
        "outer_scorable_endpoints": int(len(df)),
        "outer_unique_block_32": int(len(np.unique(b32))),
        "outer_unique_symbol_x_30d": int(len(np.unique(sym30))),
        "outer_unique_sync_30d": int(len(np.unique(sync30))),
        "outer_class_counts": outer_class_counts,
        "g1_comparisons": {
            "U1_vs_V1": g1_u1_vs_v1,
            "U1_vs_V0": g1_u1_vs_v0,
            "V1_vs_V0": g1_v1_vs_v0,
        },
        "g2_comparisons": {
            "U1_vs_V1": g2_u1_vs_v1,
            "U1_vs_V0": g2_u1_vs_v0,
            "V1_vs_V0": g2_v1_vs_v0,
        },
        "leave_top_symbol_out": {
            "g1_U1_vs_V1_top_symbol": top_contrib_g1_sym,
            "g1_U1_vs_V1_excluding_top": loso_g1[top_contrib_g1_sym],
            "g1_U1_vs_V1_all_symbols": loso_g1,
            "g2_U1_vs_V1_top_symbol": top_contrib_g2_sym,
            "g2_U1_vs_V1_excluding_top": loso_g2[top_contrib_g2_sym],
            "g2_U1_vs_V1_all_symbols": loso_g2,
        },
        "ambiguous_same_bar_sensitivity": ambig_sens,
        "g1_reliability_10bin": rel_g1,
        "wall_seconds": round(wall_s, 4),
        "cpu_seconds": round(cpu_s, 4),
        "peak_rss_bytes": _rss_bytes(),
        "audit_summary": AUDIT_CONTROLLER.summary(),
    }
    scores_doc["scores_content_sha256"] = canonical_hash(
        {
            "g1_u1_v1": g1_u1_vs_v1["point_delta_auc"],
            "g2_u1_v1": g2_u1_vs_v1["point_delta_macro_ovr_auc"],
            "g2_bs_u1_v1": g2_u1_vs_v1["point_brier_skill_4state"],
            "forecasts_sha": scores_doc["forecasts_parquet_sha256"],
        }
    )

    scores_out_path.write_text(json.dumps(scores_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    # Compact downstream anchor handoff file for Containers 3B (EV10/EV11/EV12) and 3C (EV16)
    anchor_doc = {
        "schema_version": "U20_BASELINE_ANCHOR_V1",
        "sealed_at_utc": scores_doc["scored_at_utc"],
        "role": "MOTHER_BASELINE_ANCHOR",
        "voting_slots_consumed": 0,
        "family_m_U": FAMILY_M_U,
        "mother_pool_parquet": mp_manifest["worker_result"]["mother_pool_parquet"],
        "outer_forecasts_parquet": fc_manifest["forecasts_parquet"],
        "exact_01c_reconciled": True,
        "p1_calibration_verdict": p1_doc["p1_verdict"],
        "outer_scorable_endpoints": scores_doc["outer_scorable_endpoints"],
        "outer_unique_block_32": scores_doc["outer_unique_block_32"],
        "active_ovr_classes": list(active_ovr),
        "anchor_metrics_g1": {
            "mean_4yr_auc_V0": g1_v1_vs_v0["point_mean_auc_base"],
            "mean_4yr_auc_V1": g1_u1_vs_v1["point_mean_auc_base"],
            "mean_4yr_auc_U1": g1_u1_vs_v1["point_mean_auc_cand"],
            "mean_4yr_brier_V0": g1_v1_vs_v0["point_mean_brier_base"],
            "mean_4yr_brier_V1": g1_u1_vs_v1["point_mean_brier_base"],
            "mean_4yr_brier_U1": g1_u1_vs_v1["point_mean_brier_cand"],
            "delta_auc_U1_vs_V1": g1_u1_vs_v1["point_delta_auc"],
            "delta_auc_U1_vs_V1_lb_bonf_m6": g1_u1_vs_v1["conservative_3scheme"]["delta_auc_lb_1s_95_bonf_m6"],
            "delta_auc_U1_vs_V1_max_p": g1_u1_vs_v1["conservative_3scheme"]["delta_auc_max_p_one_sided"],
            "delta_auc_V1_vs_V0": g1_v1_vs_v0["point_delta_auc"],
        },
        "anchor_metrics_g2": {
            "mean_4yr_macro_ovr_auc_V0": g2_v1_vs_v0["point_mean_macro_ovr_auc_base"],
            "mean_4yr_macro_ovr_auc_V1": g2_u1_vs_v1["point_mean_macro_ovr_auc_base"],
            "mean_4yr_macro_ovr_auc_U1": g2_u1_vs_v1["point_mean_macro_ovr_auc_cand"],
            "mean_4yr_brier_4state_V0": g2_v1_vs_v0["point_mean_brier_4state_base"],
            "mean_4yr_brier_4state_V1": g2_u1_vs_v1["point_mean_brier_4state_base"],
            "mean_4yr_brier_4state_U1": g2_u1_vs_v1["point_mean_brier_4state_cand"],
            "delta_macro_ovr_auc_U1_vs_V1": g2_u1_vs_v1["point_delta_macro_ovr_auc"],
            "delta_macro_ovr_auc_U1_vs_V1_lb_bonf_m6": g2_u1_vs_v1["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"],
            "brier_skill_U1_vs_V1": g2_u1_vs_v1["point_brier_skill_4state"],
            "brier_skill_U1_vs_V1_lb_bonf_m6": g2_u1_vs_v1["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"],
            "min_active_class_delta_auc_U1_vs_V1": g2_u1_vs_v1["min_active_class_delta_auc"],
        },
        "p2_scores_sha256": sha256_file(scores_out_path),
    }
    (SANDBOX_DIR / "evidence" / "u20_baseline_anchor.json").write_text(
        json.dumps(anchor_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "seq": 5,
                    "stage": "P2_STEP2B_ISOLATED_SCORING_20K",
                    "timestamp_utc": scores_doc["scored_at_utc"],
                    "wall_seconds": scores_doc["wall_seconds"],
                    "cpu_seconds": scores_doc["cpu_seconds"],
                    "peak_rss_bytes": scores_doc["peak_rss_bytes"],
                    "status": "U20_MOTHER_ANCHOR_SCORED_OK",
                    "p2_scores_sha256": anchor_doc["p2_scores_sha256"],
                },
                sort_keys=True,
                ensure_ascii=False,
            )
            + "\n"
        )

    print(
        json.dumps(
            {
                "status": "U20_MOTHER_ANCHOR_SCORED_OK",
                "anchor_metrics_g1": anchor_doc["anchor_metrics_g1"],
                "anchor_metrics_g2": anchor_doc["anchor_metrics_g2"],
                "ambig_sign_flipped": ambig_sens["sign_flipped_between_ambig_bounds_U1_vs_V1"],
                "wall_seconds": scores_doc["wall_seconds"],
            },
            indent=2,
            sort_keys=True,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
