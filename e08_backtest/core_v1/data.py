"""Market data loading, wall-clock `data_cutoff` pinning, per-symbol real `tick_size`,
and standalone gap-reset causal `prepare_series` (SMA 3/5/10/20/35/60/120/168/300 + ATR14).

Strictly obeys CORE_V1_SPEC.md:
- Zero imports from `e08_backtest/engine.py` or `e08_backtest/runs/*`.
- Reads market data via `research-ui/data_adapter.py`.
- Supports pinning `data_cutoff` (wall-clock ISO timestamp or epoch seconds) so backtests are 100%
  reproducible even as daily live market data is appended.
- Enforces real per-symbol `tick_size` (never hardcodes `2.0`).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

from .timeline import (
    TF_SECONDS,
    build_macro_to_micro_map,
    epoch_shanghai_wall_clock,
    format_wall_clock_iso,
)

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent.parent
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
if str(RESEARCH_UI_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_UI_DIR))

import data_adapter  # noqa: E402

# 15 active instruments in market-data/curated/tianqin/ with real minimum price tick
UNIVERSE_INSTRUMENTS: list[tuple[str, str, float]] = [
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

TICK_MAP: dict[str, float] = {}
NAME_MAP: dict[str, str] = {}
for _code, _cn_name, _tick in UNIVERSE_INSTRUMENTS:
    TICK_MAP[_code] = float(_tick)
    TICK_MAP[f"KQ.i@{_code}"] = float(_tick)
    TICK_MAP[f"KQ.m@{_code}"] = float(_tick)
    TICK_MAP[f"tianqin:KQ.i@{_code}"] = float(_tick)
    NAME_MAP[_code] = _cn_name
    NAME_MAP[f"KQ.i@{_code}"] = _cn_name

# Seen 7 symbols vs Unseen 8 symbols (7 main unseen + SHFE.sn appendix) from Run 46/48
RUN46_SEEN_SYMBOLS: set[str] = {
    "KQ.i@DCE.p",
    "KQ.i@CZCE.OI",
    "KQ.i@CZCE.SA",
    "KQ.i@DCE.jm",
    "KQ.i@SHFE.rb",
    "KQ.i@SHFE.ru",
    "KQ.i@SHFE.sp",
    "KQ.i@CFFEX.IM",
}

SECTOR_MAP: dict[str, str] = {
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

CORE_MA_PERIODS: tuple[int, ...] = (3, 5, 10, 20, 35, 60)
LONG_MA_PERIODS: tuple[int, ...] = (120, 168, 300)
ALL_MA_PERIODS: tuple[int, ...] = CORE_MA_PERIODS + LONG_MA_PERIODS


def get_symbol_tick(symbol: str) -> float:
    """Return the exact minimum price movement (`tick_size`) for `symbol`.

    Never silently falls back to hardcoded `2.0`. Raises `KeyError` if `symbol` cannot be resolved.
    Supports index symbols (`KQ.i@DCE.jm`), continuous symbols (`KQ.m@DCE.jm`), and specific
    contract codes (`DCE.p2701` -> `DCE.p`).
    """
    if not symbol:
        raise KeyError("Empty symbol passed to get_symbol_tick")
    if symbol in TICK_MAP:
        return TICK_MAP[symbol]
    clean = symbol.replace("tianqin:", "").replace("KQ.i@", "").replace("KQ.m@", "").strip()
    if clean in TICK_MAP:
        return TICK_MAP[clean]
    # Match specific contract like DCE.p2701 -> DCE.p
    m = re.match(r"^([A-Za-z]+\.[A-Za-z]+)\d+$", clean)
    if m and m.group(1) in TICK_MAP:
        return TICK_MAP[m.group(1)]
    raise KeyError(f"Unknown symbol '{symbol}' (cleaned='{clean}') in core_v1 TICK_MAP")


def get_symbol_sector(symbol: str) -> str:
    """Return the sector name for `symbol`."""
    clean = symbol.replace("tianqin:", "").replace("KQ.i@", "").replace("KQ.m@", "").strip()
    if clean in SECTOR_MAP:
        return SECTOR_MAP[clean]
    for code, sec in SECTOR_MAP.items():
        if clean.startswith(code):
            return sec
    return "Other"


def parse_data_cutoff(data_cutoff: str | int | float | None) -> tuple[int | None, str | None]:
    """Normalize `data_cutoff` into `(cutoff_wall_clock_ts, cutoff_iso_str)`."""
    if data_cutoff is None:
        return None, None
    if isinstance(data_cutoff, (int, float)):
        ts = int(data_cutoff)
        return ts, format_wall_clock_iso(ts)
    ts = epoch_shanghai_wall_clock(str(data_cutoff))
    return ts, format_wall_clock_iso(ts)


def _is_gap(row: dict[str, Any]) -> bool:
    gv = row.get("gap_before")
    if gv is True or str(gv).lower() in ("true", "yes", "1"):
        return True
    try:
        return float(gv) > 0
    except (TypeError, ValueError):
        return False


def _is_valid(row: dict[str, Any]) -> bool:
    if not row.get("is_complete", True):
        return False
    if row.get("_load_quality_error") or row.get("source_conflict"):
        return False
    for k in ("open", "high", "low", "close"):
        v = row.get(k)
        if not isinstance(v, (int, float)) or not (v == v and abs(v) != float("inf")):
            return False
    return True


def ensure_long_mas(prep: dict[str, Any], periods: tuple[int, ...] = LONG_MA_PERIODS) -> None:
    """Compute causal SMA{120,168,300} resetting on invalid rows or gaps, identical to Run 48 `ensure_long_mas_v46`."""
    n = prep["n"]
    C = prep["C"]
    valid = prep["valid"]
    resets = prep["resets"]
    M = prep["M"]
    for p in periods:
        if p in M and len(M[p]) == n and prep.get(f"_v46_clean_{p}"):
            continue
        arr: list[float | None] = [None] * n
        w: list[float] = []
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
                s -= w.pop(0)
            if len(w) == p:
                arr[i] = s / p
        M[p] = arr
        prep[f"_v46_clean_{p}"] = True


def prepare_series(
    bars: list[dict[str, Any]],
    *,
    include_long_mas: bool = True,
) -> dict[str, Any]:
    """Standalone causal indicator preparation matching `e08_backtest/engine.py:prepare_series`
    + `Run 48/run.py:ensure_long_mas_v46` 100% bit-for-bit on `{3, 5, 10, 20, 35, 60, 120, 168, 300}` + `ATR14`.
    """
    n = len(bars)
    valid = [False] * n
    resets = [False] * n
    O = [0.0] * n
    H = [0.0] * n
    L_arr = [0.0] * n
    C = [0.0] * n
    times = [""] * n
    contig_run = [0] * n

    M: dict[int, list[float | None]] = {p: [None] * n for p in CORE_MA_PERIODS}
    A: list[float | None] = [None] * n

    ma_windows: dict[int, list[float]] = {p: [] for p in CORE_MA_PERIODS}
    ma_sums: dict[int, float] = {p: 0.0 for p in CORE_MA_PERIODS}
    tr_window: list[float] = []
    prev_c: float | None = None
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
            prev_c = None
            run = 0
            if not ok:
                continue
        o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
        O[i], H[i], L_arr[i], C[i] = o, h, l, c
        run += 1
        contig_run[i] = run

        for p in CORE_MA_PERIODS:
            w = ma_windows[p]
            w.append(c)
            ma_sums[p] += c
            if len(w) > p:
                ma_sums[p] -= w.pop(0)
            if len(w) == p:
                M[p][i] = ma_sums[p] / p

        tr = (h - l) if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
        tr_window.append(tr)
        if len(tr_window) > 14:
            tr_window.pop(0)
        if len(tr_window) == 14:
            A[i] = sum(tr_window) / 14.0
        prev_c = c

    prep: dict[str, Any] = {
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


def load_bars(
    symbol: str,
    timeframe: str,
    *,
    contract_id: str | None = None,
    data_cutoff: str | int | float | None = None,
    limit: int = 500000,
    project_root: Path = PROJECT_ROOT,
) -> list[dict[str, Any]]:
    """Load completed bars for `(symbol, timeframe)` via `data_adapter.bars` with optional wall-clock
    `data_cutoff` filtering.

    When `data_cutoff` is provided, only bars whose close time `int(b['time']) + tf_sec <= cutoff_ts`
    are returned.
    """
    clean_sym = symbol.replace("tianqin:", "")
    sym_full = clean_sym if clean_sym.startswith("KQ.") else f"KQ.i@{clean_sym}"
    cid = contract_id or f"tianqin:{sym_full}"
    raw = data_adapter.bars(project_root, sym_full, timeframe, limit=limit, contract_id=cid, copy_result=False)["bars"]
    tf_sec = TF_SECONDS.get(timeframe, 3600)
    cutoff_ts, _ = parse_data_cutoff(data_cutoff)

    if cutoff_ts is None:
        return [b for b in raw if b.get("is_complete", True)]
    return [
        b
        for b in raw
        if b.get("is_complete", True) and (int(b["time"]) + tf_sec) <= cutoff_ts
    ]


def load_pair_data(
    symbol: str,
    macro_tf: str,
    micro_tf: str,
    *,
    contract_id: str | None = None,
    data_cutoff: str | int | float | None = None,
    enable_live_tail: bool = False,
    project_root: Path = PROJECT_ROOT,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any], dict[str, Any], dict[int, list[int]], dict[int, int]]:
    """Load macro and micro bar series, prepare indicators, and build causal macro-to-micro map."""
    ds_macro = load_bars(
        symbol, macro_tf, contract_id=contract_id, data_cutoff=data_cutoff, project_root=project_root
    )
    ds_micro = load_bars(
        symbol, micro_tf, contract_id=contract_id, data_cutoff=data_cutoff, project_root=project_root
    )
    exec_macro, map_macro_to_micro, T_closed_of_micro = build_macro_to_micro_map(
        ds_macro, ds_micro, macro_tf, enable_live_tail=enable_live_tail
    )
    prep_macro = prepare_series(exec_macro, include_long_mas=True)
    prep_micro = prepare_series(ds_micro, include_long_mas=True)
    return exec_macro, ds_micro, prep_macro, prep_micro, map_macro_to_micro, T_closed_of_micro
