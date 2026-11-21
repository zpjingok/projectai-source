"""Build report.md for Run 98 from JSON only (Claude, 2026-11-15)."""
from __future__ import annotations

import json
import statistics
from pathlib import Path

OUT = Path(__file__).resolve().parent
RUN97 = next(OUT.parent.glob("2026-11-15_97_*"))


def pick(d: dict, prefix: str) -> dict:
    return next(v for k, v in d.items() if k.startswith(prefix))


def main() -> None:
    cmp_ = json.loads((OUT / "compare_rerun.json").read_text())
    pr = json.loads((OUT / "probes.json").read_text())
    j97 = json.loads((RUN97 / "self_check_results.json").read_text())
    r1 = pick(j97["recognizer_1_single_entry_k"], "R1_v1_baseline")
    r2 = pick(j97["recognizer_2_multi_entry_k"], "R2_v1_baseline")
    r3 = pick(j97["recognizer_3_exit_danger_k"], "R3_v1_baseline_X2")
    p1, p2, p3, p4, p5 = (
        pr["p1_truncation_full_features"],
        pr["p2_multi_baseline_box_dependence"],
        pr["p3_overlap_r1_r2"],
        pr["p4_shared_decision_bar"],
        pr["p5_report_text_vs_json"],
    )
    body_only = [m for m in r1["missed_all_67"] if m["reason"] == "t_body<0.6"]
    wick = sorted(m["features"]["t_R1"] for m in body_only)
    a = p3["all"]
    L = []
    L.append("# Run 98：复验 Run 97（三个 K 线识别器自检）")
    L.append("")
    L.append("> 不是回测，没有任何盈亏。数字全部由 `make_report.py` 从 `compare_rerun.json`、`probes.json` 和 Run 97 的 `self_check_results.json` 生成。")
    L.append("")
    L.append("## 1. 能不能复现")
    L.append(f"- 三个脚本逐字节拷贝，sha256 一致：{all(v['copy_matches'] for v in cmp_['scripts'].values())}。")
    L.append(f"- 重跑自检得到的 JSON 和 antigravity 的 JSON：数值差异 {cmp_['value_differences']} 处；sha256 相同：{cmp_['their_json_sha256'] == cmp_['my_json_sha256']}（`{cmp_['their_json_sha256'][:16]}…`）。")
    L.append("")
    L.append("## 2. 未来数据（探针 P1）")
    L.append(f"- 在 {p1['points']} 个决策点（全部样本 K + 每张样本图随机 K）上，把序列截到决策 K 再算，比对完整特征（不只是通过 / 不通过）：{p1['feature_dict_comparisons']} 次比对，不一致 {p1['mismatches']} 处。")
    L.append(f"- 故意埋一个偷看下一根的特征：{p1['deliberate_bug_checked']} 次里被抓到 {p1['deliberate_bug_caught']} 次（这个测试抓得到错）。")
    L.append("- Run 97 自带的自检只比对默认参数下的通过 / 不通过，抽 50 个样本；结论相同，但那个测试本身偏弱。")
    L.append("")
    L.append("## 3. 报告文字和 JSON 对不上（探针 P5）")
    L.append("- Run 97 `report.md` 第 1.1 节“关键发现”那段是 `build_report.py` 第 55 行写死的文字，不是从 JSON 生成的。")
    js = p5["json_same_dir_per_1000"]
    L.append(f"- 段落里的每千根触发：{p5['paragraph_per_1000_numbers']}；JSON：[{js['baseline']}, {js['raw']}, {js['baseline+R1_in']}, {js['baseline+R1_in_bidir']}]。")
    jb = p5["json_missed_only_by_body"]
    L.append(f"- 段落说 13 个只差实体的样本实体在 {p5['paragraph_body_range_claimed']} ATR；JSON：{jb['n']} 个，{jb['min']} ~ {jb['max']} ATR。")
    L.append("- 表格里的数字和 JSON 一致（表格是脚本生成的）。")
    L.append("")
    L.append("## 4. “多根入场”基线其实是单根条件（探针 P2、P3、P4）")
    L.append(f"- 把框长从 4 换成 2 / 3 / 5 / 6：{p2['bar_dir_boxlen_checks']} 次检查里，通过 / 不通过变了 {p2['pass_changed_by_box_len']} 次。基线三个条件（末根实体、连续顺势 K ≤ 2、MA20 斜率）都只看末根和均线，不看框。")
    L.append(f"- 在 `STR-V2-0010` 全部样本图上（{a['bars']} 根 K，多空都扫）：单根基线命中 {a['r1']}，多根基线命中 {a['r2']}，两者同时命中 {a['both']}。")
    L.append(f"  - 单根命中里 {a['share_of_r1_also_r2']:.1%} 同时是多根命中；多根命中里 {a['share_of_r2_also_r1']:.1%} 同时是单根命中；只有多根命中的 {a['r2_only']}，只有单根命中的 {a['r1_only']}。")
    L.append(f"  - 两个识别器合起来每 1000 根 K 触发 {a['union_per_1000_bars']} 根。")
    L.append(f"- 样本本身也重叠：{p4['kmulti_samples']} 个多根样本里，{p4['kmulti_whose_last_bar_is_a_k1_sample']} 个的最后一根就是某个单根样本的那根 K。")
    L.append("")
    L.append("| 周期 | K 数 | 单根命中 | 多根命中 | 同时命中 | 单根里也是多根 | 合计每千根 |")
    L.append("|---|---|---|---|---|---|---|")
    for tf, v in p3["by_tf"].items():
        L.append(f"| `{tf}` | {v['bars']} | {v['r1']} | {v['r2']} | {v['both']} | {v['share_of_r1_also_r2']:.1%} | {v['union_per_1000_bars']} |")
    L.append("")
    L.append("## 5. 识别器单独用有多松（Run 97 JSON）")
    for name, r in (("单根入场 H-22", r1), ("多根入场 H-23", r2), ("危险K H-24", r3)):
        t = r["trigger_rate_per_1000"]
        L.append(f"- {name} 基线：多空都扫每 1000 根触发 {t['bidir_per_1000']}（{t['bidir_triggers']} / {t['bidir_bars']}）。")
    L.append("")
    L.append("## 6. 实体 ≥ 0.6 ATR 丢掉的单根样本")
    L.append(f"- 只因为实体不够被拒的 {len(body_only)} 个 `K1` 样本：开盘端影线占振幅的中位数 {statistics.median(wick):.2f}（{wick[0]} ~ {wick[-1]}）。是“小实体 + 长试探影线”这一类，不是普通小 K。")
    L.append("- 样本全称：" + "、".join(f"`{m['full_id']}`" for m in body_only) + "。")
    L.append("")
    (OUT / "report.md").write_text("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
