# `LC5-EVO-D1.2 / CP-2 / WO-02a / EV02` 公共核心隔离与资格修复报告（`evidence/REPORT.md`）

## 1. 结论与门禁总览

- **工程结论**：`CORE_V2_QUALIFICATION_PASS_PENDING_REVIEW`（`all_g0_checks_passed = True`，`NEXT_NONE`）。
- **核心版本与硬截点**：`core_v2.0.0` ｜ 截点 `2023-12-31T23:59:59+08:00`（`ts = 1704067199`，右开上限 `1704067200`）。
- **旧套件永久状态与历史脚注**：`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`（`executed = False`）；保留 `INC-E01-S2-01`（本单新增 `>=` 截点暴露 `= 0`）。
- **适用范围**：仅限 `< 1704067200` `D10` 研究与成交桥；`live_monitor` 实盘切换未在本单测试且需另行书面授权。
- **核心校验指纹**：`checks_hash = 7d4469a96bdb944774f5a5c920fd0a641773120c1ed182f69faa10c37a54f89c` ｜ `assertions_hash = fb2b607945f77b81926772ad98b5ae340255a709664f526d71a5c4be5aebd523` ｜ `regression_hash = 913c22c30d5ed75d3a12321218010e1e75950e9ce464495db007b1f8ba4bba69` ｜ `fold_proof_hash = 8202a0dc8576f5389baa764443093b4d40294b4122c42b8aace561d8d406c8c7`。

## 2. 隔离边界、哨兵与父子进程开文件审计

| 核查项 | 数值 | 状态 |
| :--- | ---: | :--- |
| 合成越界哨兵通过 / 总数 | `14` / `14` | `PASS` |
| 等价合同通过 / 总数 | `17` / `17` | `PASS` |
| 获批 Parquet 下推读取次数 | `36` | `PASS` |
| 最大读取上海时间戳 | `1703862000` | `PASS` |
| 越界行物化数 | `0` | `PASS` |
| 禁用结局列投影数 | `0` | `PASS` |
| 审计轨迹总事件数 | `85` | `PASS` |
| 父进程审计事件数 | `44` | `PASS` |
| 子进程获批 D10 开文件数 | `36` | `PASS` |
| 哨兵实时拦截事件数 | `4` | `PASS` |
| 生产非法打开与禁区实际打开数 | `0` / `0` | `PASS` |
| AST 审计文件数 (`core_v2` / 全 `src`) | `9` / `17` | `PASS` |
| 父进程运行末禁用 `sys.modules` 数 | `0` | `PASS` |

## 3. 完整合同汇总表

| 编号 | 合同名称 | 合成夹具 | 真实 D10 夹具 | 负例变异拦截 | 结论 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `test_01` | `no_lookahead_truncation_invariance` | `True` | `True` | `True` | `PASS` |
| `test_02` | `macro_to_micro_causal_alignment_and_240m_inference` | `True` | `True` | `True` | `PASS` |
| `test_03` | `mixed_timeframe_sorting_by_bar_close_timestamp` | `True` | `True` | `True` | `PASS` |
| `test_04` | `touch_ma_bounded_and_long_short_mirror` | `True` | `True` | `True` | `PASS` |
| `test_05` | `signed_dist_ma_opposite_signs` | `True` | `True` | `True` | `PASS` |
| `test_06` | `turn_sync_requires_all_four_elements` | `True` | `True` | `True` | `PASS` |
| `test_07` | `same_bar_breakeven_arm_and_intrabar_retrace` | `True` | `True` | `True` | `PASS` |
| `test_08` | `gap_stop_fills_at_open_price` | `True` | `True` | `True` | `PASS` |
| `test_09` | `per_symbol_real_d10_tick_and_multiplier` | `True` | `True` | `True` | `PASS` |
| `test_10` | `branch_isolation_strict_min3_5ma_bounds` | `True` | `True` | `True` | `PASS` |
| `test_11` | `true_flip_same_bar_same_price_opposite_side` | `True` | `True` | `True` | `PASS` |
| `test_12` | `unbiased_random_baseline_shuffle_before_cooldown` | `True` | `True` | `True` | `PASS` |
| `test_13` | `self_check_a_no_stop_long_plus_short_zero` | `True` | `True` | `True` | `PASS` |
| `test_14` | `self_check_b_shuffled_increments_zero_mean` | `True` | `True` | `True` | `PASS` |
| `test_15` | `shared_account_cross_tf_dedup_max_total_r_and_adv_ev30_01` | `True` | `True` | `True` | `PASS` |
| `test_16` | `independent_spec_reference_trade_for_trade_parity` | `True` | `True` | `True` | `PASS` |
| `test_17` | `report_numbers_ast_sys_modules_and_prepare_series_parity` | `True` | `True` | `True` | `PASS` |

## 4. 关键缺陷修复定量指标

### 4.1 `test_02` 时钟推断与迟发父棒拦截

| 品种 | 棒数 | 开盘差 P10 | 旧算法推断 | 新版元数据推断 | 新版仅时间戳推断 | 因果违例 |
| :--- | ---: | ---: | :--- | :--- | :--- | ---: |
| `CZCE.OI` | 3775 | 615 | `615m` | `240m` | `240m` | 0 |
| `DCE.lh` | 722 | 1440 | `1d` | `240m` | `1d` | 0 |
| `DCE.p` | 3775 | 615 | `615m` | `240m` | `240m` | 0 |
| `INE.sc` | 4007 | 240 | `240m` | `240m` | `240m` | 0 |
| `SHFE.ni` | 3775 | 720 | `720m` | `240m` | `240m` | 0 |

- 迟发父棒实测拦截微棒数：`3`。

### 4.2 `test_10` 分支隔离与松阈值负例泄漏

| 品种 | 总信号 | `Min3_5MA` 笔数 | `Min3_5MA` 最小 | `Min3_5MA` 最大 | `L0_Base` 笔数 | 重叠 | 松阈值泄漏 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `CZCE.OI` | 104 | 5 | 1.228 | 1.502 | 87 | 0 | 7 |
| `DCE.p` | 116 | 6 | 1.248 | 1.727 | 95 | 0 | 1 |

### 4.3 `test_14` 洗牌鞅零均值收紧核验

| 夹具 | 种子数 | 配对数 | `mean_nostop_r` | `mean_x2_r` | `se_x2_r` | `z_x2` | 结论 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| 合成零漂移鞅 | 32 | 577 | 0.0 | 0.010222 | 0.03597 | 0.2842 | `PASS` |
| `CZCE.OI` 真实增量洗牌 | 32 | 2201 | 0.0 | 0.013871 | 0.021207 | 0.6541 | `PASS` |
| `DCE.p` 真实增量洗牌 | 32 | 1809 | 0.0 | 0.006753 | 0.023903 | 0.2825 | `PASS` |

- 短窗少种子诊断平均标准误：`0.110935`；收紧门限：`tol_mean_x2_r = 0.05`、`tol_abs_z_x2 = 2.5`；正漂移负例变异（`0.15`）得 `mean_x2_r = 2.662236`、`z_x2 = 6.4026`（`caught = True`）。

## 5. 防篡改套件摘要

- 防篡改通过 / 总用例：`15` / `15`（`all_passed = True`）。
