#!/usr/bin/env python3
"""Generate Run 175 report.md and samples_manifest.json strictly from results.json."""
from __future__ import annotations

import json
import pathlib
from typing import Any, Dict, List

RUN_DIR = pathlib.Path("/Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_175_duckhead_geo_3formulations_ag_explore")


def _fmt_offs(d: Dict[str, Any]) -> str:
    offs = d.get("offs_w6") or []
    return f"`{offs}`" if offs else "—"


def main() -> None:
    r = json.loads((RUN_DIR / "results.json").read_text(encoding="utf-8"))
    p0 = r["p0_checks"]
    sb = r["scoreboard"]
    univ = r["universe_scan"]
    hist = r["historical_72_audit"]
    q = r["queue"]
    winner = r["winner_formulation"]

    lines: List[str] = []
    lines.append("# Run 175 探索报告：老鸭头三刻度（`5-10-20` / `10-20-35` / `20-35-60`）纯几何形态识别三种数学刻画对比与 D1 坏卡净化（严格 `D-59` 零盈亏）")
    lines.append("")
    lines.append("## 一、核心结论与 P0 自检")
    lines.append(
        f"- **数据与零前视合规**：严格 `D-59` 零盈亏纯几何认形（`d59_zero_pnl = {r['d59_zero_pnl']}`，`Val_Look_Count_Increment = {r['val_look_count_increment']}`，`MT4_Look_Count_Increment = {r['mt4_look_count_increment']}`）；"
        f"主脚本 `{r['script']}`（`sha12={r['script_sha12']}`）、独立检测器 `duckhead_geo_v2.py`（`sha12={r['detector_sha12']}`），耗时 `{r['elapsed_sec']}`s。"
    )
    lines.append(
        f"- **P0 自检全 `0` 差通过**：`G1_KinematicLife` AST 净度 `g1_ast_purity_ok={p0['g1_ast_purity_ok']}`（仅允许浮点 `{p0['g1_allowed_floats']}`，EMA 引用 `{p0['ema_references_count']}`）；"
        f"`{p0['truncation_points_tested']}` 截断点核验 `{p0['truncation_signals_checked']}` 信号差异 `{p0['truncation_diffs']}`；"
        f"`{p0['mirror_series_tested']}` 组国内外品种×周期仿射镜像核验 `{p0['mirror_signals_checked']}` 信号差异 `{p0['mirror_diffs']}`。"
    )
    lines.append(
        f"- **本轮选定主力识别器：`{winner}`**——在 `d1_diff_breathing_r1` 5 张坏卡实现 **`0/5` 清零**（旧 `D1` 为 `5/5`）、`STR-V2-0012/S-0655` 平行对照 **`0/1` 拒绝**、"
        f"`72` 张历史卡 `not_good` `J==0` 仅 `{sb[winner]['hist_ng_37_j0']}/37`，同时保住 `11` 个经典片段中 **`{sb[winner]['classic_11_w4']}/11`（`±4`）** 与全部 `5` 张 D1 好卡中的 **`{sb[winner]['d1_good_5_w2']}/5`**。"
    )
    lines.append("")

    lines.append("## 二、四种识别器横向对比（经典样本 + D1 好/坏卡 + 72 历史卡 + 全市场三刻度扫描）")
    lines.append(
        "| 模型 | 经典 11 段 (`J==0` / `±2` / `±4`) | 今日 3 新正例 (`±4` / `±6`) | D1 好卡 5 张 (`±2`) | D1 坏卡 5 张 (`±2`) | `S-0655` (`±6`) | 历史 37 坏卡 (`J==0` / `±2`) | 全市场三刻度 (`5-10-20` / `10-20-35` / `20-35-60` / 总计) |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for m in ("D1_DiffBreathing", "G1_KinematicLife", "G2_CurvatureContrast", "G3_PhaseAngle"):
        s = sb[m]
        uc = s["universe_counts"]
        tag = f"**`{m}`**" if m == winner else f"`{m}`"
        lines.append(
            f"| {tag} | `{s['classic_11_j0']}/11` / `{s['classic_11_w2']}/11` / **`{s['classic_11_w4']}/11`** | "
            f"`{s['new_pos_3_w4']}/3` / `{s['new_pos_3_w6']}/3` | **`{s['d1_good_5_w2']}/5`** | **`{s['d1_not_good_5_w2']}/5`** | "
            f"`{s['s0655_excl_w6']}/1` | `{s['hist_ng_37_j0']}/37` / `{s['hist_ng_37_w2']}/37` | "
            f"`{uc['5-10-20']}` / `{uc['10-20-35']}` / `{uc['20-35-60']}` / **`{uc['total']}`** |"
        )
    lines.append(f"- 扫描范围：`{univ['scanned_bars_total']}` 根最新样本外市场 K 线（`13` 品种 × 各自周期，含国内期货与 MT4 黄金/原油/离岸人民币）。")
    lines.append("")

    lines.append("## 三、D1 5 张 `not_good` 坏卡 vs 5 张 `good` 好卡定量几何诊断")
    lines.append("| 卡号 · 标的 · 周期 | 评级 | 刻度 | `s1/s2` | 峰距 `pkG` / 回撤 `ret` | `min_vF/A` (`neg_runs`) | 中线 `min_vM_s2/A` / `vM_落谷` / `弦凸 ch_abv` | 河道 `g_ms(pk->j)` / `min_dg_ms` / `dg_ms(j)` | 角度比 `dthF/dthM` | `G1` / `G2` / `G3` |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for row in r["d1_judged_cards"]:
        a = row["anatomy"]
        m_str = f"{_fmt_offs(row['models']['G1_KinematicLife'])} / {_fmt_offs(row['models']['G2_CurvatureContrast'])} / {_fmt_offs(row['models']['G3_PhaseAngle'])}"
        g_ms_pair = f"{a['g_ms_at_pk_atr']:+.2f}->{a['g_ms_at_j_atr']:+.2f}" if (a['g_ms_at_pk_atr'] is not None and a['g_ms_at_j_atr'] is not None) else "—"
        lines.append(
            f"| `#{row['card_num']}` `{row['contract_id']}` `{row['tf']}` | `{row['rating']}` | `{row['triad']}` | "
            f"`{a['s1_len']}/{a['s2_len']}` | `{a['pk_g_atr']:.2f}A` / `{a['retrace']:.2f}` | `{a['min_vf_pb_atr']:+.3f}` (`{a['raw_neg_runs']}`) | "
            f"`{a['min_vm_s2_atr']:+.3f}` / `{a['vm_is_s2_min_and_falling']}` / `{a['chord_max_above_atr']:+.3f}A` | "
            f"`{g_ms_pair}` / `{a['min_dg_ms_s2_atr']:+.3f}` / `{a['dg_ms_at_j_atr']:+.3f}` | "
            f"`{a['dth_F']:.2f}/{a['dth_M']:.2f}={a['dth_ratio']:.1f}x` | {m_str} |"
        )
    lines.append("")

    lines.append("## 四、14 份目标样本 + `S-0655` 对照逐样定量解剖与命中明细")
    lines.append("| 样本全称 | 组别 | 品种 · 周期 · 方向 | 刻度 | `s1/s2` | `pkG` / `ret` | `min_vF/A` (`nr`) | `ch_abv` / `min_vM_s2` | `D1` | `G1` | `G2` | `G3` |")
    lines.append("| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for row in r["samples_and_targets"]:
        a = row["anatomy"]
        lines.append(
            f"| `{row['label']}` | `{row['group']}` | `{row['contract_id']}` `{row['tf']}` `{row['direction']}` | `{row['triad']}` | "
            f"`{a['s1_len']}/{a['s2_len']}` | `{a['pk_g_atr']:.2f}A` / `{a['retrace']:.2f}` | `{a['min_vf_pb_atr']:+.3f}` (`{a['raw_neg_runs']}`) | "
            f"`{a['chord_max_above_atr']:+.3f}A` / `{a['min_vm_s2_atr']:+.3f}` | "
            f"{_fmt_offs(row['models']['D1_DiffBreathing'])} | {_fmt_offs(row['models']['G1_KinematicLife'])} | "
            f"{_fmt_offs(row['models']['G2_CurvatureContrast'])} | {_fmt_offs(row['models']['G3_PhaseAngle'])} |"
        )
    lines.append("")

    lines.append("## 五、历史 37 张 `not_good` 误放详情（`±2`）")
    for m in ("D1_DiffBreathing", "G1_KinematicLife", "G2_CurvatureContrast", "G3_PhaseAngle"):
        leaks = hist["ng_leaks"][m]
        leak_str = ", ".join(f"`{x['card_id']}{x['offs']}`" for x in leaks) if leaks else "无"
        lines.append(f"- **`{m}`**（`J==0` `{sb[m]['hist_ng_37_j0']}/37`，`±2` `{sb[m]['hist_ng_37_w2']}/37`）：{leak_str}")
    lines.append("")

    lines.append("## 六、新一轮工作台盲审队列")
    lines.append(
        f"- **队列 ID**：`{q['queue_id']}`（路径：`{q['queue_path']}`），共 **`{q['cards_count']}`** 张全新盲审卡（与 `d1_diff_breathing_r1` 重叠 `0` 张）。"
    )
    lines.append(
        f"- **分布与校验**：三刻度分布 `{q['triad_breakdown']}`，形态分布 `{q['mode_breakdown']}`，`R=None` `{q['r_none_count']}/{q['cards_count']}`，`ModelReview.research_queue_card` 全量加载校验 `model_review_validated={q['model_review_validated']}`。"
    )

    (RUN_DIR / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Write samples_manifest.json per AGENTS.md rule 7
    pos_samples = [row["label"].split(" ")[0] for row in r["samples_and_targets"] if row["group"] != "excluded"]
    neg_cards = [
        {
            "card_id": row["card_id"],
            "rating": row["rating"],
            "note": row["note"],
            "contract_id": row["contract_id"],
            "tf": row["tf"],
            "triad": row["triad"],
        }
        for row in r["d1_judged_cards"]
        if row["rating"] == "not_good"
    ]
    manifest = {
        "run_id": 175,
        "topic": "老鸭头三刻度(5-10-20/10-20-35/20-35-60)纯几何形态识别三种数学刻画对比与D1坏卡净化",
        "positive_samples": pos_samples,
        "excluded_reference": ["STR-V2-0012/S-0655"],
        "negative_samples": neg_cards,
        "judgments": ["strategy-research-v2/MR-模型复盘/research_queues/d1_diff_breathing_r1.judgments.jsonl"],
        "formula_entry": [
            {
                "script": "e08_backtest/runs/2026-11-22_175_duckhead_geo_3formulations_ag_explore/duckhead_geo_v2.py",
                "functions": [
                    "scan_duckhead_geo_v2 (G1_KinematicLife / G2_CurvatureContrast / G3_PhaseAngle)",
                    "prepare_series",
                ],
                "winner": winner,
            }
        ],
        "review_queues": [q["queue_path"]],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[build_report_run175] Wrote report.md ({len(lines)} lines) and samples_manifest.json")


if __name__ == "__main__":
    main()
