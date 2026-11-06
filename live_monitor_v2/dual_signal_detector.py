"""Versioned action-policy adaptation, frozen snapshots and research drafts."""
from __future__ import annotations
import sys
sys.dont_write_bytecode=True
import hashlib
import bisect
import json
import math
from pathlib import Path
PROJECT_ROOT=Path(__file__).resolve().parent.parent
for p in (PROJECT_ROOT,PROJECT_ROOT/"research-ui",PROJECT_ROOT/"e08_backtest"):
    if str(p) not in sys.path:sys.path.insert(0,str(p))
from live_monitor_v2.strategy_policy_v3 import detect_frame, mtf_context, event_decision, apply_action_conflicts, POLICY_VERSION
from quality import gap_before_row, valid_row

MA_PERIODS=[3,5,10,20,35,50,60,120,168]
MA_COLORS=["#6D7C95","#3699B5","#000000","#E52DB7","#FF5400","#C9DDC5","#2D871B","#D2D2F4","#5252EA"]
MA_WIDTHS=[1,2,2,4,3,3,4,2,2]

def prepare_snapshot_ma(bars: list[dict]) -> dict:
    """Causal rolling means; a full-frame cache never changes earlier points."""
    ma={f"MA{p}":[] for p in MA_PERIODS}
    windows={p:[] for p in MA_PERIODS}
    for bar in bars:
        valid=valid_row(bar,research_context=True)
        if not valid or gap_before_row(bar) is True:windows={p:[] for p in MA_PERIODS}
        if not valid:continue
        for p in MA_PERIODS:
            win=windows[p];win.append(float(bar["close"]))
            if len(win)>p:win.pop(0)
            if len(win)==p:ma[f"MA{p}"].append({"time":int(bar["time"]),"value":sum(win)/p})
    return ma

def build_snapshot_dataset(bars: list[dict], *, symbol: str, contract_id: str, name: str, timeframe: str, signal_id: str, ma_cache: dict | None = None) -> dict:
    selected=bars[-300:]
    lower=int(selected[0]["time"]) if selected else 0
    upper=int(selected[-1]["time"]) if selected else 0
    cached=ma_cache if ma_cache is not None else prepare_snapshot_ma(bars)
    ma={}
    for key,points in cached.items():
        a=bisect.bisect_left(points,lower,key=lambda x:x["time"])
        b=bisect.bisect_right(points,upper,key=lambda x:x["time"])
        ma[key]=points[a:b]
    digest=hashlib.sha256(json.dumps(selected,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()[:24]
    return {"contract_id":contract_id,"symbol":symbol,"name":name,"timeframe":timeframe,"source":"Tianqin",
            "dataset_id":f"live_snapshot_v2:{signal_id}:{digest}","bars":selected,"ma":ma,
            "ma_meta":[{"key":f"MA{p}","period":p,"color":c,"width":w} for p,c,w in zip(MA_PERIODS,MA_COLORS,MA_WIDTHS)],
            "snapshot_kind":"causal_signal_confirmation_only","snapshot_bar_count":len(selected),"signal_id":signal_id,"policy_version":POLICY_VERSION}

def _draft(frame: dict, event: dict, item: dict, tf: str) -> dict:
    rows=frame["dataset"]["bars"];t=event["t"];tm=int(rows[t]["time"])
    metrics=event.get("aesthetic_metrics") or {};cand=event.get("candidate") or {}
    s_period=metrics.get("s_period") or cand.get("s_period")
    segments=[]
    pullback=int(metrics.get("s_pullback_len") or 2)
    if s_period:
        source_start=int(rows[max(0,t-max(1,pullback)-1)]["time"])
        visible_start=int(rows[max(0,t-299,t-max(1,pullback)-1)]["time"])
        segments.append({"id":f"v2-s-{s_period}-{tm}","period":int(s_period),"start_time":visible_start,"source_start_time":source_start,"range_clipped_to_snapshot":visible_start!=source_start,"end_time":tm,
                         "annotation_role":"ma_attention","semantic_role":"pullback_end_evidence","note":"机器识别动态S线；待人工复核"+("；真实起点早于冻结范围，图中仅显示可见部分" if visible_start!=source_start else "")})
    elif event.get("e08_metrics"):
        diag=event["e08_metrics"]
        if diag.get("depth_mode")=="shallow_ma3_ma5":
            sync=[3,5]
        else:
            # Variant 6 deep branch verifies MA20 holding and a count
            # increase; it does not guarantee MA5 and MA10 both turn.
            sync=[20]
        for period in sync:
            segments.append({"id":f"v2-sync-{period}-{tm}","period":period,"start_time":int(rows[max(0,t-3)]["time"]),"end_time":tm,
                             "annotation_role":"ma_attention","semantic_role":"pullback_end_evidence","note":"e08浅回调MA3/MA5同步" if sync==[3,5] else "e08深回调已验证MA20守线；其他均线不声明同步，待人工复核"})
    for period in (20,35,60):
        segments.append({"id":f"v2-trend-{period}-{tm}","period":period,"start_time":int(rows[max(0,t-15)]["time"]),"end_time":tm,
                         "annotation_role":"ma_attention","semantic_role":"trend_context","note":"趋势背景证据；待人工复核"})
    return {"purpose":"entry","research_object":"ma","contract_id":item["contract_id"],"symbol":item["symbol"],"timeframe":tf,
            "direction":event["direction"],"main_judgment_time":tm,"entry_time":tm,"entry_price":float(rows[t]["close"]),
            "entry_reference_kind":"signal_bar_close_research_only","outcome":"pending","category":"pending","ma_segments":segments,
            "note":"V2自动研究草稿；信号柱收盘仅为研究参考，非虚拟成交；未验证交易有效性。"}

def signals_from_frame(frame: dict, htf_frame: dict | None, *, item: dict, timeframe: str, lookback_bars: int | None = None) -> list[dict]:
    rows=frame["dataset"]["bars"];n=len(rows)
    out=[]
    if not isinstance(htf_frame,dict) or "dataset" not in htf_frame:htf_frame=None
    for (t,side),event in sorted(frame["events"].items()):
        if lookback_bars is not None and t<n-lookback_bars:continue
        if not valid_row(rows[t],research_context=True) or rows[t].get("bar_close_time") is None:continue
        mtf=mtf_context(frame,htf_frame,t,side)
        decision=event_decision(frame,event,mtf)
        actionable=decision["actionable"]
        reasons=decision["veto_reasons"]
        source=decision["engine_source"]
        if not event["a_action"] and not event["b_action"] and event.get("e08_metrics") and not event.get("candidate"):
            source="e08_adaptive"
        tm=int(rows[t]["time"])
        raw=f"{POLICY_VERSION}|{item['symbol']}|{timeframe}|{tm}|{event['direction']}"
        sid="v2_"+hashlib.sha256(raw.encode()).hexdigest()[:32]
        am={**event.get("aesthetic_metrics",{})}
        am.setdefault("raw_score",event.get("raw_score",0.))
        am.setdefault("v5_score",event.get("a_score",0.))
        out.append({"signal_id":sid,"symbol":item["symbol"],"contract_id":item["contract_id"],"name":item["name"],"timeframe":timeframe,
                    "direction":event["direction"],"direction_cn":"做多" if side==1 else "做空","signal_time":tm,
                    "signal_source_time":rows[t].get("source_time"),"signal_close_time":rows[t]["bar_close_time"],
                    "signal_close_method":rows[t].get("bar_close_method"),"signal_close":float(rows[t]["close"]),
                    "policy_version":POLICY_VERSION,"primary_engine":decision["primary_engine"],
                    "raw_a_action":bool(event["a_action"]),"raw_b_action":bool(event["b_action"]),
                    "engine_source":source,"tier":"tier1_action" if actionable else "tier2_watch","veto_reasons":sorted(set(reasons)),
                    "aesthetic_metrics":am,"e08_metrics":event.get("e08_metrics",{}),"mtf_context":mtf,
                    "atr14":frame["prep"]["A"][t],"prefilled_sample_draft":_draft(frame,event,item,timeframe),
                    "snapshot_provenance":{key:value for key,value in frame["dataset"].items() if key not in {"bars","ma","ma_meta","symbol","name","contract_id","timeframe","dataset_id"}},
                    "research_only":True,"dataset_admission":frame["dataset"].get("research_admission"),"review_flags":frame["dataset"].get("review_flags",[])})
    return apply_action_conflicts(out)

def evaluate_dataset(dataset: dict, resources: dict, htf_dataset: dict | None = None, lookback_bars: int = 1) -> list[dict]:
    frame=detect_frame(dataset,resources,include_watch=True)
    htf=detect_frame(htf_dataset,resources,include_watch=True) if htf_dataset else None
    ds=frame["dataset"];item={k:ds.get(k,ds.get("symbol","")) for k in ("symbol","contract_id","name")}
    return signals_from_frame(frame,htf,item=item,timeframe=ds["timeframe"],lookback_bars=lookback_bars)
