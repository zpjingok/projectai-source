# `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0` 事故与边界留痕表（`INCIDENT.md`）

## 1. 本单 `02b / EV03` 新增边界事故统计

- **本单新增越界/污染/泄漏事故数**：`0`
  - 越界行物化（`>= 1704067200`）：`0`（最大原始行情时间戳 `1703861940`，最大归并棒收盘时间戳 `1703862000`，即上海 `2023-12-29 23:00:00+08:00`）
  - 禁用结局列投影（`ADV-CP1-GEM-01` & `ADV-02A-RT-02`，含裸列名 `label/target/outcome`）：`0`（`661` 次原始 Parquet 下推读取，共物化 `18,221,023` 行）
  - `T5` / 非 `D10` / `MT4` / `H20` / `strategy-research-v2/` / `live_monitor/` / `research-ui/data_adapter.py` / `runs/wo_inc01_*` 访问数：`0`
  - 父+子进程 `sys.addaudithook` 显式白名单轨迹（`evidence/file_access_trace.jsonl`，共 `702` 条事件：子工作器 `666` + 父编排 `33` + 哨兵拦截 `3`）：生产非法打开 `= 0`、`repo_other_allowed` 计数 `= 0`（全面吸收 `ADV-02A-RT-01`）
  - AST 静态+动态导入审计（`12/12` `.py` 文件，吸收 `ADV-02A-RT-05` 拦截 `__import__/importlib.import_module/eval/exec`）：违规 `= 0`；父+子进程末期 `sys.modules` 禁用模块 `= 0`
  - 只读保护区变更数（`PROTECTED_BEFORE.json` vs `PROTECTED_AFTER.json` 全量 `67` 文件，含 `e08_backtest/core_v1/FROZEN.sha256` `11/11`、`work/evo_ev02_02a_core_v2_v1/`、`work/e01_data_bridge_v1/`、`319` 行 `runs/evolution_ledger.jsonl` 与 `6` 份并行未暂存文档）：`0`
  - 审包内 `.parquet/.npz/.npy/.pt/.pkl/.csv/.pyc`、软链接或宿主个人路径数：`0`（全量行级 `d_only_local/fills_diff.parquet` 走 `.gitignore` 与打包白名单双重物理排除）
  - 越权策略评估、启动 `U20` 或执行 `git commit / git push`：`0`

## 2. 永久保留的历史事故脚注与旧套件受阻状态（绝不涂改或删除）

1. **`INC-E01-S2-01`（历史继承脚注，源自 `E01 Step 2`）**
   - **品种**：`DCE.p`
   - **原始事件**：历史 `E01` 阶段曾运行旧 `e08_backtest/core_v1/tests/test_core_v1.py`，其 `TestCoreV1Spec17.setUpClass`（L53–L64）硬编码 `2026-11-09T15:00:00+08:00` 与 `KQ.i@DCE.p` 导致子进程读取了 `2025/2026` 指数条。
   - **审定定性**：`CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`
   - **本单 `02b / EV03` 新增 `>= 2024` 暴露**：`0`（全部 `DCE.p` 真实主力合约 `1m/5m` 读取均经 PyArrow `< 1704067200` 下推，物化 `>= 2024` 行 `= 0`）。
   - **硬门防篡改**：`src/verify_02b.py` 的 `TAMP_07_ERASE_DCE_P_INC_E01_S2_01` 永久验证 `FILL_BRIDGE_G0.json`、`checks.json` 与 `EXPOSURE.json` 保留此脚注且新增暴露为 `0`。

2. **旧 `core_v1` 17 项测试套件永久状态**
   - **永久标识**：`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`
   - **处理方式**：`e08_backtest/core_v1/` 全部 `11` 个冻结文件字节零改动；本单永久禁止执行或导入 `test_core_v1.py`；`src/verify_02b.py` 的 `TAMP_08_ERASE_LEGACY_BLOCKED_STATUS` 永久锁死此状态不可涂改。

3. **已知无 `5m` 子线历史缺口段与 `3RD` 暂估费率风险提示**
   - `CZCE.OI701|2016-07-13|2016-11-25`（`1/331` 段）属 `E01` 已登记无 `5m` 子线缺口段，命中母棒同棒双触（`5` 笔）一律按保守先损主口径结算并单列乐观上界，绝不伪造子线。
   - `CZCE.SA / DCE.jm / DCE.lh / DCE.p` 4 品种手续费源自 `cost_table.json` 第三方暂估（`3RD`），已列入 `blocked_uncertified_actions`（`ACT_BLOCKED_04_PROVISIONAL_3RD_FEE_FINAL_LIVE_SIGNOFF`），须实盘结算单验真后方可进实盘终审。

## 3. 本单施工内省工程自检失败（非越界事故，已诚实记入 `ATTEMPT_LEDGER.jsonl`）

- **`seq=2`（`FAIL_SELF_CHECK_LEDGER_SIZE_CAP`）**：脱敏流水初版冗长字典格式超 `1.5 MB` 自设上限（`8.70 MB`）、哨兵临时目录清理顺序在父审计恢复后产生 `5` 条相对路径误报、`E01` `fp_strict_r2_2t` 存在 `1` 笔 `OBS-01b` `1-ULP` 差异。已通过紧凑 Schema-Header JSONL（`1.08 MiB`）、显式 `cleanup()` 顺序修复与精确归因解决。
- **`seq=3`（`FAIL_REPORT_PROVENANCE_DERIVED_LEN`）**：报告数字溯源校验拦截派生列数 `57` 未显式入 JSON 字段，补齐 `column_count` 与 `exit_bar_5m_slice_count` 后 `seq=4` 与 `seq=5` 全量通过。两起失败均未造成任何数据越界、只读区改动或信息隐瞒。
