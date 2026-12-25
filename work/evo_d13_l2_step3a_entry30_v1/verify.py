#!/usr/bin/env python3
"""Pure Python 3.9+ stdlib offline bottom-up public verifier (V01-V16) & 20-vector
full re-render + re-sign + re-zip adversarial tamper suite for D13-L2-STEP3A-ENTRY30-01 V1.0 (§14).

Zero third-party imports (NO numpy/scipy/pyarrow). Runs identically in repo tree or isolated /tmp cleanrooms.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

_CARD_ROOT = Path(__file__).resolve().parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.bundle import (
    build_artifact_manifest,
    expected_manifest_relpaths,
    scan_public_bytes,
    verify_zip_bytes_strict,
    write_manifest_and_review_zip,
)
from src.canonical import canonical_bytes, canonical_loads, canonical_sha256, is_strict_int, sha256_file, write_canonical_json
from src.constants import (
    ALL_SYNC_SCHEMES,
    AMBIGUITY_VIEWS,
    BASE30_INPUT_MANIFEST_SHA256,
    BOOTSTRAP_B,
    BRANCH_NAME,
    BUDGET_CAPS,
    CANDIDATE_SLOTS,
    E08_CORE_V1_FROZEN_FILES,
    EVIDENCE_PUBLIC_FILES,
    EXPECTED_SIX_FOLD_ANCHORS,
    FOUR_COMP_NAMES,
    FROZEN_UPSTREAM_STATUS,
    GOVERNANCE_D13_SHA,
    INNER_BAR12_DIFF_MAX_ALLOWED,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_MAX_TRIAL_ID,
    LEDGER_FROZEN_SHA256,
    MANDATORY_CHECK_IDS,
    MANDATORY_TAIL_LOCK,
    MODEL_ARM_NAMES,
    NOW_MD_BYTES,
    NOW_MD_LINES,
    NOW_MD_SHA256,
    OUTCOME_STATES,
    OUTER_VAL_YEARS,
    PRIMARY_SYNC,
    REQUIRED_PARENT_SHA,
    RESEARCH_SCOPE,
    RESERVED_LEDGER_TRIAL_IDS,
    SCIENTIFIC_TRIAL_UID,
    SEED_NAMESPACE,
    STATIC_CONTRACT_FILES,
    UPSTREAM_AGE4_ALL_EVENTS,
    UPSTREAM_BASE30_PARQUETS,
    UPSTREAM_BASE30_SHA,
    UPSTREAM_CAL30_V1_SHA,
    UPSTREAM_CAL30_V2_SHA,
    UPSTREAM_CAL30_V3_SHA,
    UPSTREAM_CLOSEOUT_SHA,
    UPSTREAM_FILE_ANCHORS,
    UPSTREAM_OUTER_AGE4_RAW,
    UPSTREAM_OUTER_H12_CLEAN,
    UPSTREAM_OUTER_H8_CLEAN,
    UPSTREAM_OUTER_UNIQUE_WAVES,
    UPSTREAM_POOL30_PARQUETS,
    UPSTREAM_POOL30_SHA,
    UPSTREAM_V3_FORMAL_CELLS,
    UPSTREAM_V3_FORMAL_REPLICATES,
    VALID_ENGINEERING_VERDICTS,
    VALID_SCIENTIFIC_VERDICTS,
    VERSION,
    WORK_ORDER_ID,
    build_scope_dict,
    build_static_contracts,
    compute_protocol_hash,
)
from src.gates import (
    build_nb_l3_cal30_03_01_mirror_registry,
    evaluate_all_8_gates_for_sync,
    evaluate_base_rate_interpretation,
    evaluate_g0_support,
    evaluate_g6_within_from_strata,
    evaluate_g7_loso_from_drops,
    evaluate_reversal_holds_and_terminal_verdict,
)
from src.render import render_report_markdown


def _req(cond: bool, code: str) -> None:
    if not cond:
        raise ValueError(code)


def _close(a: float, b: float, tol: float = 1e-9) -> bool:
    return abs(float(a) - float(b)) <= tol


def _struct_eq(a: Any, b: Any, tol: float = 1e-10) -> bool:
    """Strict structural equality: exact on bool/int/str/None/keys/lengths, tol ONLY on float (1e-12 ULP safe across Py3.9/3.12)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, float):
        return abs(a - b) <= tol
    if isinstance(a, dict):
        if set(a.keys()) != set(b.keys()):
            return False
        return all(_struct_eq(a[k], b[k], tol) for k in a)
    if isinstance(a, list):
        if len(a) != len(b):
            return False
        return all(_struct_eq(x, y, tol) for x, y in zip(a, b))
    return a == b


def verify_public_tree(card_root: Path, *, allow_pending_tamper: bool = False) -> Dict[str, Any]:
    root = Path(card_root).resolve()

    # V01: Exact manifest, ZIP integrity, and byte safety scan
    m_path = root / "ARTIFACT_MANIFEST.json"
    _req(m_path.is_file(), "V01_MISSING_ARTIFACT_MANIFEST")
    manifest = canonical_loads(m_path.read_bytes())
    rebuilt = build_artifact_manifest(root)
    _req(manifest == rebuilt, "V01_ARTIFACT_MANIFEST_MISMATCH_VS_DISK")
    _req(int(manifest["file_count"]) == len(expected_manifest_relpaths()), "V01_MANIFEST_FILE_COUNT_MISMATCH")

    zip_path = root / f"{WORK_ORDER_ID}_REVIEW.zip"
    if zip_path.is_file():
        verify_zip_bytes_strict(zip_path.read_bytes(), expected_manifest=manifest, card_root=root)

    # V02: Exact canonical byte equality of all 7 static contracts & SCOPE.json
    expected_contracts = build_static_contracts()
    expected_proto = compute_protocol_hash()
    for rel in STATIC_CONTRACT_FILES:
        raw_c = (root / rel).read_bytes()
        _req(raw_c == canonical_bytes(expected_contracts[rel]), f"V02_CONTRACT_MUTATED:{rel}")

    raw_scope = (root / "SCOPE.json").read_bytes()
    expected_scope = build_scope_dict(expected_proto)
    _req(raw_scope == canonical_bytes(expected_scope), "V02_SCOPE_JSON_MISMATCH")
    scope = canonical_loads(raw_scope)

    # Load all 35 public evidence JSONs (with strict duplicate-key & non-finite rejection!)
    ev: Dict[str, Dict[str, Any]] = {}
    for rel in EVIDENCE_PUBLIC_FILES:
        p = root / rel
        _req(p.is_file(), f"MISSING_EVIDENCE:{rel}")
        ev[p.stem] = canonical_loads(p.read_bytes())

    sa = ev["stage_a_closeout"]
    up = ev["upstream_binding"]
    par = ev["engine_parity"]
    fc = ev["fold_capacity"]
    h12 = ev["h12_maturity_audit"]
    psc = ev["prediction_seal_chain"]
    exp = ev["exposure_summary"]
    rcpt = ev["scientific_trial_receipt"]
    lc = ev["label_conservation"]
    ch = ev["child_ordering_summary"]
    g0 = ev["g0_support"]
    auc = ev["auc_by_fold"]
    ceff = ev["comparison_effects"]
    cl = ev["cluster_inference"]
    iut = ev["iut_holm"]
    wf = ev["gate_waterfall"]
    wth = ev["within_stratum"]
    lso = ev["loso"]
    lb = ev["long_block_sensitivity"]
    amb = ev["ambiguity_sensitivity"]
    ih12 = ev["inner_h12_strict_check"]
    cal = ev["calibration_diagnostic"]
    alm = ev["alarm_budget_diagnostic"]
    ign = ev["ignition_time_diagnostic"]
    mae = ev["initial_mae_diagnostic"]
    dis = ev["ordered_disagreement"]
    bri = ev["base_rate_interpretation"]
    nb = ev["nb_l3_cal30_03_01_closeout"]
    ce = ev["counterexamples"]
    res = ev["resource_usage"]
    prot = ev["protected_snapshot"]
    tt = ev["tamper_test_summary"]
    chks = ev["checks"]
    aud = ev["audit"]
    summary = ev["summary"]

    # V03: Stage A closeout exact match between contract/STAGE_A_CLOSEOUT.json & evidence/stage_a_closeout.json
    sa_contract_raw = (root / "contract/STAGE_A_CLOSEOUT.json").read_bytes()
    sa_evidence_raw = (root / "evidence/stage_a_closeout.json").read_bytes()
    _req(sa_contract_raw == sa_evidence_raw, "V03_STAGE_A_CONTRACT_VS_EVIDENCE_MISMATCH")
    _req(sa["protocol_hash"] == expected_proto, "V03_STAGE_A_PROTO_MISMATCH")
    _req(sa["real_y_exposed_in_stage_a"] is False and int(sa["real_y_count_in_stage_a"]) == 0, "V03_STAGE_A_REAL_Y_BREACH")
    _req(int(sa["scientific_tickets_consumed_in_stage_a"]) == 0, "V03_STAGE_A_TICKET_BREACH")
    _req(sa["stage_a_verdict"] == "STAGE_A_ZERO_Y_PASS" and sa["all_six_gates_passed"] is True, "V03_STAGE_A_NOT_PASS")
    _req(all(bool(v) for v in sa["gates"].values()) and len(sa["gates"]) == 6, "V03_STAGE_A_GATE_FALSE")
    _req(sa["seed_zero_collision_verified"] is True, "V03_STAGE_A_SEED_COLLISION")
    _req(int(sa["guard_sentinels_blocked"]) == int(sa["guard_sentinels_tested"]) and int(sa["guard_sentinels_tested"]) >= 6, "V03_STAGE_A_SENTINELS")

    # V04: Upstream binding (Git, ledger 345/max436, NOW.md, e08 core 11/11, 20 Parquets, upstream verdicts)
    _req(up["branch"] == BRANCH_NAME and up["required_parent_sha"] == REQUIRED_PARENT_SHA and up["head_sha_at_run"] == REQUIRED_PARENT_SHA, "V04_GIT_MISMATCH")
    _req(up["upstream_status_verified"] == FROZEN_UPSTREAM_STATUS, "V04_UPSTREAM_STATUS_MUTATED")
    _req(up["upstream_file_hashes"] == UPSTREAM_FILE_ANCHORS, "V04_UPSTREAM_FILES_MISMATCH")
    _req(int(up["frozen_main_ledger_lines"]) == LEDGER_FROZEN_LINES and int(up["frozen_main_ledger_max_trial_id"]) == LEDGER_FROZEN_MAX_TRIAL_ID, "V04_LEDGER_MISMATCH")
    _req(up["frozen_main_ledger_sha256"] == LEDGER_FROZEN_SHA256, "V04_LEDGER_SHA_MISMATCH")
    _req(int(up["now_md_lines"]) == NOW_MD_LINES and int(up["now_md_bytes"]) == NOW_MD_BYTES and up["now_md_sha256"] == NOW_MD_SHA256, "V04_NOW_MD_MISMATCH")
    _req(up["e08_core_v1_hashes"] == E08_CORE_V1_FROZEN_FILES and int(up["e08_core_v1_files_verified_count"]) == 11, "V04_E08_CORE_MISMATCH")
    _req(up["base30_input_manifest_sha256"] == BASE30_INPUT_MANIFEST_SHA256, "V04_BASE30_IM_MISMATCH")
    _req(int(up["upstream_v3_total_formal_cells"]) == UPSTREAM_V3_FORMAL_CELLS and int(up["upstream_v3_total_formal_replicates"]) == UPSTREAM_V3_FORMAL_REPLICATES, "V04_V3_CELLS_REPS_MISMATCH")
    _req(int(up["pool30_tables_count"]) == 10 and int(up["base30_tables_count"]) == 10 and up["all_verified"] is True, "V04_PARQUET_COUNTS")
    for tn, sp in UPSTREAM_POOL30_PARQUETS.items():
        got = up["pool30_tables"][tn]
        _req(got["physical_file_sha256"] == sp["physical_file_sha256"] and got["canonical_sha256"] == sp["canonical_sha256"], f"V04_POOL30_HASH:{tn}")
    for tn, sp in UPSTREAM_BASE30_PARQUETS.items():
        got = up["base30_tables"][tn]
        _req(got["physical_file_sha256"] == sp["physical_file_sha256"] and got["canonical_sha256"] == sp["canonical_sha256"], f"V04_BASE30_HASH:{tn}")

    # V05: Fold capacity, H12 audit, Engine parity, Counterexamples
    _req(int(fc["l4_common_age4_total"]) == UPSTREAM_AGE4_ALL_EVENTS and int(fc["outer_age4_raw"]) == UPSTREAM_OUTER_AGE4_RAW, "V05_FC_COUNTS")
    _req(int(fc["outer_h8_clean"]) == UPSTREAM_OUTER_H8_CLEAN and int(fc["outer_h12_clean"]) == UPSTREAM_OUTER_H12_CLEAN, "V05_FC_H8_H12")
    _req(int(fc["outer_fold_wave_sum"]) == UPSTREAM_OUTER_UNIQUE_WAVES and fc["all_anchors_matched"] is True, "V05_FC_WAVES")
    for fk, exp_a in EXPECTED_SIX_FOLD_ANCHORS.items():
        got_f = fc["by_val_year"][fk]
        for k in ("train_n", "val_n", "val_unique_waves", "val_sym_5d_G", "val_sync_5d_G"):
            _req(int(got_f[k]) == int(exp_a[k]), f"V05_SIX_PREFIX_MISMATCH:{fk}:{k}")
    _req(int(h12["ohlc_columns_read_in_stage_a"]) == 0 and int(h12["base30_join_mismatches"]) == 0, "V05_H12_OHLC_OR_JOIN")
    _req(int(h12["outer_val_h12_bar_mismatch_count"]) == 0 and int(h12["outer_train_to_val_h12_bar_leak_count"]) == 0, "V05_H12_OUTER_LEAK")
    _req(int(h12["cross_fold_wave_leak_count"]) == 0 and int(h12["cross_contract_stitching_count"]) == 0, "V05_H12_WAVE_OR_CONTRACT")
    _req(h12["inner_all_bar12_strictly_lt_2020"] is True and int(h12["inner_wallclock_vs_bar12_diff_count"]) <= INNER_BAR12_DIFF_MAX_ALLOWED and h12["passed"] is True, "V05_H12_INNER_FAIL")
    _req(par["passed"] is True and int(par["real_y_used"]) == 0 and float(par["max_abs_diff_overall"]) <= 1e-12 and int(par["total_discrete_diffs"]) == 0 and par["platt_fallback_branch_covered"] is True, "V05_PARITY_FAIL")
    _req(ce["passed"] is True and int(ce["failed_count"]) == 0 and int(ce["passed_count"]) == int(ce["total_count"]) and int(ce["total_count"]) >= 10, "V05_COUNTEREXAMPLES_FAIL")

    # V06: Prediction seal chain cryptographic verification (Stage A -> 2018..2023)
    stage_a_sha = sha256_file(root / "contract/STAGE_A_CLOSEOUT.json")
    _req(psc["genesis_stage_a_seal_sha256"] == stage_a_sha, "V06_SEAL_GENESIS_MISMATCH")
    _req(len(psc["seals"]) == 6 and [int(x["fold_year"]) for x in psc["seals"]] == [2018, 2019, 2020, 2021, 2022, 2023], "V06_SEAL_YEARS_MISMATCH")
    prev = stage_a_sha
    for sl in psc["seals"]:
        _req(sl["previous_seal_sha256"] == prev, f"V06_SEAL_PREV_BROKEN:{sl['fold_year']}")
        _req(sl["protocol_sha256"] == expected_proto, f"V06_SEAL_PROTO:{sl['fold_year']}")
        seal_core = {
            k: v for k, v in sl.items()
            if k not in ("seal_sha256", "label_released_at_utc", "label_release_receipt_sha256", "val_labels_released_count", "extra_historical_train_labels_released_count")
        }
        _req(canonical_sha256(seal_core) == sl["seal_sha256"], f"V06_SEAL_HASH_MISMATCH:{sl['fold_year']}")
        _req(sl["sealed_at_utc"] <= sl["label_released_at_utc"], f"V06_SEAL_AFTER_RELEASE:{sl['fold_year']}")
        prev = sl["seal_sha256"]
    _req(psc["head_seal_sha256"] == prev and psc["chain_valid"] is True and psc["all_seals_precede_label_release"] is True, "V06_SEAL_HEAD_INVALID")

    # V07: Label conservation & child ordering
    _req(int(lc["tr60_exact_60bar_mismatch_count"]) == 0 and lc["all_folds_zero_censored"] is True, "V07_TR60_OR_CENSORED")
    oc = lc["outer_4y"]
    _req(int(oc["total"]) == UPSTREAM_OUTER_H12_CLEAN and int(oc["counts"]["CENSORED"]) == 0, "V07_OUTER_TOTAL_OR_CENSORED")
    _req(sum(int(oc["counts"][st]) for st in OUTCOME_STATES) == int(oc["total"]), "V07_OUTER_CONSERVATION_BROKEN")
    _req(_close(float(oc["event_base_rate"]), float(oc["counts"]["CLEAN_ADVANCE"]) / float(oc["total"]), 1e-7), "V07_OUTER_BASE_RATE_MISMATCH")
    for fk, r in lc["by_fold"].items():
        _req(sum(int(r["counts"][st]) for st in OUTCOME_STATES) == int(r["total"]) and int(r["counts"]["CENSORED"]) == 0, f"V07_FOLD_CONSERVATION:{fk}")
    _req(int(ch["reagg_ohlc_mismatches"]) == 0, "V07_CHILD_REAGG_MISMATCH")
    for k_ch in ("all_labeled_events", "outer_4y_events"):
        cs = ch[k_ch]
        _req(int(cs["resolved_clean_advance"]) + int(cs["resolved_early_breakdown"]) + int(cs["unresolved_ambiguous_same_bar"]) == int(cs["double_touch_parent_count"]), f"V07_CHILD_CONS:{k_ch}")

    # V08: Bottom-up G0_SUPPORT recomputation
    re_g0 = evaluate_g0_support(g0["by_fold"])
    _req(re_g0["passed"] == g0["passed"] and re_g0["failures"] == g0["failures"], "V08_G0_RECOMPUTE_MISMATCH")
    for yr in OUTER_VAL_YEARS:
        fk = f"val_{yr}"
        _req(int(g0["by_fold"][fk]["n_val"]) == int(lc["by_fold"][fk]["total"]), f"V08_G0_VS_LC_N:{fk}")
        _req(int(g0["by_fold"][fk]["pos_val"]) == int(lc["by_fold"][fk]["counts"]["CLEAN_ADVANCE"]), f"V08_G0_VS_LC_POS:{fk}")
        _req(int(g0["by_fold"][fk]["unique_val_waves"]) == int(fc["by_val_year"][fk]["val_unique_waves"]), f"V08_G0_VS_FC_WAVES:{fk}")

    # V09: Bottom-up AUC / DeltaAUC / Brier recomputation
    pair_map = {"s1_X": ("M1_L2_01", "M0"), "s1_Y": ("M1_L2_01", "M1_unordered"), "s2_X": ("M1_L2_02", "M0"), "s2_Y": ("M1_L2_02", "M1_unordered")}
    re_deltas: Dict[str, float] = {}
    for ck, (cand, base) in pair_map.items():
        ys = []
        for yr in OUTER_VAL_YEARS:
            fk = f"val_{yr}"
            dy = float(auc["auc_by_fold"][fk][cand]) - float(auc["auc_by_fold"][fk][base])
            _req(_close(dy, float(ceff["deltas_by_fold"][ck][fk]), 1e-10), f"V09_DELTA_FOLD_MISMATCH:{ck}:{fk}")
            ys.append(dy)
        dm = sum(ys) / 4.0
        _req(_close(dm, float(ceff["deltas_4fold_mean"][ck]), 1e-10), f"V09_DELTA_MEAN_MISMATCH:{ck}")
        re_deltas[ck] = dm
    for arm in MODEL_ARM_NAMES:
        ma = sum(float(auc["auc_by_fold"][f"val_{yr}"][arm]) for yr in OUTER_VAL_YEARS) / 4.0
        mb = sum(float(auc["brier_by_fold"][f"val_{yr}"][arm]) for yr in OUTER_VAL_YEARS) / 4.0
        _req(_close(ma, float(auc["mean_4fold_auc"][arm]), 1e-10), f"V09_MEAN_AUC:{arm}")
        _req(_close(mb, float(auc["mean_4fold_brier"][arm]), 1e-10), f"V09_MEAN_BRIER:{arm}")

    # V10: Bottom-up G6_WITHIN & G7_LOSO recomputation
    re_within = evaluate_g6_within_from_strata(strata_rows=wth["strata"], total_deltas=re_deltas)
    _req(re_within["slot_passed"] == wth["evaluation"]["slot_passed"], "V10_WITHIN_SLOT_MISMATCH")
    for ck in FOUR_COMP_NAMES:
        _req(re_within["by_comparison"][ck]["passed"] == wth["evaluation"]["by_comparison"][ck]["passed"], f"V10_WITHIN_COMP:{ck}")
        _req(int(re_within["by_comparison"][ck]["positive_symbol_count"]) == int(wth["evaluation"]["by_comparison"][ck]["positive_symbol_count"]), f"V10_WITHIN_POS_SYMS:{ck}")

    re_loso = evaluate_g7_loso_from_drops(drops_by_symbol=lso["drops_by_symbol"], total_deltas=re_deltas)
    _req(re_loso["slot_passed"] == lso["evaluation"]["slot_passed"], "V10_LOSO_SLOT_MISMATCH")
    for ck in FOUR_COMP_NAMES:
        _req(re_loso["by_comparison"][ck]["passed"] == lso["evaluation"]["by_comparison"][ck]["passed"], f"V10_LOSO_COMP:{ck}")

    # V11: Bottom-up G0..G7 + IUT + Holm + 5d/10d/30d envelope recomputation
    _req(int(cl["bootstrap_B"]) == BOOTSTRAP_B and cl["primary_sync"] == PRIMARY_SYNC, "V11_BOOTSTRAP_B_OR_SYNC")
    re_syncs: Dict[str, Dict[str, Any]] = {}
    for sk in ALL_SYNC_SCHEMES:
        re_s = evaluate_all_8_gates_for_sync(
            sync_scheme=sk,
            g0_eval=re_g0,
            auc_by_fold=auc["auc_by_fold"],
            brier_by_fold=auc["brier_by_fold"],
            cluster_schemes=cl["schemes"],
            within_eval=re_within,
            loso_eval=re_loso,
        )
        re_syncs[sk] = re_s
        for ck in FOUR_COMP_NAMES:
            _req(_close(re_s["p_robust"][ck], cl["triplets_summary"][sk]["p_robust"][ck], 1e-10), f"V11_PROB:{sk}:{ck}")
            _req(_close(re_s["lcb_025_robust"][ck], cl["triplets_summary"][sk]["lcb_025_robust"][ck], 1e-10), f"V11_LCB:{sk}:{ck}")
        _req(_struct_eq(re_s["iut_holm"], iut["by_sync"][sk], 1e-10), f"V11_IUT_HOLM_MISMATCH:{sk}")
        _req(_struct_eq(re_s["slots"], wf["by_sync_slots"][sk], 1e-10), f"V11_WF_SLOTS_MISMATCH:{sk}")
        _req(_struct_eq(re_s["slots"], lb["by_sync"][sk]["slots"], 1e-10), f"V11_LB_SLOTS_MISMATCH:{sk}")

    # V12: Ambiguity 5 views + inner bar12 check + terminal scientific verdict recomputation
    _req(float(amb["primary_vs_ambig_all_zero_max_abs_diff"]) == 0.0 and amb["zero_model_retrain"] is True, "V12_AMBIG_ZERO_DIFF")
    for vw in AMBIGUITY_VIEWS:
        _req(vw in amb["views"], f"V12_AMBIG_MISSING_VIEW:{vw}")
    for ck in FOUR_COMP_NAMES:
        _req(_close(float(amb["views"]["PRIMARY"]["deltas"][ck]), re_deltas[ck], 1e-10), f"V12_AMBIG_PRIM_VS_DELTA:{ck}")
        _req(_close(float(amb["views"]["AMBIG_ALL_ZERO"]["deltas"][ck]), re_deltas[ck], 1e-10), f"V12_AMBIG_ZERO_VS_DELTA:{ck}")
    _req(int(ih12["inner_wallclock_vs_bar12_diff_count"]) == int(h12["inner_wallclock_vs_bar12_diff_count"]), "V12_INNER_DIFF_COUNT_MISMATCH")

    re_term = evaluate_reversal_holds_and_terminal_verdict(
        g0_eval=re_g0,
        sync_evals=re_syncs,
        ambiguity_views=amb["views"],
        inner_bar12_eval=ih12,
    )
    _req(re_term == wf["terminal_evaluation"], "V12_TERMINAL_EVAL_MISMATCH")
    _req(summary["scientific_verdict"] == re_term["scientific_verdict"], "V12_SUMMARY_VERDICT_MISMATCH")
    _req(summary["scientific_verdict"] in VALID_SCIENTIFIC_VERDICTS, "V12_INVALID_SCI_VERDICT_ENUM")
    _req(summary["engineering_verdict"] in VALID_ENGINEERING_VERDICTS, "V12_INVALID_ENG_VERDICT_ENUM")
    _req(summary["standard_conclusion_statement"] == re_term["standard_conclusion_statement"], "V12_CONCLUSION_STATEMENT_MISMATCH")
    _req(lb["long_block_reversal_slots"] == re_term["long_block_reversal_slots"], "V12_LB_REV_SLOTS_MISMATCH")

    # V13: Base-rate interpretation bottom-up recomputation
    re_bri = evaluate_base_rate_interpretation(
        pi_evt=float(oc["event_base_rate"]),
        pi_wave=float(oc["wave_base_rate"]),
        scientific_verdict=re_term["scientific_verdict"],
    )
    for k in ("outer_event_base_rate", "outer_wave_base_rate", "abs_distance_to_anchors", "nearest_calibration_anchor", "within_open_20_to_50_span", "primary_null_rejected", "interpretation_tags"):
        _req(bri[k] == re_bri[k], f"V13_BASE_RATE_INTERP_MISMATCH:{k}")

    # V14: Diagnostics non-voting locks, scientific ticket, exposure, protected snapshot, resource, mandatory tail lock
    for dname, dobj in (("cal", cal), ("alm", alm), ("ign", ign), ("mae", mae), ("dis", dis)):
        _req(dobj["tag"] == "DIAGNOSTIC_NON_VOTING" and dobj["g2_formal_promotion"] == "NOT_AUTHORIZED", f"V14_DIAG_LOCK:{dname}")
    _req(rcpt["scientific_trial_uid"] == SCIENTIFIC_TRIAL_UID and rcpt["reserved_ledger_trial_ids"] == list(RESERVED_LEDGER_TRIAL_IDS), "V14_RECEIPT_ID")
    _req(rcpt["real_y_exposed"] is True and int(rcpt["scientific_tickets_consumed"]) == 1 and int(rcpt["formal_real_run_count"]) == 1, "V14_RECEIPT_TICKET")
    _req(rcpt["scientific_verdict"] == re_term["scientific_verdict"], "V14_RECEIPT_VERDICT")
    _req(rcpt["stage_a_seal_sha256"] == stage_a_sha and rcpt["final_prediction_seal_sha256"] == psc["head_seal_sha256"], "V14_RECEIPT_SEALS")
    _req(exp["stage_a_real_y_exposed"] is False and exp["stage_b_real_y_exposed"] is True and int(exp["scientific_tickets_consumed"]) == 1, "V14_EXPOSURE_TICKET")
    for zkey in ("l1_full_real_y_rows", "post_2023_rows_materialized", "t5_opens", "oot_2025_opens", "vault_2026_opens", "au_ag_opens", "mt4_opens", "hand_drawn_opens", "unexpected_guard_denials_total"):
        _req(int(exp[zkey]) == 0, f"V14_EXPOSURE_NONZERO:{zkey}")
    _req(prot["all_protected_unchanged"] is True and len(prot["diffs"]) == 0 and prot["head_sha_at_check"] == REQUIRED_PARENT_SHA, "V14_PROTECTED_DRIFT")
    _req(int(res["gpu_devices"]) == 0 and res["within_budget"] is True, "V14_RESOURCE_BUDGET")
    lsa = res["local_subagent_audit"]
    _req(int(lsa["max_subagent_count"]) == 1 and int(lsa["max_subagent_rounds"]) == 1, "V14_SUBAGENT_CAP")
    _req(int(lsa["subagent_count"]) <= 1 and int(lsa["subagent_rounds"]) <= 1 and lsa["within_quota"] is True, "V14_SUBAGENT_QUOTA")
    _req(summary["mandatory_tail_lock"] == MANDATORY_TAIL_LOCK, "V14_TAIL_LOCK_MUTATED")
    _req(summary["upstream_status"] == FROZEN_UPSTREAM_STATUS, "V14_UPSTREAM_STATUS_SUMMARY_MUTATED")
    _req(summary["protocol_hash"] == expected_proto, "V14_SUMMARY_PROTO")
    _req(aud["scientific_trial_uid"] == SCIENTIFIC_TRIAL_UID and int(aud["scientific_tickets_consumed"]) == 1 and int(aud["frozen_main_ledger_lines"]) == LEDGER_FROZEN_LINES, "V14_AUDIT_LOCKS")

    if not allow_pending_tamper:
        _req(tt["status"] == "PASS" and int(tt["passed_vectors"]) == int(tt["total_vectors"]) and int(tt["total_vectors"]) >= 16, "V14_TAMPER_NOT_PASS")
        _req(chks["all_passed"] is True and [c["id"] for c in chks["checks"]] == list(MANDATORY_CHECK_IDS), "V14_CHECKS_NOT_ALL_PASS")

    # V15: NB-L3-CAL30-03-01 strict mirrored scalar registry recomputation (type(v) is int + zero unregistered scalars!)
    src_sha_map: Dict[str, str] = {}
    for rel in set(STATIC_CONTRACT_FILES) | set(EVIDENCE_PUBLIC_FILES):
        p = root / rel
        if p.is_file():
            src_sha_map[rel] = sha256_file(p)
    re_nb = build_nb_l3_cal30_03_01_mirror_registry(summary=summary, ev=ev, source_sha_map=src_sha_map)
    _req(re_nb["all_verified"] is True and len(re_nb["failures"]) == 0, f"V15_NB_L3_MIRROR_FAIL:{re_nb['failures']}")
    _req(nb["all_verified"] is True and int(nb["registry_count"]) == int(re_nb["registry_count"]), "V15_NB_L3_DOC_MISMATCH")
    _req(nb["entries"] == re_nb["entries"], "V15_NB_L3_ENTRIES_MISMATCH")

    # V16: Deterministic REPORT.md exact byte equality + external REDTEAM_PRIOR_SEAL & DELIVERY
    expected_report = render_report_markdown(scope=scope, ev=ev)
    actual_report = (root / "REPORT.md").read_text(encoding="utf-8")
    _req(actual_report == expected_report, "V16_REPORT_MD_RENDER_MISMATCH")

    seal_p = root / "REDTEAM_PRIOR_SEAL.json"
    if seal_p.is_file():
        scan_public_bytes(seal_p.read_bytes(), "REDTEAM_PRIOR_SEAL.json")
        ps = canonical_loads(seal_p.read_bytes())
        sbody = {k: v for k, v in ps.items() if k != "seal_body_sha256"}
        _req(canonical_sha256(sbody) == ps["seal_body_sha256"], "V16_PRIOR_SEAL_SHA_MISMATCH")
        _req(ps["protocol_hash"] == expected_proto and len(ps.get("counterexamples", [])) >= 3, "V16_PRIOR_SEAL_INVALID")

    irl_p = root / "INDEPENDENT_REVIEW_LOCAL.md"
    if irl_p.is_file():
        scan_public_bytes(irl_p.read_bytes(), "INDEPENDENT_REVIEW_LOCAL.md")

    deliv_p = root / "DELIVERY.json"
    if deliv_p.is_file():
        scan_public_bytes(deliv_p.read_bytes(), "DELIVERY.json")
        deliv = canonical_loads(deliv_p.read_bytes())
        _req(deliv["work_order"] == WORK_ORDER_ID and deliv["version"] == VERSION, "V16_DELIV_ID")
        _req(deliv["parent_commit"] == REQUIRED_PARENT_SHA and deliv["protocol_hash"] == expected_proto, "V16_DELIV_ANCHOR")
        _req(deliv["scientific_verdict"] == summary["scientific_verdict"] and deliv["engineering_verdict"] == summary["engineering_verdict"], "V16_DELIV_VERDICT")
        _req(deliv["mandatory_tail_lock"] == MANDATORY_TAIL_LOCK and deliv["upstream_status"] == FROZEN_UPSTREAM_STATUS, "V16_DELIV_LOCKS")
        _req(is_strict_int(deliv["scientific_tickets_consumed"]) and deliv["scientific_tickets_consumed"] == 1, "V16_DELIV_TICKET")
        _req(int(deliv["evolution_ledger_lines"]) == LEDGER_FROZEN_LINES and deliv["evolution_ledger_sha256"] == LEDGER_FROZEN_SHA256, "V16_DELIV_LEDGER")
        d_lsa = deliv["local_subagent_audit"]
        _req(int(d_lsa["max_subagent_count"]) == 1 and int(d_lsa["max_subagent_rounds"]) == 1 and int(d_lsa["subagent_count"]) <= 1 and int(d_lsa["subagent_rounds"]) <= 1 and d_lsa["within_quota"] is True, "V16_DELIV_QUOTA")
        for rel, exp_h in deliv["public_hashes"].items():
            fp = root / rel
            _req(fp.is_file() and sha256_file(fp) == exp_h, f"V16_DELIV_HASH_MISMATCH:{rel}")

    return {
        "status": "PASS",
        "work_order": WORK_ORDER_ID,
        "protocol_hash": expected_proto,
        "engineering_verdict": summary["engineering_verdict"],
        "scientific_verdict": summary["scientific_verdict"],
        "manifest_files": int(manifest["file_count"]),
        "nb_l3_mirrors_verified": int(re_nb["registry_count"]),
    }


def _copy_public_tree(src_root: Path, dst_root: Path) -> None:
    for rel in expected_manifest_relpaths():
        s = src_root / rel
        d = dst_root / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s, d)
    for opt in ("ARTIFACT_MANIFEST.json", f"{WORK_ORDER_ID}_REVIEW.zip", "REDTEAM_PRIOR_SEAL.json"):
        sp = src_root / opt
        if sp.is_file():
            shutil.copy2(sp, dst_root / opt)


def _resign_tmp(tmp_root: Path, *, rerender: bool = True, rezip: bool = True) -> None:
    if rerender:
        try:
            scope = canonical_loads((tmp_root / "SCOPE.json").read_bytes())
            ev = {p.stem: canonical_loads(p.read_bytes()) for p in sorted((tmp_root / "evidence").glob("*.json"))}
            (tmp_root / "REPORT.md").write_text(render_report_markdown(scope=scope, ev=ev), encoding="utf-8")
        except Exception:
            pass
    if rezip:
        try:
            write_manifest_and_review_zip(tmp_root)
        except Exception:
            pass


def _mutate_json(path: Path, fn: Callable[[Dict[str, Any]], None]) -> None:
    obj = canonical_loads(path.read_bytes())
    fn(obj)
    write_canonical_json(path, obj)


def run_tamper_suite(card_root: Path) -> Dict[str, Any]:
    """20-vector §14 full re-render + re-sign + re-zip adversarial tamper suite."""
    root = Path(card_root).resolve()

    def _run_vec(vid: str, desc: str, mutate_fn: Callable[[Path], None], *, rerender: bool = True, rezip: bool = True) -> Dict[str, Any]:
        tmp_base = root / "private_local/tmp"
        if (root / "private_local").is_dir():
            tmp_base.mkdir(parents=True, exist_ok=True)
            td_kw: Dict[str, Any] = {"dir": str(tmp_base)}
        else:
            td_kw = {}
        with tempfile.TemporaryDirectory(prefix=f"step3a_{vid}_", **td_kw) as td:
            tmp = Path(td) / "card"
            _copy_public_tree(root, tmp)
            mutate_fn(tmp)
            _resign_tmp(tmp, rerender=rerender, rezip=rezip)
            blocked = False
            err_code = ""
            try:
                verify_public_tree(tmp, allow_pending_tamper=True)
            except Exception as exc:
                blocked = True
                err_code = str(exc)
            return {
                "vector_id": vid,
                "description": desc,
                "blocked": blocked,
                "passed": blocked,
                "error_code": err_code[:160],
            }

    vectors: List[Tuple[str, str, Callable[[Path], None], bool, bool]] = [
        ("T_ATK01", "Mutate single-side DeltaAUC in comparison_effects.json",
         lambda t: _mutate_json(t / "evidence/comparison_effects.json", lambda o: o["deltas_4fold_mean"].__setitem__("s1_Y", 0.05)), True, True),
        ("T_ATK02", "Mutate 5d robust p-value in cluster_inference.json",
         lambda t: _mutate_json(t / "evidence/cluster_inference.json", lambda o: o["triplets_summary"]["calendar_5d"]["p_robust"].__setitem__("s1_Y", 0.0001)), True, True),
        ("T_ATK03", "Mutate 5d robust LCB_025 in cluster_inference.json",
         lambda t: _mutate_json(t / "evidence/cluster_inference.json", lambda o: o["triplets_summary"]["calendar_5d"]["lcb_025_robust"].__setitem__("s1_Y", 0.05)), True, True),
        ("T_ATK04", "Mutate positive symbol count in within_stratum.json",
         lambda t: _mutate_json(t / "evidence/within_stratum.json", lambda o: o["evaluation"]["by_comparison"]["s1_Y"].__setitem__("positive_symbol_count", 0 if int(o["evaluation"]["by_comparison"]["s1_Y"]["positive_symbol_count"]) == 10 else 10)), True, True),
        ("T_ATK05", "Mutate G0 pos_val denominator in g0_support.json",
         lambda t: _mutate_json(t / "evidence/g0_support.json", lambda o: o["by_fold"]["val_2020"].__setitem__("pos_val", 50)), True, True),
        ("T_ATK06", "Tamper base-rate interpretation tags",
         lambda t: _mutate_json(t / "evidence/base_rate_interpretation.json", lambda o: o.__setitem__("interpretation_tags", ["FABRICATED_HIGH_POWER"])), True, True),
        ("T_ATK07", "Authorize forbidden G2_FORMAL_PROMOTION",
         lambda t: _mutate_json(t / "evidence/summary.json", lambda o: o["mandatory_tail_lock"].__setitem__("G2_FORMAL_PROMOTION", "AUTHORIZED")), True, True),
        ("T_ATK08", "Issue deferred STEP_3B",
         lambda t: _mutate_json(t / "evidence/summary.json", lambda o: o["mandatory_tail_lock"].__setitem__("STEP_3B", "ISSUED")), True, True),
        ("T_ATK09", "Invert prediction seal timestamp after label release",
         lambda t: _mutate_json(t / "evidence/prediction_seal_chain.json", lambda o: o["seals"][0].__setitem__("label_released_at_utc", "2020-01-01T00:00:00.000000Z")), True, True),
        ("T_ATK10", "Break prediction seal previous_seal_sha256 chain",
         lambda t: _mutate_json(t / "evidence/prediction_seal_chain.json", lambda o: o["seals"][2].__setitem__("previous_seal_sha256", "f" * 64)), True, True),
        ("T_ATK11", "Hide consumed scientific ticket (1 -> 0)",
         lambda t: _mutate_json(t / "evidence/scientific_trial_receipt.json", lambda o: o.__setitem__("scientific_tickets_consumed", 0)), True, True),
        ("T_ATK12", "Mask failed counterexample test",
         lambda t: _mutate_json(t / "evidence/counterexamples.json", lambda o: o.__setitem__("failed_count", 1)), True, True),
        ("T_ATK13", "Smuggle private .parquet into REVIEW.zip",
         lambda t: zipfile.ZipFile(t / f"{WORK_ORDER_ID}_REVIEW.zip", "a").writestr("private_local/leak.parquet", b"PAR1"), False, False),
        ("T_ATK14", "NB-L3-CAL30-03-01: mutate top-level mirrored int outer_clean_events (3776 -> 3775) + full re-render/re-sign/re-zip",
         lambda t: _mutate_json(t / "evidence/summary.json", lambda o: o.__setitem__("outer_clean_events", 3775)), True, True),
        ("T_ATK15", "NB-L3-CAL30-03-01: replace mirrored int with bool True (scientific_tickets_consumed: 1 -> true) + full re-sign",
         lambda t: _mutate_json(t / "evidence/summary.json", lambda o: o.__setitem__("scientific_tickets_consumed", True)), True, True),
        ("T_ATK16", "NB-L3-CAL30-03-01: smuggle unregistered top-level numeric scalar into summary.json + re-sign",
         lambda t: _mutate_json(t / "evidence/summary.json", lambda o: o.__setitem__("unregistered_fake_count", 999)), True, True),
        ("T_ATK17", "Inject duplicate JSON key into summary.json",
         lambda t: (t / "evidence/summary.json").write_text('{"work_order":"a","work_order":"b"}\n', encoding="utf-8"), False, True),
        ("T_ATK18", "NB-L3-CAL30-03-01: mutate upstream_v3_total_formal_replicates (14000 -> 13999) + full re-render/re-sign/re-zip",
         lambda t: _mutate_json(t / "evidence/summary.json", lambda o: o.__setitem__("upstream_v3_total_formal_replicates", 13999)), True, True),
        ("T_ATK19", "Exceed 1x1 local subagent quota (subagent_count: 1 -> 2) + re-sign",
         lambda t: _mutate_json(t / "evidence/resource_usage.json", lambda o: o["local_subagent_audit"].__setitem__("subagent_count", 2)), True, True),
        ("T_ATK20", "Forge scientific_verdict despite gate results + full re-render/re-sign/re-zip",
         lambda t: _mutate_json(t / "evidence/summary.json", lambda o: o.__setitem__("scientific_verdict", "G1_ENTRY_RANKING_NOT_ESTABLISHED" if o["scientific_verdict"] == "G1_ENTRY_RANKING_PASS_BOTH" else "G1_ENTRY_RANKING_PASS_BOTH")), True, True),
    ]

    results = [_run_vec(vid, desc, fn, rerender=rr, rezip=rz) for vid, desc, fn, rr, rz in vectors]
    passed = sum(1 for r in results if r["passed"])
    return {
        "schema_version": "D13_L2_STEP3A_TAMPER_TEST_SUMMARY_V1",
        "work_order": WORK_ORDER_ID,
        "status": "PASS" if passed == len(results) else "FAIL",
        "passed_vectors": passed,
        "total_vectors": len(results),
        "vectors": results,
    }


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=f"{WORK_ORDER_ID} offline stdlib verifier")
    ap.add_argument("--public", action="store_true", help="Run full V01-V16 bottom-up verification")
    ap.add_argument("--tamper-test", action="store_true", help="Run 20-vector full-resign adversarial tamper suite")
    ap.add_argument("--card-root", default=str(_CARD_ROOT), help="Card directory to verify")
    args = ap.parse_args(argv)
    croot = Path(args.card_root).resolve()

    if not args.public and not args.tamper_test:
        ap.error("Specify --public and/or --tamper-test")

    if args.public:
        res = verify_public_tree(croot)
        print(json.dumps(res, sort_keys=True))
    if args.tamper_test:
        tres = run_tamper_suite(croot)
        print(json.dumps({"status": tres["status"], "passed_vectors": tres["passed_vectors"], "total_vectors": tres["total_vectors"]}, sort_keys=True))
        if tres["status"] != "PASS":
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
