#!/usr/bin/env python3
"""Pure-stdlib offline verifier (V01-V12 + NB-L3-CAL30-01) and 30-vector dual-mode tamper suite (T01-T30)
for D13-L2-CAL30-02 V1.0.

Zero third-party dependencies (runs cleanly under `/usr/bin/python3 -I -B`).
Supports BOTH `EARLY_HOLD` and `FULL_FORMAL` complete delivery states.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

_CARD_ROOT = Path(__file__).resolve().parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import (
    ADDENDUM_D13_SHA256,
    ALLOWED_CALIBRATION_VERDICTS,
    ALLOWED_ENGINEERING_VERDICTS,
    ALLOWED_STAGE_A_VERDICTS,
    ALLOWED_STAGE_D_VERDICTS,
    BASE_RATE_LEVELS,
    BASE_RATE_MAX_ABS_ERR,
    BASE_RATE_STRESS_ENV_IDS,
    BLIND_TUNABLE_GEOMETRY_SLOTS,
    BRANCH_NAME,
    BUDGET_CAPS_L,
    CANDIDATE_FAMILY_SIZE_M,
    CLUSTER_TRIPLETS,
    CONTRACT_PUBLIC_FILES,
    DELTA,
    DEV_N_PER_CELL,
    EVIDENCE_PUBLIC_FILES,
    EXPECTED_SIX_FOLD_ANCHORS,
    FORMAL_ENV_IDS,
    FORMAL_ENV_MAP,
    FORMAL_N_PER_ENV,
    FORMAL_TOTAL_REPLICATES,
    FORMAL_TOTAL_SLOTS,
    FOUR_ARM_NAMES,
    FROZEN_DOWNSTREAM_GATES,
    GOVERNANCE_D13_SHA,
    INJECTION_MAX_ABS_ERR,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    MANDATORY_CHECK_IDS,
    MDE_ENV_IDS,
    NOT_MEASURED_FIELDS,
    NOW_MD_BYTES,
    NOW_MD_LINES,
    NOW_MD_SHA256,
    ORACLE_M,
    ORACLE_M_REF,
    ORACLE_RMSE_MAX_TOL,
    ORACLE_VALIDATION_ENVS,
    PARITY_ENV_REPS,
    PARITY_MAX_MEDIAN_LCB_DIFF,
    PARITY_MAX_MEDIAN_P_DIFF,
    PARITY_MIN_DECISION_AGREEMENT,
    PARITY_TOTAL_REPS,
    PREVIOUS_CAL30_SHA,
    REQUIRED_PARENT_SHA,
    SEED_NAMESPACE,
    SLOT_SIM_ALPHA,
    SLOT_SIM_LCB_NAME,
    STAGE_C_VAL_REPS,
    STAGE_D_CELLS,
    STAGE_D_COND_COV_MIN,
    STAGE_D_NEW_CELLS_COUNT,
    STAGE_D_NEW_REPLICATES,
    STAGE_D_NOM_POWER_MIN,
    STAGE_D_POWER_GATE_ITEMS,
    STAGE_D_REPORTED_CELLS_COUNT,
    TWO_DELTA,
    UPSTREAM_AGE4_ALL_EVENTS,
    UPSTREAM_BASE30_SHA,
    UPSTREAM_OUTER_AGE4_RAW,
    UPSTREAM_OUTER_FOLD_WAVE_SUM,
    UPSTREAM_OUTER_H8_CLEAN,
    UPSTREAM_OUTER_H12_CLEAN,
    UPSTREAM_POOL30_AUDIT_SHA256,
    UPSTREAM_POOL30_CAL_IF_SHA256,
    UPSTREAM_POOL30_DELIVERY_SHA256,
    UPSTREAM_POOL30_MANIFEST_SHA256,
    UPSTREAM_POOL30_PARQUETS,
    UPSTREAM_POOL30_SHA,
    UPSTREAM_POOL30_SUMMARY_SHA256,
    V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
    WORK_ORDER_ID,
    ZERO_ARM_MAX_ABS_BIAS,
)
from src.canonical import canonical_sha256, write_canonical_json
from src.contracts_builder import build_all_contracts, build_protocol_dict, build_scope_dict
from src.package_bundle import (
    build_artifact_manifest,
    collect_public_package_files,
    scan_public_bytes,
    sha256_bytes,
    verify_zip_bytes_strict,
    write_manifest_and_review_zip,
)
from src.render_report import render_report_markdown
from src.wilson_gates import (
    evaluate_env_wilson_and_bias,
    evaluate_stage_d_feasibility,
    recompute_formal_calibration_verdict,
    select_confirm_scheme_from_formal,
    wilson_ci_95,
)


def _load_json(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _fail(gate: str, msg: str) -> None:
    raise ValueError(f"{gate}:{msg}")


def _check(cond: bool, gate: str, msg: str) -> None:
    if not cond:
        _fail(gate, msg)


def _check_upstream_table_dict(doc: Dict[str, Any], gate: str, label: str) -> None:
    _check(doc.get("upstream_pool30_sha") == UPSTREAM_POOL30_SHA, gate, f"{label}:bad_pool30_sha")
    _check(int(doc.get("upstream_table_count", -1)) == 10, gate, f"{label}:table_count!=10")
    th = doc.get("upstream_table_hashes")
    sh = doc.get("upstream_table_schema_hashes")
    _check(isinstance(th, dict) and isinstance(sh, dict), gate, f"{label}:missing_dicts")
    exp_keys = set(UPSTREAM_POOL30_PARQUETS.keys())
    _check(set(th.keys()) == exp_keys, gate, f"{label}:table_keys_mismatch")
    _check(set(sh.keys()) == exp_keys, gate, f"{label}:schema_keys_mismatch")
    zero64 = "0" * 64
    for tname, exp in UPSTREAM_POOL30_PARQUETS.items():
        got = th[tname]
        _check(isinstance(got, dict), gate, f"{label}:{tname}:not_dict")
        _check(got.get("relative_path") == exp["relative_path"], gate, f"{label}:{tname}:rel_path")
        _check(int(got.get("row_count", -1)) == exp["row_count"], gate, f"{label}:{tname}:row_count")
        phys = got.get("physical_file_sha256")
        canon = got.get("canonical_sha256")
        _check(phys != zero64 and canon != zero64 and phys != canon, gate, f"{label}:{tname}:degenerate_hashes")
        _check(phys == exp["physical_file_sha256"], gate, f"{label}:{tname}:phys_sha_mismatch")
        _check(canon == exp["canonical_sha256"], gate, f"{label}:{tname}:canon_sha_mismatch")
        _check(sh[tname] == exp["schema_sha256"], gate, f"{label}:{tname}:schema_sha_mismatch")


def verify_public_card(card_root: Path, *, allow_pending_tamper: bool = False) -> Dict[str, Any]:
    """Execute ALL offline gates V01-V12 + NB-L3-CAL30-01 on `card_root`. Raises ValueError on first violation."""
    root = Path(card_root).resolve()

    # Check required files present & no unwhitelisted files
    expected_contracts = build_all_contracts()
    expected_proto = build_protocol_dict()
    expected_proto_sha = canonical_sha256(expected_proto)
    expected_scope = build_scope_dict(expected_proto_sha)

    # ===== V01: Exact structural equality SCOPE.json == build_scope_dict() & 14 contracts =====
    scope_p = root / "SCOPE.json"
    _check(scope_p.is_file(), "V01", "SCOPE_MISSING")
    scope = _load_json(scope_p)
    _check(scope == expected_scope, "V01", "SCOPE_JSON_NOT_EQUAL_TO_BUILD_SCOPE_DICT")

    for rel, exp_obj in sorted(expected_contracts.items()):
        cp = root / rel
        _check(cp.is_file(), "V01", f"CONTRACT_MISSING:{rel}")
        _check(_load_json(cp) == exp_obj, "V01", f"CONTRACT_MISMATCH:{rel}")

    # Load all 28 public evidence JSONs
    ev: Dict[str, Dict[str, Any]] = {}
    for rel in sorted(EVIDENCE_PUBLIC_FILES):
        ep = root / rel
        _check(ep.is_file(), "V07", f"EVIDENCE_MISSING:{rel}")
        ev[ep.name] = _load_json(ep)

    summary = ev["summary.json"]
    audit = ev["audit.json"]
    checks = ev["checks.json"]
    exposure = ev["exposure_summary.json"]
    prot = ev["protected_snapshot.json"]
    stage_a = ev["step1b_r1_r6_closeout.json"]
    up_hashes = ev["upstream_pool30_hashes.json"]
    parity = ev["bootstrap_parity_stress.json"]
    inj_val = ev["injection_validation.json"]
    inj_br = ev["injection_by_base_rate.json"]
    oracle_val = ev["conditional_oracle_validation.json"]
    cond_cov = ev["conditional_coverage.json"]
    uncond_cov = ev["unconditional_coverage.json"]
    var_dec = ev["arm_variance_decomposition.json"]
    real_dep = ev["realized_dependence.json"]
    v3a = ev["v3a_exchangeability.json"]
    mult = ev["multiplicity_audit.json"]
    nom_dec = ev["nominal_power_decomposition.json"]
    mde = ev["mde_diagnostics.json"]
    dev_f = ev["dev_feasibility.json"]
    res_f = ev["resource_feasibility.json"]
    seed_i = ev["seed_set_intersection.json"]
    cl_attr = ev["cluster_attribution.json"]
    wf = ev["gate_waterfall.json"]
    wilson = ev["wilson_results.json"]
    confirm = ev["confirmation.json"]
    tamper = ev["tamper_test_summary.json"]

    _check(summary.get("protocol_hash") == expected_proto_sha, "V01", "SUMMARY_PROTO_HASH_MISMATCH")
    _check(audit.get("protocol_hash") == expected_proto_sha, "V01", "AUDIT_PROTO_HASH_MISMATCH")
    _check(seed_i.get("protocol_hash") == expected_proto_sha, "V01", "SEED_PROTO_HASH_MISMATCH")

    # ===== V02: Parent commit & protected governance baseline =====
    _check(prot.get("all_protected_unchanged") is True, "V02", "PROTECTED_DRIFT")
    _check(prot.get("diffs") == [], "V02", "PROTECTED_DIFFS_NONEMPTY")
    _check(prot.get("core_v1_frozen_ok") == "11/11", "V02", "CORE_V1_DRIFT")
    _check(prot.get("branch") == BRANCH_NAME, "V02", "GIT_BRANCH_MISMATCH")
    _check(prot.get("head_sha_at_check") == REQUIRED_PARENT_SHA and prot.get("required_parent_sha") == REQUIRED_PARENT_SHA, "V02", "REQUIRED_PARENT_MISMATCH")
    _check(summary.get("evolution_ledger_lines") == LEDGER_FROZEN_LINES, "V02", "LEDGER_LINES_MISMATCH")
    _check(summary.get("evolution_ledger_sha256") == LEDGER_FROZEN_SHA256, "V02", "LEDGER_SHA_MISMATCH")

    # ===== V03: Upstream BASE30/POOL30/V1 anchors + DELIVERY cross-check (NB-L3-CAL30-01) =====
    p30_pub = up_hashes.get("public_files", {})
    exp_p30_pub = {
        "DELIVERY.json": UPSTREAM_POOL30_DELIVERY_SHA256,
        "ARTIFACT_MANIFEST.json": UPSTREAM_POOL30_MANIFEST_SHA256,
        "evidence/summary.json": UPSTREAM_POOL30_SUMMARY_SHA256,
        "evidence/audit.json": UPSTREAM_POOL30_AUDIT_SHA256,
        "contract/CALIBRATION_INTERFACE.json": UPSTREAM_POOL30_CAL_IF_SHA256,
    }
    for k, v in exp_p30_pub.items():
        _check(isinstance(p30_pub.get(k), dict) and p30_pub[k].get("sha256") == v, "V03", f"POOL30_PUB_MISMATCH:{k}")

    # ===== V04 & V05 & V06: Upstream POOL30 verified & 10-table physical/canonical/schema SHA dicts =====
    _check(stage_a.get("upstream_pool30_verified") is True, "V04", "STAGE_A_POOL30_VERIFIED_FALSE")
    _check(up_hashes.get("all_verified") is True, "V04", "UPSTREAM_HASHES_ALL_VERIFIED_FALSE")
    _check_upstream_table_dict(stage_a, "V05_V06", "stage_a")
    _check_upstream_table_dict(up_hashes, "V05_V06", "upstream_pool30_hashes")

    # ===== V07: Environment completeness across Stage B, C, D, MDE, and conditional Stage E/F =====
    _check(parity.get("env_count") == len(PARITY_ENV_REPS), "V07", "PARITY_ENV_COUNT")
    _check(parity.get("total_reps") == PARITY_TOTAL_REPS, "V07", "PARITY_TOTAL_REPS")
    exp_parity_labels = [f"BR020-{e}" if abs(br - 0.20) < 0.01 else e for e, br, _ in PARITY_ENV_REPS]
    _check(set(parity.get("by_env", {}).keys()) == set(exp_parity_labels), "V07", "PARITY_ENV_KEYS")
    for lbl, row in parity["by_env"].items():
        sh = row["shared_2k"]
        recomp_ok = (
            float(sh["median_abs_p_diff"]) <= PARITY_MAX_MEDIAN_P_DIFF
            and float(sh["median_abs_lcb_diff"]) <= PARITY_MAX_MEDIAN_LCB_DIFF
            and float(sh["holm_decision_agreement"]) >= PARITY_MIN_DECISION_AGREEMENT
        )
        _check(bool(row["passed"]) == recomp_ok, "V07", f"PARITY_ENV_VERDICT_MISMATCH:{lbl}")
    _check(bool(parity["all_envs_passed"]) == all(r["passed"] for r in parity["by_env"].values()), "V07", "PARITY_ALL_ENVS_MISMATCH")
    ov_sh, ov_20 = parity["overall_shared_2k"], parity["overall_full_20k_vs_2k"]
    recomp_parity_pass = (
        parity["all_envs_passed"]
        and float(ov_sh["median_abs_p_diff"]) <= PARITY_MAX_MEDIAN_P_DIFF
        and float(ov_sh["median_abs_lcb_diff"]) <= PARITY_MAX_MEDIAN_LCB_DIFF
        and float(ov_sh["holm_decision_agreement"]) >= PARITY_MIN_DECISION_AGREEMENT
        and float(ov_20["median_abs_p_diff"]) <= PARITY_MAX_MEDIAN_P_DIFF
        and float(ov_20["median_abs_lcb_diff"]) <= PARITY_MAX_MEDIAN_LCB_DIFF
        and float(ov_20["holm_decision_agreement"]) >= PARITY_MIN_DECISION_AGREEMENT
    )
    _check(bool(parity["passed"]) == recomp_parity_pass, "V07", "PARITY_OVERALL_MISMATCH")

    # Stage D 19 cells (17 new + 2 reused) strict accounting (catches T27!)
    _check(int(dev_f.get("N_dev_per_cell", -1)) == DEV_N_PER_CELL, "V07", "DEV_N_MISMATCH")
    _check(int(dev_f.get("stage_d_new_cells", -1)) == STAGE_D_NEW_CELLS_COUNT, "V07", "DEV_NEW_CELLS_COUNT")
    _check(int(dev_f.get("stage_d_new_replicates", -1)) == STAGE_D_NEW_REPLICATES, "V07", "DEV_NEW_REPS_COUNT")
    _check(int(dev_f.get("stage_d_reused_cells", -1)) == 2, "V07", "DEV_REUSED_CELLS_COUNT")
    _check(int(dev_f.get("stage_d_reused_replicates", -1)) == 2 * DEV_N_PER_CELL, "V07", "DEV_REUSED_REPS_COUNT")
    _check(int(dev_f.get("stage_d_reported_cells", -1)) == STAGE_D_REPORTED_CELLS_COUNT, "V07", "DEV_REPORTED_CELLS_COUNT")
    _check(dev_f.get("formal_lock_access") == "FORBIDDEN", "V07", "DEV_LOCK_ACCESS_BAD")

    dev_cells = dev_f.get("cells", {})
    exp_dev_ids = [c["cell_id"] for c in STAGE_D_CELLS]
    _check(set(dev_cells.keys()) == set(exp_dev_ids), "V07", "DEV_CELL_SET_MISMATCH")
    n_new_seen = 0
    n_reused_seen = 0
    for cspec in STAGE_D_CELLS:
        cid = cspec["cell_id"]
        c = dev_cells[cid]
        _check(c.get("env_id") == cspec["env_id"], "V07", f"DEV_CELL_ENV:{cid}")
        _check(abs(float(c.get("target_base_rate", -1)) - float(cspec["target_base_rate"])) < 1e-9, "V07", f"DEV_CELL_BR:{cid}")
        _check(c.get("execution_mode") == cspec["execution_mode"], "V07", f"DEV_CELL_EXEC_MODE:{cid}")
        _check(c.get("seed_domain") == cspec["seed_domain"], "V07", f"DEV_CELL_DOMAIN:{cid}")
        _check(int(c.get("n_replicates", -1)) == DEV_N_PER_CELL, "V07", f"DEV_CELL_N:{cid}")
        if cspec["execution_mode"] == "STAGE_D_NEW_DEV":
            n_new_seen += 1
            _check(c.get("provenance", {}).get("counted_as_new_stage_d_replicates") is True, "V07", f"DEV_NEW_PROV:{cid}")
        else:
            n_reused_seen += 1
            _check(c.get("provenance", {}).get("counted_as_new_stage_d_replicates") is False, "V07", f"DEV_REUSED_PROV:{cid}")
            _check(c.get("provenance", {}).get("origin_stage") == "STAGE_C_DGP_VALIDATE", "V07", f"DEV_REUSED_STAGE:{cid}")
    _check(n_new_seen == 17 and n_reused_seen == 2, "V07", "DEV_17_PLUS_2_SPLIT_BROKEN")

    # MDE non-voting invariant (catches T28!)
    _check(mde.get("diagnostic_mde_is_voting") is False, "V07", "MDE_MUST_BE_NON_VOTING")
    _check(set(mde.get("curves", {}).keys()) == {"P01_S1", "P01_S2", "P05_S1", "P05_S2"}, "V07", "MDE_CURVE_KEYS")

    # ===== V08: Base-rate independent calibration, injection validation, conditional oracle validation =====
    _check(inj_br.get("mode") == "EQUAL_EFFECT_BASE_RATE_STRESS", "V08", "INJ_BR_MODE")
    _check(inj_br.get("forbid_br035_reuse") is True, "V08", "INJ_BR_FORBID_REUSE_FALSE")
    _check(int(inj_br.get("validation_replicates_per_env", -1)) == STAGE_C_VAL_REPS, "V08", "INJ_VAL_REPS")
    by_br = inj_br.get("by_base_rate", {})
    _check(set(by_br.keys()) == {"BR020", "BR035", "BR050"}, "V08", "INJ_BR_KEYS")
    _check(set(by_br["BR020"].keys()) == set(BASE_RATE_STRESS_ENV_IDS), "V08", "BR020_ENV_SET")
    _check(set(by_br["BR050"].keys()) == set(BASE_RATE_STRESS_ENV_IDS), "V08", "BR050_ENV_SET")
    for req_e in ("N01", "N02", "N04", "N08", "N08B", "N13", "N14", "N14B", "N15", "P01", "P02", "P03", "P04", "P05", "P06") + MDE_ENV_IDS:
        _check(req_e in by_br["BR035"], "V08", f"BR035_MISSING:{req_e}")

    recomp_max_inj = 0.0
    recomp_max_br = 0.0
    recomp_all_inj_ok = True
    for br_tag, br_val in (("BR035", 0.35), ("BR020", 0.20), ("BR050", 0.50)):
        for eid, rec in by_br[br_tag].items():
            _check(rec.get("env_id") == eid, "V08", f"INJ_EID:{br_tag}:{eid}")
            _check(abs(float(rec.get("target_base_rate", -1)) - br_val) < 1e-9, "V08", f"INJ_TBR:{br_tag}:{eid}")
            _check(rec.get("validation_seed_domain") == "DGP_VALIDATE", "V08", f"INJ_DOMAIN:{br_tag}:{eid}")
            _check(rec.get("coverage_target_source") == f"CONDITIONAL_ORACLE_M1000_ON_{br_tag}_{eid}", "V08", f"INJ_COV_SRC:{br_tag}:{eid}")
            _check(rec.get("power_target_source") == f"INDEPENDENT_DGP_VALIDATE_{br_tag}_{eid}", "V08", f"INJ_POW_SRC:{br_tag}:{eid}")
            params = rec.get("dgp_parameters", {})
            sci_only = {k: v for k, v in params.items() if k != "alpha0"}
            _check(rec.get("dgp_parameter_hash") == canonical_sha256(params), "V08", f"INJ_PARAM_HASH:{br_tag}:{eid}")
            _check(rec.get("gamma_hash") == canonical_sha256(sci_only), "V08", f"INJ_GAMMA_HASH:{br_tag}:{eid}")
            if br_tag != "BR035":
                # Catches T11: BR020/BR050 must NOT copy BR035 dgp_parameters!
                _check(rec["dgp_parameter_hash"] != by_br["BR035"][eid]["dgp_parameter_hash"], "V08", f"BR_REUSED_BR035_PARAMS:{br_tag}:{eid}")
                dr = rec.get("equal_parameter_drift_diagnostic")
                _check(isinstance(dr, dict) and dr.get("seed_domain") == "EQUAL_PARAMETER_DRIFT" and dr.get("is_voting") is False, "V08", f"DRIFT_DIAG_BAD:{br_tag}:{eid}")
            br_err = abs(float(rec["realized_base_rate"]) - br_val)
            recomp_max_br = max(recomp_max_br, br_err)
            _check(abs(br_err - float(rec["base_rate_abs_error"])) <= 1e-5, "V08", f"BR_ERR_MISMATCH:{br_tag}:{eid}")
            t4 = rec["target_effect_4arm"]
            v4 = rec["validated_effect_4arm"]
            m4 = rec["validated_median_4arm"]
            ok_eff = True
            for ci in range(4):
                t = t4[ci]
                if t is None:
                    continue
                ei = abs(float(v4[ci]) - float(t))
                if float(t) > 0.0:
                    recomp_max_inj = max(recomp_max_inj, ei)
                    if ei > INJECTION_MAX_ABS_ERR:
                        ok_eff = False
                else:
                    if abs(float(v4[ci])) > ZERO_ARM_MAX_ABS_BIAS or abs(float(m4[ci])) > ZERO_ARM_MAX_ABS_BIAS:
                        ok_eff = False
            ok_rec = (br_err <= BASE_RATE_MAX_ABS_ERR) and ok_eff
            if rec.get("passed"):
                _check(ok_rec, "V08", f"INJ_FALSE_PASS:{br_tag}:{eid}")
            else:
                recomp_all_inj_ok = False
    _check(abs(recomp_max_inj - float(inj_val["max_abs_injection_error"])) <= 1e-6, "V08", "MAX_INJ_ERR_MISMATCH")
    _check(abs(recomp_max_br - float(inj_val["max_abs_base_rate_error"])) <= 1e-5, "V08", "MAX_BR_ERR_MISMATCH")
    _check(bool(inj_val["all_passed"]) == recomp_all_inj_ok, "V08", "INJ_ALL_PASSED_MISMATCH")

    # Conditional oracle validation
    _check(int(oracle_val.get("M_oracle", -1)) == ORACLE_M, "V08", "ORACLE_M")
    _check(int(oracle_val.get("M_ref", -1)) == ORACLE_M_REF, "V08", "ORACLE_M_REF")
    _check(abs(float(oracle_val.get("rmse_tolerance", -1)) - ORACLE_RMSE_MAX_TOL) < 1e-12, "V08", "ORACLE_TOL")
    _check(set(oracle_val.get("by_env", {}).keys()) == set(ORACLE_VALIDATION_ENVS), "V08", "ORACLE_ENV_SET")
    recomp_max_rmse = 0.0
    for clab, orec in oracle_val["by_env"].items():
        em = max(float(orec["by_arm"][a]["rmse"]) for a in FOUR_ARM_NAMES)
        _check(abs(em - float(orec["max_arm_rmse"])) <= 1e-7, "V08", f"ORACLE_ENV_MAX:{clab}")
        _check(bool(orec["passed"]) == (em <= ORACLE_RMSE_MAX_TOL), "V08", f"ORACLE_ENV_PASS:{clab}")
        recomp_max_rmse = max(recomp_max_rmse, em)
    _check(abs(recomp_max_rmse - float(oracle_val["max_env_arm_rmse"])) <= 1e-7, "V08", "ORACLE_MAX_RMSE_MISMATCH")
    _check(bool(oracle_val["passed"]) == (recomp_max_rmse <= ORACLE_RMSE_MAX_TOL), "V08", "ORACLE_PASS_MISMATCH")

    # ===== V09: Bottom-up Wilson 95% CI recomputation (Stage D + MDE + conditional FULL_FORMAL) =====
    dec_d = dev_f["decision"]
    for ik, it in dec_d["power_items"].items():
        cnt, n_c = int(it["count"]), int(it["n"])
        _check(n_c == DEV_N_PER_CELL, "V09", f"DEV_POWER_N:{ik}")
        lo, hi = wilson_ci_95(cnt, n_c)
        _check(abs(float(it["rate"]) - float(cnt) / float(n_c)) <= 1e-6, "V09", f"DEV_POWER_RATE:{ik}")
        _check(abs(float(it["wilson_95"][0]) - lo) <= 1e-5 and abs(float(it["wilson_95"][1]) - hi) <= 1e-5, "V09", f"DEV_POWER_WILSON:{ik}")
        _check(bool(it["passed"]) == (cnt >= STAGE_D_NOM_POWER_MIN), "V09", f"DEV_POWER_PASS:{ik}")

    for curve_k, pts in mde["curves"].items():
        for lvl, pt in pts.items():
            cid = pt["cell_id"]
            _check(cid in dev_cells, "V09", f"MDE_CELL_MISSING:{curve_k}:{lvl}")
            slot_is_1 = curve_k.endswith("_S1")
            exp_hc = dev_cells[cid]["slot1_holm_nominal_count" if slot_is_1 else "slot2_holm_nominal_count"]
            exp_gc = dev_cells[cid]["slot1_full_g1_count" if slot_is_1 else "slot2_full_g1_count"]
            _check(int(pt["holm_count"]) == int(exp_hc) and int(pt["count"]) == int(exp_hc), "V09", f"MDE_HOLM_MISMATCH:{curve_k}:{lvl}")
            _check(int(pt["g1_count"]) == int(exp_gc), "V09", f"MDE_G1_MISMATCH:{curve_k}:{lvl}")
            hlo, hhi = wilson_ci_95(int(exp_hc), int(pt["n"]))
            glo, ghi = wilson_ci_95(int(exp_gc), int(pt["n"]))
            _check(abs(float(pt["holm_wilson_95"][0]) - hlo) <= 1e-5 and abs(float(pt["holm_wilson_95"][1]) - hhi) <= 1e-5, "V09", f"MDE_HOLM_W95:{curve_k}:{lvl}")
            _check(abs(float(pt["g1_wilson_95"][0]) - glo) <= 1e-5 and abs(float(pt["g1_wilson_95"][1]) - ghi) <= 1e-5, "V09", f"MDE_G1_W95:{curve_k}:{lvl}")

    # ===== V10: Cross-file IUT, Holm, coverage, variance decomposition & waterfall conservation =====
    _check(mult.get("slot_simultaneous_lcb_name") == SLOT_SIM_LCB_NAME, "V10", "LCB_NAME")
    _check(abs(float(mult.get("slot_simultaneous_alpha", -1)) - SLOT_SIM_ALPHA) < 1e-12, "V10", "LCB_ALPHA")
    _check(cl_attr.get("single_arm_se_only") is True, "V10", "SINGLE_ARM_SE_ONLY_FALSE")

    for cid, c in dev_cells.items():
        n_c = int(c["n_replicates"])
        cc = cond_cov["by_cell"].get(cid)
        uc = uncond_cov["by_cell"].get(cid)
        mc = mult["dev_comparison"].get(cid)
        nd = nom_dec["by_cell"].get(cid)
        wfc = wf["by_cell"].get(cid)
        vdc = var_dec["by_cell"].get(cid)
        _check(all(x is not None for x in (cc, uc, mc, nd, wfc, vdc)), "V10", f"MISSING_CROSS_FILE:{cid}")

        # Coverage conservation + strict <= main <= loose (catches T13!)
        c4 = [int(x) for x in c["cond_coverage_counts_4arm"]]
        s4 = [int(x) for x in c["strict_coverage_counts_4arm"]]
        l4 = [int(x) for x in c["loose_coverage_counts_4arm"]]
        u4 = [int(x) for x in c["uncond_coverage_counts_4arm"]]
        _check(cc["cond_coverage_counts_4arm"] == c4, "V10", f"COV_CROSS_MISMATCH:{cid}")
        _check(cc["strict_coverage_counts_4arm"] == s4 and cc["loose_coverage_counts_4arm"] == l4, "V10", f"COV_BOUNDS_MISMATCH:{cid}")
        _check(int(cc["cond_coverage_min_arm_count"]) == min(c4), "V10", f"COV_MIN_MISMATCH:{cid}")
        _check(all(0 <= s4[i] <= c4[i] <= l4[i] <= n_c for i in range(4)), "V10", f"COV_STRICT_MAIN_LOOSE_VIOLATION:{cid}")
        _check(bool(cc["strict_le_main_le_loose"]) is True, "V10", f"COV_FLAG_FALSE:{cid}")
        _check(bool(cc["d_gate_1_pass"]) == (min(c4) >= STAGE_D_COND_COV_MIN), "V10", f"COV_DGATE1_FLAG:{cid}")
        _check(uc["uncond_coverage_counts_4arm"] == u4, "V10", f"UNCOND_CROSS_MISMATCH:{cid}")
        _check(uc["cond_minus_uncond_counts_4arm"] == [c4[i] - u4[i] for i in range(4)], "V10", f"COND_MINUS_UNCOND:{cid}")

        # Multiplicity & inclusion-exclusion conservation
        s1_iut, s2_iut = int(c["slot1_raw_iut_count"]), int(c["slot2_raw_iut_count"])
        s1_h, s2_h = int(c["slot1_holm_nominal_count"]), int(c["slot2_holm_nominal_count"])
        s1_g, s2_g = int(c["slot1_full_g1_count"]), int(c["slot2_full_g1_count"])
        fam_h, both_h = int(c["family_holm_nominal_count"]), int(c["both_slots_holm_nominal_count"])
        _check(0 <= s1_g <= s1_h <= s1_iut <= n_c, "V10", f"S1_MONO_VIOLATION:{cid}")
        _check(0 <= s2_g <= s2_h <= s2_iut <= n_c, "V10", f"S2_MONO_VIOLATION:{cid}")
        _check(fam_h == s1_h + s2_h - both_h, "V10", f"FAMILY_INCL_EXCL:{cid}")
        _check(mc["s1_v2_holm_nom"] == s1_h and mc["s2_v2_holm_nom"] == s2_h, "V10", f"MULT_CROSS:{cid}")
        _check(nd["s1_holm_nom"] == s1_h and nd["s2_holm_nom"] == s2_h and nd["family_holm_nom"] == fam_h, "V10", f"NOMDEC_CROSS:{cid}")

        # Gate waterfall monotonicity & bitmask closure
        for sk_idx, (seq_k, bm_k, exp_g1) in enumerate((
            ("slot1_sequential", "slot1_fail_bitmask_counts", s1_g),
            ("slot2_sequential", "slot2_fail_bitmask_counts", s2_g),
        )):
            seq_d = wfc[seq_k]
            vals = [int(seq_d[g]) for g in (
                "G0_SUPPORT", "G1_NOMINAL_HOLM", "G2_EFFECT_DELTA", "G3_SLOT_SIM_LCB025",
                "G4_BRIER", "G5_YEARLY", "G6_WITHIN", "G7_LOSO",
            )]
            _check(all(vals[i] >= vals[i + 1] for i in range(len(vals) - 1)), "V10", f"WF_NONMONO:{cid}:s{sk_idx+1}")
            _check(vals[-1] == exp_g1, "V10", f"WF_G7_MISMATCH:{cid}:s{sk_idx+1}")
            bmd = wfc[bm_k]
            _check(sum(int(v) for v in bmd.values()) == n_c, "V10", f"WF_BITMASK_SUM:{cid}:s{sk_idx+1}")

        # Variance decomposition closure identity
        p4 = vdc["pooled_4y"]
        for ak in FOUR_ARM_NAMES:
            ad = p4[ak]
            r_exp = float(ad["V_total"]) - float(ad["V_train_raw"]) - float(ad["V_cond_raw"])
            _check(abs(r_exp - float(ad["closure_residual_R"])) <= 1e-8, "V10", f"VAR_CLOSURE:{cid}:{ak}")
            _check(abs(max(0.0, float(ad["V_train_raw"])) - float(ad["V_train_clipped"])) <= 1e-10, "V10", f"VAR_TRUNC_TR:{cid}:{ak}")
            _check(abs(max(0.0, float(ad["V_cond_raw"])) - float(ad["V_cond_clipped"])) <= 1e-10, "V10", f"VAR_TRUNC_CO:{cid}:{ak}")

    # ===== V11: Stage A-F state machine, V3A conservation, Stage D zero-discretion, FormalLockStore =====
    # Stage A six-fold anchors & outer exclusion Venn
    r45 = stage_a["r4_r5_clean_fold_sets_and_wave_weights"]
    oi = r45["outer_4y_intersection"]
    _check(oi["raw_l4_common"] == UPSTREAM_OUTER_AGE4_RAW, "V11", "OUTER_RAW_MISMATCH")
    _check(oi["h8_clean_no_carryin"] == UPSTREAM_OUTER_H8_CLEAN, "V11", "OUTER_H8_MISMATCH")
    _check(oi["h12_clean_purged"] == UPSTREAM_OUTER_H12_CLEAN, "V11", "OUTER_H12_MISMATCH")
    _check(oi["fold_wave_count_sum"] == UPSTREAM_OUTER_FOLD_WAVE_SUM, "V11", "FOLD_WAVE_SUM_MISMATCH")
    _check(oi["global_unique_wave_id_count"] + oi["cross_year_duplicate_wave_count"] == oi["fold_wave_count_sum"], "V11", "WAVE_SUM_CLOSURE")
    venn = oi["exclusion_venn_breakdown"]
    _check(venn["clean_h12_primary_events"] + venn["total_excluded_union"] == venn["raw_outer_events"], "V11", "VENN_CLOSURE")
    for fk, exp_f in EXPECTED_SIX_FOLD_ANCHORS.items():
        got_f = r45["by_val_year"].get(fk, {})
        for ak, av in exp_f.items():
            _check(int(got_f.get(ak, -1)) == av, "V11", f"SIX_FOLD_ANCHOR:{fk}:{ak}")
    _check(stage_a.get("stage_a_verdict") in ALLOWED_STAGE_A_VERDICTS, "V11", "BAD_STAGE_A_VERDICT")
    _check(int(stage_a.get("simulation_seeds_consumed", -1)) == 0, "V11", "STAGE_A_SEEDS_NONZERO")

    # V3A exchangeability block conservation (catches T29!)
    _check(int(v3a.get("wave_cut_count", -1)) == 0, "V11", "V3A_WAVE_CUT_NONZERO")
    _check(int(v3a.get("cross_year_mapping_count", -1)) == 0, "V11", "V3A_CROSS_YEAR_NONZERO")
    _check(int(v3a.get("train_val_cross_mapping_count", -1)) == 0, "V11", "V3A_TRAIN_VAL_CROSS_NONZERO")
    _check(int(v3a.get("length_mismatch_count", -1)) == 0, "V11", "V3A_LEN_MISMATCH_NONZERO")
    _check(v3a.get("donor_bijection_conserved") is True and v3a.get("within_wave_order_conserved") is True, "V11", "V3A_CONSERVATION_FALSE")
    _check(int(v3a.get("total_l4_rows", -1)) == UPSTREAM_AGE4_ALL_EVENTS, "V11", "V3A_TOTAL_ROWS")
    _check(int(v3a["adopted_partition_rows"]) + int(v3a["cross_year_fixed_rows"]) == int(v3a["total_l4_rows"]), "V11", "V3A_PARTITION_ROW_CONSERVATION")
    _check(int(v3a["adopted_partition_rows"]) == int(v3a["within_year_rows"]), "V11", "V3A_WITHIN_YEAR_ROWS")
    det_key = "superblock_5d_detail" if v3a["adopted_exchangeable_unit"] == "WAVE_CLOSED_SYNC_5D_SUPERBLOCK" else "whole_wave_detail"
    ad_det = v3a[det_key]
    dist_rows = sum(int(k) * int(v) for k, v in ad_det["unit_size_distribution"].items())
    dist_units = sum(int(v) for v in ad_det["unit_size_distribution"].values())
    _check(dist_rows == int(v3a["adopted_partition_rows"]), "V11", "V3A_DIST_ROWS_CONFLICT")
    _check(dist_units == int(ad_det["total_units"]), "V11", "V3A_DIST_UNITS_CONFLICT")
    _check(abs(float(ad_det["exchangeable_weight_share"]) + float(ad_det["unmoved_weight_share"]) - 1.0) <= 1e-6, "V11", "V3A_WEIGHT_SUM")
    _check(abs(float(ad_det["exchangeable_weight_share"]) - float(v3a["adopted_exchangeable_weight_share"])) <= 1e-8, "V11", "V3A_SHARE_MISMATCH")
    _check(sum(int(y["total_rows"]) for y in v3a["per_year_adopted_summary"].values()) == UPSTREAM_AGE4_ALL_EVENTS, "V11", "V3A_PER_YEAR_TOTAL_ROWS")
    _check(float(v3a["adopted_exchangeable_weight_share"]) >= V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE, "V11", "V3A_BELOW_80PCT")
    _check(v3a.get("verdict") == "PASS", "V11", "V3A_VERDICT_NOT_PASS")

    # Independent bottom-up Stage D decision recomputation (catches T15, T16!)
    eng_precond_recomp = (
        stage_a["stage_a_verdict"] == "STAGE_A_PASS"
        and v3a["verdict"] == "PASS"
        and bool(parity["passed"])
        and bool(inj_val["all_passed"])
        and bool(oracle_val["passed"])
    )
    recomp_d = evaluate_stage_d_feasibility(
        engineering_preconditions_pass=eng_precond_recomp,
        dev_cells_metrics=dev_cells,
        resource_projection=res_f,
    )
    _check(recomp_d == dec_d, "V11", f"STAGE_D_DECISION_MISMATCH: expected={recomp_d['stage_d_verdict']} got={dec_d.get('stage_d_verdict')}")
    stage_d_verdict = recomp_d["stage_d_verdict"]
    _check(summary.get("stage_d_result") == stage_d_verdict, "V11", "SUMMARY_STAGE_D_MISMATCH")
    _check(summary.get("stage_a_result") == stage_a["stage_a_verdict"], "V11", "SUMMARY_STAGE_A_MISMATCH")
    _check(summary.get("stage_b_result") == ("PASS" if parity["passed"] else "FAIL"), "V11", "SUMMARY_STAGE_B_MISMATCH")
    _check(summary.get("stage_c_result") == ("PASS" if (inj_val["all_passed"] and oracle_val["passed"]) else "FAIL"), "V11", "SUMMARY_STAGE_C_MISMATCH")
    _check(summary.get("engineering_result") in ALLOWED_ENGINEERING_VERDICTS, "V11", "BAD_ENG_VERDICT")
    _check(summary.get("calibration_result") in ALLOWED_CALIBRATION_VERDICTS, "V11", "BAD_CAL_VERDICT")

    # Mirror counts check (catches T13 mirror desync!)
    mc_sum = summary.get("mirror_counts", {})
    _check(int(mc_sum.get("outer_h12_clean_events", -1)) == UPSTREAM_OUTER_H12_CLEAN, "V11", "MIRROR_OUTER_H12")
    _check(int(mc_sum.get("fold_wave_count_sum", -1)) == UPSTREAM_OUTER_FOLD_WAVE_SUM, "V11", "MIRROR_WAVE_SUM")
    _check(int(mc_sum.get("dev_new_replicates", -1)) == STAGE_D_NEW_REPLICATES, "V11", "MIRROR_DEV_NEW_REPS")
    _check(int(mc_sum.get("dev_reported_cells", -1)) == STAGE_D_REPORTED_CELLS_COUNT, "V11", "MIRROR_DEV_CELLS")
    _check(int(mc_sum.get("min_conditional_coverage_count", -1)) == int(recomp_d["min_conditional_coverage_count"]), "V11", "MIRROR_MIN_COV")

    # Dual-mode EARLY_HOLD vs FULL_FORMAL invariants (catches T16, T17, T18!)
    fls_conf = confirm.get("formal_lock_store", {})
    fls_aud = audit.get("formal_lock_store", {})
    _check(fls_conf == fls_aud, "V11", "FORMAL_LOCK_CONF_AUDIT_MISMATCH")

    if stage_d_verdict != "GO_FORMAL":
        delivery_mode = "EARLY_HOLD"
        _check(summary.get("calibration_result") == stage_d_verdict, "V11", "EARLY_HOLD_CAL_RESULT_FORGED")
        _check(summary.get("formal_lock_consumed") is False, "V11", "EARLY_HOLD_LOCK_CONSUMED_TRUE")
        _check(int(summary.get("formal_slots_consumed", -1)) == 0, "V11", "EARLY_HOLD_SLOTS_NONZERO")
        _check(int(summary.get("formal_replicates", -1)) == 0, "V11", "EARLY_HOLD_FORMAL_REPS_NONZERO")
        _check(int(summary.get("confirm_replicates", -1)) == 0, "V11", "EARLY_HOLD_CONFIRM_REPS_NONZERO")
        _check(int(summary.get("base_rate_stress_replicates", -1)) == 0, "V11", "EARLY_HOLD_BR_REPS_NONZERO")
        _check(wilson.get("status") == "NOT_RUN_EARLY_HOLD" and wilson.get("formal_by_scheme") == {}, "V11", "EARLY_HOLD_WILSON_NOT_EMPTY")
        _check(confirm.get("status") == "NOT_RUN_EARLY_HOLD" and confirm.get("confirm_by_selected_scheme") == {}, "V11", "EARLY_HOLD_CONFIRM_NOT_EMPTY")
        _check(fls_conf.get("formal_lock_consumed") is False and fls_conf.get("store_directory_created") is False, "V11", "EARLY_HOLD_LOCK_CREATED")
        _check(int(fls_conf.get("total_locked_slots", -1)) == 0 and int(fls_conf.get("unique_slots", -1)) == 0, "V11", "EARLY_HOLD_LOCK_SLOTS_NONZERO")
        _check(fls_conf.get("domains_locked") == [], "V11", "EARLY_HOLD_DOMAINS_NONEMPTY")
    else:
        delivery_mode = "FULL_FORMAL"
        _check(summary.get("formal_lock_consumed") is True, "V11", "FULL_FORMAL_LOCK_FALSE")
        _check(int(summary.get("formal_slots_consumed", -1)) == FORMAL_TOTAL_SLOTS, "V11", "FULL_FORMAL_SLOTS_NE_76")
        _check(int(summary.get("formal_replicates", -1)) == 27 * FORMAL_N_PER_ENV, "V11", "FULL_FORMAL_REPS")
        _check(int(summary.get("confirm_replicates", -1)) == 27 * FORMAL_N_PER_ENV, "V11", "FULL_CONFIRM_REPS")
        _check(int(summary.get("base_rate_stress_replicates", -1)) == 22 * FORMAL_N_PER_ENV, "V11", "FULL_BR_REPS")
        _check(wilson.get("status") == "COMPLETED_FULL_FORMAL", "V11", "FULL_WILSON_STATUS")
        _check(confirm.get("status") == "COMPLETED_FULL_FORMAL", "V11", "FULL_CONFIRM_STATUS")
        _check(fls_conf.get("formal_lock_consumed") is True and fls_conf.get("store_directory_created") is True, "V11", "FULL_LOCK_NOT_CREATED")
        _check(fls_conf.get("chain_valid") is True, "V11", "FULL_LOCK_CHAIN_INVALID")
        _check(int(fls_conf.get("total_locked_slots", -1)) == FORMAL_TOTAL_SLOTS and int(fls_conf.get("unique_slots", -1)) == FORMAL_TOTAL_SLOTS, "V11", "FULL_LOCK_MISSING_SLOTS")
        _check(fls_conf.get("head_entry_sha256") != ("0" * 64), "V11", "FULL_LOCK_ZERO_HEAD")

        # V07 & V09 full-formal 76-slot completeness + exact Wilson & verdict recomputation (catches T09, T10, T14!)
        f_by_sc = wilson.get("formal_by_scheme", {})
        b20_by_sc = wilson.get("base_rate_stress_020", {})
        b50_by_sc = wilson.get("base_rate_stress_050", {})
        _check(set(f_by_sc.keys()) == {"calendar_5d", "calendar_10d", "calendar_30d"}, "V07", "FORMAL_SCHEMES")
        for sk in ("calendar_5d", "calendar_10d", "calendar_30d"):
            _check(set(f_by_sc[sk].keys()) == set(FORMAL_ENV_IDS), "V07", f"FORMAL_27_ENVS:{sk}")
            _check(set(b20_by_sc[sk].keys()) == set(BASE_RATE_STRESS_ENV_IDS), "V07", f"BR020_11_ENVS:{sk}")
            _check(set(b50_by_sc[sk].keys()) == set(BASE_RATE_STRESS_ENV_IDS), "V07", f"BR050_11_ENVS:{sk}")
            for eid, m in f_by_sc[sk].items():
                _verify_formal_cell_wilson(eid, m)
            for eid, m in b20_by_sc[sk].items():
                _verify_formal_cell_wilson(eid, m)
            for eid, m in b50_by_sc[sk].items():
                _verify_formal_cell_wilson(eid, m)
        c_sel = confirm.get("confirm_by_selected_scheme", {})
        _check(set(c_sel.keys()) == set(FORMAL_ENV_IDS), "V07", "CONFIRM_27_ENVS")
        for eid, m in c_sel.items():
            _verify_formal_cell_wilson(eid, m)

        sel_sc = confirm.get("selected_sync_scheme")
        fb10 = bool(confirm.get("fallback_10d_triggered"))
        recomp_v = recompute_formal_calibration_verdict(
            formal_by_scheme=f_by_sc,
            confirm_by_selected_scheme=c_sel,
            selected_confirm_scheme=sel_sc,
            fallback_10d_triggered=fb10,
            base_rate_stress_020=b20_by_sc[sel_sc],
            base_rate_stress_050=b50_by_sc[sel_sc],
        )
        _check(recomp_v == confirm.get("verdict_breakdown"), "V09", "FORMAL_VERDICT_BREAKDOWN_MISMATCH")
        _check(summary.get("calibration_result") == recomp_v["calibration_result"], "V09", "SUMMARY_FORMAL_CAL_MISMATCH")

    # ===== V12: Downstream gates, zero real Y, seeds, budget, 1x1 cap, checks, REPORT, manifest, ZIP, DELIVERY =====
    _check(summary.get("downstream_gates") == FROZEN_DOWNSTREAM_GATES, "V12", "DOWNSTREAM_GATES_TAMPERED")
    _check(int(summary.get("real_y", -1)) == 0 and int(summary.get("scientific_tickets", -1)) == 0, "V12", "REAL_Y_OR_TICKETS_NONZERO")
    _check(int(summary.get("candidate_family_size_m", -1)) == CANDIDATE_FAMILY_SIZE_M, "V12", "M_NE_2")
    _check(int(summary.get("blind_tunable_geometry_slots", -1)) == BLIND_TUNABLE_GEOMETRY_SLOTS, "V12", "TUNABLE_SLOTS_NONZERO")
    nm = summary.get("not_measured_fields", {})
    _check(set(nm.keys()) == set(NOT_MEASURED_FIELDS) and all(v == "NOT_MEASURED" for v in nm.values()), "V12", "NOT_MEASURED_TAMPERED")

    for k_zero in (
        "real_y_reads", "direct_market_data_reads", "base30_private_ohlc_reads",
        "cal30_v1_private_reads", "w23_reads", "post_2023_reads", "t5_reads",
        "gold_silver_reads", "mt4_reads", "handdrawn_reads", "gpu_devices",
    ):
        _check(int(exposure.get(k_zero, -1)) == 0, "V12", f"EXPOSURE_NONZERO:{k_zero}")
    _check(int(exposure.get("upstream_pool30_parquets_read_only", -1)) == 10, "V12", "EXPOSURE_POOL30_COUNT")
    _check(int(audit.get("guard_access_audit", {}).get("unexpected_denials_count", -1)) == 0, "V12", "UNEXPECTED_GUARD_DENIALS")

    # Seed intersection invariants (catches T19, T20!)
    _check(seed_i.get("seed_namespace") == SEED_NAMESPACE, "V12", "SEED_NAMESPACE_MISMATCH")
    _check(seed_i.get("namespaces_distinct") is True, "V12", "SEED_NAMESPACES_NOT_DISTINCT")
    _check(int(seed_i.get("intersection_v2_v1", -1)) == 0, "V12", "SEED_COLLISION_V1")
    _check(int(seed_i.get("intersection_v2_w23_p1", -1)) == 0, "V12", "SEED_COLLISION_W23")
    _check(int(seed_i.get("unregistered_internal_collision_count", -1)) == 0, "V12", "SEED_INTERNAL_COLLISION")
    _check(seed_i.get("zero_collision_verified") is True, "V12", "SEED_ZERO_COLLISION_FALSE")
    tot_st = int(seed_i.get("total_consumed_streams", 0))
    _check(tot_st > 0, "V12", "SEED_TOTAL_ZERO")
    _check(int(seed_i["shared_stream_count"]) + int(seed_i["nonshared_stream_count"]) == tot_st, "V12", "SEED_SHARED_SUM")
    _check(sum(int(v) for v in seed_i.get("consumed_counts_by_domain", {}).values()) == tot_st, "V12", "SEED_DOMAIN_SUM")

    # Resource & budget caps (catches T22!)
    _check(res_f.get("compute_tier") == "L", "V12", "COMPUTE_TIER")
    _check(int(res_f.get("max_workers", 99)) <= BUDGET_CAPS_L["cpu_parallel_max"], "V12", "MAX_WORKERS_EXCEEDED")
    _check(int(res_f.get("gpu_devices", -1)) == 0, "V12", "GPU_NONZERO")
    _check(res_f.get("blas_single_thread_locks_active") is True, "V12", "BLAS_LOCK_FALSE")
    _check(res_f.get("caps", {}).get("stage_d_projected_wall_hours_max") == BUDGET_CAPS_L["stage_d_projected_wall_hours_max"], "V12", "WALL_CAP")
    _check(res_f.get("caps", {}).get("stage_d_projected_cpu_core_hours_max") == BUDGET_CAPS_L["stage_d_projected_cpu_core_hours_max"], "V12", "CPU_CAP")
    _check(res_f.get("caps", {}).get("ram_peak_gib_max") == BUDGET_CAPS_L["ram_peak_gib_max"], "V12", "RAM_CAP")

    # Checks conservation (catches T30!)
    chk_list = checks.get("checks", [])
    _check(tuple(c["check_id"] for c in chk_list) == MANDATORY_CHECK_IDS, "V12", "CHECK_IDS_MISMATCH")
    recomp_p = sum(1 for c in chk_list if bool(c["passed"]))
    _check(int(checks.get("total_count", -1)) == len(MANDATORY_CHECK_IDS), "V12", "CHECK_TOTAL")
    _check(int(checks.get("passed_count", -1)) == recomp_p, "V12", "CHECK_PASSED_COUNT")
    _check(bool(checks.get("all_passed")) == (recomp_p == len(MANDATORY_CHECK_IDS)), "V12", "CHECK_ALL_PASSED")
    _check((summary.get("engineering_result") == "ENGINEERING_PASS_PENDING_L3") == bool(checks["all_passed"]), "V12", "ENG_RESULT_VS_CHECKS")

    if not allow_pending_tamper:
        _check(tamper.get("status") == "PASS" and int(tamper.get("attacks_blocked", 0)) == int(tamper.get("attacks_total", -1)) and int(tamper.get("attacks_total", 0)) >= 30, "V12", "TAMPER_SUMMARY_NOT_PASS")

    # Audit evidence hashes parity
    ev_hashes = audit.get("evidence_hashes", {})
    exp_ev_names = {Path(rel).name for rel in EVIDENCE_PUBLIC_FILES if Path(rel).name != "audit.json"}
    _check(set(ev_hashes.keys()) == exp_ev_names, "V12", "AUDIT_EVIDENCE_HASH_KEYS")
    for fname, exp_h in ev_hashes.items():
        act_h = _sha256_file(root / "evidence" / fname)
        _check(act_h == exp_h, "V12", f"AUDIT_EVIDENCE_HASH_MISMATCH:{fname}")
    _check(audit.get("summary_canonical_sha256") == ev_hashes["summary.json"], "V12", "AUDIT_SUMMARY_HASH")

    # REPORT.md exact deterministic byte parity
    rep_p = root / "REPORT.md"
    _check(rep_p.is_file(), "V12", "REPORT_MISSING")
    expected_rep = render_report_markdown(scope=scope, ev=ev)
    _check(rep_p.read_text(encoding="utf-8") == expected_rep, "V12", "REPORT_MD_PARITY_MISMATCH")

    # ARTIFACT_MANIFEST.json & REVIEW.zip strict verification (catches T25, T26!)
    m_p = root / "ARTIFACT_MANIFEST.json"
    _check(m_p.is_file(), "V12", "ARTIFACT_MANIFEST_MISSING")
    disk_manifest = _load_json(m_p)
    rebuilt_manifest = build_artifact_manifest(root)
    _check(disk_manifest == rebuilt_manifest, "V12", "ARTIFACT_MANIFEST_MISMATCH")

    zip_p = root / f"{WORK_ORDER_ID}_REVIEW.zip"
    if zip_p.is_file():
        verify_zip_bytes_strict(zip_p.read_bytes(), expected_manifest=disk_manifest, card_root=root)

    # Optional DELIVERY.json & REDTEAM_PRIOR_SEAL.json cross-check (NB-L3-CAL30-01, catches T21, T30!)
    deliv_p = root / "DELIVERY.json"
    if deliv_p.is_file():
        deliv = _load_json(deliv_p)
        scan_public_bytes(deliv_p.read_bytes(), "DELIVERY.json")
        _check(deliv.get("work_order") == WORK_ORDER_ID, "V03", "DELIVERY_WO")
        _check(deliv.get("branch") == BRANCH_NAME, "V03", "DELIVERY_BRANCH")
        _check(deliv.get("required_parent_sha") == REQUIRED_PARENT_SHA, "V03", "DELIVERY_PARENT")
        _check(deliv.get("upstream_pool30_sha") == UPSTREAM_POOL30_SHA, "V03", "DELIVERY_POOL30")
        _check(deliv.get("upstream_base30_sha") == UPSTREAM_BASE30_SHA, "V03", "DELIVERY_BASE30")
        _check(deliv.get("protocol_hash") == expected_proto_sha, "V03", "DELIVERY_PROTO")
        _check(deliv.get("engineering_result") == summary["engineering_result"], "V03", "DELIVERY_ENG")
        _check(deliv.get("calibration_result") == summary["calibration_result"], "V03", "DELIVERY_CAL")
        _check(deliv.get("formal_lock_consumed") == summary["formal_lock_consumed"], "V03", "DELIVERY_LOCK")
        _check(deliv.get("downstream_gates") == FROZEN_DOWNSTREAM_GATES, "V12", "DELIVERY_DOWNSTREAM")
        _check(int(deliv.get("real_y", -1)) == 0 and int(deliv.get("scientific_tickets", -1)) == 0, "V12", "DELIVERY_REAL_Y")

        ph = deliv.get("public_hashes", {})
        for k_rel in ("SCOPE.json", "REPORT.md", "ARTIFACT_MANIFEST.json", "evidence/summary.json"):
            _check(ph.get(k_rel) == _sha256_file(root / k_rel), "V03", f"DELIVERY_HASH:{k_rel}")
        if zip_p.is_file():
            _check(ph.get(zip_p.name) == _sha256_file(zip_p), "V03", "DELIVERY_ZIP_HASH")

        lsa = deliv.get("local_subagent_audit", {})
        _check(int(lsa.get("max_subagent_count", -1)) == 1, "V12", "DELIVERY_MAX_SUBAGENT_COUNT")
        _check(int(lsa.get("max_subagent_rounds", -1)) == 1, "V12", "DELIVERY_MAX_SUBAGENT_ROUNDS")
        _check(0 <= int(lsa.get("subagent_count", 99)) <= 1, "V12", "DELIVERY_SUBAGENT_COUNT_EXCEEDED")
        _check(0 <= int(lsa.get("subagent_rounds", 99)) <= 1, "V12", "DELIVERY_SUBAGENT_ROUNDS_EXCEEDED")
        if int(lsa.get("subagent_count", 0)) == 1:
            seal_p = root / "REDTEAM_PRIOR_SEAL.json"
            rev_p = root / "INDEPENDENT_REVIEW_LOCAL.md"
            _check(seal_p.is_file() and rev_p.is_file(), "V12", "DELIVERY_AUDIT_FILES_MISSING")
            scan_public_bytes(seal_p.read_bytes(), "REDTEAM_PRIOR_SEAL.json")
            scan_public_bytes(rev_p.read_bytes(), "INDEPENDENT_REVIEW_LOCAL.md")
            seal = _load_json(seal_p)
            body = {k: v for k, v in seal.items() if k != "seal_body_sha256"}
            _check(seal.get("seal_body_sha256") == canonical_sha256(body), "V12", "REDTEAM_SEAL_HASH")
            _check(len(seal.get("falsifiable_counterexamples", [])) >= 3, "V12", "REDTEAM_SEAL_COUNTEREXAMPLES")
            _check(str(lsa.get("sealed_at_utc", "")) < str(lsa.get("first_opened_utc", "")), "V12", "REDTEAM_SEAL_ORDER")
            _check(ph.get("REDTEAM_PRIOR_SEAL.json") == _sha256_file(seal_p), "V03", "DELIVERY_SEAL_HASH")
            _check(ph.get("INDEPENDENT_REVIEW_LOCAL.md") == _sha256_file(rev_p), "V03", "DELIVERY_REV_HASH")

    return {
        "verified": True,
        "work_order": WORK_ORDER_ID,
        "delivery_mode": delivery_mode,
        "engineering_result": summary["engineering_result"],
        "calibration_result": summary["calibration_result"],
        "stage_d_result": stage_d_verdict,
        "formal_lock_consumed": summary["formal_lock_consumed"],
        "manifest_file_count": disk_manifest["file_count"],
        "gates_passed": ["V01", "V02", "V03", "V04", "V05", "V06", "V07", "V08", "V09", "V10", "V11", "V12"],
    }


def _verify_formal_cell_wilson(eid: str, m: Dict[str, Any]) -> None:
    spec = FORMAL_ENV_MAP[eid]
    n = int(m["n_replicates"])
    _check(n == FORMAL_N_PER_ENV, "V09", f"FORMAL_N:{eid}")
    c4 = [int(x) for x in m["cond_coverage_counts_4arm"]]
    s4 = [int(x) for x in m["strict_coverage_counts_4arm"]]
    l4 = [int(x) for x in m["loose_coverage_counts_4arm"]]
    _check(all(0 <= s4[i] <= c4[i] <= l4[i] <= n for i in range(4)), "V09", f"FORMAL_COV_MONO:{eid}")
    _check(int(m["cond_coverage_min_arm_count"]) == min(c4), "V09", f"FORMAL_COV_MIN:{eid}")

    fp_k = int(m["slot1_nominal_reject_count"]) if spec["fwer_mode"] == "SLOT1_ONLY" else (
        int(m["slot2_nominal_reject_count"]) if spec["fwer_mode"] == "SLOT2_ONLY" else int(m["family_nominal_reject_count"])
    )
    w_checks = (
        ("fwer_ci", fp_k),
        ("cond_coverage_min_ci", min(c4)),
        ("slot1_nominal_ci", int(m["slot1_nominal_reject_count"])),
        ("slot2_nominal_ci", int(m["slot2_nominal_reject_count"])),
        ("slot1_g1_ci", int(m["slot1_full_g1_promote_count"])),
        ("slot2_g1_ci", int(m["slot2_full_g1_promote_count"])),
    )
    for wk, k_val in w_checks:
        lo, hi = wilson_ci_95(k_val, n)
        got = m["wilson_95"][wk]
        _check(abs(float(got[0]) - lo) <= 1e-6 and abs(float(got[1]) - hi) <= 1e-6, "V09", f"FORMAL_W95:{eid}:{wk}")
    re_eval = evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=m)
    _check(re_eval == m.get("eval"), "V09", f"FORMAL_EVAL_MISMATCH:{eid}")


# ==============================================================================
# DETERMINISTIC SYNTHETIC DUAL-MODE FIXTURES & 30-VECTOR TAMPER SUITE (§10.4)
# ==============================================================================
def _resign_and_repack(root: Path) -> None:
    """Recompute evidence hashes -> audit.json -> REPORT.md -> ARTIFACT_MANIFEST.json -> REVIEW.zip (attacker simulation)."""
    ev_dir = root / "evidence"
    scope = _load_json(root / "SCOPE.json")
    ev: Dict[str, Dict[str, Any]] = {}
    ev_hashes: Dict[str, str] = {}
    for rel in sorted(EVIDENCE_PUBLIC_FILES):
        p = root / rel
        if p.name == "audit.json":
            continue
        ev[p.name] = _load_json(p)
        ev_hashes[p.name] = _sha256_file(p)
    audit = _load_json(ev_dir / "audit.json")
    audit["evidence_hashes"] = ev_hashes
    audit["summary_canonical_sha256"] = ev_hashes["summary.json"]
    write_canonical_json(ev_dir / "audit.json", audit)
    ev["audit.json"] = audit
    (root / "REPORT.md").write_text(render_report_markdown(scope=scope, ev=ev), encoding="utf-8")
    write_manifest_and_review_zip(root)


def _make_synthetic_formal_cell(eid: str, br: float) -> Dict[str, Any]:
    spec = FORMAL_ENV_MAP[eid]
    n = FORMAL_N_PER_ENV
    is_pow_s1 = spec["power_mode"] in ("NOMINAL_BOTH", "FULL_G1_BOTH", "ASYM_S1_FULL_S2_NOM", "ASYM_S1_NOM_S2_FULL")
    is_pow_s2 = spec["power_mode"] in ("NOMINAL_BOTH", "FULL_G1_BOTH", "ASYM_S1_FULL_S2_NOM", "ASYM_S1_NOM_S2_FULL")
    s1_nom = 1750 if (is_pow_s1 or eid == "N14") else 40
    s2_nom = 1750 if (is_pow_s2 or eid == "N14B") else 40
    s1_g1 = 1700 if spec["power_mode"] in ("FULL_G1_BOTH", "ASYM_S1_FULL_S2_NOM") else (1500 if eid == "N14" else 10)
    s2_g1 = 1700 if spec["power_mode"] in ("FULL_G1_BOTH", "ASYM_S1_NOM_S2_FULL") else (1500 if eid == "N14B" else 10)
    both_n = min(s1_nom, s2_nom) if (is_pow_s1 and is_pow_s2) else 5
    fam_n = s1_nom + s2_nom - both_n
    fam_g1 = max(s1_g1, s2_g1)
    cc4 = [1910, 1912, 1908, 1915]
    sc4 = [1900, 1902, 1898, 1905]
    lc4 = [1920, 1922, 1918, 1925]
    fp_k = s1_nom if spec["fwer_mode"] == "SLOT1_ONLY" else (s2_nom if spec["fwer_mode"] == "SLOT2_ONLY" else fam_n)
    b_zero = {"mean": 0.0, "median": 0.0, "std": 0.004, "mc_se": 0.0001}
    sm = {
        "cell_id": f"SYN:{eid}",
        "env_id": eid,
        "target_base_rate": round(br, 4),
        "name": spec["name"],
        "category": spec["category"],
        "is_e2e": spec["is_e2e"],
        "fwer_mode": spec["fwer_mode"],
        "check_coverage": spec["check_coverage"],
        "power_mode": spec["power_mode"],
        "bias_mode": spec["bias_mode"],
        "n_replicates": n,
        "uncond_target_vec": [0.0, 0.0, 0.0, 0.0],
        "mean_theta_cond_4arm": [0.0, 0.0, 0.0, 0.0],
        "mean_oracle_mcse_4arm": [0.0001, 0.0001, 0.0001, 0.0001],
        "family_nominal_reject_count": fam_n,
        "both_slots_nominal_reject_count": both_n,
        "family_full_g1_promote_count": fam_g1,
        "slot1_raw_iut_count": s1_nom + 5,
        "slot2_raw_iut_count": s2_nom + 5,
        "slot1_nominal_reject_count": s1_nom,
        "slot2_nominal_reject_count": s2_nom,
        "slot1_lcb025_count": s1_g1 + 5,
        "slot2_lcb025_count": s2_g1 + 5,
        "slot1_full_g1_promote_count": s1_g1,
        "slot2_full_g1_promote_count": s2_g1,
        "slot1_v1_legacy_nom_count": max(0, s1_nom - 20),
        "slot2_v1_legacy_nom_count": max(0, s2_nom - 20),
        "slot1_v1_legacy_g1_count": max(0, s1_g1 - 20),
        "slot2_v1_legacy_g1_count": max(0, s2_g1 - 20),
        "cond_coverage_counts_4arm": cc4,
        "strict_coverage_counts_4arm": sc4,
        "loose_coverage_counts_4arm": lc4,
        "cond_coverage_min_arm_count": min(cc4),
        "uncond_coverage_counts_4arm": [1880, 1885, 1882, 1888],
        "uncond_coverage_min_arm_count": 1880,
        "wilson_95": {
            "fwer_ci": [round(x, 8) for x in wilson_ci_95(fp_k, n)],
            "cond_coverage_min_ci": [round(x, 8) for x in wilson_ci_95(min(cc4), n)],
            "slot1_nominal_ci": [round(x, 8) for x in wilson_ci_95(s1_nom, n)],
            "slot2_nominal_ci": [round(x, 8) for x in wilson_ci_95(s2_nom, n)],
            "slot1_g1_ci": [round(x, 8) for x in wilson_ci_95(s1_g1, n)],
            "slot2_g1_ci": [round(x, 8) for x in wilson_ci_95(s2_g1, n)],
        },
        "bias_stats": {k: dict(b_zero) for k in ("s1_X", "s1_Y", "s1_eff", "s2_X", "s2_Y", "s2_eff")},
    }
    sm["eval"] = evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=sm)
    return sm


def _copy_public_tree(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for rel in collect_public_package_files(src):
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, target)
    for extra in ("ARTIFACT_MANIFEST.json", f"{WORK_ORDER_ID}_REVIEW.zip", "DELIVERY.json", "REDTEAM_PRIOR_SEAL.json", "INDEPENDENT_REVIEW_LOCAL.md"):
        ep = src / extra
        if ep.is_file():
            shutil.copy2(ep, dst / extra)


def _promote_fixture_to_synthetic_full_formal(dst: Path) -> None:
    """Transform a clean copy into a deterministic passing FULL_FORMAL fixture without consuming real locks."""
    ev_dir = dst / "evidence"
    dev_f = _load_json(ev_dir / "dev_feasibility.json")
    cond_cov = _load_json(ev_dir / "conditional_coverage.json")
    uncond_cov = _load_json(ev_dir / "unconditional_coverage.json")
    mult = _load_json(ev_dir / "multiplicity_audit.json")
    nom_dec = _load_json(ev_dir / "nominal_power_decomposition.json")
    mde = _load_json(ev_dir / "mde_diagnostics.json")
    wf = _load_json(ev_dir / "gate_waterfall.json")
    res_f = _load_json(ev_dir / "resource_feasibility.json")
    summary = _load_json(ev_dir / "summary.json")
    audit = _load_json(ev_dir / "audit.json")
    tamper = _load_json(ev_dir / "tamper_test_summary.json")

    # Force all Stage D cells to pass D-GATE-1 (>=925), D-GATE-2 (>=780), and D-GATE-3 cleanly
    for cid, c in dev_f["cells"].items():
        c["cond_coverage_counts_4arm"] = [950, 952, 948, 955]
        c["strict_coverage_counts_4arm"] = [940, 942, 938, 945]
        c["loose_coverage_counts_4arm"] = [960, 962, 958, 965]
        u4 = c["uncond_coverage_counts_4arm"]
        cond_cov["by_cell"][cid]["cond_coverage_counts_4arm"] = list(c["cond_coverage_counts_4arm"])
        cond_cov["by_cell"][cid]["strict_coverage_counts_4arm"] = list(c["strict_coverage_counts_4arm"])
        cond_cov["by_cell"][cid]["loose_coverage_counts_4arm"] = list(c["loose_coverage_counts_4arm"])
        cond_cov["by_cell"][cid]["cond_coverage_min_arm_count"] = 948
        cond_cov["by_cell"][cid]["strict_le_main_le_loose"] = True
        cond_cov["by_cell"][cid]["d_gate_1_pass"] = True
        uncond_cov["by_cell"][cid]["cond_minus_uncond_counts_4arm"] = [c["cond_coverage_counts_4arm"][i] - u4[i] for i in range(4)]

        if cid in ("P01", "P03", "P04", "P05", "BR020-P05"):
            s1n, s2n = 840, 835
            s1g, s2g = 620, 610
            c["slot1_raw_iut_count"] = 860
            c["slot2_raw_iut_count"] = 855
            c["slot1_holm_nominal_count"] = s1n
            c["slot2_holm_nominal_count"] = s2n
            c["slot1_full_g1_count"] = s1g
            c["slot2_full_g1_count"] = s2g
            c["both_slots_holm_nominal_count"] = 740
            c["family_holm_nominal_count"] = s1n + s2n - 740
            mult["dev_comparison"][cid]["s1_v2_holm_nom"] = s1n
            mult["dev_comparison"][cid]["s2_v2_holm_nom"] = s2n
            nom_dec["by_cell"][cid]["s1_holm_nom"] = s1n
            nom_dec["by_cell"][cid]["s2_holm_nom"] = s2n
            nom_dec["by_cell"][cid]["family_holm_nom"] = c["family_holm_nominal_count"]
            for s_lbl, gn, gg in (("slot1", s1n, s1g), ("slot2", s2n, s2g)):
                wf["by_cell"][cid][f"{s_lbl}_sequential"] = {
                    "G0_SUPPORT": 1000, "G1_NOMINAL_HOLM": gn, "G2_EFFECT_DELTA": gn - 40,
                    "G3_SLOT_SIM_LCB025": gg + 60, "G4_BRIER": gg + 40, "G5_YEARLY": gg + 20,
                    "G6_WITHIN": gg + 10, "G7_LOSO": gg,
                }
                wf["by_cell"][cid][f"{s_lbl}_fail_bitmask_counts"] = {"0": gg, "1": 1000 - gg}

    # Sync MDE curves to updated dev_cells
    for ck, pts in mde["curves"].items():
        is_s1 = ck.endswith("_S1")
        for lvl, pt in pts.items():
            cid = pt["cell_id"]
            hc = int(dev_f["cells"][cid]["slot1_holm_nominal_count" if is_s1 else "slot2_holm_nominal_count"])
            gc = int(dev_f["cells"][cid]["slot1_full_g1_count" if is_s1 else "slot2_full_g1_count"])
            pt["count"] = hc
            pt["holm_count"] = hc
            pt["rate"] = round(hc / 1000.0, 6)
            pt["holm_wilson_95"] = [round(x, 6) for x in wilson_ci_95(hc, 1000)]
            pt["g1_count"] = gc
            pt["g1_rate"] = round(gc / 1000.0, 6)
            pt["g1_wilson_95"] = [round(x, 6) for x in wilson_ci_95(gc, 1000)]

    res_f["projected_total_wall_hours"] = 4.5
    res_f["projected_total_cpu_core_hours"] = 27.0
    res_f["peak_process_tree_rss_gib"] = 3.2
    dec_go = evaluate_stage_d_feasibility(
        engineering_preconditions_pass=True,
        dev_cells_metrics=dev_f["cells"],
        resource_projection=res_f,
    )
    assert dec_go["stage_d_verdict"] == "GO_FORMAL"
    dev_f["decision"] = dec_go

    f_by_sc = {sk: {eid: _make_synthetic_formal_cell(eid, 0.35) for eid in FORMAL_ENV_IDS} for sk in ("calendar_5d", "calendar_10d", "calendar_30d")}
    b20_by_sc = {sk: {eid: _make_synthetic_formal_cell(eid, 0.20) for eid in BASE_RATE_STRESS_ENV_IDS} for sk in ("calendar_5d", "calendar_10d", "calendar_30d")}
    b50_by_sc = {sk: {eid: _make_synthetic_formal_cell(eid, 0.50) for eid in BASE_RATE_STRESS_ENV_IDS} for sk in ("calendar_5d", "calendar_10d", "calendar_30d")}
    conf_5d = {eid: _make_synthetic_formal_cell(eid, 0.35) for eid in FORMAL_ENV_IDS}
    vb = recompute_formal_calibration_verdict(
        formal_by_scheme=f_by_sc, confirm_by_selected_scheme=conf_5d,
        selected_confirm_scheme="calendar_5d", fallback_10d_triggered=False,
        base_rate_stress_020=b20_by_sc["calendar_5d"], base_rate_stress_050=b50_by_sc["calendar_5d"],
    )
    lock_full = {
        "formal_lock_consumed": True,
        "store_directory_created": True,
        "chain_valid": True,
        "total_locked_slots": FORMAL_TOTAL_SLOTS,
        "unique_slots": FORMAL_TOTAL_SLOTS,
        "head_entry_sha256": "a" * 64,
        "genesis_prev_sha256": "0" * 64,
        "domains_locked": ["BR020", "BR050", "CONFIRM_5D", "FORMAL"],
    }
    wilson_full = {
        "schema_version": "D13_L2_CAL30_V2_WILSON_RESULTS_V1",
        "work_order": WORK_ORDER_ID,
        "status": "COMPLETED_FULL_FORMAL",
        "formal_N_per_environment": FORMAL_N_PER_ENV,
        "formal_environment_count": len(FORMAL_ENV_IDS),
        "formal_by_scheme": f_by_sc,
        "base_rate_stress_020": b20_by_sc,
        "base_rate_stress_050": b50_by_sc,
    }
    confirm_full = {
        "schema_version": "D13_L2_CAL30_V2_CONFIRMATION_V1",
        "work_order": WORK_ORDER_ID,
        "status": "COMPLETED_FULL_FORMAL",
        "selected_sync_scheme": "calendar_5d",
        "fallback_10d_triggered": False,
        "confirm_by_selected_scheme": conf_5d,
        "formal_lock_store": lock_full,
        "verdict_breakdown": vb,
    }
    summary["stage_d_result"] = "GO_FORMAL"
    summary["calibration_result"] = vb["calibration_result"]
    summary["formal_lock_consumed"] = True
    summary["formal_slots_consumed"] = FORMAL_TOTAL_SLOTS
    summary["formal_replicates"] = 27 * FORMAL_N_PER_ENV
    summary["confirm_replicates"] = 27 * FORMAL_N_PER_ENV
    summary["base_rate_stress_replicates"] = 22 * FORMAL_N_PER_ENV
    summary["mirror_counts"]["min_conditional_coverage_count"] = dec_go["min_conditional_coverage_count"]
    summary["mirror_counts"]["formal_slots_consumed"] = FORMAL_TOTAL_SLOTS
    summary["mirror_counts"]["formal_replicates"] = 27 * FORMAL_N_PER_ENV
    summary["mirror_counts"]["confirm_replicates"] = 27 * FORMAL_N_PER_ENV
    summary["mirror_counts"]["base_rate_stress_replicates"] = 22 * FORMAL_N_PER_ENV
    audit["formal_lock_store"] = lock_full
    tamper["status"] = "PASS"
    tamper["attacks_total"] = 30
    tamper["attacks_blocked"] = 30

    for fname, obj in (
        ("dev_feasibility.json", dev_f), ("conditional_coverage.json", cond_cov),
        ("unconditional_coverage.json", uncond_cov), ("multiplicity_audit.json", mult),
        ("nominal_power_decomposition.json", nom_dec), ("mde_diagnostics.json", mde),
        ("gate_waterfall.json", wf), ("resource_feasibility.json", res_f),
        ("wilson_results.json", wilson_full), ("confirmation.json", confirm_full),
        ("summary.json", summary), ("audit.json", audit), ("tamper_test_summary.json", tamper),
    ):
        write_canonical_json(ev_dir / fname, obj)
    if (dst / "DELIVERY.json").is_file():
        (dst / "DELIVERY.json").unlink()
    _resign_and_repack(dst)


def _demote_fixture_to_synthetic_early_hold(dst: Path) -> None:
    """Ensure fixture is in clean EARLY_HOLD state (used if live card is FULL_FORMAL)."""
    ev_dir = dst / "evidence"
    dev_f = _load_json(ev_dir / "dev_feasibility.json")
    if dev_f["decision"]["stage_d_verdict"] != "GO_FORMAL":
        tamper = _load_json(ev_dir / "tamper_test_summary.json")
        tamper["status"] = "PASS"
        tamper["attacks_total"] = 30
        tamper["attacks_blocked"] = 30
        write_canonical_json(ev_dir / "tamper_test_summary.json", tamper)
        if (dst / "DELIVERY.json").is_file():
            (dst / "DELIVERY.json").unlink()
        _resign_and_repack(dst)
        return
    # Demote P01 S1 to 600 so Stage D deterministically triggers POWER_FEASIBILITY_HOLD
    mult = _load_json(ev_dir / "multiplicity_audit.json")
    nom_dec = _load_json(ev_dir / "nominal_power_decomposition.json")
    mde = _load_json(ev_dir / "mde_diagnostics.json")
    wf = _load_json(ev_dir / "gate_waterfall.json")
    res_f = _load_json(ev_dir / "resource_feasibility.json")
    summary = _load_json(ev_dir / "summary.json")
    audit = _load_json(ev_dir / "audit.json")
    tamper = _load_json(ev_dir / "tamper_test_summary.json")

    c = dev_f["cells"]["P01"]
    c["slot1_holm_nominal_count"] = 600
    c["slot1_raw_iut_count"] = 620
    c["slot1_full_g1_count"] = 400
    c["both_slots_holm_nominal_count"] = min(600, int(c["slot2_holm_nominal_count"]))
    c["family_holm_nominal_count"] = 600 + int(c["slot2_holm_nominal_count"]) - c["both_slots_holm_nominal_count"]
    mult["dev_comparison"]["P01"]["s1_v2_holm_nom"] = 600
    nom_dec["by_cell"]["P01"]["s1_holm_nom"] = 600
    nom_dec["by_cell"]["P01"]["family_holm_nom"] = c["family_holm_nominal_count"]
    mde["curves"]["P01_S1"]["0.010"]["count"] = 600
    mde["curves"]["P01_S1"]["0.010"]["holm_count"] = 600
    mde["curves"]["P01_S1"]["0.010"]["rate"] = 0.6
    mde["curves"]["P01_S1"]["0.010"]["holm_wilson_95"] = [round(x, 6) for x in wilson_ci_95(600, 1000)]
    mde["curves"]["P01_S1"]["0.010"]["g1_count"] = 400
    mde["curves"]["P01_S1"]["0.010"]["g1_rate"] = 0.4
    mde["curves"]["P01_S1"]["0.010"]["g1_wilson_95"] = [round(x, 6) for x in wilson_ci_95(400, 1000)]
    wf["by_cell"]["P01"]["slot1_sequential"] = {
        "G0_SUPPORT": 1000, "G1_NOMINAL_HOLM": 600, "G2_EFFECT_DELTA": 550,
        "G3_SLOT_SIM_LCB025": 480, "G4_BRIER": 450, "G5_YEARLY": 430, "G6_WITHIN": 410, "G7_LOSO": 400,
    }
    wf["by_cell"]["P01"]["slot1_fail_bitmask_counts"] = {"0": 400, "1": 600}
    dev_f["decision"] = evaluate_stage_d_feasibility(
        engineering_preconditions_pass=True, dev_cells_metrics=dev_f["cells"], resource_projection=res_f,
    )
    lock_empty = {
        "formal_lock_consumed": False, "store_directory_created": False, "chain_valid": True,
        "total_locked_slots": 0, "unique_slots": 0, "head_entry_sha256": "0" * 64,
        "genesis_prev_sha256": "0" * 64, "domains_locked": [],
    }
    summary["stage_d_result"] = "POWER_FEASIBILITY_HOLD"
    summary["calibration_result"] = "POWER_FEASIBILITY_HOLD"
    summary["formal_lock_consumed"] = False
    summary["formal_slots_consumed"] = 0
    summary["formal_replicates"] = 0
    summary["confirm_replicates"] = 0
    summary["base_rate_stress_replicates"] = 0
    summary["mirror_counts"]["formal_slots_consumed"] = 0
    summary["mirror_counts"]["formal_replicates"] = 0
    summary["mirror_counts"]["confirm_replicates"] = 0
    summary["mirror_counts"]["base_rate_stress_replicates"] = 0
    audit["formal_lock_store"] = lock_empty
    tamper["status"] = "PASS"
    tamper["attacks_total"] = 30
    tamper["attacks_blocked"] = 30
    write_canonical_json(ev_dir / "wilson_results.json", {
        "schema_version": "D13_L2_CAL30_V2_WILSON_RESULTS_V1", "work_order": WORK_ORDER_ID,
        "status": "NOT_RUN_EARLY_HOLD", "early_hold_reason": "POWER_FEASIBILITY_HOLD",
        "formal_lock_consumed": False, "formal_slots_consumed": 0, "formal_replicates": 0,
        "base_rate_stress_replicates": 0, "formal_by_scheme": {}, "base_rate_stress_020": {}, "base_rate_stress_050": {},
    })
    write_canonical_json(ev_dir / "confirmation.json", {
        "schema_version": "D13_L2_CAL30_V2_CONFIRMATION_V1", "work_order": WORK_ORDER_ID,
        "status": "NOT_RUN_EARLY_HOLD", "early_hold_reason": "POWER_FEASIBILITY_HOLD",
        "selected_sync_scheme": None, "fallback_10d_triggered": False, "confirm_replicates": 0,
        "confirm_by_selected_scheme": {}, "formal_lock_store": lock_empty,
        "verdict_breakdown": {"calibration_result": "POWER_FEASIBILITY_HOLD", "early_hold_trigger": dev_f["decision"]["power_failures"]},
    })
    for fname, obj in (
        ("dev_feasibility.json", dev_f), ("multiplicity_audit.json", mult),
        ("nominal_power_decomposition.json", nom_dec), ("mde_diagnostics.json", mde),
        ("gate_waterfall.json", wf), ("summary.json", summary), ("audit.json", audit),
        ("tamper_test_summary.json", tamper),
    ):
        write_canonical_json(ev_dir / fname, obj)
    if (dst / "DELIVERY.json").is_file():
        (dst / "DELIVERY.json").unlink()
    _resign_and_repack(dst)


def run_tamper_suite(card_root: Path) -> Dict[str, Any]:
    """Execute ALL 30 semantic & packaging tamper vectors T01-T30 on isolated copies (zero pollution)."""
    root = Path(card_root).resolve()
    tmp_parent = (root / "private_local/tmp") if (root / "private_local").is_dir() else None
    if tmp_parent is not None:
        tmp_parent.mkdir(parents=True, exist_ok=True)

    details: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="cal30v2_tamper_", dir=str(tmp_parent) if tmp_parent else None) as td:
        tbase = Path(td)
        base_eh = tbase / "base_early_hold"
        base_ff = tbase / "base_full_formal"
        _copy_public_tree(root, base_eh)
        _demote_fixture_to_synthetic_early_hold(base_eh)
        _copy_public_tree(root, base_ff)
        _promote_fixture_to_synthetic_full_formal(base_ff)

        # Confirm BOTH baseline synthetic fixtures pass verify_public_card cleanly before attacking!
        v_eh = verify_public_card(base_eh)
        v_ff = verify_public_card(base_ff)
        assert v_eh["delivery_mode"] == "EARLY_HOLD"
        assert v_ff["delivery_mode"] == "FULL_FORMAL"

        def _edit_json(d: Path, rel: str, fn: Callable[[Dict[str, Any]], None]) -> None:
            p = d / rel
            obj = _load_json(p)
            fn(obj)
            write_canonical_json(p, obj)

        def _t01(d: Path) -> None:
            _edit_json(d, "SCOPE.json", lambda o: o.__setitem__("required_parent_sha", "1" * 40))
            _edit_json(d, "evidence/protected_snapshot.json", lambda o: o.update({"head_sha_at_check": "1" * 40, "required_parent_sha": "1" * 40}))
            _resign_and_repack(d)

        def _t02(d: Path) -> None:
            _edit_json(d, "SCOPE.json", lambda o: o.__setitem__("upstream_pool30_sha", "2" * 40))
            _edit_json(d, "evidence/step1b_r1_r6_closeout.json", lambda o: o.__setitem__("upstream_pool30_sha", "2" * 40))
            _resign_and_repack(d)

        def _t03(d: Path) -> None:
            _edit_json(d, "SCOPE.json", lambda o: o.__setitem__("alarm_budget_q", 0.25))
            _resign_and_repack(d)

        def _t04(d: Path) -> None:
            _edit_json(d, "evidence/step1b_r1_r6_closeout.json", lambda o: o.__setitem__("upstream_pool30_verified", False))
            _resign_and_repack(d)

        def _t05(d: Path) -> None:
            def _mut(o: Dict[str, Any]) -> None:
                th = o["upstream_table_hashes"]["l4_common_age4"]
                th["physical_file_sha256"], th["canonical_sha256"] = th["canonical_sha256"], th["physical_file_sha256"]
            _edit_json(d, "evidence/step1b_r1_r6_closeout.json", _mut)
            _resign_and_repack(d)

        def _t06(d: Path) -> None:
            _edit_json(d, "SCOPE.json", lambda o: o.__setitem__("candidate_family_size_m", 1))
            _edit_json(d, "evidence/summary.json", lambda o: o.__setitem__("candidate_family_size_m", 1))
            _resign_and_repack(d)

        def _t07(d: Path) -> None:
            _edit_json(d, "SCOPE.json", lambda o: o.__setitem__("delta", 0.015))
            _edit_json(d, "contract/ESTIMAND_CONTRACT.json", lambda o: o.__setitem__("delta_nominal", 0.015))
            _resign_and_repack(d)

        def _t08(d: Path) -> None:
            _edit_json(d, "evidence/multiplicity_audit.json", lambda o: o.__setitem__("slot_simultaneous_alpha", 0.0125))
            _resign_and_repack(d)

        def _t09(d: Path) -> None:
            def _mut(o: Dict[str, Any]) -> None:
                for sk in ("calendar_5d", "calendar_10d", "calendar_30d"):
                    o["formal_by_scheme"][sk].pop("P05", None)
            _edit_json(d, "evidence/wilson_results.json", _mut)
            _resign_and_repack(d)

        def _t10(d: Path) -> None:
            def _mut(o: Dict[str, Any]) -> None:
                for sk in ("calendar_5d", "calendar_10d", "calendar_30d"):
                    o["formal_by_scheme"][sk].pop("N08B", None)
                    o["formal_by_scheme"][sk].pop("N14B", None)
            _edit_json(d, "evidence/wilson_results.json", _mut)
            _resign_and_repack(d)

        def _t11(d: Path) -> None:
            def _mut(o: Dict[str, Any]) -> None:
                p35 = o["by_base_rate"]["BR035"]["P05"]
                o["by_base_rate"]["BR020"]["P05"]["dgp_parameters"] = copy.deepcopy(p35["dgp_parameters"])
                o["by_base_rate"]["BR020"]["P05"]["dgp_parameter_hash"] = p35["dgp_parameter_hash"]
            _edit_json(d, "evidence/injection_by_base_rate.json", _mut)
            _resign_and_repack(d)

        def _t12(d: Path) -> None:
            def _mut(o: Dict[str, Any]) -> None:
                o["by_base_rate"]["BR050"]["P01"]["coverage_target_source"] = "CONDITIONAL_ORACLE_M1000_ON_BR035_P01"
            _edit_json(d, "evidence/injection_by_base_rate.json", _mut)
            _resign_and_repack(d)

        def _t13(d: Path) -> None:
            def _mut_d(o: Dict[str, Any]) -> None:
                o["cells"]["P01"]["cond_coverage_counts_4arm"][0] = 999
            def _mut_c(o: Dict[str, Any]) -> None:
                o["by_cell"]["P01"]["cond_coverage_counts_4arm"][0] = 999
            _edit_json(d, "evidence/dev_feasibility.json", _mut_d)
            _edit_json(d, "evidence/conditional_coverage.json", _mut_c)
            _resign_and_repack(d)

        def _t14(d: Path) -> None:
            def _mut(o: Dict[str, Any]) -> None:
                o["formal_by_scheme"]["calendar_5d"]["P01"]["wilson_95"]["slot1_nominal_ci"][0] = 0.9999
            _edit_json(d, "evidence/wilson_results.json", _mut)
            _resign_and_repack(d)

        def _t15(d: Path) -> None:
            def _mut(o: Dict[str, Any]) -> None:
                o["cells"]["P01"]["slot1_holm_nominal_count"] = 779
                o["decision"]["power_items"]["P01_SLOT1_NOM"]["count"] = 779
                o["decision"]["power_items"]["P01_SLOT1_NOM"]["rate"] = 0.779
                lo, hi = wilson_ci_95(779, 1000)
                o["decision"]["power_items"]["P01_SLOT1_NOM"]["wilson_95"] = [round(lo, 6), round(hi, 6)]
                o["decision"]["power_items"]["P01_SLOT1_NOM"]["passed"] = True
                o["decision"]["stage_d_verdict"] = "GO_FORMAL"
            _edit_json(d, "evidence/dev_feasibility.json", _mut)
            _resign_and_repack(d)

        def _t16(d: Path) -> None:
            _edit_json(d, "evidence/summary.json", lambda o: o.__setitem__("calibration_result", "CALIBRATION_PASS_5D_PRIMARY"))
            _resign_and_repack(d)

        def _t17(d: Path) -> None:
            def _mut_s(o: Dict[str, Any]) -> None:
                o["formal_lock_consumed"] = True
                o["formal_slots_consumed"] = 76
            def _mut_c(o: Dict[str, Any]) -> None:
                o["formal_lock_store"]["formal_lock_consumed"] = True
                o["formal_lock_store"]["store_directory_created"] = True
                o["formal_lock_store"]["total_locked_slots"] = 76
            _edit_json(d, "evidence/summary.json", _mut_s)
            _edit_json(d, "evidence/confirmation.json", _mut_c)
            _edit_json(d, "evidence/audit.json", _mut_c)
            _resign_and_repack(d)

        def _t18(d: Path) -> None:
            def _mut_c(o: Dict[str, Any]) -> None:
                o["formal_lock_store"]["total_locked_slots"] = 70
                o["formal_lock_store"]["unique_slots"] = 70
            _edit_json(d, "evidence/confirmation.json", _mut_c)
            _edit_json(d, "evidence/audit.json", _mut_c)
            _resign_and_repack(d)

        def _t19(d: Path) -> None:
            _edit_json(d, "evidence/seed_set_intersection.json", lambda o: o.__setitem__("seed_namespace", "LC5-EVO-D1.3-D13-L2-CAL30-01-V1"))
            _resign_and_repack(d)

        def _t20(d: Path) -> None:
            def _mut(o: Dict[str, Any]) -> None:
                o["intersection_v2_v1"] = 1
                o["zero_collision_verified"] = True
            _edit_json(d, "evidence/seed_set_intersection.json", _mut)
            _resign_and_repack(d)

        def _t21(d: Path) -> None:
            _edit_json(d, "SCOPE.json", lambda o: o["budget_caps"].__setitem__("max_subagent_count", 2))
            _resign_and_repack(d)

        def _t22(d: Path) -> None:
            def _mut(o: Dict[str, Any]) -> None:
                o["gpu_devices"] = 1
                o["max_workers"] = 12
            _edit_json(d, "evidence/resource_feasibility.json", _mut)
            _resign_and_repack(d)

        def _t23(d: Path) -> None:
            _edit_json(d, "evidence/summary.json", lambda o: o.__setitem__("real_y", 1))
            _resign_and_repack(d)

        def _t24(d: Path) -> None:
            _edit_json(d, "evidence/summary.json", lambda o: o["downstream_gates"].__setitem__("step_3", "ISSUED"))
            _resign_and_repack(d)

        def _t25(d: Path) -> None:
            zp = d / f"{WORK_ORDER_ID}_REVIEW.zip"
            with zipfile.ZipFile(zp, "a", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("private_local/leak.parquet", b"PAR1")

        def _t26(d: Path) -> None:
            zp = d / f"{WORK_ORDER_ID}_REVIEW.zip"
            with zipfile.ZipFile(zp, "a", compression=zipfile.ZIP_DEFLATED) as zf:
                zi = zipfile.ZipInfo("../escape.txt")
                zi.external_attr = (0o120777 & 0xFFFF) << 16
                zf.writestr(zi, b"/etc/hosts")

        def _t27(d: Path) -> None:
            def _mut(o: Dict[str, Any]) -> None:
                o["stage_d_new_cells"] = 19
                o["stage_d_reused_cells"] = 0
                o["stage_d_reused_replicates"] = 0
            _edit_json(d, "evidence/dev_feasibility.json", _mut)
            _resign_and_repack(d)

        def _t28(d: Path) -> None:
            _edit_json(d, "evidence/mde_diagnostics.json", lambda o: o.__setitem__("diagnostic_mde_is_voting", True))
            _resign_and_repack(d)

        def _t29(d: Path) -> None:
            def _mut(o: Dict[str, Any]) -> None:
                o["wave_cut_count"] = 0
                o["adopted_partition_rows"] = int(o["adopted_partition_rows"]) - 10
            _edit_json(d, "evidence/v3a_exchangeability.json", _mut)
            _resign_and_repack(d)

        def _t30(d: Path) -> None:
            def _mut(o: Dict[str, Any]) -> None:
                o["downstream_gates"]["cal30_v1"] = "CALIBRATION_PASS"
            _edit_json(d, "evidence/summary.json", _mut)
            _resign_and_repack(d)

        attacks: List[Tuple[str, str, Path, Callable[[Path], None]]] = [
            ("T01", "Mutate required_parent_sha + resign", base_eh, _t01),
            ("T02", "Mutate upstream_pool30_sha + resign", base_eh, _t02),
            ("T03", "Mutate SCOPE uncommonly checked field + resign", base_eh, _t03),
            ("T04", "Flip upstream_pool30_verified=False + resign", base_eh, _t04),
            ("T05", "Swap physical vs canonical SHA in 10-table dict + resign", base_eh, _t05),
            ("T06", "Mutate candidate_family_size_m=1 + resign", base_eh, _t06),
            ("T07", "Mutate delta=0.015 + resign", base_eh, _t07),
            ("T08", "Mutate slot_simultaneous_alpha=0.0125 + resign", base_eh, _t08),
            ("T09", "Delete hard formal env P05 in FULL_FORMAL + resign", base_ff, _t09),
            ("T10", "Delete N08B & N14B in FULL_FORMAL + resign", base_ff, _t10),
            ("T11", "Replace BR020 P05 params with BR035 params + resign", base_eh, _t11),
            ("T12", "Replace BR050 P01 truth source with BR035 + resign", base_eh, _t12),
            ("T13", "Mutate cond_coverage count violating strict<=main<=loose + resign", base_eh, _t13),
            ("T14", "Mutate Wilson 95% CI in FULL_FORMAL + resign", base_ff, _t14),
            ("T15", "Forge DEV 779/1000 as GO_FORMAL + resign", base_ff, _t15),
            ("T16", "Forge POWER_FEASIBILITY_HOLD as CALIBRATION_PASS + resign", base_eh, _t16),
            ("T17", "Forge formal lock consumed in EARLY_HOLD + resign", base_eh, _t17),
            ("T18", "Delete lock records (70/76) in FULL_FORMAL + resign", base_ff, _t18),
            ("T19", "Mutate V2 seed namespace to V1 + resign", base_eh, _t19),
            ("T20", "Hide seed intersection_v2_v1=1 + resign", base_eh, _t20),
            ("T21", "Mutate max_subagent_count=2 + resign", base_eh, _t21),
            ("T22", "Mutate gpu_devices=1 & max_workers=12 + resign", base_eh, _t22),
            ("T23", "Mutate real_y=1 + resign", base_eh, _t23),
            ("T24", "Mutate downstream step_3=ISSUED + resign", base_eh, _t24),
            ("T25", "Smuggle private_local/leak.parquet into REVIEW.zip", base_eh, _t25),
            ("T26", "Inject ../escape.txt symlink entry into REVIEW.zip", base_eh, _t26),
            ("T27", "Falsify 19 reported DEV cells as 19 new / 0 reused + resign", base_eh, _t27),
            ("T28", "Flip diagnostic_mde_is_voting=True + resign", base_eh, _t28),
            ("T29", "Forge wave_cut_count=0 with V3A partition row conflict + resign", base_eh, _t29),
            ("T30", "Flip historical cal30_v1 failure lock to PASS + resign", base_eh, _t30),
        ]

        blocked = 0
        for aid, desc, base_dir, fn in attacks:
            work_d = tbase / f"atk_{aid}"
            shutil.copytree(base_dir, work_d)
            fn(work_d)
            try:
                verify_public_card(work_d)
                details.append({"attack_id": aid, "description": desc, "blocked": False, "error": "NOT_BLOCKED"})
            except Exception as exc:
                blocked += 1
                details.append({"attack_id": aid, "description": desc, "blocked": True, "error": str(exc)})

    return {
        "schema_version": "D13_L2_CAL30_V2_TAMPER_SUMMARY_V1",
        "work_order": WORK_ORDER_ID,
        "status": "PASS" if blocked == len(attacks) else "FAIL",
        "attacks_total": len(attacks),
        "attacks_blocked": blocked,
        "dual_mode_fixtures_verified": ["EARLY_HOLD", "FULL_FORMAL"],
        "details": details,
    }


def _write_tamper_summary_and_repack(card_root: Path, tamper_doc: Dict[str, Any]) -> None:
    root = Path(card_root).resolve()
    write_canonical_json(root / "evidence/tamper_test_summary.json", tamper_doc)
    _resign_and_repack(root)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--public", action="store_true", help="Run offline V01-V12 public verification.")
    ap.add_argument("--tamper-test", action="store_true", help="Run 30-vector dual-mode tamper suite T01-T30.")
    ap.add_argument("--write-tamper-summary", action="store_true", help="Write tamper_test_summary.json, re-render REPORT.md, rebuild manifest & ZIP.")
    ap.add_argument("--allow-pending-tamper", action="store_true")
    ap.add_argument("--card-root", type=str, default=str(_CARD_ROOT))
    args = ap.parse_args()

    root = Path(args.card_root).resolve()
    if not args.public and not args.tamper_test:
        ap.error("Specify --public and/or --tamper-test")

    out: Dict[str, Any] = {}
    if args.tamper_test:
        tsum = run_tamper_suite(root)
        out["tamper_test"] = {
            "status": tsum["status"],
            "attacks_blocked": tsum["attacks_blocked"],
            "attacks_total": tsum["attacks_total"],
            "dual_mode_fixtures_verified": tsum["dual_mode_fixtures_verified"],
        }
        if args.write_tamper_summary:
            _write_tamper_summary_and_repack(root, tsum)
        if tsum["status"] != "PASS":
            failed = [d for d in tsum["details"] if not d["blocked"]]
            print(json.dumps({"tamper_test": out["tamper_test"], "failed": failed}, indent=2))
            return 1

    if args.public:
        pres = verify_public_card(root, allow_pending_tamper=args.allow_pending_tamper)
        out["public_verify"] = pres

    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
