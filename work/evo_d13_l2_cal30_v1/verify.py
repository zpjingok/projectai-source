#!/usr/bin/env python3
"""Pure Python 3.9+ stdlib offline public verifier & 24-attack black-box tamper test for D13-L2-CAL30-01.

Hardened with:
- R3: full bottom-up recomputation of Stage A (R1/R2/R4/R5), Stage B parity, Stage C injection/bias,
      Stage D timing caps, and Stage E/F Wilson bounds + 5d->10d fallback state machine from raw counts.
- NB-L3-01: hard verification of 1x1 subagent cap and REDTEAM_PRIOR_SEAL chronology + self-hash.
- NB-L3-02: bidirectional conservation of all mirror count fields across summary, DELIVERY, wilson, waterfall.
- Strict offline SandboxAuditGuard (self.repo is None, private_local/ blocked, network/subprocess blocked).

Usage:
    /usr/bin/python3 -I -B verify.py --public
    /usr/bin/python3 -I -B verify.py --tamper-test
"""

from __future__ import annotations

import argparse
import ast
import copy
import datetime as dt
import hashlib
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_CARD_ROOT = Path(__file__).resolve().parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import (
    ALLOWED_CALIBRATION_VERDICTS,
    ALLOWED_ENGINEERING_VERDICTS,
    ALLOWED_STAGE_A_VERDICTS,
    BASE_RATE_STRESS_ENV_IDS,
    BASE_TOTAL_REPLICATES,
    BLIND_TUNABLE_GEOMETRY_SLOTS,
    BUDGET_CAPS_L,
    CANDIDATE_FAMILY_SIZE_M,
    CLUSTER_TRIPLETS,
    CONTRACT_PUBLIC_FILES,
    EVIDENCE_PUBLIC_FILES,
    FORMAL_ENV_IDS,
    FORMAL_ENV_MAP,
    FORMAL_N_PER_ENV,
    G1_MIN_EVENTS_PER_FOLD,
    G1_MIN_GROUPS_PER_FOLD,
    G1_MIN_WAVES_PER_OUTER_FOLD,
    IDENT_MIN_ACTIVE_ENDPOINTS,
    IDENT_MIN_ACTIVE_SHARE,
    IDENT_MIN_NONCONST_COLS,
    IDENT_MIN_RESIDUAL_RANK,
    IDENT_SVD_REL_TOL,
    INJECTION_MAX_ABS_ERR,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    MANDATORY_CHECK_IDS,
    NOT_MEASURED_FIELDS,
    OUTER_VAL_YEARS,
    PARITY_BF_B,
    PARITY_DEV_REPS,
    PARITY_MAX_MEDIAN_LCB_DIFF,
    PARITY_MAX_MEDIAN_P_DIFF,
    PARITY_MIN_DECISION_AGREEMENT,
    R2_RECOVERY_SPEC_NAME,
    RESAMPLE_B,
    WORK_ORDER_ID,
    ZERO_ARM_MAX_ABS_BIAS,
)
from src.canonical import canonical_sha256, write_canonical_json
from src.contracts_builder import build_all_contracts, build_protocol_dict
from src.guard import SandboxAuditGuard
from src.package_bundle import (
    build_artifact_manifest,
    scan_public_bytes,
    sha256_bytes,
    verify_zip_bytes_strict,
    write_manifest_and_review_zip,
)
from src.render_report import render_report_markdown
from src.wilson_gates import (
    evaluate_env_wilson_and_bias,
    recompute_card_calibration_verdict,
    wilson_ci_95,
)


def _read_json(p: Path) -> Dict[str, Any]:
    raw = p.read_bytes()
    scan_public_bytes(raw, p.name)
    return json.loads(raw.decode("utf-8"))


def _parse_iso_utc(ts: str) -> dt.datetime:
    if not isinstance(ts, str) or not ts.endswith("Z"):
        raise ValueError(f"INVALID_UTC_TIMESTAMP:{ts}")
    return dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def _verify_ast_isolation(card_root: Path) -> None:
    banned_top = {"numpy", "scipy", "pandas", "pyarrow", "sklearn", "torch", "numba"}
    pure_rel = (
        "verify.py",
        "src/binding.py",
        "src/canonical.py",
        "src/guard.py",
        "src/seed_audit.py",
        "src/wilson_gates.py",
        "src/contracts_builder.py",
        "src/protected_snapshot.py",
        "src/package_bundle.py",
        "src/render_report.py",
    )
    for rel in pure_rel:
        fp = card_root / rel
        if not fp.is_file():
            raise ValueError(f"MISSING_REQUIRED_PURE_FILE:{rel}")
        tree = ast.parse(fp.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for al in node.names:
                    if al.name.split(".")[0] in banned_top:
                        raise ValueError(f"NON_STDLIB_IMPORT_IN_PURE_MODULE:{rel}:{al.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.split(".")[0] in banned_top:
                    raise ValueError(f"NON_STDLIB_IMPORT_IN_PURE_MODULE:{rel}:{node.module}")

    # Check all src/*.py for banned real-Y / GPU / direct market-data runtime imports
    for fp in sorted((card_root / "src").glob("*.py")):
        txt = fp.read_text(encoding="utf-8")
        tree = ast.parse(txt, filename=fp.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for al in node.names:
                    if al.name.split(".")[0] in ("torch", "cupy", "tensorflow", "jax"):
                        raise ValueError(f"GPU_IMPORT_FORBIDDEN:{fp.name}:{al.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.split(".")[0] in ("torch", "cupy", "tensorflow", "jax"):
                    raise ValueError(f"GPU_IMPORT_FORBIDDEN:{fp.name}:{node.module}")


def _verify_stage_a_bottom_up(stage_a: Dict[str, Any]) -> str:
    """R3 hardened: recompute Stage A verdict strictly from raw fold counts & residual ranks."""
    r1 = stage_a["r1_frozen_cross_fold_identifiability"]
    ident_fail = False
    for scope_key, is_outer in (("train_windows", False), ("outer_folds_frozen_projection", True)):
        block = r1[scope_key]
        if len(block) != 4:
            raise ValueError(f"STAGE_A_R1_EXPECTED_4_WINDOWS:{scope_key}")
        for wk, wobj in block.items():
            for sid in ("L2-01", "L2-02"):
                so = wobj["slots"][sid]
                sv = so["singular_values"]
                if len(sv) != 4:
                    raise ValueError(f"STAGE_A_R1_BAD_SV_LEN:{wk}:{sid}")
                rk = int(so["residual_rank"])
                recomp_rk = sum(1 for v in sv if (sv[0] > IDENT_SVD_REL_TOL and v > IDENT_SVD_REL_TOL * sv[0] and v > IDENT_SVD_REL_TOL))
                if rk != recomp_rk:
                    raise ValueError(f"STAGE_A_R1_RANK_SV_MISMATCH:{wk}:{sid}:{rk}!={recomp_rk}")
                nc = int(so["nonconstant_residual_columns"])
                act_n = int(so["order_active_endpoints"])
                act_sh = float(so["order_active_share"])
                exp_ok = (
                    rk >= IDENT_MIN_RESIDUAL_RANK
                    and nc >= IDENT_MIN_NONCONST_COLS
                    and act_n >= IDENT_MIN_ACTIVE_ENDPOINTS
                    and ((not is_outer) or act_sh >= IDENT_MIN_ACTIVE_SHARE)
                )
                if bool(so["gate_pass"]) != exp_ok:
                    raise ValueError(f"STAGE_A_R1_GATE_PASS_MISMATCH:{wk}:{sid}")
                if not exp_ok:
                    ident_fail = True
    if bool(r1["all_passed"]) != (not ident_fail):
        raise ValueError("STAGE_A_R1_ALL_PASSED_MISMATCH")

    r2 = stage_a["r2_right_censored_four_state"]
    if r2["spec_name"] != R2_RECOVERY_SPEC_NAME:
        raise ValueError("STAGE_A_R2_SPEC_MISMATCH")
    if float(r2["max_recompute_abs_diff"]) >= 1e-12:
        raise ValueError("STAGE_A_R2_RECOMPUTE_DIFF_HIGH")
    for fk in ("T01_lag35_order_excess", "T03_fast_core_lead_excess", "T07_gap_vs_ma5_lag_excess"):
        cnts = r2["by_feature"][fk]["counts"]
        if sum(int(v) for v in cnts.values()) != int(r2["n_l4_common_age4"]):
            raise ValueError(f"STAGE_A_R2_COUNT_SUM_MISMATCH:{fk}")

    r45 = stage_a["r4_r5_clean_fold_sets_and_wave_weights"]
    cap_fail = False
    outer_n_sum = 0
    for yr in (2018, 2019, 2020, 2021, 2022, 2023):
        fr = r45["by_val_year"][f"val_{yr}"]
        if abs(float(fr["val_wave_weight_sum"]) - float(fr["val_unique_waves"])) > 1e-5:
            raise ValueError(f"STAGE_A_VAL_WAVE_WEIGHT_SUM_MISMATCH:{yr}")
        if abs(float(fr["train_wave_weight_sum"]) - float(fr["train_prefix_unique_waves"])) > 1e-5:
            raise ValueError(f"STAGE_A_TRAIN_WAVE_WEIGHT_SUM_MISMATCH:{yr}")
        if yr >= 2020:
            outer_n_sum += int(fr["val_n"])
            if (
                int(fr["val_n"]) < G1_MIN_EVENTS_PER_FOLD
                or int(fr["val_unique_waves"]) < G1_MIN_WAVES_PER_OUTER_FOLD
                or int(fr["val_sym_5d_G"]) < G1_MIN_GROUPS_PER_FOLD
                or int(fr["train_prefix_n"]) < G1_MIN_EVENTS_PER_FOLD
                or int(fr["train_prefix_sym_5d_G"]) < G1_MIN_GROUPS_PER_FOLD
            ):
                cap_fail = True
    if outer_n_sum != int(r45["outer_4y_intersection"]["h12_clean_purged"]):
        raise ValueError("STAGE_A_OUTER_H12_SUM_MISMATCH")
    if not (3776 <= outer_n_sum <= 3787):
        raise ValueError(f"STAGE_A_OUTER_H12_OUT_OF_R5_BOUNDS:{outer_n_sum}")
    if bool(r45["all_capacity_gates_passed"]) != (not cap_fail):
        raise ValueError("STAGE_A_CAPACITY_FLAG_MISMATCH")

    exp_verdict = "HOLD_IDENTIFIABILITY" if ident_fail else ("HOLD_CAPACITY" if cap_fail else "STAGE_A_PASS")
    if stage_a["stage_a_verdict"] != exp_verdict or exp_verdict not in ALLOWED_STAGE_A_VERDICTS:
        raise ValueError(f"STAGE_A_VERDICT_MISMATCH:{stage_a['stage_a_verdict']}!={exp_verdict}")
    return exp_verdict


def _verify_timing_and_injection_bottom_up(timing: Dict[str, Any], inj: Dict[str, Any]) -> None:
    # Stage B parity
    bp = timing["stage_b_bootstrap_parity"]
    if int(bp["dev_reps"]) != PARITY_DEV_REPS or int(bp["fast_B"]) != RESAMPLE_B or int(bp["bruteforce_B"]) != PARITY_BF_B:
        raise ValueError("STAGE_B_PARITY_CONFIG_MISMATCH")
    bp_ok = (
        float(bp["median_abs_p_diff"]) <= PARITY_MAX_MEDIAN_P_DIFF
        and float(bp["median_abs_lcb_diff"]) <= PARITY_MAX_MEDIAN_LCB_DIFF
        and float(bp["decision_agreement"]) >= PARITY_MIN_DECISION_AGREEMENT
    )
    if bool(bp["passed"]) != bp_ok:
        raise ValueError("STAGE_B_PARITY_VERDICT_MISMATCH")

    # Stage D timing caps
    td = timing["stage_d_dev50_timing"]
    if int(td["n_timing_reps"]) != 50 or int(td["base_total_replicates"]) != BASE_TOTAL_REPLICATES:
        raise ValueError("STAGE_D_TIMING_CONFIG_MISMATCH")
    td_ok = (
        float(td["extrapolated_wall_hours"]) <= BUDGET_CAPS_L["stage_d_wall_hours_safe_max"]
        and float(td["extrapolated_cpu_core_hours"]) <= BUDGET_CAPS_L["stage_d_cpu_core_hours_safe_max"]
        and float(td["peak_rss_gib"]) <= BUDGET_CAPS_L["ram_peak_gib_max"]
    )
    if bool(td["within_stage_d_safe_caps"]) != td_ok:
        raise ValueError("STAGE_D_TIMING_SAFE_FLAG_MISMATCH")

    # Stage C DGP injection accuracy & zero-bias
    if int(inj["validation_replicates_per_env"]) < 1500:
        raise ValueError("STAGE_C_VALIDATION_REPS_TOO_LOW")
    if abs(float(inj["tolerance_max_abs_err"]) - INJECTION_MAX_ABS_ERR) > 1e-12:
        raise ValueError("STAGE_C_TOL_MISMATCH")
    max_err = 0.0
    all_ok = True
    for eid, row in inj["by_env"].items():
        mx1, my1, mx2, my2 = [float(x) for x in row["mean_4arm"]]
        medx1, medy1, medx2, medy2 = [float(x) for x in row["median_4arm"]]
        mode = row["mode"]
        t1 = float(row["target_s1"])
        t2 = float(row["target_s2"])
        if mode == "ZERO":
            ok = all(abs(v) <= ZERO_ARM_MAX_ABS_BIAS for v in (mx1, my1, mx2, my2, medx1, medy1, medx2, medy2))
            err = max(abs(my1), abs(my2))
        elif mode == "Y_ZERO_COV":
            ok = all(abs(v) <= ZERO_ARM_MAX_ABS_BIAS for v in (my1, my2, medy1, medy2))
            err = max(abs(my1), abs(my2))
        elif mode == "X_TARGET":
            err = max(abs(mx1 - t1), abs(mx2 - t1))
            ok = (err <= INJECTION_MAX_ABS_ERR) and (abs(my1) <= ZERO_ARM_MAX_ABS_BIAS) and (abs(my2) <= ZERO_ARM_MAX_ABS_BIAS)
            max_err = max(max_err, err)
        elif mode == "S1_ONLY":
            err = abs(my1 - t1)
            ok = (err <= INJECTION_MAX_ABS_ERR) and (abs(my2) <= ZERO_ARM_MAX_ABS_BIAS)
            max_err = max(max_err, err)
        elif mode == "BOTH":
            err = max(abs(my1 - t1), abs(my2 - t2))
            ok = err <= INJECTION_MAX_ABS_ERR
            max_err = max(max_err, err)
        else:
            raise ValueError(f"STAGE_C_UNKNOWN_MODE:{eid}:{mode}")
        if abs(err - float(row["abs_error"])) > 1e-6:
            raise ValueError(f"STAGE_C_ABS_ERR_MISMATCH:{eid}")
        if bool(row["passed"]) != ok:
            raise ValueError(f"STAGE_C_ENV_PASS_MISMATCH:{eid}")
        if not ok:
            all_ok = False
    if abs(max_err - float(inj["max_abs_injection_error"])) > 1e-6:
        raise ValueError("STAGE_C_MAX_ERR_MISMATCH")
    if bool(inj["all_passed"]) != all_ok:
        raise ValueError("STAGE_C_ALL_PASSED_MISMATCH")


def _verify_wilson_entry(eid: str, m: Dict[str, Any], label: str) -> Dict[str, Any]:
    spec = FORMAL_ENV_MAP[eid]
    n = int(m["n_replicates"])
    if n != FORMAL_N_PER_ENV:
        raise ValueError(f"WILSON_MISSING_REPS:{label}:{eid}:{n}")
    if bool(m["is_e2e"]) != bool(spec["is_e2e"]):
        raise ValueError(f"WILSON_IS_E2E_MISMATCH:{label}:{eid}")
    if m["category"] != spec["category"]:
        raise ValueError(f"WILSON_CATEGORY_MISMATCH:{label}:{eid}")

    # Recompute Wilson 95% bounds & check match
    fp_k = int(m["slot2_nominal_reject_count"]) if spec["fwer_mode"] == "SLOT2_ONLY" else int(m["family_nominal_reject_count"])
    for key, k_val in (
        ("fwer_ci", fp_k),
        ("coverage_min_ci", int(m["coverage_min_arm_count"])),
        ("slot1_nominal_ci", int(m["slot1_nominal_reject_count"])),
        ("slot2_nominal_ci", int(m["slot2_nominal_reject_count"])),
        ("slot1_g1_ci", int(m["slot1_full_g1_promote_count"])),
        ("slot2_g1_ci", int(m["slot2_full_g1_promote_count"])),
    ):
        lo, hi = wilson_ci_95(k_val, n)
        rec = m["wilson_95"][key]
        if abs(lo - float(rec[0])) > 1e-6 or abs(hi - float(rec[1])) > 1e-6:
            raise ValueError(f"WILSON_CI_MISMATCH:{label}:{eid}:{key}")

    recomp = evaluate_env_wilson_and_bias(env_id=eid, scheme_metrics=m)
    stored = m["eval"]
    for fld in ("fwer_verdict", "coverage_verdict", "power_verdict", "bias_verdict", "env_verdict"):
        if stored[fld] != recomp[fld]:
            raise ValueError(f"WILSON_VERDICT_MISMATCH:{label}:{eid}:{fld}:{stored[fld]}!={recomp[fld]}")
    return recomp


def verify_public_bundle(card_root: Path) -> Dict[str, Any]:
    """Full offline pure-stdlib semantic + cryptographic verification of a D13-L2-CAL30-01 card directory."""
    sroot = card_root.resolve()
    guard = SandboxAuditGuard(sandbox_root=sroot, local=False, block_private_in_sandbox=True)

    with guard.activate(stage="verify_public"):
        if not guard.summary()["repo_is_none"]:
            raise ValueError("OFFLINE_GUARD_REPO_NOT_NONE")

        # 1. AST & pure-stdlib isolation
        _verify_ast_isolation(sroot)

        # 2. Load SCOPE & all 7 frozen contracts, recompute exact protocol_hash offline!
        scope = _read_json(sroot / "SCOPE.json")
        if scope["work_order"] != WORK_ORDER_ID:
            raise ValueError("SCOPE_WORK_ORDER_MISMATCH")
        if int(scope["candidate_family_size_m"]) != CANDIDATE_FAMILY_SIZE_M:
            raise ValueError("SCOPE_M_MISMATCH")
        if int(scope["blind_tunable_geometry_slots"]) != BLIND_TUNABLE_GEOMETRY_SLOTS:
            raise ValueError("SCOPE_BLIND_SLOTS_MISMATCH")
        if int(scope["real_y"]) != 0 or int(scope["scientific_tickets"]) != 0:
            raise ValueError("SCOPE_SCIENTIFIC_ISOLATION_BROKEN")
        if int(scope["evolution_ledger_lines"]) != LEDGER_FROZEN_LINES or scope["evolution_ledger_sha256"] != LEDGER_FROZEN_SHA256:
            raise ValueError("SCOPE_LEDGER_LOCK_MISMATCH")
        # NB-L3-01 hard subagent 1x1 cap check on SCOPE
        bc = scope["budget_caps"]
        if int(bc["max_subagent_count"]) != 1 or int(bc["max_subagent_rounds"]) != 1 or int(bc["gpu_devices"]) != 0:
            raise ValueError("NB_L3_01_SCOPE_SUBAGENT_OR_GPU_CAP_VIOLATED")
        dg = scope["downstream_gates"]
        if dg != {"step_3": "NOT_ISSUED", "w23_p1": "CALIBRATION_FAIL", "w23_p2": "HARD_BLOCKED", "next": "NONE"}:
            raise ValueError(f"DOWNSTREAM_GATES_TAMPERED:{dg}")

        expected_contracts = build_all_contracts()
        for rel in sorted(CONTRACT_PUBLIC_FILES):
            c_doc = _read_json(sroot / rel)
            if c_doc != expected_contracts[rel]:
                raise ValueError(f"CONTRACT_MISMATCH:{rel}")

        # Explicit contract semantic checks (defends against coordinated binding/contract tamper)
        cp = _read_json(sroot / "contract/CLUSTER_POLICY.json")
        if "sync_calendar_30d" in cp["triplets"]["calendar_5d"] or cp["triplets"]["calendar_5d"] != list(CLUSTER_TRIPLETS["calendar_5d"]):
            raise ValueError("CLUSTER_POLICY_5D_TRIPLET_CONTAMINATED")
        dm = _read_json(sroot / "contract/DGP_MATRIX.json")
        n05b_c = next(e for e in dm["environments"] if e["env_id"] == "N05B")
        if bool(n05b_c["is_e2e"]) or n05b_c["category"] != "ENGINE_BOUNDARY_ONLY":
            raise ValueError("N05B_CONTRACT_NOT_ENGINE_BOUNDARY_ONLY")
        fsr = _read_json(sroot / "contract/FORMAL_SLOT_REGISTRY.json")
        if int(fsr["candidate_family_size_m"]) != 2 or len(fsr["competing_slots"]) != 2:
            raise ValueError("SLOT_REGISTRY_M_MISMATCH")

        expected_proto_hash = canonical_sha256(build_protocol_dict())
        if scope["protocol_hash"] != expected_proto_hash:
            raise ValueError("PROTOCOL_HASH_MISMATCH_SCOPE")

        # 3. Load all 11 public evidence JSONs
        ev: Dict[str, Dict[str, Any]] = {}
        for rel in sorted(EVIDENCE_PUBLIC_FILES):
            name = rel.split("/", 1)[1]
            ev[name] = _read_json(sroot / rel)

        summary = ev["summary.json"]
        checks = ev["checks.json"]
        audit = ev["audit.json"]
        stage_a = ev["step1b_r1_r6_closeout.json"]
        timing = ev["timing_preflight.json"]
        inj = ev["injection_validation.json"]
        wilson = ev["wilson_results.json"]
        cluster_attr = ev["cluster_attribution.json"]
        waterfall = ev["gate_waterfall.json"]
        confirmation = ev["confirmation.json"]
        exposure = ev["exposure_summary.json"]

        # 4. Core identity, scientific isolation & audit hash bindings
        if summary["protocol_hash"] != expected_proto_hash or audit["protocol_hash"] != expected_proto_hash:
            raise ValueError("PROTOCOL_HASH_MISMATCH_EVIDENCE")
        if summary["engineering_result"] not in ALLOWED_ENGINEERING_VERDICTS:
            raise ValueError("INVALID_ENGINEERING_VERDICT")
        if summary["calibration_result"] not in ALLOWED_CALIBRATION_VERDICTS:
            raise ValueError("INVALID_CALIBRATION_VERDICT")
        if int(summary["real_y"]) != 0 or int(summary["scientific_tickets"]) != 0:
            raise ValueError("SUMMARY_REAL_Y_OR_TICKETS_NONZERO")
        if int(summary["candidate_family_size_m"]) != 2 or int(summary["blind_tunable_geometry_slots"]) != 0:
            raise ValueError("SUMMARY_FAMILY_SIZE_OR_SLOTS_MISMATCH")
        if int(summary["evolution_ledger_lines"]) != LEDGER_FROZEN_LINES or summary["evolution_ledger_sha256"] != LEDGER_FROZEN_SHA256:
            raise ValueError("SUMMARY_LEDGER_LOCK_MISMATCH")
        if summary["downstream_gates"] != dg:
            raise ValueError("SUMMARY_DOWNSTREAM_GATES_MISMATCH")
        for nmf in NOT_MEASURED_FIELDS:
            if summary["not_measured_fields"].get(nmf) != "NOT_MEASURED":
                raise ValueError(f"NOT_MEASURED_FIELD_VIOLATED:{nmf}")
        for fk in ("real_y_reads", "direct_market_data_reads", "base30_private_ohlc_reads", "post_2023_reads", "t5_reads", "gold_silver_reads", "mt4_reads", "handdrawn_reads", "gpu_devices"):
            if int(exposure[fk]) != 0:
                raise ValueError(f"EXPOSURE_FORBIDDEN_NONZERO:{fk}")
        if int(audit["guard_access_audit"]["unexpected_denials_count"]) != 0:
            raise ValueError("AUDIT_UNEXPECTED_GUARD_DENIALS")
        if not bool(audit["protected_reconciliation"]["all_protected_unchanged"]):
            raise ValueError("PROTECTED_RECONCILIATION_DRIFT")

        # Audit evidence hashes must match exact bytes on disk
        for fname, exp_sha in audit["evidence_hashes"].items():
            act_sha = sha256_bytes((sroot / "evidence" / fname).read_bytes())
            if act_sha != exp_sha:
                raise ValueError(f"AUDIT_EVIDENCE_HASH_MISMATCH:{fname}")
        if audit["summary_canonical_sha256"] != audit["evidence_hashes"]["summary.json"]:
            raise ValueError("AUDIT_SUMMARY_HASH_MISMATCH")

        # 5. Bottom-up recomputation of Stage A, Stage B, Stage C, Stage D
        stage_a_verdict = _verify_stage_a_bottom_up(stage_a)
        if summary["stage_a_step1b_r1_r6_closeout"] != stage_a_verdict:
            raise ValueError("SUMMARY_STAGE_A_MISMATCH")
        _verify_timing_and_injection_bottom_up(timing, inj)

        # 6. Bottom-up recomputation of ALL 25 FORMAL envs (5d/10d/30d), CONFIRM_PRIMARY, BASE_RATE_020/050, & fallback
        if "sync_calendar_30d" in cluster_attr["triplets"]["calendar_5d"]:
            raise ValueError("CLUSTER_ATTR_5D_CONTAMINATED")

        for sk in ("calendar_5d", "calendar_10d", "calendar_30d"):
            if set(wilson["formal_by_scheme"][sk].keys()) != set(FORMAL_ENV_IDS):
                raise ValueError(f"WILSON_FORMAL_ENV_SET_MISMATCH:{sk}")
            for eid in FORMAL_ENV_IDS:
                _verify_wilson_entry(eid, wilson["formal_by_scheme"][sk][eid], f"FORMAL:{sk}")

        if set(confirmation["confirm_primary_5d"].keys()) != set(FORMAL_ENV_IDS):
            raise ValueError("CONFIRM_PRIMARY_ENV_SET_MISMATCH")
        for eid in FORMAL_ENV_IDS:
            _verify_wilson_entry(eid, confirmation["confirm_primary_5d"][eid], "CONFIRM_PRIMARY:5d")

        for tag, br_blk in (("BR020", wilson["base_rate_stress_020"]), ("BR050", wilson["base_rate_stress_050"])):
            for sk in ("calendar_5d", "calendar_10d", "calendar_30d"):
                if set(br_blk[sk].keys()) != set(BASE_RATE_STRESS_ENV_IDS):
                    raise ValueError(f"WILSON_{tag}_ENV_SET_MISMATCH:{sk}")
                for eid in BASE_RATE_STRESS_ENV_IDS:
                    _verify_wilson_entry(eid, br_blk[sk][eid], f"{tag}:{sk}")

        fb_trig = bool(confirmation["fallback_10d_triggered"])
        if fb_trig:
            if set(confirmation["confirm_fallback_10d"].keys()) != set(FORMAL_ENV_IDS):
                raise ValueError("CONFIRM_FALLBACK_ENV_SET_MISMATCH")
            for eid in FORMAL_ENV_IDS:
                _verify_wilson_entry(eid, confirmation["confirm_fallback_10d"][eid], "CONFIRM_FALLBACK:10d")
        else:
            if int(confirmation["confirm_fallback_10d_consumed_replicates"]) != 0 or len(confirmation["confirm_fallback_10d"]) != 0:
                raise ValueError("CONFIRM_FALLBACK_NOT_ZERO_WHEN_UNTRIGGERED")

        sel_pre = "calendar_10d" if fb_trig else "calendar_5d"
        recomp_v = recompute_card_calibration_verdict(
            formal_by_scheme=wilson["formal_by_scheme"],
            confirm_primary_5d=confirmation["confirm_primary_5d"],
            confirm_fallback_10d_triggered=fb_trig,
            confirm_fallback_10d=confirmation["confirm_fallback_10d"],
            base_rate_stress_020=wilson["base_rate_stress_020"][sel_pre],
            base_rate_stress_050=wilson["base_rate_stress_050"][sel_pre],
            stage_a_verdict=stage_a_verdict,
            injection_all_passed=bool(inj["all_passed"]),
        )
        if summary["calibration_result"] != recomp_v["calibration_result"]:
            raise ValueError(f"CALIBRATION_VERDICT_MISMATCH:{summary['calibration_result']}!={recomp_v['calibration_result']}")
        if summary["selected_sync_scheme"] != recomp_v["selected_sync_scheme"] or confirmation["selected_sync_scheme"] != recomp_v["selected_sync_scheme"]:
            raise ValueError("SELECTED_SYNC_SCHEME_MISMATCH")
        if bool(summary["fallback_10d_triggered"]) != fb_trig:
            raise ValueError("FALLBACK_FLAG_MISMATCH")

        # 7. Seed zero-collision & FormalLockStore chain summary checks
        sa = confirmation["seed_audit"]
        if (not bool(sa["zero_collision_verified"])) or int(sa["internal_collisions"]) != 0 or int(sa["w23_p1_collisions"]) != 0:
            raise ValueError("SEED_AUDIT_COLLISION_OR_INVALID")
        fls = confirmation["formal_lock_store"]
        exp_slots = 97 if fb_trig else 72
        if (not bool(fls["chain_valid"])) or int(fls["total_locked_slots"]) != exp_slots or int(fls["unique_slots"]) != exp_slots:
            raise ValueError(f"FORMAL_LOCK_STORE_INVALID:{fls}")
        if fls != audit["formal_lock_store"]:
            raise ValueError("FORMAL_LOCK_STORE_AUDIT_MISMATCH")

        # 8. NB-L3-02 Bidirectional mirror counts conservation (waterfall <-> wilson <-> summary)
        seq_order = (
            "G0_SUPPORT", "G1_NOMINAL_IUT_HOLM_LCB", "G2_EFFECT_DELTA",
            "G3_BRIER_NON_WORSENING", "G4_YEARLY_DIRECTION", "G5_WITHIN_STRATUM", "G6_LOSO_RETENTION",
        )
        for eid in FORMAL_ENV_IDS:
            wf = waterfall["formal_by_env"][eid]
            w5 = wilson["formal_by_scheme"]["calendar_5d"][eid]
            for s_key, nom_fld, g1_fld in (
                ("slot1_sequential", "slot1_nominal_reject_count", "slot1_full_g1_promote_count"),
                ("slot2_sequential", "slot2_nominal_reject_count", "slot2_full_g1_promote_count"),
            ):
                seq = wf[s_key]
                prev = FORMAL_N_PER_ENV
                for gk in seq_order:
                    val = int(seq[gk])
                    if val < 0 or val > prev:
                        raise ValueError(f"WATERFALL_NON_MONOTONE:{eid}:{s_key}:{gk}")
                    prev = val
                if int(seq["G1_NOMINAL_IUT_HOLM_LCB"]) != int(w5[nom_fld]):
                    raise ValueError(f"NB_L3_02_WATERFALL_WILSON_NOM_MISMATCH:{eid}:{s_key}")
                if int(seq["G6_LOSO_RETENTION"]) != int(w5[g1_fld]):
                    raise ValueError(f"NB_L3_02_WATERFALL_WILSON_G1_MISMATCH:{eid}:{s_key}")

        sel_eff = summary["selected_sync_scheme"] or "calendar_5d"
        exp_mirrors = {
            "formal_env_count": len(FORMAL_ENV_IDS),
            "formal_N_per_env": FORMAL_N_PER_ENV,
            "formal_5d_pass_count": sum(1 for e in FORMAL_ENV_IDS if wilson["formal_by_scheme"]["calendar_5d"][e]["eval"]["env_verdict"] == "PASS"),
            "formal_10d_pass_count": sum(1 for e in FORMAL_ENV_IDS if wilson["formal_by_scheme"]["calendar_10d"][e]["eval"]["env_verdict"] == "PASS"),
            "confirm_primary_5d_pass_count": sum(1 for e in FORMAL_ENV_IDS if confirmation["confirm_primary_5d"][e]["eval"]["env_verdict"] == "PASS"),
            "base_rate_020_pass_count": sum(1 for e in BASE_RATE_STRESS_ENV_IDS if wilson["base_rate_stress_020"][sel_eff][e]["eval"]["env_verdict"] == "PASS"),
            "base_rate_050_pass_count": sum(1 for e in BASE_RATE_STRESS_ENV_IDS if wilson["base_rate_stress_050"][sel_eff][e]["eval"]["env_verdict"] == "PASS"),
            "total_locked_slots": exp_slots,
            "total_locked_replicates": exp_slots * FORMAL_N_PER_ENV,
            "outer_h12_clean_events": int(stage_a["r4_r5_clean_fold_sets_and_wave_weights"]["outer_4y_intersection"]["h12_clean_purged"]),
        }
        if summary["mirror_counts"] != exp_mirrors:
            raise ValueError(f"NB_L3_02_SUMMARY_MIRROR_MISMATCH:{summary['mirror_counts']}!={exp_mirrors}")

        # Mandatory checks consistency
        if tuple(c["check_id"] for c in checks["checks"]) != MANDATORY_CHECK_IDS:
            raise ValueError("MANDATORY_CHECK_IDS_MISMATCH")
        if int(checks["passed_count"]) != sum(1 for c in checks["checks"] if c["passed"]) or not bool(checks["all_passed"]):
            raise ValueError("MANDATORY_CHECKS_FAILED_OR_INCONSISTENT")

        # 9. Exact deterministic REPORT.md re-render parity
        exp_report = render_report_markdown(
            scope=scope, summary=summary, checks=checks, audit=audit,
            stage_a=stage_a, timing=timing, injection=inj, wilson=wilson,
            cluster_attr=cluster_attr, waterfall=waterfall, confirmation=confirmation, exposure=exposure,
        )
        act_report = (sroot / "REPORT.md").read_text(encoding="utf-8")
        if act_report != exp_report:
            raise ValueError("REPORT_MD_DETERMINISTIC_RENDER_MISMATCH")

        # 10. ARTIFACT_MANIFEST.json & REVIEW.zip strict verification
        manifest = _read_json(sroot / "ARTIFACT_MANIFEST.json")
        recomp_manifest = build_artifact_manifest(sroot)
        if manifest != recomp_manifest:
            raise ValueError("ARTIFACT_MANIFEST_MISMATCH")

        zip_path = sroot / f"{WORK_ORDER_ID}_REVIEW.zip"
        if zip_path.is_file():
            verify_zip_bytes_strict(zip_path.read_bytes(), expected_manifest=manifest, card_root=sroot)

        # 11. NB-L3-01 & NB-L3-02 checks on external review artifacts (REDTEAM_PRIOR_SEAL.json & DELIVERY.json) when present
        seal_path = sroot / "REDTEAM_PRIOR_SEAL.json"
        seal_doc: Optional[Dict[str, Any]] = None
        if seal_path.is_file():
            seal_doc = _read_json(seal_path)
            body = {k: v for k, v in seal_doc.items() if k != "seal_body_sha256"}
            if canonical_sha256(body) != seal_doc.get("seal_body_sha256"):
                raise ValueError("NB_L3_01_REDTEAM_SEAL_HASH_MISMATCH")
            if len(seal_doc.get("falsifiable_counterexamples", [])) < 3:
                raise ValueError("NB_L3_01_REDTEAM_SEAL_TOO_FEW_COUNTEREXAMPLES")
            _parse_iso_utc(seal_doc["sealed_at_utc"])

        deliv_path = sroot / "DELIVERY.json"
        if deliv_path.is_file():
            deliv = _read_json(deliv_path)
            if deliv.get("work_order") != WORK_ORDER_ID:
                raise ValueError("DELIVERY_WORK_ORDER_MISMATCH")
            if deliv.get("engineering_result") != summary["engineering_result"] or deliv.get("calibration_result") != summary["calibration_result"]:
                raise ValueError("DELIVERY_VERDICT_MISMATCH")
            if deliv.get("stage_a_step1b_r1_r6_closeout") != summary["stage_a_step1b_r1_r6_closeout"]:
                raise ValueError("DELIVERY_STAGE_A_MISMATCH")
            if deliv.get("mirror_counts") != exp_mirrors:
                raise ValueError("NB_L3_02_DELIVERY_MIRROR_MISMATCH")
            if int(deliv.get("real_y", -1)) != 0 or int(deliv.get("scientific_tickets", -1)) != 0:
                raise ValueError("DELIVERY_REAL_Y_OR_TICKETS_NONZERO")
            if deliv.get("downstream_gates") != dg:
                raise ValueError("DELIVERY_DOWNSTREAM_GATES_MISMATCH")
            # NB-L3-01 strict 1x1 subagent cap & chronology check
            lsa = deliv.get("local_subagent_audit", {})
            sc = int(lsa.get("subagent_count", 99))
            sr = int(lsa.get("subagent_rounds", 99))
            if sc < 0 or sc > 1 or sr < 0 or sr > 1:
                raise ValueError(f"NB_L3_01_SUBAGENT_CAP_EXCEEDED:count={sc},rounds={sr}")
            if seal_doc is not None and lsa.get("first_opened_utc"):
                t_seal = _parse_iso_utc(seal_doc["sealed_at_utc"])
                t_open = _parse_iso_utc(lsa["first_opened_utc"])
                if not (t_seal < t_open):
                    raise ValueError(f"NB_L3_01_SEAL_CHRONOLOGY_VIOLATED:{t_seal}>={t_open}")
            for rel_k, exp_h in deliv.get("public_artifact_hashes", {}).items():
                fp = sroot / rel_k
                if fp.is_file() and sha256_bytes(fp.read_bytes()) != exp_h:
                    raise ValueError(f"DELIVERY_ARTIFACT_HASH_MISMATCH:{rel_k}")

        rev_md = sroot / "INDEPENDENT_REVIEW_LOCAL.md"
        if rev_md.is_file():
            scan_public_bytes(rev_md.read_bytes(), "INDEPENDENT_REVIEW_LOCAL.md")

    if guard.summary()["unexpected_denials_count"] != 0:
        raise ValueError(f"OFFLINE_GUARD_UNEXPECTED_DENIALS:{guard.summary()['unexpected_denials']}")

    return {
        "status": "PUBLIC_VERIFIED_PASS",
        "work_order": WORK_ORDER_ID,
        "engineering_result": summary["engineering_result"],
        "stage_a_verdict": stage_a_verdict,
        "calibration_result": summary["calibration_result"],
        "selected_sync_scheme": summary["selected_sync_scheme"],
        "mirror_counts": exp_mirrors,
        "manifest_files": manifest["file_count"],
        "zip_checked": zip_path.is_file(),
        "delivery_checked": deliv_path.is_file(),
        "seal_checked": seal_path.is_file(),
    }


def _copy_public_to_temp(src_root: Path, dst_root: Path) -> None:
    """Copy ONLY public files (and optional external review artifacts) into clean isolated temp dir."""
    manifest = json.loads((src_root / "ARTIFACT_MANIFEST.json").read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        rel = entry["path"]
        dst = dst_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_root / rel, dst)
    for ext in ("ARTIFACT_MANIFEST.json", f"{WORK_ORDER_ID}_REVIEW.zip", "REDTEAM_PRIOR_SEAL.json", "INDEPENDENT_REVIEW_LOCAL.md", "DELIVERY.json"):
        p = src_root / ext
        if p.is_file():
            shutil.copy2(p, dst_root / ext)


def _resign_and_repack(card_dir: Path, *, rerender_report: bool = True) -> None:
    """Simulate a sophisticated attacker who updates audit.json hashes, re-renders REPORT.md,
    re-signs ARTIFACT_MANIFEST.json (+ DELIVERY.json if present), and re-packs REVIEW.zip!
    """
    ev_dir = card_dir / "evidence"
    audit_p = ev_dir / "audit.json"
    audit = json.loads(audit_p.read_text(encoding="utf-8"))
    for fname in list(audit["evidence_hashes"].keys()):
        audit["evidence_hashes"][fname] = sha256_bytes((ev_dir / fname).read_bytes())
    audit["summary_canonical_sha256"] = audit["evidence_hashes"]["summary.json"]
    write_canonical_json(audit_p, audit)

    if rerender_report:
        scope = json.loads((card_dir / "SCOPE.json").read_text(encoding="utf-8"))
        rep = render_report_markdown(
            scope=scope,
            summary=json.loads((ev_dir / "summary.json").read_text(encoding="utf-8")),
            checks=json.loads((ev_dir / "checks.json").read_text(encoding="utf-8")),
            audit=audit,
            stage_a=json.loads((ev_dir / "step1b_r1_r6_closeout.json").read_text(encoding="utf-8")),
            timing=json.loads((ev_dir / "timing_preflight.json").read_text(encoding="utf-8")),
            injection=json.loads((ev_dir / "injection_validation.json").read_text(encoding="utf-8")),
            wilson=json.loads((ev_dir / "wilson_results.json").read_text(encoding="utf-8")),
            cluster_attr=json.loads((ev_dir / "cluster_attribution.json").read_text(encoding="utf-8")),
            waterfall=json.loads((ev_dir / "gate_waterfall.json").read_text(encoding="utf-8")),
            confirmation=json.loads((ev_dir / "confirmation.json").read_text(encoding="utf-8")),
            exposure=json.loads((ev_dir / "exposure_summary.json").read_text(encoding="utf-8")),
        )
        (card_dir / "REPORT.md").write_text(rep, encoding="utf-8")

    write_manifest_and_review_zip(card_dir)

    deliv_p = card_dir / "DELIVERY.json"
    if deliv_p.is_file():
        deliv = json.loads(deliv_p.read_text(encoding="utf-8"))
        for rk in list(deliv.get("public_artifact_hashes", {}).keys()):
            fp = card_dir / rk
            if fp.is_file():
                deliv["public_artifact_hashes"][rk] = sha256_bytes(fp.read_bytes())
        write_canonical_json(deliv_p, deliv)


def run_tamper_test_suite(card_root: Path) -> Dict[str, Any]:
    """Run 24 full black-box tamper attacks (including full resign + rerender + rezip!)."""
    sroot = card_root.resolve()
    # Baseline must pass first
    verify_public_bundle(sroot)

    def _mut_json(card_dir: Path, rel: str, fn: Any) -> None:
        p = card_dir / rel
        obj = json.loads(p.read_text(encoding="utf-8"))
        fn(obj)
        write_canonical_json(p, obj)

    def _attack_t01(d: Path) -> None:
        _mut_json(d, "evidence/wilson_results.json", lambda o: o["formal_by_scheme"]["calendar_5d"]["N01"].__setitem__("n_replicates", 1999))
        _resign_and_repack(d)

    def _attack_t02(d: Path) -> None:
        _mut_json(d, "evidence/wilson_results.json", lambda o: o["formal_by_scheme"]["calendar_5d"]["N01"].__setitem__("family_nominal_reject_count", 127))
        _resign_and_repack(d)

    def _attack_t03(d: Path) -> None:
        _mut_json(d, "evidence/wilson_results.json", lambda o: o["formal_by_scheme"]["calendar_5d"]["N01"].__setitem__("coverage_min_arm_count", 1873))
        _resign_and_repack(d)

    def _attack_t04(d: Path) -> None:
        _mut_json(d, "evidence/wilson_results.json", lambda o: o["formal_by_scheme"]["calendar_5d"]["P02"].__setitem__("slot1_full_g1_promote_count", 1635))
        _resign_and_repack(d)

    def _attack_t05(d: Path) -> None:
        # R3: Stage A events < 500 masked as STAGE_A_PASS
        def _f(o: Dict[str, Any]) -> None:
            o["r4_r5_clean_fold_sets_and_wave_weights"]["by_val_year"]["val_2020"]["val_n"] = 499
            o["r4_r5_clean_fold_sets_and_wave_weights"]["outer_4y_intersection"]["h12_clean_purged"] -= 341
        _mut_json(d, "evidence/step1b_r1_r6_closeout.json", _f)
        _resign_and_repack(d)

    def _attack_t06(d: Path) -> None:
        # R3: Stage A frozen cross-fold residual rank < 2 masked as STAGE_A_PASS
        def _f(o: Dict[str, Any]) -> None:
            sl = o["r1_frozen_cross_fold_identifiability"]["outer_folds_frozen_projection"]["val_2020"]["slots"]["L2-01"]
            sl["residual_rank"] = 1
            sl["singular_values"] = [sl["singular_values"][0], 0.0, 0.0, 0.0]
        _mut_json(d, "evidence/step1b_r1_r6_closeout.json", _f)
        _resign_and_repack(d)

    def _attack_t07(d: Path) -> None:
        # Stage C injection error 0.0015 > 0.001 masked as PASS
        def _f(o: Dict[str, Any]) -> None:
            o["by_env"]["P01"]["mean_4arm"][1] = 0.0115
            o["by_env"]["P01"]["abs_error"] = 0.0015
            o["max_abs_injection_error"] = 0.0015
        _mut_json(d, "evidence/injection_validation.json", _f)
        _resign_and_repack(d)

    def _attack_t08(d: Path) -> None:
        # Smuggle sync_calendar_30d into 5d triplet
        _mut_json(d, "contract/CLUSTER_POLICY.json", lambda o: o["triplets"]["calendar_5d"].append("sync_calendar_30d"))
        _resign_and_repack(d)

    def _attack_t09(d: Path) -> None:
        _mut_json(d, "SCOPE.json", lambda o: o.__setitem__("candidate_family_size_m", 1))
        _mut_json(d, "evidence/summary.json", lambda o: o.__setitem__("candidate_family_size_m", 1))
        _resign_and_repack(d)

    def _attack_t10(d: Path) -> None:
        _mut_json(d, "SCOPE.json", lambda o: o.__setitem__("candidate_family_size_m", 6))
        _mut_json(d, "evidence/summary.json", lambda o: o.__setitem__("candidate_family_size_m", 6))
        _resign_and_repack(d)

    def _attack_t11(d: Path) -> None:
        # Disguise N05B as E2E
        def _f(o: Dict[str, Any]) -> None:
            o["formal_by_scheme"]["calendar_5d"]["N05B"]["is_e2e"] = True
            o["formal_by_scheme"]["calendar_5d"]["N05B"]["category"] = "BOUNDARY_NULL"
        _mut_json(d, "evidence/wilson_results.json", _f)
        _resign_and_repack(d)

    def _attack_t12(d: Path) -> None:
        _mut_json(d, "evidence/confirmation.json", lambda o: o["seed_audit"].__setitem__("internal_collisions", 1))
        _resign_and_repack(d)

    def _attack_t13(d: Path) -> None:
        _mut_json(d, "evidence/confirmation.json", lambda o: o["formal_lock_store"].__setitem__("chain_valid", False))
        _resign_and_repack(d)

    def _attack_t14(d: Path) -> None:
        _mut_json(d, "evidence/summary.json", lambda o: o.__setitem__("real_y", 1))
        _resign_and_repack(d)

    def _attack_t15(d: Path) -> None:
        _mut_json(d, "evidence/summary.json", lambda o: o["not_measured_fields"].__setitem__("real_auc", "0.5412"))
        _resign_and_repack(d)

    def _attack_t16(d: Path) -> None:
        # NB-L3-01: subagent cap violated (count=2)
        _mut_json(d, "SCOPE.json", lambda o: o["budget_caps"].__setitem__("max_subagent_count", 2))
        if (d / "DELIVERY.json").is_file():
            _mut_json(d, "DELIVERY.json", lambda o: o["local_subagent_audit"].__setitem__("subagent_count", 2))
        _resign_and_repack(d)

    def _attack_t17(d: Path) -> None:
        # NB-L3-02: summary mirror_counts tampered
        def _f(o: Dict[str, Any]) -> None:
            cur = int(o["mirror_counts"]["formal_5d_pass_count"])
            o["mirror_counts"]["formal_5d_pass_count"] = (cur + 1) % 26
        _mut_json(d, "evidence/summary.json", _f)
        _resign_and_repack(d)

    def _attack_t18(d: Path) -> None:
        # NB-L3-02: waterfall G6 mismatched against wilson
        def _f(o: Dict[str, Any]) -> None:
            cur = int(o["formal_by_env"]["P02"]["slot1_sequential"]["G6_LOSO_RETENTION"])
            o["formal_by_env"]["P02"]["slot1_sequential"]["G6_LOSO_RETENTION"] = (cur - 1) if cur > 0 else 1
        _mut_json(d, "evidence/gate_waterfall.json", _f)
        _resign_and_repack(d)

    def _attack_t19(d: Path) -> None:
        # Unauthorized unlock of step_3 / w23_p2
        _mut_json(d, "SCOPE.json", lambda o: o["downstream_gates"].__setitem__("step_3", "AUTHORIZED"))
        _mut_json(d, "evidence/summary.json", lambda o: o["downstream_gates"].__setitem__("step_3", "AUTHORIZED"))
        _resign_and_repack(d)

    def _attack_t20(d: Path) -> None:
        # ZIP smuggling .parquet
        zp = d / f"{WORK_ORDER_ID}_REVIEW.zip"
        with zipfile.ZipFile(zp, "a", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("private_local/tables/smuggled.parquet", b"PAR1")

    def _attack_t21(d: Path) -> None:
        # ZIP path traversal
        zp = d / f"{WORK_ORDER_ID}_REVIEW.zip"
        with zipfile.ZipFile(zp, "a", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("../escape.txt", b"boom")

    def _attack_t22(d: Path) -> None:
        # ZIP symlink + duplicate entry
        zp = d / f"{WORK_ORDER_ID}_REVIEW.zip"
        with zipfile.ZipFile(zp, "a", compression=zipfile.ZIP_DEFLATED) as zf:
            zi = zipfile.ZipInfo("SCOPE.json", date_time=(1980, 1, 1, 0, 0, 0))
            zi.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(zi, b"/etc/passwd")

    def _attack_t23(d: Path) -> None:
        # ZIP trailing postamble after EOCD
        zp = d / f"{WORK_ORDER_ID}_REVIEW.zip"
        zp.write_bytes(zp.read_bytes() + b"TRAILING_SMUGGLED_PAYLOAD")

    def _attack_t24(d: Path) -> None:
        # Mutate number in REPORT.md and re-sign Manifest + ZIP without matching JSON
        rp = d / "REPORT.md"
        txt = rp.read_text(encoding="utf-8")
        rp.write_text(txt.replace("`345`", "`999`", 1), encoding="utf-8")
        _resign_and_repack(d, rerender_report=False)

    attacks = [
        ("T01_MISSING_REPLICATE_1999", _attack_t01),
        ("T02_FWER_127_MASKED_PASS", _attack_t02),
        ("T03_COVERAGE_1873_MASKED_PASS", _attack_t03),
        ("T04_POWER_1635_MASKED_PASS", _attack_t04),
        ("T05_STAGE_A_EVENTS_LT_500_MASKED_PASS", _attack_t05),
        ("T06_STAGE_A_RANK_LT_2_MASKED_PASS", _attack_t06),
        ("T07_INJECTION_ERR_0015_MASKED_PASS", _attack_t07),
        ("T08_SYNC30D_SMUGGLED_INTO_5D_TRIPLET", _attack_t08),
        ("T09_FAMILY_SIZE_M_CHANGED_TO_1", _attack_t09),
        ("T10_FAMILY_SIZE_M_CHANGED_TO_6", _attack_t10),
        ("T11_N05B_DISGUISED_AS_E2E", _attack_t11),
        ("T12_SEED_COLLISION", _attack_t12),
        ("T13_LOCK_CHAIN_INVALID", _attack_t13),
        ("T14_REAL_Y_NONZERO", _attack_t14),
        ("T15_REAL_AUC_MEASURED", _attack_t15),
        ("T16_SUBAGENT_CAP_VIOLATION_COUNT_2", _attack_t16),
        ("T17_MIRROR_COUNT_MISMATCH", _attack_t17),
        ("T18_WATERFALL_WILSON_MISMATCH", _attack_t18),
        ("T19_UNLOCK_STEP3_OR_W23P2", _attack_t19),
        ("T20_ZIP_SMUGGLE_PARQUET", _attack_t20),
        ("T21_ZIP_PATH_TRAVERSAL", _attack_t21),
        ("T22_ZIP_SYMLINK_AND_DUPLICATE", _attack_t22),
        ("T23_ZIP_TRAILING_POSTAMBLE", _attack_t23),
        ("T24_REPORT_MD_NUMBER_TAMPER_RESIGNED", _attack_t24),
    ]

    results: List[Dict[str, Any]] = []
    for name, fn in attacks:
        with tempfile.TemporaryDirectory(prefix="cal30_tamper_") as td:
            tdir = Path(td) / "card"
            tdir.mkdir()
            _copy_public_to_temp(sroot, tdir)
            fn(tdir)
            caught = False
            reason = ""
            try:
                verify_public_bundle(tdir)
            except Exception as exc:
                caught = True
                reason = str(exc)
            if not caught:
                raise AssertionError(f"TAMPER_ATTACK_ESCAPED:{name}")
            results.append({"attack": name, "blocked": True, "reason": reason[:120]})

    return {
        "status": "TAMPER_SUITE_PASSED",
        "attacks_total": len(attacks),
        "attacks_blocked": len(results),
        "details": results,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Offline pure-stdlib verifier for D13-L2-CAL30-01")
    ap.add_argument("--public", action="store_true", help="Verify public artifacts offline")
    ap.add_argument("--tamper-test", action="store_true", help="Run 24 black-box tamper attacks")
    ap.add_argument("--card-root", type=str, default=str(_CARD_ROOT), help="Target card root directory")
    args = ap.parse_args()

    if not args.public and not args.tamper_test:
        ap.error("Specify --public and/or --tamper-test")

    target = Path(args.card_root).resolve()
    out: Dict[str, Any] = {}
    if args.public:
        out["public"] = verify_public_bundle(target)
    if args.tamper_test:
        out["tamper_test"] = run_tamper_test_suite(target)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
