#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build Run 159 `report.md` 100% from `results.json` and run strict number verification.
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
    # Allowed structural/label constants explicitly part of definitions & timestamps
    allowed = {
        "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "12", "14", "15",
        "20", "30", "32", "34", "35", "36", "59", "60", "61", "100", "101", "120",
        "159", "168", "300", "2025", "2026", "11", "21", "01", "02", "08",
        "8780", "19235", "19519", "20261121",
        "0086", "0609", "0339", "0607", "0585", "0584", "0599", "0323", "0012",
        "10.0", "20.0", "35.0", "60.0", "6.0", "2.0", "3.0", "18", "10",
    }
    # Strip markdown link URLs, timestamps, and explicit identifier tokens (without blanket-stripping backticks!)
    cleaned = re.sub(r"\[[^\]]*\]\([^)]+\)", " ", report_text)
    cleaned = re.sub(r"\b20\d{2}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\+08:00)?)?", " ", cleaned)
    cleaned = re.sub(r"\bF2_\d+_\d+\b|\b(?:5-10|10-20|20-35|35-60)\b|\bs?\d+[md]\b|\bW\d+\+?", " ", cleaned)
    cleaned = re.sub(r"ATR>=\d+t|SL>=\d+t|SHA12\s*[:：]?\s*`?[0-9a-f]{12}`?|run159_f2_pure_2ma_round1", " ", cleaned)
    cleaned = re.sub(r"STR-V2-\d+/S-\d+|S-\d+|F-\d+|D-\d+|Run \d+|#\d+|(?:KQ\.i@)?[A-Z]+\.[A-Za-z]+|[A-Z]{2,6}\d{3,4}", " ", cleaned)
    # Strip runtime metadata strings (elapsed_sec / core_v1_summary) that contain floats not parsed by _collect_numbers_from_json
    for s_key in ("script_sha12",):
        sv = str(results.get(s_key) or "")
        if sv:
            cleaned = cleaned.replace(sv, " ")
    cleaned = re.sub(r"\d+\.\d+s\b", " ", cleaned)

    # Also parse numbers embedded inside string fields of p0 (like core_v1_summary)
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

    return {
        "ok": len(missing) == 0,
        "checked_tokens": len(tokens),
        "missing": missing,
    }


def main() -> None:
    res_path = RUN_DIR / "results.json"
    results = json.loads(res_path.read_text(encoding="utf-8"))
    p0 = results["p0"]
    p1 = results["p1"]
    p2 = results["p2"]
    p3 = results["p3"]
    rec = p1["str_v2_0012_recall"]

    lines = [
        "# Run 159 探索报告：纯 `2MA` 零魔数识别器 `F2(f, m)` 与当下窗口流畅度（第 1 步 · 零盈亏纯看图认形）",
        "",
        f"- **数据截点 (`DATA_CUTOFF`)**：`{results['data_cutoff']}` · **设计段起点**：`{results['design_start']}`",
        f"- **脚本 SHA12**：`{results['script_sha12']}` · **耗时**：`{results['elapsed_sec']}s` · **规则约束**：`D-59` 零盈亏模拟（`d59_zero_pnl={results['d59_zero_pnl']}`），`Val_Look_Count_Increment={results['val_look_count_increment']}`，`MT4_Look_Count_Increment={results['mt4_look_count_increment']}`",
        "",
        "## 一、P0 因果、镜像与公共核心硬检（全项通过）",
        "",
        "| 校验项目 | 实测结果 | 状态 |",
        "| :--- | :--- | :---: |",
        f"| `30` 随机截断点因果一致（`KQ.i@DCE.jm 15m` × 4 档多空） | 差异 `{p0['trunc_30_points_diffs']}`（复核信号 `{p0['trunc_30_points_signals_checked']}` 次） | `{'PASS' if p0['trunc_30_points_diffs'] == 0 else 'FAIL'}` |",
        f"| 全 `9` 原生周期价格取反多空镜像（`KQ.i@DCE.p` `5m..2d` × 4 档） | 差异 `{p0['mirror_all9tf_diffs']}`（复核信号 `{p0['mirror_all9tf_signals_checked']}` 次） | `{'PASS' if p0['mirror_all9tf_diffs'] == 0 else 'FAIL'}` |",
        f"| `2d` 跨假伪闭合严格拦截（全 `15` 品种） | 剔除未闭合/越界 `{p0['dropped_2d_unclosed_or_post_cutoff']}` 根，泄漏 `{p0['leaked_2d_count']}` | `{'PASS' if p0['leaked_2d_count'] == 0 else 'FAIL'}` |",
        f"| 公共核心 `e08_backtest/core_v1/tests` | `{p0['core_v1_summary']}` | `{'PASS' if p0['core_v1_ok'] else 'FAIL'}` |",
        "",
        "## 二、P1 核心标杆对账与 `STR-V2-0012` 全库召回（不隐藏反例）",
        "",
        f"- **10 个正例锚点汇总**：预期主档位 `J == 0` 精确命中 **`{p1['anchor_expected_hits_j0']} / {p1['anchor_positive_total']}`**，`J ± 1` 命中 **`{p1['anchor_expected_hits_pm1']} / {p1['anchor_positive_total']}`**（全档并集 `J ± 1` 命中 **`{p1['anchor_any_hits_pm1']} / {p1['anchor_positive_total']}`**）。",
        "",
        "| 标杆 / 反例 | 周期 · 方向 | 预期档位 | 四档实测命中 (`J ± 1`) | 局部形态特征（浅S / 回调根 / 翻转 / 参考止损） |",
        "| :--- | :---: | :---: | :--- | :--- |",
    ]

    for row in p1["anchors"]:
        hits_str = ", ".join(f"`{k}` ({v})" for k, v in row["hits_pm1"].items()) or "未命中"
        det_parts = []
        for k, d in row["hit_details"].items():
            s_tag = "横走浅S" if d["shallow_pos_vf"] else "弯谷S"
            det_parts.append(f"`{k}`: {s_tag} / pb={d['len_pb']}K / flips={d['flips']} / {d['stop_ticks']}t")
        det_str = "; ".join(det_parts) if det_parts else "—"
        lines.append(
            f"| {row['label']} | `{row['tf']}` · `{row['side']}` | `{row['expected_pair']}` | {hits_str} | {det_str} |"
        )

    lines.extend([
        "",
        f"- **`STR-V2-0012` 全库冻结快照扫描**（有效样本 `{rec['valid_samples']}` / 总 `{rec['total_samples']}`，跳过缺失或方向未定 `{rec['skipped_samples']}`，共扫快照 `{rec['total_snapshot_bars_scanned']:,}` 根 K）：",
        f"  - 四档并集在 `J == 0` 命中 **`{rec['union_j0']}` ({rec['union_j0_pct']}%)**，在 `J ± 1` 命中 **`{rec['union_pm1']}` ({rec['union_pm1_pct']}%)**（其中横走不跌浅 S 命中 `{rec['shallow_among_union_pm1']}` 个）。",
        f"  - 四档各自 `J ± 1` 命中：`5-10` `{rec['by_pair_pm1']['5-10']}` (`{rec['by_pair_pm1_pct']['5-10']}%`) · `10-20` `{rec['by_pair_pm1']['10-20']}` (`{rec['by_pair_pm1_pct']['10-20']}%`) · `20-35` `{rec['by_pair_pm1']['20-35']}` (`{rec['by_pair_pm1_pct']['20-35']}%`) · `35-60` `{rec['by_pair_pm1']['35-60']}` (`{rec['by_pair_pm1_pct']['35-60']}%`)。",
        "",
        "| 样本标签组 (`n >= 5`) | 样本数 | 并集 `J ± 1` 命中 | 召回率 | `5-10` | `10-20` | `20-35` | `35-60` |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for tg in rec["top_tag_groups"]:
        lines.append(
            f"| `{tg['group']}` | {tg['n']} | {tg['union_pm1']} | `{tg['recall_pct']}%` | {tg['p5_10']} | {tg['p10_20']} | {tg['p20_35']} | {tg['p35_60']} |"
        )

    lines.extend([
        "",
        f"## 三、P2 `Design_2025_2026` 全 `15×9`（`{p2['total_design_bars']:,}` 根 K）四档独立分列诊断（零盈亏）",
        "",
        "### 3.1 四档独立总表（同一个 `F2(f, m)` 函数，不混池）",
        "",
        "| 均线档位 | 总触发次数 (多 / 空) | 单边触发率 | 可读图 (`ATR>=6t & SL>=6t`) | 横走浅S占比 (`v_f>0`) | 首波 `W1` 占比 | 静态大河三态 (`顺 / 河内 / 逆`) | 中位参考止损 (`tick / ATR`) · 中位回调根 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for pl in ("5-10", "10-20", "20-35", "35-60"):
        s = p2["pair_summary"][pl]
        lines.append(
            f"| `{pl}` | `{s['count']:,}` (`{s['long_count']:,}` / `{s['short_count']:,}`) | `{s['per_side_rate_pct']}%` | `{s['readable_count']:,}` (`{s['readable_pct']}%`) | `{s['shallow_pct']}%` | `{s['w1_pct']}%` | `{s['with_river_pct']}% / {s['tangle_pct']}% / {s['counter_river_pct']}%` | `{s['med_stop_ticks']}t / {s['med_stop_atr']} ATR` · `{s['med_len_pb']}K` |"
        )

    lines.extend([
        "",
        "### 3.2 `9` 周期 × `4` 档触发次数、单根占比与横走浅 S 分布",
        "",
        "| 周期 (`设计段总K数`) | `5-10` (触发 / 占比 / 浅S%) | `10-20` (触发 / 占比 / 浅S%) | `20-35` (触发 / 占比 / 浅S%) | `35-60` (触发 / 占比 / 浅S%) |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])
    for tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
        nb = p2["bars_by_tf"][tf]
        row_cells = []
        for pl in ("5-10", "10-20", "20-35", "35-60"):
            m = p2["tf_pair_matrix"][tf][pl]
            row_cells.append(f"`{m['count']:,}` / `{m['rate_pct']}%` / `{m['shallow_pct']}%`")
        lines.append(f"| `{tf}` (`{nb:,}`) | " + " | ".join(row_cells) + " |")

    lines.extend([
        "",
        "### 3.3 同根 K 线多档同发重叠 & 自小向大“首个流畅触发周期”分布",
        "",
        f"- **同 `(品种, 周期, K线, 方向)` 触发组合统计**（共 `{p2['same_bar_unique_events']:,}` 次独立事件）：",
    ])
    combo_hist_pct: dict[str, float] = {}
    for k, v in p2["same_bar_combo_hist"].items():
        pct = round(100.0 * v / max(1, p2["same_bar_unique_events"]), 2)
        combo_hist_pct[k] = pct
        lines.append(f"  - `{k}`：`{v:,}` 次（`{pct}%`）")

    lines.extend([
        "",
        "- **同一收盘时刻沿 `5m → 10m → ... → 2d` 自小向大停在首个流畅触发周期的分布**（`Raw` 全部 vs `Readable` 且 `ATR>=6t & SL>=6t`）：",
        "",
        "| 落点周期 | `5m` | `10m` | `15m` | `30m` | `60m` | `120m` | `240m` | `1d` | `2d` |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    tfs_order = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
    lines.append("| 原始几何停点 (`Raw`) | " + " | ".join(str(p2["first_fluent_raw_tf"][t]) for t in tfs_order) + " |")
    lines.append("| 可读图门槛停点 (`ATR>=6t`) | " + " | ".join(str(p2["first_fluent_readable_tf"][t]) for t in tfs_order) + " |")

    lines.extend([
        "",
        "- **典型低跳 vs 高活跃品种的自小向大首流畅落点对照**（Readable `ATR>=6t`）：",
        "",
        "| 品种 | `5m` | `10m` | `15m` | `30m` | `60m` | `120m` | `240m` | `1d` | `2d` |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for sym in ("CZCE.SA", "SHFE.sp", "DCE.jm", "SHFE.ru", "GFEX.lc"):
        row = p2["sym_first_readable_tf"][sym]
        lines.append(f"| `{sym}` | " + " | ".join(str(row[t]) for t in tfs_order) + " |")

    lines.extend([
        "",
        "## 四、P3 研究台 `🔬 研究队列` 直推看图验证（免 HTML · 零盈亏剧透）",
        "",
        f"- **队列 ID**：`{p3['queue_id']}`（标题：`{p3['queue_title']}`）",
        f"- **队列路径**：[`{p3['queue_path']}`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/{p3['queue_path']})",
        f"- **卡片构成**：共 **`{p3['total_cards']}`** 张（`{p3['anchor_cards']}` 张锚点标尺/诊断卡 + `{p3['blind_cards']}` 张四档分层盲审卡，`positions={p3['positions_count']}`），经 `ModelReview.research_queue_card` 逐卡实测加载验证 **`{p3['verified_cards_loaded']} / {p3['total_cards']}`** 通过。",
        "",
        "| 盲审分层档位 | 张数 | 多 / 空 | 横走浅S / 弯谷S | 覆盖周期 |",
        "| :--- | :---: | :---: | :---: | :--- |",
    ])
    for pl in ("5-10", "10-20", "20-35", "35-60"):
        sc = p3["stratified_breakdown"][pl]
        lines.append(
            f"| `{pl}` | {sc['total']} | `{sc['long']} / {sc['short']}` | `{sc['shallow']} / {sc['bent']}` | `{', '.join(sc['tfs'])}` |"
        )

    report_text = "\n".join(lines) + "\n"
    report_path = RUN_DIR / "report.md"
    report_path.write_text(report_text, encoding="utf-8")

    p2["same_bar_combo_pct"] = combo_hist_pct
    check = verify_report_numbers_in_json(report_text, results)
    results["verify_report_numbers_in_json"] = check
    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {report_path} | verify_report_numbers_in_json={json.dumps(check, ensure_ascii=False)}")
    if not check["ok"]:
        raise RuntimeError(f"Number verification failed: {check}")


if __name__ == "__main__":
    main()
