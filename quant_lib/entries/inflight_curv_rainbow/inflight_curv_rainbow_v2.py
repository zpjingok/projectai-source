r"""In-Flight Positive-Slope Curvature Re-Acceleration & Grand-Rainbow Micro-Pause Entry v2
(`inflight_curv_rainbow_v2.py` · `D-72 / D-75 / D-78 / D-80`).

Evolves `inflight_curv_rainbow_v1.py` (`43b4c1fa1e69`, kept 100% frozen) to resolve the Class I
`WQP(5, 10)` false veto on virgin Wave-0 pullbacks (`TYV dip_ord == 0` + `20-35` orbit + `10-20-35`
fan) and `SAC` overarching `MA35` dome omission exposed by `STR-V2-0012/S-0790`
(`KQ.i@CZCE.SH 5m 1796205000` short `C=1594.0, SL=1603.0`):
  - Mounts `seq_arc_cascade_v2` (`SAC2_F2`) + `trend_youth_vigor_v1` + `window_queue_pinch_v2`
    (`WQP2_F2` with `carrier_pair=None`: exempts `WQP(5, 10)` under `TYV dip_ord == 0` virgin
    vigor + `10-20-35` fan + healthy `WQP(10, 20)`, while still vetoing `dip_ord >= 1` terminal
    wobbles such as `SHFE.br 10m 1793703000`).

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

from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context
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

VERSION = "2.0.0-inflight-curv-rainbow-virgin0"

ICR_V2_F1_ZC510_SUBVALLEY = "ICR_V2_F1_ZC510_SubValley"
ICR_V2_F2_UNION_GOODK = "ICR_V2_F2_Union_ZC510_B3B_GoodK"
ICR_V2_F3_SHIELDED_HIGHWR = "ICR_V2_F3_Shielded_Wave12Youth"
ALL_ICR_V2_FORMULATIONS: Tuple[str, ...] = (
    ICR_V2_F1_ZC510_SUBVALLEY,
    ICR_V2_F2_UNION_GOODK,
    ICR_V2_F3_SHIELDED_HIGHWR,
)


def precompute_inflight_curv_rainbow_v2_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_box_ctx: Optional[Dict[str, Any]] = None,
    shared_sac_v2_ctx: Optional[Dict[str, Any]] = None,
    shared_tyv_ctx: Optional[Dict[str, Any]] = None,
    shared_wqp_v2_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute shared `p0`-shifted primitives and `v2` 3-regime shield contexts."""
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
    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "prim_ctx": pctx,
        "box_ctx": bctx,
        "sac_v2_ctx": sac2_ctx,
        "tyv_ctx": tyv_ctx,
        "wqp_v2_ctx": wqp2_ctx,
    }


def scan_inflight_curv_rainbow_v2_entries(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    tick: float,
    formulation: str = ICR_V2_F3_SHIELDED_HIGHWR,
    min_stop_ticks: float = 8.0,
    max_stop_atr: float = 2.50,
    enforce_youth_cap: bool = True,
    apply_wqp_veto: bool = True,
    sac_formulation: str = SAC2_F2_DUAL_DOME35_FAN,
    wqp_formulation: str = WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
) -> List[Dict[str, Any]]:
    """Scan causal `inflight_curv_rainbow_v2` entries for `sgn in {+1, -1}`."""
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_ICR_V2_FORMULATIONS:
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

    m3 = fsgn * ensure_period(pctx, 3)["ma_rel"]
    m5 = fsgn * ensure_period(pctx, 5)["ma_rel"]
    m10 = fsgn * ensure_period(pctx, 10)["ma_rel"]
    m20 = fsgn * ensure_period(pctx, 20)["ma_rel"]
    m35 = fsgn * ensure_period(pctx, 35)["ma_rel"]
    m50 = fsgn * ensure_period(pctx, 50)["ma_rel"]
    m60 = fsgn * ensure_period(pctx, 60)["ma_rel"]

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
    wqp_d = scan_wqp_veto_v2_for_side(
        ctx["wqp_v2_ctx"], sgn, carrier_pair=None, formulation=wqp_formulation
    )
    wqp_veto_arr = wqp_d["is_vetoed"]

    out: List[Dict[str, Any]] = []

    in_zc = False
    pk_g = 0.0
    saw_shrink = False
    saw_touch = False
    zc_fired = False
    sub_c = np.inf
    recovered_above_m5 = False

    rb_active = False
    rb_below = False
    rb_low = np.inf

    for j in range(65, n):
        aj = float(atr[j])
        if not (np.isfinite(aj) and aj > 1e-12 and np.isfinite(m60[j]) and np.isfinite(m5[j - 2])):
            in_zc = False
            rb_active = False
            continue

        eps = 1e-7 * aj
        oj, hj, lj, cj = float(o_s[j]), float(h_s[j]), float(l_s[j]), float(c_s[j])
        m3j, m5j, m10j, m20j = float(m3[j]), float(m5[j]), float(m10[j]), float(m20[j])
        m35j, m50j, m60j = float(m35[j]), float(m50[j]), float(m60[j])

        zc_trig = False
        zc_sl_rel = np.nan
        if m5j - m10j <= eps:
            in_zc = False
        else:
            g5_10 = m5j - m10j
            g5_10_p = float(m5[j - 1]) - float(m10[j - 1])
            if not in_zc:
                in_zc = True
                pk_g = g5_10
                saw_shrink = False
                saw_touch = lj <= m5j + eps
                zc_fired = False
                sub_c = lj
                recovered_above_m5 = cj > m5j + eps
            else:
                if (g5_10 > pk_g + eps) or (zc_fired and g5_10 > g5_10_p + eps):
                    pk_g = g5_10
                    saw_shrink = False
                    saw_touch = lj <= m5j + eps
                    zc_fired = False
                    sub_c = lj
                    recovered_above_m5 = cj > m5j + eps
                else:
                    if recovered_above_m5 and ((cj <= m5j + eps) or (cj < oj - eps and lj <= m5j + eps)):
                        sub_c = lj
                        recovered_above_m5 = False
                    else:
                        if lj < sub_c:
                            sub_c = lj
                        if cj > m5j + eps and lj > m5j + eps:
                            recovered_above_m5 = True
                    if g5_10 < g5_10_p - eps:
                        saw_shrink = True
                    if lj <= m5j + eps:
                        saw_touch = True

                g10_20 = m10j - m20j
                g10_20_p = float(m10[j - 1]) - float(m20[j - 1])
                carrier_ok = (
                    (m10j - m20j > eps)
                    and (m10j - float(m10[j - 1]) > eps)
                    and (m20j - float(m20[j - 1]) > eps)
                    and (g10_20 - g10_20_p > eps)
                )
                dm3 = m3j - float(m3[j - 1])
                dm5 = m5j - float(m5[j - 1])
                dm5_p = float(m5[j - 1]) - float(m5[j - 2])
                if (
                    carrier_ok
                    and (not zc_fired)
                    and saw_shrink
                    and saw_touch
                    and (cj - oj > eps)
                    and (cj - m5j > eps)
                    and (dm3 > eps)
                    and (dm5 > eps)
                    and (dm5 - dm5_p > eps)
                ):
                    zc_trig = True
                    zc_fired = True
                    zc_sl_rel = min(sub_c, lj)

        b3b_trig = False
        b3b_sl_rel = np.nan
        chain_rb = (
            (m5j - m10j > eps)
            and (m10j - m20j > eps)
            and (m20j - m35j > eps)
            and (m35j - m50j > eps)
            and (m3j - m10j >= -eps)
        )
        slopes_rb = (
            (m10j - float(m10[j - 1]) > eps)
            and (m20j - float(m20[j - 1]) > eps)
            and (m35j - float(m35[j - 1]) > eps)
            and (m50j - float(m50[j - 1]) > eps)
            and (m60j - float(m60[j - 1]) > eps)
            and (cj - m35j > eps)
        )
        if not (chain_rb and slopes_rb):
            rb_active = False
            rb_below = False
        else:
            if (lj <= m5j + eps) or (m3j < m5j - eps):
                if not rb_active:
                    rb_active = True
                    rb_low = lj
                    rb_below = (cj <= m5j + eps) or (lj < m5j - eps)
                else:
                    rb_low = min(rb_low, lj)
                    if (cj <= m5j + eps) or (lj < m5j - eps):
                        rb_below = True
            dm5 = m5j - float(m5[j - 1])
            dm5_p = float(m5[j - 1]) - float(m5[j - 2])
            dm10 = m10j - float(m10[j - 1])
            dm10_p = float(m10[j - 1]) - float(m10[j - 2])
            pierce = (lj <= m5j + eps and cj > m5j + eps) or (
                m3j > m5j + eps and float(m3[j - 1]) <= float(m5[j - 1]) + eps
            )
            body = cj - oj
            adv_wick = min(oj, cj) - lj
            if (
                rb_active
                and rb_below
                and (body > eps)
                and (body > adv_wick + eps)
                and (cj > m5j + eps)
                and pierce
                and (dm5 > max(0.0, dm5_p) + eps)
                and (dm10 > max(0.0, dm10_p) + eps)
            ):
                b3b_trig = True
                b3b_sl_rel = min(rb_low, lj)
                rb_active = False
                rb_below = False

        if formulation == ICR_V2_F1_ZC510_SUBVALLEY:
            if not zc_trig:
                continue
            branch = "ZC510"
            sl_anchor = zc_sl_rel
        else:
            if not (zc_trig or b3b_trig):
                continue
            rng = hj - lj
            body = cj - oj
            pb_wick = min(oj, cj) - lj
            if not (rng > eps and body > pb_wick + eps):
                continue
            if zc_trig and b3b_trig:
                branch = "ZC510+B3B"
                sl_anchor = min(zc_sl_rel, b3b_sl_rel)
            elif zc_trig:
                branch = "ZC510"
                sl_anchor = zc_sl_rel
            else:
                branch = "B3B"
                sl_anchor = b3b_sl_rel

            if formulation == ICR_V2_F3_SHIELDED_HIGHWR:
                bg_ok = bool(sac_mask[j] or tyv35[j] or tyv20[j])
                veto = bool(apply_wqp_veto and wqp_veto_arr[j])
                if (not bg_ok) or veto:
                    continue

        stop_dist = (cj - sl_anchor) + float(tick)
        stop_ticks = stop_dist / max(float(tick), 1e-12)
        stop_atr = stop_dist / aj
        if stop_ticks < float(min_stop_ticks) - 1e-9 or stop_atr > float(max_stop_atr) + 1e-9:
            continue

        entry_real = p0 + fsgn * cj
        sl_real = entry_real - fsgn * stop_dist
        out.append(
            {
                "j": int(j),
                "side": int(sgn),
                "scale": "5_10",
                "scale_f": 5,
                "scale_m": 10,
                "branch": branch,
                "formulation": formulation,
                "entry_p": float(entry_real),
                "sl_p": float(sl_real),
                "risk": float(stop_dist),
                "stop_ticks": round(float(stop_ticks), 3),
                "stop_atr": round(float(stop_atr), 4),
                "sac_active": bool(sac_mask[j]),
                "tyv_active": bool(tyv35[j] or tyv20[j]),
                "wqp_vetoed": bool(wqp_veto_arr[j]),
            }
        )
    return out


ENTRY_FN = scan_inflight_curv_rainbow_v2_entries
