# Antigravity · E01 单张施工令草案（`DRAFT / E01_NOT_ISSUED / NO_EXECUTION_AUTHORITY`）

**给 ZPJ**　本文件为 E01 施工令草案，须先由 Gemini 独立复核条款边界，再由你明确勾选批准执行的步骤范围（默认建议**先单签 Step 1**，待隔离方案获批后再另签 Step 2 / Step 3），并将下方“发给 Antigravity”正文连同具体签发步骤发送给本机施工会话后方可生效。文件存在不构成开工授权。

---

## 发给 Antigravity

我以 ZPJ 身份确认 E00 已工程签收封板（`INTERFACE_PASS / CALIBRATION_NOT_RUN / ACCEPTED(E00_S_ENGINEERING_ONLY)`），依据 `LC5-RC2`（[BLUEPRINT_RC2.md](BLUEPRINT_RC2.md) 第 01–05、08、11–13 节，已核 [BLUEPRINT_RC2_1.md](BLUEPRINT_RC2_1.md) E01 条款零变动），**仅授权你在本机执行 E01（只提取缺失路径与共用数据验收）下本次书面勾选的阶段：`[ ] Step 1 / [ ] Step 2 / [ ] Step 3`**，单次有效，到达阶段停靠点即封包停机。Gemini 独立验收。严禁自行进入未勾选步骤或启动 E02。

### 1　基线核对、唯一可写范围与 M 档预算

- **基线与父签收**：代码基线 `codex/stop-r2p1-closure-archive` @ `3d64a8eccf6dbdfad169c245aec92fabe2cb5b93`；E00 验收基线 `ag/e00-dual-route-sandbox-review` @ `fa3750341a8508a51f09ceaf10db0d74fcc85825`（`E00_REVIEW.zip` SHA-256 `e71ebb627637593a1d53890cc6412efba098e8030f497fe70553c1b839c6fa77`）；全局账本 `runs/evolution_ledger.jsonl` 只读前缀 317 行 / 最高试次 408 / SHA-256 `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563`。开工前只读核验 `PROTECTED_BEFORE.json`，版本或前缀不符先停并报告。
- **唯一可写范围**：新目录 `work/e01_data_bridge_v1/`（不存在才创建；所有适配器源码、测试、读取日志、缓存切片、临时文件、报告与脱敏复验包均置于其内）。**严禁改动** `work/dual_route_sandbox_v1/`、`quant_lib/`、`e08_backtest/core_v1/`、`runs/wo_inc01_20261215/`、`runs/evolution_ledger.jsonl`、任何锁文件、现役实盘配置或 Git 状态。使用 `-B`、本地临时目录与线程上限（`<= 4` 核），禁止项目外落盘或外部缓存。
- **允许数据域（D 域最小白名单）**：仅限 `isolated_data.py` 定义的国内 10 品种白名单 `CZCE.OI, CZCE.SA, DCE.jm, DCE.lh, DCE.p, INE.sc, SHFE.ni, SHFE.ru, SHFE.sn, SHFE.sp`；严格右开时间上界为项目上海墙钟秒 **`< 1704067200`（`2024-01-01 00:00:00`）**，仅成熟结局与合法前缀；首轮周期聚焦 `W2-B v2` 既有队列（`A2: 30m/60m/240m`、`A1: 10m/15m`）及全棒 `U` 基线 `60m`（其他 10 周期内品种仅在 Step 1 清单登记，不擅自扩展重算）。
- **硬禁止项**：
  - 严禁读取任何 `>= 2024-01-01` 行（包括 `A24 / 2024`、`OOT_2025`、`Vault_2026`）、5 迁移品种 `T5`（`CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br`）、`SHFE.au / SHFE.ag`、MT4/外盘/7×24、手绘原图卡、退役 `M3` 权重及旧缓存中的 `I_17 / I_43 / I_89 / M_17 / M_43 / M_89` 键。
  - 严禁重算 `W1 / S / T`、训练任何模型、计算科学增量或模型胜负、运行 `E02`、`N=200/2,000` 校准或 `20,000` 次自助重采样。
  - 严禁使用 GPU、联网下载、上传原始行情/缓存、写全局账本、自动 Git 提交推送或解锁旧保护锁。
- **M 档资源预算**：全单上限 4 小时墙钟、4 CPU 核、16 CPU 核时、8 GiB 峰值内存、10 GiB 临时盘、1 GiB 本地保留产物、0 GPU。施工方含自测封包 ≤ 3.2 小时墙钟与 ≤ 12.8 核时，至少为独立复验保留 20%（≥ 0.8 小时墙钟与 ≥ 3.2 核时）。按先达上限停机；80% 检查预算，90% 起只封包；逐次尝试写入 `ATTEMPT_LEDGER.jsonl` 并汇总 `BUDGET.json`。

### 2　五条不可豁免的硬约束（任一违反直接记 `INVALID`）

1. **硬约束 1 · 加载前物理隔离（Pre-Load Physical Isolation）**
   - 已知风险源：① `runs/wo_inc01_20261215/local_cache/` 含混合 `<= 2023` 与 `2024` 行的 `{cname}_meta.parquet` / `w2b_v2_strict_outcomes.parquet` 及含退役 `I_* / M_*` 键的 `{cname}_features_cache.npz`；② `quant_lib/self_learner/legacy_distill/parity_replicator.py`（`load_pre2025_main_contract_segments`）默认 `end_date="2024-12-31"`、预热指数读取至 `TS_2025_START - 1`（含 2024）且 `_load_contract_bar_arrays` 先整表加载主棒/子棒再内存截断；③ `isolated_data.py` 默认上界为 `CUTOFF_2025_SHANGHAI` 而非 `1704067200`。
   - **铁律**：严禁在正文/对账进程中调用旧全表读取器（先全量 `np.load` 或无谓词 `pd.read_parquet` 再内存过滤）。必须在 `work/e01_data_bridge_v1/src/` 编写全新 D 域隔离适配器：
     - Parquet 强制先核文件名与白名单，再用 PyArrow 谓词下推（`close_ts < 1704067200` / 对应 UTC 纳秒 `< 1704038400_000_000_000`）仅物化 D 域行；
     - Step 1 对 `.npz` **仅允许用 `zipfile.ZipFile` 与 `numpy.lib.format.read_array_header_*` 检查成员名、形状、dtype 与字节偏移，零字节读取 `I_* / M_*` 成员、零加载 2024 行**；若检测到 `R/S/W/T/K_phys` 内 `<= 2023` 与 `2024` 行交错而无法无越界按字节切片读取，**必须立刻停在 Step 1 并提交受控预裁拆分方案，不得自行整包反序列化**。
     - Step 2 起必须交付 5 项哨兵源拒绝探针（`2024+` 时间戳、`2025+` 时间戳、`T5` 品种、`SHFE.au/ag`、`.npz` 内 `I_17/M_17` 键）与逐文件 `data_access_log.jsonl`（字段含源路径、下推谓词、最大读入时间戳 `< 1704067200`、读入行数、拒绝记录）。

2. **硬约束 2 · 双预热物理分表与覆盖率门**
   - **`STRICT_SINGLE_CONTRACT_OWN_BARS`（主表）**：新发现、全棒 `U`、执行信号与主裁决唯一主口径；仅取同一真实合约连续自有棒（可使用当时已知的同约主力生效前自有历史），不借旧约或指数；`ATR60` 需合法前收 + 连续 60 个 TR。
   - **`LEGACY_RATIO_ANCHORED_PREWARM`（旧事件兼容副表）**：仅供 E01 旧事件复原对拍及未来 V41 旧逐笔对拍，仅在原版实际启用时复原；按原目标 360 棒核对，指数比率预热只可出现在合约首棒前且 `eval_window_mask = False`（不产生信号或成交），且其只读指数源同样严格受 `< 1704067200` 加载前隔离。
   - 严禁两种预热模式混表或跨模式混算增量；若母池有差，必须单列漏配原因并附共同样本复核表。
   - 按**获批品种 × 周期 × 年份 × 预热模式**分表报告 `ATR60 / ATR240 / MA300 / MA600` 及其差分的可用率、完整波数与缺失原因（分母为冻结的合法原始候选端点）；覆盖率 `< 60%` 的特征层在对应范围标 `HOLD`，不以成交量过滤，不预先断言零覆盖。

3. **硬约束 3 · 固化 `OBS-01`（高精度边界有理数复核）**
   - 逐事件复原旧成本、`ATR14`、净推进与旧资格时，同公式 `float64` 相对/绝对容差 `1e-10`，旧 `float32` 快照对比容差 `1e-6`。
   - 凡出现边界分类差异，或任一事件首达/成本比值落入极窄浮点舍入带（`|u_j - 1.5| <= 1e-11`、`|d_price_j - 1.0| <= 1e-11`、`|c/A - 1.0| <= 1e-11` 或非二进价格尺度临界点），**必须自动触发整数 `tick` 算术或 `fractions.Fraction / decimal.Decimal` 有理数复算查清，落盘 `boundary_rational_audit.json`**；严禁放宽标签阈值掩盖分歧。

4. **硬约束 4 · 固化 `OBS-02`（跨架构数值容差对拍模式）**
   - E01 验证器与对拍器除同平台严格 SHA-256 比对外，必须原生支持 `--cross-arch-compare` 模式：排除协议声明的非确定字段（时间戳、耗时、峰值内存、宿主机名），强制要求**所有离散字段（主键、行数、去重计数、四态/删失分类、原因码、折归属、顺序、掩码）100% 精确相等**，同时对**所有连续浮点字段按 `atol=1e-10, rtol=1e-10` 校验并输出全局最大绝对差与最大相对差**，消除跨 OS `libm`（`arm64 / x86_64`）1–4 ULP 误报，同时拦住真实数值漂移。

5. **硬约束 5 · 明确 `FILL_BRIDGE_G0` 边界与锁域测试隔离**
   - 将 **E01 数据与路径对账** 与 **`FILL_BRIDGE_G0` 成交桥专项签收** 物理拆账：E01 数据桥通过不自动等同于 `FILL_BRIDGE_G0` 签收；未获独立 `FILL_BRIDGE_G0` 签收（须记录代码、数据、费用、测试与适用范围指纹，任一变更须重验）前，下游仅允许申请 `A30` 纯行情，禁止启动 `A31–A35` 与 `V41`。
   - `FILL_BRIDGE_G0` 核查范围包括：`e08_backtest/core_v1/` 适用全套 17 项单测、真实策略逐笔对拍、下一合法可成交开盘价、同棒双触保守/乐观两界（`labels.py:_resolve_dual_touch_subbar` 完整子线校验）、主力换月旧约结算、平今/今昨仓逐腿核算与 `0t/1t/2t` 费用对拍（**必查 `data_guard.py:257-264` 在预置主档存在时 `slippage_ticks=0` 仍返回 1t 主档的既有行为**，确保 `0t` 仅由逐腿手续费独算且不把往返预设对半拆给两腿或重复扣费）。
   - 若现有 `core_v1` 或旧对拍测试夹具试图读取锁域数据（`>= 2024` / `2025+` / `T5` / `au,ag`），**必须立刻中止并登记阻断清单**，仅可用隔离等价夹具做工程诊断，严禁伪报原测试套件 PASS 或擅自读锁域。

### 3　三步递进施工与阶段停靠点

在 `work/e01_data_bridge_v1/` 先锁定 `PROTOCOL.json`、`AUTHORIZATION.md`、`INPUT_MANIFEST.json`、`EXPOSURE.json`、`PROTECTED_BEFORE.json` 与 `ATTEMPT_LEDGER.jsonl`，再严格按本次批准的步骤推进：

| 步骤 | 允许操作与核验重点 | 必须交付与失败去向 |
|---|---|---|
| **Step 1 · 清单、键头与隔离方案** | 零 OHLC 数值读取、零 2024 行读取、零 `I/M` 键读取。仅扫描 D 域 10 品种允许文件清单、Parquet schema/row-group 统计、`.npz` ZIP 头部与键布局、旧测试夹具域依赖扫描、资源初步估算 | `source_manifest.json`、`PRELOAD_ISOLATION_PLAN.md`、`fill_bridge_test_domain_audit.json`、`BUDGET.json`。若 `.npz` 行交错无法切片隔离或旧单测碰锁域，**必须停在本步并交出受控拆分/隔离方案**，不得自行进 Step 2 |
| **Step 2 · 单源单段试点与哨兵验真** | 仅在 Step 1 获批且本步获签后执行。仅取 D 白名单首个具备完整前缀的品种（不看策略效果），每源跑一段：5 项哨兵拒绝测试、`data_access_log.jsonl` 验真、单段 `event_uid ↔ segment_key + bar_idx + signal_close + side ↔ ohlc_w128_sha16` 找回、双预热单段对拍、`OBS-01` 有理数边界、`OBS-02` 跨架构对拍、单段吞吐计时外推 | `sentinel_probe_results.json`、`data_access_log.jsonl`、`pilot_parity_report.json`、`boundary_rational_audit.json`、`runtime_extrapolation.json`。任一哨兵未拒、读入 `>= 1704067200` 或 `I/M`、单段对不上键或窗口指纹即记 **`INVALID`** 并停机 |
| **Step 3 · 获批 D 域全量路径与时序对账** | 仅在 Step 2 验收通过且本步获签后执行。D 域 10 品种 `< 1704067200` 全量旧事件键/成本/`ATR14`/净推进/去重计数对账、逐棒首达路径与退出后路径补提（不重算 `W1/S/T`）、独立全棒 `U`（`60m` 及获批周期）索引生成、双预热 `ATR60/ATR240/MA300/MA600` 覆盖率表、逐行 `fold_proof.json` 与 `path_proof.json`、以及获批范围内的 `FILL_BRIDGE_G0` 核验 | `endpoint_index`、`path_proof.json`、`fold_proof.json`、`coverage.json`、`capacity.json`、`exclusions.json`、`fill_bridge_g0_audit.json`、`checks.json`、`results.json`、`REPORT.md`、`ARTIFACT_MANIFEST.json`。漏配、换月错、时区错或未分类差异记 **`INVALID`**；无重合样本或覆盖不足记 **`HOLD`** |

### 4　交付、数据出域红线与停机

- **本地沙盒留存**：完整代码、测试、协议、日志、对账表与脚本生成的 `REPORT.md` 均保存在 `work/e01_data_bridge_v1/`，并核验 `PROTECTED_BEFORE/AFTER/RECONCILE.json` 确认受保护文件与全局账本零改动。
- **云端复验包脱敏红线（`E01_REVIEW.zip`）**：**严禁将任何真实行情、原始 OHLC/子线数组、NPZ/Parquet 原文件或真实缓存切片打入 `E01_REVIEW.zip`！** 复验包仅包含去标识适配器源码、单测、合成/哨兵夹具、`PROTOCOL.json`、`source_manifest.json`（仅结构/哈希/计数，无行情数据）、`PRELOAD_ISOLATION_PLAN.md`、`data_access_log.jsonl`、`sentinel_probe_results.json`、`coverage.json`、`exclusions.json`、`boundary_rational_audit.json`（仅相对比值/残差与合成复现用例）、`fill_bridge_g0_audit.json`、`checks.json`、`results.json`、`BUDGET.json`、`REPORT.md` 与 `ARTIFACT_MANIFEST.json`（不含包自身、无个人绝对路径、无密钥、无符号链接）。
- **最高允许结论**：按获批阶段最高报 `E01_STEP1_READY` / `E01_PILOT_PASS` / `E01_DATA_BRIDGE_PASS`（附 `CALIBRATION_NOT_RUN / PENDING_INDEPENDENT_REVIEW`），`FILL_BRIDGE_G0` 另列 `PENDING_INDEPENDENT_REVIEW` 或 `NOT_RUN`。**不得宣称 E02 已获批或真实校准通过。交付即停，等待 Gemini 独立验收。**
