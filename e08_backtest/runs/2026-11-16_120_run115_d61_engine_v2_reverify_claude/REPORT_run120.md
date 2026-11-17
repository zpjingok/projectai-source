# Run 120 · Claude 独立复验 Run 115（D-61 正式回测引擎 v2 设计段重冻版）

> **审查结论与最终放行判定**：**APPROVE（批准在 ZPJ 授权后传入 `--unlock-val-token 0d94ec7c81cd` 一次性解锁 `Val_Pre2025`）**。本轮复验全程保持 `Val_Look_Count = 0`（`val_pre2025_trades_evaluated = 0`、`mt4_look_count_increment = 0`），未向冻结脚本传入真实解锁 token。20 个底层依赖指纹 `20/20` 一致；全量只读重跑除实时文件字段与耗时外 `14807/14807` 叶子节点 0 差异（`0` 差）；报告生成器 [`build_report_run115.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/build_report_run115.py)（`3ba41be8efb8`）与原 [`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/report.md)（`c2a60dc4c784`）逐字节一致；独立补测 Layer ② 背景打分、Layer ③ 接力加仓及短线 14 格截断均 **`0` 差异**；Run 114 四项审查问题已全部落实验收。下文所有数字均由 [`make_report_run120.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/make_report_run120.py) 从 [`audit_summary.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/audit_summary.json) 与 [`results_design_only.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/results_design_only.json) 自动读取生成。

## 0. 核对摘要与总判定表

| 审查维度 | 核验结果 | 关键实测证据 | 判定 |
| :--- | :--- | :--- | :---: |
| 底层依赖与脚本指纹 | `20/20` 一致；`8/8` 模块来源一致 | 冻结脚本 [`run115_d61_backtest_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/run115_d61_backtest_engine_v2.py) = `0d94ec7c81cd`；`BACKTEST_PLAN_D61.md` v2.1 = `9cd0b2c21d69` | **PASS** |
| 硬件安全锁（`Val_Look_Count=0`） | 拦截 `101745` 笔；算盈亏 `0` 笔 | 错 token 拒绝退出 = `True`；全部 `Val_Pre2025` 槽位为 `None` = `True` | **PASS** |
| 全量只读复跑与报告生成 | 核心 `14807` 叶子 `0` 差；报告逐字节一致 = `True` | 原报告 `c2a60dc4c784` vs 重建 `c2a60dc4c784`；`PLAN.md` D0~D2 原文逐字匹配 = `True` | **PASS** |
| 因果性与独立截断补测 | 原自检 + 独立补测 Layer ②/③/短线 `67` 笔均 `0` 差 | 原 200 点篡改 `0`（Leak A `28/200`，B `54/200`）；补测 `0` 差（含 `60` 次加仓点截断） | **PASS** |
| Run 114 四项修复验收 | 4/4 全过；D2 原文引用并如实标 FAIL | Holm `m=3` 状态匹配 = `True`；B2 随机非零 `24/24`；1.2 节 `112/112`；`both_sides` `50.7%` | **PASS** |

## 一、底层依赖指纹与检验段硬件锁审计（清单 1）

### 1.1 待审对象与复跑文件 SHA256[:12]

| 对象 | 文件 | 实测 SHA256[:12] |
| :--- | :--- | :---: |
| 冻结回测脚本 v2 | [`run115_d61_backtest_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/run115_d61_backtest_engine_v2.py) | `0d94ec7c81cd` |
| Run 115 设计段 JSON | [`results_design_only.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/results_design_only.json) | `e2fc98233470` |
| 报告生成器 | [`build_report_run115.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/build_report_run115.py) | `3ba41be8efb8` |
| 报告 Markdown | [`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/report.md) | `c2a60dc4c784` |
| 预登记 PLAN | [`PLAN.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/PLAN.md) | `cf9d20c994e9` |
| 方案协议 v2.1 | [`BACKTEST_PLAN_D61.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/BACKTEST_PLAN_D61.md) | `9cd0b2c21d69` |
| Run 120 逐字节副本脚本 | [`run115_d61_backtest_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/run115_d61_backtest_engine_v2.py) | `0d94ec7c81cd` |
| Run 120 复跑 JSON | [`results_design_only.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/results_design_only.json) | `bee6159bde74` |

### 1.2 20 个底层依赖文件 SHA256[:12] 独立重算与模块来源核对

- 依赖文件独立重算一致：**`20 / 20`**；运行时 `module_origins` 实盘路径与哈希一致：**`8 / 8`**（无同名文件顶替）。

| 依赖文件相对路径 | 脚本预期 | 硬盘实测 | 一致 |
| :--- | :---: | :---: | :---: |
| `e08_backtest/core_v1/__init__.py` | `6841054e96d5` | `6841054e96d5` | `True` |
| `e08_backtest/core_v1/baselines.py` | `f093621b6096` | `f093621b6096` | `True` |
| `e08_backtest/core_v1/data.py` | `c94209a73d19` | `c94209a73d19` | `True` |
| `e08_backtest/core_v1/features.py` | `cfed0c0662be` | `cfed0c0662be` | `True` |
| `e08_backtest/core_v1/portfolio.py` | `2a36cfa7fdba` | `2a36cfa7fdba` | `True` |
| `e08_backtest/core_v1/report.py` | `73a71a2cdda8` | `73a71a2cdda8` | `True` |
| `e08_backtest/core_v1/sim.py` | `3f14436bfb27` | `3f14436bfb27` | `True` |
| `e08_backtest/core_v1/timeline.py` | `10ebfef0647d` | `10ebfef0647d` | `True` |
| `e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json` | `5007268568fb` | `5007268568fb` | `True` |
| `e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py` | `c1a9ef2dd6ce` | `c1a9ef2dd6ce` | `True` |
| `e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/BACKTEST_PLAN_D61.md` | `9cd0b2c21d69` | `9cd0b2c21d69` | `True` |
| `e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/make_round7.py` | `fc592deba42e` | `fc592deba42e` | `True` |
| `e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_background_scorer_v2_frozen.py` | `3263db65d77c` | `3263db65d77c` | `True` |
| `e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_curve_detector_v2_frozen.py` | `cc1851520002` | `cc1851520002` | `True` |
| `e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_fan_relay_v2_frozen.py` | `0fc81bdda547` | `0fc81bdda547` | `True` |
| `e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_m6_goodk_v22_no_step5_6.py` | `43066c7fb7d2` | `43066c7fb7d2` | `True` |
| `e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity/s_curve_detector_v2_1_h25.py` | `8b802317b89e` | `8b802317b89e` | `True` |
| `e08_backtest/runs/2026-11-15_108_kbar_v22_step_ablation_claude/m6_goodk_v2.2_no_step5_6.json` | `d751bef5e2ec` | `d751bef5e2ec` | `True` |
| `e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity/s_kbar_recognizers_v2_final_frozen.py` | `d35d7df6fd17` | `d35d7df6fd17` | `True` |
| `research-ui/data_adapter.py` | `1b85ea9b8d16` | `1b85ea9b8d16` | `True` |

### 1.3 `--unlock-val-token` 两步硬件锁静态与动态审计

- **错 token 拒绝测试**：向副本传入 `--unlock-val-token INVALID_0000`，立即以退出码 `1` 拒绝并抛出 `RuntimeError`（核验匹配 = `True`，日志 [`invalid_token_test.log`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/invalid_token_test.log)）。
- **默认锁死模式隔离**：`mode = design_only_val_locked`，`val_look_count_increment = 0`，`mt4_look_count_increment = 0`；源码检查确认 `gated_pools`（第 1255–1257 行）、`execute_and_lock_candidates`（第 1318–1321 行）与 `e5b_candidates_both_sides`（第 1634–1635 行）在 `not unlock_val` 时直接跳过 `Val_Pre2025`（拦截候选信号 **`101745`** 笔，执行盈亏评估 **`0`** 笔）；全 JSON 中所有 `Val_Pre2025` 结果槽位均为 `None`/缺省（`True`）。
- **MT4 零读取验证**：全源码含 `mt4` 字样共 `1` 行（`"mt4_look_count_increment": 0,`），无任何外部 MT4 文件加载路径。

## 二、因果性与可复现性核验（清单 2）

### 2.1 全量只读复跑与报告生成一致性

- **Run 120 复跑耗时**：`1121.16s`（原 Run 115：`1107.99s`）。
- **JSON 核心字段逐格比对**：排除 `elapsed_sec` 与依赖实时文件的 `section_1_2_portfolio_non_conflict`，其余全部 `14807` 个叶子节点与原 JSON **`0` 处差异**（100% 逐字节数值复现）。
- **实时组合重叠字段（`section_1_2_portfolio_non_conflict`）**：Run 115 `{'evaluated': True, 'e5b_short_trades_checked': 10767, 'concurrent_same_symbol_rate': 0.184, 'opposite_direction_hedge_rate': 0.0366, 'daily_return_corr_with_run48': -0.0569}` vs Run 120 `{'evaluated': True, 'e5b_short_trades_checked': 10767, 'concurrent_same_symbol_rate': 0.184, 'opposite_direction_hedge_rate': 0.0366, 'daily_return_corr_with_run48': -0.0571}`（差异数 `1`，系 `live_monitor/state/positions.json` 在 Run 115 冻结后实时更新未平仓单导致）。
- **纯 JSON 报告生成验证**：调用 Run 115 的 `build_report_run115.py` 读取 Run 115 原 JSON 输出至 [`repro_report_from_r115_json.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/repro_report_from_r115_json.md)（`c2a60dc4c784`），与原 `report.md`（`c2a60dc4c784`）**逐字节完全一致 = `True`**；`PLAN.md` D0/D1/D2 预登记原文在 `report.md` 第 2 节逐字引用 = **`True`**。
- **单变量改动隔离（vs Run 114）**：`safety_and_anti_cheat_checks`（50 叶子 `0` 差）、`group_A_entry_ablation`（4456 叶子 `0` 差）、`group_A_E6`（44 叶子 `0` 差）、`group_C`（276 叶子 `0` 差）均保持 100% 一致。

### 2.2 D0 / D1 原生自检与 Layer ②/③/短线独立截断补测

- **D0 / D1 原生自检核实**：200 点分层篡改 `0/200` 差异；真管线埋错 Leak A 检出 `28/200`（临界负例 `13/100`）、Leak B 检出 `54/200`（临界负例 `10/100`）；50 笔 `XCH3_Causal` 离场截断 `0/50` 差异；公共核心自检 A 多空对称误差 `0.00e+00`；9 个入场变体下 10 个离场/前向诊断键集合 100% 一致（`d1_fixed_entry_list_across_exits = True`）。
- **独立截断补测（补齐原脚本未测的 Layer ② 背景打分、Layer ③ 接力加仓及短线 14 格）**：从 8 个代表品种×周期的设计段池（共 `460` 笔候选）分层抽取 **`67`** 笔交易（含 `E2_V2_Main` `5` 笔、`E5b_H25_WithM6` `62` 笔、其中含 `TAIL_CAP` `30` 笔、`L3_SafePyramid` 加仓 `18` 笔、`L3b_Simple05ATR_Add` 加仓 `42` 笔），全部 **`0` 差异**：

| 截断核验项目 | 检查样本/点数 | 差异数 | 结论 |
| :--- | :---: | :---: | :---: |
| 入场 Bar `J` 截断（信号 + 载体对 + `tc/pk/tr`） | 67 | 0 | **PASS** |
| 入场 Bar `J` 截断（Layer ② `score_s_background` 层数与分值） | 67 | 0 | **PASS** |
| 入场 Bar `J` 截断（Layer ③ `TAIL_CAP` 尾段降仓判定） | 67 | 0 | **PASS** |
| 最大 `exit_idx` 截断（实验组 A/C 全部 8 个离场分支） | 67 | 0 | **PASS** |
| `max_exit_idx` 与 `L3_SafePyramid` 自身 `exit_idx` 截断（6 加仓方案） | 67 | 0 | **PASS** |
| 触发加仓 Bar `add_bar` 精确截断（`L3_SafePyramid` + `L3b_05ATR`） | 60 | 0 | **PASS** |
| `J+48` 截断（1.2 节短线 12 目标 + 2 危险 K + 2 超时对照） | 65 | 0 | **PASS** |

## 三、Run 114 四项审查问题的逐条落实验收（清单 3）

### 3.1 修复 1：3 候选主判准（$m=3$ Holm）与 D2 FAIL 如实裁决

- **D2 预登记与如实标 FAIL**：`E5a_H25_Base`（`6886` 笔，扣 2t `+0.1046R`）挂 `+M6_GoodK_D62` 后，保留 `1630` 笔均值 **`+0.0103R`** < 过滤 `5256` 笔均值 **`+0.1338R`**（差 `-0.1235R`，`z = -2.25`），`PLAN.md` 原文逐字引述且 `report.md` 如实标为 **FAIL**。
- **$m=3$ Holm 独立重算（设计段参考，排名/门槛/状态 100% 一致 = `True`；次级 $m=6$ 一致 = `True`；家族 C $m=7$ 一致 = `True`）**：

| 排名 | 候选变体 | H20 事件 | 扣 2t 均 R | z (`cSE`) | 单尾 p | Holm α_k | 原脚本 `p_holm` | 标准 `cummax p` | 状态 |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 | `E2_V2_Main` | 56 | +0.6048 | +1.276 | 0.10098 | 0.01667 | 0.30293 | 0.30293 | `INSUFFICIENT_POWER` |
| 2 | `E1_SoftScore` | 1524 | +0.1297 | +1.133 | 0.12861 | 0.02500 | 0.25721 | 0.30293 | `FAIL` |
| 3 | `E5b_H25_WithM6` | 1430 | +0.0579 | -0.586 | 0.72106 | 0.05000 | 0.72106 | 0.72106 | `FAIL` |

### 3.2 修复 2：纯顺势门控随机基准行（`Gated_Random_XCH3_Baseline`）

| 切片 | 配对笔数 N | 种子数 | 均值 Net2t R | 中位数 P50 | Seed SD | 对 0 的 z 值 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `Design_2025_2026_30m_1d` | 3562 | 200 | **+0.0935** | +0.0921 | 0.0363 | +2.58 |
| `SmallTF_Seen_Heavy_6` | 3069 | 200 | **-0.0351** | -0.0335 | 0.0473 | -0.74 |
| `SmallTF_Light_Unseen_9` | 4709 | 200 | **-0.0792** | -0.0796 | 0.0407 | -1.95 |

### 3.3 修复 3：B2 静态分桶与 1.2 节子表真实随机对照 + B1 同分母随机 z 值

- **零占位消除核验**：实验 B2 全部静态分桶真实随机对照非零率 **`24/24`**（设计段 `Bucket_3L` `+0.1128R` vs 同门控随机 `+0.3060R, z=-1.73`；小周期 `H27_k_1_2` `+0.0016R` vs 随机 `-0.0932R, z=+2.36`）；第 1.2 节合并表（含 `Small_Seen_Heavy_6` / `Small_Light_Unseen_9`）真实随机对照非零率 **`112/112`**；实验 B1 全部 16 格 `rand_same_denom_p50` 与 `z_cSE_vs_rand_same_denom` 已补算完成率 **`16/16`**。

| 变体 (设计段 B1) | 方案 | 扣 2t 均 R | 同分母随机 P50 | 同分母对随机 z (`cSE`) | 跨分母对 S1 配对 z |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `E5b_H25_WithM6` | `S0_StructStop_14tGate` | +0.0580 | +0.0932 | **-0.58** | +0.00 |
| `E5b_H25_WithM6` | `S1_H29_ATRFloor05` | +0.0579 | +0.0906 | **-0.56** | +0.00 |
| `E5b_H25_WithM6` | `S2_H29_PureATR10` | +0.2198 | +0.1677 | **+0.45** | +3.45 |
| `E5b_H25_WithM6` | `S3_H25_ClusterStop` | +0.0596 | +0.0803 | **-0.40** | +0.10 |
| `E2_V2_Main` | `S0_StructStop_14tGate` | +0.6048 | -0.0052 | **+1.37** | +0.00 |
| `E2_V2_Main` | `S1_H29_ATRFloor05` | +0.6048 | +0.0269 | **+1.34** | +0.00 |
| `E2_V2_Main` | `S2_H29_PureATR10` | +0.5966 | -0.1155 | **+1.28** | -0.05 |
| `E2_V2_Main` | `S3_H25_ClusterStop` | +0.3080 | +0.0653 | **+0.68** | -2.18 |

### 3.4 修复 4：`both_sides` 诊断行 `hit_t10_s10_rate` 补算

- 设计段 `group_A_E5b_K1_both_sides_same_slot_diag`（`3328` 笔）：`hit_t10_s10_rate = 50.72%`（`0.5072`，报告显示 `50.7%`，盈亏平衡 `55.6%`），修复完成。

## 四、独立代码审查发现的 5 项非阻塞细节（不阻塞放行，须在解锁报告与读法中落实）

1. **解锁 `Val_Pre2025` 后须另建解锁版报告生成器（不可复用 `build_report_run115.py`）**：[`build_report_run115.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/build_report_run115.py) 中共存在 `21` 处硬编码 `Design_2025_2026`（如第 56, 57, 58, 68, 106, 111 行等），虽第 8 节会自动切至 `Val_Pre2025`，但第 4/5/6/7 节仍只读 `Design_2025_2026`。待解锁生成 `results_val_unlocked.json` 后，应**新建独立报告脚本**同步输出 `Val_Pre2025` 全套主表与诊断表，切勿修改 `0d94ec7c81cd` 脚本。
2. **Holm 表展示列 `p_holm` 未取逐步累积最大值（不影响裁决）**：`run115_d61_backtest_engine_v2.py` 第 `1057` 行计算 `p_holm = min(1.0, p_unadj * k_rem)` 时未做 `cummax` 单调保护，导致如 `E1_SoftScore`（Rank 2）显示 `p_holm = 0.25721` 小于 Rank 1 `E2_V2_Main` 的 `0.30293`（标准 Holm 应为 `0.30293`）。但裁决 `still_passing` 与 `status` 严格按步进门槛及 `z >= 2.0` 判定，完全准确。
3. **`section_1_2_portfolio_non_conflict` 读取实时 `positions.json` 未截断**：引擎第 `2437` 行直接读取最新 `live_monitor/state/positions.json`，随实盘新开/平仓会轻微漂移（仅影响 7.4 节组合重叠率描述，不影响主判准与策略收益）。
4. **小周期涨跌停锁板极小 ATR 对 1.2 节 `Small_Seen_Heavy_6` `DK` 随机 SD 的单点放大（`Val_Pre2025` 零影响）**：全市场 15 品种 × 11 周期扫描显示，`Val_Pre2025 (30m~1d)` 出现 `atr_eff < 2 tick` 的 K 线数为 **`0`** 根、`Design_2025_2026 (30m~1d)` 为 **`0`** 根；该现象仅存在于 `3m~15m`（共 `10866` 根，如 `GFEX.lc` `5m/10m/15m` `min_atr_eff = 0.0 / 0.1429 < 20 tick`），使 1.2 节 `Small_Seen_Heavy_6` 下 `DK_S0.5/1.0` 个别随机点 ATR 归一化收益方差放大、`z_vs_rand` 缩至 `-0.003 / -0.005`（不参与主判准且与 1.2 节全负期望结论一致）。
5. **次级诊断辅助指标口径备忘**：① E6、B1/B2 内部配对及 Group C 的辅助 `z` 采用逐笔 SE（如第 `2090` 行），而主判准与 B1 同分母对照均严格使用事件聚类 `cSE` + 周 Bootstrap；② B2 第 `2203` 行按 `abs(r) > 1e-12` 计 `n_trades`，故 `L1_Flat1` 显示 `3560` 笔（`2` 笔净收益恰好为 `0`），`mean_net2t_r_per_signal` 仍正确按全候选信号数平均；③ 小周期 B1 `S0` 第 `1385` 行实盘滤掉了 `< 14 tick` 交易，但同分母随机池未过滤 `< 14 tick` 柱（只影响 `SmallTF_All` 诊断，不影响 `30m~1d`）。

## 五、本目录（Run 120）产物清单

| 文件 | 说明 | SHA256[:12] |
| :--- | :--- | :---: |
| [`run115_d61_backtest_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/run115_d61_backtest_engine_v2.py) | Run 115 冻结脚本逐字节只读副本 | `0d94ec7c81cd` |
| [`invalid_token_test.log`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/invalid_token_test.log) | 错误解锁 token 硬件拒绝日志（退出码 1） | `5f765403167e` |
| [`results_design_only.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/results_design_only.json) | Run 120 锁死检验段全量复跑输出 | `bee6159bde74` |
| [`repro_stdout.log`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/repro_stdout.log) | Run 120 全量复跑标准输出日志 | `bf3f7eeba1a9` |
| [`repro_report_from_r115_json.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/repro_report_from_r115_json.md) | 用 build_report_run115.py 从 Run 115 JSON 重建报告 | `c2a60dc4c784` |
| [`audit_run115_independent.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/audit_run115_independent.py) | 独立深度审计与 Layer 2/3/短线截断补测脚本 | `b1aa645fb34f` |
| [`audit_summary.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/audit_summary.json) | Run 120 全量核验汇总 JSON | `5b97a351cb69` |
| [`make_report_run120.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_120_run115_d61_engine_v2_reverify_claude/make_report_run120.py) | Run 120 报告生成器 | `2e544d08a291` |
