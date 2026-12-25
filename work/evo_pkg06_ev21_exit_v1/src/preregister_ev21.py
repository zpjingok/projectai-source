"""Pre-registration (pure Python 3.9.6 stdlib) for LC5-EVO-D1.2 / D-88 CP-4 / Container 4D / Package 06 (`EV21`).

Writes, STRICTLY BEFORE any episode or market-data read:
  AUTHORIZATION.md, INPUT_MANIFEST.json, PROTOCOL.json, PROTECTED_BEFORE.json,
  CHANGELOG.md, NOT_APPLICABLE.md, INCIDENT.md, AND evidence/action_family_manifest.json (m_action = 12).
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

import ev21_core as ec  # noqa: E402
from protected_snapshot import capture_protected, locate_repo_root  # noqa: E402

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
    if (SANDBOX_DIR / "evidence" / "panel_manifest.json").exists() or (
        SANDBOX_DIR / "evidence" / "p0_blind_precheck.json"
    ).exists():
        raise SystemExit("REFUSED: EV21 execution already started; protocol is frozen.")

    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. Verify global runs/evolution_ledger.jsonl exact pre-4D state (337 lines, 236,153 B, SHA dd2d51e1...)
    ledger_bytes = (REPO_ROOT / "runs/evolution_ledger.jsonl").read_bytes()
    ledger_lines = ledger_bytes.decode("utf-8").splitlines(keepends=True)
    assert hashlib.sha256(ledger_bytes[: ec.LEDGER_PRE_CP3_BYTES]).hexdigest() == ec.LEDGER_PRE_CP3_SHA256
    assert hashlib.sha256(ledger_bytes[: ec.LEDGER_PRE_4A_BYTES]).hexdigest() == ec.LEDGER_PRE_4A_SHA256
    assert hashlib.sha256(ledger_bytes[: ec.LEDGER_PRE_4C_BYTES]).hexdigest() == ec.LEDGER_PRE_4C_SHA256
    assert len(ledger_lines) == ec.LEDGER_PRE_4D_LINES and len(ledger_bytes) == ec.LEDGER_PRE_4D_BYTES
    assert hashlib.sha256(ledger_bytes).hexdigest() == ec.LEDGER_PRE_4D_SHA256

    # 2. Verify X20 frozen episodes parquet SHA-256 & ceiling inheritance
    x20_pq_art = _art(ec.X20_FROZEN_EPISODES_REL)
    assert x20_pq_art["sha256"] == ec.X20_FROZEN_EPISODES_SHA256, "X20 frozen episodes SHA mismatch"
    x20_cand = json.loads((REPO_ROOT / ec.X20_REL / "evidence/candidate_manifest.json").read_text(encoding="utf-8"))
    assert x20_cand["track_b_frozen_baseline_control"]["promotion_eligibility"] == "DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION"
    assert x20_cand["downstream_4d_ev21_handoff_contract"]["downstream_4d_ev21_ceiling"] == ec.INHERITED_4D_CEILING

    # 3. Build complete chained upstream_work_order_dependencies (01c -> 02a/02b -> CP-3 -> 4A -> 4B -> 4C)
    x20_pr = json.loads((REPO_ROOT / ec.X20_REL / "PROTOCOL.json").read_text(encoding="utf-8"))
    deps: Dict[str, Any] = json.loads(json.dumps(x20_pr["upstream_work_order_dependencies"]))
    x20_arts = {}
    for rel in (
        "PROTOCOL.json", "INPUT_MANIFEST.json", "ARTIFACT_MANIFEST.json",
        "X20_REVIEW.zip", "X20_SUMMARY.md", "INDEPENDENT_REVIEW_LOCAL.md",
        "REDTEAM_PRIOR_SEAL.json", "evidence/candidate_manifest.json",
        "evidence/episodes_manifest.json", "evidence/p1_calibration_x20.json",
        "evidence/g3_track_b_scores.json",
    ):
        x20_arts[rel.replace("/", "__")] = _art(ec.X20_REL + "/" + rel)
    deps["4C_X20_HANDOFF_BRIDGE"] = {
        "artifacts": x20_arts,
        "x20_frozen_episodes_parquet": x20_pq_art,
        "git_base_sha": ec.GIT_HEAD_CP3,
        "ledger_trial_ids": [427, 428],
        "promotion_eligibility": "DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION",
        "downstream_4d_ev21_ceiling": ec.INHERITED_4D_CEILING,
        "status": "PASS_LOCAL_REDTEAM (ADV-RT-X20-01..05 absorbed upfront in 4D)",
    }
    deps["chain_summary"]["4C_X20_artifact_manifest_sha256"] = x20_arts["ARTIFACT_MANIFEST.json"]["sha256"]

    # 4. Pull whitelisted D10 < 1704067200 segment & contract parquets from EV03 INPUT_MANIFEST.json
    ev03_im = json.loads((REPO_ROOT / ec.EV03_REL / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    seg_331 = ev03_im["whitelisted_d10_segments_331"]
    d10_pq_set = set()
    for seg in seg_331:
        for fld in ("primary_parquet", "parquet_5m", "parquet_15m"):
            p_rel = seg.get(fld)
            if p_rel and (REPO_ROOT / p_rel).is_file():
                d10_pq_set.add(p_rel)
    whitelisted_parquet_rel_paths = sorted(
        d10_pq_set
        | {
            ec.X20_FROZEN_EPISODES_REL,
            ec.U20_REL + "/d_only_local/u20_mother_pool.parquet",
        }
    )
    whitelisted_readonly_metadata_rel_paths = sorted([
        ec.EV03_REL + "/INPUT_MANIFEST.json",
        ec.EV03_REL + "/evidence/FILL_BRIDGE_G0.json",
        ec.PKG07_REL + "/evidence/capability_matrix.json",
        ec.X20_REL + "/evidence/candidate_manifest.json",
        ec.X20_REL + "/evidence/episodes_manifest.json",
    ])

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
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev21.py verify --bundle-dir .",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev21.py tamper-test --bundle-dir . --tmp-dir /tmp/ev21_tamper_replay",
            "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only",
        ],
        "fixed_random_seeds": {
            "seed_root": ec.SEED_ROOT,
            "p0_bisection_rounds_per_iter": ec.P0_BISECTION_ROUNDS,
            "p0_bisection_confirm_rounds": ec.P0_CONFIRM_ROUNDS,
            "p1_calibration_n_rounds": ec.P1_N_ROUNDS,
            "p2_paired_block_bootstrap_b": ec.P2_BOOTSTRAP_B,
            "wilson_z_95": ec.WILSON_Z_95,
        },
    }

    blocked_inputs = [
        {
            "item_id": "OOT_2025_VAULT_2026_AND_A24",
            "status": "BLOCKED_HARD_CUTOFF_LT_1704067200_AND_NO_ZPJ_RELEASE",
            "detail": "Strictly D10 < 1704067200 Shanghai (2024-01-01 00:00:00+08:00).",
        },
        {
            "item_id": "NON_D10_T5_MT4_H20_LEGACY_CORE_V1",
            "status": "BLOCKED_D10_WHITELIST_AND_CORE_V2_ISOLATION_ONLY",
            "detail": "T5, MT4, H20, strategy-research-v2, live_monitor, quant_lib, runs/, and core_v1 tests permanently blocked.",
        },
        {
            "item_id": "ROUTE_D_PRODUCTION_PROMOTION_OR_LIVE_CUTOVER",
            "status": "BLOCKED_CEILING_DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN",
            "detail": "Inherited from X20 DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION and unsigned A32/A34 parent tickets (D1.2 §6 L368 & §8.1 L563).",
        },
        {
            "item_id": "EV20_EV32_EV22_RISK_GATED_ACTIONS",
            "status": "BLOCKED_STOPPED_BY_EV16_RISK_GATE",
            "detail": "EV16 failed G2 risk gate; EV20/EV32/EV22 stay frozen at p=1.0 inside m_action=12.",
        },
        {
            "item_id": "SEC10_6_1_TO_4_INCREMENTAL_SLOTS",
            "status": "BLOCKED_OR_DEFERRED_PREREQ_D1_2_SEC8_3_L632",
            "detail": "§10.6 ①..④ remain frozen at p=1.0 inside m_action=12 (missing W22/W23/W25/15m prereqs; §8.3 L632 priority: EV21 -> ③ -> ④).",
        },
    ]

    # 5. Pre-freeze Action Family Manifest (m_action = 12) BEFORE any data read!
    pre_p_map = {s["card"]: float(s["default_p"]) for s in ec.ACTION_FAMILY_SLOTS_SPEC}
    pre_holm = ec.holm_stepdown(pre_p_map, alpha=ec.ALPHA_FAMILY)
    action_family_pre = {
        "schema_version": "EV21_ACTION_FAMILY_MANIFEST_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "frozen_at_utc": now,
        "frozen_before_p2_unblinding": True,
        "stage": "PRE_REGISTERED_BEFORE_FIRST_READ",
        "m_action": ec.FAMILY_M_ACTION,
        "alpha_family": ec.ALPHA_FAMILY,
        "bonf_first_slot_threshold": ec.ALPHA_BONF_ACTION,
        "ceiling_lock": ec.INHERITED_4D_CEILING,
        "route_d_production_promotion_claimed": False,
        "slots": [
            {
                "slot_id": s["slot_id"],
                "card": s["card"],
                "gate": s["gate"],
                "status": s["pre_status"],
                "active_in_container_4d": s["active_in_4d"],
                "p_value": float(s["default_p"]),
                "reason": s["reason"],
            }
            for s in ec.ACTION_FAMILY_SLOTS_SPEC
        ],
        "holm_action_family": pre_holm,
        "blocked_action_slots_summary": [
            {
                "item_id": s["slot_id"],
                "card": s["card"],
                "status": "BLOCKED_" + s["pre_status"] if not s["pre_status"].startswith("BLOCKED_") else s["pre_status"],
                "reason": s["reason"],
            }
            for s in ec.ACTION_FAMILY_SLOTS_SPEC
            if not s["active_in_4d"]
        ],
        "historical_partial_snapshots": {
            "pre_registration_snapshot_utc": now,
            "pre_registration_m_action": ec.FAMILY_M_ACTION,
            "note": "ADV-RT-EV16-02: Pre-registration state segregated before any P1/P2 result.",
        },
    }
    _wjson(SANDBOX_DIR / "evidence/action_family_manifest.json", action_family_pre)
    af_sha = _sha(SANDBOX_DIR / "evidence/action_family_manifest.json")

    input_manifest = {
        "schema_version": "EV21_INPUT_MANIFEST_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "work_order": ec.WORK_ORDER_STR,
        "registered_at_utc": now,
        "registered_before_first_data_read": True,
        "authorized_symbols_d10": list(ec.D10_SYMBOLS),
        "d_cutoff_shanghai_exclusive": ec.D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "d_cutoff_utc_exclusive": ec.D_CUTOFF_UTC_EXCLUSIVE,
        "train_end_shanghai_exclusive": ec.P_TRAIN_END_SHANGHAI_EXCLUSIVE,
        "whitelisted_readonly_metadata_rel_paths": whitelisted_readonly_metadata_rel_paths,
        "whitelisted_parquet_rel_paths": whitelisted_parquet_rel_paths,
        "whitelisted_parquet_count": len(whitelisted_parquet_rel_paths),
        "whitelisted_key_artifact_hashes": {
            rel: _art(rel) for rel in (whitelisted_readonly_metadata_rel_paths + [ec.X20_FROZEN_EPISODES_REL])
        },
        "blocked_input_domains": blocked_inputs,
        "historical_incident_footnote": {
            "incident_id": "INC-E01-S2-01",
            "symbol": "DCE.p",
            "classification": "CONTAINED_HISTORICAL_E01_SUBPROCESS_READ_ZERO_D_CONTAMINATION",
            "ev21_new_post_2023_exposure": 0,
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
        "schema_version": "EV21_PROTOCOL_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "work_order": ec.WORK_ORDER_STR,
        "checkpoint": "CP-4",
        "container_id": "4D",
        "package_id": "06",
        "card_id": "EV21",
        "gate": "G4",
        "exclusive_sandbox_dir": ec.SANDBOX_REL,
        "registered_at_utc": now,
        "registered_before_first_data_read": True,
        "input_manifest_sha256": im_sha,
        "protected_before_sha256": pb_sha,
        "pre_frozen_action_family_manifest_sha256": af_sha,
        "hypothesis": (
            "On the frozen X20 Track B fixed-entry episode stream (1,088 non-overlapping H32 episodes 2016..2023, "
            "582 purged outer 2020..2023, 1.0R fixed sizing, R_ref=5,000 CNY, real FILL_BRIDGE_G0 1t primary + 2t stress), "
            "test whether causal ridge hold-value prediction Y_hold(t) = [E_E1_or_H32_end - E_next_legal_exit(t)] / R_ref "
            "with EV10 4x8 ordered path features + in-trade state and inner-OOF calibrated safety margin kappa improves "
            "full-episode net R by >= +0.02 R_ref over ALL 7 mandatory IUT comparators (m_action = 12) while retaining "
            ">= 90% inner / >= 85% outer E1 Top-5% winner net R and passing BOTH Dual P1 (N=2,000) calibration suites."
        ),
        "failure_criteria": {
            "p0_budget_or_capacity_fail": "Outer years < 30 episodes/year or < 200 total, or 1% * 1.25 exceeds local budget cap -> BLIND_STOP / HOLD.",
            "p1_dual_calibration_fail": (
                "If EITHER Suite 1 (Sequential False-Exit Gate: any null FP > 126/2,000 or exhaustion pos control < 1,636/2,000) "
                "OR Suite 2 (Full-Pipeline Control-N3_v3 G4 at delta=0.02 R_ref: any null/P2_neg FP > 126/2,000 or P1(delta)/P1(2delta) < 1,636/2,000) "
                "hits HOLD or FAIL -> HARD STOP AT P1 with 0 outer 2020..2023 unblinding; report honest MDE_sanity + train <= 2019 blind tables."
            ),
            "p2_iut_g4_fail_if_unblinded": (
                "IUT p_slot = max_j p_j > 0.05/12, conservative simultaneous 95% LB <= 0, delta_vs_E1 < 0.02 R_ref, "
                "or outer E1 Top-5% winner retention < 85% -> G4_SLOT_FAIL."
            ),
            "ceiling_inheritance_cap": (
                "Even if all gates pass, highest legal verdict is strictly capped at "
                "DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN (inherited from X20 DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION & unsigned A32/A34 parent tickets)."
            ),
        },
        "explicit_free_parameter_accounting": {
            "core_free_params_count": 2,
            "core_free_params": [
                {"name": "ridge_l2_lambda", "grid": list(ec.RIDGE_L2_GRID), "selection": "inner_oof_episode_weighted_mse"},
                {"name": "safety_margin_kappa_R_ref", "grid": list(ec.KAPPA_GRID_R_REF), "selection": "inner_oof_max_net_gain_subject_to_top5_ge_90pct_tie_larger_kappa_else_E1"},
            ],
            "fixed_protocol_constants": {
                "R_ref_cny": int(ec.R_REF_CNY),
                "episode_horizon_H": ec.EPISODE_HORIZON_H,
                "actionable_bars_range": [1, ec.MAX_ACTIONABLE_BAR],
                "delta_g4_R_ref": ec.G4_DELTA_R_REF,
                "two_delta_g4_R_ref": ec.G4_2DELTA_R_REF,
                "inner_top5_retention_min": ec.INNER_TOP5_RETENTION_MIN,
                "outer_top5_retention_min": ec.OUTER_TOP5_RETENTION_MIN,
                "a34_fixed_time_bars": ec.A34_FIXED_TIME_BARS,
                "cost_primary": "FILL_BRIDGE_G0_1T_1P2X_FEE",
                "cost_stress": "FILL_BRIDGE_G0_2T_1P2X_FEE",
            },
            "within_max_5_free_params": True,
        },
        "action_family_contract": {
            "m_action": ec.FAMILY_M_ACTION,
            "alpha_family": ec.ALPHA_FAMILY,
            "bonf_first_slot_threshold": ec.ALPHA_BONF_ACTION,
            "seven_iut_comparators": list(ec.EV21_SEVEN_COMPARATORS),
            "ceiling_lock": ec.INHERITED_4D_CEILING,
        },
        "dual_p1_calibration_contract": {
            "seed_root": ec.SEED_ROOT,
            "p0_bisection_rounds_per_iter": ec.P0_BISECTION_ROUNDS,
            "p0_confirm_rounds": ec.P0_CONFIRM_ROUNDS,
            "p1_n_rounds": ec.P1_N_ROUNDS,
            "wilson_z_95": ec.WILSON_Z_95,
            "fp_pass_max": 126,
            "fp_hold_range": [127, 173],
            "fp_fail_min": 174,
            "power_pass_min": 1636,
            "power_hold_range": [1565, 1635],
            "power_fail_max": 1564,
            "suite_1_sequential_false_exit_envs": [
                "EV21_SEQ_N0_zero_drift",
                "EV21_SEQ_N1_clustered_vol",
                "EV21_SEQ_N2_slow_start_pos",
                "EV21_SEQ_P1_exhaustion_pos",
            ],
            "suite_2_g4_control_n3_v3_binding_envs": [
                "EV21_G4_N0",
                "EV21_G4_N1",
                "EV21_G4_N2",
                "EV21_G4_N2_step",
                "EV21_G4_N3_v3A",
                "EV21_G4_N3_v3B",
                "EV21_G4_N4_drift",
                "EV21_G4_P2_neg",
                "EV21_G4_P1_delta",
                "EV21_G4_P1_2delta",
            ],
            "suite_2_informational_sanity_envs": [
                "EV21_G4_P1_mde_sanity",
            ],
            "p2_unblinding_rule": "ONLY IF BOTH Suite 1 == CALIBRATION_PASS AND Suite 2 == CALIBRATION_PASS; otherwise 0 outer 2020..2023 unblinding.",
        },
        "budget_contract": {
            "tier": "L",
            "container_total_wall_min_cap": 720.0,
            "container_total_core_h_cap": 72.0,
            "local_total_wall_min_cap": 540.0,
            "local_total_core_h_cap": 54.0,
            "builder_target_wall_min_cap": 380.0,
            "builder_target_core_h_cap": 38.0,
            "cloud_gemini_reserve_wall_min": 180.0,
            "cloud_gemini_reserve_core_h": 18.0,
            "max_worker_processes": 4,
            "omp_num_threads": 1,
            "peak_ram_gb_cap": 4.0,
        },
        "ledger_contract": {
            "path": "runs/evolution_ledger.jsonl",
            "mode": "STRICT_APPEND_ONLY",
            "pre_4d_lines": ec.LEDGER_PRE_4D_LINES,
            "pre_4d_bytes": ec.LEDGER_PRE_4D_BYTES,
            "pre_4d_sha256": ec.LEDGER_PRE_4D_SHA256,
            "expected_appends": [
                {"trial_id": 429, "kind": "EV21_PRE_REGISTERED"},
                {"trial_id": 430, "kind": "EV21_FINAL_RESULT"},
                {"trial_id": 431, "kind": "SEC10_6_3_4_DEFERRED_PRE_REGISTERED"},
                {"trial_id": 432, "kind": "SEC10_6_3_4_DEFERRED_FINAL_RESULT"},
            ],
        },
        "blocked_out_of_scope_and_locked_domains": blocked_inputs,
        "historical_incident_footnote": {
            "incident_id": "INC-E01-S2-01",
            "symbol": "DCE.p",
            "classification": "CONTAINED_HISTORICAL_E01_SUBPROCESS_READ_ZERO_D_CONTAMINATION",
            "ev21_new_post_2023_exposure": 0,
        },
        "upfront_hardening_advisories_applied": [
            "ADV-RT-X20-01: Zero literal 95%% or unformatted %s/%d/%f/%r in REPORT.md / EV21_SUMMARY.md",
            "ADV-RT-X20-02: All JSON & prose numbers computed dynamically from live metrics (zero hardcoded drift)",
            "ADV-RT-X20-03: P1 informational sanity env target_delta harmonized directly from P0 calibration",
            "ADV-RT-X20-04: Static validate_input_path() blocks runs/ and e08_backtest/ (parity with runtime hook)",
            "ADV-RT-X20-05: verify_ev21.py asserts m_action == 12 == len(slots) == holm['m']",
            "ADV-CP2-GEM-01/02 + ADV-RT-U20-02/03 + ADV-RT-PKG03-02/03 + ADV-RT-EV16-01..03 + ADV-RT-PKG05-01 + ADV-RT-EV30-01/02",
        ],
        "ceiling_self_report": {
            "highest_legal_verdict": ec.INHERITED_4D_CEILING,
            "route_d_production_promotion": "BLOCKED_NEVER_CLAIMED_BY_EV21",
            "next_authority": "NEXT_NONE (pending local RedTeam & Cloud Gemini CP-4 review)",
        },
        "upstream_work_order_dependencies": deps,
        "reproduction_snapshot": repro,
    }
    _wjson(SANDBOX_DIR / "PROTOCOL.json", protocol)

    (SANDBOX_DIR / "AUTHORIZATION.md").write_text(
        "# Authorization Record — `LC5-EVO-D1.2 / D-88 CP-4 / Container 4D / Package 06 (EV21)`\n\n"
        "- **Work Order:** `%s`\n"
        "- **Protocol ID:** `%s`\n"
        "- **Exclusive Write Directory:** `%s/`\n"
        "- **Pre-Registered At (UTC):** `%s`\n"
        "- **Assignment Started At (UTC):** `%s`\n"
        "- **Baseline Contract Anchor:** `%s` | **CP-3 Sealed Head:** `%s`\n"
        "- **Inherited Ceiling (`4C X20`):** `%s` (`route_d_production_promotion_claimed = False`)\n"
        "- **Budget Cap (`L` Tier):** Container `720.00 min / 72.0000 core-h` | Local `540.00 min / 54.0000 core-h` | "
        "Builder Target `<= 380.00 min / 38.0000 core-h` (`<= 4` workers, `OMP_NUM_THREADS=1`, RAM `< 4 GB`) | Cloud Gemini Reserve `>= 180.00 min / 18.0000 core-h`\n"
        "- **Data Lock:** Strictly `D10` (`< 1704067200` Shanghai, `2016..2019` train / `2020..2023` outer). Zero `OOT_2025`, `Vault_2026`, `A24`, `T5`, `MT4`, `H20`, `core_v1` test execution, or network.\n"
        "- **Historical Footnote:** `DCE.p` retains `INC-E01-S2-01` (`ev21_new_post_2023_exposure = 0`).\n"
        "- **Global Ledger (`runs/evolution_ledger.jsonl`):** Strictly append-only (`trial_id = 429, 430` for `EV21`, `trial_id = 431, 432` for `SEC10_6_3_4_DEFERRED`); pre-4D `337` lines / `236,153` B / SHA-256 `%s` 100%% byte-identical.\n"
        "- **Next Authority:** `NEXT_NONE` (no `git commit`, no `git push`).\n"
        % (
            ec.WORK_ORDER_STR,
            ec.PROTOCOL_ID,
            ec.SANDBOX_REL,
            now,
            ec.ASSIGNMENT_STARTED_AT_UTC,
            ec.BASELINE_CONTRACT_ANCHOR_HEAD,
            ec.GIT_HEAD_CP3,
            ec.INHERITED_4D_CEILING,
            ec.LEDGER_PRE_4D_SHA256,
        ),
        encoding="utf-8",
    )

    (SANDBOX_DIR / "CHANGELOG.md").write_text(
        "# Changelog — `work/evo_pkg06_ev21_exit_v1/`\n\n"
        "## v1.0.0 (%s) — Upfront Pre-Registration & Hardening\n"
        "- Copied hardened `src/core_v2/` from `work/evo_x20_handoff_bridge_v1/src/core_v2/`, added `work/evo_x20_` to `SEALED_SANDBOX_PREFIXES`, and applied `ADV-RT-X20-04` (`runs/` & `e08_backtest/` static lock in `validate_input_path()`).\n"
        "- Absorbed ALL `redteam-x20` & prior advisories upfront (`ADV-RT-X20-01..05`, `ADV-CP2-GEM-01/02`, `ADV-RT-PKG03-02/03`, `ADV-RT-EV16-01..03`).\n"
        "- Pre-froze `evidence/action_family_manifest.json` with `m_action = 12` and locked inherited ceiling `DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN`.\n"
        % now,
        encoding="utf-8",
    )

    (SANDBOX_DIR / "NOT_APPLICABLE.md").write_text(
        "# Not Applicable / Explicitly Blocked Scope — `EV21` (Container `4D` / Package `06`)\n\n"
        "- **Route-D Production Promotion / Live Cutover / `V41..P55`:** `NOT_APPLICABLE` (`BLOCKED_CEILING_DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN`).\n"
        "- **Risk-Gated Action Slots (`EV20`, `EV32`, `EV22`):** `NOT_APPLICABLE` (`BLOCKED_STOPPED_BY_EV16_RISK_GATE`; remain at `p = 1.0` inside `m_action = 12`).\n"
        "- **Phase-2 Action Slots (`EV31`, `EV33`, `EV35`, `EV36`):** `NOT_APPLICABLE` (`BLOCKED_RESERVED_PHASE2`; remain at `p = 1.0` inside `m_action = 12`).\n"
        "- **Incremental Action Slots (`SEC10_6_1..4`):** `NOT_APPLICABLE` (`BLOCKED_OR_DEFERRED_PREREQ_D1_2_SEC8_3_L632`; remain at `p = 1.0` inside `m_action = 12`).\n"
        "- **Legacy `e08_backtest/core_v1/tests/test_core_v1.py`:** `NOT_APPLICABLE` (`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`; never executed).\n"
        "- **Out-of-Domain Data (`OOT_2025`, `Vault_2026`, `A24`, `T5`, `MT4`, `H20`):** `NOT_APPLICABLE` (`BLOCKED_HARD_CUTOFF_LT_1704067200_AND_NO_ZPJ_RELEASE`).\n",
        encoding="utf-8",
    )

    (SANDBOX_DIR / "INCIDENT.md").write_text(
        "# Incident & Historical Footnote Register — `EV21` (Container `4D` / Package `06`)\n\n"
        "- **New Security / Isolation / Cutoff Incidents in `EV21`:** `0` (`locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`).\n"
        "- **Retained Historical Footnote (`INC-E01-S2-01`):** `DCE.p` historical contained subprocess read in `E01` (zero `D` contamination, `ev21_new_post_2023_exposure = 0`).\n"
        "- **Legacy `core_v1` Suite Status:** `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` (`test_core_v1.py` never executed; `FROZEN.sha256` `11/11` verified read-only).\n",
        encoding="utf-8",
    )

    print(json.dumps({
        "status": "PREREGISTERED_OK",
        "protocol_sha256": _sha(SANDBOX_DIR / "PROTOCOL.json"),
        "input_manifest_sha256": im_sha,
        "action_family_manifest_sha256": af_sha,
        "protected_before_sha256": pb_sha,
        "protected_file_count": prot_before["protected_file_count"],
        "whitelisted_parquet_count": len(whitelisted_parquet_rel_paths),
        "core_v1_frozen_verified": "%d/%d" % (
            prot_before["core_v1_frozen_sha256_verified_count"],
            prot_before["core_v1_frozen_sha256_total_count"],
        ),
    }, indent=2))


if __name__ == "__main__":
    main()
