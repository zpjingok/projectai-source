"""Pre-registration script (`seq=0`, BEFORE first data read) for
`LC5-EVO-D1.2 / D-88 CP-4 / Container 4B / Package 07 (EV30 Account Action & Risk Capability Matrix · Pure G0)`.

Pure Python 3.9.6 standard library ONLY.
Writes:
  - `PROTECTED_BEFORE.json`
  - `INPUT_MANIFEST.json`
  - `PROTOCOL.json`
  - `AUTHORIZATION.md`
  - `ATTEMPT_LEDGER.jsonl` (`seq=0`)
Does NOT modify `runs/evolution_ledger.jsonl` (Pure G0!).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Dict

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from ev30_adapter import __version__ as ADAPTER_VERSION  # noqa: E402
from ev30_adapter.config import (  # noqa: E402
    FROZEN_PORTFOLIO_RISK_CONFIG,
    PORTFOLIO_SIM_STATIC_PROVENANCE,
)
from protected_snapshot import (  # noqa: E402
    EXPECTED_LEDGER_BYTES,
    EXPECTED_LEDGER_LINES,
    EXPECTED_LEDGER_SHA256,
    capture_protected,
    locate_repo_root,
)

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
ASSIGNMENT_STARTED_UTC = "2026-12-18T14:56:34Z"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _ref(rel: str) -> Dict[str, Any]:
    p = REPO_ROOT / rel
    return {"path": rel, "sha256": _sha(p), "size_bytes": p.stat().st_size}


def _wj(p: Path, obj: Any) -> str:
    txt = json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    p.write_text(txt, encoding="utf-8")
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()


def build_upstream_dependencies() -> Dict[str, Any]:
    """Chain complete upstream work-order hashes from Pkg05 + add 4A Pkg05 & EV03 parity files."""
    pkg05_proto = json.loads((REPO_ROOT / "work/evo_pkg05_ev14_ev13_v1/PROTOCOL.json").read_text(encoding="utf-8"))
    deps: Dict[str, Any] = dict(pkg05_proto["upstream_work_order_dependencies"])

    deps["4A_PKG05_EV14_EV13"] = {
        "status": "EV14_G2_SLOT_FAIL_EV13_DEFERRED_PASS_LOCAL_REDTEAM (ADV-RT-PKG05-01..03)",
        "sandbox_dir": "work/evo_pkg05_ev14_ev13_v1",
        "ledger_trial_ids": [423, 424, 425, 426],
        "artifacts": {
            "ARTIFACT_MANIFEST.json": _ref("work/evo_pkg05_ev14_ev13_v1/ARTIFACT_MANIFEST.json"),
            "PKG05_REVIEW.zip": _ref("work/evo_pkg05_ev14_ev13_v1/PKG05_REVIEW.zip"),
            "PROTOCOL.json": _ref("work/evo_pkg05_ev14_ev13_v1/PROTOCOL.json"),
            "INPUT_MANIFEST.json": _ref("work/evo_pkg05_ev14_ev13_v1/INPUT_MANIFEST.json"),
            "INDEPENDENT_REVIEW_LOCAL.md": _ref("work/evo_pkg05_ev14_ev13_v1/INDEPENDENT_REVIEW_LOCAL.md"),
            "REDTEAM_PRIOR_SEAL.json": _ref("work/evo_pkg05_ev14_ev13_v1/REDTEAM_PRIOR_SEAL.json"),
            "PKG05_SUMMARY.md": _ref("work/evo_pkg05_ev14_ev13_v1/PKG05_SUMMARY.md"),
        },
    }
    deps["02b_EV03_readonly_parity_ground_truth"] = {
        "account_ledger_sanitized_jsonl": _ref("work/evo_ev03_fill_bridge_v1/evidence/account_ledger_sanitized.jsonl"),
        "fills_diff_parquet": _ref("work/evo_ev03_fill_bridge_v1/d_only_local/fills_diff.parquet"),
        "cash_equity_conservation_json": _ref("work/evo_ev03_fill_bridge_v1/evidence/cash_equity_conservation.json"),
        "reason_coverage_json": _ref("work/evo_ev03_fill_bridge_v1/evidence/reason_coverage.json"),
        "fills_diff_audit_json": _ref("work/evo_ev03_fill_bridge_v1/evidence/fills_diff_audit.json"),
        "cost_table_json": _ref("e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json"),
        "e01_signal_identity_index": _ref("work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet"),
    }
    deps["portfolio_sim_static_readonly_reference"] = {
        **_ref("quant_lib/self_learner/portfolio_sim.py"),
        "audit_mode": PORTFOLIO_SIM_STATIC_PROVENANCE["audit_mode"],
        "audited_line_ranges": PORTFOLIO_SIM_STATIC_PROVENANCE["audited_line_ranges"],
    }
    deps["chain_summary"] = {
        "baseline_contract_anchor_head": "ac93aefb6fe14dd1941b3144b2221b010fc1f209",
        "01c_EV01_commit": "df29943beeeaf802469b59fcaa1273bd23842a56",
        "02a_EV02_and_02b_EV03_commit": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "CP3_3A_3B_3C_commit": "a136a19501688d7c1077cdb1c3eba55c84519e1f",
        "4A_PKG05_review_zip_sha256": deps["4A_PKG05_EV14_EV13"]["artifacts"]["PKG05_REVIEW.zip"]["sha256"],
    }
    return deps


def build_reproduction_snapshot() -> Dict[str, Any]:
    return {
        "build_compute_python": {
            "executable": "./.venv/bin/python3 -B",
            "version": "3.12.10",
            "key_libraries": {"numpy": "2.5.4", "pyarrow": "25.0.1"},
            "omp_num_threads": 1,
            "openblas_num_threads": 1,
            "max_workers": 1,
        },
        "offline_replay_python": {
            "executable": "/usr/bin/python3 -B -W error::ResourceWarning",
            "version": "3.9.6",
            "stdlib_only": True,
            "third_party_dependencies": [],
        },
        "exact_offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev30.py verify --bundle-dir .",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev30.py tamper-test --bundle-dir . --tmp-dir /tmp/ev30_tamper_replay",
            "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only",
        ],
        "fixed_random_seeds": {
            "decimal_precision": 28,
            "deterministic_priority_hash_algo": "sha256(t_now|symbol|event_uid)",
            "causal_prefix_split_ts_shanghai": 1609459200,
        },
    }


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. Capture PROTECTED_BEFORE.json (verifies core_v1 11/11 and ledger untouched!)
    pb = capture_protected(REPO_ROOT, stage="PREREGISTER_BEFORE_DATA_READ")
    if pb["core_v1_frozen_sha256_verified_count"] != 11:
        raise SystemExit("core_v1 FROZEN.sha256 check failed!")
    if not pb["evolution_ledger_pure_g0_immutable"]["byte_identical_to_pre_4b"]:
        raise SystemExit("runs/evolution_ledger.jsonl does not match expected pre-4B state!")
    pb_sha = _wj(SANDBOX_DIR / "PROTECTED_BEFORE.json", pb)

    # Load EV03 whitelisted D10 contract parquets & 331 segments (read-only)
    ev03_im = json.loads((REPO_ROOT / "work/evo_ev03_fill_bridge_v1/INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    upstream_deps = build_upstream_dependencies()
    repro_snap = build_reproduction_snapshot()

    historical_incident = {
        "incident_id": "INC-E01-S2-01",
        "symbol": "DCE.p",
        "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
        "new_post_2023_exposure": 0,
    }

    blocked_inputs = [
        {
            "item_id": "OOT_2025_AND_VAULT_2026_DATA",
            "status": "BLOCKED_HARD_CUTOFF_LT_1704067200_AND_NO_ZPJ_RELEASE",
            "detail": "Physically blocked by PyArrow pushdown (< 1704038400 UTC) and core_v2.guards.",
        },
        {
            "item_id": "T5_A24_MT4_AND_GOLD_SILVER",
            "status": "BLOCKED_D10_WHITELIST_ONLY_AND_ADV_RT_PKG05_01",
            "detail": "CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br, /a24/, a24_, /t5/, t5_, MT4, SHFE.au/ag denied before open.",
        },
        {
            "item_id": "VOLUME_OPEN_INTEREST_ORDERFLOW",
            "status": "BLOCKED_PURE_OHLC_IRON_LAW",
            "detail": "Dual-lock column guard projects datetime/open/high/low/close only.",
        },
        {
            "item_id": "QUANT_LIB_RUNTIME_IMPORT_AND_CORE_V1_TEST_EXECUTION",
            "status": "BLOCKED_ZERO_RUNTIME_OPEN_AND_NO_TEST_CORE_V1",
            "detail": "quant_lib/self_learner/portfolio_sim.py audited statically ONLY; e08_backtest/core_v1/tests/test_core_v1.py NEVER run.",
        },
        {
            "item_id": "EVOLUTION_LEDGER_WRITE_IN_PURE_G0",
            "status": "BLOCKED_PURE_G0_LEDGER_IMMUTABLE",
            "detail": "runs/evolution_ledger.jsonl stays 100% byte-identical (335 lines, 232,902 B, b72ff18d...).",
        },
        {
            "item_id": "DOWNSTREAM_STRATEGY_EVAL_V41_P50_LIVE_CUTOVER",
            "status": "BLOCKED_PURE_G0_CAPABILITY_MATRIX_ONLY",
            "detail": "No strategy PnL promotion, no V41/V43/P50/live_monitor cutover; NEXT_NONE.",
        },
    ]

    input_manifest = {
        "schema_version": "EV30_INPUT_MANIFEST_V1",
        "registered_at_utc": now,
        "registered_before_first_data_read": True,
        "exclusive_sandbox_dir": "work/evo_pkg07_ev30_capabilities_v1",
        "d_cutoff_shanghai_exclusive": 1704067200,
        "d_cutoff_utc_exclusive": 1704038400,
        "authorized_symbols_d10": ev03_im["authorized_symbols_d10"],
        "forbidden_symbols_t5": ev03_im["forbidden_symbols_t5"],
        "historical_incident_footnote": historical_incident,
        "blocked_inputs": blocked_inputs,
        "whitelisted_e01_signal_identity_index": ev03_im["whitelisted_e01_signal_identity_index"],
        "whitelisted_cost_table_json": ev03_im["whitelisted_cost_table_json"],
        "whitelisted_ev03_readonly_parity_files": [
            "work/evo_ev03_fill_bridge_v1/evidence/account_ledger_sanitized.jsonl",
            "work/evo_ev03_fill_bridge_v1/d_only_local/fills_diff.parquet",
        ],
        "whitelisted_d10_contract_parquets": ev03_im["whitelisted_d10_contract_parquets"],
        "whitelisted_d10_segments_331": ev03_im["whitelisted_d10_segments_331"],
        "upstream_work_order_dependencies": upstream_deps,
        "reproduction_snapshot": repro_snap,
    }
    im_sha = _wj(SANDBOX_DIR / "INPUT_MANIFEST.json", input_manifest)

    protocol = {
        "schema_version": "LC5_EVO_D1_2_CP4_4B_PKG07_EV30_PROTOCOL_V1",
        "protocol_id": "LC5-EVO-D1.2-CP4-4B-PKG07-EV30-V1",
        "work_order": "LC5-EVO-D1.2 / D-88 CP-4 / Container 4B / Package 07 (EV30 Pure G0)",
        "checkpoint": "CP-4",
        "container_id": "4B",
        "package_id": "07",
        "card_id": "EV30",
        "gate": "G0",
        "adapter_version": ADAPTER_VERSION,
        "registered_at_utc": now,
        "registered_before_first_data_read": True,
        "exclusive_sandbox_dir": "work/evo_pkg07_ev30_capabilities_v1",
        "input_manifest_sha256": im_sha,
        "protected_before_sha256": pb_sha,
        "historical_incident_footnote": historical_incident,
        "hypothesis": "An isolated, exact-Decimal EV30 account-action & portfolio-risk adapter can preserve 100% trade-by-trade, day-by-day, reject-reason, and < 1e-9 CNY cash/risk conservation parity with EV03 in LEGACY_COMPAT mode while independently certifying all 6 D1.2 §7.1/EV30 action capabilities and mandatory §8.2/§9.3 counterexamples without loosening any risk invariant.",
        "failure_criteria": "Any mismatch vs EV03 in LEGACY_COMPAT (trades != 6,425 or signals != 28,963 or end_equity != 1,112,908.8120 CNY or residual >= 1e-9 CNY), any failing mandatory counterexample (T10..T14, G-NEW-02, X05, L704), any implicit capability cross-unlock or misreporting legacy-blocked action as zero effect, any locked-domain/repo-other/network trace violation, any mutation to runs/evolution_ledger.jsonl or protected trees, or any non-deterministic replay.",
        "explicit_free_parameter_accounting": {
            "tunable_strategy_parameters": 0,
            "frozen_institutional_constants_source": "quant_lib/self_learner/portfolio_sim.py (static audit) + D1.2 §7.1/EV30",
            "frozen_portfolio_risk_config": FROZEN_PORTFOLIO_RISK_CONFIG.to_frozen_dict(),
        },
        "clock_cutoff_contract": {
            "d_cutoff_shanghai_exclusive": 1704067200,
            "d_cutoff_utc_exclusive": 1704038400,
            "causal_wave_key_rule": "Online causal wave key constructed strictly from events <= t_now; post-hoc merged wave keys strictly offline statistics only.",
            "subbar_5m_slice_rule": "ADV-RT-EV03-04 strict close_ts <= bar_close_ts in EV30 unified mode; LEGACY_COMPAT retains EV03 parity.",
        },
        "pure_g0_ledger_contract": {
            "evolution_ledger_path": "runs/evolution_ledger.jsonl",
            "evolution_ledger_immutable_pure_g0": True,
            "expected_lines": EXPECTED_LEDGER_LINES,
            "expected_bytes": EXPECTED_LEDGER_BYTES,
            "expected_sha256": EXPECTED_LEDGER_SHA256,
            "local_attempt_ledger_path": "work/evo_pkg07_ev30_capabilities_v1/ATTEMPT_LEDGER.jsonl",
        },
        "six_independent_capability_stamps": [
            "LEGACY_COMPAT",
            "INITIAL_SIZE",
            "REOPEN_SAME_WAVE",
            "ADD_PROTECTED",
            "PARTIAL_AND_SPLIT_SLEEVE",
            "PRIORITY",
        ],
        "mandatory_synthetic_counterexamples": [
            "T10",
            "T11",
            "T12",
            "T13",
            "T14",
            "G-NEW-02",
            "X05",
            "CE_L704_ARITH",
            "CE_PARTIAL_FILL_CANCEL_AND_DOUBLE_STOP",
            "CE_ADV_EV30_01_AND_RT_EV03_01_04_AND_LEGACY_BLOCKED",
        ],
        "upfront_hardening_advisories_applied": [
            "ADV-RT-PKG05-01: added /a24/, a24_, /t5/, t5_ to core_v2/guards.py FORBIDDEN_PATH_TOKENS",
            "ADV-CP2-GEM-01/02: fail-closed REPO_ROOT + verify_ev30.py enforces BLOCKED_ prefix on all blocked_* entries",
            "ADV-RT-U20-02/03: /tmp symlink realpath guard + case-insensitive left-boundary forbidden token matcher + work/evo_pkg05_ sealed",
            "ADV-RT-PKG03-02: exact trace_total_events match + PROTOCOL vs evidence cross-checks + max_close_ts < 1704067200",
            "ADV-RT-EV16-01: audit_summary captured BEFORE dump_trace_jsonl so stage_sum == trace_total_events (0 self-open delta)",
            "ADV-EV30-01: per-symbol independent held_symbols release in multi-symbol portfolios",
            "ADV-RT-EV03-01..05: sl_open_exact vs sl_gap_overshoot, exit-side adverse limit-lock deferral (D1.2 §3.3.5), sparse night-only settlement-day guard, strict 5m <= bar_close_ts & min(cash_cny, equity_mtm) sizing, Paasche/Laspeyres path_1t anchor labeling",
        ],
        "blocked_out_of_scope_and_locked_domains": blocked_inputs,
        "budget_contract": {
            "container_id": "4B",
            "tier": "M",
            "assignment_started_at_utc": ASSIGNMENT_STARTED_UTC,
            "container_total_wall_minutes": 240.0,
            "container_total_core_hours": 16.0,
            "local_cap_wall_minutes": 180.0,
            "local_cap_core_hours": 12.0,
            "builder_target_wall_minutes": 120.0,
            "builder_target_core_hours": 8.0,
            "cloud_gemini_min_reserve_wall_minutes": 60.0,
            "cloud_gemini_min_reserve_core_hours": 4.0,
            "max_review_zip_mb": 5.0,
            "peak_ram_gb_cap": 8.0,
            "cpu_ram_util_cap_pct": 70.0,
        },
        "ceiling_self_report": {
            "engineering": "EV30_CAPABILITY_MATRIX_G0_PENDING_REVIEW",
            "calibration": "CALIBRATION_NOT_RUN",
            "strategy_evaluation": "NO_STRATEGY_EVALUATION",
            "next_authority": "NEXT_NONE",
        },
        "upstream_work_order_dependencies": upstream_deps,
        "reproduction_snapshot": repro_snap,
    }
    proto_sha = _wj(SANDBOX_DIR / "PROTOCOL.json", protocol)

    (SANDBOX_DIR / "AUTHORIZATION.md").write_text(
        "# Work Order Authorization (`LC5-EVO-D1.2 / D-88 CP-4 / Container 4B / Package 07 · EV30 Pure G0`)\n\n"
        "- **Work Order:** `Container 4B` — Package `07` (`EV30` Account Action & Risk Capability Matrix · Pure `G0`)\n"
        "- **Authority Source:** `LC5-EVO-D1.2` (`§7.1`, `EV30` L414–443, `§8.2`, `§9.3` L700/L704) + `D-88` `CP-4` Coordinator Brief (`#39`)\n"
        "- **Exclusive Write Sandbox:** `work/evo_pkg07_ev30_capabilities_v1/`\n"
        "- **Pure G0 Ledger Lock:** `runs/evolution_ledger.jsonl` is 100% read-only (`335` lines, `232,902` B, SHA-256 `b72ff18d13b7970c48743d97f97507e881ee46f8a21055a2119c2bc498ecaa31`); all EV30 attempts are recorded exclusively in `ATTEMPT_LEDGER.jsonl`.\n"
        "- **Read-Only Protected Domains:** `e08_backtest/core_v1/**` (`11/11` `FROZEN.sha256`, `test_core_v1.py` NEVER run), `quant_lib/self_learner/portfolio_sim.py` (static read-only text audit ONLY, NEVER imported/opened at runtime), `knowledge/**`, `handoff/**`, `AGENTS.md`, `live_monitor/**`, and all sealed historical sandboxes (`work/e01..03*`, `work/evo_ev00..03*`, `work/evo_u20_*`, `work/evo_pkg03_*`, `work/evo_pkg04_*`, `work/evo_pkg05_*`).\n"
        "- **Budget Cap:** `M` tier `240.00 min / 16.0000 core-h` total; local cap `180.00 min / 12.0000 core-h`; Builder target `<= 120.00 min / 8.0000 core-h`; Cloud Gemini reserve `>= 60.00 min / 4.0000 core-h`.\n"
        "- **Ceiling & Stop Rule:** Pure `G0` capability certification only; `CALIBRATION_NOT_RUN`, `NO_STRATEGY_EVALUATION`, `NEXT_NONE`; NO `git commit` or `git push`.\n",
        encoding="utf-8",
    )

    # Write seq=0 to ATTEMPT_LEDGER.jsonl
    entry0 = {
        "seq": 0,
        "phase": "PREREGISTER_BEFORE_DATA_READ",
        "timestamp_utc": now,
        "protocol_sha256": proto_sha,
        "input_manifest_sha256": im_sha,
        "protected_before_sha256": pb_sha,
        "market_data_files_read": 0,
        "wall_seconds": 0.0,
        "cpu_seconds": 0.0,
        "peak_rss_bytes": 0,
        "status": "PREREGISTERED",
    }
    (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").write_text(
        json.dumps(entry0, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps({"status": "PREREGISTER_OK", "protocol_sha256": proto_sha, "input_manifest_sha256": im_sha, "protected_before_sha256": pb_sha}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
