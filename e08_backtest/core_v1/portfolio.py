"""Portfolio position filtering (`Safe_Pyramiding`, `Single_Pos`, cross-timeframe shared account),
cost-adjusted R metrics, daily mark-to-market (MtM) drawdown, and `(symbol, week)` cluster-robust SE.

Strictly obeys CORE_V1_SPEC.md:
- Signal generation (`features.py`) and account/position gating (`portfolio.py`) are decoupled.
- Cross-timeframe shared accounts sort strictly by bar CLOSE timestamp (`entry_close_ts = open_ts + tf_sec`),
  with `QUALITY_PRIO` tie-breaking when two pairs on the same symbol close at the exact same second.
- Enforces per-symbol unprotected exposure (`<= max_sym_r` / `K=1`) and total account unprotected
  exposure (`<= max_total_r`).
"""
from __future__ import annotations

from collections import defaultdict
import datetime as dt
import math
from typing import Any

from .data import get_symbol_sector
from .timeline import QUALITY_PRIO, TF_SECONDS

CUT_2026_07 = 1782864000  # 2026-07-01 00:00:00 UTC


def filter_trades_by_gate(
    trades: list[dict[str, Any]],
    *,
    small_min_stop_ticks: float = 0.0,
    skip_counter_river: str = "none",
) -> list[dict[str, Any]]:
    """Filter candidate signals/trades by small-TF stop thickness (`stop_ticks >= small_min_stop_ticks`)
    and macro river state (`none` / `surge` / `all`).

    For active Run 48 mainline `S3_K1_Stop14t_NoCRAll`:
      `small_min_stop_ticks = 14.0`, `skip_counter_river = "all"`.
    """
    out: list[dict[str, Any]] = []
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
    simulated_trades: list[dict[str, Any]],
    mode: str = "Safe_Pyramiding",
    *,
    small_min_stop_ticks: float = 0.0,
    skip_counter_river: str = "none",
) -> list[dict[str, Any]]:
    """Single-slot (per symbol × pair) position gating matching `Run 48/run.py:filter_portfolio_mode`
    and `live_monitor/run_strategy_adapter.py`.

    Modes:
      - `"Safe_Pyramiding"`: admits a new signal only if all currently active positions on this slot
        have already armed breakeven on a prior bar (`breakeven_idx is not None and breakeven_idx < entry_idx`).
      - `"Single_Pos"`: admits a new signal only if no position is currently active on this slot.
      - `"Blind_Overlap"`: admits all signals without position gating.
    """
    cands = filter_trades_by_gate(
        simulated_trades,
        small_min_stop_ticks=small_min_stop_ticks,
        skip_counter_river=skip_counter_river,
    )
    accepted: list[dict[str, Any]] = []
    active_by_slot: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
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
    all_pair_sims: list[dict[str, Any]],
    mode: str = "Safe_Pyramiding",
) -> dict[str, Any]:
    """Per-symbol cross-timeframe unified account matching `Run 48/run.py:filter_unified_multitf_account`
    (expects trades whose `entry_ts`/`exit_ts`/`breakeven_ts` have been shifted to bar close via
    `shift_trades_to_bar_close`, or uses `entry_close_ts` if present).
    """
    pair_prio = {"240m->60m": 0, "120m->60m": 1, "120m->30m": 2, "60m->15m": 3, "120m->10m": 4, "60m->10m": 5}
    sorted_sims = sorted(all_pair_sims, key=lambda x: (int(x["entry_ts"]), pair_prio.get(x.get("pair", ""), 9)))

    accepted: list[dict[str, Any]] = []
    active: list[dict[str, Any]] = []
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
    trades: list[dict[str, Any]],
    scheme: str = "A0_K1_1R",
    *,
    small_min_stop_ticks: float = 0.0,
    skip_counter_river: str = "none",
    max_sym_r: float = 1.0,
    max_sec_r: float = 2.0,
    max_total_r: float | None = None,
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    """Cross-timeframe and cross-symbol account gating sorted strictly by bar CLOSE timestamp (`entry_close_ts`).

    Matches `Run 48/run.py:filter_risk_budget_portfolio_v51` 100%, while also allowing an explicit
    `max_total_r` cap on `A0_K1_1R` when testing portfolio-wide total risk limits (Test 15):
      - `"A0_K1_1R"`: active mainline `K=1` per symbol (at most 1 un-breakeven position per symbol,
        each weighted `1.0R`, so simultaneous 15m and 60m signals on the same symbol only ever admit the
        higher-priority 60m signal; if `max_total_r` is set, also enforces `cur_port_r + 1.0 <= max_total_r`).
      - `"A4_ProbeScale_035_065"`: small-TF (`<=30m`) `0.35R`, large-TF (`60m`) `0.65R`, per-symbol `<= 1.0R`.
      - `"A5_3Tier_RiskBudget"`: small-TF `0.35R`, large-TF `0.65R`, per-symbol `<= 1.0R`, per-sector `<= 2.0R`,
        total account `<= 5.0R` (or `max_total_r`).
    """
    filtered_cands = filter_trades_by_gate(
        trades,
        small_min_stop_ticks=small_min_stop_ticks,
        skip_counter_river=skip_counter_river,
    )

    def _close_ts(t: dict[str, Any]) -> int:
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

    accepted: list[dict[str, Any]] = []
    active_all: list[dict[str, Any]] = []
    peak_sym = peak_sec = peak_port = 0.0
    eff_max_total_r = max_total_r if max_total_r is not None else (5.0 if scheme == "A5_3Tier_RiskBudget" else None)

    for st in ordered:
        e_ts = _close_ts(st)
        sym = st.get("sym") or st.get("symbol") or "UNKNOWN"
        sec = st.get("sector") or get_symbol_sector(sym)
        utf = st.get("micro_tf") or "60m"
        is_small = utf in ("30m", "15m", "10m", "5m")

        w = (0.35 if is_small else 0.65) if scheme in ("A4_ProbeScale_035_065", "A5_3Tier_RiskBudget") else 1.0

        active_all = [o for o in active_all if int(o["exit_close_ts"]) >= e_ts]
        unbe_all = [
            o
            for o in active_all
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
            active_all.append(tr_copy)
            peak_sym = max(peak_sym, cur_sym_r + w)
            peak_sec = max(peak_sec, cur_sec_r + w)
            peak_port = max(peak_port, cur_port_r + w)

    return accepted, {
        "peak_sym_unbe_r": round(peak_sym, 2),
        "peak_sec_unbe_r": round(peak_sec, 2),
        "peak_port_unbe_r": round(peak_port, 2),
    }


def compute_r_metrics(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute classic R metrics + 1-tick & 2-tick net R metrics matching `Run 48/run.py:compute_r_metrics`."""
    if not trades:
        return {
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
            "pre2607_n": 0,
            "pre2607_sumR": 0.0,
            "post2607_n": 0,
            "post2607_sumR": 0.0,
            "long_n": 0,
            "long_sumR": 0.0,
            "short_n": 0,
            "short_sumR": 0.0,
        }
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

    pre_trades = [t for t in trades if int(t["entry_ts"]) < CUT_2026_07]
    post_trades = [t for t in trades if int(t["entry_ts"]) >= CUT_2026_07]
    long_trades = [t for t in trades if int(t["side"]) == 1]
    short_trades = [t for t in trades if int(t["side"]) == -1]

    return {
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
        "pre2607_n": len(pre_trades),
        "pre2607_sumR": round(sum(float(t["ret_r"]) for t in pre_trades), 2),
        "post2607_n": len(post_trades),
        "post2607_sumR": round(sum(float(t["ret_r"]) for t in post_trades), 2),
        "long_n": len(long_trades),
        "long_sumR": round(sum(float(t["ret_r"]) for t in long_trades), 2),
        "short_n": len(short_trades),
        "short_sumR": round(sum(float(t["ret_r"]) for t in short_trades), 2),
    }


def compute_comprehensive_metrics(
    trades: list[dict[str, Any]],
    heat_stats: dict[str, float] | None = None,
    ref_mtm_dd: float | None = None,
    min_entry_ts: int | None = None,
    use_rounded4_ret_r: bool = True,
) -> dict[str, Any]:
    """Compute daily MtM drawdown, Sharpe, and Liang-Zeger `(symbol, ISO-week)` cluster-robust SE,
    matching `Run 48/run.py:compute_comprehensive_metrics_v51` 100%.
    """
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

    clusters_n2: dict[tuple[str, str], list[float]] = defaultdict(list)
    for t, n2_val in zip(sub, unw_net2):
        dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = dt_obj.isocalendar()
        sym_k = t.get("sym") or t.get("symbol") or "UNKNOWN"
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
    daily_pnl: dict[str, float] = defaultdict(float)
    for t in sub:
        w = float(t.get("weight_r", 1.0))
        for d_str, d_val in (t.get("daily_net2t_delta") or {}).items():
            if d_str >= min_day_str:
                daily_pnl[d_str] += float(d_val) * w

    eq_m = pk_m = mtm_dd = 0.0
    d_rets: list[float] = []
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
