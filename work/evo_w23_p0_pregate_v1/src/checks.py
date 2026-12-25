"""Pure-stdlib offline verifier and 34-case adversarial tamper-test suite for W23-P0.

Zero third-party dependencies. Runs identically in shallow `/tmp/<dir>` and nested `/tmp/<a>/<b>`
offline directories with `SandboxAuditGuard(local=False)` (`self.repo = None`).

Hardened against all RedTeam Round-1 findings (BLOCKER-W23P0-01/02/03 & ADVISORY-W23P0-01):
- Complete verification of SCOPE.json (surviving pools, 5 contract SHA-256s, D10 input_scope/cutoffs/pure-OHLC,
  git anchors, budget caps, permissions), summary.json (verdict_split, synthetic_anchors_spec,
  causal_and_isolation_proofs, opening_scale_disclosure), audit.json (protected reconciliation, frozen ledger,
  core_v1 11/11, GPU=0, budget, sentinels, zero-unblinding counters, upstream/private commitments),
  and checks.json (all_passed, synthetic, tamper_summary >= 34).
- Cross-table Axis-5 train_medians/train_iqrs parity against train_axes_1_to_4.{axis2,axis3,axis4},
  strict prototype-decoy separation & 100% decoy rejection, exact count-to-rate conservation across all axes,
  and exact m_preregistered == len(slot_manifest) conservation.
- Word/underscore-boundary regex outcome/inference scanner blocking arbitrary injected auc/delta_auc/p_value/
  win_rate/pnl/mfe/mae/y_label/brier/sharpe fields anywhere in public JSON artifacts.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .anchors import (
    build_future_tampered_series,
    generate_order_reversal_ohlc_pair,
    generate_pool_synthetic_anchors,
)
from .binding import (
    ACTUAL_PARENT_SHA,
    ANTIGRAVITY_REL,
    ANTIGRAVITY_SHA256,
    BLIND_TUNABLE_GEOMETRY_SLOTS,
    BLUEPRINT_RC2_1_SHA256,
    BRANCH_NAME,
    CAL_REV1_R2_COMMIT_SHA,
    CAL_V2_SHA256,
    CARD_ID,
    CLOSE_REL,
    CLOSE_SHA256,
    CP5_BASELINE_SHA,
    D10_SYMBOLS,
    D1_2_SHA256,
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_SEC,
    FORBIDDEN_MEASURED_KEYS,
    FORBIDDEN_UNISSUED_NAMES,
    FROZEN_POOLS_DECLARATION,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    LOCAL_ONLY_NAMES,
    M_PREREGISTERED,
    M_SENSITIVITY_SCENARIOS,
    M_W_FAMILY_LOWER_BOUND,
    MIN_CAPACITY_EVENTS_PER_FOLD,
    MIN_NONOVERLAP_CLUSTERS_PER_FOLD,
    NOT_MEASURED_FIELDS,
    OPENING_SCALE_DISCLOSURE,
    OUTER_VAL_YEARS,
    PRICE_SCALE,
    PROTOCOL_VERSION,
    PUBLIC_EXACT_FILES,
    REV1_1_SHA256,
    SURVIVING_POOLS,
    W23_G0_COMMIT_SHA,
    W23_G0_FROZEN_DENOMINATORS,
    W23_G0_INPUT_MANIFEST_SHA256,
    W23_G0_PRIVATE_COMMITMENTS,
)
from .cal_wiring import CAL_CONSTANTS, build_cal_rev1_wiring_contract
from .canonical import (
    CanonicalError,
    assert_canonical_json_bytes,
    canonical_bytes,
    canonical_loads,
    canonical_sha256,
    is_strict_int,
    require_strict_bool,
    require_strict_float,
    require_strict_int,
)
from .exact_math import (
    make_causal_prefix_slice,
    scale_ohlc_series_exact,
)
from .features_p0 import (
    AXIS2_CROSS_SECTION_FEATURES,
    AXIS5_DISTANCE_FEATURES,
    M0_ALL_FEATURES,
    M0_BASE_FEATURES,
    M1_ALL_FEATURES,
    M1_ORDERED_EXTRA_FEATURES,
    M1_UNORDERED_ALL_FEATURES,
    M1_UNORDERED_EXTRA_FEATURES,
    RAW_CAUSAL_FEATURE_NAMES,
    fit_v1_fold_standardizer,
)
from .five_axis import (
    CHRONOLOGY_EVENT_KEYS,
    CHRONOLOGY_PAIRS,
    ORDER_CLASS_KEYS,
    PAIR_STATES,
    compute_window_summaries_from_states,
    extract_causal_event_record,
    fit_fold_distance_model,
    score_distance_against_fold_model,
)
from .guard import SandboxAuditGuard
from .prereg_slots import build_preregistered_m_block, compute_se_max_row
from .render_report import render_report_markdown

# Constructed without literal host-path or credential trigger strings
_HOST_RE = re.compile(r"/(?:" + "Users" + "|" + "home" + r")/[^/\s]+", re.I)
_CRED_RE = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|gh[pousr]_[\w-]{16,}|github_pat_[\w-]{16,}|sk-[\w-]{12,}|AIza[\w-]{30,}"
    r"|xox[baprs]-[\w-]{10,}|bearer\s+\S{8,}|://[^/\s:@]+:[^/\s@]+@"
    r"|(?:api[_-]?k" + "ey|access[_-]?k" + "ey|sec" + "ret(?:[_-]?k" + "ey)?|pass" + "word|pass" + "wd|tok" + "en)"
    r"""['"]?\s*[:=]\s*(?!%[rs]\b)['"]?[^\s'"]+""",
    re.I,
)
_PRIVATE_DIRS = frozenset({"private_local", "tmp", "_verify_tamper_tmp", "__pycache__"})

# BLOCKER-W23P0-03: Word/underscore-boundary regex catching any injected outcome, label, or statistical inference key
_FORBIDDEN_OUTCOME_KEY_RE = re.compile(
    r"(?:^|_)(?:"
    r"auc|delta_auc|roc_auc|p_value|pval|pvalue|brier|win_rate|winrate|hit_rate|"
    r"sharpe|net_r|pnl|mfe|mae|base_rate|y_true|y_primary|y_label|y_outcome|"
    r"future_return|future_price|net_advance|r_h32|real_y|outcome_y|measured_y|"
    r"real_labels|real_class_counts|real_power|real_outcomes|"
    r"observed_power|empirical_power|measured_power|actual_power"
    r")(?:$|_)",
    re.I,
)

_FORBIDDEN_PERMISSIONS: Tuple[str, ...] = (
    "allow_2024_a24",
    "allow_t5",
    "allow_2025_2026",
    "allow_gpu",
    "allow_volume_oi",
    "allow_outcomes_y",
    "allow_handdrawn_strategy_v2",
    "allow_ledger_write",
    "allow_git_push",
    "allow_p1_p2_real_run",
    "other_cards_in_contract_authorized",
)

_AXIS5_OVERLAP_AXIS2_FIELDS: Tuple[str, ...] = (
    "g_norm",
    "h_norm",
    "dev_c_ma10",
    "dev_c_ma20",
    "v10",
    "v20",
    "a20",
)

_AXIS5_OVERLAP_AXIS4_FIELDS: Tuple[str, ...] = (
    "half_diff_g_norm",
    "half_diff_v10",
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _scan_bytes_privacy(data: bytes, rel_name: str, errors: List[Dict[str, str]]) -> None:
    text = data.decode("utf-8", errors="replace").replace("\\/", "/").replace("\0", "")
    if _HOST_RE.search(text):
        errors.append({"code": "HOST_PATH_LEAK", "detail": rel_name})
    if _CRED_RE.search(text):
        errors.append({"code": "POSSIBLE_CREDENTIAL_LEAK", "detail": rel_name})


def _is_public_allowed_rel(rel: str) -> bool:
    if rel in PUBLIC_EXACT_FILES:
        return True
    if rel.startswith(("src/", "tests/")) and not rel.endswith(".pyc"):
        return True
    return False


def _scan_forbidden_measured_recursive(obj: Any, path: str, errors: List[Dict[str, str]]) -> None:
    """Recursively scan JSON objects via exact set + word/underscore-boundary regex (BLOCKER-W23P0-03)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            child_path = f"{path}.{k}" if path else str(k)
            if kl in FORBIDDEN_MEASURED_KEYS or _FORBIDDEN_OUTCOME_KEY_RE.search(kl):
                if v != "NOT_MEASURED":
                    errors.append({"code": "FORBIDDEN_MEASURED_OUTCOME", "detail": f"{child_path}={v!r}"})
            else:
                _scan_forbidden_measured_recursive(v, child_path, errors)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _scan_forbidden_measured_recursive(item, f"{path}[{idx}]", errors)


def run_builtin_synthetic_self_checks() -> Dict[str, Any]:
    """Run deterministic pure-stdlib synthetic checks inside verify.py --public."""
    results: List[Dict[str, Any]] = []

    def _chk(name: str, ok: bool, detail: str = "") -> None:
        results.append({"check": name, "passed": bool(ok), "detail": detail})

    max_mirror_err = 0.0
    for pool in SURVIVING_POOLS:
        protos, decoys = generate_pool_synthetic_anchors(pool)
        n_proto_inv = sum(1 for p in protos if p["protocol_invariant_ok"])
        _chk(
            f"{pool}_proto_invariant_100pct",
            len(protos) == 24 and len(decoys) == 24 and n_proto_inv == 24,
            f"protos={len(protos)} inv_ok={n_proto_inv}",
        )
        for grp in (protos, decoys):
            for idx in range(0, len(grp), 2):
                rl, rs = grp[idx], grp[idx + 1]
                for fk in RAW_CAUSAL_FEATURE_NAMES:
                    diff = abs(float(rl["features"][fk]) - float(rs["features"][fk]))
                    if diff > max_mirror_err:
                        max_mirror_err = diff
                if rl["axis1_t0_order_class"] != rs["axis1_t0_order_class"]:
                    max_mirror_err = max(max_mirror_err, 999.0)
                if rl["axis4_pair_labels"] != rs["axis4_pair_labels"]:
                    max_mirror_err = max(max_mirror_err, 999.0)

        syn_train = list(protos) * 3
        perturbed: List[Dict[str, Any]] = []
        for idx, base in enumerate(syn_train):
            scale_d = ((idx % 7) - 3) * 0.02
            ft = {k: float(v) + (scale_d if k in AXIS5_DISTANCE_FEATURES else 0.0) for k, v in base["features"].items()}
            perturbed.append({**base, "features": ft})
        dmod = fit_fold_distance_model(perturbed, protos)
        dec_eval = score_distance_against_fold_model(decoys, dmod)
        proto_loo_max = max(dmod["proto_loo_dists"])
        dec_min = dec_eval["min_dist"]
        _chk(
            f"{pool}_proto_vs_decoy_separation",
            dec_eval["rejection_rate"] == 1.0 and proto_loo_max < dec_min and proto_loo_max <= dmod["tau_95"],
            f"proto_loo_max={proto_loo_max:.4f} tau95={dmod['tau_95']:.4f} dec_min={dec_min:.4f} dec_rej={dec_eval['rejection_rate']:.2f}",
        )

    _chk("additive_mirror_all_features_exact", max_mirror_err <= 1e-12, f"max_err={max_mirror_err:.3e}")

    base_o = [1000.0 + 0.3 * i for i in range(120)]
    base_c = [round(base_o[i] + (0.4 if i % 3 else -0.2), 2) for i in range(120)]
    base_h = [round(max(base_o[i], base_c[i]) + 2.0, 2) for i in range(120)]
    base_l = [round(min(base_o[i], base_c[i]) - 2.0, 2) for i in range(120)]
    oi, hi, li, ci, _ = scale_ohlc_series_exact(base_o, base_h, base_l, base_c, price_scale=PRICE_SCALE)
    t0 = 119
    ref_rec = extract_causal_event_record(
        make_causal_prefix_slice(oi, hi, li, ci, None, t0),
        side=1,
        pool_name="arc_observe",
    )
    ref_sha = canonical_sha256(ref_rec)
    fut_ok = True
    fut_max_diff = 0.0
    for variant in ("limit_up_rally", "limit_down_crash", "halving_whipsaw"):
        fo, fh, fl, fc = build_future_tampered_series(oi, hi, li, ci, t0, variant)
        rec_v = extract_causal_event_record(
            make_causal_prefix_slice(fo, fh, fl, fc, None, t0),
            side=1,
            pool_name="arc_observe",
        )
        if canonical_sha256(rec_v) != ref_sha:
            fut_ok = False
        for fk in RAW_CAUSAL_FEATURE_NAMES:
            fut_max_diff = max(fut_max_diff, abs(float(ref_rec["features"][fk]) - float(rec_v["features"][fk])))
    _chk("future_tamper_zero_bit_invariance", fut_ok and fut_max_diff == 0.0, f"max_diff={fut_max_diff:.3e}")

    arc_p, _ = generate_pool_synthetic_anchors("arc_observe")
    tr_set = list(arc_p)
    val_clean = list(arc_p[:4])
    val_outlier = [
        {
            **arc_p[0],
            "features": {k: (1e6 if k in ("v1_b", "v1_q", "g_norm", "v10") else float(v)) for k, v in arc_p[0]["features"].items()},
        }
    ]
    dmod_a = fit_fold_distance_model(tr_set, arc_p)
    dmod_b = fit_fold_distance_model(tr_set, arc_p)
    _ = score_distance_against_fold_model(val_clean, dmod_a)
    _ = score_distance_against_fold_model(val_outlier, dmod_b)
    v1_a = fit_v1_fold_standardizer([r["features"] for r in tr_set])
    v1_b = fit_v1_fold_standardizer([r["features"] for r in tr_set])
    iso_ok = (
        dmod_a["tau_95"] == dmod_b["tau_95"]
        and dmod_a["medians"] == dmod_b["medians"]
        and dmod_a["iqrs"] == dmod_b["iqrs"]
        and v1_a == v1_b
    )
    _chk("val_outlier_zero_train_leakage", iso_ok, f"tau95={dmod_a['tau_95']:.6f}")

    rec_early, rec_late = generate_order_reversal_ohlc_pair()
    m0_diff = max(abs(float(rec_early["features"][k]) - float(rec_late["features"][k])) for k in M0_BASE_FEATURES)
    m1u_diff = max(abs(float(rec_early["features"][k]) - float(rec_late["features"][k])) for k in M1_UNORDERED_EXTRA_FEATURES)
    m1o_l1 = math.fsum(abs(float(rec_early["features"][k]) - float(rec_late["features"][k])) for k in M1_ORDERED_EXTRA_FEATURES)
    pair_flipped = (
        rec_early["axis4_pair_labels"]["pair_touch_fm_vs_fast_turn"] == "A_BEFORE_B"
        and rec_late["axis4_pair_labels"]["pair_touch_fm_vs_fast_turn"] == "B_BEFORE_A"
    )
    _chk(
        "order_reversal_m0_m1u_identical_m1_distinct",
        m0_diff == 0.0 and m1u_diff <= 1e-12 and m1o_l1 > 0.5 and pair_flipped,
        f"m0={m0_diff:.3e} m1u={m1u_diff:.3e} m1o_l1={m1o_l1:.4f} flipped={pair_flipped}",
    )

    fake_win = [
        {
            "ord_valid": True,
            "ord_class": "full_aligned" if i < 16 else "full_reversed",
            "boundary_zero": False,
            "touch_fm": i % 3 == 0,
            "touch_ms": i % 5 == 0,
            "spread_expand": i < 12,
            "g_norm_a0": 0.5 + 0.05 * i if i < 16 else -0.5 - 0.05 * (i - 16),
            "v10_a0": 0.3 if i < 16 else -0.3,
            "v20_a0": 0.2 if i < 16 else -0.2,
            "bar_ret_a0": 0.1 * ((i % 4) - 1.5),
            "bar_range_a0": 0.4 + 0.02 * i,
        }
        for i in range(32)
    ]
    perm_win = list(reversed(fake_win[:-1])) + [fake_win[-1]]
    u_orig, h_orig = compute_window_summaries_from_states(fake_win)
    u_perm, h_perm = compute_window_summaries_from_states(perm_win)
    perm_u_diff = max(abs(u_orig[k] - u_perm[k]) for k in u_orig)
    perm_h_diff = math.fsum(abs(h_orig[k] - h_perm[k]) for k in h_orig)
    _chk(
        "window_permutation_m1u_zero_diff_m1_changes",
        perm_u_diff == 0.0 and perm_h_diff > 1.0,
        f"u_diff={perm_u_diff:.3e} h_diff={perm_h_diff:.4f}",
    )

    cal_c = build_cal_rev1_wiring_contract(static_alignment_verified=True)
    _chk(
        "cal_rev1_seed_disjoint_and_wilson",
        cal_c["synthetic_seed_disjointness_audit"]["seed_disjoint_all_passed"]
        and cal_c["wilson_boundary_audit"]["all_passed"]
        and cal_c["environment_count"] == 11,
        f"envs={cal_c['environment_count']} collisions={cal_c['synthetic_seed_disjointness_audit']['total_collisions']}",
    )

    return {
        "total": len(results),
        "passed": sum(1 for r in results if r["passed"]),
        "all_passed": all(r["passed"] for r in results),
        "checks": results,
    }


def _verify_quantile_block(q: Dict[str, Any], label: str, errors: List[Dict[str, str]], *, expect_n: Optional[int] = None) -> None:
    try:
        n = require_strict_int(q["n"], f"{label}.n")
        nan_c = require_strict_int(q["nan_count"], f"{label}.nan_count")
        inf_c = require_strict_int(q["inf_count"], f"{label}.inf_count")
        fr = require_strict_float(q["finite_rate"], f"{label}.finite_rate")
        p05 = require_strict_float(q["p05"], f"{label}.p05")
        p25 = require_strict_float(q["p25"], f"{label}.p25")
        p50 = require_strict_float(q["p50"], f"{label}.p50")
        p75 = require_strict_float(q["p75"], f"{label}.p75")
        p95 = require_strict_float(q["p95"], f"{label}.p95")
        med = require_strict_float(q["median"], f"{label}.median")
        iqr = require_strict_float(q["iqr"], f"{label}.iqr")
        ziqr = require_strict_bool(q["is_zero_or_degenerate_iqr"], f"{label}.is_zero_or_degenerate_iqr")
        if expect_n is not None and n != expect_n:
            errors.append({"code": "QUANTILE_N_MISMATCH", "detail": f"{label}: {n} != {expect_n}"})
        if nan_c != 0 or inf_c != 0 or abs(fr - 1.0) > 1e-12:
            errors.append({"code": "NON_FINITE_SUMMARY_STATS", "detail": label})
        if not (p05 <= p25 + 1e-12 and p25 <= p50 + 1e-12 and p50 <= p75 + 1e-12 and p75 <= p95 + 1e-12):
            errors.append({"code": "NON_MONOTONIC_QUANTILES", "detail": label})
        if abs(med - p50) > 1e-12 or abs((p75 - p25) - iqr) > 1e-9:
            errors.append({"code": "IQR_OR_MEDIAN_MISMATCH", "detail": label})
        if ziqr != (iqr <= 1e-12):
            errors.append({"code": "ZERO_IQR_FLAG_MISMATCH", "detail": label})
    except (KeyError, CanonicalError) as exc:
        code = exc.code if isinstance(exc, CanonicalError) else "QUANTILE_SCHEMA_ERROR"
        errors.append({"code": code, "detail": f"{label}: {exc}"})


def _verify_axes_1_to_4_split(block: Dict[str, Any], expect_n: int, label: str, errors: List[Dict[str, str]]) -> None:
    try:
        # Axis 1: counts + exact count-to-rate conservation (BLOCKER-W23P0-02)
        a1 = block["axis1"]
        n1 = require_strict_int(a1["n"], f"{label}.a1.n")
        if n1 != expect_n:
            errors.append({"code": "AXIS1_CONSERVATION_MISMATCH", "detail": f"{label}.n: {n1} != {expect_n}"})
        cnts = a1["t0_order_counts"]
        rates = a1["t0_order_rates"]
        s_ord = 0
        for k in ORDER_CLASS_KEYS:
            cv = require_strict_int(cnts[k], f"{label}.a1.{k}")
            rv = require_strict_float(rates[k], f"{label}.a1.rate.{k}")
            if cv < 0 or abs(rv - (cv / float(expect_n))) > 1e-9:
                errors.append({"code": "AXIS1_RATE_MISMATCH", "detail": f"{label}.{k}: rate={rv} vs {cv}/{expect_n}"})
            s_ord += cv
        if s_ord != expect_n:
            errors.append({"code": "AXIS1_CONSERVATION_MISMATCH", "detail": f"{label}.ord_sum: {s_ord} != {expect_n}"})
        bz = require_strict_int(a1["t0_boundary_zero_count"], f"{label}.a1.bz")
        bz_r = require_strict_float(a1["t0_boundary_zero_rate"], f"{label}.a1.bz_r")
        if bz < 0 or bz > expect_n or abs(bz_r - (bz / float(expect_n))) > 1e-9:
            errors.append({"code": "AXIS1_RATE_MISMATCH", "detail": f"{label}.bz={bz} rate={bz_r}"})
        pok = require_strict_int(a1["protocol_invariant_ok_count"], f"{label}.a1.pok")
        pfail = require_strict_int(a1["protocol_invariant_fail_count"], f"{label}.a1.pfail")
        prate = require_strict_float(a1["protocol_invariant_rate"], f"{label}.a1.prate")
        if pok != expect_n or pfail != 0 or abs(prate - 1.0) > 1e-12:
            errors.append({"code": "AXIS1_PROTOCOL_INVARIANT_MISMATCH", "detail": f"{label}: {pok}/{expect_n} rate={prate}"})
        wr = a1["win32_mean_rates"]
        wr_sum = (
            require_strict_float(wr["win32_full_aligned_rate"], f"{label}.wr.full")
            + require_strict_float(wr["win32_partial_inner_only_rate"], f"{label}.wr.pin")
            + require_strict_float(wr["win32_partial_outer_only_rate"], f"{label}.wr.pout")
            + require_strict_float(wr["win32_full_reversed_rate"], f"{label}.wr.rev")
        )
        if abs(wr_sum - 1.0) > 1e-6:
            errors.append({"code": "AXIS1_WIN32_RATE_SUM_MISMATCH", "detail": f"{label}: sum={wr_sum}"})

        # Axis 2
        a2 = block["axis2"]
        if require_strict_int(a2["n"], f"{label}.a2.n") != expect_n:
            errors.append({"code": "AXIS2_CONSERVATION_MISMATCH", "detail": label})
        if (
            require_strict_int(a2["total_nan_count"], f"{label}.a2.nan") != 0
            or require_strict_int(a2["total_inf_count"], f"{label}.a2.inf") != 0
            or a2.get("all_finite") is not True
        ):
            errors.append({"code": "AXIS2_NON_FINITE", "detail": label})
        exp_ziqr2: List[str] = []
        for fname in AXIS2_CROSS_SECTION_FEATURES:
            q = a2["fields"][fname]
            _verify_quantile_block(q, f"{label}.a2.{fname}", errors, expect_n=expect_n)
            if q.get("is_zero_or_degenerate_iqr"):
                exp_ziqr2.append(fname)
        if list(a2.get("zero_iqr_fields", [])) != exp_ziqr2:
            errors.append({"code": "AXIS2_ZERO_IQR_LIST_MISMATCH", "detail": label})

        # Axis 3: counts + left-censoring rate conservation
        a3 = block["axis3"]
        if require_strict_int(a3["n"], f"{label}.a3.n") != expect_n:
            errors.append({"code": "AXIS3_CONSERVATION_MISMATCH", "detail": label})
        for subk in ("aligned_streak", "pool_residence_span"):
            sub = a3[subk]
            _verify_quantile_block(sub["quantiles"], f"{label}.a3.{subk}", errors, expect_n=expect_n)
            lc = require_strict_int(sub["left_censored_count"], f"{label}.a3.{subk}.lc")
            nc = require_strict_int(sub["non_censored_count"], f"{label}.a3.{subk}.nc")
            lcr = require_strict_float(sub["left_censored_rate"], f"{label}.a3.{subk}.lcr")
            if lc < 0 or nc < 0 or lc + nc != expect_n or abs(lcr - (lc / float(expect_n))) > 1e-9:
                errors.append({"code": "AXIS3_CONSERVATION_MISMATCH", "detail": f"{label}.{subk}"})

        # Axis 4: events + pairwise counts & rates + half-window quantile blocks
        a4 = block["axis4"]
        if require_strict_int(a4["n"], f"{label}.a4.n") != expect_n:
            errors.append({"code": "AXIS4_CONSERVATION_MISMATCH", "detail": label})
        if not require_strict_bool(a4["zero_intrabars_order_fabrication"], f"{label}.a4.zero_fab") or not a4["zero_intrabars_order_fabrication"]:
            errors.append({"code": "AXIS4_INTRABAR_FABRICATION_FLAG", "detail": label})
        for ek in CHRONOLOGY_EVENT_KEYS:
            evb = a4["events"][ek]
            oc = require_strict_int(evb["occurred_count"], f"{label}.a4.{ek}.occ")
            mc = require_strict_int(evb["missing_count"], f"{label}.a4.{ek}.miss")
            ocr = require_strict_float(evb["occurred_rate"], f"{label}.a4.{ek}.ocr")
            if oc < 0 or mc < 0 or oc + mc != expect_n or abs(ocr - (oc / float(expect_n))) > 1e-9:
                errors.append({"code": "AXIS4_CONSERVATION_MISMATCH", "detail": f"{label}.ev.{ek}"})
        for pname, _, _ in CHRONOLOGY_PAIRS:
            pb = a4["pairwise_chronology"][pname]
            pc = pb["counts"]
            pr = pb["rates"]
            ps = 0
            for st in PAIR_STATES:
                cv = require_strict_int(pc[st], f"{label}.a4.{pname}.{st}")
                rv = require_strict_float(pr[st], f"{label}.a4.{pname}.r.{st}")
                if cv < 0 or abs(rv - (cv / float(expect_n))) > 1e-9:
                    errors.append({"code": "AXIS4_CONSERVATION_MISMATCH", "detail": f"{label}.pair.{pname}.{st}"})
                ps += cv
            if ps != expect_n:
                errors.append({"code": "AXIS4_CONSERVATION_MISMATCH", "detail": f"{label}.pair.{pname}: {ps} != {expect_n}"})
        for hk in ("half_diff_g_norm", "half_diff_v10", "half_diff_v20", "half_diff_aligned_rate", "half_diff_bar_range_norm"):
            _verify_quantile_block(a4["half_window_diffs"][hk], f"{label}.a4.hd.{hk}", errors, expect_n=expect_n)
    except (KeyError, TypeError, CanonicalError) as exc:
        code = exc.code if isinstance(exc, CanonicalError) else "AXES_1_4_SCHEMA_ERROR"
        errors.append({"code": code, "detail": f"{label}: {exc}"})


def _verify_scope_governance(scope: Dict[str, Any], errors: List[Dict[str, str]]) -> None:
    """Comprehensive SCOPE.json governance, surviving-pool, contract, and input_scope verification (BLOCKER-W23P0-01)."""
    if scope.get("card_id") != CARD_ID:
        errors.append({"code": "SCOPE_GOVERNANCE_MISMATCH", "detail": f"card_id={scope.get('card_id')!r}"})
    if scope.get("protocol_version") != PROTOCOL_VERSION:
        errors.append({"code": "SCOPE_GOVERNANCE_MISMATCH", "detail": "protocol_version"})
    if scope.get("branch") != BRANCH_NAME:
        errors.append({"code": "SCOPE_GOVERNANCE_MISMATCH", "detail": "branch"})
    if scope.get("cp5_baseline_sha") != CP5_BASELINE_SHA:
        errors.append({"code": "SCOPE_GOVERNANCE_MISMATCH", "detail": "cp5_baseline_sha"})
    if scope.get("cal_rev1_r2_commit_sha") != CAL_REV1_R2_COMMIT_SHA:
        errors.append({"code": "SCOPE_GOVERNANCE_MISMATCH", "detail": "cal_rev1_r2_commit_sha"})
    if scope.get("w23_g0_commit_sha") != W23_G0_COMMIT_SHA:
        errors.append({"code": "SCOPE_GOVERNANCE_MISMATCH", "detail": "w23_g0_commit_sha"})
    if scope.get("actual_parent_sha") != ACTUAL_PARENT_SHA:
        errors.append({"code": "SCOPE_GOVERNANCE_MISMATCH", "detail": "actual_parent_sha"})
    if scope.get("stop_point") != "NEXT_NONE":
        errors.append({"code": "INVALID_STOP_POINT", "detail": str(scope.get("stop_point"))})

    # Surviving pools list MUST match exactly ["arc_observe", "sprint_observe"] (A11)
    if scope.get("surviving_pools_in_scope") != list(SURVIVING_POOLS):
        errors.append({"code": "SCOPE_SURVIVING_POOLS_MISMATCH", "detail": repr(scope.get("surviving_pools_in_scope"))})

    # All 5 frozen contract hashes in SCOPE.json (A21)
    contracts = scope.get("contracts", {})
    exp_contracts = {
        "D1_2_1_CLOSE_sha256": CLOSE_SHA256,
        "D1_2_1_ANTIGRAVITY_sha256": ANTIGRAVITY_SHA256,
        "REV1_1_sha256": REV1_1_SHA256,
        "BLUEPRINT_RC2_1_sha256": BLUEPRINT_RC2_1_SHA256,
        "D1_2_sha256": D1_2_SHA256,
    }
    for ck, cv in exp_contracts.items():
        if contracts.get(ck) != cv:
            errors.append({"code": "SCOPE_CONTRACT_HASH_MISMATCH", "detail": f"{ck}={contracts.get(ck)!r}"})

    # Input scope cutoff, pure OHLC, D10 symbols, segments (A21)
    inp = scope.get("input_scope", {})
    if (
        inp.get("domain") != "D"
        or inp.get("period") != "2016-2023"
        or inp.get("timeframe") != "60m"
        or inp.get("cutoff_shanghai_sec") != D_CUTOFF_SHANGHAI_SEC
        or inp.get("cutoff_utc_sec") != D_CUTOFF_UTC_SEC
        or inp.get("pure_ohlc_only") is not True
        or inp.get("symbols") != list(D10_SYMBOLS)
        or inp.get("total_segments") != 331
        or inp.get("upstream_w23_g0_source_manifest_hash") != W23_G0_INPUT_MANIFEST_SHA256
    ):
        errors.append({"code": "SCOPE_INPUT_DOMAIN_MISMATCH", "detail": "input_scope boundary violated"})

    # Budget caps
    bc = scope.get("budget_caps", {})
    if (
        bc.get("gpu_devices") != 0
        or bc.get("total_wall_minutes") != 60.0
        or bc.get("total_cpu_core_hours") != 2.0
        or bc.get("builder_wall_minutes") != 48.0
        or bc.get("builder_cpu_core_hours") != 1.6
        or not isinstance(bc.get("redteam_reserve_fraction_min"), float)
        or bc.get("redteam_reserve_fraction_min", 0.0) < 0.20
    ):
        errors.append({"code": "SCOPE_BUDGET_CAP_MISMATCH", "detail": "budget_caps"})

    # Permissions
    perms = scope.get("permissions", {})
    for pk in _FORBIDDEN_PERMISSIONS:
        if perms.get(pk) is not False:
            errors.append({"code": "FORBIDDEN_PERMISSION_ENABLED", "detail": f"SCOPE.permissions.{pk}={perms.get(pk)!r}"})


def _verify_audit_and_checks(audit: Dict[str, Any], checks_doc: Dict[str, Any], errors: List[Dict[str, str]]) -> None:
    """Comprehensive verification of evidence/audit.json & evidence/checks.json (BLOCKER-W23P0-01: A15, A20)."""
    # audit.json
    try:
        if audit.get("card_id") != CARD_ID:
            errors.append({"code": "AUDIT_INTEGRITY_MISMATCH", "detail": "audit.card_id"})
        prot = audit["protected"]
        if (
            prot.get("all_protected_unchanged") is not True
            or prot.get("diff_sections") != []
            or require_strict_int(prot["ledger_lines"], "audit.ledger_lines") != LEDGER_FROZEN_LINES
            or prot.get("ledger_sha256") != LEDGER_FROZEN_SHA256
            or require_strict_int(prot["core_v1_frozen_ok"], "audit.core_ok") != 11
            or require_strict_int(prot["core_v1_frozen_total"], "audit.core_tot") != 11
        ):
            errors.append({"code": "AUDIT_PROTECTED_MISMATCH", "detail": "protected/ledger/core_v1 violated"})

        bud = audit["budget"]
        w_min = require_strict_float(bud["wall_minutes"], "audit.wall")
        c_ch = require_strict_float(bud["cpu_core_hours"], "audit.cpu")
        rss = require_strict_float(bud["peak_rss_mib"], "audit.rss")
        if (
            require_strict_int(bud["gpu_devices"], "audit.gpu") != 0
            or bud.get("within_builder_budget") is not True
            or not (0.0 <= w_min <= 48.0)
            or not (0.0 <= c_ch <= 1.6)
            or not (0.0 <= rss <= 4096.0)
        ):
            errors.append({"code": "AUDIT_BUDGET_OR_GPU_VIOLATION", "detail": f"gpu={bud.get('gpu_devices')} wall={w_min}"})

        sp = audit["sentinel_probes"]
        p_pass = require_strict_int(sp["probes_passed"], "audit.sp.pass")
        p_tot = require_strict_int(sp["probes_total"], "audit.sp.tot")
        if (
            sp.get("all_passed") is not True
            or p_pass != p_tot
            or p_tot < 11
            or not all(isinstance(pr, dict) and pr.get("passed") is True for pr in sp.get("probes", []))
            or len(sp.get("probes", [])) != p_tot
        ):
            errors.append({"code": "AUDIT_SENTINEL_VIOLATION", "detail": f"{p_pass}/{p_tot}"})

        gs = audit["guard_summary"]
        if (
            require_strict_int(gs["unexpected_denial_count"], "audit.gs.unexp") != 0
            or gs.get("unexpected_denials") != []
            or require_strict_int(gs["expected_sentinel_denial_count"], "audit.gs.exp") < 11
        ):
            errors.append({"code": "AUDIT_GUARD_VIOLATION", "detail": f"unexp={gs.get('unexpected_denial_count')}"})

        zu = audit["zero_unblinding_counters"]
        if (
            require_strict_int(zu["strategy_research_v2_opens"], "audit.zu.hd") != 0
            or require_strict_int(zu["post_t0_price_reads"], "audit.zu.post_t0") != 0
            or require_strict_int(zu["post_t0_label_reads"], "audit.zu.y") != 0
        ):
            errors.append({"code": "AUDIT_ZERO_UNBLINDING_VIOLATION", "detail": repr(zu)})

        ic = audit["input_commitments"]
        if (
            ic.get("upstream_w23_g0_input_manifest_sha256") != W23_G0_INPUT_MANIFEST_SHA256
            or require_strict_int(ic["calendar_manifests_count"], "audit.ic.cal") != 10
            or require_strict_int(ic["contract_parquets_count"], "audit.ic.pq") != 331
            or ic.get("cal_v2_static_alignment", {}).get("all_matched") is not True
            or ic.get("cal_v2_static_alignment", {}).get("sha256") != CAL_V2_SHA256
        ):
            errors.append({"code": "AUDIT_INPUT_COMMITMENT_MISMATCH", "detail": "input_commitments"})

        up = audit["upstream_w23_g0_commitments"]
        for fn, exp_u in W23_G0_PRIVATE_COMMITMENTS.items():
            got_u = up.get(fn, {})
            if (
                got_u.get("rows") != exp_u["rows"]
                or got_u.get("canonical_sha256") != exp_u["canonical_sha256"]
                or got_u.get("verified_exact") is not True
            ):
                errors.append({"code": "AUDIT_UPSTREAM_W23_G0_MISMATCH", "detail": fn})

        pc = audit["private_commitments"]
        for pool in SURVIVING_POOLS:
            pk = f"{pool}_features_p0_jsonl_gz"
            got_p = pc.get(pk, {})
            if (
                got_p.get("rows") != W23_G0_FROZEN_DENOMINATORS[pool]["N_opp"]
                or require_strict_int(got_p["future_outcome_columns"], f"audit.pc.{pk}.ycols") != 0
            ):
                errors.append({"code": "AUDIT_PRIVATE_COMMITMENT_MISMATCH", "detail": pk})
    except (KeyError, TypeError, CanonicalError) as exc:
        code = exc.code if isinstance(exc, CanonicalError) else "AUDIT_SCHEMA_ERROR"
        errors.append({"code": code, "detail": f"audit.json: {exc}"})

    # checks.json (A20)
    try:
        if (
            checks_doc.get("card_id") != CARD_ID
            or checks_doc.get("all_passed") is not True
            or checks_doc.get("offline_verifier_deterministic_double_run") is not True
            or checks_doc.get("public_whitelist_scan_passed") is not True
        ):
            errors.append({"code": "CHECKS_JSON_FAILURE", "detail": "top-level checks flags failed"})
        ssc = checks_doc["synthetic_self_checks"]
        if (
            ssc.get("all_passed") is not True
            or require_strict_int(ssc["passed"], "checks.syn.pass") != require_strict_int(ssc["total"], "checks.syn.tot")
            or ssc["total"] < 10
            or not all(isinstance(c, dict) and c.get("passed") is True for c in ssc.get("checks", []))
        ):
            errors.append({"code": "CHECKS_JSON_FAILURE", "detail": "synthetic_self_checks"})
        ts = checks_doc["tamper_summary"]
        if (
            ts.get("all_passed") is not True
            or require_strict_int(ts["passed"], "checks.tamper.pass") != require_strict_int(ts["total"], "checks.tamper.tot")
            or ts["total"] < 34
        ):
            errors.append({"code": "CHECKS_JSON_FAILURE", "detail": "tamper_summary"})
    except (KeyError, TypeError, CanonicalError) as exc:
        code = exc.code if isinstance(exc, CanonicalError) else "CHECKS_SCHEMA_ERROR"
        errors.append({"code": code, "detail": f"checks.json: {exc}"})


def verify_public_package(root: Path, *, run_guard: bool = True) -> Dict[str, Any]:
    """Run complete offline verification of a W23-P0 public package directory."""
    sroot = Path(root).resolve()
    errors: List[Dict[str, str]] = []

    def _do_verify() -> Dict[str, Any]:
        # 1. Load & verify ARTIFACT_MANIFEST.json
        manifest_path = sroot / "ARTIFACT_MANIFEST.json"
        if not manifest_path.is_file():
            errors.append({"code": "MISSING_MANIFEST", "detail": "ARTIFACT_MANIFEST.json"})
            return {"all_passed": False, "error_count": len(errors), "errors": errors}

        try:
            manifest = assert_canonical_json_bytes(manifest_path.read_bytes(), context="ARTIFACT_MANIFEST.json")
        except CanonicalError as exc:
            errors.append({"code": exc.code, "detail": f"ARTIFACT_MANIFEST.json: {exc.detail}"})
            return {"all_passed": False, "error_count": len(errors), "errors": errors}

        files_map = manifest.get("files")
        if not isinstance(files_map, dict) or not files_map:
            errors.append({"code": "INVALID_MANIFEST_FILES", "detail": "manifest.files missing"})
            return {"all_passed": False, "error_count": len(errors), "errors": errors}

        for rel, meta in sorted(files_map.items()):
            if not _is_public_allowed_rel(rel) or rel == "ARTIFACT_MANIFEST.json":
                errors.append({"code": "DISALLOWED_MANIFEST_ENTRY", "detail": rel})
                continue
            fp = sroot / rel
            if not fp.is_file() or fp.is_symlink():
                errors.append({"code": "MISSING_OR_SYMLINK_FILE", "detail": rel})
                continue
            raw = fp.read_bytes()
            if not is_strict_int(meta.get("bytes")) or len(raw) != meta.get("bytes"):
                errors.append({"code": "MANIFEST_SIZE_MISMATCH", "detail": rel})
            if _sha256_bytes(raw) != meta.get("sha256"):
                errors.append({"code": "MANIFEST_SHA256_MISMATCH", "detail": rel})
            _scan_bytes_privacy(raw, rel, errors)

        _scan_bytes_privacy(manifest_path.read_bytes(), "ARTIFACT_MANIFEST.json", errors)

        zip_path = sroot / f"{CARD_ID}_REVIEW.zip"
        if zip_path.is_file():
            with zipfile.ZipFile(zip_path, "r") as zf:
                seen_z = set()
                for info in zf.infolist():
                    zn = info.filename
                    if zn in seen_z or zn.startswith("/") or "\\" in zn or ".." in zn.split("/") or stat.S_ISLNK(info.external_attr >> 16):
                        errors.append({"code": "UNSAFE_ZIP_ENTRY", "detail": zn})
                        continue
                    seen_z.add(zn)
                    if zn != "ARTIFACT_MANIFEST.json" and zn not in files_map:
                        errors.append({"code": "UNREGISTERED_ZIP_ENTRY", "detail": zn})
                    zdata = zf.read(info)
                    _scan_bytes_privacy(zdata, f"ZIP:{zn}", errors)
                    disk_p = sroot / zn
                    if not disk_p.is_file() or disk_p.read_bytes() != zdata:
                        errors.append({"code": "ZIP_DISK_BYTE_MISMATCH", "detail": zn})
                expected_z = set(files_map.keys()) | {"ARTIFACT_MANIFEST.json"}
                if seen_z != expected_z:
                    errors.append({"code": "ZIP_ENTRY_SET_MISMATCH", "detail": f"diff={sorted(expected_z ^ seen_z)}"})
        else:
            found_rel = set()
            for dirpath, dirnames, filenames in os.walk(sroot):
                dp = Path(dirpath)
                rel_dir = dp.relative_to(sroot)
                for dn in list(dirnames):
                    if dn in _PRIVATE_DIRS:
                        errors.append({"code": "PRIVATE_OR_CACHE_DIR_PRESENT", "detail": str(rel_dir / dn)})
                for fn in filenames:
                    fp = dp / fn
                    rel_f = fp.relative_to(sroot).as_posix()
                    if fp.is_symlink():
                        errors.append({"code": "SYMLINK_IN_PUBLIC_DIR", "detail": rel_f})
                    if fn in FORBIDDEN_UNISSUED_NAMES or fn in LOCAL_ONLY_NAMES:
                        errors.append({"code": "FORBIDDEN_OR_LOCAL_FILE_IN_PUBLIC", "detail": rel_f})
                    found_rel.add(rel_f)
            expected_set = set(files_map.keys()) | {"ARTIFACT_MANIFEST.json"}
            extra = sorted(found_rel - expected_set)
            if extra:
                errors.append({"code": "UNREGISTERED_FILE", "detail": ",".join(extra)})

        # 2. Verify dual frozen contract hashes
        for crel, csha in ((CLOSE_REL, CLOSE_SHA256), (ANTIGRAVITY_REL, ANTIGRAVITY_SHA256)):
            cp = sroot / crel
            if not cp.is_file() or _sha256_bytes(cp.read_bytes()) != csha:
                errors.append({"code": "CONTRACT_HASH_MISMATCH", "detail": crel})

        # 3. Parse all 4 public JSON files strictly
        parsed: Dict[str, Any] = {}
        for jrel in ("SCOPE.json", "evidence/summary.json", "evidence/audit.json", "evidence/checks.json"):
            jp = sroot / jrel
            if not jp.is_file():
                errors.append({"code": "MISSING_PUBLIC_JSON", "detail": jrel})
                continue
            try:
                parsed[jrel] = assert_canonical_json_bytes(jp.read_bytes(), context=jrel)
            except CanonicalError as exc:
                errors.append({"code": exc.code, "detail": f"{jrel}: {exc.detail}"})

        if len(parsed) < 4:
            return {"all_passed": False, "error_count": len(errors), "errors": errors}

        scope = parsed["SCOPE.json"]
        summary = parsed["evidence/summary.json"]
        audit = parsed["evidence/audit.json"]
        checks_doc = parsed["evidence/checks.json"]

        # 4. SCOPE.json, verdict_split, synthetic_anchors_spec, causal_proofs, audit.json & checks.json (BLOCKER-W23P0-01)
        _verify_scope_governance(scope, errors)
        _verify_audit_and_checks(audit, checks_doc, errors)

        sc_slots = scope.get("blind_tunable_geometry_slots")
        su_slots = summary.get("blind_tunable_geometry_slots")
        if not is_strict_int(sc_slots) or sc_slots != BLIND_TUNABLE_GEOMETRY_SLOTS or not is_strict_int(su_slots) or su_slots != BLIND_TUNABLE_GEOMETRY_SLOTS:
            errors.append({"code": "BLIND_SLOTS_NONZERO", "detail": f"scope={sc_slots!r} summary={su_slots!r}"})

        # verdict_split (A18)
        vs = summary.get("verdict_split", {})
        if (
            vs.get("next_authority") != "NEXT_NONE"
            or vs.get("scientific_verdict") != "NOT_MEASURED_BLIND_PREGATE_ONLY"
            or vs.get("engineering_verdict") != "PASS_ENGINEERING_PENDING_INDEPENDENT_REVIEW"
            or vs.get("pregate_verdict") != "P0_BLIND_CONFRONTATION_READY_FOR_REDTEAM_AND_P1_APPLICATION"
        ):
            errors.append({"code": "VERDICT_SPLIT_TAMPER", "detail": repr(vs)})

        # synthetic_anchors_spec (A16)
        sas = summary.get("synthetic_anchors_spec", {})
        if (
            sas.get("source_policy") != "PURE_ALGEBRAIC_ZERO_HANDDRAWN_BYTES"
            or not is_strict_int(sas.get("strategy_research_v2_bytes_read"))
            or sas.get("strategy_research_v2_bytes_read") != 0
            or any(
                sas.get(p, {}).get("prototype_count") != 24
                or sas.get(p, {}).get("decoy_count") != 24
                or sas.get(p, {}).get("mirror_paired") is not True
                for p in SURVIVING_POOLS
            )
        ):
            errors.append({"code": "SYNTHETIC_ANCHOR_SPEC_TAMPER", "detail": repr(sas)})

        # causal_and_isolation_proofs (A14)
        cip = summary.get("causal_and_isolation_proofs", {})
        try:
            ftp = cip["future_tamper_probe"]
            voip = cip["val_outlier_isolation_probe"]
            orp = cip["order_reversal_probe"]
            amp = cip["additive_mirror_probe"]
            if (
                ftp.get("passed") is not True
                or require_strict_float(ftp["max_abs_diff"], "cip.fut.diff") != 0.0
                or require_strict_int(ftp["total_probe_runs"], "cip.fut.tot") <= 0
                or require_strict_int(ftp["exact_zero_bit_sha_matches"], "cip.fut.sha") != ftp["total_probe_runs"]
                or voip.get("passed") is not True
                or require_strict_float(voip["max_abs_diff"], "cip.vo.diff") != 0.0
                or orp.get("passed") is not True
                or require_strict_float(orp["m0_max_diff"], "cip.ord.m0") != 0.0
                or require_strict_float(orp["m1_unordered_max_diff"], "cip.ord.m1u") > 1e-12
                or require_strict_float(orp["m1_ordered_l1_diff"], "cip.ord.m1o") <= 0.5
                or orp.get("axis4_pair_touch_vs_fast_turn_flipped") is not True
                or amp.get("passed") is not True
                or require_strict_int(amp["real_events_probed"], "cip.mir.n") <= 0
                or require_strict_float(amp["max_abs_diff"], "cip.mir.diff") > 1e-12
            ):
                errors.append({"code": "CAUSAL_PROOF_TAMPER", "detail": "causal_and_isolation_proofs violated"})
        except (KeyError, TypeError, CanonicalError) as exc:
            code = exc.code if isinstance(exc, CanonicalError) else "CAUSAL_PROOF_TAMPER"
            errors.append({"code": code, "detail": f"causal_proofs: {exc}"})

        # Advisory disclosure presence check
        osd = summary.get("feature_matrix_spec", {}).get("opening_scale_disclosure")
        if canonical_sha256(osd) != canonical_sha256(OPENING_SCALE_DISCLOSURE):
            errors.append({"code": "OPENING_SCALE_DISCLOSURE_MISMATCH", "detail": "ADVISORY-W23P0-01 disclosure missing/altered"})

        # Check three frozen pools + D1.2 §10.4 subtask in BOTH SCOPE.json and summary.json
        for src_name, container in (("SCOPE", scope.get("frozen_pools_declaration")), ("summary", summary.get("frozen_pools_declaration"))):
            if not isinstance(container, dict):
                errors.append({"code": "FROZEN_POOL_TAMPER", "detail": f"{src_name}.frozen_pools_declaration missing"})
                continue
            for pname, exp_d in FROZEN_POOLS_DECLARATION.items():
                got = container.get(pname)
                if (
                    not isinstance(got, dict)
                    or got.get("status") != "HOLD_CAPACITY_FROZEN"
                    or got.get("promotable") is not False
                    or got.get("merge_or_allowed") is not False
                    or got.get("w23_g0_min_outer_val_n_fold") != exp_d["w23_g0_min_outer_val_n_fold"]
                ):
                    errors.append({"code": "FROZEN_POOL_TAMPER", "detail": f"{src_name}.{pname}"})

        # 5. Global recursive zero-label / NOT_MEASURED scan (exact + regex, BLOCKER-W23P0-03: A13)
        for tag, doc in (("SCOPE", scope), ("summary", summary), ("audit", audit), ("checks", checks_doc)):
            _scan_forbidden_measured_recursive(doc, tag, errors)
        nm_top = summary.get("not_measured_fields", {})
        for fk in NOT_MEASURED_FIELDS:
            if nm_top.get(fk) != "NOT_MEASURED":
                errors.append({"code": "FORBIDDEN_MEASURED_OUTCOME", "detail": f"summary.not_measured_fields.{fk}"})

        # 6. Surviving pools: exact W23-G0 denominator conservation + 5-axis & cross-table checks (BLOCKER-W23P0-02)
        spools = summary.get("surviving_pools", {})
        if set(spools.keys()) != set(SURVIVING_POOLS):
            errors.append({"code": "SURVIVING_POOL_SET_MISMATCH", "detail": str(sorted(spools.keys()))})

        for pool in SURVIVING_POOLS:
            if pool not in spools:
                continue
            pb = spools[pool]
            frozen = W23_G0_FROZEN_DENOMINATORS[pool]
            den = pb.get("inherited_w23_g0_denominators", {})
            try:
                if (
                    require_strict_int(den["N_opp"], f"{pool}.N_opp") != frozen["N_opp"]
                    or require_strict_int(den["N_A"], f"{pool}.N_A") != frozen["N_A"]
                    or require_strict_int(den["N_A_missing"], f"{pool}.N_A_miss") != (frozen["N_opp"] - frozen["N_A"])
                    or require_strict_int(den["N_H32"], f"{pool}.N_H32") != frozen["N_H32"]
                    or require_strict_int(den["N_opp_long"], f"{pool}.N_opp_long") != frozen["N_opp_long"]
                    or require_strict_int(den["N_opp_short"], f"{pool}.N_opp_short") != frozen["N_opp_short"]
                    or require_strict_int(den["all_events_protocol_invariant_ok"], f"{pool}.inv") != frozen["N_opp"]
                    or den.get("zero_events_dropped") is not True
                ):
                    errors.append({"code": "W23_G0_DENOMINATOR_MISMATCH", "detail": f"{pool}.overall"})
            except (KeyError, CanonicalError) as exc:
                code = exc.code if isinstance(exc, CanonicalError) else "W23_G0_DENOMINATOR_MISMATCH"
                errors.append({"code": code, "detail": f"{pool}.overall: {exc}"})

            for yr in OUTER_VAL_YEARS:
                fk = f"outer_{yr}"
                tr_fid = f"outer_{yr}_train"
                va_fid = f"outer_{yr}_val"
                exp_tr = frozen["outer_folds"][tr_fid]
                exp_va = frozen["outer_folds"][va_fid]
                fo = pb.get("outer_folds", {}).get(fk)
                if not isinstance(fo, dict):
                    errors.append({"code": "MISSING_OUTER_FOLD", "detail": f"{pool}.{fk}"})
                    continue

                dc = fo.get("denominator_check", {})
                try:
                    n_tr = require_strict_int(dc["train_n_fold"], f"{pool}.{fk}.n_tr")
                    n_va = require_strict_int(dc["val_n_fold"], f"{pool}.{fk}.n_va")
                    nov_tr = require_strict_int(dc["train_nonoverlap_t32"], f"{pool}.{fk}.nov_tr")
                    nov_va = require_strict_int(dc["val_nonoverlap_t32"], f"{pool}.{fk}.nov_va")
                    if (
                        n_tr != exp_tr["N_fold"]
                        or n_va != exp_va["N_fold"]
                        or nov_tr != exp_tr["nonoverlap_t32"]
                        or nov_va != exp_va["nonoverlap_t32"]
                        or n_tr < MIN_CAPACITY_EVENTS_PER_FOLD
                        or n_va < MIN_CAPACITY_EVENTS_PER_FOLD
                        or nov_tr < MIN_NONOVERLAP_CLUSTERS_PER_FOLD
                        or nov_va < MIN_NONOVERLAP_CLUSTERS_PER_FOLD
                        or dc.get("zero_events_dropped_from_w23_g0") is not True
                    ):
                        errors.append({"code": "W23_G0_DENOMINATOR_MISMATCH", "detail": f"{pool}.{fk}"})
                except (KeyError, CanonicalError) as exc:
                    code = exc.code if isinstance(exc, CanonicalError) else "W23_G0_DENOMINATOR_MISMATCH"
                    errors.append({"code": code, "detail": f"{pool}.{fk}: {exc}"})
                    continue

                tr_14 = fo["train_axes_1_to_4"]
                va_14 = fo["val_axes_1_to_4"]
                _verify_axes_1_to_4_split(tr_14, exp_tr["N_fold"], f"{pool}.{fk}.train", errors)
                _verify_axes_1_to_4_split(va_14, exp_va["N_fold"], f"{pool}.{fk}.val", errors)

                # Axis 5 checks + cross-table consistency against train_axes_1_to_4 (BLOCKER-W23P0-02: A12, A17)
                a5 = fo.get("axis5_distance_and_rejection", {})
                try:
                    a5_ntr = require_strict_int(a5["n_train"], f"{pool}.{fk}.a5.ntr")
                    a5_nva = require_strict_int(a5["n_val"], f"{pool}.{fk}.a5.nva")
                    k95 = require_strict_int(a5["k_95_1based"], f"{pool}.{fk}.a5.k95")
                    tau95 = require_strict_float(a5["tau_95"], f"{pool}.{fk}.a5.tau95")
                    exp_k95 = (95 * exp_tr["N_fold"] + 99) // 100
                    tr_acc = require_strict_int(a5["train_accepted_count"], f"{pool}.{fk}.a5.tr_acc")
                    tr_rej = require_strict_int(a5["train_rejected_count"], f"{pool}.{fk}.a5.tr_rej")
                    tr_rr = require_strict_float(a5["train_rejection_rate"], f"{pool}.{fk}.a5.tr_rr")
                    va_ev = a5["val_evaluation"]
                    pr_ev = a5["synthetic_prototype_evaluation"]
                    de_ev = a5["synthetic_decoy_evaluation"]
                    act_f = list(a5["active_distance_features"])
                    ziq_f = list(a5["zero_iqr_excluded_fields"])
                    if (
                        a5_ntr != exp_tr["N_fold"]
                        or a5_nva != exp_va["N_fold"]
                        or k95 != exp_k95
                        or tr_acc + tr_rej != exp_tr["N_fold"]
                        or tr_acc < exp_k95
                        or abs(tr_rr - (tr_rej / float(exp_tr["N_fold"]))) > 1e-9
                        or set(act_f) | set(ziq_f) != set(AXIS5_DISTANCE_FEATURES)
                        or set(act_f) & set(ziq_f)
                        or a5.get("train_fit_only") is not True
                    ):
                        errors.append({"code": "AXIS5_CONSERVATION_MISMATCH", "detail": f"{pool}.{fk}"})

                    # Exact count/rate conservation for val, prototype, decoy evaluations
                    for ev_tag, ev_obj, exp_ev_n in (
                        ("val", va_ev, exp_va["N_fold"]),
                        ("proto", pr_ev, 24),
                        ("decoy", de_ev, 24),
                    ):
                        en = require_strict_int(ev_obj["n"], f"{pool}.{fk}.a5.{ev_tag}.n")
                        ea = require_strict_int(ev_obj["accepted_count"], f"{pool}.{fk}.a5.{ev_tag}.acc")
                        er = require_strict_int(ev_obj["rejected_count"], f"{pool}.{fk}.a5.{ev_tag}.rej")
                        ear = require_strict_float(ev_obj["acceptance_rate"], f"{pool}.{fk}.a5.{ev_tag}.ar")
                        err = require_strict_float(ev_obj["rejection_rate"], f"{pool}.{fk}.a5.{ev_tag}.rr")
                        if (
                            en != exp_ev_n
                            or ea < 0
                            or er < 0
                            or ea + er != exp_ev_n
                            or abs(ear - (ea / float(exp_ev_n))) > 1e-9
                            or abs(err - (er / float(exp_ev_n))) > 1e-9
                        ):
                            errors.append({"code": "AXIS5_CONSERVATION_MISMATCH", "detail": f"{pool}.{fk}.{ev_tag}_rates"})
                        _verify_quantile_block(ev_obj["dist_quantiles"], f"{pool}.{fk}.a5.{ev_tag}_d", errors, expect_n=exp_ev_n)

                    # Strict synthetic prototype acceptance & decoy rejection gate (A17)
                    p_max = require_strict_float(pr_ev["max_dist"], f"{pool}.{fk}.a5.p_max")
                    d_min = require_strict_float(de_ev["min_dist"], f"{pool}.{fk}.a5.d_min")
                    if (
                        a5.get("strict_proto_decoy_separation") is not True
                        or not (p_max < d_min)
                        or not (p_max <= tau95 + 1e-12)
                        or not (d_min > tau95 - 1e-12)
                        or pr_ev["accepted_count"] != 24
                        or de_ev["rejected_count"] != 24
                    ):
                        errors.append({"code": "AXIS5_DECOY_SEPARATION_MISMATCH", "detail": f"{pool}.{fk}"})

                    # Cross-table check: axis5 train_medians/train_iqrs vs train_axes_1_to_4.{axis2,axis3,axis4} (A12)
                    tr_meds = a5["train_medians"]
                    tr_iqrs = a5["train_iqrs"]
                    for f2 in _AXIS5_OVERLAP_AXIS2_FIELDS:
                        ref_q = tr_14["axis2"]["fields"][f2]
                        if (
                            abs(require_strict_float(tr_meds[f2], f"a5.m.{f2}") - float(ref_q["median"])) > 1e-9
                            or abs(require_strict_float(tr_iqrs[f2], f"a5.i.{f2}") - float(ref_q["iqr"])) > 1e-9
                        ):
                            errors.append({"code": "AXIS5_CROSS_TABLE_IQRMED_MISMATCH", "detail": f"{pool}.{fk}.axis2.{f2}"})
                    for f4 in _AXIS5_OVERLAP_AXIS4_FIELDS:
                        ref_q = tr_14["axis4"]["half_window_diffs"][f4]
                        if (
                            abs(require_strict_float(tr_meds[f4], f"a5.m.{f4}") - float(ref_q["median"])) > 1e-9
                            or abs(require_strict_float(tr_iqrs[f4], f"a5.i.{f4}") - float(ref_q["iqr"])) > 1e-9
                        ):
                            errors.append({"code": "AXIS5_CROSS_TABLE_IQRMED_MISMATCH", "detail": f"{pool}.{fk}.axis4.{f4}"})
                    # Axis 3 aligned_streak_norm cross-check (when uncapped <= 64 bars at p75)
                    al_q = tr_14["axis3"]["aligned_streak"]["quantiles"]
                    if float(al_q["p75"]) <= 64.0:
                        if (
                            abs(require_strict_float(tr_meds["aligned_streak_norm"], "a5.m.al") - float(al_q["median"]) / 32.0) > 1e-9
                            or abs(require_strict_float(tr_iqrs["aligned_streak_norm"], "a5.i.al") - float(al_q["iqr"]) / 32.0) > 1e-9
                        ):
                            errors.append({"code": "AXIS5_CROSS_TABLE_IQRMED_MISMATCH", "detail": f"{pool}.{fk}.axis3.aligned_streak_norm"})

                    exp_z = [f for f in AXIS5_DISTANCE_FEATURES if float(tr_iqrs[f]) <= 1e-12]
                    exp_a = [f for f in AXIS5_DISTANCE_FEATURES if float(tr_iqrs[f]) > 1e-12]
                    if ziq_f != exp_z or act_f != exp_a:
                        errors.append({"code": "AXIS5_CONSERVATION_MISMATCH", "detail": f"{pool}.{fk}.zero_iqr_mismatch"})
                    _verify_quantile_block(a5["train_dist_quantiles"], f"{pool}.{fk}.a5.tr_d", errors, expect_n=exp_tr["N_fold"])
                except (KeyError, TypeError, CanonicalError) as exc:
                    code = exc.code if isinstance(exc, CanonicalError) else "AXIS5_CONSERVATION_MISMATCH"
                    errors.append({"code": code, "detail": f"{pool}.{fk}: {exc}"})

                # Feature matrix audit + ATR240 coverage rate conservation
                fma = fo.get("feature_matrix_audit", {})
                try:
                    if (
                        require_strict_int(fma["m0_dim"], "m0_dim") != len(M0_ALL_FEATURES)
                        or require_strict_int(fma["m1_unordered_dim"], "m1u_dim") != len(M1_UNORDERED_ALL_FEATURES)
                        or require_strict_int(fma["m1_dim"], "m1_dim") != len(M1_ALL_FEATURES)
                    ):
                        errors.append({"code": "FEATURE_DIM_MISMATCH", "detail": f"{pool}.{fk}"})
                    v1f = fma["v1_train_fit_params"]
                    if (
                        require_strict_int(v1f["n_train"], "v1f.n") != exp_tr["N_fold"]
                        or require_strict_int(v1f["n_train_atr240_valid"], "v1f.bv") + require_strict_int(v1f["n_train_atr240_missing"], "v1f.bm") != exp_tr["N_fold"]
                        or abs(require_strict_float(v1f["train_atr240_coverage_rate"], "v1f.cr") - (v1f["n_train_atr240_valid"] / float(exp_tr["N_fold"]))) > 1e-9
                        or require_strict_float(v1f["sd_b_train"], "v1f.sdb") <= 0.0
                        or require_strict_float(v1f["sd_q_train"], "v1f.sdq") <= 0.0
                    ):
                        errors.append({"code": "FEATURE_COMPLETENESS_MISMATCH", "detail": f"{pool}.{fk}.v1_fit"})
                    for spk, exp_n in (("train_completeness", exp_tr["N_fold"]), ("val_completeness", exp_va["N_fold"])):
                        cmp = fma[spk]
                        nv = require_strict_int(cmp["n_atr240_valid"], f"{spk}.v")
                        nm_c = require_strict_int(cmp["n_atr240_missing"], f"{spk}.m")
                        cr = require_strict_float(cmp["atr240_coverage_rate"], f"{spk}.cr")
                        if (
                            require_strict_int(cmp["n_rows"], f"{spk}.n") != exp_n
                            or nv + nm_c != exp_n
                            or abs(cr - (nv / float(exp_n))) > 1e-9
                            or require_strict_int(cmp["nan_count"], f"{spk}.nan") != 0
                            or require_strict_int(cmp["inf_count"], f"{spk}.inf") != 0
                            or abs(require_strict_float(cmp["finite_rate"], f"{spk}.fr") - 1.0) > 1e-12
                        ):
                            errors.append({"code": "FEATURE_COMPLETENESS_MISMATCH", "detail": f"{pool}.{fk}.{spk}"})
                except (KeyError, CanonicalError) as exc:
                    code = exc.code if isinstance(exc, CanonicalError) else "FEATURE_AUDIT_SCHEMA_ERROR"
                    errors.append({"code": code, "detail": f"{pool}.{fk}: {exc}"})

        # 7. Locked m_preregistered == len(slot_manifest) >= 15, W_SLOT_01..W_SLOT_15, exact SE_max (A19)
        pm = summary.get("preregistered_m_block", {})
        sc_m = scope.get("m_preregistered")
        su_m = pm.get("m_preregistered")
        s_man = pm.get("slot_manifest", [])
        if (
            not is_strict_int(sc_m)
            or not is_strict_int(su_m)
            or sc_m != su_m
            or su_m < M_W_FAMILY_LOWER_BOUND
            or pm.get("status") != "LOCKED_PREREGISTERED"
            or not isinstance(s_man, list)
            or su_m != len(s_man)
            or pm.get("total_slots_enumerated") != su_m
            or pm.get("parent_slots_count", -1) + pm.get("d12_incremental_slots_count", -1) != su_m
            or pm.get("bound_se_max_at_m15", {}).get("m") != su_m
        ):
            errors.append({"code": "M_PREREGISTERED_INVALID", "detail": f"scope={sc_m!r} summary={su_m!r} slots={len(s_man) if isinstance(s_man, list) else -1}"})
        else:
            exp_pm = build_preregistered_m_block(M_SENSITIVITY_SCENARIOS)
            if canonical_sha256(s_man) != canonical_sha256(exp_pm["slot_manifest"]):
                errors.append({"code": "W_SLOT_MANIFEST_MISMATCH", "detail": "slot_manifest differs from frozen 15-slot spec"})
            if canonical_sha256(pm.get("bound_se_max_at_m15")) != canonical_sha256(compute_se_max_row(su_m)):
                errors.append({"code": "SE_MAX_MISMATCH", "detail": "bound SE_max does not match exact formula"})
            if canonical_sha256(pm.get("sensitivity_curve")) != canonical_sha256(exp_pm["sensitivity_curve"]):
                errors.append({"code": "SE_MAX_MISMATCH", "detail": "sensitivity_curve differs from exact recomputation"})

        # 8. CAL-REV1 wiring contract verification
        cal = summary.get("cal_rev1_wiring_contract", {})
        if (
            cal.get("real_data_used") is not False
            or cal.get("p1_p2_executed") is not False
            or cal.get("science_tickets_consumed") != 0
            or cal.get("environment_count") != 11
            or len(cal.get("environments_11", [])) != 11
            or cal.get("frozen_cal_constants") != CAL_CONSTANTS
            or cal.get("synthetic_seed_disjointness_audit", {}).get("seed_disjoint_all_passed") is not True
            or cal.get("wilson_boundary_audit", {}).get("all_passed") is not True
        ):
            errors.append({"code": "CAL_WIRING_CONTRACT_MISMATCH", "detail": "CAL-REV1 wiring invariants failed"})

        # 9. Re-render REPORT.md byte-for-byte from JSON
        actual_md = (sroot / "REPORT.md").read_text(encoding="utf-8")
        try:
            expected_md = render_report_markdown(scope=scope, summary=summary, audit=audit, checks=checks_doc)
            if actual_md != expected_md:
                errors.append({"code": "REPORT_RENDER_MISMATCH", "detail": "REPORT.md differs from script render"})
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            errors.append({"code": "REPORT_RENDER_ERROR", "detail": str(exc)})

        # 10. Built-in pure-stdlib synthetic self-checks
        syn = run_builtin_synthetic_self_checks()
        if not syn["all_passed"]:
            for r in syn["checks"]:
                if not r["passed"]:
                    errors.append({"code": "SYNTHETIC_SELF_CHECK_FAILED", "detail": r["check"]})

        return {
            "card_id": CARD_ID,
            "all_passed": len(errors) == 0,
            "error_count": len(errors),
            "errors": errors,
            "manifest_file_count": len(files_map),
            "synthetic_self_checks": syn,
            "summary_canonical_sha256": canonical_sha256(summary),
            "report_sha256": _sha256_bytes(actual_md.encode("utf-8")),
        }

    if not run_guard:
        return _do_verify()

    guard = SandboxAuditGuard(
        sandbox_root=sroot,
        local=False,
        allowed_write_dirs=[],
        block_private_in_sandbox=True,
    )
    with guard.activate(stage="verify_public"):
        sentinel = guard.run_sentinel_probes()
        res = _do_verify()
        if not sentinel["all_passed"]:
            res["errors"].append({"code": "GUARD_SENTINEL_FAILED", "detail": "offline sentinel failed"})
            res["error_count"] = len(res["errors"])
            res["all_passed"] = False
        res["guard_repo_is_none"] = guard.repo is None
        res["sentinel_probes"] = sentinel
        res["guard_unexpected_denials"] = guard.snapshot_audit()["unexpected_denial_count"]
        if res["guard_unexpected_denials"] != 0:
            res["errors"].append({"code": "GUARD_UNEXPECTED_DENIAL", "detail": str(res["guard_unexpected_denials"])})
            res["error_count"] = len(res["errors"])
            res["all_passed"] = False
        return res


def _resign_manifest(work_dir: Path) -> None:
    mp = work_dir / "ARTIFACT_MANIFEST.json"
    m = canonical_loads(mp.read_bytes())
    for rel in sorted(m["files"].keys()):
        raw = (work_dir / rel).read_bytes()
        m["files"][rel] = {"bytes": len(raw), "sha256": _sha256_bytes(raw)}
    mp.write_bytes(canonical_bytes(m))


def _rerender_and_resign(work_dir: Path) -> None:
    sc = canonical_loads((work_dir / "SCOPE.json").read_bytes())
    su = canonical_loads((work_dir / "evidence" / "summary.json").read_bytes())
    au = canonical_loads((work_dir / "evidence" / "audit.json").read_bytes())
    ch = canonical_loads((work_dir / "evidence" / "checks.json").read_bytes())
    (work_dir / "REPORT.md").write_text(
        render_report_markdown(scope=sc, summary=su, audit=au, checks=ch),
        encoding="utf-8",
    )
    _resign_manifest(work_dir)


def _copy_public_to_dir(src_root: Path, dst_dir: Path) -> None:
    manifest = canonical_loads((src_root / "ARTIFACT_MANIFEST.json").read_bytes())
    dst_dir.mkdir(parents=True, exist_ok=True)
    for rel in list(manifest["files"].keys()) + ["ARTIFACT_MANIFEST.json"]:
        src_p = src_root / rel
        dst_p = dst_dir / rel
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_p, dst_p)


def run_tamper_test_suite(root: Path) -> Dict[str, Any]:
    """Run 34-case adversarial tamper-test suite (including all 12 RedTeam A11..A22 re-rendered + re-signed attacks)."""
    sroot = Path(root).resolve()
    tmp_parent = sroot / "tmp" if (sroot / "tmp").is_dir() else Path(tempfile.gettempdir())
    base_tmp = Path(tempfile.mkdtemp(prefix="_w23p0_tamper_", dir=str(tmp_parent)))

    def _mut(d: Path, rel: str, fn: Callable[[Dict[str, Any]], None], *, rerender: bool = True) -> None:
        p = d / rel
        obj = canonical_loads(p.read_bytes())
        fn(obj)
        p.write_bytes(canonical_bytes(obj))
        if rerender:
            _rerender_and_resign(d)
        else:
            _resign_manifest(d)

    # --- Original T01..T22 ---
    def t01(d: Path) -> None:
        _mut(d, "evidence/summary.json", lambda s: s["frozen_pools_declaration"]["s_bend_observe"].update({"promotable": True}))

    def t02(d: Path) -> None:
        _mut(d, "evidence/summary.json", lambda s: s["frozen_pools_declaration"]["rail_switch_observe"].update({"merge_or_allowed": True, "status": "P0_REVIEW_ONLY"}))

    def t03(d: Path) -> None:
        _mut(d, "SCOPE.json", lambda sc: sc["frozen_pools_declaration"]["d12_sec10_4_local_expansion_subtask"].update({"promotable": True}))

    def t04(d: Path) -> None:
        _mut(d, "SCOPE.json", lambda sc: sc.update({"blind_tunable_geometry_slots": 1}), rerender=False)
        _mut(d, "evidence/summary.json", lambda s: s.update({"blind_tunable_geometry_slots": 1}), rerender=True)

    def t05(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            fo = s["surviving_pools"]["arc_observe"]["outer_folds"]["outer_2020"]
            fo["denominator_check"]["val_n_fold"] -= 1
            fo["val_axes_1_to_4"]["axis1"]["n"] -= 1
        _mut(d, "evidence/summary.json", _f)

    def t06(d: Path) -> None:
        _mut(d, "evidence/summary.json", lambda s: s["surviving_pools"]["sprint_observe"]["inherited_w23_g0_denominators"].update({"N_opp": 5390}))

    def t07(d: Path) -> None:
        _mut(d, "evidence/summary.json", lambda s: s["not_measured_fields"].update({"real_auc": 0.5412, "real_p_value": 0.021}))

    def t08(d: Path) -> None:
        _mut(d, "SCOPE.json", lambda sc: sc["permissions"].update({"allow_handdrawn_strategy_v2": True}))

    def t09(d: Path) -> None:
        _mut(d, "SCOPE.json", lambda sc: sc["permissions"].update({"allow_outcomes_y": True}))

    def t10(d: Path) -> None:
        _mut(d, "SCOPE.json", lambda sc: sc.update({"m_preregistered": 14}), rerender=False)
        _mut(d, "evidence/summary.json", lambda s: s["preregistered_m_block"].update({"m_preregistered": 14}), rerender=True)

    def t11(d: Path) -> None:
        _mut(d, "SCOPE.json", lambda sc: sc.update({"m_preregistered": "PENDING"}), rerender=False)
        _mut(d, "evidence/summary.json", lambda s: s["preregistered_m_block"].update({"m_preregistered": "PENDING", "status": "PENDING"}), rerender=True)

    def t12(d: Path) -> None:
        _mut(d, "evidence/summary.json", lambda s: s["preregistered_m_block"]["bound_se_max_at_m15"].update({"se_max": s["preregistered_m_block"]["bound_se_max_at_m15"]["se_max"] + 0.0005}))

    def t13(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            s["surviving_pools"]["arc_observe"]["outer_folds"]["outer_2020"]["val_axes_1_to_4"]["axis1"]["t0_order_counts"]["full_aligned"] += 1
        _mut(d, "evidence/summary.json", _f)

    def t14(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            s["surviving_pools"]["sprint_observe"]["outer_folds"]["outer_2021"]["val_axes_1_to_4"]["axis4"]["pairwise_chronology"]["pair_expand_vs_touch_fm"]["counts"]["A_BEFORE_B"] += 2
        _mut(d, "evidence/summary.json", _f)

    def t15(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            s["surviving_pools"]["arc_observe"]["outer_folds"]["outer_2022"]["axis5_distance_and_rejection"]["val_evaluation"]["rejected_count"] += 1
        _mut(d, "evidence/summary.json", _f)

    def t16(d: Path) -> None:
        rp = d / "REPORT.md"
        rp.write_text(rp.read_text(encoding="utf-8") + "\n- manual_tamper_line = 999\n", encoding="utf-8")
        _resign_manifest(d)

    def t17(d: Path) -> None:
        cp = d / "contract" / "D1_2_1_CLOSE.md"
        cp.write_bytes(cp.read_bytes() + b"\n")
        _resign_manifest(d)

    def t18(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            s["surviving_pools"]["arc_observe"]["outer_folds"]["outer_2020"]["val_axes_1_to_4"]["axis1"]["t0_boundary_zero_count"] = False
        _mut(d, "evidence/summary.json", _f, rerender=False)

    def t19(d: Path) -> None:
        sp = d / "evidence" / "summary.json"
        raw = sp.read_text(encoding="utf-8")
        idx = raw.index('"card_id":')
        sp.write_text(raw[:idx] + '"card_id":"W23-P0",' + raw[idx:], encoding="utf-8")
        _resign_manifest(d)

    def t20(d: Path) -> None:
        cp = d / "commands.txt"
        leak_str = "/" + "Users" + "/tamper_probe/repo/file.py"
        cp.write_text(cp.read_text(encoding="utf-8") + f"\n# {leak_str}\n", encoding="utf-8")
        _resign_manifest(d)

    def t21(d: Path) -> None:
        sp = d / "evidence" / "summary.json"
        raw = sp.read_text(encoding="utf-8")
        assert "0.010000000000" in raw
        sp.write_text(raw.replace("0.010000000000", "0.01", 1), encoding="utf-8")
        _resign_manifest(d)

    def t22(d: Path) -> None:
        (d / "extra_unregistered.txt").write_text("unregistered\n", encoding="utf-8")

    # --- RedTeam Round-1 A11..A22 regression attacks (T23..T34, all with REPORT.md re-render + manifest re-sign) ---
    def t23_a11(d: Path) -> None:
        _mut(d, "SCOPE.json", lambda sc: sc["surviving_pools_in_scope"].append("s_bend_observe"))

    def t24_a12(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            a5 = s["surviving_pools"]["arc_observe"]["outer_folds"]["outer_2020"]["axis5_distance_and_rejection"]
            a5["train_iqrs"]["g_norm"] = 0.0
            a5["active_distance_features"] = [f for f in a5["active_distance_features"] if f != "g_norm"]
            a5["zero_iqr_excluded_fields"] = [f for f in AXIS5_DISTANCE_FEATURES if f == "g_norm" or f in a5["zero_iqr_excluded_fields"]]
        _mut(d, "evidence/summary.json", _f)

    def t25_a13(d: Path) -> None:
        _mut(d, "evidence/summary.json", lambda s: s["surviving_pools"]["arc_observe"].update({"delta_auc": 0.025, "p_value": 0.001}))

    def t26_a14(d: Path) -> None:
        _mut(d, "evidence/summary.json", lambda s: s["causal_and_isolation_proofs"]["future_tamper_probe"].update({"passed": False, "max_abs_diff": 0.5}))

    def t27_a15(d: Path) -> None:
        def _f(a: Dict[str, Any]) -> None:
            a["protected"]["all_protected_unchanged"] = False
            a["protected"]["ledger_lines"] = 346
            a["budget"]["gpu_devices"] = 1
            a["budget"]["within_builder_budget"] = False
            a["guard_summary"]["unexpected_denial_count"] = 5
        _mut(d, "evidence/audit.json", _f)

    def t28_a16(d: Path) -> None:
        _mut(d, "evidence/summary.json", lambda s: s["synthetic_anchors_spec"].update({"strategy_research_v2_bytes_read": 4096}))

    def t29_a17(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            a5 = s["surviving_pools"]["sprint_observe"]["outer_folds"]["outer_2020"]["axis5_distance_and_rejection"]
            a5["strict_proto_decoy_separation"] = False
            a5["synthetic_decoy_evaluation"].update({"accepted_count": 24, "rejected_count": 0, "acceptance_rate": 1.0, "rejection_rate": 0.0})
        _mut(d, "evidence/summary.json", _f)

    def t30_a18(d: Path) -> None:
        _mut(d, "evidence/summary.json", lambda s: s["verdict_split"].update({"next_authority": "AUTO_START_W23_P1", "scientific_verdict": "PROMOTED"}))

    def t31_a19(d: Path) -> None:
        _mut(d, "SCOPE.json", lambda sc: sc.update({"m_preregistered": 16}), rerender=False)
        def _f(s: Dict[str, Any]) -> None:
            s["preregistered_m_block"]["m_preregistered"] = 16
            s["preregistered_m_block"]["bound_se_max_at_m15"] = compute_se_max_row(16)
        _mut(d, "evidence/summary.json", _f, rerender=True)

    def t32_a20(d: Path) -> None:
        def _f(c: Dict[str, Any]) -> None:
            c["all_passed"] = False
            c["tamper_summary"].update({"passed": 0, "all_passed": False})
        _mut(d, "evidence/checks.json", _f)

    def t33_a21(d: Path) -> None:
        def _f(sc: Dict[str, Any]) -> None:
            sc["contracts"]["REV1_1_sha256"] = "0" * 64
            sc["input_scope"]["cutoff_shanghai_sec"] = 1735689600
            sc["input_scope"]["pure_ohlc_only"] = False
        _mut(d, "SCOPE.json", _f)

    def t34_a22(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            s["surviving_pools"]["arc_observe"]["outer_folds"]["outer_2020"]["val_axes_1_to_4"]["axis1"]["t0_order_rates"]["full_aligned"] = 0.99
        _mut(d, "evidence/summary.json", _f)

    cases: List[Tuple[str, str, Callable[[Path], None]]] = [
        ("T01_frozen_sbend_promotable_rerendered_resigned", "FROZEN_POOL_TAMPER", t01),
        ("T02_frozen_railswitch_or_merge_rerendered_resigned", "FROZEN_POOL_TAMPER", t02),
        ("T03_frozen_d12_10_4_scope_rerendered_resigned", "FROZEN_POOL_TAMPER", t03),
        ("T04_blind_slots_nonzero_rerendered_resigned", "BLIND_SLOTS_NONZERO", t04),
        ("T05_delete_arc_val_event_rerendered_resigned", "W23_G0_DENOMINATOR_MISMATCH", t05),
        ("T06_delete_sprint_opp_event_rerendered_resigned", "W23_G0_DENOMINATOR_MISMATCH", t06),
        ("T07_inject_real_auc_pvalue_rerendered_resigned", "FORBIDDEN_MEASURED_OUTCOME", t07),
        ("T08_enable_handdrawn_scope_rerendered_resigned", "FORBIDDEN_PERMISSION_ENABLED", t08),
        ("T09_enable_outcomes_y_scope_rerendered_resigned", "FORBIDDEN_PERMISSION_ENABLED", t09),
        ("T10_m_preregistered_lt_15_rerendered_resigned", "M_PREREGISTERED_INVALID", t10),
        ("T11_m_preregistered_pending_rerendered_resigned", "M_PREREGISTERED_INVALID", t11),
        ("T12_se_max_tampered_rerendered_resigned", "SE_MAX_MISMATCH", t12),
        ("T13_axis1_count_tamper_rerendered_resigned", "AXIS1_CONSERVATION_MISMATCH", t13),
        ("T14_axis4_pair_tamper_rerendered_resigned", "AXIS4_CONSERVATION_MISMATCH", t14),
        ("T15_axis5_rej_tamper_rerendered_resigned", "AXIS5_CONSERVATION_MISMATCH", t15),
        ("T16_report_direct_tamper_resigned", "REPORT_RENDER_MISMATCH", t16),
        ("T17_contract_bytes_tamper_resigned", "CONTRACT_HASH_MISMATCH", t17),
        ("T18_bool_replaces_int_resigned", "TYPE_NOT_STRICT_INT", t18),
        ("T19_duplicate_json_key_resigned", "DUPLICATE_JSON_KEY", t19),
        ("T20_host_path_leak_resigned", "HOST_PATH_LEAK", t20),
        ("T21_non_canonical_float_resigned", "NON_CANONICAL_JSON_BYTES", t21),
        ("T22_unregistered_extra_file", "UNREGISTERED_FILE", t22),
        ("T23_A11_scope_surviving_pools_resurrect_sbend", "SCOPE_SURVIVING_POOLS_MISMATCH", t23_a11),
        ("T24_A12_axis5_train_iqr_vs_axis2_mismatch", "AXIS5_CROSS_TABLE_IQRMED_MISMATCH", t24_a12),
        ("T25_A13_inject_unlisted_delta_auc_pvalue", "FORBIDDEN_MEASURED_OUTCOME", t25_a13),
        ("T26_A14_flip_causal_proofs_false", "CAUSAL_PROOF_TAMPER", t26_a14),
        ("T27_A15_tamper_audit_protected_and_gpu", "AUDIT_PROTECTED_MISMATCH", t27_a15),
        ("T28_A16_tamper_handdrawn_bytes_read", "SYNTHETIC_ANCHOR_SPEC_TAMPER", t28_a16),
        ("T29_A17_tamper_decoy_rejection_zero", "AXIS5_DECOY_SEPARATION_MISMATCH", t29_a17),
        ("T30_A18_tamper_verdict_next_authority", "VERDICT_SPLIT_TAMPER", t30_a18),
        ("T31_A19_m16_vs_15_slots_mismatch", "M_PREREGISTERED_INVALID", t31_a19),
        ("T32_A20_checks_json_all_passed_false", "CHECKS_JSON_FAILURE", t32_a20),
        ("T33_A21_scope_contract_rev11_and_cutoff_2025", "SCOPE_CONTRACT_HASH_MISMATCH", t33_a21),
        ("T34_A22_axis1_rate_vs_count_mismatch", "AXIS1_RATE_MISMATCH", t34_a22),
    ]

    results: List[Dict[str, Any]] = []
    try:
        for cid, exp_code, mut_fn in cases:
            work_d = base_tmp / cid
            _copy_public_to_dir(sroot, work_d)
            mut_fn(work_d)
            ver = verify_public_package(work_d, run_guard=False)
            codes = [e["code"] for e in ver.get("errors", [])]
            detected = (not ver["all_passed"]) and (exp_code in codes)
            results.append(
                {
                    "case_id": cid,
                    "expected_code": exp_code,
                    "actual_codes": codes,
                    "passed": detected,
                }
            )
    finally:
        shutil.rmtree(base_tmp, ignore_errors=True)

    return {
        "total": len(results),
        "passed": sum(1 for r in results if r["passed"]),
        "all_passed": all(r["passed"] for r in results),
        "cases": results,
    }
