"""Pre-registration script (`P0` pre-data-read lock) for LC5-EVO-D1.2 / CP-3 / Container 3A (`U20`).

Pure Python 3.9.6 standard library ONLY (`/usr/bin/python3 -B -W error::ResourceWarning`).
Generates BEFORE any market-data read or P2 unblinding:
  - AUTHORIZATION.md
  - PROTOCOL.json
  - INPUT_MANIFEST.json
  - evidence/family_manifest.json (`m_U = 6` pre-frozen voting slots + non-voting U20 & EV12)
  - PROTECTED_BEFORE.json (including runs/evolution_ledger.jsonl 319-line / 212,541 B pre-CP-3 prefix hash)
  - NOT_APPLICABLE.md
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
REPO_ROOT = SANDBOX_DIR.parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import (  # noqa: E402
    D10_ALLOWED_SYMBOLS,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    D_CUTOFF_UTC_EXCLUSIVE,
    T5_FORBIDDEN_SYMBOLS,
)
from u20_core import (  # noqa: E402
    ALPHA_BONF_U,
    ALPHA_FAMILY,
    C_GRID,
    EXACT_01C_ACTUALS,
    FAMILY_M_U,
    LEDGER_PRE_CP3_BYTES,
    LEDGER_PRE_CP3_LINES,
    LEDGER_PRE_CP3_SHA256,
    OUTER_VAL_YEARS,
    P1_N_ROUNDS,
    P2_BOOTSTRAP_B,
    P_TRAIN_END_SHANGHAI_EXCLUSIVE,
    SEED_ROOT,
    TEMP_MAX,
    TEMP_MIN,
    U1_EXTRA_FEATURE_NAMES,
    U1_FEATURE_NAMES,
    V0_FEATURE_NAMES,
    V1_EXTRA_FEATURE_NAMES,
    V1_FEATURE_NAMES,
    WILSON_Z_95,
    canonical_hash,
    sha256_file,
)


def _git_head_sha() -> str:
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _file_ref(rel_path: str) -> Dict[str, Any]:
    p = REPO_ROOT / rel_path
    return {
        "path": rel_path,
        "sha256": sha256_file(p),
        "size_bytes": int(p.stat().st_size),
    }


def _build_upstream_dependencies() -> Dict[str, Any]:
    im03 = json.loads(
        (REPO_ROOT / "work/evo_ev03_fill_bridge_v1/INPUT_MANIFEST.json").read_text(encoding="utf-8")
    )
    deps = dict(im03["upstream_work_order_dependencies"])
    # Update 02a commit_sha and add 02b + CP2 acceptance
    deps["02a_EV02"]["commit_sha"] = "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c"
    deps["02a_EV02"]["status"] = "PASS_LOCAL_REDTEAM / ACCEPTED_BY_CLOUD_GEMINI"
    deps["02b_EV03"] = {
        "artifact_manifest": _file_ref("work/evo_ev03_fill_bridge_v1/ARTIFACT_MANIFEST.json"),
        "budget_json": _file_ref("work/evo_ev03_fill_bridge_v1/BUDGET.json"),
        "commit_sha": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "fill_bridge_g0_json": _file_ref("work/evo_ev03_fill_bridge_v1/evidence/FILL_BRIDGE_G0.json"),
        "independent_review_local_md": _file_ref("work/evo_ev03_fill_bridge_v1/INDEPENDENT_REVIEW_LOCAL.md"),
        "input_manifest": _file_ref("work/evo_ev03_fill_bridge_v1/INPUT_MANIFEST.json"),
        "redteam_prior_seal": _file_ref("work/evo_ev03_fill_bridge_v1/REDTEAM_PRIOR_SEAL.json"),
        "review_zip": _file_ref("work/evo_ev03_fill_bridge_v1/EV03_REVIEW.zip"),
        "sandbox_dir": "work/evo_ev03_fill_bridge_v1",
        "status": "PASS_LOCAL_REDTEAM / ACCEPTED_BY_CLOUD_GEMINI",
        "summary_md": _file_ref("work/evo_ev03_fill_bridge_v1/EV03_SUMMARY.md"),
    }
    deps["CP2_cloud_gemini_acceptance"] = {
        "advisories_absorbed_in_3A": [
            "ADV-CP2-GEM-01: core_v2/data.py REPO_ROOT = HERE.parents[min(3, len(HERE.parents) - 1)]",
            "ADV-CP2-GEM-02: verify_u20.py explicitly asserts str(item['status']).startswith('BLOCKED_') on every blocked_* entry",
            "ADV-RT-EV02-02: core_v2/guards.py verifies intermediate parent directories contain no escaping symlinks",
            "ADV-RT-EV02-04: zero 1e-6 dead-zone or 3-decimal rounding on tight feature bounds",
            "ADV-01C-RT-01: strict causal sub_close_ts <= bar_close_ts and parent availability",
            "ADV-01C-RT-03: whole-cluster block_32 non-splitting (drop every straddling block_32)",
            "ADV-01C-RT-04: real <=2019 paired-difference residual ICC on block_32, symbol x 30d, sync 30d",
        ],
        "sealed_commit_sha": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "unlocks": "CP-3 Container 3A (U20 Mother Baseline) -> 3B (EV10/EV11/EV12) -> 3C (EV16)",
        "verdict": "ACCEPT_PACKAGE_02_CORE_V2_AND_FILL_BRIDGE_G0",
    }
    deps["01c_EV01"]["coverage_by_fold"] = _file_ref("work/evo_ev01_01c_d10_v1/evidence/coverage_by_fold.json")
    deps["01c_EV01"]["fold_proof"] = _file_ref("work/evo_ev01_01c_d10_v1/FOLD_PROOF.json")
    return deps


def _build_reproduction_snapshot() -> Dict[str, Any]:
    return {
        "build_compute_python": {
            "executable": "./.venv/bin/python3 -B",
            "key_libraries": {
                "numpy": "2.5.4",
                "pandas": "2.3.3",
                "pyarrow": "25.0.1",
                "scikit_learn": "1.9.1",
                "scipy": "1.18.1",
            },
            "max_workers": 4,
            "omp_num_threads": 1,
            "openblas_num_threads": 1,
            "version": "3.12.10",
        },
        "exact_offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_u20.py verify --bundle-dir .",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_u20.py tamper-test --bundle-dir . --tmp-dir /tmp/u20_tamper_replay",
            "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only",
        ],
        "fixed_random_seeds": {
            "p1_calibration_n_rounds": P1_N_ROUNDS,
            "p2_paired_block_bootstrap_b": P2_BOOTSTRAP_B,
            "seed_root": SEED_ROOT,
            "wilson_z_95": WILSON_Z_95,
        },
        "offline_replay_python": {
            "executable": "/usr/bin/python3 -B -W error::ResourceWarning",
            "stdlib_only": True,
            "third_party_dependencies": [],
            "version": "3.9.6",
        },
    }


def _build_family_manifest(registered_at_utc: str) -> Dict[str, Any]:
    """Pre-frozen m_U = 6 voting family manifest + explicit non-voting entries U20 & EV12."""
    voting_slots = [
        {
            "slot_id": "U_SLOT_01_EV10",
            "card": "EV10",
            "container": "3B",
            "checkpoint": "CP-3",
            "gate": "G1",
            "primary_metric": "mean_4yr_wave_weighted_delta_auc",
            "delta_min": 0.015,
            "secondary_gates": [
                "brier_not_worse",
                "at_least_3_of_4_years_same_sign",
                "leave_top_symbol_out_retention_ge_60pct",
                "beats_shuffled_order_control",
            ],
            "status": "PENDING_CONTAINER_3B",
            "p_value": 1.0,
            "voting_slots_consumed": 1,
            "can_shrink_m_u": False,
        },
        {
            "slot_id": "U_SLOT_02_EV11",
            "card": "EV11",
            "container": "3B",
            "checkpoint": "CP-3",
            "gate": "G2",
            "primary_metric": "delta_macro_ovr_auc_and_brier_skill_4state",
            "delta_min": {"delta_macro_ovr_auc": 0.020, "brier_skill": 0.020, "min_single_class_delta_auc": -0.010},
            "secondary_gates": [
                "no_single_class_drop_gt_minus_0p010",
                "10_bin_reliability_and_calibration_slope_reported",
                "leave_top_symbol_out_retention_ge_60pct",
            ],
            "status": "PENDING_CONTAINER_3B",
            "p_value": 1.0,
            "voting_slots_consumed": 1,
            "can_shrink_m_u": False,
        },
        {
            "slot_id": "U_SLOT_03_EV14",
            "card": "EV14",
            "container": "05",
            "checkpoint": "CP-4",
            "gate": "G2",
            "primary_metric": "delta_macro_ovr_auc_and_brier_skill_240m_h8",
            "delta_min": {"delta_macro_ovr_auc": 0.020, "brier_skill": 0.020, "min_single_class_delta_auc": -0.010},
            "secondary_gates": ["full_pool_and_complete_4x60m_subset_consistent"],
            "status": "RESERVED_CP4",
            "p_value": 1.0,
            "voting_slots_consumed": 1,
            "can_shrink_m_u": False,
        },
        {
            "slot_id": "U_SLOT_04_EV16",
            "card": "EV16",
            "container": "3C",
            "checkpoint": "CP-3",
            "gate": "G2",
            "primary_metric": "delta_macro_ovr_auc_and_brier_skill_d8_ge_1p5",
            "delta_min": {"delta_macro_ovr_auc": 0.020, "brier_skill": 0.020, "min_single_class_delta_auc": -0.010},
            "secondary_gates": [
                "no_single_class_drop_gt_minus_0p010",
                "ap_over_pi_ge_1p25_and_q80_lift_ge_1p50_for_action_handoff",
                "three_required_decomposition_tables_delivered",
            ],
            "status": "PENDING_CONTAINER_3C",
            "p_value": 1.0,
            "voting_slots_consumed": 1,
            "can_shrink_m_u": False,
        },
        {
            "slot_id": "U_SLOT_05_EV13",
            "card": "EV13",
            "container": "05",
            "checkpoint": "CP-4",
            "gate": "G2",
            "primary_metric": "delta_macro_ovr_auc_and_brier_skill_htf_equal_span",
            "delta_min": {"delta_macro_ovr_auc": 0.020, "brier_skill": 0.020, "min_single_class_delta_auc": -0.010},
            "secondary_gates": ["must_beat_equal_span_60m_reaggregation"],
            "status": "RESERVED_CP4",
            "p_value": 1.0,
            "voting_slots_consumed": 1,
            "can_shrink_m_u": False,
        },
        {
            "slot_id": "U_SLOT_06_SEC10_3",
            "card": "SEC10_3",
            "container": "3B",
            "checkpoint": "CP-3",
            "gate": "G1",
            "primary_metric": "mean_4yr_wave_weighted_delta_auc_nested_8_32_128_512",
            "delta_min": 0.015,
            "secondary_gates": [
                "intersection_union_vs_short_equal_history_and_mismatch_controls",
                "deferred_budget_retains_p_1p0_never_shrinks_m_u",
            ],
            "status": "PENDING_CONTAINER_3B_OR_DEFERRED_BUDGET",
            "p_value": 1.0,
            "voting_slots_consumed": 1,
            "can_shrink_m_u": False,
        },
    ]
    non_voting_entries = [
        {
            "entry_id": "NON_VOTING_U20",
            "card": "U20",
            "container": "3A",
            "checkpoint": "CP-3",
            "role": "MOTHER_BASELINE_ANCHOR",
            "promotion_slots": 0,
            "voting": False,
            "reason": "Provides frozen D10 60m mother pool, V0/V1/U1 outer forecasts, and baseline anchor for 3B/3C.",
            "status": "IN_PROGRESS_PRE_UNBLIND",
        },
        {
            "entry_id": "NON_VOTING_EV12",
            "card": "EV12",
            "container": "3B",
            "checkpoint": "CP-3",
            "role": "KNOWLEDGE_ONLY",
            "promotion_slots": 0,
            "voting": False,
            "reason": "Unsupervised k-medoids nameless family discovery & reverse census; strictly non-voting explanatory appendix.",
            "status": "PENDING_CONTAINER_3B",
        },
    ]
    manifest = {
        "schema_version": "LC5_EVO_D1_2_FAMILY_MANIFEST_V1",
        "registered_at_utc": registered_at_utc,
        "frozen_before_any_p2_unblinding": True,
        "family_name": "NEW_U_PREDICTION_FAMILY",
        "m_U": FAMILY_M_U,
        "m_U_floor_never_shrink": True,
        "alpha_family_holm": ALPHA_FAMILY,
        "alpha_bonferroni_one_sided_first_slot": ALPHA_BONF_U,
        "confidence_level_one_sided_bonferroni": 1.0 - ALPHA_BONF_U,
        "voting_slots_count": len(voting_slots),
        "voting_slots": voting_slots,
        "non_voting_entries_count": len(non_voting_entries),
        "non_voting_entries": non_voting_entries,
        "exploratory_count_D_initial": 0,
        "exploratory_count_D_notes": "Tracks total exploratory / non-voting diagnostic evaluations in U family; U20 anchor evaluations logged transparently without consuming any of the 6 voting slots.",
    }
    manifest["family_manifest_content_sha256"] = canonical_hash(
        {"voting_slots": voting_slots, "non_voting_entries": non_voting_entries, "m_U": FAMILY_M_U}
    )
    return manifest


def _build_protected_before(registered_at_utc: str, git_head: str) -> Dict[str, Any]:
    """Capture SHA-256 of every frozen read-only file plus runs/evolution_ledger.jsonl pre-CP-3 prefix."""
    protected_paths: List[str] = [
        "AGENTS.md",
        "knowledge/CORE_V1_SPEC.md",
        "e08_backtest/core_v1/FROZEN.md",
        "e08_backtest/core_v1/FROZEN.sha256",
        "e08_backtest/core_v1/README.md",
        "e08_backtest/core_v1/__init__.py",
        "e08_backtest/core_v1/baselines.py",
        "e08_backtest/core_v1/data.py",
        "e08_backtest/core_v1/features.py",
        "e08_backtest/core_v1/portfolio.py",
        "e08_backtest/core_v1/report.py",
        "e08_backtest/core_v1/sim.py",
        "e08_backtest/core_v1/timeline.py",
        "e08_backtest/core_v1/tests/__init__.py",
        "e08_backtest/core_v1/tests/test_core_v1.py",
        "work/evo_ev00_sandbox_v2/EV00_01A_REV2_REVIEW.zip",
        "work/evo_ev01_01b_pilot_v1/EV01_01B_REVIEW.zip",
        "work/evo_ev01_01c_d10_v1/ARTIFACT_MANIFEST.json",
        "work/evo_ev01_01c_d10_v1/EV01_01C_REVIEW.zip",
        "work/evo_ev01_01c_d10_v1/INPUT_MANIFEST.json",
        "work/evo_ev01_01c_d10_v1/evidence/coverage_by_fold.json",
        "work/evo_ev01_01c_d10_v1/FOLD_PROOF.json",
        "work/evo_ev02_core_v2_isolation_v1/ARTIFACT_MANIFEST.json",
        "work/evo_ev02_core_v2_isolation_v1/EV02_REVIEW.zip",
        "work/evo_ev02_core_v2_isolation_v1/src/core_v2/guards.py",
        "work/evo_ev02_core_v2_isolation_v1/src/core_v2/data.py",
        "work/evo_ev03_fill_bridge_v1/ARTIFACT_MANIFEST.json",
        "work/evo_ev03_fill_bridge_v1/EV03_REVIEW.zip",
        "work/evo_ev03_fill_bridge_v1/INPUT_MANIFEST.json",
        "work/evo_ev03_fill_bridge_v1/evidence/FILL_BRIDGE_G0.json",
        "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json",
    ]
    files_map: Dict[str, Dict[str, Any]] = {}
    for rel in sorted(set(protected_paths)):
        p = REPO_ROOT / rel
        if not p.is_file():
            raise FileNotFoundError("Missing protected file: " + rel)
        files_map[rel] = {
            "sha256": sha256_file(p),
            "size_bytes": int(p.stat().st_size),
        }

    # Verify core_v1 FROZEN.sha256 11/11
    frozen_lines = [
        ln.strip()
        for ln in (REPO_ROOT / "e08_backtest/core_v1/FROZEN.sha256").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    verified_v1 = 0
    for ln in frozen_lines:
        exp_sha, rel_part = ln.split(None, 1)
        rel_full = rel_part.strip()
        if not rel_full.startswith("e08_backtest/"):
            rel_full = "e08_backtest/core_v1/" + rel_full
        act_sha = sha256_file(REPO_ROOT / rel_full)
        if act_sha != exp_sha:
            raise ValueError("core_v1 FROZEN.sha256 mismatch: " + rel_full)
        verified_v1 += 1

    # Verify runs/evolution_ledger.jsonl pre-CP-3 prefix
    ledger_path = REPO_ROOT / "runs/evolution_ledger.jsonl"
    ledger_raw = ledger_path.read_bytes()
    ledger_lines = ledger_raw.decode("utf-8").splitlines()
    prefix_bytes = ledger_raw[:LEDGER_PRE_CP3_BYTES]
    prefix_sha = hashlib.sha256(prefix_bytes).hexdigest()
    if len(ledger_lines) != LEDGER_PRE_CP3_LINES or len(ledger_raw) != LEDGER_PRE_CP3_BYTES or prefix_sha != LEDGER_PRE_CP3_SHA256:
        raise ValueError(
            "runs/evolution_ledger.jsonl pre-CP-3 mismatch: lines=%d bytes=%d sha=%s"
            % (len(ledger_lines), len(ledger_raw), prefix_sha)
        )

    return {
        "schema_version": "U20_PROTECTED_SNAPSHOT_V1",
        "captured_at_utc": registered_at_utc,
        "captured_stage": "BEFORE_EXECUTION",
        "baseline_contract_anchor_head": "ac93aefb6fe14dd1941b3144b2221b010fc1f209",
        "current_git_head": git_head,
        "core_v1_frozen_sha256_total_count": len(frozen_lines),
        "core_v1_frozen_sha256_verified_count": verified_v1,
        "evolution_ledger_append_only_contract": {
            "path": "runs/evolution_ledger.jsonl",
            "pre_cp3_line_count": len(ledger_lines),
            "pre_cp3_byte_length": len(ledger_raw),
            "pre_cp3_prefix_sha256": prefix_sha,
            "authorized_appends_only": ["U20 PRE_REGISTERED (trial_id=411)", "U20 FINAL_RESULT (trial_id=412)"],
        },
        "protected_file_count": len(files_map),
        "files": files_map,
    }


def main() -> None:
    registered_at_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    git_head = _git_head_sha()

    deps = _build_upstream_dependencies()
    repro = _build_reproduction_snapshot()

    # 1. Pre-frozen family_manifest.json
    fam_manifest = _build_family_manifest(registered_at_utc)
    fam_path = SANDBOX_DIR / "evidence" / "family_manifest.json"
    fam_path.parent.mkdir(parents=True, exist_ok=True)
    fam_text = json.dumps(fam_manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    fam_path.write_text(fam_text, encoding="utf-8")
    fam_sha = sha256_file(fam_path)

    # 2. PROTECTED_BEFORE.json
    pb = _build_protected_before(registered_at_utc, git_head)
    (SANDBOX_DIR / "PROTECTED_BEFORE.json").write_text(
        json.dumps(pb, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # 3. PROTOCOL.json
    blocked_out_of_scope = [
        {
            "item_id": "OOT_2025_AND_VAULT_2026_DATA",
            "status": "BLOCKED_HARD_CUTOFF_LT_1704067200_AND_NO_ZPJ_RELEASE",
            "detail": "Physically blocked by PyArrow pushdown < 1704038400 UTC / < 1704067200 Shanghai and core_v2.guards.",
        },
        {
            "item_id": "T5_TRANSFER_SYMBOLS_AND_MT4_AND_GOLD_SILVER",
            "status": "BLOCKED_D10_WHITELIST_ONLY_P53_NOT_SIGNED",
            "detail": "Forbidden T5 symbols (CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br), MT4, SHFE.au/ag denied before open.",
        },
        {
            "item_id": "H20_HAND_DRAWN_AND_OLD_STRATEGY_POOLS",
            "status": "BLOCKED_PURE_U_DOMAIN_ISOLATION",
            "detail": "Zero hand-drawn cards, zero MA/old-strategy screening, zero W2/R2/local_cache inputs.",
        },
        {
            "item_id": "VOLUME_AND_OPEN_INTEREST_COLUMNS",
            "status": "BLOCKED_PURE_OHLC_IRON_LAW",
            "detail": "Dual-lock column guard forbids volume, open_interest, turnover, amount, and outcome/fp_* columns in market loads.",
        },
        {
            "item_id": "LEGACY_CORE_V1_TEST_SUITE",
            "status": "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED",
            "detail": "e08_backtest/core_v1/** is 100% read-only; test_core_v1.py is NEVER imported or executed.",
        },
        {
            "item_id": "LIVE_MONITOR_CUTOVER_AND_X20_PROMOTION",
            "status": "BLOCKED_U20_MOTHER_ANCHOR_ZERO_PROMOTION_SLOTS",
            "detail": "U20 is a non-voting MOTHER_BASELINE_ANCHOR (0 promotion slots); no X20/V41/live promotion.",
        },
    ]

    protocol = {
        "schema_version": "LC5_EVO_D1_2_CP3_3A_U20_PROTOCOL_V1",
        "protocol_id": "LC5-EVO-D1.2-CP3-3A-U20-MOTHER-BASELINE-V1",
        "work_order": "CP-3 / Container 3A / U20",
        "checkpoint": "CP-3",
        "card": "U20",
        "role": "MOTHER_BASELINE_ANCHOR",
        "voting_slots_consumed": 0,
        "registered_at_utc": registered_at_utc,
        "registered_before_first_data_read": True,
        "exclusive_sandbox_dir": "work/evo_u20_mother_baseline_v1",
        "family_manifest_ref": {
            "path": "evidence/family_manifest.json",
            "sha256": fam_sha,
            "m_U": FAMILY_M_U,
        },
        "authorized_symbols_d10": list(D10_ALLOWED_SYMBOLS),
        "forbidden_symbols_t5": list(T5_FORBIDDEN_SYMBOLS),
        "clock_cutoff_contract": {
            "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_EXCLUSIVE,
            "d_cutoff_utc_exclusive": D_CUTOFF_UTC_EXCLUSIVE,
            "p_train_end_shanghai_exclusive": P_TRAIN_END_SHANGHAI_EXCLUSIVE,
            "outer_val_years": list(OUTER_VAL_YEARS),
            "inner_walk_forward_start_year": 2018,
            "h32_purge_buffer_bars": 4,
            "whole_cluster_block32_non_splitting": True,
        },
        "exact_01c_count_reconciliation": {
            "source_artifact": "work/evo_ev01_01c_d10_v1/evidence/coverage_by_fold.json",
            "verified_01c_actuals": dict(EXACT_01C_ACTUALS),
            "illustrative_vs_actual_reconciliation_note": (
                "Reconciles verified 01c D10 60m actuals (107,685 active bars, 107,092 eligible U_60m bars / "
                "214,184 bidirectional endpoints, 3,350 anchored 32-bar blocks, 3,314 strictly in-fold, "
                "36 fold-straddling blocks, 3,244 H32+4-purged blocks, 809 symbol x 30d, 98 sync 30d) against "
                "illustrative pre-census estimates in D1.2/RC2.1 text (e.g. nominal 500 waves/yr synthetic default "
                "vs actual 414..495 anchored 32-bar blocks/outer-year and 12..13 sync 30d blocks/outer-year)."
            ),
        },
        "historical_incident_footnote": {
            "incident_id": "INC-E01-S2-01",
            "symbol": "DCE.p",
            "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
            "new_post_2023_exposure": 0,
        },
        "unified_h32_target_contract": {
            "origin": "WORLD_CLOSE",
            "roundtrip_cost_c": 0.0,
            "single_contract_no_stitching": True,
            "scale_denominator": "A = ATR60(t) > 0 (STRICT_SINGLE_CONTRACT_OWN_BARS)",
            "bidirectional_sides": [1, -1],
            "first_passage_walls": {"up_atr60": 1.5, "down_atr60": 1.0, "horizon_bars": 32},
            "intrabar_tie_break": "causal closed 5m sub-bars (sub_open_ts >= bar_open_ts and sub_close_ts <= bar_close_ts; 15m fallback only on CZCE.OI701 where pre-2024 1m/5m empty); unresolved -> AMBIGUOUS_SAME_BAR",
            "four_state_codes": {
                "0": "CLEAN_ADVANCE",
                "1": "EARLY_BREAKDOWN",
                "2": "UNRESOLVED_DRIFT",
                "3": "AMBIGUOUS_SAME_BAR",
                "-1": "RIGHT_CENSORED",
            },
            "right_censoring_rule": "rem_same_contract_lt2024 < 32 cleanly separated and excluded identically across ALL baselines and candidates to avoid informative censoring bias",
            "g1_binary_target": "Y_clean_adv = 1{state == CLEAN_ADVANCE} (+ ambiguous-all-up / all-down / drop-ambig sensitivity)",
            "terminal_3state_target": "r = s*(C_{t+32}-C_t)/A: 0=UP(r>=+1), 1=FLAT(-1<r<+1), 2=DOWN(r<=-1)",
            "additional_saved_mother_pool_targets": [
                "D8_entry", "D32", "g_gap", "h_post_open", "DD8_peak", "peak_r", "peak_bar", "recovery_bar", "bar_shock_d8"
            ],
        },
        "mother_baselines_contract": {
            "v0_features": list(V0_FEATURE_NAMES),
            "v1_extra_features": list(V1_EXTRA_FEATURE_NAMES),
            "v1_features_total": len(V1_FEATURE_NAMES),
            "u1_extra_features": list(U1_EXTRA_FEATURE_NAMES),
            "u1_features_total": len(U1_FEATURE_NAMES),
            "u1_deduplicated_overlap_with_v1": ["disp_1", "disp_4", "disp_16"],
            "missing_atr240_policy": "Explicit mask_missing_atr240 + train-fold mean standardization fallback; raw parquet stores NaN (ZERO fake-zero)",
            "mirror_symmetry_invariant": "100% invariant under (O'=2Ct-O, H'=2Ct-L, L'=2Ct-H, C'=2Ct-C, s'=-s) to < 1e-12",
            "g1_model": "Damped Newton-IRLS L2 logistic regression + inner walk-forward OOF logistic calibration",
            "g2_model": "Damped Newton-IRLS 4-state L2 multinomial softmax + inner walk-forward single temperature T in [0.5, 2.0] minimizing wave-weighted log-loss (tie -> closest to 1.0)",
            "c_grid": list(C_GRID),
            "c_selection_criterion": "Inner walk-forward 2018..v-1 wave-weighted Brier score (tie -> smaller C)",
            "temp_bounds": [TEMP_MIN, TEMP_MAX],
            "wave_weight_rule": "1 / n_wave within fixed scorable block_32 cluster",
            "explicit_free_parameter_accounting": {
                "c_grid_points": len(C_GRID),
                "g1_calibrator_params": 2,
                "g2_temperature_params": 1,
                "fixed_protocol_hyperparams_zero_search": ["H=32", "up=1.5A", "dn=1.0A", "purge=4", "block_len=32", "pos_win=20", "path_win=16"],
            },
        },
        "three_stage_lock_contract": {
            "P0": "Blind precheck on <= 2019 ONLY (physically forbids reading >= 1577836800 Y); verifies 01c counts, prefix invariance, mirror symmetry, SUBBRANCH_05 class counts, real <=2019 residual ICC, H32+4 purge + whole-cluster block_32 proof, 5-round wiring smoke, 1% timing x 1.25 budget extrapolation.",
            "P1": "Control-N3_v3 formal calibration at N=2,000 independent full-reselection rounds (seed_root=20261216, ZERO >=1577836800 Y); G1 (v3A, v3B, N0..N4, P1(delta=+0.015, 2delta=+0.030), P2) & G2 coherent OHLC path generator (N0..N4, P1(delta, 2delta), P2). HARD GATE: P2 runs ONLY if P1 == CALIBRATION_PASS.",
            "P2": "Step 2a walk-forward fit & SHA-256 lock of d_only_local/u20_outer_forecasts.parquet (evidence/forecasts_manifest.json); Step 2b separate read-only score_p2_u20.py ONCE on 2020..2023 path_truth with B=20,000 paired block bootstrap across block_32, symbol x 30d, sync 30d.",
            "wilson_95_gates_n2000": {
                "z_95": WILSON_Z_95,
                "fp_pass": [0, 126],
                "fp_hold": [127, 173],
                "fp_fail_ge": 174,
                "power_pass_ge": 1636,
                "power_hold": [1565, 1635],
                "power_fail_le": 1564,
            },
        },
        "budget_contract": {
            "container_id": "3A",
            "tier": "L",
            "container_total_wall_minutes": 720.0,
            "container_total_core_hours": 72.0,
            "local_cap_wall_minutes": 540.0,
            "local_cap_core_hours": 54.0,
            "builder_u20_target_wall_minutes": 380.0,
            "builder_u20_target_core_hours": 38.0,
            "cloud_gemini_min_reserve_pct": 25.0,
            "max_worker_processes": 4,
            "peak_ram_gb_cap": 4.0,
            "max_review_zip_mb": 5.0,
        },
        "blocked_out_of_scope_and_locked_domains": blocked_out_of_scope,
        "ceiling_self_report": {
            "role": "U20_MOTHER_BASELINE_ANCHOR_ONLY",
            "promotion_slots_consumed": 0,
            "next_authority": "NEXT_NONE",
        },
        "upstream_work_order_dependencies": deps,
        "reproduction_snapshot": repro,
    }
    proto_path = SANDBOX_DIR / "PROTOCOL.json"
    proto_text = json.dumps(protocol, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    proto_path.write_text(proto_text, encoding="utf-8")
    proto_sha = sha256_file(proto_path)

    # 4. INPUT_MANIFEST.json reusing exact whitelisted D10 contract Parquet paths from 01c & 02b
    im01c = json.loads((REPO_ROOT / "work/evo_ev01_01c_d10_v1/INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    im02b = json.loads((REPO_ROOT / "work/evo_ev03_fill_bridge_v1/INPUT_MANIFEST.json").read_text(encoding="utf-8"))

    cal_inputs = list(im01c["d10_calendar_manifest_inputs"])
    contract_primary_inputs = list(im01c["d10_e01_locked_contract_parquet_inputs"])
    sub5m_lookup = {
        x["source_path"]: x
        for x in im02b["whitelisted_d10_contract_parquets"]
        if x["bar_file"] == "5m.parquet"
    }

    contract_subbar_inputs: List[Dict[str, Any]] = []
    for item in contract_primary_inputs:
        p = str(item["source_path"])
        p5 = p.rsplit("/", 1)[0] + "/5m.parquet"
        if p5 in sub5m_lookup and int(sub5m_lookup[p5]["e01_max_open_ts_shanghai"]) > 0:
            s_item = dict(sub5m_lookup[p5])
            s_item["contract_id"] = item["contract_id"]
            s_item["subbar_minutes"] = 5
            s_item["role"] = "CAUSAL_5M_SUBBAR_TIE_BREAK"
            contract_subbar_inputs.append(s_item)
        else:
            # CZCE.OI701 has empty pre-2024 1m/5m; fallback to its whitelisted 15m.parquet
            contract_subbar_inputs.append(
                {
                    "bar_file": "15m.parquet",
                    "contract_id": item["contract_id"],
                    "e01_footer_total_rows": item["e01_footer_total_rows"],
                    "e01_max_open_ts_shanghai": item["e01_max_open_ts_shanghai"],
                    "role": "FALLBACK_15M_SUBBAR_TIE_BREAK_WHEN_5M_PRE2024_EMPTY",
                    "source_path": p,
                    "subbar_minutes": int(item["sub_minutes"]),
                    "symbol": item["symbol"],
                }
            )

    whitelisted_parquet_paths = sorted(
        set([x["source_path"] for x in contract_primary_inputs] + [x["source_path"] for x in contract_subbar_inputs])
    )
    whitelisted_calendar_paths = sorted(set(x["source_path"] for x in cal_inputs))
    whitelisted_readonly_metadata_paths = sorted(
        [
            "work/evo_ev01_01c_d10_v1/INPUT_MANIFEST.json",
            "work/evo_ev01_01c_d10_v1/FOLD_PROOF.json",
            "work/evo_ev01_01c_d10_v1/evidence/coverage_by_fold.json",
            "work/evo_ev02_core_v2_isolation_v1/ARTIFACT_MANIFEST.json",
            "work/evo_ev03_fill_bridge_v1/INPUT_MANIFEST.json",
            "work/evo_ev03_fill_bridge_v1/ARTIFACT_MANIFEST.json",
            "work/evo_ev03_fill_bridge_v1/evidence/FILL_BRIDGE_G0.json",
        ]
    )

    input_manifest = {
        "schema_version": "U20_INPUT_MANIFEST_V1",
        "registered_at_utc": registered_at_utc,
        "registered_before_first_data_read": True,
        "protocol_id": protocol["protocol_id"],
        "protocol_sha256": proto_sha,
        "family_manifest_sha256": fam_sha,
        "authorized_symbols_d10": list(D10_ALLOWED_SYMBOLS),
        "forbidden_symbols_t5": list(T5_FORBIDDEN_SYMBOLS),
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "d_cutoff_utc_exclusive": D_CUTOFF_UTC_EXCLUSIVE,
        "total_calendar_manifests": len(cal_inputs),
        "total_primary_contract_parquets": len(contract_primary_inputs),
        "total_subbar_contract_parquets": len(contract_subbar_inputs),
        "total_unique_whitelisted_parquets": len(whitelisted_parquet_paths),
        "d10_calendar_manifest_inputs": cal_inputs,
        "d10_primary_60m_source_contract_parquets": contract_primary_inputs,
        "d10_causal_subbar_contract_parquets": contract_subbar_inputs,
        "whitelisted_parquet_rel_paths": whitelisted_parquet_paths,
        "whitelisted_calendar_rel_paths": whitelisted_calendar_paths,
        "whitelisted_readonly_metadata_rel_paths": whitelisted_readonly_metadata_paths,
        "upstream_work_order_dependencies": deps,
        "reproduction_snapshot": repro,
    }
    im_path = SANDBOX_DIR / "INPUT_MANIFEST.json"
    im_path.write_text(json.dumps(input_manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    im_sha = sha256_file(im_path)

    # 5. AUTHORIZATION.md
    auth_md = f"""# Authorization & Hard Scope Lock — `LC5-EVO-D1.2 / CP-3 / Container 3A (U20)`

- **Work Order**: `LC5-EVO-D1.2` + `D-88` `CP-3` Container `3A` (`U20` 同池全棒母基准)
- **Registered At (UTC)**: `{registered_at_utc}` (BEFORE any market-data read or `P2` unblinding)
- **Git Base HEAD**: `{git_head}` (Baseline anchor: `ac93aefb6fe14dd1941b3144b2221b010fc1f209`)
- **Upstream Acceptance Chain**: `CP-1 @ df29943b` (`01a_rev2 / 01b / 01c`) + `CP-2 @ 787ee7f8` (`02a EV02` + `02b EV03 FILL_BRIDGE_G0`)
- **Protocol SHA-256**: `{proto_sha}`
- **Input Manifest SHA-256**: `{im_sha}`
- **Pre-Frozen Family Manifest (`m_U = 6`) SHA-256**: `{fam_sha}`

## Authorized Write Scope
1. Exclusive sandbox directory: `work/evo_u20_mother_baseline_v1/`
2. Authorized append-only scientific trial rows to `runs/evolution_ledger.jsonl` ONLY:
   - Pre-CP-3 prefix locked at `319` lines, `212,541` bytes, SHA-256 `{LEDGER_PRE_CP3_SHA256}` (0 bytes modified).
   - `trial_id = 411`: `U20` `PRE_REGISTERED` (appended BEFORE `P2` unblinding).
   - `trial_id = 412`: `U20` `FINAL_RESULT` (appended AFTER `P2` scoring or `P1` stop).

## Hard Read-Only & Locked Domains (0 Byte Edits / 0 Unauthorized Opens)
- `e08_backtest/core_v1/**` (`FROZEN.sha256` 11/11 verified; `test_core_v1.py` NEVER executed)
- `knowledge/**`, `handoff/**`, `AGENTS.md`, `quant_lib/**`, `live_monitor/**`
- `work/evo_ev00_*`, `work/evo_ev01_*`, `work/evo_ev02_*`, `work/evo_ev03_*`
- Locked data domains: `>= 1704067200` (`2024+`, `OOT_2025`, `Vault_2026`), `T5`, `MT4`, `H20` hand-drawn cards, `volume`/`open_interest`, `fp_*` outcome caches.
- Historical footnote retained: `DCE.p` `INC-E01-S2-01` (`CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`, new exposure `= 0`).

## Non-Voting Anchor Scope
- `U20` consumes `0` voting slots in `m_U = 6` (`MOTHER_BASELINE_ANCHOR` only).
- `P2` outer scoring (`2020..2023`) is strictly gated on `P1 == CALIBRATION_PASS` (`N = 2,000` Wilson 95% exact gates) and runs ONCE via physically isolated `src/score_p2_u20.py`.
- `git commit` and `git push` are NOT executed by `builder-u20`; stops cleanly at `NEXT_NONE` for local RedTeam and Cloud Gemini review.
"""
    (SANDBOX_DIR / "AUTHORIZATION.md").write_text(auth_md, encoding="utf-8")

    # 6. NOT_APPLICABLE.md
    na_md = """# Not Applicable Items — `LC5-EVO-D1.2 / CP-3 / Container 3A (U20)`

- **Live / Shadow Execution & Broker API**: Not applicable (`U20` is `WORLD_CLOSE`, `c = 0` mother baseline anchor; `0` promotion slots; `0` network access).
- **Transaction Cost / Fill Simulation (`TRADE_FILL` / `G3` / `G4`)**: Not applicable in Container `3A` (`U20` produces `WORLD_CLOSE` `H32` probabilities & unified mother pool for `3B`/`3C`).
- **`T5` Transfer Symbols, `2024`, `OOT_2025`, `Vault_2026`, `MT4`, `H20` Hand-Drawn Cards**: Physically locked and blocked by `core_v2.guards`.
- **Legacy `e08_backtest/core_v1/tests/test_core_v1.py`**: `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` — never imported or executed.
- **GPU Compute**: Not applicable (`0.0` GPU hours; CPU-only `<= 4` workers).
"""
    (SANDBOX_DIR / "NOT_APPLICABLE.md").write_text(na_md, encoding="utf-8")

    print(
        json.dumps(
            {
                "status": "PREREGISTERED_OK",
                "registered_at_utc": registered_at_utc,
                "protocol_sha256": proto_sha,
                "input_manifest_sha256": im_sha,
                "family_manifest_sha256": fam_sha,
                "protected_files": pb["protected_file_count"],
                "whitelisted_parquets": len(whitelisted_parquet_paths),
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
