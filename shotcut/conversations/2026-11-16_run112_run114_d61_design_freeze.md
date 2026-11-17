# 2026-11-16 会话记录：D-61 方案 v2.0 升级、Run 112 空跑 v2 修正（Run 113 复验通过）与 Run 114 正式回测引擎设计段调通冻结

## 1. 已锁定决定与规则（Decisions & Working Rules）
- **`BACKTEST_PLAN_D61.md` 升级至 `v2.0`（`f0c770e6f725`）**：
  1. 修正 `s_curve_detector_v2_1_h25.py` 指纹为 `8b802317b89e`，列出全部 20 个底层依赖文件 SHA256。
  2. 锁定唯一主判准：`E5b_H25_WithM6 × XCH3_Causal × Val_Pre2025 × 30m~1d` 合并 × 扣 2 tick × 对同品种/同周期/同载体对/同季度/同方向门控随机，双 z 口径（事件聚类 `cSE` + 按日历周分块 bootstrap）。`E2/E4` 若事件数不足或功效不够记为“不够判断”，不判过拟合。
  3. 锁定 `K=1` 持仓锁只按基准离场 `XCH3_Causal` 算一次生成固定入场名单，实验组 C 所有离场分支共用同一份入场名单逐笔配对。
  4. 明确 `M6` 好 K 允许出现在决策根 `j` 或前一根 `j-1`；`s60m/s120m` 收盘时刻修正为 `time + 900`。
  5. 正式回测脚本实行两步硬件锁：默认 `design_only_val_locked` 拒绝计算 `< 2025-01-01` 检验段盈亏（`Val_Look_Count = 0`），调通冻结自身 SHA256[:12] 后，仅在显式传入 `--unlock-val-token <self_sha12>` 时解锁跑检验段唯一一次（`Val_Look_Count: 0 -> 1`）。

## 2. 关键文件与 SHA256 指纹
- 方案预登记：[`BACKTEST_PLAN_D61.md`](../../e08_backtest/runs/2026-11-12_93_S%E8%B6%8B%E5%8A%BF%E6%89%8B%E7%BB%98S%E5%BC%A7%E4%B8%8E%E6%B3%95%E5%90%91%E9%A5%B1%E6%BB%A1%E5%BA%A64%E4%BF%AE%E6%AD%A3%E7%9C%8B%E7%9B%98_antigravity/BACKTEST_PLAN_D61.md)（`v2.0`, `f0c770e6f725`）
- **Run 112（零盈亏空跑 v2，`Val_Look_Count = 0`）**：
  - 脚本：[`run112_dryrun_counts_v2.py`](../../e08_backtest/runs/2026-11-16_112_D61%E9%9B%B6%E7%9B%88%E4%BA%8F%E8%A7%A6%E5%8F%91%E7%AC%94%E6%95%B0%E4%B8%8E%E7%8B%AC%E7%AB%8B%E4%BA%8B%E4%BB%B6%E7%A9%BA%E8%B7%91v2%E4%BF%AE%E6%AD%A3_antigravity/run112_dryrun_counts_v2.py)（`5760fbbf3522`）
  - 结果 JSON：[`results.json`](../../e08_backtest/runs/2026-11-16_112_D61%E9%9B%B6%E7%9B%88%E4%BA%8F%E8%A7%A6%E5%8F%91%E7%AC%94%E6%95%B0%E4%B8%8E%E7%8B%AC%E7%AB%8B%E4%BA%8B%E4%BB%B6%E7%A9%BA%E8%B7%91v2%E4%BF%AE%E6%AD%A3_antigravity/results.json)（`c7417ad161b9`）
  - 报告：[`report.md`](../../e08_backtest/runs/2026-11-16_112_D61%E9%9B%B6%E7%9B%88%E4%BA%8F%E8%A7%A6%E5%8F%91%E7%AC%94%E6%95%B0%E4%B8%8E%E7%8B%AC%E7%AB%8B%E4%BA%8B%E4%BB%B6%E7%A9%BA%E8%B7%91v2%E4%BF%AE%E6%AD%A3_antigravity/report.md)（`dddee04e9ee4`）
  - Claude 复验：[`REPORT_run113.md`](../../e08_backtest/runs/2026-11-16_113_run112_dryrun_v2_reverify_claude/REPORT_run113.md)（逐字节重跑一致、45/45 去重一致、200/200 篡改不变）
- **Run 114（正式回测引擎设计段调通与冻结，`design_only_val_locked`，`Val_Look_Count = 0`）**：
  - 预登记预测：[`PLAN.md`](../../e08_backtest/runs/2026-11-16_114_D61%E6%AD%A3%E5%BC%8F%E5%9B%9E%E6%B5%8B%E5%BC%95%E6%93%8E%E8%AE%BE%E8%AE%A1%E6%AE%B5%E8%B0%83%E9%80%9A%E4%B8%8E%E5%86%BB%E7%BB%93_antigravity/PLAN.md)
  - 冻结回测引擎脚本：[`run114_d61_backtest_engine.py`](../../e08_backtest/runs/2026-11-16_114_D61%E6%AD%A3%E5%BC%8F%E5%9B%9E%E6%B5%8B%E5%BC%95%E6%93%8E%E8%AE%BE%E8%AE%A1%E6%AE%B5%E8%B0%83%E9%80%9A%E4%B8%8E%E5%86%BB%E7%BB%93_antigravity/run114_d61_backtest_engine.py)（**`92c5bde2fcc4`**）
  - 设计段结果 JSON：[`results_design_only.json`](../../e08_backtest/runs/2026-11-16_114_D61%E6%AD%A3%E5%BC%8F%E5%9B%9E%E6%B5%8B%E5%BC%95%E6%93%8E%E8%AE%BE%E8%AE%A1%E6%AE%B5%E8%B0%83%E9%80%9A%E4%B8%8E%E5%86%BB%E7%BB%93_antigravity/results_design_only.json)（`5583a3d35c44`）
  - 报告生成脚本与报告：[`build_report_run114.py`](../../e08_backtest/runs/2026-11-16_114_D61%E6%AD%A3%E5%BC%8F%E5%9B%9E%E6%B5%8B%E5%BC%95%E6%93%8E%E8%AE%BE%E8%AE%A1%E6%AE%B5%E8%B0%83%E9%80%9A%E4%B8%8E%E5%86%BB%E7%BB%93_antigravity/build_report_run114.py)、[`report.md`](../../e08_backtest/runs/2026-11-16_114_D61%E6%AD%A3%E5%BC%8F%E5%9B%9E%E6%B5%8B%E5%BC%95%E6%93%8E%E8%AE%BE%E8%AE%A1%E6%AE%B5%E8%B0%83%E9%80%9A%E4%B8%8E%E5%86%BB%E7%BB%93_antigravity/report.md)（`1b1fdf27da7a`）

## 3. Run 114 设计段核心数字与发现（`Val_Look_Count = 0`）
1. **防偷看与工程自检全过**：
   - 硬件安全锁拦截 `101,745` 笔 `Val_Pre2025` 候选信号，`val_pre2025_trades_evaluated = 0`；
   - 自检 A 误差 `0.00e+00`；200 点分层篡改 `0/200` 差；真管线埋错探针 Leak A 抓获 `28/200 (14.0%)`（临界负例 `13/100`）、Leak B 抓获 `54/200 (27.0%)`（临界负例 `10/100`）；50 笔离场轨迹逐根截断 `0/50` 差；9 变体 × 10 离场键固定入场名单 100% 一致。
2. **实验组 A（`Design_2025_2026 30m~1d`）**：
   - 主锚点 `E5b_H25_WithM6`：`3,562` 笔（`1,430` H20锚点 / `464` H48并集事件），扣 2t 净 R = **`+0.0579R`**（反手 `-0.0487R`），低于同门控配比随机 P50 **`+0.0921R`**（`z = -0.59`）。原因：在松散 5 参数骨架 `E5a_H25_Base`（`6,886` 笔，`+0.1046R`）上叠加单根大好 K（`Single` `1,578` 笔仅 `+0.0385R`）导致入场点滞后追高且止损拉宽；`Multi_Only`（`1,984` 笔）为 `+0.0734R`，`30m` 单周期（`1,176` 笔）为 `+0.1524R (z = +1.73)`。
   - 保留完整几何约束的变体显著领先：`E2_V2_Main`（`67` 笔 / `56` 事件）**`+0.6048R`**（`z = +1.28`）、`E2_V2_Main_Pixel`（`47` 笔 / `38` 事件）**`+1.0070R`**（`z = +1.63`）、`E3_V2_WithM2`（`106` 笔 / `86` 事件）**`+0.4492R`**（`z = +1.16`）、`E1_SoftScore`（`4,098` 笔 / `1,524` 事件）**`+0.1297R`**（`z = +1.13`）。
3. **实验组 B 与 C**：
   - B1：设计段 `E5b` 上纯 `1.0 ATR` 风险分母 `S2_H29_PureATR10` 升至 `+0.2198R`（配对 `z = +3.45`）；小周期 `3m~15m` 上 `<14 tick` 止损过滤 `S0` 为 `+0.0554R`（`+304.90R`），放进窄止损单的 `S1` 跌至 `-0.0055R`。
   - B2：`Bucket_3L` 在 `E5b` 设计段（`+0.1128R`）与小周期（`+0.0583R`，唯一正桶）均最优；`E2_V2_Main` 上 `TAIL_CAP` 6 笔 `-0.9867R`，`L3_SafePyramid` 等回撤收益最高。
   - C：宽泛早退刀（`D58`、`H24_All`、`ShavedWick`、`X0`）全部显著伤收益（`z = -2.32 ~ -4.43`）并误杀 `220~533` 笔 `3R+` 大单；仅 `XS_FastAbort_Idea20_ArcNoResp` 正向。

## 4. 下一步具体动作（Next Concrete Step）
- 等待 ZPJ 决定：① 是否让 Claude 先复验 Run 114；② 是否直接解锁 `Val_Pre2025`（`--unlock-val-token 92c5bde2fcc4`）；或 ③ 鉴于 `Val_Look_Count` 仍为 `0`，是否先在设计段针对“松散骨架 + 单根大好 K 追高滞后”做诊断后再决定是否开启检验段。


## 5. Run 115（按 Claude Run 114 审查与 ZPJ 拍板方案 A 修复重冻，`Val_Look_Count = 0`）
- **升级方案**：[`BACKTEST_PLAN_D61.md`](../../e08_backtest/runs/2026-11-12_93_S%E8%B6%8B%E5%8A%BF%E6%89%8B%E7%BB%98S%E5%BC%A7%E4%B8%8E%E6%B3%95%E5%90%91%E9%A5%B1%E6%BB%A1%E5%BA%A64%E4%BF%AE%E6%AD%A3%E7%9C%8B%E7%9B%98_antigravity/BACKTEST_PLAN_D61.md) 升至 `v2.1`（`9cd0b2c21d69`），锁定 `{E5b_H25_WithM6, E1_SoftScore, E2_V2_Main}` 三候选主判准族 + $m=3$ Holm 校正。
- **Run 115 文件指纹**：
  - 冻结脚本：[`run115_d61_backtest_engine_v2.py`](../../e08_backtest/runs/2026-11-16_115_D61%E6%AD%A3%E5%BC%8F%E5%9B%9E%E6%B5%8B%E5%BC%95%E6%93%8Ev2%E4%BF%AE%E5%A4%8D%E4%B8%8E%E8%AE%BE%E8%AE%A1%E6%AE%B5%E9%87%8D%E5%86%BB_antigravity/run115_d61_backtest_engine_v2.py)（**`0d94ec7c81cd`**）
  - 设计段结果 JSON：[`results_design_only.json`](../../e08_backtest/runs/2026-11-16_115_D61%E6%AD%A3%E5%BC%8F%E5%9B%9E%E6%B5%8B%E5%BC%95%E6%93%8Ev2%E4%BF%AE%E5%A4%8D%E4%B8%8E%E8%AE%BE%E8%AE%A1%E6%AE%B5%E9%87%8D%E5%86%BB_antigravity/results_design_only.json)（`e2fc98233470`）
  - 报告：[`report.md`](../../e08_backtest/runs/2026-11-16_115_D61%E6%AD%A3%E5%BC%8F%E5%9B%9E%E6%B5%8B%E5%BC%95%E6%93%8Ev2%E4%BF%AE%E5%A4%8D%E4%B8%8E%E8%AE%BE%E8%AE%A1%E6%AE%B5%E9%87%8D%E5%86%BB_antigravity/report.md)（`c2a60dc4c784`）
- **Run 115 补齐后的关键事实**：
  1. `D0` PASS、`D1` PASS、**`D2` FAIL**（`E5a` 上挂 `+M6` 保留 `+0.0103R` < 过滤 `+0.1338R, z = -2.25`）。
  2. `Gated_Random_XCH3_Baseline`（纯顺势门控随机 + `XCH3_Causal`）：设计段 `30m~1d` 均值 **`+0.0935R`**（`P50 = +0.0921R, SD = 0.0363R`，对 0 的 `z = +2.58`）；小周期重度 6 品种 `-0.0351R (z = -0.74)`、轻度/未看 9 品种 `-0.0792R (z = -1.95)`。
  3. B1 同分母随机对照：`E5b` 设计段 `S2_H29_PureATR10`（`+0.2198R`）在同 `1.0 ATR` 分母下随机 P50 为 `+0.1677R`，故真实 `z_cSE_vs_rand_same_denom = +0.45`（消除跨分母单位 `+3.45` 的假象）。
  4. B2 真随机对照：`E5b` 设计段 `Bucket_3L`（`+0.1128R`）对应同构成随机 P50 为 `+0.3060R (z = -1.73)`；小周期 `H27_k_1_2`（`+0.0016R`）对应随机 `-0.0932R (z = +2.36 / 周Boot +2.56)`。
  5. `both_sides` 诊断行 `hit_t10_s10_rate = 50.7%`。

## 5. ZPJ 11-16 策略定位拍板（`D-64`）与 12 个样本逐门控解剖
- **核心决定（已写入 `knowledge/DECISIONS.md` D-64 与 `NOW.md`）**：
  1. **暂不交 Claude 复验 Run 115、暂不解锁 `Val_Pre2025`（`Val_Look_Count` 保持 `0`）**。
  2. **两条路线的核心定位区分（ZPJ 原话）**：
     - **Run 48 主干**：主要是**趋势已经形成之后的趋势中**（大均线河道成型后的顺势回踩 `MA10~MA20` 走廊 + 快线共振延续）。
     - **S-Trend（近期研究路线）**：是 **① 趋势刚开始（均线刚粘合拉开后的前 1~2 次回踩） / ② 短线快进快出 / ③ 在趋势中用另外一部分资金或部分仓位做高抛低吸**。
  3. **试跑效率原则**：后续跑策略先挑一个代表性品种快跑验证（几秒内看清结果），确认有效后再扩展覆盖全品种。
- **12 个样本（`STR-V2-0012/S-0468, S-0467, S-0300, S-0334, S-0336, S-0337, S-0338, S-0339, S-0350, S-0366, S-0376, S-0378`）解剖结论**：
  1. **识别率（Recall）**：`E5a_H25_Base` + `E1_SoftScore` 覆盖 11/12 个样本（唯一漏掉的 `S-0378` 被 `Run 48` 主干 `R48_D1_Strict` 在 `MJT+1` 命中）；而 `E2_V2_Main`（20 门控）仅认出 3/12（漏检率 75%，主要被 `pinch`、`s1_too_straight`、`s1_pause_reaccel`、`vs_mid_slowdown` 误杀）。
  2. **为什么样本识别率高（11/12），但 Run 114/115 回测结果不理想？**
     - **原因 ①（高召回但低精确率，真样本被假信号淹没）**：`E5a` 在设计段 `30m~1d` 放行了 `6,886` 笔、`E1` 放行了 `4,098` 笔，大量震荡假缩口和趋势末期第 4~6 次衰竭缩口混入其中（小周期仅保留前 1~2 次回踩 `H27_k_1_2` 即显著跑赢随机 `z = +2.36`）。
     - **原因 ②（定位与离场错配：拿大趋势死拿离场 `XCH3` 去考“趋势刚启动 / 短线快进快出 / 高抛低吸”）**：如 `S-0366`（入场后冲 `+3.65 ATR` 却被 `XCH3` 留仓死等破 `MA20` 倒亏 `-0.92R`）、`S-0467`（冲 `+5.51 ATR` 因未达宽止损的 `2R` 被 48 根超时磨平至 `+0.18R`）。
     - **原因 ③（`M6` 与慢对 `dg > 0` 把“低吸拐点”拖成“追高宽止损”）**：如 `S-0336` 在 `MJT` 当根 `E5a/E1/E2` 入场净赚 `+6.79R`，`M6` 拒掉当根、逼 `E5b` 晚 1 根追空，止损拉宽后仅赚 `+1.07R`（少赚 `5.72R`）；`S-0468` 从 `+1.92R` 跌至 `+0.59R`。

## 6. Run 116 单品种快筛探索（`2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore`）
- **文件**：
  - 预登记计划：[`PLAN.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_116_S%E8%B6%8B%E5%8A%BF%E5%8A%A8%E6%80%81%E5%85%B3%E7%B3%BB%E5%85%A5%E5%9C%BA%E7%A6%BB%E5%9C%BA%E4%B8%8E%E5%A5%BDK%E5%8A%A0%E6%9D%83%E5%8D%95%E5%93%81%E7%A7%8D%E6%8E%A2%E7%B4%A2_antigravity_explore/PLAN.md)
  - 脚本：[`run116_dynamic_strend_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_116_S%E8%B6%8B%E5%8A%BF%E5%8A%A8%E6%80%81%E5%85%B3%E7%B3%BB%E5%85%A5%E5%9C%BA%E7%A6%BB%E5%9C%BA%E4%B8%8E%E5%A5%BDK%E5%8A%A0%E6%9D%83%E5%8D%95%E5%93%81%E7%A7%8D%E6%8E%A2%E7%B4%A2_antigravity_explore/run116_dynamic_strend_explore.py)
  - 结果与报告：[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_116_S%E8%B6%8B%E5%8A%BF%E5%8A%A8%E6%80%81%E5%85%B3%E7%B3%BB%E5%85%A5%E5%9C%BA%E7%A6%BB%E5%9C%BA%E4%B8%8E%E5%A5%BDK%E5%8A%A0%E6%9D%83%E5%8D%95%E5%93%81%E7%A7%8D%E6%8E%A2%E7%B4%A2_antigravity_explore/results.json)、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_116_S%E8%B6%8B%E5%8A%BF%E5%8A%A8%E6%80%81%E5%85%B3%E7%B3%BB%E5%85%A5%E5%9C%BA%E7%A6%BB%E5%9C%BA%E4%B8%8E%E5%A5%BDK%E5%8A%A0%E6%9D%83%E5%8D%95%E5%93%81%E7%A7%8D%E6%8E%A2%E7%B4%A2_antigravity_explore/report.md)
- **核心实测结果**：
  1. **12 个典型正样本识别率从 `8/12` 提升至 `11/12 (91.7%)`**，且脉冲减速高抛 (`DX2_PulsePocket_DynDecel`) 在命中的 **11 个样本上做到 11/11 笔 100% 全盈利**：
     - `S-0468`：滞后 `+1 -> 0` 根，净利 `+0.59R -> +1.92R`（`DX2` `+1.35R`，`DX3` `+1.63R`）；
     - `S-0467`：滞后 `+2 -> 0` 根，`DX2` 脉冲落袋 **`+0.89R`**（死拿 48 根为 `-1.09R`）；
     - `S-0366`：2x 仓位当根命中，`DX2` 脉冲落袋 **`+1.18R`**（死拿 48 根为 `-0.92R`）；
     - `S-0336`：滞后 `+1 -> 0` 根，1x 基础仓当根入场净赚 **`+6.79R`**（`DX3` `+3.96R` vs 旧版 `E5b` `+1.07R`）；
     - 挽回旧版漏检的 `S-0337`（`2x` 仓，`+1.46R`）、`S-0338`（`1x` 仓，`+1.87R`）、`S-0378`（`1x` 仓，`+0.35R`）。
  2. **Stage-1 饱满度阈值与离场匹配的分水岭（“太松散 ↔ 太严苛”的精确数值边界）**：
     - 当要求 **强第一阶段饱满度 (`g_pk >= 1.10 * sqrt(s/10)`) + 好 K `1x/2x` 加权** 时，在 3 品种 `30m~1d` 设计段上（`625` 笔）单笔净期望最高：扣 1t **`+0.3651R`**、扣 2t **`+0.3222R`**（总净利 `+201.4R`，对随机 **`z = +2.57`**），优于 `M6` 硬门槛（`+0.2936R, z = +1.62`）和 `E0` 基线（`+0.2488R`）；且保留震荡环境 (`AllEnv`, `+0.2988R, z=+2.94`) 优于加 `AntiChop` (`+0.2879R, z=+2.30`)。
     - 当放宽至 **宽泛摆动 (`g_pk >= 0.60 * sqrt(s/10)`)** 时，交易笔数翻 3 倍（`1,944` 笔），此时死拿长线离场被弱摆动稀释，而配 **`DX2_PulsePocket_DynDecel`（快进快出见好就收）** 将胜率从 `29~31%` 大幅拉升至 **`42% ~ 48%`**，在 `E1_Swing_AntiChop`（`30m~1d` 扣 1t `+0.0875R`, 扣 2t `+0.0342R`, **`z = +2.63`**）及小周期（对同门控随机 **`z = +2.46 ~ +5.30`**）上显著跑赢随机对照。
  3. **Part 2 独立槽位验证（`run116_adaptive_dualtrack_fast.py` / `results_dualtrack.json`）**：
     - **废除“48 根”硬时钟（`DX_DynTrend_NoClock`：按入场载体自身固有周期 $\max(20, \text{round}(1.6 \cdot s_p))$ 检查载体反穿或慢线走平）在全部改进版入场（`E3a / E3b / E4`）上全面击败 `X0_Clock48_XCH3`**：
       - `E3a_StrongBulge_GoodK_Gate` (`30m~1d`)：`X0_Clock48` 胜率 `30.9%`、扣 2t `+0.1135R (+29.7R, z=+0.35)` $\to$ `DX_DynTrend_NoClock` 胜率 **`37.1% (+6.2%)`**、扣 2t **`+0.1378R (+37.5R, z=+0.85)`**。
       - `E3b_StrongBulge_Weight1x2x` (`30m~1d`)：`X0_Clock48` 胜率 `32.4%`、扣 2t `+0.0953R (+45.3R)` $\to$ `DX_DynTrend_NoClock` 胜率 **`35.9% (+3.5%)`**、扣 2t **`+0.1089R (+54.0R)`**；小周期 `3m~15m` 扣 1t 由 `-0.0028R` 转正为 **`+0.0174R`**，扣 2t 亏损从 `-37.2R` 收窄 30% 至 `-26.1R (z=+2.83)`。
       - `E4_DualTier_Adaptive_1x2x` (`30m~1d`)：`X0_Clock48` 胜率 `33.2%`、扣 2t `+0.0929R (+59.8R)` $\to$ `DX_DynTrend_NoClock` 胜率 **`37.3% (+4.1%)`**、扣 2t **`+0.1163R (+79.4R，总净利提升 +32.8%)`**。
     - **快进快出脉冲分批落袋（`DX_Track1_PulsePocket`：达 `+1.8R` 先落袋 50% 底仓、余仓保本跟 `MA3 < MA5` 或危险 K）**：
       - `E4 × DX_Track1_PulsePocket` (`30m~1d`, `917` 笔)：**胜率跃升至 `51.9%`**，扣 1t `+0.0809R`、扣 2t **`+0.0389R (+35.7R)`**，大幅跑赢同门控随机 `-0.0696R`（**`z = +2.85, p < 0.005`**），同点反手 `-0.187R`；且把在 `X0_Clock48` 下亏损 `-0.116R` 的震荡品种 **`DCE.p`（棕榈油）扭亏为盈（`E4 +0.031R / 329笔`，`E3b +0.043R / 259笔`）**。
     - **双子槽位独立分仓（`E5_TwoSubSlots_StrongPlusLight`：子槽位 A 跑 `E3b × DX_DynTrend_NoClock` 抓主波段 + 子槽位 B 跑 `E4L_LightSwing × DX_Track1_PulsePocket` 做快进快出高抛低吸）**：
       - 在 `Design_30m_1d` 上共 `838` 笔，**胜率 `42.8%`**，扣 1t **`+0.1248R`**，扣 2t **`+0.0822R (+68.9R)`**，同门控随机 `+0.0046R`（**`z = +1.09`**），同点反手 `-0.124R`（`60m +0.272R [48%胜率], 120m +0.058R, 240m +0.113R, 1d +0.319R [48%胜率]`）。
  4. **Part 3（`30m / 5m` 假信号 4 漏洞逐层单变量消融，`results_step_ablation_4fixes.json`）**：
     - 抓出 4 个具体漏洞：① `get_m6(j-1)` 把前一根好K次日的衰竭十字星赋 `2x` 双倍重仓（`30m` 上 31 笔胜率仅 `12.9%`、单笔 `-0.8500R`）；② 入场当根无顺势实体要求（`body < 0.25 ATR` 十字星/逆势阴线做多占近半，`-0.1431R ~ -0.2642R`）；③ `5m/30m` 载体还在加速坍塌（`dg_1 < 0`）仅靠 `MA3` 微勾抢跑（`5m` 上 127 笔 `-0.2772R` vs 已张口 29 笔 `+0.3637R`）；④ `5m` 逆 `MA60` 大河（37 笔胜率 `16.2%`、`-0.5811R`）。
     - 逐层单变量验证结果：`Step1_FixM6_NowOnly`（好K只认当根）+ `Step2_PlusTrendBar`（当根顺势实体 `>=0.20 ATR` 或当根好K）在 **12 个正样本上保持 `11/12` 零误杀**，把 3 品种 `Design_30m_4d`（`DX_DynTrend_NoClock`）从 `+0.0951R (+48.5R)` 推升至 **`+0.1584R (+65.1R, z=+0.92)`**（`30m` 从 `-0.037R` 转正为 **`+0.069R`**），把 `SmallTF_3m_15m` 扣 2t 亏损从 `-26.1R` 砍掉 80% 至 `-5.3R`（扣 1t **`+0.0457R`**，`3m +0.107R, 15m +0.027R, DCE.p +0.065R`）。而 `Step4`（一刀切要求 `MA20 > MA60`）反伤趋势刚启动的第一波收益，证实 ZPJ D-64“S-Trend 包含趋势刚开始（此时 `MA20` 尚未上穿 `MA60`）”。
  5. **Part 4（全市场 15 品种 × 11 个无重复周期设计段验证，`results_all15_design_verify.json`，`Val_Look_Count = 0`）**：
     - **未参与调参的 12 个品种（`HeldOut_12`）在 `Design_30m_4d` 與 `SmallTF_3m_15m` 上全线大幅改善**：
       - 在 `Design_30m_4d` 上：旧版 `E5b_Old_H25_WithM6` 在 `HeldOut_12` 仅 `+0.054R (+129.4R)`（`DX_DynTrend` 下 `+0.041R / +105.0R`）；锁定 `Step1+Step2` 后的 **`E3b_Step2_StrongBulge_1x2x`** 在 `HeldOut_12` 跃升至 **`+0.116R (+227.3R)`**（`X0`）与 **`+0.099R (+201.9R)`**（`DX_DynTrend`，单笔期望翻倍以上！），全 15 品种总净利达 **`+314.3R (+0.1344R)`**（`X0`）与 **`+270.2R (+0.1099R)`**（`DX_DynTrend`），且 **`30m (+0.040R~+0.084R) / 60m (+0.107R~+0.150R) / 120m (+0.200R~+0.226R) / 240m (+0.198R~+0.235R) / 1d (+0.214R~+0.368R)` 五个主力周期全线正期望**（旧版 `E5b` 在 `60m -0.057R`、`120m -0.016R` 为负）。
       - 在 `SmallTF_3m_15m`（`3m / 5m / 10m / 15m`）上：**未参与调参的 `HeldOut_12` 扣 2 tick 后大赚**：`E3b_Step2 × DX_DynTrend` 在 `HeldOut_12` 达 **`+0.066R (+255.4R)`**（全 15 品种 `4,409` 笔 **`+0.0567R / +250.0R`**），`E4_Step2 × DX_DynTrend` 在 `HeldOut_12` 达 **`+0.080R (+378.1R)`**（全 15 品种 `5,434` 笔 **`+0.0622R / +338.2R`**），且 **`3m (+0.097R) / 5m (+0.005R) / 10m (+0.018R) / 15m (+0.130R)` 四个小周期在 15 品种汇总下全部为正**！
       - 双子槽位组合 **`E5_Step2_TwoSubSlots_Combined`**：在 `Design_30m_4d` 上 `3,398` 笔、胜率 **`38.3%`**、扣 2t **`+0.0860R (+292.4R)`**（`HeldOut_12` `+0.072R / +197.9R`，10/15 品种盈利）；在 `SmallTF_3m_15m` 上 `6,193` 笔、胜率 **`38.5%`**、扣 2t **`+0.0303R (+187.5R)`**（`HeldOut_12` `+0.040R / +219.0R`）。

## 7. Claude Run 117（`F-51`）独立审查采纳与 Run 118（`F-52`）单管线同分母修复验证
- **Claude Run 117（[`REPORT_run117.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_117_run116_dynamic_strend_reverify_claude/REPORT_run117.md)）指出的 6 项问题及采纳情况**：
  1. 已补齐 [`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_116_S%E8%B6%8B%E5%8A%BF%E5%8A%A8%E6%80%81%E5%85%B3%E7%B3%BB%E5%85%A5%E5%9C%BA%E7%A6%BB%E5%9C%BA%E4%B8%8E%E5%A5%BDK%E5%8A%A0%E6%9D%83%E5%8D%95%E5%93%81%E7%A7%8D%E6%8E%A2%E7%B4%A2_antigravity_explore/report.md) 第 5 节的 `RO / z_RO` 与同分母 `RS / z_RS` 四列，并修订 [`knowledge/FINDINGS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md) `F-50` 标题与范围说明。
  2. 新建并跑完 **Run 118**（[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_118_S%E8%B6%8B%E5%8A%BFRun117%E5%AE%A1%E6%9F%A5%E4%BF%AE%E5%A4%8D%E4%B8%8E%E5%8D%95%E7%AE%A1%E7%BA%BF%E5%90%8C%E5%88%86%E6%AF%8D%E9%AA%8C%E8%AF%81_antigravity_explore/report.md) / [`results_run118.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_118_S%E8%B6%8B%E5%8A%BFRun117%E5%AE%A1%E6%9F%A5%E4%BF%AE%E5%A4%8D%E4%B8%8E%E5%8D%95%E7%AE%A1%E7%BA%BF%E5%90%8C%E5%88%86%E6%AF%8D%E9%AA%8C%E8%AF%81_antigravity_explore/results_run118.json)）：
     - **修复 1（统一管线 + 删掉 `2.8 ATR` 丢单上限与死代码 `sl_cluster` + 撤掉 `Step2`）**：实盘回测同一条管线恢复命中 **`10/12`**（`U1_Balanced_S1` / `U3_TightStop`）与 **`11/12`**（`U2_AllSwing_S1`）正样本；在 `U3_TightStop`（紧止损 `<=1.15 ATR` + 真 `1.8R` 目标）下，命中的 10 个样本 **10/10 全盈利（`+1.20R ~ +2.51R`）**。
     - **修复 2（真正删掉 48 根硬时钟 `DX_PureNoClock_XCH3` vs `X0_Clock48_XCH3` 单变量逐笔配对）**：在全部 8 组对比上，**纯删 48 根超时强平一致击败 `X0_Clock48`（`diff = +0.0123R ~ +0.0200R, z = +1.25 ~ +2.57`）**，而载体死叉早退（`DX_SlowMACross_NoClock`）与半仓 `1.8R` 早退（`DX_TruePulse_1.8R`）在同一批入场上均伤收益（`-0.007R ~ -0.105R`）。
     - **修复 3（同分母配对随机 `RS` 检验）**：`U1_Balanced_S1` 在 `HeldOut_12` 设计段 `+0.1165R vs RS +0.0722R (z_RS = +1.15)`（`30m` 单周期 `z_RS = +1.85`），但因 `0.60 * sqrt(s/10)` 触发过密（全市场 2 万笔）尚未过 `z >= 2.0` 门槛。
