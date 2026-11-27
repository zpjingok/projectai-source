# `midtrend_orbit_scurve` (`midtrend_fast_s_v1.py`) — 趋势中途轻装快 S 弯 + 好 K 入场算子说明书

> **规范遵循**：`D-68`（零魔数堆砌）· `D-72`（入场与背景/离场物理隔离，不在入场内硬编码出场）· `D-75`（纯连续 K 线棒序，零自然日历参数）· `D-77`（累计只增样本池）· `D-80`（带简明标识命名）。

## 1. 大白话：在看什么、什么时候会判错

- **在看什么**：当行情已经走出 `MA20-MA35`（及底层 `50/60`、`120/168`）趋势轨道、错过了初生盘整突破买点时，价格在强轨道内往往不会深跌回 `MA20` 做重型三线 S 弯（`Run 245` 证实重型 `IT3` 在成熟轨道中追到末浪衰竭 `-0.62R/-0.75R`），而是只贴着最前排的 **`MA5` 或 `MA10` 浅顿一下就拉出顺势实体好 K 继续推进**。本模块专门捕捉这两类轻装接力点：
  1. **`SMA5_GK`**：`MA5` 完成单线 `S2/S3 -> S4` 拐头确认 + 顺势实体好 K（覆盖急促脉冲推进中的浅回踩，如 `S-0506`、`S-0756` `11-18 14:15`）；
  2. **`SMA10_SYNC_GK`**：在极丝滑匀速滑行段（如 `S-0754` `MO 3m`、`S-0758` `sn 15m`），`MA5` 弯曲不足以触发 `S_MA5`，改由 `MA10` 完成 `S2/S3 -> S4` 拐头确认 + **前锋 `MA5` 同步同向（$u_5 > 0 \land G_{5,10} \ge -0.15\,\text{ATR}$，剔除 10 根前退窗假拐头）** + 顺势实体好 K。
- **什么时候会判错**：单靠快线微 S 弯无法区分“真轨道中继”与“横盘箱体内的随机阳线”，**严禁裸跑**，必须外挂四层轨道叠加背景（如 `ma2035_orbit_v2` 的 `T2/T3`）使用。

## 2. 完整数学公式与因果止损定义

设平移坐标 $o_0 = O - C_0,\; h_0 = H - C_0,\; l_0 = L - C_0,\; c_0 = C - C_0$，$\text{ATR}_{14} = \text{SMA}_{14}(\text{TR})$，极性 $\sigma \in \{+1, -1\}$：

1. **顺势实体好 K（`GoodK(j, p)`，与 `Run 245` 完全一致，零事后调参）**：
   $$\frac{\sigma(c_0[j] - o_0[j])}{\text{ATR}_{14}[j]} \ge 0.30, \qquad \frac{w_{\text{fwd}}^{(\sigma)}[j]}{\max(h_0[j] - l_0[j], 10^{-12})} \le 0.25, \qquad \sigma\big(c_0[j] - \text{SMA}_p[j]\big) > 0$$
   其中前向逆影线 $w_{\text{fwd}}^{(+1)} = h_0 - c_0$，$w_{\text{fwd}}^{(-1)} = c_0 - l_0$。
2. **双子触发器（对称共用同一组前锋 `GoodK(j, 5)` 与内轨边界，零新增魔数）**：
   - `SMA5_GK`：$\text{turn\_confirm}_5^{(\sigma)}[j] \land \text{GoodK}(j, 5) \land \sigma(\text{SMA}_5[j] - \text{SMA}_{20}[j]) > -0.10\,\text{ATR}_{14}[j]$；
   - `SMA10_SYNC_GK`：$\text{turn\_confirm}_{10}^{(\sigma)}[j] \land \text{GoodK}(j, 5) \land \sigma(\text{SMA}_5[j] - \text{SMA}_5[j-1]) > 0 \land \sigma(\text{SMA}_5[j] - \text{SMA}_{20}[j]) > -0.10\,\text{ATR}_{14}[j]$。
3. **因果微回调极值初始止损（`resolve_midtrend_stop`）**：
   锚定于单线 S 弯 `S1 -> S2` 减速起点 $i_{\max}[j]$ 并限制在局部停顿窗 $j_0 = \min\big(j - 1,\; \max(0, j - 7, i_{\max}[j])\big)$（防止陡峭趋势中回溯 `13` 根跨上前一瀑布段虚大止损），极值外加 `1 tick`：
   $$\text{SL}^{(+1)} = \min_{k \in [j_0, j]} L_k - \text{tick}, \qquad \text{SL}^{(-1)} = \max_{k \in [j_0, j]} H_k + \text{tick}, \qquad R_0 = |C_j - \text{SL}| \in [8\,\text{tick},\; 3.5\,\text{ATR}_{14}(j)]$$
