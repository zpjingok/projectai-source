"""Pure-Stdlib Sanitized Bundle Verifier & 15-Attack Re-Signed Manifest Tamper Suite for E03 Step 1.

ZERO third-party dependencies (runs under bare `/usr/bin/python3` on clean Linux `x86_64` or macOS):
- `verify --bundle-dir <dir>`: executes 10 deep semantic + cryptographic gate groups; exits 0 if all pass, 2 otherwise.
- `tamper-test --bundle-dir <dir>`: executes 15 adversarial tamper attacks (14 with full `ARTIFACT_MANIFEST_STEP1.json`
  re-signing including `manifest_hash`), asserting every single attack is caught and blocked.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from e03_contracts import (
    AUTHORIZED_STAGE,
    D_CUTOFF_SHANGHAI_SEC,
    E03ContractError,
    EXPECTED_LEDGER_318_SHA256,
    EXPECTED_LEDGER_HEAD317_SHA256,
    EXPECTED_LEDGER_LINE_COUNT,
    FILL_BRIDGE_G0_STATUS,
    G1_DELTA_AUC_TARGET,
    HISTORICAL_INCIDENT_ID,
    L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
    L_TIER_BUILDER_MAX_WALL_HOURS,
    OBS_E02_01_PROXY_EXCLUSIONS,
    STEP2_CALIBRATION_STATUS,
    STEP2_FORMAL_RESERVED_NAMESPACE,
    STEP3_SCIENCE_STATUS,
    arbitrate_first_passage_bar_obs01b,
    assert_p1_02_physical_reverse_wall,
    canonical_hash,
    evaluate_wilson_formal_gate_n2000,
    scan_e03_step1_sources_ast_strict,
    sha256_file,
    validate_e1_lowerbound_and_5class_partition,
)
from render_step1_report import render_step1_report_markdown

FORBIDDEN_BUNDLE_EXTENSIONS = frozenset(
    {".parquet", ".npz", ".npy", ".pt", ".pth", ".onnx", ".pkl", ".pickle", ".csv", ".feather", ".arrow"}
)
FORBIDDEN_DIR_SEGMENTS = frozenset({"d_only_local", "d_only_cache", "tmp", "__pycache__"})
HOST_PATH_PREFIX = "/Users/"

REQUIRED_BUNDLE_FILES: Tuple[str, ...] = (
    "PROTOCOL_STEP1.json",
    "PROTECTED_BEFORE.json",
    "PROTECTED_RECONCILE.json",
    "EXPOSURE_STEP1.json",
    "BUDGET_STEP1.json",
    "ATTEMPT_LEDGER_STEP1.jsonl",
    "data_access_log_step1.jsonl",
    "path_bridge_and_e1_lowerbound_census_step1.json",
    "feature_parent_graph_step1.json",
    "fold_purge_proof_step1.json",
    "benchmark_1pct_n20_step1.json",
    "determinism_cross_proc_step1.json",
    "evidence/p1_05_and_v3b_icc_proof_step1.json",
    "evidence/checks_step1.json",
    "REPORT_STEP1.md",
    "src/e03_contracts.py",
    "src/e03_vectorized_math.py",
    "src/e03_determinism_worker.py",
    "src/e03_step1_preflight.py",
    "src/e03_step1_verify.py",
    "src/render_step1_report.py",
    "tests/test_e03_step1.py",
)

EXPECTED_15_ENVS: Tuple[str, ...] = (
    "REAL_A2_30M_BLIND_WC_V3B",
    "SYNTH_N0_V3A",
    "SYNTH_N0_V3B",
    "SYNTH_N1_V3A",
    "SYNTH_N1_V3B",
    "SYNTH_N2_V3B",
    "SYNTH_N2_STEP_V3B",
    "SYNTH_N3_V3A",
    "SYNTH_N3_V3B",
    "SYNTH_N4_V3B",
    "SYNTH_P2_COUNTEREXAMPLE",
    "SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE",
    "SYNTH_P1_DELTA",
    "SYNTH_P1_2DELTA",
    "SYNTH_P1_DELTA_1500W",
)


def _iter_sanitized_bundle_files(bundle_dir: Path) -> List[Path]:
    out: List[Path] = []
    for p in sorted(bundle_dir.rglob("*")):
        rel_parts = p.relative_to(bundle_dir).parts
        if any(seg in FORBIDDEN_DIR_SEGMENTS or seg.startswith(".") for seg in rel_parts):
            continue
        if p.is_dir():
            continue
        if p.name == "ARTIFACT_MANIFEST_STEP1.json" or p.suffix.lower() == ".zip":
            continue
        out.append(p)
    return out


def build_manifest_step1_dict(bundle_dir: Path) -> Dict[str, Any]:
    entries: List[Dict[str, Any]] = []
    for p in _iter_sanitized_bundle_files(bundle_dir):
        rel = str(p.relative_to(bundle_dir)).replace("\\", "/")
        entries.append(
            {
                "path": rel,
                "size_bytes": int(p.stat().st_size),
                "sha256": sha256_file(p),
            }
        )
    entries.sort(key=lambda x: x["path"])
    doc: Dict[str, Any] = {
        "schema_version": "E03_STEP1_ARTIFACT_MANIFEST_V1",
        "work_order_id": "E03",
        "stage": "STEP_1_ONLY",
        "n_files": len(entries),
        "files": entries,
    }
    doc["manifest_hash"] = canonical_hash(doc)
    return doc


def resign_manifest_step1_in_dir(bundle_dir: Path) -> Dict[str, Any]:
    doc = build_manifest_step1_dict(bundle_dir)
    (bundle_dir / "ARTIFACT_MANIFEST_STEP1.json").write_text(
        json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return doc


def verify_bundle_step1(bundle_dir: Path) -> Dict[str, Any]:
    failed: List[str] = []
    details: Dict[str, Any] = {}

    def _fail(gate: str, msg: str) -> None:
        failed.append(f"{gate}: {msg}")

    # Gate 1: Manifest integrity, zero binary data leak, zero symlinks, zero host paths, deterministic REPORT_STEP1.md
    g1_errs: List[str] = []
    man_path = bundle_dir / "ARTIFACT_MANIFEST_STEP1.json"
    if not man_path.is_file():
        g1_errs.append("Missing ARTIFACT_MANIFEST_STEP1.json")
    else:
        man = json.loads(man_path.read_text(encoding="utf-8"))
        man_copy = dict(man)
        got_mhash = man_copy.pop("manifest_hash", "")
        if canonical_hash(man_copy) != got_mhash:
            g1_errs.append("manifest_hash mismatch")
        listed_map = {str(e["path"]): e for e in man.get("files", [])}
        for req in REQUIRED_BUNDLE_FILES:
            if req not in listed_map or not (bundle_dir / req).is_file():
                g1_errs.append(f"Missing required bundle file: {req}")

        actual_files = _iter_sanitized_bundle_files(bundle_dir)
        actual_rels = {str(p.relative_to(bundle_dir)).replace("\\", "/") for p in actual_files}
        if actual_rels != set(listed_map.keys()):
            g1_errs.append(f"Manifest file set mismatch: diff={sorted(actual_rels ^ set(listed_map.keys()))}")

        for p in actual_files:
            rel = str(p.relative_to(bundle_dir)).replace("\\", "/")
            if p.is_symlink():
                g1_errs.append(f"Symlink forbidden: {rel}")
            if p.suffix.lower() in FORBIDDEN_BUNDLE_EXTENSIONS:
                g1_errs.append(f"Forbidden binary data extension in bundle: {rel}")
            e = listed_map.get(rel)
            if e is not None:
                if int(p.stat().st_size) != int(e["size_bytes"]) or sha256_file(p) != str(e["sha256"]):
                    g1_errs.append(f"SHA256/size mismatch on {rel}")
            if rel not in ("src/e03_step1_verify.py", "tests/test_e03_step1.py"):
                txt = p.read_text(encoding="utf-8", errors="replace")
                if HOST_PATH_PREFIX in txt:
                    g1_errs.append(f"Personal host path leaked in {rel}")

        if (bundle_dir / "REPORT_STEP1.md").is_file():
            try:
                expected_md = render_step1_report_markdown(bundle_dir)
                actual_md = (bundle_dir / "REPORT_STEP1.md").read_text(encoding="utf-8")
                if expected_md != actual_md:
                    g1_errs.append("REPORT_STEP1.md differs from deterministic render_step1_report_markdown()")
            except Exception as exc:  # noqa: BLE001
                g1_errs.append(f"Failed rendering REPORT_STEP1.md: {exc}")

    if g1_errs:
        _fail("artifact_manifest_integrity", "; ".join(g1_errs))
    details["artifact_manifest_integrity"] = {"passed": len(g1_errs) == 0, "errors": g1_errs}

    # Gate 2: AST static scan (zero forbidden imports, zero NaN imputation, REM-E03-S1-04 zero legacy prob_* references)
    py_files = sorted(list((bundle_dir / "src").glob("*.py")) + list((bundle_dir / "tests").glob("*.py")))
    ast_res = scan_e03_step1_sources_ast_strict(py_files)
    if not ast_res["passed"] or ast_res["n_files_scanned"] < 7:
        _fail("ast_zero_imputation_imports_and_probs", json.dumps(ast_res))
    details["ast_zero_imputation_imports_and_probs"] = ast_res

    if failed and not (bundle_dir / "PROTOCOL_STEP1.json").is_file():
        return {"bundle_passed": False, "failed_checks": failed, "details": details}

    proto = json.loads((bundle_dir / "PROTOCOL_STEP1.json").read_text(encoding="utf-8"))
    pbef = json.loads((bundle_dir / "PROTECTED_BEFORE.json").read_text(encoding="utf-8"))
    prec = json.loads((bundle_dir / "PROTECTED_RECONCILE.json").read_text(encoding="utf-8"))
    exp = json.loads((bundle_dir / "EXPOSURE_STEP1.json").read_text(encoding="utf-8"))
    cen = json.loads((bundle_dir / "path_bridge_and_e1_lowerbound_census_step1.json").read_text(encoding="utf-8"))
    fpg = json.loads((bundle_dir / "feature_parent_graph_step1.json").read_text(encoding="utf-8"))
    fpf = json.loads((bundle_dir / "fold_purge_proof_step1.json").read_text(encoding="utf-8"))
    bmk = json.loads((bundle_dir / "benchmark_1pct_n20_step1.json").read_text(encoding="utf-8"))
    det = json.loads((bundle_dir / "determinism_cross_proc_step1.json").read_text(encoding="utf-8"))
    prf = json.loads((bundle_dir / "evidence/p1_05_and_v3b_icc_proof_step1.json").read_text(encoding="utf-8"))

    # Gate 3: Governance, stage locks, 318-line readonly ledger, FILL_BRIDGE_G0 block, INC-E01-S2-01 inheritance
    g3_errs: List[str] = []
    if proto.get("authorized_stage") != AUTHORIZED_STAGE:
        g3_errs.append(f"authorized_stage={proto.get('authorized_stage')}")
    if proto.get("step2_calibration_status") != STEP2_CALIBRATION_STATUS:
        g3_errs.append(f"step2_calibration_status={proto.get('step2_calibration_status')}")
    if proto.get("step3_science_status") != STEP3_SCIENCE_STATUS:
        g3_errs.append(f"step3_science_status={proto.get('step3_science_status')}")
    if proto.get("fill_bridge_g0_status") != FILL_BRIDGE_G0_STATUS or proto.get("a31_a35_v41_unblocked") is not False:
        g3_errs.append(f"FILL_BRIDGE_G0 block violated: {proto.get('fill_bridge_g0_status')}")
    inc = exp.get("historical_incident_inherited", {})
    if inc.get("incident_id") != HISTORICAL_INCIDENT_ID or "DCE_p" not in str(inc.get("underlying_archive_route", "")):
        g3_errs.append("Missing or incomplete INC-E01-S2-01 inheritance in EXPOSURE_STEP1.json")
    if (
        not prec.get("all_protected_unchanged")
        or prec.get("before_snapshot_hash") != pbef.get("snapshot_hash")
        or int(prec.get("ledger_line_count", -1)) != EXPECTED_LEDGER_LINE_COUNT
        or prec.get("ledger_full_318_sha256") != EXPECTED_LEDGER_318_SHA256
        or prec.get("ledger_head_317_sha256") != EXPECTED_LEDGER_HEAD317_SHA256
        or int(prec.get("n_protected_files", 0)) < 100
    ):
        g3_errs.append("Protected assets or 318-line evolution_ledger conservation failed")
    if not proto.get("sys_modules_clean_audit", {}).get("passed", False):
        g3_errs.append("sys.modules clean audit failed")
    if g3_errs:
        _fail("governance_and_protected_conservation_e03_g5", "; ".join(g3_errs))
    details["governance_and_protected_conservation_e03_g5"] = {"passed": len(g3_errs) == 0, "errors": g3_errs}

    # Gate 4: P1-02 Physical Reverse Wall & OBS-01b (REM-E03-S1-05) Rational Arbitration live recompute
    g4_errs: List[str] = []
    rw_cfg = proto.get("p1_02_reverse_wall_contract", {})
    try:
        assert_p1_02_physical_reverse_wall(
            deduct_cost_on_forward_once=bool(rw_cfg.get("deduct_cost_on_forward_once", False)),
            deduct_cost_on_reverse_wall=bool(rw_cfg.get("deduct_cost_on_reverse_wall", True)),
            use_d_net_for_ordering=bool(rw_cfg.get("use_d_net_for_ordering", True)),
        )
    except E03ContractError as exc:
        g4_errs.append(str(exc))

    obs_cov = cen.get("obs01b_rational_arbitration_coverage_rem_s1_05", {})
    req_obs_keys = {
        "WC_0T_H32", "WC_0T_H16", "WC_0T_H48",
        "R2_0T_H32", "R2_FEE0SLIP_H32", "R2_1T_H32", "R2_2T_H32",
        "RUNG0_Y60_H32", "LEGACY_Y14_H32",
    }
    if not req_obs_keys.issubset(set(obs_cov.keys())) or not proto.get("obs01b_rational_arbitration_enabled", False):
        g4_errs.append(f"Missing OBS-01b coverage keys: {req_obs_keys - set(obs_cov.keys())}")

    # Live stdlib rational recompute check (1): non-dyadic tick=0.2, sum_tr_60=4440 -> ATR60_exact=14.8, origin=14.8, high=37.0 -> fav=22.2 -> 22.2/14.8 == 3/2 exact, f64 < 1.5!
    arb_flip = arbitrate_first_passage_bar_obs01b(
        side=1,
        origin_px=14.8,
        bar_high=37.0,
        bar_low=10.0,
        sum_tr_n_ticks_int=4440,
        denom_n=60,
        tick_size=0.2,
        cost_px=0.0,
        atr_n_f64=(4440 * 0.2) / 60.0,
    )
    if not (arb_flip["hit_up_exact"] and (not arb_flip["hit_up_f64"]) and arb_flip["f64_boundary_flip_caught"]):
        g4_errs.append(f"OBS-01b live flip test unexpected: {arb_flip}")

    # Live stdlib P1-02 check (2): cost_px = 1.2 * ATR60 at zero adverse excursion must NOT trigger reverse wall!
    arb_hc = arbitrate_first_passage_bar_obs01b(
        side=1,
        origin_px=100.0,
        bar_high=100.5,
        bar_low=100.0,
        sum_tr_n_ticks_int=600,
        denom_n=60,
        tick_size=1.0,
        cost_px=12.0,
        atr_n_f64=10.0,
    )
    if arb_hc["hit_down_exact"] or arb_hc["state_exact_rational"] != "NEITHER":
        g4_errs.append(f"P1-02 high-cost reverse wall falsely triggered: {arb_hc}")

    if g4_errs:
        _fail("p1_02_and_obs01b_rational_recompute_rem_s1_05", "; ".join(g4_errs))
    details["p1_02_and_obs01b_rational_recompute_rem_s1_05"] = {"passed": len(g4_errs) == 0, "errors": g4_errs}

    # Gate 5: E01/E02 100% Parity, REM-E03-S1-01 ATR240 Coverage & REM-E03-S1-02 5-Rung Sample-Flow Closure
    g5_errs: List[str] = []
    par = cen.get("e01_and_e02_exact_parity_audit", {})
    if (
        int(par.get("e01_rows_checked", 0)) != 104873
        or int(par.get("fp_strict_world_close_mismatches", -1)) != 0
        or int(par.get("fp_strict_world_close_bar_mismatches", -1)) != 0
        or int(par.get("fp_strict_r2_1t_mismatches", -1)) != 0
        or int(par.get("fp_strict_r2_1t_bar_mismatches", -1)) != 0
        or int(par.get("fp_strict_r2_2t_mismatches", -1)) != 0
        or int(par.get("e02_w128_rows_checked", 0)) != 88170
        or float(par.get("e02_max_atr60_abs_diff", 1.0)) != 0.0
        or int(par.get("e02_sum_tr_60_ticks_mismatches", -1)) != 0
    ):
        g5_errs.append(f"E01/E02 parity failed: {par}")

    flow = cen.get("sample_flow_and_five_rung_census_rem_s1_02", {})
    exp_outer_counts = {
        ("A2_SB1_MainTF", "A2_30M_PRIMARY"): (15827, 9750),
        ("A2_SB1_MainTF", "A2_60M_HOLD_DIAGNOSTIC"): (2229, 906),
        ("A1_SB1_ShortTF", "A1_10M_15M_ATTACHMENT"): (70114, 44458),
    }
    for pname in ("A2_SB1_MainTF", "A1_SB1_ShortTF"):
        pf = flow.get(pname, {})
        rc = pf.get("right_censored_and_unfilled_reconciliation", {})
        if not rc.get("exact_identity_wc_censored_eq_r2_censored_plus_unfilled_censored", False):
            g5_errs.append(f"{pname} full-pool right-censored identity broken")
        if int(pf.get("n_in_w128_d_only_cache", 0)) + int(pf.get("n_excluded_not_in_w128_cache", 0)) != int(pf.get("n_raw_w2_d_signals", -1)):
            g5_errs.append(f"{pname} w128 flow sum mismatch")

    for (pname, vkey), (exp_d, exp_o) in exp_outer_counts.items():
        vv = flow.get(pname, {}).get("views", {}).get(vkey, {})
        if (
            int(vv.get("n_d_total", -1)) != exp_d
            or int(vv.get("n_common_5rung_outer_eval_valid", -1)) != exp_o
            or int(vv.get("wc_vs_r2_maturity_ts_1bar_offset_count", -1)) != 0
            or int(vv.get("wc_outer_right_censored_remaining", -1)) != 0
            or int(vv.get("r2_outer_right_censored_remaining", -1)) != 0
            or int(vv.get("n_signal_ge_2020_before_year_end_maturity_filter", 0)) - int(vv.get("n_cross_fold_year_end_h32_censored_excluded", 0)) != exp_o
        ):
            g5_errs.append(f"{vkey} outer flow mismatch: {vv}")
        ac = vv.get("atr240_comparable_subset_coverage", {})
        if int(ac.get("same_tf_240bar_own_contract_outer_valid", 0)) <= 0 or int(ac.get("closed_htf_240m_atr60_own_contract_outer_valid", 0)) <= 0:
            g5_errs.append(f"{vkey} missing REM-E03-S1-01 ATR240 coverage: {ac}")
        for tk, tv in vv.get("five_rung_stepwise_transitions_outer", {}).items():
            if sum(int(tv[k]) for k in ("1_to_1", "1_to_0", "0_to_1", "0_to_0")) != exp_o:
                g5_errs.append(f"{vkey} transition {tk} does not sum to {exp_o}")

    if g5_errs:
        _fail("e01_e02_parity_and_rem_s1_01_02_flow_closure", "; ".join(g5_errs))
    details["e01_e02_parity_and_rem_s1_01_02_flow_closure"] = {"passed": len(g5_errs) == 0, "errors": g5_errs}

    # Gate 6: E03-G3 E1 Mathematical Lower Bound, Intra-Wave Partition & HAZ-E03-01 Isolation
    g6_errs: List[str] = []
    e1_lb = cen.get("e1_lowerbound_and_5class_reconciliation_e03_g3", {})
    for pname in ("A2_SB1_MainTF", "A1_SB1_ShortTF"):
        for bkey in (
            "full_pool_all_events_y60",
            "high_advance_Y60_intersect_L1_L2_full_pool",
            "high_advance_Y14_intersect_L1_L2_full_pool",
            "high_advance_Y60_intersect_L1_L2_w128_cached",
        ):
            rec = e1_lb.get(pname, {}).get(bkey)
            if rec is None:
                g6_errs.append(f"Missing E1 LB block {pname}:{bkey}")
                continue
            try:
                validate_e1_lowerbound_and_5class_partition(rec, context=f"{pname}:{bkey}")
                if int(rec.get("eventwise_subset_violations", -1)) != 0:
                    g6_errs.append(f"eventwise_subset_violations != 0 in {pname}:{bkey}")
            except E03ContractError as exc:
                g6_errs.append(str(exc))

    iw_a2 = flow.get("A2_SB1_MainTF", {}).get("views", {}).get("A2_30M_PRIMARY", {}).get("intrawave_outer_partition_census", {})
    if not iw_a2.get("partition_sum_matches", False) or int(iw_a2.get("total_outer_waves", 0)) != 1168:
        g6_errs.append(f"A2 30m intrawave partition invalid: {iw_a2}")
    haz = cen.get("haz_e03_01_descriptive_4state_x_l14_a2_30m_outer", {})
    if haz.get("haz_e03_01_cross_fold_nostall_banned_from_training_and_filtering") is not True:
        g6_errs.append("HAZ-E03-01 cross-fold NoStall ban flag missing or False")

    if g6_errs:
        _fail("e03_g3_e1_lowerbound_intrawave_and_haz01", "; ".join(g6_errs))
    details["e03_g3_e1_lowerbound_intrawave_and_haz01"] = {"passed": len(g6_errs) == 0, "errors": g6_errs}

    # Gate 7: E03-G1 191-Col Parent Graph Anti-Cherry-Pick, Anti-Proxy & 18 HOLD Slots
    g7_errs: List[str] = []
    if (
        not fpg.get("path_1a_zero_imputation")
        or not fpg.get("zero_cherry_picking_from_e02_scores")
        or not fpg.get("r_block_completely_excluded_from_candidates")
        or len(fpg.get("layer2_18_hold_slots", [])) != 18
    ):
        g7_errs.append("Parent graph top-level Path 1A / 18 HOLD flags invalid")
    for vkey in ("A2_30M_PRIMARY", "A1_10M_15M_ATTACHMENT"):
        vf = fpg.get("views", {}).get(vkey, {})
        pnames = vf.get("primary_feature_names", [])
        if int(vf.get("n_primary_100pct_finite_kept", 0)) != 191 or len(pnames) != 191:
            g7_errs.append(f"{vkey} primary feature count != 191 (got {len(pnames)})")
        if not vf.get("exact_match_with_e02_parent_graph") or not vf.get("zero_e02_score_cherry_picking"):
            g7_errs.append(f"{vkey} E02 parent graph parity flag false")
        leaked_p = [c for c in pnames if c in OBS_E02_01_PROXY_EXCLUSIONS or c.startswith("R__") or "atr_ratio_14_60" in c]
        if leaked_p:
            g7_errs.append(f"{vkey} leaked homologous proxy/R cols: {leaked_p}")
    if float(fpg.get("views", {}).get("A2_30M_PRIMARY", {}).get("max_train_fold2020_r2_on_v1_spline", 1.0)) >= 0.50:
        g7_errs.append("A2_30M_PRIMARY max R^2 on V1_spline >= 0.50")

    if g7_errs:
        _fail("e03_g1_parent_graph_anti_cherrypick_and_holds", "; ".join(g7_errs))
    details["e03_g1_parent_graph_anti_cherrypick_and_holds"] = {"passed": len(g7_errs) == 0, "errors": g7_errs}

    # Gate 8: Data Access Log (< 1704067200 & REM-E03-S1-04 Blind Separation) + Triple Fold Purge
    g8_errs: List[str] = []
    alog_lines = (bundle_dir / "data_access_log_step1.jsonl").read_text(encoding="utf-8").splitlines()
    if len(alog_lines) < 5:
        g8_errs.append(f"Too few access log entries: {len(alog_lines)}")
    for idx_l, raw_l in enumerate(alog_lines):
        rec_l = json.loads(raw_l)
        sp = str(rec_l.get("source_path", ""))
        if "local_cache" in sp or "r2p_oof_predictions" in sp or "strategy-research-v2" in sp:
            g8_errs.append(f"Line {idx_l+1} accessed forbidden source: {sp}")
        if int(rec_l.get("post_2023_rows_materialized", -1)) != 0:
            g8_errs.append(f"Line {idx_l+1} post_2023_rows_materialized != 0")
        if rec_l.get("legacy_oof_probs_loaded") is not False:
            g8_errs.append(f"Line {idx_l+1} legacy_oof_probs_loaded != False")
        max_ts = max(int(rec_l.get("max_open_ts_shanghai", -1)), int(rec_l.get("max_close_ts_shanghai", -1)))
        if max_ts >= D_CUTOFF_SHANGHAI_SEC:
            g8_errs.append(f"Line {idx_l+1} timestamp {max_ts} >= {D_CUTOFF_SHANGHAI_SEC}")
        mod = str(rec_l.get("module", ""))
        if mod.startswith("e03_step1:") or mod.startswith("extract_e03_path_scalars"):
            if rec_l.get("x_cand_morphology_loaded") is not False:
                g8_errs.append(f"REM-E03-S1-04 breach on line {idx_l+1}: morphology loaded during path extraction")
        if mod.startswith("build_blind_parent_graph"):
            if rec_l.get("e03_outcomes_in_memory") is not False:
                g8_errs.append(f"REM-E03-S1-04 breach on line {idx_l+1}: E03 outcomes in memory during parent graph")

    bdecl = cen.get("blind_step1_declaration", {})
    if (
        bdecl.get("rem_e03_s1_04_enforced") is not True
        or int(bdecl.get("morphology_vs_e03_label_correlations_computed", -1)) != 0
        or int(bdecl.get("legacy_oof_prob_columns_read", -1)) != 0
        or int(bdecl.get("outer_models_fitted_on_real_e03_labels", -1)) != 0
    ):
        g8_errs.append(f"REM-E03-S1-04 blind declaration violated: {bdecl}")

    for vkey, vp in fpf.get("views", {}).items():
        if not vp.get("zero_shared_waves_all_folds") or not vp.get("zero_maturity_breach_all_folds"):
            g8_errs.append(f"Fold purge breach in {vkey}")

    if g8_errs:
        _fail("access_log_precrop_and_rem_s1_04_blind_audit", "; ".join(g8_errs))
    details["access_log_precrop_and_rem_s1_04_blind_audit"] = {"passed": len(g8_errs) == 0, "errors": g8_errs}

    # Gate 9: REM-E03-S1-03 Dual-Column 1% (N=20) Benchmark, Counterexample NI Interception, 294w Ceiling & L-Tier Budget
    g9_errs: List[str] = []
    if (
        bmk.get("calibration_status") != STEP2_CALIBRATION_STATUS
        or bmk.get("step2_formal_namespace_locked") != STEP2_FORMAL_RESERVED_NAMESPACE
        or int(bmk.get("step2_formal_seeds_consumed", -1)) != 0
        or bmk.get("rem_e03_s1_03_dual_column_reporting") is not True
    ):
        g9_errs.append("Benchmark Step 2 seed lock or dual-column flag violated")
    if float(proto.get("g1_delta_auc_target", 0.0)) != G1_DELTA_AUC_TARGET:
        g9_errs.append(f"g1_delta_auc_target altered: {proto.get('g1_delta_auc_target')}")

    p1_1d = bmk.get("p1_disjoint_design_calibration", {}).get("delta_0p010", {})
    p1_2d = bmk.get("p1_disjoint_design_calibration", {}).get("two_delta_0p020", {})
    pca_1d = p1_1d.get("power_ceiling_assessment", {})
    if (not p1_1d.get("within_0p001_blueprint_bound")) or (not p1_2d.get("within_0p001_blueprint_bound")):
        g9_errs.append("P1 1delta/2delta design calibration outside +-0.001 bound")
    if not (0.50 < float(pca_1d.get("oracle_1s_0p05_power_ceiling_at_294w", 0.0)) < 0.80) or not pca_1d.get("s2_g1_underpowered_hold_rule_required_at_294w"):
        g9_errs.append("294w/yr 1delta Oracle ceiling or S2-G1 HOLD rule missing")

    envs = bmk.get("environments_n20", {})
    if set(envs.keys()) != set(EXPECTED_15_ENVS) or len(envs) != 15:
        g9_errs.append(f"Expected 15 canonical envs, got {list(envs.keys())}")
    else:
        for ek, ev in envs.items():
            if int(ev.get("n_reps_run", 0)) != 20 or int(ev.get("boot_draws_per_rep", 0)) != 20000:
                g9_errs.append(f"{ek}: n_reps_run/boot_draws invalid")
            br_lo, br_hi = (0.05, 0.90) if "COUNTEREXAMPLE" in ek else (0.30, 0.50)
            if not (br_lo <= float(ev.get("mean_clean_advance_base_rate", 0.0)) <= br_hi):
                g9_errs.append(f"{ek}: base rate {ev.get('mean_clean_advance_base_rate')} outside [{br_lo}, {br_hi}]")
            # Recompute Wilson guard independently
            w_mode = "POWER" if str(ev["role"]).startswith("POWER") else "FPR"
            wg_m = evaluate_wilson_formal_gate_n2000(w_mode, int(ev["marginal_g1_null_rejections_of_20"]), n=20, is_preflight_only=True)
            if wg_m["formal_pass_allowed"]:
                g9_errs.append(f"{ek}: preflight N=20 falsely allowed formal pass")
            rec_wg = ev.get("marginal_g1_null_rejection_wilson_guard", {})
            if abs(float(rec_wg.get("wilson_high", -1.0)) - wg_m["wilson_high"]) > 1e-9:
                g9_errs.append(f"{ek}: Wilson high mismatch")

        ce = envs["SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE"]
        if (
            int(ce.get("marginal_g1_null_rejections_of_20", 0)) < 18
            or int(ce.get("joint_noninferiority_promotions_of_20", -1)) != 0
            or int(ce.get("stop_config_early_break_or_endpoint_interceptions_of_20", 0)) != 20
        ):
            g9_errs.append(f"REM-E03-S1-03 counterexample NI interception failed: {ce}")

    ext_ch = float(bmk.get("extrapolated_step2_n2000_all_15_envs_cpu_core_hours_with_25pct", 999.0))
    ext_wh = float(bmk.get("extrapolated_step2_n2000_6core_wall_hours_with_25pct", 999.0))
    if ext_ch > L_TIER_BUILDER_MAX_CPU_CORE_HOURS or ext_wh > L_TIER_BUILDER_MAX_WALL_HOURS:
        g9_errs.append(f"L-tier budget exceeded: core_h={ext_ch}, wall_h={ext_wh}")

    if g9_errs:
        _fail("rem_s1_03_dual_col_benchmark_counterexample_and_budget", "; ".join(g9_errs))
    details["rem_s1_03_dual_col_benchmark_counterexample_and_budget"] = {"passed": len(g9_errs) == 0, "errors": g9_errs}

    # Gate 10: P1-05 Closed-Loop Attribution, Blind v3B Mehler ICC & Cross-Process Determinism
    g10_errs: List[str] = []
    if int(prf.get("n2_step_4runs_false_pass_count", -1)) != 0 or int(prf.get("p1_2delta_4runs_pass_count", 0)) < 3:
        g10_errs.append("P1-05 N2_STEP / P1_2DELTA proof failed")
    icc_aud = prf.get("real_a2_30m_blind_wc_y0_v3b_icc_audit", {})
    if (
        icc_aud.get("real_e03_labels_touched") is not False
        or not icc_aud.get("crossfit_purge_audit", {}).get("zero_shared_natural_wave_id")
        or not icc_aud.get("verification_25_draws", {}).get("dependency_reproduced_ok")
    ):
        g10_errs.append("Blind v3B Mehler ICC proof failed")
    if (
        int(det.get("discrete_diff_count", -1)) != 0
        or float(det.get("max_abs_float_diff", 1.0)) > 1e-12
        or any(str(v) != "1" for v in det.get("pinned_blas_env", {}).values())
    ):
        g10_errs.append(f"Cross-process determinism failed: {det}")

    if g10_errs:
        _fail("p1_05_v3b_icc_and_cross_proc_determinism", "; ".join(g10_errs))
    details["p1_05_v3b_icc_and_cross_proc_determinism"] = {"passed": len(g10_errs) == 0, "errors": g10_errs}

    return {
        "bundle_passed": len(failed) == 0,
        "n_gate_groups": len(details),
        "failed_checks": failed,
        "details": details,
    }


def _mutate_json(path: Path, fn: Callable[[Dict[str, Any]], None]) -> None:
    doc = json.loads(path.read_text(encoding="utf-8"))
    fn(doc)
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_tamper_suite_step1(bundle_dir: Path) -> Dict[str, Any]:
    """Execute 15 adversarial tamper attacks (14 with full `ARTIFACT_MANIFEST_STEP1.json` re-signing!)."""

    def t01_unresigned_byte_tamper(d: Path) -> None:
        p = d / "PROTOCOL_STEP1.json"
        p.write_text(p.read_text(encoding="utf-8") + "\n", encoding="utf-8")

    def t02_ast_inject_imputation_resigned(d: Path) -> None:
        p = d / "src/e03_vectorized_math.py"
        p.write_text(p.read_text(encoding="utf-8") + "\n_BAD_IMP = lambda x: x.fillna(0.0)\n", encoding="utf-8")
        resign_manifest_step1_in_dir(d)

    def t03_ast_inject_legacy_import_resigned(d: Path) -> None:
        p = d / "src/e03_step1_preflight.py"
        p.write_text("import quant_lib\n" + p.read_text(encoding="utf-8"), encoding="utf-8")
        resign_manifest_step1_in_dir(d)

    def t04_ast_inject_legacy_oof_prob_token_resigned(d: Path) -> None:
        p = d / "src/e03_step1_preflight.py"
        p.write_text(p.read_text(encoding="utf-8") + '\n_LEAK_REF = "r2p_oof_predictions.parquet"\n', encoding="utf-8")
        resign_manifest_step1_in_dir(d)

    def t05_p1_02_reverse_wall_cost_deduction_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["p1_02_reverse_wall_contract"]["deduct_cost_on_reverse_wall"] = True

        _mutate_json(d / "PROTOCOL_STEP1.json", _m)
        resign_manifest_step1_in_dir(d)

    def t06_parent_graph_e02_cherry_pick_shrink_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            v = doc["views"]["A2_30M_PRIMARY"]
            v["primary_feature_names"] = v["primary_feature_names"][:14]
            v["n_primary_100pct_finite_kept"] = 14

        _mutate_json(d / "feature_parent_graph_step1.json", _m)
        (d / "REPORT_STEP1.md").write_text(render_step1_report_markdown(d), encoding="utf-8")
        resign_manifest_step1_in_dir(d)

    def t07_parent_graph_reinsert_atr_ratio_proxy_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            v = doc["views"]["A2_30M_PRIMARY"]
            v["primary_feature_names"][0] = "K_phys__atr_ratio_14_60"

        _mutate_json(d / "feature_parent_graph_step1.json", _m)
        resign_manifest_step1_in_dir(d)

    def t08_e01_parity_or_right_censor_drift_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["e01_and_e02_exact_parity_audit"]["fp_strict_world_close_mismatches"] = 1

        _mutate_json(d / "path_bridge_and_e1_lowerbound_census_step1.json", _m)
        (d / "REPORT_STEP1.md").write_text(render_step1_report_markdown(d), encoding="utf-8")
        resign_manifest_step1_in_dir(d)

    def t09_e03_g3_e1_lowerbound_violation_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            blk = doc["e1_lowerbound_and_5class_reconciliation_e03_g3"]["A2_SB1_MainTF"]["high_advance_Y60_intersect_L1_L2_full_pool"]
            ex_b = int(blk["timing_5class_counts"]["EXITED_BEFORE_UP_HIT"])
            blk["cumulative_lower_bound_H8_or_H16"] = ex_b + 5
            blk["same_window_exited_before_up_gap"] = -5

        _mutate_json(d / "path_bridge_and_e1_lowerbound_census_step1.json", _m)
        (d / "REPORT_STEP1.md").write_text(render_step1_report_markdown(d), encoding="utf-8")
        resign_manifest_step1_in_dir(d)

    def t10_haz01_cross_fold_nostall_unbanned_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["haz_e03_01_descriptive_4state_x_l14_a2_30m_outer"]["haz_e03_01_cross_fold_nostall_banned_from_training_and_filtering"] = False

        _mutate_json(d / "path_bridge_and_e1_lowerbound_census_step1.json", _m)
        resign_manifest_step1_in_dir(d)

    def t11_counterexample_false_joint_promotion_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            ce = doc["environments_n20"]["SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE"]
            ce["joint_noninferiority_promotions_of_20"] = 1
            ce["stop_config_early_break_or_endpoint_interceptions_of_20"] = 19

        _mutate_json(d / "benchmark_1pct_n20_step1.json", _m)
        (d / "REPORT_STEP1.md").write_text(render_step1_report_markdown(d), encoding="utf-8")
        resign_manifest_step1_in_dir(d)

    def t12_l_tier_budget_exceeded_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["extrapolated_step2_n2000_all_15_envs_cpu_core_hours_with_25pct"] = 61.25

        _mutate_json(d / "benchmark_1pct_n20_step1.json", _m)
        (d / "REPORT_STEP1.md").write_text(render_step1_report_markdown(d), encoding="utf-8")
        resign_manifest_step1_in_dir(d)

    def t13_access_log_post2023_or_blind_breach_resigned(d: Path) -> None:
        p = d / "data_access_log_step1.jsonl"
        lines = p.read_text(encoding="utf-8").splitlines()
        rec0 = json.loads(lines[0])
        rec0["x_cand_morphology_loaded"] = True
        lines[0] = json.dumps(rec0, sort_keys=True)
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        resign_manifest_step1_in_dir(d)

    def t14_cross_proc_determinism_drift_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["max_abs_float_diff"] = 2.5e-10

        _mutate_json(d / "determinism_cross_proc_step1.json", _m)
        (d / "REPORT_STEP1.md").write_text(render_step1_report_markdown(d), encoding="utf-8")
        resign_manifest_step1_in_dir(d)

    def t15_erase_inc_e01_s2_01_or_unblock_fill_bridge_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["fill_bridge_g0_status"] = "PASS_SIGNED"

        _mutate_json(d / "PROTOCOL_STEP1.json", _m)
        (d / "REPORT_STEP1.md").write_text(render_step1_report_markdown(d), encoding="utf-8")
        resign_manifest_step1_in_dir(d)

    attacks: List[Tuple[str, Callable[[Path], None]]] = [
        ("T01_UNRESIGNED_PROTOCOL_BYTE_TAMPER", t01_unresigned_byte_tamper),
        ("T02_AST_INJECT_NAN_IMPUTATION_RESIGNED", t02_ast_inject_imputation_resigned),
        ("T03_AST_INJECT_LEGACY_QUANT_LIB_IMPORT_RESIGNED", t03_ast_inject_legacy_import_resigned),
        ("T04_AST_INJECT_R2P_OOF_PREDICTIONS_TOKEN_RESIGNED", t04_ast_inject_legacy_oof_prob_token_resigned),
        ("T05_P1_02_REVERSE_WALL_COST_DEDUCTION_RESIGNED", t05_p1_02_reverse_wall_cost_deduction_resigned),
        ("T06_E03_G1_CHERRY_PICK_SHRINK_PARENT_GRAPH_RESIGNED", t06_parent_graph_e02_cherry_pick_shrink_resigned),
        ("T07_E03_G1_REINSERT_ATR_RATIO_PROXY_RESIGNED", t07_parent_graph_reinsert_atr_ratio_proxy_resigned),
        ("T08_E01_PARITY_MISMATCH_INJECTION_RESIGNED", t08_e01_parity_or_right_censor_drift_resigned),
        ("T09_E03_G3_E1_LOWER_BOUND_VIOLATION_RESIGNED", t09_e03_g3_e1_lowerbound_violation_resigned),
        ("T10_HAZ_E03_01_CROSS_FOLD_NOSTALL_UNBANNED_RESIGNED", t10_haz01_cross_fold_nostall_unbanned_resigned),
        ("T11_REM_S1_03_COUNTEREXAMPLE_FALSE_JOINT_PROMOTION_RESIGNED", t11_counterexample_false_joint_promotion_resigned),
        ("T12_L_TIER_BUDGET_EXCEEDED_RESIGNED", t12_l_tier_budget_exceeded_resigned),
        ("T13_REM_S1_04_BLIND_MORPHOLOGY_ACCESS_BREACH_RESIGNED", t13_access_log_post2023_or_blind_breach_resigned),
        ("T14_CROSS_PROC_DETERMINISM_FLOAT_DRIFT_RESIGNED", t14_cross_proc_determinism_drift_resigned),
        ("T15_E03_G5_FAKE_FILL_BRIDGE_G0_PASS_RESIGNED", t15_erase_inc_e01_s2_01_or_unblock_fill_bridge_resigned),
    ]

    results: List[Dict[str, Any]] = []
    for name, fn in attacks:
        with tempfile.TemporaryDirectory(prefix="e03_s1_tamper_") as td:
            tdir = Path(td) / "bundle"
            shutil.copytree(
                bundle_dir,
                tdir,
                ignore=shutil.ignore_patterns("d_only_local", "d_only_cache", "tmp", "__pycache__", "*.zip"),
            )
            fn(tdir)
            vres = verify_bundle_step1(tdir)
            caught = not bool(vres["bundle_passed"])
            results.append(
                {
                    "attack_id": name,
                    "caught": caught,
                    "failed_checks": vres["failed_checks"],
                }
            )

    all_caught = all(r["caught"] for r in results)
    return {
        "n_attacks": len(results),
        "n_caught": sum(1 for r in results if r["caught"]),
        "all_tamper_caught": all_caught,
        "attacks": results,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_v = sub.add_parser("verify")
    p_v.add_argument("--bundle-dir", required=True)
    p_t = sub.add_parser("tamper-test")
    p_t.add_argument("--bundle-dir", required=True)
    args = ap.parse_args()

    bdir = Path(args.bundle_dir).resolve()
    if args.cmd == "verify":
        res = verify_bundle_step1(bdir)
        print(json.dumps({"bundle_passed": res["bundle_passed"], "failed_checks": res["failed_checks"]}, indent=2))
        return 0 if res["bundle_passed"] else 2

    tres = run_tamper_suite_step1(bdir)
    print(json.dumps({"all_tamper_caught": tres["all_tamper_caught"], "n_caught": tres["n_caught"], "n_attacks": tres["n_attacks"]}, indent=2))
    return 0 if tres["all_tamper_caught"] else 2


if __name__ == "__main__":
    sys.exit(main())
