"""Next executable open simulator; shared risk constants with isolated V2."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True
from typing import Any

HARD_STOP_PCT = 0.05
PROFIT_ACTIVATION_PCT = 0.02
PROFIT_RETAIN_FRACTION = 0.5
EXIT_MODE = "default_plus_ma3x5_causal_clock"


def summarize(trades: list[dict[str, Any]], cost_bps: float = 0) -> dict[str, Any]:
    """Per-trade normalized-price ratios, not currency/account-level P&L."""
    returns=[t["return_pct"]-cost_bps/10000 for t in trades]
    wins=[v for v in returns if v>0];losses=[v for v in returns if v<0]
    gw=sum(wins);gl=-sum(losses);n=len(returns)
    return {"count":n,"long_count":sum(t["s"]==1 for t in trades),
            "short_count":sum(t["s"]==-1 for t in trades),
            "win_rate":len(wins)/n if n else 0,"avg_ret_pct":sum(returns)/n if n else 0,
            "sum_ret_pct":sum(returns),"gross_profit_return":gw,"gross_loss_return":gl,
            "profit_factor":gw/gl if gl else None,
            "payoff_ratio":(gw/len(wins))/(gl/len(losses)) if wins and losses else None,
            "profit_factor_status":"defined" if gl else "no_losses" if n else "no_trades",
            "roundtrip_cost_bps":cost_bps,"break_even_cost_bps":sum(returns)/n*10000 if n else None}


def simulate(frame: dict[str, Any], signals: list[dict[str, Any]]) -> dict[str, Any]:
    """Identical long/short mirrors, no terminal-close liquidation fallback.

    Gaps/invalid bars end exposure as unresolved, never at a fabricated fill.
    Stops active at bar open use only previously completed bar extrema. Close
    retrace/cross exits wait for a later executable open, even if conservative
    native clock bounds skip a nominal adjacent bar.
    """
    p=frame["prep"];rows=frame["dataset"]["bars"];n=len(rows)
    by_bar={}
    for sig in signals:by_bar.setdefault(sig["t"],[]).append(sig)
    closed=[];unresolved=[];pending=[];cancelled=[];ignored=0;conflicts=0
    t=0
    def tradable(i):
        return p["valid"][i] and not p["resets"][i] and rows[i].get("bar_open_time") is not None and p["O"][i]>0
    def next_open(after,known):
        if known is None:return None,"unknown_signal_clock"
        for k in range(after+1,n):
            # Missing prices destroy the pending execution chain. Never hop
            # across the boundary to manufacture a later successful fill.
            if not p["valid"][k] or p["resets"][k]:return None,"gap_or_invalid_before_fill"
            if tradable(k) and rows[k]["bar_open_time"]>=known:return k,None
        return None,"no_later_executable_open"
    while t<n:
        ss=by_bar.get(t,[])
        if not ss:t+=1;continue
        if len(ss)!=1:conflicts+=1;t+=1;continue
        sig=ss[0];s=sig["s"];known=rows[t]["bar_close_time"]
        ent,entry_error=next_open(t,known)
        if ent is None:
            record={"sig_bar":t,"s":s,"reason":entry_error}
            (pending if entry_error=="no_later_executable_open" else cancelled).append(record)
            t+=1;continue
        entry=p["O"][ent];peak=0.;mae=0.;out=None;reason=None;scheduled=None;scheduled_reason=None;out_kind=None
        for j in range(ent,n):
            if not p["valid"][j] or p["resets"][j]:
                reason="unresolved_gap_or_invalid";break
            if scheduled is not None and j==scheduled:
                out=(j,p["O"][j]);reason=scheduled_reason;out_kind="bar_open";break
            stop_ret=-HARD_STOP_PCT if peak<PROFIT_ACTIVATION_PCT else max(0.,PROFIT_RETAIN_FRACTION*peak)
            stop=entry*(1+s*stop_ret)
            adverse=p["L"][j] if s==1 else p["H"][j]
            if s*(adverse-stop)<=0:
                price=p["O"][j] if s*(p["O"][j]-stop)<=0 else stop
                out=(j,price);reason="stop_-5pct" if stop_ret<0 else "profit_retrace_50pct"
                out_kind="bar_open" if price==p["O"][j] else "intrabar_stop_interval";break
            fav=p["H"][j] if s==1 else p["L"][j]
            peak=max(peak,s*(fav-entry)/entry);mae=min(mae,s*(adverse-entry)/entry)
            close_ret=s*(p["C"][j]-entry)/entry
            retrace=peak>=PROFIT_ACTIVATION_PCT and close_ret<=PROFIT_RETAIN_FRACTION*peak
            m3=p["M"][3];m5=p["M"][5]
            cross=j>0 and all(a is not None for a in (m3[j],m5[j],m3[j-1],m5[j-1])) and s*(m3[j-1]-m5[j-1])>=0 and s*(m3[j]-m5[j])<0
            if retrace or cross:
                if scheduled is None:
                    scheduled,exit_error=next_open(j,rows[j]["bar_close_time"])
                    scheduled_reason="profit_retrace_50pct" if retrace else "ma3_cross_ma5"
                    if scheduled is None:
                        reason=("unresolved_gap_before_exit" if exit_error=="gap_or_invalid_before_fill" else "pending_exit_"+scheduled_reason)
        record={"sig_bar":t,"entry_bar":ent,"s":s,"direction":"LONG" if s==1 else "SHORT",
                "sig_time":rows[t]["time"],"signal_close_time":known,"entry_time":rows[ent]["bar_open_time"],
                "entry_price":entry,"mfe_pct":peak,"mae_pct":mae,
                "engine_source":sig.get("engine_source"),"a_score":sig.get("a_score"),
                "mtf_context":sig.get("mtf_context",{}),"symbol":frame["dataset"].get("symbol"),
                "timeframe":frame["dataset"]["timeframe"]}
        if out is None:
            unresolved.append({**record,"reason":reason or "open_at_end_of_data"})
            ignored+=sum(len(v) for k,v in by_bar.items() if k>t)
            break
        ex,price=out
        closed.append({**record,"exit_bar":ex,"exit_time":rows[ex]["bar_open_time"] if out_kind=="bar_open" else None,
                       "exit_time_kind":out_kind,"exit_time_interval":[rows[ex]["bar_open_time"],rows[ex]["bar_close_time"]],
                       "exit_price":price,"hold_bars":ex-ent+1,"exit_reason":reason,
                       "return_pct":s*(price-entry)/entry})
        ignored+=sum(len(v) for k,v in by_bar.items() if t<k<ex)
        t=max(t+1,ex)
    return {"trades":closed,"pending_entries":pending,"cancelled_entries":cancelled,"unresolved_positions":unresolved,
            "signals_ignored_during_position":ignored,"direction_conflicts_skipped":conflicts}
