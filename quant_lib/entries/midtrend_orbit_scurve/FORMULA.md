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

---

## 3. `rail_touch_goodk_v1.py` — 轻量贴轨口袋 / 双 K 停顿反包好 K 入场算子（解决首波浅回踩漏单与 `FastS` 滞后）

### 3.1 大白话：为什么需要它、在看什么
- **物理痛点**：`Run 250` 揭示在初成轨 `CS3_Early_T1` 与 `60-120` 承接桥阶段，强趋势回调往往只有 `1~2` 根阴线/十字星贴近 `MA5/MA10/MA20`（如碳酸锂 `15m 2025-10-16 14:45`、锡期权 `3m 22:51/23:00/23:12`、`MO 3m 10:30/10:48`、中证1000 `1m 09:32/09:44`），期间 `MA5` 与 `MA10` 全程保持正斜率单调上行，**根本不会走出 `S2->S3->S4` 的均线负斜率拐弯**——等 `MA5` 真弯下来往往已是 `5~12` 根后的强弩之末（如 `SN_P 3m 00:03` 顶部止损）。
- **三种零补丁竞争数学刻画（`RTG_FORMULATIONS`，统一用抗 `F-14` 峰值退窗回声载体条件 $\sigma\Delta\text{SMA}_{20}>0 \land \sigma\Delta\text{SMA}_{35}>0 \land (\sigma\Delta\text{SMA}_5>0 \lor \sigma\Delta\text{SMA}_{10}>0)$）**：
  1. **`F1_RailPocket_Reclaim_GoodK`（贴轨口袋回踩重夺好 K）**：`MA10 > MA20` 且抗回声载体成立，近 3 根极值回踩触及 `MA10 + 0.35 ATR` 以内的轨道口袋但未跌穿 `MA35 - 0.35 ATR`，经前 2 棒内停顿或当棒微扫低点后，当根拉出 `实体 >= 0.30 ATR, P_dir >= 0.75` 的顺势好 K 收上 `MA5 & MA10`（距 `MA20 <= 2.50 ATR` 不追高）。
  2. **`F2_TwoBar_PauseReclaim_OnRail`（双 K 停顿反包 / 刺破前低深收回）**：抗回声载体成立且 `MA5 > MA20`（或 `MA10 > MA20`），近 3 根守住 `MA20 - 0.25 ATR`；满足 **① 前棒逆势/十字星停顿（$\le 0.08\,\text{ATR}$）且当棒收盘吞没前棒实体顶**，或 **② 当棒刺破前棒逆向极值后强力收回（$\sigma(C_j - C_{j-1}) \ge 0.35\,\text{ATR}$）**，且当根 `实体 >= 0.25 ATR`、双 K 箱体锁定率 $P_{\text{box}}(j-1, j, \sigma) \ge 2/3$（顺影 $\le 0.35$）并收在 `MA5, MA10, MA20` 之上（不设滞后 `MA20` 距离上限，由 `3.5 ATR` 止损风险上限自然约束）。
  3. **`F3_RibbonOnset_Or_RailPocket`（四线初齐首棒突破 $\cup$ `F1` 贴轨好 K）**：在 `F1` 基础上并入 `MA5 > MA10 > MA20 > MA35` 且四线斜率刚在近 2 根内首次全翻正的顺势好 K 突破。
- **因果初始止损（`resolve_rail_touch_stop`）**：严格匹配算子窗口长度（双 K `F2` 取 2 根 $[j-1, j]$ 极值外 `1 tick`，三棒口袋 `F1/F3` 取 3 根 $[j-2, j]$ 极值外 `1 tick`），同样严守 $R_0 \in [8\,\text{tick}, 3.5\,\text{ATR}_{14}(j)]$ 与同向 3 棒冷却去重。


---

## `rail_touch_goodk_v2`（[`rail_touch_goodk_v2.py`](rail_touch_goodk_v2.py) · 2026-11-30 升级说明）

保持 `rail_touch_goodk_v1.py` 冻结不动，挂载 [`pullback_goodk_seq_v1`](../../regimes/kline_primitives/pullback_goodk_seq_v1.py) 实现三项正交提纯：

1. **剔除回调末棒逆势放大（`~is_expanding_veto`）**：阻断 $\text{pbk\_state}[j] = 9$ 的逆势反攻加速帧。
2. **封堵冲刺尖反弹前锋硬失步（`front_sync_ok`）**：要求 $\sigma\Delta\text{SMA}_5[j] > 0 \;\lor\; \sigma(\text{SMA}_5[j] - \text{SMA}_{10}[j]) \ge 0 \;\lor\; \text{Swept3MA}_j$（全扫穿 `{MA3, MA5, MA10}` 且无退窗 `EMA5` 转正），拦截仅靠 10 棒退窗回声伪放行的 `FF4_HARD_DESYNC` 亏单。
3. **并入 3~5 根三法中继包与母线全跨度止损（`V2_F1 / V2_F2 / V2_F3`）**：
   - `V2_F1_Pocket_CleanSeq`：`v1 F1` 叠加上述两把提纯锁（`w=3` 止损）；
   - `V2_F2_TwoBar_And_Relay_Clean`：（`v1 F2` 叠加两把提纯锁）$\cup$ 贴轨 `RelayBox_3to5B`（按实际母线跨度 $w^* \in \{2,3,4,5\}$ 取极值外 `1 tick` 止损）；
   - `V2_F3_ShrunkPullback_Select`：`(V2_F1 | V2_F2) & is_shrunk_exhaust & ma3_turn_ok`（多棒缩体衰竭精选独立支路）。
