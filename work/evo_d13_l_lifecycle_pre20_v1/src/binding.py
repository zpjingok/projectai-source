"""Frozen constants, upstream SHA-256 bindings, governance locks, and budgets for D13-L-LIFECYCLE-PRE20-01 (V1.0).

Pure Python 3.9+ standard library only. Zero host paths, zero credentials, zero third-party deps.
"""

from __future__ import annotations

from typing import Dict, FrozenSet, Tuple

# ---------------------------------------------------------------------------
# Work Order Identity & Upstream Anchors (§1)
# ---------------------------------------------------------------------------

WORK_ORDER_ID: str = "D13-L-LIFECYCLE-PRE20-01"
VERSION: str = "V1.0"
VERSION_TAG: str = "V1.0 (FINAL_EXECUTING_SPEC)"
PHASE: str = "PHASE_2_DISCOVERY"
EXECUTOR: str = "ANTIGRAVITY"
COMPUTE_TIER: str = "L / CPU_ONLY"

EXPECTED_BRANCH: str = "codex/stop-r2p1-closure-archive"
EXPECTED_PARENT_COMMIT: str = "8832f56d8e8d04b091e568875c3ef9396a7ed4b3"
UPSTREAM_CORE_COMMIT: str = "fe436f6d64bb4cd817c84c5d089afaa5862a76fe"

WORK_DIR_REL: str = "work/evo_d13_l_lifecycle_pre20_v1"
UPSTREAM_EXT_REL: str = "work/evo_d13_fsm_ext_blind_v1"
UPSTREAM_CORE_REL: str = "work/evo_d13_fsm_core_s_blind_v1"

# Exact verified SHA-256 anchors (§1)
EXT_PROTOCOL_HASH: str = "829b2b7df54608ac7b6863c826964b4da92671638e1db41e25b0f95cd48b9c47"
EXT_ARTIFACT_MANIFEST_SHA256: str = "1fd2ada74ef063465805f9f6e4b7f72c4339e3360f2155937669eee348f55f32"
EXT_DELIVERY_SHA256: str = "b7036caf1f36e568925419a22eb9880537a9afcb95d60e71ba0b4e05e4e660cb"
EXT_REVIEW_ZIP_SHA256: str = "4c270bb0da612032b9faa14d00bda73e9306540f4ae7f159788f907002d89a08"
EXT_PRIOR_SEAL_SHA256: str = "fc4dcee09c24149a2d7675b4ccb85ba8f0c606912409581c7d65df832cda29db"
EXT_DISCOVERY_INTERFACE_V2_SHA256: str = "d182561d6287e93882f3c8d05ae0631de0423a28ddadadfbd8eed9d2e2ebe3c8"
EXT_FOUNDATION_REGISTRY_SHA256: str = "4815ae7e88e6a5b7ed351291ddfc18090d1b576cf06d2d2bef042859c6081981"

CORE_PROTOCOL_HASH: str = "09ca3a54cc908d6df54d51a1a5e260a9bc78751b73532467a4d4d8ff5c26128d"
CORE_MANIFEST_SHA256: str = "4d7b557408fb04ee17ff00d787ab64be50e99ef372d3671133ec7570ce78fffe"
CORE_INTERFACE_V1_SHA256: str = "c821a554dfbaa17b0790a871aefa14458a2ff3bf4b371f4a36229f3904c8ce04"
INVENTORY_PROTOCOL_HASH: str = "7a30d0dc11d5160cb1dc7043aba07f850263918ff48fd7e265a7cdd2c5cf9842"
STATIC_COST_D10_SHA256: str = "8eaaef22cafc8dcb7e139ed67245c395a96698f4b679d94ed9896c18036576bc"

EXPECTED_MAIN_LEDGER_LINES: int = 347
EXPECTED_MAIN_LEDGER_BYTES: int = 247712
EXPECTED_MAIN_LEDGER_SHA256: str = "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429"
EXPECTED_RESEARCH_AUDIT_RECORDS: int = 34

PROTECTED_UNTOUCHED_FILES: Tuple[str, ...] = (
    "quant_lib/diagnostics/triage_samples_pool.json",
    "quant_lib/diagnostics/triage_bars/TRG-0130.json",
)

# ---------------------------------------------------------------------------
# Code Budget, Structural Caps & Governance Locks (§1, §8, §9)
# ---------------------------------------------------------------------------

MAX_NEW_PYTHON_PHYSICAL_LINES: int = 12000
MAX_ROUTING_PROD_SLOC_RATIO: float = 0.25
NEW_L_TABLES_EXACT: int = 5
SUBAGENT_MAX: int = 1
MAX_LOCAL_AUDIT_LINES: int = 80
FLOAT_ABS_TOL: float = 1e-12
PRICE_SCALE: int = 10000

FORBIDDEN_IMAGE_CHART_EXTS: Tuple[str, ...] = (
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".pdf", ".html", ".htm", ".webp",
)

GOVERNANCE_LOCKS: Dict[str, object] = {
    "CORE_V1": "FROZEN",
    "EXT_V1": "FROZEN",
    "DISCOVERY_INTERFACE_V2": "FROZEN",
    "FOUNDATION_PHASE_1": "COMPLETE",
    "BASE_TIMEFRAME": "30m",
    "DOMAIN": "PRE20_ONLY (< 1577836800)",
    "DECISION_BARS": 91024,
    "EVENT_RECORDS": 402834,
    "PRE20_DISCOVERY_OUTCOME_USED": True,
    "NEW_OUTER_TICKETS": 0,
    "OUTER_2020_2023": "LOCKED",
    "YEAR_2024": "LOCKED",
    "OOT_2025": "LOCKED",
    "VAULT_2026": "LOCKED",
    "TRANSFER_SYMBOLS_5": "LOCKED",
    "GPU_HOURS": 0,
    "ACCOUNT_BACKTEST": "NOT_AUTHORIZED",
    "DYNAMIC_EXIT_OPTIMIZATION": "NOT_AUTHORIZED",
    "ZERO_HUMAN_CHART_REVIEW": "LOCKED",
    "IMAGE_OR_CHART_OUTPUT_FILES": 0,
    "STEP_3B": "DEFERRED",
    "G2_FORMAL_PROMOTION": "NOT_AUTHORIZED",
    "MT0_WORK_ORDER": "DEFERRED",
    "MODEL_BACKEND": "scikit-learn 1.9.1 (lightgbm forbidden)",
}

# ---------------------------------------------------------------------------
# Upstream Frozen Parquet Fingerprints (16 CORE + 5 EXT)
# ---------------------------------------------------------------------------

UPSTREAM_CORE_PARQUET_16: Dict[str, Dict[str, object]] = {
    "pre20_snapshot/observed_bars.parquet": {
        "sha256": "e713ffacac54140674a9e6b4cd4e6084895daeab19878fb06564840149736d13",
        "rows": 173439,
        "role": "AUTHORIZED_COMPUTE_INPUT",
    },
    "pre20_snapshot/decision_base.parquet": {
        "sha256": "6530481af0c4a70c81be971f264ed7368c9d0f847aa7701b429612bafbc02ea0",
        "rows": 91024,
        "role": "AUTHORIZED_COMPUTE_INPUT",
    },
    "pre20_snapshot/me_raw_metrics.parquet": {
        "sha256": "9686c163ad8b0dcc208e71568552c600b2d924a463950d5030170250d3013eb9",
        "rows": 91024,
        "role": "AUTHORIZED_COMPUTE_INPUT",
    },
    "pre20_snapshot/expected_slots.parquet": {
        "sha256": "184ee13935710a0ca4a74e50dafe481d3a6047498306cf684d4af1e0a4c13d5e",
        "rows": 91265,
        "role": "FINGERPRINT_ONLY",
    },
    "pre20_snapshot/time_block_skeleton.parquet": {
        "sha256": "64ee284dc6f7145ddc87365ff2a421dda6536b61524faddb1cb9d53fe4ccc876",
        "rows": 91024,
        "role": "FINGERPRINT_ONLY",
    },
    "pre20_snapshot/contract_segments.parquet": {
        "sha256": "ccd28264105d4ed537b1af54df737c99f68f847f59366f342f6b9d192390514c",
        "rows": 106,
        "role": "AUTHORIZED_COMPUTE_INPUT",
    },
    "core_tables/bar_index.parquet": {
        "sha256": "57656feb2d86f18c13b8d4c55a40125bf92d8c8a82291377c233513b1765701d",
        "rows": 91024,
        "role": "AUTHORIZED_COMPUTE_INPUT",
    },
    "core_tables/continuous_features.parquet": {
        "sha256": "00d17d89c3a8d82d6ddd7bb0a704cf8b50e3f426ac88960025a1191429749161",
        "rows": 91024,
        "role": "AUTHORIZED_COMPUTE_INPUT",
    },
    "core_tables/discrete_states.parquet": {
        "sha256": "c8146def8b7211eff679cd1a8ff3d9c0cfb8910f301649431a00ddc7573d1a1f",
        "rows": 91024,
        "role": "AUTHORIZED_COMPUTE_INPUT",
    },
    "core_tables/temporal_events.parquet": {
        "sha256": "6d610065d6a0a7a36dcd610a7356bb23d8be30945edeffe4ff89ea64baf49031",
        "rows": 239498,
        "role": "FINGERPRINT_ONLY",
    },
    "pre20_snapshot/ma_availability.parquet": {
        "sha256": "6b61cfb344dd5403e903bb1610cc9c5d018958cc599ce967c801920432c1b02d",
        "rows": 91024,
        "role": "FINGERPRINT_ONLY",
    },
    "pre20_snapshot/me_state_evidence.parquet": {
        "sha256": "457824d3f1137559529e2407fd96d814af3ff62494398444a8062bc445c48b76",
        "rows": 91024,
        "role": "FINGERPRINT_ONLY",
    },
    "pre20_snapshot/pre20_e09_compat_ref.parquet": {
        "sha256": "7f219b6ffe9c6bcc4b7c614985095c7e369f88f38a18498b6e833928f87a5c56",
        "rows": 91024,
        "role": "FINGERPRINT_ONLY",
    },
    "pre20_snapshot/pre20_e09_pb_quiet_ref.parquet": {
        "sha256": "e6389afb5be9a429e8ce88cc2407a0e9668c39bce0bae4a6e19579f567062807",
        "rows": 27032,
        "role": "FINGERPRINT_ONLY_REFERENCE_EXPLICIT_ONLY",
    },
    "pre20_snapshot/relay_events.parquet": {
        "sha256": "a527941876e1e846489fba5a927e91cb44da4a8459b5665f8c8abbe78e65b87e",
        "rows": 150,
        "role": "FINGERPRINT_ONLY",
    },
    "census_tables/opportunity_index.parquet": {
        "sha256": "5c07bf4a7e738f622282c34ff2e3fa00d2a78a96e287e6e9fb1c992c21a91e29",
        "rows": 5450,
        "role": "FINGERPRINT_ONLY_REFERENCE_COUNT_5450",
    },
}

UPSTREAM_EXT_PARQUET_5: Dict[str, Dict[str, object]] = {
    "ext_tables/ma_deduction_projection_v1.parquet": {
        "sha256": "0345243b47bcb5f478357087a36dcc7bac2279524b8c128db88810d2c7204953",
        "rows": 91024,
        "cols": 148,
        "role": "AUTHORIZED_COMPUTE_INPUT",
    },
    "ext_tables/fluid_micro_derived_v1.parquet": {
        "sha256": "6601f65fa87b4ddab1d39309c0edbbfbc82a278e6826ab6a95ab369ba6937119",
        "rows": 91024,
        "cols": 66,
        "role": "AUTHORIZED_COMPUTE_INPUT",
    },
    "ext_tables/price_path_extended_v1.parquet": {
        "sha256": "1ae6d884a1859da7609f37b756b84e51f9cd5ab4fe6949db7bfc0209cfa321be",
        "rows": 91024,
        "cols": 38,
        "role": "AUTHORIZED_COMPUTE_INPUT",
    },
    "ext_tables/htf_daily_alignment_v1.parquet": {
        "sha256": "f1422378e571cc24aeaea96fc8a37943f2d882f4ca092bdcc2d01f7676ce2a33",
        "rows": 91024,
        "cols": 43,
        "role": "AUTHORIZED_COMPUTE_INPUT",
    },
    "ext_tables/unified_event_stream_ext_v1.parquet": {
        "sha256": "3c209bfa3aac30a2c8af13c91dbf29c0a7adfd562f06a007f28c6242cbc5f01d",
        "rows": 402834,
        "cols": 25,
        "role": "AUTHORIZED_COMPUTE_INPUT",
    },
}

# Frozen Cardinalities & NB-L3-EXT01-01..03 Baselines
EXPECTED_DECISION_BARS: int = 91024
EXPECTED_OBSERVED_BARS: int = 173439
EXPECTED_SEGMENTS: int = 106
EXPECTED_MATURE_8_BARS: int = 90812
EXPECTED_CZCE_SA_BARS: int = 212
EXPECTED_DCE_LH_BARS: int = 0
EXPECTED_LEGACY_S_OPPORTUNITIES: int = 5450
EXPECTED_EVENT_RECORDS: int = 402834
EXPECTED_MAX_CLOSE_TS: int = 1577804400
PRE20_CUTOFF_TS: int = 1577836800
Y2018_START_TS: int = 1514764800
Y2019_START_TS: int = 1546300800

R21_EXPECTED_BASELINE: Dict[str, int] = {
    "total_trading_days": 6568,
    "rollover_trading_days": 95,
    "single_seg_day_and_night": 6290,
    "single_seg_day_only": 183,
    "two_seg_day_night_split": 58,
    "two_seg_night_split": 37,
}

SEMANTIC_LAYERS_ENUM_4: Tuple[str, ...] = (
    "FOUNDATION_PRIMITIVE",
    "REFERENCE_AGGREGATION",
    "ANCHOR_DEPENDENT_VIEW",
    "COMPOSITE_PATTERN",
)

P2_FORBIDDEN_SEQUENTIAL_FIELDS_6: Tuple[str, ...] = (
    "directional_event_sequence",
    "first_event_position",
    "ordered_transition_count",
    "recovery_age",
    "running_trough_age",
    "time_since_last_recovery",
)

EXPECTED_DAILY_MA60_CLASSIFICATION: str = "STRUCTURAL_WARMUP_LIMIT"

DISCOVERY_DEFAULT_VIEWS_V0_V5: Tuple[str, ...] = (
    "V0_RAW_OHLC",
    "V1_MA_KINEMATICS",
    "V2_MA_CONTRIBUTION",
    "V3_ATOMIC_RELATIONS",
    "V4_ATOMIC_EVENTS",
    "V5_MARKET_PRIMITIVES",
)
DISCOVERY_EXPLICIT_REF_VIEWS: Tuple[str, ...] = (
    "V6_REFERENCE_VIEWS",
    "V7_PATTERN_VIEWS",
)
DISCOVERY_FORBIDDEN_VIEWS: Tuple[str, ...] = ("V8_AUDIT_ONLY",)

# ---------------------------------------------------------------------------
# Universe, MA Spectrum, Horizons & Search Budget (§3, §4, §5, §6, §8)
# ---------------------------------------------------------------------------

MA_PERIODS_11: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
R28_NON_ADJACENT_PAIRS: Tuple[Tuple[int, int], ...] = (
    (5, 20), (10, 60), (20, 120), (60, 300),
)
HORIZONS_3: Tuple[int, ...] = (8, 16, 32)
WAVE_THETA_GRID_3: Tuple[float, ...] = (0.5, 1.0, 2.0)
ATR_SCALES_2: Tuple[str, ...] = ("atr14_raw", "atr60_raw")
EVENT_LAG_BUCKETS_5: Tuple[Tuple[str, int, int], ...] = (
    ("LAG_0", 0, 0),
    ("LAG_1_3", 1, 3),
    ("LAG_4_8", 4, 8),
    ("LAG_9_20", 9, 20),
    ("LAG_21_60", 21, 60),
)

D10_SYMBOLS: Tuple[str, ...] = (
    "CZCE.OI", "CZCE.SA", "DCE.jm", "DCE.lh", "DCE.p",
    "INE.sc", "SHFE.ni", "SHFE.ru", "SHFE.sn", "SHFE.sp",
)
D10_MATURE_8: Tuple[str, ...] = (
    "CZCE.OI", "DCE.jm", "DCE.p", "INE.sc",
    "SHFE.ni", "SHFE.ru", "SHFE.sn", "SHFE.sp",
)
D10_SHORT_HISTORY: Tuple[str, ...] = ("CZCE.SA",)
D10_NOT_LISTED_PRE20: Tuple[str, ...] = ("DCE.lh",)
PRE20_YEARS_4: Tuple[int, ...] = (2016, 2017, 2018, 2019)

# Stage C Budget Caps (§5.1)
SHARED_DISCOVERY_BUDGET_POOL: int = 2000
STAGE_C_BATCH1_CAP: int = 240
STAGE_C_RESERVED_BUDGET: int = 1760
FAMILY_BUDGET_CAPS: Dict[str, int] = {
    "F01": 35,
    "F02": 45,
    "F03": 45,
    "F04": 25,
    "F05": 35,
    "F06": 25,
    "F07": 30,
}

# Statistical Gates (§4, §6)
MIN_DELTA_AUC_INTEREST: float = 0.025
MIN_TEMPORAL_ORDER_GAIN: float = 0.010
BH_FDR_Q_MAX: float = 0.05
MIN_INDEPENDENT_WAVES: int = 100
MIN_MATURE_SYMBOL_SUPPORT: int = 5
MIN_MATURE_SYMBOL_FORMAL_SAME_SIGN: int = 6
MIN_YEAR_SUPPORT: int = 3
SHUFFLE_SEEDS_5: Tuple[int, ...] = (101, 202, 303, 404, 505)

# F07 Barrier Grid (§5.2)
F07_K_SL_GRID: Tuple[float, ...] = (1.0, 1.5)
F07_MK_RATIO_GRID: Tuple[float, ...] = (1.5, 2.0)
F07_TMAX_GRID: Tuple[int, ...] = (16, 32)
F07_CONSERVATIVE_DUAL_TOUCH_RULE: str = "LOSS_SL_FIRST"

# Causal Snapshot 9 Mandatory Metadata Fields (§3.2)
CAUSAL_SNAPSHOT_META_9: Tuple[str, ...] = (
    "event_at",
    "observed_at",
    "confirmed_at",
    "available_at",
    "source_bar_id",
    "segment_id",
    "direction",
    "definition_version",
    "valid_mask",
)

# Lifecycle Annotation Post-hoc Only Columns (Permanently forbidden in predictors)
POSTHOC_ONLY_COLUMNS: FrozenSet[str] = frozenset(
    {
        "wave_id",
        "posthoc_stage",
        "census_class_8",
        "rel_pos_in_wave",
        "posthoc_remaining_bars",
        "posthoc_future_total_advance_atr",
        "counterexample_type",
        "wave_class",
        "wave_direction",
        "wave_duration_bars",
        "wave_amplitude_atr",
        "end_confirmed_bar_idx",
    }
)

# 8 Stage B Census Classes (§4)
CENSUS_CLASSES_8: Tuple[str, ...] = (
    "SUSTAINED_TREND_ADVANCE",
    "FAILED_LAUNCH",
    "CHOP_RANGE",
    "PULLBACK_RE_ADVANCE",
    "PULLBACK_STALL_FAIL",
    "DIRECT_TREND_REVERSAL",
    "RIGHT_CENSORED",
    "UNKNOWN",
)

# 5 Private Parquet Filenames (§7.1)
L_PARQUET_FILENAMES_5: Tuple[str, ...] = (
    "natural_wave_index.parquet",
    "lifecycle_annotation.parquet",
    "causal_state_snapshot.parquet",
    "matched_counterexamples.parquet",
    "discovery_trial_results.parquet",
)

# Required Contracts (6) & Evidence JSONs (16) (§7.2)
REQUIRED_CONTRACTS_6: Tuple[str, ...] = (
    "contract/UPSTREAM_BINDING.json",
    "contract/PREREGISTRATION.json",
    "contract/PRICE_WAVE_DEFINITION.json",
    "contract/CAUSAL_FEATURE_ALLOWLIST.json",
    "contract/SEARCH_BUDGET.json",
    "contract/CROSS_TF_DECISION_GATE.json",
)

REQUIRED_EVIDENCE_16: Tuple[str, ...] = (
    "evidence/upstream_integrity.json",
    "evidence/universe_conservation.json",
    "evidence/stage_b_power_gate.json",
    "evidence/lifecycle_distribution.json",
    "evidence/censoring_audit.json",
    "evidence/prefix_invariance.json",
    "evidence/matched_counterexamples.json",
    "evidence/discovery_budget_receipt.json",
    "evidence/temporal_ablation.json",
    "evidence/background_interaction.json",
    "evidence/f07_entry_timing_audit.json",
    "evidence/plateau_stability_audit.json",
    "evidence/symbol_year_stability.json",
    "evidence/code_budget.json",
    "evidence/y01_y20_acceptance.json",
    "evidence/summary.json",
)

# L09 Cross-TF Governance Contract (§8)
L09_CROSS_TF_GATE: Dict[str, object] = {
    "MT0_STATUS": "DEFERRED_NO_WORK_ORDER",
    "CANDIDATE_TIMEFRAMES": ["5m", "15m", "60m", "240m", "1d"],
    "BUILD_ORDER_IF_TRIGGERED": ["60m/240m/1d", "15m", "5m"],
    "NEXT_DECISION_TRIGGER": "UPON_L_BATCH1_240_CLOSURE",
    "SHARED_DISCOVERY_BUDGET_CAP": 2000,
    "ZERO_CANDIDATE_HALT_REVIEW_AT_M_DISC": 1000,
    "GPU_PILOT_POLICY": "LOCKED_0H_REQUIRES_SEPARATE_AUTH_AND_STAGE0_SYNTH_GATE_MAX_8H",
    "OUTER_2020_2026_UNLOCK_AUTHORIZED": False,
    "ACCOUNT_BACKTEST_UNLOCK_AUTHORIZED": False,
}

# Security / AST Firewall Deny Lists (§1, §9)
FORBIDDEN_IMPORT_MODULES: Tuple[str, ...] = (
    "torch",
    "torchvision",
    "torchaudio",
    "tensorflow",
    "jax",
    "cupy",
    "numba.cuda",
    "lightgbm",
    "xgboost",
    "catboost",
    "quant_lib",
    "strategy_research_v2",
    "urllib",
    "http",
    "requests",
    "socket",
)

FORBIDDEN_SOURCE_TOKENS: Tuple[str, ...] = (
    "market-data/",
    "triage_samples_pool.json",
    "TRG-0130.json",
    "Design_2025_2026",
    "OOT_2025",
    "Vault_2026",
)

# Mandatory 8 Chapter Headings in DISCOVERY_FINDINGS_REPORT.md (§7.2)
REQUIRED_FINDINGS_CHAPTERS_8: Tuple[str, ...] = (
    "## 第 1 章",
    "## 第 2 章",
    "## 第 3 章",
    "## 第 4 章",
    "## 第 5 章",
    "## 第 6 章",
    "## 第 7 章",
    "## 第 8 章",
)
