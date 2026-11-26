# `flow_fluency` 模块数学公式与物理边界说明 (`v1`, D-59 / D-75 / D-76)

## 1. 候选数学刻画对比（每层 3 选 1）

### Layer A：纯 OHLC K 线层流流畅度（[`kline_fluency.py`](kline_fluency.py)）
1. **方案 K1 · 纯 Kaufman 效率比 `ER = |C[i] - C[i-W]| / sum(|dC|)`（未选）**：
   - 缺陷：只看收盘价差分，无法惩罚“实体小、长上下影线反复扫盘、但收盘刚好缓慢爬坡”的高毛刺 K 线；同时单根消息暴涨暴跌也能拉高 `ER`。
2. **方案 K2 · 纯中点线性拟合 `R^2(HL2, t)`（未选）**：
   - 缺陷：宽幅大振幅锯齿通道中只要中点大致随时间抬升，`R^2` 依然较高，无法区分干净推进与重度上下扫荡。
3. **方案 K3 · `TrueRange_Laminar_Index`（已选定）**：
   - 用**真实波幅总路径和 `sum(TR)`** 作效率分母（同时惩罚 K 线重叠与长影线消耗），叠加**中点时间线性度 `r2_hl2`** 与**单棒最大 TR 占比 `max_tr_share`** 识别孤立消息脉冲，最终通过单一顺向 $O(N)$ 滞回输出 4 态。

### Layer B：任意单均线轨迹丝滑度（[`ma_fluency.py`](ma_fluency.py)）
1. **方案 M1 · 均线直线线性拟合 `R^2_linear`（未选）**：
   - 缺陷：把健康的“圆弧底/蓄力缓弯”直接当作低拟合度打死。
2. **方案 M2 · 纯二次曲线拟合 `R^2_quad`（未选）**：
   - 缺陷：对中慢线 `MA35/MA60` 过于宽松（`98%` 分位均在 `0.98+`），仅凭 `R^2_quad` 无法分辨高频锯齿折角与真正丝滑推动。
3. **方案 M3 · 方向一致性 + 跨尺度防顿挫 + 曲率单调性 + 正交二次拟合 `R^2_quad`（已选定）**：
   - 复用 `ma_primitives` 乘以 $\sqrt{p}$ 后的无量纲速度 $v_{\text{tilde}}$，定义同样 $\sqrt{p}$ 缩放不变的二阶顿挫量 $dv_s$，令 `MA5` 到 `MA120` 共用统一无量纲门槛。

---

## 2. 精确公式与符号定义

坐标基准：全模块零自然时间、零日历切段、零盈亏/止损耦合；以首棒收盘 `p0 = closes[0]` 作原点平移（`o_rel, h_rel, l_rel, c_rel`），并配严格因果 Wilder `ATR(14)`。

### 2.1 Layer A · K 线层流 (`W >= 4`, 默认 `W = 8`)

对任意索引 $i \ge W$：
- **真实波幅与中点**：
  $$\text{TR}_t = \max\big(H_t - L_t,\ |H_t - C_{t-1}|,\ |L_t - C_{t-1}|\big), \quad \text{HL2}_t = \frac{H_t + L_t}{2}$$
- **窗口净位移与方向（死区保护防零噪声翻转）**：
  $$\text{disp}_i = C_i - C_{i-W}, \quad \text{dir}_i = \operatorname{sign}_\epsilon(\text{disp}_i),\quad \epsilon_d = 10^{-9}\max(\text{ATR}_i, 10^{-12})$$
- **五维连续特征**：
  1. `e_tr`（TR 路径效率）：$\text{clip}\Big(\frac{|\text{disp}_i|}{\max(\sum_{t=i-W+1}^i \text{TR}_t, 10^{-12})},\ 0,\ 1\Big)$
  2. `er_close`（收盘效率）：$\text{clip}\Big(\frac{|\text{disp}_i|}{\max(\sum_{t=i-W+1}^i |C_t - C_{t-1}|, 10^{-12})},\ 0,\ 1\Big)$
  3. `max_tr_share`（单棒脉冲占比）：$\frac{\max_{t=i-W+1..i}\text{TR}_t}{\max(\sum_{t=i-W+1}^i \text{TR}_t, 10^{-12})}$
  4. `wick_waste`（影线损耗率）：$\text{clip}\Big(1 - \frac{\sum |C_t - O_t|}{\max(\sum (H_t - L_t), 10^{-12})},\ 0,\ 1\Big)$
  5. `r2_hl2`（时间线性度，在 $W+1$ 点 $[i-W..i]$ 上正交投影）：
     $$\text{r2\_hl2}_i = \text{clip}\Big(\frac{(y_c \cdot q_1)^2}{\|y_c\|^2 + (W+1)(10^{-4}\max(\text{ATR}_i,10^{-12}))^2},\ 0,\ 1\Big)$$
  6. `k_score`：$\sqrt{\text{e\_tr}_i \cdot \text{r2\_hl2}_i}$

- **4 态因果滞回流（`0..3`）**：
  - `3: K3_LAMINAR_STREAM`（干净层流）：进入条件 `d != 0 & e_tr >= 0.32 & r2_hl2 >= 0.80 & max_tr_share <= 0.38`；维持条件（同向）`e_tr >= 0.24 & r2_hl2 >= 0.68 & max_tr_share <= 0.42`。
  - `1: K1_SPIKY_JUMP`（脉冲/跳空毛刺）：`d != 0 & e_tr >= 0.22 & (max_tr_share > 0.40 or r2_hl2 < 0.50)`。
  - `2: K2_STEADY_FLOW`（一般顺推流）：`d != 0 & k_score >= 0.36 & max_tr_share <= 0.40`。
  - `0: K0_CHOP_OVERLAP`（重度重叠/影线拉锯）。
  - 每次离开 `K3_LAMINAR_STREAM` 或方向翻转时触发 `laminar_break = True` 并记录 `break_from_dir`。

### 2.2 Layer B · 单均线丝滑度 (`p >= 3`, 窗口 $L_p = \max(6, \text{round}(0.80 p))$)

对任意索引 $i \ge p + L_p$：
- **尺度不变速度与二阶顿挫**：
  $$\tilde{v}_p(t) = \sqrt{p}\cdot\frac{\text{SMA}_p(t)-\text{SMA}_p(t-1)}{\max(\text{ATR}_t, 10^{-12})},\qquad dv_s(t) = \sqrt{p}\cdot(\tilde{v}_p(t)-\tilde{v}_p(t-1))$$
- **五维连续特征**：
  1. `c_dir`（方向速度一致性）：$\frac{|\sum \tilde{v}_p|}{\max(\sum |\tilde{v}_p|, 10^{-12})}$，`ma_dir = sign(sum(v_tilde))`
  2. `c_curv`（弯弧曲率单调性）：$\frac{|\tilde{v}_p(i) - \tilde{v}_p(i-L_p+1)|}{\max(\sum_{L_p-1}|dv_s|, 10^{-12})}$
  3. `s_jerk`（抗顿挫平滑度）：$\frac{\bar{v} / (\bar{v} + 0.20)}{1 + 0.65\cdot \bar{j} / \max(\bar{v}, 0.25)}$，其中 $\bar{v}=\text{mean}(|\tilde{v}_p|),\ \bar{j}=\text{mean}(|dv_s|)$
  4. `r2_quad`（Legendre 正交二次拟合度）：用正交基 $q_1, q_2$ 计算去均值窗 $y_c$ 解释方差比（带 ATR 噪声底座 $L_p(0.015\cdot\text{ATR}_i)^2$ 防极平段除零）
  5. `ma_score`：$\text{clip}\big(\text{r2\_quad}\cdot\max(c_{\text{dir}} s_{\text{jerk}},\ 0.75\,c_{\text{curv}}\frac{\bar{v}}{\bar{v}+0.20}),\ 0,\ 1\big)$

- **4 态因果滞回流（`0..3`）**：
  - `3: M3_SILKY_TREND`（丝滑推动）：进入 `d != 0 & c_dir >= 0.94 & s_jerk >= 0.45 & r2_quad >= 0.98 & mean_v >= 0.40`；同向维持 `c_dir >= 0.85 & s_jerk >= 0.38 & r2_quad >= 0.95 & mean_v >= 0.28`。
  - `2: M2_SMOOTH_CURVE`（平滑弯弧/缓推）：`r2_quad >= 0.93 & ((d != 0 & c_dir >= 0.80 & s_jerk >= 0.32 & mean_v >= 0.22) or (c_curv >= 0.50 & mean_v >= 0.16))`。
  - `1: M1_JERKY_KINK`（有速度但锯齿顿挫）：`mean_v >= 0.22`。
  - `0: M0_FLAT_TANGLE`（低能躺平/缠绕）。
  - 每次离开 `M3_SILKY_TREND` 或方向翻转时触发 `silky_break = True` 并记录 `break_from_dir`。

---

## 3. 白话说明与下游拼装用法

- **在看什么**：把“走势干不干净”拆成两件互不绑定的事——**K 线本身像不像层流**，以及 **某一根均线画出来的线丝不丝滑**。
- **常见三种用法**：
  1. **只看均线托底载体丝滑度**：如做 `MA10` 回调 S 弯时，查 `evaluate_bar_ma_fluency(ctx, p=20, j=bar)["state"] == M3_SILKY_TREND`，只核验中线载体本身走得丝不丝滑。
  2. **只看裸 K 层流过滤与破裂提醒**：入场避开 `K0_CHOP_OVERLAP` / `K1_SPIKY_JUMP`；持仓后观察 `laminar_break=True` 作为独立离场研究特征。
  3. **分层组合门控**：通过 [`v1.make_fluency_regime_gate`](v1.py) 同时要求 `K >= K2_STEADY_FLOW` 与指定均线达到 `M2/M3`。
- **误区边界**：层流越干净越容易出现在加速后段；若直接拿 `K3` 去顺势追多/追空而不管止损空间和超伸度，容易买在极拉高潮尾端。
