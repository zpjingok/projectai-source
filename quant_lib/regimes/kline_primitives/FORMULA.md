# `quant_lib/regimes/kline_primitives` 数学公式与语义说明

> 本目录是**中性纯 OHLC K 线几何积木底座**（与 `ma_primitives` 对称）。所有算子严格按**连续 K 线棒序**计算，禁止自然时间参数（D-75），不预设买卖好坏，仅输出客观形态与方向极性 $d \in \{+1, -1\}$。

---

## 0. 公共基础算子（`primitives.py`）

1. **缺口重置均线与 $\text{ATR}_{14}$**：
   - `gap_before` 仅将真值解析为缺口，字符串 `"0"` / `"false"` 解析为 `False`；遇到缺口或未完成柱清空滑动窗口，满 $N$ 根连续完成柱后输出 $\text{SMA}_N$ 与 $\text{ATR}_{14} = \text{SMA}_{14}(\text{TR})$。
   - 所有价格先平移基准 $p_0 = C_0$（如 $C'_t = C_t - p_0$）并用 $\text{ATR}_{14}(t)$ 归一化，保证多空镜像（$P \mapsto 2K - P$）零浮点误差。

2. **箱体方向收盘锁定率 $P_{\text{dir}}$**：
   $$P_{\text{dir}}(C_t, L_{\text{box}}, H_{\text{box}}, d) = \begin{cases} \dfrac{C_t - L_{\text{box}}}{H_{\text{box}} - L_{\text{box}}}, & d = +1 \\[6pt] \dfrac{H_{\text{box}} - C_t}{H_{\text{box}} - L_{\text{box}}}, & d = -1 \end{cases}$$
   - **白话**：衡量确认柱收盘时把价格锁在形态箱体顺势极值端的紧度，$1.0$ 代表收在最高（多）或最低（空）。

3. **K 线驱动均线零延迟拐头 `let_ma_拐头` 与穿越 `穿越均线`**：
   - **拐头充要条件**：在连续无缺口窗口内，当且仅当新入窗 $C_t$ 替换滑出端 $C_{t-N}$ 时使差值翻正：
     $$d(C_{t-1} - C_{t-1-N}) \le 0 \quad \land \quad d(C_t - C_{t-N}) > 0$$
   - **穿越条件**：箱体起点开盘 $O_{\text{start}}$ 位于 $\text{MA}_N(t)$ 逆侧或之上、末柱收盘 $C_t$ 落在顺侧：
     $$d(O_{\text{start}} - \text{MA}_N(t)) \le 0 \quad \land \quad d(C_t - \text{MA}_N(t)) > 0$$

4. **中性形态极性映射 `classify_kline_polarity(pattern_side, trend_side)`**：
   - `pattern_side == trend_side`（$\in \{+1,-1\}$）$\implies$ **`good_k`**（顺势好 K：入场/加仓信号）；
   - `pattern_side == -trend_side` $\implies$ **`bad_k`**（逆势不好 K / 危险 K：持仓离场警示或禁追门控）；
   - 任一方无效 $\implies$ **`neutral`**。

---

## 1. 单K积木（`single_k.py` · `scan_single_k`）

在完成柱 $t$ 上，令 $R_t = H_t - L_t$，$B_t = d(C_t - O_t)$，逆向影线 $w_{\text{rev}}$（多头为下影、空头为上影），顺向影线 $w_{\text{fwd}}$（多头为上影、空头为下影）：
1. **波动幅度**：$0.80 \le R_t / \text{ATR}_{14}(t) \le 4.00$；
2. **锁定与影线比例**（吸收 ZPJ `KQ.i@CFFEX.IM 1d` 6 例反例定版）：
   $$P_{\text{dir}}(t) \ge 0.85,\quad \frac{w_{\text{fwd}}}{R_t} \le 0.08,\quad \frac{w_{\text{rev}}}{R_t} \ge 0.05,\quad w_{\text{rev}} \ge 2.0 \cdot w_{\text{fwd}}$$
3. **双子型或门**：
   - 强实体子型 A：$B_t / R_t \ge 0.55$；
   - 长影线吸收子型 B：$B_t > 0 \land w_{\text{rev}}/R_t \ge 0.35 \land (B_t + w_{\text{rev}})/R_t \ge 0.78$；
4. **MA 交互**（默认开启）：当根至少触发 1 条 `MA(3,5,10,20,35,60)` 的穿越或拐头。

- **白话**：先向反方向小幅试探（至少 5% 且 ≥2 倍顺影），随即强势收回且极短顺向影线（≤8%），剔除光脚硬拉和上下影对称的犹豫柱。

---

## 2. 顶底分型积木（`fractal.py` · `scan_fractal`）

1. 在最大跨度 $W=7$ 根（遇缺口从缺口截断）内严格因果从左向右合并包含柱，最后 3 根合并柱记为 $(L, M, R)$ 且 $R$ 结束于 $t$；
2. **凹凸与凸度**：
   - 底分型 ($d=+1$)：$M_L < \min(L_L, R_L) \land M_H < \min(L_H, R_H)$，凸度 $\min(L_L-M_L, R_L-M_L)/\text{ATR}_{14}(t) \ge 0.15$，且 $C_t > M_H$；
   - 顶分型 ($d=-1$)：对称镜像，$M_H > \max(L_H, R_H) \land M_L > \max(L_L, R_L)$，凸度 $\ge 0.15$，且 $C_t < M_L$；
3. 末柱方向实体占比 $\ge 0.35$，分型箱体 $P_{\text{dir}} \ge 0.80$；可选 MA 穿越/拐头交互。

---

## 3. 复合分型序列积木（`fractal_seq.py` · `scan_fractal_seq`）

基于 `scan_fractal` 严格因果事件流：
- 当前分型在 $t$ 确认（方向 $d \in \{+1,-1\}$），若此前最近一次分型确认时刻 $t_{\text{prev}}$ 满足：
  $$1 \le t - t_{\text{prev}} \le 12 \quad \land \quad \text{side}(t_{\text{prev}}) = \{-d\}$$
  则触发复合分型序列（极性取 $d$，总箱体跨度 $\text{start}(t_{\text{prev}}) \to t$）：
  - $d = +1$：**先顶($-1$)再连底($+1$)**（`TopThenBottom`）；
  - $d = -1$：**先底($+1$)再连顶($-1$)**（`BottomThenTop`）。
- **白话**：短窗口内刚出一个反向分型压出小折返，紧跟着就走出顺向分型确立转折（多头中“先顶再连底”即良性回踩再启，空头中“先底再连顶”即弱反抽再续跌）。

---

## 4. 顶底连K v2 积木（`consec_k.py` · `scan_consec_k`）

1. 末柱方向实体占比 $B_t / R_t \ge 0.45$；
2. 窗口 $m \in (4,5,6,3)$ 优先试配箱体 $[s, t]$（无缺口全完成柱）：
   - $R_{\text{box}} / \text{ATR}_{14}(t) \ge 1.10$；
   - 极值柱 $k^* \in [s, t-1]$（多为低点、空为高点，不在末柱）；
   - $[s, \min(t-1, k^*+1)]$ 内至少含 1 根逆向实体柱（$d(C_k-O_k)/R_k \le -0.18$）；
   - $P_{\text{dir}} \ge 0.66$（若 $P_{\text{dir}} < 0.76$ 则要求末柱实体 $\ge 0.65$）；可选 MA 交互。

---

## 5. 顺势延续K积木（`trend_k.py` · `scan_trend_k`）

1. `MA(5,10,20)` 或 `MA(10,20,35)` 满足 `Mode 1 / 2 / 3`（ATR14 归一化斜率与间距）；
2. 末柱方向实体 $\ge 0.40$，最短窗 $m \in [1, 5]$ 内前 10 根净位移同向、$R_{\text{box}}/\text{ATR}_{14} \ge 0.90$、$P_{\text{dir}} \ge 0.85$、箱体净位移比 $d(C_t - O_s)/R_{\text{box}} \ge 0.55$；
3. **`S-0341` 否决器**：若 $m \ge 4$ 且 $[s, t-3]$ 内出现 $-d(C_k - O_k) \ge 1.20 \cdot \text{ATR}_{14}(t)$（逆势大实体拖延 $\ge 3$ 根），直接否决。

---

## 6. 双K反转与假破反包积木（`two_bar_k.py` · `scan_two_bar_k`）

在无缺口且全完成柱 $(t-1, t)$ 上，令箱体 $[t-1, t]$ 高度 $R_{\text{box}} = \max(H_{t-1}, H_t) - \min(L_{t-1}, L_t)$，逆向柱实体幅 $B_{\text{prev}} = -d(C_{t-1} - O_{t-1})$：
1. **基础双K箱体**：$0.80 \le R_{\text{box}}/\text{ATR}_{14}(t) \le 4.50$，前柱为逆势实体 $d(C_{t-1}-O_{t-1})/R_{t-1} \le -0.30$，末柱顺势收出 $d(C_t-O_t)/R_t \ge 0.35$，且双K方向锁定率 $P_{\text{dir}}(C_t, L_{\text{box}}, H_{\text{box}}, d) \ge 2/3$；
2. **三种零补丁刻画（`TWO_BAR_MODES`）**：
   - **`TB1_StrictEngulf`（经典全吞没）**：$d(C_t - O_{t-1}) > 0$；
   - **`TB2_SweepReclaim`（假破扫损深收回 · 主选）**：末柱先刺破前柱逆向极值（$d=+1: L_t < L_{t-1}$；$d=-1: H_t > H_{t-1}$）且收盘收回前柱实体的 $\ge 75\%$（$d(C_t - C_{t-1}) / B_{\text{prev}} \ge 0.75$）；
   - **`TB3_OutsideBreak`（双极外包过中轴）**：同时吞破前柱高低点 $(L_t < L_{t-1} \land H_t > H_{t-1})$ 且收过前柱高低中轴 $d(C_t - \frac{H_{t-1}+L_{t-1}}{2}) > 0$；
3. **MA 交互（可选 `require_ma_interact`）**：箱体 $[t-1, t]$ 至少触发 1 条 `MA(3,5,10,20,35,60)` 的穿越或零延迟拐头。

- **白话含义**：填补 `single_k`（卡单棒强实体/极小前影）与 `consec_k`（只扫 `3~6` 根）之间的空白；前一根实打实诱空/诱多，下一根刺破前高/前低扫掉止损后深幅收回，夺回控制权。
- **判错边界**：放在均线缠绕无方向的 `MX_CHOP` 箱体内部时容易来回互吞打脸，须作为**前提条件分支**（配合 `W_PULLBACK` / `W_TREND`）或逆势离场警示（`bad_k`）使用。


---

## `pullback_goodk_seq_v1`（[`pullback_goodk_seq_v1.py`](pullback_goodk_seq_v1.py) · 2026-11-30 新增）

1. **前序回调实体序列四态（`pbk_state[t]`）**：回溯触发棒 $t$ 前连续非爆发柱 $k = t-1, \dots, t-m$（$b_{\text{dir}}(k) < 0.30$，$m \le 8$），记逆势实体 $b_{\text{cnt}}(k) = \max(0, -b_{\text{dir}}(k))$：
   - `PBK_9_EXPANDING_VETO (9)`：$m \ge 2 \land b_{\text{cnt}}(t-1) > b_{\text{cnt}}(t-2) \land b_{\text{cnt}}(t-1) \ge 0.40$（末棒逆势放大否决态）；
   - `PBK_2_SHRUNK_EXHAUST (2)`：非 `9`，$m \ge 3$，逆势实体最小二乘斜率 $< 0$ 且 $b_{\text{cnt}}(t-1) \le 0.35$（多棒缩体衰竭）；
   - `PBK_1_CRISP_PAUSE (1)`：非 `9`，$1 \le m \le 2$ 且 $\max b_{\text{cnt}} < 0.85$（1~2 棒利落浅顿）；
   - `PBK_0_NEUTRAL (0)`：其余状态。
2. **不截断母线极值的 3~5 根三法中继盒（`relay_3to5b_hit[t]`, `relay_span[t]`）**：按最长跨度优先 $w \in \{5, 4, 3\}$（$s = t - w + 1$）匹配强母线（$b_{\text{dir}}(s) \ge 0.65 \land \text{body\_ratio}(s) \ge 0.48$）+ 母线内收敛停顿柱（不破 $E_s^{(\sigma)} - 0.10\text{ATR}$ 且 $b_{\text{cnt}} \le 0.65$）+ 顺向确认柱（$b_{\text{dir}}(t) \ge 0.30 \land P_{\text{dir}}(t,\sigma) \ge 0.72 \land \forall k \in [s+1,t-1]: \sigma(C_t - C_k) > 0$），完整保留母线极值止损跨度 $w^*$。
