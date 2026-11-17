# Run 114 跑前计划（PLAN.md）：D-61 正式回测引擎设计段调通与脚本冻结（`Val_Look_Count = 0`）

- **日期**：2026-11-16 · antigravity
- **性质**：按 [`BACKTEST_PLAN_D61.md`](../2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/BACKTEST_PLAN_D61.md)（`v2.0`，`f0c770e6f725`）第 7 条与 Claude Run 113 复验报告（[`REPORT_run113.md`](../2026-11-16_113_run112_dryrun_v2_reverify_claude/REPORT_run113.md)）第 7 节建议，编写完整的 D-61 正式回测引擎 [`run114_d61_backtest_engine.py`](./run114_d61_backtest_engine.py)，**内置硬件级安全锁（未传入脚本自身冻结 SHA256 解锁令牌前，硬性拒绝读取/计算 `2025-01-01` 以前检验段 `Val_Pre2025` 的任何盈亏）**，先只在设计段（大周期 `Design_2025_2026` + 小周期 `SmallTF_All`）调通并冻结脚本指纹。因此本轮 **`Val_Look_Count = 0`**。

## 1. 本轮实现的完整引擎架构与 Claude Run 113 建议落地

1. **两步硬件安全锁（`--unlock-val-token`）**：
   - 默认不传 `--unlock-val-token` 时，脚本强制运行于 `design_only` 模式：在 `30m ~ 1d` 上仅对 `entry_close_ts >= 2025-01-01T00:00:00+08:00`（`Design_2025_2026`）的交易计算离场轨迹与盈亏，对 `< 2025-01-01` 的历史检验段交易**零盈亏计算、零未来价格访问**（并在结果 JSON 中断言 `val_pre2025_trades_evaluated == 0`）。
   - 仅当后续传入 `--unlock-val-token <self_sha256[:12]>` 且与脚本自身硬盘文件 SHA256 完全一致时，才解锁 `Val_Pre2025` 一次性运行（确保设计段调通冻结到打开检验段之间**脚本一字节不改**）。
2. **`K=1` 持仓锁与离场逐笔配对硬约束（宪法第 4 条 + `BACKTEST_PLAN_D61.md` v2.0 第 5 条）**：
   - 每个入场版本的 `K=1` 持仓锁（主口径按 `(品种, 周期, 方向)` 持仓区间 `[entry_close_ts, exit_close_ts]` 不重叠；另对 `E5b_H25_WithM6` 加报同品种×周期不区分多空方向的 `K1_BothSides_SameSlot` 对照）**只按参照离场 `XCH3_Causal` 计算唯一一次**，生成该入场版本的固定成交名单；
   - 其余所有离场（`X0_Runner`、实验组 C 全部动态离场分支、1.2 节 14 组短段离场网格、`Fwd10 / Fwd20`）以及实验组 B 的止损/仓位变体（除 `S0_StructStop_14tGate` 显式测 `<14 tick` 过滤外）**全部在同一份固定入场名单上逐笔配对结算**。
3. **5 种聚类标准误与 $z$ 口径并排输出（落实 Claude Run 113 第 7 节建议 2）**：
   - 每一主评估行同时计算并报告 5 种聚类 $z$ 值（策略扣 2 tick 净 R 减同门控按构成配对随机对照均值）：
     - `z_cSE_H20_anchor`（主口径：20 根本周期足迹、锚定首笔不链式合并）；
     - `z_cSE_H20_union`（20 根本周期足迹、重叠连环合并）；
     - `z_cSE_H48_anchor`（48 根本周期足迹、锚定首笔不链式合并）；
     - `z_cSE_H48_union`（最保守敏感性：48 根本周期足迹、重叠连环合并）；
     - `z_week_boot`（按 ISO 日历周全品种一起分块 Bootstrap，1,000 次重抽样）。
4. **按策略构成严格配对的同门控随机入场对照（200 seeds，落实 Claude Run 113 第 7 节建议 3）**：
   - 对策略的每一笔成交（具有 `(sym, tf, side, pair, quarter)` 属性），在同品种、同周期、同载体对 $(f^*, s^*)$、同日历季度、同方向的顺势门控 K 线池（$g_{f,s} > 0$ 且 $v_s > 0$）中按相同 `K=1` 间隔抽取相同笔数，用相同 R 分母与相同离场规则结算 200 个随机种子。
5. **真管线 A/B 埋错探针 + 临界负例抽样 + 离场轨迹截断自检（落实 Claude Run 113 第 7 节建议 1）**：
   - 将埋错直接植入真实检测管线（Leak A：在 $J+1$ 上做判决；Leak B：把第 $J$ 根收盘价替换为第 $J+1$ 根收盘价并相应扩展高低价后送入真实检测器），且 100 个负例专门从**“已过顺势门控（$g > 0, v_s > 0$）且至少满足 5 参数骨架或好 K 之一的临界负例（near-miss negatives）”**中分层抽取，报告 A/B 真管线抓获率及 95% 置信度下可排除的偷看比例上限；
   - 新增 **50 笔实盘交易离场轨迹逐根截断自检**：将行情在交易平仓点 `exit_idx` 之后截断（或篡改为极端值）重跑 `XCH3_Causal`、`X0_Runner`、`L3_SafePyramid` 及 `DK_S1.0`，断言平仓索引、平仓价、加仓触发与净 R `0` 变化。
6. **四大实验板块全覆盖**：
   - **实验组 A**：`E0_Simple5`, `E1_SoftScore`, `E2_V2_Main`, `E2_V2_Main_Pixel`, `E3_V2_WithM2`, `E4_V2_WithKBar`（独立 `K=1` 锁，含 `Single / Multi_Only` 拆解）, `E5a_H25_Base`, `E5b_H25_WithM6`（主推，含 `Single / Multi_Only` 拆解）, `E5c_H25_ScaleDiff`，以及 `E6_ModularPool_Ablation`（在 `E5a_H25_Base` 设计段上逐一配对归因 `+H_intr`, `+M2`, `+M3`, `+M4`, `+M5`, `+M6`，筛选设计段配对 $z > 0$ 的模块）；
   - **实验组 B**：子实验 B1（`S0_StructStop_14tGate`, `S1_H29_ATRFloor05`, `S2_H29_PureATR10`, `S3_H25_ClusterStop`）+ 子实验 B2（静态分桶 `Bucket_1L / 2L / 3L / TAIL_CAP / k<=2 vs k>=3` 单调性 + 动态层数与活单逐根检查 `L1_Flat1`, `L2_BgOnly_2L3L`, `L2_BgTiered`, `L3a_BEonly`, `L3b_Simple05ATR_Add`, `L3_SafePyramid` 及 `Equal-DD Net2t R`）；
   - **实验组 C**：在固定入场名单上逐笔配对 `XCH3_Causal`, `X0_Runner`, `XS_FastAbort_Orig`, `XS_FastAbort_Idea20_ArcNoResp`, `XS_ShortSeg_D58`（全量与 `1L` 子集）, `XS_DangerK_H24_All`, `XS_DangerK_H24_TailOnly`, `XS_DangerK_Idea20_ShavedWick`；
   - **1.2 节短段离场诊断列（`3m ~ 120m`）**：固定目标 12 组 + 危险 K 2 组（含 `Timeout_Only` 对照），按 `Small`（`Seen_Heavy_6` / `Light_Unseen_9`）与 `Mid`（`Design_2025_2026`）、成本占 ATR 三档、背景 1~3 层汇报，并计算与现役影子主组合（Run 48 + P-G120 + P-H05）的持仓时间重叠率、反向对冲率与日收益相关系数。

## 2. 跑前预测与什么结果算失败（设计段调通与冻结标准，逐字写入报告核对）

- **预测 D0（安全锁与防作弊硬指标）**：
  1. 20 个底层依赖文件 SHA256 启动校验 100% 通过；
  2. `design_only` 模式下 `val_pre2025_trades_evaluated == 0`（零检验段盈亏偷看）；
  3. 200 点分层篡改 $t > J$ 差异数 $= 0$；临界负例抽样下真管线 Leak B 抓获率高于 Run 113 随机远负例（`> 1/100`）；
  4. 50 笔离场与加仓轨迹截断/篡改 $t > \text{exit\_idx}$ 重算差异数 $= 0$；
  5. 公共核心自检 A（无止损同点多空对称和 $= 0$）误差 $< 10^{-12}$。
- **预测 D1（`K=1` 固定入场名单配对一致性）**：
  - 对同一入场变体（如 `E5b_H25_WithM6`），`XCH3_Causal`、`X0_Runner`、实验组 C 全部 6 个改动离场分支、以及 `Fwd10 / Fwd20` 的成交笔数与入场时间戳集合 **100% 完全相同（0 笔增减）**。
- **预测 D2（设计段 `E6` 模块归因：好 K 模块 `+M6` 在设计段显著优于裸骨架 `E5a`）**：
  - 在 `Design_2025_2026 (30m~1d)` 上，将 `+M6_GoodK_v22_no_step5_6` 挂载于 `E5a_H25_Base` 之上时，被保留交易的平均每笔扣 2 tick 净 R 高于被过滤掉的交易（设计段归因差值 $> 0$）。
- **什么结果算失败（阻塞打开检验段）**：
  - 若 D0 或 D1 任一工程与防作弊检查未通过（存在任何未来信息泄漏、离场改变入场名单、或意外触碰 `Val_Pre2025` 数据），则脚本不得冻结、严禁打开检验段。
