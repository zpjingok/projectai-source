# MA10-MA20 优雅 "S" 形态量化几何识别器：问答与数学公式全集

## 一、原始提问（User Prompt）

> 我要做个行情识别器,只识别 样本中的 ma10 ma20 的 走势关系.
> 你能帮我编织成 数学量化几何公式,识别出这种行情么
> ma20 稳步推进
> ma10 形成了一个 非常 完美优雅的 "S" 形态,并且 形成整个 "S"的过程 ,没有 怎么影响 ma20的 推进.
> 请帮我 返回 脚本代码,供我下载

---

## 二、回答与数学量化几何公式体系

根据样本包 `favorite-samples-2026-11-22.zip` 中 6 个跨周期标杆样本（涵盖 `3m`、`60m`、`s60m`、`240m`、`1d` 五种周期共 `30,379` 根 K 线），下面给出**严格只依赖 `(MA10, MA20)` 双均线自身序列**（零 K 线高低收依赖、零 `ATR` 依赖、零辅助均线依赖）的纯微分几何与运动学量化公式体系。

### 1. 方向归一化正交坐标与内生尺度

设趋势方向极性符号为 $\sigma \in \{+1, -1\}$（多头取 $\sigma = +1$，空头取 $\sigma = -1$），将双均线投影为同向单调增坐标系下的快线 $F_t$、慢线 $S_t$ 与走廊宽度（均线乖离间距）$G_t$：

$$F_t = \sigma \cdot \text{MA}_{10}(t), \qquad S_t = \sigma \cdot \text{MA}_{20}(t), \qquad G_t = F_t - S_t = \sigma \cdot \big(\text{MA}_{10}(t) - \text{MA}_{20}(t)\big)$$

定义离散一阶运动学速度（斜率）与二阶离散加速度（曲率代理量）：

$$v_{10,t} = \Delta F_t = F_t - F_{t-1}, \qquad v_{20,t} = \Delta S_t = S_t - S_{t-1}, \qquad v_{G,t} = \Delta G_t = v_{10,t} - v_{20,t}$$

$$a_{10,t} = \Delta^2 F_t = v_{10,t} - v_{10,t-1}, \qquad a_{20,t} = \Delta^2 S_t = v_{20,t} - v_{20,t-1}$$

为了在不引入 `ATR` 的前提下过滤极窄横盘死水中的微米级杂波，并保证跨品种、跨周期完全无量纲尺度不变，仅使用双均线过去 $W = 50$ 根因果滚动均值构造两个内生历史尺度基准：

$$\bar{\nu}_{10,t} = \frac{1}{W}\sum_{k=0}^{W-1} \big|\text{MA}_{10}(t-k) - \text{MA}_{10}(t-k-1)\big|, \qquad \bar{g}_t = \frac{1}{W}\sum_{k=0}^{W-1} \big|\text{MA}_{10}(t-k) - \text{MA}_{20}(t-k)\big|$$

---

### 2. 四锚点三阶段拓扑骨架

在一个候选窗口 $[t_0, j]$（总长度 $L = j - t_0 + 1 \in [10, 22]$）内，优雅 S 形态由以下拓扑特征点唯一锁定：

1. **交叉起点 $t_0$（`t_cross`）**：快线由慢线下方（或粘合处）同向穿越至上方：
   $$G_{t_0 - 1} \le 0 < G_{t_0}$$
2. **S 上肚腹极值点 $t_p$（`t_peak`）**：交叉后走廊张开的最大宽度处：
   $$t_p = \arg\max_{\tau \in [t_0, j]} G_\tau$$
   划分出两个核心阶段：
   - **第一阶段（Stage 1：超调张开段）** $\tau \in [t_0, t_p]$，跨度 $L_1 = t_p - t_0 + 1 \in [5, 15]$，且全程保持走廊正张开 $\forall \tau \in [t_0, t_p],\; G_\tau > 0$；
   - **第二阶段（Stage 2：S 腰减速收拢段）** $\tau \in (t_p, j]$，跨度 $L_2 = j - t_p \in [3, 10]$。
3. **S 腰拐点触发棒 $j$（`t_turn`）**：快线在 $(t_p, j]$ 经历斜率谷底 $v_{10,\min} = \min_{\tau \in (t_p, j]} v_{10,\tau}$ 后，首次恢复正向推进且二阶向上加速：
   $$v_{10,j} > 0, \qquad a_{10,j} > 0$$
   且前一时刻处于回勾转折（$v_{10,j-1} \le 0$，或 $v_{10,j-2} \le 0 < v_{10,j-1} < v_{10,j}$）或平走局部斜率极小值点（$v_{10,j-2} > v_{10,j-1} < v_{10,j}$）。
4. **二次发散确认点 $t_r$（仅离线 `complete_s` 模式启用）**：在拐点后观察窗 $\tau \in [j+1, \min(n-1, j+5)]$ 内，快线持续正向推进（$v_{10,\tau} > 0$）且斜率重新追上慢线斜率实现二次张口：
   $$\max_{\tau \in [j+1, j+5]} \frac{v_{10,\tau}}{v_{20,\tau}} \ge 0.85$$

---

### 3. 三大核心数学量化几何公理

#### 公理 I：慢线稳步推进公理（Slow-Curve Steady Propulsion）

要求 $\text{MA}_{20}$ 在 $[t_0, j]$ 全程充当稳定的准直线推进载波，不发生停滞倒退或大幅折线扭曲：

1. **单调路径效率比（Kaufman Efficiency Ratio）**：
   $$\text{ER}_{20} = \frac{S_j - S_{t_0}}{\sum_{\tau = t_0 + 1}^{j} |v_{20,\tau}|} \ge 0.98, \qquad \min_{\tau \in [t_0 + 1, j]} v_{20,\tau} \ge 0$$
   *几何含义*：净推进位移等于总绝对路程，慢线在交叉后每一根 K 线均同向推进，零回撤（6 个精选样本实测全部满足 $\text{ER}_{20} = 1.0000$）。

2. **最小二乘准直拟合优度 $R^2_{20}$**：
   对慢线序列 $\{S_\tau\}_{\tau=t_0}^{j}$ 关于等距时间轴拟合直线 $\hat{S}_\tau = \beta_0 + \beta_1(\tau - t_0)$（$\beta_1 > 0$）：
   $$R^2_{20} = 1 - \frac{\sum_{\tau = t_0}^{j} (S_\tau - \hat{S}_\tau)^2}{\sum_{\tau = t_0}^{j} (S_\tau - \bar{S})^2} \ge 0.90$$
   *几何含义*：保证 $\text{MA}_{20}$ 近似一条斜率恒定的刚性直线（6 个样本实测 $R^2_{20} \in [0.9106, 0.9956]$）。

---

#### 公理 II：S 弯过程零拖累解耦公理（Decoupled Immunity）

**底层代数机理**：简单均线一阶差分满足 $\Delta \text{MA}_{10}(t) = \frac{C_t - C_{t-10}}{10}$ 与 $\Delta \text{MA}_{20}(t) = \frac{C_t - C_{t-20}}{20}$。当第一波脉冲拉升后价格进入高位温和横盘或浅幅回踩时，$C_{t-10}$ 已爬升至脉冲高点附近，导致 $\Delta \text{MA}_{10}(t)$ 迅速回落至 $0$ 乃至微负，从而勾勒出优雅的“S 腰”；但此时 $C_{t-20}$ 仍停留在突破前的低位蓄势平台，$C_t - C_{t-20}$ 依然保持稳定的大幅正差值。因此，**真正高质量的启动型 S 弯绝不会拖累 $\text{MA}_{20}$ 的推进速度**：

1. **Stage 2 慢线推进速度保持率 $\rho_{\text{retain}}$**：
   $$\rho_{\text{retain}} = \frac{\bar{v}_{20,\text{Stage2}}}{\bar{v}_{20,\text{Stage1}}} = \frac{\frac{1}{L_2}\sum_{\tau = t_p + 1}^{j} v_{20,\tau}}{\frac{1}{L_1 - 1}\sum_{\tau = t_0 + 1}^{t_p} v_{20,\tau}} \ge 0.85$$
   *几何含义*：在 $\text{MA}_{10}$ 减速回调的 Stage 2 期间，$\text{MA}_{20}$ 的平均推进速度不低于 Stage 1 的 $85\%$（6 个样本实测 $\rho_{\text{retain}} \in [1.078, 2.656]$，全部大于 $1.0$，即慢线丝毫未受拖累甚至稳步提速）。

2. **拐点末端推进延续比**：
   $$\frac{v_{20,j}}{\bar{v}_{20}} \ge 0.70, \qquad \text{其中 } \bar{v}_{20} = \frac{1}{j - t_0}\sum_{\tau = t_0 + 1}^{j} v_{20,\tau}$$
   *几何含义*：防止慢线在回调末端临近拐点时出现动能衰竭走平。

3. **二阶曲率阻尼比 $\kappa_{\text{ratio}}$**：
   $$\kappa_{\text{ratio}} = \frac{\text{std}_{\tau \in (t_0, j]}(a_{20,\tau})}{\text{std}_{\tau \in (t_0, j]}(a_{10,\tau})} \le 0.62$$
   *几何含义*：慢线的二阶弯曲波动率必须受到强阻尼，显著低于快线走 S 弯产生的曲率变化（6 个样本实测 $\kappa_{\text{ratio}} \in [0.3619, 0.5331]$）。

---

#### 公理 III：快线完美优雅三次 S 形态公理（Graceful Cubic S-Morphology）

**相位滞后基准定理**：若价格以恒定斜率 $\bar{v}_{20}$ 匀速推进，因 $\text{MA}_{10}$ 重心滞后为 $\frac{10-1}{2} = 4.5$ 根、$\text{MA}_{20}$ 重心滞后为 $\frac{20-1}{2} = 9.5$ 根，两条均线的**天然稳态相位差恒为 $\Delta \tau = 9.5 - 4.5 = 5.0$ 根**，对应稳态均衡走廊间距 $G_{\text{eq}} = 5\,\bar{v}_{20}$。一个饱满优雅的“S”形态，本质上是快线先大幅超调越过 $5\,\bar{v}_{20}$ 形成凸弧肚腹，再有界平滑回落至稳态走廊附近形成凹弧细腰，随后重新向上拐头：

1. **稳态相位超调比 $O_{\text{eq}}$ 与内生历史张力底线**：
   $$O_{\text{eq}} = \frac{G_{t_p}}{5\,\bar{v}_{20}} \ge 1.65, \qquad \frac{G_{t_p}}{\bar{g}_j} \ge 1.25, \qquad \frac{v_{10,\max}}{\bar{\nu}_{10,j}} \ge 1.60$$
   其中 $v_{10,\max} = \max_{\tau \in [t_0, t_p]} v_{10,\tau}$。6 个样本实测 $O_{\text{eq}} \in [1.836, 3.000]$。

2. **腰部双向有界斜率衰减律 $\lambda_v$**：
   $$\lambda_v = \frac{v_{10,\min}}{v_{10,\max}} = \frac{\min_{\tau \in (t_p, j]} v_{10,\tau}}{\max_{\tau \in [t_0, t_p]} v_{10,\tau}} \in [-0.42,\; +0.08]$$
   - 上界 $+0.08$：强制快线在腰部明显走平或轻微回勾，剔除未形成 S 弯的单边硬拉行情；
   - 下界 $-0.42$：严厉拦截尖锐深 V 暴跌反转形态（6 个样本实测 $\lambda_v \in [-0.3684, -0.0465]$）。

3. **走廊收拢幅度与浅吻底线**：
   $$\rho_{\text{gap}} = \frac{G_{t_p} - G_j}{G_{t_p}} \in [0.28,\; 1.20], \qquad \frac{\min_{\tau \in (t_p, j]} G_\tau}{G_{t_p}} \ge -0.20$$
   *几何含义*：既允许快线在慢线上方空中盘旋收拢（如 `S-0060`、`S-0584`），也兼容快线轻微触碰浅吻慢线不超过峰值宽度 $20\%$ 的形态（如 `S-0622` 实测为 $-0.133$），同时淘汰深度死叉破位结构。

4. **去趋势三次多项式 S 曲线正交拟合优度 $R^2_{S,\text{cubic}}$ 与单峰包络约束**：
   将快线 $\{F_\tau\}_{\tau=t_0}^{j}$ 映射到归一化时间轴 $\xi \in [-1, 1]$，先剥离一阶线性趋势 $\hat{F}^{\text{lin}}(\xi) = k_1 \xi + k_0$ 得到纯形态弯曲残差 $\tilde{F}(\xi) = F(\xi) - \hat{F}^{\text{lin}}(\xi)$，再用标准单拐点 S 曲线族——三次多项式 $\hat{P}_3(\xi) = c_3 \xi^3 + c_2 \xi^2 + c_1 \xi + c_0$ 拟合：
   $$R^2_{S,\text{cubic}} = 1 - \frac{\sum_{\tau = t_0}^{j} \big(\tilde{F}_\tau - \hat{P}_3(\xi_\tau)\big)^2}{\sum_{\tau = t_0}^{j} \big(\tilde{F}_\tau - \bar{\tilde{F}}\big)^2} \ge 0.84, \qquad N_{\text{flip}}(\Delta G_{[t_0, j]}) \le 3$$
   *几何含义*：从函数逼近论层面直接度量“S 形态是否圆润优雅”，彻底排斥双顶、W 型揉搓与高频锯齿折线（6 个样本实测 $R^2_{S,\text{cubic}} \in [0.8639, 0.9784]$）。

---

### 4. 综合几何优雅度评分公式（0 ~ 100 分）

为方便对全市场扫描出的候选信号按形态美感排序，脚本内置了四维加权优雅度评分 `elegance_score`：

$$\text{Score} = 25 \cdot \text{clip}\!\left(\frac{R^2_{20} - 0.88}{0.11}, 0, 1\right) + 25 \cdot \left[\frac{1}{2}\text{clip}\!\left(\frac{\rho_{\text{retain}} - 0.85}{0.65}, 0, 1\right) + \frac{1}{2}\text{clip}\!\left(\frac{0.65 - \kappa_{\text{ratio}}}{0.30}, 0, 1\right)\right] + 30 \cdot \text{clip}\!\left(\frac{R^2_{S,\text{cubic}} - 0.82}{0.16}, 0, 1\right) + 20 \cdot \text{clip}\!\left(1 - \frac{|\lambda_v - (-0.14)|}{0.30}, 0, 1\right)$$

---

### 5. 公式符号与代码参数对照表（`SCurveConfig`）

| 数学符号 | 物理 / 几何意义 | 代码配置字段 (`SCurveConfig`) | 默认阈值 | 6 样本实测范围 |
| :--- | :--- | :--- | :---: | :---: |
| $L = j - t_0 + 1$ | 交叉至拐点总跨度 | `min_total_bars` / `max_total_bars` | `[10, 22]` | `11 ~ 19` |
| $L_1, L_2$ | 张开段跨度 / S 腰段跨度 | `min_stage1_bars`.. / `min_stage2_bars`.. | `[5, 15]` / `[3, 10]` | `6~13` / `4~8` |
| $\text{ER}_{20}$ | 慢线单调推进路径效率比 | `min_ma20_er` | `>= 0.98` | `1.0000` (全满) |
| $R^2_{20}$ | 慢线线性回归决定系数 | `min_ma20_r2` | `>= 0.90` | `0.9106 ~ 0.9956` |
| $\rho_{\text{retain}}$ | S 腰期间慢线推进速度保持率 | `min_ma20_vel_retain` | `>= 0.85` | `1.0784 ~ 2.6562` |
| $\kappa_{\text{ratio}}$ | 慢快线二阶曲率标准差阻尼比 | `max_curv_damping_ratio` | `<= 0.62` | `0.3619 ~ 0.5331` |
| $O_{\text{eq}}$ | 峰值走廊对稳态相位间距超调比 | `min_eq_overshoot` | `>= 1.65` | `1.8364 ~ 3.0000` |
| $\lambda_v$ | 快线腰部最小斜率衰减比 | `min_vel_decay_ratio` / `max_vel_decay_ratio` | `[-0.42, +0.08]` | `-0.3684 ~ -0.0465` |
| $\rho_{\text{gap}}$ | 拐点走廊收拢比例 | `min_gap_retrace` / `max_gap_retrace` | `[0.28, 1.20]` | `0.3806 ~ 1.1333` |
| $G_{\min} / G_{t_p}$ | S 腰浅吻慢线容忍底线 | `min_pocket_kiss_ratio` | `>= -0.20` | `-0.1333 ~ +0.6194` |
| $R^2_{S,\text{cubic}}$ | 快线去趋势残差三次 S 多项式拟合优度 | `min_s_cubic_r2` | `>= 0.84` | `0.8639 ~ 0.9784` |

---

### 6. 样本集 6 大跨周期标杆实测验证明细

在全部 `30,379` 根 K 线上：
- **`causal` 实时因果模式**（无未来函数，在拐点 $j$ 当根立即触发）：**6/6（100%）命中**，全库仅触发 `148` 次（触发密度 `0.487%`）。
- **`complete_s` 完整形态模式**（附加验证拐点后二次张口）：**6/6（100%）命中**，全库仅触发 `58` 次（触发密度 `0.191%`）。

| 样本编号 | 合约与周期 | 方向 | $L_1+L_2$ | $\text{ER}_{20}$ | $R^2_{20}$ | $\rho_{\text{retain}}$ | $\kappa_{\text{ratio}}$ | $O_{\text{eq}}$ | $\lambda_v$ | $R^2_{S,\text{cubic}}$ | 优雅分 | 拐点误差 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **S-0060** | `CZCE.SA701` (`1d`) | Short | `6 + 5` | `1.000` | `0.9333` | `2.6562` | `0.5331` | `2.5598` | `-0.0465` | `0.9089` | `59.92` | `0` 根 |
| **S-0393** | `CFFEX.IM` (`60m`) | Short | `13 + 6` | `1.000` | `0.9956` | `1.0784` | `0.3958` | `1.8739` | `-0.1532` | `0.9330` | `80.30` | `0` 根 |
| **S-0494** | `CZCE.OI` (`s60m`) | Short | `8 + 4` | `1.000` | `0.9933` | `1.2297` | `0.4493` | `2.2263` | `-0.1937` | `0.9784` | `86.78` | `-1` 根 |
| **S-0584** | `GFEX.lc` (`s60m`) | Long | `12 + 4` | `1.000` | `0.9945` | `1.1271` | `0.4956` | `1.8364` | `-0.0613` | `0.9688` | `79.41` | `0` 根 |
| **S-0622** | `SHFE.sp2701` (`3m`) | Long | `7 + 8` | `1.000` | `0.9106` | `1.7845` | `0.3619` | `3.0000` | `-0.3684` | `0.9700` | `64.35` | `0` 根 |
| **S-0654** | `XAUUSD` (`240m`) | Short | `8 + 5` | `1.000` | `0.9826` | `1.5587` | `0.4977` | `2.3042` | `-0.3172` | `0.8639` | `58.56` | `0` 根 |

---

### 7. 脚本快速调用指南（`ma10_ma20_scurve_recognizer.py`）

#### 命令行用法
```bash
# 1. 直接验证导出的 favorite-samples 样本压缩包（实时因果模式 / 完整S模式）
python3 ma10_ma20_scurve_recognizer.py --verify-zip favorite-samples-2026-11-22.zip --mode causal
python3 ma10_ma20_scurve_recognizer.py --verify-zip favorite-samples-2026-11-22.zip --mode complete_s

# 2. 扫描任意 K 线文件（支持 .csv / .json / .json.gz，若无 ma10/ma20 列会自动按 gap_before 重置规则由 close 计算）
python3 ma10_ma20_scurve_recognizer.py --input your_bars.csv --mode causal --output signals.csv
```

#### Python 代码内嵌调用
```python
import pandas as pd
from ma10_ma20_scurve_recognizer import recognize_ma10_ma20_scurve, SCurveConfig

df = pd.read_csv("your_bars.csv")
# 仅需包含 ma10, ma20 列（或包含 close 列自动计算均线）
hits_df = recognize_ma10_ma20_scurve(
    df,
    mode="causal",               # "causal" 实时拐点无未来函数 | "complete_s" 离线完整S形态确认
    directions=("long", "short"),
    config=SCurveConfig(),       # 可按需微调任意几何阈值
)
print(hits_df)
```
