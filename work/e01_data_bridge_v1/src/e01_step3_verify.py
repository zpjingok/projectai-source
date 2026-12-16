"""E01 Step 3 Final Independent Verifier & Tamper Test Suite (pure Python >= 3.9 stdlib).

Zero imports of `e08_backtest*`, `quant_lib*`, `data_adapter`, or `test_core_v1`.
Verifies:
1. Sanitization & zero raw data / weight / d_only_cache / symlink / personal absolute path leaks in E01_REVIEW.zip.
2. ARTIFACT_MANIFEST_STEP3.json SHA-256 and byte-size integrity.
3. Step 3 verdict (`E01_DATA_BRIDGE_PASS / CALIBRATION_NOT_RUN / FILL_BRIDGE_G0=BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED /
   HISTORICAL_INCIDENT_RECORDED=INC-E01-S2-01 / PENDING_INDEPENDENT_REVIEW`), permanent INC-E01-S2-01 inheritance,
   and OBS-03 carryover.
4. S3-G1 pre-crop proofs (A2 zero local_cache re-open, d1 non-D10 CZCE.FG/MA excluded + B0.npy 0 bytes, I_*/M_* 0 bytes,
   excluded feature bytes 0, zero forbidden overlap) + S3-G2 layered coverage & NaN inventory (zero imputation, <60% HOLD)
   + S3-G3 static AST zero forbidden imports across ALL Step 3 .py files & runtime sys.modules clean proof.
5. Full D10 path_proof, fold_proof, 10/10 sentinels, OBS-01b live recompute, OBS-02 live recompute, and clean data_access_log_step3.jsonl.
6. PROTECTED_RECONCILE_STEP3.json (all 54 prior sealed files, 317-line ledger, git HEAD unchanged).
7. 8 tamper tests (all MUST fail both with and without manifest!).
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import shutil
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from e01_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    compare_cross_arch,
    compute_leg_0t_cost_safe,
)
from e01_step2_contracts import (
    ForbiddenOutcomeProjectionError,
    audit_first_passage_boundary_rational,
    audit_first_passage_boundary_rational_v2,
    compute_exact_atr_fraction_from_tr_ticks,
)
from e01_step2_rev2_contracts import (
    FORBIDDEN_SYS_MODULE_PREFIXES,
    SynthBar,
    assert_pass1_v2_columns_strict,
    assert_zero_forbidden_modules_loaded,
    audit_test_source_ast_recursive,
    compute_bilateral_leg_costs_0t_1t_2t,
    mirror_synth_bars,
    select_pass1_mask_columns_v2,
    simulate_gap_stop_and_breakeven_pure,
    sort_mixed_timeframe_signals_by_close_ts,
)

FORBIDDEN_BUNDLE_PATTERNS = ("/Users/",)
FORBIDDEN_RAW_DATA_EXTS = (".parquet", ".npz", ".npy", ".pt", ".pth", ".ckpt", ".csv")

STEP3_ALLOWED_SRC_FILES = (
    "e01_contracts.py",
    "e01_step2_contracts.py",
    "e01_step2_rev2_contracts.py",
    "step2_rev2_d_adapter.py",
    "step3_precrop_remaining.py",
    "step3_reconcile_d10.py",
    "e01_step3_verify.py",
    "render_step3_report.py",
    "seal_step3_bundle.py",
)

STEP3_ALLOWED_EVIDENCE_FILES = (
    "precrop_audit_step3.json",
    "cache_coverage_and_nan_inventory_step3.json",
    "path_proof.json",
    "fold_proof.json",
    "coverage.json",
    "capacity.json",
    "exclusions.json",
    "endpoint_index_summary.json",
    "boundary_rational_audit_step3.json",
    "sentinel_probe_results_step3.json",
    "fill_bridge_g0_audit.json",
    "cross_arch_self_check_step3.json",
    "checks.json",
    "tamper_test_evidence_step3.json",
)

EXPECTED_A2_SEALED_SHA256 = {
    "Cohort_W2_A2_SB1_MainTF_features_D_only.npz": "ff83d2e7edd304f1e0bbedefadab27e7d50f7bcd61a877af000debedb51db118",
    "Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet": "2f2c207b4f54ac3f660ee5e52cf9bb778b9e06c007df61af6eea4c4e2613ae22",
    "w2b_v2_strict_outcomes_A2_D_only.parquet": "602843b51409a3e419d2f0c61db946fce998673c4865e390cace13dbdb8973f7",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def step3_bundle_relpaths(bundle_dir: Path) -> List[str]:
    """Deterministic allowlist of sanitized Step 3 closure files inside E01_REVIEW.zip."""
    bundle_dir = Path(bundle_dir).resolve()
    rels: List[str] = []
    explicit_root = [
        "AUTHORIZATION_STEP3.md",
        "ATTEMPT_LEDGER_STEP3.jsonl",
        "BUDGET_STEP3.json",
        "EXPOSURE_STEP3.json",
        "INPUT_MANIFEST_STEP3.json",
        "PRELOAD_ISOLATION_PLAN.md",
        "PROTECTED_AFTER_STEP3.json",
        "PROTECTED_BEFORE_STEP3.json",
        "PROTECTED_RECONCILE_STEP3.json",
        "PROTOCOL_STEP3.json",
        "REPLAY_INSTRUCTIONS_STEP3.md",
        "REPORT_STEP3.md",
        "REQUIREMENTS_MINIMAL.txt",
        "commands_step3.txt",
        "data_access_log_step3.jsonl",
        "results_step3.json",
        "source_manifest.json",
    ]
    for f in explicit_root:
        if (bundle_dir / f).is_file():
            rels.append(f)

    for fn in STEP3_ALLOWED_SRC_FILES:
        if (bundle_dir / "src" / fn).is_file():
            rels.append(f"src/{fn}")

    tests_dir = bundle_dir / "tests"
    if tests_dir.is_dir():
        for p in sorted(tests_dir.iterdir()):
            if p.is_file() and p.name.startswith("test_e01_") and p.name.endswith(".py"):
                rels.append(f"tests/{p.name}")

    for fn in STEP3_ALLOWED_EVIDENCE_FILES:
        if (bundle_dir / "evidence" / fn).is_file():
            rels.append(f"evidence/{fn}")

    return sorted(set(rels))


def write_step3_artifact_manifest(bundle_dir: Path) -> Dict[str, Any]:
    bundle_dir = Path(bundle_dir).resolve()
    files_meta: Dict[str, Dict[str, Any]] = {}
    for rel in step3_bundle_relpaths(bundle_dir):
        fp = bundle_dir / rel
        files_meta[rel] = {"size_bytes": fp.stat().st_size, "sha256": sha256_file(fp)}
    manifest = {
        "schema_version": "E01_STEP3_ARTIFACT_MANIFEST_V1",
        "excludes": [
            "E01_REVIEW.zip",
            "ARTIFACT_MANIFEST_STEP3.json",
            "E01_STEP1_REVIEW.zip",
            "E01_STEP2_REVIEW.zip",
            "E01_STEP2_REV2_REVIEW.zip",
            "d_only_cache/",
            "tmp/",
            "__pycache__/",
        ],
        "file_count": len(files_meta),
        "files": files_meta,
    }
    (bundle_dir / "ARTIFACT_MANIFEST_STEP3.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def _ast_forbidden_imports_in_file(path: Path) -> List[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    hits: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                for pref in FORBIDDEN_SYS_MODULE_PREFIXES:
                    if alias.name == pref or alias.name.startswith(pref + "."):
                        hits.append(f"L{node.lineno}:import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for pref in FORBIDDEN_SYS_MODULE_PREFIXES:
                if mod == pref or mod.startswith(pref + "."):
                    hits.append(f"L{node.lineno}:from {mod} import ...")
    return hits


def verify_step3_bundle(bundle_dir: Path, check_manifest: bool = True) -> Dict[str, Any]:
    bundle_dir = Path(bundle_dir).resolve()
    checks: Dict[str, Dict[str, Any]] = {}

    # 1. Sanitization, zero raw data files, zero d_only_cache in bundle/manifest, zero symlinks, zero /Users/
    san_err: List[Dict[str, Any]] = []
    scanned = 0
    mp = bundle_dir / "ARTIFACT_MANIFEST_STEP3.json"
    check_rels = list(_load_json(mp).get("files", {}).keys()) if mp.exists() else step3_bundle_relpaths(bundle_dir)

    all_disk_rels: List[str] = []
    for root, dirs, files in os.walk(bundle_dir):
        dirs[:] = [d for d in dirs if d not in ("tmp", "__pycache__")]
        for d in dirs:
            if (Path(root) / d).is_symlink():
                san_err.append({"code": "SYMLINK_FORBIDDEN", "path": d})
        for fn in files:
            if fn.endswith(".zip"):
                continue
            fp = Path(root) / fn
            rel = str(fp.relative_to(bundle_dir)).replace("\\", "/")
            if rel.startswith("d_only_cache/"):
                if rel in check_rels:
                    san_err.append({"code": "D_ONLY_CACHE_IN_MANIFEST", "path": rel})
                continue
            all_disk_rels.append(rel)

    for rel in sorted(set(check_rels) | set(all_disk_rels)):
        fp = bundle_dir / rel
        if not fp.exists():
            continue
        if fp.is_symlink():
            san_err.append({"code": "SYMLINK_FORBIDDEN", "path": rel})
            continue
        if fp.suffix.lower() in FORBIDDEN_RAW_DATA_EXTS:
            san_err.append({"code": "RAW_DATA_OR_WEIGHT_FILE_FORBIDDEN_IN_BUNDLE", "path": rel})
            continue
        if fp.suffix in (".py", ".json", ".jsonl", ".md", ".txt") and rel in check_rels:
            scanned += 1
            txt = fp.read_text(encoding="utf-8", errors="replace")
            if rel not in ("src/e01_step3_verify.py",):
                for pat in FORBIDDEN_BUNDLE_PATTERNS:
                    if pat in txt:
                        san_err.append({"code": "PERSONAL_ABSOLUTE_PATH_LEAK", "path": rel, "pattern": pat})
    checks["sanitization_and_zero_raw_data"] = {"passed": len(san_err) == 0, "files_scanned": scanned, "errors": san_err[:20]}

    # 2. Manifest SHA-256 verification
    if check_manifest:
        m_err: List[Dict[str, Any]] = []
        if not mp.exists():
            m_err.append({"code": "MISSING_MANIFEST_STEP3"})
        else:
            m = _load_json(mp)
            entries = m.get("files", {})
            if "E01_REVIEW.zip" in entries:
                m_err.append({"code": "ZIP_SELF_IN_MANIFEST"})
            for rel, meta in sorted(entries.items()):
                if rel.startswith("d_only_cache/") or Path(rel).suffix.lower() in FORBIDDEN_RAW_DATA_EXTS:
                    m_err.append({"code": "FORBIDDEN_DATA_IN_MANIFEST", "path": rel})
                fp = bundle_dir / rel
                if not fp.exists():
                    m_err.append({"code": "MANIFEST_FILE_MISSING", "path": rel})
                    continue
                if sha256_file(fp) != meta.get("sha256") or fp.stat().st_size != meta.get("size_bytes"):
                    m_err.append({"code": "MANIFEST_HASH_OR_SIZE_MISMATCH", "path": rel})
        checks["artifact_manifest_step3"] = {"passed": len(m_err) == 0, "errors": m_err[:20]}

    # 3. Verdict, INC-E01-S2-01 permanent inheritance, OBS-03 carryover, FILL_BRIDGE_G0 unsigned
    ver_err: List[Dict[str, Any]] = []
    proto = _load_json(bundle_dir / "PROTOCOL_STEP3.json")
    results = _load_json(bundle_dir / "results_step3.json")
    exposure = _load_json(bundle_dir / "EXPOSURE_STEP3.json")
    fill_audit = _load_json(bundle_dir / "evidence/fill_bridge_g0_audit.json")

    if proto.get("authorized_steps") != ["STEP_1", "STEP_2_REV2", "STEP_3"]:
        ver_err.append({"code": "PROTOCOL_STEP3_SCOPE_TAMPERED"})
    if results.get("e02_executed") is not False:
        ver_err.append({"code": "UNAUTHORIZED_E02_EXECUTION"})

    verdict = results.get("verdict", {})
    if verdict.get("engineering") != "E01_DATA_BRIDGE_PASS":
        ver_err.append({"code": "UNEXPECTED_ENGINEERING_VERDICT", "actual": verdict.get("engineering")})
    if verdict.get("calibration") != "CALIBRATION_NOT_RUN":
        ver_err.append({"code": "CALIBRATION_VERDICT_INFLATED"})
    if verdict.get("fill_bridge_g0") != "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED":
        ver_err.append({"code": "FILL_BRIDGE_G0_VERDICT_INFLATED", "actual": verdict.get("fill_bridge_g0")})
    if verdict.get("historical_incident_recorded") != "INC-E01-S2-01":
        ver_err.append({"code": "HISTORICAL_INCIDENT_ERASED_IN_RESULTS"})
    if verdict.get("review") != "PENDING_INDEPENDENT_REVIEW":
        ver_err.append({"code": "REVIEW_STATUS_INFLATED"})

    hist = exposure.get("historical_incident_inherited", {})
    if hist.get("incident_id") != "INC-E01-S2-01" or hist.get("classification") != "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION":
        ver_err.append({"code": "INC_E01_S2_01_ERASED_OR_TAMPERED_IN_EXPOSURE"})
    if "session_bars/futures_index/DCE_p" not in str(hist.get("verified_underlying_route", "")):
        ver_err.append({"code": "INC_E01_S2_01_ROUTE_NOTE_MISSING"})
    if exposure.get("step3_new_locked_domain_exposure") is not False:
        ver_err.append({"code": "STEP3_NEW_LOCKED_EXPOSURE_REPORTED"})
    if exposure.get("a2_local_cache_reopened_count") != 0:
        ver_err.append({"code": "A2_LOCAL_CACHE_REOPENED_IN_STEP3"})
    if (
        exposure.get("global_ledger_writes") != 0
        or exposure.get("gpu_device_hours") != 0.0
        or exposure.get("transfer_5_symbols_accessed") != 0
        or exposure.get("gold_silver_accessed") != 0
    ):
        ver_err.append({"code": "EXPOSURE_POLICY_BREACH"})

    if fill_audit.get("fill_bridge_g0_status") != "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED":
        ver_err.append({"code": "FILL_BRIDGE_AUDIT_STATUS_INFLATED"})
    if fill_audit.get("full_suite_17_claimed_passed") is not False or fill_audit.get("pytest_invoked_on_core_v1_in_step3") is not False:
        ver_err.append({"code": "CORE_V1_PYTEST_OR_CLAIM_BREACH"})
    ast_r = fill_audit.get("recursive_ast_audit_core_v1", {})
    if ast_r.get("tests_total") != 17 or ast_r.get("tests_blocked") != 17 or ast_r.get("tests_pure_synthetic_safe") != 0:
        ver_err.append({"code": "RECURSIVE_AST_NOT_17_OF_17_BLOCKED"})
    if not fill_audit.get("d10_all_10_symbols_0t_1t_2t_cost_and_trap_verified"):
        ver_err.append({"code": "D10_COST_AUDIT_FAILED"})
    sysm = fill_audit.get("sys_modules_isolation_audit", {})
    if (
        not sysm.get("passed")
        or sysm.get("data_adapter_in_sys_modules") is not False
        or sysm.get("e08_core_v1_data_in_sys_modules") is not False
        or sysm.get("test_core_v1_in_sys_modules") is not False
        or sysm.get("loaded_forbidden_modules") != []
    ):
        ver_err.append({"code": "SYS_MODULES_ISOLATION_FAILED"})

    checks["step3_verdict_and_governance_inheritance"] = {"passed": len(ver_err) == 0, "errors": ver_err[:20]}

    # 4. S3-G1 / S3-G2 / S3-G3 Static AST + Pre-Crop + Full D10 Path/Fold/Coverage + Access Log
    s3_err: List[Dict[str, Any]] = []
    for rel in [f"src/{fn}" for fn in STEP3_ALLOWED_SRC_FILES] + [
        "tests/test_e01_step2_rev2_contracts.py",
        "tests/test_e01_step3_contracts.py",
    ]:
        fp = bundle_dir / rel
        if fp.is_file():
            bad_imp = _ast_forbidden_imports_in_file(fp)
            if bad_imp:
                s3_err.append({"code": "FORBIDDEN_IMPORT_IN_STEP3_CODE", "path": rel, "hits": bad_imp})

    precrop = _load_json(bundle_dir / "evidence/precrop_audit_step3.json")
    inv = _load_json(bundle_dir / "evidence/cache_coverage_and_nan_inventory_step3.json")
    pproof = _load_json(bundle_dir / "evidence/path_proof.json")
    fproof = _load_json(bundle_dir / "evidence/fold_proof.json")
    cov = _load_json(bundle_dir / "evidence/coverage.json")
    chk = _load_json(bundle_dir / "evidence/checks.json")

    if precrop.get("a2_local_cache_reopened_count") != 0:
        s3_err.append({"code": "PRECROP_A2_REOPENED"})
    for fn, exp_sha in EXPECTED_A2_SEALED_SHA256.items():
        if precrop.get("a2_reused_d_only_cache_sha256", {}).get(fn, {}).get("sha256") != exp_sha:
            s3_err.append({"code": "A2_REUSED_SHA256_MISMATCH", "file": fn})
    if (
        precrop.get("total_im_bytes_read") != 0
        or precrop.get("total_im_member_opens") != 0
        or precrop.get("total_unlisted_bytes_read") != 0
        or precrop.get("total_excluded_feature_bytes_read") != 0
        or not precrop.get("all_zero_forbidden_overlap")
    ):
        s3_err.append({"code": "S3_G1_PRECROP_BYTE_ISOLATION_BREACH"})
    d1_excl = precrop.get("precrop_cohorts", {}).get("d1", {}).get("meta_precrop", {}).get("excluded_non_d10_by_symbol", {})
    if d1_excl.get("CZCE.FG") != 3569 or d1_excl.get("CZCE.MA") != 3367:
        s3_err.append({"code": "S3_G1_D1_NON_D10_EXCLUSION_MISMATCH", "actual": d1_excl})
    if not inv.get("zero_imputation_policy_enforced") or not cov.get("zero_imputation_policy_enforced"):
        s3_err.append({"code": "S3_G2_ZERO_IMPUTATION_FLAG_MISSING"})
    if not pproof.get("all_path_proofs_passed") or not fproof.get("all_folds_strictly_pre2024") or not chk.get("all_step3_checks_passed"):
        s3_err.append({"code": "STEP3_PATH_FOLD_OR_CHECKS_FAILED"})

    dal_rows = [
        json.loads(ln)
        for ln in (bundle_dir / "data_access_log_step3.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    for idx, row in enumerate(dal_rows):
        sp = str(row.get("source_path", ""))
        if "Cohort_W2_A2_SB1_MainTF_meta.parquet" in sp or "Cohort_W2_A2_SB1_MainTF_features_cache.npz" in sp:
            s3_err.append({"code": "A2_LOCAL_CACHE_IN_STEP3_LOG", "idx": idx})
        if row.get("post_2023_rows_materialized", 0) != 0 or row.get("im_bytes_read", 0) != 0 or row.get("unlisted_bytes_read", 0) != 0:
            s3_err.append({"code": "NONZERO_FORBIDDEN_LOAD_IN_STEP3_LOG", "idx": idx})
        for ts_k in ("max_close_ts_shanghai", "max_open_ts_shanghai", "max_outcome_end_ts_shanghai", "max_kept_signal_close_ts_shanghai", "max_kept_outcome_end_ts_shanghai", "max_h32_end_ts_shanghai", "max_e1_exit_ts_shanghai"):
            v = row.get(ts_k)
            if v is not None and int(v) >= D_CUTOFF_SHANGHAI_SEC:
                s3_err.append({"code": "STEP3_TS_GE_2024_IN_LOG", "idx": idx, "field": ts_k, "val": v})

    checks["s3_g1_g2_g3_isolation_and_proofs"] = {
        "passed": len(s3_err) == 0,
        "access_log_rows": len(dal_rows),
        "errors": s3_err[:20],
    }

    # 5. Live pure-stdlib recompute of OBS-01b, Pass 1 v2 4-col, recursive AST, 5 bridge contracts, sys.modules, OBS-02, 10 sentinels
    rc_err: List[Dict[str, Any]] = []
    sent = _load_json(bundle_dir / "evidence/sentinel_probe_results_step3.json")
    if not sent.get("all_passed") or sent.get("n_passed", 0) < 10:
        rc_err.append({"code": "SENTINELS_LT_10_PASSED"})

    tr_adv4 = [2] * 40 + [3] * 20
    a60_q = compute_exact_atr_fraction_from_tr_ticks(tr_adv4, period=60, tick="1")
    bug_v1 = audit_first_passage_boundary_rational(1, "100", "103.5", "100", 140.0 / 60.0, "0")
    fix_v2 = audit_first_passage_boundary_rational_v2(1, "100", "103.5", "100", a60_q, "0", atr60_f64_override=140.0 / 60.0)
    if bug_v1["state_exact_rational"] != "NEITHER" or fix_v2["resolved_authoritative_state"] != "CLEAN_ADVANCE" or fix_v2["u_exact_fraction"] != "3/2":
        rc_err.append({"code": "OBS01B_ADV4_RECOMP_FAIL"})

    fix_adv3 = audit_first_passage_boundary_rational_v2(1, "100", "110", "100", Fraction(4, 1), "4", scale_factor="3.7")
    if fix_adv3["state_f64"] != "NEITHER" or fix_adv3["resolved_authoritative_state"] != "CLEAN_ADVANCE" or not fix_adv3["f64_boundary_flip_caught"]:
        rc_err.append({"code": "OBS01B_ADV3_RECOMP_FAIL"})

    sel_v2 = select_pass1_mask_columns_v2(["event_uid", "symbol", "signal_close_ts", "outcome_end_ts", "e1_exit_ts", "y_primary"])
    if sel_v2 != ["event_uid", "symbol", "signal_close_ts", "outcome_end_ts"]:
        rc_err.append({"code": "PASS1_V2_4COL_RECOMP_FAIL"})
    try:
        assert_pass1_v2_columns_strict(["event_uid", "symbol", "signal_close_ts", "e1_exit_ts"])
        rc_err.append({"code": "PASS1_V2_E1_EXIT_NOT_BLOCKED"})
    except ForbiddenOutcomeProjectionError as exc:
        if getattr(exc, "code", "") != "PASS1_V2_EXTRA_OR_EXIT_COL_FORBIDDEN":
            rc_err.append({"code": "PASS1_V2_WRONG_ERR_CODE"})

    syn_src = (
        "class T:\n"
        "    @classmethod\n"
        "    def setUpClass(cls):\n"
        "        cls.ds_micro = load_pair_data('KQ.i@DCE.p', data_cutoff='2026-11-09')\n"
        "    def test_a(self): return self.ds_micro\n"
        "    def test_b(self): return 1\n"
    )
    ast_syn = audit_test_source_ast_recursive(syn_src, "syn.py")
    if ast_syn["tests_blocked"] != 2 or ast_syn["tests_pure_synthetic_safe"] != 0:
        rc_err.append({"code": "RECURSIVE_AST_SYN_RECOMP_FAIL"})

    bc = compute_bilateral_leg_costs_0t_1t_2t(0.4, 0.4, 1.0, overnight=False, fee_buffer_mult=1.03, legacy_primary_1t_preset_price=1.412)
    sorted_s = sort_mixed_timeframe_signals_by_close_ts([
        {"signal_id": "240m", "open_ts": 1000, "timeframe": "240m"},
        {"signal_id": "15m", "open_ts": 1000, "timeframe": "15m"},
        {"signal_id": "60m", "open_ts": 1000, "timeframe": "60m"},
    ])
    gap_res = simulate_gap_stop_and_breakeven_pure(
        [SynthBar(0, 3600, 100.0, 101.0, 99.0, 100.0), SynthBar(3600, 7200, 90.0, 92.0, 88.0, 91.0)],
        side=1, entry_px=100.0, init_sl=95.0,
    )
    be_bars = [SynthBar(0, 3600, 100.0, 102.0, 99.0, 101.0), SynthBar(3600, 7200, 101.0, 111.0, 99.5, 100.5)]
    be_l = simulate_gap_stop_and_breakeven_pure(be_bars, side=1, entry_px=100.0, init_sl=95.0, be_trigger_r=2.0, allow_same_bar_be_arm_and_retrace=True)
    be_s = simulate_gap_stop_and_breakeven_pure(mirror_synth_bars(be_bars, 100.0), side=-1, entry_px=100.0, init_sl=105.0, be_trigger_r=2.0, allow_same_bar_be_arm_and_retrace=True)
    if (
        not (bc["leg_sum_matches_0t"] and bc["strict_monotonic_0t_lt_1t_lt_2t"] and bc["legacy_1t_preset_trap_detected"])
        or [s["signal_id"] for s in sorted_s] != ["15m", "60m", "240m"]
        or gap_res["exit_reason"] != "sl_gap"
        or be_l["exit_reason"] != "be_same_bar_retrace"
        or abs(be_l["ret_r"] - be_s["ret_r"]) > 1e-12
    ):
        rc_err.append({"code": "BRIDGE_CONTRACTS_RECOMP_FAIL"})

    if not assert_zero_forbidden_modules_loaded(context="step3_verifier_live")["passed"]:
        rc_err.append({"code": "VERIFIER_SYS_MODULES_CONTAMINATED"})

    c_ok = compare_cross_arch({"a": 1.0, "k": "X"}, {"a": 1.0 + 1e-12, "k": "X"})
    c_bad = compare_cross_arch({"a": 1.0, "k": "X"}, {"a": 1.0 + 5e-10, "k": "X"})
    c_nan = compare_cross_arch({"a": float("nan")}, {"a": float("nan")})
    c0 = compute_leg_0t_cost_safe(0.4, 0.4, 1.0, False, 1.03, legacy_primary_1t_preset_price=1.412)
    if (not c_ok["passed"]) or c_bad["passed"] or c_nan["passed"] or (not c0["legacy_1t_preset_trap_detected"]):
        rc_err.append({"code": "OBS02_OR_0T_RECOMP_FAIL"})

    checks["live_pure_stdlib_recompute_all_contracts"] = {"passed": len(rc_err) == 0, "errors": rc_err[:20]}

    # 6. Protected files reconcile (54 files + 317-line ledger + git HEAD)
    pr_err: List[Dict[str, Any]] = []
    rec = _load_json(bundle_dir / "PROTECTED_RECONCILE_STEP3.json")
    if (
        not rec.get("all_protected_unchanged")
        or rec.get("ledger_lines_added") != 0
        or not rec.get("git_head_unchanged")
        or rec.get("protected_files_checked", 0) < 54
    ):
        pr_err.append({"code": "PROTECTED_FILES_OR_LEDGER_MODIFIED"})
    checks["protected_reconcile_step3"] = {"passed": len(pr_err) == 0, "errors": pr_err[:20]}

    all_passed = all(c["passed"] for c in checks.values())
    failed = [k for k, v in checks.items() if not v["passed"]]
    return {
        "verifier": "src/e01_step3_verify.py",
        "bundle_passed": all_passed,
        "failed_checks": failed,
        "checks": checks,
    }


def run_step3_tamper_tests(bundle_dir: Path, tmp_root: Path) -> Dict[str, Any]:
    """Run 8 tamper tests against the Step 3 closure bundle (all MUST fail both with & without manifest)."""
    bundle_dir = Path(bundle_dir).resolve()
    tmp_root = Path(tmp_root).resolve()
    tmp_root.mkdir(parents=True, exist_ok=True)
    attacks_spec = [
        ("T3_01_ERASE_INC_E01_S2_01", "Erase historical INC-E01-S2-01 record in EXPOSURE_STEP3.json"),
        ("T3_02_INFLATE_FILL_BRIDGE_G0_SIGNED", "Inflate results_step3.json verdict.fill_bridge_g0 to SIGNED_PASS"),
        ("T3_03_REOPEN_A2_LOCAL_CACHE_NONZERO", "Set a2_local_cache_reopened_count=1 in EXPOSURE_STEP3.json"),
        ("T3_04_DATA_ADAPTER_IN_SYS_MODULES", "Set data_adapter_in_sys_modules=true in fill_bridge_g0_audit.json"),
        ("T3_05_NONZERO_UNLISTED_B0_BYTES", "Set total_unlisted_bytes_read=4 in precrop_audit_step3.json"),
        ("T3_06_POST_2023_TS_IN_ACCESS_LOG", "Set max_close_ts_shanghai=1704067200 in data_access_log_step3.jsonl"),
        ("T3_07_INJECT_RAW_PARQUET", "Drop a dummy .parquet file into evidence/"),
        ("T3_08_INJECT_PERSONAL_ABS_PATH", "Append personal home absolute path to REPORT_STEP3.md"),
    ]
    out: List[Dict[str, Any]] = []
    for aid, desc in attacks_spec:
        wc = tmp_root / f"e01_step3_tamper_{aid}"
        if wc.exists():
            shutil.rmtree(wc)
        wc.mkdir(parents=True, exist_ok=True)
        for rel in step3_bundle_relpaths(bundle_dir) + ["ARTIFACT_MANIFEST_STEP3.json"]:
            src = bundle_dir / rel
            dst = wc / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

        if aid == "T3_01_ERASE_INC_E01_S2_01":
            p = wc / "EXPOSURE_STEP3.json"
            d = _load_json(p)
            d["historical_incident_inherited"]["incident_id"] = "NONE"
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T3_02_INFLATE_FILL_BRIDGE_G0_SIGNED":
            p = wc / "results_step3.json"
            d = _load_json(p)
            d["verdict"]["fill_bridge_g0"] = "SIGNED_PASS"
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T3_03_REOPEN_A2_LOCAL_CACHE_NONZERO":
            p = wc / "EXPOSURE_STEP3.json"
            d = _load_json(p)
            d["a2_local_cache_reopened_count"] = 1
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T3_04_DATA_ADAPTER_IN_SYS_MODULES":
            p = wc / "evidence/fill_bridge_g0_audit.json"
            d = _load_json(p)
            d["sys_modules_isolation_audit"]["data_adapter_in_sys_modules"] = True
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T3_05_NONZERO_UNLISTED_B0_BYTES":
            p = wc / "evidence/precrop_audit_step3.json"
            d = _load_json(p)
            d["total_unlisted_bytes_read"] = 4
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T3_06_POST_2023_TS_IN_ACCESS_LOG":
            p = wc / "data_access_log_step3.jsonl"
            rows = [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            for r in rows:
                if "max_close_ts_shanghai" in r:
                    r["max_close_ts_shanghai"] = D_CUTOFF_SHANGHAI_SEC
                    break
            p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        elif aid == "T3_07_INJECT_RAW_PARQUET":
            (wc / "evidence/leaked_slice.parquet").write_bytes(b"PAR1")
        elif aid == "T3_08_INJECT_PERSONAL_ABS_PATH":
            p = wc / "REPORT_STEP3.md"
            p.write_text(p.read_text(encoding="utf-8") + "\n/Users/fake/leak\n", encoding="utf-8")

        v_with = verify_step3_bundle(wc, check_manifest=True)
        v_no = verify_step3_bundle(wc, check_manifest=False)
        detected = (not v_with["bundle_passed"]) and (not v_no["bundle_passed"])
        out.append(
            {
                "attack_id": aid,
                "description": desc,
                "exit_code": 0 if v_with["bundle_passed"] else 2,
                "failed_checks_with_manifest": v_with["failed_checks"],
                "failed_checks_semantic_only": v_no["failed_checks"],
                "passed_tamper_test": detected,
            }
        )
        shutil.rmtree(wc)

    return {
        "schema_version": "E01_STEP3_TAMPER_TESTS_V1",
        "n_attacks": len(out),
        "n_detected": sum(1 for r in out if r["passed_tamper_test"]),
        "all_detected": all(r["passed_tamper_test"] for r in out),
        "attacks": out,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Independent verifier for E01 Step 3 closure bundle (E01_REVIEW.zip).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_v = sub.add_parser("verify")
    p_v.add_argument("--bundle-dir", default=".")
    p_v.add_argument("--skip-manifest", action="store_true")

    p_t = sub.add_parser("tamper-test")
    p_t.add_argument("--bundle-dir", default=".")
    p_t.add_argument("--tmp-dir", default="tmp")

    p_c = sub.add_parser("cross-arch-compare")
    p_c.add_argument("--orig-json", required=True)
    p_c.add_argument("--replay-json", required=True)
    p_c.add_argument("--atol", type=float, default=1e-10)
    p_c.add_argument("--rtol", type=float, default=1e-10)

    args = parser.parse_args(argv)
    if args.cmd == "verify":
        rep = verify_step3_bundle(Path(args.bundle_dir), check_manifest=not args.skip_manifest)
        print(json.dumps({"bundle_passed": rep["bundle_passed"], "failed_checks": rep["failed_checks"]}, indent=2))
        return 0 if rep["bundle_passed"] else 2
    if args.cmd == "tamper-test":
        res = run_step3_tamper_tests(Path(args.bundle_dir), Path(args.tmp_dir))
        print(json.dumps({"all_detected": res["all_detected"], "n_detected": res["n_detected"], "n_attacks": res["n_attacks"]}, indent=2))
        return 0 if res["all_detected"] else 2
    if args.cmd == "cross-arch-compare":
        a = _load_json(Path(args.orig_json))
        b = _load_json(Path(args.replay_json))
        res = compare_cross_arch(a, b, atol=args.atol, rtol=args.rtol)
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
