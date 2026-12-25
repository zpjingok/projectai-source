"""Frozen contract constants, D10 whitelist, and protocol bindings for W23-G0."""

from __future__ import annotations

from typing import Dict, FrozenSet, Tuple

CARD_ID: str = "W23-G0"
PROTOCOL_VERSION: str = "LC5-EVO-D1.2.1-W23-G0-V1"
MODEL_VERSION: str = "w23_g0_rules_v1"
RUN_ID: str = "w23_g0_v1"
EXPOSURE_ID: str = "W23-G0_BLIND_CENSUS_V1"
SANDBOX_REL: str = "work/evo_w23_census_v1"
BRANCH_NAME: str = "codex/stop-r2p1-closure-archive"

CP5_BASELINE_SHA: str = "8d65cf6abfd56ed9935862685aeca8825870b1b9"
ACTUAL_PARENT_SHA: str = "8486a39f266e97a51c4f082a3b2fa168c64694a3"

CLOSE_REL: str = "contract/D1_2_1_CLOSE.md"
ANTIGRAVITY_REL: str = "contract/D1_2_1_ANTIGRAVITY.md"
CLOSE_SHA256: str = "1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775"
ANTIGRAVITY_SHA256: str = "7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7"

CP5_SIGNOFF_REF_PATH: str = "handoff/lifecycle_to_batch5_20261216/CP5_GEMINI_REVISION_REVIEW.md"
CP5_SIGNOFF_REF_SECTION: str = "D"
CP5_SIGNOFF_SECTION_SHA256: str = "3b6f24dff6ffb275d5ec2222e94fd620f849977af2e4c97f6ebf52eeddd781ca"
CP5_GATE_PATH: str = "work/LC5_EVO_CHECKPOINT_GATE.md"
CP5_GATE_PARENT_STATUS: str = "PENDING_CLOUD_GEMINI_FINAL_SIGNOFF"

LEDGER_REL: str = "runs/evolution_ledger.jsonl"
LEDGER_FROZEN_LINES: int = 345
LEDGER_FROZEN_SHA256: str = "00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91"

D_CUTOFF_SHANGHAI_SEC: int = 1704067200
SHANGHAI_UTC_OFFSET_SEC: int = 28800
D_CUTOFF_UTC_SEC: int = D_CUTOFF_SHANGHAI_SEC - SHANGHAI_UTC_OFFSET_SEC  # 1704038400
D_START_2016_SHANGHAI_SEC: int = 1451606400
SYNC_30D_WINDOW_SEC: int = 30 * 86400  # 2592000

YEAR_START_SHANGHAI: Dict[int, int] = {
    2016: 1451606400,
    2017: 1483228800,
    2018: 1514764800,
    2019: 1546300800,
    2020: 1577836800,
    2021: 1609459200,
    2022: 1640995200,
    2023: 1672531200,
    2024: 1704067200,
}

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
D10_SYMBOLS_SET: FrozenSet[str] = frozenset(D10_SYMBOLS)
FORBIDDEN_SYMBOLS_T5: FrozenSet[str] = frozenset({"CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"})
FORBIDDEN_SYMBOLS_GOLD_SILVER: FrozenSet[str] = frozenset({"SHFE.au", "SHFE.ag"})

YEARS: Tuple[int, ...] = (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023)
OUTER_VAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)
SIDES: Tuple[int, ...] = (1, -1)

PRICE_SCALE: int = 10000
H_HORIZON: int = 32
PURGE_BUFFER_BARS: int = 4
H_PURGE_TOTAL: int = H_HORIZON + PURGE_BUFFER_BARS  # 36

MIN_CAPACITY_EVENTS_PER_FOLD: int = 500
MIN_CLASS_EVENTS: int = 100
G1_DELTA: float = 0.010
G1_ALPHA: float = 0.05
G1_POWER: float = 0.80
M_LOWER_BOUND: int = 15
M_SCENARIOS: Tuple[int, ...] = (1, 4, 15, 16, 20, 24, 30)
SYNTHETIC_BASE_RATES: Tuple[float, ...] = (0.2, 0.5, 0.8)

FAMILIES: Tuple[str, ...] = ("s_bend", "arc", "sprint_breath", "rail_switch")

# Primary entry/observation pools evaluated independently under the 500-per-fold capacity gate
# (s_bend retains BOTH s_bend_observe and s_bend_confirm independently per D1.2 §10.4).
PRIMARY_CAPACITY_POOLS: Tuple[str, ...] = (
    "s_bend_observe",
    "s_bend_confirm",
    "arc_observe",
    "sprint_observe",
    "rail_switch_observe",
)

ALL_EVENT_TYPES: Tuple[str, ...] = (
    "s_bend_observe",
    "s_bend_confirm",
    "arc_observe",
    "arc_confirm",
    "sprint_observe",
    "sprint_breath_rail_held",
    "sprint_breath_rail_broken",
    "rail_switch_observe",
    "rail_switch_recover",
    "rail_switch_outer_break",
    "rail_switch_conflict",
)

EVENT_TYPE_TO_FAMILY: Dict[str, str] = {
    "s_bend_observe": "s_bend",
    "s_bend_confirm": "s_bend",
    "arc_observe": "arc",
    "arc_confirm": "arc",
    "sprint_observe": "sprint_breath",
    "sprint_breath_rail_held": "sprint_breath",
    "sprint_breath_rail_broken": "sprint_breath",
    "rail_switch_observe": "rail_switch",
    "rail_switch_recover": "rail_switch",
    "rail_switch_outer_break": "rail_switch",
    "rail_switch_conflict": "rail_switch",
}

EVENT_TYPE_TO_STAGE: Dict[str, str] = {
    "s_bend_observe": "observe",
    "s_bend_confirm": "confirm",
    "arc_observe": "observe",
    "arc_confirm": "confirm",
    "sprint_observe": "observe",
    "sprint_breath_rail_held": "update",
    "sprint_breath_rail_broken": "update",
    "rail_switch_observe": "observe",
    "rail_switch_recover": "update",
    "rail_switch_outer_break": "update",
    "rail_switch_conflict": "update",
}

RELEASE_SEQ_MAP: Dict[str, int] = {et: idx for idx, et in enumerate(ALL_EVENT_TYPES)}

REQUIRED_EVENT_FIELDS: Tuple[str, ...] = (
    "run_id",
    "protocol_hash",
    "source_hash",
    "domain",
    "fold",
    "model_version",
    "cutoff",
    "exposure_id",
    "market_event_id",
    "event_id",
    "origin",
    "symbol",
    "contract",
    "tf",
    "side",
    "clock_id",
    "bar",
    "t_observe",
    "t_confirm",
    "available_at",
    "release_seq",
    "causal_wave_key",
    "event_type",
    "state_age",
    "parent_event_id",
    "dependency_interval",
    "availability_mask",
    "reject_reason",
)

PUBLIC_EXACT_FILES: FrozenSet[str] = frozenset(
    {
        "contract/D1_2_1_CLOSE.md",
        "contract/D1_2_1_ANTIGRAVITY.md",
        "SCOPE.json",
        "verify.py",
        "commands.txt",
        "REPORT.md",
        "evidence/summary.json",
        "evidence/audit.json",
        "evidence/checks.json",
        "ARTIFACT_MANIFEST.json",
    }
)

LOCAL_ONLY_NAMES: FrozenSet[str] = frozenset(
    {
        "ATTEMPT_LEDGER.jsonl",
        "AUTHORIZATION.md",
        "PROTOCOL.json",
        "INPUT_MANIFEST.json",
        "BUDGET.json",
        "EXPOSURE.json",
        "FOLD_PROOF.json",
        "INCIDENT.md",
        "PROTECTED_BEFORE.json",
        "PROTECTED_AFTER.json",
        "PROTECTED_RECONCILE.json",
    }
)

FORBIDDEN_UNISSUED_NAMES: FrozenSet[str] = frozenset(
    {
        "REDTEAM_PRIOR_SEAL.json",
        "INDEPENDENT_REVIEW_LOCAL.md",
        "DELIVERY.json",
    }
)

DCE_P_HISTORICAL_FOOTNOTE: Dict[str, object] = {
    "incident_id": "INC-E01-S2-01",
    "symbol": "DCE.p",
    "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
    "source_ref": "shotcut/conversations/2026-12-16_e01_data_bridge_closure_archive.md#L48",
    "dce_p_d_domain_eligible": True,
    "w23_g0_new_post_2023_exposure": 0,
}

NOT_MEASURED_FIELDS: Tuple[str, ...] = (
    "real_labels",
    "real_class_counts",
    "real_power",
    "real_auc",
    "real_pnl",
    "real_win_rate",
    "real_mfe",
)
