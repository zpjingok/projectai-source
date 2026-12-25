"""Frozen constants, governance anchors, namespaces, and firewalls for D13-FSM-CORE-S-BLIND-01 (V1.0).

Pure Python 3.9+ standard library only. Zero host paths, zero credentials, zero third-party deps.
"""

from __future__ import annotations

from typing import Dict, FrozenSet, Tuple

# ---------------------------------------------------------------------------
# §0 Work Order Identity & Governance Locks
# ---------------------------------------------------------------------------

WORK_ORDER_ID: str = "D13-FSM-CORE-S-BLIND-01"
VERSION: str = "V1.0"
STATUS: str = "APPROVED_FOR_EXECUTION"
ISSUANCE: str = "ISSUED_BY_CLOUD_L3_AND_ZPJ_DELEGATION"
DELIVERY_MODE: str = "CORE_SINGLE_CARD_CONDITIONAL"
COMPUTE_TIER: str = "L"

EXPECTED_BRANCH: str = "codex/stop-r2p1-closure-archive"
EXPECTED_PARENT_COMMIT: str = "ed665c2bdbdbec55dc1145a2018eefcbf9a14971"
EXPECTED_INVENTORY_PROTOCOL_HASH: str = "7a30d0dc11d5160cb1dc7043aba07f850263918ff48fd7e265a7cdd2c5cf9842"
WORK_DIR_REL: str = "work/evo_d13_fsm_core_s_blind_v1"

EXPECTED_MAIN_LEDGER_LINES: int = 347
EXPECTED_MAIN_LEDGER_BYTES: int = 247712
EXPECTED_MAIN_LEDGER_SHA256: str = "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429"
EXPECTED_RESEARCH_AUDIT_RECORDS: int = 34
EXPECTED_RESEARCH_AUDIT_NEGATIVE_RECORDS: int = 22

PROTECTED_TRIAGE_FILES: Tuple[str, ...] = (
    "quant_lib/diagnostics/triage_samples_pool.json",
    "quant_lib/diagnostics/triage_bars/TRG-0130.json",
)

EXPECTED_HARD_QUOTAS: Dict[str, object] = {
    "new_real_y": 0,
    "new_scientific_tickets": 0,
    "new_outer_fold_tickets": 0,
    "outer_fold_access": "FORBIDDEN",
    "gpu_execution": "FORBIDDEN",
    "gpu_hours": 0,
    "model_training": "FORBIDDEN",
    "manual_sample_access": "FORBIDDEN",
    "zero_human_chart_review": "LOCKED",
    "compute_tier": "L",
    "local_audit_subagent_max": 1,
}

EXPECTED_DOWNSTREAM_LOCKS: Dict[str, str] = {
    "step_3b": "DEFERRED",
    "g2_formal_promotion": "NOT_AUTHORIZED",
    "gpu_execution": "FORBIDDEN",
    "model_training": "FORBIDDEN",
    "real_y_evaluation": "NOT_AUTHORIZED",
    "next": "NONE",
}

EXPECTED_FROZEN_HISTORY_ANCHORS: Dict[str, str] = {
    "CAL30_V1": "CALIBRATION_FAIL",
    "CAL30_V2": "CALIBRATION_FAIL",
    "CAL30_V3": "CALIBRATION_PASS_SCOPE_G1_ONLY",
    "STEP3A_SCIENCE": "G1_ENTRY_RANKING_NOT_ESTABLISHED",
    "STEP3B": "DEFERRED",
    "G2_FORMAL_PROMOTION": "NOT_AUTHORIZED",
    "W23_P1": "CALIBRATION_FAIL",
    "W23_P2": "BLOCKED",
    "INVENTORY_V1_1": "INVENTORY_VERIFIED_PASS",
}

# ---------------------------------------------------------------------------
# Upstream BASE30 & Inventory Contract Anchors (Read-Only)
# ---------------------------------------------------------------------------

UPSTREAM_INVENTORY_REL: str = "work/evo_d13_fsm_inventory_v1"
UPSTREAM_BASE30_REL: str = "work/evo_d13_g0_base30_v1"

UPSTREAM_INVENTORY_CONTRACT_HASHES: Dict[str, str] = {
    "contract/CAUSAL_CLOCK.md": "5f0f3f96354b9166c29a61ab066759f315e29adf6e054c4b26f419763592a513",
    "contract/CONTINUOUS_SCHEMA.json": "f9590738b40fb6df228761648c80955d99d136a16611788b500a29f603d81540",
    "contract/CORE_INPUT_SCHEMA.json": "463163e723322d6399f541daf0359770d3eca3ac0190fae5aa715bfc5942c2db",
    "contract/DISCRETE_STATE_SCHEMA.json": "91ca0ebc3f545a364df3ee4f547a3bcdf35814307e2feeb8a9d0354a0bd5f82a",
    "contract/ENGINEERING_ACCEPTANCE.md": "a6769083b809b0cbec8d3202aed7db5b175b617522bbb708611871d10270f06d",
    "contract/FAN_ME_INTERFACE.md": "b0a050b76b41458988ba5875c061f83ae3cb88a7c6792771ea8db8af8af4ebd0",
    "contract/H20_ADAPTER_REQUIREMENTS.md": "ed31da092dd46167f8176a610fd5a34c2af915a16e4622fc0646745ef36f126c",
    "contract/MA_CONTRIBUTION.md": "b5405a7e709bbdfadacae9c84b816ce398e555d769d3b183fa93f0911ac697f5",
    "contract/MA_KINEMATICS.md": "5f34c759865728d0f6ccdbf877790fca4be805a53d26d8af70ee3db79c09ea8d",
    "contract/MA_RELATION.md": "ade281bf7fcfbf85f2654805fcb48422d1e1c612ed19a7a9fa31c320a884bbd5",
    "contract/MODULE_NAMESPACE.json": "52a524fc0ad1155e7613529496bc29cab503490d480dc53ada1973f169b7ac0a",
    "contract/PRE20_SNAPSHOT_REQUIREMENTS.md": "6703c97b3b2562b31e3768d9497f6bd06cd9fe0ea38066d480cbf9084c882050",
    "contract/PRICE_PATH_MINIMAL.md": "271e6b8f56cdfef284d56fc02f7630239b9be9fd73765ad90f5eb8789e27e650",
    "contract/TEMPORAL_EVENTS.md": "ba8965b56e5b039d343cd4a3514b4b9785f80b9a9e0716efa42c0b7f9af1706b",
    "contract/TEMPORAL_EVENT_SCHEMA.json": "c0746b20ca5f46140dc3a2dfbbdf75ae64d592893f8d8dc8738d014d4234dcde",
    "contract/UNORDERED_CONTROL.md": "7c58485eeef113ecbb912888a891c849a2dcf071ffc8592759097233b7303c3c",
}

AUTHORIZED_BASE30_TABLES_9: Tuple[str, ...] = (
    "observed_bars",
    "decision_base",
    "expected_slots",
    "contract_segments",
    "ma_availability",
    "me_raw_metrics",
    "me_state_evidence",
    "relay_events",
    "time_block_skeleton",
)

FORBIDDEN_BASE30_TABLES: Tuple[str, ...] = ("maturity_index",)

BASE30_AUTHORIZED_TABLE_SHA256: Dict[str, str] = {
    "contract_segments": "29cd932d2d3951c83b36d982e1592edd212a06a53c9659e34a5c4eb3034205ca",
    "decision_base": "83ca4e738bff308b7ee8defbfa66db6fb7bc44dda840870a5cddafd3ba0c95d7",
    "expected_slots": "5e35f0b9ad039c0c35b7549a6df6daecd8681401a4b6a9bbf12158fe93ca1b11",
    "ma_availability": "d1dc7fdc709a1121dc1ef9d5831d6eaca35a13d059b8b50733ab1de61da84700",
    "me_raw_metrics": "340459867af35f7f4bb8ad1f1dd70d057e4adfd6cd8e3e453c059b19a0c82872",
    "me_state_evidence": "c3ed7d3fd98386d3f6eb6d2d7c1707c28c6f22abd4b18c74a4c8a2f643403de1",
    "observed_bars": "b443bdacad6068520eebf98eb6e560ee45c10be3068d80320592ba6d26d1772e",
    "relay_events": "8aa16494c7dadec470c8aef2c3abff28fe253fed8c4768fd6abd264a4fd73c42",
    "time_block_skeleton": "d0ab72781e30769a0ec40f80159b24f17f31e0926e08489383904b0a53871b52",
}

EXPECTED_BASE30_PRE20_DECISION_BARS: int = 91024
EXPECTED_BASE30_PRE20_BY_YEAR: Dict[int, int] = {
    2016: 20007,
    2017: 20040,
    2018: 23717,
    2019: 27260,
}

# ---------------------------------------------------------------------------
# Time Cutoff, Symbol Groups & Exact Spectrum
# ---------------------------------------------------------------------------

PRE20_START_SHANGHAI_SEC: int = 1451606400   # 2016-01-01 00:00:00 Shanghai wall clock
PRE20_CUTOFF_SHANGHAI_SEC: int = 1577836800  # 2020-01-01 00:00:00 Shanghai wall clock (exclusive)
PRE20_START_DATE: str = "2016-01-01"
PRE20_END_DATE: str = "2019-12-31"
PRE20_CUTOFF_DATE_EXCLUSIVE: str = "2020-01-01"

PRICE_SCALE: int = 10000
FLOAT_ABS_TOL: float = 1e-12
FLOAT_REL_TOL: float = 1e-12

MA_PERIODS_11: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
AUTHORIZED_ADJACENT_PAIRS_10: Tuple[Tuple[int, int], ...] = (
    (3, 5),
    (5, 10),
    (10, 20),
    (20, 35),
    (35, 50),
    (50, 60),
    (60, 120),
    (120, 168),
    (168, 300),
    (300, 600),
)
AUTHORIZED_PAIR_NAMES_10: Tuple[str, ...] = tuple(f"{a}_{b}" for a, b in AUTHORIZED_ADJACENT_PAIRS_10)

FAN_LAYERS_5: Tuple[Tuple[str, Tuple[int, ...]], ...] = (
    ("L0", (3, 5, 10)),
    ("L1", (20, 35)),
    ("L2", (50, 60)),
    ("L3", (120, 168)),
    ("L4", (300, 600)),
)
FAN_LAYER_NAMES_5: Tuple[str, ...] = tuple(name for name, _ in FAN_LAYERS_5)

PRICE_PATH_HORIZONS_6: Tuple[int, ...] = (3, 5, 10, 20, 35, 60)
TIMEFRAME_PARITY_MINUTES: Tuple[int, ...] = (5, 10, 15, 30, 60)

D10_SYMBOLS: Tuple[str, ...] = (
    "CZCE.OI",
    "CZCE.SA",
    "DCE.jm",
    "DCE.lh",
    "DCE.p",
    "INE.sc",
    "SHFE.ni",
    "SHFE.ru",
    "SHFE.sn",
    "SHFE.sp",
)
D10_MATURE_8: Tuple[str, ...] = (
    "CZCE.OI",
    "DCE.jm",
    "DCE.p",
    "INE.sc",
    "SHFE.ni",
    "SHFE.ru",
    "SHFE.sn",
    "SHFE.sp",
)
D10_SHORT_HISTORY: Tuple[str, ...] = ("CZCE.SA",)
D10_NOT_LISTED_PRE20: Tuple[str, ...] = ("DCE.lh",)

# ---------------------------------------------------------------------------
# Namespaces & Enums
# ---------------------------------------------------------------------------

CORE_MODULES_7: Tuple[str, ...] = (
    "CORE.MA_KINEMATICS",
    "CORE.MA_CONTRIBUTION",
    "CORE.MA_RELATION",
    "CORE.TEMPORAL_EVENTS",
    "CORE.PRICE_PATH_MINIMAL",
    "CORE.FAN_STRUCTURE",
    "CORE.MARKET_ACTIVITY",
)

LEGACY_FSM_IDS_12: Tuple[str, ...] = tuple(f"LEGACY.FSM_{i:02d}" for i in range(1, 13))

UNKNOWN_REASONS_8: Tuple[str, ...] = (
    "UNKNOWN_INSUFFICIENT_WARMUP",
    "UNKNOWN_GAP_BREAK_RESET",
    "UNKNOWN_INVALID_OHLC_OR_PLACEHOLDER",
    "UNKNOWN_ZERO_ATR_DENOMINATOR",
    "UNKNOWN_INCOMPLETE_TROUGH_WINDOW",
    "UNKNOWN_CONTRACT_CONTINUITY_BOUNDARY",
    "UNKNOWN_ME_PRECONDITION_UNMET",
    "UNKNOWN_UNAVAILABLE_EXTERNAL_CLOCK_SOURCE",
)

KINEMATICS_SIGN_STATES_10: Tuple[str, ...] = (
    "POS_ACCELERATING",
    "POS_DECELERATING",
    "POS_STABLE",
    "NEG_ACCELERATING",
    "NEG_DECELERATING",
    "NEG_STABLE",
    "FLAT_TURNING_POS",
    "FLAT_TURNING_NEG",
    "FLAT",
    "UNKNOWN",
)

CONTRIBUTION_REGIME_STATES_7: Tuple[str, ...] = (
    "ACTIVE_DOMINANT",
    "CO_DRIVEN",
    "PASSIVE_ROLLOFF_ONLY",
    "COUNTERACTED_ACTIVE_POS",
    "COUNTERACTED_ACTIVE_NEG",
    "NON_RECOVERING",
    "UNKNOWN",
)

RECOVERY_WINDOW_STATES_4: Tuple[str, ...] = (
    "RECOVERING_FROM_TROUGH",
    "AT_RUNNING_TROUGH",
    "FIXED_K_WINDOW",
    "UNKNOWN",
)

PAIR_RELATION_STATES_8: Tuple[str, ...] = (
    "ORDERED_WIDENING",
    "ORDERED_NARROWING",
    "ORDERED_STABLE",
    "INVERTED_WIDENING",
    "INVERTED_NARROWING",
    "INVERTED_STABLE",
    "TOUCH",
    "UNKNOWN",
)

TEMPORAL_LIFECYCLE_STATES_5: Tuple[str, ...] = (
    "NEVER_WEAK",
    "WEAK_UNRECOVERED",
    "RECOVERED",
    "RECOVERED_THEN_FAILED",
    "UNKNOWN",
)

PROPAGATION_TOPOLOGY_LABELS: Tuple[str, ...] = (
    "MODE_1_FAST_LEAD_OUTWARD",
    "MODE_2_MID_OUTWARD_DOME_CAP",
    "MODE_3_NESTED_SUB_ARC_IN_MACRO_ARC",
    "MODE_4_SAME_BAR_MULTI_LAYER_RECOVERY",
    "MODE_5_FAST_S_UNDER_MID_NEVER_WEAK",
    "MODE_6_INVERTED_ORDER_CONDUCTION",
    "MODE_7_RECOVER_THEN_FAIL_ROUNDTRIP",
    "OTHER_VALID_TOPOLOGY",
    "MULTI_TOPOLOGY",
    "PARTIALLY_OBSERVED",
    "UNKNOWN",
)

FAN_LAYER_COVERAGE_STATES_3: Tuple[str, ...] = ("READY", "PARTIAL", "UNKNOWN")

ME_ACTIVITY_STATES_7: Tuple[str, ...] = (
    "ACTIVE_QUIET",
    "ACTIVE_NOISY",
    "INACTIVE_BG",
    "UNKNOWN_WARMUP",
    "UNKNOWN_ZERO_DENOM",
    "UNKNOWN_GAP_BREAK",
    "UNKNOWN_INVALID",
)

ME_PULLBACK_QUIET_SCHEMA_STATES_7: Tuple[str, ...] = (
    "TRUE",
    "FALSE",
    "UNKNOWN_BG_INACTIVE",
    "UNKNOWN_BG_MISSING",
    "UNKNOWN_PB_TOO_SHORT",
    "UNKNOWN_PB_ZERO_DENOM",
    "UNKNOWN_INVALID_ANCHOR",
)

ME_PULLBACK_QUIET_L2_V1_STATES_7: Tuple[str, ...] = (
    "TRUE",
    "FALSE",
    "UNKNOWN_DATA_INVALID",
    "UNKNOWN_LIMIT_CONFLICT",
    "UNKNOWN_AGE_LT_2",
    "UNKNOWN_INSUFFICIENT_HISTORY",
    "UNKNOWN_ZERO_PUSH_MEDIAN_RANGE",
)

FORBIDDEN_INPUT_COLUMNS: FrozenSet[str] = frozenset(
    {
        "future_return",
        "first_passage",
        "real_y",
        "pnl",
        "future_extreme",
        "future_segment_end",
        "rem_bars_same_contract_lt2024",
        "rem_bars_within_dom_window",
        "volume",
        "open_interest",
        "order_flow",
        "option_surface",
        "outcome_side_table",
        "exit_candles",
        "post_entry_evolution",
    }
)

# ---------------------------------------------------------------------------
# Frozen BASE30 / POOL30 Constants (Zero-Drift Compat)
# ---------------------------------------------------------------------------

ME_LOCAL_K: int = 5
ME_BG_B: int = 80
ME_ACTIVE_TICK_MIN: int = 2
ME_ACTIVE_BG_RATIO_MIN_NUM: int = 3
ME_ACTIVE_BG_RATIO_MIN_DEN: int = 5
ME_LOCAL_BG_MEDIAN_RATIO_MAX_NUM: int = 1
ME_LOCAL_BG_MEDIAN_RATIO_MAX_DEN: int = 2
ME_DORMANT_NARROW_TICK_MAX: int = 2
ME_DORMANT_NARROW_RATIO_MIN_NUM: int = 9
ME_DORMANT_NARROW_RATIO_MIN_DEN: int = 10
ME_DORMANT_NET_DISP_TICKS_MAX: int = 4

LOCK_RANGE_TICKS_MAX: int = 2
LOCK_CONT_BAND_TICKS: int = 2
LOCK_ONSET_1BAR_ATR14_MULT: int = 3
LOCK_ONSET_1BAR_MIN_TICKS: int = 10
LOCK_ONSET_3BAR_ATR14_MULT: int = 4
LOCK_ONSET_3BAR_MIN_TICKS: int = 15
LOCK_ONSET_NO_ATR_MIN_TICKS: int = 20

ATR_SAFE_FLOOR_A_TICKS: int = 2
ATR_SAFE_FLOOR_B_NUM: int = 1
ATR_SAFE_FLOOR_B_DEN: int = 4
FEE_BUFFER_MULT: float = 1.03

# POOL30 S-FSM frozen constants (for Stage C S_SUBOPPORTUNITIES_PRE20 view)
PUSH_WINDOW: int = 8
PULLBACK_MAX_BARS: int = 8
COMMON_ANCHOR_AGE: int = 4
PRIMARY_HORIZON: int = 8
QUIET_MIN_BARS: int = 2
A_PUSH_D_MIN: float = 1.0
A_PUSH_ER8_MIN: float = 0.50

# ---------------------------------------------------------------------------
# Anti-Collapse Thresholds (§4.3 & R19)
# ---------------------------------------------------------------------------

ANTI_COLLAPSE_DEGENERACY_ALARM: float = 0.995
ANTI_COLLAPSE_ENTROPY_ALARM: float = 0.05
ANTI_COLLAPSE_EFF_RANK_RATIO_ALARM: float = 0.10
CONTRIBUTION_THEORETICAL_DIM_R19: int = 12  # 1 (rank-1 active) + 11 (per-MA rolloff)

# ---------------------------------------------------------------------------
# CR-13 / CR-14 / DUP_09 / DUP_10 Firewall Registry (NB-CODEX-INV-01)
# ---------------------------------------------------------------------------

FORBIDDEN_IMPORT_PREFIXES: Tuple[str, ...] = (
    "quant_lib.entries",
    "quant_lib.exits",
    "quant_lib.strategies",
    "quant_lib.regimes",
    "quant_lib.self_learner",
    "quant_lib.diagnostics",
    "quant_lib.backtests",
    "quant_lib",
    "strategy_research_v2",
    "work.evo_d13_g0_base30_v1",
    "work.evo_d13_l2_pool30_v1",
    "work.evo_d13_l2_step3a_entry30_v1",
)

CR14_RETIRED_EXACT_PATHS_8: Tuple[str, ...] = (
    "quant_lib/regimes/multi_ma_s_fsm/gate12_dacb_audit.py",
    "quant_lib/regimes/multi_ma_s_fsm/gate12_evo12_audit.py",
    "quant_lib/regimes/multi_ma_s_fsm/gate12_evo_step_a_audit.py",
    "quant_lib/regimes/multi_ma_s_fsm/gate12_v3_audit.py",
    "quant_lib/regimes/multi_ma_s_fsm/gate1_samples_check.py",
    "quant_lib/regimes/multi_ma_s_fsm/gate2_bigstage_audit.py",
    "quant_lib/regimes/pocket_drop_s_fsm/gate12_funnel_and_slotc_audit.py",
    "quant_lib/entries/s_curve/gemini_10-20/sma10_sma20_agent_pack/run_agent_benchmark.py",
)

CR14_RETIRED_BASENAMES_8: Tuple[str, ...] = (
    "gate12_dacb_audit",
    "gate12_evo12_audit",
    "gate12_evo_step_a_audit",
    "gate12_v3_audit",
    "gate1_samples_check",
    "gate2_bigstage_audit",
    "gate12_funnel_and_slotc_audit",
    "run_agent_benchmark",
)

DUP09_FORBIDDEN_CORE_TOKENS: Tuple[str, ...] = (
    "ema5",
    "echo_uf",
    "Design_2025_2026",
)

# Pure stdlib allowlist for src/core/ and verify.py --public
STDLIB_ALLOWED_MODULES: FrozenSet[str] = frozenset(
    {
        "__future__",
        "argparse",
        "ast",
        "bisect",
        "collections",
        "contextlib",
        "copy",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "functools",
        "hashlib",
        "io",
        "itertools",
        "json",
        "math",
        "os",
        "pathlib",
        "random",
        "re",
        "shutil",
        "stat",
        "statistics",
        "struct",
        "sys",
        "tempfile",
        "textwrap",
        "threading",
        "time",
        "tokenize",
        "typing",
        "unittest",
        "zipfile",
        "zlib",
    }
)
