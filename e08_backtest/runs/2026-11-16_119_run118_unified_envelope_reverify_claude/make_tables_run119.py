#!/usr/bin/env python3
"""Generate markdown tables for REPORT_run119.md strictly from Run 119 / Run 118 result JSONs."""
from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parent
m = json.load(open(OUT / "results_run119_market.json", encoding="utf-8"))
s = json.load(open(OUT / "results_run119_samples.json", encoding="utf-8"))
tr = json.load(open(OUT / "results_run119_trunc.json", encoding="utf-8"))
r1 = json.load(open(OUT / "results_run118.json", encoding="utf-8"))

L = []
P = L.append

# T0
repro_ok = sum(1 for x in m["repro"] if x["identical"])
repro_tot = len(m["repro"])
P("## T0 复现与因果截断测试汇总")
P("| 检查项 | 结果 |")
P("|---|---|")
P(f"| Part 1 原脚本重跑 (`results_run118.json`, `skipped_val_pre2025_bar_checks`) | 除耗时外逐字节一致（`True`），跳过检验段 K 线检查计数 `{r1['skipped_val_pre2025_bar_checks']:,}` |")
P(f"| Part 2 独立复跑与原结果对比 (`results_run119_market.json['repro']`) | `{repro_ok} / {repro_tot}` 格完全一致 |")
P(f"| `gate_unified` + `gate_layer` 因果截断测试 (`results_run119_trunc.json`) | `{tr['diffs']} / {tr['points']:,}` 处差异 |")
P(f"| `check_r1_to_r5_at_bar` (`R1..R5` 标志) 因果截断测试 | `{tr['flag_diffs']} / {tr['flag_points']:,}` 处差异 |")

# T1
P("\n## T1 12 个正样本（`STR-V2-0012/S-0468 .. S-0378`）：报告口径（`raw`，无 12-tick 过滤）vs 实盘回测口径（`with_12tick`）")
P("| 门控 | 报告口径 (`raw`) | 实盘 12-tick 口径 (`with_12tick`) | 差异 |")
P("|---|---:|---:|---:|")
gate_order = (
    "U1_Balanced_S1",
    "U2_AllSwing_S1",
    "U3_TightStop_PulseTrack",
    "L0_Base_U2",
    "L1_Plus_R1_M6OrBulge10",
    "L2_Plus_R2_CloseAboveFastMA",
    "L3_Plus_R3_NextSlowFan",
    "L4_Plus_R4_SlowMAAdvancing",
    "L5_Plus_R5_RetraceLe76",
)
for g in gate_order:
    v = s["summary"][g]
    P(f"| `{g}` | {v['raw']}/12 | {v['with_12tick']}/12 | {v['with_12tick'] - v['raw']:+d} |")

P("\n### T1b 4 个小周期样本在小周期 `>= 12 tick` 过滤下的逐样本变化")
P("| 样本 | 品种/周期 | 门控 | `raw`（偏移/载体/止损tick/ATR） | `with_12tick`（偏移/载体/止损tick/ATR） |")
P("|---|---|---|---|---|")
fmt_hit = lambda h: (f"{h['off']:+d}根 `{h['pair']}` {h['stop_ticks']}t ({h['stop_atr']}ATR)" if h else "—")
for row in s["rows"]:
    if not row["is_small"]:
        continue
    for g in ("U1_Balanced_S1", "U2_AllSwing_S1", "U3_TightStop_PulseTrack", "L1_Plus_R1_M6OrBulge10", "L4_Plus_R4_SlowMAAdvancing"):
        P(f"| `{row['sample']}` | `{row['root']} {row['tf']}` | `{g}` | {fmt_hit(row[g]['raw'])} | {fmt_hit(row[g]['with_12tick'])} |")

# T2
P("\n## T2 Part 1 固定入场配对离场（`DX_PureNoClock_XCH3` vs `X0_Clock48_XCH3`）与持仓/尾部拆解")
P("| 数据段 | 入场变体 | 品种范围 | 笔数 | `X0` 均R | `PureNoClock` 均R | `PureNoClock - X0` (`z`) | `SlowMACross - X0` (`z`) | `TruePulse18R - X0` (`z`) |")
P("|---|---|---|---:|---:|---:|---:|---:|---:|")
for pr in r1["paired_exit_rows"]:
    P(
        f"| `{pr['split']}` | `{pr['variant']}` | `{pr['universe']}` | {pr['n']} | "
        f"{pr['mean_X0']:+.4f} | {pr['mean_PureNoClock']:+.4f} | "
        f"{pr['PureNoClock_minus_X0']:+.4f} ({pr['z_PureNoClock_minus_X0']:+.2f}) | "
        f"{pr['SlowMACross_minus_X0']:+.4f} ({pr['z_SlowMACross_minus_X0']:+.2f}) | "
        f"{pr['TruePulse18R_minus_X0']:+.4f} ({pr['z_TruePulse18R_minus_X0']:+.2f}) |"
    )

P("\n### T2b `L0 (=U2) @ X0` 槽位持仓时长与 `end_horizon` 拆解")
P("| 数据段/范围 | 笔数 | `X0` 均R | `NC` 均R | `diff` (`z`) | `X0` 超时占比 | 超时单 `diff` | `NC` `end_horizon` 占比 | 剔除 `end_horizon` `diff` (`z`) | 均持仓根 `X0 -> NC` | 每100根收益 `X0 -> NC` |")
P("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
for k in ("Design_30m_4d|All15", "Design_30m_4d|Held12", "SmallTF_3m_15m|All15", "SmallTF_3m_15m|Held12"):
    v = m["hold"][k]
    P(
        f"| `{k}` | {v['n']} | {v['mean_x0']:+.4f} | {v['mean_nc']:+.4f} | "
        f"{v['diff']:+.4f} ({v['z']:+.2f}) | {v['share_x0_timeout']*100:.1f}% | {v['mean_diff_on_timeout_trades']:+.4f} | "
        f"{v['share_nc_end_horizon']*100:.2f}% | {v['diff_excl_nc_end_horizon']:+.4f} ({v['z_excl_end']:+.2f}) | "
        f"{v['mean_bars_x0']:.1f} -> {v['mean_bars_nc']:.1f} | {v['r_per_100bars_x0']:+.4f} -> {v['r_per_100bars_nc']:+.4f} |"
    )

# T3
P("\n## T3 Part 2 分层消融（`L0 -> L5`）跨 4 个品种集与 3 种随机对照（不加权 `1x` 扣 2t）")
P("| 数据段 | 离场 | 层级 | 品种集 | 笔数 | 均R | 去尾1% | `RS_base` (`z`) | `RS_env` (`z`) | `RS_match` (`z`) |")
P("|---|---|---|---|---:|---:|---:|---:|---:|---:|")
LAYERS = (
    "L0_Base_U2",
    "L1_Plus_R1_M6OrBulge10",
    "L2_Plus_R2_CloseAboveFastMA",
    "L3_Plus_R3_NextSlowFan",
    "L4_Plus_R4_SlowMAAdvancing",
    "L5_Plus_R5_RetraceLe76",
)
UNIS = ("All15", "SampleSym9", "PureUnseen9_run118", "TrueUnseen6")
for sp in ("Design_30m_4d", "SmallTF_3m_15m"):
    for ex in ("DX_PureNoClock_XCH3", "X0_Clock48_XCH3"):
        for ly in LAYERS:
            for un in UNIS:
                v = m["uni"][f"{sp}|{ex}|{ly}|{un}"]
                P(
                    f"| `{sp}` | `{ex}` | `{ly}` | `{un}` | {v['n']} | {v['mean']:+.4f} | {v['trim1']:+.4f} | "
                    f"{v['RS_base']:+.4f} ({v['z_base']:+.2f}) | {v['RS_env']:+.4f} ({v['z_env']:+.2f}) | {v['RS_match']:+.4f} ({v['z_match']:+.2f}) |"
                )

# T4
P("\n## T4 按周期挑层（`Intraday 3m~30m = L4` vs `Big 60m~2d = L1`）过拟合检验")
P("| 离场 | 周期组 | 规则 | 品种集 | 笔数 | 均R | 去尾1% | `RS_base` (`z`) | `RS_env` (`z`) | `RS_match` (`z`) |")
P("|---|---|---|---|---:|---:|---:|---:|---:|---:|")
for ex in ("DX_PureNoClock_XCH3", "X0_Clock48_XCH3"):
    for grp in ("Intraday_3m_30m", "Big_60m_2d"):
        for rule in ("AllL0", "AllL1", "AllL4", "Run118_rule", "BestOnScratch6"):
            for un in ("Scratch6", "PureUnseen9_run118", "TrueUnseen6", "All15"):
                v = m["selection"][f"{ex}|{rule}|{grp}|{un}"]
                P(
                    f"| `{ex}` | `{grp}` | `{rule}` | `{un}` | {v['n']} | {v['mean']:+.4f} | {v['trim1']:+.4f} | "
                    f"{v['RS_base']:+.4f} ({v['z_base']:+.2f}) | {v['RS_env']:+.4f} ({v['z_env']:+.2f}) | {v['RS_match']:+.4f} ({v['z_match']:+.2f}) |"
                )

# T5
P("\n## T5 设计段前后半程（`early` vs `late`）时间稳定性检验")
P("| 数据段 | 离场 | 层级 | 品种集 | 时段 | 笔数 | 均R | 去尾1% | `RS_base` (`z`) | `RS_match` (`z`) |")
P("|---|---|---|---|---|---:|---:|---:|---:|---:|")
for sp in ("Design_30m_4d", "SmallTF_3m_15m"):
    for ex in ("DX_PureNoClock_XCH3", "X0_Clock48_XCH3"):
        for ly in ("L0_Base_U2", "L1_Plus_R1_M6OrBulge10", "L4_Plus_R4_SlowMAAdvancing", "L5_Plus_R5_RetraceLe76"):
            for un in ("All15", "TrueUnseen6"):
                for half in ("early", "late"):
                    v = m["halves"][f"{sp}|{ex}|{ly}|{un}|{half}"]
                    P(
                        f"| `{sp}` | `{ex}` | `{ly}` | `{un}` | `{half}` | {v['n']} | {v['mean']:+.4f} | {v['trim1']:+.4f} | "
                        f"{v['RS_base']:+.4f} ({v['z_base']:+.2f}) | {v['RS_match']:+.4f} ({v['z_match']:+.2f}) |"
                    )

text = "\n".join(L) + "\n"
(OUT / "tables_run119.md").write_text(text, encoding="utf-8")
print(f"Generated tables_run119.md ({len(L)} lines)")
