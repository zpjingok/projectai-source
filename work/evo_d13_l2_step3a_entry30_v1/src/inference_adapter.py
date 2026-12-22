"""Staged Causal Predictor + Frozen Scorer Adapter over unmodified V2 cal_engine.py,
plus all 5 non-voting diagnostic profiles (§7, §8, §9, §11, §12) and Stage A A05 parity verifier.

ZERO modifications to work/evo_d13_l2_cal30_v2/src/cal_engine.py!
All numpy/scipy imports are strictly lazy so pure-stdlib offline verify.py never loads them.
"""

from __future__ import annotations

import importlib.util
import math
import sys
import types
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .canonical import canonical_sha256
from .constants import (
    ALL_ALARM_BUDGETS,
    ALL_CLUSTER_SCHEMES,
    ALL_SYNC_SCHEMES,
    ALL_VAL_YEARS,
    AMBIGUITY_VIEWS,
    BOOTSTRAP_B,
    CANDIDATE_SLOTS,
    C_GRID,
    CLUSTER_TRIPLETS,
    COMP_PAIRS,
    D10_SYMBOLS,
    FOUR_COMP_NAMES,
    G6_STRATUM_MIN_CLASS,
    HORIZON_BARS,
    MODEL_ARM_NAMES,
    OUTER_VAL_YEARS,
    PRIMARY_ALARM_BUDGET,
    PRIMARY_SYNC,
    derive_step3a_seed_u64,
)
from .gates import (
    evaluate_all_8_gates_for_sync,
    evaluate_g0_support,
    evaluate_g6_within_from_strata,
    evaluate_g7_loso_from_drops,
)

_V2_CACHE: Optional[Dict[str, Any]] = None

ARM_COL_INDICES: Dict[str, Tuple[int, ...]] = {
    "M0": tuple(range(0, 8)),
    "M1_unordered": tuple(range(0, 59)),
    "M1_L2_01": tuple(range(0, 59)) + tuple(range(59, 63)),
    "M1_L2_02": tuple(range(0, 59)) + tuple(range(63, 67)),
}


def load_frozen_v2_modules(repo_root: Path) -> Dict[str, Any]:
    """Load frozen V2 cal_engine.py & binding.py into isolated `_frozen_v2_step3a_src` package."""
    global _V2_CACHE
    if _V2_CACHE is not None:
        return _V2_CACHE
    v2_src = (Path(repo_root).resolve() / "work/evo_d13_l2_cal30_v2/src").resolve()
    pkg_name = "_frozen_v2_step3a_src"
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(v2_src)]  # type: ignore[attr-defined]
        sys.modules[pkg_name] = pkg

    def _load(mod: str) -> Any:
        full = f"{pkg_name}.{mod}"
        if full in sys.modules:
            return sys.modules[full]
        spec = importlib.util.spec_from_file_location(full, str(v2_src / f"{mod}.py"))
        assert spec is not None and spec.loader is not None
        m = importlib.util.module_from_spec(spec)
        sys.modules[full] = m
        spec.loader.exec_module(m)
        return m

    binding_m = _load("binding")
    canonical_m = _load("canonical")
    cal_engine_m = _load("cal_engine")
    _V2_CACHE = {"binding": binding_m, "canonical": canonical_m, "cal_engine": cal_engine_m}
    return _V2_CACHE


def standardize_train_val_for_arm(X_tr_raw: Any, X_va_raw: Any, w_tr: Any) -> Dict[str, Any]:
    """Exact replica of V2 cal_engine.py:79-88 train-only weighted standardization."""
    import numpy as np

    w_norm = w_tr / np.sum(w_tr)
    mu = np.sum(w_norm[:, None] * X_tr_raw, axis=0)
    var = np.sum(w_norm[:, None] * (X_tr_raw - mu[None, :]) ** 2, axis=0)
    sd = np.sqrt(np.maximum(0.0, var))
    keep = sd > 1e-12
    x_tr_std = (X_tr_raw[:, keep] - mu[keep][None, :]) / sd[keep][None, :]
    x_va_std = (X_va_raw[:, keep] - mu[keep][None, :]) / sd[keep][None, :]
    x_tr_aug = np.ascontiguousarray(np.hstack([np.ones((X_tr_raw.shape[0], 1), dtype=np.float64), x_tr_std]))
    x_va_aug = np.ascontiguousarray(np.hstack([np.ones((X_va_raw.shape[0], 1), dtype=np.float64), x_va_std]))
    return {
        "mu": mu,
        "sd": sd,
        "keep": keep,
        "X_tr": x_tr_aug,
        "X_tr_T": np.ascontiguousarray(x_tr_aug.T),
        "X_va": x_va_aug,
        "p_aug": int(x_tr_aug.shape[1]),
    }


def fit_and_predict_single_fold(
    *,
    repo_root: Path,
    val_yr: int,
    X_tr_67: Any,
    w_tr: Any,
    y_tr: Any,
    X_va_67: Any,
    prior_oof_logits_by_yr_arm: Optional[Dict[Tuple[int, str], Any]] = None,
    prior_oof_y_by_yr: Optional[Dict[int, Any]] = None,
    prior_oof_w_by_yr: Optional[Dict[int, Any]] = None,
) -> Dict[str, Any]:
    """Pure Predictor role for a single fold: NEVER receives current or future validation labels (§6.3, §7).

    Returns:
      - val_logits_all_c: dict arm -> np.ndarray shape (6, n_va)
      - standardization_meta: dict arm -> summary & hash
      - For outer folds (val_yr >= 2020):
          selected_c_by_arm, selected_ci_by_arm, oof_brier_by_arm,
          platt_params_by_arm, fallback_by_arm, alarm_thresholds_by_arm,
          val_raw_logit_selected, val_probs_by_arm, val_alarms_by_arm
    """
    import numpy as np

    v2 = load_frozen_v2_modules(repo_root)["cal_engine"]
    Y_tr_col = np.asarray(y_tr, dtype=np.float64).reshape(-1, 1)
    w_tr_arr = np.asarray(w_tr, dtype=np.float64)
    n_va = int(X_va_67.shape[0])

    val_logits_all_c: Dict[str, Any] = {}
    std_meta: Dict[str, Any] = {}
    betas_all_c: Dict[str, List[Any]] = {}
    unord_B_list: List[Any] = []

    for arm in MODEL_ARM_NAMES:
        cols = list(ARM_COL_INDICES[arm])
        st = standardize_train_val_for_arm(X_tr_67[:, cols], X_va_67[:, cols], w_tr_arr)
        std_meta[arm] = {
            "n_raw_cols": len(cols),
            "n_kept_cols": int(np.sum(st["keep"])),
            "keep_mask": [bool(x) for x in st["keep"].tolist()],
            "mu": [round(float(x), 12) for x in st["mu"].tolist()],
            "sd": [round(float(x), 12) for x in st["sd"].tolist()],
        }
        X_tr, Xt_tr, X_va = st["X_tr"], st["X_tr_T"], st["X_va"]
        z_mat = np.empty((len(C_GRID), n_va), dtype=np.float64)
        b_list: List[Any] = []
        B_prev = None
        H_carry = None
        for ci, c_val in enumerate(C_GRID):
            if arm in ("M1_L2_01", "M1_L2_02"):
                B_init = np.zeros((X_tr.shape[1], 1), dtype=np.float64)
                B_init[: unord_B_list[ci].shape[0]] = unord_B_list[ci]
            else:
                B_init = B_prev
            B_prev, H_carry = v2.fit_logreg_l2_batch_dgemm(
                X_tr, Xt_tr, Y_tr_col, w_tr_arr, c_val, Beta_init=B_init, H_avg_init=H_carry
            )
            z_mat[ci] = (X_va @ B_prev)[:, 0]
            b_list.append(B_prev[:, 0].copy())
            if arm == "M1_unordered":
                unord_B_list.append(B_prev)
        val_logits_all_c[arm] = z_mat
        betas_all_c[arm] = b_list

    std_sha = canonical_sha256(std_meta)
    result: Dict[str, Any] = {
        "val_yr": int(val_yr),
        "is_outer": bool(val_yr >= 2020),
        "val_logits_all_c": val_logits_all_c,
        "betas_all_c": betas_all_c,
        "standardization_meta": std_meta,
        "standardization_sha256": std_sha,
    }

    if val_yr < 2020:
        result["selected_C_by_arm"] = {arm: "INNER_ALL_6_C_SEALED" for arm in MODEL_ARM_NAMES}
        result["platt_parameters_by_arm"] = {arm: None for arm in MODEL_ARM_NAMES}
        result["fallback_status_by_arm"] = {arm: False for arm in MODEL_ARM_NAMES}
        result["alarm_thresholds_by_arm"] = {arm: None for arm in MODEL_ARM_NAMES}
        return result

    # Outer fold: strictly use prior sealed OOF logits & already-released prior labels (< val_yr)
    assert prior_oof_logits_by_yr_arm is not None and prior_oof_y_by_yr is not None and prior_oof_w_by_yr is not None
    iyrs = [iy for iy in ALL_VAL_YEARS if iy < val_yr]
    Y_oof = np.concatenate([np.asarray(prior_oof_y_by_yr[iy], dtype=np.float64) for iy in iyrs])
    w_oof = np.concatenate([np.asarray(prior_oof_w_by_yr[iy], dtype=np.float64) for iy in iyrs])
    w_oof_sum = float(np.sum(w_oof))
    tbr = float((w_tr_arr @ Y_tr_col[:, 0]) / float(np.sum(w_tr_arr)))

    selected_ci_by_arm: Dict[str, int] = {}
    selected_c_by_arm: Dict[str, float] = {}
    oof_brier_by_arm: Dict[str, List[float]] = {}
    platt_params_by_arm: Dict[str, Dict[str, Any]] = {}
    fallback_by_arm: Dict[str, bool] = {}
    alarm_thresholds_by_arm: Dict[str, Dict[str, float]] = {}
    val_raw_logit_sel: Dict[str, Any] = {}
    val_probs_by_arm: Dict[str, Any] = {}
    val_alarms_by_arm: Dict[str, Dict[str, Any]] = {}

    for arm in MODEL_ARM_NAMES:
        briers: List[float] = []
        z_oof_list: List[Any] = []
        for ci in range(len(C_GRID)):
            z_o = np.concatenate([prior_oof_logits_by_yr_arm[(iy, arm)][ci] for iy in iyrs])
            z_oof_list.append(z_o)
            z_cl = np.clip(z_o, -40.0, 40.0)
            p_o = np.where(z_o >= 0.0, 1.0 / (1.0 + np.exp(-z_cl)), np.exp(z_cl) / (1.0 + np.exp(z_cl)))
            br = float((w_oof @ ((p_o - Y_oof) ** 2)) / w_oof_sum)
            briers.append(br)
        best_ci = 0
        best_val = briers[0]
        for ci in range(1, len(C_GRID)):
            if briers[ci] < best_val - 1e-15:
                best_ci = ci
                best_val = briers[ci]

        selected_ci_by_arm[arm] = best_ci
        selected_c_by_arm[arm] = float(C_GRID[best_ci])
        oof_brier_by_arm[arm] = [round(v, 12) for v in briers]

        z_oof_sel = z_oof_list[best_ci]
        a_p, b_p, platt_ok = v2.fit_platt_1d(z_oof_sel, Y_oof, w_oof)
        z_va = val_logits_all_c[arm][best_ci]
        val_raw_logit_sel[arm] = z_va

        if platt_ok:
            eta_va = np.clip(a_p * z_va + b_p, -40.0, 40.0)
            p_va = 1.0 / (1.0 + np.exp(-eta_va))
            eta_oof = np.clip(a_p * z_oof_sel + b_p, -40.0, 40.0)
            p_oof_cal = 1.0 / (1.0 + np.exp(-eta_oof))
            thrs = {
                f"q{int(round(q * 100)):02d}": float(np.quantile(p_oof_cal, 1.0 - q))
                for q in ALL_ALARM_BUDGETS
            }
            fb = False
            fb_reason = None
        else:
            p_va = np.full(n_va, tbr, dtype=np.float64)
            thrs = {f"q{int(round(q * 100)):02d}": tbr for q in ALL_ALARM_BUDGETS}
            fb = True
            fb_reason = "PLATT_NON_POSITIVE_SLOPE_OR_NON_FINITE_FALLBACK_TO_TRAIN_BASE_RATE"

        platt_params_by_arm[arm] = {
            "a": round(float(a_p), 12),
            "b": round(float(b_p), 12),
            "platt_ok": bool(platt_ok),
            "train_weighted_base_rate": round(tbr, 12),
            "fallback_reason": fb_reason,
        }
        fallback_by_arm[arm] = fb
        alarm_thresholds_by_arm[arm] = {k: round(v, 12) for k, v in thrs.items()}
        val_probs_by_arm[arm] = p_va
        val_alarms_by_arm[arm] = {
            qk: (p_va >= thrs[qk]) for qk in thrs
        }

    result.update({
        "selected_ci_by_arm": selected_ci_by_arm,
        "selected_C_by_arm": selected_c_by_arm,
        "oof_brier_by_arm": oof_brier_by_arm,
        "platt_parameters_by_arm": platt_params_by_arm,
        "fallback_status_by_arm": fallback_by_arm,
        "alarm_thresholds_by_arm": alarm_thresholds_by_arm,
        "val_raw_logit_selected": val_raw_logit_sel,
        "val_probs_by_arm": val_probs_by_arm,
        "val_alarms_by_arm": val_alarms_by_arm,
    })
    return result


def score_sealed_outer_predictions(
    *,
    repo_root: Path,
    outer_probs: Dict[str, Any],        # arm -> np.ndarray shape (outer_n,)
    y_outer: Any,                       # np.ndarray shape (outer_n,) binary {0, 1}
    outer_w: Any,                       # np.ndarray shape (outer_n,) wave weights
    outer_slices: Dict[int, Tuple[int, int]],
    outer_sym_id: Any,                  # np.ndarray shape (outer_n,) 0..9
    outer_fold_year: Any,               # np.ndarray shape (outer_n,) 2020..2023
    cluster_ids_map: Dict[str, Tuple[Any, int]],
    g0_per_fold_counts: Dict[str, Dict[str, Any]],
    seed_fn: Callable[[str], int],
    B: int = BOOTSTRAP_B,
) -> Dict[str, Any]:
    """Pure Scorer role over sealed outer predictions using frozen V2 math primitives & stdlib gates (§8)."""
    import numpy as np

    v2 = load_frozen_v2_modules(repo_root)["cal_engine"]
    outer_n = len(y_outer)

    # 1. Per-fold AUC, DeLong influence, and Brier
    auc_by_fold: Dict[str, Dict[str, float]] = {}
    brier_by_fold: Dict[str, Dict[str, float]] = {}
    u_outer: Dict[str, Any] = {arm: np.empty(outer_n, dtype=np.float64) for arm in MODEL_ARM_NAMES}
    presorted_yr_arm: Dict[Tuple[int, str], Tuple[Any, Any, Any, Any]] = {}

    for yi, yr in enumerate(OUTER_VAL_YEARS):
        fk = f"val_{yr}"
        lo, hi = outer_slices[yr]
        yy = y_outer[lo:hi]
        ww = outer_w[lo:hi]
        w_sum = float(np.sum(ww))
        sym_y = outer_sym_id[lo:hi]
        auc_by_fold[fk] = {}
        brier_by_fold[fk] = {}
        for arm in MODEL_ARM_NAMES:
            pp = outer_probs[arm][lo:hi]
            auc_y, u_y = v2.weighted_delong_auc_and_influence(yy, pp, ww)
            auc_by_fold[fk][arm] = float(auc_y)
            u_outer[arm][lo:hi] = u_y
            brier_by_fold[fk][arm] = float(np.sum(ww * (pp - yy) ** 2)) / w_sum
            ord_i = np.argsort(pp, kind="mergesort")
            presorted_yr_arm[(yi, arm)] = (pp[ord_i], yy[ord_i] > 0.5, ww[ord_i], sym_y[ord_i])

    delta_vec = np.empty(4, dtype=np.float64)
    delta_by_yr_mat = np.empty((4, 4), dtype=np.float64)
    z_mat = np.empty((outer_n, 4), dtype=np.float64)
    for ci, (cand, base) in enumerate(COMP_PAIRS):
        d_yrs = np.array([auc_by_fold[f"val_{yr}"][cand] - auc_by_fold[f"val_{yr}"][base] for yr in OUTER_VAL_YEARS], dtype=np.float64)
        delta_by_yr_mat[:, ci] = d_yrs
        delta_vec[ci] = float(np.mean(d_yrs))
        z_mat[:, ci] = 0.25 * (u_outer[cand] - u_outer[base])

    deltas_dict = {ck: float(delta_vec[ci]) for ci, ck in enumerate(FOUR_COMP_NAMES)}

    # 2. Within-stratum (symbol x year) details (exact parity with V2 cal_engine.py:852-879)
    strata_rows: List[Dict[str, Any]] = []
    for s_id, sym_name in enumerate(D10_SYMBOLS):
        for yr in OUTER_VAL_YEARS:
            idx = np.flatnonzero((outer_sym_id == s_id) & (outer_fold_year == yr))
            n_st = int(len(idx))
            if n_st == 0:
                continue
            yy = y_outer[idx]
            pos_c = int(np.sum(yy > 0.5))
            neg_c = n_st - pos_c
            ww = outer_w[idx]
            w_s = float(np.sum(ww))
            valid_st = (pos_c >= G6_STRATUM_MIN_CLASS) and (neg_c >= G6_STRATUM_MIN_CLASS)
            if valid_st:
                aucs_st = {arm: float(v2.weighted_auc_only(yy, outer_probs[arm][idx], ww)) for arm in MODEL_ARM_NAMES}
                d_st = {ck: round(aucs_st[cand] - aucs_st[base], 12) for ck, (cand, base) in zip(FOUR_COMP_NAMES, COMP_PAIRS)}
            else:
                aucs_st = None
                d_st = None
            strata_rows.append({
                "symbol": sym_name,
                "year": int(yr),
                "n_events": n_st,
                "pos_count": pos_c,
                "neg_count": neg_c,
                "weight_sum": round(w_s, 12),
                "valid_for_g6": valid_st,
                "arm_aucs": {k: round(v, 12) for k, v in aucs_st.items()} if aucs_st is not None else None,
                "deltas": d_st,
            })

    within_eval = evaluate_g6_within_from_strata(strata_rows=strata_rows, total_deltas=deltas_dict)

    # 3. LOSO (drop each D10 symbol) details (exact parity with V2 cal_engine.py:881-905)
    loso_drops: Dict[str, Dict[str, Any]] = {}
    for drop_s, sym_name in enumerate(D10_SYMBOLS):
        d_acc = np.zeros(4, dtype=np.float64)
        valid_loso = True
        by_yr_drop: Dict[str, Dict[str, float]] = {}
        for yi, yr in enumerate(OUTER_VAL_YEARS):
            _, yp_ord0, _, sym_ord0 = presorted_yr_arm[(yi, "M0")]
            keep_s = sym_ord0 != drop_s
            n_pos_s = int(np.sum(yp_ord0 & keep_s))
            n_tot_s = int(np.sum(keep_s))
            if n_pos_s == 0 or n_pos_s == n_tot_s:
                valid_loso = False
                break
            aucs_loc: Dict[str, float] = {}
            for arm in MODEL_ARM_NAMES:
                so, ypo, wo, syo = presorted_yr_arm[(yi, arm)]
                w_masked = np.where(syo != drop_s, wo, 0.0)
                aucs_loc[arm] = float(v2._weighted_auc_from_presorted(so, ypo, w_masked))
            by_yr_drop[f"val_{yr}"] = {}
            for ci, (cand, base) in enumerate(COMP_PAIRS):
                dy = aucs_loc[cand] - aucs_loc[base]
                d_acc[ci] += 0.25 * dy
                by_yr_drop[f"val_{yr}"][FOUR_COMP_NAMES[ci]] = round(dy, 12)
        loso_drops[sym_name] = {
            "dropped_symbol": sym_name,
            "valid": valid_loso,
            "deltas": {ck: round(float(d_acc[ci]), 12) for ci, ck in enumerate(FOUR_COMP_NAMES)} if valid_loso else None,
            "by_year": by_yr_drop if valid_loso else None,
        }

    loso_eval = evaluate_g7_loso_from_drops(drops_by_symbol=loso_drops, total_deltas=deltas_dict)

    # 4. B = 20,000 CR1 Hajek paired cluster resampling via frozen V2 primitives (R = 1)
    delta_batch = delta_vec.reshape(1, 4)
    z_batch = z_mat.reshape(1, outer_n, 4)
    y_outer_batch = np.asarray(y_outer, dtype=np.float64).reshape(outer_n, 1)

    q_025_idx = max(0, int(math.floor(0.025 * B)) - 1)
    q_975_idx = int(math.ceil((1.0 - 0.025) * B)) - 1
    q_9875_idx = int(math.ceil((1.0 - 0.0125) * B)) - 1

    cluster_schemes_out: Dict[str, Dict[str, Any]] = {}
    for sc_name in ALL_CLUSTER_SCHEMES:
        cid_arr, G = cluster_ids_map[sc_name]
        seed_u64 = int(seed_fn(sc_name))
        E_star_3d, se_arr, valid_mask, _ = v2.hajek_delong_e_star_for_scheme(
            z_batch=z_batch,
            cid_arr=cid_arr,
            G=G,
            B=B,
            seed_u64=seed_u64,
            y_outer_batch=y_outer_batch,
            outer_w=outer_w,
            outer_slices=outer_slices,
        )
        vm = valid_mask[:, 0]
        Bv = int(np.sum(vm))
        vsh = float(Bv) / float(B)
        Er = E_star_3d[vm, 0, :]  # (Bv, 4)
        p_vals = (1.0 + np.sum(Er >= delta_vec[None, :], axis=0)) / float(1 + Bv)
        if Bv == B:
            i025, i975, i9875 = q_025_idx, q_975_idx, q_9875_idx
        else:
            i025 = max(0, int(math.floor(0.025 * Bv)) - 1)
            i975 = min(Bv - 1, int(math.ceil((1.0 - 0.025) * Bv)) - 1)
            i9875 = min(Bv - 1, int(math.ceil((1.0 - 0.0125) * Bv)) - 1)
        part = np.partition(Er, (i025, i975, i9875), axis=0)
        q025, q975, q9875 = part[i025], part[i975], part[i9875]

        by_comp: Dict[str, Any] = {}
        for ci, ck in enumerate(FOUR_COMP_NAMES):
            dv = float(delta_vec[ci])
            by_comp[ck] = {
                "delta": round(dv, 12),
                "se_cr1": round(float(se_arr[0, ci]), 12),
                "p_one_sided": round(float(p_vals[ci]), 12),
                "lcb_025": round(float(dv - q975[ci]), 12),
                "lcb_0125": round(float(dv - q9875[ci]), 12),
                "ci95_lo": round(float(dv - q975[ci]), 12),
                "ci95_hi": round(float(dv - q025[ci]), 12),
            }
        cluster_schemes_out[sc_name] = {
            "G": int(G),
            "df": int(G - 1),
            "B_requested": int(B),
            "B_valid": Bv,
            "valid_share": round(vsh, 8),
            "seed_u64": seed_u64,
            "by_comparison": by_comp,
        }

    # 5. Bottom-up G0..G7 across all 3 sync schemes (5d, 10d, 30d)
    g0_eval = evaluate_g0_support(g0_per_fold_counts)
    auc_by_fold_r = {fk: {arm: round(v, 12) for arm, v in d.items()} for fk, d in auc_by_fold.items()}
    brier_by_fold_r = {fk: {arm: round(v, 12) for arm, v in d.items()} for fk, d in brier_by_fold.items()}

    sync_evals: Dict[str, Dict[str, Any]] = {}
    for sync_key in ALL_SYNC_SCHEMES:
        sync_evals[sync_key] = evaluate_all_8_gates_for_sync(
            sync_scheme=sync_key,
            g0_eval=g0_eval,
            auc_by_fold=auc_by_fold_r,
            brier_by_fold=brier_by_fold_r,
            cluster_schemes=cluster_schemes_out,
            within_eval=within_eval,
            loso_eval=loso_eval,
        )

    return {
        "g0_eval": g0_eval,
        "auc_by_fold": auc_by_fold_r,
        "brier_by_fold": brier_by_fold_r,
        "deltas": {ck: round(float(delta_vec[ci]), 12) for ci, ck in enumerate(FOUR_COMP_NAMES)},
        "deltas_by_fold": {
            ck: {f"val_{yr}": round(float(delta_by_yr_mat[yi, ci]), 12) for yi, yr in enumerate(OUTER_VAL_YEARS)}
            for ci, ck in enumerate(FOUR_COMP_NAMES)
        },
        "cluster_schemes": cluster_schemes_out,
        "sync_evals": sync_evals,
        "within_strata_rows": strata_rows,
        "within_eval": within_eval,
        "loso_drops": loso_drops,
        "loso_eval": loso_eval,
    }


def _safe_quantiles(vals: Sequence[float], qs: Sequence[float] = (0.25, 0.50, 0.75, 0.90, 0.95)) -> Dict[str, Optional[float]]:
    import numpy as np

    if not vals:
        return {f"p{int(round(q * 100)):02d}": None for q in qs}
    arr = np.asarray(vals, dtype=np.float64)
    return {f"p{int(round(q * 100)):02d}": round(float(np.quantile(arr, q)), 8) for q in qs}


def compute_all_five_diagnostics(
    *,
    repo_root: Path,
    outer_meta: Sequence[Dict[str, Any]],  # len == outer_n: sample_id, causal_wave_key, symbol, direction_sign, symbol_decision_bar_idx, year, weight
    outer_probs: Dict[str, Any],           # arm -> np.ndarray(outer_n)
    outer_alarms: Dict[str, Dict[str, Any]],  # arm -> q_key -> bool np.ndarray(outer_n)
    alarm_thresholds_by_yr_arm: Dict[int, Dict[str, Dict[str, float]]],
    platt_fallback_count_by_arm: Dict[str, int],
    fp_records: Sequence[Dict[str, Any]],  # len == outer_n, aligned with outer_meta
    brier_by_fold: Dict[str, Dict[str, float]],
) -> Dict[str, Any]:
    """Compute ALL 5 non-voting diagnostic profiles (§11.1-§11.4, §12) with ZERO model retrain."""
    import numpy as np

    v2 = load_frozen_v2_modules(repo_root)["cal_engine"]
    n = len(outer_meta)
    y_clean = np.array([1.0 if r["outcome"] == "CLEAN_ADVANCE" else 0.0 for r in fp_records], dtype=np.float64)
    outcomes = [str(r["outcome"]) for r in fp_records]
    hit_js = [r["hit_bar_j"] for r in fp_records]
    prehit_lo = [r["prehit_mae_lower_atr"] for r in fp_records]
    prehit_hi = [r["prehit_mae_upper_atr"] for r in fp_records]
    path_mae = [r["path_mae_atr"] for r in fp_records]
    waves = [str(m["causal_wave_key"]) for m in outer_meta]
    syms = [str(m["symbol"]) for m in outer_meta]
    dirs = [int(m["direction_sign"]) for m in outer_meta]
    yrs = [int(m["year"]) for m in outer_meta]
    bar_idxs = [int(m["symbol_decision_bar_idx"]) for m in outer_meta]
    w_arr = np.array([float(m["weight"]) for m in outer_meta], dtype=np.float64)

    # --- Profile 1: Calibration Diagnostic (§11.1) ---
    mean_brier = {arm: sum(float(brier_by_fold[f"val_{yr}"][arm]) for yr in OUTER_VAL_YEARS) / 4.0 for arm in MODEL_ARM_NAMES}
    cal_by_arm: Dict[str, Any] = {}
    for arm in MODEL_ARM_NAMES:
        p = np.asarray(outer_probs[arm], dtype=np.float64)
        bs_m0 = mean_brier["M0"]
        bs_un = mean_brier["M1_unordered"]
        bss_m0 = (1.0 - mean_brier[arm] / bs_m0) if bs_m0 > 0.0 else 0.0
        bss_un = (1.0 - mean_brier[arm] / bs_un) if bs_un > 0.0 else 0.0

        # 10-decile reliability table (pre-registered fixed decile bins [0.0..1.0], preserving empty bins!)
        deciles: List[Dict[str, Any]] = []
        for bi in range(10):
            lo_e = bi / 10.0
            hi_e = (bi + 1) / 10.0
            if bi < 9:
                m_bin = (p >= lo_e) & (p < hi_e)
            else:
                m_bin = (p >= lo_e) & (p <= 1.0 + 1e-12)
            idx_b = np.flatnonzero(m_bin)
            cnt_b = int(len(idx_b))
            if cnt_b == 0:
                deciles.append({
                    "bin_idx": bi, "range": [round(lo_e, 2), round(hi_e, 2)],
                    "n_events": 0, "unique_waves": 0,
                    "mean_pred_prob": None, "observed_clean_rate_evt": None, "observed_clean_rate_wave": None,
                })
            else:
                wb = w_arr[idx_b]
                wsum = float(np.sum(wb))
                deciles.append({
                    "bin_idx": bi, "range": [round(lo_e, 2), round(hi_e, 2)],
                    "n_events": cnt_b,
                    "unique_waves": len({waves[i] for i in idx_b.tolist()}),
                    "mean_pred_prob": round(float(np.sum(wb * p[idx_b]) / wsum), 8),
                    "observed_clean_rate_evt": round(float(np.mean(y_clean[idx_b])), 8),
                    "observed_clean_rate_wave": round(float(np.sum(wb * y_clean[idx_b]) / wsum), 8),
                })

        # Read-only Scorer-only weighted Cox calibration intercept & slope (clip to [1e-6, 1-1e-6])
        p_clip = np.clip(p, 1e-6, 1.0 - 1e-6)
        logit_p = np.log(p_clip / (1.0 - p_clip))
        if float(np.std(logit_p)) > 1e-12:
            X_cox = np.column_stack([np.ones(n, dtype=np.float64), logit_p])
            beta_cox = v2.fit_logreg_l2_newton_cholesky(X_cox, y_clean, w_arr, c_val=1e9, tol=1e-9, max_iters=40)
            cox_int = round(float(beta_cox[0]), 8)
            cox_slp = round(float(beta_cox[1]), 8)
            cox_ok = bool(math.isfinite(cox_int) and math.isfinite(cox_slp))
        else:
            cox_int, cox_slp, cox_ok = None, None, False

        cal_by_arm[arm] = {
            "mean_4fold_brier": round(mean_brier[arm], 12),
            "brier_by_fold": {f"val_{yr}": round(float(brier_by_fold[f"val_{yr}"][arm]), 12) for yr in OUTER_VAL_YEARS},
            "bss_vs_M0": round(bss_m0, 8),
            "bss_vs_M1_unordered": round(bss_un, 8),
            "platt_fallback_count": int(platt_fallback_count_by_arm[arm]),
            "decile_reliability": deciles,
            "readonly_cox_calibration": {
                "intercept": cox_int,
                "slope": cox_slp,
                "converged": cox_ok,
                "clip_eps": 1e-6,
                "readonly_never_written_back": True,
            },
        }

    calibration_diag = {
        "schema_version": "D13_L2_STEP3A_CALIBRATION_DIAGNOSTIC_V1",
        "tag": "DIAGNOSTIC_NON_VOTING",
        "g2_formal_promotion": "NOT_AUTHORIZED",
        "by_arm": cal_by_arm,
    }

    # --- Helper for subset summary ---
    def _subset_metrics(idxs: Sequence[int]) -> Dict[str, Any]:
        cnt = len(idxs)
        if cnt == 0:
            return {
                "n_events": 0, "unique_waves": 0,
                "clean_count": 0, "clean_rate_evt": None, "clean_rate_wave": None,
                "breakdown_rate_evt": None, "ambiguous_rate_evt": None, "unresolved_rate_evt": None,
                "fast_le4_clean_rate_evt": None,
            }
        w_sub = np.array([w_arr[i] for i in idxs], dtype=np.float64)
        y_sub = np.array([y_clean[i] for i in idxs], dtype=np.float64)
        wsum = float(np.sum(w_sub))
        c_cnt = sum(1 for i in idxs if outcomes[i] == "CLEAN_ADVANCE")
        b_cnt = sum(1 for i in idxs if outcomes[i] == "EARLY_BREAKDOWN")
        a_cnt = sum(1 for i in idxs if outcomes[i] == "AMBIGUOUS_SAME_BAR")
        u_cnt = sum(1 for i in idxs if outcomes[i] == "UNRESOLVED_DRIFT")
        f4_cnt = sum(1 for i in idxs if outcomes[i] == "CLEAN_ADVANCE" and hit_js[i] is not None and int(hit_js[i]) <= 4)
        return {
            "n_events": cnt,
            "unique_waves": len({waves[i] for i in idxs}),
            "clean_count": c_cnt,
            "clean_rate_evt": round(float(c_cnt) / float(cnt), 8),
            "clean_rate_wave": round(float(np.sum(w_sub * y_sub) / wsum), 8),
            "breakdown_rate_evt": round(float(b_cnt) / float(cnt), 8),
            "ambiguous_rate_evt": round(float(a_cnt) / float(cnt), 8),
            "unresolved_rate_evt": round(float(u_cnt) / float(cnt), 8),
            "fast_le4_clean_rate_evt": round(float(f4_cnt) / float(cnt), 8),
        }

    def _h8_cooldown_count(idxs: Sequence[int]) -> int:
        by_sym: Dict[str, List[int]] = {}
        for i in idxs:
            by_sym.setdefault(syms[i], []).append(bar_idxs[i])
        kept = 0
        for b_list in by_sym.values():
            b_sorted = sorted(b_list)
            last_acc = -999999999
            for b_cur in b_sorted:
                if b_cur >= last_acc + HORIZON_BARS:
                    kept += 1
                    last_acc = b_cur
        return kept

    all_idxs = list(range(n))
    pool_m = _subset_metrics(all_idxs)

    # --- Profile 2: Equal Alarm Budget (§11.2) ---
    alarm_by_q: Dict[str, Any] = {}
    for q in ALL_ALARM_BUDGETS:
        qk = f"q{int(round(q * 100)):02d}"
        arms_q: Dict[str, Any] = {}
        # Compute per-arm first
        arm_raw_m: Dict[str, Dict[str, Any]] = {}
        for arm in MODEL_ARM_NAMES:
            amask = np.asarray(outer_alarms[arm][qk], dtype=bool)
            a_idxs = np.flatnonzero(amask).tolist()
            m_all = _subset_metrics(a_idxs)
            arm_raw_m[arm] = m_all

            # Tie-stacking at boundary threshold per year
            tie_at_thr = 0
            for yr in OUTER_VAL_YEARS:
                thr_y = float(alarm_thresholds_by_yr_arm[yr][arm][qk])
                for i in a_idxs:
                    if yrs[i] == yr and abs(float(outer_probs[arm][i]) - thr_y) <= 1e-15:
                        tie_at_thr += 1

            # Cooldown check on L4_COMMON_AGE4
            after_cd = _h8_cooldown_count(a_idxs)

            # Splits: direction, year, symbol
            by_dir = {
                "long": _subset_metrics([i for i in a_idxs if dirs[i] == 1]),
                "short": _subset_metrics([i for i in a_idxs if dirs[i] == -1]),
            }
            by_yr = {
                f"val_{yr}": _subset_metrics([i for i in a_idxs if yrs[i] == yr])
                for yr in OUTER_VAL_YEARS
            }
            by_sym = {
                sym: _subset_metrics([i for i in a_idxs if syms[i] == sym])
                for sym in D10_SYMBOLS
            }
            arms_q[arm] = {
                "frozen_thresholds_by_fold": {f"val_{yr}": alarm_thresholds_by_yr_arm[yr][arm][qk] for yr in OUTER_VAL_YEARS},
                "actual_alarm_count": m_all["n_events"],
                "actual_alarm_rate": round(float(m_all["n_events"]) / float(n), 8),
                "h8_cooldown_after_count": after_cd,
                "h8_cooldown_dropped_count": m_all["n_events"] - after_cd,
                "boundary_tie_stacked_count": tie_at_thr,
                "metrics": m_all,
                "by_direction": by_dir,
                "by_year": by_yr,
                "by_symbol": by_sym,
            }

        # Add lifts vs pool, M0, M1_unordered
        p_rate_e = pool_m["clean_rate_evt"]
        p_rate_w = pool_m["clean_rate_wave"]
        m0_e, m0_w = arm_raw_m["M0"]["clean_rate_evt"], arm_raw_m["M0"]["clean_rate_wave"]
        un_e, un_w = arm_raw_m["M1_unordered"]["clean_rate_evt"], arm_raw_m["M1_unordered"]["clean_rate_wave"]
        for arm in MODEL_ARM_NAMES:
            ae = arm_raw_m[arm]["clean_rate_evt"]
            aw = arm_raw_m[arm]["clean_rate_wave"]
            arms_q[arm]["lift"] = {
                "vs_pool_evt": round(ae - p_rate_e, 8) if (ae is not None and p_rate_e is not None) else None,
                "vs_pool_wave": round(aw - p_rate_w, 8) if (aw is not None and p_rate_w is not None) else None,
                "vs_M0_evt": round(ae - m0_e, 8) if (ae is not None and m0_e is not None) else None,
                "vs_M0_wave": round(aw - m0_w, 8) if (aw is not None and m0_w is not None) else None,
                "vs_M1_unordered_evt": round(ae - un_e, 8) if (ae is not None and un_e is not None) else None,
                "vs_M1_unordered_wave": round(aw - un_w, 8) if (aw is not None and un_w is not None) else None,
            }
        alarm_by_q[qk] = {
            "target_budget_q": q,
            "is_primary_budget": abs(q - PRIMARY_ALARM_BUDGET) < 1e-12,
            "common_pool_100pct": pool_m,
            "by_arm": arms_q,
        }

    alarm_diag = {
        "schema_version": "D13_L2_STEP3A_ALARM_BUDGET_DIAGNOSTIC_V1",
        "tag": "DIAGNOSTIC_NON_VOTING",
        "g2_formal_promotion": "NOT_AUTHORIZED",
        "l1_full_real_y_touched": False,
        "by_budget": alarm_by_q,
    }

    # --- Profile 3: Ignition Speed T_+ in {1..8} (§11.3) ---
    def _ignition_profile(idxs: Sequence[int]) -> Dict[str, Any]:
        n_al = len(idxs)
        clean_js = [int(hit_js[i]) for i in idxs if outcomes[i] == "CLEAN_ADVANCE" and hit_js[i] is not None]
        n_cl = len(clean_js)
        per_bar = {str(j): sum(1 for x in clean_js if x == j) for j in range(1, HORIZON_BARS + 1)}
        cum_over_alarm = {}
        cum_over_clean = {}
        running = 0
        for j in range(1, HORIZON_BARS + 1):
            running += per_bar[str(j)]
            cum_over_alarm[f"le_{j}"] = round(float(running) / float(n_al), 8) if n_al > 0 else None
            cum_over_clean[f"le_{j}"] = round(float(running) / float(n_cl), 8) if n_cl > 0 else None
        return {
            "n_alarm": n_al,
            "n_clean": n_cl,
            "per_bar_clean_counts": per_bar,
            "cum_P_T_le_j_and_CLEAN_given_Alarm": cum_over_alarm,
            "cum_P_T_le_j_given_CLEAN_and_Alarm": cum_over_clean,
            "key_horizons_j1_j2_j4_j8_given_Alarm": {k: cum_over_alarm[k] for k in ("le_1", "le_2", "le_4", "le_8")},
            "key_horizons_j1_j2_j4_j8_given_CLEAN": {k: cum_over_clean[k] for k in ("le_1", "le_2", "le_4", "le_8")},
            "clean_T_plus_quantiles": _safe_quantiles([float(x) for x in clean_js]),
            "clean_T_plus_mean": round(sum(clean_js) / float(n_cl), 6) if n_cl > 0 else None,
        }

    ign_by_q: Dict[str, Any] = {}
    for q in ALL_ALARM_BUDGETS:
        qk = f"q{int(round(q * 100)):02d}"
        ign_by_q[qk] = {
            "common_pool_100pct": _ignition_profile(all_idxs),
            "by_arm": {
                arm: _ignition_profile(np.flatnonzero(outer_alarms[arm][qk]).tolist())
                for arm in MODEL_ARM_NAMES
            },
        }
    ignition_diag = {
        "schema_version": "D13_L2_STEP3A_IGNITION_TIME_DIAGNOSTIC_V1",
        "tag": "DIAGNOSTIC_NON_VOTING",
        "g2_formal_promotion": "NOT_AUTHORIZED",
        "dual_denominator_required": True,
        "by_budget": ign_by_q,
    }

    # --- Profile 4: Pre-Hit MAE Interval & Full-Alarm Path MAE (§11.4) ---
    def _mae_profile(idxs: Sequence[int]) -> Dict[str, Any]:
        cl_lo = [float(prehit_lo[i]) for i in idxs if outcomes[i] == "CLEAN_ADVANCE" and prehit_lo[i] is not None]
        cl_hi = [float(prehit_hi[i]) for i in idxs if outcomes[i] == "CLEAN_ADVANCE" and prehit_hi[i] is not None]
        all_p = [float(path_mae[i]) for i in idxs if path_mae[i] is not None]
        return {
            "n_alarm": len(idxs),
            "n_clean": len(cl_lo),
            "clean_prehit_mae_strict_prior_lower_quantiles": _safe_quantiles(cl_lo),
            "clean_prehit_mae_incl_hit_bar_upper_quantiles": _safe_quantiles(cl_hi),
            "all_alarm_path_mae_to_first_touch_or_h8_quantiles": _safe_quantiles(all_p),
        }

    mae_by_q: Dict[str, Any] = {}
    for q in ALL_ALARM_BUDGETS:
        qk = f"q{int(round(q * 100)):02d}"
        mae_by_q[qk] = {
            "common_pool_100pct": _mae_profile(all_idxs),
            "by_arm": {
                arm: _mae_profile(np.flatnonzero(outer_alarms[arm][qk]).tolist())
                for arm in MODEL_ARM_NAMES
            },
        }
    mae_diag = {
        "schema_version": "D13_L2_STEP3A_INITIAL_MAE_DIAGNOSTIC_V1",
        "tag": "DIAGNOSTIC_NON_VOTING",
        "g2_formal_promotion": "NOT_AUTHORIZED",
        "no_stop_or_exit_derivation_authorized": True,
        "by_budget": mae_by_q,
    }

    # --- Profile 5: Ordered vs Unordered Disagreement 2x2 at q=0.20 (§12) ---
    un_q20 = np.asarray(outer_alarms["M1_unordered"]["q20"], dtype=bool)
    disagreement_by_slot: Dict[str, Any] = {}
    for slot_id, arm in (("S1", "M1_L2_01"), ("S2", "M1_L2_02")):
        ord_q20 = np.asarray(outer_alarms[arm]["q20"], dtype=bool)
        cells_idx = {
            "BothAlarm": np.flatnonzero(ord_q20 & un_q20).tolist(),
            "OrderedOnly": np.flatnonzero(ord_q20 & (~un_q20)).tolist(),
            "UnorderedOnly": np.flatnonzero((~ord_q20) & un_q20).tolist(),
            "NeitherAlarm": np.flatnonzero((~ord_q20) & (~un_q20)).tolist(),
        }
        assert sum(len(v) for v in cells_idx.values()) == n
        cells_out: Dict[str, Any] = {}
        for cname, cidxs in cells_idx.items():
            cm = _subset_metrics(cidxs)
            cl_lo = [float(prehit_lo[i]) for i in cidxs if outcomes[i] == "CLEAN_ADVANCE" and prehit_lo[i] is not None]
            cl_hi = [float(prehit_hi[i]) for i in cidxs if outcomes[i] == "CLEAN_ADVANCE" and prehit_hi[i] is not None]
            cells_out[cname] = {
                **cm,
                "clean_prehit_mae_lower_quantiles": _safe_quantiles(cl_lo),
                "clean_prehit_mae_upper_quantiles": _safe_quantiles(cl_hi),
            }
        oo_r = cells_out["OrderedOnly"]["clean_rate_evt"]
        uo_r = cells_out["UnorderedOnly"]["clean_rate_evt"]
        disagreement_by_slot[slot_id] = {
            "ordered_arm": arm,
            "baseline_arm": "M1_unordered",
            "alarm_budget_q": PRIMARY_ALARM_BUDGET,
            "total_events_conserved": n,
            "cells": cells_out,
            "ordered_only_minus_unordered_only_clean_rate_evt": (
                round(oo_r - uo_r, 8) if (oo_r is not None and uo_r is not None) else None
            ),
        }

    ordered_disagreement = {
        "schema_version": "D13_L2_STEP3A_ORDERED_DISAGREEMENT_V1",
        "tag": "DIAGNOSTIC_NON_VOTING",
        "g2_formal_promotion": "NOT_AUTHORIZED",
        "zero_significance_voting": True,
        "by_slot": disagreement_by_slot,
    }

    return {
        "calibration_diagnostic": calibration_diag,
        "alarm_budget_diagnostic": alarm_diag,
        "ignition_time_diagnostic": ignition_diag,
        "initial_mae_diagnostic": mae_diag,
        "ordered_disagreement": ordered_disagreement,
    }


def run_stage_a_engine_parity_check(
    *,
    repo_root: Path,
    dataset_bundle: Dict[str, Any],
    protocol_hash: str,
) -> Dict[str, Any]:
    """§4 A05: Verify staged Predictor + Scorer adapter matches unmodified V2 cal_engine.py
    to <= 1e-12 continuous error and 0 discrete/boolean differences across R=3 deterministic synthetic fixtures
    (including explicit Platt fallback branch!). ZERO real labels touched!
    """
    import numpy as np

    v2 = load_frozen_v2_modules(repo_root)["cal_engine"]
    n_l4 = int(dataset_bundle["X_l4_67"].shape[0])
    X_l4_67 = dataset_bundle["X_l4_67"]
    folds = dataset_bundle["folds_data"]
    outer_idx = dataset_bundle["outer_idx"]
    outer_w = dataset_bundle["outer_w"]
    outer_sym = dataset_bundle["outer_sym_id"]
    outer_yr = dataset_bundle["outer_fold_year"]
    cluster_ids = dataset_bundle["cluster_ids_wave_anchor"]

    # Build V2 cache (with empty L1 arrays so eval_l1_and_arm=False formal L4 path never touches L1!)
    v2_bundle = dict(dataset_bundle)
    v2_bundle["X_l1_outer_67"] = np.empty((0, 67), dtype=np.float64)
    v2_bundle["l1_out_years"] = np.empty(0, dtype=np.int64)
    v2_bundle["l1_out_syms"] = np.empty(0, dtype=np.int64)
    v2_bundle["l1_out_bar_idx"] = np.empty(0, dtype=np.int64)
    v2_bundle["l1_out_cts"] = np.empty(0, dtype=np.int64)
    v2_bundle["l1_out_sub_inv"] = np.empty(0, dtype=np.int32)
    v2_bundle["l1_out_n_subopps"] = 0
    v2_bundle["l1_out_eq_weights"] = np.empty(0, dtype=np.float64)
    cache = v2.build_prefix_cache(v2_bundle)
    outer_slices = cache["outer_slices"]

    # Construct 3 deterministic synthetic label vectors (R=3):
    # r=0: normal 35% signal on S1 & S2
    # r=1: normal 22% weak signal
    # r=2: inverted inner OOF labels relative to train to trigger Platt fallback (a <= 0)!
    Y_synth = np.empty((n_l4, 3), dtype=np.float64)
    for r_idx, name in enumerate(("PARITY_R0", "PARITY_R1", "PARITY_R2")):
        u64 = derive_step3a_seed_u64(protocol_hash=protocol_hash, stream_group="STAGE_A_PARITY", scheme_name=name)
        rng = np.random.default_rng(u64)
        lin = 0.25 * X_l4_67[:, 0] + 0.15 * X_l4_67[:, 59] - 0.15 * X_l4_67[:, 63]
        if r_idx == 0:
            p = 1.0 / (1.0 + np.exp(-(-0.6 + lin)))
            Y_synth[:, r_idx] = (rng.random(n_l4) < p).astype(np.float64)
        elif r_idx == 1:
            p = 1.0 / (1.0 + np.exp(-(-1.25 + 0.4 * lin)))
            Y_synth[:, r_idx] = (rng.random(n_l4) < p).astype(np.float64)
        else:
            # Flip 2018-2019 signs strongly opposite to 2016-2017 to force Platt slope a <= 0 fallback!
            l4_years = dataset_bundle["l4_years"]
            score_tr = 1.2 * X_l4_67[:, 0] + 0.8 * X_l4_67[:, 1]
            p_tr = 1.0 / (1.0 + np.exp(-(-0.4 + score_tr)))
            p_in = 1.0 / (1.0 + np.exp(-(-0.4 - 2.0 * score_tr)))
            p_vec = np.where((l4_years == 2018) | (l4_years == 2019), p_in, p_tr)
            Y_synth[:, r_idx] = (rng.random(n_l4) < p_vec).astype(np.float64)

    B_parity = 2000  # Exact bootstrap parity check; formal Stage B uses B=20,000
    seed_fn_parity = lambda sc: derive_step3a_seed_u64(protocol_hash=protocol_hash, stream_group="STAGE_A_PARITY", scheme_name=sc)

    # Reference V2 batch run (1 rep at a time so H_avg_init matches R=1 exact path!)
    fixture_reports: List[Dict[str, Any]] = []
    max_prob_diff = 0.0
    max_delta_diff = 0.0
    max_se_diff = 0.0
    max_p_diff = 0.0
    max_lcb_diff = 0.0
    total_discrete_diffs = 0
    total_platt_fallbacks = 0

    for r_idx in range(3):
        y_col = Y_synth[:, r_idx : r_idx + 1]
        v2_fit = v2.run_batch_replicates_fit_and_scores(
            Y_l4_batch=y_col,
            Y_l1_batch=None,
            cache=cache,
            dataset_bundle=v2_bundle,
            eval_l1_and_arm=False,
            eval_g1_subgates=True,
            return_outer_probs_list=True,
        )
        v2_res = v2.cluster_resample_batch_all_schemes(
            delta_batch=v2_fit["delta_batch"],
            z_batch=v2_fit["z_batch"],
            cluster_ids_map=cluster_ids,
            seed_fn=seed_fn_parity,
            B=B_parity,
            y_outer_batch=y_col[outer_idx],
            outer_w=outer_w,
            outer_slices=outer_slices,
        )

        # Now run our STAGED fold-by-fold Predictor + Scorer adapter
        sealed_logits: Dict[Tuple[int, str], Any] = {}
        released_y_by_yr: Dict[int, Any] = {}
        released_w_by_yr: Dict[int, Any] = {}
        outer_probs_staged: Dict[str, Any] = {arm: np.empty(len(outer_idx), dtype=np.float64) for arm in MODEL_ARM_NAMES}
        fb_cnt = 0

        for yr in ALL_VAL_YEARS:
            tr_idx = folds[yr]["train_idx"]
            va_idx = folds[yr]["val_idx"]
            w_tr = folds[yr]["w_train"]
            w_va = folds[yr]["w_val"]
            pr = fit_and_predict_single_fold(
                repo_root=repo_root,
                val_yr=yr,
                X_tr_67=X_l4_67[tr_idx],
                w_tr=w_tr,
                y_tr=y_col[tr_idx, 0],
                X_va_67=X_l4_67[va_idx],
                prior_oof_logits_by_yr_arm=sealed_logits if yr >= 2020 else None,
                prior_oof_y_by_yr=released_y_by_yr if yr >= 2020 else None,
                prior_oof_w_by_yr=released_w_by_yr if yr >= 2020 else None,
            )
            for arm in MODEL_ARM_NAMES:
                sealed_logits[(yr, arm)] = pr["val_logits_all_c"][arm]
            if yr >= 2020:
                lo, hi = outer_slices[yr]
                for arm in MODEL_ARM_NAMES:
                    outer_probs_staged[arm][lo:hi] = pr["val_probs_by_arm"][arm]
                    if pr["fallback_status_by_arm"][arm]:
                        fb_cnt += 1
            # Release validation labels strictly AFTER prediction seal!
            released_y_by_yr[yr] = y_col[va_idx, 0]
            released_w_by_yr[yr] = w_va

        total_platt_fallbacks += fb_cnt

        # Build G0 counts
        g0_counts: Dict[str, Dict[str, Any]] = {}
        for yr in OUTER_VAL_YEARS:
            tr_i = folds[yr]["train_idx"]
            va_i = folds[yr]["val_idx"]
            p_tr = int(np.sum(y_col[tr_i, 0] > 0.5))
            p_va = int(np.sum(y_col[va_i, 0] > 0.5))
            g0_counts[f"val_{yr}"] = {
                "n_train": int(len(tr_i)),
                "pos_train": p_tr,
                "neg_train": int(len(tr_i)) - p_tr,
                "n_val": int(len(va_i)),
                "pos_val": p_va,
                "neg_val": int(len(va_i)) - p_va,
                "unique_val_waves": int(dataset_bundle["fold_anchors"][f"val_{yr}"]["val_unique_waves"]),
                "train_sym5d_G": int(dataset_bundle["fold_anchors"][f"val_{yr}"]["train_prefix_sym_5d_G"]),
                "val_sym5d_G": int(dataset_bundle["fold_anchors"][f"val_{yr}"]["val_sym_5d_G"]),
            }

        staged_score = score_sealed_outer_predictions(
            repo_root=repo_root,
            outer_probs=outer_probs_staged,
            y_outer=y_col[outer_idx, 0],
            outer_w=outer_w,
            outer_slices=outer_slices,
            outer_sym_id=outer_sym,
            outer_fold_year=outer_yr,
            cluster_ids_map=cluster_ids,
            g0_per_fold_counts=g0_counts,
            seed_fn=seed_fn_parity,
            B=B_parity,
        )

        # Compare continuous values
        f_prob = max(
            float(np.max(np.abs(outer_probs_staged[arm] - v2_fit["outer_probs_list"][0][arm])))
            for arm in MODEL_ARM_NAMES
        )
        f_delta = max(
            abs(staged_score["deltas"][ck] - float(v2_fit["delta_batch"][0, ci]))
            for ci, ck in enumerate(FOUR_COMP_NAMES)
        )
        f_se = 0.0
        f_p = 0.0
        f_lcb = 0.0
        for sc_name in ALL_CLUSTER_SCHEMES:
            for ci, ck in enumerate(FOUR_COMP_NAMES):
                bc = staged_score["cluster_schemes"][sc_name]["by_comparison"][ck]
                f_se = max(f_se, abs(bc["se_cr1"] - float(v2_res["per_scheme_se"][sc_name][0, ci])))
                f_p = max(f_p, abs(bc["p_one_sided"] - float(v2_res["per_scheme_p"][sc_name][0, ci])))
                f_lcb = max(f_lcb, abs(bc["lcb_025"] - float(v2_res["per_scheme_lcb_025"][sc_name][0, ci])))

        # Compare ALL discrete booleans across 3 sync schemes x 2 slots x 8 gates
        f_disc = 0
        if fb_cnt != int(v2_fit["platt_fallbacks"]):
            f_disc += 1
        for sync_key in ALL_SYNC_SCHEMES:
            tr_v2 = v2_res["triplets"][sync_key]
            sl_st = staged_score["sync_evals"][sync_key]["slots"]
            for s_idx, slot_id in enumerate(("S1", "S2")):
                c0, c1 = (0, 1) if s_idx == 0 else (2, 3)
                v2_gates = {
                    "G0_SUPPORT": bool(v2_fit["support_ok"][0]),
                    "G1_NOMINAL_HOLM": bool(tr_v2[f"nom_s{s_idx + 1}"][0]),
                    "G2_EFFECT_DELTA": bool(v2_fit["delta_ok"][0, c0] and v2_fit["delta_ok"][0, c1]),
                    "G3_SLOT_SIM_LCB025": bool(tr_v2[f"lcb_025_ok_s{s_idx + 1}"][0]),
                    "G4_BRIER": bool(v2_fit["brier_ok"][0, c0] and v2_fit["brier_ok"][0, c1]),
                    "G5_YEARLY": bool(v2_fit["yearly_ok"][0, c0] and v2_fit["yearly_ok"][0, c1]),
                    "G6_WITHIN": bool(v2_fit["within_ok"][0, c0] and v2_fit["within_ok"][0, c1]),
                    "G7_LOSO": bool(v2_fit["loso_ok"][0, c0] and v2_fit["loso_ok"][0, c1]),
                }
                for gn, v2_b in v2_gates.items():
                    if bool(sl_st[slot_id]["gates"][gn]) != v2_b:
                        f_disc += 1

        max_prob_diff = max(max_prob_diff, f_prob)
        max_delta_diff = max(max_delta_diff, f_delta)
        max_se_diff = max(max_se_diff, f_se)
        max_p_diff = max(max_p_diff, f_p)
        max_lcb_diff = max(max_lcb_diff, f_lcb)
        total_discrete_diffs += f_disc

        fixture_reports.append({
            "fixture_id": f"PARITY_R{r_idx}",
            "platt_fallbacks": fb_cnt,
            "v2_platt_fallbacks": int(v2_fit["platt_fallbacks"]),
            "max_prob_abs_diff": round(f_prob, 15),
            "max_delta_abs_diff": round(f_delta, 15),
            "max_se_abs_diff": round(f_se, 15),
            "max_p_abs_diff": round(f_p, 15),
            "max_lcb_abs_diff": round(f_lcb, 15),
            "discrete_gate_diffs": f_disc,
        })

    max_overall = max(max_prob_diff, max_delta_diff, max_se_diff, max_p_diff, max_lcb_diff)
    passed = (max_overall <= 1e-12) and (total_discrete_diffs == 0) and (total_platt_fallbacks > 0)
    return {
        "schema_version": "D13_L2_STEP3A_ENGINE_PARITY_V1",
        "real_y_used": 0,
        "fixture_count": 3,
        "bootstrap_B_parity": B_parity,
        "platt_fallback_branch_covered": total_platt_fallbacks > 0,
        "total_platt_fallbacks_observed": total_platt_fallbacks,
        "max_prob_abs_diff": round(max_prob_diff, 15),
        "max_delta_abs_diff": round(max_delta_diff, 15),
        "max_se_abs_diff": round(max_se_diff, 15),
        "max_p_abs_diff": round(max_p_diff, 15),
        "max_lcb_abs_diff": round(max_lcb_diff, 15),
        "max_abs_diff_overall": round(max_overall, 15),
        "tol_max_abs_diff": 1e-12,
        "total_discrete_diffs": total_discrete_diffs,
        "passed": passed,
        "fixtures": fixture_reports,
    }
