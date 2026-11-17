# Run 115 跑前计划（PLAN.md）：D-61 正式回测引擎 v2 修复与设计段重冻（`Val_Look_Count = 0`）

- **日期**：2026-11-16 · antigravity
- **性质**：按 Claude Run 114 审查报告（[`claude_session_logs/2026-11-16_run114-review.md`](../../../claude_session_logs/2026-11-16_run114-review.md)）与升级后的 [`BACKTEST_PLAN_D61.md`](../2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/BACKTEST_PLAN_D61.md)（`v2.1`，`9cd0b2c21d69`），在严格锁死检验段模式（`design_only_val_locked`，`Val_Look_Count = 0`）下修复 Run 114 的 4 项问题，重跑设计段并重新冻结回测脚本 [`run115_d61_backtest_engine_v2.py`](./run115_d61_backtest_engine_v2.py)。

## 1. 本轮修复的 4 项问题（逐条落实 Claude Run 114 审查）

1. **主判准升级为事先冻结的“松 / 中 / 严” 3 候选族 + $m=3$ Holm-Bonferroni 逐步校正**：
   - 主判准族锁定为 `{E5b_H25_WithM6, E1_SoftScore, E2_V2_Main}` × `XCH3_Causal` × `S1_H29_ATRFloor05` × `30m~1d` 合并 × 扣 2 tick 净 R × 对同门控按构成配对随机入场，执行 $m=3$ Holm 校正（第 1 名门槛 $\alpha_1 = 0.05/3 = 0.01667 \implies z \ge 2.128$；第 2、3 名须满足各自 Holm 门槛且同时满足项目硬下限 $z \ge 2.000$；独立事件 $30 \le N < 200$ 且净 R $> 0$、对随机差值 $> 0$ 但未过门槛时记为 `INSUFFICIENT_POWER`“不够判断”）；
   - 其余 6 个入场变体（`E0_Simple5`, `E2_V2_Main_Pixel`, `E3_V2_WithM2`, `E4_V2_WithKBar`, `E5a_H25_Base`, `E5c_H25_ScaleDiff`）单列为 $m=6$ 次级入场诊断族。
2. **新增“纯顺势门控随机入场 + `XCH3_Causal`”独立基准行（`Gated_Random_XCH3_Baseline`）**：
   - 在实验组 A 汇总表中单列 `Gated_Random_XCH3_Baseline`（按 `E5b_H25_WithM6` 构成配对的 200 seeds 同门控随机入场本身配 `XCH3_Causal` 离场的均值、中位数 P50、种子间标准差 `seed_sd`、以及对 `0` 的 $z$ 值），量化“顺势门控 + 吊灯离场”本身贡献的基础期望。
3. **补齐实验 B2 静态分桶与 1.2 节子表的真实同门控随机对照，以及实验 B1 同分母随机对照 $z$ 值**：
   - 实验 B2 第一部分全部 6 个静态分桶（`Bucket_1L`, `Bucket_2L`, `Bucket_3L`, `TAIL_CAP`, `H27_k_1_2`, `H27_k_ge_3`）均调用 `sample_matched_random_dist(b_sub, n_seeds=100)` 计算各桶自己构成配对的真实同门控随机对照 P50 与 5 种 $z$ 值，彻底消除 Run 114 中的 `0.0000` 占位值；
   - 1.2 节短段离场网格中的 `Small_Seen_Heavy_6` 与 `Small_Light_Unseen_9` 子表同样开启 `compute_rand=True`，消除 `0.0000` 占位值；
   - 实验 B1 的 4 种止损/分母方案（`S0_StructStop_14tGate`, `S1_H29_ATRFloor05`, `S2_H29_PureATR10`, `S3_H25_ClusterStop`）除报告 `Equal-DD Total Net2t R` 外，分别在**各自相同的风险分母与止损规则下**抽样计算同门控随机对照（`rand_same_denom_p50`）与事件聚类 $z$ 值（`z_cSE_vs_rand_same_denom`），直接检验 `S2`（`1.0 ATR` 统一分母）下策略是否跑赢同分母随机入场。
4. **修复 `group_A_E5b_K1_both_sides_same_slot_diag` 的 `hit_t10_s10_rate` 字段**：
   - 在 `e5b_candidates_both_sides` 循环中补算 `short_grid`（`Hit_T1.0_S1.0`），确保 `hit_t10_s10_rate` 正常输出非零真实值。

## 2. 跑前预测与什么结果算失败（设计段调通与重冻标准，报告中必须逐字原文引用核对）

- **预测 D0（安全锁与防作弊硬指标）**：
  1. 20 个底层依赖文件 SHA256 启动校验（含 `BACKTEST_PLAN_D61.md` v2.1 = `9cd0b2c21d69`）100% 通过；
  2. `design_only_val_locked` 模式下 `val_pre2025_trades_evaluated == 0`（零检验段盈亏偷看）；
  3. 200 点分层篡改 $t > J$ 差异数 $= 0$；临界负例抽样下真管线 Leak A 与 Leak B 检出数均 $> 1/100$；
  4. 50 笔离场轨迹逐根截断重算差异数 $= 0$；
  5. 公共核心自检 A（无止损同点多空对称和 $= 0$）误差 $< 10^{-12}$。
- **预测 D1（`K=1` 固定入场名单配对一致性与 4 项修复完整性）**：
  1. 全部 9 个入场变体下 10 个离场/前向诊断键集合 100% 一致（`d1_fixed_entry_list_across_exits == True`）；
  2. 实验 B2 全部非空分桶（`Bucket_1L/2L/3L/TAIL_CAP/k<=2/k>=3`）与 1.2 节 `Small_Seen_Heavy_6 / Small_Light_Unseen_9` 的随机对照均不再是未计算的 `0.0000` 占位值；
  3. 实验 B1 全部 4 个方案均输出 `rand_same_denom_p50` 与 `z_cSE_vs_rand_same_denom`；
  4. `group_A_E5b_K1_both_sides_same_slot_diag` 的 `hit_t10_s10_rate > 0`。
- **预测 D2（设计段 `E6` 模块归因：好 K 模块 `+M6` 挂在 `E5a_H25_Base` 上被保留交易均值高于被过滤交易）**：
  - 在 `Design_2025_2026 (30m~1d)` 上，将 `+M6_GoodK_v22_no_step5_6` 挂载于 `E5a_H25_Base` 之上时，被保留交易的平均每笔扣 2 tick 净 R 高于被过滤掉的交易（注：Run 114 已实测保留 `+0.0103R` < 过滤 `+0.1338R, z = -2.25`，本条保持原预登记方向不变，实测仍将如实判为 **FAIL**）。
- **什么结果算失败（阻塞打开检验段）**：
  - 若 D0 或 D1 任一工程、防作弊或基线完整性检查未通过，则脚本不得冻结、严禁打开检验段。
