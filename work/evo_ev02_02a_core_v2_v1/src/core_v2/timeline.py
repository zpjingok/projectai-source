"""Timeline, equal-trading-minute session-bar timeframe inference (fixing `core_v1` `'585m'` defect),
explicit `bar_close_ts` & `parent_available_ts <= micro_close_ts` causal alignment (ADV-01C-RT-01).

Pure Python >= 3.9 stdlib (ZERO third-party or network imports).
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Dict, List, Optional, Tuple, Union

from .guard import SHANGHAI_TZ, SHANGHAI_UTC_OFFSET_SEC, epoch_shanghai_wall_clock, format_wall_clock_iso

TF_SECONDS: Dict[str, int] = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
    "2d": 172800,
    "4d": 345600,
    "5d": 432000,
    "8d": 691200,
    "20d": 1728000,
    "1w": 604800,
}

STANDARD_TF_BUCKETS: List[Tuple[int, str]] = [
    (60, "1m"),
    (180, "3m"),
    (300, "5m"),
    (600, "10m"),
    (900, "15m"),
    (1800, "30m"),
    (3600, "60m"),
    (7200, "120m"),
    (14400, "240m"),
    (86400, "1d"),
    (172800, "2d"),
    (345600, "4d"),
    (432000, "5d"),
    (691200, "8d"),
    (1728000, "20d"),
]

LIVE_5_FRACTAL_PAIRS: List[Tuple[str, str]] = [
    ("240m", "60m"),
    ("120m", "60m"),
    ("120m", "30m"),
    ("60m", "15m"),
    ("120m", "10m"),
]

QUALITY_PRIO: Dict[str, int] = {
    "240m->60m": 0,
    "120m->60m": 1,
    "1d->60m": 2,
    "120m->30m": 3,
    "60m->15m": 4,
    "120m->10m": 5,
    "60m->10m": 6,
}


def _match_bucket(sec: float) -> Optional[str]:
    best_sec, best_label = min(STANDARD_TF_BUCKETS, key=lambda b: abs(sec - b[0]))
    if abs(sec - best_sec) <= best_sec * 0.25:
        return best_label
    return None


def _active_trading_seconds_cn_futures(
    t_start: int,
    t_end: int,
    *,
    night_close_min: int = 23 * 60,
) -> int:
    """Compute active trading seconds inside `[t_start, t_end)` on China domestic futures schedules
    by subtracting standard non-trading breaks (`10:15-10:30`, `11:30-13:30`, `15:00-21:00`, and
    overnight `night_close -> 09:00`).

    Works purely on Shanghai wall-clock epoch seconds (no market calendar hardcoding; only generic
    break stripping for timestamp-only `infer_tf_label` fallback on session bars).
    """
    if t_end <= t_start:
        return 0
    wall = t_end - t_start
    if wall > 86400:
        return -1  # weekend or multi-day holiday gap; skip in inference

    # Build active intervals covering the 1-2 calendar days overlapping [t_start, t_end]
    day0 = (t_start // 86400) * 86400
    active = 0
    for d_off in (-86400, 0, 86400):
        base = day0 + d_off
        # Daytime trading sessions: 09:00-10:15, 10:30-11:30, 13:30-15:00
        windows = [
            (base + 9 * 3600, base + 10 * 3600 + 900),
            (base + 10 * 3600 + 1800, base + 11 * 3600 + 1800),
            (base + 13 * 3600 + 1800, base + 15 * 3600),
        ]
        # Night session: 21:00 -> night_close_min (same day if >= 21*60 else next day)
        if night_close_min >= 21 * 60:
            windows.append((base + 21 * 3600, base + night_close_min * 60))
        elif night_close_min > 0:
            windows.append((base + 21 * 3600, base + 86400 + night_close_min * 60))
        for w0, w1 in windows:
            lo = max(t_start, w0)
            hi = min(t_end, w1)
            if hi > lo:
                active += hi - lo
    return active


def _infer_night_close_min_from_opens(sample: Sequence[Dict[str, Any]]) -> int:
    """Infer generic night-close cutoff (23:00 / 01:00 / 02:30) from bar open/close minutes of day."""
    has_post_0100 = False
    has_post_2300 = False
    for b in sample:
        for k in ("time", "open_ts", "close_ts"):
            if k in b and b[k] is not None:
                m = (int(b[k]) % 86400) // 60
                if 60 < m <= 180:
                    has_post_0100 = True
                elif m > 23 * 60 or (0 <= m <= 60):
                    has_post_2300 = True
    if has_post_0100:
        return 2 * 60 + 30
    if has_post_2300:
        return 1 * 60
    return 23 * 60


def infer_tf_label_core_v1_naive(ds: List[Dict[str, Any]]) -> str:
    """Exact reproduction of `core_v1`'s naive 10th-percentile diff heuristic (for diagnostics only)."""
    if len(ds) < 3:
        return "60m"
    diffs = sorted(
        int(ds[i]["time"]) - int(ds[i - 1]["time"])
        for i in range(1, min(len(ds), 80))
        if int(ds[i]["time"]) > int(ds[i - 1]["time"])
    )
    if not diffs:
        return "60m"
    sec = diffs[max(0, len(diffs) // 10)]
    matched = _match_bucket(sec)
    if matched is not None:
        return matched
    return f"{max(1, sec // 60)}m"


def infer_tf_label(ds: List[Dict[str, Any]]) -> str:
    """Infer standard timeframe label accurately across synthetic, uniform, and equal-trading-minute
    session bars (permanently resolving `core_v1`'s `'585m' != '240m'` defect).

    Resolution order:
      1. Explicit `tf_label` / `timeframe` bar metadata.
      2. Explicit `bar_minutes` trading-minute metadata (p75 ignores session-end remainder bars).
      3. Explicit `bar_span_sec` or `(close_ts - open_ts)` active trading span (stripping breaks on
         session bars, or direct span on synthetic/uniform bars).
      4. Timestamp-only fallback: raw p10 if `<= 14400s` and standard-bucket matched; otherwise
         strip non-trading session breaks (lunch/afternoon/overnight/weekend) and match p75 active span.
    """
    if not ds:
        return "60m"

    sample = ds[: min(len(ds), 200)]

    # Priority 1: Explicit tf_label / timeframe metadata
    explicit_labels = [
        str(b.get("tf_label") or b.get("timeframe") or "").strip()
        for b in sample[:20]
        if b.get("tf_label") or b.get("timeframe")
    ]
    if explicit_labels:
        first_lbl = explicit_labels[0]
        if first_lbl in TF_SECONDS or (first_lbl.endswith("m") and first_lbl[:-1].isdigit()):
            return first_lbl

    # Priority 2: Explicit bar_minutes (trading minutes per bar from session_bars or 1m aggregator)
    bar_mins = sorted(
        int(b["bar_minutes"])
        for b in sample
        if b.get("bar_minutes") is not None and int(b["bar_minutes"]) > 0
    )
    if bar_mins:
        p75_min = bar_mins[min(len(bar_mins) - 1, int(0.75 * len(bar_mins)))]
        matched = _match_bucket(p75_min * 60)
        if matched is not None:
            return matched
        return f"{max(1, p75_min)}m"

    # Priority 3: Explicit bar_span_sec or (close_ts - open_ts)
    night_close_min = _infer_night_close_min_from_opens(sample)
    raw_spans: List[int] = []
    active_spans: List[int] = []
    for b in sample:
        if b.get("bar_span_sec") is not None and int(b["bar_span_sec"]) > 0:
            raw_spans.append(int(b["bar_span_sec"]))
        elif b.get("close_ts") is not None and (b.get("open_ts") is not None or b.get("time") is not None):
            ot = int(b.get("open_ts", b["time"]))
            ct = int(b["close_ts"])
            if ct > ot:
                raw_spans.append(ct - ot)
                act = _active_trading_seconds_cn_futures(ot, ct, night_close_min=night_close_min)
                if act > 0:
                    active_spans.append(act)
    if raw_spans:
        raw_spans.sort()
        p75_raw = raw_spans[min(len(raw_spans) - 1, int(0.75 * len(raw_spans)))]
        # If raw spans cleanly match a <= 240m standard bucket (e.g. uniform/synthetic), use directly
        if p75_raw <= 14400:
            m_raw = _match_bucket(p75_raw)
            if m_raw is not None:
                return m_raw
        # Otherwise (e.g. session bar spanning overnight break 21:00->11:15 = 51300s raw, 14400s active)
        if active_spans:
            active_spans.sort()
            p75_act = active_spans[min(len(active_spans) - 1, int(0.75 * len(active_spans)))]
            m_act = _match_bucket(p75_act)
            if m_act is not None:
                return m_act
        m_raw_any = _match_bucket(p75_raw)
        if m_raw_any is not None:
            return m_raw_any

    if len(sample) < 3:
        return "60m"

    # Priority 4: Timestamp-only fallback (no metadata, only `time`)
    diffs: List[int] = []
    active_diffs: List[int] = []
    for i in range(1, len(sample)):
        t0 = int(sample[i - 1]["time"])
        t1 = int(sample[i]["time"])
        if t1 <= t0:
            continue
        diffs.append(t1 - t0)
        act = _active_trading_seconds_cn_futures(t0, t1, night_close_min=night_close_min)
        if act > 0:
            active_diffs.append(act)

    if not diffs:
        return "60m"

    diffs.sort()
    sec_p10 = diffs[max(0, len(diffs) // 10)]

    # Standard intraday/synthetic bars (including synthetic overnight 240m with 14400s intraday diffs)
    if sec_p10 <= 14400:
        m_p10 = _match_bucket(sec_p10)
        if m_p10 is not None:
            return m_p10

    # Equal-trading-minute session bars where every open-to-open diff crosses a break (e.g. 585m=35100s on 240m!)
    # Distinguish genuine daily bars (all opens at same wall time 00:00 or >=86400s) from intraday session bars
    mod_minutes = {(int(b["time"]) % 86400) // 60 for b in sample}
    has_intraday_session_opens = len(mod_minutes) >= 2 and any(
        (9 * 60 <= m <= 15 * 60) or (m >= 21 * 60) or (m <= 3 * 60) for m in mod_minutes
    )
    if has_intraday_session_opens and active_diffs:
        active_diffs.sort()
        sec_act_p75 = active_diffs[min(len(active_diffs) - 1, int(0.75 * len(active_diffs)))]
        m_act = _match_bucket(sec_act_p75)
        if m_act is not None:
            return m_act

    m_fallback = _match_bucket(sec_p10)
    if m_fallback is not None:
        return m_fallback
    return f"{max(1, sec_p10 // 60)}m"


def infer_tf_seconds(ds: List[Dict[str, Any]], tf_label: Optional[str] = None) -> int:
    label = tf_label or infer_tf_label(ds)
    if label in TF_SECONDS:
        return TF_SECONDS[label]
    if label.endswith("m") and label[:-1].isdigit():
        return int(label[:-1]) * 60
    if label.endswith("d") and label[:-1].isdigit():
        return int(label[:-1]) * 86400
    return 3600


def bar_close_ts(bar_or_open_ts: Union[int, Dict[str, Any]], tf: Union[str, int, None] = None) -> int:
    """Compute or retrieve exact bar close timestamp.

    When passed a bar dict carrying explicit `close_ts`, returns `int(bar['close_ts'])` directly
    so equal-trading-minute session bars never lose their true closing time.
    """
    if isinstance(bar_or_open_ts, dict):
        if bar_or_open_ts.get("close_ts") is not None:
            return int(bar_or_open_ts["close_ts"])
        open_ts = int(bar_or_open_ts.get("open_ts", bar_or_open_ts["time"]))
        tf_val = tf if tf is not None else (bar_or_open_ts.get("tf_label") or "60m")
        tf_sec = tf_val if isinstance(tf_val, int) else TF_SECONDS.get(str(tf_val), 3600)
        return open_ts + int(tf_sec)
    tf_sec = tf if isinstance(tf, int) else TF_SECONDS.get(str(tf or "60m"), 3600)
    return int(bar_or_open_ts) + int(tf_sec)


def bar_available_ts(bar: Dict[str, Any], tf: Union[str, int, None] = None) -> int:
    """Return causal publication timestamp `available_ts >= close_ts` (ADV-01C-RT-01)."""
    c_ts = bar_close_ts(bar, tf)
    avail = bar.get("available_ts")
    if avail is None:
        return c_ts
    return max(c_ts, int(avail))


def build_macro_to_micro_map(
    ds_macro: List[Dict[str, Any]],
    ds_micro: List[Dict[str, Any]],
    macro_tf: Optional[str] = None,
    *,
    enable_live_tail: bool = False,
    micro_tf: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Dict[int, List[int]], Dict[int, int]]:
    """Build strictly causal macro-to-micro mapping honoring BOTH:
      1. `macro_close_ts(T_closed) <= micro_open_ts(idx_m) < micro_close_ts(idx_m)` and
         `exec_macro[T_closed + 1]["time"] <= micro_open_ts(idx_m)` (no unclosed macro peek), AND
      2. `macro_available_ts(T_closed) <= micro_close_ts(idx_m)` (ADV-01C-RT-01 late-publication gate).

    Micro bar `idx_m` placed in `map_macro_to_micro[T_closed + 1]` sees macro bar `T_closed`
    (`T_closed_of_micro[idx_m] == T_closed`). If `T_closed` was closed-but-late-published
    (`available_ts > micro_close_ts`), `idx_m` steps back to the latest earlier macro bar whose
    `close_ts <= micro_open_ts` AND `available_ts <= micro_close_ts`.
    """
    n_macro = len(ds_macro)
    n_micro = len(ds_micro)
    resolved_macro_tf = macro_tf or infer_tf_label(ds_macro)
    resolved_micro_tf = micro_tf or infer_tf_label(ds_micro)
    macro_dur = TF_SECONDS.get(resolved_macro_tf, 3600)

    if n_macro > 0:
        last_macro_close = bar_close_ts(ds_macro[-1], resolved_macro_tf)
    else:
        last_macro_close = 0

    has_live_tail = (
        enable_live_tail
        and n_macro > 0
        and n_micro > 0
        and int(ds_micro[-1]["time"]) >= last_macro_close
    )

    if has_live_tail:
        sentinel_bar = dict(ds_macro[-1])
        sentinel_bar["time"] = last_macro_close
        sentinel_bar["open_ts"] = last_macro_close
        sentinel_bar["close_ts"] = last_macro_close + macro_dur
        sentinel_bar["available_ts"] = last_macro_close + macro_dur
        exec_macro = list(ds_macro) + [sentinel_bar]
    else:
        exec_macro = ds_macro

    n_exec = len(exec_macro)
    map_macro_to_micro: Dict[int, List[int]] = {i: [] for i in range(n_exec)}
    T_closed_of_micro: Dict[int, int] = {}

    if n_exec == 0 or n_micro == 0:
        return exec_macro, map_macro_to_micro, T_closed_of_micro

    macro_open = [int(b["time"]) for b in exec_macro]
    macro_close = [bar_close_ts(b, resolved_macro_tf) for b in exec_macro]
    macro_avail = [bar_available_ts(b, resolved_macro_tf) for b in exec_macro]

    idx_M = 0
    for idx_m in range(n_micro):
        tm_open = int(ds_micro[idx_m]["time"])
        tm_close = bar_close_ts(ds_micro[idx_m], resolved_micro_tf)
        while idx_M + 1 < n_exec and macro_open[idx_M + 1] <= tm_open:
            idx_M += 1
        if macro_open[idx_M] > tm_open:
            continue

        # Candidate closed macro bar is idx_M - 1; enforce BOTH close_ts <= tm_open (and <= tm_close)
        # AND available_ts <= tm_close (ADV-01C-RT-01).
        t_cand = idx_M - 1
        while t_cand >= 0:
            if (
                macro_close[t_cand] <= tm_open
                and macro_close[t_cand] <= tm_close
                and macro_avail[t_cand] <= tm_close
            ):
                break
            t_cand -= 1

        bucket_idx = t_cand + 1
        map_macro_to_micro[bucket_idx].append(idx_m)
        T_closed_of_micro[idx_m] = t_cand

    return exec_macro, map_macro_to_micro, T_closed_of_micro


def shift_trades_to_bar_close(trades: List[Dict[str, Any]], micro_tf: str) -> List[Dict[str, Any]]:
    """Return a copy of trades where `entry_ts`, `exit_ts`, `breakeven_ts` are shifted from bar open
    to bar close, preserving explicit `*_close_ts` if already populated.
    """
    tf_sec = TF_SECONDS.get(micro_tf, 3600)
    out: List[Dict[str, Any]] = []
    for t in trades:
        e_open = int(t["entry_ts"])
        x_open = int(t["exit_ts"])
        be_open = t.get("breakeven_ts")
        e_close = t.get("entry_close_ts")
        if e_close is None:
            e_close = e_open + tf_sec
        x_close = t.get("exit_close_ts")
        if x_close is None:
            x_close = x_open + tf_sec
        be_close = t.get("breakeven_close_ts")
        if be_close is None and be_open is not None:
            be_close = int(be_open) + tf_sec
        out.append({
            **t,
            "entry_open_ts": e_open,
            "exit_open_ts": x_open,
            "breakeven_open_ts": int(be_open) if be_open is not None else None,
            "entry_ts": int(e_close),
            "exit_ts": int(x_close),
            "breakeven_ts": int(be_close) if be_close is not None else None,
            "entry_close_ts": int(e_close),
            "exit_close_ts": int(x_close),
            "breakeven_close_ts": int(be_close) if be_close is not None else None,
        })
    return out
