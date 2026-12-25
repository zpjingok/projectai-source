# `02a / EV02` 边界、历史脚注与沉没成本透明记账（`INCIDENT.md`）

- **本轮违规与越界事件计数**：**`0`**（`ZERO_BOUNDARY_INCIDENTS`）。
- **前置草案沉没成本透明入账（`@ 9d260d72`）**：
  - 历史本地前置草案目录 `work/evo_ev02_02a_core_v2_v1/` 与 `work/evo_ev03_02b_fill_bridge_v1/`（`@ 9d260d7298781255184d320e781ac062ed0e3711`）已永久只读归档为 `SUPERSEDED_PRE_ORDER_DRAFT`。
  - 本正式工单 `02a / EV02` 对该两目录执行 **`0` 内容读取、`0` 复制、`0` 导入、`0` 修改**（`PROTECTED_BEFORE.json == PROTECTED_AFTER.json`，`content_read = false`），并将其 `87.85 min / <= 0.5202 core-h` 沉没成本如实计入 `BUDGET.json`（含沉没成本合计 `122.3833 / 240.00 min`、`1.6713 / 16.0000 core-h`，为云端 Gemini 保留 `>= 60.00 min / >= 4.0000 core-h` 且正式 `02a` Builder 仅用 `34.5333 min`）。
- **`DCE.p` 历史事故脚注永久保留（`INC-E01-S2-01`）**：
  - 永久保留 `INC-E01-S2-01`（`CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`；原 `e08_backtest/core_v1/tests/test_core_v1.py::TestCoreV1Spec17.setUpClass` L53–64 泄露 `2026` 夹具）。
  - 本单 `test_core_v1.py` 执行次数 **`= 0`**（永久保持 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`），`ev02_new_post_2023_exposure = 0`。
- **只读与审计核验**：
  - 仓内全部 `56/56` 份受保护文件（含 `e08_backtest/core_v1/FROZEN.sha256` `11/11` 与 `319` 行 `runs/evolution_ledger.jsonl`）及 `3` 个元数据保护目录字节 `0` 改动；宿主 `6` 份并行未暂存文档原样未动。
  - 父进程与子进程 `sys.addaudithook` 实录 `locked_domain_open_count = 0`、`repo_other_allowed = 0`、`unauthorized_production_opens = 0`、`network_allowed_count = 0`。
