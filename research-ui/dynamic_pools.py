"""Read-only dynamic MA state pool router & query service for /api/dynamic-state/pools.

Consumes `live_monitor/dynamic_blocks/v4_engine.py:analyze_timeline_v4` and
`research-ui/data_adapter.py:bars` directly without mutating any frozen snapshots
or truncating historical bars (`max_bars` is never capped).
"""
from __future__ import annotations

import json
import math
import os
import sys
import threading
from bisect import bisect_left, bisect_right
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

UI_DIR = Path(__file__).resolve().parent
PROJECT_DEFAULT = UI_DIR.parent
LIVE_MONITOR_DIR = PROJECT_DEFAULT / "live_monitor"

if str(UI_DIR) not in sys.path:
    sys.path.insert(0, str(UI_DIR))
if str(LIVE_MONITOR_DIR) not in sys.path:
    sys.path.insert(0, str(LIVE_MONITOR_DIR))

import data_adapter  # noqa: E402
from dynamic_blocks.v4_engine import (  # noqa: E402
    VERSION as ENGINE_VERSION,
    analyze_timeline_v4,
)

SHANGHAI_TZ = timezone(timedelta(hours=8))
WARMUP_BARS = 360
DEFAULT_LOOKBACK_DAYS = 5
_CACHE_LIMIT = 512

_POOL_CACHE_LOCK = threading.RLock()
_CLEANED_BARS_CACHE: "OrderedDict[Tuple[str, str, str], Tuple[Tuple[Any, ...], List[Dict[str, Any]]]]" = OrderedDict()
_TIMELINE_CACHE: "OrderedDict[Tuple[str, str, str, Tuple[Any, ...], int, int, int], Tuple[List[Dict[str, Any]], List[Dict[str, Any]], int, bool]]" = OrderedDict()

DEFAULT_TIMEFRAMES: Tuple[str, ...] = (
    "2d", "1d", "240m", "120m", "60m", "30m", "15m", "10m", "5m",
)
OPTIONAL_TIANQIN_TIMEFRAMES: Tuple[str, ...] = ("3m", "s30m", "s60m", "s120m")
ALLOWED_TIMEFRAMES = frozenset(DEFAULT_TIMEFRAMES) | frozenset(OPTIONAL_TIANQIN_TIMEFRAMES)

TIMEFRAME_ORDER_MAP: Dict[str, int] = {
    tf: i
    for i, tf in enumerate((
        "2d", "1d", "240m", "120m", "s120m", "60m", "s60m", "30m", "s30m", "15m", "10m", "5m", "3m",
    ))
}

TIMEFRAME_LABELS: Dict[str, str] = {
    "2d": "2d",
    "1d": "1d",
    "240m": "240m",
    "120m": "120m(点)",
    "s120m": "s120m(节)",
    "60m": "60m(点)",
    "s60m": "s60m(节)",
    "30m": "30m(点)",
    "s30m": "s30m(节)",
    "15m": "15m",
    "10m": "10m",
    "5m": "5m",
    "3m": "3m",
}

TF_MINUTES: Dict[str, int] = {
    "3m": 3,
    "5m": 5,
    "10m": 10,
    "15m": 15,
    "30m": 30,
    "s30m": 30,
    "60m": 60,
    "s60m": 60,
    "120m": 120,
    "s120m": 120,
    "240m": 240,
    "1d": 1440,
    "2d": 2880,
}

MT4_SYMBOLS: Tuple[Tuple[str, str, str], ...] = (
    ("XAUUSD", "mt4:XAUUSD", "黄金 XAUUSD"),
    ("OILUSD", "mt4:OILUSD", "原油 OILUSD"),
    ("USDCNH", "mt4:USDCNH", "离岸人民币 USDCNH"),
)
MT4_SUPPORTED_TFS = frozenset({"1d", "240m", "60m", "30m", "15m", "5m", "1m"})

# Strictly aligned with research-ui/static/dynamic-matrix.js:32-47
KIND_META: Dict[str, Dict[str, str]] = {
    "STAGE3":        {"label": "★S3合流",     "pill": "🚀S3",          "color": "#16a34a", "bg": "#dcfce7", "border": "#16a34a", "text": "#14532d"},
    "MACRO_DECAY":   {"label": "🛑大级二段衰", "pill": "🛑20×35衰",    "color": "#b91c1c", "bg": "#fee2e2", "border": "#b91c1c", "text": "#7f1d1d"},
    "WAVE2_DECAY":   {"label": "🟠二段背离",   "pill": "🟠10×20背离",   "color": "#ea580c", "bg": "#ffedd5", "border": "#ea580c", "text": "#9a3412"},
    "HANDOVER_5_10": {"label": "🔄5×10移交",   "pill": "🔄5×10移交",   "color": "#0d9488", "bg": "#ccfbf1", "border": "#0d9488", "text": "#115e59"},
    "ARC_BUILD":     {"label": "🟣成弧蓄势",   "pill": "🟣成弧",        "color": "#8b5cf6", "bg": "#f3e8ff", "border": "#8b5cf6", "text": "#5b21b6"},
    "ARC_FAILED":    {"label": "⚠️成弧失败",  "pill": "⚠️35缓·转35-60", "color": "#f59e0b", "bg": "#fef3c7", "border": "#d97706", "text": "#78350f"},
    "STATE_C":       {"label": "🔴空头风险态", "pill": "🔴C",           "color": "#dc2626", "bg": "#fee2e2", "border": "#dc2626", "text": "#7f1d1d"},
    "STATE_B":       {"label": "🟠慢缓快冲",   "pill": "🟠B",           "color": "#d97706", "bg": "#fef3c7", "border": "#d97706", "text": "#78350f"},
    "STATE_A":       {"label": "🟢快缓慢升",   "pill": "",              "color": "#059669", "bg": "#d1fae5", "border": "#059669", "text": "#064e3b"},
    "ORBIT":         {"label": "🟦轨道巡航",   "pill": "🟦轨道",        "color": "#0284c7", "bg": "#e0f2fe", "border": "#0284c7", "text": "#075985"},
    "CRUISE":        {"label": "🔹顺势过渡",   "pill": "",              "color": "#38bdf8", "bg": "#f0f9ff", "border": "#38bdf8", "text": "#0369a1"},
    "STAGE2":        {"label": "🔵S2走廊",     "pill": "",              "color": "#3b82f6", "bg": "#dbeafe", "border": "#3b82f6", "text": "#1e3a8a"},
    "STAGE1":        {"label": "🟢S1拉开",     "pill": "",              "color": "#10b981", "bg": "#d1fae5", "border": "#10b981", "text": "#065f46"},
    "NEUTRAL":       {"label": "⚪震荡/纠缠",  "pill": "",              "color": "#cbd5e1", "bg": "#f1f5f9", "border": "#94a3b8", "text": "#475569"},
}
S3B_STYLE: Dict[str, str] = {"color": "#d97706", "bg": "#fef3c7", "border": "#d97706", "text": "#92400e"}

POOL_DEFS: Tuple[Dict[str, Any], ...] = (
    {
        "id": "opp_resonance_boost",
        "section": "opportunity",
        "order": 1,
        "title": "🔥 多线共振提权池",
        "subtitle": "≥2组三线同步共振 (S3 / S1 / 平行轨道)，最高权重强去重",
    },
    {
        "id": "opp_s3_s1_impulse",
        "section": "opportunity",
        "order": 2,
        "title": "🚀 S3重启 / 🟢 S1展开池",
        "subtitle": "单组 S3 回踩合流重启或 S1 脉冲拉开（未进提权池）",
    },
    {
        "id": "opp_parallel_orbit",
        "section": "opportunity",
        "order": 3,
        "title": "🟦 平行轨道巡航池",
        "subtitle": "Stage4 平行轨道巡航（未进提权池）",
    },
    {
        "id": "opp_standalone_pair",
        "section": "opportunity",
        "order": 4,
        "title": "⚡ 宽距双线独立走势池 (10-20 / 20-35)",
        "subtitle": "三线外层走平时的 10-20 / 20-35 宽距独立走势",
    },
    {
        "id": "opp_pullback_arc",
        "section": "opportunity",
        "order": 5,
        "title": "🔵 S2走廊蓄势 / 🟣成弧观察池",
        "subtitle": "S2 走廊蓄势 / 10拉20成弧 / 良性快缓慢升",
    },
    {
        "id": "risk_wave2_decay",
        "section": "risk",
        "order": 1,
        "title": "🛑 二段背离衰竭池 (10×20 / 20×35)",
        "subtitle": "D(10,20) 主波段离场或 D(20,35) 大级终结警告（屏蔽机会池）",
    },
    {
        "id": "risk_state_c",
        "section": "risk",
        "order": 2,
        "title": "🔴 三级减速 / MA10逆向池 (STATE_C)",
        "subtitle": "MA10 逆向或三级减速衰竭（屏蔽机会池）",
    },
    {
        "id": "risk_state_b",
        "section": "risk",
        "order": 3,
        "title": "🟠 慢缓快冲防尾涨池 (STATE_B)",
        "subtitle": "MA20 减速后快线急冲警戒（若含 S3 则标 🚀S3+🟠B 并存）",
    },
    {
        "id": "risk_arc_failed_shift",
        "section": "risk",
        "order": 4,
        "title": "⚠️ 成弧失败升维池 (35缓·转35-60)",
        "subtitle": "10-20-35 成弧失败，观察 35-60 升维或等 MA35 复归",
    },
    {
        "id": "risk_handover_decay",
        "section": "risk",
        "order": 5,
        "title": "🔄 5×10移交 / S4二次衰退池",
        "subtitle": "D(5,10) 衰竭移交或 Stage4 二次展开衰退",
    },
)


def clear_caches() -> None:
    """清空动态池双层进程缓存（供测试隔离或强制冷读）."""
    with _POOL_CACHE_LOCK:
        _CLEANED_BARS_CACHE.clear()
        _TIMELINE_CACHE.clear()


def _lru_get(cache: OrderedDict, key: Any) -> Any:
    with _POOL_CACHE_LOCK:
        val = cache.get(key)
        if val is not None:
            cache.move_to_end(key)
        return val


def _lru_put(cache: OrderedDict, key: Any, val: Any) -> None:
    with _POOL_CACHE_LOCK:
        cache[key] = val
        cache.move_to_end(key)
        while len(cache) > _CACHE_LIMIT:
            cache.popitem(last=False)


def _series_dep_signature(root: Path, sym: str, tf: str, cid: str) -> Tuple[Any, ...]:
    paths = set(data_adapter.bar_dependency_paths(root, sym, tf))
    if cid.lower().startswith("tianqin:"):
        if tf in data_adapter.SESSION_GROUP_PERIODS:
            live_tf = data_adapter.SESSION_GROUP_PARENT
        elif tf in data_adapter.DAILY_GROUP_PERIODS:
            live_tf = "1d"
        else:
            live_tf = tf
        paths.add(root / "runtime" / "state" / "tianqin-live-market" / "bars" / sym / f"{live_tf}.json")
    return tuple(data_adapter._stat_token(p) for p in sorted(paths, key=lambda x: str(x)))


def _compact_to_cleaned(tuples: Sequence[Tuple[int, float, float, float, float, bool]]) -> List[Dict[str, Any]]:
    return [
        {
            "time": t,
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "gap_before": g,
            "is_complete": True,
        }
        for t, o, h, l, c, g in tuples
    ]


def _load_clean_compact_worker(args: Tuple[str, str, str, str]) -> Tuple[str, Any]:
    """Top-level picklable worker: loads full bars via data_adapter and returns compact 6-tuples."""
    root_str, sym, tf, cid = args
    try:
        ds = data_adapter.bars(Path(root_str), sym, tf, contract_id=cid, copy_result=False)
        cleaned = clean_completed_bars(ds.get("bars") or [])
        compact = [
            (b["time"], b["open"], b["high"], b["low"], b["close"], b["gap_before"])
            for b in cleaned
        ]
        return ("ok", compact)
    except Exception as exc:
        return ("err", f"load_error:{type(exc).__name__}:{exc}")


def _analyze_slice_worker(work_bars: List[Dict[str, Any]]) -> Tuple[str, Any]:
    """Top-level picklable worker: evaluates v4 timeline on pre-sliced bars."""
    try:
        return ("ok", analyze_timeline_v4(work_bars))
    except Exception as exc:
        return ("err", f"eval_error:{type(exc).__name__}:{exc}")


def is_opp_allowed(r: Dict[str, Any]) -> bool:
    """机会区前置准入：存在方向且未被二段背离或 STATE_C 封禁."""
    return (
        r.get("stage") != "INSUFFICIENT"
        and int(r.get("side_int") or 0) != 0
        and r.get("wave_decay_state") not in ("WAVE2_DECAY_10_20", "WAVE2_DECAY_20_35")
        and r.get("cascade_state") not in ("STATE_C_CASCADE_DECEL", "STATE_C_MA10_REVERSED")
    )


def assigned_opp_pool(r: Dict[str, Any]) -> Optional[str]:
    """机会/顺势池严格互斥路由（按 1→5 命中首个即止）."""
    if not is_opp_allowed(r):
        return None
    is_standalone = bool(r.get("is_standalone_pair"))
    has_s3 = bool(r.get("has_stage3"))
    stage = str(r.get("stage") or "")
    cascade = str(r.get("cascade_state") or "")
    overlap_cnt = int(r.get("overlap_count") or 0)

    if (
        not is_standalone
        and overlap_cnt >= 2
        and (has_s3 or stage in ("Stage1_ImpulseExpand", "Stage4_ParallelOrbit"))
    ):
        return "opp_resonance_boost"
    if not is_standalone and (has_s3 or stage == "Stage1_ImpulseExpand"):
        return "opp_s3_s1_impulse"
    if not is_standalone and (stage == "Stage4_ParallelOrbit" or bool(r.get("is_parallel_orbit"))):
        return "opp_parallel_orbit"
    if is_standalone and (
        has_s3
        or stage in ("Stage1_ImpulseExpand", "Stage4_ParallelOrbit", "Stage2_CorridorPullback")
    ):
        return "opp_standalone_pair"
    if not is_standalone and (
        stage == "Stage2_CorridorPullback"
        or cascade in ("STATE_ARC_BUILD", "STATE_A_FAST_SLOW_UP")
    ):
        return "opp_pullback_arc"
    return None


def matching_risk_pools(r: Dict[str, Any]) -> List[str]:
    """风险预警池独立多选（允许跨风险框并存交叉确认）."""
    if r.get("stage") == "INSUFFICIENT" or int(r.get("side_int") or 0) == 0:
        return []
    out: List[str] = []
    wds = str(r.get("wave_decay_state") or "NONE")
    cas = str(r.get("cascade_state") or "NEUTRAL")
    stage = str(r.get("stage") or "")
    if wds in ("WAVE2_DECAY_20_35", "WAVE2_DECAY_10_20"):
        out.append("risk_wave2_decay")
    if cas in ("STATE_C_MA10_REVERSED", "STATE_C_CASCADE_DECEL"):
        out.append("risk_state_c")
    if cas == "STATE_B_SLOW_THEN_FAST":
        out.append("risk_state_b")
    if cas == "STATE_ARC_FAILED_SHIFT":
        out.append("risk_arc_failed_shift")
    if wds == "WAVE2_HANDOVER_5_10" or (stage == "Stage4_SecondExpDecay" and wds == "NONE"):
        out.append("risk_handover_decay")
    return out


def row_in_pool(pool_id: str, section: str, r: Dict[str, Any]) -> bool:
    if section == "opportunity":
        return assigned_opp_pool(r) == pool_id
    return pool_id in matching_risk_pools(r)


def _wall_clock_epoch(value: Any) -> int:
    s = str(value or "").strip().replace("Z", "+00:00")
    if len(s) >= 10 and s[4] == "." and s[7] == ".":
        s = s[:10].replace(".", "-") + s[10:]
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        dt = datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
    return int(dt.replace(tzinfo=timezone.utc).timestamp())


def clean_completed_bars(raw_bars: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """清洗已完成 K 线，不做 max_bars 截断（参照 signal_detector.normalize_completed_bars）."""
    by_time: Dict[int, Dict[str, Any]] = {}
    for row in raw_bars:
        if not isinstance(row, dict):
            continue
        if row.get("is_complete") is False:
            continue
        try:
            o = float(row["open"])
            h = float(row["high"])
            l = float(row["low"])
            c = float(row["close"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (math.isfinite(o) and math.isfinite(h) and math.isfinite(l) and math.isfinite(c)):
            continue
        if min(o, h, l, c) <= 0 or h < max(o, c, l) or l > min(o, c, h):
            continue
        raw_t = row.get("time")
        src_time = str(row.get("source_time") or raw_t or "").strip()
        if isinstance(raw_t, int) and not isinstance(raw_t, bool):
            t_val = int(raw_t)
        else:
            if not src_time:
                continue
            try:
                t_val = _wall_clock_epoch(src_time)
            except ValueError:
                continue
        if not src_time:
            src_time = datetime.fromtimestamp(t_val, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        gap_val = row.get("gap_before") in (True, "True", "true", 1, "1")
        by_time[t_val] = {
            "time": t_val,
            "source_time": src_time,
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": float(row.get("volume") or 0.0),
            "open_interest": float(row.get("open_interest") or 0.0),
            "is_complete": True,
            "gap_before": gap_val,
        }
    return [by_time[t] for t in sorted(by_time)]


def date_str_to_ts_bounds(start_date: str, end_date: str) -> Tuple[int, int]:
    try:
        sd = datetime.strptime(start_date.strip(), "%Y-%m-%d").date()
        ed = datetime.strptime(end_date.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(f"日期格式必须为 YYYY-MM-DD: {start_date} ~ {end_date}") from exc
    if sd > ed:
        raise ValueError(f"开始日期不能晚于结束日期: {start_date} > {end_date}")
    start_ts = int(datetime(sd.year, sd.month, sd.day, 0, 0, 0, tzinfo=timezone.utc).timestamp())
    end_ts = int(datetime(ed.year, ed.month, ed.day, 23, 59, 59, tzinfo=timezone.utc).timestamp())
    return start_ts, end_ts


def slice_bars_for_window(
    cleaned: Sequence[Dict[str, Any]],
    start_ts: int,
    end_ts: int,
    warmup_bars: int = WARMUP_BARS,
) -> Dict[str, Any]:
    """二分定位区间并往前多取 warmup_bars 根，避免大历史全量跑引擎."""
    if not cleaned:
        return {"work_bars": [], "win_start_local": 0, "has_bars_in_window": False}
    times = [int(b["time"]) for b in cleaned]
    idx_end = bisect_right(times, end_ts) - 1
    if idx_end < 0:
        return {"work_bars": [], "win_start_local": 0, "has_bars_in_window": False}
    idx_start = bisect_left(times, start_ts)
    anchor = min(idx_start, idx_end)
    slice_start = max(0, anchor - max(0, int(warmup_bars)))
    work_bars = list(cleaned[slice_start : idx_end + 1])
    win_start_local = max(0, idx_start - slice_start)
    return {
        "work_bars": work_bars,
        "win_start_local": win_start_local,
        "has_bars_in_window": idx_start <= idx_end,
    }


def trace_pool_run_backward(
    work_bars: Sequence[Dict[str, Any]],
    timeline: Sequence[Dict[str, Any]],
    idx: int,
    pool_id: str,
    section: str,
) -> Tuple[int, int]:
    """沿时间轴严格回溯同一池且同向连续段，遇 gap_before 或 INSUFFICIENT 截断."""
    side = int(timeline[idx].get("side_int") or 0)
    k = idx
    while k > 0:
        if work_bars[k].get("gap_before") is True:
            break
        prev = timeline[k - 1]
        if (
            prev.get("stage") == "INSUFFICIENT"
            or int(prev.get("side_int") or 0) != side
            or not row_in_pool(pool_id, section, prev)
        ):
            break
        k -= 1
    return k, idx - k + 1


def format_duration_text(duration_bars: int, timeframe: str) -> str:
    n = max(1, int(duration_bars))
    mins = TF_MINUTES.get(timeframe)
    if mins is None:
        return f"{n}根"
    if timeframe == "1d":
        return f"{n}根 ({n}日)"
    if timeframe == "2d":
        return f"{n}根 ({n * 2}日)"
    total_mins = n * mins
    if total_mins < 60:
        return f"{n}根 ({total_mins}m)"
    if total_mins % 60 == 0:
        return f"{n}根 ({total_mins // 60}h)"
    return f"{n}根 ({total_mins / 60:.1f}h)"


def _fmt_wall_time(ts: int, timeframe: str) -> str:
    dt = datetime.fromtimestamp(int(ts), timezone.utc)
    if timeframe in ("1d", "2d"):
        return dt.strftime("%Y-%m-%d")
    return dt.strftime("%Y-%m-%d %H:%M")


def build_ma_group_info(r: Dict[str, Any]) -> Dict[str, Any]:
    if r.get("is_standalone_pair"):
        ma_label = f"双线 {r.get('active_triad') or ''}".strip()
    else:
        hl = str(r.get("highlight_triad") or "")
        ma_label = hl if (hl and hl != "NONE") else str(r.get("active_triad") or "")
    wc = r.get("wide_corridor") or {}
    wide_hint = ""
    if wc.get("is_wide"):
        wide_hint = f"宽距 MA{wc.get('pair')} {float(wc.get('width_atr') or 0.0):.2f}ATR"
    return {
        "ma_group_label": ma_label,
        "opposing_macro_ma": r.get("opposing_macro_ma"),
        "wide_corridor_hint": wide_hint,
    }


def _style_copy(meta: Dict[str, str]) -> Dict[str, str]:
    return {
        "color": meta["color"],
        "bg": meta["bg"],
        "border": meta["border"],
        "text": meta["text"],
    }


def build_badge_meta(pool_id: str, section: str, r: Dict[str, Any]) -> Dict[str, Any]:
    s3_stage = r.get("stage3_stage")
    s3_num = "①" if s3_stage == "Stage3_Buy1_CorridorTurn" else ("②" if s3_stage == "Stage3_Buy2_ReCrossResume" else "")
    has_s3 = bool(r.get("has_stage3"))
    cas = str(r.get("cascade_state") or "NEUTRAL")
    wds = str(r.get("wave_decay_state") or "NONE")
    stage = str(r.get("stage") or "")
    overlap_cnt = int(r.get("overlap_count") or 0)

    if section == "risk":
        if pool_id == "risk_wave2_decay":
            if wds == "WAVE2_DECAY_20_35":
                return {"badge_kind": "MACRO_DECAY", "badge_text": "🛑20×35衰", "badge_style": _style_copy(KIND_META["MACRO_DECAY"])}
            return {"badge_kind": "WAVE2_DECAY", "badge_text": "🟠10×20背离", "badge_style": _style_copy(KIND_META["WAVE2_DECAY"])}
        if pool_id == "risk_state_c":
            txt = "🔴10逆" if cas == "STATE_C_MA10_REVERSED" else "🔴C"
            return {"badge_kind": "STATE_C", "badge_text": txt, "badge_style": _style_copy(KIND_META["STATE_C"])}
        if pool_id == "risk_state_b":
            if has_s3:
                return {"badge_kind": "STATE_B", "badge_text": f"🚀S3{s3_num}+🟠B", "badge_style": dict(S3B_STYLE)}
            return {"badge_kind": "STATE_B", "badge_text": "🟠B", "badge_style": _style_copy(KIND_META["STATE_B"])}
        if pool_id == "risk_arc_failed_shift":
            return {"badge_kind": "ARC_FAILED", "badge_text": "⚠️35缓·转35-60", "badge_style": _style_copy(KIND_META["ARC_FAILED"])}
        if pool_id == "risk_handover_decay":
            if wds == "WAVE2_HANDOVER_5_10":
                return {"badge_kind": "HANDOVER_5_10", "badge_text": "🔄5×10移交", "badge_style": _style_copy(KIND_META["HANDOVER_5_10"])}
            return {"badge_kind": "STATE_B", "badge_text": "⚠️S4衰退", "badge_style": _style_copy(KIND_META["STATE_B"])}

    if has_s3 and cas == "STATE_B_SLOW_THEN_FAST":
        return {"badge_kind": "STAGE3", "badge_text": f"🚀S3{s3_num}+🟠B", "badge_style": dict(S3B_STYLE)}
    if has_s3:
        suffix = f"·{overlap_cnt}重" if pool_id == "opp_resonance_boost" else ""
        return {"badge_kind": "STAGE3", "badge_text": f"🚀S3{s3_num}{suffix}", "badge_style": _style_copy(KIND_META["STAGE3"])}
    if stage == "Stage4_ParallelOrbit" or bool(r.get("is_parallel_orbit")):
        suffix = f"·{overlap_cnt}重" if pool_id == "opp_resonance_boost" else ""
        return {"badge_kind": "ORBIT", "badge_text": f"🟦轨道{suffix}", "badge_style": _style_copy(KIND_META["ORBIT"])}
    if stage == "Stage1_ImpulseExpand":
        txt = f"🟢S1·{overlap_cnt}重" if overlap_cnt >= 2 else "🟢S1拉开"
        return {"badge_kind": "STAGE1", "badge_text": txt, "badge_style": _style_copy(KIND_META["STAGE1"])}
    if cas == "STATE_ARC_BUILD":
        return {"badge_kind": "ARC_BUILD", "badge_text": "🟣成弧", "badge_style": _style_copy(KIND_META["ARC_BUILD"])}
    if cas == "STATE_A_FAST_SLOW_UP":
        return {"badge_kind": "STATE_A", "badge_text": "🟢快缓慢升", "badge_style": _style_copy(KIND_META["STATE_A"])}
    if stage == "Stage2_CorridorPullback":
        return {"badge_kind": "STAGE2", "badge_text": "🔵S2走廊", "badge_style": _style_copy(KIND_META["STAGE2"])}
    return {"badge_kind": "NEUTRAL", "badge_text": stage or "NEUTRAL", "badge_style": _style_copy(KIND_META["NEUTRAL"])}


def _build_pool_item(
    *,
    pool_id: str,
    section: str,
    contract: Dict[str, str],
    timeframe: str,
    work_bars: Sequence[Dict[str, Any]],
    timeline: Sequence[Dict[str, Any]],
    entry_idx: int,
    end_idx: int,
    is_active: bool,
) -> Dict[str, Any]:
    r = timeline[end_idx]
    entry_ts = int(work_bars[entry_idx]["time"])
    dur_bars = end_idx - entry_idx + 1
    exit_ts = None if is_active else int(work_bars[end_idx]["time"])
    ma_info = build_ma_group_info(r)
    badge_info = build_badge_meta(pool_id, section, r)
    side_int = int(r.get("side_int") or 0)
    return {
        "pool_id": pool_id,
        "section": section,
        "symbol": contract["symbol"],
        "symbol_name": contract["symbol_name"],
        "contract_id": contract["contract_id"],
        "source": contract["source"],
        "timeframe": timeframe,
        "timeframe_label": TIMEFRAME_LABELS.get(timeframe, timeframe),
        "side": "LONG" if side_int > 0 else "SHORT",
        "side_int": side_int,
        "badge_kind": badge_info["badge_kind"],
        "badge_text": badge_info["badge_text"],
        "badge_style": badge_info["badge_style"],
        "ma_group_label": ma_info["ma_group_label"],
        "active_triad": r.get("active_triad"),
        "highlight_triad": r.get("highlight_triad"),
        "is_standalone_pair": bool(r.get("is_standalone_pair")),
        "overlap_count": int(r.get("overlap_count") or 0),
        "opposing_macro_ma": ma_info["opposing_macro_ma"],
        "wide_corridor_hint": ma_info["wide_corridor_hint"],
        "stage": r.get("stage"),
        "cascade_state": r.get("cascade_state"),
        "wave_decay_state": r.get("wave_decay_state"),
        "entry_time": entry_ts,
        "entry_time_str": _fmt_wall_time(entry_ts, timeframe),
        "duration_bars": dur_bars,
        "duration_text": format_duration_text(dur_bars, timeframe),
        "is_active": bool(is_active),
        "exit_time": exit_ts,
        "exit_time_str": _fmt_wall_time(exit_ts, timeframe) if exit_ts is not None else None,
        "last_time": int(work_bars[end_idx]["time"]),
        "last_time_str": _fmt_wall_time(int(work_bars[end_idx]["time"]), timeframe),
        "close": r.get("close"),
    }


def extract_series_pool_items(
    *,
    contract: Dict[str, str],
    timeframe: str,
    work_bars: Sequence[Dict[str, Any]],
    timeline: Sequence[Dict[str, Any]],
    start_ts: int,
    end_ts: int,
    win_start_local: int,
    has_bars_in_window: bool,
    mode: str = "as_of",
    entered_only: bool = True,
) -> List[Dict[str, Any]]:
    """从 v4 timeline 提取符合条件的各池条目（支持 as_of 与 window 两种口径）."""
    n = len(timeline)
    if n == 0 or len(work_bars) != n:
        return []

    items: List[Dict[str, Any]] = []
    if mode == "as_of":
        last_idx = n - 1
        last_row = timeline[last_idx]
        if last_row.get("stage") == "INSUFFICIENT" or int(last_row.get("side_int") or 0) == 0:
            return []

        candidates: List[Tuple[str, str]] = []
        opp_pid = assigned_opp_pool(last_row)
        if opp_pid:
            candidates.append((opp_pid, "opportunity"))
        for r_pid in matching_risk_pools(last_row):
            candidates.append((r_pid, "risk"))

        for pid, section in candidates:
            entry_idx, _ = trace_pool_run_backward(work_bars, timeline, last_idx, pid, section)
            entry_ts = int(work_bars[entry_idx]["time"])
            if entered_only and entry_ts < start_ts:
                continue
            items.append(
                _build_pool_item(
                    pool_id=pid,
                    section=section,
                    contract=contract,
                    timeframe=timeframe,
                    work_bars=work_bars,
                    timeline=timeline,
                    entry_idx=entry_idx,
                    end_idx=last_idx,
                    is_active=True,
                )
            )
        return items

    if not has_bars_in_window:
        return []

    for pdef in POOL_DEFS:
        pid = pdef["id"]
        section = pdef["section"]
        i = max(0, win_start_local)
        while i < n:
            row_i = timeline[i]
            ts_i = int(work_bars[i]["time"])
            if ts_i > end_ts:
                break
            side_i = int(row_i.get("side_int") or 0)
            if side_i == 0 or row_i.get("stage") == "INSUFFICIENT" or not row_in_pool(pid, section, row_i):
                i += 1
                continue
            is_new_entry = (
                i == 0
                or work_bars[i].get("gap_before") is True
                or timeline[i - 1].get("stage") == "INSUFFICIENT"
                or int(timeline[i - 1].get("side_int") or 0) != side_i
                or not row_in_pool(pid, section, timeline[i - 1])
            )
            if not is_new_entry:
                i += 1
                continue
            j = i
            while j + 1 < n:
                if work_bars[j + 1].get("gap_before") is True:
                    break
                nxt = timeline[j + 1]
                if (
                    nxt.get("stage") == "INSUFFICIENT"
                    or int(nxt.get("side_int") or 0) != side_i
                    or not row_in_pool(pid, section, nxt)
                ):
                    break
                j += 1
            if ts_i >= start_ts:
                items.append(
                    _build_pool_item(
                        pool_id=pid,
                        section=section,
                        contract=contract,
                        timeframe=timeframe,
                        work_bars=work_bars,
                        timeline=timeline,
                        entry_idx=i,
                        end_idx=j,
                        is_active=(j == n - 1),
                    )
                )
            i = j + 1
    return items


def _load_default_contracts(project: Path) -> List[Dict[str, str]]:
    cfg_path = project / "live_monitor" / "config.json"
    contracts: List[Dict[str, str]] = []
    if cfg_path.is_file():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        for entry in cfg.get("symbols", []):
            sym = str(entry.get("symbol") or "").strip() if isinstance(entry, dict) else str(entry).strip()
            if not sym:
                continue
            cid = str(entry.get("contract_id") or f"tianqin:{sym}") if isinstance(entry, dict) else f"tianqin:{sym}"
            raw_name = str(entry.get("name") or sym) if isinstance(entry, dict) else sym
            short_name = raw_name.replace("加权指数", "").strip() or sym.split(".")[-1]
            contracts.append({
                "symbol": sym,
                "contract_id": cid,
                "symbol_name": short_name,
                "source": "tianqin",
            })
    return contracts


def _mt4_contracts() -> List[Dict[str, str]]:
    return [
        {
            "symbol": sym,
            "contract_id": cid,
            "symbol_name": name,
            "source": "mt4",
        }
        for sym, cid, name in MT4_SYMBOLS
    ]


def _resolve_target_contracts(
    project: Path,
    symbols: Optional[Sequence[str]],
    include_mt4: bool,
) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    tq_list = _load_default_contracts(project)
    mt4_list = _mt4_contracts()
    all_known = tq_list + mt4_list
    available_symbols = [
        {"symbol": c["symbol"], "contract_id": c["contract_id"], "name": c["symbol_name"], "source": c["source"]}
        for c in (all_known if include_mt4 else tq_list)
    ]

    if not symbols:
        return (all_known if include_mt4 else tq_list), available_symbols

    wanted = [str(s).strip() for s in symbols if str(s).strip()]
    wanted_lower = {w.lower() for w in wanted}
    selected: List[Dict[str, str]] = []
    for c in all_known:
        if (
            c["contract_id"].lower() in wanted_lower
            or c["symbol"].lower() in wanted_lower
            or c["symbol"].split(".")[-1].lower() in wanted_lower
        ):
            selected.append(c)
    return selected, available_symbols


def _resolve_target_timeframes(timeframes: Optional[Sequence[str]]) -> List[str]:
    if not timeframes:
        return list(DEFAULT_TIMEFRAMES)
    seen = set()
    out: List[str] = []
    for tf in timeframes:
        norm = str(tf).strip()
        if not norm:
            continue
        if norm not in ALLOWED_TIMEFRAMES:
            raise ValueError(f"不支持的周期参数: {norm}")
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    if not out:
        return list(DEFAULT_TIMEFRAMES)
    out.sort(key=lambda x: TIMEFRAME_ORDER_MAP.get(x, 999))
    return out


def _collect_cleaned_and_slices(
    root: Path,
    target_contracts: Sequence[Dict[str, str]],
    target_tfs: Sequence[str],
    start_ts: int,
    end_ts: int,
    *,
    parallel: bool,
) -> Tuple[List[Tuple[Dict[str, str], str, Tuple[Any, ...]]], Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], List[Dict[str, Any]], int, bool]], List[Dict[str, str]]]:
    root_resolved = str(root.resolve())
    skipped: List[Dict[str, str]] = []
    cleaned_map: Dict[Tuple[str, str], Tuple[Tuple[Any, ...], List[Dict[str, Any]]]] = {}
    load_misses: List[Tuple[Dict[str, str], str, Tuple[Any, ...]]] = []

    for contract in target_contracts:
        cid = contract["contract_id"]
        sym = contract["symbol"]
        src = contract["source"]
        for tf in target_tfs:
            if src == "mt4" and tf not in MT4_SUPPORTED_TFS:
                skipped.append({"contract_id": cid, "timeframe": tf, "reason": "unsupported_mt4_timeframe"})
                continue
            try:
                dep_sig = _series_dep_signature(root, sym, tf, cid)
            except Exception as exc:
                skipped.append({"contract_id": cid, "timeframe": tf, "reason": f"dep_error:{type(exc).__name__}:{exc}"})
                continue
            cached = _lru_get(_CLEANED_BARS_CACHE, (root_resolved, cid, tf))
            if cached is not None and cached[0] == dep_sig:
                cleaned_map[(cid, tf)] = cached
            else:
                load_misses.append((contract, tf, dep_sig))

    def _store_loaded(contract: Dict[str, str], tf: str, dep_sig: Tuple[Any, ...], cleaned: List[Dict[str, Any]]) -> None:
        cid = contract["contract_id"]
        entry = (dep_sig, cleaned)
        _lru_put(_CLEANED_BARS_CACHE, (root_resolved, cid, tf), entry)
        cleaned_map[(cid, tf)] = entry

    if load_misses:
        used_pool = False
        if parallel and len(load_misses) >= 8:
            try:
                max_workers = min(6, os.cpu_count() or 4)
                worker_args = [
                    (root_resolved, c["symbol"], tf, c["contract_id"])
                    for c, tf, _ in load_misses
                ]
                with ProcessPoolExecutor(max_workers=max_workers) as pool:
                    results = list(pool.map(_load_clean_compact_worker, worker_args))
                for (c, tf, dep_sig), (status, payload_val) in zip(load_misses, results):
                    if status == "ok":
                        _store_loaded(c, tf, dep_sig, _compact_to_cleaned(payload_val))
                    else:
                        skipped.append({"contract_id": c["contract_id"], "timeframe": tf, "reason": str(payload_val)})
                used_pool = True
            except Exception:
                used_pool = False
        if not used_pool:
            for c, tf, dep_sig in load_misses:
                cid = c["contract_id"]
                if (cid, tf) in cleaned_map:
                    continue
                try:
                    ds = data_adapter.bars(root, c["symbol"], tf, contract_id=cid, copy_result=False)
                    cleaned = clean_completed_bars(ds.get("bars") or [])
                    _store_loaded(c, tf, dep_sig, cleaned)
                except Exception as exc:
                    skipped.append({"contract_id": cid, "timeframe": tf, "reason": f"load_error:{type(exc).__name__}:{exc}"})

    ordered_keys: List[Tuple[Dict[str, str], str, Tuple[Any, ...]]] = []
    ready_slices: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], List[Dict[str, Any]], int, bool]] = {}
    slice_misses: List[Tuple[Dict[str, str], str, Tuple[Any, ...], List[Dict[str, Any]], int, bool]] = []

    for contract in target_contracts:
        cid = contract["contract_id"]
        for tf in target_tfs:
            pair = cleaned_map.get((cid, tf))
            if pair is None:
                continue
            dep_sig, cleaned = pair
            tl_key = (root_resolved, cid, tf, dep_sig, start_ts, end_ts, WARMUP_BARS)
            tl_cached = _lru_get(_TIMELINE_CACHE, tl_key)
            if tl_cached is not None:
                if len(tl_cached[0]) < 26:
                    skipped.append({"contract_id": cid, "timeframe": tf, "reason": "insufficient_bars"})
                    continue
                ordered_keys.append((contract, tf, dep_sig))
                ready_slices[(cid, tf)] = tl_cached
                continue

            sliced = slice_bars_for_window(cleaned, start_ts, end_ts, warmup_bars=WARMUP_BARS)
            work_bars = sliced["work_bars"]
            if len(work_bars) < 26:
                _lru_put(_TIMELINE_CACHE, tl_key, (work_bars, [], sliced["win_start_local"], sliced["has_bars_in_window"]))
                skipped.append({"contract_id": cid, "timeframe": tf, "reason": "insufficient_bars"})
                continue
            ordered_keys.append((contract, tf, dep_sig))
            slice_misses.append((contract, tf, dep_sig, work_bars, sliced["win_start_local"], sliced["has_bars_in_window"]))

    if slice_misses:
        used_slice_pool = False
        if parallel and len(slice_misses) >= 24:
            try:
                max_workers = min(6, os.cpu_count() or 4)
                with ProcessPoolExecutor(max_workers=max_workers) as pool:
                    results = list(pool.map(_analyze_slice_worker, [x[3] for x in slice_misses]))
                for (c, tf, dep_sig, work_bars, win_start, has_win), (status, res_val) in zip(slice_misses, results):
                    cid = c["contract_id"]
                    tl_key = (root_resolved, cid, tf, dep_sig, start_ts, end_ts, WARMUP_BARS)
                    if status == "ok":
                        bundle = (work_bars, res_val, win_start, has_win)
                        _lru_put(_TIMELINE_CACHE, tl_key, bundle)
                        ready_slices[(cid, tf)] = bundle
                    else:
                        skipped.append({"contract_id": cid, "timeframe": tf, "reason": str(res_val)})
                used_slice_pool = True
            except Exception:
                used_slice_pool = False
        if not used_slice_pool:
            for c, tf, dep_sig, work_bars, win_start, has_win in slice_misses:
                cid = c["contract_id"]
                if (cid, tf) in ready_slices:
                    continue
                tl_key = (root_resolved, cid, tf, dep_sig, start_ts, end_ts, WARMUP_BARS)
                timeline = analyze_timeline_v4(work_bars)
                bundle = (work_bars, timeline, win_start, has_win)
                _lru_put(_TIMELINE_CACHE, tl_key, bundle)
                ready_slices[(cid, tf)] = bundle

    return ordered_keys, ready_slices, skipped


def query_pools(
    project: Optional[Path] = None,
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    mode: str = "as_of",
    entered_only: bool = True,
    symbols: Optional[Sequence[str]] = None,
    include_mt4: bool = False,
    timeframes: Optional[Sequence[str]] = None,
    parallel: bool = True,
) -> Dict[str, Any]:
    """按日期区间与口径扫描全市场并返回后端自描述的动态矩阵池列表."""
    root = Path(project) if project is not None else PROJECT_DEFAULT
    if mode not in ("as_of", "window"):
        raise ValueError(f"不支持的查询模式 mode={mode!r}，必须为 'as_of' 或 'window'")

    today_sh = datetime.now(SHANGHAI_TZ).date()
    ed_str = str(end_date).strip() if end_date else today_sh.strftime("%Y-%m-%d")
    if start_date:
        sd_str = str(start_date).strip()
    else:
        ed_dt = datetime.strptime(ed_str, "%Y-%m-%d").date()
        sd_str = (ed_dt - timedelta(days=DEFAULT_LOOKBACK_DAYS - 1)).strftime("%Y-%m-%d")

    start_ts, end_ts = date_str_to_ts_bounds(sd_str, ed_str)
    target_tfs = _resolve_target_timeframes(timeframes)
    target_contracts, available_symbols = _resolve_target_contracts(root, symbols, include_mt4)

    ordered_keys, ready_slices, skipped = _collect_cleaned_and_slices(
        root, target_contracts, target_tfs, start_ts, end_ts, parallel=parallel
    )

    items_by_pool: Dict[str, List[Dict[str, Any]]] = {p["id"]: [] for p in POOL_DEFS}
    scanned_series = 0

    for contract, tf, _ in ordered_keys:
        cid = contract["contract_id"]
        bundle = ready_slices.get((cid, tf))
        if bundle is None:
            continue
        work_bars, timeline, win_start_local, has_bars_in_window = bundle
        scanned_series += 1
        found = extract_series_pool_items(
            contract=contract,
            timeframe=tf,
            work_bars=work_bars,
            timeline=timeline,
            start_ts=start_ts,
            end_ts=end_ts,
            win_start_local=win_start_local,
            has_bars_in_window=has_bars_in_window,
            mode=mode,
            entered_only=bool(entered_only),
        )
        for it in found:
            items_by_pool[it["pool_id"]].append(it)

    pools_out: List[Dict[str, Any]] = []
    opp_count = 0
    risk_count = 0
    for pdef in POOL_DEFS:
        pid = pdef["id"]
        rows = items_by_pool[pid]
        rows.sort(
            key=lambda x: (
                -int(x["entry_time"]),
                -int(x["overlap_count"]),
                int(x["duration_bars"]),
                str(x["contract_id"]),
                TIMEFRAME_ORDER_MAP.get(str(x["timeframe"]), 999),
            )
        )
        if pdef["section"] == "opportunity":
            opp_count += len(rows)
        else:
            risk_count += len(rows)
        pools_out.append({
            "id": pid,
            "section": pdef["section"],
            "order": pdef["order"],
            "title": pdef["title"],
            "subtitle": pdef["subtitle"],
            "count": len(rows),
            "items": rows,
        })

    return {
        "version": ENGINE_VERSION,
        "generated_at": datetime.now(SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "query": {
            "start_date": sd_str,
            "end_date": ed_str,
            "mode": mode,
            "entered_only": bool(entered_only),
            "include_mt4": bool(include_mt4),
            "timeframes": target_tfs,
            "symbols": [c["contract_id"] for c in target_contracts],
        },
        "available_symbols": available_symbols,
        "summary": {
            "total_items": opp_count + risk_count,
            "opportunity_items": opp_count,
            "risk_items": risk_count,
            "scanned_series": scanned_series,
            "skipped_count": len(skipped),
        },
        "skipped": skipped,
        "pools": pools_out,
    }
