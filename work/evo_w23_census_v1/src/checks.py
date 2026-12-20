"""Pure-stdlib offline verifier and tamper-test suite for W23-G0 (`verify.py --public` / `--tamper-test`).

Zero third-party dependencies. Runs identically in shallow `/tmp/<dir>` and nested `/tmp/<a>/<b>`
offline directories with `SandboxAuditGuard(local=False)` (`self.repo = None`).
"""

from __future__ import annotations

import hashlib
import io
import math
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .binding import (
    ALL_EVENT_TYPES,
    ANTIGRAVITY_REL,
    ANTIGRAVITY_SHA256,
    CARD_ID,
    CLOSE_REL,
    CLOSE_SHA256,
    D10_SYMBOLS,
    D_CUTOFF_SHANGHAI_SEC,
    EVENT_TYPE_TO_FAMILY,
    FAMILIES,
    FORBIDDEN_UNISSUED_NAMES,
    G1_ALPHA,
    G1_DELTA,
    G1_POWER,
    LOCAL_ONLY_NAMES,
    M_LOWER_BOUND,
    M_SCENARIOS,
    MIN_CAPACITY_EVENTS_PER_FOLD,
    MIN_CLASS_EVENTS,
    NOT_MEASURED_FIELDS,
    OUTER_VAL_YEARS,
    PRIMARY_CAPACITY_POOLS,
    PUBLIC_EXACT_FILES,
    SYNTHETIC_BASE_RATES,
    YEAR_START_SHANGHAI,
    YEARS,
)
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
    additive_mirror_ohlc_int,
    compute_exact_indicators,
    compute_prior_year_sprint_thresholds,
    naive_reference_ma_and_atr,
    scale_ohlc_series_exact,
)
from .folds import build_fold_mappings_for_events, compute_nonoverlap_t32
from .guard import SandboxAuditGuard
from .render_report import render_report_markdown
from .summary import (
    OBSERVE_POOLS_4,
    REQUIRED_OUTER_FOLD_IDS,
    compute_g1_power_planning_curve,
    compute_synthetic_base_rate_block,
)
from .w23_fsm import (
    extract_r10_endpoints_for_segment,
    run_arc_synthetic,
    run_rail_switch_synthetic,
    run_s_bend_synthetic,
    run_segment_w23,
    run_sprint_synthetic,
)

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


def _verify_funnel_node(node: Dict[str, Any], label: str, errors: List[Dict[str, str]], *, has_fold: bool) -> None:
    try:
        b = node["bars"]
        e = node["endpoints"]
        nb = require_strict_int(b["N_bars"], f"{label}.bars.N_bars")
        npb = require_strict_int(b["N_prefix"], f"{label}.bars.N_prefix")
        nob = require_strict_int(b["N_opp"], f"{label}.bars.N_opp")
        nab = require_strict_int(b["N_A"], f"{label}.bars.N_A")
        nhb = require_strict_int(b["N_H32"], f"{label}.bars.N_H32")

        ne = require_strict_int(e["N_endpoints_active"], f"{label}.ep.N_endpoints_active")
        npe = require_strict_int(e["N_prefix"], f"{label}.ep.N_prefix")
        noe = require_strict_int(e["N_opp"], f"{label}.ep.N_opp")
        nol = require_strict_int(e["N_opp_long"], f"{label}.ep.N_opp_long")
        nos = require_strict_int(e["N_opp_short"], f"{label}.ep.N_opp_short")
        nae = require_strict_int(e["N_A"], f"{label}.ep.N_A")
        nhe = require_strict_int(e["N_H32"], f"{label}.ep.N_H32")

        if ne != 2 * nb:
            errors.append({"code": "FUNNEL_2X_ENDPOINT_MISMATCH", "detail": f"{label}: {ne} != 2*{nb}"})
        if nol + nos != noe:
            errors.append({"code": "FUNNEL_SIDE_SUM_MISMATCH", "detail": f"{label}: {nol}+{nos} != {noe}"})

        def _sum_rej(d: Dict[str, Any], tag: str) -> int:
            tot = 0
            for rk, rv in d.items():
                v = require_strict_int(rv, f"{tag}.{rk}")
                if v < 0:
                    errors.append({"code": "NEGATIVE_REJECT_COUNT", "detail": f"{tag}.{rk}={v}"})
                tot += v
            return tot

        if nb != npb + _sum_rej(b["rejects_bars_to_prefix"], f"{label}.b.b2p"):
            errors.append({"code": "FUNNEL_CONSERVATION_MISMATCH", "detail": f"{label}.bars.b2p"})
        if npb != nob + _sum_rej(b["rejects_prefix_to_opp"], f"{label}.b.p2o"):
            errors.append({"code": "FUNNEL_CONSERVATION_MISMATCH", "detail": f"{label}.bars.p2o"})
        if nob != nab + _sum_rej(b["rejects_opp_to_A"], f"{label}.b.o2a"):
            errors.append({"code": "FUNNEL_CONSERVATION_MISMATCH", "detail": f"{label}.bars.o2a"})
        if nab != nhb + _sum_rej(b["rejects_A_to_H32"], f"{label}.b.a2h"):
            errors.append({"code": "FUNNEL_CONSERVATION_MISMATCH", "detail": f"{label}.bars.a2h"})

        if ne != npe + _sum_rej(e["rejects_active_to_prefix"], f"{label}.e.a2p"):
            errors.append({"code": "FUNNEL_CONSERVATION_MISMATCH", "detail": f"{label}.ep.a2p"})
        if npe != noe + _sum_rej(e["rejects_prefix_to_opp"], f"{label}.e.p2o"):
            errors.append({"code": "FUNNEL_CONSERVATION_MISMATCH", "detail": f"{label}.ep.p2o"})
        if noe != nae + _sum_rej(e["rejects_opp_to_A"], f"{label}.e.o2a"):
            errors.append({"code": "FUNNEL_CONSERVATION_MISMATCH", "detail": f"{label}.ep.o2a"})
        if nae != nhe + _sum_rej(e["rejects_A_to_H32"], f"{label}.e.a2h"):
            errors.append({"code": "FUNNEL_CONSERVATION_MISMATCH", "detail": f"{label}.ep.a2h"})

        if has_fold:
            nfb = require_strict_int(b["N_fold"], f"{label}.bars.N_fold")
            nfe = require_strict_int(e["N_fold"], f"{label}.ep.N_fold")
            if nhb != nfb + _sum_rej(b["rejects_H32_to_fold"], f"{label}.b.h2f"):
                errors.append({"code": "FUNNEL_CONSERVATION_MISMATCH", "detail": f"{label}.bars.h2f"})
            if nhe != nfe + _sum_rej(e["rejects_H32_to_fold"], f"{label}.e.h2f"):
                errors.append({"code": "FUNNEL_CONSERVATION_MISMATCH", "detail": f"{label}.ep.h2f"})
    except (KeyError, TypeError, CanonicalError) as exc:
        code = exc.code if isinstance(exc, CanonicalError) else "FUNNEL_SCHEMA_ERROR"
        errors.append({"code": code, "detail": f"{label}: {exc}"})


def run_builtin_synthetic_self_checks() -> Dict[str, Any]:
    """Run deterministic pure-stdlib synthetic checks inside verify.py --public."""
    results: List[Dict[str, Any]] = []

    def _chk(name: str, ok: bool, detail: str = "") -> None:
        results.append({"check": name, "passed": bool(ok), "detail": detail})

    # 1. Exact OHLC -> MA10/20/35 + ATR60 parity against naive direct formula
    n_syn = 160
    c_f = [round(1000.0 + 30.0 * math.sin(i / 6.0) + 12.0 * math.cos(i / 13.0), 2) for i in range(n_syn)]
    o_f = [c_f[i - 1] if i > 0 else c_f[0] for i in range(n_syn)]
    h_f = [round(max(o_f[i], c_f[i]) + 4.5, 2) for i in range(n_syn)]
    l_f = [round(min(o_f[i], c_f[i]) - 3.5, 2) for i in range(n_syn)]
    oi, hi, li, ci, _ = scale_ohlc_series_exact(o_f, h_f, l_f, c_f)
    inds = compute_exact_indicators(oi, hi, li, ci)
    ref = naive_reference_ma_and_atr(o_f, h_f, l_f, c_f)
    max_g_err = 0.0
    max_h_err = 0.0
    max_a_err = 0.0
    for i in range(n_syn):
        if inds.g20_raw[i] is not None:
            g_exact = inds.g20_raw[i] / (20.0 * 10000.0)
            g_ref = ref["MA10"][i] - ref["MA20"][i]  # type: ignore[operator]
            max_g_err = max(max_g_err, abs(g_exact - g_ref))
        if inds.h140_raw[i] is not None:
            h_exact = inds.h140_raw[i] / (140.0 * 10000.0)
            h_ref = ref["MA20"][i] - ref["MA35"][i]  # type: ignore[operator]
            max_h_err = max(max_h_err, abs(h_exact - h_ref))
        if inds.sum_tr60[i] is not None:
            a_exact = inds.sum_tr60[i] / (60.0 * 10000.0)
            a_ref = ref["ATR60"][i]  # type: ignore[assignment]
            max_a_err = max(max_a_err, abs(a_exact - a_ref))  # type: ignore[operator]
    _chk("ohlc_exact_int_vs_naive_parity", max(max_g_err, max_h_err, max_a_err) <= 1e-11, f"max_err={max(max_g_err, max_h_err, max_a_err):.3e}")

    # 2. Positive-domain additive mirror symmetry end-to-end across all 4 families
    mo, mh, ml, mc, m_ok = additive_mirror_ohlc_int(oi, hi, li, ci, ci[-1])
    _chk("mirror_positive_domain_valid", all(m_ok))
    inds_m = compute_exact_indicators(mo, mh, ml, mc)
    ts_open = [YEAR_START_SHANGHAI[2017] + 3600 * i for i in range(n_syn)]
    ts_close = [t + 3600 for t in ts_open]
    act = [True] * n_syn
    gaps = [False] * n_syn
    theta_map = {2017: (1, 5)}
    ev_orig, _, _ = run_segment_w23(
        symbol="CZCE.OI", contract="CZCE.OI705", segment_key="SYN|2017",
        open_ts=ts_open, close_ts=ts_close, active_mask=act, gap_break=gaps,
        inds=inds, theta_by_year=theta_map, protocol_hash="p", source_hash="s",
    )
    ev_mir, _, _ = run_segment_w23(
        symbol="CZCE.OI", contract="CZCE.OI705", segment_key="SYN|2017",
        open_ts=ts_open, close_ts=ts_close, active_mask=act, gap_break=gaps,
        inds=inds_m, theta_by_year=theta_map, protocol_hash="p", source_hash="s",
    )
    sig_orig = sorted((e["bar"], -e["side"], e["event_type"], e["state_age"]) for e in ev_orig)
    sig_mir = sorted((e["bar"], e["side"], e["event_type"], e["state_age"]) for e in ev_mir)
    _chk("mirror_4family_exact_symmetry", sig_orig == sig_mir and len(sig_orig) > 0, f"n={len(sig_orig)}")

    # 3. Four-family exact counterexamples
    sb_no_rec = run_s_bend_synthetic([1, 1, 1, 1], [1, 1, 1, 1], [2, 0, -1, -2])
    sb_brk = run_s_bend_synthetic([1, 1, 0, 1], [1, 1, 1, 1], [2, 0, -1, 3])
    _chk("s_bend_counterexamples", sb_no_rec["observes"] == [2] and sb_no_rec["confirms"] == [] and sb_brk["observes"] == [2] and sb_brk["confirms"] == [] and sb_brk["cancel_rail_break"] == 1)

    arc_bench = run_arc_synthetic([-4, -3, -2, -1, 0, 1])
    arc_two = run_arc_synthetic([-4, -3, -2, -2, 1])
    arc_cancel = run_arc_synthetic([-4, -3, -2, -1, -2, 1])
    _chk(
        "arc_counterexamples",
        arc_bench["observes"] == [4] and arc_bench["confirms"] == [(4, 6)]
        and arc_two["observes"] == []
        and arc_cancel["observes"] == [4] and arc_cancel["confirms"] == [] and arc_cancel["cancel_accel_neg"] == 1,
    )

    sp_accel = run_sprint_synthetic([(1, 10), (5, 10), (6, 10), (7, 10)], [1, 2, 3, 4], [1, 1, 1, 1], (5, 10))
    sp_held = run_sprint_synthetic([(1, 10), (5, 10), (4, 10)], [1, 2, 1], [1, 1, 1], (5, 10))
    sp_brk = run_sprint_synthetic([(1, 10), (5, 10), (4, 10)], [1, 2, 0], [1, 1, 1], (5, 10))
    _chk(
        "sprint_counterexamples",
        sp_accel["observes"] == [2] and sp_accel["breaths"] == []
        and sp_held["breaths"][0]["event_type"] == "sprint_breath_rail_held"
        and sp_brk["breaths"][0]["event_type"] == "sprint_breath_rail_broken",
    )

    rs_dbl = run_rail_switch_synthetic([2, 0, 1], [2, 0, 1])
    rs_cfl = run_rail_switch_synthetic([2, 0, 1], [2, 1, 0])
    rs_none = run_rail_switch_synthetic([2, 0, -1], [2, 1, 1])
    _chk(
        "rail_switch_counterexamples",
        rs_dbl["observes"] == [] and rs_dbl["same_bar_double_cross"] == 1
        and rs_cfl["updates"] == [(2, 3, "rail_switch_conflict")]
        and rs_none["observes"] == [2] and rs_none["updates"] == [],
    )

    # 4. Prior-year threshold non-backfill & validation-year tamper invariance
    r10_a = {2016: [(1, 10), (2, 10), (3, 10), (4, 10), (5, 10), (6, 10), (7, 10), (8, 10), (9, 10), (10, 10)], 2017: [(50, 10)], 2020: [(999, 10)]}
    r10_b = {2016: list(r10_a[2016]), 2017: [(50, 10)], 2020: [(-999, 10)]}
    th_a = compute_prior_year_sprint_thresholds(r10_a, (2016, 2017, 2020))
    th_b = compute_prior_year_sprint_thresholds(r10_b, (2016, 2017, 2020))
    _chk(
        "threshold_2016_unknown_and_val_invariance",
        th_a[2016]["status"] == "UNKNOWN_NO_PRIOR_YEAR"
        and th_a[2017]["theta_r10_num"] == 9 and th_a[2017]["theta_r10_den"] == 10
        and th_a[2020] == th_b[2020],
    )

    return {
        "total": len(results),
        "passed": sum(1 for r in results if r["passed"]),
        "all_passed": all(r["passed"] for r in results),
        "checks": results,
    }


def verify_public_package(root: Path, *, run_guard: bool = True) -> Dict[str, Any]:
    """Run complete offline verification of a W23-G0 public package directory."""
    sroot = Path(root).resolve()
    errors: List[Dict[str, str]] = []

    def _do_verify() -> Dict[str, Any]:
        # 1. Load & verify ARTIFACT_MANIFEST.json
        manifest_path = sroot / "ARTIFACT_MANIFEST.json"
        if not manifest_path.is_file():
            errors.append({"code": "MISSING_MANIFEST", "detail": "ARTIFACT_MANIFEST.json"})
            return {"all_passed": False, "errors": errors}

        try:
            manifest = assert_canonical_json_bytes(manifest_path.read_bytes(), context="ARTIFACT_MANIFEST.json")
        except CanonicalError as exc:
            errors.append({"code": exc.code, "detail": f"ARTIFACT_MANIFEST.json: {exc.detail}"})
            return {"all_passed": False, "errors": errors}

        files_map = manifest.get("files")
        if not isinstance(files_map, dict) or not files_map:
            errors.append({"code": "INVALID_MANIFEST_FILES", "detail": "manifest.files missing"})
            return {"all_passed": False, "errors": errors}

        # Check every listed file exists, is allowed, matches bytes + sha256, and passes privacy scan
        for rel, meta in sorted(files_map.items()):
            if not _is_public_allowed_rel(rel) or rel == "ARTIFACT_MANIFEST.json":
                errors.append({"code": "DISALLOWED_MANIFEST_ENTRY", "detail": rel})
                continue
            fp = sroot / rel
            if not fp.is_file() or fp.is_symlink():
                errors.append({"code": "MISSING_OR_SYMLINK_FILE", "detail": rel})
                continue
            raw = fp.read_bytes()
            if len(raw) != meta.get("bytes") or not is_strict_int(meta.get("bytes")):
                errors.append({"code": "MANIFEST_SIZE_MISMATCH", "detail": rel})
            if _sha256_bytes(raw) != meta.get("sha256"):
                errors.append({"code": "MANIFEST_SHA256_MISMATCH", "detail": rel})
            _scan_bytes_privacy(raw, rel, errors)

        # Scan ARTIFACT_MANIFEST.json itself for privacy
        _scan_bytes_privacy(manifest_path.read_bytes(), "ARTIFACT_MANIFEST.json", errors)

        # Check unregistered files (strict in extracted offline dir; ZIP byte-parity in live sandbox dir)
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
                    errors.append({"code": "ZIP_ENTRY_SET_MISMATCH", "detail": f"missing={sorted(expected_z - seen_z)}"})
        else:
            # Extracted blank directory: ZERO extra or unregistered files allowed!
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

        # 3. Parse all public JSON files strictly via assert_canonical_json_bytes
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
            return {"all_passed": False, "errors": errors}

        scope = parsed["SCOPE.json"]
        summary = parsed["evidence/summary.json"]
        audit = parsed["evidence/audit.json"]
        checks_doc = parsed["evidence/checks.json"]

        # 4. Verify SCOPE.json invariants & forbidden permissions
        if scope.get("card_id") != CARD_ID:
            errors.append({"code": "SCOPE_CARD_ID_MISMATCH", "detail": str(scope.get("card_id"))})
        if scope.get("contracts", {}).get("D1_2_1_CLOSE_sha256") != CLOSE_SHA256:
            errors.append({"code": "SCOPE_CONTRACT_HASH_MISMATCH", "detail": "CLOSE"})
        if scope.get("contracts", {}).get("D1_2_1_ANTIGRAVITY_sha256") != ANTIGRAVITY_SHA256:
            errors.append({"code": "SCOPE_CONTRACT_HASH_MISMATCH", "detail": "ANTIGRAVITY"})
        perms = scope.get("permissions", {})
        for pk in ("allow_2024_a24", "allow_t5", "allow_2025_2026", "allow_gpu", "allow_volume_oi", "allow_outcomes_y", "allow_ledger_write", "allow_git_push"):
            if perms.get(pk) is not False:
                errors.append({"code": "FORBIDDEN_PERMISSION_ENABLED", "detail": pk})

        # 5. Verify NOT_MEASURED locks & DCE.p historical footnote
        nm = summary.get("not_measured_fields", {})
        for field in NOT_MEASURED_FIELDS:
            if nm.get(field) != "NOT_MEASURED":
                errors.append({"code": "FORBIDDEN_MEASURED_OUTCOME", "detail": f"not_measured_fields.{field}={nm.get(field)}"})
        fn = summary.get("dce_p_historical_footnote", {})
        if fn.get("incident_id") != "INC-E01-S2-01" or fn.get("symbol") != "DCE.p":
            errors.append({"code": "MISSING_DCE_P_FOOTNOTE", "detail": str(fn)})

        # 6. Verify all funnel conservations across all event types, years, symbols, and outer folds
        families = summary.get("families", {})
        for pool in ALL_EVENT_TYPES:
            fdoc = families.get(pool)
            if not isinstance(fdoc, dict):
                errors.append({"code": "MISSING_FAMILY_POOL", "detail": pool})
                continue
            _verify_funnel_node(fdoc["overall_2016_2023"], f"{pool}.overall", errors, has_fold=False)

            yr_sum_opp = 0
            yr_sum_a = 0
            yr_sum_h32 = 0
            for y in YEARS:
                ys = str(y)
                if ys not in fdoc["by_year"]:
                    errors.append({"code": "MISSING_YEAR_CELL", "detail": f"{pool}.{ys}"})
                    continue
                _verify_funnel_node(fdoc["by_year"][ys], f"{pool}.year.{ys}", errors, has_fold=False)
                yr_sum_opp += int(fdoc["by_year"][ys]["endpoints"]["N_opp"])
                yr_sum_a += int(fdoc["by_year"][ys]["endpoints"]["N_A"])
                yr_sum_h32 += int(fdoc["by_year"][ys]["endpoints"]["N_H32"])
            if (
                yr_sum_opp != int(fdoc["overall_2016_2023"]["endpoints"]["N_opp"])
                or yr_sum_a != int(fdoc["overall_2016_2023"]["endpoints"]["N_A"])
                or yr_sum_h32 != int(fdoc["overall_2016_2023"]["endpoints"]["N_H32"])
            ):
                errors.append({"code": "YEAR_SUM_MISMATCH", "detail": pool})

            sym_sum_opp = 0
            for sym in D10_SYMBOLS:
                if sym not in fdoc["by_symbol"]:
                    errors.append({"code": "MISSING_SYMBOL_CELL", "detail": f"{pool}.{sym}"})
                    continue
                _verify_funnel_node(fdoc["by_symbol"][sym], f"{pool}.sym.{sym}", errors, has_fold=False)
                sym_sum_opp += int(fdoc["by_symbol"][sym]["endpoints"]["N_opp"])
            if sym_sum_opp != int(fdoc["overall_2016_2023"]["endpoints"]["N_opp"]):
                errors.append({"code": "SYMBOL_SUM_MISMATCH", "detail": pool})

            for fid in REQUIRED_OUTER_FOLD_IDS:
                if fid not in fdoc["by_outer_fold"]:
                    errors.append({"code": "MISSING_OUTER_FOLD", "detail": f"{pool}.{fid}"})
                    continue
                _verify_funnel_node(fdoc["by_outer_fold"][fid], f"{pool}.fold.{fid}", errors, has_fold=True)

        # 7. Verify phase conservation across all 4 families
        pc = summary.get("phase_counts", {})
        try:
            sb = pc["s_bend"]["totals"]
            if require_strict_int(sb["observe"], "sb.obs") != (
                require_strict_int(sb["confirm"], "sb.cf")
                + require_strict_int(sb["cancel_rail_break"], "sb.cb")
                + require_strict_int(sb["unresolved_segment_end"], "sb.ue")
                + require_strict_int(sb["unresolved_gap_break"], "sb.ug")
            ):
                errors.append({"code": "PHASE_CONSERVATION_MISMATCH", "detail": "s_bend"})
            if sb["observe"] != families["s_bend_observe"]["overall_2016_2023"]["endpoints"]["N_opp"]:
                errors.append({"code": "PHASE_CONSERVATION_MISMATCH", "detail": "s_bend_observe_cross"})
            if sb["confirm"] != families["s_bend_confirm"]["overall_2016_2023"]["endpoints"]["N_opp"]:
                errors.append({"code": "PHASE_CONSERVATION_MISMATCH", "detail": "s_bend_confirm_cross"})

            ar = pc["arc"]["totals"]
            if require_strict_int(ar["observe"], "ar.obs") != (
                require_strict_int(ar["confirm"], "ar.cf")
                + require_strict_int(ar["cancel_accel_neg"], "ar.cn")
                + require_strict_int(ar["unresolved_segment_end"], "ar.ue")
                + require_strict_int(ar["unresolved_gap_break"], "ar.ug")
            ):
                errors.append({"code": "PHASE_CONSERVATION_MISMATCH", "detail": "arc"})

            sp = pc["sprint_breath"]["totals"]
            if require_strict_int(sp["observe"], "sp.obs") != (
                require_strict_int(sp["breath_rail_held"], "sp.rh")
                + require_strict_int(sp["breath_rail_broken"], "sp.rb")
                + require_strict_int(sp["unresolved_segment_end"], "sp.ue")
                + require_strict_int(sp["unresolved_gap_break"], "sp.ug")
            ):
                errors.append({"code": "PHASE_CONSERVATION_MISMATCH", "detail": "sprint_breath"})
            if require_strict_int(sp["breath_both_rails_held"], "sp.brh") > sp["breath_rail_held"]:
                errors.append({"code": "PHASE_CONSERVATION_MISMATCH", "detail": "sprint_both_gt_inner"})

            rs = pc["rail_switch"]["totals"]
            if require_strict_int(rs["observe"], "rs.obs") != (
                require_strict_int(rs["recover"], "rs.rec")
                + require_strict_int(rs["outer_break"], "rs.ob")
                + require_strict_int(rs["conflict"], "rs.cf")
                + require_strict_int(rs["unresolved_segment_end"], "rs.ue")
                + require_strict_int(rs["unresolved_gap_break"], "rs.ug")
            ):
                errors.append({"code": "PHASE_CONSERVATION_MISMATCH", "detail": "rail_switch"})

            # Cross-check phase totals vs families overall N_opp across ALL 11 event types
            phase_to_et = (
                ("s_bend", "observe", "s_bend_observe"),
                ("s_bend", "confirm", "s_bend_confirm"),
                ("arc", "observe", "arc_observe"),
                ("arc", "confirm", "arc_confirm"),
                ("sprint_breath", "observe", "sprint_observe"),
                ("sprint_breath", "breath_rail_held", "sprint_breath_rail_held"),
                ("sprint_breath", "breath_rail_broken", "sprint_breath_rail_broken"),
                ("rail_switch", "observe", "rail_switch_observe"),
                ("rail_switch", "recover", "rail_switch_recover"),
                ("rail_switch", "outer_break", "rail_switch_outer_break"),
                ("rail_switch", "conflict", "rail_switch_conflict"),
            )
            for fam_k, tot_k, et_k in phase_to_et:
                tv = require_strict_int(pc[fam_k]["totals"][tot_k], f"pc.{fam_k}.{tot_k}")
                fv = families[et_k]["overall_2016_2023"]["endpoints"]["N_opp"]
                if tv != fv:
                    errors.append({"code": "PHASE_CONSERVATION_MISMATCH", "detail": f"{fam_k}.{tot_k}!=families.{et_k}"})

            # Full-dimensional conservation of phase_counts: by_year, by_symbol, by_side, update_state_age_bars
            for fam_k in FAMILIES:
                pf = pc[fam_k]
                fam_ets = [et for et in ALL_EVENT_TYPES if EVENT_TYPE_TO_FAMILY[et] == fam_k]
                by_yr_e = pf["by_year_emitted"]
                by_sym_e = pf["by_symbol_emitted"]
                by_side_e = pf["by_side_emitted"]
                for et in fam_ets:
                    exp_tot = families[et]["overall_2016_2023"]["endpoints"]["N_opp"]
                    yr_sum = 0
                    for y in YEARS:
                        ys = str(y)
                        v_y = require_strict_int(by_yr_e[ys][et], f"pc.{fam_k}.yr.{ys}.{et}")
                        exp_y = families[et]["by_year"][ys]["endpoints"]["N_opp"]
                        if v_y != exp_y:
                            errors.append({"code": "PHASE_BY_YEAR_MISMATCH", "detail": f"{fam_k}.{ys}.{et}:{v_y}!={exp_y}"})
                        yr_sum += v_y
                    if yr_sum != exp_tot:
                        errors.append({"code": "PHASE_BY_YEAR_MISMATCH", "detail": f"{fam_k}.sum_yr.{et}:{yr_sum}!={exp_tot}"})

                    sym_sum = 0
                    for sym in D10_SYMBOLS:
                        v_s = require_strict_int(by_sym_e[sym][et], f"pc.{fam_k}.sym.{sym}.{et}")
                        exp_s = families[et]["by_symbol"][sym]["endpoints"]["N_opp"]
                        if v_s != exp_s:
                            errors.append({"code": "PHASE_BY_SYMBOL_MISMATCH", "detail": f"{fam_k}.{sym}.{et}:{v_s}!={exp_s}"})
                        sym_sum += v_s
                    if sym_sum != exp_tot:
                        errors.append({"code": "PHASE_BY_SYMBOL_MISMATCH", "detail": f"{fam_k}.sum_sym.{et}:{sym_sum}!={exp_tot}"})

                    v_l = require_strict_int(by_side_e["long"][et], f"pc.{fam_k}.long.{et}")
                    v_sh = require_strict_int(by_side_e["short"][et], f"pc.{fam_k}.short.{et}")
                    if v_l != families[et]["overall_2016_2023"]["endpoints"]["N_opp_long"] or v_sh != families[et]["overall_2016_2023"]["endpoints"]["N_opp_short"]:
                        errors.append({"code": "PHASE_BY_SIDE_MISMATCH", "detail": f"{fam_k}.{et}"})

                # Update age count must equal sum of non-observe emitted rows of this family
                upd_ets = [et for et in fam_ets if not et.endswith("_observe")]
                exp_upd = sum(families[et]["overall_2016_2023"]["endpoints"]["N_opp"] for et in upd_ets)
                if require_strict_int(pf["update_state_age_bars"]["count"], f"pc.{fam_k}.age.count") != exp_upd:
                    errors.append({"code": "PHASE_CONSERVATION_MISMATCH", "detail": f"{fam_k}.age_count"})
        except (KeyError, CanonicalError) as exc:
            code = exc.code if isinstance(exc, CanonicalError) else "PHASE_SCHEMA_ERROR"
            errors.append({"code": code, "detail": str(exc)})

        # 8. Verify overlap 16-bucket bitmask total, marginals, and pairwise matrix consistency
        ov = summary.get("overlap", {})
        bm = ov.get("endpoint_bitmask_16", {})
        if len(bm) != 16:
            errors.append({"code": "OVERLAP_BITMASK_KEYS", "detail": str(len(bm))})
        else:
            bm_tot = 0
            for k, v in bm.items():
                try:
                    bm_tot += require_strict_int(v, f"bm.{k}")
                except CanonicalError as exc:
                    errors.append({"code": exc.code, "detail": str(exc)})
            exp_ep_tot = families["s_bend_observe"]["overall_2016_2023"]["endpoints"]["N_endpoints_active"]
            if bm_tot != ov.get("endpoint_bitmask_total") or bm_tot != exp_ep_tot:
                errors.append({"code": "OVERLAP_BITMASK_TOTAL_MISMATCH", "detail": f"{bm_tot} vs {exp_ep_tot}"})
            for bit_idx, pool in enumerate(OBSERVE_POOLS_4):
                marg = sum(int(v) for k, v in bm.items() if k[bit_idx] == "1")
                exp_opp = families[pool]["overall_2016_2023"]["endpoints"]["N_opp"]
                if marg != exp_opp:
                    errors.append({"code": "OVERLAP_MARGINAL_MISMATCH", "detail": f"{pool}: {marg} != {exp_opp}"})

            # Pairwise cross-tab internal consistency & bitmask cross-verification
            pw_ep = ov.get("pairwise_same_endpoint", {})
            pw_bar = ov.get("pairwise_same_bar_any_side", {})
            sb_both = ov.get("same_bar_both_sides_by_pool", {})
            try:
                for p1 in PRIMARY_CAPACITY_POOLS:
                    d_ep = require_strict_int(pw_ep[p1][p1], f"pw_ep.{p1}.{p1}")
                    d_bar = require_strict_int(pw_bar[p1][p1], f"pw_bar.{p1}.{p1}")
                    if d_ep != families[p1]["overall_2016_2023"]["endpoints"]["N_opp"]:
                        errors.append({"code": "OVERLAP_PAIRWISE_DIAG_MISMATCH", "detail": f"ep.{p1}"})
                    if d_bar != families[p1]["overall_2016_2023"]["bars"]["N_opp"]:
                        errors.append({"code": "OVERLAP_PAIRWISE_DIAG_MISMATCH", "detail": f"bar.{p1}"})
                    if require_strict_int(sb_both[p1], f"sb_both.{p1}") != families[p1]["overall_2016_2023"]["bars"]["both_sides_same_bar"]:
                        errors.append({"code": "OVERLAP_BOTH_SIDES_MISMATCH", "detail": p1})
                    for p2 in PRIMARY_CAPACITY_POOLS:
                        v_ep12 = require_strict_int(pw_ep[p1][p2], f"pw_ep.{p1}.{p2}")
                        v_ep21 = require_strict_int(pw_ep[p2][p1], f"pw_ep.{p2}.{p1}")
                        v_bar12 = require_strict_int(pw_bar[p1][p2], f"pw_bar.{p1}.{p2}")
                        v_bar21 = require_strict_int(pw_bar[p2][p1], f"pw_bar.{p2}.{p1}")
                        if v_ep12 != v_ep21 or v_bar12 != v_bar21 or v_ep12 < 0 or v_bar12 < v_ep12:
                            errors.append({"code": "OVERLAP_PAIRWISE_SYMMETRY_MISMATCH", "detail": f"{p1}.{p2}"})
                for i1, p1 in enumerate(OBSERVE_POOLS_4):
                    for i2, p2 in enumerate(OBSERVE_POOLS_4):
                        bm_pair = sum(int(v) for k, v in bm.items() if k[i1] == "1" and k[i2] == "1")
                        if pw_ep[p1][p2] != bm_pair:
                            errors.append({"code": "OVERLAP_PAIRWISE_BITMASK_MISMATCH", "detail": f"{p1}.{p2}:{pw_ep[p1][p2]}!={bm_pair}"})
            except (KeyError, CanonicalError) as exc:
                code = exc.code if isinstance(exc, CanonicalError) else "OVERLAP_SCHEMA_ERROR"
                errors.append({"code": code, "detail": str(exc)})

        # 9. Verify 2016 sprint threshold non-backfill & 2017-2023 exact math invariants
        ft = summary.get("fold_thresholds", {})
        th_by_yr = ft.get("sprint_breath_r10_q90_by_year", {})
        th_2016 = th_by_yr.get("2016", {})
        if (
            th_2016.get("status") != "UNKNOWN_NO_PRIOR_YEAR"
            or th_2016.get("n_prior_endpoints") != 0
            or th_2016.get("theta_r10_num") is not None
            or th_2016.get("theta_r10_den") is not None
            or th_2016.get("theta_r10_float") is not None
            or th_2016.get("theta_v10_float") is not None
            or ft.get("no_full_period_backfill_2016") is not True
        ):
            errors.append({"code": "THRESHOLD_2016_BACKFILLED", "detail": str(th_2016)})
        if families["sprint_observe"]["by_year"]["2016"]["endpoints"]["N_opp"] != 0:
            errors.append({"code": "SPRINT_2016_NONZERO_EVENTS", "detail": "2016 sprint_observe must be 0"})
        prev_n_prior = 0
        for y in range(2017, 2024):
            rec = th_by_yr.get(str(y), {})
            if rec.get("status") != "ESTIMATED_FROM_PRIOR_YEARS" or rec.get("prior_years") != list(range(2016, y)):
                errors.append({"code": "THRESHOLD_PRIOR_YEARS_MISMATCH", "detail": f"{y}: {rec.get('prior_years')}"})
                continue
            try:
                n_pr = require_strict_int(rec["n_prior_endpoints"], f"th.{y}.n")
                k_1b = require_strict_int(rec["k_index_1based"], f"th.{y}.k")
                t_num = require_strict_int(rec["theta_r10_num"], f"th.{y}.num")
                t_den = require_strict_int(rec["theta_r10_den"], f"th.{y}.den")
                t_r10 = require_strict_float(rec["theta_r10_float"], f"th.{y}.r10")
                t_v10 = require_strict_float(rec["theta_v10_float"], f"th.{y}.v10")
                exp_k = (9 * n_pr + 9) // 10
                exp_r10 = t_num / t_den if t_den > 0 else float("nan")
                exp_v10 = exp_r10 * math.sqrt(0.5)
                if (
                    n_pr <= prev_n_prior
                    or n_pr % 2 != 0
                    or k_1b != exp_k
                    or t_den <= 0
                    or math.gcd(abs(t_num), t_den) != 1
                    or abs(t_r10 - exp_r10) >= 1e-11
                    or abs(t_v10 - exp_v10) >= 1e-11
                ):
                    errors.append({"code": "THRESHOLD_MATH_INVARIANT_MISMATCH", "detail": f"year={y}"})
                prev_n_prior = n_pr
            except (KeyError, CanonicalError) as exc:
                code = exc.code if isinstance(exc, CanonicalError) else "THRESHOLD_SCHEMA_ERROR"
                errors.append({"code": code, "detail": f"year={y}: {exc}"})

        # 9b. Verify full coverage & rejects conservation across all primary pools and folds (BLOCKER-W23G0-02)
        cov_all = summary.get("coverage", {})
        rej_all = summary.get("rejects", {})
        cap = summary.get("capacity_scenarios", {})
        for pool in PRIMARY_CAPACITY_POOLS:
            try:
                cp_cov = cov_all[pool]
                of_map = cp_cov["outer_folds"]
                # Verify rejects table mirrors families
                f_ov_ep = families[pool]["overall_2016_2023"]["endpoints"]
                rp_ov = rej_all[pool]["overall_endpoints"]
                if (
                    rp_ov["active_to_prefix"] != f_ov_ep["rejects_active_to_prefix"]
                    or rp_ov["prefix_to_opp"] != f_ov_ep["rejects_prefix_to_opp"]
                    or rp_ov["opp_to_A"] != f_ov_ep["rejects_opp_to_A"]
                    or rp_ov["A_to_H32"] != f_ov_ep["rejects_A_to_H32"]
                ):
                    errors.append({"code": "REJECTS_TABLE_MISMATCH", "detail": f"{pool}.overall"})

                # Inner folds cross-check
                if canonical_sha256(cp_cov["inner_folds"]) != canonical_sha256(families[pool]["by_inner_fold"]):
                    errors.append({"code": "COVERAGE_INNER_FOLD_MISMATCH", "detail": pool})
                for inf_id, inf_d in cp_cov["inner_folds"].items():
                    i_opp = require_strict_int(inf_d["n_opp"], f"{pool}.{inf_id}.n_opp")
                    i_a = require_strict_int(inf_d["n_a"], f"{pool}.{inf_id}.n_a")
                    i_h = require_strict_int(inf_d["n_h32"], f"{pool}.{inf_id}.n_h32")
                    i_f = require_strict_int(inf_d["n_fold"], f"{pool}.{inf_id}.n_fold")
                    if not (0 <= i_f <= i_h <= i_a <= i_opp):
                        errors.append({"code": "COVERAGE_INNER_MONOTONICITY_MISMATCH", "detail": f"{pool}.{inf_id}"})

                for fid in REQUIRED_OUTER_FOLD_IDS:
                    fd = of_map[fid]
                    fam_fd = families[pool]["by_outer_fold"][fid]["endpoints"]
                    if rej_all[pool]["outer_fold_H32_to_fold"][fid] != fam_fd["rejects_H32_to_fold"]:
                        errors.append({"code": "REJECTS_TABLE_MISMATCH", "detail": f"{pool}.{fid}"})

                    c_opp = require_strict_int(fd["n_opp"], f"cov.{pool}.{fid}.n_opp")
                    c_a = require_strict_int(fd["n_a"], f"cov.{pool}.{fid}.n_a")
                    c_h32 = require_strict_int(fd["n_h32"], f"cov.{pool}.{fid}.n_h32")
                    c_fold = require_strict_int(fd["n_fold"], f"cov.{pool}.{fid}.n_fold")
                    if (c_opp, c_a, c_h32, c_fold) != (fam_fd["N_opp"], fam_fd["N_A"], fam_fd["N_H32"], fam_fd["N_fold"]):
                        errors.append({"code": "COVERAGE_FUNNEL_MISMATCH", "detail": f"{pool}.{fid}"})

                    # Symbol & side sums
                    sym_m = fd["n_fold_by_symbol"]
                    if set(sym_m.keys()) != set(D10_SYMBOLS):
                        errors.append({"code": "COVERAGE_SYMBOL_KEYS_MISMATCH", "detail": f"{pool}.{fid}"})
                    else:
                        s_tot = sum(require_strict_int(sym_m[s], f"cov.{pool}.{fid}.sym.{s}") for s in D10_SYMBOLS)
                        if s_tot != c_fold:
                            errors.append({"code": "COVERAGE_SYMBOL_SUM_MISMATCH", "detail": f"{pool}.{fid}:{s_tot}!={c_fold}"})
                    side_m = fd["n_fold_by_side"]
                    if require_strict_int(side_m["long"], f"cov.{pool}.{fid}.long") + require_strict_int(side_m["short"], f"cov.{pool}.{fid}.short") != c_fold:
                        errors.append({"code": "COVERAGE_SIDE_SUM_MISMATCH", "detail": f"{pool}.{fid}"})

                    # Non-overlap t..t+32 conservation & cross-check with capacity_scenarios
                    no = fd["nonoverlap_t32"]
                    no_in = require_strict_int(no["n_input_events"], f"cov.{pool}.{fid}.no.in")
                    no_kept = require_strict_int(no["n_nonoverlap_t32"], f"cov.{pool}.{fid}.no.kept")
                    no_sym = no["by_symbol"]
                    no_sym_sum = 0
                    for sym_k, sym_v in no_sym.items():
                        sv = require_strict_int(sym_v, f"cov.{pool}.{fid}.no.sym.{sym_k}")
                        if sv < 0 or sv > int(sym_m.get(sym_k, 0)):
                            errors.append({"code": "COVERAGE_NONOVERLAP_CONSERVATION_MISMATCH", "detail": f"{pool}.{fid}.{sym_k}"})
                        no_sym_sum += sv
                    if no_in != c_fold or no_kept != no_sym_sum or no_kept > c_fold:
                        errors.append({"code": "COVERAGE_NONOVERLAP_CONSERVATION_MISMATCH", "detail": f"{pool}.{fid}:{no_kept}!={no_sym_sum}"})
                    exp_no_sc = compute_synthetic_base_rate_block(no_kept)
                    act_no_sc = cap["by_pool"][pool]["synthetic_base_rate_scenarios_nonoverlap_t32"][fid]
                    if canonical_sha256(act_no_sc) != canonical_sha256(exp_no_sc):
                        errors.append({"code": "COVERAGE_NONOVERLAP_CAPACITY_MISMATCH", "detail": f"{pool}.{fid}"})

                    # sync_30d block conservation
                    s30 = fd["sync_30d"]
                    s30_tot_b = require_strict_int(s30["total_calendar_blocks"], f"s30.{pool}.{fid}.tot_b")
                    s30_occ = require_strict_int(s30["occupied_blocks"], f"s30.{pool}.{fid}.occ")
                    s30_zero = require_strict_int(s30["zero_blocks"], f"s30.{pool}.{fid}.zero")
                    s30_ev = require_strict_int(s30["total_events"], f"s30.{pool}.{fid}.ev")
                    s30_min = require_strict_int(s30["min_events_per_block"], f"s30.{pool}.{fid}.min")
                    s30_p25 = require_strict_float(s30["p25_events_per_block"], f"s30.{pool}.{fid}.p25")
                    s30_med = require_strict_float(s30["median_events_per_block"], f"s30.{pool}.{fid}.med")
                    s30_p75 = require_strict_float(s30["p75_events_per_block"], f"s30.{pool}.{fid}.p75")
                    s30_max = require_strict_int(s30["max_events_per_block"], f"s30.{pool}.{fid}.max")
                    if (
                        s30_occ + s30_zero != s30_tot_b
                        or s30_ev != c_fold
                        or not (0 <= s30_min <= s30_p25 <= s30_med <= s30_p75 <= s30_max)
                        or (c_fold == 0 and s30_occ != 0)
                        or (c_fold > 0 and s30_occ < 1)
                    ):
                        errors.append({"code": "COVERAGE_SYNC30D_CONSERVATION_MISMATCH", "detail": f"{pool}.{fid}"})

                    # Train / val role-specific H32/H36/censoring identities
                    if fd["role"] == "train":
                        t_pur = require_strict_int(fd["n_train_purged_h32_plus4"], f"cov.{pool}.{fid}.pur")
                        t_bef = require_strict_int(fd["n_train_h32_before_val_start"], f"cov.{pool}.{fid}.bef")
                        t_cr = require_strict_int(fd["n_train_rejected_h32_crosses_val"], f"cov.{pool}.{fid}.cr")
                        t_buf = require_strict_int(fd["n_train_rejected_4bar_buffer"], f"cov.{pool}.{fid}.buf")
                        if t_pur != c_fold or t_bef != c_fold + t_buf or c_h32 != t_bef + t_cr:
                            errors.append({"code": "COVERAGE_TRAIN_PURGE_IDENTITY_MISMATCH", "detail": f"{pool}.{fid}"})
                    else:
                        v_h32 = require_strict_int(fd["n_val_within_year_h32"], f"cov.{pool}.{fid}.vh32")
                        v_h36 = require_strict_int(fd["n_val_within_year_h36"], f"cov.{pool}.{fid}.vh36")
                        v_ch32 = require_strict_int(fd["n_val_cross_year_censored_h32"], f"cov.{pool}.{fid}.vch32")
                        v_ch36 = require_strict_int(fd["n_val_cross_year_censored_h36_only"], f"cov.{pool}.{fid}.vch36")
                        if v_h32 != c_fold or c_h32 != v_h32 + v_ch32 or v_h36 + v_ch36 != v_h32:
                            errors.append({"code": "COVERAGE_VAL_CENSOR_IDENTITY_MISMATCH", "detail": f"{pool}.{fid}"})
            except (KeyError, CanonicalError) as exc:
                code = exc.code if isinstance(exc, CanonicalError) else "COVERAGE_SCHEMA_ERROR"
                errors.append({"code": code, "detail": f"{pool}: {exc}"})

        # 10. Re-derive capacity verdicts, base-rate margins, feasible intervals, and G1 SE_max curve
        if cap.get("m_preregistered") != "PENDING":
            errors.append({"code": "M_PREREGISTERED_NOT_PENDING", "detail": str(cap.get("m_preregistered"))})
        exp_curve = compute_g1_power_planning_curve(M_SCENARIOS)
        if canonical_sha256(cap.get("g1_power_planning_curve")) != canonical_sha256(exp_curve):
            errors.append({"code": "G1_SE_MAX_CURVE_MISMATCH", "detail": "recomputed curve differs"})

        for pool in PRIMARY_CAPACITY_POOLS:
            cp = cap["by_pool"][pool]
            for nm_k in ("real_labels", "real_class_counts", "real_power", "real_auc", "real_pnl"):
                if cp.get(nm_k) != "NOT_MEASURED":
                    errors.append({"code": "FORBIDDEN_MEASURED_OUTCOME", "detail": f"cap.{pool}.{nm_k}={cp.get(nm_k)}"})
            req_map = cp["required_fold_counts"]
            for fid in REQUIRED_OUTER_FOLD_IDS:
                exp_nf = families[pool]["by_outer_fold"][fid]["endpoints"]["N_fold"]
                if require_strict_int(req_map[fid], f"req.{pool}.{fid}") != exp_nf:
                    errors.append({"code": "CAPACITY_FOLD_COUNT_MISMATCH", "detail": f"{pool}.{fid}"})
                exp_sc = compute_synthetic_base_rate_block(exp_nf)
                if canonical_sha256(cp["synthetic_base_rate_scenarios_n_fold"][fid]) != canonical_sha256(exp_sc):
                    errors.append({"code": "SYNTHETIC_BASE_RATE_MISMATCH", "detail": f"{pool}.{fid}"})
            exp_min = min(req_map[fid] for fid in REQUIRED_OUTER_FOLD_IDS)
            exp_verdict = "HOLD_CAPACITY" if exp_min < MIN_CAPACITY_EVENTS_PER_FOLD else "P0_REVIEW_ONLY"
            if cp.get("min_required_fold_n") != exp_min or cp.get("capacity_verdict") != exp_verdict:
                errors.append({"code": "CAPACITY_VERDICT_MISMATCH", "detail": f"{pool}: got {cp.get('capacity_verdict')} expected {exp_verdict}"})
            if summary["verdict_split"]["testability_verdict_by_pool"].get(pool) != exp_verdict:
                errors.append({"code": "CAPACITY_VERDICT_MISMATCH", "detail": f"verdict_split.{pool}"})

        # 11. Re-render REPORT.md byte-for-byte from JSON
        actual_md = (sroot / "REPORT.md").read_text(encoding="utf-8")
        try:
            expected_md = render_report_markdown(scope=scope, summary=summary, audit=audit, checks=checks_doc)
            if actual_md != expected_md:
                errors.append({"code": "REPORT_RENDER_MISMATCH", "detail": "REPORT.md differs from script render"})
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            errors.append({"code": "REPORT_RENDER_ERROR", "detail": str(exc)})

        # 12. Built-in pure-stdlib synthetic self-checks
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


def _copy_public_to_dir(src_root: Path, dst_dir: Path) -> None:
    manifest = canonical_loads((src_root / "ARTIFACT_MANIFEST.json").read_bytes())
    dst_dir.mkdir(parents=True, exist_ok=True)
    for rel in list(manifest["files"].keys()) + ["ARTIFACT_MANIFEST.json"]:
        src_p = src_root / rel
        dst_p = dst_dir / rel
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_p, dst_p)


def run_tamper_test_suite(root: Path) -> Dict[str, Any]:
    """Run adversarial tamper-test suite (including ARTIFACT_MANIFEST.json re-signing attacks)."""
    sroot = Path(root).resolve()
    tmp_parent = sroot / "tmp" if (sroot / "tmp").is_dir() else Path(tempfile.gettempdir())
    base_tmp = Path(tempfile.mkdtemp(prefix="_w23_tamper_", dir=str(tmp_parent)))

    cases: List[Tuple[str, str, Callable[[Path], None]]] = []

    def _mut_json(p: Path, fn: Callable[[Dict[str, Any]], None], resign: bool = True) -> None:
        obj = canonical_loads(p.read_bytes())
        fn(obj)
        p.write_bytes(canonical_bytes(obj))
        if resign:
            _resign_manifest(p.parents[1] if p.parent.name == "evidence" else p.parent)

    def t01(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            s["families"]["s_bend_observe"]["overall_2016_2023"]["endpoints"]["N_A"] += 1
        _mut_json(d / "evidence" / "summary.json", _f)

    def t02(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            s["phase_counts"]["s_bend"]["totals"]["confirm"] += 1
        _mut_json(d / "evidence" / "summary.json", _f)

    def t03(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            s["overlap"]["endpoint_bitmask_16"]["0000"] += 1
        _mut_json(d / "evidence" / "summary.json", _f)

    def t04(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            r16 = s["fold_thresholds"]["sprint_breath_r10_q90_by_year"]["2016"]
            r16["status"] = "ESTIMATED_FROM_PRIOR_YEARS"
            r16["prior_years"] = [2016, 2017, 2018, 2019]
            r16["n_prior_endpoints"] = 1000
            r16["k_index_1based"] = 900
            r16["theta_r10_num"] = 1
            r16["theta_r10_den"] = 2
            r16["theta_r10_float"] = 0.5
            r16["theta_v10_float"] = 0.353553390593
        _mut_json(d / "evidence" / "summary.json", _f)

    def t05(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            s["families"]["s_bend_observe"]["overall_2016_2023"]["endpoints"]["rejects_opp_to_A"]["REJ_NO_ATR60"] = False
        _mut_json(d / "evidence" / "summary.json", _f)

    def t06(d: Path) -> None:
        sp = d / "evidence" / "summary.json"
        raw = sp.read_text(encoding="utf-8")
        idx = raw.index('"card_id":')
        tampered = raw[:idx] + '"card_id":"W23-G0",' + raw[idx:]
        sp.write_text(tampered, encoding="utf-8")
        _resign_manifest(d)

    def t07(d: Path) -> None:
        sp = d / "evidence" / "summary.json"
        raw = sp.read_text(encoding="utf-8")
        assert "0.200000000000" in raw
        sp.write_text(raw.replace("0.200000000000", "0.2", 1), encoding="utf-8")
        _resign_manifest(d)

    def t08(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            cur = s["capacity_scenarios"]["by_pool"]["s_bend_observe"]["capacity_verdict"]
            flipped = "P0_REVIEW_ONLY" if cur == "HOLD_CAPACITY" else "HOLD_CAPACITY"
            s["capacity_scenarios"]["by_pool"]["s_bend_observe"]["capacity_verdict"] = flipped
            s["verdict_split"]["testability_verdict_by_pool"]["s_bend_observe"] = flipped
        _mut_json(d / "evidence" / "summary.json", _f)

    def t09(d: Path) -> None:
        rp = d / "REPORT.md"
        txt = rp.read_text(encoding="utf-8")
        rp.write_text(txt + "\n- tampered_line = 999999\n", encoding="utf-8")
        _resign_manifest(d)

    def t10(d: Path) -> None:
        def _f(s: Dict[str, Any]) -> None:
            s["not_measured_fields"]["real_auc"] = 0.6123
        _mut_json(d / "evidence" / "summary.json", _f)

    def t11(d: Path) -> None:
        cp = d / "commands.txt"
        leak_str = "/" + "Users" + "/tamper_probe/repo/file.py"
        cp.write_text(cp.read_text(encoding="utf-8") + f"\n# {leak_str}\n", encoding="utf-8")
        _resign_manifest(d)

    def t12(d: Path) -> None:
        cp = d / "contract" / "D1_2_1_CLOSE.md"
        cp.write_bytes(cp.read_bytes() + b"\n")
        _resign_manifest(d)

    def t13(d: Path) -> None:
        cp = d / "commands.txt"
        fake_cred = "ghp_" + "A" * 24
        cp.write_text(cp.read_text(encoding="utf-8") + f"\n# {fake_cred}\n", encoding="utf-8")
        _resign_manifest(d)

    def t14(d: Path) -> None:
        (d / "extra_unregistered.txt").write_text("sneaky\n", encoding="utf-8")

    def t15(d: Path) -> None:
        cp = d / "commands.txt"
        cp.write_text(cp.read_text(encoding="utf-8") + "\n# unsigned edit\n", encoding="utf-8")

    def _rerender_and_resign(d: Path) -> None:
        sc = canonical_loads((d / "SCOPE.json").read_bytes())
        su = canonical_loads((d / "evidence" / "summary.json").read_bytes())
        au = canonical_loads((d / "evidence" / "audit.json").read_bytes())
        ch = canonical_loads((d / "evidence" / "checks.json").read_bytes())
        (d / "REPORT.md").write_text(render_report_markdown(scope=sc, summary=su, audit=au, checks=ch), encoding="utf-8")
        _resign_manifest(d)

    def t16(d: Path) -> None:
        # RedTeam atk6: tamper coverage.arc_observe.outer_2020_val.nonoverlap_t32.n_nonoverlap_t32 +10,
        # re-render REPORT.md, and re-sign ARTIFACT_MANIFEST.json
        def _f(s: Dict[str, Any]) -> None:
            s["coverage"]["arc_observe"]["outer_folds"]["outer_2020_val"]["nonoverlap_t32"]["n_nonoverlap_t32"] += 10
        _mut_json(d / "evidence" / "summary.json", _f, resign=False)
        _rerender_and_resign(d)

    def t17(d: Path) -> None:
        # RedTeam atk7: tamper phase_counts.s_bend.by_year_emitted.2020.s_bend_observe +5 and re-sign manifest
        def _f(s: Dict[str, Any]) -> None:
            s["phase_counts"]["s_bend"]["by_year_emitted"]["2020"]["s_bend_observe"] += 5
        _mut_json(d / "evidence" / "summary.json", _f, resign=True)

    def t18(d: Path) -> None:
        # Tamper fold_thresholds 2020 k_index_1based and theta_v10_float + re-render + re-sign manifest
        def _f(s: Dict[str, Any]) -> None:
            r20 = s["fold_thresholds"]["sprint_breath_r10_q90_by_year"]["2020"]
            r20["k_index_1based"] += 1
            r20["theta_v10_float"] += 0.01
        _mut_json(d / "evidence" / "summary.json", _f, resign=False)
        _rerender_and_resign(d)

    def t19(d: Path) -> None:
        # Tamper overlap pairwise_same_endpoint matrix while leaving bitmask intact + re-sign manifest
        def _f(s: Dict[str, Any]) -> None:
            s["overlap"]["pairwise_same_endpoint"]["s_bend_observe"]["arc_observe"] += 1
            s["overlap"]["pairwise_same_endpoint"]["arc_observe"]["s_bend_observe"] += 1
        _mut_json(d / "evidence" / "summary.json", _f, resign=True)

    cases = [
        ("T01_funnel_conservation_resigned", "FUNNEL_CONSERVATION_MISMATCH", t01),
        ("T02_phase_conservation_resigned", "PHASE_CONSERVATION_MISMATCH", t02),
        ("T03_overlap_bitmask_resigned", "OVERLAP_BITMASK_TOTAL_MISMATCH", t03),
        ("T04_2016_threshold_backfill_resigned", "THRESHOLD_2016_BACKFILLED", t04),
        ("T05_bool_replaces_int_resigned", "TYPE_NOT_STRICT_INT", t05),
        ("T06_duplicate_json_key_resigned", "DUPLICATE_JSON_KEY", t06),
        ("T07_non_canonical_float_resigned", "NON_CANONICAL_JSON_BYTES", t07),
        ("T08_capacity_verdict_flip_resigned", "CAPACITY_VERDICT_MISMATCH", t08),
        ("T09_report_tamper_resigned", "REPORT_RENDER_MISMATCH", t09),
        ("T10_not_measured_populated_resigned", "FORBIDDEN_MEASURED_OUTCOME", t10),
        ("T11_host_path_leak_resigned", "HOST_PATH_LEAK", t11),
        ("T12_contract_hash_tamper_resigned", "CONTRACT_HASH_MISMATCH", t12),
        ("T13_credential_leak_resigned", "POSSIBLE_CREDENTIAL_LEAK", t13),
        ("T14_unregistered_extra_file", "UNREGISTERED_FILE", t14),
        ("T15_manifest_unsigned_edit", "MANIFEST_SHA256_MISMATCH", t15),
        ("T16_atk6_nonoverlap_rerendered_resigned", "COVERAGE_NONOVERLAP_CONSERVATION_MISMATCH", t16),
        ("T17_atk7_phase_by_year_resigned", "PHASE_BY_YEAR_MISMATCH", t17),
        ("T18_fold_threshold_k_v10_rerendered_resigned", "THRESHOLD_MATH_INVARIANT_MISMATCH", t18),
        ("T19_overlap_pairwise_bitmask_resigned", "OVERLAP_PAIRWISE_BITMASK_MISMATCH", t19),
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
