"""Timeline, timeframe inference, bar close timestamp conversion, and macro-to-micro causal mapping.

Strictly obeys CORE_V1_SPEC.md:
- All bar timestamps from data_adapter are bar OPEN timestamps (Shanghai wall-clock epoch seconds).
- A bar of timeframe `tf` closes at `open_time + TF_SECONDS[tf]`.
- Time sorting across mixed timeframes must sort by `close_ts = open_ts + tf_sec`.
- Timeframe inference uses the 10th percentile of positive time differences (`dt > 0`) mapped to
  standard timeframe buckets so 240m bars across session gaps are never misclassified as 480m.
- Macro-to-micro alignment ensures a micro bar at `idx_m` only ever sees a macro bar `T` that has
  already completed (`macro_close_ts <= micro_close_ts` and `ds_macro[T+1]["time"] <= ds_micro[idx_m]["time"]`).
"""
from __future__ import annotations

import datetime as dt
from typing import Any

SHANGHAI_TZ = dt.timezone(dt.timedelta(hours=8))

TF_SECONDS: dict[str, int] = {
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

STANDARD_TF_BUCKETS: list[tuple[int, str]] = [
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

LIVE_5_FRACTAL_PAIRS: list[tuple[str, str]] = [
    ("240m", "60m"),
    ("120m", "60m"),
    ("120m", "30m"),
    ("60m", "15m"),
    ("120m", "10m"),
]

QUALITY_PRIO: dict[str, int] = {
    "240m->60m": 0,
    "120m->60m": 1,
    "1d->60m": 2,
    "120m->30m": 3,
    "60m->15m": 4,
    "120m->10m": 5,
    "60m->10m": 6,
}


def infer_tf_label(ds: list[dict[str, Any]]) -> str:
    """Infer standard timeframe label from bar series using the 10th percentile of positive dt.

    Commodity futures 240m bars have 14400s intra-day spacing and >=28800s overnight spacing;
    taking `diffs[len(diffs) // 10]` captures the true bar duration instead of the overnight gap.
    """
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
    best_sec, best_label = min(STANDARD_TF_BUCKETS, key=lambda b: abs(sec - b[0]))
    if abs(sec - best_sec) <= best_sec * 0.25:
        return best_label
    return f"{max(1, sec // 60)}m"


def infer_tf_seconds(ds: list[dict[str, Any]], tf_label: str | None = None) -> int:
    """Return timeframe duration in seconds."""
    label = tf_label or infer_tf_label(ds)
    if label in TF_SECONDS:
        return TF_SECONDS[label]
    if label.endswith("m") and label[:-1].isdigit():
        return int(label[:-1]) * 60
    if label.endswith("d") and label[:-1].isdigit():
        return int(label[:-1]) * 86400
    return 3600


def bar_close_ts(bar_open_ts: int, tf: str | int) -> int:
    """Compute bar close timestamp (`open_time + tf_sec`)."""
    tf_sec = tf if isinstance(tf, int) else TF_SECONDS.get(tf, 3600)
    return int(bar_open_ts) + int(tf_sec)


def epoch_shanghai_wall_clock(iso_text: str) -> int:
    """Convert an ISO-8601 timestamp (or YYYY-MM-DD) into Shanghai wall-clock epoch seconds
    matching `research-ui/data_adapter.py`'s `bar['time']` encoding.
    """
    text = str(iso_text).strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        text = f"{text}T23:59:59+08:00"
    parsed = dt.datetime.fromisoformat(text)
    if parsed.tzinfo is not None:
        parsed_sh = parsed.astimezone(SHANGHAI_TZ)
        naive = parsed_sh.replace(tzinfo=None)
    else:
        naive = parsed
    return int(naive.replace(tzinfo=dt.timezone.utc).timestamp())


def format_wall_clock_iso(wall_clock_ts: int) -> str:
    """Format a Shanghai wall-clock epoch integer back into ISO-8601 `+08:00` string."""
    d_utc = dt.datetime.fromtimestamp(int(wall_clock_ts), tz=dt.timezone.utc)
    return d_utc.strftime("%Y-%m-%dT%H:%M:%S+08:00")


def build_macro_to_micro_map(
    ds_macro: list[dict[str, Any]],
    ds_micro: list[dict[str, Any]],
    macro_tf: str | None = None,
    *,
    enable_live_tail: bool = False,
) -> tuple[list[dict[str, Any]], dict[int, list[int]], dict[int, int]]:
    """Build causal macro-to-micro mapping.

    In `generate_d3_minimal_combo_signals`, macro bar `T` (which is already closed when macro bar
    `T + 1` opens) gates micro bars inside `map_macro_to_micro[T + 1]`.
    Thus micro bar `idx_m` in `map_macro_to_micro[T + 1]` only ever sees closed macro bar `T_closed = T`.

    Returns:
      - `exec_macro`: `ds_macro` (or `ds_macro + [sentinel_bar]` when `enable_live_tail=True` and live
        micro bars exist after the last macro bar closed).
      - `map_macro_to_micro`: dict mapping macro index `T_next` -> list of micro bar indices `idx_m`
        whose open time satisfies `exec_macro[T_next]["time"] <= ds_micro[idx_m]["time"] < exec_macro[T_next+1]["time"]`.
      - `T_closed_of_micro`: dict mapping `idx_m` -> `T_closed = T_next - 1` (the index of the latest
        completed macro bar available to `idx_m`).
    """
    n_macro = len(ds_macro)
    n_micro = len(ds_micro)
    resolved_macro_tf = macro_tf or infer_tf_label(ds_macro)
    macro_dur = TF_SECONDS.get(resolved_macro_tf, 3600)

    has_live_tail = (
        enable_live_tail
        and n_macro > 0
        and n_micro > 0
        and int(ds_micro[-1]["time"]) >= int(ds_macro[-1]["time"]) + macro_dur
    )

    if has_live_tail:
        sentinel_bar = dict(ds_macro[-1])
        sentinel_bar["time"] = int(ds_macro[-1]["time"]) + macro_dur
        exec_macro = list(ds_macro) + [sentinel_bar]
    else:
        exec_macro = ds_macro

    n_exec = len(exec_macro)
    map_macro_to_micro: dict[int, list[int]] = {i: [] for i in range(n_exec)}
    T_closed_of_micro: dict[int, int] = {}

    if n_exec == 0 or n_micro == 0:
        return exec_macro, map_macro_to_micro, T_closed_of_micro

    idx_M = 0
    for idx_m in range(n_micro):
        tm = int(ds_micro[idx_m]["time"])
        while idx_M + 1 < n_exec and int(exec_macro[idx_M + 1]["time"]) <= tm:
            idx_M += 1
        if int(exec_macro[idx_M]["time"]) <= tm:
            map_macro_to_micro[idx_M].append(idx_m)
            T_closed_of_micro[idx_m] = idx_M - 1

    return exec_macro, map_macro_to_micro, T_closed_of_micro


def shift_trades_to_bar_close(trades: list[dict[str, Any]], micro_tf: str) -> list[dict[str, Any]]:
    """Return a copy of trades where `entry_ts`, `exit_ts`, `breakeven_ts` are shifted from bar open
    to bar close (`open_ts + tf_sec`), and `entry_close_ts`, `exit_close_ts`, `breakeven_close_ts`
    are explicitly populated.
    """
    tf_sec = TF_SECONDS.get(micro_tf, 3600)
    out: list[dict[str, Any]] = []
    for t in trades:
        e_open = int(t["entry_ts"])
        x_open = int(t["exit_ts"])
        be_open = t.get("breakeven_ts")
        e_close = t.get("entry_close_ts") or (e_open + tf_sec)
        x_close = t.get("exit_close_ts") or (x_open + tf_sec)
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
