"""Opt-in, versioned wide-context feature candidates. The core 18D is frozen."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy.stats import spearmanr

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.single_ma_s_fsm.v1 import (
    STATE_CODE_TO_NAME,
    STATE_S2_DECEL_ARC1,
    STATE_S3_PRE_TURN_ARC2,
    STATE_S4_TURN_CONFIRM,
    scan_single_ma_s_fsm,
)

from .wide_context_features import SeriesFeatureCache, _exact_rolling_mean

AGE_CAP = 4
EXT_BLOCK_B_NAMES = ("turn_age_f_log", "turn_age_m_log", "turn_age_s_log", "fm_cross_age_log")
EXT_CN_LABELS = {
    "turn_age_f_log": "快线拐头年龄",
    "turn_age_m_log": "中线拐头年龄",
    "turn_age_s_log": "慢线拐头年龄",
    "fm_cross_age_log": "快中交叉年龄",
}


def _lag(values: np.ndarray, bars: int) -> np.ndarray:
    out = np.full_like(values, np.nan, dtype=float)
    if bars < len(values):
        out[bars:] = values[:len(values) - bars]
    return out


def _full_sma(cache: SeriesFeatureCache, period: int) -> np.ndarray:
    values = cache.get_sma(period).copy()
    values[:period - 1] = np.nan
    return values


def _sign_run_age(values: np.ndarray, period: int) -> np.ndarray:
    """Zeros inherit the last nonzero sign. First observed sign starts at age zero."""
    index = np.arange(values.size)
    nonzero = np.isfinite(values) & (values != 0)
    latest = np.maximum.accumulate(np.where(nonzero, index, -1))
    sign = np.where(latest >= 0, np.sign(values[np.maximum(latest, 0)]), np.nan)
    changed = nonzero & (sign != _lag(sign, 1))
    start = np.maximum.accumulate(np.where(changed, index, -1))
    return np.where(
        np.isfinite(values) & (start >= 0),
        np.log1p(np.minimum(index - start, AGE_CAP * period) / period),
        np.nan,
    )


def compute_ext_block_b(cache: SeriesFeatureCache, fms: tuple[int, int, int]) -> np.ndarray:
    f, m, s = fms
    fast, mid, slow = (_full_sma(cache, period) for period in fms)
    # SMA(t) - SMA(t-1) has the sign of C(t) - C(t-p). Evaluating this
    # identity avoids the cancellation of two rounded arithmetic means.
    ages = [_sign_run_age(cache.c_rel - _lag(cache.c_rel, p), p) for p in (f, m, s)]
    # Treat differences within arithmetic-mean roundoff as ties.
    gap = fast - mid
    scale = np.maximum.reduce([np.abs(fast), np.abs(mid), cache.atr14])
    gap[np.abs(gap) <= np.finfo(float).eps * scale * (f + m)] = 0.0
    return np.column_stack((*ages, _sign_run_age(gap, m)))


EXT_LIMITS = {"B": ((0, np.log1p(AGE_CAP)),) * len(EXT_BLOCK_B_NAMES)}


EXT_BLOCK_C_NAMES = (
    "deduct_next_f", "deduct_next_m", "path_efficiency_m", "dir_flip_rate_m",
    "vol_ratio_5_50_log", "gap_share_14",
)
EXT_CN_LABELS.update(zip(EXT_BLOCK_C_NAMES, (
    "快线下一棒扣抵", "中线下一棒扣抵", "中线周期路径效率", "中线周期方向翻转率",
    "短长波动对数比", "跳空占真实波幅",
), strict=True))
EXT_LIMITS["C"] = ((-6, 6), (-6, 6), (-1, 1), (0, 1), (-3, 3), (0, 1))


def _full_mean(values: np.ndarray, period: int) -> np.ndarray:
    result = _exact_rolling_mean(values, period)
    result[:period - 1] = np.nan
    return result


def _positive_ratio(numerator: np.ndarray, denominator: np.ndarray) -> np.ndarray:
    return np.divide(numerator, denominator, out=np.full_like(numerator, np.nan, dtype=float),
                     where=np.isfinite(denominator) & (denominator > 0))


def _atr14(cache: SeriesFeatureCache) -> np.ndarray:
    atr = cache.atr14.copy()
    atr[:13] = np.nan
    return atr


def _direction(side: int) -> int:
    if side not in (-1, 1):
        raise ValueError("side must be +1 or -1")
    return side


def _clip_block(block: str, *cols: np.ndarray) -> np.ndarray:
    return np.column_stack([np.clip(col, *limits)
                            for col, limits in zip(cols, EXT_LIMITS[block], strict=True)])


def compute_ext_block_c(
    cache: SeriesFeatureCache, fms: tuple[int, int, int], side: int,
) -> np.ndarray:
    side = _direction(side)
    f, m, _ = fms
    c, atr, tr = cache.c_rel, _atr14(cache), cache.get_true_range()
    diff = c - _lag(c, 1)
    front_pressure = [_positive_ratio(side * (c - _lag(c, p - 1)), p * atr) for p in (f, m)]
    efficiency = _positive_ratio(side * (c - _lag(c, m)), m * _full_mean(np.abs(diff), m))

    # A zero change carries the previous direction. Count adjacent sign changes
    # strictly inside the m observed differences, with m as the denominator.
    idx = np.arange(cache.n)
    latest = np.maximum.accumulate(np.where(np.isfinite(diff) & (diff != 0), idx, -1))
    signs = np.where(latest >= 0, np.sign(diff[np.maximum(latest, 0)]), 0)
    flips = (signs * _lag(signs, 1)) < 0
    flip_rate = _full_mean(flips.astype(float), m - 1) * (m - 1) / m
    flip_rate[:m] = np.nan

    short, long = (_full_mean(tr, n) for n in (5, 50))
    vol_ratio = _positive_ratio(short, long)
    vol_log = np.log(vol_ratio, where=vol_ratio > 0, out=np.full_like(vol_ratio, np.nan))
    gap = _positive_ratio(np.abs(cache.o_rel - _lag(c, 1)), tr)
    return _clip_block("C", *front_pressure, efficiency, flip_rate, vol_log, _full_mean(gap, 14))


EXT_BLOCK_A_NAMES = (
    "m_slope_norm", "s_slope_norm", "m_curv_norm", "k_dist_f_atr",
    "k_dist_m_atr", "k_dist_s_atr",
)
EXT_CN_LABELS.update(zip(EXT_BLOCK_A_NAMES, (
    "中线斜率", "慢线斜率", "中线曲率", "价格距快线", "价格距中线", "价格距慢线",
), strict=True))
EXT_LIMITS["A"] = ((-6, 6),) * len(EXT_BLOCK_A_NAMES)


def compute_ext_block_a(
    cache: SeriesFeatureCache, fms: tuple[int, int, int], side: int,
) -> np.ndarray:
    side = _direction(side)
    f, m, s = fms
    fast, mid, slow = (_full_sma(cache, period) for period in (f, m, s))
    atr = _atr14(cache)
    mid_diff, slow_diff = mid - _lag(mid, 1), slow - _lag(slow, 1)
    raw = (mid_diff, slow_diff, mid_diff - _lag(mid_diff, 2),
           cache.c_rel - fast, cache.c_rel - mid, cache.c_rel - slow)
    return _clip_block("A", *(_positive_ratio(side * value, atr) for value in raw))


MA_ROLE_POOL = (3, 5, 10, 20, 35, 50, 60, 120)
PAIR_GAP_NEAR_ATR = 0.5
PAIR_SHRINK_NEAR = 0.5
PAIR_GAP_PEAK_FLOOR = 0.25
PAIR_PARALLEL_EPS = 0.01
STABLE_CURVATURE = 0.35
FLAT_VELOCITY = 0.12
EXT_BLOCK_E_PAIR_NAMES = ("pair_gap", "pair_gap_vel", "pair_gap_curv", "pair_shrink", "pair_parallel")
EXT_BLOCK_E_NAMES = (
    "s_actor_count", "cascade_frontier_log", "cascade_order_score", "tangle_risk",
    "support_strength", "dist_to_support_atr", "actor_support_span_log",
)
EXT_CN_LABELS.update(zip(EXT_BLOCK_E_NAMES, (
    "S 演员层数", "级联推进相对跨度", "拐头时序一致度", "缠绕风险",
    "稳态托底强度", "价格离托底距离", "演员至托底相对跨度",
), strict=True))
EXT_LIMITS["E"] = ((0, len(MA_ROLE_POOL)), (0, np.log(120 / 3)), (-1, 1), (0, 1),
                   (0, 1), (-6, 6), (0, np.log(120 / 3)))


def _role_context(cache: SeriesFeatureCache, t: int, period: int) -> dict:
    if not 0 <= t < cache.n:
        raise IndexError(t)
    # Reserve the four-period FSM history after the native SMA, smoothing,
    # chord and ATR warmup. The bounded state is intentionally local.
    warmup = max(14, period + max(1, period // 10) - 1 + max(2, period // 4))
    lo = max(0, t + 1 - AGE_CAP * period - warmup)
    return precompute_ma_primitives_context(
        *(values[lo:t + 1] for values in (cache.o_rel, cache.h_rel, cache.l_rel, cache.c_rel)),
        periods=(),
    )


@dataclass(frozen=True)
class RolePair:
    periods: tuple[int, int]
    vector: np.ndarray


def _pair_from_context(ctx: dict, fast: int, slow: int, side: int) -> RolePair:
    f, s = ensure_period(ctx, fast), ensure_period(ctx, slow)
    atr = ctx["atr"]
    if len(atr) < slow + 3 or atr[-1] <= 0:
        return RolePair((fast, slow), np.full(len(EXT_BLOCK_E_PAIR_NAMES), np.nan))
    # ATR at each endpoint for velocity/curvature. Retention follows core 18D
    # by measuring the prior raw gap peak in current ATR units.
    raw = side * (f["ma_rel"] - s["ma_rel"])
    endpoint = _positive_ratio(raw[-4:], atr[-4:])
    gap = endpoint[-1]
    vel = gap - endpoint[-2]
    curvature = vel - (endpoint[-3] - endpoint[-4])
    history = raw[max(slow - 1, len(raw) - 1 - 2 * slow):-1]
    shrink = gap / max(float(history.max() / atr[-1]), PAIR_GAP_PEAK_FLOOR)
    vf, vs = f["v_bar"][-1], s["v_bar"][-1]
    parallel = 1 - abs(vf - vs) / (abs(vf) + abs(vs) + PAIR_PARALLEL_EPS)
    return RolePair((fast, slow), np.clip([gap, vel, curvature, shrink, parallel],
                                          [-6, -6, -6, -1, 0], [6, 6, 6, 1.5, 1]))


def compute_ext_e_pair(cache: SeriesFeatureCache, t: int, side: int, fast: int, slow: int) -> RolePair:
    side = _direction(side)
    if fast not in MA_ROLE_POOL or slow not in MA_ROLE_POOL or fast >= slow:
        raise ValueError("Choose an ordered fast/slow pair from MA_ROLE_POOL.")
    return _pair_from_context(_role_context(cache, t, slow), fast, slow, side)


@dataclass(frozen=True)
class ChainRoles:
    status: str
    lead_period: int | None
    actor_periods: tuple[int, ...]
    support_period: int | None
    examined_states: dict[int, str]
    background_period: int | None
    background_arc: bool | None
    background_support_strength: float | None
    vector: np.ndarray


def _support_at_endpoint(ctx: dict, period: int, side: int) -> tuple[float, float]:
    kin = ensure_period(ctx, period)
    v = side * kin["v_bar"][-period:]
    curvature = side * kin["a_tilde"][-1]
    atr = ctx["atr"][-1]
    if len(v) != period or not np.isfinite(v).all() or not np.isfinite(curvature) or atr <= 0:
        return np.nan, np.nan
    dist = side * (ctx["c_rel"][-1] - kin["ma_rel"][-1]) / atr
    persistence = np.mean(v > 0)
    stable = v[-1] > 0 and dist > 0 and abs(curvature) <= STABLE_CURVATURE and persistence > 0.5
    # Direction and trend-side are eligibility tests. Price distance has no
    # weight inside the strength score once the line is on the correct side.
    strength = persistence * np.exp(-abs(curvature) / STABLE_CURVATURE) if stable else 0.0
    return float(strength), float(np.clip(dist, -6, 6))


def compute_ext_block_e(cache: SeriesFeatureCache, t: int, side: int) -> ChainRoles:
    """Run the native S FSM lazily on one nominated prefiltered decision point."""
    side = _direction(side)
    actors, pivots = [], []
    states = {}
    support = background = None
    background_arc = background_strength = None
    tangled = False
    warmup = False
    strength = distance = np.nan
    for p in MA_ROLE_POOL:
        ctx = _role_context(cache, t, p)
        if actors:
            gap, velocity, _, shrink, _ = _pair_from_context(ctx, actors[-1], p, side).vector
            if not np.isfinite(gap):
                warmup = True
                break
            if gap > PAIR_GAP_NEAR_ATR and not (velocity < 0 and shrink <= PAIR_SHRINK_NEAR):
                support = p
                strength, distance = _support_at_endpoint(ctx, p, side)
                if p != MA_ROLE_POOL[-1]:
                    background = MA_ROLE_POOL[MA_ROLE_POOL.index(p) + 1]
                    bg_context = _role_context(cache, t, background)
                    background_strength, _ = _support_at_endpoint(bg_context, background, side)
                    if np.isfinite(background_strength):
                        arcs = scan_ma_arc(bg_context, background)
                        background_arc = bool(arcs["arc_up" if side == 1 else "arc_dn"][-1])
                    else:
                        background_strength = None
                break

        kin = ensure_period(ctx, p)
        if ctx["n"] < 14 or not np.isfinite(kin["a_tilde"][-1]) or ctx["atr"][-1] <= 0:
            warmup = True
            if actors:
                break
            continue
        native = scan_single_ma_s_fsm(ctx, p)[side]
        state = int(native["state"][-1])
        states[p] = STATE_CODE_TO_NAME[state]
        required = ((STATE_S2_DECEL_ARC1, STATE_S3_PRE_TURN_ARC2, STATE_S4_TURN_CONFIRM)
                    if actors else (STATE_S3_PRE_TURN_ARC2, STATE_S4_TURN_CONFIRM))
        if state in required:
            actors.append(p)
            pivots.append(t + 1 - ctx["n"] + int(native["imin_idx"][-1]))
        elif actors:
            velocity = side * kin["v_bar"][-p:]
            curvature = kin["a_tilde"][-1]
            flat = abs(velocity[-1]) < FLAT_VELOCITY and abs(curvature) < STABLE_CURVATURE
            mixed_directions = np.any(velocity > 0) and np.any(velocity < 0)
            tangled = bool(flat or mixed_directions or gap < -PAIR_GAP_NEAR_ATR)
            break

    vector = np.full(len(EXT_BLOCK_E_NAMES), np.nan)
    if not actors:
        status = "warmup" if warmup else "no_s_transmission"
        if not warmup:
            vector[0] = 0
        return ChainRoles(status, None, (), None, states, None, None, None, vector)

    lead = actors[0]
    order = float(spearmanr(actors, pivots).statistic) if len(set(pivots)) >= 2 else np.nan
    span = np.log(support / lead) if support is not None else np.nan
    vector[:] = (len(actors), np.log(actors[-1] / lead), order, float(tangled),
                 strength, distance, span)
    status = ("support_candidate" if support is not None else "tangled" if tangled
              else "warmup" if warmup else "no_slower_support" if actors[-1] == MA_ROLE_POOL[-1]
              else "unconfirmed_transmission")
    return ChainRoles(status, lead, tuple(actors), support, states, background,
                      background_arc, background_strength, vector)


EXT_BLOCK_D_NAMES = ("close_loc_5", "wick_asym_5", "range_pos_100")
EXT_CN_LABELS.update(zip(EXT_BLOCK_D_NAMES, (
    "五棒收盘位置", "五棒实体上下影线差", "百棒区间位置",
), strict=True))
EXT_LIMITS["D"] = ((-1, 1),) * len(EXT_BLOCK_D_NAMES)


def _mean_ignoring_flat_bars(values: np.ndarray, period: int) -> np.ndarray:
    valid = np.isfinite(values)
    total = _full_mean(np.where(valid, values, 0.0), period)
    fraction = _full_mean(valid.astype(float), period)
    return _positive_ratio(total, fraction)


def compute_ext_block_d(
    cache: SeriesFeatureCache, fms: tuple[int, int, int], side: int,
) -> np.ndarray:
    side = _direction(side)
    o, h, l, c = cache.o_rel, cache.h_rel, cache.l_rel, cache.c_rel
    width = h - l
    lower_wick = np.minimum(o, c) - l
    upper_wick = h - np.maximum(o, c)
    close_loc = 2 * _positive_ratio(c - l, width) - 1
    wick = _positive_ratio(lower_wick - upper_wick, width)

    range_bars = 100
    range_pos = np.full(cache.n, np.nan)
    if cache.n >= range_bars:
        high = sliding_window_view(h, range_bars).max(axis=-1)
        low = sliding_window_view(l, range_bars).min(axis=-1)
        range_pos[range_bars - 1:] = 2 * _positive_ratio(c[range_bars - 1:] - low, high - low) - 1
    return _clip_block("D", side * _mean_ignoring_flat_bars(close_loc, 5),
                       side * _mean_ignoring_flat_bars(wick, 5), side * range_pos)
