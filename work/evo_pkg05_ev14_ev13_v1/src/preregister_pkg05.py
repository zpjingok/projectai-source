"""Pre-registration (pure Python 3.9.6 stdlib) for LC5-EVO-D1.2 / D-88 CP-4 / Container 4A / Package 05.

Writes, STRICTLY BEFORE any market-data read:
  AUTHORIZATION.md, INPUT_MANIFEST.json, PROTOCOL.json, evidence/family_manifest.json (pre-registered),
  PROTECTED_BEFORE.json, CHANGELOG.md (upfront hardenings).
Re-running after the first data read is refused.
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

import pkg05_core as pc  # noqa: E402
from protected_snapshot import capture_protected, locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
ASSIGNMENT_STARTED_AT_UTC = "2026-12-18T13:02:28Z"
GIT_HEAD_CP3 = "a136a19501688d7c1077cdb1c3eba55c84519e1f"
PROTOCOL_ID = "LC5-EVO-D1.2-CP4-4A-PKG05-EV14-EV13-V1"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _art(rel: str) -> Dict[str, Any]:
    p = REPO_ROOT / rel
    return {"path": rel, "sha256": _sha(p), "size_bytes": p.stat().st_size}


def _wjson(p: Path, obj: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    if (SANDBOX_DIR / "evidence" / "panel_manifest.json").exists():
        raise SystemExit("REFUSED: data already read; protocol is frozen (log changes in CHANGELOG.md).")
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # ---- Ledger anchors byte-exact BEFORE anything ----
    ledger = (REPO_ROOT / "runs/evolution_ledger.jsonl").read_bytes()
    lines = ledger.decode("utf-8").splitlines(keepends=True)
    assert hashlib.sha256(ledger[: pc.LEDGER_PRE_CP3_BYTES]).hexdigest() == pc.LEDGER_PRE_CP3_SHA256
    assert hashlib.sha256(ledger[: pc.LEDGER_PRE_3C_BYTES]).hexdigest() == pc.LEDGER_PRE_3C_SHA256
    assert len(lines) == pc.LEDGER_PRE_4A_LINES and len(ledger) == pc.LEDGER_PRE_4A_BYTES
    assert hashlib.sha256(ledger).hexdigest() == pc.LEDGER_PRE_4A_SHA256
    assert hashlib.sha256("".join(lines[319:331]).encode("utf-8")).hexdigest() == pc.LEDGER_LINES_320_331_SHA256

    u20_im = json.loads((REPO_ROOT / pc.U20_INPUT_MANIFEST_REL).read_text(encoding="utf-8"))
    c01_im = json.loads((REPO_ROOT / pc.EV01C_INPUT_MANIFEST_REL).read_text(encoding="utf-8"))
    pkg04_pr = json.loads((REPO_ROOT / pc.PKG04_REL / "PROTOCOL.json").read_text(encoding="utf-8"))
    pkg04_fam = json.loads((REPO_ROOT / pc.PKG04_FAMILY_MANIFEST_REL).read_text(encoding="utf-8"))

    prim = u20_im["d10_primary_60m_source_contract_parquets"]
    subs = u20_im["d10_causal_subbar_contract_parquets"]
    c01_paths = sorted(x["source_path"] for x in c01_im["d10_e01_locked_contract_parquet_inputs"])
    prim_paths = sorted(x["source_path"] for x in prim)
    if len(c01_paths) != 331 or prim_paths != c01_paths:
        raise SystemExit("primary contract parquet set != exact 331 01c whitelist")
    wl_parquets = sorted(set(prim_paths) | set(x["source_path"] for x in subs))
    for rp in wl_parquets:
        if not rp.startswith("market-data/tq-pro-archive/raw_tq/futures_contracts/"):
            raise SystemExit("non-contract parquet in whitelist: " + rp)
        sym_dir = rp.split("/")[4]
        if sym_dir.replace("_", ".", 1) not in u20_im["authorized_symbols_d10"]:
            raise SystemExit("non-D10 parquet: " + rp)

    # ---- Upstream dependency chain (verified live) ----
    deps = json.loads(json.dumps(pkg04_pr["upstream_work_order_dependencies"]))
    pkg04_arts = {}
    for rel in ("PROTOCOL.json", "INPUT_MANIFEST.json", "ARTIFACT_MANIFEST.json", "EV16_REVIEW.zip", "EV16_SUMMARY.md",
                "INDEPENDENT_REVIEW_LOCAL.md", "REDTEAM_PRIOR_SEAL.json", "evidence/family_manifest.json",
                "evidence/p0_blind_precheck.json", "evidence/p1_calibration_ev16.json", "evidence/p2_ev16_scores.json",
                "evidence/ev16_decompositions.json"):
        pkg04_arts[rel.replace("/", "__")] = _art(pc.PKG04_REL + "/" + rel)
    deps["3C_PKG04_EV16"] = {
        "artifacts": pkg04_arts,
        "git_commit_sha": GIT_HEAD_CP3,
        "ledger_trial_ids": [421, 422],
        "ledger_lines_320_331_sha256": pc.LEDGER_LINES_320_331_SHA256,
        "status": "EV16_FAIL_PENDING_REVIEW + PASS_LOCAL_REDTEAM (ADV-RT-EV16-01..03) / ACCEPTED_BY_CLOUD_GEMINI @ CP-3",
    }
    deps["CP3_cloud_gemini_acceptance"] = {
        "sealed_commit_sha": GIT_HEAD_CP3,
        "verdict": "ACCEPT_CP3_U20_PKG03_PKG04_COMPLETE",
        "unlocks": "CP-4 Container 4A / Package 05 (EV14 first -> conditional EV13)",
        "advisories_absorbed_in_4A": [
            "ADV-RT-EV16-01: audit_summary captured BEFORE dump_trace_jsonl; sum(stage.total_logged_events) == trace lines",
            "ADV-RT-EV16-02: historical partial Holm snapshots moved under family_manifest.historical_partial_snapshots",
            "ADV-RT-EV16-03: REPORT.md labels Bootstrap SE vs analytic cluster SE explicitly",
        ],
    }
    deps["chain_summary"] = {
        "01c_EV01_commit": "df29943beeeaf802469b59fcaa1273bd23842a56",
        "02a_EV02_and_02b_EV03_commit": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "CP3_3A_3B_3C_commit": GIT_HEAD_CP3,
        "baseline_contract_anchor_head": "ac93aefb6fe14dd1941b3144b2221b010fc1f209",
    }
    deps["01c_EV01"]["clock_edges_parquet"] = _art(pc.CLOCK_EDGES_REL)

    repro = {
        "build_compute_python": {
            "executable": "./.venv/bin/python3 -B",
            "key_libraries": {"numpy": "2.5.4", "pandas": "2.3.3", "pyarrow": "25.0.1", "scipy": "1.18.1"},
            "max_workers": 4, "omp_num_threads": 1, "openblas_num_threads": 1, "version": "3.12.10",
        },
        "offline_replay_python": {"executable": "/usr/bin/python3 -B -W error::ResourceWarning", "stdlib_only": True,
                                  "third_party_dependencies": [], "version": "3.9.6"},
        "exact_offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_pkg05.py verify --bundle-dir .",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_pkg05.py tamper-test --bundle-dir . --tmp-dir /tmp/pkg05_tamper_replay",
            "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only",
        ],
        "fixed_random_seeds": {"seed_root": pc.SEED_ROOT, "p0_bisection_rounds_per_iter": 64, "p0_bisection_confirm_rounds": 128,
                               "p1_calibration_n_rounds": pc.P1_N_ROUNDS, "p2_paired_block_bootstrap_b": pc.P2_BOOTSTRAP_B,
                               "wilson_z_95": 1.95996398454},
    }

    blocked_im = [
        {"item_id": "OOT_2025_AND_VAULT_2026_DATA", "status": "BLOCKED_HARD_CUTOFF_LT_1704067200_AND_NO_ZPJ_RELEASE",
         "detail": "PyArrow pushdown datetime < 1704038400 UTC (< 1704067200 Shanghai) + core_v2.guards."},
        {"item_id": "NON_D10_T5_MT4_GOLD_SILVER", "status": "BLOCKED_D10_WHITELIST_ONLY",
         "detail": "Only the 661 D10 contract parquets (331 x 1m primary == 01c whitelist + 330 x 5m + 1 x 15m tie-break)."},
        {"item_id": "TIMEFRAMES_15M_30M_120M_1D", "status": "BLOCKED_D1_2_SEC3_1_FIRST_ORDER_60M_240M_ONLY",
         "detail": "Only 60m and 240m session bars; closed 5m (15m on CZCE.OI701) strictly for intra-bar tie-breaks."},
        {"item_id": "VOLUME_OPEN_INTEREST_ORDERFLOW", "status": "BLOCKED_PURE_OHLC_IRON_LAW",
         "detail": "Dual-lock column guard projects datetime/open/high/low/close only."},
    ]
    input_manifest = {
        "schema_version": "PKG05_INPUT_MANIFEST_V1",
        "protocol_id": PROTOCOL_ID,
        "registered_at_utc": now,
        "registered_before_first_data_read": True,
        "authorized_symbols_d10": list(u20_im["authorized_symbols_d10"]),
        "d_cutoff_shanghai_exclusive": pc.D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "d_cutoff_utc_exclusive": 1704038400,
        "d10_calendar_manifest_inputs": u20_im["d10_calendar_manifest_inputs"],
        "d10_primary_contract_parquets_1m": prim,
        "d10_causal_subbar_contract_parquets": subs,
        "primary_set_equals_01c_331_whitelist": True,
        "ev01c_input_manifest_sha256": _sha(REPO_ROOT / pc.EV01C_INPUT_MANIFEST_REL),
        "u20_input_manifest_sha256": _sha(REPO_ROOT / pc.U20_INPUT_MANIFEST_REL),
        "whitelisted_parquet_rel_paths": wl_parquets,
        "whitelisted_calendar_rel_paths": sorted(x["source_path"] for x in u20_im["d10_calendar_manifest_inputs"]),
        "whitelisted_readonly_metadata_rel_paths": sorted([pc.CLOCK_EDGES_REL, pc.PKG04_FAMILY_MANIFEST_REL]),
        "total_primary_contract_parquets": len(prim),
        "total_subbar_contract_parquets": len(subs),
        "total_unique_whitelisted_parquets": len(wl_parquets),
        "timeframes_materialized": ["60m (session bars from 1m)", "240m (session bars from 1m, same contract)",
                                    "5m/15m closed sub-bars (tie-break only)"],
        "blocked_inputs": blocked_im,
        "historical_incident_footnote": {"incident_id": "INC-E01-S2-01", "symbol": "DCE.p",
                                         "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
                                         "new_post_2023_exposure": 0},
        "upstream_work_order_dependencies": deps,
        "reproduction_snapshot": repro,
    }
    _wjson(SANDBOX_DIR / "INPUT_MANIFEST.json", input_manifest)
    im_sha = _sha(SANDBOX_DIR / "INPUT_MANIFEST.json")

    # ---- Family manifest (pre-registered, frozen before any P2 unblinding) ----
    fam = json.loads(json.dumps(pkg04_fam))
    hist = {}
    for k in ("holm_partial_table", "holm_partial_table_final", "holm_master_table_cp3"):
        if k in fam:
            hist[k] = fam.pop(k)
    fam["historical_partial_snapshots"] = {
        "note": "ADV-RT-EV16-02: superseded CP-3 snapshots kept read-only for audit; NOT authoritative for CP-4.",
        "snapshots": hist,
    }
    fam.pop("family_manifest_content_sha256", None)
    for s in fam["voting_slots"]:
        if s["card"] == "EV14":
            s.update({"status": "REGISTERED_CP4_4A_PENDING", "p_value_status": "PENDING_CP4_4A_P_EQUALS_1_PLACEHOLDER",
                      "checkpoint": "CP-4", "container": "4A",
                      "primary_metric": "delta_macro_ovr_auc_and_brier_skill_240m_h8 (C_240 vs B_240, full pool with fallback)"})
        if s["card"] == "EV13":
            s.update({"status": "CONDITIONAL_GATE_PENDING_EV14", "p_value_status": "PENDING_CP4_4A_P_EQUALS_1_PLACEHOLDER",
                      "checkpoint": "CP-4", "container": "4A"})
    fam["schema_version"] = "LC5_EVO_D1_2_FAMILY_MANIFEST_V1_CP4_4A"
    fam["pkg05_registered_at_utc"] = now
    fam["upstream_pkg04_family_manifest_sha256"] = _sha(REPO_ROOT / pc.PKG04_FAMILY_MANIFEST_REL)
    fam["frozen_before_any_p2_unblinding"] = True
    fam["sealed_at_utc"] = None
    fam["m_U"] = 6
    fam["voting_slots_count"] = 6
    fam["family_manifest_content_sha256"] = pc.canonical_hash({k: v for k, v in fam.items() if k != "family_manifest_content_sha256"})
    _wjson(SANDBOX_DIR / "evidence" / "family_manifest.json", fam)
    fam_sha = _sha(SANDBOX_DIR / "evidence" / "family_manifest.json")

    blocked = [
        {"item_id": "OOT_2025_AND_VAULT_2026_DATA", "status": "BLOCKED_HARD_CUTOFF_LT_1704067200_AND_NO_ZPJ_RELEASE",
         "detail": "Physically blocked by PyArrow pushdown and core_v2.guards (OOT_2025 3 slots / Vault_2026 untouched)."},
        {"item_id": "T5_TRANSFER_SYMBOLS_AND_MT4_AND_GOLD_SILVER", "status": "BLOCKED_D10_WHITELIST_ONLY_P53_NOT_SIGNED",
         "detail": "CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br, MT4, SHFE.au/ag denied before open."},
        {"item_id": "SECOND_ORDER_TIMEFRAMES_15M_30M_120M_1D", "status": "BLOCKED_FIRST_ORDER_60M_240M_ONLY",
         "detail": "D1.2 §3.1: EV13/14 first test only 60m and 240m; 5m strictly causal tie-break."},
        {"item_id": "H20_HAND_DRAWN_AND_OLD_STRATEGY_POOLS", "status": "BLOCKED_PURE_U_DOMAIN_ISOLATION",
         "detail": "Zero hand-drawn cards, MA screens, W2/R2 pools."},
        {"item_id": "VOLUME_AND_OPEN_INTEREST_COLUMNS", "status": "BLOCKED_PURE_OHLC_IRON_LAW",
         "detail": "Dual-lock column guard forbids volume/OI/turnover/amount and outcome columns in market loads."},
        {"item_id": "LEGACY_CORE_V1_TEST_SUITE", "status": "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED",
         "detail": "e08_backtest/core_v1/** read-only; test_core_v1.py NEVER imported or executed."},
        {"item_id": "X20_G3_AND_ACTION_LAYER_HANDOFF", "status": "BLOCKED_NOT_SIGNED_IN_CONTAINER_4A",
         "detail": "No X20 / G3 / EV20 / EV21 / EV30 / live_monitor promotion from Container 4A."},
        {"item_id": "EV13_WITHOUT_VERIFIED_UPSTREAM_U_POSITIVE", "status": "BLOCKED_D1_2_SEC2_3_CONDITIONAL_GATE",
         "detail": "EV13 runs ONLY if EV14 formally passes P1 + P2 full promotion AND remaining budget > 25% covers 1% x 1.25 estimate."},
        {"item_id": "EV14_H4_H32_AS_PRIMARY", "status": "BLOCKED_DIAGNOSTIC_ONLY_H8_UNIQUE_PRIMARY",
         "detail": "H4 / H32 parallel diagnostics never replace H8 and consume 0 voting slots."},
    ]
    protocol = {
        "schema_version": "LC5_EVO_D1_2_CP4_4A_PKG05_PROTOCOL_V1",
        "protocol_id": PROTOCOL_ID,
        "work_order": "D-88 CP-4 / Container 4A / Package 05 (EV14 first -> conditional EV13)",
        "checkpoint": "CP-4",
        "registered_at_utc": now,
        "registered_before_first_data_read": True,
        "exclusive_sandbox_dir": pc.SANDBOX_REL,
        "input_manifest_sha256": im_sha,
        "family_manifest_ref": {"path": "evidence/family_manifest.json", "sha256_at_registration": fam_sha, "m_U": 6},
        "blocked_out_of_scope_and_locked_domains": blocked,
        "budget_contract": {
            "assignment_started_at_utc": ASSIGNMENT_STARTED_AT_UTC, "container_id": "4A", "tier": "L",
            "container_total_wall_minutes": 720.0, "container_total_core_hours": 72.0,
            "builder_target_wall_minutes": 380.0, "builder_target_core_hours": 38.0,
            "local_cap_wall_minutes": 540.0, "local_cap_core_hours": 54.0, "cloud_gemini_min_reserve_pct": 25.0,
            "max_worker_processes": 4, "peak_ram_gb_cap": 4.0, "max_review_zip_mb": 5.0,
            "ev13_unlock_requires_remaining_budget_pct_gt": 25.0,
        },
        "clock_cutoff_contract": {
            "d_cutoff_shanghai_exclusive": pc.D_CUTOFF_SHANGHAI_EXCLUSIVE, "d_cutoff_utc_exclusive": 1704038400,
            "p_train_end_shanghai_exclusive": pc.P_TRAIN_END_SHANGHAI_EXCLUSIVE,
            "outer_val_years": list(pc.OUTER_VAL_YEARS), "inner_walk_forward_start_year": pc.INNER_START_YEAR,
            "purge": "H8 + 4 = 12 same-contract 240m parent bars (purge_end_ts = close_ts[bi + 12])",
            "whole_cluster_block_8_240m_non_splitting": True,
            "parent_child_clock": "sub_close_ts <= parent_240m_close_ts strictly; parent used only after its own close; 60m <-> 240m as-of verified against 01c clock_edges.parquet",
        },
        "unified_h8_target_contract": {
            "origin": "WORLD_CLOSE at completed 240m parent close t", "roundtrip_cost_c": 0.0,
            "scale_denominator": "A = ATR60 on own-contract 240m bars (> 0, STRICT_SINGLE_CONTRACT_OWN_BARS)",
            "first_passage_walls": {"up_atr": pc.UP_WALL_A, "down_atr": pc.DN_WALL_A, "horizon_parent_bars": pc.H_PRIMARY},
            "diagnostic_horizons_parent_bars": list(pc.H_DIAGNOSTIC),
            "four_state_codes": {"-1": "RIGHT_CENSORED", "0": "CLEAN_ADVANCE", "1": "EARLY_BREAKDOWN", "2": "UNRESOLVED_DRIFT", "3": "AMBIGUOUS_SAME_BAR"},
            "intrabar_tie_break": "240m parent open -> causal 60m children (chronological, open check) -> causal closed 5m sub-bars inside the child (15m on CZCE.OI701) -> AMBIGUOUS_SAME_BAR",
            "right_censoring_rule": "rem_same_contract_lt2024 < 8 -> RIGHT_CENSORED, excluded identically across all arms",
            "bidirectional_sides": [1, -1], "single_contract_no_stitching": True,
        },
        "cards": {
            "EV14": {
                "slot": "U_SLOT_03_EV14", "gate": "G2", "d1_2_ref": "§5 EV14 L297-304",
                "hypothesis": "The chronological order of the 4 closed 60m children inside a just-closed 240m parent adds out-of-fold H8 4-state information beyond the parent OHLC, the unordered child multiset, child count and past trend age.",
                "failure_criteria": "Any of: P0 capacity/hygiene fail (HOLD_UNDERPOWERED_240M_CAPACITY or P0 FAIL), P1 != CALIBRATION_PASS, or P2 G2 gates not all met (Δmacro_OVR_AUC[0,1] >= 0.020, Brier_skill >= 0.020, min active-class ΔAUC >= -0.010, Bonferroni m_U=6 one-sided LB > 0 on both, Holm reject) -> slot fail.",
                "arms": {
                    "B0_parent": "Pure-parent baseline (23 cols, primary pure D-75, ZERO clock/symbol dummies) — also the identical fallback forecast of B_240 and C_240 whenever < 4 real children",
                    "B_240": "B0_parent + lexicographically sorted unordered multiset of 4 child EV10 triples (12 cols); fitted on complete-4-child rows; fallback = B0_parent",
                    "C_240": "B0_parent + chronologically ordered 4 child EV10 triples (12 cols, 0 clock/symbol one-hots); fitted on complete-4-child rows; fallback = B0_parent",
                    "B0_parent_u20": "U20-aligned sensitivity: B0_parent + 10 symbol + 4 session one-hots",
                    "B_240_u20": "U20-aligned sensitivity of B_240 (one-hots in the shared baseline block only)",
                    "C_240_u20": "U20-aligned sensitivity of C_240 (candidate delta block still 0 one-hots)",
                },
                "features": {"B0_parent": list(pc.BASE_FEATURES), "multiset_block": list(pc.MULTISET_COLS), "ordered_block": list(pc.ORDERED_COLS)},
                "triple_definition": "child k: (s*(C_k - C_{k-1})/A, (H_k - L_k)/A, |C_k - C_{k-1}|/A); C_{-1} = prior 240m parent close; single-bar EV10 segment so path == |disp| by construction (kept for EV10 schema parity)",
                "primary_comparison": "C_240 vs B_240 on the FULL eligible pool with identical pure-parent fallback (primary); complete-4-child paired subset reported in parallel",
                "secondary_gate": "full_pool_and_complete_4x60m_subset_consistent (sign(Δmacro) and sign(Brier_skill) agree; conflict -> HOLD)",
                "slot_p_value": "max(p_macro_1s, p_brier_skill_1s) of C_240 vs B_240 from B=20,000 paired block bootstrap, conservative max over block_8_240m / symbol_x_30d / sync_30d",
                "target": "y_fp_h8_4state (4 columns in Brier; active OVR classes [0,1]; rare [2,3] disclosed per SUBBRANCH_05)",
                "diagnostics_non_voting": ["H4 & H32 4-state parallel tables", "lead_lag: subsequent closed 60m updates up to the H8 cutoff (never backfilled)", "B_240 vs B0_parent multiset value", "U20-aligned one-hot sensitivity"],
                "gate": {"delta_macro_ovr_auc_min": pc.G2_DELTA_AUC, "brier_skill_min": pc.G2_DELTA_BS, "min_active_class_delta_auc_floor": pc.G2_MIN_CLS_FLOOR,
                         "bonferroni_m6_lb_gt": 0.0, "holm_m_U": 6},
                "explicit_free_parameter_accounting": {
                    "fixed_protocol_values_zero_search": ["H=8 parent bars", "up=1.5A", "dn=1.0A", "A=ATR60(240m)", "purge=4", "block_len=8", "trend_age_cap=32", "4 children"],
                    "core_free_parameters_le_5": {"l2_C_grid_points": 6, "temperature_T": 1},
                    "c_grid": [0.003, 0.01, 0.03, 0.1, 0.3, 1.0], "temp_bounds": [0.5, 2.0],
                },
            },
            "EV13": {
                "slot": "U_SLOT_05_EV13", "gate": "G2", "d1_2_ref": "§5 EV13 L286-293 + §2.3 L132",
                "conditional_gate": "Run ONLY IF EV14 formally passes P1 + P2 full promotion gates AND remaining Package 05 builder budget > 25% covers the EV13 1% x 1.25 estimate; else record EV13 = DEFERRED_NO_UPSTREAM_U_POSITIVE (p = 1.0, slot 5 preserved, m_U = 6 never shrinks).",
                "upstream_u_positive_status_at_registration": {"EV10": "P1_CALIBRATION_FAIL (p=1.0)", "EV11": "G2_SLOT_FAIL (p=0.689016)", "EV14": "PENDING"},
                "if_unlocked_arms": "B_128 (60m 128-bar 8x16 equal-span + latest published 240m end-state + parent age) vs C_htf (+ last 4 published 240m EV10 triples bridged by 60m A) + exact 60m-reaggregated 4-bar parity audit",
                "if_unlocked_deliverables": ["asof_join", "equivalent_window", "stale_parent", "coverage"],
            },
        },
        "mother_baselines_contract": {
            "g2_model": "Damped Newton-IRLS 4-state L2 multinomial softmax (frozen U20 solver) + inner walk-forward (2018..v-1) C selection by wave-weighted Brier (tie -> smaller C) + single OOF temperature T in [0.5, 2.0]",
            "wave_weight_rule": "1 / n_wave within fixed scorable block_8_240m cluster",
            "standardization": "train-fold weighted mean/sd only; missing ATR240(240m) -> explicit mask + train-mean fill (zero fake-zero in raw parquet)",
            "mirror_symmetry_invariant": "(O',H',L',C') = (2Ct-O, 2Ct-L, 2Ct-H, 2Ct-C), s' = -s -> all features invariant",
        },
        "three_stage_lock_contract": {
            "P0": "<= 2019 Y only (blinded pool, outer Y physically -999): prefix tamper 0.0, mirror 0.0, T02/X01, parent-child OHLC parity, clock_edges as-of parity, SUBBRANCH_05 + D1.2 §3.4 sample gates (>= 500 events, >= 100 blocks, >= 100 per class [0,1] on 2016..2019 and inner training sets; outer-year row/block counts without Y; >= 1,000 total blocks), <= 2019 residual ICC, >= 64-round bisection + 128-round confirm for P1_delta / P1_2delta, 5-round smoke + 1% (20-round) timing x 1.25. Capacity fail -> HOLD_UNDERPOWERED_240M_CAPACITY (p = 1.0, zero P2).",
            "P1": "Control-N3_v3 coherent 4-state parent-child OHLC path generator, N = 2,000 per env, seed_root = 20261216: N0..N4, N2_step, P2_neg_ctrl, P1_delta (+0.020), P1_2delta (+0.040). Wilson 95%: FP 0..126 PASS / 127..173 HOLD / >= 174 FAIL; power >= 1,636 PASS / 1,565..1,635 HOLD / <= 1,564 FAIL. HOLD/FAIL -> stop, zero P2.",
            "P2": "ONLY if P1 == CALIBRATION_PASS: append EV14_PRE_REGISTERED (trial 423), walk-forward 2020..2023 with H8 + 4 purge and whole-cluster block_8_240m, seal forecasts SHA-256, invoke isolated read-only scorer ONCE (B = 20,000 paired block bootstrap, 3 schemes), append EV14_FINAL_RESULT (trial 424).",
        },
        "ledger_contract": {
            "path": "runs/evolution_ledger.jsonl",
            "pre_cp3_lines": pc.LEDGER_PRE_CP3_LINES, "pre_cp3_bytes": pc.LEDGER_PRE_CP3_BYTES, "pre_cp3_sha256": pc.LEDGER_PRE_CP3_SHA256,
            "pre_4a_lines": pc.LEDGER_PRE_4A_LINES, "pre_4a_bytes": pc.LEDGER_PRE_4A_BYTES, "pre_4a_sha256": pc.LEDGER_PRE_4A_SHA256,
            "lines_320_331_sha256": pc.LEDGER_LINES_320_331_SHA256,
            "reserved_trial_ids": pc.TRIAL_IDS,
        },
        "candidate_feature_hygiene": {"candidate_delta_blocks_clock_symbol_onehots": 0,
                                      "primary_baseline_clock_symbol_onehots": 0,
                                      "u20_aligned_sensitivity_onehots_in_shared_baseline_only": 14},
        "historical_incident_footnote": {"incident_id": "INC-E01-S2-01", "symbol": "DCE.p",
                                         "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION", "new_post_2023_exposure": 0},
        "upfront_hardening_advisories_applied": [
            "ADV-CP2-GEM-01 + ADV-RT-U20-02/03: fail-closed REPO_ROOT, /tmp symlink realpath guard, case-insensitive forbidden tokens; sealed sandboxes locked unless registered",
            "ADV-CP2-GEM-02: verify_pkg05.py asserts str(item['status']).startswith('BLOCKED_') on every blocked_* item",
            "ADV-RT-PKG03-02: verify_pkg05.py asserts exact tr['total_events'] == exp['trace_total_events'] + PROTOCOL vs evidence counts + max_close_ts < 1704067200",
            "ADV-RT-PKG03-03: P0 >= 64-round bisection + 128-round confirmation for P1_delta / P1_2delta",
            "ADV-RT-EV16-01..03: audit_summary before dump_trace_jsonl; historical_partial_snapshots; Bootstrap vs analytic SE labels",
        ],
        "upstream_work_order_dependencies": deps,
        "reproduction_snapshot": repro,
        "ceiling_self_report": {"next_authority": "NEXT_NONE", "promotion_beyond_family_review": "BLOCKED"},
    }
    _wjson(SANDBOX_DIR / "PROTOCOL.json", protocol)

    (SANDBOX_DIR / "AUTHORIZATION.md").write_text(
        "# Authorization (`CP-4 / Container 4A / Package 05 / EV14 -> conditional EV13`)\n\n"
        "- Authorized by coordinator board brief `#35` under `LC5-EVO-D1.2` + `D-88` `CP-4` (strict serial, single machine, `0` Codex dependency).\n"
        "- Exclusive write directory: `work/evo_pkg05_ev14_ev13_v1/` plus append-only rows `trial_id = 423..426` in `runs/evolution_ledger.jsonl`.\n"
        "- `<= 4` worker processes, `OMP_NUM_THREADS=1`, peak RAM `< 4 GB`, `0` network; builder target `<= 380 min / 38 core-h`.\n"
        "- Read-only: `e08_backtest/core_v1/**`, `knowledge/**`, `handoff/**`, `AGENTS.md`, `quant_lib/**`, `live_monitor/**`, all sealed sandboxes.\n"
        "- Ceiling self-report: `NEXT_NONE` (awaiting independent local RedTeam).\n", encoding="utf-8")
    (SANDBOX_DIR / "CHANGELOG.md").write_text(
        "# Changelog (`work/evo_pkg05_ev14_ev13_v1/`)\n\n"
        "Per `ADV-RT-U20-05`, all upfront hardenings and any post-P0/P1 code modifications are logged chronologically.\n\n"
        "## Upfront Hardenings (Before First Data Read)\n\n"
        "- **H-01 (`core_v2/guards.py`)**: copied `pkg04` hardened `core_v2`; `SANDBOX_REL_DEFAULT = 'work/evo_pkg05_ev14_ev13_v1'`; generalized sealed-sandbox lock (`SEALED_SANDBOX_PREFIXES`: `e01_/e02_/e03_/evo_ev00..03/evo_u20_/evo_pkg03_/evo_pkg04_`) unless a file is explicitly registered read-only.\n"
        "- **H-02 (`ADV-RT-PKG03-02`, `verify_pkg05.py`)**: exact `trace_total_events` equality + PROTOCOL vs evidence cross-checks + `max_close_ts < 1704067200`.\n"
        "- **H-03 (`ADV-RT-PKG03-03`)**: P0 bisection `>= 64` rounds/iter + `128`-round confirmation.\n"
        "- **H-04 (`ADV-CP2-GEM-02`)**: recursive `BLOCKED_` prefix assertion on every `blocked_*` list.\n"
        "- **H-05 (`ADV-RT-EV16-01`)**: every stage captures `audit_summary` BEFORE `dump_trace_jsonl`; verifier enforces `sum(stage.total_logged_events) == trace lines`.\n"
        "- **H-06 (`ADV-RT-EV16-02`)**: CP-3 partial Holm snapshots moved under `family_manifest.historical_partial_snapshots`.\n"
        "- **H-07 (`ADV-RT-EV16-03`)**: REPORT labels bootstrap vs analytic cluster SE.\n"
        "- **H-08 (`protected_snapshot.py`)**: protected set = core_v1 + AGENTS.md + knowledge/** + handoff/** + all sealed sandboxes.\n", encoding="utf-8")

    before = capture_protected(REPO_ROOT, "BEFORE_PKG05_FIRST_DATA_READ")
    _wjson(SANDBOX_DIR / "PROTECTED_BEFORE.json", before)
    print(json.dumps({"registered_at_utc": now, "input_manifest_sha256": im_sha, "family_manifest_sha256": fam_sha,
                      "protocol_sha256": _sha(SANDBOX_DIR / "PROTOCOL.json"), "protected_files": before["protected_file_count"],
                      "core_v1_ok": "%d/%d" % (before["core_v1_frozen_sha256_verified_count"], before["core_v1_frozen_sha256_total_count"]),
                      "whitelisted_parquets": len(wl_parquets)}, indent=2))


if __name__ == "__main__":
    main()
