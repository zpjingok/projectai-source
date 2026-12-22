"""Orchestrator CLI for D13-L2-STEP3A-ENTRY30-01 V1.0.

Modes:
  --stage-a-only        : Run ONLY zero-real-Y Stage A (A01-A06) & inspect pre-unblind closeout (REAL_Y == 0!).
  --run-stage-b         : Verify Stage A PASS, then execute ONE-SHOT Stage B real historical unblinding,
                          build all 35 evidence JSONs, run tamper suite, render REPORT.md, and seal bundle.
  --finalize-after-audit: Zero-reexecution update of subagent audit metadata, REPORT.md, MANIFEST, ZIP, DELIVERY.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import resource
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

# Enforce single-threaded BLAS before any numpy/scipy import!
for _env_k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_env_k] = "1"

_CARD_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _CARD_ROOT.parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.bundle import write_delivery_json, write_manifest_and_review_zip
from src.canonical import canonical_loads, sha256_file, write_canonical_json
from src.constants import (
    BOOTSTRAP_B,
    BUDGET_CAPS,
    CANDIDATE_FAMILY_SIZE_M,
    EVIDENCE_PUBLIC_FILES,
    FROZEN_UPSTREAM_STATUS,
    LEDGER_FROZEN_LINES,
    MANDATORY_CHECK_IDS,
    MANDATORY_TAIL_LOCK,
    MODEL_ARM_NAMES,
    OUTER_VAL_YEARS,
    RESERVED_LEDGER_TRIAL_IDS,
    SCIENTIFIC_TRIAL_UID,
    STATIC_CONTRACT_FILES,
    UPSTREAM_OUTER_H12_CLEAN,
    UPSTREAM_OUTER_UNIQUE_WAVES,
    UPSTREAM_V3_FORMAL_CELLS,
    UPSTREAM_V3_FORMAL_REPLICATES,
    VERSION,
    WORK_ORDER_ID,
    build_scope_dict,
    compute_protocol_hash,
)
from src.gates import build_nb_l3_cal30_03_01_mirror_registry
from src.guard import Step3ASandboxGuard
from src.protected_snapshot import capture_protected_snapshot, compare_protected_snapshots
from src.render import render_report_markdown
from src.stage_a import run_stage_a_gates
from src.stage_b import resume_stage_b_scorer_from_sealed_checkpoints, run_stage_b_unblinding


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _append_attempt(card_root: Path, phase: str, status: str, detail: Dict[str, Any]) -> None:
    p = card_root / "private_local/ATTEMPT_LEDGER.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = {"ts_utc": _utc_now(), "work_order": WORK_ORDER_ID, "phase": phase, "status": status, "detail": detail}
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")


def _build_stage_a_guard(repo_root: Path, card_root: Path) -> Step3ASandboxGuard:
    import shutil
    git_exe = shutil.which("git")
    allow_exe = frozenset({str(Path(git_exe).resolve())}) if git_exe else frozenset()
    return Step3ASandboxGuard(
        sandbox_root=card_root,
        repo_root=repo_root,
        allowed_read_files=[
            repo_root / "NOW.md",
            repo_root / "AGENTS.md",
            repo_root / "runs/evolution_ledger.jsonl",
            repo_root / "handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md",
            repo_root / "scripts/check_d121_public_whitelist.py",
        ],
        allowed_read_dirs=[
            repo_root / "e08_backtest/core_v1",
            repo_root / "work/evo_d13_g0_base30_v1",
            repo_root / "work/evo_d13_l2_pool30_v1",
            repo_root / "work/evo_d13_l2_cal30_v1",
            repo_root / "work/evo_d13_l2_cal30_v2",
            repo_root / "work/evo_d13_l2_cal30_closeout_v1",
            repo_root / "work/evo_d13_l2_cal30_scope_v3",
        ],
        allowed_write_dirs=[card_root],
        allow_subprocess_exe=allow_exe,
    )


def _write_summary_and_closeout_docs(
    *,
    repo_root: Path,
    card_root: Path,
    wall_minutes: float,
    subagent_count: int,
    subagent_rounds: int,
    local_audit_verdict: str,
    local_audit_first_opened_utc: str | None = None,
    run_tamper: bool = True,
) -> Dict[str, Any]:
    import verify as verifier

    proto = compute_protocol_hash()
    scope = build_scope_dict(proto)
    write_canonical_json(card_root / "SCOPE.json", scope)

    # Refresh protected after snapshot
    before = canonical_loads((card_root / "private_local/PROTECTED_BEFORE.json").read_bytes())
    after = capture_protected_snapshot(repo_root)
    write_canonical_json(card_root / "private_local/PROTECTED_AFTER.json", after)
    prot_rec = compare_protected_snapshots(before, after)
    write_canonical_json(card_root / "evidence/protected_snapshot.json", prot_rec)

    # Load all existing evidence JSONs needed for summary & NB-L3 registry
    ev: Dict[str, Dict[str, Any]] = {}
    for rel in EVIDENCE_PUBLIC_FILES:
        p = card_root / rel
        if p.is_file():
            ev[p.stem] = canonical_loads(p.read_bytes())

    wf = ev["gate_waterfall"]
    lc = ev["label_conservation"]
    psc = ev["prediction_seal_chain"]
    rcpt = ev["scientific_trial_receipt"]
    ce = ev["counterexamples"]
    sa = ev["stage_a_closeout"]
    up = ev["upstream_binding"]
    h12 = ev["h12_maturity_audit"]
    par = ev["engine_parity"]
    ch = ev["child_ordering_summary"]

    ru = resource.getrusage(resource.RUSAGE_SELF)
    peak_rss_gib = float(ru.ru_maxrss) / (1024.0 ** 3)  # macOS ru_maxrss is in bytes
    res_doc = {
        "schema_version": "D13_L2_STEP3A_RESOURCE_USAGE_V1",
        "work_order": WORK_ORDER_ID,
        "compute_class": BUDGET_CAPS["compute_class"],
        "wall_minutes": round(float(wall_minutes), 4),
        "wall_hours_max": BUDGET_CAPS["wall_hours_max"],
        "peak_rss_gib": round(peak_rss_gib, 4),
        "gpu_devices": 0,
        "blas_threads_locked_1": all(os.environ.get(k) == "1" for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS")),
        "within_budget": (float(wall_minutes) / 60.0 <= float(BUDGET_CAPS["wall_hours_max"])),
        "local_subagent_audit": {
            "max_subagent_count": int(BUDGET_CAPS["max_subagent_count"]),
            "max_subagent_rounds": int(BUDGET_CAPS["max_subagent_rounds"]),
            "subagent_count": int(subagent_count),
            "subagent_rounds": int(subagent_rounds),
            "within_quota": (int(subagent_count) <= 1 and int(subagent_rounds) <= 1),
            "verdict": str(local_audit_verdict),
            "first_opened_utc": local_audit_first_opened_utc,
        },
    }
    write_canonical_json(card_root / "evidence/resource_usage.json", res_doc)
    ev["resource_usage"] = res_doc

    term = wf["terminal_evaluation"]
    oc = lc["outer_4y"]["counts"]

    # Build summary.json with ALL top-level numeric scalars strictly registered in NB-L3-CAL30-03-01!
    summary = {
        "schema_version": "D13_L2_STEP3A_SUMMARY_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "protocol_hash": proto,
        "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
        "engineering_verdict": "ENGINEERING_PASS_PENDING_L3",
        "scientific_verdict": term["scientific_verdict"],
        "standard_conclusion_statement": term["standard_conclusion_statement"],
        "per_slot_status": term["per_slot_status"],
        "promoted_slots": term["promoted_slots"],
        "upstream_status": dict(FROZEN_UPSTREAM_STATUS),
        "mandatory_tail_lock": dict(MANDATORY_TAIL_LOCK),
        # Registered strict-int mirrored scalars (NB-L3-CAL30-03-01)
        "outer_clean_events": UPSTREAM_OUTER_H12_CLEAN,
        "outer_unique_waves": UPSTREAM_OUTER_UNIQUE_WAVES,
        "outer_fold_count": len(OUTER_VAL_YEARS),
        "model_arm_count": len(MODEL_ARM_NAMES),
        "candidate_slot_count": CANDIDATE_FAMILY_SIZE_M,
        "scientific_tickets_consumed": int(rcpt["scientific_tickets_consumed"]),
        "formal_real_run_count": int(rcpt["formal_real_run_count"]),
        "bootstrap_B": BOOTSTRAP_B,
        "frozen_main_ledger_lines": LEDGER_FROZEN_LINES,
        "reserved_ledger_trial_id_prereg": RESERVED_LEDGER_TRIAL_IDS[0],
        "reserved_ledger_trial_id_final": RESERVED_LEDGER_TRIAL_IDS[1],
        "upstream_v3_total_formal_replicates": UPSTREAM_V3_FORMAL_REPLICATES,
        "upstream_v3_formal_cells": UPSTREAM_V3_FORMAL_CELLS,
        "outer_clean_advance_count": int(oc["CLEAN_ADVANCE"]),
        "outer_early_breakdown_count": int(oc["EARLY_BREAKDOWN"]),
        "outer_ambiguous_count": int(oc["AMBIGUOUS_SAME_BAR"]),
        "outer_unresolved_count": int(oc["UNRESOLVED_DRIFT"]),
        "outer_censored_count": int(oc["CENSORED"]),
        "prediction_seals_count": len(psc["seals"]),
        "counterexamples_passed": int(ce["passed_count"]),
        "counterexamples_total": int(ce["total_count"]),
    }
    write_canonical_json(card_root / "evidence/summary.json", summary)
    ev["summary"] = summary

    # Build NB-L3-CAL30-03-01 mirror closeout
    src_sha_map: Dict[str, str] = {}
    for rel in set(STATIC_CONTRACT_FILES) | set(EVIDENCE_PUBLIC_FILES):
        p = card_root / rel
        if p.is_file():
            src_sha_map[rel] = sha256_file(p)
    nb_doc = build_nb_l3_cal30_03_01_mirror_registry(summary=summary, ev=ev, source_sha_map=src_sha_map)
    write_canonical_json(card_root / "evidence/nb_l3_cal30_03_01_closeout.json", nb_doc)
    ev["nb_l3_cal30_03_01_closeout"] = nb_doc

    # Placeholder tamper & checks before running tamper suite
    if run_tamper or "tamper_test_summary" not in ev:
        tt_placeholder = {
            "schema_version": "D13_L2_STEP3A_TAMPER_TEST_SUMMARY_V1",
            "work_order": WORK_ORDER_ID,
            "status": "PENDING",
            "passed_vectors": 0,
            "total_vectors": 20,
            "vectors": [],
        }
        write_canonical_json(card_root / "evidence/tamper_test_summary.json", tt_placeholder)
        ev["tamper_test_summary"] = tt_placeholder

    def _write_checks_audit_report_pack(tt_doc: Dict[str, Any], offline_ok: bool) -> None:
        checks_list = [
            {"id": MANDATORY_CHECK_IDS[0], "passed": bool(sa["all_six_gates_passed"])},
            {"id": MANDATORY_CHECK_IDS[1], "passed": bool(up["all_verified"])},
            {"id": MANDATORY_CHECK_IDS[2], "passed": bool(h12["passed"])},
            {"id": MANDATORY_CHECK_IDS[3], "passed": bool(par["passed"])},
            {"id": MANDATORY_CHECK_IDS[4], "passed": bool(ce["passed"])},
            {"id": MANDATORY_CHECK_IDS[5], "passed": bool(psc["chain_valid"] and psc["all_seals_precede_label_release"])},
            {"id": MANDATORY_CHECK_IDS[6], "passed": bool(lc["all_folds_zero_censored"] and ch["reagg_ohlc_mismatches"] == 0)},
            {"id": MANDATORY_CHECK_IDS[7], "passed": bool(rcpt["scientific_tickets_consumed"] == 1 and up["frozen_main_ledger_lines"] == LEDGER_FROZEN_LINES)},
            {"id": MANDATORY_CHECK_IDS[8], "passed": bool(nb_doc["all_verified"])},
            {"id": MANDATORY_CHECK_IDS[9], "passed": bool(prot_rec["all_protected_unchanged"])},
            {"id": MANDATORY_CHECK_IDS[10], "passed": bool(offline_ok)},
            {"id": MANDATORY_CHECK_IDS[11], "passed": bool(tt_doc["status"] == "PASS" and tt_doc["passed_vectors"] == tt_doc["total_vectors"])},
        ]
        chks_doc = {
            "schema_version": "D13_L2_STEP3A_CHECKS_V1",
            "work_order": WORK_ORDER_ID,
            "all_passed": all(c["passed"] for c in checks_list),
            "checks": checks_list,
        }
        write_canonical_json(card_root / "evidence/checks.json", chks_doc)
        ev["checks"] = chks_doc

        aud_doc = {
            "schema_version": "D13_L2_STEP3A_AUDIT_V1",
            "work_order": WORK_ORDER_ID,
            "protocol_hash": proto,
            "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
            "real_y_exposed": bool(rcpt["real_y_exposed"]),
            "scientific_tickets_consumed": int(rcpt["scientific_tickets_consumed"]),
            "formal_real_run_count": int(rcpt["formal_real_run_count"]),
            "frozen_main_ledger_lines": LEDGER_FROZEN_LINES,
            "stage_a_seal_sha256": psc["genesis_stage_a_seal_sha256"],
            "final_prediction_seal_sha256": psc["head_seal_sha256"],
            "engineering_verdict": summary["engineering_verdict"],
            "scientific_verdict": summary["scientific_verdict"],
            "private_replay_required_components": [
                "raw_bar_level_first_passage_recomputation_from_BASE30_and_subbars",
                "fold_level_logreg_and_platt_refit_from_POOL30_67col_matrix",
                "B20000_CR1_bootstrap_draw_recomputation_from_per_event_delong_influence",
            ],
            "public_bottom_up_verified_components": [
                "V01_manifest_and_zip_integrity",
                "V02_static_contracts_and_scope_bytes",
                "V03_stage_a_closeout_parity",
                "V04_upstream_20_parquets_and_e08_core_hashes",
                "V05_six_prefix_h12_engine_parity_counterexamples",
                "V06_prediction_seal_chain_and_timestamps",
                "V07_five_state_label_and_child_ordering_conservation",
                "V08_V13_full_bottom_up_G0_G7_IUT_Holm_reversals_and_base_rate",
                "V14_non_voting_diagnostics_ticket_and_tail_locks",
                "V15_NB_L3_CAL30_03_01_strict_int_mirrors",
                "V16_report_md_exact_render_and_delivery_hashes",
            ],
        }
        write_canonical_json(card_root / "evidence/audit.json", aud_doc)
        ev["audit"] = aud_doc

        # Write commands.txt
        cmds = "\n".join([
            f"# {WORK_ORDER_ID} ({VERSION}) deterministic commands",
            f".venv/bin/python3 -B {card_root.relative_to(repo_root).as_posix()}/src/run_d13_l2_step3a_entry30_v1.py --stage-a-only",
            f".venv/bin/python3 -B {card_root.relative_to(repo_root).as_posix()}/src/run_d13_l2_step3a_entry30_v1.py --run-stage-b",
            f"/usr/bin/python3 -I -B -m unittest discover -s {card_root.relative_to(repo_root).as_posix()}/tests -v",
            f"/usr/bin/python3 -I -B {card_root.relative_to(repo_root).as_posix()}/verify.py --public",
            f"/usr/bin/python3 -I -B {card_root.relative_to(repo_root).as_posix()}/verify.py --tamper-test",
            "/usr/bin/python3 -B scripts/check_d121_public_whitelist.py",
            "/usr/bin/python3 -B research_audit/audit.py check",
        ]) + "\n"
        (card_root / "commands.txt").write_text(cmds, encoding="utf-8")

        # Render deterministic REPORT.md
        rep = render_report_markdown(scope=scope, ev=ev)
        (card_root / "REPORT.md").write_text(rep, encoding="utf-8")
        write_manifest_and_review_zip(card_root)

    # First pack & run tamper suite if requested
    _write_checks_audit_report_pack(ev["tamper_test_summary"], offline_ok=False)
    if run_tamper:
        tt_doc = verifier.run_tamper_suite(card_root)
        write_canonical_json(card_root / "evidence/tamper_test_summary.json", tt_doc)
        ev["tamper_test_summary"] = tt_doc
        _write_checks_audit_report_pack(tt_doc, offline_ok=True)
    else:
        _write_checks_audit_report_pack(ev["tamper_test_summary"], offline_ok=True)

    write_delivery_json(
        card_root,
        summary=summary,
        scope=scope,
        subagent_count=subagent_count,
        subagent_rounds=subagent_rounds,
        local_audit_verdict=local_audit_verdict,
        local_audit_first_opened_utc=local_audit_first_opened_utc,
    )
    # Final strict verification including freshly written DELIVERY.json!
    v_final = verifier.verify_public_tree(card_root, allow_pending_tamper=False)
    return {"verify": v_final, "summary": summary, "tamper": ev["tamper_test_summary"]}


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=f"{WORK_ORDER_ID} orchestrator")
    ap.add_argument("--stage-a-only", action="store_true")
    ap.add_argument("--run-stage-b", action="store_true")
    ap.add_argument("--resume-scorer-from-sealed", action="store_true")
    ap.add_argument("--finalize-after-audit", action="store_true")
    ap.add_argument("--subagent-count", type=int, default=1)
    ap.add_argument("--subagent-rounds", type=int, default=1)
    ap.add_argument("--local-audit-verdict", default="PASS")
    ap.add_argument("--first-opened-utc", default=None)
    args = ap.parse_args(argv)

    t0 = time.monotonic()

    if args.finalize_after_audit:
        res_prev = canonical_loads((_CARD_ROOT / "evidence/resource_usage.json").read_bytes())
        out = _write_summary_and_closeout_docs(
            repo_root=_REPO_ROOT,
            card_root=_CARD_ROOT,
            wall_minutes=float(res_prev["wall_minutes"]),
            subagent_count=args.subagent_count,
            subagent_rounds=args.subagent_rounds,
            local_audit_verdict=args.local_audit_verdict,
            local_audit_first_opened_utc=args.first_opened_utc,
            run_tamper=False,
        )
        _append_attempt(_CARD_ROOT, "FINALIZE_AFTER_AUDIT", "PASS", {"verdict": out["summary"]["scientific_verdict"]})
        print(json.dumps(out["verify"], sort_keys=True))
        return 0

    if args.resume_scorer_from_sealed:
        # Rebuild blind POOL30 dataset_bundle in memory ONLY (do NOT overwrite immutable contract/STAGE_A_CLOSEOUT.json!)
        import numpy as np
        import pyarrow.parquet as pq
        from src.constants import ALL_MATRIX_FEATURE_COLUMNS_67, ALL_VAL_YEARS, BAR_SECONDS_30M, D10_SYMBOLS, MATURITY_BARS, YEAR_START_SHANGHAI

        p30_tbl = _REPO_ROOT / "work/evo_d13_l2_pool30_v1/private_local/tables"
        l4_tbl = pq.read_table(p30_tbl / "l4_common_age4.parquet")
        bf_tbl = pq.read_table(p30_tbl / "blind_feature_matrix.parquet", columns=["sample_id"] + list(ALL_MATRIX_FEATURE_COLUMNS_67))
        fp_tbl = pq.read_table(p30_tbl / "fold_purge_index.parquet", columns=["sample_id", "purge_boundary_status_h12"])
        cl_tbl = pq.read_table(p30_tbl / "cluster_index.parquet", columns=["sample_id", "wave_cal_5d", "wave_cal_10d", "wave_cal_30d"])
        sid_to_pos = {s: i for i, s in enumerate(bf_tbl.column("sample_id").to_pylist())}
        l4_sids = l4_tbl.column("sample_id").to_pylist()
        l4_pos = np.array([sid_to_pos[s] for s in l4_sids], dtype=np.int64)
        X_l4_67 = np.ascontiguousarray(
            np.column_stack([bf_tbl.column(c).to_numpy(zero_copy_only=False).astype(np.float64) for c in ALL_MATRIX_FEATURE_COLUMNS_67])[l4_pos],
            dtype=np.float64,
        )
        l4_waves = np.array(l4_tbl.column("causal_wave_key").to_pylist(), dtype=object)
        l4_syms = np.array(l4_tbl.column("symbol").to_pylist(), dtype=object)
        l4_years = l4_tbl.column("year").to_numpy(zero_copy_only=False).astype(np.int64)
        l4_cts = l4_tbl.column("close_ts").to_numpy(zero_copy_only=False).astype(np.int64)
        l4_h12_ok = l4_tbl.column("h12_same_contract_ok").to_numpy(zero_copy_only=False).astype(bool)
        l4_dir_sign = l4_tbl.column("direction_sign").to_numpy(zero_copy_only=False).astype(np.int64)
        l4_sym_bar_idx = l4_tbl.column("symbol_decision_bar_idx").to_numpy(zero_copy_only=False).astype(np.int64)
        fp_purge = np.array(fp_tbl.column("purge_boundary_status_h12").to_pylist(), dtype=object)[l4_pos]
        l4_w_cal5 = cl_tbl.column("wave_cal_5d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_pos]
        l4_w_cal10 = cl_tbl.column("wave_cal_10d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_pos]
        l4_w_cal30 = cl_tbl.column("wave_cal_30d").to_numpy(zero_copy_only=False).astype(np.int64)[l4_pos]
        sym_to_int = {s: idx for idx, s in enumerate(D10_SYMBOLS)}
        l4_sym_id = np.array([sym_to_int[s] for s in l4_syms], dtype=np.int64)

        def _ww(mask: Any) -> Any:
            ws = l4_waves[mask]
            _, inv, cnts = np.unique(ws, return_inverse=True, return_counts=True)
            return (1.0 / cnts[inv].astype(np.float64)).astype(np.float64)

        waves_by_year = {yr: set(l4_waves[l4_years == yr].tolist()) for yr in range(2016, 2024)}
        folds_data: Dict[int, Dict[str, Any]] = {}
        for val_yr in ALL_VAL_YEARS:
            wb = set().union(*(waves_by_year[y] for y in range(2016, val_yr)))
            wa = set().union(*(waves_by_year[y] for y in range(val_yr, 2024)))
            cw = wb & wa
            nc = np.array([w not in cw for w in l4_waves], dtype=bool)
            if val_yr >= 2020:
                vm = (l4_years == val_yr) & l4_h12_ok & (fp_purge == "CLEAN_IN_FOLD")
            else:
                vm = (l4_years == val_yr) & l4_h12_ok & nc & ((l4_cts + MATURITY_BARS * BAR_SECONDS_30M) < YEAR_START_SHANGHAI[val_yr + 1])
            tm = (l4_years < val_yr) & l4_h12_ok & nc & ((l4_cts + MATURITY_BARS * BAR_SECONDS_30M) < YEAR_START_SHANGHAI[val_yr])
            folds_data[val_yr] = {"train_idx": np.flatnonzero(tm), "val_idx": np.flatnonzero(vm), "w_train": _ww(tm), "w_val": _ww(vm)}

        outer_idx = np.concatenate([folds_data[y]["val_idx"] for y in OUTER_VAL_YEARS])
        outer_w = np.concatenate([folds_data[y]["w_val"] for y in OUTER_VAL_YEARS])
        outer_sym_id = l4_sym_id[outer_idx]
        outer_fold_year = l4_years[outer_idx]

        def _enc(keys: Any) -> Any:
            u: Dict[Any, int] = {}
            arr = np.empty(len(keys), dtype=np.int32)
            for i, k in enumerate(keys):
                c = u.get(k)
                if c is None:
                    c = len(u)
                    u[k] = c
                arr[i] = c
            return arr, len(u)

        cl_map = {
            "causal_wave": _enc(l4_waves[outer_idx].tolist()),
            "symbol_calendar_5d": _enc(list(zip(outer_sym_id.tolist(), l4_w_cal5[outer_idx].tolist()))),
            "sync_calendar_5d": _enc(l4_w_cal5[outer_idx].tolist()),
            "symbol_calendar_10d": _enc(list(zip(outer_sym_id.tolist(), l4_w_cal10[outer_idx].tolist()))),
            "sync_calendar_10d": _enc(l4_w_cal10[outer_idx].tolist()),
            "symbol_calendar_30d": _enc(list(zip(outer_sym_id.tolist(), l4_w_cal30[outer_idx].tolist()))),
            "sync_calendar_30d": _enc(l4_w_cal30[outer_idx].tolist()),
        }
        fc_ev = canonical_loads((_CARD_ROOT / "evidence/fold_capacity.json").read_bytes())
        h12_ev = canonical_loads((_CARD_ROOT / "evidence/h12_maturity_audit.json").read_bytes())
        ds_mem = {
            "l4_sids": l4_sids, "X_l4_67": X_l4_67, "l4_waves": l4_waves, "l4_syms": l4_syms,
            "l4_dir_sign": l4_dir_sign, "l4_sym_bar_idx": l4_sym_bar_idx, "l4_years": l4_years,
            "folds_data": folds_data, "fold_anchors": fc_ev["by_val_year"],
            "outer_idx": outer_idx, "outer_w": outer_w, "outer_sym_id": outer_sym_id, "outer_fold_year": outer_fold_year,
            "cluster_ids_wave_anchor": cl_map,
            "inner_diff_records": h12_ev["inner_diff_records"],
            "inner_diff_unique_sids": h12_ev["inner_diff_sample_ids"],
        }
        sb_out = resume_stage_b_scorer_from_sealed_checkpoints(
            repo_root=_REPO_ROOT,
            card_root=_CARD_ROOT,
            dataset_bundle=ds_mem,
            protocol_hash=compute_protocol_hash(),
        )
        wall_min = (time.monotonic() - t0) / 60.0 + (27.0 / 60.0)
        _append_attempt(_CARD_ROOT, "STAGE_B_SCORER_CHECKPOINT_RESUME", sb_out["terminal"]["scientific_verdict"], {
            "wall_minutes_total": round(wall_min, 4),
            "tickets_consumed": 1,
            "resumed_from_verified_immutable_seals": True,
        })
        out = _write_summary_and_closeout_docs(
            repo_root=_REPO_ROOT,
            card_root=_CARD_ROOT,
            wall_minutes=wall_min,
            subagent_count=0,
            subagent_rounds=0,
            local_audit_verdict="PENDING_1X1_AUDIT",
            local_audit_first_opened_utc=None,
            run_tamper=True,
        )
        print(json.dumps({
            "verify": out["verify"],
            "tamper": {"status": out["tamper"]["status"], "passed": out["tamper"]["passed_vectors"], "total": out["tamper"]["total_vectors"]},
            "wall_minutes": round(wall_min, 4),
        }, sort_keys=True))
        return 0

    # Capture PROTECTED_BEFORE snapshot
    before_snap = capture_protected_snapshot(_REPO_ROOT)
    write_canonical_json(_CARD_ROOT / "private_local/PROTECTED_BEFORE.json", before_snap)

    # Import counterexample runner lazily
    from tests.test_d13_l2_step3a_entry30_v1 import run_all_counterexamples_structured

    sa_guard = _build_stage_a_guard(_REPO_ROOT, _CARD_ROOT)
    with sa_guard.activate("stage_a"):
        sa_out = run_stage_a_gates(
            repo_root=_REPO_ROOT,
            card_root=_CARD_ROOT,
            guard=sa_guard,
            verify_canonical_parquets=True,
            run_counterexamples_fn=run_all_counterexamples_structured,
        )

    sa_c = sa_out["stage_a_closeout"]
    _append_attempt(_CARD_ROOT, "STAGE_A", sa_c["stage_a_verdict"], {
        "all_six_gates_passed": sa_c["all_six_gates_passed"],
        "real_y_count": sa_c["real_y_count_in_stage_a"],
        "wall_sec": round(time.monotonic() - t0, 2),
    })

    if args.stage_a_only:
        print(json.dumps({
            "stage_a_verdict": sa_c["stage_a_verdict"],
            "all_six_gates_passed": sa_c["all_six_gates_passed"],
            "gates": sa_c["gates"],
            "h12_inner_diff_count": sa_out["h12_maturity_audit"]["inner_wallclock_vs_bar12_diff_count"],
            "engine_parity_max_diff": sa_out["engine_parity"]["max_abs_diff_overall"],
            "counterexamples": f"{sa_out['counterexamples']['passed_count']}/{sa_out['counterexamples']['total_count']}",
            "wall_sec": round(time.monotonic() - t0, 2),
        }, sort_keys=True))
        return 0 if sa_c["all_six_gates_passed"] else 2

    if not args.run_stage_b:
        ap.error("Specify --stage-a-only, --run-stage-b, or --finalize-after-audit")

    if not sa_c["all_six_gates_passed"]:
        print(json.dumps({"error": "STAGE_A_FAILED", "verdict": sa_c["stage_a_verdict"]}, sort_keys=True))
        return 2

    # Execute ONE-SHOT Stage B real unblinding!
    sb_out = run_stage_b_unblinding(
        repo_root=_REPO_ROOT,
        card_root=_CARD_ROOT,
        stage_a_out=sa_out,
        protocol_hash=compute_protocol_hash(),
    )
    wall_min = (time.monotonic() - t0) / 60.0
    _append_attempt(_CARD_ROOT, "STAGE_B_ONE_SHOT_REAL_UNBLIND", sb_out["terminal"]["scientific_verdict"], {
        "wall_minutes": round(wall_min, 4),
        "tickets_consumed": 1,
    })

    out = _write_summary_and_closeout_docs(
        repo_root=_REPO_ROOT,
        card_root=_CARD_ROOT,
        wall_minutes=wall_min,
        subagent_count=0,
        subagent_rounds=0,
        local_audit_verdict="PENDING_1X1_AUDIT",
        local_audit_first_opened_utc=None,
        run_tamper=True,
    )
    print(json.dumps({
        "verify": out["verify"],
        "tamper": {"status": out["tamper"]["status"], "passed": out["tamper"]["passed_vectors"], "total": out["tamper"]["total_vectors"]},
        "wall_minutes": round(wall_min, 4),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
