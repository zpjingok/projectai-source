#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unified_Exhaust_FSM(5, 10): Dual-layer causal geometric & kinematic exhaustion sensor.

Strictly D-59 zero-PnL pure pattern/phase recognition module:
  - Decoupled from trade entry/exit execution actions.
  - Exposes two causal outputs per bar (for downstream entry-brake & exit-switch testing):
      1. `states[i]`: continuous FSM phase where `states[i] in DECAY_ZONE_STATES`
         marks the dangerous `S3` chasing-ban zone ("同级顺向禁追区").
      2. `events`: point triggers (`S4_TS_REJECT` soft rejection alert preserving S3,
         and `S4_HARD` structural rollover/exhaustion confirmation resetting S3).
  - Strictly causal (only uses bars <= i), shift-invariant via `p0 = c[0]` origin translation,
    scale-invariant price tolerances `1e-7 * atr[i]`, exact rolling mean without prefix cumsum drift.
  - Source: Run 188 (2026-11-23_188_unified_exhaust_fsm_exit_r1_ag_explore/unified_exhaust_fsm.py, sha12=5d39138ca829)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

EPS = 1e-9
SCALE_TOL = 1e-7
DECAY_ZONE_STATES = frozenset(("S3_DECAY_ARMED", "S4_TS_REJECT", "S4_EXHAUSTED"))

DEFAULT_UNIFIED_CFG: dict[str, float | int] = {
    "min_atr_ticks": 6.0,
    "s1_th_impulse": 1.00,
    "s1_v5_alt": 0.40,
    "s1_v10_alt": 0.25,
    "s1_push10_alt": 2.50,
    "s1_max_age": 25,
    "pinch_ratio_cap": 0.45,
    "pinch_abs_cap": 0.55,
    "fast_pb_ext_atr": 1.15,
    "fast_pb_c_atr": 0.85,
    "fast_pb_ratio_min": 0.20,
    "fast_pb_ratio_max": 0.80,
    "fast_pb_c_m5_tol": -0.05,
    "fast_pb_opp_body": 1.00,
    "fast_pb_c_m3_tol": -0.35,
    "s2_max_bars": 20,
    "s2_max_pb_ratio": 0.90,
    "s2_fast_retest_max_bars": 5,
    "s2_fast_rebound_atr": 0.85,
    "s2_spread_reb_cap": 0.78,
    "s3_max_bars": 24,
    "upgrade_ratio": 0.85,
    "upgrade_v5_ratio": 0.75,
    "e6_ratio_cap": 0.72,
    "p6_ratio_cap": 0.52,
    "abs_g_ratio_cap": 0.84,
    "fast_rv5_cap": 0.78,
    "ts_pb_depth_min": 1.00,
    "ts_max_age_since_ext": 2,
    "ts_rej_atr_min": 0.50,
    "ts_c_pos_max": 0.45,
    "ts_w2_rebound_min": 0.95,
    "v_rev_rej_atr_min": 0.80,
    "v_rev_c_pos_max": 0.35,
    "rev_body_atr_min": 1.00,
    "flat_rv5_max": 0.22,
    "flat_d_max": 0.25,
    "flat_rebound_min": 0.90,
    "near_m10_floor": -0.60,
    "cooldown_bars": 3,
}


def compute_sma(arr: np.ndarray, p: int) -> np.ndarray:
    """Strictly causal SMA via exact sliding_window_view (zero cumsum drift)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= p:
        out[p - 1 :] = sliding_window_view(arr.astype(np.float64), p).mean(axis=1)
    return out


def compute_atr14(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Strictly causal 14-bar SMA of True Range."""
    n = len(c)
    tr = np.zeros(n, dtype=np.float64)
    if n > 0:
        tr[0] = float(h[0] - l[0])
    if n > 1:
        pc = c[:-1]
        tr[1:] = np.maximum(
            h[1:] - l[1:],
            np.maximum(np.abs(h[1:] - pc), np.abs(l[1:] - pc)),
        )
    return compute_sma(tr, 14)


def compute_roll_mean_exact(arr: np.ndarray, w: int) -> np.ndarray:
    """Strictly causal rolling w-bar finite mean without prefix accumulation drift."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < w:
        return out
    wins = sliding_window_view(arr.astype(np.float64), w)
    valid = np.isfinite(wins).all(axis=1)
    safe_wins = np.where(np.isfinite(wins), wins, 0.0)
    out[w - 1 :] = np.where(valid, safe_wins.mean(axis=1), np.nan)
    return out


@dataclass
class UnifiedFSMContext:
    state: str = "S0_IDLE"
    side: int = 0
    d_max1: float = 0.0
    g_abs_max1: float = 0.0
    v5_max1: float = 0.0
    e_max1: float = 0.0
    p_max1: float = 0.0
    p_ext1: float = 0.0
    c_ext1: float = 0.0
    w1_base_opp: float = 0.0
    s1_start_idx: int = -1
    s1_peak_idx: int = -1
    w1_ext_idx: int = -1
    d_trough: float = 999.0
    trough_idx: int = -1
    pb_opp_ext: float = 0.0
    pb_c_ext: float = 0.0
    t_pb_idx: int = -1
    pinch_bars: int = 0
    pb_kind: str = ""
    d_max2: float = 0.0
    g_abs_max2: float = 0.0
    v5_max2: float = -999.0
    p_ext2: float = 0.0
    c_ext2: float = 0.0
    w2_ext_idx: int = -1
    s3_start_idx: int = -1
    armed_bars: int = 0
    last_ts_ext_fired: float = -1e18


def precompute_unified_features(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
) -> dict[str, Any]:
    """Precompute p0-shifted causal SMAs and ATR(14) shared by both sides."""
    n = len(c)
    p0 = float(c[0]) if n > 0 else 0.0
    o0 = o.astype(np.float64) - p0
    h0 = h.astype(np.float64) - p0
    l0 = l.astype(np.float64) - p0
    c0 = c.astype(np.float64) - p0
    atr = compute_atr14(h0, l0, c0)
    return {
        "p0": p0,
        "o0": o0,
        "h0": h0,
        "l0": l0,
        "c0": c0,
        "atr": atr,
        "m3": compute_sma(c0, 3),
        "m5": compute_sma(c0, 5),
        "m10": compute_sma(c0, 10),
        "m20": compute_sma(c0, 20),
    }


def scan_unified_exhaust_fsm(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
    tick: float = 0.0,
    min_atr_ticks: float = 6.0,
    cfg: dict[str, float | int] | None = None,
    features: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Strictly causal single-side 5-state exhaustion & decay-phase sensor.

    Parameters
    ----------
    o, h, l, c : np.ndarray
        OHLC price arrays in chronological order.
    side : int
        +1 for long position/trend exhaustion, -1 for short position/trend exhaustion.
    tick : float
        Minimum price increment (0.0 skips the min_atr_ticks readability floor).
    min_atr_ticks : float
        ATR(14)/tick floor (default 6.0) applied at S4 decision bar.
    cfg : dict, optional
        Parameter dictionary overriding `DEFAULT_UNIFIED_CFG`.
    features : dict, optional
        Precomputed `precompute_unified_features(o, h, l, c)` cache (must match `p0`).

    Returns
    -------
    events : list[dict]
        Point triggers (`tier` is `'S4_TS_REJECT'` or `'S4_HARD'`).
    states : list[str]
        Per-bar state labels (`S0_IDLE`, `S1_IMPULSE`, `S2_PULLBACK`,
        `S3_DECAY_ARMED`, `S4_TS_REJECT`, `S4_EXHAUSTED`).
    """
    n = len(c)
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side}")
    if n < 30:
        return [], ["S0_IDLE"] * n

    p0 = float(c[0])
    if features is None:
        features = precompute_unified_features(o, h, l, c)
    else:
        assert features["p0"] == p0, f"Causal p0 origin mismatch: {features['p0']} vs {p0}"

    c_cfg = DEFAULT_UNIFIED_CFG if cfg is None else {**DEFAULT_UNIFIED_CFG, **cfg}
    o0, h0, l0, c0 = features["o0"], features["h0"], features["l0"], features["c0"]
    atr = features["atr"]
    m3, m5, m10, m20 = features["m3"], features["m5"], features["m10"], features["m20"]

    s = float(side)
    p_ext = h0 if side == 1 else -l0
    p_opp = l0 if side == 1 else -h0
    p_c = s * c0
    p_o = s * o0
    m3_s = s * m3
    m5_s = s * m5
    m10_s = s * m10
    m20_s = s * m20
    g_abs = m5_s - m10_s

    safe_atr = np.where(atr > 0.0, atr, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        g_atr = g_abs / safe_atr
        v5_atr = np.diff(m5_s, prepend=np.nan) / safe_atr
        v10_atr = np.diff(m10_s, prepend=np.nan) / safe_atr
        vg_atr = np.diff(g_abs, prepend=np.nan) / safe_atr

    e6 = compute_roll_mean_exact(np.maximum(g_atr, 0.0), 6)
    p6 = compute_roll_mean_exact(np.maximum(g_atr, 0.0) * np.maximum(v5_atr, 0.0), 6)

    # Scalar lists for fast, allocation-light deterministic iteration
    atr_l = atr.tolist()
    g_atr_l = g_atr.tolist()
    g_abs_l = g_abs.tolist()
    v5_l = v5_atr.tolist()
    v10_l = v10_atr.tolist()
    vg_l = vg_atr.tolist()
    e6_l = e6.tolist()
    p6_l = p6.tolist()
    pe_l = p_ext.tolist()
    po_l = p_opp.tolist()
    pc_l = p_c.tolist()
    po_open_l = p_o.tolist()
    m3_l = m3_s.tolist()
    m5_l = m5_s.tolist()
    m10_l = m10_s.tolist()
    m20_l = m20_s.tolist()
    h0_l = h0.tolist()
    l0_l = l0.tolist()
    c0_l = c0.tolist()

    s1_th_impulse = float(c_cfg["s1_th_impulse"])
    s1_v5_alt = float(c_cfg["s1_v5_alt"])
    s1_v10_alt = float(c_cfg["s1_v10_alt"])
    s1_push10_alt = float(c_cfg["s1_push10_alt"])
    s1_max_age = int(c_cfg["s1_max_age"])
    pinch_ratio_cap = float(c_cfg["pinch_ratio_cap"])
    pinch_abs_cap = float(c_cfg["pinch_abs_cap"])
    fast_pb_ext_atr = float(c_cfg["fast_pb_ext_atr"])
    fast_pb_c_atr = float(c_cfg["fast_pb_c_atr"])
    fast_pb_ratio_min = float(c_cfg["fast_pb_ratio_min"])
    fast_pb_ratio_max = float(c_cfg["fast_pb_ratio_max"])
    fast_pb_c_m5_tol = float(c_cfg["fast_pb_c_m5_tol"])
    fast_pb_opp_body = float(c_cfg["fast_pb_opp_body"])
    fast_pb_c_m3_tol = float(c_cfg["fast_pb_c_m3_tol"])
    s2_max_bars = int(c_cfg["s2_max_bars"])
    s2_max_pb_ratio = float(c_cfg["s2_max_pb_ratio"])
    s2_fast_retest_max_bars = int(c_cfg["s2_fast_retest_max_bars"])
    s2_fast_rebound_atr = float(c_cfg["s2_fast_rebound_atr"])
    s2_spread_reb_cap = float(c_cfg["s2_spread_reb_cap"])
    s3_max_bars = int(c_cfg["s3_max_bars"])
    upgrade_ratio = float(c_cfg["upgrade_ratio"])
    upgrade_v5_ratio = float(c_cfg["upgrade_v5_ratio"])
    e6_ratio_cap = float(c_cfg["e6_ratio_cap"])
    p6_ratio_cap = float(c_cfg["p6_ratio_cap"])
    abs_g_ratio_cap = float(c_cfg["abs_g_ratio_cap"])
    fast_rv5_cap = float(c_cfg["fast_rv5_cap"])
    ts_pb_depth_min = float(c_cfg["ts_pb_depth_min"])
    ts_max_age = int(c_cfg["ts_max_age_since_ext"])
    ts_rej_atr_min = float(c_cfg["ts_rej_atr_min"])
    ts_c_pos_max = float(c_cfg["ts_c_pos_max"])
    ts_w2_rebound_min = float(c_cfg["ts_w2_rebound_min"])
    v_rev_rej_atr_min = float(c_cfg["v_rev_rej_atr_min"])
    v_rev_c_pos_max = float(c_cfg["v_rev_c_pos_max"])
    rev_body_atr_min = float(c_cfg["rev_body_atr_min"])
    flat_rv5_max = float(c_cfg["flat_rv5_max"])
    flat_d_max = float(c_cfg["flat_d_max"])
    flat_rebound_min = float(c_cfg["flat_rebound_min"])
    near_m10_floor = float(c_cfg["near_m10_floor"])
    cooldown_bars = int(c_cfg["cooldown_bars"])

    ctx = UnifiedFSMContext()
    events: list[dict[str, Any]] = []
    states: list[str] = ["S0_IDLE"] * n
    last_fired_i = -10**9

    def _start_s1(i: int, d_val: float, ga: float, v5i: float, ei: float, pi: float, pe_i: float, pc_i: float) -> UnifiedFSMContext:
        lo_w = 0 if i < 10 else i - 10
        base_opp = min(po_l[lo_w : i + 1])
        return UnifiedFSMContext(
            state="S1_IMPULSE",
            side=side,
            d_max1=d_val,
            g_abs_max1=max(ga, EPS),
            v5_max1=max(v5i, EPS),
            e_max1=max(ei if math.isfinite(ei) else 0.0, EPS),
            p_max1=max(pi if math.isfinite(pi) else 0.0, EPS),
            p_ext1=pe_i,
            c_ext1=pc_i,
            w1_base_opp=base_opp,
            s1_start_idx=i,
            s1_peak_idx=i,
            w1_ext_idx=i,
        )

    for i in range(20, n):
        ai = atr_l[i]
        D = g_atr_l[i]
        v5i = v5_l[i]
        v10i = v10_l[i]
        vgi = vg_l[i]
        m20_i = m20_l[i]
        if not (
            math.isfinite(ai)
            and ai > 0.0
            and math.isfinite(D)
            and math.isfinite(v5i)
            and math.isfinite(v10i)
            and math.isfinite(vgi)
            and math.isfinite(m20_i)
        ):
            continue

        tol_p = SCALE_TOL * ai
        ga = g_abs_l[i]
        Ei = e6_l[i]
        Pi = p6_l[i]
        pe_i = pe_l[i]
        po_i = po_l[i]
        pc_i = pc_l[i]
        po_open = po_open_l[i]
        m3_i = m3_l[i]
        m5_i = m5_l[i]
        m10_i = m10_l[i]

        carrier_ok = ((m10_i - m20_i) / ai) > -0.15
        rev_floor = -0.65 if carrier_ok else -0.25

        if ctx.state == "S0_IDLE":
            lo_w = 0 if i < 10 else i - 10
            push10 = (pe_i - min(po_l[lo_w : i + 1])) / ai
            enter_s1 = (D >= s1_th_impulse) or (
                D > EPS and v5i >= s1_v5_alt and v10i >= s1_v10_alt and push10 >= s1_push10_alt
            )
            if enter_s1 and math.isfinite(Ei) and math.isfinite(Pi):
                ctx = _start_s1(i, D, ga, v5i, Ei, Pi, pe_i, pc_i)

        elif ctx.state == "S1_IMPULSE":
            if D < rev_floor:
                ctx = UnifiedFSMContext()
            elif (i - max(ctx.s1_peak_idx, ctx.w1_ext_idx)) > s1_max_age:
                ctx = UnifiedFSMContext()
                lo_w = 0 if i < 10 else i - 10
                push10 = (pe_i - min(po_l[lo_w : i + 1])) / ai
                enter_s1 = (D >= s1_th_impulse) or (
                    D > EPS and v5i >= s1_v5_alt and v10i >= s1_v10_alt and push10 >= s1_push10_alt
                )
                if enter_s1 and math.isfinite(Ei) and math.isfinite(Pi):
                    ctx = _start_s1(i, D, ga, v5i, Ei, Pi, pe_i, pc_i)
            else:
                w1_amp = max(ctx.p_ext1 - ctx.w1_base_opp, tol_p)
                pb_ext_atr = (ctx.p_ext1 - po_i) / ai
                pb_c_atr = (ctx.p_ext1 - pc_i) / ai
                pb_ratio = (ctx.p_ext1 - po_i) / w1_amp
                c_near_m5 = ((m5_i - pc_i) / ai) >= fast_pb_c_m5_tol
                opp_body = (po_open - pc_i) / ai
                c_near_m3 = ((m3_i - pc_i) / ai) >= fast_pb_c_m3_tol

                slow_pinch = (D <= pinch_ratio_cap * ctx.d_max1) and (D <= pinch_abs_cap)
                fast_pb = (
                    (i > ctx.w1_ext_idx)
                    and (pb_ext_atr >= fast_pb_ext_atr)
                    and (pb_c_atr >= fast_pb_c_atr)
                    and (fast_pb_ratio_min <= pb_ratio <= fast_pb_ratio_max)
                    and (c_near_m5 or (opp_body >= fast_pb_opp_body and c_near_m3))
                )
                if slow_pinch or fast_pb:
                    ctx.state = "S2_PULLBACK"
                    ctx.d_trough = D
                    ctx.trough_idx = i
                    ctx.pb_opp_ext = po_i
                    ctx.pb_c_ext = pc_i
                    ctx.t_pb_idx = i
                    ctx.pinch_bars = 1
                    ctx.pb_kind = "ribbon" if slow_pinch else "fast_pb"
                    if math.isfinite(Ei) and Ei > ctx.e_max1:
                        ctx.e_max1 = Ei
                    if math.isfinite(Pi) and Pi > ctx.p_max1:
                        ctx.p_max1 = Pi
                else:
                    if D > ctx.d_max1:
                        ctx.d_max1 = D
                        ctx.s1_peak_idx = i
                    if ga > ctx.g_abs_max1:
                        ctx.g_abs_max1 = ga
                    if v5i > ctx.v5_max1:
                        ctx.v5_max1 = v5i
                    if math.isfinite(Ei) and Ei > ctx.e_max1:
                        ctx.e_max1 = Ei
                    if math.isfinite(Pi) and Pi > ctx.p_max1:
                        ctx.p_max1 = Pi
                    if pe_i >= ctx.p_ext1 - tol_p:
                        ctx.p_ext1 = pe_i
                        ctx.w1_ext_idx = i
                    if pc_i > ctx.c_ext1 + tol_p:
                        ctx.c_ext1 = pc_i

        elif ctx.state == "S2_PULLBACK":
            w1_amp = max(ctx.p_ext1 - ctx.w1_base_opp, tol_p)
            pb_ratio_now = (ctx.p_ext1 - min(ctx.pb_opp_ext, po_i)) / w1_amp
            wave3_brk = (pe_i > ctx.p_ext1 + tol_p) or (pc_i > ctx.c_ext1 + tol_p)
            if (
                wave3_brk
                and D >= upgrade_ratio * ctx.d_max1
                and ga >= upgrade_ratio * ctx.g_abs_max1
                and v5i >= upgrade_v5_ratio * ctx.v5_max1
                and D >= s1_th_impulse
            ):
                ctx = _start_s1(i, D, ga, v5i, Ei, Pi, pe_i, pc_i)
            elif D < rev_floor or ctx.pinch_bars > s2_max_bars or pb_ratio_now > s2_max_pb_ratio:
                ctx = UnifiedFSMContext()
            else:
                if ctx.pb_kind == "fast_pb" and ctx.pinch_bars <= 3:
                    if D > ctx.d_max1:
                        ctx.d_max1 = D
                    if ga > ctx.g_abs_max1:
                        ctx.g_abs_max1 = ga
                    if math.isfinite(Ei) and Ei > ctx.e_max1:
                        ctx.e_max1 = Ei
                    if math.isfinite(Pi) and Pi > ctx.p_max1:
                        ctx.p_max1 = Pi
                if ctx.pb_kind == "fast_pb" and (D <= pinch_ratio_cap * ctx.d_max1 and D <= pinch_abs_cap):
                    ctx.pb_kind = "ribbon"

                rebound_atr = (pe_i - ctx.pb_opp_ext) / ai
                near_ext1 = pe_i >= (ctx.p_ext1 - 0.50 * ai)
                close_brk = pc_i > (ctx.c_ext1 + tol_p)
                spread_reb = (vgi > EPS) and (ctx.d_trough <= pinch_abs_cap) and (D <= s2_spread_reb_cap * ctx.d_max1)
                fast_retest = (
                    (ctx.pb_kind == "fast_pb")
                    and (ctx.pinch_bars <= s2_fast_retest_max_bars)
                    and near_ext1
                    and (rebound_atr >= s2_fast_rebound_atr)
                    and (i > ctx.t_pb_idx)
                    and ((pe_i > pe_l[i - 1] + tol_p) or (pc_i > pc_l[i - 1] + tol_p))
                )
                if spread_reb or close_brk or fast_retest:
                    ctx.state = "S3_DECAY_ARMED"
                    ctx.d_max2 = D
                    ctx.g_abs_max2 = max(ga, 0.0)
                    ctx.v5_max2 = v5i
                    ctx.p_ext2 = pe_i
                    ctx.c_ext2 = pc_i
                    ctx.w2_ext_idx = i
                    ctx.s3_start_idx = i
                    ctx.armed_bars = 1
                else:
                    if D < ctx.d_trough:
                        ctx.d_trough = D
                        ctx.trough_idx = i
                    if po_i < ctx.pb_opp_ext - tol_p:
                        ctx.pb_opp_ext = po_i
                        ctx.t_pb_idx = i
                    if pc_i < ctx.pb_c_ext - tol_p:
                        ctx.pb_c_ext = pc_i
                    ctx.pinch_bars += 1

        if ctx.state == "S3_DECAY_ARMED":
            just_entered = ctx.s3_start_idx == i
            cand_d_max2 = max(ctx.d_max2, D)
            cand_g_abs_max2 = max(ctx.g_abs_max2, ga)
            cand_v5_max2 = max(ctx.v5_max2, v5i)
            if pe_i >= ctx.p_ext2 - tol_p:
                cand_p_ext2 = pe_i
                cand_w2_ext_idx = i
            else:
                cand_p_ext2 = ctx.p_ext2
                cand_w2_ext_idx = ctx.w2_ext_idx
            cand_c_ext2 = max(ctx.c_ext2, pc_i)

            wave3_brk = (cand_p_ext2 > ctx.p_ext1 + tol_p) or (cand_c_ext2 > ctx.c_ext1 + tol_p)
            if (
                wave3_brk
                and D >= upgrade_ratio * ctx.d_max1
                and ga >= upgrade_ratio * ctx.g_abs_max1
                and v5i >= upgrade_v5_ratio * ctx.v5_max1
                and D >= s1_th_impulse
            ):
                ctx = _start_s1(i, D, ga, v5i, Ei, Pi, pe_i, pc_i)
            else:
                div_ok = (cand_p_ext2 >= ctx.p_ext1 - 0.50 * ai) or (cand_c_ext2 > ctx.c_ext1 + tol_p)
                e_ratio = (Ei / ctx.e_max1) if math.isfinite(Ei) else 9.9
                p_ratio = (Pi / ctx.p_max1) if math.isfinite(Pi) else 9.9
                abs_g_ratio = cand_g_abs_max2 / max(ctx.g_abs_max1, EPS)
                rv5 = cand_v5_max2 / max(ctx.v5_max1, EPS)
                pb_depth_atr = (ctx.p_ext1 - ctx.pb_opp_ext) / ai

                ribbon_decay = (
                    (e_ratio <= e6_ratio_cap)
                    and (p_ratio <= p6_ratio_cap)
                    and (abs_g_ratio <= abs_g_ratio_cap)
                )
                fast_ma5_decay = (rv5 <= fast_rv5_cap) and (D < ctx.d_max1) and (ga < ctx.g_abs_max1)
                decay_ok = ribbon_decay or fast_ma5_decay

                rej_atr = (cand_p_ext2 - pc_i) / ai
                rng_i = max(h0_l[i] - l0_l[i], tol_p)
                c_pos_i = (c0_l[i] - l0_l[i]) / rng_i if side == 1 else (h0_l[i] - c0_l[i]) / rng_i
                b_rev = (po_open - pc_i) / ai

                b2_vg_turn = (
                    (not just_entered)
                    and (vgi <= -0.05)
                    and (cand_d_max2 > ctx.d_trough + 0.05)
                    and ribbon_decay
                    and (c_pos_i <= 0.80)
                )
                b3_v5_turn = (
                    (not just_entered)
                    and (v5i < -EPS)
                    and (ctx.v5_max2 > 0.0)
                    and (ribbon_decay or (rv5 <= fast_rv5_cap and D < ctx.d_max1))
                )
                b4_rev_body = (b_rev >= rev_body_atr_min) and (pc_i < m5_i - tol_p)
                b5_flat_stall = (
                    (rv5 <= flat_rv5_max)
                    and (D <= flat_d_max)
                    and (-0.50 * ai <= cand_p_ext2 - ctx.p_ext1 <= 0.15 * ai)
                    and ((cand_p_ext2 - ctx.pb_c_ext) / ai >= flat_rebound_min)
                    and (((pc_i - pc_l[i - 1]) / ai) > EPS)
                )
                b1_ts_reject = (
                    (pb_depth_atr >= ts_pb_depth_min)
                    and ((i - cand_w2_ext_idx) <= ts_max_age)
                    and (rej_atr >= ts_rej_atr_min)
                    and (c_pos_i <= ts_c_pos_max)
                    and ((cand_p_ext2 - ctx.pb_c_ext) / ai >= ts_w2_rebound_min)
                    and (cand_p_ext2 > ctx.last_ts_ext_fired + 0.05 * ai)
                )
                b1_fast_v_rev = (
                    (ctx.pb_kind == "fast_pb")
                    and ((i - cand_w2_ext_idx) <= 1)
                    and (rej_atr >= v_rev_rej_atr_min)
                    and (c_pos_i <= v_rev_c_pos_max)
                    and (v5i < -EPS)
                )

                hard_hit = b2_vg_turn or b3_v5_turn or b4_rev_body or b5_flat_stall or b1_fast_v_rev
                soft_hit = b1_ts_reject and (not hard_hit)

                near_m10 = (((pc_i - m10_i) / ai) >= near_m10_floor) or (
                    b4_rev_body and (pc_l[i - 1] >= m10_l[i - 1] - tol_p)
                )
                atr_ok = (tick <= 0.0) or ((ai / tick) >= min_atr_ticks)

                if (
                    div_ok
                    and (decay_ok or b1_fast_v_rev)
                    and near_m10
                    and atr_ok
                    and (hard_hit or soft_hit)
                    and ((i - last_fired_i) > cooldown_bars)
                ):
                    reasons = [
                        k
                        for k, cond in (
                            ("B1_TSReject", b1_ts_reject or b1_fast_v_rev),
                            ("B2_vgTurn", b2_vg_turn),
                            ("B3_v5Turn", b3_v5_turn),
                            ("B4_revBody", b4_rev_body),
                            ("B5_FlatStall", b5_flat_stall),
                        )
                        if cond
                    ]
                    tier = "S4_HARD" if hard_hit else "S4_TS_REJECT"
                    events.append({
                        "sig_idx": int(i),
                        "side": int(side),
                        "tier": tier,
                        "reasons": reasons,
                        "reason_str": "+".join(reasons),
                        "s1_start_idx": int(ctx.s1_start_idx),
                        "s1_peak_idx": int(ctx.s1_peak_idx),
                        "w1_ext_idx": int(ctx.w1_ext_idx),
                        "t_pb_idx": int(ctx.t_pb_idx),
                        "trough_idx": int(ctx.trough_idx),
                        "s3_start_idx": int(ctx.s3_start_idx),
                        "w2_ext_idx": int(cand_w2_ext_idx),
                        "d_max1": round(ctx.d_max1, 4),
                        "d_trough": round(ctx.d_trough, 4),
                        "d_max2": round(cand_d_max2, 4),
                        "rv5": round(rv5, 4),
                        "e_ratio": round(e_ratio, 4),
                        "p_ratio": round(p_ratio, 4),
                        "abs_g_ratio": round(abs_g_ratio, 4),
                        "pb_depth_atr": round(pb_depth_atr, 4),
                        "rej_atr": round(rej_atr, 4),
                        "armed_bars": int(ctx.armed_bars),
                        "atr_ticks": round(ai / tick, 2) if tick > 0.0 else 0.0,
                    })
                    states[i] = "S4_EXHAUSTED" if hard_hit else "S4_TS_REJECT"
                    last_fired_i = i
                    if hard_hit:
                        ctx = UnifiedFSMContext()
                    else:
                        ctx.last_ts_ext_fired = cand_p_ext2
                        ctx.d_max2 = cand_d_max2
                        ctx.g_abs_max2 = cand_g_abs_max2
                        ctx.v5_max2 = cand_v5_max2
                        ctx.p_ext2 = cand_p_ext2
                        ctx.c_ext2 = cand_c_ext2
                        ctx.w2_ext_idx = cand_w2_ext_idx
                        if not just_entered:
                            ctx.armed_bars += 1
                    continue
                elif (not just_entered) and (D < rev_floor or ctx.armed_bars > s3_max_bars):
                    ctx = UnifiedFSMContext()
                else:
                    ctx.d_max2 = cand_d_max2
                    ctx.g_abs_max2 = cand_g_abs_max2
                    ctx.v5_max2 = cand_v5_max2
                    ctx.p_ext2 = cand_p_ext2
                    ctx.c_ext2 = cand_c_ext2
                    ctx.w2_ext_idx = cand_w2_ext_idx
                    if not just_entered:
                        ctx.armed_bars += 1

        states[i] = ctx.state

    return events, states


def extract_decay_zone_mask(states: list[str]) -> list[bool]:
    """Boolean phase output: True while bar i is inside the dangerous S3/S4 chasing-ban zone."""
    return [st in DECAY_ZONE_STATES for st in states]
