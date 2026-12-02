r"""Steep Parallel Corridor Three-Line Synchronous Micro-Turn Entry v2
(`steep_corridor_sync_v2.py` · `D-72 / D-75 / D-78 / D-80`).

Evolves `steep_corridor_sync_v1.py` (`fb6cc12c54e7`, kept 100% frozen) to resolve the Class I
`WQP(5, 10)` false veto on virgin Wave-0 pullbacks (`TYV dip_ord == 0` + `20-35` orbit + `10-20-35`
fan) and `SAC` overarching `MA35` dome omission exposed by `STR-V2-0012/S-0790`
(`KQ.i@CZCE.SH 5m 1796205000` short `C=1594.0, SL=1603.0`):
  - Mounts `seq_arc_cascade_v2` (`SAC2_F2`) + `trend_youth_vigor_v1` + `window_queue_pinch_v2`
    (`WQP2_F2` with `carrier_pair=None`), rescuing `S-0790` while keeping `SHFE.br 10m 1793703000`
    (`dip_ord == 1`) 100% vetoed.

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

from quant_lib.entries.steep_corridor_sync.steep_corridor_sync_v1 import _check_sync_3_5_10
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

VERSION = "2.0.0-steep-corridor-sync-virgin0"

SCS_V2_F1_G1SYNC_NONCR = "SCS_V2_F1_G1Sync_NonCR"
SCS_V2_F2_CHAR1V2_GOODK = "SCS_V2_F2_Char1v2_GoodK"
SCS_V2_F3_PRORAIL_HIGHWR = "SCS_V2_F3_ProRailOrYouth_HighWR"
ALL_SCS_V2_FORMULATIONS: Tuple[str, ...] = (
    SCS_V2_F1_G1SYNC_NONCR,
    SCS_V2_F2_CHAR1V2_GOODK,
    SCS_V2_F3_PRORAIL_HIGHWR,
)


def precompute_steep_corridor_sync_v2_context(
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
    """Precompute shared `p0`-shifted primitives (including `120, 168, 300`) and `v2` 3-regime shield."""
    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(
            opens, highs, lows, closes, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300)
        )
    )
    for p in (3, 5, 10, 20, 35, 50, 60, 120, 168, 300):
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


def scan_steep_corridor_sync_v2_entries(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    tick: float,
    formulation: str = SCS_V2_F3_PRORAIL_HIGHWR,
    min_stop_ticks: float = 8.0,
    max_stop_atr: float = 2.50,
    enforce_youth_cap: bool = True,
    apply_wqp_veto: bool = True,
    sac_formulation: str = SAC2_F2_DUAL_DOME35_FAN,
    wqp_formulation: str = WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
) -> List[Dict[str, Any]]:
    """Scan causal `steep_corridor_sync_v2` entries for `sgn in {+1, -1}`."""
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_SCS_V2_FORMULATIONS:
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
    m120 = fsgn * ensure_period(pctx, 120)["ma_rel"]
    m168 = fsgn * ensure_period(pctx, 168)["ma_rel"]
    m300 = fsgn * ensure_period(pctx, 300)["ma_rel"]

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
    wqp_veto_arr = scan_wqp_veto_v2_for_side(
        ctx["wqp_v2_ctx"], sgn, carrier_pair=None, formulation=wqp_formulation
    )["is_vetoed"]

    out: List[Dict[str, Any]] = []
    last_emit = -999

    for j in range(65, n):
        if j - last_emit < 6:
            continue
        aj = float(atr[j])
        if not (np.isfinite(aj) and aj > 1e-12 and np.isfinite(m35[j - 5]) and np.isfinite(m10[j - 6])):
            continue

        eps = 1e-7 * aj
        oj, hj, lj, cj = float(o_s[j]), float(h_s[j]), float(l_s[j]), float(c_s[j])
        if cj - oj <= eps or hj - lj <= eps:
            continue

        m10j, m20j, m35j = float(m10[j]), float(m20[j]), float(m35[j])
        slp3_10 = (m10j - float(m10[j - 3])) / aj
        slp5_20 = (m20j - float(m20[j - 5])) / aj
        slp5_35 = (m35j - float(m35[j - 5])) / aj
        d10_20 = (m10j - m20j) / aj
        d10_20_p3 = (float(m10[j - 3]) - float(m20[j - 3])) / aj

        if d10_20 <= 0.12 or slp3_10 < 0.32 or slp5_20 < 0.22:
            continue
        if d10_20 < d10_20_p3 - 0.05:
            continue

        c2_aligned = (m20j - m35j >= -eps) and (slp5_35 >= -0.05)
        if (not c2_aligned) and not (slp3_10 >= 0.45 and slp5_20 >= 0.25):
            continue

        cross_cnt = 0
        for k in range(max(1, j - 14), j + 1):
            dc = float(m10[k] - m20[k])
            dp = float(m10[k - 1] - m20[k - 1])
            if dc * dp <= 0.0 and (abs(dc) > eps or abs(dp) > eps):
                cross_cnt += 1
        if cross_cnt > 1:
            continue

        has_macro = np.isfinite(m120[j]) and np.isfinite(m168[j]) and np.isfinite(m300[j]) and np.isfinite(m120[j - 3])
        counter_river = False
        pro_macro_river = False
        if has_macro:
            s120 = (float(m120[j]) - float(m120[j - 3])) / aj
            con_order = (m120[j] < m168[j] - eps) and (m168[j] < m300[j] - eps)
            below_river = (m20j < m120[j] - eps) or (m35j < m168[j] - eps)
            if con_order and below_river and s120 <= 0.02:
                counter_river = True
            pro_order = (m120[j] > m168[j] + eps) and (m168[j] > m300[j] + eps)
            if pro_order and s120 >= -0.02:
                pro_macro_river = True
        if counter_river:
            continue

        open_dist_10 = (oj - m10j) / aj
        close_dist_10 = (cj - m10j) / aj
        touch_ok = any(float(l_s[k] - m10[k]) <= 1.40 * aj for k in range(max(0, j - 3), j + 1))
        floor_ok = (cj - m20j >= -eps) and (lj - m20j >= -0.35 * aj)
        dist_ok = (-0.35 <= open_dist_10 <= 1.65) and (0.05 <= close_dist_10 <= 3.00)
        if not (touch_ok and floor_ok and dist_ok):
            continue

        pb_hi = max(float(m3[j]), float(m5[j]))
        pb_lo = min(float(m3[j]), float(m5[j]))
        if (pb_hi - pb_lo) / aj > 1.00 or cj < pb_hi - eps:
            continue

        if not _check_sync_3_5_10(m3, m5, m10, j, eps):
            continue

        if formulation in (SCS_V2_F2_CHAR1V2_GOODK, SCS_V2_F3_PRORAIL_HIGHWR):
            p_dir = (cj - lj) / max(hj - lj, 1e-12)
            if p_dir < 0.68:
                continue
            if apply_wqp_veto and bool(wqp_veto_arr[j]):
                continue

        if formulation == SCS_V2_F3_PRORAIL_HIGHWR:
            pro_50_60 = (
                np.isfinite(m60[j])
                and np.isfinite(m60[j - 1])
                and (float(m50[j] - m60[j]) > eps)
                and (float(m60[j] - m60[j - 1]) > eps)
            )
            support_ok = bool(pro_macro_river or pro_50_60 or sac_mask[j] or tyv35[j] or tyv20[j])
            if not support_ok:
                continue

        sl_anchor = min(lj, float(l_s[j - 1]))
        stop_dist = (cj - sl_anchor) + float(tick)
        stop_ticks = stop_dist / max(float(tick), 1e-12)
        stop_atr = stop_dist / aj
        if stop_ticks < float(min_stop_ticks) - 1e-9 or stop_atr > float(max_stop_atr) + 1e-9:
            continue

        last_emit = j
        entry_real = p0 + fsgn * cj
        sl_real = entry_real - fsgn * stop_dist
        out.append(
            {
                "j": int(j),
                "side": int(sgn),
                "scale": "10_20",
                "scale_f": 10,
                "scale_m": 20,
                "branch": "G1_Sync",
                "formulation": formulation,
                "entry_p": float(entry_real),
                "sl_p": float(sl_real),
                "risk": float(stop_dist),
                "stop_ticks": round(float(stop_ticks), 3),
                "stop_atr": round(float(stop_atr), 4),
                "pro_macro_river": bool(pro_macro_river),
                "sac_active": bool(sac_mask[j]),
                "tyv_active": bool(tyv35[j] or tyv20[j]),
            }
        )
    return out


ENTRY_FN = scan_steep_corridor_sync_v2_entries
