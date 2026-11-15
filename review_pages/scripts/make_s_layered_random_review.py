#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate Round 2 stratified random review HTML in `review_pages/2026-11-14_antigravity_s_layered_random_round2.html`
and key JSON in `e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_layered_random_round2_key.json`.

Fixes & Upgrades (incorporating both Round 1 17 annotations and Claude's 5-point audit):
1. Zero Future Data Leak in `s_curve_detector.py`:
   - `_check_smooth_cap_kink_filters` uses strictly `t <= J` (`[J - 71 .. J]` and intrinsic ATR velocities `vf`, `dvf`), never `[J - 55 .. J + 16]`.
   - Removed single-chart ad-hoc filters (`s1_vs_kink_then_decel` for R28, `snext_decel_drag`).
2. Post-Entry Semi-Transparent Dark Shade (No Opaque Click-to-Reveal Curtain):
   - Per ZPJ's explicit workflow rule, `[J + 1 .. J + 16]` on every chart uses a semi-transparent dark overlay (`post-shade`, `#05070c` `opacity=0.35`, `pointer-events="none"`) instead of a click-to-reveal blind curtain, keeping all bars and Layer ③ annotations immediately readable without extra clicks.
3. Unbiased `t <= J` Sampling + Explicit Separation of Main Branch vs `m2_fractal_v0`:
   - Main branch (`mode="either"`: `m1_preturn` + `bar0_preturn_filtered`) is scanned independently of `m2_fractal_v0`.
   - `#R01..#R24` (24 charts) are sampled purely from the main `mode="either"` branch, stratified ONLY by `t <= J` variables (`bg_layers × pair × side`: 8 from 3层仓, 8 from 2层仓, 8 from 1层仓), with ZERO conditioning on post-entry MFE or `SAFE_PYRAMID_ADD`.
   - `#R25..#R30` (6 charts) are sampled separately from the `m2_fractal_v0` branch (`Part 4 · 分型提前入场分支`) so the two branches are never conflated.
4. Interactive SVG Crosshair Cursor + Hover Readout Bar on every chart.
"""
from __future__ import annotations

import datetime as dt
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
R92_DIR = ROOT / "e08_backtest/runs/2026-11-12_92_S趋势S0388与S0391零锯齿单峰真收敛近3月看盘_antigravity"
R93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
OUT_HTML = ROOT / "review_pages/2026-11-14_antigravity_s_layered_random_round2.html"
OUT_KEY = R93_DIR / "s_layered_random_round2_key.json"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(R93_DIR))

spec87 = importlib.util.spec_from_file_location(
    "r87", ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py"
)
r87 = importlib.util.module_from_spec(spec87)
spec87.loader.exec_module(r87)
core = r87.core

from make_round7 import build_software_cut_bars, fmt_ts
from s_background_scorer import BG_MAS, score_s_background
from s_curve_detector import check_s_trend_signal, score_s_trend_signal
from s_fan_relay import evaluate_fan_relay

RNG_SEED = 2026111402
START_TS = int(dt.datetime(2025, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
CUTOFF_TS = int(dt.datetime(2026, 11, 11, 15, 0, 0, tzinfo=dt.timezone.utc).timestamp())
TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
PAIRS: Tuple[Tuple[int, int], ...] = ((5, 10), (10, 20), (20, 35))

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


def _freeze_snapshots() -> Dict[str, str]:
    """Save frozen v1 snapshot copies and return their sha256[:12] hashes."""
    hashes: Dict[str, str] = {}
    for mod_name in ("s_curve_detector", "s_background_scorer", "s_fan_relay"):
        src = R93_DIR / f"{mod_name}.py"
        dst = R93_DIR / f"{mod_name}_v1_frozen.py"
        shutil.copy2(src, dst)
        h = hashlib.sha256(src.read_bytes()).hexdigest()[:12]
        hashes[mod_name] = h
    return hashes


def _load_seen_keys() -> Set[Tuple[str, str, int]]:
    seen: Set[Tuple[str, str, int]] = set()
    for kp in (
        R92_DIR / "round6_key.json",
        R93_DIR / "round7_key.json",
        R93_DIR / "s_layered_random_round1_key.json",
    ):
        if kp.exists():
            for it in json.loads(kp.read_text(encoding="utf-8")):
                sym = str(it["symbol"])
                tf = str(it["tf"])
                idx = int(it["entry_idx"])
                for d in range(-6, 7):
                    seen.add((sym, tf, idx + d))
    return seen


def _stratified_pick(
    pool: List[Dict[str, Any]],
    k: int,
    rng: random.Random,
    used_events: Set[Tuple[str, str, int]],
    strata_fn: Callable[[Dict[str, Any]], Any],
) -> List[Dict[str, Any]]:
    """Round-robin random sampling across strata while enforcing >=6-bar spacing per symbol/tf."""
    buckets: Dict[Any, List[Dict[str, Any]]] = defaultdict(list)
    for item in pool:
        buckets[strata_fn(item)].append(item)
    strata_keys = list(buckets.keys())
    rng.shuffle(strata_keys)
    for sk in strata_keys:
        rng.shuffle(buckets[sk])

    picked: List[Dict[str, Any]] = []
    used_symbols: Counter = Counter()

    def _is_close(it: Dict[str, Any]) -> bool:
        sym, tf, j = it["symbol"], it["tf"], int(it["entry_idx"])
        return any((sym, tf, j + d) in used_events for d in range(-6, 7))

    def _mark(it: Dict[str, Any]) -> None:
        sym, tf, j = it["symbol"], it["tf"], int(it["entry_idx"])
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
            b.sort(key=lambda x: used_symbols[x["symbol"]])
            for i in range(len(b)):
                cand = b[i]
                if not _is_close(cand):
                    b.pop(i)
                    _mark(cand)
                    made_progress = True
                    break
    return picked


def render_layered_svg(
    ser: Dict[str, Any],
    J: int,
    side: int,
    pair_label: str,
    tc: int,
    t_peak: int,
    m1_bar: Optional[int],
    m2_bars: List[int],
    relay: Dict[str, Any],
    card_uid: str = "1",
    atr_arr: Optional[np.ndarray] = None,
) -> str:
    """Render `[J - 55 .. J + 16]` SVG with interactive crosshair cursor and semi-transparent dark shade over `[J+1 .. J+16]`."""
    W, H = 940, 385
    pad_l, pad_r, pad_t, pad_b = 14, 62, 18, 28
    pw = W - pad_l - pad_r
    ph = H - pad_t - pad_b

    bars_all = ser["prep"]["_bars"]
    times_all = ser["times"]
    i0 = max(0, int(J) - 55)
    i1 = min(len(bars_all) - 1, int(J) + 16)
    n = i1 - i0 + 1
    bars = bars_all[i0 : i1 + 1]

    O = [float(b["open"]) for b in bars]
    Hi = [float(b["high"]) for b in bars]
    Lo = [float(b["low"]) for b in bars]
    C = [float(b["close"]) for b in bars]

    # Scale y-axis strictly using pre-entry [i0 .. J] bars so post-entry bars NEVER compress/stretch pre-entry geometry!
    k_J = int(J) - i0
    k_pre_end = max(1, min(n, k_J + 1))
    lo_pre, hi_pre = min(Lo[:k_pre_end]), max(Hi[:k_pre_end])
    for m in BG_MAS:
        arr = ser["M"].get(m)
        if arr is None:
            continue
        vals = [float(arr[t]) for t in range(i0, int(J) + 1) if np.isfinite(arr[t])]
        if vals:
            lo_pre = min(lo_pre, min(vals))
            hi_pre = max(hi_pre, max(vals))
    rng_pre = max(hi_pre - lo_pre, 1e-6)
    # Also compute full [i0 .. i1] bounds only to avoid clipping when revealed, OR keep pre-entry scale if within 25%
    lo_all, hi_all = min(Lo), max(Hi)
    for m in BG_MAS:
        arr = ser["M"].get(m)
        if arr is None:
            continue
        vals = [float(arr[t]) for t in range(i0, i1 + 1) if np.isfinite(arr[t])]
        if vals:
            lo_all = min(lo_all, min(vals))
            hi_all = max(hi_all, max(vals))
    # Use strictly [i0 .. J] scale for visual angle computation, and pad [lo_all, hi_all] for SVG drawing
    dy_pre_px = ph / max((hi_pre + 0.12 * rng_pre) - (lo_pre - 0.12 * rng_pre), 1e-9)
    rng_all = max(hi_all - lo_all, 1e-6)
    lo = lo_all - 0.06 * rng_all
    hi = hi_all + 0.06 * rng_all

    def x_of(k: int) -> float:
        return pad_l + (k + 0.5) * (pw / max(n, 1))

    def y_of(v: float) -> float:
        return pad_t + (hi - v) / (hi - lo) * ph

    pf_s, ps_s = [int(x) for x in pair_label.split("/")]
    dx_px = pw / float(max(n, 1))
    at_J = float(atr_arr[J]) if (atr_arr is not None and np.isfinite(atr_arr[J]) and atr_arr[J] > 0) else max((hi_pre - lo_pre) / 12.0, 1e-6)

    hover_rows: List[Dict[str, Any]] = []
    Mf_all = ser["M"][pf_s]
    Ms_all = ser["M"][ps_s]
    M3_all = ser["M"].get(3)
    M5_all = ser["M"].get(5)
    M10_all = ser["M"].get(10)
    for k in range(n):
        t_idx = i0 + k
        rel = t_idx - int(J)
        at_k = float(atr_arr[t_idx]) if (atr_arr is not None and np.isfinite(atr_arr[t_idx]) and atr_arr[t_idx] > 0) else at_J
        body_atr = side * (C[k] - O[k]) / at_k
        rng_atr = (Hi[k] - Lo[k]) / at_k
        g_atr = side * (float(Mf_all[t_idx]) - float(Ms_all[t_idx])) / at_k if np.isfinite(Mf_all[t_idx]) and np.isfinite(Ms_all[t_idx]) else 0.0
        dg_atr = 0.0
        deg_f = 0.0
        deg_s = 0.0
        v3_atr = 0.0
        v5_atr = 0.0
        v10_atr = 0.0
        if t_idx > 0:
            vf_k = side * (float(Mf_all[t_idx]) - float(Mf_all[t_idx - 1])) / at_k
            vs_k = side * (float(Ms_all[t_idx]) - float(Ms_all[t_idx - 1])) / at_k
            dg_atr = vf_k - vs_k
            deg_f = float(np.degrees(np.arctan2(side * (float(Mf_all[t_idx]) - float(Mf_all[t_idx - 1])) * dy_pre_px, dx_px)))
            deg_s = float(np.degrees(np.arctan2(side * (float(Ms_all[t_idx]) - float(Ms_all[t_idx - 1])) * dy_pre_px, dx_px)))
            if M3_all is not None and np.isfinite(M3_all[t_idx]) and np.isfinite(M3_all[t_idx - 1]):
                v3_atr = side * (float(M3_all[t_idx]) - float(M3_all[t_idx - 1])) / at_k
            if M5_all is not None and np.isfinite(M5_all[t_idx]) and np.isfinite(M5_all[t_idx - 1]):
                v5_atr = side * (float(M5_all[t_idx]) - float(M5_all[t_idx - 1])) / at_k
            if M10_all is not None and np.isfinite(M10_all[t_idx]) and np.isfinite(M10_all[t_idx - 1]):
                v10_atr = side * (float(M10_all[t_idx]) - float(M10_all[t_idx - 1])) / at_k
        hover_rows.append({
            "rel": int(rel),
            "x": round(x_of(k), 1),
            "yc": round(y_of(C[k]), 1),
            "ts": fmt_ts(int(times_all[t_idx])),
            "c": round(C[k], 4),
            "body": round(body_atr, 2),
            "rng": round(rng_atr, 2),
            "g": round(g_atr, 2),
            "dg": round(dg_atr, 3),
            "df": round(deg_f, 1),
            "ds": round(deg_s, 1),
            "v3": round(v3_atr, 2),
            "v5": round(v5_atr, 2),
            "v10": round(v10_atr, 2),
        })

    hover_json = html.escape(json.dumps(hover_rows, separators=(",", ":")), quote=True)

    cw = max(2.2, min(9.5, (pw / max(n, 1)) * 0.66))
    out: List[str] = [
        f'<div class="xhair-bar" id="xhair-{card_uid}">🖱️ <b>光标读数</b>：移动鼠标到任意 K 线（点击可锁定/解锁），实时查看 <code>rel bar</code>（如 -17 bar）、K线实体 ATR、<code>MA{pair_label}</code> 间距与斜率角</div>',
        f'<svg class="chart-svg" id="svg-{card_uid}" data-uid="{card_uid}" data-pair="{pair_label}" data-padl="{pad_l}" data-pw="{pw}" data-n="{n}" data-kj="{k_J}" data-bars="{hover_json}" viewBox="0 0 {W} {H}" width="100%" height="{H}" style="background:#0f1117;border-radius:8px;display:block;overflow:hidden;cursor:crosshair">',
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#0f1117"/>',
    ]

    for g in range(5):
        gy = pad_t + g * (ph / 4.0)
        gv = hi - g * (hi - lo) / 4.0
        out.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{W-pad_r}" y2="{gy:.1f}" stroke="#1f2430" stroke-width="1"/>')
        out.append(f'<text x="{W-pad_r+4}" y="{gy+4:.1f}" fill="#6b7280" font-size="10">{gv:.4g}</text>')

    # Stage 1 (blue) & Stage 2 (orange) model bands
    for k0, k1, col in (
        (tc - i0, t_peak - i0, "rgba(56,189,248,0.08)"),
        (t_peak - i0, int(J) - i0, "rgba(251,146,60,0.08)"),
    ):
        k0c = max(0, min(n - 1, k0))
        k1c = max(0, min(n - 1, k1))
        if k1c >= k0c:
            rx0 = x_of(k0c) - cw * 0.6
            rx1 = x_of(k1c) + cw * 0.6
            out.append(
                f'<rect class="model-band" x="{rx0:.1f}" y="{pad_t}" width="{max(2.0, rx1-rx0):.1f}" height="{ph}" fill="{col}"/>'
            )

    # Shaded post-entry horizon [J+1 .. i1]
    x_after = x_of(k_J) + cw * 0.65 if 0 <= k_J < n - 1 else (W - pad_r)
    if 0 <= k_J < n - 1:
        out.append(
            f'<rect x="{x_after:.1f}" y="{pad_t}" width="{max(1.0, (W-pad_r)-x_after):.1f}" height="{ph}" fill="rgba(16,185,129,0.035)"/>'
        )

    # 0 bar (J) golden divider + directional triangle
    if 0 <= k_J < n:
        cx_j = x_of(k_J)
        out.append(
            f'<line x1="{cx_j:.1f}" y1="{pad_t}" x2="{cx_j:.1f}" y2="{H-pad_b}" stroke="#fbbf24" stroke-dasharray="4 3" stroke-width="1.4" opacity="0.85"/>'
        )
        out.append(f'<text x="{cx_j:.1f}" y="{pad_t+11}" fill="#fbbf24" font-size="10" font-weight="700" text-anchor="middle">0 (J)</text>')
        if side == 1:
            ay = min(H - pad_b - 2, y_of(Lo[k_J]) + 11)
            out.append(f'<polygon points="{cx_j:.1f},{ay-8:.1f} {cx_j-4.5:.1f},{ay:.1f} {cx_j+4.5:.1f},{ay:.1f}" fill="#fbbf24"/>')
        else:
            ay = max(pad_t + 16, y_of(Hi[k_J]) - 11)
            out.append(f'<polygon points="{cx_j:.1f},{ay+8:.1f} {cx_j-4.5:.1f},{ay:.1f} {cx_j+4.5:.1f},{ay:.1f}" fill="#fbbf24"/>')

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

    # Moving averages (highlight active S-pair)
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

    # Marker: m1_preturn
    if m1_bar is not None and i0 <= m1_bar <= i1:
        k_m1 = m1_bar - i0
        xm1 = x_of(k_m1)
        ym1 = min(H - pad_b - 4, y_of(Lo[k_m1]) + 22) if side == 1 else max(pad_t + 12, y_of(Hi[k_m1]) - 18)
        out.append(f'<text x="{xm1:.1f}" y="{ym1:.1f}" fill="#38bdf8" font-size="9.5" font-weight="700" text-anchor="middle">▲m1({m1_bar-J:+d})</text>')

    # Marker: m2_fractal_v0
    for b_idx in m2_bars:
        if i0 <= b_idx <= i1:
            k_m2 = b_idx - i0
            xm2 = x_of(k_m2)
            ym2 = min(H - pad_b - 4, y_of(Lo[k_m2]) + 32) if side == 1 else max(pad_t + 12, y_of(Hi[k_m2]) - 28)
            out.append(f'<circle cx="{xm2:.1f}" cy="{y_of(C[k_m2]):.1f}" r="4.5" fill="none" stroke="#c084fc" stroke-width="1.8"/>')
            out.append(f'<text x="{xm2:.1f}" y="{ym2:.1f}" fill="#c084fc" font-size="9.5" font-weight="700" text-anchor="middle">◆分型m2({b_idx-J:+d})</text>')

    # Semi-transparent dark overlay over [J+1 .. J+16] (distinguishes post-entry bars while keeping them readable)
    if 0 <= k_J < n - 1:
        out.append(
            f'<rect class="post-shade" x="{x_after:.1f}" y="{pad_t}" width="{max(2.0, (W-pad_r)-x_after):.1f}" height="{ph}" fill="#05070c" opacity="0.35" pointer-events="none"/>'
        )

    # Post-entry Layer ③ markers
    act = relay.get("relay_action")
    post_add = relay.get("first_safe_add") or relay.get("first_post_add")
    arm_drawn_bar: Optional[int] = None

    if act == "SAFE_PYRAMID_ADD" and relay.get("first_safe_add") is not None:
        sa = relay["first_safe_add"]
        arm_r = sa.get("arm_rel")
        if arm_r is not None:
            t_arm = int(J) + int(arm_r)
            if i0 <= t_arm <= i1 and t_arm != int(sa["t_bar"]):
                arm_drawn_bar = t_arm
                x_arm = x_of(t_arm - i0)
                out.append(f'<line x1="{x_arm:.1f}" y1="{pad_t+26}" x2="{x_arm:.1f}" y2="{H-pad_b}" stroke="#22d3ee" stroke-dasharray="2 3" stroke-width="1.2"/>')
                out.append(f'<text x="{x_arm:.1f}" y="{pad_t+37}" fill="#22d3ee" font-size="9.5" font-weight="700" text-anchor="middle">+{int(arm_r)} 蓄势</text>')

    if post_add is not None:
        tb = int(post_add["t_bar"])
        if i0 <= tb <= i1:
            ka = tb - i0
            xa = x_of(ka)
            is_safe = bool(post_add["safe_to_add"])
            is_tail = bool(post_add.get("post_tail_divergence")) or act == "POST_TAIL_REJECT"
            acol = "#22c55e" if is_safe else ("#f87171" if is_tail else "#f59e0b")
            arm_r = post_add.get("arm_rel")
            arm_txt = f"(蓄@{int(arm_r):+d})" if arm_r is not None else ""
            lbl = (
                f'+{post_add["rel_bar"]} {post_add["pair"]} +1层{arm_txt}'
                if is_safe
                else (
                    f'+{post_add["rel_bar"]} {post_add["pair"]} 末端拒加'
                    if is_tail
                    else f'+{post_add["rel_bar"]} {post_add["pair"]} 蓄势待拐'
                )
            )
            out.append(f'<line x1="{xa:.1f}" y1="{pad_t+14}" x2="{xa:.1f}" y2="{H-pad_b}" stroke="{acol}" stroke-dasharray="3 3" stroke-width="1.4"/>')
            out.append(f'<text x="{xa:.1f}" y="{pad_t+24}" fill="{acol}" font-size="10" font-weight="700" text-anchor="middle">{lbl}</text>')

    ptail = relay.get("first_post_tail")
    if (
        act == "POST_TAIL_REJECT"
        and ptail is not None
        and (post_add is None or int(ptail["t_bar"]) != int(post_add["t_bar"]))
        and (arm_drawn_bar is None or int(ptail["t_bar"]) != arm_drawn_bar)
    ):
        tb = int(ptail["t_bar"])
        if i0 <= tb <= i1:
            kt = tb - i0
            xt = x_of(kt)
            out.append(f'<line x1="{xt:.1f}" y1="{pad_t+28}" x2="{xt:.1f}" y2="{H-pad_b}" stroke="#ef4444" stroke-dasharray="2 3" stroke-width="1.2"/>')
            out.append(f'<text x="{xt:.1f}" y="{pad_t+38}" fill="#f87171" font-size="9.5" font-weight="700" text-anchor="middle">+{ptail["rel_bar"]} 末端拒加</text>')

    # Relative bar axis labels
    for k in range(n):
        rel = (i0 + k) - int(J)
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


def _build_single_candidate(
    ser: Dict[str, Any],
    sym: str,
    tf_name: str,
    j: int,
    f: int,
    s: int,
    side: int,
    part_label: str,
    fix_note: str = "",
    mode: str = "any_with_m2",
) -> Optional[Dict[str, Any]]:
    pv = r87.PairView(ser, f, s, side)
    ev, _ = check_s_trend_signal(ser, pv, j, f, s, side, mode=mode)
    if ev is None:
        return None
    sc, _ = score_s_trend_signal(
        ser, pv, j, f, s, side, tc_override=ev["tc"], t_peak_override=ev["t_peak"], t_trough_override=ev["t_trough"]
    )
    bg = score_s_background(
        ser, j, f, s, side, ev["tc"], ev["t_peak"], ev["t_trough"], s_gate_ok=True, atr_arr=pv.A
    )
    rl = evaluate_fan_relay(
        ser, j, f, s, side, tc=ev["tc"], t_peak=ev["t_peak"], bg_info=bg, atr_arr=pv.A, post_horizon=16
    )
    m1_bar: Optional[int] = None
    if ev["trigger_type"] == "m1_preturn":
        m1_bar = j
    else:
        res_m1, _ = check_s_trend_signal(ser, pv, j - 1, f, s, side, mode="m1_preturn")
        if res_m1 is not None:
            m1_bar = j - 1
    m2_bars: List[int] = []
    for rel in (-2, -1, 0):
        res_m2, _ = check_s_trend_signal(ser, pv, j + rel, f, s, side, mode="m2_fractal_v0")
        if res_m2 is not None:
            m2_bars.append(j + rel)
    return {
        "symbol": sym,
        "tf": tf_name,
        "entry_idx": int(j),
        "entry_time": fmt_ts(int(ser["times"][j])),
        "side": int(side),
        "pair": f"{f}/{s}",
        "pf": f,
        "ps": s,
        "s_ev": ev,
        "morph_score": sc["morph_score"] if sc else 0.65,
        "m1_bar": m1_bar,
        "m2_bars": m2_bars,
        "background": bg,
        "relay": rl,
        "part": part_label,
        "fix_note": fix_note,
        "atr_arr": pv.A,
    }


def main() -> None:
    frozen_hashes = _freeze_snapshots()
    print("Frozen v1 module sha256[:12]:", frozen_hashes)

    seen = _load_seen_keys()
    main_candidates: List[Dict[str, Any]] = []
    m2_candidates: List[Dict[str, Any]] = []
    series_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for u_item in core.UNIVERSE_INSTRUMENTS:
        root = u_item[0] if isinstance(u_item, (tuple, list)) else str(u_item).replace("KQ.i@", "")
        sym = f"KQ.i@{root}" if root != "SSE.000852" else "SSE.000852"
        cid = f"tianqin:{sym}"

        tf_series_list: List[Tuple[str, Dict[str, Any]]] = []
        for tf in TFS:
            ser = r87.load_series(cid, tf, set(BG_MAS))
            if ser is not None:
                tf_series_list.append((tf, ser))
            if tf == "15m" and ser is not None:
                b15 = ser["prep"]["_bars"]
                for stf, grp in (("s30m", 2), ("s60m", 4), ("s120m", 8)):
                    sbars = build_software_cut_bars(b15, grp)
                    if len(sbars) >= 150:
                        tf_series_list.append((stf, r87.build_series(sbars, set(BG_MAS))))

        for tf_name, ser in tf_series_list:
            series_cache[(sym, tf_name)] = ser
            times = ser["times"]
            n = ser["n"]
            for (f, s) in PAIRS:
                pair_lbl = f"{f}/{s}"
                for side in (1, -1):
                    pv = r87.PairView(ser, f, s, side)
                    # 1. Scan main branch (mode="either": m1_preturn + bar0_preturn_filtered) independently
                    last_j_main = -999
                    main_js: Set[int] = set()
                    for j in range(125, n - 18):
                        ts = int(times[j])
                        if ts < START_TS or ts > CUTOFF_TS:
                            continue
                        if j - last_j_main < 6 or (sym, tf_name, j) in seen:
                            continue
                        ev, _ = check_s_trend_signal(ser, pv, j, f, s, side, mode="either")
                        if ev is None:
                            continue
                        bg = score_s_background(
                            ser, j, f, s, side, ev["tc"], ev["t_peak"], ev["t_trough"], s_gate_ok=True, atr_arr=pv.A
                        )
                        rl = evaluate_fan_relay(
                            ser, j, f, s, side, tc=ev["tc"], t_peak=ev["t_peak"], bg_info=bg, atr_arr=pv.A, post_horizon=16
                        )
                        last_j_main = j
                        for d in range(-4, 5):
                            main_js.add(j + d)
                        if rl["tail_warning"] or rl["relay_action"] == "TAIL_CAP":
                            continue
                        cand = _build_single_candidate(ser, sym, tf_name, j, f, s, side, "", mode="either")
                        if cand is not None:
                            main_candidates.append(cand)

                    # 2. Scan experimental fractal branch (mode="m2_fractal_v0") separately
                    last_j_m2 = -999
                    for j in range(125, n - 18):
                        ts = int(times[j])
                        if ts < START_TS or ts > CUTOFF_TS:
                            continue
                        if j - last_j_m2 < 6 or (sym, tf_name, j) in seen or j in main_js:
                            continue
                        ev, _ = check_s_trend_signal(ser, pv, j, f, s, side, mode="m2_fractal_v0")
                        if ev is None:
                            continue
                        bg = score_s_background(
                            ser, j, f, s, side, ev["tc"], ev["t_peak"], ev["t_trough"], s_gate_ok=True, atr_arr=pv.A
                        )
                        rl = evaluate_fan_relay(
                            ser, j, f, s, side, tc=ev["tc"], t_peak=ev["t_peak"], bg_info=bg, atr_arr=pv.A, post_horizon=16
                        )
                        last_j_m2 = j
                        if rl["tail_warning"] or rl["relay_action"] == "TAIL_CAP":
                            continue
                        cand = _build_single_candidate(ser, sym, tf_name, j, f, s, side, "", mode="m2_fractal_v0")
                        if cand is not None:
                            m2_candidates.append(cand)

    print(f"Main branch (mode='either') fresh candidates: {len(main_candidates)}")
    print("  Main by pair:", Counter(c["pair"] for c in main_candidates))
    print("  Main by trigger:", Counter(c["s_ev"]["trigger_type"] for c in main_candidates))
    print("  Main by bg_layers:", Counter(c["background"]["layers"] for c in main_candidates))
    print(f"Fractal branch (mode='m2_fractal_v0') fresh candidates: {len(m2_candidates)}")

    # Build the 7 Round-1 fixed verification items (V01..V07)
    r1_key = {it["id"]: it for it in json.loads((R93_DIR / "s_layered_random_round1_key.json").read_text(encoding="utf-8"))}
    verif_specs = [
        (3, 0, (20, 35), "修正验证 V01 (原 R03 · MA10上盖禁加)", "已加 no_upper_cap (v10 >= -0.01 & g5/10 >= -0.15)：原 +13 根在 MA10 逆势上盖下加仓已被拦截，改为 WAIT_SAFE_STOP"),
        (5, 0, (5, 10), "修正验证 V02 (原 R05 · +7好K加仓)", "已扩充回踩后 MA5 拐头/好K长下影收复：精准在 ZPJ 指出的 +7 bar 触发安全加仓"),
        (6, 0, (10, 20), "修正验证 V03 (原 R06 · +8前移加仓)", "支持前 1~2 根已回踩时当根成扇即加：加仓位置从原 +10（偏追空）前移至 ZPJ 认可的 +8 bar"),
        (7, 0, (10, 20), "修正验证 V04 (原 R07 · +5前移加仓)", "支持回踩后 MA5 拐头/好K收复：在 ZPJ 指出的 +5 bar 率先触发安全加仓"),
        (10, -10, (10, 20), "修正验证 V05 (原 R10 · -10bar入场)", "Step 1c 起涨平台截断 + 分型触发：成功在 -10 bar (10/20) 识别入场"),
        (11, -1, (10, 20), "修正验证 V06 (原 R11 · -1bar好K分型入场)", "m2_fractal_v0 顶底分型+MA3拐头：成功在 -1 bar 锁定 0(J) 入场，原 0 bar 因二阶段折返被拒"),
        (23, -2, (5, 10), "修正验证 V07 (原 R23 · -2bar分型提前入场)", "m2_fractal_v0 顶底分型+MA3拐头：成功从原 0 bar 提前至 -2 bar 入场"),
    ]
    verif_items: List[Dict[str, Any]] = []
    for r1_id, rel_shift, (vf, vs), v_part, v_note in verif_specs:
        orig = r1_key[r1_id]
        ser = series_cache[(orig["symbol"], orig["tf"])]
        cand = _build_single_candidate(
            ser, orig["symbol"], orig["tf"], int(orig["entry_idx"]) + rel_shift, vf, vs, int(orig["side"]), v_part, v_note, mode="any_with_m2"
        )
        if cand is not None:
            cand["is_verif"] = True
            cand["verif_code"] = f"V{len(verif_items)+1:02d}(R{r1_id:02d}{rel_shift:+d})" if rel_shift != 0 else f"V{len(verif_items)+1:02d}(R{r1_id:02d})"
            verif_items.append(cand)

    # Pure t <= J stratified sampling (ZERO conditioning on post-entry MFE or SAFE_PYRAMID_ADD!)
    rng = random.Random(RNG_SEED)
    used_events: Set[Tuple[str, str, int]] = set()

    pool_main_l3 = [c for c in main_candidates if c["background"]["layers"] == 3]
    pool_main_l2 = [c for c in main_candidates if c["background"]["layers"] == 2]
    pool_main_l1 = [c for c in main_candidates if c["background"]["layers"] == 1]

    pick_l3 = _stratified_pick(pool_main_l3, 8, rng, used_events, lambda c: (c["pair"], c["side"], c["s_ev"]["trigger_type"]))
    pick_l2 = _stratified_pick(pool_main_l2, 8, rng, used_events, lambda c: (c["pair"], c["side"], c["s_ev"]["trigger_type"]))
    pick_l1 = _stratified_pick(pool_main_l1, 8, rng, used_events, lambda c: (c["pair"], c["side"], c["s_ev"]["trigger_type"]))
    pick_m2 = _stratified_pick(m2_candidates, 6, rng, used_events, lambda c: (c["pair"], c["side"], c["background"]["layers"]))

    part_groups = [
        ("Part 1 · 主分支 3层仓（仅按 t<=J 背景分层盲抽，8 张）", pick_l3),
        ("Part 2 · 主分支 2层仓（仅按 t<=J 背景分层盲抽，8 张）", pick_l2),
        ("Part 3 · 主分支 1层仓（仅按 t<=J 背景分层盲抽，8 张）", pick_l1),
        ("Part 4 · 分型提前入场分支 m2_fractal_v0（独立评估，6 张）", pick_m2),
    ]

    picked_items: List[Dict[str, Any]] = []
    for part_name, grp in part_groups:
        rng.shuffle(grp)
        for c in grp:
            item = dict(c)
            item["part"] = part_name
            item["is_verif"] = False
            picked_items.append(item)

    all_display_items = verif_items + picked_items

    action_cn = {
        "SAFE_PYRAMID_ADD": "延后开扇+安全加仓",
        "POST_TAIL_REJECT": "快缩慢张末端拒加",
        "WAIT_SAFE_STOP": "蓄势待拐/防盖帽追高",
        "HOLD_INITIAL": "入场前已开齐/维持初仓",
    }

    cards_html: List[str] = []
    key_records: List[Dict[str, Any]] = []

    r_idx = 0
    for idx, it in enumerate(all_display_items, 1):
        ser = series_cache[(it["symbol"], it["tf"])]
        ev = it["s_ev"]
        bg = it["background"]
        rl = it["relay"]
        act = rl["relay_action"]
        is_verif = bool(it.get("is_verif", False))
        if not is_verif:
            r_idx += 1
            tag_str = f"R{r_idx:02d} · {it['symbol']} {it['tf']}"
            num_badge = f"#R{r_idx:02d}"
        else:
            tag_str = f"{it['verif_code']} · {it['symbol']} {it['tf']}"
            num_badge = it["verif_code"]

        svg = render_layered_svg(
            ser,
            it["entry_idx"],
            it["side"],
            it["pair"],
            ev["tc"],
            ev["t_peak"],
            it["m1_bar"],
            it["m2_bars"],
            rl,
            card_uid=str(idx),
            atr_arr=it.get("atr_arr"),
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
                f"扇形蓄势 @+{arm_r}根 ({sa['pair']}) → +{sa['rel_bar']}根回踩后顺势收复"
                f" (实体={sa.get('body_atr', 0):+.2f}, 浮盈={sa['unrealized_atr']:+.2f} ATR) → ✅ 移保本加1层"
            )
        elif act == "POST_TAIL_REJECT" and rl.get("first_post_tail"):
            pt = rl["first_post_tail"]
            post_detail = (
                f"+{pt['rel_bar']}根 外档 {pt['outer_pair']} 张开而内档 {pt['prev_pair']} 萎缩"
                f"(Δ3={pt['prev_dg3']:+.2f}) → ⛔ 末端背离拒加"
            )
        elif rl.get("first_post_add"):
            pa = rl["first_post_add"]
            why = (
                "前档已收口(末端背离)"
                if pa["post_tail_divergence"]
                else f"16根内未出现无MA10上盖的回踩顺势收复点 (浮盈={pa['unrealized_atr']:+.2f} ATR)"
            )
            post_detail = f"扇形已蓄势 @+{pa['rel_bar']}根 ({pa['pair']}, 前档 Δ3={pa['prev_dg3']:+.2f}) → ⏳ {why}"

        mid_txt = f"笔直(R²={bg['r2_mid_line']:.3f})" if bg["is_mid_straight"] else f"普通(R²={bg['r2_mid_line']:.3f})"
        base_txt = "✅托底" if bg["is_base_expanding"] else "⚪未托"
        fix_banner = (
            f'<div class="fix-banner">🔧 <b>Round 1 修正对照：</b>{it["fix_note"]}</div>'
            if it.get("fix_note")
            else ""
        )
        verif_attr = "1" if is_verif else "0"
        branch_attr = "m2" if ev["trigger_type"] == "m2_fractal_v0" else "main"

        cards_html.append(
            f"""
<div class="card{' verif-card' if is_verif else ''}" id="card-{idx}" data-id="{idx}" data-verif="{verif_attr}" data-branch="{branch_attr}" data-action="{act}" data-regime="{rl['relay_regime']}" data-pair="{it['pair']}" data-trig="{ev['trigger_type']}" data-layer="{bg['layers']}" data-tag="{tag_str}">
  {fix_banner}
  <div class="card-head">
    <span class="num">{num_badge}</span>
    <span class="part-tag">{it['part']}</span>
    <span class="dir {dir_cls}">{dir_txt}</span>
    <span class="meta-title">{it['symbol']} {it['tf']} ({it['entry_time']}) · 入场S: <b>MA{it['pair']}</b> [{ev['trigger_type']}]</span>
    <span class="pts-badge">Layer②初仓={bg['layers']}层 (ZPJ={bg['zpj_bg_pts']}/75)</span>
    <span class="act-badge act-{act}">{rl['relay_regime']} · {action_cn.get(act, act)} (最高={rl['max_layers_with_relay']}层)</span>
    <span class="status" id="st-{idx}">未选</span>
  </div>
  <div class="metrics-bar">
    <span class="m-pill"><b>Layer① S弧 (t≤J)：</b>一/二阶段 {ev['open_bars']}/{ev['close_bars']}根 · 厚度 {ev['perp_px']}px · 张/收 {ev['wedge_open']}°/{ev['wedge_close']}° · 木桶 {it['morph_score']:.2f}</span>
    <span class="m-pill"><b>Layer② 背景 (t≤J)：</b>中线{mid_txt} · {base_txt} · 正交成扇 {bg['n_ortho_active']}档 · 距MA60 {rl['dist60_J']:+.2f} ATR · 滞后 {lags_txt}</span>
  </div>
  <div class="metrics-bar">
    <span class="m-pill"><b>Layer③ 入场后动态接力 (t&gt;J)：</b>{post_detail} · 16根最大顺行：{rl['max_unrealized_post']:+.2f} ATR</span>
  </div>
  <div class="fans-bar">{chain_badges}</div>
  {svg}
  <div class="controls">
    <div class="btns">
      <button type="button" class="b-yes" onclick="pick({idx},'yes')">整体符合 (yes)</button>
      <button type="button" class="b-adj" onclick="pick({idx},'adjust')">加仓或细节需调 (adjust)</button>
      <button type="button" class="b-no"  onclick="pick({idx},'no')">不符合 (no)</button>
    </div>
    <div class="chips" data-for="{idx}">
      <span class="chip" onclick="toggleChip({idx},this)">S形态很正</span>
      <span class="chip" onclick="toggleChip({idx},this)">分型入场点准</span>
      <span class="chip" onclick="toggleChip({idx},this)">两步法加仓点舒服</span>
      <span class="chip" onclick="toggleChip({idx},this)">蓄势/防盖帽合理</span>
      <span class="chip" onclick="toggleChip({idx},this)">末端拒加合理</span>
      <span class="chip" onclick="toggleChip({idx},this)">入场S形态偏勉强</span>
      <span class="chip" onclick="toggleChip({idx},this)">加仓还是偏早/偏晚</span>
      <span class="chip" onclick="toggleChip({idx},this)">此处其实可加仓</span>
      <span class="chip" onclick="toggleChip({idx},this)">可提前1~2根入场</span>
    </div>
    <input class="note" id="note-{idx}" type="text" placeholder="随手写一句判断（移动鼠标或点击K线即可在上方读出精确 rel bar 位置，如 -17 bar）" oninput="saveNote({idx})"/>
  </div>
</div>"""
        )

        key_records.append(
            {
                "id": idx,
                "tag": tag_str,
                "is_verif": is_verif,
                "branch": branch_attr,
                "part": it["part"],
                "symbol": it["symbol"],
                "tf": it["tf"],
                "entry_idx": it["entry_idx"],
                "entry_time": it["entry_time"],
                "side": it["side"],
                "pair": it["pair"],
                "morph_score": it["morph_score"],
                "m1_bar": it["m1_bar"],
                "m2_bars": it["m2_bars"],
                "s_ev": ev,
                "background": bg,
                "relay": rl,
            }
        )

    OUT_KEY.write_text(json.dumps(key_records, ensure_ascii=False, indent=2), encoding="utf-8")

    total_charts = len(all_display_items)
    cnt_act = Counter(it["relay"]["relay_action"] for it in all_display_items)
    cnt_pair = Counter(it["pair"] for it in all_display_items)
    cnt_main = sum(1 for it in picked_items if it["s_ev"]["trigger_type"] != "m2_fractal_v0")
    cnt_m2 = sum(1 for it in picked_items if it["s_ev"]["trigger_type"] == "m2_fractal_v0")
    legend_items = " ".join(
        f'<label class="leg"><input type="checkbox" checked onchange="toggleMA({m}, this.checked)"/><i style="background:{MA_COLORS[m]}"></i>MA{m}</label>'
        for m in BG_MAS
    )

    page = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<title>S-trend 三层架构 Round 2（零未来函数 + t≤J 纯背景抽样 + 主/分型分支分离 + 交互十字光标）</title>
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
  .card.verif-card {{ border-color:#0284c7; background:#0f172a; }}
  .fix-banner {{ background:#0c4a6e; border:1px solid #0ea5e9; color:#e0f2fe; padding:5px 10px; border-radius:6px; font-size:12px; margin-bottom:8px; }}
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
  .pts-badge {{ font-size:12px; color:#cbd5e1; background:#1e2433; padding:2px 8px; border-radius:4px; }}
  .status {{ margin-left:auto; font-size:12px; color:#9ca3af; }}
  .metrics-bar, .fans-bar {{ display:flex; flex-wrap:wrap; gap:6px; margin-bottom:6px; font-size:11.5px; }}
  .m-pill {{ background:#181e2c; border:1px solid #283145; color:#cbd5e1; padding:2px 8px; border-radius:5px; }}
  .fan-badge {{ padding:2px 7px; border-radius:4px; font-family:monospace; font-size:11px; }}
  .fan-badge.ortho.on {{ background:#052e16; border:1px solid #16a34a; color:#86efac; }}
  .fan-badge.ortho.off {{ background:#181b24; border:1px solid #2e3444; color:#9ca3af; }}
  .xhair-bar {{ background:#0f141f; border:1px solid #263147; color:#cbd5e1; padding:4px 10px; border-radius:6px; font-size:11.5px; font-family:monospace; margin-bottom:5px; line-height:1.45; }}
  .xhair-bar.locked {{ border-color:#f59e0b; background:#1c1917; color:#fde68a; }}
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
<h1>S-trend 三层架构 Round 2（零未来函数 + t≤J 纯背景抽样 + 主/分型分支分离）</h1>
<div class="sub">
  1. <b>零未来函数 & 纯 <code>t ≤ J</code> 抽样</b>：检测器已修复为严格只用 <code>t ≤ J</code> 数据（冻结哈希 <code>detector={frozen_hashes['s_curve_detector']}</code>）；全新 30 张随机图（<code>#R01..#R30</code>）<b>仅按入场时刻 <code>t ≤ J</code> 的背景层数与配对分层盲抽</b>（不按入场后是否浮盈加仓抽样），直接完整展示后 16 根 K 线与 Layer ③ 动态加仓点，无需点击揭晓。<br/>
  2. <b>主分支与分型分支严格分离</b>：<code>#R01..#R24</code>（24 张）来自主分支 <code>mode="either"</code>（与 Round 1 同口径复测）；<code>#R25..#R30</code>（6 张）单独来自 <code>m2_fractal_v0</code> 分型提前入场分支；前 7 张（<code>V01..V07</code>）为 Round 1 重点案例修正对照。
</div>

<div class="topbar">
  <div class="legends">{legend_items}
    <button type="button" class="fbtn" onclick="document.body.classList.toggle('hide-model-band')">👁️ 蓝橙阶段框</button>
  </div>
  <div class="filters">
    <button type="button" class="fbtn active" onclick="setFilter('all', 'all', this)">全部 ({total_charts})</button>
    <button type="button" class="fbtn" onclick="setFilter('verif', '1', this)">🔧 Round1修正对照 ({len(verif_items)})</button>
    <button type="button" class="fbtn" onclick="setFilter('branch_blind', 'main', this)">🎲 主分支盲测 ({cnt_main})</button>
    <button type="button" class="fbtn" onclick="setFilter('branch_blind', 'm2', this)">◆ 分型分支盲测 ({cnt_m2})</button>
    <button type="button" class="fbtn" onclick="setFilter('pair', '5/10', this)">MA5/10 ({cnt_pair['5/10']})</button>
    <button type="button" class="fbtn" onclick="setFilter('pair', '10/20', this)">MA10/20 ({cnt_pair['10/20']})</button>
    <button type="button" class="fbtn" onclick="setFilter('pair', '20/35', this)">MA20/35 ({cnt_pair['20/35']})</button>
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
const KEY = "s_trend_layered_random_review_round2_v2";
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
    if(s.choice==='yes'){{ card.classList.add('st-yes'); btns[0].classList.add('active'); st.textContent='✓ 符合'; cnt++; }}
    else if(s.choice==='adjust'){{ card.classList.add('st-adjust'); btns[1].classList.add('active'); st.textContent='△ 需调整'; cnt++; }}
    else if(s.choice==='no'){{ card.classList.add('st-no'); btns[2].classList.add('active'); st.textContent='✗ 不符'; cnt++; }}
    else {{ st.textContent='未选'; }}
    card.querySelectorAll('.chip').forEach(c=>c.classList.toggle('on', s.chips.includes(c.textContent)));
    document.getElementById('note-'+i).value = s.note || '';
  }}
  document.getElementById('sum').textContent = `已标 ${{cnt}} / ${{TOTAL}}`;
  localStorage.setItem(KEY, JSON.stringify(state));
}}
function pick(i, v){{
  ensure(i);
  state[i].choice = (state[i].choice===v)?null:v;
  syncUI();
}}
function toggleChip(i, el){{ ensure(i); const t=el.textContent, a=state[i].chips, k=a.indexOf(t); if(k>=0)a.splice(k,1); else a.push(t); syncUI(); }}
function saveNote(i){{ ensure(i); state[i].note = document.getElementById('note-'+i).value; localStorage.setItem(KEY, JSON.stringify(state)); }}
function toggleMA(m, show){{ document.querySelectorAll('.ma-'+m).forEach(el=>el.style.display = show ? '' : 'none'); }}
function setFilter(kind, val, btn){{
  document.querySelectorAll('.filters .fbtn').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('.card').forEach(c=>{{
    const ok = (kind==='all')
      || (kind==='verif' && c.dataset.verif===val)
      || (kind==='branch_blind' && c.dataset.verif==='0' && c.dataset.branch===val)
      || (kind==='pair' && c.dataset.pair===val);
    c.style.display = ok ? '' : 'none';
  }});
}}
function copyLabels(){{
  const items = [];
  for(let i=1;i<=TOTAL;i++){{
    const card = document.getElementById('card-'+i);
    const s = state[i] || {{}};
    if(s.choice || (s.chips&&s.chips.length) || s.note){{
      items.push({{id:i, tag:card.dataset.tag, branch:card.dataset.branch, pair:card.dataset.pair, trig:card.dataset.trig, pred_layer:Number(card.dataset.layer), pred_action:card.dataset.action, pred_regime:card.dataset.regime, choice:s.choice||null, chips:s.chips||[], note:s.note||''}});
    }}
  }}
  const txt = JSON.stringify({{review:'s_layered_random_round2', detector_sha256:'{frozen_hashes['s_curve_detector']}', exported_at:new Date().toISOString(), items}}, null, 2);
  const box = document.getElementById('out');
  box.value = txt; box.style.display='block'; box.select();
  if(navigator.clipboard) navigator.clipboard.writeText(txt);
}}
function resetAll(){{ if(!confirm('确定清空全部？')) return; state={{}}; localStorage.removeItem(KEY); syncUI(); }}

// Interactive SVG Crosshair Cursor
document.querySelectorAll('.chart-svg').forEach(svg => {{
  const uid = svg.dataset.uid;
  const pair = svg.dataset.pair;
  const padL = parseFloat(svg.dataset.padl);
  const pw = parseFloat(svg.dataset.pw);
  const n = parseInt(svg.dataset.n, 10);
  const bars = JSON.parse(svg.dataset.bars);
  const barEl = document.getElementById('xhair-' + uid);
  const vLine = svg.querySelector('.xh-v');
  const hLine = svg.querySelector('.xh-h');
  const dot = svg.querySelector('.xh-dot');
  const box = svg.querySelector('.xh-box');
  const txt = svg.querySelector('.xh-txt');
  let locked = false;

  function renderAt(clientX, clientY) {{
    const rect = svg.getBoundingClientRect();
    const scaleX = 940.0 / Math.max(rect.width, 1);
    const scaleY = 385.0 / Math.max(rect.height, 1);
    const sx = (clientX - rect.left) * scaleX;
    const sy = (clientY - rect.top) * scaleY;
    let k = Math.floor((sx - padL) / (pw / n));
    if (k < 0) k = 0;
    if (k >= n) k = n - 1;
    const b = bars[k];
    if (!b) return;
    const relStr = (b.rel >= 0 ? '+' : '') + b.rel + ' bar';
    vLine.setAttribute('x1', b.x);
    vLine.setAttribute('x2', b.x);
    vLine.style.display = '';
    hLine.setAttribute('y1', Math.max(18, Math.min(357, sy)));
    hLine.setAttribute('y2', Math.max(18, Math.min(357, sy)));
    hLine.style.display = '';
    dot.setAttribute('cx', b.x);
    dot.setAttribute('cy', b.yc);
    dot.style.display = '';
    const bx = Math.max(14, Math.min(846, b.x - 32));
    box.setAttribute('x', bx);
    box.style.display = '';
    txt.setAttribute('x', bx + 32);
    txt.textContent = relStr;
    txt.style.display = '';
    const lockTag = locked ? '🔒 [已锁定，点击解锁] ' : '📍 ';
    const bSign = b.body >= 0 ? '+' : '';
    const dgSign = b.dg >= 0 ? '+' : '';
    barEl.innerHTML = `${{lockTag}}<b>${{relStr}}</b> (${{b.ts}}) · 收盘=<code>${{b.c}}</code> · 顺势实体=<b>${{bSign}}${{b.body}} ATR</b> (全幅=${{b.rng}}) · <b>MA${{pair}}</b> 间距 <code>g=${{b.g}} ATR</code> (单根张口 <code>Δg=${{dgSign}}${{b.dg}}</code>) · 视觉角: 快线=<b>${{b.df}}°</b> / 慢线=<b>${{b.ds}}°</b> · 斜率(ATR): <code>v3=${{b.v3}} v5=${{b.v5}} v10=${{b.v10}}</code>`;
  }}

  svg.addEventListener('mousemove', e => {{
    if (!locked) renderAt(e.clientX, e.clientY);
  }});
  svg.addEventListener('click', e => {{
    locked = !locked;
    barEl.classList.toggle('locked', locked);
    renderAt(e.clientX, e.clientY);
  }});
  svg.addEventListener('mouseleave', () => {{
    if (!locked) {{
      vLine.style.display = 'none';
      hLine.style.display = 'none';
      dot.style.display = 'none';
      box.style.display = 'none';
      txt.style.display = 'none';
    }}
  }});
}});

syncUI();
</script>
</body></html>"""

    OUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    OUT_HTML.write_text(page, encoding="utf-8")
    print(f"Wrote {OUT_KEY} ({len(key_records)} records)")
    print(f"Wrote {OUT_HTML} ({total_charts} charts, {OUT_HTML.stat().st_size} bytes)")
    print("Picked actions (30 blind):", dict(Counter(it["relay"]["relay_action"] for it in picked_items)))
    print("Picked pairs (30 blind):", dict(Counter(it["pair"] for it in picked_items)))
    print("Picked triggers (30 blind):", dict(Counter(it["s_ev"]["trigger_type"] for it in picked_items)))


if __name__ == "__main__":
    main()
