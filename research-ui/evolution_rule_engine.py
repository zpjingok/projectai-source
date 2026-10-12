"""Declarative completed-bar matcher for market-evolution patterns."""
from __future__ import annotations

import math
import re
from typing import Any
from quality import valid_row as _quality_valid_row, parse_flag, row_quality, new_diagnostics, count_reason, condition_window_start, window_quality

ENGINE_VERSION = "evolution-rule-engine/v1.2"
FEATURES = {"ma_spread", "ma_slope", "ma_slope_ols"}
OPS = {"gt", "gte", "lt", "lte", "eq"}
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")


def validate_rule(rule: Any) -> dict:
    if not isinstance(rule, dict):
        raise ValueError("rule must be an object")
    allowed = {"schema", "rule_id", "version", "name", "status", "purpose", "decision", "orientations", "dedup", "stages", "description", "quality"}
    unknown = set(rule) - allowed
    if unknown:
        raise ValueError(f"unknown rule fields: {', '.join(sorted(unknown))}")
    if rule.get("schema") != "research.evolution-rule/v1": raise ValueError("schema must be research.evolution-rule/v1")
    if rule.get("purpose") != "evolution": raise ValueError("purpose must be evolution")
    for key in ("rule_id", "version"):
        if not isinstance(rule.get(key), str) or not _ID.fullmatch(rule[key]): raise ValueError(f"invalid {key}")
    if rule["rule_id"].casefold() in {"inbox", "scans"}: raise ValueError("rule_id is reserved")
    if not isinstance(rule.get("name"), str) or not rule["name"].strip(): raise ValueError("name is required")
    if rule.get("status") != "candidate": raise ValueError("status must be candidate")
    if rule.get("decision") != "completed_bar_close": raise ValueError("decision must be completed_bar_close")
    if rule.get("dedup") != "first_confirmation": raise ValueError("dedup must be first_confirmation")
    orientations = rule.get("orientations")
    if not isinstance(orientations, list) or not orientations or len(set(orientations)) != len(orientations) or any(x not in ("up", "down") for x in orientations):
        raise ValueError("orientations must contain up and/or down")
    stages = rule.get("stages")
    if not isinstance(stages, list) or not stages or len(stages) > 16: raise ValueError("stages must contain 1..16 items")
    work = 0
    ids = set()
    for i, stage in enumerate(stages):
        if not isinstance(stage, dict) or set(stage) != {"id", "name", "start_offset", "end_offset", "conditions"}: raise ValueError(f"invalid stages[{i}]")
        sid = stage["id"]
        if not isinstance(sid, str) or not _ID.fullmatch(sid) or sid in ids: raise ValueError("stage ids must be unique identifiers")
        ids.add(sid)
        if not isinstance(stage["name"], str) or not stage["name"].strip(): raise ValueError(f"stages[{i}].name is required")
        a, b = stage["start_offset"], stage["end_offset"]
        if isinstance(a, bool) or not isinstance(a, int) or isinstance(b, bool) or not isinstance(b, int) or not -1000 <= a <= b <= 0: raise ValueError("stage offsets must satisfy -1000 <= start_offset <= end_offset <= 0")
        conds = stage["conditions"]
        if not isinstance(conds, list) or not conds or len(conds) > 16: raise ValueError(f"stages[{i}].conditions must contain 1..16 items")
        work += (b - a + 1) * len(conds)
        for j, cond in enumerate(conds):
            if not isinstance(cond, dict) or set(cond) != {"feature", "params", "op", "threshold"}: raise ValueError(f"invalid stages[{i}].conditions[{j}]")
            feat, params = cond["feature"], cond["params"]
            if feat not in FEATURES: raise ValueError(f"unsupported evolution feature: {feat}")
            expected = {"ma_spread": {"period", "other_period"}, "ma_slope": {"period", "lookback"}, "ma_slope_ols": {"period", "lookback"}}[feat]
            if not isinstance(params, dict) or set(params) != expected: raise ValueError(f"invalid stages[{i}].conditions[{j}].params")
            for k, v in params.items():
                if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 1000: raise ValueError(f"{k} must be an integer in 1..1000")
            if feat == "ma_slope_ols" and params["lookback"] < 2: raise ValueError("ma_slope_ols lookback must be at least 2")
            if feat == "ma_spread" and params["period"] == params["other_period"]: raise ValueError("ma_spread periods must differ")
            if cond["op"] not in OPS: raise ValueError("unsupported evolution operation")
            t = cond["threshold"]
            if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(float(t)): raise ValueError("threshold must be finite")
    if work > 512: raise ValueError("aggregate stage evaluation width exceeds 512 bar-condition checks per confirmation")
    quality = rule.get("quality", {})
    if not isinstance(quality, dict) or set(quality) - {"require_warmup_sufficient"}: raise ValueError("invalid quality fields")
    if "require_warmup_sufficient" in quality and not isinstance(quality["require_warmup_sufficient"], bool): raise ValueError("require_warmup_sufficient must be boolean")
    return dict(rule)


def _gap(value: Any) -> bool:
    return parse_flag(value) is not False


def _valid(row: Any, research_context=False, quality_cache=None, index=None) -> bool:
    if quality_cache is not None and index is not None:
        key=("row",index,research_context)
        if key not in quality_cache: quality_cache[key]=row_quality(row,research_context=research_context)
        return quality_cache[key][0]
    return _quality_valid_row(row, research_context=research_context)


def _sma(rows, end, n, research_context=False, quality_cache=None):
    start = end - n + 1
    if start < 0 or any(not _valid(rows[x],research_context,quality_cache,x) for x in range(start, end + 1)): return None
    return sum(float(rows[x]["close"]) for x in range(start, end + 1)) / n


def _value(rows, idx, cond, orientation, research_context=False, quality_cache=None):
    p, feat = cond["params"], cond["feature"]
    n = p["period"]
    if feat == "ma_spread":
        a, b = _sma(rows, idx, n,research_context,quality_cache), _sma(rows, idx, p["other_period"],research_context,quality_cache)
        value = None if a is None or b is None else a - b
    elif feat == "ma_slope":
        a, b = _sma(rows, idx, n,research_context,quality_cache), _sma(rows, idx - p["lookback"], n,research_context,quality_cache)
        value = None if a is None or b is None else (a - b) / p["lookback"]
    else:
        # OLS slope of trailing SMA values; precisely specified as a separate feature.
        k = p["lookback"]
        samples = [_sma(rows, x, n,research_context,quality_cache) for x in range(idx - k + 1, idx + 1)]
        if any(x is None for x in samples): return None
        xbar = (k - 1) / 2
        denom = sum((x - xbar) ** 2 for x in range(k))
        value = None if denom == 0 else sum((x - xbar) * (samples[x] - sum(samples) / k) for x in range(k)) / denom
    return None if value is None else value * (1 if orientation == "up" else -1)


def _compare(v, op, t):
    if op == "gt": return v > t
    if op == "gte": return v >= t
    if op == "lt": return v < t
    if op == "lte": return v <= t
    return math.isclose(v, t, rel_tol=1e-12, abs_tol=1e-12)


def _condition_at(rows, idx, condition, orientation, cache, research_context=False, quality_cache=None):
    if not _valid(rows[idx],research_context,quality_cache,idx): return None
    key = (idx, condition["feature"], tuple(sorted(condition["params"].items())), orientation)
    if key not in cache: cache[key] = _value(rows, idx, condition, orientation,research_context,quality_cache)
    value = cache[key]
    return None if value is None else {"feature": condition["feature"], "params": condition["params"], "value": value, "op": condition["op"], "threshold": condition["threshold"], "passed": _compare(value, condition["op"], float(condition["threshold"]))}


def scan_dataset(rule, dataset, *, match_limit=5000, from_time=None, to_time=None, diagnostics=None, quality_context=None):
    rule = validate_rule(rule)
    rows = dataset.get("bars")
    if not isinstance(rows, list): raise ValueError("dataset bars must be a list")
    conflicts = {str(x.get("time")) for x in dataset.get("conflicts", []) if isinstance(x, dict) and x.get("time") is not None}
    if conflicts:
        rows = [{**r, "source_conflict": True} if isinstance(r, dict) and str(r.get("time")) in conflicts else r for r in rows]
    results, errors = [], []
    diag=diagnostics if diagnostics is not None else new_diagnostics(len(rows)); diag.update(total_rows=len(rows))
    diag["direction_count"]=len(rule["orientations"])
    diag["direction_count"]=len(rule["orientations"])
    feature_cache = {}
    research_context=bool((quality_context or {}).get("admitted"))
    quality_cache={}
    quality_required = rule.get("quality", {}).get("require_warmup_sufficient") is True
    in_ranges=[]
    for row in rows:
        try: epoch=float(row.get("time"))
        except (TypeError,ValueError): epoch=None
        inside=(from_time is None and to_time is None) or (epoch is not None and (from_time is None or epoch>=from_time) and (to_time is None or epoch<=to_time))
        if not inside and (from_time is not None or to_time is not None) and epoch is None:
            errors.append({"type":"range_time_unavailable","signal_time":row.get("time")})
        in_ranges.append(inside)
    diag["in_range_rows"]+=sum(in_ranges)
    for orientation in rule["orientations"]:
        active = False
        for confirmation in range(len(rows)):
            stages = []
            eligible = _valid(rows[confirmation],research_context,quality_cache,confirmation) and (not quality_required or research_context or parse_flag(rows[confirmation].get("warmup_sufficient")) is True)
            candidate_reason="history_quality_or_feature_unavailable"
            if eligible and quality_required:
                signal_ok,signal_reason=window_quality(rows,confirmation,confirmation,research_context=research_context,warmup_required=True,cache=quality_cache)
                if not signal_ok:
                    eligible=False; candidate_reason=signal_reason or "history_warmup_unavailable"
            if not eligible:
                _,qreasons,qaux=quality_cache[("row",confirmation,research_context)]
                if in_ranges[confirmation]:
                    for reason,n in qreasons.items(): count_reason(diag,reason,n)
                    if qaux.get("legacy_unknown_flags"): count_reason(diag,"legacy_optional_flag_missing",qaux["legacy_unknown_flags"])
                candidate_reason="unknown_quality_or_invalid_bar"
            passed=True
            for stage in rule["stages"]:
                a, z = confirmation + stage["start_offset"], confirmation + stage["end_offset"]
                if a < 0 or z >= len(rows): eligible = False; candidate_reason="insufficient_history"; break
                evaluated = []
                for bar_idx in range(a, z + 1):
                    if not _valid(rows[bar_idx],research_context,quality_cache,bar_idx): eligible = False; candidate_reason="history_quality_or_feature_unavailable"; break
                    if quality_required and not research_context and parse_flag(rows[bar_idx].get("warmup_sufficient")) is not True: eligible=False; candidate_reason="history_warmup_unknown" if parse_flag(rows[bar_idx].get("warmup_sufficient")) is None else "history_warmup_insufficient"; break
                    for c in stage["conditions"]:
                        dep_start=condition_window_start(bar_idx,c,evolution=True)
                        dep_ok,dep_reason=window_quality(rows,dep_start,bar_idx,research_context=research_context,warmup_required=quality_required and research_context,cache=quality_cache)
                        if not dep_ok: eligible=False; candidate_reason=dep_reason or "history_quality_or_feature_unavailable"; break
                    if not eligible: break
                    bar_conditions = [_condition_at(rows, bar_idx, c, orientation, feature_cache,research_context,quality_cache) for c in stage["conditions"]]
                    if any(x is None for x in bar_conditions): eligible = False; candidate_reason="feature_unavailable"; break
                    if any(not x["passed"] for x in bar_conditions): passed=False
                    evaluated.extend({**x, "offset": bar_idx - confirmation} for x in bar_conditions)
                if not eligible: break
                lows = [float(rows[x]["low"]) for x in range(a, z + 1)]
                highs = [float(rows[x]["high"]) for x in range(a, z + 1)]
                stages.append({"id": stage["id"], "name": stage["name"], "box": {"start_time": rows[a].get("time", rows[a].get("source_time")), "end_time": rows[z].get("time", rows[z].get("source_time")), "low": min(lows), "high": max(highs)}, "conditions_evaluated": evaluated})
            if eligible and stages:
                earliest=min(confirmation+s["start_offset"] for s in rule["stages"])
                continuity_ok,continuity_reason=window_quality(rows,earliest,confirmation,research_context=research_context,cache=quality_cache)
                if not continuity_ok: eligible=False; candidate_reason=continuity_reason or "history_quality_or_feature_unavailable"
            hit = eligible and passed and bool(stages)
            if in_ranges[confirmation]:
                if not eligible:
                    diag["excluded_candidates"]+=1; count_reason(diag,candidate_reason)
                else:
                    diag["evaluated_candidates"]+=1
                    if not hit: diag["nonmatching_candidates"]+=1
            if hit and not active:
                row = rows[confirmation]
                if in_ranges[confirmation]:
                    if len(results) >= match_limit:
                        diag["evaluated_candidates"]-=1
                        total_candidates=diag["in_range_rows"]*diag["direction_count"]
                        diag["unprocessed_candidates"]=max(0,total_candidates-diag["excluded_candidates"]-diag["evaluated_candidates"])
                        errors.append({"type": "match_limit", "limit": match_limit, "last_evaluated_index": confirmation, "last_evaluated_time": row.get("time")})
                        return results, errors
                    overall_a = min(confirmation + s["start_offset"] for s in rule["stages"])
                    overall_z = confirmation
                    vals = [float(rows[x][k]) for x in range(overall_a, overall_z + 1) if _valid(rows[x]) for k in ("low", "high")]
                    results.append({"contract_id": dataset.get("contract_id"), "symbol": dataset.get("symbol"), "timeframe": dataset.get("timeframe"), "dataset_id": dataset.get("dataset_id"), "orientation": orientation, "confirmation_time": row.get("time", row.get("source_time")), "confirmation_source_time": row.get("source_time"), "confirmation_index": confirmation, "overall_range": {"start_time": rows[overall_a].get("time", rows[overall_a].get("source_time")), "end_time": row.get("time", row.get("source_time")), "low": min(vals) if vals else None, "high": max(vals) if vals else None}, "stages": stages})
                    diag["matched_candidates"]+=1
            elif hit and active and in_ranges[confirmation]:
                diag["reasons"]["dedup_suppressed"]=diag["reasons"].get("dedup_suppressed",0)+1
            active = hit
    results.sort(key=lambda x: (x["confirmation_index"], x["orientation"]))
    return results, errors
