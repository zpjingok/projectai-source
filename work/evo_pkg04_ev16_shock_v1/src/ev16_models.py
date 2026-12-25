"""Package 04 / EV16 arm designs, shock-subset wave weights, and purged walk-forward fit/predict.

Reuses the frozen U20 solvers verbatim (`u20_models_np.py`: damped Newton-IRLS L2 logistic / multinomial,
OOF logistic calibration, OOF single temperature T in [0.5, 2.0], inner-walk-forward Brier C selection).
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

import ev16_core as ec
from u20_core import C_GRID, D10_SYMBOLS, SESSION_BUCKETS
from u20_models_np import (
    _sigmoid,
    _softmax,
    fit_l2_logistic_irls,
    fit_l2_multinomial_irls,
    fit_oof_logistic_calibrator,
    fit_oof_temperature_scaler,
    weighted_brier_binary_np,
    weighted_brier_multiclass_np,
)

N_ONEHOT = len(D10_SYMBOLS) + len(SESSION_BUCKETS)  # 14

BLOCKS: Dict[str, List[str]] = {
    "MICRO5M": list(ec.EV16_MICRO5M_COLS),
    "PRE_STRUCT": list(ec.EV16_PRE_STRUCT_COLS),
}

# (use_clock_symbol_onehots, extra_candidate_blocks)
ARMS: Dict[str, Tuple[bool, List[str]]] = {
    "B_shock": (True, []),
    "C_shock": (True, ["MICRO5M", "PRE_STRUCT"]),
    "C_shock_5m_only": (True, ["MICRO5M"]),
    "C_shock_pre_only": (True, ["PRE_STRUCT"]),
    "B_shock_no_clock": (False, []),
    "C_shock_no_clock": (False, ["MICRO5M", "PRE_STRUCT"]),
}


def year_start_ts(yr: int) -> int:
    return int(_dt.datetime(yr, 1, 1, 0, 0, 0, tzinfo=_dt.timezone.utc).timestamp())


def load_shock_model_data(pool_df: Any, shock_rows_df: Any) -> Dict[str, np.ndarray]:
    """Slice U20 pool (blinded or full) to the exact triggered shock-direction rows and attach EV16 features."""
    from u20_p1_engine import dataframe_to_model_arrays

    ru = shock_rows_df["row_uid"].to_numpy(np.int64)
    pool_sub = pool_df.set_index("row_uid").loc[ru].reset_index()
    data = dataframe_to_model_arrays(pool_sub)
    if not bool(np.array_equal(ru, data["row_uid"])):
        raise RuntimeError("row_uid alignment mismatch between U20 pool and ev16_shock_rows")
    for c in shock_rows_df.columns:
        if c == "row_uid":
            continue
        data[c] = shock_rows_df[c].to_numpy()
    # Retain extra path diagnostic columns if present in pool_sub (blinded NaN/-999 on outer in P0/P1)
    for extra_col in ("y_term_3state", "r_h32", "D8_entry", "D32", "g_gap", "h_post_open",
                      "DD8_peak", "peak_r", "peak_bar", "recovery_bar", "first_hit_bar", "bar_shock_d8"):
        if extra_col in pool_sub.columns and extra_col not in data:
            data[extra_col] = pool_sub[extra_col].to_numpy()
    data["d10_symbol_idx"] = data["sym_idx"]
    # Binary diagnostic target for D1.2 §5 EV16: D8_entry >= 1.5 (-999 if blinded/NaN)
    if "D8_entry" in data:
        d8 = data["D8_entry"].astype(np.float64)
        y_d8 = np.where(np.isfinite(d8), (d8 >= ec.SHOCK_TRIGGER_THRESHOLD).astype(np.int64), -999)
        data["y_d8_ge_1p5"] = y_d8
    return data


class ShockArmDesign:
    """Strictly causal training-fold-only standardized design matrix for EV16 shock arms.

    Handles `b_log_atr60_atr240` missingness using train-fold mean/std on valid rows ONLY +
    explicit `mask_missing_atr240` (zero fake-zero).
    """

    def __init__(self, arm: str) -> None:
        self.arm = arm
        self.use_onehots, self.blocks = ARMS[arm]
        self.mu_b = 0.0
        self.sd_b = 1.0
        self.mu_q = 0.0
        self.sd_q = 1.0
        self.mu_all: Optional[np.ndarray] = None
        self.sd_all: Optional[np.ndarray] = None

    def columns(self) -> List[str]:
        cols: List[str] = []
        if self.use_onehots:
            cols.extend(["sym_" + s for s in D10_SYMBOLS])
            cols.extend(list(SESSION_BUCKETS))
        cols.extend(list(ec.B_SHOCK_CONT_COLS))
        for b in self.blocks:
            cols.extend(BLOCKS[b])
        return cols

    def _raw(self, d: Dict[str, np.ndarray], fit: bool, w: Optional[np.ndarray]) -> np.ndarray:
        cols: List[np.ndarray] = []
        if self.use_onehots:
            for i in range(len(D10_SYMBOLS)):
                cols.append((d["sym_idx"] == i).astype(np.float64))
            for i in range(len(SESSION_BUCKETS)):
                cols.append((d["sess_idx"] == i).astype(np.float64))
        b_raw = d["b_log_atr60_atr240"]
        m240 = d["mask_missing_atr240"]
        q_raw = d["q_log_atr14_atr60"]
        vb = (m240 < 0.5) & np.isfinite(b_raw)
        vq = np.isfinite(q_raw)
        if fit:
            assert w is not None
            if np.any(vb):
                wb = w[vb]; s_ = max(float(wb.sum()), 1e-15)
                self.mu_b = float(np.dot(wb, b_raw[vb])) / s_
                v_ = float(np.dot(wb, (b_raw[vb] - self.mu_b) ** 2)) / s_
                self.sd_b = math.sqrt(v_) if v_ > 1e-24 else 1.0
            if np.any(vq):
                wq = w[vq]; s_ = max(float(wq.sum()), 1e-15)
                self.mu_q = float(np.dot(wq, q_raw[vq])) / s_
                v_ = float(np.dot(wq, (q_raw[vq] - self.mu_q) ** 2)) / s_
                self.sd_q = math.sqrt(v_) if v_ > 1e-24 else 1.0
        b_std = np.where(vb, (np.where(vb, b_raw, self.mu_b) - self.mu_b) / self.sd_b, 0.0)
        q_std = np.where(vq, (np.where(vq, q_raw, self.mu_q) - self.mu_q) / self.sd_q, 0.0)
        cols.extend([
            d["bar_shock_d8_recomp"].astype(np.float64),
            b_std,
            m240.astype(np.float64),
            q_std,
            np.where(vb, b_std * b_std, 0.0),
            np.where(vq, q_std * q_std, 0.0),
            np.where(vb & vq, b_std * q_std, 0.0),
            d["log_atr24_prev_atr60"].astype(np.float64),
        ])
        for b in self.blocks:
            for c in BLOCKS[b]:
                cols.append(np.asarray(d[c], dtype=np.float64))
        X = np.column_stack(cols)
        X = np.where(np.isfinite(X), X, 0.0)
        return X

    def fit_transform(self, d: Dict[str, np.ndarray], w: np.ndarray) -> np.ndarray:
        X = self._raw(d, True, w)
        ws = max(float(w.sum()), 1e-15)
        mu = (w @ X) / ws
        diff = X - mu[None, :]
        var = (w @ (diff * diff)) / ws
        sd = np.where(var > 1e-24, np.sqrt(var), 1.0)
        self.mu_all, self.sd_all = mu, sd
        return diff / sd[None, :]

    def transform(self, d: Dict[str, np.ndarray]) -> np.ndarray:
        assert self.mu_all is not None and self.sd_all is not None
        X = self._raw(d, False, None)
        return (X - self.mu_all[None, :]) / self.sd_all[None, :]


def shock_wave_weights(data: Dict[str, np.ndarray]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """1 / n_wave within each fixed scorable block_32 cluster on the triggered shock subset."""
    b32 = data["d10_block_32_uid"]
    close_ts = data["close_ts"]
    uniq_b, inv_b = np.unique(b32, return_inverse=True)
    nb = len(uniq_b)
    bmax = np.full(nb, -1, dtype=np.int64)
    np.maximum.at(bmax, inv_b, close_ts)
    bmin = np.full(nb, 10**18, dtype=np.int64)
    np.minimum.at(bmin, inv_b, close_ts)
    scorable = data["h32_complete_window"] & (~data["block_32_straddles_fold"])
    cnt = np.bincount(inv_b, weights=scorable.astype(np.float64), minlength=nb)
    w_all = np.where(scorable, 1.0 / np.maximum(cnt[inv_b], 1.0), 0.0)
    return w_all, scorable, bmax[inv_b], bmin[inv_b]


def weighted_quantile(vals: np.ndarray, weights: np.ndarray, q: float) -> float:
    order = np.argsort(vals, kind="mergesort")
    v = vals[order]
    w = weights[order]
    cw = np.cumsum(w)
    tot = float(cw[-1])
    if tot <= 0.0:
        return float("nan")
    idx = int(np.searchsorted(cw, q * tot, side="left"))
    idx = min(max(idx, 0), len(v) - 1)
    return float(v[idx])


def wf_fit_predict_shock(
    data: Dict[str, np.ndarray], arm: str, task: str, v_yr: int, y: np.ndarray,
    inner_start_year: int = 2018, c_grid: Sequence[float] = C_GRID,
) -> Dict[str, Any]:
    """One outer year v on the shock subset: inner walk-forward (2018..v-1) C selection by wave-weighted Brier,
    OOF temperature scaling (G2) or logistic calibration (G1), outer refit with H32+4 purge & whole-cluster
    block_32 exclusion, predict val year v. `y` must already be physically masked (-999) for year >= v.
    """
    years = data["year"]
    close_ts = data["close_ts"]
    purge = data["purge_end_ts_h32_plus4"]
    w_all, scorable, rbmax, rbmin = shock_wave_weights(data)

    def _sl(m: np.ndarray) -> Dict[str, np.ndarray]:
        return {k: v[m] for k, v in data.items() if isinstance(v, np.ndarray) and v.shape[:1] == m.shape}

    v_ts = year_start_ts(v_yr)
    tr = scorable & (close_ts < v_ts) & (purge > 0) & (purge < v_ts) & (rbmax < v_ts) & (y >= 0)
    va = scorable & (years == v_yr) & (rbmin >= v_ts)
    inner_years = list(range(inner_start_year, v_yr))
    c_scores: Dict[float, float] = {}
    c_oof: Dict[float, Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    per_c: Dict[float, Dict[str, List[Any]]] = {float(c): {"z": [], "y": [], "w": [], "bs": []} for c in c_grid}

    for iv in inner_years:
        iv_ts = year_start_ts(iv)
        itr = scorable & (close_ts < iv_ts) & (purge > 0) & (purge < iv_ts) & (rbmax < iv_ts) & (y >= 0)
        iva = scorable & (years == iv) & (rbmin >= iv_ts) & (y >= 0)
        if not (np.any(itr) and np.any(iva)):
            continue
        des = ShockArmDesign(arm)
        X_itr = des.fit_transform(_sl(itr), w_all[itr])
        X_iva = des.transform(_sl(iva))
        y_itr, w_itr, y_iva, w_iva = y[itr], w_all[itr], y[iva], w_all[iva]
        prev = None
        for c_val in c_grid:
            if task == "G1":
                b0, beta = fit_l2_logistic_irls(X_itr, y_itr, w_itr, c_val, init_theta=prev)
                prev = np.concatenate(([b0], beta))
                z = b0 + X_iva @ beta
                bs = weighted_brier_binary_np(y_iva, _sigmoid(z), w_iva)
            else:
                b0, B = fit_l2_multinomial_irls(X_itr, y_itr, w_itr, c_val, n_classes=4, init_Theta=prev)
                prev = np.column_stack([b0, B])
                z = b0[None, :] + X_iva @ B.T
                bs = weighted_brier_multiclass_np(y_iva, _softmax(z), w_iva, n_classes=4)
            pc_ = per_c[float(c_val)]
            pc_["z"].append(z); pc_["y"].append(y_iva); pc_["w"].append(w_iva); pc_["bs"].append(bs)

    for c_val in c_grid:
        pc_ = per_c[float(c_val)]
        c_scores[float(c_val)] = float(np.mean(pc_["bs"])) if pc_["bs"] else float("inf")
        if pc_["z"]:
            c_oof[float(c_val)] = (np.concatenate(pc_["z"], axis=0), np.concatenate(pc_["y"]), np.concatenate(pc_["w"]))

    best_c = min(c_grid, key=lambda c: (round(c_scores[float(c)], 12), float(c)))
    oz, oy, ow = c_oof[float(best_c)]
    des = ShockArmDesign(arm)
    X_tr = des.fit_transform(_sl(tr), w_all[tr])
    X_va = des.transform(_sl(va))

    q80_thresh: Optional[float] = None
    if task == "G1":
        cal = fit_oof_logistic_calibrator(oz, oy, ow)
        b0, beta = fit_l2_logistic_irls(X_tr, y[tr], w_all[tr], best_c)
        z_va = b0 + X_va @ beta
        p_va = _sigmoid(cal["a"] * z_va + cal["b"])
        p_oof = _sigmoid(cal["a"] * oz + cal["b"])
        q80_thresh = weighted_quantile(p_oof, ow, 0.80)
    else:
        cal = fit_oof_temperature_scaler(oz, oy, ow)
        b0, B = fit_l2_multinomial_irls(X_tr, y[tr], w_all[tr], best_c, n_classes=4)
        z_va = b0[None, :] + X_va @ B.T
        p_va = _softmax(z_va / float(cal["T"]))

    audit = {
        "arm": arm, "task": task, "val_year": v_yr, "n_features": int(X_tr.shape[1]),
        "train_rows": int(tr.sum()), "val_rows": int(va.sum()),
        "train_unique_block_32": int(len(np.unique(data["d10_block_32_uid"][tr]))),
        "val_unique_block_32": int(len(np.unique(data["d10_block_32_uid"][va]))),
        "inner_years": inner_years,
        "c_grid_brier": {str(k): v for k, v in c_scores.items()}, "selected_C": float(best_c),
        "calibration": cal, "q80_oof_threshold": q80_thresh,
        "train_max_close_ts": int(close_ts[tr].max()), "train_max_purge_end_ts": int(purge[tr].max()),
        "val_min_close_ts": int(close_ts[va].min()),
        "zero_block_overlap_verified": len(set(data["d10_block_32_uid"][tr].tolist()) & set(data["d10_block_32_uid"][va].tolist())) == 0,
    }
    return {"va_mask": va, "prob": p_va, "logit": z_va, "audit": audit, "w_all": w_all, "q80_oof_threshold": q80_thresh}
