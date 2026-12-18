# `LC5-EVO-D1.2 / CP-2 / 02a / EV02` 事故与边界留痕表（`INCIDENT.md`）

## 1. 本单 `02a / EV02` 新增边界事故统计

- **本单新增越界/污染/泄漏事故数**：`0`
  - 越界行物化（`>= 1704067200`）：`0`（最大读取时间戳 `1703862000`，即上海 `2023-12-29 23:00:00+08:00`）
  - 禁用结局列投影（`ADV-CP1-GEM-01`）：`0`
  - `T5` / 非 `D10` / `MT4` / `H20` / `strategy-research-v2/` / `live_monitor/` / `research-ui/data_adapter.py` 访问数：`0`
  - 生产进程非法开文件与禁区实际打开数（父+子进程 `sys.addaudithook` 实测 `85` 条事件）：`0` / `0`
  - 只读保护区变更数（`PROTECTED_BEFORE.json` vs `PROTECTED_AFTER.json` 全量 `51` 文件，含 `e08_backtest/core_v1/FROZEN.sha256` 全部 `11` 文件与 `319` 行 `runs/evolution_ledger.jsonl` 及 `6` 份并行未暂存文档）：`0`
  - 旧 `e08_backtest/core_v1/tests/test_core_v1.py` 执行/导入次数：`0`（仅静态文本与 AST 只读审计）
  - 审包内宿主个人路径、软链接或 `.parquet/.npz/.npy/.pkl` 文件数：`0`
  - `git commit` / `git push` 或擅自启动 `02b / EV03`：`0`

## 2. 永久保留的历史事故脚注与旧套件受阻状态（绝不涂改或删除）

1. **`INC-E01-S2-01`（历史继承脚注，源自 `E01 Step 2`）**
   - **品种**：`DCE.p`
   - **原始事件**：历史 `E01` 阶段曾运行旧 `e08_backtest/core_v1/tests/test_core_v1.py`，其 `TestCoreV1Spec17.setUpClass`（L54–L64）硬编码 `2026-11-09T15:00:00+08:00` 与 `KQ.i@DCE.p` 导致子进程读取了 `2025/2026` 指数条。
   - **审定定性**：`CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`（证据源：`work/e01_data_bridge_v1/evidence/core_v1_setupclass_incident_audit_step2.json`）。
   - **本单 `02a / EV02` 新增 `>= 2024` 暴露**：`0`（所有 `DCE.p` 读取均经 `core_v2.guard` PyArrow `< 1704067200` 谓词下推，物化 `>= 2024` 行 `= 0`）。
   - **硬门防篡改**：`src/verify_02a.py` 的 `TAMP_03_ERASE_DCE_P_INC_E01_S2_01` 永久验证 `checks.json`、`assertions_17.json`、`EXPOSURE.json` 均保留此脚注。

2. **旧 `core_v1` 17 项测试套件永久状态**
   - **永久标识**：`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`
   - **处理方式**：`e08_backtest/core_v1/` 全部 `11` 个冻结文件字节零改动；本单永久禁止执行或导入 `test_core_v1.py`，在独立新包 `work/evo_ev02_02a_core_v2_v1/src/core_v2/` 下完成全部 `17/17` 合同修复与复验；`verify_02a.py` 的 `TAMP_02_ERASE_LEGACY_BLOCKED_STATUS` 永久锁死此状态不可涂改。

## 3. 本单施工内省工程故障（非越界事故，已诚实记入 `ATTEMPT_LEDGER.jsonl`）

- **`seq=2`（`FAIL`）**：首次全量运行因 `test_07` 未覆盖 `+4R` 移损抬升同棒回撤及 PyArrow C++ `::open()` 绕过 CPython `sys.addaudithook` 导致失败，并存在 `test_04` 局部 `c0 = 20000.0` 遮蔽外层 CPU 计时变量 `c0` 的工程缺陷。全部根因已在 `seq=3..seq=6` 修复并完成双次字节级确定性复验，无任何边界或数据违例。
