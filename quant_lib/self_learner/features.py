"""Strictly causal, dimensionless, 100% algebraically mirror-symmetric feature factory.

All OHLC geometry is computed in log-price space (`o=ln O, h=ln H, l=ln L, c=ln C`),
scaled by a slow robust volatility denominator (`rolling_median_60` of log True Range)
to eliminate low-volatility denominator self-excitation (v5.2 Fix-2).

Under exact log-reflection (`p' = C0 - p`, swapping `h' = C0 - l`, `l' = C0 - h`):
- Every EVEN feature (`parity = +1`) is invariant to machine precision (< 1e-12).
- Every ODD feature (`parity = -1`) flips sign to machine precision (< 1e-12).

Feature families:
- Family A: MA cluster dynamics, multi-scale slopes, curvatures, fast-slow slope diffs
  (no redundant 1-bar deduction duplicate, Codex Fix-5).
- Family B: Orthogonal 3-DOF single-bar geometry (amplitude, directed body, wick balance)
  + continuous multi-bar body evolution, Kaufman ER, Donchian position.
- Family C: MA x K-line interaction (approach velocity/accel, pierce-reclaim, hugging
  smoothness, MA20 whipsaw) + multi-scale volatility compression ratios.
- Family D (v5.2 orthogonal phase-transition additions):
  D1: Extrema temporal order (Codex) & Signed Levy Area (Gemini).
  D2: Detrended residual lag-1 autocovariance & Variance Ratio spectrum transition.
  D3: Rogers-Satchell drift-free churn energy ratio & displacement concentration K_eff.
  D4: Strictly causal horizontal extremum sweep-and-reclaim & failed-pierce intensity.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np
import pandas as pd

from .data_guard import OHLCVSeries, get_ma_pool_for_tf

EPS = 1e-12
ROBUST_VOL_WINDOW = 60
SHORT_VOL_WINDOWS = (5, 10, 20)


@dataclass
class FeatureFrame:
    """Feature matrix with explicit parity (+1 even / -1 odd) and family attribution."""

    names: list[str]
    families: dict[str, str]     # feature_name -> 'A' | 'B' | 'C' | 'D1' | 'D2' | 'D3' | 'D4'
    parity: np.ndarray           # int8 array (+1 even, -1 odd), shape (F,)
    values: np.ndarray           # float64 array, shape (N, F)
    robust_vol_log: np.ndarray   # float64 array, shape (N,) -- slow robust log TR median
    robust_vol_price: np.ndarray # float64 array, shape (N,) -- robust_vol_log * close
    valid_mask: np.ndarray       # bool array, shape (N,) -- all features finite & post-warmup
    cost_floor_mask: np.ndarray  # bool array, shape (N,) -- passes dead-water cost & tick floor
    ma_pool: tuple[int, ...]

    def reflect_features(self, X: np.ndarray | None = None) -> np.ndarray:
        """Apply exact algebraic price-reflection operator R(x) on feature matrix."""
        mat = self.values if X is None else X
        return mat * self.parity.astype(np.float64)

    def subset_columns(self, keep_indices: Sequence[int]) -> "FeatureFrame":
        idx = list(keep_indices)
        names = [self.names[i] for i in idx]
        return FeatureFrame(
            names=names,
            families={n: self.families[n] for n in names},
            parity=self.parity[idx].copy(),
            values=self.values[:, idx].copy(),
            robust_vol_log=self.robust_vol_log,
            robust_vol_price=self.robust_vol_price,
            valid_mask=self.valid_mask,
            cost_floor_mask=self.cost_floor_mask,
            ma_pool=self.ma_pool,
        )


def reflect_ohlc_prices(
    open_p: np.ndarray,
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
    anchor: float | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Exact log-space price reflection preserving positivity: P' = anchor^2 / P, H' <-> L'."""
    c0 = float(close_p[0]) if anchor is None else float(anchor)
    a2 = c0 * c0
    o_r = a2 / open_p
    h_r = a2 / low_p
    l_r = a2 / high_p
    c_r = a2 / close_p
    return o_r, h_r, l_r, c_r


# ---------------------------------------------------------------------------
# Fast strictly causal vectorized primitives
# ---------------------------------------------------------------------------

def _rolling_mean(arr: np.ndarray, w: int) -> np.ndarray:
    s = pd.Series(arr, dtype=np.float64)
    return s.rolling(window=w, min_periods=w).mean().to_numpy(dtype=np.float64)


def _rolling_std(arr: np.ndarray, w: int) -> np.ndarray:
    s = pd.Series(arr, dtype=np.float64)
    return s.rolling(window=w, min_periods=w).std(ddof=0).to_numpy(dtype=np.float64)


def _rolling_sum(arr: np.ndarray, w: int) -> np.ndarray:
    s = pd.Series(arr, dtype=np.float64)
    return s.rolling(window=w, min_periods=w).sum().to_numpy(dtype=np.float64)


def _rolling_median(arr: np.ndarray, w: int) -> np.ndarray:
    s = pd.Series(arr, dtype=np.float64)
    return s.rolling(window=w, min_periods=w).median().to_numpy(dtype=np.float64)


def _rolling_max(arr: np.ndarray, w: int) -> np.ndarray:
    s = pd.Series(arr, dtype=np.float64)
    return s.rolling(window=w, min_periods=w).max().to_numpy(dtype=np.float64)


def _rolling_min(arr: np.ndarray, w: int) -> np.ndarray:
    s = pd.Series(arr, dtype=np.float64)
    return s.rolling(window=w, min_periods=w).min().to_numpy(dtype=np.float64)


def _shift(arr: np.ndarray, k: int) -> np.ndarray:
    out = np.full_like(arr, np.nan, dtype=np.float64)
    if k == 0:
        out[:] = arr
    elif k < arr.shape[0]:
        out[k:] = arr[:-k]
    return out


def _rolling_ols_slope(arr: np.ndarray, w: int) -> np.ndarray:
    """Strictly causal OLS slope of `arr[t-w+1..t]` against `0..w-1`."""
    n = arr.shape[0]
    out = np.full(n, np.nan, dtype=np.float64)
    if n < w or w < 2:
        return out
    x = np.arange(w, dtype=np.float64)
    xc = x - x.mean()
    denom = float(np.dot(xc, xc))
    # Weighted convolution (causal: dot product of window with xc)
    # Handle NaNs cleanly via stride view
    win = np.lib.stride_tricks.sliding_window_view(arr, w)
    out[w - 1 :] = (win @ xc) / denom
    return out


def _rolling_percentile_rank(arr: np.ndarray, w: int) -> np.ndarray:
    """Strictly causal percentile rank of current value within trailing `w` bars in [0, 1]."""
    n = arr.shape[0]
    out = np.full(n, np.nan, dtype=np.float64)
    if n < w:
        return out
    win = np.lib.stride_tricks.sliding_window_view(arr, w)
    cur = win[:, -1:]
    valid = np.all(np.isfinite(win), axis=1)
    # Mid-rank handles ties cleanly and stays symmetric
    lt = np.sum(win < cur, axis=1)
    eq = np.sum(win == cur, axis=1)
    ranks = (lt + 0.5 * (eq - 1.0)) / max(1.0, float(w - 1))
    ranks[~valid] = np.nan
    out[w - 1 :] = ranks
    return out


def _rolling_extrema_order(h: np.ndarray, l: np.ndarray, w: int) -> np.ndarray:
    """Codex D1a: (last_argmax(h) - last_argmin(l)) / (w - 1) in [-1, +1]. Exact ODD."""
    n = h.shape[0]
    out = np.full(n, np.nan, dtype=np.float64)
    if n < w or w < 2:
        return out
    hw = np.lib.stride_tricks.sliding_window_view(h, w)
    lw = np.lib.stride_tricks.sliding_window_view(l, w)
    # Ties take latest occurrence -> argmax/argmin on reversed slice
    pos_h = (w - 1) - np.argmax(hw[:, ::-1], axis=1)
    pos_l = (w - 1) - np.argmin(lw[:, ::-1], axis=1)
    out[w - 1 :] = (pos_h.astype(np.float64) - pos_l.astype(np.float64)) / float(w - 1)
    return out


def _rolling_signed_levy_area(
    d_vol: np.ndarray, d_ret: np.ndarray, w: int
) -> np.ndarray:
    """Gemini D1b: 2nd-order antisymmetric path signature (Signed Levy Area) over trailing w bars.

    A_t = (1 / (2 * w)) * sum_{i=1..w} (V_{i-1} * dX_i - X_{i-1} * dV_i).
    Invariant to time re-parameterization; distinguishes late ignition from early spike + stall.
    Exact ODD under X -> -X, V -> V.
    """
    n = d_vol.shape[0]
    out = np.full(n, np.nan, dtype=np.float64)
    if n < w or w < 2:
        return out
    vw = np.lib.stride_tricks.sliding_window_view(d_vol, w)
    xw = np.lib.stride_tricks.sliding_window_view(d_ret, w)
    # Prefix sums V_{i-1}, X_{i-1} starting at 0
    v_cum = np.cumsum(vw, axis=1)
    x_cum = np.cumsum(xw, axis=1)
    v_prev = np.concatenate([np.zeros((vw.shape[0], 1)), v_cum[:, :-1]], axis=1)
    x_prev = np.concatenate([np.zeros((xw.shape[0], 1)), x_cum[:, :-1]], axis=1)
    area = 0.5 * np.sum(v_prev * xw - x_prev * vw, axis=1) / float(w)
    out[w - 1 :] = area
    return out


def _rolling_lag1_autocorr(arr: np.ndarray, w: int) -> np.ndarray:
    """Strictly causal rolling lag-1 autocorrelation over `w` observations. Exact EVEN."""
    n = arr.shape[0]
    out = np.full(n, np.nan, dtype=np.float64)
    if n < w + 1:
        return out
    x = np.lib.stride_tricks.sliding_window_view(arr[1:], w)
    y = np.lib.stride_tricks.sliding_window_view(arr[:-1], w)
    xm = x - np.mean(x, axis=1, keepdims=True)
    ym = y - np.mean(y, axis=1, keepdims=True)
    num = np.sum(xm * ym, axis=1)
    den = np.sqrt(np.sum(xm * xm, axis=1) * np.sum(ym * ym, axis=1))
    valid = np.isfinite(num) & np.isfinite(den)
    res = np.where(den > EPS, num / np.maximum(den, EPS), 0.0)
    res[~valid] = np.nan
    out[w:] = res
    return out


def _rolling_variance_ratio(c: np.ndarray, q: int, w: int) -> np.ndarray:
    """Causal rolling Variance Ratio VR(q) = Var_w(c_t - c_{t-q}) / (q * Var_w(c_t - c_{t-1})). EVEN."""
    r1 = c - _shift(c, 1)
    rq = c - _shift(c, q)
    v1 = _rolling_std(r1, w) ** 2
    vq = _rolling_std(rq, w) ** 2
    out = np.where(v1 > EPS, vq / np.maximum(float(q) * v1, EPS), 1.0)
    out[np.isnan(v1) | np.isnan(vq)] = np.nan
    return out


def _ewma_causal(arr: np.ndarray, span: int) -> np.ndarray:
    s = pd.Series(arr, dtype=np.float64)
    return s.ewm(span=span, adjust=False, min_periods=span).mean().to_numpy(dtype=np.float64)


# ---------------------------------------------------------------------------
# Main Feature Factory
# ---------------------------------------------------------------------------

def compute_feature_frame(
    series: OHLCVSeries,
    *,
    ma_pool: tuple[int, ...] | None = None,
    min_vol_to_cost_ratio: float = 3.0,
    min_vol_ticks: float = 8.0,
    include_families: Sequence[str] = ("A", "B", "C", "D1", "D2", "D3", "D4"),
) -> FeatureFrame:
    """Compute full v5.2 causal, dimensionless, log-symmetric feature frame on OHLCVSeries.

    Parameters
    ----------
    series : OHLCVSeries
        Pure OHLC bar series.
    ma_pool : tuple[int, ...] | None
        Defaults to timeframe-capped pool via `get_ma_pool_for_tf(series.timeframe)`.
    min_vol_to_cost_ratio : float
        Dead-water floor: `robust_vol_price >= min_vol_to_cost_ratio * cost_1t_price`.
    min_vol_ticks : float
        KF-02 floor: `robust_vol_price >= min_vol_ticks * tick`.
    include_families : Sequence[str]
        Allows clean Step A ablation (`('A','B','C')` vs adding `'D1'..'D4'` one by one).
    """
    pool = get_ma_pool_for_tf(series.timeframe) if ma_pool is None else tuple(ma_pool)
    fam_set = set(include_families)
    n = series.n

    # Causal anchor-centered log-price space (bar 0 anchor is strictly causal & invariant to
    # prefix truncation, eliminating float64 catastrophic cancellation on ~log(5000) offsets)
    anchor_log = float(np.log(series.close[0])) if n > 0 else 0.0
    o = np.log(series.open) - anchor_log
    h = np.log(series.high) - anchor_log
    l = np.log(series.low) - anchor_log
    c = np.log(series.close) - anchor_log
    c_prev = _shift(c, 1)

    # Log True Range (exact EVEN)
    tr = np.maximum(h - l, np.maximum(np.abs(h - c_prev), np.abs(l - c_prev)))
    tr[0] = h[0] - l[0]

    # Slow robust volatility denominator (v5.2 Fix-2: 60-bar median of log TR, floored > 0)
    vol60 = _rolling_median(tr, ROBUST_VOL_WINDOW)
    sigma = np.where(np.isfinite(vol60), np.maximum(vol60, 1e-8), np.nan)
    robust_vol_price = sigma * series.close

    # Dead-water physical cost floor (execution eligibility mask, NOT an input feature)
    cost_1t_price = series.cost_spec.roundtrip_cost_price(slippage_ticks=1.0)
    tick_floor = min_vol_ticks * series.cost_spec.tick
    cost_floor = min_vol_to_cost_ratio * cost_1t_price
    cost_floor_mask = np.isfinite(robust_vol_price) & (
        robust_vol_price >= max(tick_floor, cost_floor)
    )

    cols: list[np.ndarray] = []
    names: list[str] = []
    parities: list[int] = []
    families: dict[str, str] = {}

    def add(name: str, arr: np.ndarray, parity: int, family: str) -> None:
        if family not in fam_set:
            return
        names.append(name)
        cols.append(arr.astype(np.float64, copy=False))
        parities.append(int(parity))
        families[name] = family

    # Precompute log-MAs (needed across A, C, D2)
    mas: dict[int, np.ndarray] = {k: _rolling_mean(c, k) for k in pool}
    # Always ensure MA20 & MA60 exist for cross-family interactions & baseline
    for req_k in (5, 10, 20, 35, 60):
        if req_k not in mas:
            mas[req_k] = _rolling_mean(c, req_k)

    # -----------------------------------------------------------------------
    # Family A: MA cluster dynamics, slopes, curvatures, fast-slow slope diffs
    # (No redundant 1-bar deduction duplicate, Codex Fix-5)
    # -----------------------------------------------------------------------
    slopes_8: dict[int, np.ndarray] = {}
    accels_8: dict[int, np.ndarray] = {}
    for k in pool:
        ma_k = mas[k]
        add(f"ma_dist_{k}", (c - ma_k) / sigma, -1, "A")
        for m in (3, 8, 20):
            sl = (ma_k - _shift(ma_k, m)) / (float(m) * sigma)
            if m == 8:
                slopes_8[k] = sl
                acc = sl - _shift(sl, 8)
                accels_8[k] = acc
                if k in (10, 20, 60):
                    add(f"ma_accel_{k}_8", acc, -1, "A")
            if k in (5, 10, 20, 35, 60, 120, 168) or m == 8:
                add(f"ma_slope_{k}_{m}", sl, -1, "A")
        if k in (10, 20, 60):
            sl3 = (ma_k - _shift(ma_k, 3)) / (3.0 * sigma)
            sl20 = (ma_k - _shift(ma_k, 20)) / (20.0 * sigma)
            add(f"ma_slope_span_diff_{k}", sl3 - sl20, -1, "A")

    # Adjacent MA gaps & expansion velocity
    for k1, k2 in zip(pool[:-1], pool[1:]):
        gap = (mas[k1] - mas[k2]) / sigma
        add(f"ma_gap_{k1}_{k2}", gap, -1, "A")
        if (k1, k2) in ((5, 10), (10, 20), (20, 35), (35, 60)):
            add(f"ma_gap_exp_{k1}_{k2}_8", gap - _shift(gap, 8), -1, "A")

    # Core MA band width & compression percentile (EVEN)
    core_stack = np.vstack([mas[k] for k in (5, 10, 20, 35, 60)])
    band_w = (np.max(core_stack, axis=0) - np.min(core_stack, axis=0)) / sigma
    add("ma_band_width", band_w, +1, "A")
    add("ma_band_compress_pct", _rolling_percentile_rank(band_w, 60), +1, "A")

    # Fast-minus-slow slope differences (explicit ZPJ request)
    for k1, k2 in ((5, 20), (10, 35), (20, 60)):
        if k1 in slopes_8 and k2 in slopes_8:
            add(f"ma_slope_diff_{k1}_{k2}", slopes_8[k1] - slopes_8[k2], -1, "A")

    # Consensus across pool: frac(>0) - frac(<0), exact ODD
    sl_mat = np.vstack([slopes_8[k] for k in pool])
    ac_mat = np.vstack([accels_8[k] for k in pool])
    sl_valid = np.all(np.isfinite(sl_mat), axis=0)
    ac_valid = np.all(np.isfinite(ac_mat), axis=0)
    sl_cons = (np.sum(sl_mat > 0, axis=0) - np.sum(sl_mat < 0, axis=0)) / float(len(pool))
    ac_cons = (np.sum(ac_mat > 0, axis=0) - np.sum(ac_mat < 0, axis=0)) / float(len(pool))
    sl_cons = np.where(sl_valid, sl_cons, np.nan)
    ac_cons = np.where(ac_valid, ac_cons, np.nan)
    add("ma_slope_consensus", sl_cons, -1, "A")
    add("ma_accel_consensus", ac_cons, -1, "A")

    # -----------------------------------------------------------------------
    # Family B: Orthogonal 3-DOF single-bar geometry + continuous body evolution
    # (Eliminates (H-O)+(O-L)=H-L=(H-C)+(C-L) algebraic duplication, Codex Fix-5)
    # -----------------------------------------------------------------------
    rng = h - l
    rng_safe = np.maximum(rng, EPS)
    bar_amp = rng / sigma                                           # DOF 1: EVEN
    bar_body = (c - o) / sigma                                      # DOF 2: ODD
    bar_body_ratio = np.where(rng > EPS, (c - o) / rng_safe, 0.0)   # ODD in [-1, 1]
    upper_wick = h - np.maximum(o, c)
    lower_wick = np.minimum(o, c) - l
    bar_wick_balance = np.where(
        rng > EPS, (lower_wick - upper_wick) / rng_safe, 0.0
    )                                                               # DOF 3: ODD in [-1, 1]

    add("bar_amp", bar_amp, +1, "B")
    add("bar_body", bar_body, -1, "B")
    add("bar_body_ratio", bar_body_ratio, -1, "B")
    add("bar_wick_balance", bar_wick_balance, -1, "B")

    abs_body = np.abs(bar_body)
    for w_b in (3, 5):
        add(f"body_slope_{w_b}", _rolling_ols_slope(bar_body, w_b), -1, "B")
        prev_abs_mean = _shift(_rolling_mean(abs_body, w_b), 1)
        prev_amp_mean = _shift(_rolling_mean(bar_amp, w_b), 1)
        add(
            f"signed_body_expand_{w_b}",
            np.clip(bar_body / np.maximum(prev_abs_mean, 0.05), -5.0, 5.0),
            -1,
            "B",
        )
        add(
            f"amp_expand_{w_b}",
            np.clip(bar_amp / np.maximum(prev_amp_mean, 0.05), 0.0, 6.0),
            +1,
            "B",
        )
        add(f"wick_balance_mean_{w_b}", _rolling_mean(bar_wick_balance, w_b), -1, "B")

    # Consecutive directional body count (ODD) & inside-bar contraction count (EVEN)
    consec_dir = np.zeros(n, dtype=np.float64)
    inside_cnt = np.zeros(n, dtype=np.float64)
    for i in range(n):
        if c[i] > o[i]:
            consec_dir[i] = (consec_dir[i - 1] + 1.0) if (i > 0 and consec_dir[i - 1] > 0) else 1.0
        elif c[i] < o[i]:
            consec_dir[i] = (consec_dir[i - 1] - 1.0) if (i > 0 and consec_dir[i - 1] < 0) else -1.0
        else:
            consec_dir[i] = 0.0
        if i > 0 and h[i] <= h[i - 1] + EPS and l[i] >= l[i - 1] - EPS:
            inside_cnt[i] = min(10.0, inside_cnt[i - 1] + 1.0)
        else:
            inside_cnt[i] = 0.0
    add("consec_dir_count", np.clip(consec_dir, -10.0, 10.0), -1, "B")
    add("inside_bar_count", inside_cnt, +1, "B")

    # Engulfing strength (ODD)
    prev_abs_b = np.maximum(_shift(abs_body, 1), 0.05)
    add("engulf_ratio", np.clip(bar_body / prev_abs_b, -5.0, 5.0), -1, "B")

    # Kaufman Efficiency Ratio (ODD)
    r1 = c - c_prev
    abs_r1 = np.abs(r1)
    for w_er in (5, 10, 20):
        path_sum = _rolling_sum(abs_r1, w_er)
        net_disp = c - _shift(c, w_er)
        er = np.where(path_sum > EPS, net_disp / np.maximum(path_sum, EPS), 0.0)
        er[np.isnan(path_sum) | np.isnan(net_disp)] = np.nan
        add(f"kaufman_er_{w_er}", er, -1, "B")
        if w_er == 10:
            er_10 = er

    # Donchian channel symmetric position in [-1, +1] (ODD)
    for w_dc in (10, 20, 40):
        hi_w = _rolling_max(h, w_dc)
        lo_w = _rolling_min(l, w_dc)
        span_w = hi_w - lo_w
        pos = np.where(span_w > EPS, 2.0 * (c - lo_w) / np.maximum(span_w, EPS) - 1.0, 0.0)
        pos[np.isnan(hi_w) | np.isnan(lo_w)] = np.nan
        add(f"donchian_pos_{w_dc}", pos, -1, "B")

    # -----------------------------------------------------------------------
    # Family C: MA x K-line interaction + multi-scale volatility structure
    # -----------------------------------------------------------------------
    for k in (10, 20, 60):
        dist_k = (c - mas[k]) / sigma
        vel3 = dist_k - _shift(dist_k, 3)
        vel8 = dist_k - _shift(dist_k, 8)
        add(f"dist_vel_{k}_3", vel3, -1, "C")
        add(f"dist_vel_{k}_8", vel8, -1, "C")
        if k in (10, 20):
            add(f"dist_accel_{k}_3", vel3 - _shift(vel3, 3), -1, "C")

    for k in (10, 20):
        ma_k = mas[k]
        bull_pr = np.where(c > ma_k, np.maximum(0.0, (ma_k - l) / sigma), 0.0)
        bear_pr = np.where(c < ma_k, np.maximum(0.0, (h - ma_k) / sigma), 0.0)
        pr = np.where(np.isfinite(ma_k) & np.isfinite(sigma), bull_pr - bear_pr, np.nan)
        add(f"pierce_reclaim_{k}", pr, -1, "C")
        add(f"pierce_reclaim_sum_{k}_10", _rolling_sum(pr, 10), -1, "C")

    for k in (5, 10, 20):
        side = np.where(c > mas[k], 1.0, np.where(c < mas[k], -1.0, 0.0))
        side = np.where(np.isfinite(mas[k]), side, np.nan)
        add(f"hug_side_ratio_{k}_10", _rolling_mean(side, 10), -1, "C")

    dist_10 = (c - mas[10]) / sigma
    add("hug_smoothness_10", _rolling_std(dist_10, 10), +1, "C")

    sign20 = np.sign(c - mas[20])
    cross20 = (sign20 != _shift(sign20, 1)).astype(np.float64)
    cross20[np.isnan(sign20) | np.isnan(_shift(sign20, 1))] = np.nan
    add("ma20_whipsaw_10", _rolling_sum(cross20, 10), +1, "C")

    vol5 = _rolling_median(tr, 5)
    vol10 = _rolling_median(tr, 10)
    vol20 = _rolling_median(tr, 20)
    vr_5_20 = np.clip(vol5 / np.maximum(vol20, 1e-8), 0.0, 5.0)
    vr_10_60 = np.clip(vol10 / np.maximum(sigma, 1e-8), 0.0, 5.0)
    vr_5_20[np.isnan(vol5) | np.isnan(vol20)] = np.nan
    vr_10_60[np.isnan(vol10) | np.isnan(sigma)] = np.nan
    add("vol_ratio_5_20", vr_5_20, +1, "C")
    add("vol_ratio_10_60", vr_10_60, +1, "C")
    add("vol_ratio_slope_5", vr_10_60 - _shift(vr_10_60, 5), +1, "C")

    # -----------------------------------------------------------------------
    # Family D1: Extrema Order (Codex) & Signed Levy Area (Gemini)
    # -----------------------------------------------------------------------
    for w_d1 in (10, 20):
        add(f"extrema_order_{w_d1}", _rolling_extrema_order(h, l, w_d1), -1, "D1")
        # Scale step increments by local causal sigma at evaluation bar:
        # Since Levy Area is bilinear in (dV, dX), compute raw area then divide by sigma^2
        raw_levy = _rolling_signed_levy_area(rng, np.nan_to_num(r1, nan=0.0), w_d1)
        levy_norm = np.where(np.isfinite(sigma), raw_levy / (sigma * sigma), np.nan)
        levy_norm[: w_d1] = np.nan
        add(f"signed_levy_area_{w_d1}", np.clip(levy_norm, -15.0, 15.0), -1, "D1")

    # -----------------------------------------------------------------------
    # Family D2: Detrended Residual Lag-1 Autocorr & Variance Ratio Spectrum
    # -----------------------------------------------------------------------
    detrended = c - mas[20]
    det_diff = detrended - _shift(detrended, 1)
    resid_ac1 = _rolling_lag1_autocorr(det_diff, 20)
    add("resid_ac1_20", resid_ac1, +1, "D2")
    sl20_8 = slopes_8.get(20, (mas[20] - _shift(mas[20], 8)) / (8.0 * sigma))
    add("resid_ac1_dir_20", resid_ac1 * np.tanh(sl20_8), -1, "D2")

    vr2 = _rolling_variance_ratio(c, 2, 30)
    vr4 = _rolling_variance_ratio(c, 4, 30)
    vr_ratio = np.clip(vr4 / np.maximum(vr2, 0.05), 0.0, 4.0)
    vr_ratio[np.isnan(vr2) | np.isnan(vr4)] = np.nan
    add("vr_2_30", np.clip(vr2, 0.0, 3.0), +1, "D2")
    add("vr_ratio_4_2", vr_ratio, +1, "D2")
    add("vr_delta_2_5", np.clip(vr2 - _shift(vr2, 5), -2.0, 2.0), +1, "D2")
    add("vr_dir_4_2", np.clip((vr4 - 1.0) * er_10, -3.0, 3.0), -1, "D2")

    # -----------------------------------------------------------------------
    # Family D3: Rogers-Satchell Energy Ratio (Gemini) & K_eff (Codex)
    # -----------------------------------------------------------------------
    rs_var = np.maximum(0.0, (h - c) * (h - o) + (l - c) * (l - o))  # EXACT EVEN >= 0
    body_raw = c - o
    signed_body_sq = np.sign(body_raw) * (body_raw * body_raw)       # EXACT ODD
    total_energy = rs_var + (body_raw * body_raw)                    # EXACT EVEN >= 0
    for span in (5, 10):
        num = _ewma_causal(signed_body_sq, span)
        den = _ewma_causal(total_energy, span)
        rs_e = np.where(den > EPS, num / np.maximum(den, EPS), 0.0)
        rs_e[np.isnan(num) | np.isnan(den)] = np.nan
        add(f"rs_energy_ratio_{span}", rs_e, -1, "D3")

    r1_sq = r1 * r1
    for w_k in (10, 20):
        s_abs = _rolling_sum(abs_r1, w_k)
        s_sq = _rolling_sum(r1_sq, w_k)
        k_eff = np.where(s_sq > EPS, (s_abs * s_abs) / (float(w_k) * np.maximum(s_sq, EPS)), 0.0)
        k_eff[np.isnan(s_abs) | np.isnan(s_sq)] = np.nan
        add(f"disp_concentration_{w_k}", np.clip(k_eff, 0.0, 1.0), +1, "D3")

    # -----------------------------------------------------------------------
    # Family D4: Causal Horizontal Extremum Sweep-and-Reclaim & Failed Pierces
    # -----------------------------------------------------------------------
    for L in (15, 45):
        # Strictly prior L-bar ceiling & floor (excludes current bar t!)
        prior_hi = _shift(_rolling_max(h, L), 1)
        prior_lo = _shift(_rolling_min(l, L), 1)
        prev_l = _shift(l, 1)
        prev_h = _shift(h, 1)
        min_l2 = np.minimum(l, prev_l)
        max_h2 = np.maximum(h, prev_h)

        # Bullish sweep below prior_lo + close reclaimed above prior_lo + strong close
        bull_sweep = np.where(
            (min_l2 < prior_lo) & (c > prior_lo) & (bar_wick_balance > 0.1),
            np.clip((c - min_l2) / sigma, 0.0, 5.0),
            0.0,
        )
        bear_sweep = np.where(
            (max_h2 > prior_hi) & (c < prior_hi) & (bar_wick_balance < -0.1),
            np.clip((max_h2 - c) / sigma, 0.0, 5.0),
            0.0,
        )
        sweep = np.where(np.isfinite(prior_lo) & np.isfinite(sigma), bull_sweep - bear_sweep, np.nan)
        add(f"horiz_sweep_reclaim_{L}", sweep, -1, "D4")

        # Failed-pierce intensity over trailing 15 bars (point-process count asymmetry)
        fail_up = ((h > prior_hi) & (c <= prior_hi)).astype(np.float64)
        fail_dn = ((l < prior_lo) & (c >= prior_lo)).astype(np.float64)
        fail_net = np.where(np.isfinite(prior_hi), fail_up - fail_dn, np.nan)
        add(f"failed_pierce_asym_{L}", _rolling_mean(fail_net, 15), -1, "D4")

    values = np.column_stack(cols) if cols else np.empty((n, 0), dtype=np.float64)
    parity_arr = np.asarray(parities, dtype=np.int8)
    valid_mask = np.all(np.isfinite(values), axis=1) & np.isfinite(sigma)

    return FeatureFrame(
        names=names,
        families=families,
        parity=parity_arr,
        values=values,
        robust_vol_log=sigma,
        robust_vol_price=robust_vol_price,
        valid_mask=valid_mask,
        cost_floor_mask=cost_floor_mask,
        ma_pool=pool,
    )


# ---------------------------------------------------------------------------
# Train-Fold-Only Deduplication & Robust Symmetry-Preserving Scaler
# ---------------------------------------------------------------------------

@dataclass
class TrainFoldPreprocessor:
    """Fit strictly inside a training fold: Spearman clustering deduplication + symmetry-safe scaling.

    Symmetry-safe scaling rule:
    - ODD features (`parity = -1`) are centered at `0.0` (NEVER shift mean/median!) and divided by
      robust scale `IQR/1.349` (or MAD) computed on `|x|` so `scale(-x) == -scale(x)` EXACTLY!
    - EVEN features (`parity = +1`) are centered at training median and scaled by IQR/1.349.
    """

    keep_indices: list[int]
    keep_names: list[str]
    keep_parity: np.ndarray
    centers: np.ndarray
    scales: np.ndarray
    clusters: list[list[str]]

    @classmethod
    def fit(
        cls,
        X_train: np.ndarray,
        names: list[str],
        parity: np.ndarray,
        *,
        corr_threshold: float = 0.80,
        max_subsample: int = 20000,
    ) -> "TrainFoldPreprocessor":
        from scipy.cluster.hierarchy import fcluster, linkage
        from scipy.spatial.distance import squareform
        from scipy.stats import spearmanr

        n_samples, n_feats = X_train.shape
        if n_feats == 0:
            return cls([], [], np.empty(0, dtype=np.int8), np.empty(0), np.empty(0), [])

        # Deterministic evenly spaced subsample for Spearman clustering if large
        if n_samples > max_subsample:
            idx = np.linspace(0, n_samples - 1, max_subsample, dtype=np.int64)
            X_sub = X_train[idx]
        else:
            X_sub = X_train

        # Guard zero-variance columns
        stds = np.std(X_sub, axis=0)
        non_const = np.where(stds > EPS)[0]
        if non_const.size == 0:
            keep = [0]
            clusters = [[names[0]]]
        elif non_const.size == 1:
            keep = [int(non_const[0])]
            clusters = [[names[int(non_const[0])]]]
        else:
            corr_res = spearmanr(X_sub[:, non_const], axis=0)
            corr = np.atleast_2d(np.nan_to_num(corr_res.statistic, nan=0.0))
            abs_corr = np.clip(np.abs(corr), 0.0, 1.0)
            np.fill_diagonal(abs_corr, 1.0)
            dist = np.maximum(0.0, 1.0 - abs_corr)
            np.fill_diagonal(dist, 0.0)
            Z = linkage(squareform(dist, checks=False), method="average")
            labels = fcluster(Z, t=max(1e-6, 1.0 - corr_threshold), criterion="distance")

            keep = []
            clusters = []
            for cl_id in sorted(np.unique(labels)):
                members_local = np.where(labels == cl_id)[0]
                members_global = [int(non_const[m]) for m in members_local]
                # Deterministic canonical rep: highest mean |corr| within cluster (medoid)
                if len(members_local) == 1:
                    rep = members_global[0]
                else:
                    sub_c = abs_corr[np.ix_(members_local, members_local)]
                    rep_local = int(np.argmax(np.mean(sub_c, axis=1)))
                    rep = members_global[rep_local]
                keep.append(rep)
                clusters.append([names[g] for g in members_global])
            keep.sort()

        keep_parity = parity[keep].copy()
        keep_names = [names[i] for i in keep]
        Xk = X_train[:, keep]

        centers = np.zeros(len(keep), dtype=np.float64)
        scales = np.ones(len(keep), dtype=np.float64)
        for j in range(len(keep)):
            col = Xk[:, j]
            if keep_parity[j] == -1:
                # ODD feature: center strictly at 0.0 to preserve exact R(x) = -x symmetry!
                centers[j] = 0.0
                q75 = float(np.percentile(np.abs(col), 75))
                sc = q75 / 0.67448975 if q75 > EPS else float(np.std(col))
                scales[j] = sc if sc > EPS else 1.0
            else:
                med = float(np.median(col))
                iqr = float(np.percentile(col, 75) - np.percentile(col, 25))
                sc = iqr / 1.3489795 if iqr > EPS else float(np.std(col))
                centers[j] = med
                scales[j] = sc if sc > EPS else 1.0

        return cls(
            keep_indices=keep,
            keep_names=keep_names,
            keep_parity=keep_parity,
            centers=centers,
            scales=scales,
            clusters=clusters,
        )

    def transform(self, X: np.ndarray, clip_z: float = 8.0) -> np.ndarray:
        if not self.keep_indices:
            return np.empty((X.shape[0], 0), dtype=np.float64)
        Xk = X[:, self.keep_indices]
        Z = (Xk - self.centers) / self.scales
        if clip_z > 0:
            Z = np.clip(Z, -clip_z, clip_z)
        return Z
