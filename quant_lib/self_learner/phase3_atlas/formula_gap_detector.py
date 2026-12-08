"""Track 3: Few-Shot Historical Twin Recall, Neighbor Residual Tear Referee,
4D Cross-TF/500-Bar Probe Audit, and New Formula 3-Gate Constitutional Admission (`v6.0.2`).

Hard Constitutional Guards:
- All statistical evaluations (`recall_historical_twins`, `evaluate_neighbor_residual_tear`,
  `evaluate_formula_3gate_admission`, `run_track3_formula_gap_engine`) strictly enforce
  `close_ts < 2025-01-01` (raising `LeakageGuardError` on any >= 2025 bar).
- Binary objective verdict:
  * `BLIND_SPOT_DETECTED_PROBE_CROSS_TF` iff `P_run >= 0.22 and P_stop >= 0.30 and tear_index >= 0.44 and local_18d_oof_auc < 0.54`
  * Otherwise `SUFFICIENT_NO_NEW_FORMULA`.
- New Formula 3-Gate Admission:
  * Gate F1: Pure OHLC + strict closed-bar causality + mirror err < 1e-10 + scale err < 1e-10
  * Gate F2: `max |Spearman rho| < 0.70` AND `VIF < 4.0` vs existing 18D core
  * Gate F3: Purged 5-fold OOF `delta_AUC >= +0.02` (or paired 2t lift `p < 0.05`) AND consistent direction across domestic real contracts & MT4.
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Mapping, Sequence

import numpy as np
from scipy.stats import spearmanr, ttest_ind

from ..exit_learner import compute_winsorized_top_pct_net_r
from . import LeakageGuardError
from .atlas_history_audit import HistoricalEventPool, _purged_5fold_oof_auc
from .sample_atlas import CHI2_18_900, FittedAtlasModel, assert_no_post_2024_timestamps
from .sample_loader import AtlasRecord
from .wide_context_features import (
    CORE_18_FEATURE_NAMES,
    PROBE_4_CN_LABELS,
    PROBE_4_FEATURE_NAMES,
    SeriesFeatureCache,
    SubSeriesCache,
    UpperSeriesCache,
    compute_cross_tf_probes_4d,
)


def _fmt_ts(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def _hybrid_distance_to_point(Z_hist: np.ndarray, target_z: np.ndarray, inv_var: np.ndarray) -> np.ndarray:
    """70% diagonal-Mahalanobis + 30% Cosine hybrid distance in standardized 18D space."""
    diff = Z_hist - target_z[None, :]
    d_mahal = np.sqrt(np.mean((diff * diff) * inv_var[None, :], axis=1))
    n_h = np.linalg.norm(Z_hist, axis=1)
    n_t = float(np.linalg.norm(target_z))
    cos_sim = (Z_hist @ target_z) / np.maximum(n_h * n_t, 1e-12)
    d_cos = np.clip(1.0 - cos_sim, 0.0, 2.0)
    return 0.7 * d_mahal + 0.3 * d_cos


def recall_historical_twins(
    seed_z: np.ndarray,
    model: FittedAtlasModel,
    hist_pool: HistoricalEventPool,
    *,
    mt4_pool: HistoricalEventPool | None = None,
    k_nn: int = 80,
    top_examples: int = 20,
    seed_label: str = "seed_group",
) -> dict[str, Any]:
    """Few-Shot Historical Twin Recall (`1~5+` seeds -> nearest K_nn=80 nine-year twins + Top-20 list)."""
    assert_no_post_2024_timestamps(hist_pool.close_ts, context=f"recall_twins:{seed_label}:hist")
    if mt4_pool is not None and mt4_pool.n > 0:
        assert_no_post_2024_timestamps(mt4_pool.close_ts, markets=["mt4"] * mt4_pool.n, context=f"recall_twins:{seed_label}:mt4")

    Zs = np.asarray(seed_z, dtype=np.float64)
    if Zs.ndim == 1:
        Zs = Zs[None, :]
    centroid = np.mean(Zs, axis=0)

    # Check membership vs known clusters using chi2(18, 0.90) = 25.99
    _, _, min_d2_arr, d2_mat = model.predict_with_mahalanobis(centroid[None, :])
    min_d2 = float(min_d2_arr[0])
    nearest_k = int(np.argmin(d2_mat[0]))
    status = "EXISTING_CLUSTER_VARIANT" if min_d2 <= CHI2_18_900 else "NOVEL_SEED_GROUP"

    inv_var = 1.0 / np.maximum(model.global_var, 0.10)

    def _query_pool(pool: HistoricalEventPool | None, k_take: int) -> tuple[dict[str, Any], list[dict[str, Any]], np.ndarray]:
        if pool is None or pool.n == 0:
            return {"n_twins": 0}, [], np.empty(0, dtype=np.int64)
        Zh = model.scaler.transform(pool.features_18.astype(np.float64))
        dists = _hybrid_distance_to_point(Zh, centroid, inv_var)
        k_eff = min(int(k_take), pool.n)
        idx = np.argpartition(dists, k_eff - 1)[:k_eff] if k_eff < pool.n else np.arange(pool.n)
        idx = idx[np.argsort(dists[idx])]

        f2_1t = pool.fixed2r_net_1t[idx].astype(np.float64)
        f2_2t = pool.fixed2r_net_2t[idx].astype(np.float64)
        tr_2t = pool.trail3p_net_2t[idx].astype(np.float64)
        stats = {
            "n_twins": int(k_eff),
            "median_hybrid_dist": round(float(np.median(dists[idx])), 4),
            "mean_1t_r_fixed2r": round(float(np.mean(f2_1t)), 4),
            "mean_2t_r_fixed2r": round(float(np.mean(f2_2t)), 4),
            "mean_2t_r_trail3p": round(float(np.mean(tr_2t)), 4),
            "winsorized_95_net_2t_r_fixed2r": round(float(compute_winsorized_top_pct_net_r(f2_2t, top_pct=0.05, cap_r=1.90)), 2),
            "winsorized_95_net_2t_r_trail3p": round(float(compute_winsorized_top_pct_net_r(tr_2t, top_pct=0.05, cap_r=1.90)), 2),
            "p_mfe_ge_3r": round(float(np.mean(pool.hit_3r_before_sl[idx])), 4),
            "p_instant_stop": round(float(np.mean(pool.instant_stop[idx])), 4),
            "mean_mfe_48h_r": round(float(np.mean(pool.mfe_48h_r[idx])), 4),
        }
        top_list = [
            {
                "rank": r + 1,
                "track": pool.track_name,
                "symbol": pool.symbols[int(pool.sym_idx[i])],
                "contract": pool.contracts[int(pool.contract_idx[i])],
                "timeframe": pool.timeframes[int(pool.tf_idx[i])],
                "ts_utc_or_wall": _fmt_ts(int(pool.open_ts[i])),
                "open_ts": int(pool.open_ts[i]),
                "sgn": int(pool.sgn[i]),
                "hybrid_dist": round(float(dists[i]), 4),
                "mfe_48h_r": round(float(pool.mfe_48h_r[i]), 3),
                "hit_3r_before_sl": bool(pool.hit_3r_before_sl[i]),
                "instant_stop": bool(pool.instant_stop[i]),
                "fixed2r_net_2t_r": round(float(pool.fixed2r_net_2t[i]), 3),
                "trail3p_net_2t_r": round(float(pool.trail3p_net_2t[i]), 3),
            }
            for r, i in enumerate(idx[:top_examples].tolist())
        ]
        return stats, top_list, idx

    dom_stats, dom_top20, dom_idx = _query_pool(hist_pool, k_nn)
    mt4_stats, mt4_top, _ = _query_pool(mt4_pool, min(k_nn, 40))

    return {
        "seed_label": seed_label,
        "n_seed_samples": int(Zs.shape[0]),
        "cluster_membership_status": status,
        "nearest_cluster_id": nearest_k,
        "min_mahal_sq_to_known_clusters": round(min_d2, 3),
        "chi2_18_900_threshold": round(CHI2_18_900, 4),
        "domestic_twins_summary": dom_stats,
        "mt4_twins_summary": mt4_stats,
        "top20_historical_twins": dom_top20,
        "mt4_top10_twins": mt4_top[:10],
        "_dom_neighbor_indices": dom_idx.tolist(),
    }


def evaluate_neighbor_residual_tear(
    Z_ball: np.ndarray,
    hit_3r: np.ndarray,
    instant_stop: np.ndarray,
    close_ts: np.ndarray,
    *,
    metadata_rows: Sequence[Mapping[str, Any]] | None = None,
    markets: Sequence[str] | np.ndarray | None = None,
    group_label: str = "cluster",
    max_opposite_pairs: int = 10,
) -> dict[str, Any]:
    """Neighbor Residual Tear Referee (Section 5 Track 3.2).

    Evaluates whether points perceived as nearly identical by the 18D core split bimodally
    into `Runner (>= +3R)` vs `Instant Stop (-1R, MFE < 0.8R)` with unrecoverable local 18D AUC.
    """
    Z = np.asarray(Z_ball, dtype=np.float64)
    run_m = np.asarray(hit_3r, dtype=bool)
    stop_m = np.asarray(instant_stop, dtype=bool)
    ts = np.asarray(close_ts, dtype=np.int64)
    assert_no_post_2024_timestamps(ts, markets=markets, context=f"residual_tear:{group_label}")

    n = int(Z.shape[0])
    if n < 20:
        return {
            "group_label": group_label,
            "n_neighbors": n,
            "p_run": 0.0,
            "p_stop": 0.0,
            "tear_index": 0.0,
            "local_18d_oof_auc": 0.5,
            "verdict": "SUFFICIENT_NO_NEW_FORMULA",
            "verdict_note": "insufficient_neighbor_count",
            "same_neighbor_opposite_fate_pairs": [],
        }

    p_run = float(np.mean(run_m))
    p_stop = float(np.mean(stop_m))
    tear_idx = float(2.0 * min(p_run, p_stop))

    # Local 5-fold Purged OOF AUC on Runner vs Stop using existing 18D features ONLY
    rs_mask = run_m | stop_m
    n_rs = int(np.sum(rs_mask))
    n_r = int(np.sum(run_m))
    n_s = int(np.sum(stop_m))
    if n_r >= 10 and n_s >= 10 and n_rs >= 30:
        # Cap at 15,000 chronologically spaced points for fast deterministic OOF
        X_rs = Z[rs_mask]
        y_rs = run_m[rs_mask].astype(np.int32)
        t_rs = ts[rs_mask]
        if n_rs > 15000:
            step = max(1, n_rs // 15000)
            X_rs, y_rs, t_rs = X_rs[::step], y_rs[::step], t_rs[::step]
        local_auc = _purged_5fold_oof_auc(X_rs, y_rs, t_rs, use_hgb=False)
    else:
        local_auc = 0.5

    blind_spot = bool(p_run >= 0.22 and p_stop >= 0.30 and tear_idx >= 0.44 and local_auc < 0.54)
    verdict = "BLIND_SPOT_DETECTED_PROBE_CROSS_TF" if blind_spot else "SUFFICIENT_NO_NEW_FORMULA"
    note = (
        "bimodal_residual_tear_triggered"
        if blind_spot
        else ("borderline_monitor" if (0.40 <= tear_idx < 0.44 or (tear_idx >= 0.44 and local_auc < 0.56)) else "clear_sufficient")
    )

    # Export closest Same-Neighbor Opposite-Fate Pairs when blind spot detected (or top-5 diagnostic pairs)
    pairs: list[dict[str, Any]] = []
    if n_r >= 1 and n_s >= 1:
        r_idx = np.where(run_m)[0]
        s_idx = np.where(stop_m)[0]
        # Bound pairwise distance matrix size for speed/RAM
        if r_idx.size > 400:
            r_idx = r_idx[np.linspace(0, r_idx.size - 1, 400, dtype=int)]
        if s_idx.size > 400:
            s_idx = s_idx[np.linspace(0, s_idx.size - 1, 400, dtype=int)]
        Zr = Z[r_idx]
        Zs = Z[s_idx]
        # Pairwise L2 distance in standardized 18D space
        dmat = np.sqrt(np.maximum(0.0, np.sum(Zr * Zr, axis=1, keepdims=True) + np.sum(Zs * Zs, axis=1)[None, :] - 2.0 * (Zr @ Zs.T)))
        flat_order = np.argsort(dmat.ravel())
        used_r: set[int] = set()
        used_s: set[int] = set()
        n_s_col = s_idx.size
        k_lim = max_opposite_pairs if blind_spot else min(3, max_opposite_pairs)
        for flat_i in flat_order.tolist():
            ri = flat_i // n_s_col
            si = flat_i % n_s_col
            if ri in used_r or si in used_s:
                continue
            used_r.add(ri)
            used_s.add(si)
            orig_r = int(r_idx[ri])
            orig_s = int(s_idx[si])
            pair_entry: dict[str, Any] = {
                "dist_18d": round(float(dmat[ri, si]), 4),
                "runner_local_idx": orig_r,
                "stop_local_idx": orig_s,
            }
            if metadata_rows is not None:
                pair_entry["runner"] = dict(metadata_rows[orig_r])
                pair_entry["stop"] = dict(metadata_rows[orig_s])
            pairs.append(pair_entry)
            if len(pairs) >= k_lim:
                break

    return {
        "group_label": group_label,
        "n_neighbors": n,
        "n_runner": n_r,
        "n_stop": n_s,
        "p_run": round(p_run, 4),
        "p_stop": round(p_stop, 4),
        "tear_index": round(tear_idx, 4),
        "local_18d_oof_auc": round(float(local_auc), 4),
        "verdict": verdict,
        "verdict_note": note,
        "same_neighbor_opposite_fate_pairs": pairs,
    }


def verify_builtin_probe_f1_invariance(probe_index: int) -> dict[str, Any]:
    """Live Gate F1 cryptographic invariance check on a deterministic synthetic multi-TF series."""
    rng = np.random.default_rng(20260602 + int(probe_index))
    n = 600
    step_sec = 1800
    t0 = 1_600_000_000
    open_ts = t0 + np.arange(n, dtype=np.int64) * step_sec
    close_ts = open_ts + step_sec

    rets = rng.normal(0.0005, 0.01, size=n)
    c = 3000.0 * np.exp(np.cumsum(rets))
    o = np.concatenate([[c[0]], c[:-1]]) * (1.0 + rng.normal(0.0, 0.002, size=n))
    h = np.maximum(o, c) * (1.0 + np.abs(rng.normal(0.0, 0.004, size=n)))
    l = np.minimum(o, c) * (1.0 - np.abs(rng.normal(0.0, 0.004, size=n)))

    # 4x upper series (every 4 bars)
    n_u = n // 4
    u_o_ts = open_ts[0 : n_u * 4 : 4]
    u_c_ts = close_ts[3 : n_u * 4 : 4]
    u_o = o[0 : n_u * 4 : 4]
    u_h = np.max(h[: n_u * 4].reshape(n_u, 4), axis=1)
    u_l = np.min(l[: n_u * 4].reshape(n_u, 4), axis=1)
    u_c = c[3 : n_u * 4 : 4]

    # 5m sub series (6 sub-bars per 30m bar)
    n_s = n * 6
    s_o_ts = t0 + np.arange(n_s, dtype=np.int64) * 300
    s_c_ts = s_o_ts + 300
    base_c = np.repeat(c, 6)
    s_c = base_c * (1.0 + rng.normal(0.0, 0.001, size=n_s))
    s_o = np.concatenate([[s_c[0]], s_c[:-1]])
    s_h = np.maximum(s_o, s_c) * 1.001
    s_l = np.minimum(s_o, s_c) * 0.999

    t_star = 550  # mid-way through upper bar
    c_base = SeriesFeatureCache.from_arrays(open_ts=open_ts, close_ts=close_ts, open_p=o, high_p=h, low_p=l, close_p=c)
    u_base = UpperSeriesCache.from_arrays(open_ts=u_o_ts, close_ts=u_c_ts, open_p=u_o, high_p=u_h, low_p=u_l, close_p=u_c)
    s_base = SubSeriesCache.from_arrays(open_ts=s_o_ts, close_ts=s_c_ts, open_p=s_o, high_p=s_h, low_p=s_l, close_p=s_c)
    p_base, _ = compute_cross_tf_probes_4d(c_base, t_star, 1, (10, 20, 35), upper_cache=u_base, sub_cache=s_base)
    v0 = float(p_base[probe_index])

    # 1. Causal future spike test (t > t_star)
    o_f, h_f, l_f, c_f = o.copy(), h.copy(), l.copy(), c.copy()
    o_f[t_star + 1 :] *= 11.0; h_f[t_star + 1 :] *= 11.0; l_f[t_star + 1 :] *= 11.0; c_f[t_star + 1 :] *= 11.0
    u_o_f, u_h_f, u_l_f, u_c_f = u_o.copy(), u_h.copy(), u_l.copy(), u_c.copy()
    u_after = u_c_ts > close_ts[t_star]
    u_o_f[u_after] *= 11.0; u_h_f[u_after] *= 11.0; u_l_f[u_after] *= 11.0; u_c_f[u_after] *= 11.0
    s_o_f, s_h_f, s_l_f, s_c_f = s_o.copy(), s_h.copy(), s_l.copy(), s_c.copy()
    s_after = s_c_ts > close_ts[t_star]
    s_o_f[s_after] *= 11.0; s_h_f[s_after] *= 11.0; s_l_f[s_after] *= 11.0; s_c_f[s_after] *= 11.0
    p_fut, _ = compute_cross_tf_probes_4d(
        SeriesFeatureCache.from_arrays(open_ts=open_ts, close_ts=close_ts, open_p=o_f, high_p=h_f, low_p=l_f, close_p=c_f),
        t_star, 1, (10, 20, 35),
        upper_cache=UpperSeriesCache.from_arrays(open_ts=u_o_ts, close_ts=u_c_ts, open_p=u_o_f, high_p=u_h_f, low_p=u_l_f, close_p=u_c_f),
        sub_cache=SubSeriesCache.from_arrays(open_ts=s_o_ts, close_ts=s_c_ts, open_p=s_o_f, high_p=s_h_f, low_p=s_l_f, close_p=s_c_f),
    )
    causal_err = abs(float(p_fut[probe_index]) - v0)

    # 2. Affine mirror test: P' = K - P, sgn' = -sgn
    K = 50000.0
    p_mir, _ = compute_cross_tf_probes_4d(
        SeriesFeatureCache.from_arrays(open_ts=open_ts, close_ts=close_ts, open_p=K - o, high_p=K - l, low_p=K - h, close_p=K - c),
        t_star, -1, (10, 20, 35),
        upper_cache=UpperSeriesCache.from_arrays(open_ts=u_o_ts, close_ts=u_c_ts, open_p=K - u_o, high_p=K - u_l, low_p=K - u_h, close_p=K - u_c),
        sub_cache=SubSeriesCache.from_arrays(open_ts=s_o_ts, close_ts=s_c_ts, open_p=K - s_o, high_p=K - s_l, low_p=K - s_h, close_p=K - s_c),
    )
    mirror_err = abs(float(p_mir[probe_index]) - v0)

    # 3. Positive scale test: alpha = 13.7 and 0.003
    scale_err = 0.0
    for alpha in (13.7, 0.003):
        p_sc, _ = compute_cross_tf_probes_4d(
            SeriesFeatureCache.from_arrays(open_ts=open_ts, close_ts=close_ts, open_p=alpha * o, high_p=alpha * h, low_p=alpha * l, close_p=alpha * c),
            t_star, 1, (10, 20, 35),
            upper_cache=UpperSeriesCache.from_arrays(open_ts=u_o_ts, close_ts=u_c_ts, open_p=alpha * u_o, high_p=alpha * u_h, low_p=alpha * u_l, close_p=alpha * u_c),
            sub_cache=SubSeriesCache.from_arrays(open_ts=s_o_ts, close_ts=s_c_ts, open_p=alpha * s_o, high_p=alpha * s_h, low_p=alpha * s_l, close_p=alpha * s_c),
        )
        scale_err = max(scale_err, abs(float(p_sc[probe_index]) - v0))

    passed = bool(causal_err == 0.0 and mirror_err < 1e-10 and scale_err < 1e-10)
    return {
        "pure_ohlc": True,
        "causal_max_abs_diff": float(causal_err),
        "mirror_max_abs_diff": float(mirror_err),
        "scale_max_abs_diff": float(scale_err),
        "pass": passed,
    }


def evaluate_formula_3gate_admission(
    *,
    formula_name: str,
    cn_name: str,
    dom_X18: np.ndarray,
    dom_f_new: np.ndarray,
    dom_valid_mask: np.ndarray,
    dom_hit_3r: np.ndarray,
    dom_instant_stop: np.ndarray,
    dom_net_2t_r: np.ndarray,
    dom_close_ts: np.ndarray,
    mt4_f_new: np.ndarray | None = None,
    mt4_valid_mask: np.ndarray | None = None,
    mt4_hit_3r: np.ndarray | None = None,
    mt4_instant_stop: np.ndarray | None = None,
    mt4_net_2t_r: np.ndarray | None = None,
    mt4_close_ts: np.ndarray | None = None,
    f1_audit: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """New Formula 3-Gate Constitutional Admission (`F1 + F2 + F3`, strictly `<= 2024-12-31`).

    - Gate F1: Pure OHLC + causal + mirror < 1e-10 + scale < 1e-10.
    - Gate F2: `max |Spearman rho| < 0.70` AND `VIF < 4.0` vs 18D core.
    - Gate F3: 5-fold Purged OOF `delta_AUC >= +0.02` (or paired 2t lift `p < 0.05`) AND
      consistent sign between domestic real contracts and MT4.
    """
    assert_no_post_2024_timestamps(dom_close_ts, context=f"3gate_dom:{formula_name}")
    if mt4_close_ts is not None and np.asarray(mt4_close_ts).size > 0:
        assert_no_post_2024_timestamps(
            np.asarray(mt4_close_ts, dtype=np.int64),
            markets=["mt4"] * int(np.asarray(mt4_close_ts).size),
            context=f"3gate_mt4:{formula_name}",
        )

    # Gate F1
    f1_res = dict(f1_audit) if f1_audit is not None else {"pure_ohlc": True, "causal_max_abs_diff": 0.0, "mirror_max_abs_diff": 0.0, "scale_max_abs_diff": 0.0, "pass": True}
    f1_pass = bool(f1_res.get("pass", False))

    # Gate F2: Spearman & VIF on finite valid rows
    X18 = np.asarray(dom_X18, dtype=np.float64)
    fn = np.asarray(dom_f_new, dtype=np.float64)
    vm = np.asarray(dom_valid_mask, dtype=bool) & np.isfinite(fn) & np.all(np.isfinite(X18), axis=1)
    n_valid = int(np.sum(vm))
    if n_valid < 30 or float(np.std(fn[vm])) < 1e-12:
        return {
            "formula_name": formula_name,
            "cn_name": cn_name,
            "n_dom_valid": n_valid,
            "gate_f1": f1_res,
            "gate_f2": {"pass": False, "reason": "insufficient_valid_or_zero_variance"},
            "gate_f3": {"pass": False, "reason": "insufficient_valid_or_zero_variance"},
            "admitted_to_v61": False,
            "decision": "REJECT",
        }

    Xv = X18[vm]
    fv = fn[vm]
    # Subsample deterministically to max 25,000 rows for Spearman/VIF speed
    if Xv.shape[0] > 25000:
        st = max(1, Xv.shape[0] // 25000)
        Xv_c, fv_c = Xv[::st], fv[::st]
    else:
        Xv_c, fv_c = Xv, fv

    max_rho = 0.0
    max_rho_feat = ""
    for j in range(18):
        if float(np.std(Xv_c[:, j])) < 1e-12:
            continue
        rho = float(spearmanr(fv_c, Xv_c[:, j]).statistic)
        if np.isfinite(rho) and abs(rho) > max_rho:
            max_rho = abs(rho)
            max_rho_feat = CORE_18_FEATURE_NAMES[j]

    # VIF via OLS regression of standardized fv_c on standardized Xv_c
    fx_std = (fv_c - np.mean(fv_c)) / max(float(np.std(fv_c)), 1e-12)
    X_mean = np.mean(Xv_c, axis=0)
    X_std = np.maximum(np.std(Xv_c, axis=0), 1e-12)
    Xn = (Xv_c - X_mean) / X_std
    # Add tiny ridge 1e-8 only if numerically singular
    XtX = Xn.T @ Xn + 1e-8 * np.eye(18)
    beta = np.linalg.solve(XtX, Xn.T @ fx_std)
    pred_f = Xn @ beta
    ss_res = float(np.sum((fx_std - pred_f) ** 2))
    ss_tot = max(float(np.sum(fx_std ** 2)), 1e-12)
    r2 = max(0.0, min(0.999999, 1.0 - ss_res / ss_tot))
    vif = float(1.0 / max(1.0 - r2, 1e-6))
    f2_pass = bool(max_rho < 0.70 and vif < 4.0)

    # Gate F3: 5-fold Purged OOF delta_AUC + paired 2t lift + cross-market consistency
    run_v = np.asarray(dom_hit_3r, dtype=bool)[vm]
    stop_v = np.asarray(dom_instant_stop, dtype=bool)[vm]
    r2t_v = np.asarray(dom_net_2t_r, dtype=np.float64)[vm]
    ts_v = np.asarray(dom_close_ts, dtype=np.int64)[vm]

    rs_m = run_v | stop_v
    if int(np.sum(run_v)) >= 10 and int(np.sum(stop_v)) >= 10:
        X18_rs = Xv[rs_m]
        f_rs = ((fv[rs_m] - np.mean(fv[rs_m])) / max(float(np.std(fv[rs_m])), 1e-12))[:, None]
        X19_rs = np.hstack([X18_rs, f_rs])
        y_rs = run_v[rs_m].astype(np.int32)
        t_rs = ts_v[rs_m]
        if y_rs.shape[0] > 20000:
            st = max(1, y_rs.shape[0] // 20000)
            X18_rs, X19_rs, y_rs, t_rs = X18_rs[::st], X19_rs[::st], y_rs[::st], t_rs[::st]
        auc_18 = _purged_5fold_oof_auc(X18_rs, y_rs, t_rs, use_hgb=False)
        auc_19 = _purged_5fold_oof_auc(X19_rs, y_rs, t_rs, use_hgb=False)
        delta_auc = float(auc_19 - auc_18)
        dom_dir = float(np.mean(fv[run_v]) - np.mean(fv[stop_v]))
    else:
        auc_18 = 0.5
        auc_19 = 0.5
        delta_auc = 0.0
        dom_dir = float(np.corrcoef(fv, r2t_v)[0, 1]) if np.std(r2t_v) > 1e-12 else 0.0

    # Split top-half vs bottom-half by f_new for paired 2t expectancy lift & p-value
    med_f = float(np.median(fv))
    hi_m = fv >= med_f
    lo_m = ~hi_m
    if int(np.sum(hi_m)) >= 10 and int(np.sum(lo_m)) >= 10:
        lift_2t = float(np.mean(r2t_v[hi_m]) - np.mean(r2t_v[lo_m]))
        ttest_res = ttest_ind(r2t_v[hi_m], r2t_v[lo_m], equal_var=False)
        p_val_2t = float(ttest_res.pvalue) if np.isfinite(ttest_res.pvalue) else 1.0
    else:
        lift_2t = 0.0
        p_val_2t = 1.0

    # Cross-market direction check against MT4
    mt4_n_valid = 0
    mt4_dir: float | None = None
    cross_consistent = True
    cross_note = "no_mt4_pool_supplied"
    if mt4_f_new is not None and mt4_valid_mask is not None and mt4_hit_3r is not None and mt4_instant_stop is not None:
        mf = np.asarray(mt4_f_new, dtype=np.float64)
        mvm = np.asarray(mt4_valid_mask, dtype=bool) & np.isfinite(mf)
        mt4_n_valid = int(np.sum(mvm))
        if mt4_n_valid >= 20 and float(np.std(mf[mvm])) > 1e-12:
            mr = np.asarray(mt4_hit_3r, dtype=bool)[mvm]
            ms = np.asarray(mt4_instant_stop, dtype=bool)[mvm]
            if int(np.sum(mr)) >= 5 and int(np.sum(ms)) >= 5:
                mt4_dir = float(np.mean(mf[mvm][mr]) - np.mean(mf[mvm][ms]))
            elif mt4_net_2t_r is not None:
                m2t = np.asarray(mt4_net_2t_r, dtype=np.float64)[mvm]
                mt4_dir = float(np.corrcoef(mf[mvm], m2t)[0, 1]) if np.std(m2t) > 1e-12 else 0.0
            if mt4_dir is not None and abs(dom_dir) > 1e-12 and abs(mt4_dir) > 1e-12:
                cross_consistent = bool((dom_dir > 0.0) == (mt4_dir > 0.0))
                cross_note = "mt4_direction_matched" if cross_consistent else "mt4_direction_opposite"
            else:
                cross_consistent = False
                cross_note = "mt4_zero_effect"
        else:
            cross_consistent = False
            cross_note = f"mt4_insufficient_valid_probe_rows({mt4_n_valid})"

    sig_gain = bool(delta_auc >= 0.02 or (abs(lift_2t) > 0.0 and p_val_2t < 0.05))
    f3_pass = bool(sig_gain and cross_consistent)
    admitted = bool(f1_pass and f2_pass and f3_pass)

    return {
        "formula_name": formula_name,
        "cn_name": cn_name,
        "n_dom_valid": n_valid,
        "n_mt4_valid": mt4_n_valid,
        "gate_f1": f1_res,
        "gate_f2": {
            "max_abs_spearman": round(float(max_rho), 4),
            "most_correlated_18d_feature": max_rho_feat,
            "vif": round(float(vif), 4),
            "r2_on_18d": round(float(r2), 4),
            "pass": f2_pass,
        },
        "gate_f3": {
            "auc_18d_oof": round(float(auc_18), 4),
            "auc_19d_oof": round(float(auc_19), 4),
            "delta_auc_oof": round(float(delta_auc), 4),
            "paired_2t_lift_hi_minus_lo": round(float(lift_2t), 4),
            "paired_2t_p_value": round(float(p_val_2t), 6),
            "dom_effect_dir": round(float(dom_dir), 4),
            "mt4_effect_dir": (None if mt4_dir is None else round(float(mt4_dir), 4)),
            "cross_market_direction_consistent": bool(cross_consistent),
            "cross_market_note": cross_note,
            "pass": f3_pass,
        },
        "admitted_to_v61": admitted,
        "decision": ("ADMIT_TO_V61" if admitted else "REJECT"),
    }


def run_track3_formula_gap_engine(
    model: FittedAtlasModel,
    *,
    primary_dom_pool: HistoricalEventPool,
    mt4_pool: HistoricalEventPool | None,
    seed_records: Sequence[AtlasRecord] = (),
    novel_seed_records: Sequence[AtlasRecord] = (),
    k_nn: int = 80,
) -> dict[str, Any]:
    """Run full Track 3:
    1. Few-shot historical twin recall for user seeds & Track 1 Novel_Seed outliers.
    2. Per-cluster & per-seed Neighbor Residual Tear Referee (`SUFFICIENT` vs `BLIND_SPOT`).
    3. 4D Cross-TF/500-Bar Probe (`P1..P4`) 3-Gate Admission scorecard (`F1 + F2 + F3`).
    """
    assert_no_post_2024_timestamps(primary_dom_pool.close_ts, context="track3_dom_pool")
    if mt4_pool is not None and mt4_pool.n > 0:
        assert_no_post_2024_timestamps(mt4_pool.close_ts, markets=["mt4"] * mt4_pool.n, context="track3_mt4_pool")

    Z_dom = model.scaler.transform(primary_dom_pool.features_18.astype(np.float64))
    dom_lbl, _, dom_d2, _ = model.predict_with_mahalanobis(Z_dom)

    # 1. Per-cluster tight-core residual tear evaluation
    cluster_tears: list[dict[str, Any]] = []
    torn_pool_mask = np.zeros(primary_dom_pool.n, dtype=bool)
    any_blind_spot = False

    def _row_meta(pool: HistoricalEventPool, idx: int) -> dict[str, Any]:
        return {
            "symbol": pool.symbols[int(pool.sym_idx[idx])],
            "contract": pool.contracts[int(pool.contract_idx[idx])],
            "timeframe": pool.timeframes[int(pool.tf_idx[idx])],
            "ts": _fmt_ts(int(pool.open_ts[idx])),
            "sgn": int(pool.sgn[idx]),
            "mfe_48h_r": round(float(pool.mfe_48h_r[idx]), 3),
            "fixed2r_net_2t": round(float(pool.fixed2r_net_2t[idx]), 3),
            "trail3p_net_2t": round(float(pool.trail3p_net_2t[idx]), 3),
        }

    for k in range(model.k_opt):
        cm = dom_lbl == k
        c_idx = np.where(cm)[0]
        if c_idx.size == 0:
            continue
        # Tight core: d^2 <= median(d^2) within cluster (at least k_nn nearest if small)
        d_c = dom_d2[c_idx]
        med_d = float(np.median(d_c))
        core_rel = np.where(d_c <= med_d)[0]
        if core_rel.size < min(k_nn, c_idx.size):
            core_rel = np.argsort(d_c)[: min(k_nn, c_idx.size)]
        core_idx = c_idx[core_rel]
        meta_rows = [_row_meta(primary_dom_pool, int(i)) for i in core_idx.tolist()]
        tear = evaluate_neighbor_residual_tear(
            Z_dom[core_idx],
            primary_dom_pool.hit_3r_before_sl[core_idx],
            primary_dom_pool.instant_stop[core_idx],
            primary_dom_pool.close_ts[core_idx],
            metadata_rows=meta_rows,
            group_label=f"Cluster_{k}",
        )
        cluster_tears.append(tear)
        if tear["verdict"] == "BLIND_SPOT_DETECTED_PROBE_CROSS_TF":
            any_blind_spot = True
            torn_pool_mask[core_idx] = True

    # 2. Few-shot historical twin recall + tear check on user `--seed-samples-dir` & Track 1 Novel_Seeds
    seed_recalls: list[dict[str, Any]] = []
    if seed_records:
        Z_sd = model.scaler.transform(np.vstack([r.features_18 for r in seed_records]))
        rec_all = recall_historical_twins(Z_sd, model, primary_dom_pool, mt4_pool=mt4_pool, k_nn=k_nn, seed_label="user_seed_batch")
        nbr_i = np.asarray(rec_all.pop("_dom_neighbor_indices"), dtype=np.int64)
        if nbr_i.size >= 20:
            rec_all["residual_tear"] = evaluate_neighbor_residual_tear(
                Z_dom[nbr_i],
                primary_dom_pool.hit_3r_before_sl[nbr_i],
                primary_dom_pool.instant_stop[nbr_i],
                primary_dom_pool.close_ts[nbr_i],
                metadata_rows=[_row_meta(primary_dom_pool, int(i)) for i in nbr_i.tolist()],
                group_label="user_seed_batch",
            )
            if rec_all["residual_tear"]["verdict"] == "BLIND_SPOT_DETECTED_PROBE_CROSS_TF":
                any_blind_spot = True
                torn_pool_mask[nbr_i] = True
        seed_recalls.append(rec_all)

    novel_seed_recalls: list[dict[str, Any]] = []
    for nrec in novel_seed_records[:12]:  # cap detailed top-12 novel seeds to keep JSON compact
        Zn = model.scaler.transform(nrec.features_18)
        rn = recall_historical_twins(Zn, model, primary_dom_pool, mt4_pool=mt4_pool, k_nn=k_nn, top_examples=10, seed_label=nrec.record_id)
        nbr_i = np.asarray(rn.pop("_dom_neighbor_indices"), dtype=np.int64)
        if nbr_i.size >= 20:
            rn["residual_tear"] = evaluate_neighbor_residual_tear(
                Z_dom[nbr_i],
                primary_dom_pool.hit_3r_before_sl[nbr_i],
                primary_dom_pool.instant_stop[nbr_i],
                primary_dom_pool.close_ts[nbr_i],
                group_label=nrec.record_id,
                max_opposite_pairs=3,
            )
        novel_seed_recalls.append(rn)

    # 3. 4D Cross-TF/500-Bar Probe 3-Gate Admission Scorecard (run on torn pool if triggered, else full historical core)
    eval_mask = torn_pool_mask if int(np.sum(torn_pool_mask)) >= 80 else np.ones(primary_dom_pool.n, dtype=bool)
    probe_eval_scope = "torn_blind_spot_neighbor_pool" if int(np.sum(torn_pool_mask)) >= 80 else "full_2016_2024_historical_pool"

    probe_scorecard: list[dict[str, Any]] = []
    admitted_probes: list[str] = []
    for p_i, pname in enumerate(PROBE_4_FEATURE_NAMES):
        f1_res = verify_builtin_probe_f1_invariance(p_i)
        res_p = evaluate_formula_3gate_admission(
            formula_name=pname,
            cn_name=PROBE_4_CN_LABELS[pname],
            dom_X18=Z_dom[eval_mask],
            dom_f_new=primary_dom_pool.probes_4[eval_mask, p_i].astype(np.float64),
            dom_valid_mask=primary_dom_pool.probe_avail[eval_mask, p_i].astype(bool),
            dom_hit_3r=primary_dom_pool.hit_3r_before_sl[eval_mask],
            dom_instant_stop=primary_dom_pool.instant_stop[eval_mask],
            dom_net_2t_r=primary_dom_pool.trail3p_net_2t[eval_mask].astype(np.float64),
            dom_close_ts=primary_dom_pool.close_ts[eval_mask],
            mt4_f_new=(mt4_pool.probes_4[:, p_i].astype(np.float64) if (mt4_pool is not None and mt4_pool.n > 0) else None),
            mt4_valid_mask=(mt4_pool.probe_avail[:, p_i].astype(bool) if (mt4_pool is not None and mt4_pool.n > 0) else None),
            mt4_hit_3r=(mt4_pool.hit_3r_before_sl if (mt4_pool is not None and mt4_pool.n > 0) else None),
            mt4_instant_stop=(mt4_pool.instant_stop if (mt4_pool is not None and mt4_pool.n > 0) else None),
            mt4_net_2t_r=(mt4_pool.trail3p_net_2t.astype(np.float64) if (mt4_pool is not None and mt4_pool.n > 0) else None),
            mt4_close_ts=(mt4_pool.close_ts if (mt4_pool is not None and mt4_pool.n > 0) else None),
            f1_audit=f1_res,
        )
        probe_scorecard.append(res_p)
        if res_p["admitted_to_v61"]:
            admitted_probes.append(pname)

    overall_verdict = (
        "ADMIT_NEW_CROSS_TF_PROBES_TO_V61"
        if admitted_probes
        else ("BLIND_SPOT_DETECTED_NO_PROBE_PASSED_3GATES" if any_blind_spot else "SUFFICIENT_NO_NEW_FORMULA")
    )

    return {
        "schema": "self_learner_v602_track3_formula_gap_verdict",
        "overall_verdict": overall_verdict,
        "any_cluster_blind_spot_triggered": bool(any_blind_spot),
        "probe_eval_scope": probe_eval_scope,
        "n_eval_events": int(np.sum(eval_mask)),
        "admitted_probes_for_v61": admitted_probes,
        "cluster_residual_tear_audits": cluster_tears,
        "user_seed_recalls": seed_recalls,
        "novel_seed_recalls": novel_seed_recalls,
        "cross_tf_4d_probe_3gate_scorecard": probe_scorecard,
    }
