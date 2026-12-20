"""Frozen contract constants, W23-G0 denominators, frozen-pool declarations, and protocol bindings for W23-P0."""

from __future__ import annotations

from typing import Any, Dict, FrozenSet, Tuple

CARD_ID: str = "W23-P0"
PROTOCOL_VERSION: str = "LC5-EVO-D1.2.1-W23-P0-V1"
MODEL_VERSION: str = "w23_p0_pregate_v1"
RUN_ID: str = "w23_p0_v1"
EXPOSURE_ID: str = "W23-P0_BLIND_FIVE_AXIS_PREGATE_V1"
SANDBOX_REL: str = "work/evo_w23_p0_pregate_v1"
BRANCH_NAME: str = "codex/stop-r2p1-closure-archive"

CP5_BASELINE_SHA: str = "8d65cf6abfd56ed9935862685aeca8825870b1b9"
CAL_REV1_R2_COMMIT_SHA: str = "af9fe598dd0a12981cbe676f371bca7131bb6cab"
W23_G0_COMMIT_SHA: str = "ae22e69de4208976d7741ff89f55b5552fbf5658"
ACTUAL_PARENT_SHA: str = "cfc4f61c99e8e57b9e726a6a314cac7deab93819"

CLOSE_REL: str = "contract/D1_2_1_CLOSE.md"
ANTIGRAVITY_REL: str = "contract/D1_2_1_ANTIGRAVITY.md"
CLOSE_SHA256: str = "1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775"
ANTIGRAVITY_SHA256: str = "7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7"

REV1_1_REL: str = "handoff/lifecycle_to_batch5_20261216/ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md"
REV1_1_SHA256: str = "8f150294e072dacc7a8ea634b0ce53b481c9da8a0b94e3631abafca4308100a6"
BLUEPRINT_RC2_1_REL: str = "handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md"
BLUEPRINT_RC2_1_SHA256: str = "8496663e3e46f5491ae38f09ca81cda5b52b89029e774b7fcc2329f25a24a5fd"
D1_2_REL: str = "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md"
D1_2_SHA256: str = "b37773710868900c5d9b75862317d2dfba1c692b16fdb780580df13869dec407"
CAL_V2_REL: str = "work/evo_cal_rev1_v3/src/calibration_v2.py"
CAL_V2_SHA256: str = "2a89d24e158608da611fb7a93a85bea3d86ca5974ec02b26d9f779df43cfb843"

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
OUTER_FOLD_IDS: Tuple[str, ...] = (
    "outer_2020_train",
    "outer_2020_val",
    "outer_2021_train",
    "outer_2021_val",
    "outer_2022_train",
    "outer_2022_val",
    "outer_2023_train",
    "outer_2023_val",
)
OUTER_TRAIN_FOLD_IDS: Tuple[str, ...] = (
    "outer_2020_train",
    "outer_2021_train",
    "outer_2022_train",
    "outer_2023_train",
)
OUTER_VAL_FOLD_IDS: Tuple[str, ...] = (
    "outer_2020_val",
    "outer_2021_val",
    "outer_2022_val",
    "outer_2023_val",
)
SIDES: Tuple[int, ...] = (1, -1)

PRICE_SCALE: int = 10000
LOOKBACK_WINDOW_BARS: int = 32
H_HORIZON: int = 32
PURGE_BUFFER_BARS: int = 4

# Pre-registered Rev1.1 / D1.2.1 hard constants
BLIND_TUNABLE_GEOMETRY_SLOTS: int = 0
MIN_CAPACITY_EVENTS_PER_FOLD: int = 500
MIN_NONOVERLAP_CLUSTERS_PER_FOLD: int = 100
G1_DELTA: float = 0.010
G1_ALPHA: float = 0.05
G1_POWER: float = 0.80
M_W_FAMILY_LOWER_BOUND: int = 15
M_PREREGISTERED: int = 15
M_SENSITIVITY_SCENARIOS: Tuple[int, ...] = (15, 16, 20, 24, 30)

# Surviving W23 pools evaluated independently (ZERO OR merging)
SURVIVING_POOLS: Tuple[str, ...] = ("arc_observe", "sprint_observe")

# Frozen upstream W23-G0 commitments verified before any feature extraction
W23_G0_INPUT_MANIFEST_SHA256: str = "755d0a05a2db20c759cb96158103f562cb8da3faccd2e2e6a6a444b3cca52906"
W23_G0_PRIVATE_COMMITMENTS: Dict[str, Dict[str, Any]] = {
    "events.jsonl.gz": {
        "rows": 30794,
        "canonical_sha256": "27d7e68c3971a9a0e525a302bdacbe93fe05a9f91f73590605c3a345ae709961",
    },
    "clock_index.jsonl.gz": {
        "rows": 268460,
        "canonical_sha256": "e0bb0608ae3536f8c2ab54c6f12862c2fb4af8fbd8e677e8d45f10dea1bdcb1f",
    },
    "fold_mapping.jsonl.gz": {
        "rows": 297941,
        "canonical_sha256": "07fa36aa7d466caf77d6efd603c28b5ebfac6a2b916be06b960ecc8b72c4c6ad",
    },
}

# Frozen exact W23-G0 denominators inherited 100% verbatim (0 drops allowed)
W23_G0_FROZEN_DENOMINATORS: Dict[str, Dict[str, Any]] = {
    "arc_observe": {
        "family": "arc",
        "N_opp": 4939,
        "N_A": 4919,
        "N_H32": 4903,
        "N_opp_long": 2354,
        "N_opp_short": 2585,
        "binding_fold": "outer_2020_val",
        "binding_fold_n_fold": 606,
        "binding_fold_nonoverlap_t32": 273,
        "outer_folds": {
            "outer_2020_train": {"N_opp": 2097, "N_A": 2080, "N_H32": 2080, "N_fold": 2064, "nonoverlap_t32": 902},
            "outer_2020_val": {"N_opp": 618, "N_A": 618, "N_H32": 617, "N_fold": 606, "nonoverlap_t32": 273},
            "outer_2021_train": {"N_opp": 2715, "N_A": 2698, "N_H32": 2697, "N_fold": 2685, "nonoverlap_t32": 1180},
            "outer_2021_val": {"N_opp": 771, "N_A": 768, "N_H32": 768, "N_fold": 753, "nonoverlap_t32": 312},
            "outer_2022_train": {"N_opp": 3486, "N_A": 3466, "N_H32": 3465, "N_fold": 3449, "nonoverlap_t32": 1496},
            "outer_2022_val": {"N_opp": 724, "N_A": 724, "N_H32": 723, "N_fold": 713, "nonoverlap_t32": 304},
            "outer_2023_train": {"N_opp": 4210, "N_A": 4190, "N_H32": 4188, "N_fold": 4176, "nonoverlap_t32": 1803},
            "outer_2023_val": {"N_opp": 729, "N_A": 729, "N_H32": 715, "N_fold": 715, "nonoverlap_t32": 308},
        },
    },
    "sprint_observe": {
        "family": "sprint_breath",
        "N_opp": 5391,
        "N_A": 5391,
        "N_H32": 5371,
        "N_opp_long": 2757,
        "N_opp_short": 2634,
        "binding_fold": "outer_2020_val",
        "binding_fold_n_fold": 689,
        "binding_fold_nonoverlap_t32": 261,
        "outer_folds": {
            "outer_2020_train": {"N_opp": 1930, "N_A": 1930, "N_H32": 1930, "N_fold": 1916, "nonoverlap_t32": 734},
            "outer_2020_val": {"N_opp": 702, "N_A": 702, "N_H32": 700, "N_fold": 689, "nonoverlap_t32": 261},
            "outer_2021_train": {"N_opp": 2632, "N_A": 2632, "N_H32": 2630, "N_fold": 2617, "nonoverlap_t32": 999},
            "outer_2021_val": {"N_opp": 932, "N_A": 932, "N_H32": 932, "N_fold": 920, "nonoverlap_t32": 330},
            "outer_2022_train": {"N_opp": 3564, "N_A": 3564, "N_H32": 3562, "N_fold": 3549, "nonoverlap_t32": 1333},
            "outer_2022_val": {"N_opp": 900, "N_A": 900, "N_H32": 899, "N_fold": 883, "nonoverlap_t32": 327},
            "outer_2023_train": {"N_opp": 4464, "N_A": 4464, "N_H32": 4461, "N_fold": 4444, "nonoverlap_t32": 1665},
            "outer_2023_val": {"N_opp": 927, "N_A": 927, "N_H32": 910, "N_fold": 910, "nonoverlap_t32": 328},
        },
    },
}

# Frozen exact W23-G0 prior-year sprint r10 90th-percentile rational thresholds
W23_G0_SPRINT_THETA_EXACT: Dict[int, Tuple[int, int]] = {
    2017: (639, 2467),
    2018: (448, 1723),
    2019: (8, 31),
    2020: (399, 1546),
    2021: (6, 23),
    2022: (39, 146),
    2023: (1079, 3981),
}

# Explicit frozen declarations for three failed-capacity pools + D1.2 §10.4 local subtask
FROZEN_POOLS_DECLARATION: Dict[str, Dict[str, Any]] = {
    "s_bend_observe": {
        "family": "s_bend",
        "w23_g0_binding_fold": "outer_2020_val",
        "w23_g0_min_outer_val_n_fold": 468,
        "status": "HOLD_CAPACITY_FROZEN",
        "promotable": False,
        "merge_or_allowed": False,
        "reason": "W23-G0 outer_2020_val N_fold=468 < 500 hard capacity gate",
    },
    "s_bend_confirm": {
        "family": "s_bend",
        "w23_g0_binding_fold": "outer_2020_val",
        "w23_g0_min_outer_val_n_fold": 251,
        "status": "HOLD_CAPACITY_FROZEN",
        "promotable": False,
        "merge_or_allowed": False,
        "reason": "W23-G0 outer_2020_val N_fold=251 < 500 hard capacity gate",
    },
    "rail_switch_observe": {
        "family": "rail_switch",
        "w23_g0_binding_fold": "outer_2020_val",
        "w23_g0_min_outer_val_n_fold": 472,
        "status": "HOLD_CAPACITY_FROZEN",
        "promotable": False,
        "merge_or_allowed": False,
        "reason": "W23-G0 outer_2020_val N_fold=472 < 500 hard capacity gate",
    },
    "d12_sec10_4_local_expansion_subtask": {
        "family": "s_bend",
        "depends_on_pool": "s_bend_observe",
        "w23_g0_binding_fold": "outer_2020_val",
        "w23_g0_min_outer_val_n_fold": 468,
        "status": "HOLD_CAPACITY_FROZEN",
        "promotable": False,
        "merge_or_allowed": False,
        "reason": "Depends on s_bend_observe (468 < 500); remains frozen with p=1.0 placeholder in W_SLOT_11",
    },
}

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

DCE_P_HISTORICAL_FOOTNOTE: Dict[str, Any] = {
    "incident_id": "INC-E01-S2-01",
    "symbol": "DCE.p",
    "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
    "source_ref": "shotcut/conversations/2026-12-16_e01_data_bridge_closure_archive.md#L48",
    "dce_p_d_domain_eligible": True,
    "w23_p0_new_post_2023_exposure": 0,
}

NOT_MEASURED_FIELDS: Tuple[str, ...] = (
    "real_labels",
    "real_class_counts",
    "real_base_rate",
    "real_power",
    "real_auc",
    "real_p_value",
    "real_pnl",
    "real_win_rate",
    "real_mfe",
)

FORBIDDEN_MEASURED_KEYS: FrozenSet[str] = frozenset(
    {
        "real_labels",
        "real_class_counts",
        "real_base_rate",
        "real_power",
        "real_auc",
        "real_p_value",
        "real_pnl",
        "real_win_rate",
        "real_mfe",
        "real_mae",
        "y_primary",
        "y_true",
        "y_label",
        "y_outcome",
        "future_return",
        "net_advance_h32",
        "r_h32",
    }
)

# Advisory disclosure (ADVISORY-W23P0-01): constant positive scale convention for g_norm / h_norm
OPENING_SCALE_DISCLOSURE: Dict[str, Any] = {
    "advisory_id": "ADVISORY-W23P0-01",
    "w23_p0_formula_g_norm": "s * (MA10 - MA20) / (ATR60 * sqrt(10 / 20))",
    "w23_p0_formula_h_norm": "s * (MA20 - MA35) / (ATR60 * sqrt(20 / 35))",
    "rc21_sec3_3_cross_pair_formula": "s * (MA_p - MA_q) / (ATR60 * sqrt(max(p, q) / 20))",
    "constant_ratio_g_norm_over_rc21": 1.4142135623730951,  # sqrt(2)
    "constant_ratio_h_norm_over_rc21": 1.75,                # sqrt(35/20) / sqrt(20/35) = 35/20
    "impact_on_mirror_and_iqr_distance": "ZERO (positive constant scaling preserves additive mirror invariance, fold-only median/IQR Axis-5 Manhattan distances, and single-pool linear models)",
    "downstream_w24_cross_pair_note": "When comparing raw opening magnitudes across heterogeneous MA pairs in downstream W24/P1, rescale by 1/sqrt(2) for g_norm and 20/35 for h_norm to match RC2.1 §3.3 sqrt(max(p,q)/20).",
}
