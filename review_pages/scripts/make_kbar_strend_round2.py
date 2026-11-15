#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate Round 2 K-Bar + S-trend visual review HTML (`review_pages/2026-11-15_antigravity_kbar_strend_round2.html`)
and key JSON (`e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity/kbar_strend_round2_key.json`).

Structure (26 cards total, strictly truncated at decision bar `0 (e)`, zero future bars, zero PnL):
- Part 0 (6 fixed verification cards from Round 1):
  * #01..#04: K02 (-1 bar), K05 (-7 bar), K11 (-4 bar), K16 (-1 bar) — showing that `v2.1` rejects the late `0 bar`
    and triggers on the exact earlier bar pointed out by ZPJ!
  * #05..#06: K14 and K18 — showing that `v2.1` now intercepts them (`c_below_ma5_or_ma10`).
- Part 1 (6 fresh random cards): Single-Bar Strong Body passing `ROUND2_SINGLE_KWARGS` (`sub_type == "strong_body"`)
  at S-trend Stage-2 waist (`o_mf <= 0.85 ATR`).
- Part 2 (6 fresh random cards): Single-Bar Refined Probe passing `ROUND2_SINGLE_KWARGS` (`sub_type == "hammer_probe"`,
  `0.38 <= t_body < 0.60, t_R1 >= 0.25, rng_ratio >= 0.85, slope3_1 > 0, close_ext_3 == 1, C > MA5`) at Stage-2 waist.
- Part 3A (4 fresh random cards: 2 with fractal, 2 without fractal): Multi-Bar Exclusive (`Multi_Only = H23_v21 & ~H22_v21`)
  passing `ROUND2_MULTI_KWARGS` at Stage-2 waist.
- Part 3B (4 fresh random cards: 2 with fractal, 2 without fractal): Multi-Bar Shared (`Both = H23_v21 & H22_v21`)
  passing `ROUND2_MULTI_KWARGS` at Stage-2 waist.
"""
from __future__ import annotations

import copy
import hashlib
import html
import json
import random
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
R93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
R99_DIR = ROOT / "e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity"
OUT_HTML = ROOT / "review_pages/2026-11-15_antigravity_kbar_strend_round2.html"
OUT_KEY = R99_DIR / "kbar_strend_round2_key.json"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(R93_DIR))
sys.path.insert(0, str(R99_DIR))
sys.path.insert(0, str(ROOT / "review_pages/scripts"))

from make_kbar_strend_round1 import (
    CHIP_GROUPS,
    _load_series_for_item,
    _stratified_pick,
    fmt_ts,
    render_truncated_kbar_svg,
)
from s_kbar_recognizers_v2 import (
    ROUND2_MULTI_KWARGS,
    ROUND2_SINGLE_KWARGS,
    mirror_series,
    prepare_kbar_series,
    recognize_multi_entry_k,
    recognize_single_entry_k,
)

RNG_SEED = 2026111502


def _freeze_round2_snapshot() -> Dict[str, str]:
    src = R99_DIR / "s_kbar_recognizers_v2.py"
    dst = R99_DIR / "s_kbar_recognizers_v2_round2_frozen.py"
    shutil.copy2(src, dst)
    return {
        "s_kbar_recognizers_v2_round2_frozen.py": hashlib.sha256(dst.read_bytes()).hexdigest()[:12],
        "s_kbar_recognizers_v2_round1_frozen.py": hashlib.sha256((R99_DIR / "s_kbar_recognizers_v2_round1_frozen.py").read_bytes()).hexdigest()[:12],
        "s_curve_detector_v2_frozen.py": hashlib.sha256((R93_DIR / "s_curve_detector_v2_frozen.py").read_bytes()).hexdigest()[:12],
        "s_background_scorer_v2_frozen.py": hashlib.sha256((R93_DIR / "s_background_scorer_v2_frozen.py").read_bytes()).hexdigest()[:12],
    }


def _get_kbar_ser(item: Dict[str, Any], ui_cache: Dict, kbar_cache: Dict) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    key = (item["symbol"], item["tf"])
    ser_ui = _load_series_for_item(item, ui_cache)
    if key not in kbar_cache:
        bars = ser_ui["prep"]["_bars"]
        o, h, l, cl = (np.array([float(b[k]) for b in bars]) for k in ("open", "high", "low", "close"))
        kbar_cache[key] = prepare_kbar_series(o, h, l, cl)
    return ser_ui, kbar_cache[key]


def main() -> None:
    frozen_hashes = _freeze_round2_snapshot()
    pools_r1 = json.loads((R99_DIR / "strend_kbar_candidate_pools.json").read_text(encoding="utf-8"))
    key_r1 = json.loads((R99_DIR / "kbar_strend_round1_key.json").read_text(encoding="utf-8"))

    ui_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}
    kbar_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}

    used_events: Set[Tuple[str, str, int]] = set()
    for c in key_r1["cards"]:
        used_events.add((c["symbol"], c["tf"], int(c["decision_idx"])))

    # 0. Part 0: 6 Fixed Verification Cards from Round 1
    p0_cards: List[Dict[str, Any]] = []
    shift_specs = [
        (2, -1, "Round1 #K02 前移至 -1 bar（原 0 bar 触发追多拦截，-1 bar 强阳通过 v2.1）"),
        (5, -7, "Round1 #K05 前移至 -7 bar（原 0 bar 连3阳远离MA10被拒，-7 bar 起爆通过 v2.1）"),
        (11, -4, "Round1 #K11 前移至 -4 bar（原 0 bar 小实体远离MA10被拒，-4 bar 强阴通过 v2.1）"),
        (16, -1, "Round1 #K16 前移至 -1 bar（原 0 bar 追高被拒，-1 bar 光头强阳通过 v2.1）"),
    ]
    for r1_id, rel_shift, desc in shift_specs:
        base_c = copy.deepcopy(key_r1["cards"][r1_id - 1])
        ser_ui, ser_kb = _get_kbar_ser(base_c, ui_cache, kbar_cache)
        e_new = int(base_c["decision_idx"]) + rel_shift
        d = int(base_c["side"])
        r1_new = recognize_single_entry_k(ser_kb, e_new, d, **ROUND2_SINGLE_KWARGS)
        r2_new = recognize_multi_entry_k(ser_kb, e_new, d, box_len=4, **ROUND2_MULTI_KWARGS)
        base_c["decision_idx"] = e_new
        base_c["entry_idx"] = e_new
        base_c["t_trough"] = e_new
        base_c["decision_time"] = fmt_ts(int(ser_ui["times"][e_new]))
        base_c["kbar_features"] = r1_new["features"] if r1_id <= 12 else r2_new["features"]
        base_c["part_id"] = "part0_round1_verify"
        base_c["part_badge"] = f"Part 0 · 复核 {desc}"
        base_c["v21_verify_note"] = desc
        p0_cards.append(base_c)

    for r1_id, desc in [
        (14, "Round1 #K14 原位拦截验证（v2.1 因未站上 MA10 `c_below_ma5_or_ma10` 自动拒掉）"),
        (18, "Round1 #K18 原位拦截验证（v2.1 因未站上 MA5/MA10 `c_below_ma5_or_ma10` 自动拒掉）"),
    ]:
        base_c = copy.deepcopy(key_r1["cards"][r1_id - 1])
        ser_ui, ser_kb = _get_kbar_ser(base_c, ui_cache, kbar_cache)
        e0 = int(base_c["decision_idx"])
        d = int(base_c["side"])
        r2_0 = recognize_multi_entry_k(ser_kb, e0, d, box_len=4, **ROUND2_MULTI_KWARGS)
        base_c["kbar_features"] = r2_0["features"]
        base_c["part_id"] = "part0_round1_verify"
        base_c["part_badge"] = f"Part 0 · 拦截 {desc}"
        base_c["v21_verify_note"] = f"{desc}（原因码：{r2_0['reason']}）"
        p0_cards.append(base_c)

    # Filter candidate pools using v2.1 (`ROUND2_SINGLE_KWARGS` / `ROUND2_MULTI_KWARGS`) + Stage-2 waist `o_mf <= 0.85`
    pool_v21_strong: List[Dict[str, Any]] = []
    pool_v21_probe: List[Dict[str, Any]] = []
    pool_v21_multi_only: List[Dict[str, Any]] = []
    pool_v21_multi_both: List[Dict[str, Any]] = []

    seen_single: Set[Tuple[str, str, int, int, str]] = set()
    for src_key in ("single_strong", "single_probe", "multi_both"):
        for item in pools_r1[src_key]:
            uk = (item["symbol"], item["tf"], int(item["decision_idx"]), int(item["side"]), item["pair"])
            if uk in seen_single:
                continue
            seen_single.add(uk)
            _, ser_kb = _get_kbar_ser(item, ui_cache, kbar_cache)
            e = int(item["decision_idx"])
            d = int(item["side"])
            pf = int(item["pf"])
            O, _, _, _, atr, M = mirror_series(ser_kb, d)
            A = float(atr[e - 1])
            o_mf = float((O[e] - M[pf][e]) / A)
            if o_mf > 0.85:
                continue
            res = recognize_single_entry_k(ser_kb, e, d, **ROUND2_SINGLE_KWARGS)
            if res["passed"]:
                it_copy = copy.deepcopy(item)
                it_copy["kbar_features"] = res["features"]
                it_copy["sub_type"] = res["sub_type"]
                if res["sub_type"] == "strong_body":
                    pool_v21_strong.append(it_copy)
                elif res["sub_type"] == "hammer_probe":
                    pool_v21_probe.append(it_copy)

    seen_multi: Set[Tuple[str, str, int, int, str]] = set()
    for src_key in ("multi_only", "multi_both", "single_strong"):
        for item in pools_r1[src_key]:
            uk = (item["symbol"], item["tf"], int(item["decision_idx"]), int(item["side"]), item["pair"])
            if uk in seen_multi:
                continue
            seen_multi.add(uk)
            _, ser_kb = _get_kbar_ser(item, ui_cache, kbar_cache)
            e = int(item["decision_idx"])
            d = int(item["side"])
            pf = int(item["pf"])
            O, _, _, _, atr, M = mirror_series(ser_kb, d)
            A = float(atr[e - 1])
            o_mf = float((O[e] - M[pf][e]) / A)
            if o_mf > 0.85:
                continue
            res_m = recognize_multi_entry_k(ser_kb, e, d, box_len=4, **ROUND2_MULTI_KWARGS)
            if res_m["passed"]:
                it_copy = copy.deepcopy(item)
                it_copy["kbar_features"] = res_m["features"]
                it_copy["inside_fractal_any"] = bool(res_m["features"]["inside_fractal_any"] >= 1.0)
                if res_m["exclusive_multi"]:
                    pool_v21_multi_only.append(it_copy)
                else:
                    pool_v21_multi_both.append(it_copy)

    rng = random.Random(RNG_SEED)

    # Part 1: Single-Bar Strong Body v2.1 (6 cards)
    p1_cards = _stratified_pick(
        pool_v21_strong,
        6,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"]),
    )
    for c in p1_cards:
        c["part_id"] = "part1_single_strong_v21"
        c["part_badge"] = "Part 1 · 单根强实体 v2.1 (破3根极值 & C>MA5 & 防追高)"

    # Part 2: Single-Bar Refined Probe v2.1 (6 cards)
    p2_cards = _stratified_pick(
        pool_v21_probe,
        6,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"]),
    )
    for c in p2_cards:
        c["part_id"] = "part2_single_probe_v21"
        c["part_badge"] = "Part 2 · 单根精炼探针 v2.1 (0.38≤body<0.60, R1≥0.25, 振幅比≥0.85, sl3>0)"

    # Part 3A: Multi-Bar Exclusive `Multi_Only` v2.1 (4 cards: 2 with fractal, 2 without fractal)
    p3a_frac = _stratified_pick(
        [x for x in pool_v21_multi_only if x["inside_fractal_any"]],
        2,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"]),
    )
    p3a_nofrac = _stratified_pick(
        [x for x in pool_v21_multi_only if not x["inside_fractal_any"]],
        2,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"]),
    )
    p3a_cards = p3a_frac + p3a_nofrac
    for c in p3a_cards:
        c["part_id"] = "part3a_multi_only_v21"
        f_tag = "有框内分型" if c["inside_fractal_any"] else "无框内分型"
        c["part_badge"] = f"Part 3A · 独有多根 Multi_Only v2.1 ({f_tag})"

    # Part 3B: Multi-Bar Shared `Both` v2.1 (4 cards: 2 with fractal, 2 without fractal)
    p3b_frac = _stratified_pick(
        [x for x in pool_v21_multi_both if x["inside_fractal_any"]],
        2,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"]),
    )
    p3b_nofrac = _stratified_pick(
        [x for x in pool_v21_multi_both if not x["inside_fractal_any"]],
        2,
        rng,
        used_events,
        lambda x: (x["bg_layers"], x["pair"], x["side"]),
    )
    p3b_cards = p3b_frac + p3b_nofrac
    for c in p3b_cards:
        c["part_id"] = "part3b_multi_both_v21"
        f_tag = "有框内分型" if c["inside_fractal_any"] else "无框内分型"
        c["part_badge"] = f"Part 3B · 多根+单根重叠 Both v2.1 ({f_tag})"

    all_cards = p0_cards + p1_cards + p2_cards + p3a_cards + p3b_cards
    for idx, c in enumerate(all_cards, start=1):
        c["card_id"] = idx
        c["tag"] = f"R2_K{idx:02d} · {c['symbol']} {c['tf']}"

    pool_v21_counts = {
        "pool_v21_single_strong_waist": len(pool_v21_strong),
        "pool_v21_single_probe_waist": len(pool_v21_probe),
        "pool_v21_multi_only_waist": len(pool_v21_multi_only),
        "pool_v21_multi_only_with_fractal": sum(1 for x in pool_v21_multi_only if x["inside_fractal_any"]),
        "pool_v21_multi_only_without_fractal": sum(1 for x in pool_v21_multi_only if not x["inside_fractal_any"]),
        "pool_v21_multi_both_waist": len(pool_v21_multi_both),
        "pool_v21_multi_both_with_fractal": sum(1 for x in pool_v21_multi_both if x["inside_fractal_any"]),
        "pool_v21_multi_both_without_fractal": sum(1 for x in pool_v21_multi_both if not x["inside_fractal_any"]),
    }

    key_payload = {
        "review": "kbar_strend_round2",
        "rng_seed": RNG_SEED,
        "code_hashes": frozen_hashes,
        "candidate_counts_by_layer": pool_v21_counts,
        "total_cards": len(all_cards),
        "cards": all_cards,
    }
    OUT_KEY.write_text(json.dumps(key_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def render_card_html(c: Dict[str, Any]) -> str:
        cid = int(c["card_id"])
        ser = _load_series_for_item(c, ui_cache)
        svg_str = render_truncated_kbar_svg(ser, c, str(cid))
        dir_lbl = "做多 LONG" if int(c["side"]) == 1 else "做空 SHORT"
        dir_cls = "long" if int(c["side"]) == 1 else "short"
        kf = c["kbar_features"]

        if c["part_id"] == "part0_round1_verify":
            feat_line = (
                f"<b>{html.escape(c['v21_verify_note'])}</b> · "
                f"<code>t_body={kf['t_body']:.2f} ATR</code> · "
                f"<code>R1={kf['t_R1']:.2f}</code> · "
                f"<code>R4={kf['t_R4']:.3f}</code> · "
                f"<code>c_m5={kf['c_m5']:+.2f}</code> · "
                f"<code>c_m10={kf['c_m10']:+.2f}</code>"
            )
        elif c["part_id"] in ("part1_single_strong_v21", "part2_single_probe_v21"):
            feat_line = (
                f"<code>t_body={kf['t_body']:.2f} ATR</code> · "
                f"<code>开盘影线 R1={kf['t_R1']:.2f}</code> · "
                f"<code>收盘影线 R4={kf['t_R4']:.3f}</code> · "
                f"<code>振幅比 rng_ratio={kf['rng_ratio']:.2f}x</code> · "
                f"<code>c_m5={kf['c_m5']:+.2f}</code> · "
                f"<code>slope20={kf['slope20']:.3f}</code>"
            )
        else:
            f_str = "✅框内有3根分型" if c.get("inside_fractal_any") else "⚪框内无分型(顺势K组)"
            ov_str = "独有多根 (Multi_Only)" if c["part_id"] == "part3a_multi_only_v21" else "同时单根 (Both)"
            feat_line = (
                f"<b>{ov_str}</b> · <b>{f_str}</b> · "
                f"<code>末根body={kf['t_body']:.2f} ATR</code> · "
                f"<code>框净实体 b_body={kf['b_body']:+.2f}</code> · "
                f"<code>up_run={int(kf['up_run'])}</code> · "
                f"<code>c_m5={kf['c_m5']:+.2f}</code> · "
                f"<code>c_m10={kf['c_m10']:+.2f}</code>"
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
            <input type="text" class="note-inp" id="note-{cid}" placeholder="补充备注..." oninput="saveState()"/>
          </div>
        </div>
        """

    sections = [
        (
            "Part 0 · 第 1 轮问题卡修正对照复核（6 张固定卡：#01~#04 前移至准确起爆K，#05~#06 展示未破极值/未上MA10被拒）",
            "验证 v2.1 通用规则效果：#K02(-1 bar)、#K05(-7 bar)、#K11(-4 bar)、#K16(-1 bar) 的原 0 bar 均被防追高/实体门槛拒掉，而 ZPJ 指出的前序起爆 K 全部精准通过；#K14 与 #K18 因未收在 MA5/MA10 顺势侧被自动拦截。",
            p0_cards,
        ),
        (
            f"Part 1 · 单根强实体入场 K v2.1（t_body ≥ 0.60, close_ext_3==1, C>MA5, 防追高，6 张新随机卡）",
            f"从 S-trend 二阶段腰部（开盘距快线 ≤ 0.85 ATR）通过 v2.1 的 {pool_v21_counts['pool_v21_single_strong_waist']} 笔强实体候选中分层随机抽 6 张。",
            p1_cards,
        ),
        (
            f"Part 2 · 单根精炼探针入场 K v2.1（0.38 ≤ t_body < 0.60, R1 ≥ 0.25, 振幅比 ≥ 0.85x, sl3_1 > 0, close_ext_3==1, C>MA5，6 张新随机卡）",
            f"收紧探针分支（剔除 <0.38 ATR 碎K及缩量K，要求振幅 ≥ 前4根均值 0.85 倍“脱颖而出”且 MA3 顺向拐头），从 {pool_v21_counts['pool_v21_single_probe_waist']} 笔候选中分层随机抽 6 张。",
            p2_cards,
        ),
        (
            f"Part 3A · 多根入场 K 组 v2.1 — 只在多根独有命中（Multi_Only：框内含停顿K + 末根破框内收盘极值 + C>MA5&MA10 + 防追高，4 张：2 有分型 + 2 无分型）",
            f"排除已被单根 v2.1 触发的 K 线，仅抽多根独有命中（候选池 {pool_v21_counts['pool_v21_multi_only_waist']} 笔：有分型 {pool_v21_counts['pool_v21_multi_only_with_fractal']} 笔 / 无分型顺势K组 {pool_v21_counts['pool_v21_multi_only_without_fractal']} 笔）。",
            p3a_cards,
        ),
        (
            f"Part 3B · 多根入场 K 组 v2.1 — 多根与单根同时命中（Both，4 张：2 有分型 + 2 无分型）",
            f"既满足多根 v2.1 又满足单根 v2.1 的腰部候选（候选池 {pool_v21_counts['pool_v21_multi_both_waist']} 笔）。在 D-61 分层回测中只归入「+ 单根入场」层，不重复记账。",
            p3b_cards,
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
<title>K线识别器 v2.1 (H-22/H-23) × S-trend 腰部联动 · 第 2 轮看图复核页 (Run 99)</title>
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
      <div class="top-title">K线识别器 v2.1（H-22 单根 / H-23 多根）× S-trend 腰部联动 · 第 2 轮看图复核页（共 {len(all_cards)} 张）</div>
      <div class="top-sub">严格截断至决策 K <code>0 (e)</code>（无未来K、无盈亏） · 危险K (H-24) 第1轮 7/8 确认已冻结 · 本轮冻结哈希 <code>{frozen_hashes['s_kbar_recognizers_v2_round2_frozen.py']}</code></div>
    </div>
    <div class="top-actions">
      <span id="stat-counter" style="font-size:12.5px;color:#38bdf8;font-weight:700">已标 0 / {len(all_cards)}</span>
      <button class="btn-copy" onclick="copyAnnotations()">📋 复制标注 JSON</button>
      <button class="btn-clear" onclick="clearAnnotations()">清空重标</button>
    </div>
  </div>

  {"".join(sec_html)}

<script>
const STORAGE_KEY = "agy_kbar_strend_round2_v1";
const DETECTOR_SHA = "{frozen_hashes['s_kbar_recognizers_v2_round2_frozen.py']}";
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
    review: "kbar_strend_round2",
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
    print("Pool counts:", json.dumps(pool_v21_counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
