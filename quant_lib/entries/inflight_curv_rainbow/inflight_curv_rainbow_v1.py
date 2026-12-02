r"""In-Flight Positive-Slope Curvature Re-Acceleration & Grand-Rainbow Micro-Pause Entry
(`inflight_curv_rainbow_v1.py` · `D-72 / D-75 / D-78 / D-80`).

Physical Phenomenon Modeled (Distilled from Legacy Shadow Winners `#4 ZC510` [`Run 154`],
`#1 NR-P1 B3B` [`Run 135`], and `#2 ZP-SubValley` [`Run 133`]; `INE.sc 5m 1796133300 +10.00R` &
`INE.sc 5m 1796037600 MFE +3.25R`):
  In strong Wave-1 / Wave-2 impulse trends, price pauses for `1..5` bars touching or piercing `MA5`
  while `MA5` decelerates slightly (`dm5` shrinks) WITHOUT dipping near or below zero (`rho_v > 0.22`).
  Standard S-curve detectors (`Evo2 / single_ma_s_fsm`) stay silent because `MA5` never forms a
  near-zero valley, whereas `ZC510_Curv` and `B3B_Rainbow` capture the exact bar where `MA5`
  curvature re-accelerates (`dm5[j] > dm5[j-1] > 0`) on a directional pro-trend candle, anchoring
  the initial stop to the fresh causal micro-subvalley `sub_C` (`Run 133`) rather than a stale
  deep trough.

Three Competing Formulations (`D-68`, zero exit coupling):
  - `ICR_F1_ZC510_SubValley`: Pure `(5,10,20)` zero-constant curvature re-acceleration (`g10_20`
    expanding, `g5_10` shrank from peak & touched `MA5`, `dm3 > 0`, `dm5 > dm5_prev > 0`, `C > O`,
    `C > MA5`) with micro-subvalley `sub_C - 1t` stop (`stop_ticks >= min_stop_ticks`, `stop_atr <= 2.5`).
  - `ICR_F2_Union_ZC510_B3B_GoodK`: `ICR_F1 ∪ B3B_Rainbow` (`5>10>20>35>50`, `MA3 >= MA10`, shallow
    touch of `MA5` followed by `dm5` & `dm10` dual re-acceleration) + clean candle filter
    (`body > adverse_wick` & `P_dir >= 0.62`).
  - `ICR_F3_Shielded_Wave12Youth` (Main High-WR): `ICR_F2` mounted on `Run 260` Shared Regime Shield:
    requires `(SAC_F2 sequential 20->35->50 arc) OR (TYV_F2 youth vigor on <=60m / TYV_F1 firm spine
    on >60m)` AND `(~WQP_F2 window-queue-pinch veto when apply_wqp_veto=True)`.

Hard Constitutional Locks (`AGENTS.md` & `D-72 / D-75 / D-78 / D-80`):
  - Pure `entries/` module: ZERO hardcoded exit / take-profit / trailing logic, ZERO `exits/`
    imports, ZERO `pandas`, ZERO calendar-time/gap filters (`D-75`).
  - Origin-shifted `p0 = C_0` coordinates: bit-exact affine mirror symmetry (`P' = K - P`,
    `sgn -> -sgn`), positive scale invariance (`P' = alpha * P`, `tick' = alpha * tick`), and
    strict causality (`t <= j`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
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

VERSION = "1.0.0-inflight-curv-rainbow"

ICR_F1_ZC510_SUBVALLEY = "ICR_F1_ZC510_SubValley"
ICR_F2_UNION_GOODK = "ICR_F2_Union_ZC510_B3B_GoodK"
ICR_F3_SHIELDED_HIGHWR = "ICR_F3_Shielded_Wave12Youth"
ALL_ICR_FORMULATIONS: Tuple[str, ...] = (
    ICR_F1_ZC510_SUBVALLEY,
    ICR_F2_UNION_GOODK,
    ICR_F3_SHIELDED_HIGHWR,
)


def precompute_inflight_curv_rainbow_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_box_ctx: Optional[Dict[str, Any]] = None,
    shared_sac_ctx: Optional[Dict[str, Any]] = None,
    shared_tyv_ctx: Optional[Dict[str, Any]] = None,
    shared_wqp_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute shared `p0`-shifted primitives and `Run 260` 3-regime shield contexts."""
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
    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "prim_ctx": pctx,
        "box_ctx": bctx,
        "sac_ctx": sac_ctx,
        "tyv_ctx": tyv_ctx,
        "wqp_ctx": wqp_ctx,
    }


def scan_inflight_curv_rainbow_entries(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    tick: float,
    formulation: str = ICR_F3_SHIELDED_HIGHWR,
    min_stop_ticks: float = 8.0,
    max_stop_atr: float = 2.50,
     enforce_youth_cap: bool = True,
    apply_wqp_veto: bool = True,
) -> List[Dict[str, Any]]:
    """Scan causal `inflight_curv_rainbow` entries for `sgn in {+1, -1}`."""
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_ICR_FORMULATIONS:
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

    out: List[Dict[str, Any]] = []

    # State trackers for ZC510 + SubValley (`sub_c`)
    in_zc = False
    pk_g = 0.0
    saw_shrink = False
    saw_touch = False
    zc_fired = False
    sub_c = np.inf
    recovered_above_m5 = False

    # State trackers for B3B Grand Rainbow micro-pause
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

        # --- Track 1: ZC510 + SubValley (`sub_c`) ---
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

        # --- Track 2: B3B Grand Rainbow micro-pause ---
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

        if formulation == ICR_F1_ZC510_SUBVALLEY:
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

            if formulation == ICR_F3_SHIELDED_HIGHWR:
                bg_ok = bool(sac_mask[j] or tyv35[j] or tyv20[j])
                veto = bool(apply_wqp_veto and (wqp5[j] or wqp10[j]))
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
                "branch": branch,
                "formulation": formulation,
                "entry_p": float(entry_real),
                "sl_p": float(sl_real),
                "risk": float(stop_dist),
                "stop_ticks": round(float(stop_ticks), 3),
                "stop_atr": round(float(stop_atr), 4),
                "sac_active": bool(sac_mask[j]),
                "tyv_active": bool(tyv35[j] or tyv20[j]),
                "wqp_exhausted": bool(wqp5[j] or wqp10[j]),
            }
        )
    return out


ENTRY_FN = scan_inflight_curv_rainbow_entries
