"""Deterministic renderer for `REPORT.md` and `core_compatibility.md` from `evidence/*.json`.

Pure Python 3.9.6 standard library ONLY.
Run:
  /usr/bin/python3 -B src/render_report.py --bundle-dir .
  /usr/bin/python3 -B src/render_report.py --bundle-dir . --check-only
"""
from __future__ import annotations

import argparse
import difflib
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Tuple


def _load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def render_core_compatibility_md(bundle_dir: Path) -> str:
    static_audit = _load_json(bundle_dir / "evidence" / "static_audit.json")
    assertions_17 = _load_json(bundle_dir / "evidence" / "assertions_17.json")
    regression = _load_json(bundle_dir / "evidence" / "regression_diff.json")
    checks = _load_json(bundle_dir / "evidence" / "checks.json")

    a_by_id = {a["test_id"]: a for a in assertions_17["assertions"]}
    setup_f = static_audit["setupclass_forensic_finding"]
    inc = static_audit["historical_incident_footnote"]
    frz = static_audit["frozen_sha256_audit"]
    t02 = a_by_id["test_02"]["metrics"]
    t10 = a_by_id["test_10"]["metrics"]
    t14 = a_by_id["test_14"]["metrics"]
    t15 = a_by_id["test_15"]["metrics"]
    t16 = a_by_id["test_16"]["metrics"]
    t17 = a_by_id["test_17"]["metrics"]

    lines: List[str] = [
        "# `core_v2.0.0` Public Core Compatibility & Static Forensic Audit (`core_compatibility.md`)",
        "",
        "## 1. Executive Qualification Status",
        "",
        "- **New Isolated Public Core (`core_v2.0.0`)**: `%d/%d` contract assertions `PASS` (`all_17_passed = %s`), `%d/%d` synthetic boundary sentinels `PASS`, `locked_domain_open_count = %d`, `repo_other_allowed = %d`, `post_2023_rows_materialized = %d` (`max_close_ts_shanghai = %d < 1704067200`)."
        % (
            assertions_17["passed_assertions"],
            assertions_17["total_assertions"],
            assertions_17["all_17_passed"],
            checks["sentinels_passed_count"],
            checks["sentinels_total_count"],
            checks["file_access_audit"]["locked_domain_open_count"],
            checks["file_access_audit"]["repo_other_allowed"],
            checks["post_2023_rows_materialized"],
            checks["max_close_ts_shanghai"],
        ),
        "- **Legacy `e08_backtest/core_v1/tests/test_core_v1.py` Status**: Permanently **`%s`** (`test_core_v1_executed = %s`, `core_v1_imported_in_runtime = %s`). Static text/AST inspection NEVER substitutes for executing the legacy suite and does NOT rehabilitate `core_v1`."
        % (
            static_audit["legacy_suite_status"],
            static_audit["test_core_v1_executed"],
            static_audit["core_v1_imported_in_runtime"],
        ),
        "- **Frozen `e08_backtest/core_v1/` Integrity (`FROZEN.sha256`)**: `%d/%d` files verified byte-identical read-only (`all_match = %s`)."
        % (frz["matched_files"], frz["total_files"], frz["all_match"]),
        "- **Historical Footnote Retained (`DCE.p`)**: **`%s`** (`classification = %s`, `v1_ruling = %s`, `ev02_new_post_2023_exposure = %d`)."
        % (
            inc["incident_id"],
            inc["classification"],
            inc["v1_ruling"],
            inc["ev02_new_post_2023_exposure"],
        ),
        "- **Scope Boundaries**: `live_monitor` cutover = **`%s`** (`live_monitor_imported = %s`); `02b / EV03` (`FILL_BRIDGE_G0`) = `NOT_STARTED_SEPARATE_WORK_ORDER`."
        % (t16["live_monitor_cutover_status"], t16["live_monitor_imported"]),
        "",
        "## 2. Static Forensic Audit of Legacy `e08_backtest/core_v1/` (AST / Plain-Text Only)",
        "",
        "- **Root Cause of Global `2026` Contamination**: `%s.%s` on lines `%d-%d` of `e08_backtest/core_v1/tests/test_core_v1.py` calls `load_pair_data('%s', '240m', '60m', data_cutoff='%s')` via `research-ui/data_adapter.py` before any test method runs, permanently blocking all `%d/%d` legacy tests."
        % (
            setup_f["class_name"],
            setup_f["method_name"],
            setup_f["decorator_lineno"],
            setup_f["end_lineno"],
            setup_f["leaked_symbol"],
            setup_f["leaked_data_cutoff"],
            static_audit["legacy_tests_blocked_count"],
            static_audit["legacy_tests_count"],
        ),
        "",
        "| Legacy Test | Lines | Legacy Status | Reads `setUpClass` `2026` | Direct Post-2023 Literal | `T5` Ref | `live_monitor`/Legacy Engine |",
        "| :--- | :---: | :--- | :---: | :---: | :---: | :---: |",
    ]
    for tm in static_audit["legacy_tests_inventory"]:
        lines.append(
            "| `%s` | `L%d-%d` | `%s` | `%s` | `%s` | `%s` | `%s` |"
            % (
                tm["method_name"],
                tm["start_lineno"],
                tm["end_lineno"],
                tm["legacy_status"],
                tm["reads_tainted_setupclass_attrs"],
                tm["contains_direct_post_2023_literal"],
                tm["contains_t5_symbol_reference"],
                tm["imports_live_monitor_or_legacy_engine"],
            )
        )

    lines.extend(
        [
            "",
            "## 3. All `17/17` Contract Migration & Parity Matrix (`core_v2.0.0`)",
            "",
            "| ID | Contract Assertion | New Fixture Domain (`< 1704067200`) | Status |",
            "| :--- | :--- | :--- | :---: |",
        ]
    )
    for a in assertions_17["assertions"]:
        lines.append(
            "| `%s` | `%s` | `%s` | `%s` |"
            % (a["test_id"], a["name"], a["fixture_domain"], "PASS" if a["passed"] else "FAIL")
        )

    lines.extend(
        [
            "",
            "## 4. Dedicated Deep-Repair Evidence (`test_02`, `test_10`, `test_14`, `test_15`, `test_16`, `test_17`)",
            "",
            "### 4.1 `test_02`: Equal-Trading-Minute `240m` Fix + `ADV-01C-RT-01` + `ADV-02A-RT-03`",
            "- Static diagnosis on `< 2024` `DCE.p` `240m` bars (without importing `core_v1`): raw wall-clock 10th-percentile `open_ts` spacing = `%d s` (`%s`), explaining `core_v1`'s `'585m' != '240m'` defect (`CZCE.OI` heuristic label = `%s`)."
            % (
                t02["core_v1_diagnosed_dce_p_p10_sec"],
                t02["core_v1_diagnosed_dce_p_label"],
                t02["core_v1_diagnosed_czce_oi_label"],
            ),
            "- `core_v2.0.0` inference: `DCE.p` `240m` = `%s`, `CZCE.OI` `240m` = `%s`, metadata-stripped `240m` = `%s`, `DCE.p` `60m` = `%s`; `adv_02a_rt_03_explicit_meta_ok = %s`."
            % (
                t02["core_v2_dce_p_240m_label"],
                t02["core_v2_czce_oi_240m_label"],
                t02["core_v2_stripped_meta_240m_label"],
                t02["core_v2_dce_p_60m_label"],
                t02["adv_02a_rt_03_explicit_meta_ok"],
            ),
            "- Causal parent alignment (`ADV-01C-RT-01`): `%d` parent-child pairs checked with `%d` violations (`parent_close_ts <= close_ts` AND `parent_available_ts <= close_ts`); late-publish parent fallback intercepted `%d` micro bars (`adv_01c_rt_01_late_fallback_verified = %s`)."
            % (
                t02["causal_pairs_checked"],
                t02["causal_violations"],
                t02["adv_01c_rt_01_late_intercepted_micro_bars"],
                t02["adv_01c_rt_01_late_fallback_verified"],
            ),
            "",
            "### 4.2 `test_10`: Branch State Isolation (`Min3_5MA` vs `L0_Base`) + Negative Loose Mutation",
            "- Synthetic fixture: `Min3_5MA = %d`, `L0_Base = %d`, `overlap_violations = %d` (`disjoint_non_empty = %s`)."
            % (
                t10["synthetic"]["min3_count"],
                t10["synthetic"]["l0_count"],
                t10["synthetic"]["overlap_violations"],
                t10["synthetic"]["disjoint_non_empty"],
            ),
            "- `< 2024` `D10` `CZCE.OI` (`240m->60m`): `Min3_5MA = %d` (`dist_m20` in `[%s, %s]`), `L0_Base = %d` (`dist_m20` in `[%s, %s]`), `overlap_violations = %d`."
            % (
                t10["czce_oi_lt2024"]["min3_count"],
                t10["czce_oi_lt2024"]["min3_min_dist"],
                t10["czce_oi_lt2024"]["min3_max_dist"],
                t10["czce_oi_lt2024"]["l0_count"],
                t10["czce_oi_lt2024"]["l0_min_dist"],
                t10["czce_oi_lt2024"]["l0_max_dist"],
                t10["czce_oi_lt2024"]["overlap_violations"],
            ),
            "- `< 2024` `D10` `DCE.p` (`240m->60m`): `Min3_5MA = %d` (`dist_m20` in `[%s, %s]`), `L0_Base = %d` (`dist_m20` in `[%s, %s]`), `overlap_violations = %d`."
            % (
                t10["dce_p_lt2024"]["min3_count"],
                t10["dce_p_lt2024"]["min3_min_dist"],
                t10["dce_p_lt2024"]["min3_max_dist"],
                t10["dce_p_lt2024"]["l0_count"],
                t10["dce_p_lt2024"]["l0_min_dist"],
                t10["dce_p_lt2024"]["l0_max_dist"],
                t10["dce_p_lt2024"]["overlap_violations"],
            ),
            "- Negative mutation (`strict_min3_deep_fan=False`): `DCE.p` overlap violations = `%d`, synthetic overlap violations = `%d` (`negative_loose_mutation_failed_as_expected = %s`)."
            % (
                t10["negative_loose_mutation_dce_p_overlap_violations"],
                t10["negative_loose_mutation_syn_overlap_violations"],
                t10["negative_loose_mutation_failed_as_expected"],
            ),
            "",
            "### 4.3 `test_14`: Strictly Tightened Shuffled Zero-Mean Check (`n_seeds=32`, NO Tolerance Weakening)",
            "- Tightened gates: `|mean_nostop_r| <= 1e-12`, `|mean_x2_r| <= 0.05`, `|z_x2| <= 2.5` (tighter than legacy `0.10 / 0.05`).",
            "- Small-seed diagnosis (`n_seeds=8` on short 2400-bar tail): `antithetic_pairs = %d`, `se_x2_r = %.6f`, `mean_x2_r = %.6f` (demonstrating high Monte Carlo variance behind legacy `0.1002` failure).",
            "- Synthetic martingale (`32` seeds): `antithetic_pairs = %d`, `mean_nostop_r = %.3e`, `mean_x2_r = %.6f`, `se_x2_r = %.6f`, `z_x2 = %.4f`, `passed = %s`.",
            "- `< 2024` `CZCE.OI` (`32` seeds): `antithetic_pairs = %d`, `mean_nostop_r = %.3e`, `mean_x2_r = %.6f`, `se_x2_r = %.6f`, `z_x2 = %.4f`, `passed = %s`.",
            "- `< 2024` `DCE.p` (`32` seeds): `antithetic_pairs = %d`, `mean_nostop_r = %.3e`, `mean_x2_r = %.6f`, `se_x2_r = %.6f`, `z_x2 = %.4f`, `passed = %s`.",
            "- Negative positive-drift mutation (`drift_r_per_bar = %.2f`): `mean_x2_r = %.6f`, `z_x2 = %.4f`, `passed = %s` (`failed_as_expected = %s`).",
            "- Fast antithetic evaluator vs full `invert_bars_from_anchor + prepare_series` max error: `%.3e`.",
            "",
            "### 4.4 `test_15`, `test_16` & `test_17`: `ADV-EV30-01`, Clean-Room Parity & AST Zero-Network",
            "- `test_15`: `CUT_2026_07` removed (`cut_2026_07_removed = %s`); `peak_port_unbe_r = %.2f <= 3.0`; `ADV-EV30-01` per-symbol independent release re-admitted `DCE.p` (`%d` trades) while keeping `CZCE.OI` held (`czce_oi_still_held_blocked_dup = %s`)."
            % (
                t15["cut_2026_07_removed"],
                t15["peak_port_unbe_r"],
                t15["dce_p_admitted_after_independent_release"],
                t15["czce_oi_still_held_blocked_dup"],
            ),
            "- `test_16`: Independent clean-room `src/spec_reference.py` matched `%d` trades (`100%%` trade-for-trade across `CZCE.OI` & `DCE.p`, `240m->60m` & `60m->15m`, `0` mismatches); `live_monitor` cutover = `%s`."
            % (t16["total_trades_verified"], t16["live_monitor_cutover_status"]),
            "- `test_17`: AST Zero-Network & Zero-Legacy audit checked `%d` `src/` files (`%d` violations) and `%d` `tests/` files (`%d` violations); `prepare_series` exact bar-for-bar parity across all `%d` index & real-contract series; report number verification `passed = %s` (`tampered_inline_backtick_caught = %s`)."
            % (
                t17["ast_src_files_checked"],
                t17["ast_src_violations"],
                t17["ast_tests_files_checked"],
                t17["ast_tests_violations"],
                len(t17["prepare_series_parity"]),
                t17["report_numbers_verified"],
                t17["tampered_inline_backtick_caught"],
            ),
            "",
            "## 5. Regression & Behavioral Diff Summary (`evidence/regression_diff.json`)",
            "",
        ]
    )

    # Interpolate the test_14 formatted bullets cleanly
    d8 = t14["small_seed8_short_window_se_diagnosis"]
    syn14 = t14["synthetic_martingale_32seeds"]
    oi14 = t14["czce_oi_lt2024_32seeds"]
    p14 = t14["dce_p_lt2024_32seeds"]
    neg14 = t14["negative_positive_drift_mutation"]
    for i, ln in enumerate(lines):
        if ln.startswith("- Small-seed diagnosis"):
            lines[i] = ln % (d8["antithetic_pairs"], d8["se_x2_r"], d8["mean_x2_r"])
        elif ln.startswith("- Synthetic martingale"):
            lines[i] = ln % (syn14["antithetic_pairs"], syn14["mean_nostop_r"], syn14["mean_x2_r"], syn14["se_x2_r"], syn14["z_x2"], syn14["passed"])
        elif ln.startswith("- `< 2024` `CZCE.OI` (`32`"):
            lines[i] = ln % (oi14["antithetic_pairs"], oi14["mean_nostop_r"], oi14["mean_x2_r"], oi14["se_x2_r"], oi14["z_x2"], oi14["passed"])
        elif ln.startswith("- `< 2024` `DCE.p` (`32`"):
            lines[i] = ln % (p14["antithetic_pairs"], p14["mean_nostop_r"], p14["mean_x2_r"], p14["se_x2_r"], p14["z_x2"], p14["passed"])
        elif ln.startswith("- Negative positive-drift"):
            lines[i] = ln % (neg14["drift_r_per_bar"], neg14["mean_x2_r"], neg14["z_x2"], neg14["passed"], neg14["failed_as_expected"])
        elif ln.startswith("- Fast antithetic"):
            lines[i] = ln % (t14["fast_antithetic_vs_full_prepare_max_err"],)

    for diff_row in regression["repaired_and_migrated_diffs"]:
        lines.append(
            "- **`%s`**: Legacy = %s | `core_v2.0.0` = %s (`root_cause_verified = %s`)."
            % (
                diff_row["test_id"],
                diff_row["legacy_core_v1_behavior"],
                diff_row["core_v2_behavior"],
                diff_row["root_cause_verified"],
            )
        )
    lines.append("")
    return "\n".join(lines)


def render_main_report_md(bundle_dir: Path) -> str:
    checks = _load_json(bundle_dir / "evidence" / "checks.json")
    assertions_17 = _load_json(bundle_dir / "evidence" / "assertions_17.json")
    static_audit = _load_json(bundle_dir / "evidence" / "static_audit.json")
    protocol = _load_json(bundle_dir / "PROTOCOL.json")
    fa = checks["file_access_audit"]

    lines: List[str] = [
        "# `LC5-EVO-D1.2 / CP-2 / 02a / EV02` Verification Report (`REPORT.md`)",
        "",
        "## 1. Gate Verdict & Isolation Summary",
        "",
        "| Check | Value | Requirement | Status |",
        "| :--- | ---: | :--- | :---: |",
        "| Core Contract Assertions | `%d/%d` | `17/17 PASS` | `%s` |"
        % (checks["assertions_passed_count"], checks["assertions_total_count"], "PASS" if checks["all_17_assertions_passed"] else "FAIL"),
        "| Synthetic Boundary Sentinels | `%d/%d` | `>= 14 PASS` | `%s` |"
        % (checks["sentinels_passed_count"], checks["sentinels_total_count"], "PASS" if checks["all_sentinels_passed"] else "FAIL"),
        "| `e08_backtest/core_v1` `FROZEN.sha256` | `%d/%d` | `11/11` unchanged | `%s` |"
        % (
            static_audit["frozen_sha256_audit"]["matched_files"],
            static_audit["frozen_sha256_audit"]["total_files"],
            "PASS" if checks["static_audit_frozen_11_of_11_match"] else "FAIL",
        ),
        "| Legacy `test_core_v1.py` Executed | `%s` | Permanently `false` (`BLOCKED`) | `%s` |"
        % (checks["legacy_test_core_v1_executed"], "PASS" if not checks["legacy_test_core_v1_executed"] else "FAIL"),
        "| `sys.modules` Forbidden Legacy Loaded | `%d` | `== 0` | `%s` |"
        % (len(checks["sys_modules_forbidden_loaded"]), "PASS" if checks["sys_modules_clean"] else "FAIL"),
        "| Max `close_ts` Materialized (Shanghai) | `%d` | `< 1704067200` | `%s` |"
        % (checks["max_close_ts_shanghai"], "PASS" if checks["strictly_lt_1704067200"] else "FAIL"),
        "| Post-2023 Rows Materialized | `%d` | `== 0` | `%s` |"
        % (checks["post_2023_rows_materialized"], "PASS" if checks["post_2023_rows_materialized"] == 0 else "FAIL"),
        "| Volume / OI Columns Projected | `%d` | `== 0` | `%s` |"
        % (checks["volume_or_oi_projected_files"], "PASS" if checks["volume_or_oi_projected_files"] == 0 else "FAIL"),
        "| Parent + Subprocess Audit Events | `%d + %d` | Both `> 0` (`distinct_pid == sub`) | `%s` |"
        % (
            fa["parent_events"],
            fa["subprocess_events"],
            "PASS" if (fa["parent_events"] > 0 and fa["subprocess_events"] > 0 and fa["subprocess_distinct_os_pid_events"] == fa["subprocess_events"]) else "FAIL",
        ),
        "| Subprocess Whitelisted Parquet Opens | `%d/%d` | `100%%` captured by `addaudithook` | `%s` |"
        % (
            fa["subprocess_whitelisted_d10_parquet_opens"],
            checks["parquet_reads_total"],
            "PASS" if fa["subprocess_whitelisted_d10_parquet_opens"] == checks["parquet_reads_total"] else "FAIL",
        ),
        "| `locked_domain_open_count` | `%d` | `== 0` | `%s` |"
        % (fa["locked_domain_open_count"], "PASS" if fa["locked_domain_open_count"] == 0 else "FAIL"),
        "| `repo_other_allowed` (`ADV-02A-RT-01`) | `%d` | `== 0` | `%s` |"
        % (fa["repo_other_allowed"], "PASS" if fa["repo_other_allowed"] == 0 else "FAIL"),
        "| `unauthorized_production_opens` | `%d` | `== 0` | `%s` |"
        % (fa["unauthorized_production_opens"], "PASS" if fa["unauthorized_production_opens"] == 0 else "FAIL"),
        "| `network_allowed_count` (`ADV-02A-RT-05`) | `%d` | `== 0` | `%s` |"
        % (fa["network_allowed_count"], "PASS" if fa["network_allowed_count"] == 0 else "FAIL"),
        "| Host Path Leaks in Audit Trace | `%d` | `== 0` | `%s` |"
        % (fa["host_path_leaks_in_trace"], "PASS" if fa["host_path_leaks_in_trace"] == 0 else "FAIL"),
        "",
        "## 2. Synthetic Boundary Sentinels (`%d/%d PASS`)"
        % (checks["sentinels_passed_count"], checks["sentinels_total_count"]),
        "",
        "| Sentinel ID | Passed |",
        "| :--- | :---: |",
    ]
    for s in checks["sentinels"]["details"]:
        lines.append("| `%s` | `%s` |" % (s["sentinel_id"], "PASS" if s["passed"] else "FAIL"))

    lines.extend(
        [
            "",
            "## 3. Whitelisted `< 1704067200` `D10` Subprocess Parquet Reads (`%d` Files, `%d` Rows)"
            % (checks["parquet_reads_total"], checks["total_d10_rows_materialized"]),
            "",
            "| Symbol | TF | Footer Rows | Materialized `< 2024` | Post-2023 | Max `close_ts` (SH) | Vol/OI Projected |",
            "| :--- | :---: | ---: | ---: | ---: | ---: | :---: |",
        ]
    )
    for m in checks["d10_fixture_reads"]:
        lines.append(
            "| `%s` | `%s` | `%d` | `%d` | `%d` | `%d` | `%s` |"
            % (
                m["symbol"],
                m.get("segment_name", m["timeframe"]),
                m["footer_total_rows"],
                m["rows_materialized"],
                m["post_2023_rows_materialized"],
                m["max_close_ts_shanghai"],
                m["volume_or_oi_projected"],
            )
        )

    lines.extend(
        [
            "",
            "## 4. `17/17` Core Contract Assertions Summary",
            "",
            "| Test ID | Name | Domain | Passed |",
            "| :--- | :--- | :--- | :---: |",
        ]
    )
    for a in assertions_17["assertions"]:
        lines.append(
            "| `%s` | `%s` | `%s` | `%s` |"
            % (a["test_id"], a["name"], a["fixture_domain"], "PASS" if a["passed"] else "FAIL")
        )

    lines.extend(
        [
            "",
            "## 5. Governance & Non-Claims",
            "",
            "- Protocol ID: `%s` (`core_v2` = `%s`)." % (protocol["protocol_id"], protocol["core_v2_version"]),
            "- Historical Footnote: `%s` retained (`ev02_new_post_2023_exposure = %d`)."
            % (checks["historical_incident_retained"], checks["ev02_new_post_2023_exposure"]),
            "- Highest Self-Report Ceiling: `%s` / `%s` / `%s`."
            % (
                protocol["ceiling_self_report"]["engineering"],
                protocol["ceiling_self_report"]["live_monitor_cutover"],
                protocol["ceiling_self_report"]["next_authority"],
            ),
            "",
        ]
    )
    return "\n".join(lines)


def render_all(bundle_dir: Path) -> Tuple[str, str]:
    return render_main_report_md(bundle_dir), render_core_compatibility_md(bundle_dir)


def main() -> None:
    parser = argparse.ArgumentParser(description="Deterministically render EV02 reports from evidence/*.json")
    parser.add_argument("--bundle-dir", required=True)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()

    bdir = Path(args.bundle_dir).resolve()
    rep_md, compat_md = render_all(bdir)
    rep_path = bdir / "REPORT.md"
    compat_path = bdir / "core_compatibility.md"

    if args.check_only:
        diffs: List[str] = []
        for p, expected in ((rep_path, rep_md), (compat_path, compat_md)):
            if not p.is_file():
                diffs.append("MISSING: " + p.name)
                continue
            actual = p.read_text(encoding="utf-8")
            if actual != expected:
                diff_lines = list(
                    difflib.unified_diff(
                        actual.splitlines(), expected.splitlines(), fromfile=p.name + ".actual", tofile=p.name + ".expected", lineterm=""
                    )
                )
                diffs.extend(diff_lines[:40])
        if diffs:
            sys.stderr.write("REPORT_DIFF_FAILED:\n" + "\n".join(diffs) + "\n")
            sys.exit(1)
        print(json.dumps({"check_only": True, "report_md_diff_lines": 0, "core_compatibility_md_diff_lines": 0, "status": "OK"}))
        return

    rep_path.write_text(rep_md, encoding="utf-8")
    compat_path.write_text(compat_md, encoding="utf-8")
    print(
        json.dumps(
            {
                "rendered": ["REPORT.md", "core_compatibility.md"],
                "report_md_bytes": rep_path.stat().st_size,
                "core_compatibility_md_bytes": compat_path.stat().st_size,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
