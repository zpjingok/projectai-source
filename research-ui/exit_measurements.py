"""Causal measurements comparing pre-resumption and post-resumption MA dynamic relationships.

All calculations strictly use completed bars up to the exit judgment cutoff.
"""
from __future__ import annotations

import math
from typing import Any

from schema import FOCUS_MA_PERIODS
from ma_annotations import compute_research_sma

ATR_PERIOD = 14
MAX_LEG_BARS = 120
SPRINT_LOOKBACK = 250
BIG_BAR_ATR_RATIO = 1.5

PARAMETERS = {
    "atr_period": ATR_PERIOD,
    "max_leg_bars": MAX_LEG_BARS,
    "sprint_lookback": SPRINT_LOOKBACK,
    "big_bar_atr_ratio": BIG_BAR_ATR_RATIO,
    "status": "engineering_defaults_not_calibrated",
}


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _compute_atr_at(rows: list[dict[str, Any]], target_idx: int, period: int = ATR_PERIOD) -> float:
    """Calculate causal completed-bar ATR at target_idx."""
    trs: list[float] = []
    prev_close = None
    for idx in range(min(len(rows), target_idx + 1)):
        row = rows[idx]
        if row.get("is_complete") is not True or row.get("gap_before") is True:
            trs = []
            prev_close = None
            continue
        c = row.get("close")
        h = row.get("high")
        l = row.get("low")
        if not _finite(c) or not _finite(h) or not _finite(l):
            trs = []
            prev_close = None
            continue
        c_f, h_f, l_f = float(c), float(h), float(l)
        tr = h_f - l_f if prev_close is None else max(h_f - l_f, abs(h_f - prev_close), abs(l_f - prev_close))
        trs.append(tr)
        if len(trs) > period:
            trs.pop(0)
        prev_close = c_f
    if len(trs) >= period:
        return sum(trs) / float(len(trs))
    if trs:
        return sum(trs) / float(len(trs))
    return 1.0


def _find_reference_leg(rows: list[dict[str, Any]], s_anchor_idx: int, s_period: int,
                        direction: str, manual_ref: dict[str, Any] | None) -> dict[str, Any]:
    """Identify the prior trend leg before resumption, causally."""
    if manual_ref:
        start_t = manual_ref.get("start_time")
        end_t = manual_ref.get("end_time")
        start_idx = next((i for i, r in enumerate(rows) if r.get("time") == start_t), None)
        end_idx = next((i for i, r in enumerate(rows) if r.get("time") == end_t), None)
        if start_idx is not None and end_idx is not None and start_idx <= end_idx:
            clamped_end = min(end_idx, s_anchor_idx)
            return {
                "source": "manual",
                "status": "ready",
                "start_time": rows[start_idx].get("time"),
                "end_time": rows[clamped_end].get("time"),
                "start_idx": start_idx,
                "end_idx": clamped_end,
                "bars": clamped_end - start_idx + 1,
            }
        return {"source": "manual", "status": "unavailable", "reason": "manual_reference_leg_endpoints_not_found"}

    # Automatic inference
    d = 1.0 if direction == "long" else -1.0
    s_ma = compute_research_sma(rows, s_period)
    min_lookback = max(0, s_anchor_idx - MAX_LEG_BARS)

    # Walk backwards from s_anchor_idx
    # Step 1: traverse pullback / slowing region backwards until slope in trend direction is clearly positive
    curr = s_anchor_idx
    while curr > min_lookback:
        m_curr = s_ma[curr]
        m_prev = s_ma[curr - 1]
        if m_curr is None or m_prev is None or rows[curr].get("gap_before") is True:
            break
        slope = d * (m_curr - m_prev)
        if slope > 1e-9:
            break
        curr -= 1

    if curr <= min_lookback:
        return {"source": "auto", "status": "unavailable", "reason": "no_prior_pullback_boundary_found"}

    trend_end_idx = curr
    # Step 2: traverse trend leg backwards while slope in trend direction remains positive
    while curr > min_lookback:
        m_curr = s_ma[curr]
        m_prev = s_ma[curr - 1]
        if m_curr is None or m_prev is None or rows[curr].get("gap_before") is True:
            break
        slope = d * (m_curr - m_prev)
        if slope <= 0:
            break
        curr -= 1

    trend_start_idx = curr
    bars_count = trend_end_idx - trend_start_idx + 1
    if bars_count < 2:
        return {"source": "auto", "status": "unavailable", "reason": "prior_trend_leg_too_short_or_unavailable"}

    return {
        "source": "auto",
        "status": "ready",
        "start_time": rows[trend_start_idx].get("time"),
        "end_time": rows[trend_end_idx].get("time"),
        "start_idx": trend_start_idx,
        "end_idx": trend_end_idx,
        "bars": bars_count,
    }


def compute_exit_measurements(sample: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute causal comparison metrics for exit MA research.
    
    rows is assumed to be already truncated to judgment cutoff (or full completed history).
    """
    review = sample.get("exit_review") or {}
    cutoff = review.get("judgment_time")
    direction = sample.get("direction") or "long"
    d = 1.0 if direction == "long" else -1.0

    if cutoff is None:
        return {
            "schema": "exit-measure/v1",
            "status": "pending",
            "reason": "judgment_time_not_set",
            "parameters": PARAMETERS,
            "reference_leg": {"status": "pending"},
            "posterior_leg": {"status": "pending"},
            "items": [],
        }

    judgment_idx = next((i for i, r in enumerate(rows) if str(r.get("time") if r.get("time") is not None else r.get("source_time")) == str(cutoff)), None)
    if judgment_idx is None:
        return {
            "schema": "exit-measure/v1",
            "status": "error",
            "reason": "cutoff_bar_missing",
            "parameters": PARAMETERS,
            "reference_leg": {"status": "error"},
            "posterior_leg": {"status": "error"},
            "items": [],
        }

    # Restrict rows to cutoff
    bars = rows[:judgment_idx + 1]

    s_anchor = review.get("s_anchor")
    if not isinstance(s_anchor, dict) or s_anchor.get("time") is None:
        return {
            "schema": "exit-measure/v1",
            "status": "pending",
            "reason": "s_anchor_not_set",
            "parameters": PARAMETERS,
            "reference_leg": {"status": "pending"},
            "posterior_leg": {"status": "pending"},
            "items": [],
        }

    anchor_time = s_anchor.get("time")
    s_anchor_idx = next((i for i, r in enumerate(bars) if str(r.get("time") if r.get("time") is not None else r.get("source_time")) == str(anchor_time)), None)
    if s_anchor_idx is None:
        return {
            "schema": "exit-measure/v1",
            "status": "error",
            "reason": "s_anchor_bar_missing",
            "parameters": PARAMETERS,
            "reference_leg": {"status": "error"},
            "posterior_leg": {"status": "error"},
            "items": [],
        }

    s_period = int(s_anchor.get("s_period", 20))
    if s_period not in FOCUS_MA_PERIODS:
        s_period = 20

    atr_anchor = _compute_atr_at(bars, s_anchor_idx, ATR_PERIOD)
    if atr_anchor <= 1e-9:
        atr_anchor = 1.0

    # Posterior leg
    posterior_leg = {
        "status": "ready",
        "start_time": bars[s_anchor_idx].get("time"),
        "end_time": bars[judgment_idx].get("time"),
        "start_idx": s_anchor_idx,
        "end_idx": judgment_idx,
        "bars": judgment_idx - s_anchor_idx + 1,
    }

    # Reference leg
    manual_ref = next((s for s in sample.get("ma_segments", []) if s.get("semantic_role") == "exit_reference_leg"), None)
    reference_leg = _find_reference_leg(bars, s_anchor_idx, s_period, direction, manual_ref)
    ref_ready = reference_leg.get("status") == "ready"

    # Determine MA periods and pairs
    warning_periods = sorted(list({s["period"] for s in sample.get("ma_segments", []) if s.get("semantic_role") == "exit_warning" and s.get("period") in FOCUS_MA_PERIODS}))
    trigger_periods = sorted(list({s["period"] for s in sample.get("ma_segments", []) if s.get("semantic_role") == "exit_trigger" and s.get("period") in FOCUS_MA_PERIODS}))

    ma_set = sorted(list(set([s_period] + warning_periods + trigger_periods)))
    ma_series: dict[int, list[float | None]] = {p: compute_research_sma(bars, p) for p in ma_set}

    pairs: list[tuple[int, int]] = []
    if len(warning_periods) >= 2:
        for i in range(len(warning_periods)):
            for j in range(i + 1, len(warning_periods)):
                pairs.append((min(warning_periods[i], warning_periods[j]), max(warning_periods[i], warning_periods[j])))
    elif len(warning_periods) == 1:
        w = warning_periods[0]
        if w != s_period:
            pairs.append((min(w, s_period), max(w, s_period)))
        else:
            idx = FOCUS_MA_PERIODS.index(w) if w in FOCUS_MA_PERIODS else -1
            next_p = FOCUS_MA_PERIODS[idx + 1] if idx >= 0 and idx + 1 < len(FOCUS_MA_PERIODS) else 35
            pairs.append((min(w, next_p), max(w, next_p)))
    else:
        idx = FOCUS_MA_PERIODS.index(s_period) if s_period in FOCUS_MA_PERIODS else -1
        next_p = FOCUS_MA_PERIODS[idx + 1] if idx >= 0 and idx + 1 < len(FOCUS_MA_PERIODS) else 35
        pairs.append((min(s_period, next_p), max(s_period, next_p)))

    # Ensure pairs are deduplicated and in FOCUS_MA_PERIODS
    pairs = sorted(list(set(pairs)))
    for a, b in pairs:
        for p in (a, b):
            if p not in ma_series:
                ma_series[p] = compute_research_sma(bars, p)

    items: list[dict[str, Any]] = []

    post_start = posterior_leg["start_idx"]
    post_end = posterior_leg["end_idx"]
    ref_start = reference_leg.get("start_idx", 0) if ref_ready else 0
    ref_end = reference_leg.get("end_idx", 0) if ref_ready else 0

    def calc_slopes(series: list[float | None], start_i: int, end_i: int) -> list[float]:
        res: list[float] = []
        for idx in range(max(1, start_i), end_i + 1):
            if series[idx] is not None and series[idx - 1] is not None:
                res.append(d * (float(series[idx]) - float(series[idx - 1])))
        return res

    # 1. Single MA
    for p in ma_set:
        ser = ma_series[p]
        post_slopes = calc_slopes(ser, post_start, post_end)
        ref_slopes = calc_slopes(ser, ref_start, ref_end) if ref_ready else []

        # slope_mean
        pre_mean = (sum(ref_slopes) / len(ref_slopes) / atr_anchor) if ref_slopes else None
        post_mean = (sum(post_slopes) / len(post_slopes) / atr_anchor) if post_slopes else None
        ratio_mean = (post_mean / pre_mean) if (pre_mean and abs(pre_mean) > 1e-9 and post_mean is not None) else None
        items.append({
            "id": f"ma{p}.slope_mean",
            "group": "single_ma",
            "label": f"MA{p} 平均斜率 (ATR/根)",
            "pre": round(pre_mean, 4) if pre_mean is not None else None,
            "post": round(post_mean, 4) if post_mean is not None else None,
            "ratio": round(ratio_mean, 3) if ratio_mean is not None else None,
            "unit": "ATR/bar",
        })

        # slope_peak
        pre_peak = (max(ref_slopes) / atr_anchor) if ref_slopes else None
        post_peak = (max(post_slopes) / atr_anchor) if post_slopes else None
        ratio_peak = (post_peak / pre_peak) if (pre_peak and abs(pre_peak) > 1e-9 and post_peak is not None) else None
        items.append({
            "id": f"ma{p}.slope_peak",
            "group": "single_ma",
            "label": f"MA{p} 最大顺势斜率 (ATR/根)",
            "pre": round(pre_peak, 4) if pre_peak is not None else None,
            "post": round(post_peak, 4) if post_peak is not None else None,
            "ratio": round(ratio_peak, 3) if ratio_peak is not None else None,
            "unit": "ATR/bar",
        })

        # slope_now_vs_peak
        recent_slopes = post_slopes[-3:] if len(post_slopes) >= 3 else post_slopes
        recent_slope = (sum(recent_slopes) / len(recent_slopes) / atr_anchor) if recent_slopes else None
        now_vs_peak = (recent_slope / post_peak) if (recent_slope is not None and post_peak and abs(post_peak) > 1e-9) else None
        items.append({
            "id": f"ma{p}.slope_now_vs_peak",
            "group": "single_ma",
            "label": f"MA{p} 判断时斜率占峰值比",
            "pre": None,
            "post": round(now_vs_peak, 3) if now_vs_peak is not None else None,
            "ratio": None,
            "unit": "ratio",
        })

        # curvature_now
        curv = None
        if len(post_slopes) >= 4:
            s1 = (post_slopes[-1] + post_slopes[-2]) / 2.0
            s0 = (post_slopes[-3] + post_slopes[-4]) / 2.0
            curv = (s1 - s0) / atr_anchor
        elif len(post_slopes) >= 2:
            curv = (post_slopes[-1] - post_slopes[-2]) / atr_anchor
        items.append({
            "id": f"ma{p}.curvature_now",
            "group": "single_ma",
            "label": f"MA{p} 判断时曲率变化",
            "pre": None,
            "post": round(curv, 4) if curv is not None else None,
            "ratio": None,
            "unit": "curvature",
        })

    # 2. Two-line Gap
    def calc_gaps(ser_a: list[float | None], ser_b: list[float | None], start_i: int, end_i: int) -> list[float]:
        res: list[float] = []
        for idx in range(start_i, end_i + 1):
            if ser_a[idx] is not None and ser_b[idx] is not None:
                res.append(d * (float(ser_a[idx]) - float(ser_b[idx])))
        return res

    for a, b in pairs:
        fast_ser = ma_series[min(a, b)]
        slow_ser = ma_series[max(a, b)]
        post_gaps = calc_gaps(fast_ser, slow_ser, post_start, post_end)
        ref_gaps = calc_gaps(fast_ser, slow_ser, ref_start, ref_end) if ref_ready else []

        # gap.max
        pre_max = (max(ref_gaps) / atr_anchor) if ref_gaps else None
        post_max = (max(post_gaps) / atr_anchor) if post_gaps else None
        ratio_max = (post_max / pre_max) if (pre_max and abs(pre_max) > 1e-9 and post_max is not None) else None
        items.append({
            "id": f"gap{a}_{b}.max",
            "group": "gap",
            "label": f"MA{a}–MA{b} 最大开口 (ATR)",
            "pre": round(pre_max, 4) if pre_max is not None else None,
            "post": round(post_max, 4) if post_max is not None else None,
            "ratio": round(ratio_max, 3) if ratio_max is not None else None,
            "unit": "ATR",
        })

        # gap.expand_rate
        def expand_rate(gaps: list[float]) -> float | None:
            if not gaps or len(gaps) < 2:
                return None
            max_idx = gaps.index(max(gaps))
            if max_idx <= 0:
                return (gaps[-1] - gaps[0]) / float(len(gaps)) / atr_anchor
            return (gaps[max_idx] - gaps[0]) / float(max_idx) / atr_anchor

        pre_rate = expand_rate(ref_gaps) if ref_gaps else None
        post_rate = expand_rate(post_gaps) if post_gaps else None
        ratio_rate = (post_rate / pre_rate) if (pre_rate and abs(pre_rate) > 1e-9 and post_rate is not None) else None
        items.append({
            "id": f"gap{a}_{b}.expand_rate",
            "group": "gap",
            "label": f"MA{a}–MA{b} 开口扩大速度 (ATR/根)",
            "pre": round(pre_rate, 4) if pre_rate is not None else None,
            "post": round(post_rate, 4) if post_rate is not None else None,
            "ratio": round(ratio_rate, 3) if ratio_rate is not None else None,
            "unit": "ATR/bar",
        })

        # gap.area
        pre_area = (sum(max(0.0, g) for g in ref_gaps) / atr_anchor) if ref_gaps else None
        post_area = (sum(max(0.0, g) for g in post_gaps) / atr_anchor) if post_gaps else None
        ratio_area = (post_area / pre_area) if (pre_area and abs(pre_area) > 1e-9 and post_area is not None) else None
        items.append({
            "id": f"gap{a}_{b}.area",
            "group": "gap",
            "label": f"MA{a}–MA{b} 开口面积 (ATR·根)",
            "pre": round(pre_area, 3) if pre_area is not None else None,
            "post": round(post_area, 3) if post_area is not None else None,
            "ratio": round(ratio_area, 3) if ratio_area is not None else None,
            "unit": "ATR·bar",
        })

        # gap.now_vs_max
        now_gap = (post_gaps[-1] / atr_anchor) if post_gaps else None
        now_vs_max = (now_gap / post_max) if (now_gap is not None and post_max and abs(post_max) > 1e-9) else None
        items.append({
            "id": f"gap{a}_{b}.now_vs_max",
            "group": "gap",
            "label": f"MA{a}–MA{b} 当前开口占最大开口比",
            "pre": None,
            "post": round(now_vs_max, 3) if now_vs_max is not None else None,
            "ratio": None,
            "unit": "ratio",
        })

    # 3. Price Leg
    pre_bars = reference_leg.get("bars") if ref_ready else None
    post_bars = posterior_leg["bars"]
    ratio_bars = (float(post_bars) / float(pre_bars)) if (pre_bars and pre_bars > 0) else None
    items.append({
        "id": "leg.bars",
        "group": "price",
        "label": "走势K线根数",
        "pre": pre_bars,
        "post": post_bars,
        "ratio": round(ratio_bars, 3) if ratio_bars is not None else None,
        "unit": "bars",
    })

    def leg_move(start_i: int, end_i: int) -> float | None:
        c_start = bars[start_i].get("close")
        c_end = bars[end_i].get("close")
        if _finite(c_start) and _finite(c_end):
            return d * (float(c_end) - float(c_start)) / atr_anchor
        return None

    pre_move = leg_move(ref_start, ref_end) if ref_ready else None
    post_move = leg_move(post_start, post_end)
    ratio_move = (post_move / pre_move) if (pre_move and abs(pre_move) > 1e-9 and post_move is not None) else None
    items.append({
        "id": "leg.move_atr",
        "group": "price",
        "label": "顺势价格幅度 (ATR)",
        "pre": round(pre_move, 3) if pre_move is not None else None,
        "post": round(post_move, 3) if post_move is not None else None,
        "ratio": round(ratio_move, 3) if ratio_move is not None else None,
        "unit": "ATR",
    })

    pre_per_bar = (pre_move / float(pre_bars)) if (pre_move is not None and pre_bars and pre_bars > 0) else None
    post_per_bar = (post_move / float(post_bars)) if (post_move is not None and post_bars > 0) else None
    ratio_per_bar = (post_per_bar / pre_per_bar) if (pre_per_bar and abs(pre_per_bar) > 1e-9 and post_per_bar is not None) else None
    items.append({
        "id": "leg.move_per_bar",
        "group": "price",
        "label": "平均每根推进度 (ATR/根)",
        "pre": round(pre_per_bar, 4) if pre_per_bar is not None else None,
        "post": round(post_per_bar, 4) if post_per_bar is not None else None,
        "ratio": round(ratio_per_bar, 3) if ratio_per_bar is not None else None,
        "unit": "ATR/bar",
    })

    # 4. Sprint
    sprint_window_start = max(0, judgment_idx - SPRINT_LOOKBACK)
    for p in ma_set:
        ser = ma_series[p]
        c_now = bars[judgment_idx].get("close")
        m_now = ser[judgment_idx]
        pct = None
        if _finite(c_now) and m_now is not None:
            dist_now = d * (float(c_now) - float(m_now))
            hist_dists = [
                d * (float(bars[k]["close"]) - float(ser[k]))
                for k in range(sprint_window_start, judgment_idx + 1)
                if _finite(bars[k].get("close")) and ser[k] is not None
            ]
            if len(hist_dists) >= 10:
                count_below = sum(1 for val in hist_dists if val <= dist_now)
                pct = float(count_below) / float(len(hist_dists))
        items.append({
            "id": f"sprint.dist_close_ma{p}_pct",
            "group": "sprint",
            "label": f"收盘距MA{p}距离历史分位",
            "pre": None,
            "post": round(pct, 3) if pct is not None else None,
            "ratio": None,
            "unit": "percentile",
        })

    # Fastest warning / trigger MA slope percentile
    fast_p = min(ma_set) if ma_set else s_period
    fast_ser = ma_series[fast_p]
    fast_pct = None
    if judgment_idx >= 1 and fast_ser[judgment_idx] is not None and fast_ser[judgment_idx - 1] is not None:
        slope_now = d * (float(fast_ser[judgment_idx]) - float(fast_ser[judgment_idx - 1]))
        hist_slopes = [
            d * (float(fast_ser[k]) - float(fast_ser[k - 1]))
            for k in range(max(1, sprint_window_start), judgment_idx + 1)
            if fast_ser[k] is not None and fast_ser[k - 1] is not None
        ]
        if len(hist_slopes) >= 10:
            count_below = sum(1 for val in hist_slopes if val <= slope_now)
            fast_pct = float(count_below) / float(len(hist_slopes))
    items.append({
        "id": f"sprint.ma{fast_p}_slope_pct",
        "group": "sprint",
        "label": f"MA{fast_p} 顺势斜率历史分位",
        "pre": None,
        "post": round(fast_pct, 3) if fast_pct is not None else None,
        "ratio": None,
        "unit": "percentile",
    })

    # Big bars recent
    big_bar_threshold = BIG_BAR_ATR_RATIO * atr_anchor
    recent_5 = bars[max(0, judgment_idx - 4):judgment_idx + 1]
    big_bars_count = sum(
        1 for r in recent_5
        if _finite(r.get("open")) and _finite(r.get("close")) and abs(float(r["close"]) - float(r["open"])) >= big_bar_threshold
    )
    items.append({
        "id": "sprint.big_bars_recent",
        "group": "sprint",
        "label": f"近5根大实体K线数 (≥{BIG_BAR_ATR_RATIO} ATR)",
        "pre": None,
        "post": big_bars_count,
        "ratio": None,
        "unit": "count",
    })

    # 5. Trigger
    # Trigger MAs
    trig_m = trigger_periods if trigger_periods else ([3, 5] if 3 in ma_series and 5 in ma_series else [])
    if len(trig_m) >= 2:
        t_fast = min(trig_m[0], trig_m[1])
        t_slow = max(trig_m[0], trig_m[1])
        f_ser = ma_series[t_fast]
        s_ser = ma_series[t_slow]
        # Reverse cross (for long: fast crosses below slow; for short: fast crosses above slow)
        cross_bars_ago = None
        for k in range(judgment_idx, max(0, post_start), -1):
            if f_ser[k] is not None and s_ser[k] is not None and f_ser[k - 1] is not None and s_ser[k - 1] is not None:
                gap_curr = d * (float(f_ser[k]) - float(s_ser[k]))
                gap_prev = d * (float(f_ser[k - 1]) - float(s_ser[k - 1]))
                if gap_prev >= 0 and gap_curr < 0:
                    cross_bars_ago = judgment_idx - k
                    break
        items.append({
            "id": f"trigger.cross_{t_fast}_{t_slow}_bars_ago",
            "group": "trigger",
            "label": f"MA{t_fast}/MA{t_slow} 逆向交叉距今根数",
            "pre": None,
            "post": cross_bars_ago,
            "ratio": None,
            "unit": "bars",
        })

        # gap change last 3 bars
        gap_c3 = None
        if judgment_idx >= 3 and f_ser[judgment_idx] is not None and s_ser[judgment_idx] is not None and f_ser[judgment_idx - 3] is not None and s_ser[judgment_idx - 3] is not None:
            g_now = d * (float(f_ser[judgment_idx]) - float(s_ser[judgment_idx]))
            g_3 = d * (float(f_ser[judgment_idx - 3]) - float(s_ser[judgment_idx - 3]))
            gap_c3 = (g_now - g_3) / atr_anchor
        items.append({
            "id": f"trigger.gap{t_fast}_{t_slow}_change3",
            "group": "trigger",
            "label": f"MA{t_fast}–MA{t_slow} 开口近3根变化 (ATR)",
            "pre": None,
            "post": round(gap_c3, 4) if gap_c3 is not None else None,
            "ratio": None,
            "unit": "ATR",
        })

    for p in (trigger_periods or [s_period]):
        ser = ma_series[p]
        turn_bars_ago = None
        for k in range(judgment_idx, max(0, post_start), -1):
            if ser[k] is not None and ser[k - 1] is not None and ser[k - 2] is not None:
                s_curr = d * (float(ser[k]) - float(ser[k - 1]))
                s_prev = d * (float(ser[k - 1]) - float(ser[k - 2]))
                if s_prev > 0 and s_curr <= 0:
                    turn_bars_ago = judgment_idx - k
                    break
        items.append({
            "id": f"trigger.ma{p}_turn_bars_ago",
            "group": "trigger",
            "label": f"MA{p} 斜率翻转距今根数",
            "pre": None,
            "post": turn_bars_ago,
            "ratio": None,
            "unit": "bars",
        })

    return {
        "schema": "exit-measure/v1",
        "status": "ready",
        "parameters": PARAMETERS,
        "direction": direction,
        "atr_anchor": round(atr_anchor, 4),
        "reference_leg": reference_leg,
        "posterior_leg": posterior_leg,
        "items": items,
    }
