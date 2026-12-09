"""Pure-OHLC Dimensionless CUSUM Structural Changepoint Detector (`cusum_changepoint.py`, v6.1+).

Implements the two-use / one-ban Page (1954) one-sided CUSUM changepoint framework strictly on
pure OHLC bar-order sequences (`D-75`, zero volume/OI, zero calendar/clock hardcoding):

1. **Use 1 — Pre-Entry / Breakout Changepoint Probe (`cusum_breakout_surge`)**:
   Measures structural regime break out of a prior consolidation window `[t* - W_pre, t* - W_recent)`
   (default `40` bars baseline vs last `6` bars breakout accumulation):
   - Baseline quietness anchor `sigma_pre`: median ATR-normalized absolute bar return + fast-MA slope
     magnitude over the prior quiet window `[t* - 40, t* - 6)`.
   - Directed one-sided Page CUSUM recursion over `[t* - 24, t*]`:
         `z_k = (sgn * (C[k] - C[k-1]) / ATR14[k]) / max(sigma_pre, 0.35)`
         `S_pos[k] = max(0.0, S_pos[k-1] + z_k - kappa_drift)`
   - Final dimensionless statistic `cusum_breakout_surge(t*) = clip(S_pos[t*], 0.0, 8.0)`.
   High values certify a genuine multi-bar statistical structural break out of tight quietness
   (separating real consolidation breakouts from single-bar noise spikes inside wide chop).

2. **Use 2 — High-Profit (`>= +1.5R`) Momentum-Decay Harvest Lock (`check_cusum_high_profit_decay_exit`)**:
   Tracks directed bar-return innovation relative to peak post-entry impulse velocity:
         `u_j = sgn * (C[j] - C[j-1]) / max(ATR14[j], eps)`
         `D_neg[j] = max(0.0, D_neg[j-1] + (-u_j - kappa_decay))`
   - **HARD CONSTITUTIONAL BAN ON EARLY SCRATCH (`KF-16` & `v6.1` OOF evidence)**:
     Whenever unrealized profit `< min_profit_lock_r` (hard floor `>= 1.5R`; calling with `< 1.5R`
     raises `ValueError`), CUSUM decay exit is PHYSICALLY DISABLED (`False`) so early trend pullbacks
     are never shaken out!
   - Once unrealized close profit `>= min_profit_lock_r` (`>= +1.5R`), if `D_neg[j] >= h_decay`,
     triggers `next_open` profit harvest so capital locks in the swing and hands over to `WaveRelayEngine`.

Constitutional Locks:
- 100% Pure OHLC (`volume_oi_hook=True` raises `ValueError`).
- Strictly causal: `t*` reads ONLY `<= t*` (`0.0` diff under arbitrary future mutation).
- Exact mirror symmetry `P' = K - P, sgn' = -sgn` (`< 1e-12`).
- Exact positive scale invariance `P'' = alpha * P, alpha > 0` (`< 1e-12`).
- Total core free parameters: `2` (`kappa_drift = 0.35`, `h_decay = 1.15`), well within `<= 5` constitutional cap.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from ..data_guard import OHLCVSeries
from ..phase3_atlas.wide_context_features import SeriesFeatureCache, _clip_f

CUSUM_PROBE_NAME = "cusum_breakout_surge"
CUSUM_PROBE_CN_NAME = "盘整破局单侧累积和变点强度"

# Hard constitutional floor forbidding `< 1.5R` early scratch (KF-16 & v6.1 OOF empirical proof)
MIN_ALLOWED_PROFIT_LOCK_R = 1.50


@dataclass(frozen=True)
class CusumExitConfig:
    """Two-parameter pure-OHLC high-profit CUSUM momentum-decay harvest specification."""

    min_profit_lock_r: float = 1.50  # MUST be >= 1.50R (early scratch physically banned!)
    kappa_decay: float = 0.25        # Reference negative drift allowance (in ATR units)
    h_decay: float = 1.10            # One-sided Page CUSUM decision threshold (in ATR units)

    def __post_init__(self) -> None:
        if float(self.min_profit_lock_r) < MIN_ALLOWED_PROFIT_LOCK_R - 1e-12:
            raise ValueError(
                f"Early CUSUM scratch below +{MIN_ALLOWED_PROFIT_LOCK_R:.2f}R is constitutionally banned "
                f"(KF-16 / v6.1 OOF): got min_profit_lock_r={self.min_profit_lock_r}"
            )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_cusum_breakout_surge(
    cache: SeriesFeatureCache,
    t_star: int,
    sgn: int,
    fms: tuple[int, int, int] = (10, 20, 35),
    *,
    kappa_drift: float = 0.35,
    pre_window: int = 40,
    scan_window: int = 16,
    volume_oi_hook: bool = False,
) -> float:
    """Compute dimensionless one-sided Page CUSUM breakout changepoint statistic at `t_star`.

    Reads ONLY bars `<= t_star`. Invariant under `P' = K - P, sgn' = -sgn` and `P'' = alpha * P`.
    """
    if volume_oi_hook:
        raise ValueError("volume_oi_hook=True is forbidden in pure-OHLC CUSUM core.")
    s_i = int(sgn)
    if s_i not in (-1, 1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")
    t = int(t_star)
    if t < 0 or t >= cache.n:
        raise IndexError(f"t_star={t} out of bounds for series length {cache.n}")
    if t < 4:
        return 0.0

    d = float(s_i)
    f_p = max(2, int(fms[0]))
    c_rel = cache.c_rel
    atr14 = cache.atr14
    mf_raw = cache.get_sma(f_p)

    a_t = float(atr14[t])
    if not np.isfinite(a_t) or a_t <= 0.0:
        a_t = max(float(np.nanmedian(atr14[: t + 1])), 1e-12)

    # 1. Pre-breakout quietness baseline window `[t - pre_window, t - 6)` (strictly before recent breakout bars)
    quiet_hi = max(2, t - 6)
    quiet_lo = max(1, t - int(pre_window))
    if quiet_hi > quiet_lo:
        dc_q = np.abs(c_rel[quiet_lo:quiet_hi] - c_rel[quiet_lo - 1 : quiet_hi - 1])
        at_q = np.where(
            np.isfinite(atr14[quiet_lo:quiet_hi]) & (atr14[quiet_lo:quiet_hi] > 0.0),
            atr14[quiet_lo:quiet_hi],
            a_t,
        )
        norm_step_q = dc_q / np.maximum(at_q, 1e-12 * a_t)
        dmf_q = np.abs(mf_raw[quiet_lo:quiet_hi] - mf_raw[quiet_lo - 1 : quiet_hi - 1]) / np.maximum(at_q, 1e-12 * a_t)
        dmf_q = np.where(np.isfinite(dmf_q), dmf_q, norm_step_q)
        sigma_pre = float(0.70 * np.median(norm_step_q) + 0.30 * np.median(dmf_q))
    else:
        sigma_pre = 0.65

    # Clamp denominator in dimensionless units so extreme dead-flat data cannot blow up infinitely
    denom = max(sigma_pre, 0.30)

    # 2. Causal one-sided Page CUSUM recursion over `[max(1, t - scan_window + 1), t]`
    s_lo = max(1, t - int(scan_window) + 1)
    cusum_pos = 0.0
    k_drift = float(kappa_drift)
    for k in range(s_lo, t + 1):
        ak = float(atr14[k])
        if not np.isfinite(ak) or ak <= 0.0:
            ak = a_t
        ak_safe = max(ak, 1e-12 * a_t)
        # Directed bar innovation + directed fast-MA slope innovation (pure OHLC, exact mirror symmetry)
        ret_dir = d * (float(c_rel[k]) - float(c_rel[k - 1])) / ak_safe
        mf_k = float(mf_raw[k])
        mf_p = float(mf_raw[k - 1])
        slope_dir = (d * (mf_k - mf_p) / ak_safe) if (np.isfinite(mf_k) and np.isfinite(mf_p)) else ret_dir
        z_k = (0.70 * ret_dir + 0.30 * slope_dir) / denom
        cusum_pos = max(0.0, cusum_pos + z_k - k_drift)

    return _clip_f(cusum_pos, 0.0, 8.0)


def compute_post_entry_decay_cusum_series(
    series: OHLCVSeries,
    t_idx: int,
    end_idx: int,
    sgn: int,
    atr14_arr: np.ndarray | None = None,
    *,
    kappa_decay: float = 0.25,
) -> np.ndarray:
    """Compute causal bar-by-bar adverse momentum-decay Page CUSUM `D_neg[j]` for `j in [t_idx+1 .. end_idx]`.

    Returns array of length `max(0, end_idx - t_idx)` aligned to `j = t_idx + 1 .. end_idx`.
    Exact mirror symmetry & positive scale invariance guaranteed.
    """
    n = series.n
    hi_i = min(n - 1, int(end_idx))
    if hi_i <= t_idx:
        return np.empty(0, dtype=np.float64)

    d = float(sgn)
    closes = series.close
    highs = series.high
    lows = series.low

    if atr14_arr is None:
        fc = SeriesFeatureCache.from_series(series)
        atr14_arr = fc.atr14

    a_ref = float(atr14_arr[min(t_idx, len(atr14_arr) - 1)])
    if not np.isfinite(a_ref) or a_ref <= 0.0:
        a_ref = max(float(np.nanmedian(atr14_arr[: t_idx + 1])), 1e-12)

    m = hi_i - t_idx
    out = np.zeros(m, dtype=np.float64)
    d_neg = 0.0
    kd = float(kappa_decay)

    for step_i in range(m):
        j = t_idx + 1 + step_i
        aj = float(atr14_arr[j]) if j < len(atr14_arr) else a_ref
        if not np.isfinite(aj) or aj <= 0.0:
            aj = a_ref
        aj_safe = max(aj, 1e-12 * a_ref)

        # Directed bar change + upper/lower rejection wick pressure
        ret_dir = d * (float(closes[j]) - float(closes[j - 1])) / aj_safe
        rng = max(float(highs[j]) - float(lows[j]), 1e-12 * aj_safe)
        adv_wick = ((float(highs[j]) - float(closes[j])) if sgn == 1 else (float(closes[j]) - float(lows[j]))) / rng
        # Adverse innovation: negative directed return + excess rejection wick above neutral 0.5
        adverse_innov = (-ret_dir) + 0.35 * max(0.0, adv_wick - 0.50)
        d_neg = max(0.0, d_neg + adverse_innov - kd)
        out[step_i] = d_neg

    return out


def check_cusum_high_profit_decay_exit(
    *,
    unrealized_close_r: float,
    decay_cusum_val: float,
    cfg: CusumExitConfig,
) -> bool:
    """Two-use / one-ban decision rule:
    - NEVER triggers when `unrealized_close_r < cfg.min_profit_lock_r` (hard floor `>= +1.50R`).
    - Triggers harvest lock when `unrealized_close_r >= cfg.min_profit_lock_r` AND `decay_cusum_val >= cfg.h_decay`.
    """
    if float(cfg.min_profit_lock_r) < MIN_ALLOWED_PROFIT_LOCK_R - 1e-12:
        raise ValueError(f"Early scratch < +{MIN_ALLOWED_PROFIT_LOCK_R}R is banned!")
    if float(unrealized_close_r) < float(cfg.min_profit_lock_r) - 1e-12:
        return False
    return bool(float(decay_cusum_val) >= float(cfg.h_decay) - 1e-12)


__all__ = [
    "CUSUM_PROBE_NAME",
    "CUSUM_PROBE_CN_NAME",
    "MIN_ALLOWED_PROFIT_LOCK_R",
    "CusumExitConfig",
    "compute_cusum_breakout_surge",
    "compute_post_entry_decay_cusum_series",
    "check_cusum_high_profit_decay_exit",
]
