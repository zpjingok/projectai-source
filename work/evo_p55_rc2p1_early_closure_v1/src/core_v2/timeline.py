"""Timeline, explicit bar metadata (`ADV-02A-RT-03`), equal-trading-minute `240m` inference fix,
and causal parent-child alignment with late-publish fallback (`ADV-01C-RT-01`).

Pure Python 3.9.6 standard library ONLY.
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Dict, List, Optional, Tuple


SHANGHAI_TZ = dt.timezone(dt.timedelta(hours=8))

TF_MINUTES: Dict[str, int] = {
    "1m": 1,
    "3m": 3,
    "5m": 5,
    "10m": 10,
    "15m": 15,
    "30m": 30,
    "60m": 60,
    "120m": 120,
    "240m": 240,
    "1d": 1440,
    "2d": 2880,
    "4d": 5760,
    "5d": 7200,
    "8d": 11520,
    "20d": 28800,
    "1w": 10080,
}

TF_SECONDS: Dict[str, int] = {k: v * 60 for k, v in TF_MINUTES.items()}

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


def minutes_to_tf_label(bar_minutes: int) -> str:
    mins = int(bar_minutes)
    if mins <= 0:
        raise ValueError("bar_minutes must be positive, got %d" % mins)
    for label, m in TF_MINUTES.items():
        if m == mins:
            return label
    return "%dm" % mins


def tf_label_to_minutes(tf_label: str) -> int:
    s = str(tf_label).strip()
    if s in TF_MINUTES:
        return TF_MINUTES[s]
    if s.endswith("m") and s[:-1].isdigit():
        return int(s[:-1])
    if s.endswith("d") and s[:-1].isdigit():
        return int(s[:-1]) * 1440
    raise ValueError("Unsupported timeframe label: " + s)


def bar_close_ts(bar_open_ts: int, tf: Any) -> int:
    """Compute bar close timestamp (`open_ts + tf_sec`)."""
    if isinstance(tf, int):
        tf_sec = int(tf)
    else:
        tf_sec = TF_SECONDS.get(str(tf), 3600)
    return int(bar_open_ts) + tf_sec


def epoch_shanghai_wall_clock(iso_text: str) -> int:
    """Convert ISO-8601 timestamp (or YYYY-MM-DD) into Shanghai wall-clock epoch seconds."""
    text = str(iso_text).strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        text = text + "T23:59:59+08:00"
    parsed = dt.datetime.fromisoformat(text)
    if parsed.tzinfo is not None:
        parsed_sh = parsed.astimezone(SHANGHAI_TZ)
        naive = parsed_sh.replace(tzinfo=None)
    else:
        naive = parsed
    return int(naive.replace(tzinfo=dt.timezone.utc).timestamp())


def format_wall_clock_iso(wall_clock_ts: int) -> str:
    """Format Shanghai wall-clock epoch integer into ISO-8601 `+08:00` string."""
    d_utc = dt.datetime.fromtimestamp(int(wall_clock_ts), tz=dt.timezone.utc)
    return d_utc.strftime("%Y-%m-%dT%H:%M:%S+08:00")


def normalize_bar_metadata(
    bar: Dict[str, Any],
    *,
    bar_minutes: Optional[int] = None,
    tf_label: Optional[str] = None,
) -> Dict[str, Any]:
    """Attach explicit `open_ts`, `close_ts`, `available_ts`, `bar_minutes`, `tf_label`
    metadata onto a bar dictionary (`ADV-02A-RT-03`).
    """
    out = dict(bar)
    resolved_mins: Optional[int] = None
    if bar_minutes is not None:
        resolved_mins = int(bar_minutes)
    elif out.get("bar_minutes") is not None:
        resolved_mins = int(out["bar_minutes"])
    elif tf_label is not None:
        resolved_mins = tf_label_to_minutes(tf_label)
    elif out.get("tf_label"):
        resolved_mins = tf_label_to_minutes(str(out["tf_label"]))

    open_ts_val = out.get("open_ts")
    if open_ts_val is None:
        open_ts_val = out.get("time")
    if open_ts_val is None:
        raise ValueError("Bar missing required open_ts/time timestamp")
    open_ts_int = int(open_ts_val)

    close_ts_val = out.get("close_ts")
    if close_ts_val is not None:
        close_ts_int = int(close_ts_val)
    elif resolved_mins is not None:
        close_ts_int = open_ts_int + resolved_mins * 60
    else:
        raise ValueError("Bar missing both close_ts and bar_minutes/tf_label metadata")

    if close_ts_int <= open_ts_int:
        raise ValueError("Bar close_ts (%d) must be strictly > open_ts (%d)" % (close_ts_int, open_ts_int))

    if resolved_mins is None:
        span_min = max(1, (close_ts_int - open_ts_int) // 60)
        resolved_mins = span_min

    avail_val = out.get("available_ts")
    avail_int = int(avail_val) if avail_val is not None else close_ts_int
    if avail_int < close_ts_int:
        raise ValueError("Bar available_ts (%d) cannot precede close_ts (%d)" % (avail_int, close_ts_int))

    resolved_label = minutes_to_tf_label(resolved_mins)
    out["time"] = open_ts_int
    out["open_ts"] = open_ts_int
    out["close_ts"] = close_ts_int
    out["available_ts"] = avail_int
    out["bar_minutes"] = resolved_mins
    out["tf_label"] = resolved_label
    if not out.get("source_time"):
        out["source_time"] = format_wall_clock_iso(open_ts_int)
    if "is_complete" not in out:
        out["is_complete"] = True
    return out


def diagnose_core_v1_wallclock_p10_label(ds: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Pure mathematical diagnostic reproducing `core_v1`'s wall-clock p10 heuristic WITHOUT importing `core_v1`.

    Demonstrates why equal-trading-minute China futures `240m` bars (spanning lunch & inter-session breaks)
    yield wall-clock p10 `dt = 35100s` (`585m`), triggering `core_v1`'s `'585m' != '240m'` failure.
    """
    if len(ds) < 3:
        return {"p10_sec": 3600, "p10_minutes": 60, "v1_heuristic_label": "60m", "sample_diffs": 0}
    diffs = sorted(
        int(ds[i]["time"]) - int(ds[i - 1]["time"])
        for i in range(1, min(len(ds), 80))
        if int(ds[i]["time"]) > int(ds[i - 1]["time"])
    )
    if not diffs:
        return {"p10_sec": 3600, "p10_minutes": 60, "v1_heuristic_label": "60m", "sample_diffs": 0}
    sec = diffs[max(0, len(diffs) // 10)]
    best_sec, best_label = min(STANDARD_TF_BUCKETS, key=lambda b: abs(sec - b[0]))
    if abs(sec - best_sec) <= best_sec * 0.25:
        v1_label = best_label
    else:
        v1_label = "%dm" % max(1, sec // 60)
    return {
        "p10_sec": sec,
        "p10_minutes": sec // 60,
        "min_sec": diffs[0],
        "median_sec": diffs[len(diffs) // 2],
        "v1_heuristic_label": v1_label,
        "sample_diffs": len(diffs),
    }


def _estimate_china_futures_trading_minutes(open_ts: int, close_ts: int) -> int:
    """Estimate active China commodity futures trading minutes inside `[open_ts, close_ts)`
    for fallback inference when explicit `bar_minutes` metadata is stripped.

    Standard commodity windows (Shanghai wall clock):
      - Day: 09:00-10:15 (75m), 10:30-11:30 (60m), 13:30-15:00 (90m) [total 225m]
      - Night: 21:00-23:00 (120m) [base commodity session; extended metals/crude up to 01:00/02:30]
    """
    if close_ts <= open_ts:
        return 0
    wall_min = (close_ts - open_ts) // 60
    if wall_min <= 120:
        return int(wall_min)

    # Walk day-by-day over standard China commodity trading windows (fast, max ~5 days per bar)
    start_dt = dt.datetime.fromtimestamp(open_ts, tz=dt.timezone.utc)
    end_dt = dt.datetime.fromtimestamp(close_ts, tz=dt.timezone.utc)
    cur_date = start_dt.date() - dt.timedelta(days=1)
    end_date = end_dt.date() + dt.timedelta(days=1)
    total_sec = 0
    windows = (
        (9 * 60, 10 * 60 + 15),
        (10 * 60 + 30, 11 * 60 + 30),
        (13 * 60 + 30, 15 * 60),
        (21 * 60, 23 * 60),
    )
    day_step = dt.timedelta(days=1)
    d = cur_date
    while d <= end_date:
        if d.weekday() < 5:
            day_base = int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())
            for w_start_m, w_end_m in windows:
                ws = day_base + w_start_m * 60
                we = day_base + w_end_m * 60
                lo = max(open_ts, ws)
                hi = min(close_ts, we)
                if hi > lo:
                    total_sec += hi - lo
        d += day_step
    return total_sec // 60


def infer_tf_label(ds: List[Dict[str, Any]]) -> str:
    """Infer standard timeframe label for bar series `ds`.

    Fixes `core_v1`'s `'585m'` equal-trading-minute `240m` bug:
      1. First trusts explicit `bar_minutes` / `tf_label` metadata (`ADV-02A-RT-03`) when present.
      2. If explicit metadata is absent, inspects `(open_ts, close_ts)` durations AND trading-minute
         durations so equal-trading-minute `240m` session bars (wall-clock p10 = `585m`) map cleanly
         to `"240m"`.
      3. Falls back to standard 10th-percentile positive `dt` bucket matching for pure wall-clock bars.
    """
    if not ds:
        return "60m"

    # Priority 1: Explicit bar_minutes or tf_label metadata (ADV-02A-RT-03)
    # Use 90th percentile of explicit bar_minutes so shorter end-of-day session remainder bars
    # (e.g. 105m/135m remainder in a 240m session_bars series) never override the nominal 240m timeframe.
    explicit_mins: List[int] = []
    for b in ds[:80]:
        if b.get("bar_minutes") is not None:
            explicit_mins.append(int(b["bar_minutes"]))
        elif b.get("tf_label"):
            explicit_mins.append(tf_label_to_minutes(str(b["tf_label"])))
    if explicit_mins:
        explicit_mins.sort()
        p90_m = explicit_mins[int(0.90 * (len(explicit_mins) - 1))]
        best_sec, best_label = min(STANDARD_TF_BUCKETS, key=lambda b: abs(p90_m * 60 - b[0]))
        if abs(p90_m * 60 - best_sec) <= best_sec * 0.15:
            return best_label
        return minutes_to_tf_label(p90_m)

    if len(ds) < 3:
        return "60m"

    # Priority 2: Explicit (open_ts, close_ts) span with trading-minute awareness
    span_trading_mins: List[int] = []
    span_wall_secs: List[int] = []
    for b in ds[:80]:
        if b.get("close_ts") is not None and (b.get("open_ts") is not None or b.get("time") is not None):
            ot = int(b.get("open_ts", b.get("time")))
            ct = int(b["close_ts"])
            if ct > ot:
                span_wall_secs.append(ct - ot)
                tm = _estimate_china_futures_trading_minutes(ot, ct)
                if tm > 0:
                    span_trading_mins.append(tm)

    if span_trading_mins:
        span_trading_mins.sort()
        med_tm = span_trading_mins[len(span_trading_mins) // 2]
        best_sec, best_label = min(STANDARD_TF_BUCKETS, key=lambda b: abs(med_tm * 60 - b[0]))
        if abs(med_tm * 60 - best_sec) <= best_sec * 0.20:
            return best_label

    # Priority 3: Standard positive open-to-open diffs
    diffs = sorted(
        int(ds[i]["time"]) - int(ds[i - 1]["time"])
        for i in range(1, min(len(ds), 80))
        if int(ds[i]["time"]) > int(ds[i - 1]["time"])
    )
    if not diffs:
        return "60m"
    sec = diffs[max(0, len(diffs) // 10)]
    best_sec, best_label = min(STANDARD_TF_BUCKETS, key=lambda b: abs(sec - b[0]))
    if abs(sec - best_sec) <= best_sec * 0.25:
        return best_label

    # Fallback: check session trading minutes between consecutive bar open timestamps
    step_tms: List[int] = []
    for i in range(1, min(len(ds), 80)):
        ot0 = int(ds[i - 1]["time"])
        ot1 = int(ds[i]["time"])
        if ot1 > ot0:
            tm = _estimate_china_futures_trading_minutes(ot0, ot1)
            if tm > 0:
                step_tms.append(tm)
    if step_tms:
        step_tms.sort()
        p25_tm = step_tms[len(step_tms) // 4]
        best_sec2, best_label2 = min(STANDARD_TF_BUCKETS, key=lambda b: abs(p25_tm * 60 - b[0]))
        if abs(p25_tm * 60 - best_sec2) <= best_sec2 * 0.20:
            return best_label2

    return "%dm" % max(1, sec // 60)


def infer_tf_seconds(ds: List[Dict[str, Any]], tf_label: Optional[str] = None) -> int:
    label = tf_label or infer_tf_label(ds)
    return tf_label_to_minutes(label) * 60


def _bar_open(bar: Dict[str, Any]) -> int:
    return int(bar.get("open_ts", bar["time"]))


def _bar_close(bar: Dict[str, Any], default_sec: int) -> int:
    if bar.get("close_ts") is not None:
        return int(bar["close_ts"])
    if bar.get("bar_minutes") is not None:
        return _bar_open(bar) + int(bar["bar_minutes"]) * 60
    return _bar_open(bar) + default_sec


def _bar_available(bar: Dict[str, Any], default_sec: int) -> int:
    c_ts = _bar_close(bar, default_sec)
    if bar.get("available_ts") is not None:
        av = int(bar["available_ts"])
        if av < c_ts:
            raise ValueError("Causal violation: bar available_ts (%d) < close_ts (%d)" % (av, c_ts))
        return av
    return c_ts


def resolve_causal_parent_bar(
    ds_macro: List[Dict[str, Any]],
    micro_close_ts: int,
    macro_tf: Optional[str] = None,
) -> Dict[str, Any]:
    """Direct `ADV-01C-RT-01` causal parent resolution:
    Returns the latest macro bar index `T` satisfying BOTH:
      1. `parent_close_ts <= micro_close_ts`
      2. `parent_available_ts <= micro_close_ts`
    Also reports whether a closed-but-late-published parent (`parent_close_ts <= micro_close_ts < parent_available_ts`)
    or unclosed parent was intercepted.
    """
    resolved_tf = macro_tf or infer_tf_label(ds_macro)
    default_sec = TF_SECONDS.get(resolved_tf, 14400)
    chosen_idx: Optional[int] = None
    late_published_intercepted = False
    unclosed_intercepted = False
    intercepted_late_idx: Optional[int] = None

    for idx, bar in enumerate(ds_macro):
        c_ts = _bar_close(bar, default_sec)
        a_ts = _bar_available(bar, default_sec)
        o_ts = _bar_open(bar)
        if c_ts <= micro_close_ts:
            if a_ts <= micro_close_ts:
                chosen_idx = idx
            else:
                late_published_intercepted = True
                intercepted_late_idx = idx
        else:
            if o_ts < micro_close_ts:
                unclosed_intercepted = True
            break

    return {
        "parent_idx": chosen_idx,
        "parent_close_ts": _bar_close(ds_macro[chosen_idx], default_sec) if chosen_idx is not None else None,
        "parent_available_ts": _bar_available(ds_macro[chosen_idx], default_sec) if chosen_idx is not None else None,
        "late_published_intercepted": late_published_intercepted,
        "intercepted_late_idx": intercepted_late_idx,
        "unclosed_intercepted": unclosed_intercepted,
    }


def build_macro_to_micro_map(
    ds_macro: List[Dict[str, Any]],
    ds_micro: List[Dict[str, Any]],
    macro_tf: Optional[str] = None,
    *,
    micro_tf: Optional[str] = None,
    enable_live_tail: bool = False,
) -> Tuple[List[Dict[str, Any]], Dict[int, List[int]], Dict[int, int]]:
    """Build strictly causal macro-to-micro mapping enforcing `ADV-01C-RT-01`.

    For every micro bar `idx_m` assigned to `map_macro_to_micro[T_next]` with `T_closed = T_closed_of_micro[idx_m]`:
      - When `T_closed >= 0`, BOTH invariants hold strictly:
          `parent_close_ts(T_closed) <= micro_close_ts(idx_m)`
          AND `parent_available_ts(T_closed) <= micro_close_ts(idx_m)`.
      - If the nominal prior macro bar `idx_M - 1` is unclosed or late-published
        (`available_ts > micro_close_ts` or `close_ts > micro_close_ts`), `core_v2` deterministically
        falls back to the latest earlier macro bar `T' < idx_M - 1` satisfying both inequalities
        (and maps `idx_m` under `T' + 1`, updating `T_closed_of_micro[idx_m] = T'`).
    """
    n_macro = len(ds_macro)
    n_micro = len(ds_micro)
    resolved_macro_tf = macro_tf or infer_tf_label(ds_macro)
    resolved_micro_tf = micro_tf or infer_tf_label(ds_micro)
    macro_dur = TF_SECONDS.get(resolved_macro_tf, 14400)
    micro_dur = TF_SECONDS.get(resolved_micro_tf, 3600)

    if n_macro == 0 or n_micro == 0:
        return list(ds_macro), {}, {}

    last_macro_close = _bar_close(ds_macro[-1], macro_dur)
    last_macro_open = _bar_open(ds_macro[-1])
    last_micro_open = _bar_open(ds_micro[-1])

    has_live_tail = (
        enable_live_tail
        and last_micro_open >= max(last_macro_close, last_macro_open + macro_dur)
    )

    if has_live_tail:
        sentinel_open = max(last_macro_close, last_macro_open + macro_dur)
        sentinel_bar = dict(ds_macro[-1])
        sentinel_bar["time"] = sentinel_open
        sentinel_bar["open_ts"] = sentinel_open
        sentinel_bar["close_ts"] = sentinel_open + macro_dur
        sentinel_bar["available_ts"] = sentinel_open + macro_dur
        exec_macro = list(ds_macro) + [sentinel_bar]
    else:
        exec_macro = list(ds_macro)

    n_exec = len(exec_macro)
    map_macro_to_micro: Dict[int, List[int]] = {i: [] for i in range(n_exec)}
    T_closed_of_micro: Dict[int, int] = {}

    macro_opens = [_bar_open(b) for b in exec_macro]
    macro_closes = [_bar_close(b, macro_dur) for b in exec_macro]
    macro_avails = [_bar_available(b, macro_dur) for b in exec_macro]

    idx_M = 0
    for idx_m in range(n_micro):
        tm_open = _bar_open(ds_micro[idx_m])
        tm_close = _bar_close(ds_micro[idx_m], micro_dur)
        while idx_M + 1 < n_exec and macro_opens[idx_M + 1] <= tm_open:
            idx_M += 1
        if macro_opens[idx_M] <= tm_open:
            cand_closed = idx_M - 1
            # ADV-01C-RT-01: enforce BOTH parent_close_ts <= micro_close_ts AND parent_available_ts <= micro_close_ts
            while cand_closed >= 0 and (
                macro_closes[cand_closed] > tm_close or macro_avails[cand_closed] > tm_close
            ):
                cand_closed -= 1
            if cand_closed >= 0:
                if not (macro_closes[cand_closed] <= tm_close and macro_avails[cand_closed] <= tm_close):
                    raise AssertionError("ADV-01C-RT-01 invariant failed")
                bucket_key = cand_closed + 1
                if bucket_key not in map_macro_to_micro:
                    map_macro_to_micro[bucket_key] = []
                map_macro_to_micro[bucket_key].append(idx_m)
                T_closed_of_micro[idx_m] = cand_closed
            else:
                map_macro_to_micro[0].append(idx_m)
                T_closed_of_micro[idx_m] = -1

    return exec_macro, map_macro_to_micro, T_closed_of_micro


def shift_trades_to_bar_close(trades: List[Dict[str, Any]], micro_tf: str) -> List[Dict[str, Any]]:
    """Shift trade timestamps to bar close (`open_ts + tf_sec` or explicit `entry_close_ts`)."""
    tf_sec = TF_SECONDS.get(micro_tf, 3600)
    out: List[Dict[str, Any]] = []
    for t in trades:
        e_open = int(t["entry_ts"])
        x_open = int(t["exit_ts"])
        be_open = t.get("breakeven_ts")
        e_close = t.get("entry_close_ts") if t.get("entry_close_ts") is not None else (e_open + tf_sec)
        x_close = t.get("exit_close_ts") if t.get("exit_close_ts") is not None else (x_open + tf_sec)
        be_close = t.get("breakeven_close_ts")
        if be_close is None and be_open is not None:
            be_close = int(be_open) + tf_sec
        rec = dict(t)
        rec["entry_open_ts"] = e_open
        rec["exit_open_ts"] = x_open
        rec["breakeven_open_ts"] = int(be_open) if be_open is not None else None
        rec["entry_ts"] = int(e_close)
        rec["exit_ts"] = int(x_close)
        rec["breakeven_ts"] = int(be_close) if be_close is not None else None
        rec["entry_close_ts"] = int(e_close)
        rec["exit_close_ts"] = int(x_close)
        rec["breakeven_close_ts"] = int(be_close) if be_close is not None else None
        out.append(rec)
    return out
