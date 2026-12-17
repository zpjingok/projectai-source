# `01b / EV01 小样` 施工变更日志（`CHANGELOG.md`）

1. **`2026-12-17T17:25Z`（开工前零接触拦截 `PRE_RUN_HOLD`）**：核对原单发现第 2 条误写“取 `E01` 冻结 `D10` 首品种 `RB`”（实际 `DOMESTIC_ALLOWED_10[0] = "CZCE.OI"`，`RB` 不在 `D10`）；在创建目录与读取任何数据前立即停机回报。
2. **`2026-12-17T17:31:34Z`（ZPJ 书面确认更正）**：ZPJ 确认将单品种由笔误 `RB` 更正为 `CZCE.OI`，基线锚定 `ac93aefb6fe14dd1941b3144b2221b010fc1f209`。
3. **`2026-12-17T17:37:19Z`（`seq=0` 预落盘锁定）**：早于任何行情读取与 1% 计时，先落盘 `PROTECTED_BEFORE.json`、`AUTHORIZATION.md`、`PROTOCOL.json`、`INPUT_MANIFEST.json`、`NOT_APPLICABLE.md`。
4. **`2026-12-17T17:45:50Z`（`seq=1` 独立 1% 试点计时）**：对首段 `CZCE.OI605`（`1/25 = 4.0%`）实测 `0.1485 s` 墙钟 / `0.0833 s` CPU，外推含双次重放 `< 0.16 min << 48.00 min` 上限。
5. **`2026-12-17T17:46:15Z`（`seq=2` 首次全量扫描字典键名修正，零逻辑/零阈值改动）**：全量 25 段扫描、守恒与 `E01` 对拍一次跑通，读取 `E01` `cache_coverage_and_nan_inventory_step3.json` 时键名误写 `hold_slots`（实为 `hold_slots_summary`），单行修正后重跑 `seq=3/4` 双次一致。
6. **`2026-12-17T17:48Z`（`seq=5/6` 固定 `32` 棒块按首棒锚点严格可加分区加固）**：在看任何未来结果 `Y` 之外（全程 `0` 读 `Y`），按 `D1.2` §3.5「按整波起点归属，跨界整簇处理」将 `parent_block_32` 按每块首根合格棒归属至唯一年份与唯一折，消除跨折块 ID 重叠（`cross_fold_shared_block_ids_after_anchor_assignment == 0`，逐年/逐折块数之和严格等于 `385`），并双次重放确认 `9/9` 份证据文件与本地 `clock_edges.parquet` 逐字节 SHA-256 `100%` 一致。
