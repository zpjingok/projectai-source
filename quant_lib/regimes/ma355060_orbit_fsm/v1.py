"""MA 35-50/60 趋势轨道与初生试错双阶段状态机 (`v1`, D-72 / D-75 / D-76 / D-77).

数学公式与白话含义（纯 OHLC、连续 K 线棒序、零自然时间参数、严格因果与仿射镜像/缩放不变）:
  设原点偏移价 c0[t] = c[t] - c[0], h0[t] = h[t] - c[0], l0[t] = l[t] - c[0]；
  方向极性算子 s ∈ {+1 (多头), -1 (空头)}；均线组默认 (N1, N2, N3) = (35, 50, 60)，
  因果真实波幅 ATR14 = SMA(TR, 14)（无 min_periods 缩放或向后回填）。

  1. 布朗尺度归一化斜率 Z_N^(s)(t)（差分步长 k = 3）:
     v_N^(s)(t) = s * (MA_N(t) - MA_N(t - 3)) / (3 * ATR14(t)),   Z_N^(s)(t) = sqrt(N) * v_N^(s)(t)
     白话：乘上 sqrt(N) 后，不同周期均线的斜率对齐到同一随机游走信噪比标尺。
  2. 严格因果 5 根平价扣抵通畅度 Z_hat_N^(s)(t)（扣抵窗口 w = 5）:
     Z_hat_N^(s)(t) = s * (c0[t] - mean(c0[t - N + 1 .. t - N + 5])) / (sqrt(N) * ATR14(t))
     白话：假设未来 5 根横盘在当前收盘价，三条均线是否仍会被低位/高位历史扣抵自动推开。
     当 N1 >= 6 时，最晚扣抵棒为 t - N1 + 5 <= t - 1（默认 35 线最晚仅到 t - 30），100% 因果。
  3. 有序间距、天然曲率比与防追高乖离:
     G12^(s)(t) = s * (MA_N1(t) - MA_N2(t)) / ATR14(t)
     G23^(s)(t) = s * (MA_N2(t) - MA_N3(t)) / ATR14(t)   （理论稳态比 rho_G* = (50-35)/(60-50) = 1.50）
     W(t)       = (max(MA_N1, MA_N2, MA_N3) - min(MA_N1, MA_N2, MA_N3)) / ATR14(t)
     bias^(s)(t)= s * (c0[t] - MA_N1(t)) / ATR14(t)

  双阶段迟滞状态机（仅输出只读状态标签与仓位/开关接口，不硬编码入场或出场；连续 2 根确认切入）:
    - STATE_B_CRUISE (2, "B_Cruise", suggested_weight=1.0):
      锁轨进入: G12 > G23 > 0 且 Z1 >= z_cruise(0.55) 且 Z2 >= z_cruise(0.55) 且 Z3 >= z_ign(0.40) 且 s*(C - MA_N2) > 0
      巡航维持: G12 > G23 > 0 且 v1 > 0, v2 > 0, v3 > 0 且 s*(C - MA_N2) > 0
      白话：三线形成加速阻尼轨道（G12 > G23），一旦圆弧减速令 rho_G <= 1.0 即退出稳态。
    - STATE_A_IGNITION (1, "A_Ignition", suggested_weight=0.30):
      非顶部衰减: not_top_decay := (G12 <= 0) or (G23 <= 0) or (G12 > G23)
      进入条件: not_top_decay 且 Z_hat1,Z_hat2 >= z_ded(0.25) 且 Z_hat3 > 0 且 Z1 >= z_ign(0.40)
                且 v1 > v2 > 0 且 v3 >= 0 且 W <= coil_max(1.00) 且 0 < bias <= bias_max(3.00) 且 s*(C - MA_N2) > 0
      维持条件: not_top_decay 且 Z_hat1,Z_hat2 > 0 且 Z_hat3 >= 0 且 v1,v2 > 0 且 v3 >= 0 且 s*(C - MA_N2) > 0 且 bias <= bias_max
      白话：三线仍在 1.0 ATR 粘合带内、历史扣抵全面通畅、乖离未透支时，提前识别初生试错期；V 转暴拉乖离 > 3.0 ATR 时拦截防追高。
    - STATE_IDLE (0, "Idle", suggested_weight=0.0) / Warmup
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable, Dict, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

VERSION = "1.0.0-orbit-fsm"

STATE_IDLE = 0
STATE_A_IGNITION = 1
STATE_B_CRUISE = 2

ORBIT_FSM_STATES: Tuple[str, ...] = (
    "B_Cruise",
    "A_Ignition",
    "Idle",
    "Warmup",
)

STATE_CODE_TO_NAME: Dict[int, str] = {
    STATE_IDLE: "Idle",
    STATE_A_IGNITION: "A_Ignition",
    STATE_B_CRUISE: "B_Cruise",
}

DIFF_STEP_K: int = 3
DEDUCTION_WIN_W: int = 5
CONFIRM_BARS: int = 2
ATR_PERIOD: int = 14
DEFAULT_PERIODS: Tuple[int, int, int] = (35, 50, 60)


@dataclass(frozen=True)
class RegimeParams:
    """5 dimensionless parameters (zero price-tick constants, zero sample patches)."""

    z_ign: float = 0.40
    z_cruise: float = 0.55
    z_ded: float = 0.25
    coil_max: float = 1.00
    bias_max: float = 3.00


def compute_sma(arr: np.ndarray, p: int) -> np.ndarray:
    """Strictly causal SMA via exact sliding_window_view (zero cumsum drift)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= p and p > 0:
        out[p - 1 :] = sliding_window_view(arr.astype(np.float64), p).mean(axis=1)
    return out


def compute_atr14(h: np.ndarray, l: np.ndarray, c: np.ndarray, period: int = ATR_PERIOD) -> np.ndarray:
    """Strictly causal ATR(14) = SMA(TR, 14) on continuous bar sequence (D-75)."""
    n = len(c)
    tr = np.zeros(n, dtype=np.float64)
    if n == 0:
        return tr
    tr[0] = float(h[0] - l[0])
    if n > 1:
        pc = c[:-1]
        tr[1:] = np.maximum(
            h[1:] - l[1:],
            np.maximum(np.abs(h[1:] - pc), np.abs(l[1:] - pc)),
        )
    return compute_sma(tr, period)


def _deduction_mean_shifted(ded_mean: np.ndarray, period: int, w_ded: int) -> np.ndarray:
    """Align mean(c0[t - period + 1 .. t - period + w_ded]) at index t without slicing per bar."""
    n = len(ded_mean)
    out = np.full(n, np.nan, dtype=np.float64)
    shift = period - w_ded
    if shift <= 0:
        raise ValueError(f"Causal deduction requires period > w_ded, got period={period}, w_ded={w_ded}")
    if n > shift:
        out[shift:] = ded_mean[:-shift]
    return out


def _run_side_fsm(
    valid_bar: np.ndarray,
    cruise_enter: np.ndarray,
    cruise_hold: np.ndarray,
    ign_enter: np.ndarray,
    ign_hold: np.ndarray,
    start_t: int,
) -> np.ndarray:
    """Run causal dual-stage hysteresis FSM for one polarity (`+1` or `-1`).

    Fixes two edge-case transitions from the standalone prototype:
      1. In STATE_IDLE, `a_streak` (`ign_enter`) and `b_streak` (`cruise_enter`) are
         tracked independently so a single bar where both hold never wipes `a_streak=1`.
      2. In STATE_A_IGNITION, an unconfirmed `cruise_enter` (`b_streak == 1`) no longer
         bypasses `ign_hold`: if `ign_hold` fails, state drops back to IDLE while keeping
         `b_streak=1` intact for a potential next-bar confirmation into State B.
    """
    n = len(valid_bar)
    out = np.zeros(n, dtype=np.int8)
    state = STATE_IDLE
    a_streak = 0
    b_streak = 0

    for t in range(start_t, n):
        if not valid_bar[t]:
            state = STATE_IDLE
            a_streak = 0
            b_streak = 0
            continue

        c_ent = bool(cruise_enter[t])
        c_hld = bool(cruise_hold[t])
        i_ent = bool(ign_enter[t])
        i_hld = bool(ign_hold[t])

        if state == STATE_B_CRUISE:
            if not c_hld:
                state = STATE_IDLE
                a_streak = 0
                b_streak = 0
        elif state == STATE_A_IGNITION:
            b_streak = (b_streak + 1) if c_ent else 0
            if b_streak >= CONFIRM_BARS:
                state = STATE_B_CRUISE
                a_streak = 0
            elif not i_hld:
                state = STATE_IDLE
                a_streak = 0
        else:
            b_streak = (b_streak + 1) if c_ent else 0
            a_streak = (a_streak + 1) if i_ent else 0
            if b_streak >= CONFIRM_BARS:
                state = STATE_B_CRUISE
                a_streak = 0
            elif a_streak >= CONFIRM_BARS:
                state = STATE_A_IGNITION

        out[t] = state

    return out


def precompute_orbit_fsm_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    *,
    periods: Sequence[int] = DEFAULT_PERIODS,
    params: RegimeParams = RegimeParams(),
) -> Dict[str, Any]:
    """Precompute vectorized causal features and dual-stage FSM states on continuous bars."""
    _ = o
    if len(periods) not in (2, 3):
        raise ValueError(f"periods must have length 2 or 3, got {periods}")
    is_triad = len(periods) == 3
    p1, p2 = int(periods[0]), int(periods[1])
    p3 = int(periods[2]) if is_triad else p2
    if not (p1 > DEDUCTION_WIN_W and p1 < p2 and ((not is_triad) or p2 < p3)):
        raise ValueError(
            f"periods must be strictly increasing with p1 > {DEDUCTION_WIN_W}, got {periods}"
        )

    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)
    if len(h_arr) != n or len(l_arr) != n:
        raise ValueError("h, l, c arrays must have identical length")

    k = DIFF_STEP_K
    w_ded = DEDUCTION_WIN_W
    start_t = p3 + max(w_ded, k)

    if n == 0 or n <= start_t:
        empty_f = np.full(n, np.nan, dtype=np.float64)
        empty_i = np.zeros(n, dtype=np.int8)
        empty_b = np.zeros(n, dtype=bool)
        return {
            "n": int(n),
            "periods": tuple(int(x) for x in periods),
            "is_triad": is_triad,
            "params": params,
            "start_t": int(start_t),
            "valid_bar": empty_b,
            "atr14": empty_f,
            "g12_pos": empty_f,
            "g23_pos": empty_f,
            "rho_g": empty_f,
            "spread_w": empty_f,
            "z1_pos": empty_f,
            "z2_pos": empty_f,
            "z3_pos": empty_f,
            "zh1_pos": empty_f,
            "zh2_pos": empty_f,
            "zh3_pos": empty_f,
            "bias_pos": empty_f,
            "state_long": empty_i,
            "state_short": empty_i,
            "regime": empty_i,
            "enter_a_long": empty_b,
            "enter_b_long": empty_b,
            "enter_a_short": empty_b,
            "enter_b_short": empty_b,
        }

    p0 = float(c_arr[0])
    h0 = h_arr - p0
    l0 = l_arr - p0
    c0 = c_arr - p0

    atr14 = compute_atr14(h0, l0, c0, period=ATR_PERIOD)
    m1 = compute_sma(c0, p1)
    m2 = compute_sma(c0, p2)
    m3 = compute_sma(c0, p3) if is_triad else m2
    ded_mean = compute_sma(c0, w_ded)
    d1 = _deduction_mean_shifted(ded_mean, p1, w_ded)
    d2 = _deduction_mean_shifted(ded_mean, p2, w_ded)
    d3 = _deduction_mean_shifted(ded_mean, p3, w_ded) if is_triad else d2

    idx_mask = np.arange(n) >= start_t
    m1_lag = np.r_[np.full(k, np.nan), m1[:-k]]
    m2_lag = np.r_[np.full(k, np.nan), m2[:-k]]
    m3_lag = np.r_[np.full(k, np.nan), m3[:-k]]

    valid_bar = (
        idx_mask
        & np.isfinite(atr14)
        & (atr14 > 0.0)
        & np.isfinite(m1)
        & np.isfinite(m2)
        & np.isfinite(m3)
        & np.isfinite(m1_lag)
        & np.isfinite(m2_lag)
        & np.isfinite(m3_lag)
        & np.isfinite(d1)
        & np.isfinite(d2)
        & np.isfinite(d3)
    )

    atr_safe = np.where(valid_bar, atr14, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        g12_pos = (m1 - m2) / atr_safe
        g23_pos = ((m2 - m3) / atr_safe) if is_triad else np.where(valid_bar, 0.0, np.nan)
        rho_g = np.where(is_triad & valid_bar & (np.abs(g23_pos) > 1e-6), g12_pos / g23_pos, np.nan)
        ma_hi = np.maximum(m1, np.maximum(m2, m3))
        ma_lo = np.minimum(m1, np.minimum(m2, m3))
        spread_w = (ma_hi - ma_lo) / atr_safe

        v1_pos = (m1 - m1_lag) / (float(k) * atr_safe)
        v2_pos = (m2 - m2_lag) / (float(k) * atr_safe)
        v3_pos = (m3 - m3_lag) / (float(k) * atr_safe)

        s_p1, s_p2, s_p3 = math.sqrt(float(p1)), math.sqrt(float(p2)), math.sqrt(float(p3))
        z1_pos = s_p1 * v1_pos
        z2_pos = s_p2 * v2_pos
        z3_pos = s_p3 * v3_pos

        zh1_pos = (c0 - d1) / (s_p1 * atr_safe)
        zh2_pos = (c0 - d2) / (s_p2 * atr_safe)
        zh3_pos = (c0 - d3) / (s_p3 * atr_safe)

        bias_pos = (c0 - m1) / atr_safe
        c_minus_m2_pos = c0 - m2

    states: Dict[int, np.ndarray] = {}
    for sigma in (1, -1):
        sf = float(sigma)
        v1 = sf * v1_pos
        v2 = sf * v2_pos
        v3 = sf * v3_pos
        z1 = sf * z1_pos
        z2 = sf * z2_pos
        z3 = sf * z3_pos
        zh1 = sf * zh1_pos
        zh2 = sf * zh2_pos
        zh3 = sf * zh3_pos
        g12 = sf * g12_pos
        g23 = (sf * g23_pos) if is_triad else np.zeros(n, dtype=np.float64)
        bias = sf * bias_pos
        c_above_m2 = (sf * c_minus_m2_pos) > 0.0

        if is_triad:
            not_top_decay = (g12 <= 0.0) | (g23 <= 0.0) | (g12 > g23)
            geom_order = (g12 > g23) & (g23 > 0.0)
            c_ent = (
                valid_bar
                & geom_order
                & (z1 >= params.z_cruise)
                & (z2 >= params.z_cruise)
                & (z3 >= params.z_ign)
                & c_above_m2
            )
            c_hld = (
                valid_bar
                & geom_order
                & (v1 > 0.0)
                & (v2 > 0.0)
                & (v3 > 0.0)
                & c_above_m2
            )
            i_ent = (
                valid_bar
                & not_top_decay
                & (zh1 >= params.z_ded)
                & (zh2 >= params.z_ded)
                & (zh3 > 0.0)
                & (z1 >= params.z_ign)
                & (v1 > v2)
                & (v2 > 0.0)
                & (v3 >= 0.0)
                & (spread_w <= params.coil_max)
                & (bias > 0.0)
                & (bias <= params.bias_max)
                & c_above_m2
            )
            i_hld = (
                valid_bar
                & not_top_decay
                & (zh1 > 0.0)
                & (zh2 > 0.0)
                & (zh3 >= 0.0)
                & (v1 > 0.0)
                & (v2 > 0.0)
                & (v3 >= 0.0)
                & c_above_m2
                & (bias <= params.bias_max)
            )
        else:
            geom_order = g12 > 0.0
            c_ent = (
                valid_bar
                & geom_order
                & (z1 >= params.z_cruise)
                & (z2 >= params.z_cruise)
                & c_above_m2
            )
            c_hld = valid_bar & geom_order & (v1 > 0.0) & (v2 > 0.0) & c_above_m2
            i_ent = (
                valid_bar
                & (zh1 >= params.z_ded)
                & (zh2 >= params.z_ded)
                & (z1 >= params.z_ign)
                & (v1 > v2)
                & (v2 > 0.0)
                & (spread_w <= params.coil_max)
                & (bias > 0.0)
                & (bias <= params.bias_max)
                & c_above_m2
            )
            i_hld = (
                valid_bar
                & (zh1 > 0.0)
                & (zh2 > 0.0)
                & (v1 > 0.0)
                & (v2 > 0.0)
                & c_above_m2
                & (bias <= params.bias_max)
            )

        states[sigma] = _run_side_fsm(valid_bar, c_ent, c_hld, i_ent, i_hld, start_t)

    st_long = states[1]
    st_short = states[-1]
    regime = np.where((st_long > 0) & (st_short > 0), 0, st_long - st_short).astype(np.int8)

    prev_long = np.r_[0, st_long[:-1]]
    prev_short = np.r_[0, st_short[:-1]]
    enter_a_long = (st_long == STATE_A_IGNITION) & (prev_long == STATE_IDLE)
    enter_b_long = (st_long == STATE_B_CRUISE) & (prev_long != STATE_B_CRUISE)
    enter_a_short = (st_short == STATE_A_IGNITION) & (prev_short == STATE_IDLE)
    enter_b_short = (st_short == STATE_B_CRUISE) & (prev_short != STATE_B_CRUISE)

    return {
        "n": int(n),
        "periods": tuple(int(x) for x in periods),
        "is_triad": is_triad,
        "params": params,
        "start_t": int(start_t),
        "valid_bar": valid_bar,
        "atr14": atr14,
        "g12_pos": g12_pos,
        "g23_pos": g23_pos,
        "rho_g": rho_g,
        "spread_w": spread_w,
        "z1_pos": z1_pos,
        "z2_pos": z2_pos,
        "z3_pos": z3_pos,
        "zh1_pos": zh1_pos,
        "zh2_pos": zh2_pos,
        "zh3_pos": zh3_pos,
        "bias_pos": bias_pos,
        "state_long": st_long,
        "state_short": st_short,
        "regime": regime,
        "enter_a_long": enter_a_long,
        "enter_b_long": enter_b_long,
        "enter_a_short": enter_a_short,
        "enter_b_short": enter_b_short,
    }


def _opt_round(val: float, digits: int = 6) -> float | None:
    if not math.isfinite(val):
        return None
    return round(val, digits)


def evaluate_bar_orbit_fsm(ctx: Dict[str, Any], j: int, side: int) -> Dict[str, Any]:
    """Evaluate causal MA35-50-60 orbit/ignition FSM state for `side` (+1/-1) at bar `j`."""
    n = int(ctx["n"])
    if side not in (1, -1) or not (0 <= j < n) or not bool(ctx["valid_bar"][j]):
        return {
            "state": "Warmup",
            "state_code": STATE_IDLE,
            "opposite_state_code": STATE_IDLE,
            "entered_a": False,
            "entered_b": False,
            "allow_pullback_entry": False,
            "allow_trial_entry": False,
            "suggested_weight": 0.0,
            "g12": None,
            "g23": None,
            "rho_g": None,
            "spread_w": None,
            "z1": None,
            "z2": None,
            "z3": None,
            "zh1": None,
            "zh2": None,
            "zh3": None,
            "bias": None,
        }

    sf = float(side)
    if side == 1:
        st_code = int(ctx["state_long"][j])
        opp_code = int(ctx["state_short"][j])
        ent_a = bool(ctx["enter_a_long"][j])
        ent_b = bool(ctx["enter_b_long"][j])
    else:
        st_code = int(ctx["state_short"][j])
        opp_code = int(ctx["state_long"][j])
        ent_a = bool(ctx["enter_a_short"][j])
        ent_b = bool(ctx["enter_b_short"][j])

    if st_code == STATE_B_CRUISE:
        weight = 1.0
    elif st_code == STATE_A_IGNITION:
        weight = 0.30
    else:
        weight = 0.0

    return {
        "state": STATE_CODE_TO_NAME[st_code],
        "state_code": st_code,
        "opposite_state_code": opp_code,
        "entered_a": ent_a,
        "entered_b": ent_b,
        "allow_pullback_entry": st_code == STATE_B_CRUISE,
        "allow_trial_entry": st_code >= STATE_A_IGNITION,
        "suggested_weight": weight,
        "g12": _opt_round(sf * float(ctx["g12_pos"][j])),
        "g23": _opt_round(sf * float(ctx["g23_pos"][j])) if ctx["is_triad"] else None,
        "rho_g": _opt_round(float(ctx["rho_g"][j])) if ctx["is_triad"] else None,
        "spread_w": _opt_round(float(ctx["spread_w"][j])),
        "z1": _opt_round(sf * float(ctx["z1_pos"][j])),
        "z2": _opt_round(sf * float(ctx["z2_pos"][j])),
        "z3": _opt_round(sf * float(ctx["z3_pos"][j])) if ctx["is_triad"] else None,
        "zh1": _opt_round(sf * float(ctx["zh1_pos"][j])),
        "zh2": _opt_round(sf * float(ctx["zh2_pos"][j])),
        "zh3": _opt_round(sf * float(ctx["zh3_pos"][j])) if ctx["is_triad"] else None,
        "bias": _opt_round(sf * float(ctx["bias_pos"][j])),
    }


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Dict[str, Sequence[Dict[str, Any]]] | None = None,
    *,
    periods: Sequence[int] = DEFAULT_PERIODS,
    params: RegimeParams = RegimeParams(),
) -> Dict[str, Any]:
    """Modular strategy adapter (`quant_lib/strategies/` contract) for `(symbol, tf)`."""
    _ = bars_by_tf
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    ctx = precompute_orbit_fsm_context(o, h, l, c, periods=periods, params=params)
    return {
        "symbol": symbol,
        "tf": tf,
        "orbit_fsm_ctx": ctx,
        "ready": len(bars) > int(ctx["start_t"]),
    }


def make_regime_gate(
    *,
    min_state: int = STATE_B_CRUISE,
    block_opposite_active: bool = True,
) -> Callable[[Dict[str, Any], Dict[str, Any]], bool]:
    """Build a `REGIME_GATE_FN(raw_sig, regime_ctx)` callable for `quant_lib/strategies/`."""

    def _gate(raw_sig: Dict[str, Any], regime_ctx: Dict[str, Any]) -> bool:
        ctx = regime_ctx.get("orbit_fsm_ctx") if isinstance(regime_ctx, dict) else None
        if ctx is None:
            return False
        j = raw_sig.get("bar_idx")
        if j is None:
            j = raw_sig.get("j")
        if j is None:
            return False
        side_raw = raw_sig.get("side")
        if side_raw in (1, -1):
            side = int(side_raw)
        else:
            d = str(raw_sig.get("direction", "")).lower()
            if d == "long":
                side = 1
            elif d == "short":
                side = -1
            else:
                return False
        res = evaluate_bar_orbit_fsm(ctx, int(j), side)
        if res["state_code"] < int(min_state):
            return False
        if block_opposite_active and res["opposite_state_code"] > STATE_IDLE:
            return False
        return True

    return _gate
