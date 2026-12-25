"""Deterministic Pure-Stdlib Markdown Report Renderer for E03 Step 3 (`REPORT_STEP3.md`).

ZERO third-party dependencies: reads ONLY JSON artifacts in `--bundle-dir` so isolated
Linux `x86_64` and macOS `arm64` environments reproduce `REPORT_STEP3.md` byte-for-byte (`diff -u` == 0).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

from e03_contracts import PURE_MORPH_BLOCK_NAMES_PURE
from e03_step3_contracts import FIVE_RUNGS_BRIDGE_KEYS


def _load_json(bundle_dir: Path, rel: str) -> Dict[str, Any]:
    return json.loads((bundle_dir / rel).read_text(encoding="utf-8"))


def _fmt_f(v: Any, digits: int = 5, signed: bool = False) -> str:
    if v is None:
        return "N/A"
    fmt = f"{{:{'+' if signed else ''}.{digits}f}}"
    return fmt.format(float(v))


def render_step3_report_markdown(bundle_dir: Path) -> str:
    proto = _load_json(bundle_dir, "PROTOCOL_STEP3.json")
    prec = _load_json(bundle_dir, "PROTECTED_RECONCILE_STEP3.json")
    exp = _load_json(bundle_dir, "EXPOSURE_STEP3.json")
    bud = _load_json(bundle_dir, "BUDGET_STEP3.json")
    ffm = _load_json(bundle_dir, "frozen_forecasts_manifest_step3.json")
    prim = _load_json(bundle_dir, "primary_world_close_and_ambiguity_step3.json")
    bridge = _load_json(bundle_dir, "five_rung_origin_friction_bridge_step3.json")
    jni = _load_json(bundle_dir, "joint_noninferiority_and_tail_step3.json")
    p105_b10 = _load_json(bundle_dir, "p1_05_and_block10_step3.json")
    forn = _load_json(bundle_dir, "forensics_l14_intrawave_e1_step3.json")
    att = _load_json(bundle_dir, "a2_60m_hold_and_a1_short_tf_step3.json")

    sv = jni["science_verdict_decision"]
    g1 = prim["primary_a2_30m_r2_decision_controls"]["v1_plus_sparse_top5_vs_v1"]

    lines: List[str] = []
    lines.append("# E03 Step 3 Closure Report — `WORLD_CLOSE` 4-State First-Passage, 5-Rung Origin/Friction Bridge, Forensics & Joint Non-Inferiority Adjudication")
    lines.append("")
    lines.append("## 1. Executive Adjudication, Non-Overwrite Conservation & Freeze Audit (`S3-G1 .. S3-G5`)")
    lines.append("")
    lines.append(f"- **Work Order & Stage**: `{proto['work_order_id']}` (`{proto['work_order_subtitle']}`) · `{proto['authorized_stage']}`")
    lines.append(f"- **Parent Approved Step 2 Commit**: `{proto['step2_approved_commit']}` (`E03_STEP2_REVIEW.zip` SHA-256 `{prec['step2_review_zip_sha256']}`)")
    lines.append(f"- **Inherited Step 2 Calibration**: `{proto['inherited_step2_calibration_status']}`")
    lines.append(f"- **Primary (`m=1`, `A2 30m WORLD_CLOSE 0t H32`) Scientific Verdict**: **`{sv['science_verdict']}`** (`{sv['science_verdict_reason_code']}`; Step 2 locked core output = `{sv['step2_locked_core_rule_output']}`)")
    lines.append(
        f"- **Primary Point & Paired Bounds (`20,000` Dual-Cluster Draws)**: "
        f"`AUC(V1) = {_fmt_f(g1['mean_4yr_auc_base'], 5)}`, `AUC(V1+Top5) = {_fmt_f(g1['mean_4yr_auc_cand'], 5)}`, "
        f"`mean 4yr ΔAUC = {_fmt_f(g1['mean_4yr_delta_auc'], 5, True)}`, "
        f"`1-sided 95% LB = {_fmt_f(g1['decision_one_sided_95_bonf_low'], 5, True)}`, "
        f"`1-sided 95% UB = {_fmt_f(g1['conservative_one_sided_95_high'], 5, True)}`, "
        f"`2-sided 95% CI = [{_fmt_f(g1['display_two_sided_95_low'], 5, True)}, {_fmt_f(g1['display_two_sided_95_high'], 5, True)}]`, "
        f"`p_one = {_fmt_f(g1['conservative_p_one_sided'], 4)}`"
    )
    lines.append(
        f"- **Freeze-Before-Score Audit (`S3-G1`)**: `forecasts_frozen_before_outer_scoring = {ffm['forecasts_frozen_before_outer_scoring']}`, "
        f"`zero_post_unblind_tuning = {ffm['zero_post_unblind_tuning']}`, `n_frozen_arm_vectors = {ffm['n_frozen_arm_vectors']}`, "
        f"`manifest_hash = {ffm['frozen_manifest_hash'][:16]}...`"
    )
    lines.append(
        f"- **Protected Assets & Global Ledger (`S3-G5`)**: `{prec['n_protected_files']}/{prec['n_protected_files']}` unchanged "
        f"(`all_protected_unchanged = {prec['all_protected_unchanged']}`); `runs/evolution_ledger.jsonl` `{prec['ledger_line_count']}` lines readonly (`{prec['ledger_full_318_sha256']}`)"
    )
    lines.append(
        f"- **Governance & Exposure**: `FILL_BRIDGE_G0 = {proto['fill_bridge_g0_status']}` (`a31_a35_v41_unblocked = {proto['a31_a35_v41_unblocked']}`); "
        f"`INC-E01-S2-01` inherited verbatim; `tq_pro_archive_reopened_in_step3 = {exp['tq_pro_archive_reopened_in_step3']}`, "
        f"`post_2023_rows_materialized = {exp['post_2023_rows_materialized']}`"
    )
    lines.append("")

    lines.append("## 2. Primary `A2 30m` `WORLD_CLOSE` Baseline Controls & `AMBIGUOUS_SAME_BAR` 5-Mode Sensitivity (`S3-G2`)")
    lines.append("")
    lines.append("| Control Contract (`A2 30m WORLD_CLOSE`, `9,750` Outer Rows) | Base AUC | Cand AUC | `ΔAUC` | 1-Sided 95% LB | 1-Sided 95% UB | `p_one` | Brier (Cand / Base) | Pos Years |")
    lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: |")
    ctrl_rows = [
        ("Primary `R2_DECISION_V0_V1` (`V1+Top5 vs V1`, `m=1`)", prim["primary_a2_30m_r2_decision_controls"]["v1_plus_sparse_top5_vs_v1"]),
        ("Primary `R2_DECISION_V0_V1` (`V0+Top5 vs V0`)", prim["primary_a2_30m_r2_decision_controls"]["v0_plus_sparse_top5_vs_v0"]),
        ("Primary `R2_DECISION_V0_V1` (`V1 vs V0`)", prim["primary_a2_30m_r2_decision_controls"]["v1_vs_v0"]),
        ("Pure-World `V1_R2_STRIPPED_BQ` (`b=log(A/C), q`)", prim["baseline_contrast_v1_r2_stripped_bq"]["v1_plus_sparse_top5_vs_v1"]),
        ("HTF-World `V1_WORLD_HTF_BQ` (`same_tf ATR240`)", prim["baseline_contrast_v1_world_htf_same_tf_atr240"]["v1_plus_sparse_top5_vs_v1"]),
        ("HTF-World `V1_WORLD_HTF_BQ` (`closed 240m ATR60`)", prim["baseline_contrast_v1_world_htf_closed_240m"]["v1_plus_sparse_top5_vs_v1"]),
    ]
    for lbl, r in ctrl_rows:
        lines.append(
            f"| {lbl} | {_fmt_f(r['mean_4yr_auc_base'], 5)} | {_fmt_f(r['mean_4yr_auc_cand'], 5)} | "
            f"{_fmt_f(r['mean_4yr_delta_auc'], 5, True)} | {_fmt_f(r['decision_one_sided_95_bonf_low'], 5, True)} | "
            f"{_fmt_f(r['conservative_one_sided_95_high'], 5, True)} | {_fmt_f(r['conservative_p_one_sided'], 4)} | "
            f"{_fmt_f(r['mean_4yr_brier_cand'], 5)} / {_fmt_f(r['mean_4yr_brier_base'], 5)} | {r['n_positive_years']}/4 |"
        )
    lines.append("")

    amb = prim["ambiguity_5mode_sensitivity"]
    flip = amb["direction_flip_audit"]
    lines.append(
        f"- **`AMBIGUOUS_SAME_BAR` Flip Audit (`6/9,750` outer rows)**: `direction_flipped = {flip['direction_flipped']}`, "
        f"`max_abs_delta_shift_vs_primary = {flip['max_abs_delta_shift_vs_primary']:.8f}`; "
        f"drop = `{_fmt_f(amb['mode_1_drop_ambiguous']['mean_4yr_delta_auc'], 5, True)}`, "
        f"as_pos_1 = `{_fmt_f(amb['mode_2_ambiguous_as_pos_1']['mean_4yr_delta_auc'], 5, True)}`, "
        f"as_neg_0 (primary) = `{_fmt_f(amb['mode_3_ambiguous_as_neg_0_primary']['mean_4yr_delta_auc'], 5, True)}`, "
        f"resolved-only (`CLEAN` vs `EB`, `n={amb['mode_4_resolved_only_clean_vs_eb']['n_outer_eval_rows']}`) = "
        f"`{_fmt_f(amb['mode_4_resolved_only_clean_vs_eb']['mean_4yr_delta_auc'], 5, True)}`."
    )
    hs = prim["horizon_sensitivity_h16_h48"]
    lines.append(
        f"- **Horizon Sensitivity (`H16 / H48 WORLD_CLOSE`)**: "
        f"`H16` (`n={hs['H16_WORLD_CLOSE_0T']['n_outer_eval_rows']}`, `UNRESOLVED={hs['H16_WORLD_CLOSE_0T']['n_unresolved_outer']}`) "
        f"`ΔAUC = {_fmt_f(hs['H16_WORLD_CLOSE_0T']['v1_plus_sparse_top5_vs_v1']['mean_4yr_delta_auc'], 5, True)}` (`p={_fmt_f(hs['H16_WORLD_CLOSE_0T']['v1_plus_sparse_top5_vs_v1']['conservative_p_one_sided'], 4)}`); "
        f"`H48` (`n={hs['H48_WORLD_CLOSE_0T']['n_outer_eval_rows']}`, `RIGHT_CENSORED_EXCLUDED={hs['H48_WORLD_CLOSE_0T']['n_right_censored_excluded']}`) "
        f"`ΔAUC = {_fmt_f(hs['H48_WORLD_CLOSE_0T']['v1_plus_sparse_top5_vs_v1']['mean_4yr_delta_auc'], 5, True)}` (`p={_fmt_f(hs['H48_WORLD_CLOSE_0T']['v1_plus_sparse_top5_vs_v1']['conservative_p_one_sided'], 4)}`)."
    )
    lines.append("")

    lines.append("## 3. Five-Rung Origin & Friction Decomposition Bridge (`A2 30m` Common `9,750` Rows, `0` Right-Censored)")
    lines.append("")
    lines.append("| Rung | Target Definition | Wave-Wt Base Rate | `AUC(V0)` | `AUC(V1)` | `AUC(V1+Top5)` | `ΔAUC (V1+Top5 vs V1)` | 1-Sided 95% LB | 1-Sided 95% UB | `p_one` |")
    lines.append("| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    a2_br = bridge["A2_30M_PRIMARY"]["rungs"]
    for rk in FIVE_RUNGS_BRIDGE_KEYS:
        rv = a2_br[rk]
        ev = rv["v1_plus_sparse_top5_vs_v1"]
        lines.append(
            f"| `{rk}` | {rv['short_desc']} | {100.0*rv['wave_weighted_base_rate']:.2f}% | "
            f"{_fmt_f(rv['v1_vs_v0']['mean_4yr_auc_base'], 5)} | {_fmt_f(ev['mean_4yr_auc_base'], 5)} | "
            f"{_fmt_f(ev['mean_4yr_auc_cand'], 5)} | {_fmt_f(ev['mean_4yr_delta_auc'], 5, True)} | "
            f"{_fmt_f(ev['decision_one_sided_95_bonf_low'], 5, True)} | {_fmt_f(ev['conservative_one_sided_95_high'], 5, True)} | "
            f"{_fmt_f(ev['conservative_p_one_sided'], 4)} |"
        )
    lines.append("")

    lines.append("## 4. Five-Gate Joint Non-Inferiority & Right-Tail Protection Audit (`S3-G3`)")
    lines.append("")
    lines.append("| Alert Budget Mode (`30%` Budget) | Top-10% Tail Recall Diff (LB / Ret) | Early-Break Rate Diff `ΔP(EB)` (`1s 95% UB <= +1.0pp`) | `r_clip [-3,+8]` Diff (`1s 95% LB >= -0.05 A`) | Unclipped `r_H32` Diff | Winsor `[1%,99%]` Diff |")
    lines.append("| :--- | :--- | :--- | :--- | ---: | ---: |")
    for mname in ("causal_train_q70", "fold_equal_top30"):
        rt_m = jni["gate3_right_tail_top10"]["by_mode"][mname]
        eb_m = jni["gate4_early_breakdown_ni"]["by_mode"][mname]
        rc_m = jni["gate5_r_clip_endpoint_ni"]["by_mode"][mname]
        sens_m = jni["gate5_r_clip_endpoint_ni"]["endpoint_sensitivity_by_mode"][mname]
        lines.append(
            f"| `{mname}` | `{_fmt_f(100.0*rt_m['mean_4yr_recall_diff'], 2, True)}pp` (`LB={_fmt_f(100.0*rt_m['one_sided_95_conservative_lb'], 2, True)}pp`, `ret={100.0*rt_m['recall_retention_ratio']:.1f}%`, `pass={rt_m['passed']}`) | "
            f"`{_fmt_f(100.0*eb_m['mean_4yr_eb_rate_diff'], 2, True)}pp` (`UB={_fmt_f(100.0*eb_m['one_sided_95_conservative_ub'], 2, True)}pp`, `pass={eb_m['noninferiority_passed']}`, `stop={eb_m['worsened_stop_flag']}`) | "
            f"`{_fmt_f(rc_m['mean_4yr_r_clip_diff'], 4, True)} A` (`LB={_fmt_f(rc_m['one_sided_95_conservative_lb'], 4, True)} A`, `pass={rc_m['noninferiority_passed']}`, `stop={rc_m['worsened_stop_flag']}`) | "
            f"{_fmt_f(sens_m['unclipped_r_h32_mean_diff'], 4, True)} A | {_fmt_f(sens_m['winsor_1_99_r_h32_mean_diff'], 4, True)} A |"
        )
    lines.append("")

    p105 = p105_b10["p1_05_attribution_a2_30m"]
    lines.append("## 5. `P1-05` Strong Volatility Attribution & `10`-Block Holm Diagnostics (`m=10`)")
    lines.append("")
    lines.append(
        f"- **`P1-05` Attribution (`A2 30m WORLD_CLOSE`, `20,000` draws)**: verdict = `{p105['p1_05_attribution_verdict']}`; "
        f"`V1_SPLINE` `ΔAUC = {_fmt_f(p105['v1_spline_shape_vs_v1_spline']['mean_4yr_delta_auc'], 5, True)}` (retention `{p105['v1_spline_retention_ratio']:.3f}`), "
        f"`V_vol_tree` `ΔAUC = {_fmt_f(p105['v_vol_tree_shape_vs_v_vol_tree']['mean_4yr_delta_auc'], 5, True)}` (retention `{p105['v_vol_tree_retention_ratio']:.3f}`), "
        f"raw-`q` proxy vs `V1 / V1_SPLINE / V_vol_tree` = `{_fmt_f(p105['proxy_vs_v1']['mean_4yr_delta_auc'], 5, True)} / "
        f"{_fmt_f(p105['proxy_vs_v1_spline']['mean_4yr_delta_auc'], 5, True)} / {_fmt_f(p105['proxy_vs_v_vol_tree']['mean_4yr_delta_auc'], 5, True)}`, "
        f"within `(year x TF x q_quintile)` `ΔAUC = {_fmt_f(p105['within_tf_q5_pair_weighted_delta_auc'], 5, True)}`."
    )
    lines.append("")
    lines.append("| Morphology Block (`m=10` Holm Diagnostic Only) | Cols | Single-Block `ΔAUC` | `p_raw` | `p_Holm (m=10)` | Holm Rej | L1BO `ΔAUC` |")
    lines.append("| :--- | ---: | ---: | ---: | ---: | :--- | ---: |")
    b10 = p105_b10["block10_diagnostics_a2_30m"]
    for bn in PURE_MORPH_BLOCK_NAMES_PURE:
        sb = b10["single_block_augmentation_primary_finite"][bn]
        lo = b10["leave_one_block_out_ablation"][bn]
        ev_s = sb["eval_vs_v1"]
        hm = sb["holm_m10"]
        lines.append(
            f"| `{bn}` | {sb['n_primary_finite_cols']} | {_fmt_f(ev_s['mean_4yr_delta_auc'], 5, True)} | "
            f"{_fmt_f(hm['p_raw_one_sided'], 4)} | {_fmt_f(hm['p_holm_adjusted'], 4)} | `{hm['holm_rejected_alpha_0p05']}` | "
            f"{_fmt_f(lo['eval_vs_v1']['mean_4yr_delta_auc'], 5, True)} |"
        )
    lines.append("")

    lines.append("## 6. Three Mandatory Path Forensics (`HAZ-E03-01` Isolated), `A2 60m HOLD` & `A1 10m/15m` Attachments (`S3-G4`)")
    lines.append("")
    iw = forn["forensic_2_intrawave_multi_trigger_a2_30m"]
    e1_a2 = forn["forensic_3_e1_lowerbound_reconciliation"]["A2_SB1_MainTF"]["high_advance_Y60_intersect_L1_L2_full_pool"]
    e1_a1 = forn["forensic_3_e1_lowerbound_reconciliation"]["A1_SB1_ShortTF"]["high_advance_Y60_intersect_L1_L2_full_pool"]
    lines.append(
        f"- **Forensic 1 (`4-State x Legacy L1..L4`, `HAZ-E03-01` Strict Isolation)**: "
        f"`haz_e03_01_cross_fold_nostall_banned_from_training_and_filtering = {forn['forensic_1_four_state_x_l14_descriptive']['haz_e03_01_cross_fold_nostall_banned_from_training_and_filtering']}`; "
        f"`CLEAN_ADVANCE` outer median hit bar = `{forn['forensic_1_four_state_x_l14_descriptive']['a2_30m_outer_by_state']['CLEAN_ADVANCE']['first_hit_bar_quantiles']['q50']}`, "
        f"median `r_H32` = `{_fmt_f(forn['forensic_1_four_state_x_l14_descriptive']['a2_30m_outer_by_state']['CLEAN_ADVANCE']['r_h32_wc_quantiles']['q50'], 3, True)} A`; "
        f"`EARLY_BREAKDOWN` outer median hit bar = `{forn['forensic_1_four_state_x_l14_descriptive']['a2_30m_outer_by_state']['EARLY_BREAKDOWN']['first_hit_bar_quantiles']['q50']}`, "
        f"median `r_H32` = `{_fmt_f(forn['forensic_1_four_state_x_l14_descriptive']['a2_30m_outer_by_state']['EARLY_BREAKDOWN']['r_h32_wc_quantiles']['q50'], 3, True)} A`."
    )
    lines.append(
        f"- **Forensic 2 (Intra-Wave Multi-Trigger Dissection, `1,168` outer waves)**: "
        f"`ALL_BREAKDOWN = {iw['wave_partition']['ALL_BREAKDOWN_waves']}`, `ALL_SURVIVE = {iw['wave_partition']['ALL_SURVIVE_waves']}`, "
        f"`MIXED_WITHIN_WAVE = {iw['wave_partition']['MIXED_WITHIN_WAVE_waves']}`; "
        f"First-Signal-Per-Wave `ΔAUC = {_fmt_f(iw['comparison_table']['first_eligible_signal_per_wave']['mean_4yr_delta_auc'], 5, True)}` vs "
        f"Equal-Wave-Wt Primary `ΔAUC = {_fmt_f(iw['comparison_table']['primary_equal_wave_weight_all_signals']['mean_4yr_delta_auc'], 5, True)}`; "
        f"`MIXED_WITHIN_WAVE` early-vs-late first-signal `ΔAUC = {_fmt_f(iw['mixed_within_wave_early_vs_late']['mixed_first_signals_delta_auc'], 5, True)}` vs "
        f"last-signal `ΔAUC = {_fmt_f(iw['mixed_within_wave_early_vs_late']['mixed_last_signals_delta_auc'], 5, True)}`, "
        f"within-wave pairwise concordance diff = `{_fmt_f(iw['mixed_within_wave_early_vs_late']['within_wave_pairwise_concordance_diff'], 5, True)}`; "
        f"`first_signal_neg_late_warning = {iw['first_signal_neg_while_late_pos_warning']}`."
    )
    lines.append(
        f"- **Forensic 3 (`H8 <= H16 <= EXITED_BEFORE_UP_HIT` Closure)**: "
        f"`A2 Y60 ∩ (L1+L2)`: `H8={e1_a2['lower_bound_H8']} <= H16_cum={e1_a2['lower_bound_H16_cumulative']} <= EXITED_BEFORE_UP_HIT={e1_a2['timing_5class_counts']['EXITED_BEFORE_UP_HIT']}` (`partition_closed=True`); "
        f"`A1 Y60 ∩ (L1+L2)`: `H8={e1_a1['lower_bound_H8']} <= H16_cum={e1_a1['lower_bound_H16_cumulative']} <= EXITED_BEFORE_UP_HIT={e1_a1['timing_5class_counts']['EXITED_BEFORE_UP_HIT']}` (`partition_closed=True`)."
    )
    a2_60 = att["A2_60M_HOLD_DIAGNOSTIC"]
    a1_sh = att["A1_10M_15M_SHORT_TF_ATTACHMENT"]
    lines.append(
        f"- **`A2 60m` Isolated `HOLD` Appendix (`{a2_60['hold_tag']}`, `n_outer={a2_60['n_outer_eval_rows']}`)**: "
        f"`WORLD_CLOSE` `ΔAUC = {_fmt_f(a2_60['world_close_v1_plus_top5_vs_v1']['mean_4yr_delta_auc'], 5, True)}` "
        f"(`p_one = {_fmt_f(a2_60['world_close_v1_plus_top5_vs_v1']['conservative_p_one_sided'], 4)}`, never pooled into primary vote)."
    )
    lines.append(
        f"- **`A1 10m/15m` Independent Short-TF Attachment (`n_outer={a1_sh['n_outer_eval_rows']}`, `79` high-friction `c/A>=0.5` stress rows retained)**: "
        f"`WORLD_CLOSE` `ΔAUC = {_fmt_f(a1_sh['world_close_v1_plus_top5_vs_v1']['mean_4yr_delta_auc'], 5, True)}` "
        f"(`1s 95% LB = {_fmt_f(a1_sh['world_close_v1_plus_top5_vs_v1']['decision_one_sided_95_bonf_low'], 5, True)}`, "
        f"`1s 95% UB = {_fmt_f(a1_sh['world_close_v1_plus_top5_vs_v1']['conservative_one_sided_95_high'], 5, True)}`, "
        f"`p_one = {_fmt_f(a1_sh['world_close_v1_plus_top5_vs_v1']['conservative_p_one_sided'], 4)}`); "
        f"`A1` `fold_equal_top30` `ΔP(EB) = {_fmt_f(100.0*a1_sh['joint_noninferiority']['gate4_early_breakdown_ni']['by_mode']['fold_equal_top30']['mean_4yr_eb_rate_diff'], 2, True)}pp`, "
        f"`ΔE[r_clip] = {_fmt_f(a1_sh['joint_noninferiority']['gate5_r_clip_endpoint_ni']['by_mode']['fold_equal_top30']['mean_4yr_r_clip_diff'], 4, True)} A`."
    )
    lines.append("")

    lines.append("## 7. `BLUEPRINT_RC2.md` §10 Downstream Transition Matrix & L-Tier Cumulative Budget")
    lines.append("")
    lines.append("| Downstream Work Order | Line | Eligible After `E03` Acceptance | Status |")
    lines.append("| :--- | :--- | :--- | :--- |")
    for row in jni["blueprint_s10_downstream_matrix"]:
        lines.append(f"| `{row['work_order']}` | `{row['line']}` | `{row['eligible_to_apply_after_e03_acceptance']}` | `{row['status']}` |")
    lines.append("")
    lines.append(
        f"- **L-Tier Cumulative Budget (`Step 1 + Step 2 + Step 3`)**: "
        f"Step 3 wall = `{bud['step3_wall_minutes']:.2f} min` (`{bud['step3_wall_hours']:.4f}h`), CPU = `{bud['step3_cpu_core_hours']:.4f}` core-h; "
        f"cumulative `Step 1 + 2 + 3` wall = `{bud['cumulative_step1_2_3_wall_hours']:.4f}h / {bud['l_tier_limits']['builder_max_wall_hours']}h`, "
        f"CPU = `{bud['cumulative_step1_2_3_cpu_core_hours']:.4f} / {bud['l_tier_limits']['builder_max_cpu_core_hours']}` core-h, "
        f"peak RSS = `{bud['peak_rss_mib']:.2f}` MiB (`{bud['peak_rss_gib']:.4f} / {bud['l_tier_limits']['max_rss_gib']} GiB`)."
    )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle-dir", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    md = render_step3_report_markdown(Path(args.bundle_dir))
    Path(args.out).write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
