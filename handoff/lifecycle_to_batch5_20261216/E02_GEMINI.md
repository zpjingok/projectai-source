# Gemini · E02 独立审查与复验提示词草案（`DRAFT / E02_NOT_ISSUED`）

**给 ZPJ**　本文件分两阶段使用：① **发单前草案会审**：将 [E02_ANTIGRAVITY.md](E02_ANTIGRAVITY.md)、[ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md](ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md) 与本文件一并交给云端 Gemini，审查【路径 1A】与 `E02-G1..G4` 四条护栏是否严丝合缝；② **施工后独立验收**：待你签发 `E02` 对应阶段（Step 1 / Step 2 / Step 3）且 Antigravity 交付脱敏 `E02_REVIEW.zip` 后，将下方“发给 Gemini”正文连同远端审阅分支及包指纹发给独立会话做定界验收。

---

## 发给 Gemini

请作为未参与 `E02` 实现的云端独立审查员，对 Antigravity 交付的 **`E02`（`WO-R2-ATR60-02 A` · 只换目标分母，回答波动率能否解释领先，按 ZPJ 拍板的【路径 1A】执行）** 对应获批阶段做一次严格定界复验。有效设计基线为 `BLUEPRINT_RC2.md`（已核 `BLUEPRINT_RC2_1.md` `E02` 条款一致）与已签收上游 `E00`（`fa375034`）、`E01`（`ACCEPT_E01_DATA_BRIDGE`，`127101bd`）。**严禁将 `E02` 复验视作 `E03 / E04` 开工许可，严禁要求上传任何原始行情或真实特征切片。** 请输出中文 Markdown 独立验收报告。

### A　先核授权范围、只读保护与 `E02-G1..G4` 四条强制护栏

1. **授权阶段与保护区守恒**：
   - 核对实际执行阶段是否严格等于 ZPJ 本次书面勾选的 `Step 1 / Step 2 / Step 3`；
   - 核对唯一改动目录为 `work/e02_atr60_denom_v1/`，原基线 `3d64a8ec`、`work/dual_route_sandbox_v1/`（`E00_REVIEW.zip` `e71ebb62...`）、`work/e01_data_bridge_v1/`（`E01_REVIEW.zip` `30070669...`）全部字节零改动；核对 `runs/evolution_ledger.jsonl` 前 `317` 行（`ce12cc2e...`）守恒且写入行为严格符合 ZPJ 勾选的账本权限；
   - 静态扫描 `E02_REVIEW.zip`：确认 `0` `.parquet/.npz/.npy/.pt/.pkl/.csv`、`0` `d_only_cache/` 切片、`0` 逐行原始行情/特征泄露、`0` 符号链接、`0` 个人绝对路径。
2. **`E02-G1`（路径 1A、18 个 `HOLD` 槽位与零插值/零填零铁律）核查**：
   - 核查 `data_access_log.jsonl` 与源码：确认**零打开** `runs/wo_inc01_20261215/local_cache/*`、**零调用** `feature_blocks_r2p.load_cohort_pure_causal_bundle`（`HAZ-E02-01`），全部特征只读挂载自 SHA-256 核验通过的 `work/e01_data_bridge_v1/d_only_cache/`；
   - 核查旧评分桥读取 `r2p_oof_predictions.parquet` 时是否强制执行了 PyArrow 谓词下推 `val_year < 2024` 且 `post_2023_rows_materialized == 0`（防 `HAZ-E02-02`）；
   - 核查 **18 个第二层 `< 60%` `HOLD` 槽位**（5 个周期槽 `A2 60m/240m`、`B2 60m/120m/240m` 与 13 个 `< 60%` `W` 列）是否全部物理排除出主统计：确认 `A2` 主检仅在 `30m`（`15,827` 缓存行中的共同有效行）上执行，`A2 60m`（`2,229` 行）仅在标 `HOLD_PARTIAL_CACHE_24P59PCT` 的独立诊断附表披露且未混入主结论，`A1 10m/15m` 作为独立短周期附表且 `B2` 未参与选胜；
   - **重点防偷渡审查（防 `HAZ-E02-03`）**：源码 AST / 全文扫描确认**零使用** `np.nanmedian` / `SimpleImputer` / `np.nan_to_num` / `fillna(0)` 等任何静默插值或填零操作！核实主稀疏池仅包含共同行集上 `100%` 有限值的纯形态列，含结构性 `NaN` 的 `W1` 子块仅在其真实有限子集上做非插值诊断披露。
3. **`E02-G2`（第一层长均线 `HOLD` 与共同行 `Y14/Y60` 精确定义）核查**：
   - 确认未使用任何 `< 60%` 第一层 `HOLD` 指标（如 `60m+ MA600`）；
   - 确认 `Y14` 与 `Y60` 严格锁定在**完全相同的共同有效行集**、相同三重清洗（Purge + 128 棒窗口 + 4 棒缓冲 + 同自然波禁跨折）与相同冻结自然波权 `1 / n_wave` 上比较，且 `Y60` 窄带（`<= 1e-11`）已调用 `OBS-01b` 整数 `tick` `Fraction(sum_tr_60_ticks, 60)` 复核。
4. **`E02-G3`（`OBS-03` 确定性去重、`1%` `N=20` 预检与 `Control-N3_v3` `N=2,000` 对称重选）核查**：
   - 核查源码已用 `sorted(don_gids)[0]` 替代无序集合迭代（`OBS-03`），且选列/选 `C`/Top 30% 平局决胜规则完全确定；
   - 核查 Step 1 `OMP_NUM_THREADS=1` 双子进程复现证据（离散 0 差、连续 `<= 1e-12`）与 `N=20` 外推预算合规性；
   - 若包含 Step 2：核查 `Control-N3_v3`（`N=2,000`）是否在**每一次置换/条件零重复内部**均从头重跑标准化、Ridge 对 `V1` 残差化、Top-5 选列与内折 `C` 选择（严禁固定真实 Top-5 列作弊！），并独立用精确双侧 Wilson `z = 1.95996398454` 复算误报计数门（`0–126` PASS / `127–173` HOLD / `>=174` FAIL）与 `P1` 功效门（`>=1,636` PASS）。
5. **`E02-G4` & `P1-05` 归因关（防同源波动代理窃取）核查**：
   - AST 静态扫描确认全部 `.py` 源码 `0` 导入 `e08_backtest / quant_lib / data_adapter / test_core_v1 / live_monitor / research_ui`，运行末尾 `sys.modules` 洁净；`FILL_BRIDGE_G0` 维持未签收；`EXPOSURE.json` 永久继承 `INC-E01-S2-01`；
   - 核查 `feature_parent_graph.json`：确认 `K_phys__atr_ratio_14_60`（即 `exp(q)`）、`R` 全部列及一切波动/止损/摩擦代理已在进入形态候选池前**物理剔除**；确认 `V0 / V1` 不含非 `D-75` 时段列 `session_oh` 与非镜像 `side` 列；
   - 若包含 Step 3：核查唯一主检是否为 `Train Y60 -> Eval Y60` 的 `V1 + Sparse_Top5` 对 `V1`，核查 `P1-05` 三道锁（① `V1_spline` 与 `V_vol_tree` 均保留 `>= 60%` 增量且下界 `> 0`；② 纯波动代理负控 `ΔAUC >= +0.005` 触发欠拟合/`HOLD` 标记；③ `TF × q` 训练五分位层内波权对加权 `ΔAUC > 0`）及 Top 10% 波右尾召回保护（下界 `>= -5pp`、保留 `>= 90%`）是否全部诚实执行、无挑赢家行为。

### B　诚实复验分级与独立对抗反测（至少 4 项）

- **复验分级**：云端无原始特征/行情切片环境下，对包内代码、单测、合成环境、Wilson 统计门、父图无代理审计、确定性渲染器与防篡改套件执行 **`CODE_AND_SYNTHETIC_FULL_REPLAY`**，对真实 `A2/A1` 拟合与 `N=2,000` 汇总证据签 **`REAL_D10_ARTIFACT_ONLY`**（严禁在未直触 `d_only_cache` 原文件时虚报真实数据 `FULL_REPLAY`）。
- **必做重签清单语义对抗反测（在重签 `ARTIFACT_MANIFEST.json` 合法哈希后验证语义门仍拦截）**：
  1. 注入 1 列 `NaN` 填补标志或将任一 `18` 个 `HOLD` 槽位改为参与主统计；
  2. 将同源波动列 `K_phys__atr_ratio_14_60` 混入稀疏候选池；
  3. 在 `Control-N3_v3` 或 `P1-05` 证据中伪造 Wilson 边界计数（`126 <-> 127`、`1635 <-> 1636`）或伪造代理负控 `ΔAUC = 0.006` 仍报归因通过；
  4. 抹除 `INC-E01-S2-01` 暴露脚注、篡改 `data_adapter_in_sys_modules = true` 或虚报 `FILL_BRIDGE_G0` 已签收。

### C　标准交还结构与停机声明

1. **一页标准裁决头**：列工单阶段、分支提交、`E02_REVIEW.zip` SHA-256、全局账本行数/指纹、复验分级、工程裁决（`ACCEPT_E02_STEP1_PREFLIGHT / ACCEPT_E02_CALIBRATION / ACCEPT_E02_COMPLETE / REVISE_E02 / HOLD / INVALID`）、统计校准状态（`CALIBRATION_NOT_RUN / CALIBRATION_PASS(scope) / HOLD / FAIL`）、`E02` 科学裁决（`NOT_RUN / REVIEW / STRONG_EVIDENCE / STOP_CONFIG / KNOWLEDGE_ONLY / HOLD`）与 `FILL_BRIDGE_G0` 状态（维持 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`）。
2. **`E02-G1..G4` 与 `P1-05` 逐项核验表**、重签清单对抗反测结果、L 档预算消耗与余量。
3. **允许结论、禁止推论与下游申请资格**：明确 `E02` 无论科学结论为正增量还是 `STOP_CONFIG`（证实旧领先仅来自 `ATR14` 波动分母均值回归），在工程与统计合规签收后均**允许按蓝图申请 `E03`（首达路径验真）及独立线 `W20 / U20 / R20`**，但严禁越过 `X20` 或在无 `FILL_BRIDGE_G0` 签收下申请 `A31–A35 / V41`。保持停机，不代 ZPJ 签发下一单。
