"""Batch 1.5r2 Pre-Execution Protocol Freeze (kaggle_batch15_r2_20261215).

MUST run BEFORE any batch15_r2 computation.
Writes:
- handoff/kaggle_batch15_r2_20261215/PROTOCOL_R2.json (immutable once frozen!)
- handoff/kaggle_batch15_r2_20261215/FREEZE_R2.json (baseline frozen snapshot of all tracked read-only files + r3 170 partition)
- runs/kaggle_batch15_r2_20261215/local_only/freeze_before_r2.json

Appends B15R2_PROTOCOL_FREEZE to runs/evolution_ledger.jsonl & ATTEMPT_LEDGER_R2.jsonl via dynamic max(trial_id)+1.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

from ..batch15.d2_process_and_geometry import A2_PAIRS, B_PRIME_TRIPLETS, IAAFT_SEEDS, MIN_TURN_GAP, NON_OVERLAP_BARS
from ..batch15.isolated_data import (
    CUTOFF_2020_SHANGHAI,
    CUTOFF_2024_SHANGHAI,
    CUTOFF_2025_SHANGHAI,
    DOMESTIC_ALLOWED_10,
    TRANSFER_SYMBOLS,
)
from ..batch15.w2_phase_a_seal import W2_EXCLUDED_POOLS, W2_POOLS
from . import (
    BATCH1_LEGAL_VERDICT_IMMUTABLE,
    PARENT_COMMIT_SHA,
    PARENT_PROTOCOL_ID,
    PROTOCOL_ID,
)
from .common_r2 import (
    B15_OUT,
    BASELINE_LEDGER_MAX_TRIAL_ID,
    BASELINE_LEDGER_PREFIX_LINES,
    BASELINE_LEDGER_PREFIX_SHA256,
    BOOTSTRAP_SEED_R3,
    CANONICAL_CPU_THREADS,
    HANDOFF_R2,
    LOCAL_ONLY_R2,
    OUT_R2,
    READONLY_PROTECTED_DIRS,
    ROOT,
    SEED_R2,
    append_ledger_r2,
    enforce_cpu_only_and_isolate_logs,
    get_environment_info_r2,
    list_git_tracked_files,
    sha256_file,
    verify_baseline_ledger_prefix,
    write_json,
)
from .d2_branch0_ablation_r2 import (
    BOOT_DRAWS_R2,
    V4_GAP_DIFF_LIMIT,
    V4_HARD_STOP_MIN_PAIR,
    V4_L2_DIFF_LIMIT,
    V4_L2_LIMIT,
    V4_TARGET_PER_PAIR,
    get_w1_ablate_b_columns,
    get_w1_pair_scoped_columns,
)


def collect_readonly_freeze_snapshot(repo_root: Path = ROOT) -> dict[str, Any]:
    """Snapshot all 170 r3 protected files (split cleanly into git_tracked vs gitignored_local_required) + all frozen tracked dirs."""
    tracked = list_git_tracked_files(repo_root)
    pb_path = repo_root / "runs" / "kaggle_foundation_r3" / "PROTECTED_BEFORE.json"
    pb: dict[str, str] = json.loads(pb_path.read_text(encoding="utf-8"))

    r3_tracked: dict[str, str] = {}
    r3_local_only: dict[str, str] = {}
    r3_mismatches: list[dict[str, Any]] = []
    for rel, exp_sha in sorted(pb.items()):
        p = repo_root / rel
        if not p.exists():
            r3_mismatches.append({"file": rel, "reason": "MISSING"})
        else:
            act_sha = sha256_file(p)
            if act_sha != exp_sha:
                r3_mismatches.append({"file": rel, "reason": "HASH_MISMATCH", "expected": exp_sha, "actual": act_sha})
        if rel in tracked:
            r3_tracked[rel] = exp_sha
        else:
            r3_local_only[rel] = exp_sha

    readonly_tracked_hashes: dict[str, str] = {}
    for rel in sorted(tracked):
        if any(rel == d or rel.startswith(d + "/") for d in READONLY_PROTECTED_DIRS):
            p = repo_root / rel
            if p.exists() and p.is_file():
                readonly_tracked_hashes[rel] = sha256_file(p)

    # Also record W2-A blind seal receipt + sealed local files SHA256s (read-only reference)
    w2_rec_p = repo_root / "runs" / "kaggle_batch15_20261214" / "W2_SEAL_RECEIPT.json"
    w2_rec = json.loads(w2_rec_p.read_text(encoding="utf-8"))
    w2_sealed_check = {}
    for k, info in w2_rec["sealed_files"].items():
        fp = repo_root / info["file"]
        act = sha256_file(fp) if fp.exists() else "MISSING"
        w2_sealed_check[k] = {
            "file": info["file"],
            "expected_sha256": info["sha256"],
            "actual_sha256": act,
            "matches": bool(act == info["sha256"]),
        }

    # Record baseline D2_TRIPLET.json mtimes/hashes of runs/kaggle_batch15_20261214/local_only/data_access_log.jsonl
    b15_log_p = B15_OUT / "local_only" / "data_access_log.jsonl"
    b15_log_sha = sha256_file(b15_log_p) if b15_log_p.exists() else None

    ledger_prefix = verify_baseline_ledger_prefix(repo_root / "runs" / "evolution_ledger.jsonl")
    ok = (
        len(r3_mismatches) == 0
        and all(v["matches"] for v in w2_sealed_check.values())
        and ledger_prefix["status"] == "PASS"
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "r3_protected_total": len(pb),
        "r3_protected_mismatches": r3_mismatches,
        "r3_protected_git_tracked": r3_tracked,
        "r3_protected_gitignored_local_required": r3_local_only,
        "readonly_tracked_files_count": len(readonly_tracked_hashes),
        "readonly_tracked_files_sha256": readonly_tracked_hashes,
        "w2a_receipt_sha256": sha256_file(w2_rec_p),
        "w2a_sealed_files_verified": w2_sealed_check,
        "b15_local_access_log_sha256_before": b15_log_sha,
        "baseline_evolution_ledger_prefix": ledger_prefix,
    }


def build_protocol_r2_dict() -> dict[str, Any]:
    pkg_dir = Path(__file__).parent
    code_hashes = {p.name: sha256_file(p) for p in sorted(pkg_dir.glob("*.py"))}
    orig_d2 = json.loads((B15_OUT / "D2_TRIPLET.json").read_text(encoding="utf-8"))
    orig_w2 = json.loads((B15_OUT / "W2_SEAL_RECEIPT.json").read_text(encoding="utf-8"))
    orig_geo = json.loads((B15_OUT / "D2_GEOMETRY.json").read_text(encoding="utf-8"))

    pair_scoped_schema = {
        f"{p}_{q}": {
            "W1_pair_scoped_W128": get_w1_pair_scoped_columns(p, q, include_order_and_timing=True),
            "W1_no_order_pair_scoped_W128": get_w1_pair_scoped_columns(p, q, include_order_and_timing=False),
        }
        for p, q in A2_PAIRS
    }

    return {
        "schema": "batch15_r2_branch0_repair_protocol_v1",
        "protocol_id": PROTOCOL_ID,
        "parent_protocol_id": PARENT_PROTOCOL_ID,
        "parent_commit_sha": PARENT_COMMIT_SHA,
        "frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "execution_branch": "codex/batch1-5-r2-branch0-repair",
        "batch1_legal_verdict_immutable": BATCH1_LEGAL_VERDICT_IMMUTABLE,
        "gpu_budget_hours": 0.0,
        "cpu_threads_locked": CANONICAL_CPU_THREADS,
        "authorized_scope": [
            "Branch 0 single-factor D2.1 ablation V0..V5 + W1 linked eval (incl. pair-scoped W1)",
            "A'' 5-dimensional effective sample size audit + 3-level cluster-robust Bootstrap (BS_Q_SYM30D, BS_3WAY_SYM30D, BS_GLOBAL_CAL30D)",
            "H1/H2/H3 statistical verdict revision + P2-A B' direction-unification single-variable ablation + P2-B1 fixed zero-tuning nonlinear probes + P2-B2 1-page non-tau design draft",
            "W2-B v2 cross-2024 outcome boundary purification (CUTOFF_2024_SHANGHAI=1704067200) & 100% ohlc_w128_sha16 verification (W2-A untouched)",
            "Clean git-archive export zero-local-dependency recomputation verifier + 5 anti-tamper must-fail negative unit tests + external read-only r3 audit adapter",
        ],
        "prohibited_scope": [
            "Any GPU usage (CUDA/MPS), Stage 3 (E-Pre/E0/E1/E2), Route 2 distillation model training, Batch 2-4, strategy PnL backtests",
            "Any modification to foundation_v2/r3/r4, batch1, batch15, runs/kaggle_batch15_20261214, handoff/kaggle_batch15_20261214, or existing lines 1..295 of runs/evolution_ledger.jsonl",
            "Any read of OOT_2025 (>=1735689600 Shanghai wall clock), Vault_2026, 5 transfer symbols (CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br), or locked D3 JSONs",
            "Any post-hoc caliper tuning to chase S0 ~= 50% or grid tuning of P2-B1 nonlinear probes",
        ],
        "factual_reconciliation_work_order_prose_vs_d114684a_json": {
            "S1_V0_baseline": {
                "work_order_prose": 0.5650,
                "actual_committed_D2_TRIPLET_json": orig_d2["spaces"]["S1_slope_traj32_224d"]["macro_avg"]["macro_win_rate"],
                "enforcement": "Assert exact <1e-12 parity against actual committed D2_TRIPLET.json (0.5835416666666666).",
            },
            "r3_protected_partition": {
                "work_order_prose": "82 tracked / 88 untracked",
                "actual_committed_git_ls_files": "84 tracked / 86 untracked (total 170)",
                "enforcement": "Verify 84/84 git-tracked in clean export and 170/170 locally; never misreport untracked as cloud-verified.",
            },
            "w2_pools_and_counts": {
                "work_order_prose": "A_Core2_MainTF / B1_Evo2A_Shadow / B2_Evo2A_MainTF (47,333 signals)",
                "actual_committed_W2_SEAL_RECEIPT_json": {
                    "total_sealed_signals": orig_w2["total_sealed_signals"],
                    "pools": {k: v["total_signals"] for k, v in orig_w2["pool_summary"].items()},
                },
                "enforcement": "Operate strictly on actual sealed W2_SEAL_RECEIPT.json pools (A2_SB1_MainTF, B2_Evo2A_MainTF, A1_SB1_ShortTF; 122,252 signals).",
            },
            "d2_geometry_m3_128d": {
                "work_order_prose": "cross-seed ARI=0.2581, J20=0.2194, CKA=0.7720",
                "actual_committed_D2_GEOMETRY_json": {
                    "cross_seed_kmeans32_ari_median": orig_geo["results"]["svd99_primary"]["128D_aligned"]["M3"]["summary"]["cross_seed_kmeans32_ari_median"],
                    "top20_jaccard_median": orig_geo["results"]["svd99_primary"]["128D_aligned"]["M3"]["summary"]["top20_jaccard_median"],
                    "linear_cka_median": orig_geo["results"]["svd99_primary"]["128D_aligned"]["M3"]["summary"]["linear_cka_median"],
                },
                "enforcement": "Recompute directly from anonymized M3 rank4096 embeddings and assert exact match vs D2_GEOMETRY.json.",
            },
            "block_f_test_paths": {
                "work_order_prose": "quant_lib/self_learner/phase3_atlas/tests/test_block_f_core.py",
                "actual_repo_files_14_tests": [
                    "quant_lib/self_learner/phase3_atlas/tests/test_context_extension_f.py",
                    "quant_lib/self_learner/phase3_atlas/tests/test_context_extensions.py",
                ],
                "enforcement": "Run both actual test modules (7 + 7 = 14 tests) untouched.",
            },
        },
        "data_locks": {
            "cutoff_2020_shanghai": CUTOFF_2020_SHANGHAI,
            "cutoff_2024_shanghai": CUTOFF_2024_SHANGHAI,
            "cutoff_2025_shanghai": CUTOFF_2025_SHANGHAI,
            "shanghai_wall_clock_note": "Package & isolated archive close_ts store Shanghai wall-clock epoch seconds (UTC + 28800); 1704067200 = 2024-01-01 00:00:00 CST wall clock, 1735689600 = 2025-01-01 00:00:00 CST wall clock.",
            "transfer_symbols_blocked": sorted(TRANSFER_SYMBOLS),
            "w2_domestic_allowed_10": list(DOMESTIC_ALLOWED_10),
        },
        "ledger_baseline_lock": {
            "baseline_prefix_lines": BASELINE_LEDGER_PREFIX_LINES,
            "baseline_max_trial_id": BASELINE_LEDGER_MAX_TRIAL_ID,
            "baseline_prefix_sha256": BASELINE_LEDGER_PREFIX_SHA256,
            "allocation_rule": "Dynamic fcntl.LOCK_EX max(trial_id)+1; NEVER hardcoded.",
        },
        "modules": {
            "D2_BRANCH0_ABLATION_V0_V5": {
                "pairs": [list(p) for p in A2_PAIRS],
                "min_turn_gap_bars": MIN_TURN_GAP,
                "series_non_overlap_bars": NON_OVERLAP_BARS,
                "single_factor_ladder": [
                    {"id": "V0", "triplets": "V0_original", "dim": 224, "center": "none", "std": "none"},
                    {"id": "V1a", "triplets": "V0_original", "dim": 224, "center": "unsigned_rank_w256_mean", "std": "none"},
                    {"id": "V1b", "triplets": "V0_original", "dim": 224, "center": "s_ref_aligned_rank_w256_mean", "std": "none"},
                    {"id": "V2", "triplets": "V0_original", "dim": 224, "center": "s_ref_aligned_rank_w256_mean", "std": "s_ref_aligned_rank_w256_std_eps1e-8"},
                    {"id": "V3", "triplets": "V0_original", "dim": 64, "center": "s_ref_aligned_rank_w256_mean_pair_subset", "std": "s_ref_aligned_rank_w256_std_pair_subset"},
                    {"id": "V4", "triplets": "V4_symmetric_one_shot", "dim": 224, "center": "s_ref_aligned_rank_w256_mean", "std": "s_ref_aligned_rank_w256_std_eps1e-8"},
                    {"id": "V5", "triplets": "V4_symmetric_one_shot", "dim": 64, "center": "s_ref_aligned_rank_w256_mean_pair_subset", "std": "s_ref_aligned_rank_w256_std_pair_subset"},
                ],
                "v4_symmetric_matching_frozen_one_shot": {
                    "seed_base": SEED_R2,
                    "query_balance": "Exact 1:1 (50/50) Q in p_first vs Q in q_first inside every (pair, timeframe) stratum; paired-round commit with rollback so zero unilateral backfill.",
                    "terminal_l2_limit": V4_L2_LIMIT,
                    "l2_pair_diff_limit": V4_L2_DIFF_LIMIT,
                    "gap_diff_limit": V4_GAP_DIFF_LIMIT,
                    "objective": "argmin |L2(Q,P) - L2(Q,N)| + 0.01 * |g_P - g_N|",
                    "target_per_pair": V4_TARGET_PER_PAIR,
                    "hard_stop_min_per_pair": V4_HARD_STOP_MIN_PAIR,
                    "post_hoc_s0_tuning": False,
                },
                "w1_ablate_b_dim": len(get_w1_ablate_b_columns()),
                "w1_pair_scoped_columns": pair_scoped_schema,
                "bootstrap_draws": BOOT_DRAWS_R2,
                "bootstrap_methods": ["BS_Q_SYM30D", "BS_3WAY_SYM30D", "BS_GLOBAL_CAL30D"],
            },
            "H123_REVISED_AND_ABLATIONS": {
                "d1_bootstrap_seed": BOOTSTRAP_SEED_R3,
                "d1_bootstrap_draws": 20000,
                "d1_total_comparisons": 72,
                "p2a_bprime_direction_ablation": {
                    "triplets": [list(t) for t in B_PRIME_TRIPLETS],
                    "iaaft_seeds": list(IAAFT_SEEDS),
                    "single_toggled_variable": "apply_s_ref_direction_unification in {True, False}",
                },
                "p2b1_nonlinear_probes_fixed_zero_tuning": {
                    "LR_fixed": "StandardScaler + LogisticRegression(C=1.0, max_iter=1000, random_state=42)",
                    "RBF_SVM_fixed": "StandardScaler + SVC(kernel='rbf', C=1.0, gamma='scale', probability=True, random_state=17)",
                    "MLP_1hidden_fixed": "StandardScaler + MLPClassifier(hidden_layer_sizes=(64,), activation='relu', alpha=1.0, max_iter=300, early_stopping=True, random_state=17)",
                    "KNN20_cosine_fixed": "StandardScaler + KNeighborsClassifier(n_neighbors=20, metric='cosine', weights='distance')",
                    "datasets": ["D1 2020-2023 5-fold OOF (2024 separate)", "D2.1 V4 symmetric triplets 5-fold GroupKFold(symbol_Q)"],
                    "hyperparameter_tuning_allowed": False,
                    "modifies_formal_gates": False,
                },
            },
            "W2_B_V2_PURIFICATION": {
                "w2a_seal_untouched": True,
                "pools": {k: {"core": v["core"], "timeframes": list(v["timeframes"])} for k, v in W2_POOLS.items()},
                "excluded_pools": list(W2_EXCLUDED_POOLS),
                "exact_segment_key": "(contract_id, dom_start_date, dom_end_date, bar_idx)",
                "ohlc_w128_sha16_required_match_rate": 1.0,
                "le2023_strict_cutoff": CUTOFF_2024_SHANGHAI,
                "le2023_strict_rule": "max(signal_close_ts, h_end_ts) < 1704067200 per horizon H in {8,16,32,48}; E1/L1-L4 reference requires max(signal_close_ts, e1_exit_ts) < 1704067200.",
                "route2_indep_cluster_floor_per_class": 150,
            },
        },
        "stop1r_decision_tree_section_d1": {
            "evaluation_cohort": "V4/V5 symmetric triplets with conservative_ci_low = min(BS_3WAY_SYM30D.ci_low, BS_GLOBAL_CAL30D.ci_low)",
            "priority": [
                "0. Hard engineering & data hygiene veto gate -> BRANCH_0_HARD_GATE_VETO",
                "1. V5 (64D) < 0.65 -> STOP_TEST_INVALID (retire A'' and pivot to P2-B2 non-tau process benchmark)",
                "2. S3 (128D) on V4 >= 0.68 AND S3-S0 conservative 95% CI lb > +0.10 -> BRANCH_1_DIRECTION_ALIGNMENT_RESCUE (if S3-S2 >= +0.05) else BRANCH_2_REPRESENTATION_OK_DOWNSTREAM_MISMATCH",
                "3. Exam valid (V4 or V5 >= 0.68 with dS0 cons_lb > +0.10) AND encoders weak (S2,S3 < 0.60 or dS0 cons_lb <= +0.03, and P2-B1 nonlinear pre-init < +0.05) AND W1 pass ((W1_full or W1_pair_scoped) >= 0.70 with dS0 >= +0.10 AND W1_no_order dS0 cons_lb > +0.03) -> BRANCH_3_WHITEBOX_FIRST_PAUSE_STAGE3",
                "4. Exam valid AND encoders weak AND W1 criteria NOT met -> HOLD_GREY_ZONE_ENCODER_FROZEN",
                "5. Otherwise -> HOLD_GREY_ZONE_STOP1R",
            ],
            "route2_independent_gate": "Eligible for next-round review authorization ONLY IF sha16_rate == 1.0 AND le2023_cross2024_leaks == 0 AND all pools have >=150 16-bar independent clusters in BOTH High-NetAdvance and L1+L2.",
        },
        "code_sha256": code_hashes,
        "environment": get_environment_info_r2(ROOT),
    }


def freeze_batch15_r2_protocol() -> dict[str, Any]:
    enforce_cpu_only_and_isolate_logs(2)
    snap = collect_readonly_freeze_snapshot(ROOT)
    if snap["status"] != "PASS":
        raise RuntimeError(f"HARD STOP (Section C.13 #1): Pre-execution freeze integrity FAILED: {snap}")

    HANDOFF_R2.mkdir(parents=True, exist_ok=True)
    LOCAL_ONLY_R2.mkdir(parents=True, exist_ok=True)
    write_json(LOCAL_ONLY_R2 / "freeze_before_r2.json", snap)

    proto = build_protocol_r2_dict()
    proto_p = write_json(HANDOFF_R2 / "PROTOCOL_R2.json", proto)
    proto_sha = sha256_file(proto_p)

    freeze_doc = {
        "schema": "batch15_r2_freeze_v1",
        "protocol_id": PROTOCOL_ID,
        "parent_protocol_id": PARENT_PROTOCOL_ID,
        "parent_commit_sha": PARENT_COMMIT_SHA,
        "frozen_at_utc": proto["frozen_at_utc"],
        "protocol_r2_json_file": str(proto_p.relative_to(ROOT)),
        "protocol_r2_sha256": proto_sha,
        "batch1_legal_verdict_immutable": BATCH1_LEGAL_VERDICT_IMMUTABLE,
        "baseline_evolution_ledger_prefix": snap["baseline_evolution_ledger_prefix"],
        "r3_protected_total": snap["r3_protected_total"],
        "r3_protected_git_tracked_count": len(snap["r3_protected_git_tracked"]),
        "r3_protected_gitignored_local_required_count": len(snap["r3_protected_gitignored_local_required"]),
        "r3_protected_git_tracked": snap["r3_protected_git_tracked"],
        "r3_protected_gitignored_local_required": snap["r3_protected_gitignored_local_required"],
        "readonly_tracked_files_count": snap["readonly_tracked_files_count"],
        "readonly_tracked_files_sha256": snap["readonly_tracked_files_sha256"],
        "w2a_receipt_sha256": snap["w2a_receipt_sha256"],
        "code_r2_sha256": proto["code_sha256"],
        "deliverable_artifacts_sha256": {},  # Populated at closeout after all runs finish
    }
    freeze_p = write_json(HANDOFF_R2 / "FREEZE_R2.json", freeze_doc)

    row = append_ledger_r2(
        "B15R2_PROTOCOL_FREEZE",
        "FROZEN",
        {
            "protocol_r2_sha256": proto_sha,
            "freeze_r2_initial_sha256": sha256_file(freeze_p),
            "r3_protected_total": snap["r3_protected_total"],
            "r3_git_tracked": len(snap["r3_protected_git_tracked"]),
            "r3_local_required": len(snap["r3_protected_gitignored_local_required"]),
            "readonly_tracked_files": snap["readonly_tracked_files_count"],
            "gpu_hours_used": 0.0,
        },
        track="freeze_r2",
        protocol_sha256=proto_sha,
    )
    freeze_doc["freeze_trial_id"] = row["trial_id"]
    write_json(freeze_p, freeze_doc)
    return freeze_doc


if __name__ == "__main__":
    out = freeze_batch15_r2_protocol()
    print(json.dumps({
        "status": "FROZEN",
        "trial_id": out["freeze_trial_id"],
        "protocol_r2_sha256": out["protocol_r2_sha256"],
        "r3_git_tracked": out["r3_protected_git_tracked_count"],
        "r3_local_required": out["r3_protected_gitignored_local_required_count"],
        "readonly_tracked_files": out["readonly_tracked_files_count"],
    }, indent=2, ensure_ascii=False))
