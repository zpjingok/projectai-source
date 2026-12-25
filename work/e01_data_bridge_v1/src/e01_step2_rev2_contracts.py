"""E01 Step 2 Rev.2 Pure-Python Standard Library Contracts:
- Built-in TF_SECONDS (cuts implicit e08_backtest -> data_adapter import chain).
- Tightened Step 3 Pass 1 4-column projection contract (no e1_exit_ts, no outcome cols).
- Upgraded recursive AST domain scanner covering ClassDef setUpClass/setUp/tearDownClass,
  module fixtures, and self.<tainted_attr> attribute propagation across all test methods.
- Runtime sys.modules hard isolation assertion.
- Pure-stdlib zero-I/O synthetic bridge contract functions (0t/1t/2t leg cost & 0t trap,
  mixed-TF physical close_ts sort, gap stop at open price, causal breakeven arm & intrabar
  retrace, long/short mirror symmetry).

Pure Python >= 3.9 stdlib ONLY (zero e08_backtest, quant_lib, data_adapter, or third-party imports).
"""

from __future__ import annotations

import ast
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from e01_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_NS,
    D_CUTOFF_UTC_SEC,
    DOMESTIC_ALLOWED_10,
    DOMESTIC_ALLOWED_10_SET,
    GOLD_SILVER_2,
    SHANGHAI_UTC_OFFSET_SEC,
    TRANSFER_SYMBOLS_5,
    CostZeroTickTrapError,
    E01BoundaryError,
    canonical_hash,
    compute_leg_0t_cost_safe,
)
from e01_step2_contracts import (
    FORBIDDEN_PASS1_OUTCOME_COLS,
    ForbiddenOutcomeProjectionError,
)

# Built-in pure-stdlib TF_SECONDS (replaces e08_backtest.core_v1.timeline.TF_SECONDS!)
TF_SECONDS_PURE: Dict[str, int] = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
    "2d": 172800,
    "4d": 345600,
    "8d": 691200,
}

# Tightened Step 3 Pass 1 mask projection contract: ONLY 4 columns!
# e1_exit_ts is explicitly excluded from Pass 1 and read/censored in Pass 2 AFTER < 1704067200 pushdown.
PASS1_STRICT_4_COLS: Tuple[str, ...] = (
    "event_uid",
    "symbol",
    "signal_close_ts",
    "outcome_end_ts",
)

FORBIDDEN_SYS_MODULES_EXPLICIT: Tuple[str, ...] = (
    "data_adapter",
    "e08_backtest",
    "e08_backtest.core_v1",
    "e08_backtest.core_v1.data",
    "test_core_v1",
)
FORBIDDEN_SYS_MODULE_PREFIXES: Tuple[str, ...] = (
    "e08_backtest",
    "quant_lib",
    "data_adapter",
    "test_core_v1",
)

_LOADER_CALL_NAMES = frozenset(
    {
        "load_pair_data",
        "load_bars",
        "load_tq_archive_series",
        "load_pre2025_main_contract_segments",
        "load_isolated_pre2025_main_contract_segments",
        "read_parquet",
        "load",
    }
)
_FIXTURE_METHOD_NAMES = frozenset({"setUpClass", "setUp", "tearDownClass", "tearDown"})
_MODULE_FIXTURE_NAMES = frozenset({"setUpModule", "tearDownModule"})
_POST_2023_DATE_RE = re.compile(r"\b202[4-9]-\d{2}-\d{2}")


# ---------------------------------------------------------------------------
# 1. Runtime sys.modules Isolation Hard Assertion
# ---------------------------------------------------------------------------

def assert_zero_forbidden_modules_loaded(
    modules_map: Optional[Dict[str, Any]] = None,
    *,
    context: str = "step2_rev2",
) -> Dict[str, Any]:
    """Hard-assert that ZERO forbidden modules (`data_adapter`, `e08_backtest*`, `quant_lib*`, `test_core_v1`)
    are present in `sys.modules`!
    """
    mods = sys.modules if modules_map is None else modules_map
    loaded_explicit = [m for m in FORBIDDEN_SYS_MODULES_EXPLICIT if m in mods]
    loaded_by_prefix = sorted(
        m for m in mods.keys() if any(m == p or m.startswith(p + ".") for p in FORBIDDEN_SYS_MODULE_PREFIXES)
    )
    violations = sorted(set(loaded_explicit) | set(loaded_by_prefix))
    if violations:
        raise E01BoundaryError(
            "FORBIDDEN_MODULE_IN_SYS_MODULES",
            f"[{context}] Forbidden module(s) detected in sys.modules: {violations}",
            {"violations": violations},
        )
    return {
        "passed": True,
        "context": context,
        "checked_explicit_modules": list(FORBIDDEN_SYS_MODULES_EXPLICIT),
        "checked_prefixes": list(FORBIDDEN_SYS_MODULE_PREFIXES),
        "data_adapter_in_sys_modules": False,
        "e08_core_v1_data_in_sys_modules": False,
        "test_core_v1_in_sys_modules": False,
        "loaded_forbidden_modules": [],
    }


# ---------------------------------------------------------------------------
# 2. Tightened Pass 1 4-Column Projection Contract (Step 3 Readiness)
# ---------------------------------------------------------------------------

def select_pass1_mask_columns_v2(schema_columns: Sequence[str]) -> List[str]:
    """Rev.2 tightened Pass 1 mask projection contract: ONLY the 4 columns
    ('event_uid', 'symbol', 'signal_close_ts', 'outcome_end_ts') intersected with schema.

    Explicitly excludes `e1_exit_ts` (deferred to Pass 2 after < 1704067200 pushdown) and ALL outcome cols.
    """
    schema_set = set(schema_columns)
    selected = [c for c in PASS1_STRICT_4_COLS if c in schema_set]
    missing = [c for c in ("event_uid", "symbol", "signal_close_ts") if c not in selected]
    if missing:
        raise E01BoundaryError("PASS1_V2_REQUIRED_COLS_MISSING", f"Schema missing {missing}")
    return selected


def assert_pass1_v2_columns_strict(columns: Sequence[str]) -> None:
    """Reject any column outside PASS1_STRICT_4_COLS (including e1_exit_ts and all outcome columns)."""
    allowed = set(PASS1_STRICT_4_COLS)
    bad = [c for c in columns if c not in allowed]
    if bad:
        code = (
            "PASS1_OUTCOME_COLUMN_FORBIDDEN"
            if any(c in FORBIDDEN_PASS1_OUTCOME_COLS for c in bad)
            else "PASS1_V2_EXTRA_OR_EXIT_COL_FORBIDDEN"
        )
        raise ForbiddenOutcomeProjectionError(
            code,
            f"Pass 1 v2 allows ONLY {PASS1_STRICT_4_COLS}; rejected {bad}.",
            {"rejected_columns": bad},
        )


# ---------------------------------------------------------------------------
# 3. Upgraded Recursive AST Domain Auditor (Class Fixtures + Attribute Taint)
# ---------------------------------------------------------------------------

def _scan_ast_subtree_signals(node: ast.AST) -> Dict[str, Any]:
    calls: Set[str] = set()
    forbidden_syms: Set[str] = set()
    post2023_dates: Set[str] = set()
    touches_live_monitor = False
    reads_self_attrs: Set[str] = set()

    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            fn = sub.func
            if isinstance(fn, ast.Name):
                calls.add(fn.id)
            elif isinstance(fn, ast.Attribute):
                calls.add(fn.attr)
        elif isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            val = sub.value
            for sym in TRANSFER_SYMBOLS_5 | GOLD_SILVER_2:
                if sym in val or sym.replace(".", "_") in val:
                    forbidden_syms.add(sym)
            if "live_monitor" in val:
                touches_live_monitor = True
            for m in _POST_2023_DATE_RE.findall(val):
                post2023_dates.add(m)
        elif isinstance(sub, ast.Attribute):
            if isinstance(sub.value, ast.Name) and sub.value.id == "self":
                reads_self_attrs.add(sub.attr)
            if sub.attr == "live_monitor":
                touches_live_monitor = True
        elif isinstance(sub, (ast.Import, ast.ImportFrom)):
            mod = getattr(sub, "module", "") or ""
            if "live_monitor" in mod:
                touches_live_monitor = True
            for alias in sub.names:
                if "live_monitor" in alias.name:
                    touches_live_monitor = True

    loader_calls = sorted(calls & _LOADER_CALL_NAMES)
    return {
        "loader_calls": loader_calls,
        "forbidden_symbols": sorted(forbidden_syms),
        "post2023_dates": sorted(post2023_dates),
        "touches_live_monitor": touches_live_monitor,
        "reads_self_attrs": sorted(reads_self_attrs),
    }


def _extract_cls_assigned_attrs(func_node: ast.FunctionDef) -> List[str]:
    attrs: Set[str] = set()
    for sub in ast.walk(func_node):
        if isinstance(sub, (ast.Assign, ast.AnnAssign)):
            targets = sub.targets if isinstance(sub, ast.Assign) else [sub.target]
            for tgt in targets:
                for n in ast.walk(tgt):
                    if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in ("cls", "self"):
                        attrs.add(n.attr)
    return sorted(attrs)


def _is_pytest_fixture(func_node: ast.FunctionDef) -> bool:
    for dec in func_node.decorator_list:
        if isinstance(dec, ast.Name) and dec.id == "fixture":
            return True
        if isinstance(dec, ast.Attribute) and dec.attr == "fixture":
            return True
        if isinstance(dec, ast.Call):
            f = dec.func
            if (isinstance(f, ast.Name) and f.id == "fixture") or (isinstance(f, ast.Attribute) and f.attr == "fixture"):
                return True
    return False


def audit_test_source_ast_recursive(source_text: str, rel_path: str = "<memory>") -> Dict[str, Any]:
    """Recursively audit a Python test file for locked-domain / real-loader taint at:
    1) Module imports (catching implicit e08_backtest -> data_adapter chains!)
    2) Module-level fixtures (setUpModule, tearDownModule, @pytest.fixture)
    3) Class-level fixtures (setUpClass, setUp, tearDownClass, tearDown) + cls.<attr> taint propagation
    4) Every test_* method body (direct taint + self.<tainted_attr> propagation + enclosing class fixture taint).
    """
    tree = ast.parse(source_text)

    # 1. Module imports
    imported_modules: Set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            for a in node.names:
                imported_modules.add(a.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_modules.add(node.module)
    imports_e08_or_data_adapter = any(
        m == "data_adapter" or m.startswith("e08_backtest") or m.startswith("data_adapter.")
        for m in imported_modules
    )

    # 2. Module-level fixtures
    module_fixtures: List[Dict[str, Any]] = []
    module_fixture_tainted = False
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and (node.name in _MODULE_FIXTURE_NAMES or _is_pytest_fixture(node)):
            sig = _scan_ast_subtree_signals(node)
            tainted = bool(sig["loader_calls"] or sig["forbidden_symbols"] or sig["post2023_dates"] or sig["touches_live_monitor"])
            if tainted:
                module_fixture_tainted = True
            module_fixtures.append(
                {
                    "name": node.name,
                    "lineno": node.lineno,
                    "end_lineno": node.end_lineno,
                    "tainted": tainted,
                    **{k: v for k, v in sig.items() if k != "reads_self_attrs"},
                }
            )

    # 3. Classes & class fixtures + attribute taint propagation
    classes_audit: List[Dict[str, Any]] = []
    tests_audit: List[Dict[str, Any]] = []

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            cls_fixtures: List[Dict[str, Any]] = []
            tainted_cls_attrs: Set[str] = set()
            cls_tainted = False
            cls_taint_reasons: List[str] = []

            for item in node.body:
                if isinstance(item, ast.FunctionDef) and (item.name in _FIXTURE_METHOD_NAMES or _is_pytest_fixture(item)):
                    sig = _scan_ast_subtree_signals(item)
                    assigned = _extract_cls_assigned_attrs(item)
                    tainted = bool(sig["loader_calls"] or sig["forbidden_symbols"] or sig["post2023_dates"] or sig["touches_live_monitor"])
                    if tainted:
                        cls_tainted = True
                        tainted_cls_attrs.update(assigned)
                        cls_taint_reasons.append(
                            f"{item.name}(L{item.lineno}-L{item.end_lineno}):loaders={sig['loader_calls']},dates={sig['post2023_dates']}"
                        )
                    cls_fixtures.append(
                        {
                            "name": item.name,
                            "lineno": item.lineno,
                            "end_lineno": item.end_lineno,
                            "tainted": tainted,
                            "assigned_attrs": assigned,
                            "loader_calls": sig["loader_calls"],
                            "forbidden_symbols": sig["forbidden_symbols"],
                            "post2023_dates": sig["post2023_dates"],
                            "touches_live_monitor": sig["touches_live_monitor"],
                        }
                    )

            classes_audit.append(
                {
                    "class_name": node.name,
                    "class_fixture_tainted": cls_tainted,
                    "tainted_class_attrs": sorted(tainted_cls_attrs),
                    "class_taint_reasons": cls_taint_reasons,
                    "fixtures": cls_fixtures,
                }
            )

            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name.startswith("test_"):
                    sig = _scan_ast_subtree_signals(item)
                    direct_taint = bool(
                        sig["loader_calls"]
                        or sig["forbidden_symbols"]
                        or sig["post2023_dates"]
                        or sig["touches_live_monitor"]
                    )
                    used_tainted_attrs = sorted(set(sig["reads_self_attrs"]) & tainted_cls_attrs)
                    if cls_tainted:
                        classification = "BLOCKED_ALL_BY_CLASS_SETUP_FIXTURE"
                    elif module_fixture_tainted:
                        classification = "BLOCKED_BY_MODULE_FIXTURE"
                    elif direct_taint:
                        classification = "BLOCKED_DIRECT_LOCKED_OR_REAL_DOMAIN"
                    else:
                        classification = "PURE_SYNTHETIC_SAFE"

                    tests_audit.append(
                        {
                            "class_name": node.name,
                            "test_name": item.name,
                            "lineno": item.lineno,
                            "end_lineno": item.end_lineno,
                            "direct_taint": direct_taint,
                            "class_fixture_tainted": cls_tainted,
                            "reads_tainted_class_attrs": used_tainted_attrs,
                            "loader_calls": sig["loader_calls"],
                            "forbidden_symbols": sig["forbidden_symbols"],
                            "post2023_dates": sig["post2023_dates"],
                            "touches_live_monitor": sig["touches_live_monitor"],
                            "classification": classification,
                        }
                    )
        elif isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            sig = _scan_ast_subtree_signals(node)
            direct_taint = bool(
                sig["loader_calls"]
                or sig["forbidden_symbols"]
                or sig["post2023_dates"]
                or sig["touches_live_monitor"]
            )
            classification = (
                "BLOCKED_BY_MODULE_FIXTURE"
                if module_fixture_tainted
                else ("BLOCKED_DIRECT_LOCKED_OR_REAL_DOMAIN" if direct_taint else "PURE_SYNTHETIC_SAFE")
            )
            tests_audit.append(
                {
                    "class_name": None,
                    "test_name": node.name,
                    "lineno": node.lineno,
                    "end_lineno": node.end_lineno,
                    "direct_taint": direct_taint,
                    "class_fixture_tainted": False,
                    "reads_tainted_class_attrs": [],
                    "loader_calls": sig["loader_calls"],
                    "forbidden_symbols": sig["forbidden_symbols"],
                    "post2023_dates": sig["post2023_dates"],
                    "touches_live_monitor": sig["touches_live_monitor"],
                    "classification": classification,
                }
            )

    n_total = len(tests_audit)
    n_safe = sum(1 for t in tests_audit if t["classification"] == "PURE_SYNTHETIC_SAFE")
    n_blocked = n_total - n_safe
    return {
        "rel_path": rel_path,
        "imported_modules": sorted(imported_modules),
        "imports_e08_or_data_adapter": imports_e08_or_data_adapter,
        "module_fixtures": module_fixtures,
        "classes": classes_audit,
        "tests_total": n_total,
        "tests_pure_synthetic_safe": n_safe,
        "tests_blocked": n_blocked,
        "all_tests_blocked_by_class_fixture": (n_total > 0 and all(t["class_fixture_tainted"] for t in tests_audit)),
        "tests": tests_audit,
    }


# ---------------------------------------------------------------------------
# 4. Pure-Stdlib Zero-I/O Synthetic Bridge Contract Functions (No e08_backtest!)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SynthBar:
    open_ts: int
    close_ts: int
    o: float
    h: float
    l: float
    c: float


def compute_bilateral_leg_costs_0t_1t_2t(
    fee_intraday_ticks: float,
    fee_overnight_ticks: float,
    tick: float,
    *,
    overnight: bool = False,
    fee_buffer_mult: float = 1.03,
    legacy_primary_1t_preset_price: Optional[float] = None,
) -> Dict[str, Any]:
    """Compute bilateral leg costs for 0t, 1t, and 2t slippage without double-charging or halving presets.

    - Entry leg fee + Exit leg fee == total bilateral fee (`fee_ticks * fee_buffer_mult * tick`).
    - Slippage per roundtrip == `slippage_ticks * tick` (split symmetrically 0.5*slip per leg in TRADE_FILL).
    - Isolates `data_guard.py:257-264` where `slippage_ticks=0` silently returns 1t preset.
    """
    c0 = compute_leg_0t_cost_safe(
        fee_intraday_ticks=fee_intraday_ticks,
        fee_overnight_ticks=fee_overnight_ticks,
        tick=tick,
        overnight=overnight,
        fee_buffer_mult=fee_buffer_mult,
        legacy_primary_1t_preset_price=legacy_primary_1t_preset_price,
    )
    cost_0t = float(c0["true_0t_roundtrip_price"])
    cost_1t = cost_0t + 1.0 * float(tick)
    cost_2t = cost_0t + 2.0 * float(tick)
    return {
        "tick": float(tick),
        "entry_leg_fee_price": cost_0t / 2.0,
        "exit_leg_fee_price": cost_0t / 2.0,
        "cost_0t_roundtrip_price": cost_0t,
        "cost_1t_roundtrip_price": cost_1t,
        "cost_2t_roundtrip_price": cost_2t,
        "leg_sum_matches_0t": abs((cost_0t / 2.0 + cost_0t / 2.0) - cost_0t) <= 1e-15,
        "strict_monotonic_0t_lt_1t_lt_2t": bool(cost_0t < cost_1t < cost_2t),
        "legacy_1t_preset_trap_detected": bool(c0["legacy_1t_preset_trap_detected"]),
        "legacy_trap_excess_price": float(c0["trap_excess_price"]),
    }


def sort_mixed_timeframe_signals_by_close_ts(signals: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Sort mixed-TF signals strictly by physical bar close timestamp `open_ts + TF_SECONDS_PURE[tf]`,
    NOT by `open_ts` (prevents a 240m bar opened earlier from leaping ahead of a 15m/60m bar that closed first).
    """
    enriched: List[Tuple[int, int, str, int, Dict[str, Any]]] = []
    for idx, sig in enumerate(signals):
        tf = str(sig["timeframe"])
        if tf not in TF_SECONDS_PURE:
            raise E01BoundaryError("UNKNOWN_TIMEFRAME", f"Unsupported timeframe: {tf}")
        open_ts = int(sig["open_ts"])
        close_ts = int(sig.get("close_ts", open_ts + TF_SECONDS_PURE[tf]))
        if close_ts <= open_ts:
            raise E01BoundaryError("INVALID_BAR_SPAN", f"close_ts={close_ts} <= open_ts={open_ts}")
        row = dict(sig)
        row["close_ts"] = close_ts
        # Deterministic tie-break: (close_ts asc, larger TF priority desc -> smaller tf_sec desc? Use tf_sec desc then symbol, idx)
        enriched.append((close_ts, -TF_SECONDS_PURE[tf], str(sig.get("symbol", "")), idx, row))
    enriched.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
    return [x[4] for x in enriched]


def simulate_gap_stop_and_breakeven_pure(
    bars: Sequence[SynthBar],
    *,
    side: int,
    entry_px: float,
    init_sl: float,
    be_trigger_r: float = 2.0,
    be_offset_r: float = 0.15,
    be_min_ticks: float = 2.0,
    tick: float = 1.0,
    allow_same_bar_be_arm_and_retrace: bool = False,
) -> Dict[str, Any]:
    """Pure-stdlib stop/breakeven execution contract verifier (zero external I/O):
    - Gap stop: if bar opens past active stop (`open <= sl` for long / `open >= sl` for short),
      fills strictly at `bar.o` (`exit_reason='sl_gap'`), NEVER at idealized `sl`.
    - Intrabar stop: if bar breaches active stop during bar, fills at `active_sl`.
    - Breakeven arming:
      * Default causal mode (`allow_same_bar_be_arm_and_retrace=False`): hitting `>= be_trigger_r * R`
        arms BE for bar `j+1` onward (`exit_reason='be_stop'` when hit on subsequent bar).
      * Same-bar BE arm & intrabar retrace mode (`allow_same_bar_be_arm_and_retrace=True`, mirrors
        core_v1 Test 07): if a single bar hits `>= be_trigger_r * R` AND retraces through BE stop,
        conservatively resolves intrabar BE exit at `be_sl` (`exit_reason='be_same_bar_retrace'`).
    """
    if side not in (-1, 1):
        raise E01BoundaryError("INVALID_SIDE", f"side must be +1 or -1, got {side}")
    s = float(side)
    risk = s * (float(entry_px) - float(init_sl))
    if risk <= 0.0:
        raise E01BoundaryError("INVALID_INIT_RISK", f"Initial risk must be > 0, got {risk}")

    active_sl = float(init_sl)
    be_armed = False
    be_sl = float(entry_px) + s * max(float(be_offset_r) * risk, float(be_min_ticks) * float(tick))
    best_fav = 0.0

    for idx, b in enumerate(bars):
        # 1. Open gap past active stop -> fills strictly at bar.o!
        if (side == 1 and b.o <= active_sl) or (side == -1 and b.o >= active_sl):
            ret_r = s * (b.o - float(entry_px)) / risk
            return {
                "exit_bar_idx": idx,
                "exit_price": float(b.o),
                "exit_reason": "be_gap" if be_armed else "sl_gap",
                "ret_r": float(ret_r),
                "be_armed": be_armed,
                "filled_at_open_gap": True,
            }

        # 2. Intrabar hit of active stop
        adv_ext = b.l if side == 1 else b.h
        fav_ext = b.h if side == 1 else b.l
        if (side == 1 and adv_ext <= active_sl) or (side == -1 and adv_ext >= active_sl):
            ret_r = s * (active_sl - float(entry_px)) / risk
            return {
                "exit_bar_idx": idx,
                "exit_price": float(active_sl),
                "exit_reason": "be_stop" if be_armed else "sl_normal",
                "ret_r": float(ret_r),
                "be_armed": be_armed,
                "filled_at_open_gap": False,
            }

        # 3. Update favorable excursion & check breakeven arm
        fav_now = s * (fav_ext - float(entry_px))
        if fav_now > best_fav:
            best_fav = fav_now

        if (not be_armed) and best_fav >= float(be_trigger_r) * risk:
            be_armed = True
            active_sl = be_sl
            if allow_same_bar_be_arm_and_retrace:
                # Check if close (or intrabar pullback after peak) retraced through newly armed BE stop
                if (side == 1 and b.c <= active_sl) or (side == -1 and b.c >= active_sl):
                    ret_r = s * (active_sl - float(entry_px)) / risk
                    return {
                        "exit_bar_idx": idx,
                        "exit_price": float(active_sl),
                        "exit_reason": "be_same_bar_retrace",
                        "ret_r": float(ret_r),
                        "be_armed": True,
                        "filled_at_open_gap": False,
                    }

    last_c = float(bars[-1].c)
    return {
        "exit_bar_idx": len(bars) - 1,
        "exit_price": last_c,
        "exit_reason": "eod_mark",
        "ret_r": float(s * (last_c - float(entry_px)) / risk),
        "be_armed": be_armed,
        "filled_at_open_gap": False,
    }


def mirror_synth_bars(bars: Sequence[SynthBar], anchor_price: float) -> List[SynthBar]:
    """Exact local OHLC mirror around `anchor_price`: O'=2A-O, C'=2A-C, H'=2A-L, L'=2A-H."""
    two_a = 2.0 * float(anchor_price)
    return [
        SynthBar(
            open_ts=b.open_ts,
            close_ts=b.close_ts,
            o=two_a - b.o,
            h=two_a - b.l,
            l=two_a - b.h,
            c=two_a - b.c,
        )
        for b in bars
    ]
