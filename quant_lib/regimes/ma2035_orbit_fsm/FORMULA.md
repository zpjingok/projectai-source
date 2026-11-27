# `ma2035_orbit_fsm` (`ma2035_orbit_v1.py`) — `MA20-MA35` 平行轨道与四层趋势叠加状态机公式说明书

> **规范遵循**：`D-68`（零魔数堆砌）· `D-72`（解耦不硬绑入场/离场）· `D-75`（纯连续 K 线棒序，零自然日历参数）· `D-77`（累计只增样本池）· `D-78`（四道闸门硬刹车）· `D-80`（文件简明标识命名）。

## 1. 大白话：在看什么、解决什么问题、什么时候会判错

- **为什么新建（与 `entries/ma2035_wedge_pullback/v2.py` 的本质区别）**：
  - 既有 `ma2035_wedge_pullback/v2.py` 是绑死「`MA35` 先圆弧 $\to$ `20×35` 交叉 $\to$ 首次跌进 `20-35` 夹角 $\to$ `MA3×MA5` 交叉」的**入场器**；在 `STR-V2-0015` 10 段真丝滑轨道样本（`S-0001..S-0709`）上命中 **`0 / 10`**，因为真正成型的 `20-35` 平行轨道里，价格 `94%~100%` 的时间都在 `MA20` 同侧运行，回踩往往只碰 `MA5/MA10` 根本不进 `20-35` 夹角。
  - 本模块专门解决 ZPJ 提出的实战问题：**错过了行情初生启动段的买点后，如何通过「`50/60` 窄带垫底 + `120/168` 窄带共同垫底 + `35` 相对 `50/60`（成轨或成 S）+ `20-35` 成轨道」四层状态机叠加识别大趋势中继，再挂载 `5-10-20` 或 `10-20-35` S-curve 找中途顺势入场与轨道失速离场点。**
- **什么时候会判错（失效边界）**：
  1. 若大级别处于空头窄带压制（`50/60` 或 `120/168` 向下托压），小波段暴力急拉 `25` 根也会短暂令 `MA20 > MA35`，单看 `20-35` 会标出 `O1/O2`；四层叠加器将其隔离为 **`T6_CONFLICT_COUNTER_FLOOR`（逆慢底冲突区）** 严禁顺追。
  2. 极端单根长消息反向吞没会直接砸穿 `MA20` 与 `MA35`，此时 `O4_DECAY_EXIT_WARN` 在收盘当根才触发，需由实盘账户止损兜底极端跳空风险。

---

## 2. 符号与纯连续 OHLC 仿射不变底座

设第 $0$ 根收盘价平移序列 $o_0(t)=O_t-C_0,\; h_0(t)=H_t-C_0,\; l_0(t)=L_t-C_0,\; c_0(t)=C_t-C_0$，波动率分母 $\text{ATR}_{14}(t) = \text{SMA}_{14}(\text{TR}_t)$，保证任意平移镜像 $P' = K - P$（含 $K=10^9$）与正比例缩放 $P' = \lambda P$ 逐位零误差。

对轨道均线对 $(p_f, p_s) = (20, 35)$，几何尺度 $\bar{p} = \sqrt{p_f p_s} \approx 26.46$，全自动导出无自由魔数步长：
- 弦斜率步长 $h_{fs} = \max(3, \lfloor 0.12\bar{p} \rfloor) = 3$；
- 平价扣抵窗口 $w_{\text{ded}} = \max(3, \lfloor 0.15 p_f \rfloor) = 3$；
- 外轨驻留与直线度窗口 $L_{\text{orb}} = \max(10, \lfloor 0.40 p_s \rfloor) = 14$，内轨初燃窗口 $L_{\text{ign}} = \max(5, \lfloor 0.25 p_f \rfloor) = 5$。

对极性 $\sigma \in \{+1, -1\}$：
1. **固有几何力臂同构张口**（与 `twin_ma_floor_fsm` 完全同构）：
   $$\kappa_{fs} = \frac{p_s - p_f}{2\,(p_f p_s)^{1/4}} = 1.4581, \qquad G_{fs}^{(\sigma)}(t) = \sigma\frac{\text{SMA}_{p_f}(t) - \text{SMA}_{p_s}(t)}{\text{ATR}_{14}(t)}, \qquad \widetilde{G}_{fs}^{(\sigma)}(t) = \frac{G_{fs}^{(\sigma)}(t)}{\kappa_{fs}}$$
   线性漂移 $C_t = C_0 + \sigma v t$ 下精确满足 $\widetilde{G}_{fs}^* \equiv \sqrt{u_f^* u_s^*}$。
2. **尺度归一化 `SMA` 与无退窗 `EMA` 斜率**：
   $$u_p^{(\sigma)}(t) = \sigma\sqrt{p}\frac{\text{SMA}_p(t) - \text{SMA}_p(t - h_{fs})}{h_{fs}\cdot\text{ATR}_{14}(t)}, \qquad u_{ep}^{(\sigma)}(t) = \sigma\sqrt{p}\frac{\text{EMA}_p(t) - \text{EMA}_p(t - h_{fs})}{h_{fs}\cdot\text{ATR}_{14}(t)}$$
3. **内外轨单侧驻留率与极值探针距离**：
   $$\eta_s^{(\sigma)}(t) = \text{SMA}_{L_{\text{orb}}}\!\big(\mathbb{I}[\sigma c_0 > \sigma\text{SMA}_{p_s}]\big), \qquad \eta_f^{(\sigma)}(t) = \text{SMA}_{L_{\text{ign}}}\!\big(\mathbb{I}[\sigma c_0 > \sigma\text{SMA}_{p_f}]\big)$$
   $$d_{C,f}^{(\sigma)} = \frac{\sigma(c_0 - \text{SMA}_{p_f})}{\text{ATR}_{14}}, \quad d_{C,s}^{(\sigma)} = \frac{\sigma(c_0 - \text{SMA}_{p_s})}{\text{ATR}_{14}}, \quad d_{\text{probe},f}^{(\sigma)} = \frac{s_{\text{ext}} - \sigma\text{SMA}_{p_f}}{\text{ATR}_{14}}\;\;(s_{\text{ext}} = l_0\text{ 或 }-h_0)$$
4. **均线轨迹直线度与缠绕交叉数**：
   $$E_p(t) = \frac{|\text{SMA}_p(t) - \text{SMA}_p(t - L_{\text{orb}})|}{\sum_{k=t-L_{\text{orb}}+1}^{t}|\Delta\text{SMA}_p(k)|} \in [0, 1], \qquad \text{cross}_{fs}(t) = \sum_{k=t-L_{\text{orb}}+2}^{t}\mathbb{I}\!\big[\text{sgn}(G_{fs}(k))\cdot\text{sgn}(G_{fs}(k-1)) < 0\big]$$

---

## 3. 五态因果轨道状态机与三套预设计刻画（`CONFIRM_BARS = 2`）

- **`O0_IDLE (0)`**：非轨道态。
- **`O1_IGNITION_EXPAND (1)`（初成轨扩张态）**：$\widetilde{G}_{fs} > 0 \land \Delta\widetilde{G}_{fs} > 0.02 \land u_f > u_s > 0.05 \land u_{ef} \ge 0.15 \land d_{C,f} > 0 \land \eta_f \ge 0.80 \land \eta_s \ge 0.65$ 连续 `2` 根确认。
- **`O2_PARALLEL_CRUISE (2)`（丝滑平行巡航态 · 三种数学刻画对比）**：
  1. **`F1_IsoRibbon_EchoFreeOrbit`（同构张口 + 无回声双斜率 + 外轨驻留）**：
     $$\widetilde{G}_{fs} \ge 0.15 \;\land\; \eta_s \ge 0.85 \;\land\; u_f \ge 0.22 \;\land\; u_s \ge 0.18 \;\land\; u_{ef} \ge 0.18 \;\land\; u_{es} \ge 0.12 \;\land\; d_{C,s} > 0$$
  2. **`F2_LinearParallel_Channel`（轨迹直线度 + 零麻花 + 斜率比走廊 + 平价扣抵）**：
     $$\widetilde{G}_{fs} \ge 0.15 \;\land\; \eta_s \ge 0.85 \;\land\; E_f \ge 0.78 \;\land\; E_s \ge 0.78 \;\land\; \text{cross}_{fs} = 0 \;\land\; \frac{u_f}{\max(u_s, 0.15)} \in [0.25, 2.50] \;\land\; \widehat{Z}_f > -0.10 \;\land\; \widehat{Z}_s > 0$$
  3. **`F3_Coupled35_DualModeOrbit`（`20-35` 丝带耦合 `MA35` 直线/圆弧/单线S载体校验）**：
     在 `F1` 基础上强制 `MA35` 处于 `ma_primitives` 直线/圆弧或 `single_ma_s_fsm(35)` `S2..S5` 态。
- **`O3_POCKET_HOLD (3)`（夹角回踩/微粘合承接态）**：由活跃 `O1/O2` 转入——当影线回探 `MA20`（$d_{\text{probe},f} \le 0.10$）或 `MA20` 短暂放缓微粘合（$\widetilde{G}_{fs} \ge -0.22$，覆盖 `S-0004` `22:29` 与 `S-0405` `09:50`），只要外轨 `MA35` 持续顺推（$u_s > 0.04 \land u_{es} > 0.04 \land \eta_s \ge 0.70 \land d_{C,s} > -0.65$）即保持承接不断轨；一旦 $d_{C,f} > 0.15 \land u_f > 0.15 \land \widetilde{G}_{fs} > 0.08$ 重返 `O2`。
- **`O4_DECAY_EXIT_WARN (4)`（中途失速/破轨离场预警态）**：仅从活跃轨道转入，捕获两类比 `20×35` 死叉早 `15~40` 根的趋势终结信号：
  - **`DECAY_RAIL_BREAK (1)`（破 `MA20` 内轨且斜率翻负收口）**：$(d_{C,f} < -0.10 \land u_f \le 0 \land \Delta\widetilde{G}_{fs} < -0.04) \lor (d_{C,s} < -0.25 \land u_f < u_s)$；
  - **`DECAY_CLIMAX_STALL (2)`（极端超伸反色急刹）**：$d_{C,s} \ge 3.40 \land \big(\sigma(c_0 - o_0) < 0 \lor \Delta d_{C,f} \le -0.70\big)$。

---

## 4. 四层状态机叠加总表（`precompute_four_layer_stack_context`）

底层只取两对**窄通道保持线** `(50, 60)` 与 `(120, 168)`，并将 `MA35` 相对 `(50, 60)` 显式拆为：
- **`REL35_ORBIT_WITH_5060 (1)`**：$\text{act}_{50,60} \land \widetilde{G}_{35,50} \ge 0.15 \land u_{35} > 0.12 \land E_{35} \ge 0.75$（`35` 与 `50/60` 成平行轨道）；
- **`REL35_SCURVE_ON_5060 (2)`**：$\text{act}_{50,60} \land \neg\text{Orbit}_{35} \land (\text{SFSM}_{35} \in \{S_2..S_5\} \lor \text{Carrier}_{35} = C_2)$（`35` 在 `50/60` 上成 S 弯承接）。

| 叠加档位 `stack_tier` | 组成条件 | 实战定位 |
|---|---|---|
| **`T3_DUAL_FLOOR_ORBIT (3)`** | `20-35 轨道` $\land$ `50/60 窄底` $\land$ `120/168 窄底` $\land$ `35(成轨∪成S)` $\land$ 零逆底 | 双窄带共同垫底超级大趋势（中途顺势加仓/接力黄金区） |
| **`T2_SINGLE_FLOOR_ORBIT (2)`** | `20-35 轨道` $\land$ `50/60 窄底` $\land$ `35(成轨∪成S)` $\land$ `¬120/168` $\land$ 零逆底 | 单层 `50/60` 垫底标准趋势（覆盖 `120/168` 尚未反转的中段主升浪） |
| **`T1_EARLY_2035_ONLY (1)`** | `20-35 轨道` $\land$ `¬50/60 窄底` $\land$ 零逆底 | `20-35` 先导初成轨期（早于 `50/60` 约 `8~25` 根） |
| **`T4_FLOOR_WITHOUT_2035 (4)`** | `¬20-35 轨道` $\land$ (`50/60` $\lor$ `120/168` 窄底) $\land$ 零逆底 | 深回踩慢线垫底期（如价格破 `MA20` 深踩 `35/50/60` 做大一级 S 弯） |
| **`T5_DECAY_EXIT_WARN (5)`** | 零逆底 $\land$ (`20-35 O4` 失速预警 $\lor$ `50/60 S4` 末期虚胖) | 趋势中途离场/减仓预警区（禁新开追单） |
| **`T6_CONFLICT_COUNTER_FLOOR (6)`** | 对向 `50/60` 或对向 `120/168` 窄底激活 | 逆慢线窄底冲突区（反抽假轨道拦截） |
| **`T0_NEUTRAL_CHOP (0)`** | 其余全部 | 无趋势横盘杂波过滤区 |

---

## 5. `ma2035_orbit_v2.py`（基于 `S-0754 / S-0756 / S-0758` 修正版 · 零改冻结 `v1`）

`ma2035_orbit_v1.py`（`SHA12 = 5c18a08749e4`）保留不动；`ma2035_orbit_v2.py` 针对新增 3 段实盘轨道标杆暴露的边界缺陷完成三项无魔数修正：

1. **高潮停顿信号与巡航主态正交解耦（修复 `S-0758` 陡峭下跌途中小阳断轨）**：
   - `v1` 将 `DECAY_CLIMAX_STALL`（$d_{C,35} \ge 3.40 \land \text{反色/急缩}$）直接覆写进 `O4_DECAY_EXIT_WARN`，导致 `S-0758`（`E20=E35=1.000, u20>=1.19`）途中 `9/37` 根停顿 K 被误判为 `T5_DECAY_EXIT_WARN` 而漏掉中途再入机会；且 `Run 245` 已证实 `ClimaxStall` 后 20 根均值为 `+0.0450R`（属移保本/棘轮收紧信号，非趋势终结）。
   - `v2` 令 `O4_DECAY_EXIT_WARN` 严格只对应结构破轨 `DECAY_RAIL_BREAK`，同时独立输出布尔序列 `climax_stall_flag = active & raw_climax` 与首棒脉冲 `climax_stall_pulse` 供下游离场模块独立消费。
2. **暴力 V 反抽首棒必发 `O4` 破轨脉冲（修复 `S-0758` `11-26 00:00` 跳回 `O0` 漏报）**：
   - `v1` 在 `O1..O3` 内先判 `hard_reset`（$d_{C,35} \le -0.85$）直跳 `O0_IDLE`，导致单根 `-3.56 ATR` 暴力反抽跳过 `O4` 未发离场脉冲。
   - `v2` 规定：凡处于活跃轨道 `O1..O3` 且 `valid_ok` 成立时，触发 `dec_rail | hard_reset` 当根一律先进入 `O4_DECAY_EXIT_WARN`（必发 `rail_break_pulse[t] = True`），次根若 `hard_reset` 持续再落回 `O0_IDLE`。
3. **活跃 `20-35` 轨道下 `50/60` 直线微吻桥接（修复 `S-0756` `8237..8249` 降级 `T1`，同时严禁中层断档漏入横盘）**：
   - 当 `act_2035` 激活且无对向慢底时，若 `50/60` 保持双高直线度与正斜率（$\widetilde{G}_{50,60} \ge -0.15 \land E_{50} \ge 0.85 \land E_{60} \ge 0.85 \land u_{50} \ge 0.18 \land u_{60} \ge 0.15$），记 `act_5060_eff = True` 不断底；
   - 保持邻接传导桥约束：`T2_SINGLE_FLOOR_ORBIT` $= \text{act}_{20,35} \land \text{floor}_{50,60} \land \neg\text{act}_{120,168}$，`T3_DUAL_FLOOR_ORBIT` $= \text{act}_{20,35} \land \text{floor}_{50,60} \land \text{act}_{120,168}$（防止横盘箱体中 `50/60+35` 已走平缠绕而仅靠 `120/168` 历史惯性误标 `T2`）。
