#!/usr/bin/env python3
"""Run 80 (Claude): build report.md from results.json only."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
d = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
TFS = [k for k in d["overall"] if k != "all"] + ["all"]
z = lambda x: "—" if x is None else f"{x:+.2f}"
m = lambda x: "—" if x is None else f"{x:+.3f}"
pc = lambda x: "—" if x is None else f"{100 * x:.1f}%"
L = ["# Run 80：短段账户的零件，一次只看一个（Claude，2026-11-11）\n",
     f"> 预登记见 `prereg.md`（跑之前写的）。数据截点 `{d['data_cutoff']}`；簇 = 品种 × 周，按簇重抽样 {d['boot']} 次，种子 {d['seed']}。数字全部来自 `results.json`。",
     f"> 入场 = 现成单图三档齿轮（3m / 5m / 10m / 15m，15 个加权指数）。成本 = 交易所当天进出手续费 × {d['fee_mult']} + 滑点 1 tick（另一行 2 tick）。R = 盈亏 ÷ 结构止损。",
     f"> 信号 {d['counts']['signals']} 笔，其中 {d['counts']['still_open_at_cutoff']} 笔到截点还没出场（没算）；随机对照 {d['counts']['random_closed']} 笔。\n",
     "## 一、全部信号：快离场、现役离场 X-0、随机对照\n",
     "| 周期 | 笔数 | 快离场 每笔净R(1 tick) / z | 快离场 (2 tick) | 快离场胜率 | X-0 每笔净R(1 tick) / z | X-0 (2 tick) | X-0 胜率 | 快离场 − X-0（逐笔）/ z | 快离场持有根数中位 | 吃到一小段 | 随机：快离场净R(1 tick) | 随机：吃到一小段 | 齿轮 − 随机（净R）z | 齿轮 − 随机（吃到）z |",
     "|---|---:|---|---|---:|---|---|---:|---|---:|---:|---|---:|---:|---:|"]
for tf in TFS:
    s, r, v = d["overall"][tf]["signals"], d["overall"][tf]["random"], d["vs_random"][tf]
    L.append(f"| {tf} | {s['n']} | {m(s['fast_n1']['mean'])} / {z(s['fast_n1']['z'])} | {m(s['fast_n2']['mean'])} | {s['win_pct_fast_n1']:.1f}% | {m(s['x0_n1']['mean'])} / {z(s['x0_n1']['z'])} | {m(s['x0_n2']['mean'])} | {s['win_pct_x0_n1']:.1f}% | "
             f"{m(s['fast_minus_x0_n1']['mean'])} / {z(s['fast_minus_x0_n1']['z'])} | {s['median_bars_fast']:.0f} | {pc(s['seg']['share'])} | {m(r['fast_n1']['mean'])} | {pc(r['seg']['share'])} | {z(v['fast_n1']['z'])} | {z(v['seg']['z'])} |")
NAMES = {"g_rainbow": "趋势背景（彩虹）", "g_cost": f"成本占比（中位数 {100 * d['median_cost_share']:.1f}% 的 ATR）", "g_K": "慢线保持率 K", "g_rho": "速度比 ρ"}
L.append("\n## 二、四个零件（好的一组 对 差的一组）\n")
L.append("| 零件 | 周期 | 好组 | 笔数 | 快离场净R(1) | (2 tick) | X-0 净R(1) | 吃到 | 差组 | 笔数 | 快离场净R(1) | (2 tick) | X-0 净R(1) | 吃到 | 快离场净R 差 / z | 吃到 差 / z |")
L.append("|---|---|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---|---|")
for key, fac in d["factors"].items():
    for tf in TFS:
        b = fac["by_tf"][tf]; g, w = b["good"], b["bad"]
        L.append(f"| {NAMES[key]} | {tf} | {fac['good']} | {g['n']} | {m(g['fast_n1']['mean'])} | {m(g['fast_n2']['mean'])} | {m(g['x0_n1']['mean'])} | {pc(g['seg']['share'])} | {fac['bad']} | {w['n']} | {m(w['fast_n1']['mean'])} | {m(w['fast_n2']['mean'])} | {m(w['x0_n1']['mean'])} | {pc(w['seg']['share'])} | "
                 f"{m(b['diff_fast_n1']['diff'])} / {z(b['diff_fast_n1']['z'])} | {m(b['diff_seg']['diff'])} / {z(b['diff_seg']['z'])} |")
L.append("\n| 零件 | 算不出的笔数 | 4 个周期里和合并同方向的个数 | 按预登记是否\"有用\" |")
L.append("|---|---:|---:|---|")
for key, fac in d["factors"].items():
    L.append(f"| {NAMES[key]} | {fac['na']} | {fac['tf_same_sign_as_pooled']} | {'是' if fac['verdict_useful'] else '否'} |")
L.append("\n## 三、按品种（四个周期合并）\n")
L.append("| 品种 | 笔数 | 成本占 ATR 中位数 | 快离场每笔净R(1 tick) | (2 tick) | 快离场合计净R(1 tick) | X-0 每笔净R(1 tick) |")
L.append("|---|---:|---:|---:|---:|---:|---:|")
for code, b in sorted(d["by_symbol"].items(), key=lambda kv: kv[1]["median_cost_share"]):
    L.append(f"| `{code}` | {b['n']} | {100 * b['median_cost_share']:.1f}% | {m(b['fast_n1_mean'])} | {m(b['fast_n2_mean'])} | {b['fast_n1_sum']:+.1f} | {m(b['x0_n1_mean'])} |")
L.append("\n## 四、数据范围\n")
L.append("| 品种 | 周期 | K 线数 | 信号数 |")
L.append("|---|---|---:|---:|")
for r in d["inventory"]:
    L.append(f"| `{r['symbol']}` | {r['tf']} | {r['bars']} | {r['signals']} |")
(HERE / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L[:len(L) - len(d['inventory']) - 4]))
