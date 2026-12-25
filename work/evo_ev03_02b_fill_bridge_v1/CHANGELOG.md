# `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0` 变更日志（`CHANGELOG.md`）

按时间顺序如实记录本单全部预注册、试点、失败试次、根因修复与复验记录（`ATTEMPT_LEDGER.jsonl` `seq=0..seq=5` 全量保留，`0` 隐瞒、`0` 删改历史试次）。

## 2026-12-18

1. **`seq=0` 预注册锁账（`02:11:39Z`）**
   - 严格先账后跑，落盘 `AUTHORIZATION.md`、`PROTOCOL.json`（SHA-256 `0b73c2cf25ec99c886186cbad77e4bb194ec0dcda17980c2fbf8cb8ba7e9b6c7`）、`INPUT_MANIFEST.json`（SHA-256 `3ebcc7fb63b2abaa1373a9cba5c8e35906f491ca9dc36f049002e17cd12116e1`；登记 `331` 个主力 `1m` + `331` 个 `5m` 子线 + `10` 份日历清单 + `2` 份 `E01` 只读 `D_only` 基准 + `cost_table.json` + `9` 份 `02a` `core_v2` 源码指纹）、`PROTECTED_BEFORE.json`（锁定 `67` 个只读保护文件，含 `core_v1/FROZEN.sha256` `11/11`、`319` 行 `runs/evolution_ledger.jsonl`、`02a` 全部封存交付物与 `6` 份并行未暂存文档，双记 `git_head_sha256` 与 `working_tree_sha256`）、`NOT_APPLICABLE.md` 与 `ATTEMPT_LEDGER.jsonl` (`seq=0`)。

2. **构建独立纯标准库 `src/ev03/` 引擎与审计验证脚本**
   - 实现 `guard.py`（吸收 `ADV-CP1-GEM-01` & `ADV-02A-RT-02` 原始 Parquet 列白名单 + 含裸列名 `label/target/outcome` 结局黑名单 + PyArrow `< 1704067200` 下推；吸收 `ADV-02A-RT-01` 显式目录白名单 `sys.addaudithook` 彻底移除 `repo_other_allowed`；吸收 `ADV-02A-RT-05` 静态+动态 `__import__/importlib.import_module/eval/exec` AST 审计）、`costs.py`（国内期货结算日状态机、`D10` 逐腿平今/平昨费率与 `0t/1t/2t` 严格单调检验、FIFO 混合批次拆分、单手不可拆 `SINGLE_LOT_LIMITED`、`3RD` 暂估费率显式标识）、`engine.py`（吸收 `ADV-02A-RT-03` 每棒显式 `bar_minutes/close_ts`、`next_open` 成交与一字板拒单/延迟、`5m` 子线下钻与保守先损主口径+乐观上界、跳空穿损按实开成交与 `top_3_worst_penetration_fills` 切片导出、`forced_roll` 旧约换月结算、吸收 `ADV-EV30-01` 按品种独立释放 `held_symbols` 账户层现金账本与紧凑脱敏流水）、`synthetic_fixtures.py`（`14` 项手算边界夹具 + `14` 项运行时越界哨兵）。
   - 原始 Parquet 读取隔离于带 `sys.addaudithook` 的子进程 `src/parquet_worker_02b.py`；父进程与离线验证脚本 `src/verify_02b.py`、`src/render_report.py`、`tests/test_ev03_02b.py` 均为纯 Python 标准库，零外部数据与第三方库依赖。

3. **`seq=1` `1%` 试点计时与预算外推（`02:17:34Z`，`PASS`）**
   - 试点 `4/331` 段（`1.2085%`），处理 `442` 条信号与 `193` 笔账户成交，现金守恒残差 `0.0`，墙钟 `1.5879s`、CPU `0.5523s`、峰值内存 `273.9 MiB`，含 `+25%` 余量外推全量 `2.7375 min / 0.015869 core-h << 65.00 min / 4.0000 core-h` 上限。

4. **`seq=2` 首次全量运行诚实失败记账（`02:18:28Z`，`FAIL_SELF_CHECK_LEDGER_SIZE_CAP`）**
   - 暴露 `3` 项工程问题并如实记入 `ATTEMPT_LEDGER.jsonl` `seq=2`：
     - (a) 逐行展开键名 JSON 导致 `11,440` 行 `evidence/account_ledger_sanitized.jsonl` 达 `8,703,557 B > 1.5 MB` 上限，重构为紧凑首行 Schema + 数组行格式（`COMPACT_SCHEMA_HEADER_JSONL_V1`），压缩至 `1,133,153 B`（`1.08 MiB < 1.5 MB`）且保留全量逐笔字段；
     - (b) 哨兵夹具 `TemporaryDirectory.__exit__` 在恢复父审计钩子后触发相对路径清理，改为提前显式 `td_ctx.cleanup()` 后再恢复审计钩子，消除 `5` 条误报使生产非法打开归 `0`；
     - (c) `E01` `fp_strict_r2_2t` 出现 `1` 笔 `1-ULP` 浮点差异（`A2_SB1_MainTF|INE.sc|INE.sc1911|30m|1571275800|-1`，因 `E01` `step3_reconcile_d10.py:L1203` 在 `2t` 上关闭 `allow_exact_tick_rational` 且命中 `OBS-01b` 窄带），精确单列归因至 `fills_diff_summary.json` 而绝不复制旧浮点误差。

5. **`seq=3` 报告数字溯源校验诚实失败记账（`02:22:12Z`，`FAIL_REPORT_PROVENANCE_DERIVED_LEN`）**
   - `13/13` G0 门禁全通过、紧凑流水 `1.08 MiB` 达标，但 `render_report.py` 严格数字溯源捕获到 `fills_diff.parquet` 列数 `57` 源自 `len(columns)` 而非 JSON 显式字段；在 `fills_diff_meta` 中显式落盘 `column_count = 57` 并在 `top_3_worst_penetration_fills` 中显式落盘 `exit_bar_5m_slice_count`。

6. **`seq=4` 权威全量主跑（`02:23:16Z`，`PASS`）与 `seq=5` 独立确定性复验（`02:23:52Z`，`PASS`）**
   - `seq=4` 墙钟 `38.4333s`、CPU `34.875s`、峰值内存 `367.3 MiB`，`13/13` G0 门禁、`14/14` 合成夹具、`14/14` 运行时哨兵全通过；`account_ledger_sanitized.jsonl` 经独立离线重算 `11,440` 笔现金守恒残差 `4.8894e-09` 元（引擎账本 `5.3551e-09` 元 `<< 1e-6` 元），导出 `top_3_worst_penetration_fills`（`T09217 / T03896 / T01320`），`REPORT.md` `153` 个数字令牌 `100%` JSON 溯源。
   - `seq=5` 独立重跑墙钟 `35.2886s`、CPU `33.012s`，`6/6` 核心输出（含本地 `d_only_local/fills_diff.parquet`）SHA-256 字节级 `100%` 一致（`mismatches = []`）。

7. **离线验证套件、16 项防篡改与双空目录重放封包（`02:24Z–02:27Z`）**
   - 纯 `/usr/bin/python3 -B` 通过 `tests/test_ev03_02b.py`（`17/17` OK）、`verify_02b.py verify`（`verified = true`）与 `verify_02b.py tamper-test`（`16/16` 精确码拒收，写入 `evidence/tamper_test_results.json`）。
   - 执行 `src/pack_02b.py` 核实 `PROTECTED_AFTER.json` `67/67` 只读文件 `0` 改动，生成 `ARTIFACT_MANIFEST.json` 与 `EV03_02B_REVIEW.zip`，并在两份独立空 `/tmp` 目录离线重放确认字节级 `100%` 一致后清理 `/tmp`。
