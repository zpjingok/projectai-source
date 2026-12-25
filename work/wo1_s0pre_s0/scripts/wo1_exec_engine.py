#!/usr/bin/env python3
"""WO-1 Task C Core Execution, Labeling, Near-Miss, and Wave-Cluster Engine.

Strictly implements WO-1 Sections 2.1 - 2.5:
- Global time cap: close_ts < 1577836800 (strictly PRE20; zero >=2020 reads).
- Same-contract canonical session-elapsed bars one-step from 5m (V2.3 aggregator) + official 1d,
  with CZCE __YYYY generation routing so zero 2026 collision occurs.
- Entry convention: bar_t_close (with forward observation strictly starting at tau = t + 1).
- T_end: min(last valid bar on/before contract dom_end, close_ts < 1577836800).
- Risk_ticks < 4.0 counted and physically dropped from C2/C3/N_eff.
- Adverse-Stop-First & Gap-Open Realistic Fill (Open +/- 1t + entry 1t = 2t).
- Next-bar trailing/BE stop activation & next-bar Open close-condition exits (boundary_closeout at T_end).
- Pure first-passage H=48 labels (Y_garbage, Y_fattail, MFE_alive_48, is_right_censored_48).
- Static 5 commodity sectors & exact O(N log N) sweep-line Union-Find wave_cluster_id.
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[3]
V23_ROOT = REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"

for _p in (str(REPO_ROOT), str(V23_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from src.binding_mt1_v3 import (  # noqa: E402
    FORBIDDEN_SYMBOLS_T5,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    SHANGHAI_UTC_OFFSET_SEC,
)
from src.canonical_session_aggregator import aggregate_5m_to_canonical_session_bars  # noqa: E402
from e08_backtest.core_v1 import features as core_feat  # noqa: E402

# Section 2.5 Static 5 Commodity Sectors (Zero DOF)
SECTOR_MAP_5: Dict[str, str] = {}
for _sec, _codes in {
    "BLACK": ("rb", "hc", "i", "j", "jm", "zc", "sf", "sm", "fg", "sa", "ss", "wr"),
    "NONFERROUS": ("cu", "al", "zn", "pb", "ni", "sn", "bc", "ao", "lc", "si"),
    "ENERGY_CHEM": ("sc", "fu", "lu", "pg", "bu", "ru", "nr", "sp", "l", "pp", "v", "eg", "eb", "ma", "ta", "pf", "ur", "sh", "px", "br"),
    "AGRI": ("a", "b", "m", "y", "p", "c", "cs", "jd", "lh", "rr", "oi", "rm", "rs", "cf", "cy", "sr", "ap", "cj", "pk"),
    "PRECIOUS": ("au", "ag"),
}.items():
    for _c in _codes:
        SECTOR_MAP_5[_c] = _sec

TF_SECONDS: Dict[str, int] = {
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

# ---------------------------------------------------------------------------
# Trading Calendar & Futures Trading Day Assignment
# ---------------------------------------------------------------------------


class Pre20TradingCalendar:
    """Official trading calendar strictly capped at < 2020-01-01."""

    def __init__(self, calendar_path: Path = ARCHIVE_ROOT / "manifests" / "trading_calendar.json") -> None:
        raw = json.loads(calendar_path.read_text(encoding="utf-8"))
        # Include 2015 for pre-main warmup dates, strictly <= 2019-12-31 trading days only
        dates: List[str] = []
        for item in raw["dates"]:
            if isinstance(item, dict):
                if item.get("trading") is not True:
                    continue
                ds = str(item.get("date", ""))[:10]
            else:
                ds = str(item)[:10]
            if "2015-01-01" <= ds <= "2019-12-31":
                dates.append(ds)
        dates = sorted(set(dates))
        if len(dates) < 900:
            raise RuntimeError(f"TRADING_CALENDAR_PARSE_ERROR:only {len(dates)} trading days loaded")
        self.dates: List[str] = dates
        self.date_to_idx: Dict[str, int] = {d: i for i, d in enumerate(dates)}
        self.day_ordinals: List[int] = [dt.date.fromisoformat(d).toordinal() for d in dates]

    def bar_trading_date_and_idx(self, open_ts_bj: int, is_daily: bool = False) -> Tuple[str, int]:
        """Assign exact Chinese futures trading date & continuous integer trading-day index.

        Night session bars (HH:MM >= 18:00 or < 06:00) belong to the next trading day.
        Day session bars (06:00 <= HH:MM < 18:00) belong to that calendar day.
        """
        d_utc = dt.datetime.fromtimestamp(int(open_ts_bj), tz=dt.timezone.utc)
        cal_date = d_utc.date()
        if is_daily:
            ds = cal_date.isoformat()
            idx = self.date_to_idx.get(ds)
            if idx is not None:
                return ds, idx
            ord_v = cal_date.toordinal()
            pos = bisect.bisect_left(self.day_ordinals, ord_v)
            pos = min(max(0, pos), len(self.dates) - 1)
            return self.dates[pos], pos

        hm = d_utc.hour * 60 + d_utc.minute
        ord_v = cal_date.toordinal()
        if hm >= 18 * 60:
            # Evening night session (e.g. Fri 21:00 -> Mon trading day): strictly next trading day > cal_date
            pos = bisect.bisect_right(self.day_ordinals, ord_v)
        else:
            # Post-midnight (00:00..04:59) or Daytime (08:00..15:15): first trading day >= cal_date
            pos = bisect.bisect_left(self.day_ordinals, ord_v)
        if pos >= len(self.dates):
            # E.g. 2019-12-31 night session would belong to 2020-01-02 (already excluded by < 1577836800?
            # Wait: 2019-12-31 had no night session or if any bar >= 2019-12-31 18:00, clamp to sentinel outside PRE20!)
            return "2020-01-02", len(self.dates)
        return self.dates[pos], pos


def get_sector_5_strict(symbol: str) -> str:
    clean = symbol.replace("KQ.m@", "").replace("KQ.i@", "").replace("tianqin:", "").strip()
    part = clean.split(".", 1)[1] if "." in clean else (clean.split("_", 1)[1] if "_" in clean else clean)
    m = re.match(r"^([A-Za-z]+)", part)
    if not m:
        raise ValueError(f"INVALID_SYMBOL_FORMAT:{symbol}")
    pref = m.group(1).lower()
    if pref not in SECTOR_MAP_5:
        raise ValueError(f"SYMBOL_OUTSIDE_5_COMMODITY_SECTORS:{symbol}(prefix={pref})")
    return SECTOR_MAP_5[pref]


# ---------------------------------------------------------------------------
# Same-Contract PRE20 Bar Loader (V2.3 Canonical Session-Elapsed)
# ---------------------------------------------------------------------------


def resolve_pre20_contract_dir(sym_contracts_root: Path, contract_id: str, dom_start_date: str) -> Optional[Path]:
    """Resolve PRE20 contract folder, routing CZCE 3-digit contracts cleanly to __2016/__2017 dirs."""
    cid_dir = contract_id.replace(".", "_")
    dom_year = int(dom_start_date[:4])
    gen_cands = sorted(sym_contracts_root.glob(f"{cid_dir}__*"))
    best_gen: Optional[Path] = None
    best_dist = 999
    for gc in gen_cands:
        if not gc.is_dir():
            continue
        m = re.search(r"__(\d{4})$", gc.name)
        if not m:
            continue
        gy = int(m.group(1))
        if gy <= 2020:
            dist = abs(gy - dom_year)
            if dist < best_dist:
                best_dist = dist
                best_gen = gc
    if best_gen is not None and (best_gen / "5m.parquet").is_file():
        return best_gen

    plain = sym_contracts_root / cid_dir
    if plain.is_dir() and (plain / "5m.parquet").is_file():
        return plain
    return None


def _fold_daily_bars_causal(bars_1d: List[Dict[str, Any]], k_days: int) -> List[Dict[str, Any]]:
    """Causally fold consecutive k_days 1d bars into 2d/4d/8d without any lookahead."""
    out: List[Dict[str, Any]] = []
    n = len(bars_1d)
    for i in range(0, n - k_days + 1, k_days):
        chunk = bars_1d[i : i + k_days]
        out.append({
            "time": int(chunk[0]["time"]),
            "close_ts": int(chunk[-1]["close_ts"]),
            "open": float(chunk[0]["open"]),
            "high": max(float(b["high"]) for b in chunk),
            "low": min(float(b["low"]) for b in chunk),
            "close": float(chunk[-1]["close"]),
            "trading_date": str(chunk[-1]["trading_date"]),
            "d_idx": int(chunk[-1]["d_idx"]),
            "is_complete": True,
            "gap_before": False,
        })
    return out


def _bars_from_arrays(
    open_ts: np.ndarray,
    close_ts: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    cal: Pre20TradingCalendar,
    dom_dates_set: set[str],
    dom_end_date: str,
    *,
    is_daily: bool = False,
    upstream_gap_break: Optional[np.ndarray] = None,
) -> Tuple[List[Dict[str, Any]], List[bool], int]:
    """Build dict bar list strictly capped at <= dom_end_date AND close_ts < PRE20_CUTOFF_TS.

    Returns (bars, in_dom_window_mask, max_close_ts).
    """
    bars: List[Dict[str, Any]] = []
    in_dom: List[bool] = []
    max_cts = 0
    n = len(close_ts)
    for i in range(n):
        cts_i = int(close_ts[i])
        if cts_i >= PRE20_CUTOFF_TS:
            break
        ots_i = int(open_ts[i])
        td, d_idx = cal.bar_trading_date_and_idx(ots_i, is_daily=is_daily)
        if td > dom_end_date:
            break
        oi, hi, li, ci = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        if not (math.isfinite(oi) and math.isfinite(hi) and math.isfinite(li) and math.isfinite(ci)):
            continue
        if li > hi or oi < li or oi > hi or ci < li or ci > hi or hi <= 0.0:
            continue
        if cts_i > max_cts:
            max_cts = cts_i
        ugb = bool(upstream_gap_break[i]) if upstream_gap_break is not None else False
        bars.append({
            "time": ots_i,
            "close_ts": cts_i,
            "open": oi,
            "high": hi,
            "low": li,
            "close": ci,
            "trading_date": td,
            "d_idx": d_idx,
            "is_complete": True,
            "gap_before": ugb,
        })
        in_dom.append(td in dom_dates_set)
    return bars, in_dom, max_cts


def load_contract_pre20_bars_by_tf(
    symbol: str,
    contract_id: str,
    cdir: Path,
    dom_dates_set: set[str],
    dom_end_date: str,
    cal: Pre20TradingCalendar,
) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, List[bool]], int]:
    """Load & build strictly PRE20 canonical session-elapsed bars across 5m..1d (+2d,4d,8d) for one contract."""
    if symbol in FORBIDDEN_SYMBOLS_T5:
        raise RuntimeError(f"FORBIDDEN_T5_SYMBOL:{symbol}")

    p5 = cdir / "5m.parquet"
    if not p5.is_file():
        return {}, {}, 0

    tbl5 = pq.read_table(p5, columns=["datetime", "open", "high", "low", "close"])
    dts5 = tbl5["datetime"].to_numpy(zero_copy_only=False).astype(np.int64)
    ots5 = (dts5 // 1_000_000_000) + SHANGHAI_UTC_OFFSET_SEC
    cts5 = ots5 + 300
    m5 = cts5 < PRE20_CUTOFF_TS
    if not np.any(m5):
        return {}, {}, 0

    ots5_p = ots5[m5]
    cts5_p = cts5[m5]
    op5 = tbl5["open"].to_numpy(zero_copy_only=False)[m5]
    hp5 = tbl5["high"].to_numpy(zero_copy_only=False)[m5]
    lp5 = tbl5["low"].to_numpy(zero_copy_only=False)[m5]
    cp5 = tbl5["close"].to_numpy(zero_copy_only=False)[m5]

    bars_by_tf: Dict[str, List[Dict[str, Any]]] = {}
    in_dom_by_tf: Dict[str, List[bool]] = {}
    global_max_cts = 0

    # Native 5m
    b5, dom5, mx5 = _bars_from_arrays(ots5_p, cts5_p, op5, hp5, lp5, cp5, cal, dom_dates_set, dom_end_date, is_daily=False)
    bars_by_tf["5m"] = b5
    in_dom_by_tf["5m"] = dom5
    global_max_cts = max(global_max_cts, mx5)

    # One-step V2.3 canonical session-elapsed derived TFs
    cids_5 = [contract_id] * len(ots5_p)
    for tf in ("10m", "15m", "30m", "60m", "120m", "240m"):
        agg = aggregate_5m_to_canonical_session_bars(
            symbol=symbol,
            source_timeframe="5m",
            target_timeframe=tf,
            open_ts=ots5_p,
            close_ts=cts5_p,
            contract_id=cids_5,
            open_prices=op5,
            high_prices=hp5,
            low_prices=lp5,
            close_prices=cp5,
            cutoff_mode="reject",
            suppress_carry_flat=True,
            market_profile="CN_FUTURES",
        )
        if agg.n_bars > 0:
            btf, dtf, mxt = _bars_from_arrays(
                agg.open_ts,
                agg.close_ts,
                agg.open_int.astype(np.float64) / float(PRICE_SCALE),
                agg.high_int.astype(np.float64) / float(PRICE_SCALE),
                agg.low_int.astype(np.float64) / float(PRICE_SCALE),
                agg.close_int.astype(np.float64) / float(PRICE_SCALE),
                cal,
                dom_dates_set,
                dom_end_date,
                is_daily=False,
                upstream_gap_break=agg.upstream_gap_break,
            )
            bars_by_tf[tf] = btf
            in_dom_by_tf[tf] = dtf
            global_max_cts = max(global_max_cts, mxt)
        else:
            bars_by_tf[tf] = []
            in_dom_by_tf[tf] = []

    # Official same-contract 1d + causal 2d/4d/8d folds (zero data_adapter disk fallback!)
    p1d = cdir / "1d.parquet"
    if p1d.is_file():
        tbl1 = pq.read_table(p1d, columns=["datetime", "open", "high", "low", "close"])
        dts1 = tbl1["datetime"].to_numpy(zero_copy_only=False).astype(np.int64)
        ots1 = (dts1 // 1_000_000_000) + SHANGHAI_UTC_OFFSET_SEC
        cts1 = ots1 + 54000
        m1 = cts1 < PRE20_CUTOFF_TS
        if np.any(m1):
            b1, dom1, mx1 = _bars_from_arrays(
                ots1[m1],
                cts1[m1],
                tbl1["open"].to_numpy(zero_copy_only=False)[m1],
                tbl1["high"].to_numpy(zero_copy_only=False)[m1],
                tbl1["low"].to_numpy(zero_copy_only=False)[m1],
                tbl1["close"].to_numpy(zero_copy_only=False)[m1],
                cal,
                dom_dates_set,
                dom_end_date,
                is_daily=True,
            )
            bars_by_tf["1d"] = b1
            in_dom_by_tf["1d"] = dom1
            global_max_cts = max(global_max_cts, mx1)
            bars_by_tf["2d"] = _fold_daily_bars_causal(b1, 2)
            bars_by_tf["4d"] = _fold_daily_bars_causal(b1, 4)
            bars_by_tf["8d"] = _fold_daily_bars_causal(b1, 8)
            in_dom_by_tf["2d"] = [b["trading_date"] in dom_dates_set for b in bars_by_tf["2d"]]

    return bars_by_tf, in_dom_by_tf, global_max_cts


# ---------------------------------------------------------------------------
# Causal Geometry Flags (for C2 empirical_archetype_hint)
# ---------------------------------------------------------------------------


def precompute_ma_context_flags(bars: List[Dict[str, Any]]) -> Dict[str, np.ndarray]:
    """Compute causal SMA20, SMA35, SMA120, SMA240 arrays on a contract's bar sequence."""
    n = len(bars)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    out: Dict[str, np.ndarray] = {"c": c}
    if n == 0:
        for p in (20, 35, 120, 240):
            out[f"ma{p}"] = np.empty(0, dtype=np.float64)
        return out
    csum = np.empty(n + 1, dtype=np.float64)
    csum[0] = 0.0
    np.cumsum(c, out=csum[1:])
    for p in (20, 35, 120, 240):
        arr = np.full(n, np.nan, dtype=np.float64)
        if n >= p:
            arr[p - 1 :] = (csum[p:] - csum[:-p]) / float(p)
        out[f"ma{p}"] = arr
    return out


def eval_entry_ma_alignment(ma_ctx: Dict[str, np.ndarray], idx: int, side: int) -> Tuple[int, int]:
    """Return (is_counter_ma120_240, is_pro_ma20_35) at bar idx."""
    c_i = float(ma_ctx["c"][idx])
    m20 = float(ma_ctx["ma20"][idx])
    m35 = float(ma_ctx["ma35"][idx])
    m120 = float(ma_ctx["ma120"][idx])
    m240 = float(ma_ctx["ma240"][idx])

    is_pro_20_35 = 0
    if math.isfinite(m20) and math.isfinite(m35):
        if side * (m20 - m35) > 0.0 and side * (c_i - m35) > 0.0:
            is_pro_20_35 = 1

    is_counter_120_240 = 0
    if math.isfinite(m120) and math.isfinite(m240):
        # Counter long-term river: price is on adverse side of BOTH MA120 & MA240, or MA120 is on adverse side of MA240 and price is on adverse side of MA120
        if (side * (c_i - m120) < 0.0) and (side * (c_i - m240) < 0.0 or side * (m120 - m240) < 0.0):
            is_counter_120_240 = 1
    elif math.isfinite(m120):
        if side * (c_i - m120) < 0.0:
            is_counter_120_240 = 1
    return is_counter_120_240, is_pro_20_35


# ---------------------------------------------------------------------------
# Section 2.3 & 2.4 Pure-Path First-Passage Labels (H = 48)
# ---------------------------------------------------------------------------


def eval_pure_barrier_h48(
    o_arr: np.ndarray,
    h_arr: np.ndarray,
    l_arr: np.ndarray,
    entry_idx: int,
    t_end: int,
    side: int,
    entry_p: float,
    init_sl_p: float,
    risk_points: float,
    horizon: int = 48,
) -> Tuple[float, int, int, int]:
    """Exact Section 2.3 & 2.4 pure-path first-passage evaluation over tau in [t+1, min(t+48, T_end)].

    Returns (mfe_alive_48, y_garbage, y_fattail_barrier, is_right_censored_48).
    """
    h_avail = t_end - entry_idx
    h_eval = min(horizon, h_avail)
    tau_neg1: Optional[int] = None
    tau_pos3: Optional[int] = None
    mfe_alive = 0.0

    for rel in range(1, h_eval + 1):
        tau = entry_idx + rel
        om = float(o_arr[tau])
        hm = float(h_arr[tau])
        lm = float(l_arr[tau])

        # Step 1: Gap-open stop check (bar's favorable extreme NOT counted!)
        if (side == 1 and om <= init_sl_p) or (side == -1 and om >= init_sl_p):
            tau_neg1 = rel
            break
        # Step 2: Intrabar Adverse-Stop-First (overrides any same-bar +3R; bar favorable extreme NOT counted!)
        if (side == 1 and lm <= init_sl_p) or (side == -1 and hm >= init_sl_p):
            tau_neg1 = rel
            break
        # Step 3: Bar survived untouched -> update alive MFE
        fav_r = ((hm - entry_p) if side == 1 else (entry_p - lm)) / risk_points
        if fav_r > mfe_alive:
            mfe_alive = fav_r
        if tau_pos3 is None and fav_r >= 3.0:
            tau_pos3 = rel

    y_garbage = 1 if (tau_neg1 is not None and mfe_alive < 1.0) else 0
    y_fattail = 1 if (tau_pos3 is not None and (tau_neg1 is None or tau_pos3 < tau_neg1)) else 0
    is_rc48 = 1 if (h_avail < horizon and tau_neg1 is None and tau_pos3 is None) else 0
    return float(mfe_alive), y_garbage, y_fattail, is_rc48


# ---------------------------------------------------------------------------
# Section 2.3 Strict Native Exit Simulators (Shadow & Reserve Adapter)
# ---------------------------------------------------------------------------


def simulate_shadow_exit_s23(
    scheme_code: str,
    entry_idx: int,
    t_end: int,
    side: int,
    entry_p: float,
    init_sl_p: float,
    risk_points: float,
    tick_size: float,
    prep_micro: Dict[str, Any],
    wob_mask: Optional[np.ndarray] = None,
    atr_eff_arr: Optional[np.ndarray] = None,
    tier_weight: float = 1.0,
) -> Dict[str, Any]:
    """Strict Section 2.3 execution of frozen shadow exit rules (X-0, X-CH3, StepBE, Wait3R, Char1X1d, D6).

    Enforces:
    - Gap-open stop fill at Open (+ 2t friction)
    - Intrabar Adverse-Stop-First fill at active_sl (+ 2t friction), favorable extreme ignored
    - Trailing/BE SL updates strictly effective starting next bar (tau + 1)
    - Close-condition exits (stagnant_no2r_48, leg2_ma20_cross) executed at next bar Open O[tau + 1]
      (or C[T_end] with exit_reason='boundary_closeout' if tau == T_end).
    """
    O_m = prep_micro["O"]
    H_m = prep_micro["H"]
    L_m = prep_micro["L"]
    C_m = prep_micro["C"]
    M_m = prep_micro["M"]
    A_m = prep_micro["A"]

    friction_r_2t = (2.0 * tick_size) / risk_points

    if scheme_code == "X-ContFail_D6":
        core_alive = True
        core_sl = init_sl_p
        core_best_fav = 0.0
        swing_alive = True
        swing_entry_p = entry_p
        swing_sl = init_sl_p
        swing_pending_exit = False
        swing_pending_entry = False
        pending_swing_sl = init_sl_p
        pending_core_close_exit = False
        phase = 0
        seen_profitable_close = False
        h1_p = entry_p
        l1_p = entry_p
        w2_peak = entry_p
        rolls_done = 0
        realized_swing_r = 0.0
        final_exit_p = float(C_m[t_end])
        final_exit_idx = t_end
        exit_reason = "boundary_closeout"

        for cur_i in range(entry_idx + 1, t_end + 1):
            om, hm, lm, cm = float(O_m[cur_i]), float(H_m[cur_i]), float(L_m[cur_i]), float(C_m[cur_i])
            if pending_core_close_exit:
                final_exit_p, final_exit_idx, exit_reason = om, cur_i, "stagnant_no2r_48"
                if swing_alive:
                    realized_swing_r += 0.5 * (side * (om - swing_entry_p) / risk_points)
                    swing_alive = False
                core_alive = False
                break

            if swing_pending_exit and swing_alive:
                realized_swing_r += 0.5 * (side * (om - swing_entry_p) / risk_points)
                swing_alive = False
                swing_pending_exit = False

            if swing_pending_entry and (not swing_alive) and core_alive:
                swing_pending_entry = False
                if (side == 1 and om > core_sl) or (side == -1 and om < core_sl):
                    swing_alive = True
                    swing_entry_p = om
                    if side == 1:
                        swing_sl = min(om - 2.0 * tick_size, max(pending_swing_sl, om - risk_points, core_sl))
                    else:
                        swing_sl = max(om + 2.0 * tick_size, min(pending_swing_sl, om + risk_points, core_sl))
                    rolls_done += 1
                    phase = 0
                    h1_p = max(h1_p, om) if side == 1 else min(h1_p, om)

            if swing_alive:
                if (side == 1 and om <= swing_sl) or (side == -1 and om >= swing_sl):
                    realized_swing_r += 0.5 * (side * (om - swing_entry_p) / risk_points)
                    swing_alive = False
                elif (side == 1 and lm <= swing_sl) or (side == -1 and hm >= swing_sl):
                    realized_swing_r += 0.5 * (side * (swing_sl - swing_entry_p) / risk_points)
                    swing_alive = False

            if (side == 1 and om <= core_sl) or (side == -1 and om >= core_sl):
                final_exit_p, final_exit_idx, exit_reason = om, cur_i, "sl_gap"
                core_alive = False
            elif (side == 1 and lm <= core_sl) or (side == -1 and hm >= core_sl):
                final_exit_p, final_exit_idx, exit_reason = core_sl, cur_i, "sl_normal"
                core_alive = False
            else:
                fav = (entry_p - lm) if side == -1 else (hm - entry_p)
                if fav > core_best_fav:
                    core_best_fav = fav

            if not core_alive:
                if swing_alive:
                    realized_swing_r += 0.5 * (side * (final_exit_p - swing_entry_p) / risk_points)
                    swing_alive = False
                break

            bars_held = cur_i - entry_idx
            if core_best_fav < 2.0 * risk_points and bars_held >= 48:
                if cur_i < t_end:
                    pending_core_close_exit = True
                    continue
                final_exit_p, final_exit_idx, exit_reason = cm, cur_i, "boundary_closeout"
                if swing_alive:
                    realized_swing_r += 0.5 * (side * (cm - swing_entry_p) / risk_points)
                    swing_alive = False
                core_alive = False
                break

            # Next-bar trailing updates
            if core_best_fav >= 2.0 * risk_points:
                be_offset = max(0.15 * risk_points, 2.0 * tick_size)
                cand_be = (entry_p - be_offset) if side == -1 else (entry_p + be_offset)
                core_sl = min(core_sl, cand_be) if side == -1 else max(core_sl, cand_be)
            elif core_best_fav >= 1.4 * risk_points:
                cand_half = (entry_p + 0.35 * risk_points) if side == -1 else (entry_p - 0.35 * risk_points)
                core_sl = min(core_sl, cand_half) if side == -1 else max(core_sl, cand_half)

            at_cur = A_m[cur_i]
            if core_best_fav >= 3.0 * risk_points and at_cur is not None and at_cur > 0:
                best_p = (entry_p - core_best_fav) if side == -1 else (entry_p + core_best_fav)
                cand_sl = (best_p + 3.0 * float(at_cur)) if side == -1 else (best_p - 3.0 * float(at_cur))
                core_sl = min(core_sl, cand_sl) if side == -1 else max(core_sl, cand_sl)

            if cur_i >= t_end:
                final_exit_p, final_exit_idx, exit_reason = cm, cur_i, "boundary_closeout"
                break

            m3_i, m5_i = M_m[3][cur_i], M_m[5][cur_i]
            if m3_i is None or m5_i is None or M_m[5][cur_i - 1] is None:
                continue
            if side * (cm - entry_p) > 2.0 * tick_size:
                seen_profitable_close = True
            if swing_alive:
                if phase == 0:
                    if (side == 1 and hm > h1_p) or (side == -1 and lm < h1_p):
                        h1_p = hm if side == 1 else lm
                    if seen_profitable_close and (side * (cm - m5_i) < 0.0) and (side * (h1_p - entry_p) > 0.0):
                        phase = 1
                        l1_p = lm if side == 1 else hm
                elif phase == 1:
                    if (side == 1 and lm < l1_p) or (side == -1 and hm > l1_p):
                        l1_p = lm if side == 1 else hm
                    if side * (cm - m5_i) > 0.0:
                        if side * (cm - h1_p) > 0.0:
                            h1_p = hm if side == 1 else lm
                            phase = 0
                        else:
                            phase = 2
                            w2_peak = hm if side == 1 else lm
                else:
                    if (side == 1 and hm > w2_peak) or (side == -1 and lm < w2_peak):
                        w2_peak = hm if side == 1 else lm
                    if side * (cm - h1_p) > 0.0:
                        h1_p = w2_peak
                        phase = 0
                    elif (side * (cm - m5_i) < 0.0 and side * (m3_i - m5_i) < 0.0) or (side == 1 and lm < l1_p) or (side == -1 and hm > l1_p):
                        swing_pending_exit = True
                        cand_be = (entry_p - 2.0 * tick_size) if side == -1 else (entry_p + 2.0 * tick_size)
                        core_sl = min(core_sl, cand_be) if side == -1 else max(core_sl, cand_be)
            else:
                if (not swing_pending_exit) and rolls_done < 2 and cur_i < t_end - 1:
                    if side * (cm - h1_p) > 0.0 and side * (cm - m5_i) > 0.0 and side * (m5_i - M_m[5][cur_i - 1]) > 0.0:
                        lo_s = max(entry_idx, cur_i - 2)
                        pending_swing_sl = (min(L_m[lo_s : cur_i + 1]) - tick_size) if side == 1 else (max(H_m[lo_s : cur_i + 1]) + tick_size)
                        swing_pending_entry = True
            if swing_alive and rolls_done == 0:
                swing_sl = min(swing_sl, core_sl) if side == -1 else max(swing_sl, core_sl)

        total_swing_r = realized_swing_r + (0.5 * (side * (final_exit_p - swing_entry_p) / risk_points) if swing_alive else 0.0)
        gross_r = 0.5 * (side * (final_exit_p - entry_p) / risk_points) + total_swing_r
        cost_mult = 1.0 + 0.5 * rolls_done
        net_2t_r = gross_r - cost_mult * friction_r_2t
        return {
            "exit_idx": final_exit_idx,
            "bars_held": final_exit_idx - entry_idx,
            "gross_r": float(gross_r),
            "net_2t_r": float(net_2t_r),
            "exit_reason": exit_reason,
        }

    use_half_scale = scheme_code == "X-0"
    sl_p = init_sl_p
    leg2_sl_p = init_sl_p
    leg1_closed = False
    leg1_exit_p = entry_p
    best_fav = 0.0
    pending_close_reason: Optional[str] = None
    final_exit_p = float(C_m[t_end])
    final_exit_idx = t_end
    exit_reason = "boundary_closeout"

    atr_entry_fallback = 1.0
    if atr_eff_arr is not None and entry_idx < len(atr_eff_arr):
        av0 = float(atr_eff_arr[entry_idx])
        if math.isfinite(av0) and av0 > 0.0:
            atr_entry_fallback = av0

    for cur_i in range(entry_idx + 1, t_end + 1):
        om, hm, lm, cm = float(O_m[cur_i]), float(H_m[cur_i]), float(L_m[cur_i]), float(C_m[cur_i])

        # Execute pending close-triggered exit from previous bar strictly at current bar Open (Section 2.3)
        if pending_close_reason is not None:
            final_exit_p = om
            final_exit_idx = cur_i
            if use_half_scale and not leg1_closed:
                leg1_exit_p = om
            exit_reason = pending_close_reason
            break

        active_sl = leg2_sl_p if (use_half_scale and leg1_closed) else sl_p

        # 1. Gap-open beyond active stop
        if (side == -1 and om >= active_sl) or (side == 1 and om <= active_sl):
            final_exit_p = om
            final_exit_idx = cur_i
            if use_half_scale and not leg1_closed:
                leg1_closed = True
                leg1_exit_p = om
            exit_reason = "sl_gap"
            break

        # 2. Intrabar Adverse-Stop-First
        if (side == -1 and hm >= active_sl) or (side == 1 and lm <= active_sl):
            final_exit_p = active_sl
            final_exit_idx = cur_i
            if use_half_scale and not leg1_closed:
                leg1_closed = True
                leg1_exit_p = active_sl
            exit_reason = "sl_normal"
            break

        # 3. Survived untouched -> update MFE
        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav
        bars_held = cur_i - entry_idx

        if scheme_code == "X-0":
            # Leg 1 limit scale-out at +2.0R (safe since bar did not touch active_sl)
            if not leg1_closed and best_fav >= 2.0 * risk_points:
                leg1_closed = True
                leg1_exit_p = (entry_p - 2.0 * risk_points) if side == -1 else (entry_p + 2.0 * risk_points)

            # Close-triggered Leg 2 MA20 cross after >= 3R -> execute at next bar Open
            m20_c = M_m[20][cur_i]
            m5_c = M_m[5][cur_i]
            brk_ma20 = False
            if m20_c is not None and m5_c is not None:
                brk_ma20 = (
                    (cm > m20_c and m5_c > m20_c) if side == -1 else (cm < m20_c and m5_c < m20_c)
                )
            if leg1_closed and best_fav >= 3.0 * risk_points and brk_ma20:
                if cur_i < t_end:
                    pending_close_reason = "leg2_ma20_cross"
                    continue
                final_exit_p, final_exit_idx, exit_reason = cm, cur_i, "boundary_closeout"
                break

            # Next-bar trailing stop update (strictly effective starting cur_i + 1; NO same-bar retrace!)
            if best_fav >= 4.0 * risk_points:
                t2 = (entry_p - 0.55 * best_fav) if side == -1 else (entry_p + 0.55 * best_fav)
                leg2_sl_p = min(leg2_sl_p, t2) if side == -1 else max(leg2_sl_p, t2)
            elif best_fav >= 2.0 * risk_points:
                b2 = (entry_p - 0.3 * risk_points) if side == -1 else (entry_p + 0.3 * risk_points)
                leg2_sl_p = min(leg2_sl_p, b2) if side == -1 else max(leg2_sl_p, b2)

            if (not leg1_closed) and bars_held >= 48:
                if cur_i < t_end:
                    pending_close_reason = "stagnant_no2r_48"
                    continue
                final_exit_p, final_exit_idx, exit_reason = cm, cur_i, "boundary_closeout"
                leg1_exit_p = cm
                break

        else:
            # X-CH3 / X-CH3_StepBE / X-CH3_StepBE_Char1X1d / X-CH3_Wait3R
            if best_fav < 2.0 * risk_points and bars_held >= 48:
                if cur_i < t_end:
                    pending_close_reason = "stagnant_no2r_48"
                    continue
                final_exit_p, final_exit_idx, exit_reason = cm, cur_i, "boundary_closeout"
                break

            if scheme_code == "X-CH3_StepBE_Char1X1d":
                is_term = bool(wob_mask[cur_i]) if (wob_mask is not None and cur_i < len(wob_mask)) else False
                if (1.5 * risk_points <= best_fav < 3.0 * risk_points) and bars_held >= 3 and is_term:
                    adv2 = (min(lm, float(L_m[cur_i - 1])) - tick_size) if side == 1 else (max(hm, float(H_m[cur_i - 1])) + tick_size)
                    sl_p = min(sl_p, adv2) if side == -1 else max(sl_p, adv2)

            if scheme_code in ("X-CH3_StepBE", "X-CH3_StepBE_Char1X1d"):
                if best_fav >= 2.0 * risk_points:
                    be_offset = max(0.15 * risk_points, 2.0 * tick_size)
                    cand_be = (entry_p - be_offset) if side == -1 else (entry_p + be_offset)
                    sl_p = min(sl_p, cand_be) if side == -1 else max(sl_p, cand_be)
                elif best_fav >= 1.4 * risk_points:
                    cand_half = (entry_p + 0.35 * risk_points) if side == -1 else (entry_p - 0.35 * risk_points)
                    sl_p = min(sl_p, cand_half) if side == -1 else max(sl_p, cand_half)

            if scheme_code == "X-CH3_Wait3R" and atr_eff_arr is not None and cur_i < len(atr_eff_arr):
                av = float(atr_eff_arr[cur_i])
                at_cur = av if (math.isfinite(av) and av > 0.0) else atr_entry_fallback
            else:
                at_cur = A_m[cur_i]

            if best_fav >= 3.0 * risk_points and at_cur is not None and at_cur > 0:
                best_p = (entry_p - best_fav) if side == -1 else (entry_p + best_fav)
                cand_sl = (best_p + 3.0 * float(at_cur)) if side == -1 else (best_p - 3.0 * float(at_cur))
                sl_p = min(sl_p, cand_sl) if side == -1 else max(sl_p, cand_sl)

        if cur_i == t_end:
            final_exit_p = cm
            final_exit_idx = cur_i
            if use_half_scale and not leg1_closed:
                leg1_exit_p = cm
            exit_reason = "boundary_closeout"

    if use_half_scale:
        r1 = (side * (leg1_exit_p - entry_p)) / risk_points
        r2 = (side * (final_exit_p - entry_p)) / risk_points
        gross_r = 0.5 * r1 + 0.5 * r2
    else:
        gross_r = (side * (final_exit_p - entry_p)) / risk_points
    net_2t_r = gross_r - friction_r_2t

    # Note: keep 1.0R base unit economics (do NOT distort per-trade R scale by tier weight in C2/labels)
    _ = tier_weight
    return {
        "exit_idx": final_exit_idx,
        "bars_held": final_exit_idx - entry_idx,
        "gross_r": float(gross_r),
        "net_2t_r": float(net_2t_r),
        "exit_reason": exit_reason,
    }


def adapt_reserve_exit_s23(
    raw_res: Dict[str, Any],
    o_arr: np.ndarray,
    c_arr: np.ndarray,
    entry_idx: int,
    t_end: int,
    side: int,
    entry_p: float,
    risk_points: float,
    tick_size: float,
) -> Dict[str, Any]:
    """Enforce Section 2.3 next-bar Open execution on close-triggered exits & boundary_closeout at T_end.

    Note: All frozen quant_lib/exits/* simulators already execute sl_gap first, sl_normal second
    (Adverse-Stop-First), and update trailing stops strictly after bar survival (effective tau+1).
    """
    reason = str(raw_res.get("exit_reason") or "end_horizon")
    x_idx = int(raw_res.get("exit_idx", t_end))
    x_idx = min(max(entry_idx + 1, x_idx), t_end)
    friction_r_2t = (2.0 * tick_size) / risk_points

    if reason in ("sl_gap", "sl_normal"):
        # Recompute exact gross_r using exit_price if present, else raw ret_r
        if raw_res.get("exit_price") is not None:
            xp = float(raw_res["exit_price"])
            gross_r = (side * (xp - entry_p)) / risk_points
        else:
            gross_r = float(raw_res.get("ret_r", raw_res.get("gross_r", 0.0)))
        net_2t_r = gross_r - friction_r_2t
        return {
            "exit_idx": x_idx,
            "bars_held": x_idx - entry_idx,
            "gross_r": float(gross_r),
            "net_2t_r": float(net_2t_r),
            "exit_reason": reason,
        }

    if reason in ("end_horizon", "open_live_tail", "time"):
        xp = float(c_arr[t_end])
        gross_r = (side * (xp - entry_p)) / risk_points
        return {
            "exit_idx": t_end,
            "bars_held": t_end - entry_idx,
            "gross_r": float(gross_r),
            "net_2t_r": float(gross_r - friction_r_2t),
            "exit_reason": "boundary_closeout",
        }

    # Close-triggered profit-take / invalidation exit -> execute at next bar Open O[x_idx + 1] (Section 2.3)
    if x_idx < t_end:
        nx = x_idx + 1
        xp = float(o_arr[nx])
        gross_r = (side * (xp - entry_p)) / risk_points
        return {
            "exit_idx": nx,
            "bars_held": nx - entry_idx,
            "gross_r": float(gross_r),
            "net_2t_r": float(gross_r - friction_r_2t),
            "exit_reason": f"{reason}_next_open",
        }
    xp = float(c_arr[t_end])
    gross_r = (side * (xp - entry_p)) / risk_points
    return {
        "exit_idx": t_end,
        "bars_held": t_end - entry_idx,
        "gross_r": float(gross_r),
        "net_2t_r": float(gross_r - friction_r_2t),
        "exit_reason": "boundary_closeout",
    }


# ---------------------------------------------------------------------------
# Section 2.5 Exact O(N log N) Connected Components for wave_cluster_id
# ---------------------------------------------------------------------------


def assign_wave_clusters_exact(
    sector_ids: Sequence[str],
    sides: np.ndarray,
    entry_ts: np.ndarray,
    exit_ts: np.ndarray,
    entry_d_idx: np.ndarray,
) -> Tuple[np.ndarray, int]:
    """Exact Section 2.5 connected components in O(N log N) time.

    Two trades u, v in the same (sector_id, side) are connected iff:
      1) max(entry_ts[u], entry_ts[v]) <= min(exit_ts[u], exit_ts[v])  (holding window overlap)
      OR
      2) |entry_d_idx[u] - entry_d_idx[v]| <= 3                        (entry trading day proximity)
    """
    n = len(sector_ids)
    if n == 0:
        return np.empty(0, dtype=np.int64), 0

    cluster_ids = np.full(n, -1, dtype=np.int64)
    groups: Dict[Tuple[str, int], List[int]] = {}
    for i in range(n):
        groups.setdefault((str(sector_ids[i]), int(sides[i])), []).append(i)

    next_cid = 0
    for _key, idxs in sorted(groups.items()):
        m = len(idxs)
        if m == 1:
            cluster_ids[idxs[0]] = next_cid
            next_cid += 1
            continue

        parent = list(range(m))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                if ra < rb:
                    parent[rb] = ra
                else:
                    parent[ra] = rb

        # Pass 1: Holding window overlap via entry_ts-sorted sweep-line
        order_ts = sorted(range(m), key=lambda k: (int(entry_ts[idxs[k]]), int(exit_ts[idxs[k]])))
        max_exit = int(exit_ts[idxs[order_ts[0]]])
        max_exit_node = order_ts[0]
        for pos in range(1, m):
            cur = order_ts[pos]
            e_cur = int(entry_ts[idxs[cur]])
            x_cur = int(exit_ts[idxs[cur]])
            if e_cur <= max_exit:
                union(cur, max_exit_node)
            if x_cur > max_exit:
                max_exit = x_cur
                max_exit_node = cur

        # Pass 2: Entry trading-day proximity |d_u - d_v| <= 3 via entry_d_idx-sorted sweep
        order_d = sorted(range(m), key=lambda k: int(entry_d_idx[idxs[k]]))
        for pos in range(1, m):
            prev = order_d[pos - 1]
            cur = order_d[pos]
            if int(entry_d_idx[idxs[cur]]) - int(entry_d_idx[idxs[prev]]) <= 3:
                union(prev, cur)

        root_to_cid: Dict[int, int] = {}
        for k in range(m):
            r = find(k)
            cid = root_to_cid.get(r)
            if cid is None:
                cid = next_cid
                root_to_cid[r] = cid
                next_cid += 1
            cluster_ids[idxs[k]] = cid

    return cluster_ids, next_cid


# ---------------------------------------------------------------------------
# Section 3.3 Table C4: Run48 Exact 1-Continuous-Gate Near-Miss Scanner
# ---------------------------------------------------------------------------


def _turn_sync_second_best_depth(
    M_micro: Dict[int, List[Optional[float]]], idx_m: int, side: int
) -> Tuple[bool, float]:
    """Check if MA3/5/10/20 satisfy turn_sync direction/resonance and return 2nd-best synced bend depth."""
    m3_now, m3_prev = M_micro[3][idx_m], M_micro[3][idx_m - 1]
    m5_now, m5_prev = M_micro[5][idx_m], M_micro[5][idx_m - 1]
    if m3_now is None or m3_prev is None or m5_now is None or m5_prev is None:
        return False, -1.0
    if not (side * (m3_now - m3_prev) > 0.0 and side * (m5_now - m5_prev) >= 0.0):
        return False, -1.0

    bends: List[Tuple[int, float]] = []
    for p in (3, 5, 10, 20):
        b = core_feat.true_local_bend(M_micro[p], idx_m, side, lookback=core_feat.RESONANCE_LOOKBACK)
        if b is not None:
            bends.append(b)
    if len(bends) < 2:
        return False, -1.0

    best_pair_min = -1.0
    for i in range(len(bends)):
        for j in range(i + 1, len(bends)):
            if abs(bends[i][0] - bends[j][0]) <= core_feat.RESONANCE_SYNC:
                d_min = min(bends[i][1], bends[j][1])
                if d_min > best_pair_min:
                    best_pair_min = d_min
    return (best_pair_min >= 0.0), best_pair_min


def scan_run48_nearmiss_for_pair(
    prep_macro: Dict[str, Any],
    prep_micro: Dict[str, Any],
    ds_macro: List[Dict[str, Any]],
    ds_micro: List[Dict[str, Any]],
    map_macro_to_micro: Dict[int, List[int]],
    macro_tf: str,
    micro_tf: str,
    tick_size: float,
    passed_bars_by_side: Dict[int, set[int]],
) -> List[Dict[str, Any]]:
    """Scan Run48_Base (L0_Base + F2_anti_chop) 1-continuous-gate near-misses with margin in [-0.25, 0)
    and > 3-bar refractory distance from real passed Run48_D3_All signals.
    """
    n_macro = prep_macro["n"]
    M_macro, A_macro = prep_macro["M"], prep_macro["A"]
    M_micro, A_micro = prep_micro["M"], prep_micro["A"]
    O_micro, H_micro, L_micro, C_micro = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    valid_micro = prep_micro["valid"]
    tick_f = float(tick_size)

    out: List[Dict[str, Any]] = []
    last_nm_idx = -999

    for T in range(65, n_macro - 1):
        at_M = A_macro[T]
        if at_M is None or at_M <= 0:
            continue
        if any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            continue
        if any(M_macro[p][T - 5] is None for p in (10, 20, 35, 60)):
            continue

        m5_M, m10_M, m20_M, m35_M, m60_M = (
            M_macro[5][T], M_macro[10][T], M_macro[20][T], M_macro[35][T], M_macro[60][T]
        )
        # Hard structural direction & MA order gates MUST pass
        is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
        is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
        if not (is_short_env or is_long_env):
            continue
        side = -1 if is_short_env else 1

        std_f2_order = (m20_M > m35_M > m60_M) if side == 1 else (m20_M < m35_M < m60_M)
        if not std_f2_order:
            continue

        # Discrete chop count <= 1 MUST pass
        cross_cnt = 0
        for k in range(max(1, T - 14), T + 1):
            d_curr = M_macro[10][k] - M_macro[20][k]
            d_prev = M_macro[10][k - 1] - M_macro[20][k - 1]
            if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                cross_cnt += 1
        if cross_cnt > 1:
            continue

        # Non-counter-river MUST pass
        rv_info = core_feat.compute_macro_river_state(prep_macro, T, side)
        if rv_info["river_state"] == "counter_river_headwind":
            continue

        # Evaluate macro continuous gates
        slope_m20 = side * (m20_M - M_macro[20][T - 2]) / at_M
        prev_slope_m20 = side * (M_macro[20][T - 2] - M_macro[20][T - 4]) / at_M
        curv_m20 = slope_m20 - prev_slope_m20
        fan_spread = abs(m20_M - m60_M) / at_M
        slope_m60_5 = side * (m60_M - M_macro[60][T - 5]) / at_M
        d5_rec = side * (m20_M - M_macro[20][T - 5]) / at_M if (T >= 10 and M_macro[20][T - 5] is not None) else slope_m20
        d5_pri = side * (M_macro[20][T - 5] - M_macro[20][T - 10]) / at_M if (T >= 10 and M_macro[20][T - 10] is not None) else slope_m20
        trend_accel = abs(d5_rec - d5_pri)

        macro_fails: List[Tuple[str, float]] = []
        if slope_m20 <= 0.05:
            macro_fails.append(("macro_slope_m20", slope_m20 - 0.05))
        if curv_m20 < -0.15:
            macro_fails.append(("macro_curv_m20", curv_m20 - (-0.15)))
        if fan_spread < 0.45:
            macro_fails.append(("macro_fan_spread_lo", fan_spread - 0.45))
        if fan_spread > 3.50:
            macro_fails.append(("macro_fan_spread_hi", (3.50 - fan_spread) / 3.50))
        if slope_m60_5 < -0.05:
            macro_fails.append(("macro_slope_m60_5", slope_m60_5 - (-0.05)))
        if trend_accel > 1.20:
            macro_fails.append(("macro_trend_accel_hi", (1.20 - trend_accel) / 1.20))

        # Prune immediately if >1 macro gate failed or the single failed gate is outside [-0.25, 0)
        if len(macro_fails) > 1:
            continue
        if len(macro_fails) == 1 and not (-0.25 <= macro_fails[0][1] < 0.0):
            continue

        bars_m_inside = map_macro_to_micro.get(T + 1, [])
        if not bars_m_inside:
            continue
        passed_set = passed_bars_by_side.get(side, set())

        for idx_m in bars_m_inside:
            if idx_m - last_nm_idx < 6 or not valid_micro[idx_m] or idx_m < 35:
                continue
            # Refractory > 3 bars from any real passed Run48_D3_All signal on same (sym, cid, tf, side)
            if any((idx_m + dt_b) in passed_set for dt_b in range(-3, 4)):
                continue
            at_m = A_micro[idx_m]
            if at_m is None or at_m <= 0 or any(M_micro[p][idx_m] is None for p in (3, 5, 10, 20, 35)):
                continue
            om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
            if hm - lm <= 0:
                continue

            # Hard structural micro gates MUST pass: touch bounded + trend candle + close beyond MA5
            if not core_feat.check_touch_ma_bounded(hm, lm, cm, m5_M, m10_M, m20_M, m35_M, at_M, side):
                continue
            m3_m, m5_m, m10_m, m20_m = M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m], M_micro[20][idx_m]
            if side == -1:
                if not (cm < om and cm < m5_m):
                    continue
            else:
                if not (cm > om and cm > m5_m):
                    continue

            has_sync_shape, depth2 = _turn_sync_second_best_depth(M_micro, idx_m, side)
            if not has_sync_shape:
                continue

            dist_m20 = core_feat.signed_dist_ma(cm, m20_m, at_m, side)
            dist_m10 = core_feat.signed_dist_ma(cm, m10_m, at_m, side)
            conv_3510 = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) / at_m

            all_fails = list(macro_fails)
            if depth2 < 0.25:
                all_fails.append(("micro_turn_sync_depth", (depth2 - 0.25) / 0.25))
            if conv_3510 > 0.80:
                all_fails.append(("micro_converged_3510", (0.80 - conv_3510) / 0.80))
            if dist_m20 < -0.30:
                all_fails.append(("micro_dist_m20_lo", dist_m20 - (-0.30)))
            if dist_m20 > 1.20:
                all_fails.append(("micro_dist_m20_hi", (1.20 - dist_m20) / 1.20))
            if dist_m10 > 1.00:
                all_fails.append(("micro_dist_m10_hi", (1.00 - dist_m10) / 1.00))

            if len(all_fails) != 1:
                continue
            fg_name, fg_margin = all_fails[0]
            if not (-0.25 <= fg_margin < 0.0):
                continue

            prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]
            entry_p = cm
            raw_sl = (max(hm, prev_hm) + tick_f) if side == -1 else (min(lm, prev_lm) - tick_f)
            risk = max(abs(entry_p - raw_sl), 0.5 * at_m)
            eff_sl = (entry_p + risk) if side == -1 else (entry_p - risk)

            out.append({
                "side": side,
                "entry_idx": idx_m,
                "entry_p": entry_p,
                "sl_p": eff_sl,
                "risk": risk,
                "failed_gate_name": fg_name,
                "gate_margin": float(fg_margin),
                "pair": f"{macro_tf}->{micro_tf}",
                "macro_tf": macro_tf,
                "micro_tf": micro_tf,
            })
            last_nm_idx = idx_m
            break

    return out
