"""Causal per-bar features for the single trend / pullback / resume structure.

Every value at bar ``t`` depends only on completed, valid bars ``<= t``.  An
invalid row or a ``gap_before`` boundary restarts moving-average warmup, so no
window crosses a gap.  Price distances are normalized by ATR, which keeps the
features exact under the long/short price mirror ``p -> C - p``.
"""
from __future__ import annotations

import math
from typing import Any

from quality import gap_before_row, valid_row

MA_LADDER = (3, 5, 10, 20, 35, 50, 60, 120, 168)
SHORT_PAIRS = ((3, 5), (5, 10), (10, 20))
ATR_PERIOD = 14
STRAIGHT_WINDOW = 20
CROSS_MEMORY = 20
AGE_CAP = 500

FEATURE_NAMES = (
    "s_present",            # slow line of the pair: prior trend run, pullback run >=2, now recovering
    "s_pre_len",            # bars of trend-direction slope before the pullback
    "s_pullback_len",       # bars of counter/flat slope in the pullback
    "s_recovery_len",       # bars since the slow line resumed trend-direction slope
    "s_pullback_depth_atr", # how far the slow line retraced during the pullback, in ATR
    "cross_recent",         # fast line crossed the slow line in trend direction within CROSS_MEMORY
    "cross_bars_ago",
    "fast_beyond_slow",     # fast line currently on the trend side of the slow line
    "cross_minus_recovery", # cross bar - slow recovery start bar (negative: cross came first)
    "trend_count",          # longer MAs whose 3-bar change is with the trend
    "trend_order_ratio",    # share of adjacent trending longer MAs stacked in trend order
    "trend1_slope3_atr",    # 3-bar change of the first longer MA, in ATR
    "trend1_straightness",  # mean/std of its 1-bar changes over STRAIGHT_WINDOW (higher = straighter)
    "trend1_accel",         # recent 5-bar mean change minus the prior 5-bar mean, in ATR
    "trend1_age",           # bars since the first longer MA last had non-positive 3-bar change
    "slow_minus_trend1_atr",
    "close_minus_slow_atr",
)


def _sma_series(closes: list[float | None], resets: list[bool], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    run = 0
    total = 0.0
    window: list[float] = []
    for i, c in enumerate(closes):
        if c is None or resets[i]:
            run = 0; total = 0.0; window = []
            if c is None:
                continue
        window.append(c); total += c; run += 1
        if len(window) > period:
            total -= window.pop(0)
        if run >= period:
            out[i] = total / period
    return out


def prepare(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Direction-independent series: SMA ladder, ATR, validity."""
    n = len(rows)
    closes: list[float | None] = []
    resets: list[bool] = []
    for row in rows:
        ok = valid_row(row, research_context=True)
        closes.append(float(row["close"]) if ok else None)
        resets.append(gap_before_row(row) is True)
    ma = {p: _sma_series(closes, resets, p) for p in MA_LADDER}
    atr: list[float | None] = [None] * n
    trs: list[float] = []
    prev_close = None
    for i, row in enumerate(rows):
        if closes[i] is None or resets[i]:
            trs = []; prev_close = None
            if closes[i] is None:
                continue
        h, l = float(row["high"]), float(row["low"])
        tr = h - l if prev_close is None else max(h - l, abs(h - prev_close), abs(l - prev_close))
        trs.append(tr)
        if len(trs) > ATR_PERIOD:
            trs.pop(0)
        if len(trs) == ATR_PERIOD:
            atr[i] = sum(trs) / ATR_PERIOD
        prev_close = closes[i]
    return {"n": n, "close": closes, "ma": ma, "atr": atr, "time": [row.get("time") for row in rows]}


def _diff(series, i, lag, d):
    if i - lag < 0:
        return None
    a, b = series[i], series[i - lag]
    if a is None or b is None:
        return None
    return d * (a - b)


def compute(prep: dict[str, Any], direction: str, pair: tuple[int, int]) -> list[dict[str, float] | None]:
    """Feature dict per bar for one direction and short pair; None when unavailable."""
    d = 1.0 if direction == "long" else -1.0
    fast, slow = pair
    n = prep["n"]; ma = prep["ma"]; atr = prep["atr"]; close = prep["close"]
    ms, mf = ma[slow], ma[fast]
    longer = [p for p in MA_LADDER if p > slow]
    t1 = ma[longer[0]]
    out: list[dict[str, float] | None] = [None] * n

    pos_run = neg_run = 0
    pre_len = pb_len = 0
    pb_start = None
    rec_start = None
    pb_extreme = None
    pb_anchor = None
    last_cross = None
    prev_x = None
    age = 0
    for i in range(n):
        a = atr[i]
        ds = _diff(ms, i, 1, d)
        if ds is None:
            pos_run = neg_run = pre_len = pb_len = 0
            pb_start = rec_start = pb_extreme = pb_anchor = None
        elif ds > 0:
            if pos_run == 0:
                if neg_run > 0:
                    pb_len = neg_run
                    rec_start = i
                else:
                    pb_len = 0
                    rec_start = None
            pos_run += 1; neg_run = 0
        else:
            if neg_run == 0:
                pre_len = pos_run
                pb_start = i
                pb_anchor = d * ms[i - 1]
                pb_extreme = d * ms[i]
                rec_start = None
            pos_run = 0; neg_run += 1
            pb_extreme = min(pb_extreme, d * ms[i])

        x = None if mf[i] is None or ms[i] is None else d * (mf[i] - ms[i])
        if x is None:
            last_cross = None
        elif prev_x is not None and prev_x <= 0 < x:
            last_cross = i
        prev_x = x

        s3 = _diff(t1, i, 3, d)
        age = 0 if s3 is None or s3 <= 0 else min(age + 1, AGE_CAP)

        if a is None or a <= 0 or ds is None or x is None or s3 is None:
            continue
        diffs = [_diff(t1, j, 1, d) for j in range(i - STRAIGHT_WINDOW + 1, i + 1)]
        if any(v is None for v in diffs):
            continue
        mean = sum(diffs) / len(diffs)
        sd = math.sqrt(sum((v - mean) ** 2 for v in diffs) / len(diffs))
        straight = max(-10.0, min(10.0, mean / sd)) if sd > 0 else (10.0 if mean > 0 else -10.0)
        accel = (sum(diffs[-5:]) / 5 - sum(diffs[-10:-5]) / 5) / a

        count = 0
        trending = []
        for p in longer:
            sp = _diff(ma[p], i, 3, d)
            if sp is not None and sp > 0:
                count += 1; trending.append(p)
        ordered = sum(1 for a_, b_ in zip(trending, trending[1:]) if d * (ma[a_][i] - ma[b_][i]) > 0)
        order_ratio = ordered / (len(trending) - 1) if len(trending) > 1 else 0.0

        recovering = pos_run > 0 and pb_len > 0
        s_present = 1.0 if recovering and pb_len >= 2 and pre_len >= 2 else 0.0
        depth = (pb_anchor - pb_extreme) / a if (pb_anchor is not None and pb_extreme is not None and (recovering or neg_run > 0)) else 0.0
        cross_ago = (i - last_cross) if last_cross is not None else None
        cross_recent = 1.0 if cross_ago is not None and cross_ago <= CROSS_MEMORY else 0.0
        cmr = float(last_cross - rec_start) if (cross_recent and rec_start is not None) else 0.0
        out[i] = {
            "s_present": s_present,
            "s_pre_len": float(pre_len if (recovering or neg_run > 0) else 0),
            "s_pullback_len": float(pb_len if recovering else neg_run),
            "s_recovery_len": float(pos_run if recovering else 0),
            "s_pullback_depth_atr": depth,
            "cross_recent": cross_recent,
            "cross_bars_ago": float(cross_ago) if cross_recent else float(CROSS_MEMORY + 1),
            "fast_beyond_slow": 1.0 if x > 0 else 0.0,
            "cross_minus_recovery": cmr,
            "trend_count": float(count),
            "trend_order_ratio": order_ratio,
            "trend1_slope3_atr": s3 / a,
            "trend1_straightness": straight,
            "trend1_accel": accel,
            "trend1_age": float(age),
            "slow_minus_trend1_atr": d * (ms[i] - t1[i]) / a,
            "close_minus_slow_atr": d * (close[i] - ms[i]) / a,
        }
    return out
