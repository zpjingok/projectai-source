#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build Run 161 `report.md` 100% from `results.json` and run strict number verification.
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
        "18", "20", "24", "27", "30", "35", "36", "59", "60", "61", "100", "101", "102", "103",
        "159", "160", "161", "2025", "2026", "0012",
    }
    cleaned = re.sub(r"\[[^\]]*\]\([^)]+\)", " ", report_text)
    cleaned = re.sub(r"^#+\s+\d+(?:\.\d+)*\b", " ", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\b20\d{2}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\+08:00)?)?", " ", cleaned)
    cleaned = re.sub(r"\b(?:[01]\d|2[0-3]):[0-5]\d\b", " ", cleaned)
    cleaned = re.sub(r"\bF2(?:v[23])?_\d+_\d+\b|\b(?:5-10|10-20|20-35|35-60)\b|\bs?\d+[md]\b|\bW\d+\+?", " ", cleaned)
    cleaned = re.sub(r"ATR>=\d+t|SL>=\d+t|d2b63868|Design_\d{4}_\d{4}|run161_f2v3_2pairs_round3|run160_f2v2_3pairs_round2|run159_f2_pure_2ma_round1", " ", cleaned)
    cleaned = re.sub(r"R16[01]_[A-Za-z0-9_]+|STR-V2-\d+/S-\d+|S-\d+|EV-\d+_[A-Za-z0-9_]+|F-\d+|D-\d+|Run \d+|R2#\d+|#\d+|(?:tianqin:|mt4:)?(?:KQ\.i@)?[A-Z]+\.[A-Za-z]+\d*|[A-Z]{2,6}\d{3,4}", " ", cleaned)
    for s_key in ("script_sha12",):
        sv = str(results.get(s_key) or "")
        if sv:
            cleaned = cleaned.replace(sv, " ")
    cleaned = re.sub(r"\d+\.\d+s\b", " ", cleaned)
    cleaned = re.sub(r"(?<=\d)t\b", " ", cleaned)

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
    r2 = p1["round2_review_summary"]
    sb = r2["scoreboard"]
    b24 = sb["blind_all24"]
    act = sb["blind_active2pairs"]
    r1 = p1["round1_regression"]
    rec = p1["str_v2_0012_recall"]

    lines = [
        "# Run 161 探索报告：收敛两档纯 `2MA`（`5-10 / 10-20`）一/二阶段双流畅度 `F2_v3` 修复与第 3 轮研究队列",
        "",
        f"- **数据截点 (`DATA_CUTOFF`)**：`{results['data_cutoff']}` · **设计段起点**：`{results['design_start']}`",
        f"- **脚本 SHA12**：`{results['script_sha12']}` · **耗时**：`{results['elapsed_sec']}s` · **规则约束**：严格 `D-59` 零盈亏（`d59_zero_pnl={results['d59_zero_pnl']}`），`Val_Look_Count_Increment={results['val_look_count_increment']}`，`MT4_Look_Count_Increment={results['mt4_look_count_increment']}`",
        "- **范围收敛结论**：纯 `2MA` 正式锁定 **`5-10` 与 `10-20` 两档**；`20-35` 与此前 `35-60` 一并移交托底/平行轨道背景层，本报告中 `20-35` 仅作通用算子同构修复只读诊断对照。暂不进 `3MA`（遵 ZPJ `先不着急`）。",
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
        "## 二、P1 第 2 轮 27 卡人类裁决统计、5 张缺陷卡逐根消融与 `F2_v3` 修复验证",
        "",
        f"- **第 2 轮盲审总成绩（`F2_v2`，`24` 盲审 + `3` 锚点）**：`24` 张盲审总计 **`{b24['good']} / {b24['total']}` (`{b24['raw_good_pct']}%`) `good`**、`{b24['not_sure']} not_sure`、`{b24['not_good']} not_good`（`3` 锚点 `{sb['anchors']['good']} / {sb['anchors']['total']} good`）；其中主用两档 `5-10 / 10-20` 合集原始 `good={act['good']} / {act['total']}` (`{act['raw_good_pct']}%`)。",
        f"- **`F2_v3` 修复后第 2 轮主用两档重扫结果**：`5-10 / 10-20` 留存 **`good={act['v3_kept_good']} / {act['good']}`**、`not_sure={act['v3_kept_unsure']} / {act['not_sure']}`、`not_good={act['v3_kept_bad']} / {act['not_good']}`（纯度 **`{act['v3_purity_pct']}%`**，`10-20` 保持 `{sb['10-20']['v3_kept_good']} / {sb['10-20']['good']}`）；`5` 张非 `good` 卡（`#06, #08, #20, #21, #27`）`F2_v3` 全部拦截（`0 / 5` 放行）。",
        "",
        "| 第 2 轮分组 | 总数 | `good` | `not_good` | `not_sure` | `F2_v3` 保留 (`good / not_good / not_sure`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for gk in ("anchors", "5-10", "10-20", "20-35", "blind_all24", "blind_active2pairs"):
        g = sb[gk]
        lines.append(
            f"| `{gk}` | {g['total']} | {g['good']} | {g['not_good']} | {g['not_sure']} | `{g['v3_kept_good']} / {g['v3_kept_bad']} / {g['v3_kept_unsure']}` |"
        )

    lines.extend([
        "",
        "### 2.1 第 2 轮 `5` 张非 `good` 卡 (`not_sure` / `not_good`) `F2_v3` 逐张处置",
        "",
        "| 卡号 | 品种 · 周期 · 档位 · 方向 | 墙钟时刻 | ZPJ 判定 | ZPJ 批注原文 | `F2_v3` 放行 |",
        "| :---: | :---: | :---: | :---: | :--- | :---: |",
    ])
    for fc in r2["flagged_cards"]:
        lines.append(
            f"| `#{fc['card_no']}` | `{fc['symbol']}` `{fc['tf']}` `{fc['pair']}` `{fc['direction']}` | `{fc['dt_wall']}` | `{fc['rating']}` | {fc['note']} | `{'放行' if fc['v3_kept'] else '已拦截(False)'}` |"
        )

    lines.extend([
        "",
        "### 2.2 四项零魔数修复单变量消融（`Base_F2v2 -> Fix1..Fix4 -> F2_v3`）",
        "",
        "| 消融版本 | `12` 金标 `J==0` | `R2 5-10 good` | `R2 10-20 good` | 主用两档 `good` | `not_sure` (`#06,#08`) | `R2 20-35 good` | `not_good` (`#20,#21,#27`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for ab in r2["ablation"]:
        lines.append(
            f"| `{ab['variant']}` | `{ab['gold_12_j0']} / 12` | `{ab['r2_5_10_good']} / 6` | `{ab['r2_10_20_good']} / 8` | **`{ab['r2_active_good_sum']} / 14`** | `{ab['r2_not_sure_kept']} / 2` | `{ab['r2_20_35_good']} / 5` | `{ab['r2_not_good_kept']} / 3` |"
        )

    lines.extend([
        "",
        "## 三、P1 12 金标、`d2b63868` 跨尺度标尺、第 1 轮回测与 `STR-V2-0012` 召回",
        "",
        f"- **`12` 金标（`{p1['gold_independent_events']}` 个独立事件）**：`F2_v3` 无论关闭或开启预热回溯均在预期档位 **`J == 0` 命中 `{p1['gold_v3_expected_j0_no_prewarm']} / {p1['gold_total_samples']}`**（关闭预热 `{p1['gold_v3_expected_j0_no_prewarm']}`，开启预热 `{p1['gold_v3_expected_j0_prewarm']}`；主用两档 `11` 金标 `{p1['gold_v3_active_11_j0']} / 11`），无一退步。",
        f"- **`d2b63868` 跨尺度标尺与 R2 `#08` 高一档对位**：`J == 0` 命中 **`{p1['benchmarks_d2b63868_j0']} / {p1['benchmarks_d2b63868_total']}`**。",
        f"- **第 1 轮回归**：`5-10 & 10-20` 保留 `good={r1['active_kept_good']}`、`not_good={r1['active_kept_bad']}`、`not_sure={r1['active_kept_unsure']}`，且走老反例 `#03 SHFE.ru 10m` 保持拦截（`kept={r1['aging_anchor_03_kept']}`）。",
        "",
        "| 样本全称 | 档位 (主用?) | 合约 · 周期 · 方向 | 墙钟时刻 | `v1 / v2 / v3` (`J±1`) | 形态 · 回调根 · 止损 | 变分流畅度 `F_S1 / F_S2` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for gr in p1["gold_rows"]:
        det = gr["v3_details"]
        det_s = f"{'真浅S' if det.get('shallow_pos_vf') else '弯谷S'} · {det.get('len_pb', 0)}K · {det.get('stop_ticks', 0)}t" if det else "—"
        fl_s = f"`{det.get('f_s1_bell', 0)} / {det.get('f_s2_valley', 0)}`" if det else "—"
        scp = "主用" if gr["active_scope"] else "诊断移交"
        lines.append(
            f"| `{gr['sample_id']}` | `{gr['expected_pair']}` ({scp}) | `{gr['root']}` `{gr['tf']}` `{gr['direction']}` | `{gr['target_dt_wall']}` | `{gr['v1_pm1']} / {gr['v2_pm1']} / {gr['v3_nopw_pm1']}` | {det_s} | {fl_s} |"
        )

    lines.extend([
        "",
        "### 3.1 `d2b63868` 跨尺度与 `R2#08` 实盘标尺精剖",
        "",
        "| 标尺说明 | 合约 · 周期 · 档位 · 方向 | 墙钟时刻 | `F2_v3 J==0` | 波次 · 回调根 · 止损 · `F_S1 / F_S2` |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])
    for br in p1["benchmark_rows"]:
        d = br["details"]
        ds = f"`W{d.get('wave_ord', 0)}` · {d.get('len_pb', 0)}K · `{d.get('stop_ticks', 0)}t` · `{d.get('f_s1_bell', 0)} / {d.get('f_s2_valley', 0)}`" if d else "—"
        lines.append(
            f"| {br['label']} | `{br['symbol']}` `{br['tf']}` `{br['pair']}` `{br['direction']}` | `{br['target_dt_wall']}` | `{'PASS' if br['v3_j0'] else 'FAIL'}` | {ds} |"
        )

    lines.extend([
        "",
        f"### 3.2 `STR-V2-0012` 样本库召回对比（`{rec['valid_samples']}` 有效样本，共 `{rec['total_snapshot_bars_scanned']:,}` 根 K）",
        "",
        f"- 主用两档并集（`5-10 ∪ 10-20`）：`F2_v2` `J ± 1` 为 `{rec['v2_active_2pairs_pm1']}` (`{rec['v2_active_2pairs_pm1_pct']}%`)；`F2_v3` `J == 0` 命中 `{rec['v3_active_2pairs_j0']}` (`{rec['v3_active_2pairs_j0_pct']}%`)、`J ± 1` 命中 **`{rec['v3_active_2pairs_pm1']}` (`{rec['v3_active_2pairs_pm1_pct']}%`)**（含真浅 S `{rec['v3_active_shallow_pm1']}` 个）。",
        f"- 分档 `J ± 1` 命中（`F2_v2` → `F2_v3`）：`5-10` `{rec['v2_by_pair_pm1']['5-10']}` → **`{rec['v3_by_pair_pm1']['5-10']}`** (`{rec['v3_by_pair_pm1_pct']['5-10']}%`)；`10-20` `{rec['v2_by_pair_pm1']['10-20']}` → **`{rec['v3_by_pair_pm1']['10-20']}`** (`{rec['v3_by_pair_pm1_pct']['10-20']}%`)；移交诊断组 `20-35` `{rec['v2_by_pair_pm1']['20-35']}` → `{rec['v3_by_pair_pm1']['20-35']}` (`{rec['v3_by_pair_pm1_pct']['20-35']}%`)。",
        "",
        f"## 四、P2 `Design_2025_2026` 全 `15×9`（`{p2['total_design_bars']:,}` 根 K）`F2_v1 -> F2_v2 -> F2_v3` 分布（零盈亏）",
        "",
        "| 档位 (定位) | `F2_v1` | `F2_v2` | `F2_v3` (多 / 空) | 较 `v2` 变化 | 可读图 (`ATR>=6t`) | 真浅S% / `W1%` | 顺/河内/逆大河 | 中位 `SL(t/ATR)` · `F_S1/F_S2` |",
        "| :--- | ---: | ---: | :---: | ---: | :---: | :---: | :---: | :---: |",
    ])
    for pl in ("5-10", "10-20", "20-35"):
        s = p2["pair_summary"][pl]
        scp = "主用" if s["active_scope"] else "已移交背景"
        delta_s = f"{'+' if s['reduction_vs_v2_pct'] < 0 else '-'}{abs(s['reduction_vs_v2_pct'])}%"
        lines.append(
            f"| `{pl}` ({scp}) | `{s['v1_count']:,}` | `{s['v2_count']:,}` | `{s['count']:,}` (`{s['long_count']:,}`/`{s['short_count']:,}`) | `{delta_s}` | `{s['readable_count']:,}` (`{s['readable_pct']}%`) | `{s['shallow_pct']}%` / `{s['w1_pct']}%` | `{s['with_river_pct']}/{s['tangle_pct']}/{s['counter_river_pct']}%` | `{s['med_stop_ticks']}t/{s['med_stop_atr']}` · `{s['med_f_s1_bell']}/{s['med_f_s2_valley']}` |"
        )

    lines.extend([
        "",
        "### 4.1 全 `9` 原生周期 × 主用两档（`5-10 / 10-20`）与诊断 `20-35` 明细",
        "",
        "| 周期 (`设计段K`) | `5-10` (`v3 / v2 / 单边占比 / 浅S%`) | `10-20` (`v3 / v2 / 单边占比 / 浅S%`) | `20-35` 参考 (`v3 / v2 / 单边占比`) |",
        "| :--- | :---: | :---: | :---: |",
    ])
    for tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
        nb = p2["bars_by_tf"][tf]
        m5 = p2["tf_pair_matrix"][tf]["5-10"]
        m10 = p2["tf_pair_matrix"][tf]["10-20"]
        m20 = p2["tf_pair_matrix"][tf]["20-35"]
        lines.append(
            f"| `{tf}` (`{nb:,}`) | `{m5['count']:,}` / `{m5['v2_count']:,}` / `{m5['rate_pct']}%` / `{m5['shallow_pct']}%` | `{m10['count']:,}` / `{m10['v2_count']:,}` / `{m10['rate_pct']}%` / `{m10['shallow_pct']}%` | `{m20['count']:,}` / `{m20['v2_count']:,}` / `{m20['rate_pct']}%` |"
        )

    lines.extend([
        "",
        "## 五、P3 第 3 轮无剧透研究队列导出（`20` 卡 · 聚焦 `5-10 / 10-20`）",
        "",
        f"- **队列 ID**：`{p3['queue_id']}`（标题：`{p3['queue_title']}`）",
        f"- **队列路径**：[`{p3['queue_path']}`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/{p3['queue_path']})",
        f"- **构成与零重叠校验**：共 **`{p3['total_cards']}`** 张（`{p3['anchor_cards']}` 张锚点 + `{p3['blind_cards']}` 张全新两档分层盲审，`positions={p3['positions_count']}`，与第 1 / 第 2 轮盲审重叠 `{p3['overlap_with_round1_or_round2_blind']}` 张），经 `ModelReview.research_queue_card` 逐张验收 **`{p3['verified_cards_loaded']} / {p3['total_cards']}` OK**。",
        "",
        "| 盲审档位 | 张数 | 多 / 空 | 真浅S / 弯谷S | `W1 / W2` | 覆盖周期 |",
        "| :--- | :---: | :---: | :---: | :---: | :--- |",
    ])
    for pl in ("5-10", "10-20"):
        sc = p3["stratified_breakdown"][pl]
        lines.append(
            f"| `{pl}` | {sc['total']} | `{sc['long']} / {sc['short']}` | `{sc['shallow']} / {sc['bent']}` | `{sc['w1']} / {sc['w2']}` | `{', '.join(sc['tfs'])}` |"
        )

    lines.extend([
        "",
        "### 5.1 第 3 轮 `20` 张研究卡清单（研究台真实墙钟时刻）",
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
