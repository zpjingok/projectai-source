"""V1.1-RESUME Governance Addendum (§1-§4):
- Writes contract/EXPLORATION_SANDBOX_1617_ADDENDUM_V1_1.json
- Writes evidence/historical_budget_reconciliation.json
- Performs lightweight read-only Stage A-D checkpoint integrity audit (ZERO rerun / ZERO overwrite!)
- Writes evidence/stage_resume_receipt.json (before & after SHA-256 verification)
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pyarrow.parquet as pq

from config import (
    CUTOFF_TS,
    PARENT_COMMIT,
    PROTECTED_BASELINES,
    START_TS,
    TIMEFRAMES,
    WORK_ORDER,
    read_json,
    sha256_file,
    write_json,
)

REVISION = "V1.1-RESUME"
SANDBOX_AUTH_ID = "GOV-D13-EXPLORATION-SANDBOX-01"

FROZEN_STAGE_AD_PARQUETS: List[str] = [
    "private_local/local_leg_inventory.parquet",
    "private_local/macro_structure.parquet",
    "private_local/macro_retracement.parquet",
    "private_local/macro_path_fit.parquet",
    "private_local/causal_opportunity_pool.parquet",
    "private_local/ma_temporal_sequences.parquet",
]

FROZEN_STAGE_AD_PRIVATE_META: List[str] = [
    "private_local/INPUT_MANIFEST.json",
    "private_local/EXPOSURE.json",
    "private_local/ATTEMPT_LEDGER.jsonl",
]

FROZEN_STAGE_AD_EVIDENCE: List[str] = [
    "evidence/discovery_budget.json",
    "evidence/exposure_audit.json",
    "evidence/universe_conservation.json",
    "evidence/local_leg_distribution.json",
    "evidence/independent_opportunity_count.json",
    "evidence/confirmation_loss.json",
    "evidence/remaining_move.json",
    "evidence/macro_reconstruction.json",
    "evidence/macro_fragmentation.json",
    "evidence/causal_clock_audit.json",
    "evidence/ma_role_discovery.json",
    "evidence/s_sequence_discovery.json",
    "evidence/temporal_relay.json",
    "evidence/active_rolloff_analysis.json",
    "evidence/summary_descriptive_checkpoint.json",
]

FROZEN_STAGE_AD_REPORTS: List[str] = [
    "BUDGET_AUDIT_AND_CHECKPOINT.md",
    "LOCAL_LEG_ATLAS.md",
    "MACRO_TREND_RECONSTRUCTION.md",
]


def write_sandbox_governance_addendum(repo_root: Path, card_dir: Path) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Write §2.4 contract addendum and historical budget reconciliation without modifying upstream contracts."""
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    prev_budget = read_json(card_dir / "evidence" / "discovery_budget.json")

    addendum: Dict[str, Any] = {
        "schema_version": "D13_EXPLORATION_SANDBOX_1617_ADDENDUM_V1_1",
        "governance_id": SANDBOX_AUTH_ID,
        "work_order": WORK_ORDER,
        "revision": REVISION,
        "issued_utc": now_utc,
        "AUTHORITY": "ZPJ",
        "EFFECTIVE_SCOPE": "STRICT_2016_2017_ONLY",
        "PREVIOUS_CAP": 2000,
        "NEW_SANDBOX_CUMULATIVE_CAP": "UNBOUNDED",
        "HISTORICAL_CONTACTS_RETAINED": True,
        "FORMAL_BUDGET_RESET": False,
        "OUTER_UNLOCK": False,
        "BUDGET_BLOCKER": "RESOLVED_BY_ZPJ_SANDBOX_AUTHORIZATION",
        "upstream_contract_untouched": {
            "path": prev_budget["governing_contract"]["source_path"],
            "sha256": prev_budget["governing_contract"]["source_sha256"],
            "note": "Original EXT contract preserved byte-for-byte; this addendum establishes scope precedence strictly for 2016-2017.",
        },
        "domain_role_table": {
            "2016_2017": {"role": "EXPLORATION_SANDBOX_1617", "status": "AUTHORIZED_UNBOUNDED_COUNT_COMPUTE_CAPPED"},
            "2018_2019": {"role": "TEMPORAL_TRANSFER_SCREEN", "status": "LOCKED"},
            "2020_2023": {"role": "FORMAL_OUTER_VALIDATION", "status": "LOCKED"},
            "2024": {"role": "RESERVED_FUTURE", "status": "LOCKED"},
            "2025": {"role": "OOT", "status": "LOCKED"},
            "2026": {"role": "VAULT", "status": "LOCKED"},
            "TRANSFER_SYMBOLS_5": {"role": "CROSS_SYMBOL_TRANSFER_HOLD", "status": "LOCKED"},
        },
        "mandatory_retained_constraints": {
            "RESULT_CONTACT_LOGGING": "REQUIRED",
            "FAILED_TRIAL_RETENTION": "REQUIRED",
            "COMPUTE_RESOURCE_CAP": "12H_CPU_ONLY_L_TIER",
            "GPU_HOURS": 0,
            "EXTERNAL_UPLOAD": False,
            "FORMAL_SCIENTIFIC_CLAIM": "PROHIBITED",
            "ACCOUNT_BACKTEST": "NOT_AUTHORIZED",
            "NEW_OUTER_SCIENTIFIC_TICKETS": 0,
            "CAUSAL_PREFIX_AND_MIRROR_DISCIPLINE": "REQUIRED",
            "POST_SELECTION_BIAS_DISCLOSURE": "REQUIRED",
        },
    }

    hist_recon: Dict[str, Any] = {
        "schema_version": "D13_HISTORICAL_BUDGET_RECONCILIATION_V1_1",
        "governance_id": SANDBOX_AUTH_ID,
        "work_order": WORK_ORDER,
        "revision": REVISION,
        "recorded_utc": now_utc,
        "HISTORICAL_BUDGET_EXCEPTION_RECORDED": True,
        "FORMALLY_BOOKED_DISCOVERY_TRIALS": 240,
        "PREVIOUS_UNBOOKED_CONTACT_LOWER_BOUND": 127672,
        "FORMAL_BUDGET_RESET": False,
        "HISTORICAL_CONTACTS_RETAINED": True,
        "OUTER_UNLOCK": False,
        "BUDGET_BLOCKER": "RESOLVED_BY_ZPJ_SANDBOX_AUTHORIZATION",
        "retroactive_claim_upgrade_prohibited": True,
        "prior_work_order_ledger_preserved": prev_budget["prior_work_order_ledger"],
        "source_stage_ad_budget_audit_sha256": sha256_file(card_dir / "evidence" / "discovery_budget.json"),
    }

    write_json(card_dir / "contract" / "EXPLORATION_SANDBOX_1617_ADDENDUM_V1_1.json", addendum)
    write_json(card_dir / "evidence" / "historical_budget_reconciliation.json", hist_recon)
    return addendum, hist_recon


def verify_stage_ad_checkpoint_lightweight(repo_root: Path, card_dir: Path) -> Dict[str, Any]:
    """§4.1 Lightweight verification of all frozen Stage A-D assets BEFORE resuming Stages E/F/G.

    Checks existence, SHA-256, parquet schema/row/col counts, PK uniqueness, time lock < 1514764800,
    and protected repo baselines. NEVER reruns Stages A-D.
    """
    # 1. Verify protected baselines untouched
    protected_check = {}
    for rel, exp in PROTECTED_BASELINES.items():
        actual = sha256_file(repo_root / rel)
        assert actual == exp, f"Protected baseline mismatch on {rel}: {actual} != {exp}"
        protected_check[rel] = {"expected_sha256": exp, "actual_sha256": actual, "match": True}

    # 2. Verify all Stage A-D frozen files exist & record exact SHA-256
    frozen_hashes: Dict[str, Dict[str, Any]] = {}
    all_frozen_rel = (
        FROZEN_STAGE_AD_PARQUETS
        + FROZEN_STAGE_AD_PRIVATE_META
        + FROZEN_STAGE_AD_EVIDENCE
        + FROZEN_STAGE_AD_REPORTS
    )
    for rel in all_frozen_rel:
        p = card_dir / rel
        assert p.exists(), f"Missing frozen Stage A-D asset: {rel}"
        entry: Dict[str, Any] = {"bytes": int(p.stat().st_size), "sha256": sha256_file(p)}
        if rel.endswith(".parquet"):
            pf = pq.ParquetFile(p)
            entry["rows"] = int(pf.metadata.num_rows)
            entry["cols"] = int(pf.metadata.num_columns)
            entry["columns"] = [f.name for f in pf.schema_arrow]
        frozen_hashes[rel] = entry

    # 3. Verify key checkpoint row counts & time bounds from §4
    inv_rows = frozen_hashes["private_local/local_leg_inventory.parquet"]["rows"]
    pool_rows = frozen_hashes["private_local/causal_opportunity_pool.parquet"]["rows"]
    seq_rows = frozen_hashes["private_local/ma_temporal_sequences.parquet"]["rows"]
    m1_rows = frozen_hashes["private_local/macro_structure.parquet"]["rows"]
    m2_rows = frozen_hashes["private_local/macro_retracement.parquet"]["rows"]
    m3_rows = frozen_hashes["private_local/macro_path_fit.parquet"]["rows"]

    assert inv_rows == 156342, f"Expected 156342 local legs, got {inv_rows}"
    assert pool_rows == 740884, f"Expected 740884 Pool B rows, got {pool_rows}"
    assert seq_rows == m1_rows == m2_rows == m3_rows == 370442, "Stage B/D bar-level table row mismatch"
    assert pool_rows == 2 * seq_rows, "Pool B directed rows must equal 2 * bar rows"

    # Quick PK & timestamp bound check on causal_opportunity_pool.parquet
    pool_pk = pq.read_table(
        card_dir / "private_local/causal_opportunity_pool.parquet",
        columns=["tf", "run_id", "bar_idx", "direction", "close_ts"],
    ).to_pandas()
    assert int(pool_pk["close_ts"].min()) >= START_TS
    assert int(pool_pk["close_ts"].max()) < CUTOFF_TS
    assert int(pool_pk.duplicated(subset=["tf", "run_id", "bar_idx", "direction"]).sum()) == 0

    # Verify known checkpoint numbers from Stage A evidence
    indep = read_json(card_dir / "evidence/independent_opportunity_count.json")
    assert indep["cross_tf_overlap_dedup"]["all_legs"]["unique_cross_tf_physical_events"] == 25360
    assert indep["cross_tf_overlap_dedup"]["ge_4_atr"]["unique_cross_tf_physical_events"] == 3932
    assert indep["cross_tf_overlap_dedup"]["ge_8_atr"]["unique_cross_tf_physical_events"] == 1737

    return {
        "verified_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "parent_commit": PARENT_COMMIT,
        "protected_baselines_before": protected_check,
        "frozen_stage_ad_assets_count": len(frozen_hashes),
        "frozen_stage_ad_hashes_before": frozen_hashes,
        "checkpoint_row_counts_verified": {
            "local_leg_inventory_rows": inv_rows,
            "pool_b_directed_rows": pool_rows,
            "bar_level_rows": seq_rows,
            "pool_b_pk_duplicates": 0,
            "pool_b_max_close_ts": int(pool_pk["close_ts"].max()),
            "strict_lt_cutoff_1514764800": True,
        },
    }


def finalize_stage_resume_receipt(
    repo_root: Path,
    card_dir: Path,
    pre_check: Dict[str, Any],
    elapsed_sec: float,
) -> Dict[str, Any]:
    """Verify ZERO drift across all 27 frozen Stage A-D assets & protected baselines AFTER Stage E/F/G."""
    before_map = pre_check["frozen_stage_ad_hashes_before"]
    drift_files: List[str] = []
    after_ok = 0
    for rel, info in before_map.items():
        actual = sha256_file(card_dir / rel)
        if actual != info["sha256"]:
            drift_files.append(rel)
        else:
            after_ok += 1

    protected_after = {}
    for rel, exp in PROTECTED_BASELINES.items():
        actual = sha256_file(repo_root / rel)
        assert actual == exp, f"Protected baseline modified after resume: {rel}"
        protected_after[rel] = {"expected_sha256": exp, "actual_sha256": actual, "match": True}

    assert not drift_files, f"Frozen Stage A-D asset drift detected: {drift_files}"

    receipt = {
        "schema_version": "D13_STAGE_RESUME_RECEIPT_V1_1",
        "governance_id": SANDBOX_AUTH_ID,
        "work_order": WORK_ORDER,
        "revision": REVISION,
        "stage_execution_ledger": {
            "STAGE_A": "REUSE_ONLY",
            "STAGE_B": "REUSE_ONLY",
            "STAGE_C": "REUSE_PLUS_OUTCOME_APPEND",
            "STAGE_D": "REUSE_ONLY",
            "STAGE_E": "EXECUTED_IN_V1_1",
            "STAGE_F": "EXECUTED_IN_V1_1",
            "STAGE_G": "EXECUTED_IN_V1_1",
        },
        "stage_ad_rerun_executed": False,
        "frozen_stage_ad_files_checked": len(before_map),
        "frozen_stage_ad_files_zero_drift": after_ok,
        "frozen_stage_ad_drift_files": drift_files,
        "frozen_stage_ad_hashes_verified": {k: v["sha256"] for k, v in sorted(before_map.items())},
        "checkpoint_row_counts_verified": pre_check["checkpoint_row_counts_verified"],
        "protected_baselines_after": protected_after,
        "resume_elapsed_sec": round(float(elapsed_sec), 2),
        "completed_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    write_json(card_dir / "evidence" / "stage_resume_receipt.json", receipt)
    return receipt
