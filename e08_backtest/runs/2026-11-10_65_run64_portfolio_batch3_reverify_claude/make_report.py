#!/usr/bin/env python3
"""从本文件夹 JSON 生成 report.md（复验 Run 64 第 3 批）。"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
C = json.loads((HERE / "compare_rerun.json").read_text(encoding="utf-8"))
P = json.loads((HERE / "probe_portfolio_results.json").read_text(encoding="utf-8"))

L = []
w = L.append
w("# Run 65 · 复验 Run 64（antigravity 第 3 批：新策略与分仓组合层）")
w("")
w("> 复验对象：`../2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity/`（`run64_copy.py` 逐字节拷贝，sha256 前 12 位 `b6265649834a`）。数据截点 2026-11-10 15:00，core_v1.0.0（冻结哈希全部 OK）。")
w("> 数字由 `make_report.py` 从本文件夹 JSON 生成。")
w("")
w("## 结论")
w("")
w(f"- **能复现、没发现偷看**：原样重跑，{C['leaves_original']:,} 个数值里 {C['n_diff']} 个不同（最大 R 合计差 {C['max_abs_diff_of_R_sums']}）。自带的锚定截断（696 次 0 不一致）和故意放错（63/63 抓到）重跑一样。")
w("- **关键组合独立算出来一样**：Claude 不用 Run 64 的代码，Run 48 一侧用 core_v1，120m 齿轮一侧用 Run 57 里复验过的 Run 56 拷贝：")
rows = [("现役 Run 48 单独", "R48_only"), ("120m 齿轮单独（P-G120）", "P_G120_only"), ("两者分仓合并（P-ACC-2，不封顶）", "P_ACC_2_uncapped")]
w("")
w("| 账户 | 笔数 | 净 R | 已平仓回撤 | 同等回撤下净 R | 同时未保本峰值（笔） |")
w("|---|---:|---:|---:|---:|---:|")
for lab, k in rows:
    v = P[k]
    w(f"| {lab} | {v['n']:,} | {v['net2t']:+.2f} | {v['closed_dd']} | {v['equal_dd_net2t']:+.2f} | {v['peak_unbreakeven']} |")
w("")
w("  净 R 和峰值与 Run 64 一致；P-G120 单独的 3163 笔 / +417.51R 也和 Run 57 独立复现的 120m 齿轮数字一样。")
w("- **结论成立**：120m 单图齿轮（P-G120）和深扇区子策略（P-H05）分仓加进来都过门槛；1d/2d 下钻（P-DRL）相对\"同一触发窗口里随机入场\"只有 z 1.81，第一关偏弱。")
w("")
w("## 一处偏离方案：没有做总风险封顶")
w("")
w("- 方案（D-36、TEST_PLAN 第 3 批）写的是\"各策略分仓、等风险，**总风险封顶**（默认每策略未保本 ≤1R、全账户 ≤3R）\"。Run 64 没有封顶：现役 + 120m 同时未保本最多 18 笔，四策略组合 21 笔（Run 64 表 3 的 Peak 列）。")
w("- \"同等回撤下净 R\"是按历史最大回撤缩仓，但同时开着 18 笔未保本单，碰上所有品种一起反向的日子，亏损可能远超历史回撤。所以 Claude 补测了封顶版本（全账户同时未保本 ≤ N 笔，超过就不开新单，先到先得）：")
w("")
w("| 封顶 | 现役单独：笔数 / 净 R / 回撤 | 现役 + 120m：笔数 / 净 R / 回撤 / 同等回撤下净 R |")
w("|---|---|---|")
for cap in (3, 5, 7):
    a, b = P[f"R48_only_cap{cap}"], P[f"P_ACC_2_cap{cap}"]
    w(f"| ≤{cap} 笔 | {a['n']:,} / {a['net2t']:+.1f} / {a['closed_dd']} | {b['n']:,} / {b['net2t']:+.1f} / {b['closed_dd']} / {b['equal_dd_net2t']:+.1f} |")
w("")
w(f"- 封顶 7 笔 = 现役 Run 48 自己历史上的最高同时未保本笔数（{P['R48_only']['peak_unbreakeven']}）。**同样的最大风险暴露下，加上 120m 从 +226R 变成 +617R**，这是最硬的证据：增量不是靠多开仓位换来的。")
w("- 封顶 5 笔时回撤反而比现役单独还低。封顶 3 笔太紧，大部分单开不了。")
w("- 封顶数是这次新加的诊断，不是事先登记的参数，不能拿来挑最好的；实际用哪个封顶，在影子账本里按事先定的值跑。")
w("")
w("## 其他")
w("")
w("- P-DRL 用到 1d/2d。`research-ui/data_adapter.py` 11-10 上午改了多日 K 的拼法（改用日线自己拼），所以 P-DRL 的数字和 Run 56/57 不能直接比。Run 64 全程用的是同一版数据，内部比较不受影响。")
w("- 组合数：本批 3 个策略 + 7 个组合。过关的 P-ACC-2 z 4.08、P-ACC-6 z 4.31，远超多重检验的门槛。")
w("")
w("## Claude 的决定（ZPJ 交给 Claude 定）")
w("")
w("1. **开影子纸面账本**：P-G120（主候选）、P-H05、P-DRL 三个都开。方案本来就写了 P-G120、P-DRL 不论结果都开；P-H05 过关了，但 5.6 年只有 199 笔（约 35 笔一年），攒满 100 笔要两三年，所以越早开越好。全部按原参数，不进实盘，不动 `live_monitor/config.json`，不影响 11-09 起的前向检验。")
w("2. **影子账本的组合层事先定死**：各策略分仓，每笔 1R，**全账户同时未保本 ≤ 7 笔**（= 现役历史最高），这个值以后不调。")
w("3. **最终组合检验**（下一轮，由 antigravity 跑，事先登记以下 6 组，不加别的）：")
w("   - 策略组：现役 Run 48 + P-G120 + P-H05（即 P-ACC-6），各自分仓，全账户未保本 ≤ 7 笔；")
w("   - 离场三选一，**所有策略统一换同一种离场**：X-0（现在） / X-CH3 / X-M20；")
w("   - 每组都报：不封顶和封顶 7 笔两种账户。")
w("   - 一共 3 × 2 = 6 组。报：净 R、回撤、同等回撤下净 R、同时未保本峰值、P1/P2/P3、没参与设计的品种、逐年。")
w("   - 注意：X-CH3 / X-M20 只在 Run 48 的入场上测过，用在 P-G120、P-H05 上是新组合，结果当候选看，最终还是交给影子账本裁判。")
w("")
w("## 文件")
w("")
w("- `run64_copy.py` / `run64_results_original.json`：逐字节拷贝；`rerun_*`：原样重跑输出；`compare_rerun.json`：逐值比较。")
w("- `probe_portfolio.py` → `probe_portfolio_results.json`：独立重算 P-ACC-2 和封顶版本。")
w("")
(HERE / "report.md").write_text("\n".join(L), encoding="utf-8")
print("ok")
