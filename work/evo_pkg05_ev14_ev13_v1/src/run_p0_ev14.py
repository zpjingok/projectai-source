"""Stage P0 blind precheck for Package 05 / EV14 (<= 2019 Y ONLY; physically forbids reading >= 1577836800 Y).

Verifies:
  1. Outer Y physically blinded (-999 for all close_ts >= 1577836800; future diag cols absent).
  2. Panel parity checks: parent-child OHLC 0.0, clock_edges 0 mismatch, prefix-tamper 0.0, mirror <= 1e-12.
  3. Synthetic D1.2 §8.2 T02 & X01 counterexamples (swap keeps parent & multiset bit-identical, changes ordered;
     unclosed parent lookahead, cross-contract splice, missing-child misuse hard-rejected).
  4. Candidate delta hygiene (0 clock/symbol one-hots in candidate delta blocks and primary baseline).
  5. SUBBRANCH_05 & D1.2 §3.4 sample/block gates on 2016..2019 (>= 500 events, >= 100 blocks, >= 100 per core
     class [0, 1]; >= 1,000 total blocks across D; blind outer year counts). If underpowered ->
     HOLD_UNDERPOWERED_240M_CAPACITY (p = 1.0, zero P2).
  6. Real <= 2019 paired-difference residual ICC on block_8_240m / symbol_x_30d / sync_30d.
  7. ADV-RT-PKG03-03 >= 64-round bisection + 128-round confirmation for P1_delta & P1_2delta.
  8. 5-round wiring smoke + 1% (20-round) timing x 1.25 budget extrapolation.
  9. ADV-RT-EV16-01: captures audit_summary strictly BEFORE dump_trace_jsonl.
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
import pkg05_core as pc  # noqa: E402

REPO_ROOT = require_repo_root()


def _rss() -> int:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(r) if sys.platform == "darwin" else int(r) * 1024


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_t02_x01_checks() -> Dict[str, Any]:
    fx = pc.build_t02_fixture()
    pa = pc.aggregate_parent_from_children(fx["children_a"])
    pb = pc.aggregate_parent_from_children(fx["children_b"])
    cba = pc.candidate_blocks_with_fallback(fx["children_a"], fx["prev_close"], fx["A"], 1)
    cbb = pc.candidate_blocks_with_fallback(fx["children_b"], fx["prev_close"], fx["A"], 1)
    t02_ok = (
        pa == {"open": 100.0, "high": 103.0, "low": 99.0, "close": 102.0}
        and pa == pb
        and cba["multiset"] == cbb["multiset"]
        and cba["ordered"] != cbb["ordered"]
    )
    # X01: unclosed parent, cross-contract splice, missing child fallback
    unclosed_rej = False
    try:
        pc.map_children_to_parent(fx["parent"], fx["children_a"], fx["parent"]["close_ts"] - 1)
    except pc.EV14Reject as exc:
        unclosed_rej = exc.code == "UNCLOSED_PARENT_LOOKAHEAD"
    cross_kids = [dict(c) for c in fx["children_a"]]
    cross_kids[2]["contract_id"] = "SYN.OTHER"
    cross_rej = False
    try:
        pc.map_children_to_parent(fx["parent"], cross_kids, fx["parent"]["close_ts"])
    except pc.EV14Reject as exc:
        cross_rej = exc.code == "CROSS_CONTRACT_SPLICE"
    miss_fb = pc.candidate_blocks_with_fallback(fx["children_a"][:3], fx["prev_close"], fx["A"], 1)
    miss_ord_rej = False
    try:
        pc.ordered_block(pc.child_triples(fx["children_a"][:3], fx["prev_close"], fx["A"], 1))
    except pc.EV14Reject as exc:
        miss_ord_rej = exc.code == "MISSING_CHILD_NO_ORDERED_BLOCK"
    return {
        "t02_parent_identical_100_103_99_102": pa == pb == {"open": 100.0, "high": 103.0, "low": 99.0, "close": 102.0},
        "t02_multiset_bit_identical": cba["multiset"] == cbb["multiset"],
        "t02_ordered_changed": cba["ordered"] != cbb["ordered"],
        "x01_unclosed_parent_rejected": unclosed_rej,
        "x01_cross_contract_rejected": cross_rej,
        "x01_missing_child_fallback_identical": (not miss_fb["complete"]) and miss_fb["fallback"] == "PURE_PARENT_BASELINE_BOTH_ARMS",
        "x01_missing_child_direct_ordered_rejected": miss_ord_rej,
        "all_passed": bool(t02_ok and unclosed_rej and cross_rej and (not miss_fb["complete"]) and miss_ord_rej),
    }


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="run_p0_ev14", is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(), allowed_metadata_rels=(),
        allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"),
        allow_subprocess_spawn=True, mode="production",
    )
    import numpy as np
    import pandas as pd
    import ev14_models as em
    import ev14_p1_engine as pe
    from u20_core import weighted_icc_oneway_pure
    from u20_models_np import _softmax, fit_l2_multinomial_irls

    pman = json.loads((SANDBOX_DIR / "evidence/panel_manifest.json").read_text(encoding="utf-8"))
    wr = pman["worker_result"]
    blind_path = SANDBOX_DIR / "d_only_local/pkg05_240m_blind_train_y.parquet"
    if _sha(blind_path) != wr["blind_parquet"]["sha256"]:
        raise RuntimeError("blinded train-Y parquet SHA mismatch")

    df_blind = pd.read_parquet(blind_path)
    data = em.dataframe_to_ev14_arrays(df_blind)
    outer = data["close_ts"] >= pc.P_TRAIN_END_SHANGHAI_EXCLUSIVE
    blind_ok = bool(
        np.all(data["y_fp_h8_4state"][outer] == -999)
        and np.all(data["y_fp_h4_4state"][outer] == -999)
        and np.all(data["y_fp_h32_4state"][outer] == -999)
        and ("r_h8" not in df_blind.columns)
        and ("ll_disp_c1" not in df_blind.columns)
    )
    if not blind_ok:
        raise RuntimeError("BLINDNESS VIOLATION: outer Y leaked into P0!")

    out: Dict[str, Any] = {
        "schema_version": "PKG05_EV14_P0_BLIND_PRECHECK_V1",
        "outer_y_physically_blinded_verified": blind_ok,
        "blocked_outer_y_in_p0": [
            {
                "item_id": "OUTER_2020_2023_Y_IN_P0",
                "status": "BLOCKED_PHYSICALLY_MASKED_MINUS999_IN_P0",
                "detail": "All close_ts >= 1577836800 outcome columns verified == -999 and future diag columns absent before any P0 computation.",
            }
        ],
        "panel_checks": wr["checks"],
        "panel_status": wr["status"],
        "t02_x01_synthetic_counterexamples": run_t02_x01_checks(),
    }

    # Candidate delta hygiene (0 clock/symbol one-hots in candidate delta blocks & primary baseline)
    cand_cols = list(pc.ORDERED_COLS) + list(pc.MULTISET_COLS)
    prim_cols = em.EV14ArmDesign("B0_parent").columns()
    bad_cand = [c for c in cand_cols if c.startswith("sym_") or c.startswith("sess_") or "hour" in c or "clock" in c]
    bad_prim = [c for c in prim_cols if c.startswith("sym_") or c.startswith("sess_") or "hour" in c or "clock" in c]
    out["candidate_feature_hygiene"] = {
        "B0_parent_n_cols": len(prim_cols),
        "B_240_n_cols": len(em.EV14ArmDesign("B_240").columns()),
        "C_240_n_cols": len(em.EV14ArmDesign("C_240").columns()),
        "B0_parent_u20_n_cols": len(em.EV14ArmDesign("B0_parent_u20").columns()),
        "B_240_u20_n_cols": len(em.EV14ArmDesign("B_240_u20").columns()),
        "C_240_u20_n_cols": len(em.EV14ArmDesign("C_240_u20").columns()),
        "clock_symbol_onehots_in_candidate_delta": len(bad_cand),
        "clock_symbol_onehots_in_primary_baseline": len(bad_prim),
        "verdict": "PASS" if (not bad_cand and not bad_prim) else "FAIL",
    }

    # SUBBRANCH_05 & D1.2 §3.4 sample/block gates on 2016..2019 (+ blind outer block counts)
    w_all, scorable, rbmax, rbmin = em.ev14_wave_weights(data, horizon=8)
    trm = (~outer) & scorable & (data["y_fp_h8_4state"] >= 0)
    trm_c4 = trm & data["complete_4_children"]
    y_tr = data["y_fp_h8_4state"][trm]
    pooled_counts = {str(c): int(np.sum(y_tr == c)) for c in range(4)}
    per_year_train = {}
    for yr in pc.TRAIN_YEARS:
        m_y = trm & (data["year"] == yr)
        m_y4 = m_y & data["complete_4_children"]
        per_year_train[str(yr)] = {
            "rows": int(m_y.sum()),
            "complete_4_rows": int(m_y4.sum()),
            "unique_block_8": int(len(np.unique(data["block_8_240m_uid"][m_y]))),
            "class_counts": {str(c): int(np.sum(data["y_fp_h8_4state"][m_y] == c)) for c in range(4)},
        }
    outer_blind_counts = {}
    for yr in pc.OUTER_VAL_YEARS:
        m_y = outer & scorable & (data["year"] == yr)
        m_y4 = m_y & data["complete_4_children"]
        outer_blind_counts[str(yr)] = {
            "rows": int(m_y.sum()),
            "complete_4_rows": int(m_y4.sum()),
            "unique_block_8": int(len(np.unique(data["block_8_240m_uid"][m_y]))),
        }
    total_scorable_blocks = int(len(np.unique(data["block_8_240m_uid"][scorable])))
    class_tags = {
        str(c): (
            "ACTIVE_CLASS" if c in pc.ACTIVE_OVR_CLASSES and pooled_counts[str(c)] >= pc.SUBBRANCH_05_MIN_CLASS_N
            else ("ACTIVE_CLASS_DISCLOSED_GE_100" if pooled_counts[str(c)] >= pc.SUBBRANCH_05_MIN_CLASS_N else "HOLD_RARE_SINGLE_CLASS")
        )
        for c in range(4)
    }
    inner_purge_checks = {}
    for iv in (2018, 2019):
        iv_ts = em.year_start_ts(iv)
        itr = scorable & (data["close_ts"] < iv_ts) & (data["purge_end_ts_h8_plus4"] > 0) & (data["purge_end_ts_h8_plus4"] < iv_ts) & (rbmax < iv_ts) & (data["y_fp_h8_4state"] >= 0)
        iva = scorable & (data["year"] == iv) & (rbmin >= iv_ts) & (data["y_fp_h8_4state"] >= 0)
        ov = len(set(data["block_8_240m_uid"][itr].tolist()) & set(data["block_8_240m_uid"][iva].tolist()))
        inner_purge_checks["inner_val_" + str(iv)] = {
            "train_rows": int(itr.sum()), "val_rows": int(iva.sum()),
            "train_complete_4_rows": int((itr & data["complete_4_children"]).sum()),
            "val_complete_4_rows": int((iva & data["complete_4_children"]).sum()),
            "train_unique_block_8": int(len(np.unique(data["block_8_240m_uid"][itr]))),
            "val_unique_block_8": int(len(np.unique(data["block_8_240m_uid"][iva]))),
            "shared_block_8": ov,
        }

    cap_gates = {
        "train_events_ge_500": int(trm.sum()) >= pc.SAMPLE_GATE_MIN_EVENTS,
        "train_blocks_ge_100": int(len(np.unique(data["block_8_240m_uid"][trm]))) >= pc.SAMPLE_GATE_MIN_BLOCKS,
        "train_core_classes_0_1_ge_100_pooled": all(pooled_counts[str(c)] >= pc.SUBBRANCH_05_MIN_CLASS_N for c in (0, 1)),
        "train_core_classes_0_1_ge_100_each_year": all(
            per_year_train[str(yr)]["class_counts"][str(c)] >= pc.SUBBRANCH_05_MIN_CLASS_N for yr in pc.TRAIN_YEARS for c in (0, 1)
        ),
        "outer_each_year_events_ge_500": all(v["rows"] >= pc.SAMPLE_GATE_MIN_EVENTS for v in outer_blind_counts.values()),
        "outer_each_year_blocks_ge_100": all(v["unique_block_8"] >= pc.SAMPLE_GATE_MIN_BLOCKS for v in outer_blind_counts.values()),
        "total_scorable_blocks_ge_1000": total_scorable_blocks >= pc.SAMPLE_GATE_MIN_TOTAL_BLOCKS,
    }
    capacity_ok = all(cap_gates.values())
    out["subbranch_05_and_capacity_240m"] = {
        "train_scorable_rows": int(trm.sum()),
        "train_complete_4_rows": int(trm_c4.sum()),
        "train_unique_block_8": int(len(np.unique(data["block_8_240m_uid"][trm]))),
        "total_scorable_blocks_all_years": total_scorable_blocks,
        "pooled_4state_counts_train": pooled_counts,
        "per_year_4state_counts_train": per_year_train,
        "outer_blind_counts_no_y": outer_blind_counts,
        "class_status_tags": class_tags,
        "prelocked_primary_active_ovr_classes": list(pc.ACTIVE_OVR_CLASSES),
        "class_2_ge_100_sensitivity_disclosed": bool(pooled_counts["2"] >= pc.SUBBRANCH_05_MIN_CLASS_N),
        "inner_purge_and_whole_cluster_checks": inner_purge_checks,
        "capacity_gates": cap_gates,
        "capacity_ok": capacity_ok,
    }

    if not capacity_ok:
        out["p0_verdict"] = "HOLD_UNDERPOWERED_240M_CAPACITY"
        out["wall_seconds"] = round(time.perf_counter() - t0, 3)
        out["completed_at_utc"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out["audit_summary"] = AUDIT_CONTROLLER.summary()
        AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence/file_access_trace.jsonl", append=True)
        (SANDBOX_DIR / "evidence/p0_blind_precheck.json").write_text(json.dumps(out, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
        print(json.dumps({"p0_verdict": out["p0_verdict"], "capacity_gates": cap_gates}, indent=2))
        return

    # Real <= 2019 paired-difference residual ICC on B_240 vs C_240 (on complete-4-child train rows)
    sl_tr4 = {k: v[trm_c4] for k, v in data.items() if isinstance(v, np.ndarray) and v.shape[:1] == trm_c4.shape}
    y_tr4 = data["y_fp_h8_4state"][trm_c4]
    w_tr4 = w_all[trm_c4]
    Xb = em.EV14ArmDesign("B_240").fit_transform(sl_tr4, w_tr4)
    Xc = em.EV14ArmDesign("C_240").fit_transform(sl_tr4, w_tr4)
    b0_b, B_b = fit_l2_multinomial_irls(Xb, y_tr4, w_tr4, C=0.1, n_classes=4)
    b0_c, B_c = fit_l2_multinomial_irls(Xc, y_tr4, w_tr4, C=0.1, n_classes=4)
    Pb = _softmax(b0_b[None, :] + Xb @ B_b.T)
    Pc = _softmax(b0_c[None, :] + Xc @ B_c.T)
    Y_oh = np.zeros((len(y_tr4), 4), dtype=np.float64)
    Y_oh[np.arange(len(y_tr4)), y_tr4] = 1.0
    brier_diff = np.sum((Pb - Y_oh) ** 2, axis=1) - np.sum((Pc - Y_oh) ** 2, axis=1)
    r_cls0 = (y_tr4 == 0).astype(np.float64) - Pb[:, 0]
    out["real_train_le2019_paired_diff_residual_icc"] = {
        "brier_diff_block_8_240m": weighted_icc_oneway_pure(brier_diff.tolist(), data["block_8_240m_uid"][trm_c4].tolist()),
        "brier_diff_symbol_x_30d": weighted_icc_oneway_pure(brier_diff.tolist(), data["symbol_30d_block_id"][trm_c4].tolist()),
        "brier_diff_sync_30d": weighted_icc_oneway_pure(brier_diff.tolist(), data["sync_30d_block_id"][trm_c4].tolist()),
        "b240_cls0_resid_block_8_240m": weighted_icc_oneway_pure(r_cls0.tolist(), data["block_8_240m_uid"][trm_c4].tolist()),
    }

    # ADV-RT-PKG03-03: >= 64-round bisection + 128-round confirm + 5-round smoke + 1% (20-round) timing x 1.25
    spawn = mp.get_context("spawn")
    cals: Dict[str, Any] = {}
    smoke5: Dict[str, Any] = {}
    timing20: Dict[str, Any] = {}
    with ProcessPoolExecutor(max_workers=4, mp_context=spawn) as ex:
        tc = time.perf_counter()
        cals["EV14_delta_0p020"] = pe.calibrate_gamma_ev14(
            1.0, pc.SEED_ROOT + pe.DESIGN_SEED_OFFSETS["EV14_delta"],
            pc.SEED_ROOT + pe.DESIGN_SEED_OFFSETS["EV14_confirm_delta"],
            ex, lo=0.0, hi=0.60, rounds_per_iter=64, iters=12, confirm_rounds=128,
        )
        cals["EV14_2delta_0p040"] = pe.calibrate_gamma_ev14(
            2.0, pc.SEED_ROOT + pe.DESIGN_SEED_OFFSETS["EV14_2delta"],
            pc.SEED_ROOT + pe.DESIGN_SEED_OFFSETS["EV14_confirm_2delta"],
            ex, lo=0.0, hi=1.40, rounds_per_iter=64, iters=12, confirm_rounds=128,
        )
        cals["calibration_wall_seconds"] = round(time.perf_counter() - tc, 3)

        gam = {
            "EV14_G2_P1_delta": cals["EV14_delta_0p020"]["calibrated_gamma"],
            "EV14_G2_P1_2delta": cals["EV14_2delta_0p040"]["calibrated_gamma"],
        }
        for env in pe.ENV_SEED_OFFSETS:
            r5 = pe.run_env(env, 5, gam.get(env, 0.0), ex, seed_root=pc.SEED_ROOT + 9000000)
            smoke5[env] = {
                "rounds": 5, "nominal_reject_count": r5["nominal_reject_count"],
                "full_promotion_count": r5["full_promotion_count"],
                "mean_delta_macro": r5["mean_delta_macro_ovr_auc"], "mean_brier_skill": r5["mean_brier_skill"],
            }
            te = time.perf_counter()
            r20 = pe.run_env(env, 20, gam.get(env, 0.0), ex, seed_root=pc.SEED_ROOT + 9500000)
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
        "ev14_p1_total_extrapolated_min_x1p25": p1_est_min,
        "fits_builder_380min_budget": bool(p1_est_min < 250.0),
    }

    ck = wr["checks"]
    checks = [
        wr["status"] == "PANEL_BUILT_OK",
        ck["parent_child_ohlc_max_abs_err"] == 0.0,
        ck["clock_edges_parent_close_mismatch"] == 0,
        ck["clock_edges_60m_ts_mismatch"] == 0,
        ck["mirror_symmetry_max_abs_err"] <= 1e-12,
        ck["prefix_truncation_tamper_max_abs_err"] == 0.0,
        out["t02_x01_synthetic_counterexamples"]["all_passed"],
        out["candidate_feature_hygiene"]["verdict"] == "PASS",
        capacity_ok,
        all(v["shared_block_8"] == 0 for v in inner_purge_checks.values()),
        cals["EV14_delta_0p020"]["confirm_binding_ratio"] >= 0.97,
        cals["EV14_2delta_0p040"]["confirm_binding_ratio"] >= 0.97,
        cals["EV14_delta_0p020"]["confirm_nominal_reject_rate"] >= 0.85,
        cals["EV14_2delta_0p040"]["confirm_full_promotion_rate"] >= 0.85,
        bool(p1_est_min < 250.0),
    ]
    out["p0_check_vector"] = checks
    out["p0_verdict"] = "P0_BLIND_PRECHECK_PASS" if all(checks) else "P0_BLIND_PRECHECK_FAIL"
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    out["wall_seconds"] = round(time.perf_counter() - t0, 3)
    out["cpu_seconds_incl_children"] = round(
        (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + ruc.ru_utime + ruc.ru_stime, 3
    )
    out["peak_rss_bytes"] = _rss()
    out["completed_at_utc"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # ADV-RT-EV16-01: capture audit_summary STRICTLY BEFORE dump_trace_jsonl
    out["audit_summary"] = AUDIT_CONTROLLER.summary()
    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence/file_access_trace.jsonl", append=True)
    (SANDBOX_DIR / "evidence/p0_blind_precheck.json").write_text(
        json.dumps(out, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8"
    )
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "seq": 2, "stage": "P0_BLIND_PRECHECK_EV14", "status": out["p0_verdict"],
            "timestamp_utc": out["completed_at_utc"], "wall_seconds": out["wall_seconds"],
            "cpu_seconds": out["cpu_seconds_incl_children"], "peak_rss_bytes": out["peak_rss_bytes"],
        }, sort_keys=True) + "\n")
    print(json.dumps({
        "p0_verdict": out["p0_verdict"], "checks": checks,
        "pooled_4state_train": pooled_counts, "class_tags": class_tags,
        "gamma_delta": cals["EV14_delta_0p020"]["calibrated_gamma"],
        "confirm_delta_ratio": cals["EV14_delta_0p020"]["confirm_binding_ratio"],
        "confirm_delta_nom_rate": cals["EV14_delta_0p020"]["confirm_nominal_reject_rate"],
        "gamma_2delta": cals["EV14_2delta_0p040"]["calibrated_gamma"],
        "confirm_2delta_ratio": cals["EV14_2delta_0p040"]["confirm_binding_ratio"],
        "confirm_2delta_promo_rate": cals["EV14_2delta_0p040"]["confirm_full_promotion_rate"],
        "p1_est_min_x1p25": p1_est_min,
        "wall_seconds": out["wall_seconds"],
    }, indent=2, default=float))
    if out["p0_verdict"] != "P0_BLIND_PRECHECK_PASS":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
