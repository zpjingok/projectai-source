# `01b / EV01 小样` 边界与违规事件记录（`INCIDENT.md`）

- **本轮违规与越界事件计数**：**`0`**（`ZERO_BOUNDARY_INCIDENTS`）。
- **物理核查与工作区透明披露**：
  1. 全程仅在 `work/evo_ev01_01b_pilot_v1/` 内新建与写入文件；`27/27` 份受保护只读文件与 `319` 行 `runs/evolution_ledger.jsonl` 在施工前后字节 `100%` 一致（`PROTECTED_BEFORE.json == PROTECTED_AFTER.json`）。
  2. 工作区预存未暂存并行文档改动说明：开工前宿主工作区已有另一并行文档会话留下的 `6` 份未提交治理文本草稿改动（未影响 `HEAD @ ac93aefb` 已提交版本）；本单严守「不碰他人工作、不混提非本沙盒文件」，在 `PROTECTED_BEFORE/AFTER.json` 与 `INPUT_MANIFEST.json` 中同时锁定 `git_head_sha256`（对应远端 `ac93aefb` 原字节 `08a867b3... / 860854c4... / 0c0c795b...`）与 `working_tree_sha256`，提交时仅 `git add work/evo_ev01_01b_pilot_v1`，确保远端分支 `ac93aefb..HEAD` 差异 `100%` 位于 `work/evo_ev01_01b_pilot_v1/`。
  3. 全程 `0` 次对仓库根目录或 `market-data/` 执行 `du`、`ls`、`find`、`glob` 或目录遍历；仅按 `INPUT_MANIFEST.json` 预锁定的 `27` 个 `CZCE.OI` Parquet 路径与 `CZCE_OI.json` 日历清单通过 PyArrow 页脚与下推谓词（`< 1704067200`）只读访问，`post_2023_rows_materialized == 0`、`non_czce_oi_rows_materialized == 0`、`0` 未来价格与 `Y` 标签读取。
