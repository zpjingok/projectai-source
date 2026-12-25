"""P0 blind precheck (`<= 2019`, `64`-round bisection + `128`-round confirm, `1% * 1.25`)
and P1 `Control-N3_v3` `G3` calibration (`N = 2,000` rounds, exact Wilson `0..126` / `>= 1,636`)
+ conditional P2 gate (`ONLY if P1 == CALIBRATION_PASS`) for Container 4C (`X20`).

Runs under `./.venv/bin/python3 -B` with `OMP_NUM_THREADS=1`.
Installs `core_v2.guards.install_runtime_audit_hook` strictly BEFORE importing `numpy`/`pandas`/`pyarrow`.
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
from protected_snapshot import locate_repo_root  # noqa: E402
import x20_core as xc  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)

ENV_SPECS: List[Dict[str, Any]] = [
    {"name": "X20_G3_N0", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 100000},
    {"name": "X20_G3_N1", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 200000},
    {"name": "X20_G3_N2", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 300000},
    {"name": "X20_G3_N2_step", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 400000},
    {"name": "X20_G3_N3_v3A", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 500000},
    {"name": "X20_G3_N3_v3B", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 600000},
    {"name": "X20_G3_N4_drift", "kind": "NULL", "binding": True, "target_delta": 0.0, "seed_off": 700000},
    {"name": "X20_G3_P2_neg", "kind": "NEG_CTRL", "binding": True, "target_delta": -xc.G3_DELTA_ATR60, "seed_off": 800000},
    {"name": "X20_G3_P1_delta", "kind": "POWER", "binding": True, "target_delta": xc.G3_DELTA_ATR60, "seed_off": 900000},
    {"name": "X20_G3_P1_2delta", "kind": "POWER", "binding": True, "target_delta": xc.G3_2DELTA_ATR60, "seed_off": 1000000},
    {"name": "X20_G3_P1_mde_sanity", "kind": "POWER_SANITY", "binding": False, "target_delta": 0.55, "seed_off": 1100000},
]


def _rss_mib() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return (float(ru) if sys.platform == "darwin" else float(ru) * 1024.0) / (1024.0 * 1024.0)


def _prepare_geometry(np_mod: Any, tr_df: Any, out_geom_df: Any) -> Dict[str, Any]:
    """Extract strictly train <= 2019 residual distribution + blind outer structural cluster indices."""
    d_tr = tr_df["delta_vs_rand_net_2t"].to_numpy(dtype=np_mod.float64)
    d_tr_centered = d_tr - float(d_tr.mean())
    sigma_tot = float(d_tr_centered.std(ddof=1))

    # Empirical cluster SE & DEFF on train <= 2019
    def _cluster_se(vals: Any, codes: Any) -> Tuple[float, int]:
        uniq = np_mod.unique(codes)
        g = int(len(uniq))
        mu = float(vals.mean())
        dev = vals - mu
        ss = 0.0
        for u in uniq:
            s = float(dev[codes == u].sum())
            ss += s * s
        # Finite-cluster small-sample G/(G-1) correction
        corr = float(g) / float(max(g - 1, 1))
        return math.sqrt(corr * ss) / float(len(vals)), g

    sym30_tr_codes = tr_df["symbol_30d_block_key"].astype("category").cat.codes.to_numpy(dtype=np_mod.int64)
    sync30_tr_codes = tr_df["sync_30d_block_id"].astype("category").cat.codes.to_numpy(dtype=np_mod.int64)
    se_iid_tr = sigma_tot / math.sqrt(float(len(d_tr_centered)))
    se_sym30_tr, n_sym30_tr = _cluster_se(d_tr_centered, sym30_tr_codes)
    se_sync30_tr, n_sync30_tr = _cluster_se(d_tr_centered, sync30_tr_codes)
    deff_sync = max(1.0, (se_sync30_tr / se_iid_tr) ** 2)

    # Extract empirical train sync_30d blocks for v3A / v3B exact block resampling
    tr_blocks: List[Any] = []
    for _, grp in tr_df.groupby("sync_30d_block_id"):
        v = grp["delta_vs_rand_net_2t"].to_numpy(dtype=np_mod.float64) - float(d_tr.mean())
        if len(v) > 0:
            tr_blocks.append(v)

    # Outer blind structural geometry (ZERO outer Y!)
    out_years = out_geom_df["year"].to_numpy(dtype=np_mod.int64)
    out_syms = out_geom_df["symbol"].astype("category").cat.codes.to_numpy(dtype=np_mod.int64)
    out_sym30 = out_geom_df["symbol_30d_block_key"].astype("category").cat.codes.to_numpy(dtype=np_mod.int64)
    out_sync30 = out_geom_df["sync_30d_block_id"].astype("category").cat.codes.to_numpy(dtype=np_mod.int64)
    n_out = int(len(out_geom_df))
    yr_masks = [out_years == y for y in xc.OUTER_VAL_YEARS]
    yr_counts = [int(m.sum()) for m in yr_masks]

    # Pre-encode contiguous cluster IDs per year for ultra-fast vectorized cluster SE
    yr_struct = []
    for yi, y in enumerate(xc.OUTER_VAL_YEARS):
        idx = np_mod.flatnonzero(yr_masks[yi])
        s30_raw = out_sym30[idx]
        _, s30_inv = np_mod.unique(s30_raw, return_inverse=True)
        c30_raw = out_sync30[idx]
        _, c30_inv = np_mod.unique(c30_raw, return_inverse=True)
        yr_struct.append({
            "year": int(y),
            "idx": idx,
            "n": int(len(idx)),
            "sym30_inv": s30_inv.astype(np_mod.int64),
            "n_sym30": int(s30_inv.max() + 1),
            "sync30_inv": c30_inv.astype(np_mod.int64),
            "n_sync30": int(c30_inv.max() + 1),
        })

    # Pre-encode symbol indices for LOSO check
    sym_indices = [np_mod.flatnonzero(out_syms == s) for s in range(int(out_syms.max() + 1))]
    n_sync30_total = int(out_sync30.max() + 1)

    # Variance share for sync_30d common factor matching empirical DEFF_sync
    # Average cluster size m_bar = n_out / n_sync30_total; DEFF = 1 + (m_bar - 1) * rho
    m_bar = float(n_out) / float(max(n_sync30_total, 1))
    rho_sync = min(0.25, max(0.02, (deff_sync - 1.0) / max(m_bar - 1.0, 1.0)))

    # Conservative analytic SE projection on outer N=582
    se_iid_out = sigma_tot / math.sqrt(float(n_out))
    se_sync_out = se_iid_out * math.sqrt(deff_sync)
    z95 = xc.norm_ppf_approx(0.95)
    z80 = xc.norm_ppf_approx(0.80)
    mde_iid_80 = (z95 + z80) * se_iid_out
    mde_sync_80 = (z95 + z80) * se_sync_out

    return {
        "d_tr_centered": d_tr_centered,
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
        "yr_counts": yr_counts,
        "yr_struct": yr_struct,
        "out_sync30": out_sync30,
        "n_sync30_total": n_sync30_total,
        "out_years": out_years,
        "out_syms": out_syms,
        "sym_indices": sym_indices,
        "se_iid_out_est": se_iid_out,
        "se_sync_out_est": se_sync_out,
        "mde_iid_80_est": mde_iid_80,
        "mde_sync_80_est": mde_sync_80,
    }


def _eval_g3_batch(np_mod: Any, X: Any, geom: Dict[str, Any]) -> Dict[str, Any]:
    """Vectorized evaluation of G3 statistic on batch X of shape (R, N_out).
    Computes exact 4-year equal-weighted delta, conservative cluster SE across (episode, sym30d, sync30d)
    with finite-cluster G/(G-1) correction, nominal one-sided alpha=0.05 rejection, and full G3 promotion gate.
    """
    R = int(X.shape[0])
    yr_means = np_mod.empty((R, 4), dtype=np_mod.float64)
    var_ep_sum = np_mod.zeros(R, dtype=np_mod.float64)
    var_s30_sum = np_mod.zeros(R, dtype=np_mod.float64)
    var_c30_sum = np_mod.zeros(R, dtype=np_mod.float64)

    for yi, ys in enumerate(geom["yr_struct"]):
        sub = X[:, ys["idx"]]  # (R, n_y)
        n_y = float(ys["n"])
        ym = sub.mean(axis=1)
        yr_means[:, yi] = ym
        dev = sub - ym[:, None]
        # Episode-level variance of year mean
        var_ep_sum += (dev * dev).sum(axis=1) / (n_y * max(n_y - 1.0, 1.0))

        # sym30d cluster variance of year mean
        n_s = ys["n_sym30"]
        s_sums = np_mod.zeros((R, n_s), dtype=np_mod.float64)
        np_mod.add.at(s_sums, (slice(None), ys["sym30_inv"]), dev)
        corr_s = float(n_s) / float(max(n_s - 1, 1))
        var_s30_sum += corr_s * (s_sums * s_sums).sum(axis=1) / (n_y * n_y)

        # sync30d cluster variance of year mean
        n_c = ys["n_sync30"]
        c_sums = np_mod.zeros((R, n_c), dtype=np_mod.float64)
        np_mod.add.at(c_sums, (slice(None), ys["sync30_inv"]), dev)
        corr_c = float(n_c) / float(max(n_c - 1, 1))
        var_c30_sum += corr_c * (c_sums * c_sums).sum(axis=1) / (n_y * n_y)

    delta_4yr = yr_means.mean(axis=1)
    se_ep = np_mod.sqrt(var_ep_sum) / 4.0
    se_s30 = np_mod.sqrt(var_s30_sum) / 4.0
    se_c30 = np_mod.sqrt(var_c30_sum) / 4.0
    se_cons = np_mod.maximum(se_ep, np_mod.maximum(se_s30, se_c30))

    # One-sided alpha=0.05 critical value (df = total sync30d clusters - 4 = 46 -> t_0.95 = 1.67866)
    t_crit = 1.678660414
    lb_95 = delta_4yr - t_crit * se_cons
    nominal_reject = lb_95 > 0.0

    # Secondary gates for informational full promotion: >= 3/4 years positive, delta >= +0.05, LOSO >= 60%
    yrs_pos = (yr_means > 0.0).sum(axis=1)
    # Approximate LOSO retention across 10 symbols
    min_loso_ratio = np_mod.full(R, 1e9, dtype=np_mod.float64)
    total_sum = X.sum(axis=1)
    n_tot = float(geom["n_out"])
    for s_idx in geom["sym_indices"]:
        n_rem = n_tot - float(len(s_idx))
        if n_rem <= 0:
            continue
        loso_mean = (total_sum - X[:, s_idx].sum(axis=1)) / n_rem
        ratio = np_mod.where(delta_4yr > 1e-12, loso_mean / np_mod.maximum(delta_4yr, 1e-12), -1.0)
        min_loso_ratio = np_mod.minimum(min_loso_ratio, ratio)

    full_promo = nominal_reject & (delta_4yr >= xc.G3_DELTA_ATR60) & (yrs_pos >= 3) & (min_loso_ratio >= 0.60)
    return {
        "delta_4yr": delta_4yr,
        "se_ep": se_ep,
        "se_s30": se_s30,
        "se_c30": se_c30,
        "se_cons": se_cons,
        "nominal_reject": nominal_reject,
        "full_promo": full_promo,
    }


def _simulate_env_batch(
    np_mod: Any,
    env_name: str,
    gamma: float,
    n_rounds: int,
    seed: int,
    geom: Dict[str, Any],
) -> Any:
    """Generate (n_rounds, N_out) synthetic G3 paired increments faithfully matching train <= 2019 variance & clustering."""
    rng = np_mod.random.default_rng(int(seed))
    R = int(n_rounds)
    N = int(geom["n_out"])
    emp = geom["d_tr_centered"]
    n_emp = len(emp)
    sigma = float(geom["sigma_tot"])
    rho = float(geom["rho_sync"])
    out_sync30 = geom["out_sync30"]
    n_c = int(geom["n_sync30_total"])

    if env_name == "X20_G3_N0":
        idx = rng.integers(0, n_emp, size=(R, N))
        return emp[idx]

    if env_name == "X20_G3_N1":
        # Volatility clustering (AR(1) log-vol) with zero conditional mean
        z = emp[rng.integers(0, n_emp, size=(R, N))] / sigma
        eps = rng.standard_normal((R, N))
        lv = np_mod.zeros((R, N), dtype=np_mod.float64)
        for j in range(1, N):
            lv[:, j] = 0.70 * lv[:, j - 1] + math.sqrt(1.0 - 0.70**2) * 0.35 * eps[:, j]
        scale = np_mod.exp(lv)
        scale /= np_mod.sqrt((scale * scale).mean(axis=1, keepdims=True))
        return sigma * scale * z

    if env_name == "X20_G3_N2_step":
        # Step-regime volatility shift across years (0.6x, 1.4x, 1.4x, 0.6x) + sync30d common factor
        c_shocks = rng.standard_normal((R, n_c)) * math.sqrt(rho)
        i_shocks = (emp[rng.integers(0, n_emp, size=(R, N))] / sigma) * math.sqrt(1.0 - rho)
        raw = sigma * (c_shocks[:, out_sync30] + i_shocks)
        yr_mult = np_mod.ones(N, dtype=np_mod.float64)
        for yi, mval in enumerate((0.6, 1.4, 1.4, 0.6)):
            yr_mult[geom["yr_struct"][yi]["idx"]] = mval
        return raw * yr_mult[None, :]

    if env_name == "X20_G3_N3_v3A":
        # v3A: exchangeable complete sync_30d blocks from train <= 2019 with random Rademacher block sign flips
        blocks = geom["tr_blocks"]
        nb = len(blocks)
        X = np_mod.empty((R, N), dtype=np_mod.float64)
        # Group outer indices by sync30d cluster
        c_groups = [np_mod.flatnonzero(out_sync30 == c) for c in range(n_c)]
        for r in range(R):
            b_picks = rng.integers(0, nb, size=n_c)
            signs = rng.choice([-1.0, 1.0], size=n_c)
            for c in range(n_c):
                g_idx = c_groups[c]
                blk = blocks[int(b_picks[c])]
                vals = blk[rng.integers(0, len(blk), size=len(g_idx))] * signs[c]
                X[r, g_idx] = vals
        return X

    if env_name == "X20_G3_N3_v3B":
        # v3B: preserve train empirical block structure & conditional variance, zero true increment
        blocks = geom["tr_blocks"]
        nb = len(blocks)
        X = np_mod.empty((R, N), dtype=np_mod.float64)
        c_groups = [np_mod.flatnonzero(out_sync30 == c) for c in range(n_c)]
        for r in range(R):
            b_picks = rng.integers(0, nb, size=n_c)
            for c in range(n_c):
                g_idx = c_groups[c]
                blk = blocks[int(b_picks[c])]
                X[r, g_idx] = blk[rng.integers(0, len(blk), size=len(g_idx))]
        return X

    if env_name == "X20_G3_N4_drift":
        # Zero-sum seasonal/annual drift (+0.30, -0.30, +0.30, -0.30) + sync30d clustering
        c_shocks = rng.standard_normal((R, n_c)) * math.sqrt(rho)
        i_shocks = (emp[rng.integers(0, n_emp, size=(R, N))] / sigma) * math.sqrt(1.0 - rho)
        raw = sigma * (c_shocks[:, out_sync30] + i_shocks)
        yr_shift = np_mod.zeros(N, dtype=np_mod.float64)
        for yi, sval in enumerate((0.30, -0.30, 0.30, -0.30)):
            yr_shift[geom["yr_struct"][yi]["idx"]] = sval
        return raw + yr_shift[None, :]

    # Default realistic clustered DGP (X20_G3_N2, P2_neg, P1_delta, P1_2delta, P1_mde_sanity)
    c_shocks = rng.standard_normal((R, n_c)) * math.sqrt(rho)
    i_shocks = (emp[rng.integers(0, n_emp, size=(R, N))] / sigma) * math.sqrt(1.0 - rho)
    return sigma * (c_shocks[:, out_sync30] + i_shocks) + float(gamma)


def _calibrate_gamma_bisection(
    np_mod: Any,
    env_name: str,
    target_delta: float,
    seed_base: int,
    geom: Dict[str, Any],
) -> Dict[str, Any]:
    """ADV-RT-PKG03-03: >= 64-round bisection + 128-round confirmation within +/- 0.1 * |target|."""
    tol = max(0.005, 0.10 * abs(target_delta))
    lo = 0.0 if target_delta > 0 else target_delta * 2.0
    hi = target_delta * 2.0 if target_delta > 0 else 0.0
    history: List[Dict[str, Any]] = []
    best_gamma = target_delta
    for it in range(10):
        mid = 0.5 * (lo + hi)
        X = _simulate_env_batch(np_mod, env_name, mid, xc.P0_BISECTION_ROUNDS, seed_base + it * 1009, geom)
        res = _eval_g3_batch(np_mod, X, geom)
        obs = float(res["delta_4yr"].mean())
        history.append({"iter": it + 1, "gamma": mid, "mean_delta_4yr": obs, "rounds": xc.P0_BISECTION_ROUNDS})
        best_gamma = mid
        if abs(obs - target_delta) <= tol:
            break
        if obs < target_delta:
            lo = mid
        else:
            hi = mid

    # 128-round confirmation (strictly independent seed)
    Xc = _simulate_env_batch(np_mod, env_name, best_gamma, xc.P0_CONFIRM_ROUNDS, seed_base + 77777, geom)
    rc = _eval_g3_batch(np_mod, Xc, geom)
    conf_mean = float(rc["delta_4yr"].mean())
    conf_se = float(rc["delta_4yr"].std(ddof=1) / math.sqrt(float(xc.P0_CONFIRM_ROUNDS)))
    return {
        "env_name": env_name,
        "target_delta": target_delta,
        "calibrated_gamma": best_gamma,
        "bisection_rounds_per_iter": xc.P0_BISECTION_ROUNDS,
        "bisection_iters": len(history),
        "confirm_rounds": xc.P0_CONFIRM_ROUNDS,
        "confirm_mean_delta_4yr": conf_mean,
        "confirm_mc_se": conf_se,
        "within_2mc_se_or_0p1_tol": abs(conf_mean - target_delta) <= max(tol, 2.5 * conf_se),
        "history": history,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=["p0", "p1"])
    a = ap.parse_args()

    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    ctrl = install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel=xc.SANDBOX_REL,
        allowed_parquet_rels=im["whitelisted_parquet_rel_paths"],
        allowed_metadata_rels=im["whitelisted_readonly_metadata_rel_paths"],
        allow_subprocess_spawn=False,
        is_subprocess=False,
        proc_tag="run_%s_x20" % a.stage,
    )

    import numpy as np  # noqa: E402
    import pyarrow.parquet as pq  # noqa: E402

    tr_df = pq.read_table(SANDBOX_DIR / "d_only_local/x20_train_g3_panel.parquet").to_pandas()
    out_geom_df = pq.read_table(SANDBOX_DIR / "d_only_local/x20_outer_blind_geometry.parquet").to_pandas()
    ep_man = json.loads((SANDBOX_DIR / "evidence/episodes_manifest.json").read_text(encoding="utf-8"))
    geom = _prepare_geometry(np, tr_df, out_geom_df)

    if a.stage == "p0":
        t0 = time.perf_counter()
        # 1. Calibrate positive & negative gammas using >=64-round bisection + 128-round confirm (ADV-RT-PKG03-03)
        cal_delta = _calibrate_gamma_bisection(np, "X20_G3_P1_delta", xc.G3_DELTA_ATR60, xc.SEED_ROOT + 11000, geom)
        cal_2delta = _calibrate_gamma_bisection(np, "X20_G3_P1_2delta", xc.G3_2DELTA_ATR60, xc.SEED_ROOT + 22000, geom)
        cal_mde = _calibrate_gamma_bisection(np, "X20_G3_P1_mde_sanity", round(geom["mde_sync_80_est"] * 1.10, 4), xc.SEED_ROOT + 33000, geom)

        # 2. 1% timing pilot (20 rounds per environment) x 1.25 safety margin
        t_pil0 = time.perf_counter()
        pilot_rounds = 20
        for spec in ENV_SPECS:
            g_use = spec["target_delta"]
            if spec["name"] == "X20_G3_P1_delta":
                g_use = cal_delta["calibrated_gamma"]
            elif spec["name"] == "X20_G3_P1_2delta":
                g_use = cal_2delta["calibrated_gamma"]
            elif spec["name"] == "X20_G3_P1_mde_sanity":
                g_use = cal_mde["calibrated_gamma"]
            Xp = _simulate_env_batch(np, spec["name"], g_use, pilot_rounds, xc.SEED_ROOT + spec["seed_off"] + 999, geom)
            _eval_g3_batch(np, Xp, geom)
        pilot_sec = time.perf_counter() - t_pil0
        est_p1_wall_sec = pilot_sec * (float(xc.P1_N_ROUNDS) / float(pilot_rounds)) * 1.25
        est_p1_wall_min = est_p1_wall_sec / 60.0
        est_p1_core_h = (est_p1_wall_sec * 1.0) / 3600.0
        within_budget = (est_p1_wall_min <= 120.0) and (est_p1_core_h <= 8.0)

        # 3. Theoretical MDE curve on blind outer N=582 geometry using strictly train <= 2019 variance
        mde_grid = []
        z95 = xc.norm_ppf_approx(0.95)
        for mult in (1.0, 2.0, 4.0, 8.0, 10.0, 12.0):
            eff = mult * xc.G3_DELTA_ATR60
            pw_iid = xc.normal_cdf(eff / geom["se_iid_out_est"] - z95)
            pw_sync = xc.normal_cdf(eff / geom["se_sync_out_est"] - z95)
            mde_grid.append({
                "effect_atr60": round(eff, 4),
                "multiple_of_delta": mult,
                "analytic_power_iid": pw_iid,
                "analytic_power_sync30d": pw_sync,
                "clears_80pct_sync30d": pw_sync >= 0.80,
            })

        wall_p0 = time.perf_counter() - t0
        audit_summary = ctrl.summary()
        ctrl.dump_trace_jsonl(SANDBOX_DIR / "evidence/trace_parts/03_p0_precheck.jsonl")
        p0_doc = {
            "schema_version": "X20_P0_BLIND_PRECHECK_V1",
            "protocol_id": xc.PROTOCOL_ID,
            "completed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "domain": "TRAIN_LE_2019_ONLY (strictly blind to 2020..2023 outcomes)",
            "outer_2020_2023_unblinded": False,
            "capacity_gates": ep_man["outer_2020_2023_capacity_check"],
            "train_empirical_variance_and_clustering": {
                "n_train_purged_episodes": int(len(tr_df)),
                "sigma_tot_atr60": geom["sigma_tot"],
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
                "mde_80pct_iid_atr60": geom["mde_iid_80_est"],
                "mde_80pct_sync30d_atr60": geom["mde_sync_80_est"],
                "mde_curve_grid": mde_grid,
                "precheck_underpower_warning": (
                    "At sigma_tot=%.4f ATR60 and N_outer=%d (DEFF_sync=%.3f), projected MDE(80%%) is %.4f ATR60 "
                    "(~%.1fx delta=0.05); P1 formal N=2,000 calibration will verify exact finite-sample power."
                    % (geom["sigma_tot"], geom["n_out"], geom["deff_sync"], geom["mde_sync_80_est"], geom["mde_sync_80_est"] / xc.G3_DELTA_ATR60)
                ),
            },
            "bisection_calibrations": {
                "X20_G3_P1_delta": cal_delta,
                "X20_G3_P1_2delta": cal_2delta,
                "X20_G3_P1_mde_sanity": cal_mde,
            },
            "timing_1pct_pilot": {
                "pilot_rounds_per_env": pilot_rounds,
                "n_envs_timed": len(ENV_SPECS),
                "pilot_wall_seconds": round(pilot_sec, 4),
                "safety_margin_mult": 1.25,
                "projected_p1_n2000_wall_seconds": round(est_p1_wall_sec, 4),
                "projected_p1_n2000_wall_minutes": round(est_p1_wall_min, 6),
                "projected_p1_n2000_core_hours": round(est_p1_core_h, 6),
                "within_builder_budget_cap": within_budget,
            },
            "p0_verdict": "P0_BLIND_PRECHECK_PASS" if (
                ep_man["outer_2020_2023_capacity_check"]["g4_capacity_passed"]
                and ep_man["outer_2020_2023_capacity_check"]["g3_capacity_passed"]
                and within_budget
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
            "mde_80pct_sync30d": round(geom["mde_sync_80_est"], 4),
            "projected_p1_wall_sec": round(est_p1_wall_sec, 2),
            "audit_events": audit_summary["total_logged_events"],
        }, indent=2))
        return

    # Stage P1: Full N=2,000 Control-N3_v3 G3 calibration
    p0_doc = json.loads((SANDBOX_DIR / "evidence/p0_blind_precheck.json").read_text(encoding="utf-8"))
    if p0_doc["p0_verdict"] != "P0_BLIND_PRECHECK_PASS":
        raise SystemExit("P0 did not pass; refusing P1")

    t_all0 = time.perf_counter()
    cals = p0_doc["bisection_calibrations"]
    envs_out: Dict[str, Any] = {}
    n_pass = 0
    n_hold = 0
    n_fail = 0
    failed_envs: List[str] = []

    for spec in ENV_SPECS:
        ename = spec["name"]
        ekind = spec["kind"]
        is_binding = bool(spec["binding"])
        gamma = float(spec["target_delta"])
        if ename in cals:
            gamma = float(cals[ename]["calibrated_gamma"])
        seed_env = xc.SEED_ROOT + int(spec["seed_off"])
        te0 = time.perf_counter()
        X = _simulate_env_batch(np, ename, gamma, xc.P1_N_ROUNDS, seed_env, geom)
        res = _eval_g3_batch(np, X, geom)
        te_sec = time.perf_counter() - te0

        k_nom = int(res["nominal_reject"].sum())
        k_full = int(res["full_promo"].sum())
        if ekind in ("NULL", "NEG_CTRL"):
            b_gate = xc.evaluate_fp_gate_2000(k_nom, xc.P1_N_ROUNDS)
            i_gate = xc.evaluate_fp_gate_2000(k_full, xc.P1_N_ROUNDS)
            b_kind = "FALSE_POSITIVE_NOMINAL_REJECTION (binding)"
            i_kind = "FALSE_FULL_PROMOTION (informational)"
        else:
            b_gate = xc.evaluate_power_gate_2000(k_nom, xc.P1_N_ROUNDS)
            i_gate = xc.evaluate_power_gate_2000(k_full, xc.P1_N_ROUNDS)
            b_kind = "POWER_NOMINAL_REJECTION (binding)" if is_binding else "POWER_MDE_HARNESS_SANITY (informational_only)"
            i_kind = "POWER_FULL_PROMOTION (informational)"

        verdict = b_gate["verdict"]
        if is_binding:
            if verdict == "PASS":
                n_pass += 1
            elif verdict == "HOLD":
                n_hold += 1
            else:
                n_fail += 1
                failed_envs.append(ename)

        envs_out[ename] = {
            "env_name": ename,
            "env_kind": ekind,
            "binding_for_p1_verdict": is_binding,
            "target_delta": float(spec["target_delta"]),
            "gamma": gamma,
            "n_rounds": xc.P1_N_ROUNDS,
            "seed_base": seed_env,
            "nominal_reject_count": k_nom,
            "full_promotion_count": k_full,
            "binding_gate_kind": b_kind,
            "binding_gate": b_gate,
            "informational_gate_kind": i_kind,
            "informational_gate": i_gate,
            "mean_delta_4yr": float(res["delta_4yr"].mean()),
            "median_delta_4yr": float(np.median(res["delta_4yr"])),
            "empirical_sd_delta_4yr": float(res["delta_4yr"].std(ddof=1)),
            "mean_se_ep": float(res["se_ep"].mean()),
            "mean_se_sym30d": float(res["se_s30"].mean()),
            "mean_se_sync30d": float(res["se_c30"].mean()),
            "mean_se_cons": float(res["se_cons"].mean()),
            "verdict": verdict,
            "wall_seconds": round(te_sec, 4),
        }

    overall_verdict = (
        "CALIBRATION_FAIL" if n_fail > 0 else ("CALIBRATION_HOLD" if n_hold > 0 else "CALIBRATION_PASS")
    )
    p2_auth = overall_verdict == "CALIBRATION_PASS"
    wall_p1 = time.perf_counter() - t_all0
    audit_summary = ctrl.summary()
    ctrl.dump_trace_jsonl(SANDBOX_DIR / "evidence/trace_parts/04_p1_calibration.jsonl")

    p1_doc = {
        "schema_version": "X20_P1_CALIBRATION_G3_V1",
        "protocol_id": xc.PROTOCOL_ID,
        "card": "X20_TRACK_B_G3",
        "completed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_rounds_per_env": xc.P1_N_ROUNDS,
        "wilson_z_95": xc.WILSON_Z_95,
        "binding_env_count": n_pass + n_hold + n_fail,
        "n_binding_pass": n_pass,
        "n_binding_hold": n_hold,
        "n_binding_fail": n_fail,
        "failed_binding_envs": failed_envs,
        "overall_verdict": overall_verdict,
        "p2_unblinding_authorized": p2_auth,
        "informational_sanity_mde_passed": bool(envs_out["X20_G3_P1_mde_sanity"]["verdict"] == "PASS"),
        "calibrated_gammas": {k: float(v["calibrated_gamma"]) for k, v in cals.items()},
        "environments": envs_out,
        "wall_seconds": round(wall_p1, 4),
        "peak_rss_mib": round(_rss_mib(), 2),
        "audit_summary": audit_summary,
    }
    (SANDBOX_DIR / "evidence/p1_calibration_x20.json").write_text(
        json.dumps(p1_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(json.dumps({
        "overall_verdict": overall_verdict,
        "p2_unblinding_authorized": p2_auth,
        "n_binding_pass": n_pass,
        "n_binding_hold": n_hold,
        "n_binding_fail": n_fail,
        "failed_binding_envs": failed_envs,
        "mde_sanity_k": envs_out["X20_G3_P1_mde_sanity"]["nominal_reject_count"],
        "p1_delta_k": envs_out["X20_G3_P1_delta"]["nominal_reject_count"],
        "p1_2delta_k": envs_out["X20_G3_P1_2delta"]["nominal_reject_count"],
        "wall_seconds": round(wall_p1, 2),
        "audit_events": audit_summary["total_logged_events"],
    }, indent=2))


if __name__ == "__main__":
    main()
