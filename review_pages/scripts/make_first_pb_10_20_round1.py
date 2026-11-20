#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate Round 1 visual review HTML for Sub-item 1 (First-Pullback 10-20 Corridor):
`review_pages/2026-11-19_antigravity_first_pb_10_20_round1.html`
and key JSON:
`e08_backtest/runs/2026-11-19_153_首回10_20走廊型零魔数识别器与第1轮看图认形_antigravity_explore/first_pb_10_20_round1_key.json`.

Strictly complies with D-59 & Run 153 PLAN.md:
1. Reads `candidate_pool_design.json` (strictly Design_2025_2026 >= 2025-01-01, DATA_CUTOFF = 2026-11-20T02:00:00+08:00).
2. Zero PnL / zero win-rate / zero bars after decision bar `0 (e)`.
3. Renders 26 cards:
   - Part 0: 2 explicit Anchor cards (SHFE.sn 120m short 2026-11-17 20:00, DCE.jm 5m long 2026-11-19 21:05).
   - Part 1: 24 shuffled blind cards (`14 Pass_C1` [7 DrawerA + 7 DrawerB] + `10 NearMiss_Reject`
     [4 Reject_NoMA5Cross + 3 Reject_NoPeakBreak + 3 Reject_FoundationDamaged]).
4. In blind mode (default), hides symbol, timeframe, timestamp, absolute price, and Pass/Reject group behind
   a top reveal toggle; Y-axis shows ATR-normalized offset relative to `MA20(e)`.
"""
from __future__ import annotations

import html
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
R153_DIR = ROOT / "e08_backtest/runs/2026-11-19_153_首回10_20走廊型零魔数识别器与第1轮看图认形_antigravity_explore"
POOL_JSON = R153_DIR / "candidate_pool_design.json"
RES_JSON = R153_DIR / "results_run153_recognition.json"
OUT_HTML = ROOT / "review_pages/2026-11-19_antigravity_first_pb_10_20_round1.html"
OUT_KEY = R153_DIR / "first_pb_10_20_round1_key.json"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from e08_backtest.core_v1 import (  # noqa: E402
    format_wall_clock_iso,
    load_bars,
    prepare_series,
)

DATA_CUTOFF = "2026-11-20T02:00:00+08:00"
RNG_SEED = 2026111901

SMALL_TFS = {"3m", "5m", "10m"}
MID_TFS = {"15m", "30m", "60m"}
BIG_TFS = {"120m", "240m", "1d"}

MA_ORDER = (3, 5, 10, 20, 35, 60, 120)
MA_COLORS: dict[int, str] = {
    3: "#ffffff",
    5: "#eab308",
    10: "#38bdf8",
    20: "#a855f7",
    35: "#fb923c",
    60: "#ec4899",
    120: "#64748b",
}

CHIP_GROUPS: list[tuple[str, str, list[str]]] = [
    (
        "① MA20-35地基",
        "#fb923c",
        [
            "地基:20-35开口太窄/太缓",
            "地基:交叉前太乱/麻花震荡",
            "地基:大均线(60/120)逆压不想做",
        ],
    ),
    (
        "② 10-20走廊回调",
        "#38bdf8",
        [
            "回调:时间太长/磨太久",
            "回调:太深/破MA20破坏结构",
            "回调:太浅/不像回踩",
            "回调:中间锯齿折返不干净",
        ],
    ),
    (
        "③ 触发时机与K形",
        "#eab308",
        [
            "时机:晚了1~2根(追高了)",
            "时机:早了(还没脱离盘整)",
            "K形:触发K实体偏小/留长影",
            "K形:触发K太大(止损过宽)",
        ],
    ),
]


def _tf_band(tf: str) -> str:
    if tf in SMALL_TFS:
        return "small"
    if tf in MID_TFS:
        return "mid"
    return "big"


def _pick_spaced(
    pool: list[dict[str, Any]],
    k: int,
    rng: random.Random,
    used_events: list[tuple[str, str, int]],
    used_symbols: Counter,
    used_sides: Counter,
) -> list[dict[str, Any]]:
    """Pick k readable candidates spaced >=20 bars apart on same (symbol, tf), balancing symbol & side."""
    cands = list(pool)
    rng.shuffle(cands)

    def _too_close(it: dict[str, Any]) -> bool:
        sym, tf, idx = str(it["symbol"]), str(it["tf"]), int(it["decision_idx"])
        return any(s == sym and t == tf and abs(j - idx) < 20 for s, t, j in used_events)

    picked: list[dict[str, Any]] = []
    for _ in range(k):
        eligible = [c for c in cands if not _too_close(c)]
        if not eligible:
            raise RuntimeError(f"Insufficient spaced candidates to pick {k}; got {len(picked)}")
        # Prefer least-used symbol, least-used side, and tf diversity
        used_tfs_here = Counter(p["tf"] for p in picked)
        eligible.sort(
            key=lambda x: (
                used_symbols[x["symbol"]],
                used_tfs_here[x["tf"]],
                used_sides[x["direction"]],
            )
        )
        chosen = eligible[0]
        cands.remove(chosen)
        used_events.append((str(chosen["symbol"]), str(chosen["tf"]), int(chosen["decision_idx"])))
        used_symbols[chosen["symbol"]] += 1
        used_sides[chosen["direction"]] += 1
        picked.append(chosen)
    return picked


def _build_cards(pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rng = random.Random(RNG_SEED)

    # Part 0: 2 Anchors
    anc_sn = [
        c
        for c in pool
        if c["symbol"] == "KQ.i@SHFE.sn"
        and c["tf"] == "120m"
        and c["side"] == -1
        and c["bucket"] == "Pass_C1"
        and c["decision_time"] == "2026-11-17T20:00:00+08:00"
    ]
    anc_jm = [
        c
        for c in pool
        if c["symbol"] == "KQ.i@DCE.jm"
        and c["tf"] == "5m"
        and c["side"] == 1
        and c["bucket"] == "Pass_C1"
        and c["decision_time"] == "2026-11-19T21:05:00+08:00"
    ]
    assert len(anc_sn) == 1 and len(anc_jm) == 1, f"Missing anchors: sn={len(anc_sn)}, jm={len(anc_jm)}"

    anchors = [dict(anc_sn[0], part_id="part0_anchor", blind=False), dict(anc_jm[0], part_id="part0_anchor", blind=False)]

    used_events: list[tuple[str, str, int]] = [
        (str(a["symbol"]), str(a["tf"]), int(a["decision_idx"])) for a in anchors
    ]
    used_symbols: Counter = Counter()
    used_sides: Counter = Counter()

    readable = [c for c in pool if c.get("readable_grid")]

    blind_list: list[dict[str, Any]] = []
    # 7 Pass_C1 DrawerA: 3 small, 2 mid, 2 big
    for band, cnt in (("small", 3), ("mid", 2), ("big", 2)):
        sub = [
            c
            for c in readable
            if c["bucket"] == "Pass_C1" and c["drawer"] == "DrawerA_MA60Aligned" and _tf_band(c["tf"]) == band
        ]
        for x in _pick_spaced(sub, cnt, rng, used_events, used_symbols, used_sides):
            blind_list.append(dict(x, blind_group="Pass_C1_DrawerA"))

    # 7 Pass_C1 DrawerB: 3 small, 2 mid, 2 big
    for band, cnt in (("small", 3), ("mid", 2), ("big", 2)):
        sub = [
            c
            for c in readable
            if c["bucket"] == "Pass_C1" and c["drawer"] == "DrawerB_RiverTangle" and _tf_band(c["tf"]) == band
        ]
        for x in _pick_spaced(sub, cnt, rng, used_events, used_symbols, used_sides):
            blind_list.append(dict(x, blind_group="Pass_C1_DrawerB"))

    # 4 Reject_NoMA5Cross: 2 small, 1 mid, 1 big
    for band, cnt in (("small", 2), ("mid", 1), ("big", 1)):
        sub = [c for c in readable if c["bucket"] == "Reject_NoMA5Cross" and _tf_band(c["tf"]) == band]
        for x in _pick_spaced(sub, cnt, rng, used_events, used_symbols, used_sides):
            blind_list.append(dict(x, blind_group="Reject_NoMA5Cross"))

    # 3 Reject_NoPeakBreak: 1 small, 1 mid, 1 big
    for band, cnt in (("small", 1), ("mid", 1), ("big", 1)):
        sub = [c for c in readable if c["bucket"] == "Reject_NoPeakBreak" and _tf_band(c["tf"]) == band]
        for x in _pick_spaced(sub, cnt, rng, used_events, used_symbols, used_sides):
            blind_list.append(dict(x, blind_group="Reject_NoPeakBreak"))

    # 3 Reject_FoundationDamaged: 1 small, 1 mid, 1 big
    for band, cnt in (("small", 1), ("mid", 1), ("big", 1)):
        sub = [c for c in readable if c["bucket"] == "Reject_FoundationDamaged" and _tf_band(c["tf"]) == band]
        for x in _pick_spaced(sub, cnt, rng, used_events, used_symbols, used_sides):
            blind_list.append(dict(x, blind_group="Reject_FoundationDamaged"))

    assert len(blind_list) == 24, f"Expected 24 blind cards, got {len(blind_list)}"
    rng.shuffle(blind_list)

    for b in blind_list:
        b["part_id"] = "part1_blind"
        b["blind"] = True

    all_cards = anchors + blind_list
    for idx, c in enumerate(all_cards, start=1):
        c["card_id"] = idx
    return all_cards


def _load_prep(sym: str, tf: str, cache: dict[tuple[str, str], tuple[list[dict[str, Any]], dict[str, Any]]]):
    key = (sym, tf)
    if key not in cache:
        bars = load_bars(sym, tf, data_cutoff=DATA_CUTOFF, project_root=ROOT)
        prep = prepare_series(bars, include_long_mas=True)
        cache[key] = (bars, prep)
    return cache[key]


def render_truncated_svg(
    bars_all: list[dict[str, Any]],
    prep: dict[str, Any],
    item: dict[str, Any],
    card_uid: str,
) -> str:
    """Strictly render [e - 55 .. e] (ZERO bars after e, ZERO PnL)."""
    W, H = 940, 380
    pad_l, pad_r, pad_t, pad_b = 14, 72, 22, 28
    pw = W - pad_l - pad_r
    ph = H - pad_t - pad_b

    e = int(item["decision_idx"])
    side = int(item["side"])
    t_cross = int(item["t_cross"])
    pb_start = int(item["pb_start"])
    c_peak = float(item["c_peak"])
    atr_e = max(float(item["atr14"]), 1e-9)
    ma20_e = float(prep["M"][20][e])

    i0 = max(0, e - 55)
    i1 = e  # STRICT CAUSAL CUTOFF AT e
    n = i1 - i0 + 1

    O = [float(prep["O"][t]) for t in range(i0, i1 + 1)]
    Hi = [float(prep["H"][t]) for t in range(i0, i1 + 1)]
    Lo = [float(prep["L"][t]) for t in range(i0, i1 + 1)]
    C = [float(prep["C"][t]) for t in range(i0, i1 + 1)]

    lo_v, hi_v = min(Lo), max(Hi)
    for m in MA_ORDER:
        arr = prep["M"].get(m)
        if arr is None:
            continue
        vals = [float(arr[t]) for t in range(i0, i1 + 1) if arr[t] is not None]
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

    hover_rows: list[dict[str, Any]] = []
    for k in range(n):
        t_idx = i0 + k
        rel = t_idx - e
        at_k = float(prep["A"][t_idx]) if prep["A"][t_idx] is not None and float(prep["A"][t_idx]) > 0 else atr_e
        body_atr = side * (C[k] - O[k]) / at_k
        m5 = prep["M"][5][t_idx]
        m10 = prep["M"][10][t_idx]
        m20 = prep["M"][20][t_idx]
        m35 = prep["M"][35][t_idx]
        g5_10 = side * (float(m5) - float(m10)) / at_k if (m5 is not None and m10 is not None) else None
        g10_20 = side * (float(m10) - float(m20)) / at_k if (m10 is not None and m20 is not None) else None
        g20_35 = side * (float(m20) - float(m35)) / at_k if (m20 is not None and m35 is not None) else None
        hover_rows.append({
            "rel": int(rel),
            "x": round(x_of(k), 1),
            "yc": round(y_of(C[k]), 1),
            "ts": format_wall_clock_iso(int(bars_all[t_idx]["time"]))[:16].replace("T", " "),
            "c": round(C[k], 4),
            "c_atr": round(side * (C[k] - ma20_e) / atr_e, 2),
            "body": round(body_atr, 2),
            "g5_10": round(g5_10, 2) if g5_10 is not None else None,
            "g10_20": round(g10_20, 2) if g10_20 is not None else None,
            "g20_35": round(g20_35, 2) if g20_35 is not None else None,
        })

    hover_json = html.escape(json.dumps(hover_rows, separators=(",", ":")), quote=True)
    k_e = e - i0
    cw = max(2.5, min(10.5, (pw / max(n, 1)) * 0.68))
    is_blind = "1" if item.get("blind") else "0"

    out: list[str] = [
        f'<div class="xhair-bar" id="xhair-{card_uid}">🖱️ <b>光标读数（严格截断至决策 K <code>0</code>）</b>：移动鼠标查看 <code>rel bar</code>、顺向实体 <code>ATR</code>、<code>MA5-10 / 10-20 / 20-35</code> 间距</div>',
        f'<svg class="chart-svg" id="svg-{card_uid}" data-uid="{card_uid}" data-blind="{is_blind}" data-padl="{pad_l}" data-pw="{pw}" data-n="{n}" data-bars="{hover_json}" viewBox="0 0 {W} {H}" width="100%" height="{H}" style="background:#0f1117;border-radius:8px;display:block;overflow:hidden;cursor:crosshair">',
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#0f1117"/>',
    ]

    # Horizontal grid + Y-axis labels (ATR offset in blind mode, real price when revealed or Part 0)
    for g in range(5):
        gy = pad_t + g * (ph / 4.0)
        gv = hi - g * (hi - lo) / 4.0
        g_atr = side * (gv - ma20_e) / atr_e
        out.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{W-pad_r}" y2="{gy:.1f}" stroke="#1f2430" stroke-width="1"/>')
        if item.get("blind"):
            out.append(f'<text class="y-blind" x="{W-pad_r+4}" y="{gy+4:.1f}" fill="#6b7280" font-size="10">{g_atr:+.1f} ATR</text>')
            out.append(f'<text class="y-real" x="{W-pad_r+4}" y="{gy+4:.1f}" fill="#6b7280" font-size="10" style="display:none">{gv:.6g}</text>')
        else:
            out.append(f'<text x="{W-pad_r+4}" y="{gy+4:.1f}" fill="#6b7280" font-size="10">{gv:.6g}</text>')

    # Shaded pullback corridor window `[pb_start .. e-1]`
    k_pb0 = max(0, pb_start - i0)
    k_pb1 = max(0, k_e - 1)
    if k_pb1 >= k_pb0:
        rx0 = x_of(k_pb0) - cw * 0.6
        rx1 = x_of(k_pb1) + cw * 0.6
        out.append(
            f'<rect x="{rx0:.1f}" y="{pad_t}" width="{max(2.0, rx1-rx0):.1f}" height="{ph}" fill="rgba(251,191,36,0.07)"/>'
        )

    # Vertical dashed line at MA20xMA35 cross (`t_cross`) if inside window
    k_cross = t_cross - i0
    if 0 <= k_cross < n:
        xc = x_of(k_cross)
        out.append(
            f'<line x1="{xc:.1f}" y1="{pad_t}" x2="{xc:.1f}" y2="{H-pad_b}" stroke="#38bdf8" stroke-dasharray="3 3" stroke-width="1.2" opacity="0.75"/>'
        )
        out.append(
            f'<text x="{xc+3:.1f}" y="{pad_t+12}" fill="#38bdf8" font-size="9.5" font-weight="700" text-anchor="start">20×35交叉({t_cross-e:+d})</text>'
        )

    # Horizontal dashed line for pre-pullback close peak (`c_peak`)
    if lo <= c_peak <= hi:
        yp = y_of(c_peak)
        out.append(
            f'<line x1="{pad_l}" y1="{yp:.1f}" x2="{W-pad_r}" y2="{yp:.1f}" stroke="#94a3b8" stroke-dasharray="4 3" stroke-width="1.0" opacity="0.7"/>'
        )
        out.append(
            f'<text x="{pad_l+4}" y="{max(pad_t+10, yp-4):.1f}" fill="#94a3b8" font-size="9">前高极值收盘</text>'
        )

    # Candlesticks
    for k in range(n):
        cx = x_of(k)
        o, h, l, c = O[k], Hi[k], Lo[k], C[k]
        col = "#ef4444" if c >= o else "#22c55e"
        yo, yc, yh, yl = y_of(o), y_of(c), y_of(h), y_of(l)
        out.append(f'<line x1="{cx:.1f}" y1="{yh:.1f}" x2="{cx:.1f}" y2="{yl:.1f}" stroke="{col}" stroke-width="1.25"/>')
        top, bh = min(yo, yc), max(1.5, abs(yo - yc))
        out.append(f'<rect x="{cx-cw/2:.1f}" y="{top:.1f}" width="{cw:.1f}" height="{bh:.1f}" fill="{col}" opacity="0.94"/>')

    # Moving averages
    for m in MA_ORDER:
        arr = prep["M"].get(m)
        if arr is None:
            continue
        pts: list[str] = []
        for k in range(n):
            val = arr[i0 + k]
            if val is not None:
                pts.append(f"{x_of(k):.1f},{y_of(float(val)):.1f}")
        if pts:
            is_core = m in (10, 20, 35)
            sw = "2.5" if is_core else ("1.7" if m in (3, 5) else "1.35")
            op = "0.98" if is_core else ("0.88" if m in (3, 5, 60) else "0.62")
            out.append(
                f'<polyline class="ma-line ma-{m}" fill="none" stroke="{MA_COLORS[m]}" stroke-width="{sw}" opacity="{op}" points="{" ".join(pts)}"/>'
            )

    # Decision bar `0 (触发K)` rightmost highlight
    cx_e = x_of(k_e)
    out.append(
        f'<line x1="{cx_e:.1f}" y1="{pad_t}" x2="{cx_e:.1f}" y2="{H-pad_b}" stroke="#fbbf24" stroke-dasharray="4 3" stroke-width="1.5" opacity="0.9"/>'
    )
    out.append(
        f'<text x="{cx_e-4:.1f}" y="{pad_t+12}" fill="#fbbf24" font-size="10" font-weight="700" text-anchor="end">0 (触发K)</text>'
    )
    if side == 1:
        ay = min(H - pad_b - 2, y_of(Lo[k_e]) + 11)
        out.append(f'<polygon points="{cx_e:.1f},{ay-8:.1f} {cx_e-4.5:.1f},{ay:.1f} {cx_e+4.5:.1f},{ay:.1f}" fill="#fbbf24"/>')
    else:
        ay = max(pad_t + 16, y_of(Hi[k_e]) - 11)
        out.append(f'<polygon points="{cx_e:.1f},{ay+8:.1f} {cx_e-4.5:.1f},{ay:.1f} {cx_e+4.5:.1f},{ay:.1f}" fill="#fbbf24"/>')

    # X-axis labels (`-55 .. 0`)
    for k in range(n):
        rel = (i0 + k) - e
        if rel == 0 or rel % 5 == 0:
            col = "#fbbf24" if rel == 0 else ("#9ca3af" if rel % 10 == 0 else "#4b5563")
            fs = "10" if rel % 10 == 0 or rel == 0 else "8.5"
            out.append(f'<text x="{x_of(k):.1f}" y="{H-7}" fill="{col}" font-size="{fs}" text-anchor="middle">{rel:+d}</text>')

    # Crosshair overlay
    out.append(f'<line class="xh-v" x1="0" y1="{pad_t}" x2="0" y2="{H-pad_b}" stroke="#e2e8f0" stroke-dasharray="2 2" stroke-width="1.1" style="display:none;pointer-events:none"/>')
    out.append(f'<line class="xh-h" x1="{pad_l}" y1="0" x2="{W-pad_r}" y2="0" stroke="#94a3b8" stroke-dasharray="2 3" stroke-width="0.9" style="display:none;pointer-events:none"/>')
    out.append(f'<circle class="xh-dot" cx="0" cy="0" r="3.5" fill="#38bdf8" stroke="#0f1117" stroke-width="1.2" style="display:none;pointer-events:none"/>')
    out.append(f'<rect class="xh-box" x="0" y="{H-24}" width="64" height="16" rx="4" fill="#1e293b" stroke="#60a5fa" stroke-width="1" style="display:none;pointer-events:none"/>')
    out.append(f'<text class="xh-txt" x="0" y="{H-12}" fill="#f8fafc" font-size="10" font-weight="700" text-anchor="middle" style="display:none;pointer-events:none"></text>')
    out.append("</svg>")
    return "\n".join(out)


def main() -> None:
    pool_payload = json.loads(POOL_JSON.read_text(encoding="utf-8"))
    res_payload = json.loads(RES_JSON.read_text(encoding="utf-8"))
    pool = pool_payload["candidates"]
    detector_sha = str(res_payload["script_sha256"])

    all_cards = _build_cards(pool)
    series_cache: dict[tuple[str, str], tuple[list[dict[str, Any]], dict[str, Any]]] = {}

    def _render_card(c: dict[str, Any]) -> str:
        cid = int(c["card_id"])
        bars_all, prep = _load_prep(str(c["symbol"]), str(c["tf"]), series_cache)
        svg_str = render_truncated_svg(bars_all, prep, c, str(cid))
        dir_lbl = "做多 LONG" if int(c["side"]) == 1 else "做空 SHORT"
        dir_cls = "long" if int(c["side"]) == 1 else "short"

        if not c["blind"]:
            hdr_left = (
                f'<span class="card-num">#{cid:02d}</span>'
                f'<span class="sym-tag">{html.escape(c["symbol"])} ({html.escape(c["name"])}) · {html.escape(c["tf"])}</span>'
                f'<span class="dir-badge {dir_cls}">{dir_lbl}</span>'
                f'<span class="part-badge">标尺原图 · {html.escape(c["drawer"])}</span>'
            )
            hdr_right = f'<div class="ts-txt">触发 K 开盘：{html.escape(c["decision_time"][:16].replace("T", " "))}</div>'
        else:
            hdr_left = (
                f'<span class="card-num">#{cid:02d}</span>'
                f'<span class="blind-ph">盲审样本</span>'
                f'<span class="sym-tag reveal-only" style="display:none">{html.escape(c["symbol"])} ({html.escape(c["name"])}) · {html.escape(c["tf"])}</span>'
                f'<span class="dir-badge {dir_cls}">{dir_lbl}</span>'
                f'<span class="part-badge reveal-only" style="display:none">{html.escape(c["blind_group"])}</span>'
            )
            hdr_right = f'<div class="ts-txt reveal-only" style="display:none">触发 K 开盘：{html.escape(c["decision_time"][:16].replace("T", " "))}</div>'

        feat_line = (
            f"<code>走廊回调={c['pb_bars']}根</code> · "
            f"<code>交叉至今={c['bars_since_cross']}根</code> · "
            f"<code>MA5穿10最深={c['min_g5_10_pb_atr']:+.2f} ATR</code> · "
            f"<code>触发实体={c['body_atr']:.2f} ATR</code> · "
            f"<code>g10_20={c['g10_20_atr']:+.2f}</code> · "
            f"<code>g20_35={c['g20_35_atr']:+.2f}</code>"
        )

        chip_groups_html: list[str] = []
        for g_title, g_col, chips in CHIP_GROUPS:
            btns = "".join(
                f'<button type="button" class="chip" data-chip="{html.escape(ch)}" onclick="toggleChip({cid}, this)">{html.escape(ch.split(":", 1)[1])}</button>'
                for ch in chips
            )
            chip_groups_html.append(
                f'<div class="chip-group"><span class="chip-group-label" style="color:{g_col}">{html.escape(g_title)}：</span>{btns}</div>'
            )

        tag_attr = f"C{cid:02d}"
        grp_attr = c.get("blind_group", "Anchor")

        return f"""
        <div class="card" id="card-{cid}" data-id="{cid}" data-tag="{tag_attr}" data-part="{html.escape(c['part_id'])}" data-group="{html.escape(grp_attr)}">
          <div class="card-hdr">
            <div>{hdr_left}</div>
            {hdr_right}
          </div>
          <div class="feat-bar">{feat_line}</div>
          {svg_str}
          <div class="ctrl-row">
            <div class="choice-btns">
              <button type="button" class="cbtn yes" onclick="setChoice({cid}, 'yes', this)">✅ 像（是我要的图形）</button>
              <button type="button" class="cbtn adjust" onclick="setChoice({cid}, 'adjust', this)">🔧 差一点（微调可要）</button>
              <button type="button" class="cbtn no" onclick="setChoice({cid}, 'no', this)">❌ 不像（拒掉）</button>
            </div>
            <div class="chips-wrap">
              {"".join(chip_groups_html)}
            </div>
            <input type="text" class="note-inp" id="note-{cid}" placeholder="补充备注（例如：5-10太宽 / MA20还没拐稳 / 这根就是我要的...）" oninput="saveState()"/>
          </div>
        </div>
        """

    p0_cards = [c for c in all_cards if c["part_id"] == "part0_anchor"]
    p1_cards = [c for c in all_cards if c["part_id"] == "part1_blind"]

    legend_items = "".join(
        f'<span class="leg-item"><span class="leg-swatch" style="background:{MA_COLORS[m]}"></span>MA{m}</span>'
        for m in MA_ORDER
    )

    sections = [
        (
            "Part 0 · 标尺参照原图（2 张 · 明示品种/周期/时间）",
            "沪锡 120m（2026-11-17 20:00 空头，MA35/60/120 全顺排）与焦煤 5m（2026-11-19 21:05 多头，MA35>MA60 但 MA60<MA120 且 15m 逆 MA60）。两张均由同一套零魔数 C1_BreakPeak 识别器直接命中。",
            p0_cards,
        ),
        (
            "Part 1 · 随机盲审打乱池（24 张 · 14 张 C1 放行 + 10 张近邻拒入 · 默认隐藏品种/周期/组别）",
            "全部严格截断至决策 K `0 (触发K)`，Y 轴默认以 ATR 倍数显示以防通过绝对价认出品种；淡黄色底色为 `MA10~MA20` 走廊回调区。打勾完成后再点顶部【👁 显示/隐藏品种与组别】对照隐藏分组。",
            p1_cards,
        ),
    ]

    sec_html: list[str] = []
    for s_title, s_desc, s_cards in sections:
        cards_markup = "\n".join(_render_card(c) for c in s_cards)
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
<title>小项 1 · 首回 MA10~MA20 走廊型 第 1 轮看图认形（Run 153 · 共 {len(all_cards)} 张）</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 18px 22px 60px; background: #090b10; color: #e2e8f0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
  .top-bar {{ position: sticky; top: 0; z-index: 99; background: rgba(15,17,23,0.95); backdrop-filter: blur(8px); border: 1px solid #1e293b; border-radius: 10px; padding: 12px 18px; margin-bottom: 18px; display: flex; justify-content: space-between; align-items: center; gap: 14px; flex-wrap: wrap; }}
  .top-title {{ font-size: 16px; font-weight: 700; color: #f8fafc; }}
  .top-sub {{ font-size: 12px; color: #94a3b8; margin-top: 3px; }}
  .legend-row {{ display: flex; flex-wrap: wrap; gap: 10px; margin-top: 6px; font-size: 11.5px; color: #cbd5e1; }}
  .leg-item {{ display: inline-flex; align-items: center; gap: 4px; }}
  .leg-swatch {{ width: 14px; height: 3px; display: inline-block; border-radius: 2px; }}
  .top-actions {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .btn-copy {{ background: #2563eb; color: #fff; border: none; border-radius: 6px; padding: 8px 14px; font-size: 13px; font-weight: 700; cursor: pointer; }}
  .btn-copy:hover {{ background: #1d4ed8; }}
  .btn-reveal {{ background: #0f766e; color: #ecfdf5; border: 1px solid #14b8a6; border-radius: 6px; padding: 7px 12px; font-size: 12.5px; font-weight: 600; cursor: pointer; }}
  .btn-clear {{ background: #1e293b; color: #cbd5e1; border: 1px solid #334155; border-radius: 6px; padding: 7px 11px; font-size: 12px; cursor: pointer; }}
  .part-sec {{ margin-bottom: 28px; }}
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
  .blind-ph {{ font-weight: 700; color: #94a3b8; font-size: 13px; margin-right: 6px; }}
  .sym-tag {{ font-weight: 700; color: #f8fafc; font-size: 13.5px; margin-right: 6px; }}
  .dir-badge {{ font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 4px; margin-right: 5px; }}
  .dir-badge.long {{ background: rgba(239,68,68,0.18); color: #fca5a5; border: 1px solid rgba(239,68,68,0.4); }}
  .dir-badge.short {{ background: rgba(34,197,94,0.18); color: #86efac; border: 1px solid rgba(34,197,94,0.4); }}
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
      <div class="top-title">小项 1 · 首回 MA10~MA20 走廊型 第 1 轮看图认形（Run 153 · 共 {len(all_cards)} 张）</div>
      <div class="top-sub">严格截断至决策 K <code>0 (触发K)</code>（零未来 K · 零盈亏 · 零魔法数字 <code>C1_BreakPeak</code>）· 脚本指纹 <code>{detector_sha}</code></div>
      <div class="legend-row">{legend_items}</div>
    </div>
    <div class="top-actions">
      <span id="stat-counter" style="font-size:12.5px;color:#38bdf8;font-weight:700">已标 0 / {len(all_cards)}</span>
      <button class="btn-reveal" id="btn-reveal" onclick="toggleReveal()">👁 显示/隐藏品种与组别</button>
      <button class="btn-copy" onclick="copyAnnotations()">📋 复制标注 JSON</button>
      <button class="btn-clear" onclick="clearAnnotations()">清空重标</button>
    </div>
  </div>

  {"".join(sec_html)}

<script>
const STORAGE_KEY = "agy_first_pb_10_20_round1_v1";
const DETECTOR_SHA = "{detector_sha}";
let state = {{}};
let revealed = false;

function toggleReveal() {{
  revealed = !revealed;
  document.querySelectorAll(".reveal-only").forEach(el => {{
    el.style.display = revealed ? "" : "none";
  }});
  document.querySelectorAll(".blind-ph").forEach(el => {{
    el.style.display = revealed ? "none" : "";
  }});
  document.querySelectorAll(".y-blind").forEach(el => {{
    el.style.display = revealed ? "none" : "";
  }});
  document.querySelectorAll(".y-real").forEach(el => {{
    el.style.display = revealed ? "" : "none";
  }});
  document.getElementById("btn-reveal").textContent = revealed ? "🙈 恢复盲审隐藏" : "👁 显示/隐藏品种与组别";
}}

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
        choice: st.choice || null,
        chips: st.chips || [],
        note: st.note || ""
      }});
    }}
  }});
  const payload = {{
    review: "first_pb_10_20_round1",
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

document.querySelectorAll(".chart-svg").forEach(svg => {{
  const uid = svg.getAttribute("data-uid");
  const isBlind = svg.getAttribute("data-blind") === "1";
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
    const posStr = (!isBlind || revealed)
      ? `(${{b.ts}}) · C=<code>${{b.c}}</code>`
      : `距MA20(0)=<code>${{b.c_atr}} ATR</code>`;
    barEl.innerHTML = `${{lockTag}}<b>rel=${{b.rel >= 0 ? "+" : ""}}${{b.rel}} bar</b> ${{posStr}} · 顺向实体=<code>${{b.body}} ATR</code> · g5_10=<code>${{b.g5_10}}</code> · g10_20=<code>${{b.g10_20}}</code> · g20_35=<code>${{b.g20_35}}</code>`;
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
    OUT_KEY.write_text(
        json.dumps(
            {
                "review": "first_pb_10_20_round1",
                "run_id": 153,
                "rng_seed": RNG_SEED,
                "detector_sha256": detector_sha,
                "total_cards": len(all_cards),
                "cards": all_cards,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Wrote {OUT_HTML} ({len(all_cards)} cards) and {OUT_KEY}")


if __name__ == "__main__":
    main()
