# `02a / EV02` 变更与施工记录（`CHANGELOG.md`）

- `2026-12-18T02:53:25Z`（`seq=0`）：完成正式施工前预登记（`AUTHORIZATION.md`, `PROTOCOL.json`, `INPUT_MANIFEST.json`, `PROTECTED_BEFORE.json`, `NOT_APPLICABLE.md`, `ATTEMPT_LEDGER.jsonl`），此时市场数据读取行数 `= 0`。
- 独立构建 `src/core_v2/`（`core_v2.0.0`，纯 Python 3.9.6 标准库兼容，零外部旧包导入），落实四重硬锁（显式白名单+双锁列守卫、`< 1704067200` 预物化硬截断、父子进程 `sys.addaudithook` 严格白名单审计、AST+运行时零网络锁）及 `ADV-01C-RT-01`、`ADV-02A-RT-01/02/03/05`、`ADV-EV30-01`（彻底移除 `CUT_2026_07`）。
- 完成 `1%` 小样计时外推（`seq=1`），并在全量 `< 2024` `D10` 夹具（`5` 品种 × `6` 周期指数 + `2` 真实合约 `15m` 段 = `32` 份受审子进程 Parquet 读取）上完成双次确定性全量运行（`seq_final_1` 与 `seq_final_2` 全部确定性 JSON 与审计轨迹 SHA-256 `100%` 字节一致）。
- 完成 `17/17` 合同断言等价迁移与深度修复（`test_02` `'585m' -> '240m'` 与迟发父棒回退、`test_10` 合成+多年度 `< 2024` 分支隔离与宽松变异反例、`test_14` 严格收紧 `n_seeds=32` 零均值与正漂移变异反例、`test_15` 按品种独立释放 `held_symbols`、`test_16/17` 独立清洁室 `src/spec_reference.py` 逐笔逐棒等价），`19/19` 合成越界哨兵全过。
- `2026-12-18T03:27:57Z`：生成 `REPORT.md` 与 `core_compatibility.md`，完成 `16/16` 防篡改变异测试并封包轻量 `EV02_REVIEW.zip`。
