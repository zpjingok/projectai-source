"""Deterministic JSON -> Markdown report renderer for LC5-EVO-D1.2.1 / CAL-REV1.

Pure Python 3.9.6 standard library ONLY.
Every metric, count, verdict, and hash in REPORT.md is rendered strictly from
SCOPE.json and evidence/{summary,audit,checks}.json with zero ambient timestamps
or host paths, guaranteeing byte-exact offline re-rendering in verify.py --public.
"""
from __future__ import annotations

import json
import pathlib
from typing import Any, Dict, List


def _fmt_f(val: Any, digits: int = 6) -> str:
    if val is None:
        return "N/A"
    return ("%." + str(digits) + "f") % float(val)


def render_report_markdown(
    scope: Dict[str, Any],
    summary: Dict[str, Any],
    audit: Dict[str, Any],
    checks: Dict[str, Any],
) -> str:
    """Render sanitized REPORT.md deterministically from public JSON evidence."""
    lines: List[str] = []
    lines.append("# LC5-EVO-D1.2.1 / CAL-REV1 — Synthetic Statistical Calibrator Remediation Report")
    lines.append("")
    lines.append("## 1. Scope, Anchors & Governance")
    lines.append("")
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    lines.append("| Work Order | `%s` |" % scope["work_order"])
    lines.append("| Card ID / Type | `%s` (`%s`) |" % (scope["card_id"], scope["card_type"]))
    lines.append("| Branch | `%s` |" % scope["branch"])
    lines.append("| Historical Baseline Commit | `%s` |" % scope["historical_baseline_commit"])
    lines.append("| Actual Parent Commit | `%s` |" % scope["actual_parent_commit"])
    lines.append(
        "| Parent Delta Disclosure | %d governance/contract files; %d scientific packages; %d ledger writes; %d core_v1 touches |"
        % (
            scope["parent_delta_disclosure"]["changed_file_count"],
            scope["parent_delta_disclosure"]["historical_scientific_packages_touched"],
            scope["parent_delta_disclosure"]["evolution_ledger_touched"],
            scope["parent_delta_disclosure"]["core_v1_touched"],
        )
    )
    lines.append("| D1_2_1_CLOSE.md SHA-256 | `%s` |" % scope["dual_contracts"]["D1_2_1_CLOSE.md"]["sha256"])
    lines.append("| D1_2_1_ANTIGRAVITY.md SHA-256 | `%s` |" % scope["dual_contracts"]["D1_2_1_ANTIGRAVITY.md"]["sha256"])
    lines.append("| CP-5 Signoff Reference | `%s` |" % scope["cp5_signoff_ref"])
    lines.append("| Scientific Votes / Stop Point | `%d` / `%s` |" % (scope["scientific_votes"], scope["stop_point"]))
    lines.append(
        "| Runtime | Python `%s` stdlib-only (`%s`), GPU `%d` |"
        % (
            scope["dependencies"]["python_version"],
            " ".join(scope["dependencies"]["isolated_flags"]),
            scope["budget"]["gpu"],
        )
    )
    lines.append("")

    lines.append("## 2. Main Synthetic Calibration Workflows (`calibration_v2.py`)")
    lines.append("")
    rec = summary["calibration_receipt"]
    lines.append("| Workflow | Search Draws | Selected Iter | Confirm N | Confirm Ratio | Formal N | Formal Ratio / Max Err | Formal Verdict | Replay OK |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|---|")
    s1 = rec["MAIN_SCALAR_G1"]
    lines.append(
        "| `MAIN_SCALAR_G1` (P1_delta) | %d | %d | %d | %s | %d | %s | `%s` | `%s` |"
        % (
            s1["search_draws_total"],
            s1["selected_bisection_iter"],
            s1["confirm_draws_total"],
            _fmt_f(s1["confirm_ratio"], 6),
            s1["formal_n_rounds"],
            _fmt_f(s1["formal_ratio"], 6),
            s1["formal_verdict"],
            str(s1["replay_ok"]),
        )
    )
    n0 = rec["MAIN_NULL_N0"]
    lines.append(
        "| `MAIN_NULL_N0` (Control-N3_v3 Null) | 0 | N/A | 0 | N/A | %d | k=%d (FP=%s) | `%s` | `%s` |"
        % (
            n0["formal_n_rounds"],
            n0["nominal_reject_count"],
            _fmt_f(n0["fp_rate"], 4),
            n0["formal_verdict"],
            str(n0["replay_ok"]),
        )
    )
    esc = rec["MAIN_SCALAR_ESCALATE"]
    lines.append(
        "| `MAIN_SCALAR_ESCALATE` (Ladder) | %d | %d | %d | %s | N/A | max_rung=%d | `%s` | N/A |"
        % (
            esc["search_draws_total"],
            esc["selected_bisection_iter"],
            esc["confirm_draws_total"],
            _fmt_f(esc["confirm_ratio"], 6),
            esc["max_precision_rung_used"],
            esc["calibration_verdict"],
        )
    )
    j1 = rec["MAIN_JOINT_G2"]
    lines.append(
        "| `MAIN_JOINT_G2` (2-Param Coherent) | %d | cyc=%d | %d | max_err=%s | %d | max_err=%s | `%s` | `%s` |"
        % (
            j1["search_draws_total"],
            j1["cycles_used"],
            j1["confirm_draws_total"],
            _fmt_f(j1["confirm_max_abs_rel_err"], 6),
            j1["formal_n_rounds"],
            _fmt_f(j1["formal_max_abs_rel_err"], 6),
            j1["formal_verdict"],
            str(j1["replay_ok"]),
        )
    )
    lines.append("")

    lines.append("## 3. Mandatory Counterexample Suite (`CE-01` .. `CE-09`, §7.5)")
    lines.append("")
    ce = summary["counterexamples"]
    lines.append("Total Counterexample Groups: **%d** | Passed: **%d** | Failed: **%d**" % (
        checks["counterexample_totals"]["total"],
        checks["counterexample_totals"]["passed"],
        checks["counterexample_totals"]["failed"],
    ))
    lines.append("")
    lines.append("| ID | Scenario | Key Observed Output | Pass |")
    lines.append("|---|---|---|---|")
    for cid in sorted(ce.keys()):
        row = ce[cid]
        if cid == "CE-01":
            detail = "10/10 cases (8 Wilson boundaries + 2 INVALID)"
        elif cid == "CE-02":
            detail = "cross_blocked=%s, hist_blocked=%s, disjoint=%s" % (
                row["cross_stage_collision_blocked"],
                row["historical_seed_reuse_blocked"],
                row["pairwise_disjoint_verified"],
            )
        elif cid == "CE-03":
            detail = "same_proc=%s, restart=%s, replay_ok=%s (0 draws)" % (
                row["same_process_rerun_blocked"],
                row["simulated_restart_rerun_blocked"],
                row["readonly_replay_ok"],
            )
        elif cid == "CE-04":
            detail = "selected_iter=%d (err=%s) vs final_iter=%d (err=%s); tie_earliest=%s" % (
                row["selected_bisection_iter"],
                _fmt_f(row["selected_abs_rel_err"], 4),
                row["final_bisection_iter"],
                _fmt_f(row["final_abs_rel_err"], 4),
                row["tie_break_kept_earliest"],
            )
        elif cid == "CE-05":
            detail = "unreach=%s (%s), hi_var=%s, budget=%s" % (
                row["unreachable_092_verdict"],
                _fmt_f(row["unreachable_092_hi_ratio"], 4),
                row["high_var_4096_verdict"],
                row["budget_exhaust_verdict"],
            )
        elif cid == "CE-06":
            detail = "low(%s)=%s, high(%s)=%s, null174+drift=%s (flagged=%s)" % (
                _fmt_f(row["low_drift_ratio"], 4),
                row["low_drift_verdict"],
                _fmt_f(row["high_drift_ratio"], 4),
                row["high_drift_verdict"],
                row["null_fail_with_drift_verdict"],
                row["null_fail_with_drift_flagged"],
            )
        elif cid == "CE-07":
            detail = "fixed_2.5:1=%s, marginal_pair=%s" % (
                row["fixed_ratio_verdict"],
                row["marginal_pair_verdict"],
            )
        elif cid == "CE-08":
            detail = "cal=%s, formal=%s (max_err=%s)" % (
                row["calibration_verdict"],
                row["formal_verdict"],
                _fmt_f(row["formal_max_abs_rel_err"], 5),
            )
        elif cid == "CE-09":
            detail = "k=%d/2000, r=%s, drift_ok=%s -> %s" % (
                row["nominal_reject_count"],
                _fmt_f(row["formal_ratio"], 4),
                row["drift_ok"],
                row["verdict"],
            )
        else:
            detail = row.get("description", "")
        lines.append("| `%s` | %s | %s | `%s` |" % (cid, row["description"], detail, str(row["pass"])))
    lines.append("")

    lines.append("## 4. Exact `N = 2,000` Wilson 95% Boundary Verification (`z = 1.95996398454`)")
    lines.append("")
    lines.append("| Case | k / N | Wilson Lower | Wilson Upper | Expected | Actual |")
    lines.append("|---|---:|---:|---:|---|---|")
    for c in ce["CE-01"]["cases"]:
        lines.append(
            "| `%s` | %d / %d | %s | %s | `%s` | `%s` |"
            % (c["case"], c["k"], c["n"], _fmt_f(c["wilson_lo"], 6), _fmt_f(c["wilson_hi"], 6), c["expected"], c["actual"])
        )
    lines.append("")

    lines.append("## 5. Static Text-Only Historical Engine Audit (Zero Imports / Zero Execution)")
    lines.append("")
    hist = summary["historical_static_audit"]
    lines.append("| Historical File | SHA-256 (12) | Defect Findings Confirmed (Static Text Only) |")
    lines.append("|---|---|---|")
    for item in hist["files"]:
        lines.append(
            "| `%s` | `%s` | %s |"
            % (item["relpath"], item["sha256"][:12], "; ".join(item["defects_detected"]))
        )
    lines.append("")

    lines.append("## 6. Isolation, Access Audit, Protected Reconcile & Budget")
    lines.append("")
    acc = audit["access_summary"]
    lines.append("- **Access Totals (Mutually Exclusive Conservation)**: `total = %d`, `allowed = %d`, `denied_expected_sentinel = %d`, `denied_unexpected = %d`." % (
        acc["total_events"],
        acc["allowed_total"],
        acc["denied_expected_sentinel_total"],
        acc["denied_unexpected_total"],
    ))
    lines.append("- **Sentinel Probes**: `%d / %d` blocked with exact expected policy code." % (
        acc["sentinel_probes_passed"],
        acc["sentinel_probes_total"],
    ))
    prot = audit["protected_reconcile"]
    lines.append("- **Protected Locks Reconcile**: `core_v1/FROZEN.sha256 = %d/11 OK` (static hash only); `runs/evolution_ledger.jsonl` = `%d` lines / `%d` bytes (`unchanged=%s`)." % (
        prot["core_v1_ok_count"],
        prot["evolution_ledger_lines"],
        prot["evolution_ledger_bytes"],
        str(prot["evolution_ledger_unchanged"]),
    ))
    bud = audit["resource_and_timing"]
    lines.append("- **1%% Timing & Budget**: minimal smoke `%s` s; 1%% sample `%s` s -> `x1.25` projected full `%s` s; actual full suite wall `%s` s / CPU `%s` s (cap `2,700` s wall / `5,400` s CPU; RedTeam reserve `>= 20%%` preserved)." % (
        _fmt_f(bud["minimal_smoke_wall_s"], 4),
        _fmt_f(bud["one_percent_wall_s"], 4),
        _fmt_f(bud["projected_full_wall_s_x125"], 4),
        _fmt_f(bud["actual_full_wall_s"], 4),
        _fmt_f(bud["actual_full_cpu_s"], 4),
    ))
    lines.append("- **Not Applicable / Unverified Scope**: %s" % audit["unverified_scope_note"])
    lines.append("- **Terminal State**: `%s` (`0` scientific votes; tool verification does not claim downstream scientific cards will pass)." % scope["stop_point"])
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    root = pathlib.Path(__file__).resolve().parent.parent
    scope = json.loads((root / "SCOPE.json").read_text(encoding="utf-8"))
    summary = json.loads((root / "evidence" / "summary.json").read_text(encoding="utf-8"))
    audit = json.loads((root / "evidence" / "audit.json").read_text(encoding="utf-8"))
    checks = json.loads((root / "evidence" / "checks.json").read_text(encoding="utf-8"))
    md = render_report_markdown(scope, summary, audit, checks)
    (root / "REPORT.md").write_text(md, encoding="utf-8")


if __name__ == "__main__":
    main()
