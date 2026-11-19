"""Render all reported sample counts from evidence.json and sequence.json."""
from collections import Counter, defaultdict
from statistics import mean
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
audit = json.loads((HERE / "evidence.json").read_bytes())
extra = json.loads((HERE / "sequence.json").read_bytes())
rows, details = audit["samples"], extra["rows"]
events = {r["id"]: r["event_id"] for r in rows}
labels = extra["tag_count"]
is_up = lambda f: f["prior_ma20_directional_delta"] > 0


def pairs(tag, feature):
    return [r for r in rows if tag in r["labels"] and r["matched_control"]
            and r["features"][feature] is not None and r["matched_control"]["features"][feature] is not None]


def tally(group, test):
    return " / ".join(str(sum(bool(test(f(r))) for r in group))
                      for f in (lambda r: r["features"], lambda r: r["matched_control"]["features"]))


def stat(tag, feature):
    return next(x for x in audit["summary"] if x["label"] == tag and x["timeframe"] == "ALL" and x["feature"] == feature)


k1 = pairs("K1", "k1_hit")
multi = pairs("顺势K", "multi_hit")
shape = lambda f: f["last_directional_body"] > 0 and f["opening_wick_range"] >= .25 and f["closing_wick_range"] <= .25
recovered = lambda f: bool(f["recovery_pairs_offsets"])
seq = [x for x in details if "顶底连k" in x["tags"]]
turn = [x for x in details if "let_ma_拐头" in x["tags"]]
cross = [x for x in details if "穿越均线" in x["tags"]]
f1, f2 = stat("K1","k1_hit"), stat("顺势K","multi_hit")
up_k1 = [r for r in k1 if is_up(r["features"]) and is_up(r["matched_control"]["features"])]
up_multi = [r for r in multi if is_up(r["features"]) and is_up(r["matched_control"]["features"])]
piv = stat("顶底连k", "pivot_hit")
strong = stat("顶底连k", "pivot_followup_hit")


def reference(endpoint_matched):
    result = defaultdict(list)
    count = 0
    for row in seq:
        controls = [c for c in row["controls"] if not endpoint_matched or c["ends"]]
        if controls:
            count += 1
            result[events[row["id"]]].append(mean(c["bridge"] for c in controls))
    return count, len(result), mean(mean(v) for v in result.values())


def ma_stats(group, feature, p):
    paired = [r for r in group if r.get("paired_features")]
    hit = lambda r, key: r[key]["turns"][str(p)][feature]
    return (f'{sum(hit(r,"features") for r in group)}/{len(group)}',
            f'{sum(hit(r,"features") for r in paired)} / {sum(hit(r,"paired_features") for r in paired)}（{len(paired)} 对）')


matched_n, e_n, ref_all = reference(False)
_, _, ref_ends = reference(True)
direction = Counter(x["direction"] for x in rows)
no_tags = sum(not r["labels"] for r in rows)
short_only = {r["id"]:r for r in rows}
ex = short_only["STR-V2-0010/S-0537"]["features"]
s539 = next(x for x in details if x["id"] == "STR-V2-0010/S-0539")
eq = [x for x in rows if x["label_length_disagreement"]]
report = f"""# STR-V2-0010 · 好 K 与均线的几何刻画

2026-11-18 · 设计样本描述研究

**最值得先放进策略对照实验的是单根影线与框前 MA20 方向的组合，其次是多根回调后收复逆向实体。** 前者在 {len(k1)} 对相似窗口中的命中数为 {tally(k1, lambda f:f['k1_hit'])}（样本 / 对照）。「顶底连k」适合表达过程，其辨别力对首尾颜色的匹配很敏感。「穿线」和「令均线拐头」应分别计算，后者可以精确检验当根实体是否起了作用。

![两张实际样本框，显示单根影线和多根连K](examples.png)

## 样本与时点

读当前未删除的 {len(rows)} 份样本 JSON 和 {audit['dataset_count']} 份冻结行情，索引与有效 ID 一致。做空 {direction['short']} 张，做多 {direction['long']} 张。有普通标签 {len(rows)-no_tags} 张，没有普通标签 {no_tags} 张。下表多标签可重叠。每个样本的全称、修订号、数据引用和原始数值见[逐样本证据](evidence.json)。

|普通标签|当前张数|最近一次添加可追溯到旧批写的张数|
|---|---:|---:|
"""
for tag in ("K1","K2","K3","K>3","顺势K","顶分型","底分型","顶底连k","穿越均线","let_ma_拐头"):
    report += f'|{tag}|{labels[tag]}|{len(extra["known_batch_added"].get(tag,[]))}|\n'
report += f"""
已跳过所有大小写形式的 `ai:*`。部分普通标签曾由 ZPJ 授权脚本写入。上表通过当前标签的添加修订号与旧日志逐条匹配。其余记录的填写人未逐条核实。旧分型、顺势标签和旧规则共用几何定义，重合程度不能独立证明识别出了人的判断。[原始操作记录](../../claude_session_logs/2026-11-12_goodk-sample-anatomy.md) · [批写关联明细](sequence.json)

所有样本均无独立的 `main_judgment_time`。框尾柱标识与 `decision_time`、`entry_time` 相同，特征只计算到该柱收盘。框内共 {sum(r['features']['length'] for r in rows)} 根柱，冻结行均带完整标志。{audit['quality_summary']['dataset_status']['review_required']} 张行情为 `review_required`。当前只能核对收盘后的几何，缺少逐笔历史可用时刻。按同标的、同方向、框覆盖时间重叠做传递合并，共 {audit['event_count']} 个近似事件；期指和对应现货指数按共同标的归组。日线、多日线和时段线的区间末端采用名义周期，集群边界存在误差，事件数不等于独立交易次数。

K2 单独只有 {labels["K2"]} 张，暂不为它拟合独立规则。实际框长与标签不一致的有 {len(eq)} 张。STR-V2-0010/S-0017 和 STR-V2-0010/S-0473 指向同一段碳酸锂 240 分钟四根 K，历史改框后分别沿用 K1、K3。STR-V2-0010/S-0423 同时带顶、底标签，方向为空头；方向性枢轴用空头顶，未强行判定底标签错误。样本自身的 outcome 未用于计算。每个周期与方向的明细都保存在 evidence.json 的 summary。

## 公式一 · 单根顺势收尾

令方向 `d=+1` 表示做多，`d=-1` 表示做空。把空头镜像为多头，`o=dO, c=dC, h=max(dH,dL), l=min(dH,dL)`。已收盘柱振幅 `R=h-l>0`。定义

```text
W开 = (min(o,c) - l) / R
W收 = (h - max(o,c)) / R
T20 = d × [MA20(a−1) − MA20(a−2)]
```

`a` 为框首，`t` 为框末。K1 用 `a=t`。此次示例条件是 `c>o、W开≥0.25、W收≤0.25、T20>0`，比例是本次固定试算值。实作时保存两个连续比例，实体占比等于 `1−W开−W收`，重复叠加这三项会重复计权。该组合延续项目 F-36 / F-37 的影线与背景思路，阈值与冻结识别器各自独立。

**意思**：空头看阴线、上影、接近最低处收盘，多头镜像。框前一根均线的方向可把已有背景与当根自身的拉动分开。STR-V2-0010/S-0537 的开盘侧占 {ex['opening_wick_range']:.1%}、收盘侧占 {ex['closing_wick_range']:.1%}。STR-V2-0010/S-0538 虽有多项普通标签，也会被这个开盘侧下限排除。

|同一批 {len(k1)} 对窗口|样本命中 / 对照命中|
|---|---:|
|仅实体方向与两段影线|{tally(k1,shape)}|
|仅框前 MA20 顺向|{tally(k1,is_up)}|
|形状与均线同时成立|{tally(k1,lambda f:f['k1_hit'])}|

进一步限定样本和对照两边框前 MA20 都已顺向，留下 {len(up_k1)} 对，影线组合的命中数仍为 {tally(up_k1, shape)}。此项针对同向背景，未匹配斜率大小或趋势阶段。全部可计算的 K1 标签样本命中 {f1['sample_hits']}/{f1['sample_n']}。有匹配对照的近似事件中，两侧分别命中 {f1['matched_event_sample_hits']} / {f1['matched_event_control_hits']}（共 {f1['matched_event_n']} 个事件，事件内任一张命中即计一次）。均线提高当前组合的选择性，也漏掉部分同形状样本。

## 公式二 · 多根回调后的收复

在框内找 `a≤i<j≤t`，同时满足 `cᵢ<oᵢ、cⱼ>oⱼ、cⱼ>oᵢ`，再检查框前 `T20>0`。即先有一根逆势实体，随后一根顺势 K 的收盘越过它的开盘。连续量可用 `(cⱼ−oᵢ)/ATR14(a−1)` 表示收复余量。ATR14 取此前 14 根真实振幅的算术平均。

|同一批 {len(multi)} 对多根「顺势K」窗口|样本命中 / 对照命中|
|---|---:|
|仅出现逆向实体且随后收复|{tally(multi,recovered)}|
|仅框前 MA20 顺向|{tally(multi,is_up)}|
|收复与均线同时成立|{tally(multi,lambda f:f['multi_hit'])}|

进一步限定两边框前 MA20 均顺向，收复形态命中数为 {tally(up_multi,recovered)}（{len(up_multi)} 对）。有配对的近似事件中，组合的命中数为 {f2['matched_event_sample_hits']} / {f2['matched_event_control_hits']}（共 {f2['matched_event_n']} 个事件）。排除「顺势K」最近一次添加匹配旧批写的样本，仍为 {tally([r for r in multi if r['id'] not in extra['known_batch_added']['顺势K']],lambda f:f['multi_hit'])}（{len([r for r in multi if r['id'] not in extra['known_batch_added']['顺势K']])} 对）。

本轮验的是框内存在这样一对柱。若把它用作策略触发，需事前选定回调起点与待收复的逆向 K，在首次收复的 `j` 收盘判定。任选一个小阴实体就算收复，会把弱反弹也算进去。可将“收复最大逆向实体所需的根数”与“仅收复最近逆向实体”作单变量对照。STR-V2-0010/S-0341 的文字专门提醒大逆向实体后磨多根才走回去；备注指向离场区域，此处只作为待检验的反例线索。

## 公式三 · 顶底连 K 的时序与分型几何

令 `bᵢ=cᵢ−oᵢ`。这批「顶底连k」可用 `bₐ>0、bₜ>0、min(bₐ₊₁…bₜ₋₁)<0、cₜ≥oₐ` 概括。即两头顺势，中间真正逆走过，末端收回首根开盘。公式是看过这些标签样本后归纳出来的。{sum(x['features']['bridge'] for x in seq)}/{len(seq)} 张满足，涉及 {len({events[x['id']] for x in seq})} 个近似事件。STR-V2-0010/S-0547 的五根颜色为“顺、逆、顺、逆、顺”，要求只换色两次会漏掉它。

为了看首尾同色本身贡献了多少，在同张冻结图此前最多 600 根中找同框长、同末根方向、末根实体/末根前 ATR14 相差不超过 25%、框前 MA20 斜率同号的窗口，排除同合约同周期已画框。有对照的 {matched_n} 张归入 {e_n} 个近似事件。先在每张图取对照命中率，再在事件内、事件间分别等权平均，普通对照有 **{ref_all:.1%}** 符合。进一步限定首尾都顺势后，对照有 **{ref_ends:.1%}** 符合。这条时序可描述人工画框，但独立筛选力度有限。此处对照与公式一、二的一对一对照口径不同。

**顶/底分型另开一维。** 镜像后，在框内找完整三根，`lₖ<min(lₖ₋₁,lₖ₊₁)`；真实空头就是中间柱的高点严格高于左右。最早在右邻收盘确认。为了衡量确认后的推进，可以记录 `(cₜ−hₖ₊₁)/ATR14(a−1)`，它大于零才算进一步突破。若右邻就是末根，收盘无法超过当根最高价，此项只对之后仍留有 K 的结构有机会成立。「顶底连k」中 {piv['sample_hits']}/{piv['sample_n']} 张有严格枢轴，进一步突破仅 {strong['sample_hits']}/{strong['sample_n']} 张。STR-V2-0010/S-0548 出现等高平台，单点严格极值会漏。平台版可等待平顶两侧都低于平台后确认，暂列备选而不放宽既有统计口径。

## 公式四 · 价格穿线与实体令均线拐头

SMA 用原价算，所有不等式再乘方向 `d`。这两个问题对应不同的参照价。

1. **实体是否穿线。** 令 `P=mean(C[t−n+1]…C[t−1])`。开盘、收盘在当根动态 SMA 两侧，等价于 `d(Oₜ−P)≤0<d(Cₜ−P)`。因为假设当根价格为 x 时，`x−SMAₙ(t;x)=(n−1)(x−P)/n`。此定义可由 OHLC 复算，无法恢复盘中穿线次数；影线触线与跳空换侧另记。
2. **当根实体是否使斜率翻向。** 单步斜率 `vₙ(t)=d(Cₜ−Cₜ₋ₙ)/n`。实测翻向为 `vₙ(t−1)≤0<vₙ(t)`。再要求 `d(Oₜ−Cₜ₋ₙ)≤0`：假如这根收在开盘价，换窗后的均线仍不会翻向。在该算术反事实下，当根实体是本次翻向的必要部分。

|框末柱，按固定均线分别算|MA3|MA5|MA10|
|---|---:|---:|---:|
|「穿越均线」标签，实体发生动态穿线|{'|'.join(ma_stats(cross,'body_cross',p)[0] for p in (3,5,10))}|
|「let_ma_拐头」标签，观察到斜率翻向|{'|'.join(ma_stats(turn,'actual_turn',p)[0] for p in (3,5,10))}|
|同组，翻向依赖当根实体|{'|'.join(ma_stats(turn,'body_necessary',p)[0] for p in (3,5,10))}|

以 MA5 举例，固定看框末柱，动态实体穿线的配对样本 / 对照为 {ma_stats(cross,'body_cross',5)[1]}，实体使 MA5 拐头为 {ma_stats(turn,'body_necessary',5)[1]}。均线目标没有随标签逐张指定；MA5 是固定观察口径。不同均线的结果不可相加。若转而统计框内**任意柱**，或改用前根 MA 比较前后两收盘，得到的已是另一条规则，可在 evidence.json 按定义查阅。

STR-V2-0010/S-0539 是一个检验公式含义的例子。该多头样本末根使 MA10 和 MA20 都转为向上。把收盘价替换为开盘价后，MA10 仍会转，MA20 则不会。MA20 属于查看该例后补充的解释，不参与前三档比较选优。

## 策略如何使用、如何证伪

- **优先顺序。** 把单根和多根收复作为两种入场触发候选。第一轮给同一个已冻结策略、同一批候选时间做三组比较：原触发、只用形态、形态加框前均线。固定止损、离场和仓位。单独保留被新规则删掉的信号，量出漏失了多少顺向交易。
- **连 K 与均线拐头。** 连 K 描述一次回调的经过，均线反事实描述收盘时的响应。先增添观测列，观察在已满足基础形态后还增加了多少识别能力。形态由多长的框计算、以哪条均线为目标、多个框重叠取哪次，都须在盲测前固定。未来滚动扫描只能在已收盘柱上触发，连续重叠命中合并一次。
- **失败标准。** 先按品种、周期和事件留出新样本，盲看同背景、同波动、同实体大小的候选和对照。若优势在这些条件匹配后消失，就把该公式保留为描述指标。只有冻结识别器后才启动盈亏检验，按周期核对同一账户的净收益、回撤、交易次数、真实成本与两 tick 压力。如果只改善画框识别，仍不足以接入账本。

## 证据与复现

主配对为同一冻结图中时间最近的更早窗口，框长相同，末根实体同向，除以框前 ATR14 后大小相近（容差为样本值的 25% 与 0.1 ATR 两者较大者）。跨周期排除同标的已画框。每个样本最多一个对照；可用 {sum(r['matched_control'] is not None for r in rows)}/{len(rows)} 个。未标注窗口的审美及盈亏未知。各组数量较小，同一对照可能复用，样本也经人为挑选。本研究未打开收益检验段。

- [主测量及规则](analyze.py) · [按样本、标签、周期、方向的结果](evidence.json)
- [连 K 与 SMA 反事实测量](sequence.py) · [来源修订、全部新标签样本与对照](sequence.json)
- [报告生成](make_report.py) · [冻结行情插图生成](draw_examples.py)
- [旧版单根与多根诊断 F-36 / F-37](../FINDINGS.md) · [Run 96 既有 E1/E2](../../e08_backtest/runs/2026-11-15_96_k_tag_routes_claude/report.md)

在项目根目录依次用 `.venv/bin/python -B` 运行本目录的 `analyze.py`、`sequence.py`、`make_report.py`。插图使用含 Pillow 的 Python 和本机黑体；未找到微软雅黑。研究规划使用 gpt-6.2-astra / ultra，主测量执行使用 gpt-6.1-terra / high，补充测量及交付核对由主会话完成。
"""
(HERE / "report.md").write_text(report)
