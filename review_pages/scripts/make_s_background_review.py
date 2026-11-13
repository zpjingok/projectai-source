#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate review HTML in `review_pages/2026-11-13_antigravity_s_background_scorer_review.html`
to visually calibrate D-60 Layer ② (`s_background_scorer.py`):
- Part 1: 6 Core Positive Benchmarks (`S-0005`, `S-0391`, `S-0388`, `S-0376`, `S-0393`, `S-0030`)
- Part 2: Up to 18 Round 6 + Round 7 morph-OK charts balanced across 3-layer / 2-layer / 1-layer decisions.
Includes interactive choice buttons, quick chips, notes, tier filters, MA toggles, and JSON copy/export.
"""
from __future__ import annotations

import glob
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
R92_DIR = ROOT / "e08_backtest/runs/2026-11-12_92_S趋势S0388与S0391零锯齿单峰真收敛近3月看盘_antigravity"
R93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
OUT_HTML = ROOT / "review_pages/2026-11-13_antigravity_s_background_scorer_review.html"

sys.path.insert(0, str(R93_DIR))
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

from make_round7 import build_software_cut_bars
from s_background_scorer import ALL_FAN_PAIRS, BG_MAS, ORTHO_GEARS

MA_COLORS: Dict[int, str] = {
    3: "#ffffff",
    5: "#eab308",
    10: "#38bdf8",
    20: "#a855f7",
    35: "#fb923c",
    50: "#14b8a6",
    60: "#ec4899",
    120: "#64748b",
}


def render_bg_svg(
    ser: Dict[str, Any],
    J: int,
    direction: int,
    pair_label: str,
    tc_idx: int,
    t_peak_idx: int,
    chart_id: int,
) -> str:
    W, H = 920, 365
    pad_l, pad_r, pad_t, pad_b = 14, 58, 16, 26
    pw = W - pad_l - pad_r
    ph = H - pad_t - pad_b

    i1 = int(J)
    i0 = max(0, i1 - 71)
    n = i1 - i0 + 1
    bars = ser["prep"]["_bars"][i0 : i1 + 1]
    O = [float(b["open"]) for b in bars]
    Hi = [float(b["high"]) for b in bars]
    Lo = [float(b["low"]) for b in bars]
    C = [float(b["close"]) for b in bars]

    lo, hi = min(Lo), max(Hi)
    for m in BG_MAS:
        arr = ser["M"].get(m)
        if arr is None:
            continue
        vals = [float(v) for v in arr[i0 : i1 + 1] if np.isfinite(v)]
        if vals:
            lo = min(lo, min(vals))
            hi = max(hi, max(vals))
    span = max(hi - lo, 1e-9)
    lo -= 0.05 * span
    hi += 0.05 * span
    span = hi - lo

    def x_of(k: int) -> float:
        return pad_l + (k + 0.5) * pw / n

    def y_of(v: float) -> float:
        return pad_t + (hi - v) / span * ph

    out: List[str] = [
        f'<svg class="chart-svg" data-chart="{chart_id}" viewBox="0 0 {W} {H}" width="100%" height="{H}">',
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#0e1117"/>',
    ]

    for g in range(5):
        gy = pad_t + g * ph / 4
        gv = hi - g * span / 4
        out.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{pad_l+pw}" y2="{gy:.1f}" stroke="#1e222d" stroke-width="1"/>')
        out.append(f'<text x="{pad_l+pw+5}" y="{gy+4:.1f}" fill="#6b7280" font-size="10">{gv:.1f}</text>')

    k_tc = max(0, tc_idx - i0)
    k_pk = max(0, t_peak_idx - i0)
    x_tc = pad_l + k_tc * pw / n
    x_pk = pad_l + (k_pk + 0.5) * pw / n
    x_en = pad_l + n * pw / n
    out.append(
        f'<rect class="model-band" x="{x_tc:.1f}" y="{pad_t}" width="{max(2.0, x_pk - x_tc):.1f}" height="{ph}" '
        f'fill="#38bdf8" fill-opacity="0.08" stroke="#38bdf8" stroke-opacity="0.35" stroke-dasharray="3,3"/>'
    )
    out.append(
        f'<rect class="model-band" x="{x_pk:.1f}" y="{pad_t}" width="{max(2.0, x_en - x_pk):.1f}" height="{ph}" '
        f'fill="#f59e0b" fill-opacity="0.09" stroke="#f59e0b" stroke-opacity="0.40" stroke-dasharray="3,3"/>'
    )

    bw = max(2.0, pw / n * 0.64)
    for k in range(n):
        cx = x_of(k)
        o, h, l, c = O[k], Hi[k], Lo[k], C[k]
        up = c >= o
        col = "#ef4444" if up else "#22c55e"
        bt = min(y_of(o), y_of(c))
        bh = max(1.5, abs(y_of(c) - y_of(o)))
        out.append(f'<line x1="{cx:.1f}" y1="{y_of(h):.1f}" x2="{cx:.1f}" y2="{y_of(l):.1f}" stroke="{col}" stroke-width="1"/>')
        if up:
            out.append(f'<rect x="{cx - bw/2:.1f}" y="{bt:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="#0e1117" stroke="{col}" stroke-width="1.1"/>')
        else:
            out.append(f'<rect x="{cx - bw/2:.1f}" y="{bt:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{col}"/>')

    pf_s, ps_s = [int(x) for x in pair_label.split("/")]
    for m in BG_MAS:
        arr = ser["M"].get(m)
        if arr is None:
            continue
        seg = arr[i0 : i1 + 1]
        pts = [f"{x_of(k):.1f},{y_of(float(seg[k])):.1f}" for k in range(n) if np.isfinite(seg[k])]
        if len(pts) >= 2:
            is_entry = m in (pf_s, ps_s)
            sw = "2.4" if is_entry else ("1.65" if m >= 20 else "1.2")
            op = "1.0" if (is_entry or m >= 20) else "0.75"
            out.append(
                f'<polyline class="ma-line ma-{m}" fill="none" stroke="{MA_COLORS[m]}" stroke-width="{sw}" '
                f'stroke-opacity="{op}" points="{" ".join(pts)}"/>'
            )

    cx_last = x_of(n - 1)
    out.append(f'<line x1="{cx_last:.1f}" y1="{pad_t}" x2="{cx_last:.1f}" y2="{pad_t+ph}" stroke="#fbbf24" stroke-width="1" stroke-dasharray="3,3" stroke-opacity="0.7"/>')
    if direction == 1:
        ay = y_of(Lo[-1]) + 12
        out.append(f'<polygon points="{cx_last:.1f},{ay-9:.1f} {cx_last-5:.1f},{ay:.1f} {cx_last+5:.1f},{ay:.1f}" fill="#fbbf24"/>')
    else:
        ay = y_of(Hi[-1]) - 12
        out.append(f'<polygon points="{cx_last:.1f},{ay+9:.1f} {cx_last-5:.1f},{ay:.1f} {cx_last+5:.1f},{ay:.1f}" fill="#fbbf24"/>')

    for k in range(0, n, 10):
        out.append(f'<text x="{x_of(k):.1f}" y="{H-7}" fill="#6b7280" font-size="10" text-anchor="middle">{k - (n - 1)}</text>')
    out.append(f'<text x="{cx_last:.1f}" y="{H-7}" fill="#fbbf24" font-size="10" text-anchor="middle">0</text>')
    out.append("</svg>")
    return "\n".join(out)


def _format_fan_badges(fans: Dict[str, Dict[str, Any]]) -> str:
    chips: List[str] = []
    for a, b in ALL_FAN_PAIRS:
        k = f"{a}/{b}"
        st = fans.get(k, {})
        is_ortho = (a, b) in ORTHO_GEARS
        tag_cls = "fan-badge" + (" ortho" if is_ortho else " extra") + (" on" if st.get("fan_on") else " off")
        icon = "✅" if st.get("fan_on") else "⚪"
        g_s = f"{st['g_J']:+.2f}" if st.get("g_J") is not None else "NA"
        dg_s = f"{st['dg3']:+.2f}" if st.get("dg3") is not None else "NA"
        chips.append(f'<span class="{tag_cls}">{icon} {k} (g={g_s}, Δ3={dg_s})</span>')
    return "".join(chips)


def main() -> None:
    eval_path = R93_DIR / "s_background_eval.json"
    eval_data = json.loads(eval_path.read_text(encoding="utf-8"))

    series_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def get_s(sym: str, tf: str) -> Dict[str, Any]:
        if (sym, tf) not in series_cache:
            cid = f"tianqin:{sym}"
            if tf.startswith("s"):
                s15 = get_s(sym, "15m")
                grp = {"s30m": 2, "s60m": 4, "s120m": 8}[tf]
                ser = r87.build_series(build_software_cut_bars(s15["prep"]["_bars"], grp), set(BG_MAS))
            else:
                ser = r87.load_series(cid, tf, set(BG_MAS))
            series_cache[(sym, tf)] = ser
        return series_cache[(sym, tf)]

    items: List[Dict[str, Any]] = []

    # Part 1: 6 Core Benchmarks
    for b in eval_data["benchmarks"]:
        sid = b["sample_id"]
        fp = glob.glob(str(ROOT / f"strategy-research-v2/STR-V2-0012*/系统记录/samples/{sid}.json"))[0]
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        bars = r76.load_frozen_snapshot_bars(d.get("snapshot_path", ""))
        ser = r87.build_series(bars, set(BG_MAS))
        items.append({
            "part": "Part 1 · 核心标杆样本",
            "label": f"{sid} · {b['symbol']} {b['tf']}",
            "pair": b["pair"],
            "side": b["side"],
            "J": b["J"],
            "tc": b["s_gate"]["tc"],
            "t_peak": b["s_gate"]["t_peak"],
            "ser": ser,
            "bg": b["background"],
        })

    # Part 2: Balanced 18 charts from Round 6 + Round 7 morph_ok == 1
    ok_charts = [c for c in eval_data["charts_72"] if c["morph_ok"] == 1]
    selected_charts: List[Dict[str, Any]] = []
    used_tags = set()
    for lyr in (3, 2, 1):
        pool = [c for c in ok_charts if c["background"]["layers"] == lyr]
        # Prefer diverse pairs and high/representative zpj_bg_pts
        pool.sort(key=lambda x: (x["background"]["zpj_bg_pts"], x["background"]["r2_mid_line"]), reverse=True)
        for c in pool[:6]:
            selected_charts.append(c)
            used_tags.add(c["tag"])
    if len(selected_charts) < 18:
        rem = [c for c in ok_charts if c["tag"] not in used_tags]
        rem.sort(key=lambda x: (-x["background"]["layers"], -x["background"]["zpj_bg_pts"]))
        selected_charts.extend(rem[: 18 - len(selected_charts)])
    selected_charts.sort(key=lambda x: (-x["background"]["layers"], -x["background"]["zpj_bg_pts"], x["tag"]))

    for c in selected_charts:
        ser = get_s(c["symbol"], c["tf"])
        items.append({
            "part": "Part 2 · Round 6/7 已确认形态 OK 图分层抽样",
            "label": f"{c['tag']} · {c['symbol']} {c['tf']}",
            "pair": c["pair"],
            "side": c["side"],
            "J": c["J"],
            "tc": c["tc"],
            "t_peak": c["t_peak"],
            "ser": ser,
            "bg": c["background"],
        })

    cards_html: List[str] = []
    for idx, it in enumerate(items, 1):
        bg = it["bg"]
        lyr = bg["layers"]
        svg = render_bg_svg(it["ser"], it["J"], it["side"], it["pair"], it["tc"], it["t_peak"], idx)
        dir_txt = "做多 ▲" if it["side"] == 1 else "做空 ▼"
        dir_cls = "long" if it["side"] == 1 else "short"
        mid_ok_txt = "✅ 笔直" if bg["is_mid_straight"] else "❌ 非直线"
        base_ok_txt = "✅ 扩张托底" if bg["is_base_expanding"] else "⚪ 未扩"
        fan_badges = _format_fan_badges(bg["fans"])
        cards_html.append(
            f"""
<div class="card" id="card-{idx}" data-id="{idx}" data-layer="{lyr}" data-tag="{it['label']}">
  <div class="card-head">
    <span class="num">#{idx}</span>
    <span class="part-tag">{it['part']}</span>
    <span class="dir {dir_cls}">{dir_txt}</span>
    <span class="meta-title">{it['label']} · 入场S: <b>MA{it['pair']}</b></span>
    <span class="layer-badge lyr-{lyr}">{bg['tier_label']}</span>
    <span class="pts-badge">背景分 <b>{bg['zpj_bg_pts']}/75</b> · 总分 <b>{bg['zpj_total_pts']}/125</b></span>
    <span class="status" id="st-{idx}">未选</span>
  </div>
  <div class="metrics-bar">
    <span class="m-pill">中线 MA{bg['mid_ma']}：R²={bg['r2_mid_line']:.4f} · 速度保持={bg['vs_ret']:.2f} ({mid_ok_txt})</span>
    <span class="m-pill">紧邻托底 MA{bg['mid_ma']}/{bg['s_next']}：g={bg['base_gap_J']:.2f} ATR · 二阶段扩={bg['base_gain_s2']:+.2f} ATR ({base_ok_txt})</span>
    <span class="m-pill">正交外层成扇：{bg['n_ortho_active']}/{bg['ortho_slower_count']}</span>
  </div>
  <div class="fans-bar">{fan_badges}</div>
  {svg}
  <div class="controls">
    <div class="btns">
      <button type="button" class="b-yes" onclick="pick({idx},'yes')">层数&背景准确</button>
      <button type="button" class="b-adj" onclick="pick({idx},'adjust')">层数偏高/偏低</button>
      <button type="button" class="b-no"  onclick="pick({idx},'no')">背景判错</button>
    </div>
    <div class="chips" data-for="{idx}">
      <span class="chip" onclick="toggleChip({idx},this)">中线确实笔直</span>
      <span class="chip" onclick="toggleChip({idx},this)">托底很稳</span>
      <span class="chip" onclick="toggleChip({idx},this)">彩虹扇形标准</span>
      <span class="chip" onclick="toggleChip({idx},this)">应升一层仓</span>
      <span class="chip" onclick="toggleChip({idx},this)">应降一层仓</span>
      <span class="chip" onclick="toggleChip({idx},this)">中线其实有弯/减速</span>
      <span class="chip" onclick="toggleChip({idx},this)">外层扇形已到末端</span>
      <span class="chip" onclick="toggleChip({idx},this)">背景缠绕不算扇形</span>
    </div>
    <input class="note" id="note-{idx}" type="text" placeholder="写一句判断（如：20/35还没张开，不应给2层）" oninput="saveNote({idx})"/>
  </div>
</div>"""
        )

    total_charts = len(items)
    legend_items = " ".join(
        f'<label class="leg"><input type="checkbox" checked onchange="toggleMA({m}, this.checked)"/><i style="background:{MA_COLORS[m]}"></i>MA{m}</label>'
        for m in BG_MAS
    )

    page = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<title>D-60 Layer ② 静态背景与分仓校准页（{total_charts} 张）</title>
<style>
  body {{ background:#0b0d11; color:#e5e7eb; font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif; margin:0; padding:16px 22px 80px; }}
  h1 {{ font-size:18px; margin:0 0 6px; }}
  .sub {{ color:#9ca3af; font-size:13px; margin-bottom:14px; line-height:1.6; }}
  .topbar {{ position:sticky; top:0; z-index:20; background:#11141c; border:1px solid #252a36; border-radius:8px; padding:10px 14px; margin-bottom:16px; display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between; }}
  .legends {{ display:flex; gap:10px; flex-wrap:wrap; align-items:center; font-size:12px; }}
  .leg {{ display:inline-flex; align-items:center; gap:3px; cursor:pointer; }}
  .leg i {{ display:inline-block; width:16px; height:3px; }}
  .filters {{ display:flex; gap:6px; flex-wrap:wrap; }}
  .fbtn {{ background:#181d29; color:#cbd5e1; border:1px solid #2b3244; padding:4px 10px; border-radius:6px; font-size:12px; cursor:pointer; }}
  .fbtn.active {{ background:#2563eb; border-color:#60a5fa; color:#fff; }}
  .act button {{ background:#2563eb; color:#fff; border:0; padding:6px 12px; border-radius:6px; cursor:pointer; font-size:12px; margin-left:4px; }}
  .act button.sec {{ background:#374151; }}
  .grid {{ display:grid; grid-template-columns:1fr; gap:18px; max-width:980px; margin:0 auto; }}
  .card {{ background:#131720; border:1px solid #222733; border-radius:10px; padding:10px 12px 12px; }}
  .card.st-yes {{ border-color:#16a34a; }}
  .card.st-adjust {{ border-color:#d97706; }}
  .card.st-no {{ border-color:#dc2626; }}
  .card-head {{ display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-bottom:6px; font-size:13px; }}
  .num {{ font-weight:700; color:#f3f4f6; }}
  .part-tag {{ font-size:11px; color:#93c5fd; background:#172554; padding:2px 7px; border-radius:4px; }}
  .dir.long {{ color:#f87171; font-weight:700; }}
  .dir.short {{ color:#4ade80; font-weight:700; }}
  .meta-title {{ color:#e2e8f0; }}
  .layer-badge {{ font-size:12px; font-weight:700; padding:2px 9px; border-radius:999px; }}
  .lyr-3 {{ background:#065f46; color:#6ee7b7; border:1px solid #10b981; }}
  .lyr-2 {{ background:#1e3a8a; color:#93c5fd; border:1px solid #3b82f6; }}
  .lyr-1 {{ background:#78350f; color:#fcd34d; border:1px solid #f59e0b; }}
  .pts-badge {{ font-size:12px; color:#cbd5e1; background:#1e2433; padding:2px 8px; border-radius:4px; }}
  .status {{ margin-left:auto; font-size:12px; color:#9ca3af; }}
  .metrics-bar, .fans-bar {{ display:flex; flex-wrap:wrap; gap:6px; margin-bottom:6px; font-size:11.5px; }}
  .m-pill {{ background:#181e2c; border:1px solid #283145; color:#cbd5e1; padding:2px 8px; border-radius:5px; }}
  .fan-badge {{ padding:2px 7px; border-radius:4px; font-family:monospace; font-size:11px; }}
  .fan-badge.ortho.on {{ background:#052e16; border:1px solid #16a34a; color:#86efac; }}
  .fan-badge.ortho.off {{ background:#181b24; border:1px solid #2e3444; color:#9ca3af; }}
  .fan-badge.extra.on {{ background:#172554; border:1px solid #3b82f6; color:#93c5fd; }}
  .fan-badge.extra.off {{ background:#14171f; border:1px dashed #2a303f; color:#6b7280; }}
  body.hide-model-band .model-band {{ display:none; }}
  .controls {{ margin-top:8px; display:flex; flex-direction:column; gap:7px; }}
  .btns {{ display:flex; gap:8px; }}
  .btns button {{ border:1px solid #2e3442; background:#1a1f2b; color:#e5e7eb; padding:6px 14px; border-radius:6px; cursor:pointer; font-size:13px; }}
  .btns button.active.b-yes {{ background:#15803d; border-color:#22c55e; color:#fff; }}
  .btns button.active.b-adj {{ background:#b45309; border-color:#f59e0b; color:#fff; }}
  .btns button.active.b-no  {{ background:#b91c1c; border-color:#f87171; color:#fff; }}
  .chips {{ display:flex; flex-wrap:wrap; gap:6px; }}
  .chip {{ font-size:12px; padding:3px 9px; border-radius:999px; background:#1b2030; border:1px solid #2b3244; color:#cbd5e1; cursor:pointer; user-select:none; }}
  .chip.on {{ background:#1e3a8a; border-color:#60a5fa; color:#fff; }}
  .note {{ background:#0f1218; border:1px solid #262c3a; color:#e5e7eb; padding:6px 9px; border-radius:6px; font-size:12px; width:100%; box-sizing:border-box; }}
  #out {{ display:none; width:100%; max-width:980px; height:180px; margin:12px auto 0; background:#0f1218; color:#e5e7eb; border:1px solid #2b3244; border-radius:8px; padding:8px; font-family:monospace; font-size:11px; }}
</style></head>
<body>
<h1>D-60 Layer ② · 静态背景评分与 1/2/3 层仓位校准页（{total_charts} 张）</h1>
<div class="sub">
  用于核对 <code>s_background_scorer.py</code> 认出的<b>中线笔直、紧邻托底、正交 4 档扇形（10/20 · 20/35 · 35/60 · 60/120）</b>与推荐开仓层数是否和你肉眼判断一致。<br/>
  其中 Part 1 为 6 张标杆样本（含 <code>S-0005</code>），Part 2 为从 Round 6/7 已确认 OK 图中按 3层 / 2层 / 1层 抽出的 18 张图。绿底 <code>✅</code> 为正交主齿轮开扇，蓝底为 ZPJ 参考跨档（<code>20/50 · 35/120</code>）。
</div>

<div class="topbar">
  <div class="legends">{legend_items}
    <button type="button" class="fbtn" onclick="document.body.classList.toggle('hide-model-band')">👁️ 蓝橙阶段框</button>
  </div>
  <div class="filters">
    <button type="button" class="fbtn active" onclick="setFilter('all', this)">全部 ({total_charts})</button>
    <button type="button" class="fbtn" onclick="setFilter('3', this)">3层仓</button>
    <button type="button" class="fbtn" onclick="setFilter('2', this)">2层仓</button>
    <button type="button" class="fbtn" onclick="setFilter('1', this)">1层仓</button>
  </div>
  <div class="summary" id="sum">已标 0 / {total_charts}</div>
  <div class="act">
    <button type="button" onclick="copyLabels()">复制标注</button>
    <button type="button" class="sec" onclick="resetAll()">清空</button>
  </div>
</div>

<div class="grid">{''.join(cards_html)}</div>
<textarea id="out" readonly placeholder="点「复制标注」后全文会显示在此处"></textarea>

<script>
const TOTAL = {total_charts};
const KEY = "s_trend_bg_scorer_review_v1";
let state = {{}};
try {{ state = JSON.parse(localStorage.getItem(KEY) || "{{}}") || {{}}; }} catch(e){{ state = {{}}; }}

function ensure(i){{ if(!state[i]) state[i] = {{choice:null, chips:[], note:""}}; }}
function syncUI(){{
  let cnt=0;
  for(let i=1;i<=TOTAL;i++){{
    ensure(i);
    const s = state[i];
    const card = document.getElementById('card-'+i);
    const st = document.getElementById('st-'+i);
    card.classList.remove('st-yes','st-adjust','st-no');
    const btns = card.querySelectorAll('.btns button');
    btns.forEach(b=>b.classList.remove('active'));
    if(s.choice==='yes'){{ card.classList.add('st-yes'); btns[0].classList.add('active'); st.textContent='✓ 准确'; cnt++; }}
    else if(s.choice==='adjust'){{ card.classList.add('st-adjust'); btns[1].classList.add('active'); st.textContent='△ 调层数'; cnt++; }}
    else if(s.choice==='no'){{ card.classList.add('st-no'); btns[2].classList.add('active'); st.textContent='✗ 判错'; cnt++; }}
    else {{ st.textContent='未选'; }}
    card.querySelectorAll('.chip').forEach(c=>c.classList.toggle('on', s.chips.includes(c.textContent)));
    document.getElementById('note-'+i).value = s.note || '';
  }}
  document.getElementById('sum').textContent = `已标 ${{cnt}} / ${{TOTAL}}`;
  localStorage.setItem(KEY, JSON.stringify(state));
}}
function pick(i, v){{ ensure(i); state[i].choice = (state[i].choice===v)?null:v; syncUI(); }}
function toggleChip(i, el){{ ensure(i); const t=el.textContent, a=state[i].chips, k=a.indexOf(t); if(k>=0)a.splice(k,1); else a.push(t); syncUI(); }}
function saveNote(i){{ ensure(i); state[i].note = document.getElementById('note-'+i).value; localStorage.setItem(KEY, JSON.stringify(state)); }}
function toggleMA(m, show){{ document.querySelectorAll('.ma-'+m).forEach(el=>el.style.display = show ? '' : 'none'); }}
function setFilter(lyr, btn){{
  document.querySelectorAll('.filters .fbtn').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('.card').forEach(c=>{{
    c.style.display = (lyr==='all' || c.dataset.layer===lyr) ? '' : 'none';
  }});
}}
function copyLabels(){{
  const items = [];
  for(let i=1;i<=TOTAL;i++){{
    const card = document.getElementById('card-'+i);
    const s = state[i] || {{}};
    if(s.choice || (s.chips&&s.chips.length) || s.note){{
      items.push({{id:i, tag:card.dataset.tag, pred_layer:Number(card.dataset.layer), choice:s.choice||null, chips:s.chips||[], note:s.note||''}});
    }}
  }}
  const txt = JSON.stringify({{review:'s_background_scorer', exported_at:new Date().toISOString(), items}}, null, 2);
  const box = document.getElementById('out');
  box.value = txt; box.style.display='block'; box.select();
  if(navigator.clipboard) navigator.clipboard.writeText(txt);
}}
function resetAll(){{ if(!confirm('确定清空全部？')) return; state={{}}; localStorage.removeItem(KEY); syncUI(); }}
syncUI();
</script>
</body></html>"""

    OUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    OUT_HTML.write_text(page, encoding="utf-8")
    print(f"Wrote {OUT_HTML} ({total_charts} charts, {OUT_HTML.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
