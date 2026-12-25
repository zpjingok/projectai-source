"""Frozen contract constants, upstream hashes, and 76-slot registry for D13-L2-CAL30-02-CLOSEOUT V1.0."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

WORK_ORDER_ID = "D13-L2-CAL30-02-CLOSEOUT"
VERSION = "V1.0"
STATUS_TAG = "ISSUED_SINGLE_CARD_EXECUTION"
EXECUTION_MODE = "EXISTING_SYNTHETIC_EVIDENCE_ONLY"
WORKSPACE_REL = "work/evo_d13_l2_cal30_closeout_v1/"

BRANCH_NAME = "codex/stop-r2p1-closure-archive"
REQUIRED_PARENT_SHA = "dc19c278fe41f8d9b4de9c7c15e788ff904e8710"
UPSTREAM_CAL30_V2_SHA = "dc19c278fe41f8d9b4de9c7c15e788ff904e8710"
UPSTREAM_CAL30_V1_SHA = "b680affc439be91589f14c59332125cd77e6ca86"
UPSTREAM_POOL30_SHA = "62f38b71a84b923383ae3490d700ceeaf7048885"
UPSTREAM_BASE30_SHA = "793570cac9fa92edc8080dc7888913a70034a4e0"
GOVERNANCE_D13_SHA = "33cc5e0680829b9f6b587690ad78e023f7e94f4e"

UPSTREAM_V2_PROTOCOL_HASH = "0b651312f94c6a2dba56da1618b43b7cc9a2787b347c30a3adfec2ecbc5b79a4"
UPSTREAM_V2_LOCK_HEAD_SHA256 = "a15e3a1cf9d53e80ca18ceb1c5998f6b29b3ff5d0b02c009449e9cb1fff8567e"
GENESIS_PREV_SHA256 = "0" * 64

# Frozen SHA-256 anchors for upstream & protected repository files
UPSTREAM_PUBLIC_FILE_ANCHORS: Dict[str, str] = {
    "NOW.md": "c3c0d527c6026aa6c784c1dc9ed1a8e19bad73a89b78417ced4edacddf4cfc31",
    "runs/evolution_ledger.jsonl": "00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91",
    "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md": "40f61cc11bc8b7db45834b541eea2fb324bdde01b93566ae392cab1d34407447",
    "scripts/check_d121_public_whitelist.py": "d4577cb5c01e5b5d09731784f99d27d0f338ec9c67707eb8232b33154233ab69",
    "work/evo_d13_g0_base30_v1/DELIVERY.json": "75bddac2a191a7da8b4797de00dad4993883afd6f1a7df735bc37ac24a70ab87",
    "work/evo_d13_l2_pool30_v1/DELIVERY.json": "5caadd6bfcca453e296c7ea22f363085fa757b300904573d0c5644ecdd4b43f3",
    "work/evo_d13_l2_cal30_v1/DELIVERY.json": "39c17b698facddfc7638778cfe174ab6f77383068a52edf78a5b77d988ffdacf",
    "work/evo_d13_l2_cal30_v2/REPORT.md": "bcf0b6e3299c8501722f51dd53164e7b7504fc73c2b112d38883f41c9ca1382e",
    "work/evo_d13_l2_cal30_v2/SCOPE.json": "db2acae00d5cc80be8e5c5bf7505667816ba32118409fa1dea257e67c444d17a",
    "work/evo_d13_l2_cal30_v2/ARTIFACT_MANIFEST.json": "e0888ec4588ab5c49b78948fd57c9ac1a385a5e9ae0e6cca8907fa7e213d3c5e",
    "work/evo_d13_l2_cal30_v2/DELIVERY.json": "8d8af538068155e7e9ce33a33270fb92066cd17f86eaced9667c2c7eb415add7",
    "work/evo_d13_l2_cal30_v2/REDTEAM_PRIOR_SEAL.json": "894981b7d6995ae157f322b2bf5c0bebb61be2fe2ec5fdbdb63c01d98892b4e9",
    "work/evo_d13_l2_cal30_v2/INDEPENDENT_REVIEW_LOCAL.md": "9b7a8a2c969190f8c1cc3223e931cec517c7e1abb367bd5ff1d6cabdd6df2901",
    "work/evo_d13_l2_cal30_v2/D13-L2-CAL30-02_REVIEW.zip": "7df60e67b5d2626eb5d18b8f774f9f201877645d4cfec1ff9f5d54725fbe4d45",
}

NOW_MD_LINES = 21
NOW_MD_BYTES = 4716
LEDGER_FROZEN_LINES = 345

# Zero-reexecution & resource contract (§0)
ZERO_REEXECUTION_LOCKS: Dict[str, int] = {
    "new_simulation_replicates": 0,
    "new_dgp_runs": 0,
    "new_bootstrap_runs": 0,
    "new_model_fits": 0,
    "new_seed_consumption": 0,
    "formal_lock_consumption": 0,
    "real_y": 0,
    "scientific_tickets": 0,
    "max_subagent_count": 0,
    "max_subagent_rounds": 0,
    "subagent_count": 0,
    "subagent_rounds": 0,
    "gpu_devices": 0,
}

RESOURCE_CAPS: Dict[str, Any] = {
    "cpu_parallel_max": 1,
    "ram_peak_gib_max": 2.0,
    "target_wall_minutes": 10.0,
    "gpu_devices": 0,
}

FROZEN_DOWNSTREAM_GATES: Dict[str, str] = {
    "step_3": "NOT_ISSUED",
    "w23_p1": "CALIBRATION_FAIL",
    "w23_p2": "HARD_BLOCKED",
    "cal30_v1": "CALIBRATION_FAIL",
    "cal30_v2": "CALIBRATION_FAIL",
    "scientific_applicability_review": "PENDING",
    "next": "NONE",
}

# 5-level evidence provenance taxonomy (§3.2)
EVIDENCE_LEVELS: Tuple[str, ...] = (
    "ORIGINAL_FORMAL_HASH_BOUND",
    "ORIGINAL_PUBLIC_EVIDENCE_BOUND",
    "PRIVATE_EXISTING_AGGREGATE_RECONCILED",
    "CLOSEOUT_NEWLY_SEALED",
    "NOT_RECONSTRUCTIBLE_FROM_EXISTING_AGGREGATES",
)

# 5-level MDE grading taxonomy (§6.2)
MDE_EVIDENCE_GRADES: Tuple[str, ...] = (
    "DIRECT_FORMAL_MEASUREMENT",
    "DIRECT_DEV_DIAGNOSTIC",
    "NORMAL_APPROXIMATION",
    "BASE_RATE_SCALING_ESTIMATE",
    "UNMEASURED",
)

# V2 formal environments (27 base, 11 base-rate stress, 76 total slots)
FORMAL_ENV_IDS: Tuple[str, ...] = (
    "N01", "N02", "N03", "N04", "N05A", "N05B", "N06", "N07", "N08", "N08B",
    "N09", "N10", "N11", "N12", "N13", "N14", "N14B", "N15", "N16", "N17", "N18",
    "P01", "P02", "P03", "P04", "P05", "P06",
)

BASE_RATE_STRESS_ENV_IDS: Tuple[str, ...] = (
    "N04", "N05A", "N09", "N10", "N11", "N12", "N13", "P01", "P02", "P05", "P06",
)

SYNC_SCHEMES: Tuple[str, ...] = ("calendar_5d", "calendar_10d", "calendar_30d")

GATE_NAMES: Tuple[str, ...] = (
    "G0_SUPPORT",
    "G1_NOMINAL_HOLM",
    "G2_EFFECT_DELTA",
    "G3_SLOT_SIM_LCB025",
    "G4_BRIER",
    "G5_YEARLY",
    "G6_WITHIN",
    "G7_LOSO",
)

# Exact mapping between public domain names and V2 disk naming (§3.1 disk-naming lock)
# Suite order matches V2 execution order: 27 FORMAL + 27 CONFIRM_5D + 11 BR020 + 11 BR050 = 76
SUITE_SPECS: Tuple[Dict[str, Any], ...] = (
    {
        "public_suite": "FORMAL",
        "lock_domain": "FORMAL",
        "slot_key_prefix": "FORMAL",
        "disk_prefix": "FORMAL",
        "target_base_rate": 0.35,
        "env_ids": FORMAL_ENV_IDS,
        "sync_schemes_in_public": SYNC_SCHEMES,
    },
    {
        "public_suite": "CONFIRM_5D",
        "lock_domain": "CONFIRM_5D",
        "slot_key_prefix": "CONFIRM",
        "disk_prefix": "CONFIRM",
        "target_base_rate": 0.35,
        "env_ids": FORMAL_ENV_IDS,
        "sync_schemes_in_public": ("calendar_5d",),
    },
    {
        "public_suite": "BR020",
        "lock_domain": "BR020",
        "slot_key_prefix": "BR020",
        "disk_prefix": "BR020",
        "target_base_rate": 0.20,
        "env_ids": BASE_RATE_STRESS_ENV_IDS,
        "sync_schemes_in_public": SYNC_SCHEMES,
    },
    {
        "public_suite": "BR050",
        "lock_domain": "BR050",
        "slot_key_prefix": "BR050",
        "disk_prefix": "BR050",
        "target_base_rate": 0.50,
        "env_ids": BASE_RATE_STRESS_ENV_IDS,
        "sync_schemes_in_public": SYNC_SCHEMES,
    },
)

# Exact V2 environment metadata for independent bottom-up evaluation
FORMAL_ENV_SPECS: Dict[str, Dict[str, Any]] = {
    "N01":  {"is_e2e": True,  "category": "NULL",                 "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "DOUBLE_ZERO",  "check_coverage": True},
    "N02":  {"is_e2e": True,  "category": "NULL",                 "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "DOUBLE_ZERO",  "check_coverage": True},
    "N03":  {"is_e2e": True,  "category": "NULL",                 "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "Y_ZERO_ONLY",  "check_coverage": True},
    "N04":  {"is_e2e": True,  "category": "BOUNDARY_NULL",        "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "Y_ZERO_ONLY",  "check_coverage": True},
    "N05A": {"is_e2e": True,  "category": "BOUNDARY_NULL",        "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "Y_ZERO_ONLY",  "check_coverage": True},
    "N05B": {"is_e2e": False, "category": "ENGINE_BOUNDARY_ONLY", "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "X_ZERO_ONLY",  "check_coverage": True},
    "N06":  {"is_e2e": True,  "category": "BOUNDARY_NULL",        "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "NONE",         "check_coverage": True},
    "N07":  {"is_e2e": True,  "category": "BOUNDARY_NULL",        "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "NONE",         "check_coverage": True},
    "N08":  {"is_e2e": True,  "category": "NULL",                 "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "Y_ZERO_ONLY",  "check_coverage": True},
    "N08B": {"is_e2e": True,  "category": "NULL",                 "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "DOUBLE_ZERO",  "check_coverage": True},
    "N09":  {"is_e2e": True,  "category": "DEPENDENCE_NULL",      "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "DOUBLE_ZERO",  "check_coverage": True},
    "N10":  {"is_e2e": True,  "category": "DEPENDENCE_NULL",      "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "DOUBLE_ZERO",  "check_coverage": True},
    "N11":  {"is_e2e": True,  "category": "DEPENDENCE_NULL",      "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "DOUBLE_ZERO",  "check_coverage": True},
    "N12":  {"is_e2e": True,  "category": "DEPENDENCE_NULL",      "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "DOUBLE_ZERO",  "check_coverage": True},
    "N13":  {"is_e2e": True,  "category": "DEPENDENCE_NULL",      "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "Y_ZERO_ONLY",  "check_coverage": True},
    "N14":  {"is_e2e": True,  "category": "PARTIAL_NULL",         "fwer_mode": "SLOT2_ONLY", "power_mode": "NONE",              "bias_mode": "SLOT2_Y_ZERO", "check_coverage": True},
    "N14B": {"is_e2e": True,  "category": "PARTIAL_NULL",         "fwer_mode": "SLOT1_ONLY", "power_mode": "NONE",              "bias_mode": "SLOT1_Y_ZERO", "check_coverage": True},
    "N15":  {"is_e2e": True,  "category": "NULL",                 "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "Y_ZERO_ONLY",  "check_coverage": True},
    "N16":  {"is_e2e": True,  "category": "NULL",                 "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "Y_ZERO_ONLY",  "check_coverage": True},
    "N17":  {"is_e2e": True,  "category": "NULL",                 "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "DOUBLE_ZERO",  "check_coverage": True},
    "N18":  {"is_e2e": True,  "category": "NULL",                 "fwer_mode": "FAMILY",     "power_mode": "NONE",              "bias_mode": "Y_ZERO_ONLY",  "check_coverage": True},
    "P01":  {"is_e2e": True,  "category": "POSITIVE",             "fwer_mode": "NONE",       "power_mode": "NOMINAL_BOTH",      "bias_mode": "NONE",         "check_coverage": True},
    "P02":  {"is_e2e": True,  "category": "POSITIVE",             "fwer_mode": "NONE",       "power_mode": "FULL_G1_BOTH",      "bias_mode": "NONE",         "check_coverage": True},
    "P03":  {"is_e2e": True,  "category": "POSITIVE",             "fwer_mode": "NONE",       "power_mode": "ASYM_S1_FULL_S2_NOM", "bias_mode": "NONE",       "check_coverage": True},
    "P04":  {"is_e2e": True,  "category": "POSITIVE",             "fwer_mode": "NONE",       "power_mode": "ASYM_S1_NOM_S2_FULL", "bias_mode": "NONE",       "check_coverage": True},
    "P05":  {"is_e2e": True,  "category": "POSITIVE_STRESS",      "fwer_mode": "NONE",       "power_mode": "NOMINAL_BOTH",      "bias_mode": "NONE",         "check_coverage": True},
    "P06":  {"is_e2e": True,  "category": "POSITIVE_STRESS",      "fwer_mode": "NONE",       "power_mode": "FULL_G1_BOTH",      "bias_mode": "NONE",         "check_coverage": True},
}

EVIDENCE_PUBLIC_FILES: Tuple[str, ...] = (
    "evidence/upstream_binding.json",
    "evidence/original_hash_coverage.json",
    "evidence/formal_waterfall_reconciliation.json",
    "evidence/support_probability.json",
    "evidence/support_conditional_power.json",
    "evidence/conditional_safety_bounds.json",
    "evidence/pooled_precision_diagnostic.json",
    "evidence/base_rate_power_profile.json",
    "evidence/mde_evidence_grading.json",
    "evidence/long_block_sensitivity.json",
    "evidence/parent_contract_gap_matrix.json",
    "evidence/zero_reexecution_audit.json",
    "evidence/tamper_test_summary.json",
    "evidence/summary.json",
)

SRC_PUBLIC_FILES: Tuple[str, ...] = (
    "src/__init__.py",
    "src/bounds.py",
    "src/bundle.py",
    "src/canonical.py",
    "src/constants.py",
    "src/guard.py",
    "src/render.py",
    "src/wilson.py",
)

TESTS_PUBLIC_FILES: Tuple[str, ...] = (
    "tests/__init__.py",
    "tests/test_closeout_v1.py",
)

ROOT_MANIFEST_FILES: Tuple[str, ...] = (
    ".gitignore",
    "REPORT.md",
    "SCOPE.json",
    "commands.txt",
    "reconcile.py",
    "verify.py",
)

EXTERNAL_DELIVERY_FILES: Tuple[str, ...] = (
    "ARTIFACT_MANIFEST.json",
    "DELIVERY.json",
    f"{WORK_ORDER_ID}_REVIEW.zip",
)

# Forbidden libraries (strictly pure stdlib contract)
FORBIDDEN_IMPORTS: Tuple[str, ...] = (
    "numpy", "scipy", "pandas", "pyarrow", "sklearn", "torch", "numba",
    "random", "secrets", "multiprocessing", "concurrent", "socket",
)


def build_scope_dict() -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_SCOPE",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "status": STATUS_TAG,
        "mode": EXECUTION_MODE,
        "workspace": WORKSPACE_REL,
        "branch": BRANCH_NAME,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "upstream_cal30_v2_sha": UPSTREAM_CAL30_V2_SHA,
        "upstream_cal30_v1_sha": UPSTREAM_CAL30_V1_SHA,
        "upstream_pool30_sha": UPSTREAM_POOL30_SHA,
        "upstream_base30_sha": UPSTREAM_BASE30_SHA,
        "governance_d13_sha": GOVERNANCE_D13_SHA,
        "upstream_v2_protocol_hash": UPSTREAM_V2_PROTOCOL_HASH,
        "upstream_v2_lock_head_sha256": UPSTREAM_V2_LOCK_HEAD_SHA256,
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "evolution_ledger_sha256": UPSTREAM_PUBLIC_FILE_ANCHORS["runs/evolution_ledger.jsonl"],
        "now_md_lines": NOW_MD_LINES,
        "now_md_bytes": NOW_MD_BYTES,
        "now_md_sha256": UPSTREAM_PUBLIC_FILE_ANCHORS["NOW.md"],
        "zero_reexecution_locks": dict(ZERO_REEXECUTION_LOCKS),
        "resource_caps": dict(RESOURCE_CAPS),
        "downstream_gates": dict(FROZEN_DOWNSTREAM_GATES),
        "permissions": {
            "upstream_mutation": False,
            "statistical_engine_modification": False,
            "candidate_geometry_modification": False,
            "new_simulation": False,
            "new_seed_consumption": False,
            "formal_lock_consumption": False,
            "parquet_reads": False,
            "real_y_reads": False,
            "subagent_spawning": False,
            "third_party_imports": False,
            "network_access": False,
            "step_3_unlock": False,
        },
        "evidence_levels": list(EVIDENCE_LEVELS),
        "mde_evidence_grades": list(MDE_EVIDENCE_GRADES),
        "delta_min_substantive": 0.010,
        "two_delta": 0.020,
        "candidate_family_size_m": 2,
        "formal_total_slots": 76,
        "formal_n_per_slot": 2000,
        "formal_total_replicates": 152000,
    }
