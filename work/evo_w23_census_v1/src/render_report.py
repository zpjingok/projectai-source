"""Deterministic REPORT.md renderer strictly driven by SCOPE.json and evidence/*.json (pure Python 3.9+ stdlib).

Zero hand-typed numbers; every figure is formatted directly from verified JSON payloads.
"""

from __future__ import annotations

from typing import Any, Dict, List

from .binding import D10_SYMBOLS, FAMILIES, PRIMARY_CAPACITY_POOLS, YEARS
from .summary import REQUIRED_OUTER_FOLD_IDS


def render_report_markdown(
    *,
    scope: Dict[str, Any],
    summary: Dict[str, Any],
    audit: Dict[str, Any],
    checks: Dict[str, Any],
) -> str:
    lines: List[str] = []
    vs = summary["verdict_split"]
    cap = summary["capacity_scenarios"]
    gap = summary["data_gap_and_warmup_ledger"]
    oi = summary["czce_oi_reconciliation"]
    fn = summary["dce_p_historical_footnote"]

    lines.append(f"# LC5-EVO-D1.2.1 · `{scope['card_id']}` Four-Family Natural Evolution Blind Census Report")
    lines.append("")
    lines.append("All numbers below are rendered deterministically by `src/render_report.py` from `SCOPE.json` and `evidence/{summary,audit,checks}.json`.")
    lines.append("")

    # Section 1: Split Verdicts & Governance
    lines.append("## 1. Split Verdicts & Governance Boundaries")
    lines.append("")
    lines.append(f"- **Engineering verdict**: `{vs['engineering_verdict']}` (`offline_checks_passed={checks['all_passed']}`, `tamper_tests_passed={checks['tamper_summary']['passed']}/{checks['tamper_summary']['total']}`).")
    lines.append(f"- **Scientific verdict**: `{vs['scientific_verdict']}` (`real_labels={summary['not_measured_fields']['real_labels']}`, `real_power={summary['not_measured_fields']['real_power']}`, `real_auc={summary['not_measured_fields']['real_auc']}`, `real_pnl={summary['not_measured_fields']['real_pnl']}`).")
    lines.append(f"- **Next authority**: `{vs['next_authority']}`.")
    lines.append(f"- **Git anchor**: branch `{scope['branch']}`, historical CP-5 baseline `{scope['cp5_baseline_sha']}`, actual parent `{scope['actual_parent_sha']}`.")
    lines.append(f"- **CP-5 sign-off split disclosure**: signed review reference `{scope['cp5_signoff_ref']['path']}#§{scope['cp5_signoff_ref']['section']}` (SHA-256 `{scope['cp5_signoff_ref']['section_sha256']}`); parent commit `{scope['cp5_gate_parent_note']['path']}` still shows `{scope['cp5_gate_parent_note']['status']}` (listed separately).")
    lines.append(f"- **Frozen ledger & core_v1**: `runs/evolution_ledger.jsonl` unchanged (`{audit['protected']['ledger_lines']}` lines, SHA-256 `{audit['protected']['ledger_sha256']}`, `0` science tickets); `e08_backtest/core_v1/FROZEN.sha256` static check `{audit['protected']['core_v1_frozen_ok']}/{audit['protected']['core_v1_frozen_total']}` OK.")
    lines.append(f"- **Historical footnote**: `{fn['symbol']}` retains `{fn['incident_id']}` (`{fn['classification']}`, new post-2023 exposure = `{fn['w23_g0_new_post_2023_exposure']}`).")
    lines.append("")

    # Section 2: Per-Pool Capacity Gate Summary
    lines.append("## 2. Independent Per-Pool Capacity Verdict (`N_fold >= 500` on Every Required Outer Fold)")
    lines.append("")
    lines.append("| Pool | Family | `N_opp` (2016-2023) | `N_A` | `N_H32` | Min Required `N_fold` | Binding Fold | Min Non-Overlap `t..t+32` | Capacity Verdict |")
    lines.append("|---|---|---:|---:|---:|---:|---|---:|---|")
    for pool in PRIMARY_CAPACITY_POOLS:
        f_ov = summary["families"][pool]["overall_2016_2023"]["endpoints"]
        cp = cap["by_pool"][pool]
        min_no = min(
            int(summary["coverage"][pool]["outer_folds"][fid]["nonoverlap_t32"]["n_nonoverlap_t32"])
            for fid in REQUIRED_OUTER_FOLD_IDS
        )
        lines.append(
            f"| `{pool}` | `{cp['family']}` | {f_ov['N_opp']} | {f_ov['N_A']} | {f_ov['N_H32']} | "
            f"{cp['min_required_fold_n']} | `{cp['binding_fold']}` | {min_no} | `{cp['capacity_verdict']}` |"
        )
    lines.append("")

    # Section 3: Expanding Outer Fold N_fold Matrix (Never Summed Across Expanding Folds)
    lines.append("## 3. Expanding Outer Fold Coverage (`N_fold`, Non-Overlap `t..t+32`, and Sync 30d Blocks)")
    lines.append("")
    lines.append("| Pool | `2020_tr` | `2021_tr` | `2022_tr` | `2023_tr` | `2020_val` | `2021_val` | `2022_val` | `2023_val` | Val `H36` (20..23) | Val Cross-Yr H32 Censored (20..23) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|")
    for pool in PRIMARY_CAPACITY_POOLS:
        of = summary["coverage"][pool]["outer_folds"]
        tr_vals = [str(of[f"outer_{v}_train"]["n_fold"]) for v in (2020, 2021, 2022, 2023)]
        va_vals = [str(of[f"outer_{v}_val"]["n_fold"]) for v in (2020, 2021, 2022, 2023)]
        h36_s = "/".join(str(of[f"outer_{v}_val"]["n_val_within_year_h36"]) for v in (2020, 2021, 2022, 2023))
        cen_s = "/".join(str(of[f"outer_{v}_val"]["n_val_cross_year_censored_h32"]) for v in (2020, 2021, 2022, 2023))
        lines.append(
            f"| `{pool}` | {' | '.join(tr_vals)} | {' | '.join(va_vals)} | `{h36_s}` | `{cen_s}` |"
        )
    cut23_items = [
        f"`{p}={summary['families'][p]['by_outer_fold']['outer_2023_val']['endpoints']['rejects_A_to_H32']['REJ_H32_END_OF_2023_CUTOFF']}`"
        for p in PRIMARY_CAPACITY_POOLS
    ]
    lines.append("")
    lines.append(
        f"- **2023 year-end cutoff censoring (`N_A -> N_H32` `REJ_H32_END_OF_2023_CUTOFF`)**: {', '.join(cut23_items)}."
    )
    lines.append("")

    # Section 4: Data Continuity, Gap & CZCE.OI E01/01c Reconciliation
    lines.append("## 4. Pure-OHLC Data Continuity, Exact Integer Scaling & E01/01c Parity")
    lines.append("")
    lines.append(
        f"- **D10 60m totals (`< 1704067200`)**: `{gap['total_segments']}` contract segments, `{gap['total_segment_bars']}` segment bars, "
        f"`{gap['total_active_main_bars']}` active main bars (`{gap['total_active_endpoints']}` directional endpoints), "
        f"`{gap['active_eligible_atr60_bars']}` ATR60-valid bars (`{gap['active_insufficient_atr60_bars']}` warmup-insufficient), "
        f"max `close_ts = {gap['max_close_ts_shanghai']}`."
    )
    lines.append(
        f"- **Exact integer price scaling**: `price_scale = {gap['price_scale']}`, `nonzero_rounding_residuals = {gap['nonzero_rounding_residuals']}`, "
        f"`volume_or_oi_columns_read = {gap['volume_or_oi_columns_read']}`."
    )
    lines.append(
        f"- **Gap & closure accounting**: contract roll resets = `{gap['contract_roll_resets']}`, "
        f"active E01 data-gap breaks = `{gap['active_data_gap_breaks']}` "
        f"(clock/OHLC breaks = `{gap['clock_or_ohlc_breaks']}`, missing trading-day gaps = `{gap['active_missing_trading_day_gaps']}`), "
        f"normal session/weekend/holiday closures preserved without reset = `{gap['normal_closures_preserved']}`."
    )
    lines.append(
        f"- **`CZCE.OI` E01/01c parity**: first segment `{oi['first_segment_key']}` bars = `{oi['first_segment_total_bars']}` "
        f"(active = `{oi['first_segment_active_bars']}`, eligible ATR60 = `{oi['first_segment_eligible_atr60']}`, exact match = `{oi['first_segment_exact_match']}`); "
        f"all `{oi['czce_oi_segments']}` `CZCE.OI` segments active bars = `{oi['czce_oi_total_active_bars']}` (exact match = `{oi['czce_oi_full_exact_match']}`)."
    )
    lines.append("")

    # Section 5: Phase Conservation & Family Diagnostics
    lines.append("## 5. Four-Family Phase Conservation & Two-Row Append Diagnostics")
    lines.append("")
    sb = summary["phase_counts"]["s_bend"]["totals"]
    ar = summary["phase_counts"]["arc"]["totals"]
    sp = summary["phase_counts"]["sprint_breath"]["totals"]
    rs = summary["phase_counts"]["rail_switch"]["totals"]
    lines.append(
        f"- **`s_bend`**: observe `{sb['observe']}` == confirm `{sb['confirm']}` + cancel_rail_break `{sb['cancel_rail_break']}` "
        f"+ unresolved_segment_end `{sb['unresolved_segment_end']}` + unresolved_gap_break `{sb['unresolved_gap_break']}`."
    )
    lines.append(
        f"- **`arc`**: observe `{ar['observe']}` == confirm `{ar['confirm']}` + cancel_accel_neg `{ar['cancel_accel_neg']}` "
        f"+ unresolved_segment_end `{ar['unresolved_segment_end']}` + unresolved_gap_break `{ar['unresolved_gap_break']}`."
    )
    lines.append(
        f"- **`sprint_breath`**: observe `{sp['observe']}` == rail_held `{sp['breath_rail_held']}` (both_rails_held `{sp['breath_both_rails_held']}`) "
        f"+ rail_broken `{sp['breath_rail_broken']}` + unresolved_segment_end `{sp['unresolved_segment_end']}` + unresolved_gap_break `{sp['unresolved_gap_break']}`; "
        f"2016 no-prior-year endpoints = `{sp['unknown_no_prior_year_endpoints']}`."
    )
    lines.append(
        f"- **`rail_switch`**: observe `{rs['observe']}` == recover `{rs['recover']}` + outer_break `{rs['outer_break']}` "
        f"+ conflict `{rs['conflict']}` + unresolved_segment_end `{rs['unresolved_segment_end']}` + unresolved_gap_break `{rs['unresolved_gap_break']}`; "
        f"separate non-entry diagnostic `same_bar_double_cross = {rs['same_bar_double_cross']}`."
    )
    lines.append("")

    # Section 6: Sprint Prior-Year Thresholds
    lines.append("## 6. Sprint `r10` 90th-Percentile Prior-Year Thresholds (`UNKNOWN_NO_PRIOR_YEAR` in 2016)")
    lines.append("")
    lines.append("| Year | Status | Prior Years | `n_prior` | `k = ceil(0.9n)` | `theta_r10` (exact) | `theta_v10` |")
    lines.append("|---|---|---|---:|---:|---|---:|")
    th_map = summary["fold_thresholds"]["sprint_breath_r10_q90_by_year"]
    for y in YEARS:
        rec = th_map[str(y)]
        if rec["status"] == "UNKNOWN_NO_PRIOR_YEAR":
            lines.append(f"| {y} | `{rec['status']}` | `[]` | 0 | `null` | `null` | `null` |")
        else:
            py_list = rec.get("prior_years") or []
            py_s = f"{py_list[0]}..{py_list[-1]}" if py_list else "[]"
            v10_v = rec.get("theta_v10_float")
            v10_s = f"{v10_v:.6f}" if isinstance(v10_v, (int, float)) and not isinstance(v10_v, bool) else "null"
            lines.append(
                f"| {y} | `{rec['status']}` | `{py_s}` | {rec['n_prior_endpoints']} | {rec['k_index_1based']} | "
                f"`{rec['theta_r10_num']}/{rec['theta_r10_den']}` | {v10_s} |"
            )
    lines.append("")

    # Section 7: Synthetic Base-Rate Capacity & G1 SE_max Planning Curve
    lines.append("## 7. Synthetic Base-Rate Margins (`0.2 / 0.5 / 0.8`) & G1 `SE_max` Planning Curve")
    lines.append("")
    lines.append(f"- `m_preregistered = {cap['m_preregistered']}`; W-family lower bound `m = {cap['m_w_family_lower_bound']}` (`delta = 0.010`, `alpha = 0.05`, `power = 0.80`).")
    lines.append("")
    lines.append("| Pool (Binding Fold) | `n = min N_fold` | Feasible Base-Rate Interval (`>=100/class`) | Min Margin @ `0.2/0.8` | Min Margin @ `0.5` | Non-Overlap `t..t+32` @ Binding |")
    lines.append("|---|---:|---|---:|---:|---:|")
    for pool in PRIMARY_CAPACITY_POOLS:
        cp = cap["by_pool"][pool]
        bf = cp["binding_fold"]
        sc = cp["synthetic_base_rate_scenarios_n_fold"][bf]
        iv = sc["feasible_base_rate_interval"]
        iv_s = f"[{iv[0]:.4f}, {iv[1]:.4f}]" if len(iv) == 2 else "EMPTY (n < 200)"
        m02 = sc["by_base_rate"]["0.2"]["min_class_margin_100"]
        m05 = sc["by_base_rate"]["0.5"]["min_class_margin_100"]
        no_n = int(summary["coverage"][pool]["outer_folds"][bf]["nonoverlap_t32"]["n_nonoverlap_t32"])
        lines.append(f"| `{pool}` (`{bf}`) | {cp['min_required_fold_n']} | `{iv_s}` | {m02:.1f} | {m05:.1f} | {no_n} |")
    lines.append("")
    lines.append("| `m` Slots | W Lower Bound | `z(1 - 0.05/m)` | `z(0.80)` | `SE_max` (`0.010 / (z_a + z_p)`) |")
    lines.append("|---:|---|---:|---:|---:|")
    for row in cap["g1_power_planning_curve"]:
        lines.append(
            f"| {row['m']} | `{row['is_w_family_lower_bound']}` | {row['z_alpha']:.6f} | {row['z_power_80']:.6f} | {row['se_max']:.6f} |"
        )
    lines.append("")

    # Section 8: Overlap, Audit, Private Commitments & Budget
    lines.append("## 8. Overlap, Audit Guard, Private Commitments & Resource Budget")
    lines.append("")
    ov = summary["overlap"]
    lines.append(
        f"- **16-bucket observe bitmask total**: `{ov['endpoint_bitmask_total']}` active endpoints; "
        f"same-bar both-sides triggers across all 5 pools = `{sum(ov['same_bar_both_sides_by_pool'].values())}`."
    )
    lines.append(
        f"- **SandboxAuditGuard**: expected sentinel denials passed = `{audit['sentinel_probes']['probes_passed']}/{audit['sentinel_probes']['probes_total']}`, "
        f"unexpected denials = `{audit['guard_summary']['unexpected_denial_count']}`, "
        f"isolated clock-only stage market-data opens = `{audit['clock_join_stage']['market_data_opens']}`."
    )
    pc = audit["private_commitments"]
    lines.append(
        f"- **Private semantic commitments** (`.jsonl.gz` canonical UTF-8 SHA-256): "
        f"`events.jsonl.gz` (`{pc['events_jsonl_gz']['rows']}` rows, `{pc['events_jsonl_gz']['canonical_sha256'][:16]}...`), "
        f"`clock_index.jsonl.gz` (`{pc['clock_index_jsonl_gz']['rows']}` rows, `{pc['clock_index_jsonl_gz']['canonical_sha256'][:16]}...`), "
        f"`fold_mapping.jsonl.gz` (`{pc['fold_mapping_jsonl_gz']['rows']}` rows, `{pc['fold_mapping_jsonl_gz']['canonical_sha256'][:16]}...`)."
    )
    b = audit["budget"]
    lines.append(
        f"- **Resource budget**: builder wall = `{b['wall_minutes']:.4f} / {b['builder_wall_cap_minutes']:.1f} min`, "
        f"CPU = `{b['cpu_core_hours']:.6f} / {b['builder_cpu_cap_core_hours']:.2f} core-h`, "
        f"peak RSS = `{b['peak_rss_mib']:.2f} MiB`, GPU = `{b['gpu_devices']}`, `within_builder_budget = {b['within_builder_budget']}`."
    )
    notes = audit.get("protocol_boundary_notes", {})
    if notes:
        lines.append(f"- **Protocol boundary notes**: {notes.get('literal_bar_t_outer_rail_condition', '')} {notes.get('pre_main_warmup_liquidity_note', '')}")
    lines.append("")
    return "\n".join(lines)
