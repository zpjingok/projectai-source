"""Stage P2 step 2b: ISOLATED read-only scorer (invoked STRICTLY ONCE) for Package 05 / EV14.

Reads ONLY sealed local artifacts (`ev14_outer_forecasts.parquet`, `pkg05_240m_pool.parquet`,
`evidence/forecasts_manifest_ev14.json`, `work/evo_pkg04_ev16_shock_v1/evidence/family_manifest.json`)
after verifying every SHA-256. Never refits, never rewrites forecasts.

Produces:
  1. evidence/p2_ev14_scores.json          (B = 20,000 paired block bootstrap on full pool + complete-4 subset
                                            + U20-aligned + multiset value; H4/H32 diagnostics; [0,1,2] sensitivity;
                                            LOSO; 10-bin reliability; ambiguous non-flip; CP-4 m_U=6 Holm)
  2. evidence/lead_lag.json                (causal 60m landmark k=1,2,4,8,16 lead-lag diagnostic up to H8 cutoff)
  3. evidence/ledger_detail_ev14_final.json
  4. evidence/ev13_conditional_decision.json (D1.2 §2.3 & §5 hard conditional gate for EV13)
  5. evidence/ledger_detail_ev13_gate.json & evidence/ledger_detail_ev13_final.json (when EV13 is deferred)
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import datetime as dt
import hashlib
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Tuple

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_k] = "1"

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.data import require_repo_root  # noqa: E402
from core_v2.guards import AUDIT_CONTROLLER, install_runtime_audit_hook  # noqa: E402
import pkg05_core as pc  # noqa: E402

REPO_ROOT = require_repo_root()
_CTX: Dict[str, Any] = {}


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _init(ctx: Dict[str, Any]) -> None:
    _CTX.update(ctx)


def _boot_job(job: Tuple[str, str, str, str, int]) -> Tuple[str, Dict[str, Any]]:
    from u20_models_np import paired_block_bootstrap_g2_p2
    name, subset_key, cand, base, seed = job
    c = _CTX[subset_key]
    r = paired_block_bootstrap_g2_p2(
        c["years"], c["y_fp"], c["P"][cand], c["P"][base], c["w"], c["schemes"],
        B=pc.P2_BOOTSTRAP_B, seed=seed, val_years=pc.OUTER_VAL_YEARS,
        active_ovr_classes=pc.ACTIVE_OVR_CLASSES, n_classes=4, m_bonf=pc.FAMILY_M_U,
    )
    r["candidate"] = cand
    r["baseline"] = base
    r["subset"] = subset_key
    return name, r


def _wave_weights(b8, scorable, np):
    uniq_b, inv_b = np.unique(b8, return_inverse=True)
    cnt = np.bincount(inv_b, weights=scorable.astype(np.float64), minlength=len(uniq_b))
    return np.where(scorable, 1.0 / np.maximum(cnt[inv_b], 1.0), 0.0)


def _compute_lead_lag(fdf, pool_aligned, w_h8, np, weighted_auc_np, stratified_4yr_g2_test) -> Dict[str, Any]:
    """Read-only causal 60m landmark lead-lag diagnostic up to the same H8 cutoff (never backfilled)."""
    sc8 = fdf["scorable_h8"].to_numpy(bool)
    yrs = fdf["year"].to_numpy(np.int64)[sc8]
    y8 = pool_aligned["y_fp_h8_4state"].to_numpy(np.int64)[sc8]
    w8 = w_h8[sc8]
    ft_ch = pool_aligned["ll_first_touch_child"].to_numpy(np.int64)[sc8]
    n_ch_h8 = pool_aligned["ll_children_in_h8"].to_numpy(np.int64)[sc8]
    _, s30 = np.unique(fdf["symbol_30d_block_key"].to_numpy()[sc8], return_inverse=True)
    schemes = {
        "block_8_240m": fdf["block_8_240m_uid"].to_numpy(np.int64)[sc8],
        "symbol_x_30d": s30.astype(np.int64),
        "sync_30d": fdf["sync_30d_block_id"].to_numpy(np.int64)[sc8],
    }

    # First-touch child-bar timing distribution (for hit endpoints in H8)
    hit_m = ft_ch > 0
    ft_vals = ft_ch[hit_m]
    ft_summary = {
        "outer_h8_scorable_rows": int(sc8.sum()),
        "hit_within_h8_rows": int(hit_m.sum()),
        "mean_children_in_h8": float(np.mean(n_ch_h8[n_ch_h8 > 0])),
        "median_children_in_h8": float(np.median(n_ch_h8[n_ch_h8 > 0])),
        "first_touch_child_median": float(np.median(ft_vals)) if ft_vals.size else None,
        "first_touch_child_mean": float(np.mean(ft_vals)) if ft_vals.size else None,
        "first_touch_child_q25": float(np.quantile(ft_vals, 0.25)) if ft_vals.size else None,
        "first_touch_child_q75": float(np.quantile(ft_vals, 0.75)) if ft_vals.size else None,
        "frac_touched_by_child_4": float(np.mean((ft_ch > 0) & (ft_ch <= 4))),
        "frac_touched_by_child_8": float(np.mean((ft_ch > 0) & (ft_ch <= 8))),
        "frac_touched_by_child_16": float(np.mean((ft_ch > 0) & (ft_ch <= 16))),
    }

    # Landmark-by-landmark causal 60m updates (k in 1, 2, 4, 8, 16)
    landmarks: Dict[str, Any] = {}
    for k in pc.LEAD_LAG_LANDMARKS_60M:
        disp_k = pool_aligned["ll_disp_c%d" % k].to_numpy(np.float64)[sc8]
        unres_k = pool_aligned["ll_unres_c%d" % k].to_numpy(bool)[sc8] & np.isfinite(disp_k)
        n_unres = int(unres_k.sum())
        entry: Dict[str, Any] = {
            "landmark_60m_children": k,
            "still_unresolved_rows": n_unres,
            "frac_of_outer_h8": float(n_unres / max(1, int(sc8.sum()))),
            "already_hit_before_or_at_k": int(np.sum((ft_ch > 0) & (ft_ch <= k))),
            "causal_guarantee": "Uses ONLY closed 60m children <= k after parent close t; NEVER backfilled to parent open.",
        }
        # Raw causal displacement AUC on still-unresolved endpoints for class 0 (CLEAN_ADVANCE) & class 1 (EARLY_BREAKDOWN)
        auc0_yr, auc1_yr = [], []
        for vy in pc.OUTER_VAL_YEARS:
            m = unres_k & (yrs == vy)
            if np.sum(m) >= 50:
                auc0_yr.append(float(weighted_auc_np((y8[m] == 0).astype(np.int64), disp_k[m], w8[m])))
                auc1_yr.append(float(weighted_auc_np((y8[m] == 1).astype(np.int64), -disp_k[m], w8[m])))
        entry["raw_causal_disp_k_auc_class0_4yr_mean"] = float(np.mean(auc0_yr)) if len(auc0_yr) == 4 else None
        entry["raw_causal_disp_k_auc_class1_4yr_mean"] = float(np.mean(auc1_yr)) if len(auc1_yr) == 4 else None

        # Compare frozen landmark updater (same-time disp_k + age + B0_parent vs + C_240 ordered block) when available
        base_col0 = "p_ll_k%d_base_c0" % k
        if base_col0 in fdf.columns:
            Pb = np.column_stack([fdf["p_ll_k%d_base_c%d" % (k, c)].to_numpy(np.float64)[sc8] for c in range(4)])
            Pc = np.column_stack([fdf["p_ll_k%d_cand_c%d" % (k, c)].to_numpy(np.float64)[sc8] for c in range(4)])
            ok_p = unres_k & np.all(np.isfinite(Pb), axis=1) & np.all(np.isfinite(Pc), axis=1)
            if int(ok_p.sum()) >= 200:
                sub_sch = {sk: sv[ok_p] for sk, sv in schemes.items()}
                an = stratified_4yr_g2_test(
                    yrs[ok_p], y8[ok_p], Pc[ok_p], Pb[ok_p], w8[ok_p], sub_sch,
                    val_years=pc.OUTER_VAL_YEARS, active_ovr_classes=pc.ACTIVE_OVR_CLASSES, m_bonf=pc.FAMILY_M_U, n_classes=4,
                )
                entry["causal_updater_order_plus_disp_vs_disp_age_base"] = {
                    "n_scored": int(ok_p.sum()),
                    "delta_macro_ovr_auc": float(an["delta_macro_ovr_auc"]),
                    "brier_skill": float(an["brier_skill"]),
                    "max_p_joint_1s_analytic": float(an["max_p_joint_1s"]),
                    "min_lb_macro_bonf_analytic": float(an["min_lb_macro_bonf"]),
                    "min_lb_bs_bonf_analytic": float(an["min_lb_bs_bonf"]),
                }
        landmarks["k_%d_60m_bars" % k] = entry

    return {
        "schema_version": "PKG05_EV14_LEAD_LAG_V1",
        "role": "DIAGNOSTIC_ONLY_NO_EXTRA_SLOT",
        "consumes_voting_slot": False,
        "first_touch_timing": ft_summary,
        "landmarks": landmarks,
    }


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    out_path = SANDBOX_DIR / "evidence/p2_ev14_scores.json"
    if out_path.exists():
        raise SystemExit("REFUSED: isolated scorer already ran once for EV14")
    man = json.loads((SANDBOX_DIR / "evidence/forecasts_manifest_ev14.json").read_text(encoding="utf-8"))
    pman = json.loads((SANDBOX_DIR / "evidence/panel_manifest.json").read_text(encoding="utf-8"))
    fpath = REPO_ROOT / man["forecasts_parquet"]["path"]
    pool_path = SANDBOX_DIR / "d_only_local/pkg05_240m_pool.parquet"
    if _sha(fpath) != man["forecasts_parquet"]["sha256"]:
        raise SystemExit("forecast parquet SHA mismatch")
    if _sha(pool_path) != pman["worker_result"]["pool_parquet"]["sha256"]:
        raise SystemExit("pool parquet SHA mismatch")

    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="score_p2_isolated_ev14", is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(),
        allowed_metadata_rels=(pc.PKG04_FAMILY_MANIFEST_REL,),
        allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"),
        allow_subprocess_spawn=True, mode="production",
    )
    import numpy as np
    import pandas as pd
    from u20_models_np import fit_l2_logistic_irls, stratified_4yr_g2_test, weighted_auc_np

    fdf = pd.read_parquet(fpath)
    pool_cols = [
        "row_uid", "year", "symbol", "complete_4_children", "h8_complete_window", "block_8_straddles_fold",
        "block_8_240m_uid", "rem_same_contract_240m", "y_fp_h8_4state", "y_fp_h4_4state", "y_fp_h32_4state",
        "resolved_by_h32", "ll_first_touch_child", "ll_children_in_h8",
    ] + ["ll_disp_c%d" % k for k in pc.LEAD_LAG_LANDMARKS_60M] + ["ll_unres_c%d" % k for k in pc.LEAD_LAG_LANDMARKS_60M]
    pool_all = pd.read_parquet(pool_path, columns=pool_cols)
    ru = fdf["row_uid"].to_numpy(np.int64)
    pool_a = pool_all.set_index("row_uid").loc[ru].reset_index()

    # Exact full-pool wave weights for H8, H4, H32 (computed on all rows in pool_all to match training weights)
    w_all_h8 = _wave_weights(
        pool_all["block_8_240m_uid"].to_numpy(np.int64),
        pool_all["h8_complete_window"].to_numpy(bool) & (~pool_all["block_8_straddles_fold"].to_numpy(bool)),
        np,
    )
    w_all_h4 = _wave_weights(
        pool_all["block_8_240m_uid"].to_numpy(np.int64),
        (pool_all["rem_same_contract_240m"].to_numpy(np.int64) >= 4) & (~pool_all["block_8_straddles_fold"].to_numpy(bool)),
        np,
    )
    w_all_h32 = _wave_weights(
        pool_all["block_8_240m_uid"].to_numpy(np.int64),
        (pool_all["rem_same_contract_240m"].to_numpy(np.int64) >= 32) & (~pool_all["block_8_straddles_fold"].to_numpy(bool)),
        np,
    )
    idx_map = {int(r): i for i, r in enumerate(pool_all["row_uid"].to_numpy(np.int64))}
    pos = np.array([idx_map[int(r)] for r in ru], dtype=np.int64)
    w_h8_aligned = w_all_h8[pos]
    w_h4_aligned = w_all_h4[pos]
    w_h32_aligned = w_all_h32[pos]

    # Slice to primary H8 outer scorable rows
    sc8 = fdf["scorable_h8"].to_numpy(bool)
    years = fdf["year"].to_numpy(np.int64)[sc8]
    y_fp = pool_a["y_fp_h8_4state"].to_numpy(np.int64)[sc8]
    if not bool(np.all(y_fp >= 0)):
        raise SystemExit("censored outcome inside H8 scored rows")
    w = w_h8_aligned[sc8]
    c4 = fdf["complete_4_children"].to_numpy(bool)[sc8]
    sym = fdf["symbol"].to_numpy()[sc8]
    b8 = fdf["block_8_240m_uid"].to_numpy(np.int64)[sc8]
    _, s30 = np.unique(fdf["symbol_30d_block_key"].to_numpy()[sc8], return_inverse=True)
    sync30 = fdf["sync_30d_block_id"].to_numpy(np.int64)[sc8]
    schemes_full = {"block_8_240m": b8, "symbol_x_30d": s30.astype(np.int64), "sync_30d": sync30}

    arm_tags_h8 = ("B0_parent", "B_240", "C_240", "B0_parent_u20", "B_240_u20", "C_240_u20")
    P_full = {
        tag: np.column_stack([fdf["p_%s_c%d" % (tag, c)].to_numpy(np.float64)[sc8] for c in range(4)])
        for tag in arm_tags_h8
    }

    # Verify bit-identical missing-child fallback on incomplete rows
    inc = ~c4
    fb_max_diff_cb = float(np.max(np.abs(P_full["C_240"][inc] - P_full["B_240"][inc]))) if np.any(inc) else 0.0
    fb_max_diff_c0 = float(np.max(np.abs(P_full["C_240"][inc] - P_full["B0_parent"][inc]))) if np.any(inc) else 0.0
    if fb_max_diff_cb != 0.0 or fb_max_diff_c0 != 0.0:
        raise SystemExit("Missing-child fallback mismatch in scorer: %g / %g" % (fb_max_diff_cb, fb_max_diff_c0))

    # Complete-4-child paired subset (with renormalized 1/n_wave within each block_8 on complete-4 rows)
    w_c4_sub = _wave_weights(b8[c4], np.ones(int(c4.sum()), dtype=bool), np)
    schemes_c4 = {k: v[c4] for k, v in schemes_full.items()}
    P_c4 = {k: v[c4] for k, v in P_full.items()}

    # B = 20,000 paired block bootstrap across 4 comparisons
    ctx = {
        "full": {"years": years, "y_fp": y_fp, "w": w, "schemes": schemes_full, "P": P_full},
        "complete4": {"years": years[c4], "y_fp": y_fp[c4], "w": w_c4_sub, "schemes": schemes_c4, "P": P_c4},
    }
    jobs = [
        ("primary_full_C_240_vs_B_240", "full", "C_240", "B_240", pc.SEED_ROOT + 501),
        ("complete4_subset_C_240_vs_B_240", "complete4", "C_240", "B_240", pc.SEED_ROOT + 502),
        ("u20_aligned_full_C_240_vs_B_240", "full", "C_240_u20", "B_240_u20", pc.SEED_ROOT + 503),
        ("multiset_value_full_B_240_vs_B0_parent", "full", "B_240", "B0_parent", pc.SEED_ROOT + 504),
    ]
    spawn = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=4, mp_context=spawn, initializer=_init, initargs=(ctx,)) as ex:
        boots = dict(ex.map(_boot_job, jobs))

    def _g2_an(sub_d: Dict[str, Any], cand: str, base: str, active_cls=pc.ACTIVE_OVR_CLASSES, y_ovr=None) -> Dict[str, Any]:
        yt = sub_d["y_fp"] if y_ovr is None else y_ovr
        r = stratified_4yr_g2_test(
            sub_d["years"], yt, sub_d["P"][cand], sub_d["P"][base], sub_d["w"], sub_d["schemes"],
            val_years=pc.OUTER_VAL_YEARS, active_ovr_classes=active_cls, m_bonf=pc.FAMILY_M_U, n_classes=4,
        )
        r["per_class_delta_auc"] = {str(k): v for k, v in r["per_class_delta_auc"].items()}
        # Disclose all 4 individual classes
        disc = {}
        for k in range(4):
            ds = []
            for vy in pc.OUTER_VAL_YEARS:
                m = sub_d["years"] == vy
                yc = (yt[m] == k).astype(np.int64)
                ds.append(weighted_auc_np(yc, sub_d["P"][cand][m][:, k], sub_d["w"][m]) - weighted_auc_np(yc, sub_d["P"][base][m][:, k], sub_d["w"][m]))
            disc[str(k)] = {
                "mean_4yr_delta_auc": float(np.nanmean(ds)) if any(math.isfinite(x) for x in ds) else None,
                "per_year": [float(x) if math.isfinite(x) else None for x in ds],
                "n_events": int(np.sum(yt == k)),
            }
        r["all_4_classes_disclosed"] = disc
        r["se_method"] = "analytic_cluster_SE"
        r.update({"candidate": cand, "baseline": base, "active_ovr_classes": list(active_cls)})
        return r

    ablations = {
        "full_C_240_vs_B_240": _g2_an(ctx["full"], "C_240", "B_240"),
        "complete4_C_240_vs_B_240": _g2_an(ctx["complete4"], "C_240", "B_240"),
        "full_C_240_vs_B_240_3class_012_sensitivity": _g2_an(ctx["full"], "C_240", "B_240", active_cls=(0, 1, 2)),
        "full_C_240_vs_B0_parent": _g2_an(ctx["full"], "C_240", "B0_parent"),
        "full_B_240_vs_B0_parent": _g2_an(ctx["full"], "B_240", "B0_parent"),
        "u20_aligned_C_240_vs_B_240": _g2_an(ctx["full"], "C_240_u20", "B_240_u20"),
        "u20_aligned_B_240_vs_B0_parent": _g2_an(ctx["full"], "B_240_u20", "B0_parent_u20"),
    }

    # Parallel H4 & H32 diagnostics (non-voting, never replacing H8)
    horizon_diag: Dict[str, Any] = {}
    for hz, sc_col, y_col, w_al in (
        (4, "scorable_h4", "y_fp_h4_4state", w_h4_aligned),
        (32, "scorable_h32", "y_fp_h32_4state", w_h32_aligned),
    ):
        mh = fdf[sc_col].to_numpy(bool)
        yh = pool_a[y_col].to_numpy(np.int64)[mh]
        _, s30h = np.unique(fdf["symbol_30d_block_key"].to_numpy()[mh], return_inverse=True)
        sub_h = {
            "years": fdf["year"].to_numpy(np.int64)[mh],
            "y_fp": yh,
            "w": w_al[mh],
            "schemes": {
                "block_8_240m": fdf["block_8_240m_uid"].to_numpy(np.int64)[mh],
                "symbol_x_30d": s30h.astype(np.int64),
                "sync_30d": fdf["sync_30d_block_id"].to_numpy(np.int64)[mh],
            },
            "P": {
                tg: np.column_stack([fdf["p_%s_h%d_c%d" % (tg, hz, c)].to_numpy(np.float64)[mh] for c in range(4)])
                for tg in ("B0_parent", "B_240", "C_240")
            },
        }
        horizon_diag["H%d_parallel_diagnostic" % hz] = {
            "role": "DIAGNOSTIC_ONLY_NEVER_REPLACES_H8",
            "n_scorable_outer": int(mh.sum()),
            "outer_4state_counts": {str(c): int(np.sum(yh == c)) for c in range(4)},
            "C_240_vs_B_240": _g2_an(sub_h, "C_240", "B_240"),
            "B_240_vs_B0_parent": _g2_an(sub_h, "B_240", "B0_parent"),
        }

    # Ambiguous-same-bar non-flip check (3 -> 0 and 3 -> 1)
    an_amb_clean = _g2_an(ctx["full"], "C_240", "B_240", y_ovr=np.where(y_fp == 3, 0, y_fp))
    an_amb_break = _g2_an(ctx["full"], "C_240", "B_240", y_ovr=np.where(y_fp == 3, 1, y_fp))

    # LOSO (leave-one-symbol-out, no refit)
    pb = boots["primary_full_C_240_vs_B_240"]
    pc4 = boots["complete4_subset_C_240_vs_B_240"]
    full_dm = float(pb["point_delta_macro_ovr_auc"])
    loso_per = {}
    for s_nm in sorted(set(sym.tolist())):
        m = sym != s_nm
        ds = []
        for vy in pc.OUTER_VAL_YEARS:
            mm = m & (years == vy)
            ds.append(float(np.mean([
                weighted_auc_np((y_fp[mm] == k).astype(np.int64), P_full["C_240"][mm][:, k], w[mm])
                - weighted_auc_np((y_fp[mm] == k).astype(np.int64), P_full["B_240"][mm][:, k], w[mm])
                for k in pc.ACTIVE_OVR_CLASSES
            ])))
        dv = float(np.mean(ds))
        loso_per[s_nm] = {"delta_without_symbol": dv, "retention": (dv / full_dm) if full_dm > 0.0 else None}
    rets = [v["retention"] for v in loso_per.values() if v["retention"] is not None]
    min_ret = min(rets) if (rets and full_dm > 0.0) else None
    loso = {
        "full_delta_macro": full_dm, "per_symbol": loso_per, "min_retention": min_ret,
        "pass_ge_0p60": bool(full_dm > 0.0 and min_ret is not None and min_ret >= 0.60),
    }

    # 10-bin reliability + calibration slope for classes 0, 1, 2
    rel = {}
    for k in (0, 1, 2):
        pk = P_full["C_240"][:, k]
        yk = (y_fp == k).astype(np.int64)
        qs = np.quantile(pk, np.linspace(0.0, 1.0, 11))
        bins = np.clip(np.searchsorted(qs, pk, side="right") - 1, 0, 9)
        tab = []
        for bi in range(10):
            m = bins == bi
            tab.append({
                "bin": bi, "w": float(w[m].sum()),
                "mean_pred": float(np.average(pk[m], weights=w[m])) if w[m].sum() > 0 else None,
                "obs_rate": float(np.average(yk[m], weights=w[m])) if w[m].sum() > 0 else None,
            })
        lg = np.log(np.clip(pk, 1e-6, 1.0 - 1e-6) / np.clip(1.0 - pk, 1e-6, 1.0))
        b0, beta = fit_l2_logistic_irls(lg.reshape(-1, 1), yk, w, C=1e6)
        rel["class_%d" % k] = {"ten_bin_reliability": tab, "calibration_slope": float(beta[0]), "calibration_intercept": float(b0)}

    # EV14 G2 gates & slot p-value
    dm = float(pb["point_delta_macro_ovr_auc"])
    bs = float(pb["point_brier_skill_4state"])
    dm_c4 = float(pc4["point_delta_macro_ovr_auc"])
    bs_c4 = float(pc4["point_brier_skill_4state"])
    p_slot = float(max(
        pb["conservative_3scheme"]["delta_macro_ovr_auc_max_p_one_sided"],
        pb["conservative_3scheme"]["brier_skill_4state_max_p_one_sided"],
    ))
    amb_non_flip = bool(
        ((an_amb_clean["delta_macro_ovr_auc"] >= 0.0) == (dm >= 0.0))
        and ((an_amb_break["delta_macro_ovr_auc"] >= 0.0) == (dm >= 0.0))
    )
    full_vs_c4_consistent = bool(((dm >= 0.0) == (dm_c4 >= 0.0)) and ((bs >= 0.0) == (bs_c4 >= 0.0)))
    gates = {
        "delta_macro_ovr_auc_ge_0p020": bool(dm >= pc.G2_DELTA_AUC),
        "brier_skill_ge_0p020": bool(bs >= pc.G2_DELTA_BS),
        "no_active_class_drop_gt_0p010": bool(pb["min_active_class_delta_auc"] >= pc.G2_MIN_CLS_FLOOR),
        "bonferroni_m6_lb_macro_gt_0": bool(pb["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"] > 0.0),
        "bonferroni_m6_lb_brier_gt_0": bool(pb["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"] > 0.0),
        "loso_retention_ge_0p60": loso["pass_ge_0p60"],
        "ambiguous_same_bar_non_flip": amb_non_flip,
        "full_pool_and_complete4_subset_consistent": full_vs_c4_consistent,
    }

    # Complete m_U = 6 Holm table (EV13 = 1.0 unless EV14 formally passes ALL G2 gates + Holm!)
    pkg04_fam = json.loads((REPO_ROOT / pc.PKG04_FAMILY_MANIFEST_REL).read_text(encoding="utf-8"))
    slot_p_map = {s["card"]: float(s["p_value"]) for s in pkg04_fam["voting_slots"]}
    slot_p_map["EV14"] = p_slot
    slot_p_map["EV13"] = 1.0
    hres = pc.holm_table(slot_p_map)
    all_gates = all(gates.values())
    holm_ok = bool(hres["slots"]["EV14"]["holm_reject"])
    slot_verdict = "G2_SLOT_PASS" if (all_gates and holm_ok) else "G2_SLOT_FAIL"
    final_status = "EV14_PASS_PENDING_REVIEW" if slot_verdict == "G2_SLOT_PASS" else "EV14_FAIL_PENDING_REVIEW"

    # Compute causal lead-lag diagnostic
    ll_doc = _compute_lead_lag(fdf, pool_a, w_h8_aligned, np, weighted_auc_np, stratified_4yr_g2_test)
    ll_path = SANDBOX_DIR / "evidence/lead_lag.json"
    ll_path.write_text(json.dumps(ll_doc, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    ll_sha = _sha(ll_path)

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    # ADV-RT-EV16-01: capture audit_summary strictly BEFORE dump_trace_jsonl
    audit_sum = AUDIT_CONTROLLER.summary()
    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence/file_access_trace.jsonl", append=True)

    res = {
        "schema_version": "PKG05_EV14_P2_SCORES_V1",
        "card": "EV14",
        "slot_id": "U_SLOT_03_EV14",
        "scored_once": True,
        "bootstrap_B": pc.P2_BOOTSTRAP_B,
        "outer_h8_scorable_endpoints": int(sc8.sum()),
        "outer_h8_complete_4_endpoints": int(c4.sum()),
        "outer_h8_fallback_endpoints": int(inc.sum()),
        "missing_child_fallback_max_abs_diff_C_vs_B": fb_max_diff_cb,
        "missing_child_fallback_max_abs_diff_C_vs_B0": fb_max_diff_c0,
        "outer_unique_block_8_240m": int(len(np.unique(b8))),
        "outer_h8_4state_counts": {str(k): int(np.sum(y_fp == k)) for k in range(4)},
        "forecasts_sha256": man["forecasts_parquet"]["sha256"],
        "lead_lag_sha256": ll_sha,
        "bootstraps": boots,
        "ablations": ablations,
        "horizon_diagnostics_non_voting": horizon_diag,
        "ambiguous_same_bar_sensitivity": {
            "n_ambiguous_outer_h8": int(np.sum(y_fp == 3)),
            "ambig_as_clean_delta_macro": float(an_amb_clean["delta_macro_ovr_auc"]),
            "ambig_as_breakdown_delta_macro": float(an_amb_break["delta_macro_ovr_auc"]),
            "non_flip": amb_non_flip,
        },
        "loso": loso,
        "reliability": rel,
        "gates": gates,
        "slot_p_value": p_slot,
        "cp4_master_holm_m6": {"p_values": slot_p_map, "holm": hres},
        "slot_verdict": slot_verdict,
        "final_status": final_status,
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "total_cpu_seconds": round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + ruc.ru_utime + ruc.ru_stime, 3),
        "completed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "audit_summary": audit_sum,
    }
    out_path.write_text(json.dumps(res, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    ssha = _sha(out_path)

    u20b = boots["u20_aligned_full_C_240_vs_B_240"]
    msb = boots["multiset_value_full_B_240_vs_B0_parent"]
    key_m = {
        "point_delta_macro_ovr_auc": dm,
        "point_brier_skill": bs,
        "min_active_class_delta_auc": float(pb["min_active_class_delta_auc"]),
        "lb_macro_bonf_m6": float(pb["conservative_3scheme"]["delta_macro_ovr_auc_lb_1s_95_bonf_m6"]),
        "lb_brier_bonf_m6": float(pb["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"]),
        "complete4_delta_macro": dm_c4,
        "complete4_brier_skill": bs_c4,
        "u20_aligned_delta_macro": float(u20b["point_delta_macro_ovr_auc"]),
        "u20_aligned_brier_skill": float(u20b["point_brier_skill_4state"]),
        "multiset_vs_parent_delta_macro": float(msb["point_delta_macro_ovr_auc"]),
        "multiset_vs_parent_brier_skill": float(msb["point_brier_skill_4state"]),
    }
    ev14_det = {
        "work_order_id": "CP-4 / 4A / Package 05",
        "card": "EV14",
        "slot_id": "U_SLOT_03_EV14",
        "final_status": final_status,
        "slot_verdict": slot_verdict,
        "slot_p_value": p_slot,
        "gates": gates,
        "key_metrics": key_m,
        "family_m_U": pc.FAMILY_M_U,
        "cp4_master_holm_p_values": slot_p_map,
        "p2_bootstrap_B": pc.P2_BOOTSTRAP_B,
        "outer_h8_scorable_endpoints": int(sc8.sum()),
        "outer_unique_block_8_240m": int(len(np.unique(b8))),
        "forecasts_sha256": man["forecasts_parquet"]["sha256"],
        "p2_scores_sha256": ssha,
        "lead_lag_sha256": ll_sha,
        "historical_incident": "INC-E01-S2-01",
    }
    (SANDBOX_DIR / "evidence/ledger_detail_ev14_final.json").write_text(
        json.dumps(ev14_det, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8"
    )

    # Hard conditional gate for EV13 (D1.2 §2.3 L132 & §5 L293)
    ev13_unlocked = slot_verdict == "G2_SLOT_PASS"
    ev13_dec = {
        "schema_version": "PKG05_EV13_CONDITIONAL_GATE_V1",
        "card": "EV13",
        "slot_id": "U_SLOT_05_EV13",
        "d1_2_rule": "D1.2 §2.3 L132 & §5 L293: EV13 runs ONLY if at least one of {EV10, EV11, EV14} has a verified positive result AND remaining Package 05 budget > 25% covers 1% x 1.25 estimate.",
        "upstream_results": {
            "EV10": {"verdict": "P1_CALIBRATION_FAIL_NO_UNBLIND", "p_value": 1.0, "positive": False},
            "EV11": {"verdict": "G2_SLOT_FAIL", "p_value": pc.CP3_SLOT_P["EV11"], "positive": False},
            "EV14": {"verdict": slot_verdict, "p_value": p_slot, "positive": ev13_unlocked},
        },
        "verified_upstream_u_positives_count": 1 if ev13_unlocked else 0,
        "ev13_unlocked": ev13_unlocked,
        "conditional_gate_status": "UNLOCKED_PENDING_BUDGET_CHECK" if ev13_unlocked else "DEFERRED_NO_UPSTREAM_U_POSITIVE",
        "final_status": "UNLOCKED_PENDING_RUN" if ev13_unlocked else "DEFERRED_NO_UPSTREAM_U_POSITIVE",
        "p_value": None if ev13_unlocked else 1.0,
        "m_U_preserved": pc.FAMILY_M_U,
        "slot_5_preserved_never_shrunk": True,
        "decided_at_utc": res["completed_at_utc"],
    }
    (SANDBOX_DIR / "evidence/ev13_conditional_decision.json").write_text(
        json.dumps(ev13_dec, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8"
    )
    if not ev13_unlocked:
        ev13_gate_det = {
            "work_order_id": "CP-4 / 4A / Package 05",
            "card": "EV13",
            "slot_id": "U_SLOT_05_EV13",
            "conditional_gate_status": "DEFERRED_NO_UPSTREAM_U_POSITIVE",
            "verified_upstream_u_positives_count": 0,
            "ev14_slot_verdict": slot_verdict,
            "ev14_slot_p_value": p_slot,
            "ev13_p_value_preserved": 1.0,
            "family_m_U": pc.FAMILY_M_U,
            "ev13_decision_sha256": _sha(SANDBOX_DIR / "evidence/ev13_conditional_decision.json"),
            "historical_incident": "INC-E01-S2-01",
        }
        ev13_fin_det = dict(ev13_gate_det)
        ev13_fin_det["final_status"] = "DEFERRED_NO_UPSTREAM_U_POSITIVE"
        ev13_fin_det["cp4_master_holm_p_values"] = slot_p_map
        (SANDBOX_DIR / "evidence/ledger_detail_ev13_gate.json").write_text(
            json.dumps(ev13_gate_det, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8"
        )
        (SANDBOX_DIR / "evidence/ledger_detail_ev13_final.json").write_text(
            json.dumps(ev13_fin_det, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8"
        )

    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({
            "seq": 5, "stage": "P2_STEP2B_ISOLATED_SCORING_EV14_B20000", "status": final_status,
            "timestamp_utc": res["completed_at_utc"], "wall_seconds": res["wall_seconds"],
            "total_cpu_seconds": res["total_cpu_seconds"], "p2_scores_sha256": ssha,
            "lead_lag_sha256": ll_sha, "ev13_unlocked": ev13_unlocked,
        }, sort_keys=True) + "\n")
    print(json.dumps({
        "card": "EV14", "slot_verdict": slot_verdict, "slot_p": p_slot,
        "gates": gates, "key_metrics": key_m, "ev13_unlocked": ev13_unlocked,
        "ev13_status": ev13_dec["conditional_gate_status"], "wall_seconds": res["wall_seconds"],
    }, indent=2, default=float))


if __name__ == "__main__":
    main()
