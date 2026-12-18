"""Package-03 arm designs, fold-specific grammar features and generic purged walk-forward fit/predict.

Reuses the U20 solvers verbatim (copied `u20_models_np.py`: damped Newton-IRLS L2 logistic / multinomial,
OOF logistic calibration, OOF temperature scaling, inner-walk-forward Brier C selection, tie -> smaller C).
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

import pkg03_core as pc
import pkg03_features_np as fnp
from u20_core import C_GRID, D10_SYMBOLS, SESSION_BUCKETS, U1_EXTRA_FEATURE_NAMES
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

SEG_ORD = ["s32_" + c for c in pc.EV10_SEG_COLS]
BLOCKS: Dict[str, List[str]] = {
    "U1X": list(U1_EXTRA_FEATURE_NAMES),
    "EP32": list(pc.ENDPOINT32_COLS),
    "SEG_ORDERED": SEG_ORD,
    "SEG_SORTED": ["srt_" + c for c in pc.EV10_SEG_COLS],
    "SEG_SHUFFLED": ["shf_" + c for c in pc.EV10_SEG_COLS],
    "SEG_LAST": ["s32_seg3_disp", "s32_seg3_range", "s32_seg3_path"],
    "M5_ORD": list(pc.EV10_MICRO_ORDERED_COLS),
    "M5_UNORD": list(pc.EV10_MICRO_UNORDERED_COLS),
    "SHAPE": list(pc.EV11_SHAPE_COLS),
    "PACE": list(pc.EV11_PACE_COLS),
    "GRAMMAR": list(pc.EV11_GRAMMAR_COLS) + ["gr_mask_missing"],
    "SEG128": ["s128_" + c for c in pc.EV10_SEG_COLS] + ["s128_mask_missing"],
}

B_BLOCKS = ["U1X", "EP32"]
ARMS: Dict[str, Tuple[str, List[str]]] = {
    # EV10 (G1)
    "B": ("V1", B_BLOCKS),
    "B0": ("V1", B_BLOCKS + ["SEG_SORTED", "M5_UNORD"]),
    "B1": ("V1", B_BLOCKS + ["SEG_ORDERED", "M5_ORD"]),
    "B1_60m_order_only": ("V1", B_BLOCKS + ["SEG_ORDERED"]),
    "B0_60m_sorted_only": ("V1", B_BLOCKS + ["SEG_SORTED"]),
    "B1_shuffled": ("V1", B_BLOCKS + ["SEG_SHUFFLED", "M5_ORD"]),
    "B1_last_seg_only": ("V1", B_BLOCKS + ["SEG_LAST", "M5_ORD"]),
    "B0_nc": ("V1_nc", B_BLOCKS + ["SEG_SORTED", "M5_UNORD"]),
    "B1_nc": ("V1_nc", B_BLOCKS + ["SEG_ORDERED", "M5_ORD"]),
    # EV11 (G2)
    "B_pace": ("V1", B_BLOCKS + ["SHAPE"]),
    "EV11_challenger": ("V1", B_BLOCKS + ["SHAPE", "PACE", "GRAMMAR"]),
    "EV11_pace_only": ("V1", B_BLOCKS + ["SHAPE", "PACE"]),
    "EV11_grammar_only": ("V1", B_BLOCKS + ["SHAPE", "GRAMMAR"]),
    "B_pace_nc": ("V1_nc", B_BLOCKS + ["SHAPE"]),
    "EV11_challenger_nc": ("V1_nc", B_BLOCKS + ["SHAPE", "PACE", "GRAMMAR"]),
    # EV12 descriptive (continuous 2-scale)
    "EV12_cont": ("V1", B_BLOCKS + ["SEG_ORDERED", "SEG128"]),
}


def year_start_ts(yr: int) -> int:
    return int(_dt.datetime(yr, 1, 1, 0, 0, 0, tzinfo=_dt.timezone.utc).timestamp())


def load_model_data(pool_df: Any, rows_df: Any) -> Dict[str, np.ndarray]:
    """Merge U20 pool arrays (blinded or full) with Package-03 static features (both in row_uid order)."""
    from u20_p1_engine import dataframe_to_model_arrays
    data = dataframe_to_model_arrays(pool_df)
    ru = rows_df["row_uid"].to_numpy(np.int64)
    if not bool(np.array_equal(ru, data["row_uid"])):
        raise RuntimeError("row_uid order mismatch between U20 pool and pkg03 rows")
    for c in rows_df.columns:
        if c in ("row_uid",):
            continue
        data[c] = rows_df[c].to_numpy()
    data["d10_symbol_idx"] = data["sym_idx"]
    add_derived_columns(data)
    return data


def add_derived_columns(data: Dict[str, np.ndarray], seed: int = pc.SEED_ROOT + 1010) -> None:
    """Sorted multiset and fixed-seed per-window shuffled copies of the 4 ordered triples (in place)."""
    T = np.column_stack([data[c] for c in SEG_ORD])
    S = fnp.lexsort_triples_np(T)
    n = T.shape[0]
    bar_key = data["row_uid"] // 2  # both sides of the same bar share the permutation
    nb = int(bar_key.max()) + 1
    rng = np.random.default_rng(seed)
    perms = rng.permuted(np.tile(np.arange(4), (nb, 1)), axis=1)
    P = perms[bar_key]
    T3 = T.reshape(n, 4, 3)
    Sh = np.take_along_axis(T3, P[:, :, None], axis=1).reshape(n, 12)
    for k, c in enumerate(pc.EV10_SEG_COLS):
        data["srt_" + c] = S[:, k]
        data["shf_" + c] = Sh[:, k]


class ArmDesign:
    """Training-fold-only standardised design (U20 V1 raw block + candidate blocks)."""

    def __init__(self, arm: str) -> None:
        self.arm = arm
        self.base, self.blocks = ARMS[arm]
        self.mu_b = 0.0
        self.sd_b = 1.0
        self.mu_q = 0.0
        self.sd_q = 1.0
        self.mu_all: Optional[np.ndarray] = None
        self.sd_all: Optional[np.ndarray] = None

    def columns(self) -> List[str]:
        v1 = ["sym_" + s for s in D10_SYMBOLS] + list(SESSION_BUCKETS) + [
            "b_std", "mask_missing_atr240", "q_std", "b_sq", "q_sq", "b_q", "log_atr24_atr60", "disp_1", "disp_4",
            "disp_16", "abs_disp_16"]
        if self.base == "V1_nc":
            v1 = v1[N_ONEHOT:]
        out = list(v1)
        for b in self.blocks:
            out.extend(BLOCKS[b])
        return out

    def _raw(self, d: Dict[str, np.ndarray], fit: bool, w: Optional[np.ndarray]) -> np.ndarray:
        cols: List[np.ndarray] = []
        if self.base == "V1":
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
        cols.extend([b_std, m240.astype(np.float64), q_std, np.where(vb, b_std * b_std, 0.0), np.where(vq, q_std * q_std, 0.0),
                     np.where(vb & vq, b_std * q_std, 0.0), d["log_atr24_atr60"], d["disp_1"], d["disp_4"], d["disp_16"],
                     d["abs_disp_16"]])
        for b in self.blocks:
            for c in BLOCKS[b]:
                cols.append(np.asarray(d[c], dtype=np.float64))
        X = np.column_stack(cols)
        X = np.where(np.isfinite(X), X, 0.0)  # q has 4 non-finite rows (SHFE.ni 2022) already masked above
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
        X = self._raw(d, False, None)
        return (X - self.mu_all[None, :]) / self.sd_all[None, :]


# =============================================================================================
# Fold-specific EV11 grammar features (thresholds + transitions refitted inside each training fold)
# =============================================================================================

class GrammarPanel:
    def __init__(self, panel_df: Any, rows_contract_key: np.ndarray, rows_bar_idx: np.ndarray, rows_side: np.ndarray) -> None:
        self.contracts: List[Dict[str, np.ndarray]] = []
        ck = panel_df["contract_key"].to_numpy(np.int64)
        order = np.argsort(ck, kind="mergesort")
        starts = np.searchsorted(ck[order], np.arange(int(ck.max()) + 1), side="left")
        ends = np.searchsorted(ck[order], np.arange(int(ck.max()) + 1), side="right")
        O = panel_df["open"].to_numpy(np.float64)[order]
        H = panel_df["high"].to_numpy(np.float64)[order]
        L = panel_df["low"].to_numpy(np.float64)[order]
        C = panel_df["close"].to_numpy(np.float64)[order]
        A = panel_df["atr60"].to_numpy(np.float64)[order]
        CT = panel_df["close_ts"].to_numpy(np.int64)[order]
        BI = panel_df["bar_idx"].to_numpy(np.int64)[order]
        for k in range(len(starts)):
            sl = slice(starts[k], ends[k])
            assert bool(np.all(BI[sl] == np.arange(ends[k] - starts[k])))
            desc = fnp.bar_raw_descriptors(O[sl], H[sl], L[sl], C[sl], A[sl])
            self.contracts.append({"desc": desc, "close_ts": CT[sl]})
        self.r_ck = rows_contract_key
        self.r_t = rows_bar_idx
        self.r_s = rows_side
        self.rows_by_ck_side: Dict[Tuple[int, int], np.ndarray] = {}
        for key in set(zip(rows_contract_key.tolist(), rows_side.tolist())):
            self.rows_by_ck_side[key] = np.flatnonzero((rows_contract_key == key[0]) & (rows_side == key[1]))

    def features_for_cutoff(self, cutoff_ts: int) -> Tuple[np.ndarray, Dict[str, Any]]:
        xs, bfs, rrs = [], [], []
        for c in self.contracts:
            m = c["desc"]["valid"] & (c["close_ts"] < cutoff_ts)
            xs.append(c["desc"]["x_abs"][m]); bfs.append(c["desc"]["bf"][m]); rrs.append(c["desc"]["rr"][m])
        x_all = np.concatenate(xs); bf_all = np.concatenate(bfs); rr_all = np.concatenate(rrs)
        thr = fnp.fit_grammar_thresholds(x_all, bf_all, rr_all, np.ones(len(x_all), dtype=bool))
        seqs, tms, keys = [], [], []
        for k, c in enumerate(self.contracts):
            for s in (1, -1):
                seqs.append(fnp.bar_symbols(c["desc"], thr, float(s)))
                tms.append(c["close_ts"] < cutoff_ts)
                keys.append((k, s))
        lp1, lp2 = fnp.transition_tables(seqs, tms)
        n = len(self.r_t)
        out = np.zeros((n, 7), dtype=np.float64)
        for (k, s), seq in zip(keys, seqs):
            ridx = self.rows_by_ck_side.get((k, s))
            if ridx is None or ridx.size == 0:
                continue
            out[ridx] = fnp.grammar_row_features(seq, self.r_t[ridx], lp1, lp2)
        info = {"cutoff_ts": int(cutoff_ts), "thresholds": thr, "train_bars": int(len(x_all))}
        return out, info


def grammar_dict(G: np.ndarray) -> Dict[str, np.ndarray]:
    names = list(pc.EV11_GRAMMAR_COLS) + ["gr_mask_missing"]
    return {nm: G[:, i] for i, nm in enumerate(names)}


# =============================================================================================
# Generic purged walk-forward fit / predict (U20 protocol, arbitrary arm)
# =============================================================================================

def wave_weights(data: Dict[str, np.ndarray]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    b32 = data["d10_block_32_uid"]
    close_ts = data["close_ts"]
    uniq_b, inv_b = np.unique(b32, return_inverse=True)
    nb = len(uniq_b)
    bmax = np.full(nb, -1, dtype=np.int64); np.maximum.at(bmax, inv_b, close_ts)
    bmin = np.full(nb, 10**18, dtype=np.int64); np.minimum.at(bmin, inv_b, close_ts)
    scorable = data["h32_complete_window"] & (~data["block_32_straddles_fold"])
    cnt = np.bincount(inv_b, weights=scorable.astype(np.float64), minlength=nb)
    w_all = np.where(scorable, 1.0 / np.maximum(cnt[inv_b], 1.0), 0.0)
    return w_all, scorable, bmax[inv_b], bmin[inv_b]


def wf_fit_predict(
    data: Dict[str, np.ndarray], arm: str, task: str, v_yr: int, y: np.ndarray,
    grammar_by_year: Optional[Dict[int, Dict[str, np.ndarray]]] = None, inner_start_year: int = 2018,
    c_grid: Sequence[float] = C_GRID,
) -> Dict[str, Any]:
    """One outer year v: inner walk-forward (2018..v-1) C selection by wave-weighted Brier, OOF calibration,
    outer refit on purged + whole-cluster train, predict val year v. `y` must already be physically masked
    (-999) for every row with year >= v."""
    years = data["year"]; close_ts = data["close_ts"]; purge = data["purge_end_ts_h32_plus4"]
    w_all, scorable, rbmax, rbmin = wave_weights(data)
    n_cls = 4 if task == "G2" else 2

    def _d(cut_year: int) -> Dict[str, np.ndarray]:
        if grammar_by_year is None:
            return data
        dd = dict(data)
        dd.update(grammar_by_year[cut_year])
        return dd

    def _sl(d: Dict[str, np.ndarray], m: np.ndarray) -> Dict[str, np.ndarray]:
        return {k: v[m] for k, v in d.items() if isinstance(v, np.ndarray) and v.shape[:1] == m.shape}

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
        d_iv = _d(iv)
        des = ArmDesign(arm)
        X_itr = des.fit_transform(_sl(d_iv, itr), w_all[itr])
        X_iva = des.transform(_sl(d_iv, iva))
        y_itr, w_itr, y_iva, w_iva = y[itr], w_all[itr], y[iva], w_all[iva]
        prev = None
        for c_val in c_grid:  # warm start along the ascending C grid (same convex optimum, fewer Newton steps)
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
    d_v = _d(v_yr)
    des = ArmDesign(arm)
    X_tr = des.fit_transform(_sl(d_v, tr), w_all[tr])
    X_va = des.transform(_sl(d_v, va))
    if task == "G1":
        cal = fit_oof_logistic_calibrator(oz, oy, ow)
        b0, beta = fit_l2_logistic_irls(X_tr, y[tr], w_all[tr], best_c)
        z_va = b0 + X_va @ beta
        p_va = _sigmoid(cal["a"] * z_va + cal["b"])
    else:
        cal = fit_oof_temperature_scaler(oz, oy, ow)
        b0, B = fit_l2_multinomial_irls(X_tr, y[tr], w_all[tr], best_c, n_classes=4)
        z_va = b0[None, :] + X_va @ B.T
        p_va = _softmax(z_va / float(cal["T"]))
    audit = {
        "arm": arm, "task": task, "val_year": v_yr, "n_features": int(X_tr.shape[1]),
        "train_rows": int(tr.sum()), "val_rows": int(va.sum()), "inner_years": inner_years,
        "c_grid_brier": {str(k): v for k, v in c_scores.items()}, "selected_C": float(best_c),
        "calibration": cal, "train_max_close_ts": int(close_ts[tr].max()), "train_max_purge_end_ts": int(purge[tr].max()),
        "val_min_close_ts": int(close_ts[va].min()),
        "zero_block_overlap_verified": len(set(data["d10_block_32_uid"][tr].tolist()) & set(data["d10_block_32_uid"][va].tolist())) == 0,
    }
    return {"va_mask": va, "prob": p_va, "logit": z_va, "audit": audit, "w_all": w_all}
