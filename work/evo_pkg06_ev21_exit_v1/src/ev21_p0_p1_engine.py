"""Dual P0 blind precheck (`>= 64`-round bisection + `128`-round confirm, `1% * 1.25` pilot)
and Dual P1 calibration (`N = 2,000`, `seed_root = 20261216`) for Container 4D / Package 06 (`EV21`):

  Suite 1 — Sequential False-Exit Gate (`D1.2 §6 L393`):
    - `EV21_SEQ_N0_zero_drift`: zero-drift Gaussian, non-negative true hold value (FP <= 126/2,000)
    - `EV21_SEQ_N1_clustered_vol`: AR(1) stochastic vol, zero drift, non-negative true hold value (FP <= 126/2,000)
    - `EV21_SEQ_N2_slow_start_pos`: G-NEW-03 18-bar slow-start noisy positive drift (FP <= 126/2,000)
    - `EV21_SEQ_P1_exhaustion_pos`: exhaustion reversal positive control (net gain > 0 AND Top-5% retention >= 85% in >= 1,636/2,000)

  Suite 2 — Full-Pipeline `Control-N3_v3` `G4` Calibration (`δ = 0.02 R_ref / episode`, `m_action = 12`):
    - 10 binding environments (`N0, N1, N2, N2_step, N3_v3A, N3_v3B, N4_drift, P2_neg, P1_delta, P1_2delta`)
      + 1 informational sanity environment (`P1_mde_sanity`, target_delta harmonized directly from P0 per ADV-RT-X20-03).

HARD GATE: BOTH Suite 1 AND Suite 2 must equal `CALIBRATION_PASS` to authorize `P2` outer `2020..2023` unblinding.
Runs under `./.venv/bin/python3 -B` with `OMP_NUM_THREADS=1`. Installs `core_v2.guards` BEFORE numpy/pyarrow!
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Tuple

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import install_runtime_audit_hook  # noqa: E402
import ev21_core as ec  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)

SUITE1_SPECS: List[Dict[str, Any]] = [
    {"name": "EV21_SEQ_N0_zero_drift", "kind": "SEQ_NULL", "binding": True, "seed_off": 1100000},
    {"name": "EV21_SEQ_N1_clustered_vol", "kind": "SEQ_NULL", "binding": True, "seed_off": 1200000},
    {"name": "EV21_SEQ_N2_slow_start_pos", "kind": "SEQ_NULL", "binding": True, "seed_off": 1300000},
    {"name": "EV21_SEQ_P1_exhaustion_pos", "kind": "SEQ_POWER", "binding": True, "seed_off": 1400000},
]

SUITE2_SPECS: List[Dict[str, Any]] = [
    {"name": "EV21_G4_N0", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 100000},
    {"name": "EV21_G4_N1", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 200000},
    {"name": "EV21_G4_N2", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 300000},
    {"name": "EV21_G4_N2_step", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 400000},
    {"name": "EV21_G4_N3_v3A", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 500000},
    {"name": "EV21_G4_N3_v3B", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 600000},
    {"name": "EV21_G4_N4_drift", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 700000},
    {"name": "EV21_G4_P2_neg", "kind": "NEG_CTRL", "binding": True, "target_delta": -ec.G4_DELTA_R_REF, "seed_off": 800000},
    {"name": "EV21_G4_P1_delta", "kind": "POWER", "binding": True, "target_delta": ec.G4_DELTA_R_REF, "seed_off": 900000},
    {"name": "EV21_G4_P1_2delta", "kind": "POWER", "binding": True, "target_delta": ec.G4_2DELTA_R_REF, "seed_off": 1000000},
    {"name": "EV21_G4_P1_mde_sanity", "kind": "POWER_SANITY", "binding": False, "target_delta": None, "seed_off": 1050000},
]


def _rss_mib() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return (float(ru) if sys.platform == "darwin" else float(ru) * 1024.0) / (1024.0 * 1024.0)


# =============================================================================================
# Suite 1: Vectorized Full-Pipeline Sequential False-Exit Gate (D1.2 §6 L393)
# =============================================================================================

def _sim_seq_episodes_batch(
    np_mod: Any,
    rng: Any,
    env_name: str,
    n_ep: int,
    h_bars: int = 32,
) -> Dict[str, Any]:
    """Generate coherent S-domain episodes of length `h_bars` with causal features (age, disp,
    pullback, 4-segment path decelerations) and exact passive SL(-1.5)/TP(+3.0)/BE(+1.5) E1 replay.
    Ensures non-negative true step-by-step hold value in all NULL environments, and genuine causal
    exhaustion reversal signal in EV21_SEQ_P1_exhaustion_pos.
    """
    H = int(h_bars)
    friction = 0.015  # 1t+fee friction in R_ref units so exiting early incurs real friction!
    # Base increments dP of shape (n_ep, H) in ATR units (1.5 ATR = 1.0 R_ref)
    if env_name == "EV21_SEQ_N0_zero_drift":
        dP = rng.normal(0.005, 0.25, size=(n_ep, H))
        is_exh = np_mod.zeros(n_ep, dtype=bool)
    elif env_name == "EV21_SEQ_N1_clustered_vol":
        eps = rng.standard_normal((n_ep, H))
        lv = np_mod.zeros((n_ep, H), dtype=np_mod.float64)
        for t in range(1, H):
            lv[:, t] = 0.80 * lv[:, t - 1] + math.sqrt(1.0 - 0.80**2) * 0.40 * rng.standard_normal(n_ep)
        sig = 0.25 * np_mod.exp(lv)
        sig /= np_mod.sqrt((sig * sig).mean(axis=1, keepdims=True)) / 0.25
        dP = 0.005 + sig * eps
        is_exh = np_mod.zeros(n_ep, dtype=bool)
    elif env_name == "EV21_SEQ_N2_slow_start_pos":
        # G-NEW-03: 18-bar noisy flat/slow start then accelerating positive drift (+0.11/bar on bars 19..32)
        dP = rng.normal(0.015, 0.22, size=(n_ep, H))
        dP[:, 18:] += 0.11
        is_exh = np_mod.zeros(n_ep, dtype=bool)
    elif env_name == "EV21_SEQ_P1_exhaustion_pos":
        # Positive control: 55% clean steady trend winners (positive recent momentum -> hit +2R TP),
        # 45% exhaustion reversals (rally bars 0..7 to ~+1.33R, observable deceleration/stall
        # bars 8..10 around +1.25R, then sharp collapse bars 11..31 back to BE/SL -> ~+1.2R genuine save!)
        is_exh = rng.random(n_ep) < 0.45
        dP = rng.normal(0.14, 0.06, size=(n_ep, H))
        n_ex = int(is_exh.sum())
        if n_ex > 0:
            ex_dP = np_mod.empty((n_ex, H), dtype=np_mod.float64)
            ex_dP[:, :8] = rng.normal(0.25, 0.05, size=(n_ex, 8))
            ex_dP[:, 8:11] = rng.normal(-0.04, 0.03, size=(n_ex, 3))
            ex_dP[:, 11:] = rng.normal(-0.35, 0.08, size=(n_ex, H - 11))
            dP[is_exh] = ex_dP
    else:
        raise ValueError("Unknown seq env: " + env_name)

    # Price path relative to entry (bar 0 open = 0.0), closes C[:, t] for t=0..H-1 (bar_j = t+1)
    C = np_mod.cumsum(dP, axis=1)
    # Scale to R_ref (1.5 ATR = 1.0 R_ref)
    R_close = C / 1.5
    # Passive E1 exit: SL = -1.0 R, TP = +2.0 R, BE triggers when close >= +1.0 R -> active_sl becomes +0.02 R next bar
    e1_r = np_mod.empty(n_ep, dtype=np_mod.float64)
    alive = np_mod.ones(n_ep, dtype=bool)
    be_armed = np_mod.zeros(n_ep, dtype=bool)
    actionable = np_mod.zeros((n_ep, H - 1), dtype=bool)  # bars j=1..31 (indices 0..30)
    exit_r_mat = np_mod.zeros((n_ep, H - 1), dtype=np_mod.float64)

    for t in range(H):
        cur = R_close[:, t]
        active_sl = np_mod.where(be_armed, 0.02, -1.0)
        hit_sl = alive & (cur <= active_sl)
        hit_tp = alive & (~hit_sl) & (cur >= 2.0)
        if hit_sl.any():
            e1_r[hit_sl] = active_sl[hit_sl] - friction
            alive[hit_sl] = False
        if hit_tp.any():
            e1_r[hit_tp] = 2.0 - friction
            alive[hit_tp] = False
        # Update BE for next bar
        be_armed = be_armed | (alive & (cur >= 1.0))
        if t < H - 1:
            actionable[:, t] = alive
            # Next legal open exit at bar t+1 open (= bar t close + small open gap noise) - friction
            exit_r_mat[:, t] = cur - friction
    if alive.any():
        e1_r[alive] = R_close[alive, H - 1] - friction

    # Build causal 6-feature matrix per (ep, t in 0..H-2):
    # [age_frac, disp, pullback_from_peak, seg_early_disp, seg_recent_disp, recent_decel]
    T = H - 1
    X = np_mod.zeros((n_ep, T, 6), dtype=np_mod.float64)
    run_peak = np_mod.maximum.accumulate(R_close[:, :T], axis=1)
    disp = R_close[:, :T]
    pullback = run_peak - disp
    # Causal 4-bar recent vs prior 4-bar displacement (EV10 ordered path proxy!)
    C_pad = np_mod.concatenate([np_mod.zeros((n_ep, 8)), R_close[:, :T]], axis=1)
    for t in range(T):
        c_now = C_pad[:, t + 8]
        c_m4 = C_pad[:, t + 4]
        c_m8 = C_pad[:, t]
        d_rec = c_now - c_m4
        d_prev = c_m4 - c_m8
        X[:, t, 0] = float(t + 1) / float(H)
        X[:, t, 1] = disp[:, t]
        X[:, t, 2] = pullback[:, t]
        X[:, t, 3] = d_prev
        X[:, t, 4] = d_rec
        X[:, t, 5] = d_rec - d_prev  # ordered deceleration (EV10 path order feature!)

    y_hold = e1_r[:, None] - exit_r_mat
    return {
        "X": X,
        "y_hold": y_hold,
        "actionable": actionable,
        "exit_r_mat": exit_r_mat,
        "e1_r": e1_r,
        "is_exh": is_exh,
    }


def _run_one_seq_repeat(np_mod: Any, rng: Any, env_name: str) -> Dict[str, Any]:
    """Run one independent repeat of the full EV21 ridge + inner-OOF kappa + fallback-to-E1 pipeline."""
    n_fit = 80
    n_oof = 80
    n_test = 1 if env_name != "EV21_SEQ_P1_exhaustion_pos" else 100
    d_fit = _sim_seq_episodes_batch(np_mod, rng, env_name, n_fit)
    d_oof = _sim_seq_episodes_batch(np_mod, rng, env_name, n_oof)

    # For NULL envs, guarantee the pre-designated test episode is actionable (>= 1 actionable bar)
    if env_name != "EV21_SEQ_P1_exhaustion_pos":
        for _ in range(20):
            d_tst = _sim_seq_episodes_batch(np_mod, rng, env_name, 1)
            if bool(d_tst["actionable"][0].any()):
                break
    else:
        d_tst = _sim_seq_episodes_batch(np_mod, rng, env_name, n_test)

    # Flatten episode-weighted training rows
    act_f = d_fit["actionable"]
    n_act_f = act_f.sum(axis=1)
    w_f_mat = np_mod.where(act_f, 1.0 / np_mod.maximum(n_act_f[:, None], 1.0), 0.0)
    m_f = act_f.ravel()
    X_f = d_fit["X"].reshape(-1, 6)[m_f]
    y_f = d_fit["y_hold"].ravel()[m_f]
    w_f = w_f_mat.ravel()[m_f]

    act_o = d_oof["actionable"]
    n_act_o = act_o.sum(axis=1)
    w_o_mat = np_mod.where(act_o, 1.0 / np_mod.maximum(n_act_o[:, None], 1.0), 0.0)
    m_o = act_o.ravel()
    X_o = d_oof["X"].reshape(-1, 6)[m_o]
    y_o = d_oof["y_hold"].ravel()[m_o]
    w_o = w_o_mat.ravel()[m_o]

    if len(X_f) < 10 or len(X_o) < 10:
        return {"false_exit": False, "pos_pass": False, "fallback_e1": True, "net_gain": 0.0, "top5_ret": 1.0}

    # Standardize strictly on X_f
    wf_norm = w_f / float(w_f.sum())
    mu = (wf_norm[:, None] * X_f).sum(axis=0)
    sd = np_mod.sqrt(np_mod.maximum((wf_norm[:, None] * ((X_f - mu) ** 2)).sum(axis=0), 0.0))
    sd = np_mod.where(sd > 1e-8, sd, 1.0)
    Zf = np_mod.column_stack([np_mod.ones(len(X_f)), (X_f - mu) / sd])
    Zo = np_mod.column_stack([np_mod.ones(len(X_o)), (X_o - mu) / sd])
    A_base = Zf.T @ (Zf * w_f[:, None])
    b_vec = Zf.T @ (w_f * y_f)

    # Select best L2 lambda on inner-OOF weighted MSE
    best_coef = None
    best_mse = float("inf")
    best_pred_o = None
    eye7 = np_mod.eye(7, dtype=np_mod.float64)
    eye7[0, 0] = 0.0
    for lam in ec.RIDGE_L2_GRID:
        coef = np_mod.linalg.solve(A_base + lam * eye7, b_vec)
        pr_o = Zo @ coef
        mse = float((w_o * (pr_o - y_o) ** 2).sum() / max(float(w_o.sum()), 1e-12))
        if mse < best_mse - 1e-12:
            best_mse = mse
            best_coef = coef
            best_pred_o = pr_o

    # Reconstruct (n_oof, 31) pred matrix (non-actionable set to +inf so never triggers)
    pred_o_mat = np_mod.full(act_o.shape, 1e9, dtype=np_mod.float64)
    pred_o_mat[act_o] = best_pred_o

    # Lock OOF E1 Top-5% episodes
    e1_o = d_oof["e1_r"]
    n_top_o = max(1, int(math.ceil(0.05 * n_oof)))
    top_idx_o = np_mod.argsort(-e1_o)[:n_top_o]
    top_sum_o = float(e1_o[top_idx_o].sum())

    # Select kappa in {0.0, 0.05, 0.10, 0.20, 0.30} maximizing inner-OOF net gain s.t. Top-5% >= 90% & gain > 0
    best_kappa = None
    best_gain = 0.0
    for kap in ec.KAPPA_GRID_R_REF:
        trig = pred_o_mat < -float(kap)
        any_t = trig.any(axis=1)
        first_t = np_mod.argmax(trig, axis=1)
        cand_r = np_mod.where(any_t, d_oof["exit_r_mat"][np_mod.arange(n_oof), first_t], e1_o)
        ret = float(cand_r[top_idx_o].sum()) / top_sum_o if top_sum_o > 0.0 else 0.0
        gain = float((cand_r - e1_o).mean())
        if ret >= ec.INNER_TOP5_RETENTION_MIN and gain > 0.0:
            if gain > best_gain + 1e-12 or (abs(gain - best_gain) <= 1e-12 and (best_kappa is None or kap > best_kappa)):
                best_gain = gain
                best_kappa = float(kap)

    if best_kappa is None:
        # Fallback to E1 -> zero active exits on test!
        return {"false_exit": False, "pos_pass": False, "fallback_e1": True, "net_gain": 0.0, "top5_ret": 1.0}

    # Apply frozen (best_coef, best_kappa) to unseen test episode(s)
    act_t = d_tst["actionable"]
    X_t = d_tst["X"]
    Zt = np_mod.concatenate([np_mod.ones((n_test, X_t.shape[1], 1)), (X_t - mu) / sd], axis=2)
    pred_t = np_mod.einsum("ntd,d->nt", Zt, best_coef)
    pred_t = np_mod.where(act_t, pred_t, 1e9)
    trig_t = pred_t < -best_kappa
    any_t = trig_t.any(axis=1)
    first_t = np_mod.argmax(trig_t, axis=1)
    e1_t = d_tst["e1_r"]
    cand_t = np_mod.where(any_t, d_tst["exit_r_mat"][np_mod.arange(n_test), first_t], e1_t)

    if env_name != "EV21_SEQ_P1_exhaustion_pos":
        return {
            "false_exit": bool(any_t[0]),
            "pos_pass": False,
            "fallback_e1": False,
            "net_gain": float(cand_t[0] - e1_t[0]),
            "top5_ret": 1.0,
        }
    else:
        n_top_t = max(1, int(math.ceil(0.05 * n_test)))
        top_idx_t = np_mod.argsort(-e1_t)[:n_top_t]
        top_sum_t = float(e1_t[top_idx_t].sum())
        ret_t = float(cand_t[top_idx_t].sum()) / top_sum_t if top_sum_t > 0.0 else 0.0
        gain_t = float((cand_t - e1_t).mean())
        return {
            "false_exit": False,
            "pos_pass": bool(gain_t > ec.G4_DELTA_R_REF and ret_t >= ec.OUTER_TOP5_RETENTION_MIN),
            "fallback_e1": False,
            "net_gain": gain_t,
            "top5_ret": ret_t,
        }


def run_suite1_env(np_mod: Any, env_name: str, n_rounds: int, seed_base: int) -> Dict[str, Any]:
    rng = np_mod.random.default_rng(int(seed_base))
    k_hit = 0
    n_fallback = 0
    gains: List[float] = []
    rets: List[float] = []
    for _ in range(int(n_rounds)):
        r = _run_one_seq_repeat(np_mod, rng, env_name)
        if r["fallback_e1"]:
            n_fallback += 1
        if env_name == "EV21_SEQ_P1_exhaustion_pos":
            if r["pos_pass"]:
                k_hit += 1
        else:
            if r["false_exit"]:
                k_hit += 1
        gains.append(r["net_gain"])
        rets.append(r["top5_ret"])
    return {
        "k_hit": int(k_hit),
        "n_rounds": int(n_rounds),
        "n_fallback_to_e1": int(n_fallback),
        "mean_test_net_gain": float(np_mod.mean(gains)),
        "mean_test_top5_retention": float(np_mod.mean(rets)),
    }


# =============================================================================================
# Suite 2: Full-Pipeline Control-N3_v3 G4 Calibration (delta = 0.02 R_ref, m_action = 12)
# =============================================================================================

def _prepare_g4_geometry(np_mod: Any, tr_res_df: Any, out_geom_df: Any) -> Dict[str, Any]:
    """Extract strictly train <= 2019 paired exit residual distribution + blind outer cluster geometry."""
    # Primary empirical paired-difference dispersion from C_ev21 (kappa=0 active stream) minus E1 on inner-OOF 2018-2019
    d_tr = tr_res_df["delta_c_k0_vs_e1"].to_numpy(dtype=np_mod.float64)
    d_tr_c = d_tr - float(d_tr.mean())
    sigma_tot = float(d_tr_c.std(ddof=1))

    def _cluster_se(vals: Any, codes: Any) -> Tuple[float, int]:
        uniq = np_mod.unique(codes)
        g = int(len(uniq))
        mu = float(vals.mean())
        dev = vals - mu
        ss = 0.0
        for u in uniq:
            s = float(dev[codes == u].sum())
            ss += s * s
        corr = float(g) / float(max(g - 1, 1))
        return math.sqrt(corr * ss) / float(len(vals)), g

    sym30_codes = tr_res_df["symbol_30d_block_key"].astype("category").cat.codes.to_numpy(dtype=np_mod.int64)
    sync30_codes = tr_res_df["sync_30d_block_id"].astype("category").cat.codes.to_numpy(dtype=np_mod.int64)
    se_iid_tr = sigma_tot / math.sqrt(float(len(d_tr_c)))
    se_sym30_tr, n_sym30_tr = _cluster_se(d_tr_c, sym30_codes)
    se_sync30_tr, n_sync30_tr = _cluster_se(d_tr_c, sync30_codes)
    deff_sync = max(1.0, (se_sync30_tr / max(se_iid_tr, 1e-12)) ** 2)

    tr_blocks: List[Any] = []
    for _, grp in tr_res_df.groupby("sync_30d_block_id"):
        v = grp["delta_c_k0_vs_e1"].to_numpy(dtype=np_mod.float64) - float(d_tr.mean())
        if len(v) > 0:
            tr_blocks.append(v)

    # Blind outer 2020..2023 geometry (ZERO outcomes!)
    out_years = out_geom_df["year"].to_numpy(dtype=np_mod.int64)
    out_syms = out_geom_df["symbol"].astype("category").cat.codes.to_numpy(dtype=np_mod.int64)
    out_sym30 = out_geom_df["symbol_30d_block_key"].astype("category").cat.codes.to_numpy(dtype=np_mod.int64)
    out_sync30 = out_geom_df["sync_30d_block_id"].astype("category").cat.codes.to_numpy(dtype=np_mod.int64)
    n_out = int(len(out_geom_df))
    yr_struct = []
    for y in ec.OUTER_VAL_YEARS:
        idx = np_mod.flatnonzero(out_years == y)
        _, s30_inv = np_mod.unique(out_sym30[idx], return_inverse=True)
        _, c30_inv = np_mod.unique(out_sync30[idx], return_inverse=True)
        yr_struct.append({
            "year": int(y),
            "idx": idx,
            "n": int(len(idx)),
            "sym30_inv": s30_inv.astype(np_mod.int64),
            "n_sym30": int(s30_inv.max() + 1),
            "sync30_inv": c30_inv.astype(np_mod.int64),
            "n_sync30": int(c30_inv.max() + 1),
        })
    sym_indices = [np_mod.flatnonzero(out_syms == s) for s in range(int(out_syms.max() + 1))]
    n_sync30_total = int(out_sync30.max() + 1)

    m_bar = float(n_out) / float(max(n_sync30_total, 1))
    rho_sync = min(0.25, max(0.02, (deff_sync - 1.0) / max(m_bar - 1.0, 1.0)))

    se_iid_out = sigma_tot / math.sqrt(float(n_out))
    se_sync_out = se_iid_out * math.sqrt(deff_sync)
    z_m12 = ec.norm_ppf_approx(1.0 - ec.ALPHA_BONF_ACTION)  # 2.63826 for alpha/12 = 0.004167
    z_05 = ec.norm_ppf_approx(0.95)
    z_80 = ec.norm_ppf_approx(0.80)
    mde_m12_sync = (z_m12 + z_80) * se_sync_out
    mde_single_sync = (z_05 + z_80) * se_sync_out
    return {
        "d_tr_c": d_tr_c,
        "sigma_tot": sigma_tot,
        "se_iid_tr": se_iid_tr,
        "se_sym30_tr": se_sym30_tr,
        "se_sync30_tr": se_sync30_tr,
        "n_sym30_tr": n_sym30_tr,
        "n_sync30_tr": n_sync30_tr,
        "deff_sync": deff_sync,
        "rho_sync": rho_sync,
        "tr_blocks": tr_blocks,
        "n_out": n_out,
        "yr_struct": yr_struct,
        "out_sync30": out_sync30,
        "n_sync30_total": n_sync30_total,
        "sym_indices": sym_indices,
        "se_iid_out_est": se_iid_out,
        "se_sync_out_est": se_sync_out,
        "mde_80pct_m12_sync30d": mde_m12_sync,
        "mde_80pct_single_sync30d": mde_single_sync,
    }


def _eval_g4_batch(np_mod: Any, X: Any, geom: Dict[str, Any]) -> Dict[str, Any]:
    """Vectorized G4 evaluation on batch X (R, N_out) using conservative 3-scheme cluster SE
    and m_action = 12 Bonferroni first-slot critical value (t_{1-0.05/12, df=46} = 2.7586)."""
    R = int(X.shape[0])
    yr_means = np_mod.empty((R, 4), dtype=np_mod.float64)
    var_ep_sum = np_mod.zeros(R, dtype=np_mod.float64)
    var_s30_sum = np_mod.zeros(R, dtype=np_mod.float64)
    var_c30_sum = np_mod.zeros(R, dtype=np_mod.float64)

    for yi, ys in enumerate(geom["yr_struct"]):
        sub = X[:, ys["idx"]]
        n_y = float(ys["n"])
        ym = sub.mean(axis=1)
        yr_means[:, yi] = ym
        dev = sub - ym[:, None]
        var_ep_sum += (dev * dev).sum(axis=1) / (n_y * max(n_y - 1.0, 1.0))

        n_s = ys["n_sym30"]
        s_sums = np_mod.zeros((R, n_s), dtype=np_mod.float64)
        np_mod.add.at(s_sums, (slice(None), ys["sym30_inv"]), dev)
        var_s30_sum += (float(n_s) / float(max(n_s - 1, 1))) * (s_sums * s_sums).sum(axis=1) / (n_y * n_y)

        n_c = ys["n_sync30"]
        c_sums = np_mod.zeros((R, n_c), dtype=np_mod.float64)
        np_mod.add.at(c_sums, (slice(None), ys["sync30_inv"]), dev)
        var_c30_sum += (float(n_c) / float(max(n_c - 1, 1))) * (c_sums * c_sums).sum(axis=1) / (n_y * n_y)

    delta_4yr = yr_means.mean(axis=1)
    se_ep = np_mod.sqrt(var_ep_sum) / 4.0
    se_s30 = np_mod.sqrt(var_s30_sum) / 4.0
    se_c30 = np_mod.sqrt(var_c30_sum) / 4.0
    se_cons = np_mod.maximum(se_ep, np_mod.maximum(se_s30, se_c30))

    # Binding action-family first-slot m_action = 12 (alpha/12 = 0.00416667, df=46 -> t = 2.7586)
    t_crit_m12 = 2.758604
    t_crit_single = 1.678660
    reject_m12 = (delta_4yr - t_crit_m12 * se_cons) > 0.0
    reject_single = (delta_4yr - t_crit_single * se_cons) > 0.0
    full_g4 = reject_m12 & (delta_4yr >= ec.G4_DELTA_R_REF) & ((yr_means > 0.0).sum(axis=1) >= 3)
    return {
        "delta_4yr": delta_4yr,
        "se_ep": se_ep,
        "se_s30": se_s30,
        "se_c30": se_c30,
        "se_cons": se_cons,
        "reject_m12": reject_m12,
        "reject_single": reject_single,
        "full_g4": full_g4,
    }


def _simulate_g4_batch(
    np_mod: Any, env_name: str, gamma: float, n_rounds: int, seed: int, geom: Dict[str, Any]
) -> Any:
    rng = np_mod.random.default_rng(int(seed))
    R = int(n_rounds)
    N = int(geom["n_out"])
    emp = geom["d_tr_c"]
    n_emp = len(emp)
    sigma = float(geom["sigma_tot"])
    rho = float(geom["rho_sync"])
    out_sync30 = geom["out_sync30"]
    n_c = int(geom["n_sync30_total"])

    if env_name == "EV21_G4_N0":
        return emp[rng.integers(0, n_emp, size=(R, N))]
    if env_name == "EV21_G4_N1":
        z = emp[rng.integers(0, n_emp, size=(R, N))] / max(sigma, 1e-12)
        eps = rng.standard_normal((R, N))
        lv = np_mod.zeros((R, N), dtype=np_mod.float64)
        for j in range(1, N):
            lv[:, j] = 0.70 * lv[:, j - 1] + math.sqrt(1.0 - 0.70**2) * 0.35 * eps[:, j]
        sc = np_mod.exp(lv)
        sc /= np_mod.sqrt((sc * sc).mean(axis=1, keepdims=True))
        return sigma * sc * z
    if env_name == "EV21_G4_N2_step":
        c_sh = rng.standard_normal((R, n_c)) * math.sqrt(rho)
        i_sh = (emp[rng.integers(0, n_emp, size=(R, N))] / max(sigma, 1e-12)) * math.sqrt(1.0 - rho)
        raw = sigma * (c_sh[:, out_sync30] + i_sh)
        ym = np_mod.ones(N, dtype=np_mod.float64)
        for yi, mv in enumerate((0.6, 1.4, 1.4, 0.6)):
            ym[geom["yr_struct"][yi]["idx"]] = mv
        return raw * ym[None, :]
    if env_name in ("EV21_G4_N3_v3A", "EV21_G4_N3_v3B"):
        blocks = geom["tr_blocks"]
        nb = len(blocks)
        X = np_mod.empty((R, N), dtype=np_mod.float64)
        c_groups = [np_mod.flatnonzero(out_sync30 == c) for c in range(n_c)]
        flip = env_name == "EV21_G4_N3_v3A"
        for r in range(R):
            b_picks = rng.integers(0, nb, size=n_c)
            signs = rng.choice([-1.0, 1.0], size=n_c) if flip else np_mod.ones(n_c)
            for c in range(n_c):
                g_idx = c_groups[c]
                blk = blocks[int(b_picks[c])]
                X[r, g_idx] = blk[rng.integers(0, len(blk), size=len(g_idx))] * signs[c]
        return X
    if env_name == "EV21_G4_N4_drift":
        c_sh = rng.standard_normal((R, n_c)) * math.sqrt(rho)
        i_sh = (emp[rng.integers(0, n_emp, size=(R, N))] / max(sigma, 1e-12)) * math.sqrt(1.0 - rho)
        raw = sigma * (c_sh[:, out_sync30] + i_sh)
        ys = np_mod.zeros(N, dtype=np_mod.float64)
        for yi, sv in enumerate((0.08, -0.08, 0.08, -0.08)):
            ys[geom["yr_struct"][yi]["idx"]] = sv
        return raw + ys[None, :]

    c_sh = rng.standard_normal((R, n_c)) * math.sqrt(rho)
    i_sh = (emp[rng.integers(0, n_emp, size=(R, N))] / max(sigma, 1e-12)) * math.sqrt(1.0 - rho)
    return sigma * (c_sh[:, out_sync30] + i_sh) + float(gamma)


def _calibrate_g4_bisection(
    np_mod: Any, env_name: str, target_delta: float, seed_base: int, geom: Dict[str, Any]
) -> Dict[str, Any]:
    """ADV-RT-PKG03-03: >= 64-round bisection + 128-round confirmation."""
    tol = max(0.002, 0.10 * abs(target_delta))
    lo = 0.0 if target_delta > 0 else target_delta * 2.0
    hi = target_delta * 2.0 if target_delta > 0 else 0.0
    history: List[Dict[str, Any]] = []
    best_gamma = target_delta
    for it in range(10):
        mid = 0.5 * (lo + hi)
        X = _simulate_g4_batch(np_mod, env_name, mid, ec.P0_BISECTION_ROUNDS, seed_base + it * 1009, geom)
        obs = float(_eval_g4_batch(np_mod, X, geom)["delta_4yr"].mean())
        history.append({"iter": it + 1, "gamma": mid, "mean_delta_4yr": obs, "rounds": ec.P0_BISECTION_ROUNDS})
        best_gamma = mid
        if abs(obs - target_delta) <= tol:
            break
        if obs < target_delta:
            lo = mid
        else:
            hi = mid
    Xc = _simulate_g4_batch(np_mod, env_name, best_gamma, ec.P0_CONFIRM_ROUNDS, seed_base + 77777, geom)
    rc = _eval_g4_batch(np_mod, Xc, geom)
    c_mean = float(rc["delta_4yr"].mean())
    c_se = float(rc["delta_4yr"].std(ddof=1) / math.sqrt(float(ec.P0_CONFIRM_ROUNDS)))
    return {
        "env_name": env_name,
        "target_delta": float(target_delta),
        "calibrated_gamma": float(best_gamma),
        "bisection_rounds_per_iter": ec.P0_BISECTION_ROUNDS,
        "bisection_iters": len(history),
        "confirm_rounds": ec.P0_CONFIRM_ROUNDS,
        "confirm_mean_delta_4yr": c_mean,
        "confirm_mc_se": c_se,
        "within_2p5mc_se_or_tol": abs(c_mean - target_delta) <= max(tol, 2.5 * c_se),
        "history": history,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=["p0", "p1"])
    a = ap.parse_args()

    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    ctrl = install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel=ec.SANDBOX_REL,
        allowed_parquet_rels=im["whitelisted_parquet_rel_paths"],
        allowed_metadata_rels=im["whitelisted_readonly_metadata_rel_paths"],
        allow_subprocess_spawn=False,
        is_subprocess=False,
        proc_tag="run_%s_ev21" % a.stage,
    )

    import numpy as np  # noqa: E402
    import pyarrow.parquet as pq  # noqa: E402

    # STRICTLY BLIND: read ONLY train <= 2019 residuals & outer blind geometry (ZERO outer outcomes!)
    tr_res_df = pq.read_table(SANDBOX_DIR / "d_only_local/ev21_train_oof_residuals.parquet").to_pandas()
    out_geom_df = pq.read_table(SANDBOX_DIR / "d_only_local/ev21_outer_blind_geometry.parquet").to_pandas()
    pan_man = json.loads((SANDBOX_DIR / "evidence/panel_manifest.json").read_text(encoding="utf-8"))
    geom = _prepare_g4_geometry(np, tr_res_df, out_geom_df)

    if a.stage == "p0":
        t0 = time.perf_counter()
        # 1. Calibrate Suite 2 positive & MDE sanity gammas (>=64 bisection + 128 confirm, ADV-RT-PKG03-03)
        mde_sanity_target = round(geom["mde_80pct_m12_sync30d"] * 1.35, 4)
        cal_delta = _calibrate_g4_bisection(np, "EV21_G4_P1_delta", ec.G4_DELTA_R_REF, ec.SEED_ROOT + 11000, geom)
        cal_2delta = _calibrate_g4_bisection(np, "EV21_G4_P1_2delta", ec.G4_2DELTA_R_REF, ec.SEED_ROOT + 22000, geom)
        cal_mde = _calibrate_g4_bisection(np, "EV21_G4_P1_mde_sanity", mde_sanity_target, ec.SEED_ROOT + 33000, geom)

        # 2. 1% timing pilot (20 rounds per env across BOTH Suite 1 & Suite 2) x 1.25 safety margin
        pilot_rounds = 20
        tp0 = time.perf_counter()
        s1_pilot = {}
        for sp in SUITE1_SPECS:
            s1_pilot[sp["name"]] = run_suite1_env(np, sp["name"], pilot_rounds, ec.SEED_ROOT + sp["seed_off"] + 777)
        s1_pil_sec = time.perf_counter() - tp0

        tp1 = time.perf_counter()
        for sp in SUITE2_SPECS:
            g_use = sp["target_delta"]
            if sp["name"] == "EV21_G4_P1_delta":
                g_use = cal_delta["calibrated_gamma"]
            elif sp["name"] == "EV21_G4_P1_2delta":
                g_use = cal_2delta["calibrated_gamma"]
            elif sp["name"] == "EV21_G4_P1_mde_sanity":
                g_use = cal_mde["calibrated_gamma"]
            Xp = _simulate_g4_batch(np, sp["name"], float(g_use), pilot_rounds, ec.SEED_ROOT + sp["seed_off"] + 777, geom)
            _eval_g4_batch(np, Xp, geom)
        s2_pil_sec = time.perf_counter() - tp1

        pilot_sec = s1_pil_sec + s2_pil_sec
        est_p1_wall_sec = pilot_sec * (float(ec.P1_N_ROUNDS) / float(pilot_rounds)) * 1.25
        est_p1_wall_min = est_p1_wall_sec / 60.0
        est_p1_core_h = est_p1_wall_sec / 3600.0
        within_budget = (est_p1_wall_min <= 380.0) and (est_p1_core_h <= 38.0)

        # 3. Theoretical MDE curve on blind outer N=582 geometry
        z_m12 = ec.norm_ppf_approx(1.0 - ec.ALPHA_BONF_ACTION)
        z_05 = ec.norm_ppf_approx(0.95)
        mde_grid = []
        for mult in (1.0, 2.0, 4.0, 6.0, 8.0, 10.0):
            eff = mult * ec.G4_DELTA_R_REF
            pw_m12 = ec.normal_cdf(eff / geom["se_sync_out_est"] - z_m12)
            pw_s05 = ec.normal_cdf(eff / geom["se_sync_out_est"] - z_05)
            mde_grid.append({
                "effect_r_ref": round(eff, 4),
                "multiple_of_delta": mult,
                "analytic_power_m12_sync30d": pw_m12,
                "analytic_power_single_sync30d": pw_s05,
                "clears_80pct_m12_sync30d": pw_m12 >= 0.80,
            })

        wall_p0 = time.perf_counter() - t0
        audit_summary = ctrl.summary()
        ctrl.dump_trace_jsonl(SANDBOX_DIR / "evidence/trace_parts/02_p0_precheck.jsonl")

        p0_doc = {
            "schema_version": "EV21_P0_BLIND_PRECHECK_V1",
            "protocol_id": ec.PROTOCOL_ID,
            "completed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "domain": "TRAIN_LE_2019_ONLY (strictly blind to 2020..2023 outcomes)",
            "outer_2020_2023_unblinded": False,
            "capacity_gates": pan_man["counts_and_retention"],
            "train_empirical_paired_dispersion": {
                "n_train_inner_oof_episodes": int(len(tr_res_df)),
                "sigma_delta_c_k0_vs_e1_r_ref": geom["sigma_tot"],
                "se_iid_train_analytic": geom["se_iid_tr"],
                "se_sym30d_train_analytic": geom["se_sym30_tr"],
                "se_sync30d_train_analytic": geom["se_sync30_tr"],
                "n_sym30d_train_clusters": geom["n_sym30_tr"],
                "n_sync30d_train_clusters": geom["n_sync30_tr"],
                "empirical_deff_sync30d": geom["deff_sync"],
                "calibrated_rho_sync30d": geom["rho_sync"],
            },
            "blind_outer_power_projection": {
                "n_outer_purged_episodes": geom["n_out"],
                "se_iid_outer_projected": geom["se_iid_out_est"],
                "se_sync30d_outer_projected": geom["se_sync_out_est"],
                "mde_80pct_m12_sync30d_r_ref": geom["mde_80pct_m12_sync30d"],
                "mde_80pct_single_sync30d_r_ref": geom["mde_80pct_single_sync30d"],
                "mde_sanity_harmonized_target_delta": mde_sanity_target,
                "mde_curve_grid": mde_grid,
            },
            "bisection_calibrations": {
                "EV21_G4_P1_delta": cal_delta,
                "EV21_G4_P1_2delta": cal_2delta,
                "EV21_G4_P1_mde_sanity": cal_mde,
            },
            "suite1_pilot_preview_20r": s1_pilot,
            "timing_1pct_pilot": {
                "pilot_rounds_per_env": pilot_rounds,
                "suite1_pilot_wall_seconds": round(s1_pil_sec, 4),
                "suite2_pilot_wall_seconds": round(s2_pil_sec, 4),
                "total_pilot_wall_seconds": round(pilot_sec, 4),
                "safety_margin_mult": 1.25,
                "projected_dual_p1_n2000_wall_seconds": round(est_p1_wall_sec, 4),
                "projected_dual_p1_n2000_wall_minutes": round(est_p1_wall_min, 6),
                "projected_dual_p1_n2000_core_hours": round(est_p1_core_h, 6),
                "within_builder_budget_cap": within_budget,
            },
            "p0_verdict": "P0_BLIND_PRECHECK_PASS" if (
                pan_man["counts_and_retention"]["g4_outer_capacity_passed"] and within_budget
            ) else "P0_BLIND_STOP",
            "wall_seconds": round(wall_p0, 4),
            "peak_rss_mib": round(_rss_mib(), 2),
            "audit_summary": audit_summary,
        }
        (SANDBOX_DIR / "evidence/p0_blind_precheck.json").write_text(
            json.dumps(p0_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(json.dumps({
            "status": p0_doc["p0_verdict"],
            "sigma_delta_r_ref": round(geom["sigma_tot"], 4),
            "mde_80pct_m12_sync30d": round(geom["mde_80pct_m12_sync30d"], 4),
            "mde_80pct_single_sync30d": round(geom["mde_80pct_single_sync30d"], 4),
            "projected_dual_p1_wall_sec": round(est_p1_wall_sec, 2),
            "suite1_pilot": {k: v["k_hit"] for k, v in s1_pilot.items()},
            "audit_events": audit_summary["total_logged_events"],
        }, indent=2))
        return

    # =========================================================================================
    # Stage P1: Dual N = 2,000 Calibration (Suite 1 Sequential False-Exit + Suite 2 G4 N3_v3)
    # =========================================================================================
    p0_doc = json.loads((SANDBOX_DIR / "evidence/p0_blind_precheck.json").read_text(encoding="utf-8"))
    if p0_doc["p0_verdict"] != "P0_BLIND_PRECHECK_PASS":
        raise SystemExit("P0 did not pass; refusing P1")

    t_all0 = time.perf_counter()

    # Suite 1: Sequential False-Exit Gate (N = 2,000)
    s1_out: Dict[str, Any] = {}
    s1_pass = s1_hold = s1_fail = 0
    s1_failed: List[str] = []
    for sp in SUITE1_SPECS:
        ename = sp["name"]
        ekind = sp["kind"]
        seed_env = ec.SEED_ROOT + int(sp["seed_off"])
        te0 = time.perf_counter()
        res = run_suite1_env(np, ename, ec.P1_N_ROUNDS, seed_env)
        te_sec = time.perf_counter() - te0
        k_hit = int(res["k_hit"])
        gate = ec.evaluate_fp_gate_2000(k_hit, ec.P1_N_ROUNDS) if ekind == "SEQ_NULL" else ec.evaluate_power_gate_2000(k_hit, ec.P1_N_ROUNDS)
        v = gate["verdict"]
        if v == "PASS":
            s1_pass += 1
        elif v == "HOLD":
            s1_hold += 1
        else:
            s1_fail += 1
            s1_failed.append(ename)
        s1_out[ename] = {
            "env_name": ename,
            "env_kind": ekind,
            "binding_for_p1_verdict": True,
            "n_rounds": ec.P1_N_ROUNDS,
            "seed_base": seed_env,
            "hit_count": k_hit,
            "n_fallback_to_e1": res["n_fallback_to_e1"],
            "mean_test_net_gain": res["mean_test_net_gain"],
            "mean_test_top5_retention": res["mean_test_top5_retention"],
            "binding_gate": gate,
            "verdict": v,
            "wall_seconds": round(te_sec, 4),
        }
    s1_verdict = "CALIBRATION_FAIL" if s1_fail > 0 else ("CALIBRATION_HOLD" if s1_hold > 0 else "CALIBRATION_PASS")

    # Suite 2: Full-Pipeline Control-N3_v3 G4 Calibration (N = 2,000, delta = 0.02 R_ref, m_action = 12)
    cals = p0_doc["bisection_calibrations"]
    s2_out: Dict[str, Any] = {}
    s2_pass = s2_hold = s2_fail = 0
    s2_failed: List[str] = []
    for sp in SUITE2_SPECS:
        ename = sp["name"]
        ekind = sp["kind"]
        is_binding = bool(sp["binding"])
        # ADV-RT-X20-03: harmonize target_delta directly from P0 calibration!
        if ename in cals:
            t_delta = float(cals[ename]["target_delta"])
            gamma = float(cals[ename]["calibrated_gamma"])
        else:
            t_delta = float(sp["target_delta"])
            gamma = t_delta
        seed_env = ec.SEED_ROOT + int(sp["seed_off"])
        te0 = time.perf_counter()
        X = _simulate_g4_batch(np, ename, gamma, ec.P1_N_ROUNDS, seed_env, geom)
        res = _eval_g4_batch(np, X, geom)
        te_sec = time.perf_counter() - te0

        k_m12 = int(res["reject_m12"].sum())
        k_single = int(res["reject_single"].sum())
        k_full = int(res["full_g4"].sum())
        if ekind in ("NULL", "NEG_CTRL"):
            b_gate = ec.evaluate_fp_gate_2000(k_m12, ec.P1_N_ROUNDS)
            s_gate = ec.evaluate_fp_gate_2000(k_single, ec.P1_N_ROUNDS)
            b_kind = "FALSE_POSITIVE_ACTION_FAMILY_M12 (binding)"
        else:
            b_gate = ec.evaluate_power_gate_2000(k_m12, ec.P1_N_ROUNDS)
            s_gate = ec.evaluate_power_gate_2000(k_single, ec.P1_N_ROUNDS)
            b_kind = "POWER_ACTION_FAMILY_M12 (binding)" if is_binding else "POWER_MDE_HARNESS_SANITY (informational_only)"

        v = b_gate["verdict"]
        if is_binding:
            if v == "PASS":
                s2_pass += 1
            elif v == "HOLD":
                s2_hold += 1
            else:
                s2_fail += 1
                s2_failed.append(ename)
        s2_out[ename] = {
            "env_name": ename,
            "env_kind": ekind,
            "binding_for_p1_verdict": is_binding,
            "target_delta": t_delta,
            "gamma": gamma,
            "n_rounds": ec.P1_N_ROUNDS,
            "seed_base": seed_env,
            "reject_m12_count": k_m12,
            "reject_single_alpha05_count": k_single,
            "full_g4_promotion_count": k_full,
            "binding_gate_kind": b_kind,
            "binding_gate": b_gate,
            "single_alpha05_gate": s_gate,
            "mean_delta_4yr": float(res["delta_4yr"].mean()),
            "median_delta_4yr": float(np.median(res["delta_4yr"])),
            "empirical_sd_delta_4yr": float(res["delta_4yr"].std(ddof=1)),
            "mean_se_ep": float(res["se_ep"].mean()),
            "mean_se_sym30d": float(res["se_s30"].mean()),
            "mean_se_sync30d": float(res["se_c30"].mean()),
            "mean_se_cons": float(res["se_cons"].mean()),
            "verdict": v,
            "wall_seconds": round(te_sec, 4),
        }
    s2_verdict = "CALIBRATION_FAIL" if s2_fail > 0 else ("CALIBRATION_HOLD" if s2_hold > 0 else "CALIBRATION_PASS")

    if s1_verdict == "CALIBRATION_FAIL" or s2_verdict == "CALIBRATION_FAIL":
        overall_verdict = "CALIBRATION_FAIL"
    elif s1_verdict == "CALIBRATION_HOLD" or s2_verdict == "CALIBRATION_HOLD":
        overall_verdict = "CALIBRATION_HOLD"
    else:
        overall_verdict = "CALIBRATION_PASS"
    p2_auth = (s1_verdict == "CALIBRATION_PASS") and (s2_verdict == "CALIBRATION_PASS")

    wall_p1 = time.perf_counter() - t_all0
    audit_summary = ctrl.summary()
    ctrl.dump_trace_jsonl(SANDBOX_DIR / "evidence/trace_parts/03_p1_calibration.jsonl")

    p1_doc = {
        "schema_version": "EV21_DUAL_P1_CALIBRATION_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "card": "EV21",
        "completed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_rounds_per_env": ec.P1_N_ROUNDS,
        "wilson_z_95": ec.WILSON_Z_95,
        "m_action": ec.FAMILY_M_ACTION,
        "alpha_bonf_action": ec.ALPHA_BONF_ACTION,
        "suite_1_sequential_false_exit": {
            "binding_env_count": s1_pass + s1_hold + s1_fail,
            "n_binding_pass": s1_pass,
            "n_binding_hold": s1_hold,
            "n_binding_fail": s1_fail,
            "failed_binding_envs": s1_failed,
            "suite_verdict": s1_verdict,
            "environments": s1_out,
        },
        "suite_2_g4_control_n3_v3": {
            "binding_env_count": s2_pass + s2_hold + s2_fail,
            "n_binding_pass": s2_pass,
            "n_binding_hold": s2_hold,
            "n_binding_fail": s2_fail,
            "failed_binding_envs": s2_failed,
            "informational_sanity_mde_passed": bool(s2_out["EV21_G4_P1_mde_sanity"]["verdict"] == "PASS"),
            "calibrated_gammas": {k: float(v["calibrated_gamma"]) for k, v in cals.items()},
            "suite_verdict": s2_verdict,
            "environments": s2_out,
        },
        "overall_verdict": overall_verdict,
        "p2_unblinding_authorized": p2_auth,
        "wall_seconds": round(wall_p1, 4),
        "peak_rss_mib": round(_rss_mib(), 2),
        "audit_summary": audit_summary,
    }
    (SANDBOX_DIR / "evidence/p1_calibration_ev21.json").write_text(
        json.dumps(p1_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "overall_verdict": overall_verdict,
        "p2_unblinding_authorized": p2_auth,
        "suite1_verdict": s1_verdict,
        "suite1_hits": {k: v["hit_count"] for k, v in s1_out.items()},
        "suite2_verdict": s2_verdict,
        "suite2_failed": s2_failed,
        "suite2_p1_delta_m12": s2_out["EV21_G4_P1_delta"]["reject_m12_count"],
        "suite2_p1_2delta_m12": s2_out["EV21_G4_P1_2delta"]["reject_m12_count"],
        "suite2_mde_sanity_m12": s2_out["EV21_G4_P1_mde_sanity"]["reject_m12_count"],
        "wall_seconds": round(wall_p1, 2),
        "audit_events": audit_summary["total_logged_events"],
    }, indent=2))


if __name__ == "__main__":
    main()
