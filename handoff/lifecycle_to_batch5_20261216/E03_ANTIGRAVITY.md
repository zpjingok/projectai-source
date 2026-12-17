# Antigravity · E03 单张施工令草案（`DRAFT / E03_NOT_ISSUED / NO_EXECUTION_AUTHORITY`）

**给 ZPJ 与云端 Gemini（依 `D-86` 常设代决授权）**　本文件为 `E03`（`WO-R2-ATR60-02 B` · 看见远处高点之前先经历了什么：`WORLD_CLOSE` 四态首达路径先后、起算/摩擦五阶搭桥与失守/终点联合非劣效验证）施工令草案，已严格对齐 `LC5-RC2`（[BLUEPRINT_RC2.md](BLUEPRINT_RC2.md) 第 01–05 `E03`、10–13 节，已核 [BLUEPRINT_RC2_1.md](BLUEPRINT_RC2_1.md) `E03` 条款零变动），并完整嵌入已签收上游 `E00`、`E01`（路径 1A、`P1-02`、`OBS-01b`）与 `E02`（`Rev.2` 单侧 `0.05/m` 配对门、`OBS-E02-01..04` `191` 列去同源父图、内折无泄漏 `P1-05`、`S2-G1` `294 波/年` 有限样本防误杀契约）的全部工程护栏。依 ZPJ `2026-12-17` 生效决定 **`D-86`**（[DECISIONS_ACTIVE.md](../../knowledge/DECISIONS_ACTIVE.md)），云端 Gemini 独立会审通过本草案（及后续每步复验）后，**直接代 ZPJ 在裁决书末尾勾选并签发下一获批阶段（建议首轮先单签 `[x] Step 1` 完成盲拟合连续路径/E1 时序标量提取、五阶搭桥基率盘点与 `1%` `N=20` 预检，过门后再逐级代决签发 `Step 2` 与 `Step 3`）**；ZPJ 将 Gemini 裁决书原样转发给本机施工会话即构成正式开工授权。未获 Gemini 签发前本草案本身不构成开工授权。

---

## 发给 Antigravity

依据 ZPJ `D-86` 常设委托授权（或 ZPJ 本人指令），确认 `E00`（`ACCEPT_E00_ENGINEERING`，`fa375034`）、`E01`（`ACCEPT_E01_DATA_BRIDGE`，`127101bd`）与 `E02`（`ACCEPT_E02_COMPLETE`，`04f6061d809dc98fcfbecbc0ba63bb84b666e4b8`，`E02_STEP3_REVIEW.zip` SHA-256 `239e465392345be88e7bedacf8ffd331fa8155de9becf6b0163e7f4825206d23`）均已正式签收封板。依据 `LC5-RC2`（[BLUEPRINT_RC2.md](BLUEPRINT_RC2.md) §3.3.4–3.3.7、§04、§05 `E03`、§10–13），**现正式授权你在本机按【路径 1A】执行 `E03` 下本次勾选的阶段：`[ ] Step 1 / [ ] Step 2 / [ ] Step 3`**（全局试验账本写入权限：`[ ] 保持 runs/evolution_ledger.jsonl 318 行只读，仅写沙盒 ATTEMPT_LEDGER.jsonl` / `[ ] 授权按 §12.2 第 4 步单写追加预注册科学试次`），单次有效，到点即封包停机交云端 Gemini 独立复验并代决下一步。严禁自行进入未勾选阶段或越过签发启动 `E04 / W20 / U20 / R20 / H20 / X20`。

### 1　基线、唯一可写范围、允许输入白名单与 L 档预算

- **基线与只读上游（开工前先写 `PROTECTED_BEFORE.json` 并逐字节核验 SHA-256）**：
  - 原代码基线 `codex/stop-r2p1-closure-archive` @ `3d64a8eccf6dbdfad169c245aec92fabe2cb5b93`；
  - `E00` 只读沙盒 `work/dual_route_sandbox_v1/`（`E00_REVIEW.zip` `e71ebb627637593a1d53890cc6412efba098e8030f497fe70553c1b839c6fa77`）；
  - `E01` 只读沙盒 `work/e01_data_bridge_v1/`（`E01_REVIEW.zip` `30070669e0eadc3c0caf5fd97f67b68877ecbf869fb14dcfd411a808eeed0111` 及 7 份本地 `d_only_cache/` 洁净文件）；
  - `E02` 只读沙盒 `work/e02_atr60_denom_v1/`（`E02_STEP1_REVIEW.zip` `9b69a828...`、`E02_STEP1_REV2_REVIEW.zip` `1ecbc695...`、`E02_STEP2_REVIEW.zip` `8ee896d8...`、`E02_STEP3_REVIEW.zip` `239e465392345be88e7bedacf8ffd331fa8155de9becf6b0163e7f4825206d23`）；
  - 全局试验账本 `runs/evolution_ledger.jsonl` 只读 `318` 行（前 `317` 行 SHA-256 `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563` + 第 `318` 行 `trial_id = 409` `E02` 封板记录）。
- **唯一可写目录**：新目录 `work/e03_world_first_passage_v1/`（所有源码、单测、仅限本地的 `d_only_local/` 连续路径标量表、校准种子账、冻结折外预测指纹、审计 JSON、脚本渲染报告与脱敏复验包 `E03_STEP*_REVIEW.zip` 均置于其内；`d_only_local/` 与 `tmp/` 必须物理排除在 Git 追踪与 `.zip` 之外）。**严禁修改** `work/dual_route_sandbox_v1/`、`work/e01_data_bridge_v1/`、`work/e02_atr60_denom_v1/`、`quant_lib/`、`e08_backtest/`、`runs/wo_*` 或任何既有受保护文件。
- **唯一允许读取的数据输入白名单（严格锁定 D 域 `< 1704067200`，零重开混合 `local_cache`）**：
  1. `work/e01_data_bridge_v1/d_only_cache/` 下经 SHA-256 核验的 `A2` 与 `A1` 洁净切片（`Cohort_W2_A2_SB1_MainTF_{meta_D_only.parquet,features_D_only.npz}`、`w2b_v2_strict_outcomes_A2_D_only.parquet`、`Cohort_W2_A1_SB1_ShortTF_{meta_D_only.parquet,features_D_only.npz}`、`w2b_v2_strict_outcomes_A1_D_only.parquet`）以及 **`w2_endpoint_and_path_index_D_only.parquet`**（含 `E01` 已验真的 `fp_strict_world_close[_bar]`、`fp_strict_r2_1t[_bar]`、`fp_strict_r2_2t[_bar]`、`obs01b_narrow_band_hit`）；
  2. `work/e02_atr60_denom_v1/d_only_local/`（经 SHA-256 只读核验复用已对齐的 `C_t` 与 `ATR60_strict`）及 `work/e02_atr60_denom_v1/evidence/feature_parent_graph.json`（只读核验 `191` 列父图一致性）；
  3. **仅限 `Step 1` 的受控 `< 1704067200` 路径连续标量补提（严格沿用 `OBS-E02-03` 物理预裁规则）**：为获取 `w2_endpoint_and_path_index_D_only.parquet` 未直接落盘的连续截断终点 `r_H32`、最大逆向幅度 `MAE_H32`、`0t` 下一棒开盘首达 `FP_R2_NEXT_0T`、敏感性窗口 `H16/H48` 四态以及逐棒 `E1` 离场与 `+1.5 ATR60` 首达的先后时序分类，仅允许在 `Step 1` 调用 `E01/E02` 同版去依赖适配器（先按 Parquet 页脚过滤行组，再用 `pa.Table.from_batches` 预裁 `session_bars` `close_ts < 1704038400`、`raw_tq` `5m` 子线 `datetime < 1704038400_000_000_000` 并二次硬断言上海墙钟 `close_ts < 1704067200`、`post_2023_rows_materialized == 0`），一次性写出 `work/e03_world_first_passage_v1/d_only_local/e03_path_scalars_D_only.parquet` 并锁定 SHA-256（同时与 `w2_endpoint_and_path_index_D_only.parquet` 既有 `fp_strict_world_close / r2_1t / r2_2t` 做 `100%` 逐行零差异对拍！）；`Step 2` 与 `Step 3` **0 次重开 `market-data/tq-pro-archive/`**；
  4. 静态成本表 `e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json` 与 `W1_SCHEMA` 纯常量文本（禁止导入旧包执行）。
- **硬禁止项**：
  - **严禁**打开 `runs/wo_inc01_20261215/local_cache/*` 或 `runs/wo_r2_parsimony_20261215/*` 含 2024 混合表而无谓词隔离；
  - **严禁**触碰 `>= 2024-01-01`（`A24` / `OOT_2025` / `Vault_2026`）、5 迁移品种 `T5`、`SHFE.au / SHFE.ag`、`strategy-research-v2/` 手绘样本、退役 `M3` 权重或 `I_* / M_* / B0` 键；
  - **严禁**根据 `E02` 外折单块得分（如 `T_compact_14D` 或 `W1_block_a_timing`）事后挑块或缩减 `191` 列父图（`BLUEPRINT_RC2.md` §05 `E03` L353：“不得从 E02 成绩挑块”）；
  - **严禁**重抽 `W1 / S / T / K_phys` 内部定义、做任何静默缺失填补、使用 `B2` 参与选胜、启动 `E04` 或伪造逐笔组合回测。
- **L 档资源预算（`BLUEPRINT_RC2.md` §11）**：全单上限 `12` 小时墙钟、`6` CPU 核、`72` CPU 核时、`16 GiB` 峰值内存、`30 GiB` 临时盘、`4 GiB` 本地保留产物、`0` GPU；施工方含校准与自测封包 **`<= 9.6` 小时墙钟、`<= 57.6` CPU 核时**（预留 `>= 20%` 给独立复验）。达到 80% 检查剩余工作，90% 起停止发新块仅封包。

---

### 2　五条不可豁免的强制护栏（`E03-G1` 至 `E03-G5`，任一违反直接记 `INVALID`）

1. **`E03-G1` · 【路径 1A】`191` 列零插值父图延续、`18` 个 `HOLD` 槽位隔离与禁从 `E02` 挑块铁律**
   - 严格沿用 `E02` 已验真的【路径 1A】分表架构与 `18` 个 `< 60%` `HOLD` 槽位（`5` 个旧 `w128` 周期槽 + `13` 个高缺失 `W` 列，`0` `np.nanmedian / nan_to_num / fillna / SimpleImputer`）：
     - **`A2 30m` 主检表**：`Cohort_W2_A2_SB1_MainTF` `30m`（`15,827` D 行，覆盖率 `91.07%`）为唯一正式校准与主科学裁决母池；
     - **`A2 60m` 隔离 `HOLD` 诊断表**：`2,229` D 行（`24.59% < 60%`）显式打标 `HOLD_PARTIAL_CACHE_24P59PCT` 独立披露，严禁混入主表投票；`A2 240m`（`0` 行）维持 `HOLD_ZERO_W128_CACHE_0P00PCT`；
     - **`A1 10m/15m` 独立短周期附表**：`70,114` D 行（`92.36%` 覆盖）作为独立短周期附表完整汇报，绝不与 `A2` 混池选胜；`B2` 不参与选模。
   - **完全一致的去同源父图与按新目标独立择列（§05 `E03` L353）**：
     - 原样继承 `OBS-E02-01`（物理剔除 `R` 全列及 `K_phys__atr_ratio_14_60`、`K_phys__range_compression_5_20`、`K_phys__gap_abs_mean5`、`S_compact_16D__range_atr` 4 列同源波动/振幅尺度比）与 `OBS-E02-02`（单周期表物理剔除全零共线 `TF×*` 列，双周期 `A1` 保留），主稀疏池严格保持 **`191` 列 `100%` 有限纯形态列**（其余 `37` 列 `60%–99.9%` 结构缺省 `W1` 列仅在 10 块诊断的真实有限子集上零填补披露）；
     - 主模型 `V1 + Sparse_Top5` **必须**在每个训练折与每次 `N=2,000` 校准重复内部，面向 `E03` 新目标从完整 `191` 列主池独立执行标准化 Ridge 对 `V1` 残差化与波权相关性 Top-5 选列，**严禁借用或锁定 `E02` 选出过的列或子块**。

2. **`E03-G2` · `WORLD_CLOSE` 四态首达定义、5 视角双触敏感性、起算/摩擦五阶搭桥与 `P1-02 / OBS-01b` 物理边界**
   - **四态首达与右删失严格分离（`BLUEPRINT_RC2.md` §3.3.4–3.3.6，主窗口 `H32`，`H16 / H48` 仅作预登记敏感性附表）**：
     - 记方向 `s in {+1, -1}`，起算价 `P`，冻结非负往返费用价格 `c >= 0`，慢尺度 `A = ATR60_strict(t) > 0`；顺向极值 `F_j`（多头 `H_j`、空头 `L_j`），逆向极值 `D_j`（多头 `L_j`、空头 `H_j`）；
     - 顺向净墙 `u_j = [s * (F_j - P) - c] / A >= 1.5`，**逆向纯价格墙 `d_price,j = s * (P - D_j) / A >= 1.0`**（**`P1-02` 铁律**：`c` 仅在顺向扣一次，**严禁**从逆向墙扣 `c` 伪造反向破位！净损 `d_net,j = d_price,j + c / A` 仅作诊断附列，绝不参与首达先后排序；若 `c / A >= 1.0` 标 `COST_AT_OR_ABOVE_WALL_AT_ENTRY`，不虚构 `j=1` 失守；单独附报 `c / A >= 0.5` 高摩擦压力层，不删样本）；
     - 凡任一棒顺向 `|u_j - 1.5| <= 1e-11` 或逆向 `|d_price,j - 1.0| <= 1e-11` 落入极窄带，**必须**调用 `OBS-01b` 整数 `tick` 有理数 `Fraction(sum_tr_60_ticks, 60)` 精确裁定；
     - 四态与删失定义：① `CLEAN_ADVANCE`（`H` 内先触顺向 `+1.5 A`）；② `EARLY_BREAKDOWN`（`H` 内先触逆向 `-1.0 A`）；③ `AMBIGUOUS_SAME_BAR`（同棒 `j` 同时触两墙，经该棒开盘 `O_j` 跳空核对与合法 `5m` 子线按时间序仲裁后仍无法判定先后）；④ `UNRESOLVED_DRIFT`（完整走完 `H` 根棒且两墙均未触及）；⑤ **`RIGHT_CENSORED`（右删失）**：跨 `< 1704067200` 边界、跨主力分段末尾或缺满期棒的事件在样本流量账单列披露并**物理排除出二元训练与计分**，严禁混作 `0` 或 `UNRESOLVED_DRIFT`！
   - **唯一主二元目标（`m=1`）与 5 项必报模糊态敏感性（§3.3.6 L216）**：
     - **唯一主目标 `Y_wc_clean`**：在 **`WORLD_CLOSE`（`P = C_t`，`c = 0`，自 `t+1 .. t+32` 起算）** 下检验“是否在完整 `H32` 内明确先推进”：`Y_wc_clean = 1{state == CLEAN_ADVANCE}` 对其余三态 `{EARLY_BREAKDOWN, AMBIGUOUS_SAME_BAR, UNRESOLVED_DRIFT}` 为 `0`（“未决不叫失守”）；
     - **基线协变量对齐（消除 §3.3.7 与 §05 `E03` 歧义）**：主检验沿用与 `E02` 完全一致的 `V0 / V1` 决策时刻控制矩阵（确保 `E02 -> E03` 严格只变目标 `Y`，零协变量混杂），**同时并列附报**去除策略止损/摩擦控制项的纯世界波动基线 `V0_world_bq / V1_world_bq`（仅 `TF` 哑变量与 `b, q, b^2, q^2, bq`）对照表；
     - **5 项四态/双触敏感性附表**：① 剔除 `AMBIGUOUS_SAME_BAR`；② `AMBIGUOUS_SAME_BAR` 全判正（`1`）；③ `AMBIGUOUS_SAME_BAR` 全判负（`0`）；④ 仅已决二元题（`CLEAN_ADVANCE` vs `EARLY_BREAKDOWN`，不含未决与双触）；⑤ 预测十分位与 Top 30% 上的完整四态列联分布表。**硬门禁**：若主增量方向结论在双触处理（①–③）之间发生正负翻转，直接判 **`HOLD`**（`HOLD_AMBIGUOUS_SAME_BAR_DIRECTION_FLIP`）！
   - **起算合同与摩擦五阶分解桥（§05 `E03` L353）**：
     - 在与 `E02` `1:1` 完全对齐的共同成熟 `FILLED` 行集（`A2 30m` 外折 `9,750` 行、`A1` 外折 `44,458` 行；若存在非 `FILLED` 合格信号收盘行，另在流量账中单报全信号 `WORLD_CLOSE` 规模核对）上，逐阶搭桥量化标签迁移矩阵、基率变化及 `V0 / V1 / V1+Sparse_Top5` 表现：
       1. `Rung 0`：`E02` `Y60`（`R2_NEXT_NET` `O_{t+1}` 起算、扣 `2t` 往返费、单边 `MFE >= 1.5 A`，不问先后）；
       2. `Rung 1`：`FP_R2_NEXT_2T`（同 `O_{t+1}` 起算、顺向单扣 `2t` 往返费、`+1.5 A / -1.0 A` 四态首达 `CLEAN_ADVANCE`——纯粹隔离“单边远点 vs 路径先后”）；
       3. `Rung 2`：`FP_R2_NEXT_1T`（同 `O_{t+1}` 起算、顺向单扣 `1t` 往返费首达——量化 `2t -> 1t` 滑点敏感度）；
       4. `Rung 3`：`FP_R2_NEXT_0T`（同 `O_{t+1}` 起算、`0` 成本首达——量化纯双边费+滑点吃掉的干净首达比例）；
       5. **`Rung 4`（唯一主检 `m=1`）**：`FP_WORLD_CLOSE_0T`（`C_t` 收盘起算、`0` 成本首达——相对 `Rung 3` 纯粹量化 `C_t -> O_{t+1}` 次棒开盘跳空/起点位移效应）。
     - **严禁跨阶挑赢家**：`Rung 0..3` 仅作机理分解桥，全单唯一主假设判定锁死 `Rung 4`（`FP_WORLD_CLOSE_0T`）。

3. **`E03-G3` · 三项强制路径法医解剖与 `HAZ-E03-01` 跨折 `NoStall` 泄漏硬隔离（`BLUEPRINT_RC2.md` §1.2 L78 & §05 `E03` L355–357）**
   - **① 四态 × 单边高推进（`Y60 / Y14`）× 历史 `L1/L2/L3/L4/其他` 交叉矩阵与 `HAZ-E03-01` 防泄漏锁（L355）**：
     - 逐折输出全波权与原始计数的交叉表，分列首次触墙棒序分位数、`MAE_H32 / ATR60` 逆向深度、连续终点 `r_H32` 尾部、`E1` 退出在触墙前/后占比与 `UNRESOLVED_DRIFT` 比例；
     - **`HAZ-E03-01` 排雷硬禁令**：旧代码 `extract_features_cpu.py:656` 的 `forensic_class_strict_le23`（及历史 `NoStall`）在 `2016–2023` 全期交易上一次拟合 KNN 参考池（跨折未来泄漏！）且混入 `L4`。**严禁**将旧 `forensic_class_strict_le23 / NoStall` 用作训练目标、样本筛子或因果门禁（仅限标明“历史重叠描述”）；若附报重建因果参考诊断供 `D-85` 对照，KNN 参考池**必须严格限定为 `e1_exit_ts < val_start_ts` 且不共享 `natural_wave_id` 的已结算训练折历史邻居**，逐折落盘参考池样本数与 ID 集合哈希（参考样本不足标 `HOLD`），且严禁把该策略离场标签冒充为纯行情路径生存！
   - **② 同自然波多触发相反结局拆解（L356）**：
     - 将全部外折自然波显式划分为三类：**`ALL_BREAKDOWN`（波内触发全失守）**、**`ALL_SURVIVE`（波内触发全无早破）**、**`MIXED_WITHIN_WAVE`（同一自然波内先后多次触发且首达结局相反）**；
     - 并列对比 ① **每波首个合格信号**、② 固定 `1 / n_wave` 等波权全部信号（主表）、③ `MIXED_WITHIN_WAVE` 波内按时间先后首末/早晚触发配对表现——**严禁用波内最后成功的一棒代表整波**；若正增量仅来自波内晚触发追高而每波首信号显著为负，必须显式触发警告或判 `HOLD`。
   - **③ `H8 / H16` 截面数学下界与逐棒 `E1` 退出先后全量对账（L357）**：
     - 在 `A2` 与 `A1` 的高推进（`Y60=1` 及旧 `Y14=1`）∩ `L1+L2` 交集上，先仅用 `H8 / H16` 已知截面结束时刻构造 `e1_exit_ts <= h_end_ts_Hk 且 MFE_Hk < 1.5 A 且 MFE_H32 >= 1.5 A` 的**理论数学下界**（`H16` 已达标者仍可能在 `j < 16` 提前退出后才冲高，故绝非上界！），再与逐棒重建的精确时序五分类（`EXITED_BEFORE_UP_HIT`、`UP_HIT_BEFORE_EXIT`、`SAME_BAR_AMBIGUOUS`、`NEVER_HIT_WITHIN_H32`、`RIGHT_CENSORED`）做 `100%` 闭合不等式核验（硬断言 `lower_bound_H8 <= lower_bound_H16 <= EXITED_BEFORE_UP_HIT`，违背即记代码 Bug `INVALID`）。

4. **`E03-G4` · 目标匹配 `Control-N3_v3`（`N=2,000`）统计校准、`S2-G1` 防误杀继承与“失守率 + 截断终点”联合非劣效晋升门（§4.2–4.3 & §05 `E03` L358）**
   - **禁止跨目标借校准票（§4.3 L276）**：`E03` 主目标从 `E02` `Y60`（基率 `~59.0%`）切为 `WORLD_CLOSE` `CLEAN_ADVANCE`（基率 `~40.0%`）并新增联合非劣效门，必须在 `Step 2`（外折形态 `ΔAUC` 揭盲前）使用独立种子命名空间 `E03_STEP2_FORMAL_N2000` 完成目标匹配 `N=2,000` 正式校准：
     - 包含真实 `A2 30m` `Y_wc_clean` 上的 **`REAL_A2_30M_WC_V3B`**（严格遵守 `S2-G2`：`Y_wc_clean` 在 `Step 2` 仅用于波不交 Purged 交叉拟合 `V1` 基线 `p_hat` 与 `<= 2019` 训练段 Mehler 二元潜变量残差 ICC 标定以生成 `2,000` 组条件零 `Y*`，`Step 2` `0` 次拟合真实外层形态模型、`0` 次计算真实 `ΔAUC / Top-5`！）以及匹配 `~40%` 首达基率的合成零假设/功效/反例环境套件（`13` 组 `500 波/年` + `1` 组 `1,500 波/年` `1δ` 渐近功效环境 + **首达专项反例 `SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE`**：构造仅拉高远端波动但同步抬高早破率的伪特征，验证失守非劣效门精准拦截！）；
     - 严格沿用 `E02 Rev.2` 单侧 `0.05 / m`（`m=1` 为 `0.05`）配对双聚簇门与精确双侧 Wilson 计数边界（零假设/反例误报 `0..126 / 2,000` `PASS`，`2δ` 与 `1,500 波/年` `1δ` 功效 `>= 1,636 / 2,000` `PASS`），并同步测算 `A2 30m` `294.0 波/年` 在 `40%` 基率下的 `1δ` Oracle 天花板以固化 `S2-G1` 有限样本 `HOLD` 保护。
   - **`Step 3` 联合晋升与非劣效五重硬门禁（§05 `E03` L358）**：
     `A2 30m` `WORLD_CLOSE`（`m=1`）上 `V1 + Sparse_Top5` 相对 `V1` 若要获得 `REVIEW`（允许申请 `X20`，但未过 `X20` 与 `D-85` 联合门前仍严禁进入蒸馏），必须**同时满足**：
     1. **`G1` 排序与概率校准门**：`4` 年等权平均波权 `ΔAUC >= +0.010`，`20,000` 次双聚簇保守单侧 95% 下界 `> 0`，`Brier` 不恶化，`>= 3/4` 年为正，`(symbol × year × tf)` 层内为正，留一品种最小保留 `>= 60%`，且双触敏感性无方向翻转；
     2. **`P1-05` 固定强波动归因门**：严格沿用无外折泄漏的内折 `sel_in_idxs`，在 `V1_spline` 与固定浅树 `V_vol_tree` 上均保留 `V1` 增量的 `>= 60%` 且保守单侧 95% 下界 `> 0`；纯 `raw q` 波动代理对强对照 `ΔAUC < +0.005`（否则 `HOLD`）；`(year × TF × train q quintile)` 层内波权对 `ΔAUC > 0`；
     3. **右尾 Top 10% 大波召回保护门**：同提醒预算（因果训练折 `70` 分位阈值 & 折内等比例 Top 30%）下，外折 `H32` 顺向最大位移前 `10%` 自然波召回差保守单侧 95% 下界 `>= -0.05`（`-5pp`）且点估计保留 `>= 90%`；
     4. **同预算失守率非劣效门（§05 `E03` L358）**：在上述两种同提醒预算下，波权早破率差 `ΔP(EARLY_BREAKDOWN) = P(EARLY_BREAKDOWN | alert_cand) - P(EARLY_BREAKDOWN | alert_V1)` 的双聚簇**保守单侧 95% 上界 `<= +0.010`（`+1.0` 个百分点）**；
     5. **同预算截断连续终点非劣效门（§4.2 G3 & §05 `E03` L358）**：在上述两种同提醒预算下，预注册截尾连续终点 `r_clip = clip(r_H32_wc, -3.0, +8.0)`（并列附报未截尾 `r_H32_wc` 与 `[1%, 99%]` 截尾敏感性）波权均值差 `ΔE[r_clip] = E[r_clip | alert_cand] - E[r_clip | alert_V1]` 的双聚簇**保守单侧 95% 下界 `>= -0.05` `ATR60`**。
     - **失守/终点恶化裁决铁律**：若早破率显著升高（单侧 95% 下界 `> 0` 或点估计恶化超 `+1.0pp`）或截断终点显著恶化（单侧 95% 上界 `< 0` 或点估计恶化超 `-0.05 ATR60`），直接判 **`STOP_CONFIG`**（“只预测远点、先失守更频繁者不得送作直接入场”）；若点估计非劣但有限样本置信区间过宽越过 `+1.0pp / -0.05 ATR60`（或 `ΔAUC` 非显著但上界 `>= +0.010`），诚实判 **`HOLD`**。

5. **`E03-G5` · 零旧包导入、`FILL_BRIDGE_G0` 持续冻结、`INC-E01-S2-01` 永久继承与 `318` 行只读账本保护**
   - `work/e03_world_first_passage_v1/` 内全部 `.py` 源码严禁导入 `e08_backtest / quant_lib / data_adapter / test_core_v1 / live_monitor / research_ui`，运行末尾硬断言 `sys.modules` 零禁区模块；
   - `FILL_BRIDGE_G0` 维持 **`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`**（无论 `E03` 科学结论如何，均严禁宣称解锁 `A31–A35` 或 `V41`）；
   - `EXPOSURE*.json` 与 `REPORT*.md` 完整继承 `INC-E01-S2-01` 历史事故脚注（`e03_new_locked_domain_exposure: false`）；
   - 审阅分支阶段保持 `runs/evolution_ledger.jsonl` `318` 行字节级零改动（科学试次写入沙盒 `ATTEMPT_LEDGER*.jsonl`）。

---

### 3　三步递进施工、硬停靠点与脱敏交付红线

| 阶段 | 允许操作与硬门禁 | 必须交付与硬停靠规则 |
|---|---|---|
| **Step 1 · 盲拟合连续路径/时序标量补提、五阶基率盘点与 `1%`（`N=20`）预检** | **严禁拟合任何外折形态模型或计算真实 `ΔAUC`**。核验 `E01/E02` 上游指纹；用 `OBS-E02-03` `< 1704067200` 物理预裁器一次性提取连续终点 `r_H32`、`MAE_H32`、`FP_R2_NEXT_0T`、`H16/H48` 四态与逐棒 `E1` 先后分类至 `d_only_local/`，并与 `E01` `w2_endpoint_and_path_index_D_only.parquet` 做 `100%` 零差异对拍；验证 `H8 <= H16 <= EXITED_BEFORE_UP_HIT` 数学下界不等式与五阶标签基率/迁移盘点（盲模型）；实跑 `40%` 基率首达管线 `N=20` 测速外推、双子进程 `OMP_NUM_THREADS=1` 跨进程零误差复现及 `SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE` 反例拦截单测 | `PROTOCOL_STEP1.json`、`path_bridge_and_e1_lowerbound_census_step1.json`、`feature_parent_graph_step1.json`、`fold_purge_proof_step1.json`、`benchmark_1pct_n20_step1.json`、`determinism_cross_proc_step1.json`、`REPORT_STEP1.md`、`E03_STEP1_REVIEW.zip`。外推超 `57.6` 核时 / `9.6h` 或对拍有 `1` 行差异即停机排障；通过后**立即停在 Step 1** |
| **Step 2 · 目标匹配 `Control-N3_v3`（`N=2,000`）正式统计校准门** | 仅在 Step 1 过审且本步获 ZPJ 书面签发后执行。`0` 次重开 `tq-pro-archive`；在 `E03_STEP2_FORMAL_N2000` 命名空间下运行 `REAL_A2_30M_WC_V3B`（遵守 `S2-G2`：真实 `Y_wc_clean` 仅作波不交 Purged `V1` 交叉拟合与 `<= 2019` Mehler ICC 标定生成伪标签 `Y*`，`0` 拟合外层形态模型）+ `40%` 基率合成零假设/功效/早破反例套件各 **`N=2,000`** 次完整内折重选重复，核定精确 Wilson 门与 `294 波/年` `1δ` Oracle 天花板 | `calibration_n3_v3_n2000_step2.json`、`real_wc_v3b_isolation_audit_step2.json`、`ATTEMPT_LEDGER_STEP2.jsonl`、`REPORT_STEP2.md`、`E03_STEP2_REVIEW.zip`。完成后**立即停在 Step 2** 交 Gemini 验收 |
| **Step 3 · 单次 `0` 调参外折揭盲、五阶桥、三项法医解剖与联合非劣效终审** | 仅在 Step 2 获 `ACCEPT_E03_STEP2_CALIBRATION` 且本步获 ZPJ 书面签发后执行。先冻结全部外折预测概率 SHA-256 后一次性揭盲计分：完成 `A2 30m` 主表（`WORLD_CLOSE` `m=1` 主检 + 5 项双触敏感性 + 起算/摩擦五阶分解桥 + `P1-05` 强波动归因 + 10 块 `m=10` Holm 诊断 + 右尾 Top 10% 保护 + 同预算失守率 `<= +1.0pp` 与截断终点 `>= -0.05 A` 非劣效门 + 四态×`L1..L4` 描述表/`HAZ-E03-01` 隔离 + 同波多触发拆解 + `H8/H16/E1` 全量对账）、`A2 60m` `HOLD` 附表与 `A1 10m/15m` 独立附表；封装脱敏终验包 | `frozen_forecasts_manifest_step3.json`、`primary_world_close_and_ambiguity_step3.json`、`five_rung_origin_friction_bridge_step3.json`、`joint_noninferiority_and_tail_step3.json`、`forensics_l14_intrawave_e1_step3.json`、`p1_05_and_block10_step3.json`、`a2_60m_hold_and_a1_short_tf_step3.json`、`ATTEMPT_LEDGER_STEP3.jsonl`、`REPORT_STEP3.md`、`E03_STEP3_REVIEW.zip` |

- **云端复验包脱敏红线（`E03_STEP*_REVIEW.zip`）**：**严禁包含任何 `.parquet / .npz / .npy / .pt / .pkl / .csv` 原始行情、特征矩阵切片、逐事件标签明文或 `d_only_cache / d_only_local` 文件！** 包内纯标准库校验器 `e03_step*_verify.py` 必须支持在无第三方依赖的干净 Linux `x86_64` 环境独立运行 `verify`、`tamper-test`（`>= 12` 项重签清单篡改反测）、确定性 `REPORT_STEP*.md` 逐字节重建与 `unittest` 契约单测（`0` 符号链接、`0` 个人绝对路径）。交付并推送独立审阅分支后**立即停机**。
