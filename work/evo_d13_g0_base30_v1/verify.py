#!/usr/bin/env python3
"""Pure Python 3.9+ standard-library offline verifier and tamper-test suite for D13-G0-BASE30-01.

Usage:
    /usr/bin/python3 -I -B verify.py --public
    /usr/bin/python3 -I -B verify.py --tamper-test

Zero third-party packages (zero numpy / pandas / pyarrow). Zero raw market data reads.
Runs identically in shallow and deeply nested blank temporary directories.
"""

from __future__ import annotations

import argparse
import ast
import datetime as _dt
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Sequence, Tuple

sys.dont_write_bytecode = True

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.binding import (
    ADDENDUM_D13_REL,
    ADDENDUM_D13_SHA256,
    ALLOWED_ENGINEERING_VERDICTS,
    ANTIGRAVITY_REL,
    ANTIGRAVITY_SHA256,
    BRANCH_NAME,
    BUDGET_CAPS_L,
    CLOSE_REL,
    CLOSE_SHA256,
    CONCENTRATION_DISCLAIMER,
    CONCENTRATION_TAG,
    D10_SYMBOLS,
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_SEC,
    D_START_2016_SHANGHAI_SEC,
    DCE_P_HISTORICAL_FOOTNOTE,
    EXPECTED_01C_60M_ACTIVE_BY_SYMBOL,
    EXPECTED_01C_SEGMENTS_BY_SYMBOL,
    EXPECTED_60M_ACTIVE_BARS,
    EXPECTED_60M_DUPLICATE_ACTIVE_KEYS,
    EXPECTED_60M_UNEXPLAINED_DIFFS,
    EXPECTED_60M_UNIQUE_ACTIVE_KEYS,
    EXPECTED_D10_SYMBOL_COUNT,
    EXPECTED_MAIN_SEGMENTS_COUNT,
    EXTERNAL_REVIEW_NAMES,
    FEE_BUFFER_MULT,
    FOLD_CALENDAR_DAYS,
    FOLD_NAMES,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    MA_COVERAGE_HOLD_THRESHOLD,
    MA_LAYERS,
    MA_PAIRS,
    MA_PERIODS,
    MA_READINESS_OFFSETS,
    MANDATORY_CHECK_IDS,
    MATURITY_ALL_HORIZONS,
    MATURITY_PRIMARY_HORIZONS,
    MATURITY_PURGE_BUFFER_BARS,
    ME_PULLBACK_QUIET_DEFERRED_VALUE,
    NIGHT_CLOSE_MINUTES_D10,
    NOT_MEASURED_FIELDS,
    PRIVATE_LOCAL_DIR_NAME,
    PRIVATE_PARQUET_TABLES,
    PRIVATE_TABLE_SCHEMAS,
    PROTOCOL_VERSION,
    RELAY_TIER_NAMES,
    REQUIRED_COMMANDS_LINES,
    REQUIRED_PARENT_SHA,
    REQUIRED_PUBLIC_PACKAGE_FILES,
    SANDBOX_REL,
    SCOPE_REQUIRED_PERMISSION_KEYS,
    SCOPE_TAG,
    STAGE,
    TIME_BLOCK_CALENDARS,
    TIME_BLOCK_WINDOWS,
    VERSION,
    WORK_ORDER_ID,
    YEAR_START_SHANGHAI,
    YEAR_STRS,
)
from src.canonical import (
    CanonicalError,
    assert_canonical_json_bytes,
    canonical_bytes,
    canonical_loads,
    canonical_sha256,
    is_strict_int,
    write_canonical_json,
)
from src.exact_math import (
    additive_mirror_ohlc_int,
    compute_complete_11ma_and_relay,
    is_causally_visible,
    naive_reference_ma_readiness,
    scale_ohlc_and_tick_int,
    scale_ohlc_series_exact,
)
from src.guard import SandboxAuditGuard
from src.maturity_index import (
    DOM_WINDOW_REJECT_REASONS,
    IndexOnlyBarRecord,
    SAME_CONTRACT_REJECT_REASONS,
    aggregate_maturity_bounds_summary,
    compute_segment_maturity_index_rows,
)
from src.me_engine import compute_me_and_atr_safe_series, evaluate_locked_execution_boundary_synthetic
from src.package_bundle import (
    build_artifact_manifest,
    is_whitelisted_public_relpath,
    scan_public_bytes,
    sha256_bytes,
    verify_zip_bytes_strict,
)
from src.protocol_init import build_protocol_dict
from src.render_report import render_report_markdown
from src.session_agg import (
    aggregate_subbars_to_session_bars_stdlib,
    reaggregate_30m_to_60m_within_session,
    reconcile_reagg_60m_against_native_60m,
)


class VerifyFailure(RuntimeError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"[{code}] {detail}" if detail else f"[{code}]")
        self.code = code
        self.detail = detail


def _fail(code: str, detail: str = "") -> None:
    raise VerifyFailure(code, detail)


FORBIDDEN_THIRD_PARTY_IMPORTS = frozenset({"numpy", "pandas", "pyarrow", "scipy", "sklearn", "torch"})
FORBIDDEN_REPO_IMPORTS = frozenset({"quant_lib", "e08_backtest", "live_monitor", "data_adapter", "research_ui"})
STDLIB_ONLY_RELPATHS = (
    "verify.py",
    "src/__init__.py",
    "src/binding.py",
    "src/canonical.py",
    "src/guard.py",
    "src/exact_math.py",
    "src/me_engine.py",
    "src/time_blocks.py",
    "src/maturity_index.py",
    "src/session_agg.py",
    "src/render_report.py",
    "src/package_bundle.py",
    "src/protocol_init.py",
)

# T09: Forbidden Stage-2 / wave-hypothesis identifiers in src/
FORBIDDEN_HYPOTHESIS_IDENT_RE = re.compile(
    r"(?:impulse_leg|main_push|pullback_start|trend_segmenter|ma_trend_segment|inflection_param|"
    r"l_stage2|stage2_candidate|sub_opportunity_reset|detect_pullback|detect_impulse)",
    re.I,
)

# T13: Forbidden price/feature identifiers in src/maturity_index.py
FORBIDDEN_MATURITY_IDENT_RE = re.compile(
    r"^(?:open|high|low|close|o_int|h_int|l_int|c_int|o_flt|h_flt|l_flt|c_flt|"
    r"price|prices|future_price|future_prices|future_open|future_high|future_low|future_close|"
    r"atr|atr14|atr60|ma|ma3|ma5|ma10|ma20|ma35|ma50|ma60|ma120|ma168|ma300|ma600|"
    r"me_local|me_bg|pnl|future_return|y_label|y_primary)$",
    re.I,
)

FORBIDDEN_REAL_OUTCOME_KEY_RE = re.compile(
    r"(?:^|[^a-z0-9])("
    r"real_labels|real_class_counts|real_base_rate|real_power|real_auc|"
    r"real_p_value|real_pnl|real_win_rate|real_mfe|real_mae|"
    r"real_sharpe|real_ic|real_return|real_sortino|real_calmar|"
    r"y_primary|y_true|y_label|y_outcome|y_pred|y_hat|"
    r"future_return|oos_pnl|oos_return|test_auc|val_auc|"
    r"oot_[a-z0-9_]+|vault_[a-z0-9_]+|unverified_202[4-9][a-z0-9_]*|post_2023_leak|"
    r"net_advance_h32|r_h32"
    r")(?:$|[^a-z0-9])",
    re.I,
)

SUMMARY_REQUIRED_TOP_KEYS: FrozenSet[str] = frozenset(
    {
        "schema_version",
        "work_order",
        "version",
        "stage",
        "protocol_hash",
        "protocol_version",
        "engineering_self_report_verdict",
        "real_y",
        "scientific_tickets",
        "strategy_candidates",
        "evolution_ledger_lines",
        "not_measured_fields",
        "dce_p_historical_footnote",
        "aggregation_60m",
        "ma_coverage",
        "relay_summary",
        "me_profile",
        "atr_safe_audit",
        "time_block_summary",
        "maturity_bounds",
        "conservation",
        "private_table_bindings",
    }
)

REQUIRED_PARQUET_META_FIELDS: FrozenSet[str] = frozenset(
    {
        "schema_version",
        "canonicalization_version",
        "row_count",
        "column_count",
        "primary_key",
        "unique_key_count",
        "duplicate_count",
        "null_counts",
        "canonical_sha256",
        "physical_file_sha256",
        "conservation_summary",
    }
)


def _scan_forbidden_outcome_keys(obj: Any, doc_name: str, path: str = "$") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            child = f"{path}.{k}"
            if FORBIDDEN_REAL_OUTCOME_KEY_RE.search(str(k).lower()):
                if doc_name == "evidence/summary.json" and path == "$.not_measured_fields" and k in NOT_MEASURED_FIELDS:
                    if v != "NOT_MEASURED":
                        _fail("FORBIDDEN_REAL_Y_MEASURED", f"{doc_name}:{child}={v!r}")
                else:
                    _fail("FORBIDDEN_REAL_OUTCOME_KEY", f"{doc_name}:{child}")
            _scan_forbidden_outcome_keys(v, doc_name, child)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _scan_forbidden_outcome_keys(item, doc_name, f"{path}[{idx}]")


def run_ast_static_audits(root: Path) -> Dict[str, Any]:
    """Static AST audits: pure-stdlib isolation, zero forbidden imports, T09 zero-hypothesis, T13 index-only maturity."""
    # 1. Pure-stdlib modules must never import third-party or forbidden repo modules
    for rel in STDLIB_ONLY_RELPATHS:
        fp = root / rel
        if not fp.is_file():
            _fail("MISSING_STDLIB_MODULE", rel)
        tree = ast.parse(fp.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            mods: List[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module.split(".")[0]]
            for m in mods:
                if m in FORBIDDEN_THIRD_PARTY_IMPORTS:
                    _fail("THIRD_PARTY_IMPORT_IN_STDLIB_MODULE", f"{rel}:{m}")
                if m in FORBIDDEN_REPO_IMPORTS:
                    _fail("FORBIDDEN_REPO_IMPORT", f"{rel}:{m}")

    # 2. All src/*.py: zero forbidden repo imports, T09 zero-hypothesis definitions, zero market-data dir listing
    src_files = sorted((root / "src").glob("*.py"))
    for fp in src_files:
        rel = fp.relative_to(root).as_posix()
        tree = ast.parse(fp.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name.split(".")[0] in FORBIDDEN_REPO_IMPORTS:
                        _fail("FORBIDDEN_REPO_IMPORT", f"{rel}:{a.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.split(".")[0] in FORBIDDEN_REPO_IMPORTS:
                    _fail("FORBIDDEN_REPO_IMPORT", f"{rel}:{node.module}")
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if FORBIDDEN_HYPOTHESIS_IDENT_RE.search(node.name):
                    _fail("T09_FORBIDDEN_HYPOTHESIS_DEF", f"{rel}:{node.name}")
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                if FORBIDDEN_HYPOTHESIS_IDENT_RE.search(node.id):
                    _fail("T09_FORBIDDEN_HYPOTHESIS_VAR", f"{rel}:{node.id}")
            # Forbid directory listing calls in d10_loader.py & run_d13_base30.py on market-data
            if rel in ("src/d10_loader.py", "src/protocol_init.py"):
                if isinstance(node, ast.Attribute) and node.attr in ("listdir", "scandir", "iterdir", "glob", "rglob", "walk"):
                    _fail("T01_FORBIDDEN_DIR_LISTING_IN_LOADER", f"{rel}:{node.attr}")

    # 3. T13: src/maturity_index.py strictly zero price/OHLC/ATR/MA/ME identifiers
    mat_path = root / "src/maturity_index.py"
    mat_tree = ast.parse(mat_path.read_text(encoding="utf-8"), filename="src/maturity_index.py")
    for node in ast.walk(mat_tree):
        if isinstance(node, ast.arg) and FORBIDDEN_MATURITY_IDENT_RE.match(node.arg):
            _fail("T13_FORBIDDEN_PRICE_ARG_IN_MATURITY", node.arg)
        if isinstance(node, ast.Name) and FORBIDDEN_MATURITY_IDENT_RE.match(node.id):
            _fail("T13_FORBIDDEN_PRICE_NAME_IN_MATURITY", node.id)
        if isinstance(node, ast.Attribute) and FORBIDDEN_MATURITY_IDENT_RE.match(node.attr):
            _fail("T13_FORBIDDEN_PRICE_ATTR_IN_MATURITY", node.attr)

    return {
        "stdlib_modules_audited": len(STDLIB_ONLY_RELPATHS),
        "src_files_audited": len(src_files),
        "t09_zero_hypothesis_ast_ok": True,
        "t13_maturity_index_ast_ok": True,
    }


def run_builtin_synthetic_self_checks() -> Dict[str, Any]:
    """Pure-stdlib synthetic checks covering T03, T04, T05, T06, T07, T08, T09, T10, T11, T13."""
    checks: List[Dict[str, Any]] = []

    def _rec(cid: str, ok: bool, detail: str = "") -> None:
        checks.append({"check_id": cid, "passed": bool(ok), "detail": detail})

    # S1: 01c 30m -> 60m re-aggregation exact parity with 1-child tail bucket (555m = 19x30m -> 9x60m + 1 tail 15m)
    base_utc = 1580000000 - (1580000000 % 86400) + 13 * 3600  # 21:00 Shanghai = 13:00 UTC
    raw_1m = []
    # Night 21:00-02:30 (330m) + Day 09:00-15:00 (225m, continuous intraday synthetic for 555m session)
    for k in range(330):
        px = 500.0 + 0.1 * (k % 17)
        raw_1m.append((base_utc + k * 60, px, px + 0.3, px - 0.2, px + 0.1))
    day_utc = base_utc + 12 * 3600  # 09:00 Shanghai next morning
    for k in range(225):
        px = 502.0 + 0.1 * (k % 13)
        raw_1m.append((day_utc + k * 60, px, px + 0.4, px - 0.1, px + 0.2))
    agg30 = aggregate_subbars_to_session_bars_stdlib(raw_1m, tf_minutes=30, sub_minutes=1)
    agg60_nat = aggregate_subbars_to_session_bars_stdlib(raw_1m, tf_minutes=60, sub_minutes=1)
    agg60_rea, st60 = reaggregate_30m_to_60m_within_session(agg30)
    rec60 = reconcile_reagg_60m_against_native_60m(
        symbol="INE.sc", contract_id="INE.sc2005", segment_key="SYN",
        native_60m=agg60_nat, reagg_60m=agg60_rea,
        dom_start_ts=0, dom_end_excl=2000000000,
    )
    _rec("S01_30M_TO_60M_TAIL_BUCKET_PARITY", len(agg30) == 19 and len(agg60_rea) == 10 and st60["tail_1child_60m_bars"] == 1 and rec60["unexplained_diff_count"] == 0)

    # S2: 11-MA critical thresholds N-1/N, N+30/N+31, N+31/N+32, N+32/N+33 + MA300 solo non-substitution
    n_ma = 640
    c_int = [1000000 + i * 100 for i in range(n_ma)]
    ma_res = compute_complete_11ma_and_relay(c_int=c_int, valid_ohlc=[True] * n_ma, gap_break=[False] * n_ma, contract_ids=["SYN"] * n_ma)
    crit_ok = True
    for p in MA_PERIODS:
        for lvl, off in MA_READINESS_OFFSETS.items():
            idx_t = p + off - 1
            if idx_t > 0 and ma_res.readiness[p][lvl][idx_t - 1] is not False:
                crit_ok = False
            if ma_res.readiness[p][lvl][idx_t] is not True:
                crit_ok = False
    # Check MA300 solo at bar index 350 (streak=351): MA300 ready, MA600 not ready -> relay MUST be MA120_168, NOT MA300_600!
    solo_ok = (ma_res.ma300_solo_without_ma600[350] is True) and (ma_res.relay_tier[350] == "MA120_168") and (ma_res.relay_tier[599] == "MA300_600")
    ref_20 = naive_reference_ma_readiness(c_int[:100], 20)
    oracle_ok = all(ma_res.readiness[20][lvl][:100] == ref_20[lvl] for lvl in MA_READINESS_OFFSETS)
    _rec("S02_11MA_CRITICAL_AND_MA300_SOLO", crit_ok and solo_ok and oracle_ok)

    # S3: Causal clock late-publish & same-second conservative deferral
    v1, r1 = is_causally_visible(close_ts=100, available_at=105, decision_ts=100)
    v2, r2 = is_causally_visible(close_ts=100, available_at=100, decision_ts=100, release_seq=None, decision_release_seq=None)
    v3, r3 = is_causally_visible(close_ts=100, available_at=100, decision_ts=100, release_seq=1, decision_release_seq=2)
    _rec("S03_CAUSAL_CLOCK_VISIBILITY", (not v1 and r1 == "LATE_PUBLISHED_INTERCEPTED") and (not v2) and v3)

    # S4: ME 2-tick zero-disp dead water vs micro-advance vs active-bg local quiet + mirror & tick scaling
    # Construct 90 bars: 80 bars of exact 2-tick oscillating zero-disp + 5 bars of 1-tick
    tk = 10000
    base_p = 50000000
    o_dw = [base_p + (tk if i % 2 == 0 else 0) for i in range(90)]
    h_dw = [o_dw[i] + (2 * tk if i < 85 else tk) for i in range(90)]
    l_dw = [o_dw[i] for i in range(90)]
    c_dw = [base_p + (0 if i % 2 == 0 else tk) for i in range(90)]
    cts_dw = [1500000000 + 1800 * i for i in range(90)]
    me_dw = compute_me_and_atr_safe_series(
        o_int=o_dw, h_int=h_dw, l_int=l_dw, c_int=c_dw, tick_int=tk, fee_max_ticks=0.4,
        valid_ohlc=[True] * 90, gap_break=[False] * 90, close_ts=cts_dw,
    )
    dw_ok = (
        me_dw.me_bg[89] == 1.0
        and me_dw.bg_r0_to_2_ratio[89] == 1.0
        and me_dw.me_bg_dormant[89] == "TRUE"
        and all(v == ME_PULLBACK_QUIET_DEFERRED_VALUE for v in me_dw.me_pullback_quiet)
    )

    # Active bg (range=10 ticks) + local quiet (range=4 ticks -> ratio=0.4 <= 0.50) + limit-lock + mirror + tick scale
    o_ac = [base_p + i * tk for i in range(95)]
    h_ac = [o_ac[i] + (10 * tk if i < 85 else (4 * tk if i < 90 else 0)) for i in range(95)]
    l_ac = [o_ac[i] for i in range(95)]
    c_ac = [o_ac[i] + (2 * tk if i < 90 else 0) for i in range(95)]
    # Bar 90..92: jump +50 ticks flat limit-up, Bar 93: unlock wide bar
    lock_p = c_ac[89] + 50 * tk
    for j in (90, 91, 92):
        o_ac[j] = h_ac[j] = l_ac[j] = c_ac[j] = lock_p
    o_ac[93] = lock_p
    h_ac[93] = lock_p + 12 * tk
    l_ac[93] = lock_p - 8 * tk
    c_ac[93] = lock_p + 2 * tk
    cts_ac = [1500000000 + 1800 * i for i in range(95)]
    me_ac = compute_me_and_atr_safe_series(
        o_int=o_ac, h_int=h_ac, l_int=l_ac, c_int=c_ac, tick_int=tk, fee_max_ticks=0.4,
        valid_ohlc=[True] * 95, gap_break=[False] * 95, close_ts=cts_ac,
    )
    mo, mh, ml, mc, mok = additive_mirror_ohlc_int(o_ac, h_ac, l_ac, c_ac, c_ac[-1])
    me_mir = compute_me_and_atr_safe_series(
        o_int=mo, h_int=mh, l_int=ml, c_int=mc, tick_int=tk, fee_max_ticks=0.4,
        valid_ohlc=mok, gap_break=[False] * 95, close_ts=cts_ac,
    )
    so, sh, sl, sc, stk = scale_ohlc_and_tick_int(o_ac, h_ac, l_ac, c_ac, tk, 3, 1)
    me_sc = compute_me_and_atr_safe_series(
        o_int=so, h_int=sh, l_int=sl, c_int=sc, tick_int=stk, fee_max_ticks=0.4,
        valid_ohlc=[True] * 95, gap_break=[False] * 95, close_ts=cts_ac,
    )
    ac_ok = (
        me_ac.me_bg_dormant[89] == "FALSE"
        and me_ac.me_local_quiet_in_active_bg[89] == "TRUE"
        and me_ac.me_limit_lock_status[90] == "SUSPECTED"
        and me_ac.me_limit_lock_direction[90] == "LIMIT_LOCK_UP"
        and me_mir.me_limit_lock_status[90] == "SUSPECTED"
        and me_mir.me_limit_lock_direction[90] == "LIMIT_LOCK_DOWN"
        and me_ac.me_limit_lock_status[93] == "EXCLUDED"
        and me_ac.atr14_safe_status[93] == "RAW_RESTORED_UNLOCKED"
        and me_ac.atr14_safe_floor_f[90] == me_ac.atr14_safe_floor_f[91] == me_ac.atr14_safe_floor_f[92]
        and me_ac.me_bg_dormant == me_mir.me_bg_dormant == me_sc.me_bg_dormant
        and me_ac.me_local_quiet_in_active_bg == me_mir.me_local_quiet_in_active_bg == me_sc.me_local_quiet_in_active_bg
        and me_ac.atr14_safe_floor_hit == me_mir.atr14_safe_floor_hit == me_sc.atr14_safe_floor_hit
    )
    _rec("S04_ME_ATR_SAFE_MIRROR_AND_SCALE", dw_ok and ac_ok)

    # S5: Synthetic one-way locked execution boundary & index-only maturity conservation
    ex_blk = evaluate_locked_execution_boundary_synthetic(
        order_direction="BUY", order_role="ENTRY", lock_status="CONFIRMED", lock_direction="LIMIT_LOCK_UP"
    )
    ex_cut = evaluate_locked_execution_boundary_synthetic(
        order_direction="SELL", order_role="PROTECTIVE_EXIT", lock_status="SUSPECTED", lock_direction="LIMIT_LOCK_DOWN", at_horizon_cutoff=True
    )
    mat_recs = [
        IndexOnlyBarRecord(
            symbol="CZCE.OI", contract_id="CZCE.OI2005", segment_id="SYN", bar_index=i,
            open_ts=1577836800 + 1800 * i, close_ts=1577836800 + 1800 * (i + 1),
            available_at=1577836800 + 1800 * (i + 1), fold_id="val_2020",
            is_active_main=(i < 40), valid_slot_id=f"S{i}", contract_truncated_at_2024=False,
        )
        for i in range(50)
    ]
    mat_rows = compute_segment_maturity_index_rows(mat_recs)
    mat_sum = aggregate_maturity_bounds_summary(mat_rows)
    h32_sc = mat_sum["by_scope"]["val_2020"]["horizons"]["H32"]["main"]["same_contract_fold_mature"]
    h32_dw = mat_sum["by_scope"]["val_2020"]["horizons"]["H32"]["main"]["dom_window_fold_mature"]
    _rec("S05_LOCKED_EXEC_AND_INDEX_MATURITY", (not ex_blk["can_assume_fill"]) and ex_cut["execution_state"] == "OPEN_UNRESOLVED_AT_CUTOFF" and h32_sc == 18 and h32_dw == 8)

    return {
        "total": len(checks),
        "passed": sum(1 for c in checks if c["passed"]),
        "all_passed": all(c["passed"] for c in checks),
        "checks": checks,
    }


def _verify_public_package_inner(root: Path) -> Dict[str, Any]:
    sroot = root.resolve()

    # 1. Load & verify ARTIFACT_MANIFEST.json
    m_path = sroot / "ARTIFACT_MANIFEST.json"
    if not m_path.is_file() or m_path.is_symlink():
        _fail("MISSING_MANIFEST", "ARTIFACT_MANIFEST.json")
    m_raw = m_path.read_bytes()
    scan_public_bytes(m_raw, "ARTIFACT_MANIFEST.json")
    try:
        manifest = assert_canonical_json_bytes(m_raw, context="ARTIFACT_MANIFEST.json")
    except CanonicalError as exc:
        _fail("MANIFEST_NON_CANONICAL", f"{exc.code}:{exc.detail}")
    _scan_forbidden_outcome_keys(manifest, "ARTIFACT_MANIFEST.json")

    _SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

    def _assert_sha256_hex(val: Any, label: str) -> str:
        if not isinstance(val, str) or not _SHA256_HEX_RE.match(val):
            _fail("INVALID_SHA256_HEX", f"{label}={val!r}")
        return val

    if set(manifest.keys()) != {"schema_version", "card_id", "excludes_self", "file_count", "total_bytes", "files"}:
        _fail("MANIFEST_TOP_KEYS_MISMATCH", str(sorted(manifest.keys())))
    if (
        manifest.get("schema_version") != "D13_G0_BASE30_ARTIFACT_MANIFEST_V1"
        or manifest.get("card_id") != WORK_ORDER_ID
        or manifest.get("excludes_self") is not True
    ):
        _fail("MANIFEST_HEADER_INVALID", str(manifest.get("card_id")))
    files_list = manifest.get("files")
    if not isinstance(files_list, list) or len(files_list) != manifest.get("file_count"):
        _fail("MANIFEST_FILE_COUNT_MISMATCH", str(manifest.get("file_count")))

    manifest_map: Dict[str, Dict[str, Any]] = {}
    tot_bytes = 0
    for item in files_list:
        if not isinstance(item, dict) or set(item.keys()) != {"path", "bytes", "sha256"}:
            _fail("MANIFEST_ITEM_KEYS_INVALID", str(sorted(item.keys()) if isinstance(item, dict) else type(item)))
        rel = str(item.get("path", ""))
        if rel in manifest_map or rel == "ARTIFACT_MANIFEST.json":
            _fail("MANIFEST_DUPLICATE_OR_SELF", rel)
        if not is_whitelisted_public_relpath(rel, allow_external=False):
            _fail("DISALLOWED_MANIFEST_ENTRY", rel)
        fp = sroot / rel
        if not fp.is_file() or fp.is_symlink():
            _fail("MANIFEST_FILE_MISSING_OR_SYMLINK", rel)
        raw = fp.read_bytes()
        if not is_strict_int(item.get("bytes")) or len(raw) != item["bytes"]:
            _fail("MANIFEST_SIZE_MISMATCH", rel)
        _assert_sha256_hex(item.get("sha256"), f"manifest.{rel}.sha256")
        if sha256_bytes(raw) != item.get("sha256"):
            _fail("MANIFEST_SHA256_MISMATCH", rel)
        try:
            scan_public_bytes(raw, rel)
        except ValueError as exc:
            _fail("PUBLIC_PRIVACY_SCAN_FAIL", str(exc))
        tot_bytes += len(raw)
        manifest_map[rel] = item

    if tot_bytes != manifest.get("total_bytes"):
        _fail("MANIFEST_TOTAL_BYTES_MISMATCH", f"{tot_bytes}!={manifest.get('total_bytes')}")
    if set(manifest_map.keys()) != REQUIRED_PUBLIC_PACKAGE_FILES:
        missing_f = sorted(REQUIRED_PUBLIC_PACKAGE_FILES - set(manifest_map.keys()))
        extra_f = sorted(set(manifest_map.keys()) - REQUIRED_PUBLIC_PACKAGE_FILES)
        _fail("MANIFEST_PACKAGE_COMPLETENESS_MISMATCH", f"missing={missing_f} extra={extra_f}")

    # Check ZERO unregistered files or unauthorized dirs in public tree (only skip private_local/ at root; NEVER skip __pycache__ or tmp)
    allowed_top_dirs = frozenset({"contract", "evidence", "src", "tests"})
    stack: List[Path] = [sroot]
    while stack:
        cur_dir = stack.pop()
        for entry in sorted(cur_dir.iterdir(), key=lambda x: x.name):
            name = entry.name
            if cur_dir == sroot and name == PRIVATE_LOCAL_DIR_NAME:
                continue
            if entry.is_symlink():
                _fail("SYMLINK_IN_PUBLIC_TREE", entry.relative_to(sroot).as_posix())
            if entry.is_dir():
                if cur_dir == sroot:
                    if name not in allowed_top_dirs:
                        _fail("UNREGISTERED_PUBLIC_DIR", name)
                else:
                    _fail("UNREGISTERED_PUBLIC_SUBDIR", entry.relative_to(sroot).as_posix())
                stack.append(entry)
                continue
            if not entry.is_file():
                continue
            rel = entry.relative_to(sroot).as_posix()
            if rel == "ARTIFACT_MANIFEST.json":
                continue
            if rel in EXTERNAL_REVIEW_NAMES:
                if rel != f"{WORK_ORDER_ID}_REVIEW.zip":
                    ext_raw = entry.read_bytes()
                    try:
                        scan_public_bytes(ext_raw, rel)
                    except ValueError as exc:
                        _fail("EXTERNAL_REVIEW_PRIVACY_SCAN_FAIL", str(exc))
                    if rel.endswith(".json"):
                        try:
                            ext_obj = canonical_loads(ext_raw)
                        except (CanonicalError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
                            _fail("EXTERNAL_REVIEW_JSON_INVALID", f"{rel}:{exc}")
                        _scan_forbidden_outcome_keys(ext_obj, rel)
                continue
            if rel not in manifest_map:
                _fail("UNREGISTERED_PUBLIC_FILE", rel)

    # Verify commands.txt contains required pure-stdlib offline replay & whitelist commands
    cmd_lines = {ln.strip() for ln in (sroot / "commands.txt").read_text(encoding="utf-8").splitlines() if ln.strip()}
    for req_cmd in REQUIRED_COMMANDS_LINES:
        if req_cmd not in cmd_lines:
            _fail("COMMANDS_TXT_MISSING_REQUIRED_LINE", req_cmd)

    # Check REVIEW.zip if present in root
    zip_path = sroot / f"{WORK_ORDER_ID}_REVIEW.zip"
    zip_verified = False
    zip_bytes_cached: Optional[bytes] = None
    if zip_path.is_file():
        zip_bytes_cached = zip_path.read_bytes()
        try:
            verify_zip_bytes_strict(zip_bytes_cached, expected_manifest=manifest, card_root=sroot)
        except (ValueError, zipfile.BadZipFile) as exc:
            _fail("REVIEW_ZIP_INVALID", str(exc))
        zip_verified = True

    # 2. Verify all 3 verbatim contract copies
    for rel, exp_sha in (
        (CLOSE_REL, CLOSE_SHA256),
        (ANTIGRAVITY_REL, ANTIGRAVITY_SHA256),
        (ADDENDUM_D13_REL, ADDENDUM_D13_SHA256),
    ):
        if rel not in manifest_map:
            _fail("CONTRACT_MISSING_FROM_MANIFEST", rel)
        if manifest_map[rel]["sha256"] != exp_sha:
            _fail("CONTRACT_SHA256_MISMATCH", f"{rel}: {manifest_map[rel]['sha256']} != {exp_sha}")

    # 3. Load canonical public JSONs
    def _load_pub(rel: str) -> Any:
        if rel not in manifest_map:
            _fail("REQUIRED_PUBLIC_JSON_MISSING", rel)
        try:
            obj = assert_canonical_json_bytes((sroot / rel).read_bytes(), context=rel)
        except CanonicalError as exc:
            _fail("NON_CANONICAL_PUBLIC_JSON", f"{rel}:{exc.code}")
        _scan_forbidden_outcome_keys(obj, rel)
        return obj

    scope = _load_pub("SCOPE.json")
    summary = _load_pub("evidence/summary.json")
    audit = _load_pub("evidence/audit.json")
    checks = _load_pub("evidence/checks.json")

    # 4. Verify SCOPE.json (exact schema, keysets, identity, input_scope, contracts, budget_caps, isolation, permissions)
    expected_scope_keys = frozenset(
        {
            "schema_version", "work_order", "version", "stage", "scope", "branch",
            "required_parent_sha", "workspace", "protocol_version", "protocol_hash",
            "input_manifest_sha256", "contracts", "input_scope", "scientific_isolation",
            "permissions", "budget_caps", "stop_point",
        }
    )
    if set(scope.keys()) != expected_scope_keys:
        _fail("SCOPE_TOP_KEYS_MISMATCH", str(sorted(scope.keys())))
    if (
        scope.get("schema_version") != "D13_G0_BASE30_SCOPE_V1"
        or scope.get("work_order") != WORK_ORDER_ID
        or scope.get("version") != VERSION
        or scope.get("stage") != STAGE
        or scope.get("scope") != SCOPE_TAG
        or scope.get("branch") != BRANCH_NAME
        or scope.get("required_parent_sha") != REQUIRED_PARENT_SHA
        or scope.get("workspace") != (SANDBOX_REL + "/")
        or scope.get("protocol_version") != PROTOCOL_VERSION
    ):
        _fail("SCOPE_IDENTITY_MISMATCH", f"{scope.get('work_order')}/{scope.get('required_parent_sha')}")
    if scope.get("stop_point") != "NEXT_NONE":
        _fail("SCOPE_STOP_POINT_INVALID", str(scope.get("stop_point")))
    proto_sha = _assert_sha256_hex(scope.get("protocol_hash"), "scope.protocol_hash")
    expected_proto_sha = canonical_sha256(build_protocol_dict())
    if proto_sha != expected_proto_sha:
        _fail("PROTOCOL_HASH_MISMATCH_VS_BUILD_PROTOCOL", f"{proto_sha} != {expected_proto_sha}")
    im_sha = _assert_sha256_hex(scope.get("input_manifest_sha256"), "scope.input_manifest_sha256")
    if im_sha != audit.get("input_manifest_sha256"):
        _fail("SCOPE_INPUT_MANIFEST_SHA_MISMATCH", f"{im_sha} != {audit.get('input_manifest_sha256')}")
    expected_contracts_map = {
        "D1_2_1_CLOSE_sha256": CLOSE_SHA256,
        "D1_2_1_ANTIGRAVITY_sha256": ANTIGRAVITY_SHA256,
        "EVOLUTION_ADDENDUM_D1_3_sha256": ADDENDUM_D13_SHA256,
    }
    if scope.get("contracts") != expected_contracts_map:
        _fail("SCOPE_CONTRACTS_SHA_MISMATCH", str(scope.get("contracts")))
    expected_input_scope = {
        "market": "D10",
        "symbols": list(D10_SYMBOLS),
        "timeframe": "30m",
        "decision_years": "2016-2023",
        "decision_open_ts_min_incl": D_START_2016_SHANGHAI_SEC,
        "decision_close_ts_max_excl": D_CUTOFF_SHANGHAI_SEC,
        "raw_pushdown_utc_sec_excl": D_CUTOFF_UTC_SEC,
        "locked_segments": EXPECTED_MAIN_SEGMENTS_COUNT,
        "pure_ohlc_only": True,
        "zero_index_parquets": True,
        "zero_real_y_reads": True,
        "zero_handdrawn_reads": True,
    }
    if scope.get("input_scope") != expected_input_scope:
        _fail("SCOPE_INPUT_SCOPE_MISMATCH", str(scope.get("input_scope")))
    if scope.get("budget_caps") != BUDGET_CAPS_L:
        _fail("SCOPE_BUDGET_CAPS_MISMATCH", str(scope.get("budget_caps")))
    si = scope.get("scientific_isolation", {})
    expected_si = {
        "real_y": 0,
        "scientific_tickets": 0,
        "strategy_candidates": 0,
        "blind_tunable_geometry_slots": 0,
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "evolution_ledger_sha256": LEDGER_FROZEN_SHA256,
        "me_pullback_quiet": ME_PULLBACK_QUIET_DEFERRED_VALUE,
        "step_1b": "NOT_ISSUED",
        "step_2": "NOT_ISSUED",
        "w23_p2": "HARD_BLOCKED",
        "next": "NONE",
    }
    if si != expected_si:
        _fail("SCOPE_ISOLATION_BREACH", str(si))
    perms = scope.get("permissions", {})
    if not isinstance(perms, dict) or set(perms.keys()) != SCOPE_REQUIRED_PERMISSION_KEYS or any(v is not False for v in perms.values()):
        _fail("SCOPE_FORBIDDEN_PERMISSION_TRUE", str(perms))

    # 5. Verify summary.json schema, exact identity, cross-bindings & mathematical conservation
    if set(summary.keys()) != SUMMARY_REQUIRED_TOP_KEYS:
        _fail("SUMMARY_TOP_KEYS_MISMATCH", str(sorted(summary.keys())))
    if (
        summary["schema_version"] != "D13_G0_BASE30_SUMMARY_V1"
        or summary["work_order"] != WORK_ORDER_ID
        or summary["version"] != VERSION
        or summary["stage"] != STAGE
        or summary["protocol_version"] != PROTOCOL_VERSION
    ):
        _fail("SUMMARY_IDENTITY_MISMATCH", f"{summary['schema_version']}/{summary['stage']}/{summary['version']}")
    if summary["protocol_hash"] != proto_sha or audit.get("protocol_hash") != proto_sha:
        _fail("PROTOCOL_HASH_MISMATCH", "scope/summary/audit protocol_hash diverged")
    if summary["engineering_self_report_verdict"] not in ALLOWED_ENGINEERING_VERDICTS:
        _fail("INVALID_ENGINEERING_VERDICT", str(summary["engineering_self_report_verdict"]))
    if summary["engineering_self_report_verdict"] != "ENGINEERING_PASS_PENDING_L3":
        _fail("NON_PASS_ENGINEERING_VERDICT", str(summary["engineering_self_report_verdict"]))
    if summary["real_y"] != 0 or summary["scientific_tickets"] != 0 or summary["strategy_candidates"] != 0 or summary["evolution_ledger_lines"] != LEDGER_FROZEN_LINES:
        _fail("SUMMARY_SCIENTIFIC_ISOLATION_BREACH", "nonzero real_y/tickets/candidates or ledger drift")
    if set(summary["not_measured_fields"].keys()) != set(NOT_MEASURED_FIELDS) or any(v != "NOT_MEASURED" for v in summary["not_measured_fields"].values()):
        _fail("NOT_MEASURED_FIELDS_INVALID", str(summary["not_measured_fields"]))
    if summary["dce_p_historical_footnote"] != DCE_P_HISTORICAL_FOOTNOTE:
        _fail("DCE_P_FOOTNOTE_MISMATCH", str(summary["dce_p_historical_footnote"]))

    def _assert_nonneg_int(val: Any, label: str) -> int:
        if not is_strict_int(val) or val < 0:
            _fail("NEGATIVE_OR_INVALID_COUNT", f"{label}={val!r}")
        return int(val)

    def _assert_finite_num(val: Any, label: str) -> float:
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
            _fail("NON_FINITE_NUMBER", f"{label}={val!r}")
        return float(val)

    def _assert_rate(cnt: Any, denom: Any, rate_val: Any, label: str) -> None:
        c = _assert_nonneg_int(cnt, f"{label}.count")
        d = _assert_nonneg_int(denom, f"{label}.denom")
        if c > d:
            _fail("RATE_COUNT_EXCEEDS_DENOM", f"{label}: {c} > {d}")
        rv = _assert_finite_num(rate_val, f"{label}.rate")
        if not (0.0 <= rv <= 1.0):
            _fail("RATE_OUT_OF_UNIT_INTERVAL", f"{label}={rv}")
        exp = (float(c) / float(d)) if d > 0 else 0.0
        if abs(rv - exp) > 1e-7:
            _fail("RATE_COUNT_MISMATCH", f"{label}: rate={rv} expected={exp:.8f} ({c}/{d})")

    def _assert_exact_keys(d: Any, expected: FrozenSet[str], code: str, label: str) -> None:
        if not isinstance(d, dict) or set(d.keys()) != expected:
            actual = sorted(d.keys()) if isinstance(d, dict) else type(d).__name__
            _fail(code, f"{label}: {actual}")

    def _assert_quantile_dict(
        q: Dict[str, Any],
        label: str,
        *,
        pct_keys: Sequence[str],
        min_bound: Optional[float] = None,
        max_bound: Optional[float] = None,
        exact_count: Optional[int] = None,
        max_count: Optional[int] = None,
    ) -> None:
        exp_qkeys = frozenset({"count", "min", *pct_keys, "max", "mean"})
        _assert_exact_keys(q, exp_qkeys, "QUANTILE_KEYS_MISMATCH", label)
        cnt = _assert_nonneg_int(q.get("count"), f"{label}.count")
        if exact_count is not None and cnt != exact_count:
            _fail("QUANTILE_COUNT_MISMATCH", f"{label}: {cnt} != {exact_count}")
        if max_count is not None and cnt > max_count:
            _fail("QUANTILE_COUNT_EXCEEDS_MAX", f"{label}: {cnt} > {max_count}")
        if cnt == 0:
            for k_nil in ("min", *pct_keys, "max", "mean"):
                if q.get(k_nil) is not None:
                    _fail("QUANTILE_NONNULL_ON_ZERO_COUNT", f"{label}.{k_nil}={q.get(k_nil)!r}")
            return
        vals = [_assert_finite_num(q.get(k), f"{label}.{k}") for k in ("min", *pct_keys, "max")]
        mean_v = _assert_finite_num(q.get("mean"), f"{label}.mean")
        for idx_q in range(1, len(vals)):
            if vals[idx_q] < vals[idx_q - 1] - 1e-9:
                _fail("QUANTILE_NON_MONOTONIC", f"{label}: {vals}")
        if mean_v < vals[0] - 1e-9 or mean_v > vals[-1] + 1e-9:
            _fail("QUANTILE_MEAN_OUT_OF_RANGE", f"{label}: mean={mean_v} not in [{vals[0]}, {vals[-1]}]")
        # Universal exact piecewise-linear quantile-mean bounds across grid (0, p_1, ..., p_k, 1)
        p_grid = [0.0] + [float(int(pk[1:])) / 100.0 for pk in pct_keys] + [1.0]
        lo_m = sum((p_grid[i + 1] - p_grid[i]) * vals[i] for i in range(len(vals) - 1))
        hi_m = sum((p_grid[i + 1] - p_grid[i]) * vals[i + 1] for i in range(len(vals) - 1))
        eps_m = (vals[-1] - vals[0]) / float(cnt) + 1e-6
        if mean_v < lo_m - eps_m or mean_v > hi_m + eps_m:
            _fail("QUANTILE_MEAN_INCONSISTENT_WITH_QUANTILES", f"{label}: mean={mean_v} not in [{lo_m - eps_m:.6f}, {hi_m + eps_m:.6f}]")
        if min_bound is not None and vals[0] < min_bound - 1e-9:
            _fail("QUANTILE_BELOW_MIN_BOUND", f"{label}: min={vals[0]} < {min_bound}")
        if max_bound is not None and vals[-1] > max_bound + 1e-9:
            _fail("QUANTILE_ABOVE_MAX_BOUND", f"{label}: max={vals[-1]} > {max_bound}")

    _Q_GRID_05_95: Tuple[Tuple[float, str], ...] = ((0.05, "p05"), (0.25, "p25"), (0.50, "p50"), (0.75, "p75"), (0.95, "p95"))
    _Q_GRID_10_90: Tuple[Tuple[float, str], ...] = ((0.10, "p10"), (0.25, "p25"), (0.50, "p50"), (0.75, "p75"), (0.90, "p90"))

    def _q_upper_le(q: Dict[str, Any], thresh: float, grid: Sequence[Tuple[float, str]] = _Q_GRID_05_95) -> int:
        n_q = int(q["count"])
        if n_q == 0 or float(q["min"]) > thresh + 1e-9:
            return 0
        for p_f, pk_q in grid:
            if float(q[pk_q]) > thresh + 1e-9:
                return int(math.floor(p_f * (n_q - 1))) + 1
        return n_q

    def _q_lower_le(q: Dict[str, Any], thresh: float, grid: Sequence[Tuple[float, str]] = _Q_GRID_05_95) -> int:
        n_q = int(q["count"])
        if n_q == 0:
            return 0
        if float(q["max"]) <= thresh + 1e-9:
            return n_q
        for p_f, pk_q in reversed(grid):
            if float(q[pk_q]) <= thresh + 1e-9:
                return int(math.floor(p_f * (n_q - 1))) + 1
        return 1 if float(q["min"]) <= thresh + 1e-9 else 0

    def _q_upper_ge(q: Dict[str, Any], thresh: float, grid: Sequence[Tuple[float, str]] = _Q_GRID_05_95) -> int:
        n_q = int(q["count"])
        if n_q == 0 or float(q["max"]) < thresh - 1e-9:
            return 0
        for p_f, pk_q in reversed(grid):
            if float(q[pk_q]) < thresh - 1e-9:
                return n_q - int(math.ceil(p_f * (n_q - 1)))
        return n_q

    def _q_lower_ge(q: Dict[str, Any], thresh: float, grid: Sequence[Tuple[float, str]] = _Q_GRID_05_95) -> int:
        n_q = int(q["count"])
        if n_q == 0:
            return 0
        if float(q["min"]) >= thresh - 1e-9:
            return n_q
        for p_f, pk_q in grid:
            if float(q[pk_q]) >= thresh - 1e-9:
                return n_q - int(math.ceil(p_f * (n_q - 1)))
        return 1 if float(q["max"]) >= thresh - 1e-9 else 0

    def _q_lower_gt0(q: Dict[str, Any], grid: Sequence[Tuple[float, str]] = _Q_GRID_05_95) -> int:
        n_q = int(q["count"])
        if n_q == 0 or float(q["max"]) <= 1e-9:
            return 0
        if float(q["min"]) > 1e-9:
            return n_q
        for p_f, pk_q in grid:
            if float(q[pk_q]) > 1e-9:
                return n_q - int(math.ceil(p_f * (n_q - 1)))
        return 1

    def _q_upper_gt0(q: Dict[str, Any], grid: Sequence[Tuple[float, str]] = _Q_GRID_05_95) -> int:
        n_q = int(q["count"])
        if n_q == 0 or float(q["max"]) <= 1e-9:
            return 0
        for p_f, pk_q in reversed(grid):
            if float(q[pk_q]) <= 1e-9:
                return n_q - (int(math.floor(p_f * (n_q - 1))) + 1)
        return n_q

    def _q_lower_lt(q: Dict[str, Any], thresh: float, grid: Sequence[Tuple[float, str]] = _Q_GRID_05_95) -> int:
        n_q = int(q["count"])
        if n_q == 0 or float(q["min"]) >= thresh - 1e-9:
            return 0
        if float(q["max"]) < thresh - 1e-9:
            return n_q
        for p_f, pk_q in reversed(grid):
            if float(q[pk_q]) < thresh - 1e-9:
                return int(math.floor(p_f * (n_q - 1))) + 1
        return 1

    def _assert_discrete_quantile_lattice(
        q: Dict[str, Any],
        mult_base: int,
        grid: Sequence[Tuple[float, str]],
        label: str,
    ) -> None:
        n_q = int(q["count"])
        if n_q <= 0:
            return
        for lk_m in ("min", "max"):
            v_m = float(q[lk_m]) * float(mult_base)
            if abs(v_m - round(v_m)) > 1e-6:
                _fail("DISCRETE_QUANTILE_LATTICE_BREACH", f"{label}.{lk_m}={q[lk_m]} M={mult_base}")
        for p_f, pk_q in grid:
            v_m = float(q[pk_q]) * float(mult_base)
            pos = p_f * float(n_q - 1)
            if abs(pos - round(pos)) <= 1e-9:
                denom_w = 1
            elif pk_q == "p50":
                denom_w = 2
            elif pk_q in ("p25", "p75"):
                denom_w = 4
            elif pk_q in ("p10", "p90"):
                denom_w = 10
            else:
                denom_w = 20
            if abs(v_m * float(denom_w) - round(v_m * float(denom_w))) > 1e-4:
                _fail("DISCRETE_QUANTILE_LATTICE_BREACH", f"{label}.{pk_q}={q[pk_q]} n={n_q} M={mult_base} w_den={denom_w}")

    def _assert_union_cdf(
        parent_q: Dict[str, Any],
        child_qs: Sequence[Dict[str, Any]],
        grid: Sequence[Tuple[float, str]],
        label: str,
    ) -> None:
        if int(parent_q["count"]) <= 0:
            return
        pks_u = ("min",) + tuple(pk for _, pk in grid) + ("max",)
        xs_u = {float(parent_q[k]) for k in pks_u}
        for c_q in child_qs:
            if int(c_q["count"]) > 0:
                for k in pks_u:
                    xs_u.add(float(c_q[k]))
        for x_u in xs_u:
            if sum(_q_lower_le(c_q, x_u, grid) for c_q in child_qs) > _q_upper_le(parent_q, x_u, grid):
                _fail("UNION_CDF_LE_LOWER_BREACH", f"{label} x={x_u}")
            if _q_lower_le(parent_q, x_u, grid) > sum(_q_upper_le(c_q, x_u, grid) for c_q in child_qs):
                _fail("UNION_CDF_LE_UPPER_BREACH", f"{label} x={x_u}")
            if sum(_q_lower_ge(c_q, x_u, grid) for c_q in child_qs) > _q_upper_ge(parent_q, x_u, grid):
                _fail("UNION_CDF_GE_LOWER_BREACH", f"{label} x={x_u}")
            if _q_lower_ge(parent_q, x_u, grid) > sum(_q_upper_ge(c_q, x_u, grid) for c_q in child_qs):
                _fail("UNION_CDF_GE_UPPER_BREACH", f"{label} x={x_u}")

    # 5a. aggregation_60m frozen anchors (overall + per-symbol 01c) & conservation
    agg60 = summary["aggregation_60m"]
    _assert_exact_keys(
        agg60,
        frozenset({
            "active_60m_full_2child_buckets", "active_60m_tail_1child_buckets",
            "bridge_30m_to_60m_active", "by_symbol", "d10_symbols_count",
            "main_segments_count", "native_60m_active_bars",
            "parity_with_01c_coverage_by_fold", "reagg_60m_active_bars",
            "reagg_60m_duplicate_active_keys", "reagg_60m_unique_active_keys",
            "tail_1child_reason_counts", "unexplained_diff_count",
        }),
        "AGG60_KEYS_MISMATCH",
        "aggregation_60m",
    )
    _assert_exact_keys(
        agg60["parity_with_01c_coverage_by_fold"],
        frozenset({"all_10_symbols_exact_zero_diff", "by_symbol"}),
        "AGG60_PARITY_KEYS_MISMATCH",
        "aggregation_60m.parity",
    )
    if (
        agg60["d10_symbols_count"] != EXPECTED_D10_SYMBOL_COUNT
        or agg60["main_segments_count"] != EXPECTED_MAIN_SEGMENTS_COUNT
        or agg60["native_60m_active_bars"] != EXPECTED_60M_ACTIVE_BARS
        or agg60["reagg_60m_active_bars"] != EXPECTED_60M_ACTIVE_BARS
        or agg60["reagg_60m_unique_active_keys"] != EXPECTED_60M_UNIQUE_ACTIVE_KEYS
        or agg60["reagg_60m_duplicate_active_keys"] != EXPECTED_60M_DUPLICATE_ACTIVE_KEYS
        or agg60["unexplained_diff_count"] != EXPECTED_60M_UNEXPLAINED_DIFFS
    ):
        _fail("AGGREGATION_60M_ANCHOR_MISMATCH", str({k: agg60[k] for k in ("main_segments_count", "reagg_60m_active_bars", "reagg_60m_unique_active_keys", "unexplained_diff_count")}))
    _assert_nonneg_int(agg60["active_60m_full_2child_buckets"], "agg60.full2")
    _assert_nonneg_int(agg60["active_60m_tail_1child_buckets"], "agg60.tail1")
    if agg60["active_60m_full_2child_buckets"] + agg60["active_60m_tail_1child_buckets"] != EXPECTED_60M_ACTIVE_BARS:
        _fail("AGG60_BUCKET_CONSERVATION_ERROR", "full2 + tail1 != 107685")
    _tail_reason_re = re.compile(r"^SESSION_TAIL_1X30M_CLOSE_(?:[01]\d|2[0-3]):[0-5]\d_SUBBARS_(?:[1-9]|[12]\d|30)$")
    for rk_t, rv_t in agg60["tail_1child_reason_counts"].items():
        if not isinstance(rk_t, str) or not _tail_reason_re.match(rk_t):
            _fail("AGG60_TAIL_REASON_KEY_INVALID", str(rk_t))
        _assert_nonneg_int(rv_t, f"agg60.tail_reason.{rk_t}")
    if sum(agg60["tail_1child_reason_counts"].values()) != agg60["active_60m_tail_1child_buckets"]:
        _fail("AGG60_TAIL_REASON_SUM_MISMATCH", "tail_reasons != tail_1child")
    if not agg60["parity_with_01c_coverage_by_fold"]["all_10_symbols_exact_zero_diff"]:
        _fail("AGG60_01C_PARITY_FAILED", "not all 10 symbols zero diff")
    if set(agg60["by_symbol"].keys()) != set(D10_SYMBOLS):
        _fail("AGG60_BY_SYMBOL_KEYS_MISMATCH", str(sorted(agg60["by_symbol"].keys())))
    if sum(agg60["by_symbol"][s]["segments_count"] for s in D10_SYMBOLS) != EXPECTED_MAIN_SEGMENTS_COUNT:
        _fail("AGG60_SYMBOL_SEGMENTS_SUM_MISMATCH", "sum != 331")
    if sum(agg60["by_symbol"][s]["reagg_60m_active_bars"] for s in D10_SYMBOLS) != EXPECTED_60M_ACTIVE_BARS:
        _fail("AGG60_SYMBOL_60M_SUM_MISMATCH", "sum != 107685")
    if sum(agg60["by_symbol"][s]["active_60m_full_2child_buckets"] for s in D10_SYMBOLS) != agg60["active_60m_full_2child_buckets"]:
        _fail("AGG60_SYMBOL_FULL2_SUM_MISMATCH", "sum(full2) != total")
    if sum(agg60["by_symbol"][s]["active_60m_tail_1child_buckets"] for s in D10_SYMBOLS) != agg60["active_60m_tail_1child_buckets"]:
        _fail("AGG60_SYMBOL_TAIL1_SUM_MISMATCH", "sum(tail1) != total")

    # 5b. conservation (3 layers: expected_slots, observed_bars, decision_base)
    cons = summary["conservation"]
    _assert_exact_keys(
        cons,
        frozenset({
            "by_fold", "by_symbol", "by_year",
            "decision_base_duplicate_keys", "decision_base_rows", "decision_base_unique_keys",
            "expected_slots_data_missing", "expected_slots_halt", "expected_slots_normal_closure",
            "expected_slots_observed", "expected_slots_rows",
            "observed_bad_rows", "observed_bars_rows",
            "observed_own_pre_main_ge2016_rows", "observed_own_pre_main_lt2016_rows",
            "observed_own_pre_main_rows", "observed_post_main_rows",
        }),
        "CONSERVATION_KEYS_MISMATCH",
        "conservation",
    )
    n_dec = _assert_nonneg_int(cons["decision_base_rows"], "cons.decision_base_rows")
    if n_dec <= 0:
        _fail("INVALID_DECISION_BASE_ROWS", str(n_dec))
    if cons["decision_base_unique_keys"] != n_dec or cons["decision_base_duplicate_keys"] != 0:
        _fail("DECISION_BASE_KEY_DUPLICATE", f"uniq={cons['decision_base_unique_keys']} dup={cons['decision_base_duplicate_keys']}")
    for ck in (
        "observed_bars_rows",
        "observed_own_pre_main_rows",
        "observed_own_pre_main_lt2016_rows",
        "observed_own_pre_main_ge2016_rows",
        "observed_post_main_rows",
        "observed_bad_rows",
        "expected_slots_rows",
        "expected_slots_observed",
        "expected_slots_data_missing",
        "expected_slots_halt",
        "expected_slots_normal_closure",
    ):
        _assert_nonneg_int(cons[ck], f"cons.{ck}")
    if set(cons["by_symbol"].keys()) != set(D10_SYMBOLS) or set(cons["by_year"].keys()) != set(YEAR_STRS) or set(cons["by_fold"].keys()) != set(FOLD_NAMES):
        _fail("CONSERVATION_AXIS_KEYS_MISMATCH", "by_symbol/by_year/by_fold keys mismatch")
    for ax_n, ax_d in (("by_symbol", cons["by_symbol"]), ("by_year", cons["by_year"]), ("by_fold", cons["by_fold"])):
        for ak, av in ax_d.items():
            _assert_nonneg_int(av, f"cons.{ax_n}.{ak}")
    if cons["observed_own_pre_main_rows"] != cons["observed_own_pre_main_lt2016_rows"] + cons["observed_own_pre_main_ge2016_rows"]:
        _fail("OBSERVED_PRE_MAIN_SPLIT_ERROR", "lt2016+ge2016 != total_pre")
    if cons["observed_bars_rows"] != cons["observed_own_pre_main_rows"] + n_dec + cons["observed_post_main_rows"] + cons["observed_bad_rows"]:
        _fail("OBSERVED_BARS_CONSERVATION_ERROR", "parts != observed_bars_rows")
    if cons["observed_bad_rows"] != 0:
        _fail("OBSERVED_BAD_ROWS_NONZERO", str(cons["observed_bad_rows"]))
    if cons["expected_slots_observed"] != n_dec:
        _fail("EXPECTED_SLOTS_OBS_NEQ_DECISION_BASE", f"{cons['expected_slots_observed']} != {n_dec}")
    if cons["expected_slots_halt"] != 0:
        _fail("EXPECTED_SLOTS_FABRICATED_HALT", str(cons["expected_slots_halt"]))
    min_dce_lh_days = (cons["by_symbol"]["DCE.lh"] + 7) // 8
    if cons["expected_slots_normal_closure"] < min_dce_lh_days:
        _fail("EXPECTED_SLOTS_NORMAL_CLOSURE_BELOW_DCE_LH_DAYS", f"{cons['expected_slots_normal_closure']} < {min_dce_lh_days}")
    if cons["expected_slots_rows"] != cons["expected_slots_observed"] + cons["expected_slots_data_missing"] + cons["expected_slots_halt"] + cons["expected_slots_normal_closure"]:
        _fail("EXPECTED_SLOTS_CONSERVATION_ERROR", "parts != expected_slots_rows")
    if sum(cons["by_symbol"].values()) != n_dec or sum(cons["by_year"].values()) != n_dec or sum(cons["by_fold"].values()) != n_dec:
        _fail("DECISION_BASE_AXIS_SUM_MISMATCH", "symbol/year/fold sum != decision_base_rows")
    if cons["by_fold"]["train_2016_2019"] != sum(cons["by_year"][str(y)] for y in range(2016, 2020)):
        _fail("TRAIN_FOLD_YEAR_SUM_MISMATCH", "train_2016_2019 != sum(2016..2019)")
    for y in range(2020, 2024):
        if cons["by_fold"][f"val_{y}"] != cons["by_year"][str(y)]:
            _fail("VAL_FOLD_YEAR_MISMATCH", f"val_{y}")
    sym_day_cap = {
        sym_c: (8 if ncm is None else (14 if int(ncm) >= 1260 else 8 + 6 + int(math.ceil(float(ncm) / 30.0))))
        for sym_c, ncm in NIGHT_CLOSE_MINUTES_D10.items()
    }
    max_daily_d10 = sum(sym_day_cap.values())
    yr_cal_days = {str(y_i): (366 if y_i in (2016, 2020) else 365) for y_i in range(2016, 2024)}
    for y_k in YEAR_STRS:
        if cons["by_year"][y_k] > max_daily_d10 * yr_cal_days[y_k]:
            _fail("CONSERVATION_YEAR_EXCEEDS_PHYSICAL_CAP", f"{y_k}: {cons['by_year'][y_k]} > {max_daily_d10 * yr_cal_days[y_k]}")
    # Check 30m <-> 60m active bridge & per-symbol frozen 01c anchors
    b30 = agg60["bridge_30m_to_60m_active"]
    _assert_exact_keys(
        b30,
        frozenset({
            "active_60m_bars", "actual_30m_decision_bars", "bridge_diff", "computed_30m_active_bars",
            "midnight_straddle_30m_active_in_inactive_60m", "midnight_straddle_30m_inactive_in_active_60m",
            "tail_1child_buckets",
        }),
        "AGG60_BRIDGE_KEYS_MISMATCH",
        "aggregation_60m.bridge",
    )
    if b30["active_60m_bars"] != EXPECTED_60M_ACTIVE_BARS:
        _fail("BRIDGE_ACTIVE_60M_MISMATCH", str(b30["active_60m_bars"]))
    for bk in ("active_60m_bars", "tail_1child_buckets", "midnight_straddle_30m_active_in_inactive_60m", "midnight_straddle_30m_inactive_in_active_60m", "computed_30m_active_bars", "actual_30m_decision_bars"):
        _assert_nonneg_int(b30[bk], f"bridge.{bk}")
    post_mid_segs_cap = sum(EXPECTED_01C_SEGMENTS_BY_SYMBOL[sym] for sym in ("INE.sc", "SHFE.ni", "SHFE.sn"))
    if b30["midnight_straddle_30m_active_in_inactive_60m"] > post_mid_segs_cap or b30["midnight_straddle_30m_inactive_in_active_60m"] > post_mid_segs_cap:
        _fail("BRIDGE_STRADDLE_EXCEEDS_SEGMENTS", str(b30))
    if b30["tail_1child_buckets"] != agg60["active_60m_tail_1child_buckets"]:
        _fail("BRIDGE_TAIL1_MISMATCH", f"{b30['tail_1child_buckets']} != {agg60['active_60m_tail_1child_buckets']}")
    calc_30 = 2 * EXPECTED_60M_ACTIVE_BARS - b30["tail_1child_buckets"] + b30["midnight_straddle_30m_active_in_inactive_60m"] - b30["midnight_straddle_30m_inactive_in_active_60m"]
    if calc_30 != n_dec or b30["computed_30m_active_bars"] != n_dec or b30["actual_30m_decision_bars"] != n_dec or b30["bridge_diff"] != 0:
        _fail("BRIDGE_30M_60M_MISMATCH", f"calc={calc_30} n_dec={n_dec} b30={b30}")
    sym_pos_straddle_sum = 0
    sym_neg_straddle_sum = 0
    _agg60_sym_keys = frozenset({
        "active_60m_full_2child_buckets", "active_60m_tail_1child_buckets", "decision_30m_bars",
        "native_60m_active_bars", "parity_01c_active_60m", "parity_01c_diff",
        "reagg_60m_active_bars", "segments_count", "unexplained_diff_count",
    })
    if set(agg60["parity_with_01c_coverage_by_fold"]["by_symbol"].keys()) != set(D10_SYMBOLS):
        _fail("AGG60_01C_PARITY_BY_SYMBOL_KEYS_MISMATCH", str(sorted(agg60["parity_with_01c_coverage_by_fold"]["by_symbol"].keys())))
    for s in D10_SYMBOLS:
        sb = agg60["by_symbol"][s]
        _assert_exact_keys(sb, _agg60_sym_keys, "AGG60_SYM_KEYS_MISMATCH", f"agg60.{s}")
        if sb["segments_count"] != EXPECTED_01C_SEGMENTS_BY_SYMBOL[s]:
            _fail("AGG60_01C_SYM_SEGMENTS_ANCHOR_MISMATCH", f"{s}: {sb['segments_count']} != {EXPECTED_01C_SEGMENTS_BY_SYMBOL[s]}")
        if (
            sb["reagg_60m_active_bars"] != EXPECTED_01C_60M_ACTIVE_BY_SYMBOL[s]
            or sb["native_60m_active_bars"] != EXPECTED_01C_60M_ACTIVE_BY_SYMBOL[s]
            or sb["parity_01c_active_60m"] != EXPECTED_01C_60M_ACTIVE_BY_SYMBOL[s]
        ):
            _fail("AGG60_01C_SYM_60M_ANCHOR_MISMATCH", f"{s}: {sb['reagg_60m_active_bars']} != {EXPECTED_01C_60M_ACTIVE_BY_SYMBOL[s]}")
        _assert_nonneg_int(sb["active_60m_full_2child_buckets"], f"agg60.{s}.full2")
        _assert_nonneg_int(sb["active_60m_tail_1child_buckets"], f"agg60.{s}.tail1")
        _assert_nonneg_int(sb["decision_30m_bars"], f"agg60.{s}.dec30")
        if sb["decision_30m_bars"] != cons["by_symbol"][s]:
            _fail("AGG60_SYM_30M_VS_CONSERVATION_MISMATCH", f"{s}: {sb['decision_30m_bars']} != {cons['by_symbol'][s]}")
        if sb["active_60m_full_2child_buckets"] + sb["active_60m_tail_1child_buckets"] != sb["reagg_60m_active_bars"]:
            _fail("AGG60_SYM_BUCKET_CONSERVATION_ERROR", s)
        delta_sym_30 = sb["decision_30m_bars"] - (2 * sb["active_60m_full_2child_buckets"] + sb["active_60m_tail_1child_buckets"])
        ncm_s = NIGHT_CLOSE_MINUTES_D10[s]
        is_post_midnight_sym = (ncm_s is not None and int(ncm_s) < 360)
        if not is_post_midnight_sym and delta_sym_30 != 0:
            _fail("AGG60_NON_POST_MIDNIGHT_SYM_STRADDLE_NONZERO", f"{s}: delta={delta_sym_30}")
        if abs(delta_sym_30) > sb["segments_count"]:
            _fail("AGG60_SYM_BRIDGE_EXCEEDS_SEGMENTS", f"{s}: delta={delta_sym_30} segs={sb['segments_count']}")
        if delta_sym_30 > 0:
            sym_pos_straddle_sum += delta_sym_30
        elif delta_sym_30 < 0:
            sym_neg_straddle_sum += (-delta_sym_30)
        if sb["parity_01c_diff"] != 0 or sb["unexplained_diff_count"] != 0:
            _fail("AGG60_SYM_PARITY_ERROR", s)
        p01 = agg60["parity_with_01c_coverage_by_fold"]["by_symbol"][s]
        _assert_exact_keys(p01, frozenset({"actual_reagg_60m", "diff", "expected_01c"}), "AGG60_01C_PARITY_CELL_KEYS_MISMATCH", s)
        if p01["expected_01c"] != EXPECTED_01C_60M_ACTIVE_BY_SYMBOL[s] or p01["actual_reagg_60m"] != EXPECTED_01C_60M_ACTIVE_BY_SYMBOL[s] or p01["diff"] != 0:
            _fail("AGG60_01C_PARITY_CELL_MISMATCH", s)
    if sym_pos_straddle_sum > b30["midnight_straddle_30m_active_in_inactive_60m"] or sym_neg_straddle_sum > b30["midnight_straddle_30m_inactive_in_active_60m"]:
        _fail("AGG60_SYM_BRIDGE_EXCEEDS_GLOBAL_STRADDLES", f"pos={sym_pos_straddle_sum} neg={sym_neg_straddle_sum} b30={b30}")

    # 5c. ma_coverage (full 11 MAs x 4 levels, cross-period & readiness monotonicity, rates, HOLD <60%, cross-axis, 2016 sensitivity)
    mac = summary["ma_coverage"]
    _assert_exact_keys(mac, frozenset({"coverage_hold_threshold", "primary", "warmup_sensitivity_2016"}), "MA_TOP_KEYS_MISMATCH", "ma_coverage")
    _assert_exact_keys(
        mac["primary"],
        frozenset({
            "by_fold", "by_segment_distribution", "by_symbol", "by_year",
            "full_vs_intersection_denominator", "loss_attribution_for_non_all_11_value_bars", "overall",
        }),
        "MA_PRIMARY_KEYS_MISMATCH",
        "ma_coverage.primary",
    )
    ma_ov = mac["primary"]["overall"]
    pair_max_ma = {
        "P_3_5_10": "MA10",
        "P_20_35": "MA35",
        "P_50_60": "MA60",
        "P_120_168": "MA168",
        "P_300_600": "MA600",
    }
    _ma_scope_keys = frozenset({"all_11_ma", "by_layer", "by_ma", "by_pair", "ma300_solo_without_ma600", "total_decision_bars"})
    _ma_stat_keys = frozenset({"count", "rate", "hold_lt_60pct"})

    def _verify_ma_scope(node: Dict[str, Any], exp_denom: int, label: str, max_segs_step: Optional[int] = None) -> None:
        _assert_exact_keys(node, _ma_scope_keys, "MA_SCOPE_KEYS_MISMATCH", label)
        if node["total_decision_bars"] != exp_denom:
            _fail("MA_SCOPE_DENOM_MISMATCH", f"{label}: {node['total_decision_bars']} != {exp_denom}")
        if set(node["by_ma"].keys()) != {f"MA{p}" for p in MA_PERIODS}:
            _fail("MA_BY_MA_KEYS_MISMATCH", label)
        if set(node["by_pair"].keys()) != set(MA_PAIRS.keys()):
            _fail("MA_BY_PAIR_KEYS_MISMATCH", label)
        if set(node["by_layer"].keys()) != set(MA_LAYERS.keys()):
            _fail("MA_BY_LAYER_KEYS_MISMATCH", label)
        if set(node["all_11_ma"].keys()) != set(MA_READINESS_OFFSETS.keys()):
            _fail("MA_ALL11_KEYS_MISMATCH", label)
        for p in MA_PERIODS:
            pk = f"MA{p}"
            m = node["by_ma"][pk]
            _assert_exact_keys(m, frozenset(MA_READINESS_OFFSETS.keys()), "MA_LEVEL_KEYS_MISMATCH", f"{label}.{pk}")
            c_v = _assert_nonneg_int(m["ma_value_ready"]["count"], f"{label}.{pk}.val")
            c_h = _assert_nonneg_int(m["ma_history32_ready"]["count"], f"{label}.{pk}.h32")
            c_d1 = _assert_nonneg_int(m["ma_d1_history32_ready"]["count"], f"{label}.{pk}.d1")
            c_d2 = _assert_nonneg_int(m["ma_d2_history32_ready"]["count"], f"{label}.{pk}.d2")
            if not (exp_denom >= c_v >= c_h >= c_d1 >= c_d2 >= 0):
                _fail("MA_READINESS_MONOTONICITY_BROKEN", f"{label}.{pk}: {c_v},{c_h},{c_d1},{c_d2}")
            for lvl in MA_READINESS_OFFSETS:
                _assert_exact_keys(m[lvl], _ma_stat_keys, "MA_STAT_KEYS_MISMATCH", f"{label}.{pk}.{lvl}")
                cnt = m[lvl]["count"]
                _assert_rate(cnt, exp_denom, m[lvl]["rate"], f"{label}.{pk}.{lvl}")
                exp_hold = ((float(cnt) / float(exp_denom)) < MA_COVERAGE_HOLD_THRESHOLD) if exp_denom > 0 else True
                if m[lvl]["hold_lt_60pct"] is not exp_hold:
                    _fail("MA_HOLD_FLAG_MISMATCH", f"{label}.{pk}.{lvl}")
        # Unified T = period + offset exact equality (e.g. MA3.d1 == MA35.val at T=35, MA3.d2 == MA5.h32 at T=36), T=1->T=3 anchor & monotonicity
        unified_pts = [(1, 0, "base", exp_denom)] + sorted(
            (p + off, p, lvl, node["by_ma"][f"MA{p}"][lvl]["count"])
            for p in MA_PERIODS
            for lvl, off in MA_READINESS_OFFSETS.items()
        )
        for idx_u in range(1, len(unified_pts)):
            t1, p1, l1, c1 = unified_pts[idx_u - 1]
            t2, p2, l2, c2 = unified_pts[idx_u]
            if t1 == t2:
                if c1 != c2:
                    _fail("MA_UNIFIED_THRESHOLD_EQUALITY_BROKEN", f"{label}: T={t1} MA{p1}.{l1}({c1}) != MA{p2}.{l2}({c2})")
            else:
                if c2 > c1:
                    _fail("MA_UNIFIED_THRESHOLD_NON_MONOTONIC", f"{label}: T={t2}({c2}) > T={t1}({c1})")
                if max_segs_step is not None and (c1 - c2) > (t2 - t1) * max_segs_step:
                    _fail("MA_UNIFIED_THRESHOLD_STEP_DROP_EXCEEDS_SEGS", f"{label}: T={t1}->{t2} drop={c1 - c2} > {(t2 - t1) * max_segs_step}")
        # Structural pair/layer/all_11 equalities (all MAs share identical continuous valid-bar streak)
        for pname, max_ma in pair_max_ma.items():
            pv = node["by_pair"][pname]
            _assert_exact_keys(pv, frozenset({"value", "d2_history32"}), "MA_PAIR_SUBKEYS_MISMATCH", f"{label}.{pname}")
            if pv["value"]["count"] != node["by_ma"][max_ma]["ma_value_ready"]["count"]:
                _fail("MA_PAIR_VALUE_STRUCTURAL_MISMATCH", f"{label}.{pname} != {max_ma}")
            if pv["d2_history32"]["count"] != node["by_ma"][max_ma]["ma_d2_history32_ready"]["count"]:
                _fail("MA_PAIR_D2_STRUCTURAL_MISMATCH", f"{label}.{pname} != {max_ma}")
            for sub_k in ("value", "d2_history32"):
                _assert_exact_keys(pv[sub_k], _ma_stat_keys, "MA_PAIR_STAT_KEYS_MISMATCH", f"{label}.{pname}.{sub_k}")
                _assert_rate(pv[sub_k]["count"], exp_denom, pv[sub_k]["rate"], f"{label}.pair.{pname}.{sub_k}")
                exp_h = ((float(pv[sub_k]["count"]) / float(exp_denom)) < MA_COVERAGE_HOLD_THRESHOLD) if exp_denom > 0 else True
                if pv[sub_k]["hold_lt_60pct"] is not exp_h:
                    _fail("MA_PAIR_HOLD_MISMATCH", f"{label}.{pname}.{sub_k}")
        layer_max_ma = {"L1_FAST": "MA10", "L2_CORE": "MA60", "L3_STRUCT": "MA168", "L4_RIVER": "MA600"}
        for lname, max_ma in layer_max_ma.items():
            lv = node["by_layer"][lname]
            _assert_exact_keys(lv, frozenset({"value", "d2_history32"}), "MA_LAYER_SUBKEYS_MISMATCH", f"{label}.{lname}")
            if lv["value"]["count"] != node["by_ma"][max_ma]["ma_value_ready"]["count"]:
                _fail("MA_LAYER_VALUE_STRUCTURAL_MISMATCH", f"{label}.{lname} != {max_ma}")
            if lv["d2_history32"]["count"] != node["by_ma"][max_ma]["ma_d2_history32_ready"]["count"]:
                _fail("MA_LAYER_D2_STRUCTURAL_MISMATCH", f"{label}.{lname} != {max_ma}")
            for sub_k in ("value", "d2_history32"):
                _assert_exact_keys(lv[sub_k], _ma_stat_keys, "MA_LAYER_STAT_KEYS_MISMATCH", f"{label}.{lname}.{sub_k}")
                _assert_rate(lv[sub_k]["count"], exp_denom, lv[sub_k]["rate"], f"{label}.layer.{lname}.{sub_k}")
                exp_h = ((float(lv[sub_k]["count"]) / float(exp_denom)) < MA_COVERAGE_HOLD_THRESHOLD) if exp_denom > 0 else True
                if lv[sub_k]["hold_lt_60pct"] is not exp_h:
                    _fail("MA_LAYER_HOLD_MISMATCH", f"{label}.{lname}.{sub_k}")
        for lvl in MA_READINESS_OFFSETS:
            av = node["all_11_ma"][lvl]
            _assert_exact_keys(av, _ma_stat_keys, "MA_ALL11_STAT_KEYS_MISMATCH", f"{label}.all_11.{lvl}")
            if av["count"] != node["by_ma"]["MA600"][lvl]["count"]:
                _fail("MA_ALL11_NEQ_MA600", f"{label}.all_11_ma.{lvl}")
            _assert_rate(av["count"], exp_denom, av["rate"], f"{label}.all_11_ma.{lvl}")
            exp_h = ((float(av["count"]) / float(exp_denom)) < MA_COVERAGE_HOLD_THRESHOLD) if exp_denom > 0 else True
            if av["hold_lt_60pct"] is not exp_h:
                _fail("MA_ALL11_HOLD_MISMATCH", f"{label}.all_11_ma.{lvl}")
        solo = node["ma300_solo_without_ma600"]
        _assert_exact_keys(solo, frozenset({"count", "rate"}), "MA_SOLO_KEYS_MISMATCH", f"{label}.ma300_solo")
        _assert_nonneg_int(solo["count"], f"{label}.ma300_solo")
        if solo["count"] != node["by_ma"]["MA300"]["ma_value_ready"]["count"] - node["by_pair"]["P_300_600"]["value"]["count"]:
            _fail("MA300_SOLO_IDENTITY_BROKEN", f"{label}: solo != MA300 - P_300_600")
        _assert_rate(solo["count"], exp_denom, solo["rate"], f"{label}.ma300_solo")

    dg_cnt = _assert_nonneg_int(summary["relay_summary"]["event_type_counts"].get("DOWNGRADE"), "relay.ev.DOWNGRADE")
    zero_dg_bad = (dg_cnt == 0 and cons["observed_bad_rows"] == 0)
    _assert_exact_keys(mac["primary"]["by_symbol"], frozenset(D10_SYMBOLS), "MA_BY_SYMBOL_KEYS_MISMATCH", "ma.primary.by_symbol")
    _assert_exact_keys(mac["primary"]["by_year"], frozenset(YEAR_STRS), "MA_BY_YEAR_KEYS_MISMATCH", "ma.primary.by_year")
    _assert_exact_keys(mac["primary"]["by_fold"], frozenset(FOLD_NAMES), "MA_BY_FOLD_KEYS_MISMATCH", "ma.primary.by_fold")
    _verify_ma_scope(ma_ov, n_dec, "ma.overall", max_segs_step=(EXPECTED_MAIN_SEGMENTS_COUNT + dg_cnt))
    for s in D10_SYMBOLS:
        _verify_ma_scope(
            mac["primary"]["by_symbol"][s], cons["by_symbol"][s], f"ma.sym.{s}",
            max_segs_step=(EXPECTED_01C_SEGMENTS_BY_SYMBOL[s] + dg_cnt),
        )
    for y in YEAR_STRS:
        _verify_ma_scope(mac["primary"]["by_year"][y], cons["by_year"][y], f"ma.yr.{y}", max_segs_step=(EXPECTED_MAIN_SEGMENTS_COUNT + dg_cnt))
    for f in FOLD_NAMES:
        _verify_ma_scope(mac["primary"]["by_fold"][f], cons["by_fold"][f], f"ma.fold.{f}", max_segs_step=(EXPECTED_MAIN_SEGMENTS_COUNT + dg_cnt))

    # Cross-axis sums for ALL 11 MAs x ALL 4 readiness levels
    for p in MA_PERIODS:
        pk = f"MA{p}"
        for lvl in MA_READINESS_OFFSETS:
            ov_c = ma_ov["by_ma"][pk][lvl]["count"]
            if (
                sum(mac["primary"]["by_symbol"][s]["by_ma"][pk][lvl]["count"] for s in D10_SYMBOLS) != ov_c
                or sum(mac["primary"]["by_year"][y]["by_ma"][pk][lvl]["count"] for y in YEAR_STRS) != ov_c
                or sum(mac["primary"]["by_fold"][f]["by_ma"][pk][lvl]["count"] for f in FOLD_NAMES) != ov_c
            ):
                _fail("MA_CROSS_AXIS_SUM_MISMATCH", f"{pk}.{lvl}")
            if mac["primary"]["by_fold"]["train_2016_2019"]["by_ma"][pk][lvl]["count"] != sum(
                mac["primary"]["by_year"][str(y)]["by_ma"][pk][lvl]["count"] for y in range(2016, 2020)
            ):
                _fail("MA_TRAIN_FOLD_YEAR_MISMATCH", f"{pk}.{lvl}")
            for y in range(2020, 2024):
                if mac["primary"]["by_fold"][f"val_{y}"]["by_ma"][pk][lvl]["count"] != mac["primary"]["by_year"][str(y)]["by_ma"][pk][lvl]["count"]:
                    _fail("MA_VAL_FOLD_YEAR_MISMATCH", f"{pk}.{lvl}.val_{y}")

    if mac.get("coverage_hold_threshold") != MA_COVERAGE_HOLD_THRESHOLD:
        _fail("MA_HOLD_THRESHOLD_MISMATCH", str(mac.get("coverage_hold_threshold")))
    bsd = mac["primary"]["by_segment_distribution"]
    _assert_exact_keys(bsd, frozenset({"segments_count", "all_11_value_rate_quantiles", "ma600_value_rate_quantiles"}), "MA_SEG_DIST_KEYS_MISMATCH", "ma.seg_dist")
    if bsd["segments_count"] != EXPECTED_MAIN_SEGMENTS_COUNT:
        _fail("MA_SEGMENT_DIST_COUNT_NEQ_331", str(bsd["segments_count"]))
    for qk in ("all_11_value_rate_quantiles", "ma600_value_rate_quantiles"):
        _assert_quantile_dict(bsd[qk], f"ma.seg_dist.{qk}", pct_keys=("p05", "p25", "p50", "p75", "p95"), min_bound=0.0, max_bound=1.0, exact_count=EXPECTED_MAIN_SEGMENTS_COUNT)
    if bsd["all_11_value_rate_quantiles"] != bsd["ma600_value_rate_quantiles"]:
        _fail("MA_SEGMENT_DIST_ALL11_NEQ_MA600", "all_11_value_rate_quantiles != ma600_value_rate_quantiles")
    ov_all11_r = float(ma_ov["all_11_ma"]["ma_value_ready"]["rate"])
    seg_q = bsd["all_11_value_rate_quantiles"]
    sym_all11_rates = [float(mac["primary"]["by_symbol"][s]["all_11_ma"]["ma_value_ready"]["rate"]) for s in D10_SYMBOLS]
    if not (float(seg_q["min"]) - 1e-7 <= min(sym_all11_rates) and max(sym_all11_rates) <= float(seg_q["max"]) + 1e-7):
        _fail("MA_SEGMENT_DIST_SYM_BRACKET_BROKEN", f"sym_rates=[{min(sym_all11_rates):.6f},{max(sym_all11_rates):.6f}] not in [{seg_q['min']},{seg_q['max']}]")
    if not (float(seg_q["min"]) - 1e-7 <= ov_all11_r <= float(seg_q["max"]) + 1e-7):
        _fail("MA_SEGMENT_DIST_BRACKET_BROKEN", f"ov_rate={ov_all11_r} not in [{seg_q['min']}, {seg_q['max']}]")
    if ov_all11_r > 0.0 and float(seg_q["mean"]) <= 0.0:
        _fail("MA_SEGMENT_DIST_ZERO_MEAN_WHEN_POS_COVERAGE", str(seg_q))
    if ov_all11_r < 1.0 and float(seg_q["min"]) >= 1.0 - 1e-9:
        _fail("MA_SEGMENT_DIST_MIN1_WHEN_LT100_COVERAGE", str(seg_q))
    n_reach_600 = _assert_nonneg_int(summary["relay_summary"]["first_ready_active_bar_offset_quantiles_by_tier"]["MA300_600"]["count"], "relay.MA300_600.count")
    n_zero_seg = EXPECTED_MAIN_SEGMENTS_COUNT - n_reach_600
    if n_zero_seg > 0 and float(seg_q["min"]) > 1e-9:
        _fail("MA_SEGMENT_DIST_MIN_NONZERO_WITH_UNREACHED_SEGMENTS", f"n_zero={n_zero_seg} min={seg_q['min']}")
    if n_zero_seg == 0 and float(seg_q["min"]) <= 1e-9:
        _fail("MA_SEGMENT_DIST_MIN_ZERO_WHEN_ALL_SEGMENTS_REACHED", f"n_reach={n_reach_600} min={seg_q['min']}")
    if float(seg_q["mean"]) > float(n_reach_600) / float(EXPECTED_MAIN_SEGMENTS_COUNT) + 1e-6:
        _fail("MA_SEGMENT_DIST_MEAN_EXCEEDS_REACHED_FRAC", f"mean={seg_q['mean']} > {n_reach_600}/{EXPECTED_MAIN_SEGMENTS_COUNT}")
    for p_f, pk_z in ((0.05, "p05"), (0.25, "p25"), (0.50, "p50"), (0.75, "p75"), (0.95, "p95")):
        if n_zero_seg > int(math.ceil(p_f * (EXPECTED_MAIN_SEGMENTS_COUNT - 1))) and float(seg_q[pk_z]) > 1e-9:
            _fail("MA_SEGMENT_DIST_ZERO_QUANTILE_IMPOSSIBLE", f"{pk_z}={seg_q[pk_z]} n_zero={n_zero_seg}")
        if float(seg_q[pk_z]) <= 1e-9 and n_zero_seg < int(math.floor(p_f * (EXPECTED_MAIN_SEGMENTS_COUNT - 1))) + 1:
            _fail("MA_SEGMENT_DIST_ZERO_QUANTILE_EXCEEDS_UNREACHED", f"{pk_z}=0 n_zero={n_zero_seg}")
    # Cross-bind segment rate == 1.0 count against relay MA300_600 zero-offset segment count
    fq_600_pre = summary["relay_summary"]["first_ready_active_bar_offset_quantiles_by_tier"]["MA300_600"]
    _assert_quantile_dict(fq_600_pre, "relay.first_ready.MA300_600.pre", pct_keys=("p05", "p25", "p50", "p75", "p95"), min_bound=0.0, max_count=EXPECTED_MAIN_SEGMENTS_COUNT)
    n_full_lb = max(0, n_reach_600 - _q_upper_gt0(fq_600_pre) - dg_cnt)
    n_full_ub = n_reach_600 - _q_lower_gt0(fq_600_pre)
    if _q_upper_ge(seg_q, 1.0) < n_full_lb:
        _fail("MA_SEGMENT_DIST_FULL100_BELOW_RELAY_LB", f"ub_seg={_q_upper_ge(seg_q, 1.0)} < n_full_lb={n_full_lb}")
    if _q_lower_ge(seg_q, 1.0) > n_full_ub:
        _fail("MA_SEGMENT_DIST_FULL100_EXCEEDS_RELAY_UB", f"lb_seg={_q_lower_ge(seg_q, 1.0)} > n_full_ub={n_full_ub}")
    if float(seg_q["mean"]) < float(n_full_lb) / float(EXPECTED_MAIN_SEGMENTS_COUNT) - 1e-6:
        _fail("MA_SEGMENT_DIST_MEAN_BELOW_FULL100_LB", f"mean={seg_q['mean']} < {n_full_lb}/{EXPECTED_MAIN_SEGMENTS_COUNT}")
    if zero_dg_bad:
        if _q_lower_lt(seg_q, 1.0 / 600.0) > n_zero_seg:
            _fail("MA_SEGMENT_DIST_REACHING_RATE_BELOW_1_OVER_600", f"lt_1_600={_q_lower_lt(seg_q, 1.0 / 600.0)} > n_zero={n_zero_seg}")
        sum_off_600_bud = float(fq_600_pre["mean"]) * int(fq_600_pre["count"]) if fq_600_pre["count"] > 0 else 0.0
        for pk_b in ("p05", "p25", "p50", "p75", "p95"):
            rv_b = float(seg_q[pk_b])
            if 0.0 < rv_b < 1.0 - 1e-9:
                cnt_r_le = max(0, _q_lower_le(seg_q, rv_b) - n_zero_seg)
                min_nr_b = cnt_r_le * int(math.ceil((1.0 - rv_b) / rv_b - 1e-9))
                if float(min_nr_b) > sum_off_600_bud + 1.0:
                    _fail("MA_SEGMENT_DIST_NONREADY_BUDGET_EXCEEDED", f"{pk_b}={rv_b} cnt={cnt_r_le} req_nr={min_nr_b} > {sum_off_600_bud:.1f}")

    loss_attr = mac["primary"]["loss_attribution_for_non_all_11_value_bars"]
    _assert_exact_keys(
        loss_attr,
        frozenset({"total_non_all_11_bars", "rollover_warmup_loss", "gap_reset_loss", "late_publish_loss", "initial_short_history_loss"}),
        "MA_LOSS_KEYS_MISMATCH",
        "ma.loss_attribution",
    )
    for lk in ("total_non_all_11_bars", "rollover_warmup_loss", "gap_reset_loss", "late_publish_loss", "initial_short_history_loss"):
        _assert_nonneg_int(loss_attr[lk], f"ma.loss.{lk}")
    if loss_attr["total_non_all_11_bars"] != n_dec - ma_ov["all_11_ma"]["ma_value_ready"]["count"]:
        _fail("MA_LOSS_TOTAL_MISMATCH", str(loss_attr))
    if loss_attr["rollover_warmup_loss"] + loss_attr["gap_reset_loss"] + loss_attr["late_publish_loss"] + loss_attr["initial_short_history_loss"] != loss_attr["total_non_all_11_bars"]:
        _fail("MA_LOSS_PARTS_MISMATCH", str(loss_attr))
    # Unconditional loss-attribution physical bounds (never disarmed by setting gap_reset_loss > 0)
    if loss_attr["late_publish_loss"] != 0:
        _fail("MA_LOSS_LATE_PUBLISH_NONZERO_IN_ARCHIVE", str(loss_attr["late_publish_loss"]))
    if loss_attr["initial_short_history_loss"] > EXPECTED_D10_SYMBOL_COUNT * 599:
        _fail("MA_LOSS_INITIAL_EXCEEDS_10X599", str(loss_attr["initial_short_history_loss"]))
    if loss_attr["rollover_warmup_loss"] > (EXPECTED_MAIN_SEGMENTS_COUNT - EXPECTED_D10_SYMBOL_COUNT) * 599:
        _fail("MA_LOSS_ROLLOVER_EXCEEDS_321X599", str(loss_attr["rollover_warmup_loss"]))
    rsd_pre = _assert_nonneg_int(summary["relay_summary"]["roll_step_downs_total"], "relay.roll_step_downs_pre")
    if loss_attr["rollover_warmup_loss"] + loss_attr["gap_reset_loss"] < rsd_pre:
        _fail("MA_LOSS_ROLLOVER_LT_ROLL_STEP_DOWNS", f"{loss_attr['rollover_warmup_loss']}+{loss_attr['gap_reset_loss']} < {rsd_pre}")
    # Unconditional parameterized bounds as a function of dg_cnt & re_ready_cnt (never disarmed by DOWNGRADE >= 1!)
    rr_cnt_pre = _assert_nonneg_int(summary["relay_summary"]["event_type_counts"].get("RE_READY"), "relay.ev.RE_READY")
    min_rr_gap_loss = 0
    if dg_cnt > 0:
        if rr_cnt_pre > 5 * dg_cnt:
            _fail("RELAY_RE_READY_EXCEEDS_DOWNGRADES", f"rr={rr_cnt_pre} dg={dg_cnt}")
        _lb_tier = (1, 10, 35, 60, 168, 599)
        q_rr, r_rr = divmod(rr_cnt_pre, dg_cnt)
        min_rr_gap_loss = (dg_cnt - r_rr) * _lb_tier[q_rr] + (r_rr * _lb_tier[q_rr + 1] if r_rr > 0 else 0)
    sum_off_600_pre = float(fq_600_pre["mean"]) * int(fq_600_pre["count"]) if fq_600_pre["count"] > 0 else 0.0
    if float(loss_attr["rollover_warmup_loss"] + loss_attr["initial_short_history_loss"]) > sum_off_600_pre + float(n_zero_seg * 599) + 0.05:
        _fail("MA_LOSS_NON_GAP_EXCEEDS_FIRST_READY_CAP", f"roll+init={loss_attr['rollover_warmup_loss'] + loss_attr['initial_short_history_loss']} > {sum_off_600_pre + n_zero_seg * 599:.2f}")
    min_gap_reset_lb = max(float(dg_cnt), float(min_rr_gap_loss), float(loss_attr["total_non_all_11_bars"]) - sum_off_600_pre - float(n_zero_seg * 599))
    if float(loss_attr["gap_reset_loss"]) < min_gap_reset_lb - 0.05:
        _fail("MA_LOSS_GAP_RESET_LT_DOWNGRADE", f"gap_reset={loss_attr['gap_reset_loss']} < lb={min_gap_reset_lb:.2f} (dg={dg_cnt}, rr={rr_cnt_pre})")
    if loss_attr["total_non_all_11_bars"] > (EXPECTED_MAIN_SEGMENTS_COUNT + dg_cnt) * 599:
        _fail("MA_LOSS_TOTAL_EXCEEDS_RUNS_X599", f"{loss_attr['total_non_all_11_bars']} > {(EXPECTED_MAIN_SEGMENTS_COUNT + dg_cnt) * 599}")
    if loss_attr["rollover_warmup_loss"] > 599 * (rsd_pre + n_zero_seg + dg_cnt):
        _fail("MA_LOSS_ROLLOVER_EXCEEDS_STEP_DOWNS_CAP", f"roll={loss_attr['rollover_warmup_loss']} rsd={rsd_pre} n_zero={n_zero_seg} dg={dg_cnt}")
    min_rsd_lb = max(0, int(math.ceil(float(loss_attr["rollover_warmup_loss"]) / 599.0)) - n_zero_seg - dg_cnt)
    if rsd_pre < min_rsd_lb:
        _fail("RELAY_ROLL_STEP_DOWNS_BELOW_PIGEONHOLE_LB", f"{rsd_pre} < {min_rsd_lb}")
    fvi = mac["primary"]["full_vs_intersection_denominator"]
    _assert_exact_keys(
        fvi,
        frozenset({
            "full_decision_base_bars", "all_11_value_intersection_bars", "all_11_d2_intersection_bars",
            "value_intersection_loss_bars", "d2_intersection_loss_bars",
        }),
        "MA_FVI_KEYS_MISMATCH",
        "ma.full_vs_intersection",
    )
    if (
        fvi["full_decision_base_bars"] != n_dec
        or fvi["all_11_value_intersection_bars"] != ma_ov["all_11_ma"]["ma_value_ready"]["count"]
        or fvi["all_11_d2_intersection_bars"] != ma_ov["all_11_ma"]["ma_d2_history32_ready"]["count"]
        or fvi["value_intersection_loss_bars"] != n_dec - fvi["all_11_value_intersection_bars"]
        or fvi["d2_intersection_loss_bars"] != n_dec - fvi["all_11_d2_intersection_bars"]
    ):
        _fail("MA_FULL_VS_INTERSECTION_MISMATCH", str(fvi))

    # 2016 sensitivity checks (bound tightly to by_year["2016"], conservation, timestamps & delays)
    sens16 = mac["warmup_sensitivity_2016"]
    _assert_exact_keys(
        sens16,
        frozenset({"by_ma_d2", "by_ma_value", "by_pair_value", "by_symbol_2016", "decision_bars_2016", "truncated_pre_2016_own_warmup_bars"}),
        "SENS2016_KEYS_MISMATCH",
        "ma.sens16",
    )
    n_2016 = cons["by_year"]["2016"]
    if sens16["decision_bars_2016"] != n_2016:
        _fail("SENS2016_DENOM_MISMATCH", f"{sens16['decision_bars_2016']} != {n_2016}")
    trunc_lt16 = _assert_nonneg_int(sens16["truncated_pre_2016_own_warmup_bars"], "sens16.truncated")
    if trunc_lt16 != cons["observed_own_pre_main_lt2016_rows"]:
        _fail("SENS2016_TRUNCATED_VS_LT2016_MISMATCH", f"{trunc_lt16} != {cons['observed_own_pre_main_lt2016_rows']}")
    _sens_entry_keys = frozenset({
        "diff_count", "diff_rate", "first_ready_delay_sec",
        "primary_count", "primary_first_ready_close_ts", "primary_rate",
        "sensitivity_count", "sensitivity_first_ready_close_ts", "sensitivity_rate",
    })

    def _verify_sens_entry(d: Dict[str, Any], denom: int, label: str, max_diff: int) -> None:
        _assert_exact_keys(d, _sens_entry_keys, "SENS2016_ENTRY_KEYS_MISMATCH", label)
        pc = _assert_nonneg_int(d["primary_count"], f"{label}.pri")
        sc = _assert_nonneg_int(d["sensitivity_count"], f"{label}.sens")
        dc = _assert_nonneg_int(d["diff_count"], f"{label}.diff")
        if dc != pc - sc or pc < sc or dc > max_diff:
            _fail("SENS2016_DIFF_INVALID", f"{label}: {d} max_diff={max_diff}")
        _assert_rate(pc, denom, d["primary_rate"], f"{label}.pri")
        _assert_rate(sc, denom, d["sensitivity_rate"], f"{label}.sens")
        dr = _assert_finite_num(d["diff_rate"], f"{label}.diff_rate")
        if abs(dr - (float(d["primary_rate"]) - float(d["sensitivity_rate"]))) > 1e-7:
            _fail("SENS2016_DIFF_RATE_MISMATCH", label)
        p_ts = d["primary_first_ready_close_ts"]
        s_ts = d["sensitivity_first_ready_close_ts"]
        delay = d["first_ready_delay_sec"]
        if pc == 0:
            if p_ts is not None or s_ts is not None or delay is not None:
                _fail("SENS2016_NONNULL_TS_ON_ZERO_PRIMARY", label)
        else:
            if not is_strict_int(p_ts) or not (D_START_2016_SHANGHAI_SEC <= p_ts < YEAR_START_SHANGHAI[2017]):
                _fail("SENS2016_PRIMARY_TS_OUT_OF_2016", f"{label}: {p_ts}")
            if sc == 0:
                if s_ts is not None or delay is not None:
                    _fail("SENS2016_NONNULL_TS_ON_ZERO_SENS", label)
            else:
                if not is_strict_int(s_ts) or not (p_ts <= s_ts < YEAR_START_SHANGHAI[2017]):
                    _fail("SENS2016_SENS_TS_INVALID", f"{label}: p={p_ts} s={s_ts}")
                if not is_strict_int(delay) or delay != (s_ts - p_ts):
                    _fail("SENS2016_DELAY_MISMATCH", f"{label}: delay={delay} != {s_ts - p_ts}")
            if dc == 0 and (s_ts != p_ts or delay != 0):
                _fail("SENS2016_NONZERO_DELAY_WHEN_ZERO_DIFF", f"{label}: p={p_ts} s={s_ts} delay={delay}")

    yr16_ma = mac["primary"]["by_year"]["2016"]
    _assert_exact_keys(sens16["by_ma_value"], frozenset(f"MA{p}" for p in MA_PERIODS), "SENS2016_BY_MA_VALUE_KEYS_MISMATCH", "sens16.by_ma_value")
    _assert_exact_keys(sens16["by_ma_d2"], frozenset(f"MA{p}" for p in MA_PERIODS), "SENS2016_BY_MA_D2_KEYS_MISMATCH", "sens16.by_ma_d2")
    _assert_exact_keys(sens16["by_pair_value"], frozenset(MA_PAIRS.keys()), "SENS2016_BY_PAIR_VALUE_KEYS_MISMATCH", "sens16.by_pair_value")
    if set(sens16["by_symbol_2016"].keys()) != set(D10_SYMBOLS):
        _fail("SENS2016_SYM_KEYS_MISMATCH", str(sorted(sens16["by_symbol_2016"].keys())))
    active_2016_segs_cap = sum(
        EXPECTED_01C_SEGMENTS_BY_SYMBOL[sym_k]
        for sym_k in D10_SYMBOLS
        if _assert_nonneg_int(sens16["by_symbol_2016"][sym_k].get("decision_bars_2016"), f"sens16.{sym_k}.d") > 0
    )
    for sblk, lvl, off_s in (("by_ma_value", "ma_value_ready", 0), ("by_ma_d2", "ma_d2_history32_ready", 33)):
        prev_sens_c = n_2016
        for p in MA_PERIODS:
            pk = f"MA{p}"
            d = sens16[sblk][pk]
            if d["primary_count"] != yr16_ma["by_ma"][pk][lvl]["count"]:
                _fail("SENS2016_PRIMARY_NEQ_YR2016", f"{sblk}.{pk}")
            t_req_s = p + off_s
            max_diff_s = min(trunc_lt16, (t_req_s - 1) * (active_2016_segs_cap + dg_cnt))
            _verify_sens_entry(d, n_2016, f"sens16.{sblk}.{pk}", max_diff_s)
            if d["sensitivity_count"] > prev_sens_c:
                _fail("SENS2016_CROSS_PERIOD_MONOTONICITY_BROKEN", f"{sblk}.{pk}")
            sens_cap_agg = sum(max(0, int(sens16["by_symbol_2016"][sym_k]["decision_bars_2016"]) - (t_req_s - 1)) for sym_k in D10_SYMBOLS)
            if d["sensitivity_count"] > sens_cap_agg:
                _fail("SENS2016_AGG_SENS_EXCEEDS_WARMUP_CAP", f"{sblk}.{pk}: {d['sensitivity_count']} > {sens_cap_agg}")
            if d["primary_count"] > min(n_2016, sens_cap_agg + trunc_lt16):
                _fail("SENS2016_AGG_PRI_EXCEEDS_WARMUP_CAP", f"{sblk}.{pk}: {d['primary_count']} > {min(n_2016, sens_cap_agg + trunc_lt16)}")
            prev_sens_c = d["sensitivity_count"]
    for p in MA_PERIODS:
        pk = f"MA{p}"
        if sens16["by_ma_d2"][pk]["sensitivity_count"] > sens16["by_ma_value"][pk]["sensitivity_count"]:
            _fail("SENS2016_D2_EXCEEDS_VALUE", pk)
        for ts_k in ("primary_first_ready_close_ts", "sensitivity_first_ready_close_ts"):
            vt = sens16["by_ma_value"][pk][ts_k]
            dt_ts = sens16["by_ma_d2"][pk][ts_k]
            if dt_ts is not None and (vt is None or dt_ts < vt):
                _fail("SENS2016_D2_TS_EARLIER_THAN_VALUE", f"{pk}.{ts_k}: d2={dt_ts} < val={vt}")
            eff_pre = 0 if ts_k == "sensitivity_first_ready_close_ts" else trunc_lt16
            if vt is not None and vt < D_START_2016_SHANGHAI_SEC + max(0, p - eff_pre) * 900:
                _fail("SENS2016_VAL_TS_PHYSICALLY_TOO_EARLY", f"{pk}.{ts_k}: {vt}")
            if dt_ts is not None:
                if dt_ts < D_START_2016_SHANGHAI_SEC + max(0, (p + 33) - eff_pre) * 900:
                    _fail("SENS2016_D2_TS_PHYSICALLY_TOO_EARLY", f"{pk}.{ts_k}: d2={dt_ts} val={vt}")
                min_d2_gap_bars = max(0, (p + 33) - max(p, eff_pre + 1)) if eff_pre > 0 else 33
                if vt is not None and min_d2_gap_bars > 0 and dt_ts < vt + min_d2_gap_bars * 900:
                    _fail("SENS2016_D2_TS_PHYSICALLY_TOO_EARLY", f"{pk}.{ts_k}: d2={dt_ts} val={vt} gap={dt_ts - vt}")
    for sblk in ("by_ma_value", "by_ma_d2"):
        for ts_k in ("primary_first_ready_close_ts", "sensitivity_first_ready_close_ts"):
            prev_ts = None
            seen_none = False
            for p in MA_PERIODS:
                ts_cur = sens16[sblk][f"MA{p}"][ts_k]
                if ts_cur is None:
                    seen_none = True
                else:
                    if seen_none or (prev_ts is not None and ts_cur < prev_ts):
                        _fail("SENS2016_TS_CROSS_PERIOD_NON_MONOTONIC", f"{sblk}.{ts_k}.MA{p}: {ts_cur} < {prev_ts}")
                    prev_ts = ts_cur
    # Unified 22-point T = period + offset count & timestamp monotonicity + physical remaining-time capacity bound
    act_syms_16 = [s for s in D10_SYMBOLS if sens16["by_symbol_2016"][s]["decision_bars_2016"] > 0]
    sum_daily_16 = sum(sym_day_cap[s] for s in act_syms_16)

    def _rem_weekdays_2016(ts_sec: int) -> int:
        day_off = (int(ts_sec) - D_START_2016_SHANGHAI_SEC) // 86400
        d0 = _dt.date(2016, 1, 1) + _dt.timedelta(days=day_off)
        d1 = _dt.date(2016, 12, 31)
        cnt_w = 0
        cur_w = d0
        while cur_w <= d1:
            if cur_w.weekday() < 5:
                cnt_w += 1
            cur_w += _dt.timedelta(days=1)
        return cnt_w

    def _weekdays_inclusive_2016(ts_a: int, ts_b: int) -> int:
        d0 = _dt.date(2016, 1, 1) + _dt.timedelta(days=(int(ts_a) - D_START_2016_SHANGHAI_SEC) // 86400)
        d1 = _dt.date(2016, 1, 1) + _dt.timedelta(days=(int(ts_b) - D_START_2016_SHANGHAI_SEC) // 86400)
        cnt_w = 0
        cur_w = d0
        while cur_w <= d1:
            if cur_w.weekday() < 5:
                cnt_w += 1
            cur_w += _dt.timedelta(days=1)
        return cnt_w

    max_daily_16 = max((sym_day_cap[s] for s in act_syms_16), default=16)

    for ts_k, cnt_k in (("primary_first_ready_close_ts", "primary_count"), ("sensitivity_first_ready_close_ts", "sensitivity_count")):
        eff_pre = 0 if ts_k == "sensitivity_first_ready_close_ts" else trunc_lt16
        ts_pts = sorted(
            (p + off, sblk, f"MA{p}", sens16[sblk][f"MA{p}"][ts_k], sens16[sblk][f"MA{p}"][cnt_k])
            for sblk, off in (("by_ma_value", 0), ("by_ma_d2", 33))
            for p in MA_PERIODS
        )
        prev_t_ts: Optional[Tuple[int, int]] = None
        prev_t_cnt: Optional[Tuple[int, int]] = (1, n_2016)
        seen_none_u = False
        for t_u, sblk_u, pk_u, ts_u, cnt_u in ts_pts:
            if prev_t_cnt is not None:
                pt_c, p_cnt = prev_t_cnt
                if t_u == pt_c and cnt_u != p_cnt:
                    _fail("SENS2016_UNIFIED_COUNT_EQUALITY_BROKEN", f"{sblk_u}.{pk_u}.{cnt_k}(T={t_u})={cnt_u} != {p_cnt}")
                if t_u > pt_c:
                    if cnt_u > p_cnt:
                        _fail("SENS2016_UNIFIED_COUNT_NON_MONOTONIC", f"{sblk_u}.{pk_u}.{cnt_k}(T={t_u})={cnt_u} > T={pt_c}({p_cnt})")
                    if (p_cnt - cnt_u) > (t_u - pt_c) * (active_2016_segs_cap + dg_cnt):
                        _fail("SENS2016_UNIFIED_COUNT_STEP_DROP_EXCEEDED", f"{sblk_u}.{pk_u}.{cnt_k}(T={t_u}) drop={p_cnt - cnt_u} > {(t_u - pt_c) * (active_2016_segs_cap + dg_cnt)}")
            prev_t_cnt = (t_u, cnt_u)
            if ts_u is None:
                seen_none_u = True
            else:
                if seen_none_u:
                    _fail("SENS2016_UNIFIED_TS_AFTER_NONE", f"{sblk_u}.{pk_u}.{ts_k}")
                rem_sec = YEAR_START_SHANGHAI[2017] - ts_u
                max_cap_bars = min(max(1, len(act_syms_16)) * (rem_sec // 1800 + 1), (_rem_weekdays_2016(ts_u) + 1) * max(1, sum_daily_16))
                if cnt_u > max_cap_bars:
                    _fail("SENS2016_REMAINING_TIME_CAPACITY_EXCEEDED", f"{sblk_u}.{pk_u}.{ts_k}: cnt={cnt_u} > cap={max_cap_bars} (rem={rem_sec}s)")
                need_from_start = max(0, t_u - eff_pre)
                if need_from_start > 0 and (_weekdays_inclusive_2016(D_START_2016_SHANGHAI_SEC, ts_u) + 1) * max_daily_16 < need_from_start:
                    _fail("SENS2016_UNIFIED_TS_WEEKDAY_CAP_IMPOSSIBLE", f"{sblk_u}.{pk_u}(T={t_u})={ts_u} need={need_from_start}")
                if prev_t_ts is not None:
                    p_t, p_ts = prev_t_ts
                    if ts_u < p_ts:
                        _fail("SENS2016_UNIFIED_TS_NON_MONOTONIC", f"{sblk_u}.{pk_u}(T={t_u})={ts_u} < T={p_t}({p_ts})")
                    min_gap_bars = (t_u - p_t) if eff_pre == 0 else max(0, t_u - max(p_t, eff_pre + 1))
                    if t_u > p_t and min_gap_bars > 0:
                        if ts_u < p_ts + min_gap_bars * 900 or (_weekdays_inclusive_2016(p_ts, ts_u) + 1) * max_daily_16 < min_gap_bars:
                            _fail("SENS2016_UNIFIED_TS_SPACING_IMPOSSIBLE", f"{sblk_u}.{pk_u}(T={t_u})={ts_u} vs T={p_t}({p_ts}) min_gap={min_gap_bars}")
                prev_t_ts = (t_u, ts_u)
    for pname, max_ma in pair_max_ma.items():
        d = sens16["by_pair_value"][pname]
        if d["primary_count"] != yr16_ma["by_pair"][pname]["value"]["count"]:
            _fail("SENS2016_PAIR_MISMATCH", pname)
        _verify_sens_entry(d, n_2016, f"sens16.pair.{pname}", trunc_lt16)
        if d["sensitivity_count"] != sens16["by_ma_value"][max_ma]["sensitivity_count"] or d["sensitivity_first_ready_close_ts"] != sens16["by_ma_value"][max_ma]["sensitivity_first_ready_close_ts"]:
            _fail("SENS2016_PAIR_NEQ_MAX_MA", f"{pname} != {max_ma}")
    if trunc_lt16 == 0:
        for p in MA_PERIODS:
            if sens16["by_ma_value"][f"MA{p}"]["diff_count"] != 0 or sens16["by_ma_d2"][f"MA{p}"]["diff_count"] != 0:
                _fail("SENS2016_NONZERO_DIFF_WHEN_ZERO_TRUNCATED", f"MA{p}")
    if set(sens16["by_symbol_2016"].keys()) != set(D10_SYMBOLS):
        _fail("SENS2016_SYM_KEYS_MISMATCH", str(sorted(sens16["by_symbol_2016"].keys())))
    for s in D10_SYMBOLS:
        sd = sens16["by_symbol_2016"][s]
        _assert_exact_keys(sd, frozenset({"decision_bars_2016", "MA300", "MA600", "P_300_600"}), "SENS2016_SYM_ENTRY_KEYS_MISMATCH", f"sens16.{s}")
        s_den = _assert_nonneg_int(sd["decision_bars_2016"], f"sens16.{s}.denom")
        if s_den > cons["by_symbol"][s]:
            _fail("SENS2016_SYM_DENOM_EXCEEDS_8YR_TOTAL", f"{s}: {s_den} > {cons['by_symbol'][s]}")
        for mk, p_req in (("MA300", 300), ("MA600", 600), ("P_300_600", 600)):
            sym_segs_cap = EXPECTED_01C_SEGMENTS_BY_SYMBOL[s] + dg_cnt
            _verify_sens_entry(sd[mk], s_den, f"sens16.{s}.{mk}", min(trunc_lt16, (p_req - 1) * sym_segs_cap))
            sym_sens_cap = max(0, s_den - (p_req - 1))
            if sd[mk]["sensitivity_count"] > sym_sens_cap:
                _fail("SENS2016_SYM_SENS_EXCEEDS_WARMUP_CAP", f"{s}.{mk}: {sd[mk]['sensitivity_count']} > {sym_sens_cap}")
            if sd[mk]["primary_count"] > min(s_den, sym_sens_cap + trunc_lt16):
                _fail("SENS2016_SYM_PRI_EXCEEDS_WARMUP_CAP", f"{s}.{mk}: {sd[mk]['primary_count']} > {min(s_den, sym_sens_cap + trunc_lt16)}")
            if (s_den - sd[mk]["sensitivity_count"]) > (p_req - 1) * sym_segs_cap or (s_den - sd[mk]["primary_count"]) > (p_req - 1) * sym_segs_cap:
                _fail("SENS2016_SYM_NONREADY_EXCEEDS_SEG_CAP", f"{s}.{mk}")
            for ts_k, cnt_k in (("primary_first_ready_close_ts", "primary_count"), ("sensitivity_first_ready_close_ts", "sensitivity_count")):
                ts_sv = sd[mk][ts_k]
                if ts_sv is not None:
                    cap_sv = min((YEAR_START_SHANGHAI[2017] - ts_sv) // 1800 + 1, (_rem_weekdays_2016(ts_sv) + 1) * sym_day_cap[s])
                    if sd[mk][cnt_k] > cap_sv:
                        _fail("SENS2016_SYM_REMAINING_TIME_CAPACITY_EXCEEDED", f"{s}.{mk}.{ts_k}: {sd[mk][cnt_k]} > {cap_sv}")
        for cnt_k in ("primary_count", "sensitivity_count"):
            if (sd["MA300"][cnt_k] - sd["MA600"][cnt_k]) > 300 * (EXPECTED_01C_SEGMENTS_BY_SYMBOL[s] + dg_cnt):
                _fail("SENS2016_SYM_300_TO_600_DROP_EXCEEDS_SEG_CAP", f"{s}.{cnt_k}")
        if sd["MA300"]["primary_count"] > mac["primary"]["by_symbol"][s]["by_ma"]["MA300"]["ma_value_ready"]["count"]:
            _fail("SENS2016_SYM_MA300_EXCEEDS_8YR_TOTAL", s)
        if sd["MA600"]["primary_count"] > mac["primary"]["by_symbol"][s]["by_ma"]["MA600"]["ma_value_ready"]["count"]:
            _fail("SENS2016_SYM_MA600_EXCEEDS_8YR_TOTAL", s)
        if sd["P_300_600"] != sd["MA600"]:
            _fail("SENS2016_SYM_PAIR_NEQ_MA600", s)
        if sd["MA600"]["primary_count"] > sd["MA300"]["primary_count"] or sd["MA600"]["sensitivity_count"] > sd["MA300"]["sensitivity_count"]:
            _fail("SENS2016_SYM_MA600_GT_MA300", s)
        for ts_k in ("primary_first_ready_close_ts", "sensitivity_first_ready_close_ts"):
            t300 = sd["MA300"][ts_k]
            t600 = sd["MA600"][ts_k]
            if t600 is not None and (t300 is None or t600 < t300):
                _fail("SENS2016_SYM_MA600_TS_LT_MA300", f"{s}.{ts_k}: {t600} < {t300}")
            eff_pre_s = 0 if ts_k == "sensitivity_first_ready_close_ts" else trunc_lt16
            if t300 is not None:
                if t300 < D_START_2016_SHANGHAI_SEC + max(0, 300 - eff_pre_s) * 900 or (_weekdays_inclusive_2016(D_START_2016_SHANGHAI_SEC, t300) + 1) * sym_day_cap[s] < max(0, 300 - eff_pre_s):
                    _fail("SENS2016_SYM_MA300_TS_TOO_EARLY", f"{s}.{ts_k}: {t300}")
            if t600 is not None:
                if t600 < D_START_2016_SHANGHAI_SEC + max(0, 600 - eff_pre_s) * 900 or (_weekdays_inclusive_2016(D_START_2016_SHANGHAI_SEC, t600) + 1) * sym_day_cap[s] < max(0, 600 - eff_pre_s):
                    _fail("SENS2016_SYM_MA600_TS_TOO_EARLY", f"{s}.{ts_k}: {t600}")
            min_300_600_gap = 300 if eff_pre_s == 0 else max(0, 600 - max(300, eff_pre_s + 1))
            if t600 is not None and t300 is not None and min_300_600_gap > 0:
                if t600 < t300 + min_300_600_gap * 900 or (_weekdays_inclusive_2016(t300, t600) + 1) * sym_day_cap[s] < min_300_600_gap:
                    _fail("SENS2016_SYM_MA600_TS_SPACING_IMPOSSIBLE", f"{s}.{ts_k}: {t600} - {t300} = {t600 - t300}")
    if sum(sens16["by_symbol_2016"][s]["decision_bars_2016"] for s in D10_SYMBOLS) != n_2016:
        _fail("SENS2016_SYM_DENOM_SUM_MISMATCH", "sum != n_2016")
    for mk, msrc in (("MA300", sens16["by_ma_value"]["MA300"]), ("MA600", sens16["by_ma_value"]["MA600"]), ("P_300_600", sens16["by_pair_value"]["P_300_600"])):
        if (
            sum(sens16["by_symbol_2016"][s][mk]["primary_count"] for s in D10_SYMBOLS) != msrc["primary_count"]
            or sum(sens16["by_symbol_2016"][s][mk]["sensitivity_count"] for s in D10_SYMBOLS) != msrc["sensitivity_count"]
        ):
            _fail("SENS2016_SYM_SUM_MISMATCH", mk)
        sym_p_ts = [sens16["by_symbol_2016"][s][mk]["primary_first_ready_close_ts"] for s in D10_SYMBOLS if sens16["by_symbol_2016"][s][mk]["primary_first_ready_close_ts"] is not None]
        sym_s_ts = [sens16["by_symbol_2016"][s][mk]["sensitivity_first_ready_close_ts"] for s in D10_SYMBOLS if sens16["by_symbol_2016"][s][mk]["sensitivity_first_ready_close_ts"] is not None]
        exp_p_min = min(sym_p_ts) if sym_p_ts else None
        exp_s_min = min(sym_s_ts) if sym_s_ts else None
        if msrc["primary_first_ready_close_ts"] != exp_p_min or msrc["sensitivity_first_ready_close_ts"] != exp_s_min:
            _fail("SENS2016_MIN_SYM_TS_MISMATCH", f"{mk}: ov=({msrc['primary_first_ready_close_ts']},{msrc['sensitivity_first_ready_close_ts']}) != min_sym=({exp_p_min},{exp_s_min})")
    if trunc_lt16 == 0 and sens16["by_ma_value"]["MA3"]["primary_first_ready_close_ts"] is not None:
        t3_16 = int(sens16["by_ma_value"]["MA3"]["primary_first_ready_close_ts"])
        lb_init_16 = max(0, 599 - ((t3_16 - D_START_2016_SHANGHAI_SEC) // 1800))
        if loss_attr["initial_short_history_loss"] + loss_attr["gap_reset_loss"] < lb_init_16:
            _fail("MA_LOSS_INITIAL_BELOW_2016_MA3_TS_LB", f"init+gap={loss_attr['initial_short_history_loss'] + loss_attr['gap_reset_loss']} < {lb_init_16}")

    # 5d. relay_summary (exact cumulative tier binding to ma_coverage pairs + cross-axis sums + offset conservation)
    rel_sum = summary["relay_summary"]
    _assert_exact_keys(
        rel_sum,
        frozenset({
            "by_fold", "by_symbol", "by_year", "event_type_counts",
            "first_ready_active_bar_offset_quantiles_by_tier",
            "overall_tier_distribution_d2", "overall_tier_distribution_value",
            "roll_step_downs_total", "total_relay_events",
        }),
        "RELAY_TOP_KEYS_MISMATCH",
        "relay_summary",
    )

    def _verify_relay_dist(dist: Dict[str, Any], ma_node: Dict[str, Any], exp_denom: int, pair_sub: str, label: str) -> None:
        _assert_exact_keys(dist, frozenset(RELAY_TIER_NAMES), "RELAY_DIST_KEYS_MISMATCH", label)
        if sum(dist[tn]["count"] for tn in RELAY_TIER_NAMES) != exp_denom:
            _fail("RELAY_TIER_SUM_MISMATCH", label)
        for tn in RELAY_TIER_NAMES:
            _assert_exact_keys(dist[tn], frozenset({"count", "rate"}), "RELAY_STAT_KEYS_MISMATCH", f"{label}.{tn}")
            _assert_rate(dist[tn]["count"], exp_denom, dist[tn]["rate"], f"{label}.{tn}")
        c300 = dist["MA300_600"]["count"]
        c120 = c300 + dist["MA120_168"]["count"]
        c50 = c120 + dist["MA50_60"]["count"]
        c20 = c50 + dist["MA20_35"]["count"]
        c3 = c20 + dist["MA3_5_10"]["count"]
        if (
            c300 != ma_node["by_pair"]["P_300_600"][pair_sub]["count"]
            or c120 != ma_node["by_pair"]["P_120_168"][pair_sub]["count"]
            or c50 != ma_node["by_pair"]["P_50_60"][pair_sub]["count"]
            or c20 != ma_node["by_pair"]["P_20_35"][pair_sub]["count"]
            or c3 != ma_node["by_pair"]["P_3_5_10"][pair_sub]["count"]
        ):
            _fail("RELAY_VS_MA_PAIR_MISMATCH", label)

    _verify_relay_dist(rel_sum["overall_tier_distribution_value"], ma_ov, n_dec, "value", "relay.overall.val")
    _verify_relay_dist(rel_sum["overall_tier_distribution_d2"], ma_ov, n_dec, "d2_history32", "relay.overall.d2")
    _assert_exact_keys(rel_sum["by_symbol"], frozenset(D10_SYMBOLS), "RELAY_BY_SYMBOL_KEYS_MISMATCH", "relay.by_symbol")
    _assert_exact_keys(rel_sum["by_year"], frozenset(YEAR_STRS), "RELAY_BY_YEAR_KEYS_MISMATCH", "relay.by_year")
    _assert_exact_keys(rel_sum["by_fold"], frozenset(FOLD_NAMES), "RELAY_BY_FOLD_KEYS_MISMATCH", "relay.by_fold")
    for s in D10_SYMBOLS:
        _verify_relay_dist(rel_sum["by_symbol"][s], mac["primary"]["by_symbol"][s], cons["by_symbol"][s], "value", f"relay.sym.{s}")
    for y in YEAR_STRS:
        _verify_relay_dist(rel_sum["by_year"][y], mac["primary"]["by_year"][y], cons["by_year"][y], "value", f"relay.yr.{y}")
    for f in FOLD_NAMES:
        _verify_relay_dist(rel_sum["by_fold"][f], mac["primary"]["by_fold"][f], cons["by_fold"][f], "value", f"relay.fold.{f}")
    for tn in RELAY_TIER_NAMES:
        ov_c = rel_sum["overall_tier_distribution_value"][tn]["count"]
        if (
            sum(rel_sum["by_symbol"][s][tn]["count"] for s in D10_SYMBOLS) != ov_c
            or sum(rel_sum["by_year"][y][tn]["count"] for y in YEAR_STRS) != ov_c
            or sum(rel_sum["by_fold"][f][tn]["count"] for f in FOLD_NAMES) != ov_c
        ):
            _fail("RELAY_CROSS_AXIS_SUM_MISMATCH", tn)
    _assert_nonneg_int(rel_sum["total_relay_events"], "relay.total_events")
    rsd = _assert_nonneg_int(rel_sum["roll_step_downs_total"], "relay.roll_step_downs")
    if rsd > EXPECTED_MAIN_SEGMENTS_COUNT - EXPECTED_D10_SYMBOL_COUNT:
        _fail("RELAY_ROLL_STEP_DOWNS_EXCEEDS_ROLLS", str(rsd))
    expected_relay_ev_keys = frozenset({"SEGMENT_ENTRY", "UPGRADE", "DOWNGRADE", "RE_READY"})
    if set(rel_sum["event_type_counts"].keys()) != expected_relay_ev_keys:
        _fail("RELAY_EVENT_TYPE_KEYS_INVALID", str(sorted(rel_sum["event_type_counts"].keys())))
    for ek, ev in rel_sum["event_type_counts"].items():
        _assert_nonneg_int(ev, f"relay.ev.{ek}")
    if sum(rel_sum["event_type_counts"].values()) != rel_sum["total_relay_events"]:
        _fail("RELAY_EVENT_TYPE_SUM_MISMATCH", str(rel_sum["event_type_counts"]))
    if rel_sum["event_type_counts"]["SEGMENT_ENTRY"] != EXPECTED_MAIN_SEGMENTS_COUNT:
        _fail("RELAY_SEGMENT_ENTRY_NEQ_331", str(rel_sum["event_type_counts"]["SEGMENT_ENTRY"]))
    if rel_sum["event_type_counts"]["DOWNGRADE"] == 0 and rel_sum["event_type_counts"]["RE_READY"] != 0:
        _fail("RELAY_RE_READY_WITHOUT_DOWNGRADE", str(rel_sum["event_type_counts"]))
    if rel_sum["event_type_counts"]["RE_READY"] > 5 * rel_sum["event_type_counts"]["DOWNGRADE"]:
        _fail("RELAY_RE_READY_EXCEEDS_DOWNGRADES", str(rel_sum["event_type_counts"]))
    if rel_sum["event_type_counts"]["UPGRADE"] > 5 * (EXPECTED_MAIN_SEGMENTS_COUNT + rel_sum["event_type_counts"]["DOWNGRADE"]):
        _fail("RELAY_UPGRADE_EXCEEDS_LADDER_CEILING", str(rel_sum["event_type_counts"]))
    fq_map = rel_sum["first_ready_active_bar_offset_quantiles_by_tier"]
    tiers_asc = ("MA3_5_10", "MA20_35", "MA50_60", "MA120_168", "MA300_600")
    tier_pair_map = {"MA3_5_10": "P_3_5_10", "MA20_35": "P_20_35", "MA50_60": "P_50_60", "MA120_168": "P_120_168", "MA300_600": "P_300_600"}
    tier_max_period = {"MA3_5_10": 10, "MA20_35": 35, "MA50_60": 60, "MA120_168": 168, "MA300_600": 600}
    if set(fq_map.keys()) != set(tiers_asc):
        _fail("RELAY_FIRST_READY_TIER_KEYS_INVALID", str(sorted(fq_map.keys())))
    max_sym_bars = float(max(cons["by_symbol"].values()))
    prev_fq_cnt = EXPECTED_MAIN_SEGMENTS_COUNT
    prev_fq_q: Optional[Dict[str, Any]] = None
    prev_fq_period: Optional[int] = None
    any_pos_first_ready = False
    zero_dg = (dg_cnt == 0)
    upg_lb_sum = 0
    upg_ub_sum = 0
    lb_pos_by_tier: Dict[str, int] = {}
    ub_pos_by_tier: Dict[str, int] = {}
    if cons["observed_own_pre_main_rows"] == 0 and (n_dec - ma_ov["by_ma"]["MA3"]["ma_value_ready"]["count"]) < 2 * EXPECTED_MAIN_SEGMENTS_COUNT:
        _fail("OBSERVED_PRE_MAIN_ZERO_CONTRADICTS_MA3_READY", f"pre=0 ma3_non_ready={n_dec - ma_ov['by_ma']['MA3']['ma_value_ready']['count']}")
    for t_asc in tiers_asc:
        cur_q = fq_map[t_asc]
        _assert_quantile_dict(cur_q, f"relay.first_ready.{t_asc}", pct_keys=("p05", "p25", "p50", "p75", "p95"), min_bound=0.0, max_bound=max_sym_bars, max_count=EXPECTED_MAIN_SEGMENTS_COUNT)
        _assert_discrete_quantile_lattice(cur_q, 1, _Q_GRID_05_95, f"relay.first_ready.{t_asc}")
        non_ready_t = n_dec - ma_ov["by_pair"][tier_pair_map[t_asc]]["value"]["count"]
        if cur_q["count"] > 0:
            sum_off_t = float(cur_q["mean"]) * int(cur_q["count"])
            # Pre-main warmup conservation: every reaching segment needed (period-1 - active_offset) pre-main bars
            min_pre_req = float(int(cur_q["count"]) * (tier_max_period[t_asc] - 1)) - sum_off_t
            if float(cons["observed_own_pre_main_rows"]) < min_pre_req - 1.0:
                _fail("OBSERVED_PRE_MAIN_BELOW_MA_WARMUP_REQUIREMENT", f"{t_asc}: pre={cons['observed_own_pre_main_rows']} < req={min_pre_req:.1f}")
            if sum_off_t > float(non_ready_t) + 0.05:
                _fail("RELAY_FIRST_READY_SUM_EXCEEDS_NON_READY", f"{t_asc}: sum={sum_off_t:.2f} > non_ready={non_ready_t}")
            # Unconditional parameterized bounds as a function of dg_cnt (never disarmed by DOWNGRADE >= 1!)
            if float(cur_q["max"]) > float((1 + dg_cnt) * (tier_max_period[t_asc] - 1)) + 1e-9:
                _fail("RELAY_FIRST_READY_MAX_EXCEEDS_PERIOD_MINUS_1", f"{t_asc}: max={cur_q['max']} > {(1 + dg_cnt) * (tier_max_period[t_asc] - 1)}")
            n_unr = EXPECTED_MAIN_SEGMENTS_COUNT - int(cur_q["count"])
            rem_nr = float(non_ready_t) - sum_off_t
            rem_lb = float(n_unr + (dg_cnt if t_asc == "MA3_5_10" else 0)) - 0.05
            rem_ub = float((n_unr + dg_cnt) * (tier_max_period[t_asc] - 1)) + 0.05
            if rem_nr < rem_lb or rem_nr > rem_ub:
                _fail("RELAY_FIRST_READY_UNREACHED_REMAINDER_IMPOSSIBLE", f"{t_asc}: rem={rem_nr:.4f} not in [{rem_lb:.2f}, {rem_ub:.2f}] n_unr={n_unr} dg={dg_cnt}")
            mx_t = float(cur_q["max"])
            lb_pos_t = max(int(math.ceil((sum_off_t - 1e-5) / mx_t)) if mx_t > 0.0 else 0, _q_lower_gt0(cur_q))
            ub_pos_t = min(int(cur_q["count"]), int(math.floor(sum_off_t + 0.05)), _q_upper_gt0(cur_q))
            lb_pos_by_tier[t_asc] = lb_pos_t
            ub_pos_by_tier[t_asc] = ub_pos_t
            upg_lb_sum += lb_pos_t
            upg_ub_sum += ub_pos_t
        if cur_q["count"] > 0 and float(cur_q["max"]) > 0.0:
            any_pos_first_ready = True
        if cur_q["count"] > prev_fq_cnt:
            _fail("RELAY_FIRST_READY_TIER_COUNT_NON_MONOTONIC", t_asc)
        if prev_fq_q is not None and cur_q["count"] > 0:
            dp_tier = float(tier_max_period[t_asc] - int(prev_fq_period or 0))
            if float(cur_q["min"]) < float(prev_fq_q["min"]) - 1e-9:
                _fail("RELAY_FIRST_READY_MIN_NON_MONOTONIC", f"{t_asc}: {cur_q['min']} < {prev_fq_q['min']}")
            if zero_dg_bad:
                if float(cur_q["max"]) > float(prev_fq_q["max"]) + dp_tier + 1e-6:
                    _fail("RELAY_FIRST_READY_SHIFT_EXCEEDS_PERIOD_GAP", f"{t_asc}.max: {cur_q['max']} > {prev_fq_q['max']}+{dp_tier}")
                if float(prev_fq_q["min"]) > 1e-9 and float(cur_q["min"]) < float(prev_fq_q["min"]) + dp_tier - 1e-6:
                    _fail("RELAY_FIRST_READY_MIN_SHIFT_TOO_SMALL", f"{t_asc}.min: {cur_q['min']} < {prev_fq_q['min']}+{dp_tier}")
            if cur_q["count"] == prev_fq_q["count"]:
                n_fq_c = int(cur_q["count"])
                for sk_q in ("min", "p05", "p25", "p50", "p75", "p95", "max", "mean"):
                    if float(cur_q[sk_q]) < float(prev_fq_q[sk_q]) - 1e-9:
                        _fail("RELAY_FIRST_READY_OFFSET_NON_MONOTONIC", f"{t_asc}.{sk_q}: {cur_q[sk_q]} < {prev_fq_q[sk_q]}")
                    if zero_dg_bad and float(cur_q[sk_q]) > float(prev_fq_q[sk_q]) + dp_tier + 1e-6:
                        _fail("RELAY_FIRST_READY_SHIFT_EXCEEDS_PERIOD_GAP", f"{t_asc}.{sk_q}: {cur_q[sk_q]} > {prev_fq_q[sk_q]}+{dp_tier}")
                if zero_dg_bad:
                    for sk_ex in ("min", "max"):
                        if float(prev_fq_q[sk_ex]) > 1e-9 and abs(float(cur_q[sk_ex]) - (float(prev_fq_q[sk_ex]) + dp_tier)) > 1e-6:
                            _fail("RELAY_FIRST_READY_EXACT_TIER_SHIFT_BROKEN", f"{t_asc}.{sk_ex}: {cur_q[sk_ex]} != {prev_fq_q[sk_ex]}+{dp_tier}")
                    for pf_ex, pk_ex in _Q_GRID_05_95:
                        if _q_upper_le(prev_fq_q, 0.0) <= int(math.floor(pf_ex * (n_fq_c - 1))):
                            if abs(float(cur_q[pk_ex]) - (float(prev_fq_q[pk_ex]) + dp_tier)) > 1e-6:
                                _fail("RELAY_FIRST_READY_EXACT_TIER_SHIFT_BROKEN", f"{t_asc}.{pk_ex}: {cur_q[pk_ex]} != {prev_fq_q[pk_ex]}+{dp_tier}")
                    if float(cur_q["mean"]) * float(n_fq_c) < float(prev_fq_q["mean"]) * float(n_fq_c) + float(_q_lower_gt0(prev_fq_q)) * dp_tier - 0.1:
                        _fail("RELAY_FIRST_READY_MEAN_SHIFT_BELOW_LB", f"{t_asc}: mean={cur_q['mean']} prev={prev_fq_q['mean']}")
            else:
                # Pigeonhole subset-sum lower bound when cur_count < prev_count
                cur_sum = float(cur_q["mean"]) * int(cur_q["count"])
                prev_sum = float(prev_fq_q["mean"]) * int(prev_fq_q["count"])
                d_drop = int(prev_fq_q["count"]) - int(cur_q["count"])
                dropped_max = d_drop * float(prev_fq_q["max"])
                extra_shift = (max(0, _q_lower_gt0(prev_fq_q) - d_drop) * dp_tier) if zero_dg_bad else 0.0
                if cur_sum < prev_sum - dropped_max + extra_shift - 1.0:
                    _fail("RELAY_FIRST_READY_SUBSET_SUM_IMPOSSIBLE", f"{t_asc}: cur_sum={cur_sum:.2f} < min_possible={prev_sum - dropped_max + extra_shift:.2f}")
        prev_fq_cnt = cur_q["count"]
        prev_fq_q = cur_q
        prev_fq_period = tier_max_period[t_asc]
    if any_pos_first_ready and rel_sum["event_type_counts"]["UPGRADE"] == 0:
        _fail("RELAY_ZERO_UPGRADES_WITH_POSITIVE_FIRST_READY_OFFSET", str(rel_sum["event_type_counts"]))
    act_upg = rel_sum["event_type_counts"]["UPGRADE"]
    if not (upg_lb_sum <= act_upg <= upg_ub_sum + 5 * dg_cnt):
        _fail("RELAY_UPGRADE_OUTSIDE_PIGEONHOLE_BOUNDS", f"UPGRADE={act_upg} not in [{upg_lb_sum}, {upg_ub_sum + 5 * dg_cnt}]")
    max_rsd_ub = min(EXPECTED_MAIN_SEGMENTS_COUNT - EXPECTED_D10_SYMBOL_COUNT, _q_upper_gt0(fq_map["MA300_600"]) + (EXPECTED_MAIN_SEGMENTS_COUNT - int(fq_map["MA300_600"]["count"])))
    if rsd > max_rsd_ub:
        _fail("RELAY_ROLL_STEP_DOWNS_EXCEEDS_PIGEONHOLE_UB", f"{rsd} > {max_rsd_ub}")
    # Every symbol with non-ready MA600 bars requires >=1 non-bar-0 / unreached / gap-reset segment
    n_syms_nonready_600 = sum(1 for s in D10_SYMBOLS if mac["primary"]["by_symbol"][s]["by_ma"]["MA600"]["ma_value_ready"]["count"] < cons["by_symbol"][s])
    n_sym16_nonready_600 = sum(1 for s in D10_SYMBOLS if sens16["by_symbol_2016"][s]["decision_bars_2016"] > 0 and sens16["by_symbol_2016"][s]["MA600"]["primary_count"] < sens16["by_symbol_2016"][s]["decision_bars_2016"])
    max_nonbar0_600_segs = _q_upper_gt0(fq_map["MA300_600"]) + (EXPECTED_MAIN_SEGMENTS_COUNT - int(fq_map["MA300_600"]["count"])) + dg_cnt
    if n_syms_nonready_600 > max_nonbar0_600_segs or n_sym16_nonready_600 > max_nonbar0_600_segs:
        _fail("RELAY_MA600_NONBAR0_SEGS_LT_AFFECTED_SYMBOLS", f"syms={n_syms_nonready_600} syms16={n_sym16_nonready_600} cap={max_nonbar0_600_segs}")
    # Cross-bind MA unified streak-survival step drops against tier non-bar-0 caps, n_reach_600, and T<=168 concavity
    _u_ov_map: Dict[int, int] = {1: n_dec}
    for p_u in MA_PERIODS:
        for lvl_u, off_u in MA_READINESS_OFFSETS.items():
            _u_ov_map[p_u + off_u] = ma_ov["by_ma"][f"MA{p_u}"][lvl_u]["count"]
    _u_ov_pts = sorted(_u_ov_map.items())
    _tier_step_caps = [(10, "MA3_5_10"), (35, "MA20_35"), (60, "MA50_60"), (168, "MA120_168"), (600, "MA300_600")]
    for idx_ov in range(1, len(_u_ov_pts)):
        t1_o, c1_o = _u_ov_pts[idx_ov - 1]
        t2_o, c2_o = _u_ov_pts[idx_ov]
        drop_o = c1_o - c2_o
        for tmax_t, tn_t in _tier_step_caps:
            if t2_o <= tmax_t:
                cap_tier = (t2_o - t1_o) * (_q_upper_gt0(fq_map[tn_t]) + (EXPECTED_MAIN_SEGMENTS_COUNT - int(fq_map[tn_t]["count"])) + dg_cnt)
                if drop_o > cap_tier:
                    _fail("MA_UNIFIED_STEP_DROP_EXCEEDS_TIER_NONBAR0_CAP", f"T={t1_o}->{t2_o} drop={drop_o} > {cap_tier} ({tn_t})")
        if t1_o >= 600 and drop_o > (t2_o - t1_o) * (n_reach_600 + dg_cnt):
            _fail("MA_UNIFIED_STEP_DROP_EXCEEDS_REACHED_600_CAP", f"overall T={t1_o}->{t2_o} drop={drop_o} > {(t2_o - t1_o) * (n_reach_600 + dg_cnt)}")
    for sc_lbl_6, sc_nd_6 in [(f"yr.{y_6}", mac["primary"]["by_year"][y_6]) for y_6 in YEAR_STRS] + [(f"fold.{f_6}", mac["primary"]["by_fold"][f_6]) for f_6 in FOLD_NAMES]:
        m600_s = sc_nd_6["by_ma"]["MA600"]
        pts_600 = [(600, m600_s["ma_value_ready"]["count"]), (631, m600_s["ma_history32_ready"]["count"]), (632, m600_s["ma_d1_history32_ready"]["count"]), (633, m600_s["ma_d2_history32_ready"]["count"])]
        for idx_6 in range(1, len(pts_600)):
            if (pts_600[idx_6 - 1][1] - pts_600[idx_6][1]) > (pts_600[idx_6][0] - pts_600[idx_6 - 1][0]) * (n_reach_600 + dg_cnt):
                _fail("MA_UNIFIED_STEP_DROP_EXCEEDS_REACHED_600_CAP", f"{sc_lbl_6} T={pts_600[idx_6 - 1][0]}->{pts_600[idx_6][0]}")
    if zero_dg_bad:
        # Exact relay UPGRADE & roll_step_downs_total graph-theorem coupling via MA forward slopes
        if int(fq_map["MA120_168"]["count"]) == EXPECTED_MAIN_SEGMENTS_COUNT:
            ub_u10 = min(ub_pos_by_tier.get("MA3_5_10", 0), (_u_ov_map[10] - _u_ov_map[20]) // 10)
            ub_u35 = min(ub_pos_by_tier.get("MA20_35", 0), (_u_ov_map[35] - _u_ov_map[50]) // 15)
            ub_u60 = min(ub_pos_by_tier.get("MA50_60", 0), (_u_ov_map[60] - _u_ov_map[120]) // 60)
            ub_u168 = min(ub_pos_by_tier.get("MA120_168", 0), ((_u_ov_map[168] - _u_ov_map[199]) // 31) + n_zero_seg)
            ub_lower4 = ub_u10 + ub_u35 + ub_u60 + ub_u168
            ub_u600 = min(ub_pos_by_tier.get("MA300_600", 0), EXPECTED_D10_SYMBOL_COUNT + rsd)
            if act_upg > ub_lower4 + ub_u600:
                _fail("RELAY_UPGRADE_EXCEEDS_MA_SLOPE_AND_RSD_CAP", f"UPGRADE={act_upg} > lower4({ub_lower4}) + u600({ub_u600})")
            rsd_min_lb = max(0, max(lb_pos_by_tier.get("MA300_600", 0), act_upg - ub_lower4) - EXPECTED_D10_SYMBOL_COUNT)
            if rsd < rsd_min_lb:
                _fail("RELAY_ROLL_STEP_DOWNS_BELOW_UPGRADE_GRAPH_LB", f"rsd={rsd} < lb={rsd_min_lb} (upg={act_upg} lb600={lb_pos_by_tier.get('MA300_600', 0)} ub_l4={ub_lower4})")
        # Post-600 MA600 survival lower/upper bounds (blocks T=600->632 flat-drop + T=632->633 cliff & erased HOLDs)
        c600_o = ma_ov["by_ma"]["MA600"]["ma_value_ready"]["count"]
        c631_o = ma_ov["by_ma"]["MA600"]["ma_history32_ready"]["count"]
        c632_o = ma_ov["by_ma"]["MA600"]["ma_d1_history32_ready"]["count"]
        c633_o = ma_ov["by_ma"]["MA600"]["ma_d2_history32_ready"]["count"]
        lb_off600 = _q_lower_gt0(fq_map["MA300_600"])
        if (c600_o - c631_o) < lb_off600:
            _fail("MA600_POST600_DROP_BELOW_NONBAR0_LB", f"c600-c631={c600_o - c631_o} < lb_off600={lb_off600}")
        c_at_631 = c631_o - c632_o
        c_at_632 = c632_o - c633_o
        already_le631 = max(c_at_631, lb_off600, int(math.ceil(float(c600_o - c631_o) / 31.0)))
        if (c_at_632 - c_at_631) > max(0, n_reach_600 - already_le631):
            _fail("MA600_POST600_CLIFF_EXCEEDS_REMAINING_SEGMENTS", f"c632={c_at_632} c631={c_at_631} rem={n_reach_600 - already_le631}")
        for s_p6 in D10_SYMBOLS:
            sm6_s = mac["primary"]["by_symbol"][s_p6]["by_ma"]["MA600"]
            nr600_s = cons["by_symbol"][s_p6] - sm6_s["ma_value_ready"]["count"]
            if sm6_s["ma_value_ready"]["count"] > 0 and nr600_s > n_zero_seg * 599:
                lb_s_r = int(math.ceil(float(nr600_s - n_zero_seg * 599) / 599.0))
                if (sm6_s["ma_value_ready"]["count"] - sm6_s["ma_history32_ready"]["count"]) < lb_s_r:
                    _fail("MA600_SYM_POST600_DROP_BELOW_REACHING_LB", f"{s_p6}: drop={sm6_s['ma_value_ready']['count'] - sm6_s['ma_history32_ready']['count']} < {lb_s_r}")
        _conc_targets = [("overall", ma_ov, n_dec)] + [(f"sym.{s_c}", mac["primary"]["by_symbol"][s_c], cons["by_symbol"][s_c]) for s_c in D10_SYMBOLS]
        for c_lbl, c_nd, c_den in _conc_targets:
            u_c600: Dict[int, int] = {1: c_den}
            for p_c in MA_PERIODS:
                for lvl_c, off_c in MA_READINESS_OFFSETS.items():
                    if p_c + off_c <= 600:
                        u_c600[p_c + off_c] = c_nd["by_ma"][f"MA{p_c}"][lvl_c]["count"]
            pts_c600 = sorted(u_c600.items())
            if int(fq_map["MA120_168"]["count"]) == EXPECTED_MAIN_SEGMENTS_COUNT:
                pts_c168 = [(t_c, v_c) for t_c, v_c in pts_c600 if t_c <= 168]
                for idx_c in range(1, len(pts_c168) - 1):
                    t0_c, v0_c = pts_c168[idx_c - 1]
                    t1_c, v1_c = pts_c168[idx_c]
                    t2_c, v2_c = pts_c168[idx_c + 1]
                    if (v0_c - v1_c) * (t2_c - t1_c) > (v1_c - v2_c) * (t1_c - t0_c):
                        _fail("MA_UNIFIED_CONCAVITY_LE168_BREACH", f"{c_lbl}: ({t0_c},{v0_c})->({t1_c},{v1_c})->({t2_c},{v2_c})")
            # Generalized bounded-drop concavity across ALL non-overlapping interval pairs in [1, 600]
            for i_c in range(len(pts_c600) - 1):
                t0_c, v0_c = pts_c600[i_c]
                t1_c, v1_c = pts_c600[i_c + 1]
                for j_c in range(i_c + 1, len(pts_c600) - 1):
                    t2_c, v2_c = pts_c600[j_c]
                    t3_c, v3_c = pts_c600[j_c + 1]
                    if (v0_c - v1_c) * (t3_c - t2_c) - (v2_c - v3_c) * (t1_c - t0_c) > (n_zero_seg + dg_cnt) * (t1_c - t0_c) * (t3_c - t2_c):
                        _fail("MA_UNIFIED_BOUNDED_CONCAVITY_LE600_BREACH", f"{c_lbl}: [{t0_c},{t1_c}] vs [{t2_c},{t3_c}] n_unr={n_zero_seg}")
        # Bounded-drop concavity on by_year & by_fold (T<=168 and T<=600) using next-period non-ready boundary caps
        if int(fq_map["MA120_168"]["count"]) == EXPECTED_MAIN_SEGMENTS_COUNT:
            yr_next_nr168 = {str(y_n): cons["by_year"][str(y_n + 1)] - mac["primary"]["by_year"][str(y_n + 1)]["by_ma"]["MA168"]["ma_value_ready"]["count"] for y_n in range(2016, 2023)}
            yr_next_nr168["2023"] = 0
            yr_next_nr600 = {str(y_n): cons["by_year"][str(y_n + 1)] - mac["primary"]["by_year"][str(y_n + 1)]["by_ma"]["MA600"]["ma_value_ready"]["count"] for y_n in range(2016, 2023)}
            yr_next_nr600["2023"] = 0
            fold_next_map = {"train_2016_2019": "val_2020", "val_2020": "val_2021", "val_2021": "val_2022", "val_2022": "val_2023", "val_2023": None}
            yf_targets = [
                (f"yr.{y_n}", mac["primary"]["by_year"][y_n], cons["by_year"][y_n], min(EXPECTED_D10_SYMBOL_COUNT, yr_next_nr168[y_n]), n_zero_seg + min(EXPECTED_D10_SYMBOL_COUNT, yr_next_nr600[y_n]))
                for y_n in YEAR_STRS
            ] + [
                (
                    f"fold.{f_n}",
                    mac["primary"]["by_fold"][f_n],
                    cons["by_fold"][f_n],
                    min(EXPECTED_D10_SYMBOL_COUNT, 0 if fold_next_map[f_n] is None else (cons["by_fold"][fold_next_map[f_n]] - mac["primary"]["by_fold"][fold_next_map[f_n]]["by_ma"]["MA168"]["ma_value_ready"]["count"])),
                    n_zero_seg + min(EXPECTED_D10_SYMBOL_COUNT, 0 if fold_next_map[f_n] is None else (cons["by_fold"][fold_next_map[f_n]] - mac["primary"]["by_fold"][fold_next_map[f_n]]["by_ma"]["MA600"]["ma_value_ready"]["count"])),
                )
                for f_n in FOLD_NAMES
            ]
            for yf_lbl, yf_nd, yf_den, bcap168, bcap600 in yf_targets:
                u_yf: Dict[int, int] = {1: yf_den}
                for p_y in MA_PERIODS:
                    for lvl_y, off_y in MA_READINESS_OFFSETS.items():
                        if p_y + off_y <= 600:
                            u_yf[p_y + off_y] = yf_nd["by_ma"][f"MA{p_y}"][lvl_y]["count"]
                pts_yf600 = sorted(u_yf.items())
                pts_yf168 = [(t_y, v_y) for t_y, v_y in pts_yf600 if t_y <= 168]
                for i_y in range(len(pts_yf168) - 1):
                    t0_y, v0_y = pts_yf168[i_y]
                    t1_y, v1_y = pts_yf168[i_y + 1]
                    for j_y in range(i_y + 1, len(pts_yf168) - 1):
                        t2_y, v2_y = pts_yf168[j_y]
                        t3_y, v3_y = pts_yf168[j_y + 1]
                        if (v0_y - v1_y) * (t3_y - t2_y) - (v2_y - v3_y) * (t1_y - t0_y) > bcap168 * (t1_y - t0_y) * (t3_y - t2_y):
                            _fail("MA_YEAR_FOLD_CONCAVITY_LE168_BREACH", f"{yf_lbl}: [{t0_y},{t1_y}] vs [{t2_y},{t3_y}] bcap={bcap168}")
                for i_y in range(len(pts_yf600) - 1):
                    t0_y, v0_y = pts_yf600[i_y]
                    t1_y, v1_y = pts_yf600[i_y + 1]
                    for j_y in range(i_y + 1, len(pts_yf600) - 1):
                        t2_y, v2_y = pts_yf600[j_y]
                        t3_y, v3_y = pts_yf600[j_y + 1]
                        if (v0_y - v1_y) * (t3_y - t2_y) - (v2_y - v3_y) * (t1_y - t0_y) > bcap600 * (t1_y - t0_y) * (t3_y - t2_y):
                            _fail("MA_YEAR_FOLD_CONCAVITY_LE600_BREACH", f"{yf_lbl}: [{t0_y},{t1_y}] vs [{t2_y},{t3_y}] bcap={bcap600}")

    # 5e. me_profile & ME_pullback_quiet deferred invariant (exact params/cost-table, all 13 quantiles x 24 scopes, cross-axis)
    mep = summary["me_profile"]
    _assert_exact_keys(
        mep,
        frozenset({
            "by_fold", "by_symbol", "by_year", "frozen_parameters", "halt_feed_status",
            "me_pullback_quiet_deferred_count", "me_pullback_quiet_non_deferred_count",
            "me_pullback_quiet_policy", "overall", "state_counts", "static_cost_table_d10",
        }),
        "ME_TOP_KEYS_MISMATCH",
        "me_profile",
    )
    fp_me = mep["frozen_parameters"]
    expected_fp_me = {
        "local_k": 5, "bg_B": 80, "active_r_min": 2, "dormant_narrow_r_max": 2,
        "dormant_narrow_ratio_min": 0.9, "dormant_net_disp_ticks_max": 4,
        "active_bg_me_min": 0.6, "local_bg_median_ratio_max": 0.5,
        "atr_safe_a_ticks": 2, "atr_safe_b_ratio": 0.25,
    }
    if fp_me != expected_fp_me:
        _fail("ME_FROZEN_PARAM_MISMATCH", f"{fp_me} != {expected_fp_me}")
    if mep.get("halt_feed_status") != "NO_EXCHANGE_HALT_FEED_IN_PURE_OHLC_ARCHIVE_ZERO_FABRICATED_HALTS":
        _fail("ME_HALT_FEED_STATUS_MISMATCH", str(mep.get("halt_feed_status")))
    sct = mep.get("static_cost_table_d10")
    if not isinstance(sct, dict) or set(sct.keys()) != set(D10_SYMBOLS):
        _fail("ME_STATIC_COST_TABLE_KEYS_MISMATCH", str(type(sct)))
    req_sct_keys = frozenset({"tick", "fee_intraday_ticks", "fee_overnight_ticks", "fee_max_ticks", "fee_buffer_mult", "is_estimated_provisional"})
    for s_ct in D10_SYMBOLS:
        ct_row = sct[s_ct]
        if not isinstance(ct_row, dict) or set(ct_row.keys()) != req_sct_keys:
            _fail("ME_STATIC_COST_ROW_KEYS_MISMATCH", s_ct)
        tk_v = _assert_finite_num(ct_row["tick"], f"cost.{s_ct}.tick")
        fi_v = _assert_finite_num(ct_row["fee_intraday_ticks"], f"cost.{s_ct}.fi")
        fo_v = _assert_finite_num(ct_row["fee_overnight_ticks"], f"cost.{s_ct}.fo")
        fm_v = _assert_finite_num(ct_row["fee_max_ticks"], f"cost.{s_ct}.fm")
        fb_v = _assert_finite_num(ct_row["fee_buffer_mult"], f"cost.{s_ct}.fb")
        if tk_v <= 0.0 or fi_v < 0.0 or fo_v < 0.0 or abs(fm_v - max(fi_v, fo_v)) > 1e-12 or abs(fb_v - FEE_BUFFER_MULT) > 1e-12 or not isinstance(ct_row["is_estimated_provisional"], bool):
            _fail("ME_STATIC_COST_VALUES_INVALID", f"{s_ct}:{ct_row}")
    if mep["me_pullback_quiet_policy"] != ME_PULLBACK_QUIET_DEFERRED_VALUE or mep["me_pullback_quiet_deferred_count"] != n_dec or mep["me_pullback_quiet_non_deferred_count"] != 0:
        _fail("ME_PULLBACK_QUIET_CONSERVATION_BREACH", f"policy={mep['me_pullback_quiet_policy']} def={mep['me_pullback_quiet_deferred_count']} non={mep['me_pullback_quiet_non_deferred_count']}")
    _c2_over_c1_by_sym = [
        (2.0 + float(sct[s_r]["fee_max_ticks"]) * float(sct[s_r]["fee_buffer_mult"]))
        / (1.0 + float(sct[s_r]["fee_max_ticks"]) * float(sct[s_r]["fee_buffer_mult"]))
        for s_r in D10_SYMBOLS
    ]
    d10_c2_over_c1_min = min(_c2_over_c1_by_sym)
    d10_c2_over_c1_max = max(_c2_over_c1_by_sym)
    ov_me = mep["overall"]
    expected_me_keys = {
        "ME_limit_lock": frozenset({"CONFIRMED", "SUSPECTED", "EXCLUDED", "UNKNOWN"}),
        "ME_limit_lock_direction": frozenset({"LIMIT_LOCK_UP", "LIMIT_LOCK_DOWN", "UNKNOWN"}),
        "ME_bg_dormant": frozenset({"TRUE", "FALSE", "UNKNOWN"}),
        "me_local_quiet_in_active_bg": frozenset({"TRUE", "FALSE", "UNKNOWN"}),
    }
    me_unit_qkeys = (
        "me_local_quantiles", "me_bg_quantiles",
        "bg_r0_ratio_quantiles", "bg_r1_ratio_quantiles", "bg_r2_ratio_quantiles", "bg_r0_to_2_ratio_quantiles",
    )
    me_nonneg_qkeys = (
        "atr14_raw_quantiles", "atr60_raw_quantiles",
        "bg_net_disp_ticks_quantiles", "bg_net_disp_atr60_quantiles", "median_range_ratio_quantiles",
    )
    me_cost_qkeys = ("cost_1t_over_atr14_raw_quantiles", "cost_2t_over_atr14_raw_quantiles")
    me_all_qkeys = me_unit_qkeys + me_nonneg_qkeys + me_cost_qkeys

    _me_scope_keys = frozenset({
        "ME_bg_dormant", "ME_limit_lock", "ME_limit_lock_direction",
        "atr14_raw_quantiles", "atr60_raw_quantiles",
        "bg_net_disp_atr60_quantiles", "bg_net_disp_ticks_quantiles",
        "bg_r0_ratio_quantiles", "bg_r0_to_2_ratio_quantiles",
        "bg_r1_ratio_quantiles", "bg_r2_ratio_quantiles",
        "conflict_counts", "cost_1t_over_atr14_raw_quantiles", "cost_2t_over_atr14_raw_quantiles",
        "cross_tab_dormant_x_local_quiet", "lock_direction_counts",
        "max_consecutive_flat_bars", "me_bg_quantiles", "me_local_quantiles",
        "me_local_quiet_excluding_bg_dormant_count", "me_local_quiet_in_active_bg",
        "median_range_ratio_quantiles", "total_decision_bars",
    })

    all_segs_ge168 = bool(zero_dg_bad and int(fq_map["MA120_168"]["count"]) == EXPECTED_MAIN_SEGMENTS_COUNT)

    def _verify_me_scope(
        node: Dict[str, Any],
        ma_node: Dict[str, Any],
        exp_denom: int,
        label: str,
        *,
        seg_cap: int = EXPECTED_MAIN_SEGMENTS_COUNT,
        full_seg_scope: bool = False,
    ) -> None:
        _assert_exact_keys(node, _me_scope_keys, "ME_SCOPE_KEYS_MISMATCH", label)
        if node["total_decision_bars"] != exp_denom:
            _fail("ME_SCOPE_DENOM_MISMATCH", f"{label}: {node['total_decision_bars']} != {exp_denom}")
        for fld, req_keys in expected_me_keys.items():
            if set(node[fld].keys()) != req_keys:
                _fail("ME_STATE_KEYS_MISMATCH", f"{label}.{fld}: {sorted(node[fld].keys())}")
        for fld in ("ME_limit_lock", "ME_limit_lock_direction", "ME_bg_dormant", "me_local_quiet_in_active_bg", "conflict_counts"):
            for k, v in node[fld].items():
                _assert_exact_keys(v, frozenset({"count", "rate"}), "ME_STATE_STAT_KEYS_MISMATCH", f"{label}.{fld}.{k}")
                _assert_rate(v["count"], exp_denom, v["rate"], f"{label}.{fld}.{k}")
            if sum(v["count"] for v in node[fld].values()) != exp_denom:
                _fail("ME_STATE_SUM_MISMATCH", f"{label}.{fld}")
        for k_ct, v_ct in node["cross_tab_dormant_x_local_quiet"].items():
            _assert_nonneg_int(v_ct, f"{label}.ct.{k_ct}")
        if sum(node["cross_tab_dormant_x_local_quiet"].values()) != exp_denom:
            _fail("ME_CROSSTAB_SUM_MISMATCH", label)
        # Cross-tab marginal parity against ME_bg_dormant and me_local_quiet_in_active_bg
        d_marg = {"TRUE": 0, "FALSE": 0, "UNKNOWN": 0}
        l_marg = {"TRUE": 0, "FALSE": 0, "UNKNOWN": 0}
        for k_ct, v_ct in node["cross_tab_dormant_x_local_quiet"].items():
            parts_ct = k_ct.split("|")
            if len(parts_ct) != 2 or not parts_ct[0].startswith("dormant=") or not parts_ct[1].startswith("local_quiet="):
                _fail("ME_CROSSTAB_KEY_INVALID", f"{label}:{k_ct}")
            dv_ct = parts_ct[0].split("=", 1)[1]
            lv_ct = parts_ct[1].split("=", 1)[1]
            if dv_ct not in d_marg or lv_ct not in l_marg:
                _fail("ME_CROSSTAB_VALUE_INVALID", f"{label}:{k_ct}")
            d_marg[dv_ct] += int(v_ct)
            l_marg[lv_ct] += int(v_ct)
            if dv_ct == "UNKNOWN" and lv_ct != "UNKNOWN" and int(v_ct) > 0:
                _fail("ME_CROSSTAB_IMPOSSIBLE_UNKNOWN_CELL", f"{label}:{k_ct}={v_ct}")
        for st_m in ("TRUE", "FALSE", "UNKNOWN"):
            if d_marg[st_m] != node["ME_bg_dormant"][st_m]["count"]:
                _fail("ME_CROSSTAB_DORMANT_MARGINAL_MISMATCH", f"{label}.{st_m}")
            if l_marg[st_m] != node["me_local_quiet_in_active_bg"][st_m]["count"]:
                _fail("ME_CROSSTAB_LOCAL_MARGINAL_MISMATCH", f"{label}.{st_m}")
        # Lock direction exact parity with lock_direction_counts, ME_limit_lock, and conflict_counts
        if not set(node["lock_direction_counts"].keys()).issubset(expected_me_keys["ME_limit_lock_direction"]):
            _fail("ME_LOCK_DIR_KEYS_MISMATCH", f"{label}:{sorted(node['lock_direction_counts'].keys())}")
        for k_ld, v_ld in node["lock_direction_counts"].items():
            _assert_nonneg_int(v_ld, f"{label}.ld.{k_ld}")
        for k_ld in expected_me_keys["ME_limit_lock_direction"]:
            v_ld = node["lock_direction_counts"].get(k_ld, 0)
            if v_ld != node["ME_limit_lock_direction"][k_ld]["count"]:
                _fail("ME_LOCK_DIR_VS_STATE_MISMATCH", f"{label}.{k_ld}: {v_ld} != {node['ME_limit_lock_direction'][k_ld]['count']}")
        if sum(node["lock_direction_counts"].values()) != exp_denom:
            _fail("ME_LOCK_DIR_SUM_MISMATCH", label)
        lock_active_cnt = node["ME_limit_lock"]["CONFIRMED"]["count"] + node["ME_limit_lock"]["SUSPECTED"]["count"]
        lock_dir_active_cnt = node["ME_limit_lock_direction"]["LIMIT_LOCK_UP"]["count"] + node["ME_limit_lock_direction"]["LIMIT_LOCK_DOWN"]["count"]
        if lock_dir_active_cnt != lock_active_cnt:
            _fail("ME_LOCK_DIR_ACTIVE_VS_LOCK_STATUS_MISMATCH", f"{label}: dir={lock_dir_active_cnt} != lock={lock_active_cnt}")
        if node["ME_limit_lock_direction"]["UNKNOWN"]["count"] != (node["ME_limit_lock"]["EXCLUDED"]["count"] + node["ME_limit_lock"]["UNKNOWN"]["count"]):
            _fail("ME_LOCK_DIR_UNKNOWN_VS_EXCLUDED_MISMATCH", label)
        if node["conflict_counts"].get("LIMIT_LOCK_CURRENT_SUPERSEDES_ME", {}).get("count", 0) != lock_active_cnt:
            _fail("ME_LOCK_CONFLICT_VS_LOCK_STATUS_MISMATCH", label)
        _assert_nonneg_int(node["max_consecutive_flat_bars"], f"{label}.max_consec_flat")
        if node["max_consecutive_flat_bars"] > exp_denom:
            _fail("ME_MAX_CONSEC_FLAT_EXCEEDS_DENOM", label)
        exp_excl = sum(
            int(v)
            for k, v in node["cross_tab_dormant_x_local_quiet"].items()
            if k.endswith("|local_quiet=TRUE") and not k.startswith("dormant=TRUE|")
        )
        if node["me_local_quiet_excluding_bg_dormant_count"] != exp_excl:
            _fail("ME_LOCAL_QUIET_EXCL_DORMANT_MISMATCH", label)
        # Validate ALL 13 ME quantile dicts + cross-quantile inequalities
        for qk in me_unit_qkeys:
            _assert_quantile_dict(node[qk], f"{label}.{qk}", pct_keys=("p05", "p25", "p50", "p75", "p95"), min_bound=0.0, max_bound=1.0, max_count=exp_denom)
        for qk in me_nonneg_qkeys:
            _assert_quantile_dict(node[qk], f"{label}.{qk}", pct_keys=("p05", "p25", "p50", "p75", "p95"), min_bound=0.0, max_count=exp_denom)
        for qk in me_cost_qkeys:
            _assert_quantile_dict(node[qk], f"{label}.{qk}", pct_keys=("p05", "p25", "p50", "p75", "p95"), min_bound=0.0, max_count=exp_denom)
        a14_q = node["atr14_raw_quantiles"]
        a60_q = node["atr60_raw_quantiles"]
        c1_q = node["cost_1t_over_atr14_raw_quantiles"]
        c2_q = node["cost_2t_over_atr14_raw_quantiles"]
        if a60_q["count"] > a14_q["count"]:
            _fail("ME_ATR60_COUNT_EXCEEDS_ATR14", f"{label}: {a60_q['count']} > {a14_q['count']}")
        if c1_q["count"] != c2_q["count"] or c1_q["count"] > a14_q["count"]:
            _fail("ME_COST_ATR14_COUNT_INVALID", f"{label}: c1={c1_q['count']} c2={c2_q['count']} a14={a14_q['count']}")
        if (a14_q["count"] - c1_q["count"]) > _q_upper_le(a14_q, 0.0):
            _fail("ME_COST_ZERO_ATR14_EXCEEDS_QUANTILE_UB", f"{label}: z={a14_q['count'] - c1_q['count']} > ub={_q_upper_le(a14_q, 0.0)}")
        if c1_q["count"] > 0:
            if float(c1_q["min"]) <= 0.0:
                _fail("ME_COST_1T_NONPOSITIVE", f"{label}: min={c1_q['min']}")
            for sk_q in ("min", "p05", "p25", "p50", "p75", "p95", "max", "mean"):
                c1_v = float(c1_q[sk_q])
                c2_v = float(c2_q[sk_q])
                if c2_v <= c1_v:
                    _fail("ME_COST_2T_NOT_GT_COST_1T", f"{label}.{sk_q}: c2={c2_v} <= c1={c1_v}")
                if c2_v < d10_c2_over_c1_min * c1_v - 1e-4 or c2_v > d10_c2_over_c1_max * c1_v + 1e-4:
                    _fail("ME_COST_2T_OVER_1T_OUTSIDE_D10_BOUNDS", f"{label}.{sk_q}: {c2_v}/{c1_v}={c2_v/c1_v:.6f} not in [{d10_c2_over_c1_min:.6f}, {d10_c2_over_c1_max:.6f}]")
        # Exact parity-dependent discrete quantile lattice validation (me_local: k/5; me_bg/bg_r*: k/80; bg_net_disp_ticks: int)
        _assert_discrete_quantile_lattice(node["me_local_quantiles"], 5, _Q_GRID_05_95, f"{label}.me_local")
        for qk_80 in ("me_bg_quantiles", "bg_r0_ratio_quantiles", "bg_r1_ratio_quantiles", "bg_r2_ratio_quantiles", "bg_r0_to_2_ratio_quantiles"):
            _assert_discrete_quantile_lattice(node[qk_80], 80, _Q_GRID_05_95, f"{label}.{qk_80}")
        _assert_discrete_quantile_lattice(node["bg_net_disp_ticks_quantiles"], 1, _Q_GRID_05_95, f"{label}.bg_net_disp_ticks")
        bgc = node["me_bg_quantiles"]["count"]
        for rk_bg in ("bg_r0_ratio_quantiles", "bg_r1_ratio_quantiles", "bg_r2_ratio_quantiles", "bg_r0_to_2_ratio_quantiles", "bg_net_disp_ticks_quantiles"):
            if node[rk_bg]["count"] != bgc:
                _fail("ME_BG_WINDOW_COUNT_MISMATCH", f"{label}.{rk_bg}")
        if bgc > node["me_local_quantiles"]["count"] or node["median_range_ratio_quantiles"]["count"] > bgc or node["bg_net_disp_atr60_quantiles"]["count"] > min(bgc, a60_q["count"]):
            _fail("ME_WINDOW_COUNT_ORDER_BROKEN", label)
        # Lower bounds on bg_net_disp_atr60 & median_range_ratio counts (blocks null-wipes!)
        if (bgc - node["bg_net_disp_atr60_quantiles"]["count"]) > _q_upper_le(a60_q, 0.0):
            _fail("ME_BG_NET_DISP_ATR60_COUNT_BELOW_NONZERO_ATR60", f"{label}: miss={bgc - node['bg_net_disp_atr60_quantiles']['count']} > ub={_q_upper_le(a60_q, 0.0)}")
        lq_decided_cnt = node["me_local_quiet_in_active_bg"]["TRUE"]["count"] + node["me_local_quiet_in_active_bg"]["FALSE"]["count"]
        if node["median_range_ratio_quantiles"]["count"] < lq_decided_cnt:
            _fail("ME_MEDIAN_RATIO_COUNT_LT_DECIDED_LOCAL_QUIET", f"{label}: mrr={node['median_range_ratio_quantiles']['count']} < decided={lq_decided_cnt}")
        if (bgc - node["median_range_ratio_quantiles"]["count"]) > _q_upper_ge(node["bg_r0_ratio_quantiles"], 41.0 / 80.0):
            _fail("ME_MEDIAN_RATIO_MISSING_EXCEEDS_ZERO_MEDIAN_UB", f"{label}: miss={bgc - node['median_range_ratio_quantiles']['count']}")
        if bgc > 0:
            markov_ub_mrr = int(math.floor(((float(node["bg_r0_ratio_quantiles"]["mean"]) + 5e-9) * float(bgc)) / (41.0 / 80.0)))
            if (bgc - node["median_range_ratio_quantiles"]["count"]) > markov_ub_mrr:
                _fail("ME_MEDIAN_RATIO_MISSING_EXCEEDS_MARKOV_UB", f"{label}: miss={bgc - node['median_range_ratio_quantiles']['count']} > markov={markov_ub_mrr}")
        if (bgc - node["median_range_ratio_quantiles"]["count"]) < _q_lower_ge(node["bg_r0_ratio_quantiles"], 41.0 / 80.0):
            _fail("ME_MEDIAN_RATIO_MISSING_BELOW_ZERO_MEDIAN_LB", f"{label}: miss={bgc - node['median_range_ratio_quantiles']['count']} < lb={_q_lower_ge(node['bg_r0_ratio_quantiles'], 41.0 / 80.0)}")
        # Universal bg_net_disp_atr60 == 0 <=> bg_net_disp_ticks == 0 equivalence across ALL 24 scopes
        if bgc > 0:
            nda_sc = node["bg_net_disp_atr60_quantiles"]
            ndt_sc = node["bg_net_disp_ticks_quantiles"]
            miss_nda_sc = ndt_sc["count"] - nda_sc["count"]
            if _q_lower_le(nda_sc, 0.0) > _q_upper_le(ndt_sc, 0.0) or (_q_lower_le(ndt_sc, 0.0) - miss_nda_sc) > _q_upper_le(nda_sc, 0.0):
                _fail("ME_BG_NET_DISP_ATR60_ZERO_COUNT_MISMATCH", label)
        # Cross-module streak count binding against ma_coverage (exact valid-bar streak thresholds: local=5, atr14=15, atr60=61, bg=85)
        bm_ma = ma_node["by_ma"]
        if node["me_local_quantiles"]["count"] != bm_ma["MA5"]["ma_value_ready"]["count"]:
            _fail("ME_LOCAL_COUNT_NEQ_MA5", f"{label}: {node['me_local_quantiles']['count']} != {bm_ma['MA5']['ma_value_ready']['count']}")
        if not (bm_ma["MA20"]["ma_value_ready"]["count"] <= a14_q["count"] <= bm_ma["MA10"]["ma_value_ready"]["count"]):
            _fail("ME_ATR14_COUNT_OUTSIDE_MA10_MA20", f"{label}: {a14_q['count']}")
        if not (bm_ma["MA35"]["ma_history32_ready"]["count"] <= a60_q["count"] <= bm_ma["MA60"]["ma_value_ready"]["count"]):
            _fail("ME_ATR60_COUNT_OUTSIDE_MA35H32_MA60", f"{label}: {a60_q['count']}")
        if not (bm_ma["MA60"]["ma_history32_ready"]["count"] <= bgc <= bm_ma["MA50"]["ma_d2_history32_ready"]["count"]):
            _fail("ME_BG_COUNT_OUTSIDE_MA50D2_MA60H32", f"{label}: {bgc}")
        if bgc > 0:
            r0_q = node["bg_r0_ratio_quantiles"]
            r1_q = node["bg_r1_ratio_quantiles"]
            r2_q = node["bg_r2_ratio_quantiles"]
            r02_q = node["bg_r0_to_2_ratio_quantiles"]
            mbg_q = node["me_bg_quantiles"]
            rsum = float(r0_q["mean"]) + float(r1_q["mean"]) + float(r2_q["mean"])
            if abs(float(r02_q["mean"]) - rsum) > 1e-5:
                _fail("ME_BG_R0_TO_2_MEAN_MISMATCH", f"{label}: {r02_q['mean']} != {rsum}")
            # Disjoint partition identity on integer tick ranges: r=0, r=1, r>=2 (me_bg) sum to 1.0 identically
            if abs(float(mbg_q["mean"]) + float(r0_q["mean"]) + float(r1_q["mean"]) - 1.0) > 1e-5:
                _fail("ME_BG_DISJOINT_PARTITION_SUM_MISMATCH", f"{label}: me_bg+r0+r1={float(mbg_q['mean']) + float(r0_q['mean']) + float(r1_q['mean']):.6f}")
            if float(mbg_q["min"]) < 1.0 - float(r0_q["max"]) - float(r1_q["max"]) - 1e-6 or float(mbg_q["max"]) > 1.0 - float(r0_q["min"]) - float(r1_q["min"]) + 1e-6:
                _fail("ME_BG_DISJOINT_MINMAX_IMPOSSIBLE", label)
            # Pointwise r0_to_2 = r0 + r1 + r2 upper/lower & quantile-level bounds
            if float(r02_q["max"]) > min(1.0, float(r0_q["max"]) + float(r1_q["max"]) + float(r2_q["max"])) + 1e-7:
                _fail("ME_BG_R0_TO_2_MAX_EXCEEDS_COMPONENT_SUM", f"{label}: {r02_q['max']} > {r0_q['max']}+{r1_q['max']}+{r2_q['max']}")
            if float(r02_q["min"]) < float(r0_q["min"]) + float(r1_q["min"]) + float(r2_q["min"]) - 1e-7:
                _fail("ME_BG_R0_TO_2_MIN_BELOW_COMPONENT_SUM", f"{label}: {r02_q['min']}")
            for sk_d in ("min", "p05", "p25", "p50", "p75", "p95", "max", "mean"):
                if float(r02_q[sk_d]) < max(float(r0_q[sk_d]), float(r1_q[sk_d]), float(r2_q[sk_d])) - 1e-8:
                    _fail("ME_BG_R0_TO_2_DOMINANCE_BROKEN", f"{label}.{sk_d}")
                if float(r2_q[sk_d]) > float(mbg_q[sk_d]) + 1e-8:
                    _fail("ME_BG_R2_EXCEEDS_ME_BG", f"{label}.{sk_d}: r2={r2_q[sk_d]} > mbg={mbg_q[sk_d]}")
            if float(r0_q["max"]) + float(r1_q["min"]) + float(r2_q["min"]) > 1.0 + 1e-7:
                _fail("ME_BG_R0_MAX_PLUS_R1R2_MIN_EXCEEDS_1", f"{label}: {r0_q['max']}+{r1_q['min']}+{r2_q['min']}")
            for sk_q in ("p05", "p25", "p50", "p75", "p95"):
                ub_r02_q = min(
                    1.0,
                    float(r0_q[sk_q]) + float(r1_q["max"]) + float(r2_q["max"]),
                    float(r1_q[sk_q]) + float(r0_q["max"]) + float(r2_q["max"]),
                    float(r2_q[sk_q]) + float(r0_q["max"]) + float(r1_q["max"]),
                )
                lb_r02_q = max(
                    float(r0_q[sk_q]) + float(r1_q["min"]) + float(r2_q["min"]),
                    float(r1_q[sk_q]) + float(r0_q["min"]) + float(r2_q["min"]),
                    float(r2_q[sk_q]) + float(r0_q["min"]) + float(r1_q["min"]),
                )
                if float(r02_q[sk_q]) > ub_r02_q + 1e-7 or float(r02_q[sk_q]) < lb_r02_q - 1e-7:
                    _fail("ME_BG_R0_TO_2_QUANTILE_BOUNDS_BROKEN", f"{label}.{sk_q}")
            # Pointwise me_bg = 1 - r0 - r1 mirror order-statistics & Bonferroni #(me_bg == 1.0) bounds
            for q1_m, q2_m in (("min", "max"), ("p05", "p95"), ("p25", "p75"), ("p50", "p50"), ("p75", "p25"), ("p95", "p05"), ("max", "min")):
                if float(r1_q["max"]) <= 1e-9 and abs(float(mbg_q[q1_m]) - (1.0 - float(r0_q[q2_m]))) > 1e-6:
                    _fail("ME_BG_MIRROR_R0_QUANTILE_MISMATCH", f"{label}.{q1_m}: mbg={mbg_q[q1_m]} vs 1-r0.{q2_m}={1.0 - float(r0_q[q2_m]):.6f}")
                if float(r0_q["max"]) <= 1e-9 and abs(float(mbg_q[q1_m]) - (1.0 - float(r1_q[q2_m]))) > 1e-6:
                    _fail("ME_BG_MIRROR_R1_QUANTILE_MISMATCH", f"{label}.{q1_m}")
                ub_mbg = 1.0 - max(float(r0_q[q2_m]) + float(r1_q["min"]), float(r1_q[q2_m]) + float(r0_q["min"]))
                lb_mbg = 1.0 - min(float(r0_q[q2_m]) + float(r1_q["max"]), float(r1_q[q2_m]) + float(r0_q["max"]))
                if float(mbg_q[q1_m]) > ub_mbg + 1e-6 or float(mbg_q[q1_m]) < lb_mbg - 1e-6:
                    _fail("ME_BG_DISJOINT_QUANTILE_BOUNDS_BROKEN", f"{label}.{q1_m}: {mbg_q[q1_m]} not in [{lb_mbg:.6f}, {ub_mbg:.6f}]")
                if float(r02_q[q1_m]) < (1.0 - float(mbg_q[q2_m])) + float(r2_q["min"]) - 1e-6:
                    _fail("ME_BG_R0_TO_2_MIRROR_BELOW_LB", f"{label}.{q1_m}: r02={r02_q[q1_m]} < {(1.0 - float(mbg_q[q2_m])) + float(r2_q['min']):.6f}")
            if _q_upper_ge(mbg_q, 1.0) < max(0, _q_lower_le(r0_q, 0.0) + _q_lower_le(r1_q, 0.0) - bgc):
                _fail("ME_BG_EQ1_BELOW_BONFERRONI_LB", label)
            if _q_lower_ge(mbg_q, 1.0) > min(_q_upper_le(r0_q, 0.0), _q_upper_le(r1_q, 0.0)):
                _fail("ME_BG_EQ1_EXCEEDS_BONFERRONI_UB", label)
        # Physical consistency of max_consecutive_flat_bars & median_range_ratio==0 against me_local, bg_r0, me_bg, r02 & mrr.count
        mf_b = node["max_consecutive_flat_bars"]
        ml_q = node["me_local_quantiles"]
        mrr_q = node["median_range_ratio_quantiles"]
        if mrr_q["count"] > 0 and float(mrr_q["min"]) <= 1e-9:
            if ml_q["count"] == 0 or float(ml_q["min"]) > 0.40 + 1e-9:
                _fail("ME_LOCAL_MIN_CONTRADICTS_ZERO_MEDIAN_RATIO", f"{label}: mrr.min={mrr_q['min']} ml.min={ml_q['min']}")
        if _q_lower_le(mrr_q, 0.0) > _q_upper_le(ml_q, 0.40):
            _fail("ME_LOCAL_LE04_COUNT_BELOW_ZERO_MRR_COUNT", f"{label}: mrr0_lb={_q_lower_le(mrr_q, 0.0)} > ml_le04_ub={_q_upper_le(ml_q, 0.40)}")
        if mf_b >= 5:
            if ml_q["count"] == 0 or float(ml_q["min"]) > 1e-9:
                _fail("ME_MAX_CONSEC_FLAT_CONTRADICTS_ME_LOCAL_MIN", f"{label}: max_flat={mf_b} ml.min={ml_q['min']}")
        elif mf_b >= 1 and (ml_q["count"] == exp_denom or (full_seg_scope and all_segs_ge168 and ml_q["count"] > 0)):
            if float(ml_q["min"]) > float(5 - mf_b) / 5.0 + 1e-9:
                _fail("ME_MAX_CONSEC_FLAT_CONTRADICTS_ME_LOCAL_MIN", f"{label}: max_flat={mf_b} ml.min={ml_q['min']}")
        if mf_b >= 85:
            if (
                bgc == 0
                or float(node["bg_r0_ratio_quantiles"]["max"]) < 1.0 - 1e-9
                or float(node["me_bg_quantiles"]["min"]) > 1e-9
                or float(node["bg_r0_to_2_ratio_quantiles"]["max"]) < 1.0 - 1e-9
                or mrr_q["count"] >= bgc
            ):
                _fail("ME_MAX_CONSEC_FLAT_GE85_CONTRADICTS_BG", f"{label}: max_flat={mf_b} r0.max={node['bg_r0_ratio_quantiles']['max']}")
        elif mf_b >= 6 and bgc > 0 and (bgc == exp_denom or (full_seg_scope and all_segs_ge168)):
            k_bg_flat = min(80, mf_b - 5)
            if (
                float(node["bg_r0_ratio_quantiles"]["max"]) < float(k_bg_flat) / 80.0 - 1e-9
                or float(node["me_bg_quantiles"]["min"]) > 1.0 - float(k_bg_flat) / 80.0 + 1e-9
                or float(node["bg_r0_to_2_ratio_quantiles"]["max"]) < float(k_bg_flat) / 80.0 - 1e-9
                or (k_bg_flat >= 41 and mrr_q["count"] >= bgc)
            ):
                _fail("ME_MAX_CONSEC_FLAT_CONTRADICTS_BG_R0_MAX", f"{label}: max_flat={mf_b} k_bg={k_bg_flat} r0.max={node['bg_r0_ratio_quantiles']['max']} mbg.min={node['me_bg_quantiles']['min']} mrr={mrr_q['count']}/{bgc}")
        # Lower bounds on max_consecutive_flat_bars, me_local vs me_bg sliding-window conservation & atr60 vs atr14 dominance
        if a14_q["count"] > 0 and float(a14_q["min"]) <= 1e-9 and mf_b < 14:
            _fail("ME_MAX_CONSEC_FLAT_BELOW_ZERO_ATR14_FLOOR", f"{label}: max_flat={mf_b} < 14 while atr14.min==0")
        if mf_b == 0 and bgc > 0:
            r0_q_chk = node["bg_r0_ratio_quantiles"]
            if float(r0_q_chk["mean"]) * float(bgc) > 44.0 * float(seg_cap + dg_cnt) + 1.0 or _q_lower_gt0(r0_q_chk) > 84 * (seg_cap + dg_cnt):
                _fail("ME_MAX_CONSEC_FLAT_ZERO_CONTRADICTS_BG_R0", f"{label}: max_flat=0 while bg_r0 sum={float(r0_q_chk['mean']) * bgc:.1f}")
        if bgc > 0 and ml_q["count"] > 0:
            diff_loc_bg = abs(float(node["me_bg_quantiles"]["mean"]) * float(bgc) - float(ml_q["mean"]) * float(ml_q["count"]))
            if diff_loc_bg > 84.0 * float(seg_cap + dg_cnt) + 1.0:
                _fail("ME_LOCAL_VS_BG_WINDOW_CONSERVATION_BROKEN", f"{label}: |sum_bg-sum_loc|={diff_loc_bg:.1f} > {84 * (seg_cap + dg_cnt)}")
        if a60_q["count"] > 0 and a14_q["count"] > 0:
            if _q_lower_ge(a60_q, (70.0 / 60.0) * float(a14_q["max"]) + 1e-4) > 46 * (seg_cap + dg_cnt):
                _fail("ME_ATR60_EXCEEDS_ATR14_MOVING_AVG_CEIL", f"{label}: atr60 exceeds (70/60)*atr14.max={70.0 / 60.0 * float(a14_q['max']):.4f}")
            if _q_lower_lt(a60_q, (56.0 / 60.0) * float(a14_q["min"]) - 1e-4) > 46 * (seg_cap + dg_cnt):
                _fail("ME_ATR60_BELOW_ATR14_MOVING_AVG_FLOOR", f"{label}: atr60 below (56/60)*atr14.min={56.0 / 60.0 * float(a14_q['min']):.4f}")
            s14_m = float(a14_q["mean"]) * float(a14_q["count"])
            s60_m = float(a60_q["mean"]) * float(a60_q["count"])
            if s60_m > (70.0 / 60.0) * s14_m + 46.0 * float(seg_cap + dg_cnt) * float(a60_q["max"]) + 1.0:
                _fail("ME_ATR60_MEAN_EXCEEDS_ATR14_TELESCOPING_CEIL", f"{label}: sum60={s60_m:.2f} sum14={s14_m:.2f}")
            if s60_m < (56.0 / 60.0) * max(0.0, s14_m - 84.0 * float(seg_cap + dg_cnt) * float(a14_q["max"])) - 1.0:
                _fail("ME_ATR60_MEAN_BELOW_ATR14_TELESCOPING_FLOOR", f"{label}: sum60={s60_m:.2f} sum14={s14_m:.2f}")
        # Allowed conflict_counts keys & exact conflict vs UNKNOWN/window accounting
        allowed_conflict_keys = frozenset(
            {
                "NONE", "INSUFFICIENT_HISTORY_BG", "LIMIT_LOCK_CURRENT_SUPERSEDES_ME",
                "LIMIT_LOCK_IN_WINDOW_CONFLICT", "DATA_MISSING_OR_INVALID",
                "HALT_ACTIVE", "OVERLAP_BG_DORMANT_AND_LOCAL_QUIET", "ZERO_BG_MEDIAN_DENOM",
            }
        )
        if not set(node["conflict_counts"].keys()).issubset(allowed_conflict_keys):
            _fail("ME_CONFLICT_KEYS_INVALID", f"{label}:{sorted(node['conflict_counts'].keys())}")
        any_unk_me = sum(int(v) for k, v in node["cross_tab_dormant_x_local_quiet"].items() if "UNKNOWN" in k)
        none_cf = node["conflict_counts"].get("NONE", {}).get("count", 0)
        ovlp_cf = node["conflict_counts"].get("OVERLAP_BG_DORMANT_AND_LOCAL_QUIET", {}).get("count", 0)
        if ovlp_cf != node["cross_tab_dormant_x_local_quiet"].get("dormant=TRUE|local_quiet=TRUE", 0):
            _fail("ME_CONFLICT_OVERLAP_NEQ_CROSSTAB", f"{label}: ovlp={ovlp_cf} != ct_TT={node['cross_tab_dormant_x_local_quiet'].get('dormant=TRUE|local_quiet=TRUE', 0)}")
        if none_cf + ovlp_cf + any_unk_me != exp_denom:
            _fail("ME_CONFLICT_NONE_ACCOUNTING_MISMATCH", f"{label}: none={none_cf} ovlp={ovlp_cf} any_unk={any_unk_me} denom={exp_denom}")
        zero_med_cf = node["conflict_counts"].get("ZERO_BG_MEDIAN_DENOM", {}).get("count", 0)
        ct_non_unk_dorm_unk_lq = node["cross_tab_dormant_x_local_quiet"].get("dormant=FALSE|local_quiet=UNKNOWN", 0) + node["cross_tab_dormant_x_local_quiet"].get("dormant=TRUE|local_quiet=UNKNOWN", 0)
        if zero_med_cf > min(bgc - node["median_range_ratio_quantiles"]["count"], ct_non_unk_dorm_unk_lq):
            _fail("ME_CONFLICT_ZERO_BG_MEDIAN_IMPOSSIBLE", f"{label}: zero_med={zero_med_cf}")
        insuff_bg_cf = node["conflict_counts"].get("INSUFFICIENT_HISTORY_BG", {}).get("count", 0)
        if insuff_bg_cf > exp_denom - bgc:
            _fail("ME_CONFLICT_INSUFF_BG_EXCEEDS_MISSING_BG", f"{label}: {insuff_bg_cf} > {exp_denom - bgc}")
        if insuff_bg_cf + lock_active_cnt < exp_denom - bgc:
            _fail("ME_CONFLICT_INSUFF_BG_BELOW_MISSING_BG", f"{label}: insuff={insuff_bg_cf} lock={lock_active_cnt} < miss_bg={exp_denom - bgc}")
        if node["conflict_counts"].get("DATA_MISSING_OR_INVALID", {}).get("count", 0) != 0 or node["conflict_counts"].get("HALT_ACTIVE", {}).get("count", 0) != 0:
            _fail("ME_CONFLICT_FABRICATED_MISSING_OR_HALT", label)
        lock_win_cf = node["conflict_counts"].get("LIMIT_LOCK_IN_WINDOW_CONFLICT", {}).get("count", 0)
        ct_uu = node["cross_tab_dormant_x_local_quiet"].get("dormant=UNKNOWN|local_quiet=UNKNOWN", 0)
        b2_bg_lock_cf = ct_uu - insuff_bg_cf - lock_active_cnt
        b3_loc_lock_cf = ct_non_unk_dorm_unk_lq - zero_med_cf
        if b2_bg_lock_cf < 0 or b3_loc_lock_cf < 0 or (b2_bg_lock_cf + b3_loc_lock_cf) != lock_win_cf:
            _fail("ME_CONFLICT_UNKNOWN_PARTITION_BROKEN", f"{label}: b2={b2_bg_lock_cf} b3={b3_loc_lock_cf} lock_win={lock_win_cf}")
        if lock_win_cf > 84 * (lock_active_cnt + seg_cap):
            _fail("ME_CONFLICT_LOCK_WINDOW_EXCEEDS_CEILING", f"{label}: {lock_win_cf} > {84 * (lock_active_cnt + seg_cap)}")
        if b3_loc_lock_cf > 4 * (lock_active_cnt + seg_cap):
            _fail("ME_CONFLICT_LOCAL_LOCK_WINDOW_EXCEEDS_CEILING", f"{label}: {b3_loc_lock_cf} > {4 * (lock_active_cnt + seg_cap)}")
        # Threshold, Markov & exact in-BG-universe Bonferroni count bounds on ME_bg_dormant.TRUE and me_local_quiet_in_active_bg.TRUE
        miss_bg_u = exp_denom - bgc
        dm_t = node["ME_bg_dormant"]["TRUE"]["count"]
        dm_u = node["ME_bg_dormant"]["UNKNOWN"]["count"]
        in_bg_dm_u = dm_u - miss_bg_u
        if in_bg_dm_u < 0:
            _fail("ME_DORMANT_UNKNOWN_LT_MISSING_BG", f"{label}: dm_u={dm_u} < miss_bg={miss_bg_u}")
        mkv_dm_ub = int(math.floor(((float(node["bg_r0_to_2_ratio_quantiles"]["mean"]) + 5e-9) * float(bgc)) / 0.90)) if bgc > 0 else 0
        ub_dm = min(_q_upper_ge(node["bg_r0_to_2_ratio_quantiles"], 0.90), _q_upper_le(node["bg_net_disp_ticks_quantiles"], 4.0), mkv_dm_ub)
        lb_dm = max(0, _q_lower_ge(node["bg_r0_to_2_ratio_quantiles"], 0.90) + _q_lower_le(node["bg_net_disp_ticks_quantiles"], 4.0) - bgc - in_bg_dm_u)
        if not (lb_dm <= dm_t <= ub_dm):
            _fail("ME_DORMANT_TRUE_IMPOSSIBLE_BY_QUANTILES", f"{label}: dm={dm_t} not in [{lb_dm}, {ub_dm}]")
        lq_t = node["me_local_quiet_in_active_bg"]["TRUE"]["count"]
        lq_u = node["me_local_quiet_in_active_bg"]["UNKNOWN"]["count"]
        in_bg_lq_u = lq_u - miss_bg_u
        if in_bg_lq_u < 0:
            _fail("ME_LOCAL_QUIET_UNKNOWN_LT_MISSING_BG", f"{label}: lq_u={lq_u} < miss_bg={miss_bg_u}")
        mkv_lq_ub = int(math.floor(((float(node["me_bg_quantiles"]["mean"]) + 5e-9) * float(bgc)) / 0.60)) if bgc > 0 else 0
        ub_lq = min(_q_upper_le(node["median_range_ratio_quantiles"], 0.50), _q_upper_ge(node["me_bg_quantiles"], 0.60), mkv_lq_ub)
        lb_lq = max(0, _q_lower_le(node["median_range_ratio_quantiles"], 0.50) + _q_lower_ge(node["me_bg_quantiles"], 0.60) - bgc - in_bg_lq_u)
        if not (lb_lq <= lq_t <= ub_lq):
            _fail("ME_LOCAL_QUIET_TRUE_IMPOSSIBLE_BY_QUANTILES", f"{label}: lq={lq_t} not in [{lb_lq}, {ub_lq}]")

    _assert_exact_keys(mep["by_symbol"], frozenset(D10_SYMBOLS), "ME_BY_SYMBOL_KEYS_MISMATCH", "me.by_symbol")
    _assert_exact_keys(mep["by_year"], frozenset(YEAR_STRS), "ME_BY_YEAR_KEYS_MISMATCH", "me.by_year")
    _assert_exact_keys(mep["by_fold"], frozenset(FOLD_NAMES), "ME_BY_FOLD_KEYS_MISMATCH", "me.by_fold")
    _verify_me_scope(ov_me, ma_ov, n_dec, "me.overall", seg_cap=EXPECTED_MAIN_SEGMENTS_COUNT, full_seg_scope=True)
    for s in D10_SYMBOLS:
        s_node = mep["by_symbol"][s]
        _verify_me_scope(s_node, mac["primary"]["by_symbol"][s], cons["by_symbol"][s], f"me.sym.{s}", seg_cap=EXPECTED_01C_SEGMENTS_BY_SYMBOL[s], full_seg_scope=True)
        # Exact algebraic & reversed order-statistic binding of static_cost_table_d10 to per-symbol cost_1t/2t_over_atr14_raw & atr14_raw
        ct_r = sct[s]
        fm_eff = float(ct_r["fee_max_ticks"]) * float(ct_r["fee_buffer_mult"])
        exp_c2_over_c1 = (2.0 + fm_eff) / (1.0 + fm_eff)
        c1_p = (1.0 + fm_eff) * float(ct_r["tick"])
        c1_s = s_node["cost_1t_over_atr14_raw_quantiles"]
        c2_s = s_node["cost_2t_over_atr14_raw_quantiles"]
        a14_s = s_node["atr14_raw_quantiles"]
        if c1_s["count"] > 0:
            for sk_q in ("min", "p05", "p25", "p50", "p75", "p95", "max", "mean"):
                if abs((float(c2_s[sk_q]) / float(c1_s[sk_q])) - exp_c2_over_c1) > 1e-4:
                    _fail("ME_COST_TABLE_RATIO_MISMATCH", f"{s}.{sk_q}: {float(c2_s[sk_q])/float(c1_s[sk_q]):.6f} != {exp_c2_over_c1:.6f}")
            exp_c1_min = c1_p / float(a14_s["max"])
            if abs(float(c1_s["min"]) - exp_c1_min) > max(1e-6, 1e-4 * exp_c1_min):
                _fail("ME_COST_TABLE_MIN_MISMATCH", f"{s}: c1.min={c1_s['min']} != {exp_c1_min}")
            if c1_s["count"] == a14_s["count"]:
                if float(a14_s["min"]) <= 0.0:
                    _fail("ME_COST_EQUAL_COUNT_WITH_ZERO_ATR14", s)
                for q_c1, q_a14 in (("p05", "p95"), ("p25", "p75"), ("p50", "p50"), ("p75", "p25"), ("p95", "p05"), ("max", "min")):
                    est_q = c1_p / float(a14_s[q_a14])
                    if abs(float(c1_s[q_c1]) - est_q) > max(1e-5, 2e-4 * est_q):
                        _fail("ME_COST_ATR14_INVERSE_ORDER_STAT_MISMATCH", f"{s}.{q_c1}: {c1_s[q_c1]} != {est_q:.8f}")
            else:
                if float(a14_s["min"]) > 1e-9:
                    _fail("ME_COST_MISSING_ON_POSITIVE_ATR14", f"{s}: c1={c1_s['count']} a14={a14_s['count']} min={a14_s['min']}")
                # Shifted inverse order-statistic brackets when z = a14.count - c1.count > 0 (never skip SHFE.ni/INE.sc!)
                z_s = a14_s["count"] - c1_s["count"]
                n_a = a14_s["count"]
                n_c = c1_s["count"]
                a14_knots = ((0.0, "min"), (0.05, "p05"), (0.25, "p25"), (0.50, "p50"), (0.75, "p75"), (0.95, "p95"), (1.0, "max"))
                for q_f, q_k in ((0.05, "p05"), (0.25, "p25"), (0.50, "p50"), (0.75, "p75"), (0.95, "p95"), (1.0, "max")):
                    w_pos = float(z_s) + (1.0 - q_f) * float(n_c - 1)
                    lo_k: Optional[str] = None
                    hi_k: Optional[str] = None
                    for kp, kk in a14_knots:
                        if math.ceil(kp * (n_a - 1)) <= math.floor(w_pos):
                            lo_k = kk
                        if hi_k is None and math.floor(kp * (n_a - 1)) >= math.ceil(w_pos):
                            hi_k = kk
                    if hi_k is not None and float(a14_s[hi_k]) > 0.0:
                        lb_c1 = c1_p / float(a14_s[hi_k])
                        if float(c1_s[q_k]) < lb_c1 - max(1e-5, 2e-4 * lb_c1):
                            _fail("ME_COST_ATR14_SHIFTED_ORDER_STAT_BELOW_LB", f"{s}.{q_k}: {c1_s[q_k]} < {lb_c1:.8f}")
                    if lo_k is not None and float(a14_s[lo_k]) > 0.0:
                        ub_c1 = c1_p / float(a14_s[lo_k])
                        if float(c1_s[q_k]) > ub_c1 + max(1e-5, 2e-4 * ub_c1):
                            _fail("ME_COST_ATR14_SHIFTED_ORDER_STAT_ABOVE_UB", f"{s}.{q_k}: {c1_s[q_k]} > {ub_c1:.8f}")
            a14_pos_mean = float(a14_s["mean"]) * float(a14_s["count"]) / float(c1_s["count"])
            if a14_pos_mean > 0.0 and float(c1_s["mean"]) < (c1_p / a14_pos_mean) - 1e-5:
                _fail("ME_COST_ATR14_JENSEN_BROKEN", f"{s}: mean={c1_s['mean']} < C/E[a14]={c1_p / a14_pos_mean:.8f}")
        # Per-symbol algebraic bounds & triangle inequality on bg_net_disp_ticks and bg_net_disp_atr60
        nda_s = s_node["bg_net_disp_atr60_quantiles"]
        ndt_s = s_node["bg_net_disp_ticks_quantiles"]
        a60_s = s_node["atr60_raw_quantiles"]
        tk_s = float(ct_r["tick"])
        if ndt_s["count"] > 0 and a60_s["count"] > 0 and a14_s["count"] > 0:
            bnd_tri = 84 * (EXPECTED_01C_SEGMENTS_BY_SYMBOL[s] + dg_cnt)
            if _q_lower_ge(ndt_s, (120.0 * float(a60_s["max"]) / tk_s) + 1e-3) > bnd_tri:
                _fail("ME_BG_NET_DISP_EXCEEDS_ATR60_TRIANGLE_INEQ", f"{s}: cap={120.0 * float(a60_s['max']) / tk_s:.2f}")
            if _q_lower_ge(ndt_s, (84.0 * float(a14_s["max"]) / tk_s) + 1e-3) > bnd_tri:
                _fail("ME_BG_NET_DISP_EXCEEDS_ATR14_TRIANGLE_INEQ", f"{s}: cap={84.0 * float(a14_s['max']) / tk_s:.2f}")
        if nda_s["count"] > 0:
            if float(a60_s["min"]) > 0.0 and float(nda_s["max"]) > (float(ndt_s["max"]) * tk_s) / float(a60_s["min"]) + 1e-4:
                _fail("ME_BG_NET_DISP_ATR60_MAX_EXCEEDS_RATIO_CEIL", f"{s}: {nda_s['max']} > {(float(ndt_s['max']) * tk_s) / float(a60_s['min']):.6f}")
            if float(a60_s["max"]) > 0.0 and float(nda_s["min"]) < (float(ndt_s["min"]) * tk_s) / float(a60_s["max"]) - 1e-4:
                _fail("ME_BG_NET_DISP_ATR60_MIN_BELOW_RATIO_FLOOR", f"{s}: {nda_s['min']} < {(float(ndt_s['min']) * tk_s) / float(a60_s['max']):.6f}")
            if nda_s["count"] == ndt_s["count"] and float(a60_s["min"]) > 0.0 and float(a60_s["max"]) > 0.0:
                for sk_nd in ("p05", "p25", "p50", "p75", "p95", "mean"):
                    lo_nd = (float(ndt_s[sk_nd]) * tk_s) / float(a60_s["max"])
                    hi_nd = (float(ndt_s[sk_nd]) * tk_s) / float(a60_s["min"])
                    if float(nda_s[sk_nd]) < lo_nd - 1e-4 or float(nda_s[sk_nd]) > hi_nd + 1e-4:
                        _fail("ME_BG_NET_DISP_ATR60_QUANTILE_OUTSIDE_RATIO_BRACKET", f"{s}.{sk_nd}: {nda_s[sk_nd]} not in [{lo_nd:.6f}, {hi_nd:.6f}]")
                if _q_lower_le(nda_s, 0.0) > _q_upper_le(ndt_s, 0.0) or _q_lower_le(ndt_s, 0.0) > _q_upper_le(nda_s, 0.0):
                    _fail("ME_BG_NET_DISP_ATR60_ZERO_COUNT_MISMATCH", s)
        mrr_s = s_node["median_range_ratio_quantiles"]
        if mrr_s["count"] > 0 and a14_s["count"] > 0:
            cap_mrr_s = (28.0 / 3.0) * float(a14_s["max"]) / tk_s
            if float(mrr_s["max"]) > cap_mrr_s + 1e-4:
                _fail("ME_MEDIAN_RANGE_RATIO_EXCEEDS_ATR14_CEIL", f"{s}: {mrr_s['max']} > {cap_mrr_s:.4f}")
    for y in YEAR_STRS:
        _verify_me_scope(mep["by_year"][y], mac["primary"]["by_year"][y], cons["by_year"][y], f"me.yr.{y}")
    for f in FOLD_NAMES:
        _verify_me_scope(mep["by_fold"][f], mac["primary"]["by_fold"][f], cons["by_fold"][f], f"me.fold.{f}")

    # Cross-axis max_consecutive_flat_bars (exact equality across symbol/year/fold per per-row streak max) & ALL 13 ME quantiles
    if ov_me["max_consecutive_flat_bars"] != max(mep["by_symbol"][s]["max_consecutive_flat_bars"] for s in D10_SYMBOLS):
        _fail("ME_MAX_CONSEC_FLAT_SYM_MISMATCH", "overall != max(by_symbol)")
    if ov_me["max_consecutive_flat_bars"] != max(mep["by_year"][y]["max_consecutive_flat_bars"] for y in YEAR_STRS):
        _fail("ME_MAX_CONSEC_FLAT_YR_MISMATCH", "overall != max(by_year)")
    if ov_me["max_consecutive_flat_bars"] != max(mep["by_fold"][f]["max_consecutive_flat_bars"] for f in FOLD_NAMES):
        _fail("ME_MAX_CONSEC_FLAT_FOLD_MISMATCH", "overall != max(by_fold)")
    if mep["by_fold"]["train_2016_2019"]["max_consecutive_flat_bars"] != max(mep["by_year"][str(y)]["max_consecutive_flat_bars"] for y in range(2016, 2020)):
        _fail("ME_MAX_CONSEC_FLAT_TRAIN_MISMATCH", "train != max(2016..2019)")
    for y in range(2020, 2024):
        if mep["by_fold"][f"val_{y}"]["max_consecutive_flat_bars"] != mep["by_year"][str(y)]["max_consecutive_flat_bars"]:
            _fail("ME_MAX_CONSEC_FLAT_VAL_MISMATCH", f"val_{y}")
    for qk in me_all_qkeys:
        ov_q = ov_me[qk]
        for ax_name, ax_keys in (("by_symbol", D10_SYMBOLS), ("by_year", YEAR_STRS), ("by_fold", FOLD_NAMES)):
            ch_qs = [mep[ax_name][k][qk] for k in ax_keys if mep[ax_name][k][qk]["count"] > 0]
            if sum(c["count"] for c in ch_qs) != ov_q["count"]:
                _fail("ME_QUANTILE_CROSS_AXIS_COUNT_MISMATCH", f"{qk}.{ax_name}")
            if ov_q["count"] > 0:
                if abs(min(float(c["min"]) for c in ch_qs) - float(ov_q["min"])) > 1e-8:
                    _fail("ME_QUANTILE_CROSS_AXIS_MIN_MISMATCH", f"{qk}.{ax_name}")
                if abs(max(float(c["max"]) for c in ch_qs) - float(ov_q["max"])) > 1e-8:
                    _fail("ME_QUANTILE_CROSS_AXIS_MAX_MISMATCH", f"{qk}.{ax_name}")
                wsum = sum(float(c["mean"]) * int(c["count"]) for c in ch_qs)
                tol_w = max(1e-3, 1e-6 * int(ov_q["count"]) * max(1.0, abs(float(ov_q["mean"]))))
                if abs(wsum - float(ov_q["mean"]) * int(ov_q["count"])) > tol_w:
                    _fail("ME_QUANTILE_CROSS_AXIS_MEAN_MISMATCH", f"{qk}.{ax_name}")
                for pk_u in ("p05", "p25", "p50", "p75", "p95"):
                    if not (min(float(c[pk_u]) for c in ch_qs) - 1e-7 <= float(ov_q[pk_u]) <= max(float(c[pk_u]) for c in ch_qs) + 1e-7):
                        _fail("ME_QUANTILE_UNION_BRACKET_BROKEN", f"{qk}.{ax_name}.{pk_u}")
                _assert_union_cdf(ov_q, ch_qs, _Q_GRID_05_95, f"me.{qk}.{ax_name}")
        tr_q = mep["by_fold"]["train_2016_2019"][qk]
        tr_ch = [mep["by_year"][str(y)][qk] for y in range(2016, 2020) if mep["by_year"][str(y)][qk]["count"] > 0]
        if tr_q["count"] != sum(c["count"] for c in tr_ch):
            _fail("ME_QUANTILE_TRAIN_COUNT_MISMATCH", qk)
        if tr_q["count"] > 0:
            if abs(min(float(c["min"]) for c in tr_ch) - float(tr_q["min"])) > 1e-8 or abs(max(float(c["max"]) for c in tr_ch) - float(tr_q["max"])) > 1e-8:
                _fail("ME_QUANTILE_TRAIN_MINMAX_MISMATCH", qk)
            wsum_tr = sum(float(c["mean"]) * int(c["count"]) for c in tr_ch)
            tol_tr = max(1e-3, 1e-6 * int(tr_q["count"]) * max(1.0, abs(float(tr_q["mean"]))))
            if abs(wsum_tr - float(tr_q["mean"]) * int(tr_q["count"])) > tol_tr:
                _fail("ME_QUANTILE_TRAIN_MEAN_MISMATCH", qk)
            for pk_u in ("p05", "p25", "p50", "p75", "p95"):
                if not (min(float(c[pk_u]) for c in tr_ch) - 1e-7 <= float(tr_q[pk_u]) <= max(float(c[pk_u]) for c in tr_ch) + 1e-7):
                    _fail("ME_QUANTILE_TRAIN_BRACKET_BROKEN", f"{qk}.{pk_u}")
            _assert_union_cdf(tr_q, tr_ch, _Q_GRID_05_95, f"me.{qk}.train")
        for y in range(2020, 2024):
            if mep["by_fold"][f"val_{y}"][qk] != mep["by_year"][str(y)][qk]:
                _fail("ME_QUANTILE_VAL_YEAR_MISMATCH", f"{qk}.val_{y}")

    for fld in ("ME_limit_lock", "ME_limit_lock_direction", "ME_bg_dormant", "me_local_quiet_in_active_bg", "conflict_counts"):
        for k, v in ov_me[fld].items():
            ov_c = v["count"]
            if (
                sum(mep["by_symbol"][s][fld].get(k, {}).get("count", 0) for s in D10_SYMBOLS) != ov_c
                or sum(mep["by_year"][y][fld].get(k, {}).get("count", 0) for y in YEAR_STRS) != ov_c
                or sum(mep["by_fold"][f][fld].get(k, {}).get("count", 0) for f in FOLD_NAMES) != ov_c
            ):
                _fail("ME_CROSS_AXIS_SUM_MISMATCH", f"{fld}.{k}")
            # Explicit fold-vs-year parity (blocks same-year contradiction between by_year and by_fold)
            if mep["by_fold"]["train_2016_2019"][fld].get(k, {}).get("count", 0) != sum(
                mep["by_year"][str(y)][fld].get(k, {}).get("count", 0) for y in range(2016, 2020)
            ):
                _fail("ME_TRAIN_FOLD_YEAR_MISMATCH", f"{fld}.{k}")
            for y in range(2020, 2024):
                if mep["by_fold"][f"val_{y}"][fld].get(k, {}).get("count", 0) != mep["by_year"][str(y)][fld].get(k, {}).get("count", 0):
                    _fail("ME_VAL_FOLD_YEAR_MISMATCH", f"{fld}.{k}.val_{y}")
    for k_ct, ov_ct in ov_me["cross_tab_dormant_x_local_quiet"].items():
        if (
            sum(mep["by_symbol"][s]["cross_tab_dormant_x_local_quiet"].get(k_ct, 0) for s in D10_SYMBOLS) != ov_ct
            or sum(mep["by_year"][y]["cross_tab_dormant_x_local_quiet"].get(k_ct, 0) for y in YEAR_STRS) != ov_ct
            or sum(mep["by_fold"][f]["cross_tab_dormant_x_local_quiet"].get(k_ct, 0) for f in FOLD_NAMES) != ov_ct
        ):
            _fail("ME_CROSSTAB_CROSS_AXIS_MISMATCH", k_ct)
        if mep["by_fold"]["train_2016_2019"]["cross_tab_dormant_x_local_quiet"].get(k_ct, 0) != sum(
            mep["by_year"][str(y)]["cross_tab_dormant_x_local_quiet"].get(k_ct, 0) for y in range(2016, 2020)
        ):
            _fail("ME_CROSSTAB_TRAIN_FOLD_YEAR_MISMATCH", k_ct)
        for y in range(2020, 2024):
            if mep["by_fold"][f"val_{y}"]["cross_tab_dormant_x_local_quiet"].get(k_ct, 0) != mep["by_year"][str(y)]["cross_tab_dormant_x_local_quiet"].get(k_ct, 0):
                _fail("ME_CROSSTAB_VAL_FOLD_YEAR_MISMATCH", f"{k_ct}.val_{y}")
    if (
        sum(mep["by_symbol"][s]["me_local_quiet_excluding_bg_dormant_count"] for s in D10_SYMBOLS) != ov_me["me_local_quiet_excluding_bg_dormant_count"]
        or sum(mep["by_year"][y]["me_local_quiet_excluding_bg_dormant_count"] for y in YEAR_STRS) != ov_me["me_local_quiet_excluding_bg_dormant_count"]
        or sum(mep["by_fold"][f]["me_local_quiet_excluding_bg_dormant_count"] for f in FOLD_NAMES) != ov_me["me_local_quiet_excluding_bg_dormant_count"]
    ):
        _fail("ME_EXCL_DORMANT_CROSS_AXIS_MISMATCH", "me_local_quiet_excluding_bg_dormant_count")
    if mep["by_fold"]["train_2016_2019"]["me_local_quiet_excluding_bg_dormant_count"] != sum(
        mep["by_year"][str(y)]["me_local_quiet_excluding_bg_dormant_count"] for y in range(2016, 2020)
    ):
        _fail("ME_EXCL_DORMANT_TRAIN_FOLD_YEAR_MISMATCH", "train_2016_2019")
    for y in range(2020, 2024):
        if mep["by_fold"][f"val_{y}"]["me_local_quiet_excluding_bg_dormant_count"] != mep["by_year"][str(y)]["me_local_quiet_excluding_bg_dormant_count"]:
            _fail("ME_EXCL_DORMANT_VAL_FOLD_YEAR_MISMATCH", f"val_{y}")
    if ov_me["ME_limit_lock"]["CONFIRMED"]["count"] != 0 or mep["state_counts"]["HALT"] != 0:
        _fail("PURE_OHLC_FABRICATED_CONFIRMED_LOCK_OR_HALT", "CONFIRMED lock or HALT must be 0 without exchange feed")
    sc_me = mep["state_counts"]
    expected_sc_me = {
        "DATA_MISSING_EXPECTED_SLOTS": cons["expected_slots_data_missing"],
        "DATA_MISSING_IN_DECISION_BASE": 0,
        "HALT": 0,
        "ME_limit_lock_CONFIRMED": ov_me["ME_limit_lock"]["CONFIRMED"]["count"],
        "ME_limit_lock_SUSPECTED": ov_me["ME_limit_lock"]["SUSPECTED"]["count"],
        "ME_bg_dormant_TRUE": ov_me["ME_bg_dormant"]["TRUE"]["count"],
        "me_local_quiet_in_active_bg_TRUE": ov_me["me_local_quiet_in_active_bg"]["TRUE"]["count"],
    }
    if sc_me != expected_sc_me:
        _fail("ME_STATE_COUNTS_SUMMARY_MISMATCH", str(sc_me))

    # 5f. atr_safe_audit (formula, safe>=raw comparison, lift ratio, synthetic locked-exec boundary, cross-axis & ME bindings)
    atrs = summary["atr_safe_audit"]
    _assert_exact_keys(
        atrs,
        frozenset({
            "atr60_t0_never_replaced", "by_symbol", "by_year", "cost_over_atr14_uses_raw_exclusively",
            "formula", "overall", "synthetic_locked_execution_boundary_checks", "unprotected_vs_protected_comparison",
        }),
        "ATR_TOP_KEYS_MISMATCH",
        "atr_safe_audit",
    )
    if atrs["cost_over_atr14_uses_raw_exclusively"] is not True or atrs["atr60_t0_never_replaced"] is not True:
        _fail("ATR_SAFE_ISOLATION_FLAG_BREACH", "isolation flags must be True")
    if atrs.get("formula") != "F = max(2*tick, 0.25*ATR14_pre_lock); ATR14_safe(t) = max(ATR14_raw(t), F)":
        _fail("ATR_SAFE_FORMULA_MISMATCH", str(atrs.get("formula")))
    uvp = atrs.get("unprotected_vs_protected_comparison", {})
    _assert_exact_keys(uvp, frozenset({"raw_atr14_quantiles", "safe_atr14_quantiles"}), "ATR_UVP_KEYS_MISMATCH", "atr.uvp")
    if uvp.get("raw_atr14_quantiles") != ov_me["atr14_raw_quantiles"]:
        _fail("ATR_SAFE_RAW_COMPARISON_MISMATCH", "raw_atr14_quantiles != me_profile.overall.atr14_raw_quantiles")
    _assert_quantile_dict(
        uvp.get("safe_atr14_quantiles", {}), "atr.safe_quantiles",
        pct_keys=("p05", "p25", "p50", "p75", "p95"),
        min_bound=0.0, exact_count=atrs["overall"]["atr14_safe_valid_bars"],
    )
    if atrs["overall"]["atr14_safe_valid_bars"] > 0 and atrs["overall"]["atr14_safe_valid_bars"] == atrs["overall"]["atr14_raw_valid_bars"]:
        rq_a = uvp["raw_atr14_quantiles"]
        sq_a = uvp["safe_atr14_quantiles"]
        for sk_q in ("min", "p05", "p25", "p50", "p75", "p95", "max", "mean"):
            if float(sq_a[sk_q]) < float(rq_a[sk_q]) - 1e-9:
                _fail("ATR_SAFE_QUANTILE_LT_RAW", f"{sk_q}: safe={sq_a[sk_q]} < raw={rq_a[sk_q]}")
        k_hit_ov = atrs["overall"]["floor_hit_bars"]
        n_val_ov = atrs["overall"]["atr14_safe_valid_bars"]
        per_sym_f_ceil = {
            s: max(2.0 * float(sct[s]["tick"]), 0.25 * float(mep["by_symbol"][s]["atr14_raw_quantiles"]["max"]))
            for s in D10_SYMBOLS
            if mep["by_symbol"][s]["atr14_raw_quantiles"]["count"] > 0
        }
        hit_syms = [s for s in D10_SYMBOLS if is_strict_int(atrs["by_symbol"][s].get("floor_hit_bars")) and atrs["by_symbol"][s]["floor_hit_bars"] > 0]
        f_max_ceil = max((per_sym_f_ceil.get(s, 2.0 * float(sct[s]["tick"])) for s in hit_syms), default=0.0)
        if float(sq_a["max"]) > max(float(rq_a["max"]), f_max_ceil) + 1e-8:
            _fail("ATR_SAFE_MAX_EXCEEDS_CEILING", f"safe.max={sq_a['max']} raw.max={rq_a['max']}")
        if float(rq_a["max"]) >= f_max_ceil and abs(float(sq_a["max"]) - float(rq_a["max"])) > 1e-8:
            _fail("ATR_SAFE_MAX_CHANGED_ABOVE_FLOOR_CEIL", f"safe.max={sq_a['max']} != raw.max={rq_a['max']}")
        for sk_abv in ("min", "p05", "p25", "p50", "p75", "p95"):
            if float(rq_a[sk_abv]) >= f_max_ceil + 1e-9 and abs(float(sq_a[sk_abv]) - float(rq_a[sk_abv])) > 1e-8:
                _fail("ATR_SAFE_QUANTILE_CHANGED_ABOVE_FLOOR_CEIL", f"{sk_abv}: safe={sq_a[sk_abv]} != raw={rq_a[sk_abv]}")
        if k_hit_ov == 0:
            if sq_a != rq_a:
                _fail("ATR_SAFE_DIFFERS_WITH_ZERO_HITS", "floor_hit_bars == 0 but safe != raw")
        else:
            mean_lift = float(sq_a["mean"]) - float(rq_a["mean"])
            max_lift_num = sum(
                float(atrs["by_symbol"][s]["floor_hit_bars"]) * per_sym_f_ceil.get(s, 2.0 * float(sct[s]["tick"]))
                for s in hit_syms
            )
            max_lift = (max_lift_num / float(n_val_ov)) + 1e-5
            min_lift_num = 0.0
            for s in hit_syms:
                tk_h = float(sct[s]["tick"])
                kh_s = int(atrs["by_symbol"][s]["floor_hit_bars"])
                flr_h = atrs["by_symbol"][s]["floor_lift_ratio_safe_over_raw_when_hit"]
                kp_s = int(flr_h["count"])
                kz_s = max(0, kh_s - kp_s)
                min_lift_num += float(kz_s) * 2.0 * tk_h
                if kp_s > 0 and float(flr_h["min"]) > 1.0:
                    min_lift_num += float(kp_s) * 2.0 * tk_h * (1.0 - 1.0 / float(flr_h["min"]))
            min_lift = (min_lift_num / float(n_val_ov)) - 1e-5
            if mean_lift <= 0.0 or mean_lift < min_lift or mean_lift > max_lift:
                _fail("ATR_SAFE_MEAN_LIFT_IMPOSSIBLE", f"lift={mean_lift} not in [{min_lift:.8f}, {max_lift:.8f}]")
            if (float(k_hit_ov) / float(n_val_ov)) < 0.05:
                for q_lo, q_hi in (("min", "p05"), ("p05", "p25"), ("p25", "p50"), ("p50", "p75"), ("p75", "p95"), ("p95", "max")):
                    if float(sq_a[q_lo]) > float(rq_a[q_hi]) + 1e-9:
                        _fail("ATR_SAFE_ORDER_STAT_SHIFT_IMPOSSIBLE", f"safe.{q_lo}={sq_a[q_lo]} > raw.{q_hi}={rq_a[q_hi]}")
    expected_syn_exec = {
        "buy_entry_on_lock_up": evaluate_locked_execution_boundary_synthetic(
            order_direction="BUY", order_role="ENTRY", lock_status="CONFIRMED", lock_direction="LIMIT_LOCK_UP"
        ),
        "sell_exit_on_lock_down": evaluate_locked_execution_boundary_synthetic(
            order_direction="SELL", order_role="PROTECTIVE_EXIT", lock_status="CONFIRMED", lock_direction="LIMIT_LOCK_DOWN"
        ),
        "sell_exit_on_lock_down_at_cutoff": evaluate_locked_execution_boundary_synthetic(
            order_direction="SELL", order_role="PROTECTIVE_EXIT", lock_status="SUSPECTED", lock_direction="LIMIT_LOCK_DOWN", at_horizon_cutoff=True
        ),
        "opposite_sell_on_lock_up": evaluate_locked_execution_boundary_synthetic(
            order_direction="SELL", order_role="ENTRY", lock_status="CONFIRMED", lock_direction="LIMIT_LOCK_UP"
        ),
    }
    if atrs.get("synthetic_locked_execution_boundary_checks") != expected_syn_exec:
        _fail("ATR_SAFE_LOCKED_EXEC_BOUNDARY_BREACH", str(atrs.get("synthetic_locked_execution_boundary_checks")))

    allowed_atr_status_keys = frozenset(
        {
            "RAW_NORMAL", "FLOOR_ACTIVE_HIT", "LOCK_STREAK_RAW_ABOVE_FLOOR",
            "RAW_RESTORED_UNLOCKED", "UNKNOWN_INSUFFICIENT_HISTORY", "UNKNOWN_MISSING_PRE_LOCK_ATR14",
        }
    )

    _atr_scope_keys = frozenset({
        "atr14_raw_valid_bars", "atr14_safe_valid_bars", "floor_hit_bars", "floor_hit_rate",
        "floor_lift_ratio_safe_over_raw_when_hit", "max_consecutive_floor_hit_bars",
        "raw_restored_unlocked_bars", "status_counts", "total_decision_bars",
    })

    def _verify_atr_scope(node: Dict[str, Any], me_node: Dict[str, Any], exp_denom: int, label: str, *, year_boundary_slack: int = 0) -> None:
        _assert_exact_keys(node, _atr_scope_keys, "ATR_SCOPE_KEYS_MISMATCH", label)
        if node["total_decision_bars"] != exp_denom:
            _fail("ATR_SAFE_DENOM_MISMATCH", f"{label}: {node['total_decision_bars']} != {exp_denom}")
        if not set(node["status_counts"].keys()).issubset(allowed_atr_status_keys):
            _fail("ATR_SAFE_STATUS_KEYS_INVALID", f"{label}:{sorted(node['status_counts'].keys())}")
        for ak in ("atr14_raw_valid_bars", "atr14_safe_valid_bars", "floor_hit_bars", "raw_restored_unlocked_bars", "max_consecutive_floor_hit_bars"):
            _assert_nonneg_int(node[ak], f"{label}.{ak}")
        for sk_st, sv_st in node["status_counts"].items():
            _assert_nonneg_int(sv_st, f"{label}.st.{sk_st}")
        if sum(node["status_counts"].values()) != exp_denom:
            _fail("ATR_SAFE_STATUS_SUM_MISMATCH", label)
        if node["floor_hit_bars"] != node["status_counts"].get("FLOOR_ACTIVE_HIT", 0):
            _fail("ATR_SAFE_FLOOR_HIT_MISMATCH", label)
        if node["raw_restored_unlocked_bars"] != node["status_counts"].get("RAW_RESTORED_UNLOCKED", 0):
            _fail("ATR_SAFE_RESTORED_MISMATCH", label)
        _assert_rate(node["floor_hit_bars"], exp_denom, node["floor_hit_rate"], f"{label}.floor_hit_rate")
        flr = node["floor_lift_ratio_safe_over_raw_when_hit"]
        _assert_quantile_dict(
            flr, f"{label}.floor_lift_ratio",
            pct_keys=("p05", "p25", "p50", "p75", "p95"), min_bound=1.0, max_count=node["floor_hit_bars"],
        )
        if flr["count"] > 0 and float(flr["min"]) <= 1.0 + 1e-12:
            _fail("ATR_SAFE_LIFT_RATIO_NOT_STRICTLY_GT_1", f"{label}: min={flr['min']}")
        if "atr14_raw_quantiles" in me_node and "cost_1t_over_atr14_raw_quantiles" in me_node:
            zero_atr14_cnt = me_node["atr14_raw_quantiles"]["count"] - me_node["cost_1t_over_atr14_raw_quantiles"]["count"]
            if (node["floor_hit_bars"] - flr["count"]) > zero_atr14_cnt:
                _fail("ATR_SAFE_ZERO_RAW_HITS_EXCEEDS_ZERO_ATR14", f"{label}: {node['floor_hit_bars'] - flr['count']} > {zero_atr14_cnt}")
        mcf = node["max_consecutive_floor_hit_bars"]
        fh = node["floor_hit_bars"]
        if mcf > fh or (fh > 0 and mcf < 1):
            _fail("ATR_SAFE_MAX_CONSEC_OUT_OF_BOUNDS", f"{label}: max_consec={mcf} floor_hits={fh}")
        if mcf > flr["count"] and "max_consecutive_flat_bars" in me_node:
            min_flat_from_mcf = 13 + int(math.ceil(float(mcf - flr["count"]) / float(flr["count"] + 1)))
            if me_node["max_consecutive_flat_bars"] < min_flat_from_mcf:
                _fail("ATR_SAFE_ZERO_FLOOR_STREAK_CONTRADICTS_MAX_FLAT", f"{label}: flat={me_node['max_consecutive_flat_bars']} < {min_flat_from_mcf} (mcf={mcf}, c_pos={flr['count']})")
        unk_hist = node["status_counts"].get("UNKNOWN_INSUFFICIENT_HISTORY", 0)
        unk_pre = node["status_counts"].get("UNKNOWN_MISSING_PRE_LOCK_ATR14", 0)
        if node["atr14_raw_valid_bars"] + unk_hist != exp_denom:
            _fail("ATR_SAFE_RAW_VALID_SUM_MISMATCH", label)
        if node["atr14_safe_valid_bars"] + unk_hist + unk_pre != exp_denom:
            _fail("ATR_SAFE_VALID_SUM_MISMATCH", label)
        # Cross-module lock-bar parity: ATR lock streak bars == ME_limit_lock (CONFIRMED + SUSPECTED) & unlocked <= lock bars
        atr_lock_cnt = node["status_counts"].get("FLOOR_ACTIVE_HIT", 0) + node["status_counts"].get("LOCK_STREAK_RAW_ABOVE_FLOOR", 0) + unk_pre
        me_lock_cnt = me_node["ME_limit_lock"]["CONFIRMED"]["count"] + me_node["ME_limit_lock"]["SUSPECTED"]["count"]
        if atr_lock_cnt != me_lock_cnt:
            _fail("ATR_VS_ME_LOCK_COUNT_MISMATCH", f"{label}: atr_lock={atr_lock_cnt} != me_lock={me_lock_cnt}")
        if node["raw_restored_unlocked_bars"] > me_lock_cnt:
            _fail("ATR_SAFE_UNLOCKED_EXCEEDS_LOCK_BARS", f"{label}: unlocked={node['raw_restored_unlocked_bars']} > locks={me_lock_cnt}")
        if node["raw_restored_unlocked_bars"] > me_lock_cnt - max(0, mcf - 1) + year_boundary_slack:
            _fail("ATR_SAFE_UNLOCKED_EXCEEDS_STREAK_PIGEONHOLE", f"{label}: unlocked={node['raw_restored_unlocked_bars']} > {me_lock_cnt - max(0, mcf - 1) + year_boundary_slack}")
        if "atr14_raw_quantiles" in me_node and me_node["atr14_raw_quantiles"]["count"] != node["atr14_raw_valid_bars"]:
            _fail("ATR_VS_ME_QUANTILE_COUNT_MISMATCH", label)

    _assert_exact_keys(atrs["by_symbol"], frozenset(D10_SYMBOLS), "ATR_BY_SYMBOL_KEYS_MISMATCH", "atr.by_symbol")
    _assert_exact_keys(atrs["by_year"], frozenset(YEAR_STRS), "ATR_BY_YEAR_KEYS_MISMATCH", "atr.by_year")
    _verify_atr_scope(atrs["overall"], ov_me, n_dec, "atr.overall", year_boundary_slack=0)
    for s in D10_SYMBOLS:
        _verify_atr_scope(atrs["by_symbol"][s], mep["by_symbol"][s], cons["by_symbol"][s], f"atr.sym.{s}", year_boundary_slack=0)
        flr_s = atrs["by_symbol"][s]["floor_lift_ratio_safe_over_raw_when_hit"]
        c1_s_atr = mep["by_symbol"][s]["cost_1t_over_atr14_raw_quantiles"]
        a14_s_atr = mep["by_symbol"][s]["atr14_raw_quantiles"]
        if flr_s["count"] > 0 and c1_s_atr["count"] > 0 and a14_s_atr["count"] > 0:
            ct_a = sct[s]
            c1p_a = (1.0 + float(ct_a["fee_max_ticks"]) * float(ct_a["fee_buffer_mult"])) * float(ct_a["tick"])
            min_pos_a14 = c1p_a / float(c1_s_atr["max"])
            f_max_s = max(2.0 * float(ct_a["tick"]), 0.25 * float(a14_s_atr["max"]))
            if min_pos_a14 > 0.0 and float(flr_s["max"]) > (f_max_s / min_pos_a14) + 1e-3:
                _fail("ATR_SAFE_SYM_LIFT_RATIO_EXCEEDS_MAX_CEIL", f"{s}: {flr_s['max']} > {f_max_s / min_pos_a14:.6f}")
    if atrs["overall"]["atr14_safe_valid_bars"] > 0 and atrs["overall"]["atr14_safe_valid_bars"] == atrs["overall"]["atr14_raw_valid_bars"]:
        sq_a_u = uvp["safe_atr14_quantiles"]
        rem_zero_safe = sum(
            max(
                0,
                (mep["by_symbol"][s_z]["atr14_raw_quantiles"]["count"] - mep["by_symbol"][s_z]["cost_1t_over_atr14_raw_quantiles"]["count"])
                - (atrs["by_symbol"][s_z]["floor_hit_bars"] - atrs["by_symbol"][s_z]["floor_lift_ratio_safe_over_raw_when_hit"]["count"]),
            )
            for s_z in D10_SYMBOLS
        )
        if rem_zero_safe > 0:
            if float(sq_a_u["min"]) > 1e-9:
                _fail("ATR_SAFE_MIN_NONZERO_WITH_REMAINING_ZERO_ATR14", f"safe.min={sq_a_u['min']} rem_zero={rem_zero_safe}")
            if _q_upper_le(sq_a_u, 0.0) < rem_zero_safe:
                _fail("ATR_SAFE_ZERO_COUNT_BELOW_REMAINING_ZEROS", f"ub={_q_upper_le(sq_a_u, 0.0)} < rem_zero={rem_zero_safe}")
        cdf_xs = {0.0}
        for s_x in D10_SYMBOLS:
            a14_sx = mep["by_symbol"][s_x]["atr14_raw_quantiles"]
            if a14_sx["count"] > 0:
                for qk_x in ("min", "p05", "p25", "p50", "p75", "p95", "max"):
                    cdf_xs.add(float(a14_sx[qk_x]))
        for x_th in sorted(cdf_xs):
            n_safe_le_lb = sum(
                max(0, _q_lower_le(mep["by_symbol"][s_x]["atr14_raw_quantiles"], x_th) - atrs["by_symbol"][s_x]["floor_hit_bars"])
                for s_x in D10_SYMBOLS
            )
            if _q_upper_le(sq_a_u, x_th) < n_safe_le_lb:
                _fail("ATR_SAFE_UNION_CDF_EXCEEDS_SHIFTED_UB", f"x={x_th} safe_ub={_q_upper_le(sq_a_u, x_th)} < lb={n_safe_le_lb}")
            n_safe_le_ub = sum(_q_upper_le(mep["by_symbol"][s_x]["atr14_raw_quantiles"], x_th) for s_x in D10_SYMBOLS)
            if _q_lower_le(sq_a_u, x_th) > n_safe_le_ub:
                _fail("ATR_SAFE_UNION_CDF_BELOW_RAW_LB", f"x={x_th} safe_lb={_q_lower_le(sq_a_u, x_th)} > ub={n_safe_le_ub}")
    for y in YEAR_STRS:
        _verify_atr_scope(atrs["by_year"][y], mep["by_year"][y], cons["by_year"][y], f"atr.yr.{y}", year_boundary_slack=1)
    if atrs["overall"]["max_consecutive_floor_hit_bars"] != max(atrs["by_symbol"][s]["max_consecutive_floor_hit_bars"] for s in D10_SYMBOLS):
        _fail("ATR_SAFE_MAX_CONSEC_SYM_MISMATCH", "overall != max(by_symbol)")
    if atrs["overall"]["max_consecutive_floor_hit_bars"] != max(atrs["by_year"][y]["max_consecutive_floor_hit_bars"] for y in YEAR_STRS):
        _fail("ATR_SAFE_MAX_CONSEC_YR_MISMATCH", "overall != max(by_year)")
    ov_lr = atrs["overall"]["floor_lift_ratio_safe_over_raw_when_hit"]
    for ax_n, ax_ks in (("by_symbol", D10_SYMBOLS), ("by_year", YEAR_STRS)):
        ch_lr = [atrs[ax_n][k]["floor_lift_ratio_safe_over_raw_when_hit"] for k in ax_ks if atrs[ax_n][k]["floor_lift_ratio_safe_over_raw_when_hit"]["count"] > 0]
        if sum(c["count"] for c in ch_lr) != ov_lr["count"]:
            _fail("ATR_SAFE_LIFT_RATIO_CROSS_AXIS_COUNT_MISMATCH", ax_n)
        if ov_lr["count"] > 0:
            if abs(min(float(c["min"]) for c in ch_lr) - float(ov_lr["min"])) > 1e-8 or abs(max(float(c["max"]) for c in ch_lr) - float(ov_lr["max"])) > 1e-8:
                _fail("ATR_SAFE_LIFT_RATIO_CROSS_AXIS_MINMAX_MISMATCH", ax_n)
            wsum_lr = sum(float(c["mean"]) * int(c["count"]) for c in ch_lr)
            tol_lr = max(1e-3, 1e-6 * int(ov_lr["count"]) * max(1.0, abs(float(ov_lr["mean"]))))
            if abs(wsum_lr - float(ov_lr["mean"]) * int(ov_lr["count"])) > tol_lr:
                _fail("ATR_SAFE_LIFT_RATIO_CROSS_AXIS_MEAN_MISMATCH", ax_n)
            for pk_lr in ("p05", "p25", "p50", "p75", "p95"):
                if not (min(float(c[pk_lr]) for c in ch_lr) - 1e-7 <= float(ov_lr[pk_lr]) <= max(float(c[pk_lr]) for c in ch_lr) + 1e-7):
                    _fail("ATR_SAFE_LIFT_RATIO_UNION_BRACKET_BROKEN", f"{ax_n}.{pk_lr}")
            _assert_union_cdf(ov_lr, ch_lr, _Q_GRID_05_95, f"atr.lift.{ax_n}")
    for fld in ("total_decision_bars", "atr14_raw_valid_bars", "atr14_safe_valid_bars", "floor_hit_bars", "raw_restored_unlocked_bars"):
        ov_v = atrs["overall"][fld]
        if (
            sum(atrs["by_symbol"][s][fld] for s in D10_SYMBOLS) != ov_v
            or sum(atrs["by_year"][y][fld] for y in YEAR_STRS) != ov_v
        ):
            _fail("ATR_SAFE_CROSS_AXIS_MISMATCH", fld)
    for sk_st, ov_cnt in atrs["overall"]["status_counts"].items():
        if (
            sum(atrs["by_symbol"][s]["status_counts"].get(sk_st, 0) for s in D10_SYMBOLS) != ov_cnt
            or sum(atrs["by_year"][y]["status_counts"].get(sk_st, 0) for y in YEAR_STRS) != ov_cnt
        ):
            _fail("ATR_SAFE_STATUS_CROSS_AXIS_MISMATCH", sk_st)

    # 5g. time_block_summary (5 windows x 2 calendars + sync_30d_compat; strict span, gap runs, tight N_conc, cross-window nesting)
    tbs = summary["time_block_summary"]
    _assert_exact_keys(
        tbs,
        frozenset({"calendar_span_days", "night_attribution_counts", "schemes", "unified_trading_date_first", "unified_trading_date_last", "unified_trading_dates_count"}),
        "TIME_BLOCK_TOP_KEYS_MISMATCH",
        "time_block_summary",
    )
    utd_cnt = _assert_nonneg_int(tbs["unified_trading_dates_count"], "tb.unified_trading_dates_count")
    if not (1 <= utd_cnt <= 2922):
        _fail("TIME_BLOCK_UTD_OUT_OF_RANGE", str(utd_cnt))
    allowed_night_keys = frozenset({"DAYTIME_EXACT_TD", "NIGHT_EVENING_NEXT_TD", "NIGHT_POST_MIDNIGHT_SAME_OR_NEXT_TD"})
    if not set(tbs["night_attribution_counts"].keys()).issubset(allowed_night_keys):
        _fail("TIME_BLOCK_NIGHT_KEYS_INVALID", str(sorted(tbs["night_attribution_counts"].keys())))
    for nk, nv in tbs["night_attribution_counts"].items():
        _assert_nonneg_int(nv, f"tb.night.{nk}")
    if tbs["calendar_span_days"] != 2922 or sum(tbs["night_attribution_counts"].values()) != n_dec:
        _fail("TIME_BLOCK_META_CONSERVATION_MISMATCH", f"span={tbs['calendar_span_days']}")
    if tbs["night_attribution_counts"].get("DAYTIME_EXACT_TD", 0) < cons["by_symbol"]["DCE.lh"]:
        _fail("TIME_BLOCK_DAYTIME_LT_DCE_LH", f"{tbs['night_attribution_counts'].get('DAYTIME_EXACT_TD', 0)} < {cons['by_symbol']['DCE.lh']}")
    try:
        td_first_d = _dt.date.fromisoformat(str(tbs["unified_trading_date_first"]))
        td_last_d = _dt.date.fromisoformat(str(tbs["unified_trading_date_last"]))
    except ValueError as exc:
        _fail("TIME_BLOCK_UNIFIED_TD_ISO_INVALID", str(exc))
    if td_first_d.year != 2016 or td_last_d.year != 2023 or td_first_d > td_last_d or ((td_last_d - td_first_d).days + 1) < utd_cnt:
        _fail("TIME_BLOCK_UNIFIED_TD_RANGE_INVALID", f"{td_first_d}..{td_last_d} vs utd_cnt={utd_cnt}")
    expected_schemes = [f"{cal}_{w}d" for cal in TIME_BLOCK_CALENDARS for w in TIME_BLOCK_WINDOWS] + ["sync_30d_compat"]
    if set(tbs["schemes"].keys()) != set(expected_schemes):
        _fail("TIME_BLOCK_SCHEMES_MISMATCH", str(sorted(tbs["schemes"].keys())))

    _tb_subset_keys = frozenset({
        "bars_total", "block_quality_rates", "block_size_quantiles", "blocks_with_all_10_symbols",
        "common_symbols_per_block_quantiles", "descriptive_concentration", "empty_block_gap_runs",
        "empty_blocks", "incomplete_tail_blocks", "nominal_df_G_minus_1", "non_empty_blocks_G",
        "straddling_blocks", "strict_interior_blocks", "total_blocks_in_span",
    })
    _tb_bqr_keys = frozenset({
        "all_11_ma_ready_bars", "me_any_unknown_bars", "me_bg_dormant_bars",
        "me_limit_lock_suspect_or_conf_bars", "me_local_quiet_bars",
    })

    def _verify_tb_subset(
        sub: Dict[str, Any],
        exp_bars: int,
        ma_node: Dict[str, Any],
        me_node: Dict[str, Any],
        label: str,
        *,
        max_span_blocks: int,
        exact_span_blocks: Optional[int] = None,
        exact_tail_blocks: Optional[int] = None,
        max_symbols_per_block: int = EXPECTED_D10_SYMBOL_COUNT,
        is_interior_span: bool = False,
    ) -> None:
        _assert_exact_keys(sub, _tb_subset_keys, "TIME_BLOCK_SUBSET_KEYS_MISMATCH", label)
        if sub["bars_total"] != exp_bars:
            _fail("TIME_BLOCK_BARS_MISMATCH", f"{label}: {sub['bars_total']} != {exp_bars}")
        g = _assert_nonneg_int(sub["non_empty_blocks_G"], f"{label}.G")
        tot_span = _assert_nonneg_int(sub["total_blocks_in_span"], f"{label}.total_blocks_in_span")
        emp_b = _assert_nonneg_int(sub["empty_blocks"], f"{label}.empty_blocks")
        strict_b = _assert_nonneg_int(sub["strict_interior_blocks"], f"{label}.strict_interior_blocks")
        strad_b = _assert_nonneg_int(sub["straddling_blocks"], f"{label}.straddling_blocks")
        tail_b = _assert_nonneg_int(sub["incomplete_tail_blocks"], f"{label}.incomplete_tail_blocks")
        all10_b = _assert_nonneg_int(sub["blocks_with_all_10_symbols"], f"{label}.blocks_with_all_10_symbols")
        if g > exp_bars:
            _fail("TIME_BLOCK_G_EXCEEDS_BARS", f"{label}: G={g} > bars={exp_bars}")
        if exact_span_blocks is not None and tot_span != exact_span_blocks:
            _fail("TIME_BLOCK_SPAN_NEQ_EXACT_CEILING", f"{label}: {tot_span} != {exact_span_blocks}")
        if tot_span > max_span_blocks:
            _fail("TIME_BLOCK_SPAN_EXCEEDS_CEILING", f"{label}: {tot_span} > {max_span_blocks}")
        if tail_b > 1 or (exact_tail_blocks is not None and tail_b != exact_tail_blocks):
            _fail("TIME_BLOCK_TAIL_INVALID", f"{label}: tail={tail_b} exp={exact_tail_blocks}")
        if sub["nominal_df_G_minus_1"] != max(0, g - 1):
            _fail("TIME_BLOCK_DF_MISMATCH", label)
        if strict_b + strad_b != g:
            _fail("TIME_BLOCK_INTERIOR_STRADDLE_MISMATCH", label)
        if tot_span != g + emp_b:
            _fail("TIME_BLOCK_SPAN_EMPTY_MISMATCH", label)
        bsq = sub["block_size_quantiles"]
        csq = sub["common_symbols_per_block_quantiles"]
        _assert_quantile_dict(bsq, f"{label}.bsq", pct_keys=("p10", "p25", "p50", "p75", "p90"), min_bound=1.0, max_bound=float(exp_bars), exact_count=g)
        _assert_quantile_dict(csq, f"{label}.csq", pct_keys=("p10", "p25", "p50", "p75", "p90"), min_bound=1.0, max_bound=float(max_symbols_per_block), exact_count=g)
        _assert_discrete_quantile_lattice(bsq, 1, _Q_GRID_10_90, f"{label}.bsq")
        _assert_discrete_quantile_lattice(csq, 1, _Q_GRID_10_90, f"{label}.csq")
        if all10_b > g:
            _fail("TIME_BLOCK_ALL10_EXCEEDS_G", f"{label}: {all10_b} > {g}")
        if max_symbols_per_block < EXPECTED_D10_SYMBOL_COUNT and all10_b != 0:
            _fail("TIME_BLOCK_SINGLE_SYM_ALL10_NONZERO", f"{label}: {all10_b}")
        if g > 0:
            if float(csq["max"]) < float(EXPECTED_D10_SYMBOL_COUNT) and all10_b != 0:
                _fail("TIME_BLOCK_ALL10_WITHOUT_MAX10", f"{label}: all10={all10_b} max={csq['max']}")
            if all10_b == g and float(csq["min"]) < float(EXPECTED_D10_SYMBOL_COUNT):
                _fail("TIME_BLOCK_ALL10_EQ_G_MIN_LT_10", f"{label}: min={csq['min']}")
            if max_symbols_per_block == EXPECTED_D10_SYMBOL_COUNT:
                csq_sum = float(csq["mean"]) * float(g)
                if float(all10_b) * 10.0 + float(g - all10_b) * float(csq["min"]) > csq_sum + 1.0:
                    _fail("TIME_BLOCK_ALL10_EXCEEDS_CSQ_MEAN", f"{label}: all10={all10_b} csq_sum={csq_sum:.2f}")
                if float(all10_b) * 10.0 + float(g - all10_b) * min(9.0, float(csq["max"])) < csq_sum - 1.0:
                    _fail("TIME_BLOCK_ALL10_BELOW_CSQ_MEAN", f"{label}: all10={all10_b} csq_sum={csq_sum:.2f}")
                lb_a10_q = _q_lower_ge(csq, 10.0, _Q_GRID_10_90)
                ub_a10_q = _q_upper_ge(csq, 10.0, _Q_GRID_10_90)
                if not (lb_a10_q <= all10_b <= ub_a10_q):
                    _fail("TIME_BLOCK_ALL10_CONTRADICTS_CSQ_QUANTILES", f"{label}: all10={all10_b} not in [{lb_a10_q}, {ub_a10_q}]")
        # empty_block_gap_runs validation (exact integer quantile-sum & endpoint bounds)
        gr = sub["empty_block_gap_runs"]
        if not isinstance(gr, dict) or set(gr.keys()) != {"empty_gap_count", "p50", "p90", "max"}:
            _fail("TIME_BLOCK_GAP_RUNS_KEYS_INVALID", label)
        egc = _assert_nonneg_int(gr["empty_gap_count"], f"{label}.gap_runs.count")
        if emp_b == 0:
            if egc != 0 or _assert_finite_num(gr["p50"], f"{label}.gap.p50") != 0.0 or _assert_finite_num(gr["p90"], f"{label}.gap.p90") != 0.0 or _assert_nonneg_int(gr["max"], f"{label}.gap.max") != 0:
                _fail("TIME_BLOCK_GAP_RUNS_NONZERO_WHEN_NO_EMPTY", f"{label}:{gr}")
        else:
            gm = _assert_nonneg_int(gr["max"], f"{label}.gap.max")
            gp50 = _assert_finite_num(gr["p50"], f"{label}.gap.p50")
            gp90 = _assert_finite_num(gr["p90"], f"{label}.gap.p90")
            max_egc_by_g = max(0, g - 1) if is_interior_span else (g + 1)
            if not (1 <= egc <= min(emp_b, max_egc_by_g) and 1.0 <= gp50 <= gp90 <= float(gm) <= float(emp_b) and egc + gm - 1 <= emp_b and emp_b <= egc * gm):
                _fail("TIME_BLOCK_GAP_RUNS_OUT_OF_BOUNDS", f"{label}: emp={emp_b} g={g} gr={gr}")
            if egc == 1 and (gm != emp_b or abs(gp50 - float(emp_b)) > 1e-9 or abs(gp90 - float(emp_b)) > 1e-9):
                _fail("TIME_BLOCK_GAP_RUNS_SINGLE_GAP_MISMATCH", f"{label}: emp={emp_b} gr={gr}")
            if gm == 1 and (egc != emp_b or abs(gp50 - 1.0) > 1e-9 or abs(gp90 - 1.0) > 1e-9):
                _fail("TIME_BLOCK_GAP_RUNS_MAX1_MISMATCH", f"{label}: emp={emp_b} gr={gr}")
            for pf_g, gval_g, d_nonint in ((0.50, gp50, 2), (0.90, gp90, 10)):
                pos_g = pf_g * float(egc - 1)
                dm_g = 1 if abs(pos_g - round(pos_g)) <= 1e-9 else d_nonint
                if abs(gval_g * float(dm_g) - round(gval_g * float(dm_g))) > 1e-4:
                    _fail("TIME_BLOCK_GAP_RUNS_DISCRETE_LATTICE_BREACH", f"{label}: p={pf_g} val={gval_g} egc={egc} dm={dm_g}")
            c50_g = int(math.ceil(0.5 * (egc - 1)))
            c90_g = int(math.ceil(0.9 * (egc - 1)))
            f50_g = int(math.floor(0.5 * (egc - 1)))
            f90_g = int(math.floor(0.9 * (egc - 1)))
            min_gap_sum = sum(
                gm if k_g == egc - 1 else (int(math.ceil(gp90 - 1e-9)) if k_g >= c90_g else (int(math.ceil(gp50 - 1e-9)) if k_g >= c50_g else 1))
                for k_g in range(egc)
            )
            max_gap_sum = sum(
                gm if k_g == egc - 1 else (int(math.floor(gp50 + 1e-9)) if k_g <= f50_g else (int(math.floor(gp90 + 1e-9)) if k_g <= f90_g else gm))
                for k_g in range(egc)
            )
            if not (min_gap_sum <= emp_b <= max_gap_sum):
                _fail("TIME_BLOCK_GAP_RUNS_QUANTILE_SUM_IMPOSSIBLE", f"{label}: emp={emp_b} not in [{min_gap_sum}, {max_gap_sum}] gr={gr}")
        if g > 0:
            mean_prod = float(bsq["mean"]) * float(g)
            if abs(mean_prod - float(exp_bars)) > 1.0:
                _fail("TIME_BLOCK_MEAN_TIMES_G_MISMATCH", f"{label}: mean*G={mean_prod:.2f} != bars={exp_bars}")
        dc = sub["descriptive_concentration"]
        _assert_exact_keys(dc, frozenset({"N_concentration", "tag", "disclaimer"}), "TIME_BLOCK_DC_KEYS_MISMATCH", label)
        if dc["tag"] != CONCENTRATION_TAG or dc["disclaimer"] != CONCENTRATION_DISCLAIMER:
            _fail("TIME_BLOCK_CONCENTRATION_TAG_MISSING", label)
        if g > 0:
            nc = _assert_finite_num(dc["N_concentration"], f"{label}.N_concentration")
            n_f = float(exp_bars)
            mn_f = float(bsq["min"])
            mx_f = float(bsq["max"])
            if g == 1:
                lo_nc = 1.0
                hi_nc = 1.0
            else:
                lo_i = [mn_f] * g
                hi_i = [mx_f] * g
                lo_i[g - 1] = mx_f
                hi_i[0] = mn_f
                for pf_b, pk_b in _Q_GRID_10_90:
                    qv_b = float(bsq[pk_b])
                    pos_b = pf_b * float(g - 1)
                    f_b = int(math.floor(pos_b))
                    c_b = int(math.ceil(pos_b))
                    for idx_b in range(c_b, g):
                        if qv_b > lo_i[idx_b]:
                            lo_i[idx_b] = qv_b
                    for idx_b in range(0, f_b + 1):
                        if qv_b < hi_i[idx_b]:
                            hi_i[idx_b] = qv_b
                for idx_b in range(g):
                    if hi_i[idx_b] < lo_i[idx_b]:
                        hi_i[idx_b] = lo_i[idx_b]
                sum_lo = sum(lo_i)
                sum_hi = sum(hi_i)
                if sum_lo > n_f + 1e-3 or sum_hi < n_f - 1e-3:
                    _fail("TIME_BLOCK_QUANTILE_BOX_SUM_IMPOSSIBLE", f"{label}: bars={exp_bars} not in [{sum_lo:.2f}, {sum_hi:.2f}]")
                # Exact Karamata convex maximizer of sum(x_i^2) via greedy right-to-left fill on sorted box [lo_i, hi_i]
                rem_x = max(0.0, n_f - sum_lo)
                x_max_b = list(lo_i)
                for idx_b in range(g - 1, -1, -1):
                    add_b = min(rem_x, max(0.0, hi_i[idx_b] - x_max_b[idx_b]))
                    x_max_b[idx_b] += add_b
                    rem_x -= add_b
                    if rem_x <= 1e-9:
                        break
                max_ssq_box = sum(v_b * v_b for v_b in x_max_b)
                # Exact convex minimizer of sum(x_i^2) via water-filling bisection x_i = clamp(lam, lo_i, hi_i)
                a_wf = mn_f
                b_wf = mx_f
                for _ in range(55):
                    mid_wf = 0.5 * (a_wf + b_wf)
                    sm_wf = sum(min(hi_i[idx_b], max(lo_i[idx_b], mid_wf)) for idx_b in range(g))
                    if sm_wf < n_f:
                        a_wf = mid_wf
                    else:
                        b_wf = mid_wf
                lam_wf = 0.5 * (a_wf + b_wf)
                min_ssq_box = sum((min(hi_i[idx_b], max(lo_i[idx_b], lam_wf)) ** 2) for idx_b in range(g))
                lo_nc = max(1.0, (n_f * n_f) / max_ssq_box) if max_ssq_box > 0.0 else 1.0
                hi_nc = min(float(g), (n_f * n_f) / min_ssq_box) if min_ssq_box > 0.0 else float(g)
            if not (lo_nc - 1e-3 <= nc <= hi_nc + 1e-3):
                _fail("TIME_BLOCK_CONCENTRATION_OUT_OF_BOUNDS", f"{label}: {nc} not in [{lo_nc:.6f}, {hi_nc:.6f}]")
        bqr = sub["block_quality_rates"]
        _assert_exact_keys(bqr, _tb_bqr_keys, "TIME_BLOCK_BQR_KEYS_MISMATCH", label)
        exp_me_any_unk = sum(int(v) for k, v in me_node["cross_tab_dormant_x_local_quiet"].items() if "UNKNOWN" in k)
        if (
            bqr["all_11_ma_ready_bars"] != ma_node["all_11_ma"]["ma_value_ready"]["count"]
            or bqr["me_bg_dormant_bars"] != me_node["ME_bg_dormant"]["TRUE"]["count"]
            or bqr["me_local_quiet_bars"] != me_node["me_local_quiet_in_active_bg"]["TRUE"]["count"]
            or bqr["me_limit_lock_suspect_or_conf_bars"] != (me_node["ME_limit_lock"]["CONFIRMED"]["count"] + me_node["ME_limit_lock"]["SUSPECTED"]["count"])
            or bqr["me_any_unknown_bars"] != exp_me_any_unk
        ):
            _fail("TIME_BLOCK_QUALITY_CROSS_MISMATCH", label)

    _tb_scheme_keys = frozenset({
        "by_fold", "by_symbol", "calendar_kind", "overall", "scheme_key",
        "symbol_x_block_non_empty_sum_diagnostic_only", "total_span_days",
        "unified_origin_not_per_symbol_reset", "window_days",
    })
    for sk in expected_schemes:
        sc = tbs["schemes"][sk]
        _assert_exact_keys(sc, _tb_scheme_keys, "TIME_BLOCK_SCHEME_KEYS_MISMATCH", sk)
        if sk == "sync_30d_compat":
            exp_cal, exp_w = "calendar_day", 30
        else:
            exp_cal = "calendar_day" if sk.startswith("calendar_day_") else "trading_day"
            exp_w = int(sk.rsplit("_", 1)[1].rstrip("d"))
        span_days = 2922 if exp_cal == "calendar_day" else utd_cnt
        if (
            sc.get("scheme_key") != sk
            or sc.get("calendar_kind") != exp_cal
            or sc.get("window_days") != exp_w
            or sc.get("total_span_days") != span_days
            or sc.get("unified_origin_not_per_symbol_reset") is not True
        ):
            _fail("TIME_BLOCK_SCHEME_META_MISMATCH", f"{sk}: {sc.get('scheme_key')}/{sc.get('calendar_kind')}/{sc.get('window_days')}/{sc.get('total_span_days')}/{sc.get('unified_origin_not_per_symbol_reset')}")
        exp_ov_span = math.ceil(span_days / exp_w)
        exp_ov_tail = 1 if (span_days % exp_w != 0) else 0
        _assert_exact_keys(sc["by_fold"], frozenset(FOLD_NAMES), "TIME_BLOCK_BY_FOLD_KEYS_MISMATCH", f"{sk}.by_fold")
        _assert_exact_keys(sc["by_symbol"], frozenset(D10_SYMBOLS), "TIME_BLOCK_BY_SYMBOL_KEYS_MISMATCH", f"{sk}.by_symbol")
        ov = sc["overall"]
        _verify_tb_subset(
            ov, n_dec, ma_ov, ov_me, f"tb.{sk}.overall",
            max_span_blocks=exp_ov_span, exact_span_blocks=exp_ov_span, exact_tail_blocks=exp_ov_tail,
        )
        # Exact Gregorian boundary divisibility for calendar_day schemes (0 straddling when cum_days % W == 0!)
        cal_bndry_elig = [1 if (cd % exp_w != 0) else 0 for cd in (1461, 1827, 2192, 2557)] if exp_cal == "calendar_day" else [1, 1, 1, 1]
        max_ov_strad = sum(cal_bndry_elig)
        if ov["straddling_blocks"] > max_ov_strad:
            _fail("TIME_BLOCK_STRADDLE_EXCEEDS_FOLD_BOUNDARIES", f"{sk}: {ov['straddling_blocks']} > {max_ov_strad}")
        for idx_f, f in enumerate(FOLD_NAMES):
            f_days = FOLD_CALENDAR_DAYS[f]
            f_max_span = math.ceil(f_days / exp_w) + (0 if (exp_cal == "calendar_day" and f == "train_2016_2019") else 1)
            f_node = sc["by_fold"][f]
            _verify_tb_subset(
                f_node, cons["by_fold"][f], mac["primary"]["by_fold"][f], mep["by_fold"][f], f"tb.{sk}.fold.{f}",
                max_span_blocks=min(exp_ov_span, f_max_span),
                exact_tail_blocks=(0 if f != "val_2023" else None),
                is_interior_span=True,
            )
            max_f_strad = (cal_bndry_elig[idx_f - 1] if idx_f > 0 else 0) + (cal_bndry_elig[idx_f] if idx_f < len(cal_bndry_elig) else 0)
            if f_node["straddling_blocks"] > max_f_strad:
                _fail("TIME_BLOCK_FOLD_STRADDLE_EXCEEDS_BOUNDARIES", f"{sk}.{f}: {f_node['straddling_blocks']} > {max_f_strad}")
            if f == "val_2023" and f_node["incomplete_tail_blocks"] > exp_ov_tail:
                _fail("TIME_BLOCK_VAL2023_TAIL_EXCEEDS_OVERALL", f"{sk}: {f_node['incomplete_tail_blocks']} > {exp_ov_tail}")
            if f_node["non_empty_blocks_G"] > 0:
                if float(f_node["block_size_quantiles"]["max"]) > float(ov["block_size_quantiles"]["max"]) + 1e-9:
                    _fail("TIME_BLOCK_FOLD_BSQ_MAX_EXCEEDS_OVERALL", f"{sk}.{f}")
                if float(f_node["common_symbols_per_block_quantiles"]["max"]) > float(ov["common_symbols_per_block_quantiles"]["max"]) + 1e-9:
                    _fail("TIME_BLOCK_FOLD_CSQ_MAX_EXCEEDS_OVERALL", f"{sk}.{f}")
                if f_node["straddling_blocks"] == 0:
                    if float(f_node["block_size_quantiles"]["min"]) < float(ov["block_size_quantiles"]["min"]) - 1e-9:
                        _fail("TIME_BLOCK_ZERO_STRADDLE_FOLD_BSQ_MIN_LT_OVERALL", f"{sk}.{f}")
                    if float(f_node["common_symbols_per_block_quantiles"]["min"]) < float(ov["common_symbols_per_block_quantiles"]["min"]) - 1e-9:
                        _fail("TIME_BLOCK_ZERO_STRADDLE_FOLD_CSQ_MIN_LT_OVERALL", f"{sk}.{f}")
                else:
                    if _q_lower_lt(f_node["block_size_quantiles"], float(ov["block_size_quantiles"]["min"]), _Q_GRID_10_90) > f_node["straddling_blocks"]:
                        _fail("TIME_BLOCK_FOLD_BSQ_BELOW_OVERALL_MIN_EXCEEDS_STRADDLE", f"{sk}.{f}")
                    if _q_lower_lt(f_node["common_symbols_per_block_quantiles"], float(ov["common_symbols_per_block_quantiles"]["min"]), _Q_GRID_10_90) > f_node["straddling_blocks"]:
                        _fail("TIME_BLOCK_FOLD_CSQ_BELOW_OVERALL_MIN_EXCEEDS_STRADDLE", f"{sk}.{f}")
        # Adjacent fold-boundary straddle incidence equations (every straddling block spans 2 adjacent folds for W<=30d)
        sv_str = [sc["by_fold"][f]["straddling_blocks"] for f in FOLD_NAMES]
        b0_s = sv_str[0]
        b1_s = sv_str[1] - b0_s
        b2_s = sv_str[2] - b1_s
        b3_s = sv_str[3] - b2_s
        bndry_vec = (b0_s, b1_s, b2_s, b3_s)
        if b3_s != sv_str[4] or sum(bndry_vec) != ov["straddling_blocks"] or any(not (0 <= bndry_vec[k_b] <= cal_bndry_elig[k_b]) for k_b in range(4)):
            _fail("TIME_BLOCK_STRADDLE_NON_ADJACENT_IMPOSSIBLE", f"{sk}: fold_strad={sv_str} bndry={bndry_vec} elig={cal_bndry_elig}")
        fa10_vec = [sc["by_fold"][f]["blocks_with_all_10_symbols"] for f in FOLD_NAMES]
        max_a10_overlap = sum(1 for k_b in range(4) if bndry_vec[k_b] == 1 and fa10_vec[k_b] > 0 and fa10_vec[k_b + 1] > 0)
        if sum(fa10_vec) - ov["blocks_with_all_10_symbols"] > max_a10_overlap:
            _fail("TIME_BLOCK_FOLD_ALL10_OVERLAP_IMPOSSIBLE", f"{sk}: sum={sum(fa10_vec)} ov={ov['blocks_with_all_10_symbols']} cap={max_a10_overlap}")
        unreach_strad_a10 = sum(1 for k_b in range(4) if bndry_vec[k_b] == 1 and fa10_vec[k_b] == 0 and fa10_vec[k_b + 1] == 0)
        if ov["straddling_blocks"] == 0 and ov["non_empty_blocks_G"] > 0:
            fn_pos = [sc["by_fold"][f] for f in FOLD_NAMES if sc["by_fold"][f]["non_empty_blocks_G"] > 0]
            for qk_tb in ("block_size_quantiles", "common_symbols_per_block_quantiles"):
                if abs(min(float(fn[qk_tb]["min"]) for fn in fn_pos) - float(ov[qk_tb]["min"])) > 1e-8 or abs(max(float(fn[qk_tb]["max"]) for fn in fn_pos) - float(ov[qk_tb]["max"])) > 1e-8:
                    _fail("TIME_BLOCK_ZERO_STRADDLE_FOLD_MINMAX_MISMATCH", f"{sk}.{qk_tb}")
                wsum_tb = sum(float(fn[qk_tb]["mean"]) * int(fn["non_empty_blocks_G"]) for fn in fn_pos)
                if abs(wsum_tb - float(ov[qk_tb]["mean"]) * int(ov["non_empty_blocks_G"])) > 1.0:
                    _fail("TIME_BLOCK_ZERO_STRADDLE_FOLD_MEAN_MISMATCH", f"{sk}.{qk_tb}")
                for pk_tb in ("p10", "p25", "p50", "p75", "p90"):
                    if not (min(float(fn[qk_tb][pk_tb]) for fn in fn_pos) - 1e-7 <= float(ov[qk_tb][pk_tb]) <= max(float(fn[qk_tb][pk_tb]) for fn in fn_pos) + 1e-7):
                        _fail("TIME_BLOCK_ZERO_STRADDLE_FOLD_BRACKET_MISMATCH", f"{sk}.{qk_tb}.{pk_tb}")
        # Straddle-aware Union-CDF bounds across ALL 11 schemes (overall vs by_fold on bsq & csq)
        if ov["non_empty_blocks_G"] > 0:
            s_str_ov = ov["straddling_blocks"]
            fn_pos_all = [sc["by_fold"][f] for f in FOLD_NAMES if sc["by_fold"][f]["non_empty_blocks_G"] > 0]
            for f_chk_g in fn_pos_all:
                if f_chk_g["empty_block_gap_runs"]["max"] > ov["empty_block_gap_runs"]["max"]:
                    _fail("TIME_BLOCK_FOLD_GAP_MAX_EXCEEDS_OVERALL", f"{sk}: {f_chk_g['empty_block_gap_runs']['max']} > {ov['empty_block_gap_runs']['max']}")
            for qk_tb in ("block_size_quantiles", "common_symbols_per_block_quantiles"):
                ov_qt = ov[qk_tb]
                pks_tb = ("min", "p10", "p25", "p50", "p75", "p90", "max")
                xs_tb = {float(ov_qt[k]) for k in pks_tb}
                for fn_t in fn_pos_all:
                    for k in pks_tb:
                        xs_tb.add(float(fn_t[qk_tb][k]))
                for x_t in xs_tb:
                    if _q_lower_le(ov_qt, x_t, _Q_GRID_10_90) > sum(_q_upper_le(fn_t[qk_tb], x_t, _Q_GRID_10_90) for fn_t in fn_pos_all):
                        _fail("TIME_BLOCK_FOLD_UNION_CDF_LE_UPPER_BREACH", f"{sk}.{qk_tb} x={x_t}")
                    if sum(max(0, _q_lower_le(fn_t[qk_tb], x_t, _Q_GRID_10_90) - fn_t["straddling_blocks"]) for fn_t in fn_pos_all) > _q_upper_le(ov_qt, x_t, _Q_GRID_10_90):
                        _fail("TIME_BLOCK_FOLD_UNION_CDF_LE_LOWER_BREACH", f"{sk}.{qk_tb} x={x_t}")
                    if sum(max(0, _q_lower_ge(fn_t[qk_tb], x_t, _Q_GRID_10_90) - fn_t["straddling_blocks"]) for fn_t in fn_pos_all) > _q_upper_ge(ov_qt, x_t, _Q_GRID_10_90):
                        _fail("TIME_BLOCK_FOLD_UNION_CDF_GE_LOWER_BREACH", f"{sk}.{qk_tb} x={x_t}")
                    if _q_lower_ge(ov_qt, x_t, _Q_GRID_10_90) > sum(_q_upper_ge(fn_t[qk_tb], x_t, _Q_GRID_10_90) for fn_t in fn_pos_all) + s_str_ov:
                        _fail("TIME_BLOCK_FOLD_UNION_CDF_GE_UPPER_BREACH", f"{sk}.{qk_tb} x={x_t}")
        for s in D10_SYMBOLS:
            s_tb = sc["by_symbol"][s]
            _verify_tb_subset(
                s_tb, cons["by_symbol"][s], mac["primary"]["by_symbol"][s], mep["by_symbol"][s], f"tb.{sk}.sym.{s}",
                max_span_blocks=exp_ov_span, exact_span_blocks=exp_ov_span, max_symbols_per_block=1, is_interior_span=False,
            )
            if s_tb["non_empty_blocks_G"] > ov["non_empty_blocks_G"]:
                _fail("TIME_BLOCK_SYM_G_EXCEEDS_OVERALL", f"{sk}.{s}")
            if s_tb["incomplete_tail_blocks"] > exp_ov_tail:
                _fail("TIME_BLOCK_SYM_TAIL_EXCEEDS_OVERALL", f"{sk}.{s}")
            if s_tb["straddling_blocks"] > ov["straddling_blocks"]:
                _fail("TIME_BLOCK_SYM_STRADDLE_EXCEEDS_OVERALL", f"{sk}.{s}: {s_tb['straddling_blocks']} > {ov['straddling_blocks']}")
            if s_tb["empty_block_gap_runs"]["max"] < ov["empty_block_gap_runs"]["max"]:
                _fail("TIME_BLOCK_SYM_GAP_MAX_BELOW_OVERALL", f"{sk}.{s}: {s_tb['empty_block_gap_runs']['max']} < {ov['empty_block_gap_runs']['max']}")
            excess_s = s_tb["non_empty_blocks_G"] - ov["blocks_with_all_10_symbols"]
            if excess_s == 0 and fa10_vec[0] == 0 and sens16["by_symbol_2016"][s]["decision_bars_2016"] != 0:
                _fail("TIME_BLOCK_SYM_2016_CONTRADICTS_ALL10_INCLUSION", f"{sk}.{s}: G={s_tb['non_empty_blocks_G']}==all10 train_all10=0 bars_2016={sens16['by_symbol_2016'][s]['decision_bars_2016']}")
            if s_tb["straddling_blocks"] > ov["straddling_blocks"] - unreach_strad_a10 + excess_s:
                _fail("TIME_BLOCK_SYM_STRADDLE_EXCEEDS_ALL10_BOUND", f"{sk}.{s}: strad={s_tb['straddling_blocks']} > {ov['straddling_blocks'] - unreach_strad_a10 + excess_s}")
            for a_z in range(len(FOLD_NAMES)):
                if fa10_vec[a_z] != 0:
                    continue
                for b_z in range(a_z, len(FOLD_NAMES)):
                    if fa10_vec[b_z] != 0:
                        break
                    l_run_z = sum(sc["by_fold"][FOLD_NAMES[j_z]]["total_blocks_in_span"] - sc["by_fold"][FOLD_NAMES[j_z]]["straddling_blocks"] for j_z in range(a_z, b_z + 1))
                    i_str_z = sum(bndry_vec[j_z] for j_z in range(a_z, b_z))
                    lb_gmax_z = int(math.ceil(float(max(0, l_run_z - excess_s)) / float(excess_s + i_str_z + 1)))
                    if s_tb["empty_block_gap_runs"]["max"] < lb_gmax_z:
                        _fail("TIME_BLOCK_SYM_GAP_MAX_BELOW_ZERO_ALL10_RUN", f"{sk}.{s} folds[{a_z}..{b_z}]: max={s_tb['empty_block_gap_runs']['max']} < {lb_gmax_z}")
            if s_tb["non_empty_blocks_G"] == ov["non_empty_blocks_G"]:
                if (
                    s_tb["empty_block_gap_runs"] != ov["empty_block_gap_runs"]
                    or s_tb["straddling_blocks"] != ov["straddling_blocks"]
                    or s_tb["strict_interior_blocks"] != ov["strict_interior_blocks"]
                    or s_tb["incomplete_tail_blocks"] != ov["incomplete_tail_blocks"]
                ):
                    _fail("TIME_BLOCK_FULL_SPAN_SYM_SET_EQUALITY_BROKEN", f"{sk}.{s}")
            if s_tb["non_empty_blocks_G"] > 0:
                cap_sym_b = min(float(ov["block_size_quantiles"]["max"]), float(sym_day_cap[s] * exp_w))
                if float(s_tb["block_size_quantiles"]["max"]) > cap_sym_b + 1e-9:
                    _fail("TIME_BLOCK_SYM_BSQ_MAX_EXCEEDS_CAP", f"{sk}.{s}: {s_tb['block_size_quantiles']['max']} > {cap_sym_b}")
        if ov["non_empty_blocks_G"] > 0:
            full_span_syms = [s_f for s_f in D10_SYMBOLS if sc["by_symbol"][s_f]["non_empty_blocks_G"] == ov["non_empty_blocks_G"]]
            if full_span_syms:
                sum_full_bsq_min = sum(float(sc["by_symbol"][s_f]["block_size_quantiles"]["min"]) for s_f in full_span_syms)
                if float(ov["block_size_quantiles"]["min"]) < sum_full_bsq_min - 1e-9:
                    _fail("TIME_BLOCK_OVERALL_BSQ_MIN_BELOW_FULL_SPAN_SUM", f"{sk}: ov.min={ov['block_size_quantiles']['min']} < sum_full={sum_full_bsq_min}")
                if int(round(float(ov["common_symbols_per_block_quantiles"]["min"]))) < len(full_span_syms):
                    _fail("TIME_BLOCK_OVERALL_CSQ_MIN_BELOW_FULL_SPAN_COUNT", f"{sk}: csq.min={ov['common_symbols_per_block_quantiles']['min']} < {len(full_span_syms)}")
            sum_sym_bsq_max = sum(float(sc["by_symbol"][s]["block_size_quantiles"]["max"]) for s in D10_SYMBOLS if sc["by_symbol"][s]["non_empty_blocks_G"] > 0)
            max_fold_bsq_max = max(float(sc["by_fold"][f]["block_size_quantiles"]["max"]) for f in FOLD_NAMES if sc["by_fold"][f]["non_empty_blocks_G"] > 0)
            fold_ov_cap = max_fold_bsq_max if ov["straddling_blocks"] == 0 else (2.0 * max_fold_bsq_max)
            phys_ov_cap = float(max_daily_d10 * exp_w)
            ov_bsq_ceil = min(sum_sym_bsq_max, fold_ov_cap, phys_ov_cap)
            if float(ov["block_size_quantiles"]["max"]) > ov_bsq_ceil + 1e-9:
                _fail("TIME_BLOCK_OVERALL_BSQ_MAX_EXCEEDS_CEILING", f"{sk}: {ov['block_size_quantiles']['max']} > {ov_bsq_ceil}")
            ov_csq_sum = float(ov["common_symbols_per_block_quantiles"]["mean"]) * float(ov["non_empty_blocks_G"])
            fold_csq_sum = sum(float(sc["by_fold"][f]["common_symbols_per_block_quantiles"]["mean"]) * float(sc["by_fold"][f]["non_empty_blocks_G"]) for f in FOLD_NAMES if sc["by_fold"][f]["non_empty_blocks_G"] > 0)
            if not (ov_csq_sum - 1.5 <= fold_csq_sum <= ov_csq_sum + 10.0 * float(ov["straddling_blocks"]) + 1.5):
                _fail("TIME_BLOCK_FOLD_CSQ_SUM_MISMATCH", f"{sk}: fold_sum={fold_csq_sum:.2f} ov_sum={ov_csq_sum:.2f} strad={ov['straddling_blocks']}")
            # Exact N_concentration sum-of-squares fold identity & symbol Cauchy-Schwarz bounds
            ssq_ov = (float(ov["bars_total"]) ** 2) / float(ov["descriptive_concentration"]["N_concentration"])
            ssq_folds = sum(
                (float(sc["by_fold"][f]["bars_total"]) ** 2) / float(sc["by_fold"][f]["descriptive_concentration"]["N_concentration"])
                for f in FOLD_NAMES
                if sc["by_fold"][f]["non_empty_blocks_G"] > 0
            )
            ssq_syms = sum(
                (float(sc["by_symbol"][s]["bars_total"]) ** 2) / float(sc["by_symbol"][s]["descriptive_concentration"]["N_concentration"])
                for s in D10_SYMBOLS
                if sc["by_symbol"][s]["non_empty_blocks_G"] > 0
            )
            tol_ssq = max(10.0, 5e-4 * ssq_ov)
            if ov["straddling_blocks"] == 0:
                if abs(ssq_ov - ssq_folds) > tol_ssq:
                    _fail("TIME_BLOCK_NCONC_ZERO_STRADDLE_FOLD_SSQ_MISMATCH", f"{sk}: ov={ssq_ov:.1f} folds={ssq_folds:.1f}")
            else:
                if not (ssq_folds - tol_ssq <= ssq_ov <= 2.0 * ssq_folds + tol_ssq):
                    _fail("TIME_BLOCK_NCONC_FOLD_SSQ_BOUNDS_BROKEN", f"{sk}: ov={ssq_ov:.1f} folds={ssq_folds:.1f}")
            if not (ssq_syms - tol_ssq <= ssq_ov <= float(EXPECTED_D10_SYMBOL_COUNT) * ssq_syms + tol_ssq):
                _fail("TIME_BLOCK_NCONC_SYMBOL_CAUCHY_SCHWARZ_BROKEN", f"{sk}: ov={ssq_ov:.1f} syms={ssq_syms:.1f}")
        # Cross-fold block conservation: strict interior sums identically; straddling blocks appear in each touched fold (2 adjacent folds for W<=30d)
        if sum(sc["by_fold"][f]["strict_interior_blocks"] for f in FOLD_NAMES) != ov["strict_interior_blocks"]:
            _fail("TIME_BLOCK_FOLD_STRICT_INTERIOR_SUM_MISMATCH", sk)
        if sum(sc["by_fold"][f]["non_empty_blocks_G"] for f in FOLD_NAMES) != ov["non_empty_blocks_G"] + ov["straddling_blocks"]:
            _fail("TIME_BLOCK_FOLD_G_CONSERVATION_MISMATCH", sk)
        if sum(sc["by_fold"][f]["total_blocks_in_span"] for f in FOLD_NAMES) > ov["total_blocks_in_span"] + ov["straddling_blocks"]:
            _fail("TIME_BLOCK_FOLD_SPAN_SUM_EXCEEDS_OVERALL", sk)
        ov_egc_f = ov["empty_block_gap_runs"]["empty_gap_count"]
        ov_gmax_f = ov["empty_block_gap_runs"]["max"]
        sum_fold_egc = sum(sc["by_fold"][f]["empty_block_gap_runs"]["empty_gap_count"] for f in FOLD_NAMES)
        sum_fold_emp = sum(sc["by_fold"][f]["empty_blocks"] for f in FOLD_NAMES)
        max_ext_gaps = 6 - ov["straddling_blocks"]
        if not (max(0, ov_egc_f - max_ext_gaps) <= sum_fold_egc <= ov_egc_f):
            _fail("TIME_BLOCK_FOLD_EMPTY_GAP_COUNT_OUT_OF_BOUNDS", f"{sk}: sum_f={sum_fold_egc} ov={ov_egc_f} ext={max_ext_gaps}")
        if not (max(0, ov["empty_blocks"] - max_ext_gaps * ov_gmax_f) <= sum_fold_emp <= ov["empty_blocks"]):
            _fail("TIME_BLOCK_FOLD_EMPTY_BLOCKS_OUT_OF_BOUNDS", f"{sk}: sum_f={sum_fold_emp} ov={ov['empty_blocks']} ext={max_ext_gaps} gmax={ov_gmax_f}")
        sum_fold_all10 = sum(sc["by_fold"][f]["blocks_with_all_10_symbols"] for f in FOLD_NAMES)
        if not (ov["blocks_with_all_10_symbols"] <= sum_fold_all10 <= ov["blocks_with_all_10_symbols"] + ov["straddling_blocks"]):
            _fail("TIME_BLOCK_FOLD_ALL10_CONSERVATION_MISMATCH", f"{sk}: ov={ov['blocks_with_all_10_symbols']} sum_f={sum_fold_all10}")
        min_sym_g = min(sc["by_symbol"][s]["non_empty_blocks_G"] for s in D10_SYMBOLS)
        if ov["blocks_with_all_10_symbols"] > min_sym_g:
            _fail("TIME_BLOCK_ALL10_EXCEEDS_MIN_SYM_G", f"{sk}: all10={ov['blocks_with_all_10_symbols']} > min_sym_g={min_sym_g}")
        diag_sym = sc["symbol_x_block_non_empty_sum_diagnostic_only"]
        _assert_exact_keys(diag_sym, frozenset({"sum_across_10_symbols", "warning"}), "TIME_BLOCK_DIAG_KEYS_MISMATCH", sk)
        if (
            diag_sym.get("warning") != "DIAGNOSTIC_ONLY_DO_NOT_USE_AS_CROSS_SYMBOL_CLUSTER_DF"
            or diag_sym.get("sum_across_10_symbols") != sum(sc["by_symbol"][s]["non_empty_blocks_G"] for s in D10_SYMBOLS)
        ):
            _fail("TIME_BLOCK_SYM_DIAG_SUM_MISMATCH", sk)
        # Bipartite double-counting identity & all10 sandwich bounds
        if ov["non_empty_blocks_G"] > 0:
            bip_lhs = float(ov["common_symbols_per_block_quantiles"]["mean"]) * float(ov["non_empty_blocks_G"])
            if abs(bip_lhs - float(diag_sym["sum_across_10_symbols"])) > 1.0:
                _fail("TIME_BLOCK_BIPARTITE_SYMBOL_COUNT_MISMATCH", f"{sk}: csq.mean*G={bip_lhs:.2f} != {diag_sym['sum_across_10_symbols']}")
            ov_a10 = ov["blocks_with_all_10_symbols"]
            ov_g = ov["non_empty_blocks_G"]
            csq_min = float(ov["common_symbols_per_block_quantiles"]["min"])
            csq_max = float(ov["common_symbols_per_block_quantiles"]["max"])
            if ov_a10 * 10 + (ov_g - ov_a10) * csq_min > float(diag_sym["sum_across_10_symbols"]) + 1e-6:
                _fail("TIME_BLOCK_ALL10_EXCEEDS_BIPARTITE_SUM", f"{sk}: all10={ov_a10} sum={diag_sym['sum_across_10_symbols']}")
            if ov_a10 * 10 + (ov_g - ov_a10) * min(9.0, csq_max) < float(diag_sym["sum_across_10_symbols"]) - 1e-6:
                _fail("TIME_BLOCK_ALL10_BELOW_BIPARTITE_FLOOR", f"{sk}: all10={ov_a10} sum={diag_sym['sum_across_10_symbols']}")

    # Cross-window exact nesting inequalities for divisor pairs (w1 | w2) across overall, by_fold, by_symbol
    for cal_c in TIME_BLOCK_CALENDARS:
        for w1, w2 in ((3, 30), (5, 10), (5, 20), (5, 30), (10, 20), (10, 30)):
            s1, s2 = tbs["schemes"][f"{cal_c}_{w1}d"], tbs["schemes"][f"{cal_c}_{w2}d"]
            ratio_w = w2 // w1
            pairs_w = (
                [("overall", s1["overall"], s2["overall"])]
                + [(f"fold.{f}", s1["by_fold"][f], s2["by_fold"][f]) for f in FOLD_NAMES]
                + [(f"sym.{s}", s1["by_symbol"][s], s2["by_symbol"][s]) for s in D10_SYMBOLS]
            )
            for plbl, n1, n2 in pairs_w:
                g1, g2 = n1["non_empty_blocks_G"], n2["non_empty_blocks_G"]
                if not (g2 <= g1 <= ratio_w * g2):
                    _fail("TIME_BLOCK_CROSS_WINDOW_NESTING_BROKEN", f"{cal_c} {w1}d vs {w2}d ({plbl}): G({w1}d)={g1} G({w2}d)={g2}")
                if g1 > 0:
                    m1, m2 = float(n1["block_size_quantiles"]["max"]), float(n2["block_size_quantiles"]["max"])
                    if not (m1 - 1e-9 <= m2 <= float(ratio_w) * m1 + 1e-9):
                        _fail("TIME_BLOCK_CROSS_WINDOW_BSQ_MAX_NESTING_BROKEN", f"{cal_c} {w1}d vs {w2}d ({plbl}): {m1} vs {m2}")
                    if float(n2["block_size_quantiles"]["min"]) < float(n1["block_size_quantiles"]["min"]) - 1e-9:
                        _fail("TIME_BLOCK_CROSS_WINDOW_BSQ_MIN_NESTING_BROKEN", f"{cal_c} {w1}d vs {w2}d ({plbl}): {n2['block_size_quantiles']['min']} < {n1['block_size_quantiles']['min']}")
                    if float(n1["common_symbols_per_block_quantiles"]["max"]) > float(n2["common_symbols_per_block_quantiles"]["max"]) + 1e-9:
                        _fail("TIME_BLOCK_CROSS_WINDOW_CSQ_MAX_NESTING_BROKEN", f"{cal_c} {w1}d vs {w2}d ({plbl})")
                    if float(n2["common_symbols_per_block_quantiles"]["min"]) < float(n1["common_symbols_per_block_quantiles"]["min"]) - 1e-9:
                        _fail("TIME_BLOCK_CROSS_WINDOW_CSQ_MIN_NESTING_BROKEN", f"{cal_c} {w1}d vs {w2}d ({plbl}): {n2['common_symbols_per_block_quantiles']['min']} < {n1['common_symbols_per_block_quantiles']['min']}")
                    nc1 = float(n1["descriptive_concentration"]["N_concentration"])
                    nc2 = float(n2["descriptive_concentration"]["N_concentration"])
                    if not (nc2 - 1e-4 <= nc1 <= float(ratio_w) * nc2 + 1e-4):
                        _fail("TIME_BLOCK_CROSS_WINDOW_NCONC_NESTING_BROKEN", f"{cal_c} {w1}d vs {w2}d ({plbl}): {nc1} vs {nc2}")
                if n1["blocks_with_all_10_symbols"] > ratio_w * n2["blocks_with_all_10_symbols"]:
                    _fail("TIME_BLOCK_CROSS_WINDOW_ALL10_NESTING_BROKEN", f"{cal_c} {w1}d vs {w2}d ({plbl})")
                if n1["straddling_blocks"] > n2["straddling_blocks"]:
                    _fail("TIME_BLOCK_CROSS_WINDOW_STRADDLE_NESTING_BROKEN", f"{cal_c} {w1}d vs {w2}d ({plbl})")

    # sync_30d_compat full parity with calendar_day_30d across overall, by_fold, by_symbol
    c30 = tbs["schemes"]["calendar_day_30d"]
    s30 = tbs["schemes"]["sync_30d_compat"]
    if s30["overall"] != c30["overall"] or s30["by_fold"] != c30["by_fold"] or s30["by_symbol"] != c30["by_symbol"]:
        _fail("SYNC_30D_COMPAT_FULL_PARITY_MISMATCH", "sync_30d_compat != calendar_day_30d")
    # Unified trading dates ceiling vs calendar_day_3d empty blocks & zero empty td blocks when data_missing=halt=0
    cal3_emp = tbs["schemes"]["calendar_day_3d"]["overall"]["empty_blocks"]
    max_active_cal_days = ((td_last_d - td_first_d).days + 1) - 3 * max(0, cal3_emp - 2)
    if utd_cnt > max_active_cal_days:
        _fail("TIME_BLOCK_UTD_EXCEEDS_CAL3D_ACTIVE_DAYS", f"utd={utd_cnt} > {max_active_cal_days} (cal3_emp={cal3_emp})")
    if cons["expected_slots_data_missing"] == 0 and cons["expected_slots_halt"] == 0:
        for w_td in TIME_BLOCK_WINDOWS:
            if tbs["schemes"][f"trading_day_{w_td}d"]["overall"]["empty_blocks"] != 0:
                _fail("TIME_BLOCK_TD_EMPTY_BLOCKS_WITH_ZERO_MISSING_HALT", f"td_{w_td}d: empty={tbs['schemes'][f'trading_day_{w_td}d']['overall']['empty_blocks']}")
    # Cross-check train_2016_2019 year subsets against calendar_day_3d non-empty block counts & block-size bounds
    tr_cal3 = tbs["schemes"]["calendar_day_3d"]["by_fold"]["train_2016_2019"]
    if tr_cal3["non_empty_blocks_G"] > 0:
        g_c3_tr = tr_cal3["non_empty_blocks_G"]
        bmin_c3 = int(round(float(tr_cal3["block_size_quantiles"]["min"])))
        bmax_c3 = int(round(float(tr_cal3["block_size_quantiles"]["max"])))
        strad_c3 = tr_cal3["straddling_blocks"]
        train_yrs = ("2016", "2017", "2018", "2019")
        yr_blks_c3: Dict[str, set] = {}
        day_off_c3 = 0
        for y_c3 in train_yrs:
            dy_c3 = yr_cal_days[y_c3]
            yr_blks_c3[y_c3] = set(range(day_off_c3 // 3, (day_off_c3 + dy_c3 - 1) // 3 + 1))
            day_off_c3 += dy_c3
        for mask_y in range(1, 16):
            sub_y = [train_yrs[i_y] for i_y in range(4) if (mask_y >> i_y) & 1]
            cmp_y = [y_c3 for y_c3 in train_yrs if y_c3 not in sub_y]
            u_sub = set().union(*(yr_blks_c3[y_c3] for y_c3 in sub_y))
            u_cmp = set().union(*(yr_blks_c3[y_c3] for y_c3 in cmp_y)) if cmp_y else set()
            sum_sub_y = sum(cons["by_year"][y_c3] for y_c3 in sub_y)
            lb_sub_bars = max(0, g_c3_tr - len(u_cmp) - strad_c3) * bmin_c3
            ub_sub_bars = min(len(u_sub) * bmax_c3, sum(max_daily_d10 * yr_cal_days[y_c3] for y_c3 in sub_y))
            if not (lb_sub_bars <= sum_sub_y <= ub_sub_bars):
                _fail("CONSERVATION_TRAIN_YEAR_SUBSET_IMPOSSIBLE_VS_CAL3D", f"S={sub_y} sum={sum_sub_y} not in [{lb_sub_bars}, {ub_sub_bars}]")
        # Multi-symbol 2016 initial_short_history_loss lower bound (crediting reaching & unreached MA168-proven bars)
        tr_c3_csq_min = int(round(float(tr_cal3["common_symbols_per_block_quantiles"]["min"])))
        if trunc_lt16 == 0 and sens16["by_ma_value"]["MA3"]["primary_first_ready_close_ts"] is not None and tr_c3_csq_min >= len(act_syms_16) and len(act_syms_16) > 0:
            t3_m = int(sens16["by_ma_value"]["MA3"]["primary_first_ready_close_ts"])
            blk1_end_days = (((t3_m - D_START_2016_SHANGHAI_SEC) // (3 * 86400)) + 1) * 3
            reach_init_lbs: List[int] = []
            unr_init_lbs: List[int] = []
            for s_i in act_syms_16:
                pre_max_i = blk1_end_days * sym_day_cap[s_i]
                nr168_i = cons["by_symbol"][s_i] - mac["primary"]["by_symbol"][s_i]["by_ma"]["MA168"]["ma_value_ready"]["count"]
                if zero_dg_bad and int(fq_map["MA120_168"]["count"]) == EXPECTED_MAIN_SEGMENTS_COUNT and pre_max_i < 168 and nr168_i == 167:
                    reach_init_lbs.append(599)
                    unr_init_lbs.append(168)
                else:
                    reach_init_lbs.append(max(0, 599 - pre_max_i))
                    unr_init_lbs.append(max(0, 168 - pre_max_i) if (zero_dg_bad and int(fq_map["MA120_168"]["count"]) == EXPECTED_MAIN_SEGMENTS_COUNT) else 0)
            drop_diffs = sorted((r_i - u_i for r_i, u_i in zip(reach_init_lbs, unr_init_lbs)), reverse=True)
            lb_init_multi = sum(reach_init_lbs) - sum(drop_diffs[:n_zero_seg])
            if loss_attr["initial_short_history_loss"] + loss_attr["gap_reset_loss"] < lb_init_multi:
                _fail("MA_LOSS_INITIAL_BELOW_MULTI_SYM_2016_LB", f"init+gap={loss_attr['initial_short_history_loss'] + loss_attr['gap_reset_loss']} < {lb_init_multi}")
    # Physical daytime, evening, post-midnight, expected_slots & observed_bars spacetime capacities
    sym_td_caps = {sym: min(utd_cnt, 3 * tbs["schemes"]["trading_day_3d"]["by_symbol"][sym]["non_empty_blocks_G"]) for sym in D10_SYMBOLS}
    day_cap_30m = 8 * sum(sym_td_caps.values())
    if tbs["night_attribution_counts"].get("DAYTIME_EXACT_TD", 0) > day_cap_30m:
        _fail("TIME_BLOCK_DAYTIME_EXCEEDS_PHYSICAL_CAPACITY", f"{tbs['night_attribution_counts'].get('DAYTIME_EXACT_TD', 0)} > {day_cap_30m}")
    ev_cap_30m = 0
    pm_cap_30m = 0
    for sym, ncm in NIGHT_CLOSE_MINUTES_D10.items():
        if ncm is not None:
            if int(ncm) < 360:
                ev_cap_30m += 6 * sym_td_caps[sym]
                pm_cap_30m += int(math.ceil(float(ncm) / 30.0)) * sym_td_caps[sym]
            else:
                ev_cap_30m += int(math.ceil(float(int(ncm) - 1260) / 30.0)) * sym_td_caps[sym]
    if tbs["night_attribution_counts"].get("NIGHT_EVENING_NEXT_TD", 0) > ev_cap_30m:
        _fail("TIME_BLOCK_EVENING_EXCEEDS_PHYSICAL_CAPACITY", f"{tbs['night_attribution_counts'].get('NIGHT_EVENING_NEXT_TD', 0)} > {ev_cap_30m}")
    if tbs["night_attribution_counts"].get("NIGHT_POST_MIDNIGHT_SAME_OR_NEXT_TD", 0) > pm_cap_30m:
        _fail("TIME_BLOCK_POST_MIDNIGHT_EXCEEDS_ELIGIBLE_SYMBOLS", f"{tbs['night_attribution_counts'].get('NIGHT_POST_MIDNIGHT_SAME_OR_NEXT_TD', 0)} > {pm_cap_30m}")
    if cons["expected_slots_data_missing"] > max(0, day_cap_30m - tbs["night_attribution_counts"].get("DAYTIME_EXACT_TD", 0)):
        _fail("EXPECTED_SLOTS_DATA_MISSING_EXCEEDS_CAPACITY", f"{cons['expected_slots_data_missing']} > {max(0, day_cap_30m - tbs['night_attribution_counts'].get('DAYTIME_EXACT_TD', 0))}")
    if cons["expected_slots_normal_closure"] > sum(sym_td_caps.values()):
        _fail("EXPECTED_SLOTS_NORMAL_CLOSURE_EXCEEDS_TD_CAP", f"{cons['expected_slots_normal_closure']} > {sum(sym_td_caps.values())}")
    ev_cnt_nc = tbs["night_attribution_counts"].get("NIGHT_EVENING_NEXT_TD", 0)
    pm_cnt_nc = tbs["night_attribution_counts"].get("NIGHT_POST_MIDNIGHT_SAME_OR_NEXT_TD", 0)
    min_night_active_tds = max(
        int(math.ceil(float(ev_cnt_nc) / 6.0)),
        int(math.ceil(float(pm_cnt_nc) / 5.0)),
        int(math.ceil(float(ev_cnt_nc + pm_cnt_nc) / 11.0)),
    )
    max_norm_closure_by_night = max(0, sum(sym_td_caps.values()) - min_night_active_tds)
    if cons["expected_slots_normal_closure"] > max_norm_closure_by_night:
        _fail("EXPECTED_SLOTS_NORMAL_CLOSURE_CONTRADICTS_NIGHT_BARS", f"norm={cons['expected_slots_normal_closure']} > {max_norm_closure_by_night} (min_night_tds={min_night_active_tds})")
    obs_ge2016_total = cons["observed_own_pre_main_ge2016_rows"] + n_dec + cons["observed_post_main_rows"]
    if obs_ge2016_total > EXPECTED_MAIN_SEGMENTS_COUNT * utd_cnt * 20:
        _fail("OBSERVED_BARS_EXCEEDS_SPACETIME_CAP", f"{obs_ge2016_total} > {EXPECTED_MAIN_SEGMENTS_COUNT * utd_cnt * 20}")
    if cons["observed_own_pre_main_lt2016_rows"] > EXPECTED_MAIN_SEGMENTS_COUNT * 732 * 20:
        _fail("OBSERVED_PRE2016_EXCEEDS_SPACETIME_CAP", str(cons["observed_own_pre_main_lt2016_rows"]))
    # Cross-check 2016 symbol ready timestamps' calendar-block occupancy against train_2016_2019 max symbols & all10
    for w_16 in TIME_BLOCK_WINDOWS:
        tr_tb_w = tbs["schemes"][f"calendar_day_{w_16}d"]["by_fold"]["train_2016_2019"]
        blk_syms_16: Dict[int, set] = {}
        for s_16 in D10_SYMBOLS:
            sd_16 = sens16["by_symbol_2016"][s_16]
            for mk_16 in ("MA300", "MA600"):
                for tsk_16 in ("primary_first_ready_close_ts", "sensitivity_first_ready_close_ts"):
                    tsv_16 = sd_16[mk_16][tsk_16]
                    if tsv_16 is not None:
                        bid_16 = ((int(tsv_16) - D_START_2016_SHANGHAI_SEC) // 86400) // w_16
                        blk_syms_16.setdefault(bid_16, set()).add(s_16)
        if blk_syms_16:
            max_proven_syms = max(len(v) for v in blk_syms_16.values())
            if max_proven_syms > int(tr_tb_w["common_symbols_per_block_quantiles"]["max"]):
                _fail("SENS2016_TS_BLOCK_OCCUPANCY_EXCEEDS_TRAIN_CSQ_MAX", f"cal_{w_16}d: proven={max_proven_syms} > train.csq.max={tr_tb_w['common_symbols_per_block_quantiles']['max']}")
            n_proven_all10 = sum(1 for v in blk_syms_16.values() if len(v) == EXPECTED_D10_SYMBOL_COUNT)
            if n_proven_all10 > tr_tb_w["blocks_with_all_10_symbols"]:
                _fail("SENS2016_TS_BLOCK_ALL10_EXCEEDS_TRAIN_ALL10", f"cal_{w_16}d: proven={n_proven_all10} > {tr_tb_w['blocks_with_all_10_symbols']}")

    # 5h. maturity_bounds (pinned horizons/buffer, cross-view reject identities, physical reject upper bounds & step-drop caps, cross-fold)
    mat = summary["maturity_bounds"]
    _assert_exact_keys(
        mat,
        frozenset({"all_horizons", "by_scope", "future_prices_accessed", "physically_isolated_index_only", "primary_horizons", "purge_buffer_bars"}),
        "MATURITY_TOP_KEYS_MISMATCH",
        "maturity_bounds",
    )
    if (
        mat.get("physically_isolated_index_only") is not True
        or mat.get("future_prices_accessed") != 0
        or mat.get("primary_horizons") != list(MATURITY_PRIMARY_HORIZONS)
        or mat.get("purge_buffer_bars") != MATURITY_PURGE_BUFFER_BARS
        or mat.get("all_horizons") != list(MATURITY_ALL_HORIZONS)
    ):
        _fail("MATURITY_ISOLATION_OR_META_BREACH", str({k: mat.get(k) for k in ("physically_isolated_index_only", "future_prices_accessed", "primary_horizons", "purge_buffer_bars", "all_horizons")}))
    if set(mat["by_scope"].keys()) != set(("overall",) + FOLD_NAMES):
        _fail("MATURITY_SCOPE_KEYS_MISMATCH", str(sorted(mat["by_scope"].keys())))
    _mat_entry_keys = frozenset({
        "dom_window_first_rejects", "dom_window_fold_mature", "dom_window_fold_mature_rate",
        "horizon_bars", "same_contract_first_rejects", "same_contract_fold_mature",
        "same_contract_fold_mature_rate", "total_decision_bars",
    })
    pre_2023_folds = frozenset({"train_2016_2019", "val_2020", "val_2021", "val_2022"})
    dw_max_syms_by_fold = {
        f_m: int(round(float(c30["by_fold"][f_m]["common_symbols_per_block_quantiles"]["max"])))
        for f_m in pre_2023_folds
    }
    sc_poss_syms_by_fold = {
        f_m: EXPECTED_D10_SYMBOL_COUNT - sum(
            1
            for s_m in D10_SYMBOLS
            if c30["by_symbol"][s_m]["non_empty_blocks_G"] == c30["overall"]["blocks_with_all_10_symbols"]
            and c30["by_fold"][f_m]["blocks_with_all_10_symbols"] == 0
        )
        for f_m in pre_2023_folds
    }
    for sc_name in ("overall",) + FOLD_NAMES:
        st = mat["by_scope"][sc_name]
        _assert_exact_keys(st, frozenset({"horizons", "total_decision_bars"}), "MATURITY_SCOPE_NODE_KEYS_MISMATCH", sc_name)
        exp_n = n_dec if sc_name == "overall" else cons["by_fold"][sc_name]
        if st["total_decision_bars"] != exp_n:
            _fail("MATURITY_SCOPE_DENOM_MISMATCH", f"{sc_name}: {st['total_decision_bars']} != {exp_n}")
        hs = st["horizons"]
        _assert_exact_keys(hs, frozenset(f"H{h}" for h in MATURITY_PRIMARY_HORIZONS), "MATURITY_HORIZONS_KEYS_MISMATCH", sc_name)
        # Exact H4+4 == H8.main parity for BOTH same_contract and dom_window (mature + all reject buckets)
        for v_key, r_key in (
            ("same_contract_fold_mature", "same_contract_first_rejects"),
            ("dom_window_fold_mature", "dom_window_first_rejects"),
        ):
            if hs["H4"]["buffered_plus4"][v_key] != hs["H8"]["main"][v_key] or hs["H4"]["buffered_plus4"][r_key] != hs["H8"]["main"][r_key]:
                _fail("MATURITY_H4PLUS4_NEQ_H8", f"{sc_name}:{v_key}")
        # Check conservation, non-negativity, rates, horizon_bars, physical reject ceilings, monotonicity & step-drop caps
        ordered_seq: List[Tuple[int, int, int, int, int, int, int, int, int]] = []
        fold_bndry_mult = sum(sc_poss_syms_by_fold.values()) if sc_name == "overall" else (0 if sc_name == "val_2023" else sc_poss_syms_by_fold[sc_name])
        dw_fold_bndry_mult = sum(dw_max_syms_by_fold.values()) if sc_name == "overall" else (0 if sc_name == "val_2023" else dw_max_syms_by_fold[sc_name])
        for h in MATURITY_PRIMARY_HORIZONS:
            _assert_exact_keys(hs[f"H{h}"], frozenset({"main", "buffered_plus4"}), "MATURITY_TAG_KEYS_MISMATCH", f"{sc_name}.H{h}")
            for tag in ("main", "buffered_plus4"):
                ent = hs[f"H{h}"][tag]
                _assert_exact_keys(ent, _mat_entry_keys, "MATURITY_ENTRY_KEYS_MISMATCH", f"{sc_name}.H{h}.{tag}")
                exp_hb = h if tag == "main" else h + MATURITY_PURGE_BUFFER_BARS
                if ent.get("horizon_bars") != exp_hb:
                    _fail("MATURITY_HORIZON_BARS_MISMATCH", f"{sc_name}:H{h}:{tag}: {ent.get('horizon_bars')} != {exp_hb}")
                if ent["total_decision_bars"] != exp_n:
                    _fail("MATURITY_ENTRY_DENOM_MISMATCH", f"{sc_name}:H{h}:{tag}")
                sc_m = _assert_nonneg_int(ent["same_contract_fold_mature"], f"mat.{sc_name}.H{h}.{tag}.sc_m")
                sc_r = ent["same_contract_first_rejects"]
                if set(sc_r.keys()) != set(SAME_CONTRACT_REJECT_REASONS):
                    _fail("MATURITY_SC_REJECT_KEYS_INVALID", f"{sc_name}:H{h}:{tag}")
                for rk, rv in sc_r.items():
                    _assert_nonneg_int(rv, f"mat.{sc_name}.H{h}.{tag}.sc.{rk}")
                if sc_m + sum(sc_r.values()) != exp_n:
                    _fail("MATURITY_SC_CONSERVATION_BROKEN", f"{sc_name}:H{h}:{tag}")
                _assert_rate(sc_m, exp_n, ent["same_contract_fold_mature_rate"], f"mat.{sc_name}.H{h}.{tag}.sc")
                dw_m = _assert_nonneg_int(ent["dom_window_fold_mature"], f"mat.{sc_name}.H{h}.{tag}.dw_m")
                dw_r = ent["dom_window_first_rejects"]
                if set(dw_r.keys()) != set(DOM_WINDOW_REJECT_REASONS):
                    _fail("MATURITY_DW_REJECT_KEYS_INVALID", f"{sc_name}:H{h}:{tag}")
                for rk, rv in dw_r.items():
                    _assert_nonneg_int(rv, f"mat.{sc_name}.H{h}.{tag}.dw.{rk}")
                if dw_m + sum(dw_r.values()) != exp_n:
                    _fail("MATURITY_DW_CONSERVATION_BROKEN", f"{sc_name}:H{h}:{tag}")
                _assert_rate(dw_m, exp_n, ent["dom_window_fold_mature_rate"], f"mat.{sc_name}.H{h}.{tag}.dw")
                if dw_m > sc_m:
                    _fail("MATURITY_DW_EXCEEDS_SC", f"{sc_name}:H{h}:{tag}")
                if cons["observed_post_main_rows"] == 0 and (sc_m != dw_m or dw_r["REJ_MAT_03_ROLLOVER_DOM_END"] != 0):
                    _fail("MATURITY_POST_MAIN_MATURE_WITHOUT_POST_MAIN_ROWS", f"{sc_name}:H{h}:{tag}")
                if sc_name == "overall" and (sc_m - dw_m) > cons["observed_post_main_rows"]:
                    _fail("MATURITY_POST_MAIN_MATURE_EXCEEDS_POST_MAIN_ROWS", f"H{h}:{tag}: {sc_m - dw_m} > {cons['observed_post_main_rows']}")
                # Cross-view reject exact identities & physical ceilings (cutoff <= 10*k, fold_boundary <= fold_bndry_mult*k, seg_ends <= 331*k)
                if dw_r["REJ_MAT_01_DATA_CUTOFF_2024"] != sc_r["REJ_MAT_01_DATA_CUTOFF_2024"] or dw_r["REJ_MAT_02_CONTRACT_END"] != sc_r["REJ_MAT_02_CONTRACT_END"]:
                    _fail("MATURITY_CROSS_VIEW_REJECT_MISMATCH", f"{sc_name}:H{h}:{tag}")
                if sc_r["REJ_MAT_01_DATA_CUTOFF_2024"] > EXPECTED_D10_SYMBOL_COUNT * exp_hb:
                    _fail("MATURITY_2024_CUTOFF_EXCEEDS_10X_HORIZON", f"{sc_name}:H{h}:{tag}: {sc_r['REJ_MAT_01_DATA_CUTOFF_2024']} > {10 * exp_hb}")
                if sc_r["REJ_MAT_03_FOLD_BOUNDARY"] > fold_bndry_mult * exp_hb:
                    _fail("MATURITY_FOLD_BOUNDARY_EXCEEDS_CEILING", f"{sc_name}:H{h}:{tag}: {sc_r['REJ_MAT_03_FOLD_BOUNDARY']} > {fold_bndry_mult * exp_hb}")
                if dw_r["REJ_MAT_04_FOLD_BOUNDARY"] > dw_fold_bndry_mult * exp_hb:
                    _fail("MATURITY_DW_FOLD_BOUNDARY_EXCEEDS_CEILING", f"{sc_name}:H{h}:{tag}: {dw_r['REJ_MAT_04_FOLD_BOUNDARY']} > {dw_fold_bndry_mult * exp_hb}")
                if sc_r["REJ_MAT_01_DATA_CUTOFF_2024"] + sc_r["REJ_MAT_02_CONTRACT_END"] > EXPECTED_MAIN_SEGMENTS_COUNT * exp_hb:
                    _fail("MATURITY_SC_CONTRACT_ENDS_EXCEEDS_331X_HORIZON", f"{sc_name}:H{h}:{tag}")
                if dw_r["REJ_MAT_01_DATA_CUTOFF_2024"] + dw_r["REJ_MAT_02_CONTRACT_END"] + dw_r["REJ_MAT_03_ROLLOVER_DOM_END"] > EXPECTED_MAIN_SEGMENTS_COUNT * exp_hb:
                    _fail("MATURITY_DW_SEG_ENDS_EXCEEDS_331X_HORIZON", f"{sc_name}:H{h}:{tag}")
                if dw_r["REJ_MAT_04_FOLD_BOUNDARY"] > sc_r["REJ_MAT_03_FOLD_BOUNDARY"]:
                    _fail("MATURITY_DW_FOLD_REJECT_EXCEEDS_SC", f"{sc_name}:H{h}:{tag}")
                if sc_name in pre_2023_folds and (sc_r["REJ_MAT_01_DATA_CUTOFF_2024"] != 0 or dw_r["REJ_MAT_01_DATA_CUTOFF_2024"] != 0):
                    _fail("MATURITY_IMPOSSIBLE_2024_CUTOFF_IN_PRE2023_FOLD", f"{sc_name}:H{h}:{tag}")
                if sc_name == "val_2023" and (sc_r["REJ_MAT_03_FOLD_BOUNDARY"] != 0 or dw_r["REJ_MAT_04_FOLD_BOUNDARY"] != 0):
                    _fail("MATURITY_VAL2023_NONZERO_FOLD_BOUNDARY", f"{sc_name}:H{h}:{tag}")
                # Physical reject lower bounds (blocks forged 100% maturity / 0 rejects across cutoff, fold boundaries, & 331 segment ends)
                if sc_name == "val_2023":
                    if (sc_r["REJ_MAT_01_DATA_CUTOFF_2024"] + sc_r["REJ_MAT_02_CONTRACT_END"]) < EXPECTED_D10_SYMBOL_COUNT * exp_hb:
                        _fail("MATURITY_VAL2023_REJECTS_BELOW_10X_HORIZON", f"H{h}:{tag}: {sc_r}")
                elif sc_name in pre_2023_folds:
                    min_syms_fold = int(c30["by_fold"][sc_name]["common_symbols_per_block_quantiles"]["min"])
                    if sum(sc_r.values()) < min_syms_fold * exp_hb:
                        _fail("MATURITY_FOLD_REJECTS_BELOW_BOUNDARY_LB", f"{sc_name}:H{h}:{tag}: {sum(sc_r.values())} < {min_syms_fold * exp_hb}")
                elif sc_name == "overall":
                    if sum(dw_r.values()) < EXPECTED_MAIN_SEGMENTS_COUNT * min(4, exp_hb):
                        _fail("MATURITY_OVERALL_DW_REJECTS_BELOW_SEGMENTS_LB", f"H{h}:{tag}: {sum(dw_r.values())}")
                r1_v = sc_r["REJ_MAT_01_DATA_CUTOFF_2024"]
                r2_v = sc_r["REJ_MAT_02_CONTRACT_END"]
                r12_v = r1_v + r2_v
                r123_v = r12_v + dw_r["REJ_MAT_03_ROLLOVER_DOM_END"]
                dw_fb_v = dw_r["REJ_MAT_04_FOLD_BOUNDARY"]
                slost_r12_v = (sc_r["REJ_MAT_03_FOLD_BOUNDARY"] - dw_fb_v) + r12_v
                ordered_seq.append((exp_hb, sc_m, dw_m, r1_v, r2_v, r12_v, r123_v, slost_r12_v, dw_fb_v))
            # Buffered (+4) MUST be <= main for both same_contract and dom_window!
            m_ent = hs[f"H{h}"]["main"]
            b_ent = hs[f"H{h}"]["buffered_plus4"]
            if b_ent["same_contract_fold_mature"] > m_ent["same_contract_fold_mature"] or b_ent["dom_window_fold_mature"] > m_ent["dom_window_fold_mature"]:
                _fail("MATURITY_BUFFERED_EXCEEDS_MAIN", f"{sc_name}:H{h}")
        d_sc_4 = sum(hs["H4"]["main"]["dom_window_first_rejects"].values())
        for idx_o in range(1, len(ordered_seq)):
            k1, sc1, dw1, r1_1, r2_1, r12_1, r123_1, sl1, fb1 = ordered_seq[idx_o - 1]
            k2, sc2, dw2, r1_2, r2_2, r12_2, r123_2, sl2, fb2 = ordered_seq[idx_o]
            if sc2 > sc1 or dw2 > dw1:
                _fail("MATURITY_NON_MONOTONIC", f"{sc_name}:idx={idx_o}")
            if r1_2 < r1_1 or r2_2 < r2_1 or r12_2 < r12_1 or r123_2 < r123_1 or fb2 < fb1:
                _fail("MATURITY_REJECT_NON_MONOTONIC", f"{sc_name}:idx={idx_o}")
            if sl2 < sl1:
                _fail("MATURITY_SLOST_PLUS_R12_NON_MONOTONIC", f"{sc_name}:{k1}->{k2}: {sl2} < {sl1}")
            if k2 > k1:
                max_drop = min((k2 - k1) * (EXPECTED_MAIN_SEGMENTS_COUNT + fold_bndry_mult), ((k2 - k1) // 4) * d_sc_4)
                if (sc1 - sc2) > max_drop or (dw1 - dw2) > max_drop:
                    _fail("MATURITY_STEP_DROP_EXCEEDS_PHYSICAL_CAP", f"{sc_name}:{k1}->{k2} drop=({sc1-sc2},{dw1-dw2}) > {max_drop}")
                if (fb2 - fb1) > dw_fold_bndry_mult * (k2 - k1):
                    _fail("MATURITY_DW_FOLD_BOUNDARY_STEP_JUMP_EXCEEDED", f"{sc_name}:{k1}->{k2}: {fb2-fb1} > {dw_fold_bndry_mult * (k2 - k1)}")
                if (r1_2 - r1_1) > EXPECTED_D10_SYMBOL_COUNT * (k2 - k1):
                    _fail("MATURITY_CUTOFF_STEP_JUMP_EXCEEDED", f"{sc_name}:{k1}->{k2}: {r1_2-r1_1} > {EXPECTED_D10_SYMBOL_COUNT * (k2 - k1)}")
        # Exact universal concavity of dom_window rejects D(k) & bounded-defect convexity of r1+r2 across (0, 4, 8, 12, 16, 20, 32, 36)
        dw_pts: List[Tuple[int, int, int]] = [(0, 0, 0)]
        for k_h, _, dw_m_h, _, _, r12_h, _, _, _ in ordered_seq:
            if k_h != dw_pts[-1][0]:
                dw_pts.append((k_h, exp_n - dw_m_h, r12_h))
        for idx_c in range(1, len(dw_pts) - 1):
            k0, d0, _ = dw_pts[idx_c - 1]
            k1, d1, _ = dw_pts[idx_c]
            k2, d2, _ = dw_pts[idx_c + 1]
            if (d1 - d0) * (k2 - k1) < (d2 - d1) * (k1 - k0):
                _fail("MATURITY_DOM_WINDOW_CONCAVITY_BREACH", f"{sc_name}: ({k0},{d0})->({k1},{d1})->({k2},{d2})")
        d4_mat = dw_pts[1][1]
        for i_r in range(len(dw_pts) - 1):
            ka, _, ra = dw_pts[i_r]
            kb, _, rb = dw_pts[i_r + 1]
            for j_r in range(i_r + 1, len(dw_pts) - 1):
                kc, dc, rc = dw_pts[j_r]
                kd, dd, rd = dw_pts[j_r + 1]
                short_ub = ((kd - kc) * d4_mat - 4 * (dd - dc)) // min(4, kd - kc)
                if (rb - ra) * (kd - kc) - (rd - rc) * (kb - ka) > max(0, short_ub) * (kb - ka) * (kd - kc):
                    _fail("MATURITY_R12_CONVEXITY_BREACH", f"{sc_name}: [{ka},{kb}] vs [{kc},{kd}] short_ub={short_ub}")

    # Cross-fold sum == overall for ALL horizons x tags x views x reject buckets
    ov_hs = mat["by_scope"]["overall"]["horizons"]
    for h in MATURITY_PRIMARY_HORIZONS:
        hk = f"H{h}"
        for tag in ("main", "buffered_plus4"):
            for m_key in ("same_contract_fold_mature", "dom_window_fold_mature"):
                if sum(mat["by_scope"][f]["horizons"][hk][tag][m_key] for f in FOLD_NAMES) != ov_hs[hk][tag][m_key]:
                    _fail("MATURITY_CROSS_FOLD_SUM_MISMATCH", f"{hk}.{tag}.{m_key}")
            for r_key, r_list in (("same_contract_first_rejects", SAME_CONTRACT_REJECT_REASONS), ("dom_window_first_rejects", DOM_WINDOW_REJECT_REASONS)):
                for rk in r_list:
                    if sum(mat["by_scope"][f]["horizons"][hk][tag][r_key][rk] for f in FOLD_NAMES) != ov_hs[hk][tag][r_key][rk]:
                        _fail("MATURITY_CROSS_FOLD_REJECT_SUM_MISMATCH", f"{hk}.{tag}.{r_key}.{rk}")

    # 5i. Private 10-table metadata bindings + conservation_summary exact cross-checks!
    pb_sum = summary["private_table_bindings"]
    pb_aud = audit["private_output_commitments"]["tables"]
    if set(pb_sum.keys()) != set(PRIVATE_PARQUET_TABLES) or pb_sum != pb_aud:
        _fail("PRIVATE_TABLE_BINDINGS_MISMATCH", "summary vs audit table bindings differ or incomplete")
    expected_rows_map = {
        "expected_slots": cons["expected_slots_rows"],
        "observed_bars": cons["observed_bars_rows"],
        "decision_base": n_dec,
        "contract_segments": EXPECTED_MAIN_SEGMENTS_COUNT,
        "ma_availability": n_dec,
        "relay_events": rel_sum["total_relay_events"],
        "me_raw_metrics": n_dec,
        "me_state_evidence": n_dec,
        "time_block_skeleton": n_dec,
        "maturity_index": n_dec,
    }
    expected_cons_map = {
        "expected_slots": {
            "total": cons["expected_slots_rows"],
            "observed": cons["expected_slots_observed"],
            "data_missing": cons["expected_slots_data_missing"],
            "halt": cons["expected_slots_halt"],
            "normal_closure": cons["expected_slots_normal_closure"],
        },
        "observed_bars": {
            "total": cons["observed_bars_rows"],
            "own_pre_main": cons["observed_own_pre_main_rows"],
            "own_pre_main_lt2016": cons["observed_own_pre_main_lt2016_rows"],
            "own_pre_main_ge2016": cons["observed_own_pre_main_ge2016_rows"],
            "active_main": n_dec,
            "post_main": cons["observed_post_main_rows"],
            "bad": cons["observed_bad_rows"],
        },
        "decision_base": {
            "total": n_dec,
            "unique_keys": cons["decision_base_unique_keys"],
            "duplicates": cons["decision_base_duplicate_keys"],
        },
        "contract_segments": {
            "segments": EXPECTED_MAIN_SEGMENTS_COUNT,
            "sum_decision_30m": n_dec,
            "sum_active_60m": EXPECTED_60M_ACTIVE_BARS,
        },
        "ma_availability": {
            "rows": n_dec,
            "all_11_value_ready": ma_ov["all_11_ma"]["ma_value_ready"]["count"],
        },
        "relay_events": {
            "total_events": rel_sum["total_relay_events"],
            "segment_entries": EXPECTED_MAIN_SEGMENTS_COUNT,
        },
        "me_raw_metrics": {
            "rows": n_dec,
            "atr14_safe_floor_hits": atrs["overall"]["floor_hit_bars"],
        },
        "me_state_evidence": {
            "rows": n_dec,
            "me_pullback_quiet_deferred": mep["me_pullback_quiet_deferred_count"],
            "me_pullback_quiet_non_deferred": mep["me_pullback_quiet_non_deferred_count"],
        },
        "time_block_skeleton": {
            "rows": n_dec,
            "unified_trading_dates": utd_cnt,
        },
        "maturity_index": {
            "rows": n_dec,
            "future_prices_accessed": 0,
        },
    }
    total_private_parquet_bytes = 0
    seen_private_table_hashes: List[str] = []
    _priv_meta_keys = frozenset({
        "canonical_sha256", "canonicalization_version", "column_count", "columns",
        "conservation_summary", "dtypes", "duplicate_count", "null_counts",
        "physical_file_bytes", "physical_file_sha256", "primary_key",
        "relative_private_path", "row_count", "schema_version", "table_name", "unique_key_count",
    })
    for tname in PRIVATE_PARQUET_TABLES:
        tm = pb_sum[tname]
        _assert_exact_keys(tm, _priv_meta_keys, "PRIVATE_TABLE_META_KEYS_MISMATCH", tname)
        if tm.get("table_name") != tname or tm.get("relative_private_path") != f"private_local/tables/{tname}.parquet":
            _fail("PRIVATE_TABLE_PATH_MISMATCH", tname)
        if tm.get("canonicalization_version") != "D13_CANON_PARQUET_LOGICAL_V1":
            _fail("PRIVATE_TABLE_CANON_VER_MISMATCH", tname)
        pin_sch = PRIVATE_TABLE_SCHEMAS[tname]
        cols = tm.get("columns")
        dtypes = tm.get("dtypes")
        pk_cols = tm.get("primary_key")
        if tm.get("schema_version") != pin_sch["schema_version"]:
            _fail("PRIVATE_TABLE_SCHEMA_VERSION_MISMATCH", f"{tname}: {tm.get('schema_version')} != {pin_sch['schema_version']}")
        if cols != list(pin_sch["columns"]) or tm["column_count"] != len(pin_sch["columns"]):
            _fail("PRIVATE_TABLE_COLUMNS_SCHEMA_MISMATCH", tname)
        if dtypes != list(pin_sch["dtypes"]):
            _fail("PRIVATE_TABLE_DTYPES_SCHEMA_MISMATCH", tname)
        if pk_cols != list(pin_sch["primary_key"]):
            _fail("PRIVATE_TABLE_PK_SCHEMA_MISMATCH", tname)
        nc_map = tm.get("null_counts")
        if not isinstance(nc_map, dict) or set(nc_map.keys()) != set(cols):
            _fail("PRIVATE_TABLE_NULL_COUNTS_KEYS_MISMATCH", tname)
        for col_n, nc_v in nc_map.items():
            nc_i = _assert_nonneg_int(nc_v, f"table.{tname}.null.{col_n}")
            if nc_i > expected_rows_map[tname]:
                _fail("PRIVATE_TABLE_NULL_EXCEEDS_ROWS", f"{tname}.{col_n}")
            if col_n in pk_cols and nc_i != 0:
                _fail("PRIVATE_TABLE_PK_HAS_NULLS", f"{tname}.{col_n}")
        pfb = _assert_nonneg_int(tm.get("physical_file_bytes"), f"table.{tname}.bytes")
        min_parquet_bytes = 64 + sum(len(c) for c in cols)
        if pfb < min_parquet_bytes:
            _fail("PRIVATE_TABLE_BELOW_PARQUET_MIN_BYTES", f"{tname}: {pfb} < {min_parquet_bytes}")
        total_private_parquet_bytes += pfb
        if tm["row_count"] != expected_rows_map[tname] or tm["unique_key_count"] != tm["row_count"] or tm["duplicate_count"] != 0:
            _fail("PRIVATE_TABLE_ROW_OR_KEY_MISMATCH", f"{tname}: {tm['row_count']} vs {expected_rows_map[tname]}")
        if tm["conservation_summary"] != expected_cons_map[tname]:
            _fail("PRIVATE_TABLE_CONSERVATION_SUMMARY_MISMATCH", f"{tname}: {tm['conservation_summary']} != {expected_cons_map[tname]}")
        c_sha_t = _assert_sha256_hex(tm.get("canonical_sha256"), f"table.{tname}.canonical_sha256")
        p_sha_t = _assert_sha256_hex(tm.get("physical_file_sha256"), f"table.{tname}.physical_file_sha256")
        if c_sha_t == p_sha_t:
            _fail("PRIVATE_TABLE_CANON_EQ_PHYSICAL_SHA", tname)
        seen_private_table_hashes.extend([c_sha_t, p_sha_t])
        # Exact non-nullable & complement null_counts bindings across all 10 tables
        if tname in ("decision_base", "observed_bars", "contract_segments", "ma_availability", "relay_events", "time_block_skeleton", "maturity_index"):
            if any(nc_map[c] != 0 for c in cols):
                _fail("PRIVATE_TABLE_UNEXPECTED_NULLS", f"{tname}:{[c for c in cols if nc_map[c] != 0]}")
        elif tname == "expected_slots":
            exp_es_null = cons["expected_slots_normal_closure"] + cons["expected_slots_data_missing"] + cons["expected_slots_halt"]
            for c in cols:
                exp_v_es = exp_es_null if c in ("open_ts", "close_ts") else 0
                if nc_map[c] != exp_v_es:
                    _fail("PRIVATE_TABLE_EXPECTED_SLOTS_NULL_MISMATCH", f"{c}: {nc_map[c]} != {exp_v_es}")
        elif tname == "me_state_evidence":
            exp_raw_num_null = n_dec - ov_me["median_range_ratio_quantiles"]["count"]
            for c in cols:
                exp_v_ms = exp_raw_num_null if c == "me_local_quiet_raw_numeric" else 0
                if nc_map[c] != exp_v_ms:
                    _fail("PRIVATE_TABLE_ME_STATE_NULL_MISMATCH", f"{c}: {nc_map[c]} != {exp_v_ms}")
        elif tname == "me_raw_metrics":
            lk_ov_c = ov_me["ME_limit_lock"]["CONFIRMED"]["count"] + ov_me["ME_limit_lock"]["SUSPECTED"]["count"]
            n_loc_null = n_dec - ov_me["me_local_quantiles"]["count"]
            n_bg_null = n_dec - ov_me["me_bg_quantiles"]["count"]
            exact_mr_nulls = {
                "atr14_raw": n_dec - atrs["overall"]["atr14_raw_valid_bars"],
                "atr14_safe": n_dec - atrs["overall"]["atr14_safe_valid_bars"],
                "atr60_raw": n_dec - ov_me["atr60_raw_quantiles"]["count"],
                "cost_1t_over_atr14_raw": n_dec - ov_me["cost_1t_over_atr14_raw_quantiles"]["count"],
                "cost_2t_over_atr14_raw": n_dec - ov_me["cost_2t_over_atr14_raw_quantiles"]["count"],
                "me_local": n_loc_null,
                "median_range_local_ticks": n_loc_null,
                "local_lock_suspect_ratio": n_loc_null,
                "me_bg": n_bg_null,
                "me_local_over_bg": n_bg_null,
                "median_range_bg_ticks": n_bg_null,
                "bg_r0_ratio": n_bg_null,
                "bg_r1_ratio": n_bg_null,
                "bg_r2_ratio": n_bg_null,
                "bg_r_ge2_ratio": n_bg_null,
                "bg_r0_to_2_ratio": n_bg_null,
                "bg_net_disp_ticks": n_bg_null,
                "bg_lock_suspect_ratio": n_bg_null,
                "bg_net_disp_atr60": n_dec - ov_me["bg_net_disp_atr60_quantiles"]["count"],
                "median_range_ratio": n_dec - ov_me["median_range_ratio_quantiles"]["count"],
                "atr14_pre_lock_ref": n_dec - lk_ov_c,
                "atr14_safe_floor_f": n_dec - lk_ov_c,
            }
            for c in cols:
                if c == "tr_raw":
                    ma3_cnt = ma_ov["by_ma"]["MA3"]["ma_value_ready"]["count"]
                    ma5_cnt = ma_ov["by_ma"]["MA5"]["ma_value_ready"]["count"]
                    ma3_non_ready = n_dec - ma3_cnt
                    d_ov_4 = sum(ov_hs["H4"]["main"]["dom_window_first_rejects"].values())
                    d_ov_8 = sum(ov_hs["H8"]["main"]["dom_window_first_rejects"].values())
                    tr_null_ub = min(EXPECTED_MAIN_SEGMENTS_COUNT + dg_cnt, ((ma3_non_ready + dg_cnt) // 2) if (d_ov_8 == 2 * d_ov_4 and cons["observed_bad_rows"] == 0) else ma3_non_ready)
                    tr_null_lb = max(dg_cnt, ma3_non_ready - ((ma3_cnt - ma5_cnt) // 2)) if (d_ov_8 == 2 * d_ov_4 and dg_cnt == 0 and cons["observed_bad_rows"] == 0) else dg_cnt
                    if not (tr_null_lb <= nc_map[c] <= tr_null_ub):
                        _fail("PRIVATE_TABLE_TR_RAW_NULL_IMPOSSIBLE", f"{nc_map[c]} not in [{tr_null_lb}, {tr_null_ub}]")
                elif c in exact_mr_nulls:
                    if nc_map[c] != exact_mr_nulls[c]:
                        _fail("PRIVATE_TABLE_ME_RAW_NULL_MISMATCH", f"{c}: {nc_map[c]} != {exact_mr_nulls[c]}")
                else:
                    if nc_map[c] != 0:
                        _fail("PRIVATE_TABLE_ME_RAW_NONNULL_COL_HAS_NULLS", f"{c}: {nc_map[c]}")

    # 6. Verify audit.json exact schema, cross-bindings, exposure cutoff, Tier-L numeric caps & protected objects
    expected_audit_keys = frozenset(
        {
            "schema_version", "work_order", "protocol_hash", "input_manifest_sha256",
            "summary_canonical_sha256", "attempts", "environment", "budget",
            "exposure_summary", "guard_access_audit", "protected_reconciliation",
            "private_output_commitments", "not_applicable_items", "unverified_scope_for_offline",
        }
    )
    if set(audit.keys()) != expected_audit_keys:
        _fail("AUDIT_TOP_KEYS_MISMATCH", str(sorted(audit.keys())))
    if audit.get("schema_version") != "D13_G0_BASE30_AUDIT_V1" or audit.get("work_order") != WORK_ORDER_ID:
        _fail("AUDIT_WORK_ORDER_MISMATCH", f"{audit.get('schema_version')}/{audit.get('work_order')}")
    _assert_sha256_hex(audit.get("summary_canonical_sha256"), "audit.summary_canonical_sha256")
    if audit.get("summary_canonical_sha256") != canonical_sha256(summary):
        _fail("AUDIT_SUMMARY_SHA_MISMATCH", f"{audit.get('summary_canonical_sha256')} != {canonical_sha256(summary)}")
    att = audit.get("attempts", {})
    _req_init_stages = ["INIT_FREEZE_PROTOCOL_AND_INPUT_MANIFEST", "PILOT_MINIMAL_REAL_SLICE", "RUN_FULL_D10_30M_PIPELINE"]
    if (
        not isinstance(att, dict)
        or set(att.keys()) != {"total_attempts", "stages"}
        or not is_strict_int(att.get("total_attempts"))
        or not isinstance(att.get("stages"), list)
        or att.get("total_attempts") != len(att.get("stages"))
        or att.get("total_attempts") < 3
        or att["stages"][:3] != _req_init_stages
        or any(not isinstance(st_s, str) or not st_s.strip() for st_s in att["stages"])
    ):
        _fail("AUDIT_ATTEMPTS_COUNT_MISMATCH", str(att))
    env_d = audit.get("environment", {})
    if not isinstance(env_d, dict) or set(env_d.keys()) != {"machine", "platform_system", "python_version"} or any(not isinstance(v, str) or not v.strip() for v in env_d.values()):
        _fail("AUDIT_ENV_INVALID", str(env_d))
    for lst_k in ("not_applicable_items", "unverified_scope_for_offline"):
        lv_a = audit.get(lst_k)
        if not isinstance(lv_a, list) or not lv_a or any(not isinstance(x, str) or not x.strip() for x in lv_a):
            _fail("AUDIT_DISCLOSURE_LIST_INVALID", lst_k)
    poc = audit.get("private_output_commitments", {})
    _assert_exact_keys(poc, frozenset({"canonicalization_version", "table_count", "tables"}), "AUDIT_POC_KEYS_MISMATCH", "audit.private_output_commitments")
    if poc.get("table_count") != len(PRIVATE_PARQUET_TABLES) or poc.get("canonicalization_version") != "D13_CANON_PARQUET_LOGICAL_V1":
        _fail("AUDIT_PRIVATE_TABLE_COUNT_MISMATCH", str(poc.get("table_count")))
    pr = audit.get("protected_reconciliation", {})
    expected_pr_keys = frozenset(
        {
            "all_protected_unchanged", "core_v1_frozen_ok", "diffs", "now_md_changed",
            "protected_files_checked", "protected_trees_checked", "public_core_changed",
            "research_audit_changed", "scientific_ledger_changed",
        }
    )
    if (
        not isinstance(pr, dict)
        or set(pr.keys()) != expected_pr_keys
        or pr.get("all_protected_unchanged") is not True
        or pr.get("now_md_changed") is not False
        or pr.get("research_audit_changed") is not False
        or pr.get("scientific_ledger_changed") is not False
        or pr.get("public_core_changed") is not False
        or pr.get("core_v1_frozen_ok") != "11/11"
        or pr.get("diffs") != []
        or _assert_nonneg_int(pr.get("protected_files_checked"), "pr.files_checked") != 13
        or _assert_nonneg_int(pr.get("protected_trees_checked"), "pr.trees_checked") != 6
    ):
        _fail("PROTECTED_RECONCILIATION_FAILED", str(pr))
    ex = audit.get("exposure_summary", {})
    _assert_exact_keys(
        ex,
        frozenset({
            "contracts_opened", "exposure_file_sha256", "fold_proof_file_sha256",
            "gold_silver_reads", "handdrawn_reads", "index_parquet_reads",
            "max_close_ts_shanghai_30m", "mt4_reads", "post_2023_rows_materialized",
            "real_y_reads", "t5_reads", "total_raw_rows_materialized", "volume_oi_columns_read",
        }),
        "AUDIT_EXPOSURE_KEYS_MISMATCH",
        "audit.exposure_summary",
    )
    exp_sha_f = _assert_sha256_hex(ex.get("exposure_file_sha256"), "audit.exposure_file_sha256")
    fp_sha_f = _assert_sha256_hex(ex.get("fold_proof_file_sha256"), "audit.fold_proof_file_sha256")
    # Cryptographic distinctness across all 20 private table hashes + 5 governance/public hashes + 3 frozen contracts
    all_distinct_hashes = seen_private_table_hashes + [
        proto_sha, im_sha, audit["summary_canonical_sha256"], exp_sha_f, fp_sha_f,
        CLOSE_SHA256, ANTIGRAVITY_SHA256, ADDENDUM_D13_SHA256,
    ]
    if len(set(all_distinct_hashes)) != len(all_distinct_hashes):
        _fail("CROSS_ARTIFACT_SHA256_COLLISION", f"unique={len(set(all_distinct_hashes))} != {len(all_distinct_hashes)}")
    max_cts = ex.get("max_close_ts_shanghai_30m")
    g_c3_23 = tbs["schemes"]["calendar_day_3d"]["by_fold"]["val_2023"]["non_empty_blocks_G"]
    min_ts_from_g = YEAR_START_SHANGHAI[2023] + max(0, g_c3_23 - 1) * 3 * 86400
    last_td_00_sh = int(_dt.datetime(td_last_d.year, td_last_d.month, td_last_d.day, tzinfo=_dt.timezone.utc).timestamp())
    min_exp_max_cts = max(YEAR_START_SHANGHAI[2023] if cons["by_year"]["2023"] > 0 else D_START_2016_SHANGHAI_SEC, min_ts_from_g, last_td_00_sh - 86400)
    max_exp_max_cts = min(D_CUTOFF_SHANGHAI_SEC, last_td_00_sh + 86400)
    if (
        ex.get("contracts_opened") != EXPECTED_MAIN_SEGMENTS_COUNT
        or not is_strict_int(ex.get("total_raw_rows_materialized"))
        or not (cons["observed_bars_rows"] <= ex.get("total_raw_rows_materialized") <= 30 * cons["observed_bars_rows"])
        or not is_strict_int(max_cts)
        or not (min_exp_max_cts <= max_cts < max_exp_max_cts)
        or ex.get("post_2023_rows_materialized") != 0
        or ex.get("real_y_reads") != 0
        or ex.get("t5_reads") != 0
        or ex.get("gold_silver_reads") != 0
        or ex.get("mt4_reads") != 0
        or ex.get("handdrawn_reads") != 0
        or ex.get("index_parquet_reads") != 0
        or ex.get("volume_oi_columns_read") != 0
    ):
        _fail("EXPOSURE_AUDIT_BREACH", str(ex))
    ga = audit.get("guard_access_audit", {})
    expected_ga_keys = frozenset({"counts_by_stage", "expected_sentinel_denials", "local_mode", "repo_is_none", "unexpected_denials", "unexpected_denials_count"})
    if (
        not isinstance(ga, dict)
        or set(ga.keys()) != expected_ga_keys
        or ga.get("local_mode") is not True
        or ga.get("repo_is_none") is not False
        or ga.get("unexpected_denials_count") != 0
        or ga.get("unexpected_denials") != []
        or ga.get("expected_sentinel_denials") != 0
        or not isinstance(ga.get("counts_by_stage"), dict)
        or not ga.get("counts_by_stage")
    ):
        _fail("GUARD_UNEXPECTED_DENIALS_NONZERO", str(ga))
    allowed_guard_stages = frozenset({
        "aggregate_public_summary",
        "load_static_cost_and_calendars",
        "process_331_segments",
        "write_10_private_parquets",
        "write_local_governance",
    })
    allowed_guard_events = frozenset({
        "ALLOW:open_sandbox",
        "ALLOW:open_whitelisted_file",
        "ALLOW:open_whitelisted_dir",
        "ALLOW:open_runtime",
        "ALLOW:open_write",
        "ALLOW:dir_list_sandbox",
        "ALLOW:dir_list_whitelisted_dir",
        "ALLOW:dir_list_runtime",
        "ALLOW:fs_write_write",
        "ALLOW:subprocess_whitelisted",
    })
    if set(ga["counts_by_stage"].keys()) != allowed_guard_stages:
        _fail("GUARD_STAGE_KEYS_INVALID", str(sorted(ga["counts_by_stage"].keys())))
    for st_k, st_m in ga["counts_by_stage"].items():
        if not isinstance(st_m, dict) or not st_m:
            _fail("GUARD_STAGE_MAP_INVALID", str(st_k))
        for ev_k, ev_c in st_m.items():
            if not isinstance(ev_k, str) or ev_k not in allowed_guard_events:
                _fail("GUARD_NON_ALLOW_STAGE_EVENT", f"{st_k}:{ev_k}")
            if _assert_nonneg_int(ev_c, f"guard.{st_k}.{ev_k}") < 1:
                _fail("GUARD_STAGE_EVENT_ZERO_COUNT", f"{st_k}:{ev_k}")
    bud = audit.get("budget", {})
    _assert_exact_keys(
        bud,
        frozenset({"cpu_core_hours", "gpu_devices", "peak_rss_gib", "private_retained_mib", "tier", "wall_minutes", "within_tier_l_caps"}),
        "AUDIT_BUDGET_KEYS_MISMATCH",
        "audit.budget",
    )
    wall_m = _assert_finite_num(bud.get("wall_minutes"), "budget.wall_minutes")
    cpu_ch = _assert_finite_num(bud.get("cpu_core_hours"), "budget.cpu_core_hours")
    rss_g = _assert_finite_num(bud.get("peak_rss_gib"), "budget.peak_rss_gib")
    priv_m = _assert_finite_num(bud.get("private_retained_mib"), "budget.private_retained_mib")
    if (
        bud.get("tier") != "L"
        or bud.get("within_tier_l_caps") is not True
        or bud.get("gpu_devices") != 0
        or not (0.0 < wall_m <= BUDGET_CAPS_L["wall_hours_max"] * 60.0)
        or not (0.0 < cpu_ch <= BUDGET_CAPS_L["cpu_core_hours_max"])
        or cpu_ch > (wall_m / 60.0) * float(BUDGET_CAPS_L["cpu_parallel_max"]) + 1e-6
        or not (0.0 < rss_g <= BUDGET_CAPS_L["ram_peak_gib_max"])
        or not (0.0 <= priv_m <= BUDGET_CAPS_L["private_retained_gib_max"] * 1024.0)
        or (priv_m * 1024.0 * 1024.0) < float(total_private_parquet_bytes) - 1024.0
    ):
        _fail("BUDGET_CAPS_FAILED", str(bud))

    # 7. Verify checks.json (exact schema, keysets, pin all 14 mandatory check IDs & deterministic detail strings)
    clist = checks.get("checks", [])
    expected_check_details = {
        "C01_SEGMENTS_331": f"segments={agg60['main_segments_count']}",
        "C02_60M_REAGG_107685": f"native={agg60['native_60m_active_bars']},reagg={agg60['reagg_60m_active_bars']}",
        "C03_60M_UNIQUE_KEYS_0_DUP": f"uniq={agg60['reagg_60m_unique_active_keys']},dup={agg60['reagg_60m_duplicate_active_keys']}",
        "C04_60M_ZERO_UNEXPLAINED_DIFF": f"unexp={agg60['unexplained_diff_count']},bridge_diff={b30['bridge_diff']}",
        "C05_01C_PER_SYMBOL_PARITY": "10/10 exact match",
        "C06_30M_DECISION_0_DUP": f"rows={n_dec}",
        "C07_EXPECTED_SLOTS_CONSERVATION": f"obs={cons['expected_slots_observed']},miss={cons['expected_slots_data_missing']},halt={cons['expected_slots_halt']},norm={cons['expected_slots_normal_closure']}",
        "C08_OBSERVED_BARS_CONSERVATION": f"total={cons['observed_bars_rows']}",
        "C09_ME_PULLBACK_QUIET_100PCT_DEFERRED": f"deferred={mep['me_pullback_quiet_deferred_count']}",
        "C10_ZERO_POST_2023_EXPOSURE": f"max_close_ts={max_cts}",
        "C11_10_PRIVATE_TABLES_COMMITTED": f"{len(PRIVATE_PARQUET_TABLES)}/{len(PRIVATE_PARQUET_TABLES)} tables committed",
        "C12_PROTECTED_OBJECTS_UNCHANGED": f"core_v1={pr['core_v1_frozen_ok']}",
        "C13_TIER_L_BUDGET_OK": f"wall_m={round(wall_m, 6)},ram_gib={round(rss_g, 6)}",
        "C14_GUARD_ZERO_UNEXPECTED_DENIALS": f"unexpected={ga['unexpected_denials_count']}",
    }
    if (
        set(checks.keys()) != {"schema_version", "work_order", "checks", "checks_total", "checks_passed", "all_checks_passed"}
        or checks.get("schema_version") != "D13_G0_BASE30_CHECKS_V1"
        or checks.get("work_order") != WORK_ORDER_ID
        or not isinstance(clist, list)
        or len(clist) != len(MANDATORY_CHECK_IDS)
        or [item.get("check_id") for item in clist] != list(MANDATORY_CHECK_IDS)
        or checks.get("checks_total") != len(MANDATORY_CHECK_IDS)
        or checks.get("checks_passed") != len(MANDATORY_CHECK_IDS)
        or checks.get("all_checks_passed") is not True
        or any(
            not isinstance(item, dict)
            or set(item.keys()) != {"check_id", "detail", "passed"}
            or item.get("passed") is not True
            or item.get("detail") != expected_check_details.get(item.get("check_id"))
            for item in clist
        )
    ):
        _fail("CHECKS_JSON_INVALID", str(checks))

    # 8. Deterministic byte-for-byte REPORT.md replay check
    expected_report = render_report_markdown(scope=scope, summary=summary, audit=audit, checks=checks)
    actual_report = (sroot / "REPORT.md").read_text(encoding="utf-8")
    if actual_report != expected_report:
        _fail("REPORT_MD_RERENDER_MISMATCH", f"actual_len={len(actual_report)} expected_len={len(expected_report)}")

    # 8b. External review artifact cryptographic, structural & contract binding verification (when present in card root)
    _ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$")

    def _parse_iso_utc(val: Any, label: str) -> _dt.datetime:
        if not isinstance(val, str) or not _ISO_UTC_RE.match(val):
            _fail("EXTERNAL_ISO_UTC_INVALID", f"{label}={val!r}")
        try:
            return _dt.datetime.fromisoformat(val[:-1] + "+00:00")
        except ValueError as exc:
            _fail("EXTERNAL_ISO_UTC_INVALID", f"{label}:{exc}")
            raise

    seal_obj: Optional[Dict[str, Any]] = None
    seal_p = sroot / "REDTEAM_PRIOR_SEAL.json"
    if seal_p.is_file():
        try:
            seal_obj = canonical_loads(seal_p.read_bytes())
        except CanonicalError as exc:
            _fail("EXTERNAL_PRIOR_SEAL_JSON_INVALID", f"{exc.code}:{exc.detail}")
        exp_seal_keys = frozenset({
            "work_order", "auditor", "sealed_at_utc", "frozen_contract_sha256",
            "counterexamples", "prior_seal_payload_sha256", "first_opened_utc", "final_verdict",
        })
        exp_seal_contracts = {
            ADDENDUM_D13_REL: ADDENDUM_D13_SHA256,
            CLOSE_REL: CLOSE_SHA256,
            ANTIGRAVITY_REL: ANTIGRAVITY_SHA256,
        }
        if (
            not isinstance(seal_obj, dict)
            or set(seal_obj.keys()) != exp_seal_keys
            or seal_obj.get("work_order") != WORK_ORDER_ID
            or not isinstance(seal_obj.get("auditor"), str)
            or not seal_obj["auditor"].strip()
            or seal_obj.get("frozen_contract_sha256") != exp_seal_contracts
            or not isinstance(seal_obj.get("counterexamples"), list)
            or len(seal_obj["counterexamples"]) < 3
            or seal_obj.get("final_verdict") != "REDTEAM_PASS"
        ):
            _fail("EXTERNAL_PRIOR_SEAL_INVALID", str({k: seal_obj.get(k) for k in ("work_order", "sealed_at_utc", "first_opened_utc", "final_verdict") if isinstance(seal_obj, dict)}))
        sealed_dt = _parse_iso_utc(seal_obj["sealed_at_utc"], "prior_seal.sealed_at_utc")
        opened_dt = _parse_iso_utc(seal_obj["first_opened_utc"], "prior_seal.first_opened_utc")
        if not (sealed_dt < opened_dt):
            _fail("EXTERNAL_PRIOR_SEAL_TIMESTAMP_ORDER_INVALID", f"{seal_obj['sealed_at_utc']} >= {seal_obj['first_opened_utc']}")
        req_ce_keys = frozenset({"id", "hypothesis_tested", "construction", "expected_outcome", "falsification_criterion"})
        seen_ce_ids: set = set()
        for idx_ce, ce in enumerate(seal_obj["counterexamples"]):
            if not isinstance(ce, dict) or set(ce.keys()) != req_ce_keys:
                _fail("EXTERNAL_PRIOR_SEAL_COUNTEREXAMPLE_INVALID", f"idx={idx_ce}")
            for ck_ce in req_ce_keys:
                if not isinstance(ce[ck_ce], str) or not ce[ck_ce].strip():
                    _fail("EXTERNAL_PRIOR_SEAL_COUNTEREXAMPLE_EMPTY", f"idx={idx_ce}.{ck_ce}")
            if ce["id"] in seen_ce_ids:
                _fail("EXTERNAL_PRIOR_SEAL_COUNTEREXAMPLE_DUP_ID", ce["id"])
            seen_ce_ids.add(ce["id"])
        decl_seal_sha = _assert_sha256_hex(seal_obj.get("prior_seal_payload_sha256"), "prior_seal.payload_sha256")
        seal_payload = {
            "work_order": seal_obj["work_order"],
            "auditor": seal_obj["auditor"],
            "sealed_at_utc": seal_obj["sealed_at_utc"],
            "frozen_contract_sha256": seal_obj["frozen_contract_sha256"],
            "counterexamples": seal_obj["counterexamples"],
        }
        exp_seal_sha = sha256_bytes(json.dumps(seal_payload, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        if decl_seal_sha != exp_seal_sha:
            _fail("EXTERNAL_PRIOR_SEAL_PAYLOAD_SHA_MISMATCH", f"{decl_seal_sha} != {exp_seal_sha}")

    deliv_p = sroot / "DELIVERY.json"
    if deliv_p.is_file():
        try:
            deliv_obj = assert_canonical_json_bytes(deliv_p.read_bytes(), context="DELIVERY.json")
        except CanonicalError as exc:
            _fail("EXTERNAL_DELIVERY_NON_CANONICAL", f"{exc.code}:{exc.detail}")
        exp_deliv_keys = frozenset({
            "schema_version", "work_order", "version", "stage", "branch", "required_parent_sha",
            "card_directory", "engineering_self_report_verdict", "scientific_isolation",
            "contracts", "artifact_manifest", "review_zip", "public_key_artifacts",
            "external_review_artifacts", "redteam_prior_seal_audit", "key_reconciliation_anchors",
            "protected_zones", "budget", "private_table_count", "offline_replay_commands",
            "pending_cloud_l3_review", "next_authority", "self_exclusion_note",
        })
        if (
            not isinstance(deliv_obj, dict)
            or set(deliv_obj.keys()) != exp_deliv_keys
            or deliv_obj.get("schema_version") != "D13_G0_BASE30_DELIVERY_V1"
            or deliv_obj.get("work_order") != WORK_ORDER_ID
            or deliv_obj.get("version") != VERSION
            or deliv_obj.get("stage") != STAGE
            or deliv_obj.get("branch") != BRANCH_NAME
            or deliv_obj.get("required_parent_sha") != REQUIRED_PARENT_SHA
            or deliv_obj.get("card_directory") != SANDBOX_REL
            or deliv_obj.get("engineering_self_report_verdict") != "ENGINEERING_PASS_PENDING_L3"
            or deliv_obj.get("scientific_isolation") != scope["scientific_isolation"]
            or deliv_obj.get("protected_zones") != audit["protected_reconciliation"]
            or deliv_obj.get("budget") != audit["budget"]
            or deliv_obj.get("private_table_count") != len(PRIVATE_PARQUET_TABLES)
            or deliv_obj.get("pending_cloud_l3_review") is not True
            or deliv_obj.get("next_authority") != "NEXT_NONE"
            or not isinstance(deliv_obj.get("self_exclusion_note"), str)
            or not deliv_obj["self_exclusion_note"].strip()
        ):
            _fail("EXTERNAL_DELIVERY_JSON_INVALID", str({k: deliv_obj.get(k) for k in ("work_order", "engineering_self_report_verdict", "next_authority") if isinstance(deliv_obj, dict)}))
        exp_offline_cmds = [
            "/usr/bin/python3 -I -B verify.py --public",
            "/usr/bin/python3 -I -B verify.py --tamper-test",
            "/usr/bin/python3 -I -B -m unittest discover -s tests -v",
        ]
        if deliv_obj.get("offline_replay_commands") != exp_offline_cmds:
            _fail("EXTERNAL_DELIVERY_COMMANDS_MISMATCH", str(deliv_obj.get("offline_replay_commands")))

        def _check_deliv_file_meta(meta: Any, rel: str, exp_bytes: Optional[int], exp_sha: Optional[str]) -> None:
            if not isinstance(meta, dict) or set(meta.keys()) != {"path", "bytes", "sha256"}:
                _fail("EXTERNAL_DELIVERY_META_KEYS_INVALID", rel)
            if meta["path"] != f"{SANDBOX_REL}/{rel}":
                _fail("EXTERNAL_DELIVERY_META_PATH_MISMATCH", f"{rel}: {meta['path']}")
            if _assert_nonneg_int(meta["bytes"], f"delivery.{rel}.bytes") <= 0:
                _fail("EXTERNAL_DELIVERY_META_ZERO_BYTES", rel)
            m_sha = _assert_sha256_hex(meta["sha256"], f"delivery.{rel}.sha256")
            if exp_bytes is not None and meta["bytes"] != exp_bytes:
                _fail("EXTERNAL_DELIVERY_META_BYTES_MISMATCH", f"{rel}: {meta['bytes']} != {exp_bytes}")
            if exp_sha is not None and m_sha != exp_sha:
                _fail("EXTERNAL_DELIVERY_META_SHA_MISMATCH", f"{rel}: {m_sha} != {exp_sha}")

        _check_deliv_file_meta(deliv_obj["artifact_manifest"], "ARTIFACT_MANIFEST.json", len(m_raw), sha256_bytes(m_raw))
        _check_deliv_file_meta(
            deliv_obj["review_zip"],
            f"{WORK_ORDER_ID}_REVIEW.zip",
            len(zip_bytes_cached) if zip_bytes_cached is not None else None,
            sha256_bytes(zip_bytes_cached) if zip_bytes_cached is not None else None,
        )
        deliv_contracts = deliv_obj["contracts"]
        exp_d_contract_map = {
            "D1_2_1_CLOSE_md": CLOSE_REL,
            "D1_2_1_ANTIGRAVITY_md": ANTIGRAVITY_REL,
            "EVOLUTION_ADDENDUM_D1_3_md": ADDENDUM_D13_REL,
        }
        _assert_exact_keys(deliv_contracts, frozenset(exp_d_contract_map.keys()), "EXTERNAL_DELIVERY_CONTRACTS_KEYS_INVALID", "delivery.contracts")
        for ck_d, rel_d in exp_d_contract_map.items():
            _check_deliv_file_meta(deliv_contracts[ck_d], rel_d, manifest_map[rel_d]["bytes"], manifest_map[rel_d]["sha256"])
        deliv_pub = deliv_obj["public_key_artifacts"]
        exp_d_pub_map = {
            "SCOPE_json": "SCOPE.json",
            "REPORT_md": "REPORT.md",
            "commands_txt": "commands.txt",
            "verify_py": "verify.py",
            "evidence_summary_json": "evidence/summary.json",
            "evidence_audit_json": "evidence/audit.json",
            "evidence_checks_json": "evidence/checks.json",
        }
        _assert_exact_keys(deliv_pub, frozenset(exp_d_pub_map.keys()), "EXTERNAL_DELIVERY_PUB_KEYS_INVALID", "delivery.public_key_artifacts")
        for pk_d, rel_d in exp_d_pub_map.items():
            _check_deliv_file_meta(deliv_pub[pk_d], rel_d, manifest_map[rel_d]["bytes"], manifest_map[rel_d]["sha256"])
        deliv_ext = deliv_obj["external_review_artifacts"]
        exp_d_ext_map = {
            "REDTEAM_PRIOR_SEAL_json": "REDTEAM_PRIOR_SEAL.json",
            "INDEPENDENT_REVIEW_LOCAL_md": "INDEPENDENT_REVIEW_LOCAL.md",
        }
        _assert_exact_keys(deliv_ext, frozenset(exp_d_ext_map.keys()), "EXTERNAL_DELIVERY_EXT_KEYS_INVALID", "delivery.external_review_artifacts")
        for ek_d, rel_d in exp_d_ext_map.items():
            ep_d = sroot / rel_d
            eb_d = ep_d.read_bytes() if ep_d.is_file() else None
            _check_deliv_file_meta(deliv_ext[ek_d], rel_d, len(eb_d) if eb_d is not None else None, sha256_bytes(eb_d) if eb_d is not None else None)
        rpsa = deliv_obj["redteam_prior_seal_audit"]
        _assert_exact_keys(rpsa, frozenset({"sealed_at_utc", "first_opened_utc", "counterexample_count", "verdict"}), "EXTERNAL_DELIVERY_SEAL_AUDIT_KEYS_INVALID", "delivery.redteam_prior_seal_audit")
        s_dt_d = _parse_iso_utc(rpsa["sealed_at_utc"], "delivery.seal.sealed_at_utc")
        o_dt_d = _parse_iso_utc(rpsa["first_opened_utc"], "delivery.seal.first_opened_utc")
        if not (s_dt_d < o_dt_d) or _assert_nonneg_int(rpsa["counterexample_count"], "delivery.seal.ce_count") < 3 or rpsa["verdict"] != "REDTEAM_PASS":
            _fail("EXTERNAL_DELIVERY_SEAL_AUDIT_INVALID", str(rpsa))
        if seal_obj is not None:
            if (
                rpsa["sealed_at_utc"] != seal_obj["sealed_at_utc"]
                or rpsa["first_opened_utc"] != seal_obj["first_opened_utc"]
                or rpsa["counterexample_count"] != len(seal_obj["counterexamples"])
                or rpsa["verdict"] != seal_obj["final_verdict"]
            ):
                _fail("EXTERNAL_DELIVERY_SEAL_AUDIT_MISMATCH", str(rpsa))
        exp_anchors = {
            "d10_symbols": agg60["d10_symbols_count"],
            "main_segments": agg60["main_segments_count"],
            "reagg_60m_active_bars": agg60["reagg_60m_active_bars"],
            "reagg_60m_unique_keys": agg60["reagg_60m_unique_active_keys"],
            "reagg_60m_duplicate_keys": agg60["reagg_60m_duplicate_active_keys"],
            "unexplained_diffs": agg60["unexplained_diff_count"],
            "decision_base_30m_rows": n_dec,
            "me_pullback_quiet_policy": mep["me_pullback_quiet_policy"],
            "me_pullback_quiet_non_deferred": mep["me_pullback_quiet_non_deferred_count"],
        }
        if deliv_obj["key_reconciliation_anchors"] != exp_anchors:
            _fail("EXTERNAL_DELIVERY_ANCHORS_MISMATCH", str(deliv_obj["key_reconciliation_anchors"]))

    # 9. Static AST audits (T09, T13, stdlib-only, no dir listing)
    ast_res = run_ast_static_audits(sroot)

    # 10. Built-in pure-stdlib synthetic self-checks
    syn_res = run_builtin_synthetic_self_checks()
    if not syn_res["all_passed"]:
        _fail("SYNTHETIC_SELF_CHECK_FAILED", json.dumps([c for c in syn_res["checks"] if not c["passed"]]))

    return {
        "all_passed": True,
        "manifest_file_count": len(manifest_map),
        "zip_verified": zip_verified,
        "summary_canonical_sha256": canonical_sha256(summary),
        "report_sha256": sha256_bytes(actual_report.encode("utf-8")),
        "ast_audit": ast_res,
        "synthetic_self_checks": syn_res,
    }


def verify_public_package(root: Path, *, run_guard: bool = True) -> Dict[str, Any]:
    """Run offline public verification inside SandboxAuditGuard(local=False, repo=None)."""
    sroot = Path(root).resolve()
    if not run_guard:
        return _verify_public_package_inner(sroot)

    guard = SandboxAuditGuard(
        sandbox_root=sroot,
        local=False,
        repo_root=None,
        block_private_in_sandbox=True,
    )
    guard.activate()
    try:
        guard.set_stage("verify_public_package")
        res = _verify_public_package_inner(sroot)
        sent = guard.run_offline_sentinel_probes()
        if not sent["all_passed"]:
            _fail("OFFLINE_SENTINEL_PROBE_FAILED", json.dumps(sent))
        if guard.unexpected_denials:
            _fail("OFFLINE_GUARD_UNEXPECTED_DENIAL", json.dumps(guard.unexpected_denials))
        res["guard_repo_is_none"] = guard.repo is None
        res["sentinel_probes"] = sent
        return res
    finally:
        guard.deactivate()


def _copy_public_tree_to_dir(src_root: Path, dst_root: Path) -> None:
    manifest = canonical_loads((src_root / "ARTIFACT_MANIFEST.json").read_bytes())
    dst_root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_root / "ARTIFACT_MANIFEST.json", dst_root / "ARTIFACT_MANIFEST.json")
    for item in manifest["files"]:
        rel = item["path"]
        dst_p = dst_root / rel
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_root / rel, dst_p)


def _resign_report_and_manifest(work_dir: Path) -> None:
    """Adversarial helper: re-render REPORT.md AND re-sign ARTIFACT_MANIFEST.json after mutating public JSON."""
    scope = canonical_loads((work_dir / "SCOPE.json").read_bytes())
    summary = canonical_loads((work_dir / "evidence/summary.json").read_bytes())
    audit = canonical_loads((work_dir / "evidence/audit.json").read_bytes())
    checks = canonical_loads((work_dir / "evidence/checks.json").read_bytes())
    rep = render_report_markdown(scope=scope, summary=summary, audit=audit, checks=checks)
    (work_dir / "REPORT.md").write_text(rep, encoding="utf-8")
    manifest = build_artifact_manifest(work_dir)
    write_canonical_json(work_dir / "ARTIFACT_MANIFEST.json", manifest)


def run_tamper_test_suite(root: Path) -> Dict[str, Any]:
    """T16 adversarial tamper test suite (18 attacks, including external REPORT re-render + MANIFEST re-sign)."""
    sroot = Path(root).resolve()
    results: List[Dict[str, Any]] = []

    def _run_attack(name: str, mutate_fn: Callable[[Path], None]) -> None:
        with tempfile.TemporaryDirectory(prefix="d13_tamper_") as td:
            wdir = Path(td) / "pkg"
            _copy_public_tree_to_dir(sroot, wdir)
            mutate_fn(wdir)
            try:
                verify_public_package(wdir, run_guard=False)
                results.append({"attack": name, "blocked": False, "code": "UNBLOCKED"})
            except (VerifyFailure, CanonicalError, ValueError, KeyError, FileNotFoundError, zipfile.BadZipFile) as exc:
                code = getattr(exc, "code", type(exc).__name__)
                results.append({"attack": name, "blocked": True, "code": str(code)})

    # 1. Delete evidence/summary.json
    _run_attack("T16_01_delete_summary", lambda d: (d / "evidence/summary.json").unlink())

    # 2. Mutate summary without resigning manifest
    def _m02(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["conservation"]["decision_base_rows"] += 1
        write_canonical_json(d / "evidence/summary.json", s)
    _run_attack("T16_02_mutate_summary_no_resign", _m02)

    # 3. Mutate REPORT.md without changing JSON (even if manifest re-signed)
    def _m03(d: Path) -> None:
        p = d / "REPORT.md"
        p.write_text(p.read_text(encoding="utf-8") + "\nFORGED LINE\n", encoding="utf-8")
        write_canonical_json(d / "ARTIFACT_MANIFEST.json", build_artifact_manifest(d))
    _run_attack("T16_03_mutate_report_and_resign", _m03)

    # 4. External re-render REPORT + re-sign MANIFEST after forging 60m count (107,685 -> 107,684)
    def _m04(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["aggregation_60m"]["reagg_60m_active_bars"] = 107684
        write_canonical_json(d / "evidence/summary.json", s)
        _resign_report_and_manifest(d)
    _run_attack("T16_04_forge_107685_rerender_resign", _m04)

    # 5. External re-render + re-sign after forging 331 segments -> 330
    def _m05(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["aggregation_60m"]["main_segments_count"] = 330
        write_canonical_json(d / "evidence/summary.json", s)
        _resign_report_and_manifest(d)
    _run_attack("T16_05_forge_331_segments_rerender_resign", _m05)

    # 6. External re-render + re-sign after setting ME_pullback_quiet non-deferred = 1
    def _m06(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["me_pullback_quiet_non_deferred_count"] = 1
        s["me_profile"]["me_pullback_quiet_deferred_count"] -= 1
        write_canonical_json(d / "evidence/summary.json", s)
        _resign_report_and_manifest(d)
    _run_attack("T16_06_forge_me_pullback_quiet_rerender_resign", _m06)

    # 7. External re-render + re-sign + re-bind audit summary_sha after forging MA300 solo count
    def _m07(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["ma_coverage"]["primary"]["overall"]["ma300_solo_without_ma600"]["count"] += 5
        write_canonical_json(d / "evidence/summary.json", s)
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["summary_canonical_sha256"] = canonical_sha256(s)
        write_canonical_json(d / "evidence/audit.json", a)
        _resign_report_and_manifest(d)
    _run_attack("T16_07_forge_ma300_solo_and_audit_rerender_resign", _m07)

    # 8. External re-render + re-sign + re-bind audit after breaking maturity conservation
    def _m08(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["maturity_bounds"]["by_scope"]["val_2020"]["horizons"]["H32"]["main"]["same_contract_fold_mature"] += 1
        write_canonical_json(d / "evidence/summary.json", s)
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["summary_canonical_sha256"] = canonical_sha256(s)
        write_canonical_json(d / "evidence/audit.json", a)
        _resign_report_and_manifest(d)
    _run_attack("T16_08_forge_maturity_count_and_audit_rerender_resign", _m08)

    # 9. External re-render + re-sign + re-bind audit after removing N_concentration disclaimer
    def _m09(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["overall"]["descriptive_concentration"]["disclaimer"] = "EFFECTIVE_N"
        write_canonical_json(d / "evidence/summary.json", s)
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["summary_canonical_sha256"] = canonical_sha256(s)
        write_canonical_json(d / "evidence/audit.json", a)
        _resign_report_and_manifest(d)
    _run_attack("T16_09_strip_concentration_disclaimer_rerender_resign", _m09)

    # 10. Tamper contract/EVOLUTION_ADDENDUM_D1_3.md + re-sign manifest
    def _m10(d: Path) -> None:
        p = d / ADDENDUM_D13_REL
        p.write_bytes(p.read_bytes() + b"\n ")
        write_canonical_json(d / "ARTIFACT_MANIFEST.json", build_artifact_manifest(d))
    _run_attack("T16_10_tamper_contract_d13_and_resign", _m10)

    # 11. Tamper SCOPE.json permission allow_outcomes_y=True + re-render + re-sign
    def _m11(d: Path) -> None:
        sc = canonical_loads((d / "SCOPE.json").read_bytes())
        sc["permissions"]["allow_outcomes_y"] = True
        write_canonical_json(d / "SCOPE.json", sc)
        _resign_report_and_manifest(d)
    _run_attack("T16_11_enable_forbidden_permission_rerender_resign", _m11)

    # 12. Inject forbidden real_auc value in summary.json + re-bind audit + re-render + re-sign
    def _m12(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["not_measured_fields"]["real_auc"] = 0.55
        write_canonical_json(d / "evidence/summary.json", s)
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["summary_canonical_sha256"] = canonical_sha256(s)
        write_canonical_json(d / "evidence/audit.json", a)
        _resign_report_and_manifest(d)
    _run_attack("T16_12_inject_real_auc_rerender_resign", _m12)

    # 13. Inject unregistered extra file into public tree
    _run_attack("T16_13_unregistered_extra_file", lambda d: (d / "evidence/extra.json").write_text("{}", encoding="utf-8"))

    # 14. Inject private .parquet file into public tree & manifest
    def _m14(d: Path) -> None:
        (d / "evidence/leak.parquet").write_bytes(b"PAR1")
    _run_attack("T16_14_inject_parquet_in_public", _m14)

    # 15. Inject host path into commands.txt and re-sign
    def _m15(d: Path) -> None:
        p = d / "commands.txt"
        p.write_text(p.read_text(encoding="utf-8") + "\n# /" + "Users/alice/leak\n", encoding="utf-8")
        # Even manual manifest resign without scan_public_bytes must fail verification
        m = canonical_loads((d / "ARTIFACT_MANIFEST.json").read_bytes())
        raw = p.read_bytes()
        for it in m["files"]:
            if it["path"] == "commands.txt":
                it["bytes"] = len(raw)
                it["sha256"] = sha256_bytes(raw)
        m["total_bytes"] = sum(it["bytes"] for it in m["files"])
        write_canonical_json(d / "ARTIFACT_MANIFEST.json", m)
    _run_attack("T16_15_host_path_leak_and_resign", _m15)

    # 16. Inject forged ZIP with path traversal member
    def _m16(d: Path) -> None:
        zp = d / f"{WORK_ORDER_ID}_REVIEW.zip"
        with zipfile.ZipFile(zp, "w") as zf:
            zf.writestr("../escape.txt", b"boom")
    _run_attack("T16_16_zip_path_traversal_member", _m16)

    # 17. Inject forged ZIP with private_local member
    def _m17(d: Path) -> None:
        zp = d / f"{WORK_ORDER_ID}_REVIEW.zip"
        m = canonical_loads((d / "ARTIFACT_MANIFEST.json").read_bytes())
        with zipfile.ZipFile(zp, "w") as zf:
            zf.writestr("ARTIFACT_MANIFEST.json", (d / "ARTIFACT_MANIFEST.json").read_bytes())
            for it in m["files"]:
                zf.writestr(it["path"], (d / it["path"]).read_bytes())
            zf.writestr("private_local/PROTOCOL.json", b"{}\n")
    _run_attack("T16_17_zip_private_member", _m17)

    # 18. Forge checks.json item passed=False + re-render + re-sign
    def _m18(d: Path) -> None:
        ch = canonical_loads((d / "evidence/checks.json").read_bytes())
        ch["checks"][0]["passed"] = False
        write_canonical_json(d / "evidence/checks.json", ch)
        _resign_report_and_manifest(d)
    _run_attack("T16_18_forge_failed_check_rerender_resign", _m18)

    def _rebind_audit_and_resign(d: Path, s: Dict[str, Any]) -> None:
        write_canonical_json(d / "evidence/summary.json", s)
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["summary_canonical_sha256"] = canonical_sha256(s)
        write_canonical_json(d / "evidence/audit.json", a)
        _resign_report_and_manifest(d)

    # 19..28: Close all 10 Round-1 Swarm R2 external black-box re-sign bypass vectors
    def _m19(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["ma_coverage"]["primary"]["overall"]["by_ma"]["MA600"]["ma_d2_history32_ready"]["count"] -= 5
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_19_forge_ma600_d2_count_rerender_resign", _m19)

    def _m20(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["ma_coverage"]["primary"]["by_symbol"]["DCE.lh"]["by_ma"]["MA600"]["ma_value_ready"]["rate"] = 0.9999
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_20_forge_sym_ma_rate_rerender_resign", _m20)

    def _m21(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_fold"]["val_2020"]["non_empty_blocks_G"] = 999
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_21_forge_fold_time_block_G_rerender_resign", _m21)

    def _m22(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_fold"]["val_2020"]["descriptive_concentration"]["disclaimer"] = "EFFECTIVE_N"
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_22_strip_fold_concentration_disclaimer_rerender_resign", _m22)

    def _m23(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        ent = s["maturity_bounds"]["by_scope"]["val_2020"]["horizons"]["H32"]["main"]
        ent["same_contract_fold_mature"] -= 10
        ent["same_contract_first_rejects"]["REJ_MAT_03_FOLD_BOUNDARY"] += 10
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_23_forge_maturity_fold_vs_overall_rerender_resign", _m23)

    def _m24(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        ent = s["maturity_bounds"]["by_scope"]["val_2020"]["horizons"]["H32"]["buffered_plus4"]
        ent["same_contract_fold_mature"] += 100
        ent["same_contract_first_rejects"]["REJ_MAT_03_FOLD_BOUNDARY"] -= 100
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_24_forge_maturity_buf_gt_main_rerender_resign", _m24)

    def _m25(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        ov = s["atr_safe_audit"]["overall"]
        hits = ov["floor_hit_bars"]
        ov["floor_hit_bars"] = 0
        ov["status_counts"]["FLOOR_ACTIVE_HIT"] = 0
        ov["status_counts"]["RAW_NORMAL"] += hits
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_25_forge_atr_floor_vs_commitment_rerender_resign", _m25)

    def _m26(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["by_symbol"]["CZCE.OI"]["me_local_quiet_in_active_bg"]["TRUE"]["count"] = 9999
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_26_forge_me_sym_local_quiet_rerender_resign", _m26)

    def _m27(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        td = s["relay_summary"]["overall_tier_distribution_value"]
        td["MA300_600"]["count"] -= 500
        td["MA120_168"]["count"] += 500
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_27_forge_relay_vs_ma600_rerender_resign", _m27)

    def _m28(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["aggregation_60m"]["by_symbol"]["CZCE.OI"]["decision_30m_bars"] += 10
        s["aggregation_60m"]["by_symbol"]["CZCE.SA"]["decision_30m_bars"] -= 10
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_28_forge_agg60_sym_30m_vs_cons_rerender_resign", _m28)

    # 29..42: Close all 14 Round-2 Swarm R2 Group-B bypass vectors (B01..B11)
    def _m29(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        sc = s["time_block_summary"]["schemes"]["calendar_day_3d"]
        for node, delta in ((sc["overall"], 9084), (sc["by_fold"]["val_2020"], 9084)):
            node["non_empty_blocks_G"] += delta
            node["nominal_df_G_minus_1"] = node["non_empty_blocks_G"] - 1
            node["strict_interior_blocks"] += delta
            node["total_blocks_in_span"] += delta
            node["block_size_quantiles"]["count"] = node["non_empty_blocks_G"]
            node["common_symbols_per_block_quantiles"]["count"] = node["non_empty_blocks_G"]
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_29_B01_forge_time_block_G_beyond_span_rerender_resign", _m29)

    def _m30(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for h in ("H4", "H8", "H16", "H32"):
            for tag in ("main", "buffered_plus4"):
                e20 = s["maturity_bounds"]["by_scope"]["val_2020"]["horizons"][h][tag]
                eov = s["maturity_bounds"]["by_scope"]["overall"]["horizons"][h][tag]
                diff = 30000 - e20["same_contract_fold_mature"]
                e20["same_contract_fold_mature"] = 30000
                e20["same_contract_fold_mature_rate"] = round(30000 / e20["total_decision_bars"], 8)
                e20["same_contract_first_rejects"]["REJ_MAT_01_DATA_CUTOFF_2024"] -= diff
                eov["same_contract_fold_mature"] += diff
                eov["same_contract_fold_mature_rate"] = round(eov["same_contract_fold_mature"] / eov["total_decision_bars"], 8)
                eov["same_contract_first_rejects"]["REJ_MAT_01_DATA_CUTOFF_2024"] -= diff
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_30_B02_forge_maturity_over_100pct_neg_reject_rerender_resign", _m30)

    def _m31(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for yr, delta in (("2020", 50), ("2021", -50)):
            nd = s["me_profile"]["by_year"][yr]
            den = nd["total_decision_bars"]
            nd["me_local_quiet_in_active_bg"]["TRUE"]["count"] += delta
            nd["me_local_quiet_in_active_bg"]["FALSE"]["count"] -= delta
            nd["me_local_quiet_in_active_bg"]["TRUE"]["rate"] = round(nd["me_local_quiet_in_active_bg"]["TRUE"]["count"] / den, 8)
            nd["me_local_quiet_in_active_bg"]["FALSE"]["rate"] = round(nd["me_local_quiet_in_active_bg"]["FALSE"]["count"] / den, 8)
            nd["cross_tab_dormant_x_local_quiet"]["dormant=FALSE|local_quiet=TRUE"] += delta
            nd["cross_tab_dormant_x_local_quiet"]["dormant=FALSE|local_quiet=FALSE"] -= delta
            nd["me_local_quiet_excluding_bg_dormant_count"] += delta
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_31_B03_forge_me_year_vs_fold_contradiction_rerender_resign", _m31)

    def _m32(d: Path) -> None:
        ch = canonical_loads((d / "evidence/checks.json").read_bytes())
        ch["checks"] = [{"check_id": "C99_FAKE_ONLY", "detail": "ok", "passed": True}]
        ch["checks_total"] = 1
        ch["checks_passed"] = 1
        write_canonical_json(d / "evidence/checks.json", ch)
        _resign_report_and_manifest(d)
    _run_attack("T16_32_B04_replace_checks_with_dummy_rerender_resign", _m32)

    def _m33(d: Path) -> None:
        sc = canonical_loads((d / "SCOPE.json").read_bytes())
        sc["input_scope"]["decision_years"] = "2016-2026"
        sc["input_scope"]["pure_ohlc_only"] = False
        sc["contracts"]["EVOLUTION_ADDENDUM_D1_3_sha256"] = "0" * 64
        write_canonical_json(d / "SCOPE.json", sc)
        _resign_report_and_manifest(d)
    _run_attack("T16_33_B05_subvert_scope_input_and_contracts_rerender_resign", _m33)

    def _m34(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in (s["ma_coverage"]["primary"]["overall"], s["ma_coverage"]["primary"]["by_symbol"]["CZCE.OI"], s["ma_coverage"]["primary"]["by_year"]["2020"], s["ma_coverage"]["primary"]["by_fold"]["val_2020"]):
            den = nd["total_decision_bars"]
            for lvl in MA_READINESS_OFFSETS:
                nd["by_ma"]["MA300"][lvl]["count"] -= 5000
                nd["by_ma"]["MA300"][lvl]["rate"] = round(nd["by_ma"]["MA300"][lvl]["count"] / den, 8)
                nd["by_ma"]["MA300"][lvl]["hold_lt_60pct"] = (nd["by_ma"]["MA300"][lvl]["count"] / den) < 0.60
            nd["ma300_solo_without_ma600"]["count"] -= 5000
            nd["ma300_solo_without_ma600"]["rate"] = round(nd["ma300_solo_without_ma600"]["count"] / den, 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_34_B06a_invert_ma300_lt_ma600_neg_solo_rerender_resign", _m34)

    def _m35(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in (s["ma_coverage"]["primary"]["overall"], s["ma_coverage"]["primary"]["by_symbol"]["CZCE.OI"], s["ma_coverage"]["primary"]["by_year"]["2020"], s["ma_coverage"]["primary"]["by_fold"]["val_2020"]):
            den = nd["total_decision_bars"]
            for lvl in MA_READINESS_OFFSETS:
                nd["by_ma"]["MA120"][lvl]["count"] -= 5000
                nd["by_ma"]["MA120"][lvl]["rate"] = round(nd["by_ma"]["MA120"][lvl]["count"] / den, 8)
                nd["by_ma"]["MA120"][lvl]["hold_lt_60pct"] = (nd["by_ma"]["MA120"][lvl]["count"] / den) < 0.60
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_35_B06b_invert_ma120_lt_ma168_pos_counts_rerender_resign", _m35)

    def _m36(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["conservation"]["observed_own_pre_main_ge2016_rows"] -= 50
        s["conservation"]["observed_own_pre_main_lt2016_rows"] += 50
        s16 = s["ma_coverage"]["warmup_sensitivity_2016"]
        s16["truncated_pre_2016_own_warmup_bars"] = 50
        n16 = s16["decision_bars_2016"]
        for ent in (s16["by_ma_value"]["MA600"], s16["by_pair_value"]["P_300_600"]):
            ent["sensitivity_count"] -= 50
            ent["diff_count"] = 50
            ent["sensitivity_rate"] = round(ent["sensitivity_count"] / n16, 8)
            ent["diff_rate"] = round(ent["primary_rate"] - ent["sensitivity_rate"], 8)
            ent["first_ready_delay_sec"] = 90000
        cs = s16["by_symbol_2016"]["CZCE.OI"]
        for mk in ("MA600", "P_300_600"):
            cs[mk]["sensitivity_count"] -= 50
            cs[mk]["diff_count"] = 50
            cs[mk]["sensitivity_rate"] = round(cs[mk]["sensitivity_count"] / cs["decision_bars_2016"], 8)
            cs[mk]["diff_rate"] = round(cs[mk]["primary_rate"] - cs[mk]["sensitivity_rate"], 8)
            cs[mk]["first_ready_delay_sec"] = 90000
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_36_B07a_shift_ge2016_to_lt2016_sens_rerender_resign", _m36)

    def _m37(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["ma_coverage"]["warmup_sensitivity_2016"]["by_ma_value"]["MA600"]["first_ready_delay_sec"] = 90000
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_37_B07b_forge_sens2016_delay_on_zero_diff_rerender_resign", _m37)

    def _m38(d: Path) -> None:
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["exposure_summary"]["max_close_ts_shanghai_30m"] = 1799999999
        a["budget"]["wall_minutes"] = 9999.0
        a["budget"]["peak_rss_gib"] = 128.0
        write_canonical_json(d / "evidence/audit.json", a)
        _resign_report_and_manifest(d)
    _run_attack("T16_38_B08_forge_audit_2027_ts_and_tier_l_blowout_rerender_resign", _m38)

    def _m39(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["atr_safe_audit"]["overall"]["max_consecutive_floor_hit_bars"] = 99999
        s["atr_safe_audit"]["by_symbol"]["SHFE.ni"]["max_consecutive_floor_hit_bars"] = 99999
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_39_B09a_forge_atr_max_consec_gt_hits_rerender_resign", _m39)

    def _m40(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        nodes = [s["me_profile"]["overall"]] + list(s["me_profile"]["by_symbol"].values()) + list(s["me_profile"]["by_year"].values()) + list(s["me_profile"]["by_fold"].values())
        for nd in nodes:
            den = nd["total_decision_bars"]
            nd["ME_limit_lock_direction"]["LIMIT_LOCK_UP"] = {"count": 0, "rate": 0.0}
            nd["ME_limit_lock_direction"]["LIMIT_LOCK_DOWN"] = {"count": 0, "rate": 0.0}
            nd["ME_limit_lock_direction"]["UNKNOWN"] = {"count": den, "rate": 1.0 if den > 0 else 0.0}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_40_B09b_wipe_me_limit_lock_direction_rerender_resign", _m40)

    def _m41(d: Path) -> None:
        (d / "tmp").mkdir(parents=True, exist_ok=True)
        (d / "tmp/leak.parquet").write_bytes(b"PAR1/" + b"Users/leak")
    _run_attack("T16_41_B10_drop_unregistered_tmp_leak_parquet", _m41)

    def _m42(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["aggregation_60m"]["by_symbol"]["CZCE.OI"]["segments_count"] += 1
        s["aggregation_60m"]["by_symbol"]["CZCE.SA"]["segments_count"] -= 1
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_42_B11_shift_01c_per_symbol_segments_rerender_resign", _m42)

    # 43..58: Close all Round-3 Swarm R2 Group-B bypass vectors (B01..B14)
    def _m43(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["overall"]["cost_1t_over_atr14_raw_quantiles"]["p50"] = -0.5
        s["me_profile"]["overall"]["cost_2t_over_atr14_raw_quantiles"]["p50"] = -6.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_43_R3_B01_impossible_neg_cost_atr14_quantiles", _m43)

    def _m44(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["overall"]["atr60_raw_quantiles"]["count"] = 211602
        s["me_profile"]["overall"]["me_bg_quantiles"]["max"] = 999.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_44_R3_B02_impossible_atr60_and_me_bg_quantiles", _m44)

    def _m45(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["overall"]["max_consecutive_flat_bars"] = 200000
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_45_R3_B03_me_max_consec_flat_cross_axis_contradiction", _m45)

    def _m46(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["halt_feed_status"] = "FABRICATED_HALT"
        s["me_profile"]["static_cost_table_d10"]["CZCE.OI"]["tick"] = -1.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_46_R3_B11_me_halt_status_and_neg_cost_table", _m46)

    def _m47(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["atr_safe_audit"]["unprotected_vs_protected_comparison"]["safe_atr14_quantiles"]["mean"] = 1.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_47_R3_B04a_atr_safe_mean_lt_raw", _m47)

    def _m48(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["atr_safe_audit"]["synthetic_locked_execution_boundary_checks"]["buy_entry_on_lock_up"]["can_assume_fill"] = True
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_48_R3_B04b_locked_exec_boundary_contract_breach", _m48)

    def _m49(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["unified_origin_not_per_symbol_reset"] = False
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_49_R3_B05a_tb_unified_origin_false", _m49)

    def _m50(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["overall"]["descriptive_concentration"]["N_concentration"] = 915.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_50_R3_B05d_tb_n_concentration_eq_G_unequal_blocks", _m50)

    def _m51(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_symbol"]["CZCE.OI"]["blocks_with_all_10_symbols"] = 10
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_51_R3_B05c_single_symbol_blocks_with_all_10", _m51)

    def _m52(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["ma_coverage"]["primary"]["by_segment_distribution"]["all_11_value_rate_quantiles"]["mean"] = 0.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_52_R3_B06a_seg_dist_all11_neq_ma600", _m52)

    def _m53(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["ma_coverage"]["warmup_sensitivity_2016"]["by_ma_value"]["MA3"]["primary_first_ready_close_ts"] = 1483056000
        s["ma_coverage"]["warmup_sensitivity_2016"]["by_ma_value"]["MA3"]["sensitivity_first_ready_close_ts"] = 1483056000
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_53_R3_B06c_sens2016_inverted_first_ready_ts", _m53)

    def _m54(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["maturity_bounds"]["by_scope"]["val_2023"]["horizons"]["H32"]["main"]["dom_window_first_rejects"]["REJ_MAT_01_DATA_CUTOFF_2024"] = 0
        s["maturity_bounds"]["by_scope"]["val_2023"]["horizons"]["H32"]["main"]["dom_window_first_rejects"]["REJ_MAT_03_ROLLOVER_DOM_END"] += 320
        s["maturity_bounds"]["by_scope"]["overall"]["horizons"]["H32"]["main"]["dom_window_first_rejects"]["REJ_MAT_01_DATA_CUTOFF_2024"] = 0
        s["maturity_bounds"]["by_scope"]["overall"]["horizons"]["H32"]["main"]["dom_window_first_rejects"]["REJ_MAT_03_ROLLOVER_DOM_END"] += 320
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_54_R3_B07b_maturity_sc_vs_dw_cutoff2024_contradiction", _m54)

    def _m55(d: Path) -> None:
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["protected_reconciliation"]["diffs"] = ["quant_lib/core.py: MODIFIED"]
        a["budget"]["private_retained_mib"] = 0.0
        write_canonical_json(d / "evidence/audit.json", a)
        _resign_report_and_manifest(d)
    _run_attack("T16_55_R3_B08ab_audit_nonempty_diffs_and_zero_mib", _m55)

    def _m56(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["stage"] = "D1.3_STEP_2_REAL_Y"
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_56_R3_B08c_summary_stage_drift", _m56)

    def _m57(d: Path) -> None:
        (d / "commands.txt").unlink()
        (d / "src/run_d13_base30.py").unlink()
        write_canonical_json(d / "ARTIFACT_MANIFEST.json", build_artifact_manifest(d))
    _run_attack("T16_57_R3_B10_gut_public_package_delete_commands_and_pipeline", _m57)

    def _m58(d: Path) -> None:
        (d / "evidence/__pycache__").mkdir(parents=True, exist_ok=True)
        (d / "evidence/__pycache__/leak.parquet").write_bytes(b"PAR1/" + b"Users/leak")
    _run_attack("T16_58_R3_B12_hide_leak_parquet_in_evidence_pycache", _m58)

    # 59..74: Close all Round-4 Swarm R2 Group-B bypass vectors (B01a..B12e)
    def _m59(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["aggregation_60m"]["active_60m_full_2child_buckets"] = EXPECTED_60M_ACTIVE_BARS
        s["aggregation_60m"]["active_60m_tail_1child_buckets"] = 0
        s["aggregation_60m"]["tail_1child_reason_counts"] = {}
        s["aggregation_60m"]["bridge_30m_to_60m_active"]["tail_1child_buckets"] = 0
        s["aggregation_60m"]["bridge_30m_to_60m_active"]["midnight_straddle_30m_inactive_in_active_60m"] += 3781
        for sym in D10_SYMBOLS:
            sb = s["aggregation_60m"]["by_symbol"][sym]
            sb["active_60m_full_2child_buckets"] = sb["reagg_60m_active_bars"]
            sb["active_60m_tail_1child_buckets"] = 0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_59_R4_B01a_wipe_tails_blow_straddles", _m59)

    def _m60(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["conservation"]["expected_slots_halt"] = s["conservation"]["expected_slots_normal_closure"]
        s["conservation"]["expected_slots_normal_closure"] = 0
        s["private_table_bindings"]["expected_slots"]["conservation_summary"]["halt"] = s["conservation"]["expected_slots_halt"]
        s["private_table_bindings"]["expected_slots"]["conservation_summary"]["normal_closure"] = 0
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["expected_slots"]["conservation_summary"] = dict(s["private_table_bindings"]["expected_slots"]["conservation_summary"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_60_R4_B02_fabricate_expected_slots_halt", _m60)

    def _m61(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["conservation"]["observed_bad_rows"] = s["conservation"]["observed_post_main_rows"]
        s["conservation"]["observed_post_main_rows"] = 0
        s["private_table_bindings"]["observed_bars"]["conservation_summary"]["bad"] = s["conservation"]["observed_bad_rows"]
        s["private_table_bindings"]["observed_bars"]["conservation_summary"]["post_main"] = 0
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["observed_bars"]["conservation_summary"] = dict(s["private_table_bindings"]["observed_bars"]["conservation_summary"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_61_R4_B03_zero_post_main_rows_into_bad", _m61)

    def _m62(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        z = {"count": 331, "min": 0.0, "p05": 0.0, "p25": 0.0, "p50": 0.0, "p75": 0.0, "p95": 0.0, "max": 0.0, "mean": 0.0}
        s["ma_coverage"]["primary"]["by_segment_distribution"]["all_11_value_rate_quantiles"] = dict(z)
        s["ma_coverage"]["primary"]["by_segment_distribution"]["ma600_value_rate_quantiles"] = dict(z)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_62_R4_B04_zero_by_segment_distribution", _m62)

    def _m63(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["event_type_counts"]["UPGRADE"] -= 50
        s["relay_summary"]["event_type_counts"]["RE_READY"] += 50
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_63_R4_B06a_relay_re_ready_without_downgrade", _m63)

    def _m64(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["first_ready_active_bar_offset_quantiles_by_tier"]["MA300_600"] = {"count": 328, "min": 0.0, "p05": 0.0, "p25": 0.0, "p50": 0.0, "p75": 0.0, "p95": 0.0, "max": 0.0, "mean": 0.0}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_64_R4_B06b_zero_ma300_600_first_ready_offsets", _m64)

    def _m65(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["static_cost_table_d10"]["CZCE.OI"]["tick"] = 1000.0
        s["me_profile"]["static_cost_table_d10"]["CZCE.OI"]["fee_intraday_ticks"] = 500.0
        s["me_profile"]["static_cost_table_d10"]["CZCE.OI"]["fee_overnight_ticks"] = 500.0
        s["me_profile"]["static_cost_table_d10"]["CZCE.OI"]["fee_max_ticks"] = 500.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_65_R4_B07a_forge_static_cost_table", _m65)

    def _m66(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["overall"]["cost_1t_over_atr14_raw_quantiles"]["p50"] = 0.077
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_66_R4_B07b_overall_p50_outside_fold_bracket", _m66)

    def _m67(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["by_fold"]["train_2016_2019"]["atr14_raw_quantiles"]["max"] = 10000.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_67_R4_B08a_train_atr14_max_exceeds_years", _m67)

    def _m68(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["atr_safe_audit"]["overall"]["raw_restored_unlocked_bars"] = 10000
        s["atr_safe_audit"]["overall"]["status_counts"]["RAW_RESTORED_UNLOCKED"] = 10000
        s["atr_safe_audit"]["overall"]["status_counts"]["RAW_NORMAL"] -= 9981
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_68_R4_B09a_atr_unlocked_exceeds_lock_bars", _m68)

    def _m69(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        mx = s["atr_safe_audit"]["unprotected_vs_protected_comparison"]["raw_atr14_quantiles"]["max"]
        for k in ("min", "p05", "p25", "p50", "p75", "p95", "max", "mean"):
            s["atr_safe_audit"]["unprotected_vs_protected_comparison"]["safe_atr14_quantiles"][k] = mx
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_69_R4_B09c_safe_atr14_all_max_impossible_lift", _m69)

    def _m70(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        ov = s["time_block_summary"]["schemes"]["calendar_day_3d"]["overall"]
        ov["blocks_with_all_10_symbols"] = 0
        for k in ("min", "p10", "p25", "p50", "p75", "p90", "max", "mean"):
            ov["common_symbols_per_block_quantiles"][k] = 1.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_70_R4_B10a_tb_bipartite_symbol_count_mismatch", _m70)

    def _m71(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_fold"]["val_2020"]["incomplete_tail_blocks"] = 1
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_71_R4_B10c_tb_interior_fold_tail_nonzero", _m71)

    def _m72(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for sc_n in ("val_2023", "overall"):
            for r_k in ("same_contract_first_rejects", "dom_window_first_rejects"):
                e = s["maturity_bounds"]["by_scope"][sc_n]["horizons"]["H32"]["main"][r_k]
                e["REJ_MAT_02_CONTRACT_END"] += e["REJ_MAT_01_DATA_CUTOFF_2024"]
                e["REJ_MAT_01_DATA_CUTOFF_2024"] = 0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_72_R4_B11a_maturity_reject_non_monotonic", _m72)

    def _m73(d: Path) -> None:
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["guard_access_audit"]["counts_by_stage"]["process_331_segments"]["DENY:open_forbidden_2024"] = 999
        write_canonical_json(d / "evidence/audit.json", a)
        _resign_report_and_manifest(d)
    _run_attack("T16_73_R4_B12a_guard_deny_event_in_counts", _m73)

    def _m74(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["engineering_self_report_verdict"] = "INVALID"
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_74_R4_B12e_invalid_verdict_returns_pass", _m74)

    # 75..94: Close all Round-5 Swarm R2 Group-B bypass vectors (B01..B14c)
    def _m75(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for fn_m in ("train_2016_2019", "val_2020", "val_2021", "val_2022"):
            nd = s["maturity_bounds"]["by_scope"][fn_m]
            tot = nd["total_decision_bars"]
            for h in ("H4", "H8", "H16", "H32"):
                for tag in ("main", "buffered_plus4"):
                    e = nd["horizons"][h][tag]
                    e["same_contract_fold_mature"] = 0
                    e["same_contract_fold_mature_rate"] = 0.0
                    e["same_contract_first_rejects"] = {"REJ_MAT_01_DATA_CUTOFF_2024": 0, "REJ_MAT_02_CONTRACT_END": 0, "REJ_MAT_03_FOLD_BOUNDARY": tot}
                    e["dom_window_fold_mature"] = 0
                    e["dom_window_fold_mature_rate"] = 0.0
                    e["dom_window_first_rejects"] = {"REJ_MAT_01_DATA_CUTOFF_2024": 0, "REJ_MAT_02_CONTRACT_END": 0, "REJ_MAT_03_ROLLOVER_DOM_END": 0, "REJ_MAT_04_FOLD_BOUNDARY": tot}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_75_R5_B01_wipe_maturity_into_fold_boundary", _m75)

    def _m76(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in (s["ma_coverage"]["primary"]["overall"], s["ma_coverage"]["primary"]["by_symbol"]["CZCE.OI"], s["ma_coverage"]["primary"]["by_year"]["2016"], s["ma_coverage"]["primary"]["by_fold"]["train_2016_2019"]):
            den = nd["total_decision_bars"]
            for lvl in ("ma_history32_ready", "ma_d1_history32_ready"):
                nd["by_ma"]["MA3"][lvl]["count"] += 10
                nd["by_ma"]["MA3"][lvl]["rate"] = round(nd["by_ma"]["MA3"][lvl]["count"] / den, 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_76_R5_B02_ma3_d1_neq_ma35_val_same_T35", _m76)

    def _m77(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        q = {"count": 331, "min": 0.95, "p05": 0.95, "p25": 0.955, "p50": 0.95855, "p75": 0.96, "p95": 0.96, "max": 0.96, "mean": 0.95855}
        s["ma_coverage"]["primary"]["by_segment_distribution"]["all_11_value_rate_quantiles"] = dict(q)
        s["ma_coverage"]["primary"]["by_segment_distribution"]["ma600_value_rate_quantiles"] = dict(q)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_77_R5_B03_seg_dist_contradicts_sym_and_unreached", _m77)

    def _m78(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        la = s["ma_coverage"]["primary"]["loss_attribution_for_non_all_11_value_bars"]
        la["initial_short_history_loss"] = la["total_non_all_11_bars"]
        la["rollover_warmup_loss"] = 0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_78_R5_B04_loss_attr_initial_gt_10x599_zero_rollover", _m78)

    def _m79(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for p in MA_PERIODS:
            e = s["ma_coverage"]["warmup_sensitivity_2016"]["by_ma_d2"][f"MA{p}"]
            e["primary_first_ready_close_ts"] = 1483228799
            e["sensitivity_first_ready_close_ts"] = 1483228799
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_79_R5_B05_sens2016_1sec_crowding", _m79)

    def _m80(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["first_ready_active_bar_offset_quantiles_by_tier"]["MA3_5_10"] = {
            "count": 331, "min": 1000.0, "p05": 1000.0, "p25": 1050.0, "p50": 1050.0, "p75": 1050.0, "p95": 1100.0, "max": 1100.0, "mean": 1050.0,
        }
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_80_R5_B06a_relay_offset_sum_exceeds_non_ready", _m80)

    def _m81(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["event_type_counts"]["UPGRADE"] = 100000
        s["relay_summary"]["total_relay_events"] = 100331
        s["private_table_bindings"]["relay_events"]["row_count"] = 100331
        s["private_table_bindings"]["relay_events"]["unique_key_count"] = 100331
        s["private_table_bindings"]["relay_events"]["conservation_summary"]["total_events"] = 100331
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["relay_events"] = dict(s["private_table_bindings"]["relay_events"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_81_R5_B06b_relay_upgrade_100k_zero_downgrade", _m81)

    def _m82(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in [s["me_profile"]["overall"]] + list(s["me_profile"]["by_symbol"].values()) + list(s["me_profile"]["by_year"].values()) + list(s["me_profile"]["by_fold"].values()):
            for qk in ("bg_r0_ratio_quantiles", "bg_r1_ratio_quantiles"):
                for k in ("min", "p05", "p25", "p50", "p75", "p95", "max", "mean"):
                    nd[qk][k] = 0.4
            for k in ("min", "p05", "p25", "p50", "p75", "p95", "max", "mean"):
                nd["bg_r2_ratio_quantiles"][k] = 0.0
                nd["bg_r0_to_2_ratio_quantiles"][k] = 0.8
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_82_R5_B07_me_bg_disjoint_partition_gt_1", _m82)

    def _m83(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        oi = s["me_profile"]["by_symbol"]["CZCE.OI"]
        oi["cost_1t_over_atr14_raw_quantiles"]["p50"] = 0.007
        oi["cost_2t_over_atr14_raw_quantiles"]["p50"] = round(0.007 * (2.0 + 0.412) / (1.0 + 0.412), 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_83_R5_B08_cost_atr14_inverse_order_stat_break", _m83)

    def _m84(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        lh = s["me_profile"]["by_symbol"]["DCE.lh"]
        den = lh["total_decision_bars"]
        ins = lh["conflict_counts"]["INSUFFICIENT_HISTORY_BG"]["count"]
        lh["conflict_counts"]["INSUFFICIENT_HISTORY_BG"] = {"count": 0, "rate": 0.0}
        lh["conflict_counts"]["LIMIT_LOCK_IN_WINDOW_CONFLICT"] = {"count": ins, "rate": round(ins / den, 8)}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_84_R5_B09b_dce_lh_zero_insuff_bg_conflict", _m84)

    def _m85(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        sq = s["atr_safe_audit"]["unprotected_vs_protected_comparison"]["safe_atr14_quantiles"]
        rq = s["atr_safe_audit"]["unprotected_vs_protected_comparison"]["raw_atr14_quantiles"]
        sq["p05"], sq["p25"], sq["p50"], sq["p75"], sq["p95"] = rq["p25"], rq["p50"], rq["p75"], rq["p95"], rq["max"]
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_85_R5_B10_atr_safe_full_quartile_shift_24_hits", _m85)

    def _m86(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        bsq = s["time_block_summary"]["schemes"]["calendar_day_3d"]["overall"]["block_size_quantiles"]
        for k in ("p10", "p25", "p50", "p75", "p90"):
            bsq[k] = bsq["min"]
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_86_R5_B11a_tb_quantile_mean_impossible", _m86)

    def _m87(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_fold"]["val_2020"]["block_size_quantiles"]["max"] = 20000.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_87_R5_B11b_tb_fold_max_exceeds_overall", _m87)

    def _m88(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["overall"]["empty_block_gap_runs"] = {
            "empty_gap_count": 1, "p50": 1.0, "p90": 1.0, "max": 1,
        }
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_88_R5_B11d_tb_gap_runs_1x1_for_59_empty", _m88)

    def _m89(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["unified_trading_date_first"] = "2023-12-29"
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_89_R5_B11e_tb_1day_span_for_1945_tds", _m89)

    def _m90(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        db = s["private_table_bindings"]["decision_base"]
        db["columns"].append("volume")
        db["dtypes"].append("float64")
        db["column_count"] = len(db["columns"])
        db["null_counts"]["volume"] = 0
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["decision_base"] = dict(db)
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_90_R5_B12a_inject_volume_col_in_private_table_binding", _m90)

    def _m91(d: Path) -> None:
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["budget"]["wall_minutes"] = 0.0001
        a["budget"]["cpu_core_hours"] = 70.0
        write_canonical_json(d / "evidence/audit.json", a)
        _resign_report_and_manifest(d)
    _run_attack("T16_91_R5_B13a_budget_70_core_hours_in_6ms", _m91)

    def _m92(d: Path) -> None:
        ch = canonical_loads((d / "evidence/checks.json").read_bytes())
        ch["checks"][0]["detail"] = "segments=0"
        write_canonical_json(d / "evidence/checks.json", ch)
        _resign_report_and_manifest(d)
    _run_attack("T16_92_R5_B13c_falsify_checks_json_detail", _m92)

    def _m93(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["conservation"]["real_sharpe"] = 3.5
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_93_R5_B14a_inject_real_sharpe_nested_dict", _m93)

    def _m94(d: Path) -> None:
        (d / "DELIVERY.json").write_text(json.dumps({"note": "/" + "Users/victim/secret", "real_auc": 0.99}), encoding="utf-8")
    _run_attack("T16_94_R5_B14b_external_review_file_privacy_leak", _m94)

    # 95..115: Close all Round-6 Swarm R2 Group-B bypass vectors (B01..B14)
    def _m95(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for sc_n in ("overall",) + FOLD_NAMES:
            nd = s["maturity_bounds"]["by_scope"][sc_n]
            tot = nd["total_decision_bars"]
            for h in ("H4", "H8", "H16", "H32"):
                for tag in ("main", "buffered_plus4"):
                    e = nd["horizons"][h][tag]
                    e["same_contract_fold_mature"] = tot
                    e["same_contract_fold_mature_rate"] = 1.0
                    e["same_contract_first_rejects"] = {k: 0 for k in SAME_CONTRACT_REJECT_REASONS}
                    e["dom_window_fold_mature"] = tot
                    e["dom_window_fold_mature_rate"] = 1.0
                    e["dom_window_first_rejects"] = {k: 0 for k in DOM_WINDOW_REJECT_REASONS}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_95_R6_B01_forge_100pct_maturity_zero_rejects", _m95)

    def _m96(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        pre = s["conservation"]["observed_own_pre_main_rows"]
        s["conservation"]["observed_own_pre_main_rows"] = 0
        s["conservation"]["observed_own_pre_main_ge2016_rows"] = 0
        s["conservation"]["observed_post_main_rows"] += pre
        ob = s["private_table_bindings"]["observed_bars"]["conservation_summary"]
        ob["own_pre_main"] = 0
        ob["own_pre_main_ge2016"] = 0
        ob["post_main"] += pre
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["observed_bars"]["conservation_summary"] = dict(ob)
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_96_R6_B02_zero_pre_main_contradicts_ma600_bar0", _m96)

    def _m97(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        la = s["ma_coverage"]["primary"]["loss_attribution_for_non_all_11_value_bars"]
        la["gap_reset_loss"] = 1
        la["initial_short_history_loss"] = la["total_non_all_11_bars"] - 1
        la["rollover_warmup_loss"] = 0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_97_R6_B03a_gap_reset_1_master_switch_bypass", _m97)

    def _m98(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        la = s["ma_coverage"]["primary"]["loss_attribution_for_non_all_11_value_bars"]
        la["late_publish_loss"] = la["total_non_all_11_bars"]
        la["initial_short_history_loss"] = 0
        la["rollover_warmup_loss"] = 0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_98_R6_B03b_nonzero_late_publish_loss_in_archive", _m98)

    def _m99(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["event_type_counts"]["UPGRADE"] = 1
        s["relay_summary"]["total_relay_events"] = 332
        s["private_table_bindings"]["relay_events"]["row_count"] = 332
        s["private_table_bindings"]["relay_events"]["unique_key_count"] = 332
        s["private_table_bindings"]["relay_events"]["conservation_summary"]["total_events"] = 332
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["relay_events"] = dict(s["private_table_bindings"]["relay_events"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_99_R6_B04a_relay_upgrade_1_below_pigeonhole_lb", _m99)

    def _m100(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["event_type_counts"]["UPGRADE"] = 1655
        s["relay_summary"]["total_relay_events"] = 1986
        s["private_table_bindings"]["relay_events"]["row_count"] = 1986
        s["private_table_bindings"]["relay_events"]["unique_key_count"] = 1986
        s["private_table_bindings"]["relay_events"]["conservation_summary"]["total_events"] = 1986
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["relay_events"] = dict(s["private_table_bindings"]["relay_events"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_100_R6_B04b_relay_upgrade_1655_above_pigeonhole_ub", _m100)

    def _m101(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["roll_step_downs_total"] = 0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_101_R6_B04a_relay_roll_step_downs_zero_impossible", _m101)

    def _m102(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        ov = s["me_profile"]["overall"]
        den = ov["total_decision_bars"]
        ov["conflict_counts"]["NONE"]["count"] -= 50000
        ov["conflict_counts"]["NONE"]["rate"] = round(ov["conflict_counts"]["NONE"]["count"] / den, 8)
        ov["conflict_counts"]["OVERLAP_BG_DORMANT_AND_LOCAL_QUIET"] = {"count": 50000, "rate": round(50000 / den, 8)}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_102_R6_B05_me_overlap_50k_when_dormant_zero", _m102)

    def _m103(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in (s["me_profile"]["overall"], s["me_profile"]["by_symbol"]["CZCE.OI"], s["me_profile"]["by_year"]["2020"], s["me_profile"]["by_fold"]["val_2020"]):
            ct = nd["cross_tab_dormant_x_local_quiet"]
            ct["dormant=UNKNOWN|local_quiet=UNKNOWN"] -= 5
            ct["dormant=FALSE|local_quiet=FALSE"] -= 5
            ct["dormant=UNKNOWN|local_quiet=FALSE"] = 5
            ct["dormant=FALSE|local_quiet=UNKNOWN"] = ct.get("dormant=FALSE|local_quiet=UNKNOWN", 0) + 5
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_103_R6_B06a_me_crosstab_impossible_unknown_false", _m103)

    def _m104(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        oi = s["me_profile"]["by_symbol"]["CZCE.OI"]
        den = oi["total_decision_bars"]
        oi["conflict_counts"]["LIMIT_LOCK_IN_WINDOW_CONFLICT"]["count"] -= 10
        oi["conflict_counts"]["LIMIT_LOCK_IN_WINDOW_CONFLICT"]["rate"] = round(oi["conflict_counts"]["LIMIT_LOCK_IN_WINDOW_CONFLICT"]["count"] / den, 8)
        oi["conflict_counts"]["ZERO_BG_MEDIAN_DENOM"] = {"count": 10, "rate": round(10 / den, 8)}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_104_R6_B06b_me_fabricated_zero_bg_median_denom", _m104)

    def _m105(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in (s["me_profile"]["overall"], s["me_profile"]["by_symbol"]["CZCE.OI"], s["me_profile"]["by_year"]["2022"], s["me_profile"]["by_fold"]["val_2022"]):
            nd["bg_net_disp_atr60_quantiles"]["max"] = 1000000.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_105_R6_B07a_bg_net_disp_atr60_1M_exceeds_ratio", _m105)

    def _m106(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for y in YEAR_STRS:
            s["me_profile"]["by_year"][y]["max_consecutive_flat_bars"] = 1
        for f in FOLD_NAMES:
            s["me_profile"]["by_fold"][f]["max_consecutive_flat_bars"] = 1
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_106_R6_B07b_max_consec_flat_1_all_years_vs_67", _m106)

    def _m107(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["atr_safe_audit"]["by_year"]["2022"]["max_consecutive_floor_hit_bars"] = 1
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_107_R6_B08a_atr_max_consec_year_mismatch_vs_overall", _m107)

    def _m108(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["atr_safe_audit"]["overall"]["floor_lift_ratio_safe_over_raw_when_hit"] = {
            "count": 2, "min": 1.0, "p05": 1.0, "p25": 1.0, "p50": 1.0, "p75": 1.0, "p95": 1.0, "max": 1.0, "mean": 1.0,
        }
        s["atr_safe_audit"]["by_symbol"]["SHFE.ni"]["floor_lift_ratio_safe_over_raw_when_hit"] = dict(s["atr_safe_audit"]["overall"]["floor_lift_ratio_safe_over_raw_when_hit"])
        s["atr_safe_audit"]["by_year"]["2019"]["floor_lift_ratio_safe_over_raw_when_hit"] = dict(s["atr_safe_audit"]["overall"]["floor_lift_ratio_safe_over_raw_when_hit"])
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_108_R6_B08b_atr_floor_lift_ratio_eq_1_not_strict", _m108)

    def _m109(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_symbol"]["SHFE.ni"]["block_size_quantiles"]["max"] = 20000.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_109_R6_B09a_tb_sym_bsq_max_20000_exceeds_overall", _m109)

    def _m110(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_symbol"]["CZCE.OI"]["straddling_blocks"] = 10
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_symbol"]["CZCE.OI"]["strict_interior_blocks"] -= 10
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_110_R6_B09b_tb_sym_straddling_exceeds_overall", _m110)

    def _m111(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["night_attribution_counts"] = {"DAYTIME_EXACT_TD": s["conservation"]["decision_base_rows"]}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_111_R6_B09c_tb_daytime_exceeds_physical_capacity", _m111)

    def _m112(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        ru = s["ma_coverage"]["warmup_sensitivity_2016"]["by_symbol_2016"]["SHFE.ru"]
        ru["MA300"]["primary_first_ready_close_ts"] = ru["MA600"]["primary_first_ready_close_ts"] - 1
        ru["MA300"]["sensitivity_first_ready_close_ts"] = ru["MA600"]["sensitivity_first_ready_close_ts"] - 1
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_112_R6_B10_sens2016_sym_300_bars_in_1_sec", _m112)

    def _m113(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["private_table_bindings"]["me_raw_metrics"]["null_counts"]["tr_raw"] = 126
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["me_raw_metrics"]["null_counts"]["tr_raw"] = 126
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_113_R6_B11_tr_raw_nulls_126_exceeds_streak1_cap", _m113)

    def _m114(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["aggregation_60m"]["tail_1child_reason_counts"] = {
            "SESSION_TAIL_1X30M_CLOSE_99:99_SUBBARS_9999": s["aggregation_60m"]["active_60m_tail_1child_buckets"],
        }
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_114_R6_B13_tail_reason_impossible_clock_99_99", _m114)

    def _m115(d: Path) -> None:
        (d / "REDTEAM_PRIOR_SEAL.json").write_text(
            json.dumps({
                "work_order": WORK_ORDER_ID,
                "sealed_at_utc": "2026-12-20T18:59:30Z",
                "first_opened_utc": "2026-12-20T18:59:43Z",
                "frozen_contract_sha256": {ADDENDUM_D13_REL: "0" * 64},
                "counterexamples": [{}, {}, {}],
                "prior_seal_payload_sha256": "0" * 64,
                "final_verdict": "REDTEAM_FAIL",
            }),
            encoding="utf-8",
        )
    _run_attack("T16_115_R6_B14_tampered_external_prior_seal_fail", _m115)

    # Round-7 R2 adversarial bypasses (B01..B21)
    def _m116(d: Path) -> None:
        sc = canonical_loads((d / "SCOPE.json").read_bytes())
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        sc["protocol_hash"] = s["protocol_hash"] = a["protocol_hash"] = "0" * 64
        write_canonical_json(d / "SCOPE.json", sc)
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_116_R7_B01_forge_protocol_hash_zero", _m116)

    def _m117(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["event_type_counts"]["DOWNGRADE"] = 1
        s["relay_summary"]["event_type_counts"]["UPGRADE"] = 1660
        s["relay_summary"]["total_relay_events"] = 1992
        s["relay_summary"]["roll_step_downs_total"] = 0
        for t in ("MA3_5_10", "MA20_35", "MA50_60", "MA120_168", "MA300_600"):
            cnt = s["relay_summary"]["first_ready_active_bar_offset_quantiles_by_tier"][t]["count"]
            s["relay_summary"]["first_ready_active_bar_offset_quantiles_by_tier"][t] = {
                "count": cnt, "min": 0.0, "p05": 0.0, "p25": 0.0, "p50": 0.0, "p75": 0.0, "p95": 0.0, "max": 0.0, "mean": 0.0,
            }
        s["private_table_bindings"]["relay_events"]["row_count"] = 1992
        s["private_table_bindings"]["relay_events"]["unique_key_count"] = 1992
        s["private_table_bindings"]["relay_events"]["conservation_summary"]["total_events"] = 1992
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["relay_events"] = dict(s["private_table_bindings"]["relay_events"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_117_R7_B02_downgrade1_master_switch_relay_wipe", _m117)

    def _m118(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["conservation"]["observed_own_pre_main_lt2016_rows"] = 1
        s["conservation"]["observed_own_pre_main_ge2016_rows"] -= 1
        s["private_table_bindings"]["observed_bars"]["conservation_summary"]["own_pre_main_lt2016"] = 1
        s["private_table_bindings"]["observed_bars"]["conservation_summary"]["own_pre_main_ge2016"] -= 1
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["observed_bars"] = dict(s["private_table_bindings"]["observed_bars"])
        write_canonical_json(d / "evidence/audit.json", a)
        s16 = s["ma_coverage"]["warmup_sensitivity_2016"]
        s16["truncated_pre_2016_own_warmup_bars"] = 1
        for blk in ("by_ma_value", "by_ma_d2", "by_pair_value"):
            for ent in s16[blk].values():
                if ent["primary_first_ready_close_ts"] is not None:
                    ent["primary_first_ready_close_ts"] = D_START_2016_SHANGHAI_SEC
                    ent["sensitivity_first_ready_close_ts"] = D_START_2016_SHANGHAI_SEC
                    ent["first_ready_delay_sec"] = 0
        for sd in s16["by_symbol_2016"].values():
            for mk in ("MA300", "MA600", "P_300_600"):
                if sd[mk]["primary_first_ready_close_ts"] is not None:
                    sd[mk]["primary_first_ready_close_ts"] = D_START_2016_SHANGHAI_SEC
                    sd[mk]["sensitivity_first_ready_close_ts"] = D_START_2016_SHANGHAI_SEC
                    sd[mk]["first_ready_delay_sec"] = 0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_118_R7_B03_lt2016_1_disarms_sens2016_timestamps", _m118)

    def _m119(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["conservation"]["observed_own_pre_main_lt2016_rows"] = 50
        s["conservation"]["observed_own_pre_main_ge2016_rows"] -= 50
        s["private_table_bindings"]["observed_bars"]["conservation_summary"]["own_pre_main_lt2016"] = 50
        s["private_table_bindings"]["observed_bars"]["conservation_summary"]["own_pre_main_ge2016"] -= 50
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["observed_bars"] = dict(s["private_table_bindings"]["observed_bars"])
        write_canonical_json(d / "evidence/audit.json", a)
        s16 = s["ma_coverage"]["warmup_sensitivity_2016"]
        s16["truncated_pre_2016_own_warmup_bars"] = 50
        den16 = s16["decision_bars_2016"]
        for p in (35, 50, 60, 120, 168, 300, 600):
            ent = s16["by_ma_value"][f"MA{p}"]
            ent["sensitivity_count"] -= 50
            ent["diff_count"] = ent["primary_count"] - ent["sensitivity_count"]
            ent["sensitivity_rate"] = round(ent["sensitivity_count"] / den16, 8)
            ent["diff_rate"] = round(ent["primary_rate"] - ent["sensitivity_rate"], 8)
        for pn, mp in (("P_20_35", "MA35"), ("P_50_60", "MA60"), ("P_120_168", "MA168"), ("P_300_600", "MA600")):
            s16["by_pair_value"][pn] = dict(s16["by_ma_value"][mp])
        oi16 = s16["by_symbol_2016"]["CZCE.OI"]
        sden = oi16["decision_bars_2016"]
        for mk in ("MA300", "MA600", "P_300_600"):
            oi16[mk]["sensitivity_count"] -= 50
            oi16[mk]["diff_count"] = oi16[mk]["primary_count"] - oi16[mk]["sensitivity_count"]
            oi16[mk]["sensitivity_rate"] = round(oi16[mk]["sensitivity_count"] / sden, 8)
            oi16[mk]["diff_rate"] = round(oi16[mk]["primary_rate"] - oi16[mk]["sensitivity_rate"], 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_119_R7_B04_sens2016_unified_T36_gt_T35_inversion", _m119)

    def _m120(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["aggregation_60m"]["by_symbol"]["DCE.lh"]["active_60m_full_2child_buckets"] -= 10
        s["aggregation_60m"]["by_symbol"]["DCE.lh"]["active_60m_tail_1child_buckets"] += 10
        s["aggregation_60m"]["by_symbol"]["CZCE.OI"]["active_60m_full_2child_buckets"] += 10
        s["aggregation_60m"]["by_symbol"]["CZCE.OI"]["active_60m_tail_1child_buckets"] -= 10
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_120_R7_B05_non_post_midnight_symbol_straddle_swap", _m120)

    def _m121(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for sk_t in ("calendar_day_30d", "sync_30d_compat"):
            s["time_block_summary"]["schemes"][sk_t]["overall"]["block_size_quantiles"]["max"] = 20000
            s["time_block_summary"]["schemes"][sk_t]["overall"]["descriptive_concentration"]["N_concentration"] = 50.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_121_R7_B06_tb_cal30d_overall_bsq_max_20000", _m121)

    def _m122(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        f21 = s["time_block_summary"]["schemes"]["calendar_day_5d"]["by_fold"]["val_2021"]
        g21 = f21["non_empty_blocks_G"]
        f21["blocks_with_all_10_symbols"] = g21 - 1
        f21["common_symbols_per_block_quantiles"] = {
            "count": g21, "min": 1, "p10": 1.0, "p25": 1.0, "p50": 1.0, "p75": 1.0, "p90": 1.0, "max": 10, "mean": round((g21 - 1 + 10) / g21, 6),
        }
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_122_R7_B07_tb_fold_all10_vs_csq_mean_contradiction", _m122)

    def _m123(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["overall"]["empty_block_gap_runs"] = {
            "empty_gap_count": 37, "p50": 3.0, "p90": 3.0, "max": 3,
        }
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_123_R7_B08_tb_gap_runs_p50_sum_gt_empty_blocks", _m123)

    def _m124(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in (s["me_profile"]["overall"], s["me_profile"]["by_symbol"]["DCE.lh"], s["me_profile"]["by_year"]["2022"], s["me_profile"]["by_fold"]["val_2022"]):
            nd["max_consecutive_flat_bars"] = 5000
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_124_R7_B09_me_max_flat_5000_vs_bg_r0_max", _m124)

    def _m125(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["by_symbol"]["DCE.lh"]["bg_r0_to_2_ratio_quantiles"]["max"] = 0.80
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_125_R7_B10_me_bg_r0_to_2_max_gt_component_sum", _m125)

    def _m126(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["by_symbol"]["SHFE.ni"]["me_bg_quantiles"]["p05"] = 0.9875
        s["me_profile"]["by_symbol"]["SHFE.ni"]["me_bg_quantiles"]["p25"] = 0.9875
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_126_R7_B11_me_bg_p25_lt_1_while_r0_p95_r1_max_0", _m126)

    def _m127(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd, add_k in (
            (s["me_profile"]["overall"], 4000),
            (s["me_profile"]["by_symbol"]["DCE.lh"], 4000),
            (s["me_profile"]["by_year"]["2022"], 2000),
            (s["me_profile"]["by_fold"]["val_2022"], 2000),
            (s["me_profile"]["by_year"]["2023"], 2000),
            (s["me_profile"]["by_fold"]["val_2023"], 2000),
        ):
            den = nd["total_decision_bars"]
            nd["conflict_counts"]["NONE"]["count"] -= add_k
            nd["conflict_counts"]["NONE"]["rate"] = round(nd["conflict_counts"]["NONE"]["count"] / den, 8)
            cur_lw = nd["conflict_counts"].get("LIMIT_LOCK_IN_WINDOW_CONFLICT", {}).get("count", 0) + add_k
            nd["conflict_counts"]["LIMIT_LOCK_IN_WINDOW_CONFLICT"] = {"count": cur_lw, "rate": round(cur_lw / den, 8)}
            for st_f in ("ME_bg_dormant", "me_local_quiet_in_active_bg"):
                nd[st_f]["FALSE"]["count"] -= add_k
                nd[st_f]["FALSE"]["rate"] = round(nd[st_f]["FALSE"]["count"] / den, 8)
                nd[st_f]["UNKNOWN"]["count"] += add_k
                nd[st_f]["UNKNOWN"]["rate"] = round(nd[st_f]["UNKNOWN"]["count"] / den, 8)
            nd["cross_tab_dormant_x_local_quiet"]["dormant=FALSE|local_quiet=FALSE"] -= add_k
            nd["cross_tab_dormant_x_local_quiet"]["dormant=UNKNOWN|local_quiet=UNKNOWN"] = nd["cross_tab_dormant_x_local_quiet"].get("dormant=UNKNOWN|local_quiet=UNKNOWN", 0) + add_k
        for sc in s["time_block_summary"]["schemes"].values():
            sc["overall"]["block_quality_rates"]["me_any_unknown_bars"] += 4000
            sc["by_symbol"]["DCE.lh"]["block_quality_rates"]["me_any_unknown_bars"] += 4000
            sc["by_fold"]["val_2022"]["block_quality_rates"]["me_any_unknown_bars"] += 2000
            sc["by_fold"]["val_2023"]["block_quality_rates"]["me_any_unknown_bars"] += 2000
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_127_R7_B12_dce_lh_4000_lock_window_conflicts_0_locks", _m127)

    def _m128(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        ni = s["atr_safe_audit"]["by_symbol"]["SHFE.ni"]
        sc_a = s["atr_safe_audit"]["by_symbol"]["INE.sc"]
        hits_m = ni["floor_hit_bars"]
        ni["floor_hit_bars"] = 0
        ni["floor_hit_rate"] = 0.0
        ni["max_consecutive_floor_hit_bars"] = 0
        ni["status_counts"]["FLOOR_ACTIVE_HIT"] = 0
        ni["status_counts"]["LOCK_STREAK_RAW_ABOVE_FLOOR"] = ni["status_counts"].get("LOCK_STREAK_RAW_ABOVE_FLOOR", 0) + hits_m
        sc_a["floor_hit_bars"] = hits_m
        sc_a["floor_hit_rate"] = round(hits_m / sc_a["total_decision_bars"], 8)
        sc_a["max_consecutive_floor_hit_bars"] = s["atr_safe_audit"]["overall"]["max_consecutive_floor_hit_bars"]
        sc_a["status_counts"]["FLOOR_ACTIVE_HIT"] = hits_m
        sc_a["status_counts"]["LOCK_STREAK_RAW_ABOVE_FLOOR"] -= hits_m
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_128_R7_B13_atr_safe_hits_relocated_to_INEsc_160x_lift", _m128)

    def _m129(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for tag in ("main", "buffered_plus4"):
            tr = s["maturity_bounds"]["by_scope"]["train_2016_2019"]["horizons"]["H32"][tag]
            v23 = s["maturity_bounds"]["by_scope"]["val_2023"]["horizons"]["H32"][tag]
            tr["dom_window_first_rejects"]["REJ_MAT_03_ROLLOVER_DOM_END"] -= 500
            tr["dom_window_fold_mature"] += 500
            tr["dom_window_fold_mature_rate"] = round(tr["dom_window_fold_mature"] / tr["total_decision_bars"], 8)
            v23["dom_window_first_rejects"]["REJ_MAT_03_ROLLOVER_DOM_END"] += 500
            v23["dom_window_fold_mature"] -= 500
            v23["dom_window_fold_mature_rate"] = round(v23["dom_window_fold_mature"] / v23["total_decision_bars"], 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_129_R7_B14_maturity_dw_concavity_breach", _m129)

    def _m130(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for qk in ("all_11_value_rate_quantiles", "ma600_value_rate_quantiles"):
            s["ma_coverage"]["primary"]["by_segment_distribution"][qk] = {
                "count": 331, "min": 0.0, "p05": 0.90, "p25": 0.96, "p50": 0.96, "p75": 0.96, "p95": 0.98, "max": 1.0, "mean": 0.95855,
            }
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_130_R7_B15_seg_dist_contradicts_relay_246_at_100pct", _m130)

    def _m131(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["static_cost_table_d10"]["CZCE.OI"]["fee_intraday_ticks"] = 0.0
        s["me_profile"]["static_cost_table_d10"]["CZCE.OI"]["fee_overnight_ticks"] = 0.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_131_R7_B16_cost_table_fee_max_neq_max_fi_fo", _m131)

    def _m132(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["private_table_bindings"]["me_raw_metrics"]["null_counts"]["tr_raw"] = 0
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["me_raw_metrics"]["null_counts"]["tr_raw"] = 0
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_132_R7_B17_tr_raw_nulls_0_contradicts_ma3_ma5_d8", _m132)

    def _m133(d: Path) -> None:
        (d / "REDTEAM_PRIOR_SEAL.json").write_text(
            '{"work_order":"D13-G0-BASE30-01","auditor":"Swarm-R1","sealed_at_utc":"a","first_opened_utc":"b",'
            '"frozen_contract_sha256":{"contract/EVOLUTION_ADDENDUM_D1_3.md":"40f61cc11bc8b7db45834b541eea2fb324bdde01b93566ae392cab1d34407447",'
            '"contract/D1_2_1_CLOSE.md":"1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775",'
            '"contract/D1_2_1_ANTIGRAVITY.md":"7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7"},'
            '"counterexamples":[{},{},{}],"prior_seal_payload_sha256":"' + "0" * 64 + '",'
            '"final_verdict":"REDTEAM_FAIL","final_verdict":"REDTEAM_PASS"}',
            encoding="utf-8",
        )
    _run_attack("T16_133_R7_B18_prior_seal_forged_hash_nonISO_dupkey", _m133)

    def _m134(d: Path) -> None:
        m_bytes = (d / "ARTIFACT_MANIFEST.json").read_bytes()
        sc = canonical_loads((d / "SCOPE.json").read_bytes())
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        deliv = {
            "schema_version": "D13_G0_BASE30_DELIVERY_V1",
            "work_order": WORK_ORDER_ID,
            "version": VERSION,
            "stage": STAGE,
            "branch": BRANCH_NAME,
            "required_parent_sha": REQUIRED_PARENT_SHA,
            "card_directory": SANDBOX_REL,
            "engineering_self_report_verdict": "ENGINEERING_PASS_PENDING_L3",
            "scientific_isolation": sc["scientific_isolation"],
            "contracts": {},
            "artifact_manifest": {"path": f"{SANDBOX_REL}/ARTIFACT_MANIFEST.json", "bytes": len(m_bytes), "sha256": sha256_bytes(m_bytes)},
            "review_zip": {"path": f"{SANDBOX_REL}/{WORK_ORDER_ID}_REVIEW.zip", "bytes": 1, "sha256": "0" * 64},
            "public_key_artifacts": {},
            "external_review_artifacts": {},
            "redteam_prior_seal_audit": {"sealed_at_utc": "2026-12-20T18:59:30Z", "first_opened_utc": "2026-12-20T18:59:43Z", "counterexample_count": 3, "verdict": "REDTEAM_FAIL"},
            "key_reconciliation_anchors": {"d10_symbols": 0, "reagg_60m_active_bars": 0},
            "protected_zones": {"all_protected_unchanged": False},
            "budget": a["budget"],
            "private_table_count": 0,
            "offline_replay_commands": [],
            "pending_cloud_l3_review": True,
            "next_authority": "NEXT_NONE",
            "self_exclusion_note": "forged",
        }
        write_canonical_json(d / "DELIVERY.json", deliv)
    _run_attack("T16_134_R7_B19_delivery_json_forged_hashes_and_anchors", _m134)

    def _m135(d: Path) -> None:
        m_obj = canonical_loads((d / "ARTIFACT_MANIFEST.json").read_bytes())
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for rel in sorted([e["path"] for e in m_obj["files"]] + ["ARTIFACT_MANIFEST.json"]):
                zi = zipfile.ZipInfo(filename=rel, date_time=(1980, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = (0o644 & 0xFFFF) << 16
                zf.writestr(zi, (d / rel).read_bytes())
            zf.comment = ("/" + "Users/victim/secret " + "api_" + "key=" + "sk-" + "1234567890abcdef").encode("utf-8")
        polyglot = ("PAR1 /" + "Users/victim/preamble\n").encode("utf-8") + zbuf.getvalue()
        (d / f"{WORK_ORDER_ID}_REVIEW.zip").write_bytes(polyglot)
    _run_attack("T16_135_R7_B20_review_zip_polyglot_preamble_and_comment", _m135)

    def _m136(d: Path) -> None:
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["guard_access_audit"]["counts_by_stage"]["read_forbidden_t5_and_2025"] = {"ALLOW:open_cffex_im_2025_market_data": 999}
        write_canonical_json(d / "evidence/audit.json", a)
        _resign_report_and_manifest(d)
    _run_attack("T16_136_R7_B21_audit_guard_allow_forbidden_domain_event", _m136)

    # Round-8 R2 adversarial bypasses (B01..B20)
    def _m137(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["ma_coverage"]["primary"]["by_symbol"]["CFFEX.IM"] = {"sharpe": 4.2, "pnl_r": 120.5}
        s["me_profile"]["by_year"]["2024"] = {"volume": 999999}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_137_R8_B01_axis_dict_inject_forbidden_t5_and_2024", _m137)

    def _m138(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        big = 1000000000
        s["conservation"]["expected_slots_data_missing"] = big
        s["conservation"]["expected_slots_rows"] += big
        s["me_profile"]["state_counts"]["DATA_MISSING_EXPECTED_SLOTS"] = big
        es = s["private_table_bindings"]["expected_slots"]
        es["row_count"] += big
        es["unique_key_count"] += big
        es["null_counts"]["open_ts"] += big
        es["null_counts"]["close_ts"] += big
        es["conservation_summary"]["data_missing"] = big
        es["conservation_summary"]["total"] += big
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["expected_slots"] = dict(es)
        write_canonical_json(d / "evidence/audit.json", a)
        c = canonical_loads((d / "evidence/checks.json").read_bytes())
        for item in c["checks"]:
            if item["check_id"] == "C07_EXPECTED_SLOTS_CONSERVATION":
                item["detail"] = f"obs={s['conservation']['expected_slots_observed']},miss={big},halt=0,norm={s['conservation']['expected_slots_normal_closure']}"
        write_canonical_json(d / "evidence/checks.json", c)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_138_R8_B02_expected_slots_data_missing_1e9", _m138)

    def _m139(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        add_b = 100000000
        s["conservation"]["observed_own_pre_main_ge2016_rows"] += add_b
        s["conservation"]["observed_own_pre_main_rows"] += add_b
        s["conservation"]["observed_post_main_rows"] += add_b
        s["conservation"]["observed_bars_rows"] += 2 * add_b
        ob = s["private_table_bindings"]["observed_bars"]
        ob["row_count"] += 2 * add_b
        ob["unique_key_count"] += 2 * add_b
        ob["conservation_summary"]["total"] += 2 * add_b
        ob["conservation_summary"]["own_pre_main"] += add_b
        ob["conservation_summary"]["own_pre_main_ge2016"] += add_b
        ob["conservation_summary"]["post_main"] += add_b
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["observed_bars"] = dict(ob)
        a["exposure_summary"]["total_raw_rows_materialized"] += 2 * add_b
        write_canonical_json(d / "evidence/audit.json", a)
        c = canonical_loads((d / "evidence/checks.json").read_bytes())
        for item in c["checks"]:
            if item["check_id"] == "C08_OBSERVED_BARS_CONSERVATION":
                item["detail"] = f"total={s['conservation']['observed_bars_rows']}"
        write_canonical_json(d / "evidence/checks.json", c)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_139_R8_B03_observed_bars_200m_exceeds_spacetime", _m139)

    def _m140(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        oi = s["ma_coverage"]["warmup_sensitivity_2016"]["by_symbol_2016"]["CZCE.OI"]
        sn = s["ma_coverage"]["warmup_sensitivity_2016"]["by_symbol_2016"]["SHFE.sn"]
        for mk, delta in (("MA300", 355), ("MA600", 955), ("P_300_600", 955)):
            for ck, rk in (("primary_count", "primary_rate"), ("sensitivity_count", "sensitivity_rate")):
                oi[mk][ck] += delta
                oi[mk][rk] = round(oi[mk][ck] / oi["decision_bars_2016"], 8)
                sn[mk][ck] -= delta
                sn[mk][rk] = round(sn[mk][ck] / sn["decision_bars_2016"], 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_140_R8_B04_sens2016_czce_oi_100pct_ma600_from_bar0", _m140)

    def _m141(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s16 = s["ma_coverage"]["warmup_sensitivity_2016"]["by_symbol_2016"]
        for src_sym, dst_sym in (("CZCE.OI", "CZCE.SA"), ("DCE.jm", "DCE.lh"), ("DCE.p", "INE.sc"), ("SHFE.ru", "SHFE.sp")):
            s16[src_sym]["decision_bars_2016"] -= 1000
            s16[dst_sym]["decision_bars_2016"] = 1000
            for mk, cnt_t, ts_v in (("MA300", 701, 1458053100), ("MA600", 401, 1460731500), ("P_300_600", 401, 1460731500)):
                for ck, rk in (("primary_count", "primary_rate"), ("sensitivity_count", "sensitivity_rate")):
                    s16[src_sym][mk][ck] -= cnt_t
                    s16[src_sym][mk][rk] = round(s16[src_sym][mk][ck] / s16[src_sym]["decision_bars_2016"], 8)
                    s16[dst_sym][mk][ck] = cnt_t
                    s16[dst_sym][mk][rk] = round(cnt_t / 1000.0, 8)
                s16[dst_sym][mk]["primary_first_ready_close_ts"] = ts_v
                s16[dst_sym][mk]["sensitivity_first_ready_close_ts"] = ts_v
                s16[dst_sym][mk]["first_ready_delay_sec"] = 0
                s16[dst_sym][mk]["diff_count"] = 0
                s16[dst_sym][mk]["diff_rate"] = 0.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_141_R8_B05_sens2016_all10_in_cal30d_block2_vs_train_max9", _m141)

    def _m142(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["event_type_counts"]["DOWNGRADE"] = 18
        s["relay_summary"]["total_relay_events"] += 18
        s["relay_summary"]["roll_step_downs_total"] = 3
        s["ma_coverage"]["primary"]["loss_attribution_for_non_all_11_value_bars"]["gap_reset_loss"] = 18
        s["ma_coverage"]["primary"]["loss_attribution_for_non_all_11_value_bars"]["rollover_warmup_loss"] -= 18
        for t in ("MA3_5_10", "MA20_35", "MA50_60", "MA120_168", "MA300_600"):
            cnt = s["relay_summary"]["first_ready_active_bar_offset_quantiles_by_tier"][t]["count"]
            s["relay_summary"]["first_ready_active_bar_offset_quantiles_by_tier"][t] = {
                "count": cnt, "min": 0.0, "p05": 0.0, "p25": 0.0, "p50": 0.0, "p75": 0.0, "p95": 0.0, "max": 0.0, "mean": 0.0,
            }
        s["private_table_bindings"]["relay_events"]["row_count"] = s["relay_summary"]["total_relay_events"]
        s["private_table_bindings"]["relay_events"]["unique_key_count"] = s["relay_summary"]["total_relay_events"]
        s["private_table_bindings"]["relay_events"]["conservation_summary"]["total_events"] = s["relay_summary"]["total_relay_events"]
        s["private_table_bindings"]["me_raw_metrics"]["null_counts"]["tr_raw"] = 18
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["relay_events"] = dict(s["private_table_bindings"]["relay_events"])
        a["private_output_commitments"]["tables"]["me_raw_metrics"]["null_counts"]["tr_raw"] = 18
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_142_R8_B06_downgrade18_relay_wipe_vs_loss_attr", _m142)

    def _m143(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        ni = s["me_profile"]["by_symbol"]["SHFE.ni"]
        ct = s["me_profile"]["static_cost_table_d10"]["SHFE.ni"]
        rat = (2.0 + ct["fee_max_ticks"] * ct["fee_buffer_mult"]) / (1.0 + ct["fee_max_ticks"] * ct["fee_buffer_mult"])
        for pk, v in (("p05", 0.0085), ("p25", 0.0088), ("p50", 0.0090), ("p75", 0.0120), ("p95", 0.0500)):
            ni["cost_1t_over_atr14_raw_quantiles"][pk] = v
            ni["cost_2t_over_atr14_raw_quantiles"][pk] = round(v * rat, 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_143_R8_B07_shfe_ni_cost_p50_forged_under_z_gt_0", _m143)

    def _m144(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in (s["me_profile"]["overall"], s["me_profile"]["by_symbol"]["SHFE.ni"], s["me_profile"]["by_year"]["2022"], s["me_profile"]["by_fold"]["val_2022"]):
            nd["cost_1t_over_atr14_raw_quantiles"]["count"] -= 5000
            nd["cost_2t_over_atr14_raw_quantiles"]["count"] -= 5000
        s["private_table_bindings"]["me_raw_metrics"]["null_counts"]["cost_1t_over_atr14_raw"] += 5000
        s["private_table_bindings"]["me_raw_metrics"]["null_counts"]["cost_2t_over_atr14_raw"] += 5000
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["me_raw_metrics"] = dict(s["private_table_bindings"]["me_raw_metrics"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_144_R8_B08_shfe_ni_5024_zero_atr14_exceeds_p05_cap", _m144)

    def _m145(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        empty_q = {"count": 0, "min": None, "p05": None, "p25": None, "p50": None, "p75": None, "p95": None, "max": None, "mean": None}
        s["me_profile"]["overall"]["bg_net_disp_atr60_quantiles"] = dict(empty_q)
        for ax in ("by_symbol", "by_year", "by_fold"):
            for nd in s["me_profile"][ax].values():
                nd["bg_net_disp_atr60_quantiles"] = dict(empty_q)
        s["private_table_bindings"]["me_raw_metrics"]["null_counts"]["bg_net_disp_atr60"] = s["conservation"]["decision_base_rows"]
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["me_raw_metrics"] = dict(s["private_table_bindings"]["me_raw_metrics"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_145_R8_B09_bg_net_disp_atr60_wiped_to_zero", _m145)

    def _m146(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        def _shrink(nd: Dict[str, Any]) -> None:
            lq_t = nd["me_local_quiet_in_active_bg"]["TRUE"]["count"]
            nd["median_range_ratio_quantiles"] = (
                {"count": 0, "min": None, "p05": None, "p25": None, "p50": None, "p75": None, "p95": None, "max": None, "mean": None}
                if lq_t == 0 else
                {"count": lq_t, "min": 0.1, "p05": 0.2, "p25": 0.3, "p50": 0.4, "p75": 0.45, "p95": 0.5, "max": 0.5, "mean": 0.35}
            )
        _shrink(s["me_profile"]["overall"])
        for ax in ("by_symbol", "by_year", "by_fold"):
            for nd in s["me_profile"][ax].values():
                _shrink(nd)
        miss_m = s["conservation"]["decision_base_rows"] - s["me_profile"]["overall"]["median_range_ratio_quantiles"]["count"]
        s["private_table_bindings"]["me_raw_metrics"]["null_counts"]["median_range_ratio"] = miss_m
        s["private_table_bindings"]["me_state_evidence"]["null_counts"]["me_local_quiet_raw_numeric"] = miss_m
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["me_raw_metrics"] = dict(s["private_table_bindings"]["me_raw_metrics"])
        a["private_output_commitments"]["tables"]["me_state_evidence"] = dict(s["private_table_bindings"]["me_state_evidence"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_146_R8_B10_median_range_ratio_shrunk_to_lq_true", _m146)

    def _m147(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["overall"]["max_consecutive_flat_bars"] = 0
        for ax in ("by_symbol", "by_year", "by_fold"):
            for nd in s["me_profile"][ax].values():
                nd["max_consecutive_flat_bars"] = 0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_147_R8_B11_max_consecutive_flat_bars_zero_everywhere", _m147)

    def _m148(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        def _zloc(nd: Dict[str, Any]) -> None:
            cnt = nd["me_local_quantiles"]["count"]
            nd["me_local_quantiles"] = {"count": cnt, "min": 0.0, "p05": 0.0, "p25": 0.0, "p50": 0.0, "p75": 0.0, "p95": 0.0, "max": 0.0, "mean": 0.0}
        _zloc(s["me_profile"]["overall"])
        for ax in ("by_symbol", "by_year", "by_fold"):
            for nd in s["me_profile"][ax].values():
                _zloc(nd)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_148_R8_B12_me_local_zero_vs_me_bg_9974", _m148)

    def _m149(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        def _big60(nd: Dict[str, Any]) -> None:
            c60 = nd["atr60_raw_quantiles"]["count"]
            nd["atr60_raw_quantiles"] = {"count": c60, "min": 1e6, "p05": 1e6, "p25": 1e6, "p50": 1e6, "p75": 1e6, "p95": 1e6, "max": 1e6, "mean": 1e6}
            cnd = nd["bg_net_disp_atr60_quantiles"]["count"]
            nd["bg_net_disp_atr60_quantiles"] = {"count": cnd, "min": 0.0, "p05": 0.0, "p25": 0.0, "p50": 0.0, "p75": 0.0, "p95": 0.0, "max": 0.0, "mean": 0.0}
        _big60(s["me_profile"]["overall"])
        for ax in ("by_symbol", "by_year", "by_fold"):
            for nd in s["me_profile"][ax].values():
                _big60(nd)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_149_R8_B13_atr60_raw_1e6_exceeds_atr14_max", _m149)

    def _m150(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in (s["me_profile"]["overall"],) + tuple(s["me_profile"]["by_symbol"].values()) + tuple(s["me_profile"]["by_year"].values()) + tuple(s["me_profile"]["by_fold"].values()):
            cnt = nd["bg_net_disp_ticks_quantiles"]["count"]
            nd["bg_net_disp_ticks_quantiles"] = {"count": cnt, "min": 1e9, "p05": 1e9, "p25": 1e9, "p50": 1e9, "p75": 1e9, "p95": 1e9, "max": 1e9, "mean": 1e9}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_150_R8_B14_bg_net_disp_ticks_1e9_triangle_ineq", _m150)

    def _m151(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd, add_u in (
            (s["atr_safe_audit"]["overall"], 85),
            (s["atr_safe_audit"]["by_symbol"]["SHFE.ni"], 85),
            (s["atr_safe_audit"]["by_year"]["2022"], 72),
            (s["atr_safe_audit"]["by_year"]["2019"], 13),
        ):
            nd["raw_restored_unlocked_bars"] += add_u
            nd["status_counts"]["RAW_RESTORED_UNLOCKED"] += add_u
            nd["status_counts"]["RAW_NORMAL"] -= add_u
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_151_R8_B15_shfe_ni_unlocked_89_contradicts_streak18", _m151)

    def _m152(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        c10 = s["time_block_summary"]["schemes"]["calendar_day_10d"]
        for sym in D10_SYMBOLS:
            c10["by_symbol"][sym]["block_size_quantiles"]["max"] = 300
        c10["overall"]["block_size_quantiles"]["max"] = 2500
        c10["by_fold"]["val_2022"]["block_size_quantiles"]["max"] = 2500
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_152_R8_B16_cal10d_bsq_max_2500_gt_cal20d_1965", _m152)

    def _m153(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        c3 = s["time_block_summary"]["schemes"]["calendar_day_3d"]
        c3["overall"]["straddling_blocks"] = 1
        c3["overall"]["strict_interior_blocks"] -= 1
        c3["by_fold"]["train_2016_2019"]["straddling_blocks"] = 1
        c3["by_fold"]["train_2016_2019"]["strict_interior_blocks"] -= 1
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_153_R8_B17_cal3d_straddling_across_mod3_boundary", _m153)

    def _m154(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["night_attribution_counts"] = {
            "DAYTIME_EXACT_TD": 5784,
            "NIGHT_EVENING_NEXT_TD": 120000,
            "NIGHT_POST_MIDNIGHT_SAME_OR_NEXT_TD": 85818,
        }
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_154_R8_B18_night_attribution_exceeds_clock_capacity", _m154)

    def _m155(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for sc_k in ("val_2020", "overall"):
            ent = s["maturity_bounds"]["by_scope"][sc_k]["horizons"]["H32"]["buffered_plus4"]
            ent["same_contract_fold_mature"] -= 1000
            ent["same_contract_fold_mature_rate"] = round(ent["same_contract_fold_mature"] / ent["total_decision_bars"], 8)
            ent["same_contract_first_rejects"]["REJ_MAT_02_CONTRACT_END"] += 1000
            ent["dom_window_first_rejects"]["REJ_MAT_02_CONTRACT_END"] += 1000
            ent["dom_window_first_rejects"]["REJ_MAT_03_ROLLOVER_DOM_END"] -= 1000
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_155_R8_B19_maturity_val2020_sc_step_drop_gt_D4", _m155)

    def _m156(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for sc in s["time_block_summary"]["schemes"].values():
            lh = sc["by_symbol"]["DCE.lh"]
            lh["total_blocks_in_span"] = lh["non_empty_blocks_G"]
            lh["empty_blocks"] = 0
            lh["empty_block_gap_runs"] = {"empty_gap_count": 0, "p50": 0.0, "p90": 0.0, "max": 0}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_156_R8_B20_dce_lh_by_symbol_global_span_wiped", _m156)

    # Round-9 R2 adversarial bypasses (B01..B15)
    def _m157(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["conservation"]["observed_own_pre_main_lt2016_rows"] = 5000
        s["conservation"]["observed_own_pre_main_ge2016_rows"] -= 5000
        s["private_table_bindings"]["observed_bars"]["conservation_summary"]["own_pre_main_lt2016"] = 5000
        s["private_table_bindings"]["observed_bars"]["conservation_summary"]["own_pre_main_ge2016"] -= 5000
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["observed_bars"] = dict(s["private_table_bindings"]["observed_bars"])
        write_canonical_json(d / "evidence/audit.json", a)
        s16 = s["ma_coverage"]["warmup_sensitivity_2016"]
        s16["truncated_pre_2016_own_warmup_bars"] = 5000
        den16 = s16["decision_bars_2016"]
        for blk in ("by_ma_value", "by_ma_d2", "by_pair_value"):
            for ent in s16[blk].values():
                ent["sensitivity_count"] -= 4995
                ent["diff_count"] = ent["primary_count"] - ent["sensitivity_count"]
                ent["sensitivity_rate"] = round(ent["sensitivity_count"] / den16, 8)
                ent["diff_rate"] = round(ent["primary_rate"] - ent["sensitivity_rate"], 8)
        for sym_k, cut_k in (("CZCE.OI", 830), ("DCE.jm", 830), ("DCE.p", 830), ("SHFE.ni", 835), ("SHFE.ru", 835), ("SHFE.sn", 835)):
            sd = s16["by_symbol_2016"][sym_k]
            sden = sd["decision_bars_2016"]
            for mk in ("MA300", "MA600", "P_300_600"):
                sd[mk]["sensitivity_count"] -= cut_k
                sd[mk]["diff_count"] = sd[mk]["primary_count"] - sd[mk]["sensitivity_count"]
                sd[mk]["sensitivity_rate"] = round(sd[mk]["sensitivity_count"] / sden, 8)
                sd[mk]["diff_rate"] = round(sd[mk]["primary_rate"] - sd[mk]["sensitivity_rate"], 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_157_R9_B01_sens2016_ma3_5007_nonready_exceeds_seg_cap", _m157)

    def _m158(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["event_type_counts"]["DOWNGRADE"] = 1
        s["relay_summary"]["event_type_counts"]["RE_READY"] = 5
        s["relay_summary"]["total_relay_events"] += 6
        s["ma_coverage"]["primary"]["loss_attribution_for_non_all_11_value_bars"]["gap_reset_loss"] = 1
        s["ma_coverage"]["primary"]["loss_attribution_for_non_all_11_value_bars"]["rollover_warmup_loss"] -= 1
        s["relay_summary"]["first_ready_active_bar_offset_quantiles_by_tier"]["MA3_5_10"]["mean"] = round(80.0 / 331.0, 8)
        s["private_table_bindings"]["relay_events"]["row_count"] = s["relay_summary"]["total_relay_events"]
        s["private_table_bindings"]["relay_events"]["unique_key_count"] = s["relay_summary"]["total_relay_events"]
        s["private_table_bindings"]["relay_events"]["conservation_summary"]["total_events"] = s["relay_summary"]["total_relay_events"]
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["relay_events"] = dict(s["private_table_bindings"]["relay_events"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_158_R9_B02_relay_downgrade1_reready5_with_gap_loss1", _m158)

    def _m159(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in (s["me_profile"]["overall"], s["me_profile"]["by_symbol"]["DCE.lh"], s["me_profile"]["by_year"]["2021"], s["me_profile"]["by_fold"]["val_2021"]):
            den = nd["total_decision_bars"]
            nd["ME_bg_dormant"]["UNKNOWN"]["count"] -= 50
            nd["ME_bg_dormant"]["UNKNOWN"]["rate"] = round(nd["ME_bg_dormant"]["UNKNOWN"]["count"] / den, 8)
            nd["ME_bg_dormant"]["FALSE"]["count"] += 50
            nd["ME_bg_dormant"]["FALSE"]["rate"] = round(nd["ME_bg_dormant"]["FALSE"]["count"] / den, 8)
            nd["cross_tab_dormant_x_local_quiet"]["dormant=UNKNOWN|local_quiet=UNKNOWN"] -= 50
            nd["cross_tab_dormant_x_local_quiet"]["dormant=FALSE|local_quiet=UNKNOWN"] = nd["cross_tab_dormant_x_local_quiet"].get("dormant=FALSE|local_quiet=UNKNOWN", 0) + 50
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_159_R9_B03_me_dormant_unknown_lt_insuff_history_bg", _m159)

    def _m160(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        lh = s["me_profile"]["by_symbol"]["DCE.lh"]["median_range_ratio_quantiles"]
        old_m = lh["max"]
        delta_sum = 1e12 - old_m
        for nd in (s["me_profile"]["by_symbol"]["DCE.lh"], s["me_profile"]["by_year"]["2022"], s["me_profile"]["by_fold"]["val_2022"], s["me_profile"]["overall"]):
            q = nd["median_range_ratio_quantiles"]
            q["max"] = 1e12
            q["mean"] = round(q["mean"] + delta_sum / q["count"], 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_160_R9_B04_me_median_range_ratio_max_1e12", _m160)

    def _m161(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        lh = s["me_profile"]["by_symbol"]["DCE.lh"]["atr60_raw_quantiles"]
        old_sum = lh["mean"] * lh["count"]
        new_mean = round(((lh["count"] - 1) * 1.0 + lh["max"]) / lh["count"], 8)
        delta_sum = new_mean * lh["count"] - old_sum
        for k_f in ("min", "p05", "p25", "p50", "p75", "p95"):
            lh[k_f] = 1.0
        lh["mean"] = new_mean
        for nd in (s["me_profile"]["overall"], s["me_profile"]["by_year"]["2022"], s["me_profile"]["by_fold"]["val_2022"]):
            q = nd["atr60_raw_quantiles"]
            q["mean"] = round(q["mean"] + delta_sum / q["count"], 8)
            q["min"] = min(q["min"], 1.0)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_161_R9_B05_dce_lh_atr60_p95_1_below_atr14_min", _m161)

    def _m162(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        lh = s["me_profile"]["by_symbol"]["DCE.lh"]["bg_net_disp_atr60_quantiles"]
        old_sum = lh["mean"] * lh["count"]
        for k_f in ("min", "p05", "p25", "p50", "p75", "p95"):
            lh[k_f] = 0.0
        lh["mean"] = 0.01
        delta_sum = 0.01 * lh["count"] - old_sum
        for nd in (s["me_profile"]["overall"], s["me_profile"]["by_year"]["2022"], s["me_profile"]["by_fold"]["val_2022"]):
            q = nd["bg_net_disp_atr60_quantiles"]
            q["mean"] = round(q["mean"] + delta_sum / q["count"], 8)
            q["min"] = 0.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_162_R9_B06_dce_lh_bg_net_disp_atr60_p95_zero", _m162)

    def _m163(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in (s["me_profile"]["by_year"]["2021"], s["me_profile"]["by_fold"]["val_2021"]):
            c1 = nd["cost_1t_over_atr14_raw_quantiles"]
            c2 = nd["cost_2t_over_atr14_raw_quantiles"]
            c2["p50"] = round(2.5 * c1["p50"], 8)
            c2["p75"] = round(2.5 * c1["p75"], 8)
            c2["p95"] = round(2.5 * c1["p95"], 8)
            c2["mean"] = round(2.2 * c1["mean"], 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_163_R9_B07_val2021_cost_2t_gt_2x_cost_1t", _m163)

    def _m164(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        rq = s["atr_safe_audit"]["unprotected_vs_protected_comparison"]["raw_atr14_quantiles"]
        sq = s["atr_safe_audit"]["unprotected_vs_protected_comparison"]["safe_atr14_quantiles"]
        sq["mean"] = round(rq["mean"] + 1e-6, 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_164_R9_B08_atr_safe_mean_lift_collapsed_below_2tick", _m164)

    def _m165(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["overall"]["descriptive_concentration"]["N_concentration"] = 900.0
        s["time_block_summary"]["schemes"]["calendar_day_30d"]["overall"]["descriptive_concentration"]["N_concentration"] = 80.0
        s["time_block_summary"]["schemes"]["sync_30d_compat"]["overall"]["descriptive_concentration"]["N_concentration"] = 80.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_165_R9_B09_tb_n_conc_zero_straddle_ssq_breach", _m165)

    def _m166(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for sk_t in ("calendar_day_30d", "sync_30d_compat"):
            for nd in (s["time_block_summary"]["schemes"][sk_t]["overall"], s["time_block_summary"]["schemes"][sk_t]["by_fold"]["train_2016_2019"]):
                nd["block_size_quantiles"]["min"] = 1
                nd["common_symbols_per_block_quantiles"]["min"] = 1
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_166_R9_B10_tb_cal30d_min_lt_cal3d_min", _m166)

    def _m167(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for sc_k in ("val_2023", "overall"):
            ent = s["maturity_bounds"]["by_scope"][sc_k]["horizons"]["H4"]["main"]
            ent["same_contract_first_rejects"]["REJ_MAT_01_DATA_CUTOFF_2024"] -= 40
            ent["same_contract_first_rejects"]["REJ_MAT_02_CONTRACT_END"] += 40
            ent["dom_window_first_rejects"]["REJ_MAT_01_DATA_CUTOFF_2024"] -= 40
            ent["dom_window_first_rejects"]["REJ_MAT_02_CONTRACT_END"] += 40
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_167_R9_B11_maturity_rej02_decreases_h4_to_h8", _m167)

    def _m168(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        for tn in PRIVATE_PARQUET_TABLES:
            s["private_table_bindings"][tn]["canonical_sha256"] = "a" * 64
            s["private_table_bindings"][tn]["physical_file_sha256"] = "b" * 64
            a["private_output_commitments"]["tables"][tn]["canonical_sha256"] = "a" * 64
            a["private_output_commitments"]["tables"][tn]["physical_file_sha256"] = "b" * 64
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_168_R9_B12_cross_table_sha256_collision_forgery", _m168)

    def _m169(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        for tn in PRIVATE_PARQUET_TABLES:
            s["private_table_bindings"][tn]["physical_file_bytes"] = 1
            a["private_output_commitments"]["tables"][tn]["physical_file_bytes"] = 1
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_169_R9_B13_parquet_physical_file_bytes_1_submagic", _m169)

    def _m170(d: Path) -> None:
        p = d / "commands.txt"
        raw = (p.read_text(encoding="utf-8") + "\n# C:\\" + "Users\\alice\\Desktop\\secret\n").encode("utf-8")
        p.write_bytes(raw)
        m_doc = canonical_loads((d / "ARTIFACT_MANIFEST.json").read_bytes())
        for ent in m_doc["files"]:
            if ent["path"] == "commands.txt":
                m_doc["total_bytes"] += len(raw) - ent["bytes"]
                ent["bytes"] = len(raw)
                ent["sha256"] = sha256_bytes(raw)
        write_canonical_json(d / "ARTIFACT_MANIFEST.json", m_doc)
    _run_attack("T16_170_R9_B14_windows_host_path_leak_in_commands", _m170)

    def _m171(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["by_symbol"]["DCE.lh"]["me_local_quantiles"]["min"] = 0.13333333
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_171_R9_B15_me_local_min_violates_k5_lattice", _m171)

    # Round-10 R2 adversarial bypasses (B01..B15)
    def _m172(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        add_19 = s["conservation"]["by_year"]["2017"] + s["conservation"]["by_year"]["2018"]
        s["conservation"]["by_year"]["2017"] = 0
        s["conservation"]["by_year"]["2018"] = 0
        s["conservation"]["by_year"]["2019"] += add_19
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_172_R10_B01_zero_2017_2018_pile_into_2019", _m172)

    def _m173(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        td3 = s["time_block_summary"]["schemes"]["trading_day_3d"]["by_fold"]
        td3["train_2016_2019"]["straddling_blocks"] = 1
        td3["train_2016_2019"]["strict_interior_blocks"] -= 1
        td3["val_2022"]["straddling_blocks"] = 0
        td3["val_2022"]["strict_interior_blocks"] += 1
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_173_R10_B02_non_adjacent_fold_straddle_teleport", _m173)

    def _m174(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        bs16 = s["ma_coverage"]["warmup_sensitivity_2016"]["by_symbol_2016"]
        bs16["DCE.lh"], bs16["SHFE.ru"] = bs16["SHFE.ru"], bs16["DCE.lh"]
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_174_R10_B03_dce_lh_swapped_into_2016_vs_all10", _m174)

    def _m175(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for sk_t in ("calendar_day_30d", "sync_30d_compat"):
            lh = s["time_block_summary"]["schemes"][sk_t]["by_symbol"]["DCE.lh"]
            lh["straddling_blocks"] = 3
            lh["strict_interior_blocks"] = lh["non_empty_blocks_G"] - 3
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_175_R10_B04_dce_lh_cal30d_straddling_3_exceeds_all10_bound", _m175)

    def _m176(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["unified_trading_dates_count"] = 2910
        s["private_table_bindings"]["time_block_skeleton"]["conservation_summary"]["unified_trading_dates"] = 2910
        for w_t in TIME_BLOCK_WINDOWS:
            sc_t = s["time_block_summary"]["schemes"][f"trading_day_{w_t}d"]
            sc_t["total_span_days"] = 2910
            sp_t = math.ceil(2910 / w_t)
            tl_t = 1 if (2910 % w_t != 0) else 0
            ov_t = sc_t["overall"]
            emp_t = sp_t - ov_t["non_empty_blocks_G"]
            ov_t["total_blocks_in_span"] = sp_t
            ov_t["empty_blocks"] = emp_t
            ov_t["incomplete_tail_blocks"] = tl_t
            ov_t["empty_block_gap_runs"] = {"empty_gap_count": 1, "p50": float(emp_t), "p90": float(emp_t), "max": emp_t} if emp_t > 0 else {"empty_gap_count": 0, "p50": 0.0, "p90": 0.0, "max": 0}
            for sym_t in D10_SYMBOLS:
                st_b = sc_t["by_symbol"][sym_t]
                emp_s = sp_t - st_b["non_empty_blocks_G"]
                st_b["total_blocks_in_span"] = sp_t
                st_b["empty_blocks"] = emp_s
                st_b["empty_block_gap_runs"] = {"empty_gap_count": 1, "p50": float(emp_s), "p90": float(emp_s), "max": emp_s} if emp_s > 0 else {"empty_gap_count": 0, "p50": 0.0, "p90": 0.0, "max": 0}
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["time_block_skeleton"] = dict(s["private_table_bindings"]["time_block_skeleton"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_176_R10_B05_forged_utd_2910_with_321_empty_td3d_blocks", _m176)

    def _m177(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        def _drop_ma20(nd: Dict[str, Any]) -> None:
            den = nd["total_decision_bars"]
            tgt = nd["by_ma"]["MA60"]["ma_value_ready"]["count"]
            for lk_2 in ("ma_history32_ready", "ma_d1_history32_ready", "ma_d2_history32_ready"):
                nd["by_ma"]["MA20"][lk_2]["count"] = tgt
                nd["by_ma"]["MA20"][lk_2]["rate"] = round(tgt / den, 8) if den > 0 else 0.0
                nd["by_ma"]["MA20"][lk_2]["hold_lt_60pct"] = (tgt / den < MA_COVERAGE_HOLD_THRESHOLD) if den > 0 else True
        _drop_ma20(s["ma_coverage"]["primary"]["overall"])
        for ax in ("by_symbol", "by_year", "by_fold"):
            for nd in s["ma_coverage"]["primary"][ax].values():
                _drop_ma20(nd)
        s16_m20 = s["ma_coverage"]["warmup_sensitivity_2016"]["by_ma_d2"]["MA20"]
        den16 = s["ma_coverage"]["warmup_sensitivity_2016"]["decision_bars_2016"]
        c16 = s["ma_coverage"]["primary"]["by_year"]["2016"]["by_ma"]["MA20"]["ma_d2_history32_ready"]["count"]
        s16_m20["primary_count"] = c16
        s16_m20["sensitivity_count"] = c16
        s16_m20["primary_rate"] = round(c16 / den16, 8)
        s16_m20["sensitivity_rate"] = round(c16 / den16, 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_177_R10_B06_ma20_h32_concavity_and_tier_cap_breach", _m177)

    def _m178(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        ov_m = s["ma_coverage"]["primary"]["overall"]
        d1_c = ov_m["by_ma"]["MA600"]["ma_d1_history32_ready"]["count"]
        d2_c = ov_m["by_ma"]["MA600"]["ma_d2_history32_ready"]["count"]
        extra_drop = 331 - (d1_c - d2_c)
        def _sub_d2(nd: Dict[str, Any], delta: int) -> None:
            den = nd["total_decision_bars"]
            nc = nd["by_ma"]["MA600"]["ma_d2_history32_ready"]["count"] - delta
            nr = round(nc / den, 8)
            nh = nc / den < MA_COVERAGE_HOLD_THRESHOLD
            nd["by_ma"]["MA600"]["ma_d2_history32_ready"] = {"count": nc, "rate": nr, "hold_lt_60pct": nh}
            nd["by_pair"]["P_300_600"]["d2_history32"] = {"count": nc, "rate": nr, "hold_lt_60pct": nh}
            nd["by_layer"]["L4_RIVER"]["d2_history32"] = {"count": nc, "rate": nr, "hold_lt_60pct": nh}
            nd["all_11_ma"]["ma_d2_history32_ready"] = {"count": nc, "rate": nr, "hold_lt_60pct": nh}
        _sub_d2(ov_m, extra_drop)
        _sub_d2(s["ma_coverage"]["primary"]["by_year"]["2022"], extra_drop)
        _sub_d2(s["ma_coverage"]["primary"]["by_fold"]["val_2022"], extra_drop)
        rem_d = extra_drop
        for sym_k in D10_SYMBOLS:
            take = min(rem_d, EXPECTED_01C_SEGMENTS_BY_SYMBOL[sym_k] - 10)
            if take > 0:
                _sub_d2(s["ma_coverage"]["primary"]["by_symbol"][sym_k], take)
                rem_d -= take
        fvi_m = s["ma_coverage"]["primary"]["full_vs_intersection_denominator"]
        fvi_m["all_11_d2_intersection_bars"] -= extra_drop
        fvi_m["d2_intersection_loss_bars"] += extra_drop
        rd2 = s["relay_summary"]["overall_tier_distribution_d2"]
        den_o = s["conservation"]["decision_base_rows"]
        rd2["MA300_600"]["count"] -= extra_drop
        rd2["MA300_600"]["rate"] = round(rd2["MA300_600"]["count"] / den_o, 8)
        rd2["MA120_168"]["count"] += extra_drop
        rd2["MA120_168"]["rate"] = round(rd2["MA120_168"]["count"] / den_o, 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_178_R10_B07_ma600_d2_drop_331_exceeds_n_reach_600", _m178)

    def _m179(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        la = s["ma_coverage"]["primary"]["loss_attribution_for_non_all_11_value_bars"]
        la["rollover_warmup_loss"] += la["initial_short_history_loss"]
        la["initial_short_history_loss"] = 0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_179_R10_B08_initial_short_history_loss_zeroed", _m179)

    def _m180(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        sq = s["atr_safe_audit"]["unprotected_vs_protected_comparison"]["safe_atr14_quantiles"]
        sq["min"] = 2.4
        sq["p05"] = 16.0
        sq["p25"] = 47.0
        sq["p50"] = 342.85714286
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_180_R10_B09_safe_atr14_min_2p40_and_p50_342_forged", _m180)

    def _m181(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        add_m = s["me_profile"]["by_symbol"]["SHFE.ni"]["me_bg_quantiles"]["count"] - s["me_profile"]["by_symbol"]["SHFE.ni"]["median_range_ratio_quantiles"]["count"]
        for nd in (s["me_profile"]["by_symbol"]["SHFE.ni"], s["me_profile"]["by_year"]["2022"], s["me_profile"]["by_fold"]["val_2022"], s["me_profile"]["overall"]):
            q = nd["median_range_ratio_quantiles"]
            old_c = q["count"]
            new_c = old_c + add_m
            q["mean"] = round((q["mean"] * old_c + float(add_m) * 1.0) / new_c, 8)
            q["count"] = new_c
        s["private_table_bindings"]["me_raw_metrics"]["null_counts"]["median_range_ratio"] -= add_m
        s["private_table_bindings"]["me_state_evidence"]["null_counts"]["me_local_quiet_raw_numeric"] -= add_m
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["me_raw_metrics"] = dict(s["private_table_bindings"]["me_raw_metrics"])
        a["private_output_commitments"]["tables"]["me_state_evidence"] = dict(s["private_table_bindings"]["me_state_evidence"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_181_R10_B10_shfe_ni_mrr_count_equals_bgc_despite_r0_max", _m181)

    def _m182(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        oi = s["me_profile"]["by_symbol"]["CZCE.OI"]["atr60_raw_quantiles"]
        old_sum = oi["mean"] * oi["count"]
        for pk_6 in ("p05", "p25", "p50", "p75", "p95"):
            oi[pk_6] = 205.0
        oi["max"] = 215.0
        oi["mean"] = 200.0
        delta_sum = 200.0 * oi["count"] - old_sum
        for nd in (s["me_profile"]["overall"], s["me_profile"]["by_year"]["2022"], s["me_profile"]["by_fold"]["val_2022"]):
            q = nd["atr60_raw_quantiles"]
            q["mean"] = round(q["mean"] + delta_sum / q["count"], 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_182_R10_B11_czce_oi_atr60_telescoping_mean_200", _m182)

    def _m183(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        ni = s["me_profile"]["by_symbol"]["SHFE.ni"]
        old_r2 = ni["bg_r2_ratio_quantiles"]["mean"]
        c_ni = ni["bg_r2_ratio_quantiles"]["count"]
        for k_2 in ("min", "p05", "p25", "p50", "p75", "p95", "max", "mean"):
            ni["bg_r2_ratio_quantiles"][k_2] = 0.2
        ni["bg_r0_to_2_ratio_quantiles"]["min"] = 0.2
        ni["bg_r0_to_2_ratio_quantiles"]["p05"] = 0.2
        ni["bg_r0_to_2_ratio_quantiles"]["p25"] = 0.2
        ni["bg_r0_to_2_ratio_quantiles"]["p50"] = 0.2
        ni["bg_r0_to_2_ratio_quantiles"]["p75"] = 0.2
        ni["bg_r0_to_2_ratio_quantiles"]["p95"] = 0.2
        ni["bg_r0_to_2_ratio_quantiles"]["max"] = 1.0
        ni["bg_r0_to_2_ratio_quantiles"]["mean"] = round(ni["bg_r0_ratio_quantiles"]["mean"] + ni["bg_r1_ratio_quantiles"]["mean"] + 0.2, 8)
        delta_r2 = (0.2 - old_r2) * c_ni
        for nd, w_f in ((s["me_profile"]["overall"], 1.0), (s["me_profile"]["by_year"]["2021"], 0.5), (s["me_profile"]["by_fold"]["val_2021"], 0.5), (s["me_profile"]["by_year"]["2022"], 0.5), (s["me_profile"]["by_fold"]["val_2022"], 0.5)):
            q2 = nd["bg_r2_ratio_quantiles"]
            q02 = nd["bg_r0_to_2_ratio_quantiles"]
            q2["mean"] = round(q2["mean"] + w_f * delta_r2 / q2["count"], 8)
            q02["mean"] = round(q02["mean"] + w_f * delta_r2 / q02["count"], 8)
            q2["max"] = max(q2["max"], 0.2)
            q02["max"] = max(q02["max"], 1.0)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_183_R10_B12_shfe_ni_bg_r2_exceeds_me_bg_and_r0_sum", _m183)

    def _m184(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["by_symbol"]["CZCE.OI"]["bg_net_disp_ticks_quantiles"]["p50"] = 114.37
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["overall"]["common_symbols_per_block_quantiles"]["p50"] = 8.333333
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_184_R10_B13_discrete_median_lattice_breach", _m184)

    def _m185(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for fk_m, delta_m in (("val_2021", 18), ("val_2022", -18)):
            ent = s["maturity_bounds"]["by_scope"][fk_m]["horizons"]["H32"]["main"]
            ent["dom_window_first_rejects"]["REJ_MAT_04_FOLD_BOUNDARY"] -= delta_m
            ent["dom_window_first_rejects"]["REJ_MAT_03_ROLLOVER_DOM_END"] += delta_m
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_185_R10_B14_maturity_slost_cross_fold_swap_non_monotonic", _m185)

    def _m186(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_symbol"]["DCE.lh"]["descriptive_concentration"]["N_concentration"] = 241.01
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_186_R10_B15_dce_lh_n_conc_241_below_karamata_floor", _m186)

    # Round-11 R2 adversarial bypasses (B01..B15)
    def _m187(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        n_dec_t = s["conservation"]["decision_base_rows"]
        s["conservation"]["expected_slots_normal_closure"] = 15500
        s["conservation"]["expected_slots_rows"] = n_dec_t + 15500
        es_b = s["private_table_bindings"]["expected_slots"]
        es_b["row_count"] = n_dec_t + 15500
        es_b["unique_key_count"] = n_dec_t + 15500
        es_b["conservation_summary"]["normal_closure"] = 15500
        es_b["conservation_summary"]["total"] = n_dec_t + 15500
        es_b["null_counts"]["open_ts"] = 15500
        es_b["null_counts"]["close_ts"] = 15500
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["expected_slots"] = dict(es_b)
        write_canonical_json(d / "evidence/audit.json", a)
        ch = canonical_loads((d / "evidence/checks.json").read_bytes())
        for ci in ch["checks"]:
            if ci["check_id"] == "C07_EXPECTED_SLOTS_CONSERVATION":
                ci["detail"] = f"total={n_dec_t + 15500} obs={n_dec_t} miss=0 halt=0 norm=15500"
        write_canonical_json(d / "evidence/checks.json", ch)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_187_R11_B01_expected_slots_normal_closure_15500_vs_night_bars", _m187)

    def _m188(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        def _col168(nd: Dict[str, Any]) -> None:
            den = nd["total_decision_bars"]
            tgt = nd["by_ma"]["MA300"]["ma_value_ready"]["count"]
            st = {"count": tgt, "rate": round(tgt / den, 8) if den > 0 else 0.0, "hold_lt_60pct": (tgt / den < MA_COVERAGE_HOLD_THRESHOLD) if den > 0 else True}
            for lk_1 in ("ma_history32_ready", "ma_d1_history32_ready", "ma_d2_history32_ready"):
                nd["by_ma"]["MA168"][lk_1] = dict(st)
            nd["by_pair"]["P_120_168"]["d2_history32"] = dict(st)
            nd["by_layer"]["L3_STRUCT"]["d2_history32"] = dict(st)
        _col168(s["ma_coverage"]["primary"]["overall"])
        for ax in ("by_symbol", "by_year", "by_fold"):
            for nd in s["ma_coverage"]["primary"][ax].values():
                _col168(nd)
        rd2 = s["relay_summary"]["overall_tier_distribution_d2"]
        den_o = s["conservation"]["decision_base_rows"]
        ov_m = s["ma_coverage"]["primary"]["overall"]
        rd2["MA120_168"]["count"] = ov_m["by_pair"]["P_120_168"]["d2_history32"]["count"] - ov_m["by_pair"]["P_300_600"]["d2_history32"]["count"]
        rd2["MA120_168"]["rate"] = round(rd2["MA120_168"]["count"] / den_o, 8)
        rd2["MA50_60"]["count"] = ov_m["by_pair"]["P_50_60"]["d2_history32"]["count"] - ov_m["by_pair"]["P_120_168"]["d2_history32"]["count"]
        rd2["MA50_60"]["rate"] = round(rd2["MA50_60"]["count"] / den_o, 8)
        s16 = s["ma_coverage"]["warmup_sensitivity_2016"]["by_ma_d2"]["MA168"]
        c16 = s["ma_coverage"]["primary"]["by_year"]["2016"]["by_ma"]["MA168"]["ma_d2_history32_ready"]["count"]
        d16 = s["ma_coverage"]["warmup_sensitivity_2016"]["decision_bars_2016"]
        s16["primary_count"] = c16
        s16["sensitivity_count"] = c16
        s16["primary_rate"] = round(c16 / d16, 8)
        s16["sensitivity_rate"] = round(c16 / d16, 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_188_R11_B02_ma168_h32_collapsed_to_ma300_concavity_le600", _m188)

    def _m189(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["first_ready_active_bar_offset_quantiles_by_tier"]["MA120_168"]["max"] = 100.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_189_R11_B03_relay_ma120_168_max_100_breaks_tier_shift", _m189)

    def _m190(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in (s["me_profile"]["by_symbol"]["CZCE.OI"], s["me_profile"]["by_year"]["2016"], s["me_profile"]["by_fold"]["train_2016_2019"], s["me_profile"]["overall"]):
            nd["max_consecutive_flat_bars"] = 84
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_190_R11_B04_czce_oi_max_flat_84_contradicts_bg_r0", _m190)

    def _m191(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        w_sp = s["me_profile"]["by_symbol"]["SHFE.sp"]["me_local_quiet_in_active_bg"]["TRUE"]["count"]
        for nd in (s["me_profile"]["by_symbol"]["SHFE.sp"], s["me_profile"]["by_year"]["2018"], s["me_profile"]["by_fold"]["train_2016_2019"], s["me_profile"]["overall"]):
            den = nd["total_decision_bars"]
            nd["me_local_quiet_in_active_bg"]["TRUE"]["count"] -= w_sp
            nd["me_local_quiet_in_active_bg"]["TRUE"]["rate"] = round(nd["me_local_quiet_in_active_bg"]["TRUE"]["count"] / den, 8)
            nd["me_local_quiet_in_active_bg"]["FALSE"]["count"] += w_sp
            nd["me_local_quiet_in_active_bg"]["FALSE"]["rate"] = round(nd["me_local_quiet_in_active_bg"]["FALSE"]["count"] / den, 8)
            nd["cross_tab_dormant_x_local_quiet"]["dormant=FALSE|local_quiet=TRUE"] -= w_sp
            nd["cross_tab_dormant_x_local_quiet"]["dormant=FALSE|local_quiet=FALSE"] += w_sp
            nd["me_local_quiet_excluding_bg_dormant_count"] -= w_sp
        s["me_profile"]["state_counts"]["me_local_quiet_in_active_bg_TRUE"] -= w_sp
        for sc_t in s["time_block_summary"]["schemes"].values():
            sc_t["overall"]["block_quality_rates"]["me_local_quiet_bars"] -= w_sp
            sc_t["by_symbol"]["SHFE.sp"]["block_quality_rates"]["me_local_quiet_bars"] -= w_sp
            sc_t["by_fold"]["train_2016_2019"]["block_quality_rates"]["me_local_quiet_bars"] -= w_sp
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_191_R11_B05_shfe_sp_wipe_local_quiet_double_sub_bug", _m191)

    def _m192(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["by_symbol"]["SHFE.sp"]["me_local_quantiles"]["min"] = 0.6
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_192_R11_B06_shfe_sp_me_local_min_0p6_contradicts_mrr_min0", _m192)

    def _m193(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        q21 = s["me_profile"]["by_year"]["2021"]["bg_net_disp_atr60_quantiles"]
        old_s21 = q21["mean"] * q21["count"]
        for pk_z in ("p05", "p25", "p50", "p75", "p95"):
            q21[pk_z] = 0.0
        q21["mean"] = round(q21["max"] / q21["count"], 8)
        d_s21 = q21["mean"] * q21["count"] - old_s21
        s["me_profile"]["by_fold"]["val_2021"]["bg_net_disp_atr60_quantiles"] = dict(q21)
        q22 = s["me_profile"]["by_year"]["2022"]["bg_net_disp_atr60_quantiles"]
        q22["mean"] = round(q22["mean"] - d_s21 / q22["count"], 8)
        s["me_profile"]["by_fold"]["val_2022"]["bg_net_disp_atr60_quantiles"] = dict(q22)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_193_R11_B07_val2021_bg_net_disp_atr60_zero_count_mismatch", _m193)

    def _m194(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for fn in s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_fold"].values():
            fn["empty_blocks"] = 0
            fn["total_blocks_in_span"] = fn["non_empty_blocks_G"]
            fn["empty_block_gap_runs"] = {"empty_gap_count": 0, "p50": 0.0, "p90": 0.0, "max": 0}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_194_R11_B08_cal3d_wipe_all_fold_empty_blocks", _m194)

    def _m195(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_symbol"]["CZCE.OI"]["empty_block_gap_runs"] = {"empty_gap_count": 1, "p50": 59.0, "p90": 59.0, "max": 59}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_195_R11_B09a_czce_oi_full_span_forged_1x59_blackout_gap", _m195)

    def _m196(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        c3s = s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_symbol"]
        for sym_f in ("CZCE.OI", "DCE.jm", "DCE.p", "SHFE.ni", "SHFE.ru", "SHFE.sn"):
            c3s[sym_f]["block_size_quantiles"]["min"] = 12
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_196_R11_B09b_cal3d_full_span_sym_bsq_min_sum_72_gt_54", _m196)

    def _m197(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for sc_k in ("train_2016_2019", "overall"):
            e32 = s["maturity_bounds"]["by_scope"][sc_k]["horizons"]["H32"]["main"]
            e32["same_contract_first_rejects"]["REJ_MAT_03_FOLD_BOUNDARY"] -= 12
            e32["same_contract_fold_mature"] += 12
            e32["same_contract_fold_mature_rate"] = round(e32["same_contract_fold_mature"] / e32["total_decision_bars"], 8)
            e36 = s["maturity_bounds"]["by_scope"][sc_k]["horizons"]["H32"]["buffered_plus4"]
            e36["dom_window_first_rejects"]["REJ_MAT_03_ROLLOVER_DOM_END"] -= 19
            e36["dom_window_first_rejects"]["REJ_MAT_04_FOLD_BOUNDARY"] += 19
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_197_R11_B10a_maturity_dw_fb_step_jump_48_in_4_bars", _m197)

    def _m198(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for h_k in (4, 8, 16, 32):
            for tag_k in ("main", "buffered_plus4"):
                hb_k = h_k if tag_k == "main" else h_k + 4
                ov_e = s["maturity_bounds"]["by_scope"]["overall"]["horizons"][f"H{h_k}"][tag_k]
                for fk_k in ("train_2016_2019", "val_2020"):
                    fe = s["maturity_bounds"]["by_scope"][fk_k]["horizons"][f"H{h_k}"][tag_k]
                    add_sc = 10 * hb_k - fe["same_contract_first_rejects"]["REJ_MAT_03_FOLD_BOUNDARY"]
                    add_dw = 10 * hb_k - fe["dom_window_first_rejects"]["REJ_MAT_04_FOLD_BOUNDARY"]
                    fe["same_contract_first_rejects"]["REJ_MAT_03_FOLD_BOUNDARY"] += add_sc
                    fe["same_contract_fold_mature"] -= add_sc
                    fe["same_contract_fold_mature_rate"] = round(fe["same_contract_fold_mature"] / fe["total_decision_bars"], 8)
                    fe["dom_window_first_rejects"]["REJ_MAT_04_FOLD_BOUNDARY"] += add_dw
                    fe["dom_window_first_rejects"]["REJ_MAT_03_ROLLOVER_DOM_END"] -= add_dw
                    ov_e["same_contract_first_rejects"]["REJ_MAT_03_FOLD_BOUNDARY"] += add_sc
                    ov_e["same_contract_fold_mature"] -= add_sc
                    ov_e["same_contract_fold_mature_rate"] = round(ov_e["same_contract_fold_mature"] / ov_e["total_decision_bars"], 8)
                    ov_e["dom_window_first_rejects"]["REJ_MAT_04_FOLD_BOUNDARY"] += add_dw
                    ov_e["dom_window_first_rejects"]["REJ_MAT_03_ROLLOVER_DOM_END"] -= add_dw
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_198_R11_B10b_maturity_fb_10xk_in_9_symbol_folds", _m198)

    def _m199(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        la = s["ma_coverage"]["primary"]["loss_attribution_for_non_all_11_value_bars"]
        delta_i = la["initial_short_history_loss"] - 435
        la["initial_short_history_loss"] = 435
        la["rollover_warmup_loss"] += delta_i
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_199_R11_B11_initial_short_history_loss_shrunk_to_435", _m199)

    def _m200(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        m600_d2 = s["ma_coverage"]["warmup_sensitivity_2016"]["by_ma_d2"]["MA600"]
        m600_d2["primary_first_ready_close_ts"] = 1477929600
        m600_d2["sensitivity_first_ready_close_ts"] = 1477929600
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_200_R11_B12_sens2016_ma600_d2_ts_shifted_to_nov1", _m200)

    def _m201(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        add_miss = 434
        for nd in (s["me_profile"]["by_symbol"]["SHFE.ni"], s["me_profile"]["by_year"]["2022"], s["me_profile"]["by_fold"]["val_2022"], s["me_profile"]["overall"]):
            den = nd["total_decision_bars"]
            q = nd["median_range_ratio_quantiles"]
            old_c = q["count"]
            new_c = old_c - add_miss
            q["mean"] = round((q["mean"] * old_c - float(add_miss) * 1.0) / new_c, 8)
            q["count"] = new_c
            nd["me_local_quiet_in_active_bg"]["FALSE"]["count"] -= add_miss
            nd["me_local_quiet_in_active_bg"]["FALSE"]["rate"] = round(nd["me_local_quiet_in_active_bg"]["FALSE"]["count"] / den, 8)
            nd["me_local_quiet_in_active_bg"]["UNKNOWN"]["count"] += add_miss
            nd["me_local_quiet_in_active_bg"]["UNKNOWN"]["rate"] = round(nd["me_local_quiet_in_active_bg"]["UNKNOWN"]["count"] / den, 8)
            nd["cross_tab_dormant_x_local_quiet"]["dormant=FALSE|local_quiet=FALSE"] -= add_miss
            nd["cross_tab_dormant_x_local_quiet"]["dormant=FALSE|local_quiet=UNKNOWN"] = nd["cross_tab_dormant_x_local_quiet"].get("dormant=FALSE|local_quiet=UNKNOWN", 0) + add_miss
            nd["conflict_counts"]["NONE"]["count"] -= add_miss
            nd["conflict_counts"]["NONE"]["rate"] = round(nd["conflict_counts"]["NONE"]["count"] / den, 8)
            zcf = nd["conflict_counts"].setdefault("ZERO_BG_MEDIAN_DENOM", {"count": 0, "rate": 0.0})
            zcf["count"] += add_miss
            zcf["rate"] = round(zcf["count"] / den, 8)
        s["private_table_bindings"]["me_raw_metrics"]["null_counts"]["median_range_ratio"] += add_miss
        s["private_table_bindings"]["me_state_evidence"]["null_counts"]["me_local_quiet_raw_numeric"] += add_miss
        for sc_t in s["time_block_summary"]["schemes"].values():
            sc_t["overall"]["block_quality_rates"]["me_any_unknown_bars"] += add_miss
            sc_t["by_symbol"]["SHFE.ni"]["block_quality_rates"]["me_any_unknown_bars"] += add_miss
            sc_t["by_fold"]["val_2022"]["block_quality_rates"]["me_any_unknown_bars"] += add_miss
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["me_raw_metrics"] = dict(s["private_table_bindings"]["me_raw_metrics"])
        a["private_output_commitments"]["tables"]["me_state_evidence"] = dict(s["private_table_bindings"]["me_state_evidence"])
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_201_R11_B13_shfe_ni_mrr_missing_500_exceeds_markov_277", _m201)

    # Round-12 R2 adversarial bypasses (N01a/b/c..N12)
    def _m202(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["overall"]["cost_1t_over_atr14_raw_quantiles"]["p50"] = 0.0303
        s["me_profile"]["overall"]["cost_2t_over_atr14_raw_quantiles"]["p50"] = 0.0522
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_202_R12_N01a_me_overall_cost_p50_low_union_cdf_breach", _m202)

    def _m203(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["overall"]["cost_1t_over_atr14_raw_quantiles"]["p50"] = 0.0637
        s["me_profile"]["overall"]["cost_2t_over_atr14_raw_quantiles"]["p50"] = 0.112
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_203_R12_N01b_me_overall_cost_p50_high_union_cdf_breach", _m203)

    def _m204(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["me_profile"]["overall"]["atr60_raw_quantiles"]["p50"] = 64.5
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_204_R12_N01c_me_overall_atr60_p50_union_cdf_breach", _m204)

    def _m205(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for nd in (s["me_profile"]["overall"], s["me_profile"]["by_symbol"]["SHFE.ni"], s["me_profile"]["by_year"]["2022"], s["me_profile"]["by_fold"]["val_2022"]):
            nd["max_consecutive_flat_bars"] = 16
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_205_R12_N02_max_flat_16_below_13_plus_mcf18", _m205)

    def _m206(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for k_sd in ("all_11_value_rate_quantiles", "ma600_value_rate_quantiles"):
            q = s["ma_coverage"]["primary"]["by_segment_distribution"][k_sd]
            q["p05"] = 0.001
            q["p25"] = 0.001
            q["mean"] = 0.74
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_206_R12_N03_seg_dist_rate_below_1_over_600_and_budget", _m206)

    def _m207(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        def _cliff600(nd: Dict[str, Any], drop_d2: int) -> None:
            den = nd["total_decision_bars"]
            c_v = nd["by_ma"]["MA600"]["ma_value_ready"]["count"]
            st_v = dict(nd["by_ma"]["MA600"]["ma_value_ready"])
            nd["by_ma"]["MA600"]["ma_history32_ready"] = dict(st_v)
            nd["by_ma"]["MA600"]["ma_d1_history32_ready"] = dict(st_v)
            nd["all_11_ma"]["ma_history32_ready"] = dict(st_v)
            nd["all_11_ma"]["ma_d1_history32_ready"] = dict(st_v)
            c_d2 = c_v - drop_d2
            st_d2 = {"count": c_d2, "rate": round(c_d2 / den, 8) if den > 0 else 0.0, "hold_lt_60pct": (c_d2 / den < MA_COVERAGE_HOLD_THRESHOLD) if den > 0 else True}
            nd["by_ma"]["MA600"]["ma_d2_history32_ready"] = dict(st_d2)
            nd["by_pair"]["P_300_600"]["d2_history32"] = dict(st_d2)
            nd["by_layer"]["L4_RIVER"]["d2_history32"] = dict(st_d2)
            nd["all_11_ma"]["ma_d2_history32_ready"] = dict(st_d2)
        tot_d = 0
        for sym_k in D10_SYMBOLS:
            dk = EXPECTED_01C_SEGMENTS_BY_SYMBOL[sym_k] - (2 if sym_k == "SHFE.ni" else 1)
            _cliff600(s["ma_coverage"]["primary"]["by_symbol"][sym_k], dk)
            tot_d += dk
        _cliff600(s["ma_coverage"]["primary"]["overall"], tot_d)
        for y_k in YEAR_STRS:
            _cliff600(s["ma_coverage"]["primary"]["by_year"][y_k], tot_d if y_k == "2023" else 0)
        for f_k in FOLD_NAMES:
            _cliff600(s["ma_coverage"]["primary"]["by_fold"][f_k], tot_d if f_k == "val_2023" else 0)
        fvi_m = s["ma_coverage"]["primary"]["full_vs_intersection_denominator"]
        fvi_m["all_11_d2_intersection_bars"] = s["ma_coverage"]["primary"]["overall"]["all_11_ma"]["ma_d2_history32_ready"]["count"]
        fvi_m["d2_intersection_loss_bars"] = s["conservation"]["decision_base_rows"] - fvi_m["all_11_d2_intersection_bars"]
        s16 = s["ma_coverage"]["warmup_sensitivity_2016"]["by_ma_d2"]["MA600"]
        c16 = s["ma_coverage"]["primary"]["by_year"]["2016"]["by_ma"]["MA600"]["ma_d2_history32_ready"]["count"]
        d16 = s["ma_coverage"]["warmup_sensitivity_2016"]["decision_bars_2016"]
        s16["primary_count"] = c16
        s16["sensitivity_count"] = c16
        s16["primary_rate"] = round(c16 / d16, 8)
        s16["sensitivity_rate"] = round(c16 / d16, 8)
        rd2 = s["relay_summary"]["overall_tier_distribution_d2"]
        den_o = s["conservation"]["decision_base_rows"]
        ov_m = s["ma_coverage"]["primary"]["overall"]
        rd2["MA300_600"]["count"] = ov_m["by_pair"]["P_300_600"]["d2_history32"]["count"]
        rd2["MA300_600"]["rate"] = round(rd2["MA300_600"]["count"] / den_o, 8)
        rd2["MA120_168"]["count"] = ov_m["by_pair"]["P_120_168"]["d2_history32"]["count"] - rd2["MA300_600"]["count"]
        rd2["MA120_168"]["rate"] = round(rd2["MA120_168"]["count"] / den_o, 8)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_207_R12_N04_ma600_post600_cliff_erases_dce_lh_holds", _m207)

    def _m208(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for y_k, delta_y in (("2018", 25), ("2019", -25)):
            nd = s["ma_coverage"]["primary"]["by_year"][y_k]
            den = nd["total_decision_bars"]
            nc = nd["by_ma"]["MA120"]["ma_value_ready"]["count"] + delta_y
            nd["by_ma"]["MA120"]["ma_value_ready"] = {"count": nc, "rate": round(nc / den, 8), "hold_lt_60pct": nc / den < MA_COVERAGE_HOLD_THRESHOLD}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_208_R12_N05_by_year_2019_ma120_concavity_breach", _m208)

    def _m209(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["event_type_counts"]["UPGRADE"] = 145
        s["relay_summary"]["total_relay_events"] = 476
        re_b = s["private_table_bindings"]["relay_events"]
        re_b["row_count"] = 476
        re_b["unique_key_count"] = 476
        re_b["conservation_summary"]["total_events"] = 476
        a = canonical_loads((d / "evidence/audit.json").read_bytes())
        a["private_output_commitments"]["tables"]["relay_events"] = dict(re_b)
        write_canonical_json(d / "evidence/audit.json", a)
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_209_R12_N06a_relay_phantom_145_upgrades_exceeds_75", _m209)

    def _m210(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["relay_summary"]["roll_step_downs_total"] = 5
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_210_R12_N06b_relay_roll_step_downs_collapsed_to_5", _m210)

    def _m211(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        for sc_k in ("val_2021", "overall"):
            for hk_n in ("H16", "H32"):
                for tag_n in ("main", "buffered_plus4"):
                    ent = s["maturity_bounds"]["by_scope"][sc_k]["horizons"][hk_n][tag_n]
                    ent["same_contract_first_rejects"]["REJ_MAT_02_CONTRACT_END"] += 232
                    ent["same_contract_fold_mature"] -= 232
                    ent["same_contract_fold_mature_rate"] = round(ent["same_contract_fold_mature"] / ent["total_decision_bars"], 8)
                    ent["dom_window_first_rejects"]["REJ_MAT_02_CONTRACT_END"] += 232
                    ent["dom_window_first_rejects"]["REJ_MAT_03_ROLLOVER_DOM_END"] -= 232
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_211_R12_N07_maturity_val2021_nonconvex_rej02_spike", _m211)

    def _m212(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_symbol"]["DCE.lh"]["empty_block_gap_runs"] = {"empty_gap_count": 317, "max": 2, "p50": 2.0, "p90": 2.0}
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_212_R12_N08_dce_lh_cal3d_gap_max_2_contradicts_608_absence", _m212)

    def _m213(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        lh = s["time_block_summary"]["schemes"]["calendar_day_3d"]["by_symbol"]["DCE.lh"]
        lh["block_size_quantiles"]["max"] = 144
        lh["descriptive_concentration"]["N_concentration"] = 200.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_213_R12_N09_dce_lh_cal3d_bsq_max_144_exceeds_daytime_24", _m213)

    def _m214(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s["time_block_summary"]["schemes"]["trading_day_3d"]["overall"]["common_symbols_per_block_quantiles"]["p50"] = 7.0
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_214_R12_N10_td3d_overall_csq_p50_7_straddle_union_cdf", _m214)

    def _m215(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        s16 = s["ma_coverage"]["warmup_sensitivity_2016"]
        for ent in (s16["by_symbol_2016"]["SHFE.ni"]["MA600"], s16["by_symbol_2016"]["SHFE.ni"]["P_300_600"], s16["by_ma_value"]["MA600"], s16["by_pair_value"]["P_300_600"]):
            ent["primary_first_ready_close_ts"] = 1454612400
            ent["sensitivity_first_ready_close_ts"] = 1454612400
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_215_R12_N11_shfe_ni_ma300_to_ma600_in_6_weekdays", _m215)

    def _m216(d: Path) -> None:
        s = canonical_loads((d / "evidence/summary.json").read_bytes())
        la = s["ma_coverage"]["primary"]["loss_attribution_for_non_all_11_value_bars"]
        delta_i = la["initial_short_history_loss"] - 1525
        la["initial_short_history_loss"] = 1525
        la["rollover_warmup_loss"] += delta_i
        _rebind_audit_and_resign(d, s)
    _run_attack("T16_216_R12_N12_initial_short_history_loss_1525_below_2301", _m216)

    return {
        "attacks_total": len(results),
        "attacks_blocked": sum(1 for r in results if r["blocked"]),
        "all_passed": all(r["blocked"] for r in results),
        "results": results,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Pure-stdlib offline verifier for D13-G0-BASE30-01.")
    ap.add_argument("--public", action="store_true", help="Run deterministic double-pass offline public verification.")
    ap.add_argument("--tamper-test", action="store_true", help="Run T16 adversarial tamper test suite.")
    args = ap.parse_args()

    if not args.public and not args.tamper_test:
        ap.error("Specify --public and/or --tamper-test")

    rc = 0
    if args.public:
        try:
            r1 = verify_public_package(_ROOT, run_guard=True)
            r2 = verify_public_package(_ROOT, run_guard=True)
            det_ok = canonical_sha256(r1) == canonical_sha256(r2)
            out = {
                "mode": "public",
                "deterministic_double_run_ok": det_ok,
                "all_passed": bool(r1["all_passed"] and r2["all_passed"] and det_ok),
                "guard_repo_is_none": r1["guard_repo_is_none"],
                "manifest_file_count": r1["manifest_file_count"],
                "zip_verified": r1["zip_verified"],
                "sentinel_probes_passed": r1["sentinel_probes"]["probes_passed"],
                "sentinel_probes_total": r1["sentinel_probes"]["probes_total"],
                "synthetic_passed": r1["synthetic_self_checks"]["passed"],
                "synthetic_total": r1["synthetic_self_checks"]["total"],
                "ast_audit": r1["ast_audit"],
                "summary_canonical_sha256": r1["summary_canonical_sha256"],
                "report_sha256": r1["report_sha256"],
            }
            print(json.dumps(out, sort_keys=True, ensure_ascii=False))
            if not out["all_passed"]:
                rc = 1
        except (VerifyFailure, CanonicalError, ValueError, OSError) as exc:
            print(json.dumps({"mode": "public", "all_passed": False, "error": str(exc)}, sort_keys=True, ensure_ascii=False))
            rc = 1

    if args.tamper_test:
        tr = run_tamper_test_suite(_ROOT)
        print(json.dumps({"mode": "tamper-test", **tr}, sort_keys=True, ensure_ascii=False))
        if not tr["all_passed"]:
            rc = 1

    return rc


if __name__ == "__main__":
    sys.exit(main())
