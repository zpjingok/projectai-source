# ProjectAI · E01 Step 1 零载荷元数据盘点与加载前隔离方案报告

- **工单 / 授权阶段**: `E01` · 仅 **`Step 1`**（`Step 2 / Step 3` 未授权、未执行）
- **设计基线 / 父签收**: `LC5-RC2` · 基线提交 `3d64a8eccf6dbdfad169c245aec92fabe2cb5b93` · E00 验收提交 `fa3750341a8508a51f09ceaf10db0d74fcc85825`
- **阶段最高允许结论**: `E01_STEP1_READY` / `CALIBRATION_NOT_RUN` / `FILL_BRIDGE_G0=NOT_RUN_STATIC_AUDIT_ONLY` / `PENDING_INDEPENDENT_REVIEW`
- **零载荷红线核实**: 读入 OHLC 行 `0`、2024+ 行 `0`、`.npz` 载荷 `0 B`、`I_*/M_*` 打开 `0` 次 / `0 B`、迁移 5 品种 `0` 次、全局账本写入 `0` 行。

## 1. `local_cache` Parquet 页脚与 `.npz` 头部盘点（零载荷读取）

| Parquet 文件 | 页脚行数 | 行组数 | 含显式 `row_idx` | 混合 2023/2024 行组 | 信号时间列 | 结局成熟/离场时间列 |
|---|---:|---:|---|---|---|---|
| `Cohort_W2_A1_SB1_ShortTF_meta.parquet` | 81992 | 1 | `False` | `True` (`pre24=0, mix=1, post23=0`) | `signal_open_ts, signal_close_ts` | `outcome_end_ts, e1_exit_ts` |
| `Cohort_W2_A2_SB1_MainTF_meta.parquet` | 20791 | 1 | `False` | `True` (`pre24=0, mix=1, post23=0`) | `signal_open_ts, signal_close_ts` | `outcome_end_ts, e1_exit_ts` |
| `Cohort_W2_B2_Evo2A_MainTF_meta.parquet` | 509 | 1 | `False` | `True` (`pre24=0, mix=1, post23=0`) | `signal_open_ts, signal_close_ts` | `outcome_end_ts, e1_exit_ts` |
| `d1_meta.parquet` | 10490 | 1 | `False` | `True` (`pre24=0, mix=1, post23=0`) | `signal_open_ts, signal_close_ts` | `outcome_end_ts` |
| `w2b_v2_strict_outcomes.parquet` | 122252 | 1 | `False` | `True` (`pre24=0, mix=1, post23=0`) | `signal_close_ts` | `e1_exit_ts, h_end_ts_H8, h_end_ts_H16, h_end_ts_H32, h_end_ts_H48` |

| `.npz` 文件 | 文件大小 (MiB) | 允许键 (`R/S/W/T/K_phys`) | 禁用键 (`I_*/M_*`，0 字节未打开) | 允许键均 `ZIP_STORED` 可字节寻址 | 实读载荷字节 |
|---|---:|---|---|---|---:|
| `Cohort_W2_A1_SB1_ShortTF_features_cache.npz` | 438.20 | `K_phys, R, S, T, W` | `I_17, I_43, I_89, M_17, M_43, M_89` | `False` | `0` |
| `Cohort_W2_A2_SB1_MainTF_features_cache.npz` | 111.20 | `K_phys, R, S, T, W` | `I_17, I_43, I_89, M_17, M_43, M_89` | `False` | `0` |
| `Cohort_W2_B2_Evo2A_MainTF_features_cache.npz` | 2.73 | `K_phys, R, S, T, W` | `I_17, I_43, I_89, M_17, M_43, M_89` | `False` | `0` |
| `d1_features_cache.npz` | 60.15 | `K_phys, R, S, T, W` | `I_17, I_43, I_89, M_17, M_43, M_89` | `True` | `0` |

- **关键发现（决定停在 Step 1 等受控拆分批准）**：共 `4` 份 `*_meta.parquet` 同时存在**无显式位置列 `row_idx`** 且**单行组/混合行组混含 2023 与 2024 行**；虽全部 `.npz` 允许键均为 `ZIP_STORED`（未压缩、支持按精确行偏移字节寻址），但定位每个 `<= 2023` 行在 `.npz` 中的位置索引须经一次性审计的受控预裁隔离脚本产出纯 D 域只读视图（详见 `PRELOAD_ISOLATION_PLAN.md`）。

## 2. D 域 10 品种 `tq-pro-archive` 盘点与物理时间编码表

| 品种 | 2016–2023 主力段数 | 2023 末主力合约 | `session_bars` 周期 | 合约目录数 | 代表合约周期 |
|---|---:|---|---|---:|---|
| `CZCE.OI` | 25 | `CZCE.OI405` (2023-12-29) | `10m, 120m, 240m, 30m, 60m` | 35 | `15m, 1d, 1m, 240m, 30m, 5m, 60m` |
| `CZCE.SA` | 13 | `CZCE.SA405` (2023-12-29) | `10m, 120m, 240m, 30m, 60m` | 21 | `15m, 1d, 1m, 240m, 30m, 5m, 60m` |
| `DCE.jm` | 25 | `DCE.jm2405` (2023-12-29) | `10m, 120m, 240m, 30m, 60m` | 33 | `15m, 1d, 1m, 240m, 30m, 5m, 60m` |
| `DCE.lh` | 13 | `DCE.lh2403` (2023-12-29) | `10m, 120m, 240m, 30m, 60m` | 29 | `15m, 1d, 1m, 240m, 30m, 5m, 60m` |
| `DCE.p` | 25 | `DCE.p2405` (2023-12-29) | `10m, 120m, 240m, 30m, 60m` | 34 | `15m, 1d, 1m, 240m, 30m, 5m, 60m` |
| `INE.sc` | 63 | `INE.sc2402` (2023-12-29) | `10m, 120m, 240m, 30m, 60m` | 98 | `15m, 1d, 1m, 240m, 30m, 5m, 60m` |
| `SHFE.ni` | 62 | `SHFE.ni2402` (2023-12-29) | `10m, 120m, 240m, 30m, 60m` | 92 | `15m, 1d, 1m, 240m, 30m, 5m, 60m` |
| `SHFE.ru` | 25 | `SHFE.ru2405` (2023-12-29) | `10m, 120m, 240m, 30m, 60m` | 34 | `15m, 1d, 1m, 240m, 30m, 5m, 60m` |
| `SHFE.sn` | 57 | `SHFE.sn2402` (2023-12-29) | `10m, 120m, 240m, 30m, 60m` | 92 | `15m, 1d, 1m, 240m, 30m, 5m, 60m` |
| `SHFE.sp` | 23 | `SHFE.sp2405` (2023-12-29) | `10m, 120m, 240m, 30m, 60m` | 36 | `15m, 1d, 1m, 240m, 30m, 5m, 60m` |

- **时间戳编码与 `2023-12-29` 夜盘防误切登记**：
  - `local_cache/*.parquet`：`PROJECT_SHANGHAI_WALL_SEC`（`int64` 秒），须同时满足 `signal_close_ts < 1704067200` 且 `outcome_end_ts / h_end_ts_H32 / e1_exit_ts < 1704067200`（剔除 2023 年底入场但结局跨入 2024 的未成熟尾部行）。
  - `tq-pro-archive/session_bars/`：`UTC_SECONDS_INT64`（`open_ts / close_ts`），PyArrow 下推 `close_ts < 1704038400`（加 28,800 秒得上海墙钟 `< 1704067200`）。
  - `tq-pro-archive/raw_tq/`：`TRUE_UTC_NANOSECONDS_INT64`（`datetime` 为开盘时刻），PyArrow 下推 `datetime < 1704038400000000000` 并对 `1d/240m` 跨年夜盘棒（`2023-12-29 21:00` 开盘属交易日 `2024-01-02`、收盘 `2024-01-02 15:00`）按闭合时间 `< 1704067200` 二次断言排除。

## 3. `e08_backtest/core_v1` 静态域依赖审计（零执行）

- 静态扫描 `test_core_v1.py` 共 `17` 个测试函数：纯合成安全 `12` 个，触及真实行情/锁域/实盘模块 `5` 个（均已登记阻断，Step 1 零执行）。
- 已静态确认 5 项源码隐患（`HAZ_01` `parity_replicator` 含 2024 全表加载、`HAZ_02` `isolated_data` 2025 上界与 `read_row_group(0)` 预读、`HAZ_03` `data_guard.py:257-264` 零滑点误返 1t 主档、`HAZ_04` `.npz` 混合 2024 与 `I/M`、`HAZ_05` `2023-12-29` 夜盘跨交易日边界）。

## 4. 五条硬约束合成自测与 6 项篡改反测

- **合成哨兵与硬约束自测**：`all_passed = True`（6 项哨兵拒绝探针全拦截、合成 `.npz` 零 `I/M` 打开与零载荷读取、双预热 `eval_window_mask` 污染拦截、`OBS-01` 非二进尺度 `k=0.3/13.7/0.07` 有理数零翻转、`OBS-02` 容忍 `1e-12` ULP 且拦截 `5e-10` 漂移与离散篡改、`0t` 成本陷阱检出）。
- **篡改反测**：`6/6` 项全部返回非零退出码（`2`）。

## 5. 资源消耗与 M 档余量

- 累计墙钟 `1.17 s`（`0.0195 min` / 施工上限 `192 min`）、CPU `0.000193 core-h`（上限 `12.8 core-h`）、峰值内存 `74.19 MiB`（上限 `8,192 MiB`）、GPU `0.0 h`。
- 复验预留余量：`239.98 min` 墙钟、`15.9998 core-h`。

