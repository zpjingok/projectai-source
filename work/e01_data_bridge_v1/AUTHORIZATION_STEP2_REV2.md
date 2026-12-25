# E01 Step 2 Rev.2 授权与边界记录（`AUTHORIZATION_STEP2_REV2.md`）

- **签发人**：ZPJ（采纳云端 Gemini 与本机独立复验双端合流裁决 `CONFIRM_STEP2_V1_INVALID_AND_APPROVE_STEP2_REV2_MINIMAL_REMEDIATION`）
- **签发日期**：2026-12-16
- **前置锁定状态**：
  - `E00`：`INTERFACE_PASS / CALIBRATION_NOT_RUN / ACCEPTED(E00_S_ENGINEERING_ONLY)`（`fa375034`）
  - `E01 Step 1`：`ACCEPT_E01_STEP1_PLAN`（`f7c0b545`，`E01_STEP1_REVIEW.zip` SHA-256 `5c1b7bb9...`）
  - `E01 Step 2 v1`：永久锁定 `INVALID_STEP2_CORE_V1_SETUPCLASS_2026_LEAK`（`8b52c06a`，`E01_STEP2_REVIEW.zip` SHA-256 `53e04bf3...`），历史事故编号 **`INC-E01-S2-01`**（定性为 `CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`）
- **本单勾选范围**：`[x] Step 1（已签收保留只读）` / `[x] Step 2 Rev.2（最小同范围修复）` / `[ ] Step 3（未授权）`
- **唯一可写目录**：`work/e01_data_bridge_v1/`（所有新增产物均使用 `*_rev2*` 命名；Step 1 与 Step 2 v1 所有已封存文件与 `d_only_cache/` 3 份文件纳入 `PROTECTED_BEFORE_STEP2_REV2.json` 只读锁定）
- **精确执行范围与 4 项硬修复**：
  1. **零重触混合 `local_cache`**：直接按 SHA-256 校验复用本地 `d_only_cache/` 3 份洁净文件（`ff83d2e7...` / `2f2c207b...` / `602843b5...`），本轮 `0` 次打开 `runs/wo_inc01_20261215/local_cache/`，仅运行 `CZCE.OI` `60m` `CZCE.OI105|2020-12-16|2021-04-15` 单段。
  2. **升级递归 AST 扫描 + 斩断隐式 `data_adapter` 导入链**：遍历类级 `setUpClass/setUp/tearDownClass` 与 `self.ds_*/self.prep_*` 污染传播，将 `test_core_v1.py` 全部 `17/17` 锁定为 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA`；Rev.2 全链零导入 `e08_backtest* / quant_lib* / data_adapter / test_core_v1`，进程退出前硬断言不在 `sys.modules` 中。
  3. **纯标准库零外部 I/O 合成桥接契约测试**：在内存纯标准库实现并验证 `0t/1t/2t` 逐腿成本与 `0t` 预设陷阱隔离、混周期物理 `close_ts` 排序、跳空越损按开盘成交、同棒保本与回撤离场、多空镜像对称；维持 `FILL_BRIDGE_G0 = BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`。
  4. **收紧 Pass 1 4 列契约 + 披露 3 项数据/衔接事实 + 永久继承 `INC-E01-S2-01`**：收紧 Pass 1 为 `("event_uid", "symbol", "signal_close_ts", "outcome_end_ts")` 4 列；对复用 `d_only_cache` 只读统计并披露 `outcomes (28,963)` vs `meta_D_only (18,056)` 周期覆盖差及 `W (18056x194)` `NaN` 清单；登记 `d1`（含 `CZCE.FG/MA` 与 `B0.npy`）与 `OBS-03`（`calibration_n3_v3.py:424` 转入 E02）；核准补充 `INC-E01-S2-01` 底层路由至 `market-data/tq-pro-archive/session_bars/futures_index/DCE_p/`（`>= 2025-07-01..2026-11-09`）。
- **最高允许结论**：`E01_PILOT_PASS / CALIBRATION_NOT_RUN / FILL_BRIDGE_G0=BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED / HISTORICAL_INCIDENT_RECORDED=INC-E01-S2-01 / PENDING_INDEPENDENT_REVIEW`。推送 `ag/e01-step2-rev2-pilot-review` 后立即停机。
