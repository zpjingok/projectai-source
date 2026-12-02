r"""Multi-Scale Pure-SMA S-Curve Evolved v3 Entry — v2 Decoupled Carrier Shield
(`scurve_evo3_v2.py` · `D-72 / D-75 / D-78 / D-80`).

Evolves `scurve_evo3_v1.py` (`698a1ef267d0`, kept 100% frozen) to fix the Class I `WQP(f, m)`
same-scale waist-pinch self-lock and `SAC` overarching `MA35` dome omission exposed by
`STR-V2-0012/S-0790` (`KQ.i@CZCE.SH 5m 1796205000` short `C=1594.0`):
  1. Reuses `_scan_s_fsm_v2` and `_compute_c2_semivar_mask` from `scurve_evo3_v1` with zero change
     to `F1` (`EVO3_V2_F1_TWOMA_GOODK`) and `F2` (`EVO3_V2_F2_C2_NOCOIL`).
  2. Upgrades `EVO3_V2_F3_SHIELDED_HIGHWR` to mount:
     - `seq_arc_cascade_v2` (`SAC2_F2`: both inner-first `20->35->50` and overarching `MA35` dome +
       `10-20-35` co-directional arc fan);
     - `trend_youth_vigor_v1` (`TYV_F2` on `<=60m` / `TYV_F1` on `>60m`);
     - `window_queue_pinch_v2` (`WQP2_F2` with `carrier_pair=(f_p, m_p)`): `(5, 10)` S-curve checks
       ONLY outer carrier `WQP(10, 20)` (never self-locking on `(5, 10)` waist pinch!), `(10, 20)`
       checks outer carrier `WQP(20, 35)`, and `(20, 35)/(35, 50)` are unvetoed by micro-WQP.

Hard Constitutional Locks (`AGENTS.md` & `D-72 / D-75 / D-78 / D-80`):
  - Pure `entries/` module: ZERO hardcoded exit, ZERO `exits/` imports, ZERO `pandas`, ZERO
    calendar-time/gap filters (`D-75`).
  - Origin-shifted `p0 = C_0` coordinates: bit-exact affine mirror symmetry (`P' = K - P`,
    `sgn -> -sgn`), positive scale invariance (`P' = alpha * P`, `tick' = alpha * tick`), and
    strict causality (`t <= j`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from quant_lib.entries.s_curve.scurve_evo3_v1 import (
    EVO3_PAIRS,
    VANGUARD_MAP,
    _S3_PRE_TURN,
    _S4_CONFIRM,
    _S5_POST_LINE,
    _compute_c2_semivar_mask,
    _corridor_tau,
    _scan_s_fsm_v2,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (
    precompute_box_ma_comp_context,
    scan_box_ma_comp,
)
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (
    SAC2_F2_DUAL_DOME35_FAN,
    precompute_seq_arc_cascade_v2_context,
    scan_seq_arc_cascade_v2_for_side,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (
    POOL_20_35_50,
    POOL_35_50_60,
    TYV_F1_HOLDSPINE_ANYAGE,
    TYV_F2_YOUTHDIP1_VIGOR,
    precompute_trend_youth_vigor_context,
    scan_trend_youth_vigor_for_side,
)
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import (
    WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
    precompute_window_queue_pinch_v2_context,
    scan_wqp_veto_v2_for_side,
)

VERSION = "2.0.0-scurve-evo3-decoupled-wqp"

EVO3_V2_F1_TWOMA_GOODK = "EVO3_V2_F1_TwoMA_GoodK_All"
EVO3_V2_F2_C2_NOCOIL = "EVO3_V2_F2_C2SemiVar_NoCoil"
EVO3_V2_F3_SHIELDED_HIGHWR = "EVO3_V2_F3_Shielded_HighWR"
ALL_EVO3_V2_FORMULATIONS: Tuple[str, ...] = (
    EVO3_V2_F1_TWOMA_GOODK,
    EVO3_V2_F2_C2_NOCOIL,
    EVO3_V2_F3_SHIELDED_HIGHWR,
)


def precompute_scurve_evo3_v2_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    pairs: Sequence[Tuple[int, int]] = EVO3_PAIRS,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_box_ctx: Optional[Dict[str, Any]] = None,
    shared_sac_v2_ctx: Optional[Dict[str, Any]] = None,
    shared_tyv_ctx: Optional[Dict[str, Any]] = None,
    shared_wqp_v2_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute shared `p0`-shifted primitives, `S-FSM v2`, `C2_DownSemiVar`, and `v2` shield."""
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

    sac2_ctx = (
        shared_sac_v2_ctx
        if shared_sac_v2_ctx is not None
        else precompute_seq_arc_cascade_v2_context(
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
    wqp2_ctx = (
        shared_wqp_v2_ctx
        if shared_wqp_v2_ctx is not None
        else precompute_window_queue_pinch_v2_context(
            opens, highs, lows, closes, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_ctx
        )
    )

    sfsm_v2: Dict[Tuple[int, int], Dict[str, np.ndarray]] = {}
    for p in (5, 10, 20, 35, 50):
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
        "sac_v2_ctx": sac2_ctx,
        "tyv_ctx": tyv_ctx,
        "wqp_v2_ctx": wqp2_ctx,
        "sfsm_v2": sfsm_v2,
        "c2_cache": c2_cache,
    }


def scan_scurve_evo3_v2_entries(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    tick: float,
    formulation: str = EVO3_V2_F3_SHIELDED_HIGHWR,
    min_stop_ticks: float = 8.0,
    max_stop_atr: float = 2.80,
    enforce_youth_cap: bool = True,
    apply_wqp_veto: bool = True,
    sac_formulation: str = SAC2_F2_DUAL_DOME35_FAN,
    wqp_formulation: str = WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
    wqp_decouple_mode: str = "virgin_wave0",
) -> List[Dict[str, Any]]:
    """Scan causal `scurve_evo3_v2` entries (`wqp_decouple_mode`: `'virgin_wave0'` or `'uncond_carrier'`)."""
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_EVO3_V2_FORMULATIONS:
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

    sac_mask = scan_seq_arc_cascade_v2_for_side(
        ctx["sac_v2_ctx"], sgn, formulation=sac_formulation
    )["is_wave12_cascade"]
    tyv_fm = TYV_F2_YOUTHDIP1_VIGOR if enforce_youth_cap else TYV_F1_HOLDSPINE_ANYAGE
    tyv35 = scan_trend_youth_vigor_for_side(
        ctx["tyv_ctx"], sgn, scale=POOL_35_50_60, formulation=tyv_fm
    )["is_youth_vigor"]
    tyv20 = scan_trend_youth_vigor_for_side(
        ctx["tyv_ctx"], sgn, scale=POOL_20_35_50, formulation=tyv_fm
    )["is_youth_vigor"]

    raw_by_j: Dict[int, Dict[str, Any]] = {}

    for f_p, m_p in ctx["pairs"]:
        sf = ctx["sfsm_v2"][(sgn, f_p)]
        st_f = sf["state"]
        imax_f = sf["imax_idx"]
        c2_ok = ctx["c2_cache"][(sgn, f_p, m_p)]
        tau_c = _corridor_tau(f_p, m_p)

        c_pair_arg = (f_p, m_p) if wqp_decouple_mode == "uncond_carrier" else None
        wqp_veto_arr = scan_wqp_veto_v2_for_side(
            ctx["wqp_v2_ctx"], sgn, carrier_pair=c_pair_arg, formulation=wqp_formulation
        )["is_vetoed"]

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

            if formulation in (EVO3_V2_F2_C2_NOCOIL, EVO3_V2_F3_SHIELDED_HIGHWR):
                if (not bool(c2_ok[j])) or bool(is_coil[j]):
                    continue

            if formulation == EVO3_V2_F3_SHIELDED_HIGHWR:
                bg_ok = bool(sac_mask[j] or tyv35[j] or tyv20[j])
                veto = bool(apply_wqp_veto and wqp_veto_arr[j])
                if (not bg_ok) or veto:
                    continue

            im_i = int(imax_f[j])
            pb_lo_i = max(0, im_i if im_i >= 0 else (j - f_p), j - (f_p + 2))
            sl_anchor = float(np.min(l_s[pb_lo_i : j + 1]))
            stop_dist = (cj - sl_anchor) + float(tick)
            stop_ticks = stop_dist / max(float(tick), 1e-12)
            stop_atr = stop_dist / aj
            if stop_ticks < float(min_stop_ticks) - 1e-9 or stop_atr > float(max_stop_atr) + 1e-9:
                continue

            prev = raw_by_j.get(j)
            if prev is None or m_p > prev["_m_p"]:
                entry_real = p0 + fsgn * cj
                sl_real = entry_real - fsgn * stop_dist
                raw_by_j[j] = {
                    "j": int(j),
                    "side": int(sgn),
                    "scale": f"{f_p}_{m_p}",
                    "scale_f": int(f_p),
                    "scale_m": int(m_p),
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


ENTRY_FN = scan_scurve_evo3_v2_entries
