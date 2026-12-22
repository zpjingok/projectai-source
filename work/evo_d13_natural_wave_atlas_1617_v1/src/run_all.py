"""Deterministic full pipeline orchestrator for D13-NATURAL-WAVE-ATLAS-1617-01 V1.0."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

import pyarrow as pa
import pyarrow.parquet as pq

SRC_DIR = Path(__file__).resolve().parent
CARD_DIR = SRC_DIR.parent
REPO_ROOT = CARD_DIR.parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from benchmark_and_audit import (
    build_independent_reference_moves,
    evaluate_recall_fragmentation_and_merge,
    run_false_identification_audit,
    run_random_path_controls,
)
from clustering_stability import run_two_channel_clustering
from config import CUTOFF_TS, PARENT_COMMIT, VERSION, WORK_ORDER, write_json
from data_intake import load_strict_2016_2017_universe
from legacy_r2_anatomy import run_legacy_r2_anatomy
from report_builder import build_all_reports
from synthetic_suite import run_synthetic_suite
from wave_hierarchy_desc import extract_all_waves_and_audit


def _append_attempt_ledger(priv_dir: Path, entry: dict) -> None:
    p = priv_dir / "ATTEMPT_LEDGER.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")


def main() -> int:
    t0 = time.time()
    include_review = "--include-review" in sys.argv
    priv_dir = CARD_DIR / "private_local"
    ev_dir = CARD_DIR / "evidence"
    priv_dir.mkdir(parents=True, exist_ok=True)
    ev_dir.mkdir(parents=True, exist_ok=True)

    run_start_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _append_attempt_ledger(
        priv_dir,
        {
            "event": "RUN_START",
            "ts_utc": run_start_utc,
            "work_order": WORK_ORDER,
            "version": VERSION,
            "parent_commit": PARENT_COMMIT,
            "frozen_scales": ["W1-S(0.5)", "W1-M(1.0)", "W1-L(2.0)", "W1-XL(4.0)"],
            "parameter_tuning_performed": False,
        },
    )

    # Gate 1: >= 320 synthetic ground-truth paths BEFORE touching real data
    t_s = time.time()
    synthetic_res = run_synthetic_suite()
    write_json(ev_dir / "synthetic_ground_truth.json", synthetic_res)
    print(
        f"[1/7] Synthetic Gate: {synthetic_res['total_passed']}/{synthetic_res['total_instances']} "
        f"disc_mm={synthetic_res['discrete_mismatch_total']} bf_mm={synthetic_res['bruteforce_parity_mismatch_total']} "
        f"({time.time() - t_s:.2f}s)"
    )
    assert synthetic_res["gate_pass"], "Gate 1 synthetic ground truth FAILED!"

    # Strict 2016-2017 intake & conservation
    t_s = time.time()
    tf_dfs, tf_runs, conservation, exposure = load_strict_2016_2017_universe(REPO_ROOT, CARD_DIR)
    print(f"[2/7] Strict 2016-2017 Intake exact={conservation['all_tfs_conservation_exact']} ({time.time() - t_s:.2f}s)")

    # W1 extraction + Gate 2 independent brute-force replay + §4.1 hierarchy + §5 descriptors + §6 distributions
    t_s = time.time()
    (
        waves_df,
        relations_df,
        desc_df,
        paths64,
        causal_clock_audit,
        replay_audit,
        hierarchy_audit,
        scale_distribution,
        run_scale_waves,
    ) = extract_all_waves_and_audit(tf_runs)
    write_json(ev_dir / "causal_clock_audit.json", causal_clock_audit)
    write_json(ev_dir / "independent_algorithm_replay.json", replay_audit)
    write_json(ev_dir / "wave_hierarchy_audit.json", hierarchy_audit)
    write_json(ev_dir / "wave_scale_distribution.json", scale_distribution)
    print(
        f"[3/7] W1 Waves={len(waves_df)} Replay={replay_audit['total_waves_replayed']} "
        f"mm={replay_audit['discrete_mismatches']} ({time.time() - t_s:.2f}s)"
    )
    assert replay_audit["gate_pass"], "Gate 2 independent brute-force replay FAILED!"

    # Gate 3: Independent benchmark + recall / fragmentation / merge + Gate 4 false-ID & random-path controls
    t_s = time.time()
    bench_raw_df = build_independent_reference_moves(tf_runs)
    bench_df, large_move_recall, frag_merge = evaluate_recall_fragmentation_and_merge(
        tf_runs, bench_raw_df, waves_df, desc_df, run_scale_waves
    )
    false_id_audit = run_false_identification_audit(waves_df, desc_df, run_scale_waves)
    random_ctrl = run_random_path_controls(tf_runs, desc_df)
    write_json(ev_dir / "large_move_recall.json", large_move_recall)
    write_json(ev_dir / "fragmentation_and_merge.json", frag_merge)
    write_json(ev_dir / "false_identification_audit.json", false_id_audit)
    write_json(ev_dir / "random_path_control.json", random_ctrl)
    print(
        f"[4/7] Benchmark={len(bench_df)} Recall_ge8={large_move_recall['primary_ge8_confirmable_pooled_recall']} "
        f"Verdict={large_move_recall['large_move_coverage_verdict']} ({time.time() - t_s:.2f}s)"
    )

    # Gate 5: Two-channel autonomous clustering & stability / continuous spectrum test
    t_s = time.time()
    membership_df, cluster_stability = run_two_channel_clustering(waves_df, desc_df, paths64)
    write_json(ev_dir / "cluster_stability.json", cluster_stability)
    print(
        f"[5/7] Two-Channel Clustering Verdict={cluster_stability['natural_taxonomy_verdict']} "
        f"StableTypes={cluster_stability['stable_discrete_type_count']} ({time.time() - t_s:.2f}s)"
    )

    # §9 Legacy R2_H64_WIDE failure anatomy
    t_s = time.time()
    r2_comp_df, legacy_r2_disagreement = run_legacy_r2_anatomy(tf_dfs, waves_df, desc_df)
    write_json(ev_dir / "legacy_r2_disagreement.json", legacy_r2_disagreement)
    print(
        f"[6/7] Legacy R2 Parity={legacy_r2_disagreement['legacy_r2_h64_wide_parity']['exact_parity']} "
        f"Miss_ge4={legacy_r2_disagreement['ge_4_atr']['independent_wave_2x2_and_attribution']['pooled_all_4tf']['r2_miss_rate_at_start_a']} "
        f"Miss_ge8={legacy_r2_disagreement['ge_8_atr']['independent_wave_2x2_and_attribution']['pooled_all_4tf']['r2_miss_rate_at_start_a']} "
        f"({time.time() - t_s:.2f}s)"
    )

    # Persist all 6 private parquets (§10.1)
    pq.write_table(pa.Table.from_pandas(waves_df, preserve_index=False), priv_dir / "natural_waves.parquet")
    pq.write_table(pa.Table.from_pandas(relations_df, preserve_index=False), priv_dir / "wave_relations.parquet")
    pq.write_table(pa.Table.from_pandas(desc_df, preserve_index=False), priv_dir / "wave_descriptors.parquet")
    pq.write_table(pa.Table.from_pandas(membership_df, preserve_index=False), priv_dir / "wave_cluster_membership.parquet")
    pq.write_table(pa.Table.from_pandas(bench_df, preserve_index=False), priv_dir / "independent_reference_moves.parquet")
    pq.write_table(pa.Table.from_pandas(r2_comp_df, preserve_index=False), priv_dir / "legacy_r2_comparison.parquet")

    # Assemble master summary.json with 4 separate verdicts + 5 immutable locks (§12)
    wave_extract_pass = bool(
        synthetic_res["gate_pass"]
        and replay_audit["gate_pass"]
        and causal_clock_audit["all_clock_invariants_exact"]
        and conservation["all_tfs_conservation_exact"]
    )
    eng_pass = bool(
        wave_extract_pass
        and exposure["strict_lt_cutoff_verified"]
        and legacy_r2_disagreement["legacy_r2_h64_wide_parity"]["exact_parity"]
    )
    elapsed_total = round(time.time() - t0, 2)
    summary = {
        "schema_version": "D13_NATURAL_WAVE_SUMMARY_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "parent_commit": PARENT_COMMIT,
        "data_domain": "STRICT_2016_2017_ONLY",
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "elapsed_sec": elapsed_total,
        "verdicts": {
            "ENGINEERING_VERDICT": "PASS" if eng_pass else "FAIL",
            "WAVE_EXTRACTION_VERDICT": "PASS" if wave_extract_pass else "FAIL",
            "LARGE_MOVE_COVERAGE_VERDICT": large_move_recall["large_move_coverage_verdict"],
            "NATURAL_TAXONOMY_VERDICT": cluster_stability["natural_taxonomy_verdict"],
        },
        "immutable_locks": {
            "PREDICTIVE_EDGE": "NOT_TESTED",
            "TRADING_PROFITABILITY": "NOT_TESTED",
            "OUTER_TICKETS_NEW": 0,
            "GPU_HOURS": 0,
            "NEXT_RESEARCH_AUTHORIZATION": "NOT_ISSUED",
        },
        "headline_metrics": {
            "total_waves_all_censoring": int(len(waves_df)),
            "total_complete_uncensored_waves": int(desc_df["is_complete"].sum()),
            "synthetic_passed_of_total": f"{synthetic_res['total_passed']}/{synthetic_res['total_instances']}",
            "bruteforce_replayed_waves": int(replay_audit["total_waves_replayed"]),
            "bruteforce_discrete_mismatches": int(replay_audit["discrete_mismatches"]),
            "ge8_confirmable_single_wave_recall_pooled": large_move_recall["primary_ge8_confirmable_pooled_recall"],
            "ge8_confirmable_single_wave_recall_by_tf": large_move_recall["primary_ge8_confirmable_by_tf_recall"],
            "ge8_confirmable_fragmentation_rate_pooled": frag_merge["benchmark_ge8_confirmable_summary"]["pooled_fragmentation_rate"],
            "ge8_confirmable_over_merge_rate_pooled": frag_merge["benchmark_ge8_confirmable_summary"]["pooled_over_merge_rate"],
            "legacy_r2_miss_rate_ge4_start_a": legacy_r2_disagreement["ge_4_atr"]["independent_wave_2x2_and_attribution"]["pooled_all_4tf"]["r2_miss_rate_at_start_a"],
            "legacy_r2_miss_rate_ge8_start_a": legacy_r2_disagreement["ge_8_atr"]["independent_wave_2x2_and_attribution"]["pooled_all_4tf"]["r2_miss_rate_at_start_a"],
            "stable_discrete_type_count": int(cluster_stability["stable_discrete_type_count"]),
        },
    }
    write_json(ev_dir / "summary.json", summary)

    # Render reports + manifests + REVIEW.zip
    delivery = build_all_reports(CARD_DIR, include_review=include_review)
    _append_attempt_ledger(
        priv_dir,
        {
            "event": "RUN_COMPLETE",
            "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "elapsed_sec": elapsed_total,
            "verdicts": summary["verdicts"],
            "headline_metrics": summary["headline_metrics"],
        },
    )
    print(f"[7/7] Done in {elapsed_total}s. Verdicts={summary['verdicts']}, DeliveryStatus={delivery['status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
