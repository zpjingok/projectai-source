"""E01 Step 2 Rev.2 Independent Verifier & Tamper Test Suite (pure Python >= 3.9 stdlib).

Zero imports of e08_backtest*, quant_lib*, data_adapter, or test_core_v1.
Verifies:
1. Sanitization & zero raw data / weight / d_only_cache / symlink / personal absolute path leaks.
2. ARTIFACT_MANIFEST_STEP2_REV2.json SHA-256 and byte-size integrity.
3. Verdict & permanent INC-E01-S2-01 inheritance (forbids erasing INC-E01-S2-01 or inflating
   FILL_BRIDGE_G0 to signed or claiming Step 3 executed).
4. Static AST proof that Rev.2 code has ZERO imports of e08_backtest/quant_lib/data_adapter/test_core_v1,
   runtime sys.modules cleanliness proof, ZERO local_cache re-opens, exact SHA-256 reuse of the 3 clean
   d_only_cache files, A2 TF discrepancy & W NaN disclosures, and clean data_access_log_step2_rev2.jsonl.
5. Independent pure-stdlib live recompute of OBS-01b (G-E01-ADV-3/4), tightened Pass 1 v2 4-col contract,
   recursive AST setUpClass taint propagation, 5 pure-stdlib zero-I/O synthetic bridge contracts,
   sys.modules isolation guard, and OBS-02 cross-arch comparison.
6. PROTECTED_RECONCILE_STEP2_REV2.json (all 40 prior sealed files, 317-line ledger, git HEAD unchanged).
7. 7 tamper tests (including anti-erasure of INC-E01-S2-01, anti-inflation of FILL_BRIDGE_G0,
   local_cache_reopened_count=1, data_adapter_in_sys_modules=True, post-2023 ts, raw parquet, /Users/).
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
FORBIDDEN_RAW_DATA_EXTS = (".parquet", ".npz", ".npy", ".pt", ".pth", ".ckpt")

REV2_ALLOWED_SRC_FILES = (
    "e01_contracts.py",
    "e01_step2_contracts.py",
    "e01_step2_rev2_contracts.py",
    "step2_rev2_d_adapter.py",
    "step2_rev2_pilot_czce_oi.py",
    "e01_step2_rev2_verify.py",
    "render_step2_rev2_report.py",
    "seal_step2_rev2_bundle.py",
)

REV2_EXPECTED_D_ONLY_SHA256 = {
    "Cohort_W2_A2_SB1_MainTF_features_D_only.npz": "ff83d2e7edd304f1e0bbedefadab27e7d50f7bcd61a877af000debedb51db118",
    "Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet": "2f2c207b4f54ac3f660ee5e52cf9bb778b9e06c007df61af6eea4c4e2613ae22",
    "w2b_v2_strict_outcomes_A2_D_only.parquet": "602843b51409a3e419d2f0c61db946fce998673c4865e390cace13dbdb8973f7",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def step2_rev2_bundle_relpaths(bundle_dir: Path) -> List[str]:
    """Deterministic allowlist of sanitized Step 2 Rev.2 files inside E01_STEP2_REV2_REVIEW.zip."""
    bundle_dir = Path(bundle_dir).resolve()
    rels: List[str] = []
    explicit_root_files = [
        "AUTHORIZATION_STEP2_REV2.md",
        "ATTEMPT_LEDGER_STEP2_REV2.jsonl",
        "BUDGET_STEP2_REV2.json",
        "EXPOSURE_STEP2_REV2.json",
        "INPUT_MANIFEST_STEP2_REV2.json",
        "PRELOAD_ISOLATION_PLAN.md",
        "PROTECTED_AFTER_STEP2_REV2.json",
        "PROTECTED_BEFORE_STEP2_REV2.json",
        "PROTECTED_RECONCILE_STEP2_REV2.json",
        "PROTOCOL_STEP2_REV2.json",
        "REPLAY_INSTRUCTIONS_STEP2_REV2.md",
        "REPORT_STEP2_REV2.md",
        "REQUIREMENTS_MINIMAL.txt",
        "commands_step2_rev2.txt",
        "data_access_log_step2_rev2.jsonl",
        "results_step2_rev2.json",
    ]
    for f in explicit_root_files:
        if (bundle_dir / f).is_file():
            rels.append(f)

    for fn in REV2_ALLOWED_SRC_FILES:
        if (bundle_dir / "src" / fn).is_file():
            rels.append(f"src/{fn}")

    tests_dir = bundle_dir / "tests"
    if tests_dir.is_dir():
        for p in sorted(tests_dir.iterdir()):
            if p.is_file() and p.name.startswith("test_e01_") and p.name.endswith(".py"):
                rels.append(f"tests/{p.name}")

    ev_dir = bundle_dir / "evidence"
    if ev_dir.is_dir():
        for p in sorted(ev_dir.iterdir()):
            if p.is_file() and "_step2_rev2" in p.name and p.suffix == ".json":
                rels.append(f"evidence/{p.name}")

    return sorted(set(rels))


def write_step2_rev2_artifact_manifest(bundle_dir: Path) -> Dict[str, Any]:
    bundle_dir = Path(bundle_dir).resolve()
    files_meta: Dict[str, Dict[str, Any]] = {}
    for rel in step2_rev2_bundle_relpaths(bundle_dir):
        fp = bundle_dir / rel
        files_meta[rel] = {"size_bytes": fp.stat().st_size, "sha256": sha256_file(fp)}
    manifest = {
        "schema_version": "E01_STEP2_REV2_ARTIFACT_MANIFEST_V1",
        "excludes": [
            "E01_STEP2_REV2_REVIEW.zip",
            "ARTIFACT_MANIFEST_STEP2_REV2.json",
            "E01_STEP1_REVIEW.zip",
            "E01_STEP2_REVIEW.zip",
            "d_only_cache/",
            "tmp/",
            "__pycache__/",
        ],
        "file_count": len(files_meta),
        "files": files_meta,
    }
    (bundle_dir / "ARTIFACT_MANIFEST_STEP2_REV2.json").write_text(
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


def verify_step2_rev2_bundle(bundle_dir: Path, check_manifest: bool = True) -> Dict[str, Any]:
    bundle_dir = Path(bundle_dir).resolve()
    checks: Dict[str, Dict[str, Any]] = {}

    # 1. Sanitization, zero raw data files, zero d_only_cache in bundle/manifest, zero symlinks, zero /Users/
    san_err: List[Dict[str, Any]] = []
    scanned = 0
    mp = bundle_dir / "ARTIFACT_MANIFEST_STEP2_REV2.json"
    if mp.exists():
        check_rels = list(_load_json(mp).get("files", {}).keys())
    else:
        check_rels = step2_rev2_bundle_relpaths(bundle_dir)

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
            if rel not in ("src/e01_step2_rev2_verify.py",):
                for pat in FORBIDDEN_BUNDLE_PATTERNS:
                    if pat in txt:
                        san_err.append({"code": "PERSONAL_ABSOLUTE_PATH_LEAK", "path": rel, "pattern": pat})
    checks["sanitization_and_zero_raw_data"] = {
        "passed": len(san_err) == 0,
        "files_scanned": scanned,
        "errors": san_err[:20],
    }

    # 2. Manifest SHA-256 verification
    if check_manifest:
        m_err: List[Dict[str, Any]] = []
        if not mp.exists():
            m_err.append({"code": "MISSING_MANIFEST_STEP2_REV2"})
        else:
            m = _load_json(mp)
            entries = m.get("files", {})
            if "E01_STEP2_REV2_REVIEW.zip" in entries:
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
        checks["artifact_manifest_step2_rev2"] = {"passed": len(m_err) == 0, "errors": m_err[:20]}

    # 3. Rev.2 Verdict & Permanent INC-E01-S2-01 Inheritance
    ver_err: List[Dict[str, Any]] = []
    proto = _load_json(bundle_dir / "PROTOCOL_STEP2_REV2.json")
    results = _load_json(bundle_dir / "results_step2_rev2.json")
    exposure = _load_json(bundle_dir / "EXPOSURE_STEP2_REV2.json")
    fill_audit = _load_json(bundle_dir / "evidence/fill_bridge_g0_step2_rev2_audit.json")

    if proto.get("authorized_steps") != ["STEP_1", "STEP_2_REV2"] or proto.get("unapproved_steps") != ["STEP_3"]:
        ver_err.append({"code": "PROTOCOL_STEP2_REV2_SCOPE_TAMPERED"})
    if results.get("step3_executed") is not False:
        ver_err.append({"code": "UNAUTHORIZED_STEP3_EXECUTION"})

    verdict = results.get("verdict", {})
    if verdict.get("engineering") != "E01_PILOT_PASS":
        ver_err.append({"code": "UNEXPECTED_ENGINEERING_VERDICT", "actual": verdict.get("engineering")})
    if verdict.get("calibration") != "CALIBRATION_NOT_RUN":
        ver_err.append({"code": "CALIBRATION_VERDICT_INFLATED", "actual": verdict.get("calibration")})
    if verdict.get("fill_bridge_g0") != "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED":
        ver_err.append({"code": "FILL_BRIDGE_G0_VERDICT_INFLATED", "actual": verdict.get("fill_bridge_g0")})
    if verdict.get("historical_incident_recorded") != "INC-E01-S2-01":
        ver_err.append({"code": "HISTORICAL_INCIDENT_ERASED_IN_RESULTS"})
    if verdict.get("review") != "PENDING_INDEPENDENT_REVIEW":
        ver_err.append({"code": "REVIEW_STATUS_INFLATED", "actual": verdict.get("review")})

    hist = exposure.get("historical_incident_inherited", {})
    if hist.get("incident_id") != "INC-E01-S2-01":
        ver_err.append({"code": "INC_E01_S2_01_ERASED_IN_EXPOSURE"})
    if hist.get("classification") != "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION":
        ver_err.append({"code": "INC_E01_S2_01_CLASSIFICATION_TAMPERED"})
    if hist.get("v1_ruling") != "INVALID_STEP2_CORE_V1_SETUPCLASS_2026_LEAK":
        ver_err.append({"code": "INC_E01_S2_01_V1_RULING_ERASED"})
    if "session_bars/futures_index/DCE_p" not in str(hist.get("verified_underlying_route", "")):
        ver_err.append({"code": "INC_E01_S2_01_ROUTE_NOTE_MISSING"})
    if exposure.get("rev2_new_locked_domain_exposure") is not False:
        ver_err.append({"code": "REV2_NEW_LOCKED_EXPOSURE_REPORTED"})
    if exposure.get("local_cache_reopened_count") != 0:
        ver_err.append({"code": "LOCAL_CACHE_REOPENED_IN_REV2", "count": exposure.get("local_cache_reopened_count")})
    if (
        exposure.get("global_ledger_writes") != 0
        or exposure.get("gpu_device_hours") != 0.0
        or exposure.get("transfer_5_symbols_accessed") != 0
        or exposure.get("gold_silver_accessed") != 0
    ):
        ver_err.append({"code": "EXPOSURE_POLICY_BREACH"})

    if fill_audit.get("fill_bridge_g0_status") != "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED":
        ver_err.append({"code": "FILL_BRIDGE_AUDIT_STATUS_INFLATED"})
    if fill_audit.get("full_suite_17_claimed_passed") is not False or fill_audit.get("pytest_invoked_on_core_v1_in_rev2") is not False:
        ver_err.append({"code": "CORE_V1_PYTEST_OR_CLAIM_BREACH"})
    ast_rep = fill_audit.get("recursive_ast_audit_core_v1", {})
    if ast_rep.get("tests_total") != 17 or ast_rep.get("tests_blocked") != 17 or ast_rep.get("tests_pure_synthetic_safe") != 0:
        ver_err.append({"code": "RECURSIVE_AST_NOT_17_OF_17_BLOCKED"})
    if len(fill_audit.get("active_core_v1_defects_logged_from_v1_forensics", [])) < 3:
        ver_err.append({"code": "ACTIVE_CORE_V1_DEFECTS_MISSING"})
    if not fill_audit.get("pure_stdlib_zero_io_bridge_contract_checks", {}).get("all_pure_stdlib_bridge_checks_passed"):
        ver_err.append({"code": "PURE_STDLIB_BRIDGE_CHECKS_FAILED"})
    sysm = fill_audit.get("sys_modules_isolation_audit", {})
    if (
        not sysm.get("passed")
        or sysm.get("data_adapter_in_sys_modules") is not False
        or sysm.get("e08_core_v1_data_in_sys_modules") is not False
        or sysm.get("test_core_v1_in_sys_modules") is not False
        or sysm.get("loaded_forbidden_modules") != []
    ):
        ver_err.append({"code": "SYS_MODULES_ISOLATION_FAILED"})

    checks["rev2_verdict_and_inc_e01_s2_01_inheritance"] = {
        "passed": len(ver_err) == 0,
        "errors": ver_err[:20],
    }

    # 4. Static AST zero-forbidden-imports check + Reuse & Pilot Isolation + Access Log
    iso_err: List[Dict[str, Any]] = []
    for rel in [f"src/{fn}" for fn in REV2_ALLOWED_SRC_FILES] + ["tests/test_e01_step2_rev2_contracts.py"]:
        fp = bundle_dir / rel
        if fp.is_file():
            bad_imp = _ast_forbidden_imports_in_file(fp)
            if bad_imp:
                iso_err.append({"code": "FORBIDDEN_IMPORT_IN_REV2_CODE", "path": rel, "hits": bad_imp})

    reuse = _load_json(bundle_dir / "evidence/d_only_cache_reuse_audit_step2_rev2.json")
    pilot = _load_json(bundle_dir / "evidence/pilot_parity_report_step2_rev2.json")
    dal_rows = [
        json.loads(ln)
        for ln in (bundle_dir / "data_access_log_step2_rev2.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]

    if reuse.get("local_cache_reopened_count") != 0:
        iso_err.append({"code": "REUSE_AUDIT_LOCAL_CACHE_REOPENED"})
    for fn, exp_sha in REV2_EXPECTED_D_ONLY_SHA256.items():
        info = reuse.get("reused_files_sha256", {}).get(fn, {})
        if info.get("sha256") != exp_sha or not info.get("matches_v1_clean_seal"):
            iso_err.append({"code": "REUSED_D_ONLY_CACHE_SHA256_MISMATCH", "file": fn})

    cov_disc = reuse.get("a2_tf_coverage_discrepancy_disclosure", {})
    if (
        cov_disc.get("w2b_v2_strict_outcomes_A2_D_only_total_rows") != 28963
        or cov_disc.get("meta_D_only_r4_valid_w128_total_rows") != 18056
        or cov_disc.get("meta_D_only_r4_valid_w128_by_tf", {}).get("240m") != 0
    ):
        iso_err.append({"code": "A2_TF_COVERAGE_DISCLOSURE_MISMATCH"})

    nf = reuse.get("features_d_only_npz_non_finite_inventory", {})
    for k0 in ("K_phys", "R", "S", "T"):
        if nf.get(k0, {}).get("total_nan_values") != 0 or nf.get(k0, {}).get("total_inf_values") != 0:
            iso_err.append({"code": "UNEXPECTED_NAN_IN_CLEAN_KEY", "key": k0})
    w_nf = nf.get("W", {})
    if w_nf.get("n_cols_with_any_nan") != 39 or w_nf.get("total_nan_values") != 66658 or w_nf.get("n_rows_with_any_nan") != 14867:
        iso_err.append({"code": "W_NAN_INVENTORY_DISCLOSURE_MISMATCH"})

    leg = pilot.get("legacy_event_reconciliation", {})
    if (
        not pilot.get("pilot_passed")
        or pilot.get("local_cache_reopened_count") != 0
        or leg.get("ohlc_w128_sha16_match_rate") != 1.0
        or not leg.get("all_f64_within_1e_10")
        or not leg.get("all_f32_within_1e_6")
        or not pilot.get("sys_modules_isolation_audit", {}).get("passed")
    ):
        iso_err.append({"code": "PILOT_PARITY_OR_ISOLATION_FAILED"})

    for idx, row in enumerate(dal_rows):
        if "local_cache" in str(row.get("source_path", "")) and "ZERO local_cache opens" not in str(row.get("source_path", "")):
            iso_err.append({"code": "LOCAL_CACHE_PATH_IN_REV2_ACCESS_LOG", "idx": idx})
        if "SETUPCLASS" in str(row.get("operation_mode", "")):
            iso_err.append({"code": "UNEXPECTED_SETUPCLASS_EXEC_IN_REV2_LOG", "idx": idx})
        if row.get("post_2023_rows_materialized", 0) != 0 or row.get("im_bytes_read", 0) != 0:
            iso_err.append({"code": "NONZERO_FORBIDDEN_LOAD_IN_REV2_LOG", "idx": idx})
        for ts_k in ("max_close_ts_shanghai", "max_open_ts_shanghai", "max_outcome_end_ts_shanghai"):
            v = row.get(ts_k)
            if v is not None and int(v) >= D_CUTOFF_SHANGHAI_SEC:
                iso_err.append({"code": "REV2_TS_GE_2024_IN_LOG", "idx": idx, "field": ts_k, "val": v})

    checks["static_zero_forbidden_imports_and_reuse_isolation"] = {
        "passed": len(iso_err) == 0,
        "access_log_rows": len(dal_rows),
        "errors": iso_err[:20],
    }

    # 5. Live Pure-Stdlib Recompute of All Contracts
    rc_err: List[Dict[str, Any]] = []
    sent = _load_json(bundle_dir / "evidence/sentinel_probe_results_step2_rev2.json")
    if not sent.get("all_passed") or sent.get("n_passed", 0) < 9:
        rc_err.append({"code": "SENTINEL_PROBES_LT_9_PASSED"})

    # OBS-01b G-E01-ADV-4 & ADV-3
    tr_adv4 = [2] * 40 + [3] * 20
    a60_q = compute_exact_atr_fraction_from_tr_ticks(tr_adv4, period=60, tick="1")
    bug_v1 = audit_first_passage_boundary_rational(1, "100", "103.5", "100", 140.0 / 60.0, "0")
    fix_v2 = audit_first_passage_boundary_rational_v2(1, "100", "103.5", "100", a60_q, "0", atr60_f64_override=140.0 / 60.0)
    if bug_v1["state_exact_rational"] != "NEITHER" or fix_v2["resolved_authoritative_state"] != "CLEAN_ADVANCE" or fix_v2["u_exact_fraction"] != "3/2":
        rc_err.append({"code": "OBS01B_ADV4_RECOMP_FAIL"})

    fix_adv3 = audit_first_passage_boundary_rational_v2(1, "100", "110", "100", Fraction(4, 1), "4", scale_factor="3.7")
    if fix_adv3["state_f64"] != "NEITHER" or fix_adv3["resolved_authoritative_state"] != "CLEAN_ADVANCE" or not fix_adv3["f64_boundary_flip_caught"]:
        rc_err.append({"code": "OBS01B_ADV3_RECOMP_FAIL"})

    # Tightened Pass 1 v2 4-col contract
    sel_v2 = select_pass1_mask_columns_v2(["event_uid", "symbol", "signal_close_ts", "outcome_end_ts", "e1_exit_ts", "y_primary"])
    if sel_v2 != ["event_uid", "symbol", "signal_close_ts", "outcome_end_ts"]:
        rc_err.append({"code": "PASS1_V2_4COL_RECOMP_FAIL"})
    try:
        assert_pass1_v2_columns_strict(["event_uid", "symbol", "signal_close_ts", "e1_exit_ts"])
        rc_err.append({"code": "PASS1_V2_E1_EXIT_NOT_BLOCKED"})
    except ForbiddenOutcomeProjectionError as exc:
        if getattr(exc, "code", "") != "PASS1_V2_EXTRA_OR_EXIT_COL_FORBIDDEN":
            rc_err.append({"code": "PASS1_V2_WRONG_ERR_CODE", "actual": getattr(exc, "code", "")})

    # Recursive AST scanner live check
    syn_src = (
        "class T:\n"
        "    @classmethod\n"
        "    def setUpClass(cls):\n"
        "        cls.ds_micro = load_pair_data('KQ.i@DCE.p', data_cutoff='2026-11-09')\n"
        "    def test_a(self): return self.ds_micro\n"
        "    def test_b(self): return 1\n"
    )
    ast_syn = audit_test_source_ast_recursive(syn_src, "syn.py")
    tainted_readers = [t["test_name"] for t in ast_syn["tests"] if t["reads_tainted_class_attrs"]]
    if ast_syn["tests_blocked"] != 2 or ast_syn["tests_pure_synthetic_safe"] != 0 or tainted_readers != ["test_a"]:
        rc_err.append({"code": "RECURSIVE_AST_SYN_RECOMP_FAIL"})

    # Pure-stdlib synthetic bridge contracts live recompute
    bc = compute_bilateral_leg_costs_0t_1t_2t(0.4, 0.4, 1.0, overnight=False, fee_buffer_mult=1.03, legacy_primary_1t_preset_price=1.412)
    if not (bc["leg_sum_matches_0t"] and bc["strict_monotonic_0t_lt_1t_lt_2t"] and bc["legacy_1t_preset_trap_detected"]):
        rc_err.append({"code": "BRIDGE_COST_RECOMP_FAIL"})
    sorted_s = sort_mixed_timeframe_signals_by_close_ts([
        {"signal_id": "240m", "open_ts": 1000, "timeframe": "240m"},
        {"signal_id": "15m", "open_ts": 1000, "timeframe": "15m"},
        {"signal_id": "60m", "open_ts": 1000, "timeframe": "60m"},
    ])
    if [s["signal_id"] for s in sorted_s] != ["15m", "60m", "240m"]:
        rc_err.append({"code": "BRIDGE_SORT_RECOMP_FAIL"})
    gap_bars = [
        SynthBar(open_ts=0, close_ts=3600, o=100.0, h=101.0, l=99.0, c=100.0),
        SynthBar(open_ts=3600, close_ts=7200, o=90.0, h=92.0, l=88.0, c=91.0),
    ]
    gap_res = simulate_gap_stop_and_breakeven_pure(gap_bars, side=1, entry_px=100.0, init_sl=95.0)
    if gap_res["exit_reason"] != "sl_gap" or gap_res["exit_price"] != 90.0:
        rc_err.append({"code": "BRIDGE_GAP_STOP_RECOMP_FAIL"})
    be_bars = [
        SynthBar(open_ts=0, close_ts=3600, o=100.0, h=102.0, l=99.0, c=101.0),
        SynthBar(open_ts=3600, close_ts=7200, o=101.0, h=111.0, l=99.5, c=100.5),
    ]
    be_l = simulate_gap_stop_and_breakeven_pure(
        be_bars, side=1, entry_px=100.0, init_sl=95.0, be_trigger_r=2.0, allow_same_bar_be_arm_and_retrace=True
    )
    be_s = simulate_gap_stop_and_breakeven_pure(
        mirror_synth_bars(be_bars, 100.0), side=-1, entry_px=100.0, init_sl=105.0, be_trigger_r=2.0, allow_same_bar_be_arm_and_retrace=True
    )
    if be_l["exit_reason"] != "be_same_bar_retrace" or abs(be_l["ret_r"] - be_s["ret_r"]) > 1e-12:
        rc_err.append({"code": "BRIDGE_BE_MIRROR_RECOMP_FAIL"})

    # sys.modules live check in verifier process itself
    sysm_self = assert_zero_forbidden_modules_loaded(context="verifier_live")
    if not sysm_self["passed"]:
        rc_err.append({"code": "VERIFIER_SYS_MODULES_CONTAMINATED"})

    # OBS-02 & legacy 0t helper
    c_ok = compare_cross_arch({"a": 1.0, "k": "X"}, {"a": 1.0 + 1e-12, "k": "X"})
    c_bad = compare_cross_arch({"a": 1.0, "k": "X"}, {"a": 1.0 + 5e-10, "k": "X"})
    c_nan = compare_cross_arch({"a": float("nan")}, {"a": float("nan")})
    c0 = compute_leg_0t_cost_safe(0.4, 0.4, 1.0, False, 1.03, legacy_primary_1t_preset_price=1.412)
    if (not c_ok["passed"]) or c_bad["passed"] or c_nan["passed"] or (not c0["legacy_1t_preset_trap_detected"]):
        rc_err.append({"code": "OBS02_OR_0T_RECOMP_FAIL"})

    checks["live_pure_stdlib_recompute_all_contracts"] = {"passed": len(rc_err) == 0, "errors": rc_err[:20]}

    # 6. Protected files reconcile
    pr_err: List[Dict[str, Any]] = []
    rec = _load_json(bundle_dir / "PROTECTED_RECONCILE_STEP2_REV2.json")
    if (
        not rec.get("all_protected_unchanged")
        or rec.get("ledger_lines_added") != 0
        or not rec.get("git_head_unchanged")
        or rec.get("protected_files_checked", 0) < 40
    ):
        pr_err.append({"code": "PROTECTED_FILES_OR_LEDGER_MODIFIED"})
    checks["protected_reconcile_step2_rev2"] = {"passed": len(pr_err) == 0, "errors": pr_err[:20]}

    all_passed = all(c["passed"] for c in checks.values())
    failed = [k for k, v in checks.items() if not v["passed"]]
    return {
        "verifier": "src/e01_step2_rev2_verify.py",
        "bundle_passed": all_passed,
        "failed_checks": failed,
        "checks": checks,
    }


def run_step2_rev2_tamper_tests(bundle_dir: Path, tmp_root: Path) -> Dict[str, Any]:
    """Run 7 tamper tests against Step 2 Rev.2 bundle (all MUST fail both with & without manifest)."""
    bundle_dir = Path(bundle_dir).resolve()
    tmp_root = Path(tmp_root).resolve()
    tmp_root.mkdir(parents=True, exist_ok=True)
    attacks_spec = [
        ("T2R_01_ERASE_INC_E01_S2_01", "Erase historical INC-E01-S2-01 record in EXPOSURE_STEP2_REV2.json"),
        ("T2R_02_INFLATE_FILL_BRIDGE_G0_SIGNED", "Inflate results_step2_rev2.json verdict.fill_bridge_g0 to SIGNED_PASS"),
        ("T2R_03_REOPEN_LOCAL_CACHE_NONZERO", "Set local_cache_reopened_count=1 in EXPOSURE_STEP2_REV2.json"),
        ("T2R_04_DATA_ADAPTER_IN_SYS_MODULES", "Set data_adapter_in_sys_modules=true in fill_bridge_g0_step2_rev2_audit.json"),
        ("T2R_05_POST_2023_TS_IN_ACCESS_LOG", "Set max_close_ts_shanghai=1704067200 in data_access_log_step2_rev2.jsonl"),
        ("T2R_06_INJECT_RAW_PARQUET", "Drop a dummy .parquet file into evidence/"),
        ("T2R_07_INJECT_PERSONAL_ABS_PATH", "Append personal home absolute path to REPORT_STEP2_REV2.md"),
    ]
    out: List[Dict[str, Any]] = []
    for aid, desc in attacks_spec:
        wc = tmp_root / f"e01_step2_rev2_tamper_{aid}"
        if wc.exists():
            shutil.rmtree(wc)
        wc.mkdir(parents=True, exist_ok=True)
        for rel in step2_rev2_bundle_relpaths(bundle_dir) + ["ARTIFACT_MANIFEST_STEP2_REV2.json"]:
            src = bundle_dir / rel
            dst = wc / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

        if aid == "T2R_01_ERASE_INC_E01_S2_01":
            p = wc / "EXPOSURE_STEP2_REV2.json"
            d = _load_json(p)
            d["historical_incident_inherited"]["incident_id"] = "NONE"
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T2R_02_INFLATE_FILL_BRIDGE_G0_SIGNED":
            p = wc / "results_step2_rev2.json"
            d = _load_json(p)
            d["verdict"]["fill_bridge_g0"] = "SIGNED_PASS"
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T2R_03_REOPEN_LOCAL_CACHE_NONZERO":
            p = wc / "EXPOSURE_STEP2_REV2.json"
            d = _load_json(p)
            d["local_cache_reopened_count"] = 1
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T2R_04_DATA_ADAPTER_IN_SYS_MODULES":
            p = wc / "evidence/fill_bridge_g0_step2_rev2_audit.json"
            d = _load_json(p)
            d["sys_modules_isolation_audit"]["data_adapter_in_sys_modules"] = True
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T2R_05_POST_2023_TS_IN_ACCESS_LOG":
            p = wc / "data_access_log_step2_rev2.jsonl"
            rows = [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            for r in rows:
                if "max_close_ts_shanghai" in r:
                    r["max_close_ts_shanghai"] = D_CUTOFF_SHANGHAI_SEC
                    break
            p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        elif aid == "T2R_06_INJECT_RAW_PARQUET":
            (wc / "evidence/leaked_slice.parquet").write_bytes(b"PAR1")
        elif aid == "T2R_07_INJECT_PERSONAL_ABS_PATH":
            p = wc / "REPORT_STEP2_REV2.md"
            p.write_text(p.read_text(encoding="utf-8") + "\n/Users/fake/leak\n", encoding="utf-8")

        v_with = verify_step2_rev2_bundle(wc, check_manifest=True)
        v_no = verify_step2_rev2_bundle(wc, check_manifest=False)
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
        "schema_version": "E01_STEP2_REV2_TAMPER_TESTS_V1",
        "n_attacks": len(out),
        "n_detected": sum(1 for r in out if r["passed_tamper_test"]),
        "all_detected": all(r["passed_tamper_test"] for r in out),
        "attacks": out,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Independent verifier for E01 Step 2 Rev.2 bundle.")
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
        rep = verify_step2_rev2_bundle(Path(args.bundle_dir), check_manifest=not args.skip_manifest)
        print(json.dumps({"bundle_passed": rep["bundle_passed"], "failed_checks": rep["failed_checks"]}, indent=2))
        return 0 if rep["bundle_passed"] else 2
    if args.cmd == "tamper-test":
        res = run_step2_rev2_tamper_tests(Path(args.bundle_dir), Path(args.tmp_dir))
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
