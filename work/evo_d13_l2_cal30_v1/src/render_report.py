"""Pure-stdlib 100% deterministic REPORT.md renderer for D13-L2-CAL30-01."""

from __future__ import annotations

from typing import Any, Dict, List

from .binding import BASE_RATE_STRESS_ENV_IDS, FORMAL_ENV_IDS, OUTER_VAL_YEARS


def render_report_markdown(
    *,
    scope: Dict[str, Any],
    summary: Dict[str, Any],
    checks: Dict[str, Any],
    audit: Dict[str, Any],
    stage_a: Dict[str, Any],
    timing: Dict[str, Any],
    injection: Dict[str, Any],
    wilson: Dict[str, Any],
    cluster_attr: Dict[str, Any],
    waterfall: Dict[str, Any],
    confirmation: Dict[str, Any],
    exposure: Dict[str, Any],
) -> str:
    lines: List[str] = []
    lines.append(f"# {scope['work_order']} ({scope['stage']}) Synthetic Calibration Report")
    lines.append("")
    lines.append("## 1. Verdicts & Scientific Isolation")
    lines.append("")
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    lines.append(f"| Work Order | `{scope['work_order']}` (`{scope['version']}`) |")
    lines.append(f"| Branch / Required Parent | `{scope['branch']}` / `{scope['required_parent_sha'][:12]}` |")
    lines.append(f"| Engineering Verdict | `{summary['engineering_result']}` |")
    lines.append(f"| Stage A (`R1-R6`) Closeout Verdict | `{summary['stage_a_step1b_r1_r6_closeout']}` |")
    lines.append(f"| Calibration Verdict | `{summary['calibration_result']}` (selected sync: `{summary['selected_sync_scheme']}`) |")
    lines.append(f"| Real Y / Scientific Tickets | `{summary['real_y']}` / `{summary['scientific_tickets']}` (`REAL_AUC=NOT_MEASURED`, `REAL_POWER=NOT_MEASURED`, `REAL_PNL=NOT_MEASURED`) |")
    lines.append(f"| Evolution Ledger Lines | `{summary['evolution_ledger_lines']}` |")
    lines.append(f"| Downstream Gates | `STEP_3={scope['downstream_gates']['step_3']}`, `W23_P1={scope['downstream_gates']['w23_p1']}`, `W23_P2={scope['downstream_gates']['w23_p2']}`, `NEXT={scope['downstream_gates']['next']}` |")
    lines.append("")

    lines.append("## 2. Stage A: Upstream `Step 1B` (`R1–R6`) Closeout Gate")
    lines.append("")
    r1 = stage_a["r1_frozen_cross_fold_identifiability"]
    lines.append("### R1 Frozen Train-to-Val Cross-Fold Residual Identifiability")
    lines.append("")
    lines.append("| Fold | n_val | L2-01 Rank (NonConst) | L2-01 Active (%) | L2-02 Rank (NonConst) | L2-02 Active (%) |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for yr in OUTER_VAL_YEARS:
        fk = f"val_{yr}"
        row = r1["outer_folds_frozen_projection"][fk]
        s1 = row["slots"]["L2-01"]
        s2 = row["slots"]["L2-02"]
        lines.append(
            f"| `{fk}` | {row['n_rows']} | {s1['residual_rank']} ({s1['nonconstant_residual_columns']}) | "
            f"{s1['order_active_endpoints']} ({100.0 * s1['order_active_share']:.2f}%) | "
            f"{s2['residual_rank']} ({s2['nonconstant_residual_columns']}) | "
            f"{s2['order_active_endpoints']} ({100.0 * s2['order_active_share']:.2f}%) |"
        )
    lines.append("")

    r45 = stage_a["r4_r5_clean_fold_sets_and_wave_weights"]
    lines.append("### R4 & R5 Clean Per-Fold Scoring Sets & Independent Wave Weights")
    lines.append("")
    lines.append(
        f"- Outer 2020–2023 `L4_COMMON_AGE4` raw = `{r45['outer_4y_intersection']['raw_l4_common']}`, "
        f"`H8` clean (no carry-in) = `{r45['outer_4y_intersection']['h8_clean_no_carryin']}`, "
        f"`H12` clean primary (`CLEAN_H12_PURGED`) = `{r45['outer_4y_intersection']['h12_clean_purged']}`"
    )
    lines.append("")
    lines.append("| Fold | Clean n | Unique Waves | Sym x 5d G | Sync 5d G | Train Prefix n | Train Waves |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for yr in (2018, 2019, 2020, 2021, 2022, 2023):
        fk = f"val_{yr}"
        fr = r45["by_val_year"][fk]
        lines.append(
            f"| `{fk}` | {fr['val_n']} | {fr['val_unique_waves']} | {fr['val_sym_5d_G']} | {fr['val_sync_5d_G']} | "
            f"{fr['train_prefix_n']} | {fr['train_prefix_unique_waves']} |"
        )
    lines.append("")

    r2 = stage_a["r2_right_censored_four_state"]
    r6 = stage_a["r6_slot_overlap_and_subspace"]
    lines.append(
        f"- `R2` spec frozen: `{r2['spec_name']}` (T01/T03/T07 max recompute diff = `{r2['max_recompute_abs_diff']:.3e}`). "
        f"`R6` outer joint 8-col residual rank = `{r6['outer_4y']['joint_8col_residual_rank']}`, "
        f"`corr(T02_resid, T06_resid) = {r6['outer_4y']['corr_t02_t06_resid']:.4f}`, "
        f"bilateral conditional ranks `L2-01|L2-02 = {r6['outer_4y']['rank_l2_01_given_l2_02']}`, "
        f"`L2-02|L2-01 = {r6['outer_4y']['rank_l2_02_given_l2_01']}`."
    )
    lines.append("")

    lines.append("## 3. Stage B (Bootstrap Parity), Stage C (DGP Injection) & Stage D (Timing Preflight)")
    lines.append("")
    bp = timing["stage_b_bootstrap_parity"]
    td = timing["stage_d_dev50_timing"]
    lines.append(
        f"- Stage B (`{bp['dev_reps']}` reps, `B_bf={bp['bruteforce_B']}` vs `B_fast={bp['fast_B']}`): "
        f"median `|dp| = {bp['median_abs_p_diff']:.6f}` (`<= 0.005`), median `|dLCB| = {bp['median_abs_lcb_diff']:.6f}` (`<= 0.0005`), "
        f"decision agreement = `{100.0 * bp['decision_agreement']:.2f}%` (`>= 98.5%`), passed = `{bp['passed']}`."
    )
    lines.append(
        f"- Stage C DGP validation (`N_val = {injection['validation_replicates_per_env']}`/env): "
        f"max `|delta_hat - target| = {injection['max_abs_injection_error']:.6f}` (`<= 0.001`), all_passed = `{injection['all_passed']}`."
    )
    lines.append(
        f"- Stage D (`50` full reps): mean wall/rep = `{td['mean_wall_sec_per_rep']:.4f}s`, "
        f"extrapolated `{td['base_total_replicates']}` reps wall = `{td['extrapolated_wall_hours']:.3f}h` (`<= 9.6h`), "
        f"CPU core-hours = `{td['extrapolated_cpu_core_hours']:.3f}` (`<= 57.6`), peak RSS = `{td['peak_rss_gib']:.3f} GiB`."
    )
    lines.append("")

    lines.append("## 4. Formal 25-Environment Matrix (`FORMAL`, `N = 2,000`/env, `calendar_5d` Primary)")
    lines.append("")
    lines.append("| Env | Category | FWER / FP | Coverage | S1 Nom / G1 | S2 Nom / G1 | Mean Eff S1 / S2 | 5d Verdict | 10d Verdict |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---|---|")
    f5 = wilson["formal_by_scheme"]["calendar_5d"]
    f10 = wilson["formal_by_scheme"]["calendar_10d"]
    for eid in FORMAL_ENV_IDS:
        m5 = f5[eid]
        m10 = f10[eid]
        fp_k = m5["slot2_nominal_reject_count"] if m5["fwer_mode"] == "SLOT2_ONLY" else m5["family_nominal_reject_count"]
        cov_str = str(m5["coverage_min_arm_count"]) if m5["check_coverage"] else "NA"
        es1 = m5["bias_stats"]["s1_eff"]["mean"]
        es2 = m5["bias_stats"]["s2_eff"]["mean"]
        lines.append(
            f"| `{eid}` | `{m5['category']}` | {fp_k} | {cov_str} | "
            f"{m5['slot1_nominal_reject_count']} / {m5['slot1_full_g1_promote_count']} | "
            f"{m5['slot2_nominal_reject_count']} / {m5['slot2_full_g1_promote_count']} | "
            f"{es1:+.4f} / {es2:+.4f} | `{m5['eval']['env_verdict']}` | `{m10['eval']['env_verdict']}` |"
        )
    lines.append("")

    lines.append("## 5. Independent Confirmation, Base-Rate Stress & Cluster Variance Attribution")
    lines.append("")
    sel = summary["selected_sync_scheme"] or "calendar_5d"
    c_prim = confirmation["confirm_primary_5d"]
    c_prim_pass = sum(1 for eid in FORMAL_ENV_IDS if c_prim[eid]["eval"]["env_verdict"] == "PASS")
    br20 = wilson["base_rate_stress_020"][sel]
    br50 = wilson["base_rate_stress_050"][sel]
    br20_pass = sum(1 for eid in BASE_RATE_STRESS_ENV_IDS if br20[eid]["eval"]["env_verdict"] == "PASS")
    br50_pass = sum(1 for eid in BASE_RATE_STRESS_ENV_IDS if br50[eid]["eval"]["env_verdict"] == "PASS")
    lines.append(f"- `CONFIRM_PRIMARY` (`calendar_5d`, `25 x 2,000 = 50,000` reps): `{c_prim_pass}` / `25` PASS.")
    lines.append(f"- `CONFIRM_FALLBACK_10D` triggered: `{confirmation['fallback_10d_triggered']}`.")
    lines.append(f"- `BASE_RATE_STRESS_020` (`{sel}`, `11 x 2,000 = 22,000` reps): `{br20_pass}` / `11` PASS.")
    lines.append(f"- `BASE_RATE_STRESS_050` (`{sel}`, `11 x 2,000 = 22,000` reps): `{br50_pass}` / `11` PASS.")
    lines.append(f"- `FormalLockStore` chain valid: `{confirmation['formal_lock_store']['chain_valid']}`, total locked slots = `{confirmation['formal_lock_store']['total_locked_slots']}`, head = `{confirmation['formal_lock_store']['head_entry_sha256'][:16]}`.")
    lines.append("")

    lines.append("### Cluster Variance Attribution (`FORMAL` `P02` & `N13` Representative)")
    lines.append("")
    lines.append("| Env | Wave SE | Sym-5d SE | Sync-5d SE | Sync-10d SE | Sync-30d SE | Binding Max-p Share (5d: Wave/Sym/Sync) |")
    lines.append("|---|---:|---:|---:|---:|---:|---|")
    for eid in ("N01", "N09", "N10", "N13", "P01", "P02", "P06"):
        ca = cluster_attr["formal_by_env"][eid]
        bs = ca["binding_max_p_share_5d"]
        lines.append(
            f"| `{eid}` | {ca['mean_se']['causal_wave']:.5f} | {ca['mean_se']['symbol_calendar_5d']:.5f} | "
            f"{ca['mean_se']['sync_calendar_5d']:.5f} | {ca['mean_se']['sync_calendar_10d']:.5f} | "
            f"{ca['mean_se']['sync_calendar_30d']:.5f} | "
            f"{100.0*bs['causal_wave']:.1f}% / {100.0*bs['symbol_calendar_5d']:.1f}% / {100.0*bs['sync_calendar_5d']:.1f}% |"
        )
    lines.append("")

    lines.append("## 6. G1 Gate Waterfall, L1 Equal-Weight & L4 Alarm Replay Diagnostics")
    lines.append("")
    p02_w = waterfall["formal_by_env"]["P02"]["slot1_sequential"]
    p02_diag = waterfall["formal_by_env"]["P02"]["mechanism_diagnostics"]
    lines.append(
        f"- `FORMAL P02` Slot `L2-01` sequential waterfall (`N=2000`): "
        f"Support={p02_w['G0_SUPPORT']}, Nominal={p02_w['G1_NOMINAL_IUT_HOLM_LCB']}, Delta={p02_w['G2_EFFECT_DELTA']}, "
        f"Brier={p02_w['G3_BRIER_NON_WORSENING']}, Yearly={p02_w['G4_YEARLY_DIRECTION']}, "
        f"Within={p02_w['G5_WITHIN_STRATUM']}, LOSO={p02_w['G6_LOSO_RETENTION']}."
    )
    lines.append(
        f"- `FORMAL P02` mechanism diagnostics: `L1_SUBOPP_EQUAL_WEIGHT` mean `dAUC(S1, M1_unord) = {p02_diag['l1_equal_weight_mean_dauc_s1_vs_unord']:+.5f}`; "
        f"`L4_ARM` (`q=0.20`, `H8` cooldown) mean paired lead (both-triggered subopps) = `{p02_diag['l4_arm_mean_lead_s1_vs_unord']:+.4f}` bars, "
        f"Platt fallback rate = `{100.0 * p02_diag['platt_fallback_rate']:.3f}%`."
    )
    lines.append("")

    lines.append("## 7. Mandatory Checks, Exposure & Resource Consumption")
    lines.append("")
    lines.append(f"- Mandatory checks passed: `{checks['passed_count']}` / `{checks['total_count']}` (`all_passed={checks['all_passed']}`)")
    lines.append(
        f"- Exposure audit: `real_y = {exposure['real_y_reads']}`, `market_data_reads = {exposure['direct_market_data_reads']}`, "
        f"`base30_private_ohlc_reads = {exposure['base30_private_ohlc_reads']}`, `post_2023_reads = {exposure['post_2023_reads']}`, "
        f"`guard_unexpected_denials = {audit['guard_access_audit']['unexpected_denials_count']}`."
    )
    lines.append(
        f"- Resource consumption (Tier L): wall = `{audit['budget']['wall_minutes']:.2f}` min, "
        f"CPU core-hours = `{audit['budget']['cpu_core_hours']:.3f}`, peak RSS = `{audit['budget']['peak_rss_gib']:.3f}` GiB, "
        f"`gpu_devices = 0`, `within_tier_l_caps = {audit['budget']['within_tier_l_caps']}`."
    )
    return "\n".join(lines) + "\n"
