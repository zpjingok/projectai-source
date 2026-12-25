"""Control-N3_v3 coherent synthetic 4-state parent-child OHLC path generator & calibration engine (`P1`)
for Package 05 / EV14 (`U_SLOT_03_EV14`, `G2`, slot 3 of `m_U = 6`).

Coherent parent-child OHLC path generator (`D1.2 §3.4`):
  * Generates per-wave synthetic 240m parent OHLC paths of 20 bars ending at just-closed parent bar t=19.
  * Bar t=19 is coherently aggregated from 4 chronological 60m child bars (exact O=O_0, H=max H_k,
    L=min L_k, C=C_3) with a T02-style chronological ordering latent `u_ord` that swaps early vs late child
    momentum/range while keeping the unordered multiset & parent C_t - C_{t-1} invariant.
  * Models realistic incomplete-child session tails (~32% of bars) where BOTH B_240 and C_240 fall back
    identically to pure-parent B0_parent (0 delta), matching the exact production EV14 fallback pipeline.
  * Generates future H8 = 8 parent bars x 4 causal 60m sub-steps -> exact 4-state first passage (+1.5A / -1.0A).
  * Null envs (`N0..N4, N2_step, P2_neg_ctrl`): future depends ONLY on B0_parent / B_240 visible state.
  * Power envs (`P1_delta, P1_2delta`): `u_ord` shifts future H8 drift by `gamma * u_ord`.
  * ADV-RT-PKG03-03: P0 bisection uses >= 64 rounds/iter + 128-round independent confirmation.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import math
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

import pkg05_core as pc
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
    "EV14_G2_N0": 7100000,
    "EV14_G2_N1": 7200000,
    "EV14_G2_N2": 7300000,
    "EV14_G2_N2_step": 7400000,
    "EV14_G2_N3": 7500000,
    "EV14_G2_N4": 7600000,
    "EV14_G2_P1_delta": 7700000,
    "EV14_G2_P1_2delta": 7800000,
    "EV14_G2_P2_neg_ctrl": 7900000,
}
DESIGN_SEED_OFFSETS: Dict[str, int] = {
    "EV14_delta": 8500000,
    "EV14_2delta": 8600000,
    "EV14_confirm_delta": 8700000,
    "EV14_confirm_2delta": 8800000,
}

N_PAST_PRE = 19
N_CHILD = 4
N_FUT = 8
N_SUB_FUT = 4
COMPLETE_4_RATE = 0.68


def _waves(rng: np.random.Generator, waves_per_year: int = 360, lens: Sequence[int] = (2, 2, 3)) -> Dict[str, np.ndarray]:
    years_all = np.arange(2016, 2024, dtype=np.int64)
    tw = len(years_all) * waves_per_year
    w_year = np.repeat(years_all, waves_per_year)
    w_sym = rng.integers(0, 10, size=tw)
    w_sync = (w_year - 2016) * 12 + rng.integers(0, 12, size=tw)
    w_len = rng.choice(np.array(lens, dtype=np.int64), size=tw)
    wid = np.repeat(np.arange(tw), w_len)
    return {
        "tw": tw,
        "wave_id": wid,
        "year": np.repeat(w_year, w_len),
        "sync30": np.repeat(w_sync, w_len),
        "sym30": np.repeat(w_sym * 100 + w_sync, w_len),
        "w": 1.0 / np.repeat(w_len.astype(np.float64), w_len),
        "n": int(w_len.sum()),
    }


def _std_pair(X: np.ndarray, w: np.ndarray, m_fit: np.ndarray, m_ap: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    wf = w[m_fit]
    ws = max(float(wf.sum()), 1e-15)
    mu = (wf @ X[m_fit]) / ws
    sd = np.sqrt(np.maximum((wf @ ((X[m_fit] - mu) ** 2)) / ws, 1e-24))
    return (X[m_fit] - mu) / sd, (X[m_ap] - mu) / sd


def _lexsort_4_triples_np(triples: np.ndarray) -> np.ndarray:
    """Vectorized lexicographical sort of 4 triples (n, 4, 3) -> (n, 12) matching Python sorted()."""
    n = triples.shape[0]
    # Use a small 4-element sorting network (5 comparisons) on lexicographical tuple order (disp, range, path)
    arr = triples.copy()

    def _cmp_swap(i: int, j: int) -> None:
        a = arr[:, i, :]
        b = arr[:, j, :]
        gt = (a[:, 0] > b[:, 0]) | ((a[:, 0] == b[:, 0]) & (a[:, 1] > b[:, 1])) | (
            (a[:, 0] == b[:, 0]) & (a[:, 1] == b[:, 1]) & (a[:, 2] > b[:, 2])
        )
        if np.any(gt):
            tmp = arr[gt, i, :].copy()
            arr[gt, i, :] = arr[gt, j, :]
            arr[gt, j, :] = tmp

    _cmp_swap(0, 2)
    _cmp_swap(1, 3)
    _cmp_swap(0, 1)
    _cmp_swap(2, 3)
    _cmp_swap(1, 2)
    return arr.reshape(n, 12)


def generate_ev14_g2(env: str, rng: np.random.Generator, gamma: float = 0.0, waves_per_year: int = 360) -> Dict[str, Any]:
    """Coherent parent-child 240m/60m OHLC path generator for EV14 G2."""
    wv = _waves(rng, waves_per_year=waves_per_year)
    n = wv["n"]
    year = wv["year"]
    b = rng.standard_normal(n) * 0.5
    q = rng.standard_normal(n) * 0.45
    tf = rng.integers(0, 3, size=n) if env.endswith("N2_step") else np.ones(n, dtype=np.int64)
    c4 = rng.random(n) < COMPLETE_4_RATE

    # Past 19 parent 240m bars (indices 0..18)
    sig_pre = 0.50 * np.exp(0.22 * q)
    pre_dc = rng.standard_normal((n, N_PAST_PRE)) * sig_pre[:, None]
    C_pre = 100.0 + np.cumsum(pre_dc, axis=1)
    Cp_pre = np.empty_like(C_pre)
    Cp_pre[:, 0] = 100.0
    Cp_pre[:, 1:] = C_pre[:, :-1]
    O_pre = Cp_pre + rng.standard_normal((n, N_PAST_PRE)) * (0.12 * sig_pre[:, None])
    H_pre = np.maximum(O_pre, C_pre) + np.abs(rng.standard_normal((n, N_PAST_PRE))) * (0.35 * sig_pre[:, None])
    L_pre = np.minimum(O_pre, C_pre) - np.abs(rng.standard_normal((n, N_PAST_PRE))) * (0.35 * sig_pre[:, None])
    tr_pre = np.maximum(
        H_pre[:, 1:] - L_pre[:, 1:],
        np.maximum(np.abs(H_pre[:, 1:] - C_pre[:, :-1]), np.abs(L_pre[:, 1:] - C_pre[:, :-1])),
    )
    atr14_prev = np.maximum(tr_pre[:, -14:].mean(axis=1), 1e-4)
    atr60_prev = np.maximum(tr_pre.mean(axis=1) * np.exp(-0.18 * q), 1e-4)

    # Current parent bar t = 19 aggregated coherently from 4 chronological 60m child bars
    # Latent chronological order signal u_ord ~ N(0, 1), strictly orthogonal to (b, q, parent disp)
    u_ord = rng.standard_normal(n)
    c_m1 = C_pre[:, -1]
    o_t = c_m1 + rng.standard_normal(n) * (0.12 * atr60_prev)

    # Construct 4 child increments with T02-like early/late symmetry:
    # sum of the order perturbation across children 0 and 3 is EXACTLY 0 (leaves total disp & multiset invariant under sign flip!)
    base_ch_dc = rng.standard_normal((n, N_CHILD)) * (0.28 * atr60_prev[:, None])
    ord_step = 0.42 * u_ord * atr60_prev  # negative early, positive late when u_ord > 0
    ch_dc = base_ch_dc.copy()
    ch_dc[:, 0] -= ord_step
    ch_dc[:, 3] += ord_step
    ch_dc[:, 1] -= 0.35 * ord_step
    ch_dc[:, 2] += 0.35 * ord_step

    ch_c = o_t[:, None] + np.cumsum(ch_dc, axis=1)
    ch_o = np.empty_like(ch_c)
    ch_o[:, 0] = o_t
    ch_o[:, 1:] = ch_c[:, :-1]
    sp_u = np.abs(rng.standard_normal((n, N_CHILD))) * (0.18 * atr60_prev[:, None])
    sp_d = np.abs(rng.standard_normal((n, N_CHILD))) * (0.18 * atr60_prev[:, None])
    # Also T02-style wick range asymmetry between child 0 and child 3 (exact same pair of wicks swapped by sign(u_ord))
    w_hi = np.abs(u_ord) * 0.30 * atr60_prev
    pos_u = u_ord >= 0.0
    sp_u[:, 3] += np.where(pos_u, w_hi, 0.0)
    sp_u[:, 0] += np.where(~pos_u, w_hi, 0.0)

    if env.endswith("P2_neg_ctrl"):
        # Pure scale/shift noise on child highs/lows ONLY (zero future signal!)
        sp_u = sp_u + 0.25 * atr60_prev[:, None]
        sp_d = sp_d + 0.25 * atr60_prev[:, None]

    ch_h = np.maximum(ch_o, ch_c) + sp_u
    ch_l = np.minimum(ch_o, ch_c) - sp_d

    # Exact coherent parent OHLC from children
    h_t = ch_h.max(axis=1)
    l_t = ch_l.min(axis=1)
    c_t = ch_c[:, -1]
    tr_t = np.maximum(h_t - l_t, np.maximum(np.abs(h_t - c_m1), np.abs(l_t - c_m1)))
    A = np.maximum((59.0 * atr60_prev + tr_t) / 60.0, 1e-4)

    # ---- B0_parent features (shared parent-only block) ----
    disp_1 = (c_t - c_m1) / A
    disp_4 = (c_t - C_pre[:, -4]) / A
    disp_16 = (c_t - C_pre[:, -16]) / A
    body_t = (c_t - o_t) / A
    gap_t = (o_t - c_m1) / A
    wick_asym = ((np.minimum(o_t, c_t) - l_t) - (h_t - np.maximum(o_t, c_t))) / A
    rng_t = (h_t - l_t) / A
    lo20 = np.minimum(L_pre.min(axis=1), l_t)
    hi20 = np.maximum(H_pre.max(axis=1), h_t)
    pos20 = 2.0 * (c_t - lo20) / np.maximum(hi20 - lo20, 1e-12) - 1.0
    path16 = np.sum(np.abs(np.diff(C_pre[:, -16:], axis=1)), axis=1) + np.abs(c_t - c_m1)
    peff16 = (c_t - C_pre[:, -16]) / np.maximum(path16, 1e-12)
    mr16 = (np.sum(H_pre[:, -15:] - L_pre[:, -15:], axis=1) + (h_t - l_t)) / (16.0 * A)
    log_a14_a60 = np.log(atr14_prev / A)
    X_parent = np.column_stack([
        b, q, b * b, q * q, b * q, log_a14_a60,
        disp_1, disp_4, disp_16, np.abs(disp_16),
        body_t, gap_t, wick_asym, rng_t, pos20, peff16, mr16,
        c4.astype(np.float64),
    ])
    if env.endswith("N2_step"):
        X_parent = np.column_stack([X_parent, (tf == 2).astype(np.float64), (tf == 2) * q])

    # ---- Child EV10 triples: (disp, range, path) / A, prior close = c_m1 for child 0 ----
    ch_prev_c = np.empty_like(ch_c)
    ch_prev_c[:, 0] = c_m1
    ch_prev_c[:, 1:] = ch_c[:, :-1]
    t_disp = (ch_c - ch_prev_c) / A[:, None]
    t_rng = (ch_h - ch_l) / A[:, None]
    t_path = np.abs(t_disp)
    triples = np.stack([t_disp, t_rng, t_path], axis=2)  # (n, 4, 3)

    X_ord = triples.reshape(n, 12)
    X_ms = _lexsort_4_triples_np(triples)

    X_b240 = np.column_stack([X_parent, X_ms])
    X_c240 = np.column_stack([X_parent, X_ord])

    # ---- Future H8 = 8 parent bars x 4 causal 60m sub-steps (in units of A) ----
    if env.endswith("_N0"):
        fsig = np.full(n, 0.56); bdrift = np.zeros(n); rho_w, rho_s = 0.0, 0.0
    elif env.endswith("_N1"):
        fsig = 0.56 * np.exp(0.15 * b + 0.18 * q); bdrift = 0.02 * b - 0.015 * disp_1; rho_w, rho_s = 0.40, 0.0
    elif env.endswith("_N2"):
        fsig = 0.56 * np.exp(0.18 * b + 0.22 * q + 0.08 * b * q + 0.06 * q * q)
        bdrift = 0.025 * b + 0.015 * q - 0.02 * disp_1
        rho_w, rho_s = 0.25, 0.05
    elif env.endswith("N2_step"):
        stp = ((q < -0.65) & (tf == 2)).astype(np.float64)
        fsig = 0.56 * np.exp(0.30 * stp + 0.14 * q); bdrift = 0.05 * stp - 0.015 * disp_1; rho_w, rho_s = 0.25, 0.05
    elif env.endswith("_N3"):
        fsig = 0.56 * np.exp(0.15 * b + 0.18 * q); bdrift = 0.02 * b - 0.015 * disp_1; rho_w, rho_s = 0.30, 0.20
    elif env.endswith("_N4"):
        fsig = 0.56 * np.exp(0.14 * b + 0.16 * q); bdrift = -0.04 + (year - 2016) / 7.0 * 0.08; rho_w, rho_s = 0.25, 0.05
    elif env.endswith("P2_neg_ctrl"):
        fsig = 0.56 * np.exp(0.14 * b + 0.16 * q); bdrift = -0.045 + (year - 2016) / 7.0 * 0.09; rho_w, rho_s = 0.25, 0.05
    elif env.endswith("P1_delta") or env.endswith("P1_2delta"):
        fsig = 0.56 * np.exp(0.15 * b + 0.18 * q)
        # Signal acts on complete-4-child bars via chronological order u_ord (invisible to B_240 multiset!)
        bdrift = 0.02 * b - 0.015 * disp_1 + np.where(c4, float(gamma) * u_ord, 0.0)
        rho_w, rho_s = 0.25, 0.05
    else:
        raise ValueError("Unknown env: " + env)

    eps_i = rng.standard_normal((n, N_FUT, N_SUB_FUT))
    if rho_w > 0.0 or rho_s > 0.0:
        ew = rng.standard_normal((wv["tw"], N_FUT, N_SUB_FUT))
        es = rng.standard_normal((96, N_FUT, N_SUB_FUT))
        eps = (
            math.sqrt(rho_w) * ew[wv["wave_id"]]
            + math.sqrt(rho_s) * es[wv["sync30"]]
            + math.sqrt(max(1e-6, 1.0 - rho_w - rho_s)) * eps_i
        )
    else:
        eps = eps_i
    fg = rng.standard_normal((n, N_FUT)) * (0.12 * fsig[:, None])
    si = (bdrift[:, None, None] / float(N_SUB_FUT)) + eps * (fsig[:, None, None] / math.sqrt(float(N_SUB_FUT)))
    spread = np.abs(rng.standard_normal((n, N_FUT, N_SUB_FUT))) * (0.20 * fsig[:, None, None])
    Cf = np.cumsum(fg + si.sum(axis=2), axis=1)
    Of = np.empty_like(Cf)
    Of[:, 0] = fg[:, 0]
    Of[:, 1:] = Cf[:, :-1] + fg[:, 1:]
    scl = Of[:, :, None] + np.cumsum(si, axis=2)
    sop = np.empty_like(scl)
    sop[:, :, 0] = Of
    sop[:, :, 1:] = scl[:, :, :-1]
    sh = (np.maximum(sop, scl) + spread).reshape(n, -1)
    sl = (np.minimum(sop, scl) - spread).reshape(n, -1)
    hu = sh >= pc.UP_WALL_A
    hd = sl <= -pc.DN_WALL_A
    au = hu.any(axis=1)
    ad = hd.any(axis=1)
    fu = np.where(au, hu.argmax(axis=1), 10**6)
    fd = np.where(ad, hd.argmax(axis=1), 10**6)
    y = np.full(n, FP_UNRESOLVED_DRIFT, dtype=np.int64)
    y[fu < fd] = FP_CLEAN_ADVANCE
    y[fd < fu] = FP_EARLY_BREAKDOWN
    y[(fu == fd) & au] = FP_AMBIGUOUS_SAME_BAR

    return {
        "year": year,
        "wave_id": wv["wave_id"],
        "sym30": wv["sym30"],
        "sync30": wv["sync30"],
        "w": wv["w"],
        "c4": c4,
        "X_parent": X_parent,
        "X_base": X_b240,
        "X_cand": X_c240,
        "y": y,
    }


def run_ev14_synth_round(env: str, seed: int, gamma: float = 0.0) -> Tuple[float, float, float, bool, bool]:
    rng = np.random.default_rng(seed)
    ds = generate_ev14_g2(env, rng, gamma)
    year, w, y, c4 = ds["year"], ds["w"], ds["y"], ds["c4"]
    Xp, Xb, Xc = ds["X_parent"], ds["X_base"], ds["X_cand"]
    va_l, pb_l, pc_l = [], [], []
    for v in pc.OUTER_VAL_YEARS:
        tr_all, va_all = (year < v), (year == v)
        itr_all, iva_all = (year < v - 1), (year == v - 1)
        # 1. Pure-parent fallback B0_parent on ALL rows
        Xptr, Xpva = _std_pair(Xp, w, tr_all, va_all)
        Xpitr, Xpiva = _std_pair(Xp, w, itr_all, iva_all)
        p0, _ = _fit_select_g2_prestandardized(
            Xptr, y[tr_all], w[tr_all], Xpitr, y[itr_all], w[itr_all], Xpiva, y[iva_all], w[iva_all], Xpva
        )
        # 2. B_240 and C_240 fitted on complete-4-child rows; identical fallback to p0 on incomplete rows
        tr4, va4 = tr_all & c4, va_all & c4
        itr4, iva4 = itr_all & c4, iva_all & c4
        Xbtr, Xbva = _std_pair(Xb, w, tr4, va4)
        Xbitr, Xbiva = _std_pair(Xb, w, itr4, iva4)
        Xctr, Xcva = _std_pair(Xc, w, tr4, va4)
        Xcitr, Xciva = _std_pair(Xc, w, itr4, iva4)
        pb4, _ = _fit_select_g2_prestandardized(
            Xbtr, y[tr4], w[tr4], Xbitr, y[itr4], w[itr4], Xbiva, y[iva4], w[iva4], Xbva
        )
        pc4, _ = _fit_select_g2_prestandardized(
            Xctr, y[tr4], w[tr4], Xcitr, y[itr4], w[itr4], Xciva, y[iva4], w[iva4], Xcva
        )
        pb = p0.copy()
        pcd = p0.copy()
        c4_va = c4[va_all]
        pb[c4_va] = pb4
        pcd[c4_va] = pc4
        va_l.append(np.flatnonzero(va_all))
        pb_l.append(pb)
        pc_l.append(pcd)

    va = np.concatenate(va_l)
    sch = {"block_8_240m": ds["wave_id"][va], "symbol_x_30d": ds["sym30"][va], "sync_30d": ds["sync30"][va]}
    res = stratified_4yr_g2_test(
        year[va], y[va], np.concatenate(pc_l, axis=0), np.concatenate(pb_l, axis=0), w[va], sch,
        val_years=pc.OUTER_VAL_YEARS, active_ovr_classes=pc.ACTIVE_OVR_CLASSES, m_bonf=pc.FAMILY_M_U, n_classes=4,
    )
    dm = float(res["delta_macro_ovr_auc"])
    bs = float(res["brier_skill"])
    mc = float(res["min_single_class_delta_auc"])
    rej_nom = bool(res["max_p_joint_1s"] <= pc.ALPHA_FAMILY and mc >= pc.G2_MIN_CLS_FLOOR)
    rej_promo = bool(
        dm >= pc.G2_DELTA_AUC and bs >= pc.G2_DELTA_BS and mc >= pc.G2_MIN_CLS_FLOOR
        and res["min_lb_macro_bonf"] > 0.0 and res["min_lb_bs_bonf"] > 0.0
    )
    return dm, bs, mc, rej_nom, rej_promo


def worker_batch(args: Tuple[str, int, int, int, float]) -> List[Tuple[float, float, float, bool, bool]]:
    env, s0, s1, seed_base, gamma = args
    return [run_ev14_synth_round(env, seed_base + r, gamma) for r in range(s0, s1)]


def calibrate_gamma_ev14(
    target_mult: float, design_seed: int, confirm_seed: int, ex: ProcessPoolExecutor,
    lo: float = 0.0, hi: float = 0.60, rounds_per_iter: int = 64, iters: int = 12, confirm_rounds: int = 128,
) -> Dict[str, Any]:
    """ADV-RT-PKG03-03 hardened bisection: >= 64 rounds per iter + 128-round independent confirmation."""
    assert rounds_per_iter >= 64, "ADV-RT-PKG03-03 requires >= 64 bisection rounds"
    env = "EV14_G2_P1_delta" if target_mult <= 1.5 else "EV14_G2_P1_2delta"
    t_auc = target_mult * pc.G2_DELTA_AUC
    t_bs = target_mult * pc.G2_DELTA_BS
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


def run_env(env: str, n_rounds: int, gamma: float, ex: ProcessPoolExecutor, seed_root: int = pc.SEED_ROOT) -> Dict[str, Any]:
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
        "env_name": env,
        "n_rounds": n_rounds,
        "seed_base": seed_base,
        "gamma": gamma,
        "nominal_reject_count": k_nom,
        "full_promotion_count": k_pro,
        "binding_gate": primary,
        "binding_gate_kind": prim_kind,
        "informational_gate": info,
        "informational_gate_kind": info_kind,
        "verdict": primary["verdict"],
    }
    out.update(summ)
    return out
