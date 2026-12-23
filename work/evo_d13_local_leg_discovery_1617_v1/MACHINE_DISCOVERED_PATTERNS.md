# MACHINE_DISCOVERED_PATTERNS — 三层自主发现、连续轨迹模型 P7 与无假说入口 E08 (V1.1-RESUME)

## 1. 三层发现体系横向对比（§8）

| 发现层次 | 探索/生成规模 | 完整留档评估数 | A级 | B级 | C级 | D级 |
|---|---:|---:|---:|---:|---:|---:|
| 第一层：人工预定义240基准(F1–F5) | 240 | 240 | 0 | 12 | 68 | 160 |
| 第二层A：机器频繁事件链挖掘(F2_AUTO 1–4步) | 13451 | 200 | 1 | 46 | 68 | 85 |
| 第二层B：55均线对×12环境自动交互(F5_AUTO) | 2640 | 75 | 0 | 14 | 24 | 37 |
| 第三层：F6决策树规则提取+32棒连续轨迹原型 | 92 | 92 | 1 | 8 | 21 | 62 |

## 2. F6 连续序列模型 P7 深度消融与帧打乱对照（§14.1 & E02）

> 模型输入：严格因果的过去 32 棒 14 通道连续轨迹（3通道价格相对路径/振幅/实体 + 11条均线斜率）+ 2016无监督 K=12 原型距离 + 2016正负类质心形状距离。对照组 `P7_PRICE_ONLY` 仅用 3 通道价格；`P7_SHUFFLED_HISTORY` 固定第 32 决策棒并跨通道联合打乱前 31 棒顺序（5 独立种子）。

| 周期 | T1/T2 P7全通道 | T1/T2 P7纯价格 | T1/T2 P7帧打乱均值 | P7减纯价格 | P7减帧打乱 | T0(E08) P7全通道 | T0(E08) P7减帧打乱 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 5m | 0.5207 | 0.5090 | 0.5124 | +0.0117 | +0.0083 | 0.5242 | +0.0000 |
| 15m | 0.4984 | 0.5019 | 0.4842 | -0.0035 | +0.0141 | 0.5187 | -0.0028 |
| 30m | 0.5083 | 0.5217 | 0.5085 | -0.0134 | -0.0002 | 0.5157 | +0.0070 |
| 60m | 0.5317 | 0.5415 | 0.5165 | -0.0098 | +0.0152 | 0.4823 | -0.0055 |
| **4周期合并** | 0.5221 | 0.5137 | 0.5233 | +0.0083 | -0.0013 | 0.5237 | +0.0040 |

- **结论**：在 4 周期合并 T1/T2 上，`P7`（`0.5221`）既显著低于静态摘要 `P1`（`0.5436`），也未胜过历史帧顺序完全打乱的 `P7_SHUFFLED_HISTORY`（`0.5233`，差值 `-0.0013`）。12 个 32 棒无监督轨迹原型中 **A级=0、B级=0**（5条仅描述、7条淘汰）。

## 3. E08 零人工假说全棒入口总结

- 在完全关闭 S 分类、固定均线角色和 T1/T2 确认锚点后的 `T0_ALL_BARS` 独立去重样本（2016年 n=11406，2017年 n=11520）上，`P1` 纯价格 AUC = **0.5536**（反而高于 T1/T2 的 `0.5436`），`ΔMA = -0.0069`，`ΔOrder = -0.0023`（E02 帧打乱差 `+0.0018`）。这证明阴性结论并非由 T1/T2 确认锚点过滤失真导致。

## 4. `FULL_1617_EXPLORATORY` 样本内探索榜（严格隔离：`IN_SAMPLE_EXPLORATORY_ONLY`）

> **严格合规隔离声明（§16）**：下表按 2016+2017 两年合并样本内提升排序，**仅作实验室内部探索留痕，严禁与 2016→2017 时间迁移结果混用，严禁用于宣称预测能力**。注意多条样本内前列规则（如 `L3_DT_30m_D4_063`：2016年 +31.20pp，2017年 -5.39pp）在时间迁移上剧烈反转。

| 候选ID | 家族 | 精确公式 | 16+17总笔数 | 样本内合并提升 | 2016提升 | 2017提升 | 隔离标签 |
|---|---|---|---:|---:|---:|---:|---|
| `L3_DT_5m_D4_031` | `F6_DT_RULE` | `atr60_pct_rank<=0.571 AND m2_40_retr<=0.030 AND ma600_bag_ac_posf>0.447 AND pos20_atr<=1.488` | 236 | +16.28pp | +26.65pp | +6.58pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L3_DT_ALL_D3_001` | `F6_DT_RULE` | `atr60_pct_rank<=0.181 AND ma20_log_age_vtp<=3.350 AND ma20_accel_t<=-0.012` | 359 | +11.54pp | +18.39pp | +5.64pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L3_DT_ALL_D4_009` | `F6_DT_RULE` | `atr60_pct_rank<=0.181 AND ma20_log_age_vtp<=3.350 AND ma20_accel_t<=-0.012` | 359 | +11.54pp | +18.39pp | +5.64pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L2_SEQ4_001` | `F2_AUTO` | `REA_5->DEC_10->NDEC_168->VTP_60[L1_3]` | 221 | +11.48pp | +16.20pp | +5.99pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L3_DT_30m_D4_063` | `F6_DT_RULE` | `pair_3_5_gap_t<=-0.088 AND ma5_sl_diff15<=0.131 AND ma3_sl_diff15>-0.314 AND ma168_log_age_vtp>4.324` | 213 | +11.45pp | +31.20pp | -5.39pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L2_SEQ3_001` | `F2_AUTO` | `REA_5->NDEC_168->VTP_60[L1_3]` | 274 | +11.42pp | +13.64pp | +8.93pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L2_SEQ4_002` | `F2_AUTO` | `REA_5->DEC_5->NDEC_168->VTP_60[L1_3]` | 221 | +11.04pp | +12.95pp | +8.93pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L3_DT_5m_D3_023` | `F6_DT_RULE` | `atr60_pct_rank<=0.571 AND m2_40_retr<=0.030 AND ma600_bag_ac_posf>0.447` | 599 | +10.78pp | +15.03pp | +6.25pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L3_DT_15m_D4_053` | `F6_DT_RULE` | `m3_60_slope>-0.372 AND ma168_bag_sl_std>0.013 AND pair_300_600_gap_t>-0.469 AND ma3_sl_diff5<=0.274` | 257 | +10.15pp | +24.12pp | -3.71pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L3_DT_5m_D4_042` | `F6_DT_RULE` | `atr60_pct_rank>0.571 AND pair_5_10_gap_t>0.327 AND ma10_sl_diff5>0.041 AND ma600_log_age_vtp>5.349` | 199 | +9.78pp | +23.32pp | -2.59pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L2_SEQ3_004` | `F2_AUTO` | `PX_QUIET_BAR->NDEC_168->VTP_60[L1_3]` | 270 | +9.75pp | +11.59pp | +7.95pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L2_SEQ3_012` | `F2_AUTO` | `DEC_35->NDEC_168->VTP_60[L1_3]` | 278 | +9.47pp | +10.19pp | +8.68pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L2_SEQ3_006` | `F2_AUTO` | `DEC_3->NDEC_168->VTP_60[L1_3]` | 346 | +9.40pp | +11.38pp | +7.36pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L3_DT_60m_D3_073` | `F6_DT_RULE` | `pair_10_20_gap_t>-0.980 AND fav_wick_1>0.115 AND m3_60_dev<=0.239` | 324 | +9.29pp | +17.12pp | +1.75pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
| `L3_DT_60m_D4_078` | `F6_DT_RULE` | `pair_10_20_gap_t>-0.980 AND fav_wick_1>0.115 AND m3_60_dev<=0.239` | 324 | +9.29pp | +17.12pp | +1.75pp | `IN_SAMPLE_EXPLORATORY_ONLY` |
