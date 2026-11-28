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

---

## 3. `orbit_rail_exit_v2.py` — 本周期轨道升级豁免吊灯 + `ma_puff_shrink_fsm` 呼吸囊升档接力离场（`ORX5 .. ORX8`）

> **来源与解耦继承**：冻结保留 `orbit_rail_exit_v1.py`（`46bd8a8ca167`）与对话 `b47ba8a7` 沉淀的 `quant_lib/regimes/ma_puff_shrink_fsm/v1.py`（`94bc5cd59cef`）零改动；在固定入场与初始止损上做四组正交单变量消融（不绑定任何固定跨周期对，纯本周期自适应升档）。

### 3.1 大白话：解决 `v1` 的哪两个硬伤、什么时候会判错
1. **解决早段入场单升级成 `20-35` 大轨道后的 `3.0~3.5 ATR` 固定吊灯早洗硬伤（`ORX5_OrbitUpgrade_Hold`）**：
   - `v1` 的 `ORX0..ORX4` 在浮盈达 `3R~4R` 后无条件激活 `3.0~3.5 ATR` 价格吊灯，导致 `SHFE.sn2612P350000 1m`（`22:32` 入场）在 `22:48` 首轮正常回踩时被踢出局（仅赚 `+10.61R`），漏掉后续 `20-35 + 50/60 + 120/168` 演进主升浪（峰值 `+54.6R`）。
   - `v2` 在持仓达 `+2.0R` 推保本 $\text{BE}_{\text{net}}$ 后，实时检查本周期 `is_any_orbit_trend[i]`（即 `MA20-MA35` 处于活跃轨道 `O1/O2/O3`）：**凡已成轨且达 `+3.0R`，将 `3.5 ATR` 吊灯上限封顶于内轨缓冲线 $\text{MA}_{20}[i] - 0.25\,\text{ATR}_{\text{eff}}[i]$（并以 $\text{MA}_{35}[i] - 0.35\,\text{ATR}_{\text{eff}}[i]$ 为底线）**，使吊灯在轨道存续期内绝不越过 `MA20` 早洗 `SN_P_1m / MO_1m / S-0754`，同时在极伸瀑布段锁定 `MA20` 后方利润；未成轨的普通脉冲单仍保留 `4R -> 3.5 ATR` 吊灯保护。
2. **借鉴并进化 `b47ba8a7` 的呼吸囊缩口状态机，在本周期自动完成 `(5,10) -> (10,20)` 升档逃顶（`ORX6 / ORX7 / ORX8`）**：
   - `ma_puff_shrink_fsm/v1` 当初全库拦 `S-Curve` 入场被挂起，是因为中途第 2 囊回踩缩口时外层 `(10,20)` 往往仍在加速张开；且 `v1` 在新一浪冲高期（`phase == 1`）只比对上一已完成囊，存在滞后。
   - **`ORX6_OrbitHold_PuffV1_Baton`（直接挂载 `b47ba8a7` `v1` 升档接力对照）**：在 `(10,20)` 尚未完成 `2` 个呼吸囊（$N_{\text{conf}}^{(10,20)} < 2$）前，监控 `(5,10)` 的 `PS3/PS4` 深度/多浪缩口且要求外层不加速（$\Delta_2\widetilde{G}_{10,20} \le 0.02 \land \Delta_2\widetilde{G}_{20,35} \le 0.02$）；一旦 `(10,20)` 走满 $\ge 2$ 囊，本周期自动将接力棒升档交给 `(10,20)`（与跨切 `3x` 大周期看 `(5,10)` 同构相关 $r=0.7470$，但省去大周期整棒收盘滞后）或 `(5,10)` `PS4 / PB4` 叠 `(10,20)` 收缩。
   - **`ORX7_OrbitHold_EvolvedPuff_LiveDiv`（主进化候选：补齐在途新高实时缩口背离）**：在 `ORX6` 基础上增加入场后在途实时峰值记忆——当先导均线对曾达 $\widetilde{G}_{\text{pk}} \ge 1.10$（`10-20` 为 `1.05`）并缩口至 $\le 0.45\,\widetilde{G}_{\text{pk}}$ 后，若价格再探前高（$h_m[i] \ge H_{\text{pk}} - 0.10\,\text{ATR}$）而实时张口 $\widetilde{G}[i] \le 0.55\,\widetilde{G}_{\text{pk}}$、斜率 $u[i] \le 0.60\sim 0.65\,u_{\text{pk}}$ 且外层 `20-35` 停止扩张（$\Delta_2\widetilde{G}_{20,35} \le 0.02$），无需等顶部崩盘即执行**零市价甩卖棘轮**（紧贴前 1~2 根极值外 `2 tick`，避免丝滑轨道回踩 `MA10` 时误砍）。
   - **`ORX8_StepBE_EvolvedPuff_NoExemp`（反向正交消融对照）**：保留 `StepBE` 固定 `3.0 ATR` 吊灯不豁免、仅叠加 `EvolvedPuff` 衰竭离场，用于剥离“成轨豁免吊灯”与“呼吸囊衰竭逃顶”各自的独立净贡献。
- **什么时候会判错**：① 若某笔单刚达 `+3R` 成轨后未出呼吸囊缩口即遭遇单根黑天鹅反向跳空直接击穿 `MA35`，豁免 `3.0 ATR` 紧吊灯的 `ORX5..7` 会比 `StepBE` 多回吐约 `0.5~1.0 ATR` 浮盈；② 极少数经历完整两轮深缩口背离后又靠突发消息强行走出第三轮主升的极端行情，`ORX6/ORX7` 会在第二轮背离顶提前止盈落袋。

### 3.2 完整数学定义（`orbit_rail_exit_v2`）

设固有力臂归一化张口 $\widetilde{G}_{a,b}[i] = \dfrac{m_a[i] - m_b[i]}{\kappa_{ab}\,\text{ATR}_{14}[i]}$，其中 $\kappa_{ab} = \dfrac{b-a}{2(ab)^{1/4}}$，两棒差分 $\Delta_2 \widetilde{G}_{a,b}[i] = \widetilde{G}_{a,b}[i] - \widetilde{G}_{a,b}[i-2]$：

1. **成轨动态内轨封顶吊灯与外轨底线（`ORX5 / ORX6 / ORX7`）**：
   $$\text{SL}_i^{\text{struct}} = \begin{cases}
   \max\!\Big(\text{SL}_{i-1},\; \max\!\big(\min(E + M_i - 3.5\,\text{ATR}_{\text{eff}}[i],\; m_{20}[i] - 0.25\,\text{ATR}_{\text{eff}}[i]),\; m_{35}[i] - 0.35\,\text{ATR}_{\text{eff}}[i]\big)\Big), & \text{if } M_i \ge 3 R_0 \land \text{orb\_act}[i], \\[4pt]
   \max\!\big(\text{SL}_{i-1},\; E + M_i - 3.5\,\text{ATR}_{\text{eff}}[i]\big), & \text{if } M_i \ge 4 R_0 \land \neg\text{orb\_act}[i],
   \end{cases}$$
   （仅当候选止损 $\ge \text{BE}_{\text{net}}$ 且 $< c_m[i]$ 时上推：保证活跃轨道内吊灯绝不越过 `MA20` 早洗 `SN_P_1m / MO_1m / S-0754`，同时在 `S-0758` 极伸瀑布段锁定 `MA20` 后方利润。）
2. **本周期呼吸囊升档接力判据 $\mathcal{E}_{\text{baton}}[i]$（`ORX6 / ORX7 / ORX8`）**：
   令 $B_{10}[i] = \mathbb{I}\big[N_{\text{conf}}^{(10,20)}[i] \ge 2\big]$，则：
   $$\mathcal{E}_{\text{baton}}[i] = \begin{cases}
   \big(\text{PS}^{(5,10)}[i] \in \{3,4\}\big) \land \big(\Delta_2\widetilde{G}_{10,20}[i] \le 0.02\big), & B_{10}[i] = 0, \\[4pt]
   \big(\text{PS}^{(10,20)}[i] \in \{3,4\}\big) \lor \Big(\text{PS}^{(5,10)}[i]=4 \land (\phi_{10,20}[i]=2 \lor \Delta_2\widetilde{G}_{10,20}[i] \le 0)\Big) \lor \Big(\text{PB}^{(5,10)}[i]=4 \land \phi_{10,20}[i]=2 \land g_{10,20}[i] \le 0.45\,g_{10,20}^{\text{pk}}[i]\Big), & B_{10}[i] = 1.
   \end{cases}$$
3. **在途新高实时缩口背离判据 $\mathcal{E}_{\text{live}}[i]$（`ORX7 / ORX8`）**：
   对入场后 $k \in (j, i]$ 维护先导峰 $(\widetilde{G}_{\text{pk}}, u_{\text{pk}}, H_{\text{pk}})$ 与峰后最低谷 $\widetilde{G}_{\min}$；当满足缩口锁 $\widetilde{G}_{\min} \le 0.45\,\widetilde{G}_{\text{pk}} \land (\widetilde{G}_{\text{pk}} - \widetilde{G}_{\min}) \ge 0.45$（若重新张开至 $\ge 0.85\,\widetilde{G}_{\text{pk}}$ 则自动升级新峰并解除缩口锁）且再探前高：
   $$h_m[i] \ge H_{\text{pk}} - 0.10\,\text{ATR}_{\text{eff}}[i] \;\land\; \widetilde{G}[i] \le 0.55\,\widetilde{G}_{\text{pk}} \;\land\; u[i] \le \eta_u \max(u_{\text{pk}}, 0.15) \;\land\; \Delta_2\widetilde{G}_{20,35}[i] \le 0.02$$
   （`(5,10)` 取 $\eta_u=0.60$ 并附 $\Delta_2\widetilde{G}_{10,20}[i] \le 0.02$；`(10,20)` 取 $\eta_u=0.65$），触发时采用**零市价甩卖棘轮**（将止损紧贴至 $\max(\text{BE}_{\text{net}}, L_{\text{ref}} - 2\,\text{tick})$，避免 `S-0001` 等丝滑慢轨回踩 `MA10-20` 夹角时误平）；此外当高潮停顿同时伴随呼吸囊收缩（$\text{climax\_stall\_flag}[i] \land \phi_{5,10}[i]=2 \land \text{PS}^{(10,20)}[i] \ge 2$）且 $M_i \ge 3 R_0$ 时同步执行双 K 极值棘轮。
