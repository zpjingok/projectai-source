"""Run 276 Part I: Formal Shadow Forward (26 Seats) ABCD+M 5-Bucket Microscope Distillation.

Read-only forensic microscope on `live_monitor/state/shadow_forward_archive.json` (`xch3`, 15 standard
symbols ex-SHFE.au/ag). ZERO parameter tuning on forward data, ZERO lookahead (all features strictly
computed from OHLC bars `<= j`), ZERO volume/OI, ZERO calendar-time filters (`D-75`).

Goal (`D-82`): Separate "Pure Junk Structures" (high Bucket_A InstantStop concentration, Bucket_D
FatTail retention >= 95%, negative hit net R, orthogonal to existing regimes) from "Necessary Trial
Cost" (cutting Bucket_A also kills Bucket_D).
"""
from __future__ import annotations

import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (  # noqa: E402
    precompute_box_ma_comp_context,
    scan_box_ma_comp,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v3 import (  # noqa: E402
    precompute_ma_cascade_v3_context,
    scan_ma_cascade_v3_for_side,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (  # noqa: E402
    SAC2_F2_DUAL_DOME35_FAN,
    precompute_seq_arc_cascade_v2_context,
    scan_seq_arc_cascade_v2_for_side,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (  # noqa: E402
    POOL_20_35_50,
    POOL_35_50_60,
    TYV_F2_YOUTHDIP1_VIGOR,
    precompute_trend_youth_vigor_context,
    scan_trend_youth_vigor_for_side,
)
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import (  # noqa: E402
    WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
    precompute_window_queue_pinch_v2_context,
    scan_wqp_veto_v2_for_side,
)

OUT_DIR = Path(__file__).resolve().parent
ARCHIVE_PATH = ROOT / "live_monitor" / "state" / "shadow_forward_archive.json"

EXCLUDED_PRECIOUS = ("SHFE.au", "SHFE.ag")

FEATURE_META: Dict[str, Tuple[str, str]] = {
    # Dim 1: Trend Age & Slow-MA Decel / Deduction
    "D1_SlowDecel_20_35": ("Dim1_SlowDecel", "MA20 & MA35 同步二阶降速 (v20<v20_prev & v35<v35_prev)"),
    "D1_SlowOpp_35_50": ("Dim1_SlowDecel", "MA35 & MA50 双双走平或逆向 (v35<=0 & v50<=0)"),
    "D1_RolloverCatchup_20": ("Dim1_SlowDecel", "SMA20 扣抵追价滞涨陷阱 (v20>0 但价格停滞且 C<=C[j-20])"),
    "D1_OldRun_MA20_ge40": ("Dim1_SlowDecel", "价格停留在 MA20 同侧 >=40 根 (深鱼尾老龄)"),
    # Dim 2: Climax Overextension & Adverse Wick
    "D2_Ext20_ge25A": ("Dim2_Climax", "收盘偏离 MA20 >= 2.5 ATR (高潮过伸)"),
    "D2_Ext35_ge35A": ("Dim2_Climax", "收盘偏离 MA35 >= 3.5 ATR (极度离轨)"),
    "D2_OppWick_ge05R_05A": ("Dim2_Climax", "入场棒逆向长影线 (>=50% K线振幅 且 >=0.5 ATR)"),
    "D2_ClimaxBar_ge25A": ("Dim2_Climax", "入场棒自身振幅 >= 2.5 ATR (巨棒追单)"),
    # Dim 3: Adverse MA Cap / Counter-River / Fast Overtake
    "D3_OppCap_MA50_60": ("Dim3_OppCap", "逆向 MA50/MA60 压顶/托底 (前方 0~1.5 ATR 且斜率逆向)"),
    "D3_CounterRiver_60_120": ("Dim3_OppCap", "逆 60/120 大河且收盘在 MA120 逆侧"),
    "D3_FastOvertake_M5gtM3": ("Dim3_OppCap", "快慢追尾失速 (v5>v3 且 MA3 二阶减速)"),
    "D3_OppMA20_Slope": ("Dim3_OppCap", "入场时 MA20 斜率逆向 (v20 < 0)"),
    # Dim 4: Bar Overlap, Chop & Low Directional Efficiency
    "D4_LowER10_lt025": ("Dim4_ChopER", "近 10 棒考夫曼效率比 ER10 < 0.25 (低效率拉锯)"),
    "D4_LowER20_lt020": ("Dim4_ChopER", "近 20 棒考夫曼效率比 ER20 < 0.20 (长段无方向)"),
    "D4_HighOverlap5_ge060": ("Dim4_ChopER", "近 5 棒相邻 K 线区间重叠率均值 >= 60% (K线粘连)"),
    "D4_HighWickChop5_ge060": ("Dim4_ChopER", "近 5 棒影线占比均值 >= 60% (十字星/双向影线拉锯)"),
    "D4_MACrossChop20_ge4": ("Dim4_ChopER", "近 20 棒收盘穿越 MA10 >= 4 次 (均线穿插震荡)"),
    # Dim 5: Local S/R Wall & Stop Geometry
    "D5_IntoPriorWall_40b": ("Dim5_StructSL", "收盘紧顶前 40 棒极值墙下方 0~0.5 ATR (撞双顶/双底)"),
    "D5_TightRisk_lt06A": ("Dim5_StructSL", "初始止损 < 0.60 ATR (噪音内超紧止损)"),
    "D5_WideRisk_gt22A": ("Dim5_StructSL", "初始止损 > 2.20 ATR (过宽滞后止损)"),
    "D5_LowSNR_ATRlt10t": ("Dim5_StructSL", "ATR14 < 10 ticks (低信噪比高摩擦)"),
    # Dim 6: Existing Frozen Regimes Benchmark (Orthogonality Check)
    "E0_BoxCoil": ("Dim6_Existing", "[已有] box_ma_comp_v1 未破压缩箱体"),
    "E0_WQP2_Veto": ("Dim6_Existing", "[已有] window_queue_pinch_v2 待退窗耗尽否决"),
    "E0_Not_F3_Shield": ("Dim6_Existing", "[已有] 不在现役 F3 (SAC2 | TYV) 护盾内"),
    "E0_Not_CAS3": ("Dim6_Existing", "[已有] 不在 ma_cascade_v3 级联顺势内"),
}


def _sma(arr: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(arr), np.nan, dtype=np.float64)
    if len(arr) >= w:
        cs = np.cumsum(np.insert(arr.astype(np.float64), 0, 0.0))
        out[w - 1 :] = (cs[w:] - cs[:-w]) / float(w)
    return out


def _atr14(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    n = len(c)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = h[0] - l[0]
    if n > 1:
        pc = c[:-1]
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - pc), np.abs(l[1:] - pc)))
    return _sma(tr, 14)


def assign_abcd_buckets(records: List[Dict[str, Any]]) -> None:
    """Exact `auto_xray_abcd_v1` mutually exclusive 5-bucket partition (in-place)."""
    n = len(records)
    if n == 0:
        return
    top_k = max(1, math.ceil(0.05 * n))
    order = sorted(range(n), key=lambda i: records[i]["net_2t_r"], reverse=True)
    top_set = set(order[:top_k])

    for i, rec in enumerate(records):
        r = rec["net_2t_r"]
        m = rec["mfe_r"]
        h = rec["bars_held"]
        if (r >= 4.0) or (i in top_set and r > 0.30):
            rec["bucket"] = "D_FatTail"
        elif r <= -0.80 and m < 0.50:
            rec["bucket"] = "A_InstantStop"
        elif m >= 2.50 and r <= 0.30:
            rec["bucket"] = "B_Giveback"
        elif h >= 20 and m < 1.00 and r <= 0.20:
            rec["bucket"] = "C_SlotZombie"
        else:
            rec["bucket"] = "N_Normal"


def compute_series_context(bars: List[Dict[str, Any]], sym: str, tf: str) -> Dict[str, Any]:
    o, h, l, c = bars_to_ohlc(bars)
    ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    tick = safe_tick(sym)
    atr14 = _atr14(h, l, c)
    mas = {w: _sma(c, w) for w in (3, 5, 10, 20, 35, 50, 60, 120)}

    # Precompute causal bar-level indicators (pure OHLC + pure SMA, O(N))
    n = len(c)
    rng = np.maximum(h - l, 1e-12)
    body = np.abs(c - o)
    wick_frac = (rng - body) / rng
    wick_frac_5 = _sma(wick_frac, 5)

    # Adjacent bar range overlap: intersection / union
    ov = np.zeros(n, dtype=np.float64)
    if n > 1:
        inter = np.maximum(0.0, np.minimum(h[1:], h[:-1]) - np.maximum(l[1:], l[:-1]))
        union = np.maximum(np.maximum(h[1:], h[:-1]) - np.minimum(l[1:], l[:-1]), 1e-12)
        ov[1:] = inter / union
    ov5 = _sma(ov, 5)

    # Kaufman ER10 & ER20
    abs_dc = np.zeros(n, dtype=np.float64)
    if n > 1:
        abs_dc[1:] = np.abs(c[1:] - c[:-1])
    cs_dc = np.cumsum(np.insert(abs_dc, 0, 0.0))
    er10 = np.full(n, np.nan, dtype=np.float64)
    er20 = np.full(n, np.nan, dtype=np.float64)
    if n > 10:
        den10 = cs_dc[11:] - cs_dc[1:-10]
        er10[10:] = np.where(den10 > 1e-12, np.abs(c[10:] - c[:-10]) / den10, 0.0)
    if n > 20:
        den20 = cs_dc[21:] - cs_dc[1:-20]
        er20[20:] = np.where(den20 > 1e-12, np.abs(c[20:] - c[:-20]) / den20, 0.0)

    # Close vs MA10 sign flips in last 20 bars
    sgn10 = np.where(c >= mas[10], 1, -1)
    flips = np.zeros(n, dtype=np.float64)
    if n > 1:
        flips[1:] = (sgn10[1:] != sgn10[:-1]).astype(np.float64)
    cs_fl = np.cumsum(np.insert(flips, 0, 0.0))
    flips20 = np.zeros(n, dtype=np.float64)
    if n > 20:
        flips20[20:] = cs_fl[21:] - cs_fl[1:-20]

    # Existing frozen regimes for orthogonality benchmark
    prim = precompute_ma_primitives_context(o, h, l, c)
    box_ctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=prim)
    coil = np.asarray(scan_box_ma_comp(box_ctx)["is_active_coil"], dtype=bool)

    sac_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=prim)
    tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=prim)
    wqp_ctx = precompute_window_queue_pinch_v2_context(o, h, l, c, shared_prim_ctx=prim)
    cas_ctx = precompute_ma_cascade_v3_context(o, h, l, c)

    reg_by_side = {}
    for side in (1, -1):
        sac_res = scan_seq_arc_cascade_v2_for_side(sac_ctx, side, formulation=SAC2_F2_DUAL_DOME35_FAN)
        tyv20 = scan_trend_youth_vigor_for_side(tyv_ctx, side, scale=POOL_20_35_50, formulation=TYV_F2_YOUTHDIP1_VIGOR)
        tyv35 = scan_trend_youth_vigor_for_side(tyv_ctx, side, scale=POOL_35_50_60, formulation=TYV_F2_YOUTHDIP1_VIGOR)
        wqp_res = scan_wqp_veto_v2_for_side(wqp_ctx, side, formulation=WQP2_F2_CARRIER_VIRGIN0_EXEMPT)
        cas_res = scan_ma_cascade_v3_for_side(cas_ctx, side)
        reg_by_side[side] = {
            "f3_shield": np.asarray(sac_res["is_wave12_cascade"], dtype=bool)
            | np.asarray(tyv20["is_youth_vigor"], dtype=bool)
            | np.asarray(tyv35["is_youth_vigor"], dtype=bool),
            "wqp2": np.asarray(wqp_res["is_vetoed"], dtype=bool),
            "cas3": np.asarray(cas_res["is_any_cascade_active"], dtype=bool),
        }

    return {
        "o": o, "h": h, "l": l, "c": c, "ts": ts, "tick": tick,
        "atr14": atr14, "mas": mas,
        "wick_frac_5": wick_frac_5, "ov5": ov5,
        "er10": er10, "er20": er20, "flips20": flips20,
        "coil": coil, "reg_by_side": reg_by_side,
    }


def eval_features_at_bar(ctx: Dict[str, Any], j: int, side: int, risk: float) -> Dict[str, bool]:
    o, h, l, c = ctx["o"], ctx["h"], ctx["l"], ctx["c"]
    atr = float(ctx["atr14"][j]) if (j < len(ctx["atr14"]) and np.isfinite(ctx["atr14"][j]) and ctx["atr14"][j] > 0) else 1e-9
    mas = ctx["mas"]
    s = float(side)

    def _v(w: int, idx: int) -> float:
        if idx < 1 or not (np.isfinite(mas[w][idx]) and np.isfinite(mas[w][idx - 1])):
            return np.nan
        return s * (mas[w][idx] - mas[w][idx - 1])

    v3, v3_p = _v(3, j), _v(3, j - 1)
    v5 = _v(5, j)
    v20, v20_p = _v(20, j), _v(20, j - 1)
    v35, v35_p = _v(35, j), _v(35, j - 1)
    v50 = _v(50, j)
    v60 = _v(60, j)

    # Dim 1
    d1_slow_decel = bool(np.isfinite(v20) and np.isfinite(v20_p) and np.isfinite(v35) and np.isfinite(v35_p)
                         and (v20 < v20_p) and (v35 < v35_p))
    d1_slow_opp = bool(np.isfinite(v35) and np.isfinite(v50) and (v35 <= 0.0) and (v50 <= 0.0))

    # Rollover catch-up: MA20 rising in trade direction, yet price didn't make a new 5-bar close extreme AND C_j <= C_{j-20}
    d1_rollover = False
    if j >= 20 and np.isfinite(v20) and v20 > 0.0:
        stalled = (s * c[j] < np.max(s * c[j - 5 : j]))
        ded_cliff = (s * (c[j] - c[j - 20]) <= 0.0)
        d1_rollover = bool(stalled and ded_cliff)

    # Old run on same side of MA20 >= 40 bars
    d1_old_run = False
    if j >= 40 and np.isfinite(mas[20][j - 39]):
        d1_old_run = bool(np.all(s * (c[j - 39 : j + 1] - mas[20][j - 39 : j + 1]) > 0.0))

    # Dim 2
    ext20 = s * (c[j] - mas[20][j]) / atr if np.isfinite(mas[20][j]) else np.nan
    ext35 = s * (c[j] - mas[35][j]) / atr if np.isfinite(mas[35][j]) else np.nan
    bar_rng = max(float(h[j] - l[j]), 1e-12)
    opp_wick = (h[j] - max(o[j], c[j])) if side == 1 else (min(o[j], c[j]) - l[j])
    d2_ext20 = bool(np.isfinite(ext20) and ext20 >= 2.5)
    d2_ext35 = bool(np.isfinite(ext35) and ext35 >= 3.5)
    d2_opp_wick = bool((opp_wick / bar_rng >= 0.50) and (opp_wick / atr >= 0.50))
    d2_climax_bar = bool(bar_rng / atr >= 2.5)

    # Dim 3
    d3_opp_cap = False
    for mw, mv in ((50, v50), (60, v60)):
        if np.isfinite(mas[mw][j]) and np.isfinite(mv) and mv < 0.0:
            dist = s * (mas[mw][j] - c[j]) / atr
            if 0.0 < dist <= 1.5:
                d3_opp_cap = True
                break
    d3_counter_river = bool(
        np.isfinite(mas[60][j]) and np.isfinite(mas[120][j])
        and (s * (mas[60][j] - mas[120][j]) < 0.0)
        and (s * (c[j] - mas[120][j]) < 0.0)
    )
    d3_fast_ov = bool(np.isfinite(v5) and np.isfinite(v3) and np.isfinite(v3_p) and (v5 > v3) and (v3 < v3_p))
    d3_opp_ma20 = bool(np.isfinite(v20) and v20 < 0.0)

    # Dim 4
    d4_er10 = bool(np.isfinite(ctx["er10"][j]) and ctx["er10"][j] < 0.25)
    d4_er20 = bool(np.isfinite(ctx["er20"][j]) and ctx["er20"][j] < 0.20)
    d4_ov5 = bool(np.isfinite(ctx["ov5"][j]) and ctx["ov5"][j] >= 0.60)
    d4_wick5 = bool(np.isfinite(ctx["wick_frac_5"][j]) and ctx["wick_frac_5"][j] >= 0.60)
    d4_cross20 = bool(ctx["flips20"][j] >= 4.0)

    # Dim 5
    d5_wall40 = False
    if j >= 41:
        prior_ext = float(np.max(h[j - 40 : j])) if side == 1 else float(np.min(l[j - 40 : j]))
        dist_wall = s * (prior_ext - c[j]) / atr
        d5_wall40 = bool(0.0 <= dist_wall <= 0.50)
    risk_atr = risk / atr if (risk > 0 and atr > 0) else np.nan
    d5_tight = bool(np.isfinite(risk_atr) and risk_atr < 0.60)
    d5_wide = bool(np.isfinite(risk_atr) and risk_atr > 2.20)
    d5_low_snr = bool((atr / max(ctx["tick"], 1e-9)) < 10.0)

    # Dim 6
    reg = ctx["reg_by_side"][side]
    e0_coil = bool(ctx["coil"][j])
    e0_wqp2 = bool(reg["wqp2"][j])
    e0_not_f3 = bool(not reg["f3_shield"][j])
    e0_not_cas3 = bool(not reg["cas3"][j])

    return {
        "D1_SlowDecel_20_35": d1_slow_decel,
        "D1_SlowOpp_35_50": d1_slow_opp,
        "D1_RolloverCatchup_20": d1_rollover,
        "D1_OldRun_MA20_ge40": d1_old_run,
        "D2_Ext20_ge25A": d2_ext20,
        "D2_Ext35_ge35A": d2_ext35,
        "D2_OppWick_ge05R_05A": d2_opp_wick,
        "D2_ClimaxBar_ge25A": d2_climax_bar,
        "D3_OppCap_MA50_60": d3_opp_cap,
        "D3_CounterRiver_60_120": d3_counter_river,
        "D3_FastOvertake_M5gtM3": d3_fast_ov,
        "D3_OppMA20_Slope": d3_opp_ma20,
        "D4_LowER10_lt025": d4_er10,
        "D4_LowER20_lt020": d4_er20,
        "D4_HighOverlap5_ge060": d4_ov5,
        "D4_HighWickChop5_ge060": d4_wick5,
        "D4_MACrossChop20_ge4": d4_cross20,
        "D5_IntoPriorWall_40b": d5_wall40,
        "D5_TightRisk_lt06A": d5_tight,
        "D5_WideRisk_gt22A": d5_wide,
        "D5_LowSNR_ATRlt10t": d5_low_snr,
        "E0_BoxCoil": e0_coil,
        "E0_WQP2_Veto": e0_wqp2,
        "E0_Not_F3_Shield": e0_not_f3,
        "E0_Not_CAS3": e0_not_cas3,
    }


def summarize_dataset(records: List[Dict[str, Any]], label: str) -> Dict[str, Any]:
    n = len(records)
    buckets = defaultdict(list)
    for rec in records:
        buckets[rec["bucket"]].append(rec)
    b_summary = {}
    for bk in ("A_InstantStop", "B_Giveback", "C_SlotZombie", "D_FatTail", "N_Normal"):
        arr = buckets[bk]
        b_summary[bk] = {
            "n": len(arr),
            "pct": round(100.0 * len(arr) / n, 2) if n else 0.0,
            "net_2t_r": round(sum(x["net_2t_r"] for x in arr), 2),
            "mean_2t_r": round(sum(x["net_2t_r"] for x in arr) / len(arr), 4) if arr else 0.0,
        }
    tot_a = len(buckets["A_InstantStop"])
    tot_d = len(buckets["D_FatTail"])
    tot_d_r = sum(x["net_2t_r"] for x in buckets["D_FatTail"])
    tot_r = sum(x["net_2t_r"] for x in records)

    # Feature table
    feat_rows = []
    for fname, (dim, desc) in FEATURE_META.items():
        hits = [r for r in records if r["feats"][fname]]
        n_hit = len(hits)
        if n_hit == 0:
            continue
        hit_r = sum(x["net_2t_r"] for x in hits)
        hit_a = sum(1 for x in hits if x["bucket"] == "A_InstantStop")
        hit_d = sum(1 for x in hits if x["bucket"] == "D_FatTail")
        hit_d_r = sum(x["net_2t_r"] for x in hits if x["bucket"] == "D_FatTail")

        a_cut_pct = 100.0 * hit_a / tot_a if tot_a else 0.0
        d_hit_pct = 100.0 * hit_d / tot_d if tot_d else 0.0
        d_ret_cnt_pct = 100.0 - d_hit_pct
        d_ret_r_pct = 100.0 * (tot_d_r - hit_d_r) / tot_d_r if tot_d_r > 0 else 100.0
        ad_lift = (a_cut_pct / d_hit_pct) if d_hit_pct > 0 else (99.0 if a_cut_pct > 0 else 1.0)

        # Jaccard with E0_BoxCoil and E0_Not_F3_Shield
        def _jacc(other_f: str) -> float:
            inter = sum(1 for r in records if r["feats"][fname] and r["feats"][other_f])
            union = sum(1 for r in records if r["feats"][fname] or r["feats"][other_f])
            return round(inter / union, 3) if union else 0.0

        # Split Short (3m..15m) vs MidBig (30m..1d)
        short_hits = [x for x in hits if x["tf"] in ("3m", "5m", "10m", "15m")]
        big_hits = [x for x in hits if x["tf"] not in ("3m", "5m", "10m", "15m")]
        short_r = sum(x["net_2t_r"] for x in short_hits)
        big_r = sum(x["net_2t_r"] for x in big_hits)

        if hit_r < 0 and d_ret_r_pct >= 95.0 and ad_lift >= 1.5 and n_hit >= 25:
            verdict = "PURE_JUNK_CANDIDATE"
        elif hit_r < 0 and d_ret_r_pct >= 90.0 and ad_lift >= 1.25:
            verdict = "BORDERLINE_CANDIDATE"
        elif hit_r >= 0:
            verdict = "POSITIVE_KEEP"
        else:
            verdict = "NECESSARY_TRIAL_COST"

        feat_rows.append({
            "feature": fname,
            "dim": dim,
            "desc": desc,
            "n_hit": n_hit,
            "hit_pct": round(100.0 * n_hit / n, 2),
            "hit_net_2t_r": round(hit_r, 2),
            "hit_mean_2t_r": round(hit_r / n_hit, 4),
            "a_cut_n": hit_a,
            "a_cut_pct": round(a_cut_pct, 2),
            "d_hit_n": hit_d,
            "d_ret_cnt_pct": round(d_ret_cnt_pct, 2),
            "d_ret_r_pct": round(d_ret_r_pct, 2),
            "ad_lift": round(ad_lift, 2),
            "short_hit_n": len(short_hits),
            "short_net_r": round(short_r, 2),
            "big_hit_n": len(big_hits),
            "big_net_r": round(big_r, 2),
            "jacc_coil": _jacc("E0_BoxCoil"),
            "jacc_not_f3": _jacc("E0_Not_F3_Shield"),
            "verdict": verdict,
        })

    feat_rows.sort(key=lambda x: (x["verdict"] != "PURE_JUNK_CANDIDATE", x["hit_net_2t_r"]))
    return {
        "label": label,
        "n_total": n,
        "net_2t_r": round(tot_r, 2),
        "buckets": b_summary,
        "features": feat_rows,
    }


def main() -> None:
    t0 = time.time()
    with open(ARCHIVE_PATH) as f:
        arch = json.load(f)
    updated_at = arch.get("updated_at")
    xch3 = arch["xch3"]

    raw_trades: List[Dict[str, Any]] = []
    for sid, tmap in xch3.items():
        for tk, tr in tmap.items():
            if tr.get("status") != "CLOSED":
                continue
            sym = str(tr.get("symbol") or tr.get("sym") or "")
            if any(ex in sym for ex in EXCLUDED_PRECIOUS):
                continue
            tf = str(tr.get("micro_tf") or tr.get("tf") or "")
            raw_trades.append({
                "sid": sid,
                "tk": tk,
                "symbol": sym,
                "tf": tf,
                "entry_ts": int(tr["entry_ts"]),
                "side": int(tr["side"]),
                "entry_price": float(tr["entry_price"]),
                "risk": float(tr.get("risk") or 0.0),
                "bars_held": int(tr.get("bars_held") or 0),
                "mfe_r": float(tr.get("best_fav_r") or 0.0),
                "net_1t_r": float(tr.get("net_1t_r") or 0.0),
                "net_2t_r": float(tr.get("net_2t_r") or 0.0),
                "exit_reason": str(tr.get("exit_reason") or ""),
            })

    # Group by (symbol, tf) to load bars & compute context once
    by_st = defaultdict(list)
    for r in raw_trades:
        by_st[(r["symbol"], r["tf"])].append(r)

    aligned: List[Dict[str, Any]] = []
    miss_ts = 0
    miss_px = 0
    for (sym, tf), tlist in sorted(by_st.items()):
        res = data_adapter.bars(ROOT, sym, tf, limit=12000, contract_id=f"tianqin:{sym}")
        bars = res.get("bars", []) if isinstance(res, dict) else (res or [])
        if not bars or len(bars) < 130:
            miss_ts += len(tlist)
            continue
        # Trim to [min_entry_idx - 400 :] for 10x faster regime context while preserving full MA168 warmup
        all_ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        min_ts = min(r["entry_ts"] for r in tlist)
        first_pos = int(np.searchsorted(all_ts, min_ts))
        start_cut = max(0, first_pos - 400)
        bars_sub = bars[start_cut:]
        if len(bars_sub) < 130:
            bars_sub = bars
        ctx = compute_series_context(bars_sub, sym, tf)
        ts_arr = ctx["ts"]
        c_arr = ctx["c"]
        tick = ctx["tick"]
        for r in tlist:
            idx = int(np.searchsorted(ts_arr, r["entry_ts"]))
            if idx >= len(ts_arr) or int(ts_arr[idx]) != r["entry_ts"]:
                miss_ts += 1
                continue
            if abs(float(c_arr[idx]) - r["entry_price"]) > max(2.0 * tick, 1e-6):
                miss_px += 1
                continue
            r["j"] = idx
            r["feats"] = eval_features_at_bar(ctx, idx, r["side"], r["risk"])
            aligned.append(r)

    assign_abcd_buckets(aligned)
    full_summary = summarize_dataset(aligned, "Shadow_26Seats_Full")

    # Deduplicate to unique physical (symbol, tf, entry_ts, side) events
    ev_map = defaultdict(list)
    for r in aligned:
        ev_map[(r["symbol"], r["tf"], r["entry_ts"], r["side"])].append(r)
    uniq_records: List[Dict[str, Any]] = []
    for key, rlist in ev_map.items():
        r0 = rlist[0]
        uniq_records.append({
            "symbol": r0["symbol"],
            "tf": r0["tf"],
            "entry_ts": r0["entry_ts"],
            "side": r0["side"],
            "n_seats": len(rlist),
            "bars_held": int(round(sum(x["bars_held"] for x in rlist) / len(rlist))),
            "mfe_r": sum(x["mfe_r"] for x in rlist) / len(rlist),
            "net_1t_r": sum(x["net_1t_r"] for x in rlist) / len(rlist),
            "net_2t_r": sum(x["net_2t_r"] for x in rlist) / len(rlist),
            "feats": r0["feats"],
        })
    assign_abcd_buckets(uniq_records)
    uniq_summary = summarize_dataset(uniq_records, "Shadow_Unique_Events")

    out = {
        "updated_at": updated_at,
        "raw_total": len(raw_trades),
        "aligned_total": len(aligned),
        "miss_ts": miss_ts,
        "miss_px": miss_px,
        "elapsed_s": round(time.time() - t0, 2),
        "full": full_summary,
        "unique": uniq_summary,
    }
    out_path = OUT_DIR / "part1_shadow_microscope.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2))

    print(f"=== Run 276 Part I Shadow Forward Microscope ({out['elapsed_s']}s) ===")
    print(f"Aligned: {len(aligned)}/{len(raw_trades)} (miss_ts={miss_ts}, miss_px={miss_px}) | Unique events: {len(uniq_records)}")
    for summ in (full_summary, uniq_summary):
        print(f"\n--- {summ['label']} (N={summ['n_total']}, Net_2t={summ['net_2t_r']:+.2f}R) ---")
        for bk, bv in summ["buckets"].items():
            print(f"  {bk:15s}: N={bv['n']:4d} ({bv['pct']:5.1f}%) | Net={bv['net_2t_r']:+8.2f}R | Mean={bv['mean_2t_r']:+.4f}R")
        print(f"\n  {'Feature':24s} | {'N':>4s} {'%':>5s} | {'Net_R':>7s} {'AvgR':>7s} | {'A_cut%':>6s} {'D_retR%':>7s} {'A/D':>5s} | {'ShR':>6s} {'BgR':>6s} | {'J_Cl':>4s} {'J_!F3':>5s} | Verdict")
        for row in summ["features"]:
            print(
                f"  {row['feature']:24s} | {row['n_hit']:4d} {row['hit_pct']:5.1f} | "
                f"{row['hit_net_2t_r']:+7.1f} {row['hit_mean_2t_r']:+7.3f} | "
                f"{row['a_cut_pct']:6.1f} {row['d_ret_r_pct']:7.2f} {row['ad_lift']:5.2f} | "
                f"{row['short_net_r']:+6.1f} {row['big_net_r']:+6.1f} | "
                f"{row['jacc_coil']:4.2f} {row['jacc_not_f3']:5.2f} | {row['verdict']}"
            )


if __name__ == "__main__":
    main()
