# `twin_ma_floor_fsm`（双均线细长趋势托底同构状态机与单线载体可插拔挂载 · `v1`）

> 归属：`quant_lib/regimes/twin_ma_floor_fsm/v1.py`  
> 对照吸收来源：只读参考 `/Users/zpjing/Downloads/ma35_50_60_regime_fsm_codex_bundle`、库内既有 [`ma355060_orbit_fsm/v1.py`](../ma355060_orbit_fsm/v1.py) 与 [`ma5060_dynamic_support/v1.py`](../ma5060_dynamic_support/v1.py)，并复用 [`ma_primitives/`](../ma_primitives/__init__.py) 与 [`single_ma_s_fsm/v1.py`](../single_ma_s_fsm/v1.py)。  
> 硬约束：纯 `stdlib + numpy`、连续 OHLC 棒序（`D-75` 零自然日历参数）、严格因果（仅依赖 $\le t$ 已收盘 K 线）、精确仿射镜像（$P'=K-P$）与正比例缩放（$P'=\lambda P$）零误差。

---

## 一、 为什么要把 `(35, 50, 60)` 拆成「`50/60` 细长托底底座 + `35` 单线挂载」并与 `60/120`、`120/168` 同构？

1. **旧版 `ma355060_orbit_fsm/v1` 的耦合误杀痛点**：
   - 旧模型将 `(35, 50, 60)` 死锁在单一不等式 $G(35,50) > G(50,60) > 0$ 与 $Z_{35} \ge 0.55$ 内。
   - 在真实**托底行情**（如烧碱 `KQ.i@CZCE.SH` `30m/s30m` `2026-03-03 10:45 ~ 2026-03-05 09:00` 及 `MO2612-C-6000 1m` `2026-11-27 10:09 ~ 13:25`）中，当 K 线回踩均线带寻找支撑时，上层 `MA35` 必然放缓承接回踩（出现 $G(35,50) \le G(50,60)$ 或 $Z_{35} < 0.55$），而下层 `50/60`（及 `60/120`、`120/168`）仍在平稳抬升托底——旧模型恰恰在最佳回踩托底区 `100%` 断轨归零（烧碱 `22` 根命中 `0` 根）。
2. **跨刻度原始 ATR 间距严重失衡（为什么直接套用参数到 `60/120`、`120/168` 会失效）**：
   - 在恒定线性趋势漂移 $v$ 下，任意双均线 $(p_a, p_b)$（$p_a < p_b$）的稳态间距恒为 $\text{SMA}_{p_a} - \text{SMA}_{p_b} = \frac{p_b - p_a}{2} v$。
   - 定义与布朗斜率 $\sqrt{u_a u_b}$ 完全同量纲的**固有几何力臂系数**：
     $$\kappa_{ab} = \frac{p_b - p_a}{2\,(p_a p_b)^{1/4}} \implies \widetilde{G}_{ab}^* = \frac{G_{ab}^*}{\kappa_{ab}} = (p_a p_b)^{1/4}\frac{v}{\text{ATR}} \equiv \sqrt{u_a^*\,u_b^*}$$
   - 三组核心慢线对的固有力臂相差高达 **$4.82$ 倍**：
     - **`(50, 60)`**：$\kappa_{50,60} = \frac{10}{2(3000)^{1/4}} \approx \mathbf{0.6756}$（天然极细窄双线丝带）；
     - **`(60, 120)`**：$\kappa_{60,120} = \frac{60}{2(7200)^{1/4}} \approx \mathbf{3.2568}$（同布朗趋势信噪比下开口为 `50/60` 的 **$4.82\times$**）；
     - **`(120, 168)`**：$\kappa_{120,168} = \frac{48}{2(20160)^{1/4}} \approx \mathbf{2.0141}$（同布朗趋势信噪比下开口为 `50/60` 的 **$2.98\times$**）。
   - 用 $\kappa_{ab}$ 对原始 ATR 间距做同构归一化后，任意慢线对在线性稳态趋势中精确满足恒等式 $\widetilde{G}_{ab}^* \equiv \sqrt{u_a^* u_b^*}$，实现**零特定周期魔数的严格数学同构**。

---

## 二、 完整数学公式与变量定义

设原点偏移价 $c_0[t]=C_t-C_0,\; h_0[t]=H_t-C_0,\; l_0[t]=L_t-C_0$，因果波幅 $\text{ATR}_t = \text{SMA}_{14}(\text{TR}_t)$，方向符号 $\sigma \in \{+1, -1\}$，双慢线周期 $(p_a, p_b)$（几何均值 $\bar{p}=\sqrt{p_a p_b}$）：

- **尺度自适应步长与窗口**（全部与 $p_a, \bar{p}$ 成正比，零固定死常数）：
  $$h_{ab} = \max(3, \lfloor 0.10\bar{p} \rfloor), \quad w_{ab} = \max(5, \lfloor 0.10 p_a \rfloor), \quad L_{\text{sup}} = \max(12, \lfloor 0.40 p_a \rfloor), \quad L_{\text{ign}} = \max(6, \lfloor 0.16 p_a \rfloor)$$
- **同构力臂间距与开口变化率**：
  $$G_{ab}^{(\sigma)}(t) = \sigma\frac{\text{SMA}_{p_a}(t) - \text{SMA}_{p_b}(t)}{\text{ATR}_t}, \qquad \widetilde{G}_{ab}^{(\sigma)}(t) = \frac{G_{ab}^{(\sigma)}(t)}{\kappa_{ab}}, \qquad \Delta\widetilde{G}_{ab}^{(\sigma)}(t) = \widetilde{G}_{ab}^{(\sigma)}(t) - \widetilde{G}_{ab}^{(\sigma)}(t - h_{ab})$$
- **布朗尺度 `SMA` 斜率与去退窗 `EMA` 真实推力斜率**：
  $$u_p^{(\sigma)}(t) = \sigma\sqrt{p}\frac{\text{SMA}_p(t) - \text{SMA}_p(t - h_{ab})}{h_{ab}\cdot \text{ATR}_t}, \qquad u_{ep}^{(\sigma)}(t) = \sigma\sqrt{p}\frac{\text{EMA}_p(t) - \text{EMA}_p(t - h_{ab})}{h_{ab}\cdot \text{ATR}_t}$$
- **单侧托底驻留率（根治横盘箱体 `SMA` 退窗伪斜率误报）**：
  令双线顶边 $M_{\text{top}}^{(\sigma)}(t)=\max(\sigma\text{SMA}_{p_a},\sigma\text{SMA}_{p_b})$、底锚 $M_{\text{bot}}^{(\sigma)}(t)=\min(\sigma\text{SMA}_{p_a},\sigma\text{SMA}_{p_b})$，极值点 $s_{\text{ext}}[t]=l_0[t]$（多）或 $-h_0[t]$（空）：
  $$d_{\text{top}}^{(\sigma)}(t) = \frac{\sigma c_0[t] - M_{\text{top}}^{(\sigma)}(t)}{\text{ATR}_t}, \qquad d_{\text{bot}}^{(\sigma)}(t) = \frac{\sigma c_0[t] - M_{\text{bot}}^{(\sigma)}(t)}{\text{ATR}_t}, \qquad d_{\text{wick}}^{(\sigma)}(t) = \frac{s_{\text{ext}}[t] - M_{\text{top}}^{(\sigma)}(t)}{\text{ATR}_t}$$
  $$\eta_{\text{sup}}^{(\sigma)}(t) = \frac{1}{L_{\text{sup}}}\sum_{\tau=t-L_{\text{sup}}+1}^{t}\mathbb{I}[\sigma c_0[\tau] > M_{\text{bot}}^{(\sigma)}(\tau)], \qquad \eta_{\text{ign}}^{(\sigma)}(t) = \frac{1}{L_{\text{ign}}}\sum_{\tau=t-L_{\text{ign}}+1}^{t}\mathbb{I}[\sigma c_0[\tau] > M_{\text{top}}^{(\sigma)}(\tau)]$$

---

## 三、 三种预设计数学刻画（`FLOOR_FORMULATIONS` · Layer 1）

全部采用连续 `CONFIRM_BARS = 2` 根迟滞确认，输出 4 互斥主状态 `{S0_IDLE(0), S1_TURN_FLOOR(1), S2_CRUISE_FLOOR(2), S4_LATE_FADE(4)}` 及贴底回踩标记 `cushion_touch`（近 5 根存在 $d_{\text{wick}} \le 1.00 \land d_{\text{bot}} > 0$）：

1. **`F1_IsoLever_EchoFreeFloor`（同构力臂 + 无退窗 `EMA` 双确认单侧托底 · 默认主刻画）**：
   - **`S1_TURN_FLOOR`（细窄粘合初拐托底）**：$\widetilde{G}_{ab}\in[-0.35, 0.45] \land \Delta\widetilde{G}_{ab} > 0.01 \land \eta_{\text{ign}}\ge 0.85 \land u_a\ge 0.12 \land u_b\ge 0.02 \land u_{ea}\ge 0.20 \land u_{eb}\ge 0.08 \land 0 < d_{\text{top}} \le 3.20$；
   - **`S2_CRUISE_FLOOR`（细长稳态托底巡航）**：
     - 进入：$\widetilde{G}_{ab} > 0 \land \eta_{\text{sup}}\ge 0.85 \land u_a\ge 0.28 \land u_b\ge 0.18 \land u_{ea}\ge 0.22 \land u_{eb}\ge 0.12 \land d_{\text{top}} > 0$；
     - 保持：$\widetilde{G}_{ab} > 0 \land \eta_{\text{sup}}\ge 0.75 \land u_a > 0.05 \land u_b > 0.05 \land u_{ea} > 0 \land \big(d_{\text{top}} > 0 \lor (\Delta\widetilde{G}_{ab}\ge -0.02 \land d_{\text{bot}} > 0)\big)$；
   - **`S4_LATE_FADE`（高位失速收口预警）**：$\widetilde{G}_{ab} > 0.08 \land \big(u_{ea}\le 0 \lor (\Delta\widetilde{G}_{ab} < -0.04 \land d_{\text{top}}\le 0)\big)$。
2. **`F2_SlenderTube_ZeroBraid`（纯 `SMA` 细长管道直线度 + 零麻花交叉 + 平价扣抵对照）**：
   - 要求 $L_{\text{sup}}$ 窗内双线交叉次数 `cross_cnt <= 1`、均线路径效率比 $E_a \ge 0.80, E_b \ge 0.75$ 且历史扣抵 $\widehat{Z}_a, \widehat{Z}_b > 0$。用于检验纯轨迹几何防震荡能力与刚拐头时的滞后代价。
3. **`F3_EquilibriumDamping_Floor`（二阶平衡开口阻尼比 $\widetilde{G}_{ab} \text{ vs } u_{ea}$ 对照）**：
   - 利用稳态恒等式 $\widetilde{G}_{ab}^* = u^*$，当“实际开口 $\widetilde{G}_{ab}$ 超过瞬时动量平衡开口 $1.60\max(u_{ea},0)+0.25$ 且 $\Delta\widetilde{G}_{ab} < -0.02$”时，在无需第 3 根均线的前提下提前剥离空心虚胖顶部。

---

## 四、 可插拔单线载体挂载（Layer 2）与三级同构级联（Layer 3）

1. **单线载体挂载 (`mount_single_ma_carrier`)**：
   - 默认同构配对：`(50, 60) <- MA35`、`(60, 120) <- MA35`（支持切换 `MA50`）、`(120, 168) <- MA60`（支持任意 $3 \le p_c < p_a$）。
   - 4 档解耦状态：
     - `C0_UNMOUNTED`：底座未激活或载体线跌穿慢线反压；
     - `C1_LINE_OR_ARC`：底座托底激活 + 载体单线顺排（$G_{c,a}>0$）且命中 `ma_primitives` 的 `LINE / ARC_TO_LINE / REV_ARC`；
     - `C2_CUSHION_HOLD`：底座托底激活 + 载体单线在慢线上方承受回踩缓冲（$G_{c,a} > -0.05 \land \bar{u}_c \ge -0.05$，**不断轨**）；
     - `C3_S_TURN_CONFIRM`：底座托底激活 + 载体单线近 2 根内触发 `single_ma_s_fsm/v1` `S4_TURN_CONFIRM`。
2. **三级同构级联 (`evaluate_isomorphic_cascade`)**：
   - 同步评估 `(50, 60)`、`(60, 120)`、`(120, 168)`：拆分为 `Cascade_2Plus_Resonant`（$\ge 2$ 档顺向共振且零逆向慢底）、`Cascade_Single_NoOpp`、`Cascade_LocalFloor_CounterMacro`（局部 `50/60` 起步而 `120/168` 仍逆压）、`Cascade_StrongCounterFloor`（$\ge 2$ 档逆向慢线压顶）与 `Cascade_LateFade`。
