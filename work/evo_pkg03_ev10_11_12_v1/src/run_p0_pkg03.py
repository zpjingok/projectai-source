"""Stage P0 blind precheck for Package 03 (EV10 / EV11 / EV12), <= 2019 Y ONLY.

Reads the physically blinded U20 train-Y parquet (every Y with close_ts >= 1577836800 is -999) plus the
Package-03 panel / static rows. Writes evidence/p0_blind_precheck.json.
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
import pkg03_core as pc  # noqa: E402

REPO_ROOT = require_repo_root()
BLIND_REL = pc.U20_REL + "/d_only_local/u20_features_and_train_y.parquet"
# CHANGELOG C-05: EV11 drift bisection upper bounds widened after P0 run #1 hit the bound (2delta ratio 0.516 at 0.2)
EV11_HI_D = 0.3
EV11_HI_2D = 0.6


def _rss() -> int:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(r) if sys.platform == "darwin" else int(r) * 1024


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def t01_test() -> Dict[str, Any]:
    from u20_core import compute_pure_u20_features_at_bar
    res: Dict[str, Any] = {}
    fx = {sw: pc.build_t01_fixture(sw) for sw in (False, True)}
    t = len(fx[False]["C"]) - 1
    rows = {}
    for sw, f in fx.items():
        O, H, L, C = f["O"], f["H"], f["L"], f["C"]
        A = pc.atr_at(H, L, C, 60, t)
        trip, _ = pc.segment_triples(H, L, C, t, 1, A)
        u20 = compute_pure_u20_features_at_bar(O, H, L, C, [1500000000 + 3600 * i for i in range(len(C))], t, "DCE.p", 1)
        rows[sw] = {"A": A, "ordered": trip, "sorted": pc.lexsort_triples(trip), "ep32": pc.endpoint32(H, L, C, t, 1, A),
                    "u20": {k: v for k, v in u20.items()}, "atr240": pc.atr_at(H, L, C, 240, t), "atr14": pc.atr_at(H, L, C, 14, t)}
    a, b = rows[False], rows[True]
    cand_b0_identical = a["sorted"] == b["sorted"] and a["ep32"] == b["ep32"]
    b1_changes = a["ordered"] != b["ordered"]
    diff_cols = sorted(k for k in a["u20"] if a["u20"][k] != b["u20"][k])
    res["fixture"] = "D1.2 §8.2 T01: first two 8-bar segments carry only a first-bar intra-bar round trip (100->103->100 / 100->99->100), swapped"
    res["atr60_equal"] = a["A"] == b["A"]
    res["atr240_equal"] = a["atr240"] == b["atr240"]
    res["atr14_equal"] = a["atr14"] == b["atr14"]
    res["b0_candidate_block_bit_identical"] = bool(cand_b0_identical)
    res["b1_ordered_block_changes"] = bool(b1_changes)
    res["b1_ordered_unswapped"] = a["ordered"]
    res["b1_ordered_swapped"] = b["ordered"]
    res["u20_baseline_columns_differing"] = diff_cols
    res["disclosure"] = ("U20 V1 inherits log_atr24_atr60 (and the unused bar_shock_d8): the ATR24 window (t-23..t) contains bar t-23 = "
                         "first bar of segment 2, so the swap changes it by construction. D1.2 T01 locks only last-20 bars, TR14 and "
                         "ATR60/ATR240 sums, all of which are verified equal; every other B / B0 column is bit-identical.")
    allowed = {"log_atr24_atr60", "bar_shock_d8"}
    res["verdict"] = "PASS_WITH_DISCLOSURE" if (cand_b0_identical and b1_changes and res["atr60_equal"] and res["atr240_equal"]
                                                and res["atr14_equal"] and set(diff_cols) <= allowed) else "FAIL"
    # in-segment indistinguishability example (D1.2 §8.2): triples equal, order differs
    p1 = [100.0]; p2 = [100.0]
    for dlt in (2, 3, -1, -1, 0, 0, 0, 0):
        p1.append(p1[-1] + dlt)
    for dlt in (3, -1, -1, 2, 0, 0, 0, 0):
        p2.append(p2[-1] + dlt)
    H1 = [max(p1[i - 1], p1[i]) for i in range(1, 9)]; L1 = [min(p1[i - 1], p1[i]) for i in range(1, 9)]
    H2 = [max(p2[i - 1], p2[i]) for i in range(1, 9)]; L2 = [min(p2[i - 1], p2[i]) for i in range(1, 9)]
    H2[0] = 105.0
    tri1 = (p1[-1] - p1[0], max(H1) - min(L1), sum(abs(p1[i] - p1[i - 1]) for i in range(1, 9)))
    tri2 = (p2[-1] - p2[0], max(H2) - min(L2), sum(abs(p2[i] - p2[i - 1]) for i in range(1, 9)))
    res["in_segment_indistinguishable_example"] = {"triple_path1": tri1, "triple_path2": tri2, "triples_equal": tri1 == tri2 == (3.0, 5.0, 7.0)}
    return res


def grammar_symbol_checks(panel_df, np) -> Dict[str, Any]:
    import pkg03_features_np as fnp
    sub = panel_df[panel_df["contract_key"] == 0]
    O = sub["open"].to_numpy(); H = sub["high"].to_numpy(); L = sub["low"].to_numpy(); C = sub["close"].to_numpy(); A = sub["atr60"].to_numpy()
    desc = fnp.bar_raw_descriptors(O, H, L, C, A)
    thr = {"flat": 0.2, "doji": 0.17, "strong": 0.52, "r1": 0.69, "r2": 1.06}
    v_sym = {s: fnp.bar_symbols(desc, thr, float(s)) for s in (1, -1)}
    mism = 0; mir = 0; checked = 0
    for j in range(61, min(len(C), 400)):
        for s in (1, -1):
            ref = pc.ev11_bar_symbol(O, H, L, C, j, s, float(A[j]), thr)
            if ref != int(v_sym[s][j]):
                mism += 1
        cref = float(C[j])
        Om, Hm, Lm, Cm = pc.mirror_ohlc(O[: j + 1], H[: j + 1], L[: j + 1], C[: j + 1], cref)
        if pc.ev11_bar_symbol(Om, Hm, Lm, Cm, j, -1, float(A[j]), thr) != pc.ev11_bar_symbol(O, H, L, C, j, 1, float(A[j]), thr):
            mir += 1
        checked += 1
    return {"bars_checked": checked, "vectorized_vs_reference_mismatches": mism, "mirror_mismatches": mir,
            "verdict": "PASS" if (mism == 0 and mir == 0 and checked > 100) else "FAIL"}


def grammar_prefix_tamper(panel_df, data, np) -> Dict[str, Any]:
    """Grammar features at t must not change when every bar after t is corrupted (thresholds/tables fixed)."""
    import pkg03_features_np as fnp
    sub = panel_df[panel_df["contract_key"] == 3]
    O = sub["open"].to_numpy().copy(); H = sub["high"].to_numpy().copy(); L = sub["low"].to_numpy().copy(); C = sub["close"].to_numpy().copy()
    A = sub["atr60"].to_numpy().copy()
    thr = {"flat": 0.2, "doji": 0.17, "strong": 0.52, "r1": 0.69, "r2": 1.06}
    rng = np.random.default_rng(7)
    lp1 = np.log(rng.dirichlet(np.ones(36), size=36)); lp2 = np.log(rng.dirichlet(np.ones(36), size=(36, 36)))
    t = np.array([300], dtype=np.int64)
    f0 = fnp.grammar_row_features(fnp.bar_symbols(fnp.bar_raw_descriptors(O, H, L, C, A), thr, 1.0), t, lp1, lp2)
    O[301:] *= 7.77; H[301:] *= 9.99; L[301:] *= 0.11; C[301:] *= 3.33; A[301:] *= 5.0
    f1 = fnp.grammar_row_features(fnp.bar_symbols(fnp.bar_raw_descriptors(O, H, L, C, A), thr, 1.0), t, lp1, lp2)
    sp0 = fnp.ev11_shape_pace_np(sub["close"].to_numpy(), t, np.array([1]), np.array([1.0]))
    sp1 = fnp.ev11_shape_pace_np(C, t, np.array([1]), np.array([1.0]))
    e = float(max(np.max(np.abs(f0 - f1)), np.max(np.abs(sp0 - sp1))))
    return {"max_abs_err": e, "verdict": "PASS" if e == 0.0 else "FAIL"}


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="run_p0_pkg03", is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(), allowed_metadata_rels=(BLIND_REL,),
        allowed_static_readonly_rels=(), allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"),
        allow_subprocess_spawn=True, mode="production",
    )
    import numpy as np
    import pandas as pd
    import pkg03_models as pm
    import pkg03_p1_engine as pe
    from u20_core import weighted_icc_oneway_pure
    from u20_models_np import _sigmoid, fit_l2_logistic_irls

    pman = json.loads((SANDBOX_DIR / "evidence/panel_manifest.json").read_text(encoding="utf-8"))
    wr = pman["worker_result"]
    if _sha(REPO_ROOT / BLIND_REL) != pc.U20_BLINDED_TRAIN_Y_SHA256:
        raise RuntimeError("blinded train-Y SHA mismatch")
    if _sha(SANDBOX_DIR / "d_only_local/pkg03_rows.parquet") != wr["rows_parquet"]["sha256"]:
        raise RuntimeError("rows parquet SHA mismatch")
    df = pd.read_parquet(REPO_ROOT / BLIND_REL)
    rows = pd.read_parquet(SANDBOX_DIR / "d_only_local/pkg03_rows.parquet")
    panel = pd.read_parquet(SANDBOX_DIR / "d_only_local/pkg03_bar_panel.parquet")
    data = pm.load_model_data(df, rows)
    outer = data["close_ts"] >= pc.P_TRAIN_END_SHANGHAI_EXCLUSIVE
    blind_ok = bool(np.all(data["y_clean_adv"][outer] == -999) and np.all(data["y_fp_4state"][outer] == -999))
    if not blind_ok:
        raise RuntimeError("BLINDNESS VIOLATION")

    out: Dict[str, Any] = {"schema_version": "PKG03_P0_BLIND_PRECHECK_V1", "outer_y_physically_blinded_verified": blind_ok}
    out["panel_checks"] = {k: wr[k] for k in ("status", "u20_reconciliation_exact", "u20_reconciliation", "max_parity_abs_err",
                                               "mirror_symmetry_max_abs_err", "prefix_truncation_tamper_max_abs_err",
                                               "max_close_ts_shanghai", "max_close_ts_lt_cutoff", "subbar_stats",
                                               "seg32_missing_rows", "seg128_missing_rows", "micro_missing_rows")}
    out["t01_synthetic"] = t01_test()
    out["grammar_symbol_parity_and_mirror"] = grammar_symbol_checks(panel, np)
    out["grammar_and_pace_prefix_tamper"] = grammar_prefix_tamper(panel, data, np)
    # candidate-block hygiene: zero clock / symbol columns
    cand_cols = []
    for arm in ("B0", "B1", "B1_shuffled", "B1_last_seg_only", "EV11_challenger"):
        _, blocks = pm.ARMS[arm]
        for b in blocks:
            if b not in pm.B_BLOCKS:
                cand_cols.extend(pm.BLOCKS[b])
    bad = [c for c in cand_cols if c.startswith("sym_") or c.startswith("sess_") or "hour" in c or "clock" in c]
    out["candidate_feature_hygiene"] = {"candidate_delta_columns": sorted(set(cand_cols)), "clock_symbol_onehots_in_candidate_blocks": len(bad),
                                        "verdict": "PASS" if not bad else "FAIL"}

    # SUBBRANCH_05 train class counts (<= 2019, complete, non-straddling)
    trm = (~outer) & data["h32_complete_window"] & (~data["block_32_straddles_fold"]) & (data["y_fp_4state"] >= 0)
    out["subbranch_05_train_2016_2019_class_counts"] = {str(c): int(np.sum(data["y_fp_4state"][trm] == c)) for c in range(4)}

    # B0-residual ICC (<= 2019) for v3B latent variance shares
    w_all, scorable, _, _ = pm.wave_weights(data)
    des = pm.ArmDesign("B0")
    sl = {k: v[trm] for k, v in data.items() if isinstance(v, np.ndarray) and v.shape[:1] == trm.shape}
    X = des.fit_transform(sl, w_all[trm])
    b0, beta = fit_l2_logistic_irls(X, data["y_clean_adv"][trm], w_all[trm], 0.1)
    resid = data["y_clean_adv"][trm] - _sigmoid(b0 + X @ beta)
    # CHANGELOG C-04: directional single-side (s=+1) residual ICC exactly as U20 ADV-01C-RT-04 (used with sign s in v3B so
    # same-side rows correlate positively and opposite-side rows negatively). The pooled bidirectional residual cancels by
    # construction and is reported only as a diagnostic.
    s1 = data["side"][trm] == 1
    icc_b = weighted_icc_oneway_pure(resid[s1].tolist(), data["d10_block_32_uid"][trm][s1].tolist())
    icc_s = weighted_icc_oneway_pure(resid[s1].tolist(), data["sync_30d_block_id"][trm][s1].tolist())
    icc_pool_b = weighted_icc_oneway_pure(resid.tolist(), data["d10_block_32_uid"][trm].tolist())
    out["real_train_le2019_b0_residual_icc"] = {"block_32": icc_b, "sync_30d": icc_s,
                                                "note": "directional s=+1 B0 residual (v3B calibration)",
                                                "diagnostic_pooled_bidirectional_block_32": icc_pool_b}

    # EV12 deterministic hash subsample rate (fixed before any clustering; never outcome-based)
    n_max = int(np.sum(data["year"] <= 2022))
    rate = min(1.0, 3000.0 / float(n_max))
    out["ev12_subsample"] = {"rule": "keep row iff sha256('pkg03-ev12|'+row_uid) first 8 hex / 2^32 < rate",
                             "largest_train_fold_rows_2016_2022": n_max, "rate": rate, "target_points_largest_fold": 3000}

    # Gamma calibrations + 5-round smoke + 1% timing (x 1.25)
    ctx = pe.prepare_ev10_real_context(data, icc_b["icc_clipped_nonneg"], icc_s["icc_clipped_nonneg"])
    out["v3A_exchangeable_precheck"] = {"valid_weight_ratio": ctx["valid_weight_ratio"], "singleton_blocks": ctx["singleton_blocks"],
                                        "valid_weight_ge_80pct": ctx["valid_weight_ratio"] >= 0.80, "n_rows": ctx["n"],
                                        "n_features_base_B0": ctx["n_features_base"], "n_features_cand_B1": ctx["n_features_cand"]}
    spawn = mp.get_context("spawn")
    cals: Dict[str, Any] = {}
    smoke: Dict[str, Any] = {}
    timing: Dict[str, Any] = {}
    with ProcessPoolExecutor(max_workers=4, mp_context=spawn, initializer=pe.worker_init_real, initargs=(ctx,)) as ex:
        tc = time.perf_counter()
        cals["EV10_delta_0p015"] = pe.calibrate_gamma("EV10", pc.G1_DELTA, pc.SEED_ROOT + pe.DESIGN_SEED_OFFSETS["EV10_delta"], ex, 0.02, 1.0)
        cals["EV10_2delta_0p030"] = pe.calibrate_gamma("EV10", pc.G1_2DELTA, pc.SEED_ROOT + pe.DESIGN_SEED_OFFSETS["EV10_2delta"], ex, 0.02, 1.5)
        cals["EV11_delta_0p020"] = pe.calibrate_gamma("EV11", pc.G2_DELTA_AUC, pc.SEED_ROOT + pe.DESIGN_SEED_OFFSETS["EV11_delta"], ex, 0.0, EV11_HI_D)
        cals["EV11_2delta_0p040"] = pe.calibrate_gamma("EV11", 2 * pc.G2_DELTA_AUC, pc.SEED_ROOT + pe.DESIGN_SEED_OFFSETS["EV11_2delta"], ex, 0.0, EV11_HI_2D)
        cals["calibration_wall_seconds"] = round(time.perf_counter() - tc, 3)
        gam = {"EV10_G1_P1_delta": cals["EV10_delta_0p015"]["calibrated_gamma"], "EV10_G1_P1_2delta": cals["EV10_2delta_0p030"]["calibrated_gamma"],
               "EV11_G2_P1_delta": cals["EV11_delta_0p020"]["calibrated_gamma"], "EV11_G2_P1_2delta": cals["EV11_2delta_0p040"]["calibrated_gamma"]}
        for env in pe.ENV_SEED_OFFSETS:
            te = time.perf_counter()
            # smoke + timing share an INDEPENDENT seed namespace (seed_root + 9e6) so no formal round is consumed
            r = pe.run_env(env, 20, gam.get(env, 0.0), ex, seed_root=pc.SEED_ROOT + 9000000)
            el = time.perf_counter() - te
            smoke[env] = {"rounds": 20, "nominal_reject_count": r["nominal_reject_count"], "full_promotion_count": r["full_promotion_count"]}
            timing[env] = {"wall_20_rounds_s": round(el, 3), "extrapolated_2000_rounds_min_x1p25": round(el * 100 * 1.25 / 60.0, 2)}
    ev10_min = sum(v["extrapolated_2000_rounds_min_x1p25"] for k, v in timing.items() if k.startswith("EV10"))
    ev11_min = sum(v["extrapolated_2000_rounds_min_x1p25"] for k, v in timing.items() if k.startswith("EV11"))
    out["p1_signal_gamma_calibrations"] = cals
    out["wiring_smoke_and_1pct_timing"] = {"smoke": smoke, "timing": timing, "ev10_p1_extrapolated_min_x1p25": round(ev10_min, 2),
                                            "ev11_p1_extrapolated_min_x1p25": round(ev11_min, 2)}
    checks = [out["panel_checks"]["status"] == "PANEL_BUILT_OK", out["panel_checks"]["u20_reconciliation_exact"],
              out["panel_checks"]["max_parity_abs_err"] == 0.0, out["panel_checks"]["mirror_symmetry_max_abs_err"] <= 1e-12,
              out["panel_checks"]["prefix_truncation_tamper_max_abs_err"] == 0.0, out["panel_checks"]["max_close_ts_lt_cutoff"],
              out["t01_synthetic"]["verdict"] in ("PASS", "PASS_WITH_DISCLOSURE"), out["grammar_symbol_parity_and_mirror"]["verdict"] == "PASS",
              out["grammar_and_pace_prefix_tamper"]["verdict"] == "PASS", out["candidate_feature_hygiene"]["verdict"] == "PASS",
              out["v3A_exchangeable_precheck"]["valid_weight_ge_80pct"]]
    out["p0_check_vector"] = checks
    out["p0_verdict"] = "P0_BLIND_PRECHECK_PASS" if all(checks) else "P0_BLIND_PRECHECK_FAIL"
    ru1 = resource.getrusage(resource.RUSAGE_SELF); ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    out["wall_seconds"] = round(time.perf_counter() - t0, 3)
    out["cpu_seconds_incl_children"] = round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + ruc.ru_utime + ruc.ru_stime, 3)
    out["peak_rss_bytes"] = _rss()
    out["completed_at_utc"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    AUDIT_CONTROLLER.dump_trace_jsonl(SANDBOX_DIR / "evidence/file_access_trace.jsonl", append=True)
    out["audit_summary"] = AUDIT_CONTROLLER.summary()
    (SANDBOX_DIR / "evidence/p0_blind_precheck.json").write_text(json.dumps(out, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"seq": 2, "stage": "P0_BLIND_PRECHECK", "status": out["p0_verdict"], "timestamp_utc": out["completed_at_utc"],
                            "wall_seconds": out["wall_seconds"], "cpu_seconds": out["cpu_seconds_incl_children"],
                            "peak_rss_bytes": out["peak_rss_bytes"]}, sort_keys=True) + "\n")
    print(json.dumps({"p0_verdict": out["p0_verdict"], "checks": checks, "t01": out["t01_synthetic"]["verdict"],
                      "gammas": {k: v.get("calibrated_gamma") for k, v in cals.items() if isinstance(v, dict)},
                      "ev10_p1_min": ev10_min, "ev11_p1_min": ev11_min, "smoke": smoke, "icc_b32": icc_b["icc_clipped_nonneg"],
                      "icc_s30": icc_s["icc_clipped_nonneg"], "wall": out["wall_seconds"]}, indent=1, default=float))


if __name__ == "__main__":
    main()
