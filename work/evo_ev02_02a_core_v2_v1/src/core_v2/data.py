"""Isolated D10 `< 1704067200` market data loader, real per-symbol tick/multiplier registry,
pure-stdlib E01 session-bar aggregator (`1m -> 10m/15m/30m/60m/120m/240m`), and standalone
gap-reset causal `prepare_series` (`SMA 3/5/10/20/35/60/120/168/300` + `ATR14`).

Strictly obeys `EV02` & `CORE_V1_SPEC.md`:
- ZERO imports from `e08_backtest`, `quant_lib`, `research-ui/data_adapter.py`, or `live_monitor`.
- ONLY D10 10 approved symbols (T5 and non-D10 symbols rejected; unknown symbols raise KeyError on tick lookup).
- `data_cutoff=None` and any cutoff >= 1704067200 are unconditionally rejected.
- All Parquet reads pass through `core_v2.guard.read_raw_parquet_guarded` (ADV-CP1-GEM-01 dual lock).
"""

from __future__ import annotations

from collections import deque
import datetime as dt
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from .guard import (
    CoreV2GuardError,
    D_ALLOWED_10,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    InputManifestGuard,
    SHANGHAI_UTC_OFFSET_SEC,
    format_wall_clock_iso,
    guard_cutoff_shanghai,
    guard_d10_symbol,
    read_raw_parquet_guarded,
)
from .timeline import TF_SECONDS, bar_close_ts, build_macro_to_micro_map

# Approved D10 instruments ONLY: (code, cn_name, tick_size, multiplier, sector)
D10_INSTRUMENTS: Tuple[Tuple[str, str, float, int, str], ...] = (
    ("CZCE.OI", "菜籽油", 1.0, 10, "Oils_Agri"),
    ("CZCE.SA", "纯碱", 1.0, 20, "Energy_Chem"),
    ("DCE.jm", "焦煤", 0.5, 60, "Ferrous"),
    ("DCE.lh", "生猪", 5.0, 16, "Oils_Agri"),
    ("DCE.p", "棕榈油", 2.0, 10, "Oils_Agri"),
    ("INE.sc", "原油", 0.1, 1000, "Energy_Chem"),
    ("SHFE.ni", "沪镍", 10.0, 1, "Metals_NewEnergy"),
    ("SHFE.ru", "天然橡胶", 5.0, 10, "Energy_Chem"),
    ("SHFE.sn", "沪锡", 10.0, 1, "Metals_NewEnergy"),
    ("SHFE.sp", "纸浆", 2.0, 10, "Energy_Chem"),
)

# Backwards-compatible alias restricted strictly to D10
UNIVERSE_INSTRUMENTS: List[Tuple[str, str, float]] = [
    (code, cn_name, tick) for code, cn_name, tick, _mult, _sec in D10_INSTRUMENTS
]

TICK_MAP: Dict[str, float] = {}
MULTIPLIER_MAP: Dict[str, int] = {}
NAME_MAP: Dict[str, str] = {}
SECTOR_MAP: Dict[str, str] = {}
for _code, _cn_name, _tick, _mult, _sec in D10_INSTRUMENTS:
    for _alias in (_code, f"KQ.i@{_code}", f"KQ.m@{_code}", f"tianqin:KQ.i@{_code}"):
        TICK_MAP[_alias] = float(_tick)
        MULTIPLIER_MAP[_alias] = int(_mult)
    NAME_MAP[_code] = _cn_name
    NAME_MAP[f"KQ.i@{_code}"] = _cn_name
    SECTOR_MAP[_code] = _sec

NIGHT_CLOSE_MINUTES_D10: Dict[str, Optional[int]] = {
    "CZCE.OI": 23 * 60,
    "CZCE.SA": 23 * 60,
    "DCE.jm": 23 * 60,
    "DCE.lh": None,
    "DCE.p": 23 * 60,
    "INE.sc": 2 * 60 + 30,
    "SHFE.ni": 1 * 60,
    "SHFE.ru": 23 * 60,
    "SHFE.sn": 1 * 60,
    "SHFE.sp": 23 * 60,
}

CORE_MA_PERIODS: Tuple[int, ...] = (3, 5, 10, 20, 35, 60)
LONG_MA_PERIODS: Tuple[int, ...] = (120, 168, 300)
ALL_MA_PERIODS: Tuple[int, ...] = CORE_MA_PERIODS + LONG_MA_PERIODS


def get_symbol_tick(symbol: str) -> float:
    """Return exact minimum price tick for approved D10 `symbol`.

    Never falls back to hardcoded `2.0`. Raises `KeyError` for unknown or non-D10 symbols.
    Supports index (`KQ.i@DCE.jm`), continuous (`KQ.m@DCE.jm`), and specific contracts (`DCE.p2309`).
    """
    if not symbol:
        raise KeyError("Empty symbol passed to get_symbol_tick")
    if symbol in TICK_MAP:
        return TICK_MAP[symbol]
    clean = symbol.replace("tianqin:", "").replace("KQ.i@", "").replace("KQ.m@", "").strip()
    if clean in TICK_MAP:
        return TICK_MAP[clean]
    m = re.match(r"^([A-Za-z]+\.[A-Za-z]+)\d+$", clean)
    if m and m.group(1) in TICK_MAP:
        return TICK_MAP[m.group(1)]
    raise KeyError(f"Unknown or non-D10 symbol '{symbol}' (cleaned='{clean}') in core_v2 TICK_MAP")


def get_symbol_multiplier(symbol: str) -> int:
    """Return exact contract multiplier for approved D10 `symbol`; raises `KeyError` if unknown."""
    if not symbol:
        raise KeyError("Empty symbol passed to get_symbol_multiplier")
    if symbol in MULTIPLIER_MAP:
        return MULTIPLIER_MAP[symbol]
    clean = symbol.replace("tianqin:", "").replace("KQ.i@", "").replace("KQ.m@", "").strip()
    if clean in MULTIPLIER_MAP:
        return MULTIPLIER_MAP[clean]
    m = re.match(r"^([A-Za-z]+\.[A-Za-z]+)\d+$", clean)
    if m and m.group(1) in MULTIPLIER_MAP:
        return MULTIPLIER_MAP[m.group(1)]
    raise KeyError(f"Unknown or non-D10 symbol '{symbol}' in core_v2 MULTIPLIER_MAP")


def get_symbol_sector(symbol: str) -> str:
    clean = symbol.replace("tianqin:", "").replace("KQ.i@", "").replace("KQ.m@", "").strip()
    if clean in SECTOR_MAP:
        return SECTOR_MAP[clean]
    m = re.match(r"^([A-Za-z]+\.[A-Za-z]+)\d+$", clean)
    if m and m.group(1) in SECTOR_MAP:
        return SECTOR_MAP[m.group(1)]
    return "Other"


def parse_data_cutoff(data_cutoff: Any) -> Tuple[int, str]:
    """Validate and normalize `data_cutoff` strictly `< 1704067200` (NEVER allows `None`)."""
    return guard_cutoff_shanghai(data_cutoff, context="core_v2.data.parse_data_cutoff")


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
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not (v == v and abs(v) != float("inf")):
            return False
    return True


def ensure_long_mas(prep: Dict[str, Any], periods: Tuple[int, ...] = LONG_MA_PERIODS) -> None:
    """Compute causal SMA{120,168,300} resetting on invalid rows or gaps (exact `core_v1` formula)."""
    n = prep["n"]
    C = prep["C"]
    valid = prep["valid"]
    resets = prep["resets"]
    M = prep["M"]
    for p in periods:
        if p in M and len(M[p]) == n and prep.get(f"_v46_clean_{p}"):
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
        prep[f"_v46_clean_{p}"] = True


def prepare_series(
    bars: List[Dict[str, Any]],
    *,
    include_long_mas: bool = True,
) -> Dict[str, Any]:
    """Standalone causal indicator preparation bit-for-bit aligned with `core_v1`
    on `SMA{3,5,10,20,35,60,120,168,300}` + `ATR14` with gap/invalid reset.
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
        o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
        O[i], H[i], L_arr[i], C[i] = o, h, l, c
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

        tr = (h - l) if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
        tr_window.append(tr)
        if len(tr_window) > 14:
            tr_window.popleft()
        if len(tr_window) == 14:
            A[i] = sum(tr_window) / 14.0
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


def _day_start_wall_ts(ts: int) -> int:
    t = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    return int(dt.datetime(t.year, t.month, t.day, tzinfo=dt.timezone.utc).timestamp())


def _clamp_bar_close_ts(open_ts: int, next_open_ts: Optional[int], tf_sec: int, code: str) -> int:
    c_ts = int(open_ts) + int(tf_sec)
    if next_open_ts is not None and c_ts > int(next_open_ts):
        c_ts = int(next_open_ts)
    if code not in NIGHT_CLOSE_MINUTES_D10:
        return c_ts
    night_close = NIGHT_CLOSE_MINUTES_D10[code]
    day_start = _day_start_wall_ts(open_ts)
    open_min = (open_ts - day_start) / 60.0
    cap: Optional[int] = None
    if 9 * 60.0 <= open_min < 11 * 60.0 + 30.0:
        if tf_sec >= 14400:
            cap = day_start + 15 * 3600
        else:
            cap = day_start + (11 * 60 + 30) * 60
        if tf_sec <= 1800 and open_min < 10 * 60.0 + 15.0:
            cap = min(cap, day_start + (10 * 60 + 15) * 60)
    elif 13 * 60.0 <= open_min < 15 * 60.0:
        cap = day_start + 15 * 3600
    elif night_close is not None:
        if night_close >= 21 * 60:
            if 21 * 60.0 <= open_min < float(night_close):
                cap = day_start + int(night_close) * 60
        else:
            if open_min >= 21 * 60.0:
                cap = day_start + (24 * 60 + int(night_close)) * 60
            elif open_min < float(night_close):
                cap = day_start + int(night_close) * 60
    if cap is not None and cap > open_ts and c_ts > cap:
        c_ts = cap
    return c_ts


def aggregate_intraday_rows_to_session_bars(
    raw_cols: Dict[str, List[Any]],
    tf_minutes: int,
    *,
    sub_minutes: int = 1,
    cutoff_shanghai: int,
) -> List[Dict[str, Any]]:
    """Pure-stdlib implementation of E01 `aggregate_intraday_df_to_session_bars_pure`
    (`1m/5m/15m -> 10m/15m/30m/60m/120m/240m` equal-trading-minute session bars).
    """
    dts = raw_cols.get("datetime", [])
    if not dts:
        return []
    m = int(tf_minutes)
    sm = int(sub_minutes)
    if m % sm != 0:
        raise ValueError(f"tf_minutes={m} must be divisible by sub_minutes={sm}")
    bars_per_bucket = m // sm
    sub_sec = sm * 60

    os_ = raw_cols["open"]
    hs_ = raw_cols["high"]
    ls_ = raw_cols["low"]
    cs_ = raw_cols["close"]

    # Convert raw datetime to UTC seconds, sort & dedupe (keep last)
    first_dt = abs(int(dts[0]))
    if first_dt >= 10**15:
        div = 1_000_000_000
    elif first_dt >= 10**12:
        div = 1_000_000
    elif first_dt >= 10**10:
        div = 1_000
    else:
        div = 1

    dedup: Dict[int, Tuple[float, float, float, float]] = {}
    for dt_v, o, h, l, c in zip(dts, os_, hs_, ls_, cs_):
        sec = int(dt_v) // div
        o_f, h_f, l_f, c_f = float(o), float(h), float(l), float(c)
        if not (o_f == o_f and h_f == h_f and l_f == l_f and c_f == c_f and o_f > 0 and h_f > 0 and l_f > 0 and c_f > 0):
            continue
        dedup[sec] = (o_f, h_f, l_f, c_f)

    if not dedup:
        return []

    sorted_secs = sorted(dedup.keys())
    tf_label = f"{m}m"

    out_bars: List[Dict[str, Any]] = []
    session_id = 0
    intra_idx = 0
    prev_sec = sorted_secs[0]
    prev_bj_mod_min = ((prev_sec + SHANGHAI_UTC_OFFSET_SEC) % 86400) // 60

    cur_g: Optional[int] = None
    g_first_sec = 0
    g_last_sec = 0
    g_open = 0.0
    g_high = 0.0
    g_low = 0.0
    g_close = 0.0
    g_nsub = 0

    def _flush() -> None:
        if cur_g is None:
            return
        o_sh = g_first_sec + SHANGHAI_UTC_OFFSET_SEC
        c_sh = g_last_sec + sub_sec + SHANGHAI_UTC_OFFSET_SEC
        if c_sh < D_CUTOFF_SHANGHAI_EXCLUSIVE and c_sh <= cutoff_shanghai:
            out_bars.append({
                "time": o_sh,
                "open_ts": o_sh,
                "close_ts": c_sh,
                "available_ts": c_sh,
                "bar_minutes": g_nsub * sm,
                "tf_label": tf_label,
                "source_time": format_wall_clock_iso(o_sh),
                "open": g_open,
                "high": g_high,
                "low": g_low,
                "close": g_close,
                "gap_before": False,
                "is_complete": True,
            })

    for i, sec in enumerate(sorted_secs):
        if i > 0:
            diff_sec = sec - prev_sec
            if diff_sec >= 14400 and (480 <= prev_bj_mod_min <= 960):
                session_id += 1
                intra_idx = 0
            else:
                intra_idx += 1
        g = session_id * 100000 + (intra_idx // bars_per_bucket)
        o_f, h_f, l_f, c_f = dedup[sec]
        if cur_g is None or g != cur_g:
            _flush()
            cur_g = g
            g_first_sec = sec
            g_last_sec = sec
            g_open = o_f
            g_high = h_f
            g_low = l_f
            g_close = c_f
            g_nsub = 1
        else:
            g_last_sec = sec
            if h_f > g_high:
                g_high = h_f
            if l_f < g_low:
                g_low = l_f
            g_close = c_f
            g_nsub += 1
        prev_sec = sec
        prev_bj_mod_min = ((sec + SHANGHAI_UTC_OFFSET_SEC) % 86400) // 60

    _flush()
    return out_bars


def load_cont_quotes_pre2024(
    repo_root: str,
    symbol: str,
    *,
    manifest_guard: InputManifestGuard,
    access_log: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, str]]:
    """Read approved D10 cont_quotes manifest filtered strictly to `2016-01-01 <= date <= 2023-12-31`."""
    code = guard_d10_symbol(symbol, context="load_cont_quotes_pre2024")
    rel = f"market-data/tq-pro-archive/manifests/cont_quotes/{code.replace('.', '_')}.json"
    norm = manifest_guard.assert_allowed(rel, symbol=code)
    fp = os.path.join(os.path.realpath(repo_root), norm)
    with open(fp, "rb") as f:
        raw = json.loads(f.read().decode("utf-8"))
    rows = raw if isinstance(raw, list) else raw.get("rows", raw.get("calendar", []))
    segs: List[Dict[str, str]] = []
    cur_cid = ""
    cur_start = ""
    cur_end = ""
    for r in rows:
        d = str(r.get("date", ""))[:10]
        if not ("2016-01-01" <= d <= "2023-12-31"):
            continue
        cid = str(r.get("underlying_symbol") or r.get("contract") or r.get("main_contract") or "").strip()
        if not cid:
            continue
        if cid != cur_cid:
            if cur_cid:
                segs.append({"symbol": code, "contract_id": cur_cid, "dom_start_date": cur_start, "dom_end_date": cur_end})
            cur_cid = cid
            cur_start = d
            cur_end = d
        else:
            cur_end = d
    if cur_cid:
        segs.append({"symbol": code, "contract_id": cur_cid, "dom_start_date": cur_start, "dom_end_date": cur_end})
    if access_log is not None:
        access_log.append({
            "symbol": code,
            "source_path": norm,
            "operation": "READ_CONT_QUOTES_PRE2024_ONLY",
            "segments_2016_2023": len(segs),
            "post_2023_rows_retained": 0,
        })
    return segs


def load_bars(
    symbol: str,
    timeframe: str,
    *,
    data_cutoff: Any,
    manifest_guard: InputManifestGuard,
    repo_root: str,
    access_log: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Load completed `< 1704067200` D10 bars strictly via `core_v2.guard` (zero `data_adapter`).

    - `data_cutoff=None` or `>= 1704067200` raises `CoreV2GuardError`.
    - `session_bars` (`10m, 30m, 60m, 120m, 240m`) read via PyArrow `close_ts < 1704038400` pushdown,
      preserving exact `open_ts`, `close_ts`, `bar_minutes`, `tf_label`.
    - `15m` reads locked `raw_tq/futures_index/<SYM>/15m.parquet` via `datetime < 1704038400000000000`
      pushdown and clamps `close_ts` strictly `<= cutoff_sh` and `< 1704067200`.
    """
    code = guard_d10_symbol(symbol, context="load_bars")
    cutoff_sh, _ = guard_cutoff_shanghai(data_cutoff, context="load_bars")
    sym_us = code.replace(".", "_")

    if timeframe in ("10m", "30m", "60m", "120m", "240m"):
        rel = f"market-data/tq-pro-archive/session_bars/futures_index/{sym_us}/{timeframe}.parquet"
        data, _ = read_raw_parquet_guarded(
            repo_root,
            rel,
            code,
            data_cutoff=cutoff_sh,
            manifest_guard=manifest_guard,
            columns=("open_ts", "close_ts", "bar_minutes", "open", "high", "low", "close"),
            time_col="close_ts",
            access_log=access_log,
        )
        o_ts_list = data["open_ts"]
        c_ts_list = data["close_ts"]
        bm_list = data["bar_minutes"]
        os_ = data["open"]
        hs_ = data["high"]
        ls_ = data["low"]
        cs_ = data["close"]

        rows_tmp: List[Tuple[int, int, int, float, float, float, float]] = []
        for ot, ct, bm, o, h, l, c in zip(o_ts_list, c_ts_list, bm_list, os_, hs_, ls_, cs_):
            o_f, h_f, l_f, c_f = float(o), float(h), float(l), float(c)
            if not (o_f == o_f and h_f == h_f and l_f == l_f and c_f == c_f and o_f > 0 and h_f > 0 and l_f > 0 and c_f > 0):
                continue
            o_sh = int(ot) + SHANGHAI_UTC_OFFSET_SEC
            c_sh = int(ct) + SHANGHAI_UTC_OFFSET_SEC
            if c_sh >= D_CUTOFF_SHANGHAI_EXCLUSIVE or c_sh > cutoff_sh:
                continue
            rows_tmp.append((o_sh, c_sh, int(bm), o_f, h_f, l_f, c_f))

        rows_tmp.sort(key=lambda r: r[0])
        out: List[Dict[str, Any]] = []
        prev_o = -1
        for o_sh, c_sh, bm, o_f, h_f, l_f, c_f in rows_tmp:
            if o_sh == prev_o:
                out[-1] = {
                    "time": o_sh,
                    "open_ts": o_sh,
                    "close_ts": c_sh,
                    "available_ts": c_sh,
                    "bar_minutes": bm,
                    "tf_label": timeframe,
                    "source_time": format_wall_clock_iso(o_sh),
                    "open": o_f,
                    "high": h_f,
                    "low": l_f,
                    "close": c_f,
                    "gap_before": False,
                    "is_complete": True,
                }
            else:
                out.append({
                    "time": o_sh,
                    "open_ts": o_sh,
                    "close_ts": c_sh,
                    "available_ts": c_sh,
                    "bar_minutes": bm,
                    "tf_label": timeframe,
                    "source_time": format_wall_clock_iso(o_sh),
                    "open": o_f,
                    "high": h_f,
                    "low": l_f,
                    "close": c_f,
                    "gap_before": False,
                    "is_complete": True,
                })
                prev_o = o_sh
        return out

    if timeframe == "15m":
        rel = f"market-data/tq-pro-archive/raw_tq/futures_index/{sym_us}/15m.parquet"
        data, _ = read_raw_parquet_guarded(
            repo_root,
            rel,
            code,
            data_cutoff=cutoff_sh,
            manifest_guard=manifest_guard,
            columns=("datetime", "open", "high", "low", "close"),
            time_col="datetime",
            access_log=access_log,
        )
        dts = data["datetime"]
        if not dts:
            return []
        first_dt = abs(int(dts[0]))
        div = 1_000_000_000 if first_dt >= 10**15 else (1_000_000 if first_dt >= 10**12 else (1_000 if first_dt >= 10**10 else 1))
        dedup: Dict[int, Tuple[float, float, float, float]] = {}
        for dt_v, o, h, l, c in zip(dts, data["open"], data["high"], data["low"], data["close"]):
            o_f, h_f, l_f, c_f = float(o), float(h), float(l), float(c)
            if not (o_f == o_f and h_f == h_f and l_f == l_f and c_f == c_f and o_f > 0 and h_f > 0 and l_f > 0 and c_f > 0):
                continue
            o_sh = (int(dt_v) // div) + SHANGHAI_UTC_OFFSET_SEC
            dedup[o_sh] = (o_f, h_f, l_f, c_f)
        opens = sorted(dedup.keys())
        tf_sec = TF_SECONDS["15m"]
        out_15: List[Dict[str, Any]] = []
        for idx, o_sh in enumerate(opens):
            nxt = opens[idx + 1] if idx + 1 < len(opens) else None
            c_sh = _clamp_bar_close_ts(o_sh, nxt, tf_sec, code)
            if c_sh >= D_CUTOFF_SHANGHAI_EXCLUSIVE or c_sh > cutoff_sh:
                continue
            o_f, h_f, l_f, c_f = dedup[o_sh]
            out_15.append({
                "time": o_sh,
                "open_ts": o_sh,
                "close_ts": c_sh,
                "available_ts": c_sh,
                "bar_minutes": 15,
                "tf_label": "15m",
                "source_time": format_wall_clock_iso(o_sh),
                "open": o_f,
                "high": h_f,
                "low": l_f,
                "close": c_f,
                "gap_before": False,
                "is_complete": True,
            })
        return out_15

    raise CoreV2GuardError("UNSUPPORTED_TIMEFRAME", f"Timeframe '{timeframe}' not supported in core_v2.load_bars")


def load_contract_segment_bars(
    symbol: str,
    contract_rel_path: str,
    timeframe: str,
    *,
    sub_minutes: int = 1,
    data_cutoff: Any,
    manifest_guard: InputManifestGuard,
    repo_root: str,
    access_log: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Load a locked `< 1704067200` D10 single-contract Parquet (`1m/5m/15m`) via `core_v2.guard`
    and aggregate into equal-trading-minute session bars (`10m/15m/30m/60m/120m/240m`).
    """
    code = guard_d10_symbol(symbol, context="load_contract_segment_bars")
    cutoff_sh, _ = guard_cutoff_shanghai(data_cutoff, context="load_contract_segment_bars")
    if not timeframe.endswith("m") or not timeframe[:-1].isdigit():
        raise CoreV2GuardError("UNSUPPORTED_TIMEFRAME", f"Contract aggregation requires minute tf, got '{timeframe}'")
    tf_min = int(timeframe[:-1])
    data, _ = read_raw_parquet_guarded(
        repo_root,
        contract_rel_path,
        code,
        data_cutoff=cutoff_sh,
        manifest_guard=manifest_guard,
        columns=("datetime", "open", "high", "low", "close"),
        time_col="datetime",
        access_log=access_log,
    )
    return aggregate_intraday_rows_to_session_bars(
        data,
        tf_min,
        sub_minutes=sub_minutes,
        cutoff_shanghai=cutoff_sh,
    )


def load_pair_data(
    symbol: str,
    macro_tf: str,
    micro_tf: str,
    *,
    data_cutoff: Any,
    manifest_guard: InputManifestGuard,
    repo_root: str,
    enable_live_tail: bool = False,
    access_log: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[
    List[Dict[str, Any]],
    List[Dict[str, Any]],
    Dict[str, Any],
    Dict[str, Any],
    Dict[int, List[int]],
    Dict[int, int],
]:
    """Load macro and micro D10 `< 1704067200` bar series, prepare indicators, and build causal map."""
    ds_macro = load_bars(
        symbol,
        macro_tf,
        data_cutoff=data_cutoff,
        manifest_guard=manifest_guard,
        repo_root=repo_root,
        access_log=access_log,
    )
    ds_micro = load_bars(
        symbol,
        micro_tf,
        data_cutoff=data_cutoff,
        manifest_guard=manifest_guard,
        repo_root=repo_root,
        access_log=access_log,
    )
    exec_macro, map_macro_to_micro, T_closed_of_micro = build_macro_to_micro_map(
        ds_macro,
        ds_micro,
        macro_tf,
        enable_live_tail=enable_live_tail,
        micro_tf=micro_tf,
    )
    prep_macro = prepare_series(exec_macro, include_long_mas=True)
    prep_micro = prepare_series(ds_micro, include_long_mas=True)
    return exec_macro, ds_micro, prep_macro, prep_micro, map_macro_to_micro, T_closed_of_micro
