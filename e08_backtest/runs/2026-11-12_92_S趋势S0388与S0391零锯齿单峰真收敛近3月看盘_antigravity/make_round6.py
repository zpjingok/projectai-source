#!/usr/bin/env python3
"""
Run 92: S趋势 S-0388 与 S-0391 零锯齿单峰真收敛近 3 月看盘 (round6.html)
- 依据 ZPJ 对 ref_s0388_s0391.html 的确认：
  1. 重点对齐 STR-V2-0012/S-0388 (s60m, MA10/20: open=7, close=6, span=13) 与 STR-V2-0012/S-0391 (s120m, MA5/10: open=3, close=4, span=7)；
  2. 明确剔除 STR-V2-0012/S-0392 的两处毛病：
     - 一阶段快线在中途（如 S-0392 的 -11 bar）出现「微小减缓又加速」的二次折返（一阶段快线必须一股作气拉开，速度触顶后平滑递减进入二阶段，严禁中途减缓后再加速 > +0.035 ATR）；
     - 二阶段回调时间过长（S-0392 回调了 10 根、总跨度 17 根；严格限制 5/10 二阶段 3~6 根、10/20 二阶段 4~8 根，且 close_bars <= open_bars + 1）；
  3. 修正 Run 91 的三个漏洞：
     - 起点背景真收敛：交叉点 tc 处 max(MA20, MA35, MA60) - min(MA20, MA35, MA60) <= 1.25 ATR（S-0388 为 0.12 ATR，S-0391 为 0.23 ATR），彻底封杀大逆势深 V 与大单边老趋势；
     - 间距 g 严格单峰（一阶段单调张开，二阶段单调收口至 J-1 或 J），快线速度 vf 全程零锯齿（仅 1 次平滑呼吸：+ -> 0/微负 -> +，方向切换 <= 2，加减速折返 <= 2）；
     - 二阶段慢线稳步加速（vs2_mean >= vs1_mean 且 vs[J] >= vs[t_peak]），且二阶段 K 线回抽触及快线后，在判断点 J 以顺势实体 K 线突破快线。
  4. 同时纳入天勤原生周期（5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d）与由 15m 按交易时段拼出的软件切法周期（s30m, s60m, s120m，与 S-0388/S-0391 完全同源）。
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

R76_PATH = ROOT / "e08_backtest" / "runs" / "2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity" / "run.py"
spec76 = importlib.util.spec_from_file_location("r76", R76_PATH)
r76 = importlib.util.module_from_spec(spec76)
spec76.loader.exec_module(r76)

DATA_CUTOFF = "2026-11-11T15:00:00+08:00"
CUTOFF_TS = int(dt.datetime(2026, 11, 11, 15, 0, 0, tzinfo=dt.timezone.utc).timestamp())
START_TS = int(dt.datetime(2026, 8, 11, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
RNG_SEED = 2026111292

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


def check_s0388_s0391_exact(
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
        min_ob, max_ob = 3, 7
        min_cb, max_cb = 3, 6
    else:
        min_span, max_span = 9, 16
        min_ob, max_ob = 5, 10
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
        return None, f"ob_cb({open_bars},{close_bars})"
    # Crucial: pullback cannot be longer than opening + 1 (kills S-0392 where close=10 > open=7!)
    if close_bars > open_bars + 1:
        return None, "cb_too_long"

    g_peak = float(g_seg[rel_peak])
    if not (0.55 <= g_peak <= 2.10):
        return None, f"g_peak({g_peak:.2f})"

    dg_open = np.diff(g_seg[: rel_peak + 1])
    if float(np.min(dg_open)) < -0.025:
        return None, "dg_open_dip"

    pb_g = g_seg[rel_peak + 1 :]
    min_pb_rel = int(np.argmin(pb_g))
    t_trough = t_peak + 1 + min_pb_rel
    if t_trough < J - 1:
        return None, "trough_early"
    dg_close = np.diff(g_seg[rel_peak : (t_trough - tc) + 1])
    if float(np.max(dg_close)) > 0.015:
        return None, "dg_close_bump"

    g_trough = float(pv.g[t_trough]) / at
    g_J = float(g_seg[-1])
    keep_min = g_trough / g_peak
    if not (0.06 <= keep_min <= 0.48 and g_trough <= 0.48 and g_J <= 0.55):
        return None, f"pinch({keep_min:.2f},{g_trough:.2f})"

    # Stage 1 fast MA: no mid-Stage-1 pause & re-acceleration (kills S-0392 bar -11!)
    vf_s1 = vf_seg[1 : rel_peak + 1]
    min_s1_req = 0.03 if f == 10 else 0.08
    max_s1_req = 0.16 if f == 10 else 0.24
    if float(np.min(vf_s1)) < min_s1_req or float(np.max(vf_s1)) < max_s1_req:
        return None, "vf_s1_weak"
    acc_s1 = np.diff(vf_s1)
    had_drop = False
    drop_thr = -0.045 if f == 10 else -0.035
    reacc_thr = 0.045 if f == 10 else 0.035
    for dv in acc_s1:
        if dv < drop_thr:
            had_drop = True
        elif had_drop and dv > reacc_thr:
            return None, "s1_pause_reaccel"

    # Stage 2 fast MA: single smooth dip/flatten, then turn up at J
    vf_all = vf_seg[1:]
    sg = [1 if x > 0.015 else (-1 if x < -0.015 else 0) for x in vf_all]
    sg_nz = [x for x in sg if x != 0]
    dir_changes = sum(1 for a, b in zip(sg_nz, sg_nz[1:]) if a != b)
    if dir_changes > 2:
        return None, f"dir_changes({dir_changes})"

    acc_all = np.diff(vf_all)
    wiggle_thr = 0.035 if f == 10 else 0.03
    asg = [1 if x > wiggle_thr else (-1 if x < -wiggle_thr else 0) for x in acc_all]
    asg_nz = [x for x in asg if x != 0]
    vf_wiggles = sum(1 for a, b in zip(asg_nz, asg_nz[1:]) if a != b)
    if vf_wiggles > 2:
        return None, f"vf_wiggles({vf_wiggles})"

    vf_s2_pre = vf_seg[rel_peak + 1 : -1]
    if len(vf_s2_pre) == 0 or float(np.min(vf_s2_pre)) > 0.08 or float(np.min(vf_s2_pre)) < -0.25:
        return None, "vf_s2_range"
    if float(np.max(vf_s2_pre)) > 0.12:
        return None, "vf_s2_too_fast"

    vf_J_req = 0.06 if f == 10 else 0.12
    dvf_J_req = 0.05 if f == 10 else 0.10
    if not (float(vf_seg[-1]) >= vf_J_req and float(vf_seg[-1] - vf_seg[-2]) >= dvf_J_req):
        return None, f"vf_J({vf_seg[-1]:.2f})"

    # Slow MA relay: positive throughout, accelerates in Stage 2
    vs_s1 = vs_seg[1 : rel_peak + 1]
    vs_s2 = vs_seg[rel_peak + 1 :]
    if float(np.min(vs_seg[1:])) < 0.015:
        return None, "vs_neg"
    vs1_mean = float(np.mean(vs_s1))
    vs2_mean = float(np.mean(vs_s2))
    vs_J_req = 0.08 if f == 10 else 0.14
    if not (
        vs1_mean <= 0.62 * float(np.mean(vf_s1))
        and vs2_mean >= 1.05 * vs1_mean
        and float(vs_seg[-1]) >= vs_J_req
        and float(vs_seg[-1]) >= float(vs_seg[rel_peak]) - 0.01
    ):
        return None, "vs_relay"

    # Price C action: pullback touches/crosses fast MA, then strong impulse bar at J
    C = ser["C"]
    O = [float(b["open"]) for b in ser["prep"]["_bars"]]
    Mf = ser["M"][f]
    c_minus_mf_s2 = [side * (C[k] - Mf[k]) / at for k in range(t_peak + 1, J)]
    if min(c_minus_mf_s2) > 0.15:
        return None, "no_price_pb_to_mf"
    body_J = float(side * (C[J] - O[J]) / at)
    if not (body_J >= 0.35 and side * (C[J] - Mf[J]) / at >= 0.20):
        return None, f"bar_J({body_J:.2f})"

    # Background convergence at tc: M20, M35, M60 tightly clustered at tc!
    at_tc = float(pv.A[tc]) if (np.isfinite(pv.A[tc]) and pv.A[tc] > 0) else at
    bg_tc = [float(ser["M"][m][tc]) for m in (20, 35, 60)]
    if any(not np.isfinite(x) for x in bg_tc):
        return None, "bg_nan"
    spread_20_60_tc = (max(bg_tc) - min(bg_tc)) / at_tc
    if spread_20_60_tc > 1.25:
        return None, f"bg_spread_tc({spread_20_60_tc:.2f})"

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
            w = 2.6 if is_pair else (1.3 if m in (5, 10, 20) else 1.0)
            op = 1.0 if is_pair else 0.55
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
    for sid, f, s in [("S-0388", 10, 20), ("S-0391", 5, 10), ("S-0392", 10, 20)]:
        fp = glob.glob(str(ROOT / f"strategy-research-v2/STR-V2-0012*/系统记录/samples/{sid}.json"))[0]
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        snap_bars = r76.load_frozen_snapshot_bars(d.get("snapshot_path", ""))
        ser = r87.build_series(snap_bars, set(MAS))
        J = r87.find_bar(ser, int(d["main_judgment_time"]), exact=False)
        pv = r87.PairView(ser, f, s, -1)
        res, reason = check_s0388_s0391_exact(ser, pv, J, f, s, -1)
        print(f"Verify {sid} ({f}/{s}): {reason} -> {res}")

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
                        ev, _ = check_s0388_s0391_exact(ser, pv, j, f, s, side)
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

    print(f"Total exact S-0388/S-0391 candidates in last 3 months: {len(candidates)}")
    print("By pair:", Counter(c["pair"] for c in candidates))
    print("By tf:", Counter(c["tf"] for c in candidates))

    rng = random.Random(RNG_SEED)
    rng.shuffle(candidates)
    picked = candidates
    total_charts = len(picked)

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
    <span class="pair-hint" title="模型识别的均线对（已加粗显示）">识别档位：MA{c['pair'].replace('/', ' / MA')}（一阶段 {c['open_bars']}根 · 二阶段 {c['close_bars']}根 · 起点收敛 {c['spread_20_60_tc']}ATR）</span>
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
      <span class="chip" onclick="toggleChip({idx},this)">很像 S-0388/0391</span>
      <span class="chip" onclick="toggleChip({idx},this)">一阶段弧度干净</span>
      <span class="chip" onclick="toggleChip({idx},this)">二阶段慢线顶得稳</span>
      <span class="chip" onclick="toggleChip({idx},this)">一阶段有折返/不顺</span>
      <span class="chip" onclick="toggleChip({idx},this)">二阶段回调太长</span>
      <span class="chip" onclick="toggleChip({idx},this)">鼓包太小/太扁</span>
      <span class="chip" onclick="toggleChip({idx},this)">背景还是乱/逆风</span>
      <span class="chip" onclick="toggleChip({idx},this)">已经走太远</span>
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

    (OUT_DIR / "round6_key.json").write_text(
        json.dumps(key_out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    legend_items = " ".join(
        f'<span class="leg"><i style="background:{MA_COLORS[m]}"></i>MA{m}</span>'
        for m in MAS
    )

    page = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<title>S-trend 眼光检验 · 第 6 轮（严卡 S-0388 / S-0391 零锯齿单峰真收敛 · 近3个月全量 {total_charts} 张）</title>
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
<h1>S-trend 眼光检验 · 第 6 轮（严卡 S-0388 / S-0391 零锯齿单峰真收敛 · 近3个月全量 {total_charts} 张）</h1>
<div class="sub">
  本轮严格对齐 <code>STR-V2-0012/S-0388</code>（s60m MA10/20：拉开7根+收口6根）与 <code>STR-V2-0012/S-0391</code>（s120m MA5/10：拉开3根+收口4根），并直接封杀 <code>S-0392</code> 的两处缺陷：<br/>
  ① <b>起点真收敛</b>：交叉处 MA20/35/60 三线极差 ≤ 1.25 ATR（绝无大逆势深V或走飞的老趋势）；<br/>
  ② <b>严禁 S-0392 式一阶段中途减缓再加速</b>：一阶段快线必须一口气拉开，触顶后平滑递减进入二阶段，中途出现减缓又加速直接淘汰；<br/>
  ③ <b>严禁 S-0392 式二阶段回调过长</b>：5/10 二阶段限 3~6 根、10/20 限 4~8 根，且二阶段根数 ≤ 一阶段根数 + 1；<br/>
  ④ <b>间距严格单峰 + 快线零锯齿 + 二阶段慢线加速追赶 + 判断点有力突破快线</b>。近 3 个月全品种全周期（含 s30m/s60m/s120m）满足条件共 <b>{total_charts} 张</b>，全部列出。
</div>
<div class="topbar">
  <div class="legends">
    {legend_items}
    <span style="color:#eab308">┊ 入场K (0)</span>
    <span class="band-hint" onclick="toggleModelBand()">切换显示：模型两阶段背景框</span>
  </div>
  <div class="summary" id="sum">已标 0 / {total_charts}（符合 0 · 不符合 0 · 不确定 0）</div>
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
const KEY = 's_trend_eye_round6_v1';
const TOTAL = {total_charts};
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
  const out = {{round:6, total:TOTAL, exported_at:new Date().toISOString(), items:[]}};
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
  a.download = 'round6_labels.json';
  a.click();
}}
function resetAll(){{
  if(confirm('确定清空这一轮的所有标注？')){{ state={{}}; localStorage.removeItem(KEY); syncUI(); }}
}}
syncUI();
</script>
</body></html>"""

    (OUT_DIR / "round6.html").write_text(page, encoding="utf-8")
    print(f"Wrote {OUT_DIR / 'round6.html'} and {OUT_DIR / 'round6_key.json'} ({total_charts} charts)")


if __name__ == "__main__":
    main()
