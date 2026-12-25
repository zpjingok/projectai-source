"""Frozen contract bindings, upstream commitments, 22-slot CAL-REV1-R2 manifest, and constants for W23-P1.

Pure Python 3.9+ stdlib ONLY. Zero host paths.
"""

from __future__ import annotations

from typing import Any, Dict, FrozenSet, Tuple

CARD_ID: str = "W23-P1"
PROTOCOL_VERSION: str = "LC5-EVO-D1.2.1-W23-P1-V1"
MODEL_VERSION: str = "w23_p1_cal_rev1_r2_v1"
RUN_ID: str = "w23_p1_v1"
EXPOSURE_ID: str = "W23-P1_SYNTHETIC_CALIBRATION_ZERO_REAL_Y_V1"
SANDBOX_REL: str = "work/evo_w23_p1_calibration_v1"
BRANCH_NAME: str = "codex/stop-r2p1-closure-archive"

CP5_BASELINE_SHA: str = "8d65cf6abfd56ed9935862685aeca8825870b1b9"
CAL_REV1_R2_COMMIT_SHA: str = "af9fe598dd0a12981cbe676f371bca7131bb6cab"
W23_G0_COMMIT_SHA: str = "ae22e69de4208976d7741ff89f55b5552fbf5658"
W23_P0_COMMIT_SHA: str = "034b6f19"
ACTUAL_PARENT_SHA: str = "b35dcf2d5d0a268db720f2e1e692a064bf8b2d06"

CLOSE_REL: str = "contract/D1_2_1_CLOSE.md"
ANTIGRAVITY_REL: str = "contract/D1_2_1_ANTIGRAVITY.md"
CAL_V2_LOCAL_REL: str = "src/calibration_v2.py"
CAL_V2_UPSTREAM_REL: str = "work/evo_cal_rev1_v3/src/calibration_v2.py"

CLOSE_SHA256: str = "1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775"
ANTIGRAVITY_SHA256: str = "7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7"
BLUEPRINT_RC2_1_SHA256: str = "8496663e3e46f5491ae38f09ca81cda5b52b89029e774b7fcc2329f25a24a5fd"
D1_2_SHA256: str = "b37773710868900c5d9b75862317d2dfba1c692b16fdb780580df13869dec407"
REV1_1_SHA256: str = "8f150294e072dacc7a8ea634b0ce53b481c9da8a0b94e3631abafca4308100a6"
CP5_REVIEW_SHA256: str = "5ce9acfd27091ac63561fcf0296b76772ccaa0d41f8811ef9bc807161717463f"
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
SYNC_30D_SEC: int = 30 * 86400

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
YEARS: Tuple[int, ...] = (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023)
OUTER_VAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)

# Frozen model & G1 statistical parameters (ZERO blind tuning)
BLIND_TUNABLE_GEOMETRY_SLOTS: int = 0
C_GRID: Tuple[float, ...] = (0.003, 0.01, 0.03, 0.1, 0.3, 1.0)
IRLS_TOL: float = 1e-8
IRLS_MAX_ITERS: int = 50
IRLS_ARMIJO_C1: float = 1e-4

G1_DELTA: float = 0.010
G1_TWO_DELTA: float = 0.020
G1_ALPHA: float = 0.05
G1_POWER: float = 0.80
M_W_FAMILY_LOWER_BOUND: int = 15
M_PREREGISTERED: int = 15
M_SENSITIVITY_SCENARIOS: Tuple[int, ...] = (15, 16, 20, 24, 30)
G1_MIN_POSITIVE_YEARS: int = 3
G1_LOSO_MIN_RETENTION: float = 0.60

V3A_MAX_ABS_BIAS: float = 0.003
V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE: float = 0.80

P1_POWER_BOUNDS: Tuple[Tuple[float, float], ...] = ((0.0, 2.0),)
P1_POWER_DIRECTION: Tuple[int, ...] = (1,)
P1_MAX_TOTAL_SEARCH_DRAWS: int = 65536
P1_MAX_CONFIRM_DRAWS: int = 16384
P2_SCALE_MULTIPLIER: float = 3.5

# Budget caps (M tier total: 240 min / 16 core-h; Builder <= 80%: 192 min / 12.8 core-h)
BUDGET_CAPS: Dict[str, Any] = {
    "tier": "M",
    "total_wall_minutes": 240.0,
    "builder_wall_minutes": 192.0,
    "total_cpu_core_hours": 16.0,
    "builder_cpu_core_hours": 12.8,
    "redteam_reserve_fraction_min": 0.20,
    "max_parallel_workers": 4,
    "max_ram_gib": 8.0,
    "max_temp_disk_gib": 10.0,
    "max_retained_disk_gib": 0.25,
    "gpu_devices": 0,
    "science_tickets": 0,
}

# Frozen upstream W23-G0 and W23-P0 private .jsonl.gz commitments
UPSTREAM_COMMITMENTS: Dict[str, Dict[str, Any]] = {
    "work/evo_w23_census_v1/private_local/events.jsonl.gz": {
        "rows": 30794,
        "canonical_sha256": "27d7e68c3971a9a0e525a302bdacbe93fe05a9f91f73590605c3a345ae709961",
    },
    "work/evo_w23_census_v1/private_local/fold_mapping.jsonl.gz": {
        "rows": 297941,
        "canonical_sha256": "07fa36aa7d466caf77d6efd603c28b5ebfac6a2b916be06b960ecc8b72c4c6ad",
    },
    "work/evo_w23_census_v1/private_local/clock_index.jsonl.gz": {
        "rows": 268460,
        "canonical_sha256": "e0bb0608ae3536f8c2ab54c6f12862c2fb4af8fbd8e677e8d45f10dea1bdcb1f",
    },
    "work/evo_w23_p0_pregate_v1/private_local/arc_observe_features_p0.jsonl.gz": {
        "rows": 4939,
        "canonical_sha256": "45217529aea97c043398741606108476e6bf69e22b133fb69d208b09d8a57f6c",
    },
    "work/evo_w23_p0_pregate_v1/private_local/sprint_observe_features_p0.jsonl.gz": {
        "rows": 5391,
        "canonical_sha256": "8dd7385a789b2e96a4a544da42b3607531ab57caeaeaf4e665e46137acdbc49f",
    },
}

# Exact inherited W23-G0 outer-fold eligible counts
W23_G0_OUTER_COUNTS: Dict[str, Dict[str, int]] = {
    "arc_observe": {
        "outer_2020_train": 2064,
        "outer_2020_val": 606,
        "outer_2021_train": 2685,
        "outer_2021_val": 753,
        "outer_2022_train": 3449,
        "outer_2022_val": 713,
        "outer_2023_train": 4176,
        "outer_2023_val": 715,
    },
    "sprint_observe": {
        "outer_2020_train": 1916,
        "outer_2020_val": 689,
        "outer_2021_train": 2617,
        "outer_2021_val": 920,
        "outer_2022_train": 3549,
        "outer_2022_val": 883,
        "outer_2023_train": 4444,
        "outer_2023_val": 910,
    },
}

# Two independent surviving pools (NO OR merging)
SURVIVING_CARDS: Dict[str, Dict[str, Any]] = {
    "W23_ARC_G1": {
        "card_id": "W23_ARC_G1",
        "pool": "arc_observe",
        "family": "arc",
        "w_slot_id": "W_SLOT_06",
        "seed_root": "W23_ARC_G1_20261220",
        "m_preregistered": M_PREREGISTERED,
        "delta": G1_DELTA,
        "two_delta": G1_TWO_DELTA,
        "independent_pool_no_or_merge": True,
    },
    "W23_SPRINT_G1": {
        "card_id": "W23_SPRINT_G1",
        "pool": "sprint_observe",
        "family": "sprint_breath",
        "w_slot_id": "W_SLOT_07",
        "seed_root": "W23_SPRINT_G1_20261220",
        "m_preregistered": M_PREREGISTERED,
        "delta": G1_DELTA,
        "two_delta": G1_TWO_DELTA,
        "independent_pool_no_or_merge": True,
    },
}

CARD_ORDER: Tuple[str, ...] = ("W23_ARC_G1", "W23_SPRINT_G1")

# Frozen pools + D1.2 §10.4 subtask (retained at p=1.0 in m=15)
FROZEN_POOLS_DECLARATION: Dict[str, Dict[str, Any]] = {
    "s_bend_observe": {
        "family": "s_bend",
        "w_slot_id": "W_SLOT_05",
        "w23_g0_binding_fold": "outer_2020_val",
        "w23_g0_min_outer_val_n_fold": 468,
        "status": "HOLD_CAPACITY_FROZEN",
        "promotable": False,
        "merge_or_allowed": False,
        "placeholder_p": 1.0,
        "reason": "W23-G0 outer_2020_val N_fold=468 < 500 hard capacity gate",
    },
    "s_bend_confirm": {
        "family": "s_bend",
        "w_slot_id": "W_SLOT_05",
        "w23_g0_binding_fold": "outer_2020_val",
        "w23_g0_min_outer_val_n_fold": 251,
        "status": "HOLD_CAPACITY_FROZEN",
        "promotable": False,
        "merge_or_allowed": False,
        "placeholder_p": 1.0,
        "reason": "W23-G0 outer_2020_val N_fold=251 < 500 hard capacity gate",
    },
    "rail_switch_observe": {
        "family": "rail_switch",
        "w_slot_id": "W_SLOT_08",
        "w23_g0_binding_fold": "outer_2020_val",
        "w23_g0_min_outer_val_n_fold": 472,
        "status": "HOLD_CAPACITY_FROZEN",
        "promotable": False,
        "merge_or_allowed": False,
        "placeholder_p": 1.0,
        "reason": "W23-G0 outer_2020_val N_fold=472 < 500 hard capacity gate",
    },
    "d12_sec10_4_local_expansion_subtask": {
        "family": "s_bend",
        "w_slot_id": "W_SLOT_11",
        "depends_on_pool": "s_bend_observe",
        "w23_g0_binding_fold": "outer_2020_val",
        "w23_g0_min_outer_val_n_fold": 468,
        "status": "HOLD_CAPACITY_FROZEN",
        "promotable": False,
        "merge_or_allowed": False,
        "placeholder_p": 1.0,
        "reason": "Depends on s_bend_observe (468 < 500); remains frozen with p=1.0 placeholder in W_SLOT_11",
    },
}

# Frozen 11 Control-N3_v3 environments per card (2 x 11 = 22 formal slots)
ENV_ORDER: Tuple[str, ...] = (
    "N0",
    "N1",
    "N2",
    "N2_step",
    "N3",
    "N4",
    "v3A",
    "v3B",
    "P2_neg_ctrl",
    "P1_delta",
    "P1_2delta",
)

ENV_SPECS: Dict[str, Dict[str, Any]] = {
    "N0": {
        "env_id": "N0",
        "env_kind": "null",
        "rho_w": 0.0,
        "rho_s": 0.0,
        "enforce_injection_drift": False,
        "target_scale": G1_DELTA,
        "dgp_formula": "logit=0, rho_w=0.0, rho_s=0.0",
        "ordered_weight": 0.0,
        "feature_scale_mult": 1.0,
    },
    "N1": {
        "env_id": "N1",
        "env_kind": "null",
        "rho_w": 0.4,
        "rho_s": 0.0,
        "enforce_injection_drift": False,
        "target_scale": G1_DELTA,
        "dgp_formula": "logit=0, rho_w=0.4, rho_s=0.0",
        "ordered_weight": 0.0,
        "feature_scale_mult": 1.0,
    },
    "N2": {
        "env_id": "N2",
        "env_kind": "null",
        "rho_w": 0.0,
        "rho_s": 0.0,
        "enforce_injection_drift": False,
        "target_scale": G1_DELTA,
        "dgp_formula": "logit=eta_m0 + 0.35*u_unord, rho_w=0.0, rho_s=0.0",
        "ordered_weight": 0.0,
        "feature_scale_mult": 1.0,
    },
    "N2_step": {
        "env_id": "N2_step",
        "env_kind": "null",
        "rho_w": 0.0,
        "rho_s": 0.0,
        "enforce_injection_drift": False,
        "target_scale": G1_DELTA,
        "dgp_formula": "logit=-0.6 + 1.4*1{q_z<-0.65} + 0.35*u_unord, rho_w=0.0, rho_s=0.0",
        "ordered_weight": 0.0,
        "feature_scale_mult": 1.0,
    },
    "N3": {
        "env_id": "N3",
        "env_kind": "null",
        "rho_w": 0.4,
        "rho_s": 0.2,
        "enforce_injection_drift": False,
        "target_scale": G1_DELTA,
        "dgp_formula": "logit=eta_m0 + 0.35*u_unord, rho_w=0.4, rho_s=0.2",
        "ordered_weight": 0.0,
        "feature_scale_mult": 1.0,
    },
    "N4": {
        "env_id": "N4",
        "env_kind": "null",
        "rho_w": 0.2,
        "rho_s": 0.1,
        "enforce_injection_drift": False,
        "target_scale": G1_DELTA,
        "dgp_formula": "logit=annual_drift(-0.5..+0.5) + 0.5*b_z + 0.4*q_z + 0.3*b_z*q_z + 0.2*q_z^2 + 0.35*u_unord, rho_w=0.2, rho_s=0.1",
        "ordered_weight": 0.0,
        "feature_scale_mult": 1.0,
    },
    "v3A": {
        "env_id": "v3A",
        "env_kind": "null",
        "rho_w": 0.0,
        "rho_s": 0.0,
        "enforce_injection_drift": False,
        "target_scale": G1_DELTA,
        "dgp_formula": "exact equal-length whole-wave permutation within (year, wave_len) on balanced synthetic base labels",
        "ordered_weight": 0.0,
        "feature_scale_mult": 1.0,
    },
    "v3B": {
        "env_id": "v3B",
        "env_kind": "null",
        "rho_w": 0.4,
        "rho_s": 0.2,
        "enforce_injection_drift": False,
        "target_scale": G1_DELTA,
        "dgp_formula": "conditional baseline + unordered + realistic cluster shocks: logit=eta_m0 + 0.35*u_unord, rho_w=0.4, rho_s=0.2",
        "ordered_weight": 0.0,
        "feature_scale_mult": 1.0,
    },
    "P2_neg_ctrl": {
        "env_id": "P2_neg_ctrl",
        "env_kind": "null",
        "rho_w": 0.2,
        "rho_s": 0.1,
        "enforce_injection_drift": False,
        "target_scale": G1_DELTA,
        "dgp_formula": "logit=-0.9 + eta_m0 + 0.35*u_unord + continuous feature scale x3.5 pre-standardization, rho_w=0.2, rho_s=0.1",
        "ordered_weight": 0.0,
        "feature_scale_mult": P2_SCALE_MULTIPLIER,
    },
    "P1_delta": {
        "env_id": "P1_delta",
        "env_kind": "power_delta",
        "rho_w": 0.4,
        "rho_s": 0.2,
        "enforce_injection_drift": True,
        "target_scale": G1_DELTA,
        "dgp_formula": "logit=eta_m0 + 0.35*u_unord + gamma*z_ord, rho_w=0.4, rho_s=0.2, target_eff=0.010",
        "ordered_weight": None,
        "feature_scale_mult": 1.0,
    },
    "P1_2delta": {
        "env_id": "P1_2delta",
        "env_kind": "power_2delta",
        "rho_w": 0.4,
        "rho_s": 0.2,
        "enforce_injection_drift": True,
        "target_scale": G1_TWO_DELTA,
        "dgp_formula": "logit=eta_m0 + 0.35*u_unord + gamma*z_ord, rho_w=0.4, rho_s=0.2, target_eff=0.020",
        "ordered_weight": None,
        "feature_scale_mult": 1.0,
    },
}

FORMAL_MANIFEST_ID: str = "W23_P1_FORMAL_MANIFEST_V1"
FORMAL_LOCK_DIR_RELPATH: str = "private_local/formal_locks"
ALL_22_SLOTS: Tuple[Tuple[str, str], ...] = tuple(
    (card_id, env_id) for card_id in CARD_ORDER for env_id in ENV_ORDER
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

EXTERNAL_REVIEW_NAMES: FrozenSet[str] = frozenset(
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
    "w23_p1_new_post_2023_exposure": 0,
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
