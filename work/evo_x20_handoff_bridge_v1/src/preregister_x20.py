"""Pre-registration (pure Python 3.9.6 stdlib) for LC5-EVO-D1.2 / D-88 CP-4 / Container 4C (`X20`).

Writes, STRICTLY BEFORE any episode or market-data read:
  AUTHORIZATION.md, INPUT_MANIFEST.json, PROTOCOL.json, PROTECTED_BEFORE.json,
  CHANGELOG.md, NOT_APPLICABLE.md, INCIDENT.md.
Re-running after first data read is refused.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Dict, List

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from protected_snapshot import capture_protected, locate_repo_root  # noqa: E402
import x20_core as xc  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _art(rel: str) -> Dict[str, Any]:
    p = REPO_ROOT / rel
    if not p.is_file():
        raise SystemExit("Required upstream artifact missing: " + rel)
    return {"path": rel, "sha256": _sha(p), "size_bytes": p.stat().st_size}


def _wjson(p: Path, obj: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    if (SANDBOX_DIR / "evidence" / "discovery_union_D.json").exists() or (
        SANDBOX_DIR / "evidence" / "p0_blind_precheck.json"
    ).exists():
        raise SystemExit("REFUSED: X20 execution already started; protocol is frozen (log edits in CHANGELOG.md).")

    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Verify global runs/evolution_ledger.jsonl exact pre-4C state (335 lines, 232,902 B, SHA b72ff18d...)
    ledger_bytes = (REPO_ROOT / "runs/evolution_ledger.jsonl").read_bytes()
    ledger_lines = ledger_bytes.decode("utf-8").splitlines(keepends=True)
    assert hashlib.sha256(ledger_bytes[: xc.LEDGER_PRE_CP3_BYTES]).hexdigest() == xc.LEDGER_PRE_CP3_SHA256
    assert hashlib.sha256(ledger_bytes[: xc.LEDGER_PRE_4A_BYTES]).hexdigest() == xc.LEDGER_PRE_4A_SHA256
    assert len(ledger_lines) == xc.LEDGER_PRE_4C_LINES and len(ledger_bytes) == xc.LEDGER_PRE_4C_BYTES
    assert hashlib.sha256(ledger_bytes).hexdigest() == xc.LEDGER_PRE_4C_SHA256

    # Build complete chained upstream_work_order_dependencies
    pkg05_pr = json.loads((REPO_ROOT / xc.PKG05_REL / "PROTOCOL.json").read_text(encoding="utf-8"))
    deps: Dict[str, Any] = json.loads(json.dumps(pkg05_pr["upstream_work_order_dependencies"]))

    pkg05_arts = {}
    for rel in (
        "PROTOCOL.json", "INPUT_MANIFEST.json", "ARTIFACT_MANIFEST.json",
        "PKG05_REVIEW.zip", "PKG05_SUMMARY.md", "INDEPENDENT_REVIEW_LOCAL.md",
        "REDTEAM_PRIOR_SEAL.json", "evidence/family_manifest.json",
        "evidence/p2_ev14_scores.json", "evidence/ev13_conditional_decision.json",
    ):
        pkg05_arts[rel.replace("/", "__")] = _art(xc.PKG05_REL + "/" + rel)
    deps["4A_PKG05_EV14_EV13"] = {
        "artifacts": pkg05_arts,
        "git_base_sha": xc.GIT_HEAD_CP3,
        "ledger_trial_ids": [423, 424, 425, 426],
        "status": "EV14=G2_SLOT_FAIL(p=0.068097) / EV13=DEFERRED_NO_UPSTREAM_U_POSITIVE(p=1.0) / PASS_LOCAL_REDTEAM",
    }

    pkg07_arts = {}
    for rel in (
        "PROTOCOL.json", "INPUT_MANIFEST.json", "ARTIFACT_MANIFEST.json",
        "EV30_REVIEW.zip", "EV30_SUMMARY.md", "INDEPENDENT_REVIEW_LOCAL.md",
        "REDTEAM_PRIOR_SEAL.json", "evidence/capability_matrix.json",
        "evidence/risk_ledger.json",
    ):
        pkg07_arts[rel.replace("/", "__")] = _art(xc.PKG07_REL + "/" + rel)
    deps["4B_PKG07_EV30"] = {
        "artifacts": pkg07_arts,
        "git_base_sha": xc.GIT_HEAD_CP3,
        "pure_g0_zero_ledger_writes": True,
        "status": "6/6_INDEPENDENT_STAMPS_CERTIFIED_G0 / PASS_LOCAL_REDTEAM (ADV-RT-EV30-01..04)",
    }

    deps["historical_discovery_sources_E02_E03"] = {
        "E02_results_step3": _art(xc.E02_REL + "/results_step3.json"),
        "E03_primary_world_close_step3": _art(xc.E03_REL + "/primary_world_close_and_ambiguity_step3.json"),
    }
    deps["02b_EV03_fill_bridge_anchors"] = {
        "FILL_BRIDGE_G0": _art(xc.EV03_REL + "/evidence/FILL_BRIDGE_G0.json"),
        "account_ledger_sanitized": _art(xc.EV03_REL + "/evidence/account_ledger_sanitized.jsonl"),
        "fills_diff_parquet": _art(xc.EV03_REL + "/d_only_local/fills_diff.parquet"),
    }
    deps["3A_U20_mother_anchors"] = {
        "p2_u20_scores": _art(xc.U20_REL + "/evidence/p2_u20_scores.json"),
        "u20_baseline_anchor": _art(xc.U20_REL + "/evidence/u20_baseline_anchor.json"),
        "u20_mother_pool_parquet": _art(xc.U20_REL + "/d_only_local/u20_mother_pool.parquet"),
        "u20_features_and_train_y_parquet": _art(xc.U20_REL + "/d_only_local/u20_features_and_train_y.parquet"),
    }
    deps["3B_PKG03_anchors"] = {
        "p1_calibration_ev10": _art(xc.PKG03_REL + "/evidence/p1_calibration_ev10.json"),
        "p2_ev11_scores": _art(xc.PKG03_REL + "/evidence/p2_ev11_scores.json"),
        "ev12_knowledge": _art(xc.PKG03_REL + "/evidence/ev12_knowledge.json"),
        "sec10_3_decision": _art(xc.PKG03_REL + "/evidence/sec10_3_decision.json"),
    }
    deps["chain_summary"] = {
        "01c_EV01_commit": "df29943beeeaf802469b59fcaa1273bd23842a56",
        "02a_EV02_and_02b_EV03_commit": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "CP3_3A_3B_3C_commit": xc.GIT_HEAD_CP3,
        "4A_PKG05_EV14_EV13_artifact_manifest_sha256": pkg05_arts["ARTIFACT_MANIFEST.json"]["sha256"],
        "4B_PKG07_EV30_artifact_manifest_sha256": pkg07_arts["ARTIFACT_MANIFEST.json"]["sha256"],
        "baseline_contract_anchor_head": xc.BASELINE_CONTRACT_ANCHOR_HEAD,
    }

    repro = {
        "build_compute_python": {
            "executable": "./.venv/bin/python3 -B",
            "key_libraries": {"numpy": "2.5.4", "pandas": "2.3.3", "pyarrow": "25.0.1", "scipy": "1.18.1"},
            "max_workers": 4,
            "omp_num_threads": 1,
            "openblas_num_threads": 1,
            "version": "3.12.10",
        },
        "offline_replay_python": {
            "executable": "/usr/bin/python3 -B -W error::ResourceWarning",
            "stdlib_only": True,
            "third_party_dependencies": [],
            "version": "3.9.6",
        },
        "exact_offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_x20.py verify --bundle-dir .",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_x20.py tamper-test --bundle-dir . --tmp-dir /tmp/x20_tamper_replay",
            "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only",
        ],
        "fixed_random_seeds": {
            "seed_root": xc.SEED_ROOT,
            "g3_random_streams_m": xc.G3_RANDOM_STREAMS_M,
            "p0_bisection_rounds_per_iter": xc.P0_BISECTION_ROUNDS,
            "p0_bisection_confirm_rounds": xc.P0_CONFIRM_ROUNDS,
            "p1_calibration_n_rounds": xc.P1_N_ROUNDS,
            "p2_paired_block_bootstrap_b": xc.P2_BOOTSTRAP_B,
            "wilson_z_95": xc.WILSON_Z_95,
        },
    }

    whitelisted_readonly_metadata_rel_paths: List[str] = sorted([
        xc.E02_REL + "/results_step3.json",
        xc.E03_REL + "/primary_world_close_and_ambiguity_step3.json",
        xc.U20_REL + "/evidence/p2_u20_scores.json",
        xc.U20_REL + "/evidence/u20_baseline_anchor.json",
        xc.PKG03_REL + "/evidence/p1_calibration_ev10.json",
        xc.PKG03_REL + "/evidence/p2_ev11_scores.json",
        xc.PKG03_REL + "/evidence/ev12_knowledge.json",
        xc.PKG03_REL + "/evidence/sec10_3_decision.json",
        xc.PKG04_REL + "/evidence/p2_ev16_scores.json",
        xc.PKG05_REL + "/evidence/family_manifest.json",
        xc.PKG05_REL + "/evidence/p2_ev14_scores.json",
        xc.PKG05_REL + "/evidence/ev13_conditional_decision.json",
        xc.PKG07_REL + "/evidence/capability_matrix.json",
        xc.EV03_REL + "/evidence/FILL_BRIDGE_G0.json",
        xc.EV03_REL + "/evidence/account_ledger_sanitized.jsonl",
        xc.EV01C_REL + "/evidence/cost_envelope.json",
    ])
    whitelisted_parquet_rel_paths: List[str] = sorted([
        xc.EV03_REL + "/d_only_local/fills_diff.parquet",
        xc.U20_REL + "/d_only_local/u20_mother_pool.parquet",
        xc.U20_REL + "/d_only_local/u20_features_and_train_y.parquet",
        xc.E01_REL + "/d_only_cache/Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet",
        xc.E01_REL + "/d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet",
    ])

    blocked_inputs = [
        {
            "item_id": "OOT_2025_VAULT_2026_AND_A24",
            "status": "BLOCKED_HARD_CUTOFF_LT_1704067200_AND_NO_ZPJ_RELEASE",
            "detail": "Strictly D10 < 1704067200 Shanghai (2024-01-01 00:00:00+08:00).",
        },
        {
            "item_id": "NON_D10_T5_MT4_H20_LEGACY_CORE_V1",
            "status": "BLOCKED_D10_WHITELIST_AND_CORE_V2_ISOLATION_ONLY",
            "detail": "T5, MT4, H20, strategy-research-v2, live_monitor, quant_lib, and core_v1 tests permanently blocked.",
        },
        {
            "item_id": "TRACK_A_FORCED_G3_ON_FAILED_U_MODELS",
            "status": "BLOCKED_D1_2_SEC2_3_L133_ZERO_QUALIFIED_PURE_U_SOURCES",
            "detail": "0/6 m_U slots and 0/8 cross-route union |D| slots passed; zero forced G3 evaluation on failed U models.",
        },
        {
            "item_id": "ROUTE_D_PRODUCTION_PROMOTION_OR_LIVE_CUTOVER",
            "status": "BLOCKED_X20_READONLY_BRIDGE_ONLY_NEXT_NONE",
            "detail": "Track B is a frozen zero-param baseline substrate only; never claims Route-D production promotion.",
        },
    ]

    input_manifest = {
        "schema_version": "X20_INPUT_MANIFEST_V1",
        "protocol_id": xc.PROTOCOL_ID,
        "work_order": xc.WORK_ORDER_STR,
        "registered_at_utc": now,
        "registered_before_first_data_read": True,
        "authorized_symbols_d10": list(xc.D10_SYMBOLS),
        "d_cutoff_shanghai_exclusive": xc.D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "d_cutoff_utc_exclusive": xc.D_CUTOFF_UTC_EXCLUSIVE,
        "train_end_shanghai_exclusive": xc.P_TRAIN_END_SHANGHAI_EXCLUSIVE,
        "whitelisted_readonly_metadata_rel_paths": whitelisted_readonly_metadata_rel_paths,
        "whitelisted_parquet_rel_paths": whitelisted_parquet_rel_paths,
        "whitelisted_artifact_hashes": {
            rel: _art(rel) for rel in (whitelisted_readonly_metadata_rel_paths + whitelisted_parquet_rel_paths)
        },
        "blocked_input_domains": blocked_inputs,
        "historical_incident_footnote": {
            "incident_id": "INC-E01-S2-01",
            "symbol": "DCE.p",
            "classification": "CONTAINED_HISTORICAL_E01_SUBPROCESS_READ_ZERO_D_CONTAMINATION",
            "x20_new_post_2023_exposure": 0,
        },
        "upstream_work_order_dependencies": deps,
        "reproduction_snapshot": repro,
    }
    _wjson(SANDBOX_DIR / "INPUT_MANIFEST.json", input_manifest)
    im_sha = _sha(SANDBOX_DIR / "INPUT_MANIFEST.json")

    prot_before = capture_protected(REPO_ROOT, stage="PRE_REGISTER_BEFORE_FIRST_READ")
    _wjson(SANDBOX_DIR / "PROTECTED_BEFORE.json", prot_before)
    pb_sha = _sha(SANDBOX_DIR / "PROTECTED_BEFORE.json")

    protocol = {
        "schema_version": "X20_PROTOCOL_V1",
        "protocol_id": xc.PROTOCOL_ID,
        "work_order": xc.WORK_ORDER_STR,
        "checkpoint": "CP-4",
        "container_id": "4C",
        "card_id": "X20",
        "gate": "G3",
        "exclusive_sandbox_dir": xc.SANDBOX_REL,
        "registered_at_utc": now,
        "registered_before_first_data_read": True,
        "input_manifest_sha256": im_sha,
        "protected_before_sha256": pb_sha,
        "hypothesis": (
            "Cross-route discovery union |D| Holm step-down (FWER <= 0.05) enforces Track A "
            "PURE_U_DISCOVERY_TO_X20 = NONE_QUALIFIED_KNOWLEDGE_ONLY with zero forced G3 evaluation on failed U models; "
            "independently, Track B verifies whether the frozen zero-parameter A2_SB1_MainTF 60m EV03-anchored stream "
            "clears G3 (delta = +0.05 ATR60 / event, next legal open, 2t round-trip cost, H32) after P0/P1 Control-N3_v3 "
            "calibration, and seals a read-only episode handoff manifest for Container 4D (EV21) with explicit "
            "promotion_eligibility lock (QUALIFIED_FROZEN_BASELINE_SUBSTRATE vs DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION)."
        ),
        "failure_criteria": {
            "p0_budget_or_capacity_fail": "Outer years < 30 episodes/year or < 200 total (G4) / < 100/year (G3), or 1% * 1.25 exceeds local budget cap -> BLIND_STOP / HOLD.",
            "p1_calibration_fail": "Any binding null or P2_neg environment FP > 126 / 2,000, OR any binding positive environment P1(delta=+0.05) or P1(2delta=+0.10) power < 1,636 / 2,000 -> CALIBRATION_FAIL, p2_unblinding_authorized = False, ZERO outer 2020..2023 G3 unblinding, Track B locked to DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION.",
            "p2_g3_fail_if_unblinded": "Delta r_H < +0.05 ATR60, conservative paired block bootstrap LB <= 0, < 3/4 outer years positive, or LOSO retention < 60% -> G3_FAIL, Track B locked to DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION.",
            "isolation_or_ledger_breach": "Any locked_domain_open_count > 0, repo_other_allowed > 0, network_allowed_count > 0, or pre-4C ledger prefix mutation -> INVALID.",
        },
        "explicit_free_parameter_accounting": {
            "track_a_pure_u_tuned_params": 0,
            "track_b_a2_sb1_maintf_tuned_params": 0,
            "track_b_fixed_protocol_constants": {
                "horizon_bars_H": xc.G3_HORIZON_BARS,
                "cooldown_bars": xc.G3_HORIZON_BARS,
                "purge_buffer_bars": xc.G3_PURGE_BUFFER_BARS,
                "delta_atr60": xc.G3_DELTA_ATR60,
                "two_delta_atr60": xc.G3_2DELTA_ATR60,
                "cost_model": "EV03_CERTIFIED_2T_ROUNDTRIP_1P2X_BUFFER",
                "stop_dist_formula": "quantize(1.5 * ATR14(t0), tick, min_ticks=2)",
                "e1_exit_contract": "EV03_E1_TP2R_BE1R_NEXTBAR_TIME48_ROLLOVER",
            },
            "within_max_5_free_params": True,
        },
        "dual_track_x20_contract": {
            "cross_route_union_D": {
                "voting_sources": ["E02", "E03", "EV10", "EV11", "EV16", "SEC10_3", "EV14", "EV13"],
                "non_voting_sources": ["U20", "EV12"],
                "m_D_voting": 8,
                "fwer_alpha": xc.ALPHA_FAMILY,
                "expected_rejected_count": 0,
            },
            "track_a_pure_u_discovery": {
                "rule": "D1.2 §2.3 L133",
                "disposition": "NONE_QUALIFIED_KNOWLEDGE_ONLY",
                "forced_g3_on_failed_u_models": False,
            },
            "track_b_frozen_baseline_control": {
                "source_strategy": "A2_SB1_MainTF",
                "timeframe": "60m",
                "anchor_files": [
                    xc.EV03_REL + "/d_only_local/fills_diff.parquet",
                    xc.EV03_REL + "/evidence/account_ledger_sanitized.jsonl",
                    xc.U20_REL + "/d_only_local/u20_mother_pool.parquet",
                ],
                "episode_retention_rule": "MUST retain ALL 32-bar-cooled filled episodes including immediate-stop T09, no-shrink, zero-alarm, long-hold, and losing trades",
                "local_handoff_parquet_rel": xc.SANDBOX_REL + "/d_only_local/x20_frozen_episodes.parquet",
                "handoff_parquet_gitignored": True,
                "handoff_parquet_in_zip": False,
                "possible_promotion_eligibility_values": [
                    "QUALIFIED_FROZEN_BASELINE_SUBSTRATE",
                    "DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION",
                ],
                "diagnostic_control_4d_ceiling": "DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN",
            },
        },
        "g3_calibration_contract": {
            "p0_domain": "train <= 2019 (< 1577836800) ONLY; strictly blind to 2020..2023 outcomes",
            "p0_bisection_rounds_per_iter": xc.P0_BISECTION_ROUNDS,
            "p0_confirm_rounds": xc.P0_CONFIRM_ROUNDS,
            "p0_budget_safety_mult": 1.25,
            "p1_n_rounds": xc.P1_N_ROUNDS,
            "p1_wilson_z_95": xc.WILSON_Z_95,
            "p1_fp_pass_max": 126,
            "p1_fp_hold_range": [127, 173],
            "p1_fp_fail_min": 174,
            "p1_power_pass_min": 1636,
            "p1_power_hold_range": [1565, 1635],
            "p1_power_fail_max": 1564,
            "p1_binding_environments": [
                "X20_G3_N0",
                "X20_G3_N1",
                "X20_G3_N2",
                "X20_G3_N2_step",
                "X20_G3_N3_v3A",
                "X20_G3_N3_v3B",
                "X20_G3_N4_drift",
                "X20_G3_P1_delta",
                "X20_G3_P1_2delta",
                "X20_G3_P2_neg",
            ],
            "p1_informational_sanity_environments": [
                "X20_G3_P1_mde_sanity",
            ],
            "p2_unblinding_rule": "P2 outer 2020..2023 G3 evaluation executes ONLY IF P1 verdict == CALIBRATION_PASS; otherwise strictly locked with 0 outer G3 unblinding.",
        },
        "clock_cutoff_contract": {
            "d_cutoff_shanghai_exclusive": xc.D_CUTOFF_SHANGHAI_EXCLUSIVE,
            "d_cutoff_utc_exclusive": xc.D_CUTOFF_UTC_EXCLUSIVE,
            "train_end_shanghai_exclusive": xc.P_TRAIN_END_SHANGHAI_EXCLUSIVE,
            "outer_val_years": list(xc.OUTER_VAL_YEARS),
            "train_years": list(xc.TRAIN_YEARS),
        },
        "budget_contract": {
            "tier": "M",
            "container_total_wall_min_cap": 240.0,
            "container_total_core_h_cap": 16.0,
            "local_total_wall_min_cap": 180.0,
            "local_total_core_h_cap": 12.0,
            "builder_target_wall_min_cap": 120.0,
            "builder_target_core_h_cap": 8.0,
            "cloud_gemini_reserve_wall_min": 60.0,
            "cloud_gemini_reserve_core_h": 4.0,
            "max_worker_processes": 4,
            "omp_num_threads": 1,
            "peak_ram_gb_cap": 4.0,
        },
        "ledger_contract": {
            "path": "runs/evolution_ledger.jsonl",
            "mode": "STRICT_APPEND_ONLY",
            "pre_4c_lines": xc.LEDGER_PRE_4C_LINES,
            "pre_4c_bytes": xc.LEDGER_PRE_4C_BYTES,
            "pre_4c_sha256": xc.LEDGER_PRE_4C_SHA256,
            "expected_appends": [
                {"trial_id": 427, "kind": "X20_PRE_REGISTERED"},
                {"trial_id": 428, "kind": "X20_FINAL_RESULT"},
            ],
        },
        "blocked_out_of_scope_and_locked_domains": blocked_inputs,
        "historical_incident_footnote": {
            "incident_id": "INC-E01-S2-01",
            "symbol": "DCE.p",
            "classification": "CONTAINED_HISTORICAL_E01_SUBPROCESS_READ_ZERO_D_CONTAMINATION",
            "x20_new_post_2023_exposure": 0,
        },
        "upfront_hardening_advisories_applied": [
            "ADV-CP2-GEM-01: fail-closed REPO_ROOT fixed-depth verification",
            "ADV-CP2-GEM-02: every item in every blocked_* list uses BLOCKED_ prefix",
            "ADV-RT-U20-02/03: destructive/symlink audit & case-insensitive left-boundary forbidden token matcher",
            "ADV-RT-PKG03-02: exact trace_total_events == len(file_access_trace.jsonl) & max_close_ts < 1704067200",
            "ADV-RT-PKG03-03: P0 bisection >= 64 rounds/iter + 128-round confirm",
            "ADV-RT-EV16-01: audit_summary captured BEFORE dump_trace_jsonl; stage_sum == trace_total_events",
            "ADV-RT-EV16-02: superseded partial snapshots segregated under historical_partial_snapshots",
            "ADV-RT-EV16-03: REPORT.md explicitly distinguishes Bootstrap SE vs analytic cluster SE",
            "ADV-RT-PKG05-01: generic /a24/, a24_, /t5/, t5_ tokens in core_v2.guards",
            "ADV-RT-EV30-01: zero unformatted literal %s in REPORT.md / X20_SUMMARY.md",
            "ADV-RT-EV30-02: per-item inner gate assertions across all union sources, P1 environments, and candidate checks",
        ],
        "ceiling_self_report": {
            "track_a_ceiling": "PURE_U_DISCOVERY_TO_X20 = NONE_QUALIFIED_KNOWLEDGE_ONLY",
            "track_b_ceiling": "QUALIFIED_FROZEN_BASELINE_SUBSTRATE_OR_DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION",
            "route_d_production_promotion": "BLOCKED_NEVER_CLAIMED_BY_X20",
            "next_authority": "NEXT_NONE (pending local RedTeam & Cloud Gemini CP-4 review)",
        },
        "upstream_work_order_dependencies": deps,
        "reproduction_snapshot": repro,
    }
    _wjson(SANDBOX_DIR / "PROTOCOL.json", protocol)

    (SANDBOX_DIR / "AUTHORIZATION.md").write_text(
        "# Authorization Record — `LC5-EVO-D1.2 / D-88 CP-4 / Container 4C (X20)`\n\n"
        "- **Work Order:** `%s`\n"
        "- **Protocol ID:** `%s`\n"
        "- **Exclusive Write Directory:** `%s/`\n"
        "- **Pre-Registered At (UTC):** `%s`\n"
        "- **Assignment Started At (UTC):** `%s`\n"
        "- **Baseline Contract Anchor:** `%s` | **CP-3 Sealed Head:** `%s`\n"
        "- **Budget Cap (`M` Tier):** Container `240.00 min / 16.0000 core-h` | Local `180.00 min / 12.0000 core-h` | "
        "Builder Target `<= 120.00 min / 8.0000 core-h` (`<= 4` workers, `OMP_NUM_THREADS=1`, RAM `< 4 GB`) | Cloud Gemini Reserve `>= 60.00 min / 4.0000 core-h`\n"
        "- **Data Lock:** Strictly `D10` (`< 1704067200` Shanghai, `2016..2019` train / `2020..2023` outer). Zero `OOT_2025`, `Vault_2026`, `A24`, `T5`, `MT4`, `H20`, `core_v1` test execution, or network.\n"
        "- **Historical Footnote:** `DCE.p` retains `INC-E01-S2-01` (`x20_new_post_2023_exposure = 0`).\n"
        "- **Read-Only Protected Scope:** `e08_backtest/core_v1/**` (`11/11 FROZEN.sha256`), `knowledge/**`, `handoff/**`, `AGENTS.md`, `quant_lib/**`, `live_monitor/**`, all sealed historical sandboxes (`work/e01..03*`, `work/evo_ev00..03*`, `work/evo_u20_*`, `work/evo_pkg03_*`, `work/evo_pkg04_*`, `work/evo_pkg05_*`, `work/evo_pkg07_*`).\n"
        "- **Global Ledger (`runs/evolution_ledger.jsonl`):** Strictly append-only (`trial_id = 427` `X20_PRE_REGISTERED`, `trial_id = 428` `X20_FINAL_RESULT`); pre-4C `335` lines / `232,902` B / SHA-256 `%s` 100%% byte-identical.\n"
        "- **Next Authority:** `NEXT_NONE` (no `git commit`, no `git push`, no automatic unlock of `4D / EV21` until RedTeam & coordinator handoff).\n"
        % (
            xc.WORK_ORDER_STR,
            xc.PROTOCOL_ID,
            xc.SANDBOX_REL,
            now,
            xc.ASSIGNMENT_STARTED_AT_UTC,
            xc.BASELINE_CONTRACT_ANCHOR_HEAD,
            xc.GIT_HEAD_CP3,
            xc.LEDGER_PRE_4C_SHA256,
        ),
        encoding="utf-8",
    )

    (SANDBOX_DIR / "CHANGELOG.md").write_text(
        "# Changelog — `work/evo_x20_handoff_bridge_v1/`\n\n"
        "## v1.0.0 (%s) — Upfront Pre-Registration & Hardening\n"
        "- Copied hardened `src/core_v2/` from `work/evo_pkg07_ev30_capabilities_v1/src/core_v2/` and added `work/evo_pkg07_` to `SEALED_SANDBOX_PREFIXES`.\n"
        "- Absorbed all CP-2 / CP-3 / 4A / 4B advisories upfront (`ADV-CP2-GEM-01/02`, `ADV-RT-U20-02/03`, `ADV-RT-PKG03-02/03`, `ADV-RT-EV16-01..03`, `ADV-RT-PKG05-01`, `ADV-RT-EV30-01/02`).\n"
        "- Locked Dual-Track X20 separation: Track A (`PURE_U_DISCOVERY_TO_X20 = NONE_QUALIFIED_KNOWLEDGE_ONLY`, `0` forced G3 on failed U models) vs Track B (frozen zero-param `A2_SB1_MainTF` 60m `EV03` baseline control substrate).\n"
        % now,
        encoding="utf-8",
    )

    (SANDBOX_DIR / "NOT_APPLICABLE.md").write_text(
        "# Not Applicable / Explicitly Blocked Scope — `X20`\n\n"
        "- **Track A Pure `U` Forced `G3` Evaluation:** `NOT_APPLICABLE` (`BLOCKED_D1_2_SEC2_3_L133_ZERO_QUALIFIED_PURE_U_SOURCES`). Zero `m_U = 6` slots and zero cross-route union `|D| = 8` slots cleared Holm FWER <= 0.05.\n"
        "- **Route-D Production Promotion / Live Cutover / `V41..P55`:** `NOT_APPLICABLE` (`BLOCKED_X20_READONLY_BRIDGE_ONLY_NEXT_NONE`).\n"
        "- **Legacy `e08_backtest/core_v1/tests/test_core_v1.py`:** `NOT_APPLICABLE` (`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`; never executed).\n"
        "- **Out-of-Domain Data (`OOT_2025`, `Vault_2026`, `A24`, `T5`, `MT4`, `H20`):** `NOT_APPLICABLE` (`BLOCKED_HARD_CUTOFF_LT_1704067200_AND_NO_ZPJ_RELEASE`).\n"
        "- **Outer `2020..2023` `G3` Unblinding When `P1 != CALIBRATION_PASS`:** `NOT_APPLICABLE` (`BLOCKED_P1_CALIBRATION_FAIL_NO_UNBLIND`).\n",
        encoding="utf-8",
    )

    (SANDBOX_DIR / "INCIDENT.md").write_text(
        "# Incident & Historical Footnote Register — `X20`\n\n"
        "- **New Security / Isolation / Cutoff Incidents in `X20`:** `0` (`locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`).\n"
        "- **Retained Historical Footnote (`INC-E01-S2-01`):** `DCE.p` historical contained subprocess read in `E01` (zero `D` contamination, `x20_new_post_2023_exposure = 0`).\n"
        "- **Legacy `core_v1` Suite Status:** `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` (`test_core_v1.py` never executed; `FROZEN.sha256` `11/11` verified read-only).\n",
        encoding="utf-8",
    )

    print(json.dumps({
        "status": "PREREGISTERED_OK",
        "protocol_sha256": _sha(SANDBOX_DIR / "PROTOCOL.json"),
        "input_manifest_sha256": im_sha,
        "protected_before_sha256": pb_sha,
        "protected_file_count": prot_before["protected_file_count"],
        "core_v1_frozen_verified": "%d/%d" % (
            prot_before["core_v1_frozen_sha256_verified_count"],
            prot_before["core_v1_frozen_sha256_total_count"],
        ),
    }, indent=2))


if __name__ == "__main__":
    main()
