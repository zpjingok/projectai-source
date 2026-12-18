"""Control-N3_v3 coherent synthetic 4-state OHLC shock-bar path generator & calibration engine (`P1`)
for Package 04 / EV16 (G2, slot 4 of m_U = 6).

Coherent synthetic OHLC shock-bar path generator (`D1.2 §3.4`):
  * Generates realistic per-wave synthetic 60m OHLC paths of length N_PAST = 36 bars ending at a causal
    big-bar shock bar t = 35 with D8_shock = |C_t - O_t| / ATR24(t-1) >= 1.5 AND N_SUB_5M = 12 chronological
    causal 5m sub-bars strictly inside shock bar t.
  * Computes B_shock (D8_shock + background volatility b, q, b^2, q^2, b*q, log_atr24_prev_atr60) vs
    C_shock (B_shock + 5m shock-bar microstructure + pre-shock 4x8 segments / compression / wicks / consec).
  * Generates future N_FUT = 32 bars (N_SUB = 4 sub-steps each) -> exact 4-state first-passage labels
    (+1.5A / -1.0A, same sub-step -> AMBIGUOUS_SAME_BAR).
  * Null environments (N0..N4, N2_step, P2_neg_ctrl): future depends ONLY on B_shock-visible state.
  * Power environments (P1_delta, P1_2delta): latent shock microstructure & pre-shock quality u_shock
    (orthogonal to B_shock) shifts future drift by gamma * u_shock.
  * ADV-RT-PKG03-03 hardening: P0 bisection uses >= 64 rounds/iter + 128-round confirmation!
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import math
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

import ev16_core as ec
from u20_core import (
    FP_AMBIGUOUS_SAME_BAR,
    FP_CLEAN_ADVANCE,
    FP_EARLY_BREAKDOWN,
    FP_UNRESOLVED_DRIFT,
    evaluate_fp_gate_2000,
    evaluate_power_gate_2000,
)
from u20_models_np import stratified_4yr_g2_test
from u20_p1_engine import _fit_select_g2_prestandardized

ENV_SEED_OFFSETS: Dict[str, int] = {
    "EV16_G2_N0": 6100000,
    "EV16_G2_N1": 6200000,
    "EV16_G2_N2": 6300000,
    "EV16_G2_N2_step": 6400000,
    "EV16_G2_N3": 6500000,
    "EV16_G2_N4": 6600000,
    "EV16_G2_P1_delta": 6700000,
    "EV16_G2_P1_2delta": 6800000,
    "EV16_G2_P2_neg_ctrl": 6900000,
}
DESIGN_SEED_OFFSETS: Dict[str, int] = {
    "EV16_delta": 8100000,
    "EV16_2delta": 8200000,
    "EV16_confirm_delta": 8300000,
    "EV16_confirm_2delta": 8400000,
}

N_PAST_PRE = 35  # bars 0..34 before shock bar t = 35 (total 36 bars)
N_SUB_5M = 12
N_FUT = 32
N_SUB_FUT = 4


def _waves(rng: np.random.Generator, waves_per_year: int = 380, lens: Sequence[int] = (1, 1, 2, 2)) -> Dict[str, np.ndarray]:
    years_all = np.arange(2016, 2024, dtype=np.int64)
    tw = len(years_all) * waves_per_year
    w_year = np.repeat(years_all, waves_per_year)
    w_sym = rng.integers(0, 10, size=tw)
    w_sync = (w_year - 2016) * 12 + rng.integers(0, 12, size=tw)
    w_len = rng.choice(np.array(lens, dtype=np.int64), size=tw)
    wid = np.repeat(np.arange(tw), w_len)
    return {
        "tw": tw, "wave_id": wid, "year": np.repeat(w_year, w_len),
        "sync30": np.repeat(w_sync, w_len), "sym30": np.repeat(w_sym * 100 + w_sync, w_len),
        "w": 1.0 / np.repeat(w_len.astype(np.float64), w_len), "n": int(w_len.sum()),
    }


def _std_pair(X: np.ndarray, w: np.ndarray, m_fit: np.ndarray, m_ap: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    wf = w[m_fit]
    ws = max(float(wf.sum()), 1e-15)
    mu = (wf @ X[m_fit]) / ws
    sd = np.sqrt(np.maximum((wf @ ((X[m_fit] - mu) ** 2)) / ws, 1e-24))
    return (X[m_fit] - mu) / sd, (X[m_ap] - mu) / sd


def generate_ev16_g2(env: str, rng: np.random.Generator, gamma: float = 0.0, waves_per_year: int = 380) -> Dict[str, Any]:
    """Coherent synthetic 4-state OHLC shock-bar path generator (exact D8_shock >= 1.5, causal 5m sub-bars,
    pre-shock 4x8 segments, future 32-bar OHLC sub-step first-passage).
    """
    wv = _waves(rng, waves_per_year=waves_per_year)
    n = wv["n"]
    year = wv["year"]
    b = rng.standard_normal(n) * 0.5
    q = rng.standard_normal(n) * 0.45
    tf = rng.integers(0, 3, size=n) if env.endswith("N2_step") else np.ones(n, dtype=np.int64)

    # Latent shock microstructure quality u_m5 ~ N(0, 1), strictly orthogonal to (b, q, D8_shock)
    u_m5 = rng.standard_normal(n)
    d8_shock = 1.5 + rng.exponential(0.65, size=n)
    # Pre-shock 35 bars (indices 0..34) with unit scale ATR60 ~ 1.0
    sig_pre = 0.25 * np.exp(0.25 * q)
    # Pre-shock 35-bar closes & ranges (bars 0..34)
    pre_dc = rng.standard_normal((n, N_PAST_PRE)) * sig_pre[:, None]
    # Add weak orthogonal pre-shock drift component correlated with u_m5 only in late pre-shock
    pre_dc[:, -8:] += (0.04 * u_m5)[:, None] * sig_pre[:, None]
    C_pre = 100.0 + np.cumsum(pre_dc, axis=1)
    Cp_pre = np.empty_like(C_pre)
    Cp_pre[:, 0] = 100.0
    Cp_pre[:, 1:] = C_pre[:, :-1]
    O_pre = Cp_pre + rng.standard_normal((n, N_PAST_PRE)) * (0.08 * sig_pre[:, None])
    H_pre = np.maximum(O_pre, C_pre) + np.abs(rng.standard_normal((n, N_PAST_PRE))) * (0.35 * sig_pre[:, None])
    L_pre = np.minimum(O_pre, C_pre) - np.abs(rng.standard_normal((n, N_PAST_PRE))) * (0.35 * sig_pre[:, None])
    # Exact causal ATR24(t-1) over bars 11..34 (24 bars)
    tr_pre = np.maximum(H_pre[:, 1:] - L_pre[:, 1:],
                        np.maximum(np.abs(H_pre[:, 1:] - C_pre[:, :-1]), np.abs(L_pre[:, 1:] - C_pre[:, :-1])))
    atr24_prev = np.maximum(tr_pre[:, -24:].mean(axis=1), 1e-4)
    atr14_prev = np.maximum(tr_pre[:, -14:].mean(axis=1), 1e-4)
    atr60_prev = np.maximum(tr_pre.mean(axis=1) * np.exp(-0.20 * q), 1e-4)

    # Shock bar t = 35 with exact |C_t - O_t| / ATR24(t-1) = d8_shock >= 1.5 (s = +1 by mirror symmetry)
    o_t = C_pre[:, -1] + rng.standard_normal(n) * (0.10 * atr24_prev)
    body_t = d8_shock * atr24_prev
    c_t = o_t + body_t

    # Causal 12 x 5m sub-bars inside shock bar t = 35 shaped by u_m5 (exact net close = c_t)
    frac_late = 1.0 / (1.0 + np.exp(-0.85 * u_m5))  # high u_m5 => late push, clean close near high
    early_tot = (1.0 - frac_late) * body_t
    late_tot = frac_late * body_t
    # Counter-excursion Dip early when u_m5 < 0 vs clean push when u_m5 > 0
    sub_noise = rng.standard_normal((n, N_SUB_5M)) * (0.14 * atr24_prev[:, None])
    # Adjust sub_noise per half to preserve exact early_tot and late_tot
    sub_inc = np.empty((n, N_SUB_5M), dtype=np.float64)
    e_raw = (early_tot / 6.0)[:, None] + sub_noise[:, :6]
    e_raw -= (e_raw.sum(axis=1, keepdims=True) - early_tot[:, None]) / 6.0
    l_raw = (late_tot / 6.0)[:, None] + sub_noise[:, 6:]
    l_raw -= (l_raw.sum(axis=1, keepdims=True) - late_tot[:, None]) / 6.0
    sub_inc[:, :6] = e_raw
    sub_inc[:, 6:] = l_raw
    sub_c = o_t[:, None] + np.cumsum(sub_inc, axis=1)
    sub_o = np.empty_like(sub_c)
    sub_o[:, 0] = o_t
    sub_o[:, 1:] = sub_c[:, :-1]
    # Add overshoot/wick inversely related to u_m5 (fade wick on early spike when u_m5 < 0)
    fade_wick = np.maximum(0.0, -u_m5) * 0.25 * atr24_prev
    sub_sp = np.abs(rng.standard_normal((n, N_SUB_5M))) * (0.10 * atr24_prev[:, None])
    sub_h = np.maximum(sub_o, sub_c) + sub_sp
    sub_l = np.minimum(sub_o, sub_c) - sub_sp
    sub_h[:, 2] += fade_wick
    sub_l[:, 1] -= np.maximum(0.0, -u_m5) * 0.20 * atr24_prev
    if env.endswith("P2_neg_ctrl"):
        # Pure scale distortion of candidate features only (zero future signal!)
        sub_h = sub_h + 0.15 * atr24_prev[:, None]
        sub_l = sub_l - 0.15 * atr24_prev[:, None]

    h_t = np.maximum(sub_h.max(axis=1), np.maximum(o_t, c_t))
    l_t = np.minimum(sub_l.min(axis=1), np.minimum(o_t, c_t))
    tr_t = np.maximum(h_t - l_t, np.maximum(np.abs(h_t - C_pre[:, -1]), np.abs(l_t - C_pre[:, -1])))
    A = np.maximum((59.0 * atr60_prev + tr_t) / 60.0, 1e-4)

    # ---- B_shock features (7 continuous cols; +2 for N2_step) ----
    log_a24p_a60 = np.log(atr24_prev / A)
    Xb = np.column_stack([d8_shock, b, q, b * b, q * q, b * q, log_a24p_a60])
    if env.endswith("N2_step"):
        Xb = np.column_stack([Xb, (tf == 2).astype(np.float64), (tf == 2) * q])

    # ---- C_shock candidate delta features (exact EV16 formulas, vectorized) ----
    # 5m micro (5 continuous features; mask_missing = 0 on all synthetic)
    fav_exc = sub_h - o_t[:, None]
    i_peak = np.argmax(fav_exc, axis=1)
    m5_peak_time = (i_peak.astype(np.float64) + 0.5) / float(N_SUB_5M)
    m5_max_counter = np.maximum(0.0, np.max(o_t[:, None] - sub_l, axis=1)) / A
    sub_rng = np.maximum(sub_h.max(axis=1) - sub_l.min(axis=1), 1e-12)
    c_mid = sub_c[:, N_SUB_5M // 2 - 1]
    m5_late_vs_early = ((c_t - c_mid) - (c_mid - o_t)) / sub_rng
    m5_close_near = 2.0 * (c_t - sub_l.min(axis=1)) / sub_rng - 1.0
    m5_path = np.abs(sub_c[:, 0] - o_t) + np.sum(np.abs(np.diff(sub_c, axis=1)), axis=1)
    m5_path_eff = np.where(m5_path > 0.0, (c_t - o_t) / np.where(m5_path > 0.0, m5_path, 1.0), 0.0)

    # Pre-shock 4x8 segments ending at t-1 (C_pre indices 2 -> 10 -> 18 -> 26 -> 34)
    segs = []
    for k in range(4):
        a_i = 2 + k * 8
        b_i = a_i + 8
        dk = (C_pre[:, b_i] - C_pre[:, a_i]) / A
        rk = (H_pre[:, a_i + 1: b_i + 1].max(axis=1) - L_pre[:, a_i + 1: b_i + 1].min(axis=1)) / A
        pk = np.sum(np.abs(np.diff(C_pre[:, a_i: b_i + 1], axis=1)), axis=1) / A
        segs.extend([dk, rk, pk])
    pre_p = np.sum(np.abs(np.diff(C_pre[:, 2:19], axis=1)), axis=1)
    post_p = np.sum(np.abs(np.diff(C_pre[:, 18:35], axis=1)), axis=1)
    pre_post_ratio = (post_p - pre_p) / np.maximum(pre_p + post_p, 1e-12)
    pre_comp = np.log(atr14_prev / atr60_prev)
    fav_wick = (h_t - np.maximum(o_t, c_t)) / A
    adv_wick = (np.minimum(o_t, c_t) - l_t) / A
    rng_t = np.maximum(h_t - l_t, 1e-12)
    shock_cpos = 2.0 * (c_t - l_t) / rng_t - 1.0
    # Consecutive same-dir closes ending at bar 34 (vectorized over last 16 bars)
    dc_pos = (np.diff(C_pre, axis=1) > 0.0)[:, ::-1]
    consec = np.where(np.all(dc_pos, axis=1), dc_pos.shape[1], np.argmin(dc_pos, axis=1)).astype(np.float64) / 32.0

    X_delta = np.column_stack([
        m5_peak_time, m5_max_counter, m5_late_vs_early, m5_close_near, m5_path_eff,
        *segs, pre_comp, fav_wick, adv_wick, shock_cpos, consec, pre_post_ratio,
    ])
    Xc = np.column_stack([Xb, X_delta])

    # ---- Future 32-bar OHLC path (in units of A) -> exact 4-state first-passage ----
    d8_c = d8_shock - 2.15
    if env.endswith("_N0"):
        fsig = np.full(n, 0.24); bdrift = np.zeros(n); rho_w, rho_s = 0.0, 0.0
    elif env.endswith("_N1"):
        fsig = 0.24 * np.exp(0.16 * b + 0.20 * q); bdrift = 0.01 * b - 0.01 * d8_c; rho_w, rho_s = 0.40, 0.0
    elif env.endswith("_N2"):
        fsig = 0.24 * np.exp(0.20 * b + 0.25 * q + 0.10 * b * q + 0.08 * q * q)
        bdrift = 0.015 * b + 0.01 * q - 0.015 * d8_c
        rho_w, rho_s = 0.25, 0.05
    elif env.endswith("N2_step"):
        stp = ((q < -0.65) & (tf == 2)).astype(np.float64)
        fsig = 0.24 * np.exp(0.32 * stp + 0.15 * q); bdrift = 0.03 * stp - 0.01 * d8_c; rho_w, rho_s = 0.25, 0.05
    elif env.endswith("_N3"):
        fsig = 0.24 * np.exp(0.16 * b + 0.20 * q); bdrift = 0.01 * b - 0.01 * d8_c; rho_w, rho_s = 0.30, 0.20
    elif env.endswith("_N4"):
        fsig = 0.24 * np.exp(0.15 * b + 0.18 * q); bdrift = -0.025 + (year - 2016) / 7.0 * 0.05; rho_w, rho_s = 0.25, 0.05
    elif env.endswith("P2_neg_ctrl"):
        fsig = 0.24 * np.exp(0.15 * b + 0.18 * q); bdrift = -0.03 + (year - 2016) / 7.0 * 0.06; rho_w, rho_s = 0.25, 0.05
    elif env.endswith("P1_delta") or env.endswith("P1_2delta"):
        fsig = 0.24 * np.exp(0.16 * b + 0.20 * q)
        bdrift = 0.01 * b - 0.01 * d8_c + float(gamma) * u_m5
        rho_w, rho_s = 0.25, 0.05
    else:
        raise ValueError("Unknown env: " + env)

    eps_i = rng.standard_normal((n, N_FUT, N_SUB_FUT))
    if rho_w > 0.0 or rho_s > 0.0:
        ew = rng.standard_normal((wv["tw"], N_FUT, N_SUB_FUT))
        es = rng.standard_normal((96, N_FUT, N_SUB_FUT))
        eps = math.sqrt(rho_w) * ew[wv["wave_id"]] + math.sqrt(rho_s) * es[wv["sync30"]] + math.sqrt(max(1e-6, 1.0 - rho_w - rho_s)) * eps_i
    else:
        eps = eps_i
    fg = rng.standard_normal((n, N_FUT)) * (0.12 * fsig[:, None])
    si = (bdrift[:, None, None] / float(N_SUB_FUT)) + eps * (fsig[:, None, None] / math.sqrt(float(N_SUB_FUT)))
    spread = np.abs(rng.standard_normal((n, N_FUT, N_SUB_FUT))) * (0.20 * fsig[:, None, None])
    Cf = np.cumsum(fg + si.sum(axis=2), axis=1)
    Of = np.empty_like(Cf); Of[:, 0] = fg[:, 0]; Of[:, 1:] = Cf[:, :-1] + fg[:, 1:]
    scl = Of[:, :, None] + np.cumsum(si, axis=2)
    sop = np.empty_like(scl); sop[:, :, 0] = Of; sop[:, :, 1:] = scl[:, :, :-1]
    sh = (np.maximum(sop, scl) + spread).reshape(n, -1)
    sl = (np.minimum(sop, scl) - spread).reshape(n, -1)
    hu = sh >= 1.5
    hd = sl <= -1.0
    au = hu.any(axis=1)
    ad = hd.any(axis=1)
    fu = np.where(au, hu.argmax(axis=1), 10**6)
    fd = np.where(ad, hd.argmax(axis=1), 10**6)
    y = np.full(n, FP_UNRESOLVED_DRIFT, dtype=np.int64)
    y[fu < fd] = FP_CLEAN_ADVANCE
    y[fd < fu] = FP_EARLY_BREAKDOWN
    y[(fu == fd) & au] = FP_AMBIGUOUS_SAME_BAR

    return {
        "year": year, "wave_id": wv["wave_id"], "sym30": wv["sym30"], "sync30": wv["sync30"],
        "w": wv["w"], "X_base": Xb, "X_cand": Xc, "y": y,
    }


def run_ev16_synth_round(env: str, seed: int, gamma: float = 0.0) -> Tuple[float, float, float, bool, bool]:
    rng = np.random.default_rng(seed)
    ds = generate_ev16_g2(env, rng, gamma)
    year, w, y = ds["year"], ds["w"], ds["y"]
    Xb, Xc = ds["X_base"], ds["X_cand"]
    va_l, pb_l, pc_l = [], [], []
    for v in ec.OUTER_VAL_YEARS:
        tr, va, itr, iva = year < v, year == v, year < v - 1, year == v - 1
        Xbtr, Xbva = _std_pair(Xb, w, tr, va)
        Xbitr, Xbiva = _std_pair(Xb, w, itr, iva)
        Xctr, Xcva = _std_pair(Xc, w, tr, va)
        Xcitr, Xciva = _std_pair(Xc, w, itr, iva)
        pb, _ = _fit_select_g2_prestandardized(Xbtr, y[tr], w[tr], Xbitr, y[itr], w[itr], Xbiva, y[iva], w[iva], Xbva)
        pcd, _ = _fit_select_g2_prestandardized(Xctr, y[tr], w[tr], Xcitr, y[itr], w[itr], Xciva, y[iva], w[iva], Xcva)
        va_l.append(np.flatnonzero(va)); pb_l.append(pb); pc_l.append(pcd)
    va = np.concatenate(va_l)
    sch = {"block_32": ds["wave_id"][va], "symbol_x_30d": ds["sym30"][va], "sync_30d": ds["sync30"][va]}
    res = stratified_4yr_g2_test(
        year[va], y[va], np.concatenate(pc_l, axis=0), np.concatenate(pb_l, axis=0), w[va], sch,
        val_years=ec.OUTER_VAL_YEARS, active_ovr_classes=ec.ACTIVE_OVR_CLASSES, m_bonf=ec.FAMILY_M_U, n_classes=4,
    )
    dm = float(res["delta_macro_ovr_auc"])
    bs = float(res["brier_skill"])
    mc = float(res["min_single_class_delta_auc"])
    rej_nom = bool(res["max_p_joint_1s"] <= ec.ALPHA_FAMILY and mc >= ec.G2_MIN_CLS_FLOOR)
    rej_promo = bool(
        dm >= ec.G2_DELTA_AUC and bs >= ec.G2_DELTA_BS and mc >= ec.G2_MIN_CLS_FLOOR
        and res["min_lb_macro_bonf"] > 0.0 and res["min_lb_bs_bonf"] > 0.0
    )
    return dm, bs, mc, rej_nom, rej_promo


def worker_batch(args: Tuple[str, int, int, int, float]) -> List[Tuple[float, float, float, bool, bool]]:
    env, s0, s1, seed_base, gamma = args
    return [run_ev16_synth_round(env, seed_base + r, gamma) for r in range(s0, s1)]


def calibrate_gamma_ev16(
    target_mult: float, design_seed: int, confirm_seed: int, ex: ProcessPoolExecutor,
    lo: float = 0.0, hi: float = 0.35, rounds_per_iter: int = 64, iters: int = 12, confirm_rounds: int = 128,
) -> Dict[str, Any]:
    """ADV-RT-PKG03-03 hardened bisection: >= 64 rounds per iter + 128-round confirmation.

    target_mult = 1.0 for P1_delta (delta = +0.020), 2.0 for P1_2delta (2delta = +0.040).
    Calibrates so min(mean_dmacro / (target_mult * 0.020), mean_brier_skill / (target_mult * 0.020))
    targets 1.03 (just above 1.0, within +/- 3%) so N=2,000 cannot undershoot due to MC noise.
    """
    assert rounds_per_iter >= 64, "ADV-RT-PKG03-03 requires >= 64 bisection rounds"
    env = "EV16_G2_P1_delta" if target_mult <= 1.5 else "EV16_G2_P1_2delta"
    t_auc = target_mult * ec.G2_DELTA_AUC
    t_bs = target_mult * ec.G2_DELTA_BS
    target_ratio = 1.03
    per = rounds_per_iter // 4
    trace: List[Dict[str, Any]] = []
    best = (0.5 * (lo + hi), 0.0, 0.0, 0.0)
    for it in range(iters):
        mid = 0.5 * (lo + hi)
        tasks = [(env, k * per, (k + 1) * per, design_seed + it * 1000, mid) for k in range(4)]
        vals = [x for b in ex.map(worker_batch, tasks) for x in b]
        mdm = float(np.mean([v[0] for v in vals]))
        mbs = float(np.mean([v[1] for v in vals]))
        ratio = min(mdm / t_auc, mbs / t_bs)
        best = (mid, mdm, mbs, ratio)
        trace.append({"iter": it, "gamma": mid, "mean_delta_macro": mdm, "mean_brier_skill": mbs, "binding_ratio": ratio})
        if abs(ratio - target_ratio) <= 0.03:
            break
        if ratio < target_ratio:
            lo = mid
        else:
            hi = mid
    # Independent 128-round confirmation
    per_c = confirm_rounds // 4
    c_tasks = [(env, k * per_c, (k + 1) * per_c, confirm_seed, best[0]) for k in range(4)]
    c_vals = [x for b in ex.map(worker_batch, c_tasks) for x in b]
    c_dm = float(np.mean([v[0] for v in c_vals]))
    c_bs = float(np.mean([v[1] for v in c_vals]))
    c_nom = sum(1 for v in c_vals if v[3])
    c_pro = sum(1 for v in c_vals if v[4])
    return {
        "env": env,
        "target_delta_macro": t_auc,
        "target_brier_skill": t_bs,
        "rounds_per_iter": rounds_per_iter,
        "confirm_rounds": confirm_rounds,
        "calibrated_gamma": best[0],
        "bisection_mean_delta_macro": best[1],
        "bisection_mean_brier_skill": best[2],
        "confirm_mean_delta_macro": c_dm,
        "confirm_mean_brier_skill": c_bs,
        "confirm_binding_ratio": min(c_dm / t_auc, c_bs / t_bs),
        "confirm_nominal_reject_rate": c_nom / float(confirm_rounds),
        "confirm_full_promotion_rate": c_pro / float(confirm_rounds),
        "bisection_trace": trace,
    }


def run_env(env: str, n_rounds: int, gamma: float, ex: ProcessPoolExecutor, seed_root: int = ec.SEED_ROOT) -> Dict[str, Any]:
    seed_base = int(seed_root) + ENV_SEED_OFFSETS[env]
    chunk = max(1, (n_rounds + 15) // 16)
    tasks = [(env, s, min(n_rounds, s + chunk), seed_base, float(gamma)) for s in range(0, n_rounds, chunk)]
    rows = [x for b in ex.map(worker_batch, tasks) for x in b]
    if len(rows) != n_rounds:
        raise RuntimeError("missing rounds in run_env")
    p1d = env.endswith("P1_delta")
    p12 = env.endswith("P1_2delta")
    k_nom = sum(1 for x in rows if x[3])
    k_pro = sum(1 for x in rows if x[4])
    summ = {
        "mean_delta_macro_ovr_auc": float(np.mean([x[0] for x in rows])),
        "median_delta_macro_ovr_auc": float(np.median([x[0] for x in rows])),
        "mean_brier_skill": float(np.mean([x[1] for x in rows])),
        "median_brier_skill": float(np.median([x[1] for x in rows])),
        "mean_min_active_class_delta_auc": float(np.mean([x[2] for x in rows])),
    }
    if p1d:
        primary = evaluate_power_gate_2000(k_nom, n_rounds)
        info = evaluate_power_gate_2000(k_pro, n_rounds)
        prim_kind = "POWER_NOMINAL_REJECTION_AT_DELTA (binding)"
        info_kind = "FULL_PROMOTION_AT_DELTA (informational)"
    elif p12:
        primary = evaluate_power_gate_2000(k_pro, n_rounds)
        info = evaluate_power_gate_2000(k_nom, n_rounds)
        prim_kind = "FULL_PROMOTION_AT_2DELTA (binding)"
        info_kind = "NOMINAL_REJECTION_AT_2DELTA (informational)"
    else:
        primary = evaluate_fp_gate_2000(k_nom, n_rounds)
        info = evaluate_fp_gate_2000(k_pro, n_rounds)
        prim_kind = "FALSE_POSITIVE_NOMINAL_REJECTION (binding)"
        info_kind = "FALSE_FULL_PROMOTION (informational)"
    out = {
        "env_name": env, "n_rounds": n_rounds, "seed_base": seed_base, "gamma": gamma,
        "nominal_reject_count": k_nom, "full_promotion_count": k_pro,
        "binding_gate": primary, "binding_gate_kind": prim_kind,
        "informational_gate": info, "informational_gate_kind": info_kind,
        "verdict": primary["verdict"],
    }
    out.update(summ)
    return out
