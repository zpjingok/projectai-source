"""Control-N3_v3 calibration engine (`P1`) for Package 03: EV10 (G1) and EV11 (G2).

EV10 G1 environments: v3A / v3B on real <= 2019 D10 (physically blinded U20 train-Y file) with the REAL
B0 / B1 designs, plus synthetic N0..N4, N2_step, P1_delta, P1_2delta, P2_neg_ctrl whose base arm sees the
order-free (sorted) segment multiset and whose challenger sees the ordered segments.

EV11 G2 environments: coherent synthetic OHLC path generator (fine sub-steps, open gaps, latent state) with
past 36 bars -> causal V1-like + B_pace shape features vs challenger (+ pace + fold-refitted grammar), and a
future 32-bar path -> exact 4-state first-passage labels (+1.5 vs -1.0, sub-step order, same sub-step ->
AMBIGUOUS). Null environments let the future depend only on base-visible state.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import math
import multiprocessing as mp
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy import stats as sp_stats

import pkg03_core as pc
import pkg03_features_np as fnp
from pkg03_models import ArmDesign, year_start_ts
from u20_core import FP_AMBIGUOUS_SAME_BAR, FP_CLEAN_ADVANCE, FP_EARLY_BREAKDOWN, FP_UNRESOLVED_DRIFT
from u20_core import evaluate_fp_gate_2000, evaluate_power_gate_2000
from u20_models_np import _sigmoid, fit_l2_logistic_irls, stratified_4yr_delta_auc_test, stratified_4yr_g2_test
from u20_p1_engine import _fit_select_g1_prestandardized, _fit_select_g2_prestandardized

ENV_SEED_OFFSETS: Dict[str, int] = {
    "EV10_G1_v3A": 3100000, "EV10_G1_v3B": 3200000, "EV10_G1_N0": 3300000, "EV10_G1_N1": 3400000,
    "EV10_G1_N2": 3500000, "EV10_G1_N2_step": 3600000, "EV10_G1_N3": 3700000, "EV10_G1_N4": 3800000,
    "EV10_G1_P1_delta": 3900000, "EV10_G1_P1_2delta": 4000000, "EV10_G1_P2_neg_ctrl": 4100000,
    "EV11_G2_N0": 5100000, "EV11_G2_N1": 5200000, "EV11_G2_N2": 5300000, "EV11_G2_N2_step": 5400000,
    "EV11_G2_N3": 5500000, "EV11_G2_N4": 5600000, "EV11_G2_P1_delta": 5700000, "EV11_G2_P1_2delta": 5800000,
    "EV11_G2_P2_neg_ctrl": 5900000,
}
DESIGN_SEED_OFFSETS = {"EV10_delta": 7100000, "EV10_2delta": 7200000, "EV11_delta": 7300000, "EV11_2delta": 7400000}

_WORKER_REAL_CTX: Optional[Dict[str, Any]] = None


# =============================================================================================
# 1. EV10 real <= 2019 context (v3A / v3B) with the REAL B0 / B1 designs
# =============================================================================================

def prepare_ev10_real_context(data_blind: Dict[str, np.ndarray], rho_b32: float, rho_s30: float,
                              base_arm: str = "B0", cand_arm: str = "B1") -> Dict[str, Any]:
    outer = data_blind["close_ts"] >= pc.P_TRAIN_END_SHANGHAI_EXCLUSIVE
    if np.any(data_blind["y_clean_adv"][outer] != -999):
        raise AssertionError("BLINDNESS VIOLATION: outer Y present in P1 input")
    m = (data_blind["close_ts"] < pc.P_TRAIN_END_SHANGHAI_EXCLUSIVE) & data_blind["h32_complete_window"] & \
        (~data_blind["block_32_straddles_fold"]) & (data_blind["y_clean_adv"] >= 0)
    sub = {k: v[m] for k, v in data_blind.items() if isinstance(v, np.ndarray) and v.shape[:1] == m.shape}
    n = len(sub["year"])
    uniq_b, inv_b = np.unique(sub["d10_block_32_uid"], return_inverse=True)
    w = 1.0 / np.maximum(np.bincount(inv_b)[inv_b].astype(np.float64), 1.0)
    order_b = np.argsort(inv_b, kind="mergesort")
    st = np.searchsorted(inv_b[order_b], np.arange(len(uniq_b)), side="left")
    en = np.searchsorted(inv_b[order_b], np.arange(len(uniq_b)), side="right")
    buckets: Dict[Tuple[int, int], List[np.ndarray]] = {}
    for bi in range(len(uniq_b)):
        idxs = order_b[st[bi]: en[bi]]
        buckets.setdefault((int(sub["year"][idxs[0]]), int(len(idxs))), []).append(idxs)
    swap_buckets = [bl for _, bl in sorted(buckets.items()) if len(bl) >= 2]
    singleton = sum(1 for _, bl in buckets.items() if len(bl) < 2)
    vw = float(sum(len(bl) for bl in swap_buckets)) / float(len(uniq_b))
    bmax = np.full(len(uniq_b), -1, dtype=np.int64); np.maximum.at(bmax, inv_b, sub["close_ts"])
    rbmax = bmax[inv_b]
    purge = sub["purge_end_ts_h32_plus4"]

    def _sl(mask):
        return {k: v[mask] for k, v in sub.items()}

    folds: Dict[int, Dict[str, Any]] = {}
    for v_yr in (2018, 2019):
        v_ts = year_start_ts(v_yr); iv_ts = year_start_ts(v_yr - 1)
        tr = (sub["close_ts"] < v_ts) & (purge > 0) & (purge < v_ts) & (rbmax < v_ts)
        va = sub["year"] == v_yr
        itr = (sub["close_ts"] < iv_ts) & (purge > 0) & (purge < iv_ts) & (rbmax < iv_ts)
        iva = sub["year"] == (v_yr - 1)
        f: Dict[str, Any] = {"tr_idx": np.flatnonzero(tr), "va_idx": np.flatnonzero(va), "itr_idx": np.flatnonzero(itr),
                             "iva_idx": np.flatnonzero(iva)}
        for tag, arm in (("base", base_arm), ("cand", cand_arm)):
            d_o = ArmDesign(arm); f["X_%s_tr" % tag] = d_o.fit_transform(_sl(tr), w[tr]); f["X_%s_va" % tag] = d_o.transform(_sl(va))
            d_i = ArmDesign(arm); f["X_%s_itr" % tag] = d_i.fit_transform(_sl(itr), w[itr]); f["X_%s_iva" % tag] = d_i.transform(_sl(iva))
        folds[v_yr] = f
    y = sub["y_clean_adv"]
    p_cf = np.full(n, float(np.dot(w, y) / np.sum(w)))
    for v_yr in (2018, 2019):
        f = folds[v_yr]
        p_va, _ = _fit_select_g1_prestandardized(
            f["X_base_tr"], y[f["tr_idx"]], w[f["tr_idx"]], f["X_base_itr"], y[f["itr_idx"]], w[f["itr_idx"]],
            f["X_base_iva"], y[f["iva_idx"]], w[f["iva_idx"]], f["X_base_va"])
        p_cf[f["va_idx"]] = p_va
    for hold, fit in ((2016, 2017), (2017, 2016)):
        mh = sub["year"] == hold; mf = sub["year"] == fit
        d = ArmDesign(base_arm)
        Xf = d.fit_transform(_sl(mf), w[mf]); Xh = d.transform(_sl(mh))
        b0, beta = fit_l2_logistic_irls(Xf, y[mf], w[mf], 0.1)
        p_cf[mh] = _sigmoid(b0 + Xh @ beta)
    p_cf = np.clip(p_cf, 0.02, 0.98)
    _, sync_inv = np.unique(sub["sync_30d_block_id"], return_inverse=True)
    rb = min(max(float(rho_b32), 0.0), 0.70); rs = min(max(float(rho_s30), 0.0), 0.25)
    if rb + rs > 0.90:
        sc = 0.90 / (rb + rs); rb *= sc; rs *= sc
    return {
        "n": n, "y_real": y.copy(), "side": sub["side"].astype(np.float64), "w": w, "year": sub["year"].copy(),
        "block_32_uid": sub["d10_block_32_uid"].copy(), "symbol_30d_id": sub["symbol_30d_block_id"].copy(),
        "sync_30d_id": sub["sync_30d_block_id"].copy(), "inv_b": inv_b, "n_b": len(uniq_b), "sync_inv": sync_inv,
        "n_sync": int(sync_inv.max()) + 1, "swap_buckets": swap_buckets, "valid_weight_ratio": vw, "singleton_blocks": singleton,
        "folds": folds, "z_thresh_v3b": sp_stats.norm.ppf(p_cf), "rho_b32": rb, "rho_s30": rs, "rho_indiv": max(0.05, 1.0 - rb - rs),
        "n_features_base": int(folds[2019]["X_base_tr"].shape[1]), "n_features_cand": int(folds[2019]["X_cand_tr"].shape[1]),
    }


def _eval_real_v3_round(mode: str, seed: int) -> Tuple[float, bool, bool]:
    ctx = _WORKER_REAL_CTX
    assert ctx is not None
    rng = np.random.default_rng(seed)
    if mode == "EV10_G1_v3A":
        y_sim = ctx["y_real"].copy()
        for bl in ctx["swap_buckets"]:
            perm = rng.permutation(len(bl))
            src = [ctx["y_real"][bl[j]] for j in perm]
            for i in range(len(bl)):
                y_sim[bl[i]] = src[i]
    else:
        eb = rng.standard_normal(ctx["n_b"]); es = rng.standard_normal(ctx["n_sync"]); ei = rng.standard_normal(ctx["n"])
        s = ctx["side"]
        Z = math.sqrt(ctx["rho_b32"]) * s * eb[ctx["inv_b"]] + math.sqrt(ctx["rho_s30"]) * s * es[ctx["sync_inv"]] + \
            math.sqrt(ctx["rho_indiv"]) * ei
        y_sim = (Z < ctx["z_thresh_v3b"]).astype(np.int64)
    w = ctx["w"]
    va_all, pb_all, pc_all = [], [], []
    for v_yr in (2018, 2019):
        f = ctx["folds"][v_yr]
        args = lambda tag: (f["X_%s_tr" % tag], y_sim[f["tr_idx"]], w[f["tr_idx"]], f["X_%s_itr" % tag], y_sim[f["itr_idx"]],
                            w[f["itr_idx"]], f["X_%s_iva" % tag], y_sim[f["iva_idx"]], w[f["iva_idx"]], f["X_%s_va" % tag])
        p_b, _ = _fit_select_g1_prestandardized(*args("base"))
        p_c, _ = _fit_select_g1_prestandardized(*args("cand"))
        va_all.append(f["va_idx"]); pb_all.append(p_b); pc_all.append(p_c)
    va = np.concatenate(va_all)
    schemes = {"block_32": ctx["block_32_uid"][va], "symbol_x_30d": ctx["symbol_30d_id"][va], "sync_30d": ctx["sync_30d_id"][va]}
    res = stratified_4yr_delta_auc_test(ctx["year"][va], y_sim[va], np.concatenate(pc_all), np.concatenate(pb_all), w[va],
                                        schemes, val_years=(2018, 2019), m_bonf=pc.FAMILY_M_U)
    d = float(res["mean_4yr_delta_auc"])
    return d, bool(res["max_p_one_sided"] <= pc.ALPHA_FAMILY), bool(d >= pc.G1_DELTA and res["min_lb_1s_95_bonf"] > 0.0)


# =============================================================================================
# 2. EV10 synthetic G1 generator (segment order vs sorted multiset)
# =============================================================================================

def _waves(rng: np.random.Generator, waves_per_year: int, lens: Sequence[int]) -> Dict[str, np.ndarray]:
    years_all = np.arange(2016, 2024, dtype=np.int64)
    tw = len(years_all) * waves_per_year
    w_year = np.repeat(years_all, waves_per_year)
    w_sym = rng.integers(0, 10, size=tw)
    w_sync = (w_year - 2016) * 12 + rng.integers(0, 12, size=tw)
    w_len = rng.choice(np.array(lens, dtype=np.int64), size=tw)
    wid = np.repeat(np.arange(tw), w_len)
    return {"tw": tw, "wave_id": wid, "year": np.repeat(w_year, w_len), "sync30": np.repeat(w_sync, w_len),
            "sym30": np.repeat(w_sym * 100 + w_sync, w_len), "w": 1.0 / np.repeat(w_len.astype(np.float64), w_len),
            "n": int(w_len.sum())}


def _latent_binary(rng, logit, wv, rho_w, rho_s) -> np.ndarray:
    p = np.clip(_sigmoid(logit), 1e-4, 1 - 1e-4)
    if rho_w == 0.0 and rho_s == 0.0:
        return (rng.random(len(p)) < p).astype(np.int64)
    ew = rng.standard_normal(wv["tw"]); es = rng.standard_normal(8 * 12); ei = rng.standard_normal(len(p))
    Z = math.sqrt(rho_w) * ew[wv["wave_id"]] + math.sqrt(rho_s) * es[wv["sync30"]] + math.sqrt(max(1e-6, 1 - rho_w - rho_s)) * ei
    return (Z < sp_stats.norm.ppf(p)).astype(np.int64)


def generate_ev10_g1(env: str, rng: np.random.Generator, gamma: float = 0.0, waves_per_year: int = 440) -> Dict[str, np.ndarray]:
    wv = _waves(rng, waves_per_year, (1, 2, 4, 8))
    n = wv["n"]; year = wv["year"]
    b = rng.standard_normal(n) * 0.6
    q = rng.standard_normal(n) * 0.5
    tf = rng.integers(0, 3, size=n) if env.endswith("N2_step") else np.ones(n, dtype=np.int64)
    disp = rng.standard_normal((n, 4))
    u_ex = rng.standard_normal((n, 7))
    # 4 segments x 8 bars of increments (A = 1)
    sig = (0.35 * np.exp(0.35 * q))[:, None] * np.exp(0.25 * rng.standard_normal((n, 4)))
    mu = 0.12 * rng.standard_normal((n, 4))
    inc = mu[:, :, None] + sig[:, :, None] * rng.standard_normal((n, 4, 8))
    cum = np.cumsum(inc, axis=2)
    d = cum[:, :, -1]
    pth = np.sum(np.abs(inc), axis=2)
    rngw = np.maximum(cum.max(axis=2), 0.0) - np.minimum(cum.min(axis=2), 0.0) + 0.1 * sig * np.abs(rng.standard_normal((n, 4)))
    trip = np.stack([d, rngw, pth], axis=2).reshape(n, 12)
    srt = fnp.lexsort_triples_np(trip)
    ep = np.column_stack([d.sum(axis=1), rngw.max(axis=1) + np.abs(d).sum(axis=1) * 0.5, pth.sum(axis=1)])
    m_ord = np.column_stack([rng.choice(np.array([-1.0, 0.0, 1.0]), size=n, p=[0.45, 0.1, 0.45]),
                             rng.uniform(-1, 1, size=n), rng.uniform(-1, 1, size=n)])
    m_un = np.exp(0.3 * rng.standard_normal((n, 3)))
    if env.endswith("P2_neg_ctrl"):
        trip = trip * 1.8 + 0.3; srt = srt * 1.8 + 0.3; m_ord = m_ord * 2.0; m_un = m_un * 2.0
    V = np.column_stack([b, q, b * b, q * q, b * q, disp])
    if env.endswith("N2_step"):
        V = np.column_stack([V, (tf == 2).astype(np.float64), (tf == 2) * q])
    X_base = np.column_stack([V, u_ex, ep, srt, m_un])
    X_cand = np.column_stack([V, u_ex, ep, trip, m_ord])
    tot = d.sum(axis=1)
    rmax = rngw.max(axis=1)
    rmax_z = (rmax - rmax.mean()) / max(rmax.std(), 1e-12)
    rho_w, rho_s = 0.25, 0.0
    if env.endswith("_N0"):
        logit = np.zeros(n); rho_w = 0.0
    elif env.endswith("_N1"):
        logit = -0.3 + 0.3 * b + 0.2 * q; rho_w = 0.4
    elif env.endswith("_N2"):
        logit = -0.3 + 0.4 * b + 0.3 * q + 0.3 * b * q + 0.25 * np.tanh(tot) + 0.2 * rmax_z
    elif env.endswith("N2_step"):
        logit = -0.6 + 1.4 * ((q < -0.65) & (tf == 2)).astype(np.float64)
    elif env.endswith("_N3"):
        logit = -0.3 + 0.4 * b + 0.3 * q + 0.15 * np.tanh(tot); rho_w, rho_s = 0.30, 0.20
    elif env.endswith("_N4"):
        logit = -0.5 + (year - 2016) / 7.0 + 0.35 * b + 0.3 * q
    elif env.endswith("P1_delta") or env.endswith("P1_2delta"):
        z = d[:, 3] - d[:, 0]
        z = (z - z.mean()) / max(z.std(), 1e-12)
        logit = -0.3 + 0.4 * b + 0.3 * q + 0.3 * b * q + 0.25 * np.tanh(tot) + float(gamma) * z
        rho_w, rho_s = 0.25, 0.05
    elif env.endswith("P2_neg_ctrl"):
        logit = -0.8 + (year - 2016) / 7.0 + 0.4 * b + 0.3 * q
    else:
        raise ValueError(env)
    y = _latent_binary(rng, logit, wv, rho_w, rho_s)
    return {"year": year, "wave_id": wv["wave_id"], "sym30": wv["sym30"], "sync30": wv["sync30"], "w": wv["w"],
            "X_base": X_base, "X_cand": X_cand, "y": y}


def _std_pair(X, w, m_fit, m_ap):
    wf = w[m_fit]; ws = max(float(wf.sum()), 1e-15)
    mu = (wf @ X[m_fit]) / ws
    sd = np.sqrt(np.maximum((wf @ ((X[m_fit] - mu) ** 2)) / ws, 1e-24))
    return (X[m_fit] - mu) / sd, (X[m_ap] - mu) / sd


def run_ev10_synth_round(env: str, seed: int, gamma: float = 0.0) -> Tuple[float, bool, bool]:
    rng = np.random.default_rng(seed)
    ds = generate_ev10_g1(env, rng, gamma)
    year, w, y = ds["year"], ds["w"], ds["y"]
    va_l, pb_l, pc_l = [], [], []
    for v in pc.OUTER_VAL_YEARS:
        tr, va, itr, iva = year < v, year == v, year < v - 1, year == v - 1
        out = {}
        for tag in ("base", "cand"):
            X = ds["X_" + tag]
            Xtr, Xva = _std_pair(X, w, tr, va)
            Xitr, Xiva = _std_pair(X, w, itr, iva)
            out[tag], _ = _fit_select_g1_prestandardized(Xtr, y[tr], w[tr], Xitr, y[itr], w[itr], Xiva, y[iva], w[iva], Xva)
        va_l.append(np.flatnonzero(va)); pb_l.append(out["base"]); pc_l.append(out["cand"])
    va = np.concatenate(va_l)
    sch = {"block_32": ds["wave_id"][va], "symbol_x_30d": ds["sym30"][va], "sync_30d": ds["sync30"][va]}
    res = stratified_4yr_delta_auc_test(year[va], y[va], np.concatenate(pc_l), np.concatenate(pb_l), w[va], sch,
                                        val_years=pc.OUTER_VAL_YEARS, m_bonf=pc.FAMILY_M_U)
    dd = float(res["mean_4yr_delta_auc"])
    return dd, bool(res["max_p_one_sided"] <= pc.ALPHA_FAMILY), bool(dd >= pc.G1_DELTA and res["min_lb_1s_95_bonf"] > 0.0)


# =============================================================================================
# 3. EV11 coherent synthetic OHLC path generator (pace latent) + fold-refitted grammar
# =============================================================================================

N_PAST = 36
N_FUT = 32
N_SUB = 4


def generate_ev11_g2(env: str, rng: np.random.Generator, gamma: float = 0.0, waves_per_year: int = 440) -> Dict[str, Any]:
    wv = _waves(rng, waves_per_year, (1, 2))
    n = wv["n"]; year = wv["year"]
    b = rng.standard_normal(n) * 0.5
    q = rng.standard_normal(n) * 0.45
    tf = rng.integers(0, 3, size=n) if env.endswith("N2_step") else np.ones(n, dtype=np.int64)
    # ---- past path (CHANGELOG C-06, pre-P1): directional low reached Lm in [20, 32] bars ago, followed by a trend leg of
    # k in [4, Lm-16] bars (pace latent: small k = fast) and a flat consolidation until t. Because the leg always ends
    # >= 16 bars before t, disp_1 / disp_4 / disp_16 of the base arm carry no information about k by construction; only
    # durations / grammar of the challenger (and weakly the shape levels) can see it.
    Lm = rng.integers(20, 33, size=n)
    k_leg = 4 + (rng.random(n) * (Lm - 16 - 4 + 1)).astype(np.int64)
    D = np.abs(1.6 + 0.4 * rng.standard_normal(n))
    psig = 0.15 * np.exp(0.35 * q)
    bar_idx = np.arange(N_PAST)[None, :]
    low_pos = (N_PAST - 1) - Lm
    in_leg = (bar_idx > low_pos[:, None]) & (bar_idx <= (low_pos + k_leg)[:, None])
    drift_bar = np.where(in_leg, (D / k_leg)[:, None], np.where(bar_idx <= low_pos[:, None], -0.04, 0.0))
    gaps = rng.standard_normal((n, N_PAST)) * 0.10 * psig[:, None]
    sub_inc = (drift_bar / N_SUB)[:, :, None] + rng.standard_normal((n, N_PAST, N_SUB)) * (psig[:, None, None] / math.sqrt(N_SUB))
    net = gaps + sub_inc.sum(axis=2)
    C = 100.0 + np.cumsum(net, axis=1)
    Cp = np.empty_like(C); Cp[:, 0] = 100.0; Cp[:, 1:] = C[:, :-1]
    O = Cp + gaps
    sc = O[:, :, None] + np.cumsum(sub_inc, axis=2)
    H = np.maximum(O, sc.max(axis=2)) + np.abs(rng.standard_normal((n, N_PAST))) * 0.05 * psig[:, None]
    L = np.minimum(O, sc.min(axis=2)) - np.abs(rng.standard_normal((n, N_PAST))) * 0.05 * psig[:, None]
    if env.endswith("P2_neg_ctrl"):
        # pure past-path scale shift (no future signal): stretch ranges only
        H = H + 0.15 * psig[:, None]; L = L - 0.15 * psig[:, None]
    t = np.full(n, N_PAST - 1, dtype=np.int64)
    ct = C[:, -1]
    disp1 = ct - C[:, -2]; disp4 = ct - C[:, -5]; disp16 = ct - C[:, -17]
    V = np.column_stack([b, q, b * b, q * q, b * q, disp1, disp4, disp16, np.abs(disp16)])
    if env.endswith("N2_step"):
        V = np.column_stack([V, (tf == 2).astype(np.float64), (tf == 2) * q])
    # shape (B_pace) + pace via the SAME vectorized operator used on real data (row-wise on each path)
    SP = np.zeros((n, 10))
    flatC = C.reshape(-1)
    t_flat = np.arange(n) * N_PAST + (N_PAST - 1)
    # rows are independent paths: run the operator with a flattened array but window never crosses (t-32 >= row start)
    SP = fnp.ev11_shape_pace_np(flatC, t_flat, np.ones(n, dtype=np.int64), np.ones(n))
    # ---- future 32-bar path ----
    u_pace = -(k_leg - 4.0 - 0.5 * (Lm - 16 - 4).astype(np.float64)) / 3.0
    if env.endswith("_N0"):
        fsig = np.full(n, 0.22); bdrift = np.zeros(n); rho_w, rho_s = 0.0, 0.0
    elif env.endswith("_N1"):
        fsig = 0.22 * np.exp(0.18 * b + 0.22 * q); bdrift = 0.01 * b; rho_w, rho_s = 0.40, 0.0
    elif env.endswith("_N2"):
        fsig = 0.22 * np.exp(0.22 * b + 0.28 * q + 0.10 * b * q + 0.08 * q * q); bdrift = 0.015 * b + 0.01 * q; rho_w, rho_s = 0.25, 0.05
    elif env.endswith("N2_step"):
        stp = ((q < -0.65) & (tf == 2)).astype(np.float64)
        fsig = 0.22 * np.exp(0.35 * stp + 0.15 * q); bdrift = 0.03 * stp; rho_w, rho_s = 0.25, 0.05
    elif env.endswith("_N3"):
        fsig = 0.22 * np.exp(0.18 * b + 0.22 * q); bdrift = 0.01 * b; rho_w, rho_s = 0.30, 0.20
    elif env.endswith("_N4"):
        fsig = 0.22 * np.exp(0.15 * b + 0.20 * q); bdrift = -0.025 + (year - 2016) / 7.0 * 0.05; rho_w, rho_s = 0.25, 0.05
    elif env.endswith("P2_neg_ctrl"):
        fsig = 0.22 * np.exp(0.15 * b + 0.18 * q); bdrift = -0.03 + (year - 2016) / 7.0 * 0.06; rho_w, rho_s = 0.25, 0.05
    elif env.endswith("P1_delta") or env.endswith("P1_2delta"):
        fsig = 0.22 * np.exp(0.18 * b + 0.22 * q); bdrift = 0.01 * b + float(gamma) * u_pace; rho_w, rho_s = 0.25, 0.05
    else:
        raise ValueError(env)
    eps_i = rng.standard_normal((n, N_FUT, N_SUB))
    if rho_w > 0 or rho_s > 0:
        ew = rng.standard_normal((wv["tw"], N_FUT, N_SUB)); es = rng.standard_normal((96, N_FUT, N_SUB))
        eps = math.sqrt(rho_w) * ew[wv["wave_id"]] + math.sqrt(rho_s) * es[wv["sync30"]] + math.sqrt(max(1e-6, 1 - rho_w - rho_s)) * eps_i
    else:
        eps = eps_i
    fg = rng.standard_normal((n, N_FUT)) * (0.12 * fsig[:, None])
    si = (bdrift[:, None, None] / N_SUB) + eps * (fsig[:, None, None] / math.sqrt(N_SUB))
    spread = np.abs(rng.standard_normal((n, N_FUT, N_SUB))) * (0.20 * fsig[:, None, None])
    Cf = np.cumsum(fg + si.sum(axis=2), axis=1)
    Of = np.empty_like(Cf); Of[:, 0] = fg[:, 0]; Of[:, 1:] = Cf[:, :-1] + fg[:, 1:]
    scl = Of[:, :, None] + np.cumsum(si, axis=2)
    sop = np.empty_like(scl); sop[:, :, 0] = Of; sop[:, :, 1:] = scl[:, :, :-1]
    sh = (np.maximum(sop, scl) + spread).reshape(n, -1)
    sl = (np.minimum(sop, scl) - spread).reshape(n, -1)
    hu = sh >= 1.5; hd = sl <= -1.0
    au = hu.any(axis=1); ad = hd.any(axis=1)
    fu = np.where(au, hu.argmax(axis=1), 10**6); fd = np.where(ad, hd.argmax(axis=1), 10**6)
    y = np.full(n, FP_UNRESOLVED_DRIFT, dtype=np.int64)
    y[fu < fd] = FP_CLEAN_ADVANCE
    y[fd < fu] = FP_EARLY_BREAKDOWN
    y[(fu == fd) & au] = FP_AMBIGUOUS_SAME_BAR
    return {"year": year, "wave_id": wv["wave_id"], "sym30": wv["sym30"], "sync30": wv["sync30"], "w": wv["w"],
            "V": V, "SP": SP, "O": O, "H": H, "L": L, "C": C, "y": y}


def synth_grammar(ds: Dict[str, Any], train_mask: np.ndarray) -> np.ndarray:
    """Fold-refitted grammar on synthetic paths (A = 1 per bar; transitions only from training paths)."""
    O, H, L, C = ds["O"], ds["H"], ds["L"], ds["C"]
    n = C.shape[0]
    dC = np.zeros_like(C); dC[:, 1:] = C[:, 1:] - C[:, :-1]
    rng_ = H - L
    bf = np.where(rng_ > 0, np.abs(C - O) / np.where(rng_ > 0, rng_, 1.0), 0.0)
    desc = {"dsign": np.sign(dC).reshape(-1), "x_abs": np.abs(dC).reshape(-1), "bf": bf.reshape(-1),
            "zero_rng": (rng_ <= 0).reshape(-1), "wdiff": (np.minimum(O, C) - L - (H - np.maximum(O, C))).reshape(-1),
            "rr": rng_.reshape(-1)}
    valid = np.ones((n, N_PAST), dtype=bool); valid[:, 0] = False
    desc["valid"] = valid.reshape(-1)
    tm_rows = np.repeat(train_mask, N_PAST)
    fitm = desc["valid"] & tm_rows
    thr = fnp.fit_grammar_thresholds(desc["x_abs"], desc["bf"], desc["rr"], fitm)
    sym = fnp.bar_symbols(desc, thr, 1.0).reshape(n, N_PAST)
    # transitions from training paths only (each path an independent sequence; vectorized counting)
    St = sym[train_mask]
    K = pc.EV11_N_SYM
    c1 = np.zeros((K, K)); c2 = np.zeros((K, K, K))
    a1, b1 = St[:, :-1].reshape(-1), St[:, 1:].reshape(-1)
    ok1 = (a1 >= 0) & (b1 >= 0)
    np.add.at(c1, (a1[ok1], b1[ok1]), 1.0)
    a2, b2, c2_ = St[:, :-2].reshape(-1), St[:, 1:-1].reshape(-1), St[:, 2:].reshape(-1)
    ok2 = (a2 >= 0) & (b2 >= 0) & (c2_ >= 0)
    np.add.at(c2, (a2[ok2], b2[ok2], c2_[ok2]), 1.0)
    al = pc.EV11_SMOOTH_ALPHA
    lp1 = np.log((c1 + al) / (c1.sum(axis=1, keepdims=True) + al * K))
    lp2 = np.log((c2 + al) / (c2.sum(axis=2, keepdims=True) + al * K))
    flat = sym.reshape(-1)
    t_flat = np.arange(n) * N_PAST + (N_PAST - 1)
    return fnp.grammar_row_features(flat, t_flat, lp1, lp2)


def run_ev11_synth_round(env: str, seed: int, gamma: float = 0.0) -> Tuple[float, float, float, bool, bool]:
    rng = np.random.default_rng(seed)
    ds = generate_ev11_g2(env, rng, gamma)
    year, w, y = ds["year"], ds["w"], ds["y"]
    Xb_all = np.column_stack([ds["V"], ds["SP"][:, :7]])
    va_l, pb_l, pc_l = [], [], []
    gram_cache: Dict[int, np.ndarray] = {}

    def _gram(cut: int) -> np.ndarray:
        if cut not in gram_cache:
            gram_cache[cut] = synth_grammar(ds, year < cut)
        return gram_cache[cut]

    for v in pc.OUTER_VAL_YEARS:
        tr, va, itr, iva = year < v, year == v, year < v - 1, year == v - 1
        Xc_o = np.column_stack([Xb_all, ds["SP"][:, 7:], _gram(v)])
        Xc_i = np.column_stack([Xb_all, ds["SP"][:, 7:], _gram(v - 1)])
        Xbtr, Xbva = _std_pair(Xb_all, w, tr, va); Xbitr, Xbiva = _std_pair(Xb_all, w, itr, iva)
        Xctr, Xcva = _std_pair(Xc_o, w, tr, va); Xcitr, Xciva = _std_pair(Xc_i, w, itr, iva)
        pb, _ = _fit_select_g2_prestandardized(Xbtr, y[tr], w[tr], Xbitr, y[itr], w[itr], Xbiva, y[iva], w[iva], Xbva)
        pcd, _ = _fit_select_g2_prestandardized(Xctr, y[tr], w[tr], Xcitr, y[itr], w[itr], Xciva, y[iva], w[iva], Xcva)
        va_l.append(np.flatnonzero(va)); pb_l.append(pb); pc_l.append(pcd)
    va = np.concatenate(va_l)
    sch = {"block_32": ds["wave_id"][va], "symbol_x_30d": ds["sym30"][va], "sync_30d": ds["sync30"][va]}
    res = stratified_4yr_g2_test(year[va], y[va], np.concatenate(pc_l, axis=0), np.concatenate(pb_l, axis=0), w[va], sch,
                                 val_years=pc.OUTER_VAL_YEARS, active_ovr_classes=pc.ACTIVE_OVR_CLASSES, m_bonf=pc.FAMILY_M_U, n_classes=4)
    dm, bs, mc = float(res["delta_macro_ovr_auc"]), float(res["brier_skill"]), float(res["min_single_class_delta_auc"])
    rej_nom = bool(res["max_p_joint_1s"] <= pc.ALPHA_FAMILY and mc >= pc.G2_MIN_CLS_FLOOR)
    rej_promo = bool(dm >= pc.G2_DELTA_AUC and bs >= pc.G2_DELTA_BS and mc >= pc.G2_MIN_CLS_FLOOR
                     and res["min_lb_macro_bonf"] > 0.0 and res["min_lb_bs_bonf"] > 0.0)
    return dm, bs, mc, rej_nom, rej_promo


# =============================================================================================
# 4. Workers, gamma calibration and N-round environment runner (<= 4 workers)
# =============================================================================================

def worker_init_real(ctx: Dict[str, Any]) -> None:
    global _WORKER_REAL_CTX
    _WORKER_REAL_CTX = ctx


def worker_batch(args: Tuple[str, int, int, int, float]) -> List[Tuple[Any, ...]]:
    env, s0, s1, seed_base, gamma = args
    out = []
    for r in range(s0, s1):
        seed = seed_base + r
        if env in ("EV10_G1_v3A", "EV10_G1_v3B"):
            out.append(_eval_real_v3_round(env, seed))
        elif env.startswith("EV10_G1_"):
            out.append(run_ev10_synth_round(env, seed, gamma))
        else:
            out.append(run_ev11_synth_round(env, seed, gamma))
    return out


def calibrate_gamma(card: str, target: float, design_seed: int, ex: ProcessPoolExecutor, lo: float, hi: float,
                    rounds_per_iter: int = 16, iters: int = 12) -> Dict[str, Any]:
    env = "EV10_G1_P1_delta" if card == "EV10" else "EV11_G2_P1_delta"
    best = (0.5 * (lo + hi), 0.0, 0.0)
    per = max(1, rounds_per_iter // 4)
    trace = []
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        tasks = [(env, k * per, (k + 1) * per, design_seed, mid) for k in range(4)]
        vals = [x for b in ex.map(worker_batch, tasks) for x in b]
        if card == "EV10":
            md = float(np.mean([v[0] for v in vals])); ratio = md / target; best = (mid, md, 0.0)
        else:
            mdm = float(np.mean([v[0] for v in vals])); mbs = float(np.mean([v[1] for v in vals]))
            ratio = min(mdm / pc.G2_DELTA_AUC, mbs / pc.G2_DELTA_BS) * (pc.G2_DELTA_AUC / target)
            best = (mid, mdm, mbs)
        trace.append({"gamma": mid, "ratio": ratio})
        if abs(ratio - 1.0) <= 0.05:
            break
        if ratio < 1.0:
            lo = mid
        else:
            hi = mid
    out = {"card": card, "target": target, "calibrated_gamma": best[0], "design_seed": design_seed, "bisection_trace": trace}
    if card == "EV10":
        out["design_mean_delta_auc"] = best[1]
    else:
        out["design_mean_delta_macro_ovr_auc"] = best[1]; out["design_mean_brier_skill"] = best[2]
    return out


def run_env(env: str, n_rounds: int, gamma: float, ex: ProcessPoolExecutor, seed_root: int = pc.SEED_ROOT) -> Dict[str, Any]:
    seed_base = int(seed_root) + ENV_SEED_OFFSETS[env]
    chunk = max(1, (n_rounds + 15) // 16)
    tasks = [(env, s, min(n_rounds, s + chunk), seed_base, float(gamma)) for s in range(0, n_rounds, chunk)]
    rows = [x for b in ex.map(worker_batch, tasks) for x in b]
    if len(rows) != n_rounds:
        raise RuntimeError("missing rounds")
    is_g2 = env.startswith("EV11_")
    p1d = env.endswith("P1_delta"); p12 = env.endswith("P1_2delta")
    if not is_g2:
        k_nom = sum(1 for x in rows if x[1]); k_pro = sum(1 for x in rows if x[2]); dv = np.array([x[0] for x in rows])
        summ = {"mean_delta_auc": float(dv.mean()), "median_delta_auc": float(np.median(dv)), "std_delta_auc": float(dv.std(ddof=1)) if n_rounds > 1 else 0.0}
    else:
        k_nom = sum(1 for x in rows if x[3]); k_pro = sum(1 for x in rows if x[4])
        summ = {"mean_delta_macro_ovr_auc": float(np.mean([x[0] for x in rows])), "mean_brier_skill": float(np.mean([x[1] for x in rows])),
                "median_delta_macro_ovr_auc": float(np.median([x[0] for x in rows])), "mean_min_active_class_delta_auc": float(np.mean([x[2] for x in rows]))}
    if p1d:
        primary = evaluate_power_gate_2000(k_nom, n_rounds); info = evaluate_power_gate_2000(k_pro, n_rounds)
        prim_kind, info_kind = "POWER_NOMINAL_REJECTION_AT_DELTA (binding)", "FULL_PROMOTION_AT_DELTA (informational, ADV-RT-U20-06)"
    elif p12:
        primary = evaluate_power_gate_2000(k_pro, n_rounds); info = evaluate_power_gate_2000(k_nom, n_rounds)
        prim_kind, info_kind = "FULL_PROMOTION_AT_2DELTA (binding)", "NOMINAL_REJECTION_AT_2DELTA (informational)"
    else:
        primary = evaluate_fp_gate_2000(k_nom, n_rounds); info = evaluate_fp_gate_2000(k_pro, n_rounds)
        prim_kind, info_kind = "FALSE_POSITIVE_NOMINAL_REJECTION (binding)", "FALSE_FULL_PROMOTION (informational)"
    out = {"env_name": env, "n_rounds": n_rounds, "seed_base": seed_base, "gamma": gamma, "nominal_reject_count": k_nom,
           "full_promotion_count": k_pro, "binding_gate": primary, "binding_gate_kind": prim_kind,
           "informational_gate": info, "informational_gate_kind": info_kind, "verdict": primary["verdict"]}
    out.update(summ)
    return out
