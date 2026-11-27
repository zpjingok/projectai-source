r"""Decoupled `MA20-MA35` Parallel Orbit FSM & 4-Layer Modular Trend Stacker
(`ma2035_orbit_v1`, D-72 / D-75 / D-76 / D-77 / D-78 / D-80).

Research origin & architectural role:
  1. Existing `quant_lib/entries/ma2035_wedge_pullback/v2.py` is an entry trigger bound to `MA3 x MA5`
     crosses inside the first wedge after a `MA35` arc (`0/10` hits on `STR-V2-0015` silk-orbit benchmarks
     `S-0001..S-0709` because in steady parallel orbits `C` stays on the trend side of `MA20` `94%~100%`
     of bars while pullbacks only touch `MA5/MA10`).
  2. To solve missed-ignition mid-trend entries and exits (`错过了行情启动阶段后，在趋势中途寻找入场与离场点`),
     ZPJ defined a 4-layer composable regime stack before mounting `5-10-20` or `10-20-35` S-curves:
       - Brick 1: `(50, 60)` narrow floor channel (`twin_ma_floor_fsm/v1`, ratio `1.20`, $\kappa=0.6756$)
       - Brick 2: `(120, 168)` narrow floor channel (`twin_ma_floor_fsm/v1`, ratio `1.40`, $\kappa=2.0141$)
       - Brick 3: `MA35` vs `(50, 60)` dual mode (`35 与 50/60 成平行轨道` vs `35 自身成 S 弯承接`)
       - Brick 4: `(20, 35)` parallel orbit FSM (this module, ratio `1.75`, $\kappa_{20,35}=1.4581$)

Exact Mathematical Formulation (pure continuous OHLC, zero PnL/stop-loss, zero calendar parameters `D-75`):
  Origin shift `o0 = O - C[0], h0 = H - C[0], l0 = L - C[0], c0 = C - C[0]` and `ATR_14 = SMA_14(TR)`
  guarantee bit-exact affine mirror symmetry (`P' = K - P`) and positive scale invariance (`P' = lambda * P`).
  For orbit pair `(p_f, p_s) = (20, 35)`, $\bar{p} = \sqrt{p_f p_s}$, chord step $h_{fs} = \max(3, \lfloor 0.12\bar{p} \rfloor)$,
  deduction window $w_{\text{ded}} = \max(3, \lfloor 0.15 p_f \rfloor)$, outer-rail residency window
  $L_{\text{orb}} = \max(10, \lfloor 0.40 p_s \rfloor)$, ignition window $L_{\text{ign}} = \max(5, \lfloor 0.25 p_f \rfloor)$,
  and polarity $\sigma \in \{+1, -1\}$:
    1. Exact Brownian-SNR Isomorphic Lever Arm:
       $$\kappa_{fs} = \frac{p_s - p_f}{2\,(p_f p_s)^{1/4}}, \qquad
         G_{fs}^{(\sigma)}(t) = \sigma\frac{\text{SMA}_{p_f}(t) - \text{SMA}_{p_s}(t)}{\text{ATR}_t}, \qquad
         \widetilde{G}_{fs}^{(\sigma)}(t) = \frac{G_{fs}^{(\sigma)}(t)}{\kappa_{fs}}$$
       Under constant drift $C_t = C_0 + \sigma v t$, $\widetilde{G}_{fs}^* \equiv \sqrt{u_f^* u_s^*}$ identically.
    2. Scale-Normalized SMA & Echo-Free EMA Velocities:
       $$u_p^{(\sigma)}(t) = \sigma\sqrt{p}\frac{\text{SMA}_p(t) - \text{SMA}_p(t - h_{fs})}{h_{fs}\cdot\text{ATR}_t}, \qquad
         u_{ep}^{(\sigma)}(t) = \sigma\sqrt{p}\frac{\text{EMA}_p(t) - \text{EMA}_p(t - h_{fs})}{h_{fs}\cdot\text{ATR}_t}$$
    3. Outer-Rail & Inner-Rail One-Sided Residencies:
       $$\eta_s^{(\sigma)}(t) = \text{SMA}_{L_{\text{orb}}}\!\big(\mathbb{I}[\sigma c_0 > \sigma\text{SMA}_{p_s}]\big), \qquad
         \eta_f^{(\sigma)}(t) = \text{SMA}_{L_{\text{ign}}}\!\big(\mathbb{I}[\sigma c_0 > \sigma\text{SMA}_{p_f}]\big)$$
    4. Five Causal Orbit States (`O0..O4`, entry hysteresis `CONFIRM_BARS = 2`):
       - `O0_IDLE (0)`: Not in orbit.
       - `O1_IGNITION_EXPAND (1)`: Fresh separation ($\widetilde{G}_{fs} > 0, \Delta\widetilde{G}_{fs} > 0, u_f > u_s > 0.05, d_{C,f} > 0, \eta_f \ge 0.80$).
       - `O2_PARALLEL_CRUISE (2)`: Steady silk ribbon across three pre-designed formulations (`F1 / F2 / F3`).
       - `O3_POCKET_HOLD (3)`: Mid-trend pullback into `[MA35, MA20]` or brief micro-pinch ($\widetilde{G}_{fs} \ge -0.22$)
         while outer rail `MA35` continues advancing ($u_s > 0.04, u_{es} > 0.04, \eta_s \ge 0.70, d_{C,s} > -0.65$).
       - `O4_DECAY_EXIT_WARN (4)`: Mid-trend exit warning from active `O1..O3` upon either inner-rail roll-over
         (`DECAY_RAIL_BREAK`: $d_{C,f} < -0.10 \land u_f \le 0 \land \Delta\widetilde{G}_{fs} < -0.04$, or $d_{C,s} < -0.25 \land u_f < u_s$)
         or climax over-extension stall (`DECAY_CLIMAX_STALL`: $d_{C,s} \ge 3.40 \land (\sigma(c_0 - o_0) < 0 \lor \Delta d_{C,f} \le -0.70)$).

Plain-Chinese meaning & failure boundary:
  - 在看什么：独立识别 `MA20` 与 `MA35` 是否结成丝滑平行的中前层趋势轨道（含初成轨扩张 `O1`、平行巡航 `O2`、回踩夹角/微粘合不断轨 `O3`、破 `MA20` 拐头或极端超伸失速离场预警 `O4`），并可与底层 `50/60` 窄带、`120/168` 窄带及 `MA35`（成轨 vs 成 S）四层叠加。
  - 什么时候会判错：若行情单边暴涨约 `25~35` 根形成短暂 `20-35` 张口但底层 `50/60` 与 `120/168` 全程反向压制（大级别熊市急反弹 `STK_T6_CONFLICT_COUNTER_FLOOR`），单看 `20-35` 会标出早段 `O1/O2`，必须由四层叠加器剥离为冲突态禁追。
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
    STATE_S2_DECEL_ARC1,
    precompute_s_fsm_context,
    scan_single_ma_s_fsm,
)
from quant_lib.regimes.twin_ma_floor_fsm.v1 import (
    CARRIER_C2_CUSHION_HOLD,
    STATE_S4_LATE_FADE,
    compute_atr14,
    compute_ema_causal,
    compute_sma,
    mount_single_ma_carrier,
    precompute_twin_floor_context,
)

VERSION = "1.0.0-ma2035-orbit-and-4layer-stack"
ATR_PERIOD = 14
CONFIRM_BARS = 2

STATE_O0_IDLE = 0
STATE_O1_IGNITION_EXPAND = 1
STATE_O2_PARALLEL_CRUISE = 2
STATE_O3_POCKET_HOLD = 3
STATE_O4_DECAY_EXIT_WARN = 4

ORBIT_STATE_NAMES: Dict[int, str] = {
    STATE_O0_IDLE: "O0_IDLE",
    STATE_O1_IGNITION_EXPAND: "O1_IGNITION_EXPAND",
    STATE_O2_PARALLEL_CRUISE: "O2_PARALLEL_CRUISE",
    STATE_O3_POCKET_HOLD: "O3_POCKET_HOLD",
    STATE_O4_DECAY_EXIT_WARN: "O4_DECAY_EXIT_WARN",
}

DECAY_NONE = 0
DECAY_RAIL_BREAK = 1
DECAY_CLIMAX_STALL = 2

ORBIT_FORMULATIONS: Tuple[str, ...] = (
    "F1_IsoRibbon_EchoFreeOrbit",
    "F2_LinearParallel_Channel",
    "F3_Coupled35_DualModeOrbit",
)

REL35_NONE = 0
REL35_ORBIT_WITH_5060 = 1
REL35_SCURVE_ON_5060 = 2

REL35_MODE_NAMES: Dict[int, str] = {
    REL35_NONE: "REL35_NONE",
    REL35_ORBIT_WITH_5060: "REL35_ORBIT_WITH_5060",
    REL35_SCURVE_ON_5060: "REL35_SCURVE_ON_5060",
}

STK_T0_NEUTRAL_CHOP = 0
STK_T1_EARLY_2035_ONLY = 1
STK_T2_SINGLE_FLOOR_ORBIT = 2
STK_T3_DUAL_FLOOR_ORBIT = 3
STK_T4_FLOOR_WITHOUT_2035 = 4
STK_T5_DECAY_EXIT_WARN = 5
STK_T6_CONFLICT_COUNTER_FLOOR = 6

STACK_TIER_NAMES: Dict[int, str] = {
    STK_T0_NEUTRAL_CHOP: "T0_NEUTRAL_CHOP",
    STK_T1_EARLY_2035_ONLY: "T1_EARLY_2035_ONLY",
    STK_T2_SINGLE_FLOOR_ORBIT: "T2_SINGLE_FLOOR_ORBIT",
    STK_T3_DUAL_FLOOR_ORBIT: "T3_DUAL_FLOOR_ORBIT",
    STK_T4_FLOOR_WITHOUT_2035: "T4_FLOOR_WITHOUT_2035",
    STK_T5_DECAY_EXIT_WARN: "T5_DECAY_EXIT_WARN",
    STK_T6_CONFLICT_COUNTER_FLOOR: "T6_CONFLICT_COUNTER_FLOOR",
}


@dataclass(frozen=True)
class Orbit2035Params:
    g_iso_cruise_min: float = 0.15
    eta_outer_min: float = 0.85
    u_fast_min: float = 0.22
    u_slow_min: float = 0.18
    climax_dist_s: float = 3.40


def intrinsic_lever_arm(p_f: int, p_s: int) -> float:
    """Exact Brownian-SNR steady-state lever arm kappa_{fs} = (p_s - p_f) / (2 * (p_f * p_s)^(1/4))."""
    if p_f < 3 or p_s <= p_f:
        raise ValueError(f"Expected 3 <= p_f < p_s, got ({p_f}, {p_s})")
    return float(p_s - p_f) / (2.0 * ((float(p_f) * float(p_s)) ** 0.25))


def _shifted_deduction(ded_mean: np.ndarray, period: int, w_ded: int) -> np.ndarray:
    n = len(ded_mean)
    out = np.full(n, np.nan, dtype=np.float64)
    shift = period - w_ded
    if shift <= 0 or shift >= n:
        return out
    out[shift:] = ded_mean[:-shift]
    return out


def _trajectory_linearity_and_crosses(
    ma_f: np.ndarray, ma_s: np.ndarray, start_idx: int, win: int
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    n = len(ma_f)
    ef = np.full(n, np.nan, dtype=np.float64)
    es = np.full(n, np.nan, dtype=np.float64)
    cross_cnt = np.zeros(n, dtype=np.int32)
    if n < start_idx + win:
        return ef, es, cross_cnt
    df1 = np.r_[np.nan, ma_f[1:] - ma_f[:-1]]
    ds1 = np.r_[np.nan, ma_s[1:] - ma_s[:-1]]
    wf = sliding_window_view(df1[start_idx:], win)
    ws = sliding_window_view(ds1[start_idx:], win)
    ef[start_idx + win - 1 :] = np.abs(wf.sum(axis=1)) / np.maximum(np.abs(wf).sum(axis=1), 1e-12)
    es[start_idx + win - 1 :] = np.abs(ws.sum(axis=1)) / np.maximum(np.abs(ws).sum(axis=1), 1e-12)
    raw_diff = ma_f[start_idx:] - ma_s[start_idx:]
    sg = np.where(raw_diff > 0.0, 1, np.where(raw_diff < 0.0, -1, 0))
    wsg = sliding_window_view(sg, win)
    cross_cnt[start_idx + win - 1 :] = np.sum((wsg[:, 1:] * wsg[:, :-1]) < 0, axis=1)
    return ef, es, cross_cnt


def _run_orbit_fsm_loop(
    valid_ok: np.ndarray,
    ign_ent: np.ndarray,
    cru_ent: np.ndarray,
    cru_hld: np.ndarray,
    pkt_hld: np.ndarray,
    pkt_resume: np.ndarray,
    dec_rail: np.ndarray,
    dec_climax: np.ndarray,
    hard_reset: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    n = len(valid_ok)
    state = np.zeros(n, dtype=np.int8)
    decay_kind = np.zeros(n, dtype=np.int8)
    orbit_age = np.zeros(n, dtype=np.int32)
    pocket_touch_cnt = np.zeros(n, dtype=np.int32)

    cur_st = STATE_O0_IDLE
    c_ign = 0
    c_cru = 0
    age = 0
    pkt_cnt = 0

    for t in range(n):
        if not valid_ok[t]:
            cur_st = STATE_O0_IDLE
            c_ign = 0
            c_cru = 0
            age = 0
            pkt_cnt = 0
            continue

        c_ign = (c_ign + 1) if ign_ent[t] else 0
        c_cru = (c_cru + 1) if cru_ent[t] else 0

        if cur_st == STATE_O0_IDLE:
            if c_cru >= CONFIRM_BARS:
                cur_st = STATE_O2_PARALLEL_CRUISE
                age = 1
                pkt_cnt = 0
            elif c_ign >= CONFIRM_BARS:
                cur_st = STATE_O1_IGNITION_EXPAND
                age = 1
                pkt_cnt = 0
        elif cur_st in (STATE_O1_IGNITION_EXPAND, STATE_O2_PARALLEL_CRUISE, STATE_O3_POCKET_HOLD):
            if hard_reset[t]:
                cur_st = STATE_O0_IDLE
                age = 0
                pkt_cnt = 0
            elif dec_rail[t]:
                cur_st = STATE_O4_DECAY_EXIT_WARN
                decay_kind[t] = DECAY_RAIL_BREAK
                age += 1
            elif dec_climax[t]:
                cur_st = STATE_O4_DECAY_EXIT_WARN
                decay_kind[t] = DECAY_CLIMAX_STALL
                age += 1
            elif cur_st == STATE_O3_POCKET_HOLD:
                if pkt_resume[t] and cru_hld[t]:
                    cur_st = STATE_O2_PARALLEL_CRUISE
                    age += 1
                elif pkt_hld[t]:
                    cur_st = STATE_O3_POCKET_HOLD
                    age += 1
                else:
                    cur_st = STATE_O0_IDLE
                    age = 0
                    pkt_cnt = 0
            else:
                # Currently in O1 or O2
                if cru_ent[t] or (cur_st == STATE_O2_PARALLEL_CRUISE and cru_hld[t] and not pkt_hld[t]):
                    cur_st = STATE_O2_PARALLEL_CRUISE
                    age += 1
                elif cru_hld[t] and not pkt_hld[t]:
                    cur_st = STATE_O2_PARALLEL_CRUISE if c_cru >= 1 else STATE_O1_IGNITION_EXPAND
                    age += 1
                elif pkt_hld[t]:
                    cur_st = STATE_O3_POCKET_HOLD
                    age += 1
                    pkt_cnt += 1
                else:
                    cur_st = STATE_O0_IDLE
                    age = 0
                    pkt_cnt = 0
        else:
            # Currently in O4_DECAY_EXIT_WARN
            if hard_reset[t]:
                cur_st = STATE_O0_IDLE
                age = 0
                pkt_cnt = 0
            elif c_cru >= CONFIRM_BARS:
                cur_st = STATE_O2_PARALLEL_CRUISE
                age += 1
            elif dec_rail[t]:
                cur_st = STATE_O4_DECAY_EXIT_WARN
                decay_kind[t] = DECAY_RAIL_BREAK
                age += 1
            elif dec_climax[t]:
                cur_st = STATE_O4_DECAY_EXIT_WARN
                decay_kind[t] = DECAY_CLIMAX_STALL
                age += 1
            elif pkt_hld[t]:
                cur_st = STATE_O3_POCKET_HOLD
                age += 1
            else:
                cur_st = STATE_O0_IDLE
                age = 0
                pkt_cnt = 0

        state[t] = cur_st
        orbit_age[t] = age
        pocket_touch_cnt[t] = pkt_cnt

    return state, decay_kind, orbit_age, pocket_touch_cnt


def precompute_ma2035_orbit_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    pair: Tuple[int, int] = (20, 35),
    params: Orbit2035Params = Orbit2035Params(),
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_sfsm_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    pf, ps = int(pair[0]), int(pair[1])
    if pf < 6 or ps <= pf:
        raise ValueError(f"Expected 6 <= p_f < p_s, got {pair}")

    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    p_bar = math.sqrt(float(pf) * float(ps))
    kappa = intrinsic_lever_arm(pf, ps)
    h_step = max(3, int(math.floor(0.12 * p_bar)))
    w_ded = max(3, int(math.floor(0.15 * float(pf))))
    l_orb = max(10, int(math.floor(0.40 * float(ps))))
    l_ign = max(5, int(math.floor(0.25 * float(pf))))
    start_t = max(ps - 1 + h_step, ps - 1 + l_orb, ATR_PERIOD)

    if n <= start_t + 2:
        empty_f = np.full(n, np.nan, dtype=np.float64)
        empty_b = np.zeros(n, dtype=bool)
        empty_i8 = np.zeros(n, dtype=np.int8)
        empty_i32 = np.zeros(n, dtype=np.int32)
        by_form: Dict[str, Any] = {
            fm: {
                sgn: {
                    "state": empty_i8.copy(),
                    "active": empty_b.copy(),
                    "is_cruise": empty_b.copy(),
                    "is_pocket": empty_b.copy(),
                    "is_decay_warn": empty_b.copy(),
                    "decay_kind": empty_i8.copy(),
                    "decay_pulse": empty_b.copy(),
                    "orbit_age": empty_i32.copy(),
                    "pocket_touch_cnt": empty_i32.copy(),
                }
                for sgn in (1, -1)
            }
            for fm in ORBIT_FORMULATIONS
        }
        return {
            "version": VERSION,
            "n": int(n),
            "pair": (pf, ps),
            "kappa": kappa,
            "h_step": h_step,
            "w_ded": w_ded,
            "l_orb": l_orb,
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
            "ma_f_rel": empty_f,
            "ma_s_rel": empty_f,
            "g_raw_pos": empty_f,
            "g_iso_pos": empty_f,
            "dg_iso_pos": empty_f,
            "uf_pos": empty_f,
            "us_pos": empty_f,
            "uef_pos": empty_f,
            "ues_pos": empty_f,
            "zhf_pos": empty_f,
            "zhs_pos": empty_f,
            "er_f": empty_f,
            "er_s": empty_f,
            "cross_cnt": empty_i32,
            "formulations": by_form,
            "prim_ctx": shared_prim_ctx,
            "sfsm_ctx": shared_sfsm_ctx,
        }

    p0 = float(c_arr[0])
    o_rel = o_arr - p0
    h_rel = h_arr - p0
    l_rel = l_arr - p0
    c_rel = c_arr - p0

    atr14 = compute_atr14(h_rel, l_rel, c_rel, period=ATR_PERIOD)
    ma_f = compute_sma(c_rel, pf)
    ma_s = compute_sma(c_rel, ps)
    ema_f = compute_ema_causal(c_rel, pf)
    ema_s = compute_ema_causal(c_rel, ps)

    ded_mean = compute_sma(c_rel, w_ded)
    ded_f = _shifted_deduction(ded_mean, pf, w_ded)
    ded_s = _shifted_deduction(ded_mean, ps, w_ded)

    ma_f_lag = np.r_[np.full(h_step, np.nan), ma_f[:-h_step]]
    ma_s_lag = np.r_[np.full(h_step, np.nan), ma_s[:-h_step]]
    ema_f_lag = np.r_[np.full(h_step, np.nan), ema_f[:-h_step]]
    ema_s_lag = np.r_[np.full(h_step, np.nan), ema_s[:-h_step]]

    idx_ok = np.arange(n) >= start_t
    valid_bar = (
        idx_ok
        & np.isfinite(atr14)
        & (atr14 > 0.0)
        & np.isfinite(ma_f)
        & np.isfinite(ma_s)
        & np.isfinite(ma_f_lag)
        & np.isfinite(ma_s_lag)
        & np.isfinite(ema_f)
        & np.isfinite(ema_s)
        & np.isfinite(ema_f_lag)
        & np.isfinite(ema_s_lag)
        & np.isfinite(ded_f)
        & np.isfinite(ded_s)
    )

    atr_safe = np.where(valid_bar, atr14, np.nan)
    spf, sps = math.sqrt(float(pf)), math.sqrt(float(ps))
    with np.errstate(divide="ignore", invalid="ignore"):
        g_raw_pos = (ma_f - ma_s) / atr_safe
        g_iso_pos = g_raw_pos / kappa
        g_iso_lag = np.r_[
            np.full(h_step, np.nan),
            ((ma_f - ma_s) / np.where(atr14 > 0.0, atr14, np.nan) / kappa)[:-h_step],
        ]
        dg_iso_pos = np.where(valid_bar & np.isfinite(g_iso_lag), g_iso_pos - g_iso_lag, np.nan)

        uf_pos = spf * (ma_f - ma_f_lag) / (float(h_step) * atr_safe)
        us_pos = sps * (ma_s - ma_s_lag) / (float(h_step) * atr_safe)
        uef_pos = spf * (ema_f - ema_f_lag) / (float(h_step) * atr_safe)
        ues_pos = sps * (ema_s - ema_s_lag) / (float(h_step) * atr_safe)

        zhf_pos = (c_rel - ded_f) / (spf * atr_safe)
        zhs_pos = (c_rel - ded_s) / (sps * atr_safe)

    er_f, er_s, cross_cnt = _trajectory_linearity_and_crosses(ma_f, ma_s, ps, l_orb)

    # Structural carrier context on p_s (MA35) for F3_Coupled35_DualModeOrbit
    if shared_prim_ctx is None:
        prim_ctx = precompute_ma_primitives_context(o_arr, h_arr, l_arr, c_arr, periods=(pf, ps))
    else:
        prim_ctx = shared_prim_ctx
        ensure_period(prim_ctx, pf)
        ensure_period(prim_ctx, ps)
    line_s = scan_ma_line(prim_ctx, ps)
    arc_s = scan_ma_arc(prim_ctx, ps)

    if shared_sfsm_ctx is None:
        sfsm_ctx = precompute_s_fsm_context(o_arr, h_arr, l_arr, c_arr, periods=(ps,))
    else:
        sfsm_ctx = shared_sfsm_ctx
        if ps not in sfsm_ctx.get("periods", ()):
            sfsm_ctx = precompute_s_fsm_context(o_arr, h_arr, l_arr, c_arr, periods=(ps,))
    s_fsm_s = scan_single_ma_s_fsm(sfsm_ctx, ps)

    valid_full = valid_bar & np.isfinite(dg_iso_pos) & np.isfinite(er_f) & np.isfinite(er_s)

    by_form = {fm: {} for fm in ORBIT_FORMULATIONS}
    for sgn in (1, -1):
        sf = float(sgn)
        uf = sf * uf_pos
        us = sf * us_pos
        uef = sf * uef_pos
        ues = sf * ues_pos
        gi = sf * g_iso_pos
        dgi = sf * dg_iso_pos
        zhf = sf * zhf_pos
        zhs = sf * zhs_pos

        s_c = sf * c_rel
        s_o = sf * o_rel
        s_mf = sf * ma_f
        s_ms = sf * ma_s
        s_ext = l_rel if sgn == 1 else (-h_rel)

        with np.errstate(divide="ignore", invalid="ignore"):
            dc_f = (s_c - s_mf) / atr_safe
            dc_s = (s_c - s_ms) / atr_safe
            dprobe_f = (s_ext - s_mf) / atr_safe
            dc_f_lag1 = np.r_[np.nan, dc_f[:-1]]
            ddc_f1 = dc_f - dc_f_lag1
            vel_ratio = uf / np.maximum(us, 0.15)

        eta_s = compute_sma((s_c > s_ms).astype(np.float64), l_orb)
        eta_f = compute_sma((s_c > s_mf).astype(np.float64), l_ign)
        v_ok = valid_full & np.isfinite(eta_s) & np.isfinite(eta_f)

        # Shared ignition, pocket-hold, decay-warning & hard-reset mechanics
        ign_ent = (
            v_ok
            & (gi > 0.0)
            & (dgi > 0.02)
            & (uf > us)
            & (us > 0.05)
            & (uef >= 0.15)
            & (dc_f > 0.0)
            & (eta_f >= 0.80)
            & (eta_s >= 0.65)
        )
        pkt_hld = (
            v_ok
            & (gi >= -0.22)
            & (us > 0.04)
            & (ues > 0.04)
            & (eta_s >= 0.70)
            & (dc_s > -0.65)
            & ((dprobe_f <= 0.10) | (uf <= 0.18) | (gi < params.g_iso_cruise_min))
        )
        pkt_resume = v_ok & (dc_f > 0.15) & (uf > 0.15) & (gi > 0.08)

        dec_rail = v_ok & (
            ((dc_f < -0.10) & (uf <= 0.0) & (dgi < -0.04))
            | ((dc_s < -0.25) & (uf < us))
        )
        dec_climax = v_ok & (dc_s >= params.climax_dist_s) & ((s_c < s_o) | (ddc_f1 <= -0.70))
        hard_reset = (~v_ok) | (gi < -0.22) | (us <= -0.05) | (dc_s <= -0.85) | (eta_s < 0.55)

        # Structural validity of MA_s (MA35) for F3
        if sgn == 1:
            s35_struct = (
                line_s["line_up"]
                | arc_s["arc_to_line_up"]
                | arc_s["rev_arc_up"]
                | (s_fsm_s[1]["state"] >= STATE_S2_DECEL_ARC1)
            )
        else:
            s35_struct = (
                line_s["line_dn"]
                | arc_s["arc_to_line_dn"]
                | arc_s["rev_arc_dn"]
                | (s_fsm_s[-1]["state"] >= STATE_S2_DECEL_ARC1)
            )

        # F1: Isomorphic Lever Ribbon + Echo-Free Dual Drift + Outer-Rail Residency
        f1_cru_ent = (
            v_ok
            & (gi >= params.g_iso_cruise_min)
            & (eta_s >= params.eta_outer_min)
            & (uf >= params.u_fast_min)
            & (us >= params.u_slow_min)
            & (uef >= 0.18)
            & (ues >= 0.12)
            & (dc_s > 0.0)
        )
        f1_cru_hld = (
            v_ok
            & (gi > 0.05)
            & (eta_s >= 0.78)
            & (uf > 0.03)
            & (us > 0.05)
            & (ues > 0.05)
            & (dc_s > -0.15)
        )

        # F2: Trajectory Linearity + Zero Braid + Parallel Velocity Ratio + Flat-Price Deduction
        f2_cru_ent = (
            v_ok
            & (gi >= params.g_iso_cruise_min)
            & (eta_s >= params.eta_outer_min)
            & (er_f >= 0.78)
            & (er_s >= 0.78)
            & (cross_cnt == 0)
            & (uf >= 0.18)
            & (us >= 0.15)
            & (vel_ratio >= 0.25)
            & (vel_ratio <= 2.50)
            & (zhf > -0.10)
            & (zhs > 0.0)
            & (dc_s > 0.0)
        )
        f2_cru_hld = (
            v_ok
            & (gi > 0.05)
            & (eta_s >= 0.78)
            & (er_s >= 0.70)
            & (cross_cnt <= 1)
            & (uf > 0.0)
            & (us > 0.05)
            & (dc_s > -0.15)
        )

        # F3: Coupled MA35 Dual-Mode (Line/Arc Orbit OR Single-MA S-Curve Relay) + F1 Ribbon
        f3_cru_ent = f1_cru_ent & s35_struct
        f3_cru_hld = f1_cru_hld & (s35_struct | (er_s >= 0.78))
        f3_ign_ent = ign_ent & s35_struct

        spec_map = {
            "F1_IsoRibbon_EchoFreeOrbit": (ign_ent, f1_cru_ent, f1_cru_hld),
            "F2_LinearParallel_Channel": (ign_ent & (cross_cnt <= 1), f2_cru_ent, f2_cru_hld),
            "F3_Coupled35_DualModeOrbit": (f3_ign_ent, f3_cru_ent, f3_cru_hld),
        }
        for fm_name, (i_ent, c_ent, c_hld) in spec_map.items():
            st_arr, dk_arr, age_arr, pcnt_arr = _run_orbit_fsm_loop(
                v_ok, i_ent, c_ent, c_hld, pkt_hld, pkt_resume, dec_rail, dec_climax, hard_reset
            )
            act_arr = (st_arr == STATE_O1_IGNITION_EXPAND) | (st_arr == STATE_O2_PARALLEL_CRUISE) | (
                st_arr == STATE_O3_POCKET_HOLD
            )
            dec_arr = st_arr == STATE_O4_DECAY_EXIT_WARN
            prev_dec = np.r_[False, dec_arr[:-1]]
            by_form[fm_name][sgn] = {
                "state": st_arr,
                "active": act_arr,
                "is_cruise": st_arr == STATE_O2_PARALLEL_CRUISE,
                "is_pocket": st_arr == STATE_O3_POCKET_HOLD,
                "is_decay_warn": dec_arr,
                "decay_kind": dk_arr,
                "decay_pulse": dec_arr & (~prev_dec),
                "orbit_age": age_arr,
                "pocket_touch_cnt": pcnt_arr,
            }

    return {
        "version": VERSION,
        "n": int(n),
        "pair": (pf, ps),
        "kappa": kappa,
        "h_step": h_step,
        "w_ded": w_ded,
        "l_orb": l_orb,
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
        "ma_f_rel": ma_f,
        "ma_s_rel": ma_s,
        "g_raw_pos": g_raw_pos,
        "g_iso_pos": g_iso_pos,
        "dg_iso_pos": dg_iso_pos,
        "uf_pos": uf_pos,
        "us_pos": us_pos,
        "uef_pos": uef_pos,
        "ues_pos": ues_pos,
        "zhf_pos": zhf_pos,
        "zhs_pos": zhs_pos,
        "er_f": er_f,
        "er_s": er_s,
        "cross_cnt": cross_cnt,
        "formulations": by_form,
        "prim_ctx": prim_ctx,
        "sfsm_ctx": sfsm_ctx,
    }


def scan_ma2035_orbit_for_side(
    ctx: Dict[str, Any], side: int, *, formulation: str = "F1_IsoRibbon_EchoFreeOrbit"
) -> Dict[str, np.ndarray]:
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side}")
    if formulation not in ORBIT_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")
    return ctx["formulations"][formulation][side]


def evaluate_bar_ma2035_orbit(
    ctx: Dict[str, Any], t: int, side: int, *, formulation: str = "F1_IsoRibbon_EchoFreeOrbit"
) -> Dict[str, Any]:
    res = scan_ma2035_orbit_for_side(ctx, side, formulation=formulation)
    st = int(res["state"][t])
    sf = float(side)
    return {
        "state": st,
        "state_name": ORBIT_STATE_NAMES[st],
        "active": bool(res["active"][t]),
        "is_cruise": bool(res["is_cruise"][t]),
        "is_pocket": bool(res["is_pocket"][t]),
        "is_decay_warn": bool(res["is_decay_warn"][t]),
        "decay_kind": int(res["decay_kind"][t]),
        "orbit_age": int(res["orbit_age"][t]),
        "g_iso": float(sf * ctx["g_iso_pos"][t]) if np.isfinite(ctx["g_iso_pos"][t]) else 0.0,
        "uf": float(sf * ctx["uf_pos"][t]) if np.isfinite(ctx["uf_pos"][t]) else 0.0,
        "us": float(sf * ctx["us_pos"][t]) if np.isfinite(ctx["us_pos"][t]) else 0.0,
    }


def precompute_four_layer_stack_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    orbit_params: Orbit2035Params = Orbit2035Params(),
) -> Dict[str, Any]:
    """Precompute ZPJ's 4-layer composable trend regime stack:
      1) `(50, 60)` narrow floor (`twin_ma_floor_fsm/v1`)
      2) `(120, 168)` narrow floor (`twin_ma_floor_fsm/v1`)
      3) `MA35` vs `(50, 60)` dual mode (`REL35_ORBIT_WITH_5060` vs `REL35_SCURVE_ON_5060`)
      4) `(20, 35)` parallel orbit (`ma2035_orbit_v1`)
    """
    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    prim_ctx = precompute_ma_primitives_context(
        o_arr, h_arr, l_arr, c_arr, periods=(5, 10, 20, 35, 50, 60, 120, 168)
    )
    sfsm_ctx = precompute_s_fsm_context(
        o_arr, h_arr, l_arr, c_arr, periods=(5, 10, 20, 35, 60)
    )

    orb2035_ctx = precompute_ma2035_orbit_context(
        o_arr,
        h_arr,
        l_arr,
        c_arr,
        pair=(20, 35),
        params=orbit_params,
        shared_prim_ctx=prim_ctx,
        shared_sfsm_ctx=sfsm_ctx,
    )
    fl5060_ctx = precompute_twin_floor_context(
        o_arr, h_arr, l_arr, c_arr, pair=(50, 60), shared_prim_ctx=prim_ctx
    )
    fl120168_ctx = precompute_twin_floor_context(
        o_arr, h_arr, l_arr, c_arr, pair=(120, 168), shared_prim_ctx=prim_ctx
    )

    # Compute MA35 vs (50, 60) normalized gap & dual-mode indicator (Orbit vs S-Curve)
    kappa_35_50 = intrinsic_lever_arm(35, 50)
    atr14 = orb2035_ctx["atr14"]
    ma35 = orb2035_ctx["ma_s_rel"]
    ma50 = fl5060_ctx["ma_a_rel"]
    with np.errstate(divide="ignore", invalid="ignore"):
        g3550_iso_pos = ((ma35 - ma50) / np.where(atr14 > 0.0, atr14, np.nan)) / kappa_35_50
    er35 = orb2035_ctx["er_s"]
    u35_pos = orb2035_ctx["us_pos"]
    s35_scan = scan_single_ma_s_fsm(sfsm_ctx, 35)

    floor_form_pair_map = {
        "F1_IsoRibbon_EchoFreeOrbit": "F1_IsoLever_EchoFreeFloor",
        "F2_LinearParallel_Channel": "F2_SlenderTube_ZeroBraid",
        "F3_Coupled35_DualModeOrbit": "F1_IsoLever_EchoFreeFloor",
    }

    stack_by_form: Dict[str, Dict[int, Dict[str, np.ndarray]]] = {}
    for orb_fm in ORBIT_FORMULATIONS:
        fl_fm = floor_form_pair_map[orb_fm]
        mnt35_5060 = mount_single_ma_carrier(fl5060_ctx, carrier_p=35, formulation=fl_fm)
        stack_by_form[orb_fm] = {}

        for sgn in (1, -1):
            sf = float(sgn)
            orb_d = orb2035_ctx["formulations"][orb_fm][sgn]
            f50_s = fl5060_ctx["formulations"][fl_fm][sgn]
            f50_o = fl5060_ctx["formulations"][fl_fm][-sgn]
            f120_s = fl120168_ctx["formulations"][fl_fm][sgn]
            f120_o = fl120168_ctx["formulations"][fl_fm][-sgn]
            m35_s = mnt35_5060[sgn]

            act_2035 = orb_d["active"]
            dec_2035 = orb_d["is_decay_warn"]
            act_5060 = f50_s["active"]
            fade_5060 = f50_s["state"] == STATE_S4_LATE_FADE
            act_120168 = f120_s["active"]
            opp_narrow = f50_o["active"] | f120_o["active"]

            # Brick 3: MA35 vs 50/60 Dual Mode (Orbit vs S-Curve)
            g3550_iso = sf * g3550_iso_pos
            u35 = sf * u35_pos
            is_35_orbit = (
                act_5060
                & np.isfinite(g3550_iso)
                & (g3550_iso >= 0.15)
                & (u35 > 0.12)
                & np.isfinite(er35)
                & (er35 >= 0.75)
            )
            is_35_scurve = (
                act_5060
                & (~is_35_orbit)
                & (
                    (s35_scan[sgn]["state"] >= STATE_S2_DECEL_ARC1)
                    | (m35_s["carrier_state"] == CARRIER_C2_CUSHION_HOLD)
                )
            )
            rel35_mode = np.zeros(n, dtype=np.int8)
            rel35_mode[is_35_scurve] = REL35_SCURVE_ON_5060
            rel35_mode[is_35_orbit] = REL35_ORBIT_WITH_5060
            has_35_link = rel35_mode > 0

            # Compose 4-layer stack tier
            tier = np.zeros(n, dtype=np.int8)

            # T4: Floor active without 20-35 orbit (and no opposite floor)
            m_t4 = (~opp_narrow) & (~act_2035) & (~dec_2035) & (act_5060 | act_120168)
            tier[m_t4] = STK_T4_FLOOR_WITHOUT_2035

            # T1: Early 20-35 orbit lead before 50/60 activates (no opposite floor)
            m_t1 = (~opp_narrow) & act_2035 & (~act_5060)
            tier[m_t1] = STK_T1_EARLY_2035_ONLY

            # T2: Single Floor Stack (20-35 orbit + 50/60 narrow floor + 35 link, 120/168 not active)
            m_t2 = (~opp_narrow) & act_2035 & act_5060 & has_35_link & (~act_120168)
            # If 20-35 & 50/60 both active without 35 link (rare transition bar), treat as T1
            m_t1_bridge = (~opp_narrow) & act_2035 & act_5060 & (~has_35_link)
            tier[m_t1_bridge] = STK_T1_EARLY_2035_ONLY
            tier[m_t2] = STK_T2_SINGLE_FLOOR_ORBIT

            # T3: Dual Floor Grand Trend (20-35 orbit + 50/60 narrow floor + 120/168 narrow floor + 35 link)
            m_t3 = (~opp_narrow) & act_2035 & act_5060 & has_35_link & act_120168
            tier[m_t3] = STK_T3_DUAL_FLOOR_ORBIT

            # T5: Decay / Exit Warning (20-35 O4 decay OR 50/60 S4 late-fade while no opposite floor)
            m_t5 = (~opp_narrow) & (dec_2035 | (fade_5060 & (act_2035 | dec_2035)))
            tier[m_t5] = STK_T5_DECAY_EXIT_WARN

            # T6: Conflict against opposite narrow floor (50/60 or 120/168)
            tier[opp_narrow] = STK_T6_CONFLICT_COUNTER_FLOOR

            is_stacked = (tier == STK_T2_SINGLE_FLOOR_ORBIT) | (tier == STK_T3_DUAL_FLOOR_ORBIT)
            exit_warn = dec_2035 & (act_5060 | act_120168 | fade_5060)
            prev_ew = np.r_[False, exit_warn[:-1]]

            stack_by_form[orb_fm][sgn] = {
                "stack_tier": tier,
                "is_stacked_trend": is_stacked,
                "is_any_orbit_trend": is_stacked | (tier == STK_T1_EARLY_2035_ONLY),
                "rel35_mode": rel35_mode,
                "act_2035": act_2035,
                "dec_2035": dec_2035,
                "act_5060": act_5060,
                "act_120168": act_120168,
                "opp_narrow_floor": opp_narrow,
                "exit_warn": exit_warn,
                "exit_warn_pulse": exit_warn & (~prev_ew),
            }

    return {
        "version": VERSION,
        "n": int(n),
        "orb2035_ctx": orb2035_ctx,
        "fl5060_ctx": fl5060_ctx,
        "fl120168_ctx": fl120168_ctx,
        "prim_ctx": prim_ctx,
        "sfsm_ctx": sfsm_ctx,
        "stack_by_form": stack_by_form,
    }


def scan_four_layer_stack_for_side(
    stack_ctx: Dict[str, Any], side: int, *, formulation: str = "F1_IsoRibbon_EchoFreeOrbit"
) -> Dict[str, np.ndarray]:
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side}")
    if formulation not in ORBIT_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")
    return stack_ctx["stack_by_form"][formulation][side]


def evaluate_bar_four_layer_stack(
    stack_ctx: Dict[str, Any], t: int, side: int, *, formulation: str = "F1_IsoRibbon_EchoFreeOrbit"
) -> Dict[str, Any]:
    d = scan_four_layer_stack_for_side(stack_ctx, side, formulation=formulation)
    tr = int(d["stack_tier"][t])
    rm = int(d["rel35_mode"][t])
    return {
        "stack_tier": tr,
        "stack_tier_name": STACK_TIER_NAMES[tr],
        "is_stacked_trend": bool(d["is_stacked_trend"][t]),
        "rel35_mode": rm,
        "rel35_mode_name": REL35_MODE_NAMES[rm],
        "act_2035": bool(d["act_2035"][t]),
        "dec_2035": bool(d["dec_2035"][t]),
        "act_5060": bool(d["act_5060"][t]),
        "act_120168": bool(d["act_120168"][t]),
        "opp_narrow_floor": bool(d["opp_narrow_floor"][t]),
        "exit_warn_pulse": bool(d["exit_warn_pulse"][t]),
    }


def make_regime_gate(
    *,
    mode: str = "stacked_t2_t3",
    formulation: str = "F1_IsoRibbon_EchoFreeOrbit",
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    """Return a thin `REGIME_FN(bars, bar_index, side) -> bool` adapter for `quant_lib/strategies/`."""
    cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        n = len(bars)
        if bar_index < 0 or bar_index >= n or side not in (1, -1):
            return False
        key = (id(bars), n, float(bars[-1]["close"]))
        sctx = cache.get(key)
        if sctx is None:
            cache.clear()
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            sctx = precompute_four_layer_stack_context(o, h, l, c)
            cache[key] = sctx
        d = sctx["stack_by_form"][formulation][side]
        if mode == "orbit_2035_only":
            return bool(d["act_2035"][bar_index])
        if mode == "dual_floor_t3":
            return int(d["stack_tier"][bar_index]) == STK_T3_DUAL_FLOOR_ORBIT
        if mode == "no_counter_floor":
            return not bool(d["opp_narrow_floor"][bar_index])
        return bool(d["is_stacked_trend"][bar_index])

    return _gate


REGIME_FN = make_regime_gate()
