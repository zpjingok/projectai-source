"""Build report.md for Run 101 from ladder.json only (Claude, 2026-11-15)."""
from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parent
CN = {
    "fixed3 (5-10,10-20,20-35)": "固定三对（5-10、10-20、20-35）",
    "ladder7 (3-5 ... 60-120)": "梯子七对（3-5 ~ 60-120）",
    "fixed3 + 3-5": "固定三对 + 3-5",
    "fixed3 + slow3 (35-50,50-60,60-120)": "固定三对 + 慢三对（35-50、50-60、60-120）",
    "POST-HOC fixed3 + 35-50 + 50-60": "【事后加的】固定三对 + 35-50 + 50-60",
}


def name(g: str) -> str:
    return CN.get(g, g.replace("only ", "只扫 MA").replace("-", "-MA", 1) if g.startswith("only ") else g)


def main() -> None:
    j = json.loads((OUT / "ladder.json").read_text())
    s, p = j["samples"], j["params"]
    L = []
    L.append("# Run 101：固定三对均线 vs 均线对梯子（同一条简单 S 规则，只数识别）")
    L.append("")
    L.append("> 不是回测，没有盈亏。规则、预测、失败标准在 `PLAN.md`，是跑之前写的。数字全部由 `make_report.py` 从 `ladder.json` 生成。")
    L.append("")
    L.append("## 1. 样本")
    L.append(f"- `{j['study']}`：参加评估 {s['evaluated']} 个样本，{s['events']} 个事件，{s['charts']} 张图。")
    L.append(f"- 没有判断点、不参加的 {len(s['no_judgment_mark'])} 个：" + "、".join(f"`{x}`" for x in s["no_judgment_mark"]) + "。")
    L.append(f"- 判断点前不足 {p['min_history']} 根 K、不参加的 {len(s['too_little_history'])} 个（全称在 `ladder.json`）。")
    L.append(f"- 参数：鼓包 ≥ {p['P_sigma']} × 这对线自己过去 {p['sigma_window']} 根间距的标准差；收口 ≤ {p['K_contract']} × 鼓包；最近 {p['H_hook']} 根内见底并拐头；慢线比 {p['slope_lag']} 根前不低；认出 = 判断点 ±{p['tolerance_bars']} 根内响过。")
    L.append("")

    def table(v: str, title: str) -> None:
        r = j["results"][v]["all"]
        L.append(f"## {title}")
        L.append("| 扫哪些线对 | 认出 | 认出率 | 同图随机 | 倍数 | 按事件平均的认出率 |")
        L.append("|---|---|---|---|---|---|")
        for g, x in r.items():
            L.append(f"| {name(g)} | {x['hit']} / {x['n']} | {x['coverage']:.1%} | {x['same_chart_random']:.1%} | {x['lift']} | {x['event_avg_coverage']:.1%} |")
        L.append("")
        a = j["results"][v]["added_by_ladder"]
        L.append(f"- 梯子比固定三对多认出 {a['n']} 个样本。这些样本上响的线对（一个样本可以有几对）：" + "、".join(f"MA{k}（{n}）" for k, n in a["pairs_fired_in_those"].items()) + "。")
        e = j["results"][v]["evidence_agreement_among_ladder_hits"]
        L.append(f"- 梯子认出的 {e['recognized']} 个样本里：响的线对两条线都在 ZPJ 的证据线里 {e['a_firing_pair_has_both_lines_in_evidence']} 个；只有一条在 {e['best_firing_pair_shares_one_line']} 个；一条都不在 {e['no_shared_line']} 个。")
        L.append("")

    table("sigma", "2. 主版本（鼓包按这对线自己的标准差量）")
    r = j["results"]["sigma"]["all"]
    f3, l7 = r["fixed3 (5-10,10-20,20-35)"], r["ladder7 (3-5 ... 60-120)"]
    L.append("### 对照跑之前写的预测")
    L.append(f"1. 梯子的认出率比固定三对高 10 个百分点以上：{f3['coverage']:.1%} → {l7['coverage']:.1%}，多 {100 * (l7['coverage'] - f3['coverage']):.1f} 个百分点。**成立。**")
    a35 = r["fixed3 + 3-5"]["coverage"] - f3["coverage"]
    asl = r["fixed3 + slow3 (35-50,50-60,60-120)"]["coverage"] - f3["coverage"]
    L.append(f"2. 增加的部分主要来自 3-5：只加 3-5 多 {100 * a35:.1f} 个百分点，只加慢三对多 {100 * asl:.1f} 个百分点。**不成立，主要来自慢的线对。**")
    L.append(f"3. 梯子的倍数不低于固定三对的 0.8 倍：固定三对 {f3['lift']}，0.8 倍是 {0.8 * f3['lift']:.2f}，梯子 {l7['lift']}。**{'成立' if l7['lift'] >= 0.8 * f3['lift'] else '不成立'}。**")
    L.append("")
    L.append("### 对照失败标准")
    L.append(f"- 认出率只多不到 5 个百分点：没有触发（多了 {100 * (l7['coverage'] - f3['coverage']):.1f}）。")
    added = ["only 3-5", "only 35-50", "only 50-60", "only 60-120"]
    L.append("- 新加的线对单独看倍数 ≤ 1.5：" + "；".join(f"MA{g[5:]} 倍数 {r[g]['lift']}（{'触发' if r[g]['lift'] <= 1.5 else '没触发'}）" for g in added) + "。")
    L.append("")
    L.append("### 按周期分开（主版本）")
    bt = j["results"]["sigma"]["by_tf"]
    L.append("| 周期 | 样本 | 固定三对 认出率 / 随机 / 倍数 | 梯子七对 认出率 / 随机 / 倍数 |")
    L.append("|---|---|---|---|")
    for tf, row in bt.items():
        a, b = row["fixed3 (5-10,10-20,20-35)"], row["ladder7 (3-5 ... 60-120)"]
        L.append(f"| `{tf}` | {a['n']} | {a['coverage']:.0%} / {a['same_chart_random']:.0%} / {a['lift']} | {b['coverage']:.0%} / {b['same_chart_random']:.0%} / {b['lift']} |")
    L.append("")
    table("atr065", "3. 副表（鼓包按固定 0.65 ATR 量，只作参考）")
    L.append("## 4. 没做的")
    L.append("- 没有盈亏，没有和 Run 93 检测器本身比。")
    L.append("- 鼓包按 √周期 缩放的那种刻画没跑。")
    L.append("- “事后加的”那一组是看到结果后才加的，只是描述，不算检验。")
    L.append("")
    (OUT / "report.md").write_text("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
