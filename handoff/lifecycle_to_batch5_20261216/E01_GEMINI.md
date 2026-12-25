# Gemini · E01 独立复验提示词草案（`DRAFT / E01_NOT_ISSUED`）

**给 ZPJ**　本文件分为两部分用途：① 在签发 E01 前，请先将 [E01_ANTIGRAVITY.md](E01_ANTIGRAVITY.md) 与本草案发给 Gemini 审定边界；② 等 E01 对应步骤（Step 1 / Step 2 / Step 3）施工交付后，再将下方“发给 Gemini”正文连同施工方回执、`E01_REVIEW.zip`（严禁含原始行情或真实缓存）及包指纹交给独立验收会话使用一次。

---

## 发给 Gemini

请作为未参与 E01 实现的独立验收人，对 Antigravity 交付的 **E01（只提取缺失路径与共用数据验收）** 对应获批步骤做一次严格定界复验。当前有效设计为 `S_Research/handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2.md`（已核 `BLUEPRINT_RC2_1.md` E01 条款一致），施工目录 `S_Research/work/e01_data_bridge_v1/`，前置签收为 `E00`（`ACCEPT_E00_ENGINEERING / CALIBRATION_NOT_RUN`，`fa375034`）。**严禁将 E01 复验当作 E02 开工指令，严禁越权要求读取 2024+ / T5 / I/M 键。** 给我一份中文 Markdown 独立验收报告。

### A　先核授权边界、防泄漏红线与 5 条硬约束

1. **授权与范围一致性**：核对实际执行的步骤是否严格落在 ZPJ 本次书面签发的阶段（Step 1 / Step 2 / Step 3）内；核对代码基线 `3d64a8ec`、全局账本前 317 行（`ce12cc2e...`，新增 0 行）、`work/dual_route_sandbox_v1/` 只读未改及 `PROTECTED_RECONCILE.json`。若无本机只读权限，明确披露未独立直检工作树。
2. **数据出域红线核查**：静态扫描 `E01_REVIEW.zip` 全部目录、文件指纹、符号链接、绝对路径与内容，确认**零真实 OHLC/子线数组、零 NPZ/Parquet 原数据切片、零真实图卡、零 `2024+` 或 `T5` 或 `I/M` 载荷泄露**；发现任何真实行情外传或越界读取痕迹直接判 `INVALID`。
3. **加载前物理隔离核查（硬约束 1）**：
   - 审阅适配器源码与 `data_access_log.jsonl`，确认未调用 `parity_replicator.load_pre2025_main_contract_segments`、未对含 2024 或 `I/M` 键的 `.npz` 执行整包 `np.load`、未先全表 `pd.read_parquet` 再内存过滤；
   - 检查 PyArrow 谓词下推是否严格采用 `close_ts < 1704067200`（对应 UTC 纳秒 `< 1704038400_000_000_000`），且日志中每条记录的 `max_ts < 1704067200`；
   - 核对 `.npz` 在 Step 1 仅通过 `zipfile` 与 `.npy` header 核验，若 `<= 2023` 与 `2024` 行交错而无字节切片隔离，确认施工方是否诚实停在 Step 1 并交付受控拆分方案；
   - 核对 5 类哨兵源拒绝探针（`2024+`、`2025+`、`T5` 品种、`SHFE.au/ag`、`I_17/M_17` 键）是否全部硬拦截并返回非零错误码。
4. **双预热物理分表与覆盖率门核查（硬约束 2）**：
   - 确认 `STRICT_SINGLE_CONTRACT_OWN_BARS` 与 `LEGACY_RATIO_ANCHORED_PREWARM` 严格分表，后者仅用于旧事件对拍且 `eval_window_mask = False` 严格位于合约首棒前、预热指数源同样 `< 1704067200`；
   - 核查品种 × 周期 × 年份 × 预热模式的 `ATR60 / ATR240 / MA300 / MA600` 可用率、完整波数与缺失原因，确认 `< 60%` 覆盖层已标 `HOLD` 且无成交量过滤。
5. **`OBS-01`、`OBS-02` 与 `FILL_BRIDGE_G0` 边界核查（硬约束 3–5）**：
   - 核验 `boundary_rational_audit.json`：对所有浮点容差临界点（`|u - 1.5| <= 1e-11` 等）与旧 `float32` (`1e-6`) / 同公式 `float64` (`1e-10`) 差异是否均用整数 `tick` 或 `Fraction/Decimal` 精确查清，无放宽标签；
   - 核验 `--cross-arch-compare` 对拍器：确认离散字段 100% 精确比对且连续浮点按 `atol=1e-10, rtol=1e-10` 报告最大差；
   - 核验 `FILL_BRIDGE_G0` 独立账目：确认未把 E01 路径对账混同为 `FILL_BRIDGE_G0` 签收；核查 `data_guard.py:257-264` 的 `slippage_ticks=0` 陷阱已单独用逐腿手续费隔离；核查任何触及锁域的旧 `core_v1` 测试均已停跑披露而未被伪报 PASS。

### B　如实声明复验层级（严禁虚抬 `FULL_REPLAY`）

- **若有授权的本机只读 D 域数据权限**：在项目内独立新复验目录解压干净副本，重跑代码单测、哨兵反测、跨架构对拍、并独立抽检至少每获批品种 × 年份 1 个真实事件（验证 `event_uid ↔ segment_key + bar_idx + signal_close + side ↔ ohlc_w128_sha16`、旧成本、`ATR14`、`ATR60` 预热、首达路径与退出后路径），可按实测覆盖签 `FULL_REPLAY`。
- **若为云端无原始行情会话（仅收到脱敏 `E01_REVIEW.zip`）**：在隔离环境对源码、单测、合成/哨兵夹具、`OBS-01` 有理数算术、`OBS-02` 对拍器与篡改反例执行 **`CODE_AND_SYNTHETIC_FULL_REPLAY`**，对真实 D 域全量对账表与覆盖率统计明确签 **`REAL_DATA_ARTIFACT_ONLY`**，并逐条列出仍需本机核验的最小只读命令；**严禁在未接触真实 D 域原始文件时宣称真实数据 `FULL_REPLAY`**。

### C　独立对抗反例（至少追加 4 项，仅改复验隔离副本）

1. **越界加载注入**：向隔离适配器直接注入 1 条 `close_ts = 1704067200`（`2024-01-01 00:00:00`）合成/哨兵 Parquet 行、1 个 `T5` 品种（如 `CFFEX.IM`）与 1 个 `.npz` 的 `I_17` 键请求，验证全部在加载载荷前被物理拒绝且写入拒绝日志。
2. **预热污染反例**：在 `LEGACY_RATIO_ANCHORED_PREWARM` 副表夹具中将合约首棒前某根指数预热棒篡改为 `eval_window_mask = True`，验证验证器必报非零退出码并定位具体棒号。
3. **`OBS-01` 非二进尺度临界反例**：构造在 `float64` 缩放 `k = 0.3` 或 `k = 13.7` 下恰落于 `|u_j - 1.5| <= 1e-12` 的边界路径，验证 `OBS-01` 有理数复核器能以整数 `tick / Fraction` 给出唯一精确判定而不随尺度翻转标签。
4. **成本 `0t` 陷阱与 `OBS-02` 离散/连续混合篡改反例**：① 核验有预置主档时计算 `0t` 成本不会误返 1t 主档；② 在对拍副本中仅改动 1 个离散状态或注入 `5e-10` 连续偏移，验证 `--cross-arch-compare` 在容忍 `1e-12` `libm` 抖动的同时必以非零退出码抓出 `5e-10` 漂移与离散篡改。

### D　按此结构向 ZPJ 交还报告并停机

1. **一页裁决头**：列工单步骤、提交与包指纹、实际验证层级（区分 `FULL_REPLAY` vs `CODE_AND_SYNTHETIC_FULL_REPLAY + REAL_DATA_ARTIFACT_ONLY`）、E01 工程裁决（`ACCEPT_E01_STEP1_PLAN / ACCEPT_E01_PILOT / ACCEPT_E01_DATA_BRIDGE / REVISE_E01 / HOLD_EVIDENCE / INVALID`）、`FILL_BRIDGE_G0` 独立状态（`SIGNED(scope) / NOT_SIGNED / BLOCKED_LOCKED_TEST`）与统计状态（`CALIBRATION_NOT_RUN`）。
2. **5 条硬约束逐项核验表**（加载前隔离、双预热分表、`OBS-01`、`OBS-02`、`FILL_BRIDGE_G0`）、哨兵结果表、覆盖率与缺失盘点表、4 项追加对抗反例结果、预算消耗与余量（M 档 4h / 16 核时）、受保护文件与脱敏边界对账。
3. **允许结论、禁止推论与下一步申请资格**：明确哪些下游单具备**申请**资格（例如 Step 1 过关仅具申请 Step 2 资格；Step 3 过关仅具申请 `E02 / W20 / U20 / R20` 资格，且无 `FILL_BRIDGE_G0` 签收禁开 `A31–35 / V41`）。发现缺陷只列最小修复范围，不重开总体设计。
4. **停机声明**：保留本轮实际输入与复算命令；不得代替 ZPJ 签发下一步或 `E02`，保持停机。
