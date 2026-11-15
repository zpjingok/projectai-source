"""Run 95 part 5 (Claude, 2026-11-15): write kgroup_report.md and record the K-count-group geometry in
param_space.md, knowledge/FINDINGS.md, the session log and NOW.md. Every number comes from kgroup_geometry.json."""
import json
from pathlib import Path

H = Path(__file__).resolve().parent
ROOT = H.parents[2]
D = json.loads((H / "kgroup_geometry.json").read_text())
G = D["groups"]
P = lambda x: f"{100 * x:.0f}%"
RUN = "e08_backtest/runs/2026-11-12_95_goodk_sample_anatomy_claude"


def row(g, q):
    v = G[g]["rows"][q]
    z = (v["u"] or {}).get("z_event")
    return v, ("—" if z is None else f"{z:+.1f}")


def cmb(g, q):
    return f"{P(G[g]['combo_sample'][q])} vs {P(G[g]['combo_ctrl'][q])}"


def kd(g, k):
    return f"{P(G[g]['kind_sample'][k])} vs {P(G[g]['kind_ctrl'][k])}"


K_SPIKE, K_NOW, K_BOX, K_TREND, K_OTHER = ("spike: last bar is its own pullback low",
                                           "fractal: last bar completes a bottom fractal", "fractal earlier in box",
                                           "with-trend: no pullback low in last 4 bars", "other")
KN = {K_SPIKE: "最后一根自己就是回踩极点（长影线一根完成）", K_NOW: "最后一根完成顶/底分型", K_BOX: "分型在框内更早完成",
      K_TREND: "顺势：最近 4 根没有回踩极点、框内无分型", K_OTHER: "其他"}
GROUPS = ["K1", "K2", "K3", "K>3", "K>=2"]
FEATS = [("t_R1", "最后一根开盘端影线 / 振幅"), ("t_R4", "最后一根收盘端影线 / 振幅"), ("t_body", "最后一根实体 / ATR"),
         ("t_share", "最后一根振幅 / 框振幅（多根）"), ("dom", "最后一根实体 / 框内前面最大实体（多根）"),
         ("break_box", "收盘越过框内前面所有 K 的顺势极点（多根）"), ("b_body", "整框净移动 / ATR（多根）"),
         ("rebound", "收盘离 10 根内逆向极点 / ATR"), ("close_above_ma", "收在 MA5/10/20 顺势外侧的条数（0~3）"),
         ("fan", "MA5/10/20 顺势排列（扇形）")]

# ---------- 1. report ----------
L = ["# 好K 按 K 根数标签分组的几何（Run 95 第 5 部分，Claude 2026-11-15；描述，不是回测）", "",
     f"- 研究台标签硬盘上是 **{D['tags_on_disk']}/142**（`research_meta.groups` 全空），所以标签自己算：K1/K2/K3/K>3 = 框里的 K 根数（和研究台按钮同一算法）；顶分型/底分型/顺势 = 下面的机械定义。",
     f"- 用到 {D['n']} 个样本（剔除：{', '.join(f'{k} {v}' for k, v in D['skipped'].items())}）。对照：同图 ±600 根、同方向、最后一根实体/ATR 差 ±25% 的 K（多根时取同样长度的框）；"
     f"图太短不够 20 根对照的，改用同品种同周期连续合约、截到该图最后一根（{D['ctrl_source'].get('continuous', 0)} 个样本这样取，其余 {D['ctrl_source'].get('chart', 0)} 个用本图）。",
     "- 全部镜像成多头读：空单的「上影」= 这里的「下影」= 开盘端影线；空单的顶分型 = 这里的底分型。",
     "- 分型 = 缠论包含处理后 3 根：中间那根低点（镜像后）比两边都低。z 按事件算（同品种同方向时间重叠 = 一个事件）；样本内、没扣多重比较。", "",
     "> **ZPJ 11-15 纠正：顶/底分型一般 3 根以上，标签说的是他画的这组 K 自己，K1 / K2 不该有。本文件里单根的「完成分型」= 这根 K 和框前面的 K 一起凑成分型（上下文），不是 ZPJ 的标签含义；多根的「框内更早完成」也包含分型顶在框外的情况。**", "",
     "## 1. 各组多少个", "", "| 组 | 样本 | 事件 | 其中多单 |", "|---|---:|---:|---:|"]
L += [f"| {g} | {G[g]['n']} | {G[g]['events']} | {G[g]['long']} |" for g in GROUPS]
L += ["", "K2 只有 3 个，下面只列不下结论。", "", "## 2. 结构位置（顶/底分型还是顺势）：样本 vs 同大小", "",
      "| 类型 | " + " | ".join(GROUPS) + " |", "|---|" + "---:|" * len(GROUPS)]
L += [f"| {KN[k]} | " + " | ".join(kd(g, k) for g in GROUPS) + " |" for k in KN]
L += ["", "## 3. 组合条件：样本满足比例 vs 同大小 K 满足比例", "", "| 条件 | " + " | ".join(GROUPS) + " |",
      "|---|" + "---:|" * len(GROUPS)]
CN = {"shape": "单根好K 形状（开盘端影线 0.1~0.5、收盘端 0~0.10 且不为 0）",
      "shape+fan": "形状 + 扇形", "shape+fan+close beyond MA5/10/20": "形状 + 扇形 + 收在三线外侧",
      "fan+close beyond MA5/10/20": "扇形 + 收在三线外侧", "fractal in box": "框内有分型",
      "fractal+fan+close beyond MA5/10/20": "分型 + 扇形 + 收在三线外侧",
      "fractal+fan+close beyond+last close-side wick<=0.15": "分型 + 扇形 + 三线外侧 + 最后一根收盘端影线 ≤0.15"}
L += [f"| {CN[q]} | " + " | ".join(cmb(g, q) for g in GROUPS) + " |" for q in CN]
L += ["", "## 4. 单个量：样本中位 / 同大小中位（z）", "", "| 量 | K1 | K3 | K>3 | K≥2 |", "|---|---|---|---|---|"]
for q, name in FEATS:
    cells = []
    for g in ("K1", "K3", "K>3", "K>=2"):
        if q not in G[g]["rows"]:
            cells.append("—")
            continue
        v, z = row(g, q)
        a, b = (v["sample_mean"], v["ctrl_mean"]) if q in ("break_box", "fan", "close_above_ma") else (v["sample_med"], v["ctrl_med"])
        cells.append(f"{a:.2f} / {b:.2f} ({z})")
    L.append(f"| {name} | " + " | ".join(cells) + " |")
L += ["", "（break_box、fan、收在三线外侧这几行用平均数 = 比例。实体/ATR 的 z 偏大是因为对照只取 ±25% 内，不当证据。）", "",
      "## 5. 读法", "",
      f"- **单根（K1）靠 K 线自己的两段影线**：开盘端影线中位 {G['K1']['rows']['t_R1']['sample_med']:.2f}（同大小 {G['K1']['rows']['t_R1']['ctrl_med']:.2f}），收盘端 {G['K1']['rows']['t_R4']['sample_med']:.2f}（{G['K1']['rows']['t_R4']['ctrl_med']:.2f}）。"
      f"它在不在分型上**不区分**：完成分型 {kd('K1', K_NOW)}，顺势 {kd('K1', K_TREND)}。加均线扇形后 {cmb('K1', 'shape+fan')}；再加「收在三线外侧」不再多筛（{cmb('K1', 'shape+fan+close beyond MA5/10/20')}）。",
      f"- **多根（K≥2）最后一根不是单根好K 的形状**（形状 {cmb('K>=2', 'shape')}）：它是一根大实体、收盘端影线小（{G['K>=2']['rows']['t_R4']['sample_med']:.2f} vs {G['K>=2']['rows']['t_R4']['ctrl_med']:.2f}）、占框振幅大（{G['K>3']['rows']['t_share']['sample_med']:.2f} vs {G['K>3']['rows']['t_share']['ctrl_med']:.2f}，K>3）的顺势 K。",
      f"- **分型看位置，不看有没有**：框里有分型 {cmb('K>=2', 'fractal in box')}（4 根以上的框本来就常有）。K>3 是**最后一根完成分型** {kd('K>3', K_NOW)}；K3 是**分型在框里更早完成、后面接顺势 K** {kd('K3', K_BOX)}。",
      f"- **多根主要靠均线位置**：扇形 + 收在三线外侧 {cmb('K>=2', 'fan+close beyond MA5/10/20')}；K3 的 {G['K3']['n']} 个全部收在三线外侧。加上分型 {cmb('K>=2', 'fractal+fan+close beyond MA5/10/20')}，只有约 2 倍；单根的形状 + 扇形是约 6 倍。多根光靠 K 几何分不干净，和 Run 95 第一轮「区分在均线背景」一致。",
      f"- **「最后一根是框内最大实体、收盘突破框内极点」换成同大小对照后几乎不区分**：突破 K3 {P(G['K3']['rows']['break_box']['sample_mean'])} vs {P(G['K3']['rows']['break_box']['ctrl_mean'])}、K>3 {P(G['K>3']['rows']['break_box']['sample_mean'])} vs {P(G['K>3']['rows']['break_box']['ctrl_mean'])}；最大实体倍数 K>3 {G['K>3']['rows']['dom']['sample_med']:.2f} vs {G['K>3']['rows']['dom']['ctrl_med']:.2f}（z {row('K>3', 'dom')[1]}）。（第一轮 B4 的 60% vs 34% 用的是同强度对照，口径不同。）",
      "- 这些只说明机器能认出 ZPJ 挑的 K，不说明胜率；阈值来自样本内，回测时当参数扫。", "",
      "数据 `kgroup_geometry.json`，脚本 `kgroup_geometry.py`（每个样本的类型和特征在 `samples` 里）。"]
(H / "kgroup_report.md").write_text("\n".join(L) + "\n")

# ---------- 2. param_space ----------
p = H / "param_space.md"
s = p.read_text()
if "A6 结构位置" not in s:
    def after(text, prefix, add):
        i = text.index(prefix)
        j = text.index("\n", i) + 1
        return text[:j] + add + text[j:]
    s = after(s, "| A5 是最近 N 根的极点", (
        f"| A6 结构位置（顶/底分型 or 顺势；ZPJ 标签 11-14） | 单根是否完成顶/底分型（缠论包含处理后 3 根） | 单根不区分：完成分型 {kd('K1', K_NOW)}，顺势 {kd('K1', K_TREND)}（kgroup_report.md） | 默认不设；开关试「要求完成分型 / 要求顺势」 |\n"))
    s = after(s, "| B5 最后一根收盘端影线 R4", (
        f"| B6 分型位置（11-15） | 最后一根完成分型 / 分型在框内更早完成 / 不要求 | K>3 最后一根完成 {kd('K>3', K_NOW)}；K3 框内更早 {kd('K3', K_BOX)}；只要求框内有分型 {cmb('K>=2', 'fractal in box')} 不区分 | 三档；按框长分开试 |\n"
        f"| B7 最后一根振幅 / 框振幅（11-15） | | K>3 {G['K>3']['rows']['t_share']['sample_med']:.2f}（同大小 {G['K>3']['rows']['t_share']['ctrl_med']:.2f}） | 0.5 / 0.6 / 0.7 |\n"))
    s = s.replace("| 60%（同强度 34%） |", f"| 60%（同强度 34%）；11-15 换同大小对照 K3 {P(G['K3']['rows']['break_box']['sample_mean'])} vs {P(G['K3']['rows']['break_box']['ctrl_mean'])}、K>3 {P(G['K>3']['rows']['break_box']['sample_mean'])} vs {P(G['K>3']['rows']['break_box']['ctrl_mean'])}，几乎不区分 |", 1)
    s = after(s, "| C5 回调幅度", (
        f"| C6 MA5/10/20 顺势扇形（11-15；C3 的三线版） | 触发 K 收盘时 5>10>20（空镜像） | K1 {P(G['K1']['rows']['fan']['sample_mean'])} vs {P(G['K1']['rows']['fan']['ctrl_mean'])}；K≥2 {P(G['K>=2']['rows']['fan']['sample_mean'])} vs {P(G['K>=2']['rows']['fan']['ctrl_mean'])} | 开 / 关 |\n"
        f"| C7 收在 MA5/10/20 顺势外侧的条数（11-15） | 0~3 | K≥2 平均 {G['K>=2']['rows']['close_above_ma']['sample_mean']:.2f}（同大小 {G['K>=2']['rows']['close_above_ma']['ctrl_mean']:.2f}）；扇形 + 三线外侧 {cmb('K>=2', 'fan+close beyond MA5/10/20')} | ≥2 / =3 / 不要求 |\n"))
    p.write_text(s)

# ---------- 3. FINDINGS ----------
f = ROOT / "knowledge" / "FINDINGS.md"
s = f.read_text()
anchor = "作参数 N 进 param_space A5。"
assert s.count(anchor) == 1
if "按 K 根数标签分组" not in s:
    s = s.replace(anchor, anchor + (
        f"\n  - **按 K 根数标签分组（11-15，`{RUN}/kgroup_report.md`，{D['n']} 样本）**：单根靠 K 内两段影线，在不在顶/底分型上不区分"
        f"（完成分型 {kd('K1', K_NOW)}）；形状 + MA5/10/20 顺势扇形 {cmb('K1', 'shape+fan')}。多根最后一根不是单根好K 形状（{cmb('K>=2', 'shape')}），"
        f"分型看位置（K>3 最后一根完成 {kd('K>3', K_NOW)}；K3 框内更早完成 {kd('K3', K_BOX)}），主要靠均线位置：扇形 + 收在三线外侧 {cmb('K>=2', 'fan+close beyond MA5/10/20')}，"
        f"加分型 {cmb('K>=2', 'fractal+fan+close beyond MA5/10/20')}（约 2 倍，单根约 6 倍）。「最大实体 + 突破框内极点」换同大小对照后不区分（K>3 {P(G['K>3']['rows']['break_box']['sample_mean'])} vs {P(G['K>3']['rows']['break_box']['ctrl_mean'])}）。研究台标签硬盘上 0/142，按机械定义算。"))
    f.write_text(s)

# ---------- 4. session log ----------
q = ROOT / "claude_session_logs" / "2026-11-12_goodk-sample-anatomy.md"
s = q.read_text()
if "## 11-15 按 K 根数标签分组" not in s:
    s = s.replace("## 下一步（待 ZPJ 定）", (
        "## 11-15 按 K 根数标签分组的几何（ZPJ：按我们的标签再研究，找量化几何规律）\n"
        f"- 标签硬盘上还是 {D['tags_on_disk']}/142（研究台在跑、candle-bars 接口正常，但没有任何保存）。S-0354 r3（11-14 22:10Z）只是重存，内容和 r2 一样。→ 标签自己算：K 根数 = 框里根数；分型 = 缠论包含 + 3 根。\n"
        f"- `kgroup_geometry.py` → `kgroup_geometry.json`、`record_kgroup.py` → `kgroup_report.md`。{D['n']} 个样本（剔 {sum(D['skipped'].values())}：{D['skipped']}）；图太短的 {D['ctrl_source'].get('continuous', 0)} 个用同品种连续合约取对照（截到图最后一根）。\n"
        f"- 单根（{G['K1']['n']}）：形状 {cmb('K1', 'shape')}；完成分型 {kd('K1', K_NOW)}、顺势 {kd('K1', K_TREND)} → 分型不区分；形状 + 扇形 {cmb('K1', 'shape+fan')}。\n"
        f"- 多根（K3 {G['K3']['n']}、K>3 {G['K>3']['n']}、K2 {G['K2']['n']} 不下结论）：最后一根形状 {cmb('K>=2', 'shape')}（不像单根好K）；K>3 最后一根完成分型 {kd('K>3', K_NOW)}；K3 分型在框内更早 {kd('K3', K_BOX)}；"
        f"扇形 + 三线外侧 {cmb('K>=2', 'fan+close beyond MA5/10/20')}；加分型 {cmb('K>=2', 'fractal+fan+close beyond MA5/10/20')}。突破框内极点 K>3 {P(G['K>3']['rows']['break_box']['sample_mean'])} vs {P(G['K>3']['rows']['break_box']['ctrl_mean'])}（不区分）。\n"
        "- 核对 antigravity 11-15 建议里的数：R4 z −13.4、R1 z +9.9、碰 MA5 87% / MA10 68% 都能在 Run 95 JSON 里找到；但 87%/68% 没有对照，不能当条件；「近 3~5 根极值」单独区分弱；「最后一根最大实体 + 突破框内极值」同大小对照下不区分。\n"
        "- 记进 param_space：A6（单根分型开关）、B6（分型位置）、B7（最后一根占框振幅）、C6（三线扇形）、C7（收在三线外侧条数）；B4 补同大小对照数。\n"
        "- 我对顺序的意见（给 ZPJ）：同意先做 K 子项 → 看图对眼光 → 一次分层回测；但单根 / 多根做两个识别器，开工前定好收口规则（最多 2~3 轮看图），回测里入场 / 加仓 / 快撤三种用法分层报。识别器由 antigravity 写，Claude 先核对它能认出 142 个样本、每千根触发几次，再出看图页。\n\n"
        "## 下一步（待 ZPJ 定）"))
    q.write_text(s)

# ---------- 5. NOW.md ----------
n = ROOT / "NOW.md"
s = n.read_text()
old_h21 = "H-21（S-0354 MA5 压制续跌）"
if old_h21 in s:
    s = s.replace(old_h21, "H-21（MA5 压制续跌；来源改记为 `STR-V2-0015/S-0400` 三根框，`STR-V2-0010/S-0354` 已改成单根）", 1)
tail = f"报告 [`report.md`]({RUN}/report.md)。"
assert s.count(tail) == 1
if "kgroup_report.md" not in s:
    s = s.replace(tail, tail + (
        f" **11-15 按 K 根数分组**（[`kgroup_report.md`]({RUN}/kgroup_report.md)；研究台标签硬盘上 0/142，按机械定义算）：单根靠 K 内两段影线、分型不区分，形状 + 扇形 {cmb('K1', 'shape+fan')}；"
        f"多根靠分型位置 + MA5/10/20 扇形 + 收在三线外侧（{cmb('K>=2', 'fractal+fan+close beyond MA5/10/20')}，只约 2 倍）。待 ZPJ 定：是否按 antigravity 建议先做 K 子项（单根 / 多根两个识别器）→ 看图 → 一次分层回测。"))
s = s.replace("> 最后更新：2026-11-14 · antigravity", "> 最后更新：2026-11-15 · Claude", 1)
n.write_text(s)
print("recorded")
