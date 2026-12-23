"""Run Budget Audit (§9.2) + Descriptive Non-Predictive Stages A, B, C (blind), D (blind)
and causal clock / mirror-symmetry / prefix-invariance verification for D13-LOCAL-LEG-DISCOVERY-1617-01 V1.0.

Pauses Stage E (outcome-linked matched counterexample differences) & Stage F (240 predictive trials)
when remaining M_DISC_MAX=2,000 budget cannot be proved sufficient per §9.2.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import time
from typing import Any, Dict

import numpy as np

from config import (
    CUTOFF_TS,
    M2_RETRACE_RATIOS,
    M3_WINDOWS,
    MA_PERIODS,
    PARENT_COMMIT,
    PROTECTED_BASELINES,
    TIMEFRAMES,
    VERSION,
    WORK_ORDER,
    append_jsonl,
    sha256_file,
    write_json,
)
from data_and_budget_audit import audit_discovery_budget_sec92, load_strict_2016_2017_inputs
from stage_a_local_legs import run_stage_a_local_legs
from stage_b_macro_trends import (
    compute_m1_structure_run,
    compute_m2_retracement_run,
    compute_m3_path_fit_run,
    extract_w1_exact,
    run_stage_b_macro_trends,
)
from stage_c_causal_pool import compute_t1_t2_anchors_run, run_stage_c_blind_causal_pool
from stage_d_ma_profiling import (
    _classify_r15a_vec,
    _classify_r15b_vec,
    _classify_s_sequence_vec,
    compute_segment_11ma_kinematics_exact,
    run_stage_d_ma_profiling,
)


def _run_live_causal_mirror_prefix_audit(tf_runs: Dict[str, Any], stage_d_audit: Dict[str, Any], card_dir: Path) -> Dict[str, Any]:
    """Verify exact prefix invariance & exact long/short mirror symmetry directly on real 2016-2017 runs across all 4 TFs."""
    prefix_diffs = {
        "m1_state_diffs": 0,
        "m2_dir_diffs": 0,
        "m3_dir_diffs": 0,
        "m3_slope_max_abs_diff": 0.0,
        "t1_t2_anchor_diffs": 0,
        "stage_d_kinematics_diffs": 0,
    }
    mirror_diffs = {
        "m1_dir_diffs": 0,
        "m2_dir_diffs": 0,
        "m3_dir_diffs": 0,
        "m3_slope_max_abs_diff": 0.0,
        "t1_t2_anchor_diffs": 0,
        "stage_d_kinematics_diffs": 0,
        "stage_d_s_seq_diffs": 0,
    }
    runs_checked = 0

    for tf in TIMEFRAMES:
        # Pick longest run in each TF for thorough real-data stress test
        cand = max(tf_runs[tf], key=lambda r: len(r.c_int))
        runs_checked += 1
        n = len(cand.c_int)
        cut = min(n - 50, max(250, n // 2))

        # 1. Prefix invariance: mutate future bars [cut..n-1] sharply and verify [0..cut-1] is bit-identical!
        c_mut = cand.c_int.copy()
        v_mut = cand.sum_tr60_int.copy()
        atr_mut = cand.atr60_raw.copy()
        c_mut[cut:] = c_mut[cut - 1] + np.arange(1, n - cut + 1, dtype=np.int64) * 500
        v_mut[cut:] = v_mut[cut:] * 3
        atr_mut[cut:] = atr_mut[cut:] * 3.0

        w1s_orig = extract_w1_exact(cand.c_int, cand.sum_tr60_int, 60, 1)
        w1m_orig = extract_w1_exact(cand.c_int, cand.sum_tr60_int, 60, 2)
        w1l_orig = extract_w1_exact(cand.c_int, cand.sum_tr60_int, 60, 4)
        w1s_mut = extract_w1_exact(c_mut, v_mut, 60, 1)
        w1m_mut = extract_w1_exact(c_mut, v_mut, 60, 2)
        w1l_mut = extract_w1_exact(c_mut, v_mut, 60, 4)

        m1_o, _, _ = compute_m1_structure_run(cand.c_int, cand.atr60_raw, cand.tick_size, w1l_orig)
        m1_m, _, _ = compute_m1_structure_run(c_mut, atr_mut, cand.tick_size, w1l_mut)
        prefix_diffs["m1_state_diffs"] += int(np.sum(m1_o["state_code"][:cut] != m1_m["state_code"][:cut]))

        for a in M2_RETRACE_RATIOS:
            m2_o, _ = compute_m2_retracement_run(cand.c_int, cand.sum_tr60_int, cand.tick_size, w1m_orig, a)
            m2_m, _ = compute_m2_retracement_run(c_mut, v_mut, cand.tick_size, w1m_mut, a)
            prefix_diffs["m2_dir_diffs"] += int(np.sum(m2_o["macro_dir"][:cut] != m2_m["macro_dir"][:cut]))

        for w in M3_WINDOWS:
            m3_o, _, _ = compute_m3_path_fit_run(cand.c_int, cand.atr60_raw, cand.tick_size, w)
            m3_m, _, _ = compute_m3_path_fit_run(c_mut, atr_mut, cand.tick_size, w)
            prefix_diffs["m3_dir_diffs"] += int(np.sum(m3_o["trend_dir"][:cut] != m3_m["trend_dir"][:cut]))
            fin = np.isfinite(m3_o["active_slope"][:cut])
            if np.any(fin):
                d = float(np.max(np.abs(m3_o["active_slope"][:cut][fin] - m3_m["active_slope"][:cut][fin])))
                prefix_diffs["m3_slope_max_abs_diff"] = max(prefix_diffs["m3_slope_max_abs_diff"], d)

        anc_o = compute_t1_t2_anchors_run(cand.c_int, w1s_orig, w1m_orig)
        anc_m = compute_t1_t2_anchors_run(c_mut, w1s_mut, w1m_mut)
        for s in (1, -1):
            for k in ("t1_any", "t2_any"):
                prefix_diffs["t1_t2_anchor_diffs"] += int(np.sum(anc_o[s][k][:cut] != anc_m[s][k][:cut]))

        # Stage D prefix invariance on segment
        seg_cut = int(cand.seg_bar_indices[cut])
        seg_c_mut = cand.seg_c_int.copy()
        seg_c_mut[seg_cut:] = seg_c_mut[seg_cut - 1] + 99999
        kin_o = compute_segment_11ma_kinematics_exact(cand.seg_c_int, cand.seg_valid_ohlc, cand.seg_gap_break)
        kin_m = compute_segment_11ma_kinematics_exact(seg_c_mut, cand.seg_valid_ohlc, cand.seg_gap_break)
        for p in MA_PERIODS:
            prefix_diffs["stage_d_kinematics_diffs"] += int(np.sum(kin_o["d_map"][p][:seg_cut] != kin_m["d_map"][p][:seg_cut]))
            prefix_diffs["stage_d_kinematics_diffs"] += int(np.sum(kin_o["b_map"][p][:seg_cut] != kin_m["b_map"][p][:seg_cut]))

        # 2. Mirror symmetry: c_int -> -c_int (negated price path, same volatility!)
        c_flip = -cand.c_int
        w1s_f = extract_w1_exact(c_flip, cand.sum_tr60_int, 60, 1)
        w1m_f = extract_w1_exact(c_flip, cand.sum_tr60_int, 60, 2)
        w1l_f = extract_w1_exact(c_flip, cand.sum_tr60_int, 60, 4)

        m1_f, _, _ = compute_m1_structure_run(c_flip, cand.atr60_raw, cand.tick_size, w1l_f)
        mirror_diffs["m1_dir_diffs"] += int(np.sum(m1_o["macro_dir"] != -m1_f["macro_dir"]))

        for a in M2_RETRACE_RATIOS:
            m2_o, _ = compute_m2_retracement_run(cand.c_int, cand.sum_tr60_int, cand.tick_size, w1m_orig, a)
            m2_f, _ = compute_m2_retracement_run(c_flip, cand.sum_tr60_int, cand.tick_size, w1m_f, a)
            mirror_diffs["m2_dir_diffs"] += int(np.sum(m2_o["macro_dir"] != -m2_f["macro_dir"]))

        for w in M3_WINDOWS:
            m3_o, _, _ = compute_m3_path_fit_run(cand.c_int, cand.atr60_raw, cand.tick_size, w)
            m3_f, _, _ = compute_m3_path_fit_run(c_flip, cand.atr60_raw, cand.tick_size, w)
            mirror_diffs["m3_dir_diffs"] += int(np.sum(m3_o["trend_dir"] != -m3_f["trend_dir"]))
            fin = np.isfinite(m3_o["active_slope"])
            if np.any(fin):
                d = float(np.max(np.abs(m3_o["active_slope"][fin] + m3_f["active_slope"][fin])))
                mirror_diffs["m3_slope_max_abs_diff"] = max(mirror_diffs["m3_slope_max_abs_diff"], d)

        anc_f = compute_t1_t2_anchors_run(c_flip, w1s_f, w1m_f)
        for k in ("t1_any", "t2_any"):
            mirror_diffs["t1_t2_anchor_diffs"] += int(np.sum(anc_o[1][k] != anc_f[-1][k]))
            mirror_diffs["t1_t2_anchor_diffs"] += int(np.sum(anc_o[-1][k] != anc_f[1][k]))

        kin_f = compute_segment_11ma_kinematics_exact(-cand.seg_c_int, cand.seg_valid_ohlc, cand.seg_gap_break)
        for p in MA_PERIODS:
            mirror_diffs["stage_d_kinematics_diffs"] += int(np.sum(kin_o["d_map"][p] != -kin_f["d_map"][p]))
            mirror_diffs["stage_d_kinematics_diffs"] += int(np.sum(kin_o["b_map"][p] != -kin_f["b_map"][p]))
            r15a_o = _classify_r15a_vec(kin_o["act1"], kin_o["rol1_map"][p], kin_o["b_ok_map"][p], 1)
            r15a_f = _classify_r15a_vec(kin_f["act1"], kin_f["rol1_map"][p], kin_f["b_ok_map"][p], -1)
            s_o = _classify_s_sequence_vec(kin_o["d_map"][p], kin_o["b_map"][p], r15a_o, kin_o["streak"], p, 1, 20)
            s_f = _classify_s_sequence_vec(kin_f["d_map"][p], kin_f["b_map"][p], r15a_f, kin_f["streak"], p, -1, 20)
            mirror_diffs["stage_d_s_seq_diffs"] += int(np.sum(s_o != s_f))

    all_zero_discrete = (
        prefix_diffs["m1_state_diffs"] == 0
        and prefix_diffs["m2_dir_diffs"] == 0
        and prefix_diffs["m3_dir_diffs"] == 0
        and prefix_diffs["t1_t2_anchor_diffs"] == 0
        and prefix_diffs["stage_d_kinematics_diffs"] == 0
        and mirror_diffs["m1_dir_diffs"] == 0
        and mirror_diffs["m2_dir_diffs"] == 0
        and mirror_diffs["m3_dir_diffs"] == 0
        and mirror_diffs["t1_t2_anchor_diffs"] == 0
        and mirror_diffs["stage_d_kinematics_diffs"] == 0
        and mirror_diffs["stage_d_s_seq_diffs"] == 0
        and stage_d_audit["l03_boundary_violations"] == 0
        and stage_d_audit["act_rol_identity_max_err"] == 0
    )
    assert all_zero_discrete, f"Causal/mirror audit failed! prefix={prefix_diffs}, mirror={mirror_diffs}, d={stage_d_audit}"
    assert prefix_diffs["m3_slope_max_abs_diff"] < 1e-6 and mirror_diffs["m3_slope_max_abs_diff"] < 1e-6

    audit = {
        "schema_version": "D13_LOCAL_LEG_CAUSAL_CLOCK_AUDIT_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "real_runs_stress_tested_across_4tf": runs_checked,
        "prefix_invariance_real_market": prefix_diffs,
        "mirror_symmetry_real_market": mirror_diffs,
        "stage_d_exact_identities": stage_d_audit,
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "all_checks_passed": True,
    }
    write_json(card_dir / "evidence" / "causal_clock_audit.json", audit)
    return audit


def main() -> None:
    t0 = time.perf_counter()
    card_dir = Path(__file__).resolve().parent.parent
    repo_root = card_dir.parent.parent
    ledger_p = card_dir / "private_local" / "ATTEMPT_LEDGER.jsonl"

    append_jsonl(ledger_p, {
        "event": "DESCRIPTIVE_RUN_START",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "parent_commit": PARENT_COMMIT,
        "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    })

    # 0. Mandatory Pre-Execution Budget Audit (§9.2)
    print("[0/5] Running forensic §9.2 discovery budget audit...")
    budget_audit = audit_discovery_budget_sec92(repo_root, card_dir)
    print(f"      Budget status: {budget_audit['gate_decision']['budget_proof_status']} -> Stage E/F PAUSED")

    # 1. Strict 2016-2017 Intake
    print("[1/5] Loading strict 2016-2017 (< 1514764800) inputs & verifying conservation...")
    _, tf_runs, atlas_tables, uni_cons, exposure = load_strict_2016_2017_inputs(repo_root, card_dir)

    # 2. Stage A: Local Leg Inventory & Causal Remaining Space
    print("[2/5] Running Stage A (local leg inventory, 5-level dedup, confirmation loss & remaining move)...")
    leg_inv, leg_dist, indep_opp, conf_loss, rem_move = run_stage_a_local_legs(tf_runs, atlas_tables, card_dir)

    # 3. Stage B: Three Independent Macro Trend Reconstructions + §5 Benchmark & Random Control
    print("[3/5] Running Stage B (M1, M2, M3 reconstructions, §5 benchmark eval & 5-seed random control)...")
    run_macro_cache, macro_recon, macro_frag = run_stage_b_macro_trends(tf_runs, atlas_tables, leg_inv, card_dir)

    # 4. Stage C (Blind Pool B) & Stage D (Blind 11-MA Profiling)
    print("[4/5] Running Stage C (outcome-blind causal pool B) & Stage D (outcome-blind 11-MA temporal profiling)...")
    stage_c_census = run_stage_c_blind_causal_pool(tf_runs, atlas_tables, run_macro_cache, card_dir)
    ma_role, s_seq, temp_relay, act_rol, stage_d_audit = run_stage_d_ma_profiling(tf_runs, card_dir)

    # 5. Live Real-Data Causal Prefix Invariance & Mirror Symmetry Audit
    print("[5/5] Running live real-market causal prefix-invariance & mirror-symmetry verification...")
    clock_audit = _run_live_causal_mirror_prefix_audit(tf_runs, stage_d_audit, card_dir)

    # Verify protected baselines still untouched
    for rel, exp in PROTECTED_BASELINES.items():
        actual = sha256_file(repo_root / rel)
        assert actual == exp, f"Protected baseline modified after run: {rel}"

    elapsed = round(time.perf_counter() - t0, 2)

    # Checkpoint summary JSON (clearly marking Stage E/F PAUSED pending ZPJ budget ruling)
    checkpoint_summary = {
        "schema_version": "D13_LOCAL_LEG_DESCRIPTIVE_CHECKPOINT_V1",
        "work_order": WORK_ORDER,
        "version": VERSION,
        "parent_commit": PARENT_COMMIT,
        "data_domain": "STRICT_2016_2017_ONLY",
        "cutoff_ts_utc_exclusive": CUTOFF_TS,
        "elapsed_sec": elapsed,
        "execution_stage_status": {
            "budget_audit_sec92": "COMPLETE_CANNOT_PROVE_SUFFICIENT_REMAINING_BUDGET",
            "stage_a_local_legs": "COMPLETE",
            "stage_b_macro_reconstruction": "COMPLETE",
            "stage_c_causal_pool_blind": "COMPLETE_OUTCOME_BLIND",
            "stage_d_11ma_profiling_blind": "COMPLETE_OUTCOME_BLIND",
            "stage_e_matched_counterexamples": "PAUSED_PENDING_ZPJ_BUDGET_RULING",
            "stage_f_cpu_discovery_240": "PAUSED_PENDING_ZPJ_BUDGET_RULING",
            "stage_g_predictive_stability": "PAUSED_PENDING_ZPJ_BUDGET_RULING",
        },
        "stage_c_blind_census": stage_c_census,
        "headline_verdicts_descriptive_only": {
            "ENGINEERING_VERDICT_STAGES_A_TO_D": "PASS",
            "LOCAL_LEG_INVENTORY_VERDICT": "COMPLETE_DESCRIPTIVE",
            "MACRO_RECONSTRUCTION_VERDICT": macro_recon["macro_reconstruction_verdict"],
            "CAUSAL_REMAINING_SPACE_VERDICT": "COMPLETE_DESCRIPTIVE",
            "PRICE_INCREMENT_VERDICT": "PAUSED_PENDING_BUDGET_RULING",
            "MA_UNORDERED_INCREMENT_VERDICT": "PAUSED_PENDING_BUDGET_RULING",
            "MA_ORDERED_INCREMENT_VERDICT": "PAUSED_PENDING_BUDGET_RULING",
            "BACKGROUND_INCREMENT_VERDICT": "PAUSED_PENDING_BUDGET_RULING",
            "INTERACTION_INCREMENT_VERDICT": "PAUSED_PENDING_BUDGET_RULING",
            "DISCOVERY_CANDIDATE_COUNT": 0,
        },
        "immutable_locks": {
            "FORMAL_PREDICTIVE_EDGE": "NOT_ESTABLISHED",
            "TRADING_PROFITABILITY": "NOT_TESTED",
            "2018_2019": "LOCKED",
            "2020_2023": "LOCKED",
            "2024_2026": "LOCKED",
            "GPU_HOURS": 0,
            "NEW_OUTER_TICKETS": 0,
            "NEXT_EXECUTION": "NOT_ISSUED",
        },
    }
    write_json(card_dir / "evidence" / "summary_descriptive_checkpoint.json", checkpoint_summary)

    append_jsonl(ledger_p, {
        "event": "DESCRIPTIVE_RUN_COMPLETE_PAUSED_BEFORE_STAGE_EF",
        "elapsed_sec": elapsed,
        "new_predictive_trials_consumed": 0,
        "macro_verdict": macro_recon["macro_reconstruction_verdict"],
        "clock_audit_passed": clock_audit["all_checks_passed"],
        "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    print(f"DONE (Stages A-D complete, Stage E/F paused per §9.2) in {elapsed}s.")


if __name__ == "__main__":
    main()
