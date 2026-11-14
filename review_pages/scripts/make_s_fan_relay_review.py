#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate review HTML in `review_pages/2026-11-13_antigravity_s_fan_relay_review.html`
to visually calibrate D-60 Layer ③ (`s_fan_relay.py`) & `m2_fractal_v0` (`s_curve_detector.py`):
- Section 1 (8 charts): The 8 Layer ② annotated charts (`R6#19`, `R7#32`, `R6#26`, `R6#01`, `R7#11`, `R7#06`, `R6#22`, `R7#30`)
  with `[J - 55 .. J + 16]` post-entry bars, `-2 bar` `m2_fractal_v0` markers, `-1 bar` `m1_preturn` markers, and post-entry path.
- Section 2 (6 charts): The 6 core positive benchmarks (`S-0005`, `S-0391`, `S-0388`, `S-0376`, `S-0393`, `S-0030`) with `t_open` cascade & `[+1..+16]` post-entry bars.
- Section 3 (12 charts): Representative Round 6+7 `morph_ok` charts covering `SAFE_PYRAMID_ADD`, `POST_TAIL_REJECT`, `TAIL_CAP`, and `FRESH_CASCADE` / `CRUISE_RAINBOW`.
"""
from __future__ import annotations

import glob
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
R93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
OUT_HTML = ROOT / "review_pages/2026-11-13_antigravity_s_fan_relay_review.html"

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
from s_background_scorer import BG_MAS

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


def render_relay_svg(
    ser: Dict[str, Any],
    J: int,
    side: int,
    tc: int,
    t_peak: int,
    m1_bar: Optional[int],
    m2_bars: List[int],
    relay: Dict[str, Any],
) -> str:
    """Render `[J - 55 .. J + 16]` SVG with 0-bar divider, m1/m2 triggers, and post-entry relay/tail markers."""
    W, H = 940, 385
    pad_l, pad_r, pad_t, pad_b = 14, 62, 18, 28
    pw = W - pad_l - pad_r
    ph = H - pad_t - pad_b

    bars_all = ser["prep"]["_bars"]
    i0 = max(0, int(J) - 55)
    i1 = min(len(bars_all) - 1, int(J) + 16)
    n = i1 - i0 + 1
    bars = bars_all[i0 : i1 + 1]

    O = [float(b["open"]) for b in bars]
    Hi = [float(b["high"]) for b in bars]
    Lo = [float(b["low"]) for b in bars]
    C = [float(b["close"]) for b in bars]

    lo, hi = min(Lo), max(Hi)
    for m in BG_MAS:
        arr = ser["M"].get(m)
        if arr is None:
            continue
        vals = [float(arr[t]) for t in range(i0, i1 + 1) if float(arr[t]) == float(arr[t])]
        if vals:
            lo = min(lo, min(vals))
            hi = max(hi, max(vals))
    rng = max(hi - lo, 1e-6)
    lo -= 0.06 * rng
    hi += 0.06 * rng

    def x_of(k: int) -> float:
        return pad_l + (k + 0.5) * (pw / max(n, 1))

    def y_of(v: float) -> float:
        return pad_t + (hi - v) / (hi - lo) * ph

    cw = max(2.2, min(9.5, (pw / max(n, 1)) * 0.66))
    out: List[str] = [
        f'<svg class="chart-svg" viewBox="0 0 {W} {H}" width="100%" height="{H}" style="background:#0f1117;border-radius:8px;display:block;overflow:hidden">',
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#0f1117"/>',
    ]

    for g in range(5):
        gy = pad_t + g * (ph / 4.0)
        gv = hi - g * (hi - lo) / 4.0
        out.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{W-pad_r}" y2="{gy:.1f}" stroke="#1f2430" stroke-width="1"/>')
        out.append(f'<text x="{W-pad_r+4}" y="{gy+4:.1f}" fill="#6b7280" font-size="10">{gv:.4g}</text>')

    # Stage 1 (blue) & Stage 2 (orange) model bands before J
    for k0, k1, col in [
        (tc - i0, t_peak - i0, "rgba(56,189,248,0.08)"),
        (t_peak - i0, int(J) - i0, "rgba(251,146,60,0.08)"),
    ]:
        k0c = max(0, min(n - 1, k0))
        k1c = max(0, min(n - 1, k1))
        if k1c >= k0c:
            rx0 = x_of(k0c) - cw * 0.6
            rx1 = x_of(k1c) + cw * 0.6
            out.append(
                f'<rect class="model-band" x="{rx0:.1f}" y="{pad_t}" width="{max(2.0, rx1-rx0):.1f}" height="{ph}" fill="{col}"/>'
            )

    # Shaded post-entry horizon [J+1 .. i1]
    k_J = int(J) - i0
    if 0 <= k_J < n - 1:
        x_after = x_of(k_J) + cw * 0.6
        out.append(
            f'<rect x="{x_after:.1f}" y="{pad_t}" width="{max(1.0, (W-pad_r)-x_after):.1f}" height="{ph}" fill="rgba(16,185,129,0.035)"/>'
        )

    # 0 bar (J) vertical dashed amber line
    if 0 <= k_J < n:
        cx_j = x_of(k_J)
        out.append(
            f'<line x1="{cx_j:.1f}" y1="{pad_t}" x2="{cx_j:.1f}" y2="{H-pad_b}" stroke="#fbbf24" stroke-dasharray="4 3" stroke-width="1.4" opacity="0.8"/>'
        )
        out.append(f'<text x="{cx_j:.1f}" y="{pad_t+11}" fill="#fbbf24" font-size="10" font-weight="700" text-anchor="middle">0 (J)</text>')

    # Candlesticks
    for k in range(n):
        cx = x_of(k)
        o, h, l, c = O[k], Hi[k], Lo[k], C[k]
        up = c >= o
        col = "#ef4444" if up else "#22c55e"
        yo, yc, yh, yl = y_of(o), y_of(c), y_of(h), y_of(l)
        out.append(f'<line x1="{cx:.1f}" y1="{yh:.1f}" x2="{cx:.1f}" y2="{yl:.1f}" stroke="{col}" stroke-width="1.2"/>')
        top, bh = min(yo, yc), max(1.4, abs(yo - yc))
        out.append(f'<rect x="{cx-cw/2:.1f}" y="{top:.1f}" width="{cw:.1f}" height="{bh:.1f}" fill="{col}" opacity="0.92"/>')

    # Moving averages
    for m in BG_MAS:
        arr = ser["M"].get(m)
        if arr is None:
            continue
        pts: List[str] = []
        for k in range(n):
            val = float(arr[i0 + k])
            if val == val:
                pts.append(f"{x_of(k):.1f},{y_of(val):.1f}")
        if pts:
            sw = "2.2" if m in (10, 20, 35) else ("1.7" if m in (5, 50, 60) else "1.3")
            op = "0.95" if m != 120 else "0.75"
            out.append(f'<polyline class="ma-line ma-{m}" fill="none" stroke="{MA_COLORS[m]}" stroke-width="{sw}" opacity="{op}" points="{" ".join(pts)}"/>')

    # Marker: m1_preturn (-1 bar)
    if m1_bar is not None and i0 <= m1_bar <= i1:
        k_m1 = m1_bar - i0
        xm1 = x_of(k_m1)
        ym1 = y_of(Lo[k_m1]) + 13 if side == 1 else y_of(Hi[k_m1]) - 8
        out.append(f'<text x="{xm1:.1f}" y="{ym1:.1f}" fill="#38bdf8" font-size="10" font-weight="700" text-anchor="middle">▲m1({m1_bar-J:+d})</text>')

    # Marker: m2_fractal_v0
    for b_idx in m2_bars:
        if i0 <= b_idx <= i1:
            k_m2 = b_idx - i0
            xm2 = x_of(k_m2)
            ym2 = (y_of(Lo[k_m2]) + 24) if side == 1 else (y_of(Hi[k_m2]) - 18)
            out.append(f'<circle cx="{xm2:.1f}" cy="{y_of(C[k_m2]):.1f}" r="4.5" fill="none" stroke="#c084fc" stroke-width="2"/>')
            out.append(f'<text x="{xm2:.1f}" y="{ym2:.1f}" fill="#c084fc" font-size="10" font-weight="700" text-anchor="middle">◆分型m2({b_idx-J:+d})</text>')

    # Marker: post-entry relay add or tail divergence
    post_add = relay.get("first_safe_add") or relay.get("first_post_add")
    if post_add is not None:
        tb = int(post_add["t_bar"])
        if i0 <= tb <= i1:
            ka = tb - i0
            xa = x_of(ka)
            is_safe = bool(post_add["safe_to_add"])
            acol = "#22c55e" if is_safe else ("#f87171" if post_add["post_tail_divergence"] else "#f59e0b")
            arm_r = post_add.get("arm_rel")
            arm_txt = f"(蓄@{arm_r:+d})" if arm_r is not None else ""
            lbl = (
                f'+{post_add["rel_bar"]} {post_add["pair"]} +1层{arm_txt}'
                if is_safe
                else (
                    f'+{post_add["rel_bar"]} {post_add["pair"]} 末端拒加'
                    if post_add["post_tail_divergence"]
                    else f'+{post_add["rel_bar"]} {post_add["pair"]} 蓄势待拐'
                )
            )
            out.append(f'<line x1="{xa:.1f}" y1="{pad_t+14}" x2="{xa:.1f}" y2="{H-pad_b}" stroke="{acol}" stroke-dasharray="3 3" stroke-width="1.3"/>')
            out.append(f'<text x="{xa:.1f}" y="{pad_t+24}" fill="{acol}" font-size="10" font-weight="700" text-anchor="middle">{lbl}</text>')

    ptail = relay.get("first_post_tail")
    if (
        relay.get("relay_action") == "POST_TAIL_REJECT"
        and ptail is not None
        and (post_add is None or ptail["t_bar"] != post_add["t_bar"])
    ):
        tb = int(ptail["t_bar"])
        if i0 <= tb <= i1:
            kt = tb - i0
            xt = x_of(kt)
            out.append(f'<line x1="{xt:.1f}" y1="{pad_t+28}" x2="{xt:.1f}" y2="{H-pad_b}" stroke="#ef4444" stroke-dasharray="2 3" stroke-width="1.1"/>')
            out.append(f'<text x="{xt:.1f}" y="{pad_t+37}" fill="#f87171" font-size="9.5" text-anchor="middle">+{ptail["rel_bar"]} 末端背离</text>')

    # Relative bar axis labels relative to J
    for k in range(n):
        rel = (i0 + k) - int(J)
        if rel == 0 or rel % 10 == 0:
            col = "#fbbf24" if rel == 0 else "#6b7280"
            out.append(f'<text x="{x_of(k):.1f}" y="{H-7}" fill="{col}" font-size="10" text-anchor="middle">{rel:+d}</text>')
    out.append("</svg>")
    return "\n".join(out)


def _format_relay_chain(relay: Dict[str, Any]) -> str:
    chips: List[str] = []
    for item in relay.get("pre_chain", []):
        ro = item["rel_open"]
        ro_s = f"@{ro:+d}bar" if ro is not None else "未开"
        rho_s = f"ρ={item['rho_J']:.2f}" if item.get("rho_J") is not None else "ρ=NA"
        dg_s = f"{item['dg3_J']:+.2f}" if item.get("dg3_J") is not None else "NA"
        cls = "fan-badge " + ("ortho on" if item["fan_on_J"] else "ortho off")
        icon = "✅" if item["fan_on_J"] else "⚪"
        chips.append(f'<span class="{cls}">{icon} {item["pair"]} ({ro_s}, Δ3={dg_s}, {rho_s})</span>')
    return "".join(chips)


def main() -> None:
    eval_path = R93_DIR / "s_fan_relay_eval.json"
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

    charts_by_tag = {c["tag"]: c for c in eval_data["charts_72"]}
    bm_by_id = {b["sample_id"]: b for b in eval_data["benchmarks"]}

    items: List[Dict[str, Any]] = []

    # Section 1 (8 charts): Layer ② annotated charts
    sec1_tags = ["R6#19", "R7#32", "R6#26", "R6#01", "R7#11", "R7#06", "R6#22", "R7#30"]
    sec1_notes = {
        "R6#19": "ZPJ 备注：-2 bar 顶分型入场 / 0 bar 追空",
        "R7#32": "ZPJ 备注：-2 bar 底分型入场 / 0 bar 暴冲",
        "R6#26": "ZPJ 备注：-2 bar 入场（现版 -1 bar m1 已过）",
        "R6#01": "ZPJ 备注：-1 bar 入场",
        "R7#11": "ZPJ 备注：-1 bar 入场（现版 m1 已在 -1 bar 过）",
        "R7#06": "ZPJ 备注：-1 bar 入场",
        "R6#22": "ZPJ 备注：0 bar 追高（现版形态已拒）",
        "R7#30": "ZPJ 备注：MA10 调整偏长（附 +1..+16 后续）",
    }
    for tag in sec1_tags:
        c = charts_by_tag[tag]
        ser = get_s(c["symbol"], c["tf"])
        m2_bars = [c["J"] + int(rel) for rel, info in c["m2_hits"].items() if info["ok"]]
        items.append({
            "part": "Section 1 · Layer ② 8张反馈复核（含 -2 bar 分型与后续路径）",
            "label": f"{tag} · {c['symbol']} {c['tf']}",
            "sub_note": sec1_notes[tag],
            "pair": c["pair"],
            "side": c["side"],
            "J": c["J"],
            "tc": c["tc"],
            "t_peak": c["t_peak"],
            "m1_bar": (c["J"] - 1 if c["m1_at_m1"] else None),
            "m2_bars": m2_bars,
            "ser": ser,
            "bg": c["background"],
            "relay": c["relay"],
        })

    # Section 2 (6 charts): Core positive benchmarks
    for sid in ["S-0005", "S-0391", "S-0388", "S-0376", "S-0393", "S-0030"]:
        b = bm_by_id[sid]
        fp = glob.glob(str(ROOT / f"strategy-research-v2/STR-V2-0012*/系统记录/samples/{sid}.json"))[0]
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        bars = r76.load_frozen_snapshot_bars(d.get("snapshot_path", ""))
        ser = r87.build_series(bars, set(BG_MAS))
        items.append({
            "part": "Section 2 · 6张核心正例标杆（动态开扇接力）",
            "label": f"{sid} · {b['symbol']} {b['tf']}",
            "sub_note": "核心正例标杆",
            "pair": b["pair"],
            "side": b["side"],
            "J": b["J"],
            "tc": b["s_gate"]["tc"],
            "t_peak": b["s_gate"]["t_peak"],
            "m1_bar": None,
            "m2_bars": [],
            "ser": ser,
            "bg": b["background"],
            "relay": b["relay"],
        })

    # Section 3 (12 charts): Representative Round 6+7 morph_ok charts for Layer ③ regimes/actions
    sec3_tags = [
        "R6#02", "R6#04", "R6#06", "R6#12",  # SAFE_PYRAMID_ADD
        "R6#03", "R6#13",                    # SAFE_PYRAMID_ADD & TAIL_CAP
        "R6#31", "R7#04", "R7#08", "R7#20",  # POST_TAIL_REJECT
        "R7#09", "R7#24",                    # extra SAFE_PYRAMID_ADD / FRESH_CASCADE
    ]
    for tag in sec3_tags:
        c = charts_by_tag[tag]
        ser = get_s(c["symbol"], c["tf"])
        m2_bars = [c["J"] + int(rel) for rel, info in c["m2_hits"].items() if info["ok"]]
        items.append({
            "part": "Section 3 · Layer ③ 动态接力 / 安全加仓 / 末端识别代表图",
            "label": f"{tag} · {c['symbol']} {c['tf']}",
            "sub_note": f"形态OK代表图 · {c['relay']['relay_regime']} / {c['relay']['relay_action']}",
            "pair": c["pair"],
            "side": c["side"],
            "J": c["J"],
            "tc": c["tc"],
            "t_peak": c["t_peak"],
            "m1_bar": (c["J"] - 1 if c["m1_at_m1"] else None),
            "m2_bars": m2_bars,
            "ser": ser,
            "bg": c["background"],
            "relay": c["relay"],
        })

    action_cn = {
        "SAFE_PYRAMID_ADD": "延后开扇+安全加仓",
        "TAIL_CAP": "末端预警降仓",
        "POST_TAIL_REJECT": "快缩慢张末端拒加",
        "WAIT_SAFE_STOP": "外层未开/浮盈未够",
        "HOLD_INITIAL": "入场前已开齐/维持初仓",
    }

    cards_html: List[str] = []
    for idx, it in enumerate(items, 1):
        bg = it["bg"]
        rl = it["relay"]
        act = rl["relay_action"]
        svg = render_relay_svg(
            it["ser"], it["J"], it["side"], it["tc"], it["t_peak"], it["m1_bar"], it["m2_bars"], rl
        )
        dir_txt = "做多 ▲" if it["side"] == 1 else "做空 ▼"
        dir_cls = "long" if it["side"] == 1 else "short"
        chain_badges = _format_relay_chain(rl)
        lags_txt = " · ".join(f"{lg['from']}→{lg['to']}: {lg['lag_bars']:+d}根" for lg in rl["cascade_lags"]) or "无多档滞后"

        post_detail = "无入场后新开档"
        if rl.get("first_safe_add"):
            sa = rl["first_safe_add"]
            arm_r = sa.get("arm_rel")
            post_detail = (
                f"扇形蓄势 @+{arm_r}根 ({sa['pair']}) → +{sa['rel_bar']}根回踩后 MA3 顺势拐头+顺势K"
                f" (实体={sa.get('body_atr', 0):+.2f}, 浮盈={sa['unrealized_atr']:+.2f} ATR) → ✅ 移保本加1层"
            )
        elif act == "POST_TAIL_REJECT" and rl.get("first_post_tail"):
            pt = rl["first_post_tail"]
            post_detail = f"+{pt['rel_bar']}根 外档 {pt['outer_pair']} 张开而内档 {pt['prev_pair']} 缩口(Δ3={pt['prev_dg3']:+.2f}) → ⛔ 末端背离拒加"
        elif rl.get("first_post_add"):
            pa = rl["first_post_add"]
            why = "前档已收口(末端背离)" if pa["post_tail_divergence"] else f"16根内未等到贴近MA10的回踩后MA3拐头+顺势K (浮盈={pa['unrealized_atr']:+.2f} ATR)"
            post_detail = f"扇形已蓄势 @+{pa['rel_bar']}根 ({pa['pair']}, 前档 Δ3={pa['prev_dg3']:+.2f}) → ⏳ {why}"
        elif rl.get("first_post_tail"):
            pt = rl["first_post_tail"]
            post_detail = f"+{pt['rel_bar']}根 外档 {pt['outer_pair']} 张开而内档 {pt['prev_pair']} 缩口(Δ3={pt['prev_dg3']:+.2f})"

        tail_str = " | ".join(rl["tail_reasons"]) if rl["tail_reasons"] else "无入场前末端报警"
        cards_html.append(
            f"""
<div class="card" id="card-{idx}" data-id="{idx}" data-action="{act}" data-regime="{rl['relay_regime']}" data-tag="{it['label']}">
  <div class="card-head">
    <span class="num">#{idx}</span>
    <span class="part-tag">{it['part']}</span>
    <span class="dir {dir_cls}">{dir_txt}</span>
    <span class="meta-title">{it['label']} · 入场S: <b>MA{it['pair']}</b></span>
    <span class="act-badge act-{act}">{rl['relay_regime']} · {action_cn.get(act, act)}</span>
    <span class="pts-badge">仓位: Layer②={bg['layers']} → 初仓={rl['initial_layers_at_J']} → 最高={rl['max_layers_with_relay']}</span>
    <span class="status" id="st-{idx}">未选</span>
  </div>
  <div class="metrics-bar">
    <span class="m-pill"><b>说明：</b>{it['sub_note']}</span>
    <span class="m-pill">距MA60：{rl['dist60_J']:+.2f} ATR · 16根最大顺行：{rl['max_unrealized_post']:+.2f} ATR</span>
    <span class="m-pill">接力滞后：{lags_txt}</span>
  </div>
  <div class="metrics-bar">
    <span class="m-pill"><b>入场前末端判定：</b>{tail_str}</span>
    <span class="m-pill"><b>入场后动态接力：</b>{post_detail}</span>
  </div>
  <div class="fans-bar">{chain_badges}</div>
  {svg}
  <div class="controls">
    <div class="btns">
      <button type="button" class="b-yes" onclick="pick({idx},'yes')">接力/末端判断准确</button>
      <button type="button" class="b-adj" onclick="pick({idx},'adjust')">加仓/降仓条件需调</button>
      <button type="button" class="b-no"  onclick="pick({idx},'no')">判错</button>
    </div>
    <div class="chips" data-for="{idx}">
      <span class="chip" onclick="toggleChip({idx},this)">安全加仓点合理</span>
      <span class="chip" onclick="toggleChip({idx},this)">末端识别准确</span>
      <span class="chip" onclick="toggleChip({idx},this)">-2 bar分型点满意</span>
      <span class="chip" onclick="toggleChip({idx},this)">应允许加仓但被卡</span>
      <span class="chip" onclick="toggleChip({idx},this)">这算末端不该满仓</span>
      <span class="chip" onclick="toggleChip({idx},this)">分型位置还是偏晚/偏早</span>
    </div>
    <input class="note" id="note-{idx}" type="text" placeholder="写一句判断（如：S-0391 +1根20/35开扇加仓正合适 / R6#19 -2bar分型正好避开追空）" oninput="saveNote({idx})"/>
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
<title>D-60 Layer ③ 动态开扇接力 · 末端识别 · m2_fractal_v0 复核页（{total_charts} 张）</title>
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
  .act-badge {{ font-size:11.5px; font-weight:700; padding:2px 9px; border-radius:999px; }}
  .act-SAFE_PYRAMID_ADD {{ background:#065f46; color:#6ee7b7; border:1px solid #10b981; }}
  .act-HOLD_INITIAL {{ background:#1e3a8a; color:#93c5fd; border:1px solid #3b82f6; }}
  .act-WAIT_SAFE_STOP {{ background:#374151; color:#e5e7eb; border:1px solid #6b7280; }}
  .act-POST_TAIL_REJECT {{ background:#7c2d12; color:#fdba74; border:1px solid #f97316; }}
  .act-TAIL_CAP {{ background:#7f1d1d; color:#fca5a5; border:1px solid #ef4444; }}
  .pts-badge {{ font-size:12px; color:#cbd5e1; background:#1e2433; padding:2px 8px; border-radius:4px; }}
  .status {{ margin-left:auto; font-size:12px; color:#9ca3af; }}
  .metrics-bar, .fans-bar {{ display:flex; flex-wrap:wrap; gap:6px; margin-bottom:6px; font-size:11.5px; }}
  .m-pill {{ background:#181e2c; border:1px solid #283145; color:#cbd5e1; padding:2px 8px; border-radius:5px; }}
  .fan-badge {{ padding:2px 7px; border-radius:4px; font-family:monospace; font-size:11px; }}
  .fan-badge.ortho.on {{ background:#052e16; border:1px solid #16a34a; color:#86efac; }}
  .fan-badge.ortho.off {{ background:#181b24; border:1px solid #2e3444; color:#9ca3af; }}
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
<h1>D-60 Layer ③ · 动态开扇接力 · 末端识别 &amp; `-2 bar` 顶底分型（`m2_fractal_v0`）复核页（{total_charts} 张）</h1>
<div class="sub">
  每张图展示 <code>[J - 55 .. J + 16]</code>（金线为 <code>0 bar (J)</code>，右侧微绿底为入场后 16 根演化）：<br/>
  1. <b>Section 1（8 张）</b>：你上次在 Layer ② 备注的 8 张图（紫色圆圈/文字 <code>◆分型m2(-2)</code> 为新接入的 3根K线顶底分型触发；<code>R7#30</code> 可直接查看 <code>+1..+16</code> 后续）。<br/>
  2. <b>Section 2（6 张）</b>：6 张核心正例标杆；3. <b>Section 3（12 张）</b>：<code>SAFE_PYRAMID_ADD</code>（绿线安全加仓）、<code>POST_TAIL_REJECT</code>（快缩慢张拒加）、<code>TAIL_CAP</code>（末端降仓）。
</div>

<div class="topbar">
  <div class="legends">{legend_items}
    <button type="button" class="fbtn" onclick="document.body.classList.toggle('hide-model-band')">👁️ 蓝橙阶段框</button>
  </div>
  <div class="filters">
    <button type="button" class="fbtn active" onclick="setFilter('all', this)">全部 ({total_charts})</button>
    <button type="button" class="fbtn" onclick="setFilter('SAFE_PYRAMID_ADD', this)">安全加仓</button>
    <button type="button" class="fbtn" onclick="setFilter('POST_TAIL_REJECT', this)">末端拒加</button>
    <button type="button" class="fbtn" onclick="setFilter('TAIL_CAP', this)">末端降仓</button>
    <button type="button" class="fbtn" onclick="setFilter('HOLD_INITIAL', this)">维持初仓</button>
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
const KEY = "s_trend_fan_relay_review_v1";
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
    else if(s.choice==='adjust'){{ card.classList.add('st-adjust'); btns[1].classList.add('active'); st.textContent='△ 需调整'; cnt++; }}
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
function setFilter(act, btn){{
  document.querySelectorAll('.filters .fbtn').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('.card').forEach(c=>{{
    c.style.display = (act==='all' || c.dataset.action===act) ? '' : 'none';
  }});
}}
function copyLabels(){{
  const items = [];
  for(let i=1;i<=TOTAL;i++){{
    const card = document.getElementById('card-'+i);
    const s = state[i] || {{}};
    if(s.choice || (s.chips&&s.chips.length) || s.note){{
      items.push({{id:i, tag:card.dataset.tag, pred_action:card.dataset.action, pred_regime:card.dataset.regime, choice:s.choice||null, chips:s.chips||[], note:s.note||''}});
    }}
  }}
  const txt = JSON.stringify({{review:'s_fan_relay', exported_at:new Date().toISOString(), items}}, null, 2);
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
