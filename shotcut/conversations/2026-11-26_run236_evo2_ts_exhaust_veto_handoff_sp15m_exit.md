# 会话纪要：Run 236 `Evo2` 零 `MA100/175/300` 海龟汤与均线乏力拦截、交接升级及 `SP 15m` 复盘（`2026-11-26`）

## 1. 核心决定与边界
- **废除 `MA100/175/300`**：确认为 `Run 228` 按股指“每日 5 根 `60m`”把 `1d 20/35/60` 乘 `5` 的换算值，未出自 ZPJ 样本；本轮起剔除，仅使用真实均线（`3,5,10,20,35,50,60,120,168`）与既有纯连续 OHLC 状态机（`turtle_soup_state/v1`、`two_bar_k`、`Unified_Exhaust_FSM`、`ma_puff_shrink_fsm/v1`、`PDK`、`MA_Spoon`）。
- **零改动冻结底座**：所有既有 `.py` 源码与 `live_monitor/` 零改动，`Design_2025_2026 ONLY`（`Val_Look=0, MT4_Look=0`）。

## 2. ZPJ 实盘案例诊断：`SP 15m` 空单（`1794608100`）
- **信号档案**：`inc:cand_scurve_evo2_full_routed:KQ.i@SHFE.sp:15m:1794608100:short`（`2026-11-13 22:15`, `EVO_TIER_B_V2_EARLY_REV`, `10_20_35`, `Entry=4653.0`, `InitSL=4669.0`, `1R=16.0`），出场规则 `StepBE_No48 + TB1r_Bar10_StallRatchet (scale_m=MA20)`。
- **未在 `13:45~14:30` 离场的两大技术原因**：
  1. **早盘假破冲扫（`bh=4..7`）**：`bh=4 (09:15)` 打出 `UF_S4:B1_TSReject` 与 `PDK`；`bh=7 (10:00)` 下破至 `4593.0`（`MFE=+3.75R`）后收回 `4607.0` 触发 `TB2_RAW_BULL=True`，`3*ATR` 吊灯把止损推到 `4639.71`（`+0.5804R` 净）。
  2. **午后复测失败被 `MA20` 惯性遮蔽（`bh=14..16`）**：`bh=14..15` 二次探底 `4594.0`（距早盘低点差 `1` 点），`bh=16 (14:30)` 收阳 `4611.0` 时 **`Unified_Exhaust_FSM` 明确触发 `UF_S4:B1_TSReject`** 且 `MA10` 已经转负（`ut10=-0.2290`）；但 `scurve_tier_routed_exit/v1.py` ① **没有接入 `UF_S4` / 海龟汤传感钩子**，② **`TB1r` 仅检查 `scale_m=MA20` 的斜率 `ut20 < 0.35`**，而此时 `MA20` 受早盘惯性仍以下行 `ut20=+0.4453 >= 0.35` 未激活棘轮，致使 `bh=18 (21:00 O=4613 H=4660)` 跳高打掉 `4639.71` 吊灯，只拿回 `+0.5804R`。
- **离线反事实对比**：`X1_UFS4_Rat2B` 与 `X2_DoubleTest_Rat2B` 均在 `bh=16` 收紧 2-bar 止损至 `4618.0`，于 `bh=17 (14:45 H=4622)` 出局拿到 **`+1.9375R`**（净挽回 `+1.3571R`）。

## 3. 全市场 `Design_2025_2026` 三轨审计结论（[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_236_evo2_ts_exhaust_veto_handoff_exit_ag_explore/report.md)）
- **基线 `0.00` 差精确复现**：`IndepTF +702.89R (2313t, WR 36.36%)`、`Gold_Cap8 +263.53R (Eq15 +53.69%)`、`SplitBook_ShK1_Cap8 +328.18R (MaxDD 20.62%, Eq15 +63.35%, PF 1.39)`、`SplitBook_Indep_Cap8 +401.32R (Eq15 +96.10%)`。
- **Track I 防追拦截（`H1_Veto=PASS`：仅 `V1_Gold_HTF_OppTB2MA` 过检）**：
  - `V1_Gold_HTF_OppTB2MA`：拦 `84t`（`3.63%`, `WR 22.62%`, `-9.50R`, `H1 -6.29 / H2 -3.21`, `Top5% 98.69%`），`SplitBook_ShK1_Cap8` **`+361.34R (+33.16R, MaxDD 18.02%, Eq15 +79.83%)`**、`Gold_Cap8` **`+280.37R (+16.84R, Eq15 +68.63%)`**、`IndepTF +708.97R (+6.08R)`。
  - **淘汰对照组**：`V2_Gold_SameUF_DZ`（误杀 `595t +177.35R`, `SplitBook -20.86R`）、`V3_Gold_Puff_PB4`（`23t +5.50R`, `SplitBook -10.84R`）、`V4_TierB_SamePDK_Sp_W5`（误杀 `490t +92.36R`, `Top5% 77.39%`, `SplitBook -19.43R`）、`V5_TierB_TS_Against`（误杀 `224t +46.13R`, `SplitBook -32.24R`）。
- **Track II `Tier_B` 反手交接升级（`H2a=PASS · H2b=PASS`）**：
  - `Tier_B IndepTF` 拆解：`HO_ExSp`（`446t`）`StepBE WR 42.38% > Rest 39.24%`，但 `StepBE AvgR` 为 `+0.1011R < Rest +0.3232R`（`W3_SD2` `+0.0861R < +0.3540R` 且偏重 `H2 +35.11R / H1 +3.29R`）。
  - `SplitBook_ShK1_Cap8` 下 `H1c_HO_ExSp_1R_W3`（`343t` 交接升级 `1R + W3_SD2`）达 `+358.28R (+30.10R, Eq15 +71.81%)`；叠加 `V1` 后 `H4_V1_Plus_HO_ExSp_1R_W3` 达 **`+387.46R (+59.28R, MaxDD 18.45%, Eq15 +83.60%, PF 1.42)`**。
  - **风险提示**：`SplitBook_Indep_Cap8` 下把交接单切换 `Wait3R+SD2` 会因占槽拒单（`183 -> 250`）反降 `-22.98R ~ -42.87R`；纯提仓保留短快退的 `H3_V1_Plus_HO_ExSp_1R`（`+370.19R ShK1 / +380.10R Indep / Eq15 +96.12%`）反而在两套流式口径间更稳。
- **Track III 冲扫后 `UF_S4` 离场（`H3_PostTS_Exit=FAIL`）**：
  - `X1a_TierB_UFS4_Rat2B`（配对 `-12.30R`, `81` 笔改 `57` 胜 `24` 劣, `SplitBook_ShK1 -5.91R`）、`X2a_TierB_DoubleTest_Rat2B`（配对 `-8.02R`, `SplitBook_ShK1 -6.92R`）、`X1b/X2b`（`Top5% 91%`, `SplitBook_ShK1 -14.04R / -32.68R`）全面劣于原版 `v1.py`，保留 `scurve_tier_routed_exit/v1.py` 不动。

## 4. 校验与文件清单
- **回测产出**：[`run236_evo2_ts_exhaust_veto_handoff_exit.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_236_evo2_ts_exhaust_veto_handoff_exit_ag_explore/run236_evo2_ts_exhaust_veto_handoff_exit.py)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_236_evo2_ts_exhaust_veto_handoff_exit_ag_explore/report.md)、`results.json`、`samples_manifest.json`（`core_v1 17/17`, `tbk 5/5`, `puff 5/5`, `causal_diff=0`, `none_diff=0.0`, `mirror_diff=0.0`, `report_num_verify=True`）。
- **样本追记**：[`samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_tier_routed_exit/samples_pool.json)（已追记 `SP 15m`）。
- **台账同步**：[`RUN_REGISTRY.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/RUN_REGISTRY.md)（`Run 236`）、[`FINDINGS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md)（`F-181`）、[`NOW.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)。
