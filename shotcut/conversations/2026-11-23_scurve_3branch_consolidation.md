# Run 189 会话记录：三支线 S 形均线识别器同台回测消融与收编决策依据（2026-11-23）

## 1. 已锁定前提与核验事实
- **研究对象（3 条并行 S 弯支线 + 现役对比）**：
  1. 支线 A：`Run 179 -> 180 -> 182 -> 184 -> 185b`（[`stunning_fms_turn_confirm_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_185_stunning_fms_turn_confirm_ag_explore/stunning_fms_turn_confirm_lego.py)）— 原 `scan_series_stunning_relay` 存在 `35.3%` 后验改写前视，Run 189 改用严格因果首中去重封装。
  2. 支线 B：`Run 181 -> 183 -> 185a -> 186 -> 187`（[`anti_parallel_scurve_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore/anti_parallel_scurve_lego.py)）+ 极简对照 `Run 183`（[`steady_accel_scurve_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_183_steady_accel_midline_r3_ag_explore/steady_accel_scurve_lego.py)，剥离 `Run 185~187` 60+ 盲审补丁）。
  3. 支线 C：`V4.7`（[`ma_three_line_s_relay_v3.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/ma_v4_7_rounded_turn_branch_package/ma_three_line_s_relay_v3.py)）— 重粘贴后哈希核验未改：`sha256 = bb57230f1e060ca82c3e965698a404b767acebe44e04dc251d353ad9acd5a76cc`（1,428 行），Run 189 内存替换第 1245–1261 行 `grade` 降序前视改用升序首中去重。
- **ZPJ 拍板范围（方案 1）**：
  - 仅用 `Design_2025_2026`（`2025-01-01` ~ `2026-11-20T02:00:00+08:00`），`Val_Pre2025` 与 `MT4` 严锁（`Val_Look=0, MT4_Look=0`）。
  - 全国内 `15` 主连 × `9` 周期（`Focus 5m~120m` + `Macro 240m~2d`，共 `614,406` K）；仅保留 **`10-20-35`** 与 **`5-10-20`** 双独立分账（**不带 `20-35-60`**）。
  - 主口径：`IndepTF K=1`（`100` 万 RMB / `1R=5000` / 统一回撤极值 ± 1 tick + `U_Gate2`）；辅口径：跨周期 `SharedK1`（大周期优先 + 同 K 去重 + `FreeBE` 解锁）；基准离场：`Wait3R_No48` / `StepBE_No48` / `Wait3R` / `StepBE` / `H3_WithSL`；20 种子同门控随机 RS。

## 2. Run 189 关键数字与文件地图
- **Run 189 目录**：[`2026-11-23_189_scurve_3branch_ablation_ag_explore`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore)（因 `Run 188` 已被另线占用顺延至 `189`）
  - 脚本：[`run189_scurve_3branch_ablation_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore/run189_scurve_3branch_ablation_explore.py)（`sha12=5f73506ddb2d`, `422.28s`）
  - 计划 / 报告 / 结果：[`experiment_plan.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore/experiment_plan.md)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore/report.md)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore/results.json)
- **P0 与对账全过**：`trunc=0`、`v47_slice=0`、`mirror=0`、`2d_leaks=0`、`core_v1 17/17 OK`、`verify_report_numbers_in_json ok=True, missing=[]`；`F3_Clean_10 (974/+118.08R)` & `F4v2_Clean_10 (2862/+415.37R)` 与 `Run 173` 同日盘模拟器 `0.0000R` 差。
- **核心胜负（`Focus U_Gate2 IndepTF Wait3R_No48 / StepBE_No48`）**：
  - **`10-20-35`**：`R185b_b5_10`（`776`, `+204.63R / +0.2637R`, DD `34.40R`, `+47.37%`, 独有 `+59.76R`）全面领先；极简 `R183_B4_10`（`462`, `+127.15R / +0.2752R`, DD `23.89R`, `Macro +55.87R / +1.5519R`）整体胜 `R187_B4_10`（DD `37.45R`, `StepBE -24.11R`）；`V47_NoBgTMA_OK_10` 仅 `53` 笔（81.1% 重叠）；`R185b_b6_10` 淘汰（重叠 79.3% 且独有负）。
  - **`5-10-20`**：现役 `F3_Clean_5`（`-91.07R`）与 `V4.7`（`9~10` 笔全负）淘汰；`R183_B4_5`（`945`, `+401.00R / +0.4243R`, `+87.45%`）总盈利与 `SharedK1 (+284.07R)` 第一，但 `R187_B4_5`（`577`, `+276.76R / +0.4796R`, DD `26.58R`, 独有 `231` 笔 `+56.75R`）靠 AP1/宏观筛选成功去掉 `R183_B4_5` 独有区负累；`R185b_b5_5`（`1,006`, `+272.37R`, `Macro +60.63R`）双线稳正。

## 3. 已完成 · Step A（Run 190）& Step B（Run 191）实证定稿（2026-11-24，`Val_Look=0, MT4_Look=0`）

### Step A · V4.7 形态新原语双标尺独立消融（[`Run 190/report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_190_v47_primitives_dual_ablation_ag_explore/report.md), `F-133`）
- **独立模块**：[`v47_primitives.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_190_v47_primitives_dual_ablation_ag_explore/v47_primitives.py)（`sha12=c7d1762f0f09`）+ [`run190_v47_primitives_dual_ablation_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_190_v47_primitives_dual_ablation_ag_explore/run190_v47_primitives_dual_ablation_explore.py)（`sha12=ecda3408c15e`, `157.9s`），修复 `s_relay_post_scorer.py` 在 `5/10/20` 下 `p_u=max(5,round(0.5*5))==5==p_f` 退化；P0、Run 189 `7/7` 池 `0.0R/0` 笔对账及 `verify_report_numbers_in_json` 全过。
- **逐项淘汰结果（0 项通用原语进入双轨引擎）**：
  - `【已淘汰】` **`+P1_Deduct`（`hat_vF_1 > 0`）**：`0/7 ADMIT`，被拒桶在 `7/7` 池全部战胜放行桶（`R183_B4_5` 被拒 `120` 笔 `+1.3917R`）。
  - `【已淘汰】` **`+P1`（`hat_vF_1 > 0 & sag2 > 0`）**：标尺 1 击穿 `Gold6`（跌至 `5/6` 与 `4/6`，杀 `2/6 r5 good` 卡）；标尺 2 在 `Q1` 截杀高盈亏比右尾爆发单（`R183_B4_5 Q1=+1.1784R/+1.2973R`），把 `R183_B4_10`（`+127.15->+53.88R`, `Macro +55.87->+5.30R`）与 `R185b_b5_10`（`+204.63->+27.66R`）砍崩。
  - `【已淘汰】` **`+P2`（因果弦中线递进）**：标尺 1 使 `R185b_b5 Gold6` 跌至 `5/6`；标尺 2 `0/7` 跨年单调，摧毁 `R185b_b5_10`（`+204.63->+89.08R`, `H1 -0.0142R`）。
  - `【仅单池可选 · 不进双轨引擎】` **`+P3`（修复 `U<F` 时长均衡）**：对 `R183_B4` `0` 拦截冗余，仅对现役预备役 `F4v2_Clean_5` 有效拦截 `23` 笔长滑行亏损单（`-0.8343R`）并提 `Focus +434.17->+448.77R / Eq15 +43.92->+46.01%`。
  - `【不作通用门控】` **`+P4`（`arc_kappa_ratio 0.20..2.80`）**：虽在 `10/20/35` 助 `R185b_b5_10` 略升（`+204.63->+208.12R, DD 34.40->31.86R`），但增 `R183_B4_10` DD（`Eq15 42.37->38.50%`）、大亏 `F4v2_Clean_10`（`-128.74R`），且在 **`5/10/20` `0/4` 误斩急转大赢家**（`R183_B4_5` 被拒 `41` 笔 `+2.5839R`）。

### Step B · 独立零跨引用双轨 S 弯整合引擎（[`Run 191/report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore/report.md), `F-134`）
- **单文件引擎**：[`scurve_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore/scurve_dual_track_engine.py)（`sha12=79686f491857`，仅 `stdlib + numpy`，AST `0` 跨目录引用）+ 验证脚本 [`run191_scurve_dual_track_verify_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore/run191_scurve_dual_track_verify_explore.py)（`sha12=650f8f070f75`, `142.97s`）。
- **核心对账与消融决定**：
  - **P0 & Run 189 精确复现**：`trunc 0/114`、`mirror 0/61`、`core_v1 17/17 OK`、`Track1_B4_10/5` 与 `Track2_b5_10/5` 在 `Focus` & `Macro` 全部 **`0` 笔 / `0.0000R` 差**。
  - `【推翻想法池 #60 AP1 推测 · 剔除】` **单变量叠加 `AP1` 五律反而重伤极简 `Track1_B4`**：`5/10/20` 被拒 `96` 波段净赚 **`+87.45R (+0.9109R)`**，令 Focus 从 `+401.00R (+0.4243R, Eq15 +87.45%, H1 +0.2487)` 跌至 `+307.74R (+0.3612R, H1 -0.0112)`；`10/20/35` 被拒 `44` 波段赚 `+12.00R (+0.2727R)` 且 `Eq15` 降 `42.37% -> 35.66%`。
  - **锁定推荐组合（`Combo_Base` 剔除 `AP1`，严格 `10/20/35` vs `5/10/20` 分账）**：
    - **`10/20/35`**：`Combo_Base`（`Track1_B4_10 + Track2_b5_10` `[j-2, j]` 同事件去重 `1338->1097`, `IndepTF 997` 笔 **`+271.29R (+0.2721R), PF 1.34, DD 42.80R, Eq15 +50.47%`**, `StepBE +226.28R`, `Macro +43.01R`）。
    - **`5/10/20`**：Focus 主推单轨 **`Track1_B4_5`**（`945` 笔 **`+401.00R (+0.4243R), PF 1.52, DD 36.51R, Eq15 +87.45%`**, `StepBE +358.78R`），Macro 主推 **`Track2_b5_5`**（`68` 笔 **`+60.63R (+0.8916R)`**）。

### MT4 `H3 + C1` 跨市场验证（[`MT4-007/report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/mt4_runs/2026-11-24_MT4-007_scurve_dual_track_h3_c1_ag/report.md), `F-135`, `H3+C1 Look_Count=7`, `H1/H2/C2~C5=0`）
- **脚本与自检**：[`mt4_007_scurve_dual_track_validation.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/mt4_runs/2026-11-24_MT4-007_scurve_dual_track_h3_c1_ag/mt4_007_scurve_dual_track_validation.py)（`sha12=ea6028fd847d`, `129.9s`, `4,156` 笔 `K=1`），P0（Vault 越界 `0`、`30` 点截断 `0/1060`、镜像 `0/71`、`sim_sym 0.0`、`core_v1 17/17 OK`、`verify_report_numbers_in_json ok=True`）全过。
- **核心分化**：
  - **`10/20/35` 全系列在 MT4 `XAU_OIL` 全部失败**：`Combo_Base_10`（`IndepTF Stop8t -54.83R / U2 -76.85R`, `SharedK1 -26.52R / -66.70R`）、`Track1_B4_10`（`-21.53R`）、`Track2_b5_10`（`-49.81R`）在 `XAU_OIL All6TF` 均负，不如 `MT4-006 F4v2_Clean (+22.80R)` 与 `E1_Orig (+19.82R)`。
  - **`5/10/20 Track1_B4_5_U2_StepBE` 是唯一通过金+油双品种、双窗与双向稳健检视的候选**：
    - `XAU_OIL All6TF`：`IndepTF` `220t +34.48R (+8.64%/y, Harsh +24.27R, DD 8.72%, PF 1.26, 19/20, z=+2.08, H3 +20.75 / C1 +13.73)`；`SharedK1` `207t +36.82R (Harsh +27.28R, DD 7.61%, Eq15 +18.18%, PF 1.30, 20/20, L:+21.30/S:+15.52)`。
    - 分品种：`XAUUSD SharedK1 140t +28.22R (Harsh +21.78R, 19/20)`、`OILUSD SharedK1 67t +8.60R (Harsh +5.50R, 19/20)`；周期主要靠 `15m`（`+38.55R`），`MTF_4TF`（`30m~1d`）保持正（`+10.44R / Harsh +6.30R`），但 **`5m`（`-14.51R`）与 `USDCNH`（`-22.06R / SharedK1 -17.83R`）明确亏损**（`All3 SharedK1 +19.00R, Harsh +5.07R`）。
  - **`Track2_b5_5` 国内 `Macro_2TF` 结论外盘失灵**：仅 `13t -6.89R (Wait3R) / -4.44R (StepBE)`；`Focus_4TF Stop8t +33.92R` 但在 `OILUSD` 上 `H3 +34.17R -> C1 -16.93R`、过 `U2` 降为 `+4.51~+7.65R`（`Harsh` 负）。

### Run 192 · B1 共享稳进块固定决策 K `atr[j]` 单变量消融（[`Run 192/report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_192_b1_fixed_atrj_ablation_ag_explore/report.md), `F-136`, **`KEEP_BASE`**, `Val_Look=0, MT4_Look=0`）
- **脚本与自检**：[`b1_atrj_ablation_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_192_b1_fixed_atrj_ablation_ag_explore/b1_atrj_ablation_engine.py)（`sha12=103c518d9605`, 只读包装 Run 191）+ [`run192_b1_fixed_atrj_ablation_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_192_b1_fixed_atrj_ablation_ag_explore/run192_b1_fixed_atrj_ablation_explore.py)（`sha12=6c58317ee287`, `292.92s`）；P0、Run 191 `Base` 零误差对账（`dN=0, dR=0.0000R`）及 `verify_report_numbers_in_json ok=True` 全过。
- **关键结果（`Base` vs `A: keep_fixed_atrj` vs `B: all_fixed_atrj`）**：
  - **样本核验**：`S-0599 @GFEX.lc 120m (10/20/35) j=2173` 在 `A/B` 被救回（`keep 0.572 -> 0.608`, `T1=True`）且保 `Gold6=6/6`，`8` 个 `STR-V2-0012` 样本 `20/35/50` 命中不变；但 **`All12` 从 `12/12` 退化至 `11/12 (A 丢 S-0659)` / `10/12 (B 再丢 S-0476)`**。
  - **14 队列（`65 good / 47 bad`, 忽略 `163` 未标）**：`(5/10+10/20)` `Combo_Union` 从 `48/65 good, 7/47 bad` 恶化为 `A 47/65 good, 8/47 bad`（`+R176/+R186` 坏卡、丢 `R179` 好卡）及 `B 47/65 good, 9/47 bad`；`20/35/50` 零变动（`2/65 good, 1/47 bad`）。
  - **`Design_2025_2026` 三尺度净收益（`Combo_Base IndepTF K=1 Wait3R_No48`）**：`All_9TF` `Base +996.29R (1t +1193.47R)` → `A +928.20R (Δ2t -68.09R)` → `B +915.62R (Δ2t -80.67R)`；其中 **`10/20/35`** `A` 净亏 `-63.84R`（`Added 123 笔 -13.21R` vs `Dropped 118 笔 +50.63R`），全三尺度所有 `Added` 桶均亏；`20/35/50 Track2_b5 All_9TF 2,177 笔 +222.53R` 不受 B1 影响。
- **结论**：**严格保留 `Base`（`KEEP_BASE`），不动 [`scurve_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore/scurve_dual_track_engine.py)。** 未来若需彻底改用零 `ATR` 几何保持率，按**想法池 `#61`** 显式解耦 `dMA[x]/dMA[x_pk]` 与独立波动率收缩门控后再验证。

### Run 193 · S2 谷底前滑窗假反冲国内单变量消融（[`Run 193/report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_193_s2_pre_vmin_fake_rebound_ablation_ag_explore/report.md), `F-137`, **`KEEP_BASE`**, `Val_Look=0, MT4_Look=0`）
- **脚本与自检**：[`s2_fake_rebound_ablation_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_193_s2_pre_vmin_fake_rebound_ablation_ag_explore/s2_fake_rebound_ablation_engine.py)（`sha12=f7bdaed0dad1`, 只读包装 Run 191）+ [`run193_s2_fake_rebound_ablation_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_193_s2_pre_vmin_fake_rebound_ablation_ag_explore/run193_s2_fake_rebound_ablation_explore.py)（`sha12=d6d97758e9a5`, `164.01s`）；P0、Run 191 `Base` 零误差对账（`dN=0, dR=0.0000R`）与 `verify_report_numbers_in_json ok=True` 全过。
- **关键结果（`Base / F1_08 / F1_10 / F1_12 / F2_Raw10 / F3_Any`）**：
  - **标尺 1（14 队列）**：`F1_FakeReb10` 保 `Gold6=6/6, All12=12/12`，但在 `14` 队列误杀 `5` 张好卡（`48->43`），仅多拦 `1` 坏卡（`7->6`）；`F2_RawReb10` 丢 `S-0060` 破 `Gold6`。
  - **国内 `Design_2025_2026`（`Focus_5m_120m Wait3R_No48`）**：① **`5/10/20` 完全失灵**：`Track1_B4_5` 净亏 `-1.55R`（`All_9TF -5.90R`, `StepBE -3.70R`），`Track2_b5_5` 被误杀 `23` 笔大赚 `+21.58R` 致亏 `-18.28R`，`Combo_Base_5` 净亏 `-24.78R`；② **`10/20/35` 分化**：`Track1_B4_10` 虽正 `+9.36R`（`Eq15 +42.37->+54.18%`），但 `H1_2025` 被拦桶仍赚 `+12.21R`，且 **`Track2_b5_10 -22.01R`**、**`Combo_Base_10 -23.23R`**、仅滤轨 1 的 **`Combo_T1Only_10 -0.03R`**（被 `Track2` 替补 `-13.66R` 归零）。
- **结论**：**国内主引擎保持 Run 191 `KEEP_BASE` 不变。**

### Run 194 · 想法池 `#61` B1 纯几何斜率保持率与显式波动率门控解耦消融（[`Run 194/report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_194_b1_geo_vol_decouple_ablation_ag_explore/report.md), `F-138`, **`KEEP_BASE`**, `Val_Look=0, MT4_Look=0`）
- **脚本与自检**：[`b1_geo_vol_decouple_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_194_b1_geo_vol_decouple_ablation_ag_explore/b1_geo_vol_decouple_engine.py)（`sha12=189b99df508e`, 只读包装 Run 191）+ [`run194_b1_geo_vol_decouple_ablation_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_194_b1_geo_vol_decouple_ablation_ag_explore/run194_b1_geo_vol_decouple_ablation_explore.py)（`sha12=237790b348ac`, `152.72s`）；保留 Run 191 `smooth_decel_ok / drop_after / dead_flat` 地板不变，仅将斜率保持率解耦为纯零 ATR `keep_geo = dMA_min_after / dMA_max` 并单消融 `V1(atr[j]/atr[pk_raw])`、`V2(mean_atr_S2/mean_atr_S1)` 与 `V3(atr[j]/atr[t_pk])`；P0（`0/154` 缓存、`0/864` 截断、`0/414` 镜像、`core_v1 17/17 OK`）、Run 191 `Base` 对账（`dN=0, dR=0.0000R`）及 `report_num_verify=True` 全过。
- **关键结果（`0/9` 变体达准入线，想法池 `#61` 证伪淘汰）**：
  - **标尺 1**：`G0_PureGeo` 与 `G1_Rel42` 救回 `S-0599 @120m j=2173`（`keep_dyn 0.572 -> keep_geo 0.608`, `V1=0.956`）并保 `Gold6=6/6, All12=12/12`，但 `14` 队列新增坏卡（`7->9/11`）；所有 `V1<=1.15` 击穿 `All12`（丢 `S-0659`），所有 `V1<=1.05` 与 `V2<=1.10/1.05` 击穿 `Gold6`（`5/6`）。
  - **连续 `5` 分位诊断**：`keep_geo` 与 `V1/V2/V3` 的 Spearman `rho` 全近零（`-0.0292 ~ +0.0810`），且 `keep_geo` 跨尺度反向（`10/20/35` 最优在浅降 `Q1`: `Track1 G1 +0.661R`, `Track2 Base +0.914R`；`5/10/20 Track1 Q1` 最差 `+0.058R`）。
  - **回测劈裂**：`G0_PureGeo` 升 `5/10/20 Track1 +18.91R` 却毁 `10/20/35 Track1 -21.83R`（误丢 `19` 笔 `+20.23R/+1.0650R`）与 `5/10/20 Track2 -10.52R`；`G1_Rel42` 救回 `10/20/35`（`Track1 +18.19R / Combo +35.91R`）却毁 `5/10/20`（`Track1 -26.92R / Combo -25.40R`）；`V2<=1.10/1.05` 全轨大幅回撤亏损（`-14R ~ -156R`），`G0_V1_115` 丢 `S-0659` 且 `10/20 Track1 -21.54R`。
- **结论**：**正式放弃想法池 `#61`，维持 Run 191 `Base` 原版不动。**

### Run 195 + MT4-008 · `D-75` 连续 K 线棒序（去自然时间 `max_gap` 切段）国内与 MT4 `H3 + C1` 双市场验证（[`Run 195 report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore/report.md) · [`MT4-008 report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/mt4_runs/2026-11-24_MT4-008_d75_continuous_bar_no_maxgap_h3_c1_ag/report.md) · `F-139`）
- **口径与代码**：按 [`D-75`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/DECISIONS.md#L21-L24) 以 [`d75_continuous_bar_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore/d75_continuous_bar_engine.py)（`sha12=3cb1f196ba37`, 只读包装 Run 191）仅留 `dt <= 0` 倒序保护，移除 `dt > max_gap` 切段，下游公式零改动；不动 `Val_Pre2025`、MT4 `H1/H2/C2~C5` 与 `live_monitor/`。
- **国内 `Design_2025_2026`（`Run 195`, `46a6ba3a4be8`, `195.97s`, P0/Run 191 对账 `dN=0, dR=0.0000R`）**：共 `92` 处 `dt > max_gap` 全在 `2026-02-12/13 -> 2026-02-24` 春节（`10.75~12.00d`）；标尺 1 与 `14Q` 零变化；变动全集中在节后 `+7~+34` 棒内，**`5/10/20 Track1_B4 Focus +16.76R`**（`All_9TF +15.66R`, `SharedK1 +12.61R`）、**`Track2_b5 Focus +11.48R`**（`All_9TF +6.36R`, `Macro_240m_2d -5.12R`）、**`Combo_Base_10 Focus +4.78R`**（`StepBE +6.61R`, `SharedK1 +8.34R`）。
- **MT4 `H3 + C1`（`MT4-008`, `9964cc840430`, `80.57s`, Vault/`MT4-007` 对账 `dN=0, dR=0.0000R`）**：仅 `USDCNH 15m idx=9037` 出现 `1` 处 `12.74d` 切段（`XAUUSD/OILUSD` 全 `6` 周期 `0` 处），全 `20` 池 × `21` 规格 × `IndepTF / SharedK1` 均为 **`dN=0`, `Δ2t=+0.00R`, `ΔHarsh=+0.00R`**。

## 4. 下一步待 ZPJ 拍板
0. **是否发布独立 `v2` 连续棒序双轨引擎（`D-75`）**：Run 195 与 `MT4-008` 已完成双市场全量验证且国内主推组合全正增效、MT4 零回撤损失；请确认是否新开独立版本号文件（如 `scurve_dual_track_engine_v2.py`）固化去除 `max_gap` 切段版本，供后续研究与观察轨使用（Run 191 原文件永久冻结不改）？
1. **国内研究台日常孵化（D-73，不碰实盘/正式影子 `live_monitor/` 26 席）**：是否将 Run 191 原版 [`scurve_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore/scurve_dual_track_engine.py)（`KEEP_BASE`，未做 `atr[j]` 改动）接入国内 `live_monitor/incubator/strategies/` 作为预备役独立信号轨（推荐 3 轨：`Track1_B4_5`、`Track2_b5_5` 与 `Combo_Base_10`）开始日常走势与漏单观察？
2. **MT4 结论与封存纪律（`MT4-007`）**：继续锁死 `C2~C5`（`Look_Count = 0`）；MT4 不推 `10/20/35`、不推 `USDCNH` 与 `5m`；若后续做 MT4 预备役孵化或进一步闭卷验证，仅聚焦 **`Track1_B4_5 + U_Gate2_2t + StepBE` 于 `XAUUSD + OILUSD`（`15m~240m`）**。
3. **国内盲测/闭卷验收（D-61）**：何时批准冻结参数并解锁国内 `Val_Pre2025`（2016~2024）独立闭卷复验？
4. **现役预备役可选消融**：是否另开轻量脚本在 `F4v2_Clean_5` 预备役对比验证 Run 190 唯一跑通单池的 `P3` 时长均衡过滤（`+434.17R -> +448.77R`）？
