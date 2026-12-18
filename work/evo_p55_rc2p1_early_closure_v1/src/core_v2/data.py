"""Isolated market data loading, pre-materialization `< 1704067200` cutoff enforcement,
explicit whitelist + dual-lock column guard, real per-symbol tick table, and standalone
causal gap-resetting `prepare_series` (`SMA{3,5,10,20,35,60,120,168,300}` + `ATR14`).

Zero imports from `e08_backtest`, `quant_lib`, `live_monitor`, or `research-ui/data_adapter`.
Pure Python 3.9.6 standard library ONLY (delegates Parquet pushdown to isolated subprocess worker).
"""
from __future__ import annotations

from collections import deque
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .guards import (
    ALLOWED_OHLC_CLOCK_COLUMNS,
    D10_ALLOWED_SET,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    CutoffViolationError,
    WhitelistViolationError,
    normalize_symbol_code,
    validate_columns_dual_lock,
    validate_cutoff_shanghai,
    validate_input_path,
    validate_symbol_d10,
)
from .timeline import (
    TF_MINUTES,
    TF_SECONDS,
    build_macro_to_micro_map,
    epoch_shanghai_wall_clock,
    format_wall_clock_iso,
    normalize_bar_metadata,
)

HERE = Path(__file__).resolve().parent
SANDBOX_DIR = HERE.parents[min(1, len(HERE.parents) - 1)]


def locate_repo_root_fail_closed(start: Path = HERE) -> Optional[Path]:
    """ADV-CP2-GEM-01 + ADV-RT-U20-03: return the repo root ONLY when the expected fixed depth
    (`<repo>/work/<sandbox>/src/core_v2`) holds the project markers (`work/`, `FROZEN.sha256`,
    and `runs/evolution_ledger.jsonl`, without probing `AGENTS.md`). NEVER falls open to an
    arbitrary ancestor directory: returns None otherwise so shallow `/tmp/<flat>` replays never crash.
    """
    parents = start.parents
    if len(parents) < 4:
        return None
    cand = parents[3]
    if (
        (cand / "work").is_dir()
        and parents[1].parent == cand / "work"
        and (cand / "e08_backtest/core_v1/FROZEN.sha256").is_file()
        and (cand / "runs/evolution_ledger.jsonl").is_file()
    ):
        return cand
    return None


REPO_ROOT: Optional[Path] = locate_repo_root_fail_closed()


def require_repo_root() -> Path:
    if REPO_ROOT is None:
        raise WhitelistViolationError("Repo root could not be located at the fixed depth; failing closed (ADV-CP2-GEM-01)")
    return REPO_ROOT

# Full 15-instrument static tick metadata table (CORE_V1_SPEC Test 9 parity; ZERO disk I/O).
# Data loading strictly enforces `D10_ALLOWED_SET` (10 authorized symbols, rejecting T5).
UNIVERSE_INSTRUMENTS: List[Tuple[str, str, float]] = [
    ("DCE.p", "棕榈油", 2.0),
    ("CZCE.OI", "菜籽油", 1.0),
    ("CZCE.SA", "纯碱", 1.0),
    ("CZCE.SH", "烧碱", 1.0),
    ("DCE.jm", "焦煤", 0.5),
    ("DCE.lh", "生猪", 5.0),
    ("GFEX.lc", "碳酸锂", 50.0),
    ("INE.sc", "原油", 0.1),
    ("SHFE.ao", "氧化铝", 1.0),
    ("SHFE.br", "丁二烯橡胶", 5.0),
    ("SHFE.ni", "沪镍", 10.0),
    ("SHFE.ru", "天然橡胶", 5.0),
    ("SHFE.sn", "沪锡", 10.0),
    ("SHFE.sp", "纸浆", 2.0),
    ("CFFEX.IM", "中证1000", 0.2),
]

TICK_MAP: Dict[str, float] = {}
NAME_MAP: Dict[str, str] = {}
for _code, _cn_name, _tick in UNIVERSE_INSTRUMENTS:
    TICK_MAP[_code] = float(_tick)
    TICK_MAP["KQ.i@" + _code] = float(_tick)
    TICK_MAP["KQ.m@" + _code] = float(_tick)
    TICK_MAP["tianqin:KQ.i@" + _code] = float(_tick)
    NAME_MAP[_code] = _cn_name
    NAME_MAP["KQ.i@" + _code] = _cn_name

SECTOR_MAP: Dict[str, str] = {
    "DCE.p": "Oils_Agri",
    "CZCE.OI": "Oils_Agri",
    "DCE.lh": "Oils_Agri",
    "CZCE.SA": "Energy_Chem",
    "CZCE.SH": "Energy_Chem",
    "INE.sc": "Energy_Chem",
    "SHFE.br": "Energy_Chem",
    "SHFE.ru": "Energy_Chem",
    "SHFE.sp": "Energy_Chem",
    "DCE.jm": "Ferrous",
    "GFEX.lc": "Metals_NewEnergy",
    "SHFE.ao": "Metals_NewEnergy",
    "SHFE.ni": "Metals_NewEnergy",
    "SHFE.sn": "Metals_NewEnergy",
    "CFFEX.IM": "Equity_Index",
}

CORE_MA_PERIODS: Tuple[int, ...] = (3, 5, 10, 20, 35, 60)
LONG_MA_PERIODS: Tuple[int, ...] = (120, 168, 300)
ALL_MA_PERIODS: Tuple[int, ...] = CORE_MA_PERIODS + LONG_MA_PERIODS


def is_d10_symbol(symbol: str) -> bool:
    return normalize_symbol_code(symbol) in D10_ALLOWED_SET


def get_symbol_tick(symbol: str) -> float:
    """Return exact minimum price movement (`tick_size`) for `symbol`; raises `KeyError` if unknown."""
    if not symbol:
        raise KeyError("Empty symbol passed to get_symbol_tick")
    if symbol in TICK_MAP:
        return TICK_MAP[symbol]
    clean = normalize_symbol_code(symbol)
    if clean in TICK_MAP:
        return TICK_MAP[clean]
    m = re.match(r"^([A-Za-z]+\.[A-Za-z]+)\d+$", clean)
    if m and m.group(1) in TICK_MAP:
        return TICK_MAP[m.group(1)]
    raise KeyError("Unknown symbol '%s' (cleaned='%s') in core_v2 TICK_MAP" % (symbol, clean))


def get_symbol_sector(symbol: str) -> str:
    clean = normalize_symbol_code(symbol)
    if clean in SECTOR_MAP:
        return SECTOR_MAP[clean]
    for code, sec in SECTOR_MAP.items():
        if clean.startswith(code):
            return sec
    return "Other"


def parse_data_cutoff(
    data_cutoff: Any,
    *,
    enforce_d_cutoff: bool = True,
) -> Tuple[int, str]:
    """Parse and strictly validate `data_cutoff` against `< 1704067200` (2024-01-01 00:00:00+08:00)."""
    if data_cutoff is None:
        raise CutoffViolationError("data_cutoff=None is strictly forbidden in core_v2")
    if isinstance(data_cutoff, bool):
        raise CutoffViolationError("data_cutoff cannot be bool")
    if isinstance(data_cutoff, (int, float)):
        ts = int(data_cutoff)
    else:
        ts = epoch_shanghai_wall_clock(str(data_cutoff))
    if enforce_d_cutoff:
        ts = validate_cutoff_shanghai(ts)
    return ts, format_wall_clock_iso(ts)


def _is_gap(row: Dict[str, Any]) -> bool:
    gv = row.get("gap_before")
    if gv is True or str(gv).lower() in ("true", "yes", "1"):
        return True
    try:
        return float(gv) > 0
    except (TypeError, ValueError):
        return False


def _is_valid(row: Dict[str, Any]) -> bool:
    if not row.get("is_complete", True):
        return False
    if row.get("_load_quality_error") or row.get("source_conflict"):
        return False
    for k in ("open", "high", "low", "close"):
        v = row.get(k)
        if not isinstance(v, (int, float)) or not (v == v and abs(v) != float("inf")):
            return False
    return True


def ensure_long_mas(prep: Dict[str, Any], periods: Tuple[int, ...] = LONG_MA_PERIODS) -> None:
    """Compute causal SMA{120,168,300} resetting on invalid rows or gaps."""
    n = prep["n"]
    C = prep["C"]
    valid = prep["valid"]
    resets = prep["resets"]
    M = prep["M"]
    for p in periods:
        flag = "_v2_clean_%d" % p
        if p in M and len(M[p]) == n and prep.get(flag):
            continue
        arr: List[Optional[float]] = [None] * n
        w: deque = deque()
        s = 0.0
        for i in range(n):
            if not valid[i] or resets[i]:
                w.clear()
                s = 0.0
                if not valid[i]:
                    continue
            c = C[i]
            w.append(c)
            s += c
            if len(w) > p:
                s -= w.popleft()
            if len(w) == p:
                arr[i] = s / p
        M[p] = arr
        prep[flag] = True


def prepare_series(
    bars: List[Dict[str, Any]],
    *,
    include_long_mas: bool = True,
) -> Dict[str, Any]:
    """Standalone causal indicator preparation (`SMA{3,5,10,20,35,60,120,168,300}` + `ATR14`)."""
    n = len(bars)
    valid = [False] * n
    resets = [False] * n
    O = [0.0] * n
    H = [0.0] * n
    L_arr = [0.0] * n
    C = [0.0] * n
    times = [""] * n
    contig_run = [0] * n

    M: Dict[int, List[Optional[float]]] = {p: [None] * n for p in CORE_MA_PERIODS}
    A: List[Optional[float]] = [None] * n

    ma_windows: Dict[int, deque] = {p: deque() for p in CORE_MA_PERIODS}
    ma_sums: Dict[int, float] = {p: 0.0 for p in CORE_MA_PERIODS}
    tr_window: deque = deque()
    tr_sum = 0.0
    prev_c: Optional[float] = None
    run = 0

    for i, row in enumerate(bars):
        ok = _is_valid(row)
        gap = _is_gap(row)
        valid[i] = ok
        resets[i] = gap
        times[i] = str(row.get("source_time") or row.get("time") or "")
        if not ok or gap:
            for p in CORE_MA_PERIODS:
                ma_windows[p].clear()
                ma_sums[p] = 0.0
            tr_window.clear()
            tr_sum = 0.0
            prev_c = None
            run = 0
            if not ok:
                continue
        o = float(row["open"])
        h = float(row["high"])
        l_val = float(row["low"])
        c = float(row["close"])
        O[i], H[i], L_arr[i], C[i] = o, h, l_val, c
        run += 1
        contig_run[i] = run

        for p in CORE_MA_PERIODS:
            w = ma_windows[p]
            w.append(c)
            ma_sums[p] += c
            if len(w) > p:
                ma_sums[p] -= w.popleft()
            if len(w) == p:
                M[p][i] = ma_sums[p] / p

        tr = (h - l_val) if prev_c is None else max(h - l_val, abs(h - prev_c), abs(l_val - prev_c))
        tr_window.append(tr)
        tr_sum += tr
        if len(tr_window) > 14:
            tr_sum -= tr_window.popleft()
        if len(tr_window) == 14:
            A[i] = tr_sum / 14.0
        prev_c = c

    prep: Dict[str, Any] = {
        "n": n,
        "valid": valid,
        "resets": resets,
        "contig_run": contig_run,
        "O": O,
        "H": H,
        "L": L_arr,
        "C": C,
        "M": M,
        "A": A,
        "times": times,
        "_bars": bars,
    }
    if include_long_mas:
        ensure_long_mas(prep, LONG_MA_PERIODS)
    return prep


def load_bars_from_records(
    records: Sequence[Dict[str, Any]],
    *,
    symbol: str,
    timeframe: str,
    data_cutoff: Any,
    enforce_d10_symbol: bool = True,
) -> List[Dict[str, Any]]:
    """Pure-stdlib bar loader & dual-lock validator for in-memory/synthetic records.

    Enforces:
      - D10 symbol whitelist (unless `enforce_d10_symbol=False` for pure synthetic unit fixtures)
      - Hard cutoff `< 1704067200` (rejects `None` or `>= 1704067200`)
      - Dual-Lock Column Guard on every record's keys (rejects outcome/future/volume/OI keys)
      - Explicit `open_ts`, `close_ts`, `bar_minutes`, `tf_label` metadata on every bar (`ADV-02A-RT-03`)
    """
    if enforce_d10_symbol:
        validate_symbol_d10(symbol)
    cutoff_ts, _ = parse_data_cutoff(data_cutoff, enforce_d_cutoff=True)
    bar_mins = TF_MINUTES.get(timeframe)
    if bar_mins is None:
        raise ValueError("Unsupported timeframe: " + str(timeframe))

    meta_passthrough = {"time", "source_time", "available_ts", "is_complete", "gap_before", "tf_label"}
    out: List[Dict[str, Any]] = []
    for rec in records:
        data_keys = [k for k in rec.keys() if k not in meta_passthrough]
        validate_columns_dual_lock(data_keys, schema_columns=list(rec.keys()))
        norm = normalize_bar_metadata(rec, bar_minutes=bar_mins, tf_label=timeframe)
        if norm["close_ts"] >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
            continue
        if norm["close_ts"] <= cutoff_ts and norm.get("is_complete", True):
            out.append(norm)

    for b in out:
        if int(b["close_ts"]) >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
            raise CutoffViolationError("Post-2023 bar leaked after cutoff filter: %d" % int(b["close_ts"]))
    return out


def resolve_d10_index_parquet_relpath(symbol: str, timeframe: str) -> str:
    """Resolve canonical D10 index Parquet relative path matching E01 manifest."""
    clean = validate_symbol_d10(symbol)
    sym_dir = clean.replace(".", "_")
    if timeframe == "15m":
        return "market-data/tq-pro-archive/raw_tq/futures_index/%s/15m.parquet" % sym_dir
    if timeframe in ("10m", "30m", "60m", "120m", "240m"):
        return "market-data/tq-pro-archive/session_bars/futures_index/%s/%s.parquet" % (sym_dir, timeframe)
    raise WhitelistViolationError("Unsupported D10 index timeframe: " + str(timeframe))


def load_bars_parquet_subprocess(
    *,
    rel_path: str,
    symbol: str,
    timeframe: str,
    data_cutoff: Any,
    whitelist_rel_paths: Iterable[str],
    repo_root: Optional[Path] = None,
    worker_python: Optional[Path] = None,
    worker_trace_out: Optional[Path] = None,
    worker_tag: str = "worker_01",
    requested_columns: Optional[Sequence[str]] = None,
    max_rows: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Read a whitelisted `< 1704067200` D10 Parquet file in a dedicated audited subprocess worker.

    Enforces ALL Four Hard Locks across BOTH parent and subprocess!
    """
    if repo_root is None:
        repo_root = require_repo_root()
    validate_symbol_d10(symbol)
    cutoff_ts, cutoff_iso = parse_data_cutoff(data_cutoff, enforce_d_cutoff=True)
    _, validated_rel = validate_input_path(rel_path, whitelist_rel_paths, repo_root)

    if requested_columns is not None:
        validate_columns_dual_lock(requested_columns)

    worker_script = SANDBOX_DIR / "src" / "parquet_worker.py"
    py_exe = worker_python if worker_python is not None else (repo_root / ".venv" / "bin" / "python3")
    if not py_exe.is_file():
        py_exe = Path(sys.executable)

    payload = {
        "repo_root": str(repo_root.resolve()),
        "rel_path": validated_rel,
        "symbol": normalize_symbol_code(symbol),
        "timeframe": timeframe,
        "cutoff_shanghai": cutoff_ts,
        "cutoff_iso": cutoff_iso,
        "whitelist_rel_paths": sorted(set(whitelist_rel_paths)),
        "requested_columns": list(requested_columns) if requested_columns is not None else None,
        "max_rows": max_rows,
        "worker_tag": worker_tag,
        "parent_os_pid": os.getpid(),
        "trace_out": str(worker_trace_out) if worker_trace_out is not None else None,
    }

    proc = subprocess.run(
        [str(py_exe), "-B", str(worker_script)],
        input=json.dumps(payload, sort_keys=True),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or "").strip()
        if "ColumnGuardError" in err_msg:
            raise ColumnGuardError(err_msg)
        if "CutoffViolationError" in err_msg:
            raise CutoffViolationError(err_msg)
        if "WhitelistViolationError" in err_msg or "LockedDomainViolationError" in err_msg:
            raise WhitelistViolationError(err_msg)
        raise RuntimeError("parquet_worker failed (rc=%d): %s" % (proc.returncode, err_msg))

    resp = json.loads(proc.stdout)
    bars: List[Dict[str, Any]] = resp["bars"]
    meta: Dict[str, Any] = resp["meta"]

    # Post-materialization double-assert in parent process
    for b in bars:
        if int(b["close_ts"]) >= D_CUTOFF_SHANGHAI_EXCLUSIVE or int(b["close_ts"]) > cutoff_ts:
            raise CutoffViolationError(
                "Parent post-materialization assert caught bar close_ts=%d > cutoff=%d"
                % (int(b["close_ts"]), cutoff_ts)
            )
        if b.get("bar_minutes") is None or b.get("close_ts") is None:
            raise ValueError("ADV-02A-RT-03 violation: bar missing bar_minutes or close_ts")
    return bars, meta


def load_pair_data_from_bars(
    ds_macro: List[Dict[str, Any]],
    ds_micro: List[Dict[str, Any]],
    macro_tf: str,
    micro_tf: str,
    *,
    data_cutoff: Any,
    enable_live_tail: bool = False,
) -> Tuple[
    List[Dict[str, Any]],
    List[Dict[str, Any]],
    Dict[str, Any],
    Dict[str, Any],
    Dict[int, List[int]],
    Dict[int, int],
]:
    """Filter preloaded macro/micro bars to `<= data_cutoff < 1704067200`, prepare indicators,
    and build causal `ADV-01C-RT-01` macro-to-micro map.
    """
    cutoff_ts, _ = parse_data_cutoff(data_cutoff, enforce_d_cutoff=True)
    m_mins = TF_MINUTES[macro_tf]
    u_mins = TF_MINUTES[micro_tf]
    mac_f: List[Dict[str, Any]] = []
    for b in ds_macro:
        if not b.get("is_complete", True):
            continue
        cts = int(b["close_ts"]) if b.get("close_ts") is not None else (int(b["time"]) + m_mins * 60)
        if cts <= cutoff_ts and cts < D_CUTOFF_SHANGHAI_EXCLUSIVE:
            if b.get("open_ts") is not None and b.get("close_ts") is not None and b.get("bar_minutes") == m_mins:
                mac_f.append(b)
            else:
                mac_f.append(normalize_bar_metadata(b, bar_minutes=m_mins, tf_label=macro_tf))
    mic_f: List[Dict[str, Any]] = []
    for b in ds_micro:
        if not b.get("is_complete", True):
            continue
        cts = int(b["close_ts"]) if b.get("close_ts") is not None else (int(b["time"]) + u_mins * 60)
        if cts <= cutoff_ts and cts < D_CUTOFF_SHANGHAI_EXCLUSIVE:
            if b.get("open_ts") is not None and b.get("close_ts") is not None and b.get("bar_minutes") == u_mins:
                mic_f.append(b)
            else:
                mic_f.append(normalize_bar_metadata(b, bar_minutes=u_mins, tf_label=micro_tf))
    exec_macro, map_m2u, T_closed_of_micro = build_macro_to_micro_map(
        mac_f,
        mic_f,
        macro_tf,
        micro_tf=micro_tf,
        enable_live_tail=enable_live_tail,
    )
    prep_macro = prepare_series(exec_macro, include_long_mas=True)
    prep_micro = prepare_series(mic_f, include_long_mas=True)
    return exec_macro, mic_f, prep_macro, prep_micro, map_m2u, T_closed_of_micro
