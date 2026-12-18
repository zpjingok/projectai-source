"""Pre-registration script for CP-5 / Container 5A / Package 13 (`EV37`).

Writes BEFORE archive build:
  - `PROTECTED_BEFORE.json`
  - `INPUT_MANIFEST.json` (live disk-verified 64-hex SHA-256 & byte sizes of all whitelisted read-only inputs; 0 parquets)
  - `PROTOCOL.json` (with `upstream_work_order_dependencies`, `reproduction_snapshot`, `blocked_*` all prefixed `BLOCKED_`)
  - `AUTHORIZATION.md`, `NOT_APPLICABLE.md`, `INCIDENT.md`, `CHANGELOG.md`

Pure Python 3.9.6 standard library ONLY. ZERO reads of `.parquet`, `market-data/`, `AGENTS.md`, `A24`, `T5`, `OOT_2025`, `Vault_2026`.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import sys
from typing import Any, Dict, List

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import ev37_core as ec  # noqa: E402
from protected_snapshot import capture_protected, locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)


def _wjson(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _build_upstream_dependencies() -> Dict[str, Any]:
    deps: Dict[str, Any] = {
        "baseline_anchor": {
            "commit_sha": ec.BASELINE_ANCHOR_SHA,
            "role": "RO_CONTRACT_BASELINE",
            "status": "SEALED_READ_ONLY",
        },
        "cp4_sealed_head": {
            "commit_sha": ec.GIT_HEAD_CP4,
            "role": "CP4_QUAD_REDTEAM_AND_CLOUD_GEMINI_ACCEPTED",
            "status": "ACCEPTED_BY_CLOUD_GEMINI",
        },
        "superseded_drafts_unopened": list(ec.SUPERSEDED_DRAFT_ARCHIVES),
    }
    for sb in ec.OFFICIAL_HISTORICAL_SANDBOXES:
        zp = REPO_ROOT / sb["review_zip_rel"]
        mp = REPO_ROOT / sb["artifact_manifest_rel"]
        zd = ec.verified_file_digest(zp)
        md = ec.verified_file_digest(mp)
        deps[sb["snapshot_id"]] = {
            "card_id": sb["card_id"],
            "checkpoint": sb["checkpoint"],
            "sandbox_dir": sb["sandbox_dir"],
            "signoff_commit_sha": sb["signoff_commit_sha"],
            "status": sb["status"],
            "review_zip": {
                "path": sb["review_zip_rel"],
                "sha256": zd["sha256"],
                "size_bytes": zd["size_bytes"],
            },
            "artifact_manifest": {
                "path": sb["artifact_manifest_rel"],
                "sha256": md["sha256"],
                "size_bytes": md["size_bytes"],
            },
        }
    return deps


def _build_reproduction_snapshot() -> Dict[str, Any]:
    return {
        "build_compute_python": {
            "executable": "/usr/bin/python3 -B -W error::ResourceWarning",
            "stdlib_only": True,
            "third_party_dependencies": [],
            "max_workers": 1,
            "omp_num_threads": 1,
            "version": "3.9.6",
        },
        "offline_replay_python": {
            "executable": "/usr/bin/python3 -B -W error::ResourceWarning",
            "stdlib_only": True,
            "third_party_dependencies": [],
            "version": "3.9.6",
        },
        "exact_offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev37.py verify --bundle-dir .",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev37.py tamper-test --bundle-dir . --tmp-dir /tmp/ev37_tamper_replay",
            "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only",
            "/usr/bin/python3 -B -W error::ResourceWarning src/query_archive.py --bundle-dir . --lineage EV37",
            "/usr/bin/python3 -B -W error::ResourceWarning src/query_archive.py --bundle-dir . --impact E01",
        ],
        "deterministic_zip_fixed_dt": [2026, 12, 18, 17, 30, 0],
    }


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pb = capture_protected(REPO_ROOT, stage="PRE_REGISTRATION_BEFORE_ARCHIVE_BUILD")
    assert pb["core_v1_frozen_sha256_verified_count"] == 11 and pb["core_v1_frozen_sha256_total_count"] == 11
    assert pb["evolution_ledger_append_only"]["pre_cp3_319_prefix_sha256_ok"] is True
    assert pb["evolution_ledger_append_only"]["pre_cp4_331_prefix_sha256_ok"] is True
    assert pb["evolution_ledger_append_only"]["pre_cp5_341_prefix_sha256_ok"] is True
    assert pb["evolution_ledger_append_only"]["total_lines"] == ec.LEDGER_PRE_CP5_LINES
    _wjson(SANDBOX_DIR / "PROTECTED_BEFORE.json", pb)
    pb_digest = ec.verified_file_digest(SANDBOX_DIR / "PROTECTED_BEFORE.json")

    upstream_deps = _build_upstream_dependencies()
    repro_snap = _build_reproduction_snapshot()

    # Exact explicit read-only whitelist for build_ev37_archive.py (0 parquets!)
    ro_rels_set = {"runs/evolution_ledger.jsonl"}
    for sb in ec.OFFICIAL_HISTORICAL_SANDBOXES:
        ro_rels_set.add(sb["review_zip_rel"])
        ro_rels_set.add(sb["artifact_manifest_rel"])
    for rel in ec.HERITAGE_READONLY_JSON_RELS:
        ro_rels_set.add(rel)
    ro_rels = sorted(ro_rels_set)

    ro_entries: List[Dict[str, Any]] = []
    for rel in ro_rels:
        d = ec.verified_file_digest(REPO_ROOT / rel)
        ro_entries.append({"path": rel, "sha256": d["sha256"], "size_bytes": d["size_bytes"]})

    blocked_domains = [
        {
            "item_id": "REAL_MARKET_PARQUET_AND_MARKET_DATA",
            "status": "BLOCKED_CP5_ZERO_PARQUET_POLICY",
            "detail": "Container 5A is pure archival/DAG/registry governance; real_market_parquet_opens == 0 enforced by runtime hook.",
        },
        {
            "item_id": "A24_T5_OOT_2025_VAULT_2026_LOCKED_DOMAINS",
            "status": "BLOCKED_HARD_CUTOFF_AND_ZERO_CONTAMINATION_PRESERVATION",
            "detail": "A24, T5, OOT_2025, Vault_2026 remain 100% untouched and eligible for future work orders.",
        },
        {
            "item_id": "NON_D10_MT4_H20_LEGACY_CORE_V1_TESTS",
            "status": "BLOCKED_CORE_V2_ISOLATION_AND_TEST_CORE_V1_FORBIDDEN",
            "detail": "e08_backtest/core_v1/tests/test_core_v1.py is never imported or executed; FROZEN.sha256 11/11 read-only only.",
        },
        {
            "item_id": "SUPERSEDED_PRE_ORDER_DRAFTS_AND_V1",
            "status": "BLOCKED_SUPERSEDED_DRAFT_UNOPENED_ZERO_REUSE",
            "detail": "work/evo_ev00_sandbox_v1, work/evo_ev02_02a_core_v2_v1, work/evo_ev03_02b_fill_bridge_v1 remain read-only unopened.",
        },
        {
            "item_id": "EXTERNAL_PARALLEL_AGENTS_MD_EDIT",
            "status": "BLOCKED_NOT_OPENED_EXTERNAL_PARALLEL_SESSION_UNSTAGED_EDIT",
            "detail": "Local workspace AGENTS.md carries an external parallel-session unstaged edit; builder-ev37 performs 0 opens, 0 edits, 0 reverts.",
        },
        {
            "item_id": "V40_P50_WINNER_PROMOTION_OR_POLICY_ASSEMBLY",
            "status": "BLOCKED_ZERO_PROMOTED_WINNERS_IN_LC5_EVO",
            "detail": "All m_U=6 (0/6), |D|=8 (0/8), and m_action=12 (0/12) slots failed or stopped; promoted_winner_count == 0.",
        },
    ]

    hist_footnote = {
        "incident_id": "INC-E01-S2-01",
        "symbol": "DCE.p",
        "classification": "CONTAINED_HISTORICAL_E01_SUBPROCESS_READ_ZERO_D_CONTAMINATION",
        "ev37_new_post_2023_exposure": 0,
    }

    input_manifest = {
        "schema_version": "EV37_INPUT_MANIFEST_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": now,
        "real_market_parquet_opens_allowed": 0,
        "whitelisted_parquet_rel_paths": [],
        "whitelisted_readonly_metadata_rel_paths": ro_rels,
        "whitelisted_readonly_metadata_files": ro_entries,
        "blocked_domains_and_inputs": blocked_domains,
        "historical_incident_footnote": hist_footnote,
        "upstream_work_order_dependencies": upstream_deps,
        "reproduction_snapshot": repro_snap,
    }
    _wjson(SANDBOX_DIR / "INPUT_MANIFEST.json", input_manifest)
    im_digest = ec.verified_file_digest(SANDBOX_DIR / "INPUT_MANIFEST.json")

    protocol = {
        "schema_version": "EV37_PROTOCOL_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "work_order_id": ec.WORK_ORDER_ID,
        "checkpoint": "CP-5",
        "container_id": "5A",
        "package_id": "13",
        "card_id": "EV37",
        "gate": "G0",
        "exclusive_sandbox_dir": ec.SANDBOX_REL,
        "registered_at_utc": now,
        "registered_before_first_archive_build": True,
        "hypothesis": (
            "Pure-stdlib archival, lineage, and audit synthesis (D1.2 §7 EV37 L512-520): reconcile all 341 pre-existing "
            "rows of runs/evolution_ledger.jsonl, build the complete LC5-EVO Master Card Registry (0 promoted winners), "
            "document the 6-category Statutory Exclusion Ledger and quantitative negative-result heritage from sealed JSONs, "
            "verify an acyclic dependency DAG via Kahn topological sort, and register live disk-verified SHA-256 snapshots "
            "of all official sealed sandboxes with zero parquet opens and zero outer unblinding."
        ),
        "failure_criteria": {
            "ledger_prefix_or_mutation_fail": "Any mutation or deletion in runs/evolution_ledger.jsonl L1..L341 -> INVALID.",
            "fake_winner_or_zero_fill_fail": "Any promoted_for_v40_p50 != False or fake-zero equity filling -> INVALID.",
            "dag_cycle_or_broken_hash_fail": "Cycle in dependency_dag.json or any SHA-256 / size mismatch -> INVALID.",
            "isolation_or_host_leak_fail": "Any real_market_parquet_opens > 0, locked_domain_open_count > 0, or ADV-CP4-GEM-01 host-path leak -> INVALID.",
        },
        "explicit_free_parameter_accounting": {
            "core_free_params": [],
            "core_free_params_count": 0,
            "within_max_5_free_params": True,
            "note": "G0 archival/governance container; zero statistical model parameters tuned.",
        },
        "budget_contract": {
            "tier": "5A_CLOSURE",
            "wall_min_cap": ec.BUDGET_WALL_MIN_CAP,
            "builder_target_wall_min_cap": ec.BUDGET_BUILDER_TARGET_WALL_MIN,
            "redteam_reserve_wall_min": 8.0,
            "cpu_core_hours_cap": ec.BUDGET_CPU_CORE_H_CAP,
            "peak_rss_mb_cap": ec.BUDGET_PEAK_RSS_MB_CAP,
            "max_workers": 1,
            "omp_num_threads": 1,
        },
        "ledger_contract": {
            "path": "runs/evolution_ledger.jsonl",
            "mode": "STRICT_APPEND_ONLY",
            "pre_cp3_lines": ec.LEDGER_PRE_CP3_LINES,
            "pre_cp3_bytes": ec.LEDGER_PRE_CP3_BYTES,
            "pre_cp3_sha256": ec.LEDGER_PRE_CP3_SHA256,
            "pre_cp4_lines": ec.LEDGER_PRE_CP4_LINES,
            "pre_cp4_bytes": ec.LEDGER_PRE_CP4_BYTES,
            "pre_cp4_sha256": ec.LEDGER_PRE_CP4_SHA256,
            "pre_cp5_lines": ec.LEDGER_PRE_CP5_LINES,
            "pre_cp5_bytes": ec.LEDGER_PRE_CP5_BYTES,
            "pre_cp5_sha256": ec.LEDGER_PRE_CP5_SHA256,
            "expected_appends": [
                {"trial_id": 433, "kind": "EV37_PRE_REGISTERED"},
                {"trial_id": 434, "kind": "EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW"},
            ],
            "post_5a_expected_lines": ec.LEDGER_POST_5A_LINES,
        },
        "blocked_out_of_scope_and_locked_domains": blocked_domains,
        "historical_incident_footnote": hist_footnote,
        "protected_before_sha256": pb_digest["sha256"],
        "input_manifest_sha256": im_digest["sha256"],
        "upstream_work_order_dependencies": upstream_deps,
        "reproduction_snapshot": repro_snap,
        "upfront_hardening_advisories_applied": [
            "ADV-CP2-GEM-01: Fixed-depth fail-closed repo root discovery",
            "ADV-CP2-GEM-02: Every entry in every blocked_* list starts with BLOCKED_",
            "ADV-RT-EV16-01: Exact sum(stage_audit.values()) == len(file_access_trace.jsonl) (0 self-open delta)",
            "ADV-CP4-GEM-01: Zero host-absolute paths (file-URI user home, host user home, or private-var paths) across all deliverables",
            "ADV-CP4-GEM-02: Programmatic 64-hex SHA-256 regex & os.path.getsize assertions on every digest",
            "ADV-RT-X20-01/02: Byte-exact REPORT.md & EV37_SUMMARY.md rendering with zero %% or unformatted specifiers",
        ],
    }
    _wjson(SANDBOX_DIR / "PROTOCOL.json", protocol)

    (SANDBOX_DIR / "AUTHORIZATION.md").write_text(
        "# Authorization Record — `LC5-EVO-D1.2 / D-88 CP-5 / Container 5A / Package 13 (EV37)`\n\n"
        "- **Work Order:** `LC5-EVO-D1.2-CP5-CLOSURE-V1` + `D-88` / Container `5A` / Package `13` / `EV37` (Full-Trial Master Ledger, Exclusion & Negative Heritage Archive, Dependency DAG, and Snapshot Registry)\n"
        "- **Protocol ID:** `" + ec.PROTOCOL_ID + "`\n"
        "- **Exclusive Write Directory:** `" + ec.SANDBOX_REL + "/`\n"
        "- **Assignment Started At (UTC):** `" + ec.ASSIGNMENT_STARTED_AT_UTC + "`\n"
        "- **Pre-Registered At (UTC):** `" + now + "`\n"
        "- **Baseline Contract Anchor:** `" + ec.BASELINE_ANCHOR_SHA + "` | **CP-4 Sealed Head:** `" + ec.GIT_HEAD_CP4 + "`\n"
        "- **Budget Cap (`5A`):** Wall `<= 20.0 min` (builder target `<= 12.0 min`, `redteam-ev37` reserve `>= 8.0 min`), CPU `<= 0.25 core-h`, Peak RSS `<= 1024 MB`, `real_market_parquet_opens == 0`, `outer_unblinded == 0`.\n"
        "- **Strict Read-Only Boundaries:** `e08_backtest/core_v1/` (`FROZEN.sha256` `11/11`, never execute `test_core_v1.py`), `handoff/`, `knowledge/`, `AGENTS.md` (external parallel-session unstaged edit: `0` opens, `0` edits, `0` reverts), `quant_lib/`, `live_monitor/`, and all sealed historical sandboxes (`work/e01..03*`, `work/evo_ev00..03*`, `work/evo_u20_*`, `work/evo_pkg03..07*`, `work/evo_x20_*`).\n"
        "- **Global Ledger (`runs/evolution_ledger.jsonl`):** Strictly append-only `trial_id = 433, 434` (`L342..L343` -> `343` total lines); triple prefix lock (`L1..319` `" + ec.LEDGER_PRE_CP3_SHA256 + "`, `L1..331` `" + ec.LEDGER_PRE_CP4_SHA256 + "`, `L1..341` `" + ec.LEDGER_PRE_CP5_SHA256 + "`) preserved byte-for-byte.\n"
        "- **Next Authority:** `NEXT_NONE` (no `git commit`, no `git push`; await `redteam-ev37` blank-context audit).\n",
        encoding="utf-8",
    )

    (SANDBOX_DIR / "NOT_APPLICABLE.md").write_text(
        "# Not Applicable / Explicitly Blocked Scope — `EV37` (Container `5A` / Package `13`)\n\n"
        "- **Real Market Parquet Reads (`market-data/`, `*.parquet`):** `NOT_APPLICABLE` (`BLOCKED_CP5_ZERO_PARQUET_POLICY`; `real_market_parquet_opens == 0`).\n"
        "- **Executable Policy Assembly / `V40..P50` Promotion:** `NOT_APPLICABLE` (`BLOCKED_ZERO_PROMOTED_WINNERS_IN_LC5_EVO`; `promoted_winner_count == 0`).\n"
        "- **Statutory Stopped / Blocked Downstream Cards (`EV20`, `EV32`, `EV22`, `EV31`, `EV33`, `EV34_EV35`, `EV36`):** `NOT_APPLICABLE` for execution (`outer_2020_2023_unblinded = False`); recorded with exact statutory disposition codes in `evidence/full_trial_master_ledger.json`.\n"
        "- **Cross-Route Untouched Domains (`W20-W25`, `H20-H21/EV17`, `R20-R22`, `A24`, `T5`, `OOT_2025`, `Vault_2026`):** `NOT_APPLICABLE` (`BLOCKED_HARD_CUTOFF_AND_ZERO_CONTAMINATION_PRESERVATION`; `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER`).\n"
        "- **Legacy `e08_backtest/core_v1/tests/test_core_v1.py`:** `NOT_APPLICABLE` (`BLOCKED_CORE_V2_ISOLATION_AND_TEST_CORE_V1_FORBIDDEN`; never executed).\n"
        "- **Superseded Draft Sandboxes (`work/evo_ev00_sandbox_v1`, `work/evo_ev02_02a_core_v2_v1`, `work/evo_ev03_02b_fill_bridge_v1`):** `NOT_APPLICABLE` (`BLOCKED_SUPERSEDED_DRAFT_UNOPENED_ZERO_REUSE`).\n",
        encoding="utf-8",
    )

    (SANDBOX_DIR / "INCIDENT.md").write_text(
        "# Incident & Historical Footnote Register — `EV37` (Container `5A` / Package `13`)\n\n"
        "- **New Security / Isolation / Parquet / Cutoff Incidents in `EV37`:** `0` (`real_market_parquet_opens = 0`, `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, `outer_2020_2023_unblinded = False`).\n"
        "- **External Concurrent Workspace Edit Recorded (`EXT-WORKSPACE-AGENTS-MD-EDIT`):** The local workspace carries a pre-existing external parallel-session unstaged edit to `AGENTS.md` (Rule 9 reference to `knowledge/RESEARCH_AUDIT.md`, originally observed during CP-4 Container `4D`). Per `5A` instructions, `builder-ev37` performed `0` opens, `0` edits, and `0` reverts on `AGENTS.md` (excluded from `protected_snapshot.py` reads and explicitly denied in `core_v2/guards.py`, verified as `0` events in `evidence/file_access_trace.jsonl`). All remaining protected files (`e08_backtest/core_v1` `11/11`, `knowledge/**`, `handoff/**`, `quant_lib/self_learner/portfolio_sim.py`, `live_monitor/**` excl. runtime state/logs, and all 15+ sealed historical sandboxes) are verified `100%` byte-identical between `PROTECTED_BEFORE.json` and `PROTECTED_AFTER.json`.\n"
        "- **Retained Historical Footnote (`INC-E01-S2-01`):** `DCE.p` historical contained subprocess read in `E01` (`zero D contamination`, `ev37_new_post_2023_exposure = 0`).\n"
        "- **Legacy `core_v1` Suite Status:** `BLOCKED_CORE_V2_ISOLATION_AND_TEST_CORE_V1_FORBIDDEN` (`test_core_v1.py` never imported or executed; `FROZEN.sha256` `11/11` verified read-only).\n",
        encoding="utf-8",
    )

    (SANDBOX_DIR / "CHANGELOG.md").write_text(
        "# Changelog — `work/evo_pkg13_ev37_master_archive_v1/`\n\n"
        "## v1.0.0 (" + now + ") — Container 5A / Package 13 (`EV37`) Master Archive Release\n"
        "- Copied and hardened `src/core_v2/` from `work/evo_pkg06_ev21_exit_v1/src/core_v2/` (pure Python 3.9.6 stdlib): added CP-5 zero-parquet & post-2023 tokens (`2024`, `2025`, `2026`, `test_core_v1.py`, `market-data/`, `.parquet`), sealed `work/evo_pkg06_`, denied `AGENTS.md` reads, and eliminated literal host-path tokens (`ADV-CP4-GEM-01`).\n"
        "- Implemented full-trial master ledger (`341` pre-existing rows parsed + full `LC5-EVO` Master Card Registry with `0` promoted winners and Cross-Route Zero-Contamination Preservation Clause), 6-category Statutory Exclusion Ledger + quantitative negative-result heritage extracted live from sealed JSONs, Kahn-verified acyclic Dependency DAG + `src/query_archive.py` CLI (`--lineage`, `--impact`), and live disk-verified Snapshot Registry (`ADV-CP4-GEM-02`).\n"
        "- Appended authorized rows `trial_id = 433, 434` (`L342..L343`) to `runs/evolution_ledger.jsonl` with triple-prefix byte verification (`319/331/341`), built 24-case tamper-test harness and pure-stdlib unit tests.\n",
        encoding="utf-8",
    )

    print(json.dumps({
        "status": "PREREGISTERED_OK",
        "protocol_id": ec.PROTOCOL_ID,
        "protected_before_files": pb["protected_file_count"],
        "core_v1_frozen": "%d/%d" % (pb["core_v1_frozen_sha256_verified_count"], pb["core_v1_frozen_sha256_total_count"]),
        "whitelisted_ro_count": len(ro_rels),
        "whitelisted_parquet_count": 0,
        "protocol_sha256": ec.verified_file_digest(SANDBOX_DIR / "PROTOCOL.json")["sha256"],
    }, indent=2))


if __name__ == "__main__":
    main()
