"""Deterministic pure-stdlib REPORT.md renderer for D13-L2-CAL30-03-SCOPE V1.0."""

from __future__ import annotations

from typing import Any, Dict, List

from .constants import (
    ALL_SYNC_SCHEMES,
    CONFIRMATION_CELL_IDS,
    FOUR_ARM_NAMES,
    WORK_ORDER_ID,
)


def _fmt_pct(x: float) -> str:
    return f"{100.0 * float(x):.2f}%"


def _fmt_ci(ci: List[float]) -> str:
    return f"[{100.0 * float(ci[0]):.2f}%, {100.0 * float(ci[1]):.2f}%]"


def render_report_markdown(
    *,
    scope: Dict[str, Any],
    ev: Dict[str, Dict[str, Any]],
) -> str:
    summary = ev["summary"]
    up = ev["upstream_binding"]
    eq = ev["engine_equivalence"]
    p01 = ev["p01_independent_confirmation"]
    g0f = ev["g0_support_by_fold"]
    jc = ev["conditional_joint_counts"]
    ccov = ev["conditional_coverage"]
    cfp = ev["conditional_false_promotion"]
    cpow = ev["conditional_power"]
    cdr = ev["conditional_effect_drift"]
    lb = ev["long_block_sensitivity"]
    mde = ev["low_base_rate_mde_profile"]
    g2 = ev["g2_readiness"]
    wf = ev["gate_waterfall"]
    seed_i = ev["seed_set_intersection"]
    fl = ev["formal_lock_summary"]
    res = ev["resource_usage"]
    tt = ev["tamper_test_summary"]
    prot = ev["protected_snapshot"]
    exp = ev["exposure_summary"]
    ge = summary["gate_evaluation"]

    lines: List[str] = []
    lines.append(f"# {WORK_ORDER_ID} ({scope['version']}) — Step 3A Pure Entry-Ranking Scope Confirmation Report")
    lines.append("")
    lines.append("## 0. Verdict & Hard Boundary Locks")
    lines.append("")
    lines.append("| Key | Value |")
    lines.append("|---|---|")
    lines.append(f"| `WORK_ORDER` | `{WORK_ORDER_ID}` |")
    lines.append(f"| `BRANCH` / `REQUIRED_PARENT_SHA` | `{scope['branch']}` / `{scope['required_parent_sha']}` |")
    lines.append(f"| `PROTOCOL_HASH` | `{scope['protocol_hash']}` |")
    lines.append(f"| `SEED_NAMESPACE` | `{scope['seed_namespace']}` |")
    lines.append(f"| `ENGINEERING_RESULT` | `{summary['engineering_result']}` |")
    lines.append(f"| `CALIBRATION_RESULT` | **`{summary['calibration_result']}`** |")
    lines.append(f"| `CALIBRATION_SCOPE` | `{summary['calibration_scope']}` |")
    lines.append(f"| `CALIBRATION_PROTOCOL` | `{summary['calibration_protocol']}` |")
    lines.append(f"| `LOW_BASE_RATE_DELTA_POWER` | `{summary['low_base_rate_delta_power']}` |")
    lines.append(f"| `G2_FORMAL_CALIBRATION` | `{g2['flags']['G2_FORMAL_CALIBRATION']}` |")
    lines.append(f"| `G2_FORMAL_PROMOTION` | `{g2['flags']['G2_FORMAL_PROMOTION']}` |")
    lines.append(f"| `CAL30_V1` / `CAL30_V2` / `CLOSEOUT` | `{summary['history_and_downstream']['cal30_v1']}` / `{summary['history_and_downstream']['cal30_v2']}` / `{summary['history_and_downstream']['closeout']}` |")
    lines.append(f"| `REAL_Y` / `SCIENTIFIC_TICKETS` | `{summary['real_y']}` / `{summary['scientific_tickets']}` |")
    lines.append(f"| `STEP_3A` / `STEP_3B` / `NEXT` | `{summary['history_and_downstream']['step_3a']}` / `{summary['history_and_downstream']['step_3b']}` / `{summary['history_and_downstream']['next']}` |")
    lines.append(f"| `FORMAL_SLOTS` / `TOTAL_REPLICATES` | `{fl['total_locked_slots']}` / `{fl['total_locked_replicates']}` |")
    lines.append(f"| `FORMAL_LOCK_HEAD_SHA256` | `{fl['head_entry_sha256']}` |")
    lines.append("")

    lines.append("## 1. Stage A Upstream Binding, Engine Equivalence & Guard Isolation")
    lines.append("")
    lines.append(f"- Upstream files verified: `{len(up['upstream_file_hashes'])}` / POOL30 Parquets verified: `{up['upstream_table_count']}` (`outer_clean_events={up['pool30_stage_a_summary']['outer_clean_events']}`, `outer_unique_waves={up['pool30_stage_a_summary']['outer_unique_waves']}`).")
    lines.append(f"- 5-cell frozen V2 DGP parameter & gamma SHA-256 bindings: `all_verified={up['all_verified']}` (zero recalibration).")
    lines.append(f"- V3 vs frozen V2 engine equivalence max abs diff: `{eq['max_abs_diff_overall']:.3e}` (`<= 1.0e-13`, `bit_exact_g0_g7_decisions={eq['bit_exact_g0_g7_decisions']}`).")
    lines.append(f"- Guard isolation: sentinels blocked `{exp['guard_sentinels_blocked']}/{exp['guard_sentinels_tested']}`, `unexpected_denials={exp['unexpected_denials_count']}`, `real_y={exp['real_y']}`, `protected_all_unchanged={prot['all_protected_unchanged']}`.")
    lines.append(f"- Seed zero-collision (`{seed_i['seed_namespace']}`): consumed `{seed_i['total_consumed_streams']}`, `inter_v1={seed_i['intersection_v3_v1']}`, `inter_v2={seed_i['intersection_v3_v2']}`, `inter_w23={seed_i['intersection_v3_w23_p1']}`, `internal={seed_i['internal_collision_count']}`.")
    lines.append("")

    lines.append("## 2. SCOPE035:P01 Independent 6,000-Replicate Confirmation (`calendar_5d`)")
    lines.append("")
    p5 = p01["calendar_5d"]
    bd = p01["batch_disclosure"]
    lines.append("| Slot | Count / 6,000 | Rate | Wilson 95% CI | Min Required (`>=0.8000` LB) | Verdict |")
    lines.append("|---|---:|---:|---|---:|---|")
    lines.append(f"| `L2-01` (`S1`) | `{p5['slot1_nominal_count']} / {p01['n_replicates']}` | `{_fmt_pct(p5['slot1_nominal_rate'])}` | `{_fmt_ci(p5['slot1_nominal_wilson_95'])}` | `4,861` (`4,860` blocked) | `{p5['slot1_nominal_verdict']}` |")
    lines.append(f"| `L2-02` (`S2`) | `{p5['slot2_nominal_count']} / {p01['n_replicates']}` | `{_fmt_pct(p5['slot2_nominal_rate'])}` | `{_fmt_ci(p5['slot2_nominal_wilson_95'])}` | `4,861` (`4,860` blocked) | `{p5['slot2_nominal_verdict']}` |")
    lines.append("")
    lines.append(f"- Micro-batch disclosure: `batch_size={bd['micro_batch_size']}`, `n_batches={bd['n_batches']}`, `S1 batch mean/sd={bd['slot1_batch_power_mean']:.4f}/{bd['slot1_batch_power_sd']:.4f}`, `S2 batch mean/sd={bd['slot2_batch_power_mean']:.4f}/{bd['slot2_batch_power_sd']:.4f}`.")
    lines.append(f"- Non-voting historical reference preserved unchanged: `V2 FORMAL=1,644/2,000`, `V2 CONFIRM=1,625/2,000`, `FORMAL+CONFIRM=3,269/4,000 (voting=False)`, `DEV_SENSITIVITY=4,096/5,000 (voting=False)`.")
    lines.append("")

    lines.append("## 3. G0 Support, Direct Joint Intersections, Conditional Coverage & Safety (`calendar_5d`)")
    lines.append("")
    lines.append("| Cell | N | `N_S (G0=1)` | Support | Min 4-Arm Cond Cov / `N_S` | Cov Verdict | Fam Nom FP in `G0=1` | `P06` Cond Full `G1` (`S1`/`S2`) |")
    lines.append("|---|---:|---:|---:|---|---|---|---:|")
    for cid in CONFIRMATION_CELL_IDS:
        g0c = g0f["cells"][cid]
        ns = int(g0c["g0_support_count"])
        cov5 = ccov["cells"][cid]["calendar_5d"]
        min_c = min(cov5["cond_coverage_in_g0_counts_4arm"])
        cov_v = "PASS" if cov5["all_4arm_pass"] else "FAIL/HOLD"
        if cid in cfp["cells"]:
            fp5 = cfp["cells"][cid]["calendar_5d"]
            fp_s = f"`{fp5['family_nominal_in_g0_count']}/{ns}` ({'PASS' if fp5['all_passed'] else 'FAIL/HOLD'})"
        else:
            fp_s = "N/A"
        if cid == "SCOPE020:P06":
            pw5 = cpow["cells"][cid]["calendar_5d"]
            p06_s = f"`{pw5['slot1_conditional_full_g1_count']}/{ns}` (`{_fmt_pct(pw5['slot1_conditional_full_g1_rate'])}`) / `{pw5['slot2_conditional_full_g1_count']}/{ns}` (`{_fmt_pct(pw5['slot2_conditional_full_g1_rate'])}`)"
        elif cid == "SCOPE020:P05":
            pw5 = cpow["cells"][cid]["calendar_5d"]
            p06_s = f"DESCRIPTIVE (`S1_nom={pw5['slot1_conditional_nominal_count']}/{ns}`, `S2_nom={pw5['slot2_conditional_nominal_count']}/{ns}`)"
        else:
            p06_s = "-"
        lines.append(f"| `{cid}` | `{g0c['n_replicates']}` | `{ns}` | `{_fmt_pct(g0c['support_probability'])}` | `{min_c}/{ns}` | `{cov_v}` | {fp_s} | {p06_s} |")
    lines.append("")

    lines.append("## 4. Conditional Target Drift Envelope (§6.4)")
    lines.append("")
    lines.append("| Cell | Rule | `E[theta_cond \\| G0=1]` (`s1_X`, `s1_Y`, `s2_X`, `s2_Y`) | `G0=1` Drift (`s1_Y`, `s2_Y`) | Passed |")
    lines.append("|---|---|---|---|---|")
    for cid in CONFIRMATION_CELL_IDS:
        dr = cdr["cells"][cid]
        tc = dr["theta_cond_given_g0_1_mean"]
        df = dr["theta_cond_drift_g0_1_minus_all"]
        vals = ", ".join(f"{float(tc[a]):.6f}" for a in FOUR_ARM_NAMES)
        dvals = f"{float(df['s1_Y']):+.6f}, {float(df['s2_Y']):+.6f}"
        lines.append(f"| `{cid}` | `{dr['drift_rule']}` | `{vals}` | `{dvals}` | `{dr['envelope_check']['passed']}` |")
    lines.append("")

    lines.append("## 5. Long-Block Stress (`calendar_10d` / `calendar_30d`) & Historical HOLD Disclosure (§7.5)")
    lines.append("")
    lines.append(f"- Long-block conditional safety hard gate: `calendar_10d={lb['long_block_safety_hard_gate']['calendar_10d']['passed']}`, `calendar_30d={lb['long_block_safety_hard_gate']['calendar_30d']['passed']}`, `long_dependence_review_required={lb['long_block_safety_hard_gate']['long_dependence_review_required']}`.")
    lines.append("- Preserved V2 historical long-block power HOLDs (non-overridden): `10d:P04 S1=1,635/2,000`, `30d:P01 S1=1,605/2,000`, `30d:P04 S1=1,621/2,000`.")
    lines.append("")
    lines.append("| Cell | `5d` (`S1/S2` nom; min cov) | `10d` (`S1/S2` nom; min cov) | `30d` (`S1/S2` nom; min cov) |")
    lines.append("|---|---|---|---|")
    for cid in CONFIRMATION_CELL_IDS:
        ns = int(jc["cells"][cid]["g0_support_count"])
        parts = []
        for sc in ALL_SYNC_SCHEMES:
            c = lb["v3_cells"][cid][sc]
            mc = min(c["cond_coverage_in_g0_counts_4arm"])
            parts.append(f"`{c['slot1_nominal_count']}/{c['slot2_nominal_count']}`; `{mc}/{ns}`")
        lines.append(f"| `{cid}` | {parts[0]} | {parts[1]} | {parts[2]} |")
    lines.append("")

    lines.append("## 6. Low Base-Rate MDE Profile & Zero-Extra-Fit G2 Readiness (§8)")
    lines.append("")
    lines.append(f"- Direct synthetic evidence anchors: `{{0.20, 0.35, 0.50}}` only (`unsimulated_028_072_cutoff_forbidden={mde['unsimulated_028_072_cutoff_forbidden']}`); `BR020:P05` locked `{mde['br020_p05_voting_status']}`.")
    lines.append(f"- `G2` hard flags: `G2_FORMAL_CALIBRATION={g2['flags']['G2_FORMAL_CALIBRATION']}`, `G2_DIAGNOSTIC_REPORTING={g2['flags']['G2_DIAGNOSTIC_REPORTING']}`, `G2_FORMAL_PROMOTION={g2['flags']['G2_FORMAL_PROMOTION']}`.")
    lines.append("")
    lines.append("| Cell | `BS(M0)` | `BS(Unord)` | `BS(L2-01)` | `BS(L2-02)` | `Skill(L2-01 vs Base)` | `Skill(L2-02 vs Base)` | Platt Fallback Rate |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for cid in CONFIRMATION_CELL_IDS:
        gc = g2["cells"][cid]
        lines.append(
            f"| `{cid}` | `{gc['arms']['M0']['mean_brier']:.6f}` | `{gc['arms']['M1_unordered']['mean_brier']:.6f}` | "
            f"`{gc['arms']['M1_L2_01']['mean_brier']:.6f}` | `{gc['arms']['M1_L2_02']['mean_brier']:.6f}` | "
            f"`{gc['arms']['M1_L2_01']['mean_brier_skill_vs_base']:.6f}` | `{gc['arms']['M1_L2_02']['mean_brier_skill_vs_base']:.6f}` | "
            f"`{_fmt_pct(gc['platt_fallback_rate'])}` |"
        )
    lines.append("")

    lines.append("## 7. Waterfall Conservation, Resource Usage & Tamper Suite (§10, §12)")
    lines.append("")
    p06_wf5 = wf["cells"]["SCOPE020:P06"]["calendar_5d"]
    lines.append(f"- `SCOPE020:P06` `calendar_5d` waterfall bridge: `S1 G0={p06_wf5['slot1']['sequential']['G0_SUPPORT']}`, `G7={p06_wf5['slot1']['sequential']['G7_LOSO']}`, `noG0(bm[0])={p06_wf5['slot1']['fail_bitmask_counts'].get('0', 0)}`; `S2 G7={p06_wf5['slot2']['sequential']['G7_LOSO']}`, `noG0(bm[0])={p06_wf5['slot2']['fail_bitmask_counts'].get('0', 0)}`.")
    lines.append(f"- Compute & quota: `wall={res['wall_minutes']:.2f} min <= 60.0`, `cpu={res['cpu_core_hours']:.3f} core-h <= 6.0`, `peak_rss={res['peak_rss_gib']:.2f} GiB <= 16.0`, `gpu=0`, `subagents={res['local_subagent_audit']['subagent_count']}/{res['local_subagent_audit']['max_subagent_count']} x {res['local_subagent_audit']['subagent_rounds']}/{res['local_subagent_audit']['max_subagent_rounds']}`.")
    lines.append(f"- Tamper suite: `{tt['passed_vectors']}/{tt['total_vectors']}` (`status={tt['status']}`, `4861_pass={tt['positive_boundary_4861_passed']}`, `4860_blocked={tt['negative_boundary_4860_blocked']}`).")
    lines.append(f"- Gate issues summary: `safety_failures={len(ge['safety_failures'])}`, `hard_failures={len(ge['hard_failures'])}`, `safety_holds={len(ge['safety_holds'])}`, `drift_holds={len(ge['drift_holds'])}`, `long_block_holds={len(ge['long_block_safety_holds'])}`, `hard_holds={len(ge['hard_holds'])}`.")
    lines.append("")
    return "\n".join(lines)
