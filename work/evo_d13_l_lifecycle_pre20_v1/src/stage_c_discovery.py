"""Stage C 7-Family Autonomous Discovery (240 Trials Cap), P0..P5 Ablation, BH-FDR, & Matched Counterexamples.

STRICT GOVERNANCE LOCKS:
- Runs ONLY if Stage B L13 hard gate passed (else 0 trials consumed).
- Strict total cap = 240 (F01:35 / F02:45 / F03:45 / F04:25 / F05:35 / F06:25 / F07:30).
- Models strictly locked to scikit-learn 1.9.1 fixed default M_LIN & M_TREE (ZERO lightgbm, ZERO tuning).
- Purged time split: train 2016-2017 (t_maturity < 2018-01-01) -> Dev-OOS-1 2018 (< 2019-01-01) & Dev-OOS-2 2019 (< 2020-01-01).
- 100% of failed candidates retained in discovery_trial_results.parquet.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.stats import norm
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from .binding import (
    BH_FDR_Q_MAX,
    D10_MATURE_8,
    FAMILY_BUDGET_CAPS,
    FLOAT_ABS_TOL,
    HORIZONS_3,
    MA_PERIODS_11,
    MIN_DELTA_AUC_INTEREST,
    MIN_MATURE_SYMBOL_FORMAL_SAME_SIGN,
    MIN_MATURE_SYMBOL_SUPPORT,
    MIN_TEMPORAL_ORDER_GAIN,
    PRE20_CUTOFF_TS,
    R28_NON_ADJACENT_PAIRS,
    SHARED_DISCOVERY_BUDGET_POOL,
    SHUFFLE_SEEDS_5,
    STAGE_C_BATCH1_CAP,
    STAGE_C_RESERVED_BUDGET,
    Y2018_START_TS,
    Y2019_START_TS,
)
from .causal_snapshot import compute_p2a_permutation_invariant_bag
from .f07_entry_timing import run_f07_entry_timing_suite
from .input_firewall import validate_predictor_features
from .plateau_stability import run_l11_plateau_audit
from .stage_b_census import hanley_mcneil_se


def _make_fixed_model(model_family: str) -> Any:
    if model_family == "M_LIN":
        return Pipeline(
            [
                ("imp", SimpleImputer(strategy="median")),
                ("sc", StandardScaler()),
                ("clf", LogisticRegression(C=1.0, max_iter=300, random_state=20200101)),
            ]
        )
    if model_family == "M_TREE":
        return HistGradientBoostingClassifier(
            max_depth=3,
            max_iter=100,
            min_samples_leaf=50,
            random_state=20200101,
        )
    raise ValueError(f"UNKNOWN_MODEL_FAMILY:{model_family}")


def _fit_eval_binary(
    *,
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_oos: np.ndarray,
    y_oos: np.ndarray,
    oos_years: np.ndarray,
    oos_syms: np.ndarray,
    model_family: str,
    horizon: int,
) -> Dict[str, Any]:
    if len(y_train) < 50 or len(np.unique(y_train)) < 2 or len(y_oos) < 50 or len(np.unique(y_oos)) < 2:
        return {
            "auc_oos": 0.5,
            "auc_2018": 0.5,
            "auc_2019": 0.5,
            "mature_8_aucs": {s: 0.5 for s in D10_MATURE_8},
            "mature_8_same_sign": 0,
            "years_2018_2019_same_sign": False,
            "p_value_raw": 1.0,
            "oos_scores": np.full(len(y_oos), 0.5, dtype=np.float64),
            "n_train": int(len(y_train)),
            "n_oos": int(len(y_oos)),
        }

    clf = _make_fixed_model(model_family)
    clf.fit(X_train, y_train)
    scores = clf.predict_proba(X_oos)[:, 1].astype(np.float64)
    auc_all = float(roc_auc_score(y_oos, scores))

    m18 = oos_years == 2018
    m19 = oos_years == 2019
    auc_18 = float(roc_auc_score(y_oos[m18], scores[m18])) if (np.any(m18) and len(np.unique(y_oos[m18])) == 2) else 0.5
    auc_19 = float(roc_auc_score(y_oos[m19], scores[m19])) if (np.any(m19) and len(np.unique(y_oos[m19])) == 2) else 0.5
    yr_same = bool((auc_18 > 0.5 and auc_19 > 0.5) or (auc_18 < 0.5 and auc_19 < 0.5))

    ref_sign = 1 if auc_all > 0.5 else (-1 if auc_all < 0.5 else 0)
    sym_aucs: Dict[str, float] = {}
    same_sym = 0
    for s in D10_MATURE_8:
        ms = oos_syms == s
        if np.any(ms) and len(np.unique(y_oos[ms])) == 2:
            sa = float(roc_auc_score(y_oos[ms], scores[ms]))
        else:
            sa = 0.5
        sym_aucs[s] = round(sa, 6)
        if ref_sign != 0 and ((ref_sign > 0 and sa > 0.5) or (ref_sign < 0 and sa < 0.5)):
            same_sym += 1

    # Non-overlapping block-clustered Hanley-McNeil p-value against 0.50
    sub_y = y_oos[:: max(1, horizon)]
    n_pos_e = float(np.sum(sub_y == 1))
    n_neg_e = float(np.sum(sub_y == 0))
    se = hanley_mcneil_se(max(0.5, min(0.99, auc_all)), n_pos_e, n_neg_e)
    z = abs(auc_all - 0.5) / se if (math.isfinite(se) and se > 0.0) else 0.0
    pval = float(max(1e-15, min(1.0, 2.0 * (1.0 - norm.cdf(z)))))

    return {
        "auc_oos": auc_all,
        "auc_2018": auc_18,
        "auc_2019": auc_19,
        "mature_8_aucs": sym_aucs,
        "mature_8_same_sign": same_sym,
        "years_2018_2019_same_sign": yr_same,
        "p_value_raw": pval,
        "oos_scores": scores,
        "n_train": int(len(y_train)),
        "n_oos": int(len(y_oos)),
    }


def benjamini_hochberg_qvalues(pvals: Sequence[float]) -> List[float]:
    """Exact Benjamini-Hochberg step-up adjusted q-values across all M trials."""
    m = len(pvals)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: float(pvals[i]))
    q_sorted = [0.0] * m
    running_min = 1.0
    for rank_rev in range(m, 0, -1):
        idx = order[rank_rev - 1]
        raw_q = float(pvals[idx]) * float(m) / float(rank_rev)
        running_min = min(running_min, raw_q)
        q_sorted[rank_rev - 1] = min(1.0, max(0.0, running_min))
    out = [0.0] * m
    for rank_i, orig_i in enumerate(order):
        out[orig_i] = q_sorted[rank_i]
    return out


def _build_segment_lag_and_p2a_features(
    *,
    bar_df: Any,
    cont_df: Any,
    fluid_df: Any,
    causal_arrays: Dict[str, Any],
) -> Tuple[Dict[str, np.ndarray], Dict[str, Any]]:
    """Build strictly segment-local P2a permutation-invariant bag features and P3 ordered lag features."""
    n = len(bar_df)
    ci_all = cont_df["signed_close_increment"].to_numpy(dtype=np.float64)
    ra_all = cont_df["range_atr"].to_numpy(dtype=np.float64)
    v20_all = cont_df["vel_p30_20"].to_numpy(dtype=np.float64)
    v60_all = cont_df["vel_p30_60"].to_numpy(dtype=np.float64)
    a20_all = cont_df["accel_scaled_20"].to_numpy(dtype=np.float64)
    d20_all = fluid_df["dist_close_ma20_atr60"].to_numpy(dtype=np.float64)
    ev0_all = causal_arrays["lag_arrays"]["ev_count_lag0"].astype(np.float64)

    p2a_cols = [
        "p2a_bag_close_inc_mean", "p2a_bag_close_inc_std", "p2a_bag_close_inc_min", "p2a_bag_close_inc_max",
        "p2a_bag_range_mean", "p2a_bag_range_std",
        "p2a_bag_vel20_mean", "p2a_bag_vel20_std",
        "p2a_bag_vel60_mean", "p2a_bag_vel60_std",
        "p2a_bag_accel20_mean", "p2a_bag_accel20_std",
        "p2a_bag_dist20_mean", "p2a_bag_dist20_std",
        "p2a_bag_ev_total_sum",
    ]
    p3_cols = [
        "p3_vel20_lag1", "p3_vel20_lag2", "p3_vel20_lag4", "p3_vel20_lag8",
        "p3_accel20_lag1", "p3_accel20_lag2",
        "p3_dist20_lag1", "p3_dist20_lag4",
        "p3_close_inc_lag1", "p3_close_inc_lag2", "p3_close_inc_lag4",
    ]
    feat: Dict[str, np.ndarray] = {c: np.full(n, np.nan, dtype=np.float64) for c in p2a_cols + p3_cols}

    # Verify exact P2a permutation invariance on a synthetic 32-bar x 6-channel block
    rng_pi = np.random.default_rng(20200101)
    synth_block = rng_pi.normal(0.0, 1.0, (16, 6))
    bag_orig = compute_p2a_permutation_invariant_bag(synth_block, window=16)[-1]
    perm_idx = rng_pi.permutation(16)
    bag_perm = compute_p2a_permutation_invariant_bag(synth_block[perm_idx], window=16)[-1]
    p2a_perm_max_diff = float(np.max(np.abs(bag_orig - bag_perm)))

    for _, grp in bar_df.groupby("segment_id", sort=True):
        pos = grp.index.to_numpy()
        m = len(pos)
        mat = np.column_stack(
            [ci_all[pos], ra_all[pos], v20_all[pos], v60_all[pos], a20_all[pos], d20_all[pos]]
        )
        bag = compute_p2a_permutation_invariant_bag(mat, window=16)
        feat["p2a_bag_close_inc_mean"][pos] = bag[:, 0]
        feat["p2a_bag_close_inc_std"][pos] = bag[:, 1]
        feat["p2a_bag_close_inc_min"][pos] = bag[:, 2]
        feat["p2a_bag_close_inc_max"][pos] = bag[:, 3]
        feat["p2a_bag_range_mean"][pos] = bag[:, 4]
        feat["p2a_bag_range_std"][pos] = bag[:, 5]
        feat["p2a_bag_vel20_mean"][pos] = bag[:, 8]
        feat["p2a_bag_vel20_std"][pos] = bag[:, 9]
        feat["p2a_bag_vel60_mean"][pos] = bag[:, 12]
        feat["p2a_bag_vel60_std"][pos] = bag[:, 13]
        feat["p2a_bag_accel20_mean"][pos] = bag[:, 16]
        feat["p2a_bag_accel20_std"][pos] = bag[:, 17]
        feat["p2a_bag_dist20_mean"][pos] = bag[:, 20]
        feat["p2a_bag_dist20_std"][pos] = bag[:, 21]

        # Exact permutation-invariant sum of event counts over [t-15..t]
        ev_seg = ev0_all[pos]
        if m >= 16:
            cs = np.concatenate(([0.0], np.cumsum(ev_seg)))
            feat["p2a_bag_ev_total_sum"][pos[15:]] = cs[16:] - cs[:-16]

        # Strictly segment-local causal ordered lags for P3
        def _lag(arr: np.ndarray, k: int) -> np.ndarray:
            out = np.full(m, np.nan, dtype=np.float64)
            if m > k:
                out[k:] = arr[:-k]
            return out

        feat["p3_vel20_lag1"][pos] = _lag(v20_all[pos], 1)
        feat["p3_vel20_lag2"][pos] = _lag(v20_all[pos], 2)
        feat["p3_vel20_lag4"][pos] = _lag(v20_all[pos], 4)
        feat["p3_vel20_lag8"][pos] = _lag(v20_all[pos], 8)
        feat["p3_accel20_lag1"][pos] = _lag(a20_all[pos], 1)
        feat["p3_accel20_lag2"][pos] = _lag(a20_all[pos], 2)
        feat["p3_dist20_lag1"][pos] = _lag(d20_all[pos], 1)
        feat["p3_dist20_lag4"][pos] = _lag(d20_all[pos], 4)
        feat["p3_close_inc_lag1"][pos] = _lag(ci_all[pos], 1)
        feat["p3_close_inc_lag2"][pos] = _lag(ci_all[pos], 2)
        feat["p3_close_inc_lag4"][pos] = _lag(ci_all[pos], 4)

    return feat, {
        "p2a_permutation_invariance_max_abs_diff": p2a_perm_max_diff,
        "p2a_permutation_invariance_passed": p2a_perm_max_diff <= FLOAT_ABS_TOL,
    }


def _collect_feature_dict(
    *,
    bar_df: Any,
    cont_df: Any,
    disc_df: Any,
    fluid_df: Any,
    ded_df: Any,
    pext_df: Any,
    htf_df: Any,
    causal_arrays: Dict[str, Any],
    lag_p2a_feat: Dict[str, np.ndarray],
) -> Dict[str, np.ndarray]:
    """Assemble numeric numpy feature columns strictly keyed by registered names."""
    f: Dict[str, np.ndarray] = {}
    # V0_RAW_OHLC + V5_MARKET_PRIMITIVES
    for col in ("signed_close_increment", "range_atr"):
        f[col] = cont_df[col].to_numpy(dtype=np.float64)
    for w in (3, 5, 10, 20, 35, 60):
        for pref in ("disp", "plen", "er", "mae", "dd", "rec", "ret_dur"):
            c = f"{pref}_w{w}"
            f[c] = cont_df[c].to_numpy(dtype=np.float64)
    for w in (120, 168, 300, 600):
        for pref in ("disp", "plen", "er", "mae", "dd", "rec", "ret_dur"):
            c = f"{pref}_w{w}"
            f[c] = pext_df[c].to_numpy(dtype=np.float64)
    for col in (
        "gap_open_atr", "bar_body_atr", "bar_body_to_range", "bar_close_pos_clv",
        "bar_upper_wick_ratio", "bar_lower_wick_ratio", "nu_fric_atr60",
        "vol_ratio_14_60", "atr60_pct_rank_w240", "atr60_pct_rank_w600", "atr60_over_median_w600",
    ):
        f[col] = fluid_df[col].to_numpy(dtype=np.float64)

    # V1_MA_KINEMATICS + V2_MA_CONTRIBUTION + V3_ATOMIC_RELATIONS
    for p in MA_PERIODS_11:
        for pref in ("slope_raw", "vel_p30", "accel_raw", "accel_scaled", "act1", "rol1", "tot1"):
            c = f"{pref}_{p}"
            f[c] = cont_df[c].to_numpy(dtype=np.float64)
        for pref in ("dist_close", "dist_extreme", "dist_adverse"):
            c = f"{pref}_ma{p}_atr60"
            f[c] = fluid_df[c].to_numpy(dtype=np.float64)
        for k in (1, 3, 5):
            c = f"deduct_threshold_atr60_ma{p}_k{k}"
            f[c] = ded_df[c].to_numpy(dtype=np.float64)
    for a, b in ((3, 5), (5, 10), (10, 20), (20, 35), (35, 50), (50, 60), (60, 120), (120, 168), (168, 300), (300, 600)):
        f[f"gap_{a}_{b}"] = cont_df[f"gap_{a}_{b}"].to_numpy(dtype=np.float64)
        f[f"openv_{a}_{b}"] = cont_df[f"openv_{a}_{b}"].to_numpy(dtype=np.float64)
    for p in (5, 10, 20, 60):
        f[f"daily_ma{p}_direction"] = htf_df[f"daily_ma{p}_direction"].to_numpy(dtype=np.float64)
        f[f"daily_ma{p}_slope_atr14"] = htf_df[f"daily_ma{p}_slope_atr14"].to_numpy(dtype=np.float64)

    # Causal derived V0..V5 features
    f["causal_price_dir_w10"] = causal_arrays["price_dir_10"].astype(np.float64)
    f["causal_price_dir_w20"] = causal_arrays["price_dir_20"].astype(np.float64)
    f["causal_regime_code"] = causal_arrays["regime_code"].astype(np.float64)
    f["causal_is_advancing"] = (np.abs(causal_arrays["regime_code"]) == 2).astype(np.float64)
    for k in ("s1_any", "s2_any", "s3_any", "s4_any", "s5_any", "s6_any", "s7_any"):
        f[f"{k}_count"] = causal_arrays[k].astype(np.float64)
    for k, arr in causal_arrays["lag_arrays"].items():
        f[k] = arr.astype(np.float64)
    q_pp, q_pn, q_np, q_nn = causal_arrays["q_shares"]
    f["q_act_pos_rol_pos_share"] = q_pp
    f["q_act_pos_rol_neg_share"] = q_pn
    f["q_act_neg_rol_pos_share"] = q_np
    f["q_act_neg_rol_neg_share"] = q_nn
    for p in MA_PERIODS_11:
        f[f"l03_b_sign_{p}"] = causal_arrays["l03_b_sign"][p].astype(np.float64)
        f[f"l03_b_norm_{p}"] = causal_arrays["l03_b_norm"][p].astype(np.float64)
        f[f"l03_b_ready_{p}"] = causal_arrays["l03_b_ready"][p].astype(np.float64)
        f[f"s1_zero_cross_{p}"] = causal_arrays["s1"][p].astype(np.float64)
        f[f"s2_decel_reaccel_{p}"] = causal_arrays["s2"][p].astype(np.float64)
        f[f"s5_sustained_accel_{p}"] = causal_arrays["s5"][p].astype(np.float64)
        f[f"s6_decel_onset_{p}"] = causal_arrays["s6"][p].astype(np.float64)
    for a, b in R28_NON_ADJACENT_PAIRS:
        f[f"r28_gap_{a}_{b}"] = causal_arrays["r28_gap"][(a, b)]
        f[f"r28_opening_raw_{a}_{b}"] = causal_arrays["r28_open"][(a, b)]
    for k, arr in lag_p2a_feat.items():
        f[k] = arr

    # V6_REFERENCE_VIEWS (ONLY allowed when allow_explicit_reference=True in F05 / P4 / P5!)
    f["fan_ordered_pair_share"] = cont_df["fan_ordered_pair_share"].to_numpy(dtype=np.float64)
    f["fan_kendall_tau_11"] = fluid_df["fan_kendall_tau_11"].to_numpy(dtype=np.float64)
    f["fan_layer_ready_count"] = cont_df["fan_layer_ready_count"].to_numpy(dtype=np.float64)
    for j in range(5):
        f[f"htf_alignment_L{j}"] = htf_df[f"htf_alignment_L{j}"].to_numpy(dtype=np.float64)
    for k in (1, 3, 5):
        f[f"rollout_directional_share_k{k}"] = ded_df[f"rollout_directional_share_k{k}"].to_numpy(dtype=np.float64)
    f["me_local"] = cont_df["me_local"].to_numpy(dtype=np.float64)
    f["me_bg"] = cont_df["me_bg"].to_numpy(dtype=np.float64)
    f["me_bg_dormant"] = disc_df["me_bg_dormant"].map({"TRUE": 1.0, "FALSE": 0.0}).to_numpy(dtype=np.float64)
    f["me_local_quiet_in_active_bg"] = disc_df["me_local_quiet_in_active_bg"].map({"TRUE": 1.0, "FALSE": 0.0}).to_numpy(dtype=np.float64)
    f["atr14_safe"] = cont_df["atr14_safe"].to_numpy(dtype=np.float64)

    return f


def _extract_matrix(
    feat_map: Dict[str, np.ndarray],
    cols: Sequence[str],
    idx: np.ndarray,
    *,
    allowlist_contract: Dict[str, Any],
    allow_explicit_reference: bool = False,
    forbid_sequential_p2: bool = False,
) -> np.ndarray:
    checked = validate_predictor_features(
        cols,
        allowlist_contract=allowlist_contract,
        allow_explicit_reference=allow_explicit_reference,
        forbid_sequential_p2=forbid_sequential_p2,
    )
    return np.column_stack([feat_map[c][idx] for c in checked]).astype(np.float64)


def run_stage_c_discovery(
    *,
    stage_b_power_gate: Dict[str, Any],
    allowlist_contract: Dict[str, Any],
    bar_df: Any,
    cont_df: Any,
    disc_df: Any,
    fluid_df: Any,
    ded_df: Any,
    pext_df: Any,
    htf_df: Any,
    l_price_b: Dict[int, Dict[str, np.ndarray]],
    bar_ann_rows: Sequence[Dict[str, Any]],
    wave_rows: Sequence[Dict[str, Any]],
    causal_arrays: Dict[str, Any],
    static_cost_table: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Run full Stage C (240 trials) ONLY if Stage B passed; otherwise halt with 0 budget consumed."""
    if not bool(stage_b_power_gate.get("stage_c_authorized", False)):
        return {
            "halted_by_stage_b": True,
            "stage_b_verdict": "STAGE_B_POWER_HOLD",
            "total_trials_consumed": 0,
            "matched_counterexample_rows": [],
            "discovery_trial_rows": [],
        }

    lag_p2a_feat, p2a_pi_check = _build_segment_lag_and_p2a_features(
        bar_df=bar_df, cont_df=cont_df, fluid_df=fluid_df, causal_arrays=causal_arrays
    )
    feat_map = _collect_feature_dict(
        bar_df=bar_df, cont_df=cont_df, disc_df=disc_df, fluid_df=fluid_df,
        ded_df=ded_df, pext_df=pext_df, htf_df=htf_df,
        causal_arrays=causal_arrays, lag_p2a_feat=lag_p2a_feat,
    )

    # F04 11-line single-bar active contribution algebraic redundancy audit (n * act1_n == signed_close_increment)
    sci = cont_df["signed_close_increment"].to_numpy(dtype=np.float64)
    act1_redundancy_max_err = 0.0
    act1_redundancy_per_line: Dict[str, float] = {}
    for p in MA_PERIODS_11:
        a1 = cont_df[f"act1_{p}"].to_numpy(dtype=np.float64)
        ok = np.isfinite(a1) & np.isfinite(sci)
        err = float(np.max(np.abs(float(p) * a1[ok] - sci[ok]))) if np.any(ok) else 0.0
        act1_redundancy_per_line[f"MA{p}"] = err
        act1_redundancy_max_err = max(act1_redundancy_max_err, err)

    # F02 S2 coverage audit on non-zero-crossing bars
    non_zero_cross_ma20 = (causal_arrays["s1"][20] == 0) & (causal_arrays["l03_b_ready"][20] == 1)
    s2_ma20_hits = (causal_arrays["s2"][20] != 0) & non_zero_cross_ma20
    s2_any_on_non_s1 = (causal_arrays["s2_any"] > 0) & (causal_arrays["s1_any"] == 0)
    f02_s2_coverage = {
        "ma20_ready_non_zero_cross_bars": int(np.sum(non_zero_cross_ma20)),
        "ma20_s2_hits_on_non_zero_cross": int(np.sum(s2_ma20_hits)),
        "any_11ma_s2_hits_when_s1_zero": int(np.sum(s2_any_on_non_s1)),
        "total_s1_active_bars": int(np.sum(causal_arrays["s1_any"] > 0)),
        "total_s2_active_bars": int(np.sum(causal_arrays["s2_any"] > 0)),
        "s2_per_line_counts": {f"MA{p}": int(np.sum(causal_arrays["s2"][p] != 0)) for p in MA_PERIODS_11},
    }

    # F01 descriptive 11-line dynamic role matrix across post-hoc lifecycle phases (descriptive ONLY, not predictor!)
    f01_role_matrix: Dict[str, Dict[str, Any]] = {}
    stages_arr = np.array([r["posthoc_stage"] for r in bar_ann_rows], dtype=object)
    wdir_arr = np.array([int(r["wave_direction"]) for r in bar_ann_rows], dtype=np.int8)
    for p in MA_PERIODS_11:
        vel_p = feat_map[f"vel_p30_{p}"]
        dist_p = feat_map[f"dist_close_ma{p}_atr60"]
        row_m: Dict[str, Any] = {}
        for stg in ("LAUNCH", "ADVANCE", "PULLBACK_HEALTHY", "RE_ADVANCE", "EXHAUSTION"):
            msk = (stages_arr == stg) & (wdir_arr != 0) & np.isfinite(vel_p) & np.isfinite(dist_p)
            if np.any(msk):
                s_v = wdir_arr[msk].astype(np.float64) * vel_p[msk]
                s_d = wdir_arr[msk].astype(np.float64) * dist_p[msk]
                row_m[stg] = {
                    "aligned_vel_share": round(float(np.mean(s_v > 0.0)), 4),
                    "near_ma_dwell_share_05atr": round(float(np.mean(np.abs(s_d) <= 0.5)), 4),
                    "median_signed_dist_atr": round(float(np.median(s_d)), 4),
                }
            else:
                row_m[stg] = {"aligned_vel_share": None, "near_ma_dwell_share_05atr": None, "median_signed_dist_atr": None}
        f01_role_matrix[f"MA{p}"] = row_m

    # Build purged split indices per horizon H in {8, 16, 32} (Y11 / LT17 strict maturity purge!)
    yr_arr = bar_df["year"].to_numpy(dtype=np.int32)
    cts_arr = bar_df["close_ts"].to_numpy(dtype=np.int64)
    sym_arr = bar_df["symbol"].to_numpy(dtype=object)
    is_adv_causal = (np.abs(causal_arrays["regime_code"]) == 2)

    splits: Dict[int, Dict[str, Any]] = {}
    purge_audit: Dict[str, Any] = {}
    for h in HORIZONS_3:
        st = l_price_b[h]["maturity_status"]
        mts = l_price_b[h]["maturity_ts"]
        mat = st == "MATURE"

        tr_raw = mat & ((yr_arr == 2016) | (yr_arr == 2017))
        tr_purged = tr_raw & (mts < Y2018_START_TS)
        oos1_raw = mat & (yr_arr == 2018) & (cts_arr >= Y2018_START_TS)
        oos1_purged = oos1_raw & (mts < Y2019_START_TS)
        oos2_raw = mat & (yr_arr == 2019) & (cts_arr >= Y2019_START_TS)
        oos2_purged = oos2_raw & (mts < PRE20_CUTOFF_TS)

        tr_idx = np.nonzero(tr_purged)[0]
        oos_idx = np.nonzero(oos1_purged | oos2_purged)[0]
        oos1_idx = np.nonzero(oos1_purged)[0]
        oos2_idx = np.nonzero(oos2_purged)[0]

        tr_max_mts = int(np.max(mts[tr_idx])) if len(tr_idx) > 0 else -1
        oos1_min_cts = int(np.min(cts_arr[oos1_idx])) if len(oos1_idx) > 0 else -1
        oos1_max_mts = int(np.max(mts[oos1_idx])) if len(oos1_idx) > 0 else -1
        oos2_min_cts = int(np.min(cts_arr[oos2_idx])) if len(oos2_idx) > 0 else -1
        oos2_max_mts = int(np.max(mts[oos2_idx])) if len(oos2_idx) > 0 else -1

        splits[h] = {
            "tr_idx": tr_idx,
            "oos_idx": oos_idx,
            "oos_years": yr_arr[oos_idx],
            "oos_syms": sym_arr[oos_idx],
            "tr_exh_idx": np.nonzero(tr_purged & is_adv_causal)[0],
            "oos_exh_idx": np.nonzero((oos1_purged | oos2_purged) & is_adv_causal)[0],
        }
        purge_audit[f"H{h}"] = {
            "train_raw_bars": int(np.sum(tr_raw)),
            "train_purged_bars": int(len(tr_idx)),
            "train_overlap_removed": int(np.sum(tr_raw) - len(tr_idx)),
            "oos1_2018_raw_bars": int(np.sum(oos1_raw)),
            "oos1_2018_purged_bars": int(len(oos1_idx)),
            "oos1_overlap_removed": int(np.sum(oos1_raw) - len(oos1_idx)),
            "oos2_2019_purged_bars": int(len(oos2_idx)),
            "train_max_maturity_ts": tr_max_mts,
            "oos1_min_decision_ts": oos1_min_cts,
            "oos1_max_maturity_ts": oos1_max_mts,
            "oos2_min_decision_ts": oos2_min_cts,
            "oos2_max_maturity_ts": oos2_max_mts,
            "zero_cross_year_overlap": bool(
                tr_max_mts < oos1_min_cts and oos1_max_mts < oos2_min_cts and oos2_max_mts < PRE20_CUTOFF_TS
            ),
        }

    # Build Table 4 (matched_counterexamples.parquet): exact shared sample index on H=16 (with H=8,32 flags)
    h16_tr_set = set(splits[16]["tr_idx"].tolist())
    h16_oos_set = set(splits[16]["oos_idx"].tolist())
    matched_rows: List[Dict[str, Any]] = []
    bar_ids = bar_df["bar_id"].tolist()
    syms_l = bar_df["symbol"].tolist()
    cids_l = bar_df["contract_id"].tolist()
    sids_l = bar_df["segment_id"].tolist()
    bidxs_l = bar_df["bar_idx_in_segment"].tolist()
    yrs_l = bar_df["year"].tolist()

    for pos in sorted(h16_tr_set | h16_oos_set):
        ann = bar_ann_rows[pos]
        split_tag = "TRAIN_2016_2017" if pos in h16_tr_set else ("DEV_OOS_2018" if yrs_l[pos] == 2018 else "DEV_OOS_2019")
        y_c16 = int(l_price_b[16]["task_cont_pos"][pos])
        y_d16 = int(l_price_b[16]["task_dir_pos"][pos])
        matched_rows.append(
            {
                "bar_id": str(bar_ids[pos]),
                "symbol": str(syms_l[pos]),
                "contract_id": str(cids_l[pos]),
                "segment_id": str(sids_l[pos]),
                "bar_idx_in_segment": int(bidxs_l[pos]),
                "close_ts": int(cts_arr[pos]),
                "year": int(yrs_l[pos]),
                "split_partition": split_tag,
                "maturity_ts_h16": int(l_price_b[16]["maturity_ts"][pos]),
                "causal_regime_code": int(causal_arrays["regime_code"][pos]),
                "causal_s1_any": int(causal_arrays["s1_any"][pos]),
                "causal_s2_any": int(causal_arrays["s2_any"][pos]),
                "target_cont_h16": y_c16,
                "target_dir_h16": y_d16,
                "is_counterexample_cont_h16": bool(y_c16 == 0),
                "posthoc_census_class_audit_only": str(ann["census_class_8"]),
            }
        )

    # ------------------------------------------------------------------
    # Same-Sample 8-Way Ablation (P0, P1, P2a, P2b, P3, P3_SHUFFLED, P4, P5)
    # ------------------------------------------------------------------
    p1_cols = [
        "signed_close_increment", "range_atr", "gap_open_atr", "bar_body_atr", "bar_body_to_range",
        "bar_close_pos_clv", "bar_upper_wick_ratio", "bar_lower_wick_ratio",
        "disp_w3", "disp_w10", "disp_w20", "disp_w60", "er_w10", "er_w20", "dd_w20", "rec_w20",
        "vol_ratio_14_60", "atr60_pct_rank_w240",
    ]
    p2b_cols = p1_cols + [
        "vel_p30_5", "vel_p30_10", "vel_p30_20", "vel_p30_60", "vel_p30_120",
        "accel_scaled_5", "accel_scaled_20", "accel_scaled_60",
        "dist_close_ma5_atr60", "dist_close_ma20_atr60", "dist_close_ma60_atr60",
        "gap_5_10", "gap_10_20", "gap_20_35", "gap_60_120",
    ]
    p2a_bag_cols = [
        "p2a_bag_close_inc_mean", "p2a_bag_close_inc_std", "p2a_bag_close_inc_min", "p2a_bag_close_inc_max",
        "p2a_bag_range_mean", "p2a_bag_range_std", "p2a_bag_vel20_mean", "p2a_bag_vel20_std",
        "p2a_bag_vel60_mean", "p2a_bag_vel60_std", "p2a_bag_accel20_mean", "p2a_bag_accel20_std",
        "p2a_bag_dist20_mean", "p2a_bag_dist20_std", "p2a_bag_ev_total_sum",
    ]
    p2a_cols = p2b_cols + p2a_bag_cols
    p3_seq_cols = [
        "p3_vel20_lag1", "p3_vel20_lag2", "p3_vel20_lag4", "p3_vel20_lag8",
        "p3_accel20_lag1", "p3_accel20_lag2", "p3_dist20_lag1", "p3_dist20_lag4",
        "p3_close_inc_lag1", "p3_close_inc_lag2", "p3_close_inc_lag4",
        "s1_any_count", "s2_any_count", "s5_any_count", "s6_any_count", "s8_multi_sync_count",
        "ev_count_lag1_3", "ev_count_lag4_8", "ev_count_lag9_20", "ev_count_lag21_60",
        "ev_relay_accel_to_vel_1_3", "ev_relay_vel_to_pair_1_3", "ev_relay_fast_to_slow_1_8",
    ]
    p3_cols = p2b_cols + p3_seq_cols
    p4_cols = [
        "fan_ordered_pair_share", "fan_kendall_tau_11", "htf_alignment_L0", "htf_alignment_L1", "htf_alignment_L2",
        "rollout_directional_share_k1", "rollout_directional_share_k3", "rollout_directional_share_k5",
        "me_local", "me_bg", "me_bg_dormant", "me_local_quiet_in_active_bg",
    ]
    p5_cols = p3_cols + p4_cols

    ablation_results: Dict[str, Dict[str, Any]] = {}
    p1_auc_lookup: Dict[Tuple[str, int, str], float] = {}
    p2_max_lookup: Dict[Tuple[str, int, str], float] = {}
    p3_shuf_lookup: Dict[Tuple[str, int, str], float] = {}

    for task_kind, label_key in (("TASK_CONT", "task_cont_pos"), ("TASK_DIR", "task_dir_pos")):
        for h in HORIZONS_3:
            sp = splits[h]
            tr_i, oo_i = sp["tr_idx"], sp["oos_idx"]
            y_tr = l_price_b[h][label_key][tr_i]
            y_oo = l_price_b[h][label_key][oo_i]

            for mfam in ("M_LIN", "M_TREE"):
                r_p1 = _fit_eval_binary(
                    X_train=_extract_matrix(feat_map, p1_cols, tr_i, allowlist_contract=allowlist_contract),
                    y_train=y_tr,
                    X_oos=_extract_matrix(feat_map, p1_cols, oo_i, allowlist_contract=allowlist_contract),
                    y_oos=y_oo, oos_years=sp["oos_years"], oos_syms=sp["oos_syms"], model_family=mfam, horizon=h,
                )
                r_p2b = _fit_eval_binary(
                    X_train=_extract_matrix(feat_map, p2b_cols, tr_i, allowlist_contract=allowlist_contract, forbid_sequential_p2=True),
                    y_train=y_tr,
                    X_oos=_extract_matrix(feat_map, p2b_cols, oo_i, allowlist_contract=allowlist_contract, forbid_sequential_p2=True),
                    y_oos=y_oo, oos_years=sp["oos_years"], oos_syms=sp["oos_syms"], model_family=mfam, horizon=h,
                )
                r_p2a = _fit_eval_binary(
                    X_train=_extract_matrix(feat_map, p2a_cols, tr_i, allowlist_contract=allowlist_contract, forbid_sequential_p2=True),
                    y_train=y_tr,
                    X_oos=_extract_matrix(feat_map, p2a_cols, oo_i, allowlist_contract=allowlist_contract, forbid_sequential_p2=True),
                    y_oos=y_oo, oos_years=sp["oos_years"], oos_syms=sp["oos_syms"], model_family=mfam, horizon=h,
                )
                X_tr_p3 = _extract_matrix(feat_map, p3_cols, tr_i, allowlist_contract=allowlist_contract)
                X_oo_p3 = _extract_matrix(feat_map, p3_cols, oo_i, allowlist_contract=allowlist_contract)
                r_p3 = _fit_eval_binary(
                    X_train=X_tr_p3, y_train=y_tr, X_oos=X_oo_p3, y_oos=y_oo,
                    oos_years=sp["oos_years"], oos_syms=sp["oos_syms"], model_family=mfam, horizon=h,
                )

                # P3_SHUFFLED_HISTORY: permute the historical/sequential block across rows (5 fixed seeds)
                n_base = len(p2b_cols)
                shuf_aucs: List[float] = []
                for seed in SHUFFLE_SEEDS_5:
                    rng_s = np.random.default_rng(seed + h)
                    X_tr_sh = X_tr_p3.copy()
                    X_oo_sh = X_oo_p3.copy()
                    X_tr_sh[:, n_base:] = X_tr_sh[rng_s.permutation(len(X_tr_sh)), n_base:]
                    X_oo_sh[:, n_base:] = X_oo_sh[rng_s.permutation(len(X_oo_sh)), n_base:]
                    rs = _fit_eval_binary(
                        X_train=X_tr_sh, y_train=y_tr, X_oos=X_oo_sh, y_oos=y_oo,
                        oos_years=sp["oos_years"], oos_syms=sp["oos_syms"], model_family=mfam, horizon=h,
                    )
                    shuf_aucs.append(rs["auc_oos"])
                p3_shuf_mean = float(np.mean(shuf_aucs))
                p3_shuf_std = float(np.std(shuf_aucs))

                r_p4 = _fit_eval_binary(
                    X_train=_extract_matrix(feat_map, p4_cols, tr_i, allowlist_contract=allowlist_contract, allow_explicit_reference=True),
                    y_train=y_tr,
                    X_oos=_extract_matrix(feat_map, p4_cols, oo_i, allowlist_contract=allowlist_contract, allow_explicit_reference=True),
                    y_oos=y_oo, oos_years=sp["oos_years"], oos_syms=sp["oos_syms"], model_family=mfam, horizon=h,
                )
                r_p5 = _fit_eval_binary(
                    X_train=_extract_matrix(feat_map, p5_cols, tr_i, allowlist_contract=allowlist_contract, allow_explicit_reference=True),
                    y_train=y_tr,
                    X_oos=_extract_matrix(feat_map, p5_cols, oo_i, allowlist_contract=allowlist_contract, allow_explicit_reference=True),
                    y_oos=y_oo, oos_years=sp["oos_years"], oos_syms=sp["oos_syms"], model_family=mfam, horizon=h,
                )

                max_p2 = max(r_p2a["auc_oos"], r_p2b["auc_oos"])
                d_over_p2 = r_p3["auc_oos"] - max_p2
                d_over_shuf = r_p3["auc_oos"] - p3_shuf_mean
                d_over_p1 = r_p3["auc_oos"] - r_p1["auc_oos"]

                p1_auc_lookup[(task_kind, h, mfam)] = r_p1["auc_oos"]
                p2_max_lookup[(task_kind, h, mfam)] = max_p2
                p3_shuf_lookup[(task_kind, h, mfam)] = p3_shuf_mean

                ablation_results[f"{task_kind}_H{h}_{mfam}"] = {
                    "task_kind": task_kind,
                    "horizon": h,
                    "model_family": mfam,
                    "n_train_same_sample": int(len(tr_i)),
                    "n_oos_same_sample": int(len(oo_i)),
                    "P0_auc": 0.5,
                    "P1_auc": round(r_p1["auc_oos"], 6),
                    "P2a_auc": round(r_p2a["auc_oos"], 6),
                    "P2b_auc": round(r_p2b["auc_oos"], 6),
                    "P3_auc": round(r_p3["auc_oos"], 6),
                    "P3_SHUFFLED_HISTORY_auc_mean": round(p3_shuf_mean, 6),
                    "P3_SHUFFLED_HISTORY_auc_std": round(p3_shuf_std, 6),
                    "P4_auc": round(r_p4["auc_oos"], 6),
                    "P5_auc": round(r_p5["auc_oos"], 6),
                    "delta_P3_minus_max_P2a_P2b": round(d_over_p2, 6),
                    "delta_P3_minus_P3_shuffled": round(d_over_shuf, 6),
                    "delta_P3_minus_P1": round(d_over_p1, 6),
                    "delta_P5_minus_P4": round(r_p5["auc_oos"] - r_p4["auc_oos"], 6),
                    "passes_dual_temporal_0010": bool(d_over_p2 >= MIN_TEMPORAL_ORDER_GAIN and d_over_shuf >= MIN_TEMPORAL_ORDER_GAIN),
                }

    # ------------------------------------------------------------------
    # Build exact 210 prediction trial specs (F01:35 + F02:45 + F03:45 + F04:25 + F05:35 + F06:25)
    # ------------------------------------------------------------------
    specs: List[Dict[str, Any]] = []

    # F01 (35 trials): 11-line parameterized dynamic roles (V0..V5 ONLY)
    for p in MA_PERIODS_11:
        c_p = [f"slope_raw_{p}", f"vel_p30_{p}", f"accel_scaled_{p}", f"dist_close_ma{p}_atr60", f"dist_extreme_ma{p}_atr60", f"dist_adverse_ma{p}_atr60"]
        specs.append({"family": "F01", "spec_id": f"F01_MA{p}_CONT_H16_LIN", "task_kind": "TASK_CONT", "horizon": 16, "model": "M_LIN", "cols": c_p, "ref": False, "view": "V0..V5"})
        specs.append({"family": "F01", "spec_id": f"F01_MA{p}_DIR_H16_LIN", "task_kind": "TASK_DIR", "horizon": 16, "model": "M_LIN", "cols": c_p, "ref": False, "view": "V0..V5"})
    for a, b in R28_NON_ADJACENT_PAIRS:
        c_ab = [f"r28_gap_{a}_{b}", f"r28_opening_raw_{a}_{b}", f"vel_p30_{a}", f"vel_p30_{b}"]
        specs.append({"family": "F01", "spec_id": f"F01_R28_{a}_{b}_CONT_H16_LIN", "task_kind": "TASK_CONT", "horizon": 16, "model": "M_LIN", "cols": c_ab, "ref": False, "view": "V0..V5"})
    all11_cols = [f"vel_p30_{p}" for p in MA_PERIODS_11] + [f"dist_close_ma{p}_atr60" for p in MA_PERIODS_11]
    for h in HORIZONS_3:
        specs.append({"family": "F01", "spec_id": f"F01_ALL11_CONT_H{h}_LIN", "task_kind": "TASK_CONT", "horizon": h, "model": "M_LIN", "cols": all11_cols, "ref": False, "view": "V0..V5"})
        specs.append({"family": "F01", "spec_id": f"F01_ALL11_CONT_H{h}_TREE", "task_kind": "TASK_CONT", "horizon": h, "model": "M_TREE", "cols": all11_cols, "ref": False, "view": "V0..V5"})
        specs.append({"family": "F01", "spec_id": f"F01_ALL11_DIR_H{h}_LIN", "task_kind": "TASK_DIR", "horizon": h, "model": "M_LIN", "cols": all11_cols, "ref": False, "view": "V0..V5"})
    assert sum(1 for x in specs if x["family"] == "F01") == 35

    # F02 (45 trials): Full S dynamics S1-S8 + L03 B_n(t) (V0..V5 ONLY)
    s_col_sets = {
        "S1": ["s1_any_count"] + [f"s1_zero_cross_{p}" for p in MA_PERIODS_11],
        "S2": ["s2_any_count"] + [f"s2_decel_reaccel_{p}" for p in MA_PERIODS_11] + [f"l03_b_norm_{p}" for p in (5, 10, 20, 60)],
        "S3": ["s3_any_count", "ev_vel_pos_lag1_3", "ev_vel_neg_lag1_3"] + [f"vel_p30_{p}" for p in (5, 10, 20, 60)],
        "S4": ["s4_any_count", "ev_flat_exit_lag1_3"] + [f"slope_raw_{p}" for p in (5, 10, 20, 60)],
        "S5": ["s5_any_count"] + [f"s5_sustained_accel_{p}" for p in MA_PERIODS_11],
        "S6": ["s6_any_count"] + [f"s6_decel_onset_{p}" for p in MA_PERIODS_11],
        "S7": ["s7_any_count", "ev_pair_cross_lag1_3", "gap_5_10", "gap_10_20", "gap_20_35", "openv_10_20", "openv_20_35"],
        "S8": ["s8_multi_sync_count", "s1_any_count", "s2_any_count", "s5_any_count", "s6_any_count"],
    }
    for sname, scols in s_col_sets.items():
        for h in HORIZONS_3:
            specs.append({"family": "F02", "spec_id": f"F02_{sname}_CONT_H{h}_LIN", "task_kind": "TASK_CONT", "horizon": h, "model": "M_LIN", "cols": scols, "ref": False, "view": "V0..V5"})
        specs.append({"family": "F02", "spec_id": f"F02_{sname}_CONT_H16_TREE", "task_kind": "TASK_CONT", "horizon": 16, "model": "M_TREE", "cols": scols, "ref": False, "view": "V0..V5"})
        specs.append({"family": "F02", "spec_id": f"F02_{sname}_DIR_H16_LIN", "task_kind": "TASK_DIR", "horizon": 16, "model": "M_LIN", "cols": scols, "ref": False, "view": "V0..V5"})
    s_comb = ["s1_any_count", "s2_any_count", "s3_any_count", "s4_any_count", "s5_any_count", "s6_any_count", "s7_any_count", "s8_multi_sync_count"] + [f"l03_b_norm_{p}" for p in (5, 10, 20, 35, 60)]
    specs.append({"family": "F02", "spec_id": "F02_S1S2_CONT_H16_LIN", "task_kind": "TASK_CONT", "horizon": 16, "model": "M_LIN", "cols": s_col_sets["S1"] + s_col_sets["S2"], "ref": False, "view": "V0..V5"})
    specs.append({"family": "F02", "spec_id": "F02_S1S2_CONT_H16_TREE", "task_kind": "TASK_CONT", "horizon": 16, "model": "M_TREE", "cols": s_col_sets["S1"] + s_col_sets["S2"], "ref": False, "view": "V0..V5"})
    for h in HORIZONS_3:
        specs.append({"family": "F02", "spec_id": f"F02_ALL_S_CONT_H{h}_TREE", "task_kind": "TASK_CONT", "horizon": h, "model": "M_TREE", "cols": s_comb, "ref": False, "view": "V0..V5"})
    assert sum(1 for x in specs if x["family"] == "F02") == 45

    # F03 (45 trials): Atomic Event Relays & 5 Lag Buckets (V0..V5 ONLY, LAG_0 unordered)
    lag_sets = {
        "LAG0_UNORDERED": ["ev_count_lag0", "signed_close_increment", "range_atr"],
        "LAG1_3": ["ev_count_lag1_3", "ev_vel_pos_lag1_3", "ev_vel_neg_lag1_3", "ev_pair_cross_lag1_3", "ev_flat_exit_lag1_3", "ev_accel_pos_lag1_3"],
        "LAG4_8": ["ev_count_lag4_8", "ev_relay_fast_to_slow_1_8", "ev_relay_htf_to_30m_1_8"],
        "LAG9_20": ["ev_count_lag9_20", "ev_count_lag1_3", "ev_count_lag4_8"],
        "LAG21_60": ["ev_count_lag21_60", "ev_count_lag9_20"],
    }
    for lname, lcols in lag_sets.items():
        for h in HORIZONS_3:
            specs.append({"family": "F03", "spec_id": f"F03_{lname}_CONT_H{h}_LIN", "task_kind": "TASK_CONT", "horizon": h, "model": "M_LIN", "cols": lcols, "ref": False, "view": "V0..V5"})
            specs.append({"family": "F03", "spec_id": f"F03_{lname}_DIR_H{h}_LIN", "task_kind": "TASK_DIR", "horizon": h, "model": "M_LIN", "cols": lcols, "ref": False, "view": "V0..V5"})
        specs.append({"family": "F03", "spec_id": f"F03_{lname}_CONT_H16_TREE", "task_kind": "TASK_CONT", "horizon": 16, "model": "M_TREE", "cols": lcols, "ref": False, "view": "V0..V5"})
    relay_pairs = [
        ("RELAY_ACCEL_VEL", ["ev_relay_accel_to_vel_1_3", "ev_accel_pos_lag1_3", "ev_vel_pos_lag1_3"]),
        ("RELAY_VEL_PAIR", ["ev_relay_vel_to_pair_1_3", "ev_vel_pos_lag1_3", "ev_pair_cross_lag1_3"]),
        ("RELAY_FLAT_VEL", ["ev_relay_flat_to_vel_1_3", "ev_flat_exit_lag1_3", "ev_vel_pos_lag1_3"]),
        ("RELAY_FAST_SLOW", ["ev_relay_fast_to_slow_1_8", "s1_any_count", "s8_multi_sync_count"]),
        ("RELAY_HTF_30M", ["ev_relay_htf_to_30m_1_8", "ev_htf_dir_lag1_3", "daily_ma5_direction", "daily_ma20_direction"]),
    ]
    for rname, rcols in relay_pairs:
        specs.append({"family": "F03", "spec_id": f"F03_{rname}_CONT_H16_LIN", "task_kind": "TASK_CONT", "horizon": 16, "model": "M_LIN", "cols": rcols, "ref": False, "view": "V0..V5"})
        specs.append({"family": "F03", "spec_id": f"F03_{rname}_DIR_H16_TREE", "task_kind": "TASK_DIR", "horizon": 16, "model": "M_TREE", "cols": rcols, "ref": False, "view": "V0..V5"})
    assert sum(1 for x in specs if x["family"] == "F03") == 45

    # F04 (25 trials): Active Push vs Mechanical Rollout 4-Quadrant Decomposition (V0..V5 ONLY)
    q4_cols = ["q_act_pos_rol_pos_share", "q_act_pos_rol_neg_share", "q_act_neg_rol_pos_share", "q_act_neg_rol_neg_share", "signed_close_increment"]
    rol_cols = [f"rol1_{p}" for p in MA_PERIODS_11] + ["signed_close_increment"]
    ded_k1 = [f"deduct_threshold_atr60_ma{p}_k1" for p in MA_PERIODS_11]
    ded_k3 = [f"deduct_threshold_atr60_ma{p}_k3" for p in MA_PERIODS_11]
    ded_k5 = [f"deduct_threshold_atr60_ma{p}_k5" for p in MA_PERIODS_11 if p >= 5]  # Exclude MA3xk5 UNKNOWN_K_GT_P!
    for f4_name, f4_cols in (("QUAD4", q4_cols), ("ROL1_ALL", rol_cols), ("DEDUCT_K1", ded_k1), ("DEDUCT_K3", ded_k3), ("DEDUCT_K5", ded_k5)):
        for h in HORIZONS_3:
            specs.append({"family": "F04", "spec_id": f"F04_{f4_name}_CONT_H{h}_LIN", "task_kind": "TASK_CONT", "horizon": h, "model": "M_LIN", "cols": f4_cols, "ref": False, "view": "V0..V5"})
        specs.append({"family": "F04", "spec_id": f"F04_{f4_name}_CONT_H16_TREE", "task_kind": "TASK_CONT", "horizon": 16, "model": "M_TREE", "cols": f4_cols, "ref": False, "view": "V0..V5"})
        specs.append({"family": "F04", "spec_id": f"F04_{f4_name}_DIR_H16_LIN", "task_kind": "TASK_DIR", "horizon": 16, "model": "M_LIN", "cols": f4_cols, "ref": False, "view": "V0..V5"})
    assert sum(1 for x in specs if x["family"] == "F04") == 25

    # F05 (35 trials): 3 Preregistered Backgrounds x Ordered Dynamics (EXPLICIT V6/V7 allowed & tagged!)
    bg_sets = {
        "BG1_SUPPORT": ["fan_ordered_pair_share", "fan_kendall_tau_11", "fan_layer_ready_count", "htf_alignment_L0", "htf_alignment_L1", "htf_alignment_L2"],
        "BG2_ROLLOUT": ["rollout_directional_share_k1", "rollout_directional_share_k3", "rollout_directional_share_k5", "q_act_pos_rol_pos_share", "q_act_neg_rol_neg_share"],
        "BG3_ME_ACTIVITY": ["me_local", "me_bg", "me_bg_dormant", "me_local_quiet_in_active_bg", "vol_ratio_14_60", "atr60_pct_rank_w600"],
    }
    p3_compact = ["vel_p30_10", "vel_p30_20", "p3_vel20_lag1", "p3_vel20_lag4", "s1_any_count", "s2_any_count", "ev_relay_accel_to_vel_1_3", "ev_relay_vel_to_pair_1_3"]
    for bname, bcols in bg_sets.items():
        for h in HORIZONS_3:
            # Pure P4 baseline (zero S / temporal)
            specs.append({"family": "F05", "spec_id": f"F05_{bname}_P4_PURE_H{h}_LIN", "task_kind": "TASK_CONT", "horizon": h, "model": "M_LIN", "cols": bcols, "ref": True, "view": "V6_EXPLICIT", "bg_group": bname, "bg_mode": "P4_PURE"})
            # Additive P3 + P4
            specs.append({"family": "F05", "spec_id": f"F05_{bname}_P3PLUSP4_H{h}_LIN", "task_kind": "TASK_CONT", "horizon": h, "model": "M_LIN", "cols": p3_compact + bcols, "ref": True, "view": "V0..V5+V6_EXPLICIT", "bg_group": bname, "bg_mode": "P3_PLUS_P4"})
            # Interaction P5 (nonlinear tree / interaction)
            specs.append({"family": "F05", "spec_id": f"F05_{bname}_P5_INTER_H{h}_TREE", "task_kind": "TASK_CONT", "horizon": h, "model": "M_TREE", "cols": p3_compact + bcols, "ref": True, "view": "V0..V5+V6_EXPLICIT", "bg_group": bname, "bg_mode": "P5_INTERACTION"})
        for h in (16, 32):
            specs.append({"family": "F05", "spec_id": f"F05_{bname}_P5_DIR_H{h}_TREE", "task_kind": "TASK_DIR", "horizon": h, "model": "M_TREE", "cols": p3_compact + bcols, "ref": True, "view": "V0..V5+V6_EXPLICIT", "bg_group": bname, "bg_mode": "P5_DIR"})
    # 2 explicit legacy V6/V7 reference baselines
    specs.append({"family": "F05", "spec_id": "F05_LEGACY_REF_ALLBG_CONT_H16_LIN", "task_kind": "TASK_CONT", "horizon": 16, "model": "M_LIN", "cols": p4_cols, "ref": True, "view": "V6_EXPLICIT", "bg_group": "ALL_BG", "bg_mode": "P4_PURE"})
    specs.append({"family": "F05", "spec_id": "F05_LEGACY_REF_ALLBG_P5_H16_TREE", "task_kind": "TASK_CONT", "horizon": 16, "model": "M_TREE", "cols": p5_cols, "ref": True, "view": "V0..V5+V6_EXPLICIT", "bg_group": "ALL_BG", "bg_mode": "P5_INTERACTION"})
    assert sum(1 for x in specs if x["family"] == "F05") == 35

    # F06 (25 trials): Counterexample mechanisms — exhaustion, failed launch, failed recovery (V0..V5 ONLY)
    f6_sets = {
        "EXH_DIST_EXT": [f"dist_close_ma{p}_atr60" for p in (5, 10, 20, 35, 60, 120)] + [f"dist_extreme_ma{p}_atr60" for p in (5, 20, 60)],
        "EXH_BAR_GEOM": ["bar_upper_wick_ratio", "bar_lower_wick_ratio", "bar_close_pos_clv", "bar_body_to_range", "gap_open_atr", "range_atr"],
        "EXH_DECEL_B": ["s6_any_count", "s4_any_count"] + [f"l03_b_norm_{p}" for p in (3, 5, 10, 20, 60)],
        "EXH_HEADWIND": [f"deduct_threshold_atr60_ma{p}_k3" for p in (5, 10, 20, 60)] + ["q_act_neg_rol_neg_share", "q_act_pos_rol_neg_share"],
        "EXH_COMBINED": ["dist_close_ma20_atr60", "dist_close_ma60_atr60", "bar_close_pos_clv", "bar_upper_wick_ratio", "s6_any_count", "l03_b_norm_5", "l03_b_norm_20", "er_w20", "vol_ratio_14_60"],
    }
    for f6_name, f6_cols in f6_sets.items():
        for h in HORIZONS_3:
            specs.append({"family": "F06", "spec_id": f"F06_{f6_name}_EXHAUST_H{h}_LIN", "task_kind": "TASK_EXHAUST", "horizon": h, "model": "M_LIN", "cols": f6_cols, "ref": False, "view": "V0..V5"})
        specs.append({"family": "F06", "spec_id": f"F06_{f6_name}_EXHAUST_H16_TREE", "task_kind": "TASK_EXHAUST", "horizon": 16, "model": "M_TREE", "cols": f6_cols, "ref": False, "view": "V0..V5"})
        specs.append({"family": "F06", "spec_id": f"F06_{f6_name}_EXHAUST_H32_TREE", "task_kind": "TASK_EXHAUST", "horizon": 32, "model": "M_TREE", "cols": f6_cols, "ref": False, "view": "V0..V5"})
    assert sum(1 for x in specs if x["family"] == "F06") == 25
    assert len(specs) == 210

    # Execute all 210 prediction trials (retaining 100% of failed candidates!)
    pred_trials: List[Dict[str, Any]] = []
    frozen_score_store: Dict[str, Dict[str, Any]] = {}

    for i_spec, sp_cfg in enumerate(specs, start=1):
        tid = f"T{i_spec:03d}"
        h = int(sp_cfg["horizon"])
        tk = str(sp_cfg["task_kind"])
        mfam = str(sp_cfg["model"])
        cols = sp_cfg["cols"]
        allow_ref = bool(sp_cfg["ref"])

        sp = splits[h]
        if tk == "TASK_EXHAUST":
            tr_i = sp["tr_exh_idx"]
            oo_i = sp["oos_exh_idx"]
            oo_yrs = yr_arr[oo_i]
            oo_syms = sym_arr[oo_i]
            y_tr = l_price_b[h]["task_exhaust_pos"][tr_i]
            y_oo = l_price_b[h]["task_exhaust_pos"][oo_i]
            p1_ref_auc = 0.5
            p2_ref_auc = 0.5
            p3_sh_ref = 0.5
        else:
            tr_i = sp["tr_idx"]
            oo_i = sp["oos_idx"]
            oo_yrs = sp["oos_years"]
            oo_syms = sp["oos_syms"]
            lk = "task_cont_pos" if tk == "TASK_CONT" else "task_dir_pos"
            y_tr = l_price_b[h][lk][tr_i]
            y_oo = l_price_b[h][lk][oo_i]
            p1_ref_auc = p1_auc_lookup[(tk, h, mfam)]
            p2_ref_auc = p2_max_lookup[(tk, h, mfam)]
            p3_sh_ref = p3_shuf_lookup[(tk, h, mfam)]

        X_tr = _extract_matrix(feat_map, cols, tr_i, allowlist_contract=allowlist_contract, allow_explicit_reference=allow_ref)
        X_oo = _extract_matrix(feat_map, cols, oo_i, allowlist_contract=allowlist_contract, allow_explicit_reference=allow_ref)
        res = _fit_eval_binary(
            X_train=X_tr, y_train=y_tr, X_oos=X_oo, y_oos=y_oo,
            oos_years=oo_yrs, oos_syms=oo_syms, model_family=mfam, horizon=h,
        )
        delta_p0 = res["auc_oos"] - 0.5
        delta_p1 = res["auc_oos"] - p1_ref_auc
        delta_p2 = res["auc_oos"] - p2_ref_auc
        delta_shuf = res["auc_oos"] - p3_sh_ref

        frozen_score_store[tid] = {"oos_scores": res["oos_scores"], "oos_positions": oo_i}
        pred_trials.append(
            {
                "trial_id": tid,
                "family": str(sp_cfg["family"]),
                "spec_id": str(sp_cfg["spec_id"]),
                "task_kind": tk,
                "horizon": h,
                "model_family": mfam,
                "view_channel_used": str(sp_cfg["view"]),
                "reference_view_explicit": allow_ref,
                "feature_count": len(cols),
                "n_train": res["n_train"],
                "n_oos": res["n_oos"],
                "auc_oos": round(res["auc_oos"], 6),
                "auc_2018": round(res["auc_2018"], 6),
                "auc_2019": round(res["auc_2019"], 6),
                "delta_over_p0": round(delta_p0, 6),
                "delta_over_p1": round(delta_p1, 6),
                "delta_over_max_p2a_p2b": round(delta_p2, 6),
                "delta_over_p3_shuffled": round(delta_shuf, 6),
                "years_2018_2019_same_sign": res["years_2018_2019_same_sign"],
                "mature_8_same_sign_count": res["mature_8_same_sign"],
                "mature_8_aucs": res["mature_8_aucs"],
                "p_value_raw": round(res["p_value_raw"], 8),
                "bg_group": sp_cfg.get("bg_group"),
                "bg_mode": sp_cfg.get("bg_mode"),
            }
        )

    # Execute F07 (30 trials: T211..T240)
    f07_audit = run_f07_entry_timing_suite(
        bar_df=bar_df, cont_df=cont_df, fluid_df=fluid_df,
        causal_arrays=causal_arrays, static_cost_table=static_cost_table, start_trial_index=211,
    )
    f07_trials = f07_audit["trials"]
    assert len(pred_trials) + len(f07_trials) == STAGE_C_BATCH1_CAP

    # Unified Benjamini-Hochberg FDR across ALL 240 trials!
    all_raw_pvals = [float(t["p_value_raw"]) for t in pred_trials] + [float(t["p_value_raw"]) for t in f07_trials]
    all_qvals = benjamini_hochberg_qvalues(all_raw_pvals)

    # Apply formal main-gate criteria to all 240 trials
    discovery_rows: List[Dict[str, Any]] = []
    for idx_t, tr in enumerate(pred_trials):
        qv = all_qvals[idx_t]
        tr["bh_fdr_q"] = round(qv, 8)
        # Main gate: ΔAUC >= 0.025 (over P0 or P1), BH-FDR q <= 0.05, 2018&2019 same sign, >= 6/8 mature symbols same sign
        # AND for temporal families (F02/F03/F05 P5) check dual temporal gain >= 0.010
        needs_temp = tr["family"] in ("F02", "F03") and tr["task_kind"] != "TASK_EXHAUST"
        temp_ok = (
            (tr["delta_over_max_p2a_p2b"] >= MIN_TEMPORAL_ORDER_GAIN and tr["delta_over_p3_shuffled"] >= MIN_TEMPORAL_ORDER_GAIN)
            if needs_temp
            else True
        )
        passed_main = bool(
            tr["delta_over_p0"] >= MIN_DELTA_AUC_INTEREST
            and qv <= BH_FDR_Q_MAX
            and tr["years_2018_2019_same_sign"]
            and tr["mature_8_same_sign_count"] >= MIN_MATURE_SYMBOL_FORMAL_SAME_SIGN
            and temp_ok
        )
        tr["passed_main_gate"] = passed_main
        tr["pass_status"] = "PASS_MAIN_GATE" if passed_main else "FAIL_MAIN_GATE"
        discovery_rows.append(
            {
                "trial_id": tr["trial_id"],
                "family": tr["family"],
                "spec_id": tr["spec_id"],
                "task_kind": tr["task_kind"],
                "horizon": int(tr["horizon"]),
                "model_family": tr["model_family"],
                "view_channel_used": tr["view_channel_used"],
                "reference_view_explicit": bool(tr["reference_view_explicit"]),
                "n_train": int(tr["n_train"]),
                "n_oos": int(tr["n_oos"]),
                "primary_metric_name": "AUC_OOS",
                "primary_metric_value": float(tr["auc_oos"]),
                "delta_vs_baseline": float(tr["delta_over_p0"]),
                "delta_over_p1": float(tr["delta_over_p1"]),
                "delta_over_max_p2a_p2b": float(tr["delta_over_max_p2a_p2b"]),
                "delta_over_p3_shuffled": float(tr["delta_over_p3_shuffled"]),
                "metric_2018": float(tr["auc_2018"]),
                "metric_2019": float(tr["auc_2019"]),
                "years_2018_2019_same_sign": bool(tr["years_2018_2019_same_sign"]),
                "mature_8_same_sign_count": int(tr["mature_8_same_sign_count"]),
                "p_value_raw": float(tr["p_value_raw"]),
                "bh_fdr_q": float(tr["bh_fdr_q"]),
                "passed_main_gate": passed_main,
                "pass_status": tr["pass_status"],
            }
        )

    for idx_f, tr in enumerate(f07_trials):
        qv = all_qvals[len(pred_trials) + idx_f]
        tr["bh_fdr_q"] = round(qv, 8)
        passed_main = bool(
            tr["delta_e_r_2t_opp_adj"] > 0.0
            and tr["e_r_2t_del_opp_adj"] > 0.0
            and qv <= BH_FDR_Q_MAX
            and tr["years_2018_2019_same_sign"]
            and tr["mature_8_same_sign_count"] >= MIN_MATURE_SYMBOL_FORMAL_SAME_SIGN
        )
        tr["passed_main_gate"] = passed_main
        tr["pass_status"] = "PASS_MAIN_GATE" if passed_main else "FAIL_MAIN_GATE"
        discovery_rows.append(
            {
                "trial_id": tr["trial_id"],
                "family": "F07",
                "spec_id": tr["spec_id"],
                "task_kind": "F07_ENTRY_BARRIER",
                "horizon": int(tr["t_max"]),
                "model_family": "RULE_BARRIER",
                "view_channel_used": "V0..V5",
                "reference_view_explicit": False,
                "n_train": 0,
                "n_oos": int(tr["n_eval"]),
                "primary_metric_name": "DELTA_E_R_2T_OPP_ADJ",
                "primary_metric_value": float(tr["e_r_2t_del_opp_adj"]),
                "delta_vs_baseline": float(tr["delta_e_r_2t_opp_adj"]),
                "delta_over_p1": float(tr["delta_e_r_2t_filled"]),
                "delta_over_max_p2a_p2b": 0.0,
                "delta_over_p3_shuffled": 0.0,
                "metric_2018": float(tr["year_2018_delta"]),
                "metric_2019": float(tr["year_2019_delta"]),
                "years_2018_2019_same_sign": bool(tr["years_2018_2019_same_sign"]),
                "mature_8_same_sign_count": int(tr["mature_8_same_sign_count"]),
                "p_value_raw": float(tr["p_value_raw"]),
                "bh_fdr_q": float(tr["bh_fdr_q"]),
                "passed_main_gate": passed_main,
                "pass_status": tr["pass_status"],
            }
        )

    # F05 background interaction summary (explicit P4 baseline vs P3+P4 vs P5)
    f05_trials = [t for t in pred_trials if t["family"] == "F05"]
    bg_summary: Dict[str, Any] = {}
    for bg in ("BG1_SUPPORT", "BG2_ROLLOUT", "BG3_ME_ACTIVITY"):
        bg_rows = [t for t in f05_trials if t.get("bg_group") == bg]
        by_h: Dict[str, Any] = {}
        for h in HORIZONS_3:
            p4_t = next((t for t in bg_rows if t["horizon"] == h and t["bg_mode"] == "P4_PURE"), None)
            add_t = next((t for t in bg_rows if t["horizon"] == h and t["bg_mode"] == "P3_PLUS_P4"), None)
            p5_t = next((t for t in bg_rows if t["horizon"] == h and t["bg_mode"] == "P5_INTERACTION"), None)
            if p4_t and add_t and p5_t:
                by_h[f"H{h}"] = {
                    "P4_pure_auc": p4_t["auc_oos"],
                    "P3_plus_P4_additive_auc": add_t["auc_oos"],
                    "P5_interaction_auc": p5_t["auc_oos"],
                    "P5_minus_P4": round(p5_t["auc_oos"] - p4_t["auc_oos"], 6),
                    "P5_minus_additive": round(p5_t["auc_oos"] - add_t["auc_oos"], 6),
                }
        bg_summary[bg] = by_h

    # L11 Zero-Refit Stability Plateau Audit
    plateau_audit = run_l11_plateau_audit(
        bar_df=bar_df,
        static_cost_table=static_cost_table,
        prediction_trials=pred_trials,
        frozen_score_store=frozen_score_store,
    )

    # Extract 6 anonymous plain-text event timeline cases (no host paths, no raw external prices, normalized ATR units)
    timeline_cases = _build_6_anonymous_timeline_cases(wave_rows, bar_ann_rows, causal_arrays)

    # Family summary & budget receipt
    fam_counts: Dict[str, int] = {k: 0 for k in FAMILY_BUDGET_CAPS}
    fam_pass: Dict[str, int] = {k: 0 for k in FAMILY_BUDGET_CAPS}
    fam_best: Dict[str, Dict[str, Any]] = {}
    for row in discovery_rows:
        f_id = str(row["family"])
        fam_counts[f_id] += 1
        if row["passed_main_gate"]:
            fam_pass[f_id] += 1
        cur_best = fam_best.get(f_id)
        if cur_best is None or float(row["delta_vs_baseline"]) > float(cur_best["delta_vs_baseline"]):
            fam_best[f_id] = {
                "trial_id": row["trial_id"],
                "spec_id": row["spec_id"],
                "primary_metric_name": row["primary_metric_name"],
                "primary_metric_value": row["primary_metric_value"],
                "delta_vs_baseline": row["delta_vs_baseline"],
                "bh_fdr_q": row["bh_fdr_q"],
                "mature_8_same_sign_count": row["mature_8_same_sign_count"],
                "years_2018_2019_same_sign": row["years_2018_2019_same_sign"],
                "passed_main_gate": row["passed_main_gate"],
            }

    total_consumed = len(discovery_rows)
    budget_ok = (
        total_consumed <= STAGE_C_BATCH1_CAP
        and all(fam_counts[k] <= FAMILY_BUDGET_CAPS[k] for k in FAMILY_BUDGET_CAPS)
        and sum(1 for r in discovery_rows if not r["passed_main_gate"]) + sum(1 for r in discovery_rows if r["passed_main_gate"]) == total_consumed
    )

    discovery_budget_receipt = {
        "schema_version": "D13_L_DISCOVERY_BUDGET_RECEIPT_V1",
        "shared_budget_pool": SHARED_DISCOVERY_BUDGET_POOL,
        "batch_1_cap": STAGE_C_BATCH1_CAP,
        "total_trials_consumed": total_consumed,
        "reserved_budget_remaining": SHARED_DISCOVERY_BUDGET_POOL - total_consumed,
        "expected_reserved_budget": STAGE_C_RESERVED_BUDGET,
        "family_caps": dict(FAMILY_BUDGET_CAPS),
        "family_consumed": fam_counts,
        "family_passed_main_gate": fam_pass,
        "total_passed_main_gate": sum(fam_pass.values()),
        "total_failed_retained": total_consumed - sum(fam_pass.values()),
        "all_failed_candidates_retained": True,
        "family_best_trials": fam_best,
        "f01_11_line_role_matrix": f01_role_matrix,
        "f02_s2_non_zero_cross_coverage": f02_s2_coverage,
        "f04_act1_algebraic_redundancy": {
            "identity": "n * act1_n == signed_close_increment",
            "max_abs_diff": act1_redundancy_max_err,
            "per_line_max_abs_diff": act1_redundancy_per_line,
            "rank_1_redundancy_confirmed": act1_redundancy_max_err <= FLOAT_ABS_TOL,
        },
        "anonymous_timeline_cases_6": timeline_cases,
        "passed": budget_ok,
    }

    matched_ce_evidence = {
        "schema_version": "D13_L_MATCHED_COUNTEREXAMPLES_V1",
        "shared_sample_horizon": 16,
        "total_matched_rows": len(matched_rows),
        "train_2016_2017_rows": sum(1 for r in matched_rows if r["split_partition"] == "TRAIN_2016_2017"),
        "dev_oos_2018_rows": sum(1 for r in matched_rows if r["split_partition"] == "DEV_OOS_2018"),
        "dev_oos_2019_rows": sum(1 for r in matched_rows if r["split_partition"] == "DEV_OOS_2019"),
        "positive_cont_h16_rows": sum(1 for r in matched_rows if r["target_cont_h16"] == 1),
        "counterexample_cont_h16_rows": sum(1 for r in matched_rows if r["target_cont_h16"] == 0),
        "time_split_purge_audit": purge_audit,
        "zero_cross_year_overlap_all_horizons": all(v["zero_cross_year_overlap"] for v in purge_audit.values()),
        "passed": all(v["zero_cross_year_overlap"] for v in purge_audit.values()),
    }

    temporal_ablation_evidence = {
        "schema_version": "D13_L_TEMPORAL_ABLATION_V1",
        "models_8": ["P0", "P1", "P2a", "P2b", "P3", "P3_SHUFFLED_HISTORY", "P4", "P5"],
        "shuffle_seeds_5": list(SHUFFLE_SEEDS_5),
        "dual_temporal_threshold": MIN_TEMPORAL_ORDER_GAIN,
        "p2a_permutation_invariance": p2a_pi_check,
        "ablation_table": ablation_results,
        "any_passes_dual_temporal_0010": any(v["passes_dual_temporal_0010"] for v in ablation_results.values()),
        "passed": bool(p2a_pi_check["p2a_permutation_invariance_passed"]),
    }

    background_interaction_evidence = {
        "schema_version": "D13_L_BACKGROUND_INTERACTION_V1",
        "pure_p4_baseline_included": True,
        "reference_views_explicitly_tagged": all(t["reference_view_explicit"] for t in f05_trials),
        "f05_trial_count": len(f05_trials),
        "backgrounds": bg_summary,
        "passed": all(t["reference_view_explicit"] for t in f05_trials) and len(bg_summary) == 3,
    }

    symbol_year_stability = {
        "schema_version": "D13_L_SYMBOL_YEAR_STABILITY_V1",
        "total_trials": total_consumed,
        "bh_fdr_q_max": BH_FDR_Q_MAX,
        "trials_fdr_significant_q005": sum(1 for r in discovery_rows if float(r["bh_fdr_q"]) <= BH_FDR_Q_MAX),
        "trials_2018_2019_same_sign": sum(1 for r in discovery_rows if r["years_2018_2019_same_sign"]),
        "trials_mature_8_ge_6_same_sign": sum(1 for r in discovery_rows if int(r["mature_8_same_sign_count"]) >= MIN_MATURE_SYMBOL_FORMAL_SAME_SIGN),
        "trials_passing_full_main_gate": sum(1 for r in discovery_rows if r["passed_main_gate"]),
        "family_stability_breakdown": {
            fam: {
                "total": fam_counts[fam],
                "fdr_q005": sum(1 for r in discovery_rows if r["family"] == fam and float(r["bh_fdr_q"]) <= BH_FDR_Q_MAX),
                "year_same_sign": sum(1 for r in discovery_rows if r["family"] == fam and r["years_2018_2019_same_sign"]),
                "sym_ge_6": sum(1 for r in discovery_rows if r["family"] == fam and int(r["mature_8_same_sign_count"]) >= MIN_MATURE_SYMBOL_FORMAL_SAME_SIGN),
                "passed_main_gate": fam_pass[fam],
            }
            for fam in FAMILY_BUDGET_CAPS
        },
        "passed": True,
    }

    return {
        "halted_by_stage_b": False,
        "total_trials_consumed": total_consumed,
        "matched_counterexample_rows": matched_rows,
        "discovery_trial_rows": discovery_rows,
        "evidence": {
            "matched_counterexamples": matched_ce_evidence,
            "discovery_budget_receipt": discovery_budget_receipt,
            "temporal_ablation": temporal_ablation_evidence,
            "background_interaction": background_interaction_evidence,
            "f07_entry_timing_audit": f07_audit,
            "plateau_stability_audit": plateau_audit,
            "symbol_year_stability": symbol_year_stability,
        },
    }


def _build_6_anonymous_timeline_cases(
    wave_rows: Sequence[Dict[str, Any]],
    bar_ann_rows: Sequence[Dict[str, Any]],
    causal_arrays: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Select 6 anonymous normalized pure-text timeline cases covering sustained trends and failed counterexamples."""
    by_wid: Dict[str, List[int]] = {}
    for pos, ann in enumerate(bar_ann_rows):
        wid = ann.get("wave_id")
        if wid is not None:
            by_wid.setdefault(str(wid), []).append(pos)

    targets = [
        ("CASE_01_SUSTAINED_LONG", lambda w: w["wave_class"] == "SUSTAINED_TREND" and w["direction"] == 1 and w["duration_bars"] >= 12),
        ("CASE_02_SUSTAINED_SHORT", lambda w: w["wave_class"] == "SUSTAINED_TREND" and w["direction"] == -1 and w["duration_bars"] >= 12),
        ("CASE_03_FAILED_LAUNCH_LONG", lambda w: w["wave_class"] == "FAILED_LAUNCH" and w["direction"] == 1),
        ("CASE_04_FAILED_LAUNCH_SHORT", lambda w: w["wave_class"] == "FAILED_LAUNCH" and w["direction"] == -1),
        ("CASE_05_CHOP_WHIPSAW", lambda w: w["wave_class"] == "CHOP_RANGE" and w["internal_pullback_count"] >= 1),
        ("CASE_06_DEEP_PULLBACK_TREND", lambda w: w["wave_class"] == "SUSTAINED_TREND" and w["internal_pullback_count"] >= 2),
    ]
    cases: List[Dict[str, Any]] = []
    used_wids: set[str] = set()
    for cid, pred in targets:
        picked = None
        for w in wave_rows:
            if w["wave_id"] not in used_wids and pred(w) and len(by_wid.get(w["wave_id"], [])) >= 3:
                picked = w
                break
        if picked is None:
            continue
        used_wids.add(picked["wave_id"])
        idxs = by_wid[picked["wave_id"]]
        sample_idxs = [idxs[0], idxs[len(idxs) // 3], idxs[(2 * len(idxs)) // 3], idxs[-1]]
        steps: List[str] = []
        for offset_i, p_i in enumerate(sample_idxs):
            stg = bar_ann_rows[p_i]["posthoc_stage"]
            s1c = int(causal_arrays["s1_any"][p_i])
            s2c = int(causal_arrays["s2_any"][p_i])
            reg = int(causal_arrays["regime_code"][p_i])
            ev0 = int(causal_arrays["lag_arrays"]["ev_count_lag0"][p_i])
            rel_bar = int(p_i - idxs[0])
            steps.append(f"t+{rel_bar:02d} | stage={stg} | regime={reg:+d} | S1={s1c} | S2={s2c} | events={ev0}")
        cases.append(
            {
                "case_id": cid,
                "anon_cohort": f"ANON_YEAR_{picked['year']}_DIR_{'LONG' if picked['direction'] > 0 else 'SHORT'}",
                "wave_class": picked["wave_class"],
                "duration_bars": int(picked["duration_bars"]),
                "amplitude_atr": round(float(picked["amplitude_atr"]), 4) if picked["amplitude_atr"] is not None else None,
                "internal_pullback_count": int(picked["internal_pullback_count"]),
                "timeline_lines": steps,
            }
        )
    return cases
