"""Package 05 / EV14 arm designs, block_8_240m wave weights, identical missing-child fallback,
and purged walk-forward G2 fit/predict.

Reuses the frozen U20 multinomial IRLS solver + OOF single temperature T in [0.5, 2.0] (`u20_models_np.py`).
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

import pkg05_core as pc
from u20_core import C_GRID, D10_SYMBOLS, D10_SYMBOL_TO_IDX, SESSION_BUCKETS
from u20_models_np import (
    _softmax,
    fit_l2_multinomial_irls,
    fit_oof_temperature_scaler,
    weighted_brier_multiclass_np,
)

SESS_TO_IDX: Dict[str, int] = {s: i for i, s in enumerate(SESSION_BUCKETS)}

# Arm definitions: (use_u20_onehots, child_block)
# child_block in {None, "MULTISET", "ORDERED"}
ARMS: Dict[str, Tuple[bool, Optional[str]]] = {
    "B0_parent": (False, None),
    "B_240": (False, "MULTISET"),
    "C_240": (False, "ORDERED"),
    "B0_parent_u20": (True, None),
    "B_240_u20": (True, "MULTISET"),
    "C_240_u20": (True, "ORDERED"),
}

FALLBACK_BASE_ARM: Dict[str, str] = {
    "B_240": "B0_parent",
    "C_240": "B0_parent",
    "B_240_u20": "B0_parent_u20",
    "C_240_u20": "B0_parent_u20",
}


def year_start_ts(yr: int) -> int:
    return int(_dt.datetime(yr, 1, 1, 0, 0, 0, tzinfo=_dt.timezone.utc).timestamp())


def dataframe_to_ev14_arrays(df: Any) -> Dict[str, np.ndarray]:
    sym_s = df["symbol"].astype(str).tolist()
    sess_s = df["session_bucket"].astype(str).tolist()
    _, sym30_id = np.unique(df["symbol_30d_block_key"].astype(str).to_numpy(), return_inverse=True)
    out: Dict[str, np.ndarray] = {
        "row_uid": df["row_uid"].to_numpy(np.int64),
        "symbol": df["symbol"].astype(str).to_numpy(),
        "sym_idx": np.array([D10_SYMBOL_TO_IDX[s] for s in sym_s], dtype=np.int64),
        "sess_idx": np.array([SESS_TO_IDX[s] for s in sess_s], dtype=np.int64),
        "year": df["year"].to_numpy(np.int64),
        "side": df["side"].to_numpy(np.int64),
        "open_ts": df["open_ts"].to_numpy(np.int64),
        "close_ts": df["close_ts"].to_numpy(np.int64),
        "block_8_240m_uid": df["block_8_240m_uid"].to_numpy(np.int64),
        "block_8_straddles_fold": df["block_8_straddles_fold"].to_numpy(bool),
        "sync_30d_block_id": df["sync_30d_block_id"].to_numpy(np.int64),
        "symbol_30d_block_id": sym30_id.astype(np.int64),
        "symbol_30d_block_key": df["symbol_30d_block_key"].astype(str).to_numpy(),
        "complete_4_children": df["complete_4_children"].to_numpy(bool),
        "n_children_60m": df["n_children_60m"].to_numpy(np.int64),
        "h8_complete_window": df["h8_complete_window"].to_numpy(bool),
        "rem_same_contract_240m": df["rem_same_contract_240m"].to_numpy(np.int64),
        "purge_end_ts_h8_plus4": df["purge_end_ts_h8_plus4"].to_numpy(np.int64),
        "y_fp_h8_4state": df["y_fp_h8_4state"].to_numpy(np.int64),
        "y_fp_h4_4state": df["y_fp_h4_4state"].to_numpy(np.int64),
        "y_fp_h32_4state": df["y_fp_h32_4state"].to_numpy(np.int64),
    }
    for c in pc.BASE_FEATURES + pc.MULTISET_COLS + pc.ORDERED_COLS:
        out[c] = df[c].to_numpy(np.float64)
    return out


class EV14ArmDesign:
    """Strictly causal training-fold-only standardized design matrix for EV14 arms.

    Handles `b_log_atr60_atr240` missingness via train-fold mean/std on valid rows ONLY +
    explicit `mask_missing_atr240` (zero fake-zero).
    """

    def __init__(self, arm: str) -> None:
        self.arm = arm
        self.use_onehots, self.child_block = ARMS[arm]
        self.mu_b = 0.0
        self.sd_b = 1.0
        self.mu_q = 0.0
        self.sd_q = 1.0
        self.mu_all: Optional[np.ndarray] = None
        self.sd_all: Optional[np.ndarray] = None

    def columns(self) -> List[str]:
        cols: List[str] = []
        if self.use_onehots:
            cols.extend(["sym_" + s.replace(".", "_") for s in D10_SYMBOLS])
            cols.extend(list(SESSION_BUCKETS))
        cols.extend(list(pc.BASE_FEATURES))
        if self.child_block == "MULTISET":
            cols.extend(list(pc.MULTISET_COLS))
        elif self.child_block == "ORDERED":
            cols.extend(list(pc.ORDERED_COLS))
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
                wb = w[vb]
                s_ = max(float(wb.sum()), 1e-15)
                self.mu_b = float(np.dot(wb, b_raw[vb])) / s_
                v_ = float(np.dot(wb, (b_raw[vb] - self.mu_b) ** 2)) / s_
                self.sd_b = math.sqrt(v_) if v_ > 1e-24 else 1.0
            if np.any(vq):
                wq = w[vq]
                s_ = max(float(wq.sum()), 1e-15)
                self.mu_q = float(np.dot(wq, q_raw[vq])) / s_
                v_ = float(np.dot(wq, (q_raw[vq] - self.mu_q) ** 2)) / s_
                self.sd_q = math.sqrt(v_) if v_ > 1e-24 else 1.0
        b_std = np.where(vb, (np.where(vb, b_raw, self.mu_b) - self.mu_b) / self.sd_b, 0.0)
        q_std = np.where(vq, (np.where(vq, q_raw, self.mu_q) - self.mu_q) / self.sd_q, 0.0)
        computed = {
            "b_log_atr60_atr240": b_std,
            "mask_missing_atr240": m240.astype(np.float64),
            "q_log_atr14_atr60": q_std,
            "b_sq": np.where(vb, b_std * b_std, 0.0),
            "q_sq": np.where(vq, q_std * q_std, 0.0),
            "b_q": np.where(vb & vq, b_std * q_std, 0.0),
        }
        for c in pc.BASE_FEATURES:
            cols.append(computed[c] if c in computed else np.asarray(d[c], dtype=np.float64))
        if self.child_block == "MULTISET":
            for c in pc.MULTISET_COLS:
                cols.append(np.asarray(d[c], dtype=np.float64))
        elif self.child_block == "ORDERED":
            for c in pc.ORDERED_COLS:
                cols.append(np.asarray(d[c], dtype=np.float64))
        X = np.column_stack(cols)
        return np.where(np.isfinite(X), X, 0.0)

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


def ev14_wave_weights(data: Dict[str, np.ndarray], horizon: int = 8) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """1 / n_wave within each fixed scorable block_8_240m cluster."""
    b8 = data["block_8_240m_uid"]
    close_ts = data["close_ts"]
    uniq_b, inv_b = np.unique(b8, return_inverse=True)
    nb = len(uniq_b)
    bmax = np.full(nb, -1, dtype=np.int64)
    np.maximum.at(bmax, inv_b, close_ts)
    bmin = np.full(nb, 10**18, dtype=np.int64)
    np.minimum.at(bmin, inv_b, close_ts)
    complete_h = data["h8_complete_window"] if horizon == 8 else (data["rem_same_contract_240m"] >= horizon)
    scorable = complete_h & (~data["block_8_straddles_fold"])
    cnt = np.bincount(inv_b, weights=scorable.astype(np.float64), minlength=nb)
    w_all = np.where(scorable, 1.0 / np.maximum(cnt[inv_b], 1.0), 0.0)
    return w_all, scorable, bmax[inv_b], bmin[inv_b]


def _slice_dict(data: Dict[str, np.ndarray], m: np.ndarray) -> Dict[str, np.ndarray]:
    return {k: v[m] for k, v in data.items() if isinstance(v, np.ndarray) and v.shape[:1] == m.shape}


def wf_fit_predict_ev14(
    data: Dict[str, np.ndarray],
    arm: str,
    v_yr: int,
    y: np.ndarray,
    *,
    horizon: int = 8,
    fallback_va_prob: Optional[np.ndarray] = None,
    inner_start_year: int = pc.INNER_START_YEAR,
    c_grid: Sequence[float] = C_GRID,
) -> Dict[str, Any]:
    """Purged walk-forward G2 fit/predict for one outer year v.

    * `y` MUST already be physically masked (`-999`) for every row with `year >= v`.
    * `B0_parent*` fits on ALL scorable train rows and predicts ALL scorable val rows.
    * `B_240*` / `C_240*` fit on scorable complete-4-child train rows, predict scorable complete-4-child
      val rows, and copy `fallback_va_prob` IDENTICALLY on incomplete-child val rows (`0` delta).
    """
    _, child_block = ARMS[arm]
    need_c4 = child_block is not None
    if need_c4 and fallback_va_prob is None:
        raise ValueError("Missing-child fallback probabilities required for " + arm)

    years = data["year"]
    close_ts = data["close_ts"]
    purge = data["purge_end_ts_h8_plus4"]
    c4 = data["complete_4_children"]
    w_all, scorable, rbmax, rbmin = ev14_wave_weights(data, horizon=horizon)

    v_ts = year_start_ts(v_yr)
    tr_base = scorable & (close_ts < v_ts) & (purge > 0) & (purge < v_ts) & (rbmax < v_ts) & (y >= 0)
    va_all = scorable & (years == v_yr) & (rbmin >= v_ts)
    tr = tr_base & c4 if need_c4 else tr_base
    va_fit = va_all & c4 if need_c4 else va_all

    inner_years = list(range(inner_start_year, v_yr))
    c_scores: Dict[float, float] = {}
    c_oof: Dict[float, Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    per_c: Dict[float, Dict[str, List[Any]]] = {float(c): {"z": [], "y": [], "w": [], "bs": []} for c in c_grid}

    for iv in inner_years:
        iv_ts = year_start_ts(iv)
        itr = scorable & (close_ts < iv_ts) & (purge > 0) & (purge < iv_ts) & (rbmax < iv_ts) & (y >= 0)
        iva = scorable & (years == iv) & (rbmin >= iv_ts) & (y >= 0)
        if need_c4:
            itr = itr & c4
            iva = iva & c4
        if not (np.any(itr) and np.any(iva)):
            continue
        des = EV14ArmDesign(arm)
        X_itr = des.fit_transform(_slice_dict(data, itr), w_all[itr])
        X_iva = des.transform(_slice_dict(data, iva))
        y_itr, w_itr, y_iva, w_iva = y[itr], w_all[itr], y[iva], w_all[iva]
        prev = None
        for c_val in c_grid:
            b0, B = fit_l2_multinomial_irls(X_itr, y_itr, w_itr, c_val, n_classes=4, init_Theta=prev)
            prev = np.column_stack([b0, B])
            z = b0[None, :] + X_iva @ B.T
            bs = weighted_brier_multiclass_np(y_iva, _softmax(z), w_iva, n_classes=4)
            pc_ = per_c[float(c_val)]
            pc_["z"].append(z)
            pc_["y"].append(y_iva)
            pc_["w"].append(w_iva)
            pc_["bs"].append(bs)

    for c_val in c_grid:
        pc_ = per_c[float(c_val)]
        c_scores[float(c_val)] = float(np.mean(pc_["bs"])) if pc_["bs"] else float("inf")
        if pc_["z"]:
            c_oof[float(c_val)] = (np.concatenate(pc_["z"], axis=0), np.concatenate(pc_["y"]), np.concatenate(pc_["w"]))

    best_c = min(c_grid, key=lambda c: (round(c_scores[float(c)], 12), float(c)))
    oz, oy, ow = c_oof[float(best_c)]
    cal = fit_oof_temperature_scaler(oz, oy, ow)

    des = EV14ArmDesign(arm)
    X_tr = des.fit_transform(_slice_dict(data, tr), w_all[tr])
    X_va_fit = des.transform(_slice_dict(data, va_fit))
    b0, B = fit_l2_multinomial_irls(X_tr, y[tr], w_all[tr], best_c, n_classes=4)
    z_fit = b0[None, :] + X_va_fit @ B.T
    p_fit = _softmax(z_fit / float(cal["T"]))

    if need_c4:
        assert fallback_va_prob is not None
        p_va = fallback_va_prob.copy()
        c4_in_va = c4[va_all]
        p_va[c4_in_va] = p_fit
        fallback_rows = int(np.sum(~c4_in_va))
    else:
        p_va = p_fit
        fallback_rows = 0

    audit = {
        "arm": arm,
        "horizon": horizon,
        "val_year": v_yr,
        "n_features": int(X_tr.shape[1]),
        "train_rows": int(tr.sum()),
        "val_rows_total": int(va_all.sum()),
        "val_rows_complete_4_children": int(va_fit.sum()),
        "val_rows_fallback_to_parent": fallback_rows,
        "train_unique_block_8": int(len(np.unique(data["block_8_240m_uid"][tr]))),
        "val_unique_block_8": int(len(np.unique(data["block_8_240m_uid"][va_all]))),
        "inner_years": inner_years,
        "c_grid_brier": {str(k): v for k, v in c_scores.items()},
        "selected_C": float(best_c),
        "calibration": cal,
        "train_max_close_ts": int(close_ts[tr].max()),
        "train_max_purge_end_ts": int(purge[tr].max()),
        "val_min_close_ts": int(close_ts[va_all].min()),
        "zero_block_overlap_verified": len(
            set(data["block_8_240m_uid"][tr].tolist()) & set(data["block_8_240m_uid"][va_all].tolist())
        ) == 0,
    }
    return {"va_mask": va_all, "prob": p_va, "audit": audit, "w_all": w_all}
