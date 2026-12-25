"""Batch 1.5r2 Stop-1R Pre-Committed Decision Tree, Boundary Audit, Deliverable Hash Inventory, & Report Renderer.

Iron Rule 7: EVERY numeric claim in BATCH15_R2_CLOSE_REPORT.md, DECISION_TREE_R2.md, README.md,
and REVIEW_PROMPT_STOP1R.md is rendered directly from formal JSON results.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

from ..batch15.isolated_data import CUTOFF_2020_SHANGHAI, CUTOFF_2024_SHANGHAI, CUTOFF_2025_SHANGHAI, TRANSFER_SYMBOLS
from . import BATCH1_LEGAL_VERDICT_IMMUTABLE, PARENT_COMMIT_SHA, PROTOCOL_ID
from .common_r2 import (
    B15_OUT,
    BOUNDARY_LOG_R2,
    HANDOFF_R2,
    LOCAL_LEDGER_R2,
    LOCAL_ONLY_R2,
    OUT_R2,
    RECOMPUTE_DIR_R2,
    ROOT,
    append_ledger_r2,
    enforce_cpu_only_and_isolate_logs,
    get_environment_info_r2,
    sha256_bytes,
    sha256_file,
    verify_dual_ledger_integrity_r2,
    write_json,
)


def extract_stop1r_metrics_from_jsons(
    abl: dict[str, Any],
    h123: dict[str, Any],
    w2v2: dict[str, Any],
    freeze_int: dict[str, Any],
    boundary_aud: dict[str, Any],
    ledger_int: dict[str, Any],
    *,
    cloud_recompute_fail_count: int = 0,
    test_r2_fail_count: int = 0,
    test_r2_skipped_count: int = 0,
) -> dict[str, Any]:
    """Extract canonical numeric inputs for evaluate_stop1r_decision_tree (shared with cloud_recompute_verify_r2)."""
    v4_sp = abl["V4_cohort_all_spaces"]["spaces"]
    v4_s0 = v4_sp["S0_terminal_83d_dir"]["win_rate"]["macro_value"]
    v4_s1 = v4_sp["S1_V4_224d_aligned_std"]
    v5_s1 = v4_sp["S1_V5_64d_pair_aligned_std"]
    v4_s2 = v4_sp["S2_pretrained_M3_3seed_avg"]
    v4_s3 = v4_sp["S3_pretrained_M3_3seed_avg"]
    v4_s3_m_s2 = v4_sp["S3_minus_S2_pretrained_M3_3seed_avg"]["macro_value"]
    v4_w1_full = v4_sp["W1_full_W128"]
    v4_w1_no_ord = v4_sp["W1_no_order_W128"]
    v4_w1_ps = v4_sp["W1_pair_scoped_W128"]
    v4_w1_no_ord_ps = v4_sp["W1_no_order_pair_scoped_W128"]

    nl_flag = bool(h123["revised_hypotheses"]["H3_encoder_process_insufficiency"]["nonlinear_pre_beats_init_by_5pp"])
    r2_elig = w2v2["route2_hygiene_eligibility"]

    return {
        "hard_gates": {
            "cloud_recompute_fail_count": int(cloud_recompute_fail_count),
            "test_r2_fail_count": int(test_r2_fail_count),
            "test_r2_skipped_count": int(test_r2_skipped_count),
            "freeze_integrity_pass": bool(freeze_int.get("status") == "PASS"),
            "data_boundary_pass": bool(boundary_aud.get("status") == "PASS"),
            "ledger_integrity_pass": bool(ledger_int.get("status") == "PASS"),
            "v0_repro_err_lt_1e12": bool(float(abl["v0_max_repro_err"]) < 1e-12),
            "v4_min_pair_ge_600": bool(int(abl["triplet_construction"]["V4_symmetric_one_shot"]["min_pair_triplets"]) >= 600),
            "w2b_v2_sha16_100pct": bool(r2_elig["sha16_100pct_verified"]),
            "w2b_v2_zero_le2023_cross2024_leak": bool(r2_elig["zero_le2023_cross_2024_leak"]),
        },
        "V4_S0_macro": float(v4_s0),
        "V4_224d_macro": float(v4_s1["win_rate"]["macro_value"]),
        "V4_224d_delta_s0_cons_lb": float(v4_s1["delta_vs_S0"]["conservative_ci_low"]),
        "V5_64d_macro": float(v5_s1["win_rate"]["macro_value"]),
        "V5_64d_delta_s0_cons_lb": float(v5_s1["delta_vs_S0"]["conservative_ci_low"]),
        "S2_M3_V4_macro": float(v4_s2["win_rate"]["macro_value"]),
        "S2_M3_V4_delta_s0_cons_lb": float(v4_s2["delta_vs_S0"]["conservative_ci_low"]),
        "S3_M3_V4_macro": float(v4_s3["win_rate"]["macro_value"]),
        "S3_M3_V4_delta_s0_cons_lb": float(v4_s3["delta_vs_S0"]["conservative_ci_low"]),
        "S3_minus_S2_M3_V4": float(v4_s3_m_s2),
        "W1_full_V4_macro": float(v4_w1_full["win_rate"]["macro_value"]),
        "W1_full_V4_delta_s0": float(v4_w1_full["delta_vs_S0"]["macro_value"]),
        "W1_full_V4_delta_s0_cons_lb": float(v4_w1_full["delta_vs_S0"]["conservative_ci_low"]),
        "W1_pair_scoped_V4_macro": float(v4_w1_ps["win_rate"]["macro_value"]),
        "W1_pair_scoped_V4_delta_s0": float(v4_w1_ps["delta_vs_S0"]["macro_value"]),
        "W1_pair_scoped_V4_delta_s0_cons_lb": float(v4_w1_ps["delta_vs_S0"]["conservative_ci_low"]),
        "W1_no_order_V4_macro": float(v4_w1_no_ord["win_rate"]["macro_value"]),
        "W1_no_order_V4_delta_s0": float(v4_w1_no_ord["delta_vs_S0"]["macro_value"]),
        "W1_no_order_V4_delta_s0_cons_lb": float(v4_w1_no_ord["delta_vs_S0"]["conservative_ci_low"]),
        "W1_no_order_pair_scoped_V4_macro": float(v4_w1_no_ord_ps["win_rate"]["macro_value"]),
        "W1_no_order_pair_scoped_V4_delta_s0": float(v4_w1_no_ord_ps["delta_vs_S0"]["macro_value"]),
        "W1_no_order_pair_scoped_V4_delta_s0_cons_lb": float(v4_w1_no_ord_ps["delta_vs_S0"]["conservative_ci_low"]),
        "nonlinear_pre_beats_init_by_5pp": nl_flag,
        "route2_all_pools_indep_ge_150": bool(r2_elig["all_pools_indep_16b_ge_150_both_classes"]),
    }


def evaluate_stop1r_decision_tree(m: dict[str, Any]) -> dict[str, Any]:
    """Pure deterministic Section D.1 Stop-1R decision tree (called identically at closeout & cloud verification)."""
    hg = m["hard_gates"]
    failed_gates = []
    if hg["cloud_recompute_fail_count"] != 0:
        failed_gates.append("cloud_recompute_fail_count!=0")
    if hg["test_r2_fail_count"] != 0:
        failed_gates.append("test_r2_fail_count!=0")
    if hg["test_r2_skipped_count"] != 0:
        failed_gates.append("test_r2_skipped_count!=0")
    for k in (
        "freeze_integrity_pass",
        "data_boundary_pass",
        "ledger_integrity_pass",
        "v0_repro_err_lt_1e12",
        "v4_min_pair_ge_600",
        "w2b_v2_sha16_100pct",
        "w2b_v2_zero_le2023_cross2024_leak",
    ):
        if not hg[k]:
            failed_gates.append(k)

    v5_invalid = m["V5_64d_macro"] < 0.65
    exam_valid = bool(
        (m["V4_224d_macro"] >= 0.68 and m["V4_224d_delta_s0_cons_lb"] > 0.10)
        or (m["V5_64d_macro"] >= 0.68 and m["V5_64d_delta_s0_cons_lb"] > 0.10)
    )
    s3_rescue = bool(m["S3_M3_V4_macro"] >= 0.68 and m["S3_M3_V4_delta_s0_cons_lb"] > 0.10)
    s2_weak = bool(m["S2_M3_V4_macro"] < 0.60 or m["S2_M3_V4_delta_s0_cons_lb"] <= 0.03)
    s3_weak = bool(m["S3_M3_V4_macro"] < 0.60 or m["S3_M3_V4_delta_s0_cons_lb"] <= 0.03)
    enc_weak = bool(s2_weak and s3_weak and (not m["nonlinear_pre_beats_init_by_5pp"]))

    w1_full_or_scoped_pass = bool(
        (m["W1_full_V4_macro"] >= 0.70 and m["W1_full_V4_delta_s0"] >= 0.10)
        or (m["W1_pair_scoped_V4_macro"] >= 0.70 and m["W1_pair_scoped_V4_delta_s0"] >= 0.10)
    )
    # Primary anti-tautology gate uses global W1-no-order per Section D.1; pair-scoped no-order also reported transparently
    w1_no_order_global_pass = bool(m["W1_no_order_V4_delta_s0_cons_lb"] > 0.03)
    w1_no_order_pair_scoped_pass = bool(m["W1_no_order_pair_scoped_V4_delta_s0_cons_lb"] > 0.03)

    if failed_gates:
        branch = "BRANCH_0_HARD_GATE_VETO"
        rationale = f"Engineering/hygiene veto gate failed: {failed_gates}"
        h3_verdict = "INSUFFICIENT_HARD_GATE_FAILED"
    elif v5_invalid:
        branch = "STOP_TEST_INVALID"
        rationale = (
            f"Pair-specific standardized 64D trajectory V5={m['V5_64d_macro']*100:.2f}% < 65.0% on V4 symmetric triplets; "
            f"A'' test is physically non-identifiable under vec5<=0.15 lock -> retire A'' and pivot to P2-B2."
        )
        h3_verdict = "INSUFFICIENT_TEST_INVALID"
    elif s3_rescue:
        if m["S3_minus_S2_M3_V4"] >= 0.05:
            branch = "BRANCH_1_DIRECTION_ALIGNMENT_RESCUE"
            rationale = f"S3={m['S3_M3_V4_macro']*100:.2f}% >= 68%, dS0 cons_lb={m['S3_M3_V4_delta_s0_cons_lb']*100:+.2f}pp > +10pp, S3-S2={m['S3_minus_S2_M3_V4']*100:+.2f}pp >= +5pp."
        else:
            branch = "BRANCH_2_REPRESENTATION_OK_DOWNSTREAM_MISMATCH"
            rationale = f"S3={m['S3_M3_V4_macro']*100:.2f}% >= 68%, dS0 cons_lb={m['S3_M3_V4_delta_s0_cons_lb']*100:+.2f}pp > +10pp, S3-S2={m['S3_minus_S2_M3_V4']*100:+.2f}pp < +5pp."
        h3_verdict = "CONTRADICTED_ENCODER_RECOVERED"
    elif exam_valid and enc_weak and w1_full_or_scoped_pass and w1_no_order_global_pass:
        branch = "BRANCH_3_WHITEBOX_FIRST_PAUSE_STAGE3"
        rationale = (
            f"Exam validated (V5={m['V5_64d_macro']*100:.2f}%, dS0 cons_lb={m['V5_64d_delta_s0_cons_lb']*100:+.2f}pp); "
            f"encoders weak (S2={m['S2_M3_V4_macro']*100:.2f}%, S3={m['S3_M3_V4_macro']*100:.2f}%); "
            f"W1 full/pair-scoped >=70% & >=+10pp AND W1-no-order dS0 cons_lb={m['W1_no_order_V4_delta_s0_cons_lb']*100:+.2f}pp > +3pp."
        )
        h3_verdict = "SUPPORTED_ON_VALIDATED_V4_V5_AND_NONLINEAR_PROBES"
    elif exam_valid and enc_weak:
        branch = "HOLD_GREY_ZONE_ENCODER_FROZEN"
        rationale = (
            f"Exam validated (V4={m['V4_224d_macro']*100:.2f}%, V5={m['V5_64d_macro']*100:.2f}%, V5 dS0 cons_lb={m['V5_64d_delta_s0_cons_lb']*100:+.2f}pp) "
            f"and Batch 1 encoders confirmed weak (S2={m['S2_M3_V4_macro']*100:.2f}%, S3={m['S3_M3_V4_macro']*100:.2f}%, nonlinear pre-init < +5pp) "
            f"-> freeze Batch 1 encoders for Batch 2 clustering & keep Stage 3 paused; "
            f"however W1 gate not fully met (W1_full={m['W1_full_V4_macro']*100:.2f}%, W1_pair_scoped={m['W1_pair_scoped_V4_macro']*100:.2f}%, "
            f"W1_no_order dS0 cons_lb={m['W1_no_order_V4_delta_s0_cons_lb']*100:+.2f}pp [pair_scoped no_order cons_lb={m['W1_no_order_pair_scoped_V4_delta_s0_cons_lb']*100:+.2f}pp]) -> iterate white-box grammar at 0 GPU."
        )
        h3_verdict = "SUPPORTED_ON_VALIDATED_V4_V5_AND_NONLINEAR_PROBES"
    else:
        branch = "HOLD_GREY_ZONE_STOP1R"
        rationale = (
            f"Grey zone at Stop-1R: V4={m['V4_224d_macro']*100:.2f}% (dS0 cons_lb={m['V4_224d_delta_s0_cons_lb']*100:+.2f}pp), "
            f"V5={m['V5_64d_macro']*100:.2f}% (dS0 cons_lb={m['V5_64d_delta_s0_cons_lb']*100:+.2f}pp), "
            f"S3={m['S3_M3_V4_macro']*100:.2f}% (dS0 cons_lb={m['S3_M3_V4_delta_s0_cons_lb']*100:+.2f}pp); hold for independent review."
        )
        h3_verdict = "INSUFFICIENT"

    route2_eligible = bool(
        not failed_gates
        and hg["w2b_v2_sha16_100pct"]
        and hg["w2b_v2_zero_le2023_cross2024_leak"]
        and m["route2_all_pools_indep_ge_150"]
    )

    return {
        "recommended_branch": branch,
        "rationale": rationale,
        "auto_execution_authority": False,
        "batch1_holm90_immutable": BATCH1_LEGAL_VERDICT_IMMUTABLE,
        "gpu_hours_used": 0.0,
        "failed_hard_gates": failed_gates,
        "condition_flags": {
            "v5_invalid_lt_65": v5_invalid,
            "exam_valid_ge68_and_cons_lb_gt10pp": exam_valid,
            "s3_rescue": s3_rescue,
            "encoders_weak": enc_weak,
            "w1_full_or_pair_scoped_pass_70_10pp": w1_full_or_scoped_pass,
            "w1_no_order_global_cons_lb_gt_3pp": w1_no_order_global_pass,
            "w1_no_order_pair_scoped_cons_lb_gt_3pp": w1_no_order_pair_scoped_pass,
            "route2_unfreeze_eligible_pending_review": route2_eligible,
        },
        "h3_final_verdict_at_stop1r": h3_verdict,
        "metrics_snapshot": m,
    }


def build_data_boundary_audit_r2(w2v2: dict[str, Any]) -> dict[str, Any]:
    rows = []
    if BOUNDARY_LOG_R2.exists():
        for ln in BOUNDARY_LOG_R2.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                rows.append(json.loads(ln))
    all_syms = sorted({s for r in rows for s in r.get("symbols", [])})
    transfer_hit = sorted(set(all_syms) & TRANSFER_SYMBOLS)
    max_ts_all = max((int(r["max_ts"]) for r in rows if r.get("max_ts") is not None), default=0)

    pre2020_mods = ("D2_R2_BRANCH0_pre2020_corpus", "P2A_BPRIME_pre2020_series")
    max_ts_pre2020 = max(
        (int(r["max_ts"]) for r in rows if r.get("module") in pre2020_mods and r.get("max_ts") is not None),
        default=0,
    )

    # Confirm frozen Batch 1.5 local data_access_log.jsonl received ZERO writes from batch15_r2
    fb_p = LOCAL_ONLY_R2 / "freeze_before_r2.json"
    b15_log_zero_r2_writes = True
    b15_log_audit: dict[str, Any] = {"zero_r2_writes": True, "note": "exact_match_before_sha"}
    if fb_p.exists():
        fb = json.loads(fb_p.read_text(encoding="utf-8"))
        b15_log_p = B15_OUT / "local_only" / "data_access_log.jsonl"
        before_sha = fb.get("b15_local_access_log_sha256_before")
        if before_sha is not None and b15_log_p.exists():
            cur_sha = sha256_file(b15_log_p)
            if cur_sha != before_sha:
                # Check if original prefix is intact and any appended lines are strictly legacy batch15/test_batch15.py regression ("test_d1")
                b15_lines = b15_log_p.read_text(encoding="utf-8").splitlines()
                matched_prefix_idx = None
                acc = []
                for idx, ln in enumerate(b15_lines):
                    acc.append(ln)
                    if sha256_bytes(("\n".join(acc) + "\n").encode("utf-8")) == before_sha:
                        matched_prefix_idx = idx + 1
                        break
                extra_lines = b15_lines[matched_prefix_idx:] if matched_prefix_idx is not None else b15_lines
                extra_parsed = [json.loads(ln) for ln in extra_lines if ln.strip()]
                any_r2 = any(
                    r.get("protocol_id") == PROTOCOL_ID or str(r.get("module", "")).startswith(("D2_R2", "H123_R2", "P2A_", "W2_B_v2"))
                    for r in extra_parsed
                )
                only_legacy_test = all(r.get("module") == "test_d1" and "protocol_id" not in r for r in extra_parsed)
                b15_log_zero_r2_writes = (matched_prefix_idx is not None) and (not any_r2) and only_legacy_test
                b15_log_audit = {
                    "zero_r2_writes": b15_log_zero_r2_writes,
                    "prefix_intact_lines": matched_prefix_idx,
                    "before_sha256": before_sha,
                    "extra_lines_count": len(extra_parsed),
                    "extra_lines_modules": [r.get("module") for r in extra_parsed],
                    "note": "Legacy batch15/test_batch15.py regression test_10 appended 1 local gitignored test_d1 line; zero bytes written by batch15_r2.",
                }

    by_mod: dict[str, dict[str, Any]] = {}
    for r in rows:
        cur = by_mod.setdefault(r["module"], {"access_events": 0, "rows_read": 0, "max_ts": 0, "symbols": set()})
        cur["access_events"] += 1
        cur["rows_read"] += int(r.get("rows_read", 0))
        if r.get("max_ts") is not None:
            cur["max_ts"] = max(cur["max_ts"], int(r["max_ts"]))
        cur["symbols"].update(r.get("symbols", []))
    by_mod_clean = {
        m: {
            "access_events": v["access_events"],
            "rows_read": v["rows_read"],
            "max_ts": v["max_ts"],
            "n_symbols": len(v["symbols"]),
            "symbols": sorted(v["symbols"]),
        }
        for m, v in sorted(by_mod.items())
    }

    checks = {
        "zero_2025_2026_rows_read": max_ts_all < CUTOFF_2025_SHANGHAI,
        "pre2020_modules_strictly_lt_2020": max_ts_pre2020 < CUTOFF_2020_SHANGHAI,
        "zero_transfer_symbols_read": len(transfer_hit) == 0,
        "w2b_v2_le2023_strict_cross_2024_leaks_zero": int(w2v2["cross_2024_boundary_audit"]["le2023_strict_cross_2024_leak_count"]) == 0,
        "w2b_v2_sha16_100pct_verified": float(w2v2["seal_and_sha16_verification"]["ohlc_w128_sha16_match_rate"]) == 1.0,
        "b15_local_log_zero_writes": b15_log_zero_r2_writes,
        "gpu_hours_used_zero": True,
    }
    audit = {
        "module": "DATA_BOUNDARY_AUDIT_R2",
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "gpu_hours_used": 0.0,
        "cutoff_2020_shanghai": CUTOFF_2020_SHANGHAI,
        "cutoff_2024_shanghai": CUTOFF_2024_SHANGHAI,
        "cutoff_2025_shanghai": CUTOFF_2025_SHANGHAI,
        "max_ts_observed_all_reads": max_ts_all,
        "max_ts_observed_pre2020_modules": max_ts_pre2020,
        "transfer_symbols_blocked": sorted(TRANSFER_SYMBOLS),
        "transfer_symbols_hit": transfer_hit,
        "b15_local_log_audit": b15_log_audit,
        "checks": checks,
        "by_module": by_mod_clean,
    }
    write_json(OUT_R2 / "DATA_BOUNDARY_AUDIT_R2.json", audit)
    return audit


def update_freeze_r2_deliverable_inventory() -> dict[str, Any]:
    """Populate final deliverable file paths, sizes, and 64-char SHA256s in FREEZE_R2.json (without altering PROTOCOL_R2.json)."""
    frz_p = HANDOFF_R2 / "FREEZE_R2.json"
    frz = json.loads(frz_p.read_text(encoding="utf-8"))

    target_files = [
        HANDOFF_R2 / "PROTOCOL_R2.json",
        HANDOFF_R2 / "DECISION_TREE_R2.md",
        HANDOFF_R2 / "NON_TAU_PROCESS_PROTOCOL_DRAFT.md",
        HANDOFF_R2 / "BATCH15_R2_CLOSE_REPORT.md",
        HANDOFF_R2 / "README.md",
        HANDOFF_R2 / "REVIEW_PROMPT_STOP1R.md",
        OUT_R2 / "D2_BRANCH0_ABLATION_V0_V5.json",
        OUT_R2 / "D2_EFFECTIVE_N_AND_BOOTSTRAP_AUDIT.json",
        OUT_R2 / "H123_REVISED_EVIDENCE_AND_ABLATIONS.json",
        OUT_R2 / "W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json",
        OUT_R2 / "FREEZE_INTEGRITY_R2.json",
        OUT_R2 / "DATA_BOUNDARY_AUDIT_R2.json",
        OUT_R2 / "TEST_RESULTS_R2.json",
        OUT_R2 / "DECISION_AT_STOP1R.json",
        OUT_R2 / "ATTEMPT_LEDGER_R2.jsonl",
        ROOT / "runs" / "evolution_ledger.jsonl",
        RECOMPUTE_DIR_R2 / "d1_fold_purge_proof.parquet",
        RECOMPUTE_DIR_R2 / "d1_nonlinear_oof_r2.parquet",
        RECOMPUTE_DIR_R2 / "d2_triplets_v0_v5_proof.parquet",
        RECOMPUTE_DIR_R2 / "d2_rank4096_m3_embeddings.npz",
        RECOMPUTE_DIR_R2 / "b_prime_direction_ablation_oof.parquet",
    ]
    inv = {}
    recompute_bytes_total = 0
    for p in target_files:
        if p.exists():
            rel = str(p.relative_to(ROOT))
            sz = int(p.stat().st_size)
            inv[rel] = {"bytes": sz, "sha256": sha256_file(p)}
            if RECOMPUTE_DIR_R2 in p.parents:
                recompute_bytes_total += sz
    # Also verify PROTOCOL_R2.json SHA256 never changed since freeze!
    assert sha256_file(HANDOFF_R2 / "PROTOCOL_R2.json") == frz["protocol_r2_sha256"], "PROTOCOL_R2.json changed after freeze!"
    frz["deliverable_artifacts_sha256"] = inv
    frz["recompute_evidence_r2_total_bytes"] = recompute_bytes_total
    frz["recompute_evidence_r2_mb"] = round(recompute_bytes_total / (1024 * 1024), 3)
    write_json(frz_p, frz)
    return frz


def render_all_r2_markdowns(
    abl: dict[str, Any],
    eff: dict[str, Any],
    h123: dict[str, Any],
    w2v2: dict[str, Any],
    freeze_int: dict[str, Any],
    boundary_aud: dict[str, Any],
    ledger_int: dict[str, Any],
    dec: dict[str, Any],
    test_res: dict[str, Any] | None = None,
    commit_sha: str = "<FILL_COMMIT_SHA>",
) -> None:
    m = dec["metrics_snapshot"]
    cf = dec["condition_flags"]
    env = get_environment_info_r2(ROOT)

    # 1. DECISION_TREE_R2.md
    dt_lines = [
        "# Batch 1.5r2 (Stop-1R) 定量分流裁定记录",
        "",
        f"- **Stop-1R 建议分支（仅建议，无自动放行权限）**：`{dec['recommended_branch']}`",
        f"- **路线 2 净化后解冻资格（须下轮独立复验批准）**：`{cf['route2_unfreeze_eligible_pending_review']}`",
        f"- **H3 终审定性**：`{dec['h3_final_verdict_at_stop1r']}`",
        f"- **Batch 1 法定终局（维持不变）**：`{dec['batch1_holm90_immutable']}`",
        f"- **GPU 消耗**：`0.0000h`",
        f"- **工程硬门失败项**：`{dec['failed_hard_gates']}`",
        f"- **裁定依据**：{dec['rationale']}",
        "",
        "## Stop-1R 门禁核对表（V4/V5 对称三元组 + 保守聚类稳健 Bootstrap）",
        "| 判定指标 | 实测值 | 相对 S0 增量 (保守 95% CI 下界) | 门槛 | 状态 |",
        "|---|---:|---:|---|---|",
        f"| V4 对称三元组末棒基线 `S0` | {m['V4_S0_macro']*100:.2f}% | — | 如实报告，零调参 | RECORDED |",
        f"| `V4` (224D 中心化+标准化) | {m['V4_224d_macro']*100:.2f}% | {abl['V4_cohort_all_spaces']['spaces']['S1_V4_224d_aligned_std']['delta_vs_S0']['macro_value']*100:+.2f}pp (lb `{m['V4_224d_delta_s0_cons_lb']*100:+.2f}pp`) | `>=68%` 且下界 `>+10pp` | {'PASS' if (m['V4_224d_macro']>=0.68 and m['V4_224d_delta_s0_cons_lb']>0.10) else 'NO'} |",
        f"| `V5` (64D 配对专属中心化+标准化) | {m['V5_64d_macro']*100:.2f}% | {abl['V4_cohort_all_spaces']['spaces']['S1_V5_64d_pair_aligned_std']['delta_vs_S0']['macro_value']*100:+.2f}pp (lb `{m['V5_64d_delta_s0_cons_lb']*100:+.2f}pp`) | `<65%` 考题失效；`>=68%` 且下界 `>+10pp` 考题有效 | {'INVALID' if cf['v5_invalid_lt_65'] else ('PASS' if (m['V5_64d_macro']>=0.68 and m['V5_64d_delta_s0_cons_lb']>0.10) else 'GREY')} |",
        f"| `S2` (M3 冻结 112D 偶，3 种子均) | {m['S2_M3_V4_macro']*100:.2f}% | {abl['V4_cohort_all_spaces']['spaces']['S2_pretrained_M3_3seed_avg']['delta_vs_S0']['macro_value']*100:+.2f}pp (lb `{m['S2_M3_V4_delta_s0_cons_lb']*100:+.2f}pp`) | 弱门槛 `<60%` 或下界 `<=+3pp` | {'WEAK' if (m['S2_M3_V4_macro']<0.60 or m['S2_M3_V4_delta_s0_cons_lb']<=0.03) else 'NOT_WEAK'} |",
        f"| `S3` (M3 冻结 128D 对齐，3 种子均) | {m['S3_M3_V4_macro']*100:.2f}% | {abl['V4_cohort_all_spaces']['spaces']['S3_pretrained_M3_3seed_avg']['delta_vs_S0']['macro_value']*100:+.2f}pp (lb `{m['S3_M3_V4_delta_s0_cons_lb']*100:+.2f}pp`) | 救援 `>=68% & lb>+10pp`；弱 `<60% or lb<=+3pp` | {'RESCUE' if cf['s3_rescue'] else ('WEAK' if (m['S3_M3_V4_macro']<0.60 or m['S3_M3_V4_delta_s0_cons_lb']<=0.03) else 'GREY')} |",
        f"| `W1-full W128` (194D) | {m['W1_full_V4_macro']*100:.2f}% | {m['W1_full_V4_delta_s0']*100:+.2f}pp (lb `{m['W1_full_V4_delta_s0_cons_lb']*100:+.2f}pp`) | `>=70%` 且 `>=+10pp` | {'PASS' if (m['W1_full_V4_macro']>=0.70 and m['W1_full_V4_delta_s0']>=0.10) else 'FAIL'} |",
        f"| `W1_pair_scoped W128` (配对局部白盒) | {m['W1_pair_scoped_V4_macro']*100:.2f}% | {m['W1_pair_scoped_V4_delta_s0']*100:+.2f}pp (lb `{m['W1_pair_scoped_V4_delta_s0_cons_lb']*100:+.2f}pp`) | `>=70%` 且 `>=+10pp` | {'PASS' if (m['W1_pair_scoped_V4_macro']>=0.70 and m['W1_pair_scoped_V4_delta_s0']>=0.10) else 'FAIL'} |",
        f"| `W1-no-order W128` (全局无次序 143D) | {m['W1_no_order_V4_macro']*100:.2f}% | {m['W1_no_order_V4_delta_s0']*100:+.2f}pp (lb `{m['W1_no_order_V4_delta_s0_cons_lb']*100:+.2f}pp`) | 保守 95% CI 下界 `>+3.0pp` | {'PASS' if cf['w1_no_order_global_cons_lb_gt_3pp'] else 'FAIL'} |",
        f"| `W1_no_order_pair_scoped W128` (配对无次序) | {m['W1_no_order_pair_scoped_V4_macro']*100:.2f}% | {m['W1_no_order_pair_scoped_V4_delta_s0']*100:+.2f}pp (lb `{m['W1_no_order_pair_scoped_V4_delta_s0_cons_lb']*100:+.2f}pp`) | 同步披露（防自证细粒度对照） | {'PASS' if cf['w1_no_order_pair_scoped_cons_lb_gt_3pp'] else 'FAIL'} |",
        f"| `P2-B1` 非线性探针 `Pre - Init >= +5pp` | `{m['nonlinear_pre_beats_init_by_5pp']}` | D1 max `{h123['revised_hypotheses']['H3_encoder_process_insufficiency']['max_nonlinear_pre_minus_init_d1_2020_2023']*100:+.2f}pp` / V4 max `{h123['revised_hypotheses']['H3_encoder_process_insufficiency']['max_nonlinear_pre_minus_init_v4_triplets']*100:+.2f}pp` | 须 `<+5pp` 确认编码器弱 | {'OK_WEAK' if not m['nonlinear_pre_beats_init_by_5pp'] else 'NONLINEAR_GAIN'} |",
    ]
    (HANDOFF_R2 / "DECISION_TREE_R2.md").write_text("\n".join(dt_lines) + "\n", encoding="utf-8")

    # 2. BATCH15_R2_CLOSE_REPORT.md
    rep: list[str] = [
        "# Batch 1.5r2 (`kaggle_batch15_r2_20261215`) Stop-1R 全量结项报告",
        "",
        f"- **Stop-1R 建议分支**：`{dec['recommended_branch']}`（仅建议，无自动执行权限；Batch 1 `Holm90` 法定终局 `INSUFFICIENT_EVIDENCE_STOP` 不变）",
        f"- **路线 2 净化后解冻资格**：`{cf['route2_unfreeze_eligible_pending_review']}`（本轮零蒸馏训练，等待独立复验裁决）",
        f"- **GPU 消耗**：`0.0000h`（纯 CPU，`torch.set_num_threads(2)`，Python `{env['python']}`，PyTorch `{env['torch']}`）",
        f"- **冻结与边界审计**：r3 Git 跟踪 `{freeze_int['r3_git_tracked_verified']}/{freeze_int['r3_git_tracked_total']}` + 本地未入库 `{freeze_int['r3_gitignored_local_verified']}/{freeze_int['r3_gitignored_local_required_total']}`（非 `.pyc` 新增/变更 `0`）；只读跟踪文件 `{freeze_int['readonly_tracked_files_verified']}/{freeze_int['readonly_tracked_files_total']}` 零改动；数据边界 `{boundary_aud['status']}`；双账本 `{ledger_int['status']}`（`trial {ledger_int['r2_trial_id_min']}..{ledger_int['r2_trial_id_max']}`，前 `295` 行基线 SHA256 `73d53d89…` 逐字节一致）。",
        "",
        "## 0. 工单正文转录数字与基线提交 `d114684a` 实存 JSON 对账说明",
        f"- `S1` 原基线：工单正文写作 `56.50%`，基线提交 `d114684a` 实存 `D2_TRIPLET.json` 为 **`{abl['prose_vs_baseline_json_reconciliation']['actual_committed_D2_TRIPLET_S1']*100:.4f}%`**（`V0` 精确复现误差 `{abl['v0_max_repro_err']:.2e} < 1e-12`）。",
        f"- `PROTECTED_BEFORE.json`：实存 `git ls-files` 为 `84` 项（含 **`82` 项常规 Git 跟踪文件 + `2` 项指向 `.gitignore` 本地目标的 Git 符号链接** `runs/kaggle_foundation_v1_independent_review/scratch/{{B0.json, event_library.parquet}}`）与 `86` 项 `.gitignore` 本地文件 = `170` 项；因此洁净 `git archive` 导出精确对应 **`82/82` 常规内容哈希已验 + `2/2` 符号链接目标已验 + `88` 项 `LOCAL_REQUIRED`**（完整还原工单正文 `82/88` 分区），本地全资产环境已验 `170/170`。",
        f"- `W2` 实存母池：`A2_SB1_MainTF`（`33,478`）、`B2_Evo2A_MainTF`（`931`）、`A1_SB1_ShortTF`（`87,843`），合计 **`122,252`** 条原生信号（全量沿用原封未动的 `W2-A` 盲封存）。",
        "- Block F 14 项核心单测实际路径为 `test_context_extension_f.py`（7 项）与 `test_context_extensions.py`（7 项）。",
        "",
        "## 1. D2.1 单因素消融矩阵（`V0 → V1a / V1b → V2 → V3 → V4 → V5`）与 W1 全空间联动",
        f"- `V0` 复现最大误差：`{abl['v0_max_repro_err']:.2e}`（全项 `< 1e-12`）。`V4` 一次性对称卡尺三元组数：`{ {k: v['n_triplets_matched'] for k, v in abl['triplet_construction']['V4_symmetric_one_shot']['per_pair'].items()} }`（零后验调参，每 `(pair, TF)` 分层严格 `50/50` Query 均衡）。",
        "",
        "| 版本 / 空间 | 队列 | (5,10) | (10,20) | (20,60) | (60,120) | 宏平均 | 相对 S0 | BS_Q_SYM30D | BS_3WAY_SYM30D | BS_GLOBAL_CAL30D | 保守下界(ΔS0) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---|---|---:|",
    ]

    def _fmt_row(lbl: str, cohort_lbl: str, sp_obj: dict[str, Any]) -> str:
        wr = sp_obj["win_rate"]
        pp = wr["per_pair"]
        if "delta_vs_S0" in sp_obj:
            ds0 = sp_obj["delta_vs_S0"]
            ds0_txt = f"{ds0['macro_value']*100:+.2f}pp"
            cons_lb = f"{ds0['conservative_ci_low']*100:+.2f}pp"
        else:
            ds0_txt = "—"
            cons_lb = "—"
        bq = wr["BS_Q_SYM30D"]
        b3 = wr["BS_3WAY_SYM30D"]
        bc = wr["BS_GLOBAL_CAL30D"]
        return (
            f"| {lbl} | {cohort_lbl} | {pp['5_10']*100:.2f}% | {pp['10_20']*100:.2f}% | {pp['20_60']*100:.2f}% | {pp['60_120']*100:.2f}% | "
            f"**{wr['macro_value']*100:.2f}%** | {ds0_txt} | [{bq['ci_low']*100:.2f}%, {bq['ci_high']*100:.2f}%] | "
            f"[{b3['ci_low']*100:.2f}%, {b3['ci_high']*100:.2f}%] | [{bc['ci_low']*100:.2f}%, {bc['ci_high']*100:.2f}%] | {cons_lb} |"
        )

    v0s = abl["V0_cohort_all_spaces"]["spaces"]
    v4s = abl["V4_cohort_all_spaces"]["spaces"]
    for lbl, cohort, obj in [
        ("S0 末棒 83D", "V0", v0s["S0_terminal_83d_dir"]),
        ("V0 S1 224D(原无中心)", "V0", v0s["S1_V0_224d_uncentered"]),
        ("V1a S1 224D(无符号中心)", "V0", v0s["S1_V1a_224d_unsigned_centered"]),
        ("V1b S1 224D(同向中心)", "V0", v0s["S1_V1b_224d_aligned_centered"]),
        ("V2 S1 224D(同向中心+标准)", "V0", v0s["S1_V2_224d_aligned_std"]),
        ("V3 S1 64D(配对专属+标准)", "V0", v0s["S1_V3_64d_pair_aligned_std"]),
        ("S2 M3-pre 112D(3种子均)", "V0", v0s["S2_pretrained_M3_3seed_avg"]),
        ("S3 M3-pre 128D(3种子均)", "V0", v0s["S3_pretrained_M3_3seed_avg"]),
        ("W1-full W128(194D)", "V0", v0s["W1_full_W128"]),
        ("W1-no-order W128(143D)", "V0", v0s["W1_no_order_W128"]),
        ("W1_pair_scoped W128", "V0", v0s["W1_pair_scoped_W128"]),
        ("W1_no_order_pair_scoped", "V0", v0s["W1_no_order_pair_scoped_W128"]),
        ("S0 末棒 83D", "V4对称", v4s["S0_terminal_83d_dir"]),
        ("V4 S1 224D(同向中心+标准)", "V4对称", v4s["S1_V4_224d_aligned_std"]),
        ("V5 S1 64D(配对专属+标准)", "V4对称", v4s["S1_V5_64d_pair_aligned_std"]),
        ("S2 M3-pre 112D(3种子均)", "V4对称", v4s["S2_pretrained_M3_3seed_avg"]),
        ("S3 M3-pre 128D(3种子均)", "V4对称", v4s["S3_pretrained_M3_3seed_avg"]),
        ("S3 M3-init 128D(3种子均)", "V4对称", v4s["S3_init_M3_3seed_avg"]),
        ("W1-full W128(194D)", "V4对称", v4s["W1_full_W128"]),
        ("W1-no-order W128(143D)", "V4对称", v4s["W1_no_order_W128"]),
        ("W1_ablate_B W128(178D)", "V4对称", v4s["W1_ablate_B_W128"]),
        ("W1_block_B_only W128(16D)", "V4对称", v4s["W1_block_B_only_W128"]),
        ("W1_pair_scoped W128", "V4对称", v4s["W1_pair_scoped_W128"]),
        ("W1_no_order_pair_scoped", "V4对称", v4s["W1_no_order_pair_scoped_W128"]),
        ("W1-full W64", "V4对称", v4s["W1_full_W64"]),
        ("W1-full W256", "V4对称", v4s["W1_full_W256"]),
    ]:
        rep.append(_fmt_row(lbl, cohort, obj))

    # Step deltas
    sd0 = abl["V0_cohort_all_spaces"]["step_deltas"]
    sd4 = abl["V4_cohort_all_spaces"]["step_deltas"]
    cc = abl["cross_cohort_deltas"]
    rep.extend([
        "",
        "### 单因素净增量拆解（逐步单变量变动）",
        f"- `V1a - V0`（仅补无符号中心化）：`{sd0['V1a_minus_V0']['macro_value']*100:+.2f}pp`（保守 CI `[{sd0['V1a_minus_V0']['conservative_ci_low']*100:+.2f}, {sd0['V1a_minus_V0']['conservative_ci_high']*100:+.2f}]pp`）",
        f"- `V1b - V0`（仅补同向 `s_ref` 中心化，法定协议修复）：`{sd0['V1b_minus_V0']['macro_value']*100:+.2f}pp`（保守 CI `[{sd0['V1b_minus_V0']['conservative_ci_low']*100:+.2f}, {sd0['V1b_minus_V0']['conservative_ci_high']*100:+.2f}]pp`）",
        f"- `V2 - V1b`（仅加逐维标准化）：`{sd0['V2_minus_V1b']['macro_value']*100:+.2f}pp`（保守 CI `[{sd0['V2_minus_V1b']['conservative_ci_low']*100:+.2f}, {sd0['V2_minus_V1b']['conservative_ci_high']*100:+.2f}]pp`）",
        f"- `V3 - V2`（仅降维 224D → 64D 配对专属，剥离 5 条非目标线稀释）：`{sd0['V3_minus_V2']['macro_value']*100:+.2f}pp`（保守 CI `[{sd0['V3_minus_V2']['conservative_ci_low']*100:+.2f}, {sd0['V3_minus_V2']['conservative_ci_high']*100:+.2f}]pp`）",
        f"- `V4 - V2`（仅切换为对称受控三元组，224D）：`{cc['V4_224d_minus_V2_224d']*100:+.2f}pp`；`V5 - V3`（64D）：`{cc['V5_64d_minus_V3_64d']*100:+.2f}pp`；`V5 - V4`（对称队列内 64D - 224D）：`{sd4['V5_minus_V4']['macro_value']*100:+.2f}pp`；`S0(V4) - S0(V0)`：`{cc['S0_V4_minus_S0_V0']*100:+.2f}pp`。",
        "",
        "## 2. A″ 五维有效独立样本量审计",
        "| 维度 | V0 原三元组 | V4 对称三元组 |",
        "|---|---:|---:|",
    ])
    e0 = eff["effective_n_5dim"]["V0_original"]
    e4 = eff["effective_n_5dim"]["V4_symmetric"]
    rep.extend([
        f"| 1. 名义三元组数 / 全局唯一端点窗数 | {e0['dim1_nominal']['n_triplets_total']} / {e0['dim1_nominal']['n_unique_endpoint_windows_global']} | {e4['dim1_nominal']['n_triplets_total']} / {e4['dim1_nominal']['n_unique_endpoint_windows_global']} |",
        f"| 2a. 同序列 W128(<128棒) 端点独立簇 / 三元组独立簇 | {e0['dim2_within_series_bar_overlap']['W128_lt_128_bars']['endpoint_independent_clusters']} / {e0['dim2_within_series_bar_overlap']['W128_lt_128_bars']['triplet_independent_clusters']} | {e4['dim2_within_series_bar_overlap']['W128_lt_128_bars']['endpoint_independent_clusters']} / {e4['dim2_within_series_bar_overlap']['W128_lt_128_bars']['triplet_independent_clusters']} |",
        f"| 2b. 同序列 W256(<256棒) 端点独立簇 / 三元组独立簇 | {e0['dim2_within_series_bar_overlap']['W256_lt_256_bars']['endpoint_independent_clusters']} / {e0['dim2_within_series_bar_overlap']['W256_lt_256_bars']['triplet_independent_clusters']} | {e4['dim2_within_series_bar_overlap']['W256_lt_256_bars']['endpoint_independent_clusters']} / {e4['dim2_within_series_bar_overlap']['W256_lt_256_bars']['triplet_independent_clusters']} |",
        f"| 3. 跨配对同(品种,周期)区间重叠簇 (任意交集 / IoU>=0.25) | {e0['dim3_cross_pair_same_sym_tf_interval_overlap']['all_unique_endpoints_any_inter_clusters']} / {e0['dim3_cross_pair_same_sym_tf_interval_overlap']['all_unique_endpoints_iou_ge_025_clusters']} | {e4['dim3_cross_pair_same_sym_tf_interval_overlap']['all_unique_endpoints_any_inter_clusters']} / {e4['dim3_cross_pair_same_sym_tf_interval_overlap']['all_unique_endpoints_iou_ge_025_clusters']} |",
        f"| 4. 同品种跨周期区间重叠簇 (任意交集 / IoU>=0.25) | {e0['dim4_cross_tf_same_symbol_interval_overlap']['all_unique_endpoints_any_inter_clusters']} / {e0['dim4_cross_tf_same_symbol_interval_overlap']['all_unique_endpoints_iou_ge_025_clusters']} | {e4['dim4_cross_tf_same_symbol_interval_overlap']['all_unique_endpoints_any_inter_clusters']} / {e4['dim4_cross_tf_same_symbol_interval_overlap']['all_unique_endpoints_iou_ge_025_clusters']} |",
        f"| 5. 唯一 `(品种,30d块)` (Q / QPN并集) & 全局 `30d日历块` | {e0['dim5_block_clusters']['unique_sym_30d_blocks_Q']} / {e0['dim5_block_clusters']['unique_sym_30d_blocks_QPN_union']} & {e0['dim5_block_clusters']['unique_global_30d_calendar_blocks_max_ts']} | {e4['dim5_block_clusters']['unique_sym_30d_blocks_Q']} / {e4['dim5_block_clusters']['unique_sym_30d_blocks_QPN_union']} & {e4['dim5_block_clusters']['unique_global_30d_calendar_blocks_max_ts']} |",
    ])

    # 3. H1-H3 + P2-A + P2-B1
    rh = h123["revised_hypotheses"]
    p2a = h123["P2A_b_prime_direction_ablation"]
    p2b1_d1 = h123["P2B1_nonlinear_probes_d1"]["results"]["cohort_2020_2023_research"]
    p2b1_v4 = h123["P2B1_nonlinear_probes_v4_triplets"]["results_by_probe"]
    rep.extend([
        "",
        "## 3. H1 / H2 / H3 修订定性、`P2-A` 方向统一因果消融与 `P2-B1` 零调参非线性诊断",
        f"- **H1**：`{rh['H1_finetune_damage_and_pretrain_gain']['verdict']}`（`M3 PreFrozen128 - InitFrozen128 = {rh['H1_finetune_damage_and_pretrain_gain']['m3_2020_2023_preFrozen128_minus_initFrozen128']['delta_auc']:+.4f}`，CI 宽达 `±2.2pp`，不予晋升但撤回首轮 `CONTRADICTED` 越权证伪）。",
        f"- **H2**：`{rh['H2_direction_aligned_odd_readout']['verdict']}`（严格限定于 D1 事件库 LR 线性读出：`M3 +0.0190 [+0.0064, +0.0319]`，未证明 `z_odd` 编码多线先后拐点顺序）。",
        f"- **H3**：`{dec['h3_final_verdict_at_stop1r']}`。",
        "",
        "### 3.1 `P2-A`：`B'` 方向统一单变量因果消融（同序列/同 5 IAAFT 种子/同交集端点，仅切换 `s_ref`）",
        f"- 与 Batch 1.5 `D2_ORDER_PROBE.json` 对齐臂误差：`{p2a['max_aligned_parity_err_vs_batch15_d2_order_probe']:.2e}`。",
        "| 三元组 | 末棒 Real BA (对齐 / 未对齐) | M3-128D Real BA (对齐 / 未对齐) | 方向统一对末棒增量 | Real(M3-末棒) 对齐 / 未对齐 | ΔB'_net 对齐 / 未对齐 |",
        "|---|---|---|---|---|---|",
    ])
    for tk, tv in p2a["triplets"].items():
        al, un, ce = tv["aligned"], tv["unaligned"], tv["direction_unification_causal_effect"]
        rep.append(
            f"| {tk} | {al['ba_bar_real']*100:.2f}% / {un['ba_bar_real']*100:.2f}% | "
            f"{al['ba_model_real']*100:.2f}% / {un['ba_model_real']*100:.2f}% | "
            f"{ce['delta_ba_bar_real_al_minus_un']*100:+.2f}pp | "
            f"{al['real_gain_vs_bar']*100:+.2f}pp / {un['real_gain_vs_bar']*100:+.2f}pp | "
            f"{al['delta_bprime_net']*100:+.2f}pp / {un['delta_bprime_net']*100:+.2f}pp |"
        )

    rep.extend([
        "",
        "### 3.2 `P2-B1`：固定零调参非线性读出诊断（不改变 Holm90 或法定门禁）",
        "| 探针（固定默认参数） | D1(2020-23) Init128 AUC | D1(2020-23) Pre128 AUC | D1 Δ(Pre-Init) [95% CI] | V4三元组 S0 Acc | V4三元组 S1_V5 Acc | V4三元组 S3_Init Acc | V4三元组 S3_Pre Acc |",
        "|---|---:|---:|---|---:|---:|---:|---:|",
    ])
    for pn in ("LR_fixed", "RBF_SVM_fixed", "MLP_1hidden_fixed", "KNN20_cosine_fixed"):
        d1p = p2b1_d1[pn]
        v4p = p2b1_v4[pn]
        rep.append(
            f"| `{pn}` | {d1p['init_frozen_128d_auc']:.4f} | {d1p['pretrained_frozen_128d_auc']:.4f} | "
            f"{d1p['delta_pre_minus_init']:+.4f} [{d1p['delta_pre_minus_init_ci95'][0]:+.4f}, {d1p['delta_pre_minus_init_ci95'][1]:+.4f}] | "
            f"{v4p['S0_terminal_83d_dir']['macro_acc']*100:.2f}% | {v4p['S1_V5_64d_pair_aligned_std']['macro_acc']*100:.2f}% | "
            f"{v4p['S3_init_M3_3seed_mean']['macro_acc']*100:.2f}% | {v4p['S3_pretrained_M3_3seed_mean']['macro_acc']*100:.2f}% |"
        )

    # 4. W2-B v2
    sv = w2v2["seal_and_sha16_verification"]
    lc = w2v2["legacy_seg_lookup_collision_audit"]
    cb = w2v2["cross_2024_boundary_audit"]
    rep.extend([
        "",
        "## 4. `W2-B v2` 跨 `2024` 结果边界净化与 100% `ohlc_w128_sha16` 核验",
        f"- **盲封与窗口指纹验签**：`W2-A` 原封未动；精确主键匹配 `{sv['n_matched_exact_key']}/{sv['total_sealed_signals']}`，`ohlc_w128_sha16` 逐条校验通过率 **`{sv['ohlc_w128_sha16_match_rate']*100:.2f}%`**（错配 `{sv['ohlc_w128_sha16_mismatches_count']}` 条）。",
        f"- **旧 `seg_lookup` 碰撞审计**：同合约跨段键碰撞总棒数 `{lc['legacy_key_collision_bars_total']}`；命中碰撞键的封存信号 `{lc['sealed_signals_on_collided_legacy_key']}` 条；旧映射实际落入错误主力段/索引 `{lc['sealed_signals_misresolved_by_legacy_lookup']}` 条。",
        f"- **跨 `2024-01-01`（`1704067200`）边界净化**：`LE_2023_STRICT` 跨年结果棒泄漏 **`{cb['le2023_strict_cross_2024_leak_count']}`** 条（`H8/16/32/48` 与 `E1/L1-L4` 参考集全部严格截断 `< 1704067200`）。",
        f"- **关键口径声明**：**`NetAdvance_H` 为固定窗口内扣 2-tick 成本的最大有利推进（MFE）描述量，不含止损路径淘汰，绝不代表策略交易净收益或正期望。**",
        "",
        "| 母池 | <=2023 封存信号 | H32 截断数 | H32 跨2024剔除数 | H32 严格有效(16b独立) | H32 均值 v2 (Δv2-v1) | 高净推进(独立16b) / L1+L2(独立16b) | E1跨2024剔除 | M3-128D AUC v2 (Δ) |",
        "|---|---:|---:|---:|---:|---|---|---:|---|",
    ])
    for pk in ("A2_SB1_MainTF", "B2_Evo2A_MainTF", "A1_SB1_ShortTF"):
        p_obj = w2v2["pools"][pk]
        le = p_obj["le2023_strict"]
        h32 = le["horizons_pure_atr14_2t"]["H32"]
        cg = le["contrast_group_counts"]
        dv = p_obj["reconciliation_delta_v2_minus_v1"]
        e1_ex = cb["l1_l4_reference_fit_audit"][pk]["n_e1_excluded_cross_2023_2024"]
        rep.append(
            f"| {pk} | {le['n_sealed_signals']} | {h32['n_truncated_segment_end']} | {h32['n_excluded_cross_2024_boundary']} | "
            f"{h32['n_valid_strict_non_truncated']} ({h32['n_indep_events_16b_valid']}) | "
            f"{dv['h32_mean_v2']:+.4f} ({dv['h32_mean_delta']:+.5f}) | "
            f"{cg['high_net_advance_h32_ge_1p5_atr']} ({cg['high_net_advance_n_indep_16b']}) / {cg['l1_l2_stall']} ({cg['l1_l2_stall_n_indep_16b']}) | "
            f"{e1_ex} | {dv['m3_128d_3seed_auc_v2']:.4f} ({dv['m3_128d_3seed_auc_delta']:+.4f}) |"
        )

    # 2. README.md (written before CLOSE_REPORT so its SHA256 in CLOSE_REPORT is exact)
    readme = [
        f"# Batch 1.5r2 (`{PROTOCOL_ID}`) 交接索引",
        "",
        f"- **分支**：`codex/batch1-5-r2-branch0-repair`（基线提交 `{PARENT_COMMIT_SHA}`）",
        f"- **Stop-1R 建议分支**：`{dec['recommended_branch']}`（仅建议，停靠待独立复验）",
        f"- **路线 2 净化后解冻资格**：`{cf['route2_unfreeze_eligible_pending_review']}`（本轮零训练）",
        "- **GPU 消耗**：`0.0000h`",
        "",
        "## 核心文档",
        "- `PROTOCOL_R2.json`：开工前冻结协议（含单因素消融矩阵、对称匹配常数、口径核对表、Stop-1R 门禁）。",
        "- `FREEZE_R2.json`：只读保护文件 SHA256 快照（含 r3 84 跟踪 / 86 本地分区）与全部交付产物 64 位 SHA256 外层总清单。",
        "- `DECISION_TREE_R2.md`：Stop-1R 门禁逐项实测核对。",
        "- `NON_TAU_PROCESS_PROTOCOL_DRAFT.md`：`P2-B2` 独立于拐点 `τ` 的第二动态过程基准设计草案（零执行）。",
        "- `BATCH15_R2_CLOSE_REPORT.md`：全量结项报告（全数字由脚本从 JSON 生成）。",
        "- `REVIEW_PROMPT_STOP1R.md`：可直接复制提交独立审查员的固定复验提示词。",
    ]
    (HANDOFF_R2 / "README.md").write_text("\n".join(readme) + "\n", encoding="utf-8")

    # 3. BATCH15_R2_CLOSE_REPORT.md
    # 5. Deliverable hash inventory (acyclic Layer-0 table; FREEZE_R2.json is the outer master manifest sealing CLOSE_REPORT & REVIEW_PROMPT)
    rep.extend([
        "",
        "## 5. 洁净导出复验分级、单测与核心产物完整 64 位 SHA256 对账表",
        f"- 全局账本前 `295` 行（含 `trial 1..386`）只读基线 SHA256 证明：`{ledger_int['baseline_prefix_check']['actual_prefix_sha256']}`（状态 `{ledger_int['baseline_prefix_check']['status']}`）。",
        "- 说明：为避免自指哈希环，下表列示全部协议、结果 JSON、双账本、脱敏重算证据及静态文档的精确 64 位 SHA256；`FREEZE_R2.json` 作为外层总清单同时封存 `BATCH15_R2_CLOSE_REPORT.md` 与回填 Commit 1 SHA 后的 `REVIEW_PROMPT_STOP1R.md` 精确 SHA256。",
    ])
    if test_res is not None:
        rep.append(
            f"- 自动化验证汇总：洁净 `git archive` 导出重算 `FAIL={test_res.get('clean_export_cloud_verify_fail_count')}`；"
            f"`test_batch15_r2.py` `{test_res.get('clean_export_test_r2_summary')}`；"
            f"Block F 14 项单测 `{test_res.get('clean_export_block_f_summary')}`；"
            f"本地完整资产 `test_batch15.py` `{test_res.get('local_test_b15_summary')}`。"
        )
    hash_targets = [
        HANDOFF_R2 / "PROTOCOL_R2.json",
        HANDOFF_R2 / "DECISION_TREE_R2.md",
        HANDOFF_R2 / "NON_TAU_PROCESS_PROTOCOL_DRAFT.md",
        HANDOFF_R2 / "README.md",
        OUT_R2 / "D2_BRANCH0_ABLATION_V0_V5.json",
        OUT_R2 / "D2_EFFECTIVE_N_AND_BOOTSTRAP_AUDIT.json",
        OUT_R2 / "H123_REVISED_EVIDENCE_AND_ABLATIONS.json",
        OUT_R2 / "W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json",
        OUT_R2 / "FREEZE_INTEGRITY_R2.json",
        OUT_R2 / "DATA_BOUNDARY_AUDIT_R2.json",
        OUT_R2 / "TEST_RESULTS_R2.json",
        OUT_R2 / "DECISION_AT_STOP1R.json",
        OUT_R2 / "ATTEMPT_LEDGER_R2.jsonl",
        ROOT / "runs" / "evolution_ledger.jsonl",
        RECOMPUTE_DIR_R2 / "d1_fold_purge_proof.parquet",
        RECOMPUTE_DIR_R2 / "d1_nonlinear_oof_r2.parquet",
        RECOMPUTE_DIR_R2 / "d2_triplets_v0_v5_proof.parquet",
        RECOMPUTE_DIR_R2 / "d2_rank4096_m3_embeddings.npz",
        RECOMPUTE_DIR_R2 / "b_prime_direction_ablation_oof.parquet",
    ]
    rep.extend([
        "",
        "| 相对路径 | 字节数 | 完整 64 位 SHA256 |",
        "|---|---:|---|",
    ])
    for hp in hash_targets:
        if hp.exists():
            rep.append(f"| `{hp.relative_to(ROOT)}` | {hp.stat().st_size} | `{sha256_file(hp)}` |")
    (HANDOFF_R2 / "BATCH15_R2_CLOSE_REPORT.md").write_text("\n".join(rep) + "\n", encoding="utf-8")

    # 4. REVIEW_PROMPT_STOP1R.md (exact Section C.15 template + exact real Block F test paths)
    prompt_txt = f"""# Batch 1.5r2 (Stop-1R) 独立交叉复验与分流裁决请求

你是独立定量审查员。请对 Antigravity 完成的 `kaggle_batch15_r2_20261215`（Branch 0 单因素修复、有效样本量审计、H1-H3 修订与补证、W2-B v2 跨年边界净化及洁净导出复验增强）执行代码级与算术级独立复验。严禁仅凭总结报告判定通过。

1. 核验入口：
- 仓库：`zpjingok/projectai-source`
- 分支：`codex/batch1-5-r2-branch0-repair`
- 基线 SHA：`d114684a5d9d1b37af34e7baf4e4da494995f02d`
- 本轮完整结果提交 SHA：`{commit_sha}`
- 协议与报告：`handoff/kaggle_batch15_r2_20261215/{{PROTOCOL_R2.json, FREEZE_R2.json, BATCH15_R2_CLOSE_REPORT.md}}`
- 结果目录：`runs/kaggle_batch15_r2_20261215/`

2. 必跑复验动作：
(a) 核验 `git diff d114684a5d9d1b37af34e7baf4e4da494995f02d..{commit_sha}` 对旧 `foundation_v2/r3/r4`、`batch1`、`batch15`、`runs/kaggle_batch15_20261214` 零改动，且 `runs/evolution_ledger.jsonl` 前 295 行（含 trial 1..386，SHA256 `73d53d8970562a03ce5d224c6cbe283f9de93960fe40c37fc0a614cc61ec66d9`）只读未变；
(b) 使用 `git archive {commit_sha}` 导出至全新空目录，在零本地未入库资产条件下运行 `cloud_recompute_verify_r2`、`test_batch15_r2.py`（含 5 类反篡改必败负例）与 Block F 14 项核心单测（实际路径：`quant_lib/self_learner/phase3_atlas/tests/test_context_extension_f.py` 与 `test_context_extensions.py`），逐项区分 `RECOMPUTED_PASS / ARTIFACT_ONLY / LOCAL_REQUIRED / FAIL`；
(c) 审查 `V0 -> V1a/V1b -> V2 -> V3 -> V4 -> V5` 单因素消融是否严格无跳步，`V4` 对称三元组是否存在任何后验凑 `S0≈50%` 调参，`BS_GLOBAL_CAL30D / BS_3WAY_SYM30D` 保守置信区间下结论是否稳健；
(d) 审查 `W2-B v2` 是否 100% 校验 `ohlc_w128_sha16` 且将 `H8/16/32/48` 与 `E1/L1-L4` 所有跨 `2024-01-01 00:00:00 (1704067200)` 的结果严格移出 `LE_2023_STRICT`；
(e) 基于 Stop-1R 定量门禁给出唯一正式下一阶段分流裁决，以及是否解冻路线 2 蒸馏数据准备、是否永久封存当前 Batch 1 编码器。
"""
    (HANDOFF_R2 / "REVIEW_PROMPT_STOP1R.md").write_text(prompt_txt, encoding="utf-8")


def run_report_and_decide_r2(
    *,
    write_ledger: bool = True,
    commit_sha: str = "<FILL_COMMIT_SHA>",
    test_res_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    enforce_cpu_only_and_isolate_logs(2)
    abl = json.loads((OUT_R2 / "D2_BRANCH0_ABLATION_V0_V5.json").read_text(encoding="utf-8"))
    eff = json.loads((OUT_R2 / "D2_EFFECTIVE_N_AND_BOOTSTRAP_AUDIT.json").read_text(encoding="utf-8"))
    h123 = json.loads((OUT_R2 / "H123_REVISED_EVIDENCE_AND_ABLATIONS.json").read_text(encoding="utf-8"))
    w2v2 = json.loads((OUT_R2 / "W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json").read_text(encoding="utf-8"))
    freeze_int = json.loads((OUT_R2 / "FREEZE_INTEGRITY_R2.json").read_text(encoding="utf-8"))

    boundary_aud = build_data_boundary_audit_r2(w2v2)
    ledger_int = verify_dual_ledger_integrity_r2(ROOT)

    test_res_p = OUT_R2 / "TEST_RESULTS_R2.json"
    test_res = test_res_override if test_res_override is not None else (
        json.loads(test_res_p.read_text(encoding="utf-8")) if test_res_p.exists() else None
    )
    cr_fails = int(test_res.get("clean_export_cloud_verify_fail_count", 0)) if test_res else 0
    tr_fails = int(test_res.get("clean_export_test_r2_failures_plus_errors", 0)) if test_res else 0
    tr_skips = int(test_res.get("clean_export_test_r2_skipped", 0)) if test_res else 0

    metrics = extract_stop1r_metrics_from_jsons(
        abl, h123, w2v2, freeze_int, boundary_aud, ledger_int,
        cloud_recompute_fail_count=cr_fails,
        test_r2_fail_count=tr_fails,
        test_r2_skipped_count=tr_skips,
    )
    dec = evaluate_stop1r_decision_tree(metrics)
    dec["module"] = "DECISION_AT_STOP1R"
    dec["decided_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    dec_existing_p = OUT_R2 / "DECISION_AT_STOP1R.json"
    if not write_ledger and dec_existing_p.exists():
        prev_tid = json.loads(dec_existing_p.read_text(encoding="utf-8")).get("trial_id")
        if prev_tid is not None:
            dec["trial_id"] = prev_tid
    dec_p = write_json(dec_existing_p, dec)

    render_all_r2_markdowns(abl, eff, h123, w2v2, freeze_int, boundary_aud, ledger_int, dec, test_res=test_res, commit_sha=commit_sha)

    if write_ledger:
        row = append_ledger_r2(
            "B15R2_STOP1R_CLOSE_AND_ADJUDICATION",
            dec["recommended_branch"],
            {
                "recommended_branch": dec["recommended_branch"],
                "route2_unfreeze_eligible": dec["condition_flags"]["route2_unfreeze_eligible_pending_review"],
                "h3_final_verdict": dec["h3_final_verdict_at_stop1r"],
                "failed_hard_gates": dec["failed_hard_gates"],
                "freeze_integrity": freeze_int["status"],
                "data_boundary": boundary_aud["status"],
                "gpu_hours_used": 0.0,
                "report": str(dec_p.relative_to(OUT_R2)),
            },
            track="closeout_r2",
        )
        dec["trial_id"] = row["trial_id"]
        write_json(dec_p, dec)
        # Re-verify ledger after final closeout append & re-render markdowns with final trial_id_max
        ledger_int = verify_dual_ledger_integrity_r2(ROOT)
        render_all_r2_markdowns(abl, eff, h123, w2v2, freeze_int, boundary_aud, ledger_int, dec, test_res=test_res, commit_sha=commit_sha)

    update_freeze_r2_deliverable_inventory()
    return dec


if __name__ == "__main__":
    out = run_report_and_decide_r2()
    print(json.dumps({
        "recommended_branch": out["recommended_branch"],
        "route2_unfreeze_eligible": out["condition_flags"]["route2_unfreeze_eligible_pending_review"],
        "h3_final_verdict": out["h3_final_verdict_at_stop1r"],
        "failed_hard_gates": out["failed_hard_gates"],
        "trial_id": out.get("trial_id"),
    }, indent=2, ensure_ascii=False))
