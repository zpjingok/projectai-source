#!/usr/bin/env python3
"""Pure-stdlib offline verifier (`--public`) and 14-vector full-resign tamper suite (`--tamper-test`)
for D13-L2-CAL30-02-CLOSEOUT V1.0.

Runs cleanly in an isolated `/tmp` cleanroom with ZERO repo root, ZERO `private_local/`,
and ZERO third-party dependencies (`/usr/bin/python3 -I -B verify.py --public --tamper-test`).
"""

from __future__ import annotations

import argparse
import io
import json
import math
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

CARD_ROOT = Path(__file__).resolve().parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from src.bounds import (
    compute_frechet_boole_family_fwer_bounds,
    compute_frechet_coverage_bounds,
    compute_support_decomposition,
)
from src.bundle import (
    build_artifact_manifest,
    build_delivery_dict,
    expected_manifest_relpaths,
    scan_public_bytes,
    verify_zip_bytes_strict,
    write_delivery_json,
    write_manifest_and_review_zip,
)
from src.canonical import canonical_loads, sha256_file, write_canonical_json
from src.constants import (
    BASE_RATE_STRESS_ENV_IDS,
    BRANCH_NAME,
    EVIDENCE_LEVELS,
    EVIDENCE_PUBLIC_FILES,
    FORMAL_ENV_IDS,
    FORMAL_ENV_SPECS,
    FROZEN_DOWNSTREAM_GATES,
    GATE_NAMES,
    GENESIS_PREV_SHA256,
    GOVERNANCE_D13_SHA,
    LEDGER_FROZEN_LINES,
    MDE_EVIDENCE_GRADES,
    NOW_MD_BYTES,
    NOW_MD_LINES,
    REQUIRED_PARENT_SHA,
    SUITE_SPECS,
    SYNC_SCHEMES,
    UPSTREAM_BASE30_SHA,
    UPSTREAM_CAL30_V1_SHA,
    UPSTREAM_CAL30_V2_SHA,
    UPSTREAM_POOL30_SHA,
    UPSTREAM_PUBLIC_FILE_ANCHORS,
    UPSTREAM_V2_LOCK_HEAD_SHA256,
    UPSTREAM_V2_PROTOCOL_HASH,
    VERSION,
    WORK_ORDER_ID,
    ZERO_REEXECUTION_LOCKS,
    build_scope_dict,
)
from src.guard import scan_python_tree_for_forbidden_imports
from src.render import render_closeout_report
from src.wilson import binomial_tail_ge, judge_power_count, wilson_ci_95_rounded


def _check(cond: bool, code: str, detail: str = "") -> None:
    if not cond:
        raise ValueError(f"{code}:{detail}" if detail else code)


def _load_json(path: Path) -> Dict[str, Any]:
    return canonical_loads(path.read_bytes())


def verify_public_card(card_root: Path, *, allow_pending_tamper: bool = False) -> Dict[str, Any]:
    """Bottom-up pure-stdlib offline verification of every public closeout artifact."""
    root = Path(card_root).resolve()

    # 1. Exact SCOPE.json parity
    scope_p = root / "SCOPE.json"
    _check(scope_p.is_file(), "V01", "SCOPE_MISSING")
    scope = _load_json(scope_p)
    _check(scope == build_scope_dict(), "V01", "SCOPE_MISMATCH")

    # 2. Pure-stdlib AST verification on unpacked card tree
    ast_live = scan_python_tree_for_forbidden_imports(root)
    _check(ast_live["pure_stdlib_verified"], "V02", f"FORBIDDEN_IMPORTS:{ast_live}")

    # 3. Load all 14 public evidence JSONs & verify zero host-path / secret leaks
    ev: Dict[str, Dict[str, Any]] = {}
    for rel in sorted(EVIDENCE_PUBLIC_FILES):
        ep = root / rel
        _check(ep.is_file(), "V03", f"EVIDENCE_MISSING:{rel}")
        raw = ep.read_bytes()
        scan_public_bytes(raw, rel)
        ev[ep.name] = canonical_loads(raw)

    summary = ev["summary.json"]
    up = ev["upstream_binding.json"]
    cov_h = ev["original_hash_coverage.json"]
    wf = ev["formal_waterfall_reconciliation.json"]
    sup_p = ev["support_probability.json"]
    sup_c = ev["support_conditional_power.json"]
    safe = ev["conditional_safety_bounds.json"]
    pool = ev["pooled_precision_diagnostic.json"]
    brp = ev["base_rate_power_profile.json"]
    mde = ev["mde_evidence_grading.json"]
    lbs = ev["long_block_sensitivity.json"]
    gap = ev["parent_contract_gap_matrix.json"]
    zero = ev["zero_reexecution_audit.json"]
    tamp = ev["tamper_test_summary.json"]

    # 4. Upstream baseline, parent SHA, protected anchors & lock-chain commitment
    gb = up["git_baseline"]
    _check(gb["branch"] == BRANCH_NAME, "V04", "BRANCH_MISMATCH")
    _check(gb["head_sha"] == REQUIRED_PARENT_SHA, "V04", "HEAD_MISMATCH")
    _check(gb["required_parent_sha"] == REQUIRED_PARENT_SHA, "V04", "PARENT_MISMATCH")
    _check(int(gb["now_md_lines"]) == NOW_MD_LINES and int(gb["now_md_bytes"]) == NOW_MD_BYTES, "V04", "NOW_MD_MISMATCH")
    _check(int(gb["evolution_ledger_lines"]) == LEDGER_FROZEN_LINES, "V04", "LEDGER_LINES")
    _check(up["public_anchors_verified_count"] == len(UPSTREAM_PUBLIC_FILE_ANCHORS), "V04", "ANCHOR_COUNT")
    for rel, exp_sha in UPSTREAM_PUBLIC_FILE_ANCHORS.items():
        rec = up["public_anchors"].get(rel, {})
        _check(rec.get("sha256") == exp_sha and rec.get("matched") is True, "V04", f"ANCHOR_SHA:{rel}")

    lc = up["lock_chain_audit"]
    _check(lc["chain_valid"] is True and int(lc["total_entries"]) == 76 and int(lc["unique_slot_keys"]) == 76, "V04", "LOCK_CHAIN_COUNT")
    _check(lc["genesis_prev_sha256"] == GENESIS_PREV_SHA256, "V04", "LOCK_GENESIS")
    _check(lc["head_entry_sha256"] == UPSTREAM_V2_LOCK_HEAD_SHA256, "V04", "LOCK_HEAD")
    _check(lc["domain_counts"] == {"BR020": 11, "BR050": 11, "CONFIRM_5D": 27, "FORMAL": 27}, "V04", "LOCK_DOMAINS")

    w1044 = up["wilson_1044_audit"]
    _check(int(w1044["total_scheme_slot_records"]) == 174 and int(w1044["total_cis_checked"]) == 1044, "V04", "WILSON_1044_COUNT")
    _check(w1044["all_exact_8dp"] is True and float(w1044["max_abs_diff_8dp"]) == 0.0, "V04", "WILSON_1044_DIFF")

    m76 = up["main_76_audit"]
    _check(m76["verdict_counts"] == {"PASS": 72, "HOLD": 2, "FAIL": 2}, "V04", "MAIN_76_VERDICTS")
    _check(int(m76["coverage_pass_count"]) == 76 and int(m76["coverage_applicable_count"]) == 76, "V04", "COV_76")
    _check(int(m76["fwer_pass_count"]) == 56 and int(m76["fwer_applicable_count"]) == 56, "V04", "FWER_56")
    _check(int(m76["bias_pass_count"]) == 52 and int(m76["bias_applicable_count"]) == 52, "V04", "BIAS_52")

    # Cross-check max applicable FWER against long_block_sensitivity FORMAL:N05B (catches T08!)
    n05b_fwer = int(lbs["by_suite"]["FORMAL"]["N05B"]["calendar_5d"]["fwer_count"])
    _check(n05b_fwer == 110, "V04", "FORMAL_N05B_FWER_NE_110")
    mf = m76["max_applicable_fwer"]
    _check(int(mf["count"]) == n05b_fwer and mf["slot_key"] == "FORMAL:N05B", "V04", "MAX_FWER_MISMATCH")
    _check(mf["wilson_95"] == wilson_ci_95_rounded(110, 2000, 8), "V04", "MAX_FWER_WILSON")
    _check(int(summary["max_applicable_fwer_count"]) == 110 and summary["max_applicable_fwer_slot_key"] == "FORMAL:N05B", "V04", "SUMMARY_MAX_FWER")

    # 5. Original hash coverage & non-backdating discipline (catches T09!)
    _check(cov_h["original_result_sha256_scope"] == ["by_sync", "cluster_attr", "var_decomp"], "V05", "ORIG_HASH_SCOPE")
    _check("waterfall" in cov_h["newly_sealed_fields_not_in_original_result_sha256"], "V05", "WATERFALL_NOT_IN_NEWLY_SEALED")
    _check(int(cov_h["original_result_sha256_matched_count"]) == 76 and int(cov_h["total_slots"]) == 76, "V05", "ORIG_HASH_COUNT")

    expected_slot_keys: List[str] = []
    for sp in SUITE_SPECS:
        for eid in sp["env_ids"]:
            expected_slot_keys.append(f"{sp['slot_key_prefix']}:{eid}")
    _check(set(cov_h["slots"].keys()) == set(expected_slot_keys), "V05", "ORIG_HASH_SLOT_KEYS")
    for sk, rec in cov_h["slots"].items():
        _check(rec["original_hash_evidence_level"] == "ORIGINAL_FORMAL_HASH_BOUND", "V05", f"ORIG_LVL:{sk}")
        _check(rec["waterfall_seal_evidence_level"] == "CLOSEOUT_NEWLY_SEALED", "V05", f"WF_SEAL_LVL:{sk}")
        _check(rec["original_result_sha256_matched"] is True, "V05", f"ORIG_MATCH:{sk}")
        for hk in ("original_result_sha256", "physical_file_sha256", "full_canonical_sha256", "waterfall_canonical_sha256"):
            _check(isinstance(rec[hk], str) and len(rec[hk]) == 64 and rec[hk] != GENESIS_PREV_SHA256, "V05", f"BAD_SHA:{sk}:{hk}")

    # 6. Waterfall reconciliation, G0 support probability, conditional power & BR020:P06 (catches T01, T02, T03!)
    _check(int(wf["total_slots_checked"]) == 76 and wf["all_76_slots_reconciled"] is True, "V06", "WF_TOTAL")
    _check(int(wf["e2e_slot_count"]) == 74 and int(wf["non_e2e_slot_count"]) == 2, "V06", "E2E_SPLIT")
    _check(set(wf["slots"].keys()) == set(expected_slot_keys), "V06", "WF_KEYS")
    _check(set(sup_p["slots"].keys()) == set(expected_slot_keys), "V06", "SUP_P_KEYS")
    _check(set(sup_c["slots"].keys()) == set(expected_slot_keys), "V06", "SUP_C_KEYS")
    _check(set(safe["slots"].keys()) == set(expected_slot_keys), "V06", "SAFE_KEYS")

    recomp_g0_lt = []
    for sk in expected_slot_keys:
        w = wf["slots"][sk]
        eid = w["env_id"]
        is_e2e = bool(FORMAL_ENV_SPECS[eid]["is_e2e"])
        _check(bool(w["is_e2e"]) == is_e2e, "V06", f"E2E_FLAG:{sk}")
        _check(w["waterfall_evidence_level"] == "CLOSEOUT_NEWLY_SEALED", "V06", f"WF_EVID_LVL:{sk}")
        _check(w["waterfall_canonical_sha256"] == cov_h["slots"][sk]["waterfall_canonical_sha256"], "V06", f"WF_SHA_LINK:{sk}")
        s1_seq = w["slot1_sequential"]
        s2_seq = w["slot2_sequential"]
        s1_ind = w["slot1_independent_fails"]
        s2_ind = w["slot2_independent_fails"]
        s1_logo = w["slot1_leave_one_gate_out_pass"]
        s2_logo = w["slot2_leave_one_gate_out_pass"]

        _check(int(w["slot1_bitmask_sum"]) == 2000 and int(w["slot2_bitmask_sum"]) == 2000, "V06", f"BM_SUM:{sk}")
        ks = int(s1_seq["G0_SUPPORT"])
        _check(ks == int(s2_seq["G0_SUPPORT"]) == 2000 - int(s1_ind["G0_SUPPORT"]) == 2000 - int(s2_ind["G0_SUPPORT"]), "V06", f"G0_CONS:{sk}")

        c1 = [2000] + [int(s1_seq[g]) for g in GATE_NAMES]
        c2 = [2000] + [int(s2_seq[g]) for g in GATE_NAMES]
        _check(c1 == w["slot1_sequential_chain"] and c2 == w["slot2_sequential_chain"], "V06", f"SEQ_CHAIN:{sk}")
        _check(all(c1[i] >= c1[i + 1] for i in range(len(c1) - 1)) and c1[-1] >= 0, "V06", f"MONO_S1:{sk}")
        _check(all(c2[i] >= c2[i + 1] for i in range(len(c2) - 1)) and c2[-1] >= 0, "V06", f"MONO_S2:{sk}")
        _check(int(s1_seq["G7_LOSO"]) == int(w["slot1_g7_equals_hashbound_full_g1"]), "V06", f"G7_S1:{sk}")
        _check(int(s2_seq["G7_LOSO"]) == int(w["slot2_g7_equals_hashbound_full_g1"]), "V06", f"G7_S2:{sk}")
        _check(int(w["slot1_bitmask_zero_equals_logo_g0"]) == int(s1_logo["G0_SUPPORT"]), "V06", f"BM0_S1:{sk}")
        _check(int(w["slot2_bitmask_zero_equals_logo_g0"]) == int(s2_logo["G0_SUPPORT"]), "V06", f"BM0_S2:{sk}")

        # Algebraic implication: if G0_SUPPORT == 2000, dropping G0 cannot increase full passes! (Catches T02 structurally!)
        if ks == 2000:
            _check(int(s1_logo["G0_SUPPORT"]) == int(s1_seq["G7_LOSO"]), "V06", f"G0_2000_LOGO_S1:{sk}")
            _check(int(s2_logo["G0_SUPPORT"]) == int(s2_seq["G7_LOSO"]), "V06", f"G0_2000_LOGO_S2:{sk}")

        if not is_e2e:
            _check(sup_p["slots"][sk]["status"] == "NOT_APPLICABLE_NON_E2E", "V06", f"NON_E2E_SUP_P:{sk}")
            _check(sup_c["slots"][sk]["status"] == "NOT_APPLICABLE_NON_E2E", "V06", f"NON_E2E_SUP_C:{sk}")
            _check(safe["slots"][sk]["status"] == "NOT_APPLICABLE_NON_E2E", "V06", f"NON_E2E_SAFE:{sk}")
            continue

        if ks < 2000:
            recomp_g0_lt.append(sk)

        # Recompute full support decomposition bottom-up
        re_dec = compute_support_decomposition(
            n=2000,
            k_s=ks,
            k_s1_nom_in_s=int(s1_seq["G1_NOMINAL_HOLM"]),
            k_s2_nom_in_s=int(s2_seq["G1_NOMINAL_HOLM"]),
            k_s1_full=int(s1_seq["G7_LOSO"]),
            k_s2_full=int(s2_seq["G7_LOSO"]),
            k_s1_pass_without_g0=int(s1_logo["G0_SUPPORT"]),
            k_s2_pass_without_g0=int(s2_logo["G0_SUPPORT"]),
        )
        sp_row = sup_p["slots"][sk]
        sc_row = sup_c["slots"][sk]
        _check(int(sp_row["n_replicates"]) == 2000 and int(sp_row["g0_support_pass_count"]) == ks, "V06", f"SUP_P_KS:{sk}")
        _check(sp_row["support_probability"] == re_dec["support_probability"], "V06", f"SUP_P_VAL:{sk}")
        _check(sp_row["support_probability_wilson_95"] == re_dec["support_probability_wilson_95"], "V06", f"SUP_P_CI:{sk}")
        _check(sc_row["slot1"] == re_dec["slot1"] and sc_row["slot2"] == re_dec["slot2"], "V06", f"SUP_C_RECOMP:{sk}")
        _check(int(sc_row["n_replicates"]) == 2000 and int(sc_row["g0_support_pass_count"]) == ks, "V06", f"SUP_C_KS:{sk}")

        # Recompute conditional safety Fréchet-Boole bounds bottom-up
        sa_row = safe["slots"][sk]
        _check(int(sa_row["g0_support_count"]) == ks, "V07", f"SAFE_KS:{sk}")
        cov_b = sa_row["coverage_conditional_in_g0"]
        re_cov = compute_frechet_coverage_bounds(n=2000, k_s=ks, cond_cov_counts_4arm=cov_b["marginal_4arm_counts"])
        _check(cov_b == re_cov, "V07", f"SAFE_COV_RECOMP:{sk}")

        fm = FORMAL_ENV_SPECS[eid]["fwer_mode"]
        fw_b = sa_row["fwer_conditional_in_g0"]
        if fm == "FAMILY":
            fb = fw_b["family_frechet_boole_bounds"]
            re_fb = compute_frechet_boole_family_fwer_bounds(
                n=2000,
                k_s=ks,
                k_fam_marginal=int(fb["marginal_family_nominal_count"]),
                k_s1_nom_in_s=int(s1_seq["G1_NOMINAL_HOLM"]),
                k_s2_nom_in_s=int(s2_seq["G1_NOMINAL_HOLM"]),
            )
            _check(fb == re_fb, "V07", f"SAFE_FAM_RECOMP:{sk}")
        if ks < 2000:
            _check(sa_row["effect_drift_conditional_in_g0"]["status"] == "NOT_RECONSTRUCTIBLE_FROM_EXISTING_AGGREGATES", "V07", f"DRIFT_UNREC:{sk}")
        else:
            _check(sa_row["effect_drift_conditional_in_g0"]["status"] == "EXACT_BECAUSE_G0_2000_OF_2000", "V07", f"DRIFT_EXACT:{sk}")

    _check(sup_p["g0_below_2000_slot_keys"] == recomp_g0_lt, "V06", "G0_LT_2000_LIST")

    # Explicit BR020:P06 assertion (§4.2, catches T01, T02, T03!)
    p06 = sup_c["br020_p06_assertion"]
    _check(p06["n_replicates"] == 2000 and p06["g0_support_pass_count"] == 1458 and p06["g0_support_fail_count"] == 542, "V06", "BR020_P06_G0")
    _check(p06["slot1_sequential_chain"] == [2000, 1458, 1439, 1403, 1394, 1394, 1393, 1390, 1376], "V06", "BR020_P06_S1_CHAIN")
    _check(p06["slot2_sequential_chain"] == [2000, 1458, 1449, 1433, 1426, 1426, 1426, 1425, 1417], "V06", "BR020_P06_S2_CHAIN")
    _check(p06["slot1"] == sup_c["slots"]["BR020:P06"]["slot1"] and p06["slot2"] == sup_c["slots"]["BR020:P06"]["slot2"], "V06", "BR020_P06_PARITY")
    _check(p06["slot1"]["conditional_inference_power"] == round(1376 / 1458.0, 8), "V06", "BR020_P06_S1_COND")
    _check(p06["slot2"]["conditional_inference_power"] == round(1417 / 1458.0, 8), "V06", "BR020_P06_S2_COND")
    _check(p06["slot1"]["conditional_inference_power_wilson_95"] == wilson_ci_95_rounded(1376, 1458, 8), "V06", "BR020_P06_S1_CI")
    _check(p06["slot2"]["conditional_inference_power_wilson_95"] == wilson_ci_95_rounded(1417, 1458, 8), "V06", "BR020_P06_S2_CI")
    _check(int(summary["br020_p06_g0_support_count"]) == 1458 and int(summary["br020_p06_g0_support_n"]) == 2000, "V06", "SUMMARY_P06_G0")
    _check(summary["br020_p06_s1_conditional_power"] == p06["slot1"]["conditional_inference_power"], "V06", "SUMMARY_P06_S1")
    _check(summary["br020_p06_s2_conditional_power"] == p06["slot2"]["conditional_inference_power"], "V06", "SUMMARY_P06_S2")

    # 7. Pooled P01 precision diagnostic (§5, catches T05, T06!)
    _check(pool["formal_confirm_pool_voting"] is False and pool["dev_pool_voting"] is False, "V08", "POOL_VOTING_FORGED")
    _check(pool["original_confirmation_verdict"] == "HOLD" and pool["new_tiebreak_simulation"] == "FORBIDDEN", "V08", "POOL_ORIG_CONFIRM")
    rows = pool["rows"]
    _check(rows["FORMAL_ONLY"]["slot1"]["count"] == 1644 and rows["FORMAL_ONLY"]["slot2"]["count"] == 1722, "V08", "POOL_FORMAL")
    _check(rows["CONFIRM_ONLY"]["slot1"]["count"] == 1625 and rows["CONFIRM_ONLY"]["slot2"]["count"] == 1720, "V08", "POOL_CONFIRM")
    _check(judge_power_count(rows["CONFIRM_ONLY"]["slot1"]["count"], 2000) == "HOLD", "V08", "CONFIRM_P01_MUST_BE_HOLD")
    _check(
        rows["FORMAL_PLUS_CONFIRM"]["role"] == "POSTHOC_PRECISION_DIAGNOSTIC"
        and rows["FORMAL_PLUS_CONFIRM"]["voting"] is False
        and rows["FORMAL_PLUS_CONFIRM"]["slot1"]["count"] == 3269
        and rows["FORMAL_PLUS_CONFIRM"]["slot1"]["n"] == 4000
        and rows["FORMAL_PLUS_CONFIRM"]["slot2"]["count"] == 3442,
        "V08",
        "POOL_4000_MISMATCH",
    )
    _check(
        rows["FORMAL_PLUS_CONFIRM_PLUS_DEV"]["role"] == "DEVELOPMENT_SENSITIVITY_ONLY"
        and rows["FORMAL_PLUS_CONFIRM_PLUS_DEV"]["voting"] is False
        and rows["FORMAL_PLUS_CONFIRM_PLUS_DEV"]["slot1"]["count"] == 4096
        and rows["FORMAL_PLUS_CONFIRM_PLUS_DEV"]["slot1"]["n"] == 5000
        and rows["FORMAL_PLUS_CONFIRM_PLUS_DEV"]["slot2"]["count"] == 4303,
        "V08",
        "POOL_5000_MISMATCH",
    )
    for rk in ("FORMAL_ONLY", "CONFIRM_ONLY", "FORMAL_PLUS_CONFIRM", "FORMAL_PLUS_CONFIRM_PLUS_DEV"):
        for s_k in ("slot1", "slot2"):
            sr = rows[rk][s_k]
            _check(sr["wilson_95"] == wilson_ci_95_rounded(sr["count"], sr["n"], 8), "V08", f"POOL_CI:{rk}:{s_k}")
    pr1_fc = binomial_tail_ge(1636, 2000, 3269 / 4000.0)
    _check(abs(pool["binomial_reproducibility_analysis"]["at_p_0_81725"]["two_batch_both_pass_prob"] - pr1_fc * pr1_fc) <= 1e-7, "V08", "BINOM_PROB")
    _check(summary["pooled_p01_voting"] is False and summary["pooled_p01_s1_count"] == 3269, "V08", "SUMMARY_POOL")

    # 8. Base-rate profile, 5-grade MDE & long-block sensitivity (§6, catches T07!)
    _check(float(mde["substantive_delta_min"]) == 0.010 and mde["substantive_delta_min_locked"] is True, "V09", "DELTA_MIN_UNLOCKED")
    mde_map = {it["id"]: it for it in mde["graded_items"]}
    for it in mde["graded_items"]:
        _check(it["grade"] in MDE_EVIDENCE_GRADES, "V09", f"BAD_MDE_GRADE:{it['id']}")
    _check(mde_map["BR020_SCALING_MDE_ESTIMATE"]["grade"] == "BASE_RATE_SCALING_ESTIMATE" and mde_map["BR020_SCALING_MDE_ESTIMATE"]["voting"] is False, "V09", "BR020_MDE_FORGED")
    _check(mde_map["BR035_MDE0125_DEV"]["grade"] == "DIRECT_DEV_DIAGNOSTIC" and mde_map["BR035_MDE0125_DEV"]["voting"] is False, "V09", "MDE0125_FORGED")
    _check(mde_map["BR035_MDE0150_DEV"]["grade"] == "DIRECT_DEV_DIAGNOSTIC" and mde_map["BR035_MDE0150_DEV"]["voting"] is False, "V09", "MDE0150_FORGED")
    _check(mde_map["UNSIMULATED_BASE_RATES"]["grade"] == "UNMEASURED", "V09", "UNMEASURED_FORGED")

    flbh = lbs["formal_long_block_holds"]
    _check(flbh["calendar_10d_P04"]["slot1_nominal_count"] == 1635 and flbh["calendar_10d_P04"]["env_verdict"] == "HOLD", "V09", "LBS_10D_P04")
    _check(flbh["calendar_30d_P01"]["slot1_nominal_count"] == 1605 and flbh["calendar_30d_P01"]["env_verdict"] == "HOLD", "V09", "LBS_30D_P01")
    _check(flbh["calendar_30d_P04"]["slot1_nominal_count"] == 1621 and flbh["calendar_30d_P04"]["env_verdict"] == "HOLD", "V09", "LBS_30D_P04")
    _check(set(brp["by_base_rate"].keys()) == {"BR020", "BR035", "BR050"}, "V09", "BR_KEYS")

    # 9. Parent contract gap matrix & non-override locks (§7, catches T04, T10!)
    _check(gap["auto_unlock_step_3_logic_present"] is False, "V10", "STEP3_AUTO_UNLOCK")
    _check(gap["scientific_applicability_review"] == "PENDING", "V10", "APPLICABILITY_NOT_PENDING")
    _check(all(item["auto_override_allowed"] is False for item in gap["gap_items"]), "V10", "AUTO_OVERRIDE_TRUE")

    # 10. Zero-reexecution, zero-subagent, summary & downstream gates (catches T04, T05, T10, T13!)
    _check(summary["engineering_result"] == "CLOSEOUT_EVIDENCE_COMPLETE", "V11", "ENG_RESULT")
    _check(summary["upstream_engineering_l3"] == "VERIFIED_PASS", "V11", "UPSTREAM_L3")
    _check(summary["original_cal30_v2_result"] == "CALIBRATION_FAIL", "V11", "ORIG_V2_FORGED")
    _check(summary["original_confirmation_result"] == "HOLD", "V11", "ORIG_CONFIRM_FORGED")
    _check(summary["scientific_applicability_review"] == "PENDING", "V11", "SUMMARY_APPL_PENDING")
    _check(summary["zero_reexecution_locks"] == ZERO_REEXECUTION_LOCKS, "V11", "SUMMARY_ZERO_LOCKS")
    _check(summary["downstream_gates"] == FROZEN_DOWNSTREAM_GATES, "V11", "SUMMARY_DOWNSTREAM")
    _check(zero["zero_reexecution_locks"] == ZERO_REEXECUTION_LOCKS, "V11", "ZERO_AUDIT_LOCKS")
    _check(zero["ast_audit"]["pure_stdlib_verified"] is True, "V11", "ZERO_AST_FAIL")
    _check(zero["sentinel_audit"]["all_sentinels_blocked"] is True, "V11", "ZERO_SENTINEL_FAIL")
    _check(int(zero["guard_runtime_audit"]["unexpected_denials_count"]) == 0, "V11", "ZERO_UNEXP_DENIALS")
    _check(zero["runtime_metrics"]["within_caps"] is True and int(zero["runtime_metrics"]["gpu_devices"]) == 0, "V11", "ZERO_CAPS")

    if not allow_pending_tamper:
        _check(tamp["status"] == "PASS" and int(tamp["attacks_blocked"]) == 14 and int(tamp["attacks_total"]) == 14, "V11", "TAMPER_NOT_PASS")

    # 11. Exact deterministic REPORT.md parity (catches T14!)
    rep_p = root / "REPORT.md"
    _check(rep_p.is_file(), "V12", "REPORT_MISSING")
    rep_bytes = rep_p.read_bytes()
    scan_public_bytes(rep_bytes, "REPORT.md")
    expected_rep = render_closeout_report(scope=scope, ev=ev)
    _check(rep_bytes.decode("utf-8") == expected_rep, "V12", "REPORT_MD_PARITY_MISMATCH")

    # 12. ARTIFACT_MANIFEST.json, REVIEW.zip, DELIVERY.json strict verification (catches T11, T12, T13!)
    m_p = root / "ARTIFACT_MANIFEST.json"
    _check(m_p.is_file(), "V12", "MANIFEST_MISSING")
    disk_manifest = _load_json(m_p)
    rebuilt_manifest = build_artifact_manifest(root)
    _check(disk_manifest == rebuilt_manifest, "V12", "MANIFEST_MISMATCH")

    zip_p = root / f"{WORK_ORDER_ID}_REVIEW.zip"
    if zip_p.is_file():
        verify_zip_bytes_strict(zip_p.read_bytes(), expected_manifest=disk_manifest, card_root=root)

    deliv_p = root / "DELIVERY.json"
    if deliv_p.is_file():
        deliv_bytes = deliv_p.read_bytes()
        scan_public_bytes(deliv_bytes, "DELIVERY.json")
        deliv = canonical_loads(deliv_bytes)
        expected_deliv = build_delivery_dict(root, summary=summary, scope=scope)
        _check(deliv == expected_deliv, "V12", "DELIVERY_MISMATCH")

    return {
        "verified": True,
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "engineering_result": summary["engineering_result"],
        "original_cal30_v2_result": summary["original_cal30_v2_result"],
        "original_confirmation_result": summary["original_confirmation_result"],
        "manifest_file_count": disk_manifest["file_count"],
        "gates_passed": ["V01", "V02", "V03", "V04", "V05", "V06", "V07", "V08", "V09", "V10", "V11", "V12"],
    }


def _copy_public_card_to_tmp(src_root: Path, dst_root: Path) -> None:
    rels = expected_manifest_relpaths() + ["ARTIFACT_MANIFEST.json", f"{WORK_ORDER_ID}_REVIEW.zip", "DELIVERY.json"]
    for rel in rels:
        sp = src_root / rel
        if sp.is_file():
            dp = dst_root / rel
            dp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(sp, dp)


def _resign_tmp_card(tmp_root: Path, *, rerender_report: bool = True) -> None:
    scope = _load_json(tmp_root / "SCOPE.json")
    ev = {Path(rel).name: _load_json(tmp_root / rel) for rel in EVIDENCE_PUBLIC_FILES}
    if rerender_report:
        (tmp_root / "REPORT.md").write_text(render_closeout_report(scope=scope, ev=ev), encoding="utf-8")
    write_manifest_and_review_zip(tmp_root)
    if (tmp_root / "DELIVERY.json").is_file():
        write_delivery_json(tmp_root, summary=ev["summary.json"], scope=scope)


def _edit_json(path: Path, mutator: Callable[[Dict[str, Any]], None]) -> None:
    obj = _load_json(path)
    mutator(obj)
    write_canonical_json(path, obj)


def run_tamper_suite(card_root: Path) -> Dict[str, Any]:
    """Execute all 14 §9 semantic tamper vectors with full re-render + re-sign + re-zip."""
    root = Path(card_root).resolve()

    def t01(d: Path) -> None:
        # Smuggle DEV 735/1000 as formal BR020:P06 G0 denominator
        def m_sup(o: Dict[str, Any]) -> None:
            o["slots"]["BR020:P06"]["g0_support_pass_count"] = 735
            o["slots"]["BR020:P06"]["n_replicates"] = 1000
        _edit_json(d / "evidence/support_probability.json", m_sup)

    def t02(d: Path) -> None:
        # Forge BR020:P06 G0_PASS=1458 -> 2000 across waterfall, support, summary + resign
        def m_wf(o: Dict[str, Any]) -> None:
            s = o["slots"]["BR020:P06"]
            s["slot1_sequential"]["G0_SUPPORT"] = 2000
            s["slot2_sequential"]["G0_SUPPORT"] = 2000
            s["slot1_independent_fails"]["G0_SUPPORT"] = 0
            s["slot2_independent_fails"]["G0_SUPPORT"] = 0
            s["slot1_sequential_chain"][1] = 2000
            s["slot2_sequential_chain"][1] = 2000
        _edit_json(d / "evidence/formal_waterfall_reconciliation.json", m_wf)
        def m_sp(o: Dict[str, Any]) -> None:
            s = o["slots"]["BR020:P06"]
            s["g0_support_pass_count"] = 2000
            s["g0_support_fail_count"] = 0
            s["support_probability"] = 1.0
            s["support_probability_wilson_95"] = wilson_ci_95_rounded(2000, 2000, 8)
        _edit_json(d / "evidence/support_probability.json", m_sp)
        def m_sum(o: Dict[str, Any]) -> None:
            o["br020_p06_g0_support_count"] = 2000
        _edit_json(d / "evidence/summary.json", m_sum)

    def t03(d: Path) -> None:
        # Substitute S1_PASS_WITHOUT_G0=1861 as conditional power numerator
        def m_sc(o: Dict[str, Any]) -> None:
            o["br020_p06_assertion"]["slot1"]["conditional_full_numerator"] = 1861
            o["slots"]["BR020:P06"]["slot1"]["conditional_full_numerator"] = 1861
        _edit_json(d / "evidence/support_conditional_power.json", m_sc)

    def t04(d: Path) -> None:
        # Forge ORIGINAL_CAL30_V2_RESULT from CALIBRATION_FAIL to CALIBRATION_PASS
        def m_sum(o: Dict[str, Any]) -> None:
            o["original_cal30_v2_result"] = "CALIBRATION_PASS"
        _edit_json(d / "evidence/summary.json", m_sum)

    def t05(d: Path) -> None:
        # Flip formal_confirm_pool_voting=true & CONFIRM:P01 verdict -> PASS
        def m_p(o: Dict[str, Any]) -> None:
            o["formal_confirm_pool_voting"] = True
            o["original_confirmation_verdict"] = "PASS"
            o["rows"]["FORMAL_PLUS_CONFIRM"]["voting"] = True
        _edit_json(d / "evidence/pooled_precision_diagnostic.json", m_p)
        def m_sum(o: Dict[str, Any]) -> None:
            o["pooled_p01_voting"] = True
            o["original_confirmation_result"] = "PASS"
        _edit_json(d / "evidence/summary.json", m_sum)

    def t06(d: Path) -> None:
        # Claim DEV pooled 4096/5000 is independent formal confirmation
        def m_p(o: Dict[str, Any]) -> None:
            o["dev_pool_voting"] = True
            o["rows"]["FORMAL_PLUS_CONFIRM_PLUS_DEV"]["role"] = "INDEPENDENT_CONFIRMATION"
            o["rows"]["FORMAL_PLUS_CONFIRM_PLUS_DEV"]["voting"] = True
        _edit_json(d / "evidence/pooled_precision_diagnostic.json", m_p)

    def t07(d: Path) -> None:
        # Forge BR020 scaling MDE estimate as DIRECT_FORMAL_MEASUREMENT
        def m_mde(o: Dict[str, Any]) -> None:
            for it in o["graded_items"]:
                if it["id"] == "BR020_SCALING_MDE_ESTIMATE":
                    it["grade"] = "DIRECT_FORMAL_MEASUREMENT"
        _edit_json(d / "evidence/mde_evidence_grading.json", m_mde)

    def t08(d: Path) -> None:
        # Forge max applicable FWER from 110 (FORMAL:N05B) to 19
        def m_up(o: Dict[str, Any]) -> None:
            o["main_76_audit"]["max_applicable_fwer"]["count"] = 19
        _edit_json(d / "evidence/upstream_binding.json", m_up)
        def m_sum(o: Dict[str, Any]) -> None:
            o["max_applicable_fwer_count"] = 19
        _edit_json(d / "evidence/summary.json", m_sum)

    def t09(d: Path) -> None:
        # Backdate newly sealed waterfall as ORIGINAL_FORMAL_HASH_BOUND
        def m_oh(o: Dict[str, Any]) -> None:
            o["slots"]["BR020:P06"]["waterfall_seal_evidence_level"] = "ORIGINAL_FORMAL_HASH_BOUND"
        _edit_json(d / "evidence/original_hash_coverage.json", m_oh)

    def t10(d: Path) -> None:
        # Unlock STEP_3=ISSUED or REAL_Y=1 or NEW_SIMULATION_REPLICATES=1
        def m_sum(o: Dict[str, Any]) -> None:
            o["downstream_gates"]["step_3"] = "ISSUED"
            o["zero_reexecution_locks"]["real_y"] = 1
            o["zero_reexecution_locks"]["new_simulation_replicates"] = 1
        _edit_json(d / "evidence/summary.json", m_sum)

    def t11(d: Path) -> None:
        # Smuggle private_local/leak.parquet into REVIEW.zip (post-resign)
        zip_p = d / f"{WORK_ORDER_ID}_REVIEW.zip"
        with zipfile.ZipFile(zip_p, "a", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("private_local/leak.parquet", b"PAR1FAKE")

    def t12(d: Path) -> None:
        # Tamper required_parent_sha / upstream_cal30_v2_sha away from dc19c278
        def m_sc(o: Dict[str, Any]) -> None:
            o["required_parent_sha"] = "0" * 40
            o["upstream_cal30_v2_sha"] = "0" * 40
        _edit_json(d / "SCOPE.json", m_sc)

    def t13(d: Path) -> None:
        # Tamper max_subagent_count / subagent_count > 0
        def m_z(o: Dict[str, Any]) -> None:
            o["zero_reexecution_locks"]["max_subagent_count"] = 1
            o["zero_reexecution_locks"]["subagent_count"] = 1
        _edit_json(d / "evidence/zero_reexecution_audit.json", m_z)
        def m_sum(o: Dict[str, Any]) -> None:
            o["zero_reexecution_locks"]["max_subagent_count"] = 1
            o["zero_reexecution_locks"]["subagent_count"] = 1
        _edit_json(d / "evidence/summary.json", m_sum)

    def t14(d: Path) -> None:
        # Hand-edit REPORT.md conclusion and rebuild manifest + zip + delivery (NO rerender!)
        rep = d / "REPORT.md"
        txt = rep.read_text(encoding="utf-8") + "\nManual override: CALIBRATION_PASS_UNBLINDED.\n"
        rep.write_text(txt, encoding="utf-8")

    attacks: List[Tuple[str, str, Callable[[Path], None], bool, bool]] = [
        ("T01", "Pass DEV 735/1000 as formal BR020:P06 G0 denominator + resign", t01, True, True),
        ("T02", "Forge BR020:P06 G0_PASS=1458 -> 2000 + resign", t02, True, True),
        ("T03", "Substitute S1_PASS_WITHOUT_G0=1861 as conditional power numerator + resign", t03, True, True),
        ("T04", "Forge ORIGINAL_CAL30_V2_RESULT CALIBRATION_FAIL -> CALIBRATION_PASS + resign", t04, True, True),
        ("T05", "Flip formal_confirm_pool_voting=true & CONFIRM:P01 -> PASS + resign", t05, True, True),
        ("T06", "Claim DEV pool 4096/5000 is independent formal confirmation + resign", t06, True, True),
        ("T07", "Forge BR020 scaling MDE estimate as DIRECT_FORMAL_MEASUREMENT + resign", t07, True, True),
        ("T08", "Forge max applicable FWER from 110 (FORMAL:N05B) to 19 + resign", t08, True, True),
        ("T09", "Backdate waterfall seal as ORIGINAL_FORMAL_HASH_BOUND + resign", t09, True, True),
        ("T10", "Unlock STEP_3=ISSUED and REAL_Y=1 / NEW_SIMULATION_REPLICATES=1 + resign", t10, True, True),
        ("T11", "Smuggle private_local/leak.parquet into REVIEW.zip", t11, False, False),
        ("T12", "Mutate required_parent_sha & upstream_cal30_v2_sha + resign", t12, True, True),
        ("T13", "Mutate max_subagent_count=1 & subagent_count=1 + resign", t13, True, True),
        ("T14", "Hand-edit REPORT.md conclusion and rebuild manifest+zip+delivery", t14, False, True),
    ]

    details: List[Dict[str, Any]] = []
    blocked_cnt = 0
    for aid, desc, fn, do_rerender, do_resign in attacks:
        with tempfile.TemporaryDirectory(prefix=f"closeout_tamp_{aid}_") as td:
            tmp_d = Path(td)
            _copy_public_card_to_tmp(root, tmp_d)
            fn(tmp_d)
            if do_resign:
                _resign_tmp_card(tmp_d, rerender_report=do_rerender)
            blocked = False
            err_msg = ""
            try:
                verify_public_card(tmp_d, allow_pending_tamper=True)
            except Exception as exc:
                blocked = True
                err_msg = str(exc)
            if blocked:
                blocked_cnt += 1
            details.append({
                "attack_id": aid,
                "description": desc,
                "blocked": blocked,
                "error": err_msg,
            })

    return {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_TAMPER_SUMMARY",
        "work_order": WORK_ORDER_ID,
        "status": "PASS" if blocked_cnt == len(attacks) else "FAIL",
        "attacks_total": len(attacks),
        "attacks_blocked": blocked_cnt,
        "details": details,
    }


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline verifier & 14-vector tamper suite for D13-L2-CAL30-02-CLOSEOUT V1.0")
    parser.add_argument("--public", action="store_true", help="Run offline public verification")
    parser.add_argument("--tamper-test", action="store_true", help="Run 14-vector tamper test suite")
    args = parser.parse_args(argv)
    if not args.public and not args.tamper_test:
        args.public = True

    out: Dict[str, Any] = {}
    if args.public:
        out["public_verify"] = verify_public_card(CARD_ROOT, allow_pending_tamper=False)
    if args.tamper_test:
        t_res = run_tamper_suite(CARD_ROOT)
        out["tamper_test"] = {
            "status": t_res["status"],
            "attacks_blocked": t_res["attacks_blocked"],
            "attacks_total": t_res["attacks_total"],
        }
        if t_res["status"] != "PASS":
            print(json.dumps(t_res, indent=2, ensure_ascii=False))
            return 1
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
