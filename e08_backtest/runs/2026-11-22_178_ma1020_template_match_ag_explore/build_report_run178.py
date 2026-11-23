#!/usr/bin/env python3
"""Generate Run 178 report.md purely from results.json."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_178_ma1020_template_match_ag_explore"


def main() -> None:
    res = json.loads((RUN_DIR / "results.json").read_text(encoding="utf-8"))
    p0 = res["p0_checks"]
    tpls = res["templates_meta"]
    loo = res["loo_rows"]
    blind = res["blind_r1_eval"]
    a20 = blind["all_20"]
    u18 = blind["unseen_18"]
    d1 = res["d1_regression"]["counts"]
    r175 = res["r175_regression"]["counts"]
    univ = res["universe_summary"]
    w900 = univ["window_900"]
    w1800 = univ["window_1800"]

    lines = [
        f"# Run {res['run_id']}: `MA10-20` 10 大标准样本曲线模板直比识别（`dist <= {res['dist_max']}`）探索报告",
        "",
        "## 1. 核心结论",
        "",
        f"- **执行口径**：严格 `D-59` 零盈亏纯几何认形，`Val_Look_Count_Increment={res['val_look_count_increment']}`、`MT4_Look_Count_Increment={res['mt4_look_count_increment']}`；算子模块 [`ma1020_template_matcher.py`](file://{RUN_DIR}/ma1020_template_matcher.py)（`sha12={res['matcher_module_sha12']}`）、主脚本 [`run178_ma1020_template_match_explore.py`](file://{RUN_DIR}/run178_ma1020_template_match_explore.py)（`sha12={res['runner_sha12']}`）、冻结模板 [`core10_templates.json`](file://{RUN_DIR}/core10_templates.json)（`sha12={res['templates_sha12']}`），耗时 `{res['elapsed_sec']}s`。",
        f"- **盲测回答 ZPJ 核心问题（直接把识别段跟 10 个标准样本做曲线相似度比对是否有效）**：",
        f"  - 在 [`{blind['queue_id']}`](file://{ROOT}/strategy-research-v2/MR-模型复盘/research_queues/{blind['queue_id']}.json) 全部 `{a20['total']}` 张已审卡上，模板距离阈值 `dist <= {res['dist_max']}` 将 `good` 纯度从 **`{a20['good_total']}/{a20['total']} ({a20['purity_before_pct']}%)`** 提升至 **`{a20['good_kept']}/{a20['passed_total']} ({a20['purity_after_pct']}%)`**（`+{a20['purity_gain_pp']}pp`），直接拦掉 **`{a20['not_good_blocked']}/{a20['not_good_total']}`** 张 `not_good` 丑卡（`#14`, `#05`, `#03`, `#13`, `#01`, `#09`）；",
        f"  - **剔除精确原模 hits（`#06` 对应 `S-0393`、`#19` 对应 `S-0623`）后，在其余 `{u18['total']}` 张完全未见盲测卡上**：`good` 纯度从 **`{u18['good_total']}/{u18['total']} ({u18['purity_before_pct']}%)`** 跃升至 **`{u18['good_kept']}/{u18['passed_total']} ({u18['purity_after_pct']}%)`**（`+{u18['purity_gain_pp']}pp`，仅误拦 `#04` `dist=0.472` 一张 `good`、仅漏过 `#08` `dist=0.280` 一张 `not_good`），零新增 `if/else` 补丁。",
        f"- **跨队列零回退**：`d1_diff_breathing_r1` 坏卡 **`{d1['not_good']['pass_b1_tpl']}/{d1['not_good']['total']}`**、`duckhead_geo_v2_r1` 坏卡 **`{r175['not_good']['pass_b1_tpl']}/{r175['not_good']['total']}`**、Run 175 被跳过的 `{r175['unjudged']['total']}` 张不理想卡 **`{r175['unjudged']['pass_b1_tpl']}/{r175['unjudged']['total']}`**。",
        f"- **全市场 13 品种提纯 & 第 2 轮盲审队列就位**：最近 `{w900.get('bars_scanned', 0)}` 根闭合 K 线上，`B1 ModeA (>=6t)` `{w900.get('B1_ModeA_All_6t', 0)}` 次 → `B1+Tpl` `{w900.get('TemplateMatched_B1_6t', 0)}` 次（滤除 `{univ['b1_to_tpl_reduction_pct_900']}%`）→ `B123+Tpl` `{w900.get('TemplateMatched_B123_6t', 0)}` 次（滤除 `{univ['b1_to_b123_tpl_reduction_pct_900']}%`）；最近 `{w1800.get('bars_scanned', 0)}` 根窗内共有 `{univ['unseen_pool_count']}` 张完全未与模板/前序队列重叠的候选，已抽样并逐张校验输出 `{univ['queue_cards_exported']}/{univ['queue_cards_validated']}` 张至 [`{univ['queue_id']}.json`](file://{ROOT}/strategy-research-v2/MR-模型复盘/research_queues/{univ['queue_id']}.json)（覆盖 `{univ['queue_symbol_cnt']}` 品种，多 `{univ['queue_long_cnt']}` / 空 `{univ['queue_short_cnt']}`，`R=None`）。",
        "",
        "## 2. P0 因果性与价格仿射镜像对称校验",
        "",
        f"- 因果截断不变性：`{p0['truncation_points_checked']}` 个截断点，信号集差异 = `{p0['truncation_mismatches']}`，最大距离漂移 = `{p0['truncation_max_dist_diff']}`。",
        f"- 仿射镜像对称性（$P' = K - P,\\; \\text{{side}}' = -\\text{{side}}$）：`{p0['mirror_series_checked']}` 条国内外序列、`{p0['mirror_signals_verified']}` 个信号，多空信号差异 = `{p0['mirror_mismatches']}`，最大距离漂移 = `{p0['mirror_max_dist_diff']}`。",
        "",
        "## 3. 10 个经典 `ModeA` 标杆模板特征与留一法（LOO）互距",
        "",
        "| 模板 ID | 品种 / 周期 / 方向 | 触发时刻 (UTC) | `S1 / S2 / Tot` | `pk_g` | `aspect` | `v20_dd` | LOO 最近邻 (`Dist` / 相似度) | LOO 次近邻 (`Dist`) | `<=0.450` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    loo_map = {r["short_id"]: r for r in loo}
    for t in tpls:
        lr = loo_map[t["short_id"]]
        lines.append(
            f"| `{t['sample_id']}` | `{t['contract_id']}` `{t['timeframe']}` `{t['direction']}` | `{t['j_utc']}` | "
            f"`{t['s1']} / {t['s2']} / {t['seg_len']}` | `{t['pk_g']}` | `{t['aspect']}` | `{t['v_m_dd']}` | "
            f"`{lr['nearest_id']}` (`{lr['nearest_dist']:.3f}` / `{lr['nearest_sim_pct']}%`) | `{lr['second_id']}` (`{lr['second_dist']:.3f}`) | `{lr['pass_dist_045']}` |"
        )

    lines.extend([
        "",
        "## 4. `lego_ma1020_pure_r1`（20 卡）纯盲测距离排序与截断解剖",
        "",
        f"- 全 20 卡：`{a20['good_total']}/{a20['total']} ({a20['purity_before_pct']}%)` -> `{a20['good_kept']}/{a20['passed_total']} ({a20['purity_after_pct']}%)`（拦截 `not_good` `{a20['not_good_blocked']}/{a20['not_good_total']}`）。",
        f"- 去精确模板命中（`#06`, `#19`）后 18 张完全未见卡：`{u18['good_total']}/{u18['total']} ({u18['purity_before_pct']}%)` -> `{u18['good_kept']}/{u18['passed_total']} ({u18['purity_after_pct']}%)`。",
        "",
        "| 排名 | 卡号 | 品种 / 周期 / 方向 | ZPJ 评价 | `MinDist` | 相似度 | 最像模板 | 过线 (`<=0.450`) | `S1/S2/Tot` | `aspect` | `v20_dd` | 备注（节选） |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ])

    for r in blind["ranked_cards"]:
        exact_tag = " *(原模)*" if r["is_exact_template_hit"] else ""
        note_short = (r["note"] or "").replace("|", " ").strip()
        if len(note_short) > 60:
            note_short = note_short[:57] + "..."
        lines.append(
            f"| `{r['rank']}` | `#{r['card_idx']:02d}` | `{r['name']}` `{r['timeframe']}` `{r['direction']}` | **{r['verdict']}** | "
            f"`{r['min_dist']:.3f}`{exact_tag} | `{r['sim_pct']}%` | `{r['best_template_id']}` | `{r['pass_dist_045']}` | "
            f"`{r['s1']}/{r['s2']}/{r['seg_len']}` | `{r['aspect']:.3f}` | `{r['v_m_dd']:.2f}` | {note_short} |"
        )

    lines.extend([
        "",
        "## 5. 前序队列回归检查（`D1` / `R175`）",
        "",
        "| 队列 | 类别 | 总卡 | `B1+Tpl` 放行 | `B123+Tpl` 放行 |",
        "| :--- | :---: | :---: | :---: | :---: |",
        f"| `d1_diff_breathing_r1` | `not_good` | `{d1['not_good']['total']}` | **`{d1['not_good']['pass_b1_tpl']}`** | **`{d1['not_good']['pass_b123_tpl']}`** |",
        f"| `d1_diff_breathing_r1` | `good` | `{d1['good']['total']}` | `{d1['good']['pass_b1_tpl']}` | `{d1['good']['pass_b123_tpl']}` |",
        f"| `duckhead_geo_v2_r1` | `not_good` | `{r175['not_good']['total']}` | **`{r175['not_good']['pass_b1_tpl']}`** | **`{r175['not_good']['pass_b123_tpl']}`** |",
        f"| `duckhead_geo_v2_r1` | `unjudged` (跳过) | `{r175['unjudged']['total']}` | **`{r175['unjudged']['pass_b1_tpl']}`** | **`{r175['unjudged']['pass_b123_tpl']}`** |",
        f"| `duckhead_geo_v2_r1` | `good` | `{r175['good']['total']}` | `{r175['good']['pass_b1_tpl']}` | `{r175['good']['pass_b123_tpl']}` |",
        "",
        "## 6. 全市场 13 品种分品种分布（`1800` 根窗）与新队列 `lego_ma1020_template_r2`（20 卡）",
        "",
        "| 合约 | 名称 | `B1 ModeA (>=6t)` | `B1+Tpl` | `B123+Tpl` | 未见可用候选 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ])

    for s in univ["by_symbol_1800"]:
        lines.append(
            f"| `{s['contract_id']}` | `{s['name']}` | `{s['b1_modeA_6t']}` | `{s['b1_tpl_6t']}` | `{s['b123_tpl_6t']}` | `{s['unseen_b123_tpl']}` |"
        )

    lines.extend([
        "",
        f"### 第 2 轮盲审队列 [`{univ['queue_id']}.json`](file://{ROOT}/strategy-research-v2/MR-模型复盘/research_queues/{univ['queue_id']}.json)（`{univ['queue_cards_validated']}/{univ['queue_cards_exported']}` 校验，`R=None`）",
        "",
        "| 序号 | 信号 ID | 合约 / 周期 / 方向 | 触发 (UTC) | 最像样本 | `MinDist` | 相似度 | `S1/S2/Tot` | `pk_g` -> `min_g` |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])

    for qp in res["queue_preview"]:
        lines.append(
            f"| `{qp['idx']:02d}` | `{qp['signal_id']}` | `{qp['name']}` `{qp['timeframe']}` `{qp['direction']}` | `{qp['time_utc']}` | "
            f"`STR-V2-0012/{qp['best_template_id']}` | `{qp['min_dist']:.3f}` | `{qp['sim_pct']}%` | "
            f"`{qp['s1_len']}/{qp['s2_len']}/{qp['tot_len']}` | `{qp['pk_g10_20']:.2f}` -> `{qp['min_g10_20_s2']:.2f}` |"
        )

    out_path = RUN_DIR / "report.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[Report built] {out_path} ({len(lines)} lines)")


if __name__ == "__main__":
    main()
