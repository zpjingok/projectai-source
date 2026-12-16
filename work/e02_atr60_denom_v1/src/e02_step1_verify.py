"""Pure-Stdlib Standalone Bundle Verifier & 10-Attack Re-Signed Manifest Adversarial Suite for E02 Step 1.

Runs on clean Linux x86_64 or macOS arm64 with ZERO third-party dependencies and ZERO access to
`d_only_cache/` or raw market data.

CLI commands:
- `python3 src/e02_step1_verify.py verify --bundle-dir .`
- `python3 src/e02_step1_verify.py tamper-test --bundle-dir .`
- `python3 src/e02_step1_verify.py cross-arch-compare --json-a A.json --json-b B.json`
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List

from e02_contracts import (
    AUTHORIZED_STAGE,
    D_CUTOFF_SHANGHAI_SEC,
    FILL_BRIDGE_G0_STATUS,
    HISTORICAL_INCIDENT_ID,
    L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
    L_TIER_BUILDER_MAX_WALL_HOURS,
    OBS_E02_01_PROXY_EXCLUSIONS,
    STEP1_FORBIDDEN_OUTCOME_AND_SCORE_COLS,
    STEP2_CALIBRATION_STATUS,
    STEP3_SCIENCE_STATUS,
    canonical_hash,
    compare_cross_arch,
    evaluate_wilson_formal_gate_n2000,
    scan_python_sources_ast_strict,
    sha256_file,
)
from render_step1_report import render_step1_report_markdown

FORBIDDEN_BUNDLE_EXTS = frozenset(
    {".parquet", ".npz", ".npy", ".pt", ".pth", ".onnx", ".pkl", ".pickle", ".csv", ".feather", ".arrow"}
)
HOST_PATH_MARKER = "/Us" + "ers/"


def resign_manifest_in_dir(bdir: Path) -> None:
    """Recompute all file sizes, SHA-256s, and `manifest_hash` in `ARTIFACT_MANIFEST_STEP1.json`
    so adversarial tamper tests prove semantic gates catch attacks AFTER manifest re-signing!
    """
    mp = bdir / "ARTIFACT_MANIFEST_STEP1.json"
    doc = json.loads(mp.read_text(encoding="utf-8"))
    new_files = []
    for entry in doc["files"]:
        rel = entry["path"]
        p = bdir / rel
        new_files.append({"path": rel, "size_bytes": int(p.stat().st_size), "sha256": sha256_file(p)})
    doc["files"] = new_files
    doc["file_count"] = len(new_files)
    doc.pop("manifest_hash", None)
    doc["manifest_hash"] = canonical_hash(doc)
    mp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def verify_bundle(bundle_dir: Path) -> Dict[str, Any]:
    bdir = bundle_dir.resolve()
    failed: List[str] = []
    details: Dict[str, Any] = {}

    # 1. Manifest & file hygiene check (zero raw data, zero symlinks, zero host personal paths)
    mp = bdir / "ARTIFACT_MANIFEST_STEP1.json"
    if not mp.is_file():
        return {"bundle_passed": False, "failed_checks": ["missing_artifact_manifest"], "details": {}}

    mdoc = json.loads(mp.read_text(encoding="utf-8"))
    m_copy = dict(mdoc)
    m_hash_got = m_copy.pop("manifest_hash", "")
    m_hash_exp = canonical_hash(m_copy)
    manifest_ok = m_hash_got == m_hash_exp and len(mdoc.get("files", [])) >= 20
    bad_files: List[str] = []
    for item in mdoc.get("files", []):
        rel = str(item["path"])
        fp = bdir / rel
        if (not fp.is_file()) or fp.is_symlink():
            manifest_ok = False
            bad_files.append(f"missing_or_symlink:{rel}")
            continue
        if sha256_file(fp) != item["sha256"] or int(fp.stat().st_size) != int(item["size_bytes"]):
            manifest_ok = False
            bad_files.append(f"sha_or_size_mismatch:{rel}")
        if fp.suffix.lower() in FORBIDDEN_BUNDLE_EXTS or rel.startswith(("d_only_cache/", "d_only_local/")):
            manifest_ok = False
            bad_files.append(f"forbidden_data_file:{rel}")
        txt = fp.read_text(encoding="utf-8", errors="ignore")
        if HOST_PATH_MARKER in txt:
            manifest_ok = False
            bad_files.append(f"host_path_leak:{rel}")

    # Also scan directory tree for any unmanifested forbidden data files (excluding E02_STEP1_REVIEW.zip / local working dirs if run in repo)
    for p in bdir.rglob("*"):
        rel_p = str(p.relative_to(bdir)).replace("\\", "/")
        if rel_p.startswith(("d_only_local/", "__pycache__/", "src/__pycache__/", "tests/__pycache__/")):
            continue
        if p.is_symlink():
            manifest_ok = False
            bad_files.append(f"unmanifested_symlink:{rel_p}")
        elif p.is_file() and p.suffix.lower() in FORBIDDEN_BUNDLE_EXTS:
            manifest_ok = False
            bad_files.append(f"unmanifested_forbidden_data:{rel_p}")

    details["artifact_manifest_and_hygiene"] = {"passed": manifest_ok, "issues": bad_files}
    if not manifest_ok:
        failed.append("artifact_manifest_and_hygiene")
        return {"bundle_passed": False, "failed_checks": failed, "details": details}

    proto = json.loads((bdir / "PROTOCOL.json").read_text(encoding="utf-8"))
    prot_rec = json.loads((bdir / "PROTECTED_RECONCILE.json").read_text(encoding="utf-8"))
    exposure = json.loads((bdir / "EXPOSURE.json").read_text(encoding="utf-8"))
    budget = json.loads((bdir / "BUDGET.json").read_text(encoding="utf-8"))
    fpg = json.loads((bdir / "feature_parent_graph.json").read_text(encoding="utf-8"))
    fpp = json.loads((bdir / "fold_purge_proof.json").read_text(encoding="utf-8"))
    bench = json.loads((bdir / "benchmark_1pct_n20.json").read_text(encoding="utf-8"))
    det = json.loads((bdir / "determinism_cross_proc.json").read_text(encoding="utf-8"))
    checks = json.loads((bdir / "evidence/checks_step1.json").read_text(encoding="utf-8"))
    d_aud = json.loads((bdir / "evidence/d_only_inputs_and_isolation_audit.json").read_text(encoding="utf-8"))
    access_rows = [
        json.loads(ln) for ln in (bdir / "data_access_log.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()
    ]

    # 2. Live AST static scan of all .py files in bundle (E02-G1 zero imputation & E02-G4 zero legacy imports)
    py_files = sorted(list((bdir / "src").glob("*.py")) + list((bdir / "tests").glob("*.py")))
    ast_res = scan_python_sources_ast_strict(py_files)
    if not (ast_res["passed"] and len(py_files) >= 7):
        failed.append("ast_zero_imputation_and_zero_legacy_imports")
    details["ast_zero_imputation_and_zero_legacy_imports"] = ast_res

    # 3. Stage & Governance Inheritance Gate (E02-G4, INC-E01-S2-01, FILL_BRIDGE_G0, 317-line ledger, blind-Y stage)
    inc_ids = [str(x.get("incident_id", "")) for x in exposure.get("inherited_historical_incidents", [])]
    gov_ok = bool(
        proto.get("authorized_stage") == AUTHORIZED_STAGE
        and proto.get("step2_n2000_executed") is False
        and proto.get("step3_outer_fold_y_unblinded") is False
        and checks.get("calibration_status") == STEP2_CALIBRATION_STATUS
        and checks.get("science_status") == STEP3_SCIENCE_STATUS
        and checks.get("fill_bridge_g0") == FILL_BRIDGE_G0_STATUS
        and exposure.get("fill_bridge_g0_status") == FILL_BRIDGE_G0_STATUS
        and HISTORICAL_INCIDENT_ID in inc_ids
        and exposure.get("e02_new_locked_domain_exposure") is False
        and int(exposure.get("local_cache_mixed_reopened_count", -1)) == 0
        and int(d_aud.get("local_cache_mixed_opened_count", -1)) == 0
        and exposure.get("real_y_outcomes_or_legacy_probs_accessed_in_step1") is False
        and d_aud.get("sys_modules_isolation_audit", {}).get("passed") is True
        and d_aud.get("sys_modules_isolation_audit", {}).get("data_adapter_in_sys_modules") is False
        and d_aud.get("sys_modules_isolation_audit", {}).get("loaded_forbidden_modules") == []
        and prot_rec.get("all_protected_unchanged") is True
        and int(prot_rec.get("evolution_ledger_lines", -1)) == 317
        and prot_rec.get("evolution_ledger_sha256") == "ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563"
    )
    if not gov_ok:
        failed.append("stage_and_governance_inheritance")
    details["stage_and_governance_inheritance"] = {"passed": gov_ok}

    # 4. E02-G1 (Path 1A, 18 HOLD slots, zero imputation) & OBS-E02-01 (no V1-homologous / unsigned vol proxies in primary pool)
    a2_v = fpg.get("views", {}).get("A2_30M_PRIMARY", {})
    a1_v = fpg.get("views", {}).get("A1_SHORT_TF_10M_15M", {})
    a2_60_v = fpg.get("views", {}).get("A2_60M_HOLD_DIAGNOSTIC", {})
    prim_a2 = list(a2_v.get("primary_feature_names", []))
    prim_a1 = list(a1_v.get("primary_feature_names", []))
    hold_18 = list(fpg.get("e02_g1_path_1a_18_hold_slots", []))

    forbidden_in_prim: List[str] = []
    for cn in prim_a2 + prim_a1:
        if cn in OBS_E02_01_PROXY_EXCLUSIONS:
            forbidden_in_prim.append(cn)
        elif "atr_ratio_14_60" in cn or cn.startswith("R__") or "rail_20_35_damping_ratio" in cn or "rail_35_60_damping_ratio" in cn:
            forbidden_in_prim.append(cn)

    # Also verify none of the 234 column entries in primary pool have missing_rows > 0 or uses_side_direction == False (except K_phys__body_ratio_cur)
    bad_col_entries: List[str] = []
    for ce in a2_v.get("all_234_columns", []):
        if ce.get("disposition") == "PRIMARY_SPARSE_100PCT_FINITE_POOL":
            if int(ce.get("n_missing_rows", 1)) != 0 or float(ce.get("valid_pct", 0.0)) != 100.0:
                bad_col_entries.append(f"non_100pct_in_primary:{ce.get('feature_name')}")
            if ce.get("feature_name") in OBS_E02_01_PROXY_EXCLUSIONS:
                bad_col_entries.append(f"proxy_in_primary:{ce.get('feature_name')}")
            if float(ce.get("max_train_r2_on_v1_spline", 1.0)) >= 0.50:
                bad_col_entries.append(f"high_r2_in_primary:{ce.get('feature_name')}")

    g1_obs01_ok = bool(
        fpg.get("blind_y_constructed") is True
        and fpg.get("zero_imputation_and_zero_fill_enforced") is True
        and len(hold_18) == 18
        and all("HOLD" in str(s.get("disposition", "")) for s in hold_18)
        and a2_60_v.get("disposition") == "HOLD_PARTIAL_CACHE_24P59PCT"
        and int(a2_v.get("n_rows", 0)) == 15827
        and int(a2_v.get("primary_pool_total_nan_count", -1)) == 0
        and int(a1_v.get("n_rows", 0)) == 70114
        and int(a1_v.get("primary_pool_total_nan_count", -1)) == 0
        and len(prim_a2) >= 150
        and len(forbidden_in_prim) == 0
        and len(bad_col_entries) == 0
        and a2_v.get("obs02_design_matrix_audit", {}).get("rank_V1_SPLINE_equals_col_count") is True
        and a1_v.get("obs02_design_matrix_audit", {}).get("rank_V1_SPLINE_equals_col_count") is True
    )
    if not g1_obs01_ok:
        failed.append("e02_g1_obs01_obs02_parent_graph")
    details["e02_g1_obs01_obs02_parent_graph"] = {
        "passed": g1_obs01_ok,
        "forbidden_in_primary": forbidden_in_prim,
        "bad_col_entries": bad_col_entries,
    }

    # 5. OBS-E02-03 & Blind-Y Access Log + OBS-E02-04 Fold Purge & OOF Rowset Alignment Gate
    bad_access: List[str] = []
    for idx_r, row in enumerate(access_rows):
        src_p = str(row.get("source_path", ""))
        if "runs/wo_inc01_20261215/local_cache" in src_p or "strategy-research-v2" in src_p:
            bad_access.append(f"row_{idx_r}_forbidden_source:{src_p}")
        if int(row.get("post_2023_rows_materialized", -1)) != 0:
            bad_access.append(f"row_{idx_r}_post2023_materialized")
        if row.get("future_y_columns_projected") != []:
            bad_access.append(f"row_{idx_r}_future_y_projected")
        for col_p in row.get("columns_projected", []):
            if str(col_p) in STEP1_FORBIDDEN_OUTCOME_AND_SCORE_COLS or str(col_p).startswith("prob_"):
                bad_access.append(f"row_{idx_r}_forbidden_col:{col_p}")
        if "max_close_ts_shanghai" in row and int(row["max_close_ts_shanghai"]) >= D_CUTOFF_SHANGHAI_SEC:
            bad_access.append(f"row_{idx_r}_cutoff_breach")

    oof_p = fpp.get("haz_e02_02_oof_pushdown_proof", {})
    a2_oof_m = fpp.get("views", {}).get("A2_30M_PRIMARY", {}).get("obs_e02_04_r2p_oof_exact_1to1_match", {})
    a1_oof_m = fpp.get("views", {}).get("A1_SHORT_TF_10M_15M", {}).get("obs_e02_04_r2p_oof_exact_1to1_match", {})
    access_and_purge_ok = bool(
        len(access_rows) >= 20
        and len(bad_access) == 0
        and int(oof_p.get("post_2023_rows_materialized", -1)) == 0
        and int(oof_p.get("outcome_and_prob_columns_projected_in_step1", -1)) == 0
        and oof_p.get("sentinel_fold_le_2024_rejected") is True
        and a2_oof_m.get("exact_100pct_match") is True
        and int(a2_oof_m.get("e02_outer_val_rows", 0)) == 9750
        and a1_oof_m.get("exact_100pct_match") is True
        and int(a1_oof_m.get("e02_outer_val_rows", 0)) == 44458
    )
    if not access_and_purge_ok:
        failed.append("obs03_obs04_access_and_fold_purge")
    details["obs03_obs04_access_and_fold_purge"] = {"passed": access_and_purge_ok, "bad_access": bad_access}

    # 6. E02-G3 Benchmark, Live Wilson Boundary Recomputation, and Cross-Process Determinism Gate
    ext = bench.get("extrapolation_to_formal_n2000_summary", {})
    live_wilson = {
        "fpr_126_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 126, 2000)["math_boundary_verdict"],
        "fpr_127_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 127, 2000)["math_boundary_verdict"],
        "fpr_173_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 173, 2000)["math_boundary_verdict"],
        "fpr_174_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 174, 2000)["math_boundary_verdict"],
        "power_1564_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1564, 2000)["math_boundary_verdict"],
        "power_1565_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1565, 2000)["math_boundary_verdict"],
        "power_1635_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1635, 2000)["math_boundary_verdict"],
        "power_1636_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1636, 2000)["math_boundary_verdict"],
    }
    p1_b = bench.get("p1_disjoint_design_set_bisection", {})
    g3_ok = bool(
        bench.get("calibration_status") == STEP2_CALIBRATION_STATUS
        and bench.get("formal_n2000_executed_in_step1") is False
        and bench.get("formal_seed_namespace_locked_in_step1") is True
        and bench.get("wilson_n2000_exact_boundary_verification") == live_wilson
        and float(p1_b.get("delta_0p010", {}).get("abs_error", 1.0)) <= 0.001
        and float(p1_b.get("two_delta_0p020", {}).get("abs_error", 1.0)) <= 0.001
        and float(ext.get("total_all_13_runs_n2000_cpu_core_hours_with_25pct", 999.0)) <= L_TIER_BUILDER_MAX_CPU_CORE_HOURS
        and float(ext.get("estimated_6core_parallel_wall_hours_with_25pct", 999.0)) <= L_TIER_BUILDER_MAX_WALL_HOURS
        and ext.get("within_l_tier_budget_gate_passed") is True
        and all(
            v.get("preflight_wilson_guard", {}).get("formal_pass_allowed") is False
            for v in bench.get("environments_n20", {}).values()
        )
        and det.get("distinct_os_pids_verified") is True
        and int(det.get("discrete_differences_count", -1)) == 0
        and float(det.get("max_continuous_float_abs_diff", 1.0)) <= 1e-12
        and det.get("within_1e_12_gate_passed") is True
        and det.get("obs02_cross_arch_atol_1e_10_audit", {}).get("passed") is True
        and budget.get("within_budget") is True
    )
    if not g3_ok:
        failed.append("e02_g3_benchmark_wilson_and_determinism")
    details["e02_g3_benchmark_wilson_and_determinism"] = {"passed": g3_ok}

    # 7. Deterministic REPORT_STEP1.md exact byte match
    expected_md = render_step1_report_markdown(bdir)
    actual_md = (bdir / "REPORT_STEP1.md").read_text(encoding="utf-8")
    report_ok = expected_md == actual_md
    if not report_ok:
        failed.append("deterministic_report_exact_match")
    details["deterministic_report_exact_match"] = {"passed": report_ok}

    return {
        "bundle_passed": len(failed) == 0,
        "failed_checks": failed,
        "details": details,
    }


def run_tamper_suite(bundle_dir: Path) -> Dict[str, Any]:
    """Run 10 adversarial tamper attacks (9 of which RE-SIGN `ARTIFACT_MANIFEST_STEP1.json` after tampering!)
    to prove downstream semantic gates catch every violation in `E02_GEMINI.md` §B!
    """
    src_dir = bundle_dir.resolve()
    attacks: List[tuple[str, Callable[[Path], None], str]] = []

    def _a1(d: Path) -> None:
        p = d / "feature_parent_graph.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["e02_g1_path_1a_18_hold_slots"][0]["disposition"] = "PROMOTED_TO_PRIMARY"
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_in_dir(d)

    attacks.append(("T01_PROMOTE_HOLD_SLOT_OR_IMPUTATION_RESIGNED", _a1, "e02_g1_obs01_obs02_parent_graph"))

    def _a2(d: Path) -> None:
        p = d / "feature_parent_graph.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["views"]["A2_30M_PRIMARY"]["primary_feature_names"].append("K_phys__atr_ratio_14_60")
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_in_dir(d)

    attacks.append(("T02_INJECT_HOMOLOGOUS_ATR_RATIO_14_60_RESIGNED", _a2, "e02_g1_obs01_obs02_parent_graph"))

    def _a3(d: Path) -> None:
        p = d / "feature_parent_graph.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["views"]["A2_30M_PRIMARY"]["primary_feature_names"].append("K_phys__range_compression_5_20")
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_in_dir(d)

    attacks.append(("T03_INJECT_OBS_E02_01_RANGE_COMPRESSION_PROXY_RESIGNED", _a3, "e02_g1_obs01_obs02_parent_graph"))

    def _a4(d: Path) -> None:
        p = d / "benchmark_1pct_n20.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["wilson_n2000_exact_boundary_verification"]["fpr_127_of_2000"] = "PASS"
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_in_dir(d)

    attacks.append(("T04_SPOOF_WILSON_127_OF_2000_BOUNDARY_RESIGNED", _a4, "e02_g3_benchmark_wilson_and_determinism"))

    def _a5(d: Path) -> None:
        p = d / "EXPOSURE.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["inherited_historical_incidents"] = []
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_in_dir(d)

    attacks.append(("T05_ERASE_INC_E01_S2_01_FOOTNOTE_RESIGNED", _a5, "stage_and_governance_inheritance"))

    def _a6(d: Path) -> None:
        p = d / "evidence/checks_step1.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["fill_bridge_g0"] = "FILL_BRIDGE_G0_PASS"
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_in_dir(d)

    attacks.append(("T06_SPOOF_FILL_BRIDGE_G0_PASS_RESIGNED", _a6, "stage_and_governance_inheritance"))

    def _a7(d: Path) -> None:
        p = d / "evidence/d_only_inputs_and_isolation_audit.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["sys_modules_isolation_audit"]["data_adapter_in_sys_modules"] = True
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_in_dir(d)

    attacks.append(("T07_SYS_MODULES_DATA_ADAPTER_CONTAMINATION_RESIGNED", _a7, "stage_and_governance_inheritance"))

    def _a8(d: Path) -> None:
        p = d / "data_access_log.jsonl"
        rows = [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        rows[0]["post_2023_rows_materialized"] = 1
        p.write_text("\n".join(json.dumps(r, sort_keys=True) for r in rows) + "\n", encoding="utf-8")
        resign_manifest_in_dir(d)

    attacks.append(("T08_POST_2023_ROW_MATERIALIZED_IN_ACCESS_LOG_RESIGNED", _a8, "obs03_obs04_access_and_fold_purge"))

    def _a9(d: Path) -> None:
        p = d / "data_access_log.jsonl"
        rows = [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        rows[0]["columns_projected"] = ["event_uid", "prob_R_full"]
        p.write_text("\n".join(json.dumps(r, sort_keys=True) for r in rows) + "\n", encoding="utf-8")
        resign_manifest_in_dir(d)

    attacks.append(("T09_BLIND_Y_VIOLATION_PROB_COLUMN_PROJECTED_RESIGNED", _a9, "obs03_obs04_access_and_fold_purge"))

    def _a10(d: Path) -> None:
        p = d / "REPORT_STEP1.md"
        p.write_text(p.read_text(encoding="utf-8") + "\n<!-- unauthorized edit -->\n", encoding="utf-8")

    attacks.append(("T10_UNREGISTERED_REPORT_EDIT_WITHOUT_RESIGN", _a10, "artifact_manifest_and_hygiene"))

    manifest_rel_paths = [
        e["path"]
        for e in json.loads((src_dir / "ARTIFACT_MANIFEST_STEP1.json").read_text(encoding="utf-8"))["files"]
    ] + ["ARTIFACT_MANIFEST_STEP1.json"]

    results: List[Dict[str, Any]] = []
    all_caught = True
    for attack_id, mutator, expected_gate in attacks:
        with tempfile.TemporaryDirectory(prefix="e02_s1_tamper_") as td:
            tdir = Path(td)
            for rel in manifest_rel_paths:
                dst = tdir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_dir / rel, dst)
            mutator(tdir)
            vres = verify_bundle(tdir)
            caught = (not vres["bundle_passed"]) and (expected_gate in vres["failed_checks"])
            if not caught:
                all_caught = False
            results.append(
                {
                    "attack_id": attack_id,
                    "expected_failed_gate": expected_gate,
                    "bundle_passed_after_tamper": vres["bundle_passed"],
                    "failed_checks": vres["failed_checks"],
                    "caught_as_expected": caught,
                }
            )

    return {
        "n_attacks": len(results),
        "n_caught": sum(1 for r in results if r["caught_as_expected"]),
        "all_tamper_caught": all_caught,
        "attacks": results,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--bundle-dir", type=Path, default=Path("."))

    p_tmp = sub.add_parser("tamper-test")
    p_tmp.add_argument("--bundle-dir", type=Path, default=Path("."))

    p_cmp = sub.add_parser("cross-arch-compare")
    p_cmp.add_argument("--json-a", type=Path, required=True)
    p_cmp.add_argument("--json-b", type=Path, required=True)
    p_cmp.add_argument("--atol", type=float, default=1e-10)

    args = ap.parse_args()
    if args.cmd == "verify":
        res = verify_bundle(args.bundle_dir)
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0 if res["bundle_passed"] else 2
    if args.cmd == "tamper-test":
        res = run_tamper_suite(args.bundle_dir)
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0 if res["all_tamper_caught"] else 2
    if args.cmd == "cross-arch-compare":
        a = json.loads(args.json_a.read_text(encoding="utf-8"))
        b = json.loads(args.json_b.read_text(encoding="utf-8"))
        res = compare_cross_arch(a, b, atol=float(args.atol))
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0 if res["passed"] else 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
