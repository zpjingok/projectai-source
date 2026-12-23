"""Deterministic checkpoint resume runner for GOV-D13-EXPLORATION-SANDBOX-01 + D13-LOCAL-LEG-DISCOVERY-1617-01 V1.1-RESUME.

STRICT RULE: NEVER reruns or overwrites Stages A, B, C-blind, or D.
Verifies exact SHA-256 of all 27 frozen Stage A-D files before AND after running Stages E, F, G.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import time

from config import PARENT_COMMIT, WORK_ORDER, append_jsonl
from stage_e_outcomes_and_matching import run_stage_c_outcome_append_and_stage_e
from stage_f_discovery_and_ablation import run_stage_f_discovery_and_ablation
from stage_g_stability_and_candidates import run_stage_g_stability_and_finalize
from stage_resume_governance import (
    REVISION,
    SANDBOX_AUTH_ID,
    finalize_stage_resume_receipt,
    verify_stage_ad_checkpoint_lightweight,
    write_sandbox_governance_addendum,
)


def main() -> None:
    t0 = time.perf_counter()
    card_dir = Path(__file__).resolve().parent.parent
    repo_root = card_dir.parent.parent
    ledger_v11 = card_dir / "private_local" / "ATTEMPT_LEDGER_V1_1.jsonl"

    append_jsonl(ledger_v11, {
        "event": "V1_1_RESUME_START",
        "governance_id": SANDBOX_AUTH_ID,
        "work_order": WORK_ORDER,
        "revision": REVISION,
        "parent_commit": PARENT_COMMIT,
        "stage_ad_rerun": False,
        "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    })

    print("[1/5] Writing governance addendum & running lightweight Stage A-D checkpoint audit (ZERO rerun)...")
    write_sandbox_governance_addendum(repo_root, card_dir)
    pre_check = verify_stage_ad_checkpoint_lightweight(repo_root, card_dir)
    print(f"      Verified {pre_check['frozen_stage_ad_assets_count']} frozen Stage A-D assets & 3 protected baselines.")

    print("[2/5] Running Stage C outcome append (separate table) & Stage E matched counterexamples...")
    outcomes_df, run_ohlc, outcome_census, balance_json, matched_diff_json = run_stage_c_outcome_append_and_stage_e(
        repo_root, card_dir
    )
    print(
        f"      Matched {balance_json['matched_success_count']} successes to {balance_json['matched_failure_count']} failures "
        f"(max |SMD|={balance_json['max_abs_post_smd']}, BH-FDR<=0.05 features={matched_diff_json['bh_fdr_q_le_005_count']})."
    )

    print("[3/5] Running Stage F (P0-P7 ablation, Layer 1 240 bench, Layer 2 F2/F5-AUTO, Layer 3 F6, E02-E08 controls)...")
    stage_f_out = run_stage_f_discovery_and_ablation(card_dir, outcomes_df, run_ohlc)

    print("[4/5] Running Stage G (stability audit, A/B/C/D grading, Table 6 candidates, final §16 verdicts)...")
    elapsed = time.perf_counter() - t0
    summary = run_stage_g_stability_and_finalize(
        card_dir, stage_f_out, balance_json, matched_diff_json, elapsed
    )

    print("[5/5] Finalizing Stage A-D zero-drift SHA-256 receipt...")
    elapsed_final = time.perf_counter() - t0
    receipt = finalize_stage_resume_receipt(repo_root, card_dir, pre_check, elapsed_final)
    print(
        f"      Zero drift confirmed on {receipt['frozen_stage_ad_files_zero_drift']}/{receipt['frozen_stage_ad_files_checked']} "
        f"frozen Stage A-D assets. Total V1.1-RESUME elapsed: {elapsed_final:.2f}s."
    )

    append_jsonl(ledger_v11, {
        "event": "V1_1_RESUME_COMPLETE",
        "elapsed_sec": round(elapsed_final, 2),
        "verdicts": summary["verdicts"],
        "headline_metrics": summary["headline_metrics"],
        "frozen_stage_ad_zero_drift": receipt["frozen_stage_ad_files_zero_drift"],
        "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    })


if __name__ == "__main__":
    main()
