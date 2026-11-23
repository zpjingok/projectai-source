#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate Round 1 visual review HTML for D1_DiffBreathing (3-Line Differential Breathing Operator):
  - Output HTML: `review_pages/2026-11-22_antigravity_d1_diff_breathing_r1.html`
  - Output Key : `review_pages/scripts/d1_diff_breathing_r1_key.json`

Contents (30 cards total, strictly truncated to trigger bar `0` for pure pattern recognition):
  - Part 0 (6 Anchor cards): Today's 6 target events (`S-0653`, `S-0654 [10-22 10-20-35]`,
    `S-0654_r1 [11-11 5-10-20]`, `S-0655 [10-20-35]`, `S-0656 [20-35-60]`, `S-0657 [5-10-20]`).
  - Part 1 (24 Stratified Random Sample cards across domestic + MT4 & timeframes 5m~2d):
    8 cards of `(5, 10, 20)` + 8 cards of `(10, 20, 35)` + 8 cards of `(20, 35, 60)`,
    balanced across `FastTurn` (fast line turns positive from <=0) and `ReExpand` (gap contraction ends, dg_fm >= 0).
"""
from __future__ import annotations

import datetime
import hashlib
import html
import json
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for _p in (ROOT, ROOT / "research-ui", ROOT / "live_monitor/incubator/strategies"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import _duckhead_core as dhc  # noqa: E402

OUT_HTML = ROOT / "review_pages/2026-11-22_antigravity_d1_diff_breathing_r1.html"
OUT_KEY = ROOT / "review_pages/scripts/d1_diff_breathing_r1_key.json"
RNG_SEED = 2026112201

MA_ORDER = (3, 5, 10, 20, 35, 60)
MA_COLORS: dict[int, str] = {
    3: "#ffffff",
    5: "#eab308",
    10: "#38bdf8",
    20: "#a855f7",
    35: "#fb923c",
    60: "#ec4899",
}

CHIP_GROUPS: list[tuple[str, str, list[str]]] = [
    (
        "① 慢中线河道 (m-s)",
        "#fb923c",
        [
            "河道:中慢线开口太窄/没趋势感",
            "河道:前面太乱/震荡麻花",
            "河道:已经是第三四波末端(太老)",
        ],
    ),
    (
        "② 圆头与合拢 (f-m)",
        "#38bdf8",
        [
            "圆头:快线没有明显圆头拱起",
            "合拢:回调太浅/几乎没减速",
            "合拢:回调太深/把中线压塌了",
            "合拢:回调磨太久/失去弹性",
        ],
    ),
    (
        "③ 触发时机 (0号K)",
        "#eab308",
        [
            "时机:刚刚好(就是这根)",
            "时机:早了1~2根(还没拐稳)",
            "时机:晚了1~2根(追高/大K线止损宽)",
        ],
    ),
]


def fmt_ts(ts: int) -> str:
    return datetime.datetime.fromtimestamp(int(ts), datetime.UTC).strftime("%Y-%m-%d %H:%M")


def compute_series_pack(bars: list[dict[str, Any]]) -> dict[str, Any]:
    o, h, l, c = dhc.bars_to_ohlc(bars)
    p0 = float(c[0])
    c0 = c - p0
    smas = {m: dhc.r171.compute_sma(c0, m) + p0 for m in MA_ORDER}
    smas_rel = {m: dhc.r171.compute_sma(c0, m) for m in MA_ORDER}
    atr = dhc.r171.compute_atr(h - p0, l - p0, c0, 14)
    return {"O": o, "H": h, "L": l, "C": c, "M": smas, "M_rel": smas_rel, "A": atr}


def scan_d1_diff_breathing(
    bars: list[dict[str, Any]],
    side: int,
    triad: tuple[int, int, int] = (10, 20, 35),
    pack: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    f, m, s = triad
    if len(bars) < s + 5:
        return []
    if pack is None:
        pack = compute_series_pack(bars)
    mf = pack["M_rel"][f]
    mm = pack["M_rel"][m]
    ms = pack["M_rel"][s]
    atr = pack["A"]

    vf = side * np.diff(mf, prepend=np.nan)
    vm = side * np.diff(mm, prepend=np.nan)
    vs = side * np.diff(ms, prepend=np.nan)
    g_fm = side * (mf - mm)
    g_ms = side * (mm - ms)
    dg_fm = vf - vm

    L_max = max(14, f + 4)
    fired_reexpand: set[int] = set()
    fired_turn: set[int] = set()
    hits: list[dict[str, Any]] = []

    for j in range(s + 2, len(bars)):
        aj = float(atr[j])
        if not (np.isfinite(aj) and aj > 0 and np.isfinite(ms[j]) and np.isfinite(ms[j - 1])):
            continue
        # 1. River bed at j: all 3 lines advancing in trend direction, m-s open
        if not (vf[j] > 0.0 and vm[j] > 0.0 and vs[j] > 0.0 and g_ms[j] > 0.0):
            continue
        if not (vf[j] > vf[j - 1] and dg_fm[j] > dg_fm[j - 1]):
            continue

        w_lo = max(m + 2, j - L_max)
        w_hi = j - 1
        if w_hi < w_lo:
            continue
        chosen = None
        for cand_pk in range(w_hi, w_lo - 1, -1):
            pk_g = float(g_fm[cand_pk])
            if not (pk_g > 0.0 and pk_g >= float(g_fm[cand_pk - 1]) and pk_g > float(g_fm[cand_pk + 1])):
                continue
            v_lo = max(m + 1, cand_pk - max(3, f // 2))
            pk_vf = float(np.max(vf[v_lo : cand_pk + 1]))
            if not (pk_vf > float(vm[cand_pk]) and pk_g >= 0.5 * float(atr[cand_pk])):
                continue
            pb_slice = slice(cand_pk + 1, j)
            vf_pb = vf[pb_slice]
            vm_pb = vm[pb_slice]
            dg_pb = dg_fm[pb_slice]
            g_pb = g_fm[pb_slice]
            if len(vf_pb) < 1:
                continue
            # Midline carrier unbroken
            if float(np.min(vm_pb)) < -0.005 * aj:
                continue
            neg_dg_bars = int(np.sum(dg_pb < 0.0))
            if neg_dg_bars < 1:
                continue
            if float(np.max(g_pb)) > pk_g * 1.02 or float(np.min(g_fm[cand_pk + 1 : j + 1])) < -0.20 * pk_g:
                continue
            min_vf_pb = float(np.min(vf_pb))
            if not (min_vf_pb <= 0.60 * pk_vf and float(np.min(dg_pb)) < 0.0):
                continue
            min_g_pb = float(np.min(g_fm[cand_pk + 1 : j + 1]))
            if not (min_g_pb <= 0.96 * pk_g):
                continue
            chosen = (cand_pk, pk_g, pk_vf, min_vf_pb, min_g_pb, neg_dg_bars)
            break

        if chosen is None:
            continue
        t_pk, pk_g, pk_vf, min_vf_pb, min_g_pb, neg_dg_bars = chosen

        cond_reexpand = (
            t_pk not in fired_reexpand
            and dg_fm[j] >= -0.02 * aj
            and (dg_fm[j - 1] < 0.0 or (j >= t_pk + 3 and dg_fm[j - 2] < 0.0 and vf[j - 1] <= vf[j - 2]))
            and (dg_fm[j] >= 0.0 or (neg_dg_bars >= 2 and vf[j] > vf[j - 1] > vf[j - 2] and vf[j] >= 0.75 * vm[j]))
        )
        cond_turn = (
            t_pk not in fired_turn
            and vf[j - 1] <= 0.0
            and vf[j] > 0.0
            and (vf[j] >= 0.15 * vm[j] or g_fm[j] >= 0.25 * pk_g)
        )
        if not (cond_reexpand or cond_turn):
            continue

        if cond_reexpand:
            fired_reexpand.add(t_pk)
        if cond_turn:
            fired_turn.add(t_pk)

        hits.append(
            {
                "decision_idx": int(j),
                "t_pk": int(t_pk),
                "side": int(side),
                "triad": list(triad),
                "triad_str": f"{f}-{m}-{s}",
                "mode": "ReExpand" if cond_reexpand else "FastTurn",
                "pb_bars": int(j - t_pk),
                "pk_g_atr": round(pk_g / float(atr[t_pk]), 2),
                "tr_g_atr": round(min_g_pb / aj, 2),
                "g_fm_atr": round(float(g_fm[j]) / aj, 2),
                "g_ms_atr": round(float(g_ms[j]) / aj, 2),
                "vf_atr": round(float(vf[j]) / aj, 3),
                "vm_atr": round(float(vm[j]) / aj, 3),
                "vs_atr": round(float(vs[j]) / aj, 3),
                "min_vf_pb_atr": round(min_vf_pb / aj, 3),
                "atr14": float(aj),
            }
        )
    return hits


def render_truncated_svg(
    bars_all: list[dict[str, Any]],
    prep: dict[str, Any],
    item: dict[str, Any],
    card_uid: str,
) -> str:
    W, H = 940, 320
    pad_l, pad_r, pad_t, pad_b = 14, 68, 22, 28
    pw, ph = W - pad_l - pad_r, H - pad_t - pad_b

    e = int(item["decision_idx"])
    t_pk = int(item["t_pk"])
    side = int(item["side"])
    triad = tuple(int(x) for x in item["triad"])
    f, m, s = triad
    atr_e = max(float(item["atr14"]), 1e-9)
    mam_e = float(prep["M"][m][e])

    i0 = max(0, min(e - 52, t_pk - 18))
    i1 = e  # Strict causal cutoff at decision bar 0
    n = i1 - i0 + 1

    O = [float(prep["O"][t]) for t in range(i0, i1 + 1)]
    Hi = [float(prep["H"][t]) for t in range(i0, i1 + 1)]
    Lo = [float(prep["L"][t]) for t in range(i0, i1 + 1)]
    C = [float(prep["C"][t]) for t in range(i0, i1 + 1)]

    lo_v, hi_v = min(Lo), max(Hi)
    for ma_p in triad:
        arr = prep["M"].get(ma_p)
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

    hover_rows: list[dict[str, Any]] = []
    for k in range(n):
        t_idx = i0 + k
        rel = t_idx - e
        at_k = float(prep["A"][t_idx]) if np.isfinite(prep["A"][t_idx]) and float(prep["A"][t_idx]) > 0 else atr_e
        mf_v = prep["M"][f][t_idx]
        mm_v = prep["M"][m][t_idx]
        ms_v = prep["M"][s][t_idx]
        g_fm_k = side * (float(mf_v) - float(mm_v)) / at_k if (np.isfinite(mf_v) and np.isfinite(mm_v)) else None
        g_ms_k = side * (float(mm_v) - float(ms_v)) / at_k if (np.isfinite(mm_v) and np.isfinite(ms_v)) else None
        hover_rows.append(
            {
                "rel": int(rel),
                "x": round(x_of(k), 1),
                "yc": round(y_of(C[k]), 1),
                "ts": fmt_ts(int(bars_all[t_idx]["time"])),
                "c": round(C[k], 5),
                "c_atr": round(side * (C[k] - mam_e) / atr_e, 2),
                "g_fm": round(g_fm_k, 2) if g_fm_k is not None else None,
                "g_ms": round(g_ms_k, 2) if g_ms_k is not None else None,
            }
        )

    hover_json = html.escape(json.dumps(hover_rows, separators=(",", ":")), quote=True)
    k_e = e - i0
    cw = max(2.5, min(10.5, (pw / max(n, 1)) * 0.68))
    is_blind = "1" if item.get("blind") else "0"

    out: list[str] = [
        f'<div class="xhair-bar" id="xhair-{card_uid}">🖱️ <b>光标读数（本卡高亮均线组 <code>MA{f}-{m}-{s}</code>）</b>：移动鼠标查看 <code>rel bar</code>、快中距 <code>g_{f}_{m} (ATR)</code>、中慢距 <code>g_{m}_{s} (ATR)</code></div>',
        f'<svg class="chart-svg" id="svg-{card_uid}" data-uid="{card_uid}" data-blind="{is_blind}" data-padl="{pad_l}" data-pw="{pw}" data-n="{n}" data-bars="{hover_json}" viewBox="0 0 {W} {H}" width="100%" height="{H}" style="background:#0f1117;border-radius:8px;display:block;overflow:hidden;cursor:crosshair">',
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#0f1117"/>',
    ]

    for g in range(5):
        gy = pad_t + g * (ph / 4.0)
        gv = hi - g * (hi - lo) / 4.0
        g_atr = side * (gv - mam_e) / atr_e
        out.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{W-pad_r}" y2="{gy:.1f}" stroke="#1f2430" stroke-width="1"/>')
        if item.get("blind"):
            out.append(f'<text class="y-blind" x="{W-pad_r+4}" y="{gy+4:.1f}" fill="#6b7280" font-size="10">{g_atr:+.1f} ATR</text>')
            out.append(f'<text class="y-real" x="{W-pad_r+4}" y="{gy+4:.1f}" fill="#6b7280" font-size="10" style="display:none">{gv:.6g}</text>')
        else:
            out.append(f'<text x="{W-pad_r+4}" y="{gy+4:.1f}" fill="#6b7280" font-size="10">{gv:.6g}</text>')

    # Shaded convergence zone [t_pk .. e]
    k_pk = max(0, t_pk - i0)
    if k_e > k_pk:
        rx0 = x_of(k_pk)
        rx1 = x_of(k_e)
        out.append(
            f'<rect x="{rx0:.1f}" y="{pad_t}" width="{max(2.0, rx1-rx0):.1f}" height="{ph}" fill="rgba(56,189,248,0.07)"/>'
        )
        out.append(
            f'<line x1="{rx0:.1f}" y1="{pad_t}" x2="{rx0:.1f}" y2="{H-pad_b}" stroke="#38bdf8" stroke-dasharray="3 3" stroke-width="1.2" opacity="0.8"/>'
        )
        out.append(
            f'<text x="{rx0+3:.1f}" y="{pad_t+12}" fill="#38bdf8" font-size="9.5" font-weight="700">圆头峰({t_pk-e:+d}) {item["pk_g_atr"]:.2f}A</text>'
        )

    # Candlesticks
    for k in range(n):
        cx = x_of(k)
        o_v, h_v, l_v, c_v = O[k], Hi[k], Lo[k], C[k]
        col = "#ef4444" if c_v >= o_v else "#22c55e"
        yo, yc, yh, yl = y_of(o_v), y_of(c_v), y_of(h_v), y_of(l_v)
        out.append(f'<line x1="{cx:.1f}" y1="{yh:.1f}" x2="{cx:.1f}" y2="{yl:.1f}" stroke="{col}" stroke-width="1.2"/>')
        top, bh = min(yo, yc), max(1.5, abs(yo - yc))
        out.append(f'<rect x="{cx-cw/2:.1f}" y="{top:.1f}" width="{cw:.1f}" height="{bh:.1f}" fill="{col}" opacity="0.92"/>')

    # Moving averages: highlight ONLY the 3 MAs of item["triad"], dim others
    for ma_p in MA_ORDER:
        arr = prep["M"].get(ma_p)
        if arr is None:
            continue
        pts: list[str] = []
        for k in range(n):
            val = arr[i0 + k]
            if np.isfinite(val):
                pts.append(f"{x_of(k):.1f},{y_of(float(val)):.1f}")
        if pts:
            is_core = ma_p in triad
            sw = "2.8" if is_core else "1.1"
            op = "1.0" if is_core else "0.20"
            out.append(
                f'<polyline class="ma-line ma-{ma_p}" fill="none" stroke="{MA_COLORS[ma_p]}" stroke-width="{sw}" opacity="{op}" points="{" ".join(pts)}"/>'
            )

    # Trigger bar 0 highlight
    cx_e = x_of(k_e)
    out.append(
        f'<line x1="{cx_e:.1f}" y1="{pad_t}" x2="{cx_e:.1f}" y2="{H-pad_b}" stroke="#fbbf24" stroke-dasharray="4 3" stroke-width="1.5" opacity="0.95"/>'
    )
    out.append(
        f'<text x="{cx_e-4:.1f}" y="{pad_t+12}" fill="#fbbf24" font-size="10" font-weight="700" text-anchor="end">0 ({item["mode"]})</text>'
    )
    if side == 1:
        ay = min(H - pad_b - 2, y_of(Lo[k_e]) + 11)
        out.append(f'<polygon points="{cx_e:.1f},{ay-8:.1f} {cx_e-4.5:.1f},{ay:.1f} {cx_e+4.5:.1f},{ay:.1f}" fill="#fbbf24"/>')
    else:
        ay = max(pad_t + 16, y_of(Hi[k_e]) - 11)
        out.append(f'<polygon points="{cx_e:.1f},{ay+8:.1f} {cx_e-4.5:.1f},{ay:.1f} {cx_e+4.5:.1f},{ay:.1f}" fill="#fbbf24"/>')

    for k in range(n):
        rel = (i0 + k) - e
        if rel == 0 or rel % 5 == 0:
            col = "#fbbf24" if rel == 0 else ("#9ca3af" if rel % 10 == 0 else "#4b5563")
            fs = "10" if rel % 10 == 0 or rel == 0 else "8.5"
            out.append(f'<text x="{x_of(k):.1f}" y="{H-7}" fill="{col}" font-size="{fs}" text-anchor="middle">{rel:+d}</text>')

    out.append(f'<line class="xh-v" x1="0" y1="{pad_t}" x2="0" y2="{H-pad_b}" stroke="#e2e8f0" stroke-dasharray="2 2" stroke-width="1.1" style="display:none;pointer-events:none"/>')
    out.append(f'<line class="xh-h" x1="{pad_l}" y1="0" x2="{W-pad_r}" y2="0" stroke="#94a3b8" stroke-dasharray="2 3" stroke-width="0.9" style="display:none;pointer-events:none"/>')
    out.append(f'<circle class="xh-dot" cx="0" cy="0" r="3.5" fill="#38bdf8" stroke="#0f1117" stroke-width="1.2" style="display:none;pointer-events:none"/>')
    out.append(f'<rect class="xh-box" x="0" y="{H-24}" width="64" height="16" rx="4" fill="#1e293b" stroke="#60a5fa" stroke-width="1" style="display:none;pointer-events:none"/>')
    out.append(f'<text class="xh-txt" x="0" y="{H-12}" fill="#f8fafc" font-size="10" font-weight="700" text-anchor="middle" style="display:none;pointer-events:none"></text>')
    out.append("</svg>")
    return "\n".join(out)


def load_bars_for(sym: str, tf: str) -> list[dict[str, Any]]:
    raw_sym = sym.split(":", 1)[1] if ":" in sym else sym
    res = data_adapter.bars(ROOT, raw_sym, tf, limit=0, contract_id=sym)
    return res["bars"] if isinstance(res, dict) else res


def main() -> None:
    src_bytes = Path(__file__).read_bytes()
    detector_sha = hashlib.sha256(src_bytes).hexdigest()[:12]
    base_samples = ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"

    series_cache: dict[tuple[str, str], tuple[list[dict[str, Any]], dict[str, Any]]] = {}

    def get_series(sym: str, tf: str, max_bars: int = 1200) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        key = (sym, tf, max_bars)
        if key not in series_cache:
            b = load_bars_for(sym, tf)
            if max_bars > 0 and len(b) > max_bars:
                b = b[-max_bars:]
            series_cache[key] = (b, compute_series_pack(b))
        return series_cache[key]

    # 1. Build Part 0: 6 Anchor cards (S-0653, S-0654 [10-22], S-0654_r1 [11-11], S-0655, S-0656, S-0657)
    anchor_specs = [
        ("STR-V2-0012/S-0654 (11-11段)", "S-0654", 1794398400, (5, 10, 20)),
        ("STR-V2-0012/S-0654 (10-22段)", "S-0654", 1792641600, (10, 20, 35)),
        ("STR-V2-0012/S-0655", "S-0655", None, (10, 20, 35)),
        ("STR-V2-0012/S-0656", "S-0656", None, (20, 35, 60)),
        ("STR-V2-0012/S-0657", "S-0657", None, (5, 10, 20)),
        ("STR-V2-0012/S-0653", "S-0653", None, (10, 20, 35)),
    ]

    all_cards: list[dict[str, Any]] = []
    cid_counter = 1

    for title_lbl, sid, mjt_override, triad in anchor_specs:
        d = json.loads((base_samples / f"{sid}.json").read_text())
        sym = d.get("symbol") or d.get("contract_id")
        tf = d["timeframe"]
        side = 1 if d.get("direction") == "long" else -1
        mjt = int(mjt_override or d["main_judgment_time"])
        bars, pack = get_series(sym, tf)
        t2i = {int(b["time"]): i for i, b in enumerate(bars)}
        idx = t2i.get(mjt)
        if idx is None:
            idx = min(range(len(bars)), key=lambda i: abs(int(bars[i]["time"]) - mjt))
        hits = scan_d1_diff_breathing(bars, side, triad, pack)
        best = min(hits, key=lambda h: abs(int(h["decision_idx"]) - idx))
        card = dict(best)
        card.update(
            {
                "card_id": cid_counter,
                "part_id": "part0_anchor",
                "blind": False,
                "symbol": sym,
                "name": title_lbl,
                "tf": tf,
                "decision_time": fmt_ts(int(bars[card["decision_idx"]]["time"])),
                "blind_group": f"标尺 · {title_lbl} (偏移 {card['decision_idx'] - idx:+d}K)",
            }
        )
        all_cards.append(card)
        cid_counter += 1

    # 2. Build Part 1: 24 Random Blind cards across 3 scale buckets (8 per triad)
    scan_universe = [
        ("tianqin:KQ.i@SHFE.rb", "螺纹钢", ("15m", "60m", "240m", "1d")),
        ("tianqin:KQ.i@DCE.m", "豆粕", ("15m", "60m", "120m", "1d")),
        ("tianqin:KQ.i@CZCE.TA", "PTA", ("15m", "30m", "120m", "2d")),
        ("tianqin:KQ.i@DCE.p", "棕榈油", ("10m", "30m", "60m", "240m")),
        ("tianqin:KQ.i@CZCE.OI", "菜油", ("15m", "60m", "120m", "1d")),
        ("tianqin:KQ.i@CZCE.SA", "纯碱", ("10m", "30m", "120m", "1d")),
        ("tianqin:KQ.i@CZCE.SH", "烧碱", ("5m", "15m", "60m", "240m")),
        ("tianqin:KQ.i@GFEX.lc", "碳酸锂", ("10m", "30m", "60m", "240m")),
        ("tianqin:KQ.i@CFFEX.IM", "中证1000", ("15m", "60m", "120m", "1d")),
        ("tianqin:KQ.i@SHFE.sn", "沪锡", ("15m", "60m", "240m")),
        ("mt4:XAUUSD", "国际黄金", ("10m", "15m", "60m", "240m")),
        ("mt4:OILUSD", "美原油", ("10m", "15m", "60m", "240m")),
        ("mt4:USDCNH", "离岸人民币", ("10m", "15m", "60m", "240m")),
    ]

    triad_pools: dict[tuple[int, int, int], list[dict[str, Any]]] = {
        (5, 10, 20): [],
        (10, 20, 35): [],
        (20, 35, 60): [],
    }

    for sym, cname, tfs in scan_universe:
        for tf in tfs:
            try:
                bars, pack = get_series(sym, tf)
            except Exception:
                continue
            if len(bars) < 120:
                continue
            # Take recent 900 bars so charts are modern & fast
            start_cut = max(80, len(bars) - 900)
            for triad in ((5, 10, 20), (10, 20, 35), (20, 35, 60)):
                for side in (1, -1):
                    hits = scan_d1_diff_breathing(bars, side, triad, pack)
                    for h in hits:
                        if int(h["decision_idx"]) < start_cut:
                            continue
                        item = dict(h)
                        item.update(
                            {
                                "symbol": sym,
                                "name": cname,
                                "tf": tf,
                                "decision_time": fmt_ts(int(bars[h["decision_idx"]]["time"])),
                                "blind_group": f"D1({item['triad_str']}) · {item['mode']}",
                            }
                        )
                        triad_pools[triad].append(item)

    rng = random.Random(RNG_SEED)
    blind_picked: list[dict[str, Any]] = []
    used_sym_cnt: Counter = Counter()

    for triad in ((5, 10, 20), (10, 20, 35), (20, 35, 60)):
        pool = list(triad_pools[triad])
        rng.shuffle(pool)
        # Pick 4 FastTurn + 4 ReExpand per triad, distinct symbol+tf
        for target_mode in ("FastTurn", "ReExpand"):
            cnt = 0
            for cand in pool:
                if cand["mode"] != target_mode:
                    continue
                if used_sym_cnt[(cand["symbol"], cand["tf"])] >= 1:
                    continue
                if used_sym_cnt[cand["symbol"]] >= 3:
                    continue
                used_sym_cnt[(cand["symbol"], cand["tf"])] += 1
                used_sym_cnt[cand["symbol"]] += 1
                blind_picked.append(cand)
                cnt += 1
                if cnt >= 4:
                    break

    rng.shuffle(blind_picked)
    for cand in blind_picked:
        c = dict(cand)
        c["card_id"] = cid_counter
        c["part_id"] = "part1_blind"
        c["blind"] = True
        all_cards.append(c)
        cid_counter += 1

    def _render_card(c: dict[str, Any]) -> str:
        cid = int(c["card_id"])
        bars_all, prep = get_series(str(c["symbol"]), str(c["tf"]))
        svg_str = render_truncated_svg(bars_all, prep, c, str(cid))
        dir_lbl = "做多 LONG" if int(c["side"]) == 1 else "做空 SHORT"
        dir_cls = "long" if int(c["side"]) == 1 else "short"
        triad_badge = f'<span class="triad-badge">🎯 MA {html.escape(c["triad_str"])} · {html.escape(c["mode"])}</span>'

        if not c["blind"]:
            hdr_left = (
                f'<span class="card-num">#{cid:02d}</span>'
                f'{triad_badge}'
                f'<span class="sym-tag">{html.escape(c["symbol"])} ({html.escape(c["name"])}) · {html.escape(c["tf"])}</span>'
                f'<span class="dir-badge {dir_cls}">{dir_lbl}</span>'
                f'<span class="part-badge">{html.escape(c["blind_group"])}</span>'
            )
            hdr_right = f'<div class="ts-txt">触发 K 时间：{html.escape(c["decision_time"])}</div>'
        else:
            hdr_left = (
                f'<span class="card-num">#{cid:02d}</span>'
                f'{triad_badge}'
                f'<span class="blind-ph">随机盲审卡</span>'
                f'<span class="sym-tag reveal-only" style="display:none">{html.escape(c["symbol"])} ({html.escape(c["name"])}) · {html.escape(c["tf"])}</span>'
                f'<span class="dir-badge {dir_cls}">{dir_lbl}</span>'
                f'<span class="part-badge reveal-only" style="display:none">{html.escape(c["blind_group"])}</span>'
            )
            hdr_right = f'<div class="ts-txt reveal-only" style="display:none">触发 K 时间：{html.escape(c["decision_time"])}</div>'

        feat_line = (
            f"<code>均线桶=MA{c['triad_str']}</code> · "
            f"<code>动作={c['mode']}</code> · "
            f"<code>合拢根数={c['pb_bars']}K</code> · "
            f"<code>圆头峰→谷底={c['pk_g_atr']:.2f}A → {c['tr_g_atr']:.2f}A</code> · "
            f"<code>当前中慢河道 g_ms={c['g_ms_atr']:+.2f}A</code> · "
            f"<code>斜率 vf/vm/vs={c['vf_atr']:+.2f}/{c['vm_atr']:+.2f}/{c['vs_atr']:+.2f}</code>"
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
              <button type="button" class="cbtn yes" onclick="setChoice({cid}, 'yes', this)">✅ 像（同一种圆头回踩走势）</button>
              <button type="button" class="cbtn adjust" onclick="setChoice({cid}, 'adjust', this)">🔧 差一点（微调可要）</button>
              <button type="button" class="cbtn no" onclick="setChoice({cid}, 'no', this)">❌ 不像（杂波/假信号）</button>
            </div>
            <div class="chips-wrap">
              {"".join(chip_groups_html)}
            </div>
            <input type="text" class="note-inp" id="note-{cid}" placeholder="补充备注（例如：圆头很标准 / 5-10在20上面很舒服 / 这张前面太乱...）" oninput="saveState()"/>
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
            "Part 0 · 今日 6 个目标样本识别对照（S-0654 两段 / S-0655 / S-0656 / S-0657 / S-0653）",
            "每张图仅加粗高亮该样本所属的 3 条均线（5-10-20 / 10-20-35 / 20-35-60），其余均线自动淡化；淡蓝色底框标出 D1_DiffBreathing 自动定位的【圆头峰 → 回调结束 0 号触发 K】区间。",
            p0_cards,
        ),
        (
            "Part 1 · 全市场随机新触发盲审池（24 张 · 5-10-20 / 10-20-35 / 20-35-60 各 8 张 · FastTurn 与 ReExpand 各半）",
            "严格截断至 0 号触发 K（不看盈亏结果，只验几何识别纯度）。每张卡左上角直接标明当前所看的 3 条均线桶（🎯 MA 5-10-20 / 10-20-35 / 20-35-60），图上只加粗这 3 条线。标完点右上角【📋 复制标注 JSON】发我即可。",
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
<title>D1_DiffBreathing · 三线差速呼吸圆头识别器 第 1 轮看图验纯度（共 {len(all_cards)} 张）</title>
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
  .triad-badge {{ font-size: 11.5px; font-weight: 700; background: #1e1b4b; color: #c7d2fe; border: 1px solid #4f46e5; padding: 2px 8px; border-radius: 5px; margin-right: 6px; }}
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
      <div class="top-title">D1_DiffBreathing · 三线差速呼吸圆头识别器 第 1 轮看图验纯度（共 {len(all_cards)} 张）</div>
      <div class="top-sub">严格截断至决策 K <code>0 (触发K)</code>（每张图自动加粗对应均线桶 <code>5-10-20 / 10-20-35 / 20-35-60</code>，淡化无关均线）· 指纹 <code>{detector_sha}</code></div>
      <div class="legend-row">{legend_items}</div>
    </div>
    <div class="top-actions">
      <span id="stat-counter" style="font-size:12.5px;color:#38bdf8;font-weight:700">已标 0 / {len(all_cards)}</span>
      <button class="btn-reveal" id="btn-reveal" onclick="toggleReveal()">👁 显示/隐藏品种与时间</button>
      <button class="btn-copy" onclick="copyAnnotations()">📋 复制标注 JSON</button>
      <button class="btn-clear" onclick="clearAnnotations()">清空重标</button>
    </div>
  </div>

  {"".join(sec_html)}

<script>
const STORAGE_KEY = "agy_d1_diff_breathing_r1_v1";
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
  document.getElementById("btn-reveal").textContent = revealed ? "🙈 恢复盲审隐藏" : "👁 显示/隐藏品种与时间";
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
        group: card.getAttribute("data-group"),
        choice: st.choice || null,
        chips: st.chips || [],
        note: st.note || ""
      }});
    }}
  }});
  const payload = {{
    review: "d1_diff_breathing_r1",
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
      : `距中线(0)=<code>${{b.c_atr}} ATR</code>`;
    barEl.innerHTML = `${{lockTag}}<b>rel=${{b.rel >= 0 ? "+" : ""}}${{b.rel}} bar</b> ${{posStr}} · 快中距 g_fm=<code>${{b.g_fm}} ATR</code> · 中慢距 g_ms=<code>${{b.g_ms}} ATR</code>`;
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
                "review": "d1_diff_breathing_r1",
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
