#!/usr/bin/env python3
"""Run 81 (Claude): build report.md from results.json only."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
d = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
TFS = [k for k in d["by_tf"] if k != "all"] + ["all"]
z = lambda x: "—" if x is None else f"{x:+.2f}"
m = lambda x: "—" if x is None else f"{x:+.3f}"
EX = {"E1": "MA3 反穿 MA5", "E2": "反向好 K", "E3": "吊灯", "E4": "E1 或 E2", "X0": "现役 X-0"}
L = ["# Run 81：鼓包 + 影响力 K 入场，四种出场，3m~1d（Claude，2026-11-11）\n",
     f"> 预登记见 `prereg.md`（跑之前写的）。数据截点 `{d['data_cutoff']}`；簇 = 品种 × 周，重抽样 {d['boot']} 次。数字全部来自 `results.json`。未经第二人复验。",
     f"> N = 新识别器（鼓包 + 影响力 K + MA3 拐头）{d['counts']['N']} 笔；G = 现成齿轮 {d['counts']['G']} 笔；R = 顺势随机 {d['counts']['R']} 笔。净 R 默认扣 1 tick 滑点。\n"]
c = d.get("coverage")
if c:
    L += ["## 一、先查编码：ZPJ 的样本判断点上认不认得出（±2 根内、同方向）\n",
          f"- 判断点 {c['points']} 个，能核对的 {c['usable']} 个。",
          f"- **新识别器 N 命中 {c['N_hit']} 个（{100 * c['N_hit'] / c['usable']:.1f}%），齿轮 G 命中 {c['G_hit']} 个（{100 * c['G_hit'] / c['usable']:.1f}%）**；两个都中 {c['both']}，两个都没中 {c['neither']}。",
          "- 命中时相对判断点的位置（负 = 早，正 = 晚）：",
          "", "| | 早 2 根 | 早 1 根 | 同一根 | 晚 1 根 | 晚 2 根 |", "|---|---:|---:|---:|---:|---:|",
          "| N | " + " | ".join(str(c["N_offsets"][k]) for k in ("-2", "-1", "0", "1", "2")) + " |",
          "| G | " + " | ".join(str(c["G_offsets"][k]) for k in ("-2", "-1", "0", "1", "2")) + " |", "",
          "| 样本周期 | 判断点数 | N 命中 | G 命中 |", "|---|---:|---:|---:|"]
    for tf, b in sorted(c["by_tf"].items(), key=lambda kv: -kv[1]["n"]):
        L.append(f"| {tf} | {b['n']} | {b['N']} | {b['G']} |")
L += ["\n## 二、每个周期：三种入场 × 吊灯出场（E3）\n",
      "| 周期 | N 笔数 | N 每笔净R / z | N 胜率 | G 笔数 | G 每笔净R / z | R 每笔净R | N − G 差 / z | N − R 差 / z | G − R 差 / z |", "|---|---:|---|---:|---:|---|---:|---|---|---|"]
for tf in TFS:
    b = d["by_tf"][tf]; s = b["stats"]
    L.append(f"| {tf} | {s['N']['E3']['n']} | {m(s['N']['E3'].get('mean_n1'))} / {z(s['N']['E3'].get('z_n1'))} | {s['N']['E3'].get('win_pct', 0):.1f}% | {s['G']['E3']['n']} | {m(s['G']['E3'].get('mean_n1'))} / {z(s['G']['E3'].get('z_n1'))} | "
             f"{m(s['R']['E3'].get('mean_n1'))} | {m(b['N_minus_G']['E3']['diff'])} / {z(b['N_minus_G']['E3']['z'])} | {m(b['N_minus_R']['E3']['diff'])} / {z(b['N_minus_R']['E3']['z'])} | {m(b['G_minus_R_E3']['diff'])} / {z(b['G_minus_R_E3']['z'])} |")
L.append(f"\n9 个周期里，N − G（E3）和合并同方向的有 {d['N_minus_G_E3_tfs_same_sign']} 个。\n")
L += ["## 三、新入场 N 上的四种出场（加 X-0 参照）\n",
      "| 周期 | 出场 | 笔数 | 每笔净R(1 tick) / z | (2 tick) | 胜率 | 中位数 | 合计净R | 最大的 1% 合计 | 去掉两头各 1% 的每笔 | 这种出场 − 吊灯（逐笔）/ z |", "|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|"]
for tf in TFS:
    b = d["by_tf"][tf]
    for ex in ("E1", "E2", "E4", "E3", "X0"):
        s = b["stats"]["N"][ex]
        if not s.get("n"):
            continue
        pv = b["N_exit_vs_E3"].get(ex)
        L.append(f"| {tf} | {EX[ex]} | {s['n']} | {m(s['mean_n1'])} / {z(s['z_n1'])} | {m(s['mean_n2'])} | {s['win_pct']:.1f}% | {m(s['median_n1'])} | {s['sum_n1']:+.1f} | {s['top1pct_sum']:+.1f} | {m(s['mean_trim1pct'])} | "
                 + (f"{m(pv['mean'])} / {z(pv['z'])}" if pv else "—") + " |")
L.append("\n持有根数中位数（N）：" + "；".join(f"{tf} E1 {d['by_tf'][tf]['median_bars']['N_E1']:.0f} 根 / 吊灯 {d['by_tf'][tf]['median_bars']['N_E3']:.0f} 根" for tf in TFS if d['by_tf'][tf]['median_bars']['N_E1'] is not None) + "\n")
L += ["## 四、齿轮 G 上同样的出场对比（逐笔减吊灯）\n", "| 周期 | MA3 反穿 MA5 − 吊灯 / z | 反向好 K − 吊灯 / z | E1 或 E2 − 吊灯 / z | X-0 − 吊灯 / z |", "|---|---|---|---|---|"]
for tf in TFS:
    g = d["by_tf"][tf]["G_exit_vs_E3"]
    L.append(f"| {tf} | " + " | ".join(f"{m(g[ex]['mean'])} / {z(g[ex]['z'])}" for ex in ("E1", "E2", "E4", "X0")) + " |")
L += ["\n## 五、N 按品种（全部周期合并）\n", "| 品种 | 笔数 | 吊灯 每笔净R / z | 吊灯 合计 | 吊灯 最大的 1% 合计 | MA3 反穿 MA5 每笔净R / z |", "|---|---:|---|---:|---:|---|"]
for code, b in sorted(d["by_symbol_N"].items(), key=lambda kv: -(kv[1]["E3"].get("mean_n1") or -9)):
    e3, e1 = b["E3"], b["E1"]
    if e3.get("n"):
        L.append(f"| `{code}` | {e3['n']} | {m(e3['mean_n1'])} / {z(e3['z_n1'])} | {e3['sum_n1']:+.1f} | {e3['top1pct_sum']:+.1f} | {m(e1['mean_n1'])} / {z(e1['z_n1'])} |")
L += ["\n## 六、N 按触发类型、按均线对\n", "| 分组 | 笔数 | 吊灯 每笔净R / z | MA3 反穿 MA5 每笔净R / z |", "|---|---:|---|---|"]
for name, grp in (("触发", d["N_by_trigger"]), ("均线对", d["N_by_pair"])):
    for k, b in grp.items():
        if b["E3"].get("n"):
            L.append(f"| {name} {k} | {b['E3']['n']} | {m(b['E3']['mean_n1'])} / {z(b['E3']['z_n1'])} | {m(b['E1']['mean_n1'])} / {z(b['E1']['z_n1'])} |")
(HERE / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
