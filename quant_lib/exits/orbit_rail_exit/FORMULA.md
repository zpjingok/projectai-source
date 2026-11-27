# `orbit_rail_exit` (`orbit_rail_exit_v1.py`) — `MA20-MA35` 轨道破轨与高潮棘轮解耦离场说明书

> **规范遵循**：`D-68`（零魔数堆砌）· `D-72`（固定入场与初始止损，单变量配对比较离场）· `D-75`（纯连续 K 线棒序，零自然日历参数）· `D-77`（累计只增样本池）· `D-80`（简明标识命名）。

## 1. 大白话：在看什么、解决什么问题、什么时候会判错

- **在看什么**：在 `20-35`（及底层 `50/60 + 120/168`）趋势中途进场后，等 `MA20 × MA35` 死叉往往晚 `15~40` 根吐光利润（如 `S-0709`、`S-0004`），而在超伸段第一根反色 K（`ClimaxStall`）直接市价平仓又会把 `S-0758` 这种暴力延续大趋势提前卖飞。本模块利用 `ma2035_orbit_v2` 的两类正交信号，在完全相同的入场点与初始止损 $R_0$ 上做 5 组固定入场单变量离场对照：
  1. **`ORX0_StepBE_Base`**：现役 `StepBE_No48` 对照基准（`+1.4R -> -0.35R`, `+2.0R -> 保本`, `+3.0R -> 3.0 ATR` 吊灯）；
  2. **`ORX1_Wait3R_SD2_Ref`**：现役趋势核 `Wait3R_No48 + SD2_StallDiv_Ratchet` 对照基准；
  3. **`ORX2_RailBreak_ClimaxBE`**：高潮停顿（$\ge +1.5R$）只提保本/棘轮不卖飞；一旦 `MA20` 内轨结构破裂（`rail_break_pulse`：$d_{C,20} < -0.10 \land u_{20} \le 0 \land \Delta\widetilde{G}_{20,35} < -0.04$）且浮盈覆盖 `2 tick` 即收盘止盈；
  4. **`ORX3_Post15R_RailBreak_Ratchet`**：非市价甩卖棘轮版——曾达 $\ge +1.5R$ 后遇 `rail_break_pulse` 不立即市价平仓（防单根针洗盘），而是将止损紧贴前两根极值外 `2 tick`（$\max(\text{BE},\; \min(L_{i-1}, L_i) - 2\,\text{tick})$），仅当实体砸穿外轨 `MA35`（$d_{C,35} < -0.20$）才直接平仓；
  5. **`ORX4_OuterMA35_Ride`**：外轨宽袋顺骑版——取消 `+1.4R` 紧缩，允许价格回踩 `20-35` 夹角（`O3_POCKET_HOLD`）继续持仓，`+2.0R` 提保本、`+4.0R` 后 `3.5 ATR` 宽吊灯，直到跌破外轨 `MA35`（$d_{C,35} < -0.20 \land u_{20} < u_{35}$）才平仓。
- **什么时候会判错**：在单波脉冲未满 `+1.5R` 即反杀的短促假轨道里，放宽早段保护的 `ORX4` 会比 `ORX0/ORX2` 多吃完整 `-1R` 止损；而在多次回探 `MA20` 的锯齿慢牛里，`ORX2` 内轨直平会比 `ORX3/ORX4` 少吃到后半程波段。

## 2. 完整数学公式（平移镜像不变坐标系）

设 $o_m = \sigma(O - C_0),\; c_m = \sigma(C - C_0)$，$h_m, l_m$ 为多空镜像对齐高低极值，入场价 $E = c_m[j]$，风险分母 $R_0 = \max(\text{risk\_denom}, \text{tick})$，净保本线 $\text{BE}_{\text{net}} = E + \max(0.15 R_0, 2\,\text{tick})$，在途最大顺向极值 $M_i = \max_{k \in [j+1, i]}(h_m[k] - E)$：

- **高潮正交锁利（`ORX2 / ORX3 / ORX4` 共用）**：当 $\text{climax\_stall\_flag}[i] \land M_i \ge 1.5 R_0$ 时：
  $$\text{SL}_i \leftarrow \max\!\Big(\text{SL}_{i-1},\; \mathbb{I}[M_i < 3 R_0]\cdot\text{BE}_{\text{net}} + \mathbb{I}[M_i \ge 3 R_0]\cdot\max\big(\text{BE}_{\text{net}}, \min(l_m[i-1], l_m[i]) - 2\,\text{tick}\big)\Big)$$
- **`ORX2` 破内轨直平**：当 $i - j \ge 2 \land (\text{rail\_break\_pulse}[i] \lor \text{is\_decay\_warn}[i])$ 且 $c_m[i] - E > 2\,\text{tick}$ 时，以 $c_m[i]$ 平仓。
- **`ORX3` 破轨棘轮 + 穿外轨平仓**：当 $i - j \ge 3 \land M_i \ge 1.5 R_0 \land (\text{rail\_break\_pulse}[i] \lor \text{is\_decay\_warn}[i])$ 时，若 $d_{C,35}[i] < -0.20 \land c_m[i] - E > 2\,\text{tick}$ 则平仓，否则 $\text{SL}_i \leftarrow \max(\text{SL}_{i-1}, \text{BE}_{\text{net}}, \min(l_m[i-1], l_m[i]) - 2\,\text{tick})$。
- **`ORX4` 外轨顺骑**：当 $i - j \ge 4 \land c_m[i] - E > 2\,\text{tick} \land d_{C,35}[i] < -0.20 \land u_{20}[i] < u_{35}[i]$ 时平仓。
