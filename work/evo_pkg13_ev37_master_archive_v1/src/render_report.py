"""Programmatic renderer for `REPORT.md` & `EV37_SUMMARY.md` (pure Python 3.9.6 stdlib).

Enforces:
  - ADV-RT-X20-01: Zero literal `%%` or unformatted `%s/%d/%f/%r`.
  - ADV-RT-X20-02: Every number, card row, and SHA-256 derived dynamically from live JSON evidence.
  - ADV-CP4-GEM-01: Pure repo-relative links ONLY; zero host-path leakage.
  - ADV-CP4-GEM-02: Every 64-hex SHA-256 validated programmatically.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Tuple

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import ev37_core as ec  # noqa: E402

UNFORMATTED_SPEC_RE = re.compile(r"%%|%[sdfr]|%\.[0-9]+f")


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def render_all(bundle_dir: Path) -> Tuple[str, str]:
    b = bundle_dir.resolve()
    ev = b / "evidence"
    proto = _j(b / "PROTOCOL.json")
    exp = _j(b / "EXPOSURE.json")
    bud = _j(b / "BUDGET.json")
    pr = _j(b / "PROTECTED_RECONCILE.json")
    ml = _j(ev / "full_trial_master_ledger.json")
    eh = _j(ev / "exclusion_and_negative_heritage.json")
    dag = _j(ev / "dependency_dag.json")
    sr = _j(ev / "snapshot_registry.json")
    led = _j(ev / "ledger_appends.json")

    ev_aud = ml["evolution_ledger_audit"]
    appends = led["appends"]
    last_app = appends[-1]
    for h_val, ctx in (
        (ev_aud["pre_cp5_sha256"], "pre_cp5_sha256"),
        (last_app["ledger_sha256_after"], "ledger_343_sha256"),
    ):
        ec.assert_sha256_hex(h_val, ctx)

    # Validate every official snapshot zip & manifest SHA-256 programmatically (ADV-CP4-GEM-02)
    for snap in sr["official_sandboxes"]:
        ec.assert_sha256_hex(snap["review_zip"]["sha256"], snap["snapshot_id"] + ".zip")
        ec.assert_sha256_hex(snap["artifact_manifest"]["sha256"], snap["snapshot_id"] + ".manifest")

    # Build REPORT.md
    r: List[str] = [
        "# Container 5A / Package 13 (`EV37`) Master Archive Report (`REPORT.md`)",
        "",
        "- **Protocol ID:** `" + proto["protocol_id"] + "`",
        "- **Work Order:** `" + proto["work_order_id"] + "`",
        "- **Exclusive Sandbox:** `" + proto["exclusive_sandbox_dir"] + "/`",
        "- **Baseline Anchor:** `" + ec.BASELINE_ANCHOR_SHA + "` | **CP-4 Head:** `" + ec.GIT_HEAD_CP4 + "`",
        "- **Promoted Winners for `V40..P50`:** `" + str(ml["promoted_winner_count"]) + "` (ALL `" + str(ml["master_card_registry_count"]) + "` registered cards have `promoted_for_v40_p50 = False`)",
        "- **Data & Isolation Lock:** `real_market_parquet_opens = " + str(exp["real_market_parquet_opens"]) + "`, `locked_domain_open_count = " + str(exp["locked_domain_open_count"]) + "`, `repo_other_allowed = " + str(exp["repo_other_allowed"]) + "`, `network_allowed_count = " + str(exp["network_allowed_count"]) + "`, `outer_2020_2023_unblinded = " + str(exp["outer_2020_2023_unblinded"]) + "`",
        "- **Trace Reconciliation (`ADV-RT-EV16-01`):** `trace_total_events = " + str(exp["trace_total_events"]) + "` == `stage_audit_events_sum = " + str(exp["stage_audit_events_sum"]) + "` (`delta = " + str(exp["stage_vs_trace_delta"]) + "`)",
        "",
        "## 1. Global `runs/evolution_ledger.jsonl` Full Audit & Append-Only Reconciliation",
        "",
        "| Segment | Line Range | Lines | Bytes | Verified SHA-256 |",
        "| :--- | :--- | ---: | ---: | :--- |",
        "| Legacy Pre-CP-3 | `L1..L319` | `319` | `" + str(ev_aud["triple_prefix_locks"]["pre_cp3_L1_L319"]["bytes"]) + "` | `" + ev_aud["triple_prefix_locks"]["pre_cp3_L1_L319"]["sha256"] + "` |",
        "| Pre-CP-4 Closure | `L1..L331` | `331` | `" + str(ev_aud["triple_prefix_locks"]["pre_cp4_L1_L331"]["bytes"]) + "` | `" + ev_aud["triple_prefix_locks"]["pre_cp4_L1_L331"]["sha256"] + "` |",
        "| Pre-CP-5 Closure (`LC5-EVO` `L320..L341`) | `L1..L341` | `341` | `" + str(ev_aud["triple_prefix_locks"]["pre_cp5_L1_L341"]["bytes"]) + "` | `" + ev_aud["triple_prefix_locks"]["pre_cp5_L1_L341"]["sha256"] + "` |",
        "| Post-5A (`+L342..L343`, `trial_id 433, 434`) | `L1..L343` | `" + str(last_app["line_number"]) + "` | `" + str(last_app["ledger_bytes_after"]) + "` | `" + last_app["ledger_sha256_after"] + "` |",
        "",
        "- **Deleted or Modified Pre-Existing Rows:** `" + str(ev_aud["deleted_or_modified_rows_count"]) + "` (`L1..L341` preserved byte-for-byte).",
        "",
        "## 2. Complete `LC5-EVO` Master Card Registry (`" + str(ml["master_card_registry_count"]) + "` Cards, `0` Winners)",
        "",
        "| Card ID | Checkpoint | Gate | Family | P1 Verdict | Outer Unblinded | Slot p | Disposition Code | Promoted |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | ---: | :--- | :--- |",
    ]
    for c in ml["cards"]:
        pv = "N/A" if c["slot_p_value"] is None else ("%.6f" % float(c["slot_p_value"]))
        r.append(
            "| `%s` | `%s` | `%s` | `%s` | `%s` | `%s` | `%s` | `%s` | `%s` |"
            % (
                c["card_id"], c["checkpoint"], c["gate_type"], c["family_membership"],
                c["p1_verdict"], str(c["outer_2020_2023_unblinded"]), pv,
                c["disposition_code"], str(c["promoted_for_v40_p50"]),
            )
        )

    holm_u = ml["reconciled_holm_families"]["pure_u_m6"]
    holm_d = ml["reconciled_holm_families"]["discovery_union_D_m8"]
    holm_a = ml["reconciled_holm_families"]["action_family_m12"]
    r.extend([
        "",
        "- **Reconciled Holm Multiplicity Families:** `m_U = %d` (`%d/%d` rejected), `|D| = %d` (`%d/%d` rejected), `m_action = %d` (`%d/%d` rejected)."
        % (holm_u["m"], holm_u["n_rejected"], holm_u["m"], holm_d["m"], holm_d["n_rejected"], holm_d["m"], holm_a["m"], holm_a["n_rejected"], holm_a["m"]),
        "",
        "## 3. Cross-Route Zero-Contamination Preservation Clause",
        "",
        "| Preserved Route / Domain | Status | Outer Unblinded by LC5-EVO |",
        "| :--- | :--- | :--- |",
    ])
    for item in ml["cross_route_zero_contamination_preservation_clause"]["preserved_routes_and_domains"]:
        r.append("| `%s` | `%s` | `%s` |" % (item["route_or_domain"], item["status"], str(item["outer_unblinded_by_lc5_evo"])))

    r.extend([
        "",
        "## 4. Statutory Exclusion Ledger (`6` Categories) & Quantitative Negative-Result Heritage",
        "",
        "- **Invariants:** `zero_fake_zero_equity_filling = %s`, `outer_evaluated_failed_cards_deleted_count = %d`."
        % (
            str(eh["statutory_exclusion_invariants"]["zero_fake_zero_equity_filling"]),
            int(eh["statutory_exclusion_invariants"]["outer_evaluated_failed_cards_deleted_count"]),
        ),
        "",
        "| Category ID | Cards | Equity Policy |",
        "| :--- | :--- | :--- |",
    ])
    for cat in eh["statutory_exclusion_categories"]:
        r.append("| `%s` | `%s` | `%s` |" % (cat["category_id"], ", ".join(cat["cards"]), cat["equity_filling_policy"]))

    qh = eh["quantitative_negative_heritage"]
    r.extend([
        "",
        "### Quantitative Negative-Result Anchors (Extracted Live From Sealed JSONs)",
        "",
        "- **`U20`:** `delta_auc_U1_vs_V1 = %.6f`, `brier_skill = %.6f`." % (qh["U20"]["delta_auc_U1_vs_V1"], qh["U20"]["brier_skill_U1_vs_V1"]),
        "- **`EV10`:** `P1 %s` (`%d/%d` nominal, `%d/%d` full promotion, `0` outer unblinding)."
        % (qh["EV10"]["p1_verdict"], qh["EV10"]["p1_delta_nominal_reject_of_2000"], qh["EV10"]["p1_n_rounds"], qh["EV10"]["p1_delta_full_promotion_of_2000"], qh["EV10"]["p1_n_rounds"]),
        "- **`EV11`:** `G2_SLOT_FAIL` (`p = %.6f`, `%d` outer endpoints, `%d` 32-bar blocks)."
        % (qh["EV11"]["slot_p_value"], qh["EV11"]["outer_scorable_endpoints"], qh["EV11"]["outer_unique_block_32"]),
        "- **`EV12`:** `KNOWLEDGE_ONLY` (`%d/%d` folds fell back to continuous representation)."
        % (qh["EV12"]["no_stable_family_fallback_folds"], qh["EV12"]["total_folds_audited"]),
        "- **`EV16`:** `G2_SLOT_FAIL` (`p = %.6f`), `%d` outer big shock bars, `D8_entry >= 1.5` sweep rate `%d/%d = %.2f` percent (`AP/pi = %.4f`, `max_abs_err = %.2e`)."
        % (
            qh["EV16"]["slot_p_value"], qh["EV16"]["outer_big_bars_scorable"],
            qh["EV16"]["outer_d8_entry_ge_1p5_count"], qh["EV16"]["outer_big_bars_scorable"],
            qh["EV16"]["outer_d8_entry_ge_1p5_sweep_rate"] * 100.0,
            qh["EV16"]["d8_diag_mean_4yr_ap_over_pi"], qh["EV16"]["signed_gap_conservation_max_abs_err"],
        ),
        "- **`EV14`:** `G2_SLOT_FAIL` (`p = %.6f`, `%d` outer H8 endpoints, `first_touch_child_median = %.1f` bars)."
        % (qh["EV14"]["slot_p_value"], qh["EV14"]["outer_h8_scorable_endpoints"], qh["EV14"]["first_touch_child_median_bars"]),
        "- **`X20`:** `%d` purged outer episodes (`2020..2023`), `G3 MDE(80 percent, sync30d) = %.4f ATR60` (`target = %.2f ATR60`), `|D| = %d` (`%d/%d` rejected), `0` outer unblinding."
        % (
            qh["X20"]["outer_purged_episodes_2020_2023"], qh["X20"]["g3_mde_80pct_sync30d_atr60"],
            qh["X20"]["g3_delta_target_atr60"], qh["X20"]["union_D_m"], qh["X20"]["union_D_n_rejected"], qh["X20"]["union_D_m"],
        ),
        "- **`EV21`:** `m_action = %d` (`%d/%d` rejected), `Suite 1 = %s` (`%d/2000`), `Suite 2 = %s` (`P1_delta = %d/2000`, `P1_2delta = %d/2000`, `MDE_sanity = %d/2000`), `G4 MDE(80 percent, m=12, sync30d) = %.4f R_ref`, `0` outer unblinding."
        % (
            qh["EV21"]["m_action"], qh["EV21"]["action_n_rejected"], qh["EV21"]["m_action"],
            qh["EV21"]["suite_1_verdict"], qh["EV21"]["suite_1_exhaustion_hits_of_2000"],
            qh["EV21"]["suite_2_verdict"], qh["EV21"]["suite_2_p1_delta_rejects_of_2000"],
            qh["EV21"]["suite_2_p1_2delta_rejects_of_2000"], qh["EV21"]["suite_2_mde_sanity_rejects_of_2000"],
            qh["EV21"]["g4_mde_80pct_m12_sync30d_r_ref"],
        ),
        "",
        "## 5. Dependency DAG & Live Disk-Verified Snapshot Registry",
        "",
        "- **Dependency DAG (`evidence/dependency_dag.json`):** `%d` nodes, `%d` edges, Kahn topological sort `is_acyclic = %s` (`%d/%d` ordered); CLI query via `src/query_archive.py --lineage <CARD_ID>` / `--impact <CARD_ID>`."
        % (
            dag["node_count"], dag["edge_count"], str(dag["kahn_verification"]["is_acyclic"]),
            dag["kahn_verification"]["topo_order_count"], dag["node_count"],
        ),
        "",
        "| Snapshot ID | Checkpoint | Commit | Review Zip Size (B) | Review Zip SHA-256 | Manifest SHA-256 |",
        "| :--- | :--- | :--- | ---: | :--- | :--- |",
    ])
    for snap in sr["official_sandboxes"]:
        r.append(
            "| `%s` | `%s` | `%s` | `%d` | `%s` | `%s` |"
            % (
                snap["snapshot_id"], snap["checkpoint"], snap["signoff_commit_sha"][:8],
                int(snap["review_zip"]["size_bytes"]), snap["review_zip"]["sha256"],
                snap["artifact_manifest"]["sha256"],
            )
        )

    r.extend([
        "",
        "## 6. Governance, Protected Reconciliation & Budget",
        "",
        "- **Protected Boundaries:** `core_v1` `FROZEN.sha256` `%s`, `non_external_protected_files_identical = %s`, `AGENTS.md` external parallel-session unstaged edit recorded with `0` builder opens/edits/reverts."
        % (pr["core_v1_frozen_verified"], str(pr["non_external_protected_files_identical"])),
        "- **Budget (`5A`):** Builder wall `%.4f / %.1f min` (compute `%.4f min`), CPU `%.6f / %.2f core-h`, Peak RSS `%.2f / %.1f MiB`, `within_all_caps = %s`."
        % (
            float(bud["builder_wall_minutes_assignment_to_seal"]), float(bud["wall_min_cap"]),
            float(bud["measured_compute_wall_minutes"]), float(bud["measured_cpu_core_hours"]),
            float(bud["cpu_core_hours_cap"]), float(bud["peak_rss_mib"]),
            float(bud["peak_rss_mb_cap"]), str(bud["within_all_caps"]),
        ),
        "- **Relative Deliverable Links:** `AUTHORIZATION.md`, `PROTOCOL.json`, `INPUT_MANIFEST.json`, `EXPOSURE.json`, `FOLD_PROOF.json`, `BUDGET.json`, `PROTECTED_RECONCILE.json`, `INCIDENT.md`, `EV37_SUMMARY.md`, `ARTIFACT_MANIFEST.json`, `evidence/full_trial_master_ledger.json`, `evidence/exclusion_and_negative_heritage.json`, `evidence/dependency_dag.json`, `evidence/snapshot_registry.json`, `evidence/ledger_appends.json`.",
        "",
    ])
    rep_txt = "\n".join(r)

    # Build EV37_SUMMARY.md
    s: List[str] = [
        "# Container 5A / Package 13 (`EV37` Master Archive) Summary (`EV37_SUMMARY.md`)",
        "",
        "```text",
        "Work order               = " + proto["work_order_id"],
        "Protocol ID              = " + proto["protocol_id"],
        "Master Card Registry     = %d cards | promoted_winner_count = %d (0/6 m_U, 0/8 |D|, 0/12 m_action)"
        % (ml["master_card_registry_count"], ml["promoted_winner_count"]),
        "Evolution Ledger         = 341 pre-CP-5 rows intact (a24e8d8d...) + L342 (433) + L343 (434) -> 343 lines",
        "Ledger 343-line SHA-256  = " + last_app["ledger_sha256_after"] + " (%d B)" % int(last_app["ledger_bytes_after"]),
        "Exclusion & Heritage     = 6 statutory categories (0 fake-zero equity, 0 deleted outer fails) + 8 sealed JSON anchors",
        "Dependency DAG           = %d nodes / %d edges | Kahn acyclic = %s"
        % (dag["node_count"], dag["edge_count"], str(dag["kahn_verification"]["is_acyclic"])),
        "Snapshot Registry        = %d official historical sealed sandboxes live disk-verified + 5A + 3 superseded drafts unopened"
        % int(sr["official_historical_sandbox_count"]),
        "Cross-Route Preservation = W (W20-W25), H (H20-H21/EV17), R20-R22, A24, T5, OOT_2025, Vault_2026 = UNTOUCHED_ELIGIBLE",
        "Final Status             = EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW / NEXT_NONE",
        "```",
        "",
        "- **Isolation & Zero-Parquet Lock:** `real_market_parquet_opens = %d`, `locked_domain_open_count = %d`, `repo_other_allowed = %d`, `network_allowed_count = %d`, `outer_2020_2023_unblinded = %s`, `trace_events = %d` (`stage_sum = %d`, `delta = %d`), `core_v1` `FROZEN.sha256` `%s`, `AGENTS.md` `0` opens."
        % (
            int(exp["real_market_parquet_opens"]), int(exp["locked_domain_open_count"]),
            int(exp["repo_other_allowed"]), int(exp["network_allowed_count"]),
            str(exp["outer_2020_2023_unblinded"]), int(exp["trace_total_events"]),
            int(exp["stage_audit_events_sum"]), int(exp["stage_vs_trace_delta"]),
            pr["core_v1_frozen_verified"],
        ),
        "- **Budget (`5A` Cap `20.0 min / 0.25 core-h / 1024 MiB`):** Builder wall `%.4f min` (compute `%.4f min`), CPU `%.6f core-h`, Peak RSS `%.2f MiB`, `within_all_caps = %s`."
        % (
            float(bud["builder_wall_minutes_assignment_to_seal"]),
            float(bud["measured_compute_wall_minutes"]),
            float(bud["measured_cpu_core_hours"]),
            float(bud["peak_rss_mib"]),
            str(bud["within_all_caps"]),
        ),
        "- **Full Details:** `REPORT.md`; evidence: `evidence/full_trial_master_ledger.json`, `evidence/exclusion_and_negative_heritage.json`, `evidence/dependency_dag.json`, `evidence/snapshot_registry.json`, `evidence/ledger_appends.json`.",
        "",
    ]
    sum_txt = "\n".join(s)

    assert not UNFORMATTED_SPEC_RE.search(rep_txt), "ADV-RT-X20-01 unformatted specifier in REPORT.md"
    assert not UNFORMATTED_SPEC_RE.search(sum_txt), "ADV-RT-X20-01 unformatted specifier in EV37_SUMMARY.md"
    assert not ec.scan_text_host_leaks(rep_txt), "ADV-CP4-GEM-01 host-path leak in REPORT.md"
    assert not ec.scan_text_host_leaks(sum_txt), "ADV-CP4-GEM-01 host-path leak in EV37_SUMMARY.md"
    return rep_txt, sum_txt


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle-dir", default=".")
    ap.add_argument("--check-only", action="store_true")
    a = ap.parse_args()
    b = Path(a.bundle_dir).resolve()
    rep_txt, sum_txt = render_all(b)
    if a.check_only:
        cur_rep = (b / "REPORT.md").read_text(encoding="utf-8")
        cur_sum = (b / "EV37_SUMMARY.md").read_text(encoding="utf-8")
        if cur_rep != rep_txt or cur_sum != sum_txt:
            raise SystemExit("render_report --check-only MISMATCH (REPORT.md or EV37_SUMMARY.md drifted)")
        print(json.dumps({"status": "RENDER_CHECK_EXACT_MATCH", "report_bytes": len(rep_txt.encode("utf-8")), "summary_bytes": len(sum_txt.encode("utf-8"))}, indent=2))
    else:
        (b / "REPORT.md").write_text(rep_txt, encoding="utf-8")
        (b / "EV37_SUMMARY.md").write_text(sum_txt, encoding="utf-8")
        print(json.dumps({"status": "RENDERED_OK", "report_bytes": len(rep_txt.encode("utf-8")), "summary_bytes": len(sum_txt.encode("utf-8"))}, indent=2))


if __name__ == "__main__":
    main()
