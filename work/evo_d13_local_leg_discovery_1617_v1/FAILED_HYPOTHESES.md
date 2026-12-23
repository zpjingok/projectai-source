# FAILED_HYPOTHESES — 失败假说、跨年过拟合陷阱与无偏空模型重放审计 (V1.1-RESUME)

## 1. 无偏全流程空模型重放与伪规律上限（§17.2，零预选偏差）

> 20 个独立随机种子按“品种×W1-L大波”整块置换标签（严格保留品种基率与波内时间自相关），对**全部未按结果筛选过的盲态候选池**重放完整的 2016 选优→2017 迁移流程。

| 重放池口径 | 重放规则总数(合格数) | 真实2016 Top1→17 | 空模型Top1→17均值(P95) | 真实2016 Top10均值→17 | 空模型Top10均值→17(P95) | 空模型单条极值P95 | 两年均≥+3pp(真实 vs 空模型均值/最大) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Layer 1 预定义基准池 | 240 (218) | +2.26pp | -0.00pp (+3.34pp) | +0.63pp | -0.05pp (+1.57pp) | +9.63pp | 1 vs 0.55 / 3 |
| 全盲态池 (L1+L2序列+55对) | 10694 (10672) | +0.86pp | -0.00pp (+4.16pp) | +0.31pp | -0.14pp (+1.55pp) | +12.59pp | 228 vs 61.6 / 152 |

- **其他随机对照**：5种子品种内循环时间平移（`P3` 2017均值 AUC = `0.4969` vs 真实 `0.5384`）；5种子波块随机方向翻转对照（按W1-L大波随机翻转方向并取真实反向结局，`P3` 2017均值 AUC = `0.5312`）；5种子独立同分布随机标签对照（`P3` 2017均值 AUC = `0.4975`）；等报警数量 10% 随机抽样基线（报警数 `1024`，随机成功率均值 `24.37%`，P95 `26.18%`）。
- **核心警示**：在 10694 条全盲态池上，2016 排名前 10 规则迁移到 2017 的平均提升（+0.31pp）远低于空模型 P95（+1.55pp），且纯随机噪声本身就能制造出单条 +12.59pp 的 2017 虚假提升。自由探索阶段任何单条表面亮眼规则均必须默认视为待证伪假说。

## 2. 被 2016–2017 实测数据推翻的经典人工假说汇总

1. **假说“11线有序时序传导提供独立于无序状态的显著预测增量（≥+0.010 AUC）”**：被推翻。4周期合并 `ΔOrder = +0.0041`（HGB）、`-0.0023`（T0 E08）、`-0.0060`（ExtraTrees），帧打乱对照 `P7 - P7_shuffled = -0.0013`。
2. **假说“顺宏观结构（尤其是三者一致顺向）能提高局部推进成功率”**：被推翻。2017 年 `M1_WITH_MACRO` 为 -3.03pp（0/6品种正），`THREE_WAY_ALIGNED_WITH` 为 -3.09pp（2/6品种正）；`P5` 叠加背景后反降 `-0.0088` 且不如随机错配背景。
3. **假说“ME干净环境（ME_CLEAN）必然优于尖刺环境（ME_SPIKY）”**：被推翻。2017 年 `ME_CLEAN` -1.24pp（1/6正），反不如 `ME_SPIKY`（+1.92pp，4/6正）。
4. **假说“经典快线领先传导（F2 60条）与单线 S 恢复（F1 40条）存在高胜率稳定规律”**：被推翻。全部 240 条预定义经典规则中 **A级 = 0**，160 条直接落入 D 级淘汰。
5. **假说“纯机械滚出恢复是跨阶段普遍负面陷阱”**：在 T1/T2 突破确认棒上纯滚出代数恒为 `0`；在 T0 全棒上控制单棒价格收益与总加速度后，运动来源的额外增量 AUC 介于 `-0.0105` 至 `+0.0016`，10/11 均线为非正。

## 3. 前 20 条跨年符号反转过拟合陷阱（2016 高正提升 → 2017 转负）

| 排名 | 候选ID | 家族 | 精确公式 | 2016笔数/提升 | 2017笔数/提升 | 跨年落差 |
|---:|---|---|---|---:|---:|---:|
| 1 | `L3_DT_30m_D4_063` | `F6_DT_RULE` | `pair_3_5_gap_t<=-0.088 AND ma5_sl_diff15<=0.131 AND ma3_sl_diff15>-0.314 AND ma168_log_age_vtp>4.324` | 98 / +31.20pp | 115 / -5.39pp | -36.59pp |
| 2 | `L3_DT_15m_D4_053` | `F6_DT_RULE` | `m3_60_slope>-0.372 AND ma168_bag_sl_std>0.013 AND pair_300_600_gap_t>-0.469 AND ma3_sl_diff5<=0.274` | 128 / +24.12pp | 129 / -3.71pp | -27.83pp |
| 3 | `L3_DT_5m_D4_042` | `F6_DT_RULE` | `atr60_pct_rank>0.571 AND pair_5_10_gap_t>0.327 AND ma10_sl_diff5>0.041 AND ma600_log_age_vtp>5.349` | 95 / +23.32pp | 104 / -2.59pp | -25.91pp |
| 4 | `L3_DT_15m_D3_047` | `F6_DT_RULE` | `m3_60_slope>-0.372 AND ma168_bag_sl_std>0.013 AND pair_300_600_gap_t>-0.469` | 217 / +16.52pp | 222 / -4.24pp | -20.76pp |
| 5 | `L2_SEQ2_004` | `F2_AUTO` | `VTP_168->REA_600[L4_8]` | 198 / +9.87pp | 235 / -7.81pp | -17.68pp |
| 6 | `L3_DT_ALL_D4_019` | `F6_DT_RULE` | `atr60_pct_rank>0.181 AND dist_fav60>-3.512 AND ma35_slope_t<=0.017 AND ma35_bag_sl_mean>0.008` | 267 / +14.35pp | 327 / -1.17pp | -15.51pp |
| 7 | `L3_DT_15m_D4_050` | `F6_DT_RULE` | `m3_60_slope>-0.372 AND ma168_bag_sl_std<=0.013 AND ma20_slope_t>-0.176 AND ma10_bag_sl_std<=0.067` | 99 / +11.50pp | 98 / -2.97pp | -14.46pp |
| 8 | `L3_DT_5m_D3_029` | `F6_DT_RULE` | `atr60_pct_rank>0.571 AND pair_5_10_gap_t>0.327 AND ma10_sl_diff5>0.041` | 248 / +10.79pp | 276 / -2.73pp | -13.52pp |
| 9 | `L2_SEQ2_008` | `F2_AUTO` | `NDEC_168->DEC_120[L4_8]` | 182 / +9.09pp | 180 / -4.41pp | -13.49pp |
| 10 | `L2_SEQ2_009` | `F2_AUTO` | `NDEC_3->REA_120[L21_60]` | 188 / +9.06pp | 180 / -3.85pp | -12.91pp |
| 11 | `L2_SEQ2_003` | `F2_AUTO` | `REA_3->REA_300[L0]` | 229 / +10.39pp | 259 / -2.40pp | -12.79pp |
| 12 | `L2_SEQ2_032` | `F2_AUTO` | `VTP_168->DEC_120[L4_8]` | 271 / +7.86pp | 308 / -3.95pp | -11.81pp |
| 13 | `L1_F5_043` | `F5` | `HIGH_ER20_AND_NEAR_MA60` | 121 / +5.60pp | 124 / -5.86pp | -11.46pp |
| 14 | `L2_SEQ2_034` | `F2_AUTO` | `VTP_168->REA_120[L4_8]` | 256 / +7.83pp | 274 / -3.60pp | -11.44pp |
| 15 | `L2_SEQ3_022` | `F2_AUTO` | `REA_50->REA_60->NDEC_50[L1_3]` | 185 / +7.99pp | 192 / -3.05pp | -11.05pp |
| 16 | `L2_SEQ2_062` | `F2_AUTO` | `DEC_5->REA_20[L0]` | 170 / +6.78pp | 193 / -4.20pp | -10.98pp |
| 17 | `L2_SEQ2_061` | `F2_AUTO` | `NDEC_3->REA_5[L21_60]` | 151 / +6.81pp | 148 / -4.14pp | -10.95pp |
| 18 | `L2_SEQ2_053` | `F2_AUTO` | `REA_35->DEC_600[L0]` | 169 / +6.97pp | 194 / -3.79pp | -10.76pp |
| 19 | `L2_SEQ2_070` | `F2_AUTO` | `NDEC_3->PX_IMPULSE[L21_60]` | 161 / +6.70pp | 147 / -4.00pp | -10.70pp |
| 20 | `L2_SEQ2_017` | `F2_AUTO` | `NDEC_60->REA_300[L4_8]` | 213 / +8.35pp | 231 / -2.33pp | -10.68pp |

## 4. 最差 30 条淘汰候选（D 级，完整留档零删除）

| 排名 | 候选ID | 家族 | 精确公式 | 2016笔数/提升 | 2017笔数/提升 | 淘汰主因 |
|---:|---|---|---|---:|---:|---|
| 1 | `L1_F4_050` | `F4` | `COUNTER_MAJ_AND_EARLY_STAGE` | 40 / -4.98pp | 34 / -12.64pp | 2017_NON_POSITIVE_LIFT(-12.64pp) |
| 2 | `L3_DT_60m_D3_070` | `F6_DT_RULE` | `pair_10_20_gap_t<=-0.980` | 98 / -15.36pp | 101 / -8.31pp | 2017_NON_POSITIVE_LIFT(-8.31pp) |
| 3 | `L3_DT_60m_D4_075` | `F6_DT_RULE` | `pair_10_20_gap_t<=-0.980` | 98 / -15.36pp | 101 / -8.31pp | 2017_NON_POSITIVE_LIFT(-8.31pp) |
| 4 | `L2_SEQ2_004` | `F2_AUTO` | `VTP_168->REA_600[L4_8]` | 198 / +9.87pp | 235 / -7.81pp | 2017_NON_POSITIVE_LIFT(-7.81pp) |
| 5 | `L2_SEQ2_097` | `F2_AUTO` | `VTP_5->VTP_3[L21_60]` | 180 / -7.20pp | 139 / -7.14pp | 2017_NON_POSITIVE_LIFT(-7.14pp) |
| 6 | `L3_DT_15m_D3_043` | `F6_DT_RULE` | `m3_60_slope<=-0.372` | 91 / -14.89pp | 82 / -7.12pp | 2017_NON_POSITIVE_LIFT(-7.12pp) |
| 7 | `L3_DT_15m_D4_048` | `F6_DT_RULE` | `m3_60_slope<=-0.372` | 91 / -14.89pp | 82 / -7.12pp | 2017_NON_POSITIVE_LIFT(-7.12pp) |
| 8 | `L3_DT_15m_D3_046` | `F6_DT_RULE` | `m3_60_slope>-0.372 AND ma168_bag_sl_std>0.013 AND pair_300_600_gap_t<=-0.469` | 117 / -3.65pp | 162 / -6.90pp | 2017_NON_POSITIVE_LIFT(-6.90pp) |
| 9 | `L3_DT_15m_D4_052` | `F6_DT_RULE` | `m3_60_slope>-0.372 AND ma168_bag_sl_std>0.013 AND pair_300_600_gap_t<=-0.469` | 117 / -3.65pp | 162 / -6.90pp | 2017_NON_POSITIVE_LIFT(-6.90pp) |
| 10 | `L3_DT_60m_D3_071` | `F6_DT_RULE` | `pair_10_20_gap_t>-0.980 AND fav_wick_1<=0.115 AND ma20_accel_t<=0.043` | 82 / +1.89pp | 72 / -6.68pp | 2017_NON_POSITIVE_LIFT(-6.68pp) |
| 11 | `L3_DT_60m_D4_076` | `F6_DT_RULE` | `pair_10_20_gap_t>-0.980 AND fav_wick_1<=0.115 AND ma20_accel_t<=0.043` | 82 / +1.89pp | 72 / -6.68pp | 2017_NON_POSITIVE_LIFT(-6.68pp) |
| 12 | `L3_DT_60m_D4_080` | `F6_DT_RULE` | `pair_10_20_gap_t>-0.980 AND fav_wick_1>0.115 AND m3_60_dev>0.239 AND ma3_sl_diff5>0.252` | 80 / -8.75pp | 76 / -6.39pp | 2017_NON_POSITIVE_LIFT(-6.39pp) |
| 13 | `L1_F5_043` | `F5` | `HIGH_ER20_AND_NEAR_MA60` | 121 / +5.60pp | 124 / -5.86pp | 2017_NON_POSITIVE_LIFT(-5.86pp) |
| 14 | `L2_PAIR55_074` | `F5_AUTO` | `P3_60_PINCH_OPEN_X_PB_DEEP` | 165 / -9.83pp | 175 / -5.55pp | 2017_NON_POSITIVE_LIFT(-5.55pp) |
| 15 | `L3_DT_30m_D4_063` | `F6_DT_RULE` | `pair_3_5_gap_t<=-0.088 AND ma5_sl_diff15<=0.131 AND ma3_sl_diff15>-0.314 AND ma168_log_age_vtp>4.324` | 98 / +31.20pp | 115 / -5.39pp | 2017_NON_POSITIVE_LIFT(-5.39pp) |
| 16 | `L2_PAIR55_018` | `F5_AUTO` | `P5_10_PINCH_OPEN_X_HIGH_ER` | 433 / +5.27pp | 422 / -5.21pp | 2017_NON_POSITIVE_LIFT(-5.21pp) |
| 17 | `L3_DT_15m_D4_054` | `F6_DT_RULE` | `m3_60_slope>-0.372 AND ma168_bag_sl_std>0.013 AND pair_300_600_gap_t>-0.469 AND ma3_sl_diff5>0.274` | 89 / +5.58pp | 93 / -4.99pp | 2017_NON_POSITIVE_LIFT(-4.99pp) |
| 18 | `L2_PAIR55_053` | `F5_AUTO` | `P5_10_ORD_CONV_X_M1_WITH` | 427 / +4.29pp | 451 / -4.67pp | 2017_NON_POSITIVE_LIFT(-4.67pp) |
| 19 | `L2_SEQ2_008` | `F2_AUTO` | `NDEC_168->DEC_120[L4_8]` | 182 / +9.09pp | 180 / -4.41pp | 2017_NON_POSITIVE_LIFT(-4.41pp) |
| 20 | `L1_F5_045` | `F5` | `HIGH_ER20_AND_BELOW_MA20` | 1186 / -3.23pp | 1050 / -4.41pp | 2017_NON_POSITIVE_LIFT(-4.41pp) |
| 21 | `L3_DT_5m_D4_039` | `F6_DT_RULE` | `atr60_pct_rank>0.571 AND pair_5_10_gap_t<=0.327 AND ma5_rol1_t>-0.140 AND ma50_bag_sl_mean>-0.154` | 2018 / -4.49pp | 1934 / -4.30pp | 2017_NON_POSITIVE_LIFT(-4.30pp) |
| 22 | `L2_SEQ2_083` | `F2_AUTO` | `VTP_600->DEC_120[L9_20]` | 225 / -6.31pp | 258 / -4.25pp | 2017_NON_POSITIVE_LIFT(-4.25pp) |
| 23 | `L3_DT_15m_D3_047` | `F6_DT_RULE` | `m3_60_slope>-0.372 AND ma168_bag_sl_std>0.013 AND pair_300_600_gap_t>-0.469` | 217 / +16.52pp | 222 / -4.24pp | 2017_NON_POSITIVE_LIFT(-4.24pp) |
| 24 | `L2_SEQ2_062` | `F2_AUTO` | `DEC_5->REA_20[L0]` | 170 / +6.78pp | 193 / -4.20pp | 2017_NON_POSITIVE_LIFT(-4.20pp) |
| 25 | `L2_SEQ2_061` | `F2_AUTO` | `NDEC_3->REA_5[L21_60]` | 151 / +6.81pp | 148 / -4.14pp | 2017_NON_POSITIVE_LIFT(-4.14pp) |
| 26 | `L2_SEQ2_085` | `F2_AUTO` | `VTP_5->NDEC_50[L21_60]` | 167 / -6.42pp | 133 / -4.11pp | 2017_NON_POSITIVE_LIFT(-4.11pp) |
| 27 | `L3_TRAJ32_PROTO_08` | `F6_TRAJ32_PROTO` | `TRAJ32_KMEANS_CLUSTER_8` | 879 / -3.14pp | 817 / -4.09pp | 2017_NON_POSITIVE_LIFT(-4.09pp) |
| 28 | `L2_SEQ2_093` | `F2_AUTO` | `VTP_5->NDEC_20[L21_60]` | 199 / -6.89pp | 157 / -4.03pp | 2017_NON_POSITIVE_LIFT(-4.03pp) |
| 29 | `L3_DT_5m_D3_027` | `F6_DT_RULE` | `atr60_pct_rank>0.571 AND pair_5_10_gap_t<=0.327 AND ma5_rol1_t>-0.140` | 2186 / -5.39pp | 2114 / -4.02pp | 2017_NON_POSITIVE_LIFT(-4.02pp) |
| 30 | `L2_SEQ2_070` | `F2_AUTO` | `NDEC_3->PX_IMPULSE[L21_60]` | 161 / +6.70pp | 147 / -4.00pp | 2017_NON_POSITIVE_LIFT(-4.00pp) |
