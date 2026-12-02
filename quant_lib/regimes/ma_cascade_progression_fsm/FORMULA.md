# `ma_cascade_progression_fsm` (`ma_cascade_v1.py`) — 多母体均线逐层升级先后联动状态机说明书

> **规范遵循**：`D-68`（3 种零补丁数学刻画对决）· `D-72`（纯 `regimes/` 状态机，零止损/零离场/零 `entries/` 导入）· `D-75`（纯连续 K 线棒序，零自然日历参数）· `D-77`（累计只增样本池）· `D-78`（先过 Gate 1+2 裸价体检）· `D-80`（简明标识命名 `ma_cascade_v1.py`）· **零固定跨周期对**（在任意单周期独立尺度不变运行“亮灯”）。

## 1. 大白话：在看什么、解决什么痛点、什么时候会判错

- **在看什么**：刻画大趋势在**任意周期**上同构演进的完整生命周期——**`[盘整破箱 ∪ 海龟汤翻转均线圆弧] -> (5,10,20) 快线拉起 -> 20-35 先导成轨(T1) -> 50/60 窄底跟上(T2) -> 120/168 窄底共振(T3)`**，以及轨道形成后**回踩不破慢底的深蹲重启（`T4 -> CS6`）**与**末浪通量倒挂衰竭（`is_late_exhaust`）**。
- **解决静态四层叠加（`ma2035_orbit_v2`）的三大盲区**：
  1. **补全双母体起点（`12/20` 样本无横盘箱体）**：实测 20 段标杆中仅 `8/20` 前期有标准 40 棒横盘箱体（`C1 -> C2`），其余 `12/20`（如 `SSE.000852 1m 2026-11-26 14:20`）是由 `Turtle Soup` 扫底/扫顶翻转直接拉出 `MA20/35/60` 圆弧启动；合并双母体后覆盖率从 `40%` 升至 `100% (20/20)`。
  2. **把首波黄金买点所在的 `T1` 初成轨从 `26.2%` 横盘假阳性中提纯出来（`CS3_EARLY_T1_ORBIT_LEAD`）**：`lc 15m (10-16 14:30)`、`sn2612P 3m (23:00)`、`SSE.000852 1m (09:30)`、`MO 3m (10:24)` 的首波中继买点均落在 `20-35` 已成轨但 `50/60` 尚未过稳态窄底线的 `T1` 窗口。要求前序具备双母体 + 快线拉起 + 慢层纯运动学追赶（$\dot{M}_{50} - \dot{M}_{60} > 0$，消除 $\Delta\text{ATR}$ 分母缩放伪影），将 9 段横盘箱体 `T1` 假阳性压降 `6~8` 倍。
  3. **救回双慢底深蹲重启（`CS6_T4_SQUAT_FLOOR_RESUME`）并剥离高龄末浪（`is_late_exhaust`）**：`MO 1m (11:09)` 等大肉买点发生在已成轨后深蹲回探 `50/60`（`20-35` 暂歇落入 `T4`）、慢底斜率不破且 `MA5` 重新拐头向上的瞬间；同时对 `orbit_age > 30` 且内层缩口背离的末浪标出 `is_late_exhaust`，解决 `Run 246` 在高龄 `T3` 后段追尾跑输早棒随机的问题。
- **什么时候会判错**：① 若品种因重大突发消息以单根极端跳空直接一步到位拉齐所有均线、全程无盘整也无圆弧过渡，在 `orbit_age <= 24` 的前段可能不进 `CS3` 而直接由 `CS4` 承接；② `CS6` 深蹲重启若遭遇宏观黑天鹅直接砸穿 `50/60 + 120/168` 双底，当根仍需下游入场止损保护。

## 2. 完整数学公式（平移、缩放与多空镜像严格不变）

设原点偏移价 $o_0 = O - C_0,\; h_0 = H - C_0,\; l_0 = L - C_0,\; c_0 = C - C_0$，方向极性 $\sigma \in \{+1, -1\}$，真实波幅 $\text{ATR}_{14}[t]$，单均线无量纲平滑速度 $u_p[t] = \sigma \cdot \bar{v}_p[t]$（来自 `ma_primitives`），固有力臂归一化张口 $\widetilde{G}_{a,b}[t] = \dfrac{\sigma(M_a[t] - M_b[t])}{\kappa_{ab}\,\text{ATR}_{14}[t]}$，$\kappa_{ab} = \dfrac{b-a}{2(ab)^{1/4}}$：

1. **双母体溯源算子（`GEN_CONS_BREAKOUT` $\cup$ `GEN_SWEEP_OR_ARC`）**：
   - **母体 A（盘整破箱 `G0a`）**：`consolidation_breakout_fsm/v1` 处于同向离箱态 $S_{\text{cons}}[t] = C_2 \land d_{\text{dep}}[t] = \sigma$，或刚脱离 $C_1$ 且 $\sigma(c_0[t] - M_{20}[t]) > 0.25\,\text{ATR}_{14}[t]$；
   - **母体 B（海龟汤扫盘与均线圆弧翻转 `G0b`）**：ATR 归一化多尺度假破扫盘（$W \in \{20, 40\}$，刺破前极值 $> 10^{-6}\text{ATR}$ 且收盘收回 $> 10^{-6}\text{ATR}$）配合 `ma_primitives/arc.py` 在 $p \in \{20, 35, 60\}$ 上的同向翻转圆弧 `rev_arc` 或圆弧转直线 `arc_to_line`（且 $\sigma(c_0[t] - M_{20}[t]) > 0$）。
2. **Stage 1 快线拉起联动（`CS2_FAST_PULL_IGNITE`）**：
   $$\widetilde{G}_{5,10}[t] \ge 0.12 \;\land\; \widetilde{G}_{10,20}[t] \ge 0.15 \;\land\; u_{10}[t] \ge 0.22 \;\land\; u_{20}[t] \ge 0.08 \;\land\; \sigma(c_0[t] - M_{20}[t]) > 0$$
3. **无 $\Delta\text{ATR}$ 畸变的慢层纯运动学追赶速度差**：
   $$\Delta a_{50,60}[t] = \sigma\!\left(\frac{\bar{v}_{50}[t]}{\sqrt{50}} - \frac{\bar{v}_{60}[t]}{\sqrt{60}}\right)$$
   当 $M_{50}$ 尚在 $M_{60}$ 下方但 $\Delta a_{50,60}[t] > 0$ 时，表示 `MA50` 正以更快同向速度向 `MA60` 收敛金叉，不受波动率收缩干扰。
4. **三种数学刻画对决（`F1 / F2 / F3`）**：
   - **`F1_MilestoneRelay_Latch`（里程碑计时接力）**：在 `T1` 要求 $t - \tau_{\text{gen}} \le 65 \land t - \tau_{\text{fast}} \le 28 \land \text{orbit\_age}[t] \le 24$ 且 $u_{35}[t] \ge 0.25 \land (u_{50}[t] \ge 0.05 \lor (u_{50}[t] \ge -0.05 \land \Delta a_{50,60}[t] > 0))$；
   - **`F2_CrossScale_FluxGradient`（跨层能量通量传导 · 默认主刻画）**：在 `F1` 因果链基础上叠加跨层通量约束 $\widetilde{G}_{10,20}[t] \ge 0.35 \land \widetilde{G}_{20,35}[t] \ge 0.20 \land u_{20}[t] \ge 0.25 \land u_{35}[t] \ge 0.28 \land (u_{50}[t] \ge 0.08 \lor (u_{50}[t] \ge -0.03 \land \Delta a_{50,60}[t] > 0.008))$；
   - **`F3_StrictSweepOrBox_Fresh`（严格扫盘/破箱溯源 + 账龄硬上限）**：`G0b` 强制要求存在真实 `20/40` 棒假破扫盘（或 `rev_arc ∩ arc_to_line` 双确认），且将 `orbit_age > 30` 一律标为高龄期。
5. **`T4` 双慢底深蹲重启态（`CS6_T4_SQUAT_FLOOR_RESUME`）与末浪衰竭标志（`is_late_exhaust`）**：
   - **`CS6`**：当前处于 `STK_T4_FLOOR_WITHOUT_2035` 且未形成反向 `20-35` 轨道（$\neg\text{act}_{2035}^{(-\sigma)}[t]$），距最近一次活跃轨道 `CS3/4/5` 棒距 $0 < t - \tau_{\text{orb}} \le 45$，慢底不坠且价格与内层 `(10,20)` 重归顺向（$u_{50}[t] \ge 0 \land (u_{50}[t] \ge 0.05 \lor u_{120}[t] \ge 0.05) \land \sigma(c_0[t] - M_{50}[t]) \ge -0.25\,\text{ATR}_{14}[t] \land \sigma(c_0[t] - M_{20}[t]) > 0 \land \widetilde{G}_{10,20}[t] \ge 0$）、`MA35` 未反转（$u_{35}[t] \ge -0.08$），且前锋快线重归同向（$u_5[t] > 0.05 \land (\widetilde{G}_{5,10}[t] > -0.10 \lor u_{10}[t] > 0)$）；
   - **`is_late_exhaust`**：在 `T2/T3` 内满足 $\text{orbit\_age}[t] > 30$ 且出现跨层通量倒挂（$\widetilde{G}_{20,35}[t] \ge 1.10 \land \widetilde{G}_{5,10}[t] \le 0.18 \land \Delta_2\widetilde{G}_{10,20}[t] < -0.03$）或 `(10,20)` 已完结 $\ge 2$ 囊且进入 `PS3/PS4` 深缩口。


---

## 3. `ma_cascade_v2.py`（4 原子状态机 + 薄级联编排器升级版）

> 严格保持 `ma_cascade_v1.py`（`bffe6d3a7372`）原封不动，在共享 `ma_primitives` `pctx`（`SMA5..168` 与 `ATR14` 仅计算 1 次）之上组装 4 盏正交原子状态灯：
> 1. **`box_ma_comp_v1`（母体 A）**：`MA5..60/120` 带宽压缩拧绳 + 实体框收盘破沿（在未破箱沿的 `BC1_ACTIVE_COIL` 内阻断箱内反弹造成的假 `T1`）；
> 2. **`staircase_comb_v1`（母体 C）**：因果 `ATR` 分形 `HH-HL` 低点抬高破前高 + `comb6` 顺向对数棘轮递增（覆盖 `MO2612-C-6000 3m 09:33~11:03` 并消除 `10:18` 回调熄火）；
> 3. **`wave1_deduction_v1`（第一波预备灯）**：层流效率 $e_{\text{tr}}$ + 精确闭式解零前视 10 棒必成轨回撤底线 $C_{\text{crit}}$（拦截 `sn2612P 3m 09:00` 锯齿弱波，提前上膛 `22:27` 与 `碳酸锂 60m 10-16` 首波回踩）；
> 4. **`ma60120_bridge_v1`（`T2.5` 顺向扇形承接桥）**：零窄距上限的双线顺向零麻花扇形走廊，填平 `50/60`（滞后 `27b`）与 `120/168`（滞后 `71b`）之间的 `44` 棒中段断层。
>
> **八阶因果状态编码（`CSV2_0 .. CSV2_7`）**：
> - `0: CSV2_0_IDLE_OR_CHOP` · `1: CSV2_1_GENESIS_BUILD` · `2: CSV2_2_PREORBIT_OR_STAIR_ARMED`（首波抵扣预备灯 / 阶梯理顺期） · `3: CSV2_3_EARLY_T1_ORBIT_LEAD`（`20-35` 初成轨） · `4: CSV2_4_FLOOR_5060_T2`（`50/60` 窄底） · **`5: CSV2_5_BRIDGE_60120_T25`（`60-120` 顺向扇形承接桥）** · `6: CSV2_6_GRAND_120168_T3`（`120/168` 双底） · `7: CSV2_7_SQUAT_FLOOR_RESUME_CS6`（慢底深蹲重启）。


---

## `ma_cascade_v3`（[`ma_cascade_v3.py`](ma_cascade_v3.py) · 2026-11-30 升级说明）

保持 `ma_cascade_v1.py` 与 `ma_cascade_v2.py` 冻结不动，针对 `11-28 蓝图` 与 `Run 256` `L2` 交叉体检暴露的三处机制盲区做正交升级：

1. **旧 `120/168` 滞后假冲突释放（`stale_120_released`）**：
   $$\text{stale\_120\_released}(t, \sigma) = \text{act}_{20,35}(t, \sigma) \land \neg\text{act}_{50,60}(t, -\sigma) \land \sigma(C_t - \text{MA}_{60,t}) > 0 \land \sigma(\text{MA}_{20,t} - \text{MA}_{60,t}) > 0 \land u_{35}(t, \sigma) > 0$$
   命中时解除旧波 `f120_opp` 的 `STK_T6_CONFLICT` 封锁，升入 `T2 / T2.5` 或 `Early_T1`。
2. **`T2.5` 承接桥非对称迟滞锁存 `[0.08, 0.15]`（防大好 K 撑大 `ATR14` 自残闪退）**：
   点亮门槛维持 `0.15` 不变；一旦 $t-1$ 已点亮 `CSV3_5_BRIDGE_60120_T25`，只要 `act_2035` 在位、五线严格顺排（$\sigma\text{MA}_{10} > \sigma\text{MA}_{20} > \sigma\text{MA}_{35} > \sigma\text{MA}_{50} > \sigma\text{MA}_{60}$）且 $u_{50}(t,\sigma) \ge 0.08 \land u_{60}(t,\sigma) \ge 0.08$，持续锁存 `T2.5`。
3. **全阶段统一屏蔽未破压缩箱体（`use_full_coil_block`）**：
   修复 `v2` 仅在 `T1` 拦 `BC1_ACTIVE_COIL` 而漏放 `T2/T2.5/T3`（致 `FS3_Core` 在箱内 `126` 笔亏 `-40.88R`）的漏洞：当 `in_unbroken_coil[t]` 为真时，全阶段统一静默输出 `CSV3_0_IDLE_OR_CHOP`，破箱当根无缝恢复原级联锁存。
