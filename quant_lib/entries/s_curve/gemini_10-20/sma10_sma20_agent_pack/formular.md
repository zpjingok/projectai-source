# SMA10–SMA20 动态 S 形态量化几何公式总纲（基线切分版 + 零切分双蒙版耦合版）

## 0. 全局硬性公理与符号约定

1. **100% 严格因果律**：任意评估时刻 $j$ 仅使用 $\le j$ 已收盘 K 线序列 $(O_t, H_t, L_t, C_t)_{t \le j}$，零未来函数、零居中平滑。
2. **100% 多空镜像对称**：引入方向极性算子 $\sigma \in \{+1, -1\}$（多头取 $+1$，空头取 $-1$），多空共用完全一致的代数不等式。
3. **纯 SMA 相位延迟物理基础**：
   设均线簇周期五元组为 $\mathbf{N} = (N_U, N_V, N_F, N_M, N_S) = (3, 5, 10, 20, 35)$。周期为 $N$ 的纯简单移动平均（Pure SMA）为等权有限冲激响应（FIR）滤波器：
   $$M_{N,t} = \frac{1}{N} \sum_{i=0}^{N-1} C_{t-i}$$
   其严格一阶有向差分（推进速率）$v_{N,t}$、二阶差分（曲率/加速度）$a_{N,t}$ 与群延迟 $\tau_N$ 为：
   $$v_{N,t} = \sigma \cdot (M_{N,t} - M_{N,t-1}) = \sigma \cdot \frac{C_t - C_{t-N}}{N}, \qquad a_{N,t} = v_{N,t} - v_{N,t-1}, \qquad \tau_N = \frac{N - 1}{2}$$
   五线群延迟阶梯依次为 $\tau_3 = 1.0,\; \tau_5 = 2.0,\; \tau_{10} = 4.5,\; \tau_{20} = 9.5,\; \tau_{35} = 17.0$。

4. **内生波动率去量纲标尺**：
   采用中线同周期 $N_M$ 的真实波幅均值 $A_t = \text{ATR}_{N_M, t}$ 进行无量纲归一化（消除跨品种价格量级与跨周期 `3m`～`2d` 差异）：
   $$\text{TR}_t = \max\bigl(H_t - L_t,\; |H_t - C_{t-1}|,\; |L_t - C_{t-1}|\bigr), \qquad A_t = \frac{1}{N_M}\sum_{i=0}^{N_M-1} \text{TR}_{t-i}$$
   归一化速度、加速度与双均线走廊宽度定义为：
   $$\hat{v}_{N,t} = \frac{v_{N,t}}{A_t}, \qquad \hat{a}_{N,t} = \frac{a_{N,t}}{A_t}, \qquad G_{P,Q}(t) = \sigma \cdot \frac{M_{P,t} - M_{Q,t}}{A_t}$$
   跨尺度耦合时间因子定义为 $\tau_{\text{scale}} = \sqrt{\frac{N_F(N_M - N_F)}{100}}$（在标准组 `10-20` 下恒等于 $1.00$）。

---

## 第一部分：双图层独立形态分类学（$3 \times 3$ 透明蒙版坐标）

将快线 $\text{SMA}_{10}$ 与中线 $\text{SMA}_{20}$ 视为两张独立透明蒙版，在局部形态窗口内各自划分为 3 类原型：

### 1.1 快线蒙版（Fast Mask — 负责攻击拉开与 S 腰部卸力）
设回撤收敛窗口内快线最小归一化速度为 $\hat{v}_{F,\min}$，前序主推峰值速度为 $\hat{v}_{F,\max}$：
- **F1 深大圆弧 S (`F1_DeepArc`)**：$\hat{v}_{F,\min} \le -0.08$（快线明确反向弯曲下探，充分洗盘）；
- **F2 标杆均衡 S (`F2_StdArc`)**：$-0.08 < \hat{v}_{F,\min} < 0$（温和圆润微弯，回踩双线走廊中腰）；
- **F3 平头紧旗 S (`F3_FlatFlag`)**：$0 \le \hat{v}_{F,\min} \le \frac{1}{N_F}\hat{v}_{F,\max}$（强势横盘以横代调，卸掉 $\ge 90\%$ 峰值速率但不翻负）。

### 1.2 中线蒙版（Mid Mask — 负责势能轨道承托）
设收敛窗口与前序扩张窗口的中线平均正速度比值为 $r_M = \bar{v}_M^{(2)} / \bar{v}_M^{(1)}$：
- **M2 二阶段加速顺拱 (`M2_AccelArch`)**：$r_M > 1.15$ 且 $\min \hat{v}_M \ge 0$（一阶段主推冲量恰好传导至中线滤波重心，快线回调时中线反而向上加速凸起托举）；
- **M1 刚性等速直线 (`M1_RigidLine`)**：$r_M \in [0.90, 1.15]$ 且 $\min \hat{v}_M \ge 0$（斜率恒定如铁轨，不受快线回撤干扰）；
- **M3 推进放缓 (`M3_DecelDip`)**：$r_M < 0.90$（增速放缓；若出现 $\min \hat{v}_M < 0$ 真凹陷且配深回撤 F1，则退化为高危“双线塌陷勺子”）。

---

## 第二部分：零切分双蒙版正交耦合引擎（推荐主力模型：`coupled_mask_registration.py`）

彻底抛弃“手工找波峰 $t_{\text{pk}}$ $\rightarrow$ 切分 $L_1, L_2$ 根数”的脆弱状态机，在任意收盘时刻 $j$ 直接用固定滚动算子刻画双线动态配准。
设周期比 $\gamma = N_M / N_F = 2.0$，滑动窗口均由周期整数内生导出：腰部窗 $W_{\text{waist}} = N_V + 1 = 6$，波段窗 $W_{\text{wave}} = N_F + N_V + 1 = 16$，方差/相位窗 $W_{\text{var}} = N_F + 2 = 12$。

### 2.1 共用包络、宏观启动门控与微观共振门控
1. **走廊蓄能与收敛包络（Corridor Envelope）**：
   $$\max_{k \in [0, N_F-1]} G_{F,M}(j-k) \ge \frac{N_F - 1}{N_F}\cdot \tau_{\text{scale}}, \qquad -0.25 \cdot \tau_{\text{scale}} < G_{F,M}(j) < \max_{k \in [0, N_F-1]} G_{F,M}(j-k)$$
2. **S 腰部卸力边界（Waist Unloading）**与**中线零退缩（Rail Non-Negativity）**：
   $$-\frac{N_F}{N_M} \le \frac{\min_{k \in [0, W_{\text{waist}}-1]} \hat{v}_{F, j-k}}{\max_{k \in [0, W_{\text{wave}}-1]} \hat{v}_{F, j-k}} \le \frac{1}{N_F}, \qquad \min_{k \in [0, W_{\text{waist}}-1]} \hat{v}_{M, j-k} \ge 0, \qquad \hat{v}_{M,j} > 0$$
3. **宏观第一波启动门控（`SMA35` Onset Gate — 排除老趋势末端衰竭浪）**：
   $$G_{M,S}(j) > 0 \;\land\; \hat{v}_{S,j} \ge 0 \;\land\; G_{M,S}(j - W_{\text{var}}) \le 0.25 \cdot \tau_{\text{scale}}$$
   *(注：若新上市合约在 $j$ 处尚未满 $N_S$ 根 K 线，该项自动豁免)*。
4. **客观微观点火门控（Micro Ignition Gate — K 线 + `MA3` + `MA5` 共振）**：
   $$\sigma(C_j - O_j) > 0 \;\land\; \sigma(C_j - M_{F,j}) > 0 \;\land\; \sigma(C_j - M_{V,j}) > 0 \;\land\; \hat{v}_{U,j} > 0 \;\land\; \hat{a}_{F,j} > 0 \;\land\; \hat{v}_{F,j} > -\frac{1}{N_F}$$

### 2.2 三大第一性原理双线耦合算子（C1 / C2 / C3）

#### 算子 C1：FIR 滤波器回声冲量守恒（Echo-Integral Coupling）
由纯 SMA 严格代数恒等式 $\hat{v}_{20, t} \equiv \frac{1}{2}(\hat{v}_{10, t} + \hat{v}_{10, t-10})$（对任意整倍数周期为均值分解），要求近 $N_V=5$ 根内 **$N_F$ 根前的主推正回声积分** 严格统治 **当下的逆向回撤负冲量积分**：
$$\sum_{k=0}^{N_V-1} \max\bigl(0,\, \hat{v}_{F,\, j-k-N_F}\bigr) \ge \gamma \sum_{k=0}^{N_V-1} \bigl|\min(0,\, \hat{v}_{F,\, j-k})\bigr|$$

#### 算子 C2：单侧减速半方差解耦（Adverse Semi-Variance Decoupling）
允许中线笔直推进（$\hat{a}_M = 0$）或二阶段顺拱提速（$\hat{a}_M > 0$，惩罚为 $0$），仅对中线逆向减速曲率 $\min(0, \hat{a}_M)^2$ 施加 $\gamma^4 = (N_M/N_F)^4 = 16$ 倍刚度惩罚，并要求前序发生过至少 2 拍快慢速反剪收敛：
$$\operatorname{Var}_{W_{\text{var}}}(\hat{v}_F) \ge \gamma^4 \cdot \frac{1}{W_{\text{var}}}\sum_{k=0}^{W_{\text{var}}-1} \min\bigl(0,\, \hat{a}_{M, j-k}\bigr)^2, \qquad \sum_{k=1}^{W_{\text{waist}}} \mathbb{I}\bigl(\hat{v}_{F, j-k} < \hat{v}_{M, j-k}\bigr) \ge 2$$

#### 算子 C3：内蕴切角剪刀—中轴同步拐点（Intrinsic Scissor-Axis Coupling）
将单根归一化斜率映射至有界几何倾角 $\theta_{F,t} = \arctan(\hat{v}_{F,t})$、$\theta_{M,t} = \arctan(\hat{v}_{M,t}) \in (-\frac{\pi}{2}, \frac{\pi}{2})$，正交分解为**五官中轴角** $\Theta_t = \frac{1}{2}(\theta_{F,t} + \theta_{M,t})$ 与**双线剪刀张角** $\Psi_t = \theta_{F,t} - \theta_{M,t}$：
$$\max_{k \in [0, W_{\text{var}}-1]} \Psi_{j-k} > 0.15, \qquad \min_{k \in [1, W_{\text{waist}}]} \Psi_{j-k} \le 0$$
客观最优动力学触发点 $j^*$ 由剪刀角与中轴角同拍向上拐头唯一锁定：
$$\Delta \Psi_{j^*} = \Psi_{j^*} - \Psi_{j^*-1} > 0 \quad \land \quad \Delta \Theta_{j^*} = \Theta_{j^*} - \Theta_{j^*-1} > 0$$

### 2.3 正交叠合总算子（`Tri-Coupled`）
$$\text{TRI\_COUPLED}(j, \sigma) \iff \text{C1}(j,\sigma) \land \text{C2}(j,\sigma) \land \text{C3}(j,\sigma) \land \text{OnsetGate}(j,\sigma) \land \text{MicroGate}(j,\sigma)$$
在 19 个收藏正样本及 18 套完整历史数据集（249,127 根 K 线 / 498,254 个多空截面）实测中，`Tri-Coupled` 达成 **19/19（100%）结构区间覆盖**，全库背景触发密度压至 **0.203%/方向**，触发点 $j^*$ 后 12 根中位 MFE/MAE 达 **13.88x**（优于人工标点 $j=0$ 的 13.25x）。

---

## 第三部分：基线时域极值切分模型（对照基线版：`sma10_sma20_scurve_scanner.py`）

保留传统的分阶段状态机写法作为直观对照基线（Baseline）：
1. **峰值定位**：在 $[j - N_F,\, j - \tau_{N_V}]$ 内取 $t_{\text{pk}} = \arg\max g_{F,M}(k)$，要求 $G_{F,M}(t_{\text{pk}}) \ge \frac{N_F-1}{N_F}\tau_{\text{scale}}$ 且 $g_{F,M}(t_{\text{pk}}) > g_{F,M}(j)$。
2. **阶段跨度**：向左沿扩张段回溯起点 $t_{\text{start}}$，令 $L_1 = t_{\text{pk}} - t_{\text{start}} \in [\lfloor N_F/2 \rfloor,\, N_F + \tau_{N_V}] = [5, 12]$，$L_2 = j - t_{\text{pk}} \in [\tau_{N_V},\, N_F] = [2, 10]$，$L_1 + L_2 \le N_M + \tau_{N_U} = 21$。
3. **分段速率约束**：一阶段 $\max_{S_1} v_F > \max_{S_1} v_M > 0$；二阶段衰减比 $\frac{\min_{S_2} v_F}{\max_{S_1} v_F} \in [-\frac{N_F}{N_M},\, \frac{1}{N_F}]$；二阶段中线全程 $v_M \ge 0$ 且均速保持率 $\bar{v}_M(S_2) / \bar{v}_M(S_1) \ge \frac{N_F-1}{N_F} = 0.90$。
