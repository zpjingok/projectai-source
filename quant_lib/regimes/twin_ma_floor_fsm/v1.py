r"""Scale-Isomorphic Twin-MA Slender Trend Floor FSM & Pluggable Single-MA Carrier Mount
(`v1`, D-72 / D-75 / D-76 / D-77 / D-78).

Research origin & architectural decoupling:
  1. Prior `ma355060_orbit_fsm/v1` (absorbed from `ma35_50_60_regime_fsm_codex_bundle`) coupled `(35, 50, 60)`
     into a rigid 3-line curvature inequality `G(35,50) > G(50,60) > 0` with `Z35 >= 0.55`. During genuine
     trend floor-support pullbacks (`托底`), `MA35` naturally flattens/absorbs the price dip (`G(35,50) <= G(50,60)`)
     while `(50, 60)` rises steadily underneath — causing `orbit_fsm/v1` to miss 100% of `KQ.i@CZCE.SH 30m/s30m`
     (`2026-03-03 10:45 ~ 2026-03-05 09:00`, `0/22` bars) and drop out across 60% of `CFFEX.MO2612-C-6000 1m`.
  2. Prior `ma5060_dynamic_support/v1` classified `[t0, j]` event windows on `(50, 60)` only, using raw `ATR`
     gaps that break scale isomorphism when transferred to `(60, 120)` ($3.87\times$ wider intrinsic arm) or
     `(120, 168)` ($1.85\times$ wider intrinsic arm).
  3. This module cleanly splits the architecture into:
     - **Layer 1 (Isomorphic Twin-MA Slender Floor FSM)**: Recognizes slender trend floor support (`托底`) on
       ANY slow pair `(p_a, p_b)` — sharing identical dimensionless parameters across `(50, 60)`, `(60, 120)`,
       and `(120, 168)` via the exact Brownian-SNR lever-arm normalization $\kappa_{ab} = \frac{p_b - p_a}{2(p_a p_b)^{1/4}}$.
     - **Layer 2 (Pluggable Single-MA Carrier Mount)**: Independently mounts any upper single-MA carrier `p_c < p_a`
       (e.g., `MA35` onto `50/60` or `60/120`, `MA60` onto `120/168`), reusing `ma_primitives` (`line`, `arc`) and
       `single_ma_s_fsm/v1` without breaking floor continuity during carrier pullbacks.
     - **Layer 3 (Multi-Pair Isomorphic Cascade)**: Evaluates nested alignment across `(50, 60)`, `(60, 120)`,
       and `(120, 168)` on continuous bar sequences (`D-75`, zero calendar/time parameters).

Exact Mathematical Formulation (pure continuous OHLC, zero PnL/stop-loss, zero calendar parameters `D-75`):
  Origin shift `c0[t] = C[t] - C[0], h0[t] = H[t] - C[0], l0[t] = L[t] - C[0]` and causal `ATR_14 = SMA_14(TR)`
  guarantee bit-exact affine mirror symmetry (`P' = K - P`) and positive scale invariance (`P' = lambda * P`).
  For slow pair `(p_a, p_b)` (`6 <= p_a < p_b`), geometric scale $\bar{p} = \sqrt{p_a p_b}$, chord step
  $h_{ab} = \max(3, \lfloor 0.10\bar{p} \rfloor)$, deduction window $w_{ab} = \max(5, \lfloor 0.10 p_a \rfloor)$,
  floor residency windows $L_{\text{sup}} = \max(12, \lfloor 0.40 p_a \rfloor)$ and $L_{\text{ign}} = \max(6, \lfloor 0.16 p_a \rfloor)$,
  and polarity $\sigma \in \{+1, -1\}$:
    1. Exact Brownian-SNR Isomorphic Lever-Arm Gap Identity:
       $$\kappa_{ab} = \frac{p_b - p_a}{2\,(p_a p_b)^{1/4}}, \qquad
         G_{ab}^{(\sigma)}(t) = \sigma\frac{\text{SMA}_{p_a}(t) - \text{SMA}_{p_b}(t)}{\text{ATR}_t}, \qquad
         \widetilde{G}_{ab}^{(\sigma)}(t) = \frac{G_{ab}^{(\sigma)}(t)}{\kappa_{ab}}$$
       Under linear drift $C_t = C_0 + \sigma v t$, $\widetilde{G}_{ab}^* = (p_a p_b)^{1/4} v / \text{ATR}_t \equiv \sqrt{u_a^* u_b^*}$
       holds **identically** across `(50, 60)` ($\kappa=0.6756$), `(60, 120)` ($\kappa=3.2568$), and `(120, 168)` ($\kappa=2.0141$).
    2. Scale-Normalized SMA & Echo-Free EMA Drift Velocities:
       $$u_p^{(\sigma)}(t) = \sigma\sqrt{p}\frac{\text{SMA}_p(t) - \text{SMA}_p(t - h_{ab})}{h_{ab}\cdot\text{ATR}_t}, \qquad
         u_{ep}^{(\sigma)}(t) = \sigma\sqrt{p}\frac{\text{EMA}_p(t) - \text{EMA}_p(t - h_{ab})}{h_{ab}\cdot\text{ATR}_t}$$
    3. One-Sided Floor Residency (`单侧托底驻留率`, suppresses sideways window-dropout echo):
       Let $M_{\text{top}}^{(\sigma)}(t) = \max(\sigma\text{SMA}_{p_a}, \sigma\text{SMA}_{p_b})$ and
       $M_{\text{bot}}^{(\sigma)}(t) = \min(\sigma\text{SMA}_{p_a}, \sigma\text{SMA}_{p_b})$:
       $$\eta_{\text{sup}}^{(\sigma)}(t) = \text{SMA}_{L_{\text{sup}}}\!\big(\mathbb{I}[\sigma c_0 > M_{\text{bot}}^{(\sigma)}]\big), \qquad
         \eta_{\text{ign}}^{(\sigma)}(t) = \text{SMA}_{L_{\text{ign}}}\!\big(\mathbb{I}[\sigma c_0 > M_{\text{top}}^{(\sigma)}]\big)$$

  Three Pre-Considered Floor Characterizations (`FLOOR_FORMULATIONS`, hysteresis `CONFIRM_BARS = 2`):
    - `F1_IsoLever_EchoFreeFloor`: Isomorphic lever gap $\widetilde{G}_{ab}$ + echo-free EMA/SMA dual drift +
      one-sided floor residency $\eta_{\text{sup}}, \eta_{\text{ign}}$. Captures both pinched floor turns (`S1_TURN_FLOOR`,
      $\widetilde{G}_{ab} \in [-1.20, 1.20], \Delta\widetilde{G}_{ab} > 0.05$) and steady slender cruise (`S2_CRUISE_FLOOR`).
    - `F2_SlenderTube_ZeroBraid`: Pure SMA curve linearity ($E_a \ge 0.80, E_b \ge 0.75$) + zero-braid constraint
      (`cross_cnt <= 1` over $L_{\text{sup}}$) + causal flat-price deduction ($\widehat{Z}_a, \widehat{Z}_b > 0$) + residency.
    - `F3_EquilibriumDamping_Floor`: Second-order equilibrium gap damping ($\widetilde{G}_{ab}$ vs $u_{ea}$). Detects
      early catch-up turns ($\widetilde{G}_{ab} < u_{ea}, \Delta\widetilde{G}_{ab} > 0.05$) and exits hollow over-expanded
      tops early (`S4_LATE_FADE` as soon as $\widetilde{G}_{ab} > 2.2\max(u_{ea}, 0) + 0.65 \land \Delta\widetilde{G}_{ab} < -0.05$).

Plain-Chinese meaning & failure boundary:
  - 在看什么：先把双慢线（`50/60` 及同构的 `60/120`、`120/168`）独立识别成“细长不打麻花、价格持续单侧驻留其上的趋势托底带”（含刚粘合抬头初拐 `S1`、稳态细长巡航 `S2`、末端虚胖失速 `S4` 与影线回探贴底 `cushion_touch`）；再把 `MA35`（或 `MA60` 等单线）作为可插拔上层载体挂载，允许载体线在回踩承接时放缓缓冲而不断轨。
  - 什么时候会判错：单根极端长消息 K 线暴力 V 转刚刺穿双慢线的前 `1~5` 根内，`L_ign` 驻留率尚未累积满且乖离偏大，模型会主动观望防追高；若行情处于极宽幅箱体（单边上涨超过 `0.5 * p_a` 根后突然倒 V 暴跌），在倒 V 跌破顶轨前仍会短暂识别为趋势托底，需由上层入场好 K / S 弯触发与止损结构控制单笔风险。
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.ma_primitives.line import scan_ma_line
from quant_lib.regimes.single_ma_s_fsm.v1 import (
    STATE_S4_TURN_CONFIRM,
    precompute_s_fsm_context,
    scan_single_ma_s_fsm,
)

VERSION = "1.0.0-twin-ma-floor-fsm"
ATR_PERIOD = 14
CONFIRM_BARS = 2
CUSHION_TOUCH_WIN = 5

STATE_S0_IDLE = 0
STATE_S1_TURN_FLOOR = 1
STATE_S2_CRUISE_FLOOR = 2
STATE_S4_LATE_FADE = 4

STATE_NAMES: Dict[int, str] = {
    STATE_S0_IDLE: "S0_IDLE",
    STATE_S1_TURN_FLOOR: "S1_TURN_FLOOR",
    STATE_S2_CRUISE_FLOOR: "S2_CRUISE_FLOOR",
    STATE_S4_LATE_FADE: "S4_LATE_FADE",
}

ISOMORPHIC_PAIRS: Tuple[Tuple[int, int], ...] = (
    (50, 60),
    (60, 120),
    (120, 168),
)

DEFAULT_CARRIER_FOR_PAIR: Dict[Tuple[int, int], int] = {
    (50, 60): 35,
    (60, 120): 35,
    (120, 168): 60,
}

FLOOR_FORMULATIONS: Tuple[str, ...] = (
    "F1_IsoLever_EchoFreeFloor",
    "F2_SlenderTube_ZeroBraid",
    "F3_EquilibriumDamping_Floor",
)

CARRIER_C0_UNMOUNTED = 0
CARRIER_C1_LINE_OR_ARC = 1
CARRIER_C2_CUSHION_HOLD = 2
CARRIER_C3_S_TURN_CONFIRM = 3

CARRIER_STATE_NAMES: Dict[int, str] = {
    CARRIER_C0_UNMOUNTED: "C0_UNMOUNTED",
    CARRIER_C1_LINE_OR_ARC: "C1_LINE_OR_ARC",
    CARRIER_C2_CUSHION_HOLD: "C2_CUSHION_HOLD",
    CARRIER_C3_S_TURN_CONFIRM: "C3_S_TURN_CONFIRM",
}

CARRIER_MODES: Tuple[str, ...] = (
    "M0_FloorOnly",
    "M1_CarrierHoldOrLine",
    "M2_CarrierStrictLineArc",
    "M3_CarrierSTurn",
)


@dataclass(frozen=True)
class TwinFloorParams:
    """Dimensionless O(1) structural parameters shared identically across (50,60), (60,120), and (120,168)."""

    u_cruise_fast: float = 0.28
    u_cruise_slow: float = 0.18
    u_turn_fast: float = 0.12
    eta_cruise_min: float = 0.85
    bias_turn_max: float = 3.20


def compute_sma(arr: np.ndarray, p: int) -> np.ndarray:
    """Strictly causal SMA via exact sliding_window_view (zero cumsum float cancellation)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if p > 0 and n >= p:
        out[p - 1 :] = sliding_window_view(arr.astype(np.float64, copy=False), p).mean(axis=1)
    return out


def compute_ema_causal(arr: np.ndarray, p: int) -> np.ndarray:
    """Strictly causal EMA seeded at `SMA(arr[:p])` on `p0`-shifted array (zero window-drop echo)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if p <= 0 or n < p:
        return out
    alpha = 2.0 / (float(p) + 1.0)
    one_m = 1.0 - alpha
    out[p - 1] = float(np.mean(arr[:p], dtype=np.float64))
    for i in range(p, n):
        out[i] = alpha * float(arr[i]) + one_m * out[i - 1]
    return out


def compute_atr14(h_rel: np.ndarray, l_rel: np.ndarray, c_rel: np.ndarray, period: int = ATR_PERIOD) -> np.ndarray:
    """Strictly causal ATR(14) = SMA(TR, 14) on continuous OHLC sequence (D-75)."""
    n = len(c_rel)
    tr = np.zeros(n, dtype=np.float64)
    if n == 0:
        return tr
    tr[0] = float(h_rel[0] - l_rel[0])
    if n > 1:
        pc = c_rel[:-1]
        tr[1:] = np.maximum(
            h_rel[1:] - l_rel[1:],
            np.maximum(np.abs(h_rel[1:] - pc), np.abs(l_rel[1:] - pc)),
        )
    return compute_sma(tr, period)


def _shifted_deduction(ded_mean: np.ndarray, period: int, w_ded: int) -> np.ndarray:
    """Align causal `mean(c0[t - period + 1 .. t - period + w_ded])` at bar `t`."""
    n = len(ded_mean)
    out = np.full(n, np.nan, dtype=np.float64)
    shift = int(period) - int(w_ded)
    if shift <= 0:
        raise ValueError(f"Causal deduction requires period > w_ded, got period={period}, w_ded={w_ded}")
    if n > shift:
        out[shift:] = ded_mean[:-shift]
    return out


def _rolling_any_bool(mask: np.ndarray, win: int) -> np.ndarray:
    """Strictly causal rolling OR over `win` bars (`[max(0, t-win+1) .. t]`)."""
    n = len(mask)
    if n == 0 or win <= 1:
        return mask.astype(bool, copy=True)
    csum = np.cumsum(mask.astype(np.int32))
    out = np.empty(n, dtype=bool)
    k = min(win, n)
    out[:k] = csum[:k] > 0
    if n > win:
        out[win:] = (csum[win:] - csum[:-win]) > 0
    return out


def _run_floor_hysteresis(
    valid: np.ndarray,
    c_enter: np.ndarray,
    c_hold: np.ndarray,
    t_enter: np.ndarray,
    t_hold: np.ndarray,
    late_fade: np.ndarray,
    start_t: int,
) -> np.ndarray:
    """Single-pass causal 4-state hysteresis machine for one polarity (`+1` or `-1`)."""
    n = len(valid)
    out = np.zeros(n, dtype=np.int8)
    state = STATE_S0_IDLE
    s1_streak = 0
    s2_streak = 0

    for t in range(start_t, n):
        if not valid[t]:
            state = STATE_S0_IDLE
            s1_streak = 0
            s2_streak = 0
            continue

        ce = bool(c_enter[t])
        ch = bool(c_hold[t])
        te = bool(t_enter[t])
        th = bool(t_hold[t])
        lf = bool(late_fade[t])

        if state == STATE_S2_CRUISE_FLOOR:
            if not ch:
                state = STATE_S4_LATE_FADE if lf else STATE_S0_IDLE
                s1_streak = 0
                s2_streak = 0
        elif state == STATE_S1_TURN_FLOOR:
            s2_streak = (s2_streak + 1) if ce else 0
            if s2_streak >= CONFIRM_BARS:
                state = STATE_S2_CRUISE_FLOOR
                s1_streak = 0
            elif not th:
                state = STATE_S4_LATE_FADE if lf else STATE_S0_IDLE
                s1_streak = 0
        else:
            s2_streak = (s2_streak + 1) if ce else 0
            s1_streak = (s1_streak + 1) if te else 0
            if s2_streak >= CONFIRM_BARS:
                state = STATE_S2_CRUISE_FLOOR
                s1_streak = 0
            elif s1_streak >= CONFIRM_BARS:
                state = STATE_S1_TURN_FLOOR
            else:
                state = STATE_S4_LATE_FADE if lf else STATE_S0_IDLE

        out[t] = state

    return out


def precompute_twin_floor_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    pair: Tuple[int, int] = (50, 60),
    params: TwinFloorParams = TwinFloorParams(),
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute scale-isomorphic Twin-MA Slender Floor features & all 3 formulations (`F1/F2/F3`)."""
    pa, pb = int(pair[0]), int(pair[1])
    if not (6 <= pa < pb):
        raise ValueError(f"Twin floor pair must satisfy 6 <= p_a < p_b, got {pair!r}")

    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)
    if len(o_arr) != n or len(h_arr) != n or len(l_arr) != n:
        raise ValueError("o, h, l, c arrays must have identical length")

    p_bar = math.sqrt(float(pa * pb))
    kappa = float(pb - pa) / (2.0 * math.sqrt(p_bar))
    h_step = max(3, int(math.floor(0.10 * p_bar)))
    w_ded = max(5, int(math.floor(0.10 * float(pa))))
    if w_ded >= pa:
        w_ded = pa - 1
    l_sup = max(12, int(math.floor(0.40 * float(pa))))
    l_ign = max(6, int(math.floor(0.16 * float(pa))))
    start_t = pb + max(h_step, l_sup)

    if n == 0 or n <= start_t:
        empty_f = np.full(n, np.nan, dtype=np.float64)
        empty_i = np.zeros(n, dtype=np.int8)
        empty_b = np.zeros(n, dtype=bool)
        by_form = {
            fm: {
                1: {"state": empty_i.copy(), "active": empty_b.copy(), "cushion_touch": empty_b.copy()},
                -1: {"state": empty_i.copy(), "active": empty_b.copy(), "cushion_touch": empty_b.copy()},
                "regime": empty_i.copy(),
            }
            for fm in FLOOR_FORMULATIONS
        }
        return {
            "version": VERSION,
            "n": int(n),
            "pair": (pa, pb),
            "scale_id": f"{pa}_{pb}",
            "kappa": kappa,
            "h_step": h_step,
            "w_ded": w_ded,
            "l_sup": l_sup,
            "l_ign": l_ign,
            "start_t": start_t,
            "params": params,
            "p0": float(c_arr[0]) if n > 0 else 0.0,
            "o_rel": empty_f,
            "h_rel": empty_f,
            "l_rel": empty_f,
            "c_rel": empty_f,
            "valid_bar": empty_b,
            "atr14": empty_f,
            "ma_a_rel": empty_f,
            "ma_b_rel": empty_f,
            "g_raw_pos": empty_f,
            "g_iso_pos": empty_f,
            "dg_iso_pos": empty_f,
            "ua_pos": empty_f,
            "ub_pos": empty_f,
            "uea_pos": empty_f,
            "ueb_pos": empty_f,
            "zha_pos": empty_f,
            "zhb_pos": empty_f,
            "er_a": empty_f,
            "er_b": empty_f,
            "cross_cnt": np.zeros(n, dtype=np.int32),
            "formulations": by_form,
            "prim_ctx": shared_prim_ctx,
            "carrier_cache": {},
        }

    p0 = float(c_arr[0])
    o_rel = o_arr - p0
    h_rel = h_arr - p0
    l_rel = l_arr - p0
    c_rel = c_arr - p0

    atr14 = compute_atr14(h_rel, l_rel, c_rel, period=ATR_PERIOD)
    ma_a = compute_sma(c_rel, pa)
    ma_b = compute_sma(c_rel, pb)
    ema_a = compute_ema_causal(c_rel, pa)
    ema_b = compute_ema_causal(c_rel, pb)

    ded_mean = compute_sma(c_rel, w_ded)
    ded_a = _shifted_deduction(ded_mean, pa, w_ded)
    ded_b = _shifted_deduction(ded_mean, pb, w_ded)

    ma_a_lag = np.r_[np.full(h_step, np.nan), ma_a[:-h_step]]
    ma_b_lag = np.r_[np.full(h_step, np.nan), ma_b[:-h_step]]
    ema_a_lag = np.r_[np.full(h_step, np.nan), ema_a[:-h_step]]
    ema_b_lag = np.r_[np.full(h_step, np.nan), ema_b[:-h_step]]

    idx_ok = np.arange(n) >= start_t
    valid_bar = (
        idx_ok
        & np.isfinite(atr14)
        & (atr14 > 0.0)
        & np.isfinite(ma_a)
        & np.isfinite(ma_b)
        & np.isfinite(ma_a_lag)
        & np.isfinite(ma_b_lag)
        & np.isfinite(ema_a)
        & np.isfinite(ema_b)
        & np.isfinite(ema_a_lag)
        & np.isfinite(ema_b_lag)
        & np.isfinite(ded_a)
        & np.isfinite(ded_b)
    )

    atr_safe = np.where(valid_bar, atr14, np.nan)
    spa, spb = math.sqrt(float(pa)), math.sqrt(float(pb))
    with np.errstate(divide="ignore", invalid="ignore"):
        g_raw_pos = (ma_a - ma_b) / atr_safe
        g_iso_pos = g_raw_pos / kappa
        g_iso_lag = np.r_[np.full(h_step, np.nan), ((ma_a - ma_b) / np.where(atr14 > 0.0, atr14, np.nan) / kappa)[:-h_step]]
        dg_iso_pos = np.where(valid_bar & np.isfinite(g_iso_lag), g_iso_pos - g_iso_lag, np.nan)

        ua_pos = spa * (ma_a - ma_a_lag) / (float(h_step) * atr_safe)
        ub_pos = spb * (ma_b - ma_b_lag) / (float(h_step) * atr_safe)
        uea_pos = spa * (ema_a - ema_a_lag) / (float(h_step) * atr_safe)
        ueb_pos = spb * (ema_b - ema_b_lag) / (float(h_step) * atr_safe)

        zha_pos = (c_rel - ded_a) / (spa * atr_safe)
        zhb_pos = (c_rel - ded_b) / (spb * atr_safe)

    # Pure SMA trajectory linearity & zero-braid cross count over l_sup
    da1 = np.r_[np.nan, ma_a[1:] - ma_a[:-1]]
    db1 = np.r_[np.nan, ma_b[1:] - ma_b[:-1]]
    er_a = np.full(n, np.nan, dtype=np.float64)
    er_b = np.full(n, np.nan, dtype=np.float64)
    cross_cnt = np.zeros(n, dtype=np.int32)
    if n >= pb + l_sup:
        wa = sliding_window_view(da1[pb:], l_sup)
        wb = sliding_window_view(db1[pb:], l_sup)
        er_a[pb + l_sup - 1 :] = np.abs(wa.sum(axis=1)) / np.maximum(np.abs(wa).sum(axis=1), 1e-12)
        er_b[pb + l_sup - 1 :] = np.abs(wb.sum(axis=1)) / np.maximum(np.abs(wb).sum(axis=1), 1e-12)
        raw_diff = ma_a[pb:] - ma_b[pb:]
        sg = np.where(raw_diff > 0.0, 1, np.where(raw_diff < 0.0, -1, 0))
        wsg = sliding_window_view(sg, l_sup)
        cross_cnt[pb + l_sup - 1 :] = np.sum((wsg[:, 1:] * wsg[:, :-1]) < 0, axis=1)

    valid_full = valid_bar & np.isfinite(dg_iso_pos)

    by_form: Dict[str, Any] = {fm: {} for fm in FLOOR_FORMULATIONS}
    for sgn in (1, -1):
        sf = float(sgn)
        ua = sf * ua_pos
        ub = sf * ub_pos
        uea = sf * uea_pos
        ueb = sf * ueb_pos
        gi = sf * g_iso_pos
        dgi = sf * dg_iso_pos
        zha = sf * zha_pos
        zhb = sf * zhb_pos

        s_ma_a = sf * ma_a
        s_ma_b = sf * ma_b
        m_top = np.maximum(s_ma_a, s_ma_b)
        m_bot = np.minimum(s_ma_a, s_ma_b)
        s_c = sf * c_rel
        # Exact mirror-symmetric extreme wick toward the floor: L for long (+1), -H for short (-1)
        s_ext = l_rel if sgn == 1 else (-h_rel)

        with np.errstate(divide="ignore", invalid="ignore"):
            d_top = (s_c - m_top) / atr_safe
            d_bot = (s_c - m_bot) / atr_safe
            d_wick = (s_ext - m_top) / atr_safe

        eta_sup = compute_sma((s_c > m_bot).astype(np.float64), l_sup)
        eta_ign = compute_sma((s_c > m_top).astype(np.float64), l_ign)
        v_ok = valid_full & np.isfinite(eta_sup) & np.isfinite(eta_ign)

        wick_near = v_ok & (d_wick <= 1.00) & (d_bot > -0.25)
        recent_wick_near = _rolling_any_bool(wick_near, CUSHION_TOUCH_WIN)

        # --- Formulation 1: Isomorphic Lever Gap + Echo-Free Dual Drift + Floor Residency ---
        # Note: in exact Brownian units, steady-state gi == sqrt(ua * ub) (O(1) across all pairs).
        f1_c_ent = (
            v_ok
            & (gi > 0.0)
            & (eta_sup >= params.eta_cruise_min)
            & (ua >= params.u_cruise_fast)
            & (ub >= params.u_cruise_slow)
            & (uea >= 0.22)
            & (ueb >= 0.12)
            & (d_top > 0.0)
        )
        f1_c_hld = (
            v_ok
            & (gi > 0.0)
            & (eta_sup >= 0.75)
            & (ua > 0.05)
            & (ub > 0.05)
            & (uea > 0.0)
            & ((d_top > 0.0) | ((dgi >= -0.02) & (d_bot > 0.0)))
        )
        f1_t_ent = (
            v_ok
            & (gi >= -0.35)
            & (gi <= 0.45)
            & (dgi > 0.01)
            & (eta_ign >= 0.85)
            & (ua >= params.u_turn_fast)
            & (ub >= 0.02)
            & (uea >= 0.20)
            & (ueb >= 0.08)
            & (d_top > 0.0)
            & (d_top <= params.bias_turn_max)
        )
        f1_t_hld = (
            v_ok
            & (gi >= -0.35)
            & ((dgi >= -0.01) | (gi > 0.0))
            & (eta_ign >= 0.70)
            & (ua > 0.04)
            & (ub >= 0.0)
            & (uea > 0.04)
            & (d_bot > 0.0)
            & (d_top <= params.bias_turn_max + 0.30)
        )
        f1_fade = v_ok & (gi > 0.08) & ((uea <= 0.0) | ((dgi < -0.04) & (d_top <= 0.0)))

        # --- Formulation 2: Slender Tube Linearity + Zero-Braid + Flat-Price Deduction ---
        v_er_ok = v_ok & np.isfinite(er_a) & np.isfinite(er_b)
        no_braid = cross_cnt <= 1
        f2_c_ent = (
            v_er_ok
            & no_braid
            & (gi > 0.0)
            & (eta_sup >= 0.88)
            & (er_a >= 0.80)
            & (er_b >= 0.75)
            & (ua >= params.u_cruise_fast)
            & (ub >= params.u_cruise_slow)
            & (zha > 0.0)
            & (zhb > 0.0)
            & (d_top > 0.0)
        )
        f2_c_hld = (
            v_er_ok
            & no_braid
            & (gi > 0.0)
            & (eta_sup >= 0.78)
            & (er_a >= 0.60)
            & (er_b >= 0.55)
            & (ua > 0.05)
            & (ub > 0.05)
            & ((d_top > 0.0) | ((dgi >= -0.02) & (d_bot > 0.0) & (zha > 0.0)))
        )
        f2_t_ent = (
            v_er_ok
            & no_braid
            & (gi >= -0.30)
            & (gi <= 0.45)
            & (dgi > 0.02)
            & (eta_ign >= 0.85)
            & (er_a >= 0.68)
            & (ua >= 0.16)
            & (ub >= 0.04)
            & (zha >= 0.18)
            & (zhb > 0.0)
            & (d_top > 0.0)
            & (d_top <= params.bias_turn_max)
        )
        f2_t_hld = (
            v_er_ok
            & no_braid
            & (gi >= -0.30)
            & (eta_ign >= 0.70)
            & (ua > 0.04)
            & (ub >= 0.0)
            & (zha > 0.0)
            & (d_bot > 0.0)
            & (d_top <= params.bias_turn_max + 0.30)
        )
        f2_fade = v_er_ok & (gi > 0.08) & ((er_a < 0.48) | ((ua <= 0.0) & (dgi < -0.03)))

        # --- Formulation 3: Second-Order Equilibrium Gap Damping (G_iso vs u_ea, steady-state gi == u) ---
        uea_pos_clamp = np.maximum(uea, 0.0)
        hollow_top = v_ok & (gi > (1.60 * uea_pos_clamp + 0.25)) & (dgi < -0.02)
        f3_c_ent = (
            v_ok
            & (gi > 0.0)
            & (~hollow_top)
            & (eta_sup >= params.eta_cruise_min)
            & (ua >= params.u_cruise_fast)
            & (ub >= params.u_cruise_slow)
            & (uea >= 0.25)
            & (d_top > 0.0)
        )
        f3_c_hld = (
            v_ok
            & (gi > 0.0)
            & (~hollow_top)
            & (eta_sup >= 0.75)
            & (ua > 0.05)
            & (ub > 0.05)
            & (uea > 0.05)
            & ((d_top > 0.0) | ((dgi >= 0.0) & (d_bot > 0.0)))
        )
        f3_t_ent = (
            v_ok
            & (gi >= -0.35)
            & (gi < np.maximum(0.30, uea))
            & (dgi > 0.01)
            & (eta_ign >= 0.85)
            & (ua >= params.u_turn_fast)
            & (ub >= 0.02)
            & (uea >= 0.20)
            & (d_top > 0.0)
            & (d_top <= params.bias_turn_max)
        )
        f3_t_hld = (
            v_ok
            & (gi >= -0.35)
            & (~hollow_top)
            & (eta_ign >= 0.70)
            & (ua > 0.04)
            & (ub >= 0.0)
            & (uea > 0.04)
            & (d_bot > 0.0)
            & (d_top <= params.bias_turn_max + 0.30)
        )
        f3_fade = hollow_top | (v_ok & (gi > 0.08) & (uea <= 0.0))

        spec_map = {
            "F1_IsoLever_EchoFreeFloor": (f1_c_ent, f1_c_hld, f1_t_ent, f1_t_hld, f1_fade),
            "F2_SlenderTube_ZeroBraid": (f2_c_ent, f2_c_hld, f2_t_ent, f2_t_hld, f2_fade),
            "F3_EquilibriumDamping_Floor": (f3_c_ent, f3_c_hld, f3_t_ent, f3_t_hld, f3_fade),
        }
        for fm, (ce, ch, te, th, lf) in spec_map.items():
            st = _run_floor_hysteresis(v_ok, ce, ch, te, th, lf, start_t)
            act = (st == STATE_S1_TURN_FLOOR) | (st == STATE_S2_CRUISE_FLOOR)
            ctouch = act & recent_wick_near & (d_bot > 0.0)
            by_form[fm][sgn] = {
                "state": st,
                "active": act,
                "cushion_touch": ctouch,
                "eta_sup": eta_sup,
                "eta_ign": eta_ign,
                "d_top": d_top,
                "d_bot": d_bot,
                "d_wick": d_wick,
            }

    for fm in FLOOR_FORMULATIONS:
        sl = by_form[fm][1]["state"]
        ss = by_form[fm][-1]["state"]
        al = by_form[fm][1]["active"]
        as_ = by_form[fm][-1]["active"]
        reg = np.where(al & as_, 0, np.where(al, sl, np.where(as_, -ss, 0))).astype(np.int8)
        by_form[fm]["regime"] = reg

    return {
        "version": VERSION,
        "n": int(n),
        "pair": (pa, pb),
        "scale_id": f"{pa}_{pb}",
        "kappa": kappa,
        "h_step": h_step,
        "w_ded": w_ded,
        "l_sup": l_sup,
        "l_ign": l_ign,
        "start_t": start_t,
        "params": params,
        "p0": p0,
        "o_rel": o_rel,
        "h_rel": h_rel,
        "l_rel": l_rel,
        "c_rel": c_rel,
        "valid_bar": valid_full,
        "atr14": atr14,
        "ma_a_rel": ma_a,
        "ma_b_rel": ma_b,
        "g_raw_pos": g_raw_pos,
        "g_iso_pos": g_iso_pos,
        "dg_iso_pos": dg_iso_pos,
        "ua_pos": ua_pos,
        "ub_pos": ub_pos,
        "uea_pos": uea_pos,
        "ueb_pos": ueb_pos,
        "zha_pos": zha_pos,
        "zhb_pos": zhb_pos,
        "er_a": er_a,
        "er_b": er_b,
        "cross_cnt": cross_cnt,
        "formulations": by_form,
        "prim_ctx": shared_prim_ctx,
        "carrier_cache": {},
    }


def scan_twin_floor_for_side(
    ctx: Dict[str, Any],
    side: int,
    *,
    formulation: str = "F1_IsoLever_EchoFreeFloor",
) -> Dict[str, np.ndarray]:
    """Return precomputed directional state & feature arrays for polarity `side` (`+1` or `-1`)."""
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side!r}")
    if formulation not in FLOOR_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}, expected one of {FLOOR_FORMULATIONS}")
    return ctx["formulations"][formulation][int(side)]


def mount_single_ma_carrier(
    ctx: Dict[str, Any],
    *,
    carrier_p: Optional[int] = None,
    formulation: str = "F1_IsoLever_EchoFreeFloor",
) -> Dict[int, Dict[str, np.ndarray]]:
    """Layer 2: Decoupled pluggable Single-MA Carrier Mount onto Twin-MA Floor `(p_a, p_b)`.

    Reuses frozen `ma_primitives` (`line`, `arc`) and `single_ma_s_fsm/v1` without modifying
    Layer-1 floor states. Crucially preserves `C2_CUSHION_HOLD` during carrier pullback cushions
    where `G(c, a) <= G(a, b)` would have killed rigid 3-MA `orbit_fsm`.
    """
    if formulation not in FLOOR_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")
    pair = tuple(ctx["pair"])
    pa = int(pair[0])
    pc = int(carrier_p) if carrier_p is not None else int(DEFAULT_CARRIER_FOR_PAIR.get(pair, max(3, int(round(0.65 * pa)))))
    if not (3 <= pc < pa):
        raise ValueError(f"carrier_p must satisfy 3 <= carrier_p < p_a({pa}), got {pc}")

    cache_key = (pc, formulation)
    cached = ctx["carrier_cache"].get(cache_key)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    if n == 0 or not np.any(ctx["valid_bar"]):
        empty_i = np.zeros(n, dtype=np.int8)
        empty_b = np.zeros(n, dtype=bool)
        empty_f = np.full(n, np.nan, dtype=np.float64)
        res_empty = {
            sgn: {
                "carrier_p": pc,
                "carrier_state": empty_i.copy(),
                "mounted_hold_or_line": empty_b.copy(),
                "mounted_strict_line_arc": empty_b.copy(),
                "mounted_s_turn": empty_b.copy(),
                "gc_a": empty_f.copy(),
                "uc": empty_f.copy(),
            }
            for sgn in (1, -1)
        }
        ctx["carrier_cache"][cache_key] = res_empty
        return res_empty

    prim_ctx = ctx.get("prim_ctx")
    if prim_ctx is None:
        p0 = float(ctx["p0"])
        prim_ctx = precompute_ma_primitives_context(
            ctx["o_rel"] + p0,
            ctx["h_rel"] + p0,
            ctx["l_rel"] + p0,
            ctx["c_rel"] + p0,
            periods=(pc, pa, int(pair[1])),
        )
        ctx["prim_ctx"] = prim_ctx
    else:
        ensure_period(prim_ctx, pc)

    s_ctx = ctx.get("s_fsm_ctx")
    if s_ctx is None:
        p0 = float(ctx["p0"])
        s_ctx = precompute_s_fsm_context(
            ctx["o_rel"] + p0,
            ctx["h_rel"] + p0,
            ctx["l_rel"] + p0,
            ctx["c_rel"] + p0,
            periods=(pc,),
        )
        ctx["s_fsm_ctx"] = s_ctx

    kin_c = ensure_period(prim_ctx, pc)
    line_c = scan_ma_line(prim_ctx, pc)
    arc_c = scan_ma_arc(prim_ctx, pc)
    sfsm_c = scan_single_ma_s_fsm(s_ctx, pc)

    ma_c_rel = kin_c["ma_rel"]
    vc_bar = kin_c["v_bar"]
    ma_a_rel = ctx["ma_a_rel"]
    ma_b_rel = ctx["ma_b_rel"]
    c_rel = ctx["c_rel"]
    atr_safe = np.where(ctx["valid_bar"], ctx["atr14"], np.nan)

    out: Dict[int, Dict[str, np.ndarray]] = {}
    for sgn in (1, -1):
        sf = float(sgn)
        floor_side = ctx["formulations"][formulation][sgn]
        floor_act = floor_side["active"] & ctx["valid_bar"] & np.isfinite(ma_c_rel) & np.isfinite(vc_bar)

        s_mc = sf * ma_c_rel
        s_ma = sf * ma_a_rel
        s_mb = sf * ma_b_rel
        m_bot = np.minimum(s_ma, s_mb)
        s_c = sf * c_rel
        uc = sf * vc_bar
        with np.errstate(divide="ignore", invalid="ignore"):
            gc_a = (s_mc - s_ma) / atr_safe

        is_line = line_c["line_up"] if sgn == 1 else line_c["line_dn"]
        is_a2l = arc_c["arc_to_line_up"] if sgn == 1 else arc_c["arc_to_line_dn"]
        is_rev = arc_c["rev_arc_up"] if sgn == 1 else arc_c["rev_arc_dn"]
        s_st = sfsm_c[sgn]["state"]
        s4_recent = _rolling_any_bool(s_st == STATE_S4_TURN_CONFIRM, 2)

        # Strict directional structure on single MA carrier above twin floor
        strict_line_arc = floor_act & (gc_a > 0.0) & (is_line | is_a2l | is_rev) & (s_c > m_bot)
        # Cushion hold: carrier stays above MA_a (within -0.05 ATR kiss tolerance) and hasn't rolled negative
        cushion_hold = floor_act & (gc_a > -0.05) & ((gc_a > 0.0) | (uc > 0.12)) & (uc >= -0.05) & (s_c > m_bot)
        s_turn = floor_act & (gc_a > -0.15) & s4_recent & (s_c > m_bot)

        c_state = np.zeros(n, dtype=np.int8)
        c_state = np.where(
            s_turn,
            CARRIER_C3_S_TURN_CONFIRM,
            np.where(
                strict_line_arc,
                CARRIER_C1_LINE_OR_ARC,
                np.where(cushion_hold, CARRIER_C2_CUSHION_HOLD, CARRIER_C0_UNMOUNTED),
            ),
        ).astype(np.int8)

        out[sgn] = {
            "carrier_p": pc,
            "carrier_state": c_state,
            "mounted_hold_or_line": cushion_hold | strict_line_arc | s_turn,
            "mounted_strict_line_arc": strict_line_arc | s_turn,
            "mounted_s_turn": s_turn,
            "gc_a": gc_a,
            "uc": uc,
        }

    ctx["carrier_cache"][cache_key] = out
    return out


def precompute_isomorphic_cascade_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    pairs: Sequence[Tuple[int, int]] = ISOMORPHIC_PAIRS,
    params: TwinFloorParams = TwinFloorParams(),
) -> Dict[str, Any]:
    """Precompute all 3 isomorphic slow-floor scales `(50,60), (60,120), (120,168)` sharing one primitive cache."""
    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)

    all_ps = sorted({35, 50, 60, 120, 168} | {int(x) for pr in pairs for x in pr})
    prim_ctx = precompute_ma_primitives_context(o_arr, h_arr, l_arr, c_arr, periods=all_ps)
    pair_ctxs: Dict[Tuple[int, int], Dict[str, Any]] = {}
    for pr in pairs:
        key = (int(pr[0]), int(pr[1]))
        p_ctx = precompute_twin_floor_context(
            o_arr, h_arr, l_arr, c_arr, pair=key, params=params, shared_prim_ctx=prim_ctx
        )
        for fm in FLOOR_FORMULATIONS:
            mount_single_ma_carrier(p_ctx, carrier_p=DEFAULT_CARRIER_FOR_PAIR.get(key), formulation=fm)
        pair_ctxs[key] = p_ctx

    return {
        "version": VERSION,
        "n": len(c_arr),
        "pairs": tuple((int(a), int(b)) for a, b in pairs),
        "pair_ctxs": pair_ctxs,
        "prim_ctx": prim_ctx,
    }


def evaluate_isomorphic_cascade(
    cascade_ctx: Dict[str, Any],
    j: int,
    side: int,
    *,
    formulation: str = "F1_IsoLever_EchoFreeFloor",
) -> Dict[str, Any]:
    """Evaluate nested `(50,60) -> (60,120) -> (120,168)` isomorphic floor alignment at bar `j`."""
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side!r}")
    n = int(cascade_ctx["n"])
    if not (0 <= j < n):
        return {"cascade_tier": "Warmup", "n_active": 0, "n_opp_active": 0, "pairs": {}}

    p_ctxs: Dict[Tuple[int, int], Dict[str, Any]] = cascade_ctx["pair_ctxs"]
    details: Dict[str, Any] = {}
    n_act = 0
    n_opp = 0
    n_fade = 0
    n_valid = 0

    for pr in cascade_ctx["pairs"]:
        p_ctx = p_ctxs[pr]
        if not bool(p_ctx["valid_bar"][j]):
            details[p_ctx["scale_id"]] = {"state": "Warmup", "mounted": False}
            continue
        n_valid += 1
        st = int(p_ctx["formulations"][formulation][side]["state"][j])
        opp_act = bool(p_ctx["formulations"][formulation][-side]["active"][j])
        mnt_map = mount_single_ma_carrier(p_ctx, formulation=formulation)
        mnt_ok = bool(mnt_map[side]["mounted_hold_or_line"][j])
        ctouch = bool(p_ctx["formulations"][formulation][side]["cushion_touch"][j])
        if st in (STATE_S1_TURN_FLOOR, STATE_S2_CRUISE_FLOOR):
            n_act += 1
        elif st == STATE_S4_LATE_FADE:
            n_fade += 1
        if opp_act:
            n_opp += 1
        details[p_ctx["scale_id"]] = {
            "state": STATE_NAMES[st],
            "state_code": st,
            "mounted": mnt_ok,
            "cushion_touch": ctouch,
            "opposite_active": opp_act,
        }

    if n_valid == 0:
        tier = "Warmup"
    elif n_act >= 2 and n_opp == 0:
        tier = "Cascade_2Plus_Resonant"
    elif n_act == 1 and n_opp == 0:
        tier = "Cascade_Single_NoOpp"
    elif n_act >= 1 and n_opp >= 1:
        tier = "Cascade_LocalFloor_CounterMacro"
    elif n_opp >= 2:
        tier = "Cascade_StrongCounterFloor"
    elif n_fade >= 1:
        tier = "Cascade_LateFade"
    else:
        tier = "Cascade_Neutral"

    return {
        "cascade_tier": tier,
        "n_active": n_act,
        "n_opp_active": n_opp,
        "n_fade": n_fade,
        "pairs": details,
    }


def _opt_round(val: float, digits: int = 6) -> Optional[float]:
    if not math.isfinite(val):
        return None
    return round(float(val), digits)


def evaluate_bar_twin_floor(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    *,
    formulation: str = "F1_IsoLever_EchoFreeFloor",
    carrier_p: Optional[int] = None,
) -> Dict[str, Any]:
    """Evaluate Layer-1 Twin-MA Floor + Layer-2 Single-MA Carrier state at bar `j` for `side` (`+1/-1`)."""
    n = int(ctx["n"])
    if side not in (1, -1) or not (0 <= j < n) or not bool(ctx["valid_bar"][j]):
        return {
            "state": "Warmup",
            "state_code": STATE_S0_IDLE,
            "opposite_active": False,
            "active": False,
            "cushion_touch": False,
            "carrier_state": "C0_UNMOUNTED",
            "mounted_hold_or_line": False,
            "mounted_strict_line_arc": False,
            "mounted_s_turn": False,
            "suggested_weight": 0.0,
            "g_raw": None,
            "g_iso": None,
            "dg_iso": None,
            "ua": None,
            "ub": None,
            "uea": None,
            "eta_sup": None,
        }

    sf = float(side)
    f_side = ctx["formulations"][formulation][side]
    f_opp = ctx["formulations"][formulation][-side]
    st_code = int(f_side["state"][j])
    act = bool(f_side["active"][j])
    opp_act = bool(f_opp["active"][j])
    ctouch = bool(f_side["cushion_touch"][j])

    mnt = mount_single_ma_carrier(ctx, carrier_p=carrier_p, formulation=formulation)[side]
    c_code = int(mnt["carrier_state"][j])
    m_hold = bool(mnt["mounted_hold_or_line"][j])
    m_strict = bool(mnt["mounted_strict_line_arc"][j])
    m_sturn = bool(mnt["mounted_s_turn"][j])

    if st_code == STATE_S2_CRUISE_FLOOR and m_hold:
        weight = 1.0
    elif st_code == STATE_S2_CRUISE_FLOOR:
        weight = 0.75
    elif st_code == STATE_S1_TURN_FLOOR and m_hold:
        weight = 0.50
    elif st_code == STATE_S1_TURN_FLOOR:
        weight = 0.35
    else:
        weight = 0.0

    return {
        "state": STATE_NAMES[st_code],
        "state_code": st_code,
        "opposite_active": opp_act,
        "active": act,
        "cushion_touch": ctouch,
        "carrier_state": CARRIER_STATE_NAMES[c_code],
        "mounted_hold_or_line": m_hold,
        "mounted_strict_line_arc": m_strict,
        "mounted_s_turn": m_sturn,
        "suggested_weight": weight,
        "g_raw": _opt_round(sf * float(ctx["g_raw_pos"][j])),
        "g_iso": _opt_round(sf * float(ctx["g_iso_pos"][j])),
        "dg_iso": _opt_round(sf * float(ctx["dg_iso_pos"][j])),
        "ua": _opt_round(sf * float(ctx["ua_pos"][j])),
        "ub": _opt_round(sf * float(ctx["ub_pos"][j])),
        "uea": _opt_round(sf * float(ctx["uea_pos"][j])),
        "eta_sup": _opt_round(float(f_side["eta_sup"][j])),
    }


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Optional[Dict[str, Sequence[Dict[str, Any]]]] = None,
    *,
    pair: Tuple[int, int] = (50, 60),
    carrier_p: Optional[int] = None,
    params: TwinFloorParams = TwinFloorParams(),
) -> Dict[str, Any]:
    """Modular strategy adapter (`quant_lib/strategies/` contract) for `(symbol, tf)`."""
    _ = bars_by_tf
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    ctx = precompute_twin_floor_context(o, h, l, c, pair=pair, params=params)
    for fm in FLOOR_FORMULATIONS:
        mount_single_ma_carrier(ctx, carrier_p=carrier_p, formulation=fm)
    return {
        "symbol": symbol,
        "tf": tf,
        "twin_floor_ctx": ctx,
        "ready": len(bars) > int(ctx["start_t"]),
    }


def make_regime_gate(
    *,
    formulation: str = "F1_IsoLever_EchoFreeFloor",
    carrier_mode: str = "M1_CarrierHoldOrLine",
    carrier_p: Optional[int] = None,
    min_state: int = STATE_S1_TURN_FLOOR,
    block_opposite_active: bool = True,
) -> Callable[[Dict[str, Any], Dict[str, Any]], bool]:
    """Build a `REGIME_GATE_FN(raw_sig, regime_ctx)` callable for `quant_lib/strategies/`."""
    if carrier_mode not in CARRIER_MODES:
        raise ValueError(f"Unknown carrier_mode {carrier_mode!r}, expected {CARRIER_MODES}")

    def _gate(raw_sig: Dict[str, Any], regime_ctx: Dict[str, Any]) -> bool:
        ctx = regime_ctx.get("twin_floor_ctx") if isinstance(regime_ctx, dict) else None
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

        res = evaluate_bar_twin_floor(ctx, int(j), side, formulation=formulation, carrier_p=carrier_p)
        if not res["active"] or int(res["state_code"]) < int(min_state):
            return False
        if block_opposite_active and res["opposite_active"]:
            return False
        if carrier_mode == "M1_CarrierHoldOrLine" and not res["mounted_hold_or_line"]:
            return False
        if carrier_mode == "M2_CarrierStrictLineArc" and not res["mounted_strict_line_arc"]:
            return False
        if carrier_mode == "M3_CarrierSTurn" and not res["mounted_s_turn"]:
            return False
        return True

    return _gate
