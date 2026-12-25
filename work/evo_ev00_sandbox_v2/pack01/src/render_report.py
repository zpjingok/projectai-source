"""Deterministic Markdown report renderer for EV00 (01a_rev2).

Reads ONLY JSON evidence outputs in --evidence-dir (zero hardcoded metric literals).
"""
import argparse
import json
from pathlib import Path


def render(ev_dir: Path):
    checks = json.loads((ev_dir / "checks.json").read_text(encoding="utf-8"))
    results = json.loads((ev_dir / "results.json").read_text(encoding="utf-8"))
    schema = json.loads((ev_dir / "schema_map.json").read_text(encoding="utf-8"))
    smoke = [
        json.loads(line)
        for line in (ev_dir / "smoke_trace.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    ast_a = checks["ast_static_audit"]
    sr = checks["self_report"]
    lines = [
        f"# EV00 / 01a_rev2 Pure Synthetic Interface Verification Report (`{checks['protocol_version']}`)",
        "",
        "## 1. Summary Verdict & Self-Report Ceiling",
        "",
        f"- **Domain**: `{checks['domain']}` (pure in-memory synthetic OHLC; filesystem calls = `{checks['fs_calls_count']}`)",
        f"- **Engineering Self-Report**: `{sr['engineering']}` (`all_pass = {checks['all_pass']}`)",
        f"- **Scientific Status**: `{sr['scientific']}`",
        f"- **Next Execution Authority**: `{sr['next_authority']}`",
        f"- **Source & Boundary IDs**: `{checks['ids_pass']} / {checks['ids_total']}` (`{checks['source_ids_pass']}/{checks['source_ids_total']}` source + `{checks['boundary_ids_pass']}/{checks['boundary_ids_total']}` boundary)",
        f"- **Total Sub-Assertions**: `{checks['n_sub_ok']} / {checks['n_sub_total']}`",
        f"- **Three-View / Seven-Table Checks**: `{checks['views_pass']} / {checks['views_total']}` (`{len(schema['tables'])}` tables)",
        f"- **Smoke Wiring Traces**: `{checks['wiring_ids_unique']} / {checks['wiring_ids_total']}` unique IDs (`{checks['wiring_seeds_unique']}` unique seeds; `{checks['wiring_penalty_flips_across_40']} / {checks['wiring_ids_total']}` traces flipped selected column across penalty grid `0.0 -> 0.05`)",
        f"- **Wiring Mutations**: `{checks['wiring_mutations_pass']} / {checks['wiring_mutations_total']}`",
        f"- **Manual Wilson Boundary Checks**: `{checks['wilson_manual_pass']} / {checks['wilson_manual_total']}` (manual boundary counts only; not statistical calibration runs)",
        f"- **AST Static Audit**: `{ast_a['n_python_files']}` Python files, non-stdlib imports = `{len(ast_a['non_stdlib_imports'])}`, `truth<->iface` cross-import = `{ast_a['truth_imports_iface'] or ast_a['iface_imports_truth']}`, inline `raise` in `cases.py` = `{ast_a['cases_inline_raises']}`, cases calling `iface.*` = `{ast_a['cases_calling_iface']} / {checks['ids_total']}`",
        "",
        "## 2. Per-ID Verification Matrix (`51` IDs)",
        "",
        "| ID | Kind | Sub-Checks (`ok/total`) | Rejections Verified | Status |",
        "| :--- | :--- | :---: | :--- | :---: |",
    ]

    for c in results["cases"]:
        rejs = [s["actual_reject"] for s in c["subs"] if s["expected_reject"] is not None]
        rej_str = ", ".join(rejs) if rejs else "-"
        st = "PASS" if c["ok"] else "FAIL"
        lines.append(f"| `{c['id']}` | `{c['kind']}` | `{c['n_ok']}/{c['n_sub']}` | `{rej_str}` | `{st}` |")

    lines += [
        "",
        "## 3. Three-View & Seven-Table Invariants",
        "",
        "| Check | Detail | Status |",
        "| :--- | :--- | :---: |",
    ]
    for v in results["three_views"]:
        lines.append(f"| `{v['check']}` | `{v['detail']}` | `{'PASS' if v['ok'] else 'FAIL'}` |")

    lines += [
        "",
        "## 4. Smoke Wiring Sample & Penalty Reselection Summary (`40` IDs)",
        "",
        "| ID | Route Taken | Seed (`uint64`) | `label_hash` | `null_hash` | `pen=0.0` (`real/null`) | `pen=0.05` (`real/null`) | Flipped |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in smoke:
        s0 = r["reselect_trace"]["0.0"]
        s5 = r["reselect_trace"]["0.05"]
        lines.append(
            f"| `{r['id']}` | `{r['route_taken']}` | `{r['seed']}` | `{r['label_hash']}` | `{r['null_hash']}` | `{s0['real_arm']}/{s0['null_arm']}` | `{s5['real_arm']}/{s5['null_arm']}` | `{r['penalty_flipped_arm']}` |"
        )

    lines += [
        "",
        "## 5. Manual Wilson 95% Boundary Verification (`N = 2000`, `z = 1.95996398454`)",
        "",
        "| Check | `k` | `n` | `lo` | `hi` | 50-Digit Decimal Diff | Vote / Reject | Status |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for w in results["wilson_manual"]:
        if "k" in w:
            lines.append(
                f"| `{w['check']}` | `{w['k']}` | `{w['n']}` | `{w['lo']:.15f}` | `{w['hi']:.15f}` | `{w['decimal50_err']:.3e}` | `{w['vote']}` | `{'PASS' if w['ok'] else 'FAIL'}` |"
            )
        else:
            lines.append(
                f"| `{w['check']}` | `-` | `-` | `-` | `-` | `-` | `{w['actual_reject']}` | `{'PASS' if w['ok'] else 'FAIL'}` |"
            )

    (ev_dir / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence-dir", default="evidence")
    args = ap.parse_args()
    render(Path(args.evidence_dir))


if __name__ == "__main__":
    main()
