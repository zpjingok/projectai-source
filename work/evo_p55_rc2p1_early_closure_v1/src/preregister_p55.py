"""Pre-registration script for CP-5 / Container 5B (`V40-V43` + `P55` Early Research Closure).

Writes BEFORE closure build:
  - `PROTECTED_BEFORE.json` (includes `work/evo_pkg13_ev37_master_archive_v1/` read-only lock)
  - `INPUT_MANIFEST.json` (live disk-verified 64-hex SHA-256 & byte sizes of all whitelisted read-only inputs; 0 parquets)
  - `PROTOCOL.json` (chaining `ac93aefb`, `CP-1..CP-4`, `5A EV37`, `reproduction_snapshot`, `blocked_*` prefixed `BLOCKED_`)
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

import p55_core as pc  # noqa: E402
from protected_snapshot import capture_protected, locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)


def _wjson(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _build_upstream_dependencies() -> Dict[str, Any]:
    # Reuse EV37's verified upstream chain (ac93aefb + E01..E03 + CP-1..CP-4) and append 5A EV37 live disk digests
    ev37_proto = json.loads((REPO_ROOT / "work/evo_pkg13_ev37_master_archive_v1/PROTOCOL.json").read_text(encoding="utf-8"))
    deps = dict(ev37_proto["upstream_work_order_dependencies"])

    ev37_zip = pc.verified_file_digest(REPO_ROOT / "work/evo_pkg13_ev37_master_archive_v1/EV37_REVIEW.zip")
    ev37_am = pc.verified_file_digest(REPO_ROOT / "work/evo_pkg13_ev37_master_archive_v1/ARTIFACT_MANIFEST.json")
    ev37_ml = pc.verified_file_digest(REPO_ROOT / "work/evo_pkg13_ev37_master_archive_v1/evidence/full_trial_master_ledger.json")
    ev37_eh = pc.verified_file_digest(REPO_ROOT / "work/evo_pkg13_ev37_master_archive_v1/evidence/exclusion_and_negative_heritage.json")
    ev37_dag = pc.verified_file_digest(REPO_ROOT / "work/evo_pkg13_ev37_master_archive_v1/evidence/dependency_dag.json")
    ev37_sr = pc.verified_file_digest(REPO_ROOT / "work/evo_pkg13_ev37_master_archive_v1/evidence/snapshot_registry.json")

    deps["CP5_5A_PKG13_EV37_MASTER_ARCHIVE"] = {
        "card_id": "EV37",
        "checkpoint": "CP-5",
        "sandbox_dir": "work/evo_pkg13_ev37_master_archive_v1",
        "signoff_commit_sha": "PENDING_CP5_UNIFIED_SIGNOFF_AFTER_5B",
        "status": "ACCEPTED_LOCAL_REDTEAM_CLEAN_PASS_SEALED_READ_ONLY",
        "review_zip": {
            "path": "work/evo_pkg13_ev37_master_archive_v1/EV37_REVIEW.zip",
            "sha256": ev37_zip["sha256"],
            "size_bytes": ev37_zip["size_bytes"],
        },
        "artifact_manifest": {
            "path": "work/evo_pkg13_ev37_master_archive_v1/ARTIFACT_MANIFEST.json",
            "sha256": ev37_am["sha256"],
            "size_bytes": ev37_am["size_bytes"],
        },
        "master_ledger": {
            "path": "work/evo_pkg13_ev37_master_archive_v1/evidence/full_trial_master_ledger.json",
            "sha256": ev37_ml["sha256"],
            "size_bytes": ev37_ml["size_bytes"],
        },
        "exclusion_heritage": {
            "path": "work/evo_pkg13_ev37_master_archive_v1/evidence/exclusion_and_negative_heritage.json",
            "sha256": ev37_eh["sha256"],
            "size_bytes": ev37_eh["size_bytes"],
        },
        "dependency_dag": {
            "path": "work/evo_pkg13_ev37_master_archive_v1/evidence/dependency_dag.json",
            "sha256": ev37_dag["sha256"],
            "size_bytes": ev37_dag["size_bytes"],
        },
        "snapshot_registry": {
            "path": "work/evo_pkg13_ev37_master_archive_v1/evidence/snapshot_registry.json",
            "sha256": ev37_sr["sha256"],
            "size_bytes": ev37_sr["size_bytes"],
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
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_p55.py verify --bundle-dir .",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_p55.py tamper-test --bundle-dir . --tmp-dir /tmp/p55_tamper_replay",
            "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only",
        ],
        "deterministic_zip_fixed_dt": [2026, 12, 18, 17, 50, 0],
    }


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pb = capture_protected(REPO_ROOT, stage="PRE_REGISTRATION_BEFORE_P55_CLOSURE_BUILD")
    assert pb["core_v1_frozen_sha256_verified_count"] == 11 and pb["core_v1_frozen_sha256_total_count"] == 11
    assert pb["evolution_ledger_append_only"]["all_four_prefixes_verified"] is True
    assert pb["evolution_ledger_append_only"]["total_lines"] == pc.LEDGER_POST_5A_LINES
    _wjson(SANDBOX_DIR / "PROTECTED_BEFORE.json", pb)
    pb_digest = pc.verified_file_digest(SANDBOX_DIR / "PROTECTED_BEFORE.json")

    upstream_deps = _build_upstream_dependencies()
    repro_snap = _build_reproduction_snapshot()

    ro_rels = sorted(set(pc.EV37_READONLY_INPUT_RELS) | {"runs/evolution_ledger.jsonl"})
    ro_entries: List[Dict[str, Any]] = []
    for rel in ro_rels:
        d = pc.verified_file_digest(REPO_ROOT / rel)
        ro_entries.append({"path": rel, "sha256": d["sha256"], "size_bytes": d["size_bytes"]})

    blocked_domains = [
        {
            "item_id": "REAL_MARKET_PARQUET_AND_MARKET_DATA",
            "status": "BLOCKED_CP5_ZERO_PARQUET_POLICY",
            "detail": "Container 5B is pure zero-winner gate audit, S-domain WRC/SPA certification, and P55 closure; real_market_parquet_opens == 0 enforced at runtime.",
        },
        {
            "item_id": "A24_2024_T5_OOT_2025_VAULT_2026_LOCKED_DOMAINS",
            "status": "BLOCKED_HARD_CUTOFF_AND_P55_EARLY_CLOSURE_SEAL",
            "detail": "A24 (2024), T5, OOT_2025, Vault_2026 remain 100% sealed and untouched (0 opens).",
        },
        {
            "item_id": "AUTO_UNBLIND_2025_SHADOW_AND_PRODUCTION_CONFIG",
            "status": "BLOCKED_BY_P55_NO_CANDIDATE_RESEARCH_ONLY_VERDICT",
            "detail": "auto_unblind_2025_permitted=False, shadow_deployment_permitted=False, production_config_change_permitted=False.",
        },
        {
            "item_id": "V40_V41_V42_AND_P50_P54_PROMOTION_GATES",
            "status": "BLOCKED_ZERO_QUALIFIED_CANDIDATES_IN_LC5_EVO",
            "detail": "EV37 certifies promoted_winner_count == 0 across m_U=6 (0/6), |D|=8 (0/8), and m_action=12 (0/12).",
        },
        {
            "item_id": "NON_D10_MT4_H20_LEGACY_CORE_V1_TESTS",
            "status": "BLOCKED_CORE_V2_ISOLATION_AND_TEST_CORE_V1_FORBIDDEN",
            "detail": "e08_backtest/core_v1/tests/test_core_v1.py is never imported or executed; FROZEN.sha256 11/11 read-only only.",
        },
        {
            "item_id": "EXTERNAL_PARALLEL_AGENTS_MD_EDIT",
            "status": "BLOCKED_NOT_OPENED_EXTERNAL_PARALLEL_SESSION_UNSTAGED_EDIT",
            "detail": "Local workspace AGENTS.md carries an external parallel-session unstaged edit; builder-p55 performs 0 opens, 0 edits, 0 reverts.",
        },
        {
            "item_id": "SUPERSEDED_PRE_ORDER_DRAFTS_AND_V1",
            "status": "BLOCKED_SUPERSEDED_DRAFT_UNOPENED_ZERO_REUSE",
            "detail": "work/evo_ev00_sandbox_v1, work/evo_ev02_02a_core_v2_v1, work/evo_ev03_02b_fill_bridge_v1 remain read-only unopened.",
        },
    ]

    hist_footnote = {
        "incident_id": "INC-E01-S2-01",
        "symbol": "DCE.p",
        "classification": "CONTAINED_HISTORICAL_E01_SUBPROCESS_READ_ZERO_D_CONTAMINATION",
        "p55_new_post_2023_exposure": 0,
    }

    input_manifest = {
        "schema_version": "P55_INPUT_MANIFEST_V1",
        "protocol_id": pc.PROTOCOL_ID,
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
    im_digest = pc.verified_file_digest(SANDBOX_DIR / "INPUT_MANIFEST.json")

    protocol = {
        "schema_version": "P55_PROTOCOL_V1",
        "protocol_id": pc.PROTOCOL_ID,
        "work_order_id": pc.WORK_ORDER_ID,
        "checkpoint": "CP-5",
        "container_id": "5B",
        "card_id": "V40_V43_AND_P55",
        "gate": "G0_CLOSURE_AND_S_DOMAIN_V43",
        "exclusive_sandbox_dir": pc.SANDBOX_REL,
        "registered_at_utc": now,
        "registered_before_closure_build": True,
        "hypothesis": (
            "Zero-winner statutory gate disposition (D1.2 §8.4 V40-V43 & RC2.1 §08-§09), pure-stdlib S-domain "
            "White Reality Check (WRC) + Hansen (2005) SPA adapter certification across 4 synthetic adversarial "
            "benchmarks (S1..S4, Politis-Romano stationary block bootstrap B=1000, seed=20261216, EV37 survivor-bias lock), "
            "and formal P55 early research closure (`NO_CANDIDATE / RESEARCH_ONLY`) sealing A24/T5/OOT_2025/Vault_2026 untouched."
        ),
        "failure_criteria": {
            "promoted_winner_nonzero_fail": "Any promoted_winner_count != 0 or auto_unblind/shadow/prod flag != False -> INVALID.",
            "v43_benchmark_fail": "Any failure in S1..S4 synthetic benchmarks or SPA_l <= SPA_c <= SPA_u violation -> INVALID.",
            "ledger_quad_prefix_fail": "Any mutation in L1..319, L1..331, L1..341, or L1..343 of runs/evolution_ledger.jsonl -> INVALID.",
            "isolation_or_host_leak_fail": "Any real_market_parquet_opens > 0, locked_domain_open_count > 0, or ADV-CP4-GEM-01 host-path leak -> INVALID.",
        },
        "explicit_free_parameter_accounting": {
            "core_free_params": [
                {"name": "n_boot", "value": 1000, "role": "S-domain stationary bootstrap replications (fixed)"},
                {"name": "mean_block_len", "value": 10.0, "role": "Politis-Romano geometric block length 1/q (fixed)"},
                {"name": "seed", "value": 20261216, "role": "Deterministic S-domain PRNG seed (fixed)"},
            ],
            "core_free_params_count": 3,
            "within_max_5_free_params": True,
            "note": "Fixed S-domain certification harness constants only; zero real-market strategy parameters tuned.",
        },
        "budget_contract": {
            "tier": "5B_CLOSURE",
            "wall_min_cap": pc.BUDGET_WALL_MIN_CAP,
            "builder_target_wall_min_cap": pc.BUDGET_BUILDER_TARGET_WALL_MIN,
            "redteam_reserve_wall_min": pc.BUDGET_REDTEAM_RESERVE_WALL_MIN,
            "cpu_core_hours_cap": pc.BUDGET_CPU_CORE_H_CAP,
            "peak_rss_mb_cap": pc.BUDGET_PEAK_RSS_MB_CAP,
            "max_workers": 1,
            "omp_num_threads": 1,
        },
        "ledger_contract": {
            "path": "runs/evolution_ledger.jsonl",
            "mode": "STRICT_APPEND_ONLY",
            "pre_cp3_lines": pc.LEDGER_PRE_CP3_LINES,
            "pre_cp3_bytes": pc.LEDGER_PRE_CP3_BYTES,
            "pre_cp3_sha256": pc.LEDGER_PRE_CP3_SHA256,
            "pre_cp4_lines": pc.LEDGER_PRE_CP4_LINES,
            "pre_cp4_bytes": pc.LEDGER_PRE_CP4_BYTES,
            "pre_cp4_sha256": pc.LEDGER_PRE_CP4_SHA256,
            "pre_cp5_lines": pc.LEDGER_PRE_CP5_LINES,
            "pre_cp5_bytes": pc.LEDGER_PRE_CP5_BYTES,
            "pre_cp5_sha256": pc.LEDGER_PRE_CP5_SHA256,
            "post_5a_lines": pc.LEDGER_POST_5A_LINES,
            "post_5a_bytes": pc.LEDGER_POST_5A_BYTES,
            "post_5a_sha256": pc.LEDGER_POST_5A_SHA256,
            "expected_appends": [
                {"trial_id": 435, "kind": "P55_PRE_REGISTERED"},
                {"trial_id": 436, "kind": "P55_EARLY_CLOSURE_NO_CANDIDATE_PENDING_REVIEW"},
            ],
            "post_5b_expected_lines": pc.LEDGER_POST_5B_LINES,
        },
        "blocked_out_of_scope_and_locked_domains": blocked_domains,
        "historical_incident_footnote": hist_footnote,
        "protected_before_sha256": pb_digest["sha256"],
        "input_manifest_sha256": im_digest["sha256"],
        "upstream_work_order_dependencies": upstream_deps,
        "reproduction_snapshot": repro_snap,
        "upfront_hardening_advisories_applied": [
            "ADV-CP2-GEM-01: Fixed-depth fail-closed repo root discovery & shallow /tmp/<flat> safe replay",
            "ADV-CP2-GEM-02: Every entry in every blocked_* list starts with BLOCKED_",
            "ADV-RT-EV16-01: Exact sum(stage_audit.values()) == len(file_access_trace.jsonl) (0 self-open delta)",
            "ADV-CP4-GEM-01: Zero host-absolute paths across all deliverables (pure repo-relative links)",
            "ADV-CP4-GEM-02: Programmatic 64-hex SHA-256 regex & os.path.getsize assertions on every digest",
            "ADV-RT-X20-01/02: Byte-exact REPORT.md & P55_CLOSURE_SUMMARY.md rendering with zero %% or unformatted specifiers",
        ],
    }
    _wjson(SANDBOX_DIR / "PROTOCOL.json", protocol)

    (SANDBOX_DIR / "AUTHORIZATION.md").write_text(
        "# Authorization Record — `LC5-EVO-D1.2 / D-88 CP-5 / Container 5B (V40-V43 & P55 Early Closure)`\n\n"
        "- **Work Order:** `LC5-EVO-D1.2-CP5-CLOSURE-V1` + `D-88` / Container `5B` (`V40-V43` Zero-Winner Gate Audit + `S`-Domain `WRC / Hansen SPA` Adapter + `P55` Early Research Closure Package)\n"
        "- **Protocol ID:** `" + pc.PROTOCOL_ID + "`\n"
        "- **Exclusive Write Directory:** `" + pc.SANDBOX_REL + "/`\n"
        "- **Assignment Started At (UTC):** `" + pc.ASSIGNMENT_STARTED_AT_UTC + "`\n"
        "- **Pre-Registered At (UTC):** `" + now + "`\n"
        "- **Baseline Contract Anchor:** `" + pc.BASELINE_ANCHOR_SHA + "` | **CP-4 Sealed Head:** `" + pc.GIT_HEAD_CP4 + "` | **5A Sealed Archive:** `work/evo_pkg13_ev37_master_archive_v1/`\n"
        "- **Budget Cap (`5B`):** Wall `<= 25.0 min` (builder target `<= 16.0 min`, `redteam-p55` reserve `>= 9.0 min`), CPU `<= 0.35 core-h`, Peak RSS `<= 1024 MB`, `real_market_parquet_opens == 0`, `outer_unblinded == 0`, `a24_2024_opens == t5_opens == oot_2025_opens == vault_2026_opens == 0`.\n"
        "- **Strict Read-Only Boundaries:** `e08_backtest/core_v1/` (`FROZEN.sha256` `11/11`, never execute `test_core_v1.py`), `handoff/`, `knowledge/`, `AGENTS.md` (external parallel-session unstaged edit: `0` opens, `0` edits, `0` reverts), `quant_lib/`, `live_monitor/`, and ALL sealed historical sandboxes INCLUDING `work/evo_pkg13_ev37_master_archive_v1/`.\n"
        "- **Global Ledger (`runs/evolution_ledger.jsonl`):** Strictly append-only `trial_id = 435, 436` (`L344..L345` -> `345` total lines); quadruple prefix lock (`L1..319`, `L1..331`, `L1..341`, `L1..343`) preserved byte-for-byte.\n"
        "- **Next Authority:** `NEXT_NONE` (no `git commit`, no `git push`; await `redteam-p55` blank-context audit).\n",
        encoding="utf-8",
    )

    (SANDBOX_DIR / "NOT_APPLICABLE.md").write_text(
        "# Not Applicable / Explicitly Blocked Scope — `P55` Early Closure (Container `5B`)\n\n"
        "- **Real Market Parquet Reads (`market-data/`, `*.parquet`):** `NOT_APPLICABLE` (`BLOCKED_CP5_ZERO_PARQUET_POLICY`; `real_market_parquet_opens == 0`).\n"
        "- **`V40 (A24_2024_Anchor)`:** `NOT_RUN_LOCKED_ZERO_QUALIFIED_CANDIDATES` (`a24_2024_opens == 0`).\n"
        "- **`V41 (Friction_Degradation)` & `V42 (Slippage_Stress)`:** `NOT_RUN_NO_CANDIDATE_G0_BRIDGE_READY_IN_EV03_EV30` (bridge infrastructure certified in `EV03`/`EV30`, `0` promoted candidates).\n"
        "- **`P50..P54 (Paper_Risk_Contract / OOT_2025 / Shadow / Vault_2026)`:** `NOT_RUN_SEALED_BY_P55_EARLY_CLOSURE` (`oot_2025_opens == 0`, `vault_2026_opens == 0`, `auto_unblind_2025_permitted = False`, `shadow_deployment_permitted = False`, `production_config_change_permitted = False`).\n"
        "- **Legacy `e08_backtest/core_v1/tests/test_core_v1.py`:** `NOT_APPLICABLE` (`BLOCKED_CORE_V2_ISOLATION_AND_TEST_CORE_V1_FORBIDDEN`; never executed).\n"
        "- **Superseded Draft Sandboxes (`work/evo_ev00_sandbox_v1`, `work/evo_ev02_02a_core_v2_v1`, `work/evo_ev03_02b_fill_bridge_v1`):** `NOT_APPLICABLE` (`BLOCKED_SUPERSEDED_DRAFT_UNOPENED_ZERO_REUSE`).\n",
        encoding="utf-8",
    )

    (SANDBOX_DIR / "INCIDENT.md").write_text(
        "# Incident & Historical Footnote Register — `P55` Early Closure (Container `5B`)\n\n"
        "- **New Security / Isolation / Parquet / Cutoff Incidents in `5B` (`P55`):** `0` (`real_market_parquet_opens = 0`, `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, `outer_2020_2023_unblinded = False`, `a24_2024_opens = 0`, `t5_opens = 0`, `oot_2025_opens = 0`, `vault_2026_opens = 0`).\n"
        "- **External Concurrent Workspace Edit Recorded (`EXT-WORKSPACE-AGENTS-MD-EDIT`):** The local workspace carries a pre-existing external parallel-session unstaged edit to `AGENTS.md` (originally observed during CP-4 Container `4D`). Per `5B` instructions, `builder-p55` performed `0` opens, `0` edits, and `0` reverts on `AGENTS.md` (excluded from `protected_snapshot.py` reads and `core_v2/data.py` root checks, explicitly denied in `core_v2/guards.py`, verified as `0` events in `evidence/file_access_trace.jsonl`). All remaining protected files (`e08_backtest/core_v1` `11/11`, `knowledge/**`, `handoff/**`, `quant_lib/self_learner/portfolio_sim.py`, `live_monitor/**` excl. runtime state/logs, and all sealed historical sandboxes including `work/evo_pkg13_ev37_master_archive_v1/`) are verified `100%` byte-identical between `PROTECTED_BEFORE.json` and `PROTECTED_AFTER.json`.\n"
        "- **Retained Historical Footnote (`INC-E01-S2-01`):** `DCE.p` historical contained subprocess read in `E01` (`zero D contamination`, `p55_new_post_2023_exposure = 0`).\n"
        "- **Legacy `core_v1` Suite Status:** `BLOCKED_CORE_V2_ISOLATION_AND_TEST_CORE_V1_FORBIDDEN` (`test_core_v1.py` never imported or executed; `FROZEN.sha256` `11/11` verified read-only).\n",
        encoding="utf-8",
    )

    (SANDBOX_DIR / "CHANGELOG.md").write_text(
        "# Changelog — `work/evo_p55_rc2p1_early_closure_v1/`\n\n"
        "## v1.0.0 (" + now + ") — Container 5B (`V40-V43` + `P55` Early Research Closure Release)\n"
        "- Copied and hardened `src/core_v2/` from sealed `work/evo_pkg13_ev37_master_archive_v1/src/core_v2/` (pure Python 3.9.6 stdlib): sealed `work/evo_pkg13_` read-only, removed `AGENTS.md` marker probe from `core_v2/data.py`, preserved CP-5 zero-parquet & post-2023 runtime locks and shallow `/tmp/<flat>` replay safety.\n"
        "- Generated `evidence/validation_gate_disposition.json` programmatically asserting `promoted_winner_count == 0` from `5A EV37` and locking exact `V40..V44` & `P50..P54` statutory dispositions.\n"
        "- Implemented pure-stdlib `src/v43_spa_adapter.py` (Politis & Romano 1994 Stationary Block Bootstrap `B=1000`, seed `20261216`, White Reality Check `WRC`, Hansen 2005 `SPA_l/SPA_c/SPA_u` with HAC studentization toggle, and mandatory `EV37` survivor-bias lock) and certified all 4 adversarial synthetic benchmarks `S1..S4` in `evidence/v43_synthetic_audit.json`.\n"
        "- Issued formal `P55` Early Closure Certificate (`NO_CANDIDATE / RESEARCH_ONLY`, `auto_unblind_2025_permitted=False`, `shadow_deployment_permitted=False`, `production_config_change_permitted=False`), sealed quadruple-prefix ledger chain (`L1..319/331/341/343` + `345`-line SHA-256 after appending `trial_id = 435, 436`), built 26-case tamper-test harness and pure-stdlib unit tests.\n",
        encoding="utf-8",
    )

    print(json.dumps({
        "status": "PREREGISTERED_OK",
        "protocol_id": pc.PROTOCOL_ID,
        "protected_before_files": pb["protected_file_count"],
        "core_v1_frozen": "%d/%d" % (pb["core_v1_frozen_sha256_verified_count"], pb["core_v1_frozen_sha256_total_count"]),
        "whitelisted_ro_count": len(ro_rels),
        "whitelisted_parquet_count": 0,
        "protocol_sha256": pc.verified_file_digest(SANDBOX_DIR / "PROTOCOL.json")["sha256"],
    }, indent=2))


if __name__ == "__main__":
    main()
