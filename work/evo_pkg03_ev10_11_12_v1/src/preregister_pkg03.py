"""Pre-registration (pure Python 3.9.6 stdlib) for LC5-EVO-D1.2 / CP-3 / Container 3B / Package 03.

Writes, BEFORE any market-data read:
  INPUT_MANIFEST.json, PROTOCOL.json, evidence/family_manifest.json, PROTECTED_BEFORE.json.
Re-running after the first data read is refused (the files are frozen; changes need CHANGELOG + new run).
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

import pkg03_core as pc  # noqa: E402
from protected_snapshot import capture_protected, locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
U20 = REPO_ROOT / pc.U20_REL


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
    u20_pr = json.loads((U20 / "PROTOCOL.json").read_text(encoding="utf-8"))

    # ---- verify sealed upstream anchors byte-exact ----
    anchors = {
        "u20_mother_pool_parquet": (pc.U20_REL + "/d_only_local/u20_mother_pool.parquet", pc.U20_MOTHER_POOL_SHA256),
        "u20_blinded_train_y_parquet": (pc.U20_REL + "/d_only_local/u20_features_and_train_y.parquet", pc.U20_BLINDED_TRAIN_Y_SHA256),
        "u20_outer_forecasts_parquet": (pc.U20_REL + "/d_only_local/u20_outer_forecasts.parquet", pc.U20_OUTER_FORECASTS_SHA256),
    }
    anchor_out: Dict[str, Any] = {}
    for k, (rel, exp) in anchors.items():
        a = _art(rel)
        if a["sha256"] != exp:
            raise SystemExit("Upstream anchor SHA mismatch: " + rel)
        anchor_out[k] = a
    for rel in ("evidence/u20_baseline_anchor.json", "PROTOCOL.json", "INPUT_MANIFEST.json", "ARTIFACT_MANIFEST.json",
                "U20_REVIEW.zip", "evidence/family_manifest.json", "evidence/p2_u20_scores.json",
                "evidence/forecasts_manifest.json", "INDEPENDENT_REVIEW_LOCAL.md", "REDTEAM_PRIOR_SEAL.json"):
        anchor_out[rel.replace("/", "__")] = _art(pc.U20_REL + "/" + rel)
    anchor_json = json.loads((U20 / "evidence/u20_baseline_anchor.json").read_text(encoding="utf-8"))
    assert anchor_json["family_m_U"] == 6 and anchor_json["active_ovr_classes"] == [0, 1]
    assert anchor_json["outer_scorable_endpoints"] == pc.U20_OUTER_FORECAST_ROWS

    ledger = (REPO_ROOT / "runs/evolution_ledger.jsonl").read_bytes()
    assert hashlib.sha256(ledger[: pc.LEDGER_PRE_CP3_BYTES]).hexdigest() == pc.LEDGER_PRE_CP3_SHA256
    assert len(ledger) == pc.LEDGER_PRE_3B_BYTES and hashlib.sha256(ledger).hexdigest() == pc.LEDGER_PRE_3B_SHA256

    upstream = dict(u20_pr["upstream_work_order_dependencies"])
    upstream["3A_U20_MOTHER_BASELINE"] = {
        "status": "U20_MOTHER_ANCHOR_COMPLETE_PENDING_REVIEW + PASS_LOCAL_REDTEAM (redteam-u20, ADV-RT-U20-01..08)",
        "git_base_sha": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "ledger_trial_ids": [411, 412],
        "ledger_lines_320_321_sha256": pc.LEDGER_3A_LINES_320_321_SHA256,
        "artifacts": anchor_out,
    }
    upstream["chain_summary"] = {
        "01c_EV01_commit": "df29943beeeaf802469b59fcaa1273bd23842a56",
        "02a_EV02_and_02b_EV03_commit": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "baseline_contract_anchor_head": "ac93aefb6fe14dd1941b3144b2221b010fc1f209",
        "3A_U20_sealed_uncommitted_dir": pc.U20_REL,
    }

    repro = {
        "build_compute_python": {
            "executable": "./.venv/bin/python3 -B", "version": "3.12.10",
            "key_libraries": {"numpy": "2.5.4", "pandas": "2.3.3", "pyarrow": "25.0.1", "scipy": "1.18.1"},
            "max_workers": 4, "omp_num_threads": 1, "openblas_num_threads": 1,
        },
        "offline_replay_python": {"executable": "/usr/bin/python3 -B -W error::ResourceWarning", "version": "3.9.6",
                                  "stdlib_only": True, "third_party_dependencies": []},
        "fixed_random_seeds": {"seed_root": pc.SEED_ROOT, "p1_calibration_n_rounds": pc.P1_N_ROUNDS,
                               "p2_paired_block_bootstrap_b": pc.P2_BOOTSTRAP_B, "wilson_z_95": 1.95996398454,
                               "ev10_shuffle_seed": pc.SEED_ROOT + 1010, "ev12_seed": pc.SEED_ROOT + 1212},
        "exact_offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_pkg03.py verify --bundle-dir .",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_pkg03.py tamper-test --bundle-dir . --tmp-dir /tmp/pkg03_tamper_replay",
            "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only",
        ],
    }

    im = {
        "schema_version": "PKG03_INPUT_MANIFEST_V1",
        "protocol_id": "LC5-EVO-D1.2-CP3-3B-PKG03-EV10-EV11-EV12-V1",
        "registered_at_utc": now,
        "registered_before_first_data_read": True,
        "authorized_symbols_d10": list(u20_im["authorized_symbols_d10"]),
        "forbidden_symbols_t5": list(u20_im["forbidden_symbols_t5"]),
        "d_cutoff_shanghai_exclusive": pc.D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "d10_primary_60m_source_contract_parquets": u20_im["d10_primary_60m_source_contract_parquets"],
        "d10_causal_subbar_contract_parquets": u20_im["d10_causal_subbar_contract_parquets"],
        "whitelisted_parquet_rel_paths": u20_im["whitelisted_parquet_rel_paths"],
        "total_unique_whitelisted_parquets": len(u20_im["whitelisted_parquet_rel_paths"]),
        "whitelisted_readonly_upstream_rel_paths": sorted([v[0] for v in anchors.values()]),
        "historical_incident_footnote": {"incident_id": "INC-E01-S2-01", "symbol": "DCE.p",
                                         "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
                                         "new_post_2023_exposure": 0},
        "upstream_work_order_dependencies": upstream,
        "reproduction_snapshot": repro,
    }
    _wjson(SANDBOX_DIR / "INPUT_MANIFEST.json", im)
    im_sha = _sha(SANDBOX_DIR / "INPUT_MANIFEST.json")

    family = json.loads((U20 / "evidence/family_manifest.json").read_text(encoding="utf-8"))
    for s in family["voting_slots"]:
        if s["card"] in ("EV10", "EV11", "SEC10_3"):
            s["status"] = "PRE_REGISTERED_3B_PENDING_P1"
        if s["card"] in ("EV14", "EV13"):
            s["p_value_for_holm"] = 1.0
            s["p_value_status"] = "NOT_RUN_P_EQUALS_1"
        if s["card"] == "EV16":
            s["p_value_for_holm"] = 1.0
            s["p_value_status"] = "PENDING_3C_PLACEHOLDER_P_EQUALS_1"
    for e in family["non_voting_entries"]:
        if e["card"] == "EV12":
            e["status"] = "PRE_REGISTERED_3B_KNOWLEDGE_ONLY"
        if e["card"] == "U20":
            e["status"] = "SEALED_3A_ANCHOR"
    family["schema_version"] = "LC5_EVO_D1_2_FAMILY_MANIFEST_V1_PKG03"
    family["m_U"] = 6
    family["pkg03_registered_at_utc"] = now
    family["upstream_family_manifest_sha256"] = anchor_out["evidence__family_manifest.json"]["sha256"]
    family["holm_partial_table"] = {"EV10": "PENDING", "EV11": "PENDING", "EV14": 1.0, "EV16": "PENDING_3C(p=1 placeholder)",
                                    "EV13": 1.0, "SEC10_3": "PENDING_OR_DEFERRED_BUDGET(p=1)"}
    fam_core = {k: v for k, v in family.items() if k != "family_manifest_content_sha256"}
    family["family_manifest_content_sha256"] = pc.canonical_hash(fam_core)
    _wjson(SANDBOX_DIR / "evidence" / "family_manifest.json", family)

    base_B = ["V1 (U20 verbatim: 10 symbol + 4 session one-hots, b, mask_atr240, q, b^2, q^2, b*q, log_atr24_atr60, disp_1/4/16, abs_disp_16)",
              "U1 extras (signed_body, signed_open_gap, signed_wick_asym, bar_range_atr, signed_pos20, path_eff_16, mean_range_16_atr, mask_zero_range20, mask_zero_path16)",
              "endpoint-32 block (ep32_tot_disp, ep32_range, ep32_path, ep32_mask_missing)"]
    protocol = {
        "schema_version": "LC5_EVO_D1_2_CP3_3B_PKG03_PROTOCOL_V1",
        "protocol_id": im["protocol_id"],
        "checkpoint": "CP-3",
        "work_order": "CP-3 / Container 3B / Package 03 (EV10, EV11, EV12, SEC10_3)",
        "registered_at_utc": now,
        "registered_before_first_data_read": True,
        "exclusive_sandbox_dir": pc.SANDBOX_REL,
        "input_manifest_sha256": im_sha,
        "family_manifest_ref": {"path": "evidence/family_manifest.json", "m_U": 6,
                                "sha256": _sha(SANDBOX_DIR / "evidence" / "family_manifest.json")},
        "strict_card_order": ["EV10", "EV11", "EV12", "SEC10_3"],
        "candidate_feature_hygiene_ADV_RT_U20_01": {
            "candidate_delta_blocks_clock_symbol_onehots": 0,
            "rule": "Every candidate delta block (EV10/EV11/EV12/SEC10_3) is pure-OHLC bar-order, causal <= t, mirror-symmetric (s -> -s), normalised by A=ATR60(t) (EV11 grammar bars by their own causal ATR60(j)), explicit missing masks.",
            "primary_pairing": "against frozen U20 V1 verbatim (contains 14 unsigned one-hots, disclosed)",
            "mandatory_sensitivity": "V1_no_clock = V1 minus ALL 14 unsigned one-hots (10 symbol + 4 session); reported for EV10 and EV11 next to the verbatim pairing",
        },
        "common_baseline_B": base_B,
        "cards": {
            "EV10": {
                "slot": "U_SLOT_01_EV10", "gate": "G1", "target": "y_clean_adv (H32 CLEAN_ADVANCE first; other 3 complete outcomes non-positive; right-censored excluded)",
                "features": {
                    "segments": "past 32 same-contract 60m bars, 4 consecutive 8-bar segments old->new from C_{t-32}: (s*dC, maxH-minL, sum|dC|)/A; missing-32 mask (fallback to B)",
                    "micro5m_ordered_B1": list(pc.EV10_MICRO_ORDERED_COLS),
                    "micro5m_unordered_B0": list(pc.EV10_MICRO_UNORDERED_COLS),
                    "micro5m_causality": "sub_open_ts >= bar_open_ts AND sub_close_ts <= bar_close_ts (bar t only); CZCE.OI701 15m fallback inherited and counted",
                },
                "arms": {
                    "B": "common baseline only (endpoint-only ablation)",
                    "B0": "B + lexicographically sorted (disp, range, path) multiset of the 4 triples + 4 permutation-invariant 5m columns (16 cols)",
                    "B1": "B + ordered 4 triples + 4 ordered 5m micro columns (16 cols; same dimensionality and C grid as B0)",
                    "B1_60m_order_only": "B + ordered 4 triples (12 cols)",
                    "B0_60m_sorted_only": "B + sorted 4 triples (12 cols) - pair for B1_60m_order_only",
                    "B1_shuffled": "B + per-window fixed-seed (seed_root+1010, keyed by row_uid//2 so both sides share the permutation) shuffled triples + ordered 5m (negative control)",
                    "B1_last_seg_only": "B + most recent segment triple + ordered 5m",
                    "V1_no_clock variants": "B0_nc / B1_nc = B0 / B1 with V1 minus 14 one-hots",
                },
                "primary_comparison": "B1 vs B0",
                "slot_p_value": "intersection-union: p_slot = max(p(B1 vs B0), p(B1 vs B1_shuffled)) (centered paired block bootstrap B=20,000, conservative max over block_32 / symbol_x_30d / sync_30d)",
                "gate": {"delta_auc_min": pc.G1_DELTA, "bonferroni_m6_one_sided_95_lb_gt": 0.0, "holm_m_U": 6,
                         "beats_shuffled": "delta(B1-B1_shuffled) >= 0 with Bonferroni LB > 0",
                         "brier_non_worsening": "mean_4yr Brier(B1) <= Brier(B0)", "years_same_direction_min": 3,
                         "loso_retention_min": pc.LOSO_RETENTION_MIN,
                         "loso_definition": "leave-one-symbol-out on the scored outer forecasts (no refit): min over 10 symbols of delta_without_symbol / delta_full >= 0.60",
                         "ambiguous_same_bar_non_flip": "sign(delta AUC) unchanged when target = y_clean_adv_ambig_up"},
                "t01_synthetic": "B0 candidate block bit-identical and B1 changes after swapping the first two 8-bar segments (D1.2 §8.2 T01); full-row diff over all B columns disclosed",
            },
            "EV11": {
                "slot": "U_SLOT_02_EV11", "gate": "G2", "target": "y_fp_4state (4 columns kept; active OVR classes [0,1]; rare [2,3] disclosed per SUBBRANCH_05)",
                "features": {
                    "shape_B_pace": list(pc.EV11_SHAPE_COLS),
                    "pace_challenger": list(pc.EV11_PACE_COLS),
                    "grammar_challenger": list(pc.EV11_GRAMMAR_COLS) + ["gr_mask_missing"],
                    "grammar_alphabet": "s-relative direction(down/flat/up by |dC|/ATR60(j) train-fold 1/3 quantile) x shape(doji<q0.20 body frac | strong>=q0.60 | tail_with_s | tail_against_s) x range bin (range/ATR60(j) train-fold tertiles) = 36 symbols",
                    "grammar_fit": "thresholds + smoothed (alpha=0.5) 1st/2nd-order transition tables refitted inside EVERY training fold (cutoff = fold start; outer v and inner iv), pooled over both sides (mirror symmetric)",
                },
                "arms": {"V1": "U20 V1 verbatim", "B_pace": "B + shape (7 cols)", "challenger": "B_pace + pace(3) + grammar(7)",
                         "pace_only": "B_pace + pace(3)", "grammar_only": "B_pace + grammar(7)",
                         "V1_no_clock variants": "B_pace_nc / challenger_nc"},
                "primary_comparison": "challenger vs B_pace",
                "slot_p_value": "intersection-union: p_slot = max over {vs B_pace, vs V1} of max(p_macro, p_brier_skill)",
                "gate": {"delta_macro_ovr_auc_min": pc.G2_DELTA_AUC, "brier_skill_min": pc.G2_DELTA_BS,
                         "min_active_class_delta_auc_floor": pc.G2_MIN_CLS_FLOOR, "bonferroni_m6_lb_gt": 0.0, "holm_m_U": 6},
                "head_to_head": "EV10 (continuous, B1 G2 refit) vs EV11 (discrete grammar challenger) on identical outer endpoints (descriptive)",
            },
            "EV12": {
                "role": "KNOWLEDGE_ONLY", "voting_slots": 0,
                "inputs": "train-fold-only 2-scale causal 32-bar (4x8) + 128-bar (4x32) EV10 triples (24 dims) + missing-128 fallback (128 block zeroed, mask kept)",
                "standardisation": "train-fold median / IQR", "distance": "L1", "algorithm": "k-medoids (alternating, k-medoids++ init, seed_root+1212)",
                "k_grid": [2, 4, 8], "subsample": "deterministic hash(row_uid) subsample of train points, rate fixed in P0 (target <= 3000 points), never outcome-based",
                "stability": "100 natural-block (block_32) bootstrap resamples; median shared-point ARI vs full-subsample solution; pick highest median ARI >= 0.60, tie -> smaller k; else NO_STABLE_FAMILY_FALLBACK_CONTINUOUS",
                "assignment": "nearest medoid; unknown=True above train in-family 95th percentile distance",
                "deliverables": ["family_cards", "reverse_census", "forward_probs", "counterexamples"],
            },
            "SEC10_3": {"slot": "U_SLOT_06_SEC10_3", "gate": "G1",
                        "pruning_rule": "After EV10+EV11+EV12: if > 60% of builder budget used or < 25% remaining for a full P0->P1(N=2000)->P2(B=20000)+RedTeam, mark DEFERRED_BUDGET with p = 1.0 and m_U = 6 unchanged",
                        "design_if_run": "D1.2 §10.3: h in {8,32,128,512} x (v,a,w,q,d) = 20 main effects + 6 zero-gated adjacent-scale interactions; arms short(EV10)/equal_history/joint + joint_mismatched negative control; intersection-union"},
        },
        "three_stage_lock_contract": {
            "P0": "Blind (<= 2019 Y only, physically blinded U20 train-Y file): reconciliation vs U20, prefix tamper 0.0, mirror symmetry, T01, residual ICC, EV12 subsample rate, 5-round smoke, 1% timing x 1.25",
            "P1": "Control-N3_v3 N=2,000, seed_root=20261216; EV10 G1: v3A, v3B, N0..N4, N2_step, P1(delta=+0.015), P1(2delta=+0.030), P2_neg; EV11 G2 coherent synthetic OHLC path generator: N0..N4, N2_step, P1(delta), P1(2delta), P2_neg. FP 0..126 PASS / 127..173 HOLD / >=174 FAIL; power >= 1,636 PASS / 1,565..1,635 HOLD / <= 1,564 FAIL",
            "P2": "ONLY if P1 == CALIBRATION_PASS: append PRE_REGISTERED, walk-forward 2020..2023 (inner 2018..v-1, H32+4 purge, whole-cluster block_32), seal forecasts SHA-256, isolated read-only scorer ONCE with B = 20,000 paired block bootstrap (block_32 / symbol_x_30d / sync_30d), append FINAL_RESULT",
        },
        "mother_baselines_contract": u20_pr["mother_baselines_contract"],
        "clock_cutoff_contract": u20_pr["clock_cutoff_contract"],
        "unified_h32_target_contract": u20_pr["unified_h32_target_contract"],
        "budget_contract": {"container_id": "3B", "tier": "L", "container_total_wall_minutes": 720.0, "container_total_core_hours": 72.0,
                            "local_cap_wall_minutes": 540.0, "local_cap_core_hours": 54.0,
                            "builder_target_wall_minutes": 380.0, "builder_target_core_hours": 38.0,
                            "redteam_reserve_wall_minutes_min": 160.0, "cloud_gemini_min_reserve_pct": 25.0,
                            "max_worker_processes": 4, "peak_ram_gb_cap": 4.0, "max_review_zip_mb": 5.0,
                            "assignment_started_at_utc": "2026-12-18T07:07:43Z"},
        "blocked_out_of_scope_and_locked_domains": u20_pr["blocked_out_of_scope_and_locked_domains"] + [
            {"item_id": "OOT_2025_VAULT_2026_PKG03", "status": "BLOCKED_HARD_CUTOFF_LT_1704067200_AND_NO_ZPJ_RELEASE",
             "detail": "Package 03 reads only < 1704067200 single-contract parquets and the sealed U20 pool."},
            {"item_id": "EV12_FAMILY_TO_FILTER_PROMOTION", "status": "BLOCKED_KNOWLEDGE_ONLY_ZERO_VOTING_SLOTS",
             "detail": "EV12 prototypes and explanations may never become filters or new rules."},
            {"item_id": "X20_G3_HANDOFF", "status": "BLOCKED_NOT_SIGNED_IN_CP3",
             "detail": "No X20 / G3 / action-layer handoff from Package 03 without a separate signature."},
        ],
        "historical_incident_footnote": im["historical_incident_footnote"],
        "upstream_work_order_dependencies": upstream,
        "reproduction_snapshot": repro,
        "ledger_contract": {"path": "runs/evolution_ledger.jsonl", "pre_cp3_lines": pc.LEDGER_PRE_CP3_LINES,
                            "pre_cp3_bytes": pc.LEDGER_PRE_CP3_BYTES, "pre_cp3_sha256": pc.LEDGER_PRE_CP3_SHA256,
                            "pre_3b_lines": pc.LEDGER_PRE_3B_LINES, "pre_3b_bytes": pc.LEDGER_PRE_3B_BYTES,
                            "pre_3b_sha256": pc.LEDGER_PRE_3B_SHA256, "lines_320_321_sha256": pc.LEDGER_3A_LINES_320_321_SHA256,
                            "first_trial_id": pc.FIRST_TRIAL_ID, "authorized_kinds": ["PRE_REGISTERED", "FINAL_RESULT"]},
        "ceiling_self_report": {"next_authority": "NEXT_NONE", "promotion_beyond_family_review": "BLOCKED"},
    }
    _wjson(SANDBOX_DIR / "PROTOCOL.json", protocol)

    prot = capture_protected(REPO_ROOT, stage="BEFORE_EXECUTION")
    _wjson(SANDBOX_DIR / "PROTECTED_BEFORE.json", prot)
    print(json.dumps({"status": "PREREGISTERED_OK", "protocol_sha256": _sha(SANDBOX_DIR / "PROTOCOL.json"),
                      "input_manifest_sha256": im_sha, "protected_files": prot["protected_file_count"]}, indent=2))


if __name__ == "__main__":
    main()
