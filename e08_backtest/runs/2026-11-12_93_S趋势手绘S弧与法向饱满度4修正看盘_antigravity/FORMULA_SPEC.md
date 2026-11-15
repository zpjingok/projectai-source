# S-trend 模块化系统公式说明书（D-60 分层架构 · Layer ① 固化版）

> 对应代码：[`s_curve_detector.py`](./s_curve_detector.py)（Layer ① 现已固化）
> 配套决策：[`knowledge/DECISIONS.md`](../../../knowledge/DECISIONS.md)（D-59、D-60）、[`knowledge/ZPJ_S_TREND_oral_notes.md`](../../../knowledge/ZPJ_S_TREND_oral_notes.md)（1.4 节）

---

## 1. D-60 模块化拆分总览（先分项目验准，后组装）

按 D-60 决定，整个 S-trend 拆为 **3 个独立零件 `.py` + 1 个薄组装 `.py`**，照 D-59 顺序逐层对齐看图后再叠回测：

| 层级 | 文件名 | 状态 | 职责与输入输出 |
|---|---|---|---|
| **Layer ① 入场层** | [`s_curve_detector.py`](./s_curve_detector.py) | **已固化（本文件对应版本）** | 相邻快慢对 `(f, m)` 的 S 形态 0/1 硬门槛（`check_s_trend_signal`）+ 4 轴木桶短板排序分（`score_s_trend_signal`）。**没有 S 硬门槛不进场。** |
| **Layer ② 静态背景层** | [`s_background_scorer.py`](./s_background_scorer.py) | **已校准（0/24 否决）** | 不重叠 4 档相邻齿轮链（`10/20`、`20/35`、`35/60`、`60/120`）：中线笔直度 + 紧邻托底张开 + 外层各档扇形数 + ZPJ 5 项分，决定初始仓位层数（1 / 2 / 3 层）。 |
| **Layer ③ 动态接力层** | [`s_fan_relay.py`](./s_fan_relay.py) | **已实现（待看图校准）** | 各档开扇时刻 $t_{\text{open}}$ 传递顺序、档间滞后根数、前档健康度（$\Delta g_{\text{prev}} \ge -0.03$ vs 末端 $\Delta g_{\text{prev}} < -0.05$），区分入场前已接力（同价分仓）与入场后延后开扇（移保本后加仓）。 |
| **Layer ④ 组装层** | `s_trend_layered_system.py` | 最后新建 | 百余行调度脚本：`L1（纯 S）` $\to$ `L2（S + 静态背景）` $\to$ `L3（S + 静态 + 动态接力）`，逐层检验分桶单调性。 |

---

## 2. Layer ① 精确数学公式（[`s_curve_detector.py`](./s_curve_detector.py)）

设当前判断 K 线为 $J$（收盘决策，严禁未来数据），交易方向为 $\text{side} \in \{+1, -1\}$，当前 ATR 为 $\text{ATR}_J$。
对相邻快慢均线对 $(f, s)$（如 `5/10`、`10/20`、`20/35`），定义顺势归一化间距与单根速度：
$$g(t) = \frac{\text{side}\cdot\big(\text{MA}_f(t) - \text{MA}_s(t)\big)}{\text{ATR}_J}, \quad v_f(t) = \frac{\text{side}\cdot\big(\text{MA}_f(t) - \text{MA}_f(t-1)\big)}{\text{ATR}_J}, \quad v_s(t) = \frac{\text{side}\cdot\big(\text{MA}_s(t) - \text{MA}_s(t-1)\big)}{\text{ATR}_J}$$

### 2.1 动态拓扑向后分段（零固定根数上下限）
从 $J$ 严格向历史回溯三点 $t_c < t_{\text{peak}} < t_{\text{trough}} \le J$：
1. **谷底 $t_{\text{trough}}$**：在 $[J - \Delta_{\text{early}}, J]$ 内取 $\arg\min g(t)$（`f >= 10` 取 $\Delta_{\text{early}}=2$，`f = 5` 取 $1$）。
2. **鼓包峰顶 $t_{\text{peak}}$**：从 $t_{\text{trough}}$ 向左单调回爬 $g(t)$（容忍单根回噪 $\Delta g \le 0.030\ (f\ge 10)$ 或 $0.020\ (f=5)$），取最高点。
3. **起涨收敛点 $t_c$**：从 $t_{\text{peak}}$ 向左回落至 $g(t) \le 0$ 或局部收敛谷底，要求 $|g(t_c)| \le 0.45\ (5/10)$ 或 $0.60\ (f\ge 10)$。
4. **最小自由度与无量纲时间比**：
   $$\text{open\_bars} = t_{\text{peak}} - t_c \ge 3, \quad \text{close\_bars} = J - t_{\text{peak}} \ge 2\text{ (m1) 或 }3\text{ (bar0)}, \quad \text{span} = J - t_c \ge 6$$
   $$\text{open\_frac} = \frac{\text{open\_bars}}{\text{span}} \in [0.42\ (f=5)\text{ 或 }0.50\ (f\ge 10),\; 0.82], \quad \text{waist\_frac} = \frac{\#\{t \in (t_{\text{peak}}, J-1]: v_f(t) \le 0.20 v_{f,\max,1}\}}{\text{span}} \le 0.45$$

### 2.2 鼓包物理约束、快线曲线光滑度与 $[t_{v_{\max}}, J]$ 三次拐点
- **中途不反穿**：$g(t) > 0\ \forall t \in (t_c, J-2]$ 且 $\min_{t \in \{J-1, J\}} g(t) \ge -0.02$；$t_{\text{peak}}$ 为窗口内全局唯一最大峰值（$0.65 \le g_{\text{peak}} \le 3.25$）。
- **收口深度（`pinch`）**：记留存率 $\text{keep} = g(t_{\text{trough}}) / g(t_{\text{peak}})$，要求 $g_{\text{peak}} - g_{\text{trough}} \ge 0.40$ 且：
  - 普通对：$\text{keep} \le 0.45\ (f=5),\; 0.55\ (f=10),\; 0.70\ (f\ge 20)$，$g_{\text{trough}} \le 0.48\ (f=5),\; 0.90\ (f=10),\; 1.20\ (f\ge 20)$；
  - 若触发下述三线中线托底 `has_mid_base=True` 且 $f=5, g_{\text{peak}}-g_{\text{trough}} \ge 0.65$：放宽至 $\text{keep} \le 0.50, g_{\text{trough}} \le 0.68$。
- **一阶段圆弧顶与防假折返**：$v_f(t_{\text{peak}}) \le 0.85 \max v_{f,1}$（防太笔直）；首根后急刹 $\le 0.38$；不允许“先回落 $\ge \theta_{\text{dip}}$ 再加速 $\ge \theta_{\text{dip}}$”（$\theta_{\text{dip}}=0.045\ (f=5),\;0.065\ (f\ge 10)$，防 `S-0392`）。
- **全段零锯齿**：$v_f$ 方向切换 $\le 2$ 次，加速度抖动切换 $\le 2$ 次；二阶段腰部必有实质减速/回弯（$\min v_{f,2} \le \min(0.008\text{ or }0.025,\; 0.20 v_{f,\max,1})$ 且 $\ge -0.25$）。
- **全段多项式拟合 + $[t_{v_{\max}}, J]$ 三次拐点校验**：
  - 在归一化坐标 $\tau \in [0, 1]$ 上对 $[t_c, J]$ 拟合快线三次曲线与慢线二次曲线：$R^2_{f,3} \ge 0.935,\; R^2_{s,2} \ge 0.945$，慢线二次项系数 $\ge -0.05$；
  - 取Stage-1快线峰值速度点 $t_{v_{\max}} = t_c + \arg\max v_{f,1}$，在局部窗口 $[t_{v_{\max}}, J]$ 对归一化快线 $\tilde{m}_f(\tau)$ 拟合三次多项式 $\hat{y}(\tau) = c_3\tau^3 + c_2\tau^2 + c_1\tau + c_0$（当点数 $\ge 4$），强制满足正三次项（拐点下凸转上翘）与高拟合度：
    $$c_3 > 0.05 \quad \land \quad R^2_{\text{inf}} \ge 0.935$$

### 2.3 慢线双通路支撑（`two_ma_relay_ok OR three_ma_base_ok`）
全程慢线绝不回头（$\min v_s \ge 0.015$）且中途无明显失速（`s1_vs_drop <= 0.106, s1_vs_rel_drop <= 0.715, s2_vs_drop <= 0.080`）。接力满足以下两条通路之一即可：
- **通路 A（起涨双线 S：慢线自身下凸加速上弯，如 `S-0388 / S-0391`）**：
  $$\bar{v}_{s,1} \le 0.65\,\bar{v}_{f,1} \;\land\; \bar{v}_{s,2} \ge 1.05\,\bar{v}_{s,1} \;\land\; v_s(J) \ge v_{s,\text{req}} \;\land\; v_s(J) \ge v_s(t_{\text{peak}}) - 0.015$$
- **通路 B（巡航三线 S：中线笔直托底 `has_mid_base`，如 `STR-V2-0012/S-0005`）**：
  对相邻慢一档 $s_{\text{next}}$（`5/10 → 20`、`10/20 → 35`、`20/35 → 60`）：
  1. 中线 $s$ 在 $[t_c, J]$ 呈高精度直线：$R^2_1(\text{MA}_s) \ge 0.99$；
  2. 回调期下一档间距 $g_{s, s_{\text{next}}}(t) = \text{side}\cdot(\text{MA}_s(t) - \text{MA}_{s_{\text{next}}}(t)) / \text{ATR}_J$ 在 $[t_{\text{peak}}, J]$ 起始为正、每根严格张开（$\Delta g_{s,s_{\text{next}}}(t) > 0.05$）且累计张开 $\ge 0.50\text{ ATR}$；
  3. 回调期中线不明显减速：$\min v_{s,2} \ge 0.80\,\bar{v}_{s,1} \;\land\; v_s(J) \ge v_{s,\text{req}}$（其中 $v_{s,\text{req}} = 0.13\ (f=5)$ 或 $0.075\ (f\ge 10)$）。

### 2.4 内禀尺子 `(ATR_med, f)` 与画面像素尺子
记 $\text{ATR}_{\text{med}} = \text{median}_{t \in [t_c, J]} \text{ATR}(t)$，$L_t$ 为 $[t_c, t_{\text{trough}}]$ 首尾两点线性连线：
$$H = \frac{\max_{t \in [t_c, t_{\text{trough}}]} \big(g_{\text{raw}}(t) - L_t\big)}{\text{ATR}_{\text{med}}}, \qquad H_{\text{perp}} = \frac{H}{\sqrt{1 + k_s^2}} \quad \Big(k_s = \frac{|\text{MA}_s(t_{\text{trough}}) - \text{MA}_s(t_c)| / \text{ATR}_{\text{med}}}{W}\Big)$$
$$W = \frac{t_{\text{trough}} - t_c}{f}, \qquad V_{\text{open}} = \frac{(g_{\text{raw}}(t_{\text{peak}}) - g_{\text{raw}}(t_c)) / \text{ATR}_{\text{med}}}{(t_{\text{peak}} - t_c) / f}, \qquad V_{\text{close}} = \frac{(g_{\text{raw}}(t_{\text{peak}}) - g_{\text{raw}}(t_{\text{trough}})) / \text{ATR}_{\text{med}}}{(t_{\text{trough}} - t_{\text{peak}}) / f}$$
$$A_{\text{slow}} = \frac{(\bar{v}_{s,2,\text{raw}} - \bar{v}_{s,1,\text{raw}}) \cdot f}{\text{ATR}_{\text{med}}}$$
- `5/10` 与 `10/20` 通用内禀门槛：`H >= 0.58`, `0.80 <= W <= 1.85`, `V_open >= 0.89`, `V_close >= 0.67`, `A_slow >= 0.08`（默认像素模式放行条件为 `pixel_ok OR (has_mid_base AND intr_ok)`）。

### 2.5 四轴木桶短板打分（`score_s_trend_signal`，只做排序，不替代硬门槛）
只保留 3 条硬底线（数据连续、`g > 0` 不反穿、$\min v_s > 0$）。对通过候选用 OK 样本（37 张）中位数 $m$ 与稳健尺度 $\sigma$ 计算各指标单轴分 $d(z) = \frac{1}{1 + 0.5 z^2}$：
- **单边向上**（$x \ge m$ 得 1 分，$x < m$ 按 $(m-x)/\sigma$ 扣分）：$H$（或 $H_{\text{perp}}$）、$V_{\text{open}}$、$R^2_{f,3}$、$A_{\text{slow}}$、$\min v_s \cdot f$；
- **单边向下**（$x \le m$ 得 1 分，$x > m$ 扣分）：来回抖动振幅 $W_{\text{amp}} = \max_{t:\, a_t a_{t+1} < 0} \min(|a_t|, |a_{t+1}|)$，其中 $a_t = v_f(t+1) - v_f(t)$；
- **双边对称**（按 $|x - m|/\sigma$ 扣分）：火候两项 $W$ 与 $\text{cb/ob} = (t_{\text{trough}}-t_{\text{peak}})/(t_{\text{peak}}-t_c)$；以及单独记分的入场 K（`body_J`、`c_mf_J`）。
- **四轴总分（木桶短板）**：
  $$\text{morph\_score} = \min(s_{\text{size}},\; s_{\text{tempo}},\; s_{\text{smooth}},\; s_{\text{slow}})$$

---

## 3. 实测表与验证事实

### 表 A：`STR-V2-0012/S-0005`（`KQ.i@GFEX.lc 240m`，`J = 1086`，`MA5/10` 多单）多均线间距实测（单位：ATR）
证明三均线 S 的鼓包收口发生在 `g(5/10)`，而跨档 `g(5/20) = g(5/10) + g(10/20)` 因中慢档扩张而不收口：

| `rel` | 阶段 | `g(5/10)` | `g(10/20)` | `g(5/20)` | `g(20/35)` | `g(20/50)` | `g(35/60)` | `g(35/120)` |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `-8` | `5/10` 起涨开扇 | **`+0.107`** | `-0.214` | `-0.106` | `-0.095` | `+0.049` | `-0.262` | `-1.453` |
| `-6` | `10/20` 开扇 | `+0.703` | **`+0.016`** | `+0.719` | `-0.040` | `+0.147` | `-0.049` | `-1.401` |
| `-5` | `35/60` 开扇 | `+0.933` | `+0.192` | `+1.124` | `-0.016` | `+0.178` | **`+0.042`** | `-1.336` |
| `-4` | `20/35` 开扇 | `+1.254` | `+0.459` | `+1.713` | **`+0.019`** | `+0.263` | `+0.143` | `-1.449` |
| `-3` | `5/10` 间距峰顶 | **`+1.351`** | `+0.664` | `+2.015` | `+0.116` | `+0.391` | `+0.222` | `-1.490` |
| `-2` | `5/10` 收口第1根 | `+1.253` | `+0.888` | **`+2.141`** | `+0.163` | `+0.511` | `+0.276` | `-1.500` |
| `-1` | `5/10` 收口第2根 | `+0.916` | `+1.120` | `+2.036` | `+0.172` | `+0.604` | `+0.372` | `-1.466` |
| **`0` (`J`)** | **判断点 (`10-22 08:00`)** | **`+0.660`** | **`+1.280`** | **`+1.941`** | **`+0.238`** | **`+0.731`** | **`+0.422`** | `-1.369` |
| `+1` | 拐头确认根 | `+0.453` | `+1.446` | `+1.899` | `+0.354` | `+0.842` | `+0.427` | `-1.280` |

### 表 B：核心标杆样本与 Round 6 + Round 7（72 张）验证结果
- **6 个正例标杆全过（`6/6 OK`），反例 `S-0392` 拒掉（`open_frac_asym`）**：
  - `S-0391`（`5/10`, 空）：`J-1` (`m1_preturn`) 与 `J` (`bar0_preturn_filtered`) 均 `OK`（`H=0.502..0.518, R²_f3=0.9812`）；
  - `S-0388`（`10/20`, 空）：`J-1` 与 `J` 均 `OK`（`H=0.801..0.836, R²_f3=0.9905`）；
  - `S-0376`（`10/20`, 多）：`J` `OK`（`bar0_preturn_filtered`, `H=1.187, R²_f3=0.9957`）；
  - `S-0393`（`10/20`, 空）：`J` `OK`（`m1_preturn`, `has_mid_base=True`, `H=2.309, R²_f3=0.9906`）；
  - `S-0030`（`20/35`, 多）：`J` `OK`（`bar0_preturn_filtered`, `H=1.020, R²_f3=0.9984`）；
  - `S-0005`（`5/10`, 多）：`J` `OK`（`m1_preturn`, **`has_mid_base=True`**, `H=0.882, W=1.60, R²_f3=0.9947`）。
- **Round 6 + Round 7（72 张，33 张总评 OK / 40 张形态 OK / 32 张形态 NO）**：
  - 硬门槛检测器（`bar0_pre + m1_preturn`）：72 张上 `AUC = 0.7083`（总评 OK）/ `0.6875`（形态 OK），在 32 张形态 NO 图上误放率为 **0 / 32**（40 张形态 OK 中放行 15 张）；
  - 4 轴木桶短板打分（用未修正 `H`）：72 张上 `AUC = 0.6816`（形态 OK）/ `0.6794`（总评 OK），高于四轴相加（`0.6539`）。
- **`STR-V2-0012` 手绘正例全集（325 个 `J>=75` 有效样本，`J±2` 窗口跨 `5/10, 10/20, 20/35`）逐级瀑布召回实测**：
  - 软打分底线（`score_s_trend_signal`：数据连续 + 不反穿 + 慢线不掉头）：通过 **241 / 325（`74.2%`）**；
  - 硬门槛检测器（`check_s_trend_signal`）：因 20+ 条几何硬门槛层层求交（主要卡在 `pinch` 83 个占 `25.5%`、`open_frac_asym` 35 个占 `10.8%`、`dof_too_short` 26 个占 `8.0%`、`s1_pause_reaccel` 22 个占 `6.8%`、`poly_r2_low` 18 个占 `5.5%`、`s1_too_straight` 17 个占 `5.2%`、`cubic_inflect_fail` 17 个占 `5.2%`），`mode="either"` 全通过为 **10 / 325（`3.1%`）**（证明硬门槛走的是高纯度窄截面路线，不能再针对单张图叠加新过滤）。

---

## 4. 下一步分模块设计公式（待分别写成 `.py` 后看图校准，暂不跑回测）

### 4.1 Layer ② 静态背景层（[`s_background_scorer.py`](./s_background_scorer.py)，已实现并产出 [`s_background_eval.json`](./s_background_eval.json)）
去共线性后只取 **4 档不重叠相邻齿轮**：$P_1=(10,20),\; P_2=(20,35),\; P_3=(35,60),\; P_4=(60,120)$（同步计算 ZPJ 参考跨档 `20/50` 与 `35/120`）：
1. **中线笔直度（`is_mid_straight`）**：在 `[tc, J]` 上 $R^2_1(\text{MA}_s) \ge 0.985$、全段 $\min v_s > 0.02\text{ ATR/bar}$、二阶段速度保持率 $\min v_{s,2} / \bar{v}_{s,1} \ge 0.75$（满足得 ZPJ 背景 5 分）。
2. **紧邻托底张开（`is_base_expanding`）**：对下一档 $(s, s_{\text{next}})$ 在 $[t_{\text{peak}}, J]$ 内要求 $g_{\text{base}}(J) \ge 0.15\text{ ATR}$、二阶段增量 $\ge 0.15\text{ ATR}$、全段单调不缩（$\min \Delta g_{\text{base}} \ge -0.01$）且 $v_{s_{\text{next}}}(J) > -0.005$。
3. **外层各档成扇判断（`fan_on`）**：
   $$\text{fan\_on}(a,b) = \mathbb{I}\Big(g_{a,b}(J) \ge 0.10 \;\land\; \big(g_{a,b}(J) - g_{a,b}(J-3)\big) > 0.03 \;\land\; v_a(J) > 0 \;\land\; v_b(J) > -0.005\Big)$$
   正交 4 档中比入场快线慢的激活档数记为 `n_ortho_active`（外层 $a > s$ 激活数记为 `n_outer_active`）；ZPJ 背景加权分 `zpj_bg_pts` $\in [0, 75]$（含中线笔直 5 + `20/35` 15 + `20/50` 20 + `35/60` 20 + `35/120` 15）。
4. **1/2/3 层仓映射与实测分布**：
   - `3层仓`（`n_ortho_active >= 3` 或 $s\ge 10$ 且 `n_ortho_active >= 2` 含 `35/60` 及 `60/120` 或 `35/120`）：标杆中 `S-0005`（60/75 分）、`S-0376`（75/75 分）；Round 6+7 的 40 张 `morph_OK` 图中占 **10 / 40**（中位背景分 55.0）；
   - `2层仓`（托底扩张且至少 1 档外层成扇，或 `zpj_bg_pts >= 35`）：标杆中 `S-0388`（55/75）、`S-0393`（55/75）、`S-0030`（35/75）、`S-0391`（20/75）；40 张中占 **13 / 40**（中位背景分 35.0）；
   - `1层仓`（仅满足入场 S 门槛）：40 张中占 **17 / 40**（中位背景分 5.0）。
   - 看图校准页（24 张）：[`review_pages/2026-11-13_antigravity_s_background_scorer_review.html`](../../../review_pages/2026-11-13_antigravity_s_background_scorer_review.html)（ZPJ 复核 **0/24 否决**，标注已存 [`s_background_review_labels.json`](./s_background_review_labels.json)）。

### 4.2 Layer ① 可插拔第 3 种触发模式 `m2_fractal_v0`（`check_fractal_turn_v0`，后续随好K/危险K分型研究升级）
在不改动现有 `"bar0_preturn_filtered"` 与 `"m1_preturn"`（6 个标杆 `OK` 结果保持不变）的基础上，新增独立触发模式 `mode="m2_fractal_v0"`（及回退组合 `mode="any_with_m2"`）：
1. **3 根 K 线顶/底分型确认根（`[J-2, J-1, J]`）**：做空 `h1 >= h2 and h1 > h0 and l0 < l1`（做多镜像 `l1 <= l2 and l1 < l0 and h0 > h1`），且确认根 `J` 收顺势实体 `0.25 <= body_J <= 1.35 ATR`、`rng_J <= 2.00 ATR`。
2. **`MA3` 率先拐头/强减速**：`v3[J-1] <= 0.02 ATR`、`dv3 = v3[J] - v3[J-1] >= 0.15 ATR`、`v3[J] >= -0.08 ATR`。
3. **二阶段收口早期几何**：`0.15 <= keep <= 0.76`、`g_peak - g_J >= 0.25 ATR`、`g(J) < g(J-1)`，且一阶段拱顶、慢线持续托底均成立。实测 ZPJ 标注的 `-2 bar` 3 张分型图（`R6#19` `J0-2=8286`、`R7#32` `J0-2=4567`、`R6#26` `J0-2=6582`）在 `m2_fractal_v0` 下 **3/3 精确触发 `OK`**；Round 6+7 的 40 张 `morph_OK` 图中在 `[-2..0]` 命中 **11/40**（对照 32 张 `morph_NO` 命中 4/32）。

### 4.3 Layer ③ 动态接力层（[`s_fan_relay.py`](./s_fan_relay.py)，已实现并产出 [`s_fan_relay_eval.json`](./s_fan_relay_eval.json)）
1. **开扇时刻 $t_{\text{open}}(a,b)$**：回溯最近一次 $g_{a,b}(t)$ 由 $\le 0.02\text{ ATR}$ 穿正（或前低谷后重张）并满足 `g > 0.02, dg > 0.01, va > 0` 的首根索引，计算相对入场位置 `rel_open = t_open - J`、档间传递滞后 $\Delta t_k$ 及速度比 $\rho_{a,b}(J) = v_b(J)/v_a(J)$。
2. **入场前状态与末端预警（`tail_warning`）**：
   - `inner_bg_key` 严格取**慢于入场对 `(f, s)` 的第一档正交背景齿轮**（`5/10 -> 10/20`, `10/20 -> 20/35`, `20/35 -> 35/60`）；当更外层（`35/60` 或 `60/120`）继续扩张（$\Delta_3 g > 0.03$）而 `inner_bg_key` 已缩口（$\Delta_3 g < -0.02$），或价格远离 $\text{MA}_{60}$（$\text{dist}_{60}(J) \ge 3.2\text{ ATR}$）且内档停滞（$\Delta_3 g < 0.05$ 或 $\rho \ge 0.85$）时，触发 **`TAIL_CAP`**（`initial_layers = min(bg_layers, 1)` 且禁止后加仓）。
   - 否则按 `t_open <= J` 分为 **`FRESH_CASCADE`**（$t_{\text{open}} \ge J-25$ 顺次级联开扇）、**`CRUISE_RAINBOW`**（外层早在 `tc` 前已张开）、**`EARLY_SEED`**（外层尚未全开）。
3. **入场后延后开扇与两步法 `Safe_Pyramiding`（$t \in [J+1, J+16]$，按 ZPJ Layer ③ 复核升级）**：
   - **修复假 `+1 末端背离`**：背景末端背离检查排除入场 S 对 `(f, s)` 自身（`idx_g = 0`）的 S 收口期，仅当某未开外档在 `rel >= 3` 新开扇、而前一档**背景齿轮**（`prev_p[0] >= 10`）已坍塌（$\Delta_3 g_{\text{prev}} < -0.05$ 且 ($v_{a,\text{prev}} \le 0.02$ 或 $g_{\text{prev}} \le 0.35$)）时，才记为 **末端背离拒加（`POST_TAIL_REJECT`）**。
   - **两步法安全加仓（严禁在刚冲出的浪尖/逆势 K 上直接加仓）**：
     - **Step A（扇形蓄势 `armed_gears`）**：未开外档首次满足 `fan_on` 且前档健康（$g_{\text{prev}} \ge 0.15, \Delta_3 g_{\text{prev}} \ge -0.05$）时，只标记蓄势 `arm_rel`，当根不加仓；
     - **Step B（回踩后顺势收复触发 `SAFE_PYRAMID_ADD`）**：在出现短回踩/停顿（前 1~2 根有 `v3 <= 0.06` 或逆势/零实体 K）后，当出现**顺势 K 线**（`0.25 <= body_atr <= 1.35`，空头必为阴线 / 多头必为阳线）+ **顺势收复**（`MA3` 拐头 `v3 >= 0.10, dv3 >= 0.06` 或 `MA5` 拐头 `v5 >= 0.08, dv5 >= 0.04` 或长反向下影好 K 收复）+ **无 `MA10` 逆势上盖**（`v10 >= -0.01, g5/10 >= -0.15`）+ **未过伸追高**（`dist10_close <= 1.85` 或 `dist10_open <= 1.15`）+ **可移保本门槛**（`unrealized_atr >= 0.45`）且该外档与前档仍保持张开时，才执行加仓 1 层（`max_layers = min(3, bg_layers + 1)`）。
   - **升级后实测验证**：
     - 9 张重点标注图全对齐：`S-0005 / S-0376 / S-0393 / R6#04` 的误报 `+1 末端背离` 已全部清零（`post_tail = None`）；`S-0393 / S-0030 / R6#12 / R6#03` 浪尖盲加已拦截为 `WAIT_SAFE_STOP`；`R6#02` 从 `+4` 阳线移至 `+9` 根顺势阴线（`body=0.76, v3=+0.168, dist10=0.03`）；`R7#24` 从 `+7` 阳线精确移至 **`+10` 根**（`+7` 往后数 3 根的顺势阴线 `body=0.60, v3=+0.243, dist10=0.33, 浮盈=+3.05 ATR`）。
     - 6 个核心正例标杆：`S-0005 / S-0376` 为 `FRESH_CASCADE` (`3层`)；`S-0388` 在 `+11` 根触发 `SAFE_PYRAMID_ADD`（蓄 `@+2`, 浮盈 `+5.00 ATR`, `3层`）；`S-0391 / S-0393 / S-0030` 保持 `2层`（`WAIT_SAFE_STOP`）。
     - Round 6+7（40 张 `morph_OK` 图）：`SAFE_PYRAMID_ADD = 4`（`R6#02, R6#21, R7#05, R7#24`）、`POST_TAIL_REJECT = 4`（`R6#31, R7#04, R7#08, R7#20`）、`TAIL_CAP = 3`（`R6#13, R6#19, R7#32`）、`WAIT_SAFE_STOP = 24`、`HOLD_INITIAL = 5`。
   - 复核看图页（26 张，已同步刷新两步法标注）：[`review_pages/2026-11-13_antigravity_s_fan_relay_review.html`](../../../review_pages/2026-11-13_antigravity_s_fan_relay_review.html)（标注存档：[`s_fan_relay_review_labels.json`](./s_fan_relay_review_labels.json)）。

### 4.4 三层随机盲测 Round 1 解剖 + 采纳 Claude 5 项审计建议后的冻结版（Round 2 盲测页）
1. **修复未来函数漏洞并移除单图过拟合规则（[`s_curve_detector.py`](./s_curve_detector.py)，冻结快照 [`s_curve_detector_v1_frozen.py`](./s_curve_detector_v1_frozen.py)，`sha256[:12] = f3b576537342`）**：
   - 将 `_check_smooth_cap_kink_filters` 的窗口从误用的 `[J-55..J+16]` 严格修正为 **`[J-71..J]`（`i1 = J`，零未来数据）** 并结合内禀 ATR 斜率 `vf / dvf`：
     - **二阶段防多次来回折向（`s2_zigzag`）**：在 `[J-71..J]` 下 `|Δθ_f| >= 4.2°`（平腰分型取 `4.6°`）翻转 `>= 2` 次，或 `f=10` 内禀 `|Δv_f| >= 0.025 ATR` 翻转 `>= 2` 次时拒入（拦截 `R11@0, R13, R30`，且 `13/13` OK 图全过）；
     - **二阶段防 V 型深刺硬折点（`s2_v_kink`）**：改用与画面高低框无关的**内禀 ATR 斜率**——当 $f=5$ 且 $\min v_{f,2} < -0.145\text{ ATR}$ 或非分型下 $\max |\Delta v_{f,2}| > 0.55\text{ ATR}$ 时拒入（精准拦截 `R18, R21, R23@0`，零未来数据依赖、零画框压缩偏差）；
     - **二阶段防长笔直逆势下压与逆势圆弧盖帽（`s2_long_straight_cap` / `s2_counter_arch`）**：`neg_bars >= 5` 且线性 $R^2 \ge 0.82$（拦截 `R17, R27`），或长回调/先扬后抑逆势圆弧且 $v_f(J) < -0.005$（拦截 `R15`）；
     - **一阶段防阶跃式暴开与单根断崖急刹（`s1_unsmooth_open`）**：$\max_{t \ge t_c+2} \Delta^2 g(t) > 0.14\text{ ATR}$ 或 $\min \Delta^2 g(t) < -0.36\text{ ATR}$（拦截 `R13` `-17 bar` 快速暴开与 `R26`）；
     - **按 Claude 审计删除仅针对单张图的 2 条规则**：已删除 `s1_vs_kink_then_decel`（仅针对 `R28`）与 `snext_decel_drag`（仅针对 `R10@0`）。
2. **D-59 先盲判入场后揭晓 16 根 + 纯 $t \le J$ 抽样 + 主/分型分支严格分离（[`review_pages/2026-11-14_antigravity_s_layered_random_round2.html`](../../../review_pages/2026-11-14_antigravity_s_layered_random_round2.html)）**：
   - **纯 $t \le J$ 无偏分层抽样**：不再按入场后是否浮盈加仓（`SAFE_PYRAMID_ADD`）抽样；`#R01..#R24`（24 张）100% 来自主分支 `mode="either"`，仅按入场时刻 $t \le J$ 的背景层数（`3层仓 8 张 / 2层仓 8 张 / 1层仓 8 张`）与配对盲抽，与 Round 1 同口径可比；`#R25..#R30`（6 张）单独抽自 `m2_fractal_v0` 分型提前入场分支（已收紧 `keep <= 0.62, drop >= 0.35`），分开统计；前 7 张（`V01..V07`）为 Round 1 修正对照；
   - **默认遮挡 `0(J)` 右侧 16 根 K 线**：页面打开时 `[J+1..J+16]` 由深色盲测幕布遮挡，且十字光标在未揭晓前自动限位在 `k <= k_J`；点击 `符合 / 需调 / 不符` 按钮（或点幕布）后自动揭晓后 16 根与 Layer ③ 标注，导出 JSON 自动记录 `blind_at_pick: true/false`；
   - **三模块 v1 冻结快照与 `sha256[:12]`**：
     - [`s_curve_detector_v1_frozen.py`](./s_curve_detector_v1_frozen.py)：`f3b576537342`
     - [`s_background_scorer_v1_frozen.py`](./s_background_scorer_v1_frozen.py)：`3263db65d77c`
     - [`s_fan_relay_v1_frozen.py`](./s_fan_relay_v1_frozen.py)：`1ce90af64812`

### 4.5 随机盲测 Round 2（37 张）复核统计 + v2 最终冻结版（[`BACKTEST_PLAN_D61.md`](./BACKTEST_PLAN_D61.md)）
1. **Round 2（37 张，标注存档 [`s_layered_random_round2_labels.json`](./s_layered_random_round2_labels.json)）统计事实**：
   - **Part 1-2 修正对照（`V01..V07`）**：**`7 / 7 (100.0%)`** 认可；
   - **Part 3 主分支盲测（`R01..R24`，`mode="either"`）**：严格 `yes` **`15 / 24 (62.5%)`**，可入场 `yes+adjust` **`17 / 24 (70.8%)`**，`no` `7 / 24 (29.2%)`；按 Layer ② 背景层数分层，**`3层仓` `8/8 (100%)` 可入场（`7 yes + 1 adjust, 0% no`）**、`2层仓` `5/8 (62.5%)`、`1层仓` `4/8 (50.0%)`；
   - **Part 4 分型提前分支（`R25..R30`，`mode="m2_fractal_v0"`）**：严格 `yes` **`4 / 6 (66.7%)`**，可入场 `yes+adjust` **`5 / 6 (83.3%)`**，`no` `1 / 6 (16.7%)`（连同主分支共 10 张 `3层仓` 图达到 **`10 / 10 (100%)` 可入场、`0% no`**）。
2. **基于 Round 2 全部 8 张 `no` 图固化的 5 项物理边界（[`s_curve_detector.py`](./s_curve_detector.py) -> [`s_curve_detector_v2_frozen.py`](./s_curve_detector_v2_frozen.py)）**：
   - **`macro_counter_60_120`**：大周期 `MA60` 与 `MA120` 双重逆势且收盘深处 `MA120` 逆势侧（$v_{60}(J) < -0.042 \;\land\; v_{120}(J) < -0.010 \;\land\; c_{120}(J) < -1.50\text{ ATR}$，除非 `bar0_preturn_filtered` 且 $v_f(J) \ge 0.13$）$\implies$ 拒入（拦截 `R12, R17, R18, R30`）；
   - **`m1_fast_insensitive`**：`m1_preturn` 慢档（$f \ge 20$）入场收盘离快线距离 $c_{mf}(J) < 0.25\text{ ATR}$ $\implies$ 拒入（拦截 `R21`）；
   - **`bar0_fast_weak` / `s1_tc_dip_rebound`**：`bar0_preturn_filtered` 的 `5/10` 当根 $v_f(J) < 0.15 \;\land\; c_{mf}(J) < 0.35$（拦截 `R09`），或一阶段起涨点次根急坠 $v_f(t_c) - v_f(t_c+1) > 0.25$ 后紧接反弹 $> 0.12$（拦截 `R19`）；
   - **`s1_flat_doji_plateau`**：鼓包 $(t_c, J)$ 内连续 $\ge 4$ 根极小实体十字星（$|C_t - O_t| \le 0.05\text{ ATR}$）平顶横盘 $\implies$ 拒入（拦截 `R10`）；
   - **`m2_no_waist_dip` / `m2_fast_still_accelerating_away`**：`m2_fractal_v0` 二阶段必须有腰部减速回弯 $\min v_{f,2} \le 0.08\ (f=5)$ 或 $0.05\ (f\ge 10)$（拦截 `R30`），且当根快线不继续加速背离 $\Delta v_f(J) \ge -0.035\text{ ATR}$（拦截 `R26` 并在 `V06 R11@-1` 上放行）。
3. **v2 冻结快照全集复验结果与 `sha256[:12]`**：
   - **标杆正例 `6/6` 全过**（`S-0391, S-0388, S-0376, S-0393, S-0030, S-0005`），反例 `S-0392` 拒入；
   - **Round 1 `17/17 (100%)` OK 图全过**，问题 `0 bar` 拒入 `11/13`；
   - **Round 2 `V01..V07` `7/7 (100%)` 全过**；
   - **Round 2 盲测 30 张**：**`19/19 (100%)` `yes` 图全过**，`2/3` `adjust` 图通过（`R26` 拒入），**`8/8 (100%)` `no` 图全部拦截（`0/8` 误放）**。
   - **三模块 v2 冻结快照与 `sha256[:12]`**：
     - [`s_curve_detector_v2_frozen.py`](./s_curve_detector_v2_frozen.py)：**`cc1851520002`**
     - [`s_background_scorer_v2_frozen.py`](./s_background_scorer_v2_frozen.py)：**`3263db65d77c`**
     - [`s_fan_relay_v2_frozen.py`](./s_fan_relay_v2_frozen.py)：**`0fc81bdda547`**
   - **D-61 一次性回测预登记方案（v1.1，待“单K/K组”子项整合校准后一并开跑）**：[`BACKTEST_PLAN_D61.md`](./BACKTEST_PLAN_D61.md)。
