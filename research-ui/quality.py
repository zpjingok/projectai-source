"""Shared tri-state source quality handling for frozen bars."""
from __future__ import annotations
import math

def parse_flag(value):
    """Return True, False, or None (unknown) without coercing arbitrary values."""
    if value is True or (isinstance(value, (int,float)) and not isinstance(value, bool) and value == 1): return True
    if value is False or (isinstance(value, (int,float)) and not isinstance(value, bool) and value == 0): return False
    if isinstance(value, str):
        value = value.strip().casefold()
        if value in ("true", "1"): return True
        if value in ("false", "0"): return False
    return None

RESEARCH_ADMISSION_POLICY = "review-required-research/v1"
RESEARCH_REVIEW_FLAGS = {
    "historical_sessions_not_independently_verified",
    "current_session_template_not_historical_proof",
    "open_interest_not_applicable",
}

def research_admission(dataset):
    """Return a bounded research-only admission record without changing source metadata."""
    if not isinstance(dataset, dict):
        return {"allowed": False, "policy_version": RESEARCH_ADMISSION_POLICY,
                "warning_flags": [], "blocking_reasons": ["dataset_not_object"]}
    status = dataset.get("status")
    flags = dataset.get("review_flags")
    reasons = []
    warnings = []
    if status in (None, "available"):
        allowed = True
    elif status == "review_required":
        allowed = True
        if not isinstance(flags, list) or not flags:
            allowed = False; reasons.append("review_flags_missing_or_invalid")
        else:
            unknown = [x for x in flags if not isinstance(x, str) or x not in RESEARCH_REVIEW_FLAGS]
            if unknown:
                allowed = False; reasons.append("unapproved_review_flags")
            warnings = [x for x in flags if isinstance(x, str)]
    else:
        allowed = False; reasons.append("dataset_status_not_admitted")
    if not isinstance(dataset.get("bars"), list):
        allowed = False; reasons.append("bars_not_readable_list")
    elif not dataset["bars"]:
        allowed = False; reasons.append("bars_empty")
    else:
        malformed = []
        for index, row in enumerate(dataset["bars"]):
            if not isinstance(row, dict):
                malformed.append(index); continue
            vals = [row.get(k) for k in ("open", "high", "low", "close")]
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)) for v in vals):
                malformed.append(index); continue
            o, h, l, c = map(float, vals)
            if not l <= min(o, c) <= max(o, c) <= h: malformed.append(index)
        if malformed:
            allowed = False; reasons.append("required_ohlc_invalid")
    errors = dataset.get("load_quality_errors")
    if errors:
        allowed = False; reasons.append("source_load_quality_errors")
    if dataset.get("unresolved_gap_evidence"):
        allowed = False; reasons.append("gap_evidence_unlocated")
    return {"allowed": allowed, "policy_version": RESEARCH_ADMISSION_POLICY,
            "warning_flags": warnings, "blocking_reasons": reasons,
            "source_status": status}

def gap_flag(value):
    """True means an explicit boundary; False means explicitly continuous; None is unknown."""
    if value is True: return True
    if value is False: return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value > 0: return True
        if value == 0: return False
        return None
    if isinstance(value, str):
        value = value.strip().casefold()
        if value in ("true", "yes"): return True
        if value in ("false", "no", "0", ""): return False if value != "" else None
        try:
            number = float(value)
            return True if number > 0 else False if number == 0 else None
        except ValueError:
            return None
    return None

def gap_before_row(row):
    """Boundary state immediately before row; positive numeric counts are boundaries."""
    values = [gap_flag(row.get(k)) for k in ("gap_before", "is_gap") if k in row]
    if any(v is True for v in values): return True
    if values and all(v is False for v in values): return False
    return None

def row_quality(row, *, research_context=False):
    """(usable, reason counts, diagnostics); absent legacy flags are tolerated as unknown."""
    reasons = {}
    if not isinstance(row, dict): return False, {"invalid_row": 1}, {"legacy_unknown_flags": 0}
    complete = parse_flag(row.get("is_complete"))
    if complete is False: reasons["incomplete"] = 1
    elif complete is None: reasons["unknown_quality"] = reasons.get("unknown_quality", 0) + 1
    legacy_unknown = 0
    for keys, reason in ((('gap_before','is_gap'), 'gap'), (('conflict','has_conflict','source_conflict'), 'conflict')):
        for key in keys:
            if key not in row:
                legacy_unknown += 1
                continue
            flag = gap_flag(row[key]) if reason == 'gap' else parse_flag(row[key])
            if flag is True and not (research_context and reason == 'gap'): reasons[reason] = reasons.get(reason, 0) + 1
            elif flag is None and not (research_context and row[key] is None): reasons["unknown_quality"] = reasons.get("unknown_quality", 0) + 1
            elif flag is None: legacy_unknown += 1
    vals = [row.get(k) for k in ('open','high','low','close')]
    if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(float(v)) for v in vals):
        reasons['invalid_ohlc'] = 1
    else:
        o,h,l,c = map(float, vals)
        if not l <= min(o,c) <= max(o,c) <= h: reasons['invalid_ohlc_shape'] = 1
    return not reasons, reasons, {"legacy_unknown_flags": legacy_unknown}

def valid_row(row, *, research_context=False): return row_quality(row, research_context=research_context)[0]

def condition_window_start(index, condition, *, evolution=False):
    """Earliest completed bar needed to calculate a feature at index."""
    feature = condition.get("feature")
    params = condition.get("params") or {}
    period = params.get("period", 1)
    if feature in ("ma_spread", "ma_relative_spread"): return index - max(period, params.get("other_period", period)) + 1
    if feature in ("ma_spread_change",): return index - params.get("lookback", 1) - max(period, params.get("other_period", period)) + 1
    if feature == "ma_spread_window_min": return index - params.get("window", 1) - max(period, params.get("other_period", period)) + 2
    if feature in ("ma_pair_slope_min", "ma_pair_relative_slope_min"): return index - params.get("lookback", 1) - max(period, params.get("other_period", period)) + 1
    if feature == "close_ma_gap": return index - period + 1
    if feature in ("ma_slope", "ma_relative_slope"): return index - params.get("lookback", 1) - period + 1
    if feature == "ma_slope_window_min": return index - params.get("window", 1) - params.get("lookback", 1) - period + 1
    if feature == "ma_curvature": return index - 2 * params.get("lookback", 1) - period + 1
    if feature == "ma_slope_ols": return index - params.get("lookback", 2) - period + 2
    return index

def cached_row_quality(rows, index, *, research_context=False, cache=None):
    key=("row",index,research_context)
    if cache is not None and key in cache: return cache[key]
    value=row_quality(rows[index],research_context=research_context)
    if cache is not None: cache[key]=value
    return value

def window_quality(rows, start, end, *, research_context=False, warmup_required=False, cache=None):
    """Validate a true dependency window, including local boundaries and explicit warmup vetoes."""
    if start < 0 or end >= len(rows) or start > end:
        return False, "insufficient_history"
    key=("window",start,end,research_context,warmup_required)
    if cache is not None and key in cache: return cache[key]
    for i in range(start, end + 1):
        row = rows[i]
        okay, reasons, _ = cached_row_quality(rows,i,research_context=research_context,cache=cache)
        if not okay:
            result=(False,next(iter(reasons), "unknown_quality"))
            if cache is not None: cache[key]=result
            return result
        if warmup_required:
            warm = parse_flag(row.get("warmup_sufficient"))
            warm_reason="warmup_insufficient" if warm is False else "warmup_unknown" if warm is None and not research_context else "warmup_invalid" if warm is None and research_context and row.get("warmup_sufficient") is not None else None
            if warm_reason:
                result=(False,warm_reason)
                if cache is not None: cache[key]=result
                return result
    for i in range(start + 1, end + 1):
        if gap_before_row(rows[i]) is True:
            result=(False,"gap")
            if cache is not None: cache[key]=result
            return result
    result=(True,None)
    if cache is not None: cache[key]=result
    return result

def new_diagnostics(total_rows=0):
    return {"total_rows": total_rows, "direction_count": 0, "in_range_rows": 0, "evaluated_candidates": 0,
            "matched_candidates": 0, "nonmatching_candidates": 0,
            "excluded_candidates": 0, "unprocessed_candidates": 0, "reasons": {}}

def count_reason(diag, reason, n=1):
    reasons = diag.setdefault("reasons", {})
    reasons[reason] = reasons.get(reason, 0) + n
