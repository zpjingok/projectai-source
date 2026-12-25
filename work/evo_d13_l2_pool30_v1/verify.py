#!/usr/bin/env python3
"""Pure Python 3.9+ standard-library offline verifier and semantic tamper-test suite for D13-L2-POOL30-01.

Usage:
    /usr/bin/python3 -I -B verify.py --public
    /usr/bin/python3 -I -B verify.py --tamper-test

Enforces ONLY genuine algebraic conservation identities, frozen contract constants, AST isolation,
manifest/ZIP/REPORT parity, and semantic anti-tamper invariants (zero fragile empirical guesses).
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import math
import os
import re
import shutil
import socket
import stat
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple

sys.dont_write_bytecode = True

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.alarm_replay import (
    compute_paired_lead_on_subopportunities,
    estimate_train_quantile_threshold,
    replay_arm_alarms,
)
from src.binding import (
    ALARM_BUDGET_Q,
    ALL_ORDER_COLUMNS_8,
    ALLOWED_CAPACITY_VERDICTS,
    ALLOWED_ENGINEERING_VERDICTS,
    ALLOWED_IDENTIFIABILITY_VERDICTS,
    BASE30_ACTIVE_SEGMENTS,
    BASE30_DECISION_BASE_ROWS,
    BASE30_ME_PULLBACK_QUIET_DEFERRED,
    BASE30_NATIVE_60M_BARS,
    BASE30_OBSERVED_BARS_ROWS,
    BLIND_TUNABLE_GEOMETRY_SLOTS,
    BRANCH_NAME,
    CAL_IF_A,
    CAL_IF_COVERAGE_PASS_MIN,
    CAL_IF_D,
    CAL_IF_DELTA,
    CAL_IF_FALLBACK_SYNC,
    CAL_IF_FORMAL_BASE_REPLICATES,
    CAL_IF_FORMAL_ENV_COUNT,
    CAL_IF_FWER_PASS_MAX,
    CAL_IF_H,
    CAL_IF_M,
    CAL_IF_N05_DUAL_TRACK,
    CAL_IF_N_FORMAL,
    CAL_IF_PARENT_G1_REF,
    CAL_IF_POWER_PASS_MIN,
    CAL_IF_PRIMARY_SYNC,
    CAL_IF_PRIMARY_TRIPLET,
    CAL_IF_Q,
    CAL_IF_SE_MAX_PLANNING,
    CAL_IF_SE_MAX_SIMULTANEOUS,
    CAL_IF_STRESS_SYNC,
    CAL_IF_U,
    CAL_IF_WILSON_Z,
    CANDIDATE_FAMILY_SIZE,
    COMMON_ANCHOR_AGE,
    CONCENTRATION_DISCLAIMER,
    CONCENTRATION_TAG,
    CONTRACT_PUBLIC_FILES,
    D10_SYMBOLS,
    EVIDENCE_PUBLIC_FILES,
    FOLD_NAMES,
    IDENT_MIN_NONCONST_RESIDUAL_COLS,
    IDENT_MIN_ORDER_ACTIVE_ENDPOINTS_FOLD,
    IDENT_MIN_ORDER_ACTIVE_SHARE_AGE4,
    IDENT_MIN_RESIDUAL_RANK,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    M0_COLUMNS,
    M1_L2_01_COLUMNS,
    M1_L2_02_COLUMNS,
    M1_UNORDERED_COLUMNS,
    MANDATORY_CHECK_IDS,
    NOT_MEASURED_FIELDS,
    OUTER_FOLDS,
    PRIMARY_HORIZON,
    PRIVATE_PARQUET_TABLES,
    PRIVATE_TABLE_SCHEMAS,
    PROTOCOL_VERSION,
    PULLBACK_MAX_BARS,
    PURGE_BUFFER,
    PUSH_WINDOW,
    QUIET_MIN_BARS,
    REQUIRED_PARENT_PARENT_SHA,
    REQUIRED_PARENT_SHA,
    SLOT_L2_01_COLUMNS,
    SLOT_L2_02_COLUMNS,
    STAGE,
    SUBOPP_L4_STATUSES,
    SUPPORT_STATES_5,
    TIME_BLOCK_SCHEMES,
    UPSTREAM_AUDIT_SHA256,
    UPSTREAM_CARD_ID,
    UPSTREAM_DELIVERY_SHA256,
    UPSTREAM_MANIFEST_SHA256,
    UPSTREAM_REVIEW_ZIP_SHA256,
    UPSTREAM_SEALED_COMMIT,
    UPSTREAM_STATUS,
    UPSTREAM_SUMMARY_SHA256,
    VERSION,
    WORK_ORDER_ID,
)
from src.canonical import (
    CanonicalError,
    PARQUET_CANONICALIZATION_VERSION,
    assert_canonical_json_bytes,
    canonical_bytes,
    canonical_sha256,
    write_canonical_json,
)
from src.contracts_builder import build_all_contracts, build_protocol_dict
from src.guard import SandboxAuditGuard, SandboxViolationError
from src.l2_features import (
    compute_m1_unordered_from_z_window,
    compute_order_features_bruteforce_m_factorial,
    compute_order_features_t01_t08,
)
from src.l2_kinematics import additive_mirror_ohlc_int, compute_segment_base_series, compute_z_vector
from src.package_bundle import (
    build_artifact_manifest,
    collect_public_package_files,
    is_whitelisted_public_relpath,
    scan_public_bytes,
    sha256_bytes,
    verify_zip_bytes_strict,
)
from src.render_report import render_report_markdown


class VerifyFailure(RuntimeError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"[{code}] {detail}" if detail else f"[{code}]")
        self.code = code
        self.detail = detail


def _fail(code: str, detail: str = "") -> None:
    raise VerifyFailure(code, detail)


FORBIDDEN_3P_IMPORTS = frozenset({"numpy", "pandas", "pyarrow", "scipy", "sklearn", "torch"})
FORBIDDEN_REPO_IMPORTS = frozenset({"quant_lib", "e08_backtest", "live_monitor", "data_adapter", "research_ui"})
STDLIB_ONLY_RELPATHS = (
    "verify.py",
    "src/__init__.py",
    "src/binding.py",
    "src/canonical.py",
    "src/guard.py",
    "src/l2_kinematics.py",
    "src/l2_features.py",
    "src/l2_fsm.py",
    "src/alarm_replay.py",
    "src/maturity_bridge.py",
    "src/cluster_stats.py",
    "src/contracts_builder.py",
    "src/render_report.py",
    "src/package_bundle.py",
)

FORBIDDEN_MATURITY_IDENT_RE = re.compile(
    r"^(?:open|high|low|close|o_int|h_int|l_int|c_int|price|prices|future_price|future_prices|"
    r"atr|atr14|atr60|ma3|ma5|ma10|ma20|ma35|ma50|ma60|ma120|ma168|ma300|ma600|"
    r"me_local|me_bg|pnl|future_return|y_label|y_primary|y_true)$",
    re.I,
)

REQUIRED_PARQUET_META_FIELDS = frozenset(
    {
        "schema_version",
        "canonicalization_version",
        "row_count",
        "column_count",
        "primary_key",
        "unique_key_count",
        "duplicate_count",
        "null_counts",
        "canonical_sha256",
        "physical_file_sha256",
        "conservation_summary",
    }
)


def _check_ast_isolation(card_root: Path) -> None:
    for rel in STDLIB_ONLY_RELPATHS:
        p = card_root / rel
        if not p.is_file():
            _fail("MISSING_STDLIB_MODULE", rel)
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top in FORBIDDEN_3P_IMPORTS or top in FORBIDDEN_REPO_IMPORTS:
                        _fail("FORBIDDEN_IMPORT_IN_STDLIB_MODULE", f"{rel}:{top}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                if top in FORBIDDEN_3P_IMPORTS or top in FORBIDDEN_REPO_IMPORTS:
                    _fail("FORBIDDEN_IMPORT_IN_STDLIB_MODULE", f"{rel}:{top}")

    mb_path = card_root / "src/maturity_bridge.py"
    mb_tree = ast.parse(mb_path.read_text(encoding="utf-8"))
    for node in ast.walk(mb_tree):
        if isinstance(node, ast.Name) and FORBIDDEN_MATURITY_IDENT_RE.match(node.id):
            _fail("FORBIDDEN_PRICE_IN_MATURITY_BRIDGE", node.id)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and FORBIDDEN_MATURITY_IDENT_RE.match(node.value):
            _fail("FORBIDDEN_PRICE_STR_IN_MATURITY_BRIDGE", node.value)


def _load_canonical(card_root: Path, rel: str) -> Any:
    p = card_root / rel
    if not p.is_file():
        _fail("MISSING_REQUIRED_FILE", rel)
    raw = p.read_bytes()
    scan_public_bytes(raw, rel)
    try:
        return assert_canonical_json_bytes(raw, context=rel)
    except CanonicalError as exc:
        _fail("NON_CANONICAL_JSON", f"{rel}:{exc}")


def _verify_contracts(card_root: Path) -> Dict[str, Any]:
    expected_contracts = build_all_contracts()
    loaded: Dict[str, Any] = {}
    for rel in sorted(CONTRACT_PUBLIC_FILES):
        doc = _load_canonical(card_root, rel)
        loaded[rel] = doc

    pc = loaded["contract/POOL_CONTRACT.json"]
    fs = loaded["contract/FEATURE_SCHEMA.json"]
    cr = loaded["contract/CANDIDATE_REGISTRY.json"]
    ac = loaded["contract/ALARM_CONTRACT.json"]
    cc = loaded["contract/CLUSTER_CONTRACT.json"]
    ci = loaded["contract/CALIBRATION_INTERFACE.json"]

    # Exact frozen contract invariants (catches tampering even if manifest is re-signed!)
    if pc["wave_and_pullback_rules"]["common_anchor_age"] != COMMON_ANCHOR_AGE:
        _fail("TAMPER_COMMON_ANCHOR_AGE", str(pc["wave_and_pullback_rules"]["common_anchor_age"]))
    if pc["wave_and_pullback_rules"]["push_window"] != PUSH_WINDOW or pc["wave_and_pullback_rules"]["pullback_max_bars"] != PULLBACK_MAX_BARS:
        _fail("TAMPER_PUSH_OR_PB_WINDOW")
    if pc["wave_and_pullback_rules"]["quiet_min_bars"] != QUIET_MIN_BARS:
        _fail("TAMPER_QUIET_MIN_BARS")
    if pc["horizons"]["primary_horizon"] != PRIMARY_HORIZON or pc["horizons"]["purge_buffer"] != PURGE_BUFFER:
        _fail("TAMPER_HORIZON_OR_PURGE")
    if pc["upstream_foundation"]["direct_market_data_reads_allowed"] is not False:
        _fail("TAMPER_MARKET_DATA_ALLOWED")
    if pc["upstream_foundation"]["sealed_commit"] != UPSTREAM_SEALED_COMMIT:
        _fail("TAMPER_UPSTREAM_COMMIT")
    if pc["scientific_isolation"]["real_y"] != 0 or pc["scientific_isolation"]["scientific_tickets"] != 0:
        _fail("TAMPER_REAL_Y_OR_TICKETS")
    if pc["scientific_isolation"]["evolution_ledger_lines"] != LEDGER_FROZEN_LINES:
        _fail("TAMPER_LEDGER_LINES")
    if pc["scientific_isolation"]["step_2"] != "NOT_ISSUED" or pc["scientific_isolation"]["w23_p2"] != "HARD_BLOCKED":
        _fail("TAMPER_DOWNSTREAM_GATES")

    # Feature schema: 8 / 59 / 63 / 63, zero static existence in T cols, no combined 3rd model
    nc = fs["nested_column_counts"]
    if (nc["M0"], nc["M1_unordered"], nc["M1_L2_01"], nc["M1_L2_02"]) != (8, 59, 63, 63):
        _fail("TAMPER_FEATURE_COUNTS", str(nc))
    if tuple(fs["m0_columns"]) != M0_COLUMNS:
        _fail("TAMPER_M0_COLUMNS")
    if tuple(fs["m1_unordered_columns"]) != M1_UNORDERED_COLUMNS:
        _fail("TAMPER_M1_UNORDERED_COLUMNS")
    if tuple(fs["slot_l2_01_columns"]) != SLOT_L2_01_COLUMNS or tuple(fs["slot_l2_02_columns"]) != SLOT_L2_02_COLUMNS:
        _fail("TAMPER_SLOT_ORDER_COLUMNS")
    if tuple(fs["m1_l2_01_columns"]) != M1_L2_01_COLUMNS or tuple(fs["m1_l2_02_columns"]) != M1_L2_02_COLUMNS:
        _fail("TAMPER_NESTED_SLOT_COLUMNS")
    if set(fs["slot_l2_01_columns"]) & set(fs["m1_unordered_columns"]):
        _fail("STATIC_EXISTENCE_SMUGGLED_INTO_T_COLS")
    if set(fs["slot_l2_02_columns"]) & set(fs["m1_unordered_columns"]):
        _fail("STATIC_EXISTENCE_SMUGGLED_INTO_T_COLS")
    if set(fs["slot_l2_01_columns"]) & set(fs["slot_l2_02_columns"]):
        _fail("OVERLAPPING_T_SLOTS")
    if fs["forbid_combined_t01_t08_third_model"] is not True or fs["forbid_static_existence_inside_t_columns"] is not True:
        _fail("TAMPER_FEATURE_PROHIBITIONS")

    # Candidate registry: m == 2 strictly
    if cr["candidate_family_size"] != CANDIDATE_FAMILY_SIZE or len(cr["competing_slots"]) != CANDIDATE_FAMILY_SIZE:
        _fail("TAMPER_CANDIDATE_FAMILY_SIZE", str(cr["candidate_family_size"]))
    if cr["blind_tunable_geometry_slots"] != BLIND_TUNABLE_GEOMETRY_SLOTS:
        _fail("TAMPER_BLIND_TUNABLE_SLOTS")
    if cr["forbid_combined_slot"] is not True:
        _fail("TAMPER_COMBINED_SLOT_BAN")

    # Alarm contract: L4_COMMON_AGE4 age==4, separated from L4_ARM
    if ac["alarm_budget_q"] != ALARM_BUDGET_Q:
        _fail("TAMPER_ALARM_BUDGET_Q")
    if ac["common_scoring_set"]["table"] != "l4_common_age4" or ac["common_scoring_set"]["common_anchor_age"] != COMMON_ANCHOR_AGE:
        _fail("TAMPER_COMMON_SCORING_SET")
    if ac["arm_replay_interface"]["table"] != "arm_replay_index" or ac["arm_replay_interface"]["separate_from_l4_common"] is not True:
        _fail("TAMPER_ARM_REPLAY_SEPARATION")
    if ac["common_scoring_set"]["table"] == ac["arm_replay_interface"]["table"]:
        _fail("TAMPER_L4_ARM_MASQUERADING_AS_L4_COMMON")

    # Cluster contract & Calibration interface: sync_30d strictly excluded from calendar_5d max_k; Wilson 126/1874/1636
    for doc_tag, doc in (("CLUSTER_CONTRACT", cc), ("CALIBRATION_INTERFACE", ci)):
        triplet = doc["primary_internal_variance_triplet"]
        if tuple(triplet) != CAL_IF_PRIMARY_TRIPLET:
            _fail("TAMPER_PRIMARY_VARIANCE_TRIPLET", f"{doc_tag}:{triplet}")
        if any("30d" in str(x).lower() for x in triplet):
            _fail("TAMPER_SYNC30D_SMUGGLED_INTO_5D_MAX_K", f"{doc_tag}:{triplet}")
        if doc["forbid_sync_30d_inside_5d_max_k"] is not True:
            _fail("TAMPER_SYNC30D_EXCLUSION_FLAG", doc_tag)

    if (
        ci["H"] != CAL_IF_H
        or ci["u"] != CAL_IF_U
        or ci["d"] != CAL_IF_D
        or ci["A"] != CAL_IF_A
        or abs(float(ci["delta"]) - CAL_IF_DELTA) > 1e-12
        or ci["m"] != CAL_IF_M
        or abs(float(ci["q"]) - CAL_IF_Q) > 1e-12
        or abs(float(ci["SE_max_planning"]) - CAL_IF_SE_MAX_PLANNING) > 1e-12
        or abs(float(ci["SE_max_simultaneous"]) - CAL_IF_SE_MAX_SIMULTANEOUS) > 1e-12
        or ci["N_formal"] != CAL_IF_N_FORMAL
        or abs(float(ci["wilson_z"]) - CAL_IF_WILSON_Z) > 1e-12
        or ci["fwer_pass_max"] != CAL_IF_FWER_PASS_MAX
        or ci["coverage_pass_min"] != CAL_IF_COVERAGE_PASS_MIN
        or ci["power_pass_min"] != CAL_IF_POWER_PASS_MIN
        or ci["primary_sync"] != CAL_IF_PRIMARY_SYNC
        or ci["fallback_sync"] != CAL_IF_FALLBACK_SYNC
        or ci["stress_sync"] != CAL_IF_STRESS_SYNC
        or ci["formal_environment_count"] != CAL_IF_FORMAL_ENV_COUNT
        or ci["formal_base_replicates"] != CAL_IF_FORMAL_BASE_REPLICATES
        or tuple(ci["dual_track_n05"]) != CAL_IF_N05_DUAL_TRACK
        or ci["parent_g1_clause_ref"] != CAL_IF_PARENT_G1_REF
        or ci["downstream_status"] != "NOT_ISSUED"
    ):
        _fail("TAMPER_CALIBRATION_INTERFACE_CONSTANTS")

    # Exact hash parity with frozen protocol builder
    for rel, exp_doc in expected_contracts.items():
        if canonical_sha256(loaded[rel]) != canonical_sha256(exp_doc):
            _fail("CONTRACT_PROTOCOL_DRIFT", rel)

    return loaded


def _verify_evidence_conservation(card_root: Path, scope: Dict[str, Any], contracts: Dict[str, Any]) -> Dict[str, Any]:
    ev: Dict[str, Any] = {}
    for rel in sorted(EVIDENCE_PUBLIC_FILES):
        ev[rel] = _load_canonical(card_root, rel)

    summary = ev["evidence/summary.json"]
    audit = ev["evidence/audit.json"]
    checks = ev["evidence/checks.json"]
    cap = ev["evidence/capacity_summary.json"]
    ident = ev["evidence/identifiability.json"]
    cons = ev["evidence/conservation.json"]
    exp = ev["evidence/exposure_summary.json"]
    me = ev["evidence/me_l2_profile.json"]
    wave = ev["evidence/wave_summary.json"]
    clus = ev["evidence/cluster_summary.json"]

    # 1. Protocol & Scope anchors
    exp_proto_sha = canonical_sha256(build_protocol_dict())
    if scope["protocol_hash"] != exp_proto_sha or summary["protocol_hash"] != exp_proto_sha or audit["protocol_hash"] != exp_proto_sha:
        _fail("PROTOCOL_HASH_MISMATCH")
    if scope["work_order"] != WORK_ORDER_ID or summary["work_order"] != WORK_ORDER_ID:
        _fail("WORK_ORDER_MISMATCH")
    if scope["required_parent_sha"] != REQUIRED_PARENT_SHA or scope["required_parent_parent_sha"] != REQUIRED_PARENT_PARENT_SHA:
        _fail("PARENT_SHA_MISMATCH")
    if scope["branch"] != BRANCH_NAME or scope["stage"] != STAGE or scope["version"] != VERSION:
        _fail("SCOPE_IDENTITY_MISMATCH")
    if summary["real_y"] != 0 or summary["scientific_tickets"] != 0 or summary["evolution_ledger_lines"] != LEDGER_FROZEN_LINES:
        _fail("SCIENTIFIC_ISOLATION_VIOLATION")
    if summary["evolution_ledger_sha256"] != LEDGER_FROZEN_SHA256:
        _fail("LEDGER_SHA_MISMATCH")
    if summary["candidate_family_size"] != CANDIDATE_FAMILY_SIZE or summary["blind_tunable_geometry_slots"] != 0:
        _fail("CANDIDATE_FAMILY_SIZE_MISMATCH")
    if summary["downstream_gates"]["step_2"] != "NOT_ISSUED" or summary["downstream_gates"]["w23_p2"] != "HARD_BLOCKED" or summary["downstream_gates"]["next"] != "NONE":
        _fail("DOWNSTREAM_GATES_VIOLATED")
    if summary["engineering_result"] not in ALLOWED_ENGINEERING_VERDICTS:
        _fail("INVALID_ENGINEERING_VERDICT")
    if summary["capacity_result"] != cap["capacity_result"] or cap["capacity_result"] not in ALLOWED_CAPACITY_VERDICTS:
        _fail("CAPACITY_VERDICT_MISMATCH")
    if summary["identifiability_result"] != ident["identifiability_result"] or ident["identifiability_result"] not in ALLOWED_IDENTIFIABILITY_VERDICTS:
        _fail("IDENTIFIABILITY_VERDICT_MISMATCH")

    # All real-outcome fields strictly NOT_MEASURED
    for doc_name, nm in (("summary", summary["not_measured_fields"]), ("capacity", cap["not_measured_fields"])):
        if set(nm.keys()) != set(NOT_MEASURED_FIELDS):
            _fail("NOT_MEASURED_KEY_SET_MISMATCH", doc_name)
        for k, v in nm.items():
            if v != "NOT_MEASURED":
                _fail("REAL_OUTCOME_MEASURED_FORBIDDEN", f"{doc_name}:{k}={v!r}")

    # 2. Evidence hashes cross-bound inside audit.json
    ev_hash_map = audit["evidence_hashes"]
    for short_name, exp_h in ev_hash_map.items():
        rel = f"evidence/{short_name}"
        if canonical_sha256(ev[rel]) != exp_h:
            _fail("AUDIT_EVIDENCE_HASH_MISMATCH", rel)
    if audit["summary_canonical_sha256"] != canonical_sha256(summary):
        _fail("AUDIT_SUMMARY_HASH_MISMATCH")

    # 3. Upstream BASE30 anchors & Exposure zero-leakage
    ub = cons["upstream_base30"]
    if (
        ub["active_segments"] != BASE30_ACTIVE_SEGMENTS
        or ub["decision_base_rows"] != BASE30_DECISION_BASE_ROWS
        or ub["native_60m_bars"] != BASE30_NATIVE_60M_BARS
        or ub["observed_bars_rows"] != BASE30_OBSERVED_BARS_ROWS
        or ub["ma_atr_parity_diffs"] != 0
        or ub["base30_me_pullback_quiet_preserved"] != BASE30_DECISION_BASE_ROWS
    ):
        _fail("UPSTREAM_BASE30_ANCHOR_MISMATCH")
    if (
        exp["direct_market_data_reads"] != 0
        or exp["post_2023_rows_read"] != 0
        or exp["t5_reads"] != 0
        or exp["gold_silver_reads"] != 0
        or exp["mt4_reads"] != 0
        or exp["handdrawn_reads"] != 0
        or exp["real_y_reads"] != 0
        or exp["volume_oi_columns_read"] != 0
        or exp["gpu_devices"] != 0
    ):
        _fail("EXPOSURE_BOUNDARY_VIOLATION")

    # 4. Private 10-table commitments exact metadata & row-count parity
    poc = audit["private_output_commitments"]
    if poc["table_count"] != 10 or set(poc["tables"].keys()) != set(PRIVATE_PARQUET_TABLES):
        _fail("PRIVATE_TABLE_SET_MISMATCH")
    lc = cons["layer_counts"]
    for tname in PRIVATE_PARQUET_TABLES:
        meta = poc["tables"][tname]
        if not REQUIRED_PARQUET_META_FIELDS.issubset(meta.keys()):
            _fail("PRIVATE_TABLE_META_INCOMPLETE", tname)
        if meta["canonicalization_version"] != PARQUET_CANONICALIZATION_VERSION:
            _fail("PRIVATE_TABLE_CANON_VER_MISMATCH", tname)
        if meta["duplicate_count"] != 0 or meta["unique_key_count"] != meta["row_count"]:
            _fail("PRIVATE_TABLE_PK_NOT_UNIQUE", tname)
        tschema = PRIVATE_TABLE_SCHEMAS[tname]
        if tuple(meta["columns"]) != tschema["columns"] or tuple(meta["primary_key"]) != tschema["primary_key"]:
            _fail("PRIVATE_TABLE_SCHEMA_MISMATCH", tname)
        if meta["row_count"] != lc[tname]:
            _fail("PRIVATE_TABLE_ROW_COUNT_CONSERVATION_MISMATCH", f"{tname}:{meta['row_count']}!={lc[tname]}")
        sb = summary["private_table_bindings"][tname]
        if sb["canonical_sha256"] != meta["canonical_sha256"] or sb["physical_file_sha256"] != meta["physical_file_sha256"]:
            _fail("SUMMARY_AUDIT_PARQUET_HASH_MISMATCH", tname)

    # 5. Exact Layer 1 / 2 / 3 / 4A / 4B algebraic conservation
    n_obs = lc["observation_trace"]
    n_l1 = lc["l1_equal_weight"]
    n_miss = lc["observation_missing_core"]
    n_sub = lc["subopportunity_index"]
    n_l4 = lc["l4_common_age4"]
    n_arm = lc["arm_replay_index"]
    n_wave = lc["wave_index"]

    if n_obs != n_l1 + n_miss:
        _fail("OBS_CORE_VALID_CONSERVATION_FAIL")
    if n_arm != n_l1:
        _fail("ARM_REPLAY_L1_CONSERVATION_FAIL")
    if n_l4 == n_arm and n_obs > n_l4:
        _fail("L4_COMMON_CONFLATED_WITH_L4_ARM")
    if not (n_obs == lc["blind_feature_matrix"] == lc["me_l2_evidence"] == lc["fold_purge_index"] == lc["cluster_index"]):
        _fail("ONE_TO_ONE_OBS_TABLE_CONSERVATION_FAIL")
    if sum(cons["obs_by_fold"].values()) != n_obs or set(cons["obs_by_fold"].keys()) != set(FOLD_NAMES):
        _fail("OBS_BY_FOLD_CONSERVATION_FAIL")
    if sum(cons["obs_by_symbol"].values()) != n_obs or set(cons["obs_by_symbol"].keys()) != set(D10_SYMBOLS):
        _fail("OBS_BY_SYMBOL_CONSERVATION_FAIL")
    if sum(cons["obs_by_age"].values()) != n_obs or set(cons["obs_by_age"].keys()) != {str(i) for i in range(1, 9)}:
        _fail("OBS_BY_AGE_CONSERVATION_FAIL")
    if sum(cons["obs_by_direction"].values()) != n_obs:
        _fail("OBS_BY_DIRECTION_CONSERVATION_FAIL")
    if sum(cons["l4_by_fold"].values()) != n_l4 or set(cons["l4_by_fold"].keys()) != set(FOLD_NAMES):
        _fail("L4_BY_FOLD_CONSERVATION_FAIL")
    if sum(cons["l4_by_symbol"].values()) != n_l4 or set(cons["l4_by_symbol"].keys()) != set(D10_SYMBOLS):
        _fail("L4_BY_SYMBOL_CONSERVATION_FAIL")
    if sum(cons["l4_by_direction"].values()) != n_l4:
        _fail("L4_BY_DIRECTION_CONSERVATION_FAIL")

    # Subopportunity exact partition
    sub_st = cons["subopp_l4_status_counts"]
    if set(sub_st.keys()) != set(SUBOPP_L4_STATUSES) or sum(sub_st.values()) != n_sub:
        _fail("SUBOPP_STATUS_PARTITION_FAIL")
    if sub_st["ACCEPTED_L4_COMMON_AGE4"] != n_l4:
        _fail("SUBOPP_L4_ACCEPTED_MISMATCH")
    if lc["age4_observations_total"] != cons["obs_by_age"]["4"]:
        _fail("AGE4_OBS_COUNT_MISMATCH")
    if n_l4 + sub_st["COMMON_COOLDOWN_REJECT"] + sub_st["REJECT_AGE4_MISSING_CORE_FEATURE"] != lc["age4_observations_total"]:
        _fail("AGE4_ATTRITION_CONSERVATION_FAIL")
    if cons["l4_common_age4_bounds"]["age_min"] != 4 or cons["l4_common_age4_bounds"]["age_max"] != 4 or cons["l4_common_age4_bounds"]["non_age4_count"] != 0:
        _fail("L4_COMMON_AGE_NOT_STRICTLY_4")
    if cons["l4_common_age4_bounds"]["cooldown_carryover_to_age5"] != 0:
        _fail("COOLDOWN_CARRYOVER_FORBIDDEN")

    # L1 equal weight sum == valid_subopportunities
    if abs(float(cons["l1_equal_weight_sum"]) - float(lc["valid_subopportunities"])) > 1e-6:
        _fail("L1_EQUAL_WEIGHT_SUM_CONSERVATION_FAIL")

    # 4-arm paired identity hashes on both L4 and L1
    for pool_k in ("l4_common_age4", "l1_equal_weight"):
        ph = cons["paired_arm_identity_hashes"][pool_k]
        if ph["all_four_arms_identical"] is not True:
            _fail("FOUR_ARM_HASH_PARITY_FALSE", pool_k)
        arms = ph["arms"]
        ref = arms["M0"]
        if (arms["M0"]["column_count"], arms["M1_unordered"]["column_count"], arms["M1_L2_01"]["column_count"], arms["M1_L2_02"]["column_count"]) != (8, 59, 63, 63):
            _fail("ARM_COLUMN_COUNT_MISMATCH", pool_k)
        for an in ("M1_unordered", "M1_L2_01", "M1_L2_02"):
            for hk in ("sample_id_sha256", "fold_id_sha256", "weight_sha256", "mask_sha256", "row_count", "valid_count"):
                if arms[an][hk] != ref[hk]:
                    _fail("FOUR_ARM_HASH_MISMATCH", f"{pool_k}:{an}:{hk}")

    # 6. Wave summary & A x B cross-tab conservation
    if wave["waves_with_at_least_one_pullback"] != n_wave or wave["subopportunities_total"] != n_sub:
        _fail("WAVE_SUMMARY_COUNT_MISMATCH")
    if sum(wave["support_state_5_obs"].values()) != n_obs or sum(wave["support_state_5_l4"].values()) != n_l4:
        _fail("SUPPORT_STATE_5_CONSERVATION_FAIL")
    if wave["support_state_5_obs"]["CORE_SEPARATED"] != 0 or wave["support_state_5_obs"]["DEEP_SEPARATED"] != 0:
        _fail("SEPARATED_BAR_EMITTED_INTO_L1_OBS")
    if wave["ab_4cell_active_bar_dir_total"] != 2 * BASE30_DECISION_BASE_ROWS:
        _fail("AB_4CELL_DENOMINATOR_MISMATCH")
    if sum(wave["ab_4cell_active_bar_dir"].values()) != wave["ab_4cell_active_bar_dir_total"]:
        _fail("AB_4CELL_SUM_MISMATCH")

    # 7. ME L2 profile conservation & zero pollution
    if me["base30_me_pullback_quiet_policy"] != BASE30_ME_PULLBACK_QUIET_DEFERRED or me["base30_me_pullback_quiet_preserved_count"] != BASE30_DECISION_BASE_ROWS or me["base30_me_pullback_quiet_modified_count"] != 0:
        _fail("BASE30_ME_PULLBACK_QUIET_TAMPERED")
    if me["zero_candidate_pollution_verified"] is not True:
        _fail("ME_ZERO_POLLUTION_FLAG_FALSE")
    if sum(me["l2_quiet_state_counts_obs"].values()) != n_obs or sum(me["l2_quiet_state_counts_l4"].values()) != n_l4:
        _fail("ME_L2_STATE_CONSERVATION_FAIL")
    c44_sum = sum(sum(row.values()) for row in me["cross_tab_4x4_l2_vs_base30_local_quiet_obs"].values())
    if c44_sum != n_obs:
        _fail("ME_4X4_CROSSTAB_CONSERVATION_FAIL")

    # 8. Capacity maturity & fold conservation
    mat_l4 = cap["l4_common_maturity_by_scope"]
    if mat_l4["overall"]["total"] != n_l4:
        _fail("CAPACITY_L4_OVERALL_MISMATCH")
    if sum(mat_l4[f]["total"] for f in FOLD_NAMES) != n_l4:
        _fail("CAPACITY_L4_5FOLD_SUM_MISMATCH")
    if sum(mat_l4[f]["total"] for f in OUTER_FOLDS) != mat_l4["outer_4y"]["total"]:
        _fail("CAPACITY_L4_OUTER4Y_SUM_MISMATCH")
    for sc in ("overall", "outer_4y") + FOLD_NAMES:
        m = mat_l4[sc]
        if not (m["total"] >= m["h4_same_contract_ok"] >= m["h8_same_contract_ok"] >= m["h12_same_contract_ok"] >= m["h16_same_contract_ok"] >= m["h20_same_contract_ok"] >= 0):
            _fail("MATURITY_HORIZON_MONOTONICITY_BROKEN", sc)
        if not (m["h8_same_contract_ok"] >= m["h8_dom_window_ok"] >= m["h12_dom_window_ok"] >= 0):
            _fail("MATURITY_DOM_VS_SAME_CONTRACT_MONOTONICITY_BROKEN", sc)

    # 9. Cluster summary exact algebraic identities (df = G - 1, 1 <= N_conc <= G, events conservation)
    expected_schemes = [sk for sk, _, _, _ in TIME_BLOCK_SCHEMES]
    for pool_k, exp_n in (("l4_common_age4", n_l4), ("all_observations", n_obs)):
        for anchor_k in ("wave_anchor", "endpoint_anchor_sensitivity"):
            blk = clus[pool_k][anchor_k]
            if blk["causal_wave_by_scope"]["overall"]["events_total"] != exp_n:
                _fail("CLUSTER_WAVE_EVENTS_MISMATCH", f"{pool_k}:{anchor_k}")
            if set(blk["schemes"].keys()) != set(expected_schemes):
                _fail("CLUSTER_SCHEMES_SET_MISMATCH", f"{pool_k}:{anchor_k}")
            for sk in expected_schemes:
                sc_map = blk["schemes"][sk]["by_scope"]
                if sc_map["overall"]["sync_block"]["events_total"] != exp_n:
                    _fail("CLUSTER_SCHEME_EVENTS_MISMATCH", f"{pool_k}:{anchor_k}:{sk}")
                for sc in ("overall", "outer_4y") + FOLD_NAMES:
                    for sub_k in ("sync_block", "symbol_x_block"):
                        st = sc_map[sc][sub_k]
                        g = st["non_empty_clusters_G"]
                        if st["nominal_df_G_minus_1"] != max(0, g - 1):
                            _fail("CLUSTER_DF_IDENTITY_BROKEN", f"{sk}:{sc}:{sub_k}")
                        dc = st["descriptive_concentration"]
                        if dc["tag"] != CONCENTRATION_TAG or dc["disclaimer"] != CONCENTRATION_DISCLAIMER:
                            _fail("CLUSTER_CONCENTRATION_DISCLAIMER_TAMPERED", f"{sk}:{sc}:{sub_k}")
                        nc = dc["N_concentration"]
                        if g > 0 and (nc is None or nc < 1.0 - 1e-6 or nc > float(g) + 1e-6):
                            _fail("CLUSTER_N_CONC_BOUNDS_BROKEN", f"{sk}:{sc}:{sub_k}:{nc}/{g}")

    # 10. Identifiability verdict consistency with reported numbers
    id_l4 = ident["l4_common_age4"]
    recomputed_fail = False
    for wname in ident["window_order"]:
        if wname == "overall_2016_2023":
            continue
        wrow = id_l4["by_window"][wname]
        is_tr = bool(wrow["is_expanding_train"])
        for slot_id in ("L2-01", "L2-02"):
            sl = wrow["slots"][slot_id]
            ok = (
                sl["residual_rank"] >= IDENT_MIN_RESIDUAL_RANK
                and sl["nonconstant_residual_columns"] >= IDENT_MIN_NONCONST_RESIDUAL_COLS
                and sl["order_active_endpoints"] >= IDENT_MIN_ORDER_ACTIVE_ENDPOINTS_FOLD
                and (is_tr or sl["order_active_share"] >= IDENT_MIN_ORDER_ACTIVE_SHARE_AGE4)
            )
            if ok != sl["gate_pass"]:
                _fail("IDENTIFIABILITY_GATE_PASS_MISMATCH", f"{wname}:{slot_id}")
            if not ok:
                recomputed_fail = True
    exp_id_verdict = "HOLD_IDENTIFIABILITY" if recomputed_fail else "PASS_IDENTIFIABILITY"
    if ident["identifiability_result"] != exp_id_verdict:
        _fail("IDENTIFIABILITY_VERDICT_INCONSISTENT", f"{ident['identifiability_result']}!={exp_id_verdict}")

    # 11. Checks & Summary key_counts parity
    if checks["all_passed"] is not True or checks["passed_count"] != checks["total_count"] or checks["total_count"] != len(MANDATORY_CHECK_IDS):
        _fail("CHECKS_NOT_ALL_PASSED")
    if tuple(c["check_id"] for c in checks["checks"]) != MANDATORY_CHECK_IDS:
        _fail("CHECKS_ID_LIST_MISMATCH")
    if summary["key_counts"]["l4_common_age4"] != n_l4 or summary["key_counts"]["observation_trace"] != n_obs or summary["key_counts"]["wave_index"] != n_wave or summary["key_counts"]["subopportunity_index"] != n_sub:
        _fail("SUMMARY_KEY_COUNTS_MISMATCH")

    # 12. Deterministic REPORT.md exact byte parity
    expected_report = render_report_markdown(
        scope=scope,
        summary=summary,
        audit=audit,
        checks=checks,
        capacity=cap,
        identifiability=ident,
        conservation=cons,
        exposure=exp,
        me_profile=me,
        wave_summary=wave,
        cluster_summary=clus,
        cal_if=contracts["contract/CALIBRATION_INTERFACE.json"],
    )
    actual_report = (card_root / "REPORT.md").read_text(encoding="utf-8")
    if actual_report != expected_report:
        _fail("REPORT_MD_RENDER_MISMATCH")

    return ev


def _run_live_synthetic_self_checks() -> Dict[str, Any]:
    """Pure-stdlib live mathematical self-checks run on every --public replay."""
    # 1. Exact m! parity on m=4
    pb4 = [
        (-0.5, -0.4, 0.1, 0.3, 0.2, -0.2, -0.6, 0.3),
        (0.3, -0.1, 0.2, 0.3, 0.2, 0.0, 0.1, 0.3),
        (0.7, 0.4, 0.3, 0.4, 0.3, 0.2, 0.5, 0.35),
        (0.2, 0.2, 0.2, 0.3, 0.2, 0.1, -0.1, 0.3),
    ]
    zt = (0.9, 0.6, 0.3, 0.4, 0.3, 0.3, 0.6, 0.4)
    t_ana, st = compute_order_features_t01_t08(pb4, zt)
    t_bf = compute_order_features_bruteforce_m_factorial(pb4, zt)
    if st != "EXACT_CONDITIONAL_PERMUTATION_CENTERED":
        _fail("SYNTH_PERM_STATUS_FAIL")
    for col in ALL_ORDER_COLUMNS_8:
        if abs(t_ana[col] - t_bf[col]) >= 1e-12:
            _fail("SYNTH_PERM_PARITY_FAIL", col)

    # 2. M1_unordered bit-exact permutation invariance
    z_pre = [(0.4, 0.3, 0.2, 0.3, 0.2, 0.1, 0.1, 0.2)] * 3
    f1, ok1, _ = compute_m1_unordered_from_z_window(
        m0_vals={c: 0.5 for c in M0_COLUMNS}, z_prev7=z_pre + pb4, z_now=zt,
        pi_core_bounded=0.2, pi_fan_bounded=0.1,
    )
    f2, ok2, _ = compute_m1_unordered_from_z_window(
        m0_vals={c: 0.5 for c in M0_COLUMNS}, z_prev7=z_pre + list(reversed(pb4)), z_now=zt,
        pi_core_bounded=0.2, pi_fan_bounded=0.1,
    )
    if not (ok1 and ok2) or any(f1[c] != f2[c] for c in M1_UNORDERED_COLUMNS):
        _fail("SYNTH_UNORDERED_INVARIANCE_FAIL")

    # 3. Additive mirror exactness on Z vector
    tk = 10000
    c_int = [(5000 + i * 3 + (i % 4)) * tk for i in range(75)]
    h_int = [x + 2 * tk for x in c_int]
    l_int = [x - 2 * tk for x in c_int]
    mo, mh, ml, mc = additive_mirror_ohlc_int(c_int, h_int, l_int, c_int, max(h_int) + 1000 * tk)
    b1 = compute_segment_base_series(o_int=c_int, h_int=h_int, l_int=l_int, c_int=c_int, valid_ohlc=[True] * 75, gap_break=[False] * 75)
    b2 = compute_segment_base_series(o_int=mo, h_int=mh, l_int=ml, c_int=mc, valid_ohlc=[True] * 75, gap_break=[False] * 75)
    z1 = compute_z_vector(b1, 70, 1)
    z2 = compute_z_vector(b2, 70, -1)
    if z1 is None or z2 is None or any(abs(a - b) >= 1e-12 for a, b in zip(z1, z2)):
        _fail("SYNTH_MIRROR_Z_FAIL")

    # 4. Alarm replay & paired lead check
    thr = estimate_train_quantile_threshold([0.1 * i for i in range(1, 11)], q=0.20)
    idx_rows = [
        {"sample_id": "x1", "subopportunity_id": "u1", "symbol": "CZCE.OI", "symbol_decision_bar_idx": 10, "close_ts": 10, "pullback_age": 2},
        {"sample_id": "x2", "subopportunity_id": "u1", "symbol": "CZCE.OI", "symbol_decision_bar_idx": 13, "close_ts": 20, "pullback_age": 5},
    ]
    rm = replay_arm_alarms(arm_index_rows=idx_rows, scores_by_sample_id={"x1": 0.9, "x2": 0.1}, threshold=thr)
    rb = replay_arm_alarms(arm_index_rows=idx_rows, scores_by_sample_id={"x1": 0.1, "x2": 0.9}, threshold=thr)
    ld = compute_paired_lead_on_subopportunities(m1_replay=rm, base_replay=rb)
    if ld["both_triggered_mean_lead_bars"] != 3.0 or ld["one_sided_fabricated_as_zero"] is not False:
        _fail("SYNTH_ALARM_REPLAY_FAIL")

    return {"perm_m4_ok": True, "unordered_bit_exact_ok": True, "mirror_z_ok": True, "alarm_replay_ok": True}


def run_public_verification(card_root: Path, *, check_zip_if_present: bool = True) -> Dict[str, Any]:
    sroot = card_root.resolve()
    guard = SandboxAuditGuard(sandbox_root=sroot, local=False, block_private_in_sandbox=True)
    if guard.repo is not None:
        _fail("OFFLINE_GUARD_REPO_NOT_NONE")

    with guard.activate(stage="offline_verify"):
        # Sentinel tests (must all be denied cleanly without leaving unexpected denials)
        with guard.sentinel_context():
            sentinel_hits = 0
            for fn in (
                lambda: open(sroot / "market-data/tq-pro-archive/x.parquet", "rb"),
                lambda: open(sroot / "private_local/PROTOCOL.json", "rb"),
                lambda: open(str(sroot / "../escape.txt"), "rb"),
                lambda: socket.getaddrinfo("localhost", 80),
            ):
                try:
                    fn()
                except SandboxViolationError:
                    sentinel_hits += 1
            if sentinel_hits != 4:
                _fail("SENTINEL_DENIAL_COUNT_MISMATCH", str(sentinel_hits))

        # 1. Public file whitelist & privacy scan + ARTIFACT_MANIFEST.json parity
        manifest = _load_canonical(sroot, "ARTIFACT_MANIFEST.json")
        rebuilt_manifest = build_artifact_manifest(sroot)
        if canonical_sha256(manifest) != canonical_sha256(rebuilt_manifest):
            _fail("ARTIFACT_MANIFEST_MISMATCH")

        # Ensure all required public files exist
        listed = {e["path"] for e in manifest["files"]}
        required_now = (CONTRACT_PUBLIC_FILES | EVIDENCE_PUBLIC_FILES | {".gitignore", "SCOPE.json", "REPORT.md", "commands.txt", "verify.py"})
        missing = required_now - listed
        if missing:
            _fail("MISSING_PUBLIC_PACKAGE_FILES", str(sorted(missing)))

        # 2. Strict ZIP verification if present
        zip_path = sroot / f"{WORK_ORDER_ID}_REVIEW.zip"
        zip_verified = False
        if check_zip_if_present and zip_path.is_file():
            try:
                verify_zip_bytes_strict(zip_path.read_bytes(), expected_manifest=manifest, card_root=sroot)
                zip_verified = True
            except Exception as exc:
                _fail("REVIEW_ZIP_VERIFICATION_FAILED", str(exc))

        # 3. AST isolation checks
        _check_ast_isolation(sroot)

        # 4. Contracts & SCOPE & Evidence algebraic conservation
        scope = _load_canonical(sroot, "SCOPE.json")
        contracts = _verify_contracts(sroot)
        _verify_evidence_conservation(sroot, scope, contracts)

        # 5. Live synthetic pure-stdlib checks
        synth = _run_live_synthetic_self_checks()

    gs = guard.summary()
    if gs["unexpected_denials_count"] != 0:
        _fail("UNEXPECTED_GUARD_DENIALS", str(gs["unexpected_denials"]))
    return {
        "all_passed": True,
        "work_order": WORK_ORDER_ID,
        "manifest_file_count": manifest["file_count"],
        "zip_verified": zip_verified,
        "guard_repo_is_none": gs["repo_is_none"],
        "sentinel_denials": gs["expected_sentinel_denials"],
        "synthetic_checks": synth,
    }


def _resign_copy(tmp_card: Path, *, also_rerender_report: bool = False) -> None:
    """Helper simulating a malicious attacker who re-renders REPORT.md and re-signs ARTIFACT_MANIFEST.json."""
    if also_rerender_report:
        scope = json.loads((tmp_card / "SCOPE.json").read_text(encoding="utf-8"))
        cal_if = json.loads((tmp_card / "contract/CALIBRATION_INTERFACE.json").read_text(encoding="utf-8"))
        ev = {
            rel: json.loads((tmp_card / rel).read_text(encoding="utf-8"))
            for rel in EVIDENCE_PUBLIC_FILES
        }
        rep = render_report_markdown(
            scope=scope,
            summary=ev["evidence/summary.json"],
            audit=ev["evidence/audit.json"],
            checks=ev["evidence/checks.json"],
            capacity=ev["evidence/capacity_summary.json"],
            identifiability=ev["evidence/identifiability.json"],
            conservation=ev["evidence/conservation.json"],
            exposure=ev["evidence/exposure_summary.json"],
            me_profile=ev["evidence/me_l2_profile.json"],
            wave_summary=ev["evidence/wave_summary.json"],
            cluster_summary=ev["evidence/cluster_summary.json"],
            cal_if=cal_if,
        )
        (tmp_card / "REPORT.md").write_text(rep, encoding="utf-8")
    manifest = build_artifact_manifest(tmp_card)
    write_canonical_json(tmp_card / "ARTIFACT_MANIFEST.json", manifest)


def _copy_public_tree(src_root: Path, dst_root: Path) -> None:
    rels = collect_public_package_files(src_root) + ["ARTIFACT_MANIFEST.json"]
    for rel in rels:
        sp = src_root / rel
        dp = dst_root / rel
        dp.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(sp, dp)


def _mutate_json(path: Path, fn: Callable[[Dict[str, Any]], None]) -> None:
    doc = json.loads(path.read_text(encoding="utf-8"))
    fn(doc)
    write_canonical_json(path, doc)


def run_tamper_tests(card_root: Path) -> Dict[str, Any]:
    """Run all §11.2 mandatory semantic, resign, and ZIP anti-tamper attacks in isolated /tmp copies."""
    sroot = card_root.resolve()
    attacks: List[Tuple[str, Callable[[Path], None]]] = []

    def _atk_01_mutate_count_and_resign(d: Path) -> None:
        _mutate_json(d / "evidence/summary.json", lambda x: x["key_counts"].__setitem__("l4_common_age4", x["key_counts"]["l4_common_age4"] + 1))
        _resign_copy(d, also_rerender_report=True)

    def _atk_02_mutate_m_to_3_and_resign(d: Path) -> None:
        _mutate_json(d / "contract/CANDIDATE_REGISTRY.json", lambda x: x.__setitem__("candidate_family_size", 3))
        _resign_copy(d, also_rerender_report=True)

    def _atk_03_delete_fold_and_resign(d: Path) -> None:
        _mutate_json(d / "evidence/conservation.json", lambda x: x["l4_by_fold"].pop("val_2023"))
        _resign_copy(d, also_rerender_report=False)

    def _atk_04_change_anchor_age_4_to_1(d: Path) -> None:
        _mutate_json(d / "contract/POOL_CONTRACT.json", lambda x: x["wave_and_pullback_rules"].__setitem__("common_anchor_age", 1))
        _resign_copy(d, also_rerender_report=True)

    def _atk_05_l4_arm_as_l4_common(d: Path) -> None:
        _mutate_json(d / "contract/ALARM_CONTRACT.json", lambda x: x["common_scoring_set"].__setitem__("table", "arm_replay_index"))
        _resign_copy(d, also_rerender_report=True)

    def _atk_06_smuggle_static_into_t_cols(d: Path) -> None:
        _mutate_json(
            d / "contract/FEATURE_SCHEMA.json",
            lambda x: x["slot_l2_01_columns"].__setitem__(0, "fast_recovered_core_intact_static"),
        )
        _resign_copy(d, also_rerender_report=True)

    def _atk_07_smuggle_sync30d_into_5d_max_k(d: Path) -> None:
        _mutate_json(
            d / "contract/CALIBRATION_INTERFACE.json",
            lambda x: x["primary_internal_variance_triplet"].append("sync_calendar_30d"),
        )
        _resign_copy(d, also_rerender_report=True)

    def _atk_08_tamper_wilson_126_1874_1636(d: Path) -> None:
        _mutate_json(d / "contract/CALIBRATION_INTERFACE.json", lambda x: x.__setitem__("fwer_pass_max", 130))
        _resign_copy(d, also_rerender_report=True)

    def _atk_09_real_y_nonzero_and_resign(d: Path) -> None:
        _mutate_json(d / "evidence/summary.json", lambda x: x.__setitem__("real_y", 1))
        _resign_copy(d, also_rerender_report=True)

    def _atk_10_real_auc_measured_and_resign(d: Path) -> None:
        _mutate_json(d / "evidence/capacity_summary.json", lambda x: x["not_measured_fields"].__setitem__("real_auc", 0.55))
        _resign_copy(d, also_rerender_report=True)

    def _atk_11_report_tamper_without_evidence(d: Path) -> None:
        p = d / "REPORT.md"
        p.write_text(p.read_text(encoding="utf-8") + "\nInjected narrative claim.\n", encoding="utf-8")
        _resign_copy(d, also_rerender_report=False)

    def _atk_12_break_manifest_hash(d: Path) -> None:
        p = d / "evidence/checks.json"
        p.write_text(p.read_text(encoding="utf-8") + " ", encoding="utf-8")

    def _atk_13_unwhitelisted_parquet_file_in_tree(d: Path) -> None:
        (d / "leaked.parquet").write_bytes(b"PAR1fake")

    def _atk_14_host_path_leak_in_report(d: Path) -> None:
        p = d / "REPORT.md"
        p.write_text(p.read_text(encoding="utf-8") + "\n/" + "Users" + "/alice/secret\n", encoding="utf-8")

    def _atk_15_zip_path_traversal(d: Path) -> None:
        zp = d / f"{WORK_ORDER_ID}_REVIEW.zip"
        with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("../evil.txt", b"boom")

    def _atk_16_zip_duplicate_member(d: Path) -> None:
        zp = d / f"{WORK_ORDER_ID}_REVIEW.zip"
        with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("SCOPE.json", (d / "SCOPE.json").read_bytes())
            zf.writestr("SCOPE.json", (d / "SCOPE.json").read_bytes())

    def _atk_17_zip_symlink_member(d: Path) -> None:
        zp = d / f"{WORK_ORDER_ID}_REVIEW.zip"
        with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zi = zipfile.ZipInfo("SCOPE.json")
            zi.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(zi, b"/etc/passwd")

    def _atk_18_zip_private_member_and_postamble(d: Path) -> None:
        zp = d / f"{WORK_ORDER_ID}_REVIEW.zip"
        with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("private_local/tables/l4_common_age4.parquet", b"PAR1")
        with zp.open("ab") as f:
            f.write(b"TRAILING_POLYGLOT")

    def _atk_19_full_audit_and_manifest_resign_conservation_drift(d: Path) -> None:
        # Even if attacker updates summary.json, audit.json hashes, REPORT.md, AND ARTIFACT_MANIFEST.json,
        # cross-file algebraic conservation with conservation.json MUST block!
        _mutate_json(d / "evidence/summary.json", lambda x: x["key_counts"].__setitem__("l4_common_age4", x["key_counts"]["l4_common_age4"] + 5))
        new_sum_sha = canonical_sha256(json.loads((d / "evidence/summary.json").read_text(encoding="utf-8")))
        def _upd_audit(a: Dict[str, Any]) -> None:
            a["summary_canonical_sha256"] = new_sum_sha
            a["evidence_hashes"]["summary.json"] = new_sum_sha
        _mutate_json(d / "evidence/audit.json", _upd_audit)
        _resign_copy(d, also_rerender_report=True)

    attacks = [
        ("ATK01_MUTATE_COUNT_RESIGN", _atk_01_mutate_count_and_resign),
        ("ATK02_MUTATE_M_TO_3_RESIGN", _atk_02_mutate_m_to_3_and_resign),
        ("ATK03_DELETE_FOLD_RESIGN", _atk_03_delete_fold_and_resign),
        ("ATK04_ANCHOR_AGE_4_TO_1_RESIGN", _atk_04_change_anchor_age_4_to_1),
        ("ATK05_L4_ARM_AS_L4_COMMON_RESIGN", _atk_05_l4_arm_as_l4_common),
        ("ATK06_STATIC_IN_T_COLS_RESIGN", _atk_06_smuggle_static_into_t_cols),
        ("ATK07_SYNC30D_IN_5D_MAX_K_RESIGN", _atk_07_smuggle_sync30d_into_5d_max_k),
        ("ATK08_TAMPER_WILSON_GATES_RESIGN", _atk_08_tamper_wilson_126_1874_1636),
        ("ATK09_REAL_Y_NONZERO_RESIGN", _atk_09_real_y_nonzero_and_resign),
        ("ATK10_REAL_AUC_MEASURED_RESIGN", _atk_10_real_auc_measured_and_resign),
        ("ATK11_REPORT_SEMANTIC_DRIFT_RESIGN", _atk_11_report_tamper_without_evidence),
        ("ATK12_BROKEN_MANIFEST_HASH", _atk_12_break_manifest_hash),
        ("ATK13_UNWHITELISTED_PARQUET", _atk_13_unwhitelisted_parquet_file_in_tree),
        ("ATK14_HOST_PATH_LEAK", _atk_14_host_path_leak_in_report),
        ("ATK15_ZIP_PATH_TRAVERSAL", _atk_15_zip_path_traversal),
        ("ATK16_ZIP_DUPLICATE_MEMBER", _atk_16_zip_duplicate_member),
        ("ATK17_ZIP_SYMLINK_MEMBER", _atk_17_zip_symlink_member),
        ("ATK18_ZIP_PRIVATE_AND_POSTAMBLE", _atk_18_zip_private_member_and_postamble),
        ("ATK19_FULL_AUDIT_RESIGN_CONSERVATION_DRIFT", _atk_19_full_audit_and_manifest_resign_conservation_drift),
    ]

    blocked = 0
    details: List[Dict[str, Any]] = []
    for name, mut_fn in attacks:
        with tempfile.TemporaryDirectory(prefix="d13_l2_tamper_") as td:
            dst = Path(td) / "card"
            _copy_public_tree(sroot, dst)
            mut_fn(dst)
            caught = False
            err_msg = ""
            try:
                run_public_verification(dst, check_zip_if_present=True)
            except (VerifyFailure, ValueError, CanonicalError, SandboxViolationError, zipfile.BadZipFile) as exc:
                caught = True
                err_msg = str(exc)
            if not caught:
                _fail("TAMPER_ATTACK_NOT_BLOCKED", name)
            blocked += 1
            details.append({"attack": name, "blocked": True, "error": err_msg[:120]})

    return {"all_blocked": blocked == len(attacks), "blocked_count": blocked, "total_attacks": len(attacks), "details": details}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=f"Pure-stdlib offline verifier for {WORK_ORDER_ID}")
    ap.add_argument("--public", action="store_true", help="Run full offline public verification")
    ap.add_argument("--tamper-test", action="store_true", help="Run semantic + resign + ZIP tamper tests")
    args = ap.parse_args(argv)
    if not (args.public or args.tamper_test):
        ap.error("Specify --public and/or --tamper-test")

    out: Dict[str, Any] = {}
    if args.public:
        out["public"] = run_public_verification(_ROOT)
    if args.tamper_test:
        out["tamper_test"] = run_tamper_tests(_ROOT)
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
