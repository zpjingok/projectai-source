# 会话结案纪要：`Run 249` 四盏独立原子状态灯 + `ma_cascade_v2` 薄编排器 Gate 1+2 全市场消融实证（2026-11-28）

## 一、锁定决策与模块哈希清单（`Val_Look = 0, MT4_Look = 0`）
- **架构落地（`D-68 / D-72 / D-75 / D-76 / D-77 / D-78 / D-80`，零固定跨周期对，共享单一 `ma_primitives` `pctx` 一次计算）**：
  1. **原子灯 1**：[`box_ma_comp_v1.py`](../../quant_lib/regimes/box_ma_compression_fsm/box_ma_comp_v1.py)（`SHA12 = e384237d99e4`）— `MA5..60/120` 带宽压缩比 + 抗毛刺实体框 $\max(O,C)/\min(O,C)$ 区分未破箱蓄力 `BC1_ACTIVE_COIL` 与实破箱沿 `BC2_BOX_BREAKOUT`；
  2. **原子灯 2**：[`staircase_comb_v1.py`](../../quant_lib/regimes/staircase_ma_combing_fsm/staircase_comb_v1.py)（`SHA12 = c96902e11b93`）— 因果 `ATR` 分形 `HH-HL` 低点抬高破前高 + `MA5..60` 顺向对数 `comb6` 棘轮递增；
  3. **原子灯 3**：[`wave1_deduction_v1.py`](../../quant_lib/regimes/wave1_deduction_arm_fsm/wave1_deduction_v1.py)（`SHA12 = 7d514911f451`）— 全波层流效率 `e_tr` + `O(1)` 闭式解零前视 10 棒必成轨临界回踩底线 `C_crit` 与安全垫；
  4. **原子灯 4**：[`ma60120_bridge_v1.py`](../../quant_lib/regimes/ma60120_corridor_bridge_fsm/ma60120_bridge_v1.py)（`SHA12 = b574812eef07`）— `T2.5` `MA60-MA120` 扇形顺向承接桥（零窄距宽度上限）；
  5. **薄编排器**：[`ma_cascade_v2.py`](../../quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v2.py)（`SHA12 = 399916ce4957`，原 `ma_cascade_v1.py = bffe6d3a7372` 与其余 `14` 项冻结模块共 `15/15` 哈希零变）；
  6. **体检脚本与报告**：[`run249_modular_4lamps_ma_cascade_v2_gate12.py`](../../quant_lib/backtests/2026-11-28_249_modular_4lamps_ma_cascade_v2_gate12_ag_explore/run249_modular_4lamps_ma_cascade_v2_gate12.py)（`SHA12 = e46634ffb73d`）· [`report.md`](../../quant_lib/backtests/2026-11-28_249_modular_4lamps_ma_cascade_v2_gate12_ag_explore/report.md) · [`result.json`](../../quant_lib/backtests/2026-11-28_249_modular_4lamps_ma_cascade_v2_gate12_ag_explore/result.json)（`12/12` 状态机单测 + `core_v1 17/17 OK`、`SC_evo2 = 2,913` `0` 差对账、`report_num_verify = True`）。

---

## 二、核心结果与单灯消融真相（既有重大突破，也有必须直说的两处排雷）

### 1. 五项预登记裁决全数通过（`5 / 5 PASS`）
- **`Gate_1 = PASS`**：`21/21` 正样本全中（`13/13 STR-V2` + `8/8` 演进/阶梯窗）、`Opp_FP = 0`；`SN 3m Box1` `51/51` 认出 `BC1`、`09:00` 锯齿弱波 **`0` 误触** vs `22:27` 上膛、`MO 3m 10:18~10:27` `4/4` 零掉线；**`9` 段横盘箱体（`645` 根）`CS3_Early_T1` 假阳性从 `26.20% (Raw) / 9.61% (v1)` 压降至 `2.64% (17根)`**（关掉灯 1 `Abl_NoBoxComp` 立刻反弹至 `9.77%` 且 `All8TF` 跌成 `-0.0026R`）。
- **`H_M1 = PASS`（`CS3_Early_T1` 初成轨早捕纯度再涨 `+56%`）**：被拒伪 `T1` (`725t`) 亏 `-0.1283R (H1 -0.2213)`，而 `V2_F2 CS3_Early_T1` 跃升至 **`1,113t +0.2272R (H1 +0.1771 / H2 +0.2746, dedup20 +0.2254R)`**，推动 `15m (-0.0910R -> +0.0360R)`、`30m (-0.0307R -> +0.0382R)`、`Core_15m_1d (+0.0798R -> +0.1285R)` 与 `All8TF Routed (5,058t +0.0425R, ΔSameGate +0.0787R [19/20])` 全线提升。
- **`H_M2 = PASS`（灯 4 `T2.5 MA60-120` 劈开 `T2` 真假鸿沟）**：救回 `12/13` 个 `STR-V2` 样本与 `LC 15m/s60m`、`SN 3m`、`MO 3m` 的慢线断层；在 `Swing 60m..1d` 上把旧 `T2` 一刀劈清：
  - 未成桥 **`T2_5060_Only` (`103t`)：`ret20_2t = -0.2257R`（`dedup20 -0.4306R`）**；
  - 已成桥 **`T25_Bridge_60120` (`231t`)：`ret20_2t = +0.3210R`（`H1 +0.5727 / H2 +0.0757, dedup20 +0.2015R, WR 51.08%`；`60m +0.4980R / 120m +0.2306R / 1d +1.1674R`）**；
  - 双窄底 **`T3_120168` (`315t`)：`ret20_2t = +0.5642R`（`dedup20 +0.4923R, WR 53.97%`）**；
  - 在三均线主核 `SC_Gold_Core` 上，`T25` 达 **`239t +0.4206R`**、`CS6_Squat` 升至 **`135t +0.7847R (dedup20 +0.7950R)`**。
- **`H_M4 = PASS`（三母体全正）**：`Swing` 上 `BoxA (+0.2977R)`、`SweepArcB (+0.2846R)`、`StaircaseC (+0.2776R)` 及**无箱体纯阶梯 `Pure_Staircase_NoBox` (`219t +0.2532R, WR 54.79%, dedup20 +0.3307R`)** 全部显著正期望。

### 2. 单变量消融抓出的两处真实短板（进入 Gate 3 `Run 250` 必须裁剪）
1. **短板 1 — 成轨前 `CSV2_2_PreOrbit_Or_Stair` 不宜直接放行轻量单均线 `FastS` 入场**：
   - 在 `20-35` 尚未真正张开成轨前（`CSV2_2`，`669t`），直接拿单根 `MA5/MA10` 拐头去接录得 `-0.0976R`（其中 `Staircase_HL_Pullback` `153t` 亏 `-0.2340R`），把 `Swing` 总池均值从 `+0.3053R~+0.3374R` 稀释到了 `+0.2731R`；
   - **正确定位**：灯 2（阶梯梳顺）和灯 3（抵扣预备灯）的价值是**做上游母体锁（`ordered_latch`）去解锁 `CS3_Early_T1 (+0.2272R)` 及后续 `T2.5 / T3`**，入场触发必须等进入 **`CS3_Early_T1`（`20-35` 初成轨）及之后**再开火！
2. **短板 2 — 未成 `60-120` 桥的孤立 `T2_5060_Only` 在 `Swing 60m..1d` 为负（`-0.2257R`），小级别 `3m..15m` 低信噪比 `ATR < 15t` 仍负（`-0.1557R` vs `>=15t +0.0997R`）**。

---

## 三、下一步具体行动（待 ZPJ 拍板放行 Gate 3 `Run 250`）
- 锁死上述 `4+1` 状态机模块代码零改动，在 Gate 3 组装配方中直接采用消融验证后的**纯净黄金集 `CS3_Early_T1 ∪ T2.5_Bridge_60120 ∪ T3_120168`（`60m..1d` 再加 `CS6_Squat`；成轨前 `CSV2_2` 仅做上游锁不直开仓，剔除孤立 `T2_5060_Only`）** × `midtrend_fast_s_v1` × **`Run 247` 胜出离场 `ORX6_OrbitHold_PuffV1_Baton`**，在 `Run 250` 实测相对静态 `MT3_T3 + ORX6`（`+392.10R` 袖珍仓基准）的笔数、同门随机净超额与总账户净值增量。
