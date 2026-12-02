r"""Multi-Scale Pure-SMA S-Curve Evolved v3 Entry (`scurve_evo3_v1.py` · `D-72 / D-75 / D-78 / D-80`).

Synthesizes Verified Discoveries Across Conversations `12e02dbb` & `5b90f66e`, `Run 258`, and `Run 260`
(Leaving frozen `scurve_evolved_v2.py` `9ce5cabe2cfb` 100% untouched):
  1. Multi-scale 2-MA pairs `(f, m) in {(5, 10), (10, 20), (20, 35), (35, 50)}` (`f in {5,10,20,35}`):
     unlocks pure 2-MA carrier launches (`5-10 / 10-20 / 20-35 / 35-50`) without forcing outer
     `MA60..600` alignment in `F1/F2`.
  2. Upgraded causal single-MA S-FSM v2 (`_scan_s_fsm_v2`):
     - `d_min = max(2, floor(0.35 * f))` (rescues `S-0750` `p=35, dn_bars=13`);
     - `s5_utmax >= 0.35` orbital post-S re-arm (rescues `S-0276` steady `MA20` cruise);
     - Tight-waist guard (`ma_pk - ma_dip >= 0.25 * ATR` required before `ma_ret >= 0.35` aborts `S2`,
       rescuing `SHFE.sn 60m S-0787` and `S-0779` tight flags);
     - Co-triggers at `S4_TURN_CONFIRM` OR (`S3_PRE_TURN_ARC2` + strong `GoodK` `body >= 0.45 ATR,
       P_dir >= 0.70, C > MA_f, u3 > 0`, eliminating 1-bar SMA drop-off lag on `S-0781/0784/0786/0787`).
  3. Scale-matched Vanguard (`12e02dbb` discrete resolution law) & `Run 258 C2_DownSemiVar`:
     - `f = 5`: `GoodK` (`body >= 0.25 ATR, P_dir >= 0.65`) + `MA3` upward kink (`u3 > 0`);
     - `f >= 10`: vanguard `p_v in {5, 10, 20}` lead/sync (`state_v in {S3,S4,S5}` or `du_v > 0 & u_v > 0`)
       with directional pro-candle `C > MA_f`;
     - Carrier `m`: `u_bar_m > 0`, `g(f, m) > -0.20 * tau_corr(f, m)`, and `C2_DownSemiVar`
       (`Var(u_tilde_f) >= 0.40 * SemiVar_down(a_tilde_m)`, zero `C3`!).

Three Competing Formulations (`D-68`, zero exit coupling):
  - `EVO3_F1_TwoMA_GoodK_All`: Pure 2-MA `S_v2 + Vanguard + GoodK` (includes counter-macro local S
    like `SHFE.sn 60m S-0787`).
  - `EVO3_F2_C2SemiVar_NoCoil` (Main Unshielded): `EVO3_F1` + `C2_DownSemiVar` + `not is_active_coil`.
  - `EVO3_F3_Shielded_HighWR` (Main High-WR): `EVO3_F2` + `Run 260` Shared Regime Shield
    (`(SAC_F2 ∪ TYV)` & `~WQP_F2`).

Hard Constitutional Locks (`AGENTS.md` & `D-72 / D-75 / D-78 / D-80`):
  - Pure `entries/` module: ZERO hardcoded exit, ZERO `exits/` imports, ZERO `pandas`, ZERO
    calendar-time/gap filters (`D-75`).
  - Origin-shifted `p0 = C_0` coordinates: bit-exact affine mirror symmetry (`P' = K - P`,
    `sgn -> -sgn`), positive scale invariance (`P' = alpha * P`, `tick' = alpha * tick`), and
    strict causality (`t <= j`).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (
    precompute_box_ma_comp_context,
    scan_box_ma_comp,
)
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
from quant_lib.regimes.ma_primitives.line import scan_ma_line
from quant_lib.regimes.seq_arc_cascade_fsm import (
    SAC_F2_ORDERED_FAN_NOCOIL,
    precompute_seq_arc_cascade_context,
    scan_seq_arc_cascade_for_side,
)
from quant_lib.regimes.trend_youth_vigor_fsm import (
    POOL_20_35_50,
    POOL_35_50_60,
    TYV_F1_HOLDSPINE_ANYAGE,
    TYV_F2_YOUTHDIP1_VIGOR,
    precompute_trend_youth_vigor_context,
    scan_trend_youth_vigor_for_side,
)
from quant_lib.regimes.window_queue_pinch_fsm import (
    PAIR_5_10,
    PAIR_10_20,
    WQP_F2_QUEUE_PINCH_CHAR1V2,
    precompute_window_queue_pinch_context,
    scan_window_queue_pinch_for_side,
)

VERSION = "1.0.0-scurve-evo3"

EVO3_PAIRS: Tuple[Tuple[int, int], ...] = ((5, 10), (10, 20), (20, 35), (35, 50))
VANGUARD_MAP: Dict[int, int] = {5: 3, 10: 5, 20: 10, 35: 20}

EVO3_F1_TWOMA_GOODK = "EVO3_F1_TwoMA_GoodK_All"
EVO3_F2_C2_NOCOIL = "EVO3_F2_C2SemiVar_NoCoil"
EVO3_F3_SHIELDED_HIGHWR = "EVO3_F3_Shielded_HighWR"
ALL_EVO3_FORMULATIONS: Tuple[str, ...] = (
    EVO3_F1_TWOMA_GOODK,
    EVO3_F2_C2_NOCOIL,
    EVO3_F3_SHIELDED_HIGHWR,
)

_S0_IDLE = 0
_S1_IMPULSE = 1
_S2_DECEL = 2
_S3_PRE_TURN = 3
_S4_CONFIRM = 4
_S5_POST_LINE = 5


def _corridor_tau(f: int, m: int) -> float:
    return (float(m - f) / 10.0) * math.sqrt(20.0 / float(m))


def _scan_s_fsm_v2(pctx: Dict[str, Any], p: int, sgn: int) -> Dict[str, np.ndarray]:
    """Causal Single-MA S-FSM v2 with `0.35p` `d_min`, `S5` orbital re-arm, and tight-waist protection."""
    n = int(pctx["n"])
    kin = ensure_period(pctx, p)
    l_res = scan_ma_line(pctx, p)
    a_res = scan_ma_arc(pctx, p)

    atr: np.ndarray = pctx["atr"]
    fsgn = float(sgn)
    u = fsgn * kin["v"]
    u_tilde = fsgn * kin["v_tilde"]
    u_bar = fsgn * kin["v_bar"]
    alpha = fsgn * kin["a_tilde"]
    s_ma = fsgn * kin["ma_rel"]
    s_c = fsgn * pctx["c_rel"]
    k_sm = int(kin["k_sm"])

    opp_bars = l_res["dn_bars"] if sgn == 1 else l_res["up_bars"]
    arc_same = a_res["arc_up"] if sgn == 1 else a_res["arc_dn"]
    arc_opp = a_res["arc_dn"] if sgn == 1 else a_res["arc_up"]

    pf = float(p)
    d_min = max(2, int(math.floor(0.35 * pf)))
    d_max = max(6, int(math.ceil(1.60 * pf)))
    r_max = max(3, int(round(0.50 * pf)))
    tot_min = max(4, int(math.floor(0.95 * pf)))
    tot_max = max(12, int(math.ceil(3.00 * pf)))
    max_up = max(5, int(math.ceil(1.50 * pf)))
    opp_reset = max(3, int(round(0.45 * pf)))
    thr_ub0 = 0.05
    min_hist = p + k_sm

    state = np.zeros(n, dtype=np.int8)
    imax_arr = np.full(n, -1, dtype=np.int32)
    imin_arr = np.full(n, -1, dtype=np.int32)

    cur_st = _S0_IDLE
    i_t0 = -1
    i_max = -1
    i_min = -1
    ut_max = -1e18
    ub_max = -1e18
    ub_min = 1e18
    ma_t0 = 0.0
    ma_pk = -1e18
    ma_dip = 1e18

    s5_t0 = -1
    s5_imax = -1
    s5_utmax = -1e18
    s5_ubmax = -1e18
    s5_mapk = -1e18

    def _reset() -> None:
        nonlocal cur_st, i_t0, i_max, i_min, ut_max, ub_max, ub_min, ma_t0, ma_pk, ma_dip
        cur_st = _S0_IDLE
        i_t0 = -1
        i_max = -1
        i_min = -1
        ut_max = -1e18
        ub_max = -1e18
        ub_min = 1e18
        ma_t0 = 0.0
        ma_pk = -1e18
        ma_dip = 1e18

    for i in range(p + k_sm + 2, n):
        ui = float(u[i])
        uti = float(u_tilde[i])
        ubi = float(u_bar[i])
        ai = float(atr[i])
        mai = float(s_ma[i])
        ci = float(s_c[i])
        ali = float(alpha[i]) if np.isfinite(alpha[i]) else 0.0

        if not (np.isfinite(ui) and np.isfinite(uti) and np.isfinite(ubi) and np.isfinite(ai) and ai > 1e-12 and np.isfinite(mai)):
            _reset()
            continue

        if cur_st == _S5_POST_LINE:
            if uti >= s5_utmax:
                s5_utmax = uti
            if ubi >= s5_ubmax:
                s5_ubmax = ubi
                s5_imax = i
            if mai >= s5_mapk:
                s5_mapk = mai
            ub_prev = float(u_bar[i - 1])
            dec_s5 = (i > s5_imax) and (ubi < ub_prev) and ((bool(arc_opp[i]) and ubi < 0.70 * s5_ubmax) or ubi <= thr_ub0)
            if (not dec_s5) and ubi > thr_ub0 and int(opp_bars[i]) < opp_reset:
                state[i] = _S5_POST_LINE
                imax_arr[i] = s5_imax
                continue
            if s5_utmax >= 0.35 and s5_ubmax > 0.0 and s5_imax >= 0 and ubi >= -0.65 * s5_ubmax:
                i_t0 = max(min_hist, s5_t0, s5_imax - max_up)
                ma_t0 = float(s_ma[i_t0])
                i_max = s5_imax
                ut_max = max(s5_utmax, 0.75)
                ub_max = s5_ubmax
                ma_pk = max(s5_mapk, mai)
                i_min = i
                ub_min = ubi
                ma_dip = mai
                cur_st = _S2_DECEL
            else:
                _reset()

        elif cur_st == _S4_CONFIRM:
            if ubi > thr_ub0 and int(opp_bars[i]) < opp_reset:
                cur_st = _S5_POST_LINE
                s5_t0 = i - 1
                s5_imax = i if ubi >= float(u_bar[i - 1]) else (i - 1)
                s5_utmax = max(uti, float(u_tilde[i - 1]))
                s5_ubmax = max(ubi, float(u_bar[i - 1]))
                s5_mapk = max(mai, float(s_ma[i - 1]))
                state[i] = _S5_POST_LINE
                imax_arr[i] = s5_imax
                continue
            _reset()

        if cur_st == _S0_IDLE:
            if ubi <= thr_ub0:
                continue
            cur_st = _S1_IMPULSE
            i_t0 = i
            while i_t0 > min_hist and (i - i_t0) < max_up and np.isfinite(u_bar[i_t0 - 1]) and float(u_bar[i_t0 - 1]) > thr_ub0:
                i_t0 -= 1
            ma_t0 = float(s_ma[i_t0])
            seg_ub = u_bar[i_t0 : i + 1]
            i_max = i_t0 + int(np.nanargmax(seg_ub))
            ub_max = float(u_bar[i_max])
            ut_max = float(np.nanmax(u_tilde[i_t0 : i + 1]))
            i_mapk = i_t0 + int(np.nanargmax(s_ma[i_t0 : i + 1]))
            ma_pk = float(s_ma[i_mapk])
            if i > i_max and ut_max >= 0.75 and ((bool(arc_opp[i]) and ubi < 0.70 * ub_max) or ubi < 0.60 * ub_max):
                cur_st = _S2_DECEL
                seg_a = u_bar[i_max + 1 : i + 1]
                i_min = i_max + 1 + int(np.nanargmin(seg_a))
                ub_min = float(u_bar[i_min])
                ma_dip = float(np.nanmin(s_ma[i_mapk : i + 1]))
            else:
                state[i] = _S1_IMPULSE
                imax_arr[i] = i_max
                continue

        elif cur_st == _S1_IMPULSE:
            if ubi <= -0.15 and ut_max < 0.75:
                _reset()
                continue
            if uti >= ut_max:
                ut_max = uti
            if ubi >= ub_max:
                ub_max = ubi
                i_max = i
                if (i_max - i_t0) > max_up:
                    i_t0 = i_max - max_up
                    ma_t0 = float(s_ma[i_t0])
            if mai >= ma_pk:
                ma_pk = mai
            ub_prev = float(u_bar[i - 1])
            if i > i_max and ut_max >= 0.75 and ubi < ub_prev and ((bool(arc_opp[i]) and ubi < 0.70 * ub_max) or ubi < 0.60 * ub_max):
                cur_st = _S2_DECEL
                seg_a = u_bar[i_max + 1 : i + 1]
                i_min = i_max + 1 + int(np.nanargmin(seg_a))
                ub_min = float(u_bar[i_min])
                i_mapk = i_t0 + int(np.nanargmax(s_ma[i_t0 : i + 1]))
                ma_pk = float(s_ma[i_mapk])
                ma_dip = float(np.nanmin(s_ma[i_mapk : i + 1]))
            else:
                if (i - i_max) > d_max and ut_max < 0.75:
                    _reset()
                else:
                    state[i] = _S1_IMPULSE
                    imax_arr[i] = i_max
                continue

        if cur_st in (_S2_DECEL, _S3_PRE_TURN):
            if uti >= ut_max and ubi >= ub_max:
                ut_max = uti
                ub_max = ubi
                i_max = i
                ma_pk = max(ma_pk, mai)
                cur_st = _S1_IMPULSE
                state[i] = _S1_IMPULSE
                imax_arr[i] = i_max
                continue
            if uti > ut_max:
                ut_max = uti
            if mai >= ma_pk:
                ma_pk = mai
                ma_dip = mai
            elif mai < ma_dip:
                ma_dip = mai
            if ubi <= ub_min:
                ub_min = ubi
                i_min = i

            rho_v = ub_min / max(ub_max, 1e-12)
            ma_gain = ma_pk - ma_t0
            ma_drop = ma_pk - ma_dip
            ma_ret = max(0.0, ma_drop / max(ma_gain, 1e-12))
            dn_bars = i_min - i_max
            re_bars = i - i_min
            tot_bars = i - i_t0

            # Finite-window variance retrace cap `0.35 + 1/p` (`p=5 -> 0.55, p=10 -> 0.45, p=35 -> 0.38`)
            ret_cap = 0.35 + 1.0 / pf
            too_deep = (ma_gain > 0.15 * ai) and (ma_drop >= 0.25 * ai) and (ma_ret >= ret_cap)
            if rho_v < -0.65 or too_deep or dn_bars > d_max or tot_bars > tot_max or re_bars > r_max:
                _reset()
                continue

            imax_arr[i] = i_max
            imin_arr[i] = i_min
            echo_bad = (ci < mai) and (ci <= float(s_c[i_min]))
            bending = (ubi > float(u_bar[i - 1])) or bool(arc_same[i]) or (ali >= 0.0)
            if (
                1 <= re_bars <= r_max
                and d_min <= dn_bars <= d_max
                and tot_min <= tot_bars <= tot_max
                and rho_v <= 0.25
                and ma_gain > 0.12 * ai
                and ui > 0.004
                and ubi > 0.02
                and (ubi - ub_min) >= 0.12
                and bending
                and (not echo_bad)
            ):
                cur_st = _S4_CONFIRM
                state[i] = _S4_CONFIRM
                continue

            if re_bars >= 1 and dn_bars >= max(1, d_min - 1) and rho_v <= 0.25 and (bool(arc_same[i]) or ubi > ub_min + 0.03):
                cur_st = _S3_PRE_TURN
                state[i] = _S3_PRE_TURN
            else:
                cur_st = _S2_DECEL
                state[i] = _S2_DECEL

    return {"state": state, "imax_idx": imax_arr, "imin_idx": imin_arr}


def _compute_c2_semivar_mask(pctx: Dict[str, Any], f_p: int, m_p: int, sgn: int) -> np.ndarray:
    """Dimensionally balanced `Run 258 C2_DownSemiVar` carrier smoothness mask."""
    n = int(pctx["n"])
    fsgn = float(sgn)
    atr = pctx["atr"]
    kf = ensure_period(pctx, f_p)
    km = ensure_period(pctx, m_p)

    uf = fsgn * kf["v_tilde"]
    vf = fsgn * kf["v"]
    vm = fsgn * km["v"]
    ma_m = km["ma_rel"]

    am_t = np.full(n, np.nan, dtype=np.float64)
    if n > 2:
        dv = np.full(n, np.nan, dtype=np.float64)
        dv[1:] = ma_m[1:] - ma_m[:-1]
        am_t[2:] = fsgn * float(m_p) * (dv[2:] - dv[1:-1]) / np.maximum(atr[2:], 1e-12)

    w_var = max(6, int(round(1.20 * float(f_p))))
    w_waist = max(3, int(round(0.60 * float(f_p))))
    mp_v = max(4, f_p // 2)

    out = np.zeros(n, dtype=bool)
    am_dn_sq = np.where(np.isfinite(am_t), np.minimum(0.0, am_t) ** 2, np.nan)
    vf_lt_vm = np.where(np.isfinite(vf) & np.isfinite(vm), (vf < vm).astype(np.float64), np.nan)

    for i in range(max(m_p + 3, w_var), n):
        s_uf = uf[i - w_var + 1 : i + 1]
        v_uf = s_uf[np.isfinite(s_uf)]
        s_am = am_dn_sq[i - w_var + 1 : i + 1]
        v_am = s_am[np.isfinite(s_am)]
        s_pc = vf_lt_vm[max(0, i - w_waist) : i]
        v_pc = s_pc[np.isfinite(s_pc)]
        if len(v_uf) < mp_v or len(v_am) < mp_v or len(v_pc) < 2:
            continue
        mu = float(np.mean(v_uf))
        f_var = float(np.mean((v_uf - mu) ** 2))
        m_semi = float(np.mean(v_am))
        p_cnt = float(np.sum(v_pc))
        if f_var >= 0.40 * max(m_semi, 1e-8) and p_cnt >= 1.0:
            out[i] = True
    return out


def precompute_scurve_evo3_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    pairs: Sequence[Tuple[int, int]] = EVO3_PAIRS,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_box_ctx: Optional[Dict[str, Any]] = None,
    shared_sac_ctx: Optional[Dict[str, Any]] = None,
    shared_tyv_ctx: Optional[Dict[str, Any]] = None,
    shared_wqp_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute shared `p0`-shifted primitives, `S-FSM v2`, `C2_DownSemiVar`, and `Run 260` shield."""
    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(
            opens, highs, lows, closes, periods=(3, 5, 10, 20, 35, 50, 60, 120)
        )
    )
    for p in (3, 5, 10, 20, 35, 50, 60):
        ensure_period(pctx, p)

    bctx = (
        shared_box_ctx
        if shared_box_ctx is not None
        else precompute_box_ma_comp_context(opens, highs, lows, closes, shared_prim_ctx=pctx)
    )
    is_coil = scan_box_ma_comp(bctx, formulation="F2_ConvergingRope_ClearBreak")["is_active_coil"]

    sac_ctx = (
        shared_sac_ctx
        if shared_sac_ctx is not None
        else precompute_seq_arc_cascade_context(
            opens, highs, lows, closes, shared_prim_ctx=pctx, shared_box_ctx=bctx
        )
    )
    tyv_ctx = (
        shared_tyv_ctx
        if shared_tyv_ctx is not None
        else precompute_trend_youth_vigor_context(
            opens, highs, lows, closes, shared_prim_ctx=pctx, shared_box_ctx=bctx
        )
    )
    wqp_ctx = (
        shared_wqp_ctx
        if shared_wqp_ctx is not None
        else precompute_window_queue_pinch_context(opens, highs, lows, closes, shared_prim_ctx=pctx)
    )

    sfsm_v2: Dict[Tuple[int, int], Dict[str, np.ndarray]] = {}
    for p in {3, 5, 10, 20, 35, 50}:
        if p >= 5:
            for sd in (1, -1):
                sfsm_v2[(sd, p)] = _scan_s_fsm_v2(pctx, p, sd)

    c2_cache: Dict[Tuple[int, int, int], np.ndarray] = {}
    for f_p, m_p in pairs:
        for sd in (1, -1):
            c2_cache[(sd, int(f_p), int(m_p))] = _compute_c2_semivar_mask(pctx, int(f_p), int(m_p), sd)

    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "pairs": tuple((int(a), int(b)) for a, b in pairs),
        "prim_ctx": pctx,
        "box_ctx": bctx,
        "is_coil": is_coil,
        "sac_ctx": sac_ctx,
        "tyv_ctx": tyv_ctx,
        "wqp_ctx": wqp_ctx,
        "sfsm_v2": sfsm_v2,
        "c2_cache": c2_cache,
    }


def scan_scurve_evo3_entries(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    tick: float,
    formulation: str = EVO3_F3_SHIELDED_HIGHWR,
    min_stop_ticks: float = 8.0,
    max_stop_atr: float = 2.80,
    enforce_youth_cap: bool = True,
    apply_wqp_veto: bool = True,
) -> List[Dict[str, Any]]:
    """Scan causal `scurve_evo3` entries across `(5,10), (10,20), (20,35), (35,50)`."""
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_EVO3_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")

    pctx = ctx["prim_ctx"]
    n = int(pctx["n"])
    if n < 66:
        return []

    fsgn = float(sgn)
    p0 = float(pctx["p0"])
    o_s = fsgn * pctx["o_rel"]
    h_s = pctx["h_rel"] if sgn == 1 else -pctx["l_rel"]
    l_s = pctx["l_rel"] if sgn == 1 else -pctx["h_rel"]
    c_s = fsgn * pctx["c_rel"]
    atr = pctx["atr"]
    is_coil = ctx["is_coil"]

    m3 = fsgn * ensure_period(pctx, 3)["ma_rel"]
    u3 = fsgn * ensure_period(pctx, 3)["v_tilde"]

    sac_mask = scan_seq_arc_cascade_for_side(
        ctx["sac_ctx"], sgn, formulation=SAC_F2_ORDERED_FAN_NOCOIL
    )["is_wave12_cascade"]
    tyv_fm = TYV_F2_YOUTHDIP1_VIGOR if enforce_youth_cap else TYV_F1_HOLDSPINE_ANYAGE
    tyv35 = scan_trend_youth_vigor_for_side(
        ctx["tyv_ctx"], sgn, scale=POOL_35_50_60, formulation=tyv_fm
    )["is_youth_vigor"]
    tyv20 = scan_trend_youth_vigor_for_side(
        ctx["tyv_ctx"], sgn, scale=POOL_20_35_50, formulation=tyv_fm
    )["is_youth_vigor"]
    wqp5 = scan_window_queue_pinch_for_side(
        ctx["wqp_ctx"], sgn, pair=PAIR_5_10, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2
    )["is_exhausted"]
    wqp10 = scan_window_queue_pinch_for_side(
        ctx["wqp_ctx"], sgn, pair=PAIR_10_20, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2
    )["is_exhausted"]

    raw_by_j: Dict[int, Dict[str, Any]] = {}

    for f_p, m_p in ctx["pairs"]:
        sf = ctx["sfsm_v2"][(sgn, f_p)]
        st_f = sf["state"]
        imax_f = sf["imax_idx"]
        c2_ok = ctx["c2_cache"][(sgn, f_p, m_p)]
        tau_c = _corridor_tau(f_p, m_p)

        mf = fsgn * ensure_period(pctx, f_p)["ma_rel"]
        mm = fsgn * ensure_period(pctx, m_p)["ma_rel"]
        um_bar = fsgn * ensure_period(pctx, m_p)["v_bar"]

        v_p = VANGUARD_MAP[f_p]
        mv = fsgn * ensure_period(pctx, v_p)["ma_rel"]
        uv = fsgn * ensure_period(pctx, v_p)["v_tilde"]
        st_v = ctx["sfsm_v2"][(sgn, v_p)]["state"] if v_p >= 5 else None

        for j in range(max(m_p + 6, 30), n):
            aj = float(atr[j])
            if not (np.isfinite(aj) and aj > 1e-12 and np.isfinite(mm[j]) and np.isfinite(um_bar[j])):
                continue
            eps = 1e-7 * aj

            # Carrier m must be trending positively and corridor not deeply inverted
            if float(um_bar[j]) <= 0.02:
                continue
            if (float(mf[j]) - float(mm[j])) / (aj * tau_c) <= -0.35:
                continue

            oj, hj, lj, cj = float(o_s[j]), float(h_s[j]), float(l_s[j]), float(c_s[j])
            rng = hj - lj
            body = cj - oj
            if rng <= eps or body <= eps or cj <= float(mf[j]) + eps:
                continue
            p_dir = (cj - lj) / max(rng, 1e-12)

            st_now = int(st_f[j])
            is_s4 = st_now == _S4_CONFIRM
            is_s3_goodk = (
                (st_now == _S3_PRE_TURN)
                and (body >= 0.45 * aj)
                and (p_dir >= 0.70)
                and (float(u3[j]) > 0.0)
            )
            if not (is_s4 or is_s3_goodk):
                continue

            # Scale-matched Vanguard check (`12e02dbb` law)
            if f_p == 5:
                vang_ok = (
                    (body >= 0.25 * aj)
                    and (p_dir >= 0.65)
                    and (float(u3[j]) > 0.0)
                    and ((float(u3[j]) > float(u3[j - 1]) - 1e-6) or (float(m3[j]) > float(mf[j]) + eps))
                )
            else:
                assert st_v is not None
                v_led = int(st_v[j]) in (_S3_PRE_TURN, _S4_CONFIRM, _S5_POST_LINE) or (
                    int(st_v[j - 1]) == _S4_CONFIRM
                )
                v_catch = (float(uv[j]) > 0.0) and (cj > float(mv[j]) + eps) and (p_dir >= 0.65)
                vang_ok = (v_led or v_catch) and (p_dir >= 0.60)
            if not vang_ok:
                continue

            if formulation in (EVO3_F2_C2_NOCOIL, EVO3_F3_SHIELDED_HIGHWR):
                if (not bool(c2_ok[j])) or bool(is_coil[j]):
                    continue

            if formulation == EVO3_F3_SHIELDED_HIGHWR:
                bg_ok = bool(sac_mask[j] or tyv35[j] or tyv20[j])
                veto = bool(apply_wqp_veto and (wqp5[j] or wqp10[j]))
                if (not bg_ok) or veto:
                    continue

            # Causal pullback trough stop since `imax_idx` (capped to recent `f_p + 2` window)
            im_i = int(imax_f[j])
            pb_lo_i = max(0, im_i if im_i >= 0 else (j - f_p), j - (f_p + 2))
            sl_anchor = float(np.min(l_s[pb_lo_i : j + 1]))
            stop_dist = (cj - sl_anchor) + float(tick)
            stop_ticks = stop_dist / max(float(tick), 1e-12)
            stop_atr = stop_dist / aj
            if stop_ticks < float(min_stop_ticks) - 1e-9 or stop_atr > float(max_stop_atr) + 1e-9:
                continue

            prev = raw_by_j.get(j)
            # Prefer larger carrier `m_p` when two scales co-fire on the exact same bar `j`
            if prev is None or m_p > prev["_m_p"]:
                entry_real = p0 + fsgn * cj
                sl_real = entry_real - fsgn * stop_dist
                raw_by_j[j] = {
                    "j": int(j),
                    "side": int(sgn),
                    "scale": f"{f_p}_{m_p}",
                    "branch": f"EVO3_{f_p}_{m_p}",
                    "formulation": formulation,
                    "entry_p": float(entry_real),
                    "sl_p": float(sl_real),
                    "risk": float(stop_dist),
                    "stop_ticks": round(float(stop_ticks), 3),
                    "stop_atr": round(float(stop_atr), 4),
                    "sac_active": bool(sac_mask[j]),
                    "tyv_active": bool(tyv35[j] or tyv20[j]),
                    "_m_p": m_p,
                }

    out: List[Dict[str, Any]] = []
    last_j = -999
    for j in sorted(raw_by_j.keys()):
        if j - last_j < 4:
            continue
        item = dict(raw_by_j[j])
        item.pop("_m_p", None)
        out.append(item)
        last_j = j
    return out


ENTRY_FN = scan_scurve_evo3_entries
