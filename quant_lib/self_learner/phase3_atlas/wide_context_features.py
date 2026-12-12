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
from typing import Any, Mapping, Sequence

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
    tr: np.ndarray | None = None

    @property
    def n(self) -> int:
        return int(self.c_rel.shape[0])

    def get_true_range(self) -> np.ndarray:
        if self.tr is None or self.tr.shape[0] != self.n:
            self.tr = _compute_true_range(self.h_rel, self.l_rel, self.c_rel)
        return self.tr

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
            tr=tr,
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
# SOP v3.4: Real-Time 84D (7x12) K-MA Coupled Dual-Scale Causal Trajectory Engine
# ==============================================================================

# Legacy constants retained for import backward compatibility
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

TRAJECTORY_7_CHANNEL_NAMES: tuple[str, ...] = (
    "k_to_fast_atr",
    "k_to_mid_atr",
    "wick_to_slow_min_atr",
    "fast_vel_scaled_atr",
    "fm_gap_atr",
    "ms_corridor_atr",
    "slow_spine_vel_scaled_atr",
)

TRAJECTORY_4_FAR_BLEND_FRACS: tuple[float, ...] = (1.00, 0.72, 0.45, 0.20)
TRAJECTORY_12_NEAR_FRACS: tuple[float, ...] = (
    -1.00,
    -0.80,
    -0.62,
    -0.46,
    -0.32,
    -0.20,
    -0.09,
    0.00,
)

TRAJECTORY_DIM: int = 84
TRAJECTORY_SHAPE: tuple[int, int] = (7, 12)

# Strictly equal-weight 7 orthogonal K-MA channels (sum = 1.0)
_TRAJ_CURVE_WEIGHTS: np.ndarray = np.full(7, 1.0 / 7.0, dtype=np.float64)
# Dual-scale 12-point temporal weights: 4 far points = 0.24, 8 near points = 0.76 (sum = 1.0)
_TRAJ_TIME_WEIGHTS: np.ndarray = np.array(
    [0.05, 0.06, 0.06, 0.07, 0.08, 0.08, 0.09, 0.09, 0.10, 0.10, 0.11, 0.11],
    dtype=np.float64,
)
# 11 first-difference rhythm weights: 3 far steps = 0.18, 8 near K-MA interaction steps = 0.82 (sum = 1.0)
_TRAJ_DT_WEIGHTS: np.ndarray = np.array(
    [0.06, 0.06, 0.06, 0.09, 0.09, 0.10, 0.10, 0.10, 0.11, 0.11, 0.12],
    dtype=np.float64,
)

# Combined Stage-1 distance weights (trajectory-dominant; 65:20:15 when anchor has positive FSM, 65:20 otherwise)
TRAJ_DOMINANT_W_TRAJ: float = 0.65
TRAJ_DOMINANT_W_WIDE: float = 0.20
TRAJ_DOMINANT_W_FSM: float = 0.15
TRAJ_NO_FSM_W_TRAJ: float = TRAJ_DOMINANT_W_TRAJ / (TRAJ_DOMINANT_W_TRAJ + TRAJ_DOMINANT_W_WIDE)
TRAJ_NO_FSM_W_WIDE: float = TRAJ_DOMINANT_W_WIDE / (TRAJ_DOMINANT_W_TRAJ + TRAJ_DOMINANT_W_WIDE)


def resolve_trajectory_window_bars(fms: tuple[int, int, int]) -> int:
    """Resolve wide-angle pre-anchor trajectory window `W` (bars) for any 3-line scale `(f, m, s)`."""
    s_p = float(int(fms[2]))
    return int(np.clip(round(2.4 * s_p), 48, 144))


def resolve_near_trajectory_window_bars(fms: tuple[int, int, int]) -> int:
    """Resolve near-end high-resolution K-MA interaction window `W_near` (bars) for any `(f, m, s)`."""
    w_bars = resolve_trajectory_window_bars(fms)
    m_p = float(int(fms[1]))
    return int(np.clip(round(1.2 * m_p), 12, w_bars // 2))


def resolve_dual_scale_trajectory_offsets(fms: tuple[int, int, int]) -> np.ndarray:
    """Return the 12 monotonic non-decreasing causal bar offsets (`<= 0`, ending at `0`) for `(f, m, s)`."""
    w_bars = resolve_trajectory_window_bars(fms)
    w_near = resolve_near_trajectory_window_bars(fms)
    far_span = float(w_bars - w_near)
    far_offsets = [
        -w_bars,
        -int(round(float(w_near) + 0.72 * far_span)),
        -int(round(float(w_near) + 0.45 * far_span)),
        -int(round(float(w_near) + 0.20 * far_span)),
    ]
    near_offsets = [int(round(r * float(w_near))) for r in TRAJECTORY_12_NEAR_FRACS]
    offs = np.array(far_offsets + near_offsets, dtype=np.int64)
    offs = np.minimum(offs, 0)
    offs = np.maximum.accumulate(offs)
    offs[0] = -w_bars
    offs[-1] = 0
    return offs


def resolve_dual_scale_trajectory_indices(t_star: int, fms: tuple[int, int, int]) -> np.ndarray:
    """Return 12 monotonic non-decreasing strictly causal bar indices `0 <= k_0 <= ... <= k_11 = t_star`."""
    t = int(t_star)
    if t < 0:
        raise IndexError(f"t_star={t} must be >= 0")
    offs = resolve_dual_scale_trajectory_offsets(fms)
    return np.clip(t + offs, 0, t).astype(np.int64)


def _resolve_causal_atr_at(atr14_arr: np.ndarray, t: int) -> float:
    a_t = float(atr14_arr[t])
    if not np.isfinite(a_t) or a_t <= 0.0:
        a_t = max(float(np.nanmedian(atr14_arr[: t + 1])), 1e-12)
    return a_t


def compute_process_trajectory_84d(
    cache: SeriesFeatureCache,
    t_star: int,
    sgn: int,
    fms: tuple[int, int, int] = (10, 20, 35),
    *,
    volume_oi_hook: bool = False,
) -> np.ndarray:
    """Compute strictly-causal 84D (`7 channels x 12 dual-scale phases`) K-MA coupled trajectory at `t_star`.

    Invariants:
    - 100% Pure OHLC (`volume_oi_hook=True` raises `ValueError`).
    - Universal across any valid `(f, m, s)` triad (zero scale hardcoding).
    - Strictly causal: reads ZERO bars with index `> t_star` (`t_star + 1` mutation delta == `0.0`).
    - Exact affine mirror symmetry (`P' = K - P, H' = K - L, L' = K - H, sgn' = -sgn`) and positive
      scale invariance (`P'' = alpha * P, alpha > 0`) to `< 1e-12`.
    """
    if volume_oi_hook:
        raise ValueError("volume_oi_hook=True is forbidden in pure-OHLC K-MA trajectory engine.")
    s_i = int(sgn)
    if s_i not in (-1, 1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")
    t = int(t_star)
    if t < 0 or t >= cache.n:
        raise IndexError(f"t_star={t} out of bounds for series length {cache.n}")

    f_p, m_p, s_p = int(fms[0]), int(fms[1]), int(fms[2])
    d = float(s_i)
    k_idx = resolve_dual_scale_trajectory_indices(t, (f_p, m_p, s_p))

    a_t = _resolve_causal_atr_at(cache.atr14, t)
    inv_a = 1.0 / a_t

    c_rel = cache.c_rel
    mf = cache.get_sma(f_p)
    mm = cache.get_sma(m_p)
    ms = cache.get_sma(s_p)

    # Directed adverse-wick clearance against slow MA (exact mirror invariant: (-ms) - (-l_rel) == l_rel - ms)
    wick_clear = (cache.l_rel - ms) if s_i == 1 else (ms - cache.h_rel)

    h_f = max(2, int(round(0.3 * float(f_p))))
    h_s = max(3, int(round(0.3 * float(s_p))))
    fast_vel_mult = float(np.sqrt(float(f_p))) / (float(h_f) * a_t)
    slow_vel_mult = float(np.sqrt(float(s_p))) / (float(h_s) * a_t)

    mat = np.empty((7, 12), dtype=np.float64)
    for j in range(12):
        kj = int(k_idx[j])
        c_k = float(c_rel[kj])
        mf_k = float(mf[kj])
        mm_k = float(mm[kj])
        ms_k = float(ms[kj])

        # Ch0: k_to_fast_atr
        mat[0, j] = _clip_f(d * (c_k - mf_k) * inv_a, -8.0, 8.0)
        # Ch1: k_to_mid_atr
        mat[1, j] = _clip_f(d * (c_k - mm_k) * inv_a, -8.0, 8.0)
        # Ch2: wick_to_slow_min_atr over [k_0, k_0] for j=0, else (k_{j-1}, k_j] (or [k_j, k_j] if equal)
        if j == 0:
            w_min = float(wick_clear[kj])
        else:
            k_prev = int(k_idx[j - 1])
            if kj > k_prev:
                w_min = float(np.min(wick_clear[k_prev + 1 : kj + 1]))
            else:
                w_min = float(wick_clear[kj])
        mat[2, j] = _clip_f(w_min * inv_a, -8.0, 8.0)
        # Ch3: fast_vel_scaled_atr
        kf_prev = max(0, kj - h_f)
        mat[3, j] = _clip_f(d * (mf_k - float(mf[kf_prev])) * fast_vel_mult, -6.0, 6.0)
        # Ch4: fm_gap_atr
        mat[4, j] = _clip_f(d * (mf_k - mm_k) * inv_a, -8.0, 8.0)
        # Ch5: ms_corridor_atr
        mat[5, j] = _clip_f(d * (mm_k - ms_k) * inv_a, -8.0, 8.0)
        # Ch6: slow_spine_vel_scaled_atr
        ks_prev = max(0, kj - h_s)
        mat[6, j] = _clip_f(d * (ms_k - float(ms[ks_prev])) * slow_vel_mult, -6.0, 6.0)

    return mat.reshape(84)


def compute_process_trajectory_32d(
    cache: SeriesFeatureCache,
    t_star: int,
    sgn: int,
    fms: tuple[int, int, int] = (10, 20, 35),
    *,
    volume_oi_hook: bool = False,
) -> np.ndarray:
    """Backward-compatible wrapper returning the upgraded 84D (`7 x 12`) K-MA dual-scale trajectory."""
    return compute_process_trajectory_84d(cache, t_star, sgn, fms=fms, volume_oi_hook=volume_oi_hook)


def compute_process_trajectory_84d_batch(
    cache: SeriesFeatureCache,
    bar_indices: Sequence[int] | np.ndarray,
    sgns: Sequence[int] | np.ndarray,
    fms: tuple[int, int, int] = (10, 20, 35),
    *,
    volume_oi_hook: bool = False,
) -> np.ndarray:
    """Vectorized batch extractor of 84D (`7 x 12`) K-MA dual-scale trajectories for one `SeriesFeatureCache`.

    Produces bit-exact parity (`< 1e-13`) with `compute_process_trajectory_84d`.
    """
    if volume_oi_hook:
        raise ValueError("volume_oi_hook=True is forbidden in pure-OHLC K-MA trajectory engine.")
    b_arr = np.asarray(bar_indices, dtype=np.int64)
    s_arr = np.asarray(sgns, dtype=np.int64)
    n_q = int(b_arr.size)
    if n_q == 0:
        return np.zeros((0, 84), dtype=np.float64)
    if s_arr.size != n_q:
        raise ValueError(f"bar_indices length ({n_q}) != sgns length ({s_arr.size})")

    f_p, m_p, s_p = int(fms[0]), int(fms[1]), int(fms[2])
    offs = resolve_dual_scale_trajectory_offsets((f_p, m_p, s_p))  # (12,)
    w_bars = int(-offs[0])
    h_f = max(2, int(round(0.3 * float(f_p))))
    h_s = max(3, int(round(0.3 * float(s_p))))
    min_fast_bar = w_bars + max(h_f, h_s)

    atr_q = cache.atr14[b_arr].astype(np.float64)
    fast_mask = (b_arr >= min_fast_bar) & np.isfinite(atr_q) & (atr_q > 0.0) & ((s_arr == 1) | (s_arr == -1))

    out = np.empty((n_q, 7, 12), dtype=np.float64)
    fast_pos = np.flatnonzero(fast_mask)
    if fast_pos.size > 0:
        bf = b_arr[fast_pos]  # (Nf,)
        sf = s_arr[fast_pos]
        df = sf.astype(np.float64)[:, None]  # (Nf, 1)
        af = atr_q[fast_pos]  # (Nf,)
        inv_af = (1.0 / af)[:, None]  # (Nf, 1)

        k_mat = bf[:, None] + offs[None, :]  # (Nf, 12), all >= max(h_f, h_s)
        c_rel = cache.c_rel
        mf = cache.get_sma(f_p)
        mm = cache.get_sma(m_p)
        ms = cache.get_sma(s_p)

        c_k = c_rel[k_mat]
        mf_k = mf[k_mat]
        mm_k = mm[k_mat]
        ms_k = ms[k_mat]

        out[fast_pos, 0, :] = np.clip(df * (c_k - mf_k) * inv_af, -8.0, 8.0)
        out[fast_pos, 1, :] = np.clip(df * (c_k - mm_k) * inv_af, -8.0, 8.0)

        # Ch2: exact interval minimum of adverse-wick clearance against slow MA
        wick_long = cache.l_rel - ms
        wick_short = ms - cache.h_rel
        is_long = sf == 1
        ch2 = np.empty((fast_pos.size, 12), dtype=np.float64)
        k0 = k_mat[:, 0]
        ch2[:, 0] = np.where(is_long, wick_long[k0], wick_short[k0])
        for j in range(1, 12):
            o_prev = int(offs[j - 1])
            o_cur = int(offs[j])
            if o_cur > o_prev:
                seg_offs = np.arange(o_prev + 1, o_cur + 1, dtype=np.int64)
                u_mat = bf[:, None] + seg_offs[None, :]  # (Nf, L_j)
                if bool(np.all(is_long)):
                    ch2[:, j] = np.min(wick_long[u_mat], axis=1)
                elif not bool(np.any(is_long)):
                    ch2[:, j] = np.min(wick_short[u_mat], axis=1)
                else:
                    l_idx = np.flatnonzero(is_long)
                    s_idx = np.flatnonzero(~is_long)
                    ch2[l_idx, j] = np.min(wick_long[u_mat[l_idx]], axis=1)
                    ch2[s_idx, j] = np.min(wick_short[u_mat[s_idx]], axis=1)
            else:
                kj = k_mat[:, j]
                ch2[:, j] = np.where(is_long, wick_long[kj], wick_short[kj])
        out[fast_pos, 2, :] = np.clip(ch2 * inv_af, -8.0, 8.0)

        # Ch3: fast_vel_scaled_atr
        mf_prev = mf[k_mat - h_f]
        f_velocity_multiplier = (np.sqrt(float(f_p)) / (float(h_f) * af))[:, None]
        out[fast_pos, 3, :] = np.clip(df * (mf_k - mf_prev) * f_velocity_multiplier, -6.0, 6.0)
        # Ch4: fm_gap_atr
        out[fast_pos, 4, :] = np.clip(df * (mf_k - mm_k) * inv_af, -8.0, 8.0)
        # Ch5: ms_corridor_atr
        out[fast_pos, 5, :] = np.clip(df * (mm_k - ms_k) * inv_af, -8.0, 8.0)
        # Ch6: slow_spine_vel_scaled_atr
        ms_prev = ms[k_mat - h_s]
        s_velocity_multiplier = (np.sqrt(float(s_p)) / (float(h_s) * af))[:, None]
        out[fast_pos, 6, :] = np.clip(df * (ms_k - ms_prev) * s_velocity_multiplier, -6.0, 6.0)

    # Exact fallback for boundary/degenerate rows (t < min_fast_bar or ATR <= 0)
    slow_pos = np.flatnonzero(~fast_mask)
    for pos_i in slow_pos.tolist():
        out[pos_i] = compute_process_trajectory_84d(
            cache, int(b_arr[pos_i]), int(s_arr[pos_i]), fms=(f_p, m_p, s_p)
        ).reshape(7, 12)

    return out.reshape(n_q, 84)


def summarize_trajectory_derivatives(traj_84: np.ndarray) -> dict[str, float]:
    """Derive 3 continuous dimensionless summary metrics from an 84D (`7 x 12`) K-MA process trajectory
    for Stage-2 Watershed Analysis (Panel 3) and L2 First-Knife distillation."""
    mat = np.asarray(traj_84, dtype=np.float64).reshape(7, 12)
    fm_gap = mat[4]
    ms_corridor = mat[5]
    slow_spine_vel = mat[6]

    # 1. Fast-mid cohesion / hugging persistence over the 12-point dual-scale trajectory (in (0, 1])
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


_ALIGN_ALLOWED_OFFSETS = {
    0: (0,), 4: (0,), 11: (0,),
    3: (-1, 0), 5: (0, 1), 10: (-1, 0),
}


def _monotone_align_offsets(X: np.ndarray, Y: np.ndarray) -> list[int]:
    """Offsets o_j (|o_j|<=1) aligning X[:, j] to Y[:, j+o_j]; index path j+o_j is non-decreasing
    (no time reversal), locked at j=0,4,11, and points adjacent to locks may only move away from them
    (no duplicate-sampling of lock points). Small DP, deterministic."""
    cost = {}
    for j in range(12):
        for o in _ALIGN_ALLOWED_OFFSETS.get(j, (-1, 0, 1)):
            cost[(j, o)] = float(_TRAJ_TIME_WEIGHTS[j]) * (
                float(np.sum(_TRAJ_CURVE_WEIGHTS * np.abs(X[:, j] - Y[:, j + o]))) + 0.05 * abs(o)
            )
    best = {(0, 0): (cost[(0, 0)], None)}
    for j in range(1, 12):
        for o in _ALIGN_ALLOWED_OFFSETS.get(j, (-1, 0, 1)):
            cands = [
                (best[(j - 1, po)][0] + cost[(j, o)], po)
                for po in _ALIGN_ALLOWED_OFFSETS.get(j - 1, (-1, 0, 1))
                if (j - 1, po) in best and o >= po - 1
            ]
            if cands:
                best[(j, o)] = min(cands)
    offs = [0] * 12
    o = 0
    for j in range(11, -1, -1):
        offs[j] = o
        o = best[(j, o)][1] if best[(j, o)][1] is not None else 0
    return offs



def _monotone_segment_offsets(dX: np.ndarray, dY: np.ndarray) -> list[int]:
    """Offsets s_j in {-1,0,1} matching segment j of dX (7x11) to segment j+s_j of dY; path non-decreasing,
    with fixed endpoints, no crossing the coarse/fine seam, and at most one skipped segment.
    Cost = DT_W[j] * (L1 + 0.05|s|)."""
    n = dX.shape[1]
    allowed = {0: (0,), 3: (-1, 0), 4: (0, 1), n - 1: (0,)}
    cost = {}
    for j in range(n):
        for o in allowed.get(j, (-1, 0, 1)):
            if 0 <= j + o < n:
                cost[(j, o)] = float(_TRAJ_DT_WEIGHTS[j]) * (
                    float(np.sum(_TRAJ_CURVE_WEIGHTS * np.abs(dX[:, j] - dY[:, j + o]))) + 0.05 * abs(o)
                )
    best = {(0, 0): (cost[(0, 0)], None)}
    for j in range(1, n):
        for o in allowed.get(j, (-1, 0, 1)):
            if (j, o) not in cost:
                continue
            cands = [(best[(j - 1, po)][0] + cost[(j, o)], po) for po in (-1, 0, 1)
                     if (j - 1, po) in best and abs(o - po) <= 1]
            if cands:
                best[(j, o)] = min(cands)
    offs = [0] * n
    o = 0
    for j in range(n - 1, -1, -1):
        offs[j] = o
        o = best[(j, o)][1] if best[(j, o)][1] is not None else 0
    return offs


def process_trajectory_distance(
    traj_a: np.ndarray,
    traj_b: np.ndarray,
    *,
    allow_elastic_band1: bool = False,
    return_components: bool = False,
) -> float | dict[str, float]:
    """Composite shape + first-difference rhythm distance between two 84D (`7 x 12`) K-MA trajectories.

    - Equal channel weight `1/7` across all 7 K-MA orthogonal channels.
    - `D_traj = 0.50 * D_shape + 0.50 * D_rhythm`, bounded in `[0, 1)`.
    - When `allow_elastic_band1=True`, locks key phase anchors `j=0`, `j=4` (`-W_near`), and `j=11` (`t*`),
      allowing symmetric band=1 micro-elastic alignment only on interior phases.
    - `D_rhythm` combines weighted 11-step first-difference mean with near-end peak transient `max_dt`
      to heavily penalize single-bar giant news spikes or crash-then-flat chop mismatches.
    """
    A = np.asarray(traj_a, dtype=np.float64).reshape(7, 12)
    B = np.asarray(traj_b, dtype=np.float64).reshape(7, 12)

    rigid_shape = float(np.sum(_TRAJ_CURVE_WEIGHTS[:, None] * _TRAJ_TIME_WEIGHTS[None, :] * np.abs(A - B)))
    d_s = rigid_shape
    if allow_elastic_band1:
        # Lock j=0, j=4, j=11; free points follow a MONOTONE (non-decreasing) index path, |offset|<=1.
        d_s = 0.0
        off_ab = _monotone_align_offsets(A, B)
        off_ba = _monotone_align_offsets(B, A)
        for j in range(12):
            c_ab = float(np.sum(_TRAJ_CURVE_WEIGHTS * np.abs(A[:, j] - B[:, j + off_ab[j]]))) + 0.05 * abs(off_ab[j])
            c_ba = float(np.sum(_TRAJ_CURVE_WEIGHTS * np.abs(B[:, j] - A[:, j + off_ba[j]]))) + 0.05 * abs(off_ba[j])
            d_s += float(_TRAJ_TIME_WEIGHTS[j]) * 0.5 * (c_ab + c_ba)

    d_s = min(rigid_shape, d_s)
    d_shape = float(d_s / (d_s + 0.90)) if d_s > 0.0 else 0.0

    def _rhythm_raw(diff_abs: np.ndarray) -> float:
        w_mean_dt = float(np.sum(_TRAJ_CURVE_WEIGHTS[:, None] * _TRAJ_DT_WEIGHTS[None, :] * diff_abs))
        w_near_max_dt = float(np.sum(_TRAJ_CURVE_WEIGHTS * np.max(diff_abs[:, 3:], axis=1)))
        return 0.60 * w_mean_dt + 0.40 * w_near_max_dt

    dA = np.diff(A, axis=1)
    dB = np.diff(B, axis=1)
    r_rigid = _rhythm_raw(np.abs(dA - dB))
    if allow_elastic_band1:
        # Compare REAL unit-step differences (never differences of resampled series): segment j of A is matched to
        # real segment clip(j+off) of B through the monotone offsets; symmetric; never worse than rigid.
        # Segment-level monotone DP preserves the coarse/fine seam and the endpoint segments.
        s_ab = _monotone_segment_offsets(dA, dB)
        s_ba = _monotone_segment_offsets(dB, dA)
        d_ab = np.abs(dA - dB[:, [j + s_ab[j] for j in range(11)]])
        d_ba = np.abs(dB - dA[:, [j + s_ba[j] for j in range(11)]])
        # Scalar symmetrization (no cross-axis averaging that would smear near-end peaks); identity path is
        # feasible so the mean term never exceeds rigid; min() only guards the max-peak term.
        r_raw = min(r_rigid, 0.5 * (_rhythm_raw(d_ab) + _rhythm_raw(d_ba)))
    else:
        r_raw = r_rigid
    d_rhythm = float(r_raw / (r_raw + 0.65)) if r_raw > 0.0 else 0.0

    d_traj = float(0.50 * d_shape + 0.50 * d_rhythm)
    if return_components:
        return {
            "d_traj": d_traj,
            "d_shape": d_shape,
            "d_rhythm": d_rhythm,
        }
    return d_traj


def process_trajectory_distance_batch(
    cand_trajs: np.ndarray,
    anchor_trajs: np.ndarray,
    *,
    chunk_size: int = 4096,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized non-elastic `84D (7 x 12)` trajectory distance matrix against `K` golden anchors.

    Returns `(d_traj_mat, d_shape_mat, d_rhythm_mat)` each of shape `(N, K)`, matching
    `process_trajectory_distance(..., allow_elastic_band1=False)` to `< 1e-14`.
    """
    C = np.asarray(cand_trajs, dtype=np.float64).reshape(-1, 7, 12)
    A = np.asarray(anchor_trajs, dtype=np.float64).reshape(-1, 7, 12)
    n_c = int(C.shape[0])
    n_a = int(A.shape[0])
    if n_c == 0 or n_a == 0:
        z = np.zeros((n_c, n_a), dtype=np.float64)
        return z, z.copy(), z.copy()

    d_traj_out = np.empty((n_c, n_a), dtype=np.float64)
    d_shape_out = np.empty((n_c, n_a), dtype=np.float64)
    d_rhythm_out = np.empty((n_c, n_a), dtype=np.float64)

    wt_shape = (_TRAJ_CURVE_WEIGHTS[:, None] * _TRAJ_TIME_WEIGHTS[None, :])[None, None, :, :]  # (1, 1, 7, 12)
    wt_dt = (_TRAJ_CURVE_WEIGHTS[:, None] * _TRAJ_DT_WEIGHTS[None, :])[None, None, :, :]  # (1, 1, 7, 11)
    wc = _TRAJ_CURVE_WEIGHTS[None, None, :]  # (1, 1, 7)

    dA = np.diff(A, axis=2)  # (K, 7, 11)
    step = max(1, int(chunk_size))
    for lo in range(0, n_c, step):
        hi = min(n_c, lo + step)
        Cc = C[lo:hi]  # (B, 7, 12)
        abs_diff = np.abs(Cc[:, None, :, :] - A[None, :, :, :])  # (B, K, 7, 12)
        d_s = np.sum(abs_diff * wt_shape, axis=(2, 3))  # (B, K)
        d_sh = np.where(d_s > 0.0, d_s / (d_s + 0.90), 0.0)

        dC = np.diff(Cc, axis=2)  # (B, 7, 11)
        dt_diff = np.abs(dC[:, None, :, :] - dA[None, :, :, :])  # (B, K, 7, 11)
        w_mean_dt = np.sum(dt_diff * wt_dt, axis=(2, 3))
        w_near_max_dt = np.sum(wc * np.max(dt_diff[:, :, :, 3:], axis=3), axis=2)
        w_max_dt = w_near_max_dt
        r_raw = 0.60 * w_mean_dt + 0.40 * w_max_dt
        d_rh = np.where(r_raw > 0.0, r_raw / (r_raw + 0.65), 0.0)

        d_shape_out[lo:hi] = d_sh
        d_rhythm_out[lo:hi] = d_rh
        d_traj_out[lo:hi] = 0.50 * d_sh + 0.50 * d_rh

    return d_traj_out, d_shape_out, d_rhythm_out


# ==============================================================================
# Zero-Magic-Number Seed Cluster Phase Envelope & Positive-Masked FSM Distance
# ==============================================================================


def compute_phase_invariants(
    cache: SeriesFeatureCache,
    t_star: int,
    sgn: int,
    fms: tuple[int, int, int] = (10, 20, 35),
) -> dict[str, float]:
    """Compute strictly-causal, scale- & mirror-invariant K-MA phase invariants at `t_star`.

    1. `kf_t`: directed `(Close[t*] - MA_f[t*]) / ATR14[t*]`
    2. `km_t`: directed `(Close[t*] - MA_m[t*]) / ATR14[t*]`
    3. `pull_min_kf`: min over `u in [t* - pull_w .. t* - 1]` of directed `(Close[u] - MA_f[u]) / ATR14[t*]`
       (plus diagnostic `pull_min_km` against `MA_m`)
    4. `min_wick_s`: min over `u in [t* - pull_w .. t*]` of adverse wick clearance to `MA_s / ATR14[t*]`
    5. `max_bar_tr`: max over `u in [t* - W_near - f .. t*]` of `TR[u] / ATR14[t*]`
    """
    s_i = int(sgn)
    if s_i not in (-1, 1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")
    t = int(t_star)
    if t < 0 or t >= cache.n:
        raise IndexError(f"t_star={t} out of bounds for series length {cache.n}")

    f_p, m_p, s_p = int(fms[0]), int(fms[1]), int(fms[2])
    d = float(s_i)
    w_near = resolve_near_trajectory_window_bars((f_p, m_p, s_p))
    pull_w = max(4, int(round(0.9 * float(m_p))))
    a_t = _resolve_causal_atr_at(cache.atr14, t)
    inv_a = 1.0 / a_t

    c_rel = cache.c_rel
    mf = cache.get_sma(f_p)
    mm = cache.get_sma(m_p)
    ms = cache.get_sma(s_p)
    tr_arr = cache.get_true_range()

    kf_t = float(d * (float(c_rel[t]) - float(mf[t])) * inv_a)
    km_t = float(d * (float(c_rel[t]) - float(mm[t])) * inv_a)

    p_lo = max(0, t - pull_w)
    if t > p_lo:
        pull_min_kf = float(np.min(d * (c_rel[p_lo:t] - mf[p_lo:t])) * inv_a)
        pull_min_km = float(np.min(d * (c_rel[p_lo:t] - mm[p_lo:t])) * inv_a)
    else:
        pull_min_kf = kf_t
        pull_min_km = km_t

    wick_seg = (cache.l_rel[p_lo : t + 1] - ms[p_lo : t + 1]) if s_i == 1 else (ms[p_lo : t + 1] - cache.h_rel[p_lo : t + 1])
    min_wick_s = float(np.min(wick_seg) * inv_a)

    tr_lo = max(0, t - w_near - f_p)
    max_bar_tr = float(np.max(tr_arr[tr_lo : t + 1]) * inv_a)

    return {
        "kf_t": kf_t,
        "km_t": km_t,
        "pull_min_kf": pull_min_kf,
        "pull_min_km": pull_min_km,
        "min_wick_s": min_wick_s,
        "max_bar_tr": max_bar_tr,
    }


def compute_phase_invariants_batch(
    cache: SeriesFeatureCache,
    bar_indices: Sequence[int] | np.ndarray,
    sgns: Sequence[int] | np.ndarray,
    fms: tuple[int, int, int] = (10, 20, 35),
) -> dict[str, np.ndarray]:
    """Vectorized batch computation of K-MA phase invariants on one `SeriesFeatureCache`."""
    b_arr = np.asarray(bar_indices, dtype=np.int64)
    s_arr = np.asarray(sgns, dtype=np.int64)
    n_q = int(b_arr.size)
    keys = ("kf_t", "km_t", "pull_min_kf", "pull_min_km", "min_wick_s", "max_bar_tr")
    if n_q == 0:
        return {k: np.zeros(0, dtype=np.float64) for k in keys}

    f_p, m_p, s_p = int(fms[0]), int(fms[1]), int(fms[2])
    w_near = resolve_near_trajectory_window_bars((f_p, m_p, s_p))
    pull_w = max(4, int(round(0.9 * float(m_p))))
    tr_win = w_near + f_p + 1
    min_fast = max(pull_w, w_near + f_p)

    atr_q = cache.atr14[b_arr].astype(np.float64)
    fast_mask = (b_arr >= min_fast) & np.isfinite(atr_q) & (atr_q > 0.0) & ((s_arr == 1) | (s_arr == -1))

    res: dict[str, np.ndarray] = {k: np.empty(n_q, dtype=np.float64) for k in keys}
    fast_pos = np.flatnonzero(fast_mask)
    if fast_pos.size > 0:
        bf = b_arr[fast_pos]
        sf = s_arr[fast_pos]
        df = sf.astype(np.float64)
        inv_af = 1.0 / atr_q[fast_pos]

        c_rel = cache.c_rel
        mf = cache.get_sma(f_p)
        mm = cache.get_sma(m_p)
        ms = cache.get_sma(s_p)
        tr_arr = cache.get_true_range()

        diff_cf = c_rel - mf
        diff_cm = c_rel - mm
        res["kf_t"][fast_pos] = df * diff_cf[bf] * inv_af
        res["km_t"][fast_pos] = df * diff_cm[bf] * inv_af

        # Rolling min over [t - pull_w .. t - 1] (window length pull_w, ending at t - 1)
        win_cf = sliding_window_view(diff_cf, pull_w)  # win_cf[i] covers [i .. i + pull_w - 1]
        win_cm = sliding_window_view(diff_cm, pull_w)
        # For bar b, window [b - pull_w .. b - 1] is at index b - pull_w
        idx_p = bf - pull_w
        is_long = sf == 1
        if bool(np.all(is_long)):
            res["pull_min_kf"][fast_pos] = np.min(win_cf[idx_p], axis=1) * inv_af
            res["pull_min_km"][fast_pos] = np.min(win_cm[idx_p], axis=1) * inv_af
        elif not bool(np.any(is_long)):
            res["pull_min_kf"][fast_pos] = (-np.max(win_cf[idx_p], axis=1)) * inv_af
            res["pull_min_km"][fast_pos] = (-np.max(win_cm[idx_p], axis=1)) * inv_af
        else:
            p_cf = win_cf[idx_p]
            p_cm = win_cm[idx_p]
            res["pull_min_kf"][fast_pos] = np.where(is_long, np.min(p_cf, axis=1), -np.max(p_cf, axis=1)) * inv_af
            res["pull_min_km"][fast_pos] = np.where(is_long, np.min(p_cm, axis=1), -np.max(p_cm, axis=1)) * inv_af

        # Rolling min adverse wick clearance over [t - pull_w .. t] (window length pull_w + 1)
        wick_long = cache.l_rel - ms
        wick_short = ms - cache.h_rel
        win_wl = sliding_window_view(wick_long, pull_w + 1)
        win_ws = sliding_window_view(wick_short, pull_w + 1)
        if bool(np.all(is_long)):
            res["min_wick_s"][fast_pos] = np.min(win_wl[idx_p], axis=1) * inv_af
        elif not bool(np.any(is_long)):
            res["min_wick_s"][fast_pos] = np.min(win_ws[idx_p], axis=1) * inv_af
        else:
            l_loc = np.flatnonzero(is_long)
            s_loc = np.flatnonzero(~is_long)
            out_w = np.empty(fast_pos.size, dtype=np.float64)
            out_w[l_loc] = np.min(win_wl[idx_p[l_loc]], axis=1)
            out_w[s_loc] = np.min(win_ws[idx_p[s_loc]], axis=1)
            res["min_wick_s"][fast_pos] = out_w * inv_af

        # Rolling max TR over [t - W_near - f .. t] (window length W_near + f + 1)
        win_tr = sliding_window_view(tr_arr, tr_win)
        idx_tr = bf - (w_near + f_p)
        res["max_bar_tr"][fast_pos] = np.max(win_tr[idx_tr], axis=1) * inv_af

    slow_pos = np.flatnonzero(~fast_mask)
    for pos_i in slow_pos.tolist():
        inv_s = compute_phase_invariants(cache, int(b_arr[pos_i]), int(s_arr[pos_i]), fms=(f_p, m_p, s_p))
        for k in keys:
            res[k][pos_i] = float(inv_s[k])

    return res


def check_phase_envelope_pass(inv: Mapping[str, float], envelope: Mapping[str, Any]) -> bool:
    """Evaluate whether a single candidate's phase invariants satisfy the adaptive seed phase envelope."""
    if not bool(envelope.get("active", False)):
        return True
    eps = 1e-12
    b = envelope.get("bounds") or {}
    return bool(
        float(inv["kf_t"]) >= float(b["kf_t"]["bound"]) - eps
        and float(inv["km_t"]) >= float(b["km_t"]["bound"]) - eps
        and float(inv["pull_min_kf"]) <= float(b["pull_min_kf"]["bound"]) + eps
        and float(inv["min_wick_s"]) >= float(b["min_wick_s"]["bound"]) - eps
        and float(inv["max_bar_tr"]) <= float(b["max_bar_tr"]["bound"]) + eps
    )


def evaluate_phase_envelope_mask(
    invariants_batch: Mapping[str, np.ndarray],
    envelope: Mapping[str, Any],
) -> np.ndarray:
    """Vectorized boolean mask for candidates passing the adaptive seed phase envelope."""
    kf = np.asarray(invariants_batch["kf_t"], dtype=np.float64)
    if not bool(envelope.get("active", False)):
        return np.ones(kf.shape[0], dtype=bool)
    eps = 1e-12
    b = envelope["bounds"]
    return (
        np.isfinite(kf)
        & (kf >= float(b["kf_t"]["bound"]) - eps)
        & (np.asarray(invariants_batch["km_t"], dtype=np.float64) >= float(b["km_t"]["bound"]) - eps)
        & (np.asarray(invariants_batch["pull_min_kf"], dtype=np.float64) <= float(b["pull_min_kf"]["bound"]) + eps)
        & (np.asarray(invariants_batch["min_wick_s"], dtype=np.float64) >= float(b["min_wick_s"]["bound"]) - eps)
        & (np.asarray(invariants_batch["max_bar_tr"], dtype=np.float64) <= float(b["max_bar_tr"]["bound"]) + eps)
    )


def build_seed_phase_envelope(
    seed_invariants: Sequence[Mapping[str, float]],
) -> dict[str, Any]:
    """Build zero-magic-number Seed Cluster Phase Envelope strictly from the M golden seeds' own spread.

    - Active iff `M >= 3` (1-2 seeds skip hard envelope and rely purely on distance ranking).
    - Asserts 100% of the golden seeds pass the derived envelope immediately upon construction.
    """
    m = len(seed_invariants)
    if m < 3:
        return {
            "active": False,
            "n_seeds": m,
            "min_seeds_required": 3,
            "all_seeds_100pct_passed": True,
            "bounds": {},
        }

    def _lower_tol(vals: list[float]) -> float:
        # order-statistic tolerance from the two most extreme seeds on the unsafe side: adding a safer seed
        # never changes it (anti-monotonicity fix)
        v = sorted(vals)
        return max(0.35 * (v[1] - v[0]), 0.20)

    def _upper_tol(vals: list[float]) -> float:
        v = sorted(vals, reverse=True)
        return max(0.35 * (v[0] - v[1]), 0.20)

    def _lower_bound(vals: list[float], tol: float) -> float:
        b = min(vals) - tol
        # all seeds strictly on the positive side of the topological zero line -> never cross it
        return max(0.0, b) if min(vals) > 0.0 else b

    def _upper_bound(vals: list[float], tol: float) -> float:
        b = max(vals) + tol
        return min(0.0, b) if max(vals) < 0.0 else b

    def _tr_tol(vals: list[float]) -> float:
        v = sorted(vals, reverse=True)
        return max(0.50 * (v[0] - v[1]), 0.75)

    kf_vals = [float(x["kf_t"]) for x in seed_invariants]
    km_vals = [float(x["km_t"]) for x in seed_invariants]
    pull_vals = [float(x["pull_min_kf"]) for x in seed_invariants]
    wick_vals = [float(x["min_wick_s"]) for x in seed_invariants]
    tr_vals = [float(x["max_bar_tr"]) for x in seed_invariants]

    tol_kf = _lower_tol(kf_vals)
    tol_km = _lower_tol(km_vals)
    tol_pull = _upper_tol(pull_vals)
    tol_wick = _lower_tol(wick_vals)
    tol_tr = _tr_tol(tr_vals)

    env: dict[str, Any] = {
        "active": True,
        "n_seeds": m,
        "min_seeds_required": 3,
        "bounds": {
            "kf_t": {
                "operator": ">=",
                "seed_min": round(min(kf_vals), 6),
                "seed_max": round(max(kf_vals), 6),
                "tolerance": round(tol_kf, 6),
                "bound": round(_lower_bound(kf_vals, tol_kf), 6),
            },
            "km_t": {
                "operator": ">=",
                "seed_min": round(min(km_vals), 6),
                "seed_max": round(max(km_vals), 6),
                "tolerance": round(tol_km, 6),
                "bound": round(_lower_bound(km_vals, tol_km), 6),
            },
            "pull_min_kf": {
                "operator": "<=",
                "seed_min": round(min(pull_vals), 6),
                "seed_max": round(max(pull_vals), 6),
                "tolerance": round(tol_pull, 6),
                "bound": round(_upper_bound(pull_vals, tol_pull), 6),
            },
            "min_wick_s": {
                "operator": ">=",
                "seed_min": round(min(wick_vals), 6),
                "seed_max": round(max(wick_vals), 6),
                "tolerance": round(tol_wick, 6),
                "bound": round(_lower_bound(wick_vals, tol_wick), 6),
            },
            "max_bar_tr": {
                "operator": "<=",
                "seed_min": round(min(tr_vals), 6),
                "seed_max": round(max(tr_vals), 6),
                "tolerance": round(tol_tr, 6),
                "bound": round(max(tr_vals) + tol_tr, 6),
            },
        },
        "all_seeds_100pct_passed": True,
    }

    # Unconditional hard assertion: 100% of golden seeds MUST pass their own adaptive envelope
    for idx_s, inv in enumerate(seed_invariants):
        assert check_phase_envelope_pass(inv, env), (
            f"Golden seed #{idx_s} failed its own adaptive phase envelope! inv={inv} env={env}"
        )
    return env


def compute_positive_fsm_and_combined_distances(
    d_traj_mat: np.ndarray,
    d_wide_mat: np.ndarray,
    F_X: np.ndarray | None,
    F_A: np.ndarray | None,
    *,
    consensus_lock: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute positive-only masked FSM distance & trajectory-dominant combined `D_final`.

    Rules (eliminating `-1 == -1` negative-state freeloading & weak-anchor quota hijacking):
    - For each anchor `k`, only dimensions with `F_A[k, j] > 0` are active positive structural locks.
      Negative (`-1.0 / -0.5`) and zero (`0.0`) anchor dimensions are masked out and NEVER reward
      negative-vs-negative co-morbidity matching.
    - On an active positive lock (`a > 0`), candidate `x <= 0` gets standard `1.0` penalty;
      `x == a` gets `0.0` (exact G2 self-recall).
    - If anchor `k` has `>= 1` positive FSM dimension:
        `D_final(i, k) = 0.65 * D_traj(i, k) + 0.20 * D_wide(i, k) + 0.15 * D_fsm(i, k)`
    - If anchor `k` has ZERO positive FSM dimensions (e.g. `[0, 0, -1, -1]` or no mounted FSM):
        `D_fsm` dilution is automatically disabled ->
        `D_final(i, k) = (65/85) * D_traj(i, k) + (20/85) * D_wide(i, k)` (`~0.765 / ~0.235`).
    """
    dt = np.asarray(d_traj_mat, dtype=np.float64)
    dw = np.asarray(d_wide_mat, dtype=np.float64)
    if dt.ndim != 2 or dw.shape != dt.shape:
        raise ValueError(f"Shape mismatch: d_traj_mat={dt.shape} vs d_wide_mat={dw.shape}")
    n_c, k_anc = dt.shape
    d_fsm_mat = np.zeros((n_c, k_anc), dtype=np.float64)
    d_final_mat = np.empty((n_c, k_anc), dtype=np.float64)
    anchor_has_pos = np.zeros(k_anc, dtype=bool)

    has_fsm_arrays = (
        F_X is not None
        and F_A is not None
        and np.asarray(F_X).size > 0
        and np.asarray(F_A).size > 0
        and np.asarray(F_A).shape[1] > 0
    )
    fx_arr = np.asarray(F_X, dtype=np.float64).reshape(n_c, -1) if has_fsm_arrays else None
    fa_arr = np.asarray(F_A, dtype=np.float64).reshape(k_anc, -1) if has_fsm_arrays else None

    # Seed-set consensus positive lock: a dimension is a structural lock if ANY anchor is positive on it.
    # Every anchor is then penalized uniformly on those dims (no per-anchor free 65:20 back door).
    if fx_arr is not None and fa_arr is not None:
        glob_mask = np.max(np.maximum(fa_arr, 0.0), axis=0) > 1e-9
    else:
        glob_mask = np.zeros(0, dtype=bool)
    global_has_pos = bool(glob_mask.size > 0 and np.any(glob_mask))

    for k in range(k_anc):
        if consensus_lock:
            mask_k = glob_mask
            use_pos = global_has_pos
        else:
            mask_k = (fa_arr[k] > 1e-9) if fa_arr is not None else np.zeros(0, dtype=bool)
            use_pos = bool(mask_k.size > 0 and np.any(mask_k))
        if use_pos:
            x_pos = np.maximum(fx_arr[:, mask_k], 0.0)  # type: ignore[index]  # (N, P)
            a_k = fa_arr[k, mask_k]  # type: ignore[index]
            anchor_has_pos[k] = bool(np.any(a_k > 1e-9))
            own = a_k > 1e-9
            denom = np.maximum(np.where(own, a_k, 1.0)[None, :], x_pos)
            cost_own = np.clip(np.abs(a_k[None, :] - x_pos) / np.maximum(denom, 1e-12), 0.0, 1.0)
            if consensus_lock:
                # Non-own anchors pay, per dimension, the WORST cost among all positive anchors of that dimension
                # => cost_miss >= cost_own for every positive anchor and every candidate value.
                pos_all = np.maximum(fa_arr[:, mask_k], 0.0)  # type: ignore[index]  # (K, P)
                worst = np.zeros_like(x_pos)
                for m in range(pos_all.shape[0]):
                    am = pos_all[m][None, :]
                    cm = np.clip(np.abs(am - x_pos) / np.maximum(np.maximum(am, x_pos), 1e-12), 0.0, 1.0)
                    worst = np.where(am > 1e-9, np.maximum(worst, cm), worst)
                cost_miss = worst
            else:
                cost_miss = (x_pos <= 1e-9).astype(np.float64)
            dim_cost = np.where(own[None, :], cost_own, cost_miss)
            d_fs_k = np.mean(dim_cost, axis=1)
            d_fsm_mat[:, k] = d_fs_k
            d_final_mat[:, k] = (
                TRAJ_DOMINANT_W_TRAJ * dt[:, k]
                + TRAJ_DOMINANT_W_WIDE * dw[:, k]
                + TRAJ_DOMINANT_W_FSM * d_fs_k
            )
        else:
            anchor_has_pos[k] = False
            d_fsm_mat[:, k] = 0.0
            d_final_mat[:, k] = TRAJ_NO_FSM_W_TRAJ * dt[:, k] + TRAJ_NO_FSM_W_WIDE * dw[:, k]

    return d_final_mat, d_fsm_mat, anchor_has_pos
