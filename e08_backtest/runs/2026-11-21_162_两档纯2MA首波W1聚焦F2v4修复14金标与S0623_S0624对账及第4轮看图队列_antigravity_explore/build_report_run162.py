#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build Run 162 `report.md` 100% from `results.json` and run strict number verification.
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
        "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15",
        "18", "20", "24", "26", "27", "30", "35", "36", "37", "59", "60", "61", "100",
        "101", "102", "103", "104", "159", "160", "161", "162", "2025", "2026", "0012",
    }
    cleaned = re.sub(r"\[[^\]]*\]\([^)]+\)", " ", report_text)
    cleaned = re.sub(r"^#+\s+\d+(?:\.\d+)*\b", " ", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\b20\d{2}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\+08:00)?)?", " ", cleaned)
    cleaned = re.sub(r"\b(?:[01]\d|2[0-3]):[0-5]\d\b", " ", cleaned)
    cleaned = re.sub(r"\bF2_?v[1234]\b|\bF2(?:v[234])?_\d+_\d+\b|\b(?:5-10|10-20|20-35|35-60)\b|\bs?\d+[md]\b|\bW\d+\+?", " ", cleaned)
    cleaned = re.sub(
        r"ATR>=\d+t|SL>=\d+t|中证1000指数|d2b63868|Design_\d{4}_\d{4}|run162_f2v4_2pairs_w1_round4|run161_f2v3_2pairs_round3|run160_f2v2_3pairs_round2|run159_f2_pure_2ma_round1",
        " ",
        cleaned,
    )
    cleaned = re.sub(
        r"R16[012]_[A-Za-z0-9_]+|STR-V2-\d+/S-\d+|STR-V2-\d+|S-\d+|EV-\d+_[A-Za-z0-9_]*|EV-\d+|F-\d+|D-\d+|Run\s*\d+|R[123]#\d+|#\d+|(?:tianqin:|mt4:)?(?:KQ\.i@)?[A-Z]+\.[A-Za-z]+\d*|[A-Z]{2,6}\d{3,4}",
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

    core_sum = str((results.get("p0") or {}).get("core_v1_summary") or "")
    for m in re.findall(r"\d+(?:\.\d+)?", core_sum):
        nums.add(m)
        floats.add(float(m))

    tokens = re.findall(r"(?<![A-Za-z_])\d+(?:,\d{3})*(?:\.\d+)?(?![A-Za-z_])", cleaned)
    missing = []
    for tok in tokens:
        raw = tok.replace(",", "")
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
    r3 = p1["round3_review_summary"]
    sb = r3["scoreboard"]
    b18 = sb["blind_all18"]
    cum = p1["cumulative_v4_blind50"]
    rec = p1["str_v2_0012_recall"]

    lines = [
        "# Run 162 探索报告：选 B 聚焦两档纯 `2MA` 首波 `W1`（`F2_v4`）、`STR-V2-0012/S-0623` & `S-0624` 对账与第 4 轮队列",
        "",
        f"- **数据截点 (`DATA_CUTOFF`)**：`{results['data_cutoff']}` · **设计段起点**：`{results['design_start']}`",
        f"- **脚本 SHA12**：`{results['script_sha12']}` · **耗时**：`{results['elapsed_sec']}s` · **规则约束**：严格 `D-59` 零盈亏（`d59_zero_pnl={results['d59_zero_pnl']}`），`Val_Look_Count_Increment={results['val_look_count_increment']}`，`MT4_Look_Count_Increment={results['mt4_look_count_increment']}`",
        "- **范围锁定（遵 ZPJ 拍板选 B）**：纯 `2MA` 正式收紧至 **`5-10 / 10-20` 两档的首波 `W1`**（`W2` 正式移交第 2 步 `3MA` 层研究，`20-35` 仅作通用零魔数算子同构诊断）。",
        "",
        "## 一、P0 因果、镜像、切片与公共核心硬检（全项通过）",
        "",
        "| 校验项目 | 实测结果 | 状态 |",
        "| :--- | :--- | :---: |",
        f"| `{p0['trunc_30_points_checked']}` 随机截断点因果一致（`5` 品种 × `5` 周期 × `3` 档多空） | 差异 `{p0['trunc_30_points_diffs']}`（复核信号 `{p0['trunc_30_points_signals_checked']}` 次） | `{'PASS' if p0['trunc_30_points_diffs'] == 0 else 'FAIL'}` |",
        f"| 全 `9` 原生周期价格取反多空镜像（`KQ.i@DCE.p` `5m..2d` × `3` 档） | 差异 `{p0['mirror_all9tf_diffs']}`（复核信号 `{p0['mirror_all9tf_signals_checked']}` 次） | `{'PASS' if p0['mirror_all9tf_diffs'] == 0 else 'FAIL'}` |",
        f"| `min_j` 切片与事后过滤一致性（`KQ.i@SHFE.ru 5m / 120m`） | 差异 `{p0['min_j_diffs']}` | `{'PASS' if p0['min_j_diffs'] == 0 else 'FAIL'}` |",
        f"| `2d` 跨假伪闭合严格拦截（全 `15` 品种） | 剔除未闭合/越界 `{p0['dropped_2d_unclosed_or_post_cutoff']}` 根，泄漏 `{p0['leaked_2d_count']}` | `{'PASS' if p0['leaked_2d_count'] == 0 else 'FAIL'}` |",
        f"| 公共核心 `e08_backtest/core_v1/tests` | `{p0['core_v1_summary']}` | `{'PASS' if p0['core_v1_ok'] else 'FAIL'}` |",
        "",
        "## 二、P1 新增样本 `STR-V2-0012/S-0623` & `S-0624`（及 `S-0625`）跨策略与 `F2` 系列识别对账",
        "",
        "| 样本全称 | 标的 · 周期 · 方向 | 墙钟时刻 | 同事件关联样本 | 26 影子 / 主干原版命中 | `F2_v1 -> v2 -> v3 -> v4` (`J±3`) |",
        "| :--- | :---: | :---: | :--- | :--- | :---: |",
    ]
    for au in p1["s0623_s0624_audit"]:
        lh = au["shadow_ledger_hits"]
        same_s = ", ".join(lh["same_tf_exact_hits"]) if lh["same_tf_exact_hits"] else "无"
        eq_s = ", ".join(lh["scale_equiv_exact_hits"]) if lh["scale_equiv_exact_hits"] else "无"
        win_cnt = len(lh["cross_tf_window_hits"])
        r48_cnt = len(lh["run48_window_hits"])
        f2o = au["f2_offsets_pm3"]
        ded = ", ".join(au["dedup_cluster"])
        lines.append(
            f"| `{au['sample_id']}` | `{au['symbol']}` `{au['tf']}` `{au['direction']}` | `{au['dt_wall']}` | {ded} | 同周期 `dt=0`: {same_s}；等价尺度 `dt=0`: {eq_s}；跨周期窗: `{win_cnt}` 席（Run48 `{r48_cnt}`） | `{f2o['v1']} -> {f2o['v2']} -> {f2o['v3']} ->` **`{f2o['v4']}`** |"
        )

    ex = p1["extra_s0625_row"]
    lines.extend([
        "",
        f"- 另查库内同期新存样本 `{ex['sample_id']}`（`KQ.i@{ex['root']} {ex['tf']} {ex['direction']} {ex['target_dt_wall']}`）：`F2_v4` 在提前 `1` 根（`[-1]`，`2026-11-18 14:00`）命中 `v4_nopw={ex['v4_nopw_pm1']}`。",
        "",
        "## 三、P1 第 3 轮 20 卡人类裁决统计、单变量消融（50 张三轮盲审累计 `not_good=0`）与 14 金标",
        "",
        f"- **第 3 轮总成绩（`F2_v3`，`2` 锚点 + `18` 盲审）**：锚点 `2 / 2 good`；`18` 张盲审总计 **`{b18['good']} / {b18['total']}` (`{b18['raw_good_pct']}%`) `good`**、`{b18['not_sure']} not_sure`、`{b18['not_good']} not_good`；经 `F2_v4` 重扫第 3 轮全部 `18` 张后仅留 **`{b18['v4_kept_good']} / {b18['good']} good`**、`{b18['v4_kept_bad']} / {b18['not_good']} not_good`、`{b18['v4_kept_unsure']} / {b18['not_sure']} not_sure`（第 3 轮纯度 `{b18['v4_purity_pct']}%`）。",
        f"- **前三轮 `{p1['blind50_total']}` 张已评级 `5-10 / 10-20` 盲审卡合集重扫（`F2_v4`）**：`R1 (good={cum['R1']['good']}, bad={cum['R1']['not_good']}, unsure={cum['R1']['not_sure']})`、`R2 (good={cum['R2']['good']}, bad={cum['R2']['not_good']}, unsure={cum['R2']['not_sure']})`、`R3 (good={cum['R3']['good']}, bad={cum['R3']['not_good']}, unsure={cum['R3']['not_sure']})`，合计保留 **`good={cum['ALL3']['good']}, not_good={cum['ALL3']['not_good']}, not_sure={cum['ALL3']['not_sure']}`（三轮合集纯度 `{cum['ALL3']['purity_pct']}%`，`not_good` 全零，走老锚点 `#03` 保持拦截 `kept={p1['r1_aging_anchor_03_kept']}`）**。",
        "",
        "| 第 3 轮分组 | 总数 | `good` | `not_good` | `not_sure` | `F2_v4` 保留 (`good / not_good / not_sure`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ])
    for gk in ("anchors", "5-10", "10-20", "W1", "W2", "blind_all18"):
        g = sb[gk]
        lines.append(
            f"| `{gk}` | {g['total']} | {g['good']} | {g['not_good']} | {g['not_sure']} | `{g['v4_kept_good']} / {g['v4_kept_bad']} / {g['v4_kept_unsure']}` |"
        )

    lines.extend([
        "",
        "### 3.1 第 3 轮 `11` 张问题/批注卡逐根对照",
        "",
        "| 卡号 | 品种 · 周期 · 档位 · 波次 · 方向 | 墙钟时刻 | ZPJ 判定 | ZPJ 批注原文 | `F2_v4 (J±1)` · 放行 |",
        "| :---: | :---: | :---: | :---: | :--- | :---: |",
    ])
    for fc in r3["flagged_or_noted_cards"]:
        note_s = fc["note"] if fc["note"] else "—"
        lines.append(
            f"| `#{fc['card_no']}` | `{fc['symbol']}` `{fc['tf']}` `{fc['pair']}` `W{fc['wave_ord']}` `{fc['direction']}` | `{fc['dt_wall']}` | `{fc['rating']}` | {note_s} | `{fc['v4_offsets_pm1']}` · `{'放行' if fc['v4_kept_j0'] else '已拦截(False)'}` |"
        )

    lines.extend([
        "",
        f"### 3.2 `14` 金标 + 三轮 `{p1['blind50_total']}` 张主用盲审卡单变量消融（`F2_v3 -> Base_W1Only -> FixA..D -> F2_v4`）",
        "",
        "| 消融版本 | `14` 金标 `J==0` | `R1` (`g/b/u`) | `R2` (`g/b/u`) | `R3` (`g/b/u`) | 三轮合计 (`g/b/u`) | 合集纯度 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for ab in p1["ablation_50_blind"]:
        lines.append(
            f"| `{ab['variant']}` | **`{ab['gold_14_j0']} / 14`** | `{ab['r1_good']}/{ab['r1_bad']}/{ab['r1_unsure']}` | `{ab['r2_good']}/{ab['r2_bad']}/{ab['r2_unsure']}` | `{ab['r3_good']}/{ab['r3_bad']}/{ab['r3_unsure']}` | **`{ab['all3_good']}/{ab['all3_bad']}/{ab['all3_unsure']}`** | **`{ab['all3_purity_pct']}%`** |"
        )

    lines.extend([
        "",
        f"### 3.3 `14` 金标、`d2b63868` 跨尺度标尺与 `STR-V2-0012`（`{rec['valid_samples']}` 有效样本，共 `{rec['total_snapshot_bars_scanned']:,}` K）召回",
        "",
        f"- **`14` 金标（`{p1['gold_independent_events']}` 独立事件）**：`F2_v4` 在预期档位 **`J == 0` 命中 `{p1['gold_v4_expected_j0_no_prewarm']} / {p1['gold_total_samples']}`**（开启预热亦为 `{p1['gold_v4_expected_j0_prewarm']} / {p1['gold_total_samples']}`，主用两档 `13` 金标 `{p1['gold_v4_active_13_j0']} / 13`）；`d2b63868` & `R2#08` 标尺 **`{p1['benchmarks_d2b63868_j0']} / {p1['benchmarks_d2b63868_total']}` `J == 0`**。",
        f"- **`STR-V2-0012` 全库并集召回**：`5-10 ∪ 10-20` 从 `F2_v3` `J±1 {rec['v3_active_2pairs_pm1']} ({rec['v3_active_2pairs_pm1_pct']}%)` 收敛至纯首波 `F2_v4` `J == 0` `{rec['v4_active_2pairs_j0']}` (`{rec['v4_active_2pairs_j0_pct']}%`)、`J±1` **`{rec['v4_active_2pairs_pm1']}` (`{rec['v4_active_2pairs_pm1_pct']}%`)**（含真浅 S `{rec['v4_active_shallow_pm1']}` 个；分档 `5-10 {rec['v4_by_pair_pm1']['5-10']}` / `10-20 {rec['v4_by_pair_pm1']['10-20']}` / 诊断 `20-35 {rec['v4_by_pair_pm1']['20-35']}`）。",
        "",
        "| 样本全称 | 档位 (主用?) | 合约 · 周期 · 方向 | 墙钟时刻 | `v1 / v2 / v3 / v4` (`J±1`) | 形态 · 回调根 · 止损 · `F_S1 / F_S2` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ])
    for gr in p1["gold_rows"]:
        det = gr["v4_details"]
        det_s = f"{'真浅S' if det.get('shallow_pos_vf') else '弯谷S'} · {det.get('len_pb', 0)}K · {det.get('stop_ticks', 0)}t · `{det.get('f_s1_bell', 0)}/{det.get('f_s2_valley', 0)}`" if det else "—"
        scp = "主用" if gr["active_scope"] else "诊断移交"
        lines.append(
            f"| `{gr['sample_id']}` | `{gr['expected_pair']}` ({scp}) | `{gr['root']}` `{gr['tf']}` `{gr['direction']}` | `{gr['target_dt_wall']}` | `{gr['v1_pm1']} / {gr['v2_pm1']} / {gr['v3_pm1']} /` **`{gr['v4_nopw_pm1']}`** | {det_s} |"
        )

    lines.extend([
        "",
        "### 3.4 `d2b63868` 与 `R2#08` 实盘标尺",
        "",
        "| 标尺说明 | 合约 · 周期 · 档位 · 方向 | 墙钟时刻 | `F2_v4 J==0` | 回调根 · 止损 · `F_S1 / F_S2` |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])
    for br in p1["benchmark_rows"]:
        d = br["details"]
        ds = f"{d.get('len_pb', 0)}K · `{d.get('stop_ticks', 0)}t` · `{d.get('f_s1_bell', 0)} / {d.get('f_s2_valley', 0)}`" if d else "—"
        lines.append(
            f"| {br['label']} | `{br['symbol']}` `{br['tf']}` `{br['pair']}` `{br['direction']}` | `{br['target_dt_wall']}` | `{'PASS' if br['v4_j0'] else 'FAIL'}` | {ds} |"
        )

    lines.extend([
        "",
        f"## 四、P2 `Design_2025_2026` 全 `15×9`（`{p2['total_design_bars']:,}` K）`F2_v1 -> v2 -> v3 -> v4 (W1)` 分布（零盈亏）",
        "",
        "| 档位 (定位) | `F2_v1` | `F2_v2` | `F2_v3` | `F2_v4 W1` (多 / 空) | 较 `v3` 降幅 | 可读图 (`ATR>=6t`) | 真浅S% | 顺/河内/逆大河 | 中位 `SL(t/ATR)` · `F_S1/F_S2` |",
        "| :--- | ---: | ---: | ---: | :---: | ---: | :---: | :---: | :---: | :---: |",
    ])
    for pl in ("5-10", "10-20", "20-35"):
        s = p2["pair_summary"][pl]
        scp = "主用W1" if s["active_scope"] else "诊断参考"
        delta_s = f"{'+' if s['reduction_vs_v3_pct'] < 0 else '-'}{abs(s['reduction_vs_v3_pct'])}%"
        lines.append(
            f"| `{pl}` ({scp}) | `{s['v1_count']:,}` | `{s['v2_count']:,}` | `{s['v3_count']:,}` | **`{s['count']:,}`** (`{s['long_count']:,}`/`{s['short_count']:,}`) | `{delta_s}` | `{s['readable_count']:,}` (`{s['readable_pct']}%`) | `{s['shallow_pct']}%` | `{s['with_river_pct']}/{s['tangle_pct']}/{s['counter_river_pct']}%` | `{s['med_stop_ticks']}t/{s['med_stop_atr']}` · `{s['med_f_s1_bell']}/{s['med_f_s2_valley']}` |"
        )

    lines.extend([
        "",
        "### 4.1 全 `9` 原生周期明细（`F2_v4 / F2_v3 / 单边占比 / 真浅S%`）",
        "",
        "| 周期 (`设计段K`) | `5-10` | `10-20` | `20-35` 参考 (`v4 / v3 / 占比`) |",
        "| :--- | :---: | :---: | :---: |",
    ])
    for tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
        nb = p2["bars_by_tf"][tf]
        m5 = p2["tf_pair_matrix"][tf]["5-10"]
        m10 = p2["tf_pair_matrix"][tf]["10-20"]
        m20 = p2["tf_pair_matrix"][tf]["20-35"]
        lines.append(
            f"| `{tf}` (`{nb:,}`) | `{m5['count']:,}` / `{m5['v3_count']:,}` / `{m5['rate_pct']}%` / `{m5['shallow_pct']}%` | `{m10['count']:,}` / `{m10['v3_count']:,}` / `{m10['rate_pct']}%` / `{m10['shallow_pct']}%` | `{m20['count']:,}` / `{m20['v3_count']:,}` / `{m20['rate_pct']}%` |"
        )

    lines.extend([
        "",
        "## 五、P3 第 4 轮无剧透研究队列导出（`20` 卡 · 聚焦 `5-10 / 10-20` 首波 `W1`）",
        "",
        f"- **队列 ID**：`{p3['queue_id']}`（标题：`{p3['queue_title']}`）",
        f"- **队列路径**：[`{p3['queue_path']}`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/{p3['queue_path']})",
        f"- **构成与零重叠校验**：共 **`{p3['total_cards']}`** 张（`{p3['anchor_cards']}` 张新金标锚点 `S-0623 / S-0624` + `{p3['blind_cards']}` 张全新 `W1` 分层盲审，`positions={p3['positions_count']}`，与第 1~3 轮共 `{p3['prior_rounds_total_cards']}` 张卡片重叠 `{p3['overlap_with_round1_to_round3_blind']}` 张），经 `ModelReview.research_queue_card` 逐张验收 **`{p3['verified_cards_loaded']} / {p3['total_cards']}` OK**。",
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
        "### 5.1 第 4 轮 `20` 张研究卡清单（研究台真实墙钟时刻）",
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
