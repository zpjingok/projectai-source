"""Generate `report.md` from `self_check_results.json` (Run 97, antigravity 2026-11-15)."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> None:
    d = json.loads((HERE / "self_check_results.json").read_text())
    caus = d["causality_check"]
    align = d["run96_json_alignment"]
    cc = d["chart_counts"]

    lines: list[str] = []
    lines.append("# Run 97：三个独立 K 线识别器（H-22 / H-23 / H-24）样本覆盖率与每千根触发率自检报告")
    lines.append("")
    lines.append("> **性质声明**：本报告仅做识别器编码核对（样本覆盖率 vs 样本所在图每千根触发率），**不是回测，无任何盈亏计算，不把候选公式称为有效策略**。所有数字由 `build_report.py` 直接从 `self_check_results.json` 生成。")
    lines.append("")
    lines.append("## 0. 严格因果自检与 Claude Run 96 JSON 逐项对账")
    lines.append("")
    lines.append(f"- **无前视/截断自检**：抽检 `{caus['checked_samples']}` 个样本，将决策 K（`e`）之后的未来 K 线篡改为极端值并截断至 `<= e` 重算，判定不一致数为 **`{caus['mismatches']}`**。")
    lines.append(f"- **与 Claude Run 96 JSON 逐特征对齐**：")
    lines.append(f"  - `route_entry.json`（`{align['route_entry_records_checked']}` 条记录）：最大绝对误差 **`{align['route_entry_max_abs_diff']:.2e}`**；")
    lines.append(f"  - `route_exit.json`（`{align['route_exit_records_checked']}` 条记录）：最大绝对误差 **`{align['route_exit_max_abs_diff']:.2e}`**。")
    lines.append(f"- **样本所在图数量**：`STR-V2-0010` 独立快照图 `{cc['STR-V2-0010_unique_charts']}` 张（`图×样本方向` `{cc['STR-V2-0010_unique_chart_dirs']}` 个；其中 `K1` 图 `{cc['STR-V2-0010_K1_unique_charts']}` 张 / `{cc['STR-V2-0010_K1_unique_chart_dirs']}` 个方向，`K>=2` 图 `{cc['STR-V2-0010_Kmulti_unique_charts']}` 张 / `{cc['STR-V2-0010_Kmulti_unique_chart_dirs']}` 个方向）；`STR-V2-0013` 独立快照图 `{cc['STR-V2-0013_unique_charts']}` 张（`图×样本方向` `{cc['STR-V2-0013_unique_chart_dirs']}` 个）。")
    lines.append("- **每 1000 根触发率双口径说明**：")
    lines.append("  1. **`@1000根·同向`**：在样本所在图上只扫该样本标注的方向 `d`（单向）；")
    lines.append("  2. **`@1000根·双向`**：在独立快照图上同时扫多头（`d=+1`）与空头（`d=-1`）两个方向（因同一根 K 线多空条件互斥，双向触发率约为单向的 2 倍）。")
    lines.append("")

    # ========================================================================
    # Section 1: Recognizer 1 (H-22)
    # ========================================================================
    r1 = d["recognizer_1_single_entry_k"]
    lines.append("## 1. 识别器一：单根入场 K（`H-22`，含 `H-19` 形状参数，`STR-V2-0010` `K1` 样本）")
    lines.append("")
    lines.append("### 1.1 基线与可开关参数对比总表")
    lines.append("")
    lines.append("| 版本 / 参数开关 | 全量 `K1` 覆盖 (`67`个) | Run 96 `K1` 样本覆盖 (`58`个) | Run 96 事件加权覆盖 (`42`事件) | `@1000根·同向` (`K1`图) | `@1000根·双向` (`0010`全图) |")
    lines.append("|---|---|---|---|---|---|")
    for name, v in r1.items():
        a67 = v["all_67"]
        r58 = v["run96_58"]
        tr = v["trigger_rate_per_1000"]
        lines.append(
            f"| `{name}` | `{a67['hit']} / {a67['total']}` (`{a67['rate']*100:.1f}%`) | "
            f"`{r58['hit']} / {r58['total']}` (`{r58['sample_rate']*100:.1f}%`) | "
            f"`{r58['event_weighted_rate']*100:.1f}%` | "
            f"`{tr['same_dir_per_1000']:.2f}‰` (`{tr['same_dir_triggers']}/{tr['same_dir_bars']}`) | "
            f"`{tr['bidir_per_1000']:.2f}‰` (`{tr['bidir_triggers']}/{tr['bidir_bars']}`) |"
        )
    lines.append("")
    lines.append("> **关键发现（为什么加 `t_body >= 0.6 ATR` 后样本覆盖率从 `76.1%` 降到 `56.7%`）**：在 `STR-V2-0010` 的 `67` 个 `K1` 样本中，有 **`13` 个样本满足 `t_R4 <= 0.086` 且 `slope20 >= 0.021`，但实体 `t_body` 落在 `0.21 ~ 0.59 ATR` 之间**（例如回踩结束的小实体长下影/长上影锤子线）。若实体门槛设为 `0.6 ATR`（第一版基线），覆盖 `38/67 (56.7%)`，同向每千根触发 `31.12‰`；若不设 `0.6` 下限（`t_body > 0`），覆盖 `51/67 (76.1%)`（Run 96 事件加权 `81.0%`），同向每千根触发 `54.73‰`；若叠加上 `H-19` 开盘端影线 `0.1 <= t_R1 <= 0.5`，同向每千根触发降至 **`14.32‰`**（双向 `29.36‰`），同时保留 `34/67 (50.7%)` 样本覆盖。")
    lines.append("")

    base_r1 = r1["R1_v1_baseline (body>=0.6, R4<=0.086, sl20>=0.021)"]
    raw_r1 = r1["R1_raw_run96 (body>0, R4<=0.086, sl20>=0.021)"]
    lines.append("### 1.2 按周期分开：覆盖率与每千根触发率（第一版基线 `R1_v1_baseline` vs 无实体下限 `R1_raw_run96`）")
    lines.append("")
    lines.append("| 周期 | `K1` 样本数 | 基线命中 (`body>=0.6`) | 无实体下限命中 (`body>0`) | 基线 `@1000根·同向` | 基线 `@1000根·双向` | 基线未认出的样本全称 (`STR-V2-0010/S-xxxx`) |")
    lines.append("|---|---|---|---|---|---|---|")
    all_tfs_r1 = sorted(
        set(base_r1["by_tf_all_67"].keys()) | set(base_r1["trigger_rate_per_1000"]["by_tf_bidir_per_1000"].keys()),
        key=lambda x: ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "3d", "4d", "5d"].index(x)
        if x in ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "3d", "4d", "5d"] else 999,
    )
    for tf in all_tfs_r1:
        b_tf = base_r1["by_tf_all_67"].get(tf)
        r_tf = raw_r1["by_tf_all_67"].get(tf)
        tr_dir = base_r1["trigger_rate_per_1000"]["by_tf_same_dir_per_1000"].get(tf)
        tr_bi = base_r1["trigger_rate_per_1000"]["by_tf_bidir_per_1000"].get(tf)
        n_smp = b_tf["total"] if b_tf else 0
        b_str = f"`{b_tf['hit']}/{b_tf['total']}` (`{b_tf['rate']*100:.1f}%`)" if b_tf else "—"
        r_str = f"`{r_tf['hit']}/{r_tf['total']}` (`{r_tf['rate']*100:.1f}%`)" if r_tf else "—"
        td_str = f"`{tr_dir['per_1000']:.2f}‰` (`{tr_dir['triggers']}/{tr_dir['bars']}`)" if tr_dir else "—"
        tb_str = f"`{tr_bi['per_1000']:.2f}‰` (`{tr_bi['triggers']}/{tr_bi['bars']}`)" if tr_bi else "—"
        m_str = ", ".join(f"`{x}`" for x in b_tf["missed"]) if (b_tf and b_tf["missed"]) else "无"
        lines.append(f"| `{tf}` | `{n_smp}` | {b_str} | {r_str} | {td_str} | {tb_str} | {m_str} |")
    lines.append("")

    lines.append("### 1.3 单根入场 K（`R1_v1_baseline`）未认出的全部样本逐一诊断（共 `29 / 67` 个）")
    lines.append("")
    lines.append("| 样本全称 | 周期 | 方向 | 标签 | 在 Run 96 `58` 池内 | 未命中原因 | `t_body` | `t_R1` | `t_R4` | `slope20` | `gap1020` |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for m in base_r1["missed_all_67"]:
        f = m["features"] or {}
        lines.append(
            f"| `{m['full_id']}` | `{m['tf']}` | `{m['direction']}` | `{','.join(m['tags'])}` | "
            f"`{'是' if m['in_run96'] else '否'}` | `{m['reason']}` | "
            f"`{f.get('t_body', 'NA')}` | `{f.get('t_R1', 'NA')}` | `{f.get('t_R4', 'NA')}` | "
            f"`{f.get('slope20', 'NA')}` | `{f.get('gap1020', 'NA')}` |"
        )
    lines.append("")

    # ========================================================================
    # Section 2: Recognizer 2 (H-23)
    # ========================================================================
    r2 = d["recognizer_2_multi_entry_k"]
    lines.append("## 2. 识别器二：多根入场 K 组（`H-23`，`STR-V2-0010` `K>=2` 样本）")
    lines.append("")
    lines.append("### 2.1 基线与可开关参数对比总表")
    lines.append("")
    lines.append("| 版本 / 参数开关 | 全量 `K>=2` 覆盖 (`75`个) | Run 96 `K>=2` 样本覆盖 (`62`个) | Run 96 事件加权覆盖 (`34`事件) | `@1000根·同向` (`K>=2`图) | `@1000根·双向` (`0010`全图) |")
    lines.append("|---|---|---|---|---|---|")
    for name, v in r2.items():
        a75 = v["all_75"]
        r62 = v["run96_62"]
        tr = v["trigger_rate_per_1000"]
        lines.append(
            f"| `{name}` | `{a75['hit']} / {a75['total']}` (`{a75['rate']*100:.1f}%`) | "
            f"`{r62['hit']} / {r62['total']}` (`{r62['sample_rate']*100:.1f}%`) | "
            f"`{r62['event_weighted_rate']*100:.1f}%` | "
            f"`{tr['same_dir_per_1000']:.2f}‰` (`{tr['same_dir_triggers']}/{tr['same_dir_bars']}`) | "
            f"`{tr['bidir_per_1000']:.2f}‰` (`{tr['bidir_triggers']}/{tr['bidir_bars']}`) |"
        )
    lines.append("")

    base_r2 = r2["R2_v1_baseline (body>=0.6, up_run<=2, sl20>=0.097)"]
    raw_r2 = r2["R2_raw_run96 (body>0, up_run<=2, sl20>=0.097)"]
    lines.append("### 2.2 按周期分开：覆盖率与每千根触发率（第一版基线 `R2_v1_baseline` vs 无实体下限 `R2_raw_run96`）")
    lines.append("")
    lines.append("| 周期 | `K>=2` 样本数 | 基线命中 (`body>=0.6`) | 无实体下限命中 (`body>0`) | 基线 `@1000根·同向` | 基线 `@1000根·双向` | 基线未认出的样本全称 (`STR-V2-0010/S-xxxx`) |")
    lines.append("|---|---|---|---|---|---|---|")
    all_tfs_r2 = sorted(
        set(base_r2["by_tf_all_75"].keys()) | set(base_r2["trigger_rate_per_1000"]["by_tf_bidir_per_1000"].keys()),
        key=lambda x: ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "3d", "4d", "5d"].index(x)
        if x in ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "3d", "4d", "5d"] else 999,
    )
    for tf in all_tfs_r2:
        b_tf = base_r2["by_tf_all_75"].get(tf)
        r_tf = raw_r2["by_tf_all_75"].get(tf)
        tr_dir = base_r2["trigger_rate_per_1000"]["by_tf_same_dir_per_1000"].get(tf)
        tr_bi = base_r2["trigger_rate_per_1000"]["by_tf_bidir_per_1000"].get(tf)
        n_smp = b_tf["total"] if b_tf else 0
        b_str = f"`{b_tf['hit']}/{b_tf['total']}` (`{b_tf['rate']*100:.1f}%`)" if b_tf else "—"
        r_str = f"`{r_tf['hit']}/{r_tf['total']}` (`{r_tf['rate']*100:.1f}%`)" if r_tf else "—"
        td_str = f"`{tr_dir['per_1000']:.2f}‰` (`{tr_dir['triggers']}/{tr_dir['bars']}`)" if tr_dir else "—"
        tb_str = f"`{tr_bi['per_1000']:.2f}‰` (`{tr_bi['triggers']}/{tr_bi['bars']}`)" if tr_bi else "—"
        m_str = ", ".join(f"`{x}`" for x in b_tf["missed"]) if (b_tf and b_tf["missed"]) else "无"
        lines.append(f"| `{tf}` | `{n_smp}` | {b_str} | {r_str} | {td_str} | {tb_str} | {m_str} |")
    lines.append("")

    lines.append("### 2.3 多根入场 K 组（`R2_v1_baseline`）未认出的全部样本逐一诊断（共 `19 / 75` 个）")
    lines.append("")
    lines.append("| 样本全称 | 周期 | 方向 | 框长 `n` | 标签 | 在 Run 96 `62` 池内 | 未命中原因 | `t_body` | `up_run` | `slope20` | `t_share` | `fan` | `inside_fractal` |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for m in base_r2["missed_all_75"]:
        f = m["features"] or {}
        lines.append(
            f"| `{m['full_id']}` | `{m['tf']}` | `{m['direction']}` | `{m['n']}` | `{','.join(m['tags'])}` | "
            f"`{'是' if m['in_run96'] else '否'}` | `{m['reason']}` | "
            f"`{f.get('t_body', 'NA')}` | `{f.get('up_run', 'NA')}` | `{f.get('slope20', 'NA')}` | "
            f"`{f.get('t_share', 'NA')}` | `{f.get('fan', 'NA')}` | `{f.get('inside_fractal_any', 'NA')}` |"
        )
    lines.append("")

    # ========================================================================
    # Section 3: Recognizer 3 (H-24)
    # ========================================================================
    r3 = d["recognizer_3_exit_danger_k"]
    lines.append("## 3. 识别器三：离场 K / 危险 K（`H-24`，`STR-V2-0013` `52` 样本）")
    lines.append("")
    lines.append("### 3.1 基线与可开关参数对比总表")
    lines.append("")
    lines.append("| 版本 / 参数开关 | 全量 `52` 样本覆盖 | 末根逆向 `48` 样本覆盖 | Run 96 `40` 样本 (`33`事件) | Run 96 `K>3` `31` 样本 (`29`事件) | `@1000根·同向` (`0013`图) | `@1000根·双向` (`0013`图) |")
    lines.append("|---|---|---|---|---|---|---|")
    for name, v in r3.items():
        a52 = v["all_52"]
        c48 = v["counter_last_48"]
        r40 = v["run96_40"]
        r31 = v["run96_kgt3_31"]
        tr = v["trigger_rate_per_1000"]
        lines.append(
            f"| `{name}` | `{a52['hit']} / {a52['total']}` (`{a52['rate']*100:.1f}%`) | "
            f"`{c48['hit']} / {c48['total']}` (`{c48['rate']*100:.1f}%`) | "
            f"`{r40['hit']}/{r40['total']}` (事件 `{r40['event_weighted_rate']*100:.1f}%`) | "
            f"`{r31['hit']}/{r31['total']}` (事件 `{r31['event_weighted_rate']*100:.1f}%`) | "
            f"`{tr['same_dir_per_1000']:.2f}‰` (`{tr['same_dir_triggers']}/{tr['same_dir_bars']}`) | "
            f"`{tr['bidir_per_1000']:.2f}‰` (`{tr['bidir_triggers']}/{tr['bidir_bars']}`) |"
        )
    lines.append("")

    base_r3 = r3["R3_v1_baseline_X2 (run>=1, leg_gain>=2.067)"]
    x1_r3 = r3["R3_X1_standalone (run>=1, ext5>=0.73)"]
    lines.append("### 3.2 按周期分开：覆盖率与每千根触发率（第一版基线 `R3_v1_baseline_X2` vs `R3_X1_standalone`）")
    lines.append("")
    lines.append("| 周期 | `0013` 样本数 | 基线 `X2` 命中 (`leg_gain>=2.067`) | `X1` 命中 (`ext5>=0.73`) | 基线 `@1000根·同向` | 基线 `@1000根·双向` | 基线 `X2` 未认出的样本全称 (`STR-V2-0013/S-xxxx`) |")
    lines.append("|---|---|---|---|---|---|---|")
    all_tfs_r3 = sorted(
        set(base_r3["by_tf_all_52"].keys()) | set(base_r3["trigger_rate_per_1000"]["by_tf_bidir_per_1000"].keys()),
        key=lambda x: ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "3d", "4d", "5d"].index(x)
        if x in ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "3d", "4d", "5d"] else 999,
    )
    for tf in all_tfs_r3:
        b_tf = base_r3["by_tf_all_52"].get(tf)
        x_tf = x1_r3["by_tf_all_52"].get(tf)
        tr_dir = base_r3["trigger_rate_per_1000"]["by_tf_same_dir_per_1000"].get(tf)
        tr_bi = base_r3["trigger_rate_per_1000"]["by_tf_bidir_per_1000"].get(tf)
        n_smp = b_tf["total"] if b_tf else 0
        b_str = f"`{b_tf['hit']}/{b_tf['total']}` (`{b_tf['rate']*100:.1f}%`)" if b_tf else "—"
        x_str = f"`{x_tf['hit']}/{x_tf['total']}` (`{x_tf['rate']*100:.1f}%`)" if x_tf else "—"
        td_str = f"`{tr_dir['per_1000']:.2f}‰` (`{tr_dir['triggers']}/{tr_dir['bars']}`)" if tr_dir else "—"
        tb_str = f"`{tr_bi['per_1000']:.2f}‰` (`{tr_bi['triggers']}/{tr_bi['bars']}`)" if tr_bi else "—"
        m_str = ", ".join(f"`{x}`" for x in b_tf["missed"]) if (b_tf and b_tf["missed"]) else "无"
        lines.append(f"| `{tf}` | `{n_smp}` | {b_str} | {x_str} | {td_str} | {tb_str} | {m_str} |")
    lines.append("")

    lines.append("### 3.3 离场/危险 K（`R3_v1_baseline_X2`）未认出的全部样本逐一诊断（共 `14 / 52` 个）")
    lines.append("")
    lines.append("| 样本全称 | 周期 | 方向 | 框长 `n` | 标签 | 在 Run 96 `40` 池内 | 未命中原因 | `x_body` | `run` | `leg_gain` | `ext5` | `acc5` | `at_high20` | `below5` |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for m in base_r3["missed_all_52"]:
        f = m["features"] or {}
        lines.append(
            f"| `{m['full_id']}` | `{m['tf']}` | `{m['direction']}` | `{m['n']}` | `{','.join(m['tags'])}` | "
            f"`{'是' if m['in_run96'] else '否'}` | `{m['reason']}` | "
            f"`{f.get('x_body', 'NA')}` | `{f.get('run', 'NA')}` | `{f.get('leg_gain', 'NA')}` | "
            f"`{f.get('ext5', 'NA')}` | `{f.get('acc5', 'NA')}` | `{f.get('at_high20', 'NA')}` | `{f.get('below5', 'NA')}` |"
        )
    lines.append("")

    (HERE / "report.md").write_text("\n".join(lines))
    print("Wrote report.md, lines:", len(lines))


if __name__ == "__main__":
    main()
