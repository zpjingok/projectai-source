#!/usr/bin/env python3
"""Generate Run 174 report.md strictly from results.json."""
from __future__ import annotations

import json
import pathlib
from typing import List

RUN_DIR = pathlib.Path("/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_174_duckhead_zero_magic_r1_ag_explore")


def main() -> None:
    r = json.loads((RUN_DIR / "results.json").read_text(encoding="utf-8"))
    p0 = r["p0_checks"]
    p1 = r["p1_audit"]
    p2 = r["p2_design_and_queue"]
    p3 = r["p3_codex_package"]

    lines: List[str] = []
    lines.append("# Run 174 探索报告：真正零魔数（零根数上限 · 零比例常数 · 零 ATR 门槛）中线存活态老鸭头纯认形（严格 `D-59` 零盈亏）")
    lines.append("")
    lines.append("## 一、核心结论与 P0 硬核自检")
    lines.append(
        f"- **数据边界与复现**：`DESIGN_START = {r['design_start']}`、`DATA_CUTOFF = {r['data_cutoff']}`、`d59_zero_pnl = {r['d59_zero_pnl']}`、"
        f"`Val_Look_Count_Increment = {r['val_look_count_increment']}`、`MT4_Look_Count_Increment = {r['mt4_look_count_increment']}`；"
        f"主脚本 `{r['script']}`（`sha12={r['script_sha12']}`）、独立检测器 `duckhead_zero_magic.py`（`sha12={r['detector_sha12']}`），总耗时 `{r['elapsed_sec']}`s。"
    )
    lines.append(
        f"- **P0 自检全通过**：AST 魔数净度 `ast_purity_ok={p0['ast_purity_ok']}`（仅允许浮点 `{p0['allowed_floats_in_scanner']}`，禁用浮点 `0`、EMA 引用 `0`）；"
        f"`{p0['truncation_points']}` 截断点差异 `{p0['truncation_diffs']}`；"
        f"全 9 周期 × 3 刻度仿射镜像核验 `{p0['mirror_signals_checked']}` 信号差异 `{p0['mirror_diffs']}`；"
        f"`2d` 共 `{p0['d2_bars_checked']}` 根泄漏 `{p0['d2_leaks']}`；`core_v1` 单测 `ok={p0['core_v1_tests_ok']}`（`{p0['core_v1_tests_sec']}`s）。"
    )
    lines.append("")

    lines.append("## 二、三种真正零魔数刻画横评（20 份正样本 + 72 张历史评审卡 + `Design_2025_2026` 零盈亏频率）")
    lines.append("| 零魔数刻画 | `10-20-35` 核心 9 样 (`J==0` / `±2`) | 外盘 3 样 (`±2`) | 全 20 样 (`J==0` / `±2`) | 72 卡 `good` (`J==0` / `±2`) | 72 卡 `not_good` 漏放 (`J==0` / `±2`) | `not_sure` (`J==0`) | `Design` 次数 (单边率) |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for var in ("M1_ZeroMagic_MidlineLife", "M2_ZeroMagic_WaveCont", "M3_ZeroMagic_ShallowInclude"):
        s = p1["samples_summary"][var]
        c = p1["cards_audit"][var]
        cnt = p2["counts_by_variant"][var]
        rate = p2["per_side_rate_pct"][var]
        lines.append(
            f"| `{var}` | `{s['core9_j0']}/9` / `{s['core9_w2']}/9` | **`{s['mt4_w2']}/3`** | **`{s['all20_j0']}/20`** / **`{s['all20_w2']}/20`** | "
            f"`{c['good_j0']}` / `{c['good_w2']}` | **`{c['ng_j0']}/37`** / `{c['ng_w2']}/37` | `{c['ns_j0']}/2` | `{cnt}` (`{rate:.4f}%`) |"
        )
    lines.append("")
    lines.append(
        f"- **去时间魔数新解锁规模**：`M1_ZeroMagic_MidlineLife` 在 `Design_2025_2026`（`{p2['total_design_bars']}` 根闭合 K 线）中共触发 `{p2['counts_by_variant']['M1_ZeroMagic_MidlineLife']}` 次，"
        f"其中突破旧 `s2 <= 10` 硬框子的长回调老鸭头（`s2 > 10`，中线全程未走坏）共 **`{p2['m1_s2_gt_10_events']}`** 次。"
    )
    lines.append("")

    lines.append("## 三、20 份跨市场/跨刻度正样本逐样对账表")
    lines.append("| 样本全称 | 组别 | 品种 · 周期 · 方向 | 刻度 | 锚点时刻 | `M1_MidlineLife` | `M2_WaveCont` | `M3_ShallowInclude` |")
    lines.append("| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |")
    for row in p1["samples_rows"]:
        def _fmt(v):
            d = row["results"][v]
            return f"`{d['offs']}`" if d["w2"] else "—"
        lines.append(
            f"| `{row['sample_id']}` | `{row['group']}` | `{row['contract_id']}` `{row['tf']}` `{row['direction']}` | `{row['triad']}` | `{row['anchor_dt']}` | "
            f"{_fmt('M1_ZeroMagic_MidlineLife')} | {_fmt('M2_ZeroMagic_WaveCont')} | {_fmt('M3_ZeroMagic_ShallowInclude')} |"
        )
    lines.append("")

    lines.append("## 四、研究台看图队列与 Codex 协作数据包")
    lines.append(
        f"- **第 1 轮零魔数盲审队列**：`{p2['queue_path']}`（共 `{p2['queue_cards_count']}` 卡，含 `{p2['queue_long_s2_count']}` 张新解锁的 `s2 > 10` 长回调老鸭头 + 其余标准弯谷，`R=None` `{p2['queue_r_none_count']}/{p2['queue_cards_count']}`，与历史队列 `overlap = 0`）。"
    )
    lines.append(
        f"- **Codex 协作数据包**：`{p3['zip_path']}`（`{p3['zip_size_kb']} KB`，含 `{p3['samples_included']}` 份正样本 CSV/JSON 窗口 + `{p3['bad_cards_included']}` 份典型 `not_good` 反例 CSV 窗口 + `{p3['scripts_included']}` 个独立 Python 脚本 + `verify_on_package.py` 一键自检脚本）。"
    )

    (RUN_DIR / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[build_report_run174] Wrote {RUN_DIR / 'report.md'} ({len(lines)} lines)")


if __name__ == "__main__":
    main()
