#!/usr/bin/env python3
"""
Run 90: S趋势统一两阶段近3月100图看盘
- 数据范围：最近 3 个月 (2026-08-11T00:00:00+08:00 ~ 2026-11-11T15:00:00+08:00)
- 品种：UNIVERSE_INSTRUMENTS 全部
- 周期：5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d（天勤原生切法）
- 识别模型：单图三档齿轮 (G1: 5/10, G2: 10/20, G3: 20/35) 触发点 J 满足 Run 89 统一两阶段鼓包结构 L4：
  1. 交叉 tc 之后、J 之前达到间距峰值 t_peak (g_peak > g_tc > 0)，且慢线在 t_peak 顺势 (v_s(t_peak) > 0)；
  2. 收口段 (t_peak < j <= J) 存在间距收缩 (Δg = v_f - v_s < 0)，涵盖：
     - 快线只减缓 (0 < v_f < v_s，即 decel_only=True)
     - 快线回头 (v_f <= 0，即 decel_only=False)
  3. 整个 (t_peak, J] 期间快慢线未重交 (g > 0)，且收口段慢线每根顺势 (min_{t_peak+1..J} v_s > 0)。
- 抽样设计（共 100 张，排除已在 Round 1/2/3 出现过的图，且强制纳入橡胶 10m 2026-11-11 10:40 基准参照单）：
  - 分成 4 个象限，让肉眼同时检验「只减缓 vs 回头」与「Run 89 高分严选鼓包 vs 普通 L4 边缘鼓包」：
    - Q1 (35 张): 高分严选 + 快线回头 (g_peak >= 0.80 ATR, keep_ratio in [0.15, 0.75], open_bars >= 3, decel_only=False)
    - Q2 (35 张): 高分严选 + 快线只减缓 (g_peak >= 0.80 ATR, keep_ratio in [0.15, 0.75], open_bars >= 3, decel_only=True；含橡胶 10m 2026-11-11 10:40)
    - Q3 (15 张): 普通 L4 边缘 + 快线回头 (满足 L4 但不满足高分严选，decel_only=False)
    - Q4 (15 张): 普通 L4 边缘 + 快线只减缓 (满足 L4 但不满足高分严选，decel_only=True)
  - 同一品种最多 9 张，覆盖 5m~1d 及 5/10、10/20、20/35，打乱顺序编号 #1 ~ #100。
  - 图表只画到入场 K（J），不画未来 K、不标品种/时间/盈亏、不向用户透露属于哪个象限（底牌保存在 round4_key.json）。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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

R89_PATH = ROOT / "e08_backtest" / "runs" / "2026-11-12_89_S趋势统一两阶段鼓包结构核对_antigravity" / "run.py"
spec89 = importlib.util.spec_from_file_location("r89", R89_PATH)
r89 = importlib.util.module_from_spec(spec89)
spec89.loader.exec_module(r89)

DATA_CUTOFF = "2026-11-11T15:00:00+08:00"
CUTOFF_TS = int(dt.datetime(2026, 11, 11, 15, 0, 0, tzinfo=dt.timezone.utc).timestamp())
START_TS = int(dt.datetime(2026, 8, 11, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
RNG_SEED = 2026111290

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
TFS = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
LOOKBACK = 72


def fmt_ts(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def previously_shown_keys() -> set:
    used = set()
    for p in [
        ROOT / "e08_backtest/runs/2026-11-11_83_s_trend_eye_round1_claude/round1_key.json",
        ROOT / "e08_backtest/runs/2026-11-11_84_s_trend_eye_round2_claude/round2_key.json",
        ROOT / "e08_backtest/runs/2026-11-11_85_s_trend_eye_round3_claude/round3_key.json",
    ]:
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            items = data.get("items", []) if isinstance(data, dict) else data
            for r in items:
                sym = r.get("symbol", "")
                if not sym.startswith("KQ.i@") and sym:
                    sym = f"KQ.i@{sym}"
                idx_val = r.get("entry_idx", r.get("idx", -1))
                used.add((sym, r.get("tf", ""), int(idx_val)))
    return used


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

    # Model-detected Stage 1 (opening) and Stage 2 (closing) subtle background bands (toggleable via CSS class)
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
        o, h, l, c = float(opens[k]), float(highs[k]), float(lows[k]), float(closes[k])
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
            w = 2.4 if is_pair else (1.5 if m in (5, 10, 20) else 1.15)
            op = 1.0 if is_pair else 0.72
            out.append(
                f'<polyline class="ma-line ma-{m}" data-m="{m}" fill="none" stroke="{MA_COLORS[m]}" '
                f'stroke-width="{w}" stroke-opacity="{op}" points="{" ".join(pts)}"/>'
            )

    ey = y_of(float(lows[entry_idx])) + 12 if direction == 1 else y_of(float(highs[entry_idx])) - 12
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
    used_keys = previously_shown_keys()
    candidates: List[Dict[str, Any]] = []
    ru_anchor: Optional[Dict[str, Any]] = None
    series_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for u_item in core.UNIVERSE_INSTRUMENTS:
        root = u_item[0] if isinstance(u_item, (tuple, list)) else str(u_item).replace("KQ.i@", "")
        sym = f"KQ.i@{root}" if root != "SSE.000852" else "SSE.000852"
        cid = f"tianqin:{sym}"
        tick_sz = float(u_item[2]) if isinstance(u_item, (tuple, list)) and len(u_item) >= 3 else float(core.get_symbol_tick(root) or 1.0)
        for tf in TFS:
            ser = r87.load_series(cid, tf, set(MAS) | {168, 300})
            if ser is None:
                continue
            prep = ser["prep"]
            r76.core.ensure_long_mas(prep, (120, 168, 300))
            bars = prep["_bars"]
            sigs = r76.scan_gear_signals_on_series(prep, bars, tick_size=tick_sz)
            pv_map = {}

            for s in sigs:
                j = int(s["idx"])
                ts = int(ser["times"][j])
                if ts < START_TS or ts > CUTOFF_TS:
                    continue
                if (sym, tf, j) in used_keys:
                    continue
                g = int(s["gear"])
                pf, ps = (5, 10) if g == 1 else ((10, 20) if g == 2 else (20, 35))
                pair_lbl = f"{pf}/{ps}"
                gname = "G1_Sync" if g == 1 else ("G2_Mid" if g == 2 else "G3_Deep")
                side = int(s["side"])
                if (pf, ps, side) not in pv_map:
                    pv_map[(pf, ps, side)] = r87.PairView(ser, pf, ps, side)
                ev = r89.eval_unified_two_stage(pv_map[(pf, ps, side)], j)
                if ev is None or not ev["L4_vs_all_pos"]:
                    continue

                strict_pass = (
                    (ev["g_peak_atr"] >= 0.80)
                    and (0.15 <= ev["keep_ratio"] <= 0.75)
                    and (ev["open_bars"] >= 3)
                )
                item = {
                    "symbol": sym,
                    "tf": tf,
                    "entry_idx": j,
                    "entry_time": fmt_ts(ts),
                    "direction": side,
                    "gear": gname,
                    "pair": pair_lbl,
                    "pf": pf,
                    "ps": ps,
                    "tc": int(ev["tc"]),
                    "t_peak": int(ev["t_peak"]),
                    "open_bars": int(ev["open_bars"]),
                    "close_bars": int(ev["close_bars"]),
                    "g_peak_atr": round(float(ev["g_peak_atr"]), 4),
                    "g_J_atr": round(float(ev["g_J_atr"]), 4),
                    "keep_ratio": round(float(ev["keep_ratio"]), 4),
                    "vs_accel": bool(ev["L4_vs_accel"]),
                    "decel_only": bool(ev["L2_decel_only"]),
                    "strict_pass": bool(strict_pass),
                }
                if (
                    sym == "KQ.i@SHFE.ru"
                    and tf == "10m"
                    and item["entry_time"].startswith("2026-11-11 10:40")
                ):
                    ru_anchor = item
                    series_cache[(sym, tf)] = ser
                else:
                    candidates.append(item)

    print(f"Total L4 candidates (excluding Rounds 1-3 & anchor): {len(candidates)}")
    print(f"Anchor found: {ru_anchor is not None}")

    q1 = [c for c in candidates if c["strict_pass"] and not c["decel_only"]]
    q2 = [c for c in candidates if c["strict_pass"] and c["decel_only"]]
    q3 = [c for c in candidates if (not c["strict_pass"]) and not c["decel_only"]]
    q4 = [c for c in candidates if (not c["strict_pass"]) and c["decel_only"]]
    print(
        f"Quadrant pool sizes: Q1(strict+turn)={len(q1)}, Q2(strict+decel)={len(q2)}, "
        f"Q3(loose+turn)={len(q3)}, Q4(loose+decel)={len(q4)}"
    )

    rng = random.Random(RNG_SEED)
    for pool in (q1, q2, q3, q4):
        rng.shuffle(pool)

    sym_cap = 9
    sym_cnt: Counter = Counter()
    picked: List[Dict[str, Any]] = []

    if ru_anchor is not None:
        ru_anchor["quadrant"] = "Q2_strict_decel_anchor"
        picked.append(ru_anchor)
        sym_cnt[ru_anchor["symbol"]] += 1

    def take_from_pool(pool: List[Dict[str, Any]], quota: int, qlabel: str) -> None:
        by_pair_tf: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for c in pool:
            by_pair_tf.setdefault((c["pair"], c["tf"]), []).append(c)
        buckets = list(by_pair_tf.values())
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
                    cand["quadrant"] = qlabel
                    picked.append(cand)
                    sym_cnt[cand["symbol"]] += 1
                    taken += 1
                    progress = True
                    break
                if taken >= quota:
                    break

    take_from_pool(q1, 35, "Q1_strict_turn")
    take_from_pool(q2, 35 - (1 if ru_anchor is not None else 0), "Q2_strict_decel")
    take_from_pool(q3, 15, "Q3_loose_turn")
    take_from_pool(q4, 15, "Q4_loose_decel")

    assert len(picked) == 100, f"Expected 100 picked, got {len(picked)}"
    rng.shuffle(picked)

    for c in picked:
        key = (c["symbol"], c["tf"])
        if key not in series_cache:
            series_cache[key] = r87.load_series(f"tianqin:{c['symbol']}", c["tf"], set(MAS) | {168, 300})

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
    <span class="pair-hint" title="模型识别的均线对（已加粗显示）">识别档位：MA{c['pair'].replace('/', ' / MA')}</span>
    <span class="status" id="st-{idx}">未选</span>
  </div>
  {svg}
  <div class="controls">
    <div class="btns">
      <button type="button" class="b-yes" onclick="pick({idx},'yes')">符合 S-trend</button>
      <button type="button" class="b-no"  onclick="pick({idx},'no')">不符合</button>
      <button type="button" class="b-unk" onclick="pick({idx},'unk')">不确定</button>
    </div>
    <div class="chips" data-for="{idx}">
      <span class="chip" onclick="toggleChip({idx},this)">鼓包明显</span>
      <span class="chip" onclick="toggleChip({idx},this)">减缓延续很顺</span>
      <span class="chip" onclick="toggleChip({idx},this)">慢线很稳</span>
      <span class="chip" onclick="toggleChip({idx},this)">没有鼓包</span>
      <span class="chip" onclick="toggleChip({idx},this)">鼓包太小</span>
      <span class="chip" onclick="toggleChip({idx},this)">回调太深/交叉了</span>
      <span class="chip" onclick="toggleChip({idx},this)">太乱/缠绕</span>
      <span class="chip" onclick="toggleChip({idx},this)">慢线不顺/走平</span>
      <span class="chip" onclick="toggleChip({idx},this)">已经走太远</span>
      <span class="chip" onclick="toggleChip({idx},this)">K线太猛/太长</span>
    </div>
    <div class="bulge-row">
      <span class="blbl">鼓包在哪对均线：</span>
      <span class="pchip" data-p="3/5"   onclick="pickPair({idx},this)">MA3/5</span>
      <span class="pchip" data-p="5/10"  onclick="pickPair({idx},this)">MA5/10</span>
      <span class="pchip" data-p="10/20" onclick="pickPair({idx},this)">MA10/20</span>
      <span class="pchip" data-p="20/35" onclick="pickPair({idx},this)">MA20/35</span>
      <span class="pchip" data-p="35/60" onclick="pickPair({idx},this)">MA35/60</span>
      <span class="blbl" style="margin-left:10px">在图上拖鼠标标范围：</span>
      <span class="range-txt" id="rg-{idx}">未标（蓝框=模型拉开段，橙框=模型收口段）</span>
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

    (OUT_DIR / "round4_key.json").write_text(
        json.dumps(key_out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    legend_items = " ".join(
        f'<span class="leg"><i style="background:{MA_COLORS[m]}"></i>MA{m}</span>'
        for m in MAS
    )

    page = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<title>S-trend 眼光检验 · 第 4 轮（统一两阶段模型 · 近3个月100张）</title>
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
<h1>S-trend 眼光检验 · 第 4 轮（统一两阶段模型 Δg&gt;0 → Δg&lt;0 · 近3个月 100 张）</h1>
<div class="sub">
  全部取自最近 3 个月（2026-08-11 ~ 2026-11-11）单图齿轮触发点中满足「阶段1拉开 (Δg&gt;0, 慢线顺势) → 阶段2收口 (Δg&lt;0, 含快线回头与快线只减缓两类, 慢线全程顺势且不重交)」的形态。<br/>
  每张图只画到入场 K（黄色虚线 0），不画之后走势，也不写品种和日期。模型识别的那对均线已加粗，背景里<b>淡蓝框 = 阶段1拉开段 [交叉, 峰值]</b>、<b>淡橙框 = 阶段2收口段 [峰值, 入场]</b>（点顶部按钮可随时隐藏/显示背景框）。<br/>
  您可以随时标一部分保存，结果自动存在浏览器本地；标完点右上角「复制全部标注」贴给我，或点「下载成文件」。
</div>
<div class="topbar">
  <div class="legends">
    {legend_items}
    <span style="color:#eab308">┊ 入场K (0)</span>
    <span class="band-hint" onclick="toggleModelBand()">切换显示：模型两阶段背景框</span>
  </div>
  <div class="summary" id="sum">已标 0 / 100（符合 0 · 不符合 0 · 不确定 0）</div>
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
const KEY = 's_trend_eye_round4_v1';
const TOTAL = 100;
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
  if(!rg){{ band.setAttribute('visibility','hidden'); txt.textContent='未标（蓝框=模型拉开段，橙框=模型收口段）'; return; }}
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
  const out = {{round:4, total:TOTAL, exported_at:new Date().toISOString(), items:[]}};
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
  a.download = 'round4_labels.json';
  a.click();
}}
function resetAll(){{
  if(confirm('确定清空这一轮的所有标注？')){{ state={{}}; localStorage.removeItem(KEY); syncUI(); }}
}}
syncUI();
</script>
</body></html>"""

    (OUT_DIR / "round4.html").write_text(page, encoding="utf-8")
    print(f"Wrote {OUT_DIR / 'round4.html'} and {OUT_DIR / 'round4_key.json'}")
    print("Pair distribution in 100 charts:", Counter(c["pair"] for c in picked))
    print("TF distribution in 100 charts:", Counter(c["tf"] for c in picked))
    print("Quadrant distribution in 100 charts:", Counter(c["quadrant"] for c in picked))


if __name__ == "__main__":
    main()
