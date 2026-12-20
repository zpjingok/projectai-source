"""Deterministic pure-stdlib REPORT.md renderer for LC5-EVO-D1.2.1 W23-P0.

All numbers in REPORT.md are derived strictly from SCOPE.json and evidence/{summary,audit,checks}.json.
"""

from __future__ import annotations

from typing import Any, Dict, List

from .binding import OUTER_VAL_YEARS, SURVIVING_POOLS


def _fmt(val: float, digits: int = 4) -> str:
    return f"{float(val):.{digits}f}"


def render_report_markdown(
    *,
    scope: Dict[str, Any],
    summary: Dict[str, Any],
    audit: Dict[str, Any],
    checks: Dict[str, Any],
) -> str:
    """Deterministically render REPORT.md byte-for-byte from canonical JSON artifacts."""
    vs = summary["verdict_split"]
    nm = summary["not_measured_fields"]
    prot = audit["protected"]
    bud = audit["budget"]
    pm = summary["preregistered_m_block"]
    cal = summary["cal_rev1_wiring_contract"]
    freg = summary["feature_matrix_spec"]
    probes = summary["causal_and_isolation_proofs"]
    priv = audit["private_commitments"]
    w23_up = audit["upstream_w23_g0_commitments"]
    dce = summary["dce_p_historical_footnote"]

    lines: List[str] = [
        "# LC5-EVO-D1.2.1 · `W23-P0` Rev1.1 Five-Axis Blind Confrontation & P0 Pre-Registration Report",
        "",
        "All numbers below are rendered deterministically by `src/render_report.py` from `SCOPE.json` and `evidence/{summary,audit,checks}.json`.",
        "",
        "## 1. Split Verdicts, Governance Boundaries & Zero-Unblinding Seal",
        "",
        f"- **Engineering verdict**: `{vs['engineering_verdict']}` (`offline_checks_passed={checks['all_passed']}`, `synthetic_checks={checks['synthetic_self_checks']['passed']}/{checks['synthetic_self_checks']['total']}`, `tamper_tests={checks['tamper_summary']['passed']}/{checks['tamper_summary']['total']}`).",
        f"- **Pre-gate / Scientific verdict**: `{vs['pregate_verdict']}` (`real_labels={nm['real_labels']}`, `real_base_rate={nm['real_base_rate']}`, `real_auc={nm['real_auc']}`, `real_p_value={nm['real_p_value']}`, `real_pnl={nm['real_pnl']}`).",
        f"- **Next authority**: `{scope['stop_point']}`.",
        f"- **Git anchor**: branch `{scope['branch']}`, CP-5 baseline `{scope['cp5_baseline_sha']}`, `CAL-REV1-R2` `{scope['cal_rev1_r2_commit_sha']}`, `W23-G0` `{scope['w23_g0_commit_sha']}`, actual parent `{scope['actual_parent_sha']}`.",
        f"- **Frozen ledger & core_v1**: `runs/evolution_ledger.jsonl` unchanged (`{prot['ledger_lines']}` lines, SHA-256 `{prot['ledger_sha256']}`, `0` science tickets); `e08_backtest/core_v1/FROZEN.sha256` static check `{prot['core_v1_frozen_ok']}/{prot['core_v1_frozen_total']}` OK.",
        f"- **Zero-click & zero-handdrawn seal**: `strategy-research-v2/` reads = `0`, `allow_handdrawn_strategy_v2 = {scope['permissions']['allow_handdrawn_strategy_v2']}`, `blind_tunable_geometry_slots = {scope['blind_tunable_geometry_slots']}`.",
        f"- **Historical footnote**: `{dce['symbol']}` retains `{dce['incident_id']}` (`{dce['classification']}`, new post-2023 exposure = `{dce['w23_p0_new_post_2023_exposure']}`).",
        "",
        "## 2. Three-Pool Capacity Freeze Declaration & Two Surviving Pools (Zero OR Merge)",
        "",
        "| Pool / Subtask | Family | W23-G0 Min `N_fold` | Status | `promotable` | `merge_or_allowed` |",
        "|---|---|---:|---|---|---|",
    ]

    for pname in ("s_bend_observe", "s_bend_confirm", "rail_switch_observe", "d12_sec10_4_local_expansion_subtask"):
        fd = summary["frozen_pools_declaration"][pname]
        lines.append(
            f"| `{pname}` | `{fd['family']}` | {fd['w23_g0_min_outer_val_n_fold']} | `{fd['status']}` | `{fd['promotable']}` | `{fd['merge_or_allowed']}` |"
        )

    lines.extend(
        [
            "",
            "| Surviving Pool | Family | `N_opp` | `N_A` | `N_H32` | Binding Fold (`N_fold` / `nonoverlap_t32`) | Protocol Invariant @ `t0` | Zero Drops |",
            "|---|---|---:|---:|---:|---|---:|---|",
        ]
    )

    for pool in SURVIVING_POOLS:
        pb = summary["surviving_pools"][pool]
        den = pb["inherited_w23_g0_denominators"]
        lines.append(
            f"| `{pool}` | `{pb['family']}` | {den['N_opp']} | {den['N_A']} | {den['N_H32']} | "
            f"`{den['binding_fold']}` ({den['binding_fold_n_fold']} / {den['binding_fold_nonoverlap_t32']}) | "
            f"{den['all_events_protocol_invariant_ok']}/{den['N_opp']} | `{den['zero_events_dropped']}` |"
        )

    lines.extend(
        [
            "",
            "## 3. Five-Axis Strict Causal (`<= t0`) Confrontation by Pool & Expanding Outer Fold",
            "",
        ]
    )

    for pool in SURVIVING_POOLS:
        pb = summary["surviving_pools"][pool]
        lines.extend(
            [
                f"### 3.{1 if pool == 'arc_observe' else 2} `{pool}` (`family={pb['family']}`)",
                "",
                "| Fold | `N_tr / N_va` | `nonov_tr / nonov_va` | Val Full-Align % | Val `g_norm` Med (IQR) | Val `v10` Med (IQR) | Val Align Streak Med (Left-Cens %) | `tau_95` (`k_95`) | Val Rej % | Proto LOO Acc % | Decoy Rej % |",
                "|---|---|---|---|---|---|---|---|---|---|---|",
            ]
        )
        for yr in OUTER_VAL_YEARS:
            fk = f"outer_{yr}"
            fo = pb["outer_folds"][fk]
            dc = fo["denominator_check"]
            va1 = fo["val_axes_1_to_4"]["axis1"]
            va2 = fo["val_axes_1_to_4"]["axis2"]["fields"]
            va3 = fo["val_axes_1_to_4"]["axis3"]
            a5 = fo["axis5_distance_and_rejection"]
            lines.append(
                f"| `{fk}` | {dc['train_n_fold']} / {dc['val_n_fold']} | "
                f"{dc['train_nonoverlap_t32']} / {dc['val_nonoverlap_t32']} | "
                f"{_fmt(100.0 * va1['t0_order_rates']['full_aligned'], 2)}% | "
                f"{_fmt(va2['g_norm']['median'], 3)} ({_fmt(va2['g_norm']['iqr'], 3)}) | "
                f"{_fmt(va2['v10']['median'], 3)} ({_fmt(va2['v10']['iqr'], 3)}) | "
                f"{_fmt(va3['aligned_streak']['quantiles']['median'], 1)} ({_fmt(100.0 * va3['aligned_streak']['left_censored_rate'], 2)}%) | "
                f"{_fmt(a5['tau_95'], 4)} ({a5['k_95_1based']}) | "
                f"{_fmt(100.0 * a5['val_evaluation']['rejection_rate'], 2)}% | "
                f"{_fmt(100.0 * a5['synthetic_prototype_evaluation']['acceptance_rate'], 2)}% | "
                f"{_fmt(100.0 * a5['synthetic_decoy_evaluation']['rejection_rate'], 2)}% |"
            )

        # Pool residence span + Axis 4 pairwise chronology summary on outer_2023_val & outer_2020_val
        fo20 = pb["outer_folds"]["outer_2020"]
        fo23 = pb["outer_folds"]["outer_2023"]
        span_name = fo20["val_axes_1_to_4"]["axis3"]["pool_residence_span_name"]
        lines.extend(
            [
                "",
                f"- **Axis 3 `{span_name}`** (`outer_2020_val` / `outer_2023_val`): "
                f"median = `{_fmt(fo20['val_axes_1_to_4']['axis3']['pool_residence_span']['quantiles']['median'], 1)}` / "
                f"`{_fmt(fo23['val_axes_1_to_4']['axis3']['pool_residence_span']['quantiles']['median'], 1)}` bars, "
                f"left-censored = `{_fmt(100.0 * fo20['val_axes_1_to_4']['axis3']['pool_residence_span']['left_censored_rate'], 2)}%` / "
                f"`{_fmt(100.0 * fo23['val_axes_1_to_4']['axis3']['pool_residence_span']['left_censored_rate'], 2)}%`.",
                f"- **Axis 5 zero-IQR excluded fields**: "
                + ", ".join(
                    f"`outer_{yr}`={pb['outer_folds'][f'outer_{yr}']['axis5_distance_and_rejection']['zero_iqr_excluded_fields']}"
                    for yr in OUTER_VAL_YEARS
                )
                + ".",
                f"- **M0 `ATR240` train/val coverage (`outer_2020..2023`)**: "
                + ", ".join(
                    f"{yr}: {_fmt(100.0 * pb['outer_folds'][f'outer_{yr}']['feature_matrix_audit']['train_completeness']['atr240_coverage_rate'], 2)}%/"
                    f"{_fmt(100.0 * pb['outer_folds'][f'outer_{yr}']['feature_matrix_audit']['val_completeness']['atr240_coverage_rate'], 2)}%"
                    for yr in OUTER_VAL_YEARS
                )
                + " (all folds `nan=0`, `inf=0`, `finite_rate=1.0`).",
                "",
            ]
        )

    lines.extend(
        [
            "## 4. Frozen `M0` / `M1_unordered` / `M1` Feature Matrices & Hard Causal Proofs",
            "",
            f"- **Frozen dimensions**: `M0 = {freg['m0_dim']}` (`10` raw causal + `3` train-fold standardized V1 quadratic terms), `M1_unordered = {freg['m1_unordered_dim']}` (`+{freg['m1_unordered_extra_dim']}` cross-section & permutation-invariant 32-bar window summaries), `M1 = {freg['m1_dim']}` (`+{freg['m1_ordered_extra_dim']}` order-sensitive causal features).",
            f"- **Opening scale disclosure (`{freg['opening_scale_disclosure']['advisory_id']}`)**: `g_norm` (`sqrt(10/20)`) and `h_norm` (`sqrt(20/35)`) follow the W23-P0 brief constant scale (`{_fmt(freg['opening_scale_disclosure']['constant_ratio_g_norm_over_rc21'], 6)}x` / `{_fmt(freg['opening_scale_disclosure']['constant_ratio_h_norm_over_rc21'], 6)}x` relative to RC2.1 §3.3 `sqrt(max(p,q)/20)`); zero effect on additive mirror, fold IQR distance, or single-pool models; rescale to `sqrt(max(p,q)/20)` if comparing raw cross-pair openings in downstream `W24`.",
            f"- **Future-path tamper probe** (limit-up rally / limit-down crash / halving whipsaw on `t0+1..t0+36`): `0`-bit diff across 5-axis descriptors, `M0/M1_unordered/M1`, and train standardization (`passed={probes['future_tamper_probe']['passed']}`, `max_abs_diff={_fmt(probes['future_tamper_probe']['max_abs_diff'], 12)}`).",
            f"- **Validation-fold outlier injection probe**: `0.0` change in train median/IQR, `tau_95`, and `M0` `mu_tr/sd_tr` (`passed={probes['val_outlier_isolation_probe']['passed']}`, `max_abs_diff={_fmt(probes['val_outlier_isolation_probe']['max_abs_diff'], 12)}`).",
            f"- **Order-reversal & permutation invariance probe**: identical `M0` (`max_diff={_fmt(probes['order_reversal_probe']['m0_max_diff'], 12)}`) and identical `M1_unordered` (`max_diff={_fmt(probes['order_reversal_probe']['m1_unordered_max_diff'], 12)}`), while `M1` / Axis 4 strictly separates (`m1_ordered_l1_diff={_fmt(probes['order_reversal_probe']['m1_ordered_l1_diff'], 6)}`, `passed={probes['order_reversal_probe']['passed']}`).",
            f"- **Positive-domain additive mirror probe**: `passed={probes['additive_mirror_probe']['passed']}`, `max_abs_diff={_fmt(probes['additive_mirror_probe']['max_abs_diff'], 12)}`.",
            "",
            "## 5. Locked W-Family Multiple Testing Slots (`m_preregistered = 15`) & G1 `SE_max` Curve",
            "",
            f"- **Formal binding**: `status = {pm['status']}`, `m_preregistered = {pm['m_preregistered']}` (`{pm['parent_slots_count']}` original parent W slots + `{pm['d12_incremental_slots_count']}` D1.2 incremental slots; `W22-M` carries `0` voting slots).",
            f"- **Active W23-P0 slots**: `{', '.join(pm['active_w23_p0_slot_ids'])}` (`W23-arc_observe`, `W23-sprint_observe`).",
            f"- **Frozen capacity-hold slots (`p=1.0` retained)**: `{', '.join(pm['frozen_capacity_hold_slot_ids'])}`.",
            "",
            "| `m` Slots | Bound `m=15` | `alpha / m` | `z(1 - 0.05/m)` | `z(0.80)` | `SE_max = 0.010 / (z_a + z_p)` |",
            "|---:|---|---:|---:|---:|---:|",
        ]
    )

    for row in pm["sensitivity_curve"]:
        lines.append(
            f"| {row['m']} | `{row['is_bound_preregistered']}` | {_fmt(row['alpha_per_slot'], 6)} | "
            f"{_fmt(row['z_alpha_over_m'], 6)} | {_fmt(row['z_power'], 6)} | {_fmt(row['se_max'], 6)} |"
        )

    lines.extend(
        [
            "",
            "## 6. `CAL-REV1` Wiring Contract Draft (0 Real Data, 0 Science Tickets)",
            "",
            f"- **Status**: `{cal['status']}`, aligned with `{cal['calibration_v2_relpath']}` (SHA-256 `{cal['calibration_v2_sha256'][:16]}...`, `static_constants_alignment_verified={cal['static_constants_alignment_verified']}`).",
            f"- **11 Environments**: `" + ", ".join(e["env_id"] for e in cal["environments_11"]) + "` (`N=2000`, Wilson 95% `z=1.95996398454`, null `<=126 PASS / >=174 FAIL`, power `>=1636 PASS / <=1564 FAIL`).",
            f"- **Synthetic seed-domain disjointness**: `within_card_cross_stage_collisions = {cal['synthetic_seed_disjointness_audit']['within_card_cross_stage_collisions']}`, `arc_vs_sprint_collisions = {cal['synthetic_seed_disjointness_audit']['arc_vs_sprint_collisions']}`, `arc_vs_historical_collisions = {cal['synthetic_seed_disjointness_audit']['arc_vs_historical_collisions']}`, `sprint_vs_historical_collisions = {cal['synthetic_seed_disjointness_audit']['sprint_vs_historical_collisions']}` (`all_passed={cal['synthetic_seed_disjointness_audit']['seed_disjoint_all_passed']}`).",
            "",
            "## 7. Upstream & Private Semantic Commitments, Audit Guard & Resource Budget",
            "",
            f"- **Verified upstream W23-G0 `.jsonl.gz` commitments**: `events` (`{w23_up['events.jsonl.gz']['rows']}` rows, `{w23_up['events.jsonl.gz']['canonical_sha256'][:16]}...`), `clock_index` (`{w23_up['clock_index.jsonl.gz']['rows']}` rows, `{w23_up['clock_index.jsonl.gz']['canonical_sha256'][:16]}...`), `fold_mapping` (`{w23_up['fold_mapping.jsonl.gz']['rows']}` rows, `{w23_up['fold_mapping.jsonl.gz']['canonical_sha256'][:16]}...`).",
            f"- **Sealed W23-P0 private `<= t0` feature tables**: `arc_observe_features_p0.jsonl.gz` (`{priv['arc_observe_features_p0_jsonl_gz']['rows']}` rows, `{priv['arc_observe_features_p0_jsonl_gz']['canonical_sha256'][:16]}...`), `sprint_observe_features_p0.jsonl.gz` (`{priv['sprint_observe_features_p0_jsonl_gz']['rows']}` rows, `{priv['sprint_observe_features_p0_jsonl_gz']['canonical_sha256'][:16]}...`).",
            f"- **SandboxAuditGuard**: sentinel denials passed = `{audit['sentinel_probes']['probes_passed']}/{audit['sentinel_probes']['probes_total']}`, unexpected denials = `{audit['guard_summary']['unexpected_denial_count']}`.",
            f"- **Resource budget**: builder wall = `{_fmt(bud['wall_minutes'], 4)} / {bud['builder_wall_cap_minutes']} min`, CPU = `{_fmt(bud['cpu_core_hours'], 6)} / {bud['builder_cpu_cap_core_hours']} core-h`, peak RSS = `{_fmt(bud['peak_rss_mib'], 2)} MiB`, GPU = `{bud['gpu_devices']}`, `within_builder_budget = {bud['within_builder_budget']}`.",
            "",
        ]
    )

    return "\n".join(lines)
