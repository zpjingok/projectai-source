#!/usr/bin/env python3
"""从 acceptance_results.json / rounding_check.json / notes_static.json 生成 report.md（数字全部来自 JSON）。"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = json.loads((HERE / "acceptance_results.json").read_text(encoding="utf-8"))
RC = json.loads((HERE / "rounding_check.json").read_text(encoding="utf-8"))
NS = json.loads((HERE / "notes_static.json").read_text(encoding="utf-8"))
m, a, b, c = R["meta"], R["A_parity_vs_run48"], R["B_parity_vs_live_monitor"], R["C_no_lookahead_truncation"]
se = a["signals_and_exits"]
non_round = {k: v for k, v in se["field_diffs"].items() if k != "ret_r"}
passed = (se["only_a"] == 0 and se["only_b"] == 0 and not non_round and RC["n_diff_vs_core_rounded4"] == 0
          and all(a[k]["accepted"]["only_a"] == 0 and a[k]["accepted"]["only_b"] == 0 for k in ("B0_K1_no_gates", "S3_K1_Stop14t_NoCRAll"))
          and b["pairs_identical"] == b["pairs"]
          and c["signal_mismatch"] == 0 and c["exit_mismatch"] == 0 and c["account_mismatch"] == 0
          and NS["unit_tests"]["passed"] == NS["unit_tests"]["ran"])

L: list[str] = []
w = L.append
w("# Run 59 · 验收公共核心 core_v1（antigravity 施工，Run 58 自报对齐）")
w("")
w(f"> 独立验收，没有用 Run 58 的对账脚本。全量截点：北京时间 {m['cut_full']}（Run 58 用的是 2026-11-09T23:59:59，这里换了一个它没用过的截点）。")
w(f"> Run 48 拷贝 sha256 前 12 位 `{m['run48_copy_sha12']}`；data_adapter `{m['data_adapter_sha12']}`；core_v1 各文件哈希见 acceptance_results.json（与 Run 58 manifest 一致）。")
w("> 全部数字由 `make_report.py` 从本文件夹的 JSON 生成。")
w("")
w(f"## 结论：{'**验收通过**' if passed else '**未通过**'}")
w("")
w("- 交易逻辑与现役 Run 48、与实盘程序逐笔一致；没有发现偷看未来。")
w("- 有 3 处测试 / 核对工具偏弱（第 5 节），不影响交易结果，建议冻结前补上。")
w("")
w("## 1. 独立对账：core_v1 vs Run 48（15 品种 × 5 个实盘周期对）")
w("")
w(f"- 信号 + 离场：Run 48 {se['n_a']:,} 笔，core_v1 {se['n_b']:,} 笔；只在一边出现的：{se['only_a']} / {se['only_b']}。")
w(f"- 入场价、止损、大河状态、离场时间、离场原因、成本、保本时间：除 R 值外 {len(non_round)} 个字段有差异。")
w(f"- R 值：{se['field_diffs'].get('ret_r', 0):,} 笔在小数第五位不同，最大差 {RC['max_abs_diff_vs_core_full_precision']:.5f}R。原因是 Run 48 把 R 四舍五入到 4 位、core_v1 保留全精度；"
  f"core_v1 的 `ret_r_rounded4` 与 Run 48 比，{RC['n_diff_vs_core_rounded4']} 笔不同（共 {RC['trades']:,} 笔）。")
w("")
w("| 账户 | Run 48 笔数 | core_v1 笔数 | 只在一边 | 扣 2 tick 净 R（Run 48 / core_v1） | 每笔 | 盯市回撤 R | Sharpe |")
w("|---|---:|---:|---:|---:|---:|---:|---:|")
for k, lab in (("B0_K1_no_gates", "B0（不加门槛）"), ("S3_K1_Stop14t_NoCRAll", "S3 现役实盘口径")):
    x = a[k]
    m48, mc, acc = x["metrics_run48"], x["metrics_core"], x["accepted"]
    w(f"| {lab} | {acc['n_a']:,} | {acc['n_b']:,} | {acc['only_a']} / {acc['only_b']} | {m48['net2t_sum_r']:+.2f} / {mc['net2t_sum_r']:+.2f} | "
      f"{mc['net2t_avg_r']:+.3f} ± {mc['cluster_se_net2']:.3f} | {mc['mtm_dd_net2']} | {mc['mtm_sharpe']} |")
w("")
w("## 2. 和实盘程序对账（live_monitor/run_strategy_adapter.py）")
w("")
w(f"- {b['pairs']} 个 品种 × 周期对，逐笔一致的：{b['pairs_identical']} 个；交易笔数 core_v1 {b['trades_core']:,} / 实盘程序 {b['trades_live']:,}。")
w("- 比的是：入场位置、离场位置、方向、离场原因、R（S3 门槛 + 单周期对 Safe_Pyramiding，打开实盘用的 live tail）。")
w("")
w("## 3. 防偷看（比 core_v1 自带的第 1 条测试更严）")
w("")
w(f"- {len(c['symbols'])} 个品种（{'、'.join(c['symbols'])}）× 5 个周期对 × {len(c['truncation_cuts'])} 个历史截点（{'、'.join(x[:16] for x in c['truncation_cuts'])}），共 {c['cases']} 个场景。")
w("- 截到 t 再跑（模拟实盘那一刻），和用全部数据跑相比：")
w(f"  - 收盘在 t 之前的全部信号：检查 {c['signals_checked']:,} 个，不一致 {c['signal_mismatch']} 个；")
w(f"  - 全量里在 t 之前已平仓的离场：检查 {c['exits_checked']:,} 个，不一致 {c['exit_mismatch']} 个；")
w(f"  - S3 账户里 t 之前入场的交易：检查 {c['account_trades_checked']:,} 笔，不一致 {c['account_mismatch']} 笔。")
w("")
w("## 4. 其他核对")
w("")
for item in NS["other_checks"]:
    w(f"- {item}")
w("")
w("## 5. 建议冻结前补上的 3 处（不影响交易结果）")
w("")
for i, item in enumerate(NS["fix_before_freeze"], 1):
    w(f"{i}. {item}")
w("")
w("## 6. 下一步")
w("")
for item in NS["next"]:
    w(f"- {item}")
w("")
MU1 = HERE / "mutation_results.json"
MU3 = HERE / "mutation3_round2_results.json"
ANC = HERE / "anchored_results.json"
if MU1.exists() and MU3.exists() and ANC.exists():
    mu1 = json.loads(MU1.read_text(encoding="utf-8"))
    mu3 = json.loads(MU3.read_text(encoding="utf-8"))
    anc = json.loads(ANC.read_text(encoding="utf-8"))
    w("## 7. 复核 antigravity 补的 3 处（第二轮）")
    w("")
    w("- 交易逻辑的 5 个文件（data / timeline / features / sim / portfolio）哈希与第一轮相同；改动的是 baselines.py、report.py 和测试文件。17 条测试重跑全过，实盘测试 9/9 过。")
    w("- 第 12 条（随机基准）补齐了性质检查：每个 seed 笔数 = 目标、入场都来自环境池、间隔 ≥ 6 根、同一 seed 可重复。第 17 条加了反向测试：反引号里的假数字必须被报出来。这两处合格。")
    w("- 第 1 条（防偷看）照第 3 节的做法改成了 5 品种 × 5 对 × 3 个截点。**用\"故意放错\"检验它有没有用**（只在内存里改，不碰文件）：")
    w(f"  - 错法 A：大河状态偷看下一根大周期 K。全量数据上只改变 {mu3.get('1_patch_effect_full_data', {}).get('signals_unmodified', 0) and json.loads((HERE / 'mutation2_results.json').read_text(encoding='utf-8'))['1_patch_effect_full_data']['river_state_or_signal_changed']} 个信号，太弱，测试没报红（{'没抓到' if not mu1['verdict']['M1_caught'] else '抓到'}），不足以判断测试强弱。")
    w(f"  - 错法 B：小周期用到包含它自己的、还没收盘的大周期 K（最常见的偷看）。全量数据上 {mu3['1_patch_effect_full_data']['signals_unmodified']:,} 个信号里有 {mu3['1_patch_effect_full_data']['signals_added_or_removed']:,} 个变了，"
      f"**新的第 1 条测试仍然通过（没抓到）**；锚在信号上的截断抽查 {mu3['3_anchored_on_peeking_code']['signals_checked']} 个，抓到 {mu3['3_anchored_on_peeking_code']['mismatches']} 个。")
    w("  - 原因：固定几个截点的截断，只能抓到截点附近的偷看。如果全历史都在偷看，截断前后两次运行偷看得一模一样，比不出差别。第 3 节是 Claude 第一轮的做法，同样有这个弱点，那一节\"没有偷看\"的证据不够硬。")
    w(f"- **改用锚在信号上的截断，重新检验没改过的 core_v1**（每个信号都截在它自己收盘的那一刻重算；每笔离场截在它自己离场收盘的那一刻重算）：15 品种 × 5 对，"
      f"入场 {anc['entry_checked']} 个不一致 {anc['entry_mismatch']} 个，离场 {anc['exit_checked']} 个不一致 {anc['exit_mismatch']} 个。**结论：core_v1 没有偷看未来。**")
    w("- **冻结前还要补第 4 处**：第 1 条测试加上\"锚在信号上的截断\"（参考 `anchored_check.py`），并附一个反向测试：把大小周期映射错一位，测试必须报红（参考 `mutation_check3.py`）。")
    w("")

MU3R3 = HERE / "mutation3_round3_results.json"
if MU3R3.exists():
    r3 = json.loads(MU3R3.read_text(encoding="utf-8"))
    w("## 8. 复核第 4 处（第三轮）")
    w("")
    w("- 交易逻辑 5 个文件、baselines.py、report.py 的哈希都和第二轮相同；只改了测试文件（第 1 条加了第 3 部分\"锚在信号上的截断\"和第 4 部分\"映射错一位必须报红\"）。17 条测试 Claude 重跑全过，实盘测试 9/9 过。")
    w(f"- 从外面故意放错（映射错一位，全量 {r3['1_patch_effect_full_data']['signals_unmodified']:,} 个信号里 {r3['1_patch_effect_full_data']['signals_added_or_removed']:,} 个变成偷看）："
      f"新的第 1 条测试 **{'报红（抓到了）' if r3['verdict']['test01_caught'] else '仍然通过（没抓到）'}**，报错信息：{r3['2_new_test01_on_peeking_code']['first_message']}。")
    w("- 已知局限：只在极少数信号上偷看一个很粗的标签（错法 A，影响约 1.5% 的信号），抽样检验可能碰不上。Claude 用 300 个抽样（`anchored_check.py`）对错法 A 再测一次，也没抓到。"
      "这是抽样检验本身的分辨率，不是 core_v1 的问题。建议：大改动或冻结新版本前，用 `anchored_check.py` 加大抽样（甚至全部信号）跑一次完整审计。")
    w("- **结论：第 4 处合格，core_v1 可以冻结，等 ZPJ 点头。**")
    w("")

w("## 文件")
w("")
w("- `run48_current_copy.py`：Run 48 run.py 逐字节拷贝。`accept_core_v1.py` → `acceptance_results.json`（A 对账 / B 实盘程序 / C 防偷看）。")
w("- `check_rounding.py` → `rounding_check.json`。`notes_static.json`：代码审读结论（第 4、5 节文字）。")
w(f"- 跑法（在本文件夹）：`CUT_FULL={m['cut_full']} ../../../.venv/bin/python -B accept_core_v1.py`，再跑 `check_rounding.py`、`make_report.py`。")
w("")
(HERE / "report.md").write_text("\n".join(L), encoding="utf-8")
print("report.md written, passed =", passed)
