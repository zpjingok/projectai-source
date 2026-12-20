#!/usr/bin/env python3
"""Offline pure Python 3.9+ stdlib verifier and adversarial tamper-test suite for W23-P1.

Usage:
    /usr/bin/python3 -I -B verify.py --public
    /usr/bin/python3 -I -B verify.py --tamper-test

Zero third-party packages (zero numpy/scipy). Zero host-path assumptions.
Works identically in shallow `/tmp/a` and deeply nested `/tmp/a/b/c` blank directories.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Set, Tuple

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from src.binding import (
    ACTUAL_PARENT_SHA,
    ALL_22_SLOTS,
    ANTIGRAVITY_SHA256,
    BLIND_TUNABLE_GEOMETRY_SLOTS,
    BUDGET_CAPS,
    CAL_REV1_R2_COMMIT_SHA,
    CAL_V2_SHA256,
    CARD_ID,
    CARD_ORDER,
    CLOSE_SHA256,
    CP5_BASELINE_SHA,
    ENV_ORDER,
    ENV_SPECS,
    EXTERNAL_REVIEW_NAMES,
    FORMAL_LOCK_DIR_RELPATH,
    FORMAL_MANIFEST_ID,
    FROZEN_POOLS_DECLARATION,
    G1_DELTA,
    G1_TWO_DELTA,
    LOCAL_ONLY_NAMES,
    M_PREREGISTERED,
    NOT_MEASURED_FIELDS,
    SURVIVING_CARDS,
    UPSTREAM_COMMITMENTS,
    V3A_MAX_ABS_BIAS,
    V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
    W23_G0_OUTER_COUNTS,
)
from src.calibration_v2 import (
    CONFIRM_RATIO_TOL,
    CONFIRM_REL_SE_MAX,
    FORMAL_DRIFT_TOL,
    FORMAL_N,
    MAX_BISECTION_ITERS,
    PRECISION_LADDER,
    SEARCH_REL_SE_MAX,
    AuthorizedFormalRunManifest,
    CalibrationSpec,
    FormalLockRerunError,
    FormalLockStore,
    SeedCollisionError,
    SeedRegistry,
    _receipt_digest,
    combine_gate_and_drift_verdict,
    compute_formal_lock_key,
    compute_slot_key,
    evaluate_formal_env_gates,
    evaluate_formal_injection_drift,
    evaluate_null_gate_2000,
    evaluate_power_gate_2000,
    run_formal_single,
    size_confirm_rounds,
)
from src.canonical import (
    CanonicalError,
    assert_canonical_json_bytes,
    canonical_bytes,
    canonical_loads,
    canonical_sha256,
    write_canonical_json,
)
from src.dgp_spec import (
    build_frozen_formal_manifest,
    compute_pool_verdict,
    evaluate_v3a_hard_gate,
)
from src.guard import SandboxAuditGuard
from src.logreg_g1_stdlib import (
    run_mini_g1_pipeline_stdlib,
    weighted_delong_auc_and_influence,
    weighted_delong_bruteforce,
)
from src.package_bundle import (
    build_artifact_manifest,
    is_whitelisted_public_relpath,
    scan_public_bytes,
)
from src.prereg_slots import build_preregistered_m_block
from src.render_report import render_report_from_dicts
from src.seed_audit import collect_historical_forbidden_seeds, run_full_22slot_seed_audit


class VerifyFailure(RuntimeError):
    """Structured semantic failure raised by verify_public_package."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"[{code}] {detail}" if detail else f"[{code}]")
        self.code = code
        self.detail = detail


def _fail(code: str, detail: str = "") -> None:
    raise VerifyFailure(code, detail)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_strict_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_finite_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


# Strict schema whitelists & forbidden real-outcome key deep-scan rules (BLOCKER-W23P1-02 / 04 / 06)
FORBIDDEN_REAL_OUTCOME_EXACT_KEYS: FrozenSet[str] = frozenset(
    {
        "real_labels",
        "real_class_counts",
        "real_base_rate",
        "real_power",
        "real_auc",
        "real_p_value",
        "real_pnl",
        "real_win_rate",
        "real_mfe",
        "real_mae",
        "y_primary",
        "y_true",
        "y_label",
        "y_outcome",
        "future_return",
        "net_advance_h32",
        "r_h32",
        "raw_parquet_reads",
        "real_y_reads",
    }
)

FORBIDDEN_REAL_OUTCOME_KEY_RE = re.compile(
    r"(?:^|[^a-z0-9])("
    r"real_labels|real_class_counts|real_base_rate|real_power|real_auc|"
    r"real_p_value|real_pnl|real_win_rate|real_mfe|real_mae|"
    r"y_primary|y_true|y_label|y_outcome|future_return|net_advance_h32|r_h32|"
    r"raw_parquet_reads|real_y_reads"
    r")(?:$|[^a-z0-9])",
    re.I,
)

SCOPE_ALLOWED_TOP_KEYS: FrozenSet[str] = frozenset(
    {
        "actual_parent_sha",
        "blind_tunable_geometry_slots",
        "branch",
        "budget_caps",
        "cal_rev1_r2_commit_sha",
        "card_id",
        "contracts",
        "cp5_baseline_sha",
        "cp5_gate_parent_note",
        "cp5_signoff_ref",
        "dependencies",
        "formal_manifest_id",
        "formal_manifest_sha256",
        "frozen_pools_declaration",
        "input_scope",
        "m_preregistered",
        "permissions",
        "protocol_hash",
        "protocol_version",
        "schema_version",
        "stop_point",
        "surviving_cards_in_scope",
        "surviving_pools_in_scope",
        "total_formal_slots",
        "w23_g0_commit_sha",
        "w23_p0_commit_sha",
    }
)

SUMMARY_ALLOWED_TOP_KEYS: FrozenSet[str] = frozenset(
    {
        "blind_tunable_geometry_slots",
        "cal_rev1_r2_binding",
        "card_id",
        "cards",
        "dce_p_historical_footnote",
        "dgp_contract",
        "frozen_pools_declaration",
        "m_preregistered",
        "not_measured_fields",
        "overall_summary",
        "pipeline_contract",
        "preregistered_m_block",
        "protocol_hash",
        "protocol_version",
        "raw_parquet_reads",
        "real_y_used",
        "schema_version",
        "science_tickets_consumed",
    }
)

CARD_ALLOWED_KEYS: FrozenSet[str] = frozenset(
    {
        "card_id",
        "delta",
        "dgp_covariate_audit",
        "environments",
        "family",
        "fold_isolation_summary",
        "independent_pool_no_or_merge",
        "inherited_w23_g0_outer_counts",
        "m_preregistered",
        "pool",
        "pool_verdict",
        "seed_root",
        "two_delta",
        "w_slot_id",
    }
)

ENV_ALLOWED_KEYS: FrozenSet[str] = frozenset(
    {
        "card",
        "effect_summary",
        "enforce_injection_drift",
        "env_id",
        "env_kind",
        "env_verdict",
        "env_verdict_reason",
        "formal_executed",
        "formal_receipt",
        "search_confirm",
        "seed_commitments_sha256",
        "seed_stage_plan",
        "slot_key",
        "slot_sha256",
        "target_vec",
        "v3a_diagnostics",
    }
)

AUDIT_ALLOWED_TOP_KEYS: FrozenSet[str] = frozenset(
    {
        "attempts",
        "budget",
        "card_id",
        "environment",
        "formal_lock_replay_audit",
        "guard_access_audit",
        "not_applicable_items",
        "private_output_commitments",
        "protected_reconciliation",
        "schema_version",
        "seed_disjointness_audit",
        "unverified_scope_for_offline",
        "upstream_input_commitments",
    }
)

CHECKS_ALLOWED_TOP_KEYS: FrozenSet[str] = frozenset(
    {
        "all_checks_passed",
        "card_id",
        "checks",
        "checks_passed",
        "checks_total",
        "schema_version",
    }
)

ATTEMPTS_BREAKDOWN_KEYS: Tuple[str, ...] = (
    "smoke_attempts",
    "pilot_attempts",
    "incident_resume_attempts",
    "readonly_resume_attempts",
    "formal_slot_attempts",
    "repackage_readonly_attempts",
)
ATTEMPTS_ALLOWED_KEYS: FrozenSet[str] = frozenset(ATTEMPTS_BREAKDOWN_KEYS) | frozenset({"total_attempts"})


def _scan_forbidden_real_outcome_keys(obj: Any, doc_name: str, path: str = "$") -> None:
    """Recursively fail-closed on any forbidden real-outcome key anywhere in public JSONs."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            child_path = f"{path}.{k}"
            k_low = str(k).lower()
            is_forbidden = (k_low in FORBIDDEN_REAL_OUTCOME_EXACT_KEYS) or bool(
                FORBIDDEN_REAL_OUTCOME_KEY_RE.search(k_low)
            )
            if is_forbidden:
                if (
                    doc_name == "evidence/summary.json"
                    and path == "$.not_measured_fields"
                    and k in NOT_MEASURED_FIELDS
                ):
                    if v != "NOT_MEASURED":
                        _fail("FORBIDDEN_REAL_Y_MEASURED", f"{doc_name}:{child_path}={v!r}")
                elif (
                    doc_name == "evidence/summary.json"
                    and path.startswith("$.preregistered_m_block.slot_manifest[")
                    and k == "real_p_value"
                ):
                    if v != "NOT_MEASURED":
                        _fail("FORBIDDEN_REAL_Y_MEASURED", f"{doc_name}:{child_path}={v!r}")
                elif doc_name == "evidence/summary.json" and child_path == "$.raw_parquet_reads":
                    if not (_is_strict_int(v) and v == 0):
                        _fail("FORBIDDEN_REAL_Y_OR_TICKET_USED", f"{doc_name}:{child_path}={v!r}")
                elif doc_name == "SCOPE.json" and child_path in (
                    "$.input_scope.zero_raw_parquet_reads",
                    "$.input_scope.zero_real_y_reads",
                ):
                    if v is not True:
                        _fail("SCOPE_FORBIDDEN_PERMISSION_ENABLED", f"{doc_name}:{child_path}={v!r}")
                else:
                    _fail("FORBIDDEN_REAL_OUTCOME_KEY_DETECTED", f"{doc_name}:{child_path}={v!r}")
            _scan_forbidden_real_outcome_keys(v, doc_name, child_path)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _scan_forbidden_real_outcome_keys(item, doc_name, f"{path}[{idx}]")


def _verify_checks(checks: Dict[str, Any]) -> None:
    """Strict validation of evidence/checks.json (BLOCKER-W23P1-06)."""
    if not isinstance(checks, dict):
        _fail("LOCAL_CHECKS_SCHEMA_INVALID", "checks.json must be object")
    if set(checks.keys()) != CHECKS_ALLOWED_TOP_KEYS:
        _fail("LOCAL_CHECKS_SCHEMA_INVALID", f"keys={sorted(checks.keys())}")
    if checks.get("card_id") != CARD_ID:
        _fail("LOCAL_CHECKS_CARD_ID_MISMATCH", str(checks.get("card_id")))
    clist = checks.get("checks")
    if not isinstance(clist, list) or len(clist) == 0:
        _fail("LOCAL_CHECKS_EMPTY", "checks list must be non-empty")
    for idx, item in enumerate(clist):
        if not isinstance(item, dict) or not isinstance(item.get("check_id"), str) or not item["check_id"]:
            _fail("LOCAL_CHECK_ITEM_INVALID", f"idx={idx}")
        if item.get("passed") is not True:
            _fail("LOCAL_CHECK_ITEM_FAILED", f"idx={idx} check_id={item['check_id']} passed={item.get('passed')!r}")
    cp = checks.get("checks_passed")
    ct = checks.get("checks_total")
    if not (_is_strict_int(cp) and _is_strict_int(ct)) or cp != len(clist) or ct != len(clist):
        _fail("LOCAL_CHECKS_COUNT_MISMATCH", f"passed={cp} total={ct} len={len(clist)}")
    if checks.get("all_checks_passed") is not True:
        _fail("LOCAL_CHECKS_NOT_ALL_PASSED", str(checks.get("all_checks_passed")))


def _check_contract_and_verbatim_hashes(root: Path) -> Dict[str, str]:
    expected = {
        "contract/D1_2_1_CLOSE.md": (CLOSE_SHA256, "CONTRACT_CLOSE_SHA256_MISMATCH"),
        "contract/D1_2_1_ANTIGRAVITY.md": (ANTIGRAVITY_SHA256, "CONTRACT_ANTIGRAVITY_SHA256_MISMATCH"),
        "src/calibration_v2.py": (CAL_V2_SHA256, "CALIBRATION_V2_SHA256_MISMATCH"),
    }
    actuals: Dict[str, str] = {}
    for rel, (exp_sha, err_code) in expected.items():
        p = root / rel
        if not p.is_file() or p.is_symlink():
            _fail(err_code, f"missing or symlink: {rel}")
        raw = p.read_bytes()
        sha = _sha256_bytes(raw)
        if sha != exp_sha:
            _fail(err_code, f"expected={exp_sha} actual={sha}")
        actuals[rel] = sha
    return actuals


def _load_strict_canonical_public_json(root: Path, rel: str) -> Any:
    p = root / rel
    if not p.is_file() or p.is_symlink():
        _fail("MISSING_PUBLIC_JSON", rel)
    raw = p.read_bytes()
    try:
        scan_public_bytes(raw, rel)
    except ValueError as exc:
        _fail("PUBLIC_CONTENT_SCAN_FAILED", str(exc))
    try:
        return assert_canonical_json_bytes(raw, context=rel)
    except CanonicalError as exc:
        _fail("NON_CANONICAL_JSON", f"{rel}: {exc.code} {exc.detail}")
    return None


def _verify_scope(scope: Dict[str, Any], expected_manifest_sha: str) -> None:
    if not isinstance(scope, dict) or set(scope.keys()) != SCOPE_ALLOWED_TOP_KEYS:
        _fail("SCOPE_UNEXPECTED_TOP_KEYS", str(sorted(scope.keys()) if isinstance(scope, dict) else type(scope)))
    if scope.get("card_id") != CARD_ID:
        _fail("SCOPE_CARD_ID_MISMATCH", str(scope.get("card_id")))
    if scope.get("actual_parent_sha") != ACTUAL_PARENT_SHA:
        _fail("SCOPE_PARENT_SHA_MISMATCH", str(scope.get("actual_parent_sha")))
    if scope.get("cp5_baseline_sha") != CP5_BASELINE_SHA:
        _fail("SCOPE_CP5_SHA_MISMATCH", str(scope.get("cp5_baseline_sha")))
    if scope.get("cal_rev1_r2_commit_sha") != CAL_REV1_R2_COMMIT_SHA:
        _fail("SCOPE_CAL_COMMIT_MISMATCH", str(scope.get("cal_rev1_r2_commit_sha")))
    if scope.get("stop_point") != "NEXT_NONE":
        _fail("SCOPE_STOP_POINT_INVALID", str(scope.get("stop_point")))
    if scope.get("m_preregistered") != M_PREREGISTERED:
        _fail("SCOPE_M_PREREGISTERED_MISMATCH", str(scope.get("m_preregistered")))
    if scope.get("blind_tunable_geometry_slots") != BLIND_TUNABLE_GEOMETRY_SLOTS:
        _fail("SCOPE_BLIND_GEOMETRY_SLOTS_NONZERO", str(scope.get("blind_tunable_geometry_slots")))
    if scope.get("formal_manifest_sha256") != expected_manifest_sha:
        _fail("SCOPE_MANIFEST_SHA256_MISMATCH", str(scope.get("formal_manifest_sha256")))
    if scope.get("total_formal_slots") != len(ALL_22_SLOTS):
        _fail("SCOPE_TOTAL_SLOTS_MISMATCH", str(scope.get("total_formal_slots")))

    perms = scope.get("permissions", {})
    required_false = (
        "allow_2024_a24",
        "allow_2025_2026",
        "allow_t5",
        "allow_outcomes_y",
        "allow_real_p2_unblind",
        "allow_raw_parquet_read",
        "allow_handdrawn_strategy_v2",
        "allow_volume_oi",
        "allow_gpu",
        "allow_ledger_write",
        "allow_git_push",
        "other_cards_in_contract_authorized",
    )
    for k in required_false:
        if perms.get(k) is not False:
            _fail("SCOPE_FORBIDDEN_PERMISSION_ENABLED", f"{k}={perms.get(k)!r}")

    fpools = scope.get("frozen_pools_declaration", {})
    if set(fpools.keys()) != set(FROZEN_POOLS_DECLARATION.keys()):
        _fail("FROZEN_POOLS_SET_MISMATCH", str(sorted(fpools.keys())))
    for pname, exp_fp in FROZEN_POOLS_DECLARATION.items():
        act = fpools[pname]
        if act.get("status") != "HOLD_CAPACITY_FROZEN":
            _fail("FROZEN_POOL_STATUS_INVALID", f"{pname}={act.get('status')}")
        if act.get("promotable") is not False:
            _fail("FROZEN_POOL_PROMOTABLE_TRUE", pname)
        if act.get("merge_or_allowed") is not False:
            _fail("FROZEN_POOL_MERGE_OR_TRUE", pname)
        if act.get("w23_g0_min_outer_val_n_fold") != exp_fp["w23_g0_min_outer_val_n_fold"]:
            _fail("FROZEN_POOL_COUNT_MISMATCH", pname)


def _verify_precision_stats_dict(
    st: Any,
    target_val: float,
    ctx: str,
    *,
    require_rung_fields: bool = False,
) -> None:
    """Verify exact internal consistency of a calibration_v2 compute_precision_stats dict."""
    if not isinstance(st, dict) or st.get("finite") is not True:
        _fail("PRECISION_STATS_INVALID", f"{ctx}: not finite dict")
    n = st.get("n")
    if not _is_strict_int(n) or n < 2:
        _fail("PRECISION_STATS_N_INVALID", f"{ctx}: n={n!r}")
    for fld in ("mean", "sample_sd", "se", "rel_se", "ratio", "abs_rel_err"):
        if not _is_finite_num(st.get(fld)):
            _fail("PRECISION_STATS_NONFINITE", f"{ctx}: {fld}={st.get(fld)!r}")
    sample_sd = float(st["sample_sd"])
    if sample_sd < 0.0:
        _fail("PRECISION_STATS_NEGATIVE_SD", f"{ctx}: sample_sd={sample_sd}")
    exp_se = sample_sd / math.sqrt(float(n))
    exp_rel_se = exp_se / abs(float(target_val))
    exp_ratio = float(st["mean"]) / float(target_val)
    exp_err = abs(exp_ratio - 1.0)
    if abs(float(st["se"]) - exp_se) > 1e-9:
        _fail("PRECISION_STATS_SE_MISMATCH", f"{ctx}: saved={st['se']} exp={exp_se}")
    if abs(float(st["rel_se"]) - exp_rel_se) > 1e-9:
        _fail("PRECISION_STATS_REL_SE_MISMATCH", f"{ctx}: saved={st['rel_se']} exp={exp_rel_se}")
    if abs(float(st["ratio"]) - exp_ratio) > 1e-9:
        _fail("PRECISION_STATS_RATIO_MISMATCH", f"{ctx}: saved={st['ratio']} exp={exp_ratio}")
    if abs(float(st["abs_rel_err"]) - exp_err) > 1e-9:
        _fail("PRECISION_STATS_ABS_REL_ERR_MISMATCH", f"{ctx}: saved={st['abs_rel_err']} exp={exp_err}")
    if require_rung_fields:
        rung_n = st.get("rung_n")
        if not _is_strict_int(rung_n) or rung_n != n:
            _fail("PRECISION_TRACE_RUNG_N_MISMATCH", f"{ctx}: rung_n={rung_n!r} n={n!r}")
        met = st.get("met_precision")
        if not isinstance(met, bool):
            _fail("PRECISION_TRACE_MET_FLAG_MISMATCH", f"{ctx}: met_precision={met!r}")
        if met and exp_rel_se > SEARCH_REL_SE_MAX + 1e-9:
            _fail("PRECISION_TRACE_MET_FLAG_MISMATCH", f"{ctx}: met=True but rel_se={exp_rel_se}")
        if (not met) and exp_rel_se <= SEARCH_REL_SE_MAX - 1e-9:
            _fail("PRECISION_TRACE_MET_FLAG_MISMATCH", f"{ctx}: met=False but rel_se={exp_rel_se}")


def _verify_adaptive_point_eval(ev: Any, target_val: float, ctx: str) -> int:
    """Verify exact PRECISION_LADDER prefix, escalation stopping rule, draws_used, and stats consistency."""
    if not isinstance(ev, dict):
        _fail("SEARCH_POINT_EVAL_INVALID", ctx)
    pt = ev.get("precision_trace")
    if not isinstance(pt, list) or len(pt) == 0 or len(pt) > len(PRECISION_LADDER):
        _fail("SEARCH_PRECISION_LADDER_MISMATCH", f"{ctx}: invalid trace length")
    observed_rungs: List[int] = []
    for r in pt:
        if not isinstance(r, dict) or not _is_strict_int(r.get("rung_n")):
            _fail("SEARCH_PRECISION_LADDER_MISMATCH", f"{ctx}: non-int rung_n")
        observed_rungs.append(int(r["rung_n"]))
    expected_prefix = list(PRECISION_LADDER[: len(pt)])
    if observed_rungs != expected_prefix:
        _fail("SEARCH_PRECISION_LADDER_MISMATCH", f"{ctx}: observed={observed_rungs} expected={expected_prefix}")

    status = ev.get("status")
    for idx, rung in enumerate(pt):
        _verify_precision_stats_dict(rung, target_val, f"{ctx}:rung_{idx}", require_rung_fields=True)
        if idx < len(pt) - 1:
            if rung.get("met_precision") is not False:
                _fail("SEARCH_ESCALATION_STOP_VIOLATED", f"{ctx}: intermediate rung {idx} met_precision=True")
        else:
            if status == "OK":
                if rung.get("met_precision") is not True or float(rung["rel_se"]) > SEARCH_REL_SE_MAX + 1e-9:
                    _fail("SEARCH_FINAL_RUNG_PRECISION_UNMET", f"{ctx}: status=OK rel_se={rung['rel_se']}")
            elif status == "HOLD_PRECISION_UNMET":
                if len(pt) != len(PRECISION_LADDER) or rung.get("met_precision") is not False:
                    _fail("SEARCH_ESCALATION_STOP_VIOLATED", f"{ctx}: invalid HOLD_PRECISION_UNMET")

    draws_used = ev.get("draws_used")
    if not _is_strict_int(draws_used) or draws_used != observed_rungs[-1]:
        _fail("SEARCH_DRAWS_USED_MISMATCH", f"{ctx}: draws_used={draws_used!r} last_rung={observed_rungs[-1]}")
    st = ev.get("stats")
    _verify_precision_stats_dict(st, target_val, f"{ctx}:stats", require_rung_fields=True)
    if canonical_sha256(st) != canonical_sha256(pt[-1]):
        _fail("SEARCH_STATS_TRACE_MISMATCH", f"{ctx}: stats != precision_trace[-1]")
    return int(draws_used)


def _verify_search_confirm_trace(
    card_id: str,
    env_id: str,
    sc: Any,
    target_val: float,
    seed_stage_plan: Dict[str, Any],
) -> None:
    """Strictly verify search precision ladder, draw conservation, best-point, and confirm stats (BLOCKER-W23P1-01)."""
    slot_ctx = f"{card_id}:{env_id}"
    if not isinstance(sc, dict):
        _fail("POWER_SEARCH_CONFIRM_MISSING", slot_ctx)

    pre = sc.get("precheck")
    if not isinstance(pre, dict) or not isinstance(pre.get("lo"), dict) or not isinstance(pre.get("hi"), dict):
        _fail("SEARCH_PRECHECK_MISSING", slot_ctx)
    if pre["lo"].get("iteration") != 0 or pre["hi"].get("iteration") != 1:
        _fail("SEARCH_PRECHECK_ITER_INDEX_MISMATCH", slot_ctx)
    lo_draws = _verify_adaptive_point_eval(pre["lo"], target_val, f"{slot_ctx}:precheck_lo")
    hi_draws = _verify_adaptive_point_eval(pre["hi"], target_val, f"{slot_ctx}:precheck_hi")
    if (
        not _is_finite_num(pre.get("ratio_lo"))
        or abs(float(pre["ratio_lo"]) - float(pre["lo"]["stats"]["ratio"])) > 1e-9
        or not _is_finite_num(pre.get("ratio_hi"))
        or abs(float(pre["ratio_hi"]) - float(pre["hi"]["stats"]["ratio"])) > 1e-9
    ):
        _fail("SEARCH_PRECHECK_RATIO_MISMATCH", slot_ctx)

    iters = sc.get("iterations", [])
    if not isinstance(iters, list) or len(iters) > MAX_BISECTION_ITERS:
        _fail("SEARCH_ITERATIONS_INVALID", slot_ctx)

    iter_draw_pairs: List[Tuple[int, int]] = [(0, lo_draws), (1, hi_draws)]
    for idx, rec in enumerate(iters, start=1):
        if not isinstance(rec, dict):
            _fail("SEARCH_ITER_INVALID", f"{slot_ctx}:iter_{idx}")
        if rec.get("bisection_iter") != idx or rec.get("seed_iteration") != idx + 1:
            _fail("SEARCH_ITER_INDEX_MISMATCH", f"{slot_ctx}:iter_{idx}")
        d_used = _verify_adaptive_point_eval(rec, target_val, f"{slot_ctx}:iter_{idx}")
        iter_draw_pairs.append((idx + 1, d_used))

    sum_search_draws = sum(cnt for _, cnt in iter_draw_pairs)
    sc_total = sc.get("search_draws_total")
    if not _is_strict_int(sc_total) or sc_total != sum_search_draws:
        _fail("SEARCH_DRAWS_TOTAL_MISMATCH", f"{slot_ctx}: saved={sc_total!r} sum={sum_search_draws}")

    raw_ssp = seed_stage_plan.get("search_iter_draw_counts")
    if not isinstance(raw_ssp, list):
        _fail("SEED_STAGE_PLAN_SEARCH_MISMATCH", f"{slot_ctx}: missing search_iter_draw_counts")
    ssp_pairs: List[Tuple[int, int]] = []
    for pair in raw_ssp:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2 or not (_is_strict_int(pair[0]) and _is_strict_int(pair[1])):
            _fail("SEED_STAGE_PLAN_SEARCH_MISMATCH", f"{slot_ctx}: malformed pair {pair!r}")
        ssp_pairs.append((int(pair[0]), int(pair[1])))
    if ssp_pairs != iter_draw_pairs:
        _fail("SEED_STAGE_PLAN_SEARCH_MISMATCH", f"{slot_ctx}: ssp={ssp_pairs} trace={iter_draw_pairs}")

    sel = sc.get("selected_point")
    if sc.get("verdict") == "READY_FOR_FORMAL":
        if pre["lo"].get("status") != "OK" or pre["hi"].get("status") != "OK":
            _fail("SEARCH_PRECHECK_NOT_OK_IN_READY", slot_ctx)
        if not iters or not isinstance(sel, dict):
            _fail("SEARCH_SELECTED_POINT_MISSING", slot_ctx)
        best_it = None
        for rec in iters:
            if rec.get("status") != "OK":
                _fail("SEARCH_ITER_NOT_OK_IN_READY", slot_ctx)
            st = rec["stats"]
            if best_it is None or float(st["abs_rel_err"]) < float(best_it["stats"]["abs_rel_err"]) - 1e-12:
                best_it = rec
        if best_it is None or int(best_it["bisection_iter"]) != int(sel["bisection_iter"]):
            _fail("SEARCH_BEST_POINT_MISMATCH", slot_ctx)
        if canonical_sha256(sel) != canonical_sha256(best_it):
            _fail("SEARCH_BEST_POINT_MISMATCH", f"{slot_ctx}: selected_point payload mismatch")

        cf = sc.get("confirm")
        if not isinstance(cf, dict) or cf.get("verdict") != "PASS":
            _fail("CONFIRM_NOT_PASS_IN_READY", slot_ctx)
        if not _is_finite_num(cf.get("param")) or abs(float(cf["param"]) - float(sel["param"])) > 1e-11:
            _fail("CONFIRM_PARAM_MISMATCH_SELECTED", slot_ctx)
        exp_n_cf = size_confirm_rounds(float(sel["stats"]["sample_sd"]), target_val, CONFIRM_REL_SE_MAX)
        if (
            not _is_strict_int(cf.get("planned_n"))
            or not _is_strict_int(cf.get("draws_used"))
            or int(cf["planned_n"]) != exp_n_cf
            or int(cf["draws_used"]) != exp_n_cf
            or not _is_strict_int(sc.get("confirm_draws_total"))
            or int(sc["confirm_draws_total"]) != exp_n_cf
            or not _is_strict_int(seed_stage_plan.get("confirm_n"))
            or int(seed_stage_plan["confirm_n"]) != exp_n_cf
        ):
            _fail("CONFIRM_ROUND_SIZING_MISMATCH", f"{slot_ctx}: planned={cf.get('planned_n')} exp={exp_n_cf}")
        cf_st = cf.get("stats")
        _verify_precision_stats_dict(cf_st, target_val, f"{slot_ctx}:confirm", require_rung_fields=False)
        if int(cf_st["n"]) != exp_n_cf:
            _fail("CONFIRM_STATS_N_MISMATCH", f"{slot_ctx}: stats.n={cf_st['n']} exp={exp_n_cf}")
        if float(cf_st["rel_se"]) > CONFIRM_REL_SE_MAX + 1e-12:
            _fail("CONFIRM_REL_SE_EXCEEDED_CLAIMED_PASS", f"{slot_ctx}: rel_se={cf_st['rel_se']}")
        if float(cf_st["abs_rel_err"]) > CONFIRM_RATIO_TOL + 1e-12:
            _fail("CONFIRM_RATIO_DRIFT_CLAIMED_PASS", f"{slot_ctx}: err={cf_st['abs_rel_err']}")


def _verify_audit_sections(
    audit: Dict[str, Any],
    recomp_counts: Dict[str, int],
    executed_slot_keys: Set[str],
) -> None:
    """Strictly validate ALL governance & accounting sections of evidence/audit.json (BLOCKER-W23P1-04 / 07)."""
    if not isinstance(audit, dict) or set(audit.keys()) != AUDIT_ALLOWED_TOP_KEYS:
        _fail("AUDIT_UNEXPECTED_TOP_KEYS", str(sorted(audit.keys()) if isinstance(audit, dict) else type(audit)))
    if audit.get("card_id") != CARD_ID:
        _fail("AUDIT_CARD_ID_MISMATCH", str(audit.get("card_id")))

    # (a) formal_lock_replay_audit header & slot coverage
    rep_hdr = audit.get("formal_lock_replay_audit")
    if not isinstance(rep_hdr, dict):
        _fail("AUDIT_REPLAY_HEADER_NOT_OK", "missing formal_lock_replay_audit")
    if rep_hdr.get("all_replay_ok") is not True:
        _fail("AUDIT_REPLAY_HEADER_NOT_OK", f"all_replay_ok={rep_hdr.get('all_replay_ok')!r}")
    if not _is_strict_int(rep_hdr.get("total_draws_executed_during_replay")) or rep_hdr["total_draws_executed_during_replay"] != 0:
        _fail("AUDIT_REPLAY_HEADER_NONZERO_DRAWS", str(rep_hdr.get("total_draws_executed_during_replay")))
    per_slot = rep_hdr.get("per_slot")
    if not isinstance(per_slot, dict):
        _fail("AUDIT_REPLAY_SLOTS_MISMATCH", "per_slot not dict")
    if (
        not _is_strict_int(rep_hdr.get("slots_verified"))
        or rep_hdr["slots_verified"] != len(ALL_22_SLOTS)
        or rep_hdr["slots_verified"] != recomp_counts["formal_executed"]
        or set(per_slot.keys()) != executed_slot_keys
    ):
        _fail("AUDIT_REPLAY_SLOTS_MISMATCH", f"slots_verified={rep_hdr.get('slots_verified')} exec={recomp_counts['formal_executed']}")

    # (b) guard_access_audit
    ga = audit.get("guard_access_audit")
    if not isinstance(ga, dict):
        _fail("AUDIT_GUARD_SENTINELS_FAILED", "missing guard_access_audit")
    sp = ga.get("sentinel_probes")
    if not isinstance(sp, dict) or sp.get("all_passed") is not True:
        _fail("AUDIT_GUARD_SENTINELS_FAILED", f"all_passed={sp.get('all_passed') if isinstance(sp, dict) else None!r}")
    probes = sp.get("probes")
    ptot = sp.get("probes_total")
    ppass = sp.get("probes_passed")
    if (
        not isinstance(probes, list)
        or not (_is_strict_int(ptot) and _is_strict_int(ppass))
        or ptot < 14
        or ptot != len(probes)
        or ppass != ptot
        or not all(isinstance(p, dict) and p.get("passed") is True for p in probes)
    ):
        _fail("AUDIT_GUARD_SENTINELS_FAILED", f"passed={ppass} total={ptot}")
    pgs = ga.get("parent_guard_snapshot")
    if (
        not _is_strict_int(ga.get("total_unexpected_denials"))
        or ga["total_unexpected_denials"] != 0
        or not _is_strict_int(ga.get("worker_unexpected_denials_total"))
        or ga["worker_unexpected_denials_total"] != 0
        or not isinstance(pgs, dict)
        or not _is_strict_int(pgs.get("unexpected_denial_count"))
        or pgs["unexpected_denial_count"] != 0
        or not isinstance(pgs.get("unexpected_denials"), list)
        or len(pgs["unexpected_denials"]) != 0
    ):
        _fail("AUDIT_GUARD_UNEXPECTED_DENIALS", f"total={ga.get('total_unexpected_denials')}")

    # (c) protected_reconciliation
    pr = audit.get("protected_reconciliation")
    if not isinstance(pr, dict):
        _fail("AUDIT_PROTECTED_CORE_V1_FAILED", "missing protected_reconciliation")
    if pr.get("core_v1_frozen_11_of_11_ok") is not True:
        _fail("AUDIT_PROTECTED_CORE_V1_FAILED", str(pr.get("core_v1_frozen_11_of_11_ok")))
    if pr.get("ledger_345_lines_sha256_ok") is not True:
        _fail("AUDIT_PROTECTED_LEDGER_FAILED", str(pr.get("ledger_345_lines_sha256_ok")))
    if not _is_strict_int(pr.get("mismatch_count")) or pr["mismatch_count"] != 0:
        _fail("AUDIT_PROTECTED_MISMATCH_NONZERO", str(pr.get("mismatch_count")))
    p_chk = pr.get("protected_files_checked")
    p_unc = pr.get("protected_files_unchanged")
    if not (_is_strict_int(p_chk) and _is_strict_int(p_unc)) or p_chk <= 0 or p_unc != p_chk:
        _fail("AUDIT_PROTECTED_COUNT_MISMATCH", f"unchanged={p_unc} checked={p_chk}")

    # (d) budget
    bud = audit.get("budget")
    if not isinstance(bud, dict) or bud.get("within_builder_caps") is not True:
        _fail("AUDIT_BUDGET_CAPS_EXCEEDED", f"within_builder_caps={bud.get('within_builder_caps') if isinstance(bud, dict) else None!r}")
    if canonical_sha256(bud.get("caps")) != canonical_sha256(BUDGET_CAPS):
        _fail("AUDIT_BUDGET_CAPS_SCHEMA_MISMATCH", "budget.caps differs from frozen BUDGET_CAPS")
    actual_cap_checks = (
        ("actual_wall_minutes", float(BUDGET_CAPS["builder_wall_minutes"])),
        ("actual_cpu_core_hours", float(BUDGET_CAPS["builder_cpu_core_hours"])),
        ("peak_rss_gib", float(BUDGET_CAPS["max_ram_gib"])),
        ("temp_disk_gib", float(BUDGET_CAPS["max_temp_disk_gib"])),
        ("retained_public_gib", float(BUDGET_CAPS["max_retained_disk_gib"])),
    )
    for field_name, cap_val in actual_cap_checks:
        val = bud.get(field_name)
        if not _is_finite_num(val) or float(val) < 0.0 or float(val) > cap_val:
            _fail("AUDIT_BUDGET_ACTUAL_EXCEEDS_CAP", f"{field_name}={val!r} cap={cap_val}")

    # (e) upstream_input_commitments
    up = audit.get("upstream_input_commitments")
    if not isinstance(up, dict) or set(up.keys()) != set(UPSTREAM_COMMITMENTS.keys()):
        _fail("AUDIT_UPSTREAM_KEYS_MISMATCH", str(sorted(up.keys()) if isinstance(up, dict) else type(up)))
    for rel, exp_u in UPSTREAM_COMMITMENTS.items():
        act_u = up[rel]
        if (
            not isinstance(act_u, dict)
            or act_u.get("verified") is not True
            or not _is_strict_int(act_u.get("rows"))
            or act_u["rows"] != exp_u["rows"]
            or act_u.get("canonical_sha256") != exp_u["canonical_sha256"]
            or not _is_strict_int(act_u.get("raw_bytes"))
            or act_u["raw_bytes"] <= 0
        ):
            _fail("AUDIT_UPSTREAM_COMMITMENT_MISMATCH", rel)

    # (f) attempts conservation
    att = audit.get("attempts")
    if not isinstance(att, dict) or set(att.keys()) != ATTEMPTS_ALLOWED_KEYS:
        _fail("AUDIT_ATTEMPTS_SCHEMA_INVALID", str(sorted(att.keys()) if isinstance(att, dict) else type(att)))
    for k in ATTEMPTS_ALLOWED_KEYS:
        if not _is_strict_int(att.get(k)) or att[k] < 0:
            _fail("AUDIT_ATTEMPTS_VALUE_INVALID", f"{k}={att.get(k)!r}")
    if att["formal_slot_attempts"] != len(ALL_22_SLOTS) or att["smoke_attempts"] < 1 or att["pilot_attempts"] < 1:
        _fail("AUDIT_ATTEMPTS_CONSERVATION_MISMATCH", f"formal={att['formal_slot_attempts']} smoke={att['smoke_attempts']} pilot={att['pilot_attempts']}")
    sum_cats = sum(att[k] for k in ATTEMPTS_BREAKDOWN_KEYS)
    if sum_cats != att["total_attempts"]:
        _fail("AUDIT_ATTEMPTS_CONSERVATION_MISMATCH", f"sum={sum_cats} total={att['total_attempts']}")


def _verify_all_22_slots_and_audit(
    scope: Dict[str, Any],
    summary: Dict[str, Any],
    audit: Dict[str, Any],
    expected_manifest_sha: str,
) -> Dict[str, Any]:
    if not isinstance(summary, dict) or set(summary.keys()) != SUMMARY_ALLOWED_TOP_KEYS:
        _fail("SUMMARY_UNEXPECTED_TOP_KEYS", str(sorted(summary.keys()) if isinstance(summary, dict) else type(summary)))
    if summary.get("m_preregistered") != M_PREREGISTERED:
        _fail("SUMMARY_M_PREREGISTERED_MISMATCH", str(summary.get("m_preregistered")))
    if summary.get("blind_tunable_geometry_slots") != BLIND_TUNABLE_GEOMETRY_SLOTS:
        _fail("SUMMARY_BLIND_GEOMETRY_SLOTS_NONZERO", str(summary.get("blind_tunable_geometry_slots")))
    if summary.get("real_y_used") is not False or summary.get("raw_parquet_reads") != 0 or summary.get("science_tickets_consumed") != 0:
        _fail("FORBIDDEN_REAL_Y_OR_TICKET_USED", "real_y_used/raw_parquet_reads/science_tickets non-zero")

    nm = summary.get("not_measured_fields", {})
    for k in NOT_MEASURED_FIELDS:
        if nm.get(k) != "NOT_MEASURED":
            _fail("FORBIDDEN_REAL_Y_MEASURED", f"{k}={nm.get(k)!r}")

    # Verify frozen pools in summary match SCOPE
    if summary.get("frozen_pools_declaration") != scope.get("frozen_pools_declaration"):
        _fail("SUMMARY_FROZEN_POOLS_MISMATCH", "summary vs scope frozen pools differ")

    # Recompute m=15 SE_max planning block
    exp_m_block = build_preregistered_m_block()
    if canonical_sha256(summary.get("preregistered_m_block")) != canonical_sha256(exp_m_block):
        _fail("PREREGISTERED_M_BLOCK_MISMATCH", "recomputed m=15 block differs")

    cal_b = summary.get("cal_rev1_r2_binding", {})
    if cal_b.get("manifest_sha256") != expected_manifest_sha or cal_b.get("bound_lock_dir") is not None:
        _fail("MANIFEST_SHA256_MISMATCH", f"summary manifest={cal_b.get('manifest_sha256')}")
    if cal_b.get("calibration_v2_sha256") != CAL_V2_SHA256:
        _fail("SUMMARY_CAL_V2_SHA256_MISMATCH", str(cal_b.get("calibration_v2_sha256")))

    replay_per_slot = audit.get("formal_lock_replay_audit", {}).get("per_slot", {})
    slot_stage_plans: Dict[str, Dict[str, Any]] = {}
    executed_slot_keys: Set[str] = set()
    recomp_counts = {"formal_executed": 0, "PASS": 0, "HOLD": 0, "INJECTION_DRIFT_HOLD": 0, "FAIL": 0, "INVALID": 0}
    recomp_card_verdicts: Dict[str, str] = {}

    cards = summary.get("cards", {})
    if tuple(cards.keys()) != CARD_ORDER and set(cards.keys()) != set(CARD_ORDER):
        _fail("CARDS_SET_MISMATCH", str(sorted(cards.keys())))

    for card_id in CARD_ORDER:
        c = cards[card_id]
        if not isinstance(c, dict) or set(c.keys()) != CARD_ALLOWED_KEYS:
            _fail("CARD_UNEXPECTED_KEYS", f"{card_id}: {sorted(c.keys()) if isinstance(c, dict) else type(c)}")
        pool_name = SURVIVING_CARDS[card_id]["pool"]
        seed_root = SURVIVING_CARDS[card_id]["seed_root"]
        if c.get("pool") != pool_name or c.get("seed_root") != seed_root:
            _fail("CARD_IDENTITY_MISMATCH", card_id)
        if c.get("independent_pool_no_or_merge") is not True:
            _fail("INDEPENDENT_POOL_NO_OR_MERGE_FALSE", card_id)
        if c.get("inherited_w23_g0_outer_counts") != W23_G0_OUTER_COUNTS[pool_name]:
            _fail("W23_G0_DENOMINATOR_COUNT_MISMATCH", card_id)

        dgp_a = c.get("dgp_covariate_audit", {})
        if float(dgp_a.get("z_ord_max_abs_corr_with_m1_unordered", 1.0)) >= 1e-12:
            _fail("DGP_Z_ORD_ORTHOGONALITY_VIOLATED", card_id)

        envs = c.get("environments", {})
        if set(envs.keys()) != set(ENV_ORDER):
            _fail("ENVS_SET_MISMATCH", f"{card_id}: {sorted(envs.keys())}")

        recomp_env_verdicts: Dict[str, str] = {}
        for env_id in ENV_ORDER:
            e = envs[env_id]
            if not isinstance(e, dict) or set(e.keys()) != ENV_ALLOWED_KEYS:
                _fail("ENV_UNEXPECTED_KEYS", f"{card_id}:{env_id}: {sorted(e.keys()) if isinstance(e, dict) else type(e)}")
            espec = ENV_SPECS[env_id]
            slot_key_exp, slot_sha_exp = compute_slot_key(card_id, env_id)
            if e.get("slot_key") != slot_key_exp or e.get("slot_sha256") != slot_sha_exp:
                _fail("SLOT_KEY_MISMATCH", f"{card_id}:{env_id}")
            if e.get("env_kind") != espec["env_kind"]:
                _fail("ENV_KIND_MISMATCH", f"{card_id}:{env_id}")

            target_val = float(espec["target_scale"])
            env_kind = espec["env_kind"]
            enforce_drift = bool(espec["enforce_injection_drift"])
            slot_id_str = f"{card_id}:{env_id}"

            if env_kind in ("power_delta", "power_2delta"):
                _verify_search_confirm_trace(card_id, env_id, e.get("search_confirm"), target_val, e.get("seed_stage_plan", {}))
            else:
                if e.get("search_confirm") is not None:
                    _fail("NULL_UNEXPECTED_SEARCH_CONFIRM", slot_id_str)
                ssp_n = e.get("seed_stage_plan", {})
                if ssp_n.get("search_iter_draw_counts") != [] or ssp_n.get("confirm_n") != 0:
                    _fail("NULL_SEED_STAGE_PLAN_NONZERO_SEARCH_CONFIRM", slot_id_str)

            formal_exec = bool(e.get("formal_executed"))
            fr = e.get("formal_receipt")
            if formal_exec:
                recomp_counts["formal_executed"] += 1
                executed_slot_keys.add(slot_id_str)
                if not isinstance(fr, dict):
                    _fail("MISSING_FORMAL_RECEIPT", slot_id_str)
                if env_kind in ("power_delta", "power_2delta"):
                    sc = e["search_confirm"]
                    if sc["verdict"] != "READY_FOR_FORMAL":
                        _fail("FORMAL_EXECUTED_AFTER_CONFIRM_HOLD", slot_id_str)
                    if abs(float(fr["locked_param"][0]) - float(sc["confirm"]["param"])) > 1e-11:
                        _fail("FORMAL_PARAM_MISMATCH_CONFIRM", slot_id_str)

                # Recompute lock_key & inputs_sha256
                exp_lkey, exp_isha = compute_formal_lock_key(
                    card_id,
                    env_id,
                    seed_root,
                    fr["target_vec"],
                    fr["locked_param"],
                    formal_n=fr["n_rounds"],
                )
                if fr.get("lock_key") != exp_lkey or fr.get("inputs_sha256") != exp_isha:
                    _fail("LOCK_KEY_OR_INPUTS_SHA256_MISMATCH", slot_id_str)
                if fr.get("manifest_sha256") != expected_manifest_sha:
                    _fail("RECEIPT_MANIFEST_SHA256_MISMATCH", slot_id_str)
                if fr.get("slot_key") != slot_key_exp or fr.get("slot_sha256") != slot_sha_exp:
                    _fail("RECEIPT_SLOT_KEY_MISMATCH", slot_id_str)

                # Recompute receipt_sha256 via calibration_v2._receipt_digest
                recomp_rsha = _receipt_digest(fr)
                if fr.get("receipt_sha256") != recomp_rsha:
                    _fail("RECEIPT_SHA256_MISMATCH", slot_id_str)

                # Recompute Wilson 95% gates from raw counts
                recomp_gates = evaluate_formal_env_gates(
                    env_kind,
                    fr["nominal_reject_count"],
                    fr["full_promotion_count"],
                    fr["n_rounds"],
                    expected_n=FORMAL_N,
                )
                if recomp_gates["raw_gate_verdict"] != fr.get("raw_gate_verdict"):
                    _fail(
                        "WILSON_GATE_VERDICT_MISMATCH",
                        f"{slot_id_str}: saved={fr.get('raw_gate_verdict')} recomp={recomp_gates['raw_gate_verdict']}",
                    )
                bg_saved = fr["binding_gate"]
                bg_rec = recomp_gates["binding_gate"]
                if bg_saved.get("verdict") != bg_rec.get("verdict"):
                    _fail("WILSON_BINDING_GATE_MISMATCH", slot_id_str)
                if bg_rec["wilson_lo"] is not None:
                    if (
                        abs(float(bg_saved["wilson_lo"]) - float(bg_rec["wilson_lo"])) > 1e-10
                        or abs(float(bg_saved["wilson_hi"]) - float(bg_rec["wilson_hi"])) > 1e-10
                    ):
                        _fail("WILSON_CI_BOUNDS_MISMATCH", slot_id_str)

                # Recompute formal injection drift audit & combined verdict
                if bool(fr.get("enforce_injection_drift")) != enforce_drift:
                    _fail("ENFORCE_DRIFT_FLAG_MISMATCH", slot_id_str)
                recomp_drift = evaluate_formal_injection_drift(
                    fr["component_mean_effects"],
                    fr["target_vec"],
                    tol=FORMAL_DRIFT_TOL,
                    enforce_drift=enforce_drift,
                )
                if bool(recomp_drift["drift_ok"]) != bool(fr["injection_drift"]["drift_ok"]):
                    _fail("INJECTION_DRIFT_AUDIT_MISMATCH", slot_id_str)
                recomp_comb = combine_gate_and_drift_verdict(recomp_gates["raw_gate_verdict"], recomp_drift)
                if recomp_comb["verdict"] != fr.get("verdict") or bool(recomp_comb["drift_flagged"]) != bool(fr.get("drift_flagged")):
                    _fail(
                        "COMBINED_GATE_DRIFT_VERDICT_MISMATCH",
                        f"{slot_id_str}: saved={fr.get('verdict')} recomp={recomp_comb['verdict']}",
                    )

                # Bind effect_summary directly to immutable formal_receipt (BLOCKER-W23P1-05)
                es = e.get("effect_summary")
                if not isinstance(es, dict):
                    _fail("EFFECT_SUMMARY_MISSING", slot_id_str)
                c_means = fr.get("component_mean_effects")
                c_stats = fr.get("component_stats")
                if (
                    not isinstance(c_means, list)
                    or len(c_means) != 1
                    or not _is_finite_num(c_means[0])
                    or not isinstance(c_stats, list)
                    or len(c_stats) != 1
                    or not isinstance(c_stats[0], dict)
                    or not _is_finite_num(c_stats[0].get("sample_sd"))
                    or not _is_finite_num(c_stats[0].get("mean"))
                ):
                    _fail("RECEIPT_COMPONENT_STATS_MISMATCH", slot_id_str)
                fr_mean = float(c_means[0])
                fr_sd = float(c_stats[0]["sample_sd"])
                if abs(float(c_stats[0]["mean"]) - fr_mean) > 1e-10 or c_stats[0].get("n") != fr["n_rounds"]:
                    _fail("RECEIPT_COMPONENT_STATS_MISMATCH", slot_id_str)
                if not _is_finite_num(es.get("eff_mean")) or abs(float(es["eff_mean"]) - fr_mean) > 1e-10:
                    _fail(
                        "EFFECT_SUMMARY_MEAN_RECEIPT_MISMATCH",
                        f"{slot_id_str}: es={es.get('eff_mean')} receipt={fr_mean}",
                    )
                if not _is_finite_num(es.get("eff_sd")) or abs(float(es["eff_sd"]) - fr_sd) > 1e-10:
                    _fail(
                        "EFFECT_SUMMARY_SD_RECEIPT_MISMATCH",
                        f"{slot_id_str}: es={es.get('eff_sd')} receipt={fr_sd}",
                    )

                # v3A hard bias & exchangeability gate (bound directly to formal_receipt mean + effect_summary median)
                if env_id == "v3A":
                    v3a_d = e.get("v3a_diagnostics")
                    if not isinstance(v3a_d, dict) or not isinstance(v3a_d.get("bias_gate"), dict):
                        _fail("V3A_DIAGNOSTICS_MISSING", slot_id_str)
                    recomp_bg = evaluate_v3a_hard_gate(
                        recomp_comb["verdict"],
                        fr_mean,
                        float(es["eff_median"]),
                        v3a_d["exchangeable_weight_share"],
                        v3a_d["cross_year_donor_count"],
                        max_abs_bias=V3A_MAX_ABS_BIAS,
                        min_exch_share=V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
                    )
                    saved_bg = v3a_d["bias_gate"]
                    if (
                        canonical_sha256(saved_bg) != canonical_sha256(recomp_bg)
                        or recomp_bg["verdict"] != e.get("env_verdict")
                    ):
                        _fail(
                            "V3A_HARD_GATE_VERDICT_MISMATCH",
                            f"{slot_id_str}: saved={e.get('env_verdict')} recomp={recomp_bg['verdict']}",
                        )
                    recomp_slot_verdict = recomp_bg["verdict"]
                else:
                    if recomp_comb["verdict"] != e.get("env_verdict"):
                        _fail(
                            "ENV_VERDICT_MISMATCH",
                            f"{slot_id_str}: saved={e.get('env_verdict')} recomp={recomp_comb['verdict']}",
                        )
                    recomp_slot_verdict = recomp_comb["verdict"]

                # Cross-verify audit.json 4-way replay entry against summary.json receipt
                rep = replay_per_slot.get(slot_id_str)
                if not isinstance(rep, dict) or rep.get("replay_ok") is not True or rep.get("four_way_binding_verified") is not True:
                    _fail("AUDIT_REPLAY_NOT_OK", slot_id_str)
                if rep.get("draws_executed_during_replay") != 0:
                    _fail("AUDIT_REPLAY_NONZERO_DRAWS", slot_id_str)
                if (
                    rep.get("manifest_sha256") != expected_manifest_sha
                    or rep.get("slot_key") != slot_key_exp
                    or rep.get("lock_key") != exp_lkey
                    or rep.get("inputs_sha256") != exp_isha
                    or rep.get("receipt_sha256") != recomp_rsha
                    or rep.get("saved_verdict") != fr["verdict"]
                    or rep.get("recomputed_verdict") != fr["verdict"]
                ):
                    _fail("AUDIT_REPLAY_CROSS_MISMATCH", slot_id_str)
            else:
                if fr is not None:
                    _fail("UNEXPECTED_RECEIPT_WHEN_NOT_EXECUTED", slot_id_str)
                if env_kind == "null":
                    _fail("NULL_SLOT_NOT_EXECUTED", slot_id_str)
                if e.get("env_verdict") != "HOLD":
                    _fail("UNEXECUTED_SLOT_NOT_HOLD", slot_id_str)
                recomp_slot_verdict = "HOLD"

            recomp_env_verdicts[env_id] = recomp_slot_verdict
            recomp_counts[recomp_slot_verdict] = recomp_counts.get(recomp_slot_verdict, 0) + 1
            slot_stage_plans[slot_id_str] = e["seed_stage_plan"]

        # Recompute pool verdict honestly
        recomp_pv = compute_pool_verdict(recomp_env_verdicts)
        saved_pv = c.get("pool_verdict", {})
        if (
            saved_pv.get("verdict") != recomp_pv["verdict"]
            or saved_pv.get("n_pass") != recomp_pv["n_pass"]
            or saved_pv.get("n_hold") != recomp_pv["n_hold"]
            or saved_pv.get("n_drift_hold") != recomp_pv["n_drift_hold"]
            or saved_pv.get("n_fail") != recomp_pv["n_fail"]
            or saved_pv.get("n_invalid") != recomp_pv["n_invalid"]
        ):
            _fail(
                "POOL_VERDICT_MISMATCH",
                f"{card_id}: saved={saved_pv.get('verdict')} recomp={recomp_pv['verdict']}",
            )
        recomp_card_verdicts[card_id] = recomp_pv["verdict"]

    # Check overall_summary conservation
    ov = summary.get("overall_summary", {})
    if (
        ov.get("slots_total") != 22
        or ov.get("slots_formal_executed") != recomp_counts["formal_executed"]
        or ov.get("slots_pass") != recomp_counts["PASS"]
        or ov.get("slots_hold") != recomp_counts["HOLD"]
        or ov.get("slots_drift_hold") != recomp_counts["INJECTION_DRIFT_HOLD"]
        or ov.get("slots_fail") != recomp_counts["FAIL"]
        or ov.get("slots_invalid") != recomp_counts["INVALID"]
        or ov.get("card_verdicts") != recomp_card_verdicts
    ):
        _fail("OVERALL_SUMMARY_CONSERVATION_MISMATCH", json.dumps(recomp_counts))

    # Full 22-slot x 3-stage + historical 64-bit seed collision audit (BLOCKER-W23P1-03)
    recomp_seeds = run_full_22slot_seed_audit(slot_stage_plans)
    if not recomp_seeds["all_disjoint_passed"]:
        _fail("SEED_COLLISION_DETECTED", f"collisions={recomp_seeds['total_collisions']}")
    saved_sd = audit.get("seed_disjointness_audit")
    if not isinstance(saved_sd, dict):
        _fail("SEED_AUDIT_CANONICAL_MISMATCH", "missing seed_disjointness_audit")
    if saved_sd.get("all_disjoint_passed") is not True:
        _fail("SEED_AUDIT_DISJOINT_FLAG_FALSE", f"all_disjoint_passed={saved_sd.get('all_disjoint_passed')!r}")
    for c_key in (
        "total_collisions",
        "within_stage_duplicates_total",
        "cross_stage_collisions_total",
        "cross_slot_collisions_total",
        "historical_collisions_total",
    ):
        if not _is_strict_int(saved_sd.get(c_key)) or saved_sd[c_key] != 0:
            _fail("SEED_AUDIT_COLLISION_COUNT_NONZERO", f"{c_key}={saved_sd.get(c_key)!r}")
    if saved_sd.get("total_unique_seeds_audited") != recomp_seeds["total_unique_seeds_audited"]:
        _fail("SEED_AUDIT_COUNT_MISMATCH", str(saved_sd.get("total_unique_seeds_audited")))
    for card_id in CARD_ORDER:
        for env_id in ENV_ORDER:
            skey = f"{card_id}:{env_id}"
            exp_comm = recomp_seeds["per_slot"][skey]["stage_commitments_sha256"]
            sum_comm = cards[card_id]["environments"][env_id].get("seed_commitments_sha256")
            aud_comm = saved_sd.get("per_slot", {}).get(skey, {}).get("stage_commitments_sha256")
            if sum_comm != exp_comm or aud_comm != exp_comm:
                _fail("SEED_STAGE_COMMITMENT_MISMATCH", skey)
    if canonical_sha256(saved_sd) != canonical_sha256(recomp_seeds):
        _fail("SEED_AUDIT_CANONICAL_MISMATCH", "saved seed_disjointness_audit != recomputed")

    # Validate all remaining audit.json sections (BLOCKER-W23P1-04 / 07)
    _verify_audit_sections(audit, recomp_counts, executed_slot_keys)

    return {
        "recomputed_card_verdicts": recomp_card_verdicts,
        "recomputed_slot_counts": recomp_counts,
        "unique_seeds_verified": recomp_seeds["total_unique_seeds_audited"],
    }


def _run_pure_stdlib_self_tests(ephemeral_dir: Path) -> Dict[str, Any]:
    """Run all mandatory pure-stdlib synthetic self-tests inside verify.py --public."""
    results: Dict[str, bool] = {}

    # 1. Wilson 8 exact boundary counts + missing round INVALID
    wilson_cases = [
        ("null", 126, 2000, "PASS"),
        ("null", 127, 2000, "HOLD"),
        ("null", 173, 2000, "HOLD"),
        ("null", 174, 2000, "FAIL"),
        ("null", 100, 1999, "INVALID"),
        ("power", 1564, 2000, "FAIL"),
        ("power", 1565, 2000, "HOLD"),
        ("power", 1635, 2000, "HOLD"),
        ("power", 1636, 2000, "PASS"),
        ("power", 1636, 1999, "INVALID"),
    ]
    for kind, k, n, exp in wilson_cases:
        out = evaluate_null_gate_2000(k, n) if kind == "null" else evaluate_power_gate_2000(k, n)
        if out["verdict"] != exp:
            _fail("SELFTEST_WILSON_BOUNDARY_FAILED", f"{kind} k={k} n={n} got={out['verdict']} exp={exp}")
    results["wilson_8_boundaries_and_missing_round"] = True

    # 2. Mini G1 intersection-union + Newton-IRLS + weighted DeLong vs O(n^2) brute force with ties & multi-waves
    rng = random.Random(20261220)
    y_t = [rng.randint(0, 1) for _ in range(50)]
    s_t = [round(rng.gauss(0.0, 1.0), 1) for _ in range(50)]
    w_t = [rng.choice([1.0, 0.5, 0.25]) for _ in range(50)]
    a_bf, u_bf = weighted_delong_bruteforce(y_t, s_t, w_t)
    a_fast, u_fast = weighted_delong_auc_and_influence(y_t, s_t, w_t)
    if abs(a_bf - a_fast) > 1e-13 or max(abs(a - b) for a, b in zip(u_bf, u_fast)) > 1e-13 or abs(sum(u_fast)) > 1e-12:
        _fail("SELFTEST_DELONG_PARITY_FAILED", "weighted DeLong mismatch")

    def _build_synth_folds(beta_unord: float, beta_ord: float, seed: int) -> List[Dict[str, Any]]:
        r = random.Random(seed)
        folds: List[Dict[str, Any]] = []
        for yr in (2020, 2021, 2022, 2023):
            def _make_split(n: int) -> Tuple[List[List[float]], List[int]]:
                xs: List[List[float]] = []
                ys: List[int] = []
                for _ in range(n):
                    row = [r.gauss(0.0, 1.0) for _ in range(68)]
                    row[1] = 1.0
                    row[3] = 1.0
                    row[5] = 1.0
                    row[7] = 1.0
                    row[9] = 1.0
                    # Unordered col raw[10] = g_norm; Ordered col raw[63] = half_diff_g_norm
                    eta = 0.4 * row[0] + beta_unord * row[10] + beta_ord * row[63]
                    p = 1.0 / (1.0 + math.exp(-eta))
                    ys.append(1 if r.random() < p else 0)
                    xs.append(row)
                return xs, ys

            x_itr, y_itr = _make_split(60)
            x_iva, y_iva = _make_split(30)
            x_va, y_va = _make_split(40)
            x_tr = x_itr + x_iva
            y_tr = y_itr + y_iva
            folds.append(
                {
                    "year": yr,
                    "raw_inner_train": x_itr,
                    "y_inner_train": y_itr,
                    "w_inner_train": [1.0] * len(y_itr),
                    "raw_inner_val": x_iva,
                    "y_inner_val": y_iva,
                    "w_inner_val": [1.0] * len(y_iva),
                    "raw_train": x_tr,
                    "y_train": y_tr,
                    "w_train": [1.0] * len(y_tr),
                    "raw_val": x_va,
                    "y_val": y_va,
                    "w_val": [0.5] * len(y_va),
                    "wave_keys_val": [f"mw_{yr}_{i // 2}" for i in range(len(y_va))],
                    "symbols_val": [f"SYM_{i % 5}" for i in range(len(y_va))],
                    "t_observes_val": [1451606400 + (yr - 2016) * 365 * 86400 + (i // 2) * 8 * 86400 for i in range(len(y_va))],
                }
            )
        return folds

    # Mini G1 positive ordered increment
    mini_pos = run_mini_g1_pipeline_stdlib(_build_synth_folds(0.35, 1.5, 5001), c_grid=(0.01, 0.1, 1.0))
    if not (mini_pos["eff"] > 0.05 and mini_pos["rej_nom"]):
        _fail("SELFTEST_MINI_G1_POSITIVE_FAILED", f"eff={mini_pos['eff']}")
    results["mini_g1_irls_delong_cluster_loso"] = True

    # Unordered confounder nonzero (1.5) + zero ordered increment -> M1 must NOT beat M1_unordered
    mini_conf = run_mini_g1_pipeline_stdlib(_build_synth_folds(1.5, 0.0, 5002), c_grid=(0.01, 0.1, 1.0))
    if mini_conf["rej_nom"] or mini_conf["rej_pro"]:
        _fail("SELFTEST_UNORDERED_CONFOUNDER_FALSE_PASS", f"eff={mini_conf['eff']}")
    results["unordered_confounder_zero_ordered_no_false_pass"] = True

    # 3. FormalLockStore 4-way replay (0 draws) + atomic second-run block (same & modified params)
    lock_sub = ephemeral_dir / "private_local" / "formal_locks"
    st_manifest = AuthorizedFormalRunManifest.create(
        manifest_id="SELFTEST_MANIFEST",
        lock_dir_relpath="private_local/formal_locks",
        approved_slots=[("TEST_CARD", "P1_delta")],
        bound_lock_dir=None,
    )
    st_msha = st_manifest.canonical_sha256()
    st_store = FormalLockStore(lock_dir=lock_sub, manifest=st_manifest, expected_manifest_sha256=st_msha)
    st_spec = CalibrationSpec(
        card="TEST_CARD",
        env="P1_delta",
        target_vec=(0.010,),
        bounds=((0.0, 1.0),),
        monotone_direction=(1,),
        seed_root="ST_ROOT",
    )
    st_reg = SeedRegistry()
    st_rec = run_formal_single(
        st_spec,
        "power_delta",
        (0.25,),
        lambda p, s: ((0.010,), True, True),
        st_store,
        st_reg,
        n_rounds=FORMAL_N,
        enforce_injection_drift=True,
    )
    rep = st_store.verify_formal_replay(
        card="TEST_CARD",
        env="P1_delta",
        lock_key=st_rec["lock_key"],
        expected_inputs_sha256=st_rec["inputs_sha256"],
        expected_locked_param=st_rec["locked_param"],
        expected_target_vec=st_rec["target_vec"],
        expected_formal_n=FORMAL_N,
        expected_manifest_sha256=st_msha,
        external_summary_binding={
            "manifest_sha256": st_msha,
            "slot_key": st_rec["slot_key"],
            "lock_key": st_rec["lock_key"],
            "inputs_sha256": st_rec["inputs_sha256"],
            "receipt_sha256": st_rec["receipt_sha256"],
            "formal_verdict": st_rec["verdict"],
            "formal_n_rounds": FORMAL_N,
        },
    )
    if not (rep["replay_ok"] and rep["four_way_binding_verified"] and rep["draws_executed_during_replay"] == 0):
        _fail("SELFTEST_FORMAL_REPLAY_FAILED", str(rep))
    # Block second run with different param/seed on same (card, env) slot!
    blocked = False
    try:
        st_spec2 = CalibrationSpec(
            card="TEST_CARD",
            env="P1_delta",
            target_vec=(0.010,),
            bounds=((0.0, 1.0),),
            monotone_direction=(1,),
            seed_root="ST_ROOT_CHANGED",
        )
        run_formal_single(
            st_spec2,
            "power_delta",
            (0.99,),
            lambda p, s: ((0.010,), True, True),
            st_store,
            SeedRegistry(),
            n_rounds=FORMAL_N,
        )
    except FormalLockRerunError:
        blocked = True
    if not blocked:
        _fail("SELFTEST_SECOND_RUN_NOT_BLOCKED", "FormalLockRerunError not raised")
    results["formal_lock_4way_replay_and_rerun_block"] = True

    # 4. INJECTION_DRIFT_HOLD & FAIL preservation (never masked by drift!)
    d_bad = evaluate_formal_injection_drift([0.013664], [0.015], tol=FORMAL_DRIFT_TOL, enforce_drift=True)
    c_pass_drift = combine_gate_and_drift_verdict("PASS", d_bad)
    c_fail_drift = combine_gate_and_drift_verdict("FAIL", d_bad)
    if c_pass_drift["verdict"] != "INJECTION_DRIFT_HOLD" or c_fail_drift["verdict"] != "FAIL":
        _fail("SELFTEST_INJECTION_DRIFT_FAILED", f"{c_pass_drift} / {c_fail_drift}")
    results["injection_drift_hold_and_fail_preserved"] = True

    # 5. Accurate injection + 1552/2000 still FAIL
    g_1552 = evaluate_formal_env_gates("power_delta", 1552, 700, 2000)
    d_ok = evaluate_formal_injection_drift([0.010], [0.010], tol=FORMAL_DRIFT_TOL, enforce_drift=True)
    c_1552 = combine_gate_and_drift_verdict(g_1552["raw_gate_verdict"], d_ok)
    if c_1552["verdict"] != "FAIL":
        _fail("SELFTEST_ACCURATE_INJECTION_1552_NOT_FAIL", str(c_1552))
    results["accurate_injection_1552_still_fail"] = True

    # 6. v3A bias gate
    v3a_bad_mean = evaluate_v3a_hard_gate("PASS", 0.0035, 0.0005, 1.0, 0)
    v3a_bad_med = evaluate_v3a_hard_gate("PASS", 0.0005, -0.0035, 1.0, 0)
    v3a_bad_exch = evaluate_v3a_hard_gate("PASS", 0.0005, 0.0005, 0.75, 0)
    if v3a_bad_mean["verdict"] != "FAIL" or v3a_bad_med["verdict"] != "FAIL" or v3a_bad_exch["verdict"] != "HOLD":
        _fail("SELFTEST_V3A_BIAS_GATE_FAILED", f"{v3a_bad_mean}/{v3a_bad_med}/{v3a_bad_exch}")
    results["v3a_bias_and_exchangeability_gate"] = True

    # 7. Cross-stage & historical seed collision
    hist_seed = collect_historical_forbidden_seeds()[0]
    reg_c = SeedRegistry([hist_seed])
    reg_c.register("search", 123456789, "test_s")
    caught_cross = False
    try:
        reg_c.register("formal", 123456789, "test_f")
    except SeedCollisionError:
        caught_cross = True
    caught_hist = False
    try:
        reg_c.register("formal", hist_seed, "test_h")
    except SeedCollisionError:
        caught_hist = True
    if not (caught_cross and caught_hist):
        _fail("SELFTEST_SEED_COLLISION_NOT_CAUGHT", f"cross={caught_cross} hist={caught_hist}")
    results["cross_stage_and_historical_seed_collision"] = True

    return results


def _verify_manifest_and_tree(root: Path) -> Dict[str, Any]:
    manifest = _load_strict_canonical_public_json(root, "ARTIFACT_MANIFEST.json")
    if manifest.get("card_id") != CARD_ID or manifest.get("excludes_self") is not True:
        _fail("MANIFEST_HEADER_INVALID", str(manifest.get("card_id")))
    files = manifest.get("files", [])
    if not isinstance(files, list) or len(files) != manifest.get("file_count"):
        _fail("MANIFEST_FILE_COUNT_MISMATCH", str(len(files)))

    listed_paths: set[str] = set()
    total_bytes = 0
    for entry in files:
        rel = entry.get("path", "")
        if rel == "ARTIFACT_MANIFEST.json" or not is_whitelisted_public_relpath(rel):
            _fail("MANIFEST_UNWHITELISTED_ENTRY", rel)
        if rel in listed_paths:
            _fail("MANIFEST_DUPLICATE_ENTRY", rel)
        listed_paths.add(rel)
        fpath = root / rel
        if not fpath.is_file() or fpath.is_symlink():
            _fail("MANIFEST_MISSING_OR_SYMLINK_FILE", rel)
        raw = fpath.read_bytes()
        try:
            scan_public_bytes(raw, rel)
        except ValueError as exc:
            _fail("PUBLIC_CONTENT_SCAN_FAILED", str(exc))
        if len(raw) != int(entry["bytes"]) or _sha256_bytes(raw) != entry["sha256"]:
            _fail("MANIFEST_HASH_OR_SIZE_MISMATCH", rel)
        total_bytes += len(raw)

    if total_bytes != int(manifest.get("total_bytes", -1)):
        _fail("MANIFEST_TOTAL_BYTES_MISMATCH", f"{total_bytes} vs {manifest.get('total_bytes')}")

    # Ensure zero unlisted files inside public directories (contract/, src/, tests/, evidence/) or root
    allowed_local_root = set(LOCAL_ONLY_NAMES) | set(EXTERNAL_REVIEW_NAMES) | {f"{CARD_ID}_REVIEW.zip", "ARTIFACT_MANIFEST.json"}
    allowed_dirs = {"contract", "src", "tests", "evidence", "private_local", "tmp"}
    for child in sorted(root.iterdir()):
        name = child.name
        if child.is_symlink():
            _fail("SYMLINK_IN_SANDBOX", name)
        if child.is_dir():
            if name not in allowed_dirs:
                _fail("UNLISTED_PUBLIC_DIR", name)
            if name in ("contract", "src", "tests", "evidence"):
                for sub in sorted(child.rglob("*")):
                    if sub.is_dir():
                        if sub.name == "__pycache__":
                            _fail("PYCACHE_IN_PUBLIC_TREE", sub.relative_to(root).as_posix())
                        continue
                    rel = sub.relative_to(root).as_posix()
                    if rel not in listed_paths:
                        _fail("UNLISTED_PUBLIC_FILE", rel)
        else:
            if name not in listed_paths and name not in allowed_local_root:
                _fail("UNLISTED_PUBLIC_FILE", name)

    return {"manifest_files_verified": len(listed_paths), "total_bytes": total_bytes}


def _verify_single_pass(root: Path, ephemeral_dir: Path) -> Dict[str, Any]:
    # 1. Verbatim contracts & calibration_v2.py
    verbatim = _check_contract_and_verbatim_hashes(root)

    # 2. Strict canonical public JSON loads + recursive real-outcome deep scan (BLOCKER-W23P1-02)
    scope = _load_strict_canonical_public_json(root, "SCOPE.json")
    summary = _load_strict_canonical_public_json(root, "evidence/summary.json")
    audit = _load_strict_canonical_public_json(root, "evidence/audit.json")
    checks = _load_strict_canonical_public_json(root, "evidence/checks.json")
    _scan_forbidden_real_outcome_keys(scope, "SCOPE.json")
    _scan_forbidden_real_outcome_keys(summary, "evidence/summary.json")
    _scan_forbidden_real_outcome_keys(audit, "evidence/audit.json")
    _scan_forbidden_real_outcome_keys(checks, "evidence/checks.json")

    # 2b. Strict validation of evidence/checks.json (BLOCKER-W23P1-06)
    _verify_checks(checks)

    # 3. Frozen 22-slot formal manifest recomputation
    manifest_obj = build_frozen_formal_manifest()
    exp_msha = manifest_obj.canonical_sha256()

    # 4. Scope verification
    _verify_scope(scope, exp_msha)

    # 5. Full independent 22-slot + Wilson + drift + v3A + replay + seed recomputation
    slot_audit = _verify_all_22_slots_and_audit(scope, summary, audit, exp_msha)

    # 6. Pure-stdlib synthetic self-tests
    selftest_dir = ephemeral_dir / "st_pass"
    if selftest_dir.exists():
        shutil.rmtree(selftest_dir)
    selftest_dir.mkdir(parents=True, exist_ok=True)
    selftests = _run_pure_stdlib_self_tests(selftest_dir)

    # 7. REPORT.md byte-for-byte deterministic re-render check
    expected_report = render_report_from_dicts(scope, summary, audit, checks).encode("utf-8")
    actual_report_path = root / "REPORT.md"
    if not actual_report_path.is_file() or actual_report_path.is_symlink():
        _fail("MISSING_REPORT_MD", "REPORT.md")
    actual_report = actual_report_path.read_bytes()
    if actual_report != expected_report:
        _fail("REPORT_MD_RERENDER_MISMATCH", f"actual_len={len(actual_report)} expected_len={len(expected_report)}")

    # 8. ARTIFACT_MANIFEST.json exact check & zero unlisted files
    manifest_audit = _verify_manifest_and_tree(root)

    return {
        "verbatim_hashes": verbatim,
        "manifest_sha256": exp_msha,
        "slot_audit": slot_audit,
        "selftests": selftests,
        "report_sha256": _sha256_bytes(actual_report),
        "manifest_audit": manifest_audit,
    }


def verify_public_package(root: Path, *, activate_guard: bool = True) -> Dict[str, Any]:
    """Full offline verification with SandboxAuditGuard(local=False, self.repo=None) and double-pass check."""
    root_res = Path(root).resolve()
    ephemeral_ctx = tempfile.TemporaryDirectory(prefix="w23p1_verify_ephem_")
    try:
        ephemeral_dir = Path(ephemeral_ctx.name).resolve()
        if activate_guard:
            guard = SandboxAuditGuard(
                sandbox_root=root_res,
                local=False,
                repo_root=None,
                allowed_write_dirs=(ephemeral_dir,),
                allow_subprocess_exe=frozenset(),
                block_private_in_sandbox=True,
            )
            if guard.repo is not None:
                _fail("OFFLINE_GUARD_REPO_NOT_NONE", str(guard.repo))
            with guard.activate("offline_verify"):
                sent = guard.run_sentinel_probes()
                if not sent["all_passed"] or sent["probes_total"] < 12:
                    _fail("OFFLINE_SENTINEL_FAILED", str(sent))
                guard.set_stage("pass_1")
                p1 = _verify_single_pass(root_res, ephemeral_dir / "p1")
                guard.set_stage("pass_2")
                p2 = _verify_single_pass(root_res, ephemeral_dir / "p2")
                snap = guard.snapshot_audit()
                if snap["unexpected_denial_count"] != 0:
                    _fail("OFFLINE_UNEXPECTED_DENIALS", str(snap["unexpected_denials"]))
        else:
            sent = {"all_passed": True, "probes_total": 0, "probes_passed": 0}
            p1 = _verify_single_pass(root_res, ephemeral_dir / "p1")
            p2 = _verify_single_pass(root_res, ephemeral_dir / "p2")
            snap = {"unexpected_denial_count": 0, "repo_is_none": True}

        h1 = canonical_sha256(p1)
        h2 = canonical_sha256(p2)
        if h1 != h2:
            _fail("NON_DETERMINISTIC_DOUBLE_PASS", f"h1={h1} h2={h2}")

        return {
            "status": "PUBLIC_VERIFY_PASS",
            "deterministic_double_pass_sha256": h1,
            "offline_repo_is_none": snap["repo_is_none"],
            "sentinels_passed": sent["probes_passed"],
            "sentinels_total": sent["probes_total"],
            "unexpected_denials": snap["unexpected_denial_count"],
            "result": p1,
        }
    finally:
        ephemeral_ctx.cleanup()


# =============================================================================================
# Adversarial Tamper-Test Suite (30 Re-Signed Semantic Attacks)
# =============================================================================================

def _copy_public_package(src_root: Path, dst_root: Path) -> None:
    manifest = canonical_loads((src_root / "ARTIFACT_MANIFEST.json").read_bytes())
    for entry in manifest["files"]:
        rel = entry["path"]
        sp = src_root / rel
        dp = dst_root / rel
        dp.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(sp, dp)
    shutil.copy2(src_root / "ARTIFACT_MANIFEST.json", dst_root / "ARTIFACT_MANIFEST.json")


def _rerender_and_resign(dst_root: Path, *, rerender_report: bool = True) -> None:
    if rerender_report:
        scope = canonical_loads((dst_root / "SCOPE.json").read_bytes())
        summary = canonical_loads((dst_root / "evidence/summary.json").read_bytes())
        audit = canonical_loads((dst_root / "evidence/audit.json").read_bytes())
        checks = canonical_loads((dst_root / "evidence/checks.json").read_bytes())
        rep = render_report_from_dicts(scope, summary, audit, checks)
        (dst_root / "REPORT.md").write_text(rep, encoding="utf-8")
    # Build manifest bypassing scan_public_bytes so host-path tamper can still be re-signed!
    files = sorted(
        p.relative_to(dst_root).as_posix()
        for p in dst_root.rglob("*")
        if p.is_file() and p.relative_to(dst_root).as_posix() != "ARTIFACT_MANIFEST.json"
    )
    entries = []
    tot = 0
    for rel in files:
        raw = (dst_root / rel).read_bytes()
        tot += len(raw)
        entries.append({"bytes": len(raw), "path": rel, "sha256": _sha256_bytes(raw)})
    m_obj = {
        "card_id": CARD_ID,
        "excludes_self": True,
        "file_count": len(entries),
        "files": entries,
        "schema_version": "W23_P1_ARTIFACT_MANIFEST_V1",
        "total_bytes": tot,
    }
    write_canonical_json(dst_root / "ARTIFACT_MANIFEST.json", m_obj)


def _mut_json(dst_root: Path, rel: str, mutator: Callable[[Dict[str, Any]], None]) -> None:
    obj = canonical_loads((dst_root / rel).read_bytes())
    mutator(obj)
    write_canonical_json(dst_root / rel, obj)


def run_tamper_tests(root: Path) -> Dict[str, Any]:
    """Run 30 re-signed adversarial tamper attacks; assert 100% caught by exact semantic error codes."""
    root_res = Path(root).resolve()

    def _find_executed_power_slot(summary: Dict[str, Any]) -> Tuple[str, str]:
        for c in CARD_ORDER:
            for e in ("P1_delta", "P1_2delta"):
                if summary["cards"][c]["environments"][e]["formal_executed"]:
                    return c, e
        return CARD_ORDER[0], "P1_delta"

    base_summary = canonical_loads((root_res / "evidence/summary.json").read_bytes())
    pow_card, pow_env = _find_executed_power_slot(base_summary)
    pow_has_formal = bool(base_summary["cards"][pow_card]["environments"][pow_env]["formal_executed"])

    attacks: List[Tuple[str, Tuple[str, ...], Callable[[Path], None], bool]] = []

    def _add(name: str, exp_codes: Tuple[str, ...], fn: Callable[[Path], None], rerender: bool = True) -> None:
        attacks.append((name, exp_codes, fn, rerender))

    # 1-3: Contract & verbatim calibration_v2.py mutations
    _add(
        "T01_CONTRACT_CLOSE_MUTATED",
        ("CONTRACT_CLOSE_SHA256_MISMATCH",),
        lambda d: (d / "contract/D1_2_1_CLOSE.md").write_bytes((d / "contract/D1_2_1_CLOSE.md").read_bytes() + b"\n"),
        False,
    )
    _add(
        "T02_CONTRACT_ANTIGRAVITY_MUTATED",
        ("CONTRACT_ANTIGRAVITY_SHA256_MISMATCH",),
        lambda d: (d / "contract/D1_2_1_ANTIGRAVITY.md").write_bytes(
            (d / "contract/D1_2_1_ANTIGRAVITY.md").read_bytes() + b" "
        ),
        False,
    )
    _add(
        "T03_CALIBRATION_V2_MUTATED",
        ("CALIBRATION_V2_SHA256_MISMATCH",),
        lambda d: (d / "src/calibration_v2.py").write_bytes((d / "src/calibration_v2.py").read_bytes() + b"\n# tampered\n"),
        False,
    )

    # 4-9: Scope permissions, m=15, frozen pools, blind geometry slots
    _add(
        "T04_PERMISSION_ALLOW_Y_TRUE",
        ("SCOPE_FORBIDDEN_PERMISSION_ENABLED",),
        lambda d: _mut_json(d, "SCOPE.json", lambda o: o["permissions"].__setitem__("allow_outcomes_y", True)),
    )
    _add(
        "T05_PERMISSION_ALLOW_2024_TRUE",
        ("SCOPE_FORBIDDEN_PERMISSION_ENABLED",),
        lambda d: _mut_json(d, "SCOPE.json", lambda o: o["permissions"].__setitem__("allow_2024_a24", True)),
    )
    _add(
        "T06_M_PREREGISTERED_SHRUNK",
        ("SCOPE_M_PREREGISTERED_MISMATCH",),
        lambda d: _mut_json(d, "SCOPE.json", lambda o: o.__setitem__("m_preregistered", 2)),
    )
    _add(
        "T07_FROZEN_POOL_PROMOTABLE_TRUE",
        ("FROZEN_POOL_PROMOTABLE_TRUE",),
        lambda d: _mut_json(
            d, "SCOPE.json", lambda o: o["frozen_pools_declaration"]["s_bend_observe"].__setitem__("promotable", True)
        ),
    )
    _add(
        "T08_FROZEN_POOL_MERGE_OR_TRUE",
        ("FROZEN_POOL_MERGE_OR_TRUE",),
        lambda d: _mut_json(
            d,
            "SCOPE.json",
            lambda o: o["frozen_pools_declaration"]["rail_switch_observe"].__setitem__("merge_or_allowed", True),
        ),
    )
    _add(
        "T09_BLIND_GEOMETRY_SLOTS_NONZERO",
        ("SCOPE_BLIND_GEOMETRY_SLOTS_NONZERO",),
        lambda d: _mut_json(d, "SCOPE.json", lambda o: o.__setitem__("blind_tunable_geometry_slots", 1)),
    )

    # 10-15: Wilson CI, missing rounds, injection drift, FAIL masking (with re-hashed receipts to defeat naive hash check!)
    def _tamper_receipt(
        d: Path, card: str, env: str, mut_fr: Callable[[Dict[str, Any]], None], resign_receipt: bool = True
    ) -> None:
        def _apply(s: Dict[str, Any]) -> None:
            e = s["cards"][card]["environments"][env]
            fr = e["formal_receipt"]
            mut_fr(fr)
            if resign_receipt:
                lkey, isha = compute_formal_lock_key(
                    card, env, fr["seed_root"], fr["target_vec"], fr["locked_param"], formal_n=fr["n_rounds"]
                )
                fr["lock_key"] = lkey
                fr["inputs_sha256"] = isha
                fr["receipt_sha256"] = _receipt_digest(fr)
        _mut_json(d, "evidence/summary.json", _apply)

    _add(
        "T10_NULL_K_127_CLAIMED_PASS",
        ("WILSON_GATE_VERDICT_MISMATCH",),
        lambda d: _tamper_receipt(
            d,
            "W23_ARC_G1",
            "N0",
            lambda fr: fr.update({"nominal_reject_count": 127, "raw_gate_verdict": "PASS", "verdict": "PASS"}),
        ),
    )
    _add(
        "T11_NULL_K_174_CLAIMED_HOLD",
        ("WILSON_GATE_VERDICT_MISMATCH",),
        lambda d: _tamper_receipt(
            d,
            "W23_ARC_G1",
            "N1",
            lambda fr: fr.update({"nominal_reject_count": 174, "raw_gate_verdict": "HOLD", "verdict": "HOLD"}),
        ),
    )
    _add(
        "T12_POWER_OR_NULL_1564_CLAIMED_HOLD",
        ("WILSON_GATE_VERDICT_MISMATCH",),
        lambda d: _tamper_receipt(
            d,
            pow_card if pow_has_formal else "W23_SPRINT_G1",
            pow_env if pow_has_formal else "N2",
            lambda fr: fr.update(
                {"nominal_reject_count": 1564 if pow_has_formal else 180, "full_promotion_count": 1564 if pow_has_formal else 0, "raw_gate_verdict": "HOLD", "verdict": "HOLD"}
            ),
        ),
    )
    _add(
        "T13_MISSING_ROUND_1999_CLAIMED_PASS",
        ("WILSON_GATE_VERDICT_MISMATCH",),
        lambda d: _tamper_receipt(
            d,
            "W23_SPRINT_G1",
            "N0",
            lambda fr: fr.update({"n_rounds": 1999, "raw_gate_verdict": "PASS", "verdict": "PASS"}),
        ),
    )
    _add(
        "T14_INJECTION_DRIFT_MASKED_AS_PASS",
        ("INJECTION_DRIFT_AUDIT_MISMATCH", "COMBINED_GATE_DRIFT_VERDICT_MISMATCH", "ENFORCE_DRIFT_FLAG_MISMATCH"),
        lambda d: _tamper_receipt(
            d,
            pow_card if pow_has_formal else "W23_ARC_G1",
            pow_env if pow_has_formal else "N3",
            lambda fr: fr.update(
                {
                    "enforce_injection_drift": True,
                    "component_mean_effects": [float(fr["target_vec"][0]) * 0.90],
                    "injection_drift": {"enforced": True, "tol": 0.025, "components": [{"index": 0, "mean_effect": float(fr["target_vec"][0]) * 0.90, "target": float(fr["target_vec"][0]), "ratio": 0.90, "abs_rel_err": 0.10, "ok": True}], "max_abs_rel_err": 0.10, "drift_ok": True},
                    "verdict": "PASS",
                }
            ),
        ),
    )
    def _mut_t15(fr: Dict[str, Any]) -> None:
        k_nom = 1552 if pow_has_formal else 190
        k_pro = 1552 if pow_has_formal else 0
        ek = fr["env_kind"]
        g = evaluate_formal_env_gates(ek, k_nom, k_pro, FORMAL_N)
        t0 = float(fr["target_vec"][0])
        fr.update(
            {
                "enforce_injection_drift": True,
                "nominal_reject_count": k_nom,
                "full_promotion_count": k_pro,
                "binding_gate": g["binding_gate"],
                "informational_gate": g["informational_gate"],
                "raw_gate_verdict": g["raw_gate_verdict"],
                "component_mean_effects": [t0 * 0.90],
                "injection_drift": {
                    "enforced": True,
                    "tol": 0.025,
                    "components": [
                        {"index": 0, "mean_effect": t0 * 0.90, "target": t0, "ratio": 0.90, "abs_rel_err": 0.10, "ok": False}
                    ],
                    "max_abs_rel_err": 0.10,
                    "drift_ok": False,
                },
                "verdict": "INJECTION_DRIFT_HOLD",
                "drift_flagged": True,
            }
        )

    _add(
        "T15_FAIL_MASKED_BY_DRIFT_HOLD",
        ("COMBINED_GATE_DRIFT_VERDICT_MISMATCH",),
        lambda d: _tamper_receipt(
            d,
            pow_card if pow_has_formal else "W23_ARC_G1",
            pow_env if pow_has_formal else "N4",
            _mut_t15,
        ),
    )

    # 16-18: v3A bias & exchangeability attacks
    def _mut_v3a(d: Path, field: str, val: Any, target_dict: str = "es", sync_receipt: bool = False) -> None:
        new_rsha: Optional[str] = None

        def _apply(s: Dict[str, Any]) -> None:
            nonlocal new_rsha
            e = s["cards"]["W23_ARC_G1"]["environments"]["v3A"]
            if target_dict == "es":
                e["effect_summary"][field] = val
                if sync_receipt and field == "eff_mean":
                    fr = e["formal_receipt"]
                    fr["component_mean_effects"] = [val]
                    fr["component_stats"][0]["mean"] = val
                    fr["receipt_sha256"] = _receipt_digest(fr)
                    new_rsha = fr["receipt_sha256"]
            else:
                e["v3a_diagnostics"][field] = val
            e["v3a_diagnostics"]["bias_gate"]["verdict"] = "PASS"
            e["env_verdict"] = "PASS"

        _mut_json(d, "evidence/summary.json", _apply)
        if new_rsha is not None:
            _mut_json(
                d,
                "evidence/audit.json",
                lambda a: a["formal_lock_replay_audit"]["per_slot"]["W23_ARC_G1:v3A"].__setitem__("receipt_sha256", new_rsha),
            )

    _add("T16_V3A_MEAN_BIAS_EXCEEDS_0003_CLAIMED_PASS", ("V3A_HARD_GATE_VERDICT_MISMATCH",), lambda d: _mut_v3a(d, "eff_mean", 0.0035, "es", sync_receipt=True))
    _add("T17_V3A_MEDIAN_BIAS_EXCEEDS_0003_CLAIMED_PASS", ("V3A_HARD_GATE_VERDICT_MISMATCH",), lambda d: _mut_v3a(d, "eff_median", -0.0035, "es"))
    _add("T18_V3A_EXCHANGEABLE_SHARE_BELOW_080", ("V3A_HARD_GATE_VERDICT_MISMATCH",), lambda d: _mut_v3a(d, "exchangeable_weight_share", 0.75, "v3a"))

    # 19-24: Receipt SHA, lock key, manifest SHA, pool verdict, seed commitment, denominator
    _add(
        "T19_RECEIPT_SHA256_FORGED",
        ("RECEIPT_SHA256_MISMATCH",),
        lambda d: _tamper_receipt(
            d, "W23_ARC_G1", "N2", lambda fr: fr.__setitem__("receipt_sha256", "0" * 64), resign_receipt=False
        ),
    )
    _add(
        "T20_LOCK_KEY_MISMATCH",
        ("LOCK_KEY_OR_INPUTS_SHA256_MISMATCH",),
        lambda d: _tamper_receipt(
            d, "W23_ARC_G1", "N2_step", lambda fr: fr.__setitem__("lock_key", "formal_" + "a" * 24), resign_receipt=False
        ),
    )
    _add(
        "T21_MANIFEST_SHA256_MISMATCH",
        ("SCOPE_MANIFEST_SHA256_MISMATCH",),
        lambda d: _mut_json(d, "SCOPE.json", lambda o: o.__setitem__("formal_manifest_sha256", "f" * 64)),
    )
    _add(
        "T22_POOL_VERDICT_FORGED",
        ("POOL_VERDICT_MISMATCH",),
        lambda d: _mut_json(
            d,
            "evidence/summary.json",
            lambda s: s["cards"]["W23_ARC_G1"]["pool_verdict"].__setitem__(
                "verdict",
                "CALIBRATION_HOLD"
                if s["cards"]["W23_ARC_G1"]["pool_verdict"]["verdict"] == "CALIBRATION_PASS"
                else "CALIBRATION_PASS",
            ),
        ),
    )
    _add(
        "T23_SEED_COMMITMENT_TAMPERED",
        ("SEED_STAGE_COMMITMENT_MISMATCH",),
        lambda d: _mut_json(
            d,
            "evidence/summary.json",
            lambda s: s["cards"]["W23_SPRINT_G1"]["environments"]["N0"]["seed_commitments_sha256"].__setitem__(
                "formal", "1" * 64
            ),
        ),
    )
    _add(
        "T24_DENOMINATOR_COUNT_ALTERED",
        ("W23_G0_DENOMINATOR_COUNT_MISMATCH",),
        lambda d: _mut_json(
            d,
            "evidence/summary.json",
            lambda s: s["cards"]["W23_ARC_G1"]["inherited_w23_g0_outer_counts"].__setitem__("outer_2020_val", 605),
        ),
    )

    # 25-30: Stale REPORT.md, host-path leak, non-canonical JSON, forbidden real Y, unlisted file, audit replay mismatch
    _add(
        "T25_REPORT_MD_STALE_HAND_EDITED",
        ("REPORT_MD_RERENDER_MISMATCH",),
        lambda d: (d / "REPORT.md").write_text((d / "REPORT.md").read_text(encoding="utf-8") + "\n<!-- hand edit -->\n", encoding="utf-8"),
        False,
    )
    _add(
        "T26_HOST_PATH_LEAK_IN_PUBLIC_FILE",
        ("PUBLIC_CONTENT_SCAN_FAILED",),
        lambda d: (d / "commands.txt").write_text(
            (d / "commands.txt").read_text(encoding="utf-8") + "\n# /" + "Users" + "/leaked_host/repo\n", encoding="utf-8"
        ),
        False,
    )
    _add(
        "T27_NON_CANONICAL_JSON_FORMATTING",
        ("NON_CANONICAL_JSON",),
        lambda d: (d / "SCOPE.json").write_text(
            json.dumps(canonical_loads((d / "SCOPE.json").read_bytes()), indent=2) + "\n", encoding="utf-8"
        ),
        False,
    )
    _add(
        "T28_FORBIDDEN_REAL_Y_MEASURED",
        ("FORBIDDEN_REAL_Y_MEASURED",),
        lambda d: _mut_json(
            d, "evidence/summary.json", lambda s: s["not_measured_fields"].__setitem__("real_auc", 0.55)
        ),
    )
    _add(
        "T29_UNLISTED_FILE_IN_PUBLIC_TREE",
        ("UNLISTED_PUBLIC_FILE",),
        lambda d: (d / "src/sneaky_unlisted.py").write_text("x = 1\n", encoding="utf-8"),
        False,
    )
    _add(
        "T30_AUDIT_REPLAY_CROSS_MISMATCH",
        ("AUDIT_REPLAY_CROSS_MISMATCH",),
        lambda d: _mut_json(
            d,
            "evidence/audit.json",
            lambda a: a["formal_lock_replay_audit"]["per_slot"]["W23_ARC_G1:N0"].__setitem__("receipt_sha256", "e" * 64),
        ),
    )

    # 31-44: Round-2 Red-Team Regression Attacks (covering all 12 bypassed EXT-* vectors + attempts/protected)
    _add(
        "T31_EXT06A2_CONFIRM_REL_SE_FORGED_SE_UNCHANGED",
        ("PRECISION_STATS_REL_SE_MISMATCH",),
        lambda d: _mut_json(
            d,
            "evidence/summary.json",
            lambda s: s["cards"][pow_card]["environments"][pow_env]["search_confirm"]["confirm"]["stats"].__setitem__("rel_se", 0.015),
        ),
    )

    def _mut_ext07a(d: Path) -> None:
        def _apply(s: Dict[str, Any]) -> None:
            r0 = s["cards"][pow_card]["environments"][pow_env]["search_confirm"]["iterations"][0]["precision_trace"][0]
            r0["rung_n"] = 100
            r0["n"] = 100
        _mut_json(d, "evidence/summary.json", _apply)

    _add("T32_EXT07A_SEARCH_TRACE_RUNG_N_100", ("SEARCH_PRECISION_LADDER_MISMATCH",), _mut_ext07a)

    def _mut_ext07b(d: Path) -> None:
        def _apply_s(s: Dict[str, Any]) -> None:
            env = s["cards"][pow_card]["environments"][pow_env]
            sc = env["search_confirm"]
            it1 = sc["iterations"][1]
            delta_d = 300 - int(it1["draws_used"])
            it1["draws_used"] = 300
            it1["precision_trace"][-1]["rung_n"] = 300
            it1["precision_trace"][-1]["n"] = 300
            it1["stats"]["rung_n"] = 300
            it1["stats"]["n"] = 300
            sc["search_draws_total"] = int(sc["search_draws_total"]) + delta_d
            seed_it = int(it1["seed_iteration"])
            for pair in env["seed_stage_plan"]["search_iter_draw_counts"]:
                if pair[0] == seed_it:
                    pair[1] = 300
        _mut_json(d, "evidence/summary.json", _apply_s)
        # Recompute seed_disjointness_audit & seed_commitments_sha256 to prove ladder check catches it!
        s_now = canonical_loads((d / "evidence/summary.json").read_bytes())
        plans = {
            f"{c}:{e}": s_now["cards"][c]["environments"][e]["seed_stage_plan"]
            for c in CARD_ORDER
            for e in ENV_ORDER
        }
        new_sd = run_full_22slot_seed_audit(plans)
        _mut_json(
            d,
            "evidence/summary.json",
            lambda s: s["cards"][pow_card]["environments"][pow_env].__setitem__(
                "seed_commitments_sha256", new_sd["per_slot"][f"{pow_card}:{pow_env}"]["stage_commitments_sha256"]
            ),
        )
        _mut_json(d, "evidence/audit.json", lambda a: a.__setitem__("seed_disjointness_audit", new_sd))

    _add("T33_EXT07B_SEARCH_DRAWS_300_RECOMPUTED_SEED_AUDIT", ("SEARCH_PRECISION_LADDER_MISMATCH",), _mut_ext07b)

    def _mut_ext12b(d: Path) -> None:
        def _apply(s: Dict[str, Any]) -> None:
            s["cards"]["W23_ARC_G1"]["real_auc"] = 0.6123
            s["cards"]["W23_ARC_G1"]["environments"]["N0"]["real_p_value"] = 0.0012
            s["cards"]["W23_ARC_G1"]["environments"]["N0"]["real_win_rate"] = 0.5800
        _mut_json(d, "evidence/summary.json", _apply)

    _add("T34_EXT12B_DEEP_NESTED_REAL_OUTCOMES", ("FORBIDDEN_REAL_OUTCOME_KEY_DETECTED",), _mut_ext12b)

    def _mut_ext14a(d: Path) -> None:
        def _apply(a: Dict[str, Any]) -> None:
            sd = a["seed_disjointness_audit"]
            sd["total_collisions"] = 1
            sd["cross_stage_collisions_total"] = 1
            sd["all_disjoint_passed"] = False
        _mut_json(d, "evidence/audit.json", _apply)

    _add(
        "T35_EXT14A_AUDIT_SEED_COLLISION_FORGED",
        ("SEED_AUDIT_DISJOINT_FLAG_FALSE", "SEED_AUDIT_COLLISION_COUNT_NONZERO"),
        _mut_ext14a,
    )

    def _mut_ext16a(d: Path) -> None:
        def _apply(a: Dict[str, Any]) -> None:
            a["raw_parquet_reads"] = 1
            a["real_y_reads"] = 1
        _mut_json(d, "evidence/audit.json", _apply)

    _add("T36_EXT16A_AUDIT_RAW_PARQUET_REAL_Y_INJECTED", ("FORBIDDEN_REAL_OUTCOME_KEY_DETECTED",), _mut_ext16a)

    def _mut_ext16b(d: Path) -> None:
        def _apply(a: Dict[str, Any]) -> None:
            a["formal_lock_replay_audit"]["all_replay_ok"] = False
            a["formal_lock_replay_audit"]["total_draws_executed_during_replay"] = 2000
        _mut_json(d, "evidence/audit.json", _apply)

    _add("T37_EXT16B_AUDIT_REPLAY_HEADER_FORGED", ("AUDIT_REPLAY_HEADER_NOT_OK",), _mut_ext16b)

    def _mut_ext16c(d: Path) -> None:
        def _apply(a: Dict[str, Any]) -> None:
            a["guard_access_audit"]["total_unexpected_denials"] = 5
            a["guard_access_audit"]["sentinel_probes"]["all_passed"] = False
            a["protected_reconciliation"]["mismatch_count"] = 2
            a["protected_reconciliation"]["core_v1_frozen_11_of_11_ok"] = False
        _mut_json(d, "evidence/audit.json", _apply)

    _add("T38_EXT16C_AUDIT_GUARD_AND_PROTECTED_FORGED", ("AUDIT_GUARD_SENTINELS_FAILED",), _mut_ext16c)

    def _mut_ext21(d: Path) -> None:
        def _apply(s: Dict[str, Any]) -> None:
            c = s["cards"]["W23_ARC_G1"]
            e = c["environments"]["v3A"]
            # Leave formal_receipt & receipt_sha256 100% untouched; forge effect_summary & verdicts!
            e["effect_summary"]["eff_mean"] = 0.0001
            e["effect_summary"]["eff_median"] = 0.0001
            e["v3a_diagnostics"]["bias_gate"].update(
                {"mean_bias_ok": True, "median_bias_ok": True, "verdict": "PASS", "reason": "V3A_HARD_GATE_PASS"}
            )
            e["env_verdict"] = "PASS"
            c["pool_verdict"]["n_pass"] = int(c["pool_verdict"]["n_pass"]) + 1
            c["pool_verdict"]["n_fail"] = int(c["pool_verdict"]["n_fail"]) - 1
            s["overall_summary"]["slots_pass"] = int(s["overall_summary"]["slots_pass"]) + 1
            s["overall_summary"]["slots_fail"] = int(s["overall_summary"]["slots_fail"]) - 1
        _mut_json(d, "evidence/summary.json", _apply)

    _add("T39_EXT21_V3A_DECOUPLED_EFFECT_SUMMARY_FORGED_PASS", ("EFFECT_SUMMARY_MEAN_RECEIPT_MISMATCH",), _mut_ext21)

    _add(
        "T40_EXT22_CHECKS_ITEM_FAILED_HEADER_TRUE",
        ("LOCAL_CHECK_ITEM_FAILED",),
        lambda d: _mut_json(d, "evidence/checks.json", lambda ch: ch["checks"][0].__setitem__("passed", False)),
    )

    def _mut_ext23(d: Path) -> None:
        def _apply(a: Dict[str, Any]) -> None:
            a["budget"]["within_builder_caps"] = False
            a["budget"]["actual_wall_minutes"] = 999.0
        _mut_json(d, "evidence/audit.json", _apply)

    _add("T41_EXT23_AUDIT_BUDGET_CAP_EXCEEDED", ("AUDIT_BUDGET_CAPS_EXCEEDED",), _mut_ext23)

    def _mut_ext24(d: Path) -> None:
        def _apply(a: Dict[str, Any]) -> None:
            first_key = sorted(a["upstream_input_commitments"].keys())[0]
            a["upstream_input_commitments"][first_key]["canonical_sha256"] = "0" * 64
            a["upstream_input_commitments"][first_key]["verified"] = False
        _mut_json(d, "evidence/audit.json", _apply)

    _add("T42_EXT24_AUDIT_UPSTREAM_COMMITMENT_CORRUPTED", ("AUDIT_UPSTREAM_COMMITMENT_MISMATCH",), _mut_ext24)

    _add(
        "T43_AUDIT_ATTEMPTS_CONSERVATION_BROKEN",
        ("AUDIT_ATTEMPTS_CONSERVATION_MISMATCH",),
        lambda d: _mut_json(d, "evidence/audit.json", lambda a: a["attempts"].__setitem__("smoke_attempts", 99)),
    )

    _add(
        "T44_AUDIT_PROTECTED_MISMATCH_ISOLATED",
        ("AUDIT_PROTECTED_MISMATCH_NONZERO",),
        lambda d: _mut_json(d, "evidence/audit.json", lambda a: a["protected_reconciliation"].__setitem__("mismatch_count", 1)),
    )

    results: List[Dict[str, Any]] = []
    for name, exp_codes, mut_fn, do_rerender in attacks:
        with tempfile.TemporaryDirectory(prefix=f"w23p1_tamper_{name}_") as td:
            troot = Path(td)
            _copy_public_package(root_res, troot)
            mut_fn(troot)
            if name != "T29_UNLISTED_FILE_IN_PUBLIC_TREE":
                _rerender_and_resign(troot, rerender_report=do_rerender)
            caught_code: Optional[str] = None
            try:
                verify_public_package(troot, activate_guard=False)
            except VerifyFailure as exc:
                caught_code = exc.code
            passed = caught_code in exp_codes
            results.append(
                {
                    "attack": name,
                    "expected_codes": list(exp_codes),
                    "actual_code": caught_code,
                    "passed": passed,
                }
            )

    n_pass = sum(1 for r in results if r["passed"])
    return {
        "status": "TAMPER_TEST_PASS" if n_pass == len(results) else "TAMPER_TEST_FAIL",
        "attacks_total": len(results),
        "attacks_caught": n_pass,
        "all_caught": n_pass == len(results),
        "results": results,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="W23-P1 Offline Pure-Stdlib Verifier")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--public", action="store_true", help="Run full offline public package verification")
    group.add_argument("--tamper-test", action="store_true", help="Run 44 re-signed adversarial tamper attacks")
    parser.add_argument("--root", type=str, default=str(_THIS_DIR), help="Target package root directory")
    args = parser.parse_args(argv)

    target_root = Path(args.root).resolve()
    try:
        if args.public:
            res = verify_public_package(target_root, activate_guard=True)
            print(json.dumps(res, sort_keys=True, indent=2))
            return 0
        res = run_tamper_tests(target_root)
        print(json.dumps(res, sort_keys=True, indent=2))
        return 0 if res["all_caught"] else 2
    except VerifyFailure as exc:
        print(json.dumps({"status": "VERIFY_FAIL", "code": exc.code, "detail": exc.detail}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
