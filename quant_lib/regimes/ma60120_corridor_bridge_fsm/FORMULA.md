# `ma60120_corridor_bridge_fsm` (`ma60120_bridge_v1.py`) — `MA60-MA120` 扇形顺向承接桥（`T2.5`）说明书

- **在看什么（大白话）**：填补 `50/60`（滞后约 `27` 棒）与 `120/168`（滞后约 `71` 棒）之间长达 `44` 棒的均线断层。因为 `120 / 60 = 2.0` 倍周期比（天然力臂 $\kappa_{60,120} = 3.2568$，是 `50/60` 的 `4.8` 倍宽），在强趋势里 `MA60` 与 `MA120` 会自然张开成扇形走廊而非紧贴窄带——因此**严禁设置窄距宽度上限**，只约束**双线同向斜率 + 30 棒零麻花（交叉 `<= 1` 次）+ 力臂归一化张口不缩口 + 单侧价格驻留率**，既供级联状态机点亮 `T2.5`，也供离场模块判断中大级承接底气。
- **完整数学公式**：
  $$\kappa_{60,120} = \frac{120 - 60}{2(60\times 120)^{1/4}} \approx 3.2568, \quad \widetilde{G}_{60,120}^{(\sigma)}(t) = \frac{\sigma(M_{60}(t) - M_{120}(t))}{\kappa_{60,120}\,\text{ATR}_{14}(t)}, \quad \Delta a_{60,120}^{(\sigma)}(t) = \sigma\!\left(\frac{\bar{v}_{60}(t)}{\sqrt{60}} - \frac{\bar{v}_{120}(t)}{\sqrt{120}}\right)$$
  - `BR1_PINCH_TURN_BRIDGE`（粘合初拐）：$\widetilde{G}_{60,120} \in [-0.35, 0.20] \land u_{60} \ge 0.20 \land u_{120} \ge -0.05 \land \Delta a_{60,120} > 0.008 \land \eta_{60} \ge 0.75$；
  - `BR2_FAN_CORRIDOR_CRUISE`（扇形巡航，无上界封顶）：$\widetilde{G}_{60,120} > 0.02 \land u_{60} \ge 0.18 \land u_{120} \ge 0.02 \land (\Delta_3\widetilde{G}_{60,120} \ge -0.04 \lor u_{60} \ge 0.35) \land \text{cross}_{30} \le 1 \land \eta_{120} \ge 0.80$；
  - `BR3_CORRIDOR_CUSHION_HOLD`（回探走廊承接）：价格回落 `MA60` 与 `MA120` 之间但守住 $M_{120} - 0.15\,\text{ATR}$ 且 $u_{120} \ge 0.04$；
  - `BR4_CORRIDOR_CONVERGE_FADE`（高张口失速缩口）：$\widetilde{G}_{60,120} > 0.55 \land u_{60} \le 0 \land \Delta_3\widetilde{G}_{60,120} < -0.04$。
- **三种刻画对决**：`F1_TurnAndFan_Bridge`、**`F2_ConfirmedFan_ZeroBraid`（默认，`CONFIRM_BARS = 2` 滞回防抖）**、`F3_StrictDualSlope_Cruise`（严卡双线强正斜率）。
- **什么时候会判错**：长牛/长熊末端出现单日黑天鹅直线倒 V 砸穿 `MA120` 前的 `1~2` 根仍处于巡航态，需由上层 `20-35` 破轨脉冲协同保护。
