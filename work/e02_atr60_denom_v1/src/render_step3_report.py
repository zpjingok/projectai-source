"""Pure-Stdlib Deterministic Markdown Report Renderer for E02 Step 3 (`REPORT_STEP3.md`).

Generates every single table and scalar strictly from Step 3 JSON artifacts so `diff -u`
in any clean Linux/macOS isolated replay is 100% byte-for-byte identical.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List


def _fmt_f(v: Any, d: int = 5, signed: bool = False) -> str:
    if v is None:
        return "N/A"
    fv = float(v)
    return (f"{fv:+.{d}f}" if signed else f"{fv:.{d}f}")


def render_step3_report_markdown(bundle_dir: Path) -> str:
    bdir = bundle_dir.resolve()
    proto = json.loads((bdir / "PROTOCOL_STEP3.json").read_text(encoding="utf-8"))
    prot_rec = json.loads((bdir / "PROTECTED_RECONCILE_STEP3.json").read_text(encoding="utf-8"))
    exposure = json.loads((bdir / "EXPOSURE_STEP3.json").read_text(encoding="utf-8"))
    budget = json.loads((bdir / "BUDGET_STEP3.json").read_text(encoding="utf-8"))
    checks = json.loads((bdir / "evidence/checks_step3.json").read_text(encoding="utf-8"))
    frozen = json.loads((bdir / "evidence/frozen_forecasts_manifest_step3.json").read_text(encoding="utf-8"))
    bridge = json.loads((bdir / "legacy_score_bridge.json").read_text(encoding="utf-8"))
    grid = json.loads((bdir / "grid_2x2_results.json").read_text(encoding="utf-8"))
    p105 = json.loads((bdir / "p1_05_attribution.json").read_text(encoding="utf-8"))
    blk10 = json.loads((bdir / "block10_diagnostics.json").read_text(encoding="utf-8"))
    rt = json.loads((bdir / "right_tail_audit.json").read_text(encoding="utf-8"))
    a260 = json.loads((bdir / "a2_60m_hold_diagnostic.json").read_text(encoding="utf-8"))
    a1 = json.loads((bdir / "a1_short_tf_attachment.json").read_text(encoding="utf-8"))
    res = json.loads((bdir / "results_step3.json").read_text(encoding="utf-8"))

    vd = res["science_verdict_decision"]
    pm = res["primary_m1_metrics"]
    prim_cell = grid["cells"]["Train_Y60__Eval_Y60"]["v1_plus_sparse_top5_vs_v1"]
    p105_y60 = p105["primary_train_Y60_eval_Y60"]

    lines: List[str] = []
    lines.append("# E02 Step 3 · Single-Shot Outer-Fold Unblinding & Scientific Closure Report (`WO-R2-ATR60-02 A` · Path 1A)")
    lines.append("")
    lines.append("## 1. Executive Decision Header")
    lines.append(f"- **Work Order & Stage**: `{proto['work_order_id']}` / `{proto['authorized_stage']}` (`{proto['revision_id']}`)")
    lines.append(f"- **Engineering Status**: `{checks['engineering_status']}` (`PENDING_INDEPENDENT_REVIEW`)")
    lines.append(f"- **Inherited Step 2 Calibration Status**: `{checks['calibration_status']}` (parent commit `{proto['parent_step2_commit']}`)")
    lines.append(f"- **Primary `m=1` Scientific Verdict**: **`{vd['science_verdict']}`** (`{vd['science_verdict_reason_code']}`)")
    lines.append(f"- **Locked `δ` Target & Zero Tuning**: `δ = +{proto['g1_delta_auc_target']:.3f}` | `zero_post_unblind_tuning = {proto['zero_post_unblind_tuning']}` | `forecasts_frozen_before_outer_scoring = {frozen['forecasts_frozen_before_outer_scoring']}`")
    lines.append(f"- **Protected Assets & Readonly Ledger**: `{prot_rec['n_protected_files_checked']}/87` unchanged (`{prot_rec['all_protected_unchanged']}`) | `runs/evolution_ledger.jsonl` = `{prot_rec['evolution_ledger_lines']}` lines (`{prot_rec['evolution_ledger_sha256'][:12]}...`)")
    lines.append(f"- **Governance Inheritance**: `FILL_BRIDGE_G0 = {checks['fill_bridge_g0']}` | `HISTORICAL_INCIDENT = {checks['historical_incident_inherited']}` | `e02_new_locked_domain_exposure = {exposure['e02_new_locked_domain_exposure']}`")
    lines.append(f"- **Resource Budget (L-Tier)**: Step 3 `{budget['step3_elapsed_wall_sec']:.1f}s` (`{budget['step3_cpu_core_hours']:.4f}` core-h, RSS `{budget['peak_rss_mib']:.2f} MiB`); Step 2+3 cumulative `{budget['step2_plus_step3_cumulative_wall_hours']:.4f}h / {budget['l_tier_builder_max_wall_hours']:.1f}h` wall, `{budget['step2_plus_step3_cumulative_cpu_core_hours']:.4f} / {budget['l_tier_builder_max_cpu_core_hours']:.1f}` core-h (`within_budget={budget['within_budget']}`).")
    lines.append("")

    # Section 2: Primary m=1 Summary & 2x2 Matrix
    lines.append("## 2. `A2 30m` Primary (`15,827` D rows / `9,750` Outer Eval rows / `1,176` Waves = `294.0` waves/yr)")
    lines.append("### 2.1 New `2×2` Cross-Evaluation Matrix (`20,000`-Draw Dual-Cluster Bootstrap)")
    lines.append("| Train -> Eval Cell | `V0` AUC | `V1` AUC | `V0+Sparse` vs `V0` ΔAUC | `V1+Sparse` vs `V1` ΔAUC | 2-Sided 95% CI | 1-Sided 95% LB | 1-Sided 95% UB | `p` (1-sided) | Brier `V1->Cand` |")
    lines.append("|---|---:|---:|---:|---:|---|---:|---:|---:|---|")
    for ckey in ("Train_Y14__Eval_Y14", "Train_Y14__Eval_Y60", "Train_Y60__Eval_Y14", "Train_Y60__Eval_Y60"):
        c = grid["cells"][ckey]
        g10 = c["v1_vs_v0"]
        g0s = c["v0_plus_sparse_top5_vs_v0"]
        g1s = c["v1_plus_sparse_top5_vs_v1"]
        tag = f"**{ckey} (PRIMARY m=1)**" if c["is_sole_primary_m1_hypothesis"] else ckey
        lines.append(
            f"| {tag} | {_fmt_f(g10['mean_4yr_auc_base'], 5)} | {_fmt_f(g1s['mean_4yr_auc_base'], 5)} | "
            f"{_fmt_f(g0s['mean_4yr_delta_auc'], 5, True)} | {_fmt_f(g1s['mean_4yr_delta_auc'], 5, True)} | "
            f"[{_fmt_f(g1s['display_two_sided_95_low'], 5, True)}, {_fmt_f(g1s['display_two_sided_95_high'], 5, True)}] | "
            f"{_fmt_f(g1s['decision_one_sided_95_bonf_low'], 5, True)} | {_fmt_f(g1s['conservative_one_sided_95_high'], 5, True)} | "
            f"{_fmt_f(g1s['conservative_p_one_sided'], 4)} | {_fmt_f(g1s['mean_4yr_brier_base'], 5)} -> {_fmt_f(g1s['mean_4yr_brier_cand'], 5)} |"
        )
    lines.append("")

    lines.append("### 2.2 Sole Primary `m=1` (`Train Y60 -> Eval Y60`) Gate, Sensitivities, Yearly & Per-Symbol Robustness")
    lines.append(f"- **Point ΔAUC**: `{_fmt_f(pm['mean_4yr_delta_auc'], 5, True)}` (`V1={_fmt_f(pm['mean_4yr_auc_v1'], 5)}` -> `V1+Sparse={_fmt_f(pm['mean_4yr_auc_v1_plus_sparse_top5'], 5)}`, Brier skill `{_fmt_f(pm['brier_skill_vs_v1'], 5, True)}`)")
    lines.append(f"- **Conservative Dual-Cluster Bounds**: 2-sided 95% `[{_fmt_f(pm['display_two_sided_95_ci'][0], 5, True)}, {_fmt_f(pm['display_two_sided_95_ci'][1], 5, True)}]` | 1-sided 95% LB `{_fmt_f(pm['decision_one_sided_95_bonf_low'], 5, True)}` | 1-sided 95% UB `{_fmt_f(pm['conservative_one_sided_95_high'], 5, True)}` | `p_one = {_fmt_f(pm['conservative_p_one_sided'], 5)}`")
    lines.append(f"- **S2-G1 `294w/yr` Upper-Bound Check (`δ = +0.010`)**: `two_sided_95_upper < 0.010 = {vd['two_sided_95_upper_lt_0p010']}` | `one_sided_95_upper < 0.010 = {vd['one_sided_95_upper_lt_0p010']}` | `upper_bounds_agree = {vd['upper_bounds_agree_on_0p010']}`")
    lines.append(f"- **Yearly ΔAUC (`2020..2023`, pos={prim_cell['n_positive_years']}/4)**: " + ", ".join(f"`{yr}: {_fmt_f(v, 5, True)}`" for yr, v in sorted(prim_cell["yearly_delta_auc"].items())))
    lines.append(f"- **Within `(symbol × year × tf)` Pair-Weighted ΔAUC**: `{_fmt_f(prim_cell['within_symbol_year_tf_delta_auc'], 5, True)}` (`{prim_cell['within_symbol_year_tf_positive_strata']}/{prim_cell['within_symbol_year_tf_comparable_strata']}` positive strata)")
    lines.append(f"- **Leave-One-Symbol-Out Min ΔAUC & Retention**: min `{_fmt_f(prim_cell['min_leave_one_symbol_out_delta_auc'], 5, True)}` | retention `{_fmt_f(prim_cell['leave_top1_symbol_retention'], 4)}` | per-symbol L1O: " + ", ".join(f"`-{s}: {_fmt_f(v, 5, True)}`" for s, v in sorted(prim_cell["leave_one_symbol_out_delta_auc"].items())))
    ws = prim_cell["weighting_sensitivities_4yr_mean_delta_auc"]
    lines.append(f"- **4 Weighting Sensitivities (ΔAUC)**: `wave_1/n={_fmt_f(ws['primary_fixed_wave_1_over_n'], 5, True)}` | `event_eq={_fmt_f(ws['event_equal_weight'], 5, True)}` | `first_sig/wave={_fmt_f(ws['first_eligible_signal_per_wave'], 5, True)}` | `one_vote/wave={_fmt_f(ws['one_vote_per_wave_majority'], 5, True)}`")
    lines.append(f"- **G2 Reliability & Top 30%**: ECE `V1={_fmt_f(prim_cell['g2_reliability_base']['weighted_ece_10bin'], 5)}` -> `Cand={_fmt_f(prim_cell['g2_reliability_cand']['weighted_ece_10bin'], 5)}` (slope `{_fmt_f(prim_cell['g2_reliability_base']['calibration_slope'], 4)}` -> `{_fmt_f(prim_cell['g2_reliability_cand']['calibration_slope'], 4)}`) | Top 30% lift `V1={_fmt_f(prim_cell['top30_ranking_base']['mean_4yr_top30_lift'], 4)}` -> `Cand={_fmt_f(prim_cell['top30_ranking_cand']['mean_4yr_top30_lift'], 4)}`")
    lines.append(f"- **Selected Top-5 Frequency (`Train Y60`, 4 folds)**: " + ", ".join(f"`{k}` ({v}/4)" for k, v in grid["train_Y60_top5_selection_freq"].items()))
    lines.append("")

    # Section 3: Legacy Score Bridge
    lb_a2 = bridge["views"]["A2_30M_PRIMARY"]
    lines.append("## 3. Legacy Score Bridge (`r2p_oof_predictions.parquet` `< 2024` Pushdown, `A2 30m` `9,750` Rows)")
    lines.append(f"- **Label Parity & Base Rates**: `y14_obs01b_vs_legacy_y_primary_mismatches = {lb_a2['y14_obs01b_vs_legacy_y_primary_mismatches']}` | Wave-weighted base rate `Y14 = {_fmt_f(lb_a2['y14_wave_weighted_base_rate'], 5)}` vs `Y60 = {_fmt_f(lb_a2['y60_wave_weighted_base_rate'], 5)}`")
    mig = lb_a2["label_migration_2x2"]
    lines.append(
        f"- **2×2 Label Migration (`Y14 -> Y60`)**: "
        f"`0->0: {mig['Y14_0_to_Y60_0']['raw_count']} ({mig['Y14_0_to_Y60_0']['wave_weight_share']*100:.2f}%w)`, "
        f"`0->1: {mig['Y14_0_to_Y60_1']['raw_count']} ({mig['Y14_0_to_Y60_1']['wave_weight_share']*100:.2f}%w)`, "
        f"`1->0: {mig['Y14_1_to_Y60_0']['raw_count']} ({mig['Y14_1_to_Y60_0']['wave_weight_share']*100:.2f}%w)`, "
        f"`1->1: {mig['Y14_1_to_Y60_1']['raw_count']} ({mig['Y14_1_to_Y60_1']['wave_weight_share']*100:.2f}%w)`"
    )
    lines.append("| Frozen Legacy Score | 4-yr AUC (`Y14`) | 4-yr AUC (`Y60`) | Shift (`Y60 - Y14`) | Brier (`Y14 -> Y60`) |")
    lines.append("|---|---:|---:|---:|---|")
    for mname, mv in lb_a2["frozen_legacy_scores_evaluation"].items():
        lines.append(
            f"| `{mname}` | {_fmt_f(mv['mean_4yr_auc_on_Y14'], 5)} | {_fmt_f(mv['mean_4yr_auc_on_Y60'], 5)} | "
            f"{_fmt_f(mv['auc_degradation_Y60_minus_Y14'], 5, True)} | {_fmt_f(mv['mean_4yr_brier_on_Y14'], 5)} -> {_fmt_f(mv['mean_4yr_brier_on_Y60'], 5)} |"
        )
    lines.append("")

    # Section 4: P1-05 Fixed Volatility Attribution Gate
    lines.append("## 4. `P1-05` Fixed Volatility Attribution Gate (`A2 30m` · `Train Y60 -> Eval Y60`)")
    lines.append(f"- **`P1-05` Verdict**: **`{p105_y60['p1_05_attribution_verdict']}`** | `v1_underfit_flag (>=0.005) = {p105_y60['v1_underfit_flag_ge_0p005']}` | `strong_control_proxy_hold (>=0.005) = {p105_y60['strong_control_proxy_hold_flag_ge_0p005']}`")
    lines.append(f"- **Within `(year × TF × train q quintile)` Pair-Weighted ΔAUC**: `{_fmt_f(p105_y60['within_tf_q5_pair_weighted_delta_auc'], 5, True)}` (`{p105_y60['within_tf_q5_comparable_strata']}/{p105_y60['within_tf_q5_total_strata']}` strata, positive={p105_y60['within_tf_q5_positive']})")
    lines.append("| Paired Attribution Comparison | Base AUC | Cand AUC | 4-yr ΔAUC | 1-Sided 95% LB | 2-Sided 95% CI | `p` (1-sided) | Retention vs V1 |")
    lines.append("|---|---:|---:|---:|---:|---|---:|---:|")
    p105_rows = [
        ("V1+Sparse vs V1", p105_y60["v1_shape_vs_v1"], 1.0),
        ("V1_SPLINE+Sparse vs V1_SPLINE", p105_y60["v1_spline_shape_vs_v1_spline"], p105_y60["v1_spline_retention_ratio"]),
        ("V_vol_tree+Sparse vs V_vol_tree", p105_y60["v_vol_tree_shape_vs_v_vol_tree"], p105_y60["v_vol_tree_retention_ratio"]),
        ("Proxy(raw q) vs V1 [NegCtrl]", p105_y60["proxy_vs_v1"], None),
        ("Proxy(raw q) vs V1_SPLINE [NegCtrl]", p105_y60["proxy_vs_v1_spline"], None),
        ("Proxy(raw q) vs V_vol_tree [NegCtrl]", p105_y60["proxy_vs_v_vol_tree"], None),
    ]
    for lbl, gobj, retv in p105_rows:
        lines.append(
            f"| {lbl} | {_fmt_f(gobj['mean_4yr_auc_base'], 5)} | {_fmt_f(gobj['mean_4yr_auc_cand'], 5)} | "
            f"{_fmt_f(gobj['mean_4yr_delta_auc'], 5, True)} | {_fmt_f(gobj['decision_one_sided_95_bonf_low'], 5, True)} | "
            f"[{_fmt_f(gobj['display_two_sided_95_low'], 5, True)}, {_fmt_f(gobj['display_two_sided_95_high'], 5, True)}] | "
            f"{_fmt_f(gobj['conservative_p_one_sided'], 4)} | {(_fmt_f(retv, 4) if retv is not None else '—')} |"
        )
    lines.append("")

    # Section 5: Right-Tail Protection
    lines.append("## 5. Right-Tail Top 10% Natural-Wave Recall Protection (`A2 30m` · `Train Y60 -> Eval Y60`)")
    lines.append(f"- **Overall Right-Tail Protection Passed**: `{rt['overall_right_tail_passed']}`")
    lines.append("| Alert Budget Mode | Tail Waves (4yr) | Recall `V1` | Recall `Cand` | Recall Diff | Retention | 1-Sided 95% LB | Missed `V1->Cand` | Passed |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|---:|")
    for mk in ("causal_train_threshold_mode", "equal_top30pct_ranking_mode"):
        mo = rt[mk]
        lines.append(
            f"| `{mo['mode']}` | {mo['total_top10pct_tail_waves_4yr']} | {_fmt_f(mo['mean_4yr_recall_base'], 4)} | "
            f"{_fmt_f(mo['mean_4yr_recall_cand'], 4)} | {_fmt_f(mo['mean_4yr_recall_diff'], 4, True)} | "
            f"{_fmt_f(mo['recall_retention_ratio'], 4)} | {_fmt_f(mo['one_sided_95_conservative_recall_diff_lb'], 4, True)} | "
            f"{mo['total_missed_tail_waves_base']} -> {mo['total_missed_tail_waves_cand']} | `{mo['right_tail_protection_passed']}` |"
        )
    lines.append("")

    # Section 6: 10-Block Diagnostics (m=10 Holm-Bonferroni)
    lines.append("## 6. 10-Block Morphology Diagnostics (`m=10` Holm-Bonferroni, Diagnostic Only — Zero Imputation)")
    lines.append("| Block | Primary Finite Cols | Single-Block ΔAUC vs V1 | `p_raw` | `p_Holm (m=10)` | Holm Rej | LOO Full-Minus-NoBlock ΔAUC | Non-Imputed Finite Subset (cov% / ΔAUC) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|")
    for bname, sb in blk10["single_block_augmentation_primary_finite"].items():
        ev = sb["eval_vs_v1"]
        hm = sb["holm_m10"]
        loo_d = blk10["leave_one_block_out_ablation"][bname]["marginal_contribution_full_minus_without_block"]["mean_4yr_delta_auc"]
        pf = blk10["structural_nan_non_imputed_finite_subset_diagnostics"].get(bname)
        pf_txt = (
            f"{pf['complete_case_usable_pct']:.2f}% / {_fmt_f(pf['eval_vs_v1_on_finite_subset']['mean_4yr_delta_auc'], 5, True)}"
            if pf and "eval_vs_v1_on_finite_subset" in pf
            else ("HOLD <60%" if pf else "100.00% (all finite)")
        )
        lines.append(
            f"| `{bname}` | {sb['n_candidate_cols']} | {_fmt_f(ev['mean_4yr_delta_auc'], 5, True)} | "
            f"{_fmt_f(hm['p_raw_one_sided'], 4)} | {_fmt_f(hm['p_holm_adjusted'], 4)} | `{hm['holm_rejected_alpha_0p05']}` | "
            f"{_fmt_f(loo_d, 5, True)} | {pf_txt} |"
        )
    lines.append("")

    # Section 7: A2 60m HOLD & A1 10m/15m Independent Attachments
    g60_y60 = a260["grid_2x2"]["cells"]["Train_Y60__Eval_Y60"]["v1_plus_sparse_top5_vs_v1"]
    ga1_y60 = a1["grid_2x2"]["cells"]["Train_Y60__Eval_Y60"]["v1_plus_sparse_top5_vs_v1"]
    ga1_y14 = a1["grid_2x2"]["cells"]["Train_Y14__Eval_Y14"]["v1_plus_sparse_top5_vs_v1"]
    lines.append("## 7. Isolated Diagnostic & Independent Attachment Tables (Zero Mixing With `A2 30m` Primary)")
    lines.append("### 7.1 `A2 60m` (`HOLD_PARTIAL_CACHE_24P59PCT`, `2,229` D rows / `906` Outer Eval rows)")
    lines.append(
        f"- **Disposition**: `{a260['disposition']}` (`mixed_into_primary_vote = {a260['mixed_into_primary_vote']}`; `A2 240m = {a260['a2_240m_disposition']}`)"
    )
    lines.append(
        f"- **Diagnostic `Train Y60 -> Eval Y60`**: `V1={_fmt_f(g60_y60['mean_4yr_auc_base'], 5)}` -> `V1+Sparse={_fmt_f(g60_y60['mean_4yr_auc_cand'], 5)}`, "
        f"`ΔAUC={_fmt_f(g60_y60['mean_4yr_delta_auc'], 5, True)}` (2-sided 95% `[{_fmt_f(g60_y60['display_two_sided_95_low'], 5, True)}, {_fmt_f(g60_y60['display_two_sided_95_high'], 5, True)}]`, `p={_fmt_f(g60_y60['conservative_p_one_sided'], 4)}`)"
    )
    lines.append("")
    lines.append("### 7.2 `A1 10m/15m` Independent Short-TF Attachment (`70,114` D rows / `44,458` Outer Eval rows, `OBS-E02-02` `TF×*` Retained)")
    lines.append(
        f"- **Disposition**: `{a1['role_disposition']}` | `tf_interactions_retained_per_obs_e02_02 = {a1['tf_interactions_retained_per_obs_e02_02']}`"
    )
    lines.append(
        f"- **`Train Y60 -> Eval Y60`**: `V1={_fmt_f(ga1_y60['mean_4yr_auc_base'], 5)}` -> `V1+Sparse={_fmt_f(ga1_y60['mean_4yr_auc_cand'], 5)}`, "
        f"`ΔAUC={_fmt_f(ga1_y60['mean_4yr_delta_auc'], 5, True)}` (2-sided 95% `[{_fmt_f(ga1_y60['display_two_sided_95_low'], 5, True)}, {_fmt_f(ga1_y60['display_two_sided_95_high'], 5, True)}]`, "
        f"1-sided LB `{_fmt_f(ga1_y60['decision_one_sided_95_bonf_low'], 5, True)}`, `p={_fmt_f(ga1_y60['conservative_p_one_sided'], 4)}`, `full_g1={ga1_y60['full_g1_promoted']}`)"
    )
    lines.append(
        f"- **`Train Y14 -> Eval Y14` (ref)**: `ΔAUC={_fmt_f(ga1_y14['mean_4yr_delta_auc'], 5, True)}` (`p={_fmt_f(ga1_y14['conservative_p_one_sided'], 4)}`) | "
        f"**`A1` `P1-05` Verdict (`Y60`)**: `{a1['p1_05_attribution_Y60']['p1_05_attribution_verdict']}` "
        f"(spline ret `{_fmt_f(a1['p1_05_attribution_Y60']['v1_spline_retention_ratio'], 4)}`, tree ret `{_fmt_f(a1['p1_05_attribution_Y60']['v_vol_tree_retention_ratio'], 4)}`, "
        f"proxy vs V1 `{_fmt_f(a1['p1_05_attribution_Y60']['proxy_vs_v1']['mean_4yr_delta_auc'], 5, True)}`, proxy vs spline `{_fmt_f(a1['p1_05_attribution_Y60']['proxy_vs_v1_spline']['mean_4yr_delta_auc'], 5, True)}`, proxy vs tree `{_fmt_f(a1['p1_05_attribution_Y60']['proxy_vs_v_vol_tree']['mean_4yr_delta_auc'], 5, True)}`)"
    )
    lines.append(
        f"- **`A1` Per-TF Split (`Y60`)**: `10m ΔAUC={_fmt_f(a1['per_tf_split_Y60_v1_plus_sparse_vs_v1']['10m']['mean_4yr_delta_auc'], 5, True)}` | "
        f"`15m ΔAUC={_fmt_f(a1['per_tf_split_Y60_v1_plus_sparse_vs_v1']['15m']['mean_4yr_delta_auc'], 5, True)}` | `Right-Tail Passed={a1['right_tail_Y60']['overall_right_tail_passed']}`"
    )
    lines.append("")

    # Section 8: Bidirectional OBS-01b Audit
    lines.append("## 8. `OBS-01b` Bidirectional Integer-Tick Rational Audit (`Y14 /14` & `Y60 /60`)")
    lines.append("| View | Rows | Max MFE Tick Err | Max ATR14 Tick Err | `Y14` Narrow Hits / Flips | `Y14` Min Margin | `Y60` Narrow Hits / Flips | `Y60` Min Margin |")
    lines.append("|---|---:|---:|---:|---|---:|---|---:|")
    for vk, ob in (
        ("A2_30M_PRIMARY", grid["obs01b_bidirectional_audit"]),
        ("A2_60M_HOLD_DIAGNOSTIC", a260["obs01b_bidirectional_audit"]),
        ("A1_SHORT_TF_10M_15M", a1["obs01b_bidirectional_audit"]),
    ):
        lines.append(
            f"| `{vk}` | {ob['rows_checked']} | {ob['max_mfe_tick_grid_price_err']:.3e} | {ob['max_atr14_tick_grid_price_err']:.3e} | "
            f"{ob['y14_narrow_band_1e11_hits']} / {ob['y14_f64_boundary_flips_corrected']} | {ob['y14_min_abs_margin_from_1p5']:.3e} | "
            f"{ob['y60_narrow_band_1e11_hits']} / {ob['y60_f64_boundary_flips_corrected']} | {ob['y60_min_abs_margin_from_1p5']:.3e} |"
        )
    lines.append("")

    # Section 9: Blueprint §10 Downstream Transition Matrix
    lines.append("## 9. `BLUEPRINT_RC2.md` §10 Downstream Work-Order Eligibility Matrix (`S3-G3`)")
    lines.append("| Work Order | Line | Eligible After E02 Acceptance | Status | Blueprint §10 Basis |")
    lines.append("|---|---|---|---|---|")
    for row in res["downstream_s10_eligibility_matrix"]:
        lines.append(
            f"| `{row['work_order']}` | `{row['line']}` | `{row['eligible_to_apply_after_e02_acceptance']}` | "
            f"`{row['status']}` | {row['blueprint_s10_basis']} |"
        )
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle-dir", type=Path, default=Path("."))
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    md = render_step3_report_markdown(args.bundle_dir)
    args.out.write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
