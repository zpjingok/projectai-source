"""Strict, completed-bar rule validation and matching for research.rule/v1."""
from __future__ import annotations
import math
import re
from typing import Any
from quality import valid_row as _quality_valid_row, new_diagnostics, count_reason, parse_flag, row_quality, condition_window_start, window_quality, cached_row_quality

FEATURES = {"ma_spread", "ma_relative_spread", "ma_spread_change", "ma_spread_window_min", "ma_slope", "ma_relative_slope", "ma_pair_slope_min", "ma_pair_relative_slope_min", "ma_slope_window_min", "ma_curvature", "close_ma_gap", "candle_body_ratio", "candle_wick_balance"}
OPS = {"gt", "gte", "lt", "lte", "eq"}
ENGINE_VERSION = "rule-engine/v1.5"
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")

def _finite_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{name} must be finite")
    return float(value)

def validate_rule(rule: Any) -> dict:
    if isinstance(rule, dict) and rule.get("schema") == "research.evolution-rule/v1":
        from evolution_rule_engine import validate_rule as validate_evolution_rule
        return validate_evolution_rule(rule)
    if isinstance(rule, dict) and rule.get("schema") == "research.process-rule/v1":
        from process_rule_engine import validate_rule as validate_process_rule
        return validate_process_rule(rule)
    if not isinstance(rule, dict): raise ValueError("rule must be an object")
    allowed = {"schema", "rule_id", "version", "name", "status", "purpose", "directions", "decision", "conditions", "boxes", "quality", "description"}
    unknown = set(rule) - allowed
    if unknown: raise ValueError(f"unknown rule fields: {', '.join(sorted(unknown))}")
    if rule.get("schema") != "research.rule/v1": raise ValueError("schema must be research.rule/v1")
    if not isinstance(rule.get("rule_id"), str) or not _ID.fullmatch(rule["rule_id"]): raise ValueError("invalid rule_id")
    if rule["rule_id"].casefold() in {"inbox", "scans"}: raise ValueError("rule_id is reserved")
    if not isinstance(rule.get("version"), str) or not _ID.fullmatch(rule["version"]): raise ValueError("invalid version")
    if not isinstance(rule.get("name"), str) or not rule["name"].strip(): raise ValueError("name is required")
    if rule.get("status") != "candidate": raise ValueError("status must be candidate")
    if rule.get("purpose") not in ("entry", "exit"): raise ValueError("purpose must be entry or exit")
    if rule.get("decision") != "completed_bar_close": raise ValueError("decision must be completed_bar_close")
    dirs = rule.get("directions")
    if not isinstance(dirs, list) or not dirs or len(set(dirs)) != len(dirs) or any(x not in ("long", "short") for x in dirs): raise ValueError("directions must contain long and/or short")
    conditions = rule.get("conditions")
    if not isinstance(conditions, list) or not conditions or len(conditions) > 32: raise ValueError("conditions must contain 1..32 items")
    normalized = dict(rule)
    for i, c in enumerate(conditions):
        if not isinstance(c, dict): raise ValueError(f"conditions[{i}] must be an object")
        if set(c) != {"feature", "params", "op", "threshold", "offset"}: raise ValueError(f"conditions[{i}] has unknown or missing fields")
        feat, params = c["feature"], c["params"]
        if feat not in FEATURES: raise ValueError(f"unsupported feature: {feat}")
        if not isinstance(params, dict): raise ValueError(f"conditions[{i}].params must be an object")
        expected = {"ma_spread": {"period", "other_period"}, "ma_relative_spread": {"period", "other_period"}, "ma_spread_change": {"period", "other_period", "lookback"}, "ma_spread_window_min": {"period", "other_period", "window"}, "ma_slope": {"period", "lookback"}, "ma_relative_slope": {"period", "lookback"}, "ma_pair_slope_min": {"period", "other_period", "lookback"}, "ma_pair_relative_slope_min": {"period", "other_period", "lookback"}, "ma_slope_window_min": {"period", "lookback", "window"}, "ma_curvature": {"period", "lookback"}, "close_ma_gap": {"period"}, "candle_body_ratio": set(), "candle_wick_balance": set()}[feat]
        if set(params) != expected: raise ValueError(f"conditions[{i}].params has unknown or missing fields")
        for k, v in params.items():
            if isinstance(v, bool) or not isinstance(v, int) or v < 1 or v > 1000: raise ValueError(f"conditions[{i}].params.{k} must be an integer in 1..1000")
        if feat in ("ma_spread", "ma_relative_spread", "ma_spread_change", "ma_spread_window_min", "ma_pair_slope_min", "ma_pair_relative_slope_min") and params["period"] == params["other_period"]: raise ValueError(f"{feat} periods must differ")
        if c["op"] not in OPS: raise ValueError(f"unsupported operation: {c['op']}")
        _finite_number(c["threshold"], f"conditions[{i}].threshold")
        off = c["offset"]
        if isinstance(off, bool) or not isinstance(off, int) or off > 0 or off < -1000: raise ValueError("offset must be an integer in -1000..0")
    boxes = rule.get("boxes", {})
    if not isinstance(boxes, dict) or set(boxes) - {"context", "entry_ma", "entry_candles", "exit_ma", "exit_candles"}: raise ValueError("invalid boxes")
    for name, spec in boxes.items():
        if not isinstance(spec, dict) or set(spec) != {"bars_before", "bars_after"}: raise ValueError(f"invalid boxes.{name}")
        for k, v in spec.items():
            if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 1000: raise ValueError(f"boxes.{name}.{k} must be in 0..1000")
        if name != "context" and spec["bars_after"] > 0: raise ValueError(f"boxes.{name}.bars_after must be 0 for decision-safe annotation")
    quality = rule.get("quality", {})
    if not isinstance(quality, dict) or set(quality) - {"require_warmup_sufficient"}: raise ValueError("quality may contain only require_warmup_sufficient")
    if "require_warmup_sufficient" in quality and not isinstance(quality["require_warmup_sufficient"], bool): raise ValueError("quality.require_warmup_sufficient must be boolean")
    return normalized

def _valid_row(row, research_context=False, quality_cache=None, index=None):
    if quality_cache is not None and index is not None:
        key=("row",index,research_context)
        if key not in quality_cache: quality_cache[key]=row_quality(row,research_context=research_context)
        return quality_cache[key][0]
    return _quality_valid_row(row,research_context=research_context)

def _feature(rows, idx, condition, direction, research_context=False, quality_cache=None):
    c = condition; i = idx + c["offset"]
    if i < 0 or i >= len(rows) or any(not _valid_row(rows[x],research_context,quality_cache,x) for x in range(i,idx+1)): return None
    p = c["params"]
    f = c["feature"]
    if f in ("ma_spread", "ma_relative_spread"): earliest=i-max(p["period"],p["other_period"])+1
    elif f == "ma_spread_change": earliest=i-p["lookback"]-max(p["period"],p["other_period"])+1
    elif f == "ma_spread_window_min": earliest=i-p["window"]+1-max(p["period"],p["other_period"])+1
    elif f in ("ma_slope", "ma_relative_slope", "ma_curvature"):
        lag=p["lookback"]*(2 if f=="ma_curvature" else 1)
        earliest=i-lag-p["period"]+1
    elif f in ("ma_pair_slope_min", "ma_pair_relative_slope_min"): earliest=i-p["lookback"]-max(p["period"],p["other_period"])+1
    elif f == "ma_slope_window_min": earliest=i-p["window"]-p["lookback"]-p["period"]+1
    elif f == "close_ma_gap": earliest=i-p["period"]+1
    else: earliest=i
    if earliest<0 or any(not _valid_row(rows[x],research_context,quality_cache,x) for x in range(earliest,i+1)): return None
    sma_cache=quality_cache if quality_cache is not None else {}
    def sma(end, period):
        key=("sma",end,period,research_context)
        if key in sma_cache: return sma_cache[key]
        start = end - period + 1
        if end >= len(rows) or start < 0 or any(not _valid_row(rows[x],research_context,quality_cache,x) for x in range(start, end + 1)):
            value=None
        else:
            value=sum(float(rows[x]["close"]) for x in range(start, end + 1)) / period
            if not math.isfinite(value): value=None
        sma_cache[key]=value
        return value
    if f in ("candle_body_ratio", "candle_wick_balance"):
        row=rows[i]; o,c0,h,l=(float(row[k]) for k in ("open","close","high","low")); width=h-l
        if width<=0: return None
        if f=="candle_body_ratio": value=(c0-o)/width
        else: value=(min(o,c0)-l-(h-max(o,c0)))/width
    elif f in ("ma_spread", "ma_relative_spread", "ma_spread_change", "ma_spread_window_min"):
        n=p["period"]
        def spread_at(end):
            a,b=sma(end,n),sma(end,p["other_period"])
            if a is None or b is None: return None
            if f == "ma_spread": return a-b
            if b <= 0 or not math.isfinite(b): return None
            value=(a-b)/b
            return value if math.isfinite(value) else None
        if f in ("ma_spread", "ma_relative_spread"):
            value=spread_at(i)
            if f == "ma_relative_spread": value=None if value is not None and not math.isfinite(value) else value
        elif f == "ma_spread_change":
            now,previous=spread_at(i),spread_at(i-p["lookback"])
            value=None if now is None or previous is None else now-previous
        else:
            values=[spread_at(j) for j in range(i-p["window"]+1,i+1)]
            value=None if any(x is None for x in values) else min(direction*x for x in values)
            if value is not None: return value
    elif f == "close_ma_gap":
        n=p["period"]
        ma = sma(i, n); value = None if ma is None else float(rows[i]["close"]) - ma
    elif f == "ma_slope":
        n=p["period"]
        a, b = sma(i, n), sma(i - p["lookback"], n)
        value = None if a is None or b is None else (a - b) / p["lookback"]
    elif f == "ma_relative_slope":
        n=p["period"]; previous=sma(i-p["lookback"],n); current=sma(i,n)
        value=None if current is None or previous is None or previous<=0 else (current-previous)/previous
    elif f in ("ma_pair_slope_min", "ma_pair_relative_slope_min"):
        lookback=p["lookback"]
        slopes=[]
        for n in (p["period"],p["other_period"]):
            current, previous=sma(i,n),sma(i-lookback,n)
            if current is None or previous is None: return None
            if f == "ma_pair_relative_slope_min":
                if previous<=0: return None
                relative=direction*(current-previous)/previous
                if not math.isfinite(relative): return None
                slopes.append(relative)
            else:
                slopes.append(direction*(current-previous)/lookback)
        # Normalize each slope before taking min so the result means the weaker
        # direction-adjusted recovery for both long and short candidates.
        return min(slopes)
    elif f == "ma_slope_window_min":
        lookback,window=p["lookback"],p["window"]
        slopes=[]
        for end in range(i-window,i):
            current,previous=sma(end,p["period"]),sma(end-lookback,p["period"])
            if current is None or previous is None or previous<=0: return None
            slope=direction*(current-previous)/previous
            if not math.isfinite(slope): return None
            slopes.append(slope)
        return min(slopes)
    else:
        n=p["period"]
        a, b, d = sma(i, n), sma(i - p["lookback"], n), sma(i - 2 * p["lookback"], n)
        value = None if a is None or b is None or d is None else (a - 2 * b + d) / (p["lookback"] ** 2)
    return None if value is None or not math.isfinite(value) else value * direction

def _compare(value, op, threshold):
    if op == "gt": return value > threshold
    if op == "gte": return value >= threshold
    if op == "lt": return value < threshold
    if op == "lte": return value <= threshold
    return math.isclose(value, threshold, rel_tol=1e-12, abs_tol=1e-12)

def scan_dataset(rule, dataset, *, match_limit=5000, from_time=None, to_time=None, diagnostics=None, quality_context=None):
    if isinstance(rule, dict) and rule.get("schema") == "research.evolution-rule/v1":
        from evolution_rule_engine import scan_dataset as scan_evolution_dataset
        return scan_evolution_dataset(rule, dataset, match_limit=match_limit, from_time=from_time, to_time=to_time, diagnostics=diagnostics, quality_context=quality_context)
    if isinstance(rule, dict) and rule.get("schema") == "research.process-rule/v1":
        from process_rule_engine import scan_dataset as scan_process_dataset
        return scan_process_dataset(rule, dataset, match_limit=match_limit, from_time=from_time, to_time=to_time, diagnostics=diagnostics, quality_context=quality_context)
    rule = validate_rule(rule); rows = dataset.get("bars")
    if not isinstance(rows, list): raise ValueError("dataset bars must be a list")
    # Conflicted source metadata is a quality flag. A conflicting bar is never used;
    # adapter-level conflict records are retained and surfaced to reviewers.
    matches, errors = [], []
    diag = diagnostics if diagnostics is not None else new_diagnostics(len(rows))
    diag.update(total_rows=len(rows))
    diag["direction_count"]=len(rule["directions"])
    research_context = bool((quality_context or {}).get("admitted"))
    quality_cache={}
    warmup_required=rule.get("quality",{}).get("require_warmup_sufficient") is True
    if warmup_required and not research_context:
        missing=sum(1 for row in rows if not isinstance(row,dict) or parse_flag(row.get("warmup_sufficient")) is None)
        if missing: errors.append({"type":"quality_metadata_missing","dataset_id":dataset.get("dataset_id"),"missing_or_non_boolean_row_count":missing,"message":"warmup_sufficient is missing or non-boolean on one or more source rows; those signal rows were excluded"})
    conflicted={str(x.get("time")) for x in dataset.get("conflicts",[]) if isinstance(x,dict) and x.get("time") is not None}
    if conflicted:
        rows=[({**r,"source_conflict":True} if isinstance(r,dict) and str(r.get("time")) in conflicted else r) for r in rows]
    in_ranges=[]
    for row in rows:
        try: signal_epoch=float(row.get("time"))
        except (TypeError,ValueError): signal_epoch=None
        in_ranges.append((from_time is None and to_time is None) or (signal_epoch is not None and (from_time is None or signal_epoch>=from_time) and (to_time is None or signal_epoch<=to_time)))
    diag["in_range_rows"]+=sum(in_ranges)
    for idx, row in enumerate(rows):
        in_range=in_ranges[idx]
        valid, reasons, aux = cached_row_quality(rows,idx,research_context=research_context,cache=quality_cache)
        if in_range and aux.get("legacy_unknown_flags"): count_reason(diag,"legacy_optional_flag_missing",aux["legacy_unknown_flags"])
        if not valid:
            if in_range:
                diag["excluded_candidates"] += len(rule["directions"])
                for reason, n in reasons.items(): count_reason(diag, reason, n)
            continue
        if warmup_required and not research_context and parse_flag(row.get("warmup_sufficient")) is not True:
            if in_range: diag["excluded_candidates"]+=len(rule["directions"]); count_reason(diag,"warmup_insufficient_or_unknown")
            continue
        if from_time is not None or to_time is not None:
            if signal_epoch is None:
                errors.append({"type":"range_time_unavailable","dataset_id":dataset.get("dataset_id"),"signal_time":row.get("time")}); continue
            if not in_range: continue
        for direction in rule["directions"]:
            sign = 1 if direction == "long" else -1
            evaluated = []
            valid = True; matched = True
            if warmup_required and research_context:
                signal_warmup_ok,signal_warmup_reason=window_quality(rows,idx,idx,research_context=True,warmup_required=True,cache=quality_cache)
                if not signal_warmup_ok:
                    valid=False; matched=False
                    if in_range: count_reason(diag,signal_warmup_reason or "warmup_invalid")
            for c in rule["conditions"]:
                if not valid: break
                feature_idx = idx + c["offset"]
                dependency_start = condition_window_start(feature_idx, c)
                dependency_ok, dependency_reason = window_quality(
                rows, dependency_start, feature_idx, research_context=research_context,
                    warmup_required=warmup_required and research_context,cache=quality_cache)
                if dependency_ok and feature_idx < idx:
                    dependency_ok, dependency_reason = window_quality(rows,feature_idx,idx,research_context=research_context,cache=quality_cache)
                if not dependency_ok:
                    valid = False; matched = False
                    if in_range: count_reason(diag, dependency_reason or "history_quality_or_feature_unavailable")
                    break
                value = _feature(rows, idx, c, sign,research_context,quality_cache)
                if value is None:
                    valid = False; matched = False; break
                passed = _compare(value, c["op"], float(c["threshold"]))
                evaluated.append({"feature":c["feature"],"params":c["params"],"offset":c["offset"],"value":value,"op":c["op"],"threshold":c["threshold"],"passed":passed})
                matched = matched and passed
            if not valid:
                if in_range:
                    diag["excluded_candidates"] += 1
                continue
            if in_range:
                diag["evaluated_candidates"] += 1
                if not matched: diag["nonmatching_candidates"] += 1
            if not matched: continue
            if not in_range: continue
            if len(matches) >= match_limit:
                diag["evaluated_candidates"] -= 1
                total_candidates=diag["in_range_rows"]*diag["direction_count"]
                diag["unprocessed_candidates"]=max(0,total_candidates-diag["excluded_candidates"]-diag["evaluated_candidates"])
                errors.append({"type":"match_limit","limit":match_limit,"last_evaluated_index":idx,"last_evaluated_time":row.get("time"),"message":"scan stopped at configured match cap"}); return matches, errors
            before = max((b["bars_before"] for b in rule.get("boxes", {}).values()), default=0)
            after = max((b["bars_after"] for b in rule.get("boxes", {}).values()), default=0)
            matches.append({"contract_id":dataset.get("contract_id"),"symbol":dataset.get("symbol"),"timeframe":dataset.get("timeframe"),"dataset_id":dataset.get("dataset_id"),"direction":direction,"signal_time":row.get("time"),"signal_source_time":row.get("source_time"),"signal_index":idx,"features":{e["feature"]+"#"+str(n):e["value"] for n,e in enumerate(evaluated)},"conditions_evaluated":evaluated,"context":{"start_index":max(0,idx-before),"end_index":min(len(rows)-1,idx+after),"bars_before":before,"bars_after":after}})
            diag["matched_candidates"] += 1
    return matches, errors
