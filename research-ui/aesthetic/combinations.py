"""Causal, role-based MA interpretations for aesthetic research experiments.

This module is intentionally separate from ``aesthetic.features``.  In
particular MA25 belongs to this experiment specification and does not change
the legacy scorer's feature ladder or training set.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from quality import gap_before_row, valid_row
from .features import _Swing, _sma_series

SPEC_VERSION = "ma-role-combinations/v1"
ROLE_SPECS = (
    {"id": "ma10_20", "label": "MA10 S / MA20 background", "s_periods": (10,), "background": 20},
    {"id": "ma10_25", "label": "MA10 S / MA25 background", "s_periods": (10,), "background": 25},
    {"id": "ma10_60", "label": "MA10 S / MA60 background", "s_periods": (10,), "background": 60},
    {"id": "ma10_20_35", "label": "MA10 + MA20 S / MA35 background", "s_periods": (10, 20), "background": 35},
)
PERIODS = tuple(sorted({10, 20, 25, 35, 60}))


def _stable_id(*parts: Any, prefix: str = "") -> str:
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return prefix + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _prepare(rows: list[dict[str, Any]]) -> dict[str, Any]:
    closes: list[float | None] = []
    resets: list[bool] = []
    for row in rows:
        ok = valid_row(row, research_context=True)
        closes.append(float(row["close"]) if ok else None)
        resets.append(gap_before_row(row) is True)
    ma = {p: _sma_series(closes, resets, p) for p in PERIODS}
    # Eliminate direction-dependent machine epsilon before slope sign tests.
    # This keeps p -> C-p mirror inputs on the same branch at flat points.
    for series in ma.values():
        for i, value in enumerate(series):
            if value is not None:
                series[i] = round(value, 10)
    return {"ma": ma,
            "time": [r.get("time") for r in rows], "closes": closes}


def _decision_index(rows: list[dict[str, Any]], timestamp: Any) -> int:
    found = [i for i, row in enumerate(rows) if row.get("time") == timestamp]
    if not found:
        try:
            numeric = float(timestamp)
            found = [i for i, row in enumerate(rows) if row.get("time") is not None and float(row["time"]) == numeric]
        except (TypeError, ValueError, OverflowError):
            pass
    if not found:
        raise ValueError("decision_time is not present in the frozen dataset")
    idx = found[-1]
    if rows[idx].get("is_complete") is False:
        raise ValueError("decision_time must be a completed bar")
    return idx


def _swing_state(series: list[float | None], through: int, direction: str) -> tuple[_Swing, int | None]:
    swing = _Swing()
    adjustment_start: int | None = None
    d = 1.0 if direction == "long" else -1.0
    for i in range(through + 1):
        before = swing.pos_run
        swing.update(i, series, d)
        if before > 0 and swing.neg_run == 1:
            adjustment_start = i
        elif swing.neg_run == 0 and not swing.recovering:
            # A fresh directional run begins after the previous wave ended.
            if swing.pos_run == 1 and swing.pb_len == 0:
                adjustment_start = None
    if swing.recovering and swing.rec_start is not None:
        adjustment_start = max(0, int(swing.rec_start) - int(swing.pb_len or 0))
    elif swing.neg_run:
        adjustment_start = max(0, through - swing.neg_run + 1)
    return swing, adjustment_start


def _ma_config(dataset: dict[str, Any], periods: tuple[int, ...]) -> dict[str, Any]:
    raw = dataset.get("ma_config") or dataset.get("chart_meta", {}).get("ma_config") or []
    by_period: dict[int, dict[str, Any]] = {}
    if isinstance(raw, dict):
        raw = raw.get("mas", raw.get("periods", []))
    if isinstance(raw, list):
        for row in raw:
            if isinstance(row, dict) and type(row.get("period")) is int:
                by_period[row["period"]] = row
    defaults = {10: "#000000", 20: "#E52DB7", 25: "#64748B", 35: "#FF5400", 60: "#2D871B"}
    return {"mas": [{"period": p, "color": by_period.get(p, {}).get("color", defaults[p]),
                     "width": by_period.get(p, {}).get("width", 2)} for p in periods]}


def interpretations_for_event(dataset: dict[str, Any], decision_time: Any, direction: str,
                              *, roles: list[str] | tuple[str, ...] | None = None,
                              spec_version: str = SPEC_VERSION) -> list[dict[str, Any]]:
    """Build all role interpretations at a completed-bar cutoff.

    Every series and feature is calculated from the prefix ending at the
    decision bar. Later bars are never read by the recognizer. Non-matches are
    returned too, so a role's absence is visible during comparison.
    """
    if direction not in ("long", "short"):
        raise ValueError("direction must be long or short")
    rows = dataset.get("bars")
    if not isinstance(rows, list) or not rows:
        raise ValueError("frozen dataset bars are required")
    idx = _decision_index(rows, decision_time)
    prefix = rows[:idx + 1]
    prep = _prepare(prefix)
    selected = [r for r in ROLE_SPECS if roles is None or r["id"] in roles]
    d = 1 if direction == "long" else -1
    time = prefix[idx].get("time")
    output = []
    for role in selected:
        background = role["background"]
        bg_series = prep["ma"][background]
        bg_now = bg_series[idx]
        bg_then = bg_series[idx - 3] if idx >= 3 else None
        background_direction = (d * (bg_now - bg_then) > 0) if bg_now is not None and bg_then is not None else False
        swings = {p: _swing_state(prep["ma"][p], idx, direction) for p in role["s_periods"]}
        primary, adj_start = swings[role["s_periods"][0]]
        formed = bool(background_direction and (primary.recovering or primary.turning(idx)))
        pullback_start = adj_start if adj_start is not None else idx
        # The helper MA in the combined role is reported as evidence, never as
        # an additional full-S admission gate.
        helper = None
        if len(role["s_periods"]) > 1:
            helper_sw, _ = swings[role["s_periods"][1]]
            helper = {"period": role["s_periods"][1], "recovering": helper_sw.recovering,
                      "in_adjustment": helper_sw.neg_run > 0,
                      "slope_directional": bool(helper_sw.ds is not None and helper_sw.ds > 1e-8)}

        spans = []
        for period in role["s_periods"]:
            series = prep["ma"][period]
            first = max(0, min(pullback_start, idx))
            # Use finite SMA points only; the span is cut at decision_time.
            valid_points = [(j, series[j]) for j in range(first, idx + 1) if series[j] is not None]
            if not valid_points:
                continue
            spans.append({"id": _stable_id(dataset.get("dataset_id"), time, role["id"], period, prefix="seg_"),
                          "period": period, "start_time": prefix[first].get("time"), "end_time": time,
                          "semantic_role": "pullback_end_evidence" if period == role["s_periods"][0] else "trend_context",
                          "note": "因果识别：主线趋势调整与恢复；副线仅作辅助观察" if period != role["s_periods"][0] else "因果识别：主 S 线趋势、调整与恢复"})
        bg_start = max(0, idx - 3)
        if bg_now is not None and bg_series[bg_start] is not None:
            spans.append({"id": _stable_id(dataset.get("dataset_id"), time, role["id"], background, prefix="seg_"),
                          "period": background, "start_time": prefix[bg_start].get("time"), "end_time": time,
                          "semantic_role": "trend_context", "note": "背景均线 3 柱方向"})
        pullback_rows = prefix[pullback_start:idx + 1]
        pullback_spans = [round(float(r["high"]) - float(r["low"]), 10) for r in pullback_rows
                          if isinstance(r.get("high"), (int, float)) and isinstance(r.get("low"), (int, float))]
        pullback_close_change = (round(d * (float(pullback_rows[-1]["close"]) - float(pullback_rows[0]["close"])), 10)
                                 if pullback_rows else None)
        features = {"background_period": background, "background_direction_3": background_direction,
                    "background_delta_3": round(d * (bg_now - bg_then), 8) if bg_now is not None and bg_then is not None else None,
                    "primary_period": role["s_periods"][0], "primary_recovering": primary.recovering,
                    "primary_adjusting": primary.neg_run > 0, "primary_turning": primary.turning(idx),
                    "pre_trend_bars": primary.pre_len, "adjustment_bars": primary.pb_len if primary.recovering else primary.neg_run,
                    "recovery_bars": primary.pos_run if primary.recovering else 0,
                    "adjustment_start_time": prefix[pullback_start].get("time"),
                    "adjustment_bar_range": max(pullback_spans) if pullback_spans else None,
                    "directional_adjustment_close_change": pullback_close_change,
                    "helper": helper}
        event_id = _stable_id(dataset.get("contract_id"), dataset.get("timeframe"), time, direction, prefix="event_")
        ident = _stable_id(event_id, role["id"], spec_version, "decision_bar_close", prefix="interp_")
        periods = tuple(sorted(set((*role["s_periods"], background))))
        ma_points = [{"period": p, "points": [{"time": prefix[j].get("time"), "value": prep["ma"][p][j]}
                                                 for j in range(max(0, idx - 249), idx + 1) if prep["ma"][p][j] is not None]}
                     for p in periods]
        output.append({"id": ident, "interpretation_id": ident, "event_id": event_id,
                       "event_group_id": _stable_id(dataset.get("contract_id"), time, direction, prefix="grp_"),
                       "event_start_time": prefix[pullback_start].get("time"), "event_end_time": time,
                       "role_id": role["id"], "label": role["label"], "spec_version": spec_version,
                       "cutoff": "decision_bar_close", "decision_time": time, "direction": direction,
                       "status": "formed" if formed else "not_formed", "features": features,
                       "explanation": "仅使用决策柱及以前的数据；这是形态解释，不是盈利概率。",
                       "annotations": {"direction": direction, "entry_time": time,
                                       "main_judgment_time": time, "entry_price_mode": "close",
                                       "ma_config": _ma_config(dataset, periods), "ma_segments": spans},
                       "ma_points": ma_points})
    return output


def candidate_interpretations(dataset: dict[str, Any], *, from_time: Any = None,
                              to_time: Any = None, directions: tuple[str, ...] = ("long", "short"),
                              max_items: int = 10000) -> list[dict[str, Any]]:
    """Scan every eligible completed bar, with an explicit resource ceiling."""
    rows = dataset.get("bars") or []
    output = []
    for row in rows:
        t = row.get("time") if isinstance(row, dict) else None
        if t is None or row.get("is_complete") is False:
            continue
        try:
            if from_time is not None and float(t) < float(from_time):
                continue
            if to_time is not None and float(t) > float(to_time):
                continue
        except (TypeError, ValueError):
            continue
        for direction in directions:
            for interpretation in interpretations_for_event(dataset, t, direction):
                if interpretation["status"] == "formed":
                    output.append(interpretation)
                    if len(output) >= max_items:
                        return output
    return output


def scan_role_events(dataset: dict[str, Any], *, from_time: Any = None, to_time: Any = None,
                     roles: list[str] | tuple[str, ...] | None = None,
                     directions: tuple[str, ...] = ("long", "short"),
                     max_candidates: int = 20000) -> list[dict[str, Any]]:
    """Single-pass role scan; it evaluates every completed bar in scope.

    The ceiling is a safety guard on emitted candidates, not a bar scan cap.
    """
    rows = dataset.get("bars") or []
    if not rows:
        return []
    prep = _prepare(rows)
    selected = [r for r in ROLE_SPECS if roles is None or r["id"] in roles]
    output: list[dict[str, Any]] = []
    for direction in directions:
        d = 1 if direction == "long" else -1
        swing_cache = {p: _Swing() for p in PERIODS}
        for i, row in enumerate(rows):
            if row.get("is_complete") is False or prep["closes"][i] is None:
                for sw in swing_cache.values():
                    sw.reset()
                continue
            for p, sw in swing_cache.items():
                sw.update(i, prep["ma"][p], d)
            try:
                t = float(row["time"])
                if from_time is not None and t < float(from_time):
                    continue
                if to_time is not None and t > float(to_time):
                    continue
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            for role in selected:
                bg = prep["ma"][role["background"]]
                bg_ok = i >= 3 and bg[i] is not None and bg[i - 3] is not None and d * (bg[i] - bg[i - 3]) > 0
                if not bg_ok:
                    continue
                primary = swing_cache[role["s_periods"][0]]
                trigger = (primary.recovering and primary.pos_run == 1) or (primary.turning(i) and primary.since_bottom(i) == 1)
                if not trigger:
                    continue
                start = (max(0, int(primary.rec_start or i) - int(primary.pb_len or 0))
                         if primary.recovering else max(0, i - primary.neg_run))
                event = {"contract_id": dataset.get("contract_id"), "timeframe": dataset.get("timeframe"),
                         "dataset_id": dataset.get("dataset_id"), "time": row.get("time"),
                         "decision_time": row.get("time"), "direction": direction,
                         "role_id": role["id"], "event_start_time": rows[start].get("time"),
                         "event_end_time": row.get("time"),
                         "event_id": _stable_id(dataset.get("contract_id"), dataset.get("timeframe"), row.get("time"), direction, prefix="event_"),
                         "event_group_id": _stable_id(dataset.get("contract_id"), row.get("time"), direction, prefix="grp_")}
                output.append(event)
                if len(output) > max_candidates:
                    raise ValueError(f"role scan exceeds max_candidates={max_candidates}; narrow the interval")
    return output


def simple_ma10_ma60_events(dataset: dict[str, Any], *, from_time: Any = None,
                            to_time: Any = None, max_candidates: int = 20000) -> list[dict[str, Any]]:
    """Frozen simple reference: MA10's first recovery turn with MA60 3-bar direction."""
    rows = dataset.get("bars") or []
    if not rows:
        return []
    prep = _prepare(rows)
    output = []
    for direction in ("long", "short"):
        d = 1 if direction == "long" else -1
        swing = _Swing()
        for i, row in enumerate(rows):
            if row.get("is_complete") is False or prep["closes"][i] is None:
                swing.reset(); continue
            swing.update(i, prep["ma"][10], d)
            try:
                t = float(row["time"])
                if from_time is not None and t < float(from_time): continue
                if to_time is not None and t > float(to_time): continue
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            bg = prep["ma"][60]
            if i < 3 or bg[i] is None or bg[i - 3] is None or d * (bg[i] - bg[i - 3]) <= 0:
                continue
            if not ((swing.recovering and swing.pos_run == 1) or (swing.turning(i) and swing.since_bottom(i) == 1)):
                continue
            start = (max(0, int(swing.rec_start or i) - int(swing.pb_len or 0))
                     if swing.recovering else max(0, i - swing.neg_run))
            output.append({"contract_id": dataset.get("contract_id"), "timeframe": dataset.get("timeframe"),
                           "dataset_id": dataset.get("dataset_id"), "time": row.get("time"),
                           "decision_time": row.get("time"), "direction": direction,
                           "role_id": "simple_ma10_ma60", "event_start_time": rows[start].get("time"),
                           "event_end_time": row.get("time"),
                           "event_id": _stable_id(dataset.get("contract_id"), dataset.get("timeframe"), row.get("time"), direction, prefix="event_"),
                           "event_group_id": _stable_id(dataset.get("contract_id"), row.get("time"), direction, prefix="grp_")})
            if len(output) > max_candidates:
                raise ValueError(f"simple baseline exceeds max_candidates={max_candidates}; narrow the interval")
    return output
