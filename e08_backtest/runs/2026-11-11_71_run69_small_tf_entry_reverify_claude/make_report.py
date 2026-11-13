#!/usr/bin/env python3
"""从本文件夹 JSON 生成 report.md（复验 Run 69 小周期 B 批）。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
C = json.loads((HERE / "compare_rerun.json").read_text(encoding="utf-8"))
O = json.loads((HERE / "run69_results_original.json").read_text(encoding="utf-8"))
P = json.loads((HERE / "probe_g10m_results.json").read_text(encoding="utf-8"))
S14, S0 = O["results_stop14t"], O["results_all_ticks"]
g = S14["B1_Single_10m__X-CH3"]
R = P["same_width_random"]
L = []
w = L.append
w("# Run 71 · 复验 Run 69（antigravity 小周期 B 批：现有策略放到 3m~15m）")
w("")
w("> 复验对象：`../2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity/run.py`，拷贝为 `run69_copy.py`，实际 sha256 前 12 位 `8bb067364b7c`（消息里写的 `49398f8816c1` 对不上，但原样重跑和原 JSON 一字不差）。数据截点 2026-11-10 15:00。数字由 `make_report.py` 从 JSON 生成。")
w("")
w("## 结论")
w("")
w(f"- **能复现**：原样重跑，{C['leaves_original']:,} 个数值 {C['n_diff']} 个不同。")
w(f"- **唯一\"全过\"的一组独立重算一字不差**：Single:10m（止损 ≥14 tick）+ 严格因果 X-CH3。Claude 用 Run 57 的齿轮代码和自己的因果 X-CH3 重算：{P['n']:,} 笔、扣 2 tick {P['net2t_sum']:+.2f}R、每笔 {P['net2t_avg']:+.3f}R，三等分 {' / '.join(f'{x:+.2f}' for x in P['tertiles_net2t'])}，和 Run 69 完全一样。")
w("- **但它不算\"全过\"，只算候选**，理由：")
w(f"  1. **版本多、z 低**：本批 16 组 × 2 种止损门槛 = 32 个版本；它对随机的 z 只有 {g['random_baseline']['z_rand_net2t']} / {g['random_baseline']['z_rand_stopgated_net2t']}，对 0 的聚类 z {P['z_vs_zero']}。32 个版本里碰巧出一个 z 2.2 并不稀奇。")
w(f"  2. **毛收益对随机不显著**：Run 69 自己的毛 R 对随机 z 只有 {g['random_baseline']['z_rand_gross']}；扣成本后才\"显著\"，一部分来自随机对照的止损宽度和策略不一样。Claude 做了\"同宽度随机\"（止损宽度按真实那笔的 ATR 倍数配对、同样 ≥14 tick、同样因果 X-CH3，{R['n_seeds']} 个种子）：随机每笔 {R['net2t_mean']:+.4f}R，策略 {P['net2t_avg']:+.4f}R；只算随机波动 z {R['z_net2t']}，把策略自身的抽样误差也算上 z {R['z_two_sample_net2t']}。入场时机有一点优势，但不硬。")
w(f"  3. **钱集中在 3 个品种**：前三（{', '.join(list(P['by_symbol'])[:3])}）占全部利润的 {P['top3_share']:.0%}，其余 12 个品种合计是亏的；15 个里 {P['symbols_positive']} 个为正。")
w(f"  4. **最严格的未见品种是亏的**：lh / ao / br 三个从没用于设计的品种合计 {P['unseen3_net2t']:+.2f}R（Run 69 报的\"未见 11 品种 {g['unseen11_net2t_r']:+.2f}R\"口径更宽）。")
w(f"  5. **只在震荡里赚**：240m 趋势时 {g['regime_240m']['240m_Trend']['n']} 笔 {g['regime_240m']['240m_Trend']['net2t_sum_r']:+.2f}R，震荡时 {g['regime_240m']['240m_Range']['n']} 笔 {g['regime_240m']['240m_Range']['net2t_sum_r']:+.2f}R。")
w("- **影子账本可以留着**：10m 单子多（1829 笔大多来自最近一年），前向一个月左右就能攒到 100 笔，是最快的裁判。")
w("")
w("## 其他几组（Run 69 JSON 原数）")
w("")
w("| 组（止损 ≥14 tick） | 离场 | 笔数 | 扣 2 tick 总 R | 每笔 | 对随机 z | 对同门槛随机 z |")
w("|---|---|---:|---:|---:|---:|---:|")
for k in ("B1_Single_3m__X-CH3", "B1_Single_5m__X-CH3", "B1_Single_10m__X-CH3", "B1_Single_15m__X-CH3"):
    v = S14[k]
    rb = v["random_baseline"]
    w(f"| {v['label']} | {v['exit_mode']} | {v['n']:,} | {v['net2t_sum_r']:+.2f} | {v['net2t_avg_r']:+.3f} | {rb['z_rand_net2t']} | {rb['z_rand_stopgated_net2t']} |")
w("")
w("- 3m / 5m / 15m 加了 ≥14 tick 门槛也赚钱，但**同样加门槛的随机入场也差不多赚**（同门槛随机 z 只有 0.04~1.09）。所以它们赚的是\"止损够宽 + X-CH3\"，不是齿轮入场本身。不是\"差一口气\"，是入场没显出优势。")
w("- B2（Run 48 入场换成小周期对）全部不过，笔数也少。")
w("- **B3 是这批最硬的发现**：止损 <8 tick 的单扣 2 tick 每笔亏 −0.33~−0.43R，成本把小周期吃掉；≥14 tick 以后才有机会。以后小周期研究默认先过止损宽度这一关。")
w("")
w("## 注意")
w("- antigravity 消息里几组数字和 JSON 不一致：3m 写 +107.09R（JSON +108.12R），5m 写 +110.22R（JSON +136.12R），15m 写 2,095 笔（JSON 2,091 笔）。以 JSON 为准。")
w("- 两个 run.py 的哈希写错（见开头）。")
w("")
w("## 文件")
w("- `run69_copy.py` / `run69_results_original.json`：拷贝；`rerun_*`：原样重跑；`compare_rerun.json`：逐值比较。")
w("- `probe_g10m.py` → `probe_g10m_results.json`：10m 组独立重算 + 同宽度随机。")
(HERE / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("ok")
