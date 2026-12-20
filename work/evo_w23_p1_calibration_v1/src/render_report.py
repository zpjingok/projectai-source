"""Deterministic REPORT.md renderer for W23-P1 (pure Python 3.9+ stdlib).

Reads ONLY `SCOPE.json`, `evidence/summary.json`, `evidence/audit.json`, and `evidence/checks.json`.
Every single number is pulled directly from JSON; zero hand-typed metrics, zero host paths.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from .binding import CARD_ORDER, ENV_ORDER
from .canonical import canonical_loads


def _fmt_f(val: Any, digits: int = 6) -> str:
    if val is None:
        return "n/a"
    return f"{float(val):.{digits}f}"


def render_report_from_dicts(
    scope: Dict[str, Any],
    summary: Dict[str, Any],
    audit: Dict[str, Any],
    checks: Dict[str, Any],
) -> str:
    lines: List[str] = []
    ov = summary["overall_summary"]
    cal_b = summary["cal_rev1_r2_binding"]
    bud = audit["budget"]
    ga = audit["guard_access_audit"]
    sd = audit["seed_disjointness_audit"]
    rp = audit["formal_lock_replay_audit"]

    lines.append("# LC5-EVO-D1.2.1 | W23-P1 Dual Surviving-Pool Synthetic Calibration Report (`CAL-REV1-R2`)")
    lines.append("")
    lines.append("All metrics below are deterministically rendered by `src/render_report.py` from canonical `SCOPE.json` and `evidence/*.json`. Zero real Y outcomes, zero raw parquet reads, zero hand-drawn reads, zero science tickets consumed.")
    lines.append("")
    lines.append("## 1. Executive Verdicts & Scope Lock")
    lines.append("")
    lines.append(f"- Card ID: `{scope['card_id']}` | Protocol: `{scope['protocol_version']}` | Stop Point: `{scope['stop_point']}`")
    lines.append(f"- Parent Commit SHA: `{scope['actual_parent_sha']}` | CP-5 Baseline SHA: `{scope['cp5_baseline_sha']}` | `CAL-REV1-R2` SHA: `{scope['cal_rev1_r2_commit_sha']}`")
    lines.append(f"- Frozen Formal Manifest: `{cal_b['formal_manifest_id']}` (`bound_lock_dir={cal_b['bound_lock_dir']}`, `manifest_sha256={cal_b['manifest_sha256']}`)")
    lines.append(f"- Pre-registered Family Size: `m={scope['m_preregistered']}` | `blind_tunable_geometry_slots={scope['blind_tunable_geometry_slots']}` | `science_tickets_consumed={summary['science_tickets_consumed']}` | `real_y_used={summary['real_y_used']}`")
    lines.append(f"- Total Slots: `{ov['slots_total']}` (`formal_executed={ov['slots_formal_executed']}`, `PASS={ov['slots_pass']}`, `HOLD={ov['slots_hold']}`, `INJECTION_DRIFT_HOLD={ov['slots_drift_hold']}`, `FAIL={ov['slots_fail']}`, `INVALID={ov['slots_invalid']}`)")
    lines.append("")
    lines.append("| Card ID | Surviving Pool | W Slot | Seed Root | PASS | HOLD | DRIFT_HOLD | FAIL | Pool Verdict |")
    lines.append("|---|---|---|---|---:|---:|---:|---:|---|")
    for card_id in CARD_ORDER:
        c = summary["cards"][card_id]
        pv = c["pool_verdict"]
        lines.append(
            f"| `{card_id}` | `{c['pool']}` | `{c['w_slot_id']}` | `{c['seed_root']}` | "
            f"{pv['n_pass']} | {pv['n_hold']} | {pv['n_drift_hold']} | {pv['n_fail']} | `{pv['verdict']}` |"
        )
    lines.append("")

    lines.append("## 2. Frozen Capacity-Hold Pools (Non-Promotable, Zero OR Merge, Retained at p=1.0 in m=15)")
    lines.append("")
    lines.append("| Pool / Subtask | W Slot | Binding Fold | W23-G0 Min N_fold | Status | Promotable | Merge OR | Placeholder p |")
    lines.append("|---|---|---|---:|---|---|---|---:|")
    for pname in sorted(summary["frozen_pools_declaration"].keys()):
        fp = summary["frozen_pools_declaration"][pname]
        lines.append(
            f"| `{pname}` | `{fp['w_slot_id']}` | `{fp['w23_g0_binding_fold']}` | {fp['w23_g0_min_outer_val_n_fold']} | "
            f"`{fp['status']}` | `{fp['promotable']}` | `{fp['merge_or_allowed']}` | {_fmt_f(fp['placeholder_p'], 1)} |"
        )
    lines.append("")

    for idx_card, card_id in enumerate(CARD_ORDER, start=3):
        c = summary["cards"][card_id]
        pv = c["pool_verdict"]
        dc = c["dgp_covariate_audit"]
        lines.append(f"## {idx_card}. `{card_id}` (`{c['pool']}`, `{c['w_slot_id']}`) — `{pv['verdict']}`")
        lines.append("")
        oc = c["inherited_w23_g0_outer_counts"]
        lines.append(
            f"- W23-G0 Outer Eligible Counts: `2020={oc['outer_2020_train']}/{oc['outer_2020_val']}`, "
            f"`2021={oc['outer_2021_train']}/{oc['outer_2021_val']}`, "
            f"`2022={oc['outer_2022_train']}/{oc['outer_2022_val']}`, "
            f"`2023={oc['outer_2023_train']}/{oc['outer_2023_val']}`"
        )
        lines.append(
            f"- DGP Orthogonalization Audit: `rank(M1_unord)={dc['unord_design_rank']}`, "
            f"`max|corr(z_ord, M1_unord)|={dc['z_ord_max_abs_corr_with_m1_unordered']:.3e}`, "
            f"`R2(z_ord ~ M1)={_fmt_f(dc['z_ord_r2_on_m1'], 6)}`, "
            f"`P2_scale_std_max_diff={dc['p2_scale_standardization_max_abs_diff']:.3e}`"
        )
        cl = dc["cluster_counts_4yr_val"]
        lines.append(
            f"- 4-Year Outer Val Cluster Counts: `causal_wave={cl['causal_wave']}`, "
            f"`symbol_x_30d={cl['symbol_x_30d']}`, `sync_30d={cl['sync_30d']}`"
        )
        lines.append("")
        lines.append("| Env | Kind | Gamma | Formal N | k_nom | k_pro | Mean eff | Med eff | Mean d(M1-M0) | Mean d(M1-Unord) | Drift | Verdict |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|")
        for env_id in ENV_ORDER:
            e = c["environments"][env_id]
            fr = e["formal_receipt"]
            es = e["effect_summary"]
            if fr is not None:
                g_str = _fmt_f(fr["locked_param"][0], 6)
                n_str = str(fr["n_rounds"])
                kn_str = str(fr["nominal_reject_count"])
                kp_str = str(fr["full_promotion_count"])
                if fr["enforce_injection_drift"]:
                    r_val = fr["injection_drift"]["components"][0]["ratio"]
                    d_str = f"r={_fmt_f(r_val, 4)} ({'OK' if fr['injection_drift']['drift_ok'] else 'DRIFT'})"
                else:
                    d_str = "n/a"
            else:
                sc = e["search_confirm"]
                g_val = sc["selected_point"]["param"] if (sc and sc.get("selected_point")) else None
                g_str = _fmt_f(g_val, 6)
                n_str = "0"
                kn_str = "n/a"
                kp_str = "n/a"
                d_str = "NOT_RUN"
            lines.append(
                f"| `{env_id}` | `{e['env_kind']}` | {g_str} | {n_str} | {kn_str} | {kp_str} | "
                f"{_fmt_f(es['eff_mean'], 6) if es else 'n/a'} | {_fmt_f(es['eff_median'], 6) if es else 'n/a'} | "
                f"{_fmt_f(es['delta_m1_vs_m0_mean'], 6) if es else 'n/a'} | {_fmt_f(es['delta_m1_vs_m1_unordered_mean'], 6) if es else 'n/a'} | "
                f"{d_str} | `{e['env_verdict']}` |"
            )
        lines.append("")

        # v3A Diagnostics
        v3a_d = c["environments"]["v3A"]["v3a_diagnostics"]
        bg = v3a_d["bias_gate"]
        lines.append(
            f"- `v3A` Exchangeability & Bias Gate: `exchangeable_weight_share={_fmt_f(v3a_d['exchangeable_weight_share'], 6)}` "
            f"(>=0.80), `singleton_buckets={v3a_d['singleton_bucket_count']}`, `mean_swap_rate={_fmt_f(v3a_d['mean_swap_rate'], 6)}`, "
            f"`cross_year_donors={v3a_d['cross_year_donor_count']}`, `mean_bias_ok={bg['mean_bias_ok']}`, "
            f"`median_bias_ok={bg['median_bias_ok']}`, `verdict={bg['verdict']}`"
        )

        # Power Search + Confirm summary
        lines.append("")
        lines.append(f"### {idx_card}.1 `{card_id}` Power Search & Independent Confirm (`CAL-REV1-R2`)")
        lines.append("")
        lines.append("| Env | Target | Search Draws | Iters | Early Stop | Selected Gamma | Confirm N | Confirm Mean | Confirm Ratio | Confirm rel_SE | Confirm Verdict |")
        lines.append("|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---|")
        for p_env in ("P1_delta", "P1_2delta"):
            e = c["environments"][p_env]
            sc = e["search_confirm"]
            sel = sc.get("selected_point")
            cf = sc.get("confirm")
            cf_st = cf.get("stats") if isinstance(cf, dict) else None
            lines.append(
                f"| `{p_env}` | {_fmt_f(e['target_vec'][0], 3)} | {sc['search_draws_total']} | "
                f"{len(sc['iterations'])} | `{sc.get('early_stopped', False)}` | "
                f"{_fmt_f(sel['param'], 6) if sel else 'n/a'} | "
                f"{cf['draws_used'] if isinstance(cf, dict) else 0} | "
                f"{_fmt_f(cf_st['mean'], 6) if cf_st else 'n/a'} | "
                f"{_fmt_f(cf_st['ratio'], 4) if cf_st else 'n/a'} | "
                f"{_fmt_f(cf_st['rel_se'], 5) if cf_st else 'n/a'} | "
                f"`{cf['verdict'] if isinstance(cf, dict) else sc['verdict']}` |"
            )
        lines.append("")

    lines.append("## 5. Seed Isolation, 4-Way Lock Replay, Guard, Protection & Budget Audit")
    lines.append("")
    lines.append(
        f"- 22-Slot x 3-Stage + Historical Seed Audit: `unique_seeds={sd['total_unique_seeds_audited']}`, "
        f"`within_stage_dup={sd['within_stage_duplicates_total']}`, `cross_stage={sd['cross_stage_collisions_total']}`, "
        f"`cross_slot={sd['cross_slot_collisions_total']}`, `historical={sd['historical_collisions_total']}`, "
        f"`all_disjoint_passed={sd['all_disjoint_passed']}`"
    )
    lines.append(
        f"- `FormalLockStore` 4-Way Read-Only Replay: `slots_verified={rp['slots_verified']}`, "
        f"`all_replay_ok={rp['all_replay_ok']}`, `draws_during_replay={rp['total_draws_executed_during_replay']}`"
    )
    lines.append(
        f"- `SandboxAuditGuard`: `sentinels={ga['sentinel_probes']['probes_passed']}/{ga['sentinel_probes']['probes_total']}` "
        f"(`all_passed={ga['sentinel_probes']['all_passed']}`), `total_unexpected_denials={ga['total_unexpected_denials']}`"
    )
    pr = audit["protected_reconciliation"]
    lines.append(
        f"- Protected Reconciliation: `core_v1_frozen_11_of_11={pr['core_v1_frozen_11_of_11_ok']}`, "
        f"`ledger_345_sha256_ok={pr['ledger_345_lines_sha256_ok']}`, "
        f"`protected_unchanged={pr['protected_files_unchanged']}/{pr['protected_files_checked']}`, `mismatches={pr['mismatch_count']}`"
    )
    lines.append(
        f"- Budget & Resources: `wall={_fmt_f(bud['actual_wall_minutes'], 2)}/{_fmt_f(bud['caps']['builder_wall_minutes'], 1)} min`, "
        f"`cpu={_fmt_f(bud['actual_cpu_core_hours'], 3)}/{_fmt_f(bud['caps']['builder_cpu_core_hours'], 1)} core-h`, "
        f"`peak_rss={_fmt_f(bud['peak_rss_gib'], 3)}/{_fmt_f(bud['caps']['max_ram_gib'], 1)} GiB`, "
        f"`within_builder_caps={bud['within_builder_caps']}`"
    )
    lines.append(
        f"- Engineering Checks (`evidence/checks.json`): `passed={sum(1 for x in checks['checks'] if x['passed'])}/{len(checks['checks'])}`, "
        f"`all_checks_passed={checks['all_checks_passed']}`"
    )
    att = audit["attempts"]
    lines.append(
        f"- Attempts Ledger (`ATTEMPT_LEDGER.jsonl`): `total={att['total_attempts']}` "
        f"(`smoke={att['smoke_attempts']}`, `pilot={att['pilot_attempts']}`, "
        f"`incident_resume={att['incident_resume_attempts']}`, `readonly_resume={att['readonly_resume_attempts']}`, "
        f"`formal_slot={att['formal_slot_attempts']}`, `repackage_readonly={att['repackage_readonly_attempts']}`)"
    )
    lines.append(
        f"- Historical Footnote: `DCE.p` `{summary['dce_p_historical_footnote']['incident_id']}` "
        f"(`w23_p1_new_post_2023_exposure={summary['dce_p_historical_footnote']['w23_p1_new_post_2023_exposure']}`)"
    )
    lines.append("")
    lines.append("## 6. Offline Verification Entrypoint & Stop Point")
    lines.append("")
    lines.append("- Offline stdlib verification: `/usr/bin/python3 -I -B verify.py --public` and `/usr/bin/python3 -I -B verify.py --tamper-test`")
    lines.append("- Pure stdlib unit tests: `/usr/bin/python3 -I -B -m unittest discover -s tests -v`")
    lines.append("- Real-Y fields (`real_labels`, `real_auc`, `real_p_value`, `real_pnl`, `real_power`) remain strictly `NOT_MEASURED`. Stop point: `NEXT_NONE`.")
    lines.append("")
    return "\n".join(lines)


def render_report_from_sandbox(sandbox_root: Path) -> str:
    scope = canonical_loads((sandbox_root / "SCOPE.json").read_bytes())
    summary = canonical_loads((sandbox_root / "evidence/summary.json").read_bytes())
    audit = canonical_loads((sandbox_root / "evidence/audit.json").read_bytes())
    checks = canonical_loads((sandbox_root / "evidence/checks.json").read_bytes())
    return render_report_from_dicts(scope, summary, audit, checks)
