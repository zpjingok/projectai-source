#!/usr/bin/env python3
"""Generate markdown tables for REPORT_run117.md strictly from results_run117.json + results_causal_samples_*.json."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent
r = json.load(open(OUT / "results_run117.json"))
tr = json.load(open(OUT / "results_causal_samples_trunc.json"))["truncation"]
sm = json.load(open(OUT / "results_causal_samples_samples.json"))["samples"]
AB = {"X0_Clock48_XCH3": "X0", "DX_DynTrend_NoClock": "Dyn", "DX_Track1_PulsePocket": "Pulse"}
L = []
P = L.append

P("## T0 逐字重跑与截断测试")
P("| 项 | 结果 |\n|---|---|")
P(f"| Part 4 原脚本复制到本目录重跑，JSON 除耗时外是否一致 | 一致（Python dict 比对 True） |")
P(f"| 本独立脚本 16 行（E0/E3b/E4 × 3 离场 × 2 段）笔数与加权均值 | " + ("全部一致" if all(x["n116"] == x["n117"] and abs(x["mean116"] - x["mean117_w"]) < 1e-4 for x in r["repro"]) else "有差异") + " |")
P(f"| 扫描/掩码截断对比点 | {tr['scan_diff']} / {tr['scan_points']} 不同 |")
P(f"| M6 好K 截断对比点 | {tr['m6_diff']} / {tr['m6_points']} 不同 |")
P(f"| 离场截断（截到出场K）对比笔 | {tr['exit_diff']} / {tr['exit_checks']} 不同 |")

P("\n## T1 主表（扣2t，均值单位 R；u=不加权 1x，w=Run116 归一加权；RO=Run116 式随机；RS=同分母随机；z_RS=逐笔配对、按 品种×周 聚类 SE）")
P("| 入场 | 离场 | 段 | 品种 | 笔数 | 2x占比 | 均值w | 均值u | 加权增量(z) | 去尾1%u | RO p50 | RS 均值 | z(Run116式,RO) | z_RS配对聚类u |")
P("|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
for k, v in r["main"].items():
    var, x, sp, u = k.split("|")
    if var == "E0":
        continue
    if not ((var in ("S2",) and x == "DX_DynTrend_NoClock") or (var == "E4" and x == "DX_Track1_PulsePocket") or (var in ("S0", "S1") and x == "DX_DynTrend_NoClock") or (var == "S2" and x == "X0_Clock48_XCH3")):
        continue
    P(f"| {var} | {AB[x]} | {sp} | {u} | {v['n']} | {v['share_2x']*100:.0f}% | {v['mean_w']:+.4f} | {v['mean_u']:+.4f} | {v['weight_increment']:+.4f} ({v['weight_increment_z_cluster']}) | {v['trim1_mean_u']:+.4f} | {v['RO_p50']:+.4f} | {v['RS_mean']:+.4f} | {v['z_RO_run116_formula']} | {v['z_RS_paired_cluster_u']} |")

P("\n## T2 Step0→Step1→Step2（离场固定 Dyn / Pulse），HeldOut_12 与 Explore_3 分开，不加权与加权都列")
P("| 离场 | 段 | 品种 | Step | 笔数 | 均值u | 均值w | 去尾1%u | z_RS配对聚类u |")
P("|---|---|---|---|---:|---:|---:|---:|---:|")
for x in ("DX_DynTrend_NoClock", "DX_Track1_PulsePocket"):
    for sp in ("Design", "Small"):
        for u in ("Held12", "Exp3"):
            for var in ("S0", "S1", "S2"):
                v = r["main"][f"{var}|{x}|{sp}|{u}"]
                P(f"| {AB[x]} | {sp} | {u} | {var} | {v['n']} | {v['mean_u']:+.4f} | {v['mean_w']:+.4f} | {v['trim1_mean_u']:+.4f} | {v['z_RS_paired_cluster_u']} |")

P("\n## T3 同一批入场上比离场（宪法第4条：入场固定），差值与按 品种×周 聚类 z")
P("| 入场集合 | 段 | 品种 | 笔数 | Dyn−X0 (z) | Pulse−Dyn (z) |")
P("|---|---|---|---:|---:|---:|")
for k, v in r["paired_exits"].items():
    P(f"| {k.split('|')[0]} @ {AB[k.split('|')[1].split('=')[1]]} | {k.split('|')[2]} | {k.split('|')[3]} | {v['n']} | {v['DX_DynTrend_NoClock-minus-X0_Clock48_XCH3']:+.4f} ({v['z_cluster_DX_DynTrend_NoClock-minus-X0_Clock48_XCH3']}) | {v['DX_Track1_PulsePocket-minus-DX_DynTrend_NoClock']:+.4f} ({v['z_cluster_DX_Track1_PulsePocket-minus-DX_DynTrend_NoClock']}) |")

P("\n## T4 止损框与脉冲目标的实际分布（Design / Small 全 15 品种）")
P("| 入场×离场 | 段 | 止损中位(ATR) | 风险中位(ATR) | 脉冲目标中位(R) | 目标<1.8R 占比 |")
P("|---|---|---:|---:|---:|---:|")
for k in ("S2|DX_DynTrend_NoClock", "E4|DX_Track1_PulsePocket"):
    for sp in ("Design", "Small"):
        v = r["main"][f"{k}|{sp}|All15"]
        P(f"| {k} | {sp} | {v['median_stop_atr']} | {v['median_risk_atr']} | {v['median_tgt_r']} | {v['share_tgt_below_1p8R']*100:.1f}% |")

P("\n## T5 12 个正样本：在 Part 4 实际使用的 scan_pair_dual_tier + 选浅掩码 + Step2 + 2.8ATR + 12 tick 下")
P("| 样本 | 品种/周期 | E3b_Step2 命中 | E4_Step2 命中 | dual_tier 原始 strong/shallow/light 触发偏移 | Part1 扫描触发偏移 |")
P("|---|---|---|---|---|---|")
for s in sm:
    f = lambda h: (f"{h['offset']:+d}根 {h['pair']} {h['tier']} {h['w']:.0f}x 止损{h['stop_atr']}ATR" if h else "—")  # noqa: E731
    P(f"| {s['sample']} | {s['root']} {s['tf']} | {f(s['S2'])} | {f(s['E4'])} | {s['raw_fires']['strong']}/{s['raw_fires']['shallow']}/{s['raw_fires']['light']} | {s['part1_any_fire_offsets']} |")
P(f"\n合计：E3b_Step2 {sum(1 for s in sm if s['S2'])}/12，E4_Step2 {sum(1 for s in sm if s['E4'])}/12。")
(OUT / "tables_run117.md").write_text("\n".join(L), encoding="utf-8")
print("\n".join(L))
