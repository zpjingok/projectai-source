#!/usr/bin/env python3
"""从本文件夹 JSON 生成 report.md（复验 Run 62 第 2 批入场）。"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
C = json.loads((HERE / "compare_rerun.json").read_text(encoding="utf-8"))
V = json.loads((HERE / "probe_vetoes_results.json").read_text(encoding="utf-8"))
O = json.loads((HERE / "run62_results_original.json").read_text(encoding="utf-8"))
R60 = json.loads((HERE.parent / "2026-11-10_61_run60_exit_batch1_reverify_claude" / "run60_results_original.json").read_text(encoding="utf-8"))

L = []
w = L.append
w("# Run 63 · 复验 Run 62（antigravity 第 2 批：只改入场，6 条，离场固定 X-0）")
w("")
w("> 复验对象：`../2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/`（本文件夹 `run62_copy.py` 逐字节拷贝，sha256 前 12 位 `be48ed7ae208`）。数据截点 2026-11-10 15:00，core_v1.0.0（冻结哈希全部 OK）。")
w("> 数字由 `make_report.py` 从本文件夹 JSON 生成。")
w("")
w("## 结论")
w("")
w("- **6 条都不过，这个结论成立。** 4 条拦截：被拦掉的单平均是亏的，但都不到 z 2，而且 H-11、H-12 笔数太少（24 笔、6 笔）。2 条加单：新增的单本身不错，但放进\"同一品种只能有一个未保本仓位\"的账户后，会挤掉现役的好单，净增量 z 只有 1.1~1.5。")
w(f"- **能复现、没发现偷看**：原样重跑，{C['leaves_original']:,} 个数值里 {C['n_diff']} 个不同，都在 120m→10m 那一格随机对照里，差 ≤1.1R（见第 2 节第 3 条）。Run 62 自带的锚定截断（490 次 0 不一致）和故意放错（9/9 抓到）重跑也一样。")
w("- **关键数字独立算出来也一样**：Claude 不用 Run 62 的代码，改用实盘程序里现成的指纹函数（`live_monitor/run_strategy_adapter._compute_micro_pouch_fingerprint`）标记 1791 笔现役入场：")
for k in ("E-H06", "E-H08"):
    v = V[k]
    w(f"  - {k}：拦掉 {v['vetoed_n']} 笔，原来合计 {v['vetoed_net2t_sum']:+.2f}R，每笔 {v['vetoed_avg']:+.3f} ± {v['cluster_se']:.3f}，z {v['z_saving']}；误杀赢家 {v['winners_killed']} 笔，其中 ≥3R 的 {v['killed_ge3R']} 笔。和 Run 62 一字不差。")
w("")
w("## 要更正的地方（不影响 6 条的结论）")
w("")
bp62, bp60 = O["by_pair"], R60["by_pair"]
w("1. **按周期对的随机对照算错了**（报告的\"Per-Timeframe Pair Breakdown\"表）。同一个基线、同一个截点，Run 60 算出 z 约 2，Run 62 只有约 0.2：")
w("")
w("| 周期对 | Run 60 随机 z | Run 62 随机 z | Run 60 反手 R（毛，只过 S3） | Run 62 反手 R（扣 2 tick，再过 Safe_Pyramiding） |")
w("|---|---:|---:|---:|---:|")
for pk in bp62:
    w(f"| {pk} | {bp60[pk]['random']['z_avgR']} | {bp62[pk]['random']['z_avgR']} | {bp60[pk]['flip']['sumR'] if 'sumR' in bp60[pk]['flip'] else '—'} | {bp62[pk]['flip']['sumR']} |")
w("")
w("   - 原因一：Run 62 把 15 个品种各自的 z **直接取平均**（`run.py` 第 849~850 行）。每个品种笔数少，各自的 z 本来就小，平均以后不等于整体的 z。Run 60 的做法才对：先把各品种的随机结果按 seed 合并，再算一个总 z。")
w("   - 原因二：策略这边传进去的是**扣了 2 tick 的 R**（第 816~818 行），而 core_v1 的随机基准内部用的是**没扣成本的 R**，口径不一致，z 被压低。")
w("   - 反手的口径两轮也不一样：Run 60 只过 S3 门槛，Run 62 还多过了一道 Safe_Pyramiding。两种都可以，但要在报告里写明，而且两批之间要统一。")
w("2. **\"没参与设计的品种\"要按每条假说自己定。** E-H05 的两个样本 `STR-V2-0012/S-0005`（240m）和 `STR-V2-0012/S-0325`（120m）都是碳酸锂（GFEX.lc），可是 lc 被算进了\"Pure Unseen 7\"。所以 E-H05 那一栏\"没参与设计的品种 +78.91R\"高估了，应该把 lc 去掉再算。")
w("3. **随机对照跨进程不完全可复现**：120m→10m 那一格两次跑结果不同（p50 −2.64 vs −1.55）。Claude 测过，core_v1 的随机基准本身换哈希种子结果完全一样（`probe_random_determinism.py`），所以问题出在 Run 62 自己的代码里，可能是哪里遍历了无序集合。")
w("4. **core_v1 的一个不足（以后出 core_v2 时补）**：`run_same_env_random_baseline` 只按毛 R 算，不给扣成本的版本，容易出现第 1 条原因二的错误。")
w("")
w("## 建议")
w("")
w("- **第 3 批照方案开跑。**")
w("- H-06、H-08 的拦截标签继续挂在监控卡片上，让前向账本去判断（被拦的单平均是亏的，但不显著）。H-11、H-12 样本太少，继续攒样本，尤其是反例。")
w("- 可以考虑（要记为第 3 批的额外 1 条）：E-H05 新增的深扇区单本身每笔 +0.345R（z 2.07），没过关是因为在同一个账户里挤掉了现役单。按多策略组合（D-36）的思路，可以把它当成单独分仓的子策略，放进第 3 批的组合层对比，看分仓后还有没有增量。")
w("")
w("## 文件")
w("")
w("- `run62_copy.py` / `run62_results_original.json`：逐字节拷贝。`rerun_*`：原样重跑输出；`compare_rerun.json`：逐值比较。")
w("- `probe_vetoes.py` → `probe_vetoes_results.json`：用实盘指纹函数独立重算 H-06 / H-08 拦截。`probe_random_determinism.py`、`det_1.txt` / `det_2.txt`：core_v1 随机基准的确定性检查。")
w("")
(HERE / "report.md").write_text("\n".join(L), encoding="utf-8")
print("ok")
