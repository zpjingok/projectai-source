# `auto_xray_abcd_v1` — 数学公式、变量定义与大白话说明

## 1. 在看什么、怎么用、什么时候会判错（大白话）
- **在看什么**：把任何策略（历史回测、正式影子 `#1~#26`、预备役 `Incubator`）已经跑出来的成交单，按扣 `2 tick` 真实成本后的净收益 `R`、持仓最大顺向浮盈 `MFE` 与持仓棒数，严丝合缝地切进 5 个互斥桶（`A 瞬死止损`、`B 坐电梯回吐`、`C 慢磨占槽僵尸`、`D 真肥尾保护底座`、`N 常规中间单`），再只读贴上现成冻结状态机的离散背景标签，并联动外挂 `Bucket_M`（`samples_pool.json` 漏单池静态对账）。
- **怎么算**：全程零阈值穷举、零前向选参。`L1` 只读成交账本并物理隔离 `Incubator` 滚窗与 `entry_ts >= START_DATE` 真前向（全局剔除 `SHFE.au / SHFE.ag`）；在途越线截面严格在首次达标的因果收盘棒 `t*` 取数（拆成 `t*_close25` 收盘站稳型 vs `t*_wick25_rej` 盘中冲高回落型，绝不在事后最高点取数）；`L2` 只读挂载 `ma_cascade_v2`、`twin_ma_floor(50,60)`、`forefront_ma_sync`、`turtle_soup_v4`、`ma_puff_shrink` 与 `ATR14/tick` 摩擦档。
- **什么时候会判错（边界）**：① 若外部账本未记录逐棒 `MFE` 且未传入对应 K 线重算轨迹，`mfe_exact=False` 会退化为仅按平仓 `R` 近似（因此标准调用均须传入 K 线还原精确因果 `MFE` 与 `t*`）；② `Bucket_M` 首轮只做静态覆盖与阻断分类，不替代 `Gate 3` 完整账户回测。

---

## 2. 互斥完备五桶数学定义（15 品种无金银 · 扣 2 tick 净 R 口径）

设已平仓交易全集为 $\mathcal{T} = \{1, \dots, N\}$，第 $i$ 笔交易的扣 2 tick 净收益为 $r_i = \text{net\_2t\_r}_i$，持仓期严格因果最大顺向浮盈（止损棒盘中止损前不记当根最高点）为 $m_i = \text{mfe\_r}_i \ge 0$，持仓棒数为 $h_i = \text{exit\_idx}_i - j_i \ge 0$。

记按 $(r_i, -\text{entry\_ts}_i, -i)$ 降序排列的前 $K_5 = \max(1, \lceil 0.05 N \rceil)$ 笔且满足 $r_i > +0.30$ 的集合为 $\mathcal{P}_{5\%}$。五桶按以下互斥优先级依次判定：

1. **桶 D · 真肥尾保护组（`Bucket_D_FatTail`）**：
   $$i \in D \iff (r_i \ge +4.00) \;\lor\; (i \in \mathcal{P}_{5\%})$$
2. **桶 A · 瞬死止损单（`Bucket_A_InstantStop`）**：
   $$i \in A \iff (i \notin D) \;\land\; (r_i \le -0.80) \;\land\; (m_i < +0.50)$$
3. **桶 B · 坐电梯回吐单（`Bucket_B_Giveback`）**：
   $$i \in B \iff (i \notin D) \;\land\; (m_i \ge +2.50) \;\land\; (r_i \le +0.30)$$
4. **桶 C · 慢磨占槽僵尸单（`Bucket_C_SlotZombie`）**：
   $$i \in C \iff (i \notin A \cup B \cup D) \;\land\; (h_i \ge 20) \;\land\; (m_i < +1.00) \;\land\; (r_i \le +0.20)$$
5. **桶 N · 常规中间单（`Bucket_N_Normal`）**：
   $$i \in N \iff i \notin A \cup B \cup C \cup D$$

**闭合对账恒等式**：
$$|A| + |B| + |C| + |D| + |N| = N, \qquad \sum_{K \in \{A,B,C,D,N\}} \sum_{i \in K} w_i r_i = \sum_{i=1}^N w_i r_i \quad (\text{误差 } 0.00\text{R})$$

---

## 3. 严格零前视在途截面 `t*` 与早期点火截面 `j + k`

对入场棒 $j$（入场价 $E$，初始风险分母 $R_0 > 0$，方向 $\sigma \in \{+1, -1\}$）与平仓棒 $i_{\text{exit}}$，仅在**收盘时仍存活持仓**的 K 线 $t \in [j+1, i_{\text{exit}}-1]$ 上计算：
$$\text{fav\_bar\_r}(t) = \begin{cases} \dfrac{H_t - E}{R_0}, & \sigma = +1 \\[6pt] \dfrac{E - L_t}{R_0}, & \sigma = -1 \end{cases}, \qquad \text{close\_r}(t) = \frac{\sigma (C_t - E)}{R_0}$$

- **`+2.5R` 互斥因果锁（`milestone_25`）**：沿 $t = j+1, \dots, i_{\text{exit}}-1$ 顺序扫描，在**首次**满足下述任一条件时立即不可逆锁定 $t^*$：
  - `T_CLOSE25`（收盘站稳型）：$\text{close\_r}(t^*) \ge +2.50$；
  - `T_WICK25_REJ`（盘中冲高回落型）：$\text{close\_r}(t^*) < +1.50 \;\land\; \text{fav\_bar\_r}(t^*) \ge +2.50$。
- **`+2.0R` 辅助互斥因果锁（`milestone_20`）**：同理在首次满足 $\text{close\_r}(t^*) \ge +2.00$（`T_CLOSE20`）或 $\text{fav\_bar\_r}(t^*) \ge +2.00 \land \text{close\_r}(t^*) < +1.20$（`T_WICK20_REJ`）时锁定，专供解剖 `2.0R <= MFE < 3.0R` 回吐带。
- **早期点火截面（`j + 3, j + 5, j + 8`）**：当 $j + k < i_{\text{exit}}$ 时记录截至 $j + k$ 的已实现 $(\text{mfe}_k, \text{mae}_k, \text{close}_k)$。

---

## 4. 账户广度、风险回撤比与占槽影子成本指标

- **`MAR_R`**：$\text{MAR}_R = \dfrac{\text{Net\_R} / Y}{\max(\text{MaxDD}_R, 1.0)}$，其中 $Y$ 为区间年数，$\text{MaxDD}_R$ 为已平仓净 R 曲线最大回撤。
- **15 品种去头部广度**：设 15 品种各自累计净 R 降序为 $S_{(1)} \ge S_{(2)} \ge \dots \ge S_{(15)}$，汇报 $\text{ExTop2\_R} = \sum_{m=3}^{15} S_{(m)}$ 与单品种中位数 $\text{Median}_{m=1..15}(S_{(m)})$。
- **`Blocked-Signal Shadow R`（`Cap_FreeBE = C` 满槽拒单影子净 R）**：当候选单 $q$ 在时刻 $t_{\text{ent}}$ 因未保本活跃持仓数 $|\mathcal{U}(t_{\text{ent}})| = C$ 被拒时，将其反事实净收益 $w_q r_q$ 记入被拒总池，并按 $1 / |\mathcal{U}(t_{\text{ent}})|$ 等权归因给当时占槽的持仓单（汇总各桶占槽挤出成本）。

---

## 5. `scurve_mask_xray_v1` — 量纲平衡版 `3×3` 双图层蒙版与零切分三算子只读诊断

### 5.1 在看什么、什么时候会判错（大白话）
- **在看什么**：给任意一笔 S 弯入场单（无论来自 `Evo2_v2` 还是高召回底座 `V3b_RoleAndBar`），在入场收盘棒 $j$ 上同时贴上两张透明蒙版标签（快线 `F1 深弧 / F2 微弯 / F3 紧旗` × 中线 `M2 顺拱 / M1 铁轨 / M3 失速凹陷`）以及零阶段切分的三个纯双线耦合算子（`SC_C1` 扣抵正回声统治、`SC_C2` 单侧减速半方差、`SC_C3` 剪刀—中轴切角同拍回勾）。
- **与 `gemini_10-20` 原包的区别**：修复了原包跨档迁移失效的 4 处量纲 Bug（漏乘 $\sqrt{p}$、`C2` 速度方差对比二阶加速度按 $n_f/\gamma^2$ 漂移、`C1` 在非 2 倍周期扫出窗口、走廊因子高估 `20-35` `52.8%`），并彻底剥离硬编码在算子里的 `SMA35` 门控，严守 `p_0 = C_0` 平移与 `ATR_14` 防除零。
- **边界**：本模块仅对局部双均线 `(f, m)`（默认 `5_10 / 10_20 / 20_35`）做只读诊断打标，不含任何宏观背景锁或出场止损逻辑；横盘箱体与多波衰竭须与 `L2` 的 `casc_v2_stage`、`puff` 联合交叉阅读。

### 5.2 完整跨尺度协变数学公式

设平移收盘价 $c_0(t) = C_t - C_0$，统一因果波幅标尺 $A_t = \max(\text{ATR}_{14}(t), 10^{-9})$，方向极性 $\sigma \in \{+1, -1\}$，快中周期对 $3 \le f < m$，前导周期 $n_v = \max(3, \lfloor f/2 \rfloor)$：

1. **尺度不变量坐标系（$\operatorname{Std} \sim O(1)$）**：
   $$v_p(t) = \sigma\frac{\text{SMA}_p(t) - \text{SMA}_p(t-1)}{A_t}, \qquad \tilde{u}_p(t) = \sqrt{p}\,v_p(t), \qquad \tilde{a}_p(t) = p\bigl(v_p(t) - v_p(t-1)\bigr)$$
   $$\tau_{\text{corr}}(f, m) = \frac{m - f}{10}\sqrt{\frac{20}{m}}, \qquad \tilde{G}_{f,m}(t) = \frac{\sigma\bigl(\text{SMA}_f(t) - \text{SMA}_m(t)\bigr)}{A_t \cdot \tau_{\text{corr}}(f, m)}$$
   线性窗口：$W_{\text{waist}} = \max(3, \text{round}(0.60 f))$，$W_{\text{var}} = \max(6, \text{round}(1.20 f))$，$W_{\text{wave}} = \max(8, \text{round}(1.60 f))$，$W_e = \max(3, \text{round}(0.50 f))$。

2. **`3×3` 蒙版坐标（`F_mask × M_mask`）**：
   - 记腰部最小快中速度 $\tilde{u}_{f,\min} = \min_{[j-W_{\text{waist}}+1..j]} \tilde{u}_f$，$\tilde{u}_{m,\min} = \min_{[j-W_{\text{waist}}+1..j]} \tilde{u}_m$，中线前后窗均速比 $r_M = \bar{\tilde{u}}_{m,\text{late}} / \max(\bar{\tilde{u}}_{m,\text{early}}^+, 10^{-6})$：
   - 快线蒙版：`F1_DeepArc`（$\tilde{u}_{f,\min} \le -0.25$）｜`F2_StdArc`（$-0.25 < \tilde{u}_{f,\min} < 0$）｜`F3_FlatFlag`（$\tilde{u}_{f,\min} \ge 0$）。
   - 中线蒙版：`M2_AccelArch`（$\tilde{u}_{m,\min} \ge 0 \land r_M > 1.15$）｜`M1_RigidLine`（$\tilde{u}_{m,\min} \ge 0 \land 0.90 \le r_M \le 1.15$）｜`M3_DecelDip`（$r_M < 0.90 \lor \tilde{u}_{m,\min} < 0$，其中 $\tilde{u}_{m,\min} < 0$ 另标真凹陷勺子 `is_m3_neg_spoon`）。

3. **三大零切分纯双线耦合算子（共用包络 $\max_{[0..f-1]}\tilde{G}_{f,m} \ge 0.90,\; -0.25 < \tilde{G}_{f,m}(j) < \tilde{G}_{\max},\; \tilde{u}_{f,\min}/\tilde{u}_{f,\max} \in [-0.50, +0.15],\; \tilde{u}_{m,\min} \ge 0,\; \tilde{u}_m(j) > 0$）**：
   - **`SC_C1`（任意周期比精确回声统治）**：由 $m\,v_m(t) \equiv f\,v_f(t) + (m-f)\,v_{m-f}(t-f)$ 令 $\tilde{u}_{\text{echo}}(t) = \sqrt{m-f}\,v_{m-f}(t-f)$，要求：
     $$\sum_{k=0}^{W_e-1}\max\bigl(0,\, \tilde{u}_{\text{echo}}(j-k)\bigr) \ge \sqrt{\frac{m}{f}}\sum_{k=0}^{W_e-1}\bigl|\min\bigl(0,\, \tilde{u}_f(j-k)\bigr)\bigr|$$
   - **`SC_C2`（量纲平衡单侧减速半方差，在 `10-20` 与原式 `16.0` 严格代数等价）**：
     $$\operatorname{Var}_{W_{\text{var}}}(\tilde{u}_f) \ge 0.40 \cdot \frac{1}{W_{\text{var}}}\sum_{k=0}^{W_{\text{var}}-1}\min\bigl(0,\, \tilde{a}_m(j-k)\bigr)^2 \;\land\; \sum_{k=1}^{W_{\text{waist}}}\mathbb{I}\bigl(v_f(j-k) < v_m(j-k)\bigr) \ge 2$$
   - **`SC_C3`（保平行度有界切角剪刀—中轴同步拐头）**：令 $\theta_p(t) = \arctan\bigl(\sqrt{f/10}\,v_p(t)\bigr)$，$\Psi_t = \theta_f - \theta_m$，$\Theta_t = \frac{1}{2}(\theta_f + \theta_m)$：
     $$\max_{W_{\text{var}}}\Psi > 0.15\cdot\frac{2(m-f)}{m} \;\land\; \min_{k\in[1, W_{\text{waist}}]}\Psi_{j-k} \le 0 \;\land\; \Delta\Psi_j > 0 \;\land\; \Delta\Theta_j > 0$$
