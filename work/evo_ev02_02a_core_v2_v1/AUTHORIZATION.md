# 单步书面授权登记 · `LC5-EVO-D1.2 / CP-2 / 02a / EV02`（公共核心隔离与资格修复 `core_v2` · `G0`）

- **预登记时间（早于任何行情 Parquet 读取与 1% 计时）**：`2026-12-18T01:12:23Z`
- **基线合同锚点与当前父提交**：合同锚点 `ac93aefb6fe14dd1941b3144b2221b010fc1f209` ｜ 当前 HEAD `df29943beeeaf802469b59fcaa1273bd23842a56`（`CP-1` 已由云端 Gemini 正式终审签收 `ACCEPT_EV01_PACKAGE_01_BLIND_G0` 并正式解锁 `CP-2` 包 `02`：`02a / EV02` + `02b / EV03`；ZPJ 已书面确认 `D-88` 双隔离 Subagent 机制及继续执行 `CP-2`）
- **关联上游已签收前件**：
  - `E00`：`ACCEPT_E00_ENGINEERING`（`fa375034`）
  - `E01`：`ACCEPT_E01_DATA_BRIDGE`（`127101bd`，锁定 `INC-E01-S2-01` 与旧套件受阻定性 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`）
  - `01a_rev2 / EV00`：`ACCEPT_INTERFACE_ONLY`（`161900c5`，保留非阻断备忘 `ADV-EV30-01`：按品种独立释放 `held_symbols`）
  - `CP-1`（`01b + 01c / EV01`）：`ACCEPT_EV01_PACKAGE_01_BLIND_G0` @ `df29943b`（继承备忘 `ADV-CP1-GEM-01` 双锁原始读取器与 `ADV-01C-RT-01` 离线断言 `parent_available_ts <= micro_close_ts`）
- **授权与绝对隔离边界**：
  - **唯一新建与写入目录**：`work/evo_ev02_02a_core_v2_v1/`（所有代码、测试、证据、治理文件、`EV02_02A_REVIEW.zip`、`EV02_02A_SUMMARY.md` 均置其内）；
  - **绝对只读保护区（0 改动、0 删除、0 执行旧测试套件）**：`e08_backtest/core_v1/` 全部 `11` 个 `FROZEN.sha256` 文件字节不动；严禁运行 `e08_backtest/core_v1/tests/test_core_v1.py`（仅允许静态文本与 AST 审计）；严禁修改 `AGENTS.md`、`NOW.md`、`handoff/`、`e08_backtest/`、`quant_lib/`、`live_monitor/`、`research-ui/`、`runs/evolution_ledger.jsonl`（319 行）、`work/e01_data_bridge_v1/`、`work/evo_ev00_sandbox_v1..v2/`、`work/evo_ev01_01b_pilot_v1/`、`work/evo_ev01_01c_d10_v1/` 及预存并行未暂存文档；
  - **数据硬截点与白名单**：严格 `< 1704067200`（上海 `2024-01-01 00:00:00+08:00` 右开），严禁允许 `data_cutoff=None`；仅限 `D10` 十品种（`CZCE.OI, CZCE.SA, DCE.jm, DCE.lh, DCE.p, INE.sc, SHFE.ni, SHFE.ru, SHFE.sn, SHFE.sp`）；涉及 `DCE.p` 永久保留 `INC-E01-S2-01` 历史脚注（本单新暴露 `= 0`）；
  - **绝对物理禁区**：`>= 2024`（`2024/2025/2026`）、`T5`（`CFFEX.IM, GFEX.lc, SHFE.ao, SHFE.br, CZCE.SH`）、非 `D10` 品种、`MT4`、`H20`、`strategy-research-v2/`、`research-ui/data_adapter.py`、`live_monitor/`、`runs/wo_inc01_*`；
  - **零旧包导入与零网络**：`src/core_v2/*.py` AST 及纯标准库运行末 `sys.modules` 含 `0` 个 `e08_backtest / quant_lib / data_adapter / live_monitor / socket / urllib / http / requests`，运行期通过 `sys.addaudithook` 物理禁用网络套接字连接并记录父进程+子进程真实文件/目录/网络审计事件至 `evidence/file_access_trace.jsonl`；
  - **预算硬限**：包 `02` 总额 `M`（`240.00 min / 16.0000 核时`），本单 `02a` Builder 子预算上限 **`50.00 min` 墙钟 / `3.0000` 核时**（`<= 4` 核、`<= 8 GiB` RAM、`EV02_02A_REVIEW.zip <= 5 MB` 且 `0` 个 `.parquet/.npz/.npy/.pkl`）；
  - **最高自报结论与止步边界**：`CORE_V2_QUALIFICATION_PASS_PENDING_REVIEW / LEGACY_SUITE_REMAINS_BLOCKED / LIVE_MONITOR_UNTOUCHED / NEXT_NONE`。封包后交 `redteam-02a` 空白上下文初审，禁止启动 `02b / EV03` 或执行 `git commit / push`。
