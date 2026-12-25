"""Build Container 5B (`V40-V43` Zero-Winner Gate Audit + `S`-Domain `WRC/SPA` + `P55` Early Closure).

Pure Python 3.9.6 standard library ONLY, strict serial single-process execution.
Installs `core_v2.guards.RuntimeAuditController` with:
  - `allowed_parquet_rels = ()` (0 real market parquet opens)
  - `allowed_metadata_rels = INPUT_MANIFEST.whitelisted_readonly_metadata_rel_paths`
  - `allow_subprocess_spawn = False`
  - Exact `ADV-RT-EV16-01` trace accounting (`sum(stage_audit.values()) == len(file_access_trace.jsonl)`).
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import install_runtime_audit_hook  # noqa: E402
import p55_core as pc  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402
from v43_spa_adapter import DEFAULT_MEAN_BLOCK_LEN, DEFAULT_N_BOOT, DEFAULT_SEED, run_synthetic_s_domain_suite  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)


def _wjson(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _peak_rss_mib() -> float:
    raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    # macOS ru_maxrss is in bytes; Linux is KiB
    if sys.platform == "darwin":
        return raw / (1024.0 * 1024.0)
    return raw / 1024.0


def main() -> None:
    t0 = time.monotonic()
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    proto = json.loads((SANDBOX_DIR / "PROTOCOL.json").read_text(encoding="utf-8"))
    wl_ro = tuple(im["whitelisted_readonly_metadata_rel_paths"])

    ctrl = install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel=pc.SANDBOX_REL,
        proc_tag="build_p55_closure",
        is_subprocess=False,
        allowed_parquet_rels=(),
        allowed_metadata_rels=wl_ro,
        allow_subprocess_spawn=False,
        mode="production",
    )

    ev_dir = SANDBOX_DIR / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    tp_dir = ev_dir / "trace_parts"
    tp_dir.mkdir(parents=True, exist_ok=True)

    # 1. Read & verify 5A EV37 sealed artifacts (strict read-only)
    ev37_base = REPO_ROOT / "work/evo_pkg13_ev37_master_archive_v1"
    ml_path = ev37_base / "evidence/full_trial_master_ledger.json"
    eh_path = ev37_base / "evidence/exclusion_and_negative_heritage.json"
    dag_path = ev37_base / "evidence/dependency_dag.json"
    sr_path = ev37_base / "evidence/snapshot_registry.json"
    am_5a_path = ev37_base / "ARTIFACT_MANIFEST.json"
    zip_5a_path = ev37_base / "EV37_REVIEW.zip"

    ml = json.loads(ml_path.read_text(encoding="utf-8"))
    eh = json.loads(eh_path.read_text(encoding="utf-8"))
    dag = json.loads(dag_path.read_text(encoding="utf-8"))
    sr = json.loads(sr_path.read_text(encoding="utf-8"))

    ml_d = pc.verified_file_digest(ml_path)
    eh_d = pc.verified_file_digest(eh_path)
    dag_d = pc.verified_file_digest(dag_path)
    sr_d = pc.verified_file_digest(sr_path)
    am_5a_d = pc.verified_file_digest(am_5a_path)
    zip_5a_d = pc.verified_file_digest(zip_5a_path)

    # Programmatic assertion: promoted_winner_count == 0 in 5A full_trial_master_ledger.json
    promoted_cnt = int(ml["promoted_winner_count"])
    assert promoted_cnt == 0, "Expected promoted_winner_count == 0, got %d" % promoted_cnt
    assert ml["all_cards_promoted_false"] is True
    assert all(c["promoted_for_v40_p50"] is False for c in ml["cards"])
    assert int(ml["reconciled_holm_families"]["pure_u_m6"]["n_rejected"]) == 0
    assert int(ml["reconciled_holm_families"]["discovery_union_D_m8"]["n_rejected"]) == 0
    assert int(ml["reconciled_holm_families"]["action_family_m12"]["n_rejected"]) == 0
    assert dag["kahn_verification"]["is_acyclic"] is True

    # Verify global ledger quad prefixes BEFORE appending 435, 436
    ledger_raw = (REPO_ROOT / "runs/evolution_ledger.jsonl").read_bytes()
    qcheck_pre = pc.verify_ledger_quad_prefixes(ledger_raw)
    assert qcheck_pre["all_four_prefixes_verified"] is True
    assert qcheck_pre["current_total_lines"] == pc.LEDGER_POST_5A_LINES

    # 2. Run & certify S-domain pure-stdlib WRC + Hansen (2005) SPA synthetic suite (S1..S4)
    v43_audit = run_synthetic_s_domain_suite(
        n_boot=DEFAULT_N_BOOT,
        mean_block_len=DEFAULT_MEAN_BLOCK_LEN,
        seed=DEFAULT_SEED,
    )
    assert v43_audit["all_four_benchmarks_passed"] is True, "V43 S1..S4 synthetic suite failed!"
    v43_audit["protocol_id"] = pc.PROTOCOL_ID
    v43_audit["generated_at_utc"] = now
    _wjson(ev_dir / "v43_synthetic_audit.json", v43_audit)
    v43_d = pc.verified_file_digest(ev_dir / "v43_synthetic_audit.json")

    # 3. Build evidence/validation_gate_disposition.json (D1.2 §8.4 V40-V43 & RC2.1 §08-§09)
    gate_disp = {
        "schema_version": "P55_VALIDATION_GATE_DISPOSITION_V1",
        "protocol_id": pc.PROTOCOL_ID,
        "generated_at_utc": now,
        "source_ev37_master_ledger": {
            "path": "work/evo_pkg13_ev37_master_archive_v1/evidence/full_trial_master_ledger.json",
            "sha256": ml_d["sha256"],
            "size_bytes": ml_d["size_bytes"],
            "master_card_registry_count": int(ml["master_card_registry_count"]),
            "promoted_winner_count": promoted_cnt,
            "all_cards_promoted_false": True,
            "pure_u_m6_rejected": 0,
            "discovery_union_D_m8_rejected": 0,
            "action_family_m12_rejected": 0,
        },
        "statutory_gate_dispositions": {
            "V40": {
                "gate_name": "V40 (A24_2024_Anchor)",
                "disposition": pc.STATUTORY_GATE_DISPOSITIONS["V40"],
                "executed_on_real_market": False,
                "a24_2024_opens": 0,
                "basis": "D1.2 §8.4 & RC2.1 §08: promoted_winner_count == 0 in EV37; A24 (2024) remains 100% locked untouched.",
            },
            "V41": {
                "gate_name": "V41 (Friction_Degradation)",
                "disposition": pc.STATUTORY_GATE_DISPOSITIONS["V41"],
                "executed_on_real_market": False,
                "basis": "EV03 FILL_BRIDGE_G0 (6,425 fills conserved) and EV30 (6/6 capabilities) are G0-ready, but 0 promoted candidates exist.",
            },
            "V42": {
                "gate_name": "V42 (Slippage_Stress)",
                "disposition": pc.STATUTORY_GATE_DISPOSITIONS["V42"],
                "executed_on_real_market": False,
                "basis": "EV03 FILL_BRIDGE_G0 and EV30 G0 bridges are ready, but 0 promoted candidates exist for slippage stress evaluation.",
            },
            "V43": {
                "gate_name": "V43 (Full_Trial_WRC_SPA)",
                "disposition": pc.STATUTORY_GATE_DISPOSITIONS["V43"],
                "executed_on_real_market": False,
                "s_domain_adapter_certified": True,
                "s_domain_audit_path": "evidence/v43_synthetic_audit.json",
                "s_domain_audit_sha256": v43_d["sha256"],
                "s_domain_benchmarks_passed": "4/4 (S1..S4)",
                "basis": "Zero promoted D-domain trade equity stream (no fake-zero filling per EV37); pure-stdlib WRC + Hansen (2005) SPA adapter certified in S-domain.",
            },
            "V44": {
                "gate_name": "V44 (Falsification_Summary)",
                "disposition": pc.STATUTORY_GATE_DISPOSITIONS["V44"],
                "executed_on_real_market": False,
                "basis": "Quantitative negative heritage and 6-category statutory exclusion ledger sealed in EV37 and synthesized into P55.",
            },
            "P50_P54": {
                "gate_name": "P50..P54 (Paper_Risk_Contract / OOT_2025 / Shadow / Vault_2026)",
                "disposition": pc.STATUTORY_GATE_DISPOSITIONS["P50_P54"],
                "executed_on_real_market": False,
                "sub_gates": {
                    "P50_Paper_Risk_Contract": pc.STATUTORY_GATE_DISPOSITIONS["P50_P54"],
                    "P51_OOT_2025_Validation": pc.STATUTORY_GATE_DISPOSITIONS["P50_P54"],
                    "P52_Shadow_Deployment": pc.STATUTORY_GATE_DISPOSITIONS["P50_P54"],
                    "P53_Live_Readiness_Gate": pc.STATUTORY_GATE_DISPOSITIONS["P50_P54"],
                    "P54_Vault_2026_Audit": pc.STATUTORY_GATE_DISPOSITIONS["P50_P54"],
                },
                "oot_2025_opens": 0,
                "vault_2026_opens": 0,
                "basis": "RC2.1 §09 P55 Early Research Closure seals all post-D validation, OOT_2025, shadow, and Vault_2026 stages untouched.",
            },
        },
        "blocked_downstream_gates": [
            {
                "gate_id": "V40_A24_2024_ANCHOR",
                "status": "BLOCKED_ZERO_QUALIFIED_CANDIDATES_A24_LOCKED",
            },
            {
                "gate_id": "V41_V42_FRICTION_AND_SLIPPAGE",
                "status": "BLOCKED_ZERO_PROMOTED_CANDIDATES_BRIDGE_G0_READY",
            },
            {
                "gate_id": "P50_P54_PAPER_OOT2025_SHADOW_VAULT2026",
                "status": "BLOCKED_SEALED_BY_P55_EARLY_CLOSURE",
            },
        ],
    }
    _wjson(ev_dir / "validation_gate_disposition.json", gate_disp)
    gd_d = pc.verified_file_digest(ev_dir / "validation_gate_disposition.json")

    # 4. Build evidence/p55_closure_certificate.json (RC2.1 §09 P55)
    qh = eh["quantitative_negative_heritage"]
    cert = {
        "schema_version": "P55_EARLY_CLOSURE_CERTIFICATE_V1",
        "protocol_id": pc.PROTOCOL_ID,
        "work_order_id": pc.WORK_ORDER_ID,
        "generated_at_utc": now,
        "final_closure_verdict": pc.FINAL_CLOSURE_VERDICT,
        "promoted_winner_count": 0,
        "auto_unblind_2025_permitted": False,
        "shadow_deployment_permitted": False,
        "production_config_change_permitted": False,
        "real_market_parquet_opens": 0,
        "outer_2020_2023_unblinded_in_5b": False,
        "a24_2024_opens": 0,
        "t5_opens": 0,
        "oot_2025_opens": 0,
        "vault_2026_opens": 0,
        "verified_scientific_negative_results_and_power_bounds": {
            "family_summary": {
                "pure_u_m6": {"m": 6, "n_rejected": 0, "verdict": "0/6_NO_PROMOTED_WINNER"},
                "discovery_union_D_m8": {"m": 8, "n_rejected": 0, "verdict": "0/8_NO_PROMOTED_WINNER"},
                "action_family_m12": {"m": 12, "n_rejected": 0, "verdict": "0/12_NO_PROMOTED_WINNER"},
            },
            "sample_power_bounds": {
                "X20_G3_mde_80pct_sync30d_atr60": float(qh["X20"]["g3_mde_80pct_sync30d_atr60"]),
                "X20_G3_delta_target_atr60": float(qh["X20"]["g3_delta_target_atr60"]),
                "X20_outer_purged_episodes_2020_2023": int(qh["X20"]["outer_purged_episodes_2020_2023"]),
                "EV21_G4_mde_80pct_m12_sync30d_r_ref": float(qh["EV21"]["g4_mde_80pct_m12_sync30d_r_ref"]),
                "EV21_G4_mde_80pct_single_sync30d_r_ref": float(qh["EV21"]["g4_mde_80pct_single_sync30d_r_ref"]),
                "EV21_m_action": int(qh["EV21"]["m_action"]),
            },
            "card_level_quantitative_findings": {
                "U20": {
                    "delta_auc_U1_vs_V1": qh["U20"]["delta_auc_U1_vs_V1"],
                    "brier_skill_U1_vs_V1": qh["U20"]["brier_skill_U1_vs_V1"],
                    "lesson": qh["U20"]["lesson"],
                },
                "EV10": {
                    "p1_verdict": qh["EV10"]["p1_verdict"],
                    "p1_delta_full_promotion_of_2000": qh["EV10"]["p1_delta_full_promotion_of_2000"],
                    "p2_unblinding_authorized": False,
                    "lesson": qh["EV10"]["lesson"],
                },
                "EV11": {
                    "slot_p_value": qh["EV11"]["slot_p_value"],
                    "outer_scorable_endpoints": qh["EV11"]["outer_scorable_endpoints"],
                    "lesson": qh["EV11"]["lesson"],
                },
                "EV12": {
                    "no_stable_family_fallback_folds": qh["EV12"]["no_stable_family_fallback_folds"],
                    "total_folds_audited": qh["EV12"]["total_folds_audited"],
                    "lesson": qh["EV12"]["lesson"],
                },
                "EV16": {
                    "outer_big_bars_scorable": qh["EV16"]["outer_big_bars_scorable"],
                    "outer_d8_entry_ge_1p5_count": qh["EV16"]["outer_d8_entry_ge_1p5_count"],
                    "outer_d8_entry_ge_1p5_sweep_rate": qh["EV16"]["outer_d8_entry_ge_1p5_sweep_rate"],
                    "slot_p_value": qh["EV16"]["slot_p_value"],
                    "d8_diag_mean_4yr_ap_over_pi": qh["EV16"]["d8_diag_mean_4yr_ap_over_pi"],
                    "lesson": qh["EV16"]["lesson"],
                },
                "EV14": {
                    "slot_p_value": qh["EV14"]["slot_p_value"],
                    "outer_h8_scorable_endpoints": qh["EV14"]["outer_h8_scorable_endpoints"],
                    "lesson": qh["EV14"]["lesson"],
                },
                "X20": {
                    "g3_mde_80pct_sync30d_atr60": qh["X20"]["g3_mde_80pct_sync30d_atr60"],
                    "outer_2020_2023_unblinded": False,
                    "lesson": qh["X20"]["lesson"],
                },
                "EV21": {
                    "g4_mde_80pct_m12_sync30d_r_ref": qh["EV21"]["g4_mde_80pct_m12_sync30d_r_ref"],
                    "outer_2020_2023_unblinded": False,
                    "lesson": qh["EV21"]["lesson"],
                },
            },
            "design_constraints_for_future_routes": eh["future_w_r_route_design_constraints"],
        },
        "certified_reusable_engineering_assets": [
            {
                "asset_id": "EV00_01A_REV2",
                "checkpoint": "CP-1",
                "sandbox_dir": "work/evo_ev00_sandbox_v2",
                "capability": "Pure-stdlib synthetic contract & interface testbed",
            },
            {
                "asset_id": "EV01_01B_AND_01C",
                "checkpoint": "CP-1",
                "sandbox_dir": "work/evo_ev01_01c_d10_v1",
                "capability": "D10 blind capacity/MDE audit & pre-2024 clock-edge manifest",
            },
            {
                "asset_id": "EV02_CORE_V2",
                "checkpoint": "CP-2",
                "sandbox_dir": "work/evo_ev02_core_v2_isolation_v1",
                "capability": "Hardened core_v2 17/17 runtime + AST isolation guards (Four Hard Locks)",
            },
            {
                "asset_id": "EV03_FILL_BRIDGE_G0",
                "checkpoint": "CP-2",
                "sandbox_dir": "work/evo_ev03_fill_bridge_v1",
                "capability": "Executable fill bridge conserving 6,425 fills to 0 residual",
            },
            {
                "asset_id": "EV30_CAPABILITY_MATRIX",
                "checkpoint": "CP-4",
                "sandbox_dir": "work/evo_pkg07_ev30_capabilities_v1",
                "capability": "6/6 action-layer capability stamps certified for future W/H/R action protocols",
            },
            {
                "asset_id": "EV37_MASTER_ARCHIVE_DAG_REGISTRY",
                "checkpoint": "CP-5 (5A)",
                "sandbox_dir": "work/evo_pkg13_ev37_master_archive_v1",
                "capability": "29-card full-trial master ledger, 6-category exclusion ledger, 31-node/82-edge Kahn-acyclic DAG, 15-sandbox live snapshot registry",
                "review_zip_sha256": zip_5a_d["sha256"],
                "artifact_manifest_sha256": am_5a_d["sha256"],
            },
            {
                "asset_id": "V43_WRC_HANSEN_SPA_ADAPTER",
                "checkpoint": "CP-5 (5B)",
                "sandbox_dir": pc.SANDBOX_REL,
                "capability": "Pure-stdlib Politis-Romano (1994) Stationary Block Bootstrap + WRC + Hansen (2005) SPA_l/SPA_c/SPA_u + EV37 survivor-bias lock (4/4 synthetic benchmarks S1..S4 certified)",
                "audit_json_sha256": v43_d["sha256"],
            },
        ],
        "untouched_sealed_assets_and_recommended_next_routes": {
            "cross_route_zero_contamination_verified": True,
            "untouched_sealed_domains": [
                {"domain": "A24 (2024 Holdout Domain)", "opens_in_lc5_evo": 0, "status": "SEALED_UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER"},
                {"domain": "T5 (5 Reserved Symbols)", "opens_in_lc5_evo": 0, "status": "SEALED_UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER"},
                {"domain": "OOT_2025 (2025 Out-of-Time Vault)", "opens_in_lc5_evo": 0, "status": "SEALED_UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER"},
                {"domain": "Vault_2026 (2026 Final Vault)", "opens_in_lc5_evo": 0, "status": "SEALED_UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER"},
            ],
            "recommended_next_stage_routes": [
                {
                    "route_id": "W_ROUTE",
                    "cards": "W20-W25 / D1.2 §10.4-10.5",
                    "contamination_status": "UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER",
                    "rationale": "Structural wave-landmark geometry using continuous features (DC-WR-03) and explicit >= 42% post-impulse sweep physics (DC-WR-02), pre-powered against DC-WR-01 MDE bounds.",
                },
                {
                    "route_id": "H_ROUTE",
                    "cards": "H20-H21 / EV17",
                    "contamination_status": "UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER",
                    "rationale": "Cross-market / MT4 exogenous hypothesis route reusing core_v2 isolation and V43 SPA harness under a separate written work order.",
                },
                {
                    "route_id": "R_ROUTE",
                    "cards": "R20-R22",
                    "contamination_status": "UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER",
                    "rationale": "Risk/sizing & structural stop route only after a pre-powered structural edge exists; reuses EV03/EV30 bridges directly (DC-WR-04).",
                },
            ],
        },
        "upstream_5a_anchors": {
            "full_trial_master_ledger_sha256": ml_d["sha256"],
            "exclusion_and_negative_heritage_sha256": eh_d["sha256"],
            "dependency_dag_sha256": dag_d["sha256"],
            "snapshot_registry_sha256": sr_d["sha256"],
            "validation_gate_disposition_sha256": gd_d["sha256"],
            "v43_synthetic_audit_sha256": v43_d["sha256"],
        },
        "blocked_post_closure_actions": [
            {"action": "AUTO_UNBLIND_OOT_2025", "status": "BLOCKED_BY_P55_EARLY_CLOSURE"},
            {"action": "SHADOW_DEPLOYMENT", "status": "BLOCKED_BY_P55_EARLY_CLOSURE"},
            {"action": "PRODUCTION_CONFIG_CHANGE", "status": "BLOCKED_BY_P55_EARLY_CLOSURE"},
        ],
    }
    _wjson(ev_dir / "p55_closure_certificate.json", cert)
    cert_d = pc.verified_file_digest(ev_dir / "p55_closure_certificate.json")

    # 5. Write pre-append ledger_prefix_chain.json (will be finalized with 345-line digest by append_ledger_p55.py)
    prefix_chain = {
        "schema_version": "P55_LEDGER_PREFIX_CHAIN_V1",
        "protocol_id": pc.PROTOCOL_ID,
        "generated_at_utc": now,
        "ledger_path": "runs/evolution_ledger.jsonl",
        "all_four_prefixes_verified": True,
        "prefixes": qcheck_pre["prefixes"],
        "final_345_line_ledger": {
            "status": "PENDING_APPEND_435_436",
            "expected_lines": pc.LEDGER_POST_5B_LINES,
            "total_lines": None,
            "total_bytes": None,
            "sha256": None,
        },
    }
    _wjson(ev_dir / "ledger_prefix_chain.json", prefix_chain)

    # 6. Write ledger append detail payloads for trial_id=435 & trial_id=436
    prereg_detail = {
        "card": "P55",
        "gate": "G0_CLOSURE_AND_S_DOMAIN_V43",
        "work_order_id": pc.WORK_ORDER_ID,
        "protocol_sha256": pc.verified_file_digest(SANDBOX_DIR / "PROTOCOL.json")["sha256"],
        "input_manifest_sha256": proto["input_manifest_sha256"],
        "post_5a_343_ledger_sha256": pc.LEDGER_POST_5A_SHA256,
        "real_market_parquet_opens": 0,
        "outer_2020_2023_unblinded": False,
    }
    _wjson(ev_dir / "ledger_detail_p55_prereg.json", prereg_detail)

    s1 = v43_audit["benchmarks"]["S1_DATA_SNOOPING_NULL"]["result"]
    s2 = v43_audit["benchmarks"]["S2_TRUE_DOMINANT_EDGE"]["result"]
    final_detail = {
        "card": "P55",
        "gate": "G0_CLOSURE_AND_S_DOMAIN_V43",
        "work_order_id": pc.WORK_ORDER_ID,
        "final_status": "P55_EARLY_CLOSURE_NO_CANDIDATE_PENDING_REVIEW",
        "final_closure_verdict": pc.FINAL_CLOSURE_VERDICT,
        "promoted_winner_count": 0,
        "auto_unblind_2025_permitted": False,
        "shadow_deployment_permitted": False,
        "production_config_change_permitted": False,
        "v43_s_domain_all_4_passed": True,
        "v43_s1_p_spa_c": s1["p_spa_c"],
        "v43_s2_p_spa_c": s2["p_spa_c"],
        "validation_gate_disposition_sha256": gd_d["sha256"],
        "v43_synthetic_audit_sha256": v43_d["sha256"],
        "p55_closure_certificate_sha256": cert_d["sha256"],
        "real_market_parquet_opens": 0,
        "outer_2020_2023_unblinded": False,
        "a24_2024_opens": 0,
        "t5_opens": 0,
        "oot_2025_opens": 0,
        "vault_2026_opens": 0,
        "historical_incident": "INC-E01-S2-01",
    }
    _wjson(ev_dir / "ledger_detail_p55_final.json", final_detail)

    # Disable audit hook cleanly BEFORE writing trace_parts & build_summary so stage_audit == trace_lines (0 self-open delta!)
    ctrl.enabled = False
    audit_summary = ctrl.summary()
    ctrl.dump_trace_jsonl(tp_dir / "01_build_p55.jsonl", append=False)

    wall_sec = round(time.monotonic() - t0, 4)
    rss_mib = round(_peak_rss_mib(), 2)
    build_summary = {
        "schema_version": "P55_BUILD_SUMMARY_V1",
        "protocol_id": pc.PROTOCOL_ID,
        "generated_at_utc": now,
        "wall_seconds": wall_sec,
        "peak_rss_mib": rss_mib,
        "audit_summary": audit_summary,
        "final_closure_verdict": pc.FINAL_CLOSURE_VERDICT,
        "promoted_winner_count": 0,
        "v43_s_domain_all_4_passed": True,
        "blocked_build_scopes": [
            {"scope": "REAL_MARKET_PARQUET_READ", "status": "BLOCKED_CP5_ZERO_PARQUET_POLICY"},
            {"scope": "OUTER_OR_POST_2023_UNBLIND", "status": "BLOCKED_BY_P55_EARLY_CLOSURE"},
        ],
    }
    _wjson(ev_dir / "build_summary.json", build_summary)

    print(json.dumps({
        "status": "BUILD_P55_OK",
        "wall_seconds": wall_sec,
        "peak_rss_mib": rss_mib,
        "trace_events": audit_summary["total_logged_events"],
        "v43_all_4_passed": v43_audit["all_four_benchmarks_passed"],
        "S1": {k: s1[k] for k in ("max_naive_t", "max_hac_t", "p_wrc_unstudentized", "p_wrc_studentized", "p_spa_l", "p_spa_c", "p_spa_u")},
        "S2": {k: s2[k] for k in ("best_stream_name", "max_hac_t", "p_wrc_unstudentized", "p_wrc_studentized", "p_spa_l", "p_spa_c", "p_spa_u", "n_inferior_recentered_by_spa_c")},
        "S3_caught": v43_audit["benchmarks"]["S3_SURVIVOR_BIAS_DELETION_ATTACK"]["passed"],
        "S4_passed": v43_audit["benchmarks"]["S4_ZERO_CANDIDATE_OR_DEGENERATE_GUARD"]["passed"],
    }, indent=2))


if __name__ == "__main__":
    main()
