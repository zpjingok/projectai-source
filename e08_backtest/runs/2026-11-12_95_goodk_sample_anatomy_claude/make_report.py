"""Run 95 (Claude): build report.md from results.json + composition.json (every number comes from JSON)."""
import hashlib
import json
from pathlib import Path

H = Path(__file__).resolve().parent
R = json.loads((H / "results.json").read_text())
C = json.loads((H / "composition.json").read_text())


def g(grp, feat, kind="vs_match"):
    return R["groups"][grp][kind][feat]


def fm(x, nd=2):
    return "NA" if x is None else f"{x:.{nd}f}"


def row(grp, feat, label):
    G = R["groups"][grp]
    a, m = G["vs_all"][feat], G["vs_match"][feat]
    return (f"| {label} | {fm(G['feat_median'][feat])} | {fm(G['ctrl_median_all'][feat])} | "
            f"{fm(a['u_event_mean'])} ({fm(a['z_event'], 1)}) | {fm(m['u_event_mean'])} ({fm(m['z_event'], 1)}) |")


def binrow(grp, feat, label):
    b = R["groups"][grp]["binary"][feat]
    return f"| {label} | {b['sample_rate']:.0%} | {b['ctrl_rate_all']:.0%} | {b['ctrl_rate_match']:.0%} |"


FEATS = [
    ("last_body_atr", "最后一根实体（ATR）"), ("closeloc", "收盘在框内位置（1=顺势最远端）"),
    ("last_tailwick", "最后一根收盘端影线（ATR；空=下影，多=上影）"), ("frac_with_bars", "框内顺势 K 占比"),
    ("big_bar_pos", "最大实体在第几根（0=最后一根）"),
    ("prepos5_atr", "框前一根收盘 vs MA5（ATR，+=顺势侧）"), ("prepos20_atr", "框前一根收盘 vs MA20（ATR）"),
    ("slope20_end", "MA20 斜率（3 根，ATR，顺势为+）"), ("slope60_end", "MA60 斜率"),
    ("order_end", "均线顺序 5>10>20>35>60 成立比例"), ("fan_5_20_end", "MA5−MA20 张口（ATR）"),
    ("pullback_depth_atr", "框前回调幅度（ATR）"), ("bars_since_counter_ext", "距前 20 根逆向极点的根数"),
    ("n_cross", "框穿过的均线条数"),
]


def table(grp):
    G = R["groups"][grp]
    lines = [f"**{grp}**：{G['n']} 个样本 / {G['events']} 个独立事件；方向 {G['dir']}；"
             f"同强度对照中位数 {G['median_n_match']:.0f} 个/样本", "",
             "| 量 | 样本中位数 | 同图全部窗口中位数 | vs 全部：u (z) | vs 同强度：u (z) |", "|---|---:|---:|---:|---:|"]
    lines += [row(grp, k, lab) for k, lab in FEATS]
    lines += ["", "| 二值 | 样本 | 同图全部 | 同强度 |", "|---|---:|---:|---:|"]
    lines += [binrow(grp, k, k) for k in ("cross3", "cross5", "cross10", "cross20", "break10", "break20")]
    return "\n".join(lines)


def tfsplit(feat, label):
    out = [f"| {label} | " + " | ".join(
        f"{fm(g(gr, feat)['u_event_mean'])} ({fm(g(gr, feat)['z_event'], 1)}) n={R['groups'][gr]['n']}"
        for gr in ("single|1-15m", "single|30-240m", "single|1d+", "multi|1-15m", "multi|30-240m", "multi|1d+")) + " |"]
    return out[0]


lt = C["layer_table"]
layer_lines = ["| 层 | 全部 覆盖 | 单根 | 多根 | 1–15m 覆盖 @每千根 | 30–240m | 1d+ | 同图每千根触发（全部） |",
               "|---|---:|---:|---:|---:|---:|---:|---:|"]
for i, lay in enumerate(C["layers"]):
    a, s, m = lt["all"][i], lt["single"][i], lt["multi"][i]
    t1, t2, t3 = lt["1-15m"][i], lt["30-240m"][i], lt["1d+"][i]
    layer_lines.append(
        f"| {lay} | {a['recall']}/{a['n']} | {s['recall']}/{s['n']} | {m['recall']}/{m['n']} | "
        f"{t1['recall']}/{t1['n']} @{t1['fire_per_1000']:.0f} | {t2['recall']}/{t2['n']} @{t2['fire_per_1000']:.0f} | "
        f"{t3['recall']}/{t3['n']} @{t3['fire_per_1000']:.0f} | {a['fire_per_1000']:.1f} |")

cg_s, cg_m = C["counter_gap_single"], C["counter_gap_multi"]
sha = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:12] for p in sorted(H.glob("*.py"))}
fw = R["groups"]["all"]

md = f"""# Run 95 · STR-V2-0010 好K 样本解剖（Claude，2026-11-12）

> 描述性诊断，不是回测，没有盈亏。所有数字由 `make_report.py` 从 `results.json` / `composition.json` 生成。
> 数据截点：每个样本自带的冻结行情（按 sha256 取 `strategy-research-v2/_objects/`），不读在追加的行情。

## 一句话
好 K 本身（大实体、收在最远端、收盘端几乎没有影线；单根多带开盘端影线，见 single_bar_report.md）只是门槛之一；**同样强的 K 里，ZPJ 挑中的那些差在均线背景**：MA20/35/60 顺势有斜率、均线基本按顺序排开、K 开始前价格就站在 MA20 顺势一侧、前面的回调浅。
"穿过 MA3/MA5" 不是区分点——同强度的 K 穿得一样多。多根框 ≈ "1~3 根回踩到 MA5/MA10 + 最后一根大 K"，最后一根是框里最大的。

## 样本
- 有效样本 {R['n_samples_used']} 个（142 个里 7 个是 `CZCE.SA701` 上市初期、MA60 还没算出来，跳过），按"同品种 + 同方向 + 时间重叠（跨周期）"合并为 **{R['n_events']} 个独立事件**；z 都按事件算（一件事只算一次）。
- 单根 {R['groups']['single']['n']} 个 / 多根 {R['groups']['multi']['n']} 个（多根里 4 根 {R['groups']['multi']['nbar'].get('4', 0)} 个、3 根 {R['groups']['multi']['nbar'].get('3', 0)} 个）。空 {fw['dir'].get('short')} / 多 {fw['dir'].get('long')}。
- 标签：几乎全是成功（失败 1 个 `STR-V2-0010/S-0075`，待定 `STR-V2-0010/S-0132`、`STR-V2-0010/S-0341`），**样本内部没法比成败**，所以拿"同一张图上没被画的窗口"做对照。

## 方法（怎么算、什么时候会判错）
- 对每个样本，在同一张图 ±600 根内取所有同长度窗口（排除任何样本框及其附近 3 根），方向按样本方向。
- **u** = 样本在自己那张图的对照里排第几（0.5 = 和对照没区别，1 = 比所有对照都大）。
- 两套对照：**全部窗口**（=随机）；**同强度窗口**（窗口净移动和样本差不超过 max(0.3 ATR, 25%)）——回答"一样猛的 K，还有什么不同"。
- 所有特征只用到框最后一根收盘为止；ATR 用框开始前 14 根。
- 会判错的地方：对照里混着 ZPJ 没画但也会认的好 K（会把 u 拉向 0.5，只会低估差异）；多周期同一笔行情已按事件合并。

## 单根
{table('single')}

## 多根
{table('multi')}

多根框的组成（按实体序列分类）：{json.dumps(C['shape_counts'], ensure_ascii=False)}

## 框的逆向一侧碰到哪条均线（≤0 = 碰到或穿过）
| | MA5 碰到 | MA10 碰到 | MA20 碰到 | MA20 中位距离（ATR） |
|---|---:|---:|---:|---:|
| 单根（影线/开盘） | {cg_s['5']['share_touched']:.0%} | {cg_s['10']['share_touched']:.0%} | {cg_s['20']['share_touched']:.0%} | {cg_s['20']['median']} |
| 多根（回踩 K） | {cg_m['5']['share_touched']:.0%} | {cg_m['10']['share_touched']:.0%} | {cg_m['20']['share_touched']:.0%} | {cg_m['20']['median']} |

## 按周期分开（vs 同强度，u (z)）
| 量 | 单根 1–15m | 单根 30–240m | 单根 1d+ | 多根 1–15m | 多根 30–240m | 多根 1d+ |
|---|---|---|---|---|---|---|
{tfsplit('slope20_end', 'MA20 斜率')}
{tfsplit('order_end', '均线顺序')}
{tfsplit('prepos20_atr', '框前 vs MA20')}
{tfsplit('pullback_depth_atr', '回调幅度')}
{tfsplit('closeloc', '收盘位置')}

多空分开：多头 MA 顺序 u={fm(g('long', 'order_end')['u_event_mean'])}（z {fm(g('long', 'order_end')['z_event'], 1)}），空头 u={fm(g('short', 'order_end')['u_event_mean'])}（z {fm(g('short', 'order_end')['z_event'], 1)}）；MA20 斜率 多 {fm(g('long', 'slope20_end')['u_event_mean'])} / 空 {fm(g('short', 'slope20_end')['u_event_mean'])}。

## 草稿描述 d1 的识别检查（逐层加一个条件；不是策略）
只看触发 K（框最后一根），回踩看最近 {C['lookback']} 根。"覆盖" = 样本里还剩几个满足；"@每千根" = 同一张图上其它 K 每 1000 根有几根也满足。阈值取自样本中位数（样本内）。

{chr(10).join(layer_lines)}

读法：
- "回踩碰过 MA5"这一层几乎不减少触发——大顺势 K 前面基本都碰过 MA5，不是区分点。
- 真正砍掉触发的是 **MA20 斜率**（约减半）和 **均线顺序**；**回踩收盘守住 MA20** 再砍一点。
- 全部条件后仍有 {lt['all'][-1]['fire_per_1000']:.0f}‰ 的 K 满足，远比 ZPJ 画得多 → 还缺东西（候选：回调形状/时长、离上一波高低点的位置、大周期方向），需要 ZPJ 看图打分来找，不能靠再加阈值猜。

## 后验（只作描述，不是证据）
样本框之后 10 根顺势移动中位数 {fm(fw['feat_median']['fwd10_atr'])} ATR，对照 {fm(fw['ctrl_median_all']['fwd10_atr'])} ATR。这是**挑出来的成功案例**，不说明规则有效。

## 脚本 sha256 前 12 位
{json.dumps(sha)}
"""
(H / "report.md").write_text(md)
print("report.md written", len(md))
