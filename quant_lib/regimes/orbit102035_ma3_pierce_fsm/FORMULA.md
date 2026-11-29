# `orbit102035_ma3_pierce_v1` — 稳固 `MA10-20-35` 轨道 + `MA3` 拐头 / `MA5` 失速多均线穿透状态机数学说明

> **模块路径**：[`orbit102035_ma3_pierce_v1.py`](orbit102035_ma3_pierce_v1.py)（遵循 `D-74 / D-75 / D-76 / D-77 / D-78 / D-80`，纯连续 OHLC 棒序、零止损/零离场/零日历切段、精确仿射镜像与正比例缩放不变）。

## 1. 物理问题与大白话含义
- **在看什么**：以棕榈油日线 `KQ.i@DCE.p 1d 2026-11-16 ~ 2026-11-17` 为代表的中期顺势回调结束点——外层 `MA10 - MA20 - MA35` 三线平行通道在回调全程保持同向倾斜、张口不塌缩（“轨道不受回调影响”）；前几根逆向反弹仅把最灵敏的 `MA3` 拽过 `MA5`，随后一根饱满顺势好 K 直接穿过 `MA3 / MA5 / MA10` 多条均线，使 `MA3` 当根拐头顺势、`MA5` 反弹斜率急剧失速（且无退窗伪影的 `EMA5` 当根即掉头顺势）。
- **解决什么编码盲区**：现役 `midtrend_fast_s_v1` 与 `in_trend_s_fsm` 要求原始 `SMA5` 斜率正式翻正（$\sigma\Delta\text{SMA}_5 > 0$）。当 5 根前恰为前一波极值底（如棕榈油 `11-10` 收盘 `8912`）时，`11-17` 大阴收 `9005` 仍受 $C_j - C_{j-5}$ 算术扣抵拖累使 $\Delta\text{SMA}_5$ 微逆，被迫晚进 1 根（`11-18` `8830`），止损扩大 `+62%` 且错失主段风报比。
- **什么时候会判错（已知边界）**：在 `60m / 120m` 若前序经历过极端冲刺尖并把 `MA10-20` 走廊拽塌（如菜油 `1d 11-25` 张口缩水 `66%`），或单根消息脉冲宽幅乱穿但 `EMA5` 仍逆行时易出假突破——故设立 `F2`（走廊不塌缩守恒 + 无退窗 `EMA5` 真拐头）与 `F3`（三线全扫穿）与原始 `F1` 同台竞争验证。

---

## 2. 符号与无量纲基础变量（原点平移 $p_0 = C_0$，方向极性 $\sigma \in \{+1, -1\}$）
- 平移价格：$O_t^{(0)} = O_t - C_0,\; H_t^{(0)} = H_t - C_0,\; L_t^{(0)} = L_t - C_0,\; C_t^{(0)} = C_t - C_0$；
- 波动率尺度：$\text{ATR}_{14}[t] = \text{SMA}_{14}(\text{TR})[t]$，当根振幅 $R_t = \max(H_t - L_t, 10^{-12})$；
- 均线与归一化速度（$p \in \{3, 5, 10, 20, 35\}$）：
  $$u_p[t] = \frac{\sigma\big(\text{SMA}_p[t] - \text{SMA}_p[t-1]\big)}{\text{ATR}_{14}[t]}, \qquad u_{\text{ema5}}[t] = \frac{\sigma\big(\text{EMA}_5[t] - \text{EMA}_5[t-1]\big)}{\text{ATR}_{14}[t]} = \frac{\sigma\big(C_t^{(0)} - \text{EMA}_5[t-1]\big)}{3\,\text{ATR}_{14}[t]}$$
- 归一化层间张口：$g_{a,b}[t] = \frac{\sigma(\text{SMA}_a[t] - \text{SMA}_b[t])}{\text{ATR}_{14}[t]}$；
- 实体穿透计数：$\text{BodyCross}_4(j) = \sum_{p \in \{3,5,10,20\}} \mathbb{I}\big(\min(O_j, C_j) \le \text{SMA}_p[j] \le \max(O_j, C_j)\big)$；
- 好 K 度量：$b_{\text{dir}}[j] = \frac{\sigma(C_j - O_j)}{\text{ATR}_{14}[j]}$，收盘锁定度 $P_{\text{dir}}(j, +1) = \frac{C_j - L_j}{R_j}$，$P_{\text{dir}}(j, -1) = \frac{H_j - C_j}{R_j}$，$d_{20}[j] = \frac{\sigma(C_j - \text{SMA}_{20}[j])}{\text{ATR}_{14}[j]}$。

---

## 3. 五态因果状态机 (`OMP0 .. OMP4`) 与三种竞争数学刻画

### 公共上游结构项
1. **三棒稳固 `10-20-35` 轨道（`orb_3b`）**：
   $$\forall k \in \{j-2, j-1, j\}:\; u_{10}[k] > 0 \;\land\; u_{20}[k] > 0 \;\land\; u_{35}[k] > 0 \;\land\; g_{10,20}[k] > 0.15 \;\land\; g_{20,35}[k] > 0.15$$
2. **前序 `MA3` 回调反穿（`had_counter_pb`）**：$\min_{k \in [j-3, j-1]} g_{3,5}[k] < -0.02$；
3. **当根 `MA3` 顺向拐头（`ma3_turn`）**：$u_3[j] > 0.05 \land \big(u_3[j-1] \le 0.05 \lor u_3[j] - u_3[j-1] \ge 0.30\big)$。

### 三种竞争触发刻画（`OMP3_PIERCE_RESUME_CONFIRM`，同向 3 棒冷却去重）
1. **`F1_BodyPierce2_RawSMA5Stall`（实体穿双线 + 原始 `SMA5` 二阶失速）**：
   $$\text{orb\_3b}_j \;\land\; \text{had\_counter\_pb}_j \;\land\; \text{ma3\_turn}_j \;\land\; (\Delta u_5[j] \ge 0.15 \land u_5[j] > -0.25)$$
   $$\land\; \text{BodyCross}_4(j) \ge 2 \;\land\; \min_{p \in \{3,5,10\}} \sigma(C_j - \text{SMA}_p[j]) > 0 \;\land\; b_{\text{dir}}[j] \ge 0.45 \;\land\; P_{\text{dir}}(j,\sigma) \ge 0.70 \;\land\; d_{20}[j] \in (0, 2.50]$$
2. **`F2_NonCollapseOrbit_EMA5Turn`（无退窗 `EMA5` 零滞后拐头 + 走廊不塌缩守恒律）**：
   在 `orb_3b` 上叠加走廊宽度守恒 $g_{20,35}[j] \ge 0.85\,g_{20,35}[j-3] \land g_{10,20}[j] \ge 0.55 \max_{k \in [j-8, j]} g_{10,20}[k]$，将 `SMA5` 扣抵容忍升级为无退窗真拐头 $u_{\text{ema5}}[j] > 0.02 \land \Delta u_5[j] \ge 0.10$，穿透项支持 $\text{BodyCross}_4(j) \ge 2 \lor (\text{HLCross}_{\{3,5,10\}}(j) \land \text{BodyCross}_4(j) \ge 1)$。
3. **`F3_TripleMA_FullSweep_Strict`（`{3,5,10}` 三线全扫穿 + 外轨零缩口严锁）**：
   要求外轨不缩口 $g_{20,35}[j] \ge g_{20,35}[j-2] - 0.02 \land g_{10,20}[j] \ge 0.65 \max_{k \in [j-8, j]} g_{10,20}[k]$，$u_{\text{ema5}}[j] > 0.05 \land \Delta u_5[j] \ge 0.15$，且逆向极值到收盘完整扫过 `{MA3, MA5, MA10}` 全三线（实体至少穿其中 2 条），$b_{\text{dir}}[j] \ge 0.50,\; P_{\text{dir}} \ge 0.72,\; d_{20} \in (0, 2.30]$。
