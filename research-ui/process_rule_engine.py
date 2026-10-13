"""Bounded, causal matcher for research.process-rule/v1."""
from __future__ import annotations
import math, re
from functools import lru_cache
from typing import Any
from quality import valid_row, parse_flag, row_quality, new_diagnostics, count_reason, condition_window_start, window_quality, cached_row_quality
from rule_engine import FEATURES, OPS, _feature, _compare, _finite_number

ENGINE_VERSION = "process-rule-engine/v1.3"
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")

def _validate_conditions(conds, label):
    if not isinstance(conds,list) or not conds or len(conds)>16: raise ValueError(f"{label} must contain 1..16 conditions")
    for i,c in enumerate(conds):
        if not isinstance(c,dict) or set(c)!={"feature","params","op","threshold"}: raise ValueError(f"invalid {label}[{i}]")
        f,p=c["feature"],c["params"]
        if f not in FEATURES: raise ValueError(f"unsupported feature: {f}")
        expected={"ma_spread":{"period","other_period"},"ma_relative_spread":{"period","other_period"},"ma_spread_change":{"period","other_period","lookback"},"ma_spread_window_min":{"period","other_period","window"},"ma_slope":{"period","lookback"},"ma_relative_slope":{"period","lookback"},"ma_pair_slope_min":{"period","other_period","lookback"},"ma_pair_relative_slope_min":{"period","other_period","lookback"},"ma_slope_window_min":{"period","lookback","window"},"ma_curvature":{"period","lookback"},"close_ma_gap":{"period"},"candle_body_ratio":set(),"candle_wick_balance":set()}[f]
        if not isinstance(p,dict) or set(p)!=expected: raise ValueError(f"invalid {label}[{i}].params")
        for k,v in p.items():
            if isinstance(v,bool) or not isinstance(v,int) or not 1<=v<=1000: raise ValueError(f"{label}[{i}].params.{k} must be 1..1000")
        if f in ("ma_spread","ma_relative_spread","ma_spread_change","ma_spread_window_min","ma_pair_slope_min","ma_pair_relative_slope_min") and p["period"]==p["other_period"]: raise ValueError(f"{f} periods must differ")
        if c["op"] not in OPS: raise ValueError("unsupported operation")
        _finite_number(c["threshold"],f"{label}[{i}].threshold")

def validate_rule(rule: Any) -> dict:
    if not isinstance(rule,dict): raise ValueError("rule must be an object")
    allowed={"schema","rule_id","version","name","status","purpose","directions","decision","dedup","stages","confirmation_conditions","quality","description"}
    if set(rule)-allowed: raise ValueError("unknown rule fields: "+", ".join(sorted(set(rule)-allowed)))
    if rule.get("schema")!="research.process-rule/v1": raise ValueError("schema must be research.process-rule/v1")
    for k in ("rule_id","version"):
        if not isinstance(rule.get(k),str) or not _ID.fullmatch(rule[k]): raise ValueError(f"invalid {k}")
    if rule["rule_id"].casefold() in {"inbox","scans"}: raise ValueError("rule_id is reserved")
    if not isinstance(rule.get("name"),str) or not rule["name"].strip(): raise ValueError("name is required")
    if rule.get("status")!="candidate" or rule.get("purpose") not in ("entry","exit"): raise ValueError("status must be candidate and purpose entry or exit")
    directions=rule.get("directions")
    if not isinstance(directions,list) or not directions or len(set(directions))!=len(directions) or any(x not in ("long","short") for x in directions): raise ValueError("directions must contain long and/or short")
    if rule.get("decision")!="completed_bar_close" or rule.get("dedup")!="first_confirmation": raise ValueError("decision/dedup policy unsupported")
    stages=rule.get("stages")
    if not isinstance(stages,list) or not 1<=len(stages)<=8: raise ValueError("stages must contain 1..8 items")
    ids=set(); total=0
    for i,s in enumerate(stages):
        if not isinstance(s,dict) or set(s)!={"id","name","min_bars","max_bars","max_failures","conditions"}: raise ValueError(f"invalid stages[{i}]")
        if not isinstance(s["id"],str) or not _ID.fullmatch(s["id"]) or s["id"] in ids: raise ValueError("stage ids must be unique identifiers")
        ids.add(s["id"])
        if not isinstance(s["name"],str) or not s["name"].strip(): raise ValueError("stage name is required")
        a,b,f=s["min_bars"],s["max_bars"],s["max_failures"]
        if any(isinstance(x,bool) or not isinstance(x,int) for x in (a,b,f)) or not 1<=a<=b<=256 or not 0<=f<b: raise ValueError("stage bounds/failures invalid")
        _validate_conditions(s["conditions"],f"stages[{i}].conditions")
        total+=b
    if total>256: raise ValueError("sum of max_bars must be <=256")
    if "confirmation_conditions" in rule: _validate_conditions(rule["confirmation_conditions"],"confirmation_conditions")
    q=rule.get("quality",{})
    if not isinstance(q,dict) or set(q)-{"require_warmup_sufficient"}: raise ValueError("invalid quality fields")
    if "require_warmup_sufficient" in q and not isinstance(q["require_warmup_sufficient"],bool): raise ValueError("require_warmup_sufficient must be boolean")
    return dict(rule)

def _eval_conditions(rows, idx, conds, direction, feature_cache=None, research_context=False, quality_cache=None):
    out=[]
    for c in conds:
        key=(idx,c["feature"],tuple(sorted(c["params"].items())),direction)
        if feature_cache is not None and key in feature_cache: value=feature_cache[key]
        else:
            value=_feature(rows,idx,{**c,"offset":0},1 if direction=="long" else -1,research_context,quality_cache)
            if feature_cache is not None: feature_cache[key]=value
        if value is None: return None
        out.append({**c,"value":value,"passed":_compare(value,c["op"],float(c["threshold"]))})
    return out

def _box(rows,a,z):
    bars=rows[a:z+1]
    return {"start_time":bars[0].get("time",bars[0].get("source_time")),"end_time":bars[-1].get("time",bars[-1].get("source_time")),"low":min(float(x["low"]) for x in bars),"high":max(float(x["high"]) for x in bars),"start_index":a,"end_index":z}

def _match_at(rows, end, rule, direction, warmup, feature_cache, segment_cache, research_context=False, quality_cache=None):
    # Search starts in ascending order, then lengths ascending: deterministic and bounded by 256 bars.
    suffix_min=[0]*(len(rule["stages"])+1)
    suffix_max=[0]*(len(rule["stages"])+1)
    for si in range(len(rule["stages"])-1,-1,-1):
        suffix_min[si]=suffix_min[si+1]+rule["stages"][si]["min_bars"]
        suffix_max[si]=suffix_max[si+1]+rule["stages"][si]["max_bars"]
    def feasible_lengths(si,cursor):
        spec=rule["stages"][si]
        available=end-cursor+1
        lo=max(spec["min_bars"],available-suffix_max[si+1])
        hi=min(spec["max_bars"],available-suffix_min[si+1])
        return range(lo,hi+1) if lo<=hi else ()

    def segment_stats(si,a,z):
        spec=rule["stages"][si]; key=(si,a,z,direction)
        if key in segment_cache: return segment_cache[key]
        failures=0; valid=True; reason=None
        valid,reason=window_quality(rows,a,z,research_context=research_context,cache=quality_cache)
        for bi in range(a,z+1):
            if not valid: break
            if not cached_row_quality(rows,bi,research_context=research_context,cache=quality_cache)[0]: valid=False; reason="unknown_quality"; break
            if warmup and not research_context and parse_flag(rows[bi].get("warmup_sufficient")) is not True: valid=False; reason="history_warmup_unknown" if parse_flag(rows[bi].get("warmup_sufficient")) is None else "history_warmup_insufficient"; break
            for condition in spec["conditions"]:
                dep_start=condition_window_start(bi,condition)
                valid,reason=window_quality(rows,dep_start,bi,research_context=research_context,warmup_required=warmup and research_context,cache=quality_cache)
                if not valid: break
            if not valid: break
            checks=_eval_conditions(rows,bi,spec["conditions"],direction,feature_cache,research_context,quality_cache)
            if checks is None: valid=False; reason="feature_unavailable"; break
            if not all(x["passed"] for x in checks): failures+=1
        segment_cache[key]=(valid,failures,reason)
        return segment_cache[key]
    def stage_result(si,a,z):
        spec=rule["stages"][si]; out=[]
        for bi in range(a,z+1):
            checks=_eval_conditions(rows,bi,spec["conditions"],direction,feature_cache,research_context,quality_cache)
            out.extend({**x,"offset":bi-end} for x in (checks or []))
        return {"id":spec["id"],"name":spec["name"],"box":_box(rows,a,z),"conditions_evaluated":out,"failures":segment_cache[(si,a,z,direction)][1]}
    @lru_cache(maxsize=None)
    def place(si, cursor):
        if si==len(rule["stages"]): return []
        spec=rule["stages"][si]
        for length in feasible_lengths(si,cursor):
            a=cursor; z=a+length-1
            valid,failures,_=segment_stats(si,a,z)
            if not valid or failures>spec["max_failures"]: continue
            if si==len(rule["stages"])-1:
                if z==end: return [stage_result(si,a,z)]
                continue
            tail=place(si+1,z+1)
            if tail is not None: return [stage_result(si,a,z),*tail]
        return None
    # For a fixed end, try earliest possible start first, ensuring deterministic first fit.
    min_start=max(0,end-sum(s["max_bars"] for s in rule["stages"])+1)
    def known_path():
        @lru_cache(maxsize=None)
        def possible(si,cursor,origin):
            spec=rule["stages"][si]
            for length in feasible_lengths(si,cursor):
                a=cursor; z=a+length-1
                valid,_,_=segment_stats(si,a,z)
                if not valid: continue
                if si==len(rule["stages"])-1:
                    if z==end and window_quality(rows,origin,end,research_context=research_context,warmup_required=warmup and research_context,cache=quality_cache)[0]: return True
                elif possible(si+1,z+1,origin): return True
            return False
        for start in range(min_start,end+1):
            if possible(0,start,start): return True
        return False
    for start in range(min_start,end+1):
        result=place(0,start)
        if result is not None and len(result)==len(rule["stages"]):
            continuous,_reason=window_quality(rows,start,end,research_context=research_context,warmup_required=warmup and research_context,cache=quality_cache)
            if continuous: return result,True,None
    known=known_path()
    if known: return None,True,None
    if warmup:
        lo=max(0,end-sum(s["max_bars"] for s in rule["stages"])+1)
        warm_states=[parse_flag(rows[i].get("warmup_sufficient")) for i in range(lo,end+1) if isinstance(rows[i],dict) and "warmup_sufficient" in rows[i]]
        if any(x is None for x in warm_states): return None,False,"history_warmup_unknown"
        if any(x is False for x in warm_states): return None,False,"history_warmup_insufficient"
    return None,False,"insufficient_history" if end+1 < sum(s["min_bars"] for s in rule["stages"])+1 else "history_quality_or_feature_unavailable"

def scan_dataset(rule,dataset,*,match_limit=5000,from_time=None,to_time=None,diagnostics=None,quality_context=None):
    rule=validate_rule(rule); rows=dataset.get("bars")
    if not isinstance(rows,list): raise ValueError("dataset bars must be a list")
    conflicts={str(x.get("time")) for x in dataset.get("conflicts",[]) if isinstance(x,dict) and x.get("time") is not None}
    if conflicts: rows=[{**r,"source_conflict":True} if isinstance(r,dict) and str(r.get("time")) in conflicts else r for r in rows]
    diag=diagnostics if diagnostics is not None else new_diagnostics(len(rows)); diag.update(total_rows=len(rows))
    diag["direction_count"]=len(rule["directions"])
    research_context=bool((quality_context or {}).get("admitted"))
    matches=[]; errors=[]; active={d:False for d in rule["directions"]}; warmup=rule.get("quality",{}).get("require_warmup_sufficient") is True
    feature_cache={}; segment_cache={}; quality_cache={}
    in_ranges=[]
    for row in rows:
        try: epoch=float(row.get("time"))
        except (TypeError,ValueError): epoch=None
        inside=(from_time is None and to_time is None) or (epoch is not None and (from_time is None or epoch>=from_time) and (to_time is None or epoch<=to_time))
        in_ranges.append(inside)
    diag["in_range_rows"]+=sum(in_ranges)
    for end,row in enumerate(rows):
        keep_from=end-sum(s["max_bars"] for s in rule["stages"])-1
        if keep_from>0:
            for key in [k for k in segment_cache if k[2]<keep_from]: segment_cache.pop(key,None)
            for key in [k for k in feature_cache if k[0]<keep_from]: feature_cache.pop(key,None)
        try: epoch=float(row.get("time"))
        except (TypeError,ValueError): epoch=None; in_range=from_time is None and to_time is None
        in_range=in_ranges[end]
        if (from_time is not None or to_time is not None) and epoch is None:
            errors.append({"type":"range_time_unavailable","signal_time":row.get("time")}); in_range=False
        # Preserve the immediately preceding bar for first-confirmation state.
        # Invalid range timestamps above still produce errors in their original
        # traversal order, including timestamps on rows outside this work set.
        if not (in_ranges[end] or (end+1<len(in_ranges) and in_ranges[end+1])):
            continue
        okay,reasons,aux=cached_row_quality(rows,end,research_context=research_context,cache=quality_cache)
        if in_range and aux.get("legacy_unknown_flags"): count_reason(diag,"legacy_optional_flag_missing",aux["legacy_unknown_flags"])
        if not okay:
            if in_range:
                diag["excluded_candidates"]+=len(active)
                for reason,n in reasons.items(): count_reason(diag,reason,n)
            for d in active: active[d]=False
            continue
        if warmup and not research_context and parse_flag(row.get("warmup_sufficient")) is not True:
            if in_range:
                diag["excluded_candidates"]+=len(active)
                count_reason(diag,"warmup_insufficient" if parse_flag(row.get("warmup_sufficient")) is False else "warmup_unknown")
            for d in active: active[d]=False
            continue
        for direction in rule["directions"]:
            stages,known,excluded_reason=_match_at(rows,end,rule,direction,warmup,feature_cache,segment_cache,research_context,quality_cache)
            if in_range and not known:
                diag["excluded_candidates"]+=1; count_reason(diag,excluded_reason or "history_quality_or_feature_unavailable")
                active[direction]=False
                continue
            components={"stages":stages or [],"confirmation_conditions":None}
            hit=stages is not None
            confirmation_unknown=False
            if hit and rule.get("confirmation_conditions"):
                for c in rule["confirmation_conditions"]:
                    dep_start=condition_window_start(end,c)
                    dep_ok,dep_reason=window_quality(rows,dep_start,end,research_context=research_context,warmup_required=warmup and research_context,cache=quality_cache)
                    if not dep_ok:
                        hit=False; confirmation_unknown=True
                        if in_range: count_reason(diag,dep_reason or "confirmation_feature_unavailable")
                        break
            if hit and rule.get("confirmation_conditions"):
                checks=_eval_conditions(rows,end,rule["confirmation_conditions"],direction,feature_cache,research_context,quality_cache)
                components["confirmation_conditions"]=checks
                if checks is None: hit=False; confirmation_unknown=True
                elif not all(x["passed"] for x in checks): hit=False
            if in_range and confirmation_unknown:
                diag["excluded_candidates"]+=1; count_reason(diag,"confirmation_feature_unavailable")
                active[direction]=False; continue
            if in_range: diag["evaluated_candidates"]+=1
            if not hit:
                if in_range:
                    diag["nonmatching_candidates"]+=1
                active[direction]=False; continue
            if active[direction]:
                if in_range: diag["reasons"]["dedup_suppressed"]=diag["reasons"].get("dedup_suppressed",0)+1
                continue
            active[direction]=True
            if not in_range: continue
            if len(matches)>=match_limit:
                diag["evaluated_candidates"]-=1
                total_candidates=diag["in_range_rows"]*diag["direction_count"]
                diag["unprocessed_candidates"]=max(0,total_candidates-diag["excluded_candidates"]-diag["evaluated_candidates"])
                errors.append({"type":"match_limit","limit":match_limit,"last_evaluated_index":end,"last_evaluated_time":row.get("time")}); return matches,errors
            overall=_box(rows,stages[0]["box"]["start_index"],end)
            conds=[x for s in stages for x in s["conditions_evaluated"]]
            matches.append({"contract_id":dataset.get("contract_id"),"symbol":dataset.get("symbol"),"timeframe":dataset.get("timeframe"),"dataset_id":dataset.get("dataset_id"),"direction":direction,"signal_time":row.get("time"),"signal_source_time":row.get("source_time"),"signal_index":end,"conditions_evaluated":conds,"process_stages":stages,"overall_range":overall,"component_results":components})
            diag["matched_candidates"]+=1
    return matches,errors
