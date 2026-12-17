"""E01 Step 2 Rev.2 Standalone Isolated D-Domain PyArrow Pushdown Adapter.

ZERO imports from `e08_backtest*`, `quant_lib*`, `data_adapter`, or `test_core_v1`!
Uses ONLY Python stdlib + NumPy + Pandas + PyArrow + E01 sandbox contracts, completely
cutting the implicit `e08_backtest.core_v1.__init__ -> .data -> data_adapter` chain.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from e01_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    D_CUTOFF_UTC_SEC,
    SHANGHAI_UTC_OFFSET_SEC,
    E01BoundaryError,
    ForbiddenCutoffError,
    assert_d_allowed_symbol,
    assert_d_cutoff_shanghai,
    validate_prewarm_eval_mask,
)
from e01_step2_rev2_contracts import (
    TF_SECONDS_PURE,
    assert_zero_forbidden_modules_loaded,
)

SESSION_BAR_TFS_PURE = frozenset({"10m", "30m", "60m", "120m", "240m"})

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


@dataclass(frozen=True)
class CostSpecPure:
    code: str
    name: str
    tick: float
    fee_intraday_ticks: float
    fee_overnight_ticks: float

    def conservative_roundtrip_cost_price(self, slippage_ticks: float = 1.0, fee_buffer_mult: float = 1.03) -> float:
        fee_t = max(float(self.fee_intraday_ticks), float(self.fee_overnight_ticks))
        return (fee_t * float(fee_buffer_mult) + float(slippage_ticks)) * float(self.tick)


@dataclass(frozen=True)
class OHLCVSeriesPure:
    symbol: str
    code: str
    timeframe: str
    tf_seconds: int
    open_ts: np.ndarray
    close_ts: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    cost_spec: CostSpecPure
    limit_lock_dir: np.ndarray
    eval_window_mask: np.ndarray

    @property
    def n(self) -> int:
        return int(self.close.shape[0])


@dataclass
class DualPrewarmSegmentPairPure:
    symbol: str
    contract_id: str
    timeframe: str
    dom_start_date: str
    dom_end_date: str
    segment_key: str
    contract_dir_name: str
    synth_source: str
    strict_series: OHLCVSeriesPure
    legacy_series: OHLCVSeriesPure
    n_index_warmup_prepended: int
    n_own_pre_main_bars: int
    n_eval_bars: int
    n_post_main_bars: int
    n_year_end_cross24_bars_dropped: int
    sub_series: Optional[OHLCVSeriesPure]
    strict_eval_mask_audit: Dict[str, Any]
    legacy_eval_mask_audit: Dict[str, Any]


def load_cost_spec_json_only(repo_root: Path, symbol: str) -> CostSpecPure:
    """Read static cost_table.json directly via stdlib json (ZERO e08_backtest/quant_lib imports!)."""
    code = assert_d_allowed_symbol(symbol, context="load_cost_spec_json_only")
    cost_path = Path(repo_root) / "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json"
    rows = json.loads(cost_path.read_text(encoding="utf-8"))
    for row in rows:
        if str(row.get("code", "")).strip() == code:
            return CostSpecPure(
                code=code,
                name=str(row.get("name", code)),
                tick=float(row.get("core_v1_tick", row.get("tick", 1.0))),
                fee_intraday_ticks=float(row["fee_intraday_ticks"]),
                fee_overnight_ticks=float(row.get("fee_overnight_ticks", row["fee_intraday_ticks"])),
            )
    raise E01BoundaryError("COST_SPEC_NOT_FOUND", f"Symbol {code} not found in cost_table.json")


def _append_access_log(access_log_path: Optional[Path], row: Dict[str, Any]) -> None:
    if access_log_path is None:
        return
    access_log_path.parent.mkdir(parents=True, exist_ok=True)
    with access_log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")


def _rel_or_name(p: Path, repo_root: Optional[Path]) -> str:
    if repo_root is not None:
        try:
            return str(p.resolve().relative_to(repo_root.resolve())).replace("\\", "/")
        except ValueError:
            pass
    return p.name


def _parse_date_wall_start(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10])
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _parse_date_wall_end_excl(date_str: str) -> int:
    d = dt.date.fromisoformat(str(date_str).strip()[:10]) + dt.timedelta(days=1)
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def _day_start_wall_ts(ts: int) -> int:
    t = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    return int(dt.datetime(t.year, t.month, t.day, tzinfo=dt.timezone.utc).timestamp())


def _is_new_settlement_day_pure(prev_open_ts: int, curr_open_ts: int) -> bool:
    if int(curr_open_ts) - int(prev_open_ts) >= 12 * 86400:
        return True
    prev_day = _day_start_wall_ts(int(prev_open_ts))
    prev_min = (int(prev_open_ts) - prev_day) / 60.0
    prev_in_day = 9 * 60.0 <= prev_min < 15 * 60.0 + 15.0
    return bool(prev_in_day and int(curr_open_ts) >= prev_day + (15 * 60 + 15) * 60)


def detect_limit_lock_dir_pure(
    open_ts: np.ndarray,
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
    tick: float,
) -> np.ndarray:
    n = close_p.shape[0]
    lock_dir = np.zeros(n, dtype=np.int8)
    if n == 0:
        return lock_dir
    tol = max(1e-12, 0.25 * float(tick))
    zero_rng = (high_p - low_p) <= tol
    session_ref = float(close_p[0])
    for i in range(1, n):
        new_day = _is_new_settlement_day_pure(int(open_ts[i - 1]), int(open_ts[i]))
        if new_day:
            session_ref = float(close_p[i - 1])
        if not zero_rng[i]:
            continue
        ci = float(close_p[i])
        prev_c = float(close_p[i - 1])
        signed_sess = float(np.log(ci / session_ref))
        signed_gap = float(np.log(ci / prev_c))
        if abs(signed_sess) >= 0.035:
            lock_dir[i] = 1 if signed_sess > 0.0 else -1
        elif abs(signed_gap) >= 0.030:
            lock_dir[i] = 1 if signed_gap > 0.0 else -1
        elif (not new_day) and lock_dir[i - 1] != 0 and abs(ci - prev_c) <= tol:
            lock_dir[i] = lock_dir[i - 1]
    return lock_dir


def is_next_open_blocked_by_limit_lock_pure(series: OHLCVSeriesPure, entry_idx: int, direction: int) -> bool:
    first_mon = int(entry_idx) + 1
    if first_mon >= series.n or entry_idx < 0:
        return False
    if int(series.limit_lock_dir[first_mon]) == int(direction):
        return True
    tol = max(1e-12, 0.25 * max(float(series.cost_spec.tick), 1e-12))
    h1 = float(series.high[first_mon])
    l1 = float(series.low[first_mon])
    if (h1 - l1) <= tol:
        o1 = float(series.open[first_mon])
        sig_c = float(series.close[entry_idx])
        if direction == 1 and o1 >= sig_c - tol and int(series.limit_lock_dir[first_mon]) == 1:
            return True
        if direction == -1 and o1 <= sig_c + tol and int(series.limit_lock_dir[first_mon]) == -1:
            return True
    return False


def clamp_session_close_ts_pure(open_ts: np.ndarray, tf_seconds: int, code: str) -> np.ndarray:
    n = int(open_ts.shape[0])
    close_ts = open_ts + int(tf_seconds)
    if n > 1:
        close_ts[:-1] = np.minimum(close_ts[:-1], open_ts[1:])
    if n == 0 or code not in NIGHT_CLOSE_MINUTES_D10:
        return close_ts
    night_close = NIGHT_CLOSE_MINUTES_D10[code]
    day_close_min = 15 * 60
    for i in range(n):
        ot = int(open_ts[i])
        day_start = _day_start_wall_ts(ot)
        open_min = (ot - day_start) / 60.0
        cap: Optional[int] = None
        if 9 * 60.0 <= open_min < 11 * 60.0 + 30.0:
            if tf_seconds >= 14400:
                next_lim = int(open_ts[i + 1]) if (i + 1 < n) else (day_start + day_close_min * 60)
                if next_lim >= day_start + day_close_min * 60:
                    close_ts[i] = day_start + day_close_min * 60
                cap = day_start + day_close_min * 60
            else:
                cap = day_start + (11 * 60 + 30) * 60
            if tf_seconds <= 1800 and open_min < 10 * 60.0 + 15.0:
                cap = min(cap, day_start + (10 * 60 + 15) * 60)
        elif 13 * 60.0 <= open_min < float(day_close_min):
            cap = day_start + day_close_min * 60
        elif night_close is not None:
            if night_close >= 21 * 60:
                if 21 * 60.0 <= open_min < float(night_close):
                    cap = day_start + int(night_close) * 60
            else:
                if open_min >= 21 * 60.0:
                    cap = day_start + (24 * 60 + int(night_close)) * 60
                elif open_min < float(night_close):
                    cap = day_start + int(night_close) * 60
        if cap is not None and cap > ot and int(close_ts[i]) > cap:
            close_ts[i] = cap
    return close_ts


def aggregate_intraday_df_to_session_bars_pure(df_sub: pd.DataFrame, tf_minutes: int, sub_minutes: int = 1) -> pd.DataFrame:
    m = int(tf_minutes)
    sm = int(sub_minutes)
    bars_per_bucket = m // sm
    sub_sec = sm * 60
    if df_sub.empty:
        return pd.DataFrame(columns=["datetime", "open_ts", "close_ts", "bar_minutes", "open", "high", "low", "close"])
    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    dt_raw = work["datetime"].to_numpy(dtype=np.int64)
    if abs(int(dt_raw[0])) >= 10**15:
        sec = dt_raw // 1_000_000_000
    elif abs(int(dt_raw[0])) >= 10**12:
        sec = dt_raw // 1_000_000
    elif abs(int(dt_raw[0])) >= 10**10:
        sec = dt_raw // 1_000
    else:
        sec = dt_raw
    bj_sec = sec + SHANGHAI_UTC_OFFSET_SEC
    bj_mod_min = (bj_sec % 86400) // 60
    diff_sec = np.diff(sec, prepend=sec[0])
    prev_mod_min = np.roll(bj_mod_min, 1)
    prev_mod_min[0] = bj_mod_min[0]
    is_new_day = (diff_sec >= 14400) & (prev_mod_min >= 480) & (prev_mod_min <= 960)
    is_new_day[0] = False
    session_ids = np.cumsum(is_new_day.astype(np.int64))
    _, counts = np.unique(session_ids, return_counts=True)
    day_starts = np.zeros(len(session_ids), dtype=np.int64)
    if len(counts) > 1:
        cum = np.cumsum(counts[:-1])
        day_starts[cum] = cum
    day_offsets = np.maximum.accumulate(day_starts)
    intra_idx = np.arange(len(session_ids), dtype=np.int64) - day_offsets
    group_key = session_ids * 100000 + (intra_idx // bars_per_bucket)
    agg = (
        work.assign(_g=group_key, _sec=sec)
        .groupby("_g", sort=True)
        .agg(
            datetime=("datetime", "first"),
            first_sec=("_sec", "first"),
            last_sec=("_sec", "last"),
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            n_sub=("datetime", "count"),
        )
        .reset_index(drop=True)
    )
    agg["open_ts"] = agg["first_sec"].astype("int64")
    agg["close_ts"] = (agg["last_sec"] + sub_sec).astype("int64")
    agg["bar_minutes"] = (agg["n_sub"] * sm).astype("int32")
    return agg[["datetime", "open_ts", "close_ts", "bar_minutes", "open", "high", "low", "close"]]


def build_series_pure(
    symbol: str,
    code: str,
    timeframe: str,
    open_ts: np.ndarray,
    close_ts: np.ndarray,
    open_p: np.ndarray,
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
    cost_spec: CostSpecPure,
    eval_window_mask: Optional[np.ndarray] = None,
) -> OHLCVSeriesPure:
    tf_sec = int(TF_SECONDS_PURE[timeframe])
    o_ts = np.asarray(open_ts, dtype=np.int64)
    c_ts = np.asarray(close_ts, dtype=np.int64)
    o = np.asarray(open_p, dtype=np.float64)
    h = np.asarray(high_p, dtype=np.float64)
    l = np.asarray(low_p, dtype=np.float64)
    c = np.asarray(close_p, dtype=np.float64)
    ew = np.ones(o.shape[0], dtype=bool) if eval_window_mask is None else np.asarray(eval_window_mask, dtype=bool)
    if o.size > 0:
        if np.any(c_ts <= o_ts):
            raise E01BoundaryError("INVALID_BAR_CLOSE_LE_OPEN", "close_ts <= open_ts")
        if o.size > 1 and np.any(c_ts[:-1] > o_ts[1:]):
            raise E01BoundaryError("OVERLAPPING_BARS", "close_ts[:-1] > open_ts[1:]")
    ld = detect_limit_lock_dir_pure(o_ts, h, l, c, cost_spec.tick)
    return OHLCVSeriesPure(
        symbol=symbol,
        code=code,
        timeframe=timeframe,
        tf_seconds=tf_sec,
        open_ts=o_ts,
        close_ts=c_ts,
        open=o,
        high=h,
        low=l,
        close=c,
        cost_spec=cost_spec,
        limit_lock_dir=ld,
        eval_window_mask=ew,
    )


def resolve_contract_dir_pure(contracts_sym_root: Path, contract_code: str, seg_start_date: str, seg_end_date: str) -> Optional[Path]:
    base = contract_code.replace(".", "_")
    direct = contracts_sym_root / base
    if direct.is_dir():
        return direct
    cands = sorted(p for p in contracts_sym_root.glob(f"{base}__*") if p.is_dir())
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]
    target_year = int(seg_start_date[:4])
    best: Optional[Path] = None
    best_dist = 10**9
    for cand in cands:
        done_p = cand / "_done.json"
        if done_p.is_file():
            try:
                meta = json.loads(done_p.read_text(encoding="utf-8"))
                w0 = str(meta.get("win_start") or meta.get("dom_start") or "")[:10]
                w1 = str(meta.get("win_end") or meta.get("dom_end") or "")[:10]
                if w0 and w1 and not (seg_end_date < w0 or seg_start_date > w1):
                    return cand
            except (ValueError, OSError):
                pass
        suf = cand.name.split("__")[-1]
        if suf.isdigit() and abs(int(suf) - target_year) < best_dist:
            best_dist = abs(int(suf) - target_year)
            best = cand
    return best or cands[0]


def prepend_ratio_anchored_index_warmup_pure(
    contract_ser: OHLCVSeriesPure,
    index_ser: OHLCVSeriesPure,
    target_pre_bars: int = 360,
) -> Tuple[OHLCVSeriesPure, int]:
    ew = np.asarray(contract_ser.eval_window_mask, dtype=bool)
    ev_pos = np.where(ew)[0]
    if ev_pos.size == 0:
        return contract_ser, 0
    own_pre = int(ev_pos[0])
    need = int(target_pre_bars) - own_pre
    if need <= 0:
        return contract_ser, 0
    first_c_open = int(contract_ser.open_ts[0])
    pre_idx = np.where(index_ser.close_ts <= first_c_open)[0]
    if pre_idx.size == 0:
        return contract_ser, 0
    pre_idx = pre_idx[-need:]
    anchor_idx_c = float(index_ser.close[int(pre_idx[-1])])
    if not np.isfinite(anchor_idx_c) or anchor_idx_c <= 0.0:
        return contract_ser, 0
    ratio = float(contract_ser.open[0]) / anchor_idx_c
    merged = build_series_pure(
        symbol=contract_ser.symbol,
        code=contract_ser.code,
        timeframe=contract_ser.timeframe,
        open_ts=np.concatenate([index_ser.open_ts[pre_idx], contract_ser.open_ts]),
        close_ts=np.concatenate([index_ser.close_ts[pre_idx], contract_ser.close_ts]),
        open_p=np.concatenate([index_ser.open[pre_idx] * ratio, contract_ser.open]),
        high_p=np.concatenate([index_ser.high[pre_idx] * ratio, contract_ser.high]),
        low_p=np.concatenate([index_ser.low[pre_idx] * ratio, contract_ser.low]),
        close_p=np.concatenate([index_ser.close[pre_idx] * ratio, contract_ser.close]),
        cost_spec=contract_ser.cost_spec,
        eval_window_mask=np.concatenate([np.zeros(pre_idx.size, dtype=bool), ew]),
    )
    return merged, int(pre_idx.size)


def enforce_d_ceiling_shanghai(cutoff_shanghai: int, context: str = "rev2_d_adapter") -> int:
    c = int(cutoff_shanghai)
    if c > D_CUTOFF_SHANGHAI_SEC:
        raise ForbiddenCutoffError(
            "CUTOFF_EXCEEDS_D_2024_CEILING",
            f"[{context}] cutoff_shanghai={c} > {D_CUTOFF_SHANGHAI_SEC}",
        )
    return c


def infer_datetime_unit_from_footer_only(pq_path: Path, col_name: str = "datetime") -> Tuple[str, int, int]:
    pf = pq.ParquetFile(pq_path)
    md = pf.metadata
    num_rows = int(md.num_rows)
    if num_rows == 0 or md.num_row_groups == 0:
        return "EMPTY", 1, 0
    names = list(pf.schema_arrow.names)
    col_idx = names.index(col_name)
    st = md.row_group(0).column(col_idx).statistics
    min_val = int(st.min)
    if abs(min_val) >= 10**15:
        return "TRUE_UTC_NANOSECONDS_INT64", 1_000_000_000, num_rows
    if abs(min_val) >= 10**12:
        return "TRUE_UTC_MICROSECONDS_INT64", 1_000_000, num_rows
    if abs(min_val) >= 10**10:
        return "TRUE_UTC_MILLISECONDS_INT64", 1_000, num_rows
    return "UTC_SECONDS_INT64", 1, num_rows


def read_raw_tq_parquet_d_pushdown_rev2(
    pq_path: Path,
    symbol: str,
    *,
    cutoff_shanghai: int = D_CUTOFF_SHANGHAI_SEC,
    columns: Sequence[str] = ("datetime", "open", "high", "low", "close"),
    access_log_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
    module: str = "step2_rev2_d_adapter:raw_tq",
) -> pd.DataFrame:
    code = assert_d_allowed_symbol(symbol, context=module)
    cut_sh = enforce_d_ceiling_shanghai(cutoff_shanghai, context=module)
    cut_utc = cut_sh - SHANGHAI_UTC_OFFSET_SEC
    unit_name, div, footer_rows = infer_datetime_unit_from_footer_only(pq_path, col_name="datetime")
    if footer_rows == 0:
        return pd.DataFrame(columns=list(columns))
    cut_raw = int(cut_utc) * int(div)
    flt = [("datetime", "<", cut_raw)]
    df = pd.read_parquet(pq_path, columns=list(columns), filters=flt)
    if not df.empty:
        max_raw = int(df["datetime"].max())
        if max_raw >= cut_raw:
            raise ForbiddenCutoffError("PUSHDOWN_RAW_TQ_CUTOFF_BREACH", f"max={max_raw} >= {cut_raw}")
        max_open_sh = int(max_raw // div) + SHANGHAI_UTC_OFFSET_SEC
        assert_d_cutoff_shanghai(max_open_sh, field_name="max_open_ts_shanghai", context=module)
    else:
        max_open_sh = -1
    _append_access_log(
        access_log_path,
        {
            "step": "STEP_2_REV2",
            "module": module,
            "symbol": code,
            "source_path": _rel_or_name(pq_path, repo_root),
            "operation_mode": "STANDALONE_PYARROW_FOOTER_UNIT_AND_PUSHDOWN_RAW_TQ_D_ONLY",
            "inferred_ts_encoding": unit_name,
            "used_read_row_group_0": False,
            "pushdown_predicate": str(flt),
            "footer_total_rows": int(footer_rows),
            "rows_materialized": int(len(df)),
            "post_2023_rows_materialized": 0,
            "max_open_ts_shanghai": int(max_open_sh),
            "cutoff_enforced_shanghai": int(cut_sh),
        },
    )
    return df


def read_session_bars_index_d_pushdown_rev2(
    archive_root: Path,
    symbol: str,
    timeframe: str,
    cost_spec: CostSpecPure,
    *,
    cutoff_shanghai: int = D_CUTOFF_SHANGHAI_SEC,
    access_log_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
    module: str = "step2_rev2_d_adapter:session_bars_index",
) -> OHLCVSeriesPure:
    code = assert_d_allowed_symbol(symbol, context=module)
    cut_sh = enforce_d_ceiling_shanghai(cutoff_shanghai, context=module)
    cut_utc = cut_sh - SHANGHAI_UTC_OFFSET_SEC
    pq_path = Path(archive_root) / "session_bars" / "futures_index" / code.replace(".", "_") / f"{timeframe}.parquet"
    footer_rows = int(pq.ParquetFile(pq_path).metadata.num_rows)
    flt = [("close_ts", "<", int(cut_utc))]
    df = pd.read_parquet(pq_path, columns=["open_ts", "close_ts", "open", "high", "low", "close"], filters=flt)
    o_ts = df["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
    c_ts = df["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
    o = df["open"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)
    order = np.argsort(o_ts, kind="mergesort")
    o_ts, c_ts, o, h, l, c = o_ts[order], c_ts[order], o[order], h[order], l[order], c[order]
    valid = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (o > 0) & (h > 0) & (l > 0) & (c > 0)
    o_ts, c_ts, o, h, l, c = o_ts[valid], c_ts[valid], o[valid], h[valid], l[valid], c[valid]
    if o_ts.size > 1:
        keep_u = np.concatenate([o_ts[:-1] < o_ts[1:], [True]])
        o_ts, c_ts, o, h, l, c = o_ts[keep_u], c_ts[keep_u], o[keep_u], h[keep_u], l[keep_u], c[keep_u]
    max_close_sh = int(c_ts.max())
    assert_d_cutoff_shanghai(max_close_sh, field_name="index_max_close_ts_shanghai", context=module)
    _append_access_log(
        access_log_path,
        {
            "step": "STEP_2_REV2",
            "module": module,
            "symbol": code,
            "source_path": _rel_or_name(pq_path, repo_root),
            "operation_mode": "STANDALONE_PYARROW_PUSHDOWN_SESSION_BARS_INDEX_D_ONLY",
            "used_read_row_group_0": False,
            "pushdown_predicate": str(flt),
            "footer_total_rows": int(footer_rows),
            "rows_materialized": int(o_ts.size),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(max_close_sh),
            "cutoff_enforced_shanghai": int(cut_sh),
        },
    )
    return build_series_pure(f"KQ.i@{code}", code, timeframe, o_ts, c_ts, o, h, l, c, cost_spec)


def load_dual_prewarm_single_segment_rev2(
    repo_root: Path,
    symbol: str,
    timeframe: str,
    contract_id: str,
    dom_start_date: str,
    dom_end_date: str,
    *,
    cutoff_shanghai: int = D_CUTOFF_SHANGHAI_SEC,
    warmup_target_bars: int = 360,
    load_subbar: bool = True,
    access_log_path: Optional[Path] = None,
) -> DualPrewarmSegmentPairPure:
    """100% standalone dual-prewarm single-segment loader (ZERO e08_backtest/quant_lib/data_adapter imports!)."""
    code = assert_d_allowed_symbol(symbol, context="rev2_dual_prewarm")
    cut_sh = enforce_d_ceiling_shanghai(cutoff_shanghai, context="rev2_dual_prewarm")
    if str(dom_end_date)[:10] > "2023-12-31":
        raise ForbiddenCutoffError("POST_2023_DOM_END_DATE", f"dom_end_date={dom_end_date} > 2023-12-31")

    archive_root = Path(repo_root) / "market-data/tq-pro-archive"
    spec = load_cost_spec_json_only(repo_root, code)
    contracts_sym_root = archive_root / "raw_tq" / "futures_contracts" / code.replace(".", "_")
    cdir = resolve_contract_dir_pure(contracts_sym_root, contract_id, dom_start_date, dom_end_date)
    if cdir is None:
        raise FileNotFoundError(f"Contract dir missing for {contract_id}")

    # Load 1m -> aggregate session bars
    f_1m = cdir / "1m.parquet"
    tf_min = int(timeframe[:-1])
    df_1m = read_raw_tq_parquet_d_pushdown_rev2(
        f_1m, code, cutoff_shanghai=cut_sh, access_log_path=access_log_path, repo_root=repo_root, module=f"step2_rev2_d_adapter:1m_to_{timeframe}"
    )
    agg = aggregate_intraday_df_to_session_bars_pure(df_1m, tf_min, sub_minutes=1)
    o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
    c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
    o = agg["open"].to_numpy(dtype=np.float64)
    h = agg["high"].to_numpy(dtype=np.float64)
    l = agg["low"].to_numpy(dtype=np.float64)
    c = agg["close"].to_numpy(dtype=np.float64)

    keep_d = c_ts < cut_sh
    n_drop_24 = int((~keep_d).sum())
    o_ts, c_ts, o, h, l, c = o_ts[keep_d], c_ts[keep_d], o[keep_d], h[keep_d], l[keep_d], c[keep_d]
    assert_d_cutoff_shanghai(int(c_ts.max()), field_name="contract_close_ts", context="rev2_dual_prewarm")

    dom_start_ts = _parse_date_wall_start(dom_start_date)
    dom_end_excl = min(_parse_date_wall_end_excl(dom_end_date), cut_sh)
    ew_mask = (o_ts >= dom_start_ts) & (o_ts < dom_end_excl)
    ev_pos = np.where(ew_mask)[0]

    strict_ser = build_series_pure(contract_id, code, timeframe, o_ts, c_ts, o, h, l, c, spec, eval_window_mask=ew_mask)
    strict_mask_audit = validate_prewarm_eval_mask(
        strict_ser.eval_window_mask.tolist(), 0, "STRICT_SINGLE_CONTRACT_OWN_BARS"
    )

    idx_ser = read_session_bars_index_d_pushdown_rev2(
        archive_root, code, timeframe, spec, cutoff_shanghai=cut_sh, access_log_path=access_log_path, repo_root=repo_root
    )
    legacy_ser, n_prep = prepend_ratio_anchored_index_warmup_pure(strict_ser, idx_ser, target_pre_bars=warmup_target_bars)
    assert_d_cutoff_shanghai(int(legacy_ser.close_ts.max()), field_name="legacy_close_ts", context="rev2_dual_prewarm")
    legacy_mask_audit = validate_prewarm_eval_mask(
        legacy_ser.eval_window_mask.tolist(), int(n_prep), "LEGACY_RATIO_ANCHORED_PREWARM"
    )

    sub_ser: Optional[OHLCVSeriesPure] = None
    if load_subbar:
        sub_tf = "1m" if timeframe == "5m" else "5m"
        f_sub = cdir / f"{sub_tf}.parquet"
        if f_sub.is_file():
            df_sub = read_raw_tq_parquet_d_pushdown_rev2(
                f_sub, code, cutoff_shanghai=cut_sh, access_log_path=access_log_path, repo_root=repo_root, module=f"step2_rev2_d_adapter:subbar_{sub_tf}"
            )
            dt_v = df_sub["datetime"].to_numpy(dtype=np.int64)
            so_ts = (dt_v // 1_000_000_000 if abs(int(dt_v[0])) >= 10**15 else dt_v) + SHANGHAI_UTC_OFFSET_SEC
            order_s = np.argsort(so_ts, kind="mergesort")
            so_ts = so_ts[order_s]
            so = df_sub["open"].to_numpy(dtype=np.float64)[order_s]
            sh = df_sub["high"].to_numpy(dtype=np.float64)[order_s]
            sl = df_sub["low"].to_numpy(dtype=np.float64)[order_s]
            sc = df_sub["close"].to_numpy(dtype=np.float64)[order_s]
            if so_ts.size > 1:
                ku = np.concatenate([so_ts[:-1] < so_ts[1:], [True]])
                so_ts, so, sh, sl, sc = so_ts[ku], so[ku], sh[ku], sl[ku], sc[ku]
            sc_ts = clamp_session_close_ts_pure(so_ts, int(TF_SECONDS_PURE[sub_tf]), code)
            ks = sc_ts < cut_sh
            so_ts, sc_ts, so, sh, sl, sc = so_ts[ks], sc_ts[ks], so[ks], sh[ks], sl[ks], sc[ks]
            assert_d_cutoff_shanghai(int(sc_ts.max()), field_name="subbar_close_ts", context="rev2_dual_prewarm")
            sub_ser = build_series_pure(contract_id, code, sub_tf, so_ts, sc_ts, so, sh, sl, sc, spec)

    assert_zero_forbidden_modules_loaded(context="load_dual_prewarm_single_segment_rev2")
    return DualPrewarmSegmentPairPure(
        symbol=code,
        contract_id=str(contract_id),
        timeframe=str(timeframe),
        dom_start_date=str(dom_start_date),
        dom_end_date=str(dom_end_date),
        segment_key=f"{contract_id}|{dom_start_date}|{dom_end_date}",
        contract_dir_name=cdir.name,
        synth_source="1m",
        strict_series=strict_ser,
        legacy_series=legacy_ser,
        n_index_warmup_prepended=int(n_prep),
        n_own_pre_main_bars=int(ev_pos[0]),
        n_eval_bars=int(ev_pos.size),
        n_post_main_bars=int(strict_ser.n - 1 - int(ev_pos[-1])),
        n_year_end_cross24_bars_dropped=n_drop_24,
        sub_series=sub_ser,
        strict_eval_mask_audit=strict_mask_audit,
        legacy_eval_mask_audit=legacy_mask_audit,
    )
