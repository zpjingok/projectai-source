"""Frozen contract constants, 5-cell DGP bindings, upstream SHA-256 anchors,
and SCOPE.json / contract/*.json builders for D13-L2-CAL30-03-SCOPE V1.0 (pure stdlib).
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from .canonical import canonical_sha256

WORK_ORDER_ID = "D13-L2-CAL30-03-SCOPE"
VERSION = "V1.0"
STATUS_TAG = "AUTHORIZED_FOR_SINGLE_CARD_EXECUTION"
EXECUTION_MODE = "SYNTHETIC_CONFIRMATION_ONLY"
RESEARCH_SCOPE = "STEP_3A_G1_ENTRY_RANKING"
WORKSPACE_REL = "work/evo_d13_l2_cal30_scope_v3/"

BRANCH_NAME = "codex/stop-r2p1-closure-archive"
REQUIRED_PARENT_SHA = "cfaf055de8765e09481fe5cf651ba0bee134f782"
UPSTREAM_CLOSEOUT_SHA = "cfaf055de8765e09481fe5cf651ba0bee134f782"
UPSTREAM_CAL30_V2_SHA = "dc19c278fe41f8d9b4de9c7c15e788ff904e8710"
UPSTREAM_CAL30_V1_SHA = "b680affc439be91589f14c59332125cd77e6ca86"
UPSTREAM_POOL30_SHA = "62f38b71a84b923383ae3490d700ceeaf7048885"
UPSTREAM_BASE30_SHA = "793570cac9fa92edc8080dc7888913a70034a4e0"
GOVERNANCE_D13_SHA = "33cc5e0680829b9f6b587690ad78e023f7e94f4e"

SEED_NAMESPACE = "LC5-D13-L2-CAL30-V3-SCOPE"
CAL30_V2_SEED_NAMESPACE = "LC5-D13-L2-CAL30-V2"
CAL30_V1_SEED_NAMESPACE = "LC5-EVO-D1.3-D13-L2-CAL30-01-V1"
W23_P1_SEED_NAMESPACE = "LC5-EVO-D1.2.1-W23-P1-V1"

UPSTREAM_V2_PROTOCOL_HASH = "0b651312f94c6a2dba56da1618b43b7cc9a2787b347c30a3adfec2ecbc5b79a4"
UPSTREAM_V1_PROTOCOL_HASH = "43be045cff1efc751d5e1767eba02ed6bf62ccf803e48a1cf14cc63374ab338f"
GENESIS_PREV_SHA256 = "0" * 64

NOW_MD_LINES = 21
NOW_MD_BYTES = 4716
LEDGER_FROZEN_LINES = 345

# Scientific & statistical frozen invariants (§1)
UNIVERSE = "D10"
TIMEFRAME = "30m"
PRIMARY_HORIZON = 8
PURGE_BUFFER = 4
CANDIDATE_AGE = "AGE4"
OUTER_CLEAN_EVENTS = 3776
OUTER_UNIQUE_WAVES = 2086
CANDIDATE_FAMILY_SIZE_M = 2
BLIND_TUNABLE_GEOMETRY_SLOTS = 0
CANDIDATE_MODELS: Tuple[str, ...] = ("L2-01", "L2-02")
ARM_NAMES: Tuple[str, ...] = ("M0", "M1_unordered", "M1_L2_01", "M1_L2_02")
FOUR_ARM_NAMES: Tuple[str, ...] = ("s1_X", "s1_Y", "s2_X", "s2_Y")
DELTA_MIN = 0.010
DELTA_NOMINAL = 0.010
DELTA_FULL = 0.020
PRIMARY_SYNC = "calendar_5d"
MANDATORY_STRESS_SYNCS: Tuple[str, ...] = ("calendar_10d", "calendar_30d")
ALL_SYNC_SCHEMES: Tuple[str, ...] = ("calendar_5d", "calendar_10d", "calendar_30d")
BOOTSTRAP_B = 20000
ORACLE_M = 1000
FAMILY_ALPHA = 0.05
SLOT_SIM_ALPHA = 0.025
MICRO_BATCH_SIZE = 50
OUTER_VAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)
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

# Frozen threshold anchors (§6.4, §7)
P01_N_REPS = 6000
P01_MIN_NOMINAL_COUNT = 4861
P01_MIN_COVER_6000_COUNT = 5648
WILSON_POWER_LOWER_MIN = 0.8000
WILSON_COV_LOWER_MIN = 0.9350
WILSON_FWER_UPPER_MAX = 0.0650
ZERO_BIAS_COND_MAX_ABS = 0.0015
DRIFT_P01_Y_BOUNDS: Tuple[float, float] = (0.0085, 0.0115)
DRIFT_P06_Y_BOUNDS: Tuple[float, float] = (0.0170, 0.0230)
DRIFT_ZERO_MAX_ABS = 0.0015

# Compute & quota budget (§10)
BUDGET_CAPS: Dict[str, Any] = {
    "compute_tier": "L",
    "simulation_replicates_max": 14000,
    "formal_cells_max": 5,
    "wall_minutes_max": 60.0,
    "cpu_core_hours_max": 6.0,
    "cpu_parallel_max": 6,
    "ram_peak_gib_max": 16.0,
    "gpu_devices": 0,
    "max_subagent_count": 1,
    "max_subagent_rounds": 1,
}

# Frozen voting status locks (§2)
FROZEN_VOTING_LOCKS: Dict[str, str] = {
    "BR020_P01_WEAK_POWER": "DESCRIPTIVE_MDE_FLOOR",
    "BR020_P05_WEAK_POWER": "DESCRIPTIVE_MDE_FLOOR",
    "BR020_N10_CONDITIONAL_SAFETY": "HARD_GATE",
    "BR020_N13_CONDITIONAL_SAFETY": "HARD_GATE",
    "BR020_P05_CONDITIONAL_COVERAGE": "HARD_GATE",
    "BR020_P06_CONDITIONAL_COVERAGE": "HARD_GATE",
    "BR020_P06_CONDITIONAL_FULL_POWER": "HARD_GATE",
}

# Frozen G2 hard flags (§8)
FROZEN_G2_FLAGS: Dict[str, str] = {
    "G2_FORMAL_CALIBRATION": "NOT_ESTABLISHED",
    "G2_DIAGNOSTIC_REPORTING": "AVAILABLE",
    "G2_FORMAL_PROMOTION": "NOT_AUTHORIZED",
}

# Frozen historical & downstream gates (§0, §13)
FROZEN_HISTORY_AND_DOWNSTREAM: Dict[str, str] = {
    "cal30_v1": "CALIBRATION_FAIL",
    "cal30_v2": "CALIBRATION_FAIL",
    "closeout": "VERIFIED_PASS",
    "w23_p1": "CALIBRATION_FAIL",
    "w23_p2": "HARD_BLOCKED",
    "step_3a": "NOT_ISSUED",
    "step_3b": "DEFERRED",
    "next": "NONE",
}

# Exact 5 formal confirmation cells with frozen V2 DGP parameter & hash bindings (§3.1, §5)
CONFIRMATION_CELLS: Tuple[Dict[str, Any], ...] = (
    {
        "cell_id": "SCOPE035:P01",
        "v2_base_rate_key": "BR035",
        "env_id": "P01",
        "target_base_rate": 0.35,
        "n_replicates": 6000,
        "mode": "BOTH_DELTA",
        "dgp_parameters": {"alpha0": 0.537109, "g1": 0.144416, "g2": 0.158587},
        "dgp_parameter_hash": "69512caf53274007d48b4ea19b4e8c4525e0d228b07f0364823649f0354832bf",
        "gamma_hash": "7c1d400889ccd2e19997df92ac93afc13d5d311e0a26d122cb1882dbbfff034e",
        "uncond_target_vec": [0.07599865, 0.00972076, 0.07632049, 0.01004260],
        "fwer_gate": "NONE",
        "zero_arms": [],
        "coverage_gate": "HARD_GATE",
        "power_gate": "HARD_GATE_NOMINAL_6000",
        "power_voting": True,
        "drift_rule": "P01_Y_IN_0085_0115",
    },
    {
        "cell_id": "SCOPE020:N10",
        "v2_base_rate_key": "BR020",
        "env_id": "N10",
        "target_base_rate": 0.20,
        "n_replicates": 2000,
        "mode": "DOUBLE_ZERO",
        "dgp_parameters": {"alpha0": 0.117188},
        "dgp_parameter_hash": "eac0e7f0e5d420d768fd0860d84f043e4cb19b0d72845003c162aac6a35f2c2d",
        "gamma_hash": "ca3d163bab055381827226140568f3bef7eaac187cebd76878e0b63e9e442356",
        "uncond_target_vec": [-0.00009870, 0.00005761, -0.00012991, 0.00002639],
        "fwer_gate": "HARD_GATE_FAMILY_AND_ARMS",
        "zero_arms": ["s1_X", "s1_Y", "s2_X", "s2_Y"],
        "coverage_gate": "HARD_GATE",
        "power_gate": "NONE",
        "power_voting": False,
        "drift_rule": "ZERO_ARMS_ABS_LE_0015",
    },
    {
        "cell_id": "SCOPE020:N13",
        "v2_base_rate_key": "BR020",
        "env_id": "N13",
        "target_base_rate": 0.20,
        "n_replicates": 2000,
        "mode": "Y_ZERO",
        "dgp_parameters": {"alpha0": 0.039062},
        "dgp_parameter_hash": "8fcfbbd94c86d971080618bdaf000b7cc63dfed5fbb519572773e77920f37673",
        "gamma_hash": "ca3d163bab055381827226140568f3bef7eaac187cebd76878e0b63e9e442356",
        "uncond_target_vec": [0.08373526, -0.00075954, 0.08374097, -0.00075383],
        "fwer_gate": "HARD_GATE_FAMILY_AND_Y_ARMS",
        "zero_arms": ["s1_Y", "s2_Y"],
        "coverage_gate": "HARD_GATE",
        "power_gate": "NONE",
        "power_voting": False,
        "drift_rule": "ZERO_ARMS_ABS_LE_0015",
    },
    {
        "cell_id": "SCOPE020:P05",
        "v2_base_rate_key": "BR020",
        "env_id": "P05",
        "target_base_rate": 0.20,
        "n_replicates": 2000,
        "mode": "BOTH_DELTA",
        "dgp_parameters": {"alpha0": 0.009766, "g1": 0.133467, "g2": 0.156867},
        "dgp_parameter_hash": "22abd077ad16748ec05de305334e4e3f9f7b5c8183faa127916947eae3656f8f",
        "gamma_hash": "cc2c32806c6831ca275f49aa8ddac509eaf465edd2c85a363d3bed4a5e389bf6",
        "uncond_target_vec": [0.12780220, 0.00998173, 0.12754709, 0.00972662],
        "fwer_gate": "NONE",
        "zero_arms": [],
        "coverage_gate": "HARD_GATE",
        "power_gate": "DESCRIPTIVE_MDE_FLOOR",
        "power_voting": False,
        "drift_rule": "DESCRIPTIVE_ONLY",
    },
    {
        "cell_id": "SCOPE020:P06",
        "v2_base_rate_key": "BR020",
        "env_id": "P06",
        "target_base_rate": 0.20,
        "n_replicates": 2000,
        "mode": "BOTH_2DELTA",
        "dgp_parameters": {"alpha0": -0.058594, "g1": 0.192799, "g2": 0.230111},
        "dgp_parameter_hash": "895ce4d2d06bc9480526d0289471044827a458f3f7471c798c10b3b6da3cec20",
        "gamma_hash": "e8a4fb55c79af22362c6e20a581907bb9c67b1c3efd74534a3a56bbbc97adca3",
        "uncond_target_vec": [0.12853915, 0.02041024, 0.12814104, 0.02001213],
        "fwer_gate": "NONE",
        "zero_arms": [],
        "coverage_gate": "HARD_GATE",
        "power_gate": "HARD_GATE_CONDITIONAL_FULL_G1",
        "power_voting": True,
        "drift_rule": "P06_Y_IN_0170_0230",
    },
)

CONFIRMATION_CELL_IDS: Tuple[str, ...] = tuple(c["cell_id"] for c in CONFIRMATION_CELLS)
CONFIRMATION_CELL_MAP: Dict[str, Dict[str, Any]] = {c["cell_id"]: c for c in CONFIRMATION_CELLS}

# Historical V2 long-block HOLDs mandatory disclosure (§7.5)
V2_HISTORICAL_LONG_BLOCK_HOLDS: Dict[str, Dict[str, Any]] = {
    "calendar_10d_P04": {"env_id": "P04", "sync_scheme": "calendar_10d", "slot1_nominal_count": 1635, "n": 2000, "verdict": "HOLD"},
    "calendar_30d_P01": {"env_id": "P01", "sync_scheme": "calendar_30d", "slot1_nominal_count": 1605, "n": 2000, "verdict": "HOLD"},
    "calendar_30d_P04": {"env_id": "P04", "sync_scheme": "calendar_30d", "slot1_nominal_count": 1621, "n": 2000, "verdict": "HOLD"},
}

# Frozen upstream file SHA-256 anchors (§4)
UPSTREAM_FILE_ANCHORS: Dict[str, str] = {
    "NOW.md": "c3c0d527c6026aa6c784c1dc9ed1a8e19bad73a89b78417ced4edacddf4cfc31",
    "runs/evolution_ledger.jsonl": "00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91",
    "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md": "40f61cc11bc8b7db45834b541eea2fb324bdde01b93566ae392cab1d34407447",
    "scripts/check_d121_public_whitelist.py": "d4577cb5c01e5b5d09731784f99d27d0f338ec9c67707eb8232b33154233ab69",
    "work/evo_d13_g0_base30_v1/DELIVERY.json": "75bddac2a191a7da8b4797de00dad4993883afd6f1a7df735bc37ac24a70ab87",
    "work/evo_d13_l2_pool30_v1/DELIVERY.json": "5caadd6bfcca453e296c7ea22f363085fa757b300904573d0c5644ecdd4b43f3",
    "work/evo_d13_l2_cal30_v1/DELIVERY.json": "39c17b698facddfc7638778cfe174ab6f77383068a52edf78a5b77d988ffdacf",
    "work/evo_d13_l2_cal30_v2/DELIVERY.json": "8d8af538068155e7e9ce33a33270fb92066cd17f86eaced9667c2c7eb415add7",
    "work/evo_d13_l2_cal30_v2/src/cal_engine.py": "f6c9e6b8d77a3afc3fe81283520a35d910a7cb53ef9fcd75fd35579c9755921a",
    "work/evo_d13_l2_cal30_v2/src/dgp_generator.py": "585bb5f5f3da4bb1a08e3f220880347afdb36b9b682b8c12061f35f0bd7a7f41",
    "work/evo_d13_l2_cal30_v2/src/wilson_gates.py": "b683021b7e30e55348a859c239bfec5fccc86c294858170277d9c772fd5eb2f7",
    "work/evo_d13_l2_cal30_v2/src/run_d13_l2_cal30_v2.py": "2d8fef7a1b3a0cc9f536a9a1fb8ad28e10c8d1b5db625f7dbb439c52a599e656",
    "work/evo_d13_l2_cal30_closeout_v1/DELIVERY.json": "08d886e1b2c9279b564adbccc2765538c860ab90f3408736c9889198e17d49fc",
    "work/evo_d13_l2_cal30_closeout_v1/evidence/original_hash_coverage.json": "83acee72507e1e77ee3f01c540b52e4604184b37be7666d85423977e8fc7bb44",
}

# Frozen 10 POOL30 private Parquet commitments (§4.3)
UPSTREAM_POOL30_PARQUETS: Dict[str, Dict[str, Any]] = {
    "l4_common_age4": {
        "relative_path": "private_local/tables/l4_common_age4.parquet",
        "row_count": 6558,
        "physical_file_sha256": "88d5eba00010e2e4ab7ad7c740b04693432fdb4602687fe221755953a4a33731",
        "canonical_sha256": "b2bb305d75a171c98fc8a99c4ec0dedd5258bcad81791b7afebf909e8d2b175e",
        "schema_sha256": "8e9e63778da62ece0b1b2feb282b8f97734a7114b3d36b5ec77ff40ee8597dbe",
    },
    "blind_feature_matrix": {
        "relative_path": "private_local/tables/blind_feature_matrix.parquet",
        "row_count": 64510,
        "physical_file_sha256": "59d9d0f96a23c62219b67886f2d527ac3eabc4c39557e65dda54670dd66ba6bd",
        "canonical_sha256": "1ff3ef76321e4d56b65415eb3cb896391f0fac613fdacd5cef1ed4c7b0ebdf16",
        "schema_sha256": "af2ac85f7e395cee9ec9818cf0bdc9b27e4725e616847b22f463fa8827ae3c29",
    },
    "l1_equal_weight": {
        "relative_path": "private_local/tables/l1_equal_weight.parquet",
        "row_count": 64442,
        "physical_file_sha256": "447c3e74f503f5c34325ac084d3a0b68f5c423a184f8c92ec47bad8126430d61",
        "canonical_sha256": "5047758641a6db1b251f2751621851f932699dfcd442bb6187d0141cfe2a1ded",
        "schema_sha256": "11d8cad4d0fb55f546ea3d805bf0f0162a39f47ed72695b67e27c5780291f2e8",
    },
    "arm_replay_index": {
        "relative_path": "private_local/tables/arm_replay_index.parquet",
        "row_count": 64442,
        "physical_file_sha256": "7bd8f8160c97f70f39324f7976d37c7349501a15672448b33a2753fbce0cf904",
        "canonical_sha256": "12897cebce878aff0274898ec516ec9cd4b97b896ec9d144021525ed09fc0fa2",
        "schema_sha256": "40a8dfd4e5b5cfd3c6924d7a32e1c00205b13dd0ad5f3c595462def7ad5d6a7f",
    },
    "fold_purge_index": {
        "relative_path": "private_local/tables/fold_purge_index.parquet",
        "row_count": 64510,
        "physical_file_sha256": "62dcda12c08611558e3f69cd9fa7961c41aeb68bea806f628b30b9eaab08426f",
        "canonical_sha256": "e6a5b9f9a65a91508f1fca66b308b0ba826841308ef10f9ad4117dd986de0749",
        "schema_sha256": "60fe02d329767866702369a1b26d7204113f8f84d6923b375e36b96da87d9129",
    },
    "cluster_index": {
        "relative_path": "private_local/tables/cluster_index.parquet",
        "row_count": 64510,
        "physical_file_sha256": "18c3f10d351a506f150eecefe29874c22e45384a9b5e040752e57096db877420",
        "canonical_sha256": "854f3baf0a8ece32fe52fce24c7f0ada086e7206b8c19d63e725a3b3246445b0",
        "schema_sha256": "7d89a4ef40325ae19f86de2015ee21c0392b0a172423973c29763ab3c1e9990f",
    },
    "me_l2_evidence": {
        "relative_path": "private_local/tables/me_l2_evidence.parquet",
        "row_count": 64510,
        "physical_file_sha256": "c8011f150b1a92e5b7d5fd6ff382aa2eb8a7efc044d9a11c0a986fbdc6387144",
        "canonical_sha256": "494f407eba6381d5a5c8d70cd3f0b4de0f2544fd8d6714b35881a8414c96e091",
        "schema_sha256": "b0f1710c19d913b3dd31a7356dbff590da81993e5703a984d867bb7b1100cbcc",
    },
    "observation_trace": {
        "relative_path": "private_local/tables/observation_trace.parquet",
        "row_count": 64510,
        "physical_file_sha256": "fcc7afdfdcae8d7e01b22581e038e4d49f184e9d30e541203bf27de78ab60567",
        "canonical_sha256": "c2a59429b2dd024ab7ed58e3df1a70ba831c4a054ca4131e887bd3d27c6d24ce",
        "schema_sha256": "95f3e1b9467bc8efb857d960cfd88a5ac2507e2dca09706efdbc82ae8673aa80",
    },
    "subopportunity_index": {
        "relative_path": "private_local/tables/subopportunity_index.parquet",
        "row_count": 13203,
        "physical_file_sha256": "081a8de34859d204db439a9f836d1af7d2329f3e7a4b29855fcd5f375c755edd",
        "canonical_sha256": "15db2daaf9c0846a96ce1b20f2342ea95770e2ae1e592ee7a8e125e419667420",
        "schema_sha256": "b6fa68a098f41179bbb420931ddfb2c9899d17521c6b1fec26f1734bff332017",
    },
    "wave_index": {
        "relative_path": "private_local/tables/wave_index.parquet",
        "row_count": 4780,
        "physical_file_sha256": "a6669b12bed1097870d2fa560fb93d47a8b0299dc4515716861199c3a36ffd8a",
        "canonical_sha256": "48b12086cc52a48d5d905637538b029567d82e3c5337e21bcb040cb4e5284603",
        "schema_sha256": "3a42c9876b4bc477f6cef9b1cc9366021c77ad68e8c1ba39537b0f518f3b859b",
    },
}

# Exact public layout (§11)
CONTRACT_PUBLIC_FILES: Tuple[str, ...] = (
    "contract/SCOPE_DELTA.json",
    "contract/ENGINE_BINDING.json",
    "contract/CONFIRMATION_MATRIX.json",
    "contract/CONDITIONAL_SUPPORT.json",
    "contract/G1_G2_BOUNDARY.json",
    "contract/WILSON_GATES.json",
    "contract/FORMAL_SLOT_REGISTRY.json",
    "contract/SEED_CONTRACT.json",
)

EVIDENCE_PUBLIC_FILES: Tuple[str, ...] = (
    "evidence/summary.json",
    "evidence/audit.json",
    "evidence/checks.json",
    "evidence/upstream_binding.json",
    "evidence/engine_equivalence.json",
    "evidence/scope_delta.json",
    "evidence/exposure_summary.json",
    "evidence/protected_snapshot.json",
    "evidence/p01_independent_confirmation.json",
    "evidence/g0_support_by_fold.json",
    "evidence/conditional_joint_counts.json",
    "evidence/conditional_coverage.json",
    "evidence/conditional_false_promotion.json",
    "evidence/conditional_power.json",
    "evidence/conditional_effect_drift.json",
    "evidence/unconditional_comparison.json",
    "evidence/long_block_sensitivity.json",
    "evidence/low_base_rate_mde_profile.json",
    "evidence/g2_readiness.json",
    "evidence/gate_waterfall.json",
    "evidence/seed_set_intersection.json",
    "evidence/formal_lock_summary.json",
    "evidence/resource_usage.json",
    "evidence/tamper_test_summary.json",
)

SRC_PUBLIC_FILES: Tuple[str, ...] = (
    "src/__init__.py",
    "src/bundle.py",
    "src/canonical.py",
    "src/constants.py",
    "src/guard.py",
    "src/protected_snapshot.py",
    "src/render.py",
    "src/run_d13_l2_cal30_scope_v3.py",
    "src/seed_lock.py",
    "src/wilson.py",
)

TESTS_PUBLIC_FILES: Tuple[str, ...] = (
    "tests/__init__.py",
    "tests/test_d13_l2_cal30_scope_v3.py",
)

ROOT_MANIFEST_FILES: Tuple[str, ...] = (
    ".gitignore",
    "REPORT.md",
    "SCOPE.json",
    "commands.txt",
    "verify.py",
)

EXTERNAL_REVIEW_FILES: Tuple[str, ...] = (
    "ARTIFACT_MANIFEST.json",
    "DELIVERY.json",
    "REDTEAM_PRIOR_SEAL.json",
    "INDEPENDENT_REVIEW_LOCAL.md",
    f"{WORK_ORDER_ID}_REVIEW.zip",
)

MANDATORY_CHECK_IDS: Tuple[str, ...] = (
    "CHK01_GIT_AND_UPSTREAM_ANCHORS",
    "CHK02_POOL30_10_PARQUETS_VERIFIED",
    "CHK03_V2_ENGINE_AND_5_DGP_BINDING",
    "CHK04_ENGINE_EQUIVALENCE_LE_1E13",
    "CHK05_GUARD_SENTINELS_AND_ZERO_REAL_Y",
    "CHK06_FORMAL_5_SLOTS_14000_LOCKED",
    "CHK07_SEED_ZERO_COLLISION_V1_V2_W23",
    "CHK08_PROTECTED_ZERO_DRIFT",
    "CHK09_RESOURCE_WITHIN_TIER_L",
    "CHK10_G2_NOT_ESTABLISHED_LOCKED",
    "CHK11_OFFLINE_PUBLIC_VERIFY_PASS",
    "CHK12_TAMPER_22_VECTORS_PASS",
)


def build_all_contracts() -> Dict[str, Dict[str, Any]]:
    scope_delta = {
        "schema_version": "D13_L2_CAL30_V3_CONTRACT_SCOPE_DELTA",
        "work_order": WORK_ORDER_ID,
        "parent_clauses": ["EVOLUTION_ADDENDUM_D1_3.md §1, §3.1, §3.2, §3.3, §6, §7, §11"],
        "research_scope": RESEARCH_SCOPE,
        "frozen_question": (
            "Under identical blind candidates, common scoring events, and equal alarm budget, "
            "does ordered MA recovery information improve G1 entry ranking of future H8 clean-advance outcomes?"
        ),
        "voting_locks": dict(FROZEN_VOTING_LOCKS),
        "retroactive_history_override": False,
        "historical_verdicts_preserved": {
            "cal30_v1": "CALIBRATION_FAIL",
            "cal30_v2": "CALIBRATION_FAIL",
            "closeout": "VERIFIED_PASS",
        },
        "base_rate_anchor_policy": (
            "Direct synthetic evidence is defined strictly at verified base-rate anchors {0.20, 0.35, 0.50}; "
            "unsimulated 0.28/0.72 cutoffs are NOT written as formal safety boundaries, and post-unblinding "
            "approval switching based on observed real base rate is forbidden."
        ),
        "g1_vs_g2_boundary": dict(FROZEN_G2_FLAGS),
        "step_3b_status": "DEFERRED",
    }
    engine_binding = {
        "schema_version": "D13_L2_CAL30_V3_CONTRACT_ENGINE_BINDING",
        "work_order": WORK_ORDER_ID,
        "upstream_v2_sha": UPSTREAM_CAL30_V2_SHA,
        "upstream_v2_protocol_hash": UPSTREAM_V2_PROTOCOL_HASH,
        "frozen_v2_source_hashes": {
            k: UPSTREAM_FILE_ANCHORS[k]
            for k in (
                "work/evo_d13_l2_cal30_v2/src/cal_engine.py",
                "work/evo_d13_l2_cal30_v2/src/dgp_generator.py",
                "work/evo_d13_l2_cal30_v2/src/wilson_gates.py",
                "work/evo_d13_l2_cal30_v2/src/run_d13_l2_cal30_v2.py",
            )
        },
        "equivalence_max_abs_tol": 1e-13,
        "recalibration_forbidden": True,
        "dgp_bindings": [
            {
                "cell_id": c["cell_id"],
                "v2_base_rate_key": c["v2_base_rate_key"],
                "env_id": c["env_id"],
                "mode": c["mode"],
                "dgp_parameters": c["dgp_parameters"],
                "dgp_parameter_hash": c["dgp_parameter_hash"],
                "gamma_hash": c["gamma_hash"],
            }
            for c in CONFIRMATION_CELLS
        ],
    }
    conf_matrix = {
        "schema_version": "D13_L2_CAL30_V3_CONTRACT_CONFIRMATION_MATRIX",
        "work_order": WORK_ORDER_ID,
        "new_formal_cells": 5,
        "new_formal_replicates": 14000,
        "micro_batch_size": MICRO_BATCH_SIZE,
        "early_stop_forbidden": True,
        "extra_tiebreak_forbidden": True,
        "cells": [dict(c) for c in CONFIRMATION_CELLS],
    }
    cond_sup = {
        "schema_version": "D13_L2_CAL30_V3_CONTRACT_CONDITIONAL_SUPPORT",
        "work_order": WORK_ORDER_ID,
        "g0_definition": "Exact V2 per-outer-fold support: n_tr>=500, pos_tr>=100, neg_tr>=100, n_va>=500, pos_va>=100, neg_va>=100 across all 4 outer folds (2020..2023).",
        "direct_joint_intersection_required": True,
        "frechet_substitution_forbidden": True,
        "drift_envelopes": {
            "SCOPE035:P01": {"arms_checked": ["s1_Y", "s2_Y"], "min": DRIFT_P01_Y_BOUNDS[0], "max": DRIFT_P01_Y_BOUNDS[1]},
            "SCOPE020:P06": {"arms_checked": ["s1_Y", "s2_Y"], "min": DRIFT_P06_Y_BOUNDS[0], "max": DRIFT_P06_Y_BOUNDS[1]},
            "SCOPE020:N10": {"arms_checked": ["s1_X", "s1_Y", "s2_X", "s2_Y"], "max_abs": DRIFT_ZERO_MAX_ABS},
            "SCOPE020:N13": {"arms_checked": ["s1_Y", "s2_Y"], "max_abs": DRIFT_ZERO_MAX_ABS},
            "SCOPE020:P05": {"arms_checked": [], "mode": "DESCRIPTIVE_ONLY"},
        },
        "violation_verdict": "CONDITIONAL_TARGET_HOLD",
    }
    g1_g2 = {
        "schema_version": "D13_L2_CAL30_V3_CONTRACT_G1_G2_BOUNDARY",
        "work_order": WORK_ORDER_ID,
        "authorized_scope": RESEARCH_SCOPE,
        "g1_includes_g4_brier_noninferiority": True,
        "g2_parent_threshold_brier_skill": 0.020,
        "g2_flags": dict(FROZEN_G2_FLAGS),
    }
    w_gates = {
        "schema_version": "D13_L2_CAL30_V3_CONTRACT_WILSON_GATES",
        "work_order": WORK_ORDER_ID,
        "wilson_z": 1.95996398454,
        "p01_6000_min_nominal_count": P01_MIN_NOMINAL_COUNT,
        "p01_6000_fail_boundary_count": P01_MIN_NOMINAL_COUNT - 1,
        "p01_6000_min_cover_count_when_ns_6000": P01_MIN_COVER_6000_COUNT,
        "dynamic_wilson_power_lower_min": WILSON_POWER_LOWER_MIN,
        "dynamic_wilson_coverage_lower_min": WILSON_COV_LOWER_MIN,
        "dynamic_wilson_fwer_upper_max": WILSON_FWER_UPPER_MAX,
        "cond_zero_bias_max_abs": ZERO_BIAS_COND_MAX_ABS,
        "primary_sync": PRIMARY_SYNC,
        "mandatory_stress_syncs": list(MANDATORY_STRESS_SYNCS),
        "long_block_safety_hard_gate": True,
        "historical_long_block_holds": V2_HISTORICAL_LONG_BLOCK_HOLDS,
    }
    slot_reg = {
        "schema_version": "D13_L2_CAL30_V3_CONTRACT_FORMAL_SLOT_REGISTRY",
        "work_order": WORK_ORDER_ID,
        "total_slots": 5,
        "total_replicates": 14000,
        "one_shot_append_only": True,
        "result_sha256_required_sections": [
            "by_sync",
            "cluster_attr",
            "var_decomp",
            "waterfall",
            "support_counts",
            "conditional_joint_counts",
            "conditional_effect_drift",
            "g2_diagnostics",
            "replicate_summary_digest",
        ],
        "slots": [
            {"seq": i, "slot_key": c["cell_id"], "env_id": c["env_id"], "target_base_rate": c["target_base_rate"], "n_replicates": c["n_replicates"]}
            for i, c in enumerate(CONFIRMATION_CELLS)
        ],
    }
    seed_c = {
        "schema_version": "D13_L2_CAL30_V3_CONTRACT_SEED",
        "work_order": WORK_ORDER_ID,
        "seed_namespace": SEED_NAMESPACE,
        "distinct_from_namespaces": [CAL30_V1_SEED_NAMESPACE, CAL30_V2_SEED_NAMESPACE, W23_P1_SEED_NAMESPACE],
        "micro_batch_size": MICRO_BATCH_SIZE,
        "payload_format": "namespace|protocol_hash|cell_id|base_rate|replicate_id|stream_type|cluster_scheme|oracle_substream",
        "w23_private_reads_forbidden": True,
    }
    return {
        "contract/SCOPE_DELTA.json": scope_delta,
        "contract/ENGINE_BINDING.json": engine_binding,
        "contract/CONFIRMATION_MATRIX.json": conf_matrix,
        "contract/CONDITIONAL_SUPPORT.json": cond_sup,
        "contract/G1_G2_BOUNDARY.json": g1_g2,
        "contract/WILSON_GATES.json": w_gates,
        "contract/FORMAL_SLOT_REGISTRY.json": slot_reg,
        "contract/SEED_CONTRACT.json": seed_c,
    }


def compute_protocol_hash() -> str:
    return canonical_sha256(build_all_contracts())


def build_scope_dict(protocol_hash: str) -> Dict[str, Any]:
    return {
        "schema_version": "D13_L2_CAL30_V3_SCOPE",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "status": STATUS_TAG,
        "branch": BRANCH_NAME,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "upstream_closeout_sha": UPSTREAM_CLOSEOUT_SHA,
        "upstream_cal30_v2_sha": UPSTREAM_CAL30_V2_SHA,
        "upstream_cal30_v1_sha": UPSTREAM_CAL30_V1_SHA,
        "upstream_pool30_sha": UPSTREAM_POOL30_SHA,
        "upstream_base30_sha": UPSTREAM_BASE30_SHA,
        "governance_d13_sha": GOVERNANCE_D13_SHA,
        "workspace": WORKSPACE_REL,
        "protocol_hash": protocol_hash,
        "seed_namespace": SEED_NAMESPACE,
        "execution_mode": EXECUTION_MODE,
        "research_scope": RESEARCH_SCOPE,
        "universe": UNIVERSE,
        "timeframe": TIMEFRAME,
        "primary_horizon": PRIMARY_HORIZON,
        "purge_buffer": PURGE_BUFFER,
        "candidate_age": CANDIDATE_AGE,
        "outer_clean_events": OUTER_CLEAN_EVENTS,
        "outer_unique_waves": OUTER_UNIQUE_WAVES,
        "candidate_family_size_m": CANDIDATE_FAMILY_SIZE_M,
        "blind_tunable_geometry_slots": BLIND_TUNABLE_GEOMETRY_SLOTS,
        "candidate_models": list(CANDIDATE_MODELS),
        "delta_min": DELTA_MIN,
        "delta_nominal": DELTA_NOMINAL,
        "delta_full": DELTA_FULL,
        "primary_sync": PRIMARY_SYNC,
        "mandatory_stress_syncs": list(MANDATORY_STRESS_SYNCS),
        "bootstrap_B": BOOTSTRAP_B,
        "oracle_M": ORACLE_M,
        "family_alpha": FAMILY_ALPHA,
        "slot_simultaneous_alpha": SLOT_SIM_ALPHA,
        "micro_batch_size": MICRO_BATCH_SIZE,
        "new_formal_cells": 5,
        "new_formal_replicates": 14000,
        "real_y": 0,
        "scientific_tickets": 0,
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "evolution_ledger_sha256": UPSTREAM_FILE_ANCHORS["runs/evolution_ledger.jsonl"],
        "now_md_lines": NOW_MD_LINES,
        "now_md_bytes": NOW_MD_BYTES,
        "now_md_sha256": UPSTREAM_FILE_ANCHORS["NOW.md"],
        "budget_caps": dict(BUDGET_CAPS),
        "voting_locks": dict(FROZEN_VOTING_LOCKS),
        "g2_flags": dict(FROZEN_G2_FLAGS),
        "history_and_downstream": dict(FROZEN_HISTORY_AND_DOWNSTREAM),
    }
