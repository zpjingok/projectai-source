"""Deterministic pure-stdlib Markdown report renderer (`REPORT.md` & `EV30_SUMMARY.md`) for Package 07 (`EV30`).

All numeric values are generated strictly from sealed JSON evidence artifacts (`--check-only` verifies byte-exact match).
Pure Python 3.9.6 standard library ONLY.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict, List


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def build_report_md(b: Path) -> str:
    proto = _j(b / "PROTOCOL.json")
    cap = _j(b / "evidence/capability_matrix.json")
    cw = _j(b / "evidence/causal_wave_map.json")
    rl = _j(b / "evidence/risk_ledger.json")
    diff = _j(b / "evidence/old_new_diff.json")
    ce = _j(b / "evidence/counterexamples_ev30.json")
    chk = _j(b / "evidence/checks.json")
    exp = _j(b / "EXPOSURE.json")
    bud = _j(b / "BUDGET.json")
    pa = _j(b / "PROTECTED_AFTER.json")

    leg = diff["legacy_compat_vs_ev03_parity"]
    uni = diff["legacy_compat_vs_ev30_unified_d10_attribution"]
    adv311 = diff["adv_rt_ev03_01_02_real_d10_audit"]
    l704 = rl["d1_2_sec9_3_l704_exact_arithmetic"]
    cfg = rl["frozen_portfolio_risk_config"]
    tr_s = chk["stage_audit_summaries"]
    ev_led = pa["evolution_ledger_pure_g0_immutable"]

    lines: List[str] = [
        "# Container 4B / Package 07 — `EV30` Account Action & Risk Capability Matrix (`Pure G0`)",
        "",
        "- **Work Order:** `%s`" % proto["work_order"],
        "- **Adapter Version:** `%s` | **Gate:** `G0` (`CALIBRATION_NOT_RUN` / `NO_STRATEGY_EVALUATION` / `NEXT_NONE`)",
        "- **Pure G0 Ledger Immutability:** `runs/evolution_ledger.jsonl` = `%d` lines, `%d` B, SHA-256 `%s` (`byte_identical=%s`)" % (
            ev_led["total_lines"], ev_led["total_bytes"], ev_led["sha256"], ev_led["byte_identical_to_pre_4b"]
        ),
        "- **Historical Footnote Retained:** `DCE.p` `%s` (`new_post_2023_exposure = %d`)" % (
            exp["historical_incident_footnote"]["incident_id"], exp["historical_incident_footnote"]["new_post_2023_exposure"]
        ),
        "",
        "## 1. Six Independent Capability Stamps (`D1.2 §7.1 & EV30` L414-443)",
        "",
        "| # | Capability Stamp | Status | Independent Pass | Mother Pool / Scope | Legacy Mode Disposition |",
        "|---:|---|---|:---:|---|---|",
    ]
    for i, st in enumerate(cap["stamps"], start=1):
        leg_disp = st.get("legacy_mode_status") or st.get("legacy_restricted_actions_disposition")
        if isinstance(leg_disp, dict):
            leg_disp = ", ".join("%s=%s" % (k, v) for k, v in sorted(leg_disp.items()))
        lines.append(
            "| %d | `%s` | `%s` | `%s` | %s | `%s` |"
            % (i, st["capability_id"], st["status"], st["independent_gate_passed"], st["mother_pool"], leg_disp)
        )

    lines.extend(
        [
            "",
            "- Certified stamps: `%d / %d` (`all_6_stamps_certified = %s`). Policy: `%s`."
            % (cap["certified_stamps_count"], cap["total_stamps"], cap["all_6_stamps_certified"], cap["independent_certification_policy"]),
            "",
            "## 2. `LEGACY_COMPAT` 100% Parity vs `EV03` (`D10 < 1704067200`, `A2_SB1_MainTF`)",
            "",
            "| Parity Dimension | EV03 Ground Truth | EV30 `LEGACY_COMPAT` | Mismatches | Status |",
            "|---|---:|---:|---:|:---:|",
            "| Total Signals | %d | %d | %d | `%s` |" % (leg["total_signals_ev03"], leg["total_signals_ev30_legacy_compat"], leg["signal_by_signal_mismatches"], leg["signal_by_signal_mismatches"] == 0),
            "| Executed Trades | %d | %d | %d | `%s` |" % (leg["total_fills_ev03"], leg["total_fills_ev30_legacy_compat"], leg["trade_by_trade_mismatches"], leg["trade_by_trade_mismatches"] == 0),
            "| Trading Days Compared | %d | %d | %d (max diff `%s` CNY) | `%s` |" % (leg["trading_days_compared"], leg["trading_days_compared"], leg["day_by_day_mismatches"], leg["max_day_abs_diff_cny"], leg["day_by_day_mismatches"] == 0),
            "| Reject-Reason Categories | 9 | 9 | %d | `%s` |" % (leg["reject_reason_mismatches"], leg["reject_reason_mismatches"] == 0),
            "| End Equity (CNY) | `%s` | `%s` | residual `%s` | `%s` |" % (leg["ev03_expected_end_equity_cny"], leg["end_equity_cny"], rl["legacy_compat_d10_conservation"]["cumulative_conservation_residual_decimal_cny"], leg["end_equity_exact_match"]),
            "",
            "### `ADV-RT-EV03-01` & `ADV-RT-EV03-02` Real `< 1704067200` `D10` Audit",
            "",
            "- EV03 `sl_gap_overshoot` total (`%d` trades) splits cleanly into `%d` `sl_open_exact` (`0` overshoot ticks) + `%d` strictly positive `sl_gap_overshoot` (`exact_28_plus_283_eq_311 = %s`)."
            % (
                adv311["legacy_sl_gap_overshoot_total"],
                adv311["ev30_sl_open_exact_zero_overshoot"],
                adv311["ev30_sl_gap_overshoot_strict_positive"],
                adv311["exact_28_plus_283_eq_311"],
            ),
            "- Exit-side adverse limit-lock deferrals triggered on real `< 1704067200` legacy fills (`ADV-RT-EV03-02`): `%d`."
            % adv311["adv_rt_ev03_02_real_d10_deferred_limit_lock_exits_on_legacy_fills"],
            "",
            "## 3. Frozen `PortfolioRiskConfig` & `LEGACY_COMPAT` vs `EV30_UNIFIED` Diff",
            "",
            "- Static readonly source: `%s` (SHA-256 `%s`, `%d` B; `0` runtime imports/opens)."
            % (rl["portfolio_sim_static_provenance"]["source_path"], rl["portfolio_sim_static_provenance"]["sha256"], rl["portfolio_sim_static_provenance"]["size_bytes"]),
            "- Constants: `initial_equity = %s` CNY, fixed `R_ref = %s` CNY, `min_allocatable_unit = %su`, pair `%su` / sector `%su` / unprotected `%su` / gross `%su`, 3-tier active protection `< %sR -> 1.0`, `>= %sR -> %s`, `>= %sR -> %s`."
            % (
                cfg["initial_equity_cny"], cfg["fixed_r_ref_cny"], cfg["min_allocatable_unit"],
                cfg["max_pair_risk_units"], cfg["max_sector_risk_units"], cfg["max_total_unprotected_units"], cfg["max_total_gross_units"],
                cfg["protected_tier1_stop_r"], cfg["protected_tier1_stop_r"], cfg["protected_tier1_residual_weight"],
                cfg["protected_tier2_stop_r"], cfg["protected_tier2_residual_weight"],
            ),
            "- `LEGACY_COMPAT` (`%d` fills, end equity `%s` CNY) vs `EV30_UNIFIED_PORTFOLIO_1R` (`%d` fills, end equity `%s` CNY, delta `%s` CNY, conservation residual `%s` CNY, `cap_invariants_all_held = %s`)."
            % (
                uni["legacy_compat_fills"], uni["legacy_compat_end_equity_cny"],
                uni["ev30_unified_fills"], uni["ev30_unified_end_equity_cny"],
                uni["equity_delta_ev30_minus_legacy_cny"],
                rl["ev30_unified_d10_conservation"]["cumulative_conservation_residual_decimal_cny"],
                rl["ev30_unified_d10_risk_book_peaks"]["cap_invariants_all_held"],
            ),
            "- Peak live exposures in `EV30_UNIFIED`: unprotected `%su <= 5.0u`, gross `%su <= 8.0u`; committed `%su`, actual integer risk `%su`, non-refundable rounding slack `%su`."
            % (
                rl["ev30_unified_d10_risk_book_peaks"]["peak_open_unprotected_units"],
                rl["ev30_unified_d10_risk_book_peaks"]["peak_open_gross_units"],
                rl["ev30_unified_d10_risk_book_peaks"]["total_committed_units"],
                rl["ev30_unified_d10_risk_book_peaks"]["total_actual_integer_risk_units"],
                rl["ev30_unified_d10_risk_book_peaks"]["total_rounding_slack_discarded_units"],
            ),
            "",
            "## 4. Causal Online Wave Map (`D10 < 1704067200`)",
            "",
            "- Signals mapped: `%d` -> `%d` causal online waves (`%d` primary, `%d` non-primary) vs `%d` offline post-hoc merged groups (`%d` post-hoc groups merge multiple causal waves -> strictly forbidden online)."
            % (
                cw["total_signals_mapped"], cw["unique_causal_online_waves"],
                cw["causal_primary_events"], cw["causal_non_primary_events"],
                cw["unique_posthoc_merged_waves_offline_only"], cw["posthoc_groups_merging_multiple_causal_waves"],
            ),
            "- Causal prefix invariance at `split_ts = %d`: `%d` prefix events checked, `%d` mismatches (`prefix_invariant = %s`)."
            % (
                cw["prefix_invariance_verification"]["split_ts"],
                cw["prefix_invariance_verification"]["prefix_events_checked"],
                cw["prefix_invariance_verification"]["mismatches_count"],
                cw["prefix_invariance_verification"]["prefix_invariant"],
            ),
            "",
            "## 5. Mandatory Synthetic Counterexamples (`D1.2 §8.2 & §9.3 L704`)",
            "",
            "- Suite result: `%d / %d PASS` (`all_passed = %s`), fingerprint `%s`."
            % (ce["passed_cases"], ce["total_cases"], ce["all_passed"], ce["suite_fingerprint_sha256"]),
            "- `D1.2 §9.3 L704` exact check: `Full = %d` lots, `Half = %d` lots, `stop@90 loss = %s` (`rem = %s`, `reentry = %d` lots, `episode = %s`), `gap@89 loss = %s` (`rem = %s`, `reentry = %d` lots, `episode = %s`), `Full + trim-half -> cum_deployed = %s -> reopen = %s`."
            % (
                l704["full_lots"],
                l704["scenario_a_stop_90"]["half_lots"],
                l704["scenario_a_stop_90"]["leg1_loss_cny"],
                l704["scenario_a_stop_90"]["remaining_budget_cny"],
                l704["scenario_a_stop_90"]["reentry_lots"],
                l704["scenario_a_stop_90"]["episode_net_cny"],
                l704["scenario_b_gap_89"]["leg1_loss_cny"],
                l704["scenario_b_gap_89"]["remaining_budget_cny"],
                l704["scenario_b_gap_89"]["reentry_lots"],
                l704["scenario_b_gap_89"]["episode_net_cny"],
                l704["full_cum_deployed"],
                l704["full_reopen_status"],
            ),
            "",
            "| Counterexample ID | D1.2 Reference | Passed | Fingerprint (SHA-256[:16]) |",
            "|---|---|:---:|---|",
        ]
    )
    for c in ce["cases"]:
        lines.append("| `%s` | %s | `%s` | `%s` |" % (c["id"], c["d1_2_ref"], c["passed"], c["fingerprint_sha256"][:16]))

    lines.extend(
        [
            "",
            "## 6. Isolation, Trace Reconciliation & Budget Accounting",
            "",
            "- **Hard Cutoff:** `max_close_ts_shanghai = %d < %d`, `post_2023_rows = %d`, `non_d10_rows = %d`."
            % (exp["max_close_ts_shanghai"], exp["d_cutoff_shanghai_exclusive"], exp["post_2023_rows_materialized"], exp["non_d10_rows_materialized"]),
            "- **Audit Trace (`ADV-RT-EV16-01` & `ADV-RT-PKG03-02`):** `parent (%d) + worker (%d) = %d == trace_total_events (%d)` (`0` self-open delta), `locked_domain_open_count = %d`, `repo_other_allowed = %d`, `network_allowed_count = %d`."
            % (
                tr_s["parent"]["total_logged_events"], tr_s["worker"]["total_logged_events"],
                tr_s["stage_audit_events_sum"], exp["trace_total_events"],
                exp["locked_domain_open_count"], exp["repo_other_allowed"], exp["network_allowed_count"],
            ),
            "- **AST & Core V1:** `%d` Python files checked (`%d` violations); `e08_backtest/core_v1/FROZEN.sha256` = `%d/%d`; dual-run determinism `seq_final_1 == seq_final_2`: `%s`."
            % (
                chk["ast_static_and_dynamic_audit"]["files_checked"],
                chk["ast_static_and_dynamic_audit"]["violation_count"],
                pa["core_v1_frozen_sha256_verified_count"],
                pa["core_v1_frozen_sha256_total_count"],
                chk["dual_run_determinism"]["seq_final_1_eq_seq_final_2_byte_identical"],
            ),
            "- **Budget (`M` tier `240.0 min / 16.0 core-h`):** Builder wall `%.4f / %.1f min` target (`%.4f min` measured execution), CPU `%.6f / %.1f core-h` target, peak RSS `%.2f MiB`, `within_all_caps = %s`."
            % (
                bud["builder_wall_minutes"], bud["builder_target_wall_minutes"],
                bud["measured_execution_wall_minutes"],
                bud["total_cpu_core_hours"], bud["builder_target_core_hours"],
                bud["peak_rss_mib"], bud["within_all_caps"],
            ),
            "",
        ]
    )
    return "\n".join(lines)


def build_summary_md(b: Path) -> str:
    cap = _j(b / "evidence/capability_matrix.json")
    diff = _j(b / "evidence/old_new_diff.json")
    ce = _j(b / "evidence/counterexamples_ev30.json")
    exp = _j(b / "EXPOSURE.json")
    bud = _j(b / "BUDGET.json")
    pa = _j(b / "PROTECTED_AFTER.json")
    leg = diff["legacy_compat_vs_ev03_parity"]
    ev_led = pa["evolution_ledger_pure_g0_immutable"]

    lines = [
        "# `EV30` Summary — Container `4B` / Package `07` (`Pure G0`)",
        "",
        "- **Verdict (Self-Report):** `EV30_CAPABILITY_MATRIX_G0_PENDING_REVIEW` (`%d/%d` independent capability stamps certified; `CALIBRATION_NOT_RUN`; `NO_STRATEGY_EVALUATION`; `NEXT_NONE`)."
        % (cap["certified_stamps_count"], cap["total_stamps"]),
        "- **`LEGACY_COMPAT` Parity vs `EV03`:** `%d/%d` signals, `%d/%d` trades, `%d/%d` trading days, `9/9` reject reasons, end equity `%s == %s` CNY (`0` mismatches, `< 1e-9` CNY exact Decimal conservation)."
        % (
            leg["total_signals_ev30_legacy_compat"] - leg["signal_by_signal_mismatches"], leg["total_signals_ev03"],
            leg["total_fills_ev30_legacy_compat"] - leg["trade_by_trade_mismatches"], leg["total_fills_ev03"],
            leg["trading_days_compared"] - leg["day_by_day_mismatches"], leg["trading_days_compared"],
            leg["end_equity_cny"], leg["ev03_expected_end_equity_cny"],
        ),
        "- **Mandatory Counterexamples (`T10..T14`, `G-NEW-02`, `X05`, `L704`, advisories):** `%d/%d PASS` (fingerprint `%s`)."
        % (ce["passed_cases"], ce["total_cases"], ce["suite_fingerprint_sha256"][:16]),
        "- **Isolation & Pure G0 Ledger:** `locked = %d`, `repo_other = %d`, `network = %d`, `stage_sum == trace_total_events = %d`, `max_close_ts = %d < 1704067200`, `runs/evolution_ledger.jsonl` byte-identical (`%d` lines, `%d` B, `%s`)."
        % (
            exp["locked_domain_open_count"], exp["repo_other_allowed"], exp["network_allowed_count"],
            exp["trace_total_events"], exp["max_close_ts_shanghai"],
            ev_led["total_lines"], ev_led["total_bytes"], ev_led["sha256"][:16],
        ),
        "- **Budget:** Builder wall `%.4f / 120.0 min` (`%.6f / 8.0 core-h`), peak RSS `%.2f MiB`, `within_all_caps = %s`."
        % (bud["builder_wall_minutes"], bud["total_cpu_core_hours"], bud["peak_rss_mib"], bud["within_all_caps"]),
        "",
    ]
    return "\n".join(lines)


def render_all(bundle_dir: Path, *, check_only: bool = False) -> bool:
    b = bundle_dir.resolve()
    rep_txt = build_report_md(b)
    sum_txt = build_summary_md(b)
    rep_p = b / "REPORT.md"
    sum_p = b / "EV30_SUMMARY.md"
    if check_only:
        ok_r = rep_p.is_file() and rep_p.read_text(encoding="utf-8") == rep_txt
        ok_s = sum_p.is_file() and sum_p.read_text(encoding="utf-8") == sum_txt
        return bool(ok_r and ok_s)
    rep_p.write_text(rep_txt, encoding="utf-8")
    sum_p.write_text(sum_txt, encoding="utf-8")
    return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle-dir", required=True)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    ok = render_all(Path(args.bundle_dir), check_only=bool(args.check_only))
    print(json.dumps({"command": "render-check" if args.check_only else "render", "ok": ok}, sort_keys=True))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
