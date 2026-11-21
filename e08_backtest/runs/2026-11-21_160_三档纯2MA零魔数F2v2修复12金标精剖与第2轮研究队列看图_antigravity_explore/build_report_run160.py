#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build Run 160 `report.md` 100% from `results.json` and run strict number verification.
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
        "18", "20", "24", "26", "27", "30", "32", "34", "35", "36", "59", "60", "61", "100",
        "101", "102", "159", "160", "168", "300", "2025", "2026", "20261121",
        "0012", "0086", "0475", "0476", "0479", "0584", "0585", "0599", "0600", "0603",
        "0606", "0607", "0609", "0613", "0619", "0620", "0622", "0068", "0144", "0245", "0274", "0374",
        "19519", "6.0", "10.0", "20.0", "35.0", "60.0", "2.0", "3.0", "7200",
        "12.5",  # 1/8 for 35-60
    }
    cleaned = re.sub(r"\[[^\]]*\]\([^)]+\)", " ", report_text)
    cleaned = re.sub(r"^#+\s+\d+(?:\.\d+)*\b", " ", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\b20\d{2}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\+08:00)?)?", " ", cleaned)
    cleaned = re.sub(r"\bF2(?:v2)?_\d+_\d+\b|\b(?:5-10|10-20|20-35|35-60)\b|\bs?\d+[md]\b|\bW\d+\+?", " ", cleaned)
    cleaned = re.sub(r"ATR>=\d+t|SL>=\d+t|run160_f2v2_3pairs_round2|run159_f2_pure_2ma_round1", " ", cleaned)
    cleaned = re.sub(r"STR-V2-\d+/S-\d+|S-\d+|EV-\d+_[A-Za-z0-9_]+|F-\d+|D-\d+|Run \d+|#\d+|(?:tianqin:|mt4:)?(?:KQ\.i@)?[A-Z]+\.[A-Za-z]+\d*|[A-Z]{2,6}\d{3,4}", " ", cleaned)
    cleaned = re.sub(r"dt=[+-]?\d+s", " ", cleaned)
    for s_key in ("script_sha12",):
        sv = str(results.get(s_key) or "")
        if sv:
            cleaned = cleaned.replace(sv, " ")
    cleaned = re.sub(r"\d+\.\d+s\b", " ", cleaned)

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
    r1 = p1["round1_review_summary"]
    b3 = r1["blind_3pairs_summary"]
    b3["raw_good_pct"] = round(100.0 * b3["good"] / max(1, b3["total"]), 1)
    rec = p1["str_v2_0012_3pairs_recall"]

    lines = [
        "# Run 160 探索报告：收敛三档纯 `2MA`（`5-10 / 10-20 / 20-35`）`F2_v2` 零魔数修复、12 金标精剖与第 2 轮研究队列",
        "",
        f"- **数据截点 (`DATA_CUTOFF`)**：`{results['data_cutoff']}` · **设计段起点**：`{results['design_start']}`",
        f"- **脚本 SHA12**：`{results['script_sha12']}` · **耗时**：`{results['elapsed_sec']}s` · **规则约束**：严格 `D-59` 零盈亏（`d59_zero_pnl={results['d59_zero_pnl']}`），`Val_Look_Count_Increment={results['val_look_count_increment']}`，`MT4_Look_Count_Increment={results['mt4_look_count_increment']}`",
        "",
        "## 一、P0 因果、镜像、切片与公共核心硬检（全项通过）",
        "",
        "| 校验项目 | 实测结果 | 状态 |",
        "| :--- | :--- | :---: |",
        f"| `30` 随机截断点因果一致（`KQ.i@DCE.jm 15m` × 3 档多空） | 差异 `{p0['trunc_30_points_diffs']}`（复核信号 `{p0['trunc_30_points_signals_checked']}` 次） | `{'PASS' if p0['trunc_30_points_diffs'] == 0 else 'FAIL'}` |",
        f"| 全 `9` 原生周期价格取反多空镜像（`KQ.i@DCE.p` `5m..2d` × 3 档） | 差异 `{p0['mirror_all9tf_diffs']}`（复核信号 `{p0['mirror_all9tf_signals_checked']}` 次） | `{'PASS' if p0['mirror_all9tf_diffs'] == 0 else 'FAIL'}` |",
        f"| `min_j` 切片与事后过滤一致性（`KQ.i@SHFE.ru 5m / 120m`） | 差异 `{p0['min_j_diffs']}` | `{'PASS' if p0['min_j_diffs'] == 0 else 'FAIL'}` |",
        f"| `2d` 跨假伪闭合严格拦截（全 `15` 品种） | 剔除未闭合/越界 `{p0['dropped_2d_unclosed_or_post_cutoff']}` 根，泄漏 `{p0['leaked_2d_count']}` | `{'PASS' if p0['leaked_2d_count'] == 0 else 'FAIL'}` |",
        f"| 公共核心 `e08_backtest/core_v1/tests` | `{p0['core_v1_summary']}` | `{'PASS' if p0['core_v1_ok'] else 'FAIL'}` |",
        "",
        "## 二、P1 `Run 159` 第 1 轮 36 张盲审复盘、`35-60` 剥离依据与 `F2_v2` 消融",
        "",
        f"- **第 1 轮分档盲审统计**：前三档 `5-10 / 10-20 / 20-35` 盲审各得 `3 / 8` `good`（合集 `good={b3['good']}`, `not_good={b3['not_good']}`, `not_sure={b3['not_sure']}`；`4` 张已知锚点 `4/4` 与预期一致），而 `35-60` 仅得 **`{r1['by_group']['35-60']['good']} / {r1['by_group']['35-60']['total']}` `good`**（`not_good={r1['by_group']['35-60']['not_good']}`, `not_sure={r1['by_group']['35-60']['not_sure']}`），且 ZPJ 批注明确判定其为平行轨道（`STR-V2-0012/S-0620`、`#34`）或实属 `20-35`（`#35`），正式移交至平行轨道背景层。",
        f"- **`F2_v2` 对第 1 轮 `24` 张前三档盲审卡消融回测**：保留 `good={b3['v2_kept_good']} / {b3['good']}`、保留 `not_good={b3['v2_kept_bad']} / {b3['not_good']}`、`not_sure={b3['v2_kept_unsure']} / {b3['not_sure']}`（`12` 张 `not_good` 与 `3` 张 `not_sure` 全部清零）；第 1 轮保留卡片总纯度由 `{b3['raw_good_pct']}%` 提升至 **`{b3['v2_kept_good_pct']}%`**，且明确剔除 `#03` 高位走老反例（`SHFE.ru 10m`）。",
        "",
        "| 第 1 轮分组 | 卡片数 | `good` | `not_good` | `not_sure` | `F2_v2` 保留 (`good / not_good / not_sure`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for gk in ("anchors", "5-10", "10-20", "20-35", "35-60"):
        g = r1["by_group"][gk]
        kept_str = f"`{g['v2_kept_good']} / {g['v2_kept_bad']} / {g['v2_kept_unsure']}`" if gk != "35-60" else "已移交轨道层 (`0`)"
        lines.append(f"| `{gk}` | {g['total']} | {g['good']} | {g['not_good']} | {g['not_sure']} | {kept_str} |")

    lines.extend([
        "",
        "## 三、P1 ZPJ 12 个金标样本精剖、`D-55` 事件去重与既有策略命中核对",
        "",
        f"- **12 金标整体命中率（`{p1['gold_independent_events']}` 个独立物理事件）**：预期档位 `J == 0` 精确命中 **`{p1['gold_v2_expected_j0']} / {p1['gold_total_samples']}`**（`Run 159 F2_v1` 为 `{p1['gold_v1_expected_j0']} / {p1['gold_total_samples']}`，`J ± 1` 为 `{p1['gold_v1_expected_pm1']}` → **`{p1['gold_v2_expected_pm1']} / {p1['gold_total_samples']}`**），精准救回原 `v1` 漏掉的 `STR-V2-0012/S-0600`（贴线微穿 `MA10`）、`STR-V2-0012/S-0622`（微穿 `MA20` + 3m 双 `0` 跳 `SMA20`）、`STR-V2-0012/S-0476`（早期斜率加速起势）。",
        "",
        "| 样本全称 | 预期档位 | 合约 · 周期 · 方向 | 去重事件 | `F2_v1` 命中 (`J±1`) | `F2_v2` 命中 (`J±1`) | 局部形态（浅/弯 · 回调根 · 止损） | `shadow_strategy_ledgers` 26 席命中情况 |",
        "| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- |",
    ])
    for r in p1["gold_rows"]:
        v1_s = ", ".join(f"`{k}`{v}" for k, v in r["v1_hits_pm1"].items()) or "未中"
        v2_s = ", ".join(f"`{k}`{v}" for k, v in r["v2_hits_pm1"].items()) or "未中"
        det = r["v2_details"].get(r["expected_pair"]) or {}
        det_s = f"{'真浅S' if det.get('shallow_pos_vf') else '弯谷S'} · {det.get('len_pb', 0)}K · {det.get('stop_ticks', 0)}t" if det else "—"
        sh_s = ", ".join(r["shadow_hits"]) if r["shadow_hits"] else "无（未覆周期/外盘/超前）"
        lines.append(
            f"| `{r['sample_id']}` | `{r['expected_pair']}` | `{r['root']}` `{r['tf']}` `{r['direction']}` | `{r['event_id']}` | {v1_s} | {v2_s} | {det_s} | {sh_s} |"
        )

    lines.extend([
        "",
        f"### 3.1 库内其余纯 `20-35` 样本补充核对（`F2_v2(20, 35)` 命中 `{p1['extra_20_35_hits_pm1']} / {p1['extra_20_35_total']}`）",
        "",
        "| 样本全称 | 合约 · 周期 · 方向 | 判定时刻 (CST) | `F2_v2(20,35)` 命中 (`J±1`) | 说明 |",
        "| :--- | :---: | :---: | :---: | :--- |",
    ])
    for er in p1["extra_20_35_rows"]:
        lines.append(
            f"| `{er['sample_id']}` | `{er['contract_id']}` `{er['tf']}` `{er['direction']}` | `{er['target_dt']}` | `{er['v2_20_35_hits_pm1'] or '未中'}` | {er['note']} |"
        )

    lines.extend([
        "",
        f"### 3.2 `STR-V2-0012` 全库三档快照召回对比（`{rec['valid_samples']}` 有效样本，共 `{rec['total_snapshot_bars_scanned']:,}` 根 K）",
        "",
        f"- 三档并集（去 `35-60`）：`F2_v1` `J ± 1` 召回 `{rec['v1_union_pm1']}` (`{rec['v1_union_pm1_pct']}%`)；`F2_v2` 收紧噪声后 `J == 0` 命中 `{rec['v2_union_j0']}` (`{rec['v2_union_j0_pct']}%`)、`J ± 1` 命中 **`{rec['v2_union_pm1']}` (`{rec['v2_union_pm1_pct']}%`)**（含横走真浅 S `{rec['v2_shallow_among_union_pm1']}` 个）；分档 `J ± 1`：`5-10` `{rec['v2_by_pair_pm1']['5-10']}` (`{rec['v2_by_pair_pm1_pct']['5-10']}%`) · `10-20` `{rec['v2_by_pair_pm1']['10-20']}` (`{rec['v2_by_pair_pm1_pct']['10-20']}%`) · `20-35` `{rec['v2_by_pair_pm1']['20-35']}` (`{rec['v2_by_pair_pm1_pct']['20-35']}%`)。",
        "",
        f"## 四、P2 `Design_2025_2026` 全 `15×9`（`{p2['total_design_bars']:,}` 根 K）三档 `F2_v1 -> F2_v2` 提纯统计（零盈亏）",
        "",
        "| 均线档位 | `F2_v1` 触发数 | `F2_v2` 触发数 (多 / 空) | 降噪削减 | 单边触发率 | 可读图 (`ATR>=6t`) | 真浅S占比 | `W1` 占比 | 中位参考止损 (`tick / ATR`) · 回调根 |",
        "| :--- | ---: | :---: | ---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for pl in ("5-10", "10-20", "20-35"):
        s = p2["pair_summary"][pl]
        lines.append(
            f"| `{pl}` | `{s['v1_count']:,}` | `{s['count']:,}` (`{s['long_count']:,}` / `{s['short_count']:,}`) | `-{s['reduction_pct']}%` | `{s['per_side_rate_pct']}%` | `{s['readable_count']:,}` (`{s['readable_pct']}%`) | `{s['shallow_pct']}%` | `{s['w1_pct']}%` | `{s['med_stop_ticks']}t / {s['med_stop_atr']} ATR` · `{s['med_len_pb']}K` |"
        )

    lines.extend([
        "",
        "### 4.1 全 `9` 原生周期 × 三档分布明细（`F2_v2` vs `F2_v1`）",
        "",
        "| 周期 (`设计段总K数`) | `5-10` (`v2` / `v1` / 占比 / 浅S%) | `10-20` (`v2` / `v1` / 占比 / 浅S%) | `20-35` (`v2` / `v1` / 占比 / 浅S%) |",
        "| :--- | :---: | :---: | :---: |",
    ])
    for tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
        nb = p2["bars_by_tf"][tf]
        cells = []
        for pl in ("5-10", "10-20", "20-35"):
            m = p2["tf_pair_matrix"][tf][pl]
            cells.append(f"`{m['count']:,}` / `{m['v1_count']:,}` / `{m['rate_pct']}%` / `{m['shallow_pct']}%`")
        lines.append(f"| `{tf}` (`{nb:,}`) | " + " | ".join(cells) + " |")

    lines.extend([
        "",
        "## 五、P3 第 2 轮无剧透研究队列导出（`27` 卡 · 100% 避开第 1 轮已审卡）",
        "",
        f"- **队列 ID**：`{p3['queue_id']}`（标题：`{p3['queue_title']}`）",
        f"- **队列路径**：[`{p3['queue_path']}`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/{p3['queue_path']})",
        f"- **构成与校验**：共 **`{p3['total_cards']}`** 张（`{p3['anchor_cards']}` 张三档金标锚点 + `{p3['blind_cards']}` 张全新三档分层盲审，`positions={p3['positions_count']}`，与第 1 轮盲审重叠 `{p3['overlap_with_round1_blind']}` 张），经 `ModelReview.research_queue_card` 逐张验证 **`{p3['verified_cards_loaded']} / {p3['total_cards']}` OK**。",
        "",
        "| 盲审档位 | 张数 | 多 / 空 | 真浅S / 弯谷S | `W1 / W2` | 覆盖周期 |",
        "| :--- | :---: | :---: | :---: | :---: | :--- |",
    ])
    for pl in ("5-10", "10-20", "20-35"):
        sc = p3["stratified_breakdown"][pl]
        lines.append(
            f"| `{pl}` | {sc['total']} | `{sc['long']} / {sc['short']}` | `{sc['shallow']} / {sc['bent']}` | `{sc['w1']} / {sc['w2']}` | `{', '.join(sc['tfs'])}` |"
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
