# `LC5-EVO-D1.2 / CP-2 / 02a / EV02` 施工封包摘要（`EV02_SUMMARY.md`）

```text
对象 = LC5-EVO-D1.2 / CP-2 / 02a / EV02 公共核心隔离与资格修复（core_v2.0.0 · G0）
独占施工目录 = work/evo_ev02_core_v2_isolation_v1/
基线合同锚点 = ac93aefb6fe14dd1941b3144b2221b010fc1f209 (CP-1 Cloud Gemini 签收 @ df29943beeeaf802469b59fcaa1273bd23842a56)
最高自报结论 = EV02_CORE_V2_ISOLATION_17_OF_17_PASS_PENDING_REVIEW / LEGACY_CORE_V1_BLOCKED / LIVE_MONITOR_OUT_OF_SCOPE / NEXT_NONE
```

## 1. 核心核验结论（100% 来自 `evidence/*.json`）

- **17/17 合同断言全过（`core_v2.0.0`）**：`assertions_passed = 17/17`（`all_17_passed = True`）；合成越界哨兵 `19/19` 全过；防篡改变异测试 `16/16` 全部拦截。
- **深度修复与无弱化验收**：
  - `test_02`：静态复原 `core_v1` 等交易分钟 `240m` 墙钟 p10 误判 `'585m'`（`35100 s`）根因（零导入 `core_v1`），`core_v2` 正确推断 `'240m'`（含去元数据回退）并落实 `ADV-01C-RT-01` 迟发父棒拦截回退与 `ADV-02A-RT-03` 显式 `bar_minutes / close_ts`。
  - `test_10`：`Min3_5MA` 与 `L0_Base` 在合成及多年度 `< 2024` `D10`（`CZCE.OI`、`DCE.p`）均非空互斥（`0` 重叠），且宽松阈值反例变异必败。
  - `test_14`：严禁放宽容差，严格收紧至 `n_seeds = 32`、`|mean_nostop_r| <= 1e-12`、`|mean_x2_r| <= 0.05`、`|z_x2| <= 2.5`，合成鞅与 `< 2024` `CZCE.OI`、`DCE.p` 均达标，且正漂移反例变异必败。
  - `test_15`：彻底移除 `CUT_2026_07`，落实 `ADV-EV30-01` 按品种独立释放 `held_symbols`。
  - `test_16` & `test_17`：独立清洁室 `src/spec_reference.py`（零导入 `e08_backtest / live_monitor`）在 `< 2024` `D10` 完成 `100%` 逐笔与逐棒等价；`live_monitor` 切换如实标记为 `OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH`。
- **四重硬锁与父子进程审计（`evidence/file_access_trace.jsonl`）**：
  - 仅经受审子进程读取 `32` 份白名单 `< 1704067200` `D10` Parquet（`30` 指数 + `2` 真实合约 `15m` 段，共 `868108` 棒，最大 `close_ts = 1703862000 < 1704067200`，`post_2023_rows_materialized = 0`，`volume_or_oi_projected = 0`）。
  - 父进程事件 `189` 条 + 子进程独立 OS PID 事件 `15744` 条（含 `32/32` 次白名单 Parquet 打开实录），`locked_domain_open_count = 0`、`repo_other_allowed = 0`、`unauthorized_production_opens = 0`、`network_allowed_count = 0`、`host_path_leaks = 0`。
- **旧套件、受保护边界与双次确定性**：
  - `e08_backtest/core_v1/tests/test_core_v1.py` 永久标记 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`（`executed = false`），永久保留 `INC-E01-S2-01` 历史脚注（本单新暴露 `= 0`）。
  - `56/56` 份受保护文件（含 `FROZEN.sha256` `11/11` 与 `319` 行 `runs/evolution_ledger.jsonl`）及前置草案目录（`work/evo_ev02_02a_core_v2_v1/`、`work/evo_ev03_02b_fill_bridge_v1/`，零内容读取）字节 `0` 改动。
  - `seq_final_1` 与 `seq_final_2` 双次全量运行全部确定性 JSON 与轨迹 SHA-256 `100%` 字节一致；`REPORT.md` 与 `core_compatibility.md` 重放 `diff = 0` 行。
- **预算（含前置草案沉没成本透明入账）**：
  - 正式 `02a` Builder 沙盒墙钟 `34.5333 / 40.00 min`（脚本实算墙钟 `463.88 s`，Python CPU `0.118820 core-h`，`2` 核保守上限 `1.1511 / 1.0000 core-h`，峰值内存 `740.80 MiB`）。
  - 计入前置草案 `@ 9d260d72` 沉没成本 `87.85 min / <= 0.5202 core-h` 后，包 `02` 累计 `122.3833 / 240.00 min`、`1.6713 / 16.0000 core-h`，为云端 Gemini 保留 `>= 60.00 min / >= 4.0000 core-h`（`within_all_caps = True`）。

## 2. 核心证据文件 SHA-256

- `evidence/assertions_17.json`: `c6b876acf0d10367501e755086941423041a4500ad7e10d251f71ede9fd66efc`
- `evidence/regression_diff.json`: `17aae648f2b06e7c1b20c06edc4ae225327128080de588be28a8be04a3519eac`
- `evidence/file_access_trace.jsonl`: `197273d516b990d97625bcbcd767a0f4c8939e0ad5aad7de8426676f79593407`
- `evidence/checks.json`: `2bb07ec865699b7d6ee5eb29abf66e83a5c15b1b2569eba047d2126e98976737`
- `evidence/static_audit.json`: `39a83493dcdf890ad2343091eec3f740147166172ee9537e65f75cc387a36057`
- `evidence/tamper_test_results.json`: `d3de0448567e27e0c8ce98394e0a8199eccdceac092d832d967893e2d074831a`
- `core_compatibility.md`: `854a9ee9271437191f9fd9755bfd01e56911bc244dd97adf3a1e251322b78aaa`
- `REPORT.md`: `d7d3c4fcb407fa9f35cc6a615a39c3bcad3a3d2beacdc57bbff23f7aff69ba93`
