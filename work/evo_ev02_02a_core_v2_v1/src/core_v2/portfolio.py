"""Portfolio position filtering (`Safe_Pyramiding`, `Single_Pos`, cross-timeframe shared account),
ADV-EV30-01 per-symbol independent position release (`SymbolRiskBook`), cost-adjusted R metrics,
daily MtM drawdown, and `(symbol, ISO-week)` cluster-robust SE for `core_v2`.

Changes vs `core_v1`:
- Removed hardcoded `CUT_2026_07` (zero year-locked 2025/2026 constants anywhere in `core_v2`).
- Incorporated `ADV-EV30-01`: `SymbolRiskBook` releases `held_symbols[symbol]` independently as soon
  as `open_by_symbol[symbol] <= 1e-12`, never waiting for global account exposure `total_open_r == 0`.
"""

from __future__ import annotations

from collections import defaultdict
import datetime as dt
import math
from typing import Any, Dict, List, Optional, Set, Tuple

from .data import get_symbol_sector
from .guard import guard_cutoff_shanghai
from .timeline import QUALITY_PRIO, TF_SECONDS


class SymbolRiskBook:
    """Multi-symbol concurrent position tracker enforcing `ADV-EV30-01`:
    closing a position releases `symbol` from `held_symbols` iff `open_by_symbol[symbol] <= 1e-12`,
    completely independent of remaining open exposure on other symbols.
    """

    def __init__(self) -> None:
        self.active_positions: List[Dict[str, Any]] = []
        self.open_by_symbol: Dict[str, float] = defaultdict(float)
        self.held_symbols: Set[str] = set()
        self.release_events: List[Dict[str, Any]] = []

    @property
    def total_open_r(self) -> float:
        return sum(self.open_by_symbol.values())

    def open_position(self, pos: Dict[str, Any]) -> None:
        sym = str(pos.get("sym") or pos.get("symbol") or "UNKNOWN")
        w = float(pos.get("weight_r", 1.0))
        self.active_positions.append(pos)
        self.open_by_symbol[sym] = self.open_by_symbol.get(sym, 0.0) + w
        if self.open_by_symbol[sym] > 1e-12:
            self.held_symbols.add(sym)

    def close_position(self, pos: Dict[str, Any], *, at_ts: Optional[int] = None) -> bool:
        """Close a specific position and independently release `held_symbols[sym]` iff `open_by_symbol[sym] <= 1e-12`."""
        if pos not in self.active_positions:
            return False
        self.active_positions.remove(pos)
        sym = str(pos.get("sym") or pos.get("symbol") or "UNKNOWN")
        w = float(pos.get("weight_r", 1.0))
        rem = max(0.0, self.open_by_symbol.get(sym, 0.0) - w)
        released = False
        if rem <= 1e-12:
            self.open_by_symbol[sym] = 0.0
            if sym in self.held_symbols:
                self.held_symbols.remove(sym)
                released = True
                self.release_events.append({
                    "symbol": sym,
                    "at_ts": at_ts,
                    "remaining_symbol_open_r": 0.0,
                    "remaining_total_open_r": round(self.total_open_r, 6),
                    "other_held_symbols": sorted(self.held_symbols),
                })
        else:
            self.open_by_symbol[sym] = rem
        return released

    def release_expired_before(self, e_ts: int) -> None:
        expired = [o for o in self.active_positions if int(o["exit_close_ts"]) < e_ts]
        for o in expired:
            self.close_position(o, at_ts=e_ts)


def filter_trades_by_gate(
    trades: List[Dict[str, Any]],
    *,
    small_min_stop_ticks: float = 0.0,
    skip_counter_river: str = "none",
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for t in trades:
        utf = t.get("micro_tf") or (t.get("pair", "").split("->")[-1] if "->" in str(t.get("pair", "")) else "")
        st_ticks = float(t.get("stop_ticks", 999.0))
        if small_min_stop_ticks > 0 and utf in ("30m", "15m", "10m", "5m") and st_ticks < small_min_stop_ticks - 1e-9:
            continue
        rv = t.get("river_state")
        if skip_counter_river == "all" and rv == "counter_river_headwind":
            continue
        if skip_counter_river == "surge" and rv == "counter_river_headwind" and bool(t.get("is_surge")):
            continue
        out.append(t)
    return out


def filter_portfolio_mode(
    simulated_trades: List[Dict[str, Any]],
    mode: str = "Safe_Pyramiding",
    *,
    small_min_stop_ticks: float = 0.0,
    skip_counter_river: str = "none",
) -> List[Dict[str, Any]]:
    """Single-slot (per symbol x pair) position gating."""
    cands = filter_trades_by_gate(
        simulated_trades,
        small_min_stop_ticks=small_min_stop_ticks,
        skip_counter_river=skip_counter_river,
    )
    accepted: List[Dict[str, Any]] = []
    active_by_slot: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for st in cands:
        slot_key = (str(st.get("symbol") or st.get("sym") or ""), str(st.get("pair") or ""))
        e_idx = int(st["entry_idx"])
        active = [o for o in active_by_slot[slot_key] if int(o["exit_idx"]) >= e_idx]
        active_by_slot[slot_key] = active
        if mode == "Single_Pos":
            if len(active) == 0:
                accepted.append(st)
                active.append(st)
        elif mode == "Safe_Pyramiding":
            if all(o.get("breakeven_idx") is not None and int(o["breakeven_idx"]) < e_idx for o in active):
                accepted.append(st)
                active.append(st)
        else:
            accepted.append(st)
            active.append(st)
    return accepted


def filter_unified_multitf_account(
    all_pair_sims: List[Dict[str, Any]],
    mode: str = "Safe_Pyramiding",
) -> Dict[str, Any]:
    pair_prio = {"240m->60m": 0, "120m->60m": 1, "120m->30m": 2, "60m->15m": 3, "120m->10m": 4, "60m->10m": 5}
    sorted_sims = sorted(all_pair_sims, key=lambda x: (int(x["entry_ts"]), pair_prio.get(x.get("pair", ""), 9)))

    accepted: List[Dict[str, Any]] = []
    active: List[Dict[str, Any]] = []
    max_unprotected = 0
    max_concurrent = 0

    for st in sorted_sims:
        e_ts = int(st["entry_ts"])
        active = [o for o in active if int(o["exit_ts"]) >= e_ts]
        if mode == "Single_Pos":
            if len(active) == 0:
                accepted.append(st)
                active.append(st)
        elif mode == "Safe_Pyramiding":
            all_be = all(o.get("breakeven_ts") is not None and int(o["breakeven_ts"]) < e_ts for o in active)
            if all_be:
                accepted.append(st)
                active.append(st)
        unprot = sum(1 for o in active if o.get("breakeven_ts") is None or int(o["breakeven_ts"]) > e_ts)
        if unprot > max_unprotected:
            max_unprotected = unprot
        if len(active) > max_concurrent:
            max_concurrent = len(active)

    metrics = compute_r_metrics(accepted)
    metrics["max_unprotected_pos"] = max_unprotected
    metrics["max_concurrent_pos"] = max_concurrent
    metrics["accepted_trades"] = accepted
    return metrics


def filter_risk_budget_portfolio(
    trades: List[Dict[str, Any]],
    scheme: str = "A0_K1_1R",
    *,
    small_min_stop_ticks: float = 0.0,
    skip_counter_river: str = "none",
    max_sym_r: float = 1.0,
    max_sec_r: float = 2.0,
    max_total_r: Optional[float] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Cross-timeframe and cross-symbol account gating sorted strictly by bar CLOSE timestamp (`entry_close_ts`),
    backed by `SymbolRiskBook` (ADV-EV30-01 per-symbol independent position release).
    """
    filtered_cands = filter_trades_by_gate(
        trades,
        small_min_stop_ticks=small_min_stop_ticks,
        skip_counter_river=skip_counter_river,
    )

    def _close_ts(t: Dict[str, Any]) -> int:
        if "entry_close_ts" in t and t["entry_close_ts"] is not None:
            return int(t["entry_close_ts"])
        utf = t.get("micro_tf") or "60m"
        return int(t["entry_ts"]) + TF_SECONDS.get(utf, 3600)

    ordered = [
        st
        for _, st in sorted(
            enumerate(filtered_cands),
            key=lambda x: (_close_ts(x[1]), QUALITY_PRIO.get(x[1].get("pair", ""), 99), x[0]),
        )
    ]

    accepted: List[Dict[str, Any]] = []
    book = SymbolRiskBook()
    peak_sym = peak_sec = peak_port = 0.0
    eff_max_total_r = max_total_r if max_total_r is not None else (5.0 if scheme == "A5_3Tier_RiskBudget" else None)

    for st in ordered:
        e_ts = _close_ts(st)
        sym = str(st.get("sym") or st.get("symbol") or "UNKNOWN")
        sec = str(st.get("sector") or get_symbol_sector(sym))
        utf = str(st.get("micro_tf") or "60m")
        is_small = utf in ("30m", "15m", "10m", "5m")

        w = (0.35 if is_small else 0.65) if scheme in ("A4_ProbeScale_035_065", "A5_3Tier_RiskBudget") else 1.0

        book.release_expired_before(e_ts)
        unbe_all = [
            o
            for o in book.active_positions
            if not (o.get("breakeven_close_ts") is not None and int(o["breakeven_close_ts"]) < e_ts)
        ]
        unbe_sym = [o for o in unbe_all if (o.get("sym") or o.get("symbol")) == sym]
        unbe_sec = [o for o in unbe_all if o.get("sector") == sec]

        cur_sym_r = sum(float(o["weight_r"]) for o in unbe_sym)
        cur_sec_r = sum(float(o["weight_r"]) for o in unbe_sec)
        cur_port_r = sum(float(o["weight_r"]) for o in unbe_all)

        admit = False
        if scheme == "A0_K1_1R":
            admit = (len(unbe_sym) < 1) and ((cur_sym_r + w) <= max_sym_r + 1e-3)
            if admit and eff_max_total_r is not None:
                admit = (cur_port_r + w) <= eff_max_total_r + 1e-3
        elif scheme == "A4_ProbeScale_035_065":
            admit = (cur_sym_r + w) <= max_sym_r + 1e-3
            if admit and eff_max_total_r is not None:
                admit = (cur_port_r + w) <= eff_max_total_r + 1e-3
        elif scheme == "A5_3Tier_RiskBudget":
            port_cap = eff_max_total_r if eff_max_total_r is not None else 5.0
            admit = (
                ((cur_sym_r + w) <= max_sym_r + 1e-3)
                and ((cur_sec_r + w) <= max_sec_r + 1e-3)
                and ((cur_port_r + w) <= port_cap + 1e-3)
            )

        if admit:
            x_ts = st.get("exit_close_ts")
            if x_ts is None:
                x_ts = int(st["exit_ts"]) + TF_SECONDS.get(utf, 3600)
            be_ts = st.get("breakeven_close_ts")
            if be_ts is None and st.get("breakeven_ts") is not None:
                be_ts = int(st["breakeven_ts"]) + TF_SECONDS.get(utf, 3600)
            tr_copy = {
                **st,
                "sym": sym,
                "symbol": sym,
                "sector": sec,
                "entry_close_ts": e_ts,
                "exit_close_ts": int(x_ts),
                "breakeven_close_ts": int(be_ts) if be_ts is not None else None,
                "weight_r": w,
            }
            accepted.append(tr_copy)
            book.open_position(tr_copy)
            peak_sym = max(peak_sym, cur_sym_r + w)
            peak_sec = max(peak_sec, cur_sec_r + w)
            peak_port = max(peak_port, cur_port_r + w)

    return accepted, {
        "peak_sym_unbe_r": round(peak_sym, 2),
        "peak_sec_unbe_r": round(peak_sec, 2),
        "peak_port_unbe_r": round(peak_port, 2),
        "independent_symbol_releases_count": len(book.release_events),
    }


def compute_r_metrics(
    trades: List[Dict[str, Any]],
    *,
    split_ts: Optional[int] = None,
) -> Dict[str, Any]:
    """Compute classic R metrics + 1-tick & 2-tick net R metrics (zero hardcoded 2026 constants)."""
    if split_ts is not None:
        split_ts, _ = guard_cutoff_shanghai(split_ts, context="compute_r_metrics.split_ts")

    if not trades:
        base: Dict[str, Any] = {
            "n": 0,
            "sumR": 0.0,
            "avgR": 0.0,
            "pfR": 0.0,
            "win": 0.0,
            "maxDD_R": 0.0,
            "net_1tick_sumR": 0.0,
            "net_1tick_avgR": 0.0,
            "net_2tick_sumR": 0.0,
            "net_2tick_avgR": 0.0,
            "long_n": 0,
            "long_sumR": 0.0,
            "short_n": 0,
            "short_sumR": 0.0,
        }
        if split_ts is not None:
            base.update({"pre_split_n": 0, "pre_split_sumR": 0.0, "post_split_n": 0, "post_split_sumR": 0.0})
        return base

    n = len(trades)
    rs = [float(t["ret_r"]) for t in trades]
    sum_r = sum(rs)
    avg_r = sum_r / n
    gw = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r < 0))
    pf_r = (gw / gl) if gl > 0 else (99.9 if gw > 0 else 0.0)
    win = sum(1 for r in rs if r > 0) / n

    n1_rs = [
        float(t["net_1tick_r"])
        if "net_1tick_r" in t
        else (float(t["ret_r"]) - float(t.get("cost_1t_r", 0.0)))
        for t in trades
    ]
    n2_rs = [
        float(t["net_2tick_r"])
        if "net_2tick_r" in t
        else (float(t["ret_r"]) - 2.0 * float(t.get("cost_1t_r", 0.0)))
        for t in trades
    ]

    by_exit = sorted(trades, key=lambda x: (int(x.get("exit_ts", 0)), int(x.get("entry_ts", 0))))
    eq = 0.0
    peak = 0.0
    max_dd = 0.0
    for t in by_exit:
        eq += float(t["ret_r"])
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd

    long_trades = [t for t in trades if int(t["side"]) == 1]
    short_trades = [t for t in trades if int(t["side"]) == -1]

    out: Dict[str, Any] = {
        "n": n,
        "sumR": round(sum_r, 2),
        "avgR": round(avg_r, 3),
        "pfR": round(min(pf_r, 99.9), 2),
        "win": round(win * 100, 1),
        "maxDD_R": round(max_dd, 2),
        "net_1tick_sumR": round(sum(n1_rs), 2),
        "net_1tick_avgR": round(sum(n1_rs) / n, 3),
        "net_2tick_sumR": round(sum(n2_rs), 2),
        "net_2tick_avgR": round(sum(n2_rs) / n, 3),
        "long_n": len(long_trades),
        "long_sumR": round(sum(float(t["ret_r"]) for t in long_trades), 2),
        "short_n": len(short_trades),
        "short_sumR": round(sum(float(t["ret_r"]) for t in short_trades), 2),
    }
    if split_ts is not None:
        pre_t = [t for t in trades if int(t["entry_ts"]) < split_ts]
        post_t = [t for t in trades if int(t["entry_ts"]) >= split_ts]
        out.update({
            "pre_split_n": len(pre_t),
            "pre_split_sumR": round(sum(float(t["ret_r"]) for t in pre_t), 2),
            "post_split_n": len(post_t),
            "post_split_sumR": round(sum(float(t["ret_r"]) for t in post_t), 2),
        })
    return out


def compute_comprehensive_metrics(
    trades: List[Dict[str, Any]],
    heat_stats: Optional[Dict[str, Any]] = None,
    ref_mtm_dd: Optional[float] = None,
    min_entry_ts: Optional[int] = None,
    use_rounded4_ret_r: bool = True,
) -> Dict[str, Any]:
    """Compute daily MtM drawdown, Sharpe, and `(symbol, ISO-week)` cluster-robust SE."""
    sub = [t for t in trades if (min_entry_ts is None or int(t["entry_close_ts"]) >= min_entry_ts)]
    if not sub:
        return {
            "n": 0,
            "net2t_avg_r": 0.0,
            "cluster_se_net2": 0.0,
            "net2t_sum_r": 0.0,
            "mtm_dd_net2": 0.0,
            "mtm_sharpe": 0.0,
            "equal_dd_net2t": 0.0,
        }

    n = len(sub)
    raw_rs = [
        float(t.get("ret_r_rounded4", round(float(t["ret_r"]), 4))) if use_rounded4_ret_r else float(t["ret_r"])
        for t in sub
    ]
    c1s = [float(t["cost_1t_r"]) for t in sub]
    ws = [float(t.get("weight_r", 1.0)) for t in sub]

    w_net2 = [(r - 2.0 * c) * w for r, c, w in zip(raw_rs, c1s, ws)]
    unw_net2 = [r - 2.0 * c for r, c in zip(raw_rs, c1s)]
    net2t_sum_r = sum(w_net2)
    net2t_avg_r = sum(unw_net2) / n

    clusters_n2: Dict[Tuple[str, str], List[float]] = defaultdict(list)
    for t, n2_val in zip(sub, unw_net2):
        dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = dt_obj.isocalendar()
        sym_k = str(t.get("sym") or t.get("symbol") or "UNKNOWN")
        clusters_n2[(sym_k, f"{iso_y}-W{iso_w:02d}")].append(n2_val)
    G = len(clusters_n2)
    if G > 1:
        sum_sq = sum((sum(vals) - len(vals) * net2t_avg_r) ** 2 for vals in clusters_n2.values())
        cluster_se_net2 = math.sqrt((G / (G - 1)) * sum_sq / (n * n))
    else:
        cluster_se_net2 = 0.0

    min_day_str = (
        dt.datetime.fromtimestamp(min_entry_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d")
        if min_entry_ts
        else ""
    )
    daily_pnl: Dict[str, float] = defaultdict(float)
    for t in sub:
        w = float(t.get("weight_r", 1.0))
        for d_str, d_val in (t.get("daily_net2t_delta") or {}).items():
            if d_str >= min_day_str:
                daily_pnl[d_str] += float(d_val) * w

    eq_m = pk_m = mtm_dd = 0.0
    d_rets: List[float] = []
    for d_str in sorted(daily_pnl.keys()):
        dr = daily_pnl[d_str]
        d_rets.append(dr)
        eq_m += dr
        pk_m = max(pk_m, eq_m)
        mtm_dd = max(mtm_dd, pk_m - eq_m)

    if len(d_rets) > 1:
        md = sum(d_rets) / len(d_rets)
        sd = math.sqrt(sum((x - md) ** 2 for x in d_rets) / (len(d_rets) - 1))
        mtm_sharpe = (md / sd) * math.sqrt(250.0) if sd > 1e-9 else 0.0
    else:
        mtm_sharpe = 0.0

    target_dd = ref_mtm_dd if ref_mtm_dd is not None else mtm_dd
    eq_dd_net2 = net2t_sum_r * (target_dd / max(mtm_dd, 1e-9)) if mtm_dd > 1e-9 else net2t_sum_r

    return {
        "n": n,
        "net2t_avg_r": round(net2t_avg_r, 3),
        "cluster_se_net2": round(cluster_se_net2, 3),
        "net2t_sum_r": round(net2t_sum_r, 2),
        "mtm_dd_net2": round(mtm_dd, 2),
        "mtm_sharpe": round(mtm_sharpe, 2),
        "equal_dd_net2t": round(eq_dd_net2, 2),
        **(heat_stats or {}),
    }
