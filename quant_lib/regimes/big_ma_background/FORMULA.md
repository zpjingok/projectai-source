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

---

## 4. `v2` 升级：`MIXED` 状态三拆亚型（零新增魔数，`D-76`）
保持冻结 `v1.py`（`sha12=f6eda87ebc71`）不变，在 [`v2.py`](v2.py) 中把 `v1.f1 == BG_MIXED (2)` 细分为 `2: MX_TURN_WITH`（顺交易方向初转/突破）、`3: MX_CHOP`（箱体/打架真震荡）与 `4: MX_TURN_AGAINST`（逆交易方向初转），并与 `v1.f2` 合成 7 态 `f2_m1 / f2_m2 / f2_m3`（`0:UNAVAILABLE, 1:W_TREND, 2:W_PULLBACK, 3:W_BROKEN, 4:MX_TURN_WITH, 5:MX_CHOP, 6:MX_TURN_AGAINST, 7:AGAINST`）。设 $d_1 = s(c_0 - \text{MA}_{P_1})$：

1. **`M1_FastLead`（快大均线先行，复用 $\theta$）**：
   - 当 $\theta > 0$：`MX_TURN_WITH` $\iff z_{P_1} \ge \theta \land d_1 > 0$；`MX_TURN_AGAINST` $\iff z_{P_1} \le -\theta \land d_1 < 0$；其余为 `MX_CHOP`（$\theta=0$ 时严格取 $>0 / <0$）。
   - **白话**：三条大均线中两条慢线还在打架时，最快的大均线（如 `60m MA100`）已经带着收盘价率先朝交易方向拐头。
2. **`M2_EnvelopeBreak`（三线包络突破，零常数）**：
   - 设 $s c_0 = s\cdot c_0$，$\text{ma}_{\text{hi}} = \max(s\,\text{MA}_{P_1}, s\,\text{MA}_{P_2}, s\,\text{MA}_{P_3})$，$\text{ma}_{\text{lo}} = \min(s\,\text{MA}_{P_1}, s\,\text{MA}_{P_2}, s\,\text{MA}_{P_3})$。
   - `MX_TURN_WITH` $\iff s c_0 > \text{ma}_{\text{hi}} \land z_{P_1} > 0$；`MX_TURN_AGAINST` $\iff s c_0 < \text{ma}_{\text{lo}} \land z_{P_1} < 0$；夹在三条大均线盒内或快线反向则为 `MX_CHOP`。
   - **白话**：价格已经彻底突破三条大均线组成的震荡箱体沿，不再被均线带压在中间来回扫。
3. **`M3_SlopeAccel`（中慢线斜率二阶收敛，零新常数，步长 $k=3$）**：
   - 设 $\Delta z_{P_2}(t) = z_{P_2}(t) - z_{P_2}(t-3)$。
   - `MX_TURN_WITH` $\iff z_{P_1} > 0 \land \Delta z_{P_2} > 0 \land d_1 > 0$；`MX_TURN_AGAINST` $\iff z_{P_1} < 0 \land \Delta z_{P_2} < 0 \land d_1 < 0$；其余为 `MX_CHOP`。
   - **白话**：不但快大均线领先，连中速大均线 `MA_P2` 的斜率也在加速朝当前方向收敛扭转。

- **失效边界**：刚离箱但随即真假突破反抽时，`M1/M2/M3` 仍会在短窗口内切回 `MX_CHOP` 或 `MX_TURN_AGAINST`；且不同周期小入场（如 `5m` vs `30m`）对“转势初期”延迟敏感度不同，需以 Gate 2 无离场分布实证筛选。
