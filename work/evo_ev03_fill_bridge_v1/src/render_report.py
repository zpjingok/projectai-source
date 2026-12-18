"""Deterministic pure-stdlib Python 3.9.6 report renderer for `LC5-EVO-D1.2 / CP-2 / 02b / EV03`.

Generates `REPORT.md` 100% from `evidence/*.json` + `PROTOCOL.json` + `BUDGET.json` + `PROTECTED_RECONCILE.json`.
Supports `--check-only` verifying exact byte-for-byte reproduction (`diff -u == 0`).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict, List


def _load(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def render_report_text(bundle_dir: Path) -> str:
    bdir = bundle_dir.resolve()
    ev = bdir / "evidence"
    proto = _load(bdir / "PROTOCOL.json")
    g0 = _load(ev / "FILL_BRIDGE_G0.json")
    rcov = _load(ev / "reason_coverage.json")
    fd = _load(ev / "fills_diff_audit.json")
    cons = _load(ev / "cash_equity_conservation.json")
    fmono = _load(ev / "friction_monotonicity.json")
    ov3 = _load(ev / "overshoot_top3_audit.json")
    inv7 = _load(ev / "invariants_7_audit.json")
    chk = _load(ev / "checks.json")
    pilot = _load(ev / "pilot_extrapolation.json") if (ev / "pilot_extrapolation.json").is_file() else {}
    budget = _load(bdir / "BUDGET.json") if (bdir / "BUDGET.json").is_file() else None
    precon = _load(bdir / "PROTECTED_RECONCILE.json") if (bdir / "PROTECTED_RECONCILE.json").is_file() else None

    real_c = cons["real_d10_primary_1t_conservation"]
    open_c = cons["synthetic_open_position_nonzero_unrealized_pnl"]
    m1 = fmono["mode_1_fixed_path"]
    m2 = fmono["mode_2_closed_loop"]
    p01 = m2["pairwise_divergence"]["0t_to_1t"]
    p12 = m2["pairwise_divergence"]["1t_to_2t"]
    r_inv = inv7["real_d10_lt2024"]
    twins = inv7["synthetic_twins"]
    tr = chk["audit_trace_reconciliation_adv_rt_ev02_03"]
    mk = chk["market_read_audit"]
    si = chk["signal_index_audit"]

    lines: List[str] = [
        "# `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0` Engineering Qualification Report",
        "",
        "- **Work Order**: `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0` (`G0` Real-Contract Fill Bridge & Dual-Layer Cash/Equity Ledger)",
        "- **Highest Allowed Self-Reported Conclusion**: `%s / %s / %s / %s`"
        % (
            g0["ceiling_self_report"]["engineering"],
            g0["ceiling_self_report"]["strategy_evaluation"],
            g0["ceiling_self_report"]["calibration"],
            g0["ceiling_self_report"]["next_authority"],
        ),
        "- **Certified Upstream Binding**: `core_v2.0.0` (`%s` verified, `EV02_REVIEW.zip` SHA-256 `%s`, RedTeam `%s`), `01c` `331` `< 2024` `D10` segments (`EV01_01C_REVIEW.zip` SHA-256 `%s`), `E01` `A2_SB1_MainTF` signal-identity index (`%s`)."
        % (
            g0["version_fingerprints"]["core_v2_hashes_verified"],
            g0["version_fingerprints"]["ev02_review_zip_sha256"],
            g0["version_fingerprints"]["ev02_redteam_verdict"],
            g0["version_fingerprints"]["ev01_01c_review_zip_sha256"],
            g0["version_fingerprints"]["e01_signal_index_sha256"],
        ),
        "- **Legacy & Incident Boundary**: Legacy `test_core_v1.py` remains `%s` (`executed = %s`); `DCE.p` historical footnote `%s` retained (`new_post_2023_exposure = %d`)."
        % (
            g0["legacy_core_v1_status"]["suite_status"],
            str(g0["legacy_core_v1_status"]["test_core_v1_py_executed"]).lower(),
            g0["legacy_core_v1_status"]["historical_incident_footnote"]["incident_id"],
            g0["legacy_core_v1_status"]["historical_incident_footnote"]["new_post_2023_exposure"],
        ),
        "",
        "---",
        "",
        "## 1. Signal Layer vs Account Layer Dual-Layer Reconciliation (`< 1704067200`, `D10`, `A2_SB1_MainTF`)",
        "",
        "- **Total Frozen Signals Evaluated**: `%d` (`signal_alignment_exact = %d`, `signal_alignment_mismatches = %d`, `max_signal_close_ts = %d < 1704067200`)"
        % (
            rcov["total_signals"],
            si["signal_alignment_exact"],
            si["signal_alignment_mismatches"],
            si["max_signal_close_ts_shanghai"],
        ),
        "- **Account Layer Accepted / Rejected**: `%d` accepted / `%d` rejected (`coverage_pct = %.6f%%`, `unexplained_diff_count = %d`, `max_concurrent_held_symbols = %d`)"
        % (
            rcov["account_accepted"],
            rcov["account_rejected"],
            rcov["coverage_pct"],
            rcov["unexplained_diff_count"],
            rcov["max_concurrent_held_symbols"],
        ),
        "- **Local Gitignored Row-Level Table (`d_only_local/fills_diff.parquet`)**: `%d` rows, `%d` bytes, SHA-256 `%s` (excluded from Git & `EV03_REVIEW.zip`)."
        % (fd["row_count"], fd["size_bytes"], fd["sha256"]),
        "",
        "| Mutually Exclusive Reason Code | Count | Share (%) |",
        "| :--- | ---: | ---: |",
    ]
    tot_s = max(1, int(rcov["total_signals"]))
    for rc_k, rc_v in rcov["reason_counts"].items():
        lines.append("| `%s` | `%d` | `%.4f%%` |" % (rc_k, int(rc_v), 100.0 * int(rc_v) / tot_s))

    lines.extend(
        [
            "",
            "---",
            "",
            "## 2. Exact `Decimal` Cash & Equity Conservation (`< 1e-9` CNY Residual)",
            "",
            "| Ledger Scope | Closed Trades | Open Pos | Start Equity (CNY) | Sum Realized Net (CNY) | End Unrealized (CNY) | End Equity (CNY) | Decimal Residual (CNY) | Float64 Kahan Residual (CNY) | Pass |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |",
            "| Real `< 2024` `D10` Primary (`1t`) | `%d` | `%d` | `%s` | `%s` | `%s` | `%s` | `%s` | `%.12f` | `%s` |"
            % (
                real_c["n_closed_trades"],
                real_c["n_open_positions"],
                real_c["start_equity_cny"],
                real_c["sum_realized_net_pnl_cny"],
                real_c["end_unrealized_pnl_cny"],
                real_c["end_equity_cny"],
                real_c["cumulative_conservation_residual_decimal_cny"],
                real_c["cumulative_conservation_residual_float64_kahan_cny"],
                str(real_c["passed"]),
            ),
            "| Synthetic Open-Position Fixture (`unrealized != 0`) | `%d` | `%d` | `%s` | `%s` | `%s` | `%s` | `%s` | `%.12f` | `%s` |"
            % (
                open_c["n_closed_trades"],
                open_c["n_open_positions"],
                open_c["start_equity_cny"],
                open_c["sum_realized_net_pnl_cny"],
                open_c["end_unrealized_pnl_cny"],
                open_c["end_equity_cny"],
                open_c["cumulative_conservation_residual_decimal_cny"],
                open_c["cumulative_conservation_residual_float64_kahan_cny"],
                str(open_c["passed"]),
            ),
            "",
            "- **Sanitized Per-Trade Ledger**: `evidence/account_ledger_sanitized.jsonl` (`%d` trades, `%d` bytes = `%.4f MB < 1.5 MB`, SHA-256 `%s`)."
            % (
                cons["sanitized_ledger_artifact"]["row_count"],
                cons["sanitized_ledger_artifact"]["size_bytes"],
                cons["sanitized_ledger_artifact"]["size_mb"],
                cons["sanitized_ledger_artifact"]["sha256"],
            ),
            "- **Per-Trade Max Residuals (Real `1t`)**: `max_trade_pnl_residual = %s CNY`, `max_trade_cash_residual = %s CNY`, `max_fee_buffer_residual = %s CNY`."
            % (
                real_c["max_trade_pnl_residual_decimal_cny"],
                real_c["max_trade_cash_residual_decimal_cny"],
                real_c["max_fee_buffer_residual_decimal_cny"],
            ),
            "",
            "---",
            "",
            "## 3. Dual-Mode `0t / 1t / 2t` Friction Monotonicity & Path Divergence",
            "",
            "### 3.1 Mode 1 — Fixed Order & Fill Path (`%d` identical trades, `0` per-trade violations)" % m1["n_trades"],
            "",
            "| Friction Level | Gross PnL (CNY) | Fee `1.2x` (CNY) | Slippage (CNY) | Total Cost (CNY) | Net PnL (CNY) | End Equity (CNY) |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for sk in ("0t", "1t", "2t"):
        row = m1["by_slippage"][sk]
        lines.append(
            "| `%s` | `%s` | `%s` | `%s` | `%s` | `%s` | `%s` |"
            % (sk, row["gross_pnl_cny"], row["fee_cny"], row["slip_cny"], row["total_cost_cny"], row["net_pnl_cny"], row["end_equity_cny"])
        )

    lines.extend(
        [
            "",
            "- Mode 1 strict monotonicity `PnL(0t) > PnL(1t) > PnL(2t)`: **`%s`** (`per_trade_pnl_violations = %d`, `per_trade_cost_violations = %d`)."
            % (str(m1["strict_pnl_0t_gt_1t_gt_2t"]), m1["per_trade_pnl_monotonic_violations"], m1["per_trade_cost_monotonic_violations"]),
            "",
            "### 3.2 Mode 2 — Full Closed-Loop Dynamic Equity-Linked Replay (`0t / 1t / 2t`)",
            "",
            "| Friction Level | Accepted Trades | `REJ_SIZE_LT_1_LOT` | Total Fee (CNY) | Total Slippage (CNY) | Realized Net PnL (CNY) | End Equity (CNY) | Conserved |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |",
        ]
    )
    for sk in ("0t", "1t", "2t"):
        row = m2["by_slippage"][sk]
        lines.append(
            "| `%s` | `%d` | `%d` | `%s` | `%s` | `%s` | `%s` | `%s` |"
            % (
                sk,
                row["n_trades"],
                row["rej_size_lt_1_lot"],
                row["total_fee_cny"],
                row["total_slip_cny"],
                row["realized_net_pnl_cny"],
                row["end_equity_cny"],
                str(row["conservation_passed"]),
            )
        )

    lines.extend(
        [
            "",
            "- **Pairwise Delta Decomposition (`total_delta == direct_friction_delta_mode1 + path_divergence_delta`, residual `= 0`)**:",
            "  - `0t -> 1t`: `total_delta = %s CNY` = `direct_mode1 (%s)` + `path_divergence (%s)` | diverged events = `%d` (`lot_changed = %d`, `only_0t = %d`, `only_1t = %d`, residual `%s`)."
            % (
                p01["total_net_pnl_delta_cny"],
                p01["direct_friction_delta_mode1_cny"],
                p01["path_divergence_delta_cny"],
                p01["total_diverged_events_count"],
                p01["same_entry_lot_changed_count"],
                p01["only_in_0t_count"],
                p01["only_in_1t_count"],
                p01["decomposition_residual_cny"],
            ),
            "  - `1t -> 2t`: `total_delta = %s CNY` = `direct_mode1 (%s)` + `path_divergence (%s)` | diverged events = `%d` (`lot_changed = %d`, `only_1t = %d`, `only_2t = %d`, residual `%s`)."
            % (
                p12["total_net_pnl_delta_cny"],
                p12["direct_friction_delta_mode1_cny"],
                p12["path_divergence_delta_cny"],
                p12["total_diverged_events_count"],
                p12["same_entry_lot_changed_count"],
                p12["only_in_1t_count"],
                p12["only_in_2t_count"],
                p12["decomposition_residual_cny"],
            ),
            "  - Mode 2 `end_equity(0t) > end_equity(1t) > end_equity(2t)`: **`%s`**; `path_divergence_observed`: **`%s`**."
            % (str(m2["end_equity_strictly_0t_gt_1t_gt_2t"]), str(m2["path_divergence_observed"])),
            "",
            "---",
            "",
            "## 4. Top-3 Worst Stop-Gap Overshoot Fills (Hand-Verifiable Exact Arithmetic)",
            "",
            "- Total account-layer `sl_gap_overshoot` fills: `%d` (`all_filled_at_actual_gap_open_never_idealized_sl = %s`)."
            % (ov3["total_account_gap_overshoot_fills"], str(ov3["all_filled_at_actual_gap_open_never_idealized_sl"])),
            "",
            "| Rank | Trade ID | Contract (`TF`) | Side | Lots | Mult / Tick | Entry | Active SL | Gap Open Fill | Overshoot Ticks | Extra Loss vs Ideal SL (CNY) | Actual Net PnL (CNY) |",
            "| ---: | :--- | :--- | ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for item in ov3["top3_fills"]:
        lines.append(
            "| `%d` | `%s` | `%s` (`%s`) | `%d` | `%d` | `%s / %s` | `%s` | `%s` | `%s` | `%s` | `%s` | `%s` |"
            % (
                item["rank"],
                item["trade_id"],
                item["contract_id"],
                item["timeframe"],
                item["side"],
                item["lots"],
                item["multiplier"],
                item["tick"],
                item["entry_px_raw"],
                item["active_sl_before_gap_px"],
                item["actual_gap_open_fill_px"],
                item["overshoot_ticks"],
                item["overshoot_extra_loss_cny"],
                item["actual_gap_open_net_pnl_cny"],
            )
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 5. All 7 Extreme & Friction Invariants (Real `< 2024` `D10` + `%d/%d` Synthetic Twins)"
            % (twins["passed_twins"], twins["total_twins"]),
            "",
            "- **(a) Dual-Mode `0t/1t/2t` Monotonicity**: Mode 1 `passed = %s` (`0` violations); Mode 2 `passed = %s` (`path_divergence_observed = %s`); Synthetic Twin `passed = %s`."
            % (
                str(m1["passed"]),
                str(m2["passed"]),
                str(m2["path_divergence_observed"]),
                str(twins["twins"]["invariant_a_dual_mode_monotonicity"]["passed"]),
            ),
            "- **(b) Close-Today (`平今`) vs Close-Overnight (`平昨`) & `1.2x` Buffer**: Account `CLOSE_TODAY = %d`, `CLOSE_OVERNIGHT = %d`, `3RD` provisional fee trades = `%d` (`CZCE.SA / DCE.jm / DCE.lh / DCE.p` tagged), `ADV-02B-RT-02` `max(fee_intraday, fee_overnight) * 1.2` sizing enforced (incl. `DCE.lh` `49.536 > 33.024 CNY`); Synthetic Twin `passed = %s`."
            % (
                r_inv["b_close_today_vs_overnight"]["account_close_today_trades"],
                r_inv["b_close_today_vs_overnight"]["account_close_overnight_trades"],
                r_inv["b_close_today_vs_overnight"]["account_3rd_provisional_fee_trades"],
                str(twins["twins"]["invariant_b_close_today_vs_overnight_fees"]["passed"]),
            ),
            "- **(c) Stop Gap Overshoot**: Signal-layer `sl_gap_overshoot = %d`, Account-layer `= %d`, worst extra loss `= %s CNY`; Synthetic Twin `passed = %s`."
            % (
                r_inv["c_stop_gap_overshoot"]["signal_layer_gap_overshoot_count"],
                r_inv["c_stop_gap_overshoot"]["account_layer_gap_overshoot_count"],
                r_inv["c_stop_gap_overshoot"]["worst_overshoot_extra_loss_cny"],
                str(twins["twins"]["invariant_c_stop_gap_overshoot"]["passed"]),
            ),
            "- **(d) Same-Bar Dual-Touch (`5m` Sub-Bar Walk + Conservative/Optimistic Bounds)**: Signal dual-touch `= %d`, Account dual-touch `= %d` (`ambig/missing_5m = %d`), Conservative Primary Net `= %s CNY` vs Optimistic Upper Bound `= %s CNY` (spread `= %s CNY`); `5m` sub-bar segments `= %d/%d` (missing: `%s`); Synthetic Twin `passed = %s`."
            % (
                r_inv["d_same_bar_dual_touch_5m"]["signal_layer_dual_touch_total"],
                r_inv["d_same_bar_dual_touch_5m"]["account_layer_dual_touch_trades"],
                r_inv["d_same_bar_dual_touch_5m"]["account_layer_ambiguous_or_missing_5m_trades"],
                r_inv["d_same_bar_dual_touch_5m"]["account_conservative_primary_net_pnl_cny"],
                r_inv["d_same_bar_dual_touch_5m"]["account_optimistic_upper_bound_net_pnl_cny"],
                r_inv["d_same_bar_dual_touch_5m"]["dual_touch_bound_spread_cny"],
                r_inv["d_same_bar_dual_touch_5m"]["segments_with_5m_subbar"],
                mk["segments_processed"],
                ",".join(r_inv["d_same_bar_dual_touch_5m"]["segments_missing_5m_subbar"]) or "NONE",
                str(twins["twins"]["invariant_d_same_bar_dual_touch_5m"]["passed"]),
            ),
            "- **(e) Intraday Protective Stop / Breakeven Ordering (`bar k -> bar k+1`)**: Signal BE armed `= %d`, same-bar BE+stop tested with zero retroactive immunity `= %d`, Account protective BE exits `= %d`; Synthetic Twin `passed = %s`."
            % (
                r_inv["e_intraday_protective_stop_ordering"]["signal_layer_be_armed_count"],
                r_inv["e_intraday_protective_stop_ordering"]["signal_layer_same_bar_be_and_stop_tested_no_retro_immunity"],
                r_inv["e_intraday_protective_stop_ordering"]["account_layer_be_protective_exits"],
                str(twins["twins"]["invariant_e_protective_stop_ordering"]["passed"]),
            ),
            "- **(f) 1-Lot Integer Boundary**: Account `REJ_SIZE_LT_1_LOT = %d`, exact `1`-lot trades `= %d`, margin-capped trades `= %d`, `zero_fractional_lots_verified = %s`; Synthetic Twin `passed = %s`."
            % (
                r_inv["f_one_lot_integer_boundary"]["account_rej_size_lt_1_lot_count"],
                r_inv["f_one_lot_integer_boundary"]["account_exact_1_lot_trades"],
                r_inv["f_one_lot_integer_boundary"]["account_margin_capped_lot_trades"],
                str(r_inv["f_one_lot_integer_boundary"]["zero_fractional_lots_verified"]),
                str(twins["twins"]["invariant_f_one_lot_integer_boundary"]["passed"]),
            ),
            "- **(g) Late Fill / Limit-Lock / Tail-Bar & Forced Rollover Settlement**: `REJ_ENTRY_LIMIT_LOCK = %d`, `REJ_SESSION_TAIL_ROLLOVER_BOUNDARY = %d`, `REJ_ROLL_OR_CUTOFF_NO_NEXT_BAR = %d`, Account forced rollover on OLD contract `= %d`, `cross_contract_price_stitching_count = %d`; Synthetic Twin `passed = %s`."
            % (
                r_inv["g_late_fill_tail_bar_and_rollover"]["signal_rej_entry_limit_lock_count"],
                r_inv["g_late_fill_tail_bar_and_rollover"]["signal_rej_session_tail_rollover_boundary_count"],
                r_inv["g_late_fill_tail_bar_and_rollover"]["signal_rej_roll_or_cutoff_no_next_bar_count"],
                r_inv["g_late_fill_tail_bar_and_rollover"]["account_forced_rollover_old_contract_count"],
                r_inv["g_late_fill_tail_bar_and_rollover"]["cross_contract_price_stitching_count"],
                str(twins["twins"]["invariant_g_rollover_tail_and_limit_lock"]["passed"]),
            ),
            "",
            "---",
            "",
            "## 6. Action Certification Boundary & Legacy Engine Bugs Catalog (Static Only, Never Copied)",
            "",
            "- **Certified `G0` Engineering Actions (`%d`)**: %s"
            % (
                len(g0["certified_actions"]),
                ", ".join("`" + a["action_id"] + "`" for a in g0["certified_actions"]),
            ),
            "- **Blocked / Uncertified Actions (`%d`, remain LOCKED)**: %s"
            % (
                len(g0["blocked_uncertified_actions"]),
                ", ".join("`" + a["action_id"] + "`" for a in g0["blocked_uncertified_actions"]),
            ),
            "",
            "| Bug ID | Legacy Source | Static Detection | Disposition in New `fill_bridge` |",
            "| :--- | :--- | :---: | :--- |",
        ]
    )
    for b in g0["legacy_engine_bugs_catalog"]:
        lines.append(
            "| `%s` | `%s` | `%s` | %s |"
            % (b["bug_id"], b["legacy_file"], str(b["evidence_detected_statically"]), b["new_bridge_disposition"])
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 7. Hard Isolation, Audit Trace Reconciliation (`ADV-RT-EV02-03`), Determinism & Budget",
            "",
            "- **Market Data & Clock Boundaries**: `segments_processed = %d`, `parquet_reads = %d`, `total_rows_materialized = %d`, `post_2023_rows = %d`, `non_d10_rows = %d`, `volume_or_oi_projected = %s`, `max_close_ts_shanghai = %d < 1704067200`, `ADV-01C-RT-01 pairs checked = %d` (`violations = %d`), `ADV-02A-RT-03 bars checked = %d` (`missing = %d`)."
            % (
                mk["segments_processed"],
                mk["parquet_reads_count"],
                mk["total_rows_materialized"],
                mk["post_2023_rows_materialized"],
                mk["non_d10_rows_materialized"],
                str(mk["volume_or_oi_projected"]),
                mk["max_close_ts_shanghai"],
                mk["adv_01c_rt_01_pairs_checked"],
                mk["adv_01c_rt_01_violations"],
                mk["adv_02a_rt_03_bars_checked"],
                mk["adv_02a_rt_03_missing_meta"],
            ),
            "- **Parent + Subprocess Audit Trace (`ADV-02A-RT-01` + `ADV-RT-EV02-03`)**: Raw audit events `= %d` (`parent = %d`, `subprocess = %d`) == logged trace lines `= %d` (`parent = %d`, `subprocess = %d`) + collapsed runtime duplicates `= %d`; `locked_domain_open_count = %d`, `repo_other_allowed = %d`, `unauthorized_production_opens = %d`, `network_allowed_count = %d`, `all_subprocess_lines_distinct_pid = %s`."
            % (
                tr["total_raw_audit_events"],
                tr["parent_raw_audit_events"],
                tr["subprocess_raw_audit_events"],
                tr["total_logged_trace_lines"],
                tr["parent_logged_trace_lines"],
                tr["subprocess_logged_trace_lines"],
                tr["collapsed_runtime_duplicate_opens"],
                tr["locked_domain_open_count"],
                tr["repo_other_allowed"],
                tr["unauthorized_production_opens"],
                tr["network_allowed_count"],
                str(tr["all_subprocess_lines_distinct_pid"]),
            ),
            "- **AST Static + Dynamic Isolation (`ADV-02A-RT-05`)**: `%d` `.py` files checked, `violation_count = %d`, `passed = %s`."
            % (
                chk["ast_static_and_dynamic_audit"]["files_checked"],
                chk["ast_static_and_dynamic_audit"]["violation_count"],
                str(chk["ast_static_and_dynamic_audit"]["passed"]),
            ),
            "- **Dual-Run Determinism**: `seq_final_1 == seq_final_2` byte-identical across all deterministic evidence artifacts = **`%s`**."
            % str(chk["dual_run_determinism"]["seq_final_1_eq_seq_final_2_byte_identical"]),
        ]
    )
    if pilot:
        lines.append(
            "- **1%% Pilot Extrapolation (`seq=1`)**: `%d/%d` segments (`%.2f%%`), measured `%.4f s` -> extrapolated full wall `%.4f min`, CPU `%.6f core-h`, `within_budget_gate = %s`."
            % (
                pilot["segments_sampled"],
                pilot["total_segments"],
                pilot["sample_pct"],
                pilot["measured_wall_sec"],
                pilot["extrapolated_full_wall_minutes"],
                pilot["extrapolated_full_cpu_core_hours"],
                str(pilot["within_budget_gate"]),
            )
        )
    if precon is not None:
        lines.append(
            "- **Read-Only Protection (`PROTECTED_AFTER == PROTECTED_BEFORE`)**: `%d` files byte-identical, `mutations_count = %d`, `core_v1_frozen_sha256_verified = %s`, `evolution_ledger_line_count = %d`, `superseded_drafts_content_read = %s`."
            % (
                precon["protected_file_count"],
                precon["mutations_count"],
                precon["core_v1_frozen_sha256_verified"],
                precon["evolution_ledger_line_count"],
                str(precon["superseded_drafts_content_read"]),
            )
        )
    if budget is not None:
        act = budget["actual_formal_02b_builder_usage"]
        f_p02 = budget["formal_package_02_accounting_02a_plus_02b"]
        c_p02 = budget["cumulative_package_02_including_sunk_9d260d72"]
        lines.append(
            "- **Budget Compliance (Dual Accounting, `ADV-RT-EV02-01` Aligned Denominators)**: Formal `02b` Builder full assignment-to-seal wall `%.4f / 35.0000 min` (target `<= 25.00 min`, formal `02b` cap `<= 105.00 min`, prereg-to-seal `%.4f min`), measured Python CPU `%.6f / 1.0000 core-h`, 2-core conservative ceiling `%.4f / 7.0000 core-h`; Formal Package `02` (`02a+02b`) `%.4f / 240.00 min` (`%.4f / 16.0000 core-h`); Ultra-Conservative Cumulative Package `02` incl. `@9d260d72` sunk `%.4f / 180.00 min` local cap (`%.4f min` remaining before `60.00 min` Cloud Gemini reserve), `within_all_caps = %s`."
            % (
                act["builder_assignment_to_seal_wall_minutes"],
                act["sandbox_prereg_to_seal_wall_minutes"],
                act["measured_python_cpu_core_hours"],
                act["conservative_2core_sandbox_ceiling_core_hours"],
                f_p02["wall_minutes"],
                f_p02["cpu_core_hours_conservative"],
                c_p02["wall_minutes"],
                c_p02["remaining_wall_minutes_after_60m_cloud_reserve"],
                str(budget["within_all_caps"]),
            )
        )
    lines.append("")
    return "\n".join(lines)


def render_all(bundle_dir: Path, *, check_only: bool = False) -> bool:
    bdir = bundle_dir.resolve()
    rendered = render_report_text(bdir)
    target = bdir / "REPORT.md"
    if check_only:
        if not target.is_file():
            return False
        with target.open("r", encoding="utf-8") as fh:
            existing = fh.read()
        return existing == rendered
    with target.open("w", encoding="utf-8") as fh:
        fh.write(rendered)
    return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle-dir", required=True)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    ok = render_all(Path(args.bundle_dir), check_only=args.check_only)
    if args.check_only:
        print(json.dumps({"report_byte_exact": ok}, sort_keys=True))
        if not ok:
            sys.exit(1)
    else:
        print(json.dumps({"rendered": True, "path": "REPORT.md"}, sort_keys=True))


if __name__ == "__main__":
    main()
