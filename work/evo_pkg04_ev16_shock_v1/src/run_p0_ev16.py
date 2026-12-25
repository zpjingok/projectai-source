"""Stage P0 blind precheck for Package 04 / EV16 (<= 2019 Y ONLY; physically forbids reading >= 1577836800 Y).

Verifies:
  1. Outer Y physically blinded (-999 / NaN for close_ts >= 1577836800).
  2. Exact D8_shock parity vs U20 mother pool, prefix-tamper 0.0, mirror symmetry < 1e-12.
  3. Candidate delta block hygiene (0 clock / symbol one-hots).
  4. Exact triggered shock bar counts, deduplicated block_32 counts, H32+4 purge & whole-cluster exclusion,
     and SUBBRANCH_05 per-fold (2016..2019) 4-state counts (active [0,1] >= 100; rare < 100 tagged HOLD_RARE_SINGLE_CLASS).
  5. Real <= 2019 paired-difference residual ICC on block_32 / symbol_x_30d / sync_30d (ADV-01C-RT-04).
  6. ADV-RT-PKG03-03 >= 64-round bisection + 128-round confirmation for P1_delta (+0.020) & P1_2delta (+0.040).
  7. 5-round wiring smoke + 1% (20-round) timing x 1.25 budget extrapolation.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import datetime as dt
import hashlib
import json
import multiprocessing as mp
import os
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_k] = "1"

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.data import require_repo_root  # noqa: E402
from core_v2.guards import AUDIT_CONTROLLER, install_runtime_audit_hook  # noqa: E402
import ev16_core as ec  # noqa: E402

REPO_ROOT = require_repo_root()
BLIND_REL = ec.U20_REL + "/d_only_local/u20_features_and_train_y.parquet"


def _rss() -> int:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(r) if sys.platform == "darwin" else int(r) * 1024


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=ec.SANDBOX_REL, proc_tag="run_p0_ev16", is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(), allowed_metadata_rels=(BLIND_REL,),
        allowed_static_readonly_rels=(), allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"),
        allow_subprocess_spawn=True, mode="production",
    )
    import numpy as np
    import pandas as pd
    import ev16_models as em
    import ev16_p1_engine as pe
    from u20_core import weighted_icc_oneway_pure
    from u20_models_np import _softmax, fit_l2_multinomial_irls

    pman = json.loads((SANDBOX_DIR / "evidence/panel_manifest.json").read_text(encoding="utf-8"))
    wr = pman["worker_result"]
    if _sha(REPO_ROOT / BLIND_REL) != ec.U20_BLINDED_TRAIN_Y_SHA256:
        raise RuntimeError("blinded train-Y SHA mismatch")
    if _sha(SANDBOX_DIR / "d_only_local/ev16_shock_rows.parquet") != wr["shock_rows_parquet"]["sha256"]:
        raise RuntimeError("ev16_shock_rows SHA mismatch")

    df_blind = pd.read_parquet(REPO_ROOT / BLIND_REL)
    shock_rows = pd.read_parquet(SANDBOX_DIR / "d_only_local/ev16_shock_rows.parquet")
    data = em.load_shock_model_data(df_blind, shock_rows)

    outer = data["close_ts"] >= ec.P_TRAIN_END_SHANGHAI_EXCLUSIVE
    blind_ok = bool(
        np.all(data["y_fp_4state"][outer] == -999)
        and np.all(data["y_clean_adv"][outer] == -999)
        and np.all(data["y_term_3state"][outer] == -999)
        and np.all(np.isnan(data["D8_entry"][outer]))
    )
    if not blind_ok:
        raise RuntimeError("BLINDNESS VIOLATION: outer Y leaked into P0!")

    out: Dict[str, Any] = {
        "schema_version": "EV16_P0_BLIND_PRECHECK_V1",
        "outer_y_physically_blinded_verified": blind_ok,
        "blocked_outer_y_in_p0": [
            {"item_id": "OUTER_2020_2023_Y_IN_P0", "status": "BLOCKED_PHYSICALLY_MASKED_MINUS999_IN_P0",
             "detail": "All close_ts >= 1577836800 outcome columns verified == -999 / NaN before any P0 computation."}
        ],
    }
    out["panel_checks"] = {
        k: wr[k] for k in (
            "status", "u20_reconciliation_exact", "u20_reconciliation", "shock_trigger_counts",
            "max_parity_abs_err", "mirror_symmetry_max_abs_err", "prefix_truncation_tamper_max_abs_err",
            "max_close_ts_shanghai", "max_close_ts_lt_cutoff", "subbar_stats",
            "pre_seg32_missing_rows", "pre_comp_missing_rows", "micro5m_missing_rows",
        )
    }

    # Candidate delta block hygiene
    cand_cols = list(ec.EV16_CANDIDATE_DELTA_COLS)
    bad_cols = [c for c in cand_cols if c.startswith("sym_") or c.startswith("sess_") or "hour" in c or "clock" in c]
    out["candidate_feature_hygiene"] = {
        "b_shock_n_cols": len(em.ShockArmDesign("B_shock").columns()),
        "c_shock_n_cols": len(em.ShockArmDesign("C_shock").columns()),
        "b_shock_no_clock_n_cols": len(em.ShockArmDesign("B_shock_no_clock").columns()),
        "c_shock_no_clock_n_cols": len(em.ShockArmDesign("C_shock_no_clock").columns()),
        "candidate_delta_columns": sorted(cand_cols),
        "clock_symbol_onehots_in_candidate_blocks": len(bad_cols),
        "verdict": "PASS" if not bad_cols else "FAIL",
    }

    # SUBBRANCH_05 per-fold (2016..2019) & pooled train 4-state counts + purge/whole-cluster verification
    w_all, scorable, rbmax, rbmin = em.shock_wave_weights(data)
    trm = (~outer) & scorable & (data["y_fp_4state"] >= 0)
    y_tr = data["y_fp_4state"][trm]
    yr_tr = data["year"][trm]
    pooled_counts = {str(c): int(np.sum(y_tr == c)) for c in range(4)}
    per_fold_counts = {}
    for yr in (2016, 2017, 2018, 2019):
        m_y = trm & (data["year"] == yr)
        per_fold_counts[str(yr)] = {
            "rows": int(m_y.sum()),
            "unique_block_32": int(len(np.unique(data["d10_block_32_uid"][m_y]))),
            "class_counts": {str(c): int(np.sum(data["y_fp_4state"][m_y] == c)) for c in range(4)},
        }
    class_tags = {}
    for c in range(4):
        n_c = pooled_counts[str(c)]
        class_tags[str(c)] = "ACTIVE_CLASS" if n_c >= ec.SUBBRANCH_05_MIN_CLASS_N else "HOLD_RARE_SINGLE_CLASS"
    active_ge_100 = all(pooled_counts[str(c)] >= ec.SUBBRANCH_05_MIN_CLASS_N for c in ec.ACTIVE_OVR_CLASSES)
    # Check inner fold 2018 & 2019 purge & zero block_32 overlap
    inner_purge_checks = {}
    for iv in (2018, 2019):
        iv_ts = em.year_start_ts(iv)
        itr = scorable & (data["close_ts"] < iv_ts) & (data["purge_end_ts_h32_plus4"] > 0) & (data["purge_end_ts_h32_plus4"] < iv_ts) & (rbmax < iv_ts) & (data["y_fp_4state"] >= 0)
        iva = scorable & (data["year"] == iv) & (rbmin >= iv_ts) & (data["y_fp_4state"] >= 0)
        ov = len(set(data["d10_block_32_uid"][itr].tolist()) & set(data["d10_block_32_uid"][iva].tolist()))
        inner_purge_checks["inner_val_" + str(iv)] = {
            "train_rows": int(itr.sum()), "val_rows": int(iva.sum()),
            "train_unique_block_32": int(len(np.unique(data["d10_block_32_uid"][itr]))),
            "val_unique_block_32": int(len(np.unique(data["d10_block_32_uid"][iva]))),
            "shared_block_32": ov,
        }
    out["subbranch_05_train_2016_2019"] = {
        "train_scorable_rows": int(trm.sum()),
        "train_unique_block_32": int(len(np.unique(data["d10_block_32_uid"][trm]))),
        "pooled_4state_counts": pooled_counts,
        "per_year_4state_counts": per_fold_counts,
        "class_status_tags": class_tags,
        "active_classes_0_1_ge_100": active_ge_100,
        "inner_purge_and_whole_cluster_checks": inner_purge_checks,
    }

    # ADV-01C-RT-04: real <= 2019 paired-difference residual ICC on B_shock vs C_shock (inner OOF 2018..2019 + train fit)
    sl_tr = {k: v[trm] for k, v in data.items() if isinstance(v, np.ndarray) and v.shape[:1] == trm.shape}
    des_b = em.ShockArmDesign("B_shock")
    des_c = em.ShockArmDesign("C_shock")
    Xb = des_b.fit_transform(sl_tr, w_all[trm])
    Xc = des_c.fit_transform(sl_tr, w_all[trm])
    b0_b, B_b = fit_l2_multinomial_irls(Xb, y_tr, w_all[trm], C=0.1, n_classes=4)
    b0_c, B_c = fit_l2_multinomial_irls(Xc, y_tr, w_all[trm], C=0.1, n_classes=4)
    Pb = _softmax(b0_b[None, :] + Xb @ B_b.T)
    Pc = _softmax(b0_c[None, :] + Xc @ B_c.T)
    Y_oh = np.zeros((len(y_tr), 4), dtype=np.float64)
    Y_oh[np.arange(len(y_tr)), y_tr] = 1.0
    # Paired Brier loss difference per row: loss(B_shock) - loss(C_shock)
    brier_diff = np.sum((Pb - Y_oh) ** 2, axis=1) - np.sum((Pc - Y_oh) ** 2, axis=1)
    # Also class-0 B_shock residual
    r_cls0 = (y_tr == 0).astype(np.float64) - Pb[:, 0]
    out["real_train_le2019_paired_diff_residual_icc"] = {
        "brier_diff_block_32": weighted_icc_oneway_pure(brier_diff.tolist(), data["d10_block_32_uid"][trm].tolist()),
        "brier_diff_symbol_x_30d": weighted_icc_oneway_pure(brier_diff.tolist(), data["symbol_30d_block_id"][trm].tolist()),
        "brier_diff_sync_30d": weighted_icc_oneway_pure(brier_diff.tolist(), data["sync_30d_block_id"][trm].tolist()),
        "b_shock_cls0_resid_block_32": weighted_icc_oneway_pure(r_cls0.tolist(), data["d10_block_32_uid"][trm].tolist()),
    }

    # ADV-RT-PKG03-03: >= 64-round bisection + 128-round confirmation + 5-round smoke + 1% (20-round) timing x 1.25
    spawn = mp.get_context("spawn")
    cals: Dict[str, Any] = {}
    smoke5: Dict[str, Any] = {}
    timing20: Dict[str, Any] = {}
    with ProcessPoolExecutor(max_workers=4, mp_context=spawn) as ex:
        tc = time.perf_counter()
        cals["EV16_delta_0p020"] = pe.calibrate_gamma_ev16(
            1.0, ec.SEED_ROOT + pe.DESIGN_SEED_OFFSETS["EV16_delta"],
            ec.SEED_ROOT + pe.DESIGN_SEED_OFFSETS["EV16_confirm_delta"],
            ex, lo=0.0, hi=0.35, rounds_per_iter=64, iters=12, confirm_rounds=128,
        )
        cals["EV16_2delta_0p040"] = pe.calibrate_gamma_ev16(
            2.0, ec.SEED_ROOT + pe.DESIGN_SEED_OFFSETS["EV16_2delta"],
            ec.SEED_ROOT + pe.DESIGN_SEED_OFFSETS["EV16_confirm_2delta"],
            ex, lo=0.0, hi=0.50, rounds_per_iter=64, iters=12, confirm_rounds=128,
        )
        cals["calibration_wall_seconds"] = round(time.perf_counter() - tc, 3)

        gam = {
            "EV16_G2_P1_delta": cals["EV16_delta_0p020"]["calibrated_gamma"],
            "EV16_G2_P1_2delta": cals["EV16_2delta_0p040"]["calibrated_gamma"],
        }
        for env in pe.ENV_SEED_OFFSETS:
            # 5-round wiring smoke (independent seed namespace +9e6)
            r5 = pe.run_env(env, 5, gam.get(env, 0.0), ex, seed_root=ec.SEED_ROOT + 9000000)
            smoke5[env] = {
                "rounds": 5, "nominal_reject_count": r5["nominal_reject_count"],
                "full_promotion_count": r5["full_promotion_count"],
                "mean_delta_macro": r5["mean_delta_macro_ovr_auc"], "mean_brier_skill": r5["mean_brier_skill"],
            }
            # 1% (20-round) timing extrapolation x 1.25 (independent seed namespace +9500000)
            te = time.perf_counter()
            r20 = pe.run_env(env, 20, gam.get(env, 0.0), ex, seed_root=ec.SEED_ROOT + 9500000)
            el = time.perf_counter() - te
            timing20[env] = {
                "rounds": 20, "wall_20_rounds_s": round(el, 3),
                "nominal_reject_count": r20["nominal_reject_count"],
                "full_promotion_count": r20["full_promotion_count"],
                "extrapolated_2000_rounds_min_x1p25": round(el * 100.0 * 1.25 / 60.0, 2),
            }

    p1_est_min = round(sum(v["extrapolated_2000_rounds_min_x1p25"] for v in timing20.values()), 2)
    out["p1_signal_gamma_calibrations"] = cals
    out["wiring_smoke_and_1pct_timing"] = {
        "smoke_5_rounds": smoke5,
        "timing_1pct_20_rounds": timing20,
        "ev16_p1_total_extrapolated_min_x1p25": p1_est_min,
        "fits_builder_380min_budget": bool(p1_est_min < 200.0),
    }

    checks = [
        out["panel_checks"]["status"] == "PANEL_BUILT_OK",
        out["panel_checks"]["u20_reconciliation_exact"],
        out["panel_checks"]["max_parity_abs_err"] == 0.0,
        out["panel_checks"]["mirror_symmetry_max_abs_err"] <= 1e-12,
        out["panel_checks"]["prefix_truncation_tamper_max_abs_err"] == 0.0,
        out["panel_checks"]["max_close_ts_lt_cutoff"],
        out["candidate_feature_hygiene"]["verdict"] == "PASS",
        active_ge_100,
        all(v["shared_block_32"] == 0 for v in inner_purge_checks.values()),
        cals["EV16_delta_0p020"]["confirm_binding_ratio"] >= 0.97,
        cals["EV16_2delta_0p040"]["confirm_binding_ratio"] >= 0.97,
        cals["EV16_delta_0p020"]["confirm_nominal_reject_rate"] >= 0.85,
        cals["EV16_2delta_0p040"]["confirm_full_promotion_rate"] >= 0.85,
    ]
    out["p0_check_vector"] = checks
    out["p0_verdict"] = "P0_BLIND_PRECHECK_PASS" if all(checks) else "P0_BLIND_PRECHECK_FAIL"
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    out["wall_seconds"] = round(time.perf_counter() - t0, 3)
    out["cpu_seconds_incl_children"] = round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + ruc.ru_utime + ruc.ru_stime, 3)
    out["peak_rss_bytes"] = _rss()
    out["completed_at_utc"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence/file_access_trace.jsonl", append=True)
    out["audit_summary"] = AUDIT_CONTROLLER.summary()
    (SANDBOX_DIR / "evidence/p0_blind_precheck.json").write_text(json.dumps(out, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "seq": 2, "stage": "P0_BLIND_PRECHECK", "status": out["p0_verdict"],
            "timestamp_utc": out["completed_at_utc"], "wall_seconds": out["wall_seconds"],
            "cpu_seconds": out["cpu_seconds_incl_children"], "peak_rss_bytes": out["peak_rss_bytes"],
        }, sort_keys=True) + "\n")
    print(json.dumps({
        "p0_verdict": out["p0_verdict"], "checks": checks,
        "pooled_4state": pooled_counts, "class_tags": class_tags,
        "gamma_delta": cals["EV16_delta_0p020"]["calibrated_gamma"],
        "confirm_delta_ratio": cals["EV16_delta_0p020"]["confirm_binding_ratio"],
        "confirm_delta_nom_rate": cals["EV16_delta_0p020"]["confirm_nominal_reject_rate"],
        "gamma_2delta": cals["EV16_2delta_0p040"]["calibrated_gamma"],
        "confirm_2delta_ratio": cals["EV16_2delta_0p040"]["confirm_binding_ratio"],
        "confirm_2delta_promo_rate": cals["EV16_2delta_0p040"]["confirm_full_promotion_rate"],
        "p1_est_min_x1p25": p1_est_min,
        "wall_seconds": out["wall_seconds"],
    }, indent=2, default=float))
    if out["p0_verdict"] != "P0_BLIND_PRECHECK_PASS":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
