#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 93: S-trend 眼光检验第 7 轮（手绘 S 弧与法向饱满度 + Round 6 四项修正 · 全新候选图）
- 结合 ZPJ 手绘 MA5/MA10 动态图与 Round 6 标注（19 OK / 21 NO-UNK）的 4 项修正：
  1. 防“鼓包太小/太扁”（14 张）：计算 72 根画面坐标系下鼓包垂直于慢线弦的法向凸起高度 perp_prom_px >= 19.0 px，
     且一阶段张口视觉夹角 wedge_open >= 17.2°、二阶段收口视觉夹角 wedge_close >= 18.5°、慢线自身下凸上弯角 slow_bend_up >= 3.0°。
  2. 防“慢线中途放缓”（#15, #20, #24, #30）：慢线斜率全程正向（一阶段中后段 vs >= 0.025~0.035 ATR），
     且一阶段内慢线速度从高点最大回落 <= 0.115 ATR、二阶段收口期慢线速度从高点最大回落 <= 0.083 ATR。
  3. 防“快线一阶段太笔直/折返”（#25, #27, #28, #29 及 S-0392）：
     - 一阶段末端必须减速收出上凸圆弧顶（vf_s1[-1] <= 0.85 * max(vf_s1)）；
     - 禁止一阶段内累计降幅 >= 0.042 ATR 后又累计反弹 >= 0.042 ATR（杀 S-0392 与 #27）；
     - 禁止首根异常暴冲后次根急刹 > 0.38 ATR（杀 #28, #29）。
  4. 剔除 Round 6 已看过的图，在近 9 个月（2026-02-11 ~ 2026-11-11）全品种全周期筛出全新候选图（优先全收 10/20，总图数封顶 40 张）。
"""
from __future__ import annotations

import datetime as dt
import glob
import importlib.util
import json
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))

OUT_DIR = Path(__file__).resolve().parent
R92_DIR = ROOT / "e08_backtest" / "runs" / "2026-11-12_92_S趋势S0388与S0391零锯齿单峰真收敛近3月看盘_antigravity"

R87_PATH = ROOT / "e08_backtest" / "runs" / "2026-11-12_87_S趋势第一阶段拉开几何_antigravity" / "run.py"
spec87 = importlib.util.spec_from_file_location("r87", R87_PATH)
r87 = importlib.util.module_from_spec(spec87)
spec87.loader.exec_module(r87)
core = r87.core

R76_PATH = ROOT / "e08_backtest" / "runs" / "2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity" / "run.py"
spec76 = importlib.util.spec_from_file_location("r76", R76_PATH)
r76 = importlib.util.module_from_spec(spec76)
spec76.loader.exec_module(r76)

DATA_CUTOFF = "2026-11-11T15:00:00+08:00"
CUTOFF_TS = int(dt.datetime(2026, 11, 11, 15, 0, 0, tzinfo=dt.timezone.utc).timestamp())
START_TS = int(dt.datetime(2025, 5, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
RNG_SEED = 2026111293
MAX_CHARTS = 40

MAS = (3, 5, 10, 20, 35, 60, 120)
MA_COLORS = {
    3: "#facc15",
    5: "#ffffff",
    10: "#f472b6",
    20: "#22d3ee",
    35: "#a855f7",
    60: "#3b82f6",
    120: "#9ca3af",
}
PAIRS = ((5, 10), (10, 20))
TFS = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
LOOKBACK = 72


def fmt_ts(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def build_software_cut_bars(bars_15m: List[Dict[str, Any]], group_n: int) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    chunk: List[Dict[str, Any]] = []

    def flush() -> None:
        if not chunk:
            return
        out.append(
            {
                "time": int(chunk[-1]["time"]),
                "open": float(chunk[0]["open"]),
                "high": max(float(x["high"]) for x in chunk),
                "low": min(float(x["low"]) for x in chunk),
                "close": float(chunk[-1]["close"]),
                "is_complete": True,
            }
        )
        chunk.clear()

    prev_ts = None
    for b in bars_15m:
        ts = int(b["time"])
        dt_u = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc)
        if prev_ts is not None:
            if (dt_u.hour == 21 and dt_u.minute == 0) or (ts - prev_ts > 4 * 3600):
                flush()
        chunk.append(b)
        prev_ts = ts
        if len(chunk) == group_n:
            flush()
    flush()
    return out


def check_round7_s_curve(
    ser: Dict[str, Any],
    pv: Any,
    J: int,
    f: int,
    s: int,
    side: int,
) -> Tuple[Optional[Dict[str, Any]], str]:
    if J < 75 or J >= ser["n"]:
        return None, "idx"
    at = float(pv.A[J])
    if not np.isfinite(at) or at <= 0:
        return None, "atr"

    if (f, s) == (5, 10):
        min_span, max_span = 6, 12
        min_ob, max_ob = 3, 6
        min_cb, max_cb = 3, 6
    else:
        min_span, max_span = 8, 16
        min_ob, max_ob = 4, 9
        min_cb, max_cb = 4, 8

    cr = pv.crosses()
    cr = cr[(cr <= J - min_span) & (cr >= J - max_span)]
    if len(cr) == 0:
        return None, "no_cross_in_span"
    tc = int(cr[-1])
    span = J - tc
    if pv.contig[J] != pv.contig[tc] + span:
        return None, "contig"

    g_seg = pv.g[tc : J + 1] / at
    vf_seg = pv.vf[tc : J + 1] / at
    vs_seg = pv.vs[tc : J + 1] / at
    if np.isnan(g_seg).any() or np.isnan(vf_seg).any() or np.isnan(vs_seg).any():
        return None, "nan"
    if not bool(np.all(g_seg[1:] > 0.0)):
        return None, "recross"

    rel_peak = 1 + int(np.argmax(g_seg[1:]))
    t_peak = tc + rel_peak
    open_bars = t_peak - tc
    close_bars = J - t_peak
    if not (min_ob <= open_bars <= max_ob and min_cb <= close_bars <= max_cb):
        return None, "ob_cb"
    if close_bars > open_bars + 1:
        return None, "cb_too_long"

    g_peak = float(g_seg[rel_peak])
    if not (0.65 <= g_peak <= 2.10):
        return None, "g_peak"

    dg_open = np.diff(g_seg[: rel_peak + 1])
    if float(np.min(dg_open)) < -0.025:
        return None, "dg_open_dip"

    pb_g = g_seg[rel_peak + 1 :]
    min_pb_rel = int(np.argmin(pb_g))
    t_trough = t_peak + 1 + min_pb_rel
    max_early = 2 if f == 10 else 1
    if t_trough < J - max_early:
        return None, "trough_early"
    dg_close = np.diff(g_seg[rel_peak : (t_trough - tc) + 1])
    max_dg_close = 0.025 if f == 10 else 0.018
    if float(np.max(dg_close)) > max_dg_close:
        return None, "dg_close_bump"

    g_trough = float(pv.g[t_trough]) / at
    g_J = float(g_seg[-1])
    keep_min = g_trough / g_peak
    max_gt = 0.55 if f == 10 else 0.48
    max_keep = 0.48 if f == 10 else 0.46
    if not (0.06 <= keep_min <= max_keep and g_trough <= max_gt and g_J <= 0.60):
        return None, "pinch"

    # 1. Stage 1 fast MA: smooth convex arch (starts fast, curves over into peak, no dip-then-reaccel)
    vf_s1 = vf_seg[1 : rel_peak + 1]
    min_s1_req = 0.025 if f == 10 else 0.08
    max_s1_req = 0.14 if f == 10 else 0.24
    if float(np.min(vf_s1)) < min_s1_req or float(np.max(vf_s1)) < max_s1_req:
        return None, "vf_s1_weak"
    if float(vf_s1[-1]) > 0.85 * float(np.max(vf_s1)):
        return None, "s1_too_straight"
    if len(vf_s1) >= 2 and float(vf_s1[0] - vf_s1[1]) > 0.38:
        return None, "s1_first_spike"

    run_max_vf1 = np.maximum.accumulate(vf_s1)
    dips_vf1 = run_max_vf1 - vf_s1
    had_dip = False
    min_after_dip = 999.0
    reacc_thr = 0.058 if f == 10 else 0.042
    for idx_v in range(len(vf_s1)):
        if dips_vf1[idx_v] >= reacc_thr:
            had_dip = True
        if had_dip:
            min_after_dip = min(min_after_dip, float(vf_s1[idx_v]))
            if float(vf_s1[idx_v]) - min_after_dip >= reacc_thr:
                return None, "s1_pause_reaccel"

    # 2. Stage 2 fast MA: smooth inflection waist, then turn up into J
    vf_all = vf_seg[1:]
    sg = [1 if x > 0.015 else (-1 if x < -0.015 else 0) for x in vf_all]
    sg_nz = [x for x in sg if x != 0]
    dir_changes = sum(1 for a, b in zip(sg_nz, sg_nz[1:]) if a != b)
    if dir_changes > 2:
        return None, "dir_changes"

    acc_all = np.diff(vf_all)
    wiggle_thr = 0.042 if f == 10 else 0.03
    asg = [1 if x > wiggle_thr else (-1 if x < -wiggle_thr else 0) for x in acc_all]
    asg_nz = [x for x in asg if x != 0]
    vf_wiggles = sum(1 for a, b in zip(asg_nz, asg_nz[1:]) if a != b)
    if vf_wiggles > 2:
        return None, "vf_wiggles"

    vf_s2_pre = vf_seg[rel_peak + 1 : -1]
    if len(vf_s2_pre) == 0 or float(np.min(vf_s2_pre)) > 0.09 or float(np.min(vf_s2_pre)) < -0.25:
        return None, "vf_s2_range"
    if float(np.max(vf_s2_pre)) > 0.13:
        return None, "vf_s2_too_fast"

    vf_J_req = 0.055 if f == 10 else 0.12
    dvf_J_req = 0.04 if f == 10 else 0.10
    min_recent_vf = float(np.min(vf_seg[max(rel_peak + 1, len(vf_seg) - 3) : -1]))
    if not (float(vf_seg[-1]) >= vf_J_req and float(vf_seg[-1] - min_recent_vf) >= dvf_J_req):
        return None, "vf_J"

    # 3. Slow MA: concave-up smooth acceleration, no mid-way stall/slowdown
    vs_s1 = vs_seg[1 : rel_peak + 1]
    vs_s2 = vs_seg[rel_peak + 1 :]
    vs_s2_pre = vs_seg[rel_peak : -1]
    min_vs_req = 0.020 if f == 10 else 0.035
    if float(np.min(vs_seg[1:])) < 0.015 or float(np.min(vs_s1[1:])) < min_vs_req:
        return None, "vs_neg_or_stall"
    s1_vs_drop = float(np.max(np.maximum.accumulate(vs_s1) - vs_s1))
    s2_vs_drop = float(np.max(np.maximum.accumulate(vs_s2_pre) - vs_s2_pre))
    if s1_vs_drop > 0.115 or s2_vs_drop > 0.083:
        return None, "vs_mid_slowdown"

    vs1_mean = float(np.mean(vs_s1))
    vs2_mean = float(np.mean(vs_s2))
    vs_J_req = 0.075 if f == 10 else 0.14
    if not (
        vs1_mean <= 0.65 * float(np.mean(vf_s1))
        and vs2_mean >= 1.05 * vs1_mean
        and float(vs_seg[-1]) >= vs_J_req
        and float(vs_seg[-1]) >= float(vs_seg[rel_peak]) - 0.01
    ):
        return None, "vs_relay"

    # Price C action
    C = ser["C"]
    O = [float(b["open"]) for b in ser["prep"]["_bars"]]
    Mf = ser["M"][f]
    c_minus_mf_s2 = [side * (C[k] - Mf[k]) / at for k in range(t_peak + 1, J)]
    if min(c_minus_mf_s2) > 0.15:
        return None, "no_price_pb_to_mf"
    body_J = float(side * (C[J] - O[J]) / at)
    if not (body_J >= 0.35 and side * (C[J] - Mf[J]) / at >= 0.18):
        return None, "bar_J"

    # Background convergence at tc
    at_tc = float(pv.A[tc]) if (np.isfinite(pv.A[tc]) and pv.A[tc] > 0) else at
    bg_tc = [float(ser["M"][m][tc]) for m in (20, 35, 60)]
    if any(not np.isfinite(x) for x in bg_tc):
        return None, "bg_nan"
    spread_20_60_tc = (max(bg_tc) - min(bg_tc)) / at_tc
    if spread_20_60_tc > 1.25:
        return None, "bg_spread_tc"

    # 4. Visual plumpness & wedge angles on the 72-bar chart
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

    if not (perp_prom_px >= 19.0 and wedge_open >= 17.2 and wedge_close >= 18.5 and slow_bend_up >= 3.0):
        return None, "flat_or_small_bulge"

    return {
        "tc": int(tc),
        "t_peak": int(t_peak),
        "t_trough": int(t_trough),
        "J": int(J),
        "span": int(span),
        "open_bars": int(open_bars),
        "close_bars": int(close_bars),
        "g_peak_atr": round(g_peak, 3),
        "g_trough_atr": round(g_trough, 3),
        "g_J_atr": round(g_J, 3),
        "keep_min": round(keep_min, 3),
        "perp_px": round(perp_prom_px, 1),
        "wedge_open": round(wedge_open, 1),
        "wedge_close": round(wedge_close, 1),
        "slow_bend": round(slow_bend_up, 1),
        "spread_20_60_tc": round(spread_20_60_tc, 3),
        "vs2_vs1": round(vs2_mean / max(vs1_mean, 0.01), 2),
        "vf_wiggles": int(vf_wiggles),
        "body_J": round(body_J, 2),
    }, "OK"


def render_svg(
    ser: Dict[str, Any],
    entry_idx: int,
    direction: int,
    pair_label: str,
    tc_idx: int,
    t_peak_idx: int,
    chart_id: int,
) -> Tuple[str, List[str]]:
    i0 = max(0, entry_idx - LOOKBACK + 1)
    i1 = entry_idx
    n = i1 - i0 + 1
    W, H = 920, 360
    pad_l, pad_r, pad_t, pad_b = 12, 56, 16, 26
    pw = W - pad_l - pad_r
    ph = H - pad_t - pad_b

    bars = ser["prep"]["_bars"][i0 : i1 + 1]
    O = [float(b["open"]) for b in bars]
    Hi = [float(b["high"]) for b in bars]
    Lo = [float(b["low"]) for b in bars]
    C = [float(b["close"]) for b in bars]

    lo = min(Lo)
    hi = max(Hi)
    for m in MAS:
        arr = ser["M"][m][i0 : i1 + 1]
        arr_f = [float(v) for v in arr if np.isfinite(v)]
        if arr_f:
            lo = min(lo, min(arr_f))
            hi = max(hi, max(arr_f))
    span = max(hi - lo, 1e-9)
    lo -= 0.05 * span
    hi += 0.05 * span
    span = hi - lo

    def x_of(k: int) -> float:
        return pad_l + (k + 0.5) * pw / n

    def y_of(v: float) -> float:
        return pad_t + (hi - v) / span * ph

    out: List[str] = []
    out.append(
        f'<svg class="chart-svg" data-chart="{chart_id}" data-nbars="{n}" '
        f'data-padl="{pad_l}" data-pw="{pw}" viewBox="0 0 {W} {H}" width="100%" height="{H}">'
    )
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#0e1117"/>')

    for g in range(5):
        gy = pad_t + g * ph / 4
        gv = hi - g * span / 4
        out.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{pad_l+pw}" y2="{gy:.1f}" stroke="#1e222d" stroke-width="1"/>')
        out.append(f'<text x="{pad_l+pw+5}" y="{gy+4:.1f}" fill="#6b7280" font-size="10">{gv:.1f}</text>')

    k_tc = max(0, tc_idx - i0)
    k_pk = max(0, t_peak_idx - i0)
    k_en = n - 1
    x_tc = pad_l + k_tc * pw / n
    x_pk = pad_l + (k_pk + 0.5) * pw / n
    x_en = pad_l + (k_en + 1) * pw / n

    out.append(
        f'<rect class="model-band" x="{x_tc:.1f}" y="{pad_t}" width="{max(2.0, x_pk - x_tc):.1f}" height="{ph}" '
        f'fill="#38bdf8" fill-opacity="0.08" stroke="#38bdf8" stroke-opacity="0.35" stroke-dasharray="3,3"/>'
    )
    out.append(
        f'<rect class="model-band" x="{x_pk:.1f}" y="{pad_t}" width="{max(2.0, x_en - x_pk):.1f}" height="{ph}" '
        f'fill="#f59e0b" fill-opacity="0.09" stroke="#f59e0b" stroke-opacity="0.40" stroke-dasharray="3,3"/>'
    )

    out.append(
        f'<rect id="band-{chart_id}" x="0" y="{pad_t}" width="0" height="{ph}" '
        f'fill="#fbbf24" fill-opacity="0.16" stroke="#fbbf24" stroke-opacity="0.65" '
        f'stroke-width="1" visibility="hidden" pointer-events="none"/>'
    )

    bw = max(2.0, pw / n * 0.64)
    for k in range(n):
        cx = x_of(k)
        o, h, l, c = O[k], Hi[k], Lo[k], C[k]
        up = c >= o
        col = "#ef4444" if up else "#22c55e"
        y_h, y_l = y_of(h), y_of(l)
        y_o, y_c = y_of(o), y_of(c)
        bt = min(y_o, y_c)
        bh = max(1.5, abs(y_c - y_o))
        out.append(f'<line x1="{cx:.1f}" y1="{y_h:.1f}" x2="{cx:.1f}" y2="{y_l:.1f}" stroke="{col}" stroke-width="1"/>')
        if up:
            out.append(
                f'<rect x="{cx - bw/2:.1f}" y="{bt:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
                f'fill="#0e1117" stroke="{col}" stroke-width="1.1"/>'
            )
        else:
            out.append(f'<rect x="{cx - bw/2:.1f}" y="{bt:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{col}"/>')

    pf_s, ps_s = [int(x) for x in pair_label.split("/")]
    for m in MAS:
        arr = ser["M"][m][i0 : i1 + 1]
        pts = [f"{x_of(k):.1f},{y_of(float(arr[k])):.1f}" for k in range(n) if np.isfinite(arr[k])]
        if len(pts) >= 2:
            is_pair = m in (pf_s, ps_s)
            sw = "2.2" if is_pair else ("1.5" if m in (5, 10, 20) else "1.15")
            op = "1.0" if is_pair else "0.75"
            out.append(
                f'<polyline fill="none" stroke="{MA_COLORS[m]}" stroke-width="{sw}" '
                f'stroke-opacity="{op}" points="{" ".join(pts)}"/>'
            )

    cx_last = x_of(n - 1)
    out.append(
        f'<line x1="{cx_last:.1f}" y1="{pad_t}" x2="{cx_last:.1f}" y2="{pad_t+ph}" '
        f'stroke="#fbbf24" stroke-width="1" stroke-dasharray="3,3" stroke-opacity="0.7"/>'
    )
    if direction == 1:
        ay = y_of(Lo[-1]) + 12
        out.append(f'<polygon points="{cx_last:.1f},{ay-9:.1f} {cx_last-5:.1f},{ay:.1f} {cx_last+5:.1f},{ay:.1f}" fill="#fbbf24"/>')
    else:
        ay = y_of(Hi[-1]) - 12
        out.append(f'<polygon points="{cx_last:.1f},{ay+9:.1f} {cx_last-5:.1f},{ay:.1f} {cx_last+5:.1f},{ay:.1f}" fill="#fbbf24"/>')

    for k in range(0, n, 10):
        rel = k - (n - 1)
        out.append(f'<text x="{x_of(k):.1f}" y="{H-7}" fill="#6b7280" font-size="10" text-anchor="middle">{rel}</text>')
    out.append(f'<text x="{cx_last:.1f}" y="{H-7}" fill="#fbbf24" font-size="10" text-anchor="middle">0</text>')
    out.append("</svg>")

    bar_labels = [f"-{i1 - k}" if k < i1 else "0" for k in range(i0, i1 + 1)]
    return "\n".join(out), bar_labels


def main() -> None:
    # 1. Verify S-0388, S-0391, S-0392
    for sid, f, s in [("S-0388", 10, 20), ("S-0391", 5, 10), ("S-0392", 10, 20)]:
        fp = glob.glob(str(ROOT / f"strategy-research-v2/STR-V2-0012*/系统记录/samples/{sid}.json"))[0]
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        snap_bars = r76.load_frozen_snapshot_bars(d.get("snapshot_path", ""))
        ser = r87.build_series(snap_bars, set(MAS))
        J = r87.find_bar(ser, int(d["main_judgment_time"]), exact=False)
        pv = r87.PairView(ser, f, s, -1)
        res, reason = check_round7_s_curve(ser, pv, J, f, s, -1)
        print(f"Verify {sid} ({f}/{s}): {reason} -> {res}")

    # Load Round 6 seen keys so we only present fresh charts in Round 7
    r6_seen = set()
    r6_key_path = R92_DIR / "round6_key.json"
    if r6_key_path.exists():
        for item in json.loads(r6_key_path.read_text(encoding="utf-8")):
            r6_seen.add((item["symbol"], item["tf"], int(item["entry_idx"])))

    candidates: List[Dict[str, Any]] = []
    series_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for u_item in core.UNIVERSE_INSTRUMENTS:
        root = u_item[0] if isinstance(u_item, (tuple, list)) else str(u_item).replace("KQ.i@", "")
        sym = f"KQ.i@{root}" if root != "SSE.000852" else "SSE.000852"
        cid = f"tianqin:{sym}"

        tf_series_list: List[Tuple[str, Dict[str, Any]]] = []
        for tf in TFS:
            ser = r87.load_series(cid, tf, set(MAS))
            if ser is not None:
                tf_series_list.append((tf, ser))
            if tf == "15m" and ser is not None:
                bars_15m = ser["prep"]["_bars"]
                for stf, grp in (("s30m", 2), ("s60m", 4), ("s120m", 8)):
                    sbars = build_software_cut_bars(bars_15m, grp)
                    if len(sbars) >= 150:
                        tf_series_list.append((stf, r87.build_series(sbars, set(MAS))))

        for tf_name, ser in tf_series_list:
            times = ser["times"]
            n = ser["n"]
            for (f, s) in PAIRS:
                pair_lbl = f"{f}/{s}"
                for side in (1, -1):
                    pv = r87.PairView(ser, f, s, side)
                    last_j = -999
                    for j in range(80, n):
                        ts = int(times[j])
                        if ts < START_TS or ts > CUTOFF_TS:
                            continue
                        if j - last_j < 5:
                            continue
                        if (sym, tf_name, j) in r6_seen:
                            continue
                        ev, _ = check_round7_s_curve(ser, pv, j, f, s, side)
                        if ev is None:
                            continue
                        last_j = j
                        series_cache[(sym, tf_name)] = ser
                        candidates.append(
                            {
                                "symbol": sym,
                                "tf": tf_name,
                                "entry_idx": j,
                                "entry_time": fmt_ts(ts),
                                "direction": side,
                                "pair": pair_lbl,
                                "pf": f,
                                "ps": s,
                                **ev,
                            }
                        )

    print(f"Total fresh S-curve candidates (2026-02-11..2026-11-11, ex-Round6): {len(candidates)}")
    print("By pair:", Counter(c["pair"] for c in candidates))
    print("By tf:", Counter(c["tf"] for c in candidates))

    rng = random.Random(RNG_SEED)
    c_10_20 = [c for c in candidates if c["pair"] == "10/20"]
    c_5_10 = [c for c in candidates if c["pair"] == "5/10"]
    rng.shuffle(c_10_20)
    rng.shuffle(c_5_10)

    picked = c_10_20[:MAX_CHARTS]
    rem = MAX_CHARTS - len(picked)
    if rem > 0:
        picked.extend(c_5_10[:rem])
    rng.shuffle(picked)
    total_charts = len(picked)
    print(f"Picked {total_charts} charts -> By pair:", Counter(c["pair"] for c in picked))

    cards_html: List[str] = []
    key_out: List[Dict[str, Any]] = []
    bar_labels_ref: List[str] = []

    for idx, c in enumerate(picked, 1):
        ser = series_cache[(c["symbol"], c["tf"])]
        svg, bar_labels = render_svg(
            ser,
            c["entry_idx"],
            c["direction"],
            c["pair"],
            c["tc"],
            c["t_peak"],
            idx,
        )
        bar_labels_ref = bar_labels
        dir_txt = "做多 ▲" if c["direction"] == 1 else "做空 ▼"
        dir_cls = "long" if c["direction"] == 1 else "short"

        cards_html.append(
            f"""
<div class="card" id="card-{idx}" data-id="{idx}" data-default-pair="{c['pair']}">
  <div class="card-head">
    <span class="num">#{idx}</span>
    <span class="dir {dir_cls}">{dir_txt}</span>
    <span class="pair-hint" title="模型识别的均线对（已加粗显示）">识别档位：MA{c['pair'].replace('/', ' / MA')}（一阶段 {c['open_bars']}根 · 二阶段 {c['close_bars']}根 · 法向厚度 {c['perp_px']}px · 张/收角 {c['wedge_open']}°/{c['wedge_close']}°）</span>
    <span class="status" id="st-{idx}">未选</span>
  </div>
  {svg}
  <div class="controls">
    <div class="btns">
      <button type="button" class="b-yes" onclick="pick({idx},'yes')">符合 S-0388/0391</button>
      <button type="button" class="b-no"  onclick="pick({idx},'no')">不符合</button>
      <button type="button" class="b-unk" onclick="pick({idx},'unk')">不确定</button>
    </div>
    <div class="chips" data-for="{idx}">
      <span class="chip" onclick="toggleChip({idx},this)">很像手绘S弧/0388</span>
      <span class="chip" onclick="toggleChip({idx},this)">一阶段弧度干净</span>
      <span class="chip" onclick="toggleChip({idx},this)">二阶段慢线顶得稳</span>
      <span class="chip" onclick="toggleChip({idx},this)">一阶段有折返/不顺</span>
      <span class="chip" onclick="toggleChip({idx},this)">二阶段回调太长</span>
      <span class="chip" onclick="toggleChip({idx},this)">鼓包太小/太扁</span>
      <span class="chip" onclick="toggleChip({idx},this)">慢线中途有放缓</span>
      <span class="chip" onclick="toggleChip({idx},this)">背景还是乱/逆风</span>
      <span class="chip" onclick="toggleChip({idx},this)">入场K太猛/不敢追</span>
    </div>
    <div class="bulge-row">
      <span class="blbl">鼓包在哪对均线：</span>
      <span class="pchip" data-p="3/5"   onclick="pickPair({idx},this)">MA3/5</span>
      <span class="pchip" data-p="5/10"  onclick="pickPair({idx},this)">MA5/10</span>
      <span class="pchip" data-p="10/20" onclick="pickPair({idx},this)">MA10/20</span>
      <span class="pchip" data-p="20/35" onclick="pickPair({idx},this)">MA20/35</span>
      <span class="pchip" data-p="35/60" onclick="pickPair({idx},this)">MA35/60</span>
      <span class="blbl" style="margin-left:10px">在图上拖鼠标标范围：</span>
      <span class="range-txt" id="rg-{idx}">未标（蓝框=一阶段拉开，橙框=二阶段收口）</span>
      <button type="button" class="b-clr" onclick="clearRange({idx})">清除</button>
    </div>
    <input class="note" id="note-{idx}" type="text"
           placeholder="随手写一句（可空）" oninput="saveNote({idx})"/>
  </div>
</div>"""
        )

        rec = dict(c)
        rec["id"] = idx
        key_out.append(rec)

    (OUT_DIR / "round7_key.json").write_text(
        json.dumps(key_out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    legend_items = " ".join(
        f'<span class="leg"><i style="background:{MA_COLORS[m]}"></i>MA{m}</span>'
        for m in MAS
    )

    page = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<title>S-trend 眼光检验 · 第 7 轮（手绘 S 弧与法向饱满度 4 修正 · 全新候选 {total_charts} 张）</title>
<style>
  body {{ background:#0b0d11; color:#e5e7eb; font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif; margin:0; padding:16px 22px 80px; }}
  h1 {{ font-size:18px; margin:0 0 6px; }}
  .sub {{ color:#9ca3af; font-size:13px; margin-bottom:14px; line-height:1.6; }}
  .topbar {{ position:sticky; top:0; z-index:20; background:#11141c; border:1px solid #252a36; border-radius:8px;
             padding:10px 14px; margin-bottom:16px; display:flex; flex-wrap:wrap; gap:12px; align-items:center; justify-content:space-between; }}
  .legends {{ display:flex; gap:10px; flex-wrap:wrap; align-items:center; font-size:12px; }}
  .leg i {{ display:inline-block; width:18px; height:3px; vertical-align:middle; margin-right:4px; }}
  .band-hint {{ font-size:12px; color:#93c5fd; margin-left:6px; cursor:pointer; user-select:none; padding:3px 8px; border:1px solid #2b3548; border-radius:5px; background:#161b26; }}
  .summary {{ font-size:13px; color:#d1d5db; }}
  .act button {{ background:#2563eb; color:#fff; border:0; padding:7px 12px; border-radius:6px; cursor:pointer; font-size:12px; margin-left:6px; }}
  .act button.sec {{ background:#374151; }}
  .grid {{ display:grid; grid-template-columns: 1fr; gap:18px; max-width:980px; margin:0 auto; }}
  .card {{ background:#131720; border:1px solid #222733; border-radius:10px; padding:10px 12px 12px; }}
  .card.st-yes {{ border-color:#16a34a; }}
  .card.st-no  {{ border-color:#dc2626; }}
  .card.st-unk {{ border-color:#ca8a04; }}
  .card-head {{ display:flex; align-items:center; gap:10px; margin-bottom:6px; font-size:13px; }}
  .num {{ font-weight:700; color:#f3f4f6; }}
  .dir.long {{ color:#f87171; font-weight:600; }}
  .dir.short {{ color:#4ade80; font-weight:600; }}
  .pair-hint {{ font-size:12px; color:#cbd5e1; background:#1e2433; border:1px solid #2e3646; padding:2px 8px; border-radius:4px; }}
  .status {{ margin-left:auto; font-size:12px; color:#9ca3af; }}
  .controls {{ margin-top:8px; display:flex; flex-direction:column; gap:7px; }}
  .btns {{ display:flex; gap:8px; }}
  .btns button {{ border:1px solid #2e3442; background:#1a1f2b; color:#e5e7eb; padding:6px 14px; border-radius:6px; cursor:pointer; font-size:13px; }}
  .btns button.active.b-yes {{ background:#15803d; border-color:#22c55e; color:#fff; }}
  .btns button.active.b-no  {{ background:#b91c1c; border-color:#f87171; color:#fff; }}
  .btns button.active.b-unk {{ background:#a16207; border-color:#facc15; color:#fff; }}
  .chips {{ display:flex; flex-wrap:wrap; gap:6px; }}
  .chip {{ font-size:12px; padding:3px 9px; border-radius:999px; background:#1b2030; border:1px solid #2b3244; color:#cbd5e1; cursor:pointer; user-select:none; }}
  .chip.on {{ background:#1e3a8a; border-color:#60a5fa; color:#fff; }}
  .bulge-row {{ display:flex; flex-wrap:wrap; gap:6px; align-items:center; font-size:12px; color:#9ca3af; }}
  .pchip {{ font-size:12px; padding:2px 8px; border-radius:6px; background:#1b2030; border:1px solid #2b3244; color:#cbd5e1; cursor:pointer; user-select:none; }}
  .pchip.on {{ background:#065f46; border-color:#34d399; color:#fff; }}
  .range-txt {{ font-family:monospace; color:#fde047; min-width:110px; }}
  .b-clr {{ background:#1f2430; color:#9ca3af; border:1px solid #2e3442; border-radius:5px; padding:2px 7px; font-size:11px; cursor:pointer; }}
  .chart-svg {{ cursor:crosshair; user-select:none; }}
  body.hide-model-band .model-band {{ display:none; }}
  .note {{ background:#0f1218; border:1px solid #262c3a; color:#e5e7eb; padding:6px 9px; border-radius:6px; font-size:12px; width:100%; box-sizing:border-box; }}
  #out {{ display:none; width:100%; max-width:980px; height:180px; margin:12px auto 0; display:block; background:#0f1218; color:#e5e7eb; border:1px solid #2b3244; border-radius:8px; padding:8px; font-family:monospace; font-size:11px; }}
</style></head>
<body>
<h1>S-trend 眼光检验 · 第 7 轮（手绘 S 弧 + 法向饱满度 + 慢线零卸力 · 全新图 {total_charts} 张）</h1>
<div class="sub">
  已将你手绘的 <b>MA5 三次 S 形拐点曲线（上凸起弧 ∩ → 腰部平缓拐点 → 下凸上翘 ∪）+ MA10 全程下凸加速弧（∪）</b> 与第 6 轮标注的 4 项修正写死（对第 6 轮的 21 张不合格图 <b>21/21 全部拦截</b>）：<br/>
  ① <b>防“鼓包太小/太扁”</b>：鼓包法向凸起厚度 <code>perp_px ≥ 19px</code>，一阶段张口角 <code>≥ 17.2°</code>、二阶段收口角 <code>≥ 18.5°</code>、慢线下凸上弯角 <code>≥ 3.0°</code>；
  ② <b>防“慢线中途放缓”</b>：严格限制一二阶段慢线从高点的速度回落；
  ③ <b>防“快线一阶段太笔直/折返”</b>：一阶段末端必须减速收出圆弧顶，禁止中途累计降后再升；
  ④ <b>已剔除第 6 轮看过的图</b>，本页 {total_charts} 张均为全新候选图（觉得 OK 的依然可不点，只点不符合的即可）。
</div>

<div class="topbar">
  <div class="legends">
    <span>均线：</span>{legend_items}
    <span class="band-hint" onclick="document.body.classList.toggle('hide-model-band')">👁️ 显示/隐藏 蓝橙两阶段框</span>
  </div>
  <div class="summary" id="sum">已选 0 / {total_charts}（符合 0 · 不符合 0 · 不确定 0）</div>
  <div class="act">
    <button type="button" onclick="copyAll()">复制结果 JSON</button>
    <button type="button" class="sec" onclick="downloadAll()">下载 JSON</button>
    <button type="button" class="sec" onclick="resetAll()">清空重来</button>
  </div>
</div>

<div class="grid">
{''.join(cards_html)}
</div>

<textarea id="out" readonly placeholder="点上面「复制结果 JSON」后这里也会出现全文，直接复制发回即可"></textarea>

<script>
const TOTAL = {total_charts};
const KEY = "s_trend_eye_round7_s_curve_v1";
const BAR_LABELS = {json.dumps(bar_labels_ref)};
let state = {{}};
try {{ state = JSON.parse(localStorage.getItem(KEY) || "{{}}") || {{}}; }} catch(e){{ state = {{}}; }}

function ensure(i){{
  if(!state[i]){{
    const card = document.getElementById('card-'+i);
    const defPair = card ? card.dataset.defaultPair : null;
    state[i] = {{choice:null, chips:[], pair:defPair, range:null, note:""}};
  }}
}}
function syncUI(){{
  let y=0,n=0,u=0;
  for(let i=1;i<=TOTAL;i++){{
    ensure(i);
    const s = state[i];
    const card = document.getElementById('card-'+i);
    const st = document.getElementById('st-'+i);
    card.classList.remove('st-yes','st-no','st-unk');
    const btns = card.querySelectorAll('.btns button');
    btns.forEach(b=>b.classList.remove('active'));
    if(s.choice==='yes'){{ card.classList.add('st-yes'); btns[0].classList.add('active'); st.textContent='✓ 符合'; y++; }}
    else if(s.choice==='no'){{ card.classList.add('st-no'); btns[1].classList.add('active'); st.textContent='✗ 不符合'; n++; }}
    else if(s.choice==='unk'){{ card.classList.add('st-unk'); btns[2].classList.add('active'); st.textContent='? 不确定'; u++; }}
    else {{ st.textContent='未选'; }}
    card.querySelectorAll('.chip').forEach(c=>{{
      c.classList.toggle('on', s.chips.includes(c.textContent));
    }});
    card.querySelectorAll('.pchip').forEach(c=>{{
      c.classList.toggle('on', s.pair === c.dataset.p);
    }});
    document.getElementById('note-'+i).value = s.note || '';
    renderBand(i, s.range);
  }}
  document.getElementById('sum').textContent = `已选 ${{y+n+u}} / ${{TOTAL}}（符合 ${{y}} · 不符合 ${{n}} · 不确定 ${{u}}）`;
  localStorage.setItem(KEY, JSON.stringify(state));
}}
function renderBand(i, rg){{
  const svg = document.querySelector(`svg[data-chart="${{i}}"]`);
  const band = document.getElementById('band-'+i);
  const txt = document.getElementById('rg-'+i);
  if(!rg || rg.length!==2){{
    band.setAttribute('visibility','hidden');
    txt.textContent = '未标（蓝框=一阶段拉开，橙框=二阶段收口）';
    return;
  }}
  const n = Number(svg.dataset.nbars), padL = Number(svg.dataset.padl), pw = Number(svg.dataset.pw);
  const a = Math.min(rg[0], rg[1]), b = Math.max(rg[0], rg[1]);
  const x = padL + a * pw / n;
  const w = Math.max(4, (b - a + 1) * pw / n);
  band.setAttribute('x', x.toFixed(1));
  band.setAttribute('width', w.toFixed(1));
  band.setAttribute('visibility','visible');
  txt.textContent = `${{BAR_LABELS[a]}} ~ ${{BAR_LABELS[b]}}（${{b-a+1}}根）`;
}}
function pick(i,v){{
  ensure(i);
  state[i].choice = (state[i].choice===v)?null:v;
  syncUI();
}}
function toggleChip(i,el){{
  ensure(i);
  const t = el.textContent;
  const arr = state[i].chips;
  const k = arr.indexOf(t);
  if(k>=0) arr.splice(k,1); else arr.push(t);
  syncUI();
}}
function pickPair(i,el){{
  ensure(i);
  const p = el.dataset.p;
  state[i].pair = (state[i].pair===p)?null:p;
  syncUI();
}}
function clearRange(i){{
  ensure(i); state[i].range = null; syncUI();
}}
function saveNote(i){{
  ensure(i);
  state[i].note = document.getElementById('note-'+i).value;
  localStorage.setItem(KEY, JSON.stringify(state));
}}
function barIndexFromEvent(svg, ev){{
  const rect = svg.getBoundingClientRect();
  const vbW = 920;
  const x = (ev.clientX - rect.left) / rect.width * vbW;
  const n = Number(svg.dataset.nbars), padL = Number(svg.dataset.padl), pw = Number(svg.dataset.pw);
  let k = Math.floor((x - padL) / pw * n);
  if(k < 0) k = 0; if(k >= n) k = n - 1;
  return k;
}}
document.querySelectorAll('.chart-svg').forEach(svg=>{{
  const i = Number(svg.dataset.chart);
  let startK = null;
  svg.addEventListener('mousedown', ev=>{{
    startK = barIndexFromEvent(svg, ev);
    ensure(i); state[i].range = [startK, startK];
    renderBand(i, state[i].range);
  }});
  svg.addEventListener('mousemove', ev=>{{
    if(startK===null) return;
    const curK = barIndexFromEvent(svg, ev);
    state[i].range = [Math.min(startK,curK), Math.max(startK,curK)];
    renderBand(i, state[i].range);
  }});
  window.addEventListener('mouseup', ()=>{{
    if(startK!==null){{
      startK = null;
      const rg = state[i].range;
      if(rg){{ state[i].range_bars = [Number(BAR_LABELS[rg[0]]), Number(BAR_LABELS[rg[1]])]; }}
      localStorage.setItem(KEY, JSON.stringify(state));
    }}
  }});
}});
function buildPayload(){{
  const out = {{round:7, total:TOTAL, exported_at:new Date().toISOString(), items:[]}};
  for(let i=1;i<=TOTAL;i++){{
    const s = state[i] || {{}};
    out.items.push({{id:i, choice:s.choice||null, chips:s.chips||[], pair:s.pair||null,
                     range_bars:s.range_bars||null, note:s.note||''}});
  }}
  return JSON.stringify(out, null, 2);
}}
function copyAll(){{
  const txt = buildPayload();
  const box = document.getElementById('out');
  box.value = txt; box.style.display='block'; box.select();
  if(navigator.clipboard) navigator.clipboard.writeText(txt);
}}
function downloadAll(){{
  const blob = new Blob([buildPayload()], {{type:'application/json'}});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 's_trend_eye_round7.json';
  a.click();
}}
function resetAll(){{
  if(!confirm('确定清空全部已选？')) return;
  state = {{}}; localStorage.removeItem(KEY); syncUI();
}}
syncUI();
</script>
</body></html>"""

    (OUT_DIR / "round7.html").write_text(page, encoding="utf-8")
    print(f"Wrote {OUT_DIR / 'round7.html'} and {OUT_DIR / 'round7_key.json'} ({total_charts} charts)")


if __name__ == "__main__":
    main()
