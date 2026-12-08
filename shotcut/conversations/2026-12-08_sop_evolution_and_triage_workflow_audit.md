# 《Agent 样本投喂与特征递归进化 SOP》审查与 `Triage` 日常收样流衔接评估

> **审查日期**：2026-12-08｜**审查对象**：待评规程 `SL-SOP-EVOLUTION-20261208` × 仓库现行自学习机 [`phase3_atlas/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/)（`v6.0.3`）× 日常暂存收件池 [`triage_samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/triage_samples_pool.json)（[Triage Samples Automation](conversation://feb48d76-23e0-48ae-8a58-c27fd43566be)）
> **冻结与弹匣状态**：纯只读审阅，未改动任何代码、配置或样本数据；全市场样本外弹匣 `0` 消耗。
> **核心裁决**：**核心范式（少样本种子 + 九年真实合约照妖镜 + 防窥探 + 试次记账）明显优于旧模式“看图手写硬阈值”；但该 SOP 原文停留在旧 `v6.0.2` 口径，存在 5 处与现有代码、实证及 `Triage` 日常收样流的硬冲突，不可原样照搬落盘，需修订瘦身并补一个轻量离线快查适配器后再启用。**

---

## 一、核心判断：相比以前“看图写规则”，这套方式到底哪里更有效？

| 维度 | 旧方式（看图归纳 → 手写 `.py` 阈值） | SOP 倡导的新方式（少样本种子 → 九年历史对照） | 实证依据与真实收益 |
| :--- | :--- | :--- | :--- |
| **样本利用效率** | 需攒几十张图反复肉眼找共同点，极易陷入幸存者偏差（`KF-27`） | `1~5` 张直觉种子即可投射进 `2016–2024` 九年历史召回近邻真假单同台对质 | `v6.0.3` 一次性将 7 个手工簇中的 6 个伪形态（`C1~C6`）直接证伪，只留跨市场真金 `C0`（十五标准品种 `60m+120m` 次棒开盘 `2t = +0.3134R`） |
| **防过拟合与零偷看** | 凭近 1~2 个月亏单加硬滤网（`KF-26`：坏单理由 `0/7` 有效，反杀肥尾） | 物理剥离结局字段、锁死 `<= 2024-12-31`、用真实主力合约（去跨期贴水）与外盘双轨验真 | 避免把连续指数假盈利（如 `C3` 合约留存崩塌、外盘双负）误当真边际 |
| **试次防作弊** | 隐性试错几十轮只报最好的一次 | 强制写只增不删的 `evolution_ledger.jsonl` 累计试次，纳入多重检验惩罚 | 仓库目前缺该账本，补建可从根源堵住“试百次撞大运”漏洞 |

**结论**：如果只看“**用自学习机当照妖镜快速证伪盘感、禁止看图直接写硬阈值**”这一半，**确实比以前更有效**；但如果把原文的**另一半（每批样本触发全量重跑 + 解锁递归写新几何公式扩到 24 维 + 直接往 `AGENTS.md` 硬贴）**原样照搬，反而会拖慢节奏并把精力重新引回已经证伪的死胡同。

---

## 二、逐项硬伤核查（5 处不可原样照搬的代码与方法论冲突）

### 冲突 1：SOP 停留在旧 `v6.0.2` 基线，与刚落盘的 `v6.0.3` 实证直接打架（3 处过时）
1. **仍在力推“递归写新几何公式（18 → 24 维）”，但实证已证明纯 OHLC 入场预测力见顶**：
   - 核查 [`formula_gap_verdict.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/formula_gap_verdict.json)：在 `47,160` 笔撕裂邻域样本上，SOP 点名的 4 项跨周期/往前 500 棒探针（`lookback500_neckline_pos`、`upper_tf_closed_candle_score`、`sub_tf_micro_stop_compression`、`triad_tf_slope_coherence`）**`0 / 4` 通过三门**（最大 `ΔAUC = +0.0022`，远低于 `+0.02` 门槛，且 3/4 探针在国内合约与 MT4 外盘方向相反；`admitted_probes_for_v61 = []`）。
   - 更危险的是，SOP 的盲区阈值 `tear_index >= 0.44` 且 `local_18d_oof_auc < 0.54` 在当前 `Cluster_2`（`tear = 0.4422`, `auc = 0.5105`）和 `Cluster_4`（`tear = 0.4579`, `auc = 0.5254`）上属于**常态触发**——纯价格单笔趋势交易天然存在约 22% 肥尾 + 43% 速死的二峰结构，按该阈值放行，Agent 会被反复误触发去造新公式，违背 [`自学习审阅`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-12-08_self_learner_first_principles_architecture_review.md#L98)“停止手写新几何指标”的硬结论。
2. **遗漏 `v6.0.3` 刚补上的 3 道防假盈利硬锁**：
   - SOP 仍写旧版 `v5.9.3` `781` 段合约，未强制要求 `v6.0.3` 已落地的：① **`next_open` 次棒开盘撮合 + 涨跌停递延 + 尾随止损收盘夹紧**（旧版 `close[t*]` 虚高）；② **宪法十五标准品种 `All_15`（彻底剥离沪金 `au`、沪银 `ag`）** 与去前二品种净 R；③ **纯 `<= 2024` 零偷看原型库 [`centroids_2016_2024_pure.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/centroids_2016_2024_pure.json)**（旧 `C0..C6` 质心有 `620/632 = 98.1%` 来自 `2025–2026` 人工样本，仅可作查询参考，不可带入策略训练）。
3. **离场红线与国内 1 手物理约束 + 短周期微谷实证冲突**：
   - SOP 红线 5 规定出场只许用 `2R` 固定框、`3p` 宽吊灯、或“半仓 `2R` + 半仓宽吊灯”。但：
     - 国内 `60m/120m` 常规本金单笔只能开 **1 手**，物理上拆不出 `0.5 + 0.5`（[`自学习审阅`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-12-08_self_learner_first_principles_architecture_review.md#L52-L53)已锁定用「账户级双工种独立组合」破解，仅 MT4 支持 `0.01` 手拆仓）；
     - `v6.0.3` 在 `2021–2024` 低摩擦六品种 `5m/10m` 微谷（`WB_SHORT_5M10M_02`）上实测 **阶梯锁利 `step_lock_short`** `2t = +0.3079R`（缩尾 `+17.1R`），而同组 `3p` 宽吊灯为 `-0.2284R`（[`v6.1 审查纪要`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-12-08_v61_relay_spec_necessity_review.md#L20)）。按 SOP 红线 5 会把已验证有效的短周期阶梯锁利误禁。

### 冲突 2：与日常 `Triage Samples Automation` 收件池存在 4 重断层（当前完全接不上）
实查 [`triage_samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/triage_samples_pool.json)（截至 `2026-12-08` 共 **`129` 条**，其中待研 `109` 条）对照 [`sample_loader.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/sample_loader.py#L1314-L1430)：

| 断层点 | `triage_samples_pool.json` 实况 | `phase3_atlas` / SOP 预设 | 直接接上的后果 |
| :--- | :--- | :--- | :--- |
| **1. Schema 格式** | `0/129` 条顶层含 `contract_id`，`0/129` 条含 `ma_segments`；真实 OHLC 存在 `triage_bars/TRG-*.json`（中位数 `795` 根，最小 `564` 根，足够算 18 维） | `load_manual_samples` 强依赖 `strategy-research-v2` 的 `S-*.json` 结构与本地主行情库 | 直接喂给 `--seed-samples-dir` 会大面积解析失败或 `missing_market_data` |
| **2. 样本极性错配** | **`83/129`（`64.3%`）为负样本/禁入/离场/Bug**（单 `bad_ma_chang_shape_catchup_zone` + `厂形` 就占 `47` 条，`ma_puff_shrink_momentum_decay` `10` 条，离场 `10` 条，`suspected_bug` `8` 条）；明确正向好入场仅约 `20+` 条 | SOP Step 1~3 默认种子全是“想做的正向入场机会”，以 `2t > 0` 为通过标准 | 把 `47` 条“厂形禁入”按正向入场跑完会报“负期望禁区”，却**回答不了核心问题：在现役策略触发条件下撞上它是否真的失血、软降权会不会误杀肥尾** |
| **3. 周期与标的覆盖** | **`63/129`（`48.8%`）为 `<=15m` 短周期**（`1m:4, 3m:13, 5m:23, 10m:19, 15m:26`）；另有 `24` 条合成周期 `s*`、`9` 条股指 `SSE.000852`、`6` 条空方向 | 主历史池仅覆盖国内 `15m/30m/60m/120m` + `5m/10m` 通道 + MT4 `30m/60m/240m` | 约半数日常标注的 `1m/3m/s30m/SSE` 样本无法对齐主池历史孪生 |
| **4. 触发粒度** | 收件池核心纪律是“随手存、攒够 `>=10` 条同族再研究”，靠 [Triage Samples Automation](conversation://feb48d76-23e0-48ae-8a58-c27fd43566be) 自动归一化族名与补方向 | SOP 要求每喂 `1` 张图就走完 6 步全套流水线 | 日常交互负担反增，且对单张杂散图过早做统计裁定（`N=1` 质心噪声大） |

### 冲突 3：工程上缺少“离线缓存快查 CLI”，当前每跑一次需 `31` 分钟且会覆盖缩放器
- 核查 [`run_v60_atlas.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/run_v60_atlas.py#L308-L360) 与 [`audit_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/audit_manifest.json#L5)：
  - `run_v60_atlas.py` **没有持久化保存 9 年历史特征池**，也**没有只读加载已有 `scaler_2016_2024.json` 的增量查询模式**；
  - 每次执行都会从头重扫 `33` 品种连续指数 + `1,294` 段真实单主力合约 + `309` 段 `5m/10m` + MT4，**单次运行耗时 `1,870.69` 秒（31.2 分钟）**，并在第 354–360 行重新拟合写入 `scaler_2016_2024.json`；
  - SOP 要求的 `runs/evolution_ledger.jsonl` 与 `docs/` 目录目前在仓库内均**尚未创建**。

### 冲突 4：与根目录 `AGENTS.md` 的数据切分条款存在书面打架风险
- 现行 [`AGENTS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/AGENTS.md#L16) 铁律 8 仍写着旧手工策略轨道的切分：`Design_2025_2026` 开发、`Val_Pre2025`（2016–2024）闭卷只看一次；
- 而 `self_learner` 与本 SOP 使用的是 [`Split v2`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/self_learner_master_data_schedule_and_constitution_v2.md#L11-L18) 反向切分：`2016–2024` 开发、`OOT_2025 + Vault_2026` 闭卷；
- 若按 SOP 第五节直接往 `AGENTS.md` 顶部硬贴 3 行触发词，却不在 `AGENTS.md` 里同时注明“老手工策略回测（旧台账） vs 自学习机新轨道（`Split v2`）各自的数据锁边界”，后续跨对话 Agent 会因两条宪法互相矛盾而锁错年份。

### 冲突 5：仍指向已否决的 `v6.1` 有监督学习池，易造成策略栈分裂
- SOP Step 3 分支 ① 要求把真金样本“并入 `v6.1` 有监督学习池”；
- 但 [`v6.1 审查纪要`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-12-08_v61_relay_spec_necessity_review.md#L4) 已明确否决新建 `phase3_relay/` 黑盒/灰盒栈，改为直接把白盒边界收编进 `quant_lib/regimes/` 标准十一大状态机（如已落地的 [`distilled_presets_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/distilled_c0_microvalley_fsm/distilled_presets_v1.py)）并用 [`scale_isomorphic_dedup.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/scale_isomorphic_dedup.py) 在组合层去重。

---

## 三、推荐落地方案：把 `Triage` 收件池与 `v6.0.3` 接成「日常轻收集 + 10 秒快查验真」闭环

不推翻你现在顺手的 [Triage Samples Automation](conversation://feb48d76-23e0-48ae-8a58-c27fd43566be)，只需要做 **3 件小而硬的改造**：

```
[日常看盘] 随手标图 → triage_samples_pool.json + triage_bars/TRG-*.json
     │
     ▼  (继续用 Triage Samples Automation 自动清洗、归族、补方向、做四分流)
   ├── ① suspected_bug        → 直接进代码修复，不进自学习机
   ├── ② exit / stop 离场样本  → 归入离场诊断单变量对照，不进 18 维入场图谱
   ├── ③ negative 禁入样本     → 攒够 >=5~10 条同族 → 送快查机做【条件增量体检】
   │      (如 47 条厂形)         检验在 C0 / 现役触发下该近邻球是否真失血 + 软降权不伤 Top5% 肥尾
   └── ④ positive 好入场样本   → 攒够 >=3~5 条同族 → 送快查机做【<=2024 双轨照妖镜】
                                输出 All_15(next_open) + MT4 双轨期望、缩尾与 Top-20 孪生清单
                                仅真金且与现役 C0/Preset B 正交时，蒸馏白盒进 quant_lib/regimes/
```

### 具体要改的 3 处落地件（均 `0` 弹匣消耗）
1. **修订 SOP 为 `v6.0.3+` 精简实操版**（写清 5 条硬边界）：
   - 保留 4 条黄金纪律：禁止看图直接手写硬阈值、全量赢亏同台对质、100% 纯 OHLC、`<=2024` 零偷看 + `runs/evolution_ledger.jsonl` 试次记账；
   - **默认冻结 18 维特征**（删除把 `tear_index >= 0.44` 当常规解锁新公式的条款；仅当 ZPJ 抽查 Top-20 孪生图明确发现结构性漏特征且走完三门时才准试写 1 个候选公式）；
   - 强制对齐 `v6.0.3` 口径：**`next_open` 次棒开盘 + 十五标准品种 `All_15`（去金银）+ 纯 `<=2024` 原型库 + 区分中大周期宽吊灯 / 低摩擦短周期阶梯锁利 / MT4 分批止盈**；
   - 明确对接 `triage_samples_pool.json` 四分流（正入场 / 负禁入 / 离场 / Bug），且输出落脚点改为 `quant_lib/regimes/` 白盒收编（不再写已废弃的 `v6.1`）。
2. **补一个轻量离线快查工具（约 150~200 行，单次查询 `< 10` 秒）**：
   - 将 `<=2024` 十五品种真实主力合约（`15m~120m` + `5m/10m`）与 MT4 历史 18 维特征和次棒开盘结局落盘为只读 `.npz` 缓存，只读加载已冻结的 [`scaler_2016_2024.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/scaler_2016_2024.json) 与 [`centroids_2016_2024_pure.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/centroids_2016_2024_pure.json)；
   - 新增 `triage_pool` 适配器：直接读 `triage_bars/TRG-*.json`（已有 `564~1097` 根 K 线，免查外库），自动跳过无方向或非支持周期并给出明细，输出固定 5 项体检单（正样本报双轨期望，负样本报条件失血与肥尾误杀率）。
3. **仅在 ZPJ 确认后更新 `AGENTS.md`（不超 55 行上限）**：
   - 用 2 行在 `AGENTS.md` 明文划清“旧手工台账 vs 自学习机 `Split v2`”的区间边界，并指向修订版 SOP，避免跨对话 Agent 规则打架。

---

## 五、已按 ZPJ 拍板（选项 A）落地施工与实测结果（2026-12-08）

### 5.1 落地文件与校验指纹（零弹匣消耗）
1. **修订版规程（`v6.0.3+` + `Triage` 两阶段解耦版）**：[`docs/AGENT_SAMPLE_EVOLUTION_SOP.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/docs/AGENT_SAMPLE_EVOLUTION_SOP.md)（纳入“日常只管形态识别归档、攒簇后离线 10 秒快查、默认冻结 18 维、正/负样本分口径防误杀肥尾”）。
2. **只增不删多重检验账本**：[`runs/evolution_ledger.jsonl`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/evolution_ledger.jsonl)（已初始化并如实补登 `v6.0.3` 4 项跨周期探针试次：`N_trials = 4`，`0` 通过 / `4` 驳回，核心维度 `18/24`）。
3. **宪法双轨边界校准**：[`AGENTS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/AGENTS.md)（现 `39 / 55` 行）明文拆清“旧手工台账（`Design_2025_2026` / `Val_Pre2025`）”与“自学习机 `Split v2`（`<= 2024-12-31` 开发、`OOT_2025` / `Vault_2026` 零消耗）”，并挂接 SOP 与 `seed_fast_query.py` 为强制前置规程。
4. **10 秒离线快查与 `Triage` 收件池适配器**：[`quant_lib/self_learner/phase3_atlas/seed_fast_query.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py) + 对抗单测 [`test_seed_fast_query.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/tests/test_seed_fast_query.py)。
5. **一次性 `<= 2024-12-31` 只读离线缓存**：[`pre2025_fast_cache.npz`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz)（`59 MB`，`SHA256 = f90aa72faaaa0243...`）+ [`pre2025_fast_cache.meta.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/pre2025_fast_cache.meta.json)：
   - 覆盖 `419,357` 笔次棒开盘真实成交事件：国内 `All_15` (`15m~120m`) `170,123` 笔（`455/455` 段，`subbar_incomplete = 0`）+ 国内 `All_15` (`5m/10m`, `2021–2024`) `222,816` 笔（`309/309` 段，`1m` 仲裁残缺 `0`）+ 外盘 MT4 (`30m/60m/240m`) `26,418` 笔；同品种跨换月重叠违例 `0`；严格锁定 `max_domestic_close_ts = 1735656600 < 1735689600`、`max_mt4_close_ts = 1735678800 < 1735689600`。
   - 全套回归单测通过：`phase3_atlas` + `seed_fast_query` **`22/22 OK`**（`12.69s`），`e08_backtest/core_v1` **`17/17 OK`**（`45.75s`）；冻结缩放器与纯 2024 前原型库未改动。

### 5.2 实测结果：`厂形`（47 条）与 `鼓包衰减`（10 条）2024 前条件体检（单次耗时 `0.12s ~ 0.14s`）

| 形态族（`triage_samples_pool.json`） | 对齐/独立事件（跳过） | 18 维识别一致性与 Top-3 机器画像 | 低摩擦六品种 `5m/10m` 紧核 Top5%（阶梯锁利） | 外盘金油紧核 Top5%（宽吊灯） | 国内 `60m+120m` 紧核 Top5%（全池 / 纯 C0 内） | 核心实证结论 |
| :--- | :---: | :--- | :---: | :---: | :---: | :--- |
| **厂形**（`bad_ma_chang_shape_catchup_zone` + `厂形`） | `42/47` · `26` 独立（`5` 条未标方向跳过） | `MODERATE_SPREAD`（中位距离 `18.07`，中位余弦 `0.429`，主归 `P5/P0`）：前方摆动墙偏远(`+1.59`) / 快中线宽开口(`+0.86`) / 累计推进透支(`+0.57`) / 触发K弱(`-0.53`) | **`-0.1192R`**（硬禁少亏 `+121.0R`，缩尾 `+206.6R`，肥尾留存 `95.5%`） | **`-0.1002R`**（硬禁少亏 `+14.3R`，Top15% `+59.6R`，肥尾留存 `96.6%`） | **`+0.1824R` / `+0.4577R`**（硬禁少赚 `-44.1R / -17.9R`，C0 肥尾留存跌至 **`89.5%`**） | **强烈周期分化：短周期与外盘真失血，但国内中大周期反赚钱，严禁做全周期硬拦截** |
| **鼓包衰减**（`ma_puff_shrink_momentum_decay`） | `10/10` · `7` 独立（`0` 跳过） | **`COHESIVE_SINGLE_REGIME`**（中位距离 `12.27`，中位余弦 **`0.685`**，`80%` 落入紧核，主归 `P0`）：触发K极弱(`-1.15`) / 老龄趋势(`+0.84`) / 推进透支(`+0.74`) / 快线斜率与开口偏高 | **`-0.0904R`**（硬禁少亏 `+91.7R`，缩尾 `+177.3R`，肥尾留存 `96.1%`） | **`-0.0485R`**（硬禁少亏 `+6.9R`，Top15% `+29.6R`，肥尾留存 `96.3%`） | **`+0.3592R` / `+0.7082R`**（硬禁少赚 `-86.9R / -27.6R`，C0 肥尾留存跌至 **`85.3%`**） | **机器高度稳定认出该形态；同呈“短周期/外盘真失血 vs 国内中大周期吃大肉”，严禁中大周期拦截** |

- **完整拆表与 Top-10 历史孪生时间戳**：
  - 厂形报告：[`2026-12-08_chang_shape_47/fast_query_report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_chang_shape_47/fast_query_report.md)（JSON：[`fast_query_result.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_chang_shape_47/fast_query_result.json)）
  - 鼓包衰减报告：[`2026-12-08_puff_shrink_decay_10/fast_query_report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_puff_shrink_decay_10/fast_query_report.md)（JSON：[`fast_query_result.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_puff_shrink_decay_10/fast_query_result.json)）
- **后续常态用法（日常一键命令）**：
  - 平时继续在 [Triage Samples Automation](conversation://feb48d76-23e0-48ae-8a58-c27fd43566be) 随手收集与归类；任一族攒够样本后，运行：
    ```bash
    .venv/bin/python -m quant_lib.self_learner.phase3_atlas.seed_fast_query query-triage \
      --families "<族名>" --label "<中文标签>" --role negative_avoid \
      --out-dir runs/v60_phase3_sample_atlas/fast_queries/<目录名>
    ```
  - 耗时 `< 1` 秒出完整 5 项体检单，全程 `0` 弹匣消耗。

