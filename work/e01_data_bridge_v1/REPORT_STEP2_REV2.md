# E01 Step 2 Rev.2 最小同范围修复验收报告（`REPORT_STEP2_REV2.md`）

> [!IMPORTANT]
> **最高允许工程结论：`E01_PILOT_PASS`**（`CALIBRATION_NOT_RUN` / `FILL_BRIDGE_G0=BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` / `HISTORICAL_INCIDENT_RECORDED=INC-E01-S2-01` / `PENDING_INDEPENDENT_REVIEW`）。
> 本轮严格仅在 `work/e01_data_bridge_v1/` 新增 `*_rev2*` 文件，全部 `40` 份既有封存物与全局账本 317 行字节零改动（`all_protected_unchanged=True`）；`0` 次重开 `runs/wo_inc01_20261215/local_cache/`；`0` 次导入或执行 `e08_backtest* / quant_lib* / data_adapter / test_core_v1`（运行末尾 `sys.modules` 硬断言通过）；历史事故 `INC-E01-S2-01` 永久继承保留。**当前已停机，未进入 Step 3。**

## 1. 四项强制修复与治理门禁总览

| 修复项 | 状态 | 核心实测事实（全部由 JSON 生成） |
|---|---|---|
| **1. 保护封存物 + 零重开 `local_cache`** | `PASS` | `40` 份受保护文件（含 `E00_REVIEW.zip`、`E01_STEP1_REVIEW.zip`、`E01_STEP2_REVIEW.zip`、`d_only_cache/` 3 份洁净文件及 317 行全局账本）全部字节未变；`local_cache_reopened_count=0`；直接按 SHA-256 复用 `A2` `d_only_cache` |
| **2. 递归 AST 扫描 + 斩断 `data_adapter` 隐式导入链** | `PASS` | `e08_backtest/core_v1/tests/test_core_v1.py` 全部 `17/17` 项锁定为 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA`（`tests_reading_tainted_self_attrs=9` 项，覆盖 `test_01/02/10/11/12/13/14/16/17`）；Rev.2 源码与运行期 `sys.modules` 均无 `data_adapter / e08_backtest / quant_lib / test_core_v1`（`passed=True`） |
| **3. 纯标准库零 I/O 合成桥接契约测试** | `PASS` | 5 项纯内存契约全过（`0t/1t/2t` 逐腿成本与 `0t` 陷阱检出 `True`、混周期 `close_ts` 排序 `['15m', '60m', '240m']`、跳空开盘止损 `True`、同棒保本回撤 `True`、多空镜像误差 `0.0`）；同时登记 `core_v1` 现役 `3` 项待修缺陷，维持 `FILL_BRIDGE_G0` 未签收 |
| **4. Pass 1 四列收紧 + 实测数据事实披露 + 继承 `INC-E01-S2-01`** | `PASS` | Pass 1 投影收紧为 4 列（禁投 `e1_exit_ts` 与结局列）；披露 `A2` 周期覆盖差、`W` `NaN` 清单、`d1` 非 D10/`B0` 与 `OBS-03`；`EXPOSURE_STEP2_REV2.json` 永久继承 `INC-E01-S2-01` 且 `rev2_new_locked_domain_exposure=False` |

## 2. 历史事故 `INC-E01-S2-01` 永久继承记录（零洗白）

- **编号与定性**：`INC-E01-S2-01`，双端审计裁定为 `CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`（v1 永久锁定为 `INVALID_STEP2_CORE_V1_SETUPCLASS_2026_LEAK`，提交 `8b52c06aa57fc766f93ed4f6b888c4eb4f3c9db7`，复验包 SHA-256 `53e04bf3e5dca769dab2440979d87c0858e0d08489c40c7d0a9dd4fce7bb8e08`）。
- **核准底层路径附注**：原 v1 `TestCoreV1Spec17.setUpClass()` 调用 `load_pair_data('KQ.i@DCE.p', '240m', '60m', data_cutoff='2026-11-09T15:00:00+08:00')`，经本机核查 `research-ui/data_adapter.py:945,1014 -> market-data/tq-pro-archive/session_bars/futures_index/DCE_p/ (240m & 60m)`（默认窗口 `>= 2025-07-01 .. 2026-11-09`），确认仅属子进程内受控读取、未污染 `d_only_cache/` 与 `CZCE.OI` 试点，`DCE.p` 保留 `< 2024-01-01` D 域资格，但本条暴露记录须在 Step 3 与 E01 结案持续保留。
- **Rev.2 零新暴露**：`rev2_new_locked_domain_exposure = False`，`pytest_invoked_on_core_v1_in_rev2 = False`，`loaded_forbidden_modules = []`。

## 3. 复用 `A2` `d_only_cache` 只读审计与 Step 3 / E02 衔接披露

### 3.1 `w2b_v2_strict_outcomes` 与旧 `w128` 特征缓存周期覆盖差

| 表名（`A2_SB1_MainTF` D 域 `< 2024-01-01`） | 总行数 | `30m` | `60m` | `240m` |
|---|---:|---:|---:|---:|
| `w2b_v2_strict_outcomes_A2_D_only.parquet` | `28963` | `17378` | `9065` | `2520` |
| `Cohort_W2_A2_SB1_MainTF_meta_D_only.parquet`（`w128` 特征缓存） | `18056` | `15827` | `2229` | `0` |

### 3.2 `Cohort_W2_A2_SB1_MainTF_features_D_only.npz` 非有限值清单

| 特征键 | 形状 | 含 `NaN` 列数 | `NaN` 总元素数 | 波及行数（占比） | `Inf` 数 |
|---|---|---:|---:|---:|---:|
| `K_phys` | `[18056, 10]` | `0` | `0` | `0` (`0.00%`) | `0` |
| `R` | `[18056, 11]` | `0` | `0` | `0` (`0.00%`) | `0` |
| `S` | `[18056, 83]` | `0` | `0` | `0` (`0.00%`) | `0` |
| `T` | `[18056, 336]` | `0` | `0` | `0` (`0.00%`) | `0` |
| `W` | `[18056, 194]` | `39` | `66658` | `14867` (`82.34%`) | `0` |

### 3.3 Step 3 与 E02 衔接预登记项

- **Step 3 `d1` 队列白名单提醒**：d1_meta.parquet contains non-D10 symbols (CZCE.FG, CZCE.MA) and d1_features_cache.npz contains unlisted key B0.npy; Step 3 pre-crop MUST enforce DOMESTIC_ALLOWED_10 and 5-key NPZ whitelist.
- **E02 继承 `OBS-03` 确定性提醒**：Sealed E00 work/dual_route_sandbox_v1/src/calibration_n3_v3.py:424 uses next(iter(don_gids)). E00 remains strictly read-only/untouched; replace with sorted(don_gids)[0] upon E02 inheritance.
- **原 `core_v1` 现役待修 3 项（v1 实测留档，另案 `core_v2` 处理，未签收前禁开 `A31–A35 / V41`）**：`test_02_macro_to_micro_causal_alignment_and_240m_inference`（`AssertionError: '585m' != '240m' (session bar spacing vs naive infer_tf_label)`）、`test_10_branch_isolation_strict_min3_5ma_bounds`（`AssertionError: 0 not greater than 0 (empty Min3_5MA count under default 2025-07-01..2026-11-09 window)`）、`test_14_self_check_b_shuffled_increments_zero_mean`（`AssertionError: Shuffled return mean 0.1002 exceeded tolerance`）。

## 4. 独立去依赖 `CZCE.OI` `60m` 单段试点对拍（与 v1 洁净段逐位一致）

- **单段范围**：`CZCE.OI105|2020-12-16|2021-04-15`（自有 `880` 棒，主力评估窗 `474` 棒，LEGACY 合约首棒前拼接 `14` 棒 `< 1704038400` 指数预热且 `eval_window_mask=False` 通过校验，5m 子棒 `10116` 棒）。
- **去依赖适配器 vs v1 跨对拍**：`standalone_rev2_vs_v1_reconciliation_exact.passed = True`（离散误差 `0`，连续最大差 `0.0`）；`ohlc_w128_sha16` 匹配 `64/64`（`100.0%`）；`ATR14` / `cost_2t` / `H8/16/32/48` 净推进误差全为 `0.0`；`d_only_cache` `R4`/`K5` float32 最大误差 `2.265e-07` / `5.852e-08`；`0t/1t/2t` 成本 `0.412 / 1.412 / 2.412`。

| 指标（`CZCE.OI105` `60m`） | STRICT 全主力窗 (`474`) | LEGACY 全主力窗 (`474`) | STRICT A2 端点 (`64`) | LEGACY A2 端点 (`64`) | `< 60%` HOLD |
|---|---:|---:|---:|---:|---|
| `ATR60` | `100.00%` | `100.00%` | `100.00%` | `100.00%` | 否 |
| `ATR240` | `100.00%` | `100.00%` | `100.00%` | `100.00%` | 否 |
| `MA300` | `100.00%` | `100.00%` | `100.00%` | `100.00%` | 否 |
| `MA600` | `46.62%` | `49.58%` | `51.56%` | `56.25%` | **是（标 HOLD）** |

- **新 `ATR60` 首达、`OBS-01b`、`OBS-02`、哨兵与防篡改**：STRICT/LEGACY `WORLD_CLOSE` 均为 `{'CLEAN_ADVANCE': 40, 'EARLY_BREAKDOWN': 24}`、`R2_NEXT_NET` 均为 `{'CLEAN_ADVANCE': 37, 'EARLY_BREAKDOWN': 27}`；64/64 事件精确整数 tick `ATR60` 复核（最近墙事件 `atr60=4021/60`、裕度 `0.000249`、窄带命中 `0`）；`G-E01-ADV-3/4` 与 `OBS-02` 全部通过；哨兵探针 **`9/9`** 全部拦截（新增 S08 Pass 1 四列门与 S09 `sys.modules` 陷阱）；防篡改反测 **`7/7`** 全检出（含防抹除 `INC-E01-S2-01` 与防夸大 `FILL_BRIDGE_G0`）。

## 5. 资源消耗与 Step 3 全量吞吐外推

- **Rev.2 实测消耗**：累计墙钟 `0.84 s`（`0.0140 min` / 192 min 上限）、CPU `0.000179` 核时（/ 12.8 核时上限）、峰值内存 `225.47 MiB`（/ 8 GiB 上限）、GPU `0.0`。
- **Step 3 外推**：单段耗时 `0.2054 s`，D10 共 `331` 段单核共享 1m 缓存约 `1.77 min`，最坏非共享 5 周期约 `5.73 min`（`0.0955` 核时）。

## 6. 当前停机声明

本轮已完成 `E01 Step 2 Rev.2` 全部 4 项修复、纯标准库干净重放与脱敏封包，**立即停机等待 Gemini 独立复验与 ZPJ 签收**，严禁自行进入 Step 3。
