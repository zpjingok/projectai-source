# `02b / EV03 / FILL_BRIDGE_G0` 不适用项与红线说明（`NOT_APPLICABLE.md`）

本单为 `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`（纯工程成交桥签收单 · `D (<2024) · G0`），以下内容在本单物理不适用且严禁开展或宣称：

1. **新策略评估、参数择优、盈亏晋升与统计显著性检验（`G1..G6`、`V41..V44`、`WRC/SPA`、`MAR_R` 晋级）**：**不适用**。本单仅用冻结的 `A2_SB1_MainTF`（`< 1704067200` `D10`）基线队列核验真实合约成交桥、5m 子线、换月、平今/平昨逐腿费率、跳空穿损与现金守恒，不产出任何交易择优或策略推荐结论；最高自报上限锁死为 `FILL_BRIDGE_G0_PASS_PENDING_REVIEW / NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN / NEXT_NONE`。
2. **`>= 2024`（`A24 / OOT_2025 / Vault_2026`）、`T5`、`MT4`、`H20`、非 `D10` 品种**：**物理禁区**。
3. **`U20` 全棒发现、GPU 训练、旧 `e08_backtest/core_v1/tests/test_core_v1.py` 运行、`live_monitor` 实盘切换**：**物理禁区与未授权事项**；旧测试套件永久保持 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`，`DCE.p` 永久保留 `INC-E01-S2-01` 历史脚注（本单新暴露 `= 0`）。
4. **未证动作清单（仍锁阻塞）**：凡未在本单获实证或仅限受控合成夹具的动作（如动态多腿金字塔加仓、实盘保证金强平/追保动态经纪商规则、`A31–A35` 实盘动作策略择优、跨市场 7x24 外盘撮合、实时盘口限价撮合/部分成交流动性建模、`live_monitor` 生产切换等），一律在 `evidence/FILL_BRIDGE_G0.json` 中显式列于 `blocked_uncertified_actions` 保持阻塞。
5. **本地大表不入审包**：行级 `d_only_local/fills_diff.parquet` 经 `.gitignore` 物理排除出 Git 与 `EV03_02B_REVIEW.zip`，仅登记其精确 SHA-256、行数与列字典于 `FILL_BRIDGE_G0.json` 和 `evidence/fills_diff_summary.json`。
