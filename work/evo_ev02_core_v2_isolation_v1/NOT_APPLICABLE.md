# `02a / EV02` 不适用表与禁区说明（`NOT_APPLICABLE.md`）

本单为 `LC5-EVO-D1.2 / CP-2 / 02a / EV02`（公共核心隔离与资格修复 · `core_v2.0.0` · `G0`），依 `EVOLUTION_ADDENDUM_D1_2.md` §4 `EV02` 与 `CP-2` 正式授权令，以下项目在本步物理不适用且严禁生成或声称完成：

1. **`02b / EV03` (`FILL_BRIDGE_G0` 真实成交桥与账户现金守恒)**：**未启动，物理不适用**。`EV02` 仅解决隔离公共核心 `core_v2.0.0` 的资格与 `17` 项合同等价修复；`EV03` 须待 `02a` 独立红队签收后在独立目录另行执行。
2. **`live_monitor` 实盘代码切换**：**`OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH`**。本单严禁修改或导入 `live_monitor/`；`test_16` 通过无污染独立规范对照模块（`src/spec_reference.py`）在 `< 2024` `D10` 夹具上完成逐笔与逐棒等价验真，不以任何方式宣称实盘已切换至 `core_v2`。
3. **旧套件 `e08_backtest/core_v1/tests/test_core_v1.py` 运行放行**：**永久受阻（`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`，`executed = false`）**。严禁执行旧套件或借静态阅读宣称旧 `core_v1` 恢复资格；原 `DCE.p` 历史事故 `INC-E01-S2-01` 永久保留。
4. **科学试次账本与策略选优**：**物理不适用**。`runs/evolution_ledger.jsonl` 保持 `319` 行原字节只读不动；本单为 `G0` 工程基础设施单，不产生任何科学选优、策略排名、`OOT_2025 / Vault_2026`、`T5`、`MT4`、`H20` 或手绘样本结论。
5. **大二进制行情文件出域**：**禁止入包**。`EV02_REVIEW.zip` 严格 `< 5 MB`，纯文本/代码/JSON，`0` 个 `.parquet/.npz/.npy/.pt/.pkl/.csv/.pyc` 文件，`0` 符号链接，`0` 宿主绝对路径。
