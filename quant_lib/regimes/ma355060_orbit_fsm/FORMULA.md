# `ma355060_orbit_fsm`（MA 35-50/60 趋势轨道与初生试错双阶段状态机 · `v1`）

> 归属：`quant_lib/regimes/ma355060_orbit_fsm/v1.py` · 来源：`STR-V2-0015`（`ma35_50_60_regime_fsm_codex_bundle.zip` 审查吸收与修复版）。  
> 硬约束：纯 `stdlib + numpy`、连续 OHLC 棒序（`D-75` 无日历时间参数）、严格因果（仅依赖 $\le t$ 已收盘数据）、精确仿射镜像（$P'=K-P$）与正比例缩放（$\lambda P$）不变。

---

## 一、 核心物理机理（为什么是本级别 `SMA(35, 50, 60)`）

1. **纯 SMA 三线稳态间距恒等式（天然二阶曲率干涉仪）**：  
   当价格以恒定斜率 $v$ 稳态推进时，两条纯 SMA 的理论垂直间距为 $G^*(N_1, N_2) = \frac{N_2 - N_1}{2} v$。对 `(35, 50, 60)`：
   $$\rho_G^* = \frac{G^*(35, 50)}{G^*(50, 60)} = \frac{50 - 35}{60 - 50} = \frac{15}{10} = 1.50$$
   - 加速段（$a > 0$）：快臂先拉开，$\rho_G(t) > 1.50$；
   - 圆弧失速段（$a < 0$）：`MA35` 尚未死叉 `MA50`，$\rho_G(t)$ 就已提前跌破 $1.0$（即 $G_{35,50} \le G_{50,60}$），瞬间触发退出稳态轨道并同步封死顶部死猫跳重入初生试错态。
2. **等效性**：时间级别放大 2 倍时的 `SMA(20, 35)` 等价于本级别 `SMA(40, 70)`，但跨周期闭合存在第 2 根确认延迟且缺少中间基准线 `MA50`，导致 `State A` 延后且趋势末端退出大幅滞后。因此本模块直接运行于本级别连续完成 K 线棒序，小均线 `MA5/10/20` 在 `State B` 成立后作回踩触发器。

---

## 二、 数学公式与变量定义

设当前收盘下标为 $t$，原点偏移价格 $c_0[t] = C_t - C_0,\; h_0[t] = H_t - C_0,\; l_0[t] = L_t - C_0$，方向极性算子 $\sigma \in \{+1, -1\}$，均线组 $(N_1, N_2, N_3) = (35, 50, 60)$：

1. **严格因果真实波幅基准 $\text{ATR}_t$**（14 周期简单均值，无 `min_periods` 放宽与向后回填）：
   $$\text{TR}_t = \max\big(h_0[t] - l_0[t],\; |h_0[t] - c_0[t-1]|,\; |l_0[t] - c_0[t-1]|\big), \qquad \text{ATR}_t = \frac{1}{14}\sum_{i=0}^{13}\text{TR}_{t-i}$$
2. **布朗尺度归一化斜率 $Z_N^{(\sigma)}(t)$**（差分步长 $k=3$）：
   $$v_N^{(\sigma)}(t) = \sigma \cdot \frac{\text{MA}_N(t) - \text{MA}_N(t-3)}{3 \cdot \text{ATR}_t}, \qquad Z_N^{(\sigma)}(t) = \sqrt{N} \cdot v_N^{(\sigma)}(t)$$
   - 白话：乘以 $\sqrt{N}$ 后，不同周期均线的斜率对齐到同一随机游走信噪比标尺。
3. **严格因果 5 根平价扣抵通畅度 $\widehat{Z}_N^{(\sigma)}(t)$**（扣抵窗口 $w=5$）：
   $$\widehat{Z}_N^{(\sigma)}(t) = \sigma \cdot \frac{c_0[t] - \frac{1}{5}\sum_{m=1}^{5} c_0[t - N + m]}{\sqrt{N} \cdot \text{ATR}_t}$$
   - 白话：假设未来 5 根收盘维持在当前价不动，均线是否仍会被滑出窗口的历史极值自动推开。当 $N_1 > 5$（默认 $35$）时，最晚参与扣抵的棒为 $t - 30 < t$，100% 因果。
4. **有序间距、均线簇缠绕总带宽与防追高乖离率**：
   $$G_{12}^{(\sigma)}(t) = \sigma \cdot \frac{\text{MA}_{N_1}(t) - \text{MA}_{N_2}(t)}{\text{ATR}_t}, \qquad G_{23}^{(\sigma)}(t) = \sigma \cdot \frac{\text{MA}_{N_2}(t) - \text{MA}_{N_3}(t)}{\text{ATR}_t}$$
   $$W(t) = \frac{\max(\text{MA}_{N_1}, \text{MA}_{N_2}, \text{MA}_{N_3}) - \min(\text{MA}_{N_1}, \text{MA}_{N_2}, \text{MA}_{N_3})}{\text{ATR}_t}, \qquad B_{N_1}^{(\sigma)}(t) = \sigma \cdot \frac{c_0[t] - \text{MA}_{N_1}(t)}{\text{ATR}_t}$$

---

## 三、 5 个无量纲核心参数（`RegimeParams`）

| 参数 | 默认值 | 白话物理含义 | 作用状态 |
|---|---:|---|---|
| `z_ign` | `0.40` | 初生期快线最小布朗推进斜率（兼做稳态慢线斜率下限） | State A / B |
| `z_cruise` | `0.55` | 稳态锁轨期 `MA35` 与 `MA50` 最小布朗推进斜率 | State B |
| `z_ded` | `0.25` | 初生期 `MA35` 与 `MA50` 未来 5 根平价扣抵通畅度下限 | State A |
| `coil_max` | `1.00` | 初生期三线簇最大粘合总带宽上限（$\le 1.0\text{ ATR}$） | State A |
| `bias_max` | `3.00` | 初生期收盘相对 `MA35` 最大乖离上限（拦截 V 转暴拉脉冲追高） | State A |

---

## 四、 双阶段迟滞状态机与已修复漏洞

定义非顶部衰减条件：
$$\mathcal{D}_{\text{fresh}}^{(\sigma)}(t) \iff \big(G_{12}^{(\sigma)} \le 0 \;\lor\; G_{23}^{(\sigma)} \le 0 \;\lor\; G_{12}^{(\sigma)} > G_{23}^{(\sigma)}\big)$$

- **State A 进入判据 $\mathcal{I}_{\text{enter}}^{(\sigma)}(t)$**（连续 `CONFIRM_BARS = 2` 根成立进入）：
  $\mathcal{D}_{\text{fresh}}^{(\sigma)} \land \widehat{Z}_{35} \ge z_{\text{ded}} \land \widehat{Z}_{50} \ge z_{\text{ded}} \land \widehat{Z}_{60} > 0 \land Z_{35} \ge z_{\text{ign}} \land v_{35} > v_{50} > 0 \land v_{60} \ge 0 \land W \le \text{coil}_{\max} \land 0 < B_{35} \le \text{bias}_{\max} \land \sigma(C_t - \text{MA}_{50}(t)) > 0$
- **State A 维持判据 $\mathcal{I}_{\text{hold}}^{(\sigma)}(t)$**：
  $\mathcal{D}_{\text{fresh}}^{(\sigma)} \land \widehat{Z}_{35} > 0 \land \widehat{Z}_{50} > 0 \land \widehat{Z}_{60} \ge 0 \land v_{35} > 0 \land v_{50} > 0 \land v_{60} \ge 0 \land \sigma(C_t - \text{MA}_{50}(t)) > 0 \land B_{35} \le \text{bias}_{\max}$
- **State B 进入判据 $\mathcal{C}_{\text{enter}}^{(\sigma)}(t)$**（连续 `CONFIRM_BARS = 2` 根成立进入）：
  $G_{12} > G_{23} > 0 \land Z_{35} \ge z_{\text{cruise}} \land Z_{50} \ge z_{\text{cruise}} \land Z_{60} \ge z_{\text{ign}} \land \sigma(C_t - \text{MA}_{50}(t)) > 0$
- **State B 维持判据 $\mathcal{C}_{\text{hold}}^{(\sigma)}(t)$**：
  $G_{12} > G_{23} > 0 \land v_{35} > 0 \land v_{50} > 0 \land v_{60} > 0 \land \sigma(C_t - \text{MA}_{50}(t)) > 0$

### 吸纳时修复的原稿缺陷
1. **`IDLE` 态连续计数抢占漏洞**：原稿 `if cruise_enter: a_streak=0 elif ign_enter: a_streak+=1` 会被单根同时满足 `cruise_enter & ign_enter` 的加速棒清零 `a_streak`（在 `S-0700/S-0702` `bar 1660..1668` 吞掉整段 `9` 根小时线 `State A`）。现改为 `a_streak` 与 `b_streak` 独立计数后再裁决升级。
2. **`State A` 单棒绕过 `ign_hold` 漏洞**：原稿在 `State A` 内遇到单根 `cruise_enter` (`b_streak == 1`) 时未检查 `ign_hold`，即使 `bias > 3.00` 仍强留 `State A` 1 根。现改为未升满 2 根确认 `State B` 时同步校验 `ign_hold`，不满足即回落 `Idle` 并保留 `b_streak`。
3. **浮点消去漂移与依赖剥离**：移除 `pandas` 与 `ATR` `min_periods=5` 误差，统一以 `c - c[0]` 原点偏移 + `sliding_window_view` 计算，`P' = K - P` 在 $K = 10^9$ 下精确 `0` 误差。
4. **移除不可靠索引取整重采样**：按主结论锁定本级别连续棒序（`D-75`），避免滚动窗口下标奇偶翻转破坏因果一致性。

---

## 五、 与已有 `regimes/` 模块的关系

- **`ma355060_conduction`**：在固定 `10K` 窗口测 `sv35 > sv50 > sv60`、路径效率比 `ER` 和防单棒脉冲，输出只读仓位参考权重；
- **`ma5060_dynamic_support`**：看形态窗 `[t0, j]` 内 `MA50/60` 拖底演化与回踩空间位置；
- **`ma355060_orbit_fsm`（本模块）**：以因果迟滞双阶段状态机划分 **初生试错态 `A_Ignition`**（含 5 根平价扣抵通畅度、粘合带宽度与防暴拉乖离上限）与 **稳态曲率阻尼轨道 `B_Cruise`**（$G_{35,50} > G_{50,60} > 0$），在趋势加速段锁定轨道、在圆弧减速期于死叉前退出。

**适用边界与常见失效/滞后场景**：
- 暴力 V 转脉冲（如 `S-0688 / S-0698 / S-0709`）因 `bias > 3.00 ATR` 会主动拦截 `A_Ignition`，待回踩降乖离后直接进入 `B_Cruise`；
- 中途出现单根收盘跌破 `MA50` 或短时减速洗盘（如 `S-0700` 回踩穿 `MA50`）会触发 `B_Cruise` 退出并在重新满足条件后重入。

---

## 六、 `STR-V2-0015` 10 快照（11 段正样本 + 9 段前置震荡）实测汇总

| 样本段 ID | 品种 | 周期 | 方向 | State A 滞后 | State B 滞后 | A 领先 B | 入轨连续覆盖 | 退出滞后 (`ov1`) | 前置震荡 (A / B 误报) |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| `S-0436` | `SHFE.ni` | `10m` | 空 | `+28b` | `+34b` | `+6b` | `100.0%` | `+10b` | `75b`: `1(10b)` / `0(0b)` |
| `S-0688` | `DCE.jm` | `s60m` | 多 | 拦截(`bias`) | `+24b` | `-` | `100.0%` | `+13b` | `75b`: `2(10b)` / `0(0b)` |
| `S-0694` | `CZCE.SH` | `s120m` | 空 | `+15b` | `+30b` | `+15b` | `100.0%` | `+19b` | `60b`: `1(18b)` / `0(0b)` |
| `S-0696_Ep1` | `GFEX.lc` | `15m` | 多 | `+7b` | `+17b` | `+10b` | `100.0%` | `+11b` | `75b`: `0(0b)` / `0(0b)` |
| `S-0696_Ep2` | `GFEX.lc` | `15m` | 多 | 二浪直入 B | `+7b` | `-` | `100.0%` | `+20b` | 浪间旗形 `19b` |
| `S-0698` | `DCE.p` | `15m` | 空 | 拦截(`bias`) | `+33b` | `-` | `94.05%` | `-5b` | `75b`: `1(6b)` / `1(14b)` |
| `S-0700` | `DCE.p` | `s60m` | 空 | `+15b` | `+25b` | `+10b` | `82.61%` | `+9b` | `60b`: `0(0b)` / `0(0b)` |
| `S-0702` | `DCE.p` | `s60m` | 多 | `+19b` | `+25b` | `+6b` | `100.0%` | `+16b` | `75b`: `0(0b)` / `0(0b)` |
| `S-0705` | `DCE.p` | `s60m` | 多 | `+15b` | `+23b` | `+8b` | `100.0%` | `+9b` | 同批补测第 10 快照 |
| `S-0707` | `SHFE.sp` | `s60m` | 空 | `+29b` | `+40b` | `+11b` | `100.0%` | `+5b` | `75b`: `3(18b)` / `0(0b)` |
| `S-0709` | `DCE.jm` | `s60m` | 多 | 拦截(`bias`) | `+27b` | `-` | `100.0%` | `+8b` | `75b`: `2(10b)` / `0(0b)` |
