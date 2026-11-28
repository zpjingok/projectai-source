r"""Atomic Lamp 1: Multi-MA Ribbon Compression Box & Confirmed Box-Edge Breakout FSM
(`box_ma_comp_v1`, D-68 / D-72 / D-75 / D-76 / D-77 / D-78 / D-80).

Purpose & Decoupled Role:
  - Recognizes sideways accumulation/distribution boxes via **multi-MA ribbon compression**
    (`MA5..60` & `MA5..120` spread in `ATR_14` + convergence slope) paired with wick-resistant
    body-core bounds (`max(O, C)` / `min(O, C)`), overcoming `consolidation_breakout_fsm/v1`'s
    blindness to single-bar stop-hunt wicks (e.g. `SHFE.sn2612P350000 3m 2026-11-04 22:33~09:03`
    where one `10000` wick inflated `High-Low` to `8.10 ATR` despite `MA5..60` mean spread `1.08 ATR`).
  - Separates **`BC1_ACTIVE_COIL` (unbroken sideways MA-compressed box, suppressing internal `T1`
    bounce false positives)** from **`BC2_BOX_BREAKOUT` (confirmed close beyond frozen box edge
    and compressed `MA60` ribbon)**.
  - Reuses shared `ma_primitives` `pctx` (`O(1)` extra MA compute, zero `entries/`/`exits/`/calendar imports).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context

VERSION = "1.0.0-box-ma-comp-fsm"

BC0_OPEN_OR_TREND = 0
BC1_ACTIVE_COIL = 1
BC2_BOX_BREAKOUT = 2
BC3_TREND_EXTENDED = 3

BOX_COMP_STATE_NAMES: Dict[int, str] = {
    BC0_OPEN_OR_TREND: "BC0_OPEN_OR_TREND",
    BC1_ACTIVE_COIL: "BC1_ACTIVE_COIL",
    BC2_BOX_BREAKOUT: "BC2_BOX_BREAKOUT",
    BC3_TREND_EXTENDED: "BC3_TREND_EXTENDED",
}

BOX_COMP_FORMULATIONS: Tuple[str, ...] = (
    "F1_RibbonTight_BodyBox",
    "F2_ConvergingRope_ClearBreak",
    "F3_Deep7MA_RopeOnly",
)


@dataclass(frozen=True)
class BoxMACompParams:
    """Dimensionless pure-OHLC parameters (`D-75`, affine mirror & scale invariant)."""

    window: int = 40
    min_coil_streak: int = 3
    max_brk_bars: int = 45
    body_brk_atr_buf: float = 0.55
    ma60_brk_atr_buf: float = 0.60


def precompute_box_ma_comp_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    params: BoxMACompParams = BoxMACompParams(),
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Compute vectorized multi-MA spreads & causal 4-state FSM across all 3 formulations."""
    o_arr = np.asarray(opens, dtype=np.float64)
    h_arr = np.asarray(highs, dtype=np.float64)
    l_arr = np.asarray(lows, dtype=np.float64)
    c_arr = np.asarray(closes, dtype=np.float64)
    n = len(c_arr)

    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(o_arr, h_arr, l_arr, c_arr, periods=(5, 10, 20, 35, 50, 60, 120))
    )
    for p in (5, 10, 20, 35, 50, 60, 120):
        ensure_period(pctx, p)

    c_rel = pctx["c_rel"]
    h_rel = pctx["h_rel"]
    l_rel = pctx["l_rel"]
    o_rel = pctx["o_rel"]
    atr = pctx["atr"]

    # Mirror-exact body top/bottom: under P' = K - P, max(O', C') = -min(O, C) + (K - p0')
    b_hi_bar = np.maximum(o_rel, c_rel)
    b_lo_bar = np.minimum(o_rel, c_rel)

    m_dict = {p: pctx["kin"][p]["ma_rel"] for p in (5, 10, 20, 35, 50, 60, 120)}
    u35 = pctx["kin"][35]["v_bar"]
    u50 = pctx["kin"][50]["v_bar"]

    valid_ma60 = np.isfinite(atr) & (atr > 0.0) & np.isfinite(m_dict[60]) & np.isfinite(u50)
    atr_safe = np.where(valid_ma60, atr, np.nan)

    stk_60 = np.vstack([m_dict[p] for p in (5, 10, 20, 35, 50, 60)])
    stk_slow = np.vstack([m_dict[p] for p in (20, 35, 50, 60)])
    stk_120 = np.vstack([m_dict[p] for p in (5, 10, 20, 35, 50, 60, 120)])

    b60 = np.full(n, np.nan, dtype=np.float64)
    bslow = np.full(n, np.nan, dtype=np.float64)
    b120 = np.full(n, np.nan, dtype=np.float64)
    if n > 0:
        b60[valid_ma60] = (np.max(stk_60[:, valid_ma60], axis=0) - np.min(stk_60[:, valid_ma60], axis=0)) / atr[valid_ma60]
        bslow[valid_ma60] = (np.max(stk_slow[:, valid_ma60], axis=0) - np.min(stk_slow[:, valid_ma60], axis=0)) / atr[valid_ma60]
        valid_120 = valid_ma60 & np.isfinite(m_dict[120])
        b120[valid_120] = (np.max(stk_120[:, valid_120], axis=0) - np.min(stk_120[:, valid_120], axis=0)) / atr[valid_120]

    db60_10 = np.zeros(n, dtype=np.float64)
    if n > 10:
        db60_10[10:] = np.nan_to_num(b60[10:] - b60[:-10], nan=0.0)

    w = int(params.window)
    q_hi = np.full(n, np.nan, dtype=np.float64)
    q_lo = np.full(n, np.nan, dtype=np.float64)
    w_hi = np.full(n, np.nan, dtype=np.float64)
    w_lo = np.full(n, np.nan, dtype=np.float64)
    er_w = np.full(n, np.nan, dtype=np.float64)

    if n > w:
        q_hi[w:] = np.max(sliding_window_view(b_hi_bar, w + 1), axis=1)
        q_lo[w:] = np.min(sliding_window_view(b_lo_bar, w + 1), axis=1)
        w_hi[w:] = np.max(sliding_window_view(h_rel, w + 1), axis=1)
        w_lo[w:] = np.min(sliding_window_view(l_rel, w + 1), axis=1)

        abs_dc = np.abs(np.diff(c_rel))
        dc_cs = np.concatenate(([0.0], np.cumsum(abs_dc)))
        path_w = np.maximum(dc_cs[w:] - dc_cs[: n - w], 1e-12)
        er_w[w:] = np.abs(c_rel[w:] - c_rel[:-w]) / path_w

    body_rng_atr = (q_hi - q_lo) / atr_safe

    by_form: Dict[str, Dict[str, np.ndarray]] = {}
    for fm in BOX_COMP_FORMULATIONS:
        by_form[fm] = _scan_box_formulation(
            fm=fm,
            params=params,
            valid_ma60=valid_ma60,
            c_rel=c_rel,
            h_rel=h_rel,
            l_rel=l_rel,
            b_hi_bar=b_hi_bar,
            b_lo_bar=b_lo_bar,
            atr=atr,
            m60=m_dict[60],
            u35=u35,
            u50=u50,
            b60=b60,
            bslow=bslow,
            b120=b120,
            db60_10=db60_10,
            q_hi=q_hi,
            q_lo=q_lo,
            w_hi=w_hi,
            w_lo=w_lo,
            body_rng_atr=body_rng_atr,
            er_w=er_w,
        )

    return {
        "version": VERSION,
        "n": n,
        "params": params,
        "prim_ctx": pctx,
        "b60": b60,
        "bslow": bslow,
        "b120": b120,
        "by_form": by_form,
    }


def _scan_box_formulation(
    *,
    fm: str,
    params: BoxMACompParams,
    valid_ma60: np.ndarray,
    c_rel: np.ndarray,
    h_rel: np.ndarray,
    l_rel: np.ndarray,
    b_hi_bar: np.ndarray,
    b_lo_bar: np.ndarray,
    atr: np.ndarray,
    m60: np.ndarray,
    u35: np.ndarray,
    u50: np.ndarray,
    b60: np.ndarray,
    bslow: np.ndarray,
    b120: np.ndarray,
    db60_10: np.ndarray,
    q_hi: np.ndarray,
    q_lo: np.ndarray,
    w_hi: np.ndarray,
    w_lo: np.ndarray,
    body_rng_atr: np.ndarray,
    er_w: np.ndarray,
) -> Dict[str, np.ndarray]:
    n = len(c_rel)
    base_ok = valid_ma60 & np.isfinite(q_hi) & np.isfinite(er_w) & np.isfinite(b60)

    if fm == "F1_RibbonTight_BodyBox":
        is_coil = (
            base_ok
            & ((b60 <= 1.80) | ((bslow <= 1.15) & (db60_10 <= 0.0)))
            & (er_w <= 0.24)
            & (np.abs(u35) <= 0.45)
            & (body_rng_atr <= 6.50)
        )
    elif fm == "F2_ConvergingRope_ClearBreak":
        is_coil = (
            base_ok
            & ((b60 <= 1.65) | ((bslow <= 1.05) & (b60 <= 2.30)) | ((bslow <= 1.30) & (db60_10 <= -0.25) & (er_w <= 0.18)))
            & ((er_w <= 0.25) | (np.abs(u50) <= 0.22))
            & (body_rng_atr <= 6.80)
        )
    else:
        # F3_Deep7MA_RopeOnly
        b120_ok = np.isfinite(b120) & (b120 <= 2.20)
        is_coil = base_ok & b120_ok & (b60 <= 1.35) & (er_w <= 0.22) & (body_rng_atr <= 6.00)

    state = np.zeros(n, dtype=np.int8)
    brk_dir = np.zeros(n, dtype=np.int8)
    wick_broken = np.zeros(n, dtype=bool)
    deep_120_rope = np.zeros(n, dtype=bool)
    coil_len_arr = np.zeros(n, dtype=np.int32)
    bsince_brk_arr = np.full(n, -1, dtype=np.int32)
    coil_min_b60_arr = np.full(n, np.nan, dtype=np.float64)
    box_clearance_atr = np.zeros(n, dtype=np.float64)

    cur_st = BC0_OPEN_OR_TREND
    cur_dir = 0
    c_streak = 0
    re_coil = 0
    c_len = 0
    brk_age = -1
    w_brk = False
    d120 = False
    min_b60 = np.nan

    f_q_hi = np.nan
    f_q_lo = np.nan
    f_w_hi = np.nan
    f_w_lo = np.nan

    min_st = int(params.min_coil_streak)
    max_brk = int(params.max_brk_bars)
    b_buf = float(params.body_brk_atr_buf)
    m_buf = float(params.ma60_brk_atr_buf)

    for t in range(n):
        if not base_ok[t]:
            continue
        ct = float(c_rel[t])
        at = float(atr[t])
        m60_t = float(m60[t])
        coil_t = bool(is_coil[t])
        b60_t = float(b60[t])
        b120_t = float(b120[t]) if np.isfinite(b120[t]) else 99.0

        if cur_st == BC0_OPEN_OR_TREND:
            if coil_t:
                c_streak += 1
                if c_streak >= min_st:
                    cur_st = BC1_ACTIVE_COIL
                    c_len = c_streak
                    f_q_hi = float(q_hi[t])
                    f_q_lo = float(q_lo[t])
                    f_w_hi = float(w_hi[t])
                    f_w_lo = float(w_lo[t])
                    min_b60 = b60_t
                    d120 = b120_t <= 1.50
            else:
                c_streak = 0

        elif cur_st == BC1_ACTIVE_COIL:
            # Genuine box escape requires clearing frozen wick extreme OR clearing body box by >=0.55 ATR
            # WITH forward MA35 drift (prevents intra-box upper/lower rim pokes from falsely flipping BC1->BC2)
            u35_t = float(u35[t])
            if fm == "F3_Deep7MA_RopeOnly":
                bull_brk = (ct > f_w_hi + 0.10 * at) and ((ct - m60_t) > m_buf * at) and (u35_t >= 0.10)
                bear_brk = (ct < f_w_lo - 0.10 * at) and ((m60_t - ct) > m_buf * at) and (u35_t <= -0.10)
            else:
                bull_brk = (
                    ((ct > f_w_hi + 0.05 * at) or (ct > f_q_hi + b_buf * at))
                    and ((ct - m60_t) > m_buf * at)
                    and (u35_t >= 0.06)
                )
                bear_brk = (
                    ((ct < f_w_lo - 0.05 * at) or (ct < f_q_lo - b_buf * at))
                    and ((m60_t - ct) > m_buf * at)
                    and (u35_t <= -0.06)
                )

            if bull_brk and (not bear_brk):
                cur_st = BC2_BOX_BREAKOUT
                cur_dir = 1
                brk_age = 0
                w_brk = ct > f_w_hi
                re_coil = 0
            elif bear_brk and (not bull_brk):
                cur_st = BC2_BOX_BREAKOUT
                cur_dir = -1
                brk_age = 0
                w_brk = ct < f_w_lo
                re_coil = 0
            elif coil_t:
                c_len += 1
                f_q_hi = max(f_q_hi, float(b_hi_bar[t]))
                f_q_lo = min(f_q_lo, float(b_lo_bar[t]))
                f_w_hi = max(f_w_hi, float(h_rel[t]))
                f_w_lo = min(f_w_lo, float(l_rel[t]))
                min_b60 = min(min_b60, b60_t)
                if b120_t <= 1.50:
                    d120 = True
            elif (f_q_lo - b_buf * at <= ct <= f_q_hi + b_buf * at) and (float(bslow[t]) <= 1.85):
                # Price is still inside the frozen box bounds with compressed slow MAs:
                # hold BC1_ACTIVE_COIL without expanding frozen box edges!
                c_len += 1
            else:
                cur_st = BC0_OPEN_OR_TREND
                c_streak = 0
                c_len = 0

        elif cur_st == BC2_BOX_BREAKOUT:
            brk_age += 1
            f_mid = 0.5 * (f_q_hi + f_q_lo)
            if cur_dir == 1 and ct > f_w_hi:
                w_brk = True
            elif cur_dir == -1 and ct < f_w_lo:
                w_brk = True

            # Failed breakout falling back below box midpoint
            if float(cur_dir) * (ct - f_mid) < -0.25 * at:
                cur_st = BC0_OPEN_OR_TREND
                cur_dir = 0
                c_streak = 0
                w_brk = False
            elif coil_t:
                re_coil += 1
                if re_coil >= min_st:
                    cur_st = BC1_ACTIVE_COIL
                    cur_dir = 0
                    c_len = re_coil
                    f_q_hi = float(q_hi[t])
                    f_q_lo = float(q_lo[t])
                    f_w_hi = float(w_hi[t])
                    f_w_lo = float(w_lo[t])
                    min_b60 = b60_t
                    d120 = b120_t <= 1.50
                    w_brk = False
            else:
                re_coil = 0
                if brk_age > max_brk:
                    cur_st = BC3_TREND_EXTENDED

        else:
            # BC3_TREND_EXTENDED
            if coil_t:
                re_coil += 1
                if re_coil >= min_st:
                    cur_st = BC1_ACTIVE_COIL
                    cur_dir = 0
                    c_len = re_coil
                    f_q_hi = float(q_hi[t])
                    f_q_lo = float(q_lo[t])
                    f_w_hi = float(w_hi[t])
                    f_w_lo = float(w_lo[t])
                    min_b60 = b60_t
                    d120 = b120_t <= 1.50
                    w_brk = False
            elif float(cur_dir) * float(u50[t]) < -0.10:
                cur_st = BC0_OPEN_OR_TREND
                cur_dir = 0
                c_streak = 0

        state[t] = cur_st
        if cur_st in (BC2_BOX_BREAKOUT, BC3_TREND_EXTENDED):
            brk_dir[t] = cur_dir
            wick_broken[t] = w_brk
            deep_120_rope[t] = d120
            coil_min_b60_arr[t] = min_b60
            bsince_brk_arr[t] = brk_age if cur_st == BC2_BOX_BREAKOUT else max_brk + 1
            if cur_dir == 1 and np.isfinite(f_q_hi):
                box_clearance_atr[t] = (ct - f_q_hi) / at
            elif cur_dir == -1 and np.isfinite(f_q_lo):
                box_clearance_atr[t] = (f_q_lo - ct) / at
        elif cur_st == BC1_ACTIVE_COIL:
            coil_len_arr[t] = c_len
            deep_120_rope[t] = d120
            coil_min_b60_arr[t] = min_b60

    return {
        "state": state,
        "brk_dir": brk_dir,
        "wick_broken": wick_broken,
        "deep_120_rope": deep_120_rope,
        "coil_len": coil_len_arr,
        "bsince_brk": bsince_brk_arr,
        "coil_min_b60": coil_min_b60_arr,
        "box_clearance_atr": box_clearance_atr,
        "is_active_coil": state == BC1_ACTIVE_COIL,
        "is_box_breakout_bull": (state == BC2_BOX_BREAKOUT) & (brk_dir == 1),
        "is_box_breakout_bear": (state == BC2_BOX_BREAKOUT) & (brk_dir == -1),
    }


def scan_box_ma_comp(
    box_ctx: Dict[str, Any],
    *,
    formulation: str = "F2_ConvergingRope_ClearBreak",
) -> Dict[str, np.ndarray]:
    if formulation not in BOX_COMP_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")
    return box_ctx["by_form"][formulation]


def make_box_ma_comp_regime_gate(
    *,
    mode: str = "box_breakout",
    formulation: str = "F2_ConvergingRope_ClearBreak",
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        n = len(bars)
        if bar_index < 0 or bar_index >= n or side not in (1, -1):
            return False
        key = (id(bars), n, float(bars[-1]["close"]))
        bctx = cache.get(key)
        if bctx is None:
            cache.clear()
            bctx = precompute_box_ma_comp_context(
                [b["open"] for b in bars],
                [b["high"] for b in bars],
                [b["low"] for b in bars],
                [b["close"] for b in bars],
            )
            cache[key] = bctx
        d = bctx["by_form"][formulation]
        if mode == "active_coil":
            return bool(d["is_active_coil"][bar_index])
        return bool((d["state"][bar_index] == BC2_BOX_BREAKOUT) and (d["brk_dir"][bar_index] == side))

    return _gate


REGIME_FN = make_box_ma_comp_regime_gate()
