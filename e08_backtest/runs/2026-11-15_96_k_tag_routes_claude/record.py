"""Run 96: record the result in knowledge/FINDINGS.md (F-37), NOW.md and a session log. Numbers from the JSONs."""
import json
from pathlib import Path

H = Path(__file__).resolve().parent
ROOT = H.parents[2]
J = lambda n: json.loads((H / n).read_text())
OV, EN, EX, PR = J("overlaps.json"), J("route_entry.json"), J("route_exit.json"), J("pairs.json")
P = lambda x: f"{100 * x:.0f}%"
RUN = "e08_backtest/runs/2026-11-15_96_k_tag_routes_claude"
EC, XC = EN["classes"], EX["classes"]
xn = list(XC)


def rl(res):
    cv = res["left_one_underlying_out"]
    last = res["path"][-1]
    conds = " 且 ".join(f"{p['cond'][0]} {p['cond'][1]} {p['cond'][2]:g}" for p in res["path"])
    return f"`{conds}`：{P(last['sample'])} vs {P(last['ctrl'])}（留出品种 {P(cv['sample'])} vs {P(cv['ctrl'])}，{res['n']} 样本 / {res['events']} 事件）"


g, x = OV["good_k"], OV["good_vs_danger"]
k = g["same_chart_kinds"]
xa = XC[xn[0]]
t = xa["table"]
fx = xa["fixed"]
body = (
    f"- **F-37 入场 K / 危险 K 按标签两条线归纳（Run 96，Claude 2026-11-15，识别检查不是回测，未经第二人复验）**：报告 `{RUN}/report.md`。"
    "口径：镜像成多；对照 = 同图同框长、最后一根同方向且实体/ATR ±25% 的窗口；按事件平均；机器逐条挑条件（最多 3 条）+ 留出一个品种检查。\n"
    f"  - **框的重叠**：好K {g['samples']} 样本 = {g['events']} 事件；同图重叠 {g['same_chart_pairs']} 对，其中小框落在大框最后一根 {k.get('nested: small box ends on the last bar of the big box', 0)} 对（多根框 = 回踩 + 触发那一根）。"
    f"好K × 危险K 重叠 {x['pairs']} 对，{x['bars_point_opposite']} 对同方向：危险K 框是一整段，好K 多在前 1/3（{PR['pos_first_third']}/{PR['pairs']}）或中段（{PR['pos_middle']}）入场，框尾是离场；「反方向的好K = 危险K」只有 {x['bars_point_same_way']} 对。\n"
    f"  - **入场单根 E1**：{rl(EC['K1 全部'])}。回踩后的单根 E1b：{rl(EC['K1 · 无结构标签（回踩后）'])}。顺势K 单根样本少，留出品种后不稳。\n"
    f"  - **入场多根 E2**：{rl(EC['K≥2 全部'])}——回踩刚结束的第一、二根顺势 K + MA20 顺势。分型类 E2a：{rl(EC['K≥3 · 顶/底分型'])}，留出后掉得多，先当参数。\n"
    f"  - **离场（危险K）**：框 = 一串顺持仓方向的 K + 第一根逆向 K。逆向 K 之前连续顺势 {t['run']['sample_med']:.0f} 根（对照 {t['run']['ctrl_med']:.2f}），这一段涨幅 {t['leg_gain']['sample_med']:.2f} ATR（{t['leg_gain']['ctrl_med']:.2f}），"
    f"前一根离 MA5 {t['ext5']['sample_med']:.2f} ATR（{t['ext5']['ctrl_med']:.2f}），MA5 在加速（{t['acc5']['sample_med']:.2f} vs {t['acc5']['ctrl_med']:.2f}）、MA5−MA10 在张开（{t['dgap510']['sample_med']:.2f} vs {t['dgap510']['ctrl_med']:.2f}）；"
    f"逆向 K 只吐回 {t['giveback']['sample_med']:.2f}（{t['giveback']['ctrl_med']:.2f}），收破 MA5 的只有 {P(fx['counter bar closes below MA5']['sample'])}（对照 {P(fx['counter bar closes below MA5']['ctrl'])}）——他在加速段第一根反向 K 就走，不等破均线。"
    f"X1：{rl(xa)}。X2（K>3）：{rl(XC[xn[2]])}。X2t（只和趋势里的逆向 K 比）：{rl(XC[xn[3]])}。\n"
    f"  - ZPJ 备注核对：「逆向 K 是反方向好K 形状」{P(fx['note 1: counter bar has the opposite good-K shape']['sample'])} vs {P(fx['note 1: counter bar has the opposite good-K shape']['ctrl'])}，不是共性；"
    f"「一根逆势大 K 后 3~4 根才走回去」只认出 {len(EX['note2_big_counter_then_slow_giveback'])} 个（{'、'.join(EX['note2_big_counter_then_slow_giveback'])}），单列。\n"
    "  - 局限：对照只配大小没配趋势阶段；危险K 没有反例（要从机器命中里找）；事件数 12~42；没有盈亏。用到的样本 = STR-V2-0010 全部 142 个、STR-V2-0013 全部 52 个（各自 `records` 里列全称）。"
    "Run 95 的 `underlying()` 把 SSE.000852 归成空串（不影响 000852 内部去重），本 run 已修。\n")

f = ROOT / "knowledge" / "FINDINGS.md"
s = f.read_text()
anchor = "\n## antigravity 假说登记"
assert s.count(anchor) == 1
if "F-37 入场 K / 危险 K" not in s:
    f.write_text(s.replace(anchor, body + anchor if s[s.index(anchor) - 1] == "\n" else "\n" + body + anchor))

n = ROOT / "NOW.md"
s = n.read_text()
a2 = "- **好K 样本解剖（Run 95"
assert s.count(a2) == 1
if "Run 96" not in s:
    line = (f"- **入场 K / 危险 K 两条线按标签归纳（Run 96，Claude 2026-11-15，识别检查不是回测，F-37）**：[`report.md`]({RUN}/report.md)。"
            f"好K {g['samples']} 样本 = {g['events']} 事件，多根框多数 = 回踩 + 触发那一根；危险K 框 = 一整段（连续顺势 K + 第一根逆向 K），好K 多在这段前 1/3 入场。"
            f"公式草案（样本 vs 同大小对照，括号 = 留出品种）：单根 E1 {rl(EC['K1 全部'])}；多根 E2 {rl(EC['K≥2 全部'])}；危险K X2 {rl(XC[xn[2]])}。"
            "均线动态（MA5/10 斜率、加速、间距张开）已进特征。标签：好K 分型标签现在只留框内完整分型（另 6 个待 ZPJ 定）。"
            "**待 ZPJ 定**：这些草案要不要登记进 hypotheses.json；K 子项交给 antigravity 时单根 / 多根 / 离场三个识别器分开。\n")
    n.write_text(s.replace(a2, line + a2))

q = ROOT / "claude_session_logs" / "2026-11-15_k-tag-routes.md"
q.write_text(f"""# 2026-11-15 入场 K / 危险 K 按标签两条线归纳（Run 96）

## ZPJ 要求
- 标签打好了，按标签分类研究、归纳，看能不能总结出量化几何公式；入场 K 和危险 K（离场 K）分两条线；有些框是重叠的，要考虑进去。
- 中途补充：K 线研究要搭配均线 MA 的动态关系一起。→ 加了 MA5/MA10 斜率、MA5 加速、MA5−MA10 和 MA10−MA20 间距及其变化。
- 分型标签：「去 10 个 / 去 16 个」他只回了 ok → 只去掉两个选项都包含的 10 个（分型顶在框前面）；另 6 个（分型顶在框里、左边那根在框外：S-0046、S-0122、S-0136、S-0346、S-0351、S-0390）还留着，待他定。记录 `fractal_tags_v2_log_top_before_box.json`（Run 95 文件夹）。

## 做了什么（`{RUN}/`，RUN_REGISTRY 96）
- `lib.py`（读样本和标签、镜像、对照窗口、事件去重、均线动态）、`records.py`、`induce.py`（逐条挑条件 + 留出一个品种）、`overlaps.py`、`route_entry.py`、`route_exit.py`、`pairs.py`、`make_report.py` → `report.md`、`record.py`。
- 不是回测，没有盈亏；样本只读。

## 结果（数字都在 JSON / report.md）
{body}
## 我看到的要点
- 危险K 的框不是「一根危险的 K」，是「最后一段冲刺 + 第一根反向 K」；和好K 的重叠正好说明两者是同一段的两头。
- 他的离场比「破 MA5」早：多数逆向 K 还没收破 MA5。
- 入场多根的核心是「回踩刚结束」（连续顺势 K ≤2 根），不是框里 K 的形状。

## 下一步（待 ZPJ 定）
- 公式草案 E1 / E1b / E2 / X1 / X2 要不要登记进 `strategy-research-v2/MR-模型复盘/hypotheses.json`。
- 那 6 个分型标签去不去。
- antigravity 做 K 子项时：单根入场 / 多根入场 / 离场三个识别器分开；Claude 先核对识别器能认出样本、每千根触发几次，再出看图页。
- 危险K 没有反例：以后从机器命中里找「满足条件但行情继续」的图给 ZPJ 看（看图环节，不是回测）。

## 改动文件
- 新：`{RUN}/*`、本文件。
- 改：`e08_backtest/runs/RUN_REGISTRY.md`（加 96 行）、`knowledge/FINDINGS.md`（F-37）、`NOW.md`；Run 95 文件夹里的 `fractal_tags_v2.py`（加 `--ids`）。
- 样本：好K 10 个去掉分型标签（各多一个修订）。
""")
print("recorded")
