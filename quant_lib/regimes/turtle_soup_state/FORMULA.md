# `quant_lib/regimes/turtle_soup_state` 数学公式与语义说明

> 本目录是**纯 OHLC 连续棒序海龟汤（流动性假突破收回）状态识别器**，严格遵守 `D-75`（零自然时间参数）、`p0 = c[0]` 原点平移（仿射镜像 `P' = K - P` 与缩放 `P' = alpha * P` 不变）及严格因果边界。

---

## 1. `v1.py`（单棒扫盘收回 · 历史对照基准）
- 回看窗 $L = 20$，前低/前高距今 `age >= 3`：单根刺破前低后当根收回到前低上方（$L_t < \min L_{[t-20, t)} < C_t$），持续 $12$ 棒（再破极值即废）。
- **已查明缺陷**：若价格在前低下方驻留超过 $1$ 根（如 `SSE.000852 60m 11-25 14:00 ~ 11-26 14:00` 连续 `6` 根），`prev_min` 立刻被重置导致 `age_low = 1 < 3`，**多棒扫底 100% 漏检**；且未检验前波持续度与中间是否有 S 弯中继。

---

## 2. `v2.py`（无 S 弯真空持久推演 + 多棒扫盘收回 · `V2_FORMULATIONS`）

针对反转目标方向 $d = \text{side} \in \{+1, -1\}$，记前序趋势方向 $d_{\text{prior}} = -d$：
- 令顺反转极值 $\text{fav\_ext}_j = H'_j$（$d=+1$）或 $-L'_j$（$d=-1$），顺前序极值 $\text{adv\_ext}_j = L'_j$（$d=+1$）或 $-H'_j$（$d=-1$），方向收盘 $sc_j = d \cdot C'_j$、方向开盘 $so_j = d \cdot O'_j$。

### 2.1 前序持久度 `k_persist[t]` 与运动学 S 弯中继屏蔽 `kin_s_relay`
1. `k_persist[t] = max(k20[t], k35[t])`，统计截至 $t$ 的连续满足 $d_{\text{prior}}(\text{MA}_{p}[j] - \text{MA}_{p}[j-3]) > 0$ 的棒数（$p \in \{20, 35\}$）。
2. 在棒 $m \ge 40$ 出现前序 $d_{\text{prior}}$ 方向运动学 S 弯中继当且仅当：
   - 中慢张开且向前：$d_{\text{prior}}(\text{MA}_{20} - \text{MA}_{35}) > 0.10\text{ATR}$ 连续 $6$ 棒，且 $d_{\text{prior}}\Delta_3\text{MA}_{20}(m) > 0.15\text{ATR}$；
   - 价格及快线未大破中慢：$[m-6, m]$ 始终 $d_{\text{prior}}(C' - \text{MA}_{35}) > 0$，且 $[m-8, m]$ 内 $d_{\text{prior}}(\text{MA}_{10} - \text{MA}_{20}) \ge -0.20\text{ATR}$；
   - 快线先走顺再减速回调最后重新拐回：$[m-10, m-5]$ 内曾有 $d_{\text{prior}}\Delta_3\text{MA}_{10} > 0.10\text{ATR}$，$[m-6, m-2]$ 内出现减速回落（$\min d_{\text{prior}}\Delta_3\text{MA}_{10}/\text{ATR} \le 0.10$），并在 $m$ 柱再度同向加速（$d_{\text{prior}}(\text{MA}_{10}[m] - \text{MA}_{10}[m-2]) \ge 0.30\text{ATR}$ 且 $d_{\text{prior}}(\text{MA}_{10}[m] - \text{MA}_{20}[m]) > 0$）。
   （亦可通过 `external_s_mask` 注入冻结 `scurve_evolved_v2` 做消融对照。）

### 2.2 因果 5 棒摆动锚点 $k$ 与多棒扫盘收回（跨度 $1..8$ 棒）
- 在 $k \in [\max(5, t - 45), t - 3]$ 上选取因果 5 棒局部逆势极值锚点（$k+2 \le t-1 < t$）：$A = \text{adv\_ext}_k$；
- 探测窗 `probe_start = max(k + 2, t - 8 + 1)` 之前箱沿完整：$\min sc_{[k+1, \text{probe\_start})} \ge A - 0.15\text{ATR}_{14}(t)$；
- 窗内发生浅中度刺破：$\Delta u = (A - \min \text{adv\_ext}_{[\text{probe\_start}, t]}) / \text{ATR}_{14}(t) \in (0, 2.50]$；
- 在 $t$ 柱顺势实体收回到 $A$ 上方：$sc_t > A \land sc_t > so_t \land (sc_{t-1} \le A \lor \text{adv\_ext}_t < A)$，同侧触发冷却 `6` 棒、持效窗 `12` 棒。

### 2.3 三种零补丁数学刻画（`V2_FORMULATIONS`）
| 编码名称 | 核心附加条件 | 白话含义 | 易错边界 |
| --- | --- | --- | --- |
| **`F3_MultiBarSweep_Ctrl`** | $\text{leg1\_atr} = (\max \text{fav\_ext}_{[k-35, k]} - A)/\text{ATR} \ge 2.50$（不限 S 弯与持久度） | 修复 `v1` 多棒漏检后的纯海龟汤基准 | 在强单边中频繁逆势接飞刀 |
| **`F1_NoS_VacuumSweep`** | `F3` + $\text{leg1\_atr} \ge 4.00$ + `k_persist[t-1] >= 20` + $[\max(0, t-k_{\text{persist}}), \text{probe\_start})$ 内 **`0` 次前序 S 弯中继** | ZPJ 核心假说：前波持续久且中途无 S 弯筑台，假破收回后上方真空加速 | 仅第 1 腿末尾无强锚点时可能遇二段加速续跌（如 `11-18~20`） |
| **`F2_TwoLeg_NonSTrap`** | `F1` + 锚点后冲出中间反弹锚 $B_{\text{mid}} = \max \text{fav\_ext}_{[k+1, t)} - A$ 满足 $B_{\text{mid}} \ge 1.80\text{ATR} \land B_{\text{mid}} \ge 0.20\cdot\text{leg1}$ 且刺破深 $\le 0.70 B_{\text{mid}}$ | 无 S 弯真空第 1 腿 + 急弹中间锚 + 二探多棒微破锚点收回 | 严格要求两腿形态，会放过纯单 V 尖底 |
