# Antigravity · E02 单张施工令草案（`DRAFT / E02_NOT_ISSUED / NO_EXECUTION_AUTHORITY`）

**给 ZPJ**　本文件为 `E02`（`WO-R2-ATR60-02 A` · 只换目标分母，检验波动率之外是否存在慢尺度净推进形态增量）施工令草案，已严格嵌入你拍板的 **【路径 1A】**（只读复用 `d_only_cache`、零重抽、零插值、零填零）与 Gemini `E01` 终验固化的 **`E02-G1 / E02-G2 / E02-G3 / E02-G4` 四条强制护栏**。须先交云端 Gemini 独立审定草案边界，再由你书面勾选批准执行的阶段（建议**先单签 `Step 1` 算力/复现预检与盲 `Y` 列父图锁定**，或勾选 `Step 1 + Step 2` 统计校准，过门后再放行 `Step 3` 外折揭盲），发送给本机施工会话后方可生效。文件存在不构成开工授权。

---

## 发给 Antigravity

我以 ZPJ 身份确认 `E00`（`ACCEPT_E00_ENGINEERING`，`fa375034`）与 `E01`（`ACCEPT_E01_DATA_BRIDGE`，`127101bdb9be88e1a424e7606f66df974eb6654c`，`E01_REVIEW.zip` SHA-256 `30070669e0eadc3c0caf5fd97f67b68877ecbf869fb14dcfd411a808eeed0111`）均已正式签收封板。依据 `LC5-RC2`（[BLUEPRINT_RC2.md](BLUEPRINT_RC2.md) 第 01–05 `E02`、10–13 节，已核 [BLUEPRINT_RC2_1.md](BLUEPRINT_RC2_1.md) `E02` 条款零变动），**仅授权你在本机按【路径 1A】执行 `E02` 下本次书面勾选的阶段：`[ ] Step 1 / [ ] Step 2 / [ ] Step 3`**（全局试验账本写入权限：`[ ] 保持 runs/evolution_ledger.jsonl 317 行只读，仅写沙盒 ATTEMPT_LEDGER.jsonl` / `[ ] 授权按 §12.2 第 4 步单写追加预注册科学试次`），单次有效，到点即封包停机交 Gemini 独立复验。严禁自行进入未勾选阶段或启动 `E03 / E04 / W20 / U20`。

### 1　基线、唯一可写范围、允许输入白名单与 L 档预算

- **基线与只读上游**：
  - 原代码基线 `codex/stop-r2p1-closure-archive` @ `3d64a8eccf6dbdfad169c245aec92fabe2cb5b93`；
  - `E00` 只读沙盒 `work/dual_route_sandbox_v1/`（`E00_REVIEW.zip` `e71ebb627637593a1d53890cc6412efba098e8030f497fe70553c1b839c6fa77`）；
  - `E01` 只读沙盒 `work/e01_data_bridge_v1/`（`E01_REVIEW.zip` `30070669e0eadc3c0caf5fd97f67b68877ecbf869fb14dcfd411a808eeed0111`）；
  - 全局账本 `runs/evolution_ledger.jsonl` 只读前缀 `317` 行 / 最高 `trial_id = 408` / SHA-256 `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563`。开工前先写 `PROTECTED_BEFORE.json` 并校验上述指纹。
- **唯一可写目录**：新目录 `work/e02_atr60_denom_v1/`（所有源码、单测、校准种子账、预测流、审计 JSON、临时目录 `tmp/`、报告与脱敏复验包 `E02_REVIEW.zip` 均置于其内）。**严禁修改** `work/dual_route_sandbox_v1/`、`work/e01_data_bridge_v1/`、`quant_lib/`、`e08_backtest/`、`runs/wo_inc01_20261215/`、`runs/wo_r2_parsimony_20261215/` 或任何受保护文件。
- **唯一允许读取的数据输入白名单（D 域 `< 1704067200`，零重开混合 `local_cache`）**：
  1. `work/e01_data_bridge_v1/d_only_cache/Cohort_W2_A2_SB1_MainTF_{meta_D_only.parquet,features_D_only.npz}` 及 `w2b_v2_strict_outcomes_A2_D_only.parquet`（开机先核对与 `E01` 封板一致的 SHA-256）；
  2. `work/e01_data_bridge_v1/d_only_cache/Cohort_W2_A1_SB1_ShortTF_{meta_D_only.parquet,features_D_only.npz}` 及 `w2b_v2_strict_outcomes_A1_D_only.parquet`（开机先核 SHA-256）；
  3. `work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet`（提供 `E01` 已验真的 `STRICT` 棒序索引、`has_atr60_strict` 与首达/对账映射；若需读取连续数值 `ATR60_strict` 与信号收盘 `C_t`，仅允许在 Step 1 从 `E01` 同版去依赖适配器对已登记 D10 `< 1704067200` 主力段做只读提取并固化 `d_only_a2_a1_atr60_join_sha256`，禁止重抽 `W1/S/T/K_phys`）；
  4. **旧评分桥唯一只读源（防 `HAZ-E02-02` 2024 泄漏硬门）**：`runs/wo_r2_parsimony_20261215/recompute_evidence_r2p/r2p_oof_predictions.parquet` 内含 `2024` 折行，读取时**必须**使用 PyArrow 谓词下推 `[("val_year", "<", 2024)]`（并二次硬断言联接后 `max(signal_close_ts) < 1704067200`、`post_2023_rows_materialized == 0`），严禁无谓词整表 `pd.read_parquet`！
  5. 静态成本表 `e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json` 与 `W1_SCHEMA` 纯常量文本（禁止导入旧包执行）。
- **硬禁止项**：
  - **严禁**打开 `runs/wo_inc01_20261215/local_cache/*` 任何混合文件，严禁调用 `feature_blocks_r2p.load_cohort_pure_causal_bundle`（`HAZ-E02-01`）；
  - **严禁**触碰 `>= 2024-01-01`（`A24` / `OOT_2025` / `Vault_2026`）、5 迁移品种 `T5`、`SHFE.au / SHFE.ag`、`strategy-research-v2/` 手绘样本、退役 `M3` 权重或 `I_* / M_* / B0` 键；
  - **严禁**重抽 `W1 / S / T / K_phys` 内部归一化、开 HTF、开聚类或新编码器、使用 `B2` 参与选胜、启动 `E03 / E04` 或伪造交易回测。
- **L 档资源预算（`BLUEPRINT_RC2.md` §11）**：全单上限 `12` 小时墙钟、`6` CPU 核、`72` CPU 核时、`16 GiB` 峰值内存、`30 GiB` 临时盘、`4 GiB` 本地保留产物、`0` GPU。施工方含校准与自测封包 **`<= 9.6` 小时墙钟、`<= 57.6` CPU 核时**（预留 `>= 20%` 给独立复验）。达到 80% 检查剩余工作，90% 起停止发新块仅封包。

---

### 2　四条不可豁免的强制前置护栏（`E02-G1` 至 `E02-G4`，任一违反直接记 `INVALID`）

1. **`E02-G1` · 【路径 1A】只读复用 `d_only_cache`、18 个 `HOLD` 槽位物理排除与零插值/零填零铁律**
   - **5 个旧 `w128` 周期级 `HOLD` 槽位物理排除出主统计**：
     - **`A2` 主检表**：仅在覆盖达标的 **`Cohort_W2_A2_SB1_MainTF` `30m`**（`15,827 / 17,378 = 91.07%` 覆盖，`R / S / T / K_phys` `0` 缺失）上执行正式统计校准与 `G1 / G2 / P1-05` 主裁决；
     - **`A2 60m` 诊断 `HOLD` 附表**：旧缓存已有的 `2,229` 行（覆盖率仅 `24.59% < 60%`）必须单独成表并显式打标 **`HOLD_PARTIAL_CACHE_24P59PCT`**，严禁与 `30m` 混池投票、严禁用于挽救或替代主结论；`A2 240m`（`0 / 2,520 = 0.00%`）如实登记 `HOLD_ZERO_W128_CACHE`；
     - **`A1` 短周期独立附表**：`Cohort_W2_A1_SB1_ShortTF` `10m + 15m`（`70,114 / 75,910 = 92.36%` 覆盖：`10m = 91.54%`、`15m = 93.54%`）按蓝图 §05 E02 作为独立短周期附表完整汇报，不与 `A2` 混池选胜；
     - **`B2` 不参与选胜**：`B2` 的 `60m (21.66%) / 120m (2.11%) / 240m (0.00%)` 维持 `HOLD` 登记，本单不跑 `B2` 选模。
   - **13 个 `< 60%` `W` 矩阵高缺失列物理剔除（标 `HOLD`）且全局严禁静默插值/填零（防 `HAZ-E02-03`）**：
     - **严禁**复刻 `parsimony_models_r2p.py:276-279` 的静默中位数填补（`np.where(np.isnan(X), med, X)`）或 `np.nan_to_num(0)`！
     - `E01` 查明的 13 个有效率 `< 60%` 的 `W` 列（含 `A1` `W[:,43], W[:,56]` 与 `A2` `W[:,43], W[:,56]` 等）一律物理锁定为 `HOLD_LT60PCT_VALID` 剔除出候选池；
     - 为同时满足蓝图 §05 E02 **“每次保持同一行集、权重、折和可用时刻”** 与 **`0` 插值、`0` 填零** 铁律，Step 1 必须在盲 `Y` 状态下将剩余形态列显式划分为两级并锁定父图：
       1. **主候选池（100% 有限值零缺失列）**：`K_phys`（剔除 `V1` 同源列后）、`S_compact_16D`（16 列，`0 NaN`）、`T_compact_14D`（14 列，`0 NaN`）及 `W1` 中 `100%` 有限值的 `155` 列——在共同有效行集上天然 `0 NaN`、`0` 插值、全臂行集 100% 恒等；
       2. **结构缺省诊断列（有效率 `60%–99.9%` 的其余 `37` 个 `W1` 子特征，如未形成谷底/子波时的结构性 `NaN`）**：严禁做数值填补；在 10 块诊断（`W1_block_a_subwave / c_rail / d_fan`）中仅允许在其各自真实有限子集上单独报告有限行覆盖率与子集诊断增量（若某块整块完全有限行 `< 60%` 则该块标 `HOLD_PARTIAL_FINITE_BLOCK`），绝不静默填值混入主稀疏池。

2. **`E02-G2` · 第一层长均线 `HOLD` 硬约束与 `Y14 / Y60` 共同有效行对齐**
   - `STRICT_SINGLE_CONTRACT_OWN_BARS` 主口径下，`60m/120m/240m` 的 `MA600/dMA600`、`120m` 的 `MA300/dMA300` 及 `240m` 的 `ATR240/MA300` 覆盖 `< 60%` 均维持 `HOLD`，本单严禁引用上述 `HOLD` 指标作门限或分母。
   - **双目标定义（严格同一共同行集 `FILLED` 且 `ATR14_signal > 0` 且 `ATR60_strict > 0`，`< 1704067200`）**：
     - `Y14 = 1{ (MFE_price_H32 - cost_2t_price) / ATR14_signal >= 1.5 }`
     - `Y60 = 1{ (MFE_price_H32 - cost_2t_price) / ATR60_strict >= 1.5 }`
     - 凡任一事件落入 `|(MFE_price_H32 - cost_2t_price) / ATR60_strict - 1.5| <= 1e-11` 极窄带，**必须**调用 `E01` 已固化的 `OBS-01b` 精确整数 `tick` `Fraction(sum_tr_60_ticks, 60)` 裁定真值，严禁放宽阈值。

3. **`E02-G3` · `OBS-03` 确定性平局决胜、`NumPy/BLAS` `1%`（`N=20`）测速预检与单线程跨进程复现门**
   - **固化 `OBS-03` 确定性**：`E00` 沙盒保持原样只读不动；`E02` 校准器实现 `Control-N3_v3` 供体匹配时，必须以 `sorted(don_gids)[0]` 字典序替代无序 `next(iter(don_gids))`；内折稀疏选列平局按**完整列名 ASCII 升序**决胜（§05 E02），内折 `C` 网格（`0.003, 0.01, 0.03, 0.1, 0.3, 1.0`）波权 Brier 平局取**较小 `C`**（§4.1），排序 Top 30% 平局按 `event_uid` 升序决胜（§4.2）。
   - **Step 1 强制 `1%`（`N=20`）预检**：在启动任何 `N=2,000` 正式校准前，必须先在 `work/e02_atr60_denom_v1/` 构建 `NumPy / Accelerate BLAS` 批量向量化 IRLS / Ridge / 置换引擎，在 `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1` 下实跑：
     1. 合成 `500 波/年 × 8 年 × 10 品种` 与真实 `A2 30m` `v3B` 的 **`1%`（`N=20`）完整内折重选计时**，按最慢单环境外推 `N=2,000` 总核时与墙钟（外加 `+25%` 余量，§11）；
     2. **双独立子进程跨进程确定性复现实验**：用相同固定种子根 `20261216` 启动 2 个全新 Python 子进程各跑 `N=5` 完整重选，验证离散选列/计数 `100%` 完全相等、连续分数最大绝对差 `<= 1e-12`（且通过 `OBS-02` `--cross-arch-compare` `atol=1e-10`）；
     3. 若外推总核时 `> 57.6` 核时或墙钟 `> 9.6` 小时（`6` 核并行下），或跨进程出现任何非确定性漂移，**必须立刻停在 Step 1 汇报，严禁强跑 `N=2,000`**。

4. **`E02-G4` · 零旧包导入、`FILL_BRIDGE_G0` 持续冻结与 `INC-E01-S2-01` 永久台账继承**
   - `work/e02_atr60_denom_v1/` 内全部源码严禁导入 `e08_backtest`、`quant_lib`、`data_adapter`、`test_core_v1`、`live_monitor` 或 `research_ui`（允许使用 Python 标准库 + `numpy / scipy / pandas / pyarrow / scikit-learn`），进程结束前硬断言 `sys.modules` 零上述禁区包并写入审计 JSON。
   - `FILL_BRIDGE_G0` 维持 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`（本单为特征/分母统计归因单，不涉及逐笔成交桥签收，严禁声称解锁 `A31–A35 / V41`）。
   - 在 `EXPOSURE.json` 与 `REPORT.md` 中永久保留 `INC-E01-S2-01` 历史暴露脚注（标注 `e02_new_locked_domain_exposure: false`）。

---

### 3　`E02` 科学实验协议与 `P1-05` 归因门（严格对齐 `BLUEPRINT_RC2.md` §3.3、§4.1–4.3、§05 E02）

1. **外折切分、三重清洗（Purge + Embargo）与固定波权**：
   - 外折验证年 `v in {2020, 2021, 2022, 2023}`，训练折为 `2016 .. v-1`（内折从 `2018` 起逐年向前至 `v-1`）；
   - 严格剔除训练折中 `outcome_end_ts >= val_start_ts`、`e1_exit_ts >= val_start_ts`、与验证折共享 `natural_wave_id`、或落入同合约验证首窗前 `128` 棒输入前缀 + `4` 棒缓冲（及旧 `w128` 派生预热起点）的跨界样本，逐折输出 `fold_purge_proof.json`；
   - 主表波权固定为共同有效计分母池内的 `w_i = 1 / n_wave`（筛选后不反复重置）；同步附报事件等权、每波首个合格信号、每波一票敏感性表（§4.1）。

2. **基线 `V0 / V1` 与严格去同源代理的稀疏形态池（§3.3.7 & §05 E02）**：
   - `b = log(ATR60_strict / C_t)`，`q = log(ATR14_signal / ATR60_strict)`；
   - **`V0`**：周期哑变量（单周期 `A2 30m` 主表内常数项自动吸收；多周期 `A1 10m/15m` 含周期哑变量）、`b`、`q`、决策时刻已知原生止损几何（`native_sl_atr`、`use_half_atr_floor`）与决策时刻已知双跳摩擦比 `cost_2t_price / ATR60_strict`（严禁引入非 `D-75` 时钟时段列 `session_oh` 与非镜像方向列 `side`！）；
   - **`V1`**：在每个训练折（及内折）对连续控制量中心化标准化后，在 `V0` 基础上加入二次非线性项 `b^2, q^2, b*q`；
   - **稀疏形态臂 `V1 + Sparse_Top5`（防同源窃取铁律）**：
     - 候选池启用前，**必须物理删除一切与 `V1` 同源的波动尺度、止损、绝对价和摩擦代理列**（明确剔除 `R` 全部列、`K_phys__atr_ratio_14_60`［即 `exp(q)` 精确同源量！］及任何含原始 `ATR14/close` 或止损宽度的派生列，在 `feature_parent_graph.json` 逐列登记剔除依据）；
     - 在每个内折/训练折内，仅用训练集对每个合格有限形态列 `x_j` 用 `V1` 设计矩阵做标准化 Ridge 残差化得 `r_j`，按训练内波权绝对相关 `|corr_w(r_j, Y - p_V1)|` 降序选**最多 `5` 列**（平局按完整列名升序），外折仅重拟合训练变换与同一 `L2` 逻辑回归 `C` 网格（`0.003, 0.01, 0.03, 0.1, 0.3, 1.0`，内折波权 Brier 最小选 `C`，一次固定内折折外 logistic 概率校准）；
     - **对称重选硬约束**：在 `Control-N3_v3` 的每一次置换/条件零模拟（`N=2,000`）中，**必须从头完整重复**训练折标准化、Ridge 残差化、Top-5 选列、内折 `C` 选择与校准，严禁锁死真实标签选出的 Top-5 列跑伪零分布！

3. **四步科学比较矩阵与 `P1-05` 固定归因门（§05 E02）**：
   - **① 旧评分桥**：不重训 `WO-R2-PARSIMONY-01` 冻结折外预测（`< 2024` 下推），在同一共同行上同时评价 `Y14` 与 `Y60`，输出两题基率、`2×2` 标签迁移矩阵与波权 AUC 退化幅度（仅回答旧分数换考题后是否退化）。
   - **② 新 `2×2` 交叉评价**：新管线分别在 `Y14` 与 `Y60` 上独立走完选列与训练，固定各自折外预测分数交叉评价 `(Y14, Y60)` 四格，每格均报 `V0`、`V1`、`V1 + Sparse_Top5`。**全单唯一主检验**：仅取 **`训练 Y60 → 评价 Y60`** 上 `V1 + Sparse_Top5` 相对 `V1` 的配对增量（主门 `G1`：四年等权平均波权 `ΔAUC >= +0.010`，`20,000` 次 `品种×30日块` 与 `跨品种同步30日块` 双重整波重采样取更保守单侧 95% 下界 `> 0` 且 Holm 校正通过，`Brier` 不变差，`>= 3/4` 年同向，`品种×年×周期` 层内同向，剔除最大贡献品种保留 `>= 60%` 增量；同步核右尾保护：外折按自然波首个合格端点 `H32` 顺向最大位移 Top 10% 波召回差下界 `>= -5pp` 且点估计保留 `>= 90%`）。
   - **③ `P1-05` 固定归因关（防波动率欠拟合假阳性）**：
     - 保持同一行集、波权、折与内折选出的同一 `Sparse_Top5` 形态列，分别叠加在强波动基线 `V1_spline`（对 `b, q` 加训练内 `20/40/60/80` 分位线性折点 `max(0, x-k)`，多周期表含 `TF×折点`，重合折点先去重）与 `V_vol_tree`（固定浅树：深度 `3`、`100` 轮、叶最小 `50`、学习率 `0.05`、`L2=10`、种子 `17`，及同容量加形态版）之上：若 `V1` 主门过 `G1`，则 `V1_spline` 与 `V_vol_tree` 上的配对 `ΔAUC` **均须保留 `V1` 正增量的 `>= 60%` 且保守下界 `> 0`**；同时在 `TF × q` 训练五分位层内按正负对波权总量加权计算层内可比 `ΔAUC` 须为正；
     - **显式波动代理负控**：并列测试纯波动代理（`exp(q)`、`1{q < q20_train}`、`1{q > q80_train}`，多周期表加 `TF×q` 与 `TF×阈值`）相对 `V1`、`V1_spline`、`V_vol_tree` 的 `ΔAUC`——若纯代理对 `V1` 的 `ΔAUC >= +0.005` 标 `V1_UNDERFIT_FLAG`；若对强对照（`V1_spline` 或 `V_vol_tree`）仍出现 `ΔAUC >= +0.005`，则对应形态归因直接记 **`HOLD`**！
   - **④ 10 块诊断（仅解释来源，严禁事后挑块晋升）**：分别单块增补与留一去除 `K_phys`（去同源后）、`S_compact_16D`、`T_compact_14D` 及 `W1` 七子块（其中含结构性 `NaN` 的子块按 `E02-G1` 严格在其真实有限行子集上单独汇报覆盖率与诊断值，零填补），附可靠性十档校准（`G2`）、Top 30% 与右尾追踪。

---

### 4　三步递进施工、停靠点与脱敏交付红线

| 阶段 | 允许操作与硬门禁 | 必须交付与停靠规则 |
|---|---|---|
| **Step 1 · 盲 `Y` 协议锁定、特征父图与 `1%`（`N=20`）算力/确定性预检** | **严禁揭晓或拟合外折真实 `Y14/Y60` 胜负**。仅核验 `d_only_cache` SHA-256、锁定 18 个 `HOLD` 槽位、构建去同源代理 `feature_parent_graph.json`、验证 `< 2024` 谓词下推与三重折清洗 `fold_purge_proof.json`、落实 `OBS-03` `sorted(don_gids)[0]`、实跑 `NumPy/BLAS` `OMP_NUM_THREADS=1` 下 `N=20` 测速外推与双进程跨进程确定性对拍 + 合成正负控烟测 | `PROTOCOL.json`、`feature_parent_graph.json`、`fold_purge_proof.json`、`benchmark_1pct_n20.json`、`determinism_cross_proc.json`、`BUDGET.json`。若外推超 L 档上限（`57.6` 核时 / `9.6h`）或跨进程有漂移，**立即停在 Step 1** |
| **Step 2 · `Control-N3_v3`（`N=2,000`）正式统计校准门** | 仅在 Step 1 通过且本步获签后执行。按固定种子根 `20261216` 对 `E02` 实际管线（含完整内折 Ridge 残差化 + Top-5 重选 + `C` 重选）运行预登记适用合成环境（`N0, N1, N2, N2_STEP, N3, N4, P1(δ,2δ), P2`）及 `A2 30m` 训练内交叉拟合 `V1` 条件零 `v3B` 各 **`N=2,000`** 次独立完整重复，严格按 §4.3 Wilson 唯一计数门（误报 `0–126` PASS / `127–173` HOLD / `>=174` FAIL；`P1` 成功 `>=1,636` PASS / `1,565–1,635` HOLD / `<=1,564` FAIL）裁定 | `calibration_n3_v3_n2000.json`、`donor_exchangeability_audit.json`、`ATTEMPT_LEDGER.jsonl`。若校准未获 `CALIBRATION_PASS(E02_A2_30M_PIPELINE)`，**不得宣称任何下游科学增量有效**（未过校准时若未获 Step 3 诊断授权则直接停机） |
| **Step 3 · 外折封存预测、共同行 `2×2`、`P1-05` 归因与脱敏封包** | 仅在获批后执行。先封存各臂折外预测哈希再揭盲评分：完成 `A2 30m` 主表（旧评分桥 + 新 `2×2` + `P1-05` 样条/浅树/代理负控/五分位层内 + 10 块诊断 + 右尾保护）、`A2 60m` `HOLD` 诊断附表与 `A1 10m/15m` 独立附表；执行独立校验器与 `>= 8` 项防篡改反测，生成脱敏 `E02_REVIEW.zip` | `legacy_score_bridge.json`、`grid_2x2_results.json`、`p1_05_attribution.json`、`block10_diagnostics.json`、`right_tail_audit.json`、`a2_60m_hold_diagnostic.json`、`a1_short_tf_attachment.json`、`checks.json`、`results.json`、`REPORT.md`、`E02_REVIEW.zip` |

- **云端复验包脱敏红线（`E02_REVIEW.zip`）**：**严禁包含任何 `.parquet / .npz / .npy / .pt / .pkl / .csv` 原始行情、真实特征矩阵切片或 `d_only_cache/` 文件！** 仅允许打包纯代码、纯标准库可重放单测与合成/校准摘要校验器、特征父图、折清洗证明、聚合统计 JSON、Bootstrap/Wilson 计数证据、读取日志 `data_access_log.jsonl`、`EXPOSURE.json`（含 `INC-E01-S2-01` 脚注）、`PROTECTED_RECONCILE.json`、脚本渲染的 `REPORT.md` 与 `ARTIFACT_MANIFEST.json`（零个人绝对路径、零符号链接）。
- **结论字典与停机纪律**：按实测诚实报 `CALIBRATION_PASS / HOLD / FAIL` 及科学结论 `REVIEW`（过 `G1` + `P1-05` + 右尾 + 校准） / `STRONG_EVIDENCE` / `STOP_CONFIG`（有效有功效但上界 `< +0.010` 或仅波动率均值回归） / `KNOWLEDGE_ONLY` / `HOLD` / `INVALID`。注意：**即使 `E02` 得出 `STOP_CONFIG`（证明换 `ATR60` 分母后形态无超额增量），亦属于高质量合格科学结论，绝不否决 `E03` 路径首达检验（蓝图 §05 E02 第 349 行）**。交付并推送独立审阅分支后**立即停机**，等待 Gemini 独立复验。
