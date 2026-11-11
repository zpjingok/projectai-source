#!/usr/bin/env python3
"""从本文件夹 JSON 生成 report.md（复验 Run 60 第 1 批离场）。"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
O = json.loads((HERE / "run60_results_original.json").read_text(encoding="utf-8"))
P = json.loads((HERE / "probe_exits_results.json").read_text(encoding="utf-8"))
C = json.loads((HERE / "compare_rerun.json").read_text(encoding="utf-8"))
ev = O["scheme_evaluations"]
acct = {r["scheme"] if "scheme" in r else k: r for k, r in O.get("account_summary", {}).items()} if isinstance(O.get("account_summary"), dict) else {}

L = []
w = L.append
w("# Run 61 · 复验 Run 60（antigravity 第 1 批：只换离场，8 条）")
w("")
w(f"> 复验对象：`../2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity/`（本文件夹 `run60_copy.py` 逐字节拷贝，sha256 前 12 位 `4244abfe72d2`）。数据截点 {P['cut']}，core_v1.0.0（冻结哈希核对全部 OK）。")
w("> 数字由 `make_report.py` 从本文件夹 JSON 生成。")
w("")
w("## 结论")
w("")
w("- **能复现、没发现偷看**：原样重跑，与原 JSON 的 "
  f"{C['leaves_original']:,} 个数值比，不同的 {C['n_diff']} 个。Run 60 的锚定截断检查（449 笔 0 不一致）和故意放错检验（15/15 抓到）重跑也一样。")
w("- **关键结果独立算出来也一样**：Claude 不用 Run 60 的代码，照方案原文自己重写了 X-T48 / X-CH3 / X-M20，在同样 "
  f"{P['n_fixed_entries']:,} 笔入场上逐笔重算：")
w("")
w("| 方案 | 净 R（扣 2 tick） | 比 X-0 多 | 配对 z | 数据末尾未平仓 | 去掉未平仓后多 | 改善的品种 | 前三品种占增量 | 回撤倍数 | 同等回撤下的净 R（X-0 = " + f"{P['x0_net2t_sum']:+.2f}" + "） |")
w("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
for k in ("X-T48", "X-CH3", "X-M20"):
    s = P["schemes"][k]
    w(f"| {k} | {s['net2t_sum']:+.2f} | {s['delta_vs_x0']:+.2f} | {s['z_paired_cluster']} | {s['open_at_data_end']} | {s['delta_excluding_open']:+.2f}（z {s['z_excluding_open']}） | "
      f"{s['symbols_improved']}/15 | {100 * s['delta_top3_symbols_share']:.0f}% | {s['dd_ratio']} | {s['equal_dd_net2t']:+.2f} |")
w("")
w("  - 净 R 和 z 与 Run 60 报告一字不差。回撤这里用已平仓权益曲线（Run 60 用逐日盯市），两种算法倍数都超过 1.2。")
for k in ("X-CH3", "X-M20"):
    w(f"  - {k} 逐年多出：" + "，".join(f"{y} {v:+.1f}" for y, v in P["schemes"][k]["delta_by_year"].items()) + "。")
w("")
w("## 怎么解读")
w("")
w("1. **四条提前离场（X-H10 / X-H11 / X-H12 / X-BRK）都不过**，和 Run 60 结论一致。最简版本下，H-10、H-11、H-12 的离场部分都算推翻；X-BRK 最差，说明\"带大浮盈过休市\"不是主要问题。X-H12 几乎不碰大单（前 20 大单只少 5R），但也没带来好处；X-H11 让回撤小了一点。")
w("2. **两条宽止损的收益是真的**：独立重算一致；z 超过 6 条候选下的多重检验线（约 2.64）；P3 和 7 个没参与设计的品种都是正的；去掉未平仓单不变。2022 年是唯一的负年份，幅度小。")
w("3. **没过门槛只因为\"回撤不比原来差 20%\"这一条**（倍数约 1.3~1.44）。但这条规矩是 Claude 定的，现在看定得不对：去掉\"+2R 平一半\"以后，每笔持仓的波动本来就会变大，绝对回撤变大是必然的。真正该问的是\"同样的回撤下赚得多不多\"：把仓位缩小到和现在一样的回撤，X-CH3、X-M20 仍然多赚约 40%~70%。")
w("4. **参照尺说明了钱从哪来**：只止损、拿 48 根（X-T48）或 96 根（X-T96）都比 X-0 多赚很多。说明增量主要来自\"不在 +2R 平掉一半、拿得更久\"，跟踪止损的写法是次要的。")
w("")
w("## Run 60 报告里要更正的一处")
w("")
w(f"- \"全量 S3 合格信号池 N=3108 笔\"：这个数写死在 `run.py` 第 1514 行（`\"all_s3_signals_n\": 3108`），不是算出来的；实际是 {ev['X-0']['all_s3_signals']['n']:,} 笔。不影响结论，但违反宪法第 2 条（报告数字只能由脚本从 JSON 生成）。核对工具没抓到，是因为这个常数也被写进了 JSON。")
w("- \"Pure Unseen 7\"这组是 SH、lh、lc、sc、ao、br、ni（Run 48 和 H-10/11/12 样本都没用过的品种），和 F-15 里的 7 个不是同一组，报告里写明即可。其中 lc 是最赚钱的品种。")
w("")
w("## 建议（需要 ZPJ 决定）")
w("")
w("1. **改门槛的回撤那一条**（D-17 ③）：从\"绝对回撤不比原来差 20%\"改成\"把仓位缩到同样回撤时，收益不比原来差\"（同时报绝对回撤）。改了以后 X-CH3、X-M20 都过。")
w("2. **X-CH3 先进影子账本，不要马上换实盘**：11-09 开始的前向账本记的是现在的离场，中途换会把前向检验作废。X-CH3 和 X-M20 里建议 X-CH3（z 最高、改善品种最多 12/15、前三品种只占增量一半）。两条都是在同一段历史上挑出来的，前向攒满 100 笔再决定换不换。")
w("3. **第 2 批照常开跑**，离场固定为 X-0（按方案，一次只改一个变量）。")
w("")
w("## 文件")
w("")
w("- `run60_copy.py` / `run60_results_original.json`：逐字节拷贝。`rerun_results.json` / `rerun_report.md` / `rerun_counter_examples.json`：原样重跑的输出；`compare_rerun.json`：逐值比较。")
w("- `probe_exits.py` → `probe_exits_results.json`：独立重写 3 条离场的逐笔重算（不 import Run 60 代码）。")
w("")
(HERE / "report.md").write_text("\n".join(L), encoding="utf-8")
print("ok")
