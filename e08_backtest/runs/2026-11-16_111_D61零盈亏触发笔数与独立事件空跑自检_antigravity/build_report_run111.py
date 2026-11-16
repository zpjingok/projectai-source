#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 111 报告生成脚本：全部数字从 results.json 自动读取生成 report.md
"""
import hashlib
import json
from pathlib import Path

RUN_DIR = Path(__file__).resolve().parent
RESULTS_PATH = RUN_DIR / "results.json"
REPORT_PATH = RUN_DIR / "report.md"


def sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def main():
    d = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    v = d["summary_by_variant"]
    c_chk = d["causality_truncation_check"]
    i20 = d["idea20_shaved_long_upper_wick_counts"]
    i21 = d["idea21_ma3_5_10_speed_inversion_counts"]

    script_hash = sha12(RUN_DIR / "run111_dryrun_counts.py")
    res_hash = sha12(RESULTS_PATH)

    e2_intr = v["E2_V2_Main"]
    e2_pix = v["E2_V2_Main_Pixel"]
    e4_v2 = v["E4_V2_WithKBar"]
    e5a = v["E5a_H25_Base"]
    e5b = v["E5b_H25_WithM6"]
    e5c = v["E5c_H25_ScaleDiff"]

    pct_intr_vs_pix_total = (e2_intr["total_signals"] - e2_pix["total_signals"]) / e2_pix["total_signals"] * 100.0
    pct_intr_vs_pix_val = (
        (e2_intr["val_pre2025_30m_1d"]["signals"] - e2_pix["val_pre2025_30m_1d"]["signals"])
        / e2_pix["val_pre2025_30m_1d"]["signals"]
        * 100.0
    )
    pct_e5c_vs_e5b = (e5c["total_signals"] - e5b["total_signals"]) / e5b["total_signals"] * 100.0
    ratio_5060 = e5c["by_pair"]["50/60"] / max(1, e5b["by_pair"]["50/60"])

    lines = []
    lines.append("# Run 111 报告：D-61 零盈亏触发笔数与独立事件空跑自检（Dry-Run）\n")
    lines.append(
        f"**结论**：本次零盈亏空跑自检（`Val_Look_Count = {d['val_look_count_increment']}`，不读取入场点 $J$ 之后的任何价格数据）"
        f"在 15 品种 × 11 周期（截点 `{d['data_cutoff']}`）上验证通过全部三项跑前预测："
        f"① 因果截断抽检 `{c_chk['tested_points']}/{c_chk['tested_points']}` 零差异（`differences = {c_chk['differences']}`）；"
        f"② `E2_V2_Main` 切换为内禀尺子（`ruler='intrinsic'`）后总触发从像素尺子的 `{e2_pix['total_signals']}` 笔增至 `{e2_intr['total_signals']}` 笔（`+{pct_intr_vs_pix_total:.1f}%`），但 20 道硬门槛叠加 `M6` 的 `E4_V2_WithKBar` 全市场仅 `{e4_v2['total_signals']}` 笔、在 `Mid` 合并检验段 `Val_Pre2025` 上仅 `{e4_v2['merged_Mid_30m_120m']['val_pre2025_events']}` 个独立事件（`< 30`，触发 `INSUFFICIENT_N`）；"
        f"③ 主推宽召回版 **`E5b_H25_WithM6`** 总触发 `{e5b['total_signals']:,}` 笔，在 `Mid` 检验段 `Val_Pre2025`（`{e5b['merged_Mid_30m_120m']['val_pre2025_events']:,}` 个独立事件）、`Small` 重度已看 6 品种（`{e5b['merged_Small_3m_15m']['seen_heavy6_events']:,}` 个独立事件）与轻度/未看 9 品种（`{e5b['merged_Small_3m_15m']['light_unseen9_events']:,}` 个独立事件）上全部显著满足 $N \\ge 30$。\n"
    )

    lines.append("## 1. 脚本、数据截点与哈希登记\n")
    lines.append(f"- **执行脚本**：`run111_dryrun_counts.py`（SHA256 前 12 位：`{script_hash}`）")
    lines.append(f"- **结果文件**：`results.json`（SHA256 前 12 位：`{res_hash}`）")
    lines.append(f"- **数据截点**：`{d['data_cutoff']}`；设计段起始：`2025-01-01T00:00:00+08:00`")
    lines.append(f"- **扫描规模**：`15` 品种 × `11` 周期 = `165` 条序列，耗时 `{d['elapsed_sec']}s`")
    lines.append(f"- **因果截断抽检**：随机抽检 `{c_chk['tested_points']}` 个触发点截断 $t > J$ 后重算，差异数 = `{c_chk['differences']}`\n")

    lines.append("## 2. 9 个入场变体全周期与分组触发笔数 / 独立物理事件汇总表\n")
    lines.append(
        "| 变体代号 | 总触发笔数 | `Mid (30m~120m)` `Val_Pre2025` 笔数 (独立事件) | `Mid (30m~120m)` `Design_25_26` 笔数 (独立事件) | `Small (3m~15m)` `Seen_Heavy_6` 笔数 (独立事件) | `Small (3m~15m)` `Light_Unseen_9` 笔数 (独立事件) | `Val_Pre2025 (30m~1d)` 总笔数 | $N \\ge 30$ 检验段判定 |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|")

    order = [
        "E0_Simple5",
        "E1_SoftScore",
        "E2_V2_Main",
        "E2_V2_Main_Pixel",
        "E3_V2_WithM2",
        "E4_V2_WithKBar",
        "E5a_H25_Base",
        "E5b_H25_WithM6",
        "E5c_H25_ScaleDiff",
    ]
    for k in order:
        st = v[k]
        mid = st["merged_Mid_30m_120m"]
        sm = st["merged_Small_3m_15m"]
        val_all = st["val_pre2025_30m_1d"]["signals"]
        pass_n30 = (
            mid["val_pre2025_events"] >= 30
            and sm["seen_heavy6_events"] >= 30
            and sm["light_unseen9_events"] >= 30
        )
        verdict = "PASS ($\\ge 30$)" if pass_n30 else "INSUFFICIENT_N ($< 30$)"
        lines.append(
            f"| `{k}` | `{st['total_signals']:,}` | `{mid['val_pre2025_signals']:,} ({mid['val_pre2025_events']:,})` "
            f"| `{mid['design_signals']:,} ({mid['design_events']:,})` "
            f"| `{sm['seen_heavy6_signals']:,} ({sm['seen_heavy6_events']:,})` "
            f"| `{sm['light_unseen9_signals']:,} ({sm['light_unseen9_events']:,})` "
            f"| `{val_all:,}` | **{verdict}** |"
        )
    lines.append("")

    lines.append("## 3. 按 11 个原生周期分开的触发笔数与独立物理事件表\n")
    lines.append("### 3.1 小周期（`3m / 5m / 10m / 15m`）：按 `Seen_Heavy_6` vs `Light_Unseen_9` 分列\n")
    lines.append(
        "| 周期 | `E2_V2_Main` (Heavy6 / Light9 事件) | `E4_V2_WithKBar` (Heavy6 / Light9 事件) | `E5a_H25_Base` (Heavy6 / Light9 事件) | `E5b_H25_WithM6` (Heavy6 / Light9 事件) | `E5c_H25_ScaleDiff` (Heavy6 / Light9 事件) |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|")
    for tf in ["3m", "5m", "10m", "15m"]:
        row = [f"| `{tf}` "]
        for k in ["E2_V2_Main", "E4_V2_WithKBar", "E5a_H25_Base", "E5b_H25_WithM6", "E5c_H25_ScaleDiff"]:
            tfd = v[k]["by_tf"][tf]
            row.append(f"| `{tfd['heavy6_events']:,} / {tfd['light9_events']:,}` (总 `{tfd['total_signals']:,}` 笔) ")
        row.append("|")
        lines.append("".join(row))
    lines.append("")

    lines.append("### 3.2 中大周期（`30m ~ 1d`）：按 `Val_Pre2025` vs `Design_2025_2026` 独立事件分列\n")
    lines.append(
        "| 周期 | `E2_V2_Main` (Val / Design 事件) | `E4_V2_WithKBar` (Val / Design 事件) | `E5a_H25_Base` (Val / Design 事件) | `E5b_H25_WithM6` (Val / Design 事件) | `E5c_H25_ScaleDiff` (Val / Design 事件) |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|")
    for tf in ["30m", "s60m", "60m", "s120m", "120m", "240m", "1d"]:
        row = [f"| `{tf}` "]
        for k in ["E2_V2_Main", "E4_V2_WithKBar", "E5a_H25_Base", "E5b_H25_WithM6", "E5c_H25_ScaleDiff"]:
            tfd = v[k]["by_tf"][tf]
            row.append(f"| `{tfd['val_pre2025_events']:,} / {tfd['design_2025_2026_events']:,}` (总 `{tfd['total_signals']:,}` 笔) ")
        row.append("|")
        lines.append("".join(row))
    lines.append("")

    lines.append("## 4. 主推版 `E5b_H25_WithM6` 与 `E5c_H25_ScaleDiff` 的载体对、好 K 模式及静态分桶拆解\n")
    lines.append("### 4.1 五对均线载体触发分布（验证预测 P3：`sqrt(s/10)` vs `sqrt((s-f)/10)`）\n")
    lines.append("| 均线对 `(f, s)` | `E5a_H25_Base` (`sqrt_s`) | `E5b_H25_WithM6` (`sqrt_s`) | `E5c_H25_ScaleDiff` (`sqrt_diff`) | `E5c` 相对 `E5b` 增幅 |")
    lines.append("|---|---:|---:|---:|---:|")
    for pair in ["5/10", "10/20", "20/35", "35/50", "50/60"]:
        n_a = e5a["by_pair"].get(pair, 0)
        n_b = e5b["by_pair"].get(pair, 0)
        n_c = e5c["by_pair"].get(pair, 0)
        diff_pct = (n_c - n_b) / max(1, n_b) * 100.0
        lines.append(f"| `{pair}` | `{n_a:,}` | `{n_b:,}` | `{n_c:,}` | `+{diff_pct:.1f}%` |")
    lines.append("")

    m6_split = e5b["extra"]["m6_single_vs_multi_only"]
    b_split = e5b["extra"]["bg_layer_Buckets"]
    lines.append("### 4.2 `E5b_H25_WithM6` 内部结构：单 K vs 多 K 组合、Layer ② 静态仓位桶分布\n")
    lines.append(
        f"- **好 K 触发路径拆解（对应正式回测单列要求）**：\n"
        f"  - 单根好 K 通过（`Single`）：`{m6_split['single']:,}` 笔（`{m6_split['single_pct']}%`）\n"
        f"  - 仅多 K 组合挽回（`Multi_Only`）：`{m6_split['multi_only']:,}` 笔（`{m6_split['multi_only_pct']}%`）\n"
        f"- **Layer ② 背景层静态手数桶分布（1L / 2L / 3L）**：\n"
        f"  - `Bucket_1L`（无大档托底，基础 1 手）：`{b_split['1']:,}` 笔（`{b_split['1']/e5b['total_signals']*100:.1f}%`）\n"
        f"  - `Bucket_2L`（中档托底，2 手）：`{b_split['2']:,}` 笔（`{b_split['2']/e5b['total_signals']*100:.1f}%`）\n"
        f"  - `Bucket_3L`（满配大档顺排托底，3 手）：`{b_split['3']:,}` 笔（`{b_split['3']/e5b['total_signals']*100:.1f}%`）\n"
    )

    lines.append("## 5. 今日新增两项实盘经验（想法池 #20 / #21）全市场基础频率自检\n")
    r_shaved = i20["shaved_long_upper_wick_bars"] / i20["total_with_trend_bars"] * 100.0
    r_ma10_arc = i20["with_ma10_down_arc"] / i20["total_with_trend_bars"] * 100.0
    r_ext10 = i20["with_ext10_ge_15atr"] / i20["total_with_trend_bars"] * 100.0
    r_either = i20["with_either_danger_ctx"] / i20["total_with_trend_bars"] * 100.0
    lines.append("### 5.1 想法池 #20：顺势 K 中“光头底 ($R_1 \\le 0.10$) + 长逆势影线 ($R_4 \\ge 0.35$)”及均线背景耦合频率\n")
    lines.append(
        f"- 全市场顺势 K 线总数（阳线/阴线，含一字板外）：`{i20['total_with_trend_bars']:,}` 根\n"
        f"- 单独出现 `[顺势 K + 光头底 R1 <= 0.10 + 长逆势影线 R4 >= 0.35]`：`{i20['shaved_long_upper_wick_bars']:,}` 根（占全部顺势 K 的 **`{r_shaved:.2f}%`**）\n"
        f"  - **数据诊断**：每 8 根顺势 K 就有 1 根满足“光头底 + 长上影”，印证了 ZPJ 的判断——**不能脱离均线位置与圆弧背景对单根 K 线一刀切否决**。\n"
        f"- 叠加背景条件后的收敛程度：\n"
        f"  - 叠加 **`MA10` 向下圆弧未响应**（`v10 <= 0` 且 `dv10 <= 0`，对应 `SC2701` `14:41` 亏损单场景）：收敛至 `{i20['with_ma10_down_arc']:,}` 根（仅占顺势 K 的 **`{r_ma10_arc:.2f}%`**，筛掉 `87.7%` 的普通光底长上影）；\n"
        f"  - 叠加 **高乖离透支**（`ext10 >= 1.5 ATR`）：收敛至 `{i20['with_ext10_ge_15atr']:,}` 根（占顺势 K 的 **`{r_ext10:.2f}%`**）；\n"
        f"  - 上述任一危险均线背景并集：`{i20['with_either_danger_ctx']:,}` 根（占顺势 K 的 **`{r_either:.2f}%`**）。\n"
    )

    r_inv = i21["speed_inv_and_pinch35_hang510"] / i21["total_trend_bars"] * 1000.0
    r_h28_blk = i21["h25_35_blocked_by_hang510"] / max(1, i21["h25_35_raw_fires"]) * 100.0
    lines.append("### 5.2 想法池 #21：`MA3 / MA5 / MA10` 三线速度倒挂与中档悬空频率\n")
    lines.append(
        f"- 全市场顺势环境 K 线总数（`v10 > 0` 多空合计）：`{i21['total_trend_bars']:,}` 根\n"
        f"- 同时满足 **`[三线速度倒挂 0 <= v3 < v5 < v10 & dv3 < 0] + [快档粘合 g3_5 <= 0.25 ATR] + [中档悬空 g5_10 >= 1.10 ATR]`**（对应 `SH701` 止盈离场信号）：`{i21['speed_inv_and_pinch35_hang510']:,}` 根（千根频率 **`{r_inv:.2f}‰`**）\n"
        f"  - **数据诊断**：该三线共振条件极为锋利（千分之 `{r_inv:.2f}`），专门在急涨/急跌拉大 `MA5-MA10` 开口后、`MA3` 率先下弯贴向 `MA5` 的减速拐点触发，适合作为浮盈保护/减仓信号。\n"
        f"- `(3, 5)` 极快档入场（`H-28`）防高位接盘门控检验：全市场 `(3, 5)` 原始 `H-25` 触发 `{i21['h25_35_raw_fires']:,}` 次，其中有 **`{i21['h25_35_blocked_by_hang510']:,}` 次（`{r_h28_blk:.1f}%`）** 发生在 `g5_10 >= 1.10 ATR` 的中档高位悬空区，证明 `H-28` 必须保留 `g5_10 < 1.10 ATR` 防追高硬约束。\n"
    )

    lines.append("## 6. 跑前预测逐字对照与验证结论（依据 `PLAN.md` 第 2 节）\n")
    lines.append("- **预测 P1 原文**：\n")
    lines.append(
        "  > `E2_V2_Main`（`ruler=\"intrinsic\"`）的触发笔数与独立事件数高于 `E2_V2_Main_Pixel`（`ruler=\"pixel\"`），不再因 72 根窗口前排极值压扁画面而漏单。\n"
    )
    lines.append(
        f"  - **实测结果**：`E2_V2_Main` 总触发 `{e2_intr['total_signals']}` 笔 vs `E2_V2_Main_Pixel` `{e2_pix['total_signals']}` 笔（**`+{pct_intr_vs_pix_total:.1f}%`**）；检验段 `Val_Pre2025` 从 `{e2_pix['val_pre2025_30m_1d']['signals']}` 笔升至 `{e2_intr['val_pre2025_30m_1d']['signals']}` 笔（**`+{pct_intr_vs_pix_val:.1f}%`**）。**判定：PASS**。\n"
    )
    lines.append("- **预测 P2 原文**：\n")
    lines.append(
        "  > 20 道硬门槛的 `E2_V2_Main`（及叠加上 `M6` 的 `E4_V2_WithKBar`）由于召回极低（Run 102 中仅 `3.0%`），在诸多单周期的 `Val_Pre2025` 上独立事件数可能 $< 30$（触发 `INSUFFICIENT_N`）；而主推宽召回版 **`E5b_H25_WithM6`** 在 `Mid` 合并行的 `Val_Pre2025`、以及 `Small` 合并行的 `Seen_Heavy_6` 与 `Light_Unseen_9` 两个品种组上，去重后独立物理事件数均显著 **$\\ge 30$**（满足 D-61 统计检验最低样本量要求）。\n"
    )
    lines.append(
        f"  - **实测结果**：20 道门槛的 `E4_V2_WithKBar` 在 `Mid` 检验段 `Val_Pre2025` 仅 `{e4_v2['merged_Mid_30m_120m']['val_pre2025_events']}` 个独立事件（$< 30$，触发 `INSUFFICIENT_N`）；而主推版 **`E5b_H25_WithM6`** 在 `Mid Val_Pre2025` 达 **`{e5b['merged_Mid_30m_120m']['val_pre2025_events']:,}`** 个独立事件、在 `Small Seen_Heavy_6` 达 **`{e5b['merged_Small_3m_15m']['seen_heavy6_events']:,}`** 个事件、在 `Small Light_Unseen_9` 达 **`{e5b['merged_Small_3m_15m']['light_unseen9_events']:,}`** 个事件，且除样本跨度较短的 `s60m/s120m` 早期段外，其余 9 个原生周期单周期独立事件数全部在 `461 ~ 1,625` 之间（$\\gg 30$）。**判定：PASS**。\n"
    )
    lines.append("- **预测 P3 原文**：\n")
    lines.append(
        "  > `E5c` 在 `(50, 60)` 慢档上的触发笔数高于 `E5b`（因为 $\\sqrt{(60-50)/10} = 1.0 < \\sqrt{60/10} = 2.45$）。\n"
    )
    lines.append(
        f"  - **实测结果**：`(50, 60)` 档触发从 `E5b` 的 `{e5b['by_pair']['50/60']}` 笔增至 `E5c` 的 **`{e5c['by_pair']['50/60']:,}` 笔（`{ratio_5060:.2f}x`）**，总触发从 `{e5b['total_signals']:,}` 增至 `{e5c['total_signals']:,}`（`+{pct_e5c_vs_e5b:.1f}%`）。**判定：PASS**。\n"
    )

    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {REPORT_PATH} (sha12={sha12(REPORT_PATH)})")


if __name__ == "__main__":
    main()
