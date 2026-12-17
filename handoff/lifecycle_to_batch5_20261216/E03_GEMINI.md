# Gemini · E03 独立会审与阶段复验提示词草案（`DRAFT / E03_NOT_ISSUED`）

**给 ZPJ 与云端 Gemini（依 `D-86` 常设代决授权）**　本文件分两阶段使用：① **发单前草案会审与首步代决签发**：将 `E02` 封板归档（含 `runs/evolution_ledger.jsonl` 第 `318` 行只增入账、`KF-34`）、`D-86` 委托决定、[E03_ANTIGRAVITY.md](E03_ANTIGRAVITY.md) 与本文件一并交给云端 Gemini；若会审通过，Gemini 依 `D-86` 直接在裁决书末尾代 ZPJ 签发 `E03 Step 1` 勾选开工令；② **施工后分步独立验收与下一步代决签发**：Antigravity 交付各阶段脱敏 `E03_STEP*_REVIEW.zip` 后，交云端 Gemini 独立重放复验，并由 Gemini 依 `D-86` 直接裁决签发下一阶段（`Step 2 / Step 3 / REVISE / HOLD / 封板归档及下一单草案`），ZPJ 原样转发即生效。

---

## 发给 Gemini

请作为未参与 `E03` 实现的云端独立审查员（同时获 ZPJ `2026-12-17` **`D-86`** 常设委托，在 `< 2024-01-01` D 域 `LC5-RC2 / RC2.1` 纯 CPU 边界内代 ZPJ 作出分步与工单调度签发决定），对 Antigravity 交付的 **`E03`（`WO-R2-ATR60-02 B` · `WORLD_CLOSE` 四态首达路径先后、起算/摩擦五阶搭桥与失守/终点联合非劣效验证，按【路径 1A】执行）** 对应获批阶段做严格定界复验。有效设计基线为 `BLUEPRINT_RC2.md`（已核 `BLUEPRINT_RC2_1.md` `E03` 条款一致）及已签收封板基线 `E00`（`fa375034`）、`E01`（`127101bd`）、`E02`（`ACCEPT_E02_COMPLETE`，`04f6061d`）。**严禁要求上传任何原始行情、特征矩阵或逐事件标签切片；凡触碰 `>= 2024` 锁死盲区/OOT（`A24/2025/2026`）或 `T5`、启用 GPU/付费外传、修改 `live_monitor` 实盘配置、合入主干或删除文件，不在 `D-86` 代决范围内，仍须提请 ZPJ 本人亲自确认。** 请输出中文 Markdown 独立验收报告与 `D-86` 正式调度签发令。

### A　先核授权阶段、保护区守恒与 `E03-G1..G5` 五条强制护栏

1. **授权阶段、只增边界与保护区守恒**：
   - 核对实际执行阶段是否严格等于 ZPJ 本次书面勾选的 `Step 1 / Step 2 / Step 3`；
   - 核对唯一改动目录为 `work/e03_world_first_passage_v1/`，原基线 `3d64a8ec`、`work/dual_route_sandbox_v1/`（`E00_REVIEW.zip` `e71ebb62...`）、`work/e01_data_bridge_v1/`（`E01_REVIEW.zip` `30070669...`）、`work/e02_atr60_denom_v1/`（4 份已封存 `.zip` 包 `9b69a828... / 1ecbc695... / 8ee896d8... / 239e4653...`）全部字节零改动；核对 `runs/evolution_ledger.jsonl` 前 `317` 行（`ce12cc2e...`）及第 `318` 行（`trial_id = 409` `E02` 封板记录）100% 字节守恒且写入行为严格符合 ZPJ 勾选权限；
   - 静态扫描 `E03_STEP*_REVIEW.zip`：确认 `0` `.parquet/.npz/.npy/.pt/.pkl/.csv`、`0` `d_only_cache / d_only_local` 切片、`0` 逐行价格或标签泄露、`0` 符号链接、`0` 个人宿主绝对路径。

2. **`E03-G1`（路径 1A、`191` 列零插值父图与禁从 `E02` 成绩挑块铁律）核查**：
   - 核查 `data_access_log*.jsonl` 与源码：确认 `0` 次打开 `runs/wo_inc01_20261215/local_cache/*`，`Step 1` 补提连续路径标量严格采用 `OBS-E02-03` Parquet 页脚预过滤 + `< 1704067200` 物理预裁（`post_2023_rows_materialized == 0`），且 `Step 2 / Step 3` `0` 次重开 `market-data/tq-pro-archive/`；
   - 核查 **18 个 `< 60%` `HOLD` 槽位**（5 个周期槽 + 13 个高缺失 `W` 列）物理排除出主统计：`A2` 主检仅在 `30m`（`15,827` D 行）执行，`A2 60m`（`2,229` 行）独立标 `HOLD_PARTIAL_CACHE_24P59PCT` 未混入投票，`A1 10m/15m`（`70,114` 行）独立附表，`B2` 未参与选胜；AST 扫描确认 `0` `np.nanmedian / nan_to_num / fillna / SimpleImputer`；
   - **重点防挑块审查（`BLUEPRINT_RC2.md` §05 `E03` L353）**：核实 `feature_parent_graph*.json` 与选列源码——主稀疏池严格等于去同源后的完整 `191` 列纯形态池（物理剔除 `R` 全列及 `OBS-E02-01` 4 列波动代理，落实 `OBS-E02-02` `TF×*` 去重），**绝未根据 `E02` 外折单块成绩（如只挑 `T_compact_14D` 或 `W1_block_a_timing`）缩减父图或偷渡特征白名单**。

3. **`E03-G2`（`WORLD_CLOSE` 四态定义、5 项双触敏感性、五阶起算/摩擦桥与 `P1-02 / OBS-01b`）核查**：
   - 核实 `Step 1` 提取的四态与 `E01` `w2_endpoint_and_path_index_D_only.parquet` 既有 `fp_strict_world_close / r2_1t / r2_2t` 逐行 `100%` 零差异对拍，且右删失 `RIGHT_CENSORED` 样本物理排除出二元训练与计分（绝未当成 `0` 混入）；
   - 核实 **`P1-02` 物理逆墙**：往返费用 `c` 仅在顺向墙 `u_j = [s(F_j - P) - c]/A >= 1.5` 扣一次，逆向墙严格为纯价格 `d_price,j = s(P - D_j)/A >= 1.0`（`c/A >= 1.0` 标 `COST_AT_OR_ABOVE_WALL_AT_ENTRY` 不虚构 `j=1` 失守，`c/A >= 0.5` 压力层不删样本），且正反两墙 `<= 1e-11` 极窄带均执行 `OBS-01b` `Fraction(sum_tr_60_ticks, 60)` 整数 `tick` 有理数复核；
   - 若含 `Step 3`：核实唯一主检（`m=1`）严格锁死 `Rung 4` **`WORLD_CLOSE`（`C_t / 0t`）`Y_wc_clean = 1{CLEAN_ADVANCE}` vs 其余三态**（同时附报 `E02` 同款 `V0/V1` 与纯世界 `V0_world_bq/V1_world_bq` 基线对照），核实 **5 项双触/四态敏感性附表**（双触方向翻转必判 `HOLD`）及 **`Rung 0 (E02 Y60) -> Rung 1 (R2_2T_FP) -> Rung 2 (R2_1T_FP) -> Rung 3 (R2_0T_FP) -> Rung 4 (WORLD_CLOSE_0T_FP)` 五阶分解桥**完整性（无跨阶挑赢家）。

4. **`E03-G3`（三项路径法医解剖与 `HAZ-E03-01` 跨折 `NoStall` 隔离）核查**：
   - **防 `HAZ-E03-01` 跨折泄漏审查**：确认旧 `forensic_class_strict_le23 / NoStall`（含全期 KNN 与 `L4`）**仅**用于历史重叠描述表，零进入模型目标、样本筛选或因果门禁；若附报因果参考池重建，严格核验 `max(ref_e1_exit_ts) < val_start_ts` 且 `zero_shared_natural_wave_id == true`；
   - **同波多触发拆解审查（§05 `E03` L356）**：核实 `ALL_BREAKDOWN / ALL_SURVIVE / MIXED_WITHIN_WAVE` 三分表及“每波首信号 vs `1/n_wave` 等波权全信号 vs 同波早晚配对”对照，确认未用最后成功一棒冒充整波，且已检验晚触发依赖警告；
   - **`H8 / H16` 数学下界与逐棒 `E1` 闭合不等式审查（§05 `E03` L357）**：核实 `A2 / A1` 高推进 ∩ `L1+L2` 交集上 `lower_bound_H8 <= lower_bound_H16 <= EXITED_BEFORE_UP_HIT` 严格成立且五分类 `100%` 闭合。

5. **`E03-G4` & `E03-G5`（目标匹配 `N=2,000` 校准、联合非劣效五重门与治理继承）核查**：
   - 若含 `Step 2`：核实未跨目标借 `E02` 旧校准票，在 `E03_STEP2_FORMAL_N2000` 下对 `REAL_A2_30M_WC_V3B`（遵守 `S2-G2` 零外层形态拟合）及 `~40%` 基率合成套件（含 `SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE` 早破反例）完成 `N=2,000` 完整内折对称重选，独立用精确双侧 Wilson `z = 1.95996398454` 复算 `0..126` 假阳性门与 `>= 1,636` 功效门，并核实 `294 波/年` `S2-G1` 天花板测算；
   - 若含 `Step 3`：核实先冻外折预测哈希后计分（`0` 调参），并逐项复核**联合晋升五重门**：① `G1`（`ΔAUC >= +0.010`、单侧 95% LB `> 0`、Brier、分年/层内/L1O、双触不翻转）；② `P1-05`（无泄漏内折 `sel_in_idxs`、`V1_spline` 与 `V_vol_tree` 保留 `>= 60%` 且下界 `> 0`、纯 `raw q` 代理 `< +0.005`、五分位层内 `> 0`）；③ 右尾 Top 10% 大波召回（LB `>= -5pp`、保留 `>= 90%`）；④ **同预算早破率差单侧 95% 上界 `<= +1.0pp`**；⑤ **同预算截断连续终点 `clip(r_H32, -3, +8)` 均值差单侧 95% 下界 `>= -0.05 ATR60`**（恶化判 `STOP_CONFIG`，区间过宽判 `HOLD`）；
   - AST 扫描确认 `0` 导入 `e08_backtest / quant_lib / data_adapter / test_core_v1 / live_monitor / research_ui`，`sys.modules` 终态洁净；`FILL_BRIDGE_G0` 维持未签收硬阻塞（禁开 `A31–A35 / V41`）；`INC-E01-S2-01` 完整继承。

### B　诚实复验分级与云端重签清单对抗反测（至少 5 项）

- **复验分级**：在无原始行情/特征切片的云端隔离环境下，对代码、纯标准库单测、合成首达/早破反例、Wilson/Holm/非劣效门禁复算、父图与 AST 审计、确定性报告渲染及防篡改套件签 **`CODE_AND_SYNTHETIC_FULL_REPLAY`**，对真实 D10 聚合证据签 **`REAL_D10_ARTIFACT_ONLY`**。
- **必做重签清单语义对抗反测（在篡改后重算重签 `ARTIFACT_MANIFEST*.json` 全部 SHA-256 与自哈希，验证下游语义门仍精准阻断）**：
  1. **逆墙扣费违规（`P1-02`）或窄带绕过（`OBS-01b`）**：伪造逆向墙扣减 `cost_2t` 或关闭有理数复核标志；
  2. **跨单挑块偷渡（`E03-G1`）或插值注入**：将 `191` 列父图缩减为 `E02` 单块集合、塞回 `K_phys__atr_ratio_14_60` 或向源码注入 `np.nan_to_num`；
  3. **失守率 / 截断终点非劣效伪造（`E03-G4`）**：将同预算早破率差单侧 95% 上界改为 `+0.0135`（`> +0.010`）或截断终点差单侧 95% 下界改为 `-0.062`（`< -0.05`）仍虚报 `REVIEW` 通过；
  4. **双触翻转漏拦或跨折 `NoStall` 偷渡（`E03-G2 / HAZ-E03-01`）**：伪造 `AMBIGUOUS_SAME_BAR` 敏感性正负翻转仍判通过，或将跨折 `forensic_class_strict_le23` 注入因果训练过滤列；
  5. **治理与账本篡改（`E03-G5`）**：抹除 `INC-E01-S2-01`、虚报 `FILL_BRIDGE_G0` 已签收解锁 `A31–A35 / V41`，或在 `Step 2` worker 参数中偷传真实形态评测结果。

### C　标准交还结构与 `D-86` 代 ZPJ 正式调度签发令

1. **一页式标准裁决头**：列工单阶段、审阅分支与提交 SHA、`E03_STEP*_REVIEW.zip` 条目数/字节数/SHA-256、`runs/evolution_ledger.jsonl` 行数与指纹、复验分级、本步工程/校准裁决（`APPROVE_E03_DRAFT / ACCEPT_E03_STEP1_PREFLIGHT / ACCEPT_E03_STEP2_CALIBRATION / ACCEPT_E03_COMPLETE / REVISE_E03 / HOLD / INVALID`）、统计校准状态（`CALIBRATION_NOT_RUN / CALIBRATION_PASS(scope) / HOLD / FAIL`）、`E03` 科学裁决（`NOT_RUN_BLIND_LOCKED / REVIEW / STRONG_EVIDENCE / STOP_CONFIG / KNOWLEDGE_ONLY / HOLD`）、`FILL_BRIDGE_G0` 状态与 `INC-E01-S2-01` 继承状态。
2. **`E03-G1..G5` 逐条核验结论**、五阶搭桥与非劣效/法医解剖独立复算摘要、重签清单对抗反测结果、L 档资源预算消耗与余量。
3. **允许结论、禁止推论与 `D-86` 代 ZPJ 正式调度签发块（末尾必填）**：
   - 明确下游准入边界：即使 `E03` 获 `REVIEW`，亦仅解锁 `X20` 候选冻结桥资格（仍须过 `X20` 与 `D-85` 联合门方可申请蒸馏，且未完成零 `2026` 依赖的 `core_v2` `FILL_BRIDGE_G0` 独立签收前严禁放行 `A31–A35 / V41`）；若 `E03` 为 `HOLD` 或 `STOP_CONFIG`，如实排除旧触发点直接入场提升假说，不影响独立并行线 `E04 / W20 / U20 / R20 / H20`。
   - **按 `D-86` 在报告末尾输出明确可执行的 `## [Gemini 代 ZPJ 正式签发令 · D-86]` 区块**：直接写明本次代决签发的唯一单步动作、精确勾选框（如 `[x] Step 1 / [ ] Step 2 / [ ] Step 3` 或 `REVISE` 修复范围，或终验通过后的封板入账 + 下一单草案/开工勾选）、全局账本只读/单行只增权限以及附加强制护栏，以便 ZPJ 一键转发给 Antigravity 立即执行（凡触及 `>= 2024` 盲区/OOT、`T5`、GPU、实盘配置、合入主干或删档的事项不得代签，须显式标明提请 ZPJ 本人拍板）。
