"""Build EV21 bar-by-bar FILL_BRIDGE_G0 episode & hold-value panels (1t primary + 2t stress)
from frozen X20 episodes (`0c8cc0ca4b0e...`) + whitelisted D10 < 1704067200 60m & causal 5m parquets.

Runs under `./.venv/bin/python3 -B` with `OMP_NUM_THREADS=1`.
Installs `core_v2.guards.install_runtime_audit_hook` strictly BEFORE importing `numpy`/`pandas`/`pyarrow`.
ZERO `2020..2023` outcomes are summarized, printed, or disclosed before BOTH Dual P1 suites pass.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
import json
import math
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import (  # noqa: E402
    CutoffViolationError,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    D_CUTOFF_UTC_EXCLUSIVE,
    SHANGHAI_UTC_OFFSET_SEC,
    install_runtime_audit_hook,
    validate_columns_dual_lock,
    validate_input_path,
    validate_symbol_d10,
)
import ev21_core as ec  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)

B_AGE_END_COLS: Tuple[str, ...] = (
    "age_frac",
    "age_log",
    "entry_q_log_atr14_atr60",
    "entry_g_gap",
    "entry_stop_dist_over_a0",
    "term_ret_1",
    "term_body_s",
    "term_range",
    "term_clv_s",
    "term_vol_ratio",
)
IN_TRADE_STATE_COLS: Tuple[str, ...] = (
    "in_disp_entry",
    "in_peak_close",
    "in_pullback_peak",
    "in_mfe_ratio_stop",
    "in_be_armed",
    "in_push_dur",
    "in_pullback_dur",
    "in_consec_adv",
)
EV10_PATH_COLS: Tuple[str, ...] = tuple(
    "ev10_seg%d_%s" % (k, q) for k in range(ec.EV10_N_SEG) for q in ("disp", "range", "path")
) + ("ev10_mask_missing",)

B_NO_EV10_COLS: Tuple[str, ...] = B_AGE_END_COLS + IN_TRADE_STATE_COLS
C_EV21_COLS: Tuple[str, ...] = B_NO_EV10_COLS + EV10_PATH_COLS


def _rss_mib() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return (float(ru) if sys.platform == "darwin" else float(ru) * 1024.0) / (1024.0 * 1024.0)


def _to_sec(dt_raw: Any, np_mod: Any) -> Any:
    v = int(dt_raw[0])
    if abs(v) >= 10**15:
        return dt_raw // 1_000_000_000
    if abs(v) >= 10**12:
        return dt_raw // 1_000_000
    if abs(v) >= 10**10:
        return dt_raw // 1_000
    return dt_raw


def _read_d10_parquet(rel_path: str, symbol: str, wl: set, pq: Any, pd: Any) -> Any:
    validate_symbol_d10(symbol)
    abs_path, norm_rel = validate_input_path(rel_path, wl, REPO_ROOT)
    req = ["datetime", "open", "high", "low", "close"]
    with abs_path.open("rb") as fh:
        pf = pq.ParquetFile(fh)
        schema_names = list(pf.schema_arrow.names)
        proj = validate_columns_dual_lock(req, schema_columns=schema_names)
        if int(pf.metadata.num_rows) == 0 or pf.metadata.num_row_groups == 0:
            return pd.DataFrame(columns=proj)
        ci = schema_names.index("datetime")
        st = pf.metadata.row_group(0).column(ci).statistics
        mv = int(st.min) if (st is not None and st.has_min_max) else 0
        div = (
            1_000_000_000 if abs(mv) >= 10**15
            else (1_000_000 if abs(mv) >= 10**12 else (1_000 if abs(mv) >= 10**10 else 1))
        )
        cut_raw = int(D_CUTOFF_UTC_EXCLUSIVE) * int(div)
        fh.seek(0)
        table = pq.read_table(fh, columns=proj, filters=[("datetime", "<", cut_raw)])
    df = table.to_pandas()
    if not df.empty and int(df["datetime"].max()) >= cut_raw:
        raise CutoffViolationError("Pushdown cutoff breach: " + norm_rel)
    return df


def _compute_causal_atr14_pure(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
) -> List[Optional[float]]:
    """Byte-identical EV03 `engine.py` L52-84 causal 14-bar ATR."""
    n = len(closes)
    out: List[Optional[float]] = [None] * n
    if n < 15:
        return out
    trs: List[Optional[float]] = [None] * n
    for i in range(1, n):
        hi, lo, pc = float(highs[i]), float(lows[i]), float(closes[i - 1])
        if hi == hi and lo == lo and pc == pc and hi > 0.0 and lo > 0.0 and pc > 0.0:
            trs[i] = max(hi - lo, abs(hi - pc), abs(lo - pc))
    win_sum = 0.0
    bad_cnt = 0
    for i in range(1, n):
        v = trs[i]
        if v is None:
            bad_cnt += 1
        else:
            win_sum += v
        if i > 14:
            old = trs[i - 14]
            if old is None:
                bad_cnt -= 1
            else:
                win_sum -= old
        if i >= 14 and bad_cnt == 0 and win_sum > 0.0:
            out[i] = win_sum / 14.0
    return out


def _quantize_stop_dist_ev03(raw_dist: float, tick: Decimal, min_ticks: int = 2) -> Decimal:
    """Byte-identical EV03 `costs.py` L301-307 (`to_integral_value()`)."""
    d_raw = Decimal(str(round(max(0.0, float(raw_dist)), 10)))
    n_ticks = int((d_raw / tick).to_integral_value())
    if n_ticks < min_ticks:
        n_ticks = min_ticks
    return Decimal(n_ticks) * tick


def _aggregate_to_60m(df_sub: Any, sub_minutes: int, np_mod: Any, pd: Any) -> Dict[str, Any]:
    """Byte-identical EV03 / U20 / Pkg03 60m session-bar aggregation."""
    bars_per_bucket = 60 // int(sub_minutes)
    sub_sec = int(sub_minutes) * 60
    work = df_sub.sort_values("datetime").reset_index(drop=True)
    o_r = work["open"].to_numpy(dtype=np_mod.float64)
    h_r = work["high"].to_numpy(dtype=np_mod.float64)
    l_r = work["low"].to_numpy(dtype=np_mod.float64)
    c_r = work["close"].to_numpy(dtype=np_mod.float64)
    fin = np_mod.isfinite(o_r) & np_mod.isfinite(h_r) & np_mod.isfinite(l_r) & np_mod.isfinite(c_r) & (o_r > 0) & (h_r > 0) & (l_r > 0) & (c_r > 0)
    work = work.loc[fin].drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    sec = _to_sec(work["datetime"].to_numpy(dtype=np_mod.int64), np_mod)
    bj_sec = sec + SHANGHAI_UTC_OFFSET_SEC
    bj_mod_min = (bj_sec % 86400) // 60
    diff_sec = np_mod.diff(sec, prepend=sec[0])
    prev_mod_min = np_mod.roll(bj_mod_min, 1)
    prev_mod_min[0] = bj_mod_min[0]
    is_new_day = (diff_sec >= 14400) & (prev_mod_min >= 480) & (prev_mod_min <= 960)
    is_new_day[0] = False
    session_ids = np_mod.cumsum(is_new_day.astype(np_mod.int64))
    _, counts = np_mod.unique(session_ids, return_counts=True)
    day_starts = np_mod.zeros(len(session_ids), dtype=np_mod.int64)
    if len(counts) > 1:
        cum = np_mod.cumsum(counts[:-1])
        day_starts[cum] = cum
    day_offsets = np_mod.maximum.accumulate(day_starts)
    intra_idx = np_mod.arange(len(session_ids), dtype=np_mod.int64) - day_offsets
    group_key = session_ids * 100000 + (intra_idx // bars_per_bucket)
    agg = (
        work.assign(_g=group_key, _sec=sec)
        .groupby("_g", sort=True)
        .agg(
            first_sec=("_sec", "first"),
            last_sec=("_sec", "last"),
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
        )
        .reset_index(drop=True)
    )
    open_ts = (agg["first_sec"].to_numpy(dtype=np_mod.int64) + SHANGHAI_UTC_OFFSET_SEC)
    close_ts = (agg["last_sec"].to_numpy(dtype=np_mod.int64) + sub_sec + SHANGHAI_UTC_OFFSET_SEC)
    keep = close_ts < D_CUTOFF_SHANGHAI_EXCLUSIVE
    o = agg["open"].to_numpy(dtype=np_mod.float64)[keep]
    h = agg["high"].to_numpy(dtype=np_mod.float64)[keep]
    l = agg["low"].to_numpy(dtype=np_mod.float64)[keep]
    c = agg["close"].to_numpy(dtype=np_mod.float64)[keep]
    ots = open_ts[keep]
    cts = close_ts[keep]
    return {"open_ts": ots, "close_ts": cts, "open": o, "high": h, "low": l, "close": c}


def _rolling_atr(o: Any, h: Any, l: Any, c: Any, period: int, np_mod: Any) -> Any:
    n = len(c)
    out = np_mod.full(n, np_mod.nan, dtype=np_mod.float64)
    if n <= period:
        return out
    ok = (
        np_mod.isfinite(o) & np_mod.isfinite(h) & np_mod.isfinite(l) & np_mod.isfinite(c)
        & (o > 0) & (h > 0) & (l > 0) & (c > 0) & (h >= l)
    )
    tr = np_mod.full(n, np_mod.nan, dtype=np_mod.float64)
    vp = ok[1:] & ok[:-1]
    pc_ = c[:-1]
    tr_raw = np_mod.maximum(h[1:] - l[1:], np_mod.maximum(np_mod.abs(h[1:] - pc_), np_mod.abs(l[1:] - pc_)))
    tr[1:] = np_mod.where(vp, tr_raw, np_mod.nan)
    bad = (~np_mod.isfinite(tr)).astype(np_mod.int64)
    trc = np_mod.where(np_mod.isfinite(tr), tr, 0.0)
    cs_tr = np_mod.cumsum(trc)
    cs_bad = np_mod.cumsum(bad)
    idx = np_mod.arange(period, n)
    w_sum = cs_tr[idx] - cs_tr[idx - period]
    w_bad = cs_bad[idx] - cs_bad[idx - period]
    val = w_sum / float(period)
    good = (w_bad == 0) & np_mod.isfinite(val) & (val > 0.0)
    out[idx] = np_mod.where(good, val, np_mod.nan)
    return out


def _build_sub5m(df_sub: Any, sub_minutes: int, np_mod: Any) -> Optional[Dict[str, Any]]:
    if df_sub is None or df_sub.empty:
        return None
    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    sec = _to_sec(work["datetime"].to_numpy(dtype=np_mod.int64), np_mod)
    o_ts = sec + SHANGHAI_UTC_OFFSET_SEC
    c_ts = o_ts + int(sub_minutes) * 60
    keep = c_ts < D_CUTOFF_SHANGHAI_EXCLUSIVE
    if not bool(keep.any()):
        return None
    return {
        "open_ts": o_ts[keep].astype(np_mod.int64),
        "close_ts": c_ts[keep].astype(np_mod.int64),
        "open": work["open"].to_numpy(dtype=np_mod.float64)[keep],
        "high": work["high"].to_numpy(dtype=np_mod.float64)[keep],
        "low": work["low"].to_numpy(dtype=np_mod.float64)[keep],
        "close": work["close"].to_numpy(dtype=np_mod.float64)[keep],
    }


def _slice_5m(sub_5m: Optional[Dict[str, Any]], bar_open_ts: int, bar_close_ts: int) -> List[Dict[str, Any]]:
    if sub_5m is None:
        return []
    s_o = sub_5m["open_ts"]
    s_c = sub_5m["close_ts"]
    n = len(s_o)
    lo, hi = 0, n
    while lo < hi:
        mid = (lo + hi) // 2
        if int(s_o[mid]) < int(bar_open_ts):
            lo = mid + 1
        else:
            hi = mid
    out: List[Dict[str, Any]] = []
    idx = lo
    while idx < n and int(s_o[idx]) < int(bar_close_ts):
        if int(s_c[idx]) <= int(bar_close_ts) + 300:
            out.append({
                "open_ts": int(s_o[idx]),
                "close_ts": int(s_c[idx]),
                "open": float(sub_5m["open"][idx]),
                "high": float(sub_5m["high"][idx]),
                "low": float(sub_5m["low"][idx]),
                "close": float(sub_5m["close"][idx]),
            })
        idx += 1
    return out


def _walk_5m_dual_touch(
    sub_bars: Sequence[Dict[str, Any]],
    side: int,
    active_sl: Decimal,
    tp_px: Decimal,
    tick: Decimal,
) -> Tuple[Decimal, str, Optional[int]]:
    if not sub_bars:
        return active_sl, "sl_dual_touch_missing_5m_conservative", None
    for sb in sub_bars:
        so = ec.quantize_price_to_tick(sb["open"], tick)
        sh = ec.quantize_price_to_tick(sb["high"], tick)
        sl_v = ec.quantize_price_to_tick(sb["low"], tick)
        if (side == 1 and so <= active_sl) or (side == -1 and so >= active_sl):
            return so, "sl_gap_5m_resolved", int(sb["close_ts"])
        if (side == 1 and so >= tp_px) or (side == -1 and so <= tp_px):
            return so, "tp_gap_5m_resolved", int(sb["close_ts"])
        hit_sl = (side == 1 and sl_v <= active_sl) or (side == -1 and sh >= active_sl)
        hit_tp = (side == 1 and sh >= tp_px) or (side == -1 and sl_v <= tp_px)
        if hit_sl and not hit_tp:
            return active_sl, "sl_5m_resolved", int(sb["close_ts"])
        if hit_tp and not hit_sl:
            return tp_px, "tp_5m_resolved", int(sb["close_ts"])
        if hit_sl and hit_tp:
            return active_sl, "sl_dual_touch_5m_ambig_conservative", int(sb["close_ts"])
    return active_sl, "sl_dual_touch_missing_5m_conservative", None


def _date_to_end_excl_ts(date_str: str) -> int:
    # EV03 dom_end_date is inclusive YYYY-MM-DD -> next calendar day 00:00:00 Shanghai epoch
    y, m, d = [int(x) for x in str(date_str).split("-")]
    t = dt.datetime(y, m, d, 0, 0, 0, tzinfo=dt.timezone.utc) + dt.timedelta(days=1)
    return int(t.timestamp())


def _simulate_passive_path(
    *,
    series: Dict[str, Any],
    sub_5m: Optional[Dict[str, Any]],
    cost_spec: ec.D10CostSpec,
    side: int,
    bar_idx: int,
    entry_idx: int,
    last_dom_idx: int,
    max_hold_bars: int,
    entry_px: Decimal,
    init_sl: Decimal,
    tp_px: Decimal,
    be_trigger_px: Decimal,
    be_sl_px: Decimal,
    lots: int,
    a32_early_be_mode: bool = False,
    fixed_exit_after_bar_j: Optional[int] = None,
) -> Dict[str, Any]:
    """Exact EV03 FILL_BRIDGE_G0 passive/rule bar-by-bar simulation up to `max_hold_bars` after `t0`
    (or `entry_idx + 48` for natural H48). Also tracks bar-by-bar in-position status and BE arming."""
    tick = cost_spec.tick
    max_k = min(bar_idx + max_hold_bars, last_dom_idx) if max_hold_bars <= 32 else min(entry_idx + 48, last_dom_idx)
    active_sl = init_sl
    be_armed_k: Optional[int] = None
    be_eff_k: Optional[int] = None
    a32_be_armed_k: Optional[int] = None

    # A32 breakeven stop covering round-trip cost (1t primary + 1.2x overnight fee), quantized away from entry
    rt_cost_px_1t = (
        cost_spec.roundtrip_fee_cny(1, False) + cost_spec.slippage_cny(1, 1)
    ) / cost_spec.multiplier
    n_cost_ticks = int(math.ceil(float(rt_cost_px_1t / tick))) + 1
    a32_be_sl = (entry_px + Decimal(n_cost_ticks) * tick) if side == 1 else (entry_px - Decimal(n_cost_ticks) * tick)

    exit_k = max_k
    exit_px = ec.quantize_price_to_tick(float(series["close"][max_k]), tick)
    exit_ts = int(series["close_ts"][max_k])
    exit_reason = "forced_rollover_old_contract" if max_k == last_dom_idx else (
        "h32_common_end_close" if max_hold_bars == 32 else "time_48_bars"
    )
    gap_ov_ticks = 0.0
    pending_active_exit = False
    pending_reason = ""
    limit_lock_deferrals = 0

    in_pos_close_bars: List[Tuple[int, int, bool, Decimal]] = []  # (j, k, be_armed, active_sl_next)

    for k in range(entry_idx, max_k + 1):
        j = k - bar_idx  # 1..32
        bo = ec.quantize_price_to_tick(float(series["open"][k]), tick)
        bh = ec.quantize_price_to_tick(float(series["high"][k]), tick)
        bl = ec.quantize_price_to_tick(float(series["low"][k]), tick)
        bc = ec.quantize_price_to_tick(float(series["close"][k]), tick)
        b_open_ts = int(series["open_ts"][k])
        b_close_ts = int(series["close_ts"][k])

        # 0. Execute pending active exit request at bar k open (if NOT limit-locked against exit)
        if pending_active_exit:
            ll_dir = int(series["limit_lock_dir"][k])
            if ll_dir != -int(side):
                exit_k = k
                exit_px = bo
                exit_ts = b_open_ts
                exit_reason = pending_reason
                break
            else:
                limit_lock_deferrals += 1

        # 1. Gap open beyond active_sl or tp_px (only k > entry_idx)
        if k > entry_idx:
            if (side == 1 and bo <= active_sl) or (side == -1 and bo >= active_sl):
                exit_k = k
                exit_px = bo
                exit_ts = b_open_ts
                exit_reason = "sl_gap_overshoot"
                ov = (active_sl - bo) if side == 1 else (bo - active_sl)
                gap_ov_ticks = float(ov / tick) if ov > Decimal("0") else 0.0
                break
            if (side == 1 and bo >= tp_px) or (side == -1 and bo <= tp_px):
                exit_k = k
                exit_px = bo
                exit_ts = b_open_ts
                exit_reason = "tp_gap_open"
                break

        # 2. Intrabar passive SL / TP
        hit_sl = (side == 1 and bl <= active_sl) or (side == -1 and bh >= active_sl)
        hit_tp = (side == 1 and bh >= tp_px) or (side == -1 and bl <= tp_px)
        hit_be_trig = (side == 1 and bh >= be_trigger_px) or (side == -1 and bl <= be_trigger_px)

        if hit_sl and hit_tp:
            s5 = _slice_5m(sub_5m, b_open_ts, b_close_ts)
            cpx, creas, cts = _walk_5m_dual_touch(s5, side, active_sl, tp_px, tick)
            exit_k = k
            exit_px = cpx
            exit_reason = creas
            exit_ts = cts if cts is not None else b_close_ts
            break
        if hit_sl:
            exit_k = k
            exit_px = active_sl
            if a32_early_be_mode and a32_be_armed_k is not None and k > a32_be_armed_k and active_sl == a32_be_sl:
                exit_reason = "sl_a32_breakeven_protective"
            elif be_eff_k is not None and k >= be_eff_k:
                exit_reason = "sl_breakeven_protective"
            else:
                exit_reason = "sl_initial"
            exit_ts = b_close_ts
            break
        if hit_tp:
            exit_k = k
            exit_px = tp_px
            exit_reason = "tp_2r_limit"
            exit_ts = b_close_ts
            break

        # 3. End-of-bar protective stop updates (strictly effective k+1 onward!)
        if be_armed_k is None and hit_be_trig:
            be_armed_k = k
            be_eff_k = k + 1
            if (side == 1 and be_sl_px > active_sl) or (side == -1 and be_sl_px < active_sl):
                active_sl = be_sl_px

        if a32_early_be_mode and a32_be_armed_k is None:
            # A32 deterministic breakeven protection: at close covering roundtrip cost + 1 tick,
            # move protective stop in favorable direction only, effective k+1 onward.
            favorable_cover = (side == 1 and bc >= a32_be_sl) or (side == -1 and bc <= a32_be_sl)
            if favorable_cover:
                a32_be_armed_k = k
                if (side == 1 and a32_be_sl > active_sl) or (side == -1 and a32_be_sl < active_sl):
                    active_sl = a32_be_sl

        # 4. Record actionable close if strictly before common end (`j <= 31` and `k < max_k`)
        if j <= ec.MAX_ACTIONABLE_BAR and k < max_k:
            in_pos_close_bars.append((j, k, (be_armed_k is not None), active_sl))

        # 5. Deterministic fixed-bar exit request (A34 fixed 8-bar)
        if fixed_exit_after_bar_j is not None and j == fixed_exit_after_bar_j and k < max_k:
            pending_active_exit = True
            pending_reason = "a34_fixed_%dbar_exit" % fixed_exit_after_bar_j

    entry_sday = int(series["settlement_day_ids"][entry_idx])
    exit_sday = int(series["settlement_day_ids"][exit_k])
    is_ct = (entry_sday == exit_sday)
    g1, f1, s1, n1 = cost_spec.trade_net_pnl_cny(side, entry_px, exit_px, lots, is_ct, 1)
    _, _, s2, n2 = cost_spec.trade_net_pnl_cny(side, entry_px, exit_px, lots, is_ct, 2)
    entry_open_ts = int(series["open_ts"][entry_idx])
    hold_sec = max(0, int(exit_ts) - entry_open_ts)
    hold_days = float(hold_sec) / 86400.0
    margin_cny = float(entry_px * cost_spec.multiplier * Decimal(lots)) * ec.MARGIN_RATE_CONSERVATIVE
    margin_10k_days = (margin_cny / 10000.0) * hold_days
    return {
        "exit_k": int(exit_k),
        "exit_bar_j": int(exit_k - bar_idx),
        "exit_px": float(exit_px),
        "exit_ts": int(exit_ts),
        "exit_reason": exit_reason,
        "is_close_today": is_ct,
        "gap_overshoot_ticks": gap_ov_ticks,
        "limit_lock_deferrals": limit_lock_deferrals,
        "gross_pnl_cny": float(g1),
        "fee_cny": float(f1),
        "slip_1t_cny": float(s1),
        "net_pnl_1t_cny": float(n1),
        "net_pnl_2t_cny": float(n2),
        "net_r_1t": float(n1) / ec.R_REF_FLOAT,
        "net_r_2t": float(n2) / ec.R_REF_FLOAT,
        "hold_sec": hold_sec,
        "hold_days": hold_days,
        "margin_cny": margin_cny,
        "margin_10k_days": margin_10k_days,
        "in_pos_close_bars": in_pos_close_bars,
    }


def _simulate_active_exit_from_bar(
    *,
    series: Dict[str, Any],
    sub_5m: Optional[Dict[str, Any]],
    cost_spec: ec.D10CostSpec,
    side: int,
    bar_idx: int,
    entry_idx: int,
    last_dom_idx: int,
    decision_k: int,
    active_sl_next: Decimal,
    entry_px: Decimal,
    tp_px: Decimal,
    lots: int,
) -> Dict[str, Any]:
    """Compute exact `E_next_legal_exit(t)` when active exit is requested at actionable close `decision_k`.
    Executes at `decision_k + 1` open if NOT limit-locked against exit; if limit-locked against exit,
    passive stops/TP/rollover govern `decision_k + 1` and pending exit carries to next non-locked open
    up to common H32 end.
    """
    tick = cost_spec.tick
    max_k = min(bar_idx + ec.EPISODE_HORIZON_H, last_dom_idx)
    exit_k = max_k
    exit_px = ec.quantize_price_to_tick(float(series["close"][max_k]), tick)
    exit_ts = int(series["close_ts"][max_k])
    exit_reason = "forced_rollover_after_lock" if max_k == last_dom_idx else "h32_end_after_lock"
    deferred_bars = 0
    gap_ov_ticks = 0.0

    for k in range(decision_k + 1, max_k + 1):
        bo = ec.quantize_price_to_tick(float(series["open"][k]), tick)
        bh = ec.quantize_price_to_tick(float(series["high"][k]), tick)
        bl = ec.quantize_price_to_tick(float(series["low"][k]), tick)
        b_open_ts = int(series["open_ts"][k])
        b_close_ts = int(series["close_ts"][k])

        ll_dir = int(series["limit_lock_dir"][k])
        if ll_dir != -int(side):
            exit_k = k
            exit_px = bo
            exit_ts = b_open_ts
            exit_reason = "active_exit_next_open" if deferred_bars == 0 else "active_exit_deferred_open"
            # If open gapped beyond active stop, record gap overshoot transparently
            if (side == 1 and bo < active_sl_next) or (side == -1 and bo > active_sl_next):
                ov = (active_sl_next - bo) if side == 1 else (bo - active_sl_next)
                gap_ov_ticks = float(ov / tick)
            break

        # Limit-locked against exit at open -> cannot fill at open; passive stops still apply during bar
        deferred_bars += 1
        hit_sl = (side == 1 and bl <= active_sl_next) or (side == -1 and bh >= active_sl_next)
        hit_tp = (side == 1 and bh >= tp_px) or (side == -1 and bl <= tp_px)
        if hit_sl and hit_tp:
            s5 = _slice_5m(sub_5m, b_open_ts, b_close_ts)
            cpx, creas, cts = _walk_5m_dual_touch(s5, side, active_sl_next, tp_px, tick)
            exit_k = k
            exit_px = cpx
            exit_reason = creas
            exit_ts = cts if cts is not None else b_close_ts
            break
        if hit_sl:
            exit_k = k
            exit_px = active_sl_next
            exit_reason = "sl_during_limit_lock_deferral"
            exit_ts = b_close_ts
            break
        if hit_tp:
            exit_k = k
            exit_px = tp_px
            exit_reason = "tp_during_limit_lock_deferral"
            exit_ts = b_close_ts
            break

    entry_sday = int(series["settlement_day_ids"][entry_idx])
    exit_sday = int(series["settlement_day_ids"][exit_k])
    is_ct = (entry_sday == exit_sday)
    g1, f1, s1, n1 = cost_spec.trade_net_pnl_cny(side, entry_px, exit_px, lots, is_ct, 1)
    _, _, _, n2 = cost_spec.trade_net_pnl_cny(side, entry_px, exit_px, lots, is_ct, 2)
    entry_open_ts = int(series["open_ts"][entry_idx])
    hold_sec = max(0, int(exit_ts) - entry_open_ts)
    hold_days = float(hold_sec) / 86400.0
    margin_cny = float(entry_px * cost_spec.multiplier * Decimal(lots)) * ec.MARGIN_RATE_CONSERVATIVE
    margin_10k_days = (margin_cny / 10000.0) * hold_days
    return {
        "exit_k": int(exit_k),
        "exit_bar_j": int(exit_k - bar_idx),
        "exit_px": float(exit_px),
        "exit_ts": int(exit_ts),
        "exit_reason": exit_reason,
        "deferred_bars": deferred_bars,
        "gap_overshoot_ticks": gap_ov_ticks,
        "net_pnl_1t_cny": float(n1),
        "net_pnl_2t_cny": float(n2),
        "net_r_1t": float(n1) / ec.R_REF_FLOAT,
        "net_r_2t": float(n2) / ec.R_REF_FLOAT,
        "hold_sec": hold_sec,
        "hold_days": hold_days,
        "margin_10k_days": margin_10k_days,
    }


def fit_ridge_weighted(
    np_mod: Any, X_tr: Any, y_tr: Any, w_tr: Any, X_ev: Any, lam: float
) -> Any:
    """Weighted ridge regression with training-only standardization & unpenalized intercept."""
    w_sum = float(w_tr.sum())
    if w_sum <= 1e-12 or len(X_tr) < 5:
        return np_mod.zeros(len(X_ev), dtype=np_mod.float64)
    wn = w_tr / w_sum
    mu = (wn[:, None] * X_tr).sum(axis=0)
    var = (wn[:, None] * ((X_tr - mu) ** 2)).sum(axis=0)
    sd = np_mod.sqrt(np_mod.maximum(var, 0.0))
    sd = np_mod.where(sd > 1e-8, sd, 1.0)
    Ztr = (X_tr - mu) / sd
    Zev = (X_ev - mu) / sd
    Ztr_i = np_mod.column_stack([np_mod.ones(len(Ztr)), Ztr])
    Zev_i = np_mod.column_stack([np_mod.ones(len(Zev)), Zev])
    WZ = Ztr_i * w_tr[:, None]
    A = Ztr_i.T @ WZ
    reg = np_mod.eye(A.shape[0], dtype=np_mod.float64) * float(lam)
    reg[0, 0] = 0.0
    b = Ztr_i.T @ (w_tr * y_tr)
    coef = np_mod.linalg.solve(A + reg, b)
    return Zev_i @ coef


def run_train_inner_oof_arm(
    np_mod: Any,
    ep_df: Any,
    pan_df: Any,
    feat_cols: Sequence[str],
    y_col: str = "y_hold_1t",
    exit_r_col: str = "exit_r_1t",
    e1_r_col: str = "e1_h32_r_1t",
) -> Dict[str, Any]:
    """Run strictly causal expanding inner-OOF (2018..2019 inside train <= 2019) over L2 grid + kappa grid."""
    oof_years = list(ec.INNER_OOF_TRAIN_YEARS)  # [2018, 2019]
    ep_oof = ep_df[ep_df["year"].isin(oof_years)].copy().reset_index(drop=True)
    ep_ids_oof = ep_oof["episode_id"].tolist()
    e1_r_oof = ep_oof[e1_r_col].to_numpy(dtype=np_mod.float64)

    # Index panel rows by episode_id for fast OOF replay
    pan_oof = pan_df[pan_df["year"].isin(oof_years)].copy().reset_index(drop=True)
    X_all = pan_df[list(feat_cols)].to_numpy(dtype=np_mod.float64)
    X_all = np_mod.nan_to_num(X_all, nan=0.0, posinf=0.0, neginf=0.0)
    y_all = pan_df[y_col].to_numpy(dtype=np_mod.float64)
    w_all = pan_df["row_weight"].to_numpy(dtype=np_mod.float64)
    yr_all = pan_df["year"].to_numpy(dtype=np_mod.int64)

    best_lam = None
    best_mse = float("inf")
    best_preds_oof = None
    lam_grid_audit: List[Dict[str, Any]] = []

    for lam in ec.RIDGE_L2_GRID:
        preds_map: Dict[int, Any] = {}
        se_num = 0.0
        se_den = 0.0
        for v_yr in oof_years:
            tr_m = yr_all < v_yr
            ev_m = yr_all == v_yr
            pr = fit_ridge_weighted(np_mod, X_all[tr_m], y_all[tr_m], w_all[tr_m], X_all[ev_m], lam)
            preds_map[v_yr] = pr
            err = pr - y_all[ev_m]
            se_num += float((w_all[ev_m] * err * err).sum())
            se_den += float(w_all[ev_m].sum())
        mse = se_num / max(se_den, 1e-12)
        lam_grid_audit.append({"lambda": float(lam), "inner_oof_weighted_mse": mse})
        if mse < best_mse - 1e-12 or (abs(mse - best_mse) <= 1e-12 and (best_lam is None or lam > best_lam)):
            best_mse = mse
            best_lam = float(lam)
            # Assemble aligned prediction vector for pan_oof
            pred_vec = np_mod.zeros(len(pan_oof), dtype=np_mod.float64)
            for v_yr in oof_years:
                pred_vec[pan_oof["year"].to_numpy() == v_yr] = preds_map[v_yr]
            best_preds_oof = pred_vec

    # Group pan_oof rows by episode_id
    pan_oof = pan_oof.assign(pred_y=best_preds_oof)
    grp_map: Dict[str, Tuple[List[int], List[float], List[float]]] = {}
    for eid, g in pan_oof.groupby("episode_id", sort=False):
        gs = g.sort_values("bar_j")
        grp_map[str(eid)] = (
            gs["bar_j"].astype(int).tolist(),
            gs["pred_y"].astype(float).tolist(),
            gs[exit_r_col].astype(float).tolist(),
        )

    # Lock E1 Top 5% episodes on inner-OOF (without dropping losers first!)
    top5_idx, top5_e1_sum = ec.select_top5_e1_ids(ep_ids_oof, e1_r_oof)

    kappa_rows: List[Dict[str, Any]] = []
    best_kappa: Optional[float] = None
    best_gain = -1e18
    best_r_arr = e1_r_oof.copy()
    best_alarm_bars: List[Optional[int]] = [None] * len(ep_ids_oof)

    for kap in ec.KAPPA_GRID_R_REF:
        cand_r = np_mod.empty(len(ep_ids_oof), dtype=np_mod.float64)
        alarms: List[Optional[int]] = []
        n_trig = 0
        for i, eid in enumerate(ep_ids_oof):
            if eid in grp_map:
                ts_l, pr_l, ex_l = grp_map[eid]
                rep = ec.replay_episode_first_alarm(ts_l, pr_l, ex_l, float(e1_r_oof[i]), float(kap))
            else:
                rep = {"triggered": False, "first_alarm_bar": None, "realized_r": float(e1_r_oof[i])}
            cand_r[i] = float(rep["realized_r"])
            alarms.append(rep["first_alarm_bar"])
            if rep["triggered"]:
                n_trig += 1
        top5_cand_sum = float(cand_r[top5_idx].sum())
        retention = (top5_cand_sum / top5_e1_sum) if top5_e1_sum > 0.0 else 0.0
        mean_gain = float((cand_r - e1_r_oof).mean())
        feasible = (top5_e1_sum > 0.0) and (retention >= ec.INNER_TOP5_RETENTION_MIN)
        kappa_rows.append({
            "kappa_r_ref": float(kap),
            "n_oof_episodes": len(ep_ids_oof),
            "n_triggered_exits": int(n_trig),
            "trigger_rate": float(n_trig) / float(max(len(ep_ids_oof), 1)),
            "mean_cand_r": float(cand_r.mean()),
            "mean_e1_r": float(e1_r_oof.mean()),
            "mean_gain_vs_e1": mean_gain,
            "top5_e1_sum_r": float(top5_e1_sum),
            "top5_cand_sum_r": float(top5_cand_sum),
            "top5_retention_ratio": float(retention),
            "meets_90pct_retention": bool(feasible),
        })
        if feasible and mean_gain > 0.0:
            if mean_gain > best_gain + 1e-12 or (abs(mean_gain - best_gain) <= 1e-12 and (best_kappa is None or kap > best_kappa)):
                best_gain = mean_gain
                best_kappa = float(kap)
                best_r_arr = cand_r.copy()
                best_alarm_bars = list(alarms)

    fallback_to_e1 = best_kappa is None
    if fallback_to_e1:
        best_r_arr = e1_r_oof.copy()
        best_alarm_bars = [None] * len(ep_ids_oof)
        best_gain = 0.0

    # Also compute unconstrained best-kappa diagnostic (for variance/sigma estimation in P0/P1 when fallback=E1)
    # Specifically, kappa=0.05 or smallest kappa with active exits provides real paired delta dispersion on train!
    kap0_row = kappa_rows[0]  # kappa = 0.0
    cand_k0 = np_mod.empty(len(ep_ids_oof), dtype=np_mod.float64)
    for i, eid in enumerate(ep_ids_oof):
        if eid in grp_map:
            ts_l, pr_l, ex_l = grp_map[eid]
            rep = ec.replay_episode_first_alarm(ts_l, pr_l, ex_l, float(e1_r_oof[i]), 0.0)
            cand_k0[i] = float(rep["realized_r"])
        else:
            cand_k0[i] = float(e1_r_oof[i])

    return {
        "best_lambda": best_lam,
        "best_inner_oof_mse": best_mse,
        "lambda_grid_audit": lam_grid_audit,
        "kappa_grid_audit": kappa_rows,
        "selected_kappa": best_kappa,
        "fallback_to_e1_unproved": fallback_to_e1,
        "selected_mean_gain_vs_e1": float(best_gain),
        "oof_episode_ids": ep_ids_oof,
        "oof_selected_r": best_r_arr.tolist(),
        "oof_k0_r": cand_k0.tolist(),
        "oof_e1_r": e1_r_oof.tolist(),
        "oof_selected_alarm_bars": best_alarm_bars,
        "oof_k0_trigger_count": int(kap0_row["n_triggered_exits"]),
    }


def main() -> None:
    t0 = time.perf_counter()
    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    ctrl = install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel=ec.SANDBOX_REL,
        allowed_parquet_rels=im["whitelisted_parquet_rel_paths"],
        allowed_metadata_rels=im["whitelisted_readonly_metadata_rel_paths"],
        allow_subprocess_spawn=False,
        is_subprocess=False,
        proc_tag="build_ev21_panel",
    )

    import numpy as np  # noqa: E402
    import pandas as pd  # noqa: E402
    import pyarrow as pa  # noqa: E402
    import pyarrow.parquet as pq  # noqa: E402

    wl_pq = set(im["whitelisted_parquet_rel_paths"])
    x20_pq_path = REPO_ROOT / ec.X20_FROZEN_EPISODES_REL
    assert ec.sha256_file(x20_pq_path) == ec.X20_FROZEN_EPISODES_SHA256, "X20 parquet SHA drift"
    ep_raw = pq.read_table(x20_pq_path).to_pandas()
    assert len(ep_raw) == ec.X20_FROZEN_EPISODES_ROWS
    assert int(ep_raw["t0_close_ts"].max()) < ec.D_CUTOFF_SHANGHAI_EXCLUSIVE
    assert int(ep_raw["exit_ts"].max()) < ec.D_CUTOFF_SHANGHAI_EXCLUSIVE
    assert set(ep_raw["symbol"].unique()).issubset(set(ec.D10_SYMBOLS))

    # Load EV03 segment registry (331 segments)
    ev03_im = json.loads((REPO_ROOT / ec.EV03_REL / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    seg_by_key: Dict[str, Dict[str, Any]] = {
        str(s["segment_key"]): s for s in ev03_im["whitelisted_d10_segments_331"]
    }
    cost_specs = ec.get_d10_cost_specs()

    # Load U20 mother pool (non-outcome causal t0 metadata ONLY: g_gap, q_log_atr14_atr60)
    u20_meta = pq.read_table(
        REPO_ROOT / ec.U20_REL / "d_only_local/u20_mother_pool.parquet",
        columns=["symbol", "contract_id", "close_ts", "side", "g_gap", "q_log_atr14_atr60"],
    ).to_pandas()
    ep_raw = ep_raw.merge(
        u20_meta,
        left_on=["symbol", "contract_id", "t0_close_ts", "side"],
        right_on=["symbol", "contract_id", "close_ts", "side"],
        how="left",
    )
    assert int(ep_raw["g_gap"].notna().sum()) == len(ep_raw)

    # Cache loaded contract 60m + 5m series by primary_parquet path
    series_cache: Dict[str, Dict[str, Any]] = {}
    sub5m_cache: Dict[str, Optional[Dict[str, Any]]] = {}

    ep_records: List[Dict[str, Any]] = []
    panel_records: List[Dict[str, Any]] = []

    max_e1_px_diff = 0.0
    max_e1_pnl_diff = 0.0
    exact_reason_matches = 0
    ev10_parity_checks = 0
    max_ev10_parity_diff = 0.0

    # Group episodes by segment_key to minimize parquet I/O
    for seg_key, grp in ep_raw.groupby("segment_key", sort=True):
        seg = seg_by_key[str(seg_key)]
        sym = str(seg["symbol"])
        prim_rel = str(seg["primary_parquet"])
        sub_min = int(seg["primary_sub_minutes"])
        p5_rel = seg.get("parquet_5m") or seg.get("parquet_15m")
        p5_min = 5 if seg.get("parquet_5m") else 15
        dom_end_excl = min(_date_to_end_excl_ts(seg["dom_end_date"]), D_CUTOFF_SHANGHAI_EXCLUSIVE)
        cspec = cost_specs[sym]

        if prim_rel not in series_cache:
            df_p = _read_d10_parquet(prim_rel, sym, wl_pq, pq, pd)
            s60 = _aggregate_to_60m(df_p, sub_min, np, pd)
            s60["atr60"] = _rolling_atr(s60["open"], s60["high"], s60["low"], s60["close"], 60, np)
            s60["atr14"] = _compute_causal_atr14_pure(s60["high"].tolist(), s60["low"].tolist(), s60["close"].tolist())
            s60["settlement_day_ids"] = ec.assign_settlement_day_ids(s60["open_ts"].tolist())
            s60["limit_lock_dir"] = ec.detect_limit_lock_dir_stdlib(
                s60["open_ts"].tolist(), s60["high"].tolist(), s60["low"].tolist(), s60["close"].tolist(), float(cspec.tick)
            )
            s60["close_ts_to_idx"] = {int(ts): i for i, ts in enumerate(s60["close_ts"].tolist())}
            series_cache[prim_rel] = s60

        if p5_rel and p5_rel not in sub5m_cache:
            if p5_rel in wl_pq:
                df_5 = _read_d10_parquet(p5_rel, sym, wl_pq, pq, pd)
                sub5m_cache[p5_rel] = _build_sub5m(df_5, p5_min, np)
            else:
                sub5m_cache[p5_rel] = None

        s60 = series_cache[prim_rel]
        sub5 = sub5m_cache.get(p5_rel) if p5_rel else None
        n_bars = len(s60["close_ts"])
        O_arr, H_arr, L_arr, C_arr, A60_arr = s60["open"], s60["high"], s60["low"], s60["close"], s60["atr60"]

        for _, row in grp.iterrows():
            t0_ts = int(row["t0_close_ts"])
            bar_idx = s60["close_ts_to_idx"][t0_ts]
            entry_idx = bar_idx + 1
            side = int(row["side"])
            lots = int(row["lots"])
            a0 = float(row["A0"])
            tick = cspec.tick

            # Exact last_dom_idx matching EV03 engine.py L332-338
            last_dom_idx = entry_idx
            while (
                last_dom_idx + 1 < n_bars
                and int(s60["open_ts"][last_dom_idx + 1]) < dom_end_excl
                and int(s60["close_ts"][last_dom_idx + 1]) < D_CUTOFF_SHANGHAI_EXCLUSIVE
            ):
                last_dom_idx += 1

            entry_px = ec.quantize_price_to_tick(float(O_arr[entry_idx]), tick)
            assert abs(float(entry_px) - float(row["entry_open_px"])) <= 1e-6
            # Recompute exact EV03 FILL_BRIDGE_G0 causal ATR14 & stop/tp/be levels (zero rounding drift vs EV03)
            atr14_ev03 = s60["atr14"][bar_idx]
            assert atr14_ev03 is not None and atr14_ev03 > 0.0
            sd_ev03 = _quantize_stop_dist_ev03(1.5 * float(atr14_ev03), tick, min_ticks=2)
            init_sl = (entry_px - sd_ev03) if side == 1 else (entry_px + sd_ev03)
            tp_px = (entry_px + Decimal("2") * sd_ev03) if side == 1 else (entry_px - Decimal("2") * sd_ev03)
            be_trig = (entry_px + sd_ev03) if side == 1 else (entry_px - sd_ev03)
            be_sl = (entry_px + tick) if side == 1 else (entry_px - tick)

            # 1. Reconcile natural H48 E1 against EV03 truth
            e1_nat = _simulate_passive_path(
                series=s60, sub_5m=sub5, cost_spec=cspec, side=side, bar_idx=bar_idx,
                entry_idx=entry_idx, last_dom_idx=last_dom_idx, max_hold_bars=48,
                entry_px=entry_px, init_sl=init_sl, tp_px=tp_px,
                be_trigger_px=be_trig, be_sl_px=be_sl, lots=lots,
            )
            max_e1_px_diff = max(max_e1_px_diff, abs(e1_nat["exit_px"] - float(row["exit_px_raw"])))
            max_e1_pnl_diff = max(max_e1_pnl_diff, abs(e1_nat["net_pnl_1t_cny"] - float(row["acct_net_pnl_cny"])))
            if e1_nat["exit_reason"] == str(row["exit_reason"]):
                exact_reason_matches += 1

            # 2. Fixed t0 -> H32 E1 baseline
            e1_h32 = _simulate_passive_path(
                series=s60, sub_5m=sub5, cost_spec=cspec, side=side, bar_idx=bar_idx,
                entry_idx=entry_idx, last_dom_idx=last_dom_idx, max_hold_bars=ec.EPISODE_HORIZON_H,
                entry_px=entry_px, init_sl=init_sl, tp_px=tp_px,
                be_trigger_px=be_trig, be_sl_px=be_sl, lots=lots,
            )

            # 3. Deterministic A32 breakeven protection arm on t0 -> H32
            a32_h32 = _simulate_passive_path(
                series=s60, sub_5m=sub5, cost_spec=cspec, side=side, bar_idx=bar_idx,
                entry_idx=entry_idx, last_dom_idx=last_dom_idx, max_hold_bars=ec.EPISODE_HORIZON_H,
                entry_px=entry_px, init_sl=init_sl, tp_px=tp_px,
                be_trigger_px=be_trig, be_sl_px=be_sl, lots=lots,
                a32_early_be_mode=True,
            )

            # 4. Deterministic A34 fixed 8-bar time exit arm on t0 -> H32
            a34_h32 = _simulate_passive_path(
                series=s60, sub_5m=sub5, cost_spec=cspec, side=side, bar_idx=bar_idx,
                entry_idx=entry_idx, last_dom_idx=last_dom_idx, max_hold_bars=ec.EPISODE_HORIZON_H,
                entry_px=entry_px, init_sl=init_sl, tp_px=tp_px,
                be_trigger_px=be_trig, be_sl_px=be_sl, lots=lots,
                fixed_exit_after_bar_j=ec.A34_FIXED_TIME_BARS,
            )

            # Ex-post H32 closing peak bar (for diagnostic table "相对事后收盘峰值的首警提前棒数" ONLY, NEVER a feature!)
            h32_end_k = min(bar_idx + ec.EPISODE_HORIZON_H, last_dom_idx)
            sc_h32 = [side * (float(C_arr[u]) - float(entry_px)) / a0 for u in range(entry_idx, h32_end_k + 1)]
            peak_rel_idx = int(np.argmax(sc_h32)) if sc_h32 else 0
            expost_peak_bar_j = peak_rel_idx + 1

            # Actionable in-position bars (j in 1..31)
            act_bars = e1_h32["in_pos_close_bars"]
            n_act = len(act_bars)
            row_w = (1.0 / float(n_act)) if n_act > 0 else 0.0

            # Track causal in-trade state step by step
            seen_peak_disp = -1e18
            seen_peak_j = 0
            consec_adv = 0
            stop_dist_over_a0 = float(row["stop_dist_px"]) / a0
            entry_q = float(row["q_log_atr14_atr60"])
            entry_g = float(row["g_gap"])

            for j, k, be_armed, active_sl_next in act_bars:
                c_k = float(C_arr[k])
                c_prev = float(C_arr[k - 1])
                o_k = float(O_arr[k])
                h_k = float(H_arr[k])
                l_k = float(L_arr[k])
                a_t = float(A60_arr[k]) if (np.isfinite(A60_arr[k]) and A60_arr[k] > 0.0) else a0

                disp_entry = side * (c_k - float(entry_px)) / a0
                if disp_entry > seen_peak_disp:
                    seen_peak_disp = disp_entry
                    seen_peak_j = j
                pullback_peak = seen_peak_disp - disp_entry
                if side * (c_k - c_prev) < 0.0:
                    consec_adv += 1
                else:
                    consec_adv = 0

                # Active exit simulation at next legal open after bar k close
                ax = _simulate_active_exit_from_bar(
                    series=s60, sub_5m=sub5, cost_spec=cspec, side=side, bar_idx=bar_idx,
                    entry_idx=entry_idx, last_dom_idx=last_dom_idx, decision_k=k,
                    active_sl_next=active_sl_next, entry_px=entry_px, tp_px=tp_px, lots=lots,
                )
                y_hold_1t = e1_h32["net_r_1t"] - ax["net_r_1t"]
                y_hold_2t = e1_h32["net_r_2t"] - ax["net_r_2t"]

                # Diagnostic: post-exit favorable move >= 2*A0 before H32 common end (NEVER a feature!)
                post_fav_max = 0.0
                if ax["exit_k"] < h32_end_k:
                    if side == 1:
                        post_fav_max = (float(H_arr[ax["exit_k"] + 1 : h32_end_k + 1].max()) - ax["exit_px"]) / a0
                    else:
                        post_fav_max = (ax["exit_px"] - float(L_arr[ax["exit_k"] + 1 : h32_end_k + 1].min())) / a0
                post_fav_ge_2a = post_fav_max >= 2.0

                # EV10 4x8 causal ordered path features at bar k (zero clock/symbol one-hots)
                ev10_vals, ev10_miss = ec.segment_triples_pure(H_arr, L_arr, C_arr, k, side, a_t)
                if ev10_parity_checks < 50:
                    # Verify mirror symmetry on live sample
                    mO, mH, mL, mC = ec.mirror_ohlc(
                        O_arr[max(0, k - 32) : k + 1], H_arr[max(0, k - 32) : k + 1],
                        L_arr[max(0, k - 32) : k + 1], C_arr[max(0, k - 32) : k + 1], c_k
                    )
                    m_vals, m_miss = ec.segment_triples_pure(mH, mL, mC, len(mC) - 1, -side, a_t)
                    diff_m = max(abs(a - b) for a, b in zip(ev10_vals, m_vals)) if ev10_miss == m_miss == 0 else 0.0
                    max_ev10_parity_diff = max(max_ev10_parity_diff, diff_m)
                    ev10_parity_checks += 1

                rng_k = max(h_k - l_k, 1e-12)
                clv_s = side * ((2.0 * c_k - h_k - l_k) / rng_k) if (h_k > l_k) else 0.0

                prec: Dict[str, Any] = {
                    "episode_id": str(row["episode_id"]),
                    "symbol": sym,
                    "year": int(row["year"]),
                    "side": side,
                    "bar_j": int(j),
                    "bar_k": int(k),
                    "row_weight": float(row_w),
                    "h32_complete_window": bool(row["h32_complete_window"]),
                    "h32_fold_purged_plus4": bool(row["h32_fold_purged_plus4"]),
                    # Mature labels & exit outcomes (strictly for training/eval, NEVER features)
                    "y_hold_1t": float(y_hold_1t),
                    "y_hold_2t": float(y_hold_2t),
                    "exit_r_1t": float(ax["net_r_1t"]),
                    "exit_r_2t": float(ax["net_r_2t"]),
                    "exit_bar_j": int(ax["exit_bar_j"]),
                    "exit_reason": str(ax["exit_reason"]),
                    "deferred_bars": int(ax["deferred_bars"]),
                    "gap_overshoot_ticks": float(ax["gap_overshoot_ticks"]),
                    "hold_days": float(ax["hold_days"]),
                    "margin_10k_days": float(ax["margin_10k_days"]),
                    "post_fav_max_a0": float(post_fav_max),
                    "post_fav_ge_2a": bool(post_fav_ge_2a),
                    "lead_bars_vs_expost_peak": int(expost_peak_bar_j - j),
                    # B_age_end features (10)
                    "age_frac": float(j) / 32.0,
                    "age_log": math.log(1.0 + float(j)) / math.log(33.0),
                    "entry_q_log_atr14_atr60": entry_q,
                    "entry_g_gap": entry_g,
                    "entry_stop_dist_over_a0": stop_dist_over_a0,
                    "term_ret_1": side * (c_k - c_prev) / a_t,
                    "term_body_s": side * (c_k - o_k) / a_t,
                    "term_range": (h_k - l_k) / a_t,
                    "term_clv_s": clv_s,
                    "term_vol_ratio": math.log(max(a_t, 1e-12) / max(a0, 1e-12)),
                    # In-trade state features (8)
                    "in_disp_entry": disp_entry,
                    "in_peak_close": seen_peak_disp,
                    "in_pullback_peak": pullback_peak,
                    "in_mfe_ratio_stop": disp_entry / max(stop_dist_over_a0, 1e-6),
                    "in_be_armed": 1.0 if be_armed else 0.0,
                    "in_push_dur": float(seen_peak_j) / 32.0,
                    "in_pullback_dur": float(j - seen_peak_j) / 32.0,
                    "in_consec_adv": float(consec_adv) / 32.0,
                }
                for ci_ev, col_nm in enumerate(EV10_PATH_COLS[:-1]):
                    prec[col_nm] = float(ev10_vals[ci_ev])
                prec["ev10_mask_missing"] = float(ev10_miss)
                panel_records.append(prec)

            ep_records.append({
                "episode_id": str(row["episode_id"]),
                "opportunity_id": str(row["opportunity_id"]),
                "symbol": sym,
                "contract_id": str(row["contract_id"]),
                "year": int(row["year"]),
                "side": side,
                "t0_close_ts": t0_ts,
                "entry_ts": int(s60["open_ts"][entry_idx]),
                "A0": a0,
                "entry_open_px": float(entry_px),
                "stop_dist_px": float(row["stop_dist_px"]),
                "stop_dist_over_a0": stop_dist_over_a0,
                "lots": lots,
                "sync_30d_block_id": int(row["sync_30d_block_id"]),
                "symbol_30d_block_key": str(row["symbol_30d_block_key"]),
                "block_32_uid": int(row["block_32_uid"]),
                "h32_complete_window": bool(row["h32_complete_window"]),
                "h32_fold_purged_plus4": bool(row["h32_fold_purged_plus4"]),
                "is_immediate_stop_t09": bool(n_act == 0),
                "n_actionable_bars": int(n_act),
                "expost_peak_bar_j": int(expost_peak_bar_j),
                # E1 H32 primary & 2t stress
                "e1_h32_r_1t": float(e1_h32["net_r_1t"]),
                "e1_h32_r_2t": float(e1_h32["net_r_2t"]),
                "e1_h32_exit_bar_j": int(e1_h32["exit_bar_j"]),
                "e1_h32_exit_reason": str(e1_h32["exit_reason"]),
                "e1_h32_gap_ov_ticks": float(e1_h32["gap_overshoot_ticks"]),
                "e1_h32_hold_days": float(e1_h32["hold_days"]),
                "e1_h32_margin_10k_days": float(e1_h32["margin_10k_days"]),
                # E1 natural H48 (for natural > H32 diff audit)
                "e1_nat_r_1t": float(e1_nat["net_r_1t"]),
                "e1_nat_r_2t": float(e1_nat["net_r_2t"]),
                "e1_nat_exit_bar_j": int(e1_nat["exit_bar_j"]),
                "e1_nat_exit_reason": str(e1_nat["exit_reason"]),
                "e1_nat_gt_h32": bool(e1_nat["exit_bar_j"] > ec.EPISODE_HORIZON_H),
                # A32 deterministic breakeven protection
                "a32_h32_r_1t": float(a32_h32["net_r_1t"]),
                "a32_h32_r_2t": float(a32_h32["net_r_2t"]),
                "a32_h32_exit_bar_j": int(a32_h32["exit_bar_j"]),
                "a32_h32_exit_reason": str(a32_h32["exit_reason"]),
                "a32_h32_hold_days": float(a32_h32["hold_days"]),
                "a32_h32_margin_10k_days": float(a32_h32["margin_10k_days"]),
                # A34 fixed 8-bar time exit
                "a34_h32_r_1t": float(a34_h32["net_r_1t"]),
                "a34_h32_r_2t": float(a34_h32["net_r_2t"]),
                "a34_h32_exit_bar_j": int(a34_h32["exit_bar_j"]),
                "a34_h32_exit_reason": str(a34_h32["exit_reason"]),
                "a34_h32_hold_days": float(a34_h32["hold_days"]),
                "a34_h32_margin_10k_days": float(a34_h32["margin_10k_days"]),
            })

    assert max_e1_px_diff <= 1e-6, "EV03 E1 exit_px parity failed: %f" % max_e1_px_diff
    assert max_e1_pnl_diff <= 1e-4, "EV03 E1 net_pnl parity failed: %f" % max_e1_pnl_diff
    assert exact_reason_matches == len(ep_raw), "EV03 E1 reason parity failed: %d/%d" % (exact_reason_matches, len(ep_raw))
    assert max_ev10_parity_diff <= 1e-12, "EV10 mirror symmetry failed: %e" % max_ev10_parity_diff

    ep_df = pd.DataFrame(ep_records).sort_values("episode_id").reset_index(drop=True)
    pan_df = pd.DataFrame(panel_records).sort_values(["episode_id", "bar_j"]).reset_index(drop=True)

    # Split strictly into train (<= 2019), outer blind geometry (>= 2020, ZERO outcomes), and outer sealed (>= 2020)
    tr_ep = ep_df[ep_df["year"] <= 2019].copy().reset_index(drop=True)
    tr_pan = pan_df[pan_df["year"] <= 2019].copy().reset_index(drop=True)
    out_ep = ep_df[ep_df["year"] >= 2020].copy().reset_index(drop=True)
    out_pan = pan_df[pan_df["year"] >= 2020].copy().reset_index(drop=True)
    out_geom = out_ep[out_ep["h32_complete_window"] & out_ep["h32_fold_purged_plus4"]][
        ["episode_id", "symbol", "year", "sync_30d_block_id", "symbol_30d_block_key", "block_32_uid", "n_actionable_bars"]
    ].copy().reset_index(drop=True)

    loc = SANDBOX_DIR / "d_only_local"
    loc.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(tr_ep, preserve_index=False), loc / "ev21_train_episodes.parquet")
    pq.write_table(pa.Table.from_pandas(tr_pan, preserve_index=False), loc / "ev21_train_panel.parquet")
    pq.write_table(pa.Table.from_pandas(out_geom, preserve_index=False), loc / "ev21_outer_blind_geometry.parquet")
    pq.write_table(pa.Table.from_pandas(out_ep, preserve_index=False), loc / "ev21_outer_sealed_episodes.parquet")
    pq.write_table(pa.Table.from_pandas(out_pan, preserve_index=False), loc / "ev21_outer_sealed_panel.parquet")

    # Run STRICTLY TRAIN <= 2019 blind inner-OOF (2018..2019) arm fitting (ZERO 2020..2023 access!)
    tr_ep_p = tr_ep[tr_ep["h32_complete_window"] & tr_ep["h32_fold_purged_plus4"]].copy().reset_index(drop=True)
    tr_pan_p = tr_pan[tr_pan["h32_complete_window"] & tr_pan["h32_fold_purged_plus4"]].copy().reset_index(drop=True)

    arm_b_age_1t = run_train_inner_oof_arm(np, tr_ep_p, tr_pan_p, B_AGE_END_COLS, "y_hold_1t", "exit_r_1t", "e1_h32_r_1t")
    arm_b_no_1t = run_train_inner_oof_arm(np, tr_ep_p, tr_pan_p, B_NO_EV10_COLS, "y_hold_1t", "exit_r_1t", "e1_h32_r_1t")
    arm_c_ev21_1t = run_train_inner_oof_arm(np, tr_ep_p, tr_pan_p, C_EV21_COLS, "y_hold_1t", "exit_r_1t", "e1_h32_r_1t")
    arm_c_ev21_2t = run_train_inner_oof_arm(np, tr_ep_p, tr_pan_p, C_EV21_COLS, "y_hold_2t", "exit_r_2t", "e1_h32_r_2t")

    # Compute train <= 2019 empirical paired-difference sigma across active exit arms (for P0/P1 G4 calibration!)
    oof_ep_1819 = tr_ep_p[tr_ep_p["year"].isin(list(ec.INNER_OOF_TRAIN_YEARS))].copy().reset_index(drop=True)
    d_c_k0_vs_e1 = np.array(arm_c_ev21_1t["oof_k0_r"]) - np.array(arm_c_ev21_1t["oof_e1_r"])
    d_a34_vs_e1 = (tr_ep_p["a34_h32_r_1t"] - tr_ep_p["e1_h32_r_1t"]).to_numpy(dtype=np.float64)
    d_a32_vs_e1 = (tr_ep_p["a32_h32_r_1t"] - tr_ep_p["e1_h32_r_1t"]).to_numpy(dtype=np.float64)

    # Save train-only inner-OOF paired residual vectors for P0/P1 engine
    tr_res_df = oof_ep_1819[
        ["episode_id", "symbol", "year", "sync_30d_block_id", "symbol_30d_block_key", "e1_h32_r_1t", "a32_h32_r_1t", "a34_h32_r_1t"]
    ].copy()
    tr_res_df["c_ev21_sel_r_1t"] = np.array(arm_c_ev21_1t["oof_selected_r"], dtype=np.float64)
    tr_res_df["c_ev21_k0_r_1t"] = np.array(arm_c_ev21_1t["oof_k0_r"], dtype=np.float64)
    tr_res_df["b_no_ev10_k0_r_1t"] = np.array(arm_b_no_1t["oof_k0_r"], dtype=np.float64)
    tr_res_df["b_age_end_k0_r_1t"] = np.array(arm_b_age_1t["oof_k0_r"], dtype=np.float64)
    tr_res_df["delta_c_k0_vs_e1"] = d_c_k0_vs_e1
    pq.write_table(pa.Table.from_pandas(tr_res_df, preserve_index=False), loc / "ev21_train_oof_residuals.parquet")

    wall_sec = time.perf_counter() - t0
    audit_summary = ctrl.summary()
    ctrl.dump_trace_jsonl(SANDBOX_DIR / "evidence/trace_parts/01_build_panel.jsonl")

    manifest = {
        "schema_version": "EV21_PANEL_MANIFEST_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "outer_2020_2023_outcomes_disclosed_here": False,
        "x20_reconciliation": {
            "x20_frozen_episodes_rows": int(len(ep_df)),
            "ev03_e1_exact_reason_matches": int(exact_reason_matches),
            "ev03_e1_max_exit_px_abs_diff": float(max_e1_px_diff),
            "ev03_e1_max_net_pnl_cny_abs_diff": float(max_e1_pnl_diff),
            "ev10_mirror_symmetry_checks": int(ev10_parity_checks),
            "ev10_mirror_symmetry_max_abs_diff": float(max_ev10_parity_diff),
            "unique_segments_loaded": int(ep_raw["segment_key"].nunique()),
        },
        "cutoff_and_hygiene": {
            "max_t0_close_ts_shanghai": int(ep_df["t0_close_ts"].max()),
            "d_cutoff_shanghai_exclusive": ec.D_CUTOFF_SHANGHAI_EXCLUSIVE,
            "strictly_lt_cutoff": int(ep_df["t0_close_ts"].max()) < ec.D_CUTOFF_SHANGHAI_EXCLUSIVE,
            "all_symbols_in_d10": True,
        },
        "counts_and_retention": {
            "train_all_episodes": int(len(tr_ep)),
            "train_purged_episodes": int(len(tr_ep_p)),
            "train_actionable_rows_all": int(len(tr_pan)),
            "train_actionable_rows_purged": int(len(tr_pan_p)),
            "train_immediate_stop_t09_retained": int(tr_ep["is_immediate_stop_t09"].sum()),
            "train_e1_natural_gt_h32_count": int(tr_ep["e1_nat_gt_h32"].sum()),
            "outer_all_episodes": int(len(out_ep)),
            "outer_purged_episodes": int(len(out_geom)),
            "outer_by_year_purged": {str(y): int((out_geom["year"] == y).sum()) for y in ec.OUTER_VAL_YEARS},
            "outer_unique_sym30d_clusters": int(out_geom["symbol_30d_block_key"].nunique()),
            "outer_unique_sync30d_clusters": int(out_geom["sync_30d_block_id"].nunique()),
            "g4_outer_capacity_passed": (
                min(int((out_geom["year"] == y).sum()) for y in ec.OUTER_VAL_YEARS) >= ec.MIN_EPISODES_PER_OUTER_YEAR_G4
                and int(len(out_geom)) >= ec.MIN_EPISODES_TOTAL_OUTER_G4
            ),
        },
        "feature_arms_spec": {
            "B_age_end_count": len(B_AGE_END_COLS),
            "B_age_end_cols": list(B_AGE_END_COLS),
            "B_no_ev10_count": len(B_NO_EV10_COLS),
            "B_no_ev10_added_cols": list(IN_TRADE_STATE_COLS),
            "C_ev21_count": len(C_EV21_COLS),
            "C_ev21_added_ev10_cols": list(EV10_PATH_COLS),
            "clock_or_symbol_onehots_in_candidate_delta": 0,
        },
        "train_le_2019_inner_oof_summary": {
            "domain": "TRAIN_INNER_OOF_2018_2019_ONLY (strictly blind to 2020..2023)",
            "n_inner_oof_episodes": int(len(oof_ep_1819)),
            "sigma_e1_r_train_purged": float(tr_ep_p["e1_h32_r_1t"].std(ddof=1)),
            "sigma_delta_c_k0_vs_e1_oof": float(d_c_k0_vs_e1.std(ddof=1)),
            "sigma_delta_a34_vs_e1_train": float(d_a34_vs_e1.std(ddof=1)),
            "sigma_delta_a32_vs_e1_train": float(d_a32_vs_e1.std(ddof=1)),
            "B_age_end_1t": {k: v for k, v in arm_b_age_1t.items() if not k.startswith("oof_")},
            "B_no_ev10_1t": {k: v for k, v in arm_b_no_1t.items() if not k.startswith("oof_")},
            "C_ev21_1t": {k: v for k, v in arm_c_ev21_1t.items() if not k.startswith("oof_")},
            "C_ev21_2t": {k: v for k, v in arm_c_ev21_2t.items() if not k.startswith("oof_")},
        },
        "wall_seconds": round(wall_sec, 4),
        "peak_rss_mib": round(_rss_mib(), 2),
        "audit_summary": audit_summary,
    }
    (SANDBOX_DIR / "evidence/panel_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "status": "EV21_PANEL_BUILT_OK",
        "n_episodes": int(len(ep_df)),
        "ev03_exact_reason_matches": int(exact_reason_matches),
        "max_e1_pnl_diff": round(max_e1_pnl_diff, 6),
        "train_purged": int(len(tr_ep_p)),
        "train_actionable_rows": int(len(tr_pan_p)),
        "outer_purged": int(len(out_geom)),
        "c_ev21_1t_selected_kappa": arm_c_ev21_1t["selected_kappa"],
        "c_ev21_1t_fallback_to_e1": arm_c_ev21_1t["fallback_to_e1_unproved"],
        "sigma_delta_c_k0_vs_e1_oof": round(float(d_c_k0_vs_e1.std(ddof=1)), 6),
        "sigma_delta_a34_vs_e1_train": round(float(d_a34_vs_e1.std(ddof=1)), 6),
        "wall_seconds": round(wall_sec, 2),
        "audit_events": audit_summary["total_logged_events"],
    }, indent=2))


if __name__ == "__main__":
    main()
