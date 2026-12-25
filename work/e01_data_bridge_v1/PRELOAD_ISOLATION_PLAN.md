# E01 Step 1 · 加载前物理隔离与受控预裁拆分方案（`PRELOAD_ISOLATION_PLAN.md`）

- **状态**：`STEP1_PLAN_READY / HALTED_BEFORE_STEP2 / NO_PAYLOAD_READ`
- **日期**：2026-12-16
- **适用范围**：为即将申请的 `E01 Step 2`（单源单段试点）与 `E01 Step 3`（D 域 10 品种 `< 2024-01-01` 全量路径与时序对账）建立加载前物理隔离架构，严格落实 `BLUEPRINT_RC2.md` §05 E01、`E01_ANTIGRAVITY.md` 5 条硬约束及 Gemini 2 项提醒。

---

## 1. Step 1 零载荷盘点确认的 4 项核心物理事实

（全部仅通过 Parquet footer、`zipfile` 中央目录 + `.npy` 头部 `<= 256 B` 及 Python AST 静态扫描获得；实读 OHLC 0 行、2024+ 0 行、`I_*/M_*` 0 次打开 / 0 字节、`.npz` 数组载荷 0 字节。）

1. **`runs/wo_inc01_20261215/local_cache/*.parquet`（共 5 份）均仅 1 个混合行组且缺少显式位置列 `row_idx`**：
   - `Cohort_W2_A1_SB1_ShortTF_meta.parquet`（81,992 行）、`Cohort_W2_A2_SB1_MainTF_meta.parquet`（20,791 行）、`Cohort_W2_B2_Evo2A_MainTF_meta.parquet`（509 行）、`d1_meta.parquet`（10,490 行）及 `w2b_v2_strict_outcomes.parquet`（122,252 行）页脚均显示 `num_row_groups = 1`、`has_explicit_row_idx_col = False`，且 `signal_close_ts`、`outcome_end_ts`、`e1_exit_ts`、`h_end_ts_H32`（nullable `float64`）最大值均落入 2024 年底（`~1735657200`）。
   - 据 `extract_features_cpu.py:777-806` 源码核实，特征矩阵与 `*_meta.parquet` 严格按 0 基位置索引逐行对齐，且按品种/合约段顺序拼接（2016–2023 与 2024 行在品种之间交错排列）。
2. **4 份 `local_cache/*_features_cache.npz` 均为未压缩 `ZIP_STORED`（`compress_type = 0`），但 3 份 W2 的 `W.npy` 为列主序（`fortran_order = True`）**：
   - 全部 4 份 `.npz` 均含 5 个允许键（`R, S, W, T, K_phys`，全部 `float32`）与 6 个退役 `M3` 禁用键（`I_17, I_43, I_89, M_17, M_43, M_89`，Step 1 零打开、零字节读取）。
   - `R, S, T, K_phys` 在 4 份文件中均为 `ZIP_STORED` + `fortran_order = False`（C 行主序，支持按行字节偏移直接 `seek`）；3 份 W2 文件中的 `W.npy`（`194` 列）为 `ZIP_STORED` + `fortran_order = True`（F 列主序，每列连续存储 `N × 4` 字节，同样支持按每列的合法连续行段直接 `seek`）。
3. **`market-data/tq-pro-archive/` D 域 10 品种数据跨度含 2024–2026，且 2023 末主力合约均为 2024 交割月份**：
   - 10 品种 `session_bars/futures_index/<SYM>/*.parquet` 页脚 `close_ts` 最大值达 `1796799600`（UTC 秒，2026 年 12 月），存储编码为 `UTC_SECONDS_INT64`。
   - 10 品种 `raw_tq/futures_contracts/<SYM>/<CONTRACT>/*.parquet` 存储物理时间列 `datetime` 为 `TRUE_UTC_NANOSECONDS_INT64`（棒开盘时刻）。
   - 10 品种 `manifests/cont_quotes/<SYM>.json` 在 `<= 2023-12-31` 范围内最后主力日均为 `2023-12-29`（最后主力合约为 `OI405 / SA405 / jm2405 / lh2403 / p2405 / sc2402 / ni2402 / ru2405 / sn2402 / sp2405`），对应合约文件均延伸至 2024 年。
   - **年末夜盘防误切结论（Gemini 提醒 2）**：`2023-12-29` 周五夜盘（上海墙钟 `21:00–23:00` 及 `2023-12-30 01:00/02:30`）物理收盘 `< 1704067200`，但所属交易所 `trading_day` 为 `2024-01-02`，其 `1d` 与跨夜 `240m` 棒于 `2024-01-02 15:00` 收盘（`>= 1704067200`）。严禁按 `trading_day` 字符串切分，必须按物理 `close_ts < 1704067200` 严格右开裁切。
4. **`e08_backtest/core_v1/tests/test_core_v1.py` 静态审计确认 12 安全 / 5 阻断**：
   - 12 个纯合成安全测试：`test_02, 03, 04, 05, 06, 07, 08, 10, 11, 12, 13, 14`。
   - 5 个触及真实加载器 / 锁域迁移品种（`CFFEX.IM / GFEX.lc`）或 `live_monitor` 的阻断测试：`test_01, 09, 15, 16, 17`。

---

## 2. 受控预裁与加载前物理隔离执行方案（待 ZPJ 另行签发后执行）

### 方案 A · `local_cache` 受控一次性 D-Only 预裁器（物理消除 2024 行与 `I_*/M_*` 键）

因 `*_meta.parquet` 为单混合行组且无 `row_idx`，正文对账与后续研究进程**严禁**直接打开 `runs/wo_inc01_20261215/local_cache/` 混合文件。建议在获批进入 Step 2/3 前，于 `work/e01_data_bridge_v1/` 执行**一次性审计的离线预裁隔离步骤**，产出纯 D 域只读目录 `work/e01_data_bridge_v1/d_only_cache/`：

1. **零 `I_*/M_*` 字节读取硬保证**：绝不调用 `np.load()`，直接用 `zipfile.ZipFile` + 底层文件句柄按 `zip_header_offset + local_header_len + npy_header_len` 精确定位 `R, S, W, T, K_phys` 五个允许成员；`I_17/43/89` 与 `M_17/43/89` 永远不打开、不读取任何字节。
2. **双列右开成熟截点构造精确位置掩码 `idx_D`**（落实 Gemini 提醒 1）：
   - 仅从 `*_meta.parquet` 读取最小索引列（`event_uid, symbol, timeframe, signal_close_ts, outcome_end_ts, e1_exit_ts`，不读任何 2024 特征或未来收益），筛选并记录完整剔除原因计数：
     - `symbol in DOMESTIC_ALLOWED_10`；
     - `signal_close_ts < 1704067200`；
     - **成熟双列门**：对用于 H32 评价的干净 D 视图另标 `outcome_end_ts < 1704067200`（且对应 `w2b_v2_strict_outcomes.parquet` 中 `is_2024_already_viewed == False` 与 `cross_2024_H32 == False`），对 E1 退出口径另标 `e1_exit_ts < 1704067200`（且 `e1_cross_2024_boundary == False`）；跨年未成熟尾部行保留在 `exclusions.json` 计数中，严禁进入 D 域训练/评价矩阵。
3. **无 2024 载荷读入的字节区间提取**：
   - 将合法位置索引 `idx_D` 压缩为连续区间列表 `[(a_0, b_0), (a_1, b_1), ...]`；
   - 对 C-order 成员（`R, S, T, K_phys` 及 `d1` 的 `W`），仅 `seek()` 读取连续区间 `[a_k, b_k]` 的精确字节块（**0 字节接触 2024 特征行**）；
   - 对 F-order 成员（3 份 W2 的 `W.npy`，194 列），逐列 `j = 0..193` 仅 `seek()` 读取该列内对应连续区间 `[a_k, b_k]` 的字节块，并转存为标准 C-order；
   - 落盘 `d_only_cache/{cname}_meta_D_only.parquet`（新增显式 `orig_row_idx` 与 `d_row_idx` 列，仅含 `< 1704067200` 行）与 `d_only_cache/{cname}_features_D_only.npz`（仅含 `R, S, W, T, K_phys` 5 键、仅含 D 域行，物理不存在 `I/M` 键与 2024 行），同时输出审计日志 `precrop_audit.json`（含输入/输出行数、剔除明细、读取字节区间核验、0 `I/M` 字节读取证明与 SHA-256）。
4. **物理隔离执行边界**：预裁完成后，Step 2 / Step 3 及后续 E02–E04 进程**只挂载 `d_only_cache/`**，不再访问 `runs/wo_inc01_20261215/local_cache/`。

### 方案 B · `tq-pro-archive` 新 D 域 PyArrow 下推适配器（取代旧 `parity_replicator` 与 `isolated_data`）

在 `work/e01_data_bridge_v1/src/` 实现独立只读适配器，严格修复 `HAZ_01`、`HAZ_02`、`HAZ_05`：

1. **路径前白名单锁**：解析任何文件路径前调用 `assert_d_allowed_symbol`（物理拦截 `T5` 与 `SHFE.au/ag`）。
2. **零 `read_row_group(0)` 的纯页脚单位推断**：读取 `pq.ParquetFile(p).metadata` 页脚 `statistics.min / max` 推断 `datetime` 单位（UTC ns / us / s），绝不调用 `pf.read_row_group(0)` 预读整组。
3. **强制 PyArrow 谓词下推 + 闭棒二次硬断言**：
   - `session_bars/*.parquet`：下推 `[("close_ts", "<", 1704038400)]`（UTC 秒），转换为上海墙钟 `+28800` 后二次断言 `max(close_ts) < 1704067200`；
   - `raw_tq/*.parquet`：下推 `[("datetime", "<", 1704038400_000_000_000)]`（UTC 纳秒，开盘时刻），由 `1m/5m` 合成或闭合时间戳夹紧后二次断言 `close_ts < 1704067200`（自动排除 `2023-12-29 21:00` 开盘、次年 `2024-01-02 15:00` 收盘的跨年 `1d/240m` 棒）；
   - 每一次文件读取自动追加 `data_access_log.jsonl`（记录文件路径、下推谓词、读入行数、实际 `max_close_ts_shanghai < 1704067200`）。
4. **双预热严格分表**：
   - 主表 `STRICT_SINGLE_CONTRACT_OWN_BARS`：只读合约自有棒，不读指数源；
   - 兼容副表 `LEGACY_RATIO_ANCHORED_PREWARM`：仅在旧事件复原对拍时启用，指数预热源走同一 `< 1704038400` PyArrow 下推适配器，仅拼接于合约首棒前且强制运行 `validate_prewarm_eval_mask` 校验全段 `eval_window_mask == False`。

### 方案 C · `FILL_BRIDGE_G0` 锁域测试隔离与 `0t` 成本修复

1. **原 `test_core_v1.py` 绝不全套盲跑**：仅允许独立运行经静态审计确认的 12 个纯合成安全测试（`-k` 显式白名单）；其余 5 个触及 `CFFEX.IM / GFEX.lc` 或真实加载器/`live_monitor` 的测试保持 `BLOCKED_LOCKED_DOMAIN` 登记，另在 `work/e01_data_bridge_v1/tests/` 编写不触锁域的 D 域 10 品种 / 合成等价诊断测试，并在 `fill_bridge_g0_audit.json` 如实区分，**绝不伪报原 17 项套件通过**。
2. **`0t` 成本陷阱隔离**：所有 `0t` 成本核算必须走 `compute_leg_0t_cost_safe`（逐腿手续费独算），严禁在 `primary_roundtrip_price` 非空时向 `data_guard.py:257-264` 传入 `slippage_ticks=0.0`。

---

## 3. 下一步签发门禁建议（当前停机）

- 本轮仅获批 `Step 1`，现已于停靠点停机。
- 经 Gemini 独立审查本 Step 1 交付与上述隔离方案通过后，建议 ZPJ 下一步按需单独签发：
  - **Step 2 最小试点令**：批准先对白名单首个品种 `CZCE.OI`（或仅先对 `Cohort_W2_A2_SB1_MainTF` 执行方案 A 受控预裁 + `CZCE.OI` 单源单段试点），完成 5 项哨兵探针实跑、单段 `event_uid ↔ ohlc_w128_sha16` 精确对拍、`OBS-01/OBS-02` 实测验证及吞吐计时外推后再次停机复验。
