# `ma102035_rel_5060_accel_fsm`（`ma102035_rel_5060_accel_v1.py`）— `10-20-35` 相对 `50/60` 无奇点角差与加速分级状态机公式说明

> 归属：`quant_lib/regimes/ma102035_rel_5060_accel_fsm/ma102035_rel_5060_accel_v1.py`  
> 规范遵循：`D-68`（三组竞争刻画零魔数堆砌）· `D-72`（纯状态机不硬绑入场/离场）· `D-75`（纯连续 K 线棒序 OHLC + `SMA`，零日历参数）· `D-77`（累计样本池）· `D-78`（四道闸门硬刹车）· `D-80`（简明标识命名）。

## 1. 大白话含义（看什么 · 怎么算 · 什么时候会错）
- **在看什么**：在 `50/60` 慢轨托底且 `10-20` 顺排上推时，专门衡量中前层 `10-20-35` **相对 `50/60` 慢轨的斜率加速关系**——把同一条趋势里的不同时刻分成 4 个清晰物理档位：`ACC1` 减速贴回慢轨、`ACC2` 温和匀速平行、`ACC3` 脱离慢轨的加速度起爆扇形、`ACC4` 极端陡峭超伸过热。
- **为什么不用“裸除 `MA50` 斜率”**：当 `50/60` 刚走平抬头时 $s_{50} \approx 0$，裸比值 $s_{10}/s_{50}$ 会发生零分母爆炸（例如 `S-0792` 启动前曾跳到 `+130x`）。本模块用**无奇点 5 棒 ATR 位移的反正切角差** $\Delta\theta_p = \arctan(v_p) - \arctan(v_{5060}) \in (-180^\circ, 180^\circ)$ 与**线性速度差分** $\delta_p = v_p - v_{5060}$ 彻底消除奇点。
- **什么时候会判错（已知边界）**：
  1. 在成熟匀速线性趋势中，各均线原始斜率相等（$v_{10} = v_{20} = v_{5060}$），角差自然归零落入 `ACC2/ACC1`——所以 `ACC3` 刻画的是**「脱离慢轨的加速度起爆段」**，不是所有趋势段。
  2. 单根突发消息暴拉可能把 `5` 棒位移瞬间拉入 `ACC4_CLIMAX_OVERSTEEP`，其后究竟是高动量延续还是过热回吐，须由 Gate 2 全市场数据实证裁决。

---

## 2. 严格数学定义（原点平移 · 纯 `SMA` · 严格因果与仿射/缩放不变）

令原点平移价 $h_0(t)=H_t-C_0,\; l_0(t)=L_t-C_0,\; c_0(t)=C_t-C_0$，因果 $\text{ATR}_{14}(t) = \text{SMA}_{14}(\text{TR}_t)$，极性 $\sigma \in \{+1, -1\}$，对 $p \in \{10, 20, 35, 50, 60\}$ 定义 5 棒无量纲位移速度与层间距离：
$$v_p^{(\sigma)}(t) = \sigma\frac{\text{SMA}_p(t) - \text{SMA}_p(t-5)}{\text{ATR}_{14}(t)}, \qquad v_{5060}^{(\sigma)}(t) = \frac{1}{2}\big(v_{50}^{(\sigma)}(t) + v_{60}^{(\sigma)}(t)\big)$$
$$g_{a,b}^{(\sigma)}(t) = \sigma\frac{\text{SMA}_a(t)-\text{SMA}_b(t)}{\text{ATR}_{14}(t)}, \qquad d_{C,20}^{(\sigma)}(t) = \sigma\frac{c_0(t)-\text{SMA}_{20}(t)}{\text{ATR}_{14}(t)}, \qquad d_{20,5060}^{(\sigma)}(t) = \sigma\frac{\text{SMA}_{20}(t)-\tfrac{1}{2}(\text{SMA}_{50}(t)+\text{SMA}_{60}(t))}{\text{ATR}_{14}(t)}$$

有界斜率角（单位：度）与跨层角差、线性速度差：
$$\theta_p(t) = \frac{180}{\pi}\arctan\!\big(v_p^{(\sigma)}(t)\big) \in (-90^\circ, 90^\circ), \qquad \Delta\theta_p(t) = \theta_p(t) - \theta_{5060}(t), \qquad \delta_p(t) = v_p^{(\sigma)}(t) - v_{5060}^{(\sigma)}(t)$$

### 三种竞争数学刻画（`D-68`）与五互斥状态（`ACC0..ACC4`）
1. **`ACC_F1_AngleDiff_Bounded`（有界角差 · 允许 `50/60` 微吻 `-0.15A` · 主刻画）**：
   - 基础激活：`Base` $\iff v_{50}>0 \land v_{60}>0 \land g_{50,60} \ge -0.15 \land g_{10,20}>0 \land v_{10}>0 \land v_{20}>0 \land d_{C,20}>0$；否则 `ACC0_IDLE (0)`。
   - `ACC1_DECEL_CONVERGE (1)`：`Base` $\land (\Delta\theta_{10} \le 0 \lor \Delta\theta_{20} \le 0)$；
   - `ACC4_CLIMAX_OVERSTEEP (4)`：`Base` $\land \Delta\theta_{10}>0 \land \Delta\theta_{20}>0 \land (\Delta\theta_{10} \ge 55^\circ \lor d_{20,5060} > 4.5)$；
   - `ACC3_LAUNCH_FAN (3)`：`Base` $\land \neg\text{ACC4} \land (\Delta\theta_{10} > \Delta\theta_{20}) \land (\Delta\theta_{10} \ge 20^\circ) \land (\Delta\theta_{20} \ge 6^\circ)$；
   - `ACC2_STEADY_CRUISE (2)`：其余 `Base` $\land \Delta\theta_{10}>0 \land \Delta\theta_{20}>0$。
2. **`ACC_F2_DiffVelocity_Linear`（无奇点线性速度差分对照）**：
   - 相同 `Base`，以 $\delta_{10} > \delta_{20} \land \delta_{10} \ge 0.50 \land \delta_{20} \ge 0.15$ 定义 `ACC3`，$\delta_{10} \ge 2.50 \lor d_{20,5060} > 4.5$ 定义 `ACC4`。
3. **`ACC_F3_AnglePlus35Relay_StrictFloor`（严格 `50>60` + `MA35` 顺推对照）**：
   - 与 `F1` 同角差阈值，但 `Base` 收紧为严格 $g_{50,60} > 0 \land g_{20,35} > 0 \land v_{35} > 0$（消融检验微吻容忍与 `MA35` 门槛的净效应）。
