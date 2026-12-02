# 组合配方｜从行情查实际搭配

周期和离场方案来自各配方声明。预备役列链接到同 ID 的挂载脚本，运行时是否启用须查当次配置。[原有接口文档](README.md) · [策略名册](../../knowledge/STRATEGY_ROSTER.md)

| 配方源码 | 怎样认形和管理持仓 | 周期 | 离场方案 | 用途或挂载 |
|---|---|---|---|---|
| [cascade_v2_fs3_core_15m_1d_v1](cascade_v2_fs3_core_15m_1d_v1.py) | 趋势逐步成形，按阶段放行快 S 弯或贴轨好 K，离场也随阶段切换。 | 15m, 30m, 60m, 120m, 240m, 1d | `StageRouted_W3SD2_ORX6` | [预备役](../../live_monitor/incubator/strategies/cand_cascade_v2_fs3_core_15m_1d.py) |
| [cascade_v2_p3_fs3_swing_60m_1d_v1](cascade_v2_p3_fs3_swing_60m_1d_v1.py) | 只在波段中后段找快 S 或贴轨好 K，随后沿轨保护持仓。 | 60m, 120m, 240m, 1d | `OrbitRail_ORX6_Baton` | [预备役](../../live_monitor/incubator/strategies/cand_cascade_v2_p3_fs3_swing_60m_1d.py) |
| [cascade_v3_p3_fs3_swing_60m_1d_v2](cascade_v3_p3_fs3_swing_60m_1d_v2.py) | 沿用波段中后段贴轨好 K 与 ORX6 离场，比 v1 增补全阶段禁未破横盘箱体、并放行已越 MA60 的新趋势（解除旧 120/168 假冲突）。 | 60m, 120m, 240m, 1d | `OrbitRail_ORX6_Baton` | [预备役](../../live_monitor/incubator/strategies/cand_cascade_v3_p3_fs3_swing_60m_1d_v2.py) |
| [highwr_evo3_icr_scs_dualspeed_v1](highwr_evo3_icr_scs_dualspeed_v1.py) | 按周期正交路由 `EVO3 v2` 双线 S 弯主力与非重叠窗口 `ICR v2` 空中加油、`SCS v2` 陡峭同拐补频，持仓按有无大轨/先后圆弧自动分流 1 手慢骑或局部停滞快收。 | 3m, 5m, 10m, 30m, 60m, 120m, 240m, 1d | `DS1_DualSpeed_RunnerHold_BurstHarvest` | 研究配方 |
| [highwr_routed_v2_x0_3m_1d_v1](highwr_routed_v2_x0_3m_1d_v1.py) | 沿用三入场分周期正交路由（去 `15m`），改配 1 手阶梯保本追踪离场吃肥尾（`Run 265/270` 全口径高收益主炮）。 | 3m, 5m, 10m, 30m, 60m, 120m, 240m, 1d | `DualSpeedV3_X0_StepBE` | [预备役](../../live_monitor/incubator/strategies/cand_highwr_routed_v2_x0_3m_1d.py) |
| [highwr_evo3_ds4_3m_1d_v1](highwr_evo3_ds4_3m_1d_v1.py) | 仅取纯双线 S 弯主力 `EVO3 v2`（去 `15m`），配 1 手覆盖 `2t` 成本的 `+0.65R` 净赚锁利离场 `DS4`（`Run 270` `54.8%` 高胜率低回撤狙击轨）。 | 3m, 5m, 10m, 30m, 60m, 120m, 240m, 1d | `DualSpeedV3_DS4_ProfitLock065` | [预备役](../../live_monitor/incubator/strategies/cand_highwr_evo3_ds4_3m_1d.py) |
| [orbit2035_lead_reentry_x0_60m_1d_v1](orbit2035_lead_reentry_x0_60m_1d_v1.py) | 零魔数 3 态 20-35 轨道领航再入场：在 `MA20/MA35` 顺排同步推进的中段主浪中，等前棒 `MA3` 跌破 `MA5` 蓄力，再以 7 条纯序不等式触发顺势上车，配 1 手阶梯保本追踪吃波段肥尾（`Run 271 H4B`）。 | 60m, 120m, 240m, 1d | `DualSpeedV3_X0_StepBE` | [预备役](../../live_monitor/incubator/strategies/cand_orbit2035_lead_reentry_x0_60m_1d.py) |
| [ma2035_wedge_pullback_v1](ma2035_wedge_pullback_v1.py) | MA35 拐弯、MA20 穿过 MA35 后等首次回踩，再看 MA3 与 MA5 交叉。 | 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d, 2d | `X-CH3_StepBE` | 研究配方 |
| [ma_lego_arc60_line35_s20](ma_lego_arc60_line35_s20.py) | MA60 从圆弧转直作背景，MA35 走直，MA20 的 S 弯提供触发。 | 5m, 15m, 30m, 60m, 120m, 240m, 1d | `X-CH3_StepBE` | 研究配方 |
| [midtrend_cascade_v2_orx6_v1](midtrend_cascade_v2_orx6_v1.py) | 短线到慢线依次成轨后，等中途快 S 加好 K，沿轨调整保护。 | 15m, 30m, 60m, 120m, 240m, 1d | `ORBIT_RAIL_PUFF_BATON_V2` | 研究配方 |
| [midtrend_cascade_v2_routed_exit_rtg_v1](midtrend_cascade_v2_routed_exit_rtg_v1.py) | 级联背景中加入贴轨好 K；早段和成轨后的仓位采用不同离场。 | 15m, 30m, 60m, 120m, 240m, 1d | `STAGE_ROUTED_WAIT3R_TO_ORX6_V1` | 研究配方 |
| [midtrend_cascade_v2_stage_spec_v1](midtrend_cascade_v2_stage_spec_v1.py) | 比较每个阶段放行哪类快 S 或贴轨信号，再按阶段管理持仓。 | 15m, 30m, 60m, 120m, 240m, 1d | `STAGE_ROUTED_WAIT3R_TO_ORX6_V1` | 研究配方 |
| [midtrend_orbit_stack_s_v1](midtrend_orbit_stack_s_v1.py) | 多层轨道配合后等快 S 与好 K，采用第一版轨道止损。 | 15m, 30m, 60m, 120m, 240m, 1d | `ORBIT_RAIL_RATCHET_V1` | 研究配方 |
| [scurve_c8_3m_early_climax_v1](scurve_c8_3m_early_climax_v1.py) | C8 入场后仅三分钟仓启用早段暴冲快收，其余周期沿用基础离场。 | 3m, 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d, 2d | `Wait3R_No48_Routed3mEC4` | 研究归档 |
| [scurve_climax_orbit_routed_v1](scurve_climax_orbit_routed_v1.py) | S 弯入场后区分沿轨推进和暴冲离轨，离轨时用 MA3 快收。 | 3m, 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d, 2d | `Wait3R_No48_CX1` | 研究配方 |
| [scurve_evo2_full_routed_5m_1d_v1](scurve_evo2_full_routed_5m_1d_v1.py) | 纳入趋势核心和补充分支，根据入场层级选择保护规则。 | 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d | `TierRouted_W3SD2_SBTB1r` | [预备役](../../live_monitor/incubator/strategies/cand_scurve_evo2_full_routed.py) |
| [scurve_evo2_full_routed_5m_1d_v2](scurve_evo2_full_routed_5m_1d_v2.py) | 沿用全分支版，增加较大尺度双 K 假突破过滤。 | 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d | `TierRouted_W3SD2_SBTB1r` | [预备役](../../live_monitor/incubator/strategies/cand_scurve_evo2_full_routed_v2.py) |
| [scurve_evo2_gold_ait_5m_2d_v1](scurve_evo2_gold_ait_5m_2d_v1.py) | 只取趋势核心，采用 Wait3R 和 MA10 失速保护。 | 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d, 2d | `Wait3R_No48_SD2` | [预备役](../../live_monitor/incubator/strategies/cand_scurve_evo2_gold_ait_5m_2d.py) |
| [scurve_evo2_gold_ait_5m_2d_v2](scurve_evo2_gold_ait_5m_2d_v2.py) | 在趋势核心版上增加较大尺度双 K 假突破过滤。 | 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d, 2d | `Wait3R_No48_SD2` | [预备役](../../live_monitor/incubator/strategies/cand_scurve_evo2_gold_ait_5m_2d_v2.py) |
| [scurve_evolved_v2_routed_v1](scurve_evolved_v2_routed_v1.py) | 把趋势核心和可选补充分支接到不同离场规则。 | 3m, 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d, 2d | `TierRouted_Wait3R_StepBE` | 研究配方 |
| [scurve_v2_t1_5_10_20_e3](scurve_v2_t1_5_10_20_e3.py) | 取 MA5、10、20 稳定加速分支，冲高遇阻后收紧保护。 | 5m, 10m, 15m, 30m, 60m, 120m | `StepBE_No48_E3` | [预备役](../../live_monitor/incubator/strategies/cand_scurve_v2_t1_5_10_20_e3.py) |
| [scurve_v3_c8_non_v2_v1](scurve_v3_c8_non_v2_v1.py) | 先查 C8 候选，再剔除最近已被 v2 命中的位置，以研究新增机会。 | 3m, 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d | `X-CH3_Wait3R` | 已归档（`D-81`） |
| [smalltf_cascade_v2_w1_subledger_v1](smalltf_cascade_v2_w1_subledger_v1.py) | 小周期第一波推进后检查是否有条件成轨，另设子账本跟踪。 | 3m, 5m, 10m | `ORBIT_RAIL_ORX6_SMALLTF_V1` | 研究配方 |

[行情背景](../regimes/README.md) · [入场触发](../entries/README.md) · [持仓离场](../exits/README.md) · [组合配方](../strategies/README_NAVIGATION.md) · [技术总索引](../INDEX.md)
