"""Causal per-bar features for the single trend / pullback / resume structure.

Every value at bar ``t`` depends only on completed, valid bars ``<= t``.  An
invalid row or a ``gap_before`` boundary restarts moving-average warmup, so no
window crosses a gap.  Price distances are normalized by ATR, which keeps the
features exact under the long/short price mirror ``p -> C - p``.
"""
from __future__ import annotations

import math
from collections import deque
from typing import Any

from quality import gap_before_row, valid_row

FEATURES_VERSION = "causal-ma-ladder-v1"
MA_LADDER = (3, 5, 10, 20, 35, 50, 60, 120, 168)
# MAs that may form the S; any shorter MA crossing it counts as the optional trigger.
S_LINES = (3, 5, 10, 20, 35, 50)
ATR_PERIOD = 14
STRAIGHT_WINDOW = 20
CROSS_MEMORY = 20
AGE_CAP = 500
SLOW_RATIO = 0.33
RESUME_RATIO = 0.5
# User (2026-10-14, S-0014): a 1-bar pre-trend and a 1-bar pullback can still
# be the pattern. Quality of the two-line spread / slow pullback / turn is
# learned from likes, not from a longer bar-count gate.
MIN_RUN = 1
# Several MAs turning within a few bars of each other (共振). The slower line
# may only ease and re-accelerate, staying positive, so it never enters the
# 1/3 pullback state. Lookback/sync are starter windows from S-0007 (the two
# troughs were 1 bar apart); how deep a dip must be is left to the strength
# value and to likes, not a hard gate.
RESONANCE_LOOKBACK = 8
RESONANCE_SYNC = 3

FEATURE_NAMES = (
    "s_present",            # S line: prior trend run, pullback, now recovering (each run can be 1 bar)
    "s_pre_len",            # bars of trend-direction slope before the pullback
    "s_pullback_len",       # bars of counter/flat slope in the pullback
    "s_recovery_len",       # bars since the S line resumed trend-direction slope
    "s_pullback_depth_atr", # how far the S line retraced during the pullback, in ATR (0 for a pure slowdown)
    "s_pullback_turned",    # 1: the S line actually turned against the trend; 0: it only flattened/slowed
    "s_slowdown",           # 1 - weakest pullback slope / pre-pullback mean slope (1 = flat, >1 = turned)
    "s_turning",            # still in the pullback but the slope has bent back toward the trend (curvature turn)
    "s_since_bottom",       # bars since the pullback slope bottomed
    "s_slope_ratio",        # current S slope / pre-pullback mean slope
    "cross_recent",         # some shorter MA crossed the S line in trend direction within CROSS_MEMORY
    "cross_bars_ago",       # bars since the most recent such cross
    "cross_gap",            # ladder steps between the S line and that crossing MA (1 = adjacent, 0 = no cross)
    "fast_beyond_slow",     # next shorter MA (close for MA3) currently on the trend side of the S line
    "cross_minus_recovery", # cross bar - S recovery start bar (negative: cross came first)
    "trend_count",          # longer MAs whose 3-bar change is with the trend
    "trend_order_ratio",    # share of adjacent trending longer MAs stacked in trend order
    "trend1_slope3_atr",    # 3-bar change of the first longer MA, in ATR
    "trend1_straightness",  # mean/std of its 1-bar changes over STRAIGHT_WINDOW (higher = straighter)
    "trend1_accel",         # recent 5-bar mean change minus the prior 5-bar mean, in ATR
    "trend1_age",           # bars since the first longer MA last had non-positive 3-bar change
    "slow_minus_trend1_atr",
    "close_minus_slow_atr",
    "s_pb_min_gap_trend1_atr", # closest the S line came to the first longer MA during the pullback (>0: stayed on trend side)
    "trend1_s_recent",      # the first longer MA is in, or recently left, a smaller S of its own (nested S)
    "trend1_slowdown",      # how much that longer MA slowed in its own pullback (0 when none)
    "s_group_below",        # adjacent shorter MAs also in their own S right now (nested S, downward)
    "s_group_above",        # adjacent longer MAs also in their own S right now (nested S, upward)
    "s_prior_waves",        # earlier completed S waves on the S line within the current trend (0 = first S)
    "turn_sync_count",      # MAs whose recent slope dip is re-accelerating within RESONANCE_SYNC bars of the S line's dip
    "turn_sync_strength",   # sum of those dips' depth (mild slowdown < 1, a real turn can exceed 1, each clipped at 2)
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


def local_bend(series, i: int, d: float) -> tuple[int, float] | None:
    """A recent slope dip that has started rising, or None.

    The pace it fell from is the fastest trend-direction slope at or before
    the trough inside the lookback. Depth is ``1 - trough/pace`` clipped to
    [0, 2]: below 1 the line only slowed, above 1 it turned against the trend.
    A line that never dipped, or is still making a new slope low, returns None.
    """
    if i < 2:
        return None
    slopes: list[float] = []
    for j in range(i - RESONANCE_LOOKBACK, i + 1):
        ds = _diff(series, j, 1, d)
        if ds is None:
            return None
        slopes.append(ds)
    past = slopes[:-1]
    k = min(range(len(past)), key=lambda t: past[t])
    trough = past[k]
    pace = max(slopes[: k + 1])
    if slopes[-1] <= trough or pace <= 0 or trough >= pace:
        return None
    ago = RESONANCE_LOOKBACK - k
    return ago, max(0.0, min(2.0, 1.0 - trough / pace))


def turn_sync(bends: dict[int, tuple[int, float]], s_period: int) -> tuple[float, float]:
    """How many MAs re-accelerate together with the S line, and how deep those dips were."""
    anchor = bends.get(s_period)
    if anchor is None:
        return 0.0, 0.0
    synced = [depth for ago, depth in bends.values() if abs(ago - anchor[0]) <= RESONANCE_SYNC]
    return float(len(synced)), float(sum(synced))


def _diff(series, i, lag, d):
    if i - lag < 0:
        return None
    a, b = series[i], series[i - lag]
    if a is None or b is None:
        return None
    return d * (a - b)


def _strong(ds: float, pos_run: int, neg_run: int, run_sum: float, pre_mean: float | None) -> bool:
    """Is this bar's S-line slope a trend-direction run, as opposed to a pullback?

    A pullback is either a real turn (slope <= 0) or a clear slowdown: slope
    below SLOW_RATIO of the current run's mean.  Leaving a pullback needs slope
    back above RESUME_RATIO of the pre-pullback mean (hysteresis against noise).
    """
    if ds <= 0:
        return False
    if neg_run > 0:
        return pre_mean is None or ds >= RESUME_RATIO * pre_mean
    if pos_run >= 1:
        return ds >= SLOW_RATIO * run_sum / pos_run
    return True


class _Swing:
    """Trend run / pullback / recovery state of one MA, bar by bar."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.pos_run = self.neg_run = self.pre_len = self.pb_len = 0
        self.run_sum = 0.0
        self.rec_start = self.pb_extreme = self.pb_anchor = self.pre_mean = self.pb_min = None
        self.last_rec = None
        self.pb_min_idx = None
        self.ds = None

    def since_bottom(self, i: int) -> int:
        """Bars since the pullback slope bottomed (the bend), 0 outside a pullback."""
        if not (self.recovering or self.neg_run > 0) or self.pb_min_idx is None:
            return 0
        return min(i - self.pb_min_idx, AGE_CAP)

    def turning(self, i: int) -> bool:
        """Still in the pullback, but the slope has bent back toward the trend."""
        return self.neg_run >= MIN_RUN and self.pre_len >= MIN_RUN and self.since_bottom(i) >= 1

    @property
    def recovering(self) -> bool:
        return self.pos_run > 0 and self.pb_len > 0

    def slowdown(self) -> float:
        if not (self.recovering or self.neg_run > 0) or self.pb_min is None or not self.pre_mean:
            return 0.0
        return max(0.0, min(5.0, 1.0 - self.pb_min / self.pre_mean))

    def update(self, i: int, series, d: float) -> float | None:
        ds = _diff(series, i, 1, d)
        if ds is None:
            self.reset()
        elif _strong(ds, self.pos_run, self.neg_run, self.run_sum, self.pre_mean):
            if self.pos_run == 0:
                if self.neg_run > 0:
                    self.pb_len = self.neg_run
                    self.rec_start = self.last_rec = i
                else:
                    self.pb_len = 0
                    self.rec_start = None
                self.run_sum = 0.0
            self.pos_run += 1; self.neg_run = 0; self.run_sum += ds
        else:
            if self.neg_run == 0:
                self.pre_len = self.pos_run
                self.pre_mean = self.run_sum / self.pos_run if self.pos_run else None
                self.pb_anchor = d * series[i - 1]
                self.pb_extreme = d * series[i]
                self.pb_min = ds
                self.pb_min_idx = i
                self.rec_start = None
            self.pos_run = 0; self.neg_run += 1
            self.pb_extreme = min(self.pb_extreme, d * series[i])
            if ds < self.pb_min:
                self.pb_min, self.pb_min_idx = ds, i
        self.ds = ds
        return ds


def _prune_waves(waves: deque[int], index: int) -> None:
    """Keep exactly the earlier-wave window that can affect ``s_prior_waves``."""
    while waves and index - waves[0] > AGE_CAP:
        waves.popleft()


def _in_s(prep: dict[str, Any], d: float, period: int) -> list[bool]:
    """Per bar: is this MA in its own S (in a pullback, or recovered within CROSS_MEMORY bars)?  Cached on prep."""
    cache = prep.setdefault("_in_s", {})
    key = (d, period)
    if key not in cache:
        sw = _Swing()
        flags = []
        for i in range(prep["n"]):
            sw.update(i, prep["ma"][period], d)
            flags.append(sw.neg_run > 0 or (sw.last_rec is not None and i - sw.last_rec <= CROSS_MEMORY))
        cache[key] = flags
    return cache[key]


def cross_period(s_period: int, gap: float) -> int | None:
    """The crossing MA named by ``cross_gap``; None when there was no cross."""
    return MA_LADDER[MA_LADDER.index(s_period) - int(gap)] if gap else None


def compute(prep: dict[str, Any], direction: str, s_period: int) -> list[dict[str, float] | None]:
    """Feature dict per bar for one direction and S line; None when unavailable."""
    d = 1.0 if direction == "long" else -1.0
    slow = s_period
    n = prep["n"]; ma = prep["ma"]; atr = prep["atr"]; close = prep["close"]
    ms = ma[slow]
    shorter = [p for p in MA_LADDER if p < slow]
    mf = ma[shorter[-1]] if shorter else close
    longer = [p for p in MA_LADDER if p > slow]
    t1 = ma[longer[0]]
    out: list[dict[str, float] | None] = [None] * n

    sw = _Swing()           # the S line
    tw = _Swing()           # the first longer MA, which may form a smaller S of its own
    pb_gap_min = None       # closest the S line came to the first longer MA during the pullback
    in_s = {p: _in_s(prep, d, p) for p in MA_LADDER if p != slow}
    waves: deque[int] = deque()  # completed S bars no more than AGE_CAP bars old
    last_cross = {p: None for p in shorter}
    prev_cx = {p: None for p in shorter}
    age = 0
    for i in range(n):
        a = atr[i]
        ds = sw.update(i, ms, d)
        if ds is None:
            waves.clear()
        elif sw.last_rec == i and sw.pb_len >= MIN_RUN:
            waves.append(i)
        # age is capped at AGE_CAP, so older waves can never contribute.
        # Prune by absolute bar distance, not by age (which can reset).
        _prune_waves(waves, i)
        tw.update(i, t1, d)
        g = (d * (ms[i] - t1[i]) / a) if (ms[i] is not None and t1[i] is not None and a) else None
        if ds is None or sw.neg_run == 0 and not sw.recovering:
            pb_gap_min = None
        elif sw.neg_run == 1:
            pb_gap_min = g
        elif sw.neg_run > 1 and g is not None:
            pb_gap_min = g if pb_gap_min is None else min(pb_gap_min, g)
        pos_run, neg_run, pre_len, pb_len = sw.pos_run, sw.neg_run, sw.pre_len, sw.pb_len
        rec_start, pb_extreme, pb_anchor, pre_mean, pb_min = sw.rec_start, sw.pb_extreme, sw.pb_anchor, sw.pre_mean, sw.pb_min

        x = None if mf[i] is None or ms[i] is None else d * (mf[i] - ms[i])
        for p in shorter:
            cx = None if ma[p][i] is None or ms[i] is None else d * (ma[p][i] - ms[i])
            if cx is None:
                last_cross[p] = None
            elif prev_cx[p] is not None and prev_cx[p] <= 0 < cx:
                last_cross[p] = i
            prev_cx[p] = cx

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
        s_present = 1.0 if recovering and pb_len >= MIN_RUN and pre_len >= MIN_RUN else 0.0
        in_pb = recovering or neg_run > 0
        depth = max(0.0, pb_anchor - pb_extreme) / a if (pb_anchor is not None and pb_extreme is not None and in_pb) else 0.0
        turned = 1.0 if in_pb and pb_min is not None and pb_min <= 0 else 0.0
        slowdown = sw.slowdown()
        held = pb_gap_min if (in_pb and pb_gap_min is not None) else d * (ms[i] - t1[i]) / a
        t1_s = 1.0 if tw.neg_run > 0 or (tw.last_rec is not None and i - tw.last_rec <= CROSS_MEMORY) else 0.0
        below = 0
        for p in reversed(shorter):
            if not in_s[p][i]:
                break
            below += 1
        above = 0
        for p in longer:
            if not in_s[p][i]:
                break
            above += 1
        # earlier completed S waves on the S line while the first longer MA has kept trending
        current = rec_start if recovering else None
        prior_waves = sum(1 for w in waves if w != current and i - w <= age)
        bends = {}
        for p in MA_LADDER:
            bend = local_bend(ma[p], i, d)
            if bend is not None:
                bends[p] = bend
        sync_count, sync_strength = turn_sync(bends, slow)
        # most recent cross; on a tie the nearest (shortest-gap) MA wins
        crossed = [(last_cross[p], p) for p in shorter if last_cross[p] is not None]
        latest, cp = max(crossed) if crossed else (None, None)
        cross_ago = (i - latest) if latest is not None else None
        cross_recent = 1.0 if cross_ago is not None and cross_ago <= CROSS_MEMORY else 0.0
        gap = float(MA_LADDER.index(slow) - MA_LADDER.index(cp)) if cross_recent else 0.0
        cmr = float(latest - rec_start) if (cross_recent and rec_start is not None) else 0.0
        out[i] = {
            "s_present": s_present,
            "s_pre_len": float(pre_len if (recovering or neg_run > 0) else 0),
            "s_pullback_len": float(pb_len if recovering else neg_run),
            "s_recovery_len": float(pos_run if recovering else 0),
            "s_pullback_depth_atr": depth,
            "s_pullback_turned": turned,
            "s_slowdown": slowdown,
            "s_turning": 1.0 if sw.turning(i) else 0.0,
            "s_since_bottom": float(sw.since_bottom(i)),
            "s_slope_ratio": max(-5.0, min(5.0, ds / pre_mean)) if pre_mean else 0.0,
            "cross_recent": cross_recent,
            "cross_bars_ago": float(cross_ago) if cross_recent else float(CROSS_MEMORY + 1),
            "cross_gap": gap,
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
            "s_pb_min_gap_trend1_atr": held,
            "trend1_s_recent": t1_s,
            "trend1_slowdown": tw.slowdown(),
            "s_group_below": float(below),
            "s_group_above": float(above),
            "s_prior_waves": float(min(prior_waves, 10)),
            "turn_sync_count": sync_count,
            "turn_sync_strength": sync_strength,
        }
    return out
