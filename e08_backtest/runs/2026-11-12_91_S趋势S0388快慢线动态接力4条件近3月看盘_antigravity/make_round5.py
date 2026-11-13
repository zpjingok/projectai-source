#!/usr/bin/env python3
"""
Run 91: S趋势 S-0388 快慢线动态接力 4 条件近 3 月看盘 (round5.html)
- 为什么 Run 90 选出来的全是「超大 trend」：
  Run 90 挂在现成单图三档齿轮 (_eval_single_chart_gear) 上，而齿轮硬性要求大周期均线早已大幅度多头排列，且对拉开段长度 (open_bars) 没有上限（例如 #30 的 10/20 拉开了 42 根），也没有要求「一阶段快冲慢缓 -> 二阶段快歇慢追」的动态接力关系。
- 本脚本直接把 S-0388 (MA10/20) 的 4 条快慢线动态接力条件写成独立扫描器（不依赖现成齿轮）：
  在 (f, s) in {(5, 10), (10, 20), (20, 35)} 上寻找刚完成的紧凑两阶段接力鼓包：
  1. 【起点未走老 (Fresh Start)】：
     交叉点 tc 处，慢线 Ms 与更慢一级背景均线 M_ctx (5/10 用 MA20，10/20 用 MA35，20/35 用 MA60) 的顺势间距 <= 0.85 ATR（允许刚开始顺势或刚从粘合处拐头，拒绝大单边已经飞出老远的末端信号）；且到判断点 J 时，总顺势偏离 (Ms[J] - M60[J])*side <= 2.20 ATR，交叉前 30 根累计同向涨幅 <= 4.5 ATR。
  2. 【紧凑对称的两阶段跨度 (Compact & Balanced Span)】：
     - 阶段一拉开 [tc, t_peak]：open_bars = t_peak - tc in [5, 15] 根，峰值间距 g_peak in [0.75, 2.30] ATR；
     - 阶段二收口 [t_peak+1, J]：close_bars = J - t_peak in [4, 13] 根（收口最窄谷值 t_trough 在 J-2..J），且两阶段比例均衡 0.40 <= close_bars / open_bars <= 2.20，总跨度 J - tc in [10, 25] 根。
  3. 【快慢线速度接力 (Dynamic Speed Relay: Fast Leads -> Slow Catches Up)】：
     - 阶段一（快冲慢跟）：快线平均速度 vf1 >= 0.14 ATR/根，慢线刚起步平均速度 vs1 >= 0.01 且 vs1 / vf1 <= 0.68（快线明显快于慢线，把口子拉开）；
     - 阶段二（快歇慢追）：快线减速/走平/微回头（平均速度 vf2 <= 0.35 * vf1，且收口期最小斜率 min_vf2 >= -0.35 ATR/根，不能暴跌崩盘），同时慢线吃进前期涨幅、在收口期保持顺势并加速追赶（vs2 >= 0.85 * vs1 且 vs2 >= 0.06 ATR/根，收口期慢线顺势占比 >= 85%，且 vs2 > vf2 + 0.05）。
  4. 【深收口贴拢不穿 + 判断点 J 重新发散 (Deep Pinch & Re-expansion)】：
     - 全程 [tc+1, J] 不重交 (min_g > 0)；
     - 收口谷值 g_trough 收窄到峰值的 6% ~ 50% (0.06 <= keep_min <= 0.50)，且绝对谷值间距 g_trough <= 0.55 ATR（肉眼可见两线重新贴近成「鱼嘴/S腰」）；
     - 在判断点 J：MA3 顺势拐头 (v3[J] >= 0.08 ATR/根)，快线斜率回升 (vf[J] > vf[J-1] 且 vf[J] >= -0.02)，慢线保持顺势 (vs[J] >= 0.02)。
- 抽样生成 60 张看图网页 round5.html（含 S-0388 同款 10/20 占 30 张、5/10 占 18 张、20/35 占 12 张，单品种上限 6 张）。
"""
from __future__ import annotations

import datetime as dt
import glob
import hashlib
import importlib.util
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

sys.dont_write_bytecode = True
OUT_DIR = Path(__file__).resolve().parent
ROOT = OUT_DIR.parents[2]
for p in (ROOT, ROOT / "research-ui"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

R87_PATH = ROOT / "e08_backtest" / "runs" / "2026-11-12_87_S趋势第一阶段拉开几何_antigravity" / "run.py"
assert hashlib.sha256(R87_PATH.read_bytes()).hexdigest()[:12] == "c1a9ef2dd6ce", "Run 87 run.py changed"
spec87 = importlib.util.spec_from_file_location("r87", R87_PATH)
r87 = importlib.util.module_from_spec(spec87)
spec87.loader.exec_module(r87)
core = r87.core

DATA_CUTOFF = "2026-11-11T15:00:00+08:00"
CUTOFF_TS = int(dt.datetime(2026, 11, 11, 15, 0, 0, tzinfo=dt.timezone.utc).timestamp())
START_TS = int(dt.datetime(2026, 8, 11, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
RNG_SEED = 2026111291
TOTAL_CHARTS = 60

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
PAIRS = ((5, 10, 20), (10, 20, 35), (20, 35, 60))
TFS = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
LOOKBACK = 72


def fmt_ts(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def eval_s0388_relay(
    ser: Dict[str, Any],
    pv: Any,
    J: int,
    f: int,
    s: int,
    ctx_m: int,
    side: int,
) -> Optional[Dict[str, Any]]:
    if J < 75 or J >= ser["n"]:
        return None
    at = float(pv.A[J])
    if not math.isfinite(at) or at <= 0:
        return None

    cr = pv.crosses()
    cr = cr[(cr <= J - 9) & (cr >= J - 26)]
    if len(cr) == 0:
        return None
    tc = int(cr[-1])
    span = J - tc
    if span < 10 or span > 25:
        return None
    if pv.contig[J] != pv.contig[tc] + span:
        return None

    g_seg = pv.g[tc : J + 1]
    vf_seg = pv.vf[tc : J + 1]
    vs_seg = pv.vs[tc : J + 1]
    if np.isnan(g_seg).any() or np.isnan(vf_seg).any() or np.isnan(vs_seg).any():
        return None

    if not bool(np.all(g_seg[1:] > 0.0)):
        return None

    inner = g_seg[4 : span - 3]
    if len(inner) == 0:
        return None
    rel_peak = 4 + int(np.argmax(inner))
    t_peak = tc + rel_peak
    if float(pv.g[t_peak]) < float(np.max(g_seg)) - 1e-9:
        return None

    open_bars = t_peak - tc
    close_bars = J - t_peak
    if not (5 <= open_bars <= 15 and 4 <= close_bars <= 13):
        return None
    ratio_cb_ob = close_bars / max(open_bars, 1)
    if not (0.40 <= ratio_cb_ob <= 2.20):
        return None

    g_peak_atr = float(pv.g[t_peak]) / at
    if not (0.75 <= g_peak_atr <= 2.30):
        return None

    pb_g = pv.g[t_peak + 1 : J + 1]
    min_pb_rel = int(np.argmin(pb_g))
    t_trough = t_peak + 1 + min_pb_rel
    if t_trough < J - 2:
        return None
    g_trough_atr = float(pv.g[t_trough]) / at
    g_J_atr = float(pv.g[J]) / at
    keep_min = g_trough_atr / g_peak_atr

    if not (0.06 <= keep_min <= 0.50 and g_trough_atr <= 0.55 and g_J_atr <= 0.65):
        return None

    end_s2 = max(t_peak + 2, t_trough + 1)
    vf1 = float(np.mean(pv.vf[tc + 1 : t_peak + 1])) / at
    vs1 = float(np.mean(pv.vs[tc + 1 : t_peak + 1])) / at
    vf2 = float(np.mean(pv.vf[t_peak + 1 : end_s2])) / at
    vs2 = float(np.mean(pv.vs[t_peak + 1 : end_s2])) / at
    min_vf2 = float(np.min(pv.vf[t_peak + 1 : end_s2])) / at
    vs_pb_arr = pv.vs[t_peak + 1 : end_s2] / at
    vs_pos_frac = float(np.mean(vs_pb_arr > -0.005))

    if not (vf1 >= 0.14 and vs1 >= 0.01 and (vs1 / vf1) <= 0.68):
        return None
    if not (
        vf2 <= 0.35 * vf1
        and min_vf2 >= -0.35
        and vs2 >= 0.85 * vs1
        and vs2 >= 0.06
        and vs2 > vf2 + 0.05
        and vs_pos_frac >= 0.85
    ):
        return None

    vf_J = float(pv.vf[J]) / at
    vf_prev = float(pv.vf[J - 1]) / at
    vs_J = float(pv.vs[J]) / at
    m3 = ser["M"][3]
    v3_J = float(side * (m3[J] - m3[J - 1])) / at if (np.isfinite(m3[J]) and np.isfinite(m3[J - 1])) else 0.0
    if not (v3_J >= 0.08 and vf_J > vf_prev and vf_J >= -0.02 and vs_J >= 0.02):
        return None

    m_s = ser["M"][s]
    m_ctx = ser["M"][ctx_m]
    m_60 = ser["M"][60]
    at_tc = float(pv.A[tc]) if (math.isfinite(pv.A[tc]) and pv.A[tc] > 0) else at
    ctx_at_tc = float(side * (m_s[tc] - m_ctx[tc])) / at_tc if np.isfinite(m_ctx[tc]) else 0.0
    m60_at_J = float(side * (m_s[J] - m_60[J])) / at if np.isfinite(m_60[J]) else 0.0
    if not (ctx_at_tc <= 0.85 and -0.80 <= m60_at_J <= 2.20):
        return None

    c_arr = ser["C"]
    pre_move = float(side * (c_arr[tc] - c_arr[max(0, tc - 30)])) / at_tc
    if pre_move > 4.5:
        return None

    relay_ratio = vs2 / max(vs1, 0.02)
    return {
        "tc": int(tc),
        "t_peak": int(t_peak),
        "t_trough": int(t_trough),
        "J": int(J),
        "span": int(span),
        "open_bars": int(open_bars),
        "close_bars": int(close_bars),
        "g_peak_atr": round(g_peak_atr, 4),
        "g_trough_atr": round(g_trough_atr, 4),
        "g_J_atr": round(g_J_atr, 4),
        "keep_min": round(keep_min, 4),
        "vf1": round(vf1, 4),
        "vs1": round(vs1, 4),
        "vs1_vf1_ratio": round(vs1 / vf1, 4),
        "vf2": round(vf2, 4),
        "vs2": round(vs2, 4),
        "vs2_vs1_ratio": round(relay_ratio, 4),
        "vf_J": round(vf_J, 4),
        "vs_J": round(vs_J, 4),
        "ctx_at_tc": round(ctx_at_tc, 4),
        "m60_at_J": round(m60_at_J, 4),
        "decel_only": bool(min_vf2 > 0.0),
    }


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

    bars_list = ser["prep"]["_bars"]
    opens = [float(b["open"]) for b in bars_list]
    highs = [float(b["high"]) for b in bars_list]
    lows = [float(b["low"]) for b in bars_list]
    closes = [float(b["close"]) for b in bars_list]
    mas = ser["M"]

    lo = float(min(lows[i0 : i1 + 1]))
    hi = float(max(highs[i0 : i1 + 1]))
    for m in MAS:
        arr = mas[m]
        for k in range(i0, i1 + 1):
            v = float(arr[k])
            if math.isfinite(v):
                if v < lo:
                    lo = v
                if v > hi:
                    hi = v
    span = (hi - lo) or 1.0
    lo -= 0.05 * span
    hi += 0.05 * span
    span = hi - lo

    def x_of(k: int) -> float:
        return pad_l + (k - i0 + 0.5) * pw / n

    def y_of(p: float) -> float:
        return pad_t + (hi - p) / span * ph

    out = [
        f'<svg class="chart-svg" data-chart="{chart_id}" data-nbars="{n}" '
        f' data-padl="{pad_l}" data-pw="{pw}" '
        f'viewBox="0 0 {W} {H}" width="100%" height="{H}" xmlns="http://www.w3.org/2000/svg">'
    ]
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#0f1115"/>')

    for g in range(1, 5):
        gy = pad_t + ph * g / 5
        gp = hi - span * g / 5
        out.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{W-pad_r}" y2="{gy:.1f}" stroke="#1c2029" stroke-width="1"/>')
        out.append(f'<text x="{W-pad_r+4}" y="{gy+3:.1f}" fill="#5b6270" font-size="10" font-family="monospace">{gp:.1f}</text>')

    tc_clamped = max(i0, min(i1, tc_idx))
    tp_clamped = max(i0, min(i1, t_peak_idx))
    x_tc = pad_l + (tc_clamped - i0) * pw / n
    x_tp = pad_l + (tp_clamped - i0 + 0.5) * pw / n
    x_j = pad_l + (i1 - i0 + 1) * pw / n
    if x_tp > x_tc:
        out.append(
            f'<rect class="model-band" x="{x_tc:.1f}" y="{pad_t}" width="{x_tp - x_tc:.1f}" height="{ph}" '
            f'fill="#38bdf8" fill-opacity="0.06" stroke="#38bdf8" stroke-opacity="0.25" stroke-dasharray="2,2"/>'
        )
    if x_j > x_tp:
        out.append(
            f'<rect class="model-band" x="{x_tp:.1f}" y="{pad_t}" width="{x_j - x_tp:.1f}" height="{ph}" '
            f'fill="#f59e0b" fill-opacity="0.08" stroke="#f59e0b" stroke-opacity="0.30" stroke-dasharray="2,2"/>'
        )

    out.append(
        f'<rect id="band-{chart_id}" x="0" y="{pad_t}" width="0" height="{ph}" '
        f'fill="#fde047" fill-opacity="0.14" stroke="#fde047" stroke-opacity="0.55" '
        f'stroke-dasharray="3,3" visibility="hidden"/>'
    )

    ex = x_of(entry_idx)
    out.append(
        f'<line x1="{ex:.1f}" y1="{pad_t}" x2="{ex:.1f}" y2="{H-pad_b}" '
        f'stroke="#eab308" stroke-dasharray="3,3" stroke-width="1.2"/>'
    )

    cw = max(1.6, pw / n * 0.64)
    for k in range(i0, i1 + 1):
        x = x_of(k)
        o, h, l, c = opens[k], highs[k], lows[k], closes[k]
        up = c >= o
        col = "#ef4444" if up else "#22c55e"
        y_hi, y_lo = y_of(h), y_of(l)
        y_o, y_c = y_of(o), y_of(c)
        out.append(f'<line x1="{x:.1f}" y1="{y_hi:.1f}" x2="{x:.1f}" y2="{y_lo:.1f}" stroke="{col}" stroke-width="1"/>')
        top = min(y_o, y_c)
        bh = max(1.2, abs(y_c - y_o))
        if up:
            out.append(
                f'<rect x="{x - cw/2:.1f}" y="{top:.1f}" width="{cw:.1f}" height="{bh:.1f}" '
                f'fill="#0f1115" stroke="{col}" stroke-width="1"/>'
            )
        else:
            out.append(f'<rect x="{x - cw/2:.1f}" y="{top:.1f}" width="{cw:.1f}" height="{bh:.1f}" fill="{col}"/>')

    fast_m, slow_m = [int(x) for x in pair_label.split("/")]
    for m in MAS:
        pts = []
        arr = mas[m]
        for k in range(i0, i1 + 1):
            v = float(arr[k])
            if math.isfinite(v):
                pts.append(f"{x_of(k):.1f},{y_of(v):.1f}")
        if len(pts) >= 2:
            is_pair = m in (fast_m, slow_m)
            w = 2.5 if is_pair else (1.4 if m in (5, 10, 20) else 1.1)
            op = 1.0 if is_pair else 0.65
            out.append(
                f'<polyline class="ma-line ma-{m}" data-m="{m}" fill="none" stroke="{MA_COLORS[m]}" '
                f'stroke-width="{w}" stroke-opacity="{op}" points="{" ".join(pts)}"/>'
            )

    ey = y_of(lows[entry_idx]) + 12 if direction == 1 else y_of(highs[entry_idx]) - 12
    tri = (
        f"{ex:.1f},{ey-8:.1f} {ex-5:.1f},{ey+2:.1f} {ex+5:.1f},{ey+2:.1f}"
        if direction == 1
        else f"{ex:.1f},{ey+8:.1f} {ex-5:.1f},{ey-2:.1f} {ex+5:.1f},{ey-2:.1f}"
    )
    out.append(f'<polygon points="{tri}" fill="#eab308"/>')

    step = 10
    for off in range(0, n, step):
        k = i1 - off
        x = x_of(k)
        lbl = "0" if off == 0 else f"-{off}"
        out.append(f'<line x1="{x:.1f}" y1="{H-pad_b}" x2="{x:.1f}" y2="{H-pad_b+4}" stroke="#4b5563"/>')
        out.append(
            f'<text x="{x:.1f}" y="{H-8}" text-anchor="middle" fill="#6b7280" '
            f'font-size="10" font-family="monospace">{lbl}</text>'
        )

    out.append("</svg>")
    bar_labels = [f"-{i1 - k}" if k < i1 else "0" for k in range(i0, i1 + 1)]
    return "\n".join(out), bar_labels


def main() -> None:
    s388_files = glob.glob(str(ROOT / "strategy-research-v2/STR-V2-0012*/系统记录/samples/S-0388.json"))
    d388 = json.loads(Path(s388_files[0]).read_text(encoding="utf-8"))
    ser388 = r87.load_series(d388["contract_id"], "60m", set(MAS))
    J388 = r87.find_bar(ser388, int(d388["main_judgment_time"]), exact=False)
    pv388 = r87.PairView(ser388, 10, 20, -1)
    ev388 = eval_s0388_relay(ser388, pv388, J388, 10, 20, 35, -1)
    print("Check S-0388 (MA10/20):", ev388 is not None, ev388)

    candidates: List[Dict[str, Any]] = []
    series_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for u_item in core.UNIVERSE_INSTRUMENTS:
        root = u_item[0] if isinstance(u_item, (tuple, list)) else str(u_item).replace("KQ.i@", "")
        sym = f"KQ.i@{root}" if root != "SSE.000852" else "SSE.000852"
        cid = f"tianqin:{sym}"
        for tf in TFS:
            ser = r87.load_series(cid, tf, set(MAS))
            if ser is None:
                continue
            times = ser["times"]
            n = ser["n"]
            for (f, s, ctx_m) in PAIRS:
                pair_lbl = f"{f}/{s}"
                for side in (1, -1):
                    pv = r87.PairView(ser, f, s, side)
                    last_accepted_j = -999
                    for j in range(80, n):
                        ts = int(times[j])
                        if ts < START_TS or ts > CUTOFF_TS:
                            continue
                        if j - last_accepted_j < 8:
                            continue
                        ev = eval_s0388_relay(ser, pv, j, f, s, ctx_m, side)
                        if ev is None:
                            continue
                        last_accepted_j = j
                        candidates.append(
                            {
                                "symbol": sym,
                                "tf": tf,
                                "entry_idx": j,
                                "entry_time": fmt_ts(ts),
                                "direction": side,
                                "pair": pair_lbl,
                                "pf": f,
                                "ps": s,
                                **ev,
                            }
                        )

    print(f"Total S-0388 relay candidates in last 3 months: {len(candidates)}")
    print("By pair:", Counter(c["pair"] for c in candidates))
    print("By tf:", Counter(c["tf"] for c in candidates))

    # Prioritize candidates where vs2 >= vs1 (slow MA accelerates in Stage 2 just like S-0388)
    accel_pool = [c for c in candidates if c["vs2_vs1_ratio"] >= 1.0]
    print(f"Strict slow-MA acceleration pool (vs2 >= vs1): {len(accel_pool)}")

    rng = random.Random(RNG_SEED)
    rng.shuffle(accel_pool)

    p10_20 = [c for c in accel_pool if c["pair"] == "10/20"]
    p5_10 = [c for c in accel_pool if c["pair"] == "5/10"]
    p20_35 = [c for c in accel_pool if c["pair"] == "20/35"]

    sym_cap = 6
    sym_cnt: Counter = Counter()
    picked: List[Dict[str, Any]] = []

    def take_from_pool(pool: List[Dict[str, Any]], quota: int) -> None:
        by_tf: Dict[str, List[Dict[str, Any]]] = {}
        for c in pool:
            by_tf.setdefault(c["tf"], []).append(c)
        buckets = list(by_tf.values())
        rng.shuffle(buckets)
        taken = 0
        progress = True
        while taken < quota and progress:
            progress = False
            for b in buckets:
                while b:
                    cand = b.pop(0)
                    if sym_cnt[cand["symbol"]] >= sym_cap:
                        continue
                    picked.append(cand)
                    sym_cnt[cand["symbol"]] += 1
                    taken += 1
                    progress = True
                    break
                if taken >= quota:
                    break

    take_from_pool(p10_20, 30)
    take_from_pool(p5_10, 18)
    take_from_pool(p20_35, 12)

    assert len(picked) == TOTAL_CHARTS, f"Expected {TOTAL_CHARTS}, got {len(picked)}"
    rng.shuffle(picked)

    for c in picked:
        key = (c["symbol"], c["tf"])
        if key not in series_cache:
            series_cache[key] = r87.load_series(f"tianqin:{c['symbol']}", c["tf"], set(MAS))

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
    <span class="pair-hint" title="模型识别的均线对（已加粗显示）">识别档位：MA{c['pair'].replace('/', ' / MA')}（一阶段 {c['open_bars']}根 · 二阶段 {c['close_bars']}根）</span>
    <span class="status" id="st-{idx}">未选</span>
  </div>
  {svg}
  <div class="controls">
    <div class="btns">
      <button type="button" class="b-yes" onclick="pick({idx},'yes')">符合 S-0388 形态</button>
      <button type="button" class="b-no"  onclick="pick({idx},'no')">不符合</button>
      <button type="button" class="b-unk" onclick="pick({idx},'unk')">不确定</button>
    </div>
    <div class="chips" data-for="{idx}">
      <span class="chip" onclick="toggleChip({idx},this)">很像 S-0388</span>
      <span class="chip" onclick="toggleChip({idx},this)">快慢线接力很顺</span>
      <span class="chip" onclick="toggleChip({idx},this)">收口鱼嘴漂亮</span>
      <span class="chip" onclick="toggleChip({idx},this)">还是走太远/老趋势</span>
      <span class="chip" onclick="toggleChip({idx},this)">鼓包太小/太扁</span>
      <span class="chip" onclick="toggleChip({idx},this)">回调太深/快穿了</span>
      <span class="chip" onclick="toggleChip({idx},this)">太乱/大周期逆风</span>
      <span class="chip" onclick="toggleChip({idx},this)">慢线不够顺</span>
      <span class="chip" onclick="toggleChip({idx},this)">K线太急/不敢追</span>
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

    (OUT_DIR / "round5_key.json").write_text(
        json.dumps(key_out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    legend_items = " ".join(
        f'<span class="leg"><i style="background:{MA_COLORS[m]}"></i>MA{m}</span>'
        for m in MAS
    )

    page = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<title>S-trend 眼光检验 · 第 5 轮（S-0388 快慢线动态接力 4 条件 · 近3个月 60 张）</title>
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
<h1>S-trend 眼光检验 · 第 5 轮（按 S-0388 快慢线动态接力 4 条件独立筛选 · 近3个月 60 张）</h1>
<div class="sub">
  本轮<b>完全脱离现成三档齿轮</b>，直接按 <code>STR-V2-0012/S-0388</code> 的 4 条动态接力规律在近 3 个月筛选：<br/>
  ① <b>起点未走老</b>（交叉时慢线刚起步，离更慢一级均线 ≤0.85 ATR，排除走飞的超大 trend）；② <b>紧凑对称</b>（一阶段拉开 5~15 根，二阶段收口 4~13 根，总长 10~25 根）；③ <b>快慢线速度接力</b>（一阶段快冲慢缓 $\bar v_s^{{(1)}} \le 0.68\bar v_f^{{(1)}}$ → 二阶段快线走平/微回头，<b>慢线加速追赶 $\bar v_s^{{(2)}} \ge \bar v_s^{{(1)}}$</b>）；④ <b>收口贴拢不重交（谷值收至峰值 6%~50% 且 ≤0.55 ATR）+ 判断点重新发散</b>。
</div>
<div class="topbar">
  <div class="legends">
    {legend_items}
    <span style="color:#eab308">┊ 入场K (0)</span>
    <span class="band-hint" onclick="toggleModelBand()">切换显示：模型两阶段背景框</span>
  </div>
  <div class="summary" id="sum">已标 0 / {TOTAL_CHARTS}（符合 0 · 不符合 0 · 不确定 0）</div>
  <div class="act">
    <button onclick="copyAll()">复制全部标注</button>
    <button class="sec" onclick="downloadAll()">下载成文件</button>
    <button class="sec" onclick="resetAll()">清空重来</button>
  </div>
</div>
<div class="grid">
{''.join(cards_html)}
</div>
<textarea id="out" readonly placeholder="点上面的「复制全部标注」后，这里也会出现 JSON，直接复制贴给我就行"></textarea>
<script>
const KEY = 's_trend_eye_round5_v1';
const TOTAL = {TOTAL_CHARTS};
const BAR_LABELS = {json.dumps(bar_labels_ref)};
let state = JSON.parse(localStorage.getItem(KEY) || '{{}}');
function ensure(i){{
  if(!state[i]) state[i]={{choice:null,chips:[],note:'',pair:null,range:null}};
  if(!state[i].chips) state[i].chips=[];
}}
function toggleModelBand(){{
  document.body.classList.toggle('hide-model-band');
}}
function syncUI(){{
  let y=0,n=0,u=0;
  for(let i=1;i<=TOTAL;i++){{
    const s = state[i] || {{}};
    const card = document.getElementById('card-'+i);
    const st = document.getElementById('st-'+i);
    card.classList.remove('st-yes','st-no','st-unk');
    card.querySelectorAll('.btns button').forEach(b=>b.classList.remove('active'));
    if(s.choice==='yes'){{ y++; card.classList.add('st-yes'); card.querySelector('.b-yes').classList.add('active'); st.textContent='✓ 符合'; }}
    else if(s.choice==='no'){{ n++; card.classList.add('st-no'); card.querySelector('.b-no').classList.add('active'); st.textContent='✗ 不符合'; }}
    else if(s.choice==='unk'){{ u++; card.classList.add('st-unk'); card.querySelector('.b-unk').classList.add('active'); st.textContent='? 不确定'; }}
    else {{ st.textContent='未选'; }}
    const chips = new Set(s.chips||[]);
    card.querySelectorAll('.chip').forEach(c=>c.classList.toggle('on', chips.has(c.textContent)));
    card.querySelectorAll('.pchip').forEach(c=>c.classList.toggle('on', c.dataset.p===s.pair));
    highlightPair(card, s.pair || card.dataset.defaultPair);
    renderBand(i, s.range);
    document.getElementById('note-'+i).value = s.note || '';
  }}
  document.getElementById('sum').textContent = `已标 ${{y+n+u}} / ${{TOTAL}}（符合 ${{y}} · 不符合 ${{n}} · 不确定 ${{u}}）`;
  localStorage.setItem(KEY, JSON.stringify(state));
}}
function highlightPair(card, pair){{
  const sel = pair ? pair.split('/').map(Number) : [];
  card.querySelectorAll('.ma-line').forEach(ln=>{{
    const m = Number(ln.dataset.m);
    if(sel.length===0){{
      ln.setAttribute('stroke-width', (m===5||m===10||m===20)?'1.5':'1.15');
      ln.setAttribute('stroke-opacity', '0.9');
    }} else if(sel.includes(m)){{
      ln.setAttribute('stroke-width', '2.6');
      ln.setAttribute('stroke-opacity', '1');
    }} else {{
      ln.setAttribute('stroke-width', '1.0');
      ln.setAttribute('stroke-opacity', '0.32');
    }}
  }});
}}
function renderBand(i, rg){{
  const svg = document.querySelector(`svg[data-chart="${{i}}"]`);
  const band = document.getElementById('band-'+i);
  const txt = document.getElementById('rg-'+i);
  if(!rg){{ band.setAttribute('visibility','hidden'); txt.textContent='未标（蓝框=一阶段拉开，橙框=二阶段收口）'; return; }}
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
  const out = {{round:5, total:TOTAL, exported_at:new Date().toISOString(), items:[]}};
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
  navigator.clipboard && navigator.clipboard.writeText(txt);
}}
function downloadAll(){{
  const txt = buildPayload();
  const blob = new Blob([txt], {{type:'application/json'}});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'round5_labels.json';
  a.click();
}}
function resetAll(){{
  if(confirm('确定清空这一轮的所有标注？')){{ state={{}}; localStorage.removeItem(KEY); syncUI(); }}
}}
syncUI();
</script>
</body></html>"""

    (OUT_DIR / "round5.html").write_text(page, encoding="utf-8")
    print(f"Wrote {OUT_DIR / 'round5.html'} and {OUT_DIR / 'round5_key.json'}")
    print("Pair distribution in 60 charts:", Counter(c["pair"] for c in picked))
    print("TF distribution in 60 charts:", Counter(c["tf"] for c in picked))


if __name__ == "__main__":
    main()
