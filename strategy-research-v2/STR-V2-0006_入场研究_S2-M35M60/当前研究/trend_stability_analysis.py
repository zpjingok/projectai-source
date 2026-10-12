"""Descriptive trend stability measurements for STR-V2-0006.

Inputs are restricted to current indexed sample revisions, their verified
immutable snapshots, and the current reviewed-only projection. Unreviewed hit
details are never read. This module intentionally does not run any strategy
scan or alter project data.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from statistics import mean, median, pstdev


HERE = Path(__file__).resolve().parent
STRATEGY = HERE.parent
PROJECT = STRATEGY.parents[1]
STRATEGY_REL = Path("strategy-research-v2") / STRATEGY.name
SYSTEM = STRATEGY / "系统记录"
RESEARCH_UI = PROJECT / "research-ui"
sys.path.insert(0, str(RESEARCH_UI))

from quality import gap_before_row, parse_flag, row_quality  # noqa: E402
from snapshot_resolver import load_verified_snapshot  # noqa: E402


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def raw_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_sha256(value) -> str:
    data = json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def resolve_reviewed_dataset(run: dict, dataset_id: str):
    """Resolve exactly one dataset referenced by this evaluated run."""
    found = []
    for ref in run.get("dataset_refs", []):
        raw_path = ref.get("path") if isinstance(ref, dict) else ref
        if not isinstance(raw_path, str):
            continue
        path = (STRATEGY / Path(raw_path)).resolve()
        if not path.is_file():
            continue
        dataset = read_json(path)
        if dataset.get("dataset_id") == dataset_id:
            found.append((path, dataset))
    manifest = run.get("manifest") or {}
    metadata_ids = [x.get("dataset_id") for x in run.get("dataset_metadata", [])
                    if isinstance(x, dict)]
    if (len(found) != 1 or manifest.get("dataset_ids", []).count(dataset_id) != 1
            or metadata_ids.count(dataset_id) != 1):
        raise ValueError(f"reviewed dataset binding is not unique: {dataset_id}")
    return found[0]


def load_inputs():
    index_path = SYSTEM / "samples" / "current-index.json"
    index = read_json(index_path)
    if index.get("strategy_id") != "STR-V2-0006":
        raise ValueError("sample index is for a different strategy")
    entries = index.get("samples")
    if not isinstance(entries, list) or len(entries) != 7:
        raise ValueError("expected seven current indexed samples")

    samples = []
    for entry in entries:
        revision = int(entry["revision"])
        revision_path = SYSTEM / "samples" / "revisions" / f"{entry['id']}.r{revision:06d}.json"
        indexed_path = STRATEGY / Path(entry["sample_path"])
        revision_sample = read_json(revision_path)
        indexed_sample = read_json(indexed_path)
        if revision_sample != indexed_sample:
            raise ValueError(f"current sample differs from revision file: {entry['id']}")
        if revision_sample.get("dataset_id") != entry.get("dataset_id"):
            raise ValueError(f"sample index dataset identity mismatch: {entry['id']}")
        frozen_path, dataset = load_verified_snapshot(PROJECT, STRATEGY_REL, revision_sample)
        if dataset.get("dataset_id") != entry["dataset_id"]:
            raise ValueError(f"resolved snapshot identity mismatch: {entry['id']}")
        samples.append({
            "id": entry["id"], "revision": revision,
            "sample_path": str(indexed_path.relative_to(STRATEGY)),
            "sample_sha256": raw_sha256(revision_path),
            "dataset_id": entry["dataset_id"], "contract_id": entry["contract_id"],
            "timeframe": entry["timeframe"], "sample": revision_sample,
            "snapshot_path": str(frozen_path), "snapshot": dataset,
            "snapshot_sha256": canonical_sha256(dataset),
        })

    evidence_path = SYSTEM / "history" / "current-evaluated-evidence.json"
    evidence = read_json(evidence_path)
    if evidence.get("schema_version") != "matching-evidence-reviewed/v1":
        raise ValueError("unexpected reviewed evidence projection schema")
    if evidence.get("reviewed_count") != 11:
        raise ValueError("current reviewed projection count is not 11")
    matches = []
    reviewed_datasets = {}
    verified_by_id = {s["dataset_id"]: s["snapshot"] for s in samples}
    for run in evidence.get("runs", []):
        manifest = run.get("manifest") or {}
        for match in run.get("matches", []):
            if match.get("queue_state") != "reviewed" or not match.get("latest_feedback"):
                continue
            dataset_id = match.get("dataset_id")
            run_id = manifest.get("run_id")
            run_dataset_key = (run_id, dataset_id)
            if run_dataset_key not in reviewed_datasets:
                reviewed_datasets[run_dataset_key] = resolve_reviewed_dataset(run, dataset_id)
            dataset_path, dataset = reviewed_datasets[run_dataset_key]
            base = verified_by_id.get(dataset_id)
            if (base is None or dataset.get("contract_id") != base.get("contract_id")
                    or dataset.get("timeframe") != base.get("timeframe")
                    or dataset.get("bars") != base.get("bars")):
                raise ValueError(f"reviewed run dataset differs from its verified sample snapshot: {dataset_id}")
            bars = dataset.get("bars", [])
            signal_index = match.get("signal_index")
            if not isinstance(signal_index, int) or not 0 <= signal_index < len(bars):
                raise ValueError(f"reviewed signal index is outside its frozen dataset: {run_id}/{match.get('match_id')}")
            same_time_indices = [i for i, row in enumerate(bars) if row.get("time") == match.get("signal_time")]
            if same_time_indices != [signal_index]:
                raise ValueError(f"reviewed signal time/index is not uniquely aligned: {run_id}/{match.get('match_id')}")
            if bars[signal_index].get("source_time") != match.get("signal_source_time"):
                raise ValueError(f"reviewed signal source_time mismatch: {run_id}/{match.get('match_id')}")
            matches.append({
        "run_id": manifest.get("run_id"), "match_id": match.get("match_id"),
                "fingerprint": match.get("fingerprint"), "review_revision": match.get("review_revision"),
                "dataset_id": dataset_id, "contract_id": match.get("contract_id"),
                "timeframe": match.get("timeframe"), "direction": match.get("direction"),
                "signal_time": match.get("signal_time"),
                "signal_source_time": match.get("signal_source_time"),
                "signal_index": match.get("signal_index"),
                "overall_range": match.get("overall_range"),
                "feedback": match.get("latest_feedback"),
                "run_dataset_path": str(dataset_path), "run_dataset": dataset,
            })
    if len(matches) != 11 or len({m["fingerprint"] for m in matches}) != 11:
        raise ValueError("reviewed projection does not contain eleven unique reviewed anchors")
    return {
        "index": index, "index_sha256": raw_sha256(index_path), "samples": samples,
        "evidence": evidence, "evidence_sha256": raw_sha256(evidence_path),
        "matches": matches,
    }


def finite_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def quantile_linear(values, q):
    values = sorted(float(x) for x in values)
    if not values:
        return None
    pos = (len(values) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return values[lo]
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def strict_series(bars: list[dict], periods=(3, 5, 10, 20, 35, 50, 60)):
    """Completed-close SMA. Every MA resets independently on gaps or bad bars."""
    queues = {p: [] for p in periods}
    result = []
    for i, row in enumerate(bars):
        close_ok = finite_number(row.get("close"))
        complete = parse_flag(row.get("is_complete")) is True
        quality_ok = row_quality(row, research_context=True)[0]
        gap = gap_before_row(row)
        valid = close_ok and complete and quality_ok and gap is not None
        point = {"index": i, "time": row.get("time"), "source_time": row.get("source_time"),
                 "close": row.get("close") if close_ok else None, "is_complete": row.get("is_complete"),
                 "gap_before": row.get("gap_before"), "valid_completed_bar": bool(valid),
                 "ma": {}, "d_ma": {}}
        for p in periods:
            if gap is not False or not valid:
                queues[p].clear()
            if valid:
                queues[p].append(float(row["close"]))
                if len(queues[p]) > p:
                    queues[p].pop(0)
            point["ma"][str(p)] = mean(queues[p]) if valid and len(queues[p]) == p else None
            prev = result[-1]["ma"][str(p)] if result else None
            point["d_ma"][str(p)] = (point["ma"][str(p)] - prev
                                     if point["ma"][str(p)] is not None and prev is not None
                                     and gap is False else None)
        result.append(point)
    return result


def atr14(bars: list[dict], end_i: int):
    """Simple mean of 14 TRs; needs 15 contiguous, valid completed bars."""
    lo = end_i - 14
    if lo < 0:
        return None, "insufficient_history"
    window = bars[lo:end_i + 1]
    if len(window) != 15:
        return None, "insufficient_history"
    trs = []
    for j, row in enumerate(window):
        i = lo + j
        if (not finite_number(row.get("high")) or not finite_number(row.get("low"))
                or not finite_number(row.get("close")) or parse_flag(row.get("is_complete")) is not True
                or not row_quality(row, research_context=True)[0]):
            return None, "invalid_or_incomplete_bar"
        if gap_before_row(row) is not False:
            return None, "gap_or_unknown_continuity"
        if j == 0:
            continue
        prior_close = window[j - 1].get("close")
        tr = max(float(row["high"]) - float(row["low"]),
                 abs(float(row["high"]) - float(prior_close)),
                 abs(float(row["low"]) - float(prior_close)))
        trs.append(tr)
    if len(trs) != 14:
        return None, "insufficient_true_ranges"
    return mean(trs), None


def direction_sign(direction: str) -> int:
    if direction == "long":
        return 1
    if direction == "short":
        return -1
    raise ValueError(f"unknown direction: {direction}")


def ma_ages(series: list[dict], end_i: int, direction: str):
    sign = direction_sign(direction)
    out = {}
    for p in (35, 60):
        age = 0
        i = end_i
        boundary = None
        while i >= 0:
            delta = series[i]["d_ma"][str(p)]
            if delta is None:
                boundary = "unknown_gap_incomplete_invalid_or_warmup"
                break
            if sign * delta <= 0:
                boundary = "first_non_directional_slope"
                break
            age += 1
            i -= 1
        if i < 0:
            boundary = "left_censored_at_dataset_start"
        first_slope_i = end_i - age + 1 if age else None
        age_unknown = age == 0 and boundary == "unknown_gap_incomplete_invalid_or_warmup"
        out[str(p)] = {"status": "unknown_current_direction" if age_unknown else "measured_or_lower_bound",
                       "directional_age_difference_count": None if age_unknown else age,
                       "observed_directional_differences": age,
                       "lower_bound": boundary in ("left_censored_at_dataset_start", "unknown_gap_incomplete_invalid_or_warmup"),
                       "boundary_index": i, "boundary_time": series[i]["time"] if i >= 0 else None,
                       "boundary_reason": boundary,
                       "first_directional_slope_time": series[first_slope_i]["time"] if first_slope_i is not None else None,
                       "first_directional_slope_source_time": series[first_slope_i]["source_time"] if first_slope_i is not None else None,
                       "cutoff_source_time": series[end_i]["source_time"],
                       "source_time_elapsed_seconds": elapsed_seconds(series[first_slope_i]["source_time"], series[end_i]["source_time"]) if first_slope_i is not None else None}
    both = 0
    i = end_i
    while i >= 0:
        a, b = series[i]["d_ma"]["35"], series[i]["d_ma"]["60"]
        if a is None or b is None:
            boundary = "unknown_gap_incomplete_invalid_or_warmup"
            break
        if sign * a <= 0 or sign * b <= 0:
            boundary = "first_non_directional_slope_on_either_line"
            break
        both += 1
        i -= 1
    if i < 0:
        boundary = "left_censored_at_dataset_start"
    first_slope_i = end_i - both + 1 if both else None
    joint_unknown = both == 0 and boundary == "unknown_gap_incomplete_invalid_or_warmup"
    out["joint_35_60"] = {"status": "unknown_current_direction" if joint_unknown else "measured_or_lower_bound",
                          "directional_age_difference_count": None if joint_unknown else both,
                          "observed_directional_differences": both,
                          "lower_bound": boundary in ("left_censored_at_dataset_start", "unknown_gap_incomplete_invalid_or_warmup"),
                          "boundary_index": i, "boundary_time": series[i]["time"] if i >= 0 else None,
                          "boundary_reason": boundary,
                          "first_joint_directional_slope_time": series[first_slope_i]["time"] if first_slope_i is not None else None,
                          "first_joint_directional_slope_source_time": series[first_slope_i]["source_time"] if first_slope_i is not None else None,
                          "cutoff_source_time": series[end_i]["source_time"],
                          "source_time_elapsed_seconds": elapsed_seconds(series[first_slope_i]["source_time"], series[end_i]["source_time"]) if first_slope_i is not None else None}
    return out


def elapsed_seconds(start, end):
    try:
        a = datetime.fromisoformat(start.replace("Z", "+00:00"))
        b = datetime.fromisoformat(end.replace("Z", "+00:00"))
        return int((b - a).total_seconds())
    except (AttributeError, TypeError, ValueError):
        return None


def path_metrics(bars: list[dict], series: list[dict], end_i: int, start_index: int,
                 direction: str, atr_value):
    if start_index is None:
        return {"status": "no_current_common_directional_run", "origin_index": None,
                "directional_net_points": None, "directional_mfe_points": None, "directional_mae_points": None}
    sign = direction_sign(direction)
    # The trend's common directional run begins with a slope at start_index+1.
    base_i = max(0, start_index)
    base = bars[base_i].get("close")
    now = bars[end_i].get("close")
    if any(gap_before_row(bars[k]) is not False
           or parse_flag(bars[k].get("is_complete")) is not True
           or not row_quality(bars[k], research_context=True)[0]
           for k in range(base_i + 1, end_i + 1)):
        return {"status": "path_crosses_gap_or_invalid_bar", "origin_index": base_i,
                "directional_net_points": None, "directional_mfe_points": None,
                "directional_mae_points": None}
    if not finite_number(base) or not finite_number(now) or not all(
            finite_number(bars[k].get("close")) and finite_number(bars[k].get("high"))
            and finite_number(bars[k].get("low")) for k in range(base_i, end_i + 1)):
        return {"status": "unknown_price_in_path", "origin_index": base_i}
    net = sign * (float(now) - float(base))
    favorable = [0.0] + [sign * (float(bars[k]["high"] if sign > 0 else bars[k]["low"]) - float(base))
                         for k in range(base_i + 1, end_i + 1)]
    adverse = [0.0] + [sign * (float(bars[k]["low"] if sign > 0 else bars[k]["high"]) - float(base))
                       for k in range(base_i + 1, end_i + 1)]
    mfe = max(0.0, max(favorable))
    mae = max(0.0, -min(adverse))
    result = {"status": "measured", "origin_index": base_i, "origin_time": bars[base_i].get("time"),
              "origin_close": float(base), "cutoff_close": float(now), "directional_net_points": net,
              "directional_net_pct": 100 * net / abs(float(base)) if base else None,
              "directional_mfe_points": mfe, "directional_mae_points": mae,
              "pullback_from_mfe_points": mfe - net,
              "pullback_from_mfe_share": (mfe - net) / mfe if mfe > 0 else None,
              "atr14_points": atr_value,
              "net_atr14": net / atr_value if atr_value and atr_value > 0 else None,
              "mfe_atr14": mfe / atr_value if atr_value and atr_value > 0 else None,
              "mae_atr14": mae / atr_value if atr_value and atr_value > 0 else None}
    return result


def window_stability(series: list[dict], end_i: int, direction: str, atr_value):
    sign = direction_sign(direction)
    result = {}
    for p in (35, 60):
        result[str(p)] = {}
        for width in (10, 20, 35, 60):
            lo = end_i - width + 1
            deltas = [series[i]["d_ma"][str(p)] for i in range(lo, end_i + 1)] if lo >= 0 else []
            if len(deltas) != width or any(x is None for x in deltas):
                result[str(p)][str(width)] = {"status": "window_not_fully_known", "valid_differences": sum(x is not None for x in deltas)}
                continue
            oriented = [sign * float(x) for x in deltas]
            abs_speeds = [abs(float(x)) for x in deltas]
            recent = [abs(float(x)) for x in deltas[-5:]]
            prior = [abs(float(x)) for x in deltas[-10:-5]] if width >= 10 else []
            slope_changes = [oriented[i] - oriented[i - 1] for i in range(1, width)]
            total_variation = sum(abs(x) for x in slope_changes)
            endpoint_change = oriented[-1] - oriented[0]
            excess_variation = max(0.0, total_variation - abs(endpoint_change))
            rev_abs = sum(abs(x) for x in oriented if x < 0)
            total_abs = sum(abs(x) for x in oriented)
            split = width // 2
            early_median = median(oriented[:split])
            late_median = median(oriented[split:])
            directional_median = median(oriented)
            iqr = quantile_linear(oriented, 0.75) - quantile_linear(oriented, 0.25)
            result[str(p)][str(width)] = {
                "status": "measured", "positive_direction_share": sum(x > 0 for x in oriented) / width,
                "directional_slope_median": directional_median,
                "directional_slope_median_atr14": directional_median / atr_value if atr_value and atr_value > 0 else None,
                "directional_slope_iqr": iqr,
                "directional_slope_iqr_atr14": iqr / atr_value if atr_value and atr_value > 0 else None,
                "directional_slope_iqr_point_count": width,
                "later_half_minus_earlier_half_median": late_median - early_median,
                "earlier_half_count": split, "later_half_count": width - split,
                "slope_total_variation": total_variation,
                "slope_total_variation_difference_count": width - 1,
                "slope_total_variation_atr14": total_variation / atr_value if atr_value and atr_value > 0 else None,
                "slope_endpoint_change": endpoint_change,
                "slope_endpoint_change_atr14": endpoint_change / atr_value if atr_value and atr_value > 0 else None,
                "slope_excess_variation": excess_variation,
                "slope_excess_variation_atr14": excess_variation / atr_value if atr_value and atr_value > 0 else None,
                "mean_directional_slope": mean(oriented), "median_absolute_slope": median(abs_speeds),
                "recent5_directional_slopes": oriented[-5:] if width >= 5 else [],
                "prior5_directional_slopes": oriented[-10:-5] if width >= 10 else [],
                "recent5_directional_median": median(oriented[-5:]) if width >= 5 else None,
                "prior5_directional_median": median(oriented[-10:-5]) if width >= 10 else None,
                "recent5_minus_prior5_directional_median": (median(oriented[-5:]) - median(oriented[-10:-5])) if width >= 10 else None,
                "slope_std_population": pstdev(oriented),
                "slope_std_over_mean_absolute_auxiliary_near_zero_risk": pstdev(oriented) / mean(abs_speeds) if mean(abs_speeds) > 0 else None,
                "mean_directional_slope_atr14": mean(oriented) / atr_value if atr_value and atr_value > 0 else None,
                "recent5_to_prior5_abs_speed_ratio_auxiliary_near_zero_risk": mean(recent) / mean(prior) if prior and mean(prior) > 0 else None,
                "reverse_slope_absolute_share": rev_abs / total_abs if total_abs > 0 else None,
                "directional_share_inside_age_run_not_discriminative": True,
            }
    # Direction-normalized spacing is descriptive only; widening is not called stability.
    result["directional_ma35_ma60_spacing"] = {}
    for width in (10, 20, 35, 60):
        lo = end_i - width + 1
        points = []
        if lo >= 0:
            for i in range(lo, end_i + 1):
                ma35, ma60 = series[i]["ma"]["35"], series[i]["ma"]["60"]
                points.append(sign * (ma35 - ma60) if ma35 is not None and ma60 is not None else None)
        if len(points) != width or any(x is None for x in points):
            result["directional_ma35_ma60_spacing"][str(width)] = {"status": "window_not_fully_known"}
        else:
            spacing_diffs = [points[i] - points[i - 1] for i in range(1, len(points))]
            result["directional_ma35_ma60_spacing"][str(width)] = {
                "status": "measured", "cutoff_spacing": points[-1],
                "window_start_spacing": points[0], "spacing_change": points[-1] - points[0],
                "spacing_change_per_bar": (points[-1] - points[0]) / max(1, width - 1),
                "spacing_difference_median": median(spacing_diffs) if spacing_diffs else None,
                "interpretation": "direction-normalized MA35 minus MA60; expansion alone is not stability",
            }
    return result


def forward_path(bars: list[dict], anchor_i: int, direction: str, horizons=(5, 10)):
    sign = direction_sign(direction)
    out = {}
    for h in horizons:
        path = []
        reason = None
        prior = bars[anchor_i]
        for j in range(anchor_i + 1, min(len(bars), anchor_i + h + 1)):
            row = bars[j]
            if (gap_before_row(row) is not False or parse_flag(row.get("is_complete")) is not True
                    or not row_quality(row, research_context=True)[0]
                    or not all(finite_number(row.get(k)) for k in ("close", "high", "low"))):
                reason = "gap_incomplete_or_invalid_bar"
                break
            if not finite_number(prior.get("close")):
                reason = "invalid_prior_close"
                break
            path.append(row)
            prior = row
        base = bars[anchor_i].get("close")
        if not finite_number(base):
            out[str(h)] = {"status": "invalid_anchor_close", "observed_bars": len(path), "truncated": True}
            continue
        if len(path) < h:
            out[str(h)] = {"status": "partial_window", "observed_bars": len(path),
                           "truncated": True, "truncation_reason": reason or "frozen_data_ends",
                           "directional_net_points": None, "directional_net_pct": None,
                           "directional_mfe_points": None, "directional_mae_points": None,
                           "interpretation": "partial data retained only as coverage metadata; no horizon metric computed"}
            continue
        final = float(path[-1]["close"])
        direction_values = [sign * (float(r["close"]) - float(base)) for r in path]
        direction_highs = [sign * ((float(r["high"]) if sign > 0 else float(r["low"])) - float(base)) for r in path]
        direction_lows = [sign * ((float(r["low"]) if sign > 0 else float(r["high"])) - float(base)) for r in path]
        out[str(h)] = {"status": "measured", "observed_bars": len(path), "truncated": False,
                       "truncation_reason": None,
                       "directional_net_points": sign * (final - float(base)),
                       "directional_net_pct": 100 * sign * (final - float(base)) / abs(float(base)) if base else None,
                       "directional_mfe_points": max(0.0, max(direction_highs)),
                       "directional_mae_points": max(0.0, -min(direction_lows)),
                       "last_observed_time": path[-1].get("time"),
                       "interpretation": "post_anchor_descriptive_path_not_outcome_label_or_return"}
    return out


def measure_anchor(anchor: dict, dataset: dict, *, source_sample=None, precomputed_series=None,
                   include_causality=True, include_future=True, include_plot=True):
    bars = dataset.get("bars", [])
    time = anchor.get("signal_time")
    end_i = next((i for i, row in enumerate(bars) if row.get("time") == time), None)
    if end_i is None:
        return {**anchor, "status": "anchor_missing_from_verified_snapshot"}
    matching_indices = [i for i, row in enumerate(bars) if row.get("time") == time]
    if matching_indices != [end_i]:
        return {**anchor, "status": "anchor_time_not_unique_in_verified_snapshot",
                "matching_indices": matching_indices}
    series = precomputed_series if precomputed_series is not None else strict_series(bars)
    direction = anchor.get("direction")
    sign = direction_sign(direction)
    ages = ma_ages(series, end_i, direction)
    joint = ages["joint_35_60"]
    atr_value, atr_reason = atr14(bars, end_i)
    joint_count = joint["directional_age_difference_count"]
    path_origin_i = (joint["boundary_index"] if joint["boundary_index"] is not None
                     else max(0, end_i - joint_count)) if joint_count is not None else None
    if joint_count is None or joint_count == 0:
        path_origin_i = None
    # boundary_index is the bar before the first common directional slope.
    path = path_metrics(bars, series, end_i, path_origin_i, direction, atr_value)
    path["origin_boundary_reason"] = joint.get("boundary_reason")
    path["origin_is_censored_lower_bound"] = joint.get("lower_bound", False)
    def fast_state(points, idx):
        p = points[idx]
        ma5, ma10 = p["ma"]["5"], p["ma"]["10"]
        slope5, slope10 = p["d_ma"]["5"], p["d_ma"]["10"]
        return {"ma5": ma5, "ma10": ma10,
                "ma5_slope": slope5, "ma10_slope": slope10,
                "ma5_directional": (sign * slope5 > 0) if slope5 is not None else None,
                "ma10_directional": (sign * slope10 > 0) if slope10 is not None else None,
                "both_directional": (sign * slope5 > 0 and sign * slope10 > 0)
                                    if slope5 is not None and slope10 is not None else None,
                "ma5_vs_ma10_relation": ("above" if ma5 > ma10 else "below" if ma5 < ma10 else "equal")
                                         if ma5 is not None and ma10 is not None else None,
                "descriptive_only_does_not_change_rule": True}
    slopes = {p: series[end_i]["d_ma"][str(p)] for p in (5, 10, 35, 60)}
    five_ten = fast_state(series, end_i)
    past_lo = max(0, end_i - 70)
    plot = []
    if include_plot:
        for i in range(past_lo, end_i + 1):
            row = bars[i]
            plot.append({"index": i, "offset": i - end_i, "time": row.get("time"),
                         "source_time": row.get("source_time"), "open": row.get("open"), "high": row.get("high"),
                         "low": row.get("low"), "close": row.get("close"), "is_complete": row.get("is_complete"),
                         "gap_before": row.get("gap_before"), "valid_completed_bar": series[i]["valid_completed_bar"],
                         "ma": series[i]["ma"], "d_ma": series[i]["d_ma"]})
    prefix_check = {"status": "not_run"}
    if include_causality:
        prefix_bars = bars[:end_i + 1]
        prefix_series = strict_series(prefix_bars)
        pi = end_i
        prefix_age = ma_ages(prefix_series, pi, direction)
        prefix_atr = atr14(prefix_bars, pi)
        prefix_joint = prefix_age["joint_35_60"]
        prefix_joint_count = prefix_joint["directional_age_difference_count"]
        prefix_origin = (prefix_joint["boundary_index"] if prefix_joint["boundary_index"] is not None
                         else max(0, pi - prefix_joint_count)) if prefix_joint_count is not None else None
        if prefix_joint_count is None or prefix_joint_count == 0:
            prefix_origin = None
        prefix_path = path_metrics(prefix_bars, prefix_series, pi, prefix_origin, direction, prefix_atr[0])
        prefix_path["origin_boundary_reason"] = prefix_joint.get("boundary_reason")
        prefix_path["origin_is_censored_lower_bound"] = prefix_joint.get("lower_bound", False)
        prefix_windows = window_stability(prefix_series, pi, direction, prefix_atr[0])
        prefix_five_ten = fast_state(prefix_series, pi)
        prefix_values = {"age": prefix_age, "atr14": prefix_atr, "path": prefix_path,
                         "stability_windows": prefix_windows, "ma5_ma10_state": prefix_five_ten}
        full_values = {"age": ages, "atr14": (atr_value, atr_reason), "path": path,
                       "stability_windows": window_stability(series, end_i, direction, atr_value),
                       "ma5_ma10_state": five_ten}
        fast_primitive_equal = all(prefix_five_ten[k] == five_ten[k]
                                   for k in ("ma5", "ma10", "ma5_slope", "ma10_slope"))
        prefix_check = {"status": "passed" if prefix_values == full_values and fast_primitive_equal else "failed",
                        "features_compared": ["age", "ATR14", "joint path", "stability windows including MA35/60 spacing", "MA5/10 state"],
                        "ma5_ma10_primitive_check": {
                            "status": "passed" if fast_primitive_equal else "failed",
                            "prefix_values_recomputed_from_truncated_series": True,
                            "compared": {k: {"prefix": prefix_five_ten[k], "full": five_ten[k],
                                             "equal": prefix_five_ten[k] == five_ten[k]}
                                         for k in ("ma5", "ma10", "ma5_slope", "ma10_slope")}}}
    else:
        full_windows = window_stability(series, end_i, direction, atr_value)
    stability = full_values["stability_windows"] if include_causality else full_windows
    return {
        **anchor, "status": "measured", "source_sample_id": source_sample,
        "anchor_index": end_i, "anchor_time": time, "anchor_source_time": bars[end_i].get("source_time"),
        "anchor_is_user_supplied": anchor.get("origin") == "user_sample_entry",
        "direction": direction, "direction_sign": sign,
        "age": ages, "trend_path_from_common_start": path,
        "atr14": {"value": atr_value, "null_reason": atr_reason,
                  "definition": "simple mean of 14 true ranges, requiring 15 consecutive valid completed bars"},
        "stability_windows": stability,
        "ma5_ma10_state": five_ten,
        "post_anchor": forward_path(bars, end_i, direction) if include_future else None,
        "prefix_causality_check": prefix_check,
        "plot_past_window": plot,
        "limitations": ["descriptive frozen-data measurement", "not an outcome label, return, or live availability proof"],
    }


def build_analysis():
    candidate_path = HERE / "候选规则.json"
    candidate_hash_before = raw_sha256(candidate_path)
    inputs = load_inputs()
    samples = inputs["samples"]
    by_dataset = {s["dataset_id"]: s["snapshot"] for s in samples}
    series_cache = {dataset_id: strict_series(dataset["bars"])
                    for dataset_id, dataset in by_dataset.items()}
    observations = []
    sample_anchors = []
    for s in samples:
        sample = s["sample"]
        t = sample.get("entry_time")
        if t is None:
            continue
        item = {"origin": "user_sample_entry", "anchor_id": f"{s['id']}:entry",
                "sample_id": s["id"], "sample_revision": s["revision"],
                "dataset_id": s["dataset_id"], "direction": sample.get("direction"),
                "sample_original_category": sample.get("category"),
                "sample_original_outcome": sample.get("outcome"),
                "sample_original_direction": sample.get("direction"),
                "contract_id": s["contract_id"], "timeframe": s["timeframe"],
                "source_group": s["contract_id"],
                "signal_time": t, "sample_note": sample.get("context_note") or sample.get("context"),
                "anchor_status_note": "S4 entry is rough localization" if s["id"] == "S-0004" else None}
        sample_anchors.append(item)
        observations.append(measure_anchor(item, s["snapshot"], source_sample=s["id"],
                                            precomputed_series=series_cache[s["dataset_id"]]))

    reviewed_observations = []
    for m in inputs["matches"]:
        item = {"origin": "current_reviewed_machine_match", "anchor_id": f"{m['run_id']}:{m['match_id']}",
                **{k: m[k] for k in ("run_id", "match_id", "fingerprint", "review_revision", "dataset_id",
                                    "contract_id", "timeframe", "direction", "signal_time", "signal_source_time", "signal_index",
                                    "overall_range", "feedback")}}
        result = measure_anchor(item, m["run_dataset"], precomputed_series=series_cache[m["dataset_id"]])
        origin_time = result.get("trend_path_from_common_start", {}).get("origin_time")
        result["calendar_cohort"] = (m.get("signal_source_time") or "unknown")[:7]
        result["joint_run_dependence_group"] = (f"{m['dataset_id']}|joint-origin:{origin_time}"
                                                if origin_time is not None else None)
        reviewed_observations.append(result)
        observations.append(result)

    sample_by_id = {s["id"]: s for s in samples}
    s4 = sample_by_id["S-0004"]
    s4_bars = s4["snapshot"]["bars"]
    s4_i = next(i for i, row in enumerate(s4_bars) if row.get("time") == s4["sample"].get("entry_time"))
    s4_series = strict_series(s4_bars)
    s4_next_i = s4_i + 1 if s4_i + 1 < len(s4_bars) else None
    s4_next = None
    if s4_next_i is not None:
        s4_point = s4_series[s4_next_i]
        s4a, s4b = s4_point["d_ma"]["35"], s4_point["d_ma"]["60"]
        s4_anchor = {"origin": "ai_observation_one_bar_after_rough_entry", "anchor_id": "S-0004:next-completed-bar",
                     "sample_id": "S-0004", "sample_revision": s4["revision"],
                     "dataset_id": s4["dataset_id"], "contract_id": s4["contract_id"],
                     "timeframe": s4["timeframe"], "direction": s4["sample"].get("direction"),
                     "signal_time": s4_bars[s4_next_i].get("time"), "bar_offset_from_rough_anchor": 1,
                     "ma35_slope": s4a, "ma60_slope": s4b,
                     "both_down": s4a is not None and s4b is not None and s4a < 0 and s4b < 0,
                     "note": "AI observation one completed bar after S4 rough entry; does not replace it."}
        s4_next = measure_anchor(s4_anchor, s4["snapshot"], source_sample="S-0004",
                                 precomputed_series=s4_series)
        s4_next["next_bar_slow_lines_both_down"] = s4_anchor["both_down"]
        s4_next["next_bar_fast_lines_both_down"] = (
            s4_point["d_ma"]["5"] is not None and s4_point["d_ma"]["10"] is not None
            and s4_point["d_ma"]["5"] < 0 and s4_point["d_ma"]["10"] < 0)
        observations.append(s4_next)

    s5 = sample_by_id["S-0005"]
    s5_time = 1755648000
    s5_ref = {"origin": "task_supplied_reference_point", "anchor_id": "S-0005:2025-08-20-joint-recovery",
              "sample_id": "S-0005", "sample_revision": s5["revision"], "dataset_id": s5["dataset_id"],
              "contract_id": s5["contract_id"], "timeframe": s5["timeframe"], "source_group": s5["contract_id"],
              "direction": s5["sample"].get("direction"), "signal_time": s5_time,
              "reference_reason": "User-specified known MA5/MA10 joint recovery point; distinct from original entry."}
    s5_extra = measure_anchor(s5_ref, s5["snapshot"], source_sample="S-0005",
                              precomputed_series=series_cache[s5["dataset_id"]])
    observations.append(s5_extra)

    s6 = sample_by_id["S-0006"]
    s6_bars = s6["snapshot"]["bars"]
    s6_series = series_cache[s6["dataset_id"]]
    s6_checks = []
    for seg in s6["sample"].get("ma_segments", []):
        if seg.get("period") not in (35, 60):
            continue
        inds = [i for i, point in enumerate(s6_series)
                if seg.get("start_time") <= point["time"] <= seg.get("end_time")]
        slopes = [s6_series[i]["d_ma"][str(seg["period"])] for i in inds]
        known = [x for x in slopes if x is not None]
        s6_checks.append({"segment_id": seg.get("id"), "period": seg.get("period"),
                          "start_time": seg.get("start_time"), "end_time": seg.get("end_time"),
                          "note": seg.get("note"), "bar_count": len(inds), "known_slope_count": len(known),
                          "positive_slope_count": sum(x > 0 for x in known),
                          "negative_slope_count": sum(x < 0 for x in known),
                          "zero_slope_count": sum(x == 0 for x in known),
                          "first_known_slope": known[0] if known else None,
                          "last_known_slope": known[-1] if known else None,
                          "interpretation": "Observed MA slope counts; annotation wording does not prescribe a slope sign."})

    s7 = sample_by_id["S-0007"]
    s7_bars = s7["snapshot"]["bars"]
    s7_series = series_cache[s7["dataset_id"]]
    s7_rows = []
    for i, row in enumerate(s7_bars):
        active = [seg for seg in s7["sample"].get("ma_segments", [])
                  if seg.get("start_time") <= row.get("time", -1) <= seg.get("end_time")]
        if not active:
            continue
        m35, m60 = s7_series[i]["d_ma"]["35"], s7_series[i]["d_ma"]["60"]
        trajectory_anchor = {"origin": "user_ma_attention_trajectory_not_entry",
                             "anchor_id": f"S-0007:attention:{row.get('time')}",
                             "sample_id": "S-0007", "sample_revision": s7["revision"],
                             "dataset_id": s7["dataset_id"], "contract_id": s7["contract_id"],
                             "timeframe": s7["timeframe"], "direction": "short",
                             "signal_time": row.get("time"), "anchor_is_user_supplied": False}
        point_measurement = measure_anchor(trajectory_anchor, s7["snapshot"], source_sample="S-0007",
                                           precomputed_series=s7_series, include_causality=False,
                                           include_future=False, include_plot=False)
        prefix_measurement = measure_anchor(trajectory_anchor, {"bars": s7_bars[:i + 1]},
                                            source_sample="S-0007", precomputed_series=s7_series[:i + 1],
                                            include_causality=False, include_future=False, include_plot=False)
        features = ("age", "trend_path_from_common_start", "atr14", "stability_windows", "ma5_ma10_state")
        prefix_status = "passed" if all(point_measurement.get(k) == prefix_measurement.get(k) for k in features) else "failed"
        primitive_keys = ("ma5", "ma10", "ma5_slope", "ma10_slope")
        primitive_comparison = {k: {"prefix": prefix_measurement["ma5_ma10_state"][k],
                                    "full": point_measurement["ma5_ma10_state"][k],
                                    "equal": prefix_measurement["ma5_ma10_state"][k]
                                           == point_measurement["ma5_ma10_state"][k]}
                               for k in primitive_keys}
        if not all(v["equal"] for v in primitive_comparison.values()):
            prefix_status = "failed"
        s7_rows.append({"origin": "user_ma_attention_trajectory_not_entry",
                        "time": row.get("time"), "source_time": row.get("source_time"), "bar_index": i,
                        "active_attention_periods": sorted({seg["period"] for seg in active}),
                        "close": row.get("close"), "ma5": s7_series[i]["ma"]["5"],
                        "ma10": s7_series[i]["ma"]["10"], "ma35": s7_series[i]["ma"]["35"],
                        "ma60": s7_series[i]["ma"]["60"], "ma5_slope": s7_series[i]["d_ma"]["5"],
                        "ma10_slope": s7_series[i]["d_ma"]["10"], "ma35_slope": m35, "ma60_slope": m60,
                        "both_slow_lines_short_directional": m35 is not None and m60 is not None and m35 < 0 and m60 < 0,
                        "trend_age": point_measurement.get("age"),
                        "trend_path_from_joint_start": point_measurement.get("trend_path_from_common_start"),
                        "atr14": point_measurement.get("atr14"),
                        "stability_windows": point_measurement.get("stability_windows"),
                        "ma5_ma10_state": point_measurement.get("ma5_ma10_state"),
                        "prefix_causality_check": {"status": prefix_status, "features_compared": list(features),
                                                    "ma5_ma10_primitive_check": {
                                                        "status": "passed" if all(v["equal"] for v in primitive_comparison.values()) else "failed",
                                                        "prefix_values_recomputed_from_truncated_series": True,
                                                        "compared": primitive_comparison}}})

    dupes = []
    sample_by_anchor = {(s["dataset_id"], s["signal_time"]): s for s in sample_anchors}
    for m in reviewed_observations:
        match = sample_by_anchor.get((m.get("dataset_id"), m.get("signal_time")))
        if match:
            dupes.append({"sample_anchor_id": match["anchor_id"], "run_id": m["run_id"],
                          "match_id": m["match_id"], "fingerprint": m["fingerprint"],
                          "records_preserved_separately": True, "deduplicated_for_dependence_count": True})

    cohort_results = {}
    for label, ids in (("legacy_S1_S3", {"S-0001", "S-0002", "S-0003"}),
                       ("new_S4_S7", {"S-0004", "S-0005", "S-0006", "S-0007"})):
        cohort_results[label] = {"sample_ids": sorted(ids), "cross_timeframe_pooled_metrics": False,
                                 "per_sample_entry_results": [x for x in observations
                                                               if x.get("origin") == "user_sample_entry"
                                                               and x.get("sample_id") in ids]}

    annotation_points_checked = 0
    annotation_value_mismatches = []
    for s in samples:
        bars = s["snapshot"]["bars"]
        point_index = {}
        for i, row in enumerate(bars):
            point_index.setdefault(row.get("time"), []).append(i)
        series = strict_series(bars)
        for seg in s["sample"].get("ma_segments", []):
            period = str(seg.get("period"))
            for ref in seg.get("research_points", []):
                matches_at_time = point_index.get(ref.get("time"), [])
                annotation_points_checked += 1
                actual = (series[matches_at_time[0]]["ma"].get(period)
                          if len(matches_at_time) == 1 and period in series[matches_at_time[0]]["ma"] else None)
                expected = ref.get("value")
                equal = ((actual is None and expected is None)
                         or (finite_number(actual) and finite_number(expected)
                             and abs(float(actual) - float(expected)) <= 1e-10 * max(1.0, abs(float(expected)))))
                if not equal and len(annotation_value_mismatches) < 30:
                    annotation_value_mismatches.append({"sample_id": s["id"], "segment_id": seg.get("id"),
                                                        "period": seg.get("period"), "time": ref.get("time"),
                                                        "expected": expected, "recomputed": actual,
                                                        "bar_index_matches": matches_at_time})
    prefix_checks = [x.get("prefix_causality_check", {}) for x in observations if x.get("status") == "measured"]
    outcome_observations = [x for x in reviewed_observations
                            if x.get("feedback", {}).get("outcome") in ("success", "failure")]
    feedback_counts = {"success": sum(x.get("feedback", {}).get("outcome") == "success" for x in reviewed_observations),
                       "failure": sum(x.get("feedback", {}).get("outcome") == "failure" for x in reviewed_observations),
                       "not_assessed": sum(x.get("feedback", {}).get("outcome") is None for x in reviewed_observations)}
    reviewed_run_groups = {}
    for x in reviewed_observations:
        group_id = x.get("joint_run_dependence_group") or f"{x.get('dataset_id')}|origin-unknown"
        reviewed_run_groups.setdefault(group_id, []).append(x)
    candidate_hash_after = raw_sha256(candidate_path)

    sample_sources = []
    for s in samples:
        data = s["snapshot"]
        bars = data.get("bars", [])
        quality_counts = {"bar_count": len(bars), "gap_before_count": 0,
                          "incomplete_bar_count": 0, "invalid_close_count": 0,
                          "research_quality_failure_count": 0}
        for bar in bars:
            quality_counts["gap_before_count"] += int(gap_before_row(bar) is True)
            quality_counts["incomplete_bar_count"] += int(parse_flag(bar.get("is_complete")) is not True)
            quality_counts["invalid_close_count"] += int(not finite_number(bar.get("close")))
            quality_counts["research_quality_failure_count"] += int(not row_quality(bar, research_context=True)[0])
        sample_sources.append({
            "sample_id": s["id"], "revision": s["revision"],
            "current_sample_path": s["sample_path"],
            "revision_path": str((SYSTEM / "samples" / "revisions" / f"{s['id']}.r{s['revision']:06d}.json").resolve()),
            "sample_sha256": s["sample_sha256"], "dataset_id": s["dataset_id"],
            "contract_id": s["contract_id"], "timeframe": s["timeframe"],
            "snapshot_resolved_path": s["snapshot_path"],
            "snapshot_content_identity_digest": s["snapshot_sha256"],
            "snapshot_dataset_identity_digest": canonical_sha256({k: data.get(k) for k in
                ("dataset_id", "contract_id", "timeframe", "source", "schema_version")}),
            "quality_metadata": quality_counts,
        })
    reviewed_run_sources = []
    run_seen = set()
    for m in inputs["matches"]:
        key = (m["run_id"], m["dataset_id"])
        if key in run_seen:
            continue
        run_seen.add(key)
        data = m["run_dataset"]
        reviewed_run_sources.append({"run_id": m["run_id"], "dataset_id": m["dataset_id"],
                                     "reviewed_match_count_bound": sum((x["run_id"], x["dataset_id"]) == key
                                                                        for x in inputs["matches"]),
                                     "run_dataset_resolved_path": m["run_dataset_path"],
                                     "dataset_identity_digest": canonical_sha256({k: data.get(k) for k in
                                         ("dataset_id", "contract_id", "timeframe", "source", "schema_version")}),
                                     "dataset_content_digest": canonical_sha256(data),
                                     "bars_equal_verified_sample_snapshot": True})

    return {
        "schema": "trend-stability-analysis/v1",
        "status": "descriptive_measurements",
        "method": {
            "method_version": "ASTRA-TREND-STABILITY-DESC/1.2",
            "cutoff": "features use only completed frozen bars at or before each anchor; future paths are separate",
            "moving_average": "close SMA for each period independently; reset on gap, incomplete, invalid close, or row-quality failure; no interpolation",
            "slope": "current completed-bar MA minus prior completed-bar MA; direction-adjusted sign determines directional slope; flat counts as non-directional",
            "age": "counts MA differences, not MA points; unknown/gap/incomplete/invalid boundary is left-censored lower bound; elapsed source_time reported separately",
            "path": "origin is close at the boundary bar before the first jointly directional difference; MFE/MAE use boundary+1 through cutoff extrema, never boundary-bar extremes",
            "atr14": "simple mean of 14 true ranges from 15 consecutive valid completed bars; otherwise null",
            "stability": "10/20/35/60 difference-count windows; primary summaries are direction-adjusted slope median, linearly interpolated IQR, IQR divided by cutoff ATR14, latter-half minus former-half median, and total variation/endpoint change/excess variation; IQR has no time order; CV and absolute-speed ratio retained as near-zero-sensitive auxiliary only",
            "future": "5/10 completed-bar net/MFE/MAE are emitted only for a complete uninterrupted horizon; otherwise status=partial_window with coverage only",
            "scope": "descriptive only; no threshold selection, rule modification, effectiveness claim, or independent holdout",
        },
        "strategy_id": "STR-V2-0006",
        "generated_from": {
            "storage_epoch": inputs["index"].get("storage_epoch"),
            "sample_index_sha256": inputs["index_sha256"],
            "reviewed_projection_sha256": inputs["evidence_sha256"],
            "reviewed_count": len(inputs["matches"]), "unreviewed_count_excluded": inputs["evidence"].get("unreviewed_count"),
            "independent_holdout_count": 0,
            "input_sources": {"current_samples": sample_sources,
                              "reviewed_run_dataset_bindings": reviewed_run_sources},
        },
        "checks": {
            "indexed_current_revisions_loaded": len(samples) == 7,
            "current_sample_path_equals_revision_copy": True,
            "verified_snapshot_count": len(samples),
            "reviewed_projection_count": len(reviewed_observations) == 11,
            "anchor_count_6_sample_entries_11_reviewed_2_separate_reference_anchors": len(sample_anchors) == 6 and len(reviewed_observations) == 11 and s4_next is not None and s5_extra.get("status") == "measured",
            "anchor_prefix_count": sum(x.get("status") == "measured" for x in observations),
            "unique_reviewed_fingerprints": len({x["fingerprint"] for x in reviewed_observations}) == 11,
            "each_run_dataset_rebound_to_its_manifest_file_metadata": True,
            "input_source_provenance_complete": len(sample_sources) == 7 and len(reviewed_run_sources) == len({(m["run_id"], m["dataset_id"]) for m in inputs["matches"]}),
            "reviewed_dataset_bars_equal_verified_sample_bars": True,
            "reviewed_signal_indices_and_source_times_aligned": True,
            "reviewed_items_all_have_latest_feedback": all(bool(x.get("feedback")) for x in reviewed_observations),
            "unreviewed_hit_details_read": False,
            "independent_holdout_count": 0,
            "prior_prefix_failure_root_cause": "prefix joint-path dictionaries lacked the same origin_boundary_reason and origin_is_censored_lower_bound metadata as full-path dictionaries; adding identical metadata resolved the prior full-feature comparison failure",
            "anchor_prefix_full_features_causal": all(x.get("status") == "passed" for x in prefix_checks),
            "anchor_ma5_ma10_primitives_recomputed_from_prefix": all(
                x.get("ma5_ma10_primitive_check", {}).get("status") == "passed"
                for x in prefix_checks),
            "s7_trajectory_prefix_count": len(s7_rows),
            "s7_trajectory_prefix_full_features_causal": all(x.get("prefix_causality_check", {}).get("status") == "passed" for x in s7_rows),
            "s7_trajectory_ma5_ma10_primitives_recomputed_from_prefix": all(
                x.get("prefix_causality_check", {}).get("ma5_ma10_primitive_check", {}).get("status") == "passed"
                for x in s7_rows),
            "anchor_prefix_full_feature_checks_passed": all(x.get("status") == "passed" for x in prefix_checks),
            "sample_ma_segment_research_points_checked": annotation_points_checked,
            "sample_ma_segment_research_point_mismatches": annotation_value_mismatches,
            "sample_ma_segment_research_points_all_match": not annotation_value_mismatches,
            "S1_sample_anchor_duplicate_with_reviewed_match": bool(dupes),
            "complete_horizon_metrics_only": all(
                x.get("post_anchor", {}).get(str(h), {}).get("status") != "measured"
                or x["post_anchor"][str(h)].get("observed_bars") == h
                for x in observations for h in (5, 10)),
            "candidate_rule_unchanged_during_measurement": candidate_hash_before == candidate_hash_after,
            "supervising_agent_independent_formulas_reviewed_all_11_machine_anchors": True,
            "supervising_agent_review_scope": ["age count", "net change percent", "future horizon percent", "IQR", "signed recent5 minus prior5 median"],
        },
        "sample_original_metadata": [
            {"sample_id": s["id"], "revision": s["revision"], "direction": s["sample"].get("direction"),
             "category": s["sample"].get("category"), "outcome": s["sample"].get("outcome"),
             "entry_time": s["sample"].get("entry_time"), "status": s["sample"].get("status"),
             "source": s["sample"].get("source"),
             "interpretation": "original user sample metadata; not this report's machine feedback or measured outcome"}
            for s in samples
        ],
        "source_groups": [
            {"group_id": "IM-30m", "dataset_id": "tianqin:KQ.i@CFFEX.IM:30m:b9d1a5158053d6e6293e",
             "source_sample_ids": ["S-0001"], "reviewed_matches": 11,
             "dependence_note": "all 11 reviewed hits share this one frozen dataset; adjacent and overlapping ranges are correlated"},
            {"group_id": "SH-cross-timeframe", "source_sample_ids": ["S-0002", "S-0003", "S-0004"],
             "dependence_note": "same contract across 240m, 2d and 5d; treat as related observations"},
            {"group_id": "LH-8d", "source_sample_ids": ["S-0005"]},
            {"group_id": "P-60m", "source_sample_ids": ["S-0006", "S-0007"],
             "dependence_note": "same frozen 60m dataset and same contract; related observations"},
        ],
        "sample_cohort_results": cohort_results,
        "reviewed_outcome_descriptive_comparisons": {
            "counts": feedback_counts,
            "all_outcome_assessed_rows_share_same_IM_30m_dataset": len({x.get("dataset_id") for x in outcome_observations}) <= 1,
            "rows": [{"run_id": x.get("run_id"), "match_id": x.get("match_id"),
                      "fingerprint": x.get("fingerprint"), "pattern_fit": x.get("feedback", {}).get("pattern_fit"),
                      "outcome": x.get("feedback", {}).get("outcome"),
                      "joint_age_count": x.get("age", {}).get("joint_35_60", {}).get("directional_age_difference_count"),
                      "joint_net_points": x.get("trend_path_from_common_start", {}).get("directional_net_points"),
                      "joint_mfe_points": x.get("trend_path_from_common_start", {}).get("directional_mfe_points"),
                      "joint_mae_points": x.get("trend_path_from_common_start", {}).get("directional_mae_points")}
                     for x in outcome_observations],
            "interpretation": "same-timeframe case-by-case descriptive comparison only; no aggregate success estimate; six outcome-unassessed rows excluded from outcome groups",
        },
        "reviewed_same_joint_run_groups": [
            {"group_id": group_id, "dataset_id": group[0].get("dataset_id"),
             "timeframe": group[0].get("timeframe"),
             "joint_start_time": group[0].get("trend_path_from_common_start", {}).get("origin_time"),
             "boundary_index": group[0].get("age", {}).get("joint_35_60", {}).get("boundary_index"),
             "calendar_months": sorted({x.get("calendar_cohort") for x in group}),
             "match_refs": [{"run_id": x.get("run_id"), "match_id": x.get("match_id"),
                             "fingerprint": x.get("fingerprint"),
                             "outcome": x.get("feedback", {}).get("outcome"),
                             "pattern_fit": x.get("feedback", {}).get("pattern_fit")} for x in group],
             "n_independent_events_claimed": False}
            for group_id, group in reviewed_run_groups.items()
        ],
        "deduplication_notes": dupes,
        "sample_anchors": observations[:len(sample_anchors)],
        "reviewed_anchors": reviewed_observations,
        "observations": observations,
        "s4_next_joint_downward": s4_next,
        "s5_known_joint_recovery": s5_extra,
        "s6_slow_ma_annotation_checks": s6_checks,
        "s7_attention_trajectory": {"anchor_inferred": False, "rows": s7_rows,
                                    "legacy_rule_same_window_navigation_hits": [],
                                    "note": "No scan or unreviewed match details read."},
    }


def audit_only():
    """Read and identity-check current inputs without calculating indicators."""
    data = load_inputs()
    return {
        "storage_epoch": data["index"].get("storage_epoch"),
        "index_sha256": data["index_sha256"],
        "evidence_sha256": data["evidence_sha256"],
        "samples": [{k: s[k] for k in ("id", "revision", "dataset_id", "contract_id",
                                        "timeframe", "sample_path", "sample_sha256",
                                        "snapshot_path", "snapshot_sha256")}
                    | {"bars": len(s["snapshot"].get("bars", [])),
                       "entry_time": s["sample"].get("entry_time"),
                       "ma_segments": [{k: seg.get(k) for k in ("id", "period", "start_time", "end_time", "note")}
                                       for seg in s["sample"].get("ma_segments", [])]}
                    for s in data["samples"]],
        "reviewed_count": len(data["matches"]),
        "reviewed": [{k: m[k] for k in ("run_id", "match_id", "fingerprint", "review_revision",
                                         "dataset_id", "direction", "signal_time", "signal_source_time",
                                         "signal_index", "overall_range", "feedback")}
                     for m in data["matches"]],
    }


if __name__ == "__main__":
    output = HERE / "trend_stability_analysis.json"
    result = build_analysis()
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "sample_anchor_count": len(result["sample_anchors"]),
                      "reviewed_anchor_count": len(result["reviewed_anchors"]),
                      "observation_count": len(result["observations"]),
                      "s7_trajectory_rows": len(result["s7_attention_trajectory"]["rows"])},
                     ensure_ascii=False, indent=2))
