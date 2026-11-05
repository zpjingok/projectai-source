"""Shared causal research detector for the isolated V2 and five-mode experiment.

No persistent cache, training, source edits, service calls or production writes.
All normalized epochs here are UTC; the source ``time`` remains the existing
Shanghai-wall-clock plotting coordinate and must not be used for MTF joins.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import math
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research-ui"))
sys.path.insert(0, str(ROOT / "e08_backtest"))
import data_adapter
from aesthetic import candidates, features, k_evidence, scorer
from engine import E08Params, prepare_series
from quality import gap_before_row, valid_row, research_admission
from run_p_fixed_comparison import compute_fixed_variants
from scorer_v5 import score_v5

TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
HTF_MAP = {"5m": "60m", "10m": "60m", "15m": "240m", "30m": "240m"}
SHANGHAI = ZoneInfo("Asia/Shanghai")
ENGINE_VERSION = "dual-engine-research/v1"


def epoch(value: Any, *, wall_numeric: bool = False) -> int | None:
    if value is None or value == "": return None
    try:
        if isinstance(value, (int, float)):
            return int(value) - (28800 if wall_numeric else 0)
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None: dt = dt.replace(tzinfo=SHANGHAI)
        return int(dt.timestamp())
    except (TypeError, ValueError, OverflowError):
        return None


def normalize_dataset(dataset: dict[str, Any]) -> dict[str, Any]:
    """Add defensible close timestamps without changing source records.

    Explicit provider/aggregator bar_end wins. Native intraday start+duration
    is a conservative bound (240m can therefore be delayed across a break).
    Native daily closes at 15:00 Shanghai on trading_date; all selected China
    futures and SSE index day sessions finish at 15:00 in source metadata.
    Historical session templates remain unaudited: research-only admission.
    """
    tf = dataset["timeframe"]
    rows = []
    for original in dataset.get("bars", []):
        row = dict(original)
        start = epoch(row.get("bar_start")) or epoch(row.get("source_time"))
        if start is None and row.get("timestamp_ns"):
            start = int(int(row["timestamp_ns"]) // 1_000_000_000)
        if start is None: start = epoch(row.get("time"), wall_numeric=True)
        end = epoch(row.get("bar_end") or row.get("bar_close_time"))
        method = "explicit_bar_end" if row.get("bar_end") else row.get("bar_close_method","explicit_bar_end")
        if end is None and start is not None and tf.endswith("m") and tf[:-1].isdigit():
            end = start + int(tf[:-1]) * 60
            method = "native_start_plus_duration_conservative"
        elif end is None and tf == "1d" and row.get("trading_date"):
            end = epoch(str(row["trading_date"])[:10] + "T15:00:00+08:00")
            method = "trading_date_day_session_close_15h"
        if start is None or end is None or end <= start:
            method = "unknown_or_invalid_clock"
            end = None
        row.update(bar_open_time=start, bar_close_time=end, bar_close_method=method)
        if not valid_row(row,research_context=True):
            row["_load_quality_error"]=row.get("_load_quality_error") or "dual_local_invalid_row"
        rows.append(row)
    out = {**dataset, "bars": rows}
    out["clock_audit"] = dict(Counter(r["bar_close_method"] for r in rows))
    admission=research_admission(out)
    # Whole-dataset OHLC diagnostics are retained for audit, but a damaged
    # future suffix must not retroactively revoke an earlier valid signal.
    # Row-local invalidity resets both feature engines at that actual bar.
    static_reasons=[r for r in admission["blocking_reasons"] if r!="required_ohlc_invalid"]
    out["research_admission"]={**admission,"allowed":not static_reasons,
                               "blocking_reasons":static_reasons,
                               "full_dataset_diagnostics":admission["blocking_reasons"]}
    return out


def load_dataset(project: Path, symbol: str, tf: str, contract_id: str | None = None) -> dict[str, Any]:
    ds = data_adapter.bars(Path(project), symbol, tf, contract_id=contract_id or f"tianqin:{symbol}", copy_result=True)
    return normalize_dataset(ds)


def load_resources(project: Path = ROOT) -> dict[str, Any]:
    project = Path(project)
    paths = sorted((project / "strategy-research-v2/AES-审美复核/models").glob("all-*.json"),
                   key=lambda p: (p.stat().st_mtime_ns, p.name))
    if not paths: raise FileNotFoundError("No all-level aesthetic model")
    path = paths[-1]
    model = json.loads(path.read_text(encoding="utf-8"))
    if not scorer.compatible_model(model): raise ValueError("Unsupported aesthetic model")
    return {"model": model, "model_path": str(path.relative_to(project)),
            "model_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "k_bundle": k_evidence.templates_for(project), "project": project}


def _e08_env(p: dict[str, Any], t: int, s: int, params: E08Params) -> dict[str, Any] | None:
    """Diagnostic only: same pre-trigger predicates as existing variant 6.

    Action truth comes exclusively from compute_fixed_variants, including its
    one-signal-per-episode latch. Do not turn this environment into an entry.
    """
    if p["contig_run"][t] < 120: return None
    A = p["A"]; M = p["M"]; C = p["C"]
    if not A[t] or not all(M[k][t] is not None for k in (3,5,10,20,35,60)): return None
    at = A[t]
    if not (s*(M[20][t]-M[35][t])>0 and s*(M[35][t]-M[60][t])>0
            and s*(M[35][t]-M[35][t-5])/at >= params.slope_min
            and s*(M[60][t]-M[60][t-5])/at >= params.slope_min): return None
    if any(not A[i] or A[i]<=0 or M[5][i] is None or M[20][i] is None for i in range(t-60,t+1)):return None
    E = {i:s*(M[5][i]-M[20][i])/A[i] for i in range(t-60,t+1)}
    peak = max(range(t-60,t), key=lambda i:(E[i],i)); P=E[peak]
    if P < 1 or peak >= t-1 or not all(s*(M[20][i]-M[35][i])>=0 for i in range(peak+1,t+1)): return None
    trough=min(range(peak+1,t),key=lambda i:(E[i],-i)); phi=E[trough]/P
    if phi>0.5 or trough-peak<2:return None
    W=lambda i:s*(M[5][i]-M[20][i])
    if (W(t)-W(t-1))/A[t-1]<=0 or (W(t)-min(W(i) for i in range(t-3,t)))/A[t-1]<0.15:return None
    U=lambda i,periods:sum(s*(M[k][i]-M[k][i-1])>0 for k in periods)
    ps5=(5,10,20,35,60);ps6=(3,5,10,20,35,60)
    S5=U(t,ps5)-min(U(i,ps5) for i in range(t-3,t))
    S6=U(t,ps6)-min(U(i,ps6) for i in range(t-3,t))
    sync_shallow=S6>=2 and s*(M[3][t]-M[3][t-1])>0 and s*(M[5][t]-M[5][t-1])>0
    first={}
    for k in (10,20,35,60):
        for i in range(peak+1,t):
            low=p["L"][i] if s==1 else -p["H"][i]
            if low<=s*M[k][i]+0.25*A[i]:first[k]=i;break
    j=max(first) if first else None
    anchor=20 if j is None else j
    old_hold=j in (None,10,20) and all(s*(C[i]-M[anchor][i])>=-0.25*A[i] for i in range(first.get(anchor,peak+1),t))
    high=lambda i:p["H"][i] if s==1 else -p["L"][i]
    tau_h=max(range(peak,t),key=lambda i:(high(i),i))
    new_hold=s*(C[t]-M[20][t])>0 and all(s*(C[i]-M[20][i])>=-0.25*A[i] for i in range(max(peak+1,tau_h),t))
    shallow=sync_shallow and old_hold; deep=S5>=2 and new_hold
    if not(shallow or deep):return None
    return {"depth_mode":"shallow_ma3_ma5" if shallow else "deep_hold_ma20_original_sync",
            "S_t":S6 if shallow else S5,"phi_t":phi,"E_t":E[t],"tau_p":peak,"j_star":j,
            "shallow_branch":shallow,"deep_branch":deep}


def detect_frame(dataset: dict[str, Any], resources: dict[str, Any], include_watch: bool = True) -> dict[str, Any]:
    ds = normalize_dataset(dataset)
    rows=ds["bars"];p=prepare_series(rows);n=p["n"]
    model=resources["model"];bundle=resources["k_bundle"]
    events:dict[tuple[int,int],dict[str,Any]]={}
    consec={1:[0]*n,-1:[0]*n}
    for s in (1,-1):
        run=0
        for i,r in enumerate(rows):
            if gap_before_row(r) is True or not p["valid"][i]:run=0
            run=run+1 if p["valid"][i] and s*(p["C"][i]-p["O"][i])>0 else 0
            consec[s][i]=run
    def base(t,s):
        return events.setdefault((t,s),{"t":t,"s":s,"direction":"long" if s==1 else "short",
            "a_action":False,"b_action":False,"a_score":0.0,"raw_score":0.0,"max_observation_score":0.0,
            "aesthetic_metrics":{},"e08_metrics":{},"veto_reasons":[],"candidate":None})
    # The generator's existing causal event and dedup policy is preserved.
    cands=candidates.dataset_candidates(ds)
    context=None;sim_cache={}; scored=0
    for c in cands:
        t=int(c["index"]);s=1 if c["direction"]=="long" else -1
        if not valid_row(rows[t],research_context=True) or rows[t]["bar_close_time"] is None:continue
        bc={k:rows[t][k] for k in ("open","high","low","close")}
        bc.update(atr=p["A"][t],consec_same_color_bars=consec[s][t])
        # V4 support_similarity has a nonnegative coefficient, so setting it
        # to 1 is a valid upper bound. Assert rather than silently assuming.
        if "support_similarity" in model["columns"] and model["weights"][model["columns"].index("support_similarity")]<0:
            raise ValueError("Negative support coefficient invalidates safe pruning")
        upper=score_v5(model,{**c,"support_similarity":1.0},bc)
        if upper["v5_score"]<0.8 and upper["raw_score"]<0.85:continue
        key=(t,s)
        if key not in sim_cache:
            if context is None:context=k_evidence.prepare_context(ds)
            sim_cache[key]=float(k_evidence.enrich_candidate(c,ds,bundle,context=context).get("support_similarity") or 0.0)
        cf={**c,"support_similarity":sim_cache[key]};m=score_v5(model,cf,bc);scored+=1
        if m["v5_score"]<0.8 and m["raw_score"]<0.85:continue
        e=base(t,s)
        # Prefer eligible dynamic S over an ineligible line with a higher
        # observation score. Keep best raw score for watch-tier diagnostics.
        rank=(bool(m["actionable"]),m["v5_score"])
        current=e.get("_rank",(False,-1.0))
        e["raw_score"]=max(e["raw_score"],m["raw_score"])
        e["max_observation_score"]=max(e["max_observation_score"],m["v5_score"])
        if rank>current:
            e.update(_rank=rank,a_score=m["v5_score"],a_action=m["actionable"] and m["v5_score"]>=0.85,
                     aesthetic_metrics=m,candidate=cf,veto_reasons=list(m["veto_reasons"]))
    for s in (1,-1):
        found=compute_fixed_variants(p,s,E08Params())["signals"]["6_adaptive_depth_sync"]
        for sig in found:
            t=sig["t"]
            if rows[t]["bar_close_time"] is None or gap_before_row(rows[t]) is True:continue
            e=base(t,s);diag=_e08_env(p,t,s,E08Params()) or {}
            e.update(b_action=True,e08_metrics={**sig,**diag,"legacy_signal_S_t":sig.get("S_t"),"k_type":sig.get("k_type")})
        if include_watch:
            for t in range(n):
                diag=_e08_env(p,t,s,E08Params())
                if diag is not None and not events.get((t,s),{}).get("b_action"):
                    e=base(t,s);e["e08_metrics"]=diag
                    e["veto_reasons"].append("e08_environment_without_new_trigger_or_episode_latched")
    # Highway structural context uses an explicit fixed MA10 S reference.
    # Longer MA count/order exactly use aesthetic.features' definitions.
    fp=features.prepare(rows)
    highway={s:features.compute(fp,"long" if s==1 else "short",10) for s in (1,-1)}
    recent={1:[], -1:[]}
    states=[]
    for t,r in enumerate(rows):
        state={}
        for s in (1,-1):
            if gap_before_row(r) is True or not p["valid"][t]:recent[s]=[]
            e=events.get((t,s),{})
            if e.get("max_observation_score",0)>=0.8:recent[s].append(t)
            recent[s]=[i for i in recent[s] if i>=t-7]
            f=highway[s][t] or {}
            ready=t>=3 and p["M"][20][t] is not None and p["M"][20][t-3] is not None and p["contig_run"][t]>=23
            slope=ready and s*(p["M"][20][t]-p["M"][20][t-3])>0
            c1=bool(ready and recent[s] and slope)
            c2=bool(ready and f.get("trend_count",0)>=3 and f.get("trend_order_ratio",0)>=0.8 and s*(p["C"][t]-p["M"][20][t])>=0)
            admitted=ds["research_admission"]["allowed"] and not ds.get("stale_parent_versions")
            state[s]={"aligned":bool((c1 or c2) and admitted),"recent_a_signal":c1,"structural_trend":c2,
                      "aesthetic_score":max((events[(i,s)]["max_observation_score"] for i in recent[s]),default=0.0),
                      "trend_count":f.get("trend_count",0),"trend_order_ratio":f.get("trend_order_ratio",0),
                      "ma20_slope_same":bool(slope),"ready":bool(ready)}
        states.append(state)
    for (t,s),e in list(events.items()):
        if not (e["a_action"] or e["b_action"] or include_watch and (e["raw_score"]>=0.85 or e["e08_metrics"])):
            del events[(t,s)];continue
        e.pop("_rank",None)
        e["engine_source"]="double_resonance" if e["a_action"] and e["b_action"] else "e08_adaptive" if e["b_action"] else "aesthetic_sweet" if e["a_action"] else "e08_adaptive" if e["e08_metrics"] else "aesthetic_sweet"
        e["tier"]="tier1_action" if e["a_action"] or e["b_action"] else "tier2_watch"
        if e["raw_score"]>=0.85 and not e["a_action"] and e["a_score"]<0.85:
            e["veto_reasons"].append("v5_score_below_action_threshold")
        e["bar_close_time"]=rows[t]["bar_close_time"]
        if not ds["research_admission"]["allowed"] or ds.get("stale_parent_versions"):
            e.update(a_action=False,b_action=False,tier="tier2_watch")
            e["veto_reasons"].append("dataset_not_admitted_or_stale")
    return {"dataset":ds,"prep":p,"events":events,"highway":states,
            "close_times":[r["bar_close_time"] for r in rows],
            "stats":{"bars":n,"candidates":len(cands),"scored_candidates":scored,"k_pairs":len(sim_cache)}}


def mtf_context(frame: dict[str, Any], htf_frame: dict[str, Any] | None,
                index: int, side: int) -> dict[str, Any]:
    tf=frame["dataset"]["timeframe"];htf=HTF_MAP.get(tf)
    if htf is None:
        return {"htf_timeframe":None,"htf_aligned":True,"status":"not_required_large_timeframe"}
    missing={"htf_timeframe":htf,"htf_aligned":False,"status":"missing_or_unready_highway"}
    if htf_frame is None:return missing
    close=frame["close_times"][index]
    if close is None:return missing
    pairs=htf_frame.get("_close_pairs")
    if pairs is None:
        pairs=sorted((c,i) for i,c in enumerate(htf_frame["close_times"]) if c is not None)
        htf_frame["_close_pairs"]=pairs
    j=bisect.bisect_right(pairs,(close,10**12))-1
    if j<0:return missing
    known,i=pairs[j];st=htf_frame["highway"][i];a=st[side];opp=st[-side]
    # Reject ambiguity: both directional structural contexts can coexist
    # because the original count ignores non-trending MAs.
    aligned=bool(a["aligned"] and not opp["aligned"])
    return {"htf_timeframe":htf,"htf_index":i,"htf_close_time":known,
            "small_close_time":close,"htf_aligned":aligned,
            "htf_trend_dir":"long" if st[1]["aligned"] and not st[-1]["aligned"] else "short" if st[-1]["aligned"] and not st[1]["aligned"] else "ambiguous" if a["aligned"] else "neutral",
            "htf_aesthetic_score":a["aesthetic_score"],"status":"ready" if a["ready"] else "unready",
            "same_direction":a,"opposite_direction":opp,
            "htf_bar_close_method":htf_frame["dataset"]["bars"][i]["bar_close_method"]}
