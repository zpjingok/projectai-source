# 正式施工授权登记 · `LC5-EVO-D1.2 / CP-2 / 02a / EV02`（公共核心隔离与资格修复 · `core_v2.0.0` · `G0`）

- **预登记时间（早于任何 `< 2024` 行情读取与 1% 计时）**：`2026-12-18T02:53:25Z`
- **正式书面授权**：ZPJ 与云端 Gemini 于 `CP-1 = ACCEPTED_BY_CLOUD_GEMINI @ df29943b`（`ACCEPT_EV01_PACKAGE_01_BLIND_G0`）签收后，正式授权在独占隔离目录 `work/evo_ev02_core_v2_isolation_v1/src/core_v2/` 下构建独立公共核心 `core_v2.0.0`，迁移并修复全部 `17` 项核心合同断言。
- **基线合同与上游已签收链**：
  - 基线合同锚点：`origin/codex/stop-r2p1-closure-archive @ ac93aefb6fe14dd1941b3144b2221b010fc1f209`
  - `E01` 数据隔离桥：`ACCEPT_E01_DATA_BRIDGE @ 127101bd`（`ARTIFACT_MANIFEST_STEP3.json` SHA-256 `a26b5477827a3cfab17f84b99f556951142edbc9743cadc950e0fb73e45c706b`）
  - `01a_rev2 / EV00`：`ACCEPT_INTERFACE_ONLY @ 161900c5dbdd7d720db636d33b6de5c28fc71814`（`ADV-EV30-01` 纳入本单 `core_v2/portfolio.py`）
  - `01b / EV01`：`PASS_LOCAL_REDTEAM @ 5fd654fc80e99e40b8a78670613e6efed08e4142`
  - `01c / EV01`：`ACCEPTED_BY_CLOUD_GEMINI @ df29943beeeaf802469b59fcaa1273bd23842a56`（`ADV-01C-RT-01` 纳入本单 `core_v2/timeline.py`）
- **绝对读写边界**：
  - **唯一新建与写入目录**：`work/evo_ev02_core_v2_isolation_v1/`（所有源码、证据、治理文档、`EV02_SUMMARY.md` 与 `EV02_REVIEW.zip` 均严格留在本目录内）。
  - **100% 只读不动**：`e08_backtest/core_v1/**`（`FROZEN.sha256` 11/11 + `FROZEN.md` + `FROZEN.sha256`）、`knowledge/CORE_V1_SPEC.md`、`quant_lib/**`、`AGENTS.md`、`NOW.md`、`work/LC5_EVO_CHECKPOINT_GATE.md`、`runs/evolution_ledger.jsonl`（保持 `319` 行不变，`G0` 不记科学试次）、`handoff/`、`work/e01_data_bridge_v1/`、`work/evo_ev00_sandbox_v1/`、`work/evo_ev00_sandbox_v2/`、`work/evo_ev01_01b_pilot_v1/`、`work/evo_ev01_01c_d10_v1/` 及宿主预存 `6` 份并行未暂存文档。
  - **永久禁止读取 / 复用 / 导入的前置草案**：`work/evo_ev02_02a_core_v2_v1/` 与 `work/evo_ev03_02b_fill_bridge_v1/`（`@ 9d260d72`，标记为 `SUPERSEDED_PRE_ORDER_DRAFT`），本单 `0` 读取、`0` 复制、`0` 导入，仅按预算规则在 `BUDGET.json` 与 `INCIDENT.md` 如实入账其 `87.85 min / <= 0.5202 core-h` 沉没成本。
  - **严禁执行旧套件与严禁导入旧包**：严禁运行 `e08_backtest/core_v1/tests/test_core_v1.py`（L53–64 泄露 `2026` 夹具）；仅以纯文本 / AST 静态法医审计读取 `e08_backtest/core_v1/**` 与 `knowledge/CORE_V1_SPEC.md`；`src/` 与 `tests/` 中严禁 `import e08_backtest`、`import quant_lib`、`import live_monitor` 或 `import data_adapter`。
  - **数据硬截断与白名单**：仅读取 `INPUT_MANIFEST.json` 显式登记的 `62` 个 `< 1704067200`（上海 `< 2024-01-01 00:00:00+08:00` / UTC `< 1704038400`）`D10` Parquet 夹具，经 PyArrow 谓词下推与双锁列守卫（零成交量/持仓量、零结局列）；严禁 `T5`、`>= 2024`、`MT4`、`H20`、`OOT`、`Vault`、`strategy-research-v2`。
  - **预算上限**：包 `02` `M` 档总额 `240.00 min / 16.0000 core-h`；正式 `02a` 子预算 `<= 75.00 min / <= 5.0000 core-h`（Builder 目标 `<= 25.00 min`、硬顶 `<= 40.00 min` / `<= 1.0000 core-h`）；云端 Gemini 预留 `>= 60.00 min / >= 4.0000 core-h`；含前置草案沉没成本合计严格满足包 `02` 总额约束。
  - **停机边界**：禁止执行 `git commit / push`，禁止启动 `02b / EV03`；完成封包与隔离空目录离线自检后立即停机汇报 `@coordinator`。
