#!/usr/bin/env python3
"""Independent closeout verifier for D13-FSM-EXT-V2-01 (V1.1).

Supports:
- --local: Executes Checks A (zero pollution), B (redlines & bilateral cardinalities), C (anti-overengineering).
- --tamper-test: Executes Check D in-memory tamper detection (4 attacks on deep-copied dicts; zero disk writes).
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pyarrow.parquet as pq

CARD_ROOT = Path(__file__).resolve().parent
REPO_ROOT = CARD_ROOT.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding_v2 import (
    AUTHORIZED_ADJACENT_PAIRS_10,
    EXPECTED_BILATERAL_ROWS,
    EXPECTED_DECISION_BARS,
    EXPECTED_OBSERVED_BARS,
    EXPECTED_SEGMENTS,
    PRE20_CUTOFF_TS,
    UPSTREAM_SHA256_10,
    VERSION,
    WORK_ORDER_ID,
    sha256_file,
)
from src.contracts_v2 import (
    EXPECTED_MAX_CLOSE_TS,
    IDENTITY_COL_NAMES_11,
    MAIN_LEDGER_EXPECTED_BYTES,
    MAIN_LEDGER_EXPECTED_LINES,
    MAIN_LEDGER_EXPECTED_SHA256,
    MAIN_LEDGER_REL,
    MAX_CONTRACTS_V2_SRC_RATIO,
    MAX_MATERIALIZED_FEATURES,
    MAX_PARQUET_TABLES,
    MAX_TOTAL_PYTHON_LINES,
    check_main_ledger_readonly,
    measure_card_python_budget,
    semantic_s0_receipt_sha256,
)
from src.ma11_line_dynamics_v2 import NPZ_FILENAME as S1_NPZ, PARQUET_FILENAME as S1_PQ
from src.pair55_and_adj10_v2 import ADJ10_PARQUET_FILENAME as S2_PQ, PAIR55_NPZ_FILENAME as S2_NPZ


def load_verification_bundle(
    *,
    card_root: Path = CARD_ROOT,
    repo_root: Path = REPO_ROOT,
) -> Dict[str, Any]:
    """Load all contracts, evidence JSONs, manifest, delivery, and live disk fingerprints into memory."""
    card_root = Path(card_root).resolve()
    repo_root = Path(repo_root).resolve()

    def _rjson(rel: str) -> Dict[str, Any]:
        return json.loads((card_root / rel).read_text(encoding="utf-8"))

    # Live upstream 10-file SHA-256
    live_upstream_sha: Dict[str, Optional[str]] = {}
    for rel in UPSTREAM_SHA256_10:
        fp = repo_root / rel
        live_upstream_sha[rel] = sha256_file(fp) if fp.is_file() else None

    # Live main ledger check (read-only, outside firewall)
    live_ledger = check_main_ledger_readonly(repo_root)

    # Live private artifact metadata & SHA-256
    ext_dir = card_root / "private_local" / "ext_v2_tables"
    live_parquet_names = sorted(p.name for p in ext_dir.glob("*.parquet"))
    live_artifacts: Dict[str, Dict[str, Any]] = {}
    for fname in (S1_PQ, S2_PQ, S1_NPZ, S2_NPZ):
        fp = ext_dir / fname
        info: Dict[str, Any] = {
            "exists": fp.is_file(),
            "size_bytes": int(fp.stat().st_size) if fp.is_file() else -1,
            "sha256": sha256_file(fp) if fp.is_file() else None,
        }
        if fname.endswith(".parquet") and fp.is_file():
            pf = pq.ParquetFile(fp)
            info["rows"] = int(pf.metadata.num_rows)
            info["columns"] = list(pf.schema_arrow.names)
        live_artifacts[fname] = info

    manifest = _rjson("ARTIFACT_MANIFEST.json")
    delivery = _rjson("DELIVERY.json")

    # Live public file hashes for every entry in manifest
    live_public_sha: Dict[str, Optional[str]] = {}
    live_s0_semantic_sha: Optional[str] = None
    for rel in manifest.get("public_files", {}):
        fp = card_root / rel
        if fp.is_file():
            live_public_sha[rel] = sha256_file(fp)
            if rel == "evidence/s0_upstream_binding_receipt.json":
                live_s0_semantic_sha = semantic_s0_receipt_sha256(json.loads(fp.read_text(encoding="utf-8")))
        else:
            live_public_sha[rel] = None
    live_manifest_sha = sha256_file(card_root / "ARTIFACT_MANIFEST.json")

    return {
        "upstream_binding": _rjson("contract/UPSTREAM_BINDING_EXT_V2.json"),
        "artifacts_schema": _rjson("contract/EXT_V2_ARTIFACTS_SCHEMA.json"),
        "discovery_interface": _rjson("contract/DISCOVERY_INTERFACE_EXT_V2.json"),
        "scope": _rjson("SCOPE.json"),
        "manifest": manifest,
        "delivery": delivery,
        "evidence": {
            "S0": _rjson("evidence/s0_upstream_binding_receipt.json"),
            "S1": _rjson("evidence/s1_ma11_dynamics_audit.json"),
            "S2": _rjson("evidence/s2_pair55_audit.json"),
            "S3": _rjson("evidence/s3_parametric_engine_audit.json"),
            "S4": _rjson("evidence/s4_closeout_summary.json"),
        },
        "live_upstream_sha": live_upstream_sha,
        "live_ledger": live_ledger,
        "live_parquet_names": live_parquet_names,
        "live_artifacts": live_artifacts,
        "live_public_sha": live_public_sha,
        "live_s0_semantic_sha": live_s0_semantic_sha,
        "live_manifest_sha": live_manifest_sha,
        "live_code_budget": measure_card_python_budget(card_root),
    }


def validate_bundle_in_memory(bundle: Dict[str, Any]) -> Tuple[bool, List[Dict[str, str]], Dict[str, Any]]:
    """Pure in-memory validator executing Checks A, B, and C without touching disk."""
    failures: List[Dict[str, str]] = []

    def _fail(code: str, detail: str) -> None:
        failures.append({"code": code, "detail": detail})

    ub = bundle["upstream_binding"]
    art_sc = bundle["artifacts_schema"]
    di = bundle["discovery_interface"]
    scope = bundle["scope"]
    manifest = bundle["manifest"]
    delivery = bundle["delivery"]
    ev = bundle["evidence"]

    # -----------------------------------------------------------------------
    # Check A: Zero-Pollution Conservation (10 upstream files, main ledger, 4 private artifacts, public manifest)
    # -----------------------------------------------------------------------
    for rel, exp_sha in UPSTREAM_SHA256_10.items():
        if bundle["live_upstream_sha"].get(rel) != exp_sha:
            _fail("UPSTREAM_SHA256_MISMATCH", rel)
        reg = ub.get("upstream_files_10", {}).get(rel, {})
        if reg.get("actual_sha256") != exp_sha or not reg.get("matched"):
            _fail("UPSTREAM_CONTRACT_SHA_DRIFT", rel)

    led = bundle["live_ledger"]
    if (
        led.get("actual_lines") != MAIN_LEDGER_EXPECTED_LINES
        or led.get("actual_bytes") != MAIN_LEDGER_EXPECTED_BYTES
        or led.get("actual_sha256") != MAIN_LEDGER_EXPECTED_SHA256
    ):
        _fail("MAIN_LEDGER_MODIFIED", MAIN_LEDGER_REL)

    for fname in (S1_PQ, S2_PQ, S1_NPZ, S2_NPZ):
        live_a = bundle["live_artifacts"].get(fname, {})
        sch_a = art_sc.get("artifacts", {}).get(fname, {})
        rel_p = sch_a.get("rel_path", f"private_local/ext_v2_tables/{fname}")
        man_a = manifest.get("private_artifacts", {}).get(rel_p, {})
        if not live_a.get("exists"):
            _fail("ARTIFACT_MISSING", fname)
        elif live_a.get("sha256") != sch_a.get("sha256") or live_a.get("sha256") != man_a.get("sha256"):
            _fail("ARTIFACT_SHA256_MISMATCH", fname)

    if delivery.get("artifact_manifest_sha256") != bundle["live_manifest_sha"]:
        _fail("MANIFEST_SHA256_MISMATCH", "ARTIFACT_MANIFEST.json")

    for rel, spec in manifest.get("public_files", {}).items():
        live_h = bundle["live_public_sha"].get(rel)
        if live_h is None:
            _fail("PUBLIC_FILE_MISSING", rel)
        elif rel == "evidence/s0_upstream_binding_receipt.json":
            if bundle.get("live_s0_semantic_sha") != spec.get("semantic_sha256"):
                _fail("S0_SEMANTIC_SHA256_MISMATCH", rel)
        elif live_h != spec.get("sha256"):
            _fail("PUBLIC_FILE_SHA256_MISMATCH", rel)

    # -----------------------------------------------------------------------
    # Check B: Redlines, Bilateral Cardinalities, Pre-2020 Cutoff, S0..S4 Passed, V8_AUDIT_ONLY Routing
    # -----------------------------------------------------------------------
    for pq_name, exp_cols in ((S1_PQ, 117), (S2_PQ, 51)):
        la = bundle["live_artifacts"].get(pq_name, {})
        sa = art_sc.get("artifacts", {}).get(pq_name, {})
        if la.get("rows") != EXPECTED_BILATERAL_ROWS or sa.get("rows") != EXPECTED_BILATERAL_ROWS:
            _fail("BILATERAL_ROW_COUNT_MISMATCH", pq_name)
        if len(la.get("columns", [])) != exp_cols or sa.get("columns_count") != exp_cols:
            _fail("PARQUET_COL_COUNT_MISMATCH", pq_name)

    fc = ub.get("frozen_cardinalities", {})
    max_cts_candidates = [
        fc.get("max_close_ts"),
        ev["S0"].get("stream_reconciliation", {}).get("cardinalities", {}).get("max_observed_close_ts"),
        ev["S1"].get("outputs", {}).get("parquet_max_close_ts"),
        ev["S2"].get("outputs", {}).get("adj10_parquet_max_close_ts"),
    ]
    for idx_c, cts in enumerate(max_cts_candidates):
        if cts is None or int(cts) != EXPECTED_MAX_CLOSE_TS or int(cts) >= PRE20_CUTOFF_TS:
            _fail("PRE20_CUTOFF_VIOLATION", f"source_{idx_c}={cts}")
    if (
        fc.get("decision_bars") != EXPECTED_DECISION_BARS
        or fc.get("bilateral_rows") != EXPECTED_BILATERAL_ROWS
        or fc.get("observed_bars") != EXPECTED_OBSERVED_BARS
        or fc.get("segments") != EXPECTED_SEGMENTS
    ):
        _fail("FROZEN_CARDINALITY_MISMATCH", str(fc))

    hq = scope.get("hard_quotas", {})
    if hq.get("new_real_y") != 0 or hq.get("new_scientific_tickets") != 0 or hq.get("gpu_hours") != 0:
        _fail("REDLINE_QUOTA_VIOLATION", str(hq))

    for st_tag in ("S0", "S1", "S2", "S3", "S4"):
        if not ev.get(st_tag, {}).get("overall_passed"):
            _fail("STAGE_EVIDENCE_NOT_PASSED", st_tag)

    # Verify direction, all 11 identity cols, and all *_obs_idx cols are V8_AUDIT_ONLY & prediction_input_allowed=False
    freg = di.get("field_registry_ext_v2", {})
    for col in IDENTITY_COL_NAMES_11:
        entry = freg.get(col)
        if not entry or entry.get("view") != "V8_AUDIT_ONLY" or entry.get("prediction_input_allowed") is not False:
            _fail("DIRECTION_OR_AUDIT_COL_PREDICTION_LEAK", col)
    for col, entry in freg.items():
        if col.endswith("_obs_idx"):
            if entry.get("view") != "V8_AUDIT_ONLY" or entry.get("prediction_input_allowed") is not False:
                _fail("OBS_IDX_PREDICTION_LEAK", col)

    # -----------------------------------------------------------------------
    # Check C: Anti-Overengineering Gate (2 Parquets, 146<=160 features, forbid_55, ratio<=0.20, lines<=9800)
    # -----------------------------------------------------------------------
    if len(bundle["live_parquet_names"]) != MAX_PARQUET_TABLES or art_sc.get("physical_parquet_table_count") != MAX_PARQUET_TABLES:
        _fail("PARQUET_TABLE_COUNT_VIOLATION", str(bundle["live_parquet_names"]))

    if art_sc.get("forbid_55_pair_parquet_materialization") is not True:
        _fail("FORBID_55_FLAG_VIOLATION", str(art_sc.get("forbid_55_pair_parquet_materialization")))

    allowed_pair_prefixes = tuple(f"pair_{a}_{b}_" for a, b in AUTHORIZED_ADJACENT_PAIRS_10)
    s2_schema_col_names = [c["name"] for c in art_sc.get("artifacts", {}).get(S2_PQ, {}).get("columns", [])]
    for cname in set(s2_schema_col_names) | set(bundle["live_artifacts"].get(S2_PQ, {}).get("columns", [])):
        if cname.startswith("pair_") and not cname.startswith(allowed_pair_prefixes):
            _fail("FORBIDDEN_NON_ADJACENT_PAIR_COLUMN", cname)

    mat_feat = int(di.get("summary", {}).get("materialized_non_identity_feature_count", -1))
    if mat_feat != 146 or mat_feat > MAX_MATERIALIZED_FEATURES:
        _fail("MATERIALIZED_FEATURE_COUNT_VIOLATION", str(mat_feat))

    cb = bundle["live_code_budget"]
    if float(cb.get("contracts_v2_src_ratio", 1.0)) > MAX_CONTRACTS_V2_SRC_RATIO:
        _fail("CONTRACTS_V2_RATIO_EXCEEDED", str(cb.get("contracts_v2_src_ratio")))
    if int(cb.get("total_python_lines", 10**9)) > MAX_TOTAL_PYTHON_LINES:
        _fail("TOTAL_PYTHON_LINES_EXCEEDED", str(cb.get("total_python_lines")))

    stats = {
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "physical_parquet_tables": len(bundle["live_parquet_names"]),
        "materialized_non_identity_features": mat_feat,
        "contracts_v2_src_ratio": cb.get("contracts_v2_src_ratio"),
        "total_python_lines": cb.get("total_python_lines"),
        "failure_count": len(failures),
    }
    return len(failures) == 0, failures, stats


def run_in_memory_tamper_tests(clean_bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Check D: 4 mandatory in-memory tamper tests (zero disk writes)."""
    cases: List[Tuple[str, str, Any]] = []

    # Attack 1: Flip 1 hex bit in artifact SHA-256
    def _t1(b: Dict[str, Any]) -> None:
        h = b["artifacts_schema"]["artifacts"][S1_PQ]["sha256"]
        flipped = ("0" if h[0] != "0" else "1") + h[1:]
        b["artifacts_schema"]["artifacts"][S1_PQ]["sha256"] = flipped

    cases.append(("tamper_1bit_artifact_sha256", "ARTIFACT_SHA256_MISMATCH", _t1))

    # Attack 2: Inject illegal non-adjacent pair column into adj10 Parquet schema
    def _t2(b: Dict[str, Any]) -> None:
        b["artifacts_schema"]["artifacts"][S2_PQ]["columns"].append(
            {"name": "pair_5_20_turn_state", "dtype": "string"}
        )

    cases.append(("tamper_illegal_non_adjacent_parquet_col", "FORBIDDEN_NON_ADJACENT_PAIR_COLUMN", _t2))

    # Attack 3: Flip direction prediction_input_allowed to True
    def _t3(b: Dict[str, Any]) -> None:
        b["discovery_interface"]["field_registry_ext_v2"]["direction"]["prediction_input_allowed"] = True

    cases.append(("tamper_direction_prediction_allowed", "DIRECTION_OR_AUDIT_COL_PREDICTION_LEAK", _t3))

    # Attack 4: Tamper max_close_ts >= PRE20_CUTOFF_TS
    def _t4(b: Dict[str, Any]) -> None:
        b["upstream_binding"]["frozen_cardinalities"]["max_close_ts"] = PRE20_CUTOFF_TS

    cases.append(("tamper_max_close_ts_ge_pre20_cutoff", "PRE20_CUTOFF_VIOLATION", _t4))

    results: List[Dict[str, Any]] = []
    for name, expected_code, mutator in cases:
        tampered = copy.deepcopy(clean_bundle)
        mutator(tampered)
        ok, fails, _ = validate_bundle_in_memory(tampered)
        codes = [f["code"] for f in fails]
        caught = (not ok) and (expected_code in codes)
        results.append(
            {
                "case": name,
                "expected_code": expected_code,
                "rejected": not ok,
                "detected_codes": codes,
                "passed": caught,
            }
        )
    return {
        "cases_total": len(results),
        "cases_passed": sum(1 for r in results if r["passed"]),
        "all_passed": all(r["passed"] for r in results),
        "cases": results,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Independent verifier for D13-FSM-EXT-V2-01 (V1.1).")
    parser.add_argument("--local", action="store_true", help="Run Checks A, B, C on local card.")
    parser.add_argument("--tamper-test", action="store_true", help="Run Check D in-memory tamper tests.")
    args = parser.parse_args(argv)
    if not (args.local or args.tamper_test):
        args.local = True

    bundle = load_verification_bundle(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    out: Dict[str, Any] = {"work_order_id": WORK_ORDER_ID, "version": VERSION}
    all_ok = True

    if args.local:
        local_ok, failures, stats = validate_bundle_in_memory(bundle)
        out["local_check"] = {"passed": local_ok, "failures": failures, "stats": stats}
        all_ok = all_ok and local_ok

    if args.tamper_test:
        tamper_res = run_in_memory_tamper_tests(bundle)
        out["tamper_test"] = tamper_res
        all_ok = all_ok and tamper_res["all_passed"]

    out["overall_passed"] = all_ok
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
