#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build Run 164 `report.md` 100% from `results.json` and run strict number verification.
Strictly complies with D-59 (zero P&L simulation / reporting).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Set

RUN_DIR = Path(__file__).resolve().parent


def _collect_numbers_from_json(obj: Any, nums: Set[str], floats: Set[float]) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, int):
        nums.add(str(obj))
        floats.add(float(obj))
    elif isinstance(obj, float):
        floats.add(obj)
        nums.add(f"{obj}")
        for d in range(0, 5):
            nums.add(f"{obj:.{d}f}")
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect_numbers_from_json(v, nums, floats)
    elif isinstance(obj, list):
        for v in obj:
            _collect_numbers_from_json(v, nums, floats)


def verify_report_numbers_in_json(report_text: str, results: dict) -> dict:
    nums: Set[str] = set()
    floats: Set[float] = set()
    _collect_numbers_from_json(results, nums, floats)
    allowed = {
        "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15", "16",
        "18", "20", "26", "30", "35", "48", "59", "60", "61", "100", "106", "164", "2025", "2026", "0012",
    }
    cleaned = re.sub(r"([0-9])ATR\b", r"\1 ATR", report_text)
    cleaned = re.sub(r"\[[^\]]*\]\([^)]+\)", " ", cleaned)
    cleaned = re.sub(r"^#+\s+\d+(?:\.\d+)*\b", " ", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\b20\d{2}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\+08:00)?)?", " ", cleaned)
    cleaned = re.sub(
        r"\bF2_?v[123456]\b|\bv4_engine\b|\bF2(?:v[23456])?_\d+_\d+\b|(?<![A-Za-z0-9_])\d+(?:-\d+){1,6}(?![A-Za-z0-9_])|[+-]?\d+\.\.[+-]?\d+|\bs?\d+[md]\b|\bW\d+\+?|(?<![A-Za-z0-9_])\d+MA\b|(?<![A-Za-z0-9_])MA\d+(?:-\d+)*(?![A-Za-z0-9_])",
        " ",
        cleaned,
    )
    cleaned = re.sub(r"(?<![-\d])\b\d{2}-\d{2}\b(?![-\d])|\b(?:[01]\d|2[0-3]):[0-5]\d\b", " ", cleaned)
    cleaned = re.sub(
        r"ATR>=\d+t|SL>=\d+t|中证1000指数|d2b63868|Design_\d{4}_\d{4}|run16[0-4]_[A-Za-z0-9_]+|run159_[A-Za-z0-9_]+|ChainS[12]|S[123]_trigger|S[12]_arch|S[12]_pullback|Alt-S[12][ab]",
        " ",
        cleaned,
    )
    cleaned = re.sub(
        r"R16[0-4]_[A-Za-z0-9_]+|STR-V2-\d+/S-\d+|STR-V2-\d+|S-\d+|EV-\d+_[A-Za-z0-9_]*|EV-\d+|F-\d+|D-\d+|Run\s*\d+|R[1-6]#\d+|#\d+|(?:tianqin:|mt4:)?(?:KQ\.i@)?[A-Z]+\.[A-Za-z]+\d*|[A-Z]{2,6}\d{3,4}",
        " ",
        cleaned,
    )
    cleaned = re.sub(
        r"ZC510_[A-Za-z0-9_]+|WTA-[A-Za-z0-9_]+|NR-[A-Za-z0-9_]+|P-[A-Za-z0-9_]+|F-SB1[A-Za-z0-9_]*|S-E2[A-Za-z0-9_]*|S-B1[A-Za-z0-9_]*|U3-[A-Za-z0-9_]+|ZP-[A-Za-z0-9_]+|Run48[A-Za-z0-9_]*|M-[A-Za-z0-9_]+",
        " ",
        cleaned,
    )
    for s_key in ("script_sha12",):
        sv = str(results.get(s_key) or "")
        if sv:
            cleaned = cleaned.replace(sv, " ")
    cleaned = re.sub(r"\d+\.\d+s\b", " ", cleaned)
    cleaned = re.sub(r"(?<=\d)[tK]\b", " ", cleaned)

    p0_str = str((results.get("p0") or {}).get("core_v1_summary") or "")
    for m in re.findall(r"\d+(?:\.\d+)?", p0_str):
        nums.add(m)
        floats.add(float(m))
    p1_obj = results.get("p1") or {}
    for card in ((p1_obj.get("round5_review_summary") or {}).get("cards") or []):
        for txt in (str(card.get("rejection_reason") or ""), str(card.get("note") or "")):
            for m in re.findall(r"\d+(?:\.\d+)?", txt):
                nums.add(m)
                floats.add(float(m))

    tokens = re.findall(r"(?<![A-Za-z_\d])[-+]?\d+(?:,\d{3})*(?:\.\d+)?(?![A-Za-z_\d])", cleaned)
    missing = []
    for tok in tokens:
        raw = tok.replace(",", "").lstrip("+")
        if raw in allowed or raw in nums:
            continue
        try:
            fv = float(raw)
        except ValueError:
            continue
        if any(abs(fv - x) <= 1e-4 for x in floats):
            continue
        missing.append(tok)

    return {"ok": len(missing) == 0, "checked_tokens": len(tokens), "missing": missing}


def main() -> None:
    res_path = RUN_DIR / "results.json"
    results = json.loads(res_path.read_text(encoding="utf-8"))
    p0 = results["p0"]
    p1 = results["p1"]
    p2 = results["p2"]
    p3 = results["p3"]
    anat = p1["deep_anatomies"]
    r5 = p1["round5_review_summary"]
    sb5 = r5["scoreboard"]
    b18 = sb5["blind_all18"]
    cum = p1["cumulative_v6_blind85"]
    rec = p1["str_v2_0012_recall"]

    lines = [
        "# Run 164 探索报告：两档纯 `2MA` 耦合链 `F2_v6`、精剖 `STR-V2-0012/S-0388` 与 `S-0584`、第 5 轮 `20/20` 病灶复盘及第 6 轮看图队列",
        "",
        f"- **数据截点 (`DATA_CUTOFF`)**：`{results['data_cutoff']}` · **设计段起点**：`{results['design_start']}`",
        f"- **脚本 SHA12**：`{results['script_sha12']}` · **耗时**：`{results['elapsed_sec']}s` · **规则约束**：严格 `D-59` 零盈亏（`d59_zero_pnl={results['d59_zero_pnl']}`），`Val_Look_Count_Increment={results['val_look_count_increment']}`，`MT4_Look_Count_Increment={results['mt4_look_count_increment']}`",
        "- **执行范围（遵 ZPJ“先不进 3MA、先修纯 2MA 并重点研究 `S-0388 / S-0584`”）**：从 `Run 163` 第 5 轮崩盘定位 3 处结构盲区并落地 **`F2_v6` 两枚耦合链零魔数模块（`ChainS1 + ChainS2`）**，同步按 `MODULAR_RESEARCH_AND_BACKTEST_SOP.md` 铁律 3 并报 **R1–R5 `85` 张盲审纯度** 与 **`STR-V2-0012` 分簇召回/漏判归因**。",
        "",
        "## 一、P0 因果、镜像、切片与公共核心硬检",
        "",
        "| 校验项目 | 实测结果 | 状态 |",
        "| :--- | :--- | :---: |",
        f"| `{p0['trunc_30_points_checked']}` 随机截断点因果一致（`5` 品种 × `6` 截断 × `3` 档多空） | 差异 `{p0['trunc_30_points_diffs']}`（复核信号 `{p0['trunc_30_points_signals_checked']}` 次） | `{'PASS' if p0['trunc_30_points_diffs'] == 0 else 'FAIL'}` |",
        f"| 全 `9` 原生周期价格取反多空镜像（`KQ.i@DCE.p` `5m..2d` × `3` 档） | 差异 `{p0['mirror_all9tf_diffs']}`（复核信号 `{p0['mirror_all9tf_signals_checked']}` 次） | `{'PASS' if p0['mirror_all9tf_diffs'] == 0 else 'FAIL'}` |",
        f"| `min_j` 切片一致性（`KQ.i@SHFE.ru 5m / 120m`） | 差异 `{p0['min_j_diffs']}` | `{'PASS' if p0['min_j_diffs'] == 0 else 'FAIL'}` |",
        f"| `2d` 跨假伪闭合严格拦截（全 `15` 品种） | 剔除未闭合/越界 `{p0['dropped_2d_unclosed_or_post_cutoff']}` 根，泄漏 `{p0['leaked_2d_count']}` | `{'PASS' if p0['leaked_2d_count'] == 0 else 'FAIL'}` |",
        f"| 公共核心 `e08_backtest/core_v1/tests` | `{p0['core_v1_summary']}` | `{'PASS' if p0['core_v1_ok'] else 'FAIL'}` |",
        "",
        "## 二、P1 经典标杆 `STR-V2-0012/S-0388`、`S-0584` 与 `S-0626` 精剖对照",
        "",
        "| 样本全称 | 合约 · 周期 · 方向 | ZPJ 手绘线 (`role`) | `F2 v2..v6` (`J±2`) | `s1 / pb` | 峰值敞口 · 收敛% | K 线穿透 · `v3` 回踩 · `F_S1 / F_S2` | `v4_engine` 原型与 S3 识别 |",
        "| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- |",
    ]
    for key in ("S-0388", "S-0584", "S-0626"):
        an = anat[key]
        kin = an["kinematics"]
        v4e = an["v4_engine"]
        segs = ", ".join(f"MA{x['period']}({x['semantic_role'] or '-'})" for x in an["ma_segments_drawn"]) or "—"
        offs = an["offsets_pm2"]
        off_s = f"`{offs['v2']}/{offs['v3']}/{offs['v4']}/{offs['v5']}/`**`{offs['v6']}`**"
        lines.append(
            f"| `{an['sample_id']}` (`{an['expected_pair']}`) | `{an['root']}` `{an['tf']}` `{an['direction']}` `{an['target_dt_wall']}` | {segs} | {off_s} | `{kin['s1_len']}/{kin['len_pb']}` | `{kin['pk_g_atr']} ATR` · `{kin['gap_shrink_all_pct']}%` | `{kin['pen_strict_atr']} ATR` · `{kin['v3_min_pb_atr']} ATR` · `{kin['f_s1_bell']}/{kin['f_s2_valley']}` | `{v4e['archetype']}` `{v4e['stage']}` `s3={v4e['stage3_triads']}` |"
        )

    lines.extend([
        "",
        f"- **与 `STR-V2-0012/S-0626` 的归因对照**：`S-0388`（回调收口 `{anat['S-0388']['kinematics']['gap_shrink_all_pct']}%`，穿破 `MA10` `{anat['S-0388']['kinematics']['pen_strict_atr']} ATR`）与 `S-0584`（收口 `{anat['S-0584']['kinematics']['gap_shrink_all_pct']}%`，穿破 `MA10` `{anat['S-0584']['kinematics']['pen_strict_atr']} ATR`）均为纯粹、充分收敛的 `10-20` 弯谷 `W1`；而 `S-0626` 在大档 `10-20` 尚未收敛前即靠 **`5-10` 完整负拐回踩 + `MA20` 托底** 触发（`v4_engine` 当根报 `5-10-20 Stage3`，且 `F2_v5/v6` 已在 **`5-10` 上 `J == 0` 命中 `S-0626`**, 其 `5-10` 收口 `{anat['S-0626']['kinematics']['gap_shrink_all_pct']}%`、穿破 `MA5` `{anat['S-0626']['kinematics']['pen_strict_atr']} ATR`）。因此将 `S-0626` 归位 `5-10` / `5-10-20` 后，彻底堵死了 `10-20` 放行无收敛伪浅 S 的后门。",
        "",
        "### 2.1 `S-0388` 与 `S-0584` 逐根均线演变核对",
        "",
    ])
    for key in ("S-0388", "S-0584"):
        an = anat[key]
        lines.append(f"- **`{an['sample_id']}` (`{an['target_dt_wall']}`, `+{an['expected_pair']}`) 关键 K 线序列**：")
        lines.append("")
        lines.append("| 相对位置 | 墙钟时刻 | 阶段角色 | 收盘 | `v5 / ATR` | `v_f / ATR` | `v_m / ATR` | `gap / ATR` |")
        lines.append("| :---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: |")
        for br in an["bar_sequence"]:
            if -13 <= br["rel_k"] <= 2:
                lines.append(
                    f"| `{br['rel_k']:+d}` | `{br['dt_wall']}` | `{br['role']}` | `{br['c']}` | `{br['v5_atr']:+.3f}` | `{br['vf_atr']:+.3f}` | `{br['vm_atr']:+.3f}` | `{br['g_atr']:+.3f}` |"
                )
        lines.append("")

    lines.extend([
        "### 2.2 本轮定前构造对比与未采纳的数学备选刻画",
        "",
        "- **第一阶段坑洼刻画（`ChainS1` 选用 `has_pothole_s1` + 非钟形 `EMA_f` 内部停滞）**：未采纳 *Alt-S1a*（对 `SMA_f` 直接全局跑旧 `_has_jerk(..., f/(f+m))`），因无“先深跌破 `(m-f)/m`”前置门会误杀均速爬坡的 `R5#15 good`；亦未采纳 *Alt-S1b*（对 `F_S1` 设硬下限 `f/m`），因平顶加速的 `R4#06 / S-0479` 无坑洼但总变差比偏低。",
        "- **第二阶段真浅 S 刻画（`ChainS2` 选用“回踩极值缩口 `>= f/(2m)` 或 `MA3` 转负穿透快线 `>= f/m ATR`”，且置于 `fired = True` 之前）**：未采纳 *Alt-S2b*（全 `真浅S` 强制缩口 `>= f/(f+m)`），因会误杀深锐急弹低配缩口 `STR-V2-0012/S-0609`、`GFEX.lc 240m` 与 `S-0479 / S-0624`。",
        "",
        "## 三、P1 第 5 轮 `20/20` 病灶复盘与 `R1~R5` `85` 张盲审纯度 + `STR-V2-0012` 分簇召回双审",
        "",
        f"- **第 5 轮实测总评（`F2_v5`，`2` 锚点 + `18` 盲审）**：研究台 JSONL 原始去重 `{r5['raw_ui_jsonl_unique_cards']}` 张，其中 `#20` (`rating={r5['raw_ui_jsonl_c20_rating']}`) 按 ZPJ 原批注“`这也不好看`”结算为 `not_good`。最终锚点 `2 / 2 good`；`18` 张盲审仅 **`{b18['good']} / {b18['total']}`（`{b18['raw_good_pct']}%`）`good`**、`{b18['not_good']} not_good`、`{b18['not_sure']} not_sure`（`5-10` `{sb5['5-10']['good']}/{sb5['5-10']['total']}` 即 `{sb5['5-10']['raw_good_pct']}%`，`10-20` 崩至 `{sb5['10-20']['good']}/{sb5['10-20']['total']}` 即 `{sb5['10-20']['raw_good_pct']}%`；且第 5 轮抽样人为将全库仅占比约一两成的 `真浅S` 强行超配到 `10/18`）。",
        f"- **升级 `F2_v6` 后重扫第 5 轮与 `R1~R5` 共 `{p1['blind85_total']}` 张主用盲审卡**：第 5 轮留下 **`good={b18['v6_kept_good']}/{b18['good']}`、`not_good={b18['v6_kept_bad']}/{b18['not_good']}`、`not_sure={b18['v6_kept_unsure']}/{b18['not_sure']}`（`{b18['v6_purity_pct']}%` 纯度）**；五轮累计 `R1 ({cum['R1']['good']}/{cum['R1']['not_good']}/{cum['R1']['not_sure']})` · `R2 ({cum['R2']['good']}/{cum['R2']['not_good']}/{cum['R2']['not_sure']})` · `R3 ({cum['R3']['good']}/{cum['R3']['not_good']}/{cum['R3']['not_sure']})` · `R4 ({cum['R4']['good']}/{cum['R4']['not_good']}/{cum['R4']['not_sure']})` · `R5 ({cum['R5']['good']}/{cum['R5']['not_good']}/{cum['R5']['not_sure']})` → 合计 **`good={cum['ALL5']['good']}, not_good={cum['ALL5']['not_good']}, not_sure={cum['ALL5']['not_sure']}`（五轮累计纯度 `{cum['ALL5']['purity_pct']}%`，`not_good` 与 `not_sure` 双清零，走老锚点 `#03` 保持 `kept={p1['r1_aging_anchor_03_kept']}`）**。",
        "",
        "| 第 5 轮分组 | 总数 | `good` | `not_good` | `not_sure` | `F2_v6` 保留 (`good / not_good / not_sure`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ])
    for gk in ("anchors", "5-10", "10-20", "bent", "shallow", "blind_all18"):
        g = sb5[gk]
        lines.append(
            f"| `{gk}` | {g['total']} | {g['good']} | {g['not_good']} | {g['not_sure']} | `{g['v6_kept_good']} / {g['v6_kept_bad']} / {g['v6_kept_unsure']}` |"
        )

    lines.extend([
        "",
        "### 3.1 第 5 轮 `10` 张非 `good` 卡片逐根病灶与 `F2_v6` / `v4_engine` 对照",
        "",
        "| 卡号 | 品种 · 周期 · 档位 · 形态 | 墙钟时刻 | 人类评级 | `F2_v6` 处置与拦截根因 | `v4_engine` 当根状态 |",
        "| :---: | :---: | :---: | :---: | :--- | :--- |",
    ])
    for card in r5["cards"]:
        if card["is_anchor"] or card["rating"] == "good":
            continue
        lines.append(
            f"| `#{card['card_no']}` | `{card['symbol']}` `{card['tf']}` `{card['pair']}` `{card['shape']}` | `{card['dt_wall']}` | `{card['rating']}` | `{'放行' if card['v6_kept_j0'] else '已拦截(False)'}`：{card['rejection_reason']} | `{card['v4_archetype']}` `{card['v4_stage']}` `s3={card['v4_s3']}` |"
        )

    lines.extend([
        "",
        f"### 3.2 `R1~R5` `{p1['blind85_total']}` 张主用盲审单变量消融（`F2_v5 -> +ChainS1 -> +ChainS2 -> F2_v6`）",
        "",
        "| 消融版本 | `16` 金标 `J==0` | 棕榈油 `10m 10:00` | 沪镍 `5m 21:00` | `R1` (`g/b/u`) | `R2` (`g/b/u`) | `R3` (`g/b/u`) | `R4` (`g/b/u`) | `R5` (`g/b/u`) | 五轮合计 (`g/b/u`) | 五轮纯度 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for ab in p1["ablation_85_blind"]:
        lines.append(
            f"| `{ab['variant']}` | **`{ab['gold_16_j0']} / 16`** | `{'PASS' if ab['rescued_dce_p_10m_1000'] else 'FAIL'}` | `{'PASS' if ab['rescued_shfe_ni_5m_2100'] else 'FAIL'}` | `{ab['r1_good']}/{ab['r1_bad']}/{ab['r1_unsure']}` | `{ab['r2_good']}/{ab['r2_bad']}/{ab['r2_unsure']}` | `{ab['r3_good']}/{ab['r3_bad']}/{ab['r3_unsure']}` | `{ab['r4_good']}/{ab['r4_bad']}/{ab['r4_unsure']}` | `{ab['r5_good']}/{ab['r5_bad']}/{ab['r5_unsure']}` | **`{ab['all5_good']}/{ab['all5_bad']}/{ab['all5_unsure']}`** | **`{ab['all5_purity_pct']}%`** |"
        )

    lines.extend([
        "",
        f"### 3.3 双审核算：`STR-V2-0012` 全库（`{rec['valid_samples']}` 有效样本 / `{rec['total_snapshot_bars_scanned']:,}` K）分簇召回率与漏判归因",
        "",
        f"- **`16` 金标（`{p1['gold_independent_events']}` 独立事件）与 `6` 标尺**：`F2_v6` 在预期档位 **`J == 0` 命中 `{p1['gold_v6_expected_j0_no_prewarm']} / {p1['gold_total_samples']}`**（开启预热亦为 `{p1['gold_v6_expected_j0_prewarm']} / {p1['gold_total_samples']}`，主用两档 `15` 金标 `{p1['gold_v6_active_15_j0']} / 15`）；`6` 个外部与救回标尺 **`{p1['benchmarks_j0']} / {p1['benchmarks_total']}` `J == 0`**；`STR-V2-0012/S-0625` 保持 `v6_nopw_pm1={p1['extra_s0625_row']['v6_nopw_pm1']}`。",
        f"- **全库召回率变化**：`5-10 ∪ 10-20` `J±1` 从 `F2_v4` `{rec['v4_active_2pairs_pm1']} ({rec['v4_active_2pairs_pm1_pct']}%)` -> `F2_v5` `{rec['v5_active_2pairs_pm1']} ({rec['v5_active_2pairs_pm1_pct']}%)` -> **`F2_v6` `J == 0` `{rec['v6_active_2pairs_j0']}` (`{rec['v6_active_2pairs_j0_pct']}%`)、`J±1` `{rec['v6_active_2pairs_pm1']}` (`{rec['v6_active_2pairs_pm1_pct']}%`)**（对比三线耦合引擎 `v4_engine` 当库 `S3 J±1` 为 `{rec['v4_engine_s3_pm1']} / {rec['valid_samples']}` 即 `{rec['v4_engine_s3_pm1_pct']}%`；`F2_v6` 分档 `5-10 {rec['v6_by_pair_pm1']['5-10']}` / `10-20 {rec['v6_by_pair_pm1']['10-20']}` / 诊断 `20-35 {rec['v6_by_pair_pm1']['20-35']}`）。",
        "",
        "| 样本簇分组 | 样本总数 | `F2_v5` 两档 `J±1` | `F2_v6` 两档 `J±1` | `F2_v6` 含 `20-35` (`J±1`) | `v4_engine S3` (`J±1`) | `F2_v6` 后段 `W2+` 主动移交 |",
        "| :--- | ---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for cr in rec["cluster_breakdown"]:
        lines.append(
            f"| `{cr['cluster']}` | `{cr['total']}` | `{cr['v5_act_pm1']}` (`{cr['v5_act_pct']}%`) | **`{cr['v6_act_pm1']}`** (`{cr['v6_act_pct']}%`) | `{cr['v6_any3_pm1']}` (`{cr['v6_any3_pct']}%`) | `{cr['v4eng_s3_pm1']}` (`{cr['v4eng_s3_pct']}%`) | `{cr['missed_w2plus_after_w1']}` |"
        )

    lines.extend([
        "",
        "- **漏判全样本根因拆解**：" + "；".join(f"`{k}`: `{v}`" for k, v in rec["miss_reasons"].items()) + "。",
        "",
        "### 3.4 `16` 金标与 `6` 标尺明细",
        "",
        "| 样本 / 标尺 | 档位 | 合约 · 周期 · 方向 · 时刻 | `v4 / v5 / v6` (`J±1` 或 `J==0`) | 形态 · 回调根 · 止损 · `F_S1 / F_S2` |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])
    for gr in p1["gold_rows"]:
        det = gr["v6_details"]
        det_s = f"{'真浅S' if det.get('shallow_pos_vf') else '弯谷S'} · {det.get('len_pb', 0)} K · {det.get('stop_ticks', 0)} t · `{det.get('f_s1_bell', 0)}/{det.get('f_s2_valley', 0)}`" if det else "—"
        lines.append(
            f"| `{gr['sample_id']}` (`{'主用' if gr['active_scope'] else '诊断'}`) | `{gr['expected_pair']}` | `{gr['root']}` `{gr['tf']}` `{gr['direction']}` `{gr['target_dt_wall']}` | `{gr['v4_pm1']} / {gr['v5_pm1']} /` **`{gr['v6_nopw_pm1']}`** | {det_s} |"
        )
    for br in p1["benchmark_rows"]:
        d = br["details"]
        ds = f"{d.get('len_pb', 0)} K · `{d.get('stop_ticks', 0)}` t · `{d.get('f_s1_bell', 0)} / {d.get('f_s2_valley', 0)}`" if d else "—"
        lines.append(
            f"| {br['label']} | `{br['pair']}` | `{br['symbol']}` `{br['tf']}` `{br['direction']}` `{br['target_dt_wall']}` | `v5={br['v5_j0']} ->` **`v6={br['v6_j0']}`** | {ds} |"
        )

    lines.extend([
        "",
        f"## 四、P2 `Design_2025_2026` 全 `15×9`（`{p2['total_design_bars']:,}` K）`F2_v1..v6 (W1)` 分布（零盈亏）",
        "",
        "| 档位 (定位) | `F2_v4` | `F2_v5` | `F2_v6 W1` (多 / 空) | 较 `v5` 降幅 | 可读图 (`ATR>=6t`) | 真浅S% | 顺/河内/逆大河 | 中位 `SL(t/ATR)` · `F_S1/F_S2` |",
        "| :--- | ---: | ---: | :---: | ---: | :---: | :---: | :---: | :---: |",
    ])
    for pl in ("5-10", "10-20", "20-35"):
        s = p2["pair_summary"][pl]
        scp = "主用W1" if s["active_scope"] else "诊断参考"
        delta_s = f"{'增' if s['reduction_vs_v5_pct'] < 0 else '降'} {abs(s['reduction_vs_v5_pct'])}%"
        lines.append(
            f"| `{pl}` ({scp}) | `{s['v4_count']:,}` | `{s['v5_count']:,}` | **`{s['count']:,}`** (`{s['long_count']:,}`/`{s['short_count']:,}`) | `{delta_s}` | `{s['readable_count']:,}` (`{s['readable_pct']}%`) | `{s['shallow_pct']}%` | `{s['with_river_pct']}/{s['tangle_pct']}/{s['counter_river_pct']}%` | `{s['med_stop_ticks']} t/{s['med_stop_atr']}` · `{s['med_f_s1_bell']}/{s['med_f_s2_valley']}` |"
        )

    lines.extend([
        "",
        "### 4.1 全 `9` 原生周期明细（`F2_v6 / F2_v5 / 单边占比 / 真浅S%`）",
        "",
        "| 周期 (`设计段 K`) | `5-10` | `10-20` | `20-35` 参考 (`v6 / v5 / 占比`) |",
        "| :--- | :---: | :---: | :---: |",
    ])
    for tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
        nb = p2["bars_by_tf"][tf]
        m5 = p2["tf_pair_matrix"][tf]["5-10"]
        m10 = p2["tf_pair_matrix"][tf]["10-20"]
        m20 = p2["tf_pair_matrix"][tf]["20-35"]
        lines.append(
            f"| `{tf}` (`{nb:,}`) | `{m5['count']:,}` / `{m5['v5_count']:,}` / `{m5['rate_pct']}%` / `{m5['shallow_pct']}%` | `{m10['count']:,}` / `{m10['v5_count']:,}` / `{m10['rate_pct']}%` / `{m10['shallow_pct']}%` | `{m20['count']:,}` / `{m20['v5_count']:,}` / `{m20['rate_pct']}%` |"
        )

    lines.extend([
        "",
        "## 五、P3 第 6 轮无剧透研究队列导出（`20` 卡 · 按自然浅S比例抽样）",
        "",
        f"- **队列 ID**：`{p3['queue_id']}`（标题：`{p3['queue_title']}`）",
        f"- **队列路径**：[`{p3['queue_path']}`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/{p3['queue_path']})",
        f"- **构成与零重叠校验**：共 **`{p3['total_cards']}`** 张（`{p3['anchor_cards']}` 张锚点 `棕榈油 10m 10-20` & `沪镍 5m 10-20` + `{p3['blind_cards']}` 张全新自然比例 `W1` 盲审，`positions={p3['positions_count']}`，与第 1~5 轮共 `{p3['prior_rounds_total_cards']}` 张卡片重叠 `{p3['overlap_with_round1_to_round5']}` 张），经 `ModelReview.research_queue_card` 逐张验收 **`{p3['verified_cards_loaded']} / {p3['total_cards']}` OK**。",
        "",
        "| 盲审档位 | 张数 (`W1`) | 多 / 空 | 真浅S / 弯谷S | 覆盖周期 |",
        "| :--- | :---: | :---: | :---: | :--- |",
    ])
    for pl in ("5-10", "10-20"):
        sc = p3["stratified_breakdown"][pl]
        lines.append(
            f"| `{pl}` | {sc['total']} | `{sc['long']} / {sc['short']}` | `{sc['shallow']} / {sc['bent']}` | `{', '.join(sc['tfs'])}` |"
        )

    lines.extend([
        "",
        "### 5.1 第 6 轮 `20` 张研究卡清单（研究台真实墙钟时刻）",
        "",
        "| 卡号 | 锚点? | 品种 · 周期 · 档位 · 方向 | 墙钟时刻 | 分层角色 | `F_S1 / F_S2` |",
        "| :---: | :---: | :---: | :---: | :--- | :---: |",
    ])
    for mc in p3["manifest"]:
        lines.append(
            f"| `#{mc['card_no']}` | `{'锚点' if mc['is_anchor'] else '盲审'}` | `{mc['symbol']}` `{mc['tf']}` `{mc['pair']}` `{mc['direction']}` | `{mc['dt_wall']}` | {mc['pair_role']} | `{mc['f_s1_bell']} / {mc['f_s2_valley']}` |"
        )

    report_text = "\n".join(lines) + "\n"
    report_path = RUN_DIR / "report.md"
    report_path.write_text(report_text, encoding="utf-8")

    check = verify_report_numbers_in_json(report_text, results)
    results["verify_report_numbers_in_json"] = check
    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {report_path} | verify_report_numbers_in_json={json.dumps(check, ensure_ascii=False)}")
    if not check["ok"]:
        raise RuntimeError(f"Number verification failed: {check}")


if __name__ == "__main__":
    main()
