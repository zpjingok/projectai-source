# `01c / EV01 扩量` 边界、历史脚注与违规事件记录（`INCIDENT.md`）

- **本轮违规与越界事件计数**：**`0`**（`ZERO_BOUNDARY_INCIDENTS`）。
- **`DCE.p` 历史事故脚注显式继承（`D1.2` §2.1 & `D-88` §III）**：
  - 永久保留 `E01` 已归档历史记录 **`INC-E01-S2-01`**（定性：`CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`；原 `E01 Step 2 v1` 锁定裁决：`INVALID_STEP2_CORE_V1_SETUPCLASS_2026_LEAK`；历史成因：`e08_backtest/core_v1/tests/test_core_v1.py::TestCoreV1Spec17.setUpClass` L53–64 经 `research-ui/data_adapter.py:945,1014` 默认窗口读取 `DCE_p` 指数 `2025-07..2026-11`）。
  - 本单 `01c` **零导入** `e08_backtest`、`quant_lib`、`data_adapter`、`test_core_v1`，仅经 PyArrow 下推谓词（`< 1704067200`）读取预锁定 `< 2024` 数据，`ev01_01c_new_post_2023_exposure = 0`。
- **物理隔离与工作区透明核查**：
  1. 全程仅在独占目录 `work/evo_ev01_01c_d10_v1/` 内新建与写入文件；仓内全部 `36/36` 份受保护只读文件（含 `01b` 已封存制品与 `319` 行 `runs/evolution_ledger.jsonl`）在施工前后字节 `100%` 一致（`PROTECTED_BEFORE.json["files"] == PROTECTED_AFTER.json["files"]`）。
  2. 宿主工作区预存的 `6` 份并行会话未暂存治理文档草稿及未跟踪本地审查文件保持原样未动；`PROTECTED_BEFORE/AFTER.json` 与 `INPUT_MANIFEST.json` 同时记录 `git_head_sha256` 与 `working_tree_sha256`，且未执行任何 `git add / commit / push`。
  3. 全程 `0` 次对仓库根目录或 `market-data/` 执行 `ls / du / find / glob`；全部 `362` 条只读访问记录均严格落在 `D10` 白名单与 `< 1704067200` 右开上界内（`post_2023_rows_materialized == 0`，`non_d10_rows_materialized == 0`，`0` 未来价格与 `Y` 标签读取）。
