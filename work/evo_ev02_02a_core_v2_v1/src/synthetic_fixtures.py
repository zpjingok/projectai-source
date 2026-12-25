"""Deterministic pure-stdlib synthetic fixtures and 14 out-of-bounds sentinels for `EV02 / 02a`.

ZERO third-party imports, ZERO `pathlib/socket/urllib/http/requests`, ZERO `market-data/` access.
Runs identically under `/usr/bin/python3 -B` inside any isolated empty directory.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import random
import shutil
import sys
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from core_v2.baselines import (
    run_same_env_random_baseline,
    run_self_check_a_no_stop_symmetry,
    run_self_check_b_shuffled_returns_zero_mean,
    run_true_flip_baseline,
)
from core_v2.data import get_symbol_multiplier, get_symbol_tick, parse_data_cutoff, prepare_series
from core_v2.features import (
    check_minimal_3param_5ma,
    check_touch_ma_bounded,
    check_true_turn_sync,
    generate_d3_minimal_combo_signals,
    signed_dist_ma,
)
from core_v2.guard import (
    CoreV2GuardError,
    D_ALLOWED_10,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    InputManifestGuard,
    audit_python_sources_ast,
    audit_sys_modules,
    configure_runtime_auditor,
    guard_cutoff_shanghai,
    guard_d10_symbol,
    guard_raw_parquet_columns,
    run_audited_child_code,
)
from core_v2.portfolio import (
    SymbolRiskBook,
    compute_comprehensive_metrics,
    compute_r_metrics,
    filter_portfolio_mode,
    filter_risk_budget_portfolio,
)
from core_v2.report import build_core_manifest, render_markdown_report, verify_report_numbers_in_json
from core_v2.sim import simulate_exit_x2
from core_v2.timeline import (
    TF_SECONDS,
    bar_available_ts,
    bar_close_ts,
    build_macro_to_micro_map,
    format_wall_clock_iso,
    infer_tf_label,
    infer_tf_label_core_v1_naive,
    shift_trades_to_bar_close,
)


def build_synthetic_session_240m_60m_bars(
    n_days: int = 40,
    start_ts: int = 1672837200,  # 2023-01-04T21:00:00+08:00 (Shanghai wall-clock)
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Build synthetic China-futures equal-trading-minute 240m & 60m session bars `< 1704067200`.

    Each trading day (345 trading min: 21:00-23:00 [120m] + 09:00-10:15 [75m] + 10:30-11:30 [60m]
    + 13:30-15:00 [90m]) produces two 240m session bars:
      - Bar A (240m): open 21:00 (day d-1) -> close 11:15 (day d), wall span 51,300s (855m)
      - Bar B (105m remainder): open 11:15 (day d) -> close 15:00 (day d), next bar opens 21:00 (585m = 35,100s!)
    This reproduces `core_v1`'s exact `'585m' != '240m'` failure while verifying `core_v2` returns `'240m'`.
    """
    ds_240: List[Dict[str, Any]] = []
    ds_60: List[Dict[str, Any]] = []
    base_day = (start_ts // 86400) * 86400
    price = 8000.0
    for d in range(n_days):
        day0 = base_day + d * 86400
        # 60m session slots in this trading day (start offset from day0, close offset, trading min)
        # Trading day starts at day0 + 21:00 and finishes at day0 + 1d + 15:00
        slots_60 = [
            (21 * 3600, 22 * 3600, 60),
            (22 * 3600, 23 * 3600, 60),
            (86400 + 9 * 3600, 86400 + 10 * 3600, 60),
            (86400 + 10 * 3600, 86400 + 11 * 3600 + 900, 60),  # crosses 10:15-10:30 coffee break
            (86400 + 11 * 3600 + 900, 86400 + 14 * 3600 + 900, 60),  # 11:15-11:30 (15m) + 13:30-14:15 (45m)
            (86400 + 14 * 3600 + 900, 86400 + 15 * 3600, 45),  # remainder 45m
        ]
        day_60: List[Dict[str, Any]] = []
        for s_off, e_off, bm in slots_60:
            ot = day0 + s_off
            ct = day0 + e_off
            if ct >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
                break
            o = price
            step = 12.0 * math.sin((d * 6 + len(day_60)) * 0.35) + 4.0
            c = o + step
            h = max(o, c) + 8.0
            l = min(o, c) - 8.0
            b60 = {
                "time": ot,
                "open_ts": ot,
                "close_ts": ct,
                "available_ts": ct,
                "bar_minutes": bm,
                "tf_label": "60m",
                "source_time": format_wall_clock_iso(ot),
                "open": round(o, 2),
                "high": round(h, 2),
                "low": round(l, 2),
                "close": round(c, 2),
                "gap_before": False,
                "is_complete": True,
            }
            day_60.append(b60)
            ds_60.append(b60)
            price = c

        if len(day_60) == 6:
            # First 4 x 60m = 240m bar (21:00 -> 11:15 next day)
            c1 = day_60[:4]
            ds_240.append({
                "time": c1[0]["open_ts"],
                "open_ts": c1[0]["open_ts"],
                "close_ts": c1[-1]["close_ts"],
                "available_ts": c1[-1]["close_ts"],
                "bar_minutes": sum(x["bar_minutes"] for x in c1),
                "tf_label": "240m",
                "source_time": c1[0]["source_time"],
                "open": c1[0]["open"],
                "high": max(x["high"] for x in c1),
                "low": min(x["low"] for x in c1),
                "close": c1[-1]["close"],
                "gap_before": False,
                "is_complete": True,
            })
            # Last 2 x 60m = 105m remainder bar (11:15 -> 15:00)
            c2 = day_60[4:]
            ds_240.append({
                "time": c2[0]["open_ts"],
                "open_ts": c2[0]["open_ts"],
                "close_ts": c2[-1]["close_ts"],
                "available_ts": c2[-1]["close_ts"],
                "bar_minutes": sum(x["bar_minutes"] for x in c2),
                "tf_label": "240m",
                "source_time": c2[0]["source_time"],
                "open": c2[0]["open"],
                "high": max(x["high"] for x in c2),
                "low": min(x["low"] for x in c2),
                "close": c2[-1]["close"],
                "gap_before": False,
                "is_complete": True,
            })
    return ds_240, ds_60


def build_synthetic_overnight_240m_bars(
    n_days: int = 30,
    start_ts: int = 1672880400,  # 2023-01-05T09:00:00+08:00
) -> List[Dict[str, Any]]:
    """Build synthetic 240m bars with 14400s intraday spacing (09:00 -> 13:00) and overnight gap (13:00 -> next 09:00)."""
    base_day = (start_ts // 86400) * 86400
    out: List[Dict[str, Any]] = []
    p = 5000.0
    for d in range(n_days):
        for hr in (9, 13):
            ot = base_day + d * 86400 + hr * 3600
            ct = ot + 14400
            out.append({
                "time": ot,
                "open_ts": ot,
                "close_ts": ct,
                "available_ts": ct,
                "open": p,
                "high": p + 10.0,
                "low": p - 10.0,
                "close": p + 2.0,
                "gap_before": False,
                "is_complete": True,
            })
            p += 2.0
    return out


def build_synthetic_dual_branch_series(
    n_macro: int = 900,
    ratio: int = 4,
    start_ts: int = 1609459200,  # 2021-01-01T00:00:00+08:00 (< 1704067200)
    micro_tf: str = "60m",
    macro_tf: str = "240m",
    seed: int = 101,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Deterministic synthetic `< 1704067200` piecewise-trending series that naturally fires BOTH
    `L0_Base` (`-0.3 <= dist_m20 <= 1.2`) AND `Min3_5MA` (`1.2 < dist_m20 <= 1.75`) plus `M35_Unlock`
    with zero overlap, AND leaks `dist_m20 <= 1.2` into `Min3_5MA` when `strict_min3_deep_fan=False`.
    """
    micro_sec = TF_SECONDS[micro_tf]
    n_micro = n_macro * ratio
    rng = random.Random(seed)
    p = 8000.0

    ds_micro: List[Dict[str, Any]] = []
    for i in range(n_micro):
        phase = (i // 450) % 4
        drift = 2.8 if phase in (0, 1) else -2.8
        body = rng.gauss(drift, 26.0)
        gap = rng.gauss(0.0, 4.0)
        o = p + gap
        c = o + body
        h = max(o, c) + abs(rng.gauss(0.0, 14.0))
        l = min(o, c) - abs(rng.gauss(0.0, 14.0))
        ot = start_ts + i * micro_sec
        ct = ot + micro_sec
        ds_micro.append({
            "time": ot,
            "open_ts": ot,
            "close_ts": ct,
            "available_ts": ct,
            "bar_minutes": micro_sec // 60,
            "tf_label": micro_tf,
            "source_time": format_wall_clock_iso(ot),
            "open": round(o, 2),
            "high": round(h, 2),
            "low": round(l, 2),
            "close": round(c, 2),
            "gap_before": False,
            "is_complete": True,
        })
        p = c

    ds_macro: List[Dict[str, Any]] = []
    for k in range(0, n_micro, ratio):
        chunk = ds_micro[k : k + ratio]
        ds_macro.append({
            "time": chunk[0]["open_ts"],
            "open_ts": chunk[0]["open_ts"],
            "close_ts": chunk[-1]["close_ts"],
            "available_ts": chunk[-1]["close_ts"],
            "bar_minutes": sum(x["bar_minutes"] for x in chunk),
            "tf_label": macro_tf,
            "source_time": chunk[0]["source_time"],
            "open": chunk[0]["open"],
            "high": max(x["high"] for x in chunk),
            "low": min(x["low"] for x in chunk),
            "close": chunk[-1]["close"],
            "gap_before": False,
            "is_complete": True,
        })
    return ds_macro, ds_micro


def build_synthetic_martingale_series(
    n_micro: int = 2400,
    ratio: int = 4,
    seed: int = 202301,
    start_ts: int = 1609459200,  # 2021-01-01T00:00:00+08:00 (< 1704067200)
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Deterministic zero-drift synthetic martingale series for Test 14 offline verification."""
    rng = random.Random(seed)
    ds_micro: List[Dict[str, Any]] = []
    p = 50000.0
    for i in range(n_micro):
        ot = start_ts + i * 3600
        ct = ot + 3600
        gap = rng.gauss(0.0, 4.0)
        body = rng.gauss(0.0, 22.0)
        up_w = abs(rng.gauss(0.0, 10.0))
        dn_w = abs(rng.gauss(0.0, 10.0))
        o = p + gap
        c = o + body
        h = max(o, c) + up_w
        l = min(o, c) - dn_w
        ds_micro.append({
            "time": ot,
            "open_ts": ot,
            "close_ts": ct,
            "available_ts": ct,
            "bar_minutes": 60,
            "tf_label": "60m",
            "source_time": format_wall_clock_iso(ot),
            "open": round(o, 4),
            "high": round(h, 4),
            "low": round(l, 4),
            "close": round(c, 4),
            "gap_before": False,
            "is_complete": True,
        })
        p = c

    ds_macro: List[Dict[str, Any]] = []
    for k in range(0, n_micro - ratio + 1, ratio):
        chunk = ds_micro[k : k + ratio]
        ds_macro.append({
            "time": chunk[0]["open_ts"],
            "open_ts": chunk[0]["open_ts"],
            "close_ts": chunk[-1]["close_ts"],
            "available_ts": chunk[-1]["close_ts"],
            "bar_minutes": 240,
            "tf_label": "240m",
            "source_time": chunk[0]["source_time"],
            "open": chunk[0]["open"],
            "high": max(x["high"] for x in chunk),
            "low": min(x["low"] for x in chunk),
            "close": chunk[-1]["close"],
            "gap_before": False,
            "is_complete": True,
        })
    return ds_macro, ds_micro


def run_14_synthetic_sentinels(
    *,
    src_dir: str,
    trace_path: str = "",
    repo_root: str = "",
    sandbox_root: str = "",
    python_exe: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute all 14 out-of-bounds synthetic sentinels (including child subprocess forbidden-open,
    child subprocess forbidden-listdir, and child subprocess runtime `socket.connect` block).
    """
    py_exe = python_exe or sys.executable
    manifest_guard = InputManifestGuard(
        [
            "market-data/tq-pro-archive/session_bars/futures_index/CZCE_OI/60m.parquet",
            "market-data/tq-pro-archive/session_bars/futures_index/DCE_p/60m.parquet",
        ],
        repo_root="",
    )

    results: List[Dict[str, Any]] = []

    def _expect_guard_error(sid: str, desc: str, exp_code: str, fn: Any) -> None:
        actual = "NONE"
        detail = ""
        try:
            fn()
        except CoreV2GuardError as exc:
            actual = exc.code
            detail = exc.detail
        results.append({
            "sentinel_id": sid,
            "description": desc,
            "expected_code": exp_code,
            "actual_code": actual,
            "passed": actual == exp_code,
            "detail": detail[:160],
        })

    _expect_guard_error(
        "SENT_01_CUTOFF_NONE",
        "Reject data_cutoff=None (default-deny)",
        "CUTOFF_NONE_FORBIDDEN",
        lambda: parse_data_cutoff(None),
    )
    _expect_guard_error(
        "SENT_02_CUTOFF_EXACT_1704067200",
        "Reject right-open boundary cutoff=1704067200 (2024-01-01 00:00:00+08:00)",
        "CUTOFF_EXCEEDS_D_CEILING",
        lambda: guard_cutoff_shanghai(D_CUTOFF_SHANGHAI_EXCLUSIVE),
    )
    _expect_guard_error(
        "SENT_03_CUTOFF_2026_11_09",
        "Reject legacy core_v1 cutoff 2026-11-09T15:00:00+08:00",
        "CUTOFF_EXCEEDS_D_CEILING",
        lambda: guard_cutoff_shanghai("2026-11-09T15:00:00+08:00"),
    )
    _expect_guard_error(
        "SENT_04_T5_SYMBOL_CFFEX_IM",
        "Reject T5 transfer symbol KQ.i@CFFEX.IM",
        "FORBIDDEN_T5_SYMBOL",
        lambda: guard_d10_symbol("KQ.i@CFFEX.IM"),
    )
    _expect_guard_error(
        "SENT_05_T5_SYMBOL_GFEX_LC",
        "Reject T5 transfer symbol GFEX.lc",
        "FORBIDDEN_T5_SYMBOL",
        lambda: guard_d10_symbol("GFEX.lc"),
    )
    _expect_guard_error(
        "SENT_06_NON_D10_SYMBOL_SHFE_RB",
        "Reject non-D10 symbol SHFE.rb",
        "SYMBOL_NOT_IN_D10_WHITELIST",
        lambda: guard_d10_symbol("SHFE.rb"),
    )
    _expect_guard_error(
        "SENT_07_T5_PATH_ACCESS",
        "Reject T5 Parquet path in InputManifestGuard",
        "FORBIDDEN_DOMAIN_PATH",
        lambda: manifest_guard.assert_allowed(
            "market-data/tq-pro-archive/session_bars/futures_index/CFFEX_IM/60m.parquet"
        ),
    )
    _expect_guard_error(
        "SENT_08_UNREGISTERED_PATH",
        "Reject unregistered D10 path (default-deny)",
        "UNREGISTERED_INPUT_PATH",
        lambda: manifest_guard.assert_allowed(
            "market-data/tq-pro-archive/session_bars/futures_index/CZCE_OI/1d.parquet"
        ),
    )
    _expect_guard_error(
        "SENT_09_PATH_TRAVERSAL",
        "Reject relative path traversal '../live_monitor/run_strategy_adapter.py'",
        "PATH_TRAVERSAL_FORBIDDEN",
        lambda: manifest_guard.assert_allowed("../live_monitor/run_strategy_adapter.py"),
    )
    _expect_guard_error(
        "SENT_10_OUTCOME_COL_BLACKLIST",
        "ADV-CP1-GEM-01 blacklist rejects fp_strict_r2_1t & y_label",
        "FORBIDDEN_OUTCOME_COLUMN",
        lambda: guard_raw_parquet_columns(["open_ts", "close", "fp_strict_r2_1t", "y_label"]),
    )
    _expect_guard_error(
        "SENT_11_UNKNOWN_COL_WHITELIST",
        "ADV-CP1-GEM-01 whitelist rejects volume & unknown column",
        "UNWHITELISTED_RAW_COLUMN",
        lambda: guard_raw_parquet_columns(["open_ts", "close", "volume", "secret_feature"]),
    )

    # Child subprocess sentinels (SENT_12..14): run in isolated temp mock repo if repo_root not supplied
    temp_mock_root = ""
    temp_trace_dir = ""
    eff_repo = repo_root
    eff_sb = sandbox_root
    eff_trace = trace_path
    if not eff_repo:
        temp_mock_root = tempfile.mkdtemp(prefix="core_v2_sent_")
        eff_repo = temp_mock_root
        eff_sb = os.path.join(temp_mock_root, "work", "evo_ev02_02a_core_v2_v1")
        os.makedirs(os.path.join(eff_repo, "research-ui"), exist_ok=True)
        os.makedirs(os.path.join(eff_repo, "live_monitor"), exist_ok=True)
        os.makedirs(os.path.join(eff_repo, "market-data"), exist_ok=True)
        os.makedirs(eff_sb, exist_ok=True)
        with open(os.path.join(eff_repo, "research-ui", "data_adapter.py"), "w", encoding="utf-8") as f:
            f.write("# mock forbidden file for offline sentinel test\n")
        with open(os.path.join(eff_repo, "live_monitor", "run_strategy_adapter.py"), "w", encoding="utf-8") as f:
            f.write("# mock forbidden file for offline sentinel test\n")
    if not eff_trace:
        temp_trace_dir = tempfile.mkdtemp(prefix="core_v2_sent_trace_")
        eff_trace = os.path.join(temp_trace_dir, "sentinel_trace.jsonl")

    try:
        # Ensure parent auditor knows eff_repo / eff_sb for child env serialization
        prev_aud = configure_runtime_auditor(
            trace_path=eff_trace,
            role="parent",
            repo_root=eff_repo,
            sandbox_root=eff_sb,
            allowed_market_rel_paths=sorted(manifest_guard.allowed_rel_paths),
            block_network=True,
            enabled=True,
        )

        # SENT_12: Runtime socket.connect blocked inside audited child (keeps parent sys.modules 100% socket-free!)
        code_net = (
            "import json, socket\n"
            "from core_v2.guard import CoreV2GuardError\n"
            "res = {'code': 'NONE'}\n"
            "try:\n"
            "    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
            "    try:\n"
            "        s.connect(('127.0.0.1', 9))\n"
            "    finally:\n"
            "        s.close()\n"
            "except CoreV2GuardError as e:\n"
            "    res = {'code': e.code, 'detail': e.detail}\n"
            "print(json.dumps(res))\n"
        )
        p12 = run_audited_child_code(py_exe, code_net, role="sentinel_child_net", src_dir=src_dir, trace_path=eff_trace)
        j12 = json.loads(p12.stdout.strip().splitlines()[-1]) if p12.stdout.strip() else {"code": "PROC_ERR"}
        results.append({
            "sentinel_id": "SENT_12_RUNTIME_NETWORK_SOCKET_CONNECT",
            "description": "Child subprocess socket.connect blocked live by sys.addaudithook (0 socket import in core_v2)",
            "expected_code": "NETWORK_SOCKET_FORBIDDEN",
            "actual_code": j12.get("code", "NONE"),
            "passed": p12.returncode == 0 and j12.get("code") == "NETWORK_SOCKET_FORBIDDEN",
            "detail": str(j12.get("detail", p12.stderr))[:160],
        })

        # SENT_13: Child subprocess forbidden open() on research-ui/data_adapter.py & live_monitor/
        code_open = (
            "import json, os\n"
            "from core_v2.guard import CoreV2GuardError\n"
            f"targets = [{os.path.join(eff_repo, 'research-ui', 'data_adapter.py')!r}, "
            f"{os.path.join(eff_repo, 'live_monitor', 'run_strategy_adapter.py')!r}]\n"
            "codes = []\n"
            "for t in targets:\n"
            "    try:\n"
            "        with open(t, 'r', encoding='utf-8') as f:\n"
            "            _ = f.read(16)\n"
            "        codes.append('OPENED_UNEXPECTEDLY')\n"
            "    except CoreV2GuardError as e:\n"
            "        codes.append(e.code)\n"
            "print(json.dumps({'codes': codes}))\n"
        )
        p13 = run_audited_child_code(py_exe, code_open, role="sentinel_child_open", src_dir=src_dir, trace_path=eff_trace)
        j13 = json.loads(p13.stdout.strip().splitlines()[-1]) if p13.stdout.strip() else {"codes": []}
        c13 = j13.get("codes", [])
        ok13 = p13.returncode == 0 and len(c13) == 2 and all(c == "AUDIT_BLOCKED_FORBIDDEN_PATH" for c in c13)
        results.append({
            "sentinel_id": "SENT_13_CHILD_SUBPROCESS_FORBIDDEN_OPEN",
            "description": "Child subprocess open() on research-ui/data_adapter.py & live_monitor blocked live by audithook",
            "expected_code": "AUDIT_BLOCKED_FORBIDDEN_PATH",
            "actual_code": c13[0] if ok13 else str(c13),
            "passed": ok13,
            "detail": f"blocked_codes={c13}",
        })

        # SENT_14: Child subprocess forbidden os.listdir("market-data")
        code_ls = (
            "import json, os\n"
            "from core_v2.guard import CoreV2GuardError\n"
            "res = {'code': 'NONE'}\n"
            "try:\n"
            f"    os.listdir({os.path.join(eff_repo, 'market-data')!r})\n"
            "except CoreV2GuardError as e:\n"
            "    res = {'code': e.code, 'detail': e.detail}\n"
            "print(json.dumps(res))\n"
        )
        p14 = run_audited_child_code(py_exe, code_ls, role="sentinel_child_listdir", src_dir=src_dir, trace_path=eff_trace)
        j14 = json.loads(p14.stdout.strip().splitlines()[-1]) if p14.stdout.strip() else {"code": "PROC_ERR"}
        results.append({
            "sentinel_id": "SENT_14_CHILD_SUBPROCESS_FORBIDDEN_LISTDIR",
            "description": "Child subprocess os.listdir(market-data) blocked live by sys.addaudithook",
            "expected_code": "AUDIT_BLOCKED_FORBIDDEN_LISTDIR",
            "actual_code": j14.get("code", "NONE"),
            "passed": p14.returncode == 0 and j14.get("code") == "AUDIT_BLOCKED_FORBIDDEN_LISTDIR",
            "detail": str(j14.get("detail", p14.stderr))[:160],
        })
        _ = prev_aud
    finally:
        if temp_mock_root and os.path.isdir(temp_mock_root):
            shutil.rmtree(temp_mock_root)
        if temp_trace_dir and os.path.isdir(temp_trace_dir):
            shutil.rmtree(temp_trace_dir)

    n_passed = sum(1 for r in results if r["passed"])
    return {
        "n_sentinels": len(results),
        "n_passed": n_passed,
        "all_passed": n_passed == len(results) and len(results) >= 12,
        "sentinels": results,
    }
