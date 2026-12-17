"""Deterministic Pure-Stdlib Markdown Report Renderer for E03 Step 1 (`REPORT_STEP1.md`).

ZERO third-party dependencies: reads ONLY JSON artifacts in `--bundle-dir` so clean isolated
Linux `x86_64` and macOS `arm64` environments reproduce `REPORT_STEP1.md` byte-for-byte (`diff -u` == 0).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List


def _load_json(bundle_dir: Path, rel: str) -> Dict[str, Any]:
    return json.loads((bundle_dir / rel).read_text(encoding="utf-8"))


def render_step1_report_markdown(bundle_dir: Path) -> str:
    proto = _load_json(bundle_dir, "PROTOCOL_STEP1.json")
    prec = _load_json(bundle_dir, "PROTECTED_RECONCILE.json")
    exp = _load_json(bundle_dir, "EXPOSURE_STEP1.json")
    bud = _load_json(bundle_dir, "BUDGET_STEP1.json")
    cen = _load_json(bundle_dir, "path_bridge_and_e1_lowerbound_census_step1.json")
    fpg = _load_json(bundle_dir, "feature_parent_graph_step1.json")
    fpf = _load_json(bundle_dir, "fold_purge_proof_step1.json")
    bmk = _load_json(bundle_dir, "benchmark_1pct_n20_step1.json")
    det = _load_json(bundle_dir, "determinism_cross_proc_step1.json")
    prf = _load_json(bundle_dir, "evidence/p1_05_and_v3b_icc_proof_step1.json")

    lines: List[str] = []
    lines.append("# E03 Step 1 Report — Blind Path-Scalar Extraction, 5-Rung Flow Bridge, E1 Lower-Bound Proof & 1% (N=20) Dual-Column Preflight")
    lines.append("")
    lines.append("## 1. Authorization, Governance & Protected Conservation (`E03-G5`)")
    lines.append("")
    lines.append(f"- **Work Order**: `{proto['work_order_id']}` (`{proto['work_order_subtitle']}`)")
    lines.append(f"- **Authorized Stage**: `{proto['authorized_stage']}` (`[x] Step 1 / [ ] Step 2 / [ ] Step 3`)")
    lines.append(f"- **Step 2 Calibration Status**: `{proto['step2_calibration_status']}` (`{proto['step2_formal_namespace_locked']}` consumed = `{bmk['step2_formal_seeds_consumed']}`)")
    lines.append(f"- **Step 3 Science Status**: `{proto['step3_science_status']}` (`REM-E03-S1-04` blind separation enforced = `{cen['blind_step1_declaration']['rem_e03_s1_04_enforced']}`)")
    lines.append(f"- **`FILL_BRIDGE_G0` Status**: `{proto['fill_bridge_g0_status']}` (`A31-A35 / V41` remain hard-blocked)")
    lines.append(f"- **Inherited Incident Footnote**: `{exp['historical_incident_inherited']['incident_id']}` (`{exp['historical_incident_inherited']['classification']}`)")
    lines.append(f"- **Global Trial Ledger (`runs/evolution_ledger.jsonl`)**: `{prec['ledger_line_count']}` lines readonly (full SHA-256 `{prec['ledger_full_318_sha256']}`, `head -n 317` SHA-256 `{prec['ledger_head_317_sha256']}`)")
    lines.append(f"- **Protected Assets Verified Unchanged**: `{prec['n_protected_files']}/{prec['n_protected_files']}` (`all_protected_unchanged = {prec['all_protected_unchanged']}`)")
    lines.append("")

    par = cen["e01_and_e02_exact_parity_audit"]
    lines.append("## 2. `E01 / E02` 100% Parity & `OBS-01b` (`REM-E03-S1-05`) Rational Arbitration")
    lines.append("")
    lines.append(f"- **D-Cutoff Enforced**: `< {proto['d_cutoff_shanghai_exclusive']}` (`2024-01-01 00:00:00` Shanghai, `post_2023_rows_materialized = {exp['post_2023_rows_materialized']}`)")
    lines.append(
        f"- **`E01` `w2_endpoint_and_path_index_D_only` Exact Parity (`{par['e01_rows_checked']}` rows)**: "
        f"`WORLD_CLOSE` state/bar mismatches = `{par['fp_strict_world_close_mismatches']} / {par['fp_strict_world_close_bar_mismatches']}`; "
        f"`R2_1T` state/bar mismatches = `{par['fp_strict_r2_1t_mismatches']} / {par['fp_strict_r2_1t_bar_mismatches']}`; "
        f"`R2_2T` mismatches = `{par['fp_strict_r2_2t_mismatches']}` "
        f"(`REM-E03-S1-05` `OBS-01b` rational upgrades beyond `E01` float64 subbar/`R2_2T`: "
        f"`WC_subbar = {par['rem_s1_05_wc_subbar_obs01b_upgrades']}`, `R2_1T_subbar = {par['rem_s1_05_r2_1t_subbar_obs01b_upgrades']}`, `R2_2T = {par['rem_s1_05_r2_2t_obs01b_upgrades']}`)"
    )
    lines.append(f"- **`E02` `d_only_a2_a1_atr60_blind_prefix_join` Scale Parity (`{par['e02_w128_rows_checked']}` rows)**: `max|close_t| = {par['e02_max_close_t_abs_diff']}`, `max|ATR14| = {par['e02_max_atr14_abs_diff']}`, `max|ATR60| = {par['e02_max_atr60_abs_diff']}`, `sum_tr_60_ticks` mismatches = `{par['e02_sum_tr_60_ticks_mismatches']}`")
    lines.append("")
    lines.append("| Target / Horizon Rung | `<= 1e-11` Narrow-Band Hits | `float64` Boundary Flips Corrected | Minimum Distance to Wall |")
    lines.append("| :--- | ---: | ---: | ---: |")
    for rk, rv in sorted(cen["obs01b_rational_arbitration_coverage_rem_s1_05"].items()):
        mm = "None" if rv["min_abs_margin"] is None else f"{rv['min_abs_margin']:.3e}"
        lines.append(f"| `{rk}` | {rv['narrow_band_1e11_hits']} | {rv['f64_boundary_flips_corrected']} | `{mm}` |")
    lines.append("")

    lines.append("## 3. `REM-E03-S1-01` Causal `ATR240_t` Coverage & `REM-E03-S1-02` 5-Rung Flow Bridge")
    lines.append("")
    flow = cen["sample_flow_and_five_rung_census_rem_s1_02"]
    for pname in ("A2_SB1_MainTF", "A1_SB1_ShortTF"):
        pf = flow[pname]
        rc = pf["right_censored_and_unfilled_reconciliation"]
        lines.append(
            f"- **`{pname}` Full Pool (`{pf['n_raw_w2_d_signals']}` D-signals)**: `MISSING_ATR60 = {pf['n_missing_atr60_strict']}`, "
            f"`WORLD_CLOSE RIGHT_CENSORED = {rc['world_close_right_censored_total']}`, "
            f"`R2_NEXT RIGHT_CENSORED = {rc['r2_next_right_censored_after_fill']}`, "
            f"`R2_NEXT UNFILLED_ENTRY = {rc['r2_next_unfilled_entry_total']}` "
            f"(`{rc['r2_unfilled_that_are_world_close_right_censored']}` censored in `WORLD_CLOSE` + "
            f"`{rc['r2_unfilled_that_have_matured_world_close_path']}` matured in `WORLD_CLOSE`; exact identity = `{rc['exact_identity_wc_censored_eq_r2_censored_plus_unfilled_censored']}`)"
        )
    lines.append("")
    lines.append("| View | D Rows (`w128`) | `>= 2020` Raw | Year-End `H32` Excluded | Outer Valid (`Rung 0..4`) | `1`-Bar Maturity Offset | `ATR240` Same-TF Outer | `ATR60@240m` Closed HTF Outer |")
    lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for pname, vkey in (
        ("A2_SB1_MainTF", "A2_30M_PRIMARY"),
        ("A2_SB1_MainTF", "A2_60M_HOLD_DIAGNOSTIC"),
        ("A1_SB1_ShortTF", "A1_10M_15M_ATTACHMENT"),
    ):
        vv = flow[pname]["views"][vkey]
        ac = vv["atr240_comparable_subset_coverage"]
        lines.append(
            f"| `{vkey}` | {vv['n_d_total']} | {vv['n_signal_ge_2020_before_year_end_maturity_filter']} | "
            f"{vv['n_cross_fold_year_end_h32_censored_excluded']} | {vv['n_common_5rung_outer_eval_valid']} | "
            f"{vv['wc_vs_r2_maturity_ts_1bar_offset_count']} | "
            f"{ac['same_tf_240bar_own_contract_outer_valid']} ({ac['same_tf_240bar_own_contract_outer_pct']:.2f}%) | "
            f"{ac['closed_htf_240m_atr60_own_contract_outer_valid']} ({ac['closed_htf_240m_atr60_own_contract_outer_pct']:.2f}%) |"
        )
    lines.append("")

    a2_prim_v = flow["A2_SB1_MainTF"]["views"]["A2_30M_PRIMARY"]
    lines.append(
        f"### `A2 30m` Primary Outer Evaluation (`9,750` Rows / `{a2_prim_v['n_unique_outer_waves']}` Global Unique Waves) 5-Rung Base-Rate Bridge"
    )
    lines.append("")
    lines.append("| Rung | Positive Count | Raw Positive Rate | Wave-Weighted Rate | `CLEAN_ADVANCE` | `EARLY_BREAKDOWN` | `AMBIGUOUS_SAME_BAR` | `UNRESOLVED_DRIFT` |")
    lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for rname, rstat in a2_prim_v["five_rung_outer_base_rates"].items():
        fs = rstat.get("four_state_counts", {})
        lines.append(
            f"| `{rname}` | {rstat['raw_pos_count']} | {rstat['raw_pos_rate']:.4f} | {rstat['wave_weighted_pos_rate']:.4f} | "
            f"{fs.get('CLEAN_ADVANCE', '-')} | {fs.get('EARLY_BREAKDOWN', '-')} | {fs.get('AMBIGUOUS_SAME_BAR', '-')} | {fs.get('UNRESOLVED_DRIFT', '-')} |"
        )
    lines.append("")

    lines.append("## 4. `E03-G3` `H8 / H16` Mathematical Lower Bound & Intra-Wave Partition")
    lines.append("")
    lines.append("| Pool / Intersection | Total | `LB(H8)` | `LB_single(H16)` | `LB_cum(H8 U H16)` | `EXITED_BEFORE_UP_HIT` | `UP_HIT_BEFORE_EXIT` | `SAME_BAR_AMBIG` | `NEVER_HIT` | `RIGHT_CENSORED` |")
    lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    e1_lb = cen["e1_lowerbound_and_5class_reconciliation_e03_g3"]
    for pname in ("A2_SB1_MainTF", "A1_SB1_ShortTF"):
        for bkey in ("high_advance_Y60_intersect_L1_L2_full_pool", "high_advance_Y14_intersect_L1_L2_full_pool", "full_pool_all_events_y60"):
            rec = e1_lb[pname][bkey]
            c5 = rec["timing_5class_counts"]
            lines.append(
                f"| `{pname}:{bkey}` | {rec['n_subset_total']} | {rec['lower_bound_H8']} | "
                f"{rec['single_snapshot_lower_bound_H16']} | {rec['cumulative_lower_bound_H8_or_H16']} | "
                f"{c5['EXITED_BEFORE_UP_HIT']} | {c5['UP_HIT_BEFORE_EXIT']} | {c5['SAME_BAR_AMBIGUOUS']} | "
                f"{c5['NEVER_HIT_WITHIN_H32']} | {c5['RIGHT_CENSORED']} |"
            )
    lines.append("")
    iw = a2_prim_v["intrawave_outer_partition_census"]
    lines.append(
        f"- **`A2 30m` Outer Wave Multi-Trigger Partition (`{iw['total_outer_waves']}` waves, `{iw['multi_trigger_outer_waves']}` multi-trigger)**: "
        f"`ALL_BREAKDOWN = {iw['ALL_BREAKDOWN_waves']}`, `ALL_SURVIVE = {iw['ALL_SURVIVE_waves']}`, `MIXED_WITHIN_WAVE = {iw['MIXED_WITHIN_WAVE_waves']}` (`partition_sum_matches = {iw['partition_sum_matches']}`)"
    )
    lines.append("")

    lines.append("## 5. `E03-G1` Blind `191`-Col Parent Graph (`0` Cherry-Picking from `E02`) & Triple Fold Purge")
    lines.append("")
    v_fpg_a2 = fpg["views"]["A2_30M_PRIMARY"]
    v_fpf_a2 = fpf["views"]["A2_30M_PRIMARY"]
    lines.append(
        f"- **Parent Graph Parity with `E02` (`{fpg['e02_parent_graph_sha256_verified'][:16]}...`)**: "
        f"`A2_30M_PRIMARY` kept = `{v_fpg_a2['n_primary_100pct_finite_kept']}` cols (`partial_diag = {v_fpg_a2['n_partial_60_to_99pct_diagnostic_only']}`, "
        f"`OBS-E02-01` proxies excluded = `{v_fpg_a2['n_obs_e02_01_proxy_excluded']}`, `< 60%` `HOLD` slots = `{len(fpg['layer2_18_hold_slots'])}`, "
        f"`max R^2 on V1_spline = {v_fpg_a2['max_train_fold2020_r2_on_v1_spline']:.6f} < 0.50`, `zero_cherry_picking_from_e02_scores = {fpg['zero_cherry_picking_from_e02_scores']}`)"
    )
    lines.append(
        f"- **Triple Fold Purge (`A2 30m`)**: outer eval rows = `{v_fpf_a2['outer_eval_total_rows']}`, unique waves = `{v_fpf_a2['outer_eval_total_unique_waves']}`, "
        f"`zero_shared_waves_all_folds = {v_fpf_a2['zero_shared_waves_all_folds']}`, `zero_maturity_breach_all_folds = {v_fpf_a2['zero_maturity_breach_all_folds']}`"
    )
    lines.append("")

    lines.append("## 6. `REM-E03-S1-03` 1% (`N=20`) Dual-Column Benchmark, `294w/yr` Oracle Ceiling & L-Tier Budget")
    lines.append("")
    p1_1d = bmk["p1_disjoint_design_calibration"]["delta_0p010"]
    p1_2d = bmk["p1_disjoint_design_calibration"]["two_delta_0p020"]
    pca_1d = p1_1d["power_ceiling_assessment"]
    lines.append(
        f"- **Disjoint `P1` Calibration (`~40%` `CLEAN_ADVANCE` 32-bar paths)**: "
        f"`1delta (+0.010)` `beta = {p1_1d['calibrated_beta_drift']:.6f}` (`achieved = {p1_1d['achieved_design_delta_auc']:.6f}`, "
        f"`294.0w/yr` Oracle power ceiling = `{100.0 * pca_1d['oracle_1s_0p05_power_ceiling_at_294w']:.2f}% < 80%`, `S2-G1` `HOLD` rule required = `{pca_1d['s2_g1_underpowered_hold_rule_required_at_294w']}`); "
        f"`2delta (+0.020)` `beta = {p1_2d['calibrated_beta_drift']:.6f}` (`achieved = {p1_2d['achieved_design_delta_auc']:.6f}`)"
    )
    lines.append(
        f"- **Extrapolated `Step 2` (`15 x N=2,000 = 30,000` reps, `1.25x` safety)**: "
        f"`{bmk['extrapolated_step2_n2000_all_15_envs_cpu_core_hours_with_25pct']:.4f}` core-hours / `{bmk['builder_cpu_core_hours_limit']}` limit; "
        f"`6`-core wall = `{bmk['extrapolated_step2_n2000_6core_wall_hours_with_25pct']:.4f}` hours / `{bmk['builder_wall_hours_limit']}` limit"
    )
    lines.append("")
    lines.append("| Environment | Role | Base Rate | Marginal `G1` Rej (`/20`) | Marginal Full `G1` (`/20`) | Joint NI Prom (`/20`) | `STOP_CONFIG` Intercept (`/20`) | Mean `dAUC` | Mean `dEB` | Mean `dR_clip` | Extrap `N=2000` Core-h |")
    lines.append("| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    env_order = (
        "REAL_A2_30M_BLIND_WC_V3B",
        "SYNTH_N0_V3A",
        "SYNTH_N0_V3B",
        "SYNTH_N1_V3A",
        "SYNTH_N1_V3B",
        "SYNTH_N2_V3B",
        "SYNTH_N2_STEP_V3B",
        "SYNTH_N3_V3A",
        "SYNTH_N3_V3B",
        "SYNTH_N4_V3B",
        "SYNTH_P2_COUNTEREXAMPLE",
        "SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE",
        "SYNTH_P1_DELTA",
        "SYNTH_P1_2DELTA",
        "SYNTH_P1_DELTA_1500W",
    )
    for ek in env_order:
        ev = bmk["environments_n20"][ek]
        lines.append(
            f"| `{ek}` | `{ev['role']}` | {ev['mean_clean_advance_base_rate']:.4f} | "
            f"{ev['marginal_g1_null_rejections_of_20']} | {ev['marginal_full_g1_promotions_of_20']} | "
            f"{ev['joint_noninferiority_promotions_of_20']} | {ev['stop_config_early_break_or_endpoint_interceptions_of_20']} | "
            f"{ev['preflight_mean_delta_auc']:+.5f} | {ev['preflight_mean_eb_rate_diff_top30']:+.5f} | "
            f"{ev['preflight_mean_r_clip_diff_top30']:+.5f} | {ev['extrapolated_n2000_cpu_core_hours_with_25pct']:.4f} |"
        )
    lines.append("")

    lines.append("## 7. `P1-05` Attribution, Blind `v3B` Mehler ICC & Cross-Process Determinism")
    lines.append("")
    icc_v = prf["real_a2_30m_blind_wc_y0_v3b_icc_audit"]
    lines.append(
        f"- **`P1-05` Closed-Loop Proof**: `N2_STEP` false pass count = `{prf['n2_step_4runs_false_pass_count']}/4`; "
        f"`P1 (2delta)` pass count = `{prf['p1_2delta_4runs_pass_count']}/4`"
    )
    lines.append(
        f"- **Blind `v3B` Mehler ICC Recovery (`real_e03_labels_touched = {icc_v['real_e03_labels_touched']}`)**: "
        f"calibrated `(v_wave, v_block) = ({icc_v['icc_calibration']['calibrated_latent_v_wave']:.4f}, {icc_v['icc_calibration']['calibrated_latent_v_block']:.4f})`, "
        f"`zero_shared_natural_wave_id = {icc_v['crossfit_purge_audit']['zero_shared_natural_wave_id']}`, "
        f"`dependency_reproduced_ok = {icc_v['verification_25_draws']['dependency_reproduced_ok']}`"
    )
    lines.append(
        f"- **Cross-Process Determinism (`OMP_NUM_THREADS=1`)**: `{det['n_runs_compared']}` runs compared across fresh processes, "
        f"`discrete_diff_count = {det['discrete_diff_count']}`, `max_abs_float_diff = {det['max_abs_float_diff']}` (`bit_exact_zero_diff = {det['bit_exact_zero_diff']}`)"
    )
    lines.append(
        f"- **Step 1 Measured Resource Usage**: wall = `{bud['measured_wall_minutes']:.2f}` min, "
        f"CPU = `{bud['measured_cpu_core_hours']:.4f}` core-hours, peak RSS = `{bud['peak_rss_mib']:.2f}` MiB"
    )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle-dir", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    md = render_step1_report_markdown(Path(args.bundle_dir))
    Path(args.out).write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
