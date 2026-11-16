#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate Round 1 K-Bar + S-trend visual review HTML (`review_pages/2026-11-15_antigravity_kbar_strend_round1.html`)
and key JSON (`e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity/kbar_strend_round1_key.json`).

Complies strictly with Claude Run 98 / ZPJ review-page rules:
1. Charts truncate strictly at decision bar `e` (`[e - 55 .. e]`, zero bars after `e`, zero PnL).
2. All entry candidates are sampled ONLY inside S-trend background; Danger K (`H-24`) candidates are sampled
   ONLY after a same-direction S-trend entry hit.
3. Multi-Bar section is split into two explicit groups:
   - Group 3A: `Multi_Only` (`H-23 and not H-22`, unique to Multi-Bar)
   - Group 3B: `Both` (`H-23 and H-22`, shared with Single-Bar)
   and balanced/tagged by whether the box has an inside 3-bar fractal (`inside_fractal_any`).
4. Single-Bar section includes a dedicated subgroup of Small-Body (`0.20 <= t_body < 0.60 ATR`) + Long Open-End Wick
   (`t_R1 >= 0.30`) hits alongside the `t_body >= 0.60 ATR` baseline.
5. Reason chips for "不像" (`adjust` / `no`) are organized into 3 layer-specific groups:
   【① K形】 / 【② 均线背景】 / 【③ 位置】.
"""
from __future__ import annotations

import hashlib
import html
import importlib.util
import json
import random
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
R93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
R99_DIR = ROOT / "e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity"
OUT_HTML = ROOT / "review_pages/2026-11-15_antigravity_kbar_strend_round1.html"
OUT_KEY = R99_DIR / "kbar_strend_round1_key.json"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(R93_DIR))
sys.path.insert(0, str(R99_DIR))

spec87 = importlib.util.spec_from_file_location(
    "r87", ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py"
)
r87 = importlib.util.module_from_spec(spec87)
spec87.loader.exec_module(r87)

from make_round7 import build_software_cut_bars, fmt_ts
from s_background_scorer_v2_frozen import BG_MAS

RNG_SEED = 2026111501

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

CHIP_GROUPS: List[Tuple[str, str, List[str]]] = [
    (
        "① K线形状（调 K 子项识别器）",
        "#38bdf8",
        [
            "K形:实体偏小/力度不够",
            "K形:实体太大/追高",
            "K形:开盘端试探影线不对",
            "K形:收盘端留影线太长",
            "K形:光头光脚不喜欢",
            "K形:多根框松散/无分型",
            "K形:危险K反转力度不够",
        ],
    ),
    (
        "② 均线背景（调 Layer ①/② 均线条件）",
        "#a855f7",
        [
            "均线背景:S鼓包不够饱满/不顺",
            "均线背景:慢线托力不够/走平",
            "均线背景:MA5/10/20未成扇形",
            "均线背景:大均线(60/120)逆势压制",
        ],
    ),
    (
        "③ 结构位置（调触发时机/回踩深度/持仓段）",
        "#f59e0b",
        [
            "位置:入场早了1~2根",
            "位置:入场晚了/已在末端",
            "位置:回踩太深穿破慢线",
            "位置:回踩太浅未到位",
            "位置:危险K撤早了(主升刚起)",
            "位置:危险K撤晚了(利润已回吐)",
        ],
    ),
]


def _freeze_recognizers_snapshot() -> Dict[str, str]:
    src = R99_DIR / "s_kbar_recognizers_v2.py"
    dst = R99_DIR / "s_kbar_recognizers_v2_round1_frozen.py"
    if not dst.exists():
        shutil.copy2(src, dst)
    return {
        "s_kbar_recognizers_v2_round1_frozen.py": hashlib.sha256(dst.read_bytes()).hexdigest()[:12],
        "s_curve_detector_v2_frozen.py": hashlib.sha256((R93_DIR / "s_curve_detector_v2_frozen.py").read_bytes()).hexdigest()[:12],
        "s_background_scorer_v2_frozen.py": hashlib.sha256((R93_DIR / "s_background_scorer_v2_frozen.py").read_bytes()).hexdigest()[:12],
    }


def _stratified_pick(
    pool: List[Dict[str, Any]],
    k: int,
    rng: random.Random,
    used_events: Set[Tuple[str, str, int]],
    strata_fn: Callable[[Dict[str, Any]], Any],
) -> List[Dict[str, Any]]:
    """Round-robin sampling across strata while prioritizing hard S-trend v2 hits and enforcing >=8-bar spacing."""
    buckets: Dict[Any, List[Dict[str, Any]]] = defaultdict(list)
    for item in pool:
        buckets[strata_fn(item)].append(item)
    strata_keys = sorted(buckets.keys(), key=lambda x: str(x))
    rng.shuffle(strata_keys)
    for sk in strata_keys:
        rng.shuffle(buckets[sk])
        # Sort so hard S-trend v2 hits come first within each stratum while preserving random tie-breaking
        buckets[sk].sort(key=lambda x: (0 if x.get("also_passes_hard_v2", True) else 1, -float(x.get("morph_score", 0.7))))

    picked: List[Dict[str, Any]] = []
    used_symbols: Counter = Counter()

    def _is_close(it: Dict[str, Any]) -> bool:
        sym, tf, j = it["symbol"], it["tf"], int(it["decision_idx"])
        return any((sym, tf, j + d) in used_events for d in range(-8, 9))

    def _mark(it: Dict[str, Any]) -> None:
        sym, tf, j = it["symbol"], it["tf"], int(it["decision_idx"])
        used_events.add((sym, tf, j))
        used_symbols[sym] += 1
        picked.append(it)

    made_progress = True
    while len(picked) < k and made_progress:
        made_progress = False
        for sk in strata_keys:
            if len(picked) >= k:
                break
            b = buckets[sk]
            if not b:
                continue
            b.sort(key=lambda x: (used_symbols[x["symbol"]], 0 if x.get("also_passes_hard_v2", True) else 1))
            for i in range(len(b)):
                cand = b[i]
                if not _is_close(cand):
                    b.pop(i)
                    _mark(cand)
                    made_progress = True
                    break
    return picked


def render_truncated_kbar_svg(
    ser: Dict[str, Any],
    item: Dict[str, Any],
    card_uid: str,
) -> str:
    """Render strictly causal `[e - 55 .. e]` SVG chart (rightmost bar is decision bar `0 (e)`, ZERO bars after `e`)."""
    W, H = 940, 380
    pad_l, pad_r, pad_t, pad_b = 14, 62, 20, 28
    pw = W - pad_l - pad_r
    ph = H - pad_t - pad_b

    e = int(item["decision_idx"])
    entry_idx = int(item["entry_idx"])
    side = int(item["side"])
    pair_label = str(item["pair"])
    pf_s, ps_s = int(item["pf"]), int(item["ps"])
    tc = int(item["tc"])
    t_peak = int(item["t_peak"])

    bars_all = ser["prep"]["_bars"]
    times_all = ser["times"]
    i0 = max(0, e - 55)
    i1 = e  # STRICT TRUNCATION AT DECISION BAR `e`: NEVER draw any bar > e!
    n = i1 - i0 + 1
    bars = bars_all[i0 : i1 + 1]

    O = [float(b["open"]) for b in bars]
    Hi = [float(b["high"]) for b in bars]
    Lo = [float(b["low"]) for b in bars]
    C = [float(b["close"]) for b in bars]

    lo_v, hi_v = min(Lo), max(Hi)
    for m in BG_MAS:
        arr = ser["M"].get(m)
        if arr is None:
            continue
        vals = [float(arr[t]) for t in range(i0, i1 + 1) if np.isfinite(arr[t])]
        if vals:
            lo_v = min(lo_v, min(vals))
            hi_v = max(hi_v, max(vals))
    rng_v = max(hi_v - lo_v, 1e-6)
    lo = lo_v - 0.08 * rng_v
    hi = hi_v + 0.08 * rng_v

    def x_of(k: int) -> float:
        return pad_l + (k + 0.5) * (pw / max(n, 1))

    def y_of(v: float) -> float:
        return pad_t + (hi - v) / (hi - lo) * ph

    pv = r87.PairView(ser, pf_s, ps_s, side)
    atr_arr = pv.A
    at_e = float(atr_arr[e - 1]) if (e >= 1 and np.isfinite(atr_arr[e - 1]) and atr_arr[e - 1] > 0) else max(rng_v / 12.0, 1e-6)
    dy_px = ph / max(hi - lo, 1e-9)
    dx_px = pw / float(max(n, 1))

    hover_rows: List[Dict[str, Any]] = []
    Mf_all = ser["M"][pf_s]
    Ms_all = ser["M"][ps_s]
    for k in range(n):
        t_idx = i0 + k
        rel = t_idx - e
        at_k = float(atr_arr[max(0, t_idx - 1)]) if np.isfinite(atr_arr[max(0, t_idx - 1)]) and atr_arr[max(0, t_idx - 1)] > 0 else at_e
        body_atr = side * (C[k] - O[k]) / at_k
        rng_atr = max(Hi[k] - Lo[k], 1e-9)
        if side == 1:
            r1_k = (min(O[k], C[k]) - Lo[k]) / rng_atr
            r4_k = (Hi[k] - max(O[k], C[k])) / rng_atr
        else:
            r1_k = (Hi[k] - max(O[k], C[k])) / rng_atr
            r4_k = (min(O[k], C[k]) - Lo[k]) / rng_atr
        g_atr = side * (float(Mf_all[t_idx]) - float(Ms_all[t_idx])) / at_k if np.isfinite(Mf_all[t_idx]) and np.isfinite(Ms_all[t_idx]) else 0.0
        deg_f = 0.0
        deg_s = 0.0
        if t_idx > 0:
            deg_f = float(np.degrees(np.arctan2(side * (float(Mf_all[t_idx]) - float(Mf_all[t_idx - 1])) * dy_px, dx_px)))
            deg_s = float(np.degrees(np.arctan2(side * (float(Ms_all[t_idx]) - float(Ms_all[t_idx - 1])) * dy_px, dx_px)))
        hover_rows.append({
            "rel": int(rel),
            "x": round(x_of(k), 1),
            "yc": round(y_of(C[k]), 1),
            "ts": fmt_ts(int(times_all[t_idx])),
            "c": round(C[k], 4),
            "body": round(body_atr, 2),
            "r1": round(r1_k, 2),
            "r4": round(r4_k, 2),
            "g": round(g_atr, 2),
            "df": round(deg_f, 1),
            "ds": round(deg_s, 1),
        })

    hover_json = html.escape(json.dumps(hover_rows, separators=(",", ":")), quote=True)
    k_e = e - i0
    cw = max(2.5, min(10.5, (pw / max(n, 1)) * 0.68))

    out: List[str] = [
        f'<div class="xhair-bar" id="xhair-{card_uid}">🖱️ <b>光标读数（严格截断至决策K <code>0 (e)</code>）</b>：移动鼠标查看任意 K 线的 <code>rel bar</code>、顺向实体 ATR、开盘端影线比 <code>R1</code>、收盘端影线比 <code>R4</code> 与 <code>MA{pair_label}</code> 间距</div>',
        f'<svg class="chart-svg" id="svg-{card_uid}" data-uid="{card_uid}" data-pair="{pair_label}" data-padl="{pad_l}" data-pw="{pw}" data-n="{n}" data-ke="{k_e}" data-bars="{hover_json}" viewBox="0 0 {W} {H}" width="100%" height="{H}" style="background:#0f1117;border-radius:8px;display:block;overflow:hidden;cursor:crosshair">',
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#0f1117"/>',
    ]

    for g in range(5):
        gy = pad_t + g * (ph / 4.0)
        gv = hi - g * (hi - lo) / 4.0
        out.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{W-pad_r}" y2="{gy:.1f}" stroke="#1f2430" stroke-width="1"/>')
        out.append(f'<text x="{W-pad_r+4}" y="{gy+4:.1f}" fill="#6b7280" font-size="10">{gv:.4g}</text>')

    # Stage 1 (blue) & Stage 2 (orange) S-trend bands up to entry_idx
    for k0, k1, col in (
        (tc - i0, t_peak - i0, "rgba(56,189,248,0.08)"),
        (t_peak - i0, entry_idx - i0, "rgba(251,146,60,0.08)"),
    ):
        k0c = max(0, min(n - 1, k0))
        k1c = max(0, min(n - 1, k1))
        if k1c >= k0c:
            rx0 = x_of(k0c) - cw * 0.6
            rx1 = x_of(k1c) + cw * 0.6
            out.append(
                f'<rect class="model-band" x="{rx0:.1f}" y="{pad_t}" width="{max(2.0, rx1-rx0):.1f}" height="{ph}" fill="{col}"/>'
            )

    # Multi-bar box highlight `[box_start_idx .. e]` for Part 3 cards
    if "box_start_idx" in item:
        b0 = max(0, int(item["box_start_idx"]) - i0)
        b1 = k_e
        if b1 >= b0:
            bx0 = x_of(b0) - cw * 0.72
            bx1 = x_of(b1) + cw * 0.72
            b_hi = max(Hi[b0 : b1 + 1])
            b_lo = min(Lo[b0 : b1 + 1])
            by0 = max(pad_t + 2, y_of(b_hi) - 6)
            by1 = min(H - pad_b - 2, y_of(b_lo) + 6)
            out.append(
                f'<rect x="{bx0:.1f}" y="{by0:.1f}" width="{max(4.0, bx1-bx0):.1f}" height="{max(8.0, by1-by0):.1f}" '
                f'fill="rgba(56,189,248,0.09)" stroke="#38bdf8" stroke-dasharray="4 2" stroke-width="1.5" rx="4"/>'
            )
            frac_txt = "框内有3根分型" if item.get("inside_fractal_any") else "框内无分型"
            out.append(
                f'<text x="{(bx0+bx1)/2:.1f}" y="{max(pad_t+12, by0-4):.1f}" fill="#38bdf8" font-size="10" font-weight="700" text-anchor="middle">4根框 [-3..0] ({frac_txt})</text>'
            )

    # For Danger K (Part 4): mark earlier S-trend entry bar and consecutive with-position run `[e - run .. e]`
    if item.get("part_id") == "part4_danger_k":
        k_ent = entry_idx - i0
        if 0 <= k_ent < n:
            xe = x_of(k_ent)
            out.append(
                f'<line x1="{xe:.1f}" y1="{pad_t}" x2="{xe:.1f}" y2="{H-pad_b}" stroke="#10b981" stroke-dasharray="3 3" stroke-width="1.3" opacity="0.85"/>'
            )
            out.append(
                f'<text x="{xe:.1f}" y="{pad_t+12}" fill="#10b981" font-size="9.5" font-weight="700" text-anchor="middle">S入场({entry_idx-e:+d})</text>'
            )
        run_len = int(item["kbar_features"].get("run", 1))
        r0 = max(0, k_e - run_len)
        rx0 = x_of(r0) - cw * 0.65
        rx1 = x_of(k_e) + cw * 0.65
        out.append(
            f'<rect x="{rx0:.1f}" y="{pad_t}" width="{max(4.0, rx1-rx0):.1f}" height="{ph}" fill="rgba(244,63,94,0.07)"/>'
        )

    # Candlesticks
    for k in range(n):
        cx = x_of(k)
        o, h, l, c = O[k], Hi[k], Lo[k], C[k]
        up = c >= o
        col = "#ef4444" if up else "#22c55e"
        yo, yc, yh, yl = y_of(o), y_of(c), y_of(h), y_of(l)
        out.append(f'<line x1="{cx:.1f}" y1="{yh:.1f}" x2="{cx:.1f}" y2="{yl:.1f}" stroke="{col}" stroke-width="1.25"/>')
        top, bh = min(yo, yc), max(1.5, abs(yo - yc))
        out.append(f'<rect x="{cx-cw/2:.1f}" y="{top:.1f}" width="{cw:.1f}" height="{bh:.1f}" fill="{col}" opacity="0.94"/>')

    # Moving averages
    for m in BG_MAS:
        arr = ser["M"].get(m)
        if arr is None:
            continue
        pts: List[str] = []
        for k in range(n):
            val = float(arr[i0 + k])
            if np.isfinite(val):
                pts.append(f"{x_of(k):.1f},{y_of(val):.1f}")
        if pts:
            is_entry = m in (pf_s, ps_s)
            sw = "2.7" if is_entry else ("1.65" if m in (10, 20, 35, 50, 60) else "1.2")
            op = "1.0" if is_entry else ("0.82" if m != 120 else "0.68")
            out.append(f'<polyline class="ma-line ma-{m}" fill="none" stroke="{MA_COLORS[m]}" stroke-width="{sw}" opacity="{op}" points="{" ".join(pts)}"/>')

    # Decision bar `0 (e)` golden highlight at the rightmost edge
    if 0 <= k_e < n:
        cx_e = x_of(k_e)
        out.append(
            f'<line x1="{cx_e:.1f}" y1="{pad_t}" x2="{cx_e:.1f}" y2="{H-pad_b}" stroke="#fbbf24" stroke-dasharray="4 3" stroke-width="1.5" opacity="0.9"/>'
        )
        lbl_0 = "0 (危险K)" if item.get("part_id") == "part4_danger_k" else "0 (入场K)"
        out.append(f'<text x="{cx_e-4:.1f}" y="{pad_t+12}" fill="#fbbf24" font-size="10" font-weight="700" text-anchor="end">{lbl_0}</text>')
        if side == 1:
            ay = min(H - pad_b - 2, y_of(Lo[k_e]) + 11)
            out.append(f'<polygon points="{cx_e:.1f},{ay-8:.1f} {cx_e-4.5:.1f},{ay:.1f} {cx_e+4.5:.1f},{ay:.1f}" fill="#fbbf24"/>')
        else:
            ay = max(pad_t + 16, y_of(Hi[k_e]) - 11)
            out.append(f'<polygon points="{cx_e:.1f},{ay+8:.1f} {cx_e-4.5:.1f},{ay:.1f} {cx_e+4.5:.1f},{ay:.1f}" fill="#fbbf24"/>')

    # Relative bar axis labels (`-55 .. 0`)
    for k in range(n):
        rel = (i0 + k) - e
        if rel == 0 or rel % 5 == 0:
            col = "#fbbf24" if rel == 0 else ("#9ca3af" if rel % 10 == 0 else "#4b5563")
            fs = "10" if rel % 10 == 0 or rel == 0 else "8.5"
            out.append(f'<text x="{x_of(k):.1f}" y="{H-7}" fill="{col}" font-size="{fs}" text-anchor="middle">{rel:+d}</text>')

    # Interactive Crosshair Overlay Elements
    out.append(f'<line class="xh-v" x1="0" y1="{pad_t}" x2="0" y2="{H-pad_b}" stroke="#e2e8f0" stroke-dasharray="2 2" stroke-width="1.1" style="display:none;pointer-events:none"/>')
    out.append(f'<line class="xh-h" x1="{pad_l}" y1="0" x2="{W-pad_r}" y2="0" stroke="#94a3b8" stroke-dasharray="2 3" stroke-width="0.9" style="display:none;pointer-events:none"/>')
    out.append(f'<circle class="xh-dot" cx="0" cy="0" r="3.5" fill="#38bdf8" stroke="#0f1117" stroke-width="1.2" style="display:none;pointer-events:none"/>')
    out.append(f'<rect class="xh-box" x="0" y="{H-24}" width="64" height="16" rx="4" fill="#1e293b" stroke="#60a5fa" stroke-width="1" style="display:none;pointer-events:none"/>')
    out.append(f'<text class="xh-txt" x="0" y="{H-12}" fill="#f8fafc" font-size="10" font-weight="700" text-anchor="middle" style="display:none;pointer-events:none"></text>')

    out.append("</svg>")
    return "\n".join(out)


def _load_series_for_item(item: Dict[str, Any], cache: Dict[Tuple[str, str], Dict[str, Any]]) -> Dict[str, Any]:
    sym = str(item["symbol"])
    tf = str(item["tf"])
    if (sym, tf) in cache:
        return cache[(sym, tf)]
    cid = f"tianqin:{sym}"
    if tf.startswith("s") and tf.endswith("m"):
        ser15 = cache.get((sym, "15m")) or r87.load_series(cid, "15m", set(BG_MAS))
        cache[(sym, "15m")] = ser15
        grp = {"s30m": 2, "s60m": 4, "s120m": 8}[tf]
        sbars = build_software_cut_bars(ser15["prep"]["_bars"], grp)
        ser = r87.build_series(sbars, set(BG_MAS))
    else:
        ser = r87.load_series(cid, tf, set(BG_MAS))
    cache[(sym, tf)] = ser
    return ser


def main() -> None:
    frozen_hashes = _freeze_recognizers_snapshot()
    run99_res = json.loads((R99_DIR / "run99_results.json").read_text(encoding="utf-8"))
    pools = json.loads((R99_DIR / "strend_kbar_candidate_pools.json").read_text(encoding="utf-8"))
    pool_counts = run99_res["strend_background_linkage"]["review_page_candidate_pool_counts"]

    rng = random.Random(RNG_SEED)
    used_events: Set[Tuple[str, str, int]] = set()

    # 1. Part 1: Single-Bar Strong Body (`t_body >= 0.6 ATR` inside S-trend background) — 6 cards
    p1_cards = _stratified_pick(
        pools["single_strong"],
        6,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"]),
    )
    for c in p1_cards:
        c["part_id"] = "part1_single_strong"
        c["part_badge"] = "Part 1 · 单根强实体 (body≥0.6)"

    # 2. Part 2: Single-Bar Small-Body + Long Open-End Probe Wick (`0.20 <= t_body < 0.60, t_R1 >= 0.30`) — 6 cards
    p2_cards = _stratified_pick(
        pools["single_probe"],
        6,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"]),
    )
    for c in p2_cards:
        c["part_id"] = "part2_single_probe"
        c["part_badge"] = "Part 2 · 单根小实体+长试探影线 (0.20≤body<0.6, R1≥0.30)"

    # 3. Part 3A: Multi-Bar Exclusive (`Multi_Only = H23 and not H22`) — 4 cards (2 with fractal, 2 without fractal)
    p3a_frac = _stratified_pick(
        [x for x in pools["multi_only"] if x["inside_fractal_any"]],
        2,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"]),
    )
    p3a_nofrac = _stratified_pick(
        [x for x in pools["multi_only"] if not x["inside_fractal_any"]],
        2,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"]),
    )
    p3a_cards = p3a_frac + p3a_nofrac
    for c in p3a_cards:
        c["part_id"] = "part3a_multi_only"
        f_tag = "有框内分型" if c["inside_fractal_any"] else "无框内分型"
        c["part_badge"] = f"Part 3A · 只在多根命中 Multi_Only ({f_tag})"

    # 4. Part 3B: Multi-Bar Shared with Single-Bar (`Both = H23 and H22`) — 4 cards (2 with fractal, 2 without fractal)
    p3b_frac = _stratified_pick(
        [x for x in pools["multi_both"] if x["inside_fractal_any"]],
        2,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"]),
    )
    p3b_nofrac = _stratified_pick(
        [x for x in pools["multi_both"] if not x["inside_fractal_any"]],
        2,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"]),
    )
    p3b_cards = p3b_frac + p3b_nofrac
    for c in p3b_cards:
        c["part_id"] = "part3b_multi_both"
        f_tag = "有框内分型" if c["inside_fractal_any"] else "无框内分型"
        c["part_badge"] = f"Part 3B · 多根+单根同时命中 Both ({f_tag})"

    # 5. Part 4: Danger K (`H-24` occurring after a same-direction S-trend entry) — 8 cards
    p4_cards = _stratified_pick(
        pools["danger_k"],
        8,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"], 1 if x["bars_after_entry"] <= 6 else 2),
    )
    for c in p4_cards:
        c["part_id"] = "part4_danger_k"
        c["part_badge"] = f"Part 4 · 离场危险K (S入场后 +{c['bars_after_entry']} bar)"

    all_cards = p1_cards + p2_cards + p3a_cards + p3b_cards + p4_cards
    for idx, c in enumerate(all_cards, start=1):
        c["card_id"] = idx
        c["tag"] = f"K{idx:02d} · {c['symbol']} {c['tf']}"

    # Save key JSON with candidate counts at every layer (zero PnL!)
    key_payload = {
        "review": "kbar_strend_round1",
        "rng_seed": RNG_SEED,
        "code_hashes": frozen_hashes,
        "candidate_counts_by_layer": {
            "total_series_bars_scanned": run99_res["strend_background_linkage"]["total_series_bars_scanned"],
            "strend_stage2_soft_background_candidates": run99_res["strend_background_linkage"]["strend_stage2_soft_background"]["candidates"],
            "strend_frozen_v2_hard_entries": run99_res["strend_background_linkage"]["strend_frozen_v2_hard_entries"]["total_entries"],
            **pool_counts,
        },
        "total_cards": len(all_cards),
        "cards": all_cards,
    }
    OUT_KEY.write_text(json.dumps(key_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Build HTML
    series_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def render_card_html(c: Dict[str, Any]) -> str:
        cid = int(c["card_id"])
        ser = _load_series_for_item(c, series_cache)
        svg_str = render_truncated_kbar_svg(ser, c, str(cid))
        dir_lbl = "做多 LONG" if int(c["side"]) == 1 else "做空 SHORT"
        dir_cls = "long" if int(c["side"]) == 1 else "short"
        kf = c["kbar_features"]

        if c["part_id"] in ("part1_single_strong", "part2_single_probe"):
            feat_line = (
                f"<code>t_body={kf['t_body']:.2f} ATR</code> · "
                f"<code>开盘端影线 R1={kf['t_R1']:.2f}</code> · "
                f"<code>收盘端影线 R4={kf['t_R4']:.3f}</code> · "
                f"<code>slope20={kf['slope20']:.3f}</code> · "
                f"<code>gap1020={kf['gap1020']:.2f}</code>"
            )
        elif c["part_id"] in ("part3a_multi_only", "part3b_multi_both"):
            f_str = "✅框内有3根分型" if c.get("inside_fractal_any") else "⚪框内无分型"
            ov_str = "独有多根 (Multi_Only)" if c["part_id"] == "part3a_multi_only" else "同时单根 (Both)"
            feat_line = (
                f"<b>{ov_str}</b> · <b>{f_str}</b> · "
                f"<code>末根body={kf['t_body']:.2f} ATR</code> · "
                f"<code>up_run={int(kf['up_run'])}</code> · "
                f"<code>slope20={kf['slope20']:.3f}</code> · "
                f"<code>t_share={kf['t_share']:.2f}</code> · "
                f"<code>R4={kf['t_R4']:.3f}</code>"
            )
        else:
            feat_line = (
                f"<b>S入场后 <code>+{c['bars_after_entry']} bar</code> 触发</b> · "
                f"<code>连顺 run={int(kf['run'])}根</code> · "
                f"<code>波段涨幅 leg_gain={kf['leg_gain']:.2f} ATR</code> · "
                f"<code>逆向实体 x_body={kf['x_body']:.2f} ATR</code> · "
                f"<code>ext5={kf['ext5']:.2f}</code>"
            )

        chip_groups_html: List[str] = []
        for g_title, g_col, chips in CHIP_GROUPS:
            btns = "".join(
                f'<button type="button" class="chip" data-chip="{html.escape(ch)}" onclick="toggleChip({cid}, this)">{html.escape(ch.split(":",1)[1])}</button>'
                for ch in chips
            )
            chip_groups_html.append(
                f'<div class="chip-group"><span class="chip-group-label" style="color:{g_col}">{html.escape(g_title)}：</span>{btns}</div>'
            )

        return f"""
        <div class="card" id="card-{cid}" data-id="{cid}" data-tag="{html.escape(c['tag'])}" data-part="{html.escape(c['part_id'])}" data-pair="{html.escape(c['pair'])}">
          <div class="card-hdr">
            <div>
              <span class="card-num">#{cid:02d}</span>
              <span class="sym-tag">{html.escape(c['symbol'])} · {html.escape(c['tf'])}</span>
              <span class="dir-badge {dir_cls}">{dir_lbl}</span>
              <span class="pair-badge">S弧 MA{html.escape(c['pair'])}</span>
              <span class="layer-badge">Layer ② {c['bg_layers']}层仓 ({html.escape(c['bg_regime'])})</span>
              <span class="part-badge">{html.escape(c['part_badge'])}</span>
            </div>
            <div class="ts-txt">决策K收盘：{html.escape(c['decision_time'])}</div>
          </div>
          <div class="feat-bar">{feat_line}</div>
          {svg_str}
          <div class="ctrl-row">
            <div class="choice-btns">
              <button type="button" class="cbtn yes" onclick="setChoice({cid}, 'yes', this)">✅ 像（符合眼光）</button>
              <button type="button" class="cbtn adjust" onclick="setChoice({cid}, 'adjust', this)">🔧 差一点（位置/细节微调）</button>
              <button type="button" class="cbtn no" onclick="setChoice({cid}, 'no', this)">❌ 不像（拒掉）</button>
            </div>
            <div class="chips-wrap">
              {"".join(chip_groups_html)}
            </div>
            <input type="text" class="note-inp" id="note-{cid}" placeholder="补充备注（例如：应在 -1 bar 进 / 影线太短 / 慢线不够陡...）" oninput="saveState()"/>
          </div>
        </div>
        """

    sections = [
        (
            "Part 1 · 单根入场 K — 标准强实体基线（H-22：t_body ≥ 0.60 ATR, t_R4 ≤ 0.086, slope20 ≥ 0.021，6 张）",
            f"从 S-trend 背景内命中的 {pool_counts['pool_single_strong']} 笔强实体单根候选池中分层随机抽取 6 张，全部严格截断至决策 K `0 (e)`。",
            p1_cards,
        ),
        (
            "Part 2 · 单根入场 K — 小实体 + 长开盘端试探影线子组（0.20 ≤ t_body < 0.60 ATR, t_R1 ≥ 0.30，6 张）",
            f"Run 98 问题 4 专项：在 67 个 K1 样本中有 13 个仅因 `t_body < 0.60` 被拒（实体 `0.16~0.58 ATR`，开盘试探影线 `t_R1` 中位数 `0.46`）。本组从 S-trend 背景内命中的 {pool_counts['pool_single_probe']} 笔小实体长影线候选中抽 6 张，请 ZPJ 判断这类「长影探底回升小阳/长上影打回小阴」是否纳入单根识别器。",
            p2_cards,
        ),
        (
            "Part 3A · 多根入场 K 组 — 只在多根命中的独有候选（Multi_Only = H23 & ~H22，4 张：2 有分型 + 2 无分型）",
            f"Run 98 问题 2 专项：排除了同时满足单根 H-22 的重叠命中，仅抽多根独有命中（候选池 {pool_counts['pool_multi_only']} 笔：有框内分型 {pool_counts['pool_multi_only_with_fractal']} 笔 / 无分型 {pool_counts['pool_multi_only_without_fractal']} 笔）。蓝色虚线框标出 `[-3..0]` 4 根 K 组。",
            p3a_cards,
        ),
        (
            "Part 3B · 多根入场 K 组 — 多根与单根同时命中的重叠候选（Both = H23 & H22，4 张：2 有分型 + 2 无分型）",
            f"对照展示：既满足多根 H-23 又满足单根 H-22 的重叠候选（候选池 {pool_counts['pool_multi_both']} 笔）。在 D-61 分层回测中，这类重叠命中只归入「+ 单根入场」层，不在「+ 多根入场」层重复记账。",
            p3b_cards,
        ),
        (
            "Part 4 · 离场 / 危险 K — 同向 S-trend 入场后触发（H-24：连顺 run ≥ 1, 波段涨幅 leg_gain ≥ 2.067 ATR，8 张）",
            f"从冻结 S-trend v2 入场后 30 根内触发的 {pool_counts['pool_danger_k_after_strend_entry']} 笔同向危险 K 中分层抽取 8 张（持仓中位数 +{run99_res['strend_background_linkage']['strend_frozen_v2_hard_entries']['danger_k_within_30_bars_after_entry']['median']} 根 K）。画面严格截断在危险 K 当根 `0 (危险K)`，左侧绿色虚线标出该笔 S-trend 的入场位置。",
            p4_cards,
        ),
    ]

    sec_html: List[str] = []
    for s_title, s_desc, s_cards in sections:
        cards_markup = "\n".join(render_card_html(c) for c in s_cards)
        sec_html.append(
            f"""
            <section class="part-sec">
              <div class="sec-hdr">
                <h2>{html.escape(s_title)}</h2>
                <p>{html.escape(s_desc)}</p>
              </div>
              <div class="grid">{cards_markup}</div>
            </section>
            """
        )

    full_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>K线识别器 (H-22/H-23/H-24) × S-trend 背景联动 · 第 1 轮看图校准页 (Run 99)</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 18px 22px 60px; background: #090b10; color: #e2e8f0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
  .top-bar {{ position: sticky; top: 0; z-index: 99; background: rgba(15,17,23,0.95); backdrop-filter: blur(8px); border: 1px solid #1e293b; border-radius: 10px; padding: 12px 18px; margin-bottom: 20px; display: flex; justify-content: space-between; align-items: center; gap: 14px; flex-wrap: wrap; }}
  .top-title {{ font-size: 16px; font-weight: 700; color: #f8fafc; }}
  .top-sub {{ font-size: 12px; color: #94a3b8; margin-top: 3px; }}
  .top-actions {{ display: flex; align-items: center; gap: 10px; }}
  .btn-copy {{ background: #2563eb; color: #fff; border: none; border-radius: 6px; padding: 8px 14px; font-size: 13px; font-weight: 700; cursor: pointer; }}
  .btn-copy:hover {{ background: #1d4ed8; }}
  .btn-clear {{ background: #1e293b; color: #cbd5e1; border: 1px solid #334155; border-radius: 6px; padding: 7px 11px; font-size: 12px; cursor: pointer; }}
  .part-sec {{ margin-bottom: 30px; }}
  .sec-hdr {{ background: #11151f; border-left: 4px solid #38bdf8; padding: 10px 16px; border-radius: 6px; margin-bottom: 14px; }}
  .sec-hdr h2 {{ margin: 0 0 4px; font-size: 15px; color: #f1f5f9; }}
  .sec-hdr p {{ margin: 0; font-size: 12.5px; color: #94a3b8; line-height: 1.45; }}
  .grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }}
  @media (max-width: 1360px) {{ .grid {{ grid-template-columns: 1fr; }} }}
  .card {{ background: #121621; border: 1px solid #1e2536; border-radius: 10px; padding: 12px 14px; display: flex; flex-direction: column; gap: 8px; }}
  .card.st-yes {{ border-color: #10b981; box-shadow: 0 0 0 1px rgba(16,185,129,0.28); }}
  .card.st-adjust {{ border-color: #f59e0b; box-shadow: 0 0 0 1px rgba(245,158,11,0.28); }}
  .card.st-no {{ border-color: #ef4444; box-shadow: 0 0 0 1px rgba(239,68,68,0.28); }}
  .card-hdr {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 6px; }}
  .card-num {{ font-weight: 800; color: #fbbf24; font-size: 14px; margin-right: 6px; }}
  .sym-tag {{ font-weight: 700; color: #f8fafc; font-size: 13.5px; margin-right: 6px; }}
  .dir-badge {{ font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 4px; margin-right: 5px; }}
  .dir-badge.long {{ background: rgba(239,68,68,0.18); color: #fca5a5; border: 1px solid rgba(239,68,68,0.4); }}
  .dir-badge.short {{ background: rgba(34,197,94,0.18); color: #86efac; border: 1px solid rgba(34,197,94,0.4); }}
  .pair-badge {{ font-size: 11px; background: #1e293b; color: #38bdf8; padding: 2px 7px; border-radius: 4px; margin-right: 5px; }}
  .layer-badge {{ font-size: 11px; background: #1e1b4b; color: #c4b5fd; padding: 2px 7px; border-radius: 4px; margin-right: 5px; }}
  .part-badge {{ font-size: 11px; background: #172554; color: #93c5fd; padding: 2px 7px; border-radius: 4px; }}
  .ts-txt {{ font-size: 11.5px; color: #64748b; }}
  .feat-bar {{ font-size: 12px; color: #cbd5e1; background: #0d1017; padding: 5px 9px; border-radius: 6px; border: 1px solid #1e2433; }}
  .feat-bar code {{ color: #38bdf8; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
  .xhair-bar {{ font-size: 11.5px; color: #94a3b8; background: #0b0e14; padding: 4px 8px; border-radius: 5px; border: 1px solid #1a202c; }}
  .ctrl-row {{ display: flex; flex-direction: column; gap: 7px; margin-top: 2px; }}
  .choice-btns {{ display: flex; gap: 8px; flex-wrap: wrap; }}
  .cbtn {{ border: 1px solid #334155; background: #1e293b; color: #cbd5e1; padding: 5px 12px; border-radius: 6px; font-size: 12px; font-weight: 600; cursor: pointer; }}
  .cbtn.yes.active {{ background: #065f46; border-color: #10b981; color: #ecfdf5; }}
  .cbtn.adjust.active {{ background: #78350f; border-color: #f59e0b; color: #fffbeb; }}
  .cbtn.no.active {{ background: #7f1d1d; border-color: #ef4444; color: #fef2f2; }}
  .chips-wrap {{ display: flex; flex-direction: column; gap: 4px; background: #0d1018; padding: 6px 8px; border-radius: 6px; border: 1px solid #1b2232; }}
  .chip-group {{ display: flex; flex-wrap: wrap; align-items: center; gap: 5px; }}
  .chip-group-label {{ font-size: 11px; font-weight: 700; margin-right: 2px; }}
  .chip {{ border: 1px solid #2d3748; background: #161b26; color: #94a3b8; padding: 2px 8px; border-radius: 12px; font-size: 11px; cursor: pointer; }}
  .chip.active {{ background: #1e3a8a; border-color: #60a5fa; color: #eff6ff; font-weight: 600; }}
  .note-inp {{ width: 100%; background: #0b0e14; border: 1px solid #283142; color: #f1f5f9; border-radius: 6px; padding: 6px 10px; font-size: 12px; }}
</style>
</head>
<body>
  <div class="top-bar">
    <div>
      <div class="top-title">K线识别器（H-22 单根 / H-23 多根 / H-24 危险K）× S-trend 背景联动 · 第 1 轮看图校准页（共 {len(all_cards)} 张）</div>
      <div class="top-sub">严格截断至决策 K <code>0 (e)</code>（不画未来 K、无盈亏） · 原因标签分【① K形 / ② 均线背景 / ③ 位置】三组 · 冻结哈希 <code>{frozen_hashes['s_kbar_recognizers_v2_round1_frozen.py']}</code></div>
    </div>
    <div class="top-actions">
      <span id="stat-counter" style="font-size:12.5px;color:#38bdf8;font-weight:700">已标 0 / {len(all_cards)}</span>
      <button class="btn-copy" onclick="copyAnnotations()">📋 复制标注 JSON</button>
      <button class="btn-clear" onclick="clearAnnotations()">清空重标</button>
    </div>
  </div>

  {"".join(sec_html)}

<script>
const STORAGE_KEY = "agy_kbar_strend_round1_v1";
const DETECTOR_SHA = "{frozen_hashes['s_kbar_recognizers_v2_round1_frozen.py']}";
let state = {{}};

function loadState() {{
  try {{
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) state = JSON.parse(raw) || {{}};
  }} catch (e) {{ state = {{}}; }}
  Object.keys(state).forEach(id => {{
    const card = document.getElementById("card-" + id);
    if (!card) return;
    const st = state[id];
    if (st.choice) {{
      card.classList.remove("st-yes", "st-adjust", "st-no");
      card.classList.add("st-" + st.choice);
      card.querySelectorAll(".cbtn").forEach(b => {{
        if (b.classList.contains(st.choice)) b.classList.add("active");
      }});
    }}
    if (Array.isArray(st.chips)) {{
      card.querySelectorAll(".chip").forEach(ch => {{
        if (st.chips.includes(ch.getAttribute("data-chip"))) ch.classList.add("active");
      }});
    }}
    const inp = document.getElementById("note-" + id);
    if (inp && st.note) inp.value = st.note;
  }});
  updateCounter();
}}

function saveState() {{
  document.querySelectorAll(".card").forEach(card => {{
    const id = card.getAttribute("data-id");
    const inp = document.getElementById("note-" + id);
    if (!state[id]) state[id] = {{ choice: null, chips: [], note: "" }};
    state[id].note = inp ? inp.value.trim() : "";
  }});
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  updateCounter();
}}

function setChoice(id, choice, btn) {{
  const card = document.getElementById("card-" + id);
  if (!state[id]) state[id] = {{ choice: null, chips: [], note: "" }};
  if (state[id].choice === choice) {{
    state[id].choice = null;
    card.classList.remove("st-yes", "st-adjust", "st-no");
    btn.classList.remove("active");
  }} else {{
    state[id].choice = choice;
    card.classList.remove("st-yes", "st-adjust", "st-no");
    card.classList.add("st-" + choice);
    card.querySelectorAll(".cbtn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
  }}
  saveState();
}}

function toggleChip(id, btn) {{
  if (!state[id]) state[id] = {{ choice: null, chips: [], note: "" }};
  const val = btn.getAttribute("data-chip");
  const idx = state[id].chips.indexOf(val);
  if (idx >= 0) {{
    state[id].chips.splice(idx, 1);
    btn.classList.remove("active");
  }} else {{
    state[id].chips.push(val);
    btn.classList.add("active");
  }}
  saveState();
}}

function updateCounter() {{
  let cnt = 0;
  document.querySelectorAll(".card").forEach(card => {{
    const id = card.getAttribute("data-id");
    const st = state[id];
    if (st && (st.choice || (st.chips && st.chips.length > 0) || (st.note && st.note.length > 0))) cnt++;
  }});
  document.getElementById("stat-counter").textContent = `已标 ${{cnt}} / {len(all_cards)}`;
}}

function copyAnnotations() {{
  saveState();
  const items = [];
  document.querySelectorAll(".card").forEach(card => {{
    const id = parseInt(card.getAttribute("data-id"), 10);
    const st = state[id] || {{}};
    if (st.choice || (st.chips && st.chips.length) || st.note) {{
      items.push({{
        id: id,
        tag: card.getAttribute("data-tag"),
        part: card.getAttribute("data-part"),
        pair: card.getAttribute("data-pair"),
        choice: st.choice || null,
        chips: st.chips || [],
        note: st.note || ""
      }});
    }}
  }});
  const payload = {{
    review: "kbar_strend_round1",
    detector_sha256: DETECTOR_SHA,
    exported_at: new Date().toISOString(),
    items: items
  }};
  navigator.clipboard.writeText(JSON.stringify(payload, null, 2)).then(() => {{
    alert(`已复制 ${{items.length}} 张图的标注 JSON！直接粘贴发给 AI 即可。`);
  }});
}}

function clearAnnotations() {{
  if (!confirm("确定清空本页所有标注吗？")) return;
  localStorage.removeItem(STORAGE_KEY);
  location.reload();
}}

// Interactive SVG Crosshair
document.querySelectorAll(".chart-svg").forEach(svg => {{
  const uid = svg.getAttribute("data-uid");
  const pair = svg.getAttribute("data-pair");
  const padL = parseFloat(svg.getAttribute("data-padl"));
  const pw = parseFloat(svg.getAttribute("data-pw"));
  const n = parseInt(svg.getAttribute("data-n"), 10);
  const bars = JSON.parse(svg.getAttribute("data-bars"));
  const barEl = document.getElementById("xhair-" + uid);
  const vLine = svg.querySelector(".xh-v");
  const hLine = svg.querySelector(".xh-h");
  const dot = svg.querySelector(".xh-dot");
  const box = svg.querySelector(".xh-box");
  const txt = svg.querySelector(".xh-txt");
  let locked = false;

  function renderAt(k) {{
    if (k < 0 || k >= bars.length) return;
    const b = bars[k];
    vLine.setAttribute("x1", b.x);
    vLine.setAttribute("x2", b.x);
    vLine.style.display = "";
    hLine.setAttribute("y1", b.yc);
    hLine.setAttribute("y2", b.yc);
    hLine.style.display = "";
    dot.setAttribute("cx", b.x);
    dot.setAttribute("cy", b.yc);
    dot.style.display = "";
    const bx = Math.max(padL + 2, Math.min(padL + pw - 66, b.x - 32));
    box.setAttribute("x", bx);
    box.style.display = "";
    txt.setAttribute("x", bx + 32);
    txt.textContent = (b.rel >= 0 ? "+" : "") + b.rel + " bar";
    txt.style.display = "";
    const lockTag = locked ? "🔒 [已锁定，点击解锁] " : "";
    barEl.innerHTML = `${{lockTag}}<b>rel=${{b.rel >= 0 ? "+" : ""}}${{b.rel}} bar</b> (${{b.ts}}) · C=<code>${{b.c}}</code> · 顺向实体=<code>${{b.body}} ATR</code> · 开盘影线R1=<code>${{b.r1}}</code> · 收盘影线R4=<code>${{b.r4}}</code> · MA${{pair}}间距=<code>${{b.g}} ATR</code> (快角<code>${{b.df}}°</code>/慢角<code>${{b.ds}}°</code>)`;
  }}

  svg.addEventListener("mousemove", ev => {{
    if (locked) return;
    const rect = svg.getBoundingClientRect();
    const scaleX = 940.0 / rect.width;
    const mx = (ev.clientX - rect.left) * scaleX;
    const k = Math.max(0, Math.min(n - 1, Math.floor(((mx - padL) / pw) * n)));
    renderAt(k);
  }});
  svg.addEventListener("click", ev => {{
    locked = !locked;
    if (!locked) {{
      const rect = svg.getBoundingClientRect();
      const scaleX = 940.0 / rect.width;
      const mx = (ev.clientX - rect.left) * scaleX;
      const k = Math.max(0, Math.min(n - 1, Math.floor(((mx - padL) / pw) * n)));
      renderAt(k);
    }}
  }});
}});

loadState();
</script>
</body>
</html>
"""
    OUT_HTML.write_text(full_html, encoding="utf-8")
    print(f"Wrote {OUT_HTML} ({len(all_cards)} cards) and {OUT_KEY}")


if __name__ == "__main__":
    main()
