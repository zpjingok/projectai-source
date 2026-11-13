#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 94 看图网页生成脚本：
基于 Run 93 检测器在最近 1 年 p 指数与 sh 指数 3m~240m 周期上的扫描结果，生成两阶段图库：
- Part 1: 固化入场信号（20 张：p 10 + sh 10）
- Part 2: 只满足形态、未触发入场（53 张：p 25 + sh 28）
排序：按 品种 → 周期 → 时间 严格排序。
排版：一行 2 张（>=900px），窄屏 1 张（<900px）。
均线：快线慢线加粗，其他均线调淡。
底带：Stage 1 浅蓝底带，Stage 2 浅橙底带。
交互：符合/不符合/不确定，8大原因标签+其他，备注框，顶部复制全部备注与保存到 localStorage。
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))

RUN93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
sys.path.insert(0, str(RUN93_DIR))

spec87 = importlib.util.spec_from_file_location("r87", ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py")
r87 = importlib.util.module_from_spec(spec87)
spec87.loader.exec_module(r87)

import s_curve_detector

RUN_DIR = Path(__file__).resolve().parent
SCRATCH_RESULTS = Path("/Users/zpjing/.gemini/antigravity/brain/94904b57-66b5-4b38-8942-cefee5e4076f/scratch/scan_run93_results.json")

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

TF_ORDER = {"3m": 0, "5m": 1, "10m": 2, "15m": 3, "30m": 4, "60m": 5, "120m": 6, "240m": 7}
SYM_ORDER = {"KQ.i@DCE.p": 0, "KQ.i@CZCE.SH": 1}
LOOKBACK = 72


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

    # 背景参考格线
    for g in range(5):
        gy = pad_t + g * ph / 4
        gv = hi - g * span / 4
        out.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{pad_l+pw}" y2="{gy:.1f}" stroke="#1e222d" stroke-width="1"/>')
        out.append(f'<text x="{pad_l+pw+5}" y="{gy+4:.1f}" fill="#6b7280" font-size="10">{gv:.1f}</text>')

    # 底带位置
    k_tc = max(0, tc_idx - i0)
    k_pk = max(0, t_peak_idx - i0)
    k_en = n - 1
    x_tc = pad_l + k_tc * pw / n
    x_pk = pad_l + (k_pk + 0.5) * pw / n
    x_en = pad_l + (k_en + 1) * pw / n

    # Stage 1: 张口浅蓝底带
    out.append(
        f'<rect class="model-band" x="{x_tc:.1f}" y="{pad_t}" width="{max(2.0, x_pk - x_tc):.1f}" height="{ph}" '
        f'fill="#38bdf8" fill-opacity="0.10" stroke="#38bdf8" stroke-opacity="0.45" stroke-dasharray="3,3"/>'
    )
    # Stage 2: 收口浅橙底带
    out.append(
        f'<rect class="model-band" x="{x_pk:.1f}" y="{pad_t}" width="{max(2.0, x_en - x_pk):.1f}" height="{ph}" '
        f'fill="#f59e0b" fill-opacity="0.10" stroke="#f59e0b" stroke-opacity="0.45" stroke-dasharray="3,3"/>'
    )

    # 交互式黄色自定义框
    out.append(
        f'<rect id="band-{chart_id}" x="0" y="{pad_t}" width="0" height="{ph}" '
        f'fill="#fbbf24" fill-opacity="0.18" stroke="#fbbf24" stroke-opacity="0.75" '
        f'stroke-width="1" visibility="hidden" pointer-events="none"/>'
    )

    # 绘制 K 线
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

    # 绘制均线（快线慢线加粗，其余淡化）
    pf_s, ps_s = [int(x) for x in pair_label.split("/")]
    for m in MAS:
        arr = ser["M"][m][i0 : i1 + 1]
        pts = [f"{x_of(k):.1f},{y_of(float(arr[k])):.1f}" for k in range(n) if np.isfinite(arr[k])]
        if len(pts) >= 2:
            is_pair = m in (pf_s, ps_s)
            sw = "2.8" if is_pair else "1.0"
            op = "1.0" if is_pair else "0.32"
            out.append(
                f'<polyline fill="none" stroke="{MA_COLORS[m]}" stroke-width="{sw}" '
                f'stroke-opacity="{op}" points="{" ".join(pts)}"/>'
            )

    # 最后一根 K 线定位虚线与箭头
    cx_last = x_of(n - 1)
    out.append(
        f'<line x1="{cx_last:.1f}" y1="{pad_t}" x2="{cx_last:.1f}" y2="{pad_t+ph}" '
        f'stroke="#fbbf24" stroke-width="1" stroke-dasharray="3,3" stroke-opacity="0.8"/>'
    )
    if direction == 1:
        ay = y_of(Lo[-1]) + 12
        out.append(f'<polygon points="{cx_last:.1f},{ay-9:.1f} {cx_last-5:.1f},{ay:.1f} {cx_last+5:.1f},{ay:.1f}" fill="#ef4444"/>')
    else:
        ay = y_of(Hi[-1]) - 12
        out.append(f'<polygon points="{cx_last:.1f},{ay+9:.1f} {cx_last-5:.1f},{ay:.1f} {cx_last+5:.1f},{ay:.1f}" fill="#22c55e"/>')

    # 底部横向刻度标签
    for k in range(0, n, 10):
        rel = k - (n - 1)
        out.append(f'<text x="{x_of(k):.1f}" y="{H-7}" fill="#6b7280" font-size="10" text-anchor="middle">{rel}</text>')
    out.append(f'<text x="{cx_last:.1f}" y="{H-7}" fill="#fbbf24" font-size="10" text-anchor="middle" font-weight="bold">0</text>')
    out.append("</svg>")

    bar_labels = [f"-{i1 - k}" if k < i1 else "0" for k in range(i0, i1 + 1)]
    return "\n".join(out), bar_labels


def build_page() -> None:
    data = json.loads(SCRATCH_RESULTS.read_text(encoding="utf-8"))

    part1_items = []
    part2_items = []

    for sym_code in ["KQ.i@DCE.p", "KQ.i@CZCE.SH"]:
        sym_name = "p指数" if "DCE.p" in sym_code else "sh指数"
        tfs = data[sym_code]["tfs"]
        for tf in ["3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m"]:
            info = tfs[tf]
            sig_evs = info["sc_either"]["events"]
            std_evs = info["sc_std"]["events"]

            # Part 1 入场信号
            for ev in sig_evs:
                part1_items.append({
                    "part": 1,
                    "symbol": sym_code,
                    "sym_name": sym_name,
                    "tf": tf,
                    "tf_order": TF_ORDER[tf],
                    "sym_order": SYM_ORDER[sym_code],
                    "time": ev["time"],
                    "j": ev["j"],
                    "pair": ev["pair"],
                    "side": 1 if ev["side"] == "long" else -1,
                    "side_lbl": "做多 ▲" if ev["side"] == "long" else "做空 ▼",
                    "details": ev["details"],
                    "mode_type": ev.get("mode_type", "either"),
                    "is_signal": True,
                })

            # Part 2 只满足形态、未触发入场（排除与 Part 1 接近的重合事件）
            for std in std_evs:
                is_overlap = any(
                    sig["pair"] == std["pair"] and sig["side"] == std["side"] and abs(sig["j"] - std["j"]) <= 3
                    for sig in sig_evs
                )
                if not is_overlap:
                    part2_items.append({
                        "part": 2,
                        "symbol": sym_code,
                        "sym_name": sym_name,
                        "tf": tf,
                        "tf_order": TF_ORDER[tf],
                        "sym_order": SYM_ORDER[sym_code],
                        "time": std["time"],
                        "j": std["j"],
                        "pair": std["pair"],
                        "side": 1 if std["side"] == "long" else -1,
                        "side_lbl": "做多 ▲" if std["side"] == "long" else "做空 ▼",
                        "details": std["details"],
                        "mode_type": "morph_only",
                        "is_signal": False,
                    })

    # 排序：品种 → 周期 → 时间
    part1_items.sort(key=lambda x: (x["sym_order"], x["tf_order"], x["time"]))
    part2_items.sort(key=lambda x: (x["sym_order"], x["tf_order"], x["time"]))

    total_items = part1_items + part2_items
    total_count = len(total_items)

    print(f"Loaded Part 1: {len(part1_items)} (p: {sum(1 for x in part1_items if x['sym_name'] == 'p指数')}, sh: {sum(1 for x in part1_items if x['sym_name'] == 'sh指数')})")
    print(f"Loaded Part 2: {len(part2_items)} (p: {sum(1 for x in part2_items if x['sym_name'] == 'p指数')}, sh: {sum(1 for x in part2_items if x['sym_name'] == 'sh指数')})")
    print(f"Total charts: {total_count}")

    # 预加载行情 Series
    series_cache = {}
    for sym_code in ["KQ.i@DCE.p", "KQ.i@CZCE.SH"]:
        cid = f"tianqin:{sym_code}"
        for tf in ["3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m"]:
            ser = r87.load_series(cid, tf, set(MAS))
            if ser is not None:
                series_cache[(sym_code, tf)] = ser

    # 渲染 HTML
    chips_def = [
        "鼓包太小/太扁",
        "一阶段有折返/不顺",
        "慢线中途放缓",
        "回调太短",
        "回调太长",
        "入场K太猛",
        "应早一根",
        "应晚一根",
        "其他",
    ]

    key_items = []
    cards_html_part1 = []
    cards_html_part2 = []

    global_chart_id = 1
    sample_bar_labels = []

    for item in total_items:
        cid = global_chart_id
        sym_code = item["symbol"]
        tf = item["tf"]
        ser = series_cache[(sym_code, tf)]
        j = item["j"]
        side = item["side"]
        pair_lbl = item["pair"]
        tc = item["details"]["tc"]
        t_peak = item["details"]["t_peak"]

        svg_content, bar_labels = render_svg(ser, j, side, pair_lbl, tc, t_peak, cid)
        if not sample_bar_labels:
            sample_bar_labels = bar_labels

        key_items.append({
            "id": cid,
            "part": item["part"],
            "symbol": sym_code,
            "sym_name": item["sym_name"],
            "tf": tf,
            "time": item["time"],
            "side": side,
            "pair": pair_lbl,
            "entry_idx": j,
            "tc": tc,
            "t_peak": t_peak,
            "details": item["details"],
            "is_signal": item["is_signal"],
            "mode_type": item["mode_type"],
        })

        chips_html = "".join([f'<span class="chip" onclick="toggleChip({cid}, this)">{c}</span>' for c in chips_def])
        dir_class = "long" if side == 1 else "short"

        # 详细参数提示
        dtl = item["details"]
        perp = dtl.get("perp_px", "-")
        w_open = dtl.get("wedge_open", "-")
        w_close = dtl.get("wedge_close", "-")
        s_bend = dtl.get("slow_bend", "-")
        param_desc = f"一阶段 {t_peak - tc}根 · 二阶段 {j - t_peak}根 · 法向厚度 {perp}px · 张/收角 {w_open}°/{w_close}° · 慢线上弯 {s_bend}°"

        badge_type = '<span class="badge sig">固化入场信号</span>' if item["is_signal"] else '<span class="badge morph">纯形态(未入场)</span>'

        card_html = f"""
<div class="card" id="card-{cid}" data-id="{cid}">
  <div class="card-head">
    <span class="num">#{cid:02d}</span>
    <span class="sym">{item["sym_name"]}</span>
    <span class="tf-badge">{tf}</span>
    <span class="time">{item["time"]}</span>
    <span class="dir {dir_class}">{item["side_lbl"]}</span>
    <span class="pair-hint">MA{pair_lbl}</span>
    {badge_type}
    <span class="status" id="st-{cid}">未选</span>
  </div>
  <div class="card-sub">{param_desc}</div>
  {svg_content}
  <div class="controls">
    <div class="btns">
      <button type="button" class="b-yes" onclick="pick({cid}, 'yes')">✓ 符合</button>
      <button type="button" class="b-no" onclick="pick({cid}, 'no')">✗ 不符合</button>
      <button type="button" class="b-unk" onclick="pick({cid}, 'unk')">? 不确定</button>
    </div>
    <div class="chips">
      {chips_html}
    </div>
    <div class="note-row">
      <input type="text" class="note" id="note-{cid}" placeholder="备注 / 原因补充..." oninput="saveNote({cid})"/>
    </div>
    <div class="bulge-row">
      <span>标出鼓包范围：</span>
      <span class="range-txt" id="rg-{cid}">未标（蓝框=一阶段张口，橙框=二阶段收口）</span>
      <button type="button" class="b-clr" onclick="clearRange({cid})">清除重标</button>
    </div>
  </div>
</div>
"""
        if item["part"] == 1:
            cards_html_part1.append(card_html)
        else:
            cards_html_part2.append(card_html)

        global_chart_id += 1

    # 生成完整 HTML
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>S-trend 看图 · Run 94（最近1年 p 与 sh 原生 3m~240m 全量图库 · 共 {total_count} 张）</title>
<style>
  body {{ background:#0b0d11; color:#e5e7eb; font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Segoe UI",sans-serif; margin:0; padding:16px 20px 80px; }}
  h1 {{ font-size:20px; margin:0 0 6px; display:flex; align-items:center; gap:10px; }}
  .sub {{ color:#9ca3af; font-size:13px; margin-bottom:14px; line-height:1.6; }}
  .topbar {{ position:sticky; top:0; z-index:20; background:#11141c; border:1px solid #252a36; border-radius:8px;
             padding:10px 16px; margin-bottom:18px; display:flex; flex-wrap:wrap; gap:12px; align-items:center; justify-content:space-between; box-shadow:0 4px 12px rgba(0,0,0,0.5); }}
  .legends {{ display:flex; gap:12px; flex-wrap:wrap; align-items:center; font-size:12px; }}
  .leg i {{ display:inline-block; width:16px; height:3px; vertical-align:middle; margin-right:4px; }}
  .band-hint {{ font-size:12px; color:#93c5fd; margin-left:6px; cursor:pointer; user-select:none; padding:3px 8px; border:1px solid #2b3548; border-radius:5px; background:#161b26; }}
  .summary {{ font-size:13px; color:#d1d5db; font-weight:600; }}
  .act button {{ background:#2563eb; color:#fff; border:0; padding:7px 12px; border-radius:6px; cursor:pointer; font-size:12px; margin-left:6px; font-weight:500; }}
  .act button.sec {{ background:#374151; }}
  .act button:hover {{ opacity:0.9; }}

  .section-title {{ font-size:17px; font-weight:700; color:#f3f4f6; margin:28px 0 12px; padding-bottom:6px; border-bottom:1px solid #262c3a; display:flex; align-items:center; gap:8px; }}
  .section-desc {{ font-size:13px; color:#9ca3af; margin:-6px 0 14px; }}

  /* 一行 2 张图，屏幕窄于 900px 时改成一行 1 张 */
  .grid {{ display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:16px; max-width:1920px; margin:0 auto; }}
  @media (max-width: 900px) {{
    .grid {{ grid-template-columns: 1fr; }}
  }}

  .card {{ background:#131720; border:1px solid #222733; border-radius:10px; padding:12px 14px 14px; display:flex; flex-direction:column; gap:6px; }}
  .card.st-yes {{ border-color:#16a34a; background:#121a1f; }}
  .card.st-no  {{ border-color:#dc2626; background:#1c1317; }}
  .card.st-unk {{ border-color:#ca8a04; background:#1c1913; }}

  .card-head {{ display:flex; align-items:center; gap:8px; font-size:13px; flex-wrap:wrap; }}
  .num {{ font-weight:700; color:#facc15; font-size:14px; }}
  .sym {{ font-weight:600; color:#e5e7eb; }}
  .tf-badge {{ font-size:11px; padding:2px 6px; background:#1f293d; color:#93c5fd; border-radius:4px; border:1px solid #2b3548; font-family:monospace; }}
  .time {{ color:#9ca3af; font-size:12px; }}
  .dir.long {{ color:#ef4444; font-weight:600; }}
  .dir.short {{ color:#22c55e; font-weight:600; }}
  .pair-hint {{ font-size:12px; color:#cbd5e1; background:#1e2433; border:1px solid #2e3646; padding:2px 6px; border-radius:4px; }}
  
  .badge {{ font-size:11px; padding:2px 6px; border-radius:4px; font-weight:600; }}
  .badge.sig {{ background:#065f46; color:#a7f3d0; border:1px solid #059669; }}
  .badge.morph {{ background:#374151; color:#d1d5db; border:1px solid #4b5563; }}

  .status {{ margin-left:auto; font-size:12px; color:#9ca3af; font-weight:bold; }}
  .card-sub {{ font-size:11px; color:#6b7280; margin-bottom:2px; }}

  .controls {{ margin-top:8px; display:flex; flex-direction:column; gap:7px; }}
  .btns {{ display:flex; gap:8px; }}
  .btns button {{ border:1px solid #2e3442; background:#1a1f2b; color:#e5e7eb; padding:6px 14px; border-radius:6px; cursor:pointer; font-size:13px; font-weight:500; }}
  .btns button.active.b-yes {{ background:#15803d; border-color:#22c55e; color:#fff; }}
  .btns button.active.b-no  {{ background:#b91c1c; border-color:#f87171; color:#fff; }}
  .btns button.active.b-unk {{ background:#a16207; border-color:#facc15; color:#fff; }}

  .chips {{ display:flex; flex-wrap:wrap; gap:6px; }}
  .chip {{ font-size:12px; padding:3px 9px; border-radius:999px; background:#1b2030; border:1px solid #2b3244; color:#cbd5e1; cursor:pointer; user-select:none; }}
  .chip.on {{ background:#1e3a8a; border-color:#60a5fa; color:#fff; }}

  .note-row {{ width:100%; }}
  .note {{ background:#0f1218; border:1px solid #262c3a; color:#e5e7eb; padding:6px 9px; border-radius:6px; font-size:12px; width:100%; box-sizing:border-box; }}
  .note:focus {{ outline:none; border-color:#3b82f6; }}

  .bulge-row {{ display:flex; flex-wrap:wrap; gap:6px; align-items:center; font-size:12px; color:#9ca3af; margin-top:2px; }}
  .range-txt {{ font-family:monospace; color:#fde047; }}
  .b-clr {{ background:#1f2430; color:#9ca3af; border:1px solid #2e3442; border-radius:5px; padding:2px 7px; font-size:11px; cursor:pointer; }}

  .chart-svg {{ cursor:crosshair; user-select:none; background:#0e1117; border-radius:6px; }}
  body.hide-model-band .model-band {{ display:none; }}
  #out {{ display:none; width:100%; max-width:1920px; height:180px; margin:14px auto 0; background:#0f1218; color:#e5e7eb; border:1px solid #2b3244; border-radius:8px; padding:8px; font-family:monospace; font-size:11px; }}
</style>
</head>
<body>

<h1>
  S-trend 看图 · Run 94
  <span style="font-size:13px; font-weight:normal; color:#9ca3af;">（最近1年 p 与 sh 原生 3m~240m 全量图库 · 共 {total_count} 张）</span>
</h1>
<div class="sub">
  本页收录 Run 93 检测器在最近 1 年（2025-11-12 ~ 2026-11-12，截点 2026-11-11 22:57）p 指数与 sh 指数 3m~240m 周期上的全部图景：<br/>
  <b>Part 1</b>：触发固化入场信号的 <b>{len(part1_items)} 张</b>（p {sum(1 for x in part1_items if x['sym_name'] == 'p指数')} + sh {sum(1 for x in part1_items if x['sym_name'] == 'sh指数')}）；<br/>
  <b>Part 2</b>：只满足 S 弧完整形态但未触发入场（排除重复波段）的 <b>{len(part2_items)} 张</b>（p {sum(1 for x in part2_items if x['sym_name'] == 'p指数')} + sh {sum(1 for x in part2_items if x['sym_name'] == 'sh指数')}）。<br/>
  均线说明：识别的<b>快线/慢线已加粗高亮</b>，其余均线已调淡；<b>浅蓝底带</b>为 Stage 1（张口），<b>浅橙底带</b>为 Stage 2（收口），最后一根为机器判定 bar（不画后续走势，不透盈亏）。
</div>

<div class="topbar">
  <div class="legends">
    <span class="leg"><i style="background:#ffffff"></i>MA5</span>
    <span class="leg"><i style="background:#f472b6"></i>MA10</span>
    <span class="leg"><i style="background:#22d3ee"></i>MA20</span>
    <span class="leg"><i style="background:#a855f7"></i>MA35</span>
    <span class="leg"><i style="background:#3b82f6"></i>MA60</span>
    <span class="leg"><i style="background:#9ca3af"></i>MA120</span>
    <span class="band-hint" onclick="document.body.classList.toggle('hide-model-band')">👁️ 显示/隐藏 蓝橙两阶段底带</span>
  </div>
  <div class="summary" id="sum">已选 0 / {total_count}（符合 0 · 不符合 0 · 不确定 0）</div>
  <div class="act">
    <button type="button" onclick="copyAllNotes()">复制全部备注 / 结果 JSON</button>
    <button type="button" class="sec" onclick="downloadAll()">下载 JSON</button>
    <button type="button" class="sec" onclick="resetAll()">清空重来</button>
  </div>
</div>

<textarea id="out" readonly></textarea>

<div class="section-title">Part 1 · 固化入场信号（共 {len(part1_items)} 张：p {sum(1 for x in part1_items if x['sym_name'] == 'p指数')} + sh {sum(1 for x in part1_items if x['sym_name'] == 'sh指数')}）</div>
<div class="section-desc">触发固化入场规则（含 -1 bar 率先减缓 或 0 bar 突破+提前减缓，且入场 K 实体 &le; 1.45 ATR）。按 品种 &rarr; 周期 &rarr; 时间 排序。</div>
<div class="grid">
{"".join(cards_html_part1)}
</div>

<div class="section-title">Part 2 · 只满足形态、未触发入场（共 {len(part2_items)} 张：p {sum(1 for x in part2_items if x['sym_name'] == 'p指数')} + sh {sum(1 for x in part2_items if x['sym_name'] == 'sh指数')}）</div>
<div class="section-desc">手绘 S 弧全部几何约束（真收敛、单峰鼓包饱满、慢线加速、无折返）纯形态满足，但因入场 K 线实体过大（大阳大阴追高）或未在收口处提前减缓而未触发入场。已排除与 Part 1 同一波段重叠的图。按 品种 &rarr; 周期 &rarr; 时间 排序。</div>
<div class="grid">
{"".join(cards_html_part2)}
</div>

<script>
const TOTAL = {total_count};
const KEY = 's_trend_gallery_run94';
const BAR_LABELS = {json.dumps(sample_bar_labels)};

let state = {{}};
try {{
  state = JSON.parse(localStorage.getItem(KEY) || '{{}}');
}} catch(e) {{
  state = {{}};
}}

function ensure(i){{
  if(!state[i]) state[i] = {{ choice:null, chips:[], note:'', range:null, range_bars:null }};
}}

function syncUI(){{
  let y=0, n=0, u=0;
  for(let i=1; i<=TOTAL; i++){{
    const card = document.getElementById('card-'+i);
    if(!card) continue;
    const s = state[i] || {{}};
    const btns = card.querySelectorAll('.btns button');
    const st = document.getElementById('st-'+i);
    card.classList.remove('st-yes', 'st-no', 'st-unk');
    btns.forEach(b => b.classList.remove('active'));

    if(s.choice === 'yes'){{ card.classList.add('st-yes'); btns[0].classList.add('active'); st.textContent='✓ 符合'; y++; }}
    else if(s.choice === 'no'){{ card.classList.add('st-no'); btns[1].classList.add('active'); st.textContent='✗ 不符合'; n++; }}
    else if(s.choice === 'unk'){{ card.classList.add('st-unk'); btns[2].classList.add('active'); st.textContent='? 不确定'; u++; }}
    else {{ st.textContent='未选'; }}

    card.querySelectorAll('.chip').forEach(c => {{
      c.classList.toggle('on', (s.chips || []).includes(c.textContent));
    }});

    const noteEl = document.getElementById('note-'+i);
    if(noteEl && noteEl.value !== (s.note || '')) noteEl.value = s.note || '';

    renderBand(i, s.range);
  }}
  document.getElementById('sum').textContent = `已选 ${{y+n+u}} / ${{TOTAL}}（符合 ${{y}} · 不符合 ${{n}} · 不确定 ${{u}}）`;
  localStorage.setItem(KEY, JSON.stringify(state));
}}

function renderBand(i, rg){{
  const svg = document.querySelector(`svg[data-chart="${{i}}"]`);
  const band = document.getElementById('band-'+i);
  const txt = document.getElementById('rg-'+i);
  if(!svg || !band || !txt) return;
  if(!rg || rg.length !== 2){{
    band.setAttribute('visibility', 'hidden');
    txt.textContent = '未标（蓝框=一阶段张口，橙框=二阶段收口）';
    return;
  }}
  const n = Number(svg.dataset.nbars), padL = Number(svg.dataset.padl), pw = Number(svg.dataset.pw);
  const a = Math.min(rg[0], rg[1]), b = Math.max(rg[0], rg[1]);
  const x = padL + a * pw / n;
  const w = Math.max(4, (b - a + 1) * pw / n);
  band.setAttribute('x', x.toFixed(1));
  band.setAttribute('width', w.toFixed(1));
  band.setAttribute('visibility', 'visible');
  txt.textContent = `${{BAR_LABELS[a] || -a}} ~ ${{BAR_LABELS[b] || -b}}（${{b-a+1}}根）`;
}}

function pick(i, v){{
  ensure(i);
  state[i].choice = (state[i].choice === v) ? null : v;
  syncUI();
}}

function toggleChip(i, el){{
  ensure(i);
  const t = el.textContent;
  if(!state[i].chips) state[i].chips = [];
  const arr = state[i].chips;
  const k = arr.indexOf(t);
  if(k >= 0) arr.splice(k, 1); else arr.push(t);
  syncUI();
}}

function clearRange(i){{
  ensure(i);
  state[i].range = null;
  state[i].range_bars = null;
  syncUI();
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

document.querySelectorAll('.chart-svg').forEach(svg => {{
  const i = Number(svg.dataset.chart);
  let startK = null;
  svg.addEventListener('mousedown', ev => {{
    startK = barIndexFromEvent(svg, ev);
    ensure(i);
    state[i].range = [startK, startK];
    renderBand(i, state[i].range);
  }});
  svg.addEventListener('mousemove', ev => {{
    if(startK === null) return;
    const curK = barIndexFromEvent(svg, ev);
    state[i].range = [Math.min(startK, curK), Math.max(startK, curK)];
    renderBand(i, state[i].range);
  }});
  window.addEventListener('mouseup', () => {{
    if(startK !== null){{
      startK = null;
      const rg = state[i].range;
      if(rg){{ state[i].range_bars = [Number(BAR_LABELS[rg[0]] || -rg[0]), Number(BAR_LABELS[rg[1]] || -rg[1])]; }}
      localStorage.setItem(KEY, JSON.stringify(state));
    }}
  }});
}});

function buildPayload(){{
  const out = {{ run: 94, total: TOTAL, exported_at: new Date().toISOString(), items: [] }};
  for(let i=1; i<=TOTAL; i++){{
    const s = state[i] || {{}};
    out.items.push({{
      id: i,
      choice: s.choice || null,
      chips: s.chips || [],
      range_bars: s.range_bars || null,
      note: s.note || '',
    }});
  }}
  return JSON.stringify(out, null, 2);
}}

function copyAllNotes(){{
  const txt = buildPayload();
  const box = document.getElementById('out');
  box.value = txt; box.style.display = 'block'; box.select();
  if(navigator.clipboard) {{
    navigator.clipboard.writeText(txt).then(() => {{
      alert('已成功复制全部备注与结果 JSON 到剪贴板！');
    }}).catch(() => {{
      alert('复制失败，请手动在下方文本框复制。');
    }});
  }} else {{
    alert('已在下方文本框全选，请按 Ctrl+C / Cmd+C 复制。');
  }}
}}

function downloadAll(){{
  const blob = new Blob([buildPayload()], {{ type:'application/json' }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'run94_gallery_labels.json';
  a.click();
}}

function resetAll(){{
  if(!confirm('确定清空全部已选标注？')) return;
  state = {{}};
  localStorage.removeItem(KEY);
  syncUI();
}}

syncUI();
</script>
</body>
</html>
"""

    html_path = RUN_DIR / "gallery.html"
    html_path.write_text(html, encoding="utf-8")
    print(f"Generated gallery HTML at {html_path} ({len(html)} bytes)")

    key_path = RUN_DIR / "gallery_key.json"
    key_path.write_text(json.dumps(key_items, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Generated key JSON at {key_path}")


if __name__ == "__main__":
    build_page()
