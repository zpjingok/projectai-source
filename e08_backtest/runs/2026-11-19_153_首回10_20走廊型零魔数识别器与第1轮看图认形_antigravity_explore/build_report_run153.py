#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Run 153 Markdown report strictly from `results_run153_recognition.json`."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
RUN_DIR = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from e08_backtest.core_v1 import verify_report_numbers_in_json  # noqa: E402


def main() -> None:
    res_path = RUN_DIR / "results_run153_recognition.json"
    res: dict[str, Any] = json.loads(res_path.read_text(encoding="utf-8"))

    m = res["manifest"]
    ds = res["design_spec"]
    p0 = res["self_checks_p0"]
    p1 = res["anchors_p1"]
    p2 = res["summary_p2"]
    by_tf = res["by_timeframe"]
    by_sym = res["by_symbol"]
    samp = res["review_sampling_spec"]

    lines: list[str] = [
        "# Run 153 探索轮报告：小项 1 · 首回 MA10~MA20 走廊型零魔数识别器（零盈亏纯认形）",
        "",
        "## 一、实验定位与数据边界",
        f"- **核心原则**：严格遵守 `D-59`（看图阶段零盈亏回测）与 `D-61`（设计段硬件锁）。本轮不计算任何收益率、胜率或未来 K 线走势。",
        f"- **脚本指纹**：`{res['script_name']}`（SHA256 前缀 `{res['script_sha256']}`），耗时 `{res['elapsed_sec']}` 秒。",
        f"- **公共核心**：`{m['core_version']}` · `data_adapter.py` SHA256 `{m['data_adapter_sha256'][:12]}` · `DATA_CUTOFF = {m['data_cutoff_iso']}`。",
        f"- **数据范围**：仅扫描设计段 `>= {ds['design_start_iso']}` 的 `{ds['universe_symbols']}` 个国内品种 × `{ds['timeframes_count']}` 个周期（`3m` ~ `1d`），共 `{p2['total_design_bars']}` 根闭合 K 线；`Val_Pre2025` 查看增量 `{ds['val_look_count_increment']}`、`MT4` 查看增量 `{ds['mt4_look_count_increment']}`。",
        "",
        "## 二、P0 因果截断与镜像对称自检",
        "| 校验项 | 抽检次数 | 差异数 | 结论 |",
        "| :--- | :---: | :---: | :---: |",
        f"| 独立单函数 `scan_c1_standalone` vs `Pass_C1` | 全量对比 | `{p0['standalone_vs_bucket_mismatch']}` | {'PASS' if p0['standalone_vs_bucket_mismatch'] == 0 else 'FAIL'} |",
        f"| 因果未来截断自检（`bars[:j+1]` vs 全序列） | `{p0['truncation_checks_total']}` | `{p0['truncation_mismatch']}` | {'PASS' if p0['truncation_mismatch'] == 0 else 'FAIL'} |",
        f"| 多空价格取反镜像对称（`O'=-O, H'=-L, L'=-H, C'=-C`） | `{p0['mirror_checks_total']}` | `{p0['mirror_mismatch']}` | {'PASS' if p0['mirror_mismatch'] == 0 else 'FAIL'} |",
        "",
        "## 三、P1 双标尺精确命中核验",
        "| 标尺样本 | 品种 · 周期 · 方向 | 期望触发时间（开盘标签） | 命中 | 走廊回调根数 | `MA5` 穿 `MA10` 最深(`ATR`) | 背景抽屉 |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :--- |",
    ]

    for a in p1["items"]:
        d = a.get("match_detail") or {}
        dir_str = "做多" if a["side"] == 1 else "做空"
        lines.append(
            f"| {a['label']} | `{a['symbol']}` · `{a['tf']}` · {dir_str} | `{a['expected_open_time']}` | "
            f"{'PASS' if a['matched'] else 'FAIL'} | `{d.get('pb_bars')}` | `{d.get('min_g5_10_pb_atr')}` | `{d.get('drawer')}` |"
        )

    bkt = p2["bucket_totals"]
    bkt_r = p2["bucket_readable_totals"]
    drw = p2["drawer_split"]
    sds = p2["side_split"]

    lines.extend([
        "",
        "## 四、P2 全周期分布、背景抽屉拆分与近邻对照桶（零盈亏）",
        f"- **`Pass_C1` 总命中**：`{p2['pass_c1_total']}` 次（占总 K 线 `{p2['pass_c1_rate_pct']}%`，覆盖 `{p2['tfs_with_pass_c1']}` / `{p2['tfs_total']}` 个周期；其中 `ATR >= {ds['readable_atr_ticks_min']} tick` 可读图 `{p2['pass_c1_readable_total']}` 次）。",
        f"- **多空分布**：做多 `{sds.get('long', 0)}` 次 / 做空 `{sds.get('short', 0)}` 次。",
        f"- **按 `MA60` 背景拆分两抽屉**：抽屉 A（顺大河中继 `DrawerA_MA60Aligned`）`{drw.get('DrawerA_MA60Aligned', 0)}` 次 vs 抽屉 B（河内首波起爆 `DrawerB_RiverTangle`）`{drw.get('DrawerB_RiverTangle', 0)}` 次。",
        f"- **近邻对照拒入桶（供第 `1` 轮盲审）**：`Reject_NoMA5Cross` `{bkt.get('Reject_NoMA5Cross', 0)}` 次（可读 `{bkt_r.get('Reject_NoMA5Cross', 0)}`）、`Reject_NoPeakBreak` `{bkt.get('Reject_NoPeakBreak', 0)}` 次（可读 `{bkt_r.get('Reject_NoPeakBreak', 0)}`）、`Reject_FoundationDamaged` `{bkt.get('Reject_FoundationDamaged', 0)}` 次（可读 `{bkt_r.get('Reject_FoundationDamaged', 0)}`）。",
        "",
        "#### 按周期分布（15 品种合计 · 设计段 `>= 2025-01-01`）",
        "| 周期 | 设计段闭合 K 数 | `Pass_C1` 总数 | 可读图数(`>=6t`) | 抽屉 A (`MA60`同向) | 抽屉 B (河内起爆) | `NoMA5Cross` | `NoPeakBreak` | `FoundDamaged` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])

    for tf in ds["timeframes"]:
        row = by_tf[tf]
        lines.append(
            f"| `{tf}` | `{row['design_bars']}` | `{row['Pass_C1']}` | `{row['Pass_C1_readable']}` | "
            f"`{row['DrawerA_MA60Aligned']}` | `{row['DrawerB_RiverTangle']}` | "
            f"`{row['Reject_NoMA5Cross']}` | `{row['Reject_NoPeakBreak']}` | `{row['Reject_FoundationDamaged']}` |"
        )

    lines.extend([
        "",
        "#### 按品种分布（9 周期合计 · 设计段 `>= 2025-01-01`）",
        "| 品种 | 最小跳 | 设计段 K 数 | `Pass_C1` | 抽屉 A | 抽屉 B | `NoMA5Cross` | `NoPeakBreak` | `FoundDamaged` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])

    for sym, row in by_sym.items():
        lines.append(
            f"| `{sym}` | `{row['tick_size']}` | `{row['design_bars']}` | `{row['Pass_C1']}` | "
            f"`{row['DrawerA_MA60Aligned']}` | `{row['DrawerB_RiverTangle']}` | "
            f"`{row['Reject_NoMA5Cross']}` | `{row['Reject_NoPeakBreak']}` | `{row['Reject_FoundationDamaged']}` |"
        )

    lines.extend([
        "",
        "## 五、P3 第 1 轮盲审看图抽样规格（下接人工打勾）",
        f"- 总卡片数 `{samp['total_cards']}` 张：置顶标尺原图 `{samp['anchor_cards']}` 张 + 随机打乱盲审卡 `{samp['blind_cards']}` 张（其中 `Pass_C1` `{samp['blind_pass_c1']}` 张 = 抽屉 A `{samp['blind_drawer_a']}` + 抽屉 B `{samp['blind_drawer_b']}`；近邻拒入 `{samp['blind_cards'] - samp['blind_pass_c1']}` 张 = `NoMA5Cross` `{samp['blind_reject_no_ma5_cross']}` + `NoPeakBreak` `{samp['blind_reject_no_peak_break']}` + `FoundationDamaged` `{samp['blind_reject_foundation_damaged']}`）。",
        "- 页面文件：`review_pages/2026-11-19_antigravity_first_pb_10_20_round1.html`；答案键：`first_pb_10_20_round1_key.json`。",
        "- **评估节点**：先看 ZPJ 对 `Pass_C1` 与 3 类近邻拒入桶的肉眼打勾比例；认可率满意前不进入小项 2 盈亏对比。",
    ])

    md = "\n".join(lines) + "\n"
    ok, missing = verify_report_numbers_in_json(md, res)
    assert ok, f"verify_report_numbers_in_json failed! missing={missing}"
    rep_path = RUN_DIR / "report.md"
    rep_path.write_text(md, encoding="utf-8")
    print(f"Wrote {rep_path} (verify_report_numbers_in_json=OK)")


if __name__ == "__main__":
    main()
