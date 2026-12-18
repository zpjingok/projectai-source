# `LC5-EVO-D1.2 / CP-2 / 02a / EV02` 变更日志（`CHANGELOG.md`）

按时间顺序如实记录本单全部工程构造、失败试次、根因修复与复验记录（`ATTEMPT_LEDGER.jsonl` `seq=0..seq=6` 全量保留，0 隐瞒、0 删改历史试次）。

## 2026-12-18

1. **`seq=0` 预注册锁账（`01:12:23Z`）**
   - 先账后跑，落盘 `AUTHORIZATION.md`、`PROTOCOL.json`、`INPUT_MANIFEST.json`（完全继承上游 `E01` 与 `01c` 清单锁定 `401` 个 `< 1704067200` `D10` 路径，`0` 次扫描 `market-data/`）、`PROTECTED_BEFORE.json`（锁定 `51` 个只读保护文件，含 `core_v1/FROZEN.sha256` 全部 `11` 文件及 `319` 行 `runs/evolution_ledger.jsonl`，双记 `git_head_sha256 @ df29943b` 与 `working_tree_sha256`）、`NOT_APPLICABLE.md` 与 `ATTEMPT_LEDGER.jsonl` (`seq=0`)。

2. **构建独立纯标准库 `src/core_v2/`（`9` 个模块）与验证脚手架**
   - 实现 `guard.py`（缺省拒绝路径/品种/截点守卫 + `ADV-CP1-GEM-01` 列白名单/黑名单/PyArrow 下推双锁 + 零网络运行时锁 + 父/子进程 `sys.addaudithook`）、`timeline.py`（修复等交易分钟 `240m` `'585m'` 缺陷 + 吸收 `ADV-01C-RT-01` `parent_available_ts <= micro_close_ts`）、`data.py`（仅 `D10` 精确最小跳与乘数 + `E01` 聚合器 + 因果 `prepare_series`）、`features.py`、`sim.py`、`portfolio.py`（移除 `CUT_2026_07` + 新增 `SymbolRiskBook` 吸收 `ADV-EV30-01` 按品种独立释放持仓）、`baselines.py`（将 Self-Check B 收紧至 `n_seeds=32, |mean_x2|<=0.05, |z_x2|<=2.5, |mean_nostop|<=1e-12`）、`report.py` 与 `__init__.py`。
   - 全包严格采用 `os`/`os.path`（零 `pathlib`/`socket`/`urllib`/`http`/`requests`/`e08_backtest`/`quant_lib`/`data_adapter`/`live_monitor` 导入）；PyArrow `< 1704067200` 原始读取隔离于带 `sys.addaudithook` 的子进程 `src/parquet_worker.py`；为 `test_16` / `test_17` 编写完全独立的规范参考实现 `src/spec_reference.py`（`0` 处 `core_v2` 内部导入）。
   - 离线合成单测 `tests/test_ev02_02a.py` 经夹具漂移校准与延迟棒下标对齐后通过 `18/18`（纯 `/usr/bin/python3 -B`）。

3. **`seq=1` `1%` 试点计时与全量外推（`01:26:20Z`）**
   - 仅打开 `4` 个 `CZCE.OI` `< 2024` 获批文件，墙钟 `2.213s`、CPU `0.957s`、峰值内存 `96.5 MiB`，外推全量含双复验 `1.11 min / 0.0160 core-h << 50 min / 3 core-h` 上限。

4. **`seq=2` 首次全量执行与诚实记账（`01:31:56Z`，`FAIL`）**
   - `14/14` 越界哨兵全通过、`16/17` 合同通过，暴露 `3` 个工程问题并如实记入 `ATTEMPT_LEDGER.jsonl` `seq=2`：
     - (a) `test_07` 在真实 `< 2024` `D10` 样本上发现 `sl_intrabar_retrace` 不仅在 `+2R` 保本武装当棒触发（`91` 笔），亦在后续 `+4R -> 0.55*MFE` 移损抬升棒触发（`51` 笔，`breakeven_idx < exit_idx`），修正不变量断言覆盖两类同棒回撤并均满足 `leg1_closed=True, breakeven_idx <= exit_idx, ret_r >= +1.15R`；
     - (b) PyArrow `pq.ParquetFile(path_str)` 直接走 C++ `::open()` 绕过 CPython `sys.addaudithook("open")`，改为经 Python `with open(full_path, "rb") as py_fh:` 句柄传给 `pq.ParquetFile(py_fh)` / `pq.read_table(py_fh, ..., filters=...)`，使全部 `36` 次获批 `D10` Parquet 打开均被子进程 `sys.addaudithook` 实名拦截审核并写入 `evidence/file_access_trace.jsonl`；
     - (c) `test_04` 循环内局部变量 `c0 = 20000.0` 意外遮蔽了外层计时起点变量 `c0`，导致 `seq=2` 记录 `-19879.70s` 并在 `seq=3..4` 被 `max(0.0, ...)` 钳为 `0.0s`。

5. **`seq=3` & `seq=4` 修复后主跑与确定性复验（`01:35:34Z` & `01:38:06Z`，`PASS`）**
   - `17/17` 与 `14/14` 全通过，`85` 条父+子进程审计轨迹含 `36` 次子进程获批 Parquet 打开与 `0` 次非法打开，`5/5` 确定性 JSON 字节级 `100%` 一致。

6. **`seq=5` & `seq=6` 报告校验正则与 CPU 计时变量修复后的最终权威主跑与复验（`01:44:45Z` & `01:46:46Z`，`PASS`）**
   - 在 `src/core_v2/report.py` 仅豁免 Markdown 标题序号与大写复合治理编号（如 `INC-E01-S2-01`、`LC5-EVO-D1.2`），不削弱任意内联反引号数字防伪校验；在 `src/run_02a_ev02.py` 将外层 CPU 计时变量更名为 `cpu_t0`、镜像常量更名为 `mirror_pivot`。
   - 重新运行 `full` (`seq=5`: `wall=140.42s, cpu=128.19s`) 与 `replay` (`seq=6`: `wall=119.99s, cpu=115.60s`)，`checks.json` 与 `src/core_v2/` 全部 `9` 文件 SHA-256 严格同步，`5/5` 确定性 JSON 字节级 `100%` 一致。

7. **防篡改套件与离线验证加固（`01:48Z`）**
   - 修复 `src/verify_02a.py` 篡改辅助函数的 JSON 先读后写顺序并追加第 `15` 项源码 SHA-256 漂移篡改用例（`TAMP_15_CORE_V2_SOURCE_SHA_DRIFT`）；修复 `src/synthetic_fixtures.py` 在未传 `trace_path` 时自动创建并清理临时轨迹文件。
   - `verify_02a.py verify`（含实时 `14` 项哨兵重放 + `core_v2` 9 文件哈希 + 报告逐字节重渲）、`tamper-test`（`15/15`）、`tests/test_ev02_02a.py`（`18/18`）全部一次通过。
