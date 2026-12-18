# `02a / EV02` 不适用表与禁区说明（`NOT_APPLICABLE.md`）

本单为 `LC5-EVO-D1.2 / CP-2 / 02a / EV02`（公共核心隔离与资格修复 `core_v2` · `G0`），依 `EVOLUTION_ADDENDUM_D1_2.md` §4 `EV02`、`BLUEPRINT_RC2_1.md` §12.3 与 `knowledge/CORE_V1_SPEC.md` L59，以下产物在本单物理不适用且严禁生成：

1. `events / predictions / outcomes / forecasts / alert / trace`（科学预测、校准、结局评分与聚类家族表）：**不适用**。`EV02` 为 `G0` 公共核心工程资格修复单，零可调策略参数、不拟合模型、不评科学 `Y` 增量。
2. `fills_diff.parquet / reason_coverage.json / FILL_BRIDGE_G0.json`（真实主力单合约 + `5m` 子线 + 换月 + 现金守恒成交桥对拍产物）：**归属下一单 `02b / EV03`**。须待 `EV02` 独立审核签收后另单执行。
3. `live_monitor` 生产切换与 `2025/2026` 实盘逐笔对拍：**物理禁止且超出本单授权范围**。依 `knowledge/CORE_V1_SPEC.md` L59，生产实盘切换属未授权独立事项；本单严禁导入 `live_monitor/` 或访问 `>= 2024` 实盘行情，仅在 `evidence/core_compatibility.md` 中诚实标注 `core_v2` 适用范围为 `< 1704067200` `D10` 研究/成交桥。
4. `e08_backtest/core_v1/tests/test_core_v1.py` 运行结果：**严禁执行**。永久保留旧套件状态 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` 与历史脚注 `INC-E01-S2-01`。
5. 二进制行情大表（`.parquet / .npz / .npy / .pkl`）：**严禁纳入 `EV02_02A_REVIEW.zip`**。审包保持纯文本/JSON/Python 源码且 `< 5 MB`，确保任何无行情空目录均可在纯 `/usr/bin/python3 -B` 下离线确定性重放。
