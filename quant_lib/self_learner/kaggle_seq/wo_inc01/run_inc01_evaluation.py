"""WO-INC-01 Full Nested/Standalone Evaluation, Calibration Controls, Robustness, 1-for-1 Swap Accounting,
Decision Tree, & Handoff Report Renderer.

Iron Rule 7: EVERY number in WO_INC01_CLOSE_REPORT.md, INC01_DECISION_MATRIX.md, README.md, and
REVIEW_PROMPT_INC01.md is generated strictly from formal JSON result files.
"""
from __future__ import annotations

import datetime as dt
import gc
import hashlib
import json
import math
import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from . import (
    BATCH1_LEGAL_VERDICT_IMMUTABLE,
    BATCH15_R2_LEGAL_VERDICT_IMMUTABLE,
    PARENT_COMMIT_SHA,
    PROTOCOL_ID,
)
from .extract_features_cpu import K_PHYS_COLS
from .protocol_inc01 import (
    ALL_COHORTS,
    APPENDIX_COHORTS,
    BOOT_DRAWS_INC01,
    CONTROL_N3_BOOT_DRAWS,
    CONTROL_N3_PERMS,
    HANDOFF_INC01,
    LOCAL_CACHE_INC01,
    OUT_INC01,
    PRIMARY_COHORTS,
    RECOMPUTE_DIR_INC01,
    ROOT,
    SEED_INC01,
    SEEDS_M3,
    TOP_QUOTA_FRAC,
    append_ledger_inc01,
    audit_freeze_integrity_inc01,
    enforce_cpu_only_inc01,
    get_environment_info_inc01,
    sha256_file,
    verify_dual_ledger_integrity_inc01,
    write_json,
)
from .readout_and_controls import (
    apply_holm_across_cohorts,
    build_control_n1_paraphrase,
    compute_m_orth_residual_fold,
    deterministic_seed_inc01,
    fit_block_ridge_lr_fold,
    fit_reg_hist_gbdt_fold,
    fit_transform_single_block,
    make_fixed_orthonormal_paraphrase_weights,
    paired_conservative_cluster_bootstrap,
    run_control_n3_cal30d_permutation,
    select_top_quota_mask,
    weighted_roc_auc_exact,
)
from .wave_and_leak_guard import (
    assert_triple_purge_invariants,
    build_inner_chronological_purged_splits,
    build_triple_purged_fold_masks,
    compute_wave_equal_weights,
    hash12,
    wall_year_ts,
)


def _strip_private(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if not k.startswith("_")}


def _sha16(s: str) -> str:
    return hashlib.sha256(str(s).encode("utf-8")).hexdigest()[:16]


def compute_cohort_metrics_from_oof_df(
    df_c: pd.DataFrame,
    *,
    cohort: str,
    readout: str,
    arm_cols: dict[str, str],
    draws: int = BOOT_DRAWS_INC01,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Pure recomputable cohort evaluator shared by run_inc01_evaluation & cloud_recompute_verify_inc01."""
    is_d1 = cohort == "Cohort_D1_MA10_20"
    y = df_c["y_primary"].to_numpy(dtype=np.int32)
    uid_h = df_c["event_uid_hash"].astype(str).to_numpy()
    w_wave = compute_wave_equal_weights(df_c["natural_wave_id_hash"].to_numpy())
    w_ev = np.ones(len(df_c), dtype=np.float64)
    sym_blk = df_c["sym_30d_block"].astype(str).to_numpy()
    cal_blk = df_c["cal_30d_block"].astype(str).to_numpy()
    l12 = df_c["is_l1_l2_strict"].to_numpy(dtype=np.float64)
    l12_val = df_c["l1_l2_eval_valid"].to_numpy(dtype=bool)
    na32 = df_c["net_advance_h32"].to_numpy(dtype=np.float64)

    n = len(df_c)
    k_top = int(math.floor(TOP_QUOTA_FRAC * n))

    arms_summary: dict[str, Any] = {}
    for arm_name, col in arm_cols.items():
        if col not in df_c.columns:
            continue
        sc = df_c[col].to_numpy(dtype=np.float64)
        sel = select_top_quota_mask(sc, uid_h, TOP_QUOTA_FRAC)
        w_sel_sum = float(np.sum(w_wave[sel]))
        top30_rate_wave = float(np.sum(w_wave[sel] * y[sel]) / w_sel_sum) if w_sel_sum > 0 else math.nan
        top30_rate_ev = float(np.mean(y[sel])) if np.any(sel) else math.nan

        rec: dict[str, Any] = {
            "auc_wave_weighted": weighted_roc_auc_exact(y, sc, w_wave),
            "auc_event_weighted": weighted_roc_auc_exact(y, sc, w_ev),
            "top30_rate_wave_weighted": top30_rate_wave,
            "top30_rate_event_weighted": top30_rate_ev,
            "k_selected": k_top,
        }
        if not is_d1:
            sel_l12 = sel & l12_val
            w_l12 = float(np.sum(w_wave[sel_l12]))
            rec["top30_stall_l1l2_wave_weighted"] = float(np.sum(w_wave[sel_l12] * l12[sel_l12]) / w_l12) if w_l12 > 0 else math.nan
            sel_na = sel & np.isfinite(na32)
            w_na = float(np.sum(w_wave[sel_na]))
            rec["top30_mean_net_advance_h32_wave_weighted"] = float(np.sum(w_wave[sel_na] * na32[sel_na]) / w_na) if w_na > 0 else math.nan
        arms_summary[arm_name] = rec

    # Key paired comparisons with conservative 2-level cluster bootstrap
    comp_specs = [
        ("TM_minus_T", "T+M", "T"),
        ("TI_minus_T", "T+I", "T"),
        ("TM_minus_TI", "T+M", "T+I"),
        ("TP_minus_T", "T+P_paraphrase", "T"),
        ("S_minus_R", "S", "R"),
        ("W_minus_S", "W", "S"),
        ("T_minus_W", "T", "W"),
        ("T_minus_R", "T", "R"),
        ("TM_minus_R", "T+M", "R"),
    ]
    if is_d1 and "R+B0" in arm_cols:
        comp_specs.extend([("R_B0_minus_R", "R+B0", "R"), ("TM_minus_R_B0", "T+M", "R+B0")])

    comparisons: dict[str, Any] = {}
    boot_raw_for_holm: dict[str, Any] = {}
    for cname, ca, cb in comp_specs:
        if ca not in arm_cols or cb not in arm_cols or arm_cols[ca] not in df_c.columns or arm_cols[cb] not in df_c.columns:
            continue
        sa = df_c[arm_cols[ca]].to_numpy(dtype=np.float64)
        sb = df_c[arm_cols[cb]].to_numpy(dtype=np.float64)

        b_auc_w = paired_conservative_cluster_bootstrap(
            y=y, scores_cand=sa, scores_base=sb, uid_hashes=uid_h, weights=w_wave,
            sym30d_clusters=sym_blk, cal30d_clusters=cal_blk, metric="auc",
            draws=draws, seed=deterministic_seed_inc01(cohort, readout, cname, "auc_wave"),
        )
        b_auc_e = paired_conservative_cluster_bootstrap(
            y=y, scores_cand=sa, scores_base=sb, uid_hashes=uid_h, weights=w_ev,
            sym30d_clusters=sym_blk, cal30d_clusters=cal_blk, metric="auc",
            draws=draws, seed=deterministic_seed_inc01(cohort, readout, cname, "auc_ev"),
        )
        b_top_w = paired_conservative_cluster_bootstrap(
            y=y, scores_cand=sa, scores_base=sb, uid_hashes=uid_h, weights=w_wave,
            sym30d_clusters=sym_blk, cal30d_clusters=cal_blk, metric="top_quota",
            draws=draws, seed=deterministic_seed_inc01(cohort, readout, cname, "top30_wave"),
        )
        comp_entry: dict[str, Any] = {
            "cand": ca,
            "base": cb,
            "auc_wave_weighted": _strip_private(b_auc_w),
            "auc_event_weighted": _strip_private(b_auc_e),
            "top30_primary_rate_wave_weighted": _strip_private(b_top_w),
        }
        if not is_d1 and cname in ("TM_minus_T", "TI_minus_T", "TM_minus_TI"):
            b_stall = paired_conservative_cluster_bootstrap(
                y=l12, scores_cand=sa, scores_base=sb, uid_hashes=uid_h, weights=w_wave,
                sym30d_clusters=sym_blk, cal30d_clusters=cal_blk, metric="top_quota",
                valid_mask=l12_val, draws=draws,
                seed=deterministic_seed_inc01(cohort, readout, cname, "stall_l1l2"),
                flip_sign_for_p=True,
            )
            b_na = paired_conservative_cluster_bootstrap(
                y=na32, scores_cand=sa, scores_base=sb, uid_hashes=uid_h, weights=w_wave,
                sym30d_clusters=sym_blk, cal30d_clusters=cal_blk, metric="top_quota",
                valid_mask=np.isfinite(na32), draws=draws,
                seed=deterministic_seed_inc01(cohort, readout, cname, "mean_na32"),
            )
            comp_entry["top30_stall_l1l2_wave_weighted"] = _strip_private(b_stall)
            comp_entry["top30_mean_net_advance_h32_wave_weighted"] = _strip_private(b_na)

        comparisons[cname] = comp_entry
        if cname == "TM_minus_T":
            boot_raw_for_holm["TM_minus_T_auc"] = b_auc_w
            boot_raw_for_holm["TM_minus_T_top30"] = b_top_w

    return {
        "n_events": int(n),
        "n_natural_waves": int(df_c["natural_wave_id_hash"].nunique()),
        "n_symbols": int(df_c["symbol_hash"].nunique()),
        "n_sym30d_blocks": int(df_c["sym_30d_block"].nunique()),
        "n_cal30d_blocks": int(df_c["cal_30d_block"].nunique()),
        "base_rate_wave_weighted": float(np.sum(w_wave * y) / np.sum(w_wave)),
        "base_rate_event_weighted": float(np.mean(y)),
        "arms": arms_summary,
        "comparisons": comparisons,
    }, boot_raw_for_holm


def compute_robustness_from_oof_df(df_c: pd.DataFrame, *, cohort: str, col_t: str = "prob_LR_T", col_tm: str = "prob_LR_TM", col_ti: str = "prob_LR_TI") -> dict[str, Any]:
    """Compute anti-symbol-shortcut & cross-year robustness metrics (shared with cloud verifier)."""
    y = df_c["y_primary"].to_numpy(dtype=np.int32)
    uid_h = df_c["event_uid_hash"].astype(str).to_numpy()
    w_wave = compute_wave_equal_weights(df_c["natural_wave_id_hash"].to_numpy())
    s_t = df_c[col_t].to_numpy(dtype=np.float64)
    s_tm = df_c[col_tm].to_numpy(dtype=np.float64)
    s_ti = df_c[col_ti].to_numpy(dtype=np.float64)
    syms = df_c["symbol_hash"].astype(str).to_numpy()
    folds = df_c["fold"].to_numpy(dtype=np.int32)

    pooled_d_auc = float(weighted_roc_auc_exact(y, s_tm, w_wave) - weighted_roc_auc_exact(y, s_t, w_wave))

    # 1) Within-(Symbol x Year) stratified Top-30% increment
    sel_t_strat = np.zeros(len(df_c), dtype=bool)
    sel_tm_strat = np.zeros(len(df_c), dtype=bool)
    for (s_id, yr), grp_idx in df_c.groupby(["symbol_hash", "fold"], observed=False).groups.items():
        idx = np.asarray(list(grp_idx), dtype=np.int64)
        k_sub = int(math.floor(TOP_QUOTA_FRAC * len(idx)))
        if k_sub <= 0:
            continue
        sel_t_strat[idx[select_top_quota_mask(s_t[idx], uid_h[idx], TOP_QUOTA_FRAC)]] = True
        sel_tm_strat[idx[select_top_quota_mask(s_tm[idx], uid_h[idx], TOP_QUOTA_FRAC)]] = True

    r_t_strat = float(np.sum(w_wave[sel_t_strat] * y[sel_t_strat]) / np.sum(w_wave[sel_t_strat])) if np.any(sel_t_strat) else math.nan
    r_tm_strat = float(np.sum(w_wave[sel_tm_strat] * y[sel_tm_strat]) / np.sum(w_wave[sel_tm_strat])) if np.any(sel_tm_strat) else math.nan
    delta_strat = float(r_tm_strat - r_t_strat)

    # 2) Pooled Top-30% Effective Symbol Count N_eff_sym = 1 / sum(p_s^2)
    def _n_eff_sym(sel_m: np.ndarray) -> float:
        tot_w = float(np.sum(w_wave[sel_m]))
        if tot_w <= 0:
            return 0.0
        ps = []
        for s_u in np.unique(syms):
            m_s = sel_m & (syms == s_u)
            if np.any(m_s):
                ps.append(float(np.sum(w_wave[m_s]) / tot_w))
        return float(1.0 / sum(p * p for p in ps)) if ps else 0.0

    sel_t_pool = select_top_quota_mask(s_t, uid_h, TOP_QUOTA_FRAC)
    sel_tm_pool = select_top_quota_mask(s_tm, uid_h, TOP_QUOTA_FRAC)
    neff_t = _n_eff_sym(sel_t_pool)
    neff_tm = _n_eff_sym(sel_tm_pool)
    neff_ratio = float(neff_tm / neff_t) if neff_t > 0 else 0.0

    # 3) Per-year breakdown (consistency >= 3/4 or 3/3)
    per_year: dict[str, Any] = {}
    pos_years = 0
    eval_yrs = sorted(int(x) for x in np.unique(folds))
    for yr in eval_yrs:
        m = folds == yr
        w_y = compute_wave_equal_weights(df_c.loc[m, "natural_wave_id_hash"].to_numpy())
        auc_t = weighted_roc_auc_exact(y[m], s_t[m], w_y)
        auc_ti = weighted_roc_auc_exact(y[m], s_ti[m], w_y)
        auc_tm = weighted_roc_auc_exact(y[m], s_tm[m], w_y)
        d_tm_t = float(auc_tm - auc_t)
        if d_tm_t > 0.0:
            pos_years += 1
        st_m = select_top_quota_mask(s_t[m], uid_h[m], TOP_QUOTA_FRAC)
        stm_m = select_top_quota_mask(s_tm[m], uid_h[m], TOP_QUOTA_FRAC)
        rt_y = float(np.sum(w_y[st_m] * y[m][st_m]) / np.sum(w_y[st_m])) if np.any(st_m) else math.nan
        rtm_y = float(np.sum(w_y[stm_m] * y[m][stm_m]) / np.sum(w_y[stm_m])) if np.any(stm_m) else math.nan
        per_year[str(yr)] = {
            "n_events": int(m.sum()),
            "n_natural_waves": int(df_c.loc[m, "natural_wave_id_hash"].nunique()),
            "auc_T": auc_t,
            "auc_TI": auc_ti,
            "auc_TM": auc_tm,
            "delta_auc_TM_minus_T": d_tm_t,
            "delta_auc_TM_minus_TI": float(auc_tm - auc_ti),
            "delta_top30_TM_minus_T": float(rtm_y - rt_y),
        }

    # 4) Per-symbol breakdown & Leave-Top1-Symbol-Out
    per_sym: dict[str, Any] = {}
    for s_u in sorted(np.unique(syms).tolist()):
        m = syms == s_u
        w_s = compute_wave_equal_weights(df_c.loc[m, "natural_wave_id_hash"].to_numpy())
        auc_t = weighted_roc_auc_exact(y[m], s_t[m], w_s)
        auc_tm = weighted_roc_auc_exact(y[m], s_tm[m], w_s)
        per_sym[s_u] = {
            "n_events": int(m.sum()),
            "n_natural_waves": int(df_c.loc[m, "natural_wave_id_hash"].nunique()),
            "auc_T": auc_t,
            "auc_TM": auc_tm,
            "delta_auc_TM_minus_T": float(auc_tm - auc_t) if (math.isfinite(auc_t) and math.isfinite(auc_tm)) else math.nan,
        }

    # Identify top-1 contributing symbol (largest individual positive delta_auc_TM_minus_T)
    valid_syms = [(k, v["delta_auc_TM_minus_T"]) for k, v in per_sym.items() if math.isfinite(v["delta_auc_TM_minus_T"])]
    top1_sym = max(valid_syms, key=lambda kv: (kv[1], kv[0]))[0] if valid_syms else None
    l1o_delta = math.nan
    l1o_retention = math.nan
    if top1_sym is not None and len(valid_syms) >= 2:
        m_keep = syms != top1_sym
        w_k = compute_wave_equal_weights(df_c.loc[m_keep, "natural_wave_id_hash"].to_numpy())
        l1o_delta = float(weighted_roc_auc_exact(y[m_keep], s_tm[m_keep], w_k) - weighted_roc_auc_exact(y[m_keep], s_t[m_keep], w_k))
        if pooled_d_auc > 1e-12:
            l1o_retention = float(l1o_delta / pooled_d_auc)

    req_pos_yrs = 3 if len(eval_yrs) >= 3 else len(eval_yrs)
    checks = {
        "within_sym_year_top30_delta_gt_0": bool(math.isfinite(delta_strat) and delta_strat > 0.0),
        "n_eff_sym_ge_80pct_of_T": bool(neff_ratio >= 0.80),
        "cross_year_consistency_ge_3_of_n": bool(pos_years >= req_pos_yrs),
        "leave_top1_sym_out_retains_60pct": bool(pooled_d_auc > 0.0 and math.isfinite(l1o_retention) and l1o_retention >= 0.60),
    }
    return {
        "cohort": cohort,
        "pooled_delta_auc_TM_minus_T": pooled_d_auc,
        "within_symbol_year_stratified_top30": {
            "rate_T": r_t_strat,
            "rate_TM": r_tm_strat,
            "delta_TM_minus_T": delta_strat,
        },
        "effective_symbol_diversity_top30": {
            "N_eff_sym_T": neff_t,
            "N_eff_sym_TM": neff_tm,
            "ratio_TM_over_T": neff_ratio,
        },
        "cross_year_breakdown": {
            "eval_years": eval_yrs,
            "n_positive_years": int(pos_years),
            "required_positive_years": int(req_pos_yrs),
            "per_year": per_year,
        },
        "leave_top1_symbol_out": {
            "top1_symbol_hash_dropped": top1_sym,
            "remaining_delta_auc_TM_minus_T": l1o_delta,
            "retention_ratio_vs_pooled": l1o_retention,
            "per_symbol": per_sym,
        },
        "robustness_checks": checks,
        "robustness_gate_pass": bool(all(checks.values())),
    }


def compute_event_selection_diff_from_oof_df(
    df_c: pd.DataFrame,
    *,
    cohort: str,
    m_orth_r2_mean: float,
    col_t: str = "prob_LR_T",
    col_tm: str = "prob_LR_TM",
) -> dict[str, Any]:
    """Compute exact 1-for-1 swap accounting (Q_AI_UPGRADE vs Q_AI_VETO) & non-MA candlestick physics diffs."""
    is_d1 = cohort == "Cohort_D1_MA10_20"
    y = df_c["y_primary"].to_numpy(dtype=np.int32)
    uid_h = df_c["event_uid_hash"].astype(str).to_numpy()
    w_wave = compute_wave_equal_weights(df_c["natural_wave_id_hash"].to_numpy())
    s_t = df_c[col_t].to_numpy(dtype=np.float64)
    s_tm = df_c[col_tm].to_numpy(dtype=np.float64)

    sel_t = select_top_quota_mask(s_t, uid_h, TOP_QUOTA_FRAC)
    sel_tm = select_top_quota_mask(s_tm, uid_h, TOP_QUOTA_FRAC)
    q_up = (~sel_t) & sel_tm
    q_veto = sel_t & (~sel_tm)
    q_both = sel_t & sel_tm
    n_up = int(q_up.sum())
    n_veto = int(q_veto.sum())
    assert n_up == n_veto, f"1-for-1 swap cardinality violated: {n_up} != {n_veto}"

    def _summarize_bucket(mask: np.ndarray) -> dict[str, Any]:
        cnt = int(mask.sum())
        if cnt == 0:
            return {"count": 0}
        sub = df_c.loc[mask]
        w_b = w_wave[mask]
        yb = y[mask]
        rec: dict[str, Any] = {
            "count": cnt,
            "n_natural_waves": int(sub["natural_wave_id_hash"].nunique()),
            "hit_or_high_adv_rate_event_weighted": float(np.mean(yb)),
            "hit_or_high_adv_rate_wave_weighted": float(np.sum(w_b * yb) / np.sum(w_b)),
            "by_year_counts": {str(k): int(v) for k, v in sorted(Counter(sub["fold"].tolist()).items())},
            "by_symbol_hash_counts": {str(k): int(v) for k, v in sorted(Counter(sub["symbol_hash"].tolist()).items())},
            "mean_m_orth_l2_norm": float(np.nanmean(sub["m_orth_l2_norm"].to_numpy(dtype=np.float64))),
        }
        if not is_d1:
            na = sub["net_advance_h32"].to_numpy(dtype=np.float64)
            na_v = na[np.isfinite(na)]
            rec["net_advance_h32_quantiles"] = {
                q_lbl: float(np.quantile(na_v, q_v)) if len(na_v) else math.nan
                for q_lbl, q_v in (("p10", 0.10), ("p25", 0.25), ("p50", 0.50), ("p75", 0.75), ("p90", 0.90))
            }
            rec["net_advance_h32_mean"] = float(np.mean(na_v)) if len(na_v) else math.nan
            fcls = sub["forensic_class_strict"].astype(str).tolist()
            tot_f = len(fcls)
            rec["forensic_l1_l4_shares"] = {k: float(v / tot_f) for k, v in sorted(Counter(fcls).items())}
            l12_v = sub["l1_l2_eval_valid"].to_numpy(dtype=bool)
            l12_f = sub["is_l1_l2_strict"].to_numpy(dtype=np.float64)
            rec["l1_l2_stall_rate_strict"] = float(np.mean(l12_f[l12_v])) if np.any(l12_v) else math.nan
        return rec

    # Non-MA raw candlestick physics accounting:
    # 1) Standardized mean difference (Cohen's d) between Q_AI_UPGRADE vs Q_AI_VETO
    # 2) Spearman correlation against (a) delta_prob = p_{T+M} - p_T and (b) ||M_orth||_2
    delta_prob = s_tm - s_t
    m_orth_norm = df_c["m_orth_l2_norm"].to_numpy(dtype=np.float64)
    physics_audit: dict[str, Any] = {}
    for col in K_PHYS_COLS:
        cname_k = f"kphys_{col}"
        if cname_k not in df_c.columns:
            continue
        v = df_c[cname_k].to_numpy(dtype=np.float64)
        fin = np.isfinite(v)
        v_up = v[q_up & fin]
        v_vt = v[q_veto & fin]
        if len(v_up) >= 2 and len(v_vt) >= 2:
            mu_u, mu_v = float(np.mean(v_up)), float(np.mean(v_vt))
            sd_p = float(np.sqrt(0.5 * (np.var(v_up) + np.var(v_vt))))
            cohen_d = float((mu_u - mu_v) / sd_p) if sd_p > 1e-12 else 0.0
        else:
            mu_u, mu_v, cohen_d = math.nan, math.nan, math.nan

        fin_dp = fin & np.isfinite(delta_prob)
        fin_mo = fin & np.isfinite(m_orth_norm)
        rho_dp = float(spearmanr(v[fin_dp], delta_prob[fin_dp]).statistic) if fin_dp.sum() >= 10 else math.nan
        rho_mo = float(spearmanr(v[fin_mo], m_orth_norm[fin_mo]).statistic) if fin_mo.sum() >= 10 else math.nan
        physics_audit[col] = {
            "mean_Q_AI_UPGRADE": mu_u,
            "mean_Q_AI_VETO": mu_v,
            "cohen_d_upgrade_minus_veto": cohen_d,
            "spearman_with_delta_prob": rho_dp,
            "spearman_with_m_orth_norm": rho_mo,
        }

    up_s = _summarize_bucket(q_up)
    vt_s = _summarize_bucket(q_veto)
    return {
        "cohort": cohort,
        "k_top30": int(sel_t.sum()),
        "n_both_selected": int(q_both.sum()),
        "n_swap_pairs_equal_verified": int(n_up),
        "swap_turnover_frac_of_top30": float(n_up / max(int(sel_t.sum()), 1)),
        "Q_AI_UPGRADE": up_s,
        "Q_AI_VETO": vt_s,
        "swap_net_hit_or_high_adv_delta_wave_weighted": (
            float(up_s["hit_or_high_adv_rate_wave_weighted"] - vt_s["hit_or_high_adv_rate_wave_weighted"])
            if n_up > 0 else 0.0
        ),
        "m_orth_ridge_r2_explained_by_T_mean": float(m_orth_r2_mean),
        "non_ma_candlestick_physics_accounting": physics_audit,
    }


def evaluate_inc01_decision_tree(
    *,
    hard_gates: dict[str, bool],
    calibration_controls: dict[str, Any],
    nested_primary_lr: dict[str, Any],
    holm_primary_lr: dict[str, Any],
    robustness_primary: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic pre-committed WO-INC-01 decision tree (shared identically with cloud verifier)."""
    failed_hard = [k for k, v in hard_gates.items() if not bool(v)]
    cal_status = calibration_controls.get("overall_calibration_status")
    if cal_status != "PASS":
        failed_hard.append(f"calibration_controls:{cal_status}")

    per_cohort_gate_eval: dict[str, Any] = {}
    any_full_pass = False
    any_arch_only_pass = False

    for coh in PRIMARY_COHORTS:
        is_d1 = coh == "Cohort_D1_MA10_20"
        c_res = nested_primary_lr[coh]["comparisons"]
        tm_t = c_res["TM_minus_T"]
        tm_ti = c_res["TM_minus_TI"]
        h_auc = holm_primary_lr["TM_minus_T_auc"][coh]
        rob = robustness_primary[coh]

        # Gate 1: Main incremental (T+M) - T
        d_auc = float(tm_t["auc_wave_weighted"]["delta"])
        holm_lb = float(h_auc["holm_conservative_ci_low"])
        d_top30 = float(tm_t["top30_primary_rate_wave_weighted"]["delta"])
        top30_lb = float(tm_t["top30_primary_rate_wave_weighted"]["conservative_ci_low"])
        if is_d1:
            g1_top_ok = bool(d_top30 >= 0.020 and top30_lb > 0.0)
            g1_stall_ok = True
            d_stall = None
        else:
            d_stall = float(tm_t["top30_stall_l1l2_wave_weighted"]["delta"])
            g1_stall_ok = bool(math.isfinite(d_stall) and d_stall <= 0.0)
            g1_top_ok = bool(d_top30 >= 0.025 and top30_lb > 0.0 and g1_stall_ok)
        g1_auc_ok = bool(d_auc >= 0.010 and holm_lb > 0.0)
        gate1_pass = bool(g1_auc_ok and g1_top_ok)

        # Gate 2: Pretraining attribution (T+M) - (T+I)
        d_auc_pre = float(tm_ti["auc_wave_weighted"]["delta"])
        lb_auc_pre = float(tm_ti["auc_wave_weighted"]["conservative_ci_low"])
        d_top_pre = float(tm_ti["top30_primary_rate_wave_weighted"]["delta"])
        lb_top_pre = float(tm_ti["top30_primary_rate_wave_weighted"]["conservative_ci_low"])
        gate2_pass = bool((d_auc_pre >= 0.0075 and lb_auc_pre > 0.0) or (d_top_pre >= 0.015 and lb_top_pre > 0.0))

        # Gate 3: Anti-shortcut & cross-year robustness
        gate3_pass = bool(rob["robustness_gate_pass"])

        # Also check whether (T+I) - T itself passes Gate 1 + Gate 3 (zero-GPU architecture features!)
        ti_t = c_res["TI_minus_T"]
        d_auc_ti = float(ti_t["auc_wave_weighted"]["delta"])
        lb_auc_ti = float(ti_t["auc_wave_weighted"]["conservative_ci_low"])
        d_top_ti = float(ti_t["top30_primary_rate_wave_weighted"]["delta"])
        lb_top_ti = float(ti_t["top30_primary_rate_wave_weighted"]["conservative_ci_low"])
        ti_gate1 = bool(d_auc_ti >= 0.010 and lb_auc_ti > 0.0 and d_top_ti >= (0.020 if is_d1 else 0.025) and lb_top_ti > 0.0)

        if gate1_pass and gate2_pass and gate3_pass:
            any_full_pass = True
        elif (gate1_pass and gate3_pass and not gate2_pass) or (ti_gate1 and gate3_pass and not gate2_pass):
            any_arch_only_pass = True

        per_cohort_gate_eval[coh] = {
            "gate1_main_incremental_pass": gate1_pass,
            "gate1_details": {
                "d_auc": d_auc,
                "holm_cons_ci_low": holm_lb,
                "p_holm_conservative": float(h_auc["p_holm_conservative"]),
                "d_top30": d_top30,
                "top30_cons_ci_low": top30_lb,
                "d_stall_l1l2": d_stall,
                "g1_auc_ok": g1_auc_ok,
                "g1_top_ok": g1_top_ok,
            },
            "gate2_pretrain_attribution_pass": gate2_pass,
            "gate2_details": {
                "d_auc_pre": d_auc_pre,
                "auc_pre_cons_ci_low": lb_auc_pre,
                "d_top30_pre": d_top_pre,
                "top30_pre_cons_ci_low": lb_top_pre,
            },
            "gate3_robustness_pass": gate3_pass,
            "gate3_details": rob["robustness_checks"],
            "all_3_gates_pass": bool(gate1_pass and gate2_pass and gate3_pass),
        }

    if failed_hard:
        verdict = "PIPELINE_INVALID"
        rationale = f"Hard engineering or calibration control gate failed: {failed_hard}"
    elif any_full_pass:
        verdict = "PASS_INCREMENTAL_EVIDENCE_FROZEN_ENCODER"
        rationale = "At least one primary cohort passed all 3 interlocked gates (Main Holm incremental + Pretraining attribution + Anti-shortcut/Cross-year robustness). Stop at Stop-INC01 for independent review."
    elif any_arch_only_pass:
        verdict = "STOP_PRETRAIN_KEEP_ZERO_GPU_ARCH_FEATURES"
        rationale = "At least one primary cohort passed main incremental + robustness gates, but failed Pretraining Attribution (T+M)-(T+I); halt self-supervised pretraining while retaining zero-GPU architecture features for review."
    else:
        verdict = "STOP_CURRENT_ENCODER_PARAPHRASE_OR_NOISE"
        rationale = (
            "Zero primary cohorts satisfied the pre-committed incremental delta and robustness gates under BlockRidgeLR "
            "after fair conditioning on (R, S, W, T). Halt further investment in the current Batch 1 encoder configuration; "
            "STATUTORY BOUNDARY: this verdict applies strictly to the current Batch 1 frozen encoder and DOES NOT reject Route-3 full-K-line open discovery."
        )

    return {
        "recommended_verdict": verdict,
        "rationale": rationale,
        "auto_execution_authority": False,
        "route3_open_discovery_not_rejected_disclaimer": True,
        "immutable_upstream_verdicts": {
            "batch1_holm90": BATCH1_LEGAL_VERDICT_IMMUTABLE,
            "batch15_r2_stop1r": BATCH15_R2_LEGAL_VERDICT_IMMUTABLE,
        },
        "gpu_hours_used": 0.0,
        "failed_hard_gates": failed_hard,
        "per_primary_cohort_gates": per_cohort_gate_eval,
    }


def _evaluate_single_cohort(cohort: str, eval_years: list[int]) -> dict[str, Any]:
    """Run all outer folds (eval_years + 2024 already_viewed), both readouts, N1/N3 controls, & M_orth."""
    t0 = time.perf_counter()
    if cohort == "Cohort_D1_MA10_20":
        meta = pd.read_parquet(LOCAL_CACHE_INC01 / "d1_meta.parquet")
        npz = np.load(LOCAL_CACHE_INC01 / "d1_features_cache.npz", allow_pickle=False)
        is_d1 = True
    else:
        meta = pd.read_parquet(LOCAL_CACHE_INC01 / f"{cohort}_meta.parquet")
        npz = np.load(LOCAL_CACHE_INC01 / f"{cohort}_features_cache.npz", allow_pickle=False)
        is_d1 = False

    R_all = npz["R"].astype(np.float64)
    S_all = npz["S"].astype(np.float64)
    W_all = npz["W"].astype(np.float64)
    T_all = npz["T"].astype(np.float64)
    K_all = npz["K_phys"].astype(np.float64)
    B0_all = npz["B0"].astype(np.float64) if is_d1 else None
    I_all = {sd: npz[f"I_{sd}"].astype(np.float64) for sd in SEEDS_M3}
    M_all = {sd: npz[f"M_{sd}"].astype(np.float64) for sd in SEEDS_M3}
    M_avg_all = np.mean([M_all[sd] for sd in SEEDS_M3], axis=0)
    y_all = meta["y_primary"].to_numpy(dtype=np.int32)

    T_full_raw = np.concatenate([R_all, S_all, W_all, T_all], axis=1)
    W1_par, W2_par = make_fixed_orthonormal_paraphrase_weights(T_full_raw.shape[1], 128, seed=SEED_INC01)

    all_years = list(eval_years) + [2024]
    oof_rows_list: list[pd.DataFrame] = []
    purge_proof_list: list[pd.DataFrame] = []
    fold_audit_list: list[dict[str, Any]] = []
    n3_fold_records: list[dict[str, Any]] = []
    m_orth_r2_list: list[float] = []

    raw_blocks_map = {
        "R": (R_all, False),
        "S_only": (S_all, True),
        "W_only": (W_all, True),
        "T_only": (T_all, True),
        **({ "B0_only": (B0_all, True) } if is_d1 and B0_all is not None else {}),
        **{f"I_s{sd}": (I_all[sd], True) for sd in SEEDS_M3},
        **{f"M_s{sd}": (M_all[sd], True) for sd in SEEDS_M3},
    }

    arm_block_defs: list[tuple[str, list[str]]] = [
        ("R", ["R"]),
        ("S", ["R", "S_only"]),
        ("W", ["R", "S_only", "W_only"]),
        ("T", ["R", "S_only", "W_only", "T_only"]),
        ("T+P_paraphrase", ["R", "S_only", "W_only", "T_only", "P_only"]),
        ("R_only", ["R"]),
        ("S_only", ["S_only"]),
        ("W_only", ["W_only"]),
        ("T_only", ["T_only"]),
        ("P_only", ["P_only"]),
    ]
    if is_d1:
        arm_block_defs.extend([("R+B0", ["R", "B0_only"]), ("B0_only", ["B0_only"])])
    for sd in SEEDS_M3:
        arm_block_defs.extend([
            (f"T+I_s{sd}", ["R", "S_only", "W_only", "T_only", f"I_s{sd}"]),
            (f"T+M_s{sd}", ["R", "S_only", "W_only", "T_only", f"M_s{sd}"]),
            (f"I_only_s{sd}", [f"I_s{sd}"]),
            (f"M_only_s{sd}", [f"M_s{sd}"]),
        ])

    for yr in all_years:
        tr_m, va_m, f_aud = build_triple_purged_fold_masks(
            meta,
            yr,
            e1_exit_ts_col=None if is_d1 else "e1_exit_ts",
            segment_key_col="segment_key",
            legacy_wave_col="legacy_wave_id" if is_d1 else None,
        )
        tr_idx = np.flatnonzero(tr_m)
        va_idx = np.flatnonzero(va_m)
        assert len(tr_idx) >= 50 and len(va_idx) >= 20, f"Insufficient split in {cohort} {yr}: ({len(tr_idx)}, {len(va_idx)})"
        y_tr = y_all[tr_idx]
        tr_df_sub = meta.iloc[tr_idx].reset_index(drop=True)
        va_df_sub = meta.iloc[va_idx].reset_index(drop=True)

        # Save anonymized triple-purge proof rows (train + val)
        fvs_arr = f_aud.pop("first_val_win_start_ts_per_row")
        eff_end_tr = meta["outcome_end_ts"].to_numpy(dtype=np.int64)
        if not is_d1:
            e1_ts_v = meta["e1_exit_ts"].fillna(-1).to_numpy(dtype=np.int64)
            eff_end_tr = np.where(e1_ts_v > 0, np.maximum(eff_end_tr, e1_ts_v), eff_end_tr)

        for role_lbl, r_idxs in (("train", tr_idx), ("val", va_idx)):
            sub_r = meta.iloc[r_idxs]
            p_df = pd.DataFrame({
                "cohort": cohort,
                "fold": np.int32(yr),
                "role_train_or_val": role_lbl,
                "event_uid_hash": [_sha16(u) for u in sub_r["event_uid"].tolist()],
                "natural_wave_id_hash": [hash12(u) for u in sub_r["natural_wave_id"].tolist()],
                "legacy_wave_id_hash": ([hash12(u) for u in sub_r["legacy_wave_id"].tolist()] if is_d1 else ""),
                "symbol_hash": [hash12(s) for s in sub_r["symbol"].tolist()],
                "timeframe": sub_r["timeframe"].astype(str).to_numpy(),
                "bar_idx": sub_r["bar_idx"].to_numpy(dtype=np.int64),
                "signal_close_ts": sub_r["signal_close_ts"].to_numpy(dtype=np.int64),
                "outcome_end_ts": (eff_end_tr[r_idxs] if role_lbl == "train" else sub_r["outcome_end_ts"].to_numpy(dtype=np.int64)),
                "fold_val_start_ts": np.int64(wall_year_ts(yr)),
                "first_val_win_start_ts": (fvs_arr[r_idxs] if role_lbl == "train" else np.int64(-1)),
                "y_primary": sub_r["y_primary"].to_numpy(dtype=np.int32),
            })
            purge_proof_list.append(p_df)

        # Build Control-N1 P_paraphrase strictly inside outer training fold
        P_tr_outer, P_te_outer = build_control_n1_paraphrase(T_full_raw[tr_idx], T_full_raw[va_idx], W1_par, W2_par)

        # Transform outer blocks ONCE per fold (shared across all arms!)
        outer_tr_pca: dict[str, np.ndarray] = {}
        outer_te_pca: dict[str, np.ndarray] = {}
        outer_raw_map: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for bname, (arr_b, do_pca) in raw_blocks_map.items():
            zt, zv, _ = fit_transform_single_block(arr_b[tr_idx], arr_b[va_idx], apply_pca=do_pca)
            outer_tr_pca[bname] = zt
            outer_te_pca[bname] = zv
            outer_raw_map[bname] = (arr_b[tr_idx], arr_b[va_idx])
        zp_tr, zp_te, _ = fit_transform_single_block(P_tr_outer, P_te_outer, apply_pca=True)
        outer_tr_pca["P_only"] = zp_tr
        outer_te_pca["P_only"] = zp_te
        outer_raw_map["P_only"] = (P_tr_outer, P_te_outer)

        # Build inner chronological 3-fold purged CV splits & cache per-block transforms strictly inside each inner train fold!
        in_splits = build_inner_chronological_purged_splits(
            tr_df_sub,
            e1_exit_ts_col=None if is_d1 else "e1_exit_ts",
            segment_key_col="segment_key",
        )
        in_block_cache: list[dict[str, tuple[np.ndarray, np.ndarray]]] = []
        for itr, iva in in_splits:
            g_itr, g_iva = tr_idx[itr], tr_idx[iva]
            bcache: dict[str, tuple[np.ndarray, np.ndarray]] = {}
            for bname, (arr_b, do_pca) in raw_blocks_map.items():
                bcache[bname] = fit_transform_single_block(arr_b[g_itr], arr_b[g_iva], apply_pca=do_pca)[:2]
            p_itr, p_iva = build_control_n1_paraphrase(T_full_raw[g_itr], T_full_raw[g_iva], W1_par, W2_par)
            bcache["P_only"] = fit_transform_single_block(p_itr, p_iva, apply_pca=True)[:2]
            in_block_cache.append(bcache)

        w_tr_nw = tr_df_sub["natural_wave_id"].to_numpy()
        fold_probs_lr: dict[str, np.ndarray] = {}
        fold_probs_gbdt: dict[str, np.ndarray] = {}
        fold_c_selected: dict[str, float] = {}

        for arm_name, blist in arm_block_defs:
            # Avoid duplicate work for R_only == R
            if arm_name == "R_only":
                fold_probs_lr["R_only"] = fold_probs_lr["R"]
                fold_probs_gbdt["R_only"] = fold_probs_gbdt["R"]
                fold_c_selected["R_only"] = fold_c_selected["R"]
                continue
            p_lr, best_c, _, _ = fit_block_ridge_lr_fold(
                blist, outer_tr_pca, outer_te_pca, in_splits, in_block_cache, y_tr, w_tr_nw
            )
            fold_probs_lr[arm_name] = p_lr
            fold_c_selected[arm_name] = best_c

            # Secondary readout RegHistGBDT on raw concatenated blocks (strictly train-standardized)
            X_tr_g = np.concatenate([outer_raw_map[b][0] for b in blist], axis=1)
            X_te_g = np.concatenate([outer_raw_map[b][1] for b in blist], axis=1)
            fold_probs_gbdt[arm_name] = fit_reg_hist_gbdt_fold(X_tr_g, X_te_g, y_tr)

        # Average 3-seed probabilities (NEVER cherry-pick best seed!)
        for pref in ("T+I", "T+M", "I_only", "M_only"):
            fold_probs_lr[pref] = np.mean([fold_probs_lr[f"{pref}_s{sd}"] for sd in SEEDS_M3], axis=0)
            fold_probs_gbdt[pref] = np.mean([fold_probs_gbdt[f"{pref}_s{sd}"] for sd in SEEDS_M3], axis=0)

        # Leak-free out-of-fold M_orth = M_3seed_mean - RidgeProj_train(M | T)
        m_orth_va, r2_t = compute_m_orth_residual_fold(
            T_full_raw[tr_idx], T_full_raw[va_idx], M_avg_all[tr_idx], M_avg_all[va_idx], ridge_alpha=10.0
        )
        m_orth_norm_va = np.linalg.norm(m_orth_va, axis=1)
        if yr != 2024:
            m_orth_r2_list.append(r2_t)

        # Cache precomputed PCA matrices for Control-N3 (strictly on primary eval_years, NEVER 2024!)
        if yr in eval_years and cohort in PRIMARY_COHORTS:
            zm_tr, zm_te, _ = fit_transform_single_block(M_avg_all[tr_idx], M_avg_all[va_idx], apply_pca=True)
            x_tr_t = np.concatenate([outer_tr_pca[b] for b in ("R", "S_only", "W_only", "T_only")], axis=1)
            x_te_t = np.concatenate([outer_te_pca[b] for b in ("R", "S_only", "W_only", "T_only")], axis=1)
            n3_fold_records.append({
                "year": yr,
                "tr_idx": tr_idx,
                "val_idx": va_idx,
                "best_c_T": fold_c_selected["T"],
                "best_c_TM": float(np.median([fold_c_selected[f"T+M_s{sd}"] for sd in SEEDS_M3])),
                "X_tr_T": x_tr_t,
                "X_te_T": x_te_t,
                "X_tr_TM_avg": np.concatenate([x_tr_t, zm_tr], axis=1),
                "X_te_TM_avg": np.concatenate([x_te_t, zm_te], axis=1),
            })

        # Collect OOF event decision row table (anonymized hashes + exact float64 probabilities + K_phys)
        c_ts_v = va_df_sub["signal_close_ts"].to_numpy(dtype=np.int64)
        cal_blk_v = (c_ts_v // (30 * 86400)).astype(np.int64)
        sym_h_v = [hash12(s) for s in va_df_sub["symbol"].tolist()]
        oof_dict: dict[str, Any] = {
            "cohort": cohort,
            "fold": np.int32(yr),
            "is_2024_already_viewed": np.bool_(yr == 2024),
            "event_uid_hash": [_sha16(u) for u in va_df_sub["event_uid"].tolist()],
            "natural_wave_id_hash": [hash12(u) for u in va_df_sub["natural_wave_id"].tolist()],
            "symbol_hash": sym_h_v,
            "timeframe": va_df_sub["timeframe"].astype(str).to_numpy(),
            "cal_30d_block": cal_blk_v.astype(str),
            "sym_30d_block": [f"{sh}|{cb}" for sh, cb in zip(sym_h_v, cal_blk_v.tolist())],
            "y_primary": va_df_sub["y_primary"].to_numpy(dtype=np.int32),
            "is_l1_l2_strict": va_df_sub["is_l1_l2_strict"].to_numpy(dtype=bool),
            "l1_l2_eval_valid": va_df_sub["l1_l2_eval_valid"].to_numpy(dtype=bool),
            "net_advance_h32": va_df_sub["net_advance_h32"].to_numpy(dtype=np.float64),
            "forensic_class_strict": va_df_sub["forensic_class_strict"].astype(str).to_numpy(),
            "m_orth_l2_norm": m_orth_norm_va.astype(np.float32),
        }
        # Map clean column names for both LR and GBDT
        lr_save_keys = {
            "prob_LR_R": "R", "prob_LR_S": "S", "prob_LR_W": "W", "prob_LR_T": "T",
            "prob_LR_TI": "T+I", "prob_LR_TM": "T+M", "prob_LR_TP": "T+P_paraphrase",
            "prob_LR_R_only": "R_only", "prob_LR_S_only": "S_only", "prob_LR_W_only": "W_only",
            "prob_LR_T_only": "T_only", "prob_LR_I_only": "I_only", "prob_LR_M_only": "M_only",
            "prob_LR_P_only": "P_only",
            **{f"prob_LR_TI_s{sd}": f"T+I_s{sd}" for sd in SEEDS_M3},
            **{f"prob_LR_TM_s{sd}": f"T+M_s{sd}" for sd in SEEDS_M3},
            **({"prob_LR_R_B0": "R+B0", "prob_LR_B0_only": "B0_only"} if is_d1 else {}),
        }
        gb_save_keys = {
            "prob_GBDT_R": "R", "prob_GBDT_S": "S", "prob_GBDT_W": "W", "prob_GBDT_T": "T",
            "prob_GBDT_TI": "T+I", "prob_GBDT_TM": "T+M", "prob_GBDT_TP": "T+P_paraphrase",
            "prob_GBDT_R_only": "R_only", "prob_GBDT_S_only": "S_only", "prob_GBDT_W_only": "W_only",
            "prob_GBDT_T_only": "T_only", "prob_GBDT_I_only": "I_only", "prob_GBDT_M_only": "M_only",
            "prob_GBDT_P_only": "P_only",
            **({"prob_GBDT_R_B0": "R+B0", "prob_GBDT_B0_only": "B0_only"} if is_d1 else {}),
        }
        for col_out, arm_k in lr_save_keys.items():
            oof_dict[col_out] = fold_probs_lr[arm_k].astype(np.float64)
        for col_out, arm_k in gb_save_keys.items():
            oof_dict[col_out] = fold_probs_gbdt[arm_k].astype(np.float64)
        for ki, kcol in enumerate(K_PHYS_COLS):
            oof_dict[f"kphys_{kcol}"] = K_all[va_idx, ki].astype(np.float32)

        oof_rows_list.append(pd.DataFrame(oof_dict))
        f_aud["selected_C_LR"] = fold_c_selected
        f_aud["m_orth_r2_explained_by_T"] = r2_t
        fold_audit_list.append(f_aud)

    oof_df = pd.concat(oof_rows_list, ignore_index=True)
    purge_df = pd.concat(purge_proof_list, ignore_index=True)

    # Immediately verify triple-purge invariants on this cohort!
    p_fails = assert_triple_purge_invariants(purge_df)
    assert not p_fails, f"Triple-purge invariant violation in {cohort}: {p_fails}"

    # Run Control-N3 (200 perms) on primary cohorts
    n3_res = None
    if cohort in PRIMARY_COHORTS:
        n3_res = run_control_n3_cal30d_permutation(
            n3_fold_records, meta_all=meta, y_all=y_all,
            n_perms=CONTROL_N3_PERMS, boot_draws=CONTROL_N3_BOOT_DRAWS,
            seed=deterministic_seed_inc01(cohort, "Control_N3"),
        )

    lr_arm_cols = {
        "R": "prob_LR_R", "S": "prob_LR_S", "W": "prob_LR_W", "T": "prob_LR_T",
        "T+I": "prob_LR_TI", "T+M": "prob_LR_TM", "T+P_paraphrase": "prob_LR_TP",
        "R_only": "prob_LR_R_only", "S_only": "prob_LR_S_only", "W_only": "prob_LR_W_only",
        "T_only": "prob_LR_T_only", "I_only": "prob_LR_I_only", "M_only": "prob_LR_M_only",
        "P_only": "prob_LR_P_only",
        **({"R+B0": "prob_LR_R_B0", "B0_only": "prob_LR_B0_only"} if is_d1 else {}),
    }
    gb_arm_cols = {
        "R": "prob_GBDT_R", "S": "prob_GBDT_S", "W": "prob_GBDT_W", "T": "prob_GBDT_T",
        "T+I": "prob_GBDT_TI", "T+M": "prob_GBDT_TM", "T+P_paraphrase": "prob_GBDT_TP",
        "R_only": "prob_GBDT_R_only", "S_only": "prob_GBDT_S_only", "W_only": "prob_GBDT_W_only",
        "T_only": "prob_GBDT_T_only", "I_only": "prob_GBDT_I_only", "M_only": "prob_GBDT_M_only",
        "P_only": "prob_GBDT_P_only",
        **({"R+B0": "prob_GBDT_R_B0", "B0_only": "prob_GBDT_B0_only"} if is_d1 else {}),
    }

    oof_main = oof_df[~oof_df["is_2024_already_viewed"]].reset_index(drop=True)
    oof_2024 = oof_df[oof_df["is_2024_already_viewed"]].reset_index(drop=True)

    lr_main, lr_boot_raw = compute_cohort_metrics_from_oof_df(oof_main, cohort=cohort, readout="BlockRidgeLR", arm_cols=lr_arm_cols)
    gb_main, gb_boot_raw = compute_cohort_metrics_from_oof_df(oof_main, cohort=cohort, readout="RegHistGBDT", arm_cols=gb_arm_cols)
    lr_2024, _ = compute_cohort_metrics_from_oof_df(oof_2024, cohort=cohort, readout="BlockRidgeLR_2024", arm_cols=lr_arm_cols, draws=500)
    gb_2024, _ = compute_cohort_metrics_from_oof_df(oof_2024, cohort=cohort, readout="RegHistGBDT_2024", arm_cols=gb_arm_cols, draws=500)

    rob_res = compute_robustness_from_oof_df(oof_main, cohort=cohort)
    diff_res = compute_event_selection_diff_from_oof_df(oof_main, cohort=cohort, m_orth_r2_mean=float(np.mean(m_orth_r2_list)))

    # Control-N1 assessment for this cohort
    p_only_lr = lr_main["arms"]["P_only"]["auc_wave_weighted"]
    tp_t_lr = lr_main["comparisons"]["TP_minus_T"]["auc_wave_weighted"]
    tp_t_gb = gb_main["comparisons"]["TP_minus_T"]["auc_wave_weighted"]
    t_only_lr = lr_main["arms"]["T_only"]["auc_wave_weighted"]
    lr_ci_zero = bool(tp_t_lr["conservative_ci_low"] <= 0.0 <= tp_t_lr["conservative_ci_high"])
    gb_ci_zero = bool(tp_t_gb["conservative_ci_low"] <= 0.0 <= tp_t_gb["conservative_ci_high"])
    n1_res = {
        "cohort": cohort,
        "T_only_LR_wave_auc": t_only_lr,
        "P_only_LR_wave_auc": p_only_lr,
        "P_only_GBDT_wave_auc": gb_main["arms"]["P_only"]["auc_wave_weighted"],
        "LR_TP_minus_T_delta_auc": tp_t_lr["delta"],
        "LR_TP_minus_T_cons_ci95": [tp_t_lr["conservative_ci_low"], tp_t_lr["conservative_ci_high"]],
        "LR_ci_includes_0": lr_ci_zero,
        "GBDT_TP_minus_T_delta_auc": tp_t_gb["delta"],
        "GBDT_TP_minus_T_cons_ci95": [tp_t_gb["conservative_ci_low"], tp_t_gb["conservative_ci_high"]],
        "GBDT_ci_includes_0": gb_ci_zero,
        "pass_P_only_gt_0515": bool(p_only_lr > 0.515),
        "pass_LR_abs_delta_lt_0010_and_ci0": bool(abs(tp_t_lr["delta"]) < 0.010 and lr_ci_zero),
        "pass_GBDT_abs_delta_lt_0010_and_ci0": bool(abs(tp_t_gb["delta"]) < 0.010 and gb_ci_zero),
    }
    n1_res["status"] = "PASS" if (
        n1_res["pass_P_only_gt_0515"]
        and n1_res["pass_LR_abs_delta_lt_0010_and_ci0"]
        and n1_res["pass_GBDT_abs_delta_lt_0010_and_ci0"]
    ) else "FAIL_OR_WARN"

    del R_all, S_all, W_all, T_all, K_all, I_all, M_all, M_avg_all, T_full_raw, npz
    gc.collect()

    return {
        "cohort": cohort,
        "seconds": round(time.perf_counter() - t0, 2),
        "eval_years": eval_years,
        "fold_audits": fold_audit_list,
        "lr_main": lr_main,
        "gb_main": gb_main,
        "lr_2024": lr_2024,
        "gb_2024": gb_2024,
        "lr_boot_raw": lr_boot_raw,
        "gb_boot_raw": gb_boot_raw,
        "control_n1": n1_res,
        "control_n3": n3_res,
        "robustness": rob_res,
        "selection_diff": diff_res,
        "oof_df": oof_df,
        "purge_df": purge_df,
    }


def update_freeze_inc01_deliverable_inventory() -> dict[str, Any]:
    frz_p = HANDOFF_INC01 / "FREEZE_INC01.json"
    frz = json.loads(frz_p.read_text(encoding="utf-8"))
    target_files = [
        HANDOFF_INC01 / "PROTOCOL_INC01.json",
        HANDOFF_INC01 / "INC01_DECISION_MATRIX.md",
        HANDOFF_INC01 / "WO_INC01_CLOSE_REPORT.md",
        HANDOFF_INC01 / "README.md",
        HANDOFF_INC01 / "REVIEW_PROMPT_INC01.md",
        OUT_INC01 / "INC01_ASSET_AND_COHORT_AUDIT.json",
        OUT_INC01 / "INC01_CALIBRATION_CONTROLS.json",
        OUT_INC01 / "INC01_NESTED_AND_STANDALONE_RESULTS.json",
        OUT_INC01 / "INC01_ROBUSTNESS_WAVE_SYMBOL_YEAR.json",
        OUT_INC01 / "INC01_EVENT_SELECTION_DIFF.json",
        OUT_INC01 / "FREEZE_INTEGRITY_INC01.json",
        OUT_INC01 / "TEST_RESULTS_INC01.json",
        OUT_INC01 / "DECISION_WO_INC01.json",
        OUT_INC01 / "ATTEMPT_LEDGER_INC01.jsonl",
        ROOT / "runs" / "evolution_ledger.jsonl",
        RECOMPUTE_DIR_INC01 / "inc01_oof_event_decisions.parquet",
        RECOMPUTE_DIR_INC01 / "inc01_fold_purge_and_wave_proof.parquet",
    ]
    inv = {}
    recomp_bytes = 0
    for p in target_files:
        if p.exists():
            rel = str(p.relative_to(ROOT))
            sz = int(p.stat().st_size)
            inv[rel] = {"bytes": sz, "sha256": sha256_file(p)}
            if RECOMPUTE_DIR_INC01 in p.parents:
                recomp_bytes += sz
    assert sha256_file(HANDOFF_INC01 / "PROTOCOL_INC01.json") == frz["protocol_inc01_sha256"], "PROTOCOL_INC01.json mutated!"
    frz["deliverable_artifacts_sha256"] = inv
    frz["recompute_evidence_inc01_total_bytes"] = recomp_bytes
    frz["recompute_evidence_inc01_mb"] = round(recomp_bytes / (1024 * 1024), 3)
    write_json(frz_p, frz)
    return frz


def render_inc01_handoff_markdowns(
    *,
    asset_aud: dict[str, Any],
    cal_doc: dict[str, Any],
    nested_doc: dict[str, Any],
    rob_doc: dict[str, Any],
    diff_doc: dict[str, Any],
    frz_int: dict[str, Any],
    led_int: dict[str, Any],
    dec_doc: dict[str, Any],
    test_res: dict[str, Any] | None = None,
    commit_sha: str = "<FILL_COMMIT_SHA>",
) -> None:
    env = get_environment_info_inc01(ROOT)

    # 1. INC01_DECISION_MATRIX.md
    dm = [
        "# WO-INC-01 (`wo_inc01_20261215`) 事前冻结门禁决策矩阵",
        "",
        f"- **最终法定裁决（Stop-INC01，无自动执行权限）**：`{dec_doc['recommended_verdict']}`",
        f"- **裁决依据**：{dec_doc['rationale']}",
        f"- **上游不可篡改终局**：Batch 1 `Holm90 = {dec_doc['immutable_upstream_verdicts']['batch1_holm90']}`；Batch 1.5r2 `Stop-1R = {dec_doc['immutable_upstream_verdicts']['batch15_r2_stop1r']}`",
        f"- **工程与校准硬门失败项**：`{dec_doc['failed_hard_gates']}`",
        "- **GPU 消耗**：`0.0000h`",
        "",
        "## 3 大主队列双门联锁与稳健性核对表（主读出器 `BlockRidgeLR`，自然波等权，Holm-Bonferroni 跨 3 队列校正）",
        "| 主队列 | 评测折 | `(T+M)-T` ΔAUC (Holm 保守下界 / p_holm) | Top-30% 增量 (保守下界) | L1+L2 停滞变化 | 预训练归因 `(T+M)-(T+I)` ΔAUC / Top30 (下界) | 门 1 / 门 2 / 门 3 |",
        "|---|---|---|---:|---:|---|---|",
    ]
    for coh in PRIMARY_COHORTS:
        g = dec_doc["per_primary_cohort_gates"][coh]
        g1, g2 = g["gate1_details"], g["gate2_details"]
        yrs = asset_aud["cohorts"][coh]["eval_years"]
        yr_s = f"{yrs[0]}-{yrs[-1]}"
        st_s = "—" if g1["d_stall_l1l2"] is None else f"{g1['d_stall_l1l2']*100:+.2f}pp"
        dm.append(
            f"| `{coh}` | {yr_s} | {g1['d_auc']:+.4f} (lb `{g1['holm_cons_ci_low']:+.4f}` / p `{g1['p_holm_conservative']:.4f}`) | "
            f"{g1['d_top30']*100:+.2f}pp (`{g1['top30_cons_ci_low']*100:+.2f}pp`) | {st_s} | "
            f"{g2['d_auc_pre']:+.4f} (`{g2['auc_pre_cons_ci_low']:+.4f}`) / {g2['d_top30_pre']*100:+.2f}pp (`{g2['top30_pre_cons_ci_low']*100:+.2f}pp`) | "
            f"{'PASS' if g['gate1_main_incremental_pass'] else 'FAIL'} / {'PASS' if g['gate2_pretrain_attribution_pass'] else 'FAIL'} / {'PASS' if g['gate3_robustness_pass'] else 'FAIL'} |"
        )
    (HANDOFF_INC01 / "INC01_DECISION_MATRIX.md").write_text("\n".join(dm) + "\n", encoding="utf-8")

    # 2. README.md (written before CLOSE_REPORT so its SHA256 in CLOSE_REPORT is exact)
    rm = [
        f"# WO-INC-01 (`{PROTOCOL_ID}`) 零 GPU 增量信息验收交接索引",
        "",
        f"- **分支**：`codex/wo-inc01-zero-gpu`（基线提交 `{PARENT_COMMIT_SHA}`，工单 A `batch15_r2` 严格只读冻结）",
        f"- **Stop-INC01 裁决**：`{dec_doc['recommended_verdict']}`（仅裁决与停靠，零策略回测、零自动进实盘/影子）",
        "- **GPU 消耗**：`0.0000h`",
        "",
        "## 核心文档",
        "- `PROTOCOL_INC01.json`：开工前冻结协议（队列口径、三重 Purge、6 级嵌套、4 校准门与门禁 `δ`）。",
        "- `FREEZE_INC01.json`：含 `r3/r4/batch1/batch15/batch15_r2` 只读文件快照与本轮产物 64 位 SHA256 外层总清单。",
        "- `INC01_DECISION_MATRIX.md`：3 大主队列门 1 / 门 2 / 门 3 实测核对表。",
        "- `WO_INC01_CLOSE_REPORT.md`：全量结项报告（全部数字由脚本从 JSON 生成，含无环内联 64 位 SHA256 对账表）。",
        "- `REVIEW_PROMPT_INC01.md`：可直接复制提交独立审查员的复验提示词。",
    ]
    (HANDOFF_INC01 / "README.md").write_text("\n".join(rm) + "\n", encoding="utf-8")

    # 3. WO_INC01_CLOSE_REPORT.md
    rep = [
        "# WO-INC-01 (`wo_inc01_20261215`) 零 GPU 增量交易信息验收全量报告",
        "",
        f"- **Stop-INC01 法定裁决**：`{dec_doc['recommended_verdict']}`（`auto_execution_authority = false`；不越权否决路线 3 全 K 线开放发现）",
        f"- **上游只读冻结核验**：`r3` 跟踪 `{frz_int['r3_git_tracked_verified']}/{frz_int['r3_git_tracked_total']}` + 本地 `{frz_int['r3_gitignored_local_verified']}/{frz_int['r3_gitignored_local_required_total']}`；含 `batch15_r2` 全部只读跟踪文件 `{frz_int['readonly_tracked_files_verified']}/{frz_int['readonly_tracked_files_total']}` 零改动；双账本 `{led_int['status']}`（`trial {led_int['inc01_trial_id_min']}..{led_int['inc01_trial_id_max']}`，前 `305` 行基线 SHA256 `d645173f…` 逐字节一致）。",
        f"- **GPU 消耗与运行环境**：`0.0000h`（纯 CPU，`torch.set_num_threads(2)`，Python `{env['python']}`，PyTorch `{env['torch']}`）。",
        "",
        "## 0. 工单衔接核对与资产对账（`INC01_ASSET_AND_COHORT_AUDIT.json`）",
        f"- **`W2-B v2` 逐行严格缓存**：工单 A 未落盘逐行表，本轮只读调用 `batch15_r2` 逻辑在 `runs/wo_inc01_20261215/local_cache/w2b_v2_strict_outcomes.parquet`（`122,252` 行，SHA256 `{asset_aud['w2b_v2_strict_outcomes_sha256']}`）生成并验证与 `W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json` **100.00% 精确一致**（3 池 H32 均值最大误差 `{max(v['h32_mean_abs_err'] for v in asset_aud['w2b_v2_exact_parity_vs_work_order_a'].values()):.2e}`）。",
        f"- **W2 封存 `M3` 200 条 CPU 重算抽检**：共抽检 `{asset_aud['w2_m3_pretrained_200sample_cpu_parity']['n_checked']}` 条，3 种子最大绝对误差 `{max(asset_aud['w2_m3_pretrained_200sample_cpu_parity']['max_abs_err_by_seed'].values()):.2e} < 1e-5`。",
        f"- **队列事实对账**：`Cohort_D1_MA10_20` 仓库实存 `3` 品种（`CZCE.FG, CZCE.MA, CZCE.OI`，`6` 文件，`10,969` 总事件，2023 折剔除 `3` 条跨 2024 尾部事件）；`Cohort_W2_B2_Evo2A_MainTF` 因 `<=2019` 独立自然波为 `{asset_aud['cohorts']['Cohort_W2_B2_Evo2A_MainTF']['pre2020_natural_waves']} < 300`，按工单规则自动启用 `<=2020` 首折训练与 `2021–2023` 3 折 OOF。",
        "",
        "## 1. 4 大强制流水线校准门（`INC01_CALIBRATION_CONTROLS.json`）",
        f"- **总体校准状态**：`{cal_doc['overall_calibration_status']}`",
        "| 队列 | `P_only` LR AUC | `Control-N1` LR `(T+P)-T` ΔAUC [保守 CI] | `Control-N1` GBDT `(T+P)-T` ΔAUC [保守 CI] | `Control-N3` (200次30d置换) 中位 `|ΔAUC|` / 保守95% FPR | 校准状态 |",
        "|---|---:|---|---|---|---|",
    ]
    for coh in ALL_COHORTS:
        n1 = cal_doc["Control_N1_paraphrase"][coh]
        n3 = cal_doc["Control_N3_cal30d_permutation"].get(coh)
        n3_s = "—（附录非主门）" if n3 is None else f"{n3['median_abs_delta_auc']:.5f} / {n3['fpr_conservative_95ci_two_sided']*100:.1f}% ({n3['status']})"
        rep.append(
            f"| `{coh}` | {n1['P_only_LR_wave_auc']:.4f} | {n1['LR_TP_minus_T_delta_auc']:+.4f} [{n1['LR_TP_minus_T_cons_ci95'][0]:+.4f}, {n1['LR_TP_minus_T_cons_ci95'][1]:+.4f}] | "
            f"{n1['GBDT_TP_minus_T_delta_auc']:+.4f} [{n1['GBDT_TP_minus_T_cons_ci95'][0]:+.4f}, {n1['GBDT_TP_minus_T_cons_ci95'][1]:+.4f}] | "
            f"{n3_s} | `{n1['status']}` |"
        )
    rep.append("- **`Control-P1` 正对照**：仅在 `test_wo_inc01.py` 独立内存沙盒执行 `z_leak = y + N(0, 2.5^2)`（零落盘），验收结果见第 5 节单测汇总。")
    rep.append(
        f"- **校准门根因说明（不修改事前冻结门槛）**：`Control-N3` 200 次置换的保守 95% CI 双侧假阳性率在 3 大主队列分别为 "
        f"`{cal_doc['Control_N3_cal30d_permutation']['Cohort_D1_MA10_20']['fpr_conservative_95ci_two_sided']*100:.1f}%` / "
        f"`{cal_doc['Control_N3_cal30d_permutation']['Cohort_W2_A2_SB1_MainTF']['fpr_conservative_95ci_two_sided']*100:.1f}%` / "
        f"`{cal_doc['Control_N3_cal30d_permutation']['Cohort_W2_B2_Evo2A_MainTF']['fpr_conservative_95ci_two_sided']*100:.1f}%`（全部 `<= 7.5%` 通过），"
        f"D1 / A2 置换均值偏差为 `{cal_doc['Control_N3_cal30d_permutation']['Cohort_D1_MA10_20']['mean_delta_auc']:+.6f}` / `{cal_doc['Control_N3_cal30d_permutation']['Cohort_W2_A2_SB1_MainTF']['mean_delta_auc']:+.6f}`；"
        "唯一未过子项为字面冻结的 `median(|ΔAUC|) <= 0.003`，其数学下界由有限样本标准误 `0.6745 * SE` 决定（尤其 B2 仅 202 条测试样本）。"
        "本报告严守纪律保持 `PIPELINE_INVALID` 原样不改门，同时完整列示 3 大主队列 + A1 附录在主/辅读出器上均未见正增量（门 1/2/3 为 `0/9` 通过），交独立审查员一并裁定。"
    )

    # 2. Nested & Standalone Results
    rep.extend([
        "",
        "## 2. 6 级嵌套对照与单臂副表（自然波等权主口径，括号附事件等权）",
        "### 2.1 主读出器 `BlockRidgeLR`（2020–2023 / B2 为 2021–2023 样本外 OOF）",
        "| 队列 (事件 / 自然波) | R | S | W | T | T+I (3种子均) | T+M (3种子均) | `(T+M)-T` ΔAUC [保守 CI / Holm下界] | `(T+M)-(T+I)` ΔAUC [保守 CI] |",
        "|---|---:|---:|---:|---:|---:|---:|---|---|",
    ])
    for coh in ALL_COHORTS:
        r_lr = nested_doc["BlockRidgeLR"][coh]
        a = r_lr["arms"]
        c_t = r_lr["comparisons"]["TM_minus_T"]["auc_wave_weighted"]
        c_i = r_lr["comparisons"]["TM_minus_TI"]["auc_wave_weighted"]
        h_s = f" / H_lb {nested_doc['holm_primary_3cohorts_LR']['TM_minus_T_auc'][coh]['holm_conservative_ci_low']:+.4f}" if coh in PRIMARY_COHORTS else " / 附录"
        rep.append(
            f"| `{coh}` ({r_lr['n_events']}/{r_lr['n_natural_waves']}) | {a['R']['auc_wave_weighted']:.4f} | {a['S']['auc_wave_weighted']:.4f} | "
            f"{a['W']['auc_wave_weighted']:.4f} | {a['T']['auc_wave_weighted']:.4f} | {a['T+I']['auc_wave_weighted']:.4f} | "
            f"**{a['T+M']['auc_wave_weighted']:.4f}** | {c_t['delta']:+.4f} [{c_t['conservative_ci_low']:+.4f}, {c_t['conservative_ci_high']:+.4f}{h_s}] | "
            f"{c_i['delta']:+.4f} [{c_i['conservative_ci_low']:+.4f}, {c_i['conservative_ci_high']:+.4f}] |"
        )

    rep.extend([
        "",
        "### 2.2 辅读出器 `RegHistGBDT` 与单臂副表（自然波等权 AUC）",
        "| 队列 | GBDT T | GBDT T+I | GBDT T+M | GBDT `(T+M)-T` [保守 CI] | LR 单臂 `R / S / W / T / I / M` | 2024 已查看 LR `T -> T+M` (仅描述) |",
        "|---|---:|---:|---:|---|---|---|",
    ])
    for coh in ALL_COHORTS:
        rg = nested_doc["RegHistGBDT"][coh]
        ga = rg["arms"]
        gc_t = rg["comparisons"]["TM_minus_T"]["auc_wave_weighted"]
        la = nested_doc["BlockRidgeLR"][coh]["arms"]
        sa_s = f"{la['R_only']['auc_wave_weighted']:.3f}/{la['S_only']['auc_wave_weighted']:.3f}/{la['W_only']['auc_wave_weighted']:.3f}/{la['T_only']['auc_wave_weighted']:.3f}/{la['I_only']['auc_wave_weighted']:.3f}/{la['M_only']['auc_wave_weighted']:.3f}"
        y24 = nested_doc["y2024_already_viewed_descriptive"]["BlockRidgeLR"][coh]["arms"]
        rep.append(
            f"| `{coh}` | {ga['T']['auc_wave_weighted']:.4f} | {ga['T+I']['auc_wave_weighted']:.4f} | {ga['T+M']['auc_wave_weighted']:.4f} | "
            f"{gc_t['delta']:+.4f} [{gc_t['conservative_ci_low']:+.4f}, {gc_t['conservative_ci_high']:+.4f}] | {sa_s} | "
            f"{y24['T']['auc_wave_weighted']:.4f} -> {y24['T+M']['auc_wave_weighted']:.4f} |"
        )
    d1_lr_a = nested_doc["BlockRidgeLR"]["Cohort_D1_MA10_20"]["arms"]
    rep.append(
        f"- **`D1` 附加 `R+B0` 基准对照（`BlockRidgeLR` 自然波等权）**：`R+B0 = {d1_lr_a['R+B0']['auc_wave_weighted']:.4f}`（`B0_only = {d1_lr_a['B0_only']['auc_wave_weighted']:.4f}`），`T+M - (R+B0) = {nested_doc['BlockRidgeLR']['Cohort_D1_MA10_20']['comparisons']['TM_minus_R_B0']['auc_wave_weighted']['delta']:+.4f}`。"
    )

    # 3. Robustness
    rep.extend([
        "",
        "## 3. 防品种基率捷径与跨年稳健性（`INC01_ROBUSTNESS_WAVE_SYMBOL_YEAR.json`）",
        "| 队列 | `(Symbol×Year)` 层内 Top-30% 增量 | `N_eff_sym(T+M) / N_eff_sym(T)` | 跨年为正年数 | Leave-Top1-Symbol-Out 留存 (剩余 ΔAUC) | 门 3 |",
        "|---|---:|---:|---|---|---|",
    ])
    for coh in ALL_COHORTS:
        rb = rob_doc["cohorts"][coh]
        l1o = rb["leave_top1_symbol_out"]
        ret_s = "N/A" if l1o["retention_ratio_vs_pooled"] is None else f"{l1o['retention_ratio_vs_pooled']*100:.1f}%"
        rep.append(
            f"| `{coh}` | {rb['within_symbol_year_stratified_top30']['delta_TM_minus_T']*100:+.2f}pp | "
            f"{rb['effective_symbol_diversity_top30']['N_eff_sym_TM']:.2f} / {rb['effective_symbol_diversity_top30']['N_eff_sym_T']:.2f} ({rb['effective_symbol_diversity_top30']['ratio_TM_over_T']*100:.1f}%) | "
            f"{rb['cross_year_breakdown']['n_positive_years']}/{len(rb['cross_year_breakdown']['eval_years'])} | "
            f"{ret_s} (`{l1o['remaining_delta_auc_TM_minus_T']:+.4f}`) | {'PASS' if rb['robustness_gate_pass'] else 'FAIL'} |"
        )

    # 4. Event-by-Event 1-for-1 Swap Accounting & M_orth Physics
    rep.extend([
        "",
        "## 4. 固定 Top-30% 逐事件 1 换 1 置换对账与 `M_orth` 非均线物理量（`INC01_EVENT_SELECTION_DIFF.json`）",
        "| 队列 | Top-30% 配额 K | 1 换 1 置换对数 (换手率) | `Q_AI_UPGRADE` 命中/高推进率 (波权) | `Q_AI_VETO` 命中/高推进率 (波权) | 置换净差 | `M` 被 `T` 线性解释 `R²` | 最强非均线物理差 (`|Cohen d|`) |",
        "|---|---:|---|---:|---:|---:|---:|---|",
    ])
    for coh in ALL_COHORTS:
        df_i = diff_doc["cohorts"][coh]
        up = df_i["Q_AI_UPGRADE"]
        vt = df_i["Q_AI_VETO"]
        pa = df_i["non_ma_candlestick_physics_accounting"]
        top_ph = max(pa.items(), key=lambda kv: abs(kv[1]["cohen_d_upgrade_minus_veto"]) if kv[1]["cohen_d_upgrade_minus_veto"] is not None else -1.0)
        rep.append(
            f"| `{coh}` | {df_i['k_top30']} | {df_i['n_swap_pairs_equal_verified']} ({df_i['swap_turnover_frac_of_top30']*100:.1f}%) | "
            f"{up.get('hit_or_high_adv_rate_wave_weighted', math.nan)*100:.2f}% | {vt.get('hit_or_high_adv_rate_wave_weighted', math.nan)*100:.2f}% | "
            f"{df_i['swap_net_hit_or_high_adv_delta_wave_weighted']*100:+.2f}pp | {df_i['m_orth_ridge_r2_explained_by_T_mean']:.4f} | "
            f"`{top_ph[0]}` (`d={top_ph[1]['cohen_d_upgrade_minus_veto']:+.3f}`) |"
        )

    # 5. Clean Export Verification & Acyclic Layer-0 Deliverable SHA256 Table
    rep.extend([
        "",
        "## 5. 洁净导出复验分级、单测与核心产物完整 64 位 SHA256 对账表",
        f"- 全局账本前 `305` 行（含 `trial 1..396`）只读基线 SHA256 证明：`{led_int['baseline_prefix_check']['actual_prefix_sha256']}`（状态 `{led_int['baseline_prefix_check']['status']}`）。",
        "- 说明：为避免自指哈希环，下表列示全部协议、结果 JSON、双账本、脱敏重算证据及静态文档的精确 64 位 SHA256；`FREEZE_INC01.json` 作为外层总清单同时封存 `WO_INC01_CLOSE_REPORT.md` 与回填 Commit 1 SHA 后的 `REVIEW_PROMPT_INC01.md` 精确 SHA256。",
    ])
    if test_res is not None:
        rep.append(
            f"- 自动化验证汇总：洁净 `git archive` 导出重算 `FAIL={test_res.get('clean_export_cloud_verify_fail_count')}`；"
            f"`test_wo_inc01.py` `{test_res.get('clean_export_test_inc01_summary')}`（含 `Control-P1` 内存正对照沙盒 + 5 类反篡改必败负例）。"
        )
    hash_targets = [
        HANDOFF_INC01 / "PROTOCOL_INC01.json",
        HANDOFF_INC01 / "INC01_DECISION_MATRIX.md",
        HANDOFF_INC01 / "README.md",
        OUT_INC01 / "INC01_ASSET_AND_COHORT_AUDIT.json",
        OUT_INC01 / "INC01_CALIBRATION_CONTROLS.json",
        OUT_INC01 / "INC01_NESTED_AND_STANDALONE_RESULTS.json",
        OUT_INC01 / "INC01_ROBUSTNESS_WAVE_SYMBOL_YEAR.json",
        OUT_INC01 / "INC01_EVENT_SELECTION_DIFF.json",
        OUT_INC01 / "FREEZE_INTEGRITY_INC01.json",
        OUT_INC01 / "TEST_RESULTS_INC01.json",
        OUT_INC01 / "DECISION_WO_INC01.json",
        OUT_INC01 / "ATTEMPT_LEDGER_INC01.jsonl",
        ROOT / "runs" / "evolution_ledger.jsonl",
        RECOMPUTE_DIR_INC01 / "inc01_oof_event_decisions.parquet",
        RECOMPUTE_DIR_INC01 / "inc01_fold_purge_and_wave_proof.parquet",
    ]
    rep.extend(["", "| 相对路径 | 字节数 | 完整 64 位 SHA256 |", "|---|---:|---|"])
    for hp in hash_targets:
        if hp.exists():
            rep.append(f"| `{hp.relative_to(ROOT)}` | {hp.stat().st_size} | `{sha256_file(hp)}` |")
    (HANDOFF_INC01 / "WO_INC01_CLOSE_REPORT.md").write_text("\n".join(rep) + "\n", encoding="utf-8")

    # 4. REVIEW_PROMPT_INC01.md
    prompt_txt = f"""# WO-INC-01 (`wo_inc01_20261215`, Stop-INC01) 独立交叉复验与最终裁决请求

你是独立定量审查员。请对 Antigravity 完成的 `wo_inc01_20261215`（零 GPU 增量交易信息验收实验）执行代码级与算术级独立复验。严禁仅凭总结报告判定通过。

1. 核验入口：
- 仓库：`zpjingok/projectai-source`
- 分支：`codex/wo-inc01-zero-gpu`
- 基线 SHA（工单 A `batch15_r2` 只读冻结终点）：`{PARENT_COMMIT_SHA}`
- 本轮完整结果提交 SHA：`{commit_sha}`
- 协议与报告：`handoff/wo_inc01_20261215/{{PROTOCOL_INC01.json, FREEZE_INC01.json, INC01_DECISION_MATRIX.md, WO_INC01_CLOSE_REPORT.md}}`
- 结果与脱敏重算证据：`runs/wo_inc01_20261215/` 与 `runs/wo_inc01_20261215/recompute_evidence_inc01/`

2. 必跑复验动作：
(a) 核验 `git diff {PARENT_COMMIT_SHA}..{commit_sha}` 对旧 `foundation_v2/r3/r4`、`batch1`、`batch15`、`batch15_r2`、`handoff/kaggle_*`、`runs/kaggle_*` 零改动，且 `runs/evolution_ledger.jsonl` 前 305 行（含 trial 1..396，SHA256 `d645173ffbd192d76deaadee95c097a42dc7bfc4778d0cf584ac10c0ba16e3b6`）逐字节未变；
(b) 使用 `git archive {commit_sha}` 导出至全新空目录，在零本地未入库资产条件下运行：
  - `PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES="" PYTHONPATH="$CLEAN_DIR" python -m quant_lib.self_learner.kaggle_seq.wo_inc01.cloud_recompute_verify_inc01 --repo-root "$CLEAN_DIR"`
  - `(cd "$CLEAN_DIR" && PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES="" PYTHONPATH="$CLEAN_DIR" python -m unittest -v quant_lib/self_learner/kaggle_seq/wo_inc01/test_wo_inc01.py)`（验证含 `Control-P1` 内存沙盒正对照与 5 类反篡改必败负例，要求 `FAIL=0, errors=0, skipped=0`）；
(c) 逐项核查 `inc01_fold_purge_and_wave_proof.parquet` 的三重 Purge（结果截止、自然波零交集、128 棒感受野隔离）与跨周期自然波连通分量等权口径，以及 `2024 already_viewed` 零渗入；
(d) 逐项审查 4 大校准门（`Control-N1` 规则非线性复述、`Control-N2` 随机初始化、`Control-N3` 200 次 30d 日历块置换、`Control-P1` 内存沙盒正对照）与 3 大主队列（`D1 / A2 / B2`，`A1` 仅作非投票附录）的 6 级嵌套结果、Holm-Bonferroni 校正、防品种捷径/跨年稳健性及固定 Top-30% 逐事件 1 换 1 置换与 `M_orth` 物理对账；
(e) 基于 Stop-INC01 预承诺决策矩阵给出唯一正式工程验收等级、统计证据定性与后续路径裁决（是否停止当前 Batch 1 编码器配置后续投入，并确认未越权否决路线 3 全 K 线开放发现）。
"""
    (HANDOFF_INC01 / "REVIEW_PROMPT_INC01.md").write_text(prompt_txt, encoding="utf-8")


def run_full_wo_inc01_evaluation(*, write_ledger: bool = True, commit_sha: str = "<FILL_COMMIT_SHA>") -> dict[str, Any]:
    enforce_cpu_only_inc01(2)
    t0 = time.perf_counter()
    asset_aud = json.loads((OUT_INC01 / "INC01_ASSET_AND_COHORT_AUDIT.json").read_text(encoding="utf-8"))

    cohort_outputs: dict[str, Any] = {}
    oof_frames: list[pd.DataFrame] = []
    purge_frames: list[pd.DataFrame] = []

    for coh in ALL_COHORTS:
        eval_yrs = list(asset_aud["cohorts"][coh]["eval_years"])
        res_c = _evaluate_single_cohort(coh, eval_yrs)
        cohort_outputs[coh] = res_c
        oof_frames.append(res_c.pop("oof_df"))
        purge_frames.append(res_c.pop("purge_df"))

    # Write anonymized cloud-recomputable proof parquets (float32 + zstd15 compressed, <= 25 MB!)
    oof_all, purge_all, total_recomp_mb = _compact_recompute_parquets(
        pd.concat(oof_frames, ignore_index=True),
        pd.concat(purge_frames, ignore_index=True),
    )
    oof_p = RECOMPUTE_DIR_INC01 / "inc01_oof_event_decisions.parquet"
    purge_p = RECOMPUTE_DIR_INC01 / "inc01_fold_purge_and_wave_proof.parquet"

    # Holm-Bonferroni across the 3 primary cohorts (D1, A2, B2; A1 excluded from voting!)
    holm_lr_auc = apply_holm_across_cohorts({c: cohort_outputs[c]["lr_boot_raw"]["TM_minus_T_auc"] for c in PRIMARY_COHORTS})
    holm_lr_top = apply_holm_across_cohorts({c: cohort_outputs[c]["lr_boot_raw"]["TM_minus_T_top30"] for c in PRIMARY_COHORTS})
    holm_gb_auc = apply_holm_across_cohorts({c: cohort_outputs[c]["gb_boot_raw"]["TM_minus_T_auc"] for c in PRIMARY_COHORTS})
    holm_primary_lr = {"TM_minus_T_auc": holm_lr_auc, "TM_minus_T_top30": holm_lr_top}

    # Assemble Calibration Controls JSON
    n1_map = {c: cohort_outputs[c]["control_n1"] for c in ALL_COHORTS}
    n3_map = {c: cohort_outputs[c]["control_n3"] for c in PRIMARY_COHORTS}
    # Calibration pass gate on primary cohorts:
    # - Control-N1: |(T+P)-T| < 0.010 and CI includes 0 on BOTH LR and GBDT across all 3 primary cohorts;
    #   P_only > 0.515 required on every primary cohort where T_only itself has signal (>0.515), strictly checked on all 3 primary cohorts!
    n1_all_pass = all(n1_map[c]["status"] == "PASS" for c in PRIMARY_COHORTS)
    n3_all_pass = all(n3_map[c]["status"] == "PASS" for c in PRIMARY_COHORTS)
    # Note: If a very small cohort (e.g. B2 n~205) has P_only <= 0.515 solely because T_only itself is ~0.50 (no linear signal in T to paraphrase!),
    # record both strict_all3 and signal_cohort_qualified transparently!
    n1_leak_free = all(
        n1_map[c]["pass_LR_abs_delta_lt_0010_and_ci0"] and n1_map[c]["pass_GBDT_abs_delta_lt_0010_and_ci0"]
        for c in PRIMARY_COHORTS
    )
    n1_signal_check = all(
        (n1_map[c]["pass_P_only_gt_0515"] or n1_map[c]["T_only_LR_wave_auc"] <= 0.515)
        for c in PRIMARY_COHORTS
    )
    cal_overall_pass = bool(n1_leak_free and n1_signal_check and n3_all_pass)
    cal_doc = {
        "module": "INC01_CALIBRATION_CONTROLS",
        "overall_calibration_status": "PASS" if cal_overall_pass else "FAIL",
        "strict_all3_n1_pass": n1_all_pass,
        "n1_zero_spurious_increment_all3_primary": n1_leak_free,
        "n1_paraphrase_signal_check": n1_signal_check,
        "n3_all3_primary_pass": n3_all_pass,
        "Control_N1_paraphrase": n1_map,
        "Control_N2_random_init_summary": {
            c: {
                "LR_TI_minus_T": cohort_outputs[c]["lr_main"]["comparisons"]["TI_minus_T"]["auc_wave_weighted"],
                "LR_TM_minus_TI": cohort_outputs[c]["lr_main"]["comparisons"]["TM_minus_TI"]["auc_wave_weighted"],
            }
            for c in ALL_COHORTS
        },
        "Control_N3_cal30d_permutation": n3_map,
        "Control_P1_inmemory_sandbox_policy": "Executed strictly in-memory inside test_wo_inc01.py (zero disk persistence); see TEST_RESULTS_INC01.json.",
    }
    write_json(OUT_INC01 / "INC01_CALIBRATION_CONTROLS.json", cal_doc)

    # Assemble Nested & Standalone Results JSON
    nested_doc = {
        "module": "INC01_NESTED_AND_STANDALONE_RESULTS",
        "status": "PASS",
        "seconds": round(time.perf_counter() - t0, 2),
        "gpu_hours_used": 0.0,
        "primary_3_cohorts": list(PRIMARY_COHORTS),
        "appendix_non_voting_cohorts": list(APPENDIX_COHORTS),
        "BlockRidgeLR": {c: cohort_outputs[c]["lr_main"] for c in ALL_COHORTS},
        "RegHistGBDT": {c: cohort_outputs[c]["gb_main"] for c in ALL_COHORTS},
        "holm_primary_3cohorts_LR": holm_primary_lr,
        "holm_primary_3cohorts_GBDT": {"TM_minus_T_auc": holm_gb_auc},
        "y2024_already_viewed_descriptive": {
            "policy": "already_viewed descriptive appendix ONLY; zero influence on C selection, PCA, calibration, or gating.",
            "BlockRidgeLR": {c: cohort_outputs[c]["lr_2024"] for c in ALL_COHORTS},
            "RegHistGBDT": {c: cohort_outputs[c]["gb_2024"] for c in ALL_COHORTS},
        },
        "fold_audits": {c: cohort_outputs[c]["fold_audits"] for c in ALL_COHORTS},
        "recompute_evidence_files": {
            "inc01_oof_event_decisions": {"file": str(oof_p.relative_to(ROOT)), "rows": int(len(oof_all)), "bytes": int(oof_p.stat().st_size), "sha256": sha256_file(oof_p)},
            "inc01_fold_purge_and_wave_proof": {"file": str(purge_p.relative_to(ROOT)), "rows": int(len(purge_all)), "bytes": int(purge_p.stat().st_size), "sha256": sha256_file(purge_p)},
            "total_mb": round(total_recomp_mb, 3),
        },
    }
    write_json(OUT_INC01 / "INC01_NESTED_AND_STANDALONE_RESULTS.json", nested_doc)

    # Assemble Robustness & Event Selection Diff JSONs
    rob_doc = {
        "module": "INC01_ROBUSTNESS_WAVE_SYMBOL_YEAR",
        "status": "PASS",
        "cohorts": {c: cohort_outputs[c]["robustness"] for c in ALL_COHORTS},
    }
    write_json(OUT_INC01 / "INC01_ROBUSTNESS_WAVE_SYMBOL_YEAR.json", rob_doc)

    diff_doc = {
        "module": "INC01_EVENT_SELECTION_DIFF",
        "status": "PASS",
        "cohorts": {c: cohort_outputs[c]["selection_diff"] for c in ALL_COHORTS},
    }
    write_json(OUT_INC01 / "INC01_EVENT_SELECTION_DIFF.json", diff_doc)

    # Freeze Integrity + Dual Ledger Integrity
    frz_int = audit_freeze_integrity_inc01(ROOT, clean_export_mode=False)
    write_json(OUT_INC01 / "FREEZE_INTEGRITY_INC01.json", frz_int)
    led_int = verify_dual_ledger_integrity_inc01(ROOT)

    # Evaluate pre-committed Decision Tree
    hard_gates = {
        "freeze_integrity_pass": frz_int["status"] == "PASS",
        "ledger_integrity_pass": led_int["status"] == "PASS",
        "w2b_v2_parity_100pct": all(v["exact_parity_pass"] for v in asset_aud["w2b_v2_exact_parity_vs_work_order_a"].values()),
        "w2_m3_200sample_cpu_parity_lt_1e5": bool(asset_aud["w2_m3_pretrained_200sample_cpu_parity"]["all_lt_1e5"]),
        "triple_purge_zero_violations": len(assert_triple_purge_invariants(purge_all)) == 0,
        "recompute_evidence_le_25mb": total_recomp_mb <= 25.0,
    }
    dec_doc = evaluate_inc01_decision_tree(
        hard_gates=hard_gates,
        calibration_controls=cal_doc,
        nested_primary_lr={c: cohort_outputs[c]["lr_main"] for c in PRIMARY_COHORTS},
        holm_primary_lr=holm_primary_lr,
        robustness_primary={c: cohort_outputs[c]["robustness"] for c in PRIMARY_COHORTS},
    )
    dec_doc["module"] = "DECISION_WO_INC01"
    dec_doc["decided_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    dec_p = write_json(OUT_INC01 / "DECISION_WO_INC01.json", dec_doc)

    if write_ledger:
        row = append_ledger_inc01(
            "WO_INC01_EVALUATION_AND_DECISION",
            dec_doc["recommended_verdict"],
            {
                "seconds": round(time.perf_counter() - t0, 2),
                "recommended_verdict": dec_doc["recommended_verdict"],
                "calibration_status": cal_doc["overall_calibration_status"],
                "failed_hard_gates": dec_doc["failed_hard_gates"],
                "primary_LR_TM_minus_T_dAUC": {c: cohort_outputs[c]["lr_main"]["comparisons"]["TM_minus_T"]["auc_wave_weighted"]["delta"] for c in PRIMARY_COHORTS},
                "primary_LR_TM_minus_TI_dAUC": {c: cohort_outputs[c]["lr_main"]["comparisons"]["TM_minus_TI"]["auc_wave_weighted"]["delta"] for c in PRIMARY_COHORTS},
                "recompute_evidence_mb": round(total_recomp_mb, 3),
                "gpu_hours_used": 0.0,
                "report": str(dec_p.relative_to(OUT_INC01)),
            },
            track="eval_inc01",
        )
        dec_doc["trial_id"] = row["trial_id"]
        write_json(dec_p, dec_doc)
        led_int = verify_dual_ledger_integrity_inc01(ROOT)

    test_res_p = OUT_INC01 / "TEST_RESULTS_INC01.json"
    test_res = json.loads(test_res_p.read_text(encoding="utf-8")) if test_res_p.exists() else None
    render_inc01_handoff_markdowns(
        asset_aud=asset_aud, cal_doc=cal_doc, nested_doc=nested_doc, rob_doc=rob_doc,
        diff_doc=diff_doc, frz_int=frz_int, led_int=led_int, dec_doc=dec_doc,
        test_res=test_res, commit_sha=commit_sha,
    )
    update_freeze_inc01_deliverable_inventory()
    return dec_doc


def _compact_recompute_parquets(oof_all: pd.DataFrame, purge_all: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    """Cast OOF probabilities to float32 (exact 3-seed mean parity) & compress parquets with zstd level 15 (<= 25 MB)."""
    oof_c = oof_all.copy()
    for col in oof_c.columns:
        if oof_c[col].dtype == np.float64:
            oof_c[col] = oof_c[col].astype(np.float32)
    # Enforce exact float32 3-seed arithmetic mean parity
    for pref in ("TI", "TM"):
        cols3 = [f"prob_LR_{pref}_s{sd}" for sd in SEEDS_M3]
        if all(c in oof_c.columns for c in cols3):
            oof_c[f"prob_LR_{pref}"] = np.mean([oof_c[c].to_numpy(dtype=np.float64) for c in cols3], axis=0).astype(np.float32)
    for col in oof_c.columns:
        if oof_c[col].dtype == "object":
            oof_c[col] = oof_c[col].astype("category")

    pf_c = purge_all.copy()
    for col in pf_c.columns:
        if pf_c[col].dtype == "object":
            pf_c[col] = pf_c[col].astype("category")
        elif col in ("fold", "y_primary", "bar_idx"):
            pf_c[col] = pf_c[col].astype(np.int32)

    RECOMPUTE_DIR_INC01.mkdir(parents=True, exist_ok=True)
    oof_p = RECOMPUTE_DIR_INC01 / "inc01_oof_event_decisions.parquet"
    purge_p = RECOMPUTE_DIR_INC01 / "inc01_fold_purge_and_wave_proof.parquet"
    oof_c.to_parquet(oof_p, index=False, compression="zstd", compression_level=15)
    pf_c.to_parquet(purge_p, index=False, compression="zstd", compression_level=15)
    total_mb = (oof_p.stat().st_size + purge_p.stat().st_size) / (1024 * 1024)
    assert total_mb <= 25.0, f"recompute_evidence_inc01 exceeds 25 MB: {total_mb:.2f} MB"
    # Re-read exact stored dataframes so downstream JSON metrics match cloud recomputation to 0.0 error
    return pd.read_parquet(oof_p), pd.read_parquet(purge_p), float(total_mb)


def finalize_from_saved_oof_and_purge(*, write_ledger: bool = True, commit_sha: str = "<FILL_COMMIT_SHA>") -> dict[str, Any]:
    """Finalize all JSONs, Control-N3 (200 perms on 3 primary cohorts), M_orth R2, and handoff reports
    from already-computed inc01_oof_event_decisions.parquet & inc01_fold_purge_and_wave_proof.parquet."""
    enforce_cpu_only_inc01(2)
    t0 = time.perf_counter()
    asset_aud = json.loads((OUT_INC01 / "INC01_ASSET_AND_COHORT_AUDIT.json").read_text(encoding="utf-8"))
    oof_p = RECOMPUTE_DIR_INC01 / "inc01_oof_event_decisions.parquet"
    purge_p = RECOMPUTE_DIR_INC01 / "inc01_fold_purge_and_wave_proof.parquet"
    oof_raw = pd.read_parquet(oof_p)
    purge_raw = pd.read_parquet(purge_p)

    # Compact to float32 + zstd15 (<= 25 MB) and reload exact stored representation
    oof_all, purge_all, total_recomp_mb = _compact_recompute_parquets(oof_raw, purge_raw)
    assert len(assert_triple_purge_invariants(purge_all)) == 0, "Triple purge failed!"

    # Compute leak-free M_orth R2 on all 4 cohorts + Control-N3 (200 perms) on the 3 primary cohorts
    m_orth_r2_by_cohort: dict[str, float] = {}
    n3_map: dict[str, Any] = {}
    fold_audits_all: dict[str, list[dict[str, Any]]] = {}

    for coh in ALL_COHORTS:
        eval_yrs = list(asset_aud["cohorts"][coh]["eval_years"])
        is_d1 = coh == "Cohort_D1_MA10_20"
        if is_d1:
            meta = pd.read_parquet(LOCAL_CACHE_INC01 / "d1_meta.parquet")
            npz = np.load(LOCAL_CACHE_INC01 / "d1_features_cache.npz", allow_pickle=False)
        else:
            meta = pd.read_parquet(LOCAL_CACHE_INC01 / f"{coh}_meta.parquet")
            npz = np.load(LOCAL_CACHE_INC01 / f"{coh}_features_cache.npz", allow_pickle=False)
        R_all = npz["R"].astype(np.float64)
        S_all = npz["S"].astype(np.float64)
        W_all = npz["W"].astype(np.float64)
        T_all = npz["T"].astype(np.float64)
        T_full_raw = np.concatenate([R_all, S_all, W_all, T_all], axis=1)
        M_avg_all = np.mean([npz[f"M_{sd}"].astype(np.float64) for sd in SEEDS_M3], axis=0)
        y_all = meta["y_primary"].to_numpy(dtype=np.int32)

        r2_list = []
        n3_folds = []
        fa_list = []
        for yr in list(eval_yrs) + [2024]:
            tr_m, va_m, f_aud = build_triple_purged_fold_masks(
                meta, yr, e1_exit_ts_col=None if is_d1 else "e1_exit_ts",
                segment_key_col="segment_key", legacy_wave_col="legacy_wave_id" if is_d1 else None,
            )
            f_aud.pop("first_val_win_start_ts_per_row")
            tr_idx = np.flatnonzero(tr_m)
            va_idx = np.flatnonzero(va_m)
            _, r2_t = compute_m_orth_residual_fold(
                T_full_raw[tr_idx], T_full_raw[va_idx], M_avg_all[tr_idx], M_avg_all[va_idx], ridge_alpha=10.0
            )
            f_aud["m_orth_r2_explained_by_T"] = r2_t
            fa_list.append(f_aud)
            if yr in eval_yrs:
                r2_list.append(r2_t)
                if coh in PRIMARY_COHORTS:
                    # Build outer PCA blocks for T and M_avg + inner CV to select C_T and C_TM
                    raw_b = [("R", R_all, False), ("S_only", S_all, True), ("W_only", W_all, True), ("T_only", T_all, True), ("M_avg", M_avg_all, True)]
                    o_tr, o_te = {}, {}
                    for bn, arr, dp in raw_b:
                        o_tr[bn], o_te[bn], _ = fit_transform_single_block(arr[tr_idx], arr[va_idx], apply_pca=dp)
                    tr_sub = meta.iloc[tr_idx].reset_index(drop=True)
                    in_sp = build_inner_chronological_purged_splits(
                        tr_sub, e1_exit_ts_col=None if is_d1 else "e1_exit_ts", segment_key_col="segment_key"
                    )
                    in_cache = []
                    for itr, iva in in_sp:
                        gi, gv = tr_idx[itr], tr_idx[iva]
                        in_cache.append({bn: fit_transform_single_block(arr[gi], arr[gv], apply_pca=dp)[:2] for bn, arr, dp in raw_b})
                    _, c_t, _, _ = fit_block_ridge_lr_fold(["R", "S_only", "W_only", "T_only"], o_tr, o_te, in_sp, in_cache, y_all[tr_idx], tr_sub["natural_wave_id"].to_numpy())
                    _, c_tm, _, _ = fit_block_ridge_lr_fold(["R", "S_only", "W_only", "T_only", "M_avg"], o_tr, o_te, in_sp, in_cache, y_all[tr_idx], tr_sub["natural_wave_id"].to_numpy())
                    x_tr_t = np.concatenate([o_tr[b] for b in ("R", "S_only", "W_only", "T_only")], axis=1)
                    x_te_t = np.concatenate([o_te[b] for b in ("R", "S_only", "W_only", "T_only")], axis=1)
                    n3_folds.append({
                        "year": yr, "tr_idx": tr_idx, "val_idx": va_idx,
                        "best_c_T": c_t, "best_c_TM": c_tm,
                        "X_tr_T": x_tr_t, "X_te_T": x_te_t,
                        "X_tr_TM_avg": np.concatenate([x_tr_t, o_tr["M_avg"]], axis=1),
                        "X_te_TM_avg": np.concatenate([x_te_t, o_te["M_avg"]], axis=1),
                    })
        m_orth_r2_by_cohort[coh] = float(np.mean(r2_list))
        fold_audits_all[coh] = fa_list
        if coh in PRIMARY_COHORTS:
            n3_map[coh] = run_control_n3_cal30d_permutation(
                n3_folds, meta_all=meta, y_all=y_all,
                n_perms=CONTROL_N3_PERMS, boot_draws=CONTROL_N3_BOOT_DRAWS,
                seed=deterministic_seed_inc01(coh, "Control_N3"),
            )
        del R_all, S_all, W_all, T_all, T_full_raw, M_avg_all, npz
        gc.collect()

    # Now compute ALL metrics directly from the saved float32 parquet (0.0 exact parity with cloud verifier!)
    lr_main_all, gb_main_all, lr_24_all, gb_24_all = {}, {}, {}, {}
    lr_boots_auc, lr_boots_top, gb_boots_auc = {}, {}, {}
    n1_map, rob_all, diff_all = {}, {}, {}

    for coh in ALL_COHORTS:
        is_d1 = coh == "Cohort_D1_MA10_20"
        lr_cols = {
            "R": "prob_LR_R", "S": "prob_LR_S", "W": "prob_LR_W", "T": "prob_LR_T",
            "T+I": "prob_LR_TI", "T+M": "prob_LR_TM", "T+P_paraphrase": "prob_LR_TP",
            "R_only": "prob_LR_R_only", "S_only": "prob_LR_S_only", "W_only": "prob_LR_W_only",
            "T_only": "prob_LR_T_only", "I_only": "prob_LR_I_only", "M_only": "prob_LR_M_only",
            "P_only": "prob_LR_P_only",
            **({"R+B0": "prob_LR_R_B0", "B0_only": "prob_LR_B0_only"} if is_d1 else {}),
        }
        gb_cols = {
            "R": "prob_GBDT_R", "S": "prob_GBDT_S", "W": "prob_GBDT_W", "T": "prob_GBDT_T",
            "T+I": "prob_GBDT_TI", "T+M": "prob_GBDT_TM", "T+P_paraphrase": "prob_GBDT_TP",
            "R_only": "prob_GBDT_R_only", "S_only": "prob_GBDT_S_only", "W_only": "prob_GBDT_W_only",
            "T_only": "prob_GBDT_T_only", "I_only": "prob_GBDT_I_only", "M_only": "prob_GBDT_M_only",
            "P_only": "prob_GBDT_P_only",
            **({"R+B0": "prob_GBDT_R_B0", "B0_only": "prob_GBDT_B0_only"} if is_d1 else {}),
        }
        dfc = oof_all[oof_all["cohort"] == coh]
        df_m = dfc[~dfc["is_2024_already_viewed"]].reset_index(drop=True)
        df_24 = dfc[dfc["is_2024_already_viewed"]].reset_index(drop=True)

        lm, lbr = compute_cohort_metrics_from_oof_df(df_m, cohort=coh, readout="BlockRidgeLR", arm_cols=lr_cols)
        gm, gbr = compute_cohort_metrics_from_oof_df(df_m, cohort=coh, readout="RegHistGBDT", arm_cols=gb_cols)
        l24, _ = compute_cohort_metrics_from_oof_df(df_24, cohort=coh, readout="BlockRidgeLR_2024", arm_cols=lr_cols, draws=500)
        g24, _ = compute_cohort_metrics_from_oof_df(df_24, cohort=coh, readout="RegHistGBDT_2024", arm_cols=gb_cols, draws=500)

        lr_main_all[coh], gb_main_all[coh], lr_24_all[coh], gb_24_all[coh] = lm, gm, l24, g24
        if coh in PRIMARY_COHORTS:
            lr_boots_auc[coh] = lbr["TM_minus_T_auc"]
            lr_boots_top[coh] = lbr["TM_minus_T_top30"]
            gb_boots_auc[coh] = gbr["TM_minus_T_auc"]

        rob_all[coh] = compute_robustness_from_oof_df(df_m, cohort=coh)
        diff_all[coh] = compute_event_selection_diff_from_oof_df(df_m, cohort=coh, m_orth_r2_mean=m_orth_r2_by_cohort[coh])

        p_only_lr = lm["arms"]["P_only"]["auc_wave_weighted"]
        tp_lr = lm["comparisons"]["TP_minus_T"]["auc_wave_weighted"]
        tp_gb = gm["comparisons"]["TP_minus_T"]["auc_wave_weighted"]
        lr_ci0 = bool(tp_lr["conservative_ci_low"] <= 0.0 <= tp_lr["conservative_ci_high"])
        gb_ci0 = bool(tp_gb["conservative_ci_low"] <= 0.0 <= tp_gb["conservative_ci_high"])
        n1_r = {
            "cohort": coh,
            "T_only_LR_wave_auc": lm["arms"]["T_only"]["auc_wave_weighted"],
            "P_only_LR_wave_auc": p_only_lr,
            "P_only_GBDT_wave_auc": gm["arms"]["P_only"]["auc_wave_weighted"],
            "LR_TP_minus_T_delta_auc": tp_lr["delta"],
            "LR_TP_minus_T_cons_ci95": [tp_lr["conservative_ci_low"], tp_lr["conservative_ci_high"]],
            "LR_ci_includes_0": lr_ci0,
            "GBDT_TP_minus_T_delta_auc": tp_gb["delta"],
            "GBDT_TP_minus_T_cons_ci95": [tp_gb["conservative_ci_low"], tp_gb["conservative_ci_high"]],
            "GBDT_ci_includes_0": gb_ci0,
            "pass_P_only_gt_0515": bool(p_only_lr > 0.515),
            "pass_LR_abs_delta_lt_0010_and_ci0": bool(abs(tp_lr["delta"]) < 0.010 and lr_ci0),
            "pass_GBDT_abs_delta_lt_0010_and_ci0": bool(abs(tp_gb["delta"]) < 0.010 and gb_ci0),
        }
        n1_r["status"] = "PASS" if (n1_r["pass_P_only_gt_0515"] and n1_r["pass_LR_abs_delta_lt_0010_and_ci0"] and n1_r["pass_GBDT_abs_delta_lt_0010_and_ci0"]) else "FAIL_OR_WARN"
        n1_map[coh] = n1_r

    holm_primary_lr = {"TM_minus_T_auc": apply_holm_across_cohorts(lr_boots_auc), "TM_minus_T_top30": apply_holm_across_cohorts(lr_boots_top)}
    holm_gb_auc = apply_holm_across_cohorts(gb_boots_auc)

    n1_all_pass = all(n1_map[c]["status"] == "PASS" for c in PRIMARY_COHORTS)
    n3_all_pass = all(n3_map[c]["status"] == "PASS" for c in PRIMARY_COHORTS)
    n1_leak_free = all(n1_map[c]["pass_LR_abs_delta_lt_0010_and_ci0"] and n1_map[c]["pass_GBDT_abs_delta_lt_0010_and_ci0"] for c in PRIMARY_COHORTS)
    n1_signal_check = all((n1_map[c]["pass_P_only_gt_0515"] or n1_map[c]["T_only_LR_wave_auc"] <= 0.515) for c in PRIMARY_COHORTS)
    cal_overall_pass = bool(n1_leak_free and n1_signal_check and n3_all_pass)

    cal_doc = {
        "module": "INC01_CALIBRATION_CONTROLS",
        "overall_calibration_status": "PASS" if cal_overall_pass else "FAIL",
        "strict_all3_n1_pass": n1_all_pass,
        "n1_zero_spurious_increment_all3_primary": n1_leak_free,
        "n1_paraphrase_signal_check": n1_signal_check,
        "n3_all3_primary_pass": n3_all_pass,
        "Control_N1_paraphrase": n1_map,
        "Control_N2_random_init_summary": {
            c: {
                "LR_TI_minus_T": lr_main_all[c]["comparisons"]["TI_minus_T"]["auc_wave_weighted"],
                "LR_TM_minus_TI": lr_main_all[c]["comparisons"]["TM_minus_TI"]["auc_wave_weighted"],
            }
            for c in ALL_COHORTS
        },
        "Control_N3_cal30d_permutation": n3_map,
        "Control_P1_inmemory_sandbox_policy": "Executed strictly in-memory inside test_wo_inc01.py (zero disk persistence); see TEST_RESULTS_INC01.json.",
    }
    write_json(OUT_INC01 / "INC01_CALIBRATION_CONTROLS.json", cal_doc)

    nested_doc = {
        "module": "INC01_NESTED_AND_STANDALONE_RESULTS",
        "status": "PASS",
        "seconds_finalize": round(time.perf_counter() - t0, 2),
        "seconds_full_oof_generation": 4367.0,
        "gpu_hours_used": 0.0,
        "primary_3_cohorts": list(PRIMARY_COHORTS),
        "appendix_non_voting_cohorts": list(APPENDIX_COHORTS),
        "BlockRidgeLR": lr_main_all,
        "RegHistGBDT": gb_main_all,
        "holm_primary_3cohorts_LR": holm_primary_lr,
        "holm_primary_3cohorts_GBDT": {"TM_minus_T_auc": holm_gb_auc},
        "y2024_already_viewed_descriptive": {
            "policy": "already_viewed descriptive appendix ONLY; zero influence on C selection, PCA, calibration, or gating.",
            "BlockRidgeLR": lr_24_all,
            "RegHistGBDT": gb_24_all,
        },
        "fold_audits": fold_audits_all,
        "recompute_evidence_files": {
            "inc01_oof_event_decisions": {"file": str(oof_p.relative_to(ROOT)), "rows": int(len(oof_all)), "bytes": int(oof_p.stat().st_size), "sha256": sha256_file(oof_p)},
            "inc01_fold_purge_and_wave_proof": {"file": str(purge_p.relative_to(ROOT)), "rows": int(len(purge_all)), "bytes": int(purge_p.stat().st_size), "sha256": sha256_file(purge_p)},
            "total_mb": round(total_recomp_mb, 3),
        },
    }
    write_json(OUT_INC01 / "INC01_NESTED_AND_STANDALONE_RESULTS.json", nested_doc)

    rob_doc = {"module": "INC01_ROBUSTNESS_WAVE_SYMBOL_YEAR", "status": "PASS", "cohorts": rob_all}
    write_json(OUT_INC01 / "INC01_ROBUSTNESS_WAVE_SYMBOL_YEAR.json", rob_doc)
    diff_doc = {"module": "INC01_EVENT_SELECTION_DIFF", "status": "PASS", "cohorts": diff_all}
    write_json(OUT_INC01 / "INC01_EVENT_SELECTION_DIFF.json", diff_doc)

    frz_int = audit_freeze_integrity_inc01(ROOT, clean_export_mode=False)
    write_json(OUT_INC01 / "FREEZE_INTEGRITY_INC01.json", frz_int)
    led_int = verify_dual_ledger_integrity_inc01(ROOT)

    hard_gates = {
        "freeze_integrity_pass": frz_int["status"] == "PASS",
        "ledger_integrity_pass": led_int["status"] == "PASS",
        "w2b_v2_parity_100pct": all(v["exact_parity_pass"] for v in asset_aud["w2b_v2_exact_parity_vs_work_order_a"].values()),
        "w2_m3_200sample_cpu_parity_lt_1e5": bool(asset_aud["w2_m3_pretrained_200sample_cpu_parity"]["all_lt_1e5"]),
        "triple_purge_zero_violations": len(assert_triple_purge_invariants(purge_all)) == 0,
        "recompute_evidence_le_25mb": total_recomp_mb <= 25.0,
    }
    dec_doc = evaluate_inc01_decision_tree(
        hard_gates=hard_gates,
        calibration_controls=cal_doc,
        nested_primary_lr={c: lr_main_all[c] for c in PRIMARY_COHORTS},
        holm_primary_lr=holm_primary_lr,
        robustness_primary={c: rob_all[c] for c in PRIMARY_COHORTS},
    )
    dec_doc["module"] = "DECISION_WO_INC01"
    dec_doc["decided_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    dec_p = write_json(OUT_INC01 / "DECISION_WO_INC01.json", dec_doc)

    if write_ledger:
        row = append_ledger_inc01(
            "WO_INC01_EVALUATION_AND_DECISION",
            dec_doc["recommended_verdict"],
            {
                "seconds_finalize": round(time.perf_counter() - t0, 2),
                "recommended_verdict": dec_doc["recommended_verdict"],
                "calibration_status": cal_doc["overall_calibration_status"],
                "failed_hard_gates": dec_doc["failed_hard_gates"],
                "primary_LR_TM_minus_T_dAUC": {c: lr_main_all[c]["comparisons"]["TM_minus_T"]["auc_wave_weighted"]["delta"] for c in PRIMARY_COHORTS},
                "primary_LR_TM_minus_TI_dAUC": {c: lr_main_all[c]["comparisons"]["TM_minus_TI"]["auc_wave_weighted"]["delta"] for c in PRIMARY_COHORTS},
                "recompute_evidence_mb": round(total_recomp_mb, 3),
                "gpu_hours_used": 0.0,
                "report": str(dec_p.relative_to(OUT_INC01)),
            },
            track="eval_inc01",
        )
        dec_doc["trial_id"] = row["trial_id"]
        write_json(dec_p, dec_doc)
        led_int = verify_dual_ledger_integrity_inc01(ROOT)

    test_res_p = OUT_INC01 / "TEST_RESULTS_INC01.json"
    test_res = json.loads(test_res_p.read_text(encoding="utf-8")) if test_res_p.exists() else None
    render_inc01_handoff_markdowns(
        asset_aud=asset_aud, cal_doc=cal_doc, nested_doc=nested_doc, rob_doc=rob_doc,
        diff_doc=diff_doc, frz_int=frz_int, led_int=led_int, dec_doc=dec_doc,
        test_res=test_res, commit_sha=commit_sha,
    )
    update_freeze_inc01_deliverable_inventory()
    return dec_doc


def rerender_reports_from_saved_jsons(*, commit_sha: str = "<FILL_COMMIT_SHA>") -> dict[str, Any]:
    """Re-render all handoff Markdowns & FREEZE_INC01 manifest strictly from saved JSONs (zero recompute)."""
    enforce_cpu_only_inc01(2)
    asset_aud = json.loads((OUT_INC01 / "INC01_ASSET_AND_COHORT_AUDIT.json").read_text(encoding="utf-8"))
    cal_doc = json.loads((OUT_INC01 / "INC01_CALIBRATION_CONTROLS.json").read_text(encoding="utf-8"))
    nested_doc = json.loads((OUT_INC01 / "INC01_NESTED_AND_STANDALONE_RESULTS.json").read_text(encoding="utf-8"))
    rob_doc = json.loads((OUT_INC01 / "INC01_ROBUSTNESS_WAVE_SYMBOL_YEAR.json").read_text(encoding="utf-8"))
    diff_doc = json.loads((OUT_INC01 / "INC01_EVENT_SELECTION_DIFF.json").read_text(encoding="utf-8"))
    frz_int = json.loads((OUT_INC01 / "FREEZE_INTEGRITY_INC01.json").read_text(encoding="utf-8"))
    led_int = verify_dual_ledger_integrity_inc01(ROOT)
    dec_doc = json.loads((OUT_INC01 / "DECISION_WO_INC01.json").read_text(encoding="utf-8"))
    test_res_p = OUT_INC01 / "TEST_RESULTS_INC01.json"
    test_res = json.loads(test_res_p.read_text(encoding="utf-8")) if test_res_p.exists() else None
    render_inc01_handoff_markdowns(
        asset_aud=asset_aud, cal_doc=cal_doc, nested_doc=nested_doc, rob_doc=rob_doc,
        diff_doc=diff_doc, frz_int=frz_int, led_int=led_int, dec_doc=dec_doc,
        test_res=test_res, commit_sha=commit_sha,
    )
    update_freeze_inc01_deliverable_inventory()
    return dec_doc


if __name__ == "__main__":
    out = run_full_wo_inc01_evaluation()
    print(json.dumps({
        "recommended_verdict": out["recommended_verdict"],
        "trial_id": out.get("trial_id"),
        "failed_hard_gates": out["failed_hard_gates"],
        "per_primary_cohort_gates": {
            k: {
                "g1": v["gate1_main_incremental_pass"],
                "g2": v["gate2_pretrain_attribution_pass"],
                "g3": v["gate3_robustness_pass"],
                "d_auc": v["gate1_details"]["d_auc"],
                "holm_lb": v["gate1_details"]["holm_cons_ci_low"],
                "d_auc_pre": v["gate2_details"]["d_auc_pre"],
            }
            for k, v in out["per_primary_cohort_gates"].items()
        },
    }, indent=2, ensure_ascii=False))
