"""Run 96: report.md from overlaps.json / route_entry.json / route_exit.json / pairs.json (numbers only from JSON)."""
import json

import lib

J = lambda n: json.loads((lib.HERE / n).read_text())
OV, EN, EX, PR = J("overlaps.json"), J("route_entry.json"), J("route_exit.json"), J("pairs.json")
P = lambda x: f"{100 * x:.0f}%"
NAME = {
    "t_R4": "最后一根收盘端影线 / 振幅", "t_R1": "最后一根开盘端影线 / 振幅", "slope20": "MA20 3 根斜率（ATR，顺势为正）",
    "slope10": "MA10 3 根斜率", "slope5": "MA5 3 根斜率", "acc5": "MA5 斜率的变化（加快为正）",
    "gap510": "MA5−MA10 间距（ATR）", "dgap510": "MA5−MA10 间距 3 根变化（张开为正）", "gap1020": "MA10−MA20 间距（ATR）",
    "dgap1020": "MA10−MA20 间距 3 根变化", "close_above_ma": "收在 MA5/10/20 顺势外侧的条数", "fan": "MA5/10/20 顺势排开",
    "trough_lag": "10 根内逆向极点距今几根", "up_run": "到最后一根为止连续顺势 K 的根数", "depth20": "框的逆向极点离前 20 根顺势极点（ATR）",
    "b_R1": "整框当一根看：开盘端影线 / 振幅", "t_share": "最后一根振幅 / 框振幅", "pre20": "框前一根离 MA20（ATR）",
    "probe": "回踩碰到 MA5/10/20 的条数", "counter_share": "框内逆势 K 占比", "rebound": "收盘离 10 根内逆向极点（ATR）",
    "ext5": "逆向 K 前一根收盘离 MA5（ATR）", "ext20": "逆向 K 前一根收盘离 MA20（ATR）", "leg_gain": "这一段涨幅（ATR）：连续顺势 K 的起点到最高点",
    "run": "逆向 K 之前连续顺势 K 的根数", "giveback": "逆向 K 收盘吐回这一段的比例", "at_high20": "这一段的高点是 20 根内最高",
    "x_vs_run": "逆向 K 实体 / 前面顺势 K 平均实体", "x_R1": "逆向 K 开盘端影线 / 振幅", "x_R4": "逆向 K 收盘端影线 / 振幅",
    "below5": "逆向 K 收在 MA5 逆势侧", "x_below_prev_low": "逆向 K 收盘低于前一根最低", "up_share": "框内顺势 K 占比",
    "max_body_run": "这一段里最大实体（ATR）", "box_is_leg": "框的起点 = 这一段的起点（或前一根）"}
nm = lambda q: NAME.get(q, q)


def rule(res):
    if "path" not in res:
        return [f"- 样本 {res['n']} 个，太少，不归纳。"]
    out = [f"- 样本 {res['n']} 个 / {res['events']} 个事件。{('对照：' + res['ctrl_filter']) if res.get('ctrl_filter') else ''}",
           "", "| 逐条加的条件 | 样本满足 | 同大小对照满足 |", "|---|---:|---:|"]
    for i, p in enumerate(res["path"]):
        c = p["cond"]
        out.append(f"| {'+ ' if i else ''}{nm(c[0])} {c[1]} {c[2]:g} | {P(p['sample'])} | {P(p['ctrl'])} |")
    cv = res.get("left_one_underlying_out")
    if cv:
        out.append(f"| 留出一个品种再归纳、用在留出的品种上 | {P(cv['sample'])} | {P(cv['ctrl'])} |")
        out += ["", "各折选中的条件：" + "；".join(f"{nm(k.split()[0])} {k.split()[1]} ×{v}" for k, v in cv["picked"].items())]
    return out


def feat_rows(res, keys):
    out = ["", "| 量 | 样本中位 | 对照中位 | z |", "|---|---:|---:|---:|"]
    for q in keys:
        v = res["table"].get(q)
        if not v:
            continue
        z = (v["u"] or {}).get("z_event")
        a, b = (v["sample_mean"], v["ctrl_mean"]) if q in ("fan", "below5", "x_below_prev_low", "at_high20", "box_is_leg") else (v["sample_med"], v["ctrl_med"])
        out.append(f"| {nm(q)} | {a:.2f} | {b:.2f} | {'—' if z is None else f'{z:+.1f}'} |")
    return out


g, d, x = OV["good_k"], OV["danger_k"], OV["good_vs_danger"]
k = g["same_chart_kinds"]
EC, XC = EN["classes"], EX["classes"]
xa, xk, xkt = (XC[n] for n in list(XC)[:1] + list(XC)[2:4])
L = ["# 入场 K / 危险 K 两条线按标签归纳（Run 96，Claude 2026-11-15；识别检查，不是回测）", "",
     "**口径**：全部镜像成「做多 / 持有多单」读。对照 = 同一张图 ±600 根里、同样框长、最后一根同方向且实体/ATR 相差 ±25% 的窗口（图太短用同品种连续合约，截到该图最后一根）。"
     "「样本满足 / 对照满足」按事件平均（同品种同方向时间重叠的框、别的周期画的同一段 = 一个事件）。"
     "归纳 = 机器从候选量里逐条挑最能分开样本和对照的条件（最多 3 条），再留出一个品种检查。**只说明机器能不能认出 ZPJ 画的 K，不说明赚不赚钱；阈值是样本内的，当参数用。**", "",
     "## 1. 框的重叠", "",
     f"- 好K {g['samples']} 个样本 = {g['events']} 个事件；危险K {d['samples']} 个 = {d['events']} 个事件。",
     f"- 好K 同一张图上重叠 {g['same_chart_pairs']} 对：单根 / 小框正好落在大框**最后一根** {k.get('nested: small box ends on the last bar of the big box', 0)} 对，"
     f"落在大框第一根 {k.get('nested: small box starts on the first bar of the big box', 0)} 对，完全相同 {k.get('identical', 0)} 对，部分重叠 {k.get('partial', 0)} 对，"
     f"在中间 {k.get('nested: small box in the middle of the big box', 0)} 对。→ 多根框多数 = 「前面的回踩 + 触发那一根」，触发 K 就是最后一根。",
     f"- 好K 和危险K 之间重叠 {x['pairs']} 对（好K {x['good_samples']} 个、危险K {x['danger_samples']} 个）：{x['bars_point_opposite']} 对是**同方向**（空单的好K 落在空单的危险K 框里），"
     f"只有 {x['bars_point_same_way']} 对是「反方向的好K = 危险K」。",
     f"- 同方向的 {PR['pairs']} 对里，好K 结束在危险K 框的前 1/3 有 {PR['pos_first_third']} 对、中段 {PR['pos_middle']} 对、后 1/3 {PR['pos_last_third']} 对、框尾或之后 {PR['pos_at_or_after_end']} 对"
     f"（位置中位 {PR['pos_median']:.2f}，0 = 框头、1 = 框尾）。→ 危险K 框 = 一整段行情，好K 是这段的入场，框的最后一根是离场。",
     "- 统计时重叠的框只算一个事件，不重复计数。", "",
     "## 2. 入场线（好K，STR-V2-0010）", "",
     f"用到 {EN['used']}/{EN['samples']} 个（剔除：{EN['skipped']}）。硬盘上的标签分布（全部 {EN['samples']} 个）：",
     "", "| K 根数 | 结构标签 | 个数 |", "|---|---|---:|"]
L += [f"| {a.split(' | ')[0]} | {a.split(' | ')[1]} | {b} |" for a, b in sorted(EN["tag_counts_all"].items())]
for name in EC:
    L += ["", f"### {name}", ""] + rule(EC[name])
    if EC[name].get("fixed"):
        L += ["", "固定公式（不是归纳出来的，用来对比）：" + "；".join(
            f"{ {'shape (H-19)': '单根形状', 'shape + fan': '形状 + 均线排开', 'fan + close beyond MA5/10/20': '均线排开 + 收在三线外侧'}[a]} {P(v['sample'])} vs {P(v['ctrl'])}"
            for a, v in EC[name]["fixed"].items())]
L += ["", "## 3. 离场线（危险K，STR-V2-0013；镜像成持有多单，危险 K = 阴线）", "",
      f"用到 {EX['used']}/{EX['samples']} 个（剔除：{EX['skipped']}）。最后一根不是逆向 K 的 {len(EX['last_bar_not_counter'])} 个：{'、'.join(EX['last_bar_not_counter'])}。",
      f"K 根数：{EX['tag_counts_all']}。",
      "", "**框的结构**：一串顺着持仓方向的 K，最后一根是第一根逆向 K。", ""]
for name in XC:
    L += [f"### {name}", ""] + rule(XC[name]) + [""]
L += ["### 关键量（全部样本，对照 = 所有同大小逆向 K）"] + feat_rows(xa, ["run", "leg_gain", "ext5", "ext20", "at_high20", "acc5", "dgap510", "slope5", "giveback", "x_vs_run", "below5", "x_below_prev_low", "x_R1", "x_R4"])
L += ["", "### 关键量（K>3，对照只取趋势里的）"] + feat_rows(xkt, ["run", "leg_gain", "ext5", "at_high20", "acc5", "dgap510", "giveback", "below5", "up_share", "box_is_leg"])
fx = xa["fixed"]
L += ["", "### ZPJ 备注里的两句话", "",
      f"- 「空头趋势里出现多头的好K 就是危险K」：逆向 K 自己是反方向单根好K 形状的 {P(fx['note 1: counter bar has the opposite good-K shape']['sample'])}，同大小逆向 K {P(fx['note 1: counter bar has the opposite good-K shape']['ctrl'])}——只是少数样本的样子，不是危险K 的共性。"
      f"逆向 K 的开盘端影线偏长（{xa['table']['x_R1']['sample_med']:.2f} vs {xa['table']['x_R1']['ctrl_med']:.2f}），收盘端影线没区别。",
      f"- 「一根逆势大 K，然后 3~4 根才走回去」：按「框第一根逆向实体 ≥0.7 ATR、整框净移动 ≤0.6 ATR」只找到 {len(EX['note2_big_counter_then_slow_giveback'])} 个（{'、'.join(EX['note2_big_counter_then_slow_giveback'])}）。是另一种危险区，样本太少，先单列。",
      "", "## 4. 归纳出的公式草案（候选，未回测）", "",
      "| 编号 | 用在哪 | 条件（镜像成多） | 样本 vs 对照 | 留出品种 |", "|---|---|---|---|---|"]


def frow(code, where, res):
    cv = res["left_one_underlying_out"]
    last = res["path"][-1]
    conds = " 且 ".join(f"{nm(p['cond'][0])} {p['cond'][1]} {p['cond'][2]:g}" for p in res["path"])
    return f"| {code} | {where} | {conds} | {P(last['sample'])} vs {P(last['ctrl'])} | {P(cv['sample'])} vs {P(cv['ctrl'])} |"


L += [frow("E1", "单根好K（全部）", EC["K1 全部"]), frow("E1b", "单根好K · 回踩后（无结构标签）", EC["K1 · 无结构标签（回踩后）"]),
      frow("E2", "多根好K（全部）", EC["K≥2 全部"]), frow("E2a", "多根好K · 顶/底分型（对照也有分型）", EC["K≥3 · 顶/底分型"]),
      frow("X1", "危险K（全部）", xa), frow("X2", "危险K · K>3", xk), frow("X2t", "危险K · K>3（只和趋势里的逆向 K 比）", xkt)]
L += ["", "## 5. 读法和会判错的地方", "",
      "- **入场单根**：收盘端影线小 + 中期均线顺势，就能认出八成；开盘端长影线（试探）是第二位的。「顺势K」这一类样本少，留出品种后不稳，不单独立公式。",
      "- **入场多根**：最后一根之前不是连涨（连续顺势 K ≤2 根）+ MA20 顺势；也就是「回踩刚结束的第一、二根顺势 K」。分型这一类加了框形状条件后留出品种掉得多，样本只有十几个事件，先当参数。",
      "- **离场**：这一段从起点已经走了约 2 ATR 以上、离 MA5 拉开、MA5 在加速、高点是 20 根新高，然后出现第一根逆向 K。这根逆向 K 通常不大、多数还没跌破 MA5——他是在加速段的第一根反向 K 就走，不等破均线。",
      "- **两条线接起来**：好K 多在这一段的前 1/3 入场，危险K 是这一段的结束。入场条件（回踩刚结束）和离场条件（拉开 + 加速后的第一根反向 K）描述的是同一段的两头。",
      "- **会判错**：① 对照只配了大小，没配趋势阶段，所以均线类条件一部分是在认「趋势里」而不是认 K；② 危险K 样本都是他事后画的成功离场，没有「按这个条件走了、结果行情继续」的反例，这要靠机器命中里去找；③ 留出品种只有十来个品种，事件数 12~42，结论的精度有限；④ 没有任何盈亏。",
      "", "数据：`overlaps.json`、`route_entry.json`、`route_exit.json`、`pairs.json`（每个样本的特征在各自的 `records` 里）。"]
(lib.HERE / "report.md").write_text("\n".join(L) + "\n")
print("report.md written", len(L), "lines")
