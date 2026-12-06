"""Strictly causal, dimensionless, 100% algebraically mirror-symmetric feature factory (v5.5).

All OHLC geometry is computed in anchor-centered log-price space (`o=ln O - ln C0, ...`),
scaled by a slow robust volatility denominator (`rolling_median_60` of log True Range)
to eliminate low-volatility denominator self-excitation.

Under exact log-reflection (`p' = C0 - p`, swapping `h' = C0 - l`, `l' = C0 - h`):
- Every EVEN feature (`parity = +1`) is invariant to machine precision (< 1e-12).
- Every ODD feature (`parity = -1`) flips sign to machine precision (< 1e-12).
- Note on fixed-RMB exchange `tick`: `cost_floor_mask` uses the instrument's actual RMB tick
  relative to price (`cost_1t_price / close`), which is identical for long & short on the same bar
  (zero directional bias), while naturally scaling inversely with price under global synthetic
  inversion `P' = anchor^2 / P`.

Feature families:
- Family A: MA cluster dynamics (full 3..600 pool), multi-scale slopes, curvatures, fast-slow diffs.
- Family B: Orthogonal 3-DOF single-bar geometry + multi-bar body evolution, Kaufman ER, Donchian.
- Family C: MA x K-line interaction + multi-scale volatility compression ratios.
- Family D (orthogonal phase-transition additions):
  D1: Extrema temporal order & Signed Levy Area.
  D2: Detrended residual lag-1 autocovariance & Variance Ratio spectrum transition.
  D3: Rogers-Satchell drift-free churn energy ratio & displacement concentration K_eff.
  D4: Strictly causal horizontal extremum sweep-and-reclaim & failed-pierce intensity.
- Family E (v5.5 Panoramic Multi-Scale Macro Vision — 20 columns, chunk-vectorized):
  E1: Macro horizontal wall room-to-wall & breakout excess (`W in {160, 480}`, 6 cols).
  E2: Rolling causal synthetic HTF bar geometry (`M in {12, 48}`, 4 cols).
  E3: Macro Kaufman ER & multi-scale ER alignment (`W=160`, 2 cols).
  E4: Macro box span compression ratio (`W=160`, 1 col).
  E5: Pure-price TPO Soft-Mode POC (log-domain softmax against underflow), escape velocity,
      vacuum density & wall hardness asymmetry (`W=240, G=21`, 4 cols).
  E6: Consecutive `K=12` non-overlapping causal `M=12` HTF bar swing stepping (dimensionless
      equal-high tolerance), megaphone chop & channel linearity (3 cols).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
import pandas as pd

from .data_guard import OHLCVSeries, get_ma_pool_for_tf

EPS = 1e-12
ROBUST_VOL_WINDOW = 60
SHORT_VOL_WINDOWS = (5, 10, 20)

BASE_ABCD_FAMILIES: tuple[str, ...] = ("A", "B", "C", "D1", "D2", "D3", "D4")
MACRO_E_FAMILIES: tuple[str, ...] = ("E1", "E2", "E3", "E4", "E5", "E6")
ALL_FAMILIES: tuple[str, ...] = BASE_ABCD_FAMILIES + MACRO_E_FAMILIES
FSM_F_FAMILIES: tuple[str, ...] = ("F1",)
ALL_FAMILIES_WITH_F: tuple[str, ...] = ALL_FAMILIES + FSM_F_FAMILIES


def _run_one_sided_pullback_fsm(
    u_o: np.ndarray,
    u_fav: np.ndarray,
    u_adv: np.ndarray,
    u_c: np.ndarray,
    m5: np.ndarray,
    m10: np.ndarray,
    m20: np.ndarray,
    m60: np.ndarray,
    sigma: np.ndarray,
    *,
    k_confirm: int = 3,
    max_ordinal: int = 5,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Strictly causal one-sided pullback state machine in log-price space (v5.8.1).

    Uses dimensionless tie tolerance `1e-9 * max(sigma[t], 1e-8)` on every inequality so running
    on bull (`+lc, +lh, +ll`) vs bear (`-lc, -ll, -lh`) guarantees exact `< 1e-12` P -> P' mirror symmetry.
    """
    n = u_c.shape[0]
    age_out = np.full(n, np.nan, dtype=np.float64)
    ord_out = np.full(n, np.nan, dtype=np.float64)
    depth_out = np.full(n, np.nan, dtype=np.float64)
    reclaim_out = np.full(n, np.nan, dtype=np.float64)

    active = False
    confirm_run = 0
    age = 0
    ordinal = 0
    in_pb = False
    reclaim_fired_in_pb = False
    cur_depth = 0.0
    bars_since_touch = 0

    for t in range(n):
        sig_t = float(sigma[t])
        v5, v10, v20, v60 = float(m5[t]), float(m10[t]), float(m20[t]), float(m60[t])
        if not (np.isfinite(sig_t) and sig_t > 1e-10 and np.isfinite(v5) and np.isfinite(v10) and np.isfinite(v20) and np.isfinite(v60)):
            active = False
            confirm_run = 0
            age = 0
            ordinal = 0
            in_pb = False
            reclaim_fired_in_pb = False
            cur_depth = 0.0
            bars_since_touch = 0
            continue

        uo = float(u_o[t])
        ua = float(u_adv[t])
        uc = float(u_c[t])
        _ = u_fav
        tol = 1e-9 * max(sig_t, 1e-8)

        aligned_raw = (
            ((v5 - v10) > tol)
            and ((v10 - v20) > tol)
            and ((v20 - v60) > tol)
            and (((v10 - v60) / sig_t) >= 0.30 + 1e-9)
        )

        # 1) Check structural invalidation first if currently active (v5.8.4 Patch 6.4: anchor on MA20<=MA60 so medium pullbacks keep ordinal)
        if active:
            if (uc < v60 - 0.25 * sig_t - tol) or ((v20 - v60) <= tol):
                active = False
                confirm_run = 0
                age = 0
                ordinal = 0
                in_pb = False
                reclaim_fired_in_pb = False
                cur_depth = 0.0
                bars_since_touch = 0

        # 2) Activation (strictly at k_confirm-th close, ZERO backfill) or age step
        if not active:
            if aligned_raw:
                confirm_run += 1
                if confirm_run >= k_confirm:
                    active = True
                    age = 1
                    ordinal = 0
                    in_pb = False
                    reclaim_fired_in_pb = False
                    cur_depth = 0.0
                    bars_since_touch = 0
            else:
                confirm_run = 0
        else:
            age += 1

        # 3) Pullback entry, sustained depth tracking, ONE-SHOT reclaim latch (v5.8.2), and recovery unlock
        reclaim_now = 0.0
        if active:
            touched_zone = ua <= (v20 + 0.15 * sig_t + tol)
            if not in_pb:
                if touched_zone:
                    in_pb = True
                    reclaim_fired_in_pb = False
                    ordinal = min(ordinal + 1, max_ordinal)
                    cur_depth = max(0.0, (v20 - ua) / sig_t)
                    bars_since_touch = 0
                    if ((uc - v20) > tol) and ((uc - uo) > tol):
                        reclaim_now = 1.0
                        reclaim_fired_in_pb = True
            else:
                cur_depth = max(cur_depth, (v20 - ua) / sig_t)
                if touched_zone:
                    bars_since_touch = 0
                else:
                    bars_since_touch += 1
                if (not reclaim_fired_in_pb) and ((uc - v20) > tol) and ((uc - uo) > tol):
                    reclaim_now = 1.0
                    reclaim_fired_in_pb = True
                # Recovery detachment unlock: allows a FUTURE drop into MA20 zone to increment ordinal & re-arm latch!
                if (uc >= v10 + 0.25 * sig_t + tol) and (bars_since_touch >= 2):
                    in_pb = False
                    reclaim_fired_in_pb = False
                    cur_depth = 0.0
                    reclaim_now = 0.0

        age_out[t] = float(age)
        ord_out[t] = float(ordinal)
        depth_out[t] = float(cur_depth)
        reclaim_out[t] = float(reclaim_now)

    return age_out, ord_out, depth_out, reclaim_out


@dataclass
class FeatureFrame:
    """Feature matrix with explicit parity (+1 even / -1 odd) and family attribution."""

    names: list[str]
    families: dict[str, str]     # feature_name -> 'A' | 'B' | 'C' | 'D1' | 'D2' | 'D3' | 'D4'
    parity: np.ndarray           # int8 array (+1 even, -1 odd), shape (F,)
    values: np.ndarray           # float64 array, shape (N, F)
    robust_vol_log: np.ndarray   # float64 array, shape (N,) -- slow robust log TR median
    robust_vol_price: np.ndarray # float64 array, shape (N,) -- robust_vol_log * close
    causal_vol_pct: np.ndarray   # float64 array, shape (N,) -- per-symbol causal vol rank in [0, 1]
    valid_mask: np.ndarray       # bool array, shape (N,) -- all features finite & post-warmup
    cost_floor_mask: np.ndarray  # bool array, shape (N,) -- passes dead-water cost & tick floor
    ma_pool: tuple[int, ...]
    ma60_slope_8: np.ndarray | None = None  # standalone baseline MA60 8-bar slope (decoupled from Family A)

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
            causal_vol_pct=self.causal_vol_pct,
            valid_mask=self.valid_mask,
            cost_floor_mask=self.cost_floor_mask,
            ma_pool=self.ma_pool,
            ma60_slope_8=self.ma60_slope_8,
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
    include_families: Sequence[str] = ALL_FAMILIES,
) -> FeatureFrame:
    """Compute full v5.5 causal, dimensionless, log-symmetric feature frame on OHLCVSeries.

    Enforces `valid_mask &= series.eval_window_mask` so read-only warmup prefix bars
    (`eval_window_mask == False`) NEVER enter training, validation, or preprocessor quantiles.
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

    # Dead-water physical cost floor (execution eligibility mask, NOT an input feature; v5.8 unified conservative fee)
    cost_1t_price = series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)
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
    # Always ensure MA5..MA120 exist for cross-family interactions, ribbon order & MA60 baseline
    for req_k in (5, 10, 20, 35, 60, 120):
        if req_k not in mas:
            mas[req_k] = _rolling_mean(c, req_k)
    standalone_ma60_slope_8 = (mas[60] - _shift(mas[60], 8)) / (8.0 * sigma)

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

    # v5.6: 6-line MA ribbon ordering completeness across (5, 10, 20, 35, 60, 120) — exact ODD (< 1e-12)
    rib_keys = [k for k in (5, 10, 20, 35, 60, 120) if k in mas]
    if len(rib_keys) >= 3:
        rib_stack = np.vstack([mas[k] for k in rib_keys])
        rib_valid = np.all(np.isfinite(rib_stack), axis=0) & np.isfinite(sigma)
        tol_rib = 1e-9 * np.where(rib_valid, sigma, 1.0)
        pair_sum = np.zeros(n, dtype=np.float64)
        n_pairs = 0
        for idx_a in range(len(rib_keys)):
            for idx_b in range(idx_a + 1, len(rib_keys)):
                diff_ab = rib_stack[idx_a] - rib_stack[idx_b]
                pair_sum += np.where(diff_ab > tol_rib, 1.0, np.where(diff_ab < -tol_rib, -1.0, 0.0))
                n_pairs += 1
        rib_order = np.where(rib_valid, pair_sum / float(n_pairs), np.nan)
        add("ma_ribbon_order", rib_order, -1, "A")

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

    # -----------------------------------------------------------------------
    # Family E (v5.5): Panoramic Multi-Scale Macro Vision (E1 ~ E6, 20 cols)
    # -----------------------------------------------------------------------
    # Precompute E1/E4 prior-window walls only when needed
    prior_walls: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    need_walls: set[int] = set()
    if "E1" in fam_set:
        need_walls.update((160, 480))
    if "E4" in fam_set:
        need_walls.add(160)
    for w_m in sorted(need_walls):
        hw = _shift(_rolling_max(h, w_m), 1)
        lw = _shift(_rolling_min(l, w_m), 1)
        prior_walls[w_m] = (hw, lw, hw - lw)

    # E1: Macro horizontal wall room-to-wall & breakout excess (6 cols)
    if "E1" in fam_set:
        for w_m in (160, 480):
            hw, lw, sw = prior_walls[w_m]
            ok_w = np.isfinite(hw) & np.isfinite(lw) & np.isfinite(sigma)
            mid_w = 0.5 * (hw + lw)
            # Algebraically exact odd form `2*(c - mid)/S` (avoids float `-1` cancellation drift)
            box_pos = np.where(ok_w, np.clip(2.0 * (c - mid_w) / np.maximum(sw, EPS), -1.5, 1.5), np.nan)
            r_up = np.where(ok_w, np.clip((hw - c) / sigma, 0.0, 30.0), np.nan)
            r_dn = np.where(ok_w, np.clip((c - lw) / sigma, 0.0, 30.0), np.nan)
            room_asym = np.where(ok_w, (r_up - r_dn) / (r_up + r_dn + EPS), np.nan)
            brk_exc = np.where(
                ok_w,
                np.clip((c - hw) / sigma, 0.0, 5.0) - np.clip((lw - c) / sigma, 0.0, 5.0),
                np.nan,
            )
            add(f"macro_box_pos_{w_m}", box_pos, -1, "E1")
            add(f"macro_room_asym_{w_m}", room_asym, -1, "E1")
            add(f"macro_breakout_excess_{w_m}", brk_exc, -1, "E1")

    # E2: Rolling causal synthetic HTF single-bar geometry (4 cols)
    htf_hl_cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    need_htf: set[int] = set()
    if "E2" in fam_set:
        need_htf.update((12, 48))
    if "E6" in fam_set:
        need_htf.add(12)
    for m_htf in sorted(need_htf):
        htf_hl_cache[m_htf] = (_rolling_max(h, m_htf), _rolling_min(l, m_htf))

    if "E2" in fam_set:
        for m_htf in (12, 48):
            o_m = _shift(o, m_htf - 1)
            h_m, l_m = htf_hl_cache[m_htf]
            c_m = c
            rng_m = h_m - l_m
            ok_m = np.isfinite(o_m) & np.isfinite(h_m) & np.isfinite(sigma)
            body_m = np.where(ok_m, np.clip((c_m - o_m) / (sigma * np.sqrt(float(m_htf))), -6.0, 6.0), np.nan)
            wick_m = np.where(
                ok_m,
                ((np.minimum(o_m, c_m) - l_m) - (h_m - np.maximum(o_m, c_m))) / np.maximum(rng_m, EPS),
                np.nan,
            )
            add(f"htf_body_{m_htf}", body_m, -1, "E2")
            add(f"htf_wick_balance_{m_htf}", wick_m, -1, "E2")

    # E3: Macro Kaufman ER & multi-scale ER alignment (2 cols)
    if "E3" in fam_set:
        c160 = _shift(c, 160)
        path160 = _rolling_sum(abs_r1, 160)
        ok160 = np.isfinite(c160) & np.isfinite(path160)
        er_160 = np.where(ok160, (c - c160) / (path160 + EPS), np.nan)
        c10 = _shift(c, 10)
        path10 = _rolling_sum(abs_r1, 10)
        ok10 = np.isfinite(c10) & np.isfinite(path10)
        er_10_e = np.where(ok10, (c - c10) / (path10 + EPS), np.nan)
        add("macro_kaufman_er_160", er_160, -1, "E3")
        add("multiscale_er_align", er_10_e * er_160, +1, "E3")

    # E4: Macro box span compression (1 col)
    if "E4" in fam_set:
        hw160, lw160, sw160 = prior_walls[160]
        ok_e4 = np.isfinite(sw160) & np.isfinite(sigma)
        span_comp = np.where(ok_e4, np.clip(sw160 / (sigma * np.sqrt(160.0)), 0.0, 6.0), np.nan)
        add("macro_span_compression_160", span_comp, +1, "E4")

    # E5: Pure-price TPO Soft-Mode POC (log-domain softmax, chunk-vectorized) & wall hardness (4 cols)
    if "E5" in fam_set:
        w_poc = 240
        g_pts = 21
        half_k = g_pts // 2
        # Bitwise-exact symmetric grid in [-1, +1] so u[g_pts - 1 - m] == -u[m]
        half_u = np.linspace(-1.0, 0.0, half_k + 1, dtype=np.float64)
        u_grid = np.concatenate([half_u[:-1], np.array([0.0], dtype=np.float64), -half_u[:-1][::-1]])
        abs_u_half = np.abs(u_grid[:half_k])

        tpo_poc_dist = np.full(n, np.nan, dtype=np.float64)
        tpo_vacuum = np.full(n, np.nan, dtype=np.float64)
        wall_hardness = np.full(n, np.nan, dtype=np.float64)

        if n > w_poc:
            # Row `k` covers strictly prior `[t - w_poc, t - 1]` for `t = k + w_poc`
            h_views = sliding_window_view(h[:-1], w_poc)
            l_views = sliding_window_view(l[:-1], w_poc)
            m_total = h_views.shape[0]
            chunk_sz = 1024
            for st in range(0, m_total, chunk_sz):
                ed = min(m_total, st + chunk_sz)
                t_sl = slice(st + w_poc, ed + w_poc)
                sig_b = sigma[t_sl]
                ok_b = np.isfinite(sig_b)
                if not np.any(ok_b):
                    continue
                h_win = h_views[st:ed]
                l_win = l_views[st:ed]
                c_b = c[t_sl]
                sig_safe = np.where(ok_b, np.maximum(sig_b, 1e-8), 1.0)
                inv_half_sig = 2.0 / sig_safe

                hw_b = np.max(h_win, axis=1)
                lw_b = np.min(l_win, axis=1)
                mid_b = 0.5 * (hw_b + lw_b)
                sw_b = hw_b - lw_b

                # Loop over 21 grid points -> (B, 240) stays in L2 cache (<10 MB peak RAM, fast)
                tau = np.empty((ed - st, g_pts), dtype=np.float64)
                for m_idx in range(g_pts):
                    g_m = mid_b + 0.5 * sw_b * u_grid[m_idx]
                    d_m = np.maximum(0.0, g_m[:, None] - h_win) + np.maximum(0.0, l_win - g_m[:, None])
                    tau[:, m_idx] = np.mean(np.exp(-d_m * inv_half_sig[:, None]), axis=1)

                # Log-domain 6th-power softmax (prevents float underflow on wide trend boxes!)
                z_log = 6.0 * np.log(np.maximum(tau, 1e-300))
                z_log -= np.max(z_log, axis=1, keepdims=True)
                ew = np.exp(z_log)
                # Symmetric pairwise summation for bit-exact reflection invariance
                denom = ew[:, half_k] + np.sum(ew[:, :half_k] + ew[:, g_pts - 1 : half_k : -1], axis=1)
                w_soft = ew / np.maximum(denom[:, None], EPS)
                pair_diff = (w_soft[:, g_pts - 1 : half_k : -1] - w_soft[:, :half_k]) * abs_u_half[None, :]
                poc_b = mid_b + 0.5 * sw_b * np.sum(pair_diff, axis=1)

                d_cur = np.maximum(0.0, c_b[:, None] - h_win) + np.maximum(0.0, l_win - c_b[:, None])
                vac_b = np.mean(np.exp(-d_cur * inv_half_sig[:, None]), axis=1)

                d_top = np.mean(h_win >= (hw_b - sig_safe)[:, None], axis=1)
                d_bot = np.mean(l_win <= (lw_b + sig_safe)[:, None], axis=1)
                wh_b = (d_bot - d_top) / (d_bot + d_top + EPS)

                tpo_poc_dist[t_sl] = np.where(ok_b, np.clip((c_b - poc_b) / sig_safe, -15.0, 15.0), np.nan)
                tpo_vacuum[t_sl] = np.where(ok_b, vac_b, np.nan)
                wall_hardness[t_sl] = np.where(ok_b, wh_b, np.nan)

        tpo_esc_vel = tpo_poc_dist - _shift(tpo_poc_dist, 5)
        add("tpo_poc_dist_240", tpo_poc_dist, -1, "E5")
        add("tpo_poc_escape_vel_240", tpo_esc_vel, -1, "E5")
        add("tpo_vacuum_density_240", tpo_vacuum, +1, "E5")
        add("macro_wall_hardness_asym_240", wall_hardness, -1, "E5")

    # E6: Consecutive K=12 non-overlapping causal M=12 HTF bar swing stepping & megaphone chop (3 cols)
    if "E6" in fam_set:
        m_seq = 12
        k_seq = 12
        total_span = m_seq * k_seq  # 144 base bars
        swing_step = np.full(n, np.nan, dtype=np.float64)
        megaphone = np.full(n, np.nan, dtype=np.float64)
        chan_lin = np.full(n, np.nan, dtype=np.float64)

        if n >= total_span:
            h12, l12 = htf_hl_cache[m_seq]
            # Stride-12 view over valid rolling-12 arrays starting at index `m_seq - 1`:
            # window length `(k_seq - 1) * m_seq + 1 = 133` -> `[:, ::12]` selects exact K=12 non-overlapping bars!
            win_len = (k_seq - 1) * m_seq + 1
            h_seq = sliding_window_view(h12[m_seq - 1 :], win_len)[:, ::m_seq]
            l_seq = sliding_window_view(l12[m_seq - 1 :], win_len)[:, ::m_seq]
            c_seq = sliding_window_view(c[m_seq - 1 :], win_len)[:, ::m_seq]
            t_start = total_span - 1  # 143
            sig_e6 = sigma[t_start:]
            ok_e6 = np.isfinite(sig_e6)

            # Dimensionless equal-high/low tolerance `1e-9 * sigma_t` (reflection-invariant!)
            tol_step = 1e-9 * np.where(ok_e6, np.maximum(sig_e6, 1e-8), 1.0)[:, None]
            dh_raw = h_seq[:, 1:] - h_seq[:, :-1]
            dl_raw = l_seq[:, 1:] - l_seq[:, :-1]
            dh_sgn = np.where(dh_raw > tol_step, 1.0, np.where(dh_raw < -tol_step, -1.0, 0.0))
            dl_sgn = np.where(dl_raw > tol_step, 1.0, np.where(dl_raw < -tol_step, -1.0, 0.0))

            step_val = 0.5 * np.mean(dh_sgn + dl_sgn, axis=1)
            mega_val = np.mean((dh_sgn * dl_sgn < 0.0).astype(np.float64), axis=1)

            t_vec = np.arange(k_seq, dtype=np.float64) - 0.5 * float(k_seq - 1)
            t_ss = float(np.sum(t_vec * t_vec))
            c_cent = c_seq - np.mean(c_seq, axis=1, keepdims=True)
            num_r = np.sum(c_cent * t_vec[None, :], axis=1)
            den_r = np.sqrt(np.sum(c_cent * c_cent, axis=1) * t_ss)
            lin_val = np.where(den_r > 1e-12 * np.where(ok_e6, sig_e6, 1.0), num_r / np.maximum(den_r, EPS), 0.0)

            swing_step[t_start:] = np.where(ok_e6, step_val, np.nan)
            megaphone[t_start:] = np.where(ok_e6, mega_val, np.nan)
            chan_lin[t_start:] = np.where(ok_e6, np.clip(lin_val, -1.0, 1.0), np.nan)

        add("htf_swing_step_12x12", swing_step, -1, "E6")
        add("htf_megaphone_chop_12x12", megaphone, +1, "E6")
        add("htf_channel_linearity_12x12", chan_lin, -1, "E6")

    # -----------------------------------------------------------------------
    # Family F1 (v5.8.1): Strictly Log-Mirror-Symmetric Causal Pullback FSM (4 ODD cols)
    # Distinguishes 1 deep sustained pullback from 3 independent pullbacks after recovery detach.
    # -----------------------------------------------------------------------
    if "F1" in fam_set:
        m5_a, m10_a, m20_a, m60_a = mas[5], mas[10], mas[20], mas[60]
        age_b, ord_b, dep_b, rec_b = _run_one_sided_pullback_fsm(
            o, h, l, c, m5_a, m10_a, m20_a, m60_a, sigma
        )
        age_s, ord_s, dep_s, rec_s = _run_one_sided_pullback_fsm(
            -o, -l, -h, -c, -m5_a, -m10_a, -m20_a, -m60_a, sigma
        )
        add("fsm_regime_age_norm", np.tanh((age_b - age_s) / 24.0), -1, "F1")
        add("fsm_pullback_ordinal", (ord_b - ord_s) / 5.0, -1, "F1")
        add("fsm_pullback_max_depth", np.clip(dep_b - dep_s, -6.0, 6.0), -1, "F1")
        add("fsm_reclaim_trigger", rec_b - rec_s, -1, "F1")

    values = np.column_stack(cols) if cols else np.empty((n, 0), dtype=np.float64)
    parity_arr = np.asarray(parities, dtype=np.int8)

    # Strictly causal per-symbol expanding-then-rolling volatility percentile rank (v5.3 Audit Fix #6)
    # Compares each symbol ONLY to its own trailing history (zero cross-symbol beta mixing, zero future leak).
    causal_vol_pct = np.full(n, np.nan, dtype=np.float64)
    vol_rank_window = 240
    min_vol_hist = 30
    for i in range(n):
        if not np.isfinite(sigma[i]):
            continue
        lo_i = max(0, i - vol_rank_window + 1)
        hist = sigma[lo_i : i + 1]
        hist_fin = hist[np.isfinite(hist)]
        if hist_fin.size >= min_vol_hist:
            cur = sigma[i]
            lt = float(np.sum(hist_fin < cur))
            eq = float(np.sum(hist_fin == cur))
            causal_vol_pct[i] = (lt + 0.5 * (eq - 1.0)) / max(1.0, float(hist_fin.size - 1))

    # v5.5 Physical Warmup Isolation: read-only warmup prefix bars (`eval_window_mask == False`)
    # can NEVER appear in `valid_mask` (zero leakage into folds, preprocessing, or metrics)!
    eval_mask = (
        np.asarray(series.eval_window_mask, dtype=bool)
        if series.eval_window_mask is not None
        else np.ones(n, dtype=bool)
    )
    valid_mask = (
        eval_mask
        & np.all(np.isfinite(values), axis=1)
        & np.isfinite(sigma)
        & np.isfinite(causal_vol_pct)
    )

    return FeatureFrame(
        names=names,
        families=families,
        parity=parity_arr,
        values=values,
        robust_vol_log=sigma,
        robust_vol_price=robust_vol_price,
        causal_vol_pct=causal_vol_pct,
        valid_mask=valid_mask,
        cost_floor_mask=cost_floor_mask,
        ma_pool=pool,
        ma60_slope_8=standalone_ma60_slope_8,
    )


# ---------------------------------------------------------------------------
# Train-Fold-Only Deduplication & Robust Symmetry-Preserving Scaler (v5.3)
# ---------------------------------------------------------------------------

def _cluster_single_parity_pool(
    X_sym_pool: np.ndarray,
    global_indices: list[int],
    names: list[str],
    corr_threshold: float,
) -> tuple[list[int], list[list[str]]]:
    """Cluster features within ONE pure parity pool (EVEN-only or ODD-only) on mirrored data.

    v5.3 Audit Fix #5:
    - Never merges odd directional features with even volatility features.
    - Computes Spearman rank correlation on the reflection-symmetrized matrix `[X, R(X)]` so
      the correlation matrix is algebraically invariant to reflecting input prices `P -> P'`.
    - Breaks medoid ties deterministically via `round(mean_corr, 9)` then smallest global index,
      eliminating `1e-16` float-tie flips on 2-member clusters.
    """
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import squareform
    from scipy.stats import spearmanr

    if not global_indices:
        return [], []

    stds = np.std(X_sym_pool, axis=0)
    non_const_local = np.where(stds > EPS)[0]
    if non_const_local.size == 0:
        return [], []
    if non_const_local.size == 1:
        g0 = global_indices[int(non_const_local[0])]
        return [g0], [[names[g0]]]

    if non_const_local.size == 2:
        # Patch 2C (v5.8.3): scipy.stats.spearmanr returns a 0-d scalar for 2 columns -> construct 2x2 explicitly!
        corr_res = spearmanr(X_sym_pool[:, non_const_local[0]], X_sym_pool[:, non_const_local[1]])
        r_val = float(corr_res.statistic)
        r_clean = r_val if np.isfinite(r_val) else 0.0
        corr = np.array([[1.0, r_clean], [r_clean, 1.0]], dtype=np.float64)
    else:
        corr_res = spearmanr(X_sym_pool[:, non_const_local], axis=0)
        corr = np.atleast_2d(np.nan_to_num(corr_res.statistic, nan=0.0))
    abs_corr = np.clip(np.abs(corr), 0.0, 1.0)
    np.fill_diagonal(abs_corr, 1.0)
    # Round distance matrix to 1e-10 so 1e-16 reflection rounding cannot alter dendrogram splits
    dist = np.round(np.maximum(0.0, 1.0 - abs_corr), 10)
    np.fill_diagonal(dist, 0.0)
    Z = linkage(squareform(dist, checks=False), method="average")
    labels = fcluster(Z, t=max(1e-6, 1.0 - corr_threshold), criterion="distance")

    keep: list[int] = []
    clusters: list[list[str]] = []
    for cl_id in sorted(np.unique(labels)):
        members_in_nc = np.where(labels == cl_id)[0]
        members_global = [global_indices[int(non_const_local[m])] for m in members_in_nc]
        if len(members_in_nc) == 1:
            rep = members_global[0]
        else:
            sub_c = abs_corr[np.ix_(members_in_nc, members_in_nc)]
            mean_c = np.mean(sub_c, axis=1)
            # Deterministic canonical tie-breaker: highest rounded mean |corr|, then smallest global idx
            best_key = None
            rep = members_global[0]
            for pos_m, g_idx in enumerate(members_global):
                key = (-round(float(mean_c[pos_m]), 9), g_idx)
                if best_key is None or key < best_key:
                    best_key = key
                    rep = g_idx
        keep.append(rep)
        clusters.append([names[g] for g in members_global])
    return keep, clusters


@dataclass
class TrainFoldPreprocessor:
    """Fit strictly inside a training fold: parity-separated Spearman deduplication + symmetry-safe scaling.

    v5.3 Hardened Symmetry Guarantees:
    - EVEN (`+1`) and ODD (`-1`) features are clustered in completely separate pools on `[X, R(X)]`.
    - ODD features are centered strictly at `0.0` and scaled by robust `|x|` dispersion so `scale(-x) == -scale(x)`.
    - EVEN features are centered at median and scaled by IQR/1.349.
    - Fitting on `X` vs fitting on `R(X)` produces BIT-IDENTICAL `keep_indices`, `centers`, and `scales`!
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
        n_samples, n_feats = X_train.shape
        if n_feats == 0:
            return cls([], [], np.empty(0, dtype=np.int8), np.empty(0), np.empty(0), [])

        if n_samples > max_subsample:
            idx = np.linspace(0, n_samples - 1, max_subsample, dtype=np.int64)
            X_sub = X_train[idx]
        else:
            X_sub = X_train

        # Reflection-symmetrize sub-matrix for exact P -> P' invariance of rank correlations
        X_sym = np.vstack([X_sub, X_sub * parity.astype(np.float64)])

        even_idx = [j for j in range(n_feats) if int(parity[j]) == 1]
        odd_idx = [j for j in range(n_feats) if int(parity[j]) == -1]

        keep_even, cl_even = _cluster_single_parity_pool(
            X_sym[:, even_idx] if even_idx else np.empty((X_sym.shape[0], 0)),
            even_idx,
            names,
            corr_threshold,
        )
        keep_odd, cl_odd = _cluster_single_parity_pool(
            X_sym[:, odd_idx] if odd_idx else np.empty((X_sym.shape[0], 0)),
            odd_idx,
            names,
            corr_threshold,
        )

        keep = sorted(keep_even + keep_odd)
        clusters = cl_even + cl_odd
        if not keep:
            keep = [0]
            clusters = [[names[0]]]

        keep_parity = parity[keep].copy()
        keep_names = [names[i] for i in keep]
        Xk = X_train[:, keep]

        centers = np.zeros(len(keep), dtype=np.float64)
        scales = np.ones(len(keep), dtype=np.float64)
        for j in range(len(keep)):
            col = Xk[:, j]
            if keep_parity[j] == -1:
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
