"""Pre-registration (pure Python 3.9.6 stdlib) for LC5-EVO-D1.2 / CP-3 / Container 3C / Package 04 (`EV16`).

Writes, STRICTLY BEFORE any market-data read:
  INPUT_MANIFEST.json, PROTOCOL.json, evidence/family_manifest.json, PROTECTED_BEFORE.json, CHANGELOG.md.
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

import ev16_core as ec  # noqa: E402
from protected_snapshot import capture_protected, locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
U20 = REPO_ROOT / ec.U20_REL
PKG03 = REPO_ROOT / ec.PKG03_REL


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
    u20_im = json.loads((U20 / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    pkg03_pr = json.loads((PKG03 / "PROTOCOL.json").read_text(encoding="utf-8"))
    pkg03_fam = json.loads((PKG03 / "evidence/family_manifest.json").read_text(encoding="utf-8"))

    # ---- Verify sealed upstream anchors byte-exact ----
    anchors = {
        "u20_mother_pool_parquet": (ec.U20_REL + "/d_only_local/u20_mother_pool.parquet", ec.U20_MOTHER_POOL_SHA256),
        "u20_blinded_train_y_parquet": (ec.U20_REL + "/d_only_local/u20_features_and_train_y.parquet", ec.U20_BLINDED_TRAIN_Y_SHA256),
        "u20_outer_forecasts_parquet": (ec.U20_REL + "/d_only_local/u20_outer_forecasts.parquet", ec.U20_OUTER_FORECASTS_SHA256),
        "pkg03_family_manifest_json": (ec.PKG03_REL + "/evidence/family_manifest.json", ec.PKG03_FAMILY_MANIFEST_SHA256),
        "pkg03_review_zip": (ec.PKG03_REL + "/PKG03_REVIEW.zip", ec.PKG03_REVIEW_ZIP_SHA256),
    }
    for k, (rel, exp) in anchors.items():
        if _sha(REPO_ROOT / rel) != exp:
            raise SystemExit("Upstream anchor SHA mismatch: " + rel)

    ledger = (REPO_ROOT / "runs/evolution_ledger.jsonl").read_bytes()
    lines = ledger.decode("utf-8").splitlines(keepends=True)
    assert hashlib.sha256(ledger[: ec.LEDGER_PRE_CP3_BYTES]).hexdigest() == ec.LEDGER_PRE_CP3_SHA256
    assert len(lines) == ec.LEDGER_PRE_3C_LINES and len(ledger) == ec.LEDGER_PRE_3C_BYTES
    assert hashlib.sha256(ledger).hexdigest() == ec.LEDGER_PRE_3C_SHA256
    assert hashlib.sha256("".join(lines[319:329]).encode("utf-8")).hexdigest() == ec.LEDGER_3A_3B_LINES_320_329_SHA256

    pkg03_arts = {}
    for rel in (
        "PROTOCOL.json", "INPUT_MANIFEST.json", "ARTIFACT_MANIFEST.json", "PKG03_REVIEW.zip",
        "INDEPENDENT_REVIEW_LOCAL.md", "REDTEAM_PRIOR_SEAL.json", "evidence/family_manifest.json",
        "evidence/p1_calibration_ev10.json", "evidence/p1_calibration_ev11.json",
        "evidence/p2_ev11_scores.json", "evidence/ev12_knowledge.json", "evidence/sec10_3_decision.json",
    ):
        pkg03_arts[rel.replace("/", "__")] = _art(ec.PKG03_REL + "/" + rel)

    upstream = dict(pkg03_pr["upstream_work_order_dependencies"])
    upstream["3B_PKG03_EV10_11_12"] = {
        "status": "PKG03_COMPLETE_PENDING_REVIEW + PASS_LOCAL_REDTEAM (redteam-pkg03, ADV-RT-PKG03-01..03)",
        "git_base_sha": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "ledger_trial_ids": [413, 414, 415, 416, 417, 418, 419, 420],
        "ledger_lines_320_329_sha256": ec.LEDGER_3A_3B_LINES_320_329_SHA256,
        "artifacts": pkg03_arts,
    }
    upstream["chain_summary"] = {
        "01c_EV01_commit": "df29943beeeaf802469b59fcaa1273bd23842a56",
        "02a_EV02_and_02b_EV03_commit": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "baseline_contract_anchor_head": "ac93aefb6fe14dd1941b3144b2221b010fc1f209",
        "3A_U20_sealed_uncommitted_dir": ec.U20_REL,
        "3B_PKG03_sealed_uncommitted_dir": ec.PKG03_REL,
    }

    repro = {
        "build_compute_python": {
            "executable": "./.venv/bin/python3 -B",
            "version": "3.12.10",
            "key_libraries": {"numpy": "2.5.4", "pandas": "2.3.3", "pyarrow": "25.0.1", "scipy": "1.18.1"},
            "max_workers": 4,
            "omp_num_threads": 1,
            "openblas_num_threads": 1,
        },
        "offline_replay_python": {
            "executable": "/usr/bin/python3 -B -W error::ResourceWarning",
            "version": "3.9.6",
            "stdlib_only": True,
            "third_party_dependencies": [],
        },
        "fixed_random_seeds": {
            "seed_root": ec.SEED_ROOT,
            "p0_bisection_rounds_per_iter": 64,
            "p0_bisection_confirm_rounds": 128,
            "p1_calibration_n_rounds": ec.P1_N_ROUNDS,
            "p2_paired_block_bootstrap_b": ec.P2_BOOTSTRAP_B,
            "wilson_z_95": 1.95996398454,
        },
        "exact_offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev16.py verify --bundle-dir .",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev16.py tamper-test --bundle-dir . --tmp-dir /tmp/ev16_tamper_replay",
            "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only",
        ],
    }

    wl_upstream = sorted([
        ec.U20_REL + "/d_only_local/u20_mother_pool.parquet",
        ec.U20_REL + "/d_only_local/u20_features_and_train_y.parquet",
        ec.U20_REL + "/d_only_local/u20_outer_forecasts.parquet",
        ec.PKG03_REL + "/evidence/family_manifest.json",
    ])
    im = {
        "schema_version": "EV16_INPUT_MANIFEST_V1",
        "protocol_id": "LC5-EVO-D1.2-CP3-3C-PKG04-EV16-SHOCK-V1",
        "registered_at_utc": now,
        "registered_before_first_data_read": True,
        "authorized_symbols_d10": list(u20_im["authorized_symbols_d10"]),
        "forbidden_symbols_t5": list(u20_im["forbidden_symbols_t5"]),
        "d_cutoff_shanghai_exclusive": ec.D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "d10_primary_60m_source_contract_parquets": u20_im["d10_primary_60m_source_contract_parquets"],
        "d10_causal_subbar_contract_parquets": u20_im["d10_causal_subbar_contract_parquets"],
        "whitelisted_parquet_rel_paths": u20_im["whitelisted_parquet_rel_paths"],
        "total_unique_whitelisted_parquets": len(u20_im["whitelisted_parquet_rel_paths"]),
        "whitelisted_readonly_upstream_rel_paths": wl_upstream,
        "historical_incident_footnote": {
            "incident_id": "INC-E01-S2-01",
            "symbol": "DCE.p",
            "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
            "new_post_2023_exposure": 0,
        },
        "upstream_work_order_dependencies": upstream,
        "reproduction_snapshot": repro,
    }
    _wjson(SANDBOX_DIR / "INPUT_MANIFEST.json", im)
    im_sha = _sha(SANDBOX_DIR / "INPUT_MANIFEST.json")

    # ---- Pre-register CP-3 family_manifest.json (inheriting 3B state; m_U = 6 intact) ----
    family = json.loads(json.dumps(pkg03_fam))
    for s in family["voting_slots"]:
        if s["card"] == "EV16":
            s["status"] = "PRE_REGISTERED_3C_PENDING_P1"
            s["p_value"] = 1.0
            s["p_value_for_holm"] = 1.0
            s["p_value_status"] = "PRE_REGISTERED_3C_PENDING_P1"
    # Add EV16 D8_entry >= 1.5 diagnostic entry strictly as NON-VOTING exploratory entry
    nv_cards = {x.get("card") for x in family.get("non_voting_entries", [])}
    if "EV16_D8_DIAGNOSTIC" not in nv_cards:
        family["non_voting_entries"].append({
            "card": "EV16_D8_DIAGNOSTIC",
            "checkpoint": "CP-3",
            "container": "3C",
            "entry_id": "NON_VOTING_EV16_D8_DIAGNOSTIC",
            "promotion_slots": 0,
            "reason": "D1.2 §5 EV16 D8_entry >= 1.5 AP/pi & Q80 diagnostic; explicitly DIAGNOSTIC_ONLY_NO_EXTRA_SLOT (m_U = 6 unchanged).",
            "role": "DIAGNOSTIC_ONLY_NO_EXTRA_SLOT",
            "status": "PRE_REGISTERED_3C_DIAGNOSTIC_ONLY",
            "voting": False,
        })
    family["non_voting_entries_count"] = len(family["non_voting_entries"])
    family["exploratory_count_D_total"] = len(family["non_voting_entries"])
    family["schema_version"] = "LC5_EVO_D1_2_FAMILY_MANIFEST_V1_CP3_MASTER"
    family["m_U"] = 6
    family["pkg04_registered_at_utc"] = now
    family["upstream_pkg03_family_manifest_sha256"] = ec.PKG03_FAMILY_MANIFEST_SHA256
    fam_core = {k: v for k, v in family.items() if k != "family_manifest_content_sha256"}
    family["family_manifest_content_sha256"] = ec.canonical_hash(fam_core)
    _wjson(SANDBOX_DIR / "evidence" / "family_manifest.json", family)

    # ---- Pre-register PROTOCOL.json ----
    protocol = {
        "schema_version": "LC5_EVO_D1_2_CP3_3C_PKG04_EV16_PROTOCOL_V1",
        "protocol_id": im["protocol_id"],
        "checkpoint": "CP-3",
        "work_order": "CP-3 / Container 3C / Package 04 (EV16 Big-Bar Shock First-Wave & Subsequent Evolution)",
        "registered_at_utc": now,
        "registered_before_first_data_read": True,
        "exclusive_sandbox_dir": ec.SANDBOX_REL,
        "input_manifest_sha256": im_sha,
        "family_manifest_ref": {
            "path": "evidence/family_manifest.json",
            "m_U": 6,
            "sha256": _sha(SANDBOX_DIR / "evidence" / "family_manifest.json"),
        },
        "upfront_hardening_advisories_applied": [
            "ADV-CP2-GEM-01: fail-closed REPO_ROOT discovery in core_v2/data.py & protected_snapshot.py",
            "ADV-CP2-GEM-02: verify_ev16.py asserts str(item['status']).startswith('BLOCKED_') on every blocked_* entry",
            "ADV-RT-U20-02/03: realpath symlink audit hook & case-insensitive forbidden token guard",
            "ADV-RT-U20-05: complete CHANGELOG.md logging & never seal incomplete runs",
            "ADV-RT-PKG03-02: verify_ev16.py asserts EXACT tr['total_events'] == int(exp['trace_total_events']) + dedicated tamper test",
            "ADV-RT-PKG03-03: P0 uses >= 64 bisection rounds per iter + 128-round confirmation for P1_delta & P1_2delta gamma calibration",
        ],
        "shock_trigger_contract": {
            "formula": "D8_shock = |close_t - open_t| / ATR_24(t-1) >= 1.5",
            "denominator_causality": "Strictly lagged ATR_24(t-1) using bars <= t-1 ONLY (current bar t NEVER in denominator)",
            "direction": "s = sign(close_t - open_t) in {+1, -1}; exactly 1 shock-direction endpoint per triggered bar",
            "mirror_symmetry": "Additive reflection (O',H',L',C')=(2Ct-O, 2Ct-L, 2Ct-H, 2Ct-C) flips s -> -s identically; all features invariant to < 1e-12",
            "parity_check": "Recomputed from raw < 1704067200 single-contract 60m OHLC and reconciled byte-exact against u20_mother_pool.parquet bar_shock_d8",
        },
        "candidate_feature_hygiene": {
            "candidate_delta_blocks_clock_symbol_onehots": 0,
            "primary_pairing": "Same-pool B_shock (22 cols: D8_shock + 14 unsigned sym/sess + 7 bg vol) vs C_shock (48 cols: B_shock + 6 micro5m + 20 pre_shock)",
            "mandatory_sensitivity": "Pure-D-75 B_shock_no_clock (8 cols) vs C_shock_no_clock (34 cols) minus ALL 14 unsigned symbol/session one-hots",
        },
        "cards": {
            "EV16": {
                "slot": "U_SLOT_04_EV16",
                "gate": "G2",
                "target": "y_fp_4state (4 columns kept in Brier/log-loss; active OVR classes [0,1]; rare [2,3] < 100 tagged HOLD_RARE_SINGLE_CLASS per SUBBRANCH_05)",
                "features": {
                    "B_shock_cont": list(ec.B_SHOCK_CONT_COLS),
                    "B_shock_onehots": "10 unsigned D10 symbol + 4 unsigned session one-hots (omitted in B_shock_no_clock)",
                    "micro5m_causal_bar_t": list(ec.EV16_MICRO5M_COLS),
                    "pre_shock_structure": list(ec.EV16_PRE_STRUCT_COLS),
                },
                "arms": {
                    "B_shock": "Same-pool shock baseline (D8_shock + 14 sym/sess + bg vol)",
                    "C_shock": "B_shock + causal 5m shock-bar microstructure (6) + causal pre-shock background structure (20)",
                    "C_shock_5m_only": "B_shock + causal 5m shock-bar microstructure (ablation)",
                    "C_shock_pre_only": "B_shock + causal pre-shock background structure (ablation)",
                    "B_shock_no_clock": "Pure-D-75 B_shock minus all 14 unsigned sym/sess one-hots",
                    "C_shock_no_clock": "Pure-D-75 C_shock minus all 14 unsigned sym/sess one-hots",
                    "B_shock_d8_diag": "D1.2 §5 D8_entry >= 1.5 binary diagnostic baseline (DIAGNOSTIC_ONLY_NO_EXTRA_SLOT)",
                    "C_shock_d8_diag": "D1.2 §5 D8_entry >= 1.5 binary diagnostic challenger (DIAGNOSTIC_ONLY_NO_EXTRA_SLOT)",
                },
                "primary_comparison": "C_shock vs B_shock",
                "slot_p_value": "max(p_macro_1s(C_shock vs B_shock), p_brier_skill_1s(C_shock vs B_shock)) via B=20,000 paired block bootstrap conservative max over block_32 / symbol_x_30d / sync_30d",
                "gate": {
                    "delta_macro_ovr_auc_min": ec.G2_DELTA_AUC,
                    "brier_skill_min": ec.G2_DELTA_BS,
                    "min_active_class_delta_auc_floor": ec.G2_MIN_CLS_FLOOR,
                    "bonferroni_m6_lb_gt": 0.0,
                    "holm_m_U": 6,
                    "loso_retention_min": ec.LOSO_RETENTION_MIN,
                    "ambiguous_same_bar_non_flip": "sign(delta_macro_ovr_auc) unchanged when AMBIGUOUS_SAME_BAR recoded as CLEAN_ADVANCE or EARLY_BREAKDOWN",
                },
                "mandatory_decompositions": [
                    "first_vs_final: post-shock 1..8 bar first-wave & 4-state first-passage x H32 terminal 3-state",
                    "shock_vs_final: shock intensity tier ([1.5,2.0), [2.0,3.0), >=3.0) x close-pos/wick x H32 terminal 3-state + D8_entry >= 1.5 adverse reversal x H32 terminal 3-state (D32, worst-5% depth, first-breach age, recovery age, unrecovered/censored rates, past-strong-trend sub-table)",
                    "path_after_peak: peak_bar buckets & 4 evolution regimes (up_then_break_origin, up_then_pullback_above_origin, down_then_recover, down_unrecovered) + signed-gap conservation check g_gap + h_post_open == D8_entry (<1e-12) + D8_entry >= 1.5 AP/pi & Q80 diagnostic (DIAGNOSTIC_ONLY_NO_EXTRA_SLOT)",
                ],
            }
        },
        "three_stage_lock_contract": {
            "P0": "Blind (<= 2019 Y only, physically blinded U20 train-Y file): D8_shock parity, prefix tamper 0.0, mirror symmetry < 1e-12, SUBBRANCH_05 per-fold class counts, <=2019 paired-diff residual ICC, 5-round wiring smoke + 1% (20-round) timing x 1.25 + >=64-round P1_delta & P1_2delta gamma bisection (ADV-RT-PKG03-03)",
            "P1": "Control-N3_v3 coherent synthetic 4-state OHLC shock-bar path generator (N=2,000, seed_root=20261216) across N0..N4, N2_step, P1_delta (+0.020), P1_2delta (+0.040), P2_neg_ctrl. Exact Wilson 95% (z=1.95996398454): FP 0..126 PASS / 127..173 HOLD / >=174 FAIL; Power >=1,636 PASS / 1,565..1,635 HOLD / <=1,564 FAIL. HARD GATE: P2 ONLY if P1 == CALIBRATION_PASS.",
            "P2": "ONLY if P1 == CALIBRATION_PASS: append EV16_PRE_REGISTERED (trial_id 421), walk-forward 2020..2023 (C in {0.003..1.0}, single T in [0.5, 2.0], H32+4 purge & whole-cluster block_32), seal forecasts SHA-256, invoke isolated read-only scorer ONCE (B=20,000 paired block bootstrap + 3 decomposition tables + D8_entry diagnostic), append EV16_FINAL_RESULT (trial_id 422).",
        },
        "mother_baselines_contract": pkg03_pr["mother_baselines_contract"],
        "clock_cutoff_contract": pkg03_pr["clock_cutoff_contract"],
        "unified_h32_target_contract": pkg03_pr["unified_h32_target_contract"],
        "budget_contract": {
            "container_id": "3C",
            "tier": "L",
            "container_total_wall_minutes": 720.0,
            "container_total_core_hours": 72.0,
            "local_cap_wall_minutes": 540.0,
            "local_cap_core_hours": 54.0,
            "builder_target_wall_minutes": 380.0,
            "builder_target_core_hours": 38.0,
            "redteam_reserve_wall_minutes_min": 160.0,
            "cloud_gemini_min_reserve_pct": 25.0,
            "max_worker_processes": 4,
            "peak_ram_gb_cap": 4.0,
            "max_review_zip_mb": 5.0,
            "assignment_started_at_utc": "2026-12-18T10:56:23Z",
        },
        "blocked_out_of_scope_and_locked_domains": [
            {"item_id": "OOT_2025_AND_VAULT_2026_DATA", "status": "BLOCKED_HARD_CUTOFF_LT_1704067200_AND_NO_ZPJ_RELEASE",
             "detail": "Physically blocked by PyArrow pushdown < 1704038400 UTC / < 1704067200 Shanghai and core_v2.guards."},
            {"item_id": "T5_TRANSFER_SYMBOLS_AND_MT4_AND_GOLD_SILVER", "status": "BLOCKED_D10_WHITELIST_ONLY_P53_NOT_SIGNED",
             "detail": "Forbidden T5 symbols (CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br), MT4, SHFE.au/ag denied before open."},
            {"item_id": "H20_HAND_DRAWN_AND_OLD_STRATEGY_POOLS", "status": "BLOCKED_PURE_U_DOMAIN_ISOLATION",
             "detail": "Zero hand-drawn cards, zero MA/old-strategy screening, zero W2/R2/local_cache inputs."},
            {"item_id": "VOLUME_AND_OPEN_INTEREST_COLUMNS", "status": "BLOCKED_PURE_OHLC_IRON_LAW",
             "detail": "Dual-lock column guard forbids volume, open_interest, turnover, amount, and outcome/fp_* columns in market loads."},
            {"item_id": "LEGACY_CORE_V1_TEST_SUITE", "status": "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED",
             "detail": "e08_backtest/core_v1/** is 100% read-only; test_core_v1.py is NEVER imported or executed."},
            {"item_id": "X20_G3_AND_ACTION_LAYER_HANDOFF", "status": "BLOCKED_NOT_SIGNED_IN_CP3",
             "detail": "No X20 / G3 / EV20 / EV21 / EV32 / live_monitor promotion from Container 3C without separate signature."},
            {"item_id": "EV16_D8_DIAGNOSTIC_SEPARATE_VOTING_SLOT", "status": "BLOCKED_DIAGNOSTIC_ONLY_NO_EXTRA_SLOT",
             "detail": "D1.2 §5 D8_entry >= 1.5 AP/pi & Q80 diagnostic never consumes a voting slot; m_U = 6 unchanged."},
        ],
        "historical_incident_footnote": im["historical_incident_footnote"],
        "upstream_work_order_dependencies": upstream,
        "reproduction_snapshot": repro,
        "ledger_contract": {
            "path": "runs/evolution_ledger.jsonl",
            "pre_cp3_lines": ec.LEDGER_PRE_CP3_LINES,
            "pre_cp3_bytes": ec.LEDGER_PRE_CP3_BYTES,
            "pre_cp3_sha256": ec.LEDGER_PRE_CP3_SHA256,
            "pre_3c_lines": ec.LEDGER_PRE_3C_LINES,
            "pre_3c_bytes": ec.LEDGER_PRE_3C_BYTES,
            "pre_3c_sha256": ec.LEDGER_PRE_3C_SHA256,
            "lines_320_329_sha256": ec.LEDGER_3A_3B_LINES_320_329_SHA256,
            "first_trial_id": ec.FIRST_TRIAL_ID,
            "authorized_kinds": ["EV16_PRE_REGISTERED", "EV16_FINAL_RESULT"],
        },
        "ceiling_self_report": {"next_authority": "NEXT_NONE", "promotion_beyond_family_review": "BLOCKED"},
    }
    _wjson(SANDBOX_DIR / "PROTOCOL.json", protocol)

    prot = capture_protected(REPO_ROOT, stage="BEFORE_EXECUTION")
    _wjson(SANDBOX_DIR / "PROTECTED_BEFORE.json", prot)

    # Initialize CHANGELOG.md upfront (ADV-RT-U20-05)
    (SANDBOX_DIR / "CHANGELOG.md").write_text(
        "# Changelog (`work/evo_pkg04_ev16_shock_v1/`)\n\n"
        "Per `ADV-RT-U20-05`, all upfront hardenings and any post-P0/P1 code modifications are logged chronologically.\n\n"
        "## Upfront Hardenings (Before First Data Read)\n\n"
        "- **H-01 (`core_v2/guards.py`)**: Copied `pkg03` hardened `core_v2` (`ADV-CP2-GEM-01`, `ADV-RT-U20-02/03`) and updated `SANDBOX_REL_DEFAULT = 'work/evo_pkg04_ev16_shock_v1'`.\n"
        "- **H-02 (`ADV-RT-PKG03-02` in `verify_ev16.py`)**: Exact `tr['total_events'] == int(exp['trace_total_events'])` assertion (`TRACE_TOTAL_EVENTS_MISMATCH`) + dedicated tamper case deleting 5 trailing benign trace lines.\n"
        "- **H-03 (`ADV-RT-PKG03-03` in `ev16_p1_engine.py` / `run_p0_ev16.py`)**: `>= 64` bisection rounds per iteration + `128`-round confirmation for `P1_delta` & `P1_2delta` gamma calibration.\n"
        "- **H-04 (`ADV-CP2-GEM-02` in `verify_ev16.py`)**: Recursive `status.startswith('BLOCKED_')` assertion across every `blocked_*` list in `PROTOCOL.json`, `INPUT_MANIFEST.json`, and `p0_blind_precheck.json`.\n"
        "- **H-05 (`protected_snapshot.py`)**: Added full `work/evo_pkg03_ev10_11_12_v1/**` tree alongside `U20`, `core_v1`, and `AGENTS.md` to `PROTECTED_BEFORE.json` / `PROTECTED_AFTER.json`.\n",
        encoding="utf-8",
    )

    print(json.dumps({
        "status": "PREREGISTERED_OK",
        "protocol_sha256": _sha(SANDBOX_DIR / "PROTOCOL.json"),
        "input_manifest_sha256": im_sha,
        "protected_files": prot["protected_file_count"],
        "core_v1_frozen_ok": prot["core_v1_frozen_sha256_verified_count"],
    }, indent=2))


if __name__ == "__main__":
    main()
