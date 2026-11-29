r"""Pure Continuous-OHLC `MA10-20-35` Intact-Orbit + `MA3` Turn / `MA5` Stall Multi-MA Pierce
State Machine (`orbit102035_ma3_pierce_v1.py` · `D-74 / D-75 / D-76 / D-77 / D-78 / D-80`).

Physical Phenomenon Modeled (ZPJ `KQ.i@DCE.p 1d 2026-11-16 ~ 2026-11-17` Archetype):
  In an established medium-term trend where the `MA10 - MA20 - MA35` parallel corridor remains
  completely unbroken during a multi-bar counter-trend bounce:
    1. The bounce pulls fast `MA3` across `MA5` ($g_{3,5} < 0$) and drags `SMA5` counter-trend;
    2. Because `SMA5` compares $C_j$ against the prior impulse extreme $C_{j-5}$ (`5`-bar window
       deduction lag), waiting for raw $\sigma \Delta \text{SMA}_5[j] > 0$ (`midtrend_fast_s_v1` /
       `in_trend_s_fsm`) delays recognition by `1~2` bars (`DCE.p 1d 11-18` instead of `11-17`,
       inflating stop width `+62.3%` and halving R-multiple);
    3. Meanwhile, at the true resumption bar $j$ (`2026-11-17`), a single clean directional candle
       pierces across multiple fast moving averages (`MA3, MA5, MA10`), immediately flips `MA3`
       back with the trend ($u_3[j] > 0$), stalls `SMA5`'s counter-bounce ($\Delta u_5[j] > 0$),
       and turns memoryless `EMA5` positive ($u_{\text{ema5}}[j] > 0$).

Hard Constitutional Locks (`AGENTS.md` & `D-75 / D-78 / D-80`):
  - Pure `regimes/` state machine: ZERO stop-loss, ZERO exit, ZERO account simulation, ZERO
    `entries/` or `exits/` imports, ZERO `MA100/175/300` (`big_ma_background`), ZERO calendar or
    wall-clock gap parameters (`D-75`).
  - Origin-shifted $p_0 = C_0$ coordinates: bit-exact affine mirror symmetry ($P' = K - P$) and
    positive scale invariance ($P' = \alpha P,\; \alpha > 0$), strictly causal ($t \le j$).

5-State Causal Lifecycle (`OMP0..OMP4` per polarity $\sigma \in \{+1, -1\}$):
  - `OMP0_IDLE` (`0`): `MA10-20-35` parallel orbit not active.
  - `OMP1_ORBIT_CRUISE` (`1`): `MA10-20-35` parallel orbit active and `MA3` aligned ($g_{3,5} \ge 0$).
  - `OMP2_COUNTER_PULLBACK` (`2`): `MA10-20-35` parallel orbit remains unbroken while pullback
    lifts `MA3` counter to `MA5` ($g_{3,5} < 0$ or $u_3 \le 0$) without closing past `MA35`.
  - `OMP3_PIERCE_RESUME_CONFIRM` (`3`): Multi-MA piercing Good-K turns `MA3` back with trend and
    stalls/turns `MA5` inside the unbroken `MA10-20-35` corridor.
  - `OMP4_ORBIT_DAMAGED` (`4`): Pullback closes beyond outer `MA35` rail or breaks `MA20/35` slope.

Three Competing Zero-Patch Formulations (`OMP_FORMULATIONS`):
  1. `F1_BodyPierce2_RawSMA5Stall` (几何实体穿双线 + 原始 `SMA5` 二阶减速律)
  2. `F2_NonCollapseOrbit_EMA5Turn` (无退窗 `EMA5` 零滞后真拐头 + `10-20-35` 走廊不塌缩守恒律)
  3. `F3_TripleMA_FullSweep_Strict` (极严 `{MA3, MA5, MA10}` 三线全扫穿 + 外轨零缩口锁)

Four Single-Component Ablations (`OMP_ABLATIONS`, anchored on `F2`):
  - `Abl_NoOrbit3B`: Remove 3-bar unbroken & non-collapsing `10-20-35` orbit requirement.
  - `Abl_NoCounterPB`: Remove prior `MA3` counter-pullback ($g_{3,5} < -0.02$) requirement.
  - `Abl_NoMA5Stall`: Remove `EMA5` turn & `SMA5` deceleration requirement.
  - `Abl_NoMultiPierce`: Remove multi-MA body/range piercing requirement.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

VERSION = "1.0.0-orbit102035-ma3-pierce"

OMP0_IDLE = 0
OMP1_ORBIT_CRUISE = 1
OMP2_COUNTER_PULLBACK = 2
OMP3_PIERCE_RESUME_CONFIRM = 3
OMP4_ORBIT_DAMAGED = 4

OMP_STATE_NAMES: Dict[int, str] = {
    OMP0_IDLE: "OMP0_IDLE",
    OMP1_ORBIT_CRUISE: "OMP1_ORBIT_CRUISE",
    OMP2_COUNTER_PULLBACK: "OMP2_COUNTER_PULLBACK",
    OMP3_PIERCE_RESUME_CONFIRM: "OMP3_PIERCE_RESUME_CONFIRM",
    OMP4_ORBIT_DAMAGED: "OMP4_ORBIT_DAMAGED",
}

F1_BODY_PIERCE2_SMA5_STALL = "F1_BodyPierce2_RawSMA5Stall"
F2_NONCOLLAPSE_EMA5_TURN = "F2_NonCollapseOrbit_EMA5Turn"
F3_TRIPLE_SWEEP_STRICT = "F3_TripleMA_FullSweep_Strict"

OMP_FORMULATIONS: Tuple[str, ...] = (
    F1_BODY_PIERCE2_SMA5_STALL,
    F2_NONCOLLAPSE_EMA5_TURN,
    F3_TRIPLE_SWEEP_STRICT,
)

ABL_NO_ORBIT_3B = "Abl_NoOrbit3B"
ABL_NO_COUNTER_PB = "Abl_NoCounterPB"
ABL_NO_MA5_STALL = "Abl_NoMA5Stall"
ABL_NO_MULTI_PIERCE = "Abl_NoMultiPierce"

OMP_ABLATIONS: Tuple[str, ...] = (
    ABL_NO_ORBIT_3B,
    ABL_NO_COUNTER_PB,
    ABL_NO_MA5_STALL,
    ABL_NO_MULTI_PIERCE,
)

ALL_OMP_MODES: Tuple[str, ...] = OMP_FORMULATIONS + OMP_ABLATIONS


def _compute_sma(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= period:
        out[period - 1 :] = np.mean(sliding_window_view(arr, period), axis=-1)
    return out


def _compute_ema_causal(arr: np.ndarray, period: int) -> np.ndarray:
    """Strictly causal recursive EMA initialized at origin-shifted `arr[0]` (`0.0` when `p0=C_0`)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n == 0:
        return out
    alpha = 2.0 / float(period + 1)
    one_m = 1.0 - alpha
    cur = float(arr[0])
    out[0] = cur
    for i in range(1, n):
        cur = alpha * float(arr[i]) + one_m * cur
        out[i] = cur
    return out


def _compute_atr14(h0: np.ndarray, l0: np.ndarray, c0: np.ndarray) -> np.ndarray:
    n = len(c0)
    tr = np.zeros(n, dtype=np.float64)
    if n == 0:
        return tr
    tr[0] = float(h0[0] - l0[0])
    if n > 1:
        pc = c0[:-1]
        tr[1:] = np.maximum(h0[1:] - l0[1:], np.maximum(np.abs(h0[1:] - pc), np.abs(l0[1:] - pc)))
    return _compute_sma(tr, 14)


def _roll_min(arr: np.ndarray, w: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= w:
        out[w - 1 :] = np.min(sliding_window_view(arr, w), axis=-1)
    return out


def _roll_max(arr: np.ndarray, w: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= w:
        out[w - 1 :] = np.max(sliding_window_view(arr, w), axis=-1)
    return out


def precompute_orbit102035_ma3_pierce_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    include_ablations: bool = True,
) -> Dict[str, Any]:
    """Precompute causal `OMP0..OMP4` state arrays for `F1..F3` (and optional ablations) on both sides."""
    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    modes = ALL_OMP_MODES if include_ablations else OMP_FORMULATIONS
    if n < 40:
        z_i8 = np.zeros(n, dtype=np.int8)
        z_b = np.zeros(n, dtype=bool)
        z_f = np.full(n, np.nan, dtype=np.float64)
        empty_sd = {
            "state": z_i8.copy(),
            "is_orbit_intact": z_b.copy(),
            "is_counter_pullback": z_b.copy(),
            "is_pierce_confirm": z_b.copy(),
            "body_cross_cnt": z_i8.copy(),
            "u3": z_f.copy(),
            "u5": z_f.copy(),
            "u_ema5": z_f.copy(),
            "g10_20": z_f.copy(),
            "g20_35": z_f.copy(),
        }
        return {
            "version": VERSION,
            "n": n,
            "atr14": z_f,
            "by_mode": {m: {1: dict(empty_sd), -1: dict(empty_sd)} for m in modes},
        }

    p0 = float(c_arr[0])
    o0 = o_arr - p0
    h0 = h_arr - p0
    l0 = l_arr - p0
    c0 = c_arr - p0

    atr14 = _compute_atr14(h0, l0, c0)
    m3 = _compute_sma(c0, 3)
    m5 = _compute_sma(c0, 5)
    ema5 = _compute_ema_causal(c0, 5)
    m10 = _compute_sma(c0, 10)
    m20 = _compute_sma(c0, 20)
    m35 = _compute_sma(c0, 35)

    dm3 = np.r_[np.nan, np.diff(m3)]
    dm5 = np.r_[np.nan, np.diff(m5)]
    dema5 = np.r_[np.nan, np.diff(ema5)]
    dm10 = np.r_[np.nan, np.diff(m10)]
    dm20 = np.r_[np.nan, np.diff(m20)]
    dm35 = np.r_[np.nan, np.diff(m35)]

    valid = (
        np.isfinite(atr14)
        & (atr14 > 0.0)
        & np.isfinite(m35)
        & np.isfinite(dm35)
        & np.isfinite(dm20)
        & np.isfinite(dm10)
        & np.isfinite(dm5)
        & np.isfinite(dm3)
    )
    atr_s = np.where(valid, atr14, np.nan)
    eps_p = np.where(valid, 1e-11 * atr14, 0.0)
    _eps = 1e-11
    rng = np.maximum(h0 - l0, 1e-12)
    b_lo = np.minimum(o0, c0) - eps_p
    b_hi = np.maximum(o0, c0) + eps_p
    l0_e = l0 - eps_p
    h0_e = h0 + eps_p

    body_cross_4 = (
        ((m3 >= b_lo) & (m3 <= b_hi)).astype(np.int8)
        + ((m5 >= b_lo) & (m5 <= b_hi)).astype(np.int8)
        + ((m10 >= b_lo) & (m10 <= b_hi)).astype(np.int8)
        + ((m20 >= b_lo) & (m20 <= b_hi)).astype(np.int8)
    )
    body_cross_3510 = (
        ((m3 >= b_lo) & (m3 <= b_hi)).astype(np.int8)
        + ((m5 >= b_lo) & (m5 <= b_hi)).astype(np.int8)
        + ((m10 >= b_lo) & (m10 <= b_hi)).astype(np.int8)
    )
    hl_cross_3510 = ((m3 >= l0_e) & (m3 <= h0_e)) & ((m5 >= l0_e) & (m5 <= h0_e)) & ((m10 >= l0_e) & (m10 <= h0_e))

    by_mode: Dict[str, Dict[int, Dict[str, np.ndarray]]] = {m: {} for m in modes}

    for sgn in (1, -1):
        sf = float(sgn)
        u3 = sf * dm3 / atr_s
        u5 = sf * dm5 / atr_s
        u_ema5 = sf * dema5 / atr_s
        u10 = sf * dm10 / atr_s
        u20 = sf * dm20 / atr_s
        u35 = sf * dm35 / atr_s

        g3_5 = sf * (m3 - m5) / atr_s
        g5_10 = sf * (m5 - m10) / atr_s
        g10_20 = sf * (m10 - m20) / atr_s
        g20_35 = sf * (m20 - m35) / atr_s

        orb_1b = valid & (u10 > _eps) & (u20 > _eps) & (u35 > _eps) & (g10_20 > 0.15 - _eps) & (g20_35 > 0.15 - _eps)
        orb_3b = orb_1b & np.r_[False, orb_1b[:-1]] & np.r_[False, False, orb_1b[:-2]]

        g20_35_lag3 = np.r_[np.nan, np.nan, np.nan, g20_35[:-3]]
        g20_35_lag2 = np.r_[np.nan, np.nan, g20_35[:-2]]
        max8_g10_20 = _roll_max(np.where(np.isfinite(g10_20), g10_20, -1e9), 8)

        non_collapse_f2 = (g20_35 >= 0.85 * g20_35_lag3 - _eps) & (g10_20 >= 0.55 * max8_g10_20 - _eps)
        non_collapse_f3 = (g20_35 >= (g20_35_lag2 - 0.02 - _eps)) & (g10_20 >= 0.65 * max8_g10_20 - _eps)

        prev_min3_g35 = np.r_[np.nan, _roll_min(g3_5, 3)[:-1]]
        had_counter_pb = prev_min3_g35 < -0.02 + _eps

        u3_prev = np.r_[np.nan, u3[:-1]]
        u5_prev = np.r_[np.nan, u5[:-1]]
        du3 = u3 - u3_prev
        du5 = u5 - u5_prev

        ma3_turn = (u3 > 0.05 - _eps) & ((u3_prev <= 0.05 + _eps) | (du3 >= 0.30 - _eps))
        sma5_stall_f1 = (du5 >= 0.15 - _eps) & (u5 > -0.25 - _eps)
        ema5_turn_f2 = (u_ema5 > 0.02 - _eps) & (du5 >= 0.10 - _eps)
        ema5_turn_f3 = (u_ema5 > 0.05 - _eps) & (du5 >= 0.15 - _eps)

        c_past_3510 = (sf * (c0 - m3) > eps_p) & (sf * (c0 - m5) > eps_p) & (sf * (c0 - m10) > eps_p)
        c_above_35 = (sf * (c0 - m35)) > eps_p
        d20 = sf * (c0 - m20) / atr_s
        body_a = sf * (c0 - o0) / atr_s
        p_dir = ((c0 - l0) / rng) if sgn == 1 else ((h0 - c0) / rng)

        adv_ext = l0 if sgn == 1 else h0
        swept_all3_3510 = (
            (sf * (adv_ext - m3) <= eps_p)
            & (sf * (adv_ext - m5) <= eps_p)
            & (sf * (adv_ext - m10) <= eps_p)
        )

        gk_std = c_past_3510 & (body_a >= 0.45 - _eps) & (p_dir >= 0.70 - _eps) & (d20 > _eps) & (d20 <= 2.50 + _eps)
        gk_strict = c_past_3510 & (body_a >= 0.50 - _eps) & (p_dir >= 0.72 - _eps) & (d20 > _eps) & (d20 <= 2.30 + _eps)

        pierce_f1 = body_cross_4 >= 2
        pierce_f2 = (body_cross_4 >= 2) | (hl_cross_3510 & (body_cross_4 >= 1))
        pierce_f3 = swept_all3_3510 & (body_cross_3510 >= 2)

        trig_map: Dict[str, np.ndarray] = {
            F1_BODY_PIERCE2_SMA5_STALL: valid & orb_3b & had_counter_pb & ma3_turn & sma5_stall_f1 & gk_std & pierce_f1,
            F2_NONCOLLAPSE_EMA5_TURN: valid & orb_3b & non_collapse_f2 & had_counter_pb & ma3_turn & ema5_turn_f2 & gk_std & pierce_f2,
            F3_TRIPLE_SWEEP_STRICT: valid & orb_3b & non_collapse_f3 & had_counter_pb & ma3_turn & ema5_turn_f3 & gk_strict & pierce_f3,
        }
        if include_ablations:
            trig_map[ABL_NO_ORBIT_3B] = valid & had_counter_pb & ma3_turn & ema5_turn_f2 & gk_std & pierce_f2
            trig_map[ABL_NO_COUNTER_PB] = valid & orb_3b & non_collapse_f2 & ma3_turn & ema5_turn_f2 & gk_std & pierce_f2
            trig_map[ABL_NO_MA5_STALL] = valid & orb_3b & non_collapse_f2 & had_counter_pb & ma3_turn & gk_std & pierce_f2
            trig_map[ABL_NO_MULTI_PIERCE] = valid & orb_3b & non_collapse_f2 & had_counter_pb & ma3_turn & ema5_turn_f2 & gk_std

        orb_damaged = valid & (~orb_1b) & ((~c_above_35) | (u20 <= 0.0) | (u35 <= 0.0))

        for mode_name in modes:
            t_raw = trig_map[mode_name]
            state = np.zeros(n, dtype=np.int8)
            pb_mask = orb_1b & ((g3_5 < 0.0) | (u3 <= 0.0)) & c_above_35
            cruise_mask = orb_1b & (~pb_mask)

            # Enforce 3-bar cooldown on OMP3 trigger pulses so consecutive bars don't double-count one wave
            confirm_mask = np.zeros(n, dtype=bool)
            last_trig = -999999
            for idx in np.flatnonzero(t_raw):
                ii = int(idx)
                if ii - last_trig >= 3:
                    confirm_mask[ii] = True
                    last_trig = ii

            state[cruise_mask] = OMP1_ORBIT_CRUISE
            state[pb_mask] = OMP2_COUNTER_PULLBACK
            state[orb_damaged] = OMP4_ORBIT_DAMAGED
            state[confirm_mask] = OMP3_PIERCE_RESUME_CONFIRM

            by_mode[mode_name][sgn] = {
                "state": state,
                "is_orbit_intact": orb_3b & (non_collapse_f2 if mode_name != F1_BODY_PIERCE2_SMA5_STALL else orb_3b),
                "is_counter_pullback": pb_mask,
                "is_pierce_confirm": confirm_mask,
                "is_raw_sma5_desync": (u5 <= 0.0) | (g5_10 < 0.0),
                "body_cross_cnt": body_cross_4,
                "u3": u3,
                "u5": u5,
                "u_ema5": u_ema5,
                "g3_5": g3_5,
                "g5_10": g5_10,
                "g10_20": g10_20,
                "g20_35": g20_35,
            }

    return {
        "version": VERSION,
        "n": n,
        "atr14": atr14,
        "by_mode": by_mode,
    }


def scan_orbit102035_ma3_pierce_for_side(
    ctx: Dict[str, Any],
    side: int,
    *,
    formulation: str = F2_NONCOLLAPSE_EMA5_TURN,
) -> Dict[str, np.ndarray]:
    """Return precomputed directional state & diagnostic arrays for `side` in `{+1, -1}`."""
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side!r}")
    if formulation not in ctx["by_mode"]:
        raise ValueError(f"Unknown formulation={formulation!r}; available={list(ctx['by_mode'])}")
    return ctx["by_mode"][formulation][side]


def evaluate_bar_orbit102035_ma3_pierce(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    *,
    formulation: str = F2_NONCOLLAPSE_EMA5_TURN,
) -> Dict[str, Any]:
    """Inspect single-bar state & kinematic diagnostics at index `j`."""
    d = scan_orbit102035_ma3_pierce_for_side(ctx, side, formulation=formulation)
    st = int(d["state"][j])
    return {
        "j": int(j),
        "side": int(side),
        "formulation": formulation,
        "state_code": st,
        "state_name": OMP_STATE_NAMES.get(st, "OMP0_IDLE"),
        "is_orbit_intact": bool(d["is_orbit_intact"][j]),
        "is_pierce_confirm": bool(d["is_pierce_confirm"][j]),
        "is_raw_sma5_desync": bool(d["is_raw_sma5_desync"][j]),
        "body_cross_cnt": int(d["body_cross_cnt"][j]),
        "u3": float(d["u3"][j]),
        "u5": float(d["u5"][j]),
        "u_ema5": float(d["u_ema5"][j]),
        "g10_20": float(d["g10_20"][j]),
        "g20_35": float(d["g20_35"][j]),
    }


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Dict[str, Sequence[Dict[str, Any]]] | None = None,
) -> Dict[str, Any]:
    """Standard `quant_lib/strategies/` decoupled `REGIME_FN` adapter."""
    _ = (symbol, tf, bars_by_tf)
    if not bars:
        return precompute_orbit102035_ma3_pierce_context([], [], [], [], include_ablations=False)
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return precompute_orbit102035_ma3_pierce_context(o, h, l, c, include_ablations=False)


def make_orbit102035_ma3_pierce_gate(
    formulation: str = F2_NONCOLLAPSE_EMA5_TURN,
    *,
    require_pierce_confirm: bool = True,
) -> Callable[[Dict[str, Any], Dict[str, Any]], bool]:
    """Build a standard `REGIME_GATE_FN(raw_sig, regime_ctx) -> bool` closure."""
    def _gate(raw_sig: Dict[str, Any], regime_ctx: Dict[str, Any] | None) -> bool:
        if not regime_ctx or int(regime_ctx.get("n", 0)) == 0:
            return False
        j = int(raw_sig.get("j", raw_sig.get("sig_idx", raw_sig.get("entry_idx", -1))))
        sd = int(raw_sig.get("side", 0))
        if sd not in (1, -1) or j < 0 or j >= int(regime_ctx["n"]):
            return False
        d = regime_ctx["by_mode"][formulation][sd]
        return bool(d["is_pierce_confirm"][j] if require_pierce_confirm else d["is_orbit_intact"][j])

    return _gate
