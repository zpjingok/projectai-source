"""18-Dimensional Pure-OHLC Triple-Horizon Core Feature Engine + 4-Dimensional
Cross-TF / 500-Bar Pure-OHLC Probe Engine (`v6.0.2`).

Constitutional mathematical invariants (verified by UT-1, UT-2, UT-3, UT-11):
1. Pure OHLC cross-market core (`volume_oi_hook=False` physically locked).
2. Strict causality (`t_close <= t_close(t*)`):
   - Core 18D reads ONLY indices `<= t_star` of the current series.
   - Upper-TF probes (`P2`, `P4`) read ONLY closed upper bars with `upper.close_ts <= t_close(t*)`.
   - Sub-TF probes (`P3`, `P4`) read ONLY closed sub-bars with `sub.close_ts <= t_close(t*)`.
3. Exact affine reflection symmetry (`< 1e-10`) under `P' = K - P`, `sgn' = -sgn`.
4. Exact positive scale invariance (`< 1e-10`) under `P' = alpha * P (alpha > 0)`.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Mapping, Sequence

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from ..data_guard import OHLCVSeries

CORE_18_FEATURE_NAMES: tuple[str, ...] = (
    # Block I: Local dynamic geometry (6D)
    "f_slope_norm",
    "f_curv_norm",
    "fm_gap_norm",
    "fm_shrink_ratio",
    "fan_order_score",
    "k_trigger_quality",
    # Block II: Lookback memory (6D)
    "trend_age_log",
    "pullback_wave_ord",
    "cum_excursion_atr",
    "pre_break_comp_ratio",
    "pullback_depth_ratio",
    "pullback_speed_asym",
    # Block III: Macro MA & headroom (6D)
    "htf1_trend_align",
    "htf2_trend_align",
    "dist_to_macro_ma_wall_atr",
    "dist_to_swing_wall_atr",
    "htf_extension_z",
    "macro_vol_regime_pct",
)

CORE_18_CN_LABELS: dict[str, str] = {
    "f_slope_norm": "快线一阶速度",
    "f_curv_norm": "快线圆弧拐头加速度",
    "fm_gap_norm": "快中线当前开口度",
    "fm_shrink_ratio": "鼓包收口留存比",
    "fan_order_score": "彩虹三线顺排张角",
    "k_trigger_quality": "触发K线几何质量",
    "trend_age_log": "趋势存活棒数对数",
    "pullback_wave_ord": "趋势内回调波次序数",
    "cum_excursion_atr": "累计推进透支幅度",
    "pre_break_comp_ratio": "启动前低波蓄势压缩比",
    "pullback_depth_ratio": "本次回调占前推浪深度",
    "pullback_speed_asym": "推浪vs回调速度不对称比",
    "htf1_trend_align": "大1级均线顺逆度",
    "htf2_trend_align": "大2级大河顺逆度",
    "dist_to_macro_ma_wall_atr": "前方大均线空间墙距离",
    "dist_to_swing_wall_atr": "前方摆动高低空间墙距离",
    "htf_extension_z": "相对MA120乖离透支度",
    "macro_vol_regime_pct": "250棒波动率历史分位",
}

PROBE_4_FEATURE_NAMES: tuple[str, ...] = (
    "lookback500_neckline_pos",
    "upper_tf_closed_candle_score",
    "sub_tf_micro_stop_compression",
    "triad_tf_slope_coherence",
)

PROBE_4_CN_LABELS: dict[str, str] = {
    "lookback500_neckline_pos": "往前500棒大箱体颈线突破位",
    "upper_tf_closed_candle_score": "上级4x已封口K线顺逆实体分",
    "sub_tf_micro_stop_compression": "下级小周期微观止损压缩比",
    "triad_tf_slope_coherence": "上中下三级周期斜率共振度",
}

ALL_22_FEATURE_NAMES: tuple[str, ...] = CORE_18_FEATURE_NAMES + PROBE_4_FEATURE_NAMES

STANDARD_FMS_LADDERS: tuple[tuple[int, int, int], ...] = (
    (5, 10, 20),
    (10, 20, 35),
    (20, 35, 50),
    (35, 50, 60),
)

_DEFAULT_SMA_PERIODS: tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 250)


def _exact_rolling_mean(arr: np.ndarray, period: int) -> np.ndarray:
    """Strictly causal rolling arithmetic mean with zero cumsum drift.

    Uses direct window averaging (`sliding_window_view`) on origin-shifted arrays so
    affine reflection `(-x)` stays exact to < 1e-13 even on 100k-bar series.
    """
    x = np.asarray(arr, dtype=np.float64)
    n = x.shape[0]
    p = int(period)
    out = np.full(n, np.nan, dtype=np.float64)
    if p <= 0 or n == 0:
        return out
    if p == 1:
        return x.copy()
    if n >= p:
        views = sliding_window_view(x, p)
        out[p - 1 :] = np.mean(views, axis=-1)
    # Causal partial warmup for leading bars < p-1 (never leaks future; only uses [0..i])
    lim = min(n, p - 1)
    for i in range(lim):
        out[i] = float(np.mean(x[: i + 1]))
    return out


def _compute_true_range(high_rel: np.ndarray, low_rel: np.ndarray, close_rel: np.ndarray) -> np.ndarray:
    """Strictly causal True Range on origin-shifted coordinates (invariant to K-P and alpha*P)."""
    h = np.asarray(high_rel, dtype=np.float64)
    l = np.asarray(low_rel, dtype=np.float64)
    c = np.asarray(close_rel, dtype=np.float64)
    n = c.shape[0]
    if n == 0:
        return np.empty(0, dtype=np.float64)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = max(0.0, float(h[0] - l[0]))
    if n > 1:
        hl = h[1:] - l[1:]
        hc = np.abs(h[1:] - c[:-1])
        lc = np.abs(l[1:] - c[:-1])
        tr[1:] = np.maximum(hl, np.maximum(hc, lc))
    return tr


def _clip_f(val: float, lo: float, hi: float) -> float:
    if not np.isfinite(val):
        return 0.0
    if val < lo:
        return float(lo)
    if val > hi:
        return float(hi)
    return float(val)


def _directed_candle_score(
    o_s: float,
    h_s: float,
    l_s: float,
    c_s: float,
    atr: float,
) -> float:
    """Continuous directed trigger candle quality (Feature #6 & Probe P2).

    `0.5 * clip((C_s - O_s)/A, -2, 2) + 1.0 * (p_dir - 0.5) + 0.5 * w_rej`.
    Scale-invariant and exact under affine reflection `P' = K - P, sgn' = -sgn`.
    """
    a_safe = max(float(atr), 1e-30)
    b = _clip_f((c_s - o_s) / a_safe, -2.0, 2.0)
    rng = h_s - l_s
    if rng <= 1e-12 * a_safe:
        p_dir = 0.5
        w_rej = 0.0
    else:
        p_dir = _clip_f((c_s - l_s) / rng, 0.0, 1.0)
        w_rej = _clip_f((min(o_s, c_s) - l_s) / rng, 0.0, 1.0)
    return float(0.5 * b + 1.0 * (p_dir - 0.5) + 0.5 * w_rej)


@dataclass
class SeriesFeatureCache:
    """Precomputed strictly-causal OHLC relative arrays, ATR14/ATR60, and SMA dictionary."""

    open_ts: np.ndarray
    close_ts: np.ndarray
    o_rel: np.ndarray
    h_rel: np.ndarray
    l_rel: np.ndarray
    c_rel: np.ndarray
    c0: float
    atr14: np.ndarray
    atr60: np.ndarray
    smas: dict[int, np.ndarray]
    symbol: str = ""
    timeframe: str = ""
    tf_seconds: int = 0
    tick: float = 1e-4

    @property
    def n(self) -> int:
        return int(self.c_rel.shape[0])

    @classmethod
    def from_arrays(
        cls,
        *,
        open_ts: np.ndarray,
        close_ts: np.ndarray,
        open_p: np.ndarray,
        high_p: np.ndarray,
        low_p: np.ndarray,
        close_p: np.ndarray,
        extra_periods: Sequence[int] = (),
        symbol: str = "",
        timeframe: str = "",
        tf_seconds: int = 0,
        tick: float = 1e-4,
    ) -> "SeriesFeatureCache":
        o = np.asarray(open_p, dtype=np.float64)
        h = np.asarray(high_p, dtype=np.float64)
        l = np.asarray(low_p, dtype=np.float64)
        c = np.asarray(close_p, dtype=np.float64)
        o_ts = np.asarray(open_ts, dtype=np.int64)
        c_ts = np.asarray(close_ts, dtype=np.int64)
        c0 = float(c[0]) if c.size > 0 else 0.0
        o_rel = o - c0
        h_rel = h - c0
        l_rel = l - c0
        c_rel = c - c0
        tr = _compute_true_range(h_rel, l_rel, c_rel)
        atr14 = _exact_rolling_mean(tr, 14)
        atr60 = _exact_rolling_mean(tr, 60)
        periods = sorted(set(_DEFAULT_SMA_PERIODS) | {int(p) for p in extra_periods if int(p) > 0})
        smas = {p: _exact_rolling_mean(c_rel, p) for p in periods}
        return cls(
            open_ts=o_ts,
            close_ts=c_ts,
            o_rel=o_rel,
            h_rel=h_rel,
            l_rel=l_rel,
            c_rel=c_rel,
            c0=c0,
            atr14=atr14,
            atr60=atr60,
            smas=smas,
            symbol=symbol,
            timeframe=timeframe,
            tf_seconds=int(tf_seconds),
            tick=float(tick),
        )

    @classmethod
    def from_series(
        cls,
        series: OHLCVSeries,
        *,
        extra_periods: Sequence[int] = (),
    ) -> "SeriesFeatureCache":
        return cls.from_arrays(
            open_ts=series.open_ts,
            close_ts=series.close_ts,
            open_p=series.open,
            high_p=series.high,
            low_p=series.low,
            close_p=series.close,
            extra_periods=extra_periods,
            symbol=series.symbol,
            timeframe=series.timeframe,
            tf_seconds=series.tf_seconds,
            tick=float(series.cost_spec.tick),
        )

    def get_sma(self, period: int) -> np.ndarray:
        p = int(period)
        arr = self.smas.get(p)
        if arr is None:
            arr = _exact_rolling_mean(self.c_rel, p)
            self.smas[p] = arr
        return arr


@dataclass
class UpperSeriesCache:
    """Strictly-causal upper-TF cache for P2 (`upper_tf_closed_candle_score`) & P4."""

    open_ts: np.ndarray
    close_ts: np.ndarray
    o_rel: np.ndarray
    h_rel: np.ndarray
    l_rel: np.ndarray
    c_rel: np.ndarray
    atr14: np.ndarray
    sma10: np.ndarray
    timeframe: str = ""

    @property
    def n(self) -> int:
        return int(self.c_rel.shape[0])

    @classmethod
    def from_arrays(
        cls,
        *,
        open_ts: np.ndarray,
        close_ts: np.ndarray,
        open_p: np.ndarray,
        high_p: np.ndarray,
        low_p: np.ndarray,
        close_p: np.ndarray,
        timeframe: str = "",
    ) -> "UpperSeriesCache":
        o = np.asarray(open_p, dtype=np.float64)
        h = np.asarray(high_p, dtype=np.float64)
        l = np.asarray(low_p, dtype=np.float64)
        c = np.asarray(close_p, dtype=np.float64)
        c0 = float(c[0]) if c.size > 0 else 0.0
        o_rel, h_rel, l_rel, c_rel = o - c0, h - c0, l - c0, c - c0
        tr = _compute_true_range(h_rel, l_rel, c_rel)
        return cls(
            open_ts=np.asarray(open_ts, dtype=np.int64),
            close_ts=np.asarray(close_ts, dtype=np.int64),
            o_rel=o_rel,
            h_rel=h_rel,
            l_rel=l_rel,
            c_rel=c_rel,
            atr14=_exact_rolling_mean(tr, 14),
            sma10=_exact_rolling_mean(c_rel, 10),
            timeframe=timeframe,
        )

    @classmethod
    def from_series(cls, series: OHLCVSeries) -> "UpperSeriesCache":
        return cls.from_arrays(
            open_ts=series.open_ts,
            close_ts=series.close_ts,
            open_p=series.open,
            high_p=series.high,
            low_p=series.low,
            close_p=series.close,
            timeframe=series.timeframe,
        )


@dataclass
class SubSeriesCache:
    """Strictly-causal sub-TF cache for P3 (`sub_tf_micro_stop_compression`) & P4."""

    open_ts: np.ndarray
    close_ts: np.ndarray
    o_rel: np.ndarray
    h_rel: np.ndarray
    l_rel: np.ndarray
    c_rel: np.ndarray
    atr14: np.ndarray
    sma5: np.ndarray
    sma20: np.ndarray
    timeframe: str = ""

    @property
    def n(self) -> int:
        return int(self.c_rel.shape[0])

    @classmethod
    def from_arrays(
        cls,
        *,
        open_ts: np.ndarray,
        close_ts: np.ndarray,
        open_p: np.ndarray,
        high_p: np.ndarray,
        low_p: np.ndarray,
        close_p: np.ndarray,
        timeframe: str = "",
    ) -> "SubSeriesCache":
        o = np.asarray(open_p, dtype=np.float64)
        h = np.asarray(high_p, dtype=np.float64)
        l = np.asarray(low_p, dtype=np.float64)
        c = np.asarray(close_p, dtype=np.float64)
        c0 = float(c[0]) if c.size > 0 else 0.0
        o_rel, h_rel, l_rel, c_rel = o - c0, h - c0, l - c0, c - c0
        tr = _compute_true_range(h_rel, l_rel, c_rel)
        return cls(
            open_ts=np.asarray(open_ts, dtype=np.int64),
            close_ts=np.asarray(close_ts, dtype=np.int64),
            o_rel=o_rel,
            h_rel=h_rel,
            l_rel=l_rel,
            c_rel=c_rel,
            atr14=_exact_rolling_mean(tr, 14),
            sma5=_exact_rolling_mean(c_rel, 5),
            sma20=_exact_rolling_mean(c_rel, 20),
            timeframe=timeframe,
        )

    @classmethod
    def from_series(cls, series: OHLCVSeries) -> "SubSeriesCache":
        return cls.from_arrays(
            open_ts=series.open_ts,
            close_ts=series.close_ts,
            open_p=series.open,
            high_p=series.high,
            low_p=series.low,
            close_p=series.close,
            timeframe=series.timeframe,
        )


def compute_wide_context_18d(
    cache: SeriesFeatureCache,
    t_star: int,
    sgn: int,
    fms: tuple[int, int, int] = (10, 20, 35),
    *,
    volume_oi_hook: bool = False,
) -> np.ndarray:
    """Compute the exact 18-dimensional pure-OHLC triple-horizon feature vector at bar `t_star`.

    - `sgn` must be `+1` (long) or `-1` (short).
    - `volume_oi_hook` is physically locked to `False` in the cross-market core.
    - Reads ONLY indices `<= t_star` (zero future lookahead).
    - Exact affine mirror symmetry (`P' = K - P, sgn' = -sgn`) and positive scale invariance
      (`P' = alpha * P, alpha > 0`) to `< 1e-10`.
    """
    if volume_oi_hook:
        raise ValueError("volume_oi_hook=True is forbidden in v6.0.2 pure-OHLC cross-market core.")
    s_i = int(sgn)
    if s_i not in (-1, 1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")
    t = int(t_star)
    if t < 0 or t >= cache.n:
        raise IndexError(f"t_star={t} out of bounds for series length {cache.n}")

    f_p, m_p, s_p = int(fms[0]), int(fms[1]), int(fms[2])
    d = float(s_i)

    # Directed origin-shifted arrays sliced strictly <= t
    end = t + 1
    o_s_t = d * float(cache.o_rel[t])
    c_s_t = d * float(cache.c_rel[t])
    if s_i == 1:
        h_s_t = float(cache.h_rel[t])
        l_s_t = float(cache.l_rel[t])
    else:
        h_s_t = -float(cache.l_rel[t])
        l_s_t = -float(cache.h_rel[t])

    atr14_arr = cache.atr14
    a_t = float(atr14_arr[t])
    if not np.isfinite(a_t) or a_t <= 0.0:
        # Degenerate zero-range flat prefix fallback (still scale-invariant)
        a_t = max(float(np.nanmedian(atr14_arr[:end])), 1e-12)
    a_eps = max(1e-12 * a_t, 1e-30)
    tie_tol = 1e-10 * a_t

    mf_raw = cache.get_sma(f_p)
    mm_raw = cache.get_sma(m_p)
    ms_raw = cache.get_sma(s_p)
    m60_raw = cache.get_sma(60)
    m120_raw = cache.get_sma(120)
    m168_raw = cache.get_sma(168)
    m250_raw = cache.get_sma(250)

    # Helpers reading strictly <= t in directed coordinates
    mf_t = d * float(mf_raw[t])
    mm_t = d * float(mm_raw[t])
    ms_t = d * float(ms_raw[t])
    mf_t1 = d * float(mf_raw[max(0, t - 1)])
    mf_t2 = d * float(mf_raw[max(0, t - 2)])
    mf_t3 = d * float(mf_raw[max(0, t - 3)])
    mm_t3 = d * float(mm_raw[max(0, t - 3)])
    ms_t3 = d * float(ms_raw[max(0, t - 3)])

    # ---------------- Block I: Local dynamic geometry (6D) ----------------
    # 1. f_slope_norm
    f1 = _clip_f((mf_t - mf_t1) / a_t, -6.0, 6.0)

    # 2. f_curv_norm
    f2 = _clip_f(((mf_t - mf_t1) - (mf_t2 - mf_t3)) / a_t, -6.0, 6.0)

    # 3. fm_gap_norm
    fm_gap_now = mf_t - mm_t
    f3 = _clip_f(fm_gap_now / a_t, -6.0, 6.0)

    # 4. fm_shrink_ratio (clipped to [-1.0, 1.5])
    w_pb = max(12, 2 * f_p)
    pb_lo = max(0, t - w_pb)
    if t > pb_lo:
        gap_hist = d * (mf_raw[pb_lo:t] - mm_raw[pb_lo:t])
        g_max = float(np.max(gap_hist))
    else:
        g_max = fm_gap_now
    f4 = _clip_f(fm_gap_now / max(g_max, 0.25 * a_t), -1.0, 1.5)

    # 5. fan_order_score
    f5 = _clip_f(
        (mm_t - ms_t) / a_t + 0.5 * ((mm_t - mm_t3) + (ms_t - ms_t3)) / (3.0 * a_t),
        -6.0,
        6.0,
    )

    # 6. k_trigger_quality
    f6 = _clip_f(_directed_candle_score(o_s_t, h_s_t, l_s_t, c_s_t, a_t), -6.0, 6.0)

    # ---------------- Block II: Lookback memory (6D) ----------------
    # 7. trend_age_log: consecutive bars backwards from t with M_m[k] > M_s[k], capped at 200
    age_lo = max(0, t - 199)
    mm_ms_seg = d * (mm_raw[age_lo:end] - ms_raw[age_lo:end])
    l_age = 0
    for idx_b in range(mm_ms_seg.shape[0] - 1, -1, -1):
        if float(mm_ms_seg[idx_b]) > tie_tol:
            l_age += 1
        else:
            break
    f7 = _clip_f(float(np.log1p(float(l_age) / float(max(m_p, 1)))), 0.0, 6.0)

    # 8. pullback_wave_ord: independent pullback-resume turns in [t - l_age, t], clipped [0, 6]
    wave_cnt = 0
    if l_age >= 3:
        w_start = max(1, t - l_age)
        mf_seg = d * mf_raw[w_start - 1 : end]
        mm_seg = d * mm_raw[w_start - 1 : end]
        dmf = np.diff(mf_seg)  # length = end - w_start, aligns with k = w_start .. t
        gaps = mf_seg[1:] - mm_seg[1:]
        last_wave_pos = -999
        seen_neg = False
        peak_gap_since_wave = max(float(gaps[0]), 0.0) if gaps.size > 0 else 0.0
        min_gap_in_dip = peak_gap_since_wave
        for pos in range(dmf.shape[0]):
            g_cur = float(gaps[pos])
            if not seen_neg:
                if g_cur > peak_gap_since_wave:
                    peak_gap_since_wave = g_cur
            else:
                if g_cur < min_gap_in_dip:
                    min_gap_in_dip = g_cur
            d_val = float(dmf[pos])
            if d_val <= tie_tol:
                if not seen_neg:
                    seen_neg = True
                    min_gap_in_dip = g_cur
            elif seen_neg and d_val > tie_tol:
                # Check >= 3 bars spacing and >= 20% gap contraction from recent peak
                denom_g = max(peak_gap_since_wave, 0.25 * a_t)
                shrink_frac = (peak_gap_since_wave - min_gap_in_dip) / denom_g
                if (pos - last_wave_pos) >= 3 and (shrink_frac >= 0.20 - 1e-12 or min_gap_in_dip <= tie_tol):
                    wave_cnt += 1
                    last_wave_pos = pos
                    peak_gap_since_wave = max(g_cur, 0.0)
                    min_gap_in_dip = peak_gap_since_wave
                seen_neg = False
    f8 = float(min(6, max(0, wave_cnt)))

    # 9. cum_excursion_atr
    exc_span = min(max(l_age, 1), 120)
    exc_lo = max(0, t - exc_span)
    if s_i == 1:
        l_min_exc = float(np.min(cache.l_rel[exc_lo:end]))
    else:
        l_min_exc = float(np.min(-cache.h_rel[exc_lo:end]))
    f9 = _clip_f((c_s_t - l_min_exc) / a_t, -6.0, 6.0)

    # 10. pre_break_comp_ratio
    band_now = abs(mf_t - ms_t) + abs(mm_t - ms_t)
    ratio_now = band_now / a_t
    if l_age <= 80:
        t_start = max(0, t - l_age)
        pre_hi = t_start
        pre_lo = max(0, t_start - 30)
        if pre_hi <= pre_lo:
            pre_lo = max(0, t - 30)
            pre_hi = max(pre_lo + 1, t)
    else:
        pre_lo = max(0, t - 90)
        pre_hi = max(pre_lo + 1, t - 30)
    band_pre_arr = np.abs(mf_raw[pre_lo:pre_hi] - ms_raw[pre_lo:pre_hi]) + np.abs(
        mm_raw[pre_lo:pre_hi] - ms_raw[pre_lo:pre_hi]
    )
    a_pre_mean = max(float(np.mean(atr14_arr[pre_lo:pre_hi])), a_eps)
    ratio_pre = float(np.mean(band_pre_arr)) / a_pre_mean
    f10 = _clip_f(float(np.log(max(ratio_now, 1e-6) / (ratio_pre + 0.1))), -6.0, 6.0)

    # 11. pullback_depth_ratio & 12. pullback_speed_asym
    pk_lo = max(0, t - w_pb)
    if s_i == 1:
        h_pk_win = cache.h_rel[pk_lo:end]
        l_all_src = cache.l_rel
    else:
        h_pk_win = -cache.l_rel[pk_lo:end]
        l_all_src = -cache.h_rel
    rel_pk_idx = int(np.argmax(h_pk_win))
    t_pk = pk_lo + rel_pk_idx
    h_peak = float(h_pk_win[rel_pk_idx])

    base_lo = max(0, t_pk - 3 * m_p)
    l_base_win = l_all_src[base_lo : t_pk + 1]
    rel_base_idx = int(np.argmin(l_base_win))
    t_base = base_lo + rel_base_idx
    l_base = float(l_base_win[rel_base_idx])

    l_dip_win = l_all_src[t_pk:end]
    l_dip = float(np.min(l_dip_win))

    imp_amp = max(h_peak - l_base, 0.5 * a_t)
    f11 = _clip_f((h_peak - l_dip) / imp_amp, 0.0, 2.0)

    v_imp = max(0.0, h_peak - l_base) / float(max(t_pk - t_base, 1))
    v_pb = max(0.0, h_peak - l_dip) / float(max(t - t_pk, 1))
    f12 = _clip_f(float(np.log((v_imp + 0.05 * a_t) / (v_pb + 0.05 * a_t))), -6.0, 6.0)

    # ---------------- Block III: Macro MA & Space Wall (6D) ----------------
    m60_t = d * float(m60_raw[t])
    m60_t10 = d * float(m60_raw[max(0, t - 10)])
    m120_t = d * float(m120_raw[t])
    m168_t = d * float(m168_raw[t])
    m168_t20 = d * float(m168_raw[max(0, t - 20)])
    m250_t = d * float(m250_raw[t])

    # 13. htf1_trend_align
    f13 = _clip_f((m60_t - m120_t) / a_t + 0.5 * (m60_t - m60_t10) / a_t, -6.0, 6.0)

    # 14. htf2_trend_align
    f14 = _clip_f((m120_t - m250_t) / a_t + 0.5 * (m168_t - m168_t20) / a_t, -6.0, 6.0)

    # 15. dist_to_macro_ma_wall_atr [0.0, 8.0]
    ahead_ma_dists = [(mv - c_s_t) / a_t for mv in (m60_t, m120_t, m168_t, m250_t) if mv > c_s_t + tie_tol]
    f15 = _clip_f(min(ahead_ma_dists), 0.0, 8.0) if ahead_ma_dists else 8.0

    # 16. dist_to_swing_wall_atr [0.0, 8.0]: 5-bar local swing highs in [t-180, t-5]
    # Note: for k <= t - 5, k + 2 <= t - 3 < t, strictly causal!
    sw_lo = max(2, t - 180)
    sw_hi = t - 5  # inclusive
    if sw_hi >= sw_lo:
        if s_i == 1:
            h_sw_src = cache.h_rel[sw_lo - 2 : sw_hi + 3]
        else:
            h_sw_src = -cache.l_rel[sw_lo - 2 : sw_hi + 3]
        center = h_sw_src[2:-2]
        nbr_max = np.maximum(
            np.maximum(h_sw_src[0:-4], h_sw_src[1:-3]),
            np.maximum(h_sw_src[3:-1], h_sw_src[4:]),
        )
        is_sw = center >= nbr_max - tie_tol
        ahead_sw = center[is_sw & (center > c_s_t + tie_tol)]
        f16 = _clip_f(float(np.min(ahead_sw - c_s_t)) / a_t, 0.0, 8.0) if ahead_sw.size > 0 else 8.0
    else:
        f16 = 8.0

    # 17. htf_extension_z
    atr60_t = max(float(cache.atr60[t]), a_eps)
    f17 = _clip_f((c_s_t - m120_t) / atr60_t, -6.0, 6.0)

    # 18. macro_vol_regime_pct [0.0, 1.0]: empirical percentile rank of ATR14[t] over past 250 bars.
    # Uses raw ATR14 (rather than ATR14/C) so it preserves EXACT affine reflection symmetry P' = K - P
    # AND exact positive scale invariance P' = alpha * P (< 1e-10) while capturing identical vol regime.
    vol_lo = max(0, t - 249)
    a_win = atr14_arr[vol_lo:end]
    n_vol = a_win.shape[0]
    if n_vol <= 1:
        f18 = 0.5
    else:
        v_tol = max(1e-9 * float(np.median(a_win)), 1e-30)
        n_less = int(np.sum(a_win < a_t - v_tol))
        n_eq = int(np.sum(np.abs(a_win - a_t) <= v_tol))
        f18 = _clip_f((n_less + 0.5 * max(0, n_eq - 1)) / float(n_vol - 1), 0.0, 1.0)

    return np.array(
        [
            f1, f2, f3, f4, f5, f6,
            f7, f8, f9, f10, f11, f12,
            f13, f14, f15, f16, f17, f18,
        ],
        dtype=np.float64,
    )


def compute_cross_tf_probes_4d(
    cache: SeriesFeatureCache,
    t_star: int,
    sgn: int,
    fms: tuple[int, int, int] = (10, 20, 35),
    *,
    upper_cache: UpperSeriesCache | None = None,
    sub_cache: SubSeriesCache | None = None,
    volume_oi_hook: bool = False,
) -> tuple[np.ndarray, dict[str, bool]]:
    """Compute the 4 pure-OHLC cross-TF / 500-bar diagnostic probes (`P1 ~ P4`) at `t_star`.

    Strict closed-bar causality lock (`UT-11`):
    - `P2` & `P4` upper component ONLY read upper bars with `upper.close_ts <= cache.close_ts[t_star]`.
    - `P3` & `P4` sub component ONLY read sub-bars with `sub.close_ts <= cache.close_ts[t_star]`.
    """
    if volume_oi_hook:
        raise ValueError("volume_oi_hook=True is forbidden in v6.0.2 pure-OHLC probes.")
    s_i = int(sgn)
    if s_i not in (-1, 1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")
    t = int(t_star)
    if t < 0 or t >= cache.n:
        raise IndexError(f"t_star={t} out of bounds for series length {cache.n}")

    d = float(s_i)
    t_open_star = int(cache.open_ts[t])
    t_close_star = int(cache.close_ts[t])
    c_s_t = d * float(cache.c_rel[t])
    a_t = float(cache.atr14[t])
    if not np.isfinite(a_t) or a_t <= 0.0:
        a_t = max(float(np.nanmedian(cache.atr14[: t + 1])), 1e-12)
    a_eps = max(1e-12 * a_t, 1e-30)
    atr60_t = max(float(cache.atr60[t]), a_eps)

    # ---------------- P1: lookback500_neckline_pos [-3.0, +3.0] ----------------
    p1_available = False
    p1 = 0.0
    p1_hi = t - 20  # exclusive upper index is t - 19, i.e. inclusive [t-500, t-20]
    if p1_hi >= 220:  # >= 240 total bars prior to t* ([0..t-20] has >= 221 bars, t >= 240)
        p1_lo = max(0, t - 500)
        if s_i == 1:
            h_win = cache.h_rel[p1_lo : p1_hi + 1]
            l_win = cache.l_rel[p1_lo : p1_hi + 1]
        else:
            h_win = -cache.l_rel[p1_lo : p1_hi + 1]
            l_win = -cache.h_rel[p1_lo : p1_hi + 1]
        q85_h = float(np.percentile(h_win, 85.0))
        q15_l = float(np.percentile(l_win, 15.0))
        denom = max(q85_h - q15_l, atr60_t, a_eps)
        p1 = _clip_f((c_s_t - q85_h) / denom, -3.0, 3.0)
        p1_available = True

    # ---------------- P2: upper_tf_closed_candle_score ----------------
    p2_available = False
    p2 = 0.0
    s_up: float | None = None
    if upper_cache is not None and upper_cache.n > 0:
        # STRICT CLOSED UPPER-BAR LOCK: upper.close_ts[u] <= t_close_star
        u_idx = int(np.searchsorted(upper_cache.close_ts, t_close_star, side="right")) - 1
        if u_idx >= 0:
            p2_available = True
            ou = d * float(upper_cache.o_rel[u_idx])
            cu = d * float(upper_cache.c_rel[u_idx])
            if s_i == 1:
                hu = float(upper_cache.h_rel[u_idx])
                lu = float(upper_cache.l_rel[u_idx])
            else:
                hu = -float(upper_cache.l_rel[u_idx])
                lu = -float(upper_cache.h_rel[u_idx])
            au = float(upper_cache.atr14[u_idx])
            if not np.isfinite(au) or au <= 0.0:
                au = max(float(np.nanmedian(upper_cache.atr14[: u_idx + 1])), 1e-12)
            p2 = _clip_f(_directed_candle_score(ou, hu, lu, cu, au), -3.0, 3.0)
            if u_idx >= 1:
                m10_now = d * float(upper_cache.sma10[u_idx])
                m10_prev = d * float(upper_cache.sma10[u_idx - 1])
                s_up = float(np.tanh((m10_now - m10_prev) / max(au, 1e-30)))

    # ---------------- P3: sub_tf_micro_stop_compression [-3.0, +3.0] ----------------
    p3_available = False
    p3 = 0.0
    s_sub: float | None = None
    if sub_cache is not None and sub_cache.n > 0:
        # STRICT CLOSED SUB-BAR LOCK: sub.close_ts[:sub_hi] <= t_close_star
        sub_hi = int(np.searchsorted(sub_cache.close_ts, t_close_star, side="right"))
        if sub_hi >= 3 and int(sub_cache.close_ts[sub_hi - 1]) >= t_open_star:
            sub_lo_par = int(np.searchsorted(sub_cache.open_ts[:sub_hi], t_open_star, side="left"))
            if sub_lo_par < sub_hi:
                p3_available = True
                # Find last micro directional turn in sub-TF inside parent bar (using sub SMA5)
                c_last_s = d * float(sub_cache.c_rel[sub_hi - 1])
                if s_i == 1:
                    l_sub_s = sub_cache.l_rel
                else:
                    l_sub_s = -sub_cache.h_rel
                m5_s = d * sub_cache.sma5
                sub_tol = 1e-10 * a_t
                turn_k = sub_lo_par
                for k in range(sub_hi - 1, max(sub_lo_par, 2) - 1, -1):
                    d_now = float(m5_s[k] - m5_s[k - 1])
                    d_prev = float(m5_s[k - 1] - m5_s[k - 2])
                    if d_now > sub_tol and d_prev <= sub_tol:
                        turn_k = k
                        break
                micro_lo = max(sub_lo_par, turn_k - 2)
                micro_low = float(np.min(l_sub_s[micro_lo:sub_hi]))
                r_micro = max(c_last_s - micro_low, 0.0)
                p3 = _clip_f(float(np.log(a_t / max(r_micro, 0.15 * a_t))), -3.0, 3.0)

                if sub_hi >= 2:
                    a_sub = float(sub_cache.atr14[sub_hi - 1])
                    if not np.isfinite(a_sub) or a_sub <= 0.0:
                        a_sub = max(float(np.nanmedian(sub_cache.atr14[:sub_hi])), 1e-12)
                    m20_now = d * float(sub_cache.sma20[sub_hi - 1])
                    m20_prev = d * float(sub_cache.sma20[sub_hi - 2])
                    s_sub = float(np.tanh((m20_now - m20_prev) / max(a_sub, 1e-30)))

    # ---------------- P4: triad_tf_slope_coherence [-1.0, +1.0] ----------------
    m_p = int(fms[1])
    mm_raw = cache.get_sma(m_p)
    mm_now = d * float(mm_raw[t])
    mm_prev = d * float(mm_raw[max(0, t - 1)])
    s_mid = float(np.tanh((mm_now - mm_prev) / max(a_t, 1e-30)))

    comps = [s_mid]
    if s_up is not None:
        comps.append(s_up)
    if s_sub is not None:
        comps.append(s_sub)
    p4 = _clip_f(float(np.mean(comps)), -1.0, 1.0)
    p4_available = bool(s_up is not None or s_sub is not None)

    flags = {
        "p1_available": p1_available,
        "p2_available": p2_available,
        "p3_available": p3_available,
        "p4_available": p4_available,
        "sub_tf_available": p3_available,
        "upper_tf_available": p2_available,
    }
    return np.array([p1, p2, p3, p4], dtype=np.float64), flags


def compute_wide_and_probes_22d(
    cache: SeriesFeatureCache,
    t_star: int,
    sgn: int,
    fms: tuple[int, int, int] = (10, 20, 35),
    *,
    upper_cache: UpperSeriesCache | None = None,
    sub_cache: SubSeriesCache | None = None,
    volume_oi_hook: bool = False,
) -> tuple[np.ndarray, np.ndarray, dict[str, bool]]:
    """Compute both 18D core features and 4D cross-TF/500-bar probes at `t_star`."""
    x18 = compute_wide_context_18d(cache, t_star, sgn, fms=fms, volume_oi_hook=volume_oi_hook)
    p4, flags = compute_cross_tf_probes_4d(
        cache,
        t_star,
        sgn,
        fms=fms,
        upper_cache=upper_cache,
        sub_cache=sub_cache,
        volume_oi_hook=volume_oi_hook,
    )
    return x18, p4, flags


# ==============================================================================
# SOP v3.1: Real-Time 32-Dimensional Causal Process Trajectory Engine (Contract B)
# ==============================================================================

TRAJECTORY_8_REL_OFFSETS: tuple[float, ...] = (
    -1.00,
    -0.75,
    -0.54,
    -0.38,
    -0.23,
    -0.125,
    -0.0625,
    0.0,
)

TRAJECTORY_4_CURVE_NAMES: tuple[str, ...] = (
    "fast_vel_scaled_atr",
    "fm_gap_atr",
    "ms_corridor_atr",
    "slow_spine_vel_scaled_atr",
)

_TRAJ_WINDOW_MAP: dict[tuple[int, int, int], int] = {
    (5, 10, 20): 48,
    (10, 20, 35): 84,
    (20, 35, 50): 120,
    (35, 50, 60): 144,
}

_TRAJ_CURVE_WEIGHTS: np.ndarray = np.array([0.25, 0.25, 0.25, 0.25], dtype=np.float64)
_TRAJ_TIME_WEIGHTS: np.ndarray = np.array(
    [0.06, 0.08, 0.10, 0.12, 0.14, 0.15, 0.17, 0.18],
    dtype=np.float64,
)
_TRAJ_DT_WEIGHTS: np.ndarray = np.array(
    [0.08, 0.10, 0.12, 0.14, 0.16, 0.18, 0.22],
    dtype=np.float64,
)


def resolve_trajectory_window_bars(fms: tuple[int, int, int]) -> int:
    """Resolve wide-angle pre-anchor trajectory window `W` (bars) for any 3-line scale `(f, m, s)`."""
    s_p = float(int(fms[2]))
    return int(np.clip(round(2.4 * s_p), 48, 144))


def compute_process_trajectory_32d(
    cache: SeriesFeatureCache,
    t_star: int,
    sgn: int,
    fms: tuple[int, int, int] = (10, 20, 35),
    *,
    volume_oi_hook: bool = False,
) -> np.ndarray:
    """Compute strictly-causal 32D pure-OHLC wide-angle process trajectory `(4 curves x 8 offsets)` at `t_star`.

    Invariants:
    - Pure OHLC (`volume_oi_hook=True` raises `ValueError`).
    - Strictly causal: reads ZERO bars with index `> t_star` (`t_star + 1` mutation delta == `0.0`).
    - Exact affine mirror symmetry (`P' = K - P, sgn' = -sgn`) and positive scale invariance
      (`P'' = alpha * P, alpha > 0`) to `< 1e-12`.
    """
    if volume_oi_hook:
        raise ValueError("volume_oi_hook=True is forbidden in SOP v3.1 pure-OHLC trajectory engine.")
    s_i = int(sgn)
    if s_i not in (-1, 1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")
    t = int(t_star)
    if t < 0 or t >= cache.n:
        raise IndexError(f"t_star={t} out of bounds for series length {cache.n}")

    f_p, m_p, s_p = int(fms[0]), int(fms[1]), int(fms[2])
    d = float(s_i)
    w_bars = resolve_trajectory_window_bars((f_p, m_p, s_p))

    atr14_arr = cache.atr14
    a_t = float(atr14_arr[t])
    if not np.isfinite(a_t) or a_t <= 0.0:
        a_t = max(float(np.nanmedian(atr14_arr[: t + 1])), 1e-12)

    mf = cache.get_sma(f_p)
    mm = cache.get_sma(m_p)
    ms = cache.get_sma(s_p)
    sqrt_f = math.sqrt(float(max(f_p, 1)))
    sqrt_s = math.sqrt(float(max(s_p, 1)))

    mat = np.empty((4, 8), dtype=np.float64)
    for j, r in enumerate(TRAJECTORY_8_REL_OFFSETS):
        k = max(0, min(t, t + int(round(r * float(w_bars)))))
        k_prev1 = max(0, k - 1)
        k_prev3 = max(0, k - 3)
        mf_k = float(mf[k])
        mf_k1 = float(mf[k_prev1])
        mm_k = float(mm[k])
        ms_k = float(ms[k])
        ms_k3 = float(ms[k_prev3])

        mat[0, j] = _clip_f(d * sqrt_f * (mf_k - mf_k1) / a_t, -6.0, 6.0)
        mat[1, j] = _clip_f(d * (mf_k - mm_k) / a_t, -8.0, 8.0)
        mat[2, j] = _clip_f(d * (mm_k - ms_k) / a_t, -8.0, 8.0)
        mat[3, j] = _clip_f(d * sqrt_s * (ms_k - ms_k3) / (3.0 * a_t), -6.0, 6.0)

    return mat.reshape(32)


def summarize_trajectory_derivatives(traj_32: np.ndarray) -> dict[str, float]:
    """Derive 3 continuous dimensionless summary metrics from a 32D wide-angle process trajectory
    for Stage-2 Watershed Analysis (Panel 3) and L2 First-Knife distillation."""
    mat = np.asarray(traj_32, dtype=np.float64).reshape(4, 8)
    fm_gap = mat[1]
    ms_corridor = mat[2]
    slow_spine_vel = mat[3]

    # 1. Fast-mid cohesion / hugging persistence over the 8-point trajectory (in (0, 1])
    cohesion = float(np.sum(_TRAJ_TIME_WEIGHTS * np.exp(-np.abs(fm_gap))))
    # 2. Slow-MA spine velocity smoothness (penalizes erratic jerks/stalls, in (0, 1])
    slope_jerk = float(np.mean(np.abs(np.diff(slow_spine_vel))))
    slope_disp = float(np.std(slow_spine_vel))
    smoothness = float(1.0 / (1.0 + slope_jerk + 0.5 * slope_disp))
    # 3. Mid-slow corridor adherence / stability over the wide-angle window (in (0, 1])
    slow_adherence = float(1.0 / (1.0 + float(np.sum(_TRAJ_TIME_WEIGHTS * np.abs(ms_corridor)))))

    return {
        "traj_cohesion_duration": float(cohesion),
        "traj_slope_smoothness": float(smoothness),
        "traj_slow_adherence": float(slow_adherence),
    }


def process_trajectory_distance(
    traj_a: np.ndarray,
    traj_b: np.ndarray,
    *,
    allow_elastic_band1: bool = False,
    return_components: bool = False,
) -> float | dict[str, float]:
    """Composite shape + first-difference rhythm distance between two 32D process trajectories.

    `D_traj = 0.55 * D_shape + 0.45 * D_rhythm`, bounded in `[0, 1)`.
    Penalizes vertical spike/crash false endpoint matches via first-difference rhythm mismatch.
    """
    A = np.asarray(traj_a, dtype=np.float64).reshape(4, 8)
    B = np.asarray(traj_b, dtype=np.float64).reshape(4, 8)

    if not allow_elastic_band1:
        d_s = float(np.sum(_TRAJ_CURVE_WEIGHTS[:, None] * _TRAJ_TIME_WEIGHTS[None, :] * np.abs(A - B)))
    else:
        # Lock endpoints j=0 and j=7 (t*), allow symmetric band=1 micro-elastic alignment on j=1..6
        d_s = 0.0
        for j in range(8):
            if j == 0 or j == 7:
                step_cost = float(np.sum(_TRAJ_CURVE_WEIGHTS * np.abs(A[:, j] - B[:, j])))
            else:
                c_ab = min(
                    float(np.sum(_TRAJ_CURVE_WEIGHTS * np.abs(A[:, j] - B[:, j + dj]))) + 0.05 * abs(dj)
                    for dj in (-1, 0, 1)
                )
                c_ba = min(
                    float(np.sum(_TRAJ_CURVE_WEIGHTS * np.abs(B[:, j] - A[:, j + dj]))) + 0.05 * abs(dj)
                    for dj in (-1, 0, 1)
                )
                step_cost = 0.5 * (c_ab + c_ba)
            d_s += float(_TRAJ_TIME_WEIGHTS[j]) * step_cost

    d_shape = float(d_s / (d_s + 0.90)) if d_s > 0.0 else 0.0

    dA = np.diff(A, axis=1)  # shape (4, 7)
    dB = np.diff(B, axis=1)  # shape (4, 7)
    diff_abs = np.abs(dA - dB)
    w_mean_dt = float(np.sum(_TRAJ_CURVE_WEIGHTS[:, None] * _TRAJ_DT_WEIGHTS[None, :] * diff_abs))
    w_max_dt = float(np.sum(_TRAJ_CURVE_WEIGHTS * np.max(diff_abs, axis=1)))
    r_raw = 0.65 * w_mean_dt + 0.35 * w_max_dt
    d_rhythm = float(r_raw / (r_raw + 0.65)) if r_raw > 0.0 else 0.0

    d_traj = float(0.55 * d_shape + 0.45 * d_rhythm)
    if return_components:
        return {
            "d_traj": d_traj,
            "d_shape": d_shape,
            "d_rhythm": d_rhythm,
        }
    return d_traj
