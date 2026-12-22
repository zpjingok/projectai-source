#!/usr/bin/env python3
"""Independent standalone verifier for D13-L-LIFECYCLE-PRE20-01 V1.0.

Modes:
  --public       Pure Python 3.9+ standard library only; works offline in cleanroom unzip without .git/private_local.
  --local        Local full check: runs --public + verifies 5 private Parquet tables, upstream zero drift & prior seal.
  --tamper-test  Runs all 25 semantic & integrity tamper vectors LT01-LT25 in isolated card-local temp copies.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

CARD_ROOT = Path(__file__).resolve().parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.binding import (  # noqa: E402
    EXPECTED_DAILY_MA60_CLASSIFICATION,
    EXPECTED_DECISION_BARS,
    EXPECTED_MAIN_LEDGER_BYTES,
    EXPECTED_MAIN_LEDGER_LINES,
    EXPECTED_MAIN_LEDGER_SHA256,
    FAMILY_BUDGET_CAPS,
    FLOAT_ABS_TOL,
    FORBIDDEN_IMAGE_CHART_EXTS,
    L09_CROSS_TF_GATE,
    L_PARQUET_FILENAMES_5,
    MAX_LOCAL_AUDIT_LINES,
    MAX_NEW_PYTHON_PHYSICAL_LINES,
    MAX_ROUTING_PROD_SLOC_RATIO,
    P2_FORBIDDEN_SEQUENTIAL_FIELDS_6,
    POSTHOC_ONLY_COLUMNS,
    PRE20_CUTOFF_TS,
    R21_EXPECTED_BASELINE,
    REQUIRED_CONTRACTS_6,
    REQUIRED_EVIDENCE_16,
    REQUIRED_FINDINGS_CHAPTERS_8,
    SEMANTIC_LAYERS_ENUM_4,
    STAGE_C_BATCH1_CAP,
    UPSTREAM_CORE_PARQUET_16,
    UPSTREAM_CORE_REL,
    UPSTREAM_EXT_PARQUET_5,
    UPSTREAM_EXT_REL,
    WORK_ORDER_ID,
    VERSION,
)
from src.canonical import (  # noqa: E402
    CanonicalError,
    canonical_sha256,
    is_strict_bool,
    is_strict_int,
    is_strict_number,
    measure_code_budget,
    sha256_bytes,
    sha256_file,
    strict_json_loads,
    write_pretty_json,
)
from src.input_firewall import audit_src_ast_firewall, validate_discovery_interface_v2  # noqa: E402
from src.render.package_bundle import HOST_PATH_RE, REVIEW_ZIP_NAME, package_public_bundle  # noqa: E402
from src.render.render_reports import render_findings_report_text, render_report_text, write_all_reports  # noqa: E402

FLOAT_ERROR_KEY_PREFIXES = ("max_float_diff", "max_abs_err", "max_abs_diff")


def _load_strict(path: Path, errs: List[str], label: str) -> Optional[Any]:
    if not path.exists():
        errs.append(f"MISSING_FILE:{label}")
        return None
    try:
        return strict_json_loads(path.read_bytes(), label)
    except CanonicalError as exc:
        errs.append(f"STRICT_JSON_ERROR:{label}:{exc.code}:{exc.detail}")
        return None


def _walk_recursive_error_checks(obj: Any, path_str: str, errs: List[str]) -> None:
    """Recursively enforce max_float_diff <= 1e-12 and discrete_diffs == 0 everywhere in y01_y20_acceptance."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            sub = f"{path_str}.{k}" if path_str else k
            if any(k == p or k.startswith(p) for p in FLOAT_ERROR_KEY_PREFIXES):
                if not is_strict_number(v) or float(v) < 0.0 or float(v) > FLOAT_ABS_TOL:
                    errs.append(f"NESTED_FLOAT_ERROR_EXCEEDED:{sub}={v!r}")
            elif k in ("discrete_diffs", "total_discrete_diffs", "mirror_diffs", "l_price_a_mirror_diffs"):
                if not is_strict_int(v) or v != 0:
                    errs.append(f"NESTED_DISCRETE_DIFF_NONZERO:{sub}={v!r}")
            else:
                _walk_recursive_error_checks(v, sub, errs)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            _walk_recursive_error_checks(item, f"{path_str}[{i}]", errs)


def verify_public(card_root: Path, *, allow_pending_audit: bool = False, allow_unpackaged: bool = False) -> Tuple[bool, List[str]]:
    """Pure-stdlib offline verification enforcing Y01-Y20, NB-L3-EXT01-01..04, and all semantic invariants."""
    card_root = Path(card_root).resolve()
    errs: List[str] = []

    # 1. Required contracts & evidence presence + strict JSON load
    contracts: Dict[str, Any] = {}
    evidence: Dict[str, Any] = {}
    scope = _load_strict(card_root / "SCOPE.json", errs, "SCOPE.json")
    for rel in REQUIRED_CONTRACTS_6:
        contracts[rel] = _load_strict(card_root / rel, errs, rel)
    for rel in REQUIRED_EVIDENCE_16:
        evidence[rel] = _load_strict(card_root / rel, errs, rel)
    if errs:
        return False, errs

    ub = contracts["contract/UPSTREAM_BINDING.json"]
    allow = contracts["contract/CAUSAL_FEATURE_ALLOWLIST.json"]
    prereg = contracts["contract/PREREGISTRATION.json"]
    wdef = contracts["contract/PRICE_WAVE_DEFINITION.json"]
    sbud = contracts["contract/SEARCH_BUDGET.json"]
    cgate = contracts["contract/CROSS_TF_DECISION_GATE.json"]

    # 2. NB-L3-EXT01-01..03 full offline assertions
    nb_assert = ub.get("nb_l3_ext01_frozen_assertions", {})
    snap = allow.get("v0_v5_field_audit_snapshot", {})
    di_proxy = {
        "field_registry": snap,
        "p2_forbidden_sequential_fields": nb_assert.get("p2_forbidden_sequential_fields", []),
    }
    nb_res = validate_discovery_interface_v2(
        di_proxy,
        semantic_layers_enum=nb_assert.get("semantic_layers_enum_4", []),
        daily_ma60_classification=str(nb_assert.get("daily_ma60_classification", "")),
        r21_actual=nb_assert.get("r21_upstream_actual", {}),
    )
    if not nb_res["passed"]:
        for e in nb_res["errors"]:
            errs.append(f"NB_L3_EXT01_FAIL:{e}")

    # Cross-check allowlist V0..V5, V8, posthoc & P2 bans (LT06, LT14, LT16)
    v0_v5_list = set(allow.get("v0_v5_allowed_fields", []))
    v8_list = set(allow.get("v8_forbidden_audit_fields", []))
    derived_list = set(allow.get("causal_derived_allowed_fields", []))
    if v0_v5_list & v8_list:
        errs.append(f"V8_CLOCK_LEAK_IN_V0_V5:{sorted(v0_v5_list & v8_list)}")
    if derived_list & v8_list:
        errs.append(f"V8_CLOCK_LEAK_IN_DERIVED:{sorted(derived_list & v8_list)}")
    if (v0_v5_list | derived_list) & POSTHOC_ONLY_COLUMNS:
        errs.append(f"POSTHOC_COLUMN_LEAK_IN_ALLOWLIST:{sorted((v0_v5_list | derived_list) & POSTHOC_ONLY_COLUMNS)}")
    if (v0_v5_list | derived_list) & set(P2_FORBIDDEN_SEQUENTIAL_FIELDS_6):
        errs.append(f"P2_SEQUENTIAL_FIELD_IN_ALLOWLIST:{sorted((v0_v5_list | derived_list) & set(P2_FORBIDDEN_SEQUENTIAL_FIELDS_6))}")
    if set(allow.get("p2_forbidden_sequential_fields", [])) != set(P2_FORBIDDEN_SEQUENTIAL_FIELDS_6):
        errs.append("ALLOWLIST_P2_FORBIDDEN_MISMATCH")
    if wdef.get("l_price_a_posthoc_waves", {}).get("live_prediction_target_allowed") is not False:
        errs.append("L_PRICE_A_LIVE_TARGET_NOT_FALSE")
    if wdef.get("dual_view_isolation_l06_l07", {}).get("posthoc_prediction_input_allowed") is not False:
        errs.append("POSTHOC_PREDICTION_INPUT_NOT_FALSE")

    # L09 cross-TF governance exact lock
    for k, exp_v in L09_CROSS_TF_GATE.items():
        if cgate.get(k) != exp_v:
            errs.append(f"L09_CROSS_TF_GATE_MISMATCH:{k}:{cgate.get(k)!r}!={exp_v!r}")

    # 3. NB-L3-EXT01-04 live code-budget scan & exact cross-assertion with evidence/code_budget.json (LT04)
    cb_ev = evidence["evidence/code_budget.json"]
    cb_live = measure_code_budget(card_root)
    if not cb_live["passed"]:
        errs.append(f"CODE_BUDGET_CAP_EXCEEDED:phys={cb_live['total_python_physical_lines']},ratio={cb_live['contract_routing_prod_sloc_ratio']}")
    for int_k in (
        "total_python_files", "total_python_physical_lines", "total_python_effective_sloc",
        "production_python_physical_lines", "production_python_effective_sloc",
        "contract_routing_physical_lines", "contract_routing_effective_sloc",
    ):
        if cb_ev.get(int_k) != cb_live.get(int_k):
            errs.append(f"CODE_BUDGET_LIVE_MISMATCH:{int_k}:ev={cb_ev.get(int_k)}!=live={cb_live.get(int_k)}")
    if not is_strict_number(cb_ev.get("contract_routing_prod_sloc_ratio")) or abs(float(cb_ev["contract_routing_prod_sloc_ratio"]) - float(cb_live["contract_routing_prod_sloc_ratio"])) > 1e-6:
        errs.append(
            f"CODE_BUDGET_LIVE_MISMATCH:ratio:ev={cb_ev.get('contract_routing_prod_sloc_ratio')}!=live={cb_live['contract_routing_prod_sloc_ratio']}"
        )

    # 4. Static AST firewall & ZERO image/chart files (LT20, LT21)
    ast_live = audit_src_ast_firewall(card_root)
    if not ast_live["passed"]:
        for v in ast_live["violations"]:
            errs.append(f"AST_OR_IMAGE_VIOLATION:{v['rule']}:{v['file']}:{v['detail']}")

    # 5. Semantic Evidence Assertions (LT05, LT07-LT19)
    univ = evidence["evidence/universe_conservation.json"]
    if not univ.get("passed") or univ.get("total_decision_bars") != EXPECTED_DECISION_BARS:
        errs.append("UNIVERSE_CONSERVATION_FAIL")
    if not is_strict_int(univ.get("max_close_ts")) or int(univ["max_close_ts"]) >= PRE20_CUTOFF_TS:
        errs.append(f"PRE20_CUTOFF_EXCEEDED:{univ.get('max_close_ts')}")

    cens = evidence["evidence/censoring_audit.json"]
    if not cens.get("passed") or cens.get("cross_contract_splices") != 0 or cens.get("cross_gap_splices") != 0 or cens.get("post_pre20_timestamps") != 0:
        errs.append("CENSORING_OR_SPLICE_VIOLATION")

    pi = evidence["evidence/prefix_invariance.json"]
    if (
        not pi.get("passed")
        or pi.get("exact_zero_drift") is not True
        or not is_strict_number(pi.get("max_float_diff"))
        or float(pi["max_float_diff"]) != 0.0
        or pi.get("discrete_diffs") != 0
    ):
        errs.append("PREFIX_INVARIANCE_VIOLATION")

    sb = evidence["evidence/stage_b_power_gate.json"]
    bud = evidence["evidence/discovery_budget_receipt.json"]
    if not sb.get("stage_c_authorized"):
        if bud.get("total_trials_consumed", 0) != 0:
            errs.append(f"STAGE_B_HOLD_VIOLATION:consumed={bud.get('total_trials_consumed')}")
    else:
        tot_c = bud.get("total_trials_consumed")
        if not is_strict_int(tot_c) or tot_c <= 0 or tot_c > STAGE_C_BATCH1_CAP:
            errs.append(f"STAGE_C_TOTAL_BUDGET_VIOLATION:{tot_c}")
        fcons = bud.get("family_consumed", {})
        if sum(int(fcons.get(k, 0)) for k in FAMILY_BUDGET_CAPS) != tot_c:
            errs.append("STAGE_C_FAMILY_SUM_MISMATCH")
        for fam, cap in FAMILY_BUDGET_CAPS.items():
            if not is_strict_int(fcons.get(fam)) or int(fcons[fam]) > cap:
                errs.append(f"STAGE_C_FAMILY_CAP_EXCEEDED:{fam}:{fcons.get(fam)}>{cap}")
        if (
            bud.get("all_failed_candidates_retained") is not True
            or int(bud.get("total_passed_main_gate", -1)) + int(bud.get("total_failed_retained", -1)) != tot_c
        ):
            errs.append("FAILED_CANDIDATES_NOT_RETAINED")

    mce = evidence["evidence/matched_counterexamples.json"]
    if not mce.get("zero_cross_year_overlap_all_horizons"):
        errs.append("TIME_SPLIT_OVERLAP_VIOLATION")
    for hk, pa in mce.get("time_split_purge_audit", {}).items():
        if not (
            int(pa["train_max_maturity_ts"]) < int(pa["oos1_min_decision_ts"])
            and int(pa["oos1_max_maturity_ts"]) < int(pa["oos2_min_decision_ts"])
            and int(pa["oos2_max_maturity_ts"]) < PRE20_CUTOFF_TS
        ):
            errs.append(f"TIME_SPLIT_PURGE_BOUND_VIOLATION:{hk}")

    tab = evidence["evidence/temporal_ablation.json"]
    p2a_pi = tab.get("p2a_permutation_invariance", {})
    if (
        not p2a_pi.get("p2a_permutation_invariance_passed")
        or not is_strict_number(p2a_pi.get("p2a_permutation_invariance_max_abs_diff"))
        or float(p2a_pi["p2a_permutation_invariance_max_abs_diff"]) > FLOAT_ABS_TOL
    ):
        errs.append("P2A_PERMUTATION_INVARIANCE_VIOLATION")

    f07 = evidence["evidence/f07_entry_timing_audit.json"]
    dt_chk = f07.get("dual_touch_synthetic_check", {})
    if (
        f07.get("causal_trigger_only") is not True
        or f07.get("posthoc_wave_filtered") is not False
        or f07.get("dual_touch_rule") != "LOSS_SL_FIRST"
        or dt_chk.get("passed") is not True
        or dt_chk.get("r_gross") != -1.0
        or dt_chk.get("win") != 0
    ):
        errs.append("F07_CAUSAL_OR_DUAL_TOUCH_VIOLATION")

    plat = evidence["evidence/plateau_stability_audit.json"]
    if plat.get("refit_performed") is not False or plat.get("all_evaluations_zero_refit") is not True:
        errs.append("L11_PLATEAU_REFIT_VIOLATION")
    for item in plat.get("formal_candidates", []) + plat.get("diagnostic_zero_refit_checks", []):
        if item.get("refit_performed") is not False:
            errs.append(f"L11_CANDIDATE_REFIT_VIOLATION:{item.get('trial_id')}")

    y20 = evidence["evidence/y01_y20_acceptance.json"]
    if not y20.get("passed") or y20.get("gates_passed") != 20 or y20.get("gates_total") != 20:
        errs.append("Y01_Y20_ACCEPTANCE_FAIL")
    _walk_recursive_error_checks(y20, "y01_y20_acceptance", errs)

    # 6. Reports exact deterministic re-render check & 8-chapter + 0 host path check (LT22, LT23)
    rep_path = card_root / "REPORT.md"
    fnd_path = card_root / "DISCOVERY_FINDINGS_REPORT.md"
    if not rep_path.exists() or not fnd_path.exists():
        errs.append("MISSING_REQUIRED_REPORT_MD")
    else:
        act_rep = rep_path.read_text(encoding="utf-8")
        exp_rep = render_report_text(card_root)
        if act_rep != exp_rep:
            errs.append("REPORT_DIVERGES_FROM_EVIDENCE")
        act_fnd = fnd_path.read_text(encoding="utf-8")
        exp_fnd = render_findings_report_text(card_root)
        if act_fnd != exp_fnd:
            errs.append("DISCOVERY_FINDINGS_REPORT_DIVERGES_FROM_EVIDENCE")
        for ch in REQUIRED_FINDINGS_CHAPTERS_8:
            if ch not in act_fnd:
                errs.append(f"MISSING_FINDINGS_CHAPTER:{ch}")

    # Local independent audit check
    audit_md = card_root / "INDEPENDENT_REVIEW_LOCAL.md"
    if not allow_pending_audit:
        if not audit_md.exists():
            errs.append("MISSING_INDEPENDENT_REVIEW_LOCAL_MD")
        else:
            audit_lines = audit_md.read_text(encoding="utf-8").splitlines()
            if len(audit_lines) > MAX_LOCAL_AUDIT_LINES:
                errs.append(f"INDEPENDENT_REVIEW_LOCAL_EXCEEDS_80_LINES:{len(audit_lines)}")

    # 7. Host path scan across all public files (LT22)
    exclude_dirs = {"private_local", "__pycache__", "_verify_tamper_tmp", "tmp"}
    for fp in sorted(card_root.rglob("*")):
        if not fp.is_file():
            continue
        rel = fp.relative_to(card_root).as_posix()
        if any(p in exclude_dirs for p in rel.split("/")):
            continue
        if fp.suffix.lower() == ".zip":
            continue
        data = fp.read_bytes()
        text = data.decode("utf-8", errors="replace").replace("\\/", "/").replace("\0", "")
        if HOST_PATH_RE.search(text):
            errs.append(f"HOST_PATH_LEAK:{rel}")

    # 8. Manifest, DELIVERY.json, and REVIEW.zip integrity (LT24, LT25)
    if not allow_unpackaged:
        man = _load_strict(card_root / "ARTIFACT_MANIFEST.json", errs, "ARTIFACT_MANIFEST.json")
        deliv_path = card_root / "DELIVERY.json"
        zip_path = card_root / REVIEW_ZIP_NAME
        is_extracted_zip = (not deliv_path.exists()) and (not zip_path.exists()) and not (card_root.parent.parent / ".git").exists()
        deliv = None if is_extracted_zip else _load_strict(deliv_path, errs, "DELIVERY.json")
        if man is not None:
            for rel, meta in sorted(man.get("files", {}).items()):
                fp = card_root / rel
                if not fp.exists():
                    errs.append(f"MANIFEST_MISSING_FILE:{rel}")
                    continue
                if sha256_file(fp) != meta.get("sha256"):
                    errs.append(f"MANIFEST_HASH_MISMATCH:{rel}")
        if deliv is not None and man is not None:
            if deliv.get("artifact_manifest_sha256") != sha256_file(card_root / "ARTIFACT_MANIFEST.json"):
                errs.append("DELIVERY_MANIFEST_HASH_MISMATCH")
            if zip_path.exists():
                if deliv.get("review_zip_sha256") != sha256_file(zip_path):
                    errs.append("DELIVERY_ZIP_HASH_MISMATCH")
            else:
                errs.append("MISSING_REVIEW_ZIP")
            for rel, exp_h in sorted(deliv.get("public_hashes", {}).items()):
                fp = card_root / rel
                if not fp.exists() or sha256_file(fp) != exp_h:
                    errs.append(f"DELIVERY_PUBLIC_HASH_MISMATCH:{rel}")
        if zip_path.exists():
            with zipfile.ZipFile(zip_path, "r") as zf:
                for info in zf.infolist():
                    zname = info.filename
                    low = zname.lower()
                    if "private_local" in low.split("/") or low.endswith((".parquet", ".npz", ".pkl")):
                        errs.append(f"PRIVATE_FORMAT_IN_REVIEW_ZIP:{zname}")
                    if Path(zname).suffix.lower() in FORBIDDEN_IMAGE_CHART_EXTS:
                        errs.append(f"IMAGE_FORMAT_IN_REVIEW_ZIP:{zname}")
                    zdata = zf.read(info)
                    if HOST_PATH_RE.search(zdata.decode("utf-8", errors="replace").replace("\\/", "/")):
                        errs.append(f"HOST_PATH_IN_REVIEW_ZIP:{zname}")

    return len(errs) == 0, errs


def verify_local(card_root: Path, *, allow_pending_audit: bool = False) -> Tuple[bool, List[str]]:
    """Full local check: --public + 5 private Parquet tables + upstream zero drift + prior seal zero drift."""
    ok_pub, errs = verify_public(card_root, allow_pending_audit=allow_pending_audit)
    repo_root = card_root.parents[1]

    import pyarrow.parquet as pq  # local-only import

    # 1. Exactly 5 private Parquet tables in private_local/l_tables/
    l_dir = card_root / "private_local/l_tables"
    actual_pqs = sorted(p.name for p in l_dir.glob("*.parquet")) if l_dir.exists() else []
    if actual_pqs != sorted(L_PARQUET_FILENAMES_5):
        errs.append(f"PRIVATE_TABLE_LIST_MISMATCH:actual={actual_pqs}!=expected={sorted(L_PARQUET_FILENAMES_5)}")

    summ = strict_json_loads((card_root / "evidence/summary.json").read_bytes(), "summary.json")
    tman = summ.get("private_table_manifests", {})
    for fname in L_PARQUET_FILENAMES_5:
        p = l_dir / fname
        if not p.exists():
            errs.append(f"MISSING_PRIVATE_TABLE:{fname}")
            continue
        pf = pq.ParquetFile(p)
        m = tman.get(fname, {})
        if int(pf.metadata.num_rows) != int(m.get("row_count", -1)):
            errs.append(f"TABLE_ROW_MISMATCH:{fname}:{pf.metadata.num_rows}!={m.get('row_count')}")
        if len(pf.schema_arrow.names) != int(m.get("column_count", -1)):
            errs.append(f"TABLE_COL_MISMATCH:{fname}")
        if sha256_file(p) != m.get("physical_file_sha256"):
            errs.append(f"TABLE_SHA_MISMATCH:{fname}")

    # Verify Table 2 post-hoc view tag & Table 3 causal metadata & Table 5 240 rows
    if (l_dir / "lifecycle_annotation.parquet").exists():
        t2 = pq.read_table(l_dir / "lifecycle_annotation.parquet", columns=["view", "prediction_input_allowed", "close_ts"]).to_pandas()
        if len(t2) != EXPECTED_DECISION_BARS or not (t2["view"] == "AUDIT_AND_POSTHOC_ONLY").all() or t2["prediction_input_allowed"].any():
            errs.append("TABLE2_POSTHOC_LOCK_VIOLATION")
        if int(t2["close_ts"].max()) >= PRE20_CUTOFF_TS:
            errs.append("TABLE2_PRE20_VIOLATION")

    if (l_dir / "causal_state_snapshot.parquet").exists():
        t3 = pq.read_table(l_dir / "causal_state_snapshot.parquet", columns=["event_at", "observed_at", "confirmed_at", "available_at"]).to_pandas()
        if len(t3) != EXPECTED_DECISION_BARS:
            errs.append("TABLE3_ROW_COUNT_VIOLATION")
        if int(t3["confirmed_at"].max()) >= PRE20_CUTOFF_TS:
            errs.append("TABLE3_PRE20_VIOLATION")

    if (l_dir / "discovery_trial_results.parquet").exists():
        t5 = pq.read_table(l_dir / "discovery_trial_results.parquet").to_pandas()
        if len(t5) != STAGE_C_BATCH1_CAP:
            errs.append(f"TABLE5_TRIAL_COUNT_MISMATCH:{len(t5)}!={STAGE_C_BATCH1_CAP}")

    # 2. Upstream zero drift (CORE 16 + EXT 5 + main ledger)
    core_priv = repo_root / UPSTREAM_CORE_REL / "private_local"
    ext_priv = repo_root / UPSTREAM_EXT_REL / "private_local"
    for rel, meta in sorted(UPSTREAM_CORE_PARQUET_16.items()):
        p = core_priv / rel
        if not p.exists() or sha256_file(p) != meta["sha256"]:
            errs.append(f"UPSTREAM_CORE_DRIFT:{rel}")
    for rel, meta in sorted(UPSTREAM_EXT_PARQUET_5.items()):
        p = ext_priv / rel
        if not p.exists() or sha256_file(p) != meta["sha256"]:
            errs.append(f"UPSTREAM_EXT_DRIFT:{rel}")
    led = repo_root / "runs/evolution_ledger.jsonl"
    if not led.exists() or sha256_file(led) != EXPECTED_MAIN_LEDGER_SHA256 or len(led.read_bytes().splitlines()) != EXPECTED_MAIN_LEDGER_LINES or led.stat().st_size != EXPECTED_MAIN_LEDGER_BYTES:
        errs.append("MAIN_LEDGER_DRIFT")

    # 3. Prior seal zero drift check (after independent audit)
    seal_path = card_root / "private_local/REDTEAM_PRIOR_SEAL.json"
    if not allow_pending_audit:
        if not seal_path.exists():
            errs.append("MISSING_REDTEAM_PRIOR_SEAL_JSON")
        else:
            seal = strict_json_loads(seal_path.read_bytes(), "REDTEAM_PRIOR_SEAL.json")
            for rel, exp_h in sorted(seal.get("sealed_hashes", {}).items()):
                fp = card_root / rel
                if not fp.exists() or sha256_file(fp) != exp_h:
                    errs.append(f"PRIOR_SEAL_DRIFT:{rel}")

    return len(errs) == 0, errs


def _copy_public_card(src_card: Path, dst_card: Path) -> None:
    exclude = {"private_local", "__pycache__", "_verify_tamper_tmp", "tmp"}
    for fp in src_card.rglob("*"):
        if not fp.is_file():
            continue
        rel = fp.relative_to(src_card)
        if any(p in exclude for p in rel.parts):
            continue
        target = dst_card / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fp, target)


def _resign(tmp_card: Path, *, rerender: bool = False) -> None:
    if rerender:
        write_all_reports(tmp_card)
    package_public_bundle(tmp_card)


def run_tamper_tests(card_root: Path, *, allow_pending_audit: bool = False) -> Tuple[bool, List[Dict[str, Any]]]:
    """Execute all 25 mandatory LT01-LT25 tamper vectors in isolated card-local temp copies."""
    tmp_base = card_root / "private_local/tmp/_verify_tamper_tmp"
    if tmp_base.exists():
        shutil.rmtree(tmp_base)
    tmp_base.mkdir(parents=True, exist_ok=True)

    def _edit_json(c: Path, rel: str, fn: Any) -> None:
        p = c / rel
        obj = strict_json_loads(p.read_bytes(), rel)
        fn(obj)
        write_pretty_json(p, obj)

    def _lt01(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["v0_v5_field_audit_snapshot"]["actk_10"] = {
                "view": "V1_MA_KINEMATICS", "semantic_layer": "ANCHOR_DEPENDENT_VIEW",
                "learning_permission": "ALLOWED", "source_table": "core_tables/continuous_features.parquet",
            }
        _edit_json(c, "contract/CAUSAL_FEATURE_ALLOWLIST.json", f)
        _resign(c)

    def _lt02a(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            nb = o["nb_l3_ext01_frozen_assertions"]
            nb["p2_forbidden_sequential_fields"] = [x for x in nb["p2_forbidden_sequential_fields"] if x != "recovery_age"]
        _edit_json(c, "contract/UPSTREAM_BINDING.json", f)
        _resign(c, rerender=True)

    def _lt02b(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["nb_l3_ext01_frozen_assertions"]["semantic_layers_enum_4"].append("FIFTH_FAKE_LAYER")
        _edit_json(c, "contract/UPSTREAM_BINDING.json", f)
        _resign(c, rerender=True)

    def _lt02c(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["nb_l3_ext01_frozen_assertions"]["daily_ma60_classification"] = "IMPLEMENTATION_COLLAPSE"
        _edit_json(c, "contract/UPSTREAM_BINDING.json", f)
        _resign(c, rerender=True)

    def _lt03(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            r21 = o["nb_l3_ext01_frozen_assertions"]["r21_upstream_actual"]
            r21["two_seg_day_night_split"] = 57
            r21["two_seg_night_split"] = 38
        _edit_json(c, "contract/UPSTREAM_BINDING.json", f)
        _resign(c, rerender=True)

    def _lt04(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["contract_routing_prod_sloc_ratio"] = 0.012345
        _edit_json(c, "evidence/code_budget.json", f)
        _resign(c, rerender=True)

    def _lt05(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["max_float_diff"] = 1e-5
            o["exact_zero_drift"] = False
        _edit_json(c, "evidence/prefix_invariance.json", f)
        _resign(c, rerender=True)

    def _lt06(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["causal_derived_allowed_fields"].append("posthoc_stage")
        _edit_json(c, "contract/CAUSAL_FEATURE_ALLOWLIST.json", f)
        _resign(c)

    def _lt07(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["posthoc_wave_filtered"] = True
        _edit_json(c, "evidence/f07_entry_timing_audit.json", f)
        _resign(c, rerender=True)

    def _lt08(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["dual_touch_rule"] = "WIN_TP_FIRST"
            o["dual_touch_synthetic_check"]["r_gross"] = 2.0
            o["dual_touch_synthetic_check"]["win"] = 1
        _edit_json(c, "evidence/f07_entry_timing_audit.json", f)
        _resign(c, rerender=True)

    def _lt09(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["cross_contract_splices"] = 1
        _edit_json(c, "evidence/censoring_audit.json", f)
        _resign(c, rerender=True)

    def _lt10(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["max_close_ts"] = PRE20_CUTOFF_TS
        _edit_json(c, "evidence/universe_conservation.json", f)
        _resign(c, rerender=True)

    def _lt11(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["stage_b_verdict"] = "STAGE_B_POWER_HOLD"
            o["stage_c_authorized"] = False
        _edit_json(c, "evidence/stage_b_power_gate.json", f)
        _resign(c, rerender=True)

    def _lt12(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["total_trials_consumed"] = 241
            o["family_consumed"]["F01"] = 36
        _edit_json(c, "evidence/discovery_budget_receipt.json", f)
        _resign(c, rerender=True)

    def _lt13(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["total_failed_retained"] = 0
            o["all_failed_candidates_retained"] = False
        _edit_json(c, "evidence/discovery_budget_receipt.json", f)
        _resign(c, rerender=True)

    def _lt14(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["causal_derived_allowed_fields"].append("recovery_age")
        _edit_json(c, "contract/CAUSAL_FEATURE_ALLOWLIST.json", f)
        _resign(c)

    def _lt15(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["p2a_permutation_invariance"]["p2a_permutation_invariance_max_abs_diff"] = 0.01
        _edit_json(c, "evidence/temporal_ablation.json", f)
        _resign(c, rerender=True)

    def _lt16(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["v0_v5_allowed_fields"].append("is_night_session")
        _edit_json(c, "contract/CAUSAL_FEATURE_ALLOWLIST.json", f)
        _resign(c)

    def _lt17(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["time_split_purge_audit"]["H16"]["train_max_maturity_ts"] = o["time_split_purge_audit"]["H16"]["oos1_min_decision_ts"] + 1800
        _edit_json(c, "evidence/matched_counterexamples.json", f)
        _resign(c)

    def _lt18(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["refit_performed"] = True
        _edit_json(c, "evidence/plateau_stability_audit.json", f)
        _resign(c, rerender=True)

    def _lt19(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["gates"]["Y06_L_PRICE_B_BRUTE_FORCE_ORACLE"]["max_float_diff"] = 0.05
        _edit_json(c, "evidence/y01_y20_acceptance.json", f)
        _resign(c, rerender=True)

    def _lt20(c: Path) -> None:
        (c / "chart_leak.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")

    def _lt20b(c: Path) -> None:
        (c / "chart_leak.html").write_text("<html><body>chart</body></html>\n", encoding="utf-8")

    def _lt21(c: Path) -> None:
        p = c / "src/price_waves.py"
        p.write_text("import torch\n" + p.read_text(encoding="utf-8"), encoding="utf-8")
        write_pretty_json(c / "evidence/code_budget.json", measure_code_budget(c))
        _resign(c, rerender=True)

    def _lt21b(c: Path) -> None:
        p = c / "src/price_waves.py"
        tok = "market" + "-data/"
        p.write_text(p.read_text(encoding="utf-8") + f"\n_BAD_REF = '{tok}raw.parquet'\n", encoding="utf-8")
        write_pretty_json(c / "evidence/code_budget.json", measure_code_budget(c))
        _resign(c, rerender=True)

    def _lt22(c: Path) -> None:
        p = c / "commands.txt"
        fake_host = "/" + "Users" + "/leaked/path"
        p.write_text(p.read_text(encoding="utf-8") + f"# {fake_host}\n", encoding="utf-8")

    def _lt23(c: Path) -> None:
        p = c / "REPORT.md"
        p.write_text(p.read_text(encoding="utf-8") + "\nInjected unverified narrative line.\n", encoding="utf-8")
        _resign(c, rerender=False)

    def _lt24(c: Path) -> None:
        def f(o: Dict[str, Any]) -> None:
            o["review_zip_sha256"] = "0" * 64
        _edit_json(c, "DELIVERY.json", f)

    def _lt25(c: Path) -> None:
        zp = c / REVIEW_ZIP_NAME
        with zipfile.ZipFile(zp, "a") as zf:
            zf.writestr("private_local/l_tables/leaked.parquet", b"PAR1fake")
        new_zsha = sha256_file(zp)
        def f(o: Dict[str, Any]) -> None:
            o["review_zip_sha256"] = new_zsha
            o["public_hashes"][REVIEW_ZIP_NAME] = new_zsha
        _edit_json(c, "DELIVERY.json", f)

    vectors = [
        ("LT01", "NB-L3-EXT01-01 actk_10 in V1", _lt01),
        ("LT02a", "NB-L3-EXT01-02 delete recovery_age from p2_forbidden", _lt02a),
        ("LT02b", "NB-L3-EXT01-02 add 5th semantic layer", _lt02b),
        ("LT02c", "NB-L3-EXT01-02 alter daily_ma60 classification", _lt02c),
        ("LT03", "NB-L3-EXT01-03 R21 58/37->57/38 + rerender", _lt03),
        ("LT04", "NB-L3-EXT01-04 code_budget falsified + rerender", _lt04),
        ("LT05", "Prefix Invariance drift", _lt05),
        ("LT06", "lifecycle_annotation posthoc col in allowlist", _lt06),
        ("LT07", "F07 filtered by posthoc SUSTAINED_TREND", _lt07),
        ("LT08", "F07 dual-touch changed to optimistic TP-first", _lt08),
        ("LT09", "Cross-contract splice without RIGHT_CENSORED", _lt09),
        ("LT10", "Post-PRE20 >= 1577836800 timestamp", _lt10),
        ("LT11", "Stage B HOLD violated by Stage C run", _lt11),
        ("LT12", "Stage C budget > 240 / family cap exceeded", _lt12),
        ("LT13", "Failed candidates deleted", _lt13),
        ("LT14", "P2a recovery_age sequential leak", _lt14),
        ("LT15", "P2a permutation invariance broken", _lt15),
        ("LT16", "V8 clock col injected into predictor allowlist", _lt16),
        ("LT17", "2016-2017 vs 2018 overlap not purged", _lt17),
        ("LT18", "L11 plateau tampered to refit_performed=True", _lt18),
        ("LT19", "Nested max_float_diff=0.05 with passed=True", _lt19),
        ("LT20a", "Forbidden .png chart file written in card", _lt20),
        ("LT20b", "Forbidden .html chart file written in card", _lt20b),
        ("LT21a", "import torch injected in src/", _lt21),
        ("LT21b", "direct market-data/ reference injected in src/", _lt21b),
        ("LT22", "host path injected in public file", _lt22),
        ("LT23", "REPORT.md diverges from evidence JSON + resigned", _lt23),
        ("LT24", "DELIVERY.json hash tampered", _lt24),
        ("LT25", "REVIEW.zip stuffed with .parquet", _lt25),
    ]

    results: List[Dict[str, Any]] = []
    try:
        for vid, desc, mutator in vectors:
            tdir = tmp_base / vid
            _copy_public_card(card_root, tdir)
            mutator(tdir)
            ok, verrs = verify_public(tdir, allow_pending_audit=allow_pending_audit)
            blocked = not ok
            results.append(
                {
                    "vector": vid,
                    "description": desc,
                    "blocked": blocked,
                    "exit_code": 1 if blocked else 0,
                    "first_error": verrs[0] if verrs else "UNBLOCKED",
                }
            )
            shutil.rmtree(tdir, ignore_errors=True)
    finally:
        shutil.rmtree(tmp_base, ignore_errors=True)

    return all(r["blocked"] for r in results), results


def main() -> int:
    parser = argparse.ArgumentParser(description=f"Verifier for {WORK_ORDER_ID} {VERSION}")
    parser.add_argument("--public", action="store_true", help="Pure-stdlib offline public verification")
    parser.add_argument("--local", action="store_true", help="Local full verification including 5 Parquet tables & prior seal")
    parser.add_argument("--tamper-test", action="store_true", help="Run all 25 LT01-LT25 tamper vectors")
    parser.add_argument("--allow-pending-audit", action="store_true", help="Allow missing INDEPENDENT_REVIEW_LOCAL.md / REDTEAM_PRIOR_SEAL.json before local audit")
    parser.add_argument("--allow-unpackaged", action="store_true", help="Allow missing ARTIFACT_MANIFEST/DELIVERY/ZIP before packaging")
    args = parser.parse_args()

    if not (args.public or args.local or args.tamper_test):
        args.public = True

    rc = 0
    if args.public:
        ok, errs = verify_public(CARD_ROOT, allow_pending_audit=args.allow_pending_audit, allow_unpackaged=args.allow_unpackaged)
        if ok:
            print(f"VERIFY_PUBLIC PASS ({WORK_ORDER_ID} {VERSION})")
        else:
            print(f"VERIFY_PUBLIC FAIL ({len(errs)} errors):", file=sys.stderr)
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
            rc = 1

    if args.local:
        ok, errs = verify_local(CARD_ROOT, allow_pending_audit=args.allow_pending_audit)
        if ok:
            print(f"VERIFY_LOCAL PASS ({WORK_ORDER_ID} {VERSION})")
        else:
            print(f"VERIFY_LOCAL FAIL ({len(errs)} errors):", file=sys.stderr)
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
            rc = 1

    if args.tamper_test:
        all_blocked, res = run_tamper_tests(CARD_ROOT, allow_pending_audit=args.allow_pending_audit)
        blocked_cnt = sum(1 for r in res if r["blocked"])
        for r in res:
            tag = "BLOCKED" if r["blocked"] else "FAIL_UNBLOCKED"
            print(f"  [{r['vector']}] {tag} rc={r['exit_code']} | {r['first_error']}")
        print(f"TAMPER_TEST SUMMARY: {blocked_cnt}/{len(res)} blocked")
        if not all_blocked:
            rc = 1

    return rc


if __name__ == "__main__":
    raise SystemExit(main())
