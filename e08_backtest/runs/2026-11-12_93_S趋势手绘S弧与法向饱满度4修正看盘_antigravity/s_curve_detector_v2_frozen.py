#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
S-trend 手绘 S 弧与快慢线动态接力检测器（Run 93 固化版）
已揉进 Round 6 + Round 7 全部标注修正及 S-0391 / S-0388 的「-1 bar 快线率先减缓/拐头」机制：

1. 起点三线真收敛：交叉点 tc 处 max(MA20, MA35, MA60) - min(MA20, MA35, MA60) <= 1.25 ATR。
2. 快线（MA5 或 MA10）三次 S 形拐点曲线（上凸起弧 ∩ -> 腰部平缓/微回弯 -> 下凸加速上翘 ∪）：
   - 一阶段末端必须减速收出圆弧顶：vf_s1[-1] <= 0.85 * max(vf_s1)（防 Round 6 #25 太笔直）；
   - 一阶段内禁止累计减速 >= 0.042/0.058 ATR 后又累计反弹 >= 0.042/0.058 ATR（防 S-0392 与 #27）；
   - 一阶段首根禁止暴冲后次根急刹 > 0.38 ATR（防 #28, #29）；
   - 二阶段收口期快线必须真走平或微回弯（5/10 强制 min(vf_s2) <= 0.005 ATR，防 Round 7 #14/#18/#23 偏扁）。
3. 慢线（MA10 或 MA20）全程下凸加速弧线（∪，中途零卸力）：
   - 慢线视觉上弯角 slow_bend_up = deg_s2 - deg_s1 >= 3.0°；
   - 一阶段慢线速度从高点最大回落 s1_vs_drop <= 0.075 ATR（防 Round 7 #16, #17）；
   - 二阶段慢线速度从高点最大回落 s2_vs_drop <= 0.080 ATR（防 Round 6 #15, #30）。
4. 鼓包法向饱满度与张收角（防“鼓包太小/太扁”）：
   - 72 根画面坐标系下垂直于慢线弦的法向凸起高度 perp_px >= 21.8 px（5/10）或 >= 19.0 px（10/20）；
   - 一阶段视觉张口夹角 wedge_open >= 17.5°，二阶段视觉收口夹角 wedge_close >= 19.5°。
5. 两种入场触发模式（F-35）：
   - mode="m1_preturn"（-1 bar 快线率先减缓/微拐当根入场，对应 S-0391/S-0388 的 10187 及 Round 7 #28/#29）：
     在二阶段收口到位（keep <= 0.45）时，前一根快线处于逆势/走平（vf[J-1] <= 0.01 ATR），
     当根 K 线顺势收复（实体 0.22 ~ 1.25 ATR，不追暴涨暴跌 K），令快线逆势斜率显著减缓或走平微拐
     （dvf[J] = vf[J] - vf[J-1] >= +0.030 ATR 且 vf[J] >= -0.035 ATR）。
   - mode="bar0_preturn_filtered"（0 bar 突破入场 + 强制 -1 bar 快线已提前减缓 vf[J-2] <= vf[J-1] < vf[J]）：
     在 0 bar 快线正式加速发散（vf[J] >= 0.055/0.12 ATR），且强制要求前一根（-1 bar）快线已经开始减缓逆势
     （dvf[J-1] = vf[J-1] - vf[J-2] >= -0.005 ATR），保证二阶段底部为平滑圆弧底，并可设 body_J 上限防追高。
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple
import numpy as np

MAS = (3, 5, 10, 20, 35, 60, 120)


def _check_smooth_cap_kink_filters(
    ser: Dict[str, Any],
    pv: Any,
    J: int,
    f: int,
    s: int,
    side: int,
    tc: int,
    t_peak: int,
    is_fractal_mode: bool = False,
    trig_type: str = "bar0_preturn_filtered",
) -> Tuple[bool, str]:
    """
    基于 s_layered_random_round1 + round2 标注固化的均线动态顺畅度、防盖帽/防折点及大周期逆势硬过滤（严格只用 t <= J 历史数据，零未来函数）：
    1. 二阶段快线禁止多次来回折向（s2_zigzag，防 R1#11@0, R1#13, R1#30）；
    2. 二阶段快线禁止深度 V 型急折点（5/10 内禀斜率 min(vf_s2) < -0.145 ATR 或单根跳变 > 0.55 ATR，防 R1#18, R1#21, R1#23@0）；
    3. 二阶段快线禁止长笔直逆势下压与逆势圆弧上/下盖（neg_bars >= 5 且线性 R² >= 0.82，或长回调 0 bar 仍为负斜率，防 R1#15, R1#17, R1#27）；
    4. 一阶段禁止中后段阶跃式暴开（max_ddg_s1_late <= 0.14 ATR）或单根断崖急刹（min_ddg_s1 >= -0.36 ATR，防 R1#13 -17bar, R1#26）；
    5. 禁止大周期 MA60/120 双重逆势压顶（v60 < -0.042 且 v120 < -0.010 且 c_ma120 < -1.50 ATR，除非 bar0 强突破 vf[J] >= 0.13，防 R2#12, R2#17, R2#18, R2#30）；
    6. m1_preturn 慢档（f >= 20）收盘离快线距离 c_mf[J] >= 0.25 ATR（防 R2#21 入场快线不够敏感）；
    7. bar0_preturn_filtered 5/10 快线加速力度（vf[J] >= 0.15 或 c_mf[J] >= 0.35，防 R2#09）及一阶段起涨点防急坠反弹（防 R2#19）；
    8. 鼓包内禁止连续 >= 4 根极小十字星平顶横盘（|close - open| <= 0.05 ATR，防 R2#10）；
    9. m2_fractal_v0 分型提前入场必须有二阶段腰部回弯（min(vf_s2) <= 0.08/0.05 ATR，防 R2#30）且当根快线不继续加速背离（dvf[J] >= -0.035 ATR，防 R2#26）。
    """
    at = float(pv.A[J])
    vf = pv.vf / at
    vs = pv.vs / at
    dg = vf - vs

    # 严格截断至决策 K 线 J（[J - 71 .. J]，严禁使用 J 之后的任何未来 K 线）
    i0 = max(0, J - 71)
    i1 = J
    bars = ser["prep"]["_bars"][i0 : i1 + 1]
    lo = min(float(b["low"]) for b in bars)
    hi = max(float(b["high"]) for b in bars)
    for ma in MAS:
        if ma in ser["M"]:
            arr = [float(v) for v in ser["M"][ma][i0 : i1 + 1] if np.isfinite(v)]
            if arr:
                lo, hi = min(lo, min(arr)), max(hi, max(arr))
    dy = 318.0 / max(hi - lo, 1e-9)
    dx = 852.0 / 72.0

    Mf = ser["M"][f]
    deg_f = [float(np.degrees(np.arctan2(side * (Mf[t] - Mf[t - 1]) * dy, dx))) for t in range(tc, J + 1)]
    rel_peak = t_peak - tc
    deg_f_s2 = deg_f[rel_peak:]
    ddeg_f_s2 = np.diff(deg_f_s2)

    vf_s2_with_tp = vf[t_peak : J + 1]
    dvf_s2 = np.diff(vf_s2_with_tp)
    dvf_thr = 0.032 if is_fractal_mode else 0.025
    sig_dvf2 = [x for x in dvf_s2 if abs(x) >= dvf_thr]
    zz_intr = sum(1 for a, b in zip(sig_dvf2[:-1], sig_dvf2[1:]) if a * b < 0)

    flat_waist = len(deg_f_s2) > 1 and max(abs(x) for x in deg_f_s2[1:]) <= 6.0
    zigzag_thr = 4.6 if (is_fractal_mode and flat_waist) else 4.2
    sig_ddeg2 = [x for x in ddeg_f_s2 if abs(x) >= zigzag_thr]
    s2_zigzag = sum(1 for a, b in zip(sig_ddeg2[:-1], sig_ddeg2[1:]) if a * b < 0)
    if s2_zigzag >= 2 or (f == 10 and zz_intr >= 2):
        return False, "s2_zigzag"

    vf_J = float(vf[J])
    vf_s2 = vf[t_peak + 1 : J + 1]
    min_vf_s2 = float(np.min(vf_s2)) if len(vf_s2) else 0.0
    max_dvf_s2 = float(np.max(np.abs(dvf_s2))) if len(dvf_s2) else 0.0
    if (f == 5 and min_vf_s2 < -0.145) or (not is_fractal_mode and f == 5 and max_dvf_s2 > 0.55):
        return False, "s2_v_kink"

    neg_bars_s2 = int(np.sum(vf_s2 < -0.005))
    mf_s2 = np.array([side * (Mf[t] - Mf[t_peak]) / at for t in range(t_peak, J + 1)])
    if len(mf_s2) >= 4:
        tx2 = np.linspace(0.0, 1.0, len(mf_s2))
        p1_2 = np.polyval(np.polyfit(tx2, mf_s2, 1), tx2)
        r2_mf_s2_line = 1.0 - float(np.sum((mf_s2 - p1_2) ** 2)) / max(
            float(np.sum((mf_s2 - np.mean(mf_s2)) ** 2)), 1e-9
        )
    else:
        r2_mf_s2_line = 0.0
    if neg_bars_s2 >= 5 and r2_mf_s2_line >= 0.82:
        return False, "s2_long_straight_cap"
    if (len(vf_s2) >= 5 and vf_J < -0.005) or (
        not is_fractal_mode and len(vf_s2) >= 3 and float(vf_s2[1]) > float(vf_s2[0]) and vf_J < -0.005
    ):
        return False, "s2_counter_arch"

    dg_s1 = dg[tc + 1 : t_peak + 1]
    ddg_s1 = np.diff(dg_s1) if len(dg_s1) >= 2 else np.array([0.0])
    max_ddg_s1_late = float(np.max(ddg_s1[1:])) if len(ddg_s1) >= 2 else 0.0
    min_ddg_s1 = float(np.min(ddg_s1)) if len(ddg_s1) else 0.0
    if max_ddg_s1_late > 0.14 or min_ddg_s1 < -0.36:
        return False, "s1_unsmooth_open"

    C = ser["C"]
    all_bars = ser["prep"]["_bars"]
    c_mf_J = float(side * (C[J] - Mf[J]) / at)
    dvf_0 = float(vf[J] - vf[J - 1])
    v60_0 = (
        float(side * (ser["M"][60][J] - ser["M"][60][J - 1]) / at)
        if (60 in ser["M"] and np.isfinite(ser["M"][60][J]) and np.isfinite(ser["M"][60][J - 1]))
        else 0.0
    )
    v120_0 = (
        float(side * (ser["M"][120][J] - ser["M"][120][J - 1]) / at)
        if (120 in ser["M"] and np.isfinite(ser["M"][120][J]) and np.isfinite(ser["M"][120][J - 1]))
        else 0.0
    )
    c120_0 = (
        float(side * (C[J] - ser["M"][120][J]) / at)
        if (120 in ser["M"] and np.isfinite(ser["M"][120][J]))
        else 0.0
    )

    if v60_0 < -0.042 and v120_0 < -0.010 and c120_0 < -1.50:
        if not (trig_type == "bar0_preturn_filtered" and vf_J >= 0.13):
            return False, "macro_counter_60_120"

    if trig_type == "m1_preturn" and f >= 20 and c_mf_J < 0.25:
        return False, "m1_fast_insensitive"

    if trig_type == "bar0_preturn_filtered" and f == 5:
        if vf_J < 0.15 and c_mf_J < 0.35:
            return False, "bar0_fast_weak"
        if (t_peak - tc) >= 3:
            if float(vf[tc] - vf[tc + 1]) > 0.25 and float(vf[tc + 2] - vf[tc + 1]) > 0.12:
                return False, "s1_tc_dip_rebound"

    bodies_bulge = [abs(float(all_bars[t]["close"]) - float(all_bars[t]["open"])) / at for t in range(tc + 1, J)]
    max_doji_run = 0
    cur_run = 0
    for b_atr in bodies_bulge:
        if b_atr <= 0.05:
            cur_run += 1
            if cur_run > max_doji_run:
                max_doji_run = cur_run
        else:
            cur_run = 0
    if max_doji_run >= 4:
        return False, "s1_flat_doji_plateau"

    if is_fractal_mode or trig_type == "m2_fractal_v0":
        if dvf_0 < -0.035:
            return False, "m2_fast_still_accelerating_away"
        if min_vf_s2 > (0.08 if f == 5 else 0.05):
            return False, "m2_no_waist_dip"

    return True, "OK"


def check_fractal_turn_v0(
    ser: Dict[str, Any],
    pv: Any,
    J: int,
    f: int,
    s: int,
    side: int,
    max_entry_body_atr: float = 1.35,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """
    可插拔的 3 根 K 线顶底分型 + MA3 率先拐头触发（v0 分支）：
    - 在 J 处构成 3 根分型确认根（J-1 为回调极值，J 高低点顺势抬升/下移，收顺势实体）
    - MA3 斜率 v3 在 J 处率先顺势拐头或强减速（dv3 >= +0.15 ATR）
    - 快慢均线对 (f, s) 处于 S 二阶段有效收口腰部且慢线持续托底
    """
    if J < 75 or J >= ser["n"]:
        return None, "idx"
    at = float(pv.A[J])
    if not np.isfinite(at) or at <= 0:
        return None, "atr"

    bars = ser["prep"]["_bars"]
    M3 = ser["M"][3]
    g_arr = pv.g / at
    vf_arr = pv.vf / at
    vs_arr = pv.vs / at

    b2, b1, b0 = bars[J - 2], bars[J - 1], bars[J]
    h2, h1, h0 = float(b2["high"]), float(b1["high"]), float(b0["high"])
    l2, l1, l0 = float(b2["low"]), float(b1["low"]), float(b0["low"])
    o0, c0 = float(b0["open"]), float(b0["close"])
    body_J = float(side * (c0 - o0) / at)
    rng_J = float((h0 - l0) / at)

    is_k_fractal = (h1 >= h2 and h1 > h0 and l0 < l1) if side == -1 else (l1 <= l2 and l1 < l0 and h0 > h1)
    if not is_k_fractal:
        return None, "no_3bar_fractal"
    if not (0.25 <= body_J <= max_entry_body_atr) or rng_J > max_entry_body_atr + 0.65:
        return None, "fractal_body_bounds"

    v3_J = float(side * (M3[J] - M3[J - 1]) / at)
    v3_m1 = float(side * (M3[J - 1] - M3[J - 2]) / at)
    dv3 = v3_J - v3_m1
    if not (v3_m1 <= 0.02 and dv3 >= 0.15 and v3_J >= -0.08):
        return None, "ma3_not_turning"

    t_peak = J
    max_dg_close = 0.030 if f >= 10 else 0.020
    for t in range(J - 1, max(15, J - 35), -1):
        if float(g_arr[t + 1] - g_arr[t]) > max_dg_close:
            break
        if float(g_arr[t]) >= float(g_arr[t_peak]) - max_dg_close:
            if float(g_arr[t]) >= float(g_arr[t_peak]):
                t_peak = t
        else:
            break

    tc = t_peak
    for t in range(t_peak - 1, max(10, t_peak - 35), -1):
        if float(g_arr[t]) <= 0.0:
            break
        if float(g_arr[t + 1] - g_arr[t]) < -0.035:
            break
        if (t_peak - tc) >= 4 and float(g_arr[tc]) <= 0.18 and float(vf_arr[t]) <= 0.06:
            break
        if float(g_arr[t]) <= float(g_arr[tc]) + 0.035:
            tc = t
        else:
            break

    max_tc_gap = 0.45 if (f, s) == (5, 10) else 0.60
    if abs(float(g_arr[tc])) > max_tc_gap:
        return None, "no_tc_converge"

    open_bars = t_peak - tc
    close_bars = J - t_peak
    span = J - tc
    if open_bars < 3 or close_bars < 2 or span < 5:
        return None, "dof_too_short"
    open_frac = open_bars / float(span)
    if not (0.45 <= open_frac <= 0.82):
        return None, "open_frac_asym"
    if pv.contig[J] != pv.contig[tc] + span:
        return None, "contig"

    g_seg = g_arr[tc : J + 1]
    vf_seg_full = vf_arr[tc : J + 1]
    vs_seg_full = vs_arr[tc : J + 1]
    if np.isnan(g_seg).any() or np.isnan(vf_seg_full).any() or np.isnan(vs_seg_full).any():
        return None, "nan"
    if not bool(np.all(g_seg[1:] > 0.0)):
        return None, "recross"
    rel_peak = t_peak - tc
    if int(np.argmax(g_seg[1:])) + 1 != rel_peak:
        return None, "not_global_peak"

    g_peak = float(g_arr[t_peak])
    g_J = float(g_arr[J])
    keep = g_J / max(g_peak, 1e-6)
    drop = g_peak - g_J
    if not (0.65 <= g_peak <= 3.25 and 0.15 <= keep <= 0.62 and drop >= 0.35 and float(g_arr[J] - g_arr[J - 1]) < 0.0):
        if not (f == 10 and 0.90 <= g_peak <= 3.25 and 0.15 <= keep <= 0.76 and drop >= 0.24 and float(g_arr[J] - g_arr[J - 1]) < -0.04):
            return None, "pinch_m2"

    vf_s1 = vf_arr[tc + 1 : t_peak + 1]
    vs_seg = vs_arr[tc + 1 : J + 1]
    vs_s1 = vs_arr[tc + 1 : t_peak + 1]
    vs_s2 = vs_arr[t_peak + 1 : J + 1]
    max_s1_req = 0.14 if f >= 10 else 0.24
    vs_J_req = 0.075 if f >= 10 else 0.13
    if float(np.max(vf_s1)) < max_s1_req or float(vf_s1[-1]) > 0.85 * float(np.max(vf_s1)):
        return None, "s1_arch"
    vs1_m = float(np.mean(vs_s1))
    s1_vs_drop = float(np.max(np.maximum.accumulate(vs_s1) - vs_s1))
    s2_vs_drop = float(np.max(np.maximum.accumulate(vs_s2) - vs_s2))
    if (
        float(np.min(vs_seg)) < 0.02
        or s1_vs_drop > 0.106
        or s2_vs_drop > 0.080
        or (float(np.mean(vs_s2)) < 0.95 * vs1_m and float(vs_arr[J]) < 0.95 * vs1_m)
        or float(vs_arr[J]) < vs_J_req
    ):
        return None, "vs_support"

    mf_seg = side * np.array(ser["M"][f][tc : J + 1], dtype=float) / at
    ms_seg = side * np.array(ser["M"][s][tc : J + 1], dtype=float) / at
    t_x = np.linspace(0.0, 1.0, len(mf_seg))
    p_f3 = np.polyval(np.polyfit(t_x, mf_seg, 3), t_x)
    r2_f3 = 1.0 - float(np.sum((mf_seg - p_f3) ** 2)) / max(float(np.sum((mf_seg - np.mean(mf_seg)) ** 2)), 1e-9)
    s2_coeffs = np.polyfit(t_x, ms_seg, 2)
    p_s2 = np.polyval(s2_coeffs, t_x)
    r2_s2 = 1.0 - float(np.sum((ms_seg - p_s2) ** 2)) / max(float(np.sum((ms_seg - np.mean(ms_seg)) ** 2)), 1e-9)
    if r2_f3 < 0.955 or r2_s2 < 0.965:
        return None, "poly_r2_low_m2"

    vf_all = vf_seg_full[1:]
    sg = [1 if x > 0.015 else (-1 if x < -0.015 else 0) for x in vf_all]
    sg_nz = [x for x in sg if x != 0]
    if sum(1 for a, b in zip(sg_nz, sg_nz[1:]) if a != b) > 2:
        return None, "dir_changes_m2"
    wiggle_thr = 0.055 if f >= 10 else 0.032
    acc_all = np.diff(vf_all)
    asg = [1 if x > wiggle_thr else (-1 if x < -wiggle_thr else 0) for x in acc_all]
    asg_nz = [x for x in asg if x != 0]
    if sum(1 for a, b in zip(asg_nz, asg_nz[1:]) if a != b) > 2:
        return None, "vf_wiggles_m2"

    ok_sm, rsn_sm = _check_smooth_cap_kink_filters(
        ser, pv, J, f, s, side, tc, t_peak, is_fractal_mode=True, trig_type="m2_fractal_v0"
    )
    if not ok_sm:
        return None, rsn_sm

    i0 = max(0, J - 71)
    bars_72 = ser["prep"]["_bars"][i0 : J + 1]
    lo = min(float(b["low"]) for b in bars_72)
    hi = max(float(b["high"]) for b in bars_72)
    for m in MAS:
        arr = [float(v) for v in ser["M"][m][i0 : J + 1] if np.isfinite(v)]
        if arr:
            lo, hi = min(lo, min(arr)), max(hi, max(arr))
    dy = 318.0 / max(hi - lo, 1e-9)
    dx = 852.0 / 72.0
    deg_f1 = float(np.degrees(np.arctan2(side * (ser["M"][f][t_peak] - ser["M"][f][tc]) * dy, (t_peak - tc) * dx)))
    deg_s1 = float(np.degrees(np.arctan2(side * (ser["M"][s][t_peak] - ser["M"][s][tc]) * dy, (t_peak - tc) * dx)))
    deg_f2 = float(np.degrees(np.arctan2(side * (ser["M"][f][J] - ser["M"][f][t_peak]) * dy, (J - t_peak) * dx)))
    deg_s2 = float(np.degrees(np.arctan2(side * (ser["M"][s][J] - ser["M"][s][t_peak]) * dy, (J - t_peak) * dx)))
    wedge_open = deg_f1 - deg_s1
    wedge_close = deg_s2 - deg_f2
    slow_bend_up = deg_s2 - deg_s1
    dx_bulge = (J - tc) * dx
    dy_bulge = abs(float(ser["M"][s][J] - ser["M"][s][tc])) * dy
    cos_theta = dx_bulge / max(float(np.hypot(dx_bulge, dy_bulge)), 1e-9)
    g_seg_px = np.array([float(pv.g[t]) * dy for t in range(tc, J + 1)])
    base_g_px = np.linspace(g_seg_px[0], g_seg_px[-1], len(g_seg_px))
    perp_prom_px = float(np.max(g_seg_px - base_g_px) * cos_theta)
    if perp_prom_px < (17.5 if f >= 10 else 19.5) or wedge_open < 14.5 or wedge_close < 13.5:
        return None, "flat_or_small_bulge_m2"

    return {
        "trigger_type": "m2_fractal_v0",
        "mode": "m2_fractal_v0",
        "has_mid_base": False,
        "tc": int(tc),
        "t_peak": int(t_peak),
        "t_trough": int(J),
        "J": int(J),
        "span": int(span),
        "open_bars": int(open_bars),
        "close_bars": int(close_bars),
        "open_frac": round(open_bars / float(span), 2),
        "waist_frac": 0.25,
        "g_peak_atr": round(g_peak, 3),
        "g_trough_atr": round(g_J, 3),
        "g_J_atr": round(g_J, 3),
        "g_peak": round(g_peak, 3),
        "g_trough": round(g_J, 3),
        "keep_min": round(keep, 3),
        "drop": round(drop, 3),
        "perp_px": round(perp_prom_px, 1),
        "wedge_open": round(wedge_open, 1),
        "wedge_close": round(wedge_close, 1),
        "slow_bend": round(slow_bend_up, 1),
        "v3_J": round(v3_J, 3),
        "dv3": round(dv3, 3),
        "body_J": round(body_J, 2),
    }, "OK"


def check_s_trend_signal(
    ser: Dict[str, Any],
    pv: Any,
    J: int,
    f: int,
    s: int,
    side: int,
    mode: str = "bar0_preturn_filtered",
    max_entry_body_atr: float = 1.45,
    ruler: str = "pixel",
) -> Tuple[Optional[Dict[str, Any]], str]:
    """
    检查在索引 J 处是否触发 S-trend 信号。
    mode:
      - "m1_preturn": 在回调结束点前一根（快线刚开始减缓/微拐、K线顺势温和恢复时）当根触发
      - "bar0_preturn_filtered": 在回调结束突破根触发，但强制要求前一根（-1 bar）快线已率先减缓
      - "either": 满足上述任一即返回（优先标记属于哪一类）
      - "m2_fractal_v0": 3 根 K 线顶底分型 + MA3 率先拐头触发（可插拔 v0 分支）
      - "any_with_m2": 先检查 "either"，未命中时回退检查 "m2_fractal_v0"
    """
    if mode == "m2_fractal_v0":
        return check_fractal_turn_v0(
            ser, pv, J, f, s, side, max_entry_body_atr=min(max_entry_body_atr, 1.35)
        )
    if mode == "any_with_m2":
        res_e, rsn_e = check_s_trend_signal(
            ser, pv, J, f, s, side, mode="either", max_entry_body_atr=max_entry_body_atr, ruler=ruler
        )
        if res_e is not None:
            return res_e, rsn_e
        res_m2, rsn_m2 = check_fractal_turn_v0(
            ser, pv, J, f, s, side, max_entry_body_atr=min(max_entry_body_atr, 1.35)
        )
        if res_m2 is not None:
            return res_m2, rsn_m2
        return None, rsn_e
    if J < 75 or J >= ser["n"]:
        return None, "idx"
    at = float(pv.A[J])
    if not np.isfinite(at) or at <= 0:
        return None, "atr"

    max_tc_gap = 0.45 if (f, s) == (5, 10) else 0.60

    g_arr = pv.g / at
    vf_arr = pv.vf / at
    vs_arr = pv.vs / at

    # 1. Dynamic Topology Segmentation (0 fixed bar-count bounds; driven by monotone climb/descent of g):
    # Step 1a: Find pinch waist t_trough in [J - max_early, J]
    max_early = 2 if f >= 10 else 1
    t_lo_tr = max(20, J - max_early)
    t_trough = t_lo_tr + int(np.argmin(g_arr[t_lo_tr : J + 1]))

    # Step 1b: Walk backward from t_trough while g(t) is climbing (allow micro 1-bar noise <= 0.030 ATR) -> t_peak
    max_dg_close = 0.030 if f >= 10 else 0.020
    t_peak = t_trough
    for t in range(t_trough - 1, max(15, t_trough - 35), -1):
        if float(g_arr[t + 1] - g_arr[t]) > max_dg_close:
            break
        if float(g_arr[t]) >= float(g_arr[t_peak]) - max_dg_close:
            if float(g_arr[t]) >= float(g_arr[t_peak]):
                t_peak = t
        else:
            break

    # Step 1c: Walk backward from t_peak while g(t) is descending toward 0 or a local convergence valley -> tc
    tc = t_peak
    for t in range(t_peak - 1, max(10, t_peak - 35), -1):
        if float(g_arr[t]) <= 0.0:
            break
        if (t_peak - tc) >= 4 and float(g_arr[tc]) <= 0.18 and float(vf_arr[t]) <= 0.06:
            break
        if float(g_arr[t + 1] - g_arr[t]) < -0.035:
            break
        if float(g_arr[t]) <= float(g_arr[tc]) + 0.035:
            tc = t
        else:
            break

    if abs(float(g_arr[tc])) > max_tc_gap:
        return None, "no_tc_converge"

    open_bars = t_peak - tc
    close_bars = J - t_peak
    span = J - tc
    min_cb_dof = 2 if mode == "m1_preturn" else 3
    # Minimal degrees-of-freedom guard (for cubic fitting) + dimensionless time ratios:
    if open_bars < 3 or close_bars < min_cb_dof or span < 6:
        return None, "dof_too_short"
    open_frac = open_bars / float(span)
    min_open_frac = 0.42 if f == 5 else 0.50
    if not (min_open_frac <= open_frac <= 0.82):
        return None, "open_frac_asym"
    if pv.contig[J] != pv.contig[tc] + span:
        return None, "contig"

    g_seg = g_arr[tc : J + 1]
    vf_seg = vf_arr[tc : J + 1]
    vs_seg = vs_arr[tc : J + 1]
    if np.isnan(g_seg).any() or np.isnan(vf_seg).any() or np.isnan(vs_seg).any():
        return None, "nan"
    if not bool(np.all(g_seg[1 : -2] > 0.0)) or float(np.min(g_seg[-2:])) < -0.02:
        return None, "recross"

    rel_peak = t_peak - tc
    if int(np.argmax(g_seg[1:])) + 1 != rel_peak:
        return None, "not_global_peak"

    g_peak = float(g_seg[rel_peak])
    if not (0.65 <= g_peak <= 3.25):
        return None, "g_peak"

    # Check 3-MA straight-mid underpinning pathway (e.g. STR-V2-0012/S-0005 where MA10 is straight and MA10/20 expands):
    next_ma_map = {5: 10, 10: 20, 20: 35, 35: 60}
    s_next = next_ma_map.get(s)
    has_mid_base = False
    if s_next is not None and s_next in ser["M"]:
        ms_seg_all = side * np.array(ser["M"][s][tc : J + 1], dtype=float) / at
        if len(ms_seg_all) >= 4 and not np.isnan(ms_seg_all).any():
            tx_s = np.linspace(0.0, 1.0, len(ms_seg_all))
            p1_s = np.polyval(np.polyfit(tx_s, ms_seg_all, 1), tx_s)
            r2_s1_line = 1.0 - float(np.sum((ms_seg_all - p1_s) ** 2)) / max(
                float(np.sum((ms_seg_all - np.mean(ms_seg_all)) ** 2)), 1e-9
            )
            g_base_seg = [side * float(ser["M"][s][t] - ser["M"][s_next][t]) / at for t in range(t_peak, J + 1)]
            dg_base = np.diff(g_base_seg) if len(g_base_seg) >= 2 else np.array([0.0])
            if (
                r2_s1_line >= 0.99
                and float(g_base_seg[0]) > 0.0
                and bool(np.all(dg_base > 0.05))
                and float(g_base_seg[-1] - g_base_seg[0]) >= 0.50
            ):
                has_mid_base = True

    g_trough = float(g_arr[t_trough])
    g_J = float(g_seg[-1])
    keep_min = g_trough / g_peak
    min_drop = 0.40
    if has_mid_base and f == 5 and (g_peak - g_trough) >= 0.65:
        max_keep = 0.50
        max_gt = 0.68
    elif has_mid_base and f == 10 and (g_peak - g_trough) >= 0.33:
        max_keep = 0.65
        max_gt = 0.90
        min_drop = 0.33
    else:
        max_keep = 0.70 if f >= 20 else (0.55 if f >= 10 else 0.45)
        max_gt = 1.20 if f >= 20 else (0.90 if f >= 10 else 0.48)
    if not (0.0 <= keep_min <= max_keep and g_trough <= max_gt and (g_peak - g_trough) >= min_drop):
        return None, "pinch"

    # 3. Stage 1 fast MA: smooth convex arch + dimensionless cubic inflection on [t_vmax, J]
    vf_s1 = vf_seg[1 : rel_peak + 1]
    min_s1_req = 0.025 if f >= 10 else 0.08
    max_s1_req = 0.14 if f >= 10 else 0.24
    vmax_s1 = float(np.max(vf_s1))
    if float(np.min(vf_s1)) < min_s1_req or vmax_s1 < max_s1_req:
        return None, "vf_s1_weak"
    if float(vf_s1[-1]) > 0.85 * vmax_s1:
        return None, "s1_too_straight"
    if len(vf_s1) >= 2 and float(vf_s1[0] - vf_s1[1]) > 0.38:
        return None, "s1_first_spike"
    if f == 5 and float(vf_seg[0] - vf_s1[0]) > 0.16 and float(np.max(np.diff(vf_s1))) <= 0.0:
        return None, "s1_monotone_decel"

    # Dimensionless waist fraction (fraction of span where Stage-2 vf <= 0.20 * vmax_s1)
    vf_s2_all = vf_seg[rel_peak + 1 :]
    waist_bars = sum(1 for v in vf_s2_all[:-1] if float(v) <= 0.20 * vmax_s1)
    waist_frac = waist_bars / float(span)
    if waist_frac > 0.45:
        return None, "waist_too_long"

    # Polynomial smoothness on [tc, J] + true cubic inflection (a_inf > 0) on [t_vmax, J]
    mf_seg = side * np.array(ser["M"][f][tc : J + 1], dtype=float) / at
    ms_seg = side * np.array(ser["M"][s][tc : J + 1], dtype=float) / at
    t_x = np.linspace(0.0, 1.0, len(mf_seg))
    p_f3 = np.polyval(np.polyfit(t_x, mf_seg, 3), t_x)
    r2_f3 = 1.0 - float(np.sum((mf_seg - p_f3) ** 2)) / max(float(np.sum((mf_seg - np.mean(mf_seg)) ** 2)), 1e-9)
    s2_coeffs = np.polyfit(t_x, ms_seg, 2)
    p_s2 = np.polyval(s2_coeffs, t_x)
    r2_s2 = 1.0 - float(np.sum((ms_seg - p_s2) ** 2)) / max(float(np.sum((ms_seg - np.mean(ms_seg)) ** 2)), 1e-9)
    if r2_f3 < 0.935 or r2_s2 < 0.945 or float(s2_coeffs[0]) <= -0.05:
        return None, "poly_r2_low"

    rel_vmax = 1 + int(np.argmax(vf_s1))
    mf_inf = mf_seg[rel_vmax:]
    if len(mf_inf) >= 4:
        tau_inf = np.linspace(0.0, 1.0, len(mf_inf))
        mf_inf_n = (mf_inf - mf_inf[0]) / max(abs(float(mf_inf[-1] - mf_inf[0])), 1e-6)
        c_inf = np.polyfit(tau_inf, mf_inf_n, 3)
        p_inf = np.polyval(c_inf, tau_inf)
        r2_inf = 1.0 - float(np.sum((mf_inf_n - p_inf) ** 2)) / max(float(np.sum((mf_inf_n - np.mean(mf_inf_n)) ** 2)), 1e-9)
        if float(c_inf[0]) <= 0.05 or r2_inf < 0.935:
            return None, "cubic_inflect_fail"

    vf_s1_core = vf_s1[1:] if len(vf_s1) > 4 else vf_s1
    run_max_vf1 = np.maximum.accumulate(vf_s1_core)
    dips_vf1 = run_max_vf1 - vf_s1_core
    had_dip = False
    min_after_dip = 999.0
    reacc_thr = 0.065 if f >= 10 else 0.045
    for idx_v in range(len(vf_s1_core)):
        if dips_vf1[idx_v] >= reacc_thr:
            had_dip = True
        if had_dip:
            min_after_dip = min(min_after_dip, float(vf_s1_core[idx_v]))
            if float(vf_s1_core[idx_v]) - min_after_dip >= reacc_thr:
                return None, "s1_pause_reaccel"

    # 4. Stage 2 fast MA smoothness & relative deceleration
    vf_all = vf_seg[1:]
    sg = [1 if x > 0.015 else (-1 if x < -0.015 else 0) for x in vf_all]
    sg_nz = [x for x in sg if x != 0]
    dir_changes = sum(1 for a, b in zip(sg_nz, sg_nz[1:]) if a != b)
    if dir_changes > 2:
        return None, "dir_changes"

    acc_all = np.diff(vf_all)
    wiggle_thr = 0.055 if f >= 10 else 0.032
    asg = [1 if x > wiggle_thr else (-1 if x < -wiggle_thr else 0) for x in acc_all]
    asg_nz = [x for x in asg if x != 0]
    vf_wiggles = sum(1 for a, b in zip(asg_nz, asg_nz[1:]) if a != b)
    if vf_wiggles > 2:
        return None, "vf_wiggles"

    vf_s2_all = vf_seg[rel_peak + 1 :]
    rel_dip_cap = min(0.025 if f >= 10 else 0.008, 0.20 * float(np.max(vf_s1)))
    if float(np.min(vf_s2_all)) > rel_dip_cap or float(np.min(vf_s2_all)) < -0.25:
        return None, "vf_s2_not_dipped"

    # 5. Slow MA: concave-up smooth acceleration, no mid-way stall/slowdown
    vs_s1 = vs_seg[1 : rel_peak + 1]
    vs_s2 = vs_seg[rel_peak + 1 :]
    vs_s2_pre = vs_seg[rel_peak : -1] if len(vs_seg) > rel_peak + 1 else vs_s2
    min_vs_req = 0.020 if f >= 10 else 0.035
    if float(np.min(vs_seg[1:])) < 0.015 or float(np.min(vs_s1[1:])) < min_vs_req:
        return None, "vs_neg_or_stall"
    s1_vs_drop = float(np.max(np.maximum.accumulate(vs_s1) - vs_s1))
    s1_vs_rel_drop = float(np.max((np.maximum.accumulate(vs_s1) - vs_s1) / np.maximum(np.maximum.accumulate(vs_s1), 1e-6)))
    s2_vs_drop = float(np.max(np.maximum.accumulate(vs_s2_pre) - vs_s2_pre))
    if s1_vs_drop > 0.106 or s1_vs_rel_drop > 0.715 or s2_vs_drop > 0.080:
        return None, "vs_mid_slowdown"

    vs1_mean = float(np.mean(vs_s1))
    vs2_mean = float(np.mean(vs_s2))
    vs_J_req = 0.075 if f >= 10 else 0.13
    two_ma_relay_ok = (
        vs1_mean <= 0.65 * float(np.mean(vf_s1))
        and vs2_mean >= 1.05 * vs1_mean
        and float(vs_seg[-1]) >= vs_J_req
        and float(vs_seg[-1]) >= float(vs_seg[rel_peak]) - 0.015
    )
    three_ma_base_ok = (
        has_mid_base
        and float(np.min(vs_s2)) >= 0.80 * vs1_mean
        and float(vs_seg[-1]) >= vs_J_req
    )
    if not (two_ma_relay_ok or three_ma_base_ok):
        return None, "vs_relay"

    # 6. Trigger & Stage 2 waist check by mode
    C = ser["C"]
    O = [float(b["open"]) for b in ser["prep"]["_bars"]]
    Hi = [float(b["high"]) for b in ser["prep"]["_bars"]]
    Lo = [float(b["low"]) for b in ser["prep"]["_bars"]]
    Mf = ser["M"][f]
    Ms = ser["M"][s]
    body_J = float(side * (C[J] - O[J]) / at)
    body_Jm1 = float(side * (C[J - 1] - O[J - 1]) / at)
    rng_J = float((Hi[J] - Lo[J]) / at)
    c_mf_J = float(side * (C[J] - Mf[J]) / at)
    max_c_mf = (1.40 if f >= 10 else 1.15) if max_entry_body_atr <= 1.50 else 3.0
    if body_J > max_entry_body_atr or rng_J > max_entry_body_atr + 0.65 or c_mf_J > max_c_mf:
        return None, "entry_bar_too_violent"

    dvf_last = float(vf_seg[-1] - vf_seg[-2])
    dvf_prev = float(vf_seg[-2] - vf_seg[-3]) if len(vf_seg) >= 3 else 0.0

    is_m1_preturn = (
        float(vf_seg[-2]) <= (0.02 if f >= 10 else -0.005)
        and dvf_last >= (0.030 if f >= 10 else 0.050)
        and -0.040 <= float(vf_seg[-1]) <= (0.16 if f >= 10 else 0.22)
        and 0.18 <= body_J <= max_entry_body_atr
        and side * (C[J] - Ms[J]) / at >= 0.02
    )

    vf_J_req = 0.050 if f >= 10 else 0.12
    dvf_J_req = 0.040 if f >= 10 else 0.10
    min_recent_vf = float(np.min(vf_seg[max(rel_peak + 1, len(vf_seg) - 3) : -1])) if len(vf_seg) > rel_peak + 2 else float(vf_seg[-2])
    c_minus_mf_s2 = [side * (C[k] - Mf[k]) / at for k in range(t_peak + 1, J)] if J > t_peak + 1 else [0.0]

    is_bar0_preturn = (
        float(vf_seg[-1]) >= vf_J_req
        and float(vf_seg[-1] - min_recent_vf) >= dvf_J_req
        and (dvf_prev >= -0.008 or (f >= 10 and float(vf_seg[-2]) >= -0.06 and dvf_last >= 0.10))
        and min(c_minus_mf_s2) <= 0.25
        and (0.30 <= body_J <= max_entry_body_atr or (body_J >= 0.0 and body_Jm1 >= 0.40))
        and side * (C[J] - Mf[J]) / at >= 0.18
    )

    if mode == "m1_preturn" and not is_m1_preturn:
        return None, "not_m1_preturn"
    if mode == "bar0_preturn_filtered" and not is_bar0_preturn:
        return None, "not_bar0_preturn"
    if mode == "either" and not (is_m1_preturn or is_bar0_preturn):
        return None, "not_triggered"

    # 7. Visual plumpness & wedge angles on the 72-bar chart (pure 2-MA geometry)
    i0 = max(0, J - 71)
    bars_72 = ser["prep"]["_bars"][i0 : J + 1]
    lo = min(float(b["low"]) for b in bars_72)
    hi = max(float(b["high"]) for b in bars_72)
    for m in MAS:
        arr = [float(v) for v in ser["M"][m][i0 : J + 1] if np.isfinite(v)]
        if arr:
            lo, hi = min(lo, min(arr)), max(hi, max(arr))
    dy = 318.0 / max(hi - lo, 1e-9)
    dx = 852.0 / 72.0

    deg_f1 = float(np.degrees(np.arctan2(side * (ser["M"][f][t_peak] - ser["M"][f][tc]) * dy, (t_peak - tc) * dx)))
    deg_s1 = float(np.degrees(np.arctan2(side * (ser["M"][s][t_peak] - ser["M"][s][tc]) * dy, (t_peak - tc) * dx)))
    deg_f2 = float(np.degrees(np.arctan2(side * (ser["M"][f][t_trough] - ser["M"][f][t_peak]) * dy, (t_trough - t_peak) * dx)))
    deg_s2 = float(np.degrees(np.arctan2(side * (ser["M"][s][t_trough] - ser["M"][s][t_peak]) * dy, (t_trough - t_peak) * dx)))

    wedge_open = deg_f1 - deg_s1
    wedge_close = deg_s2 - deg_f2
    slow_bend_up = deg_s2 - deg_s1

    dx_bulge = (t_trough - tc) * dx
    dy_bulge = abs(float(ser["M"][s][t_trough] - ser["M"][s][tc])) * dy
    len_bulge_px = float(np.hypot(dx_bulge, dy_bulge))
    cos_theta = dx_bulge / len_bulge_px
    g_seg_px = np.array([float(pv.g[t]) * dy for t in range(tc, t_trough + 1)])
    base_g_px = np.linspace(g_seg_px[0], g_seg_px[-1], len(g_seg_px))
    perp_prom_px = float(np.max(g_seg_px - base_g_px) * cos_theta)

    # Intrinsic (ATR_med, f) ruler metrics (for comparison / ruler="intrinsic"):
    atr_med = float(np.median(pv.A[tc : J + 1]))
    g_bulge_raw = np.array([float(pv.g[t]) for t in range(tc, t_trough + 1)])
    base_g_raw = np.linspace(g_bulge_raw[0], g_bulge_raw[-1], len(g_bulge_raw))
    H_intr = float(np.max(g_bulge_raw - base_g_raw) / atr_med)
    W_intr = float(t_trough - tc) / float(f)
    V_open_intr = ((float(pv.g[t_peak]) - float(pv.g[tc])) / atr_med) / ((t_peak - tc) / float(f))
    V_close_intr = ((float(pv.g[t_peak]) - float(pv.g[t_trough])) / atr_med) / ((t_trough - t_peak) / float(f))
    vs1_med = float(np.mean(pv.vs[tc + 1 : t_peak + 1])) / atr_med
    vs2_med = float(np.mean(pv.vs[t_peak + 1 : J + 1])) / atr_med
    A_slow_intr = (vs2_med - vs1_med) * float(f)

    min_perp_req = 18.5 if f >= 10 else 21.8
    min_wc_req = 15.0 if f >= 20 else (18.5 if f >= 10 else 19.5)
    pixel_ok = (perp_prom_px >= min_perp_req and wedge_open >= 15.5 and wedge_close >= min_wc_req and slow_bend_up >= 1.5)
    # Shared (5/10 & 10/20 unified) intrinsic threshold calibrated on Round 6 + Round 7 (72 charts):
    intr_ok = (H_intr >= 0.58 and 0.80 <= W_intr <= 1.85 and V_open_intr >= 0.89 and V_close_intr >= 0.67 and A_slow_intr >= 0.08)

    if ruler == "intrinsic":
        if not intr_ok:
            return None, "flat_or_small_bulge"
    else:
        if not (pixel_ok or (has_mid_base and intr_ok)):
            return None, "flat_or_small_bulge"

    trig_type = "m1_preturn" if is_m1_preturn else "bar0_preturn_filtered"
    ok_sm, rsn_sm = _check_smooth_cap_kink_filters(
        ser, pv, J, f, s, side, tc, t_peak, is_fractal_mode=False, trig_type=trig_type
    )
    if not ok_sm:
        return None, rsn_sm

    return {
        "trigger_type": trig_type,
        "has_mid_base": bool(has_mid_base),
        "tc": int(tc),
        "t_peak": int(t_peak),
        "t_trough": int(t_trough),
        "J": int(J),
        "span": int(span),
        "open_bars": int(open_bars),
        "close_bars": int(close_bars),
        "open_frac": round(open_frac, 2),
        "waist_frac": round(waist_frac, 2),
        "g_peak_atr": round(g_peak, 3),
        "g_trough_atr": round(g_trough, 3),
        "g_J_atr": round(g_J, 3),
        "keep_min": round(keep_min, 3),
        "perp_px": round(perp_prom_px, 1),
        "wedge_open": round(wedge_open, 1),
        "wedge_close": round(wedge_close, 1),
        "slow_bend": round(slow_bend_up, 1),
        "H": round(H_intr, 3),
        "W": round(W_intr, 2),
        "V_open": round(V_open_intr, 2),
        "V_close": round(V_close_intr, 2),
        "A_slow": round(A_slow_intr, 2),
        "r2_f3": round(r2_f3, 4),
        "r2_s2": round(r2_s2, 4),
        "vs2_vs1": round(vs2_mean / max(vs1_mean, 0.01), 2),
        "dvf_last": round(dvf_last, 3),
        "dvf_prev": round(dvf_prev, 3),
        "body_J": round(body_J, 2),
    }, "OK"


# Calibrated medians & robust scales on ZPJ morphology-OK charts (Round 6 + Round 7, 37 OK charts)
_OK_STATS: Dict[str, Tuple[float, float]] = {
    "H": (0.9803, 0.2649),
    "H_perp": (0.6153, 0.1113),
    "V_open": (1.4481, 0.3844),
    "W": (1.4000, 0.2224),
    "cb_ob": (1.0000, 0.3336),
    "wiggle_pre": (0.0400, 0.0577),
    "r2_f3": (0.9785, 0.0143),
    "A_slow": (0.5011, 0.2125),
    "min_vs_f": (0.5879, 0.4192),
    "body_J": (1.0703, 0.6105),
    "c_mf_J": (0.9673, 0.5221),
}


def _axis_dist_score(x: float, key: str, mode: str = "sym") -> float:
    med, sc = _OK_STATS[key]
    if mode == "one_sided_high":
        # 越大越好：低于 OK 中位数才扣分，高于等于中位数得满分 1.0
        if x >= med:
            return 1.0
        z = (med - x) / sc
    elif mode == "one_sided_low":
        # 越小越好（如来回抖动）：高于 OK 中位数才扣分，低于等于中位数得满分 1.0
        if x <= med:
            return 1.0
        z = (x - med) / sc
    else:
        # 两头都不好（火候类）：对称距离
        z = abs(x - med) / sc
    return float(1.0 / (1.0 + 0.5 * (z ** 2)))


def _calc_wiggle_amp(vf_seq: np.ndarray) -> float:
    """相邻两根快线加速度符号相反时取两者绝对值的较小者，取全段最大值。"""
    if len(vf_seq) < 3:
        return 0.0
    acc = np.diff(vf_seq)
    best = 0.0
    for a, b in zip(acc[:-1], acc[1:]):
        if a * b < 0.0:
            best = max(best, min(abs(float(a)), abs(float(b))))
    return best


def score_s_trend_signal(
    ser: Dict[str, Any],
    pv: Any,
    J: int,
    f: int,
    s: int,
    side: int,
    tc_override: Optional[int] = None,
    t_peak_override: Optional[int] = None,
    t_trough_override: Optional[int] = None,
    use_slope_corrected_h: bool = False,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """
    打分版（与 check_s_trend_signal 硬门槛版并排，用于在通过硬门槛的候选中排强弱）：
    - 硬规矩仅留 3 条：数据连续（contig/nan）、中途不反穿（recross）、慢线不掉头（min vs > 0）；
    - 四个形态轴（每轴 0~1 分，取四轴最低分 morph_score = min(s_size, s_tempo, s_smooth, s_slow)）：
      1. 大小 s_size: 鼓包高度 H（或 H_perp）单边打分（低于 OK 中位数才扣分）
      2. 火候 s_tempo: 鼓包宽度 W 与 (收口根数 ÷ 张口根数) 对称距离打分
      3. 连贯 s_smooth: 快线来回抖动 wiggle_amp 单边打分 + 三次曲线 R² 单边打分
      4. 慢线托 s_slow: 慢线提速 A_slow 单边打分 + 慢线最低速度 min_vs * f 单边打分
    - 入场 K 单独打分 entry_score (0~1 分，实体 body_J + 离快线距离 c_mf_J)，不加进形态分。
    """
    if J < 40 or J >= ser["n"]:
        return None, "idx"
    at_J = float(pv.A[J])
    if not np.isfinite(at_J) or at_J <= 0:
        return None, "atr"

    g_arr = pv.g / at_J
    if tc_override is not None and t_peak_override is not None and t_trough_override is not None:
        tc, t_peak, t_trough = int(tc_override), int(t_peak_override), int(t_trough_override)
    else:
        max_early = 2 if f >= 10 else 1
        t_lo_tr = max(20, J - max_early)
        t_trough = t_lo_tr + int(np.argmin(g_arr[t_lo_tr : J + 1]))
        max_dg_close = 0.030 if f >= 10 else 0.020
        t_peak = t_trough
        for t in range(t_trough - 1, max(15, t_trough - 35), -1):
            if float(g_arr[t + 1] - g_arr[t]) > max_dg_close:
                break
            if float(g_arr[t]) >= float(g_arr[t_peak]) - max_dg_close:
                if float(g_arr[t]) >= float(g_arr[t_peak]):
                    t_peak = t
            else:
                break
        tc = t_peak
        for t in range(t_peak - 1, max(10, t_peak - 35), -1):
            if float(g_arr[t]) <= 0.0 or float(g_arr[t + 1] - g_arr[t]) < -0.035:
                break
            if float(g_arr[t]) <= float(g_arr[tc]) + 0.035:
                tc = t
            else:
                break

    if not (tc < t_peak < t_trough <= J) or (t_peak - tc) < 2 or (J - tc) < 4:
        return None, "degenerate_span"

    span = J - tc
    if pv.contig[J] != pv.contig[tc] + span:
        return None, "contig"

    atr_med = float(np.median(pv.A[tc : J + 1]))
    if not np.isfinite(atr_med) or atr_med <= 0:
        return None, "nan"

    g_bulge = np.array([float(pv.g[t]) / atr_med for t in range(tc, t_trough + 1)])
    vf_seg = np.array([float(pv.vf[t]) / atr_med for t in range(tc, J + 1)])
    vs_seg = np.array([float(pv.vs[t]) / atr_med for t in range(tc, J + 1)])
    if np.isnan(g_bulge).any() or np.isnan(vf_seg).any() or np.isnan(vs_seg).any():
        return None, "nan"

    # Hard Rule 1: 中途不反穿
    if not bool(np.all(g_bulge[1:-1] > 0.0)) or float(pv.g[J] / atr_med) < -0.02:
        return None, "recross"
    # Hard Rule 2: 慢线不掉头
    if float(np.min(vs_seg[1:])) <= 0.0:
        return None, "vs_turn_back"

    base_g = np.linspace(g_bulge[0], g_bulge[-1], len(g_bulge))
    H = float(np.max(g_bulge - base_g))
    W = float(t_trough - tc) / float(f)
    slope_s_intr = abs(float(ser["M"][s][t_trough] - ser["M"][s][tc]) / atr_med) / max(W, 1e-6)
    H_perp = float(H / np.sqrt(1.0 + slope_s_intr ** 2))
    cb_ob = float(t_trough - t_peak) / float(t_peak - tc)

    wiggle_pre = _calc_wiggle_amp(vf_seg[1:-1]) if len(vf_seg) > 3 else _calc_wiggle_amp(vf_seg[1:])
    mf_seg = side * np.array(ser["M"][f][tc : J + 1], dtype=float) / atr_med
    t_x = np.linspace(0.0, 1.0, len(mf_seg))
    p_f3 = np.polyval(np.polyfit(t_x, mf_seg, 3), t_x)
    r2_f3 = 1.0 - float(np.sum((mf_seg - p_f3) ** 2)) / max(float(np.sum((mf_seg - np.mean(mf_seg)) ** 2)), 1e-9)

    rel_peak = t_peak - tc
    vs1_mean = float(np.mean(vs_seg[1 : rel_peak + 1]))
    vs2_mean = float(np.mean(vs_seg[rel_peak + 1 :]))
    A_slow = (vs2_mean - vs1_mean) * float(f)
    min_vs_f = float(np.min(vs_seg[1:])) * float(f)

    C = ser["C"]
    O = [float(b["open"]) for b in ser["prep"]["_bars"]]
    body_J = float(side * (C[J] - O[J]) / atr_med)
    c_mf_J = float(side * (C[J] - ser["M"][f][J]) / atr_med)

    s_size = _axis_dist_score(H_perp if use_slope_corrected_h else H, "H_perp" if use_slope_corrected_h else "H", "one_sided_high")
    s_tempo = 0.5 * _axis_dist_score(W, "W", "sym") + 0.5 * _axis_dist_score(cb_ob, "cb_ob", "sym")
    s_smooth = 0.5 * _axis_dist_score(wiggle_pre, "wiggle_pre", "one_sided_low") + 0.5 * _axis_dist_score(r2_f3, "r2_f3", "one_sided_high")
    s_slow = 0.5 * _axis_dist_score(A_slow, "A_slow", "one_sided_high") + 0.5 * _axis_dist_score(min_vs_f, "min_vs_f", "one_sided_high")

    morph_score = min(s_size, s_tempo, s_smooth, s_slow)
    morph_score_sum = s_size + s_tempo + s_smooth + s_slow
    entry_score = 0.5 * _axis_dist_score(body_J, "body_J", "sym") + 0.5 * _axis_dist_score(c_mf_J, "c_mf_J", "sym")

    return {
        "morph_score": round(morph_score, 4),
        "morph_score_sum": round(morph_score_sum, 4),
        "entry_score": round(entry_score, 4),
        "s_size": round(s_size, 4),
        "s_tempo": round(s_tempo, 4),
        "s_smooth": round(s_smooth, 4),
        "s_slow": round(s_slow, 4),
        "H": round(H, 3),
        "H_perp": round(H_perp, 3),
        "W": round(W, 2),
        "cb_ob": round(cb_ob, 2),
        "wiggle_pre": round(wiggle_pre, 3),
        "r2_f3": round(r2_f3, 4),
        "A_slow": round(A_slow, 3),
        "min_vs_f": round(min_vs_f, 3),
        "body_J": round(body_J, 2),
        "c_mf_J": round(c_mf_J, 2),
    }, "OK"


if __name__ == "__main__":
    import glob
    import importlib.util
    import json
    from pathlib import Path

    ROOT = Path(__file__).resolve().parents[3]
    spec87 = importlib.util.spec_from_file_location(
        "r87", ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py"
    )
    r87 = importlib.util.module_from_spec(spec87)
    spec87.loader.exec_module(r87)

    spec76 = importlib.util.spec_from_file_location(
        "r76", ROOT / "e08_backtest/runs/2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity/run.py"
    )
    r76 = importlib.util.module_from_spec(spec76)
    spec76.loader.exec_module(r76)

    for sid, f, s in [
        ("S-0391", 5, 10),
        ("S-0388", 10, 20),
        ("S-0376", 10, 20),
        ("S-0393", 10, 20),
        ("S-0030", 20, 35),
        ("S-0005", 5, 10),
        ("S-0392", 10, 20),
    ]:
        fp = glob.glob(str(ROOT / f"strategy-research-v2/STR-V2-0012*/系统记录/samples/{sid}.json"))[0]
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        bars = r76.load_frozen_snapshot_bars(d.get("snapshot_path", ""))
        ser = r87.build_series(bars, set(MAS))
        J = r87.find_bar(ser, int(d["main_judgment_time"]), exact=False)
        side = 1 if str(d.get("direction", "")).lower() == "long" else -1
        pv = r87.PairView(ser, f, s, side)
        res_m1, rsn_m1 = check_s_trend_signal(ser, pv, J - 1, f, s, side, mode="either", max_entry_body_atr=2.0)
        res_b0, rsn_b0 = check_s_trend_signal(ser, pv, J, f, s, side, mode="either", max_entry_body_atr=2.0)
        print(f"{sid} ({f}/{s}, side={side}):")
        print(f"  at J-1 (-1 bar): {rsn_m1} -> {res_m1}")
        print(f"  at J   ( 0 bar): {rsn_b0} -> {res_b0}")
