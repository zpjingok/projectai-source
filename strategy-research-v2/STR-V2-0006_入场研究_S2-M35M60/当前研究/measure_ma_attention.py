"""Recompute and summarize only S2-M35M60 marked MA neighborhoods.

Inputs are the strategy's current-index sample revisions and their frozen datasets.
For each marked segment, bars before the segment are read only as SMA warmup.
No independent scan/test range is searched for shapes or outcomes.
"""
from __future__ import annotations

import json
import importlib.util
import math
import statistics
from pathlib import Path
from datetime import datetime, timezone, timedelta
from html import escape


ROOT = Path(__file__).resolve().parents[2]
STRATEGY = ROOT / "STR-V2-0006_入场研究_S2-M35M60"
SAMPLE_IDS = ("S-0001", "S-0002", "S-0003")
EXPECTED_REVISIONS = {"S-0001": 4, "S-0002": 1, "S-0003": 1}
PROJECT_ROOT = ROOT.parent
STRATEGY_RELATIVE = STRATEGY.relative_to(PROJECT_ROOT)
RESEARCH_UI = PROJECT_ROOT / "research-ui"
_SNAPSHOT_SPEC = importlib.util.spec_from_file_location(
    "strategy_research_snapshot_resolver", RESEARCH_UI / "snapshot_resolver.py"
)
if _SNAPSHOT_SPEC is None or _SNAPSHOT_SPEC.loader is None:
    raise RuntimeError("cannot load the project's snapshot_resolver.py")
_SNAPSHOT_MODULE = importlib.util.module_from_spec(_SNAPSHOT_SPEC)
_SNAPSHOT_SPEC.loader.exec_module(_SNAPSHOT_MODULE)
load_verified_snapshot = _SNAPSHOT_MODULE.load_verified_snapshot


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def is_finite(value) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def has_gap(value) -> bool:
    if value is True:
        return True
    if value is False or value is None:
        return False
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes")
    return is_finite(value) and float(value) > 0


def summarize(points):
    pts = list(points)
    valid = [point for point in pts if is_finite(point.get("value"))]
    if len(valid) < 2:
        return {
            "n": len(valid),
            "delta": None,
            "pct": None,
            "per_valid_bar": None,
            "sign_changes": None,
            "values": valid,
            "adjacent_valid_differences": [],
            "first_difference_distribution": {"n": 0, "minimum": None, "median": None, "maximum": None, "mean": None, "standard_deviation": None},
            "second_difference_distribution": {"n": 0, "minimum": None, "median": None, "maximum": None, "mean": None, "standard_deviation": None},
        }
    difference_pairs = [
        (i, pts[i]["value"] - pts[i - 1]["value"])
        for i in range(1, len(pts))
        if is_finite(pts[i].get("value")) and is_finite(pts[i - 1].get("value"))
    ]
    differences = [value for _, value in difference_pairs]
    signs = [1 if x > 0 else -1 if x < 0 else 0 for x in differences]
    nonzero_signs = [sign for sign in signs if sign]
    second_differences = [
        right - left
        for (left_index, left), (right_index, right) in zip(difference_pairs, difference_pairs[1:])
        if right_index == left_index + 1
    ]

    def distribution(values):
        if not values:
            return {"n": 0, "minimum": None, "median": None, "maximum": None, "mean": None, "standard_deviation": None}
        return {
            "n": len(values),
            "minimum": min(values),
            "median": statistics.median(values),
            "maximum": max(values),
            "mean": statistics.fmean(values),
            "standard_deviation": statistics.pstdev(values),
        }
    complete_path = len(valid) == len(pts)
    delta = valid[-1]["value"] - valid[0]["value"] if complete_path else None
    return {
        "n": len(valid),
        "delta": delta,
        "pct": (valid[-1]["value"] / valid[0]["value"] - 1) * 100 if complete_path and valid[0]["value"] else None,
        "per_valid_bar": delta / (len(pts) - 1) if complete_path and len(pts) > 1 else None,
        "sign_changes": sum(a * b < 0 for a, b in zip(nonzero_signs, nonzero_signs[1:])),
        "values": valid,
        "adjacent_valid_differences": differences,
        "first_difference_distribution": distribution(differences),
        "second_difference_distribution": distribution(second_differences),
    }


def measure_segment(bars, positions, segment, decision_time):
    period = segment["period"]
    start_index = positions[segment["start_time"]]
    end_index = positions[segment["end_time"]]
    if start_index > end_index:
        raise ValueError("segment start occurs after segment end")

    # The immediately preceding period-1 bars are the only warmup needed.
    warmup_start = max(0, start_index - period + 1)
    window = []
    values = {}
    for bar in bars[warmup_start : end_index + 1]:
        gap = has_gap(bar.get("gap_before"))
        complete = bar.get("is_complete") is True
        close_ok = is_finite(bar.get("close"))
        if gap or not complete or not close_ok:
            window = []
        if complete and close_ok:
            window.append(float(bar["close"]))
            window = window[-period:]
            if len(window) == period:
                values[bar["time"]] = sum(window) / period

    marked_times = [bar["time"] for bar in bars[start_index : end_index + 1]]
    computed = [{"time": time, "value": values.get(time)} for time in marked_times]
    recorded = segment.get("research_points", [])
    if [point.get("time") for point in recorded] != marked_times:
        raise ValueError(f"research point timestamps differ for period {period}")

    mismatches = []
    for calculated, supplied in zip(computed, recorded):
        actual, expected = calculated["value"], supplied.get("value")
        if actual is None or expected is None:
            if actual is not expected:
                mismatches.append({"time": calculated["time"], "computed": actual, "sample": expected})
        elif not math.isclose(actual, float(expected), rel_tol=1e-11, abs_tol=1e-8):
            mismatches.append({"time": calculated["time"], "computed": actual, "sample": expected})
    if mismatches:
        raise ValueError(f"research-point mismatch for period {period}: {mismatches[:3]}")

    after = [p for p in computed if p["time"] > decision_time]
    prior_or_anchor = [p for p in computed if p["time"] <= decision_time]
    after_transition = ([prior_or_anchor[-1]] if prior_or_anchor else []) + after
    return {
        "period": period,
        "start_time": segment["start_time"],
        "end_time": segment["end_time"],
        "warmup_start_time": bars[warmup_start]["time"],
        "bars_read_for_warmup_and_segment": end_index - warmup_start + 1,
        "point_count": len(computed),
        "available_count": sum(point["value"] is not None for point in computed),
        "unavailable_count": sum(point["value"] is None for point in computed),
        "independent_recompute_matches_research_points": True,
        "quality_from_source": segment.get("quality"),
        "before_or_at_decision": summarize([p for p in computed if p["time"] <= decision_time]),
        "after_decision_internal_change": summarize(after),
        "after_decision_transition_including_decision_bar": summarize(after_transition),
        "after_decision_point_count": len(after),
        "whole_attention_window": summarize(computed),
    }


def add_primary_ma_spacing(sample):
    by_period = {segment["period"]: segment for segment in sample["segments"]}
    if 35 not in by_period or 60 not in by_period:
        return None
    ma35 = {point["time"]: point["value"] for point in by_period[35]["whole_attention_window"]["values"]}
    ma60 = {point["time"]: point["value"] for point in by_period[60]["whole_attention_window"]["values"]}
    common_times = sorted(ma35.keys() & ma60.keys())
    if not common_times:
        return {"aligned_points": 0, "start_spread_ma35_minus_ma60": None, "end_spread_ma35_minus_ma60": None}
    spreads = [ma35[time] - ma60[time] for time in common_times]
    return {
        "aligned_points": len(common_times),
        "start_time": common_times[0],
        "end_time": common_times[-1],
        "start_spread_ma35_minus_ma60": spreads[0],
        "end_spread_ma35_minus_ma60": spreads[-1],
        "spread_change": spreads[-1] - spreads[0],
        "spread_sign_changes": sum(a * b < 0 for a, b in zip(spreads, spreads[1:])),
    }


def decision_neighborhood(bars, positions, decision_time):
    decision_index = positions[decision_time]
    neighborhood_start = max(0, decision_index - 15)
    periods = (3, 5, 10, 20, 35, 50, 60)
    output = {
        "decision_time": decision_time,
        "decision_index": decision_index,
        "from_bar_offset": -15,
        "through_bar_offset": 0,
        "points": [],
        "series_by_period": {},
    }
    selected_times = [bar["time"] for bar in bars[neighborhood_start : decision_index + 1]]
    output["points"] = [
        {"time": time, "bar_offset_from_decision": index - decision_index}
        for index, time in zip(range(neighborhood_start, decision_index + 1), selected_times)
    ]

    for period in periods:
        # Keep one extra earlier bar to compute the first slope in the 15-bar window.
        series_start = max(0, neighborhood_start - period)
        window = []
        rolling = {}
        for bar in bars[series_start : decision_index + 1]:
            gap = has_gap(bar.get("gap_before"))
            complete = bar.get("is_complete") is True
            close_ok = is_finite(bar.get("close"))
            if gap or not complete or not close_ok:
                window = []
            if complete and close_ok:
                window.append(float(bar["close"]))
                window = window[-period:]
            rolling[bar["time"]] = sum(window) / period if len(window) == period else None

        values = []
        for index in range(neighborhood_start, decision_index + 1):
            time = bars[index]["time"]
            value = rolling.get(time)
            prior_index = index - 1
            prior_time = bars[prior_index]["time"] if prior_index >= series_start else None
            prior_value = rolling.get(prior_time) if prior_time is not None else None
            before_prior_index = index - 2
            before_prior_time = bars[before_prior_index]["time"] if before_prior_index >= series_start else None
            before_prior_value = rolling.get(before_prior_time) if before_prior_time is not None else None
            first_diff = value - prior_value if is_finite(value) and is_finite(prior_value) else None
            second_diff = first_diff - (prior_value - before_prior_value) if (
                is_finite(first_diff) and is_finite(prior_value) and is_finite(before_prior_value)
            ) else None
            values.append(
                {
                    "time": time,
                    "bar_offset_from_decision": index - decision_index,
                    "ma": value,
                    "d": first_diff,
                    "dd": second_diff,
                }
            )

        def stats(items):
            slopes = [item["d"] for item in items if is_finite(item["d"])]
            signs = [1 if slope > 0 else -1 if slope < 0 else 0 for slope in slopes]
            if slopes:
                ordered = sorted(slopes)
                median = ordered[len(ordered) // 2] if len(ordered) % 2 else (ordered[len(ordered)//2-1] + ordered[len(ordered)//2]) / 2
                nonzero = [sign for sign in signs if sign]
                return {
                    "valid_slope_count": len(slopes),
                    "positive_count": sum(sign > 0 for sign in signs),
                    "negative_count": sum(sign < 0 for sign in signs),
                    "zero_count": sum(sign == 0 for sign in signs),
                    "direction_hold_fraction": max(sum(sign > 0 for sign in signs), sum(sign < 0 for sign in signs)) / len(signs),
                    "minimum_d": min(slopes),
                    "median_d": median,
                    "maximum_d": max(slopes),
                    "sign_reversals": sum(a * b < 0 for a, b in zip(nonzero, nonzero[1:])),
                }
            return {"valid_slope_count": 0, "positive_count": 0, "negative_count": 0, "zero_count": 0, "direction_hold_fraction": None, "minimum_d": None, "median_d": None, "maximum_d": None, "sign_reversals": 0}

        anchor_window = [item for item in values if item["bar_offset_from_decision"] >= -8]
        full_window = values
        # The latest contiguous positive MA10 slope run immediately before a negative anchor slope.
        negative_index = next((i for i in range(len(values)-1, -1, -1) if values[i]["bar_offset_from_decision"] == 0 and is_finite(values[i]["d"]) and values[i]["d"] < 0), None)
        positive_run = 0
        if negative_index is not None:
            i = negative_index - 1
            while i >= 0 and is_finite(values[i]["d"]) and values[i]["d"] > 0:
                positive_run += 1
                i -= 1
        output["series_by_period"][str(period)] = {
            "values": values,
            "offset_minus8_through_anchor_slope_stats": stats(anchor_window),
            "offset_minus15_through_anchor_slope_stats": stats(full_window),
            "latest_positive_run_before_negative_anchor_slope": positive_run if period == 10 else None,
        }
    n = 10
    anchor_rows = bars[decision_index - n - 1 : decision_index + 1]
    quality_continuous = (
        len(anchor_rows) == n + 2
        and all(row.get("is_complete") is True and is_finite(row.get("close")) for row in anchor_rows)
        and not any(has_gap(row.get("gap_before")) for row in anchor_rows[1:])
    )
    if quality_continuous:
        c_t, c_t1, c_t10, c_t11 = (
            float(bars[decision_index]["close"]),
            float(bars[decision_index - 1]["close"]),
            float(bars[decision_index - n]["close"]),
            float(bars[decision_index - n - 1]["close"]),
        )
        output["ma10_close_window_decomposition"] = {
            "source": "frozen completed close bars at and before decision_time",
            "continuous_completed_window": True,
            "current_close_change": c_t - c_t1,
            "leaving_close_change": c_t10 - c_t11,
            "d_ma10_from_close_formula": (c_t - c_t10) / n,
            "dd_ma10_from_close_formula": ((c_t - c_t1) - (c_t10 - c_t11)) / n,
            "d_ma10_from_sma_series": output["series_by_period"]["10"]["values"][-1]["d"],
            "dd_ma10_from_sma_series": output["series_by_period"]["10"]["values"][-1]["dd"],
        }
    else:
        output["ma10_close_window_decomposition"] = {
            "source": "frozen completed close bars at and before decision_time",
            "continuous_completed_window": False,
            "reason": "missing, incomplete, invalid, or gap-marked dependency bar",
        }
    return output


def write_attention_chart(samples):
    """Write a simple SVG chart showing only user-marked MA segments."""
    width, panel_height, left, right, top = 1440, 320, 95, 70, 54
    height = top + len(samples) * panel_height + 48
    gap = 24
    title = "S2-M35M60 | User-marked MA attention windows"
    bits = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<style>text{font-family:"Microsoft YaHei","微软雅黑",sans-serif;fill:#202124}.axis{stroke:#8a8f98;stroke-width:1}.grid{stroke:#e5e7eb;stroke-width:1}.line{fill:none;stroke-width:2.2;stroke-linejoin:round;stroke-linecap:round}.mark{stroke-width:5;stroke-linecap:round}</style>',
        f'<text x="{left}" y="30" font-size="20" font-weight="700">{escape(title)}</text>',
        '<text x="95" y="47" font-size="12" fill="#6b7280">Only selected MA segments are drawn; the dashed line marks the sample decision time.</text>',
    ]
    for row, sample in enumerate(samples):
        original_sample = read_json(STRATEGY / "系统记录" / "samples" / f'{sample["id"]}.json')
        colors = {item["period"]: item["color"] for item in original_sample.get("ma_config", [])}
        segments = sample["segments"]
        points_all = [point for segment in segments for point in segment["whole_attention_window"]["values"]]
        if not points_all:
            continue
        min_time = min(point["time"] for point in points_all)
        max_time = max(point["time"] for point in points_all)
        min_value = min(point["value"] for point in points_all)
        max_value = max(point["value"] for point in points_all)
        pad = max((max_value - min_value) * 0.12, abs(max_value) * 0.003, 1)
        ymin, ymax = min_value - pad, max_value + pad
        panel_top = top + row * panel_height
        x0, x1 = left, width - right
        y0, y1 = panel_top + 38, panel_top + panel_height - 54
        x = lambda t: x0 + (t - min_time) / max(max_time - min_time, 1) * (x1 - x0)
        y = lambda v: y1 - (v - ymin) / max(ymax - ymin, 1e-9) * (y1 - y0)
        bits.append(f'<text x="{left}" y="{panel_top+20}" font-size="16" font-weight="700">{escape(sample["id"])} · {escape(sample["timeframe"])} · {escape(sample["contract_id"])}</text>')
        for fraction in (0, 0.25, 0.5, 0.75, 1):
            gy = y1 - fraction * (y1 - y0)
            val = ymin + fraction * (ymax - ymin)
            bits.append(f'<line class="grid" x1="{x0}" y1="{gy:.2f}" x2="{x1}" y2="{gy:.2f}"/>')
            bits.append(f'<text x="{x0-9}" y="{gy+4:.2f}" text-anchor="end" font-size="10">{val:.1f}</text>')
        bits.append(f'<line class="axis" x1="{x0}" y1="{y0}" x2="{x0}" y2="{y1}"/><line class="axis" x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}"/>')
        for frac in (0, 0.25, 0.5, 0.75, 1):
            ts = min_time + frac * (max_time - min_time)
            dt = datetime.fromtimestamp(ts, timezone(timedelta(hours=8)))
            xx = x(ts)
            bits.append(f'<line class="axis" x1="{xx:.2f}" y1="{y1}" x2="{xx:.2f}" y2="{y1+4}"/>')
            bits.append(f'<text x="{xx:.2f}" y="{y1+18}" text-anchor="middle" font-size="10">{dt:%Y-%m-%d}</text>')
        cutoff = sample["decision_time"]
        if min_time <= cutoff <= max_time:
            xx = x(cutoff)
            bits.append(f'<line x1="{xx:.2f}" y1="{y0}" x2="{xx:.2f}" y2="{y1}" stroke="#666" stroke-dasharray="5 4" stroke-width="1.5"/>')
            bits.append(f'<text x="{xx+4:.2f}" y="{y0+12}" font-size="10">decision</text>')

        legend_x = x0
        seen = set()
        for segment in segments:
            period = segment["period"]
            color = colors.get(period, "#555")
            pts = segment["whole_attention_window"]["values"]
            coords = " ".join(f'{x(point["time"]):.2f},{y(point["value"]):.2f}' for point in pts)
            if len(pts) > 1:
                bits.append(f'<polyline class="line" stroke="{color}" points="{coords}"/>')
            else:
                point = pts[0]
                bits.append(f'<circle class="mark" cx="{x(point["time"]):.2f}" cy="{y(point["value"]):.2f}" r="3" stroke="{color}"/>')
            if period not in seen:
                bits.append(f'<line x1="{legend_x}" y1="{panel_top+panel_height-18}" x2="{legend_x+20}" y2="{panel_top+panel_height-18}" stroke="{color}" stroke-width="3"/>')
                bits.append(f'<text x="{legend_x+25}" y="{panel_top+panel_height-14}" font-size="11">MA{period}</text>')
                legend_x += 70
                seen.add(period)
    bits.append('</svg>')
    chart_path = STRATEGY / "当前研究" / "S2-M35M60_attention_context.svg"
    chart_path.write_text("\n".join(bits), encoding="utf-8")
    return chart_path


def main():
    index = read_json(STRATEGY / "系统记录" / "samples" / "current-index.json")
    if index.get("strategy_id") != "STR-V2-0006":
        raise ValueError("unexpected strategy in current-index")

    output = {
        "schema": "ma-attention-measurements/v1",
        "strategy_id": "STR-V2-0006",
        "method": (
            "Strict rolling close SMA over completed valid bars; reset on gap_before, incomplete bars, "
            "or invalid close. Calculate only marked segments and period-1 warmup bars."
        ),
        "scope": "current-index samples only; no independent test-range scan",
        "chart_path": "当前研究/S2-M35M60_attention_context.svg",
        "samples": [],
        "cross_timeframe_overlap": [],
    }
    tracked_input_bytes = {str((STRATEGY / "系统记录" / "samples" / "current-index.json").resolve()): (STRATEGY / "系统记录" / "samples" / "current-index.json").read_bytes()}
    samples_by_id = {sample["id"]: sample for sample in index["samples"]}

    for sample_id in SAMPLE_IDS:
        entry = samples_by_id[sample_id]
        sample = read_json(STRATEGY / entry["sample_path"])
        sample_file = STRATEGY / entry["sample_path"]
        tracked_input_bytes[str(sample_file.resolve())] = sample_file.read_bytes()
        if sample.get("id") != sample_id or sample.get("strategy_id") != "STR-V2-0006":
            raise ValueError(f"sample identity mismatch: {sample_id}")
        if sample.get("revision") != EXPECTED_REVISIONS[sample_id] or sample.get("revision") != entry["revision"]:
            raise ValueError(f"sample revision mismatch: {sample_id}")

        # snapshot_path is project-root-relative and starts with strategy-research-v2/.
        dataset_path, dataset = load_verified_snapshot(PROJECT_ROOT, STRATEGY_RELATIVE, sample)
        tracked_input_bytes[str(dataset_path.resolve())] = dataset_path.read_bytes()
        for key in ("dataset_id", "contract_id", "timeframe"):
            if dataset.get(key) != sample.get(key):
                raise ValueError(f"dataset {key} mismatch for {sample_id}")
        if dataset.get("dataset_id") != entry.get("dataset_id"):
            raise ValueError(f"dataset_id does not match current-index for {sample_id}")

        bars = dataset["bars"]
        times = [bar["time"] for bar in bars]
        if times != sorted(times) or len(times) != len(set(times)):
            raise ValueError(f"dataset timestamps are not unique and ordered for {sample_id}")
        positions = {time: i for i, time in enumerate(times)}
        decision_time = sample.get("decision_time") or sample.get("entry_time")
        segment_results = []
        for segment in sample["ma_segments"]:
            if segment["start_time"] not in positions or segment["end_time"] not in positions:
                raise ValueError(f"marked endpoint missing from frozen dataset for {sample_id}")
            segment_results.append(measure_segment(bars, positions, segment, decision_time))
        decision_idx = positions[decision_time]
        history_rows = bars[max(0, decision_idx - 15) : decision_idx + 1]
        time_metadata = {
            "anchor_bar_known_time": bars[decision_idx].get("known_time"),
            "anchor_bar_available_at": bars[decision_idx].get("available_at"),
            "latest_known_time_in_decision_neighborhood": max(
                (row.get("known_time") for row in history_rows if row.get("known_time")), default=None
            ),
            "latest_available_at_in_decision_neighborhood": max(
                (row.get("available_at") for row in history_rows if row.get("available_at")), default=None
            ),
        }

        output["samples"].append(
            {
                "id": sample_id,
                "revision": sample["revision"],
                "contract_id": sample["contract_id"],
                "timeframe": sample["timeframe"],
                "direction": sample.get("direction"),
                "outcome": sample.get("outcome"),
                "category": sample.get("category"),
                "decision_time": decision_time,
                "snapshot_path": sample["snapshot_path"],
                "dataset_identity_verified": True,
                "snapshot_resolver_verified": True,
                "resolved_snapshot_path": str(dataset_path),
                "bar_count_for_identity_check": len(bars),
                "decision_time_metadata": time_metadata,
                "decision_neighborhood": decision_neighborhood(bars, positions, decision_time),
                "segments": segment_results,
                "ma35_ma60_spacing": add_primary_ma_spacing({"segments": segment_results}),
            }
        )

    # Calendar overlap is descriptive only; nested timeframes share market history.
    s2, s3 = output["samples"][1], output["samples"][2]
    for period in (35, 50, 60):
        for left in (x for x in s2["segments"] if x["period"] == period):
            for right in (x for x in s3["segments"] if x["period"] == period):
                start = max(left["start_time"], right["start_time"])
                end = min(left["end_time"], right["end_time"])
                if start <= end:
                    output["cross_timeframe_overlap"].append(
                        {
                            "period": period,
                            "s2_interval": [left["start_time"], left["end_time"]],
                            "s3_interval": [right["start_time"], right["end_time"]],
                            "overlap_interval": [start, end],
                            "overlap_seconds": end - start,
                            "overlap_days": (end - start) / 86400,
                        }
                    )

    for overlap in output["cross_timeframe_overlap"]:
        period = overlap["period"]
        start, end = overlap["overlap_interval"]
        timestamp_sets = []
        for sample in (s2, s3):
            segment = next(item for item in sample["segments"] if item["period"] == period)
            timestamp_sets.append(
                {
                    point["time"]
                    for point in segment["whole_attention_window"]["values"]
                    if start <= point["time"] <= end
                }
            )
        overlap["s2_marked_completed_points_in_overlap"] = len(timestamp_sets[0])
        overlap["s3_marked_completed_points_in_overlap"] = len(timestamp_sets[1])
        overlap["identical_timestamp_pairs"] = len(timestamp_sets[0] & timestamp_sets[1])
        overlap["correlation_estimable_from_identical_timestamps"] = len(timestamp_sets[0] & timestamp_sets[1]) >= 3

    target = STRATEGY / "当前研究" / "S2-M35M60_attention_measurements.json"
    output["source_file_byte_counts"] = {path: len(contents) for path, contents in tracked_input_bytes.items()}
    target.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    chart_path = write_attention_chart(output["samples"])
    unchanged = all(Path(path).read_bytes() == contents for path, contents in tracked_input_bytes.items())
    if not unchanged:
        raise RuntimeError("a current-index, sample, or frozen snapshot input changed during measurement")
    output["source_file_bytes_unchanged_during_run"] = True
    target.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {target}")
    print(f"wrote {chart_path}")
    for sample in output["samples"]:
        print(sample["id"], sample["timeframe"])
        for segment in sample["segments"]:
            total = segment["whole_attention_window"]
            before = segment["before_or_at_decision"]
            after = segment["after_decision_transition_including_decision_bar"]
            print(
                f"  MA{segment['period']}: n={total['n']} delta={total['delta']} pct={total['pct']} "
                f"sign_changes={total['sign_changes']} before_delta={before['delta']} "
                f"post_count={segment['after_decision_point_count']} decision_to_first_post_delta={after['delta']}"
            )
        for period in (3, 5, 10, 20, 35, 50, 60):
            neighborhood = sample["decision_neighborhood"]["series_by_period"][str(period)]
            recent = neighborhood["offset_minus8_through_anchor_slope_stats"]
            print(
                f"  neighborhood MA{period}: slopes n={recent['valid_slope_count']} "
                f"+{recent['positive_count']}/-{recent['negative_count']}/0{recent['zero_count']} "
                f"range=[{recent['minimum_d']},{recent['maximum_d']}] reversals={recent['sign_reversals']}"
            )
    print("S2/S3 annotation overlaps:", output["cross_timeframe_overlap"])


if __name__ == "__main__":
    main()
