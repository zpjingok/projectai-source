# 会话纪要：2026-11-26 `IM 15m` / `SP 10m` `MA5` 急折止损诊断与两年全市场分层审计

> 只读代码与回溯诊断（零 `.py` 改动、零触碰 `live_monitor/`、`Val_Look=0, MT4_Look=0`）。已按 `D-77` 追记入 [`quant_lib/entries/s_curve/samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/samples_pool.json)（键名 `evo2_ma5_kink_im15m_sp10m_audit_20261126`）。

## 1. 两笔实盘预备役止损单拆解
1. **`inc:cand_scurve_evo2_full_routed:KQ.i@CFFEX.IM:15m:1795512600:long`**（`2026-11-24 09:30`）：
   - **归属**：[`cand_scurve_evo2_full_routed.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/strategies/cand_scurve_evo2_full_routed.py) 的副核 `Tier_B`（`5-10-20 Track1_B4`, `StepBE+TB1r`, `0.5R`），未进入 `Gold_A_IT`。
   - **成因**：`t0=11-23 13:00` → `t_pk=14:15`（`s1_len=5`）→ 回踩仅 `s2_len=3` 根（`vf5: +0.361 -> +0.165 -> -0.079`），次日早盘 `09:30` **`+158.9` 点（`+2.13 ATR`）高开跳空**直接将 `MA5` 单根从 `-0.079` 硬拽到 `+0.367`（`dvf_turn=+0.446 ATR`、`fl5 c_curv=0.062`），`stop0=5651.8`（`risk=189.7pt = 948t = 2.55 ATR`），且 `n_ma_pos=4/8` 顶着 `D8_big_wall`（`MA60=5720.0 / MA120=5946.8` 压顶）。入场即阴跌，第 `12` 根打原生止损 **`-1.0021R`**。
2. **`inc:cand_scurve_evo2_full_routed:KQ.i@SHFE.sp:10m:1795512600:long`**（`2026-11-24 09:30`）：
   - **归属**：主核 `Tier_A`（`5-10-20 Track1_B4`, `W3+SD2`, `1R`），双核与单核轨道均有触发。
   - **成因**：`t0=11-23 22:20` → `t_pk=11-24 09:00`（`s1_len=4`）→ 回踩 `s2_len=3` 根（`vf5: +0.308 -> -0.053 -> -0.152`），`09:30` 一根 `+15` 点（`+1.01 ATR`）大阳线（`O=4614 -> C=4629`）将 `MA5` 猛折向上（`dvf_turn=+0.407 ATR`），使 8 根 K 窗内出现 **4 次 `|Δvf5| >= 0.30` 急折拐角**（`+0.440, -0.298, -0.361, +0.407`），`ma_fluency(5) = M1_JERKY_KINK`（`r2_quad=0.804`, `s_jerk=0.368`, `c_curv=0.077`），`stop0=4607.0`（`22pt = 11t = 1.48 ATR`），第 `11` 根打止损 **`-1.1818R`**。
3. **代码放行机理**（[`v2_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/v2_dual_track_engine.py)）：
   - `_eval_t1_smooth_scurve_v3`（L753-L756）与 `_t2_eval_smooth_base`（L1208-L1210）只要求 `v_now > v_prev` 且 `(v_now - v_min_s2) >= 0.08 * v_max`，**未设单根斜率跳变上限 `dvf_turn`，也不要求谷底平缓过渡**；
   - `_eval_t1_pure_oeq_and_kappa_v2`（L825-L839）的 `kappa_ratio = std(Δvm) / std(Δvf) <= 0.78` 将 `MA5` 二阶差分放进**分母**，`MA5` 越折反而越容易达标。

## 2. 全市场两年统计（`Design_2025_2026 ONLY`, `15` 品种 × `5m..2d`）与预备役 `451` 笔对账
- **基准止损率（不可忽视的基础事实）**：趋势策略即便形态平滑，原生 `-1R` 止损率本来就高——`Gold_Core (N=1259, W3+SD2)` **`SL0(-1R)=66.8%`**（`WR=32.7%`, `Avg2t=+0.369R`, `+464.30R`）；`Tier_B (N=1106, StepBE+TB1r)` **`SL0(-1R)=52.0%`**（`WR=40.5%`, `Avg2t=+0.221R`, `+244.14R`）。
- **结论一：不能一刀切封杀“短回调 + 拐点单棒猛折”，该形态是 `Gold_Core` 高盈区**
  - `Gold_Core` `dvf_turn >= 0.35`（`N=217`）：`SL0=64.5%`（低于 `<0.35` 的 `67.3%`），`Avg2t=+0.453R`。
  - `Gold_Core` 负斜率单棒 V 折翻正（`v5_prev < -0.05 & dvf_turn >= 0.35`, `N=136`）：**`SL0=56.6%`, `WR=43.4%`, `Avg2t=+0.865R (+117.59R)`**（预备役 `N=45`：`SL0=40.0%`, `WR=60.0%`, `Avg2t=+0.777R`）。
  - `Gold_Core` `5_10_20 & s2_len <= 3 & dvf_turn >= 0.35`（`N=35`）：**`SL0=54.3%`, `WR=45.7%`, `Avg2t=+1.248R (+43.67R)`**。
  - **典型大盈反例**：`SHFE.sn 15m 2025-11-28 11:15`（`+20.09R`, `k30=4, dvf=+0.51`）、`DCE.p 5m 2026-11-17 21:05`（`+5.61R`, `rq=0.475`）、`SHFE.br 240m 2025-09-29 20:00`（`+5.06R`）、`SHFE.br 5m 2026-04-10 09:30`（`+4.84R`）。
- **结论二：真正高频失血 / 期望塌陷的三类坏子类**
  1. **开盘跳空硬拽假折**（`gap_1b >= 0.80 ATR`，对应 `IM 15m +2.13 ATR` 跳空）：`Gold_Core`（`N=67`）`SL0=70.1%`, `WR=29.9%`, `Avg2t=+0.131R (+8.75R)`；预备役 `N=18` 仅 `+0.046R (+0.83R)`。
  2. **逆大线 `Tier_B` 下的短回踩急折 / 超宽止损**（对应 `IM 15m`）：`Tier_B 5_10_20 & s2_len <= 3 & dvf_turn >= 0.35`（`N=22`）`MFE<1R=50.0%`, **`Avg2t=-0.039R (-0.85R)`**；`Tier_B stop_atr >= 2.20 ATR`（`N=167`）仅 `+0.070R (+11.73R)`；`Tier_B 5_10_20 Track2_b5`（`N=272`）仅 `+0.010R (+2.84R)`。
  3. **窗口内多次大折角来回锯齿**（`n_kinks_30 >= 3`，对应 `SP 10m 4` 次）：`Gold_Core`（`N=170`）`SL0` 升至 `69.4%`、`WR=30.0%`、`Avg2t=+0.274R`；`fl5 = M0/M1`（`N=928` `+0.317R`）低于 `M2/M3`（`N=331` `+0.513R`）；`Tier_B fl5_rq < 0.88`（`N=423`）降至 `+0.145R`。

## 3. 决策留痕
- 保持 `Evo2` 预备役零代码改动继续攒前向（遵守 `D-68` 不在无组合回测授权下给现役规则堆补丁）；`gap_1b >= 0.80 ATR`（跳空假拐）与 `Tier_B` 超宽止损/逆大线急折可列为未来独立单变量剔除候选。

## 4. `AO 30m / 15m` 补充解剖与“类大河状态机”两年实证核验

### 4.1 `AO 30m` & `AO 15m` 单笔还原（均属 `Tier_B`，单核 `Gold_A_IT` 未触发）
1. **`inc:cand_scurve_evo2_full_routed:KQ.i@SHFE.ao:30m:1795640400:long`**（`2026-11-25 21:00`, `Tier_B 5_10_20 track1_b4`, `StepBE+TB1r 0.5R`, `3` 根打止损 **`-1.10R`**）：
   - 前情从 `2626` 连跌至 `2546`（`-80pt = -9.3 ATR`），`MA60=2584.9(v=-0.12) < MA120=2596.2(v=-0.05) < MA168=2608.5(v=-0.05) < MA300=2624.7`，`n_ma_pos=4/8`（`D8_big_wall`）。
   - `21:00` 夜盘高开 `+9pt`（`O=2571`）冲至 `H=2591` **直接顶进下跌中的 `MA60/MA120` 遭砸盘留下 `11pt`（`1.28 ATR`）长上影**（`C=2580`, `stop0=2560`, `20t = 2.33 ATR`），单根将 `MA5` 拽正（`vf5: -0.25 -> +0.23, dvf=+0.48, rq=0.74`）。`River48=COUNTER_RIVER`, `Local 100/175/300=AGAINST`, `cons_fsm=C0`。
2. **`inc:cand_scurve_evo2_full_routed:KQ.i@SHFE.ao:15m:1795641300:long`**（`2026-11-25 21:15`, `Tier_B 10_20_35 track2_b5`, `StepBE+TB1r 0.5R`, `5` 根打止损 **`-1.10R`**）：
   - 同一根 `21:00` 脉冲的 `15m` 滞后联动：`j-1`（`21:00`）冲高 `2591` 顶到 `MA120/MA168` 收长上影（`1.05 ATR`），`j`（`21:15`）收**阴线 `O=2583 -> C=2580`** 但因 `C=2580 > C[j-10]=2570` 扣抵拉升 `MA10` 触发（`n_ma_pos=6/8, D8_big_wall, stop0=2560`）。`River48=COUNTER_RIVER`, `Local 100/175/300=AGAINST`, `macro_context=M3_DEEP_REV_W1 (net80=-9.69 ATR)`。
- 4 笔问题单中有 `3` 笔（`IM 15m` / `AO 30m` / `AO 15m`）属于仅存在于全双核轨的 `Tier_B`（单核 `cand_scurve_evo2_gold_ait_5m_2d` 均未入场），且 3 笔在本周期上全为 `River48=COUNTER_RIVER` + `Local 100/175/300=AGAINST`；第 4 笔 `SP 10m`（`Tier_A`）为 `River48=INSIDE_TANGLE` + `Local 100/175/300=MX_CHOP`。

### 4.2 两年全市场核验（`Design_2025_2026 ONLY`, `5m..1d`, `j>=302`）与预备役对账
- **`Tier_B K=1`（`N=1079`, `+232.81R`, `Avg2t=+0.216R`）**：
  - `River48 (MA120/168/300)`：`WITH_RIVER` `150t +0.314R (+47.15R)`；`INSIDE_TANGLE` `651t +0.275R (+179.10R)`；**`COUNTER_RIVER` `278t +0.024R (+6.57R)`**（其中大河仍下跌 `v120 < -0.03` 的 `231t` 净亏 **`-6.72R / -0.029R`**；缓跌/阴跌而非 `-4 ATR` 极跌 V 反 `net_pre40 > -4.0 ATR` 的 `226t` 净亏 **`-22.54R / -0.100R`**）。预备役 `N=213` 同口径：`WITH=24t +60.50R (+2.521R)`、`TANGLE=123t +46.33R (+0.377R)`、`COUNTER=66t +2.86R (+0.043R)`。
  - 既有模块 [`big_ma_background/v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/big_ma_background/v2.py)（本周期 `100/175/300 f2_m2`）：**`AGAINST`（`427t`）仅 `+8.13R (+0.019R)`**（预备役 `92t +3.20R / +0.035R`），**`MX_CHOP`（`254t`）仅 `+15.75R (+0.062R)`**；其余 `398t`（`W_TREND + W_PULLBACK + MX_TURN_WITH + MX_TURN_AGAINST`）以 `37%` 单量赚 **`+208.93R (+0.525R)`**（占 `90%` 利润）。
- **`Tier_A K=1`（`N=1054`, `+393.42R`, `Avg2t=+0.373R`）重要反例与防踩坑边界**：
  - **`Tier_A` 的 `Local 100/175/300 = MX_CHOP`（`SP 10m` 所在桶）同样低效**：`90t`, `SL0=70.0%`, 仅 `+2.93R (+0.033R)`；
  - **但 `Tier_A` 的 `Local 100/175/300 = AGAINST` 绝不可禁用**：`44t`（`SL0=54.5%, WR=45.5%`）赚 **`+37.29R (+0.847R/t)`**（大河下方已顺排至 `>=7` 根均线属于真底部大反转）；
  - **不可改用固定 `60m NoAgainst`**：[`Run 233`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_233_evo2_f7b6_regime_gate_bt_ag_explore/report.md) 已证伪固定 `60m G5_S1_NoAgainst`（`SplitBook_ShK1_Cap8` 净亏 `-96.26R`），正确做法是**本周期自相似 `big_ma_background/v2` 分档门控**，或配合 [`Run 234`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_234_evo2_tiered_g4_g8_ablation_ag_explore/report.md) `M7`（`60m G4` 去 `W_PULLBACK/W_BROKEN/MX_CHOP` + `GoldOnly G8`，`SplitBook Cap8` 升至 `+373.69R / +45.51R`）。
- **下一步候选实验**：若 ZPJ 授权，可在 `Design_2025_2026` 上单开一轮对照回测：**本周期 `big_ma_background/v2`（`Tier_B` 禁 `AGAINST+MX_CHOP`，`Tier_A` 仅禁 `MX_CHOP`）** 对比与叠加 `Run 234 M7`（`G4 + GoldG8`）在 `100万 SplitBook Cap8` 上的净增量。

