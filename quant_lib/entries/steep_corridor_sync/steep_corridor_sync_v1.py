r"""Steep Parallel Corridor Three-Line Synchronous Micro-Turn Entry
(`steep_corridor_sync_v1.py` · `D-72 / D-75 / D-78 / D-80`).

Physical Phenomenon Modeled (Purified from Legacy Shadow `#3 P-G10m_Char1v2 G1_Sync`,
`Run 69 / Run 130 / Run 141`, forward `WR 53.8%, +50.10R, MFE>=0.6R 69.2%~72.2%`;
`SHFE.sn 10m 1795516800 +8.12R / MFE +16.86R`):
  In a steep non-contracting `(10, 20, 35)` impulse corridor (`slp3_10 >= 0.32, slp5_20 >= 0.22`),
  price pauses briefly near `MA10` without forming a slow S-curve; at least `2` of `{MA3, MA5, MA10}`
  complete local slope troughs (`depth >= 0.22`) within `<= 3` bars of each other while `{MA3, MA5}`
  stay tightly compressed (`spread <= 1.00 ATR`) and a pro-trend candle closes past `{MA3, MA5}`
  with `dm3 > 0, dm5 >= 0`.

Two Legacy Shadow Bugs Fixed Cleanly (`D-68`):
  1. Eliminates toxic `G1_Min3` (`WR 15.4%~22.2%, -10.62R` in forward shadow trading) — ONLY true
     multi-MA synchronous bend (`G1_Sync`) is emitted.
  2. Fixes `_compute_single_chart_river_state` fish-tail inversion: legacy code required `MA20 > MA120`
     to label `"all_aligned_with_river"`, misclassifying fresh macro-river onset (`MA120 > MA168 > MA300`
     while `MA20` is just crossing `MA120`, e.g., `SHFE.sn 10m 1795516800`) as `"tangle"`. `SCS_F3`
     defines true macro/fresh support as `(pro_macro_120_168_300) OR (pro_50_60_rail) OR SAC_F2 OR TYV_F2`.

Three Competing Formulations (`D-68`, zero exit coupling):
  - `SCS_F1_G1Sync_NonCR`: Pure `(10,20,35)` `G1_Sync` (zero `Min3`, non-counter-river `120/168/300`,
    `2-bar` local extreme stop `>= min_stop_ticks`, `<= max_stop_atr`).
  - `SCS_F2_Char1v2_GoodK`: `SCS_F1` + `~WQP_F2` (`Char1_v2` pending dropout queue guard when
    `apply_wqp_veto=True`) + directional candle close lock `P_dir >= 0.68`.
  - `SCS_F3_ProRailOrYouth_HighWR` (Main High-WR): `SCS_F2` + true pro-trend support
    (`pro_macro_120_168_300` OR `(g_50_60 > 0 & v_60 > 0)` OR `SAC_F2` OR `TYV_F2`).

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

VERSION = "1.0.0-steep-corridor-sync"

SCS_F1_G1SYNC_NONCR = "SCS_F1_G1Sync_NonCR"
SCS_F2_CHAR1V2_GOODK = "SCS_F2_Char1v2_GoodK"
SCS_F3_PRORAIL_HIGHWR = "SCS_F3_ProRailOrYouth_HighWR"
ALL_SCS_FORMULATIONS: Tuple[str, ...] = (
    SCS_F1_G1SYNC_NONCR,
    SCS_F2_CHAR1V2_GOODK,
    SCS_F3_PRORAIL_HIGHWR,
)


def _local_bend_s(ma_dir: np.ndarray, idx: int, eps: float, lookback: int = 6) -> Optional[Tuple[int, float]]:
    if idx < lookback + 1:
        return None
    seg = ma_dir[idx - lookback - 1 : idx + 1]
    if not np.all(np.isfinite(seg)):
        return None
    slopes = np.diff(seg)
    past = slopes[:-1]
    k = int(np.argmin(past))
    trough = float(past[k])
    pace = float(np.max(slopes[: k + 1]))
    s_last = float(slopes[-1])
    if s_last <= trough + eps or s_last <= eps or pace <= eps or trough >= pace - eps:
        return None
    ago = lookback - k
    depth = max(0.0, min(2.0, 1.0 - trough / pace))
    return ago, depth


def _check_sync_3_5_10(m3: np.ndarray, m5: np.ndarray, m10: np.ndarray, idx: int, eps: float) -> bool:
    bends: List[Tuple[int, float]] = []
    for arr in (m3, m5, m10):
        b = _local_bend_s(arr, idx, eps, lookback=6)
        if b is not None and b[1] >= 0.22:
            bends.append(b)
    if len(bends) < 2:
        return False
    agos = [b[0] for b in bends]
    for a0 in agos:
        if sum(1 for a1 in agos if abs(a0 - a1) <= 3) >= 2:
            dm3 = float(m3[idx] - m3[idx - 1])
            dm5 = float(m5[idx] - m5[idx - 1])
            if dm3 > eps and dm5 >= -eps:
                return True
    return False


def precompute_steep_corridor_sync_context(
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
    """Precompute shared `p0`-shifted primitives (including `120, 168, 300`) and 3-regime shield."""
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


def scan_steep_corridor_sync_entries(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    tick: float,
    formulation: str = SCS_F3_PRORAIL_HIGHWR,
    min_stop_ticks: float = 8.0,
    max_stop_atr: float = 2.50,
    enforce_youth_cap: bool = True,
    apply_wqp_veto: bool = True,
) -> List[Dict[str, Any]]:
    """Scan causal `steep_corridor_sync` (`G1_Sync` purified) entries for `sgn in {+1, -1}`."""
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_SCS_FORMULATIONS:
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

        # Anti-chop cross count over last 14 bars
        cross_cnt = 0
        for k in range(max(1, j - 14), j + 1):
            dc = float(m10[k] - m20[k])
            dp = float(m10[k - 1] - m20[k - 1])
            if dc * dp <= 0.0 and (abs(dc) > eps or abs(dp) > eps):
                cross_cnt += 1
        if cross_cnt > 1:
            continue

        # Macro river state (fixing legacy MA20>MA120 fish-tail inversion!)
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

        if formulation in (SCS_F2_CHAR1V2_GOODK, SCS_F3_PRORAIL_HIGHWR):
            p_dir = (cj - lj) / max(hj - lj, 1e-12)
            if p_dir < 0.68:
                continue
            if apply_wqp_veto and bool(wqp5[j] or wqp10[j]):
                continue

        if formulation == SCS_F3_PRORAIL_HIGHWR:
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


ENTRY_FN = scan_steep_corridor_sync_entries
