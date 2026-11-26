# `big_ma_background` 模块数学公式与说明 (`v1`, D-59 / D-75 / D-78)

## 1. 定位
纯 OHLC、零自然时间参数、零盈亏/出场耦合的大均线背景方向状态机，用于对比：
- **同周期大均线（S 族）**：在锚定周期（如 `60m`）上计算大周期均线 `(100, 175, 300)` 或 `(200, 350, 600)`；
- **跳大周期（J 族）**：在更大周期（`120m / 240m / 1d / 2d / 4d / 8d`）上计算常规均线 `(20, 35, 60)`，供小周期读取**已收盘大周期 K 线**状态。

## 2. 数学公式（原点平移 `p0 = C[0]`，`x0 = x - p0`）
给定三条大均线周期 `0 < P1 < P2 < P3` 与方向极性 `s ∈ {+1, -1}`：
1. **连续棒序均线与真实波幅**：
   - $\text{ATR}_{14}(t) = \text{SMA}(\text{TR}, 14)$（复用 [`ma355060_orbit_fsm/v1.py`](../ma355060_orbit_fsm/v1.py)）。
   - $\text{MA}_p(t) = \text{SMA}(c_0, p),\quad p \in \{P_1, P_2, P_3\}$。
   - **布朗尺度 3 棒归一化斜率**：
     $$z_p(t) = \sqrt{p}\cdot s\cdot\frac{\text{MA}_p(t) - \text{MA}_p(t-3)}{3\,\text{ATR}_{14}(t)}$$
   - 有效掩码 $\text{valid}(t)$：$\text{MA}_{P_1}, \text{MA}_{P_2}, \text{MA}_{P_3}, z_{P_2}, z_{P_3}, \text{ATR}_{14}$ 全有限且 $\text{ATR}_{14}(t) > 0$；否则输出 `UNAVAILABLE (0)`。

2. **刻画 `F1`（双慢线斜率共识，默认阈值 $\theta = 0.20$）**：
   - `1: WITH`：$z_{P_2} \ge \theta \land z_{P_3} \ge \theta$
   - `3: AGAINST`：$z_{P_2} \le -\theta \land z_{P_3} \le -\theta$
   - `2: MIXED`：其余有效 K 线

3. **刻画 `F2`（斜率共识 + 价格位置分级，对应 ZPJ 口径）**：
   - `F1 == WITH` 时：
     - `1: W_TREND`：$s\,(c_0(t) - \text{MA}_{P_1}(t)) \ge 0$（顺大势且位于快边界外侧）
     - `2: W_PULLBACK`：$s\,(c_0(t) - \text{MA}_{P_1}(t)) < 0 \land s\,(c_0(t) - \text{MA}_{P_3}(t)) \ge 0$（回调进入 `MA_P1..MA_P3` 夹角走廊）
     - `3: W_BROKEN`：$s\,(c_0(t) - \text{MA}_{P_3}(t)) < 0$（越过慢线边界 `MA_P3`）
   - `F1 == MIXED` → `4: MIXED`；`F1 == AGAINST` → `5: AGAINST`。

4. **刻画 `F3`（纯均线排列，不看斜率）**：
   - `1: WITH`：$s\,(\text{MA}_{P_1} - \text{MA}_{P_2}) > 0 \land s\,(\text{MA}_{P_2} - \text{MA}_{P_3}) > 0$
   - `3: AGAINST`：$s\,(\text{MA}_{P_1} - \text{MA}_{P_2}) < 0 \land s\,(\text{MA}_{P_2} - \text{MA}_{P_3}) < 0$
   - `2: MIXED`：其余有效 K 线

## 3. 白话含义与失效边界
- **在看什么**：分清当下交易方向是在大均线“顺风推进区（`W_TREND`）”、“顺风夹角回调区（`W_PULLBACK`）”、“逆大势区（`AGAINST`）”还是“均线方向打架区（`MIXED`）”。
- **什么时候会判错**：① 急 V 型反转初段，大均线斜率惯性向下/向上，短期会仍标为旧趋势或 `W_BROKEN`；② 有夜盘品种每日 K 线数远多于无夜盘品种，`60m` 与 `1d` 的根数换算倍数跨品种并不恒定。
