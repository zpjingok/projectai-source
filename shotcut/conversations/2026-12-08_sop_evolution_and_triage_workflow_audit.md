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

---

### 5.3 `厂形` 广角多均线关系、跨周期同构与持仓离场专项解剖（2026-12-08 追问实证）
- **输入剪贴板核对**：ZPJ 粘贴的 4 段纸浆 `SP2701 15m` 临时标注因剪贴板未刷新，全部重复为第 1 段不流畅厂形 `2026-12-03 10:00 @ 4755 ~ 2026-12-04 09:15 @ 4626.4`（对应收件池 `TRG-0127`，同波段连环厂形含 `TRG-0125 s30m MA10`、`TRG-0126 s30m MA20`、`TRG-0128 15m MA20`、`TRG-0129 15m MA35`）；第 2 段后续流畅下跌厂形与第 3~4 段半周期同构 `MA20` 时间戳尚未传入。
- **脚本与完整报告**（严格锁定 `<= 2024-12-31` `419,357` 笔离线缓存，`0` 弹匣消耗，`1.07s`）：
  - 脚本：[`run_chang_wide_anatomy.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_chang_shape_wide_anatomy/run_chang_wide_anatomy.py)
  - 报告：[`chang_wide_anatomy_report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_chang_shape_wide_anatomy/chang_wide_anatomy_report.md)（JSON：[`chang_wide_anatomy_result.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_chang_shape_wide_anatomy/chang_wide_anatomy_result.json)）
- **四项核心实证发现**：
  1. **跨周期同构与「小线厂形别急进、等大一级邻线梯队接住」获九年数据实证**：
     - 纸浆 `TRG-0125`（`s30m MA10`，300 分钟窗）与 `TRG-0128`（`15m MA20`，300 分钟窗）在冻结 18 维空间余弦相似度达 **`0.8348`**。
     - 在 `<= 2024` 厂形邻域内，各周期**最快线梯队全数亏损**（`5m/10m` 的 `MA5-10-20` `-0.0522R`、`MA10-20-35` `-0.1071R`；`15m/30m` 的 `MA5-10-20` `-0.0099R`）；一旦**切入高一级同构梯队**（`5m/10m` 等到 `MA20-35-50` **`+0.1016R`**，或 `15m/30m` 等到 `MA10-20-35` **`+0.1567R`** / `MA20-35-50` **`+0.1554R`**，或 `60m/120m` **`+0.2019R`**），全部翻正。
  2. **大均线大河背景（`MA120-MA250`）与低波蓄势是跨市场最稳健分水岭（`4/4` 轨道 100% 同向）**：
     - 纸浆 `12-03` 首段死厂形（`TRG-0127`，严格截断至窗口末端零前视）呈现：**逆大河（`-0.70`）+ 单波急跌透支（`+1.21`）+ 末端触发 K 极弱（`-1.97`）**。
     - 在 `<= 2024` 非重叠真实合约厂形邻域内，白盒要求「中慢线顺排 + 前期蓄势 + 不逆大河 + 触发 K 不弱」对比反面组：`15m+30m` 十五品种由 `-0.0470R` 升至 **`+0.2209R`**（`+0.268R/笔`），单 `15m` 由 `-0.0793R` 升至 **`+0.1074R`**，纸浆 `SHFE.sp` 历史专项由 `-0.3325R` 升至 **`+0.0602R`**（`+0.393R/笔`）。
  3. **定位出现有 18 维对「圆顺 S 弧 vs 急跌死横扣抵（厂形）」的精确几何盲区（满足 `SOP Step 4` 盲区客观条件）**：
     - 厂形紧邻球内部同时混有高比例真肥尾（`15m` `24.5%`、`5/10m` `25.8%`）与高比例速死（`42%~45%`），但冻结 18 维的 5 折时间分块样本外区分度仅 **`0.475 ~ 0.551`**（`15/30m` 为 `0.5062`、外盘 `0.4749`，`< 0.54`）。
     - **数学根因**：现有 18 维只算 `t` 时刻均线点位差与 3 棒斜率；当价格 2 根急跌后死横 10~20 根时，窗口扣抵仍把快中慢线拉开，导致死厂形 `TRG-0127` 的「三线顺排张角」高达 `+3.18`、「启动前蓄势比」高达 `+1.32` 并误落入主力趋势原型 `P0`。现有 18 维**缺少刻画「过去 `f~m` 根内均线位移来自价格持续圆弧推进 vs 价格停滞空转扣抵的比例」与「小线反向背离 vs 相邻慢线圆弧加速相位差」**的特征（当前维持 18 维冻结，`N_trials = 4` 未动，待 ZPJ 拍板是否按 SOP Step 4 试写 1~2 个连续纯 OHLC 耦合特征走三门盲审）。
  4. **入场后持仓与动态离场边界**：
     - 厂形邻域冲 `+1.5R` 后回吐归零率在 `5/10m` 高达 `19.8%`、`15m` 达 `15.6%`，而 `60/120m` 仅 `9.3%`。
     - `60/120m` 国内 1 手波段持仓遇次级小厂形**严禁盘中早砍**（宽吊灯 `+0.2019R` 最优，单手盘中棘轮已由 `v5.9.3` 与 `KF-16` 证伪）；`5/10m` 低摩擦六品种须靠大一级 `MA20-35-50` 同构配阶梯锁利；单 `15m` 裸做厂形性价比极低（宽吊灯仅 `+0.0306R`、95% 缩尾 `-165.3R`），应作观察周期等待大一级邻线成弧且顺大河再入场。

---

### 5.4 两项多均线动态耦合新特征三门盲审（`REJECT`，维持 18 维冻结）与纸浆三周期（`15m/s30m/s60m`）谜底闭环
- **交付物与代码**：
  - 纯 OHLC 候选探针模块与对抗单测：[`chang_dynamic_probes.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/chang_dynamic_probes.py) + [`test_chang_dynamic_probes.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/tests/test_chang_dynamic_probes.py)
  - 三门盲审与纸浆三周期核对报告：[`chang_dynamic_3gate_report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_chang_dynamic_2probes_3gate/chang_dynamic_3gate_report.md)（JSON：[`chang_dynamic_3gate_result.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_chang_dynamic_2probes_3gate/chang_dynamic_3gate_result.json)）
  - 只增不删账本更新：[`runs/evolution_ledger.jsonl`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/evolution_ledger.jsonl)（新增试次 `#5`、`#6`，累计 `N_trials = 6`，`0 PASS / 6 REJECT`，核心特征池保持 **`18 / 24` 维冻结**，`0` 弹匣消耗）。
- **三门盲审客观裁决（`<= 2024-12-31` `39,257` 笔非重叠真实合约与外盘事件，`18` 维复算对齐误差 `< 2.5e-7`）**：
  1. `ma_scurve_vs_rolloff_score`（邻线圆弧加速 vs 厂形空转扣抵度）：`F1` 通过（零前视、镜像/尺度 `<1e-12`），`F2` 通过（最大秩相关 `0.309`、`VIF = 1.49`），**`F3` 驳回**（厂形盲区 Top-15% `ΔAUC = -0.0007`，国内 `-0.0172` vs 外盘 `+0.0030` 反向；五/十分钟低摩擦厂形区虽国内外同向 `+0.0827R`，但 `p=0.1359` 未过显著线；全局池反而负偏 `-0.0614R` 说明中线已加速后再追反吃亏）。
  2. `sub_mid_ma_phase_coupling`（小线本线邻线动态相位与消化度）：`F1` 通过，`F2` 通过（最大秩相关 `0.506`、`VIF = 2.02`），**`F3` 驳回**（厂形盲区 `ΔAUC = -0.0000`，`p=0.8310`，国内外反向）。
  - **SOP 价值兑现**：用 42 秒科学盲审直接证伪了“靠写更复杂的局部均线弧度/扣抵微分公式就能预测盘整何时突破”的错觉，避免了手写无效补丁滤网。
- **纸浆 `SP2701`（`2026-12-03 ~ 12-07` `15m / s30m / s60m` 同一趋势三阶段）只读无结局核对真相**：
  - ZPJ 补发的纸浆案例实为同一段下跌中继从 **150 分钟窗（`s30m MA5` / `15m MA10`）→ 300 分钟窗（`s60m MA5` / `s30m MA10` / `15m MA20`）→ 600 分钟窗（`s30m MA20` / `15m MA35` / `s60m MA10`）** 逐级向上追平消化的三阶段过程。
  - **不需要任何新特征，现有冻结 18 维白盒 `Preset A (60m C0)` 已经完美区分这三阶**：
    - 第 1 阶 `15m MA10`（`12-04 09:15`）：`大河顺逆Z = -0.67`（< `-0.25` 否决）、`触发K质量Z = -3.34` → **白盒直接拦截**；
    - 第 2 阶 `15m MA20`（`12-04 21:00`）/ `s30m MA10`（`12-04 14:15`）：周期未达 `60m`，且 `大河顺逆Z = -0.39 / -0.22`、`触发K质量Z = -2.13 / -1.43`（死横无顺向点火）→ **白盒继续拦截**；
    - 第 3 阶 **`s60m MA10`（`12-07 13:45~14:15`）**：三天横盘使均线升维至 **`60m` 主波段级**，`大河顺逆Z` 修复至 **`-0.11 >= -0.25`**，`蓄势压缩Z = +0.90 > 0`，`三线张角Z` 从虚胖 `+3.03` 收敛至健康 **`+1.30 > 0`**，且 **`触发K质量Z` 首次翻正至 `+0.33 > 0`** → **白盒唯一放行，恰好卡在 `12-07 14:15 -> 12-08 22:30` 流畅下跌起爆点**。

---

### 5.5 收件池其余 6 组正向好形态族（附勺子追高负例）2024 年前双轨批量快查总账（`1.62s` · `0` 弹匣消耗）
- **总报告与脚本**：
  - 总报告：[`batch_summary_report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_triage_good_patterns_batch/batch_summary_report.md)（JSON：[`batch_summary_result.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_triage_good_patterns_batch/batch_summary_result.json)，脚本：[`run_batch_triage_audit.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_triage_good_patterns_batch/run_batch_triage_audit.py)）
- **核心分层结论（真金 vs 已覆盖主粮 vs 肉眼错觉陷阱 · 含 `good_ma_smooth_arc_benchmark` 混标去污重要修正）**：
  1. **【重要去污修正】`圆弧均线正向标杆`（`TRG-0084/0087/0088/0089`）存在顶底方向混标，拆分后揭示两条清晰真相**：
     - 原始 4 条均为原油 15 分钟：`TRG-0088`（MA20 底弧）与 `TRG-0089`（MA10 底弧）确为**主升前做多圆弧蓄势底**；但 `TRG-0087`（MA20 饱满圆弧顶，末端斜率 `-0.235`）与 `TRG-0084`（MA35 涨完 62 根全程顶弧，末端斜率 `-0.102`）实为见顶拐弯弧度示意，池内 `direction` 误标成了 `long`。
     - **纯左侧圆弧底去污单测（`0088+0089`，已标记原“纯圆弧底=+0.616R”为混标假象作废）**：余弦相似度高达 `0.915`，但 2024 年前国内 `60+120m` 仅 **`+0.0113R`**、外盘 **`-0.1553R`**；即便将 `0087` 修正为空单圆弧顶合并三样本，国内 `60+120m` `+0.1747R`、全周期 `-0.1924R`、外盘 `-0.0736R`——再次证实 `KF-10`（纯左侧逆大均线抄圆弧顶底跨市场无优势，不单独白盒立项）。
     - **真正赚钱的意外发现（`P3`「顺宏观大河收口浅蹲潜伏区」）**：原 4 条混标之所以在 `60+120m` 跑出 **`+0.6160R`**（缩尾 `+35.0R`，去前二 `+26.9R`，`11/14` 品种正）且外盘 C-01 紧核心 **`+0.4063R`**，是因为质心恰好落入了纯历史原型 **`P3`（大均线顺向 `+0.67` + 快中均线回踩收拢未张口 `-1.00` + 未拉大K追高 `-1.83`）**；另有无混标的 **年轻初生大河细轨与级联圆弧**（`17` 条，[`报告`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_triage_good_patterns_batch/youth_orbit_rail_cascade_17/fast_query_report.md)）国内 `60+120m` **`+0.2470R`** 且外盘 **`+0.1995R`** 双正。两套 Top-10 看盘抽查清单均已导出至 [`spotcheck_twins_guide.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_clean_arc_bottom_spotcheck/spotcheck_twins_guide.md)。
  2. **国内中大周期已覆盖主粮（禁下放短周期/外盘）**：
     - **大均线细轨加十均线大 S 弯**（`4` 条，[`报告`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_triage_good_patterns_batch/macro_rail_big_ma10_s_4/fast_query_report.md)）：余弦 `0.93` 极高凝聚，直落 **`P0`**（即现役 `Preset A` 主力区），国内 `60+120m` **`+0.3461R`**（去前二 `+7.4R`），但 `5/10m` `-0.3854R`、外盘 `-0.1216R`。
  3. **照妖镜当场排雷的「肉眼错觉陷阱」（直接证伪封存，免写亏损策略）**：
     - **双线 S 弯加好 K 共振触发**（`5` 条，[`报告`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_triage_good_patterns_batch/two_ma_scurve_goodk_cotrigger_5/fast_query_report.md)）：机器认得极准（余弦 `0.70`，归 `P1`：无前期蓄势 `-0.73` + 深回调 `+0.72` + 逆/远 MA120 `-0.65` + 单根大K追高 `+0.63`），九年次棒开盘**四轨全亏**（国内 `60+120m` **`-0.5871R`** `13/15` 品种负、全周期 `-0.2432R`、`5/10m` `-0.0465R`、外盘 `-0.0538R`）→ **`ILLUSION_OR_NOISE_REJECT`**（再次印证 `KF-07` 无蓄势大均线托底的局部小 S 弯加强 K 必亏）。
  4. **负例收口**：**末期过热五均线勺子追高**（`4` 条，[`报告`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_triage_good_patterns_batch/late_overextended_ma5_spoon_chase_4/fast_query_report.md)）在外盘确系重灾区（`-0.2277R`），但在国内 `60+120m` 仍为 `+0.2606R`，同禁国内波段硬拦。

---

### 5.6 按 ZPJ 拍板落地：池内顶弧标签去污 + 白盒收编 `Preset C`（顺大河收口圆弧浅蹲 `SwingRiverSquatArcFSM`）及双轨七项必报体检
1. **收件池去污落盘**：[`triage_samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/triage_samples_pool.json) 中 `TRG-0084`、`TRG-0087` 已修正为 `direction="short"`、`family="ma_smooth_top_arc_shape_demo"`、`issue_type="morphology_shape_demo"`（保留 `raw_direction_before_20261208_fix` 与 `raw_family_before_20261208_fix` 审计字段），确保 `good_ma_smooth_arc_benchmark` 不再混入顶弧。
2. **白盒五态机收编与目录挂接（零新增第 12 类底层状态机，5 个显式无量纲参数 `<= 5`，零 `>=2025` 信息回流）**：
   - 代码与文档：[`distilled_presets_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/distilled_c0_microvalley_fsm/distilled_presets_v1.py)、[`__init__.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/distilled_c0_microvalley_fsm/__init__.py)、[`FORMULA.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/distilled_c0_microvalley_fsm/FORMULA.md)、[`test_distilled_presets_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/distilled_c0_microvalley_fsm/test_distilled_presets_v1.py)（`6/6 OK`），并正式挂入 [`CANONICAL_10_CATALOG.md` 1.2 节](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/CANONICAL_10_CATALOG.md#L28-L35)。
   - **5 个显式自由参数（`SwingRiverSquatParams`）**：`min_htf2_align=0.50`（大河顺向）、`min_fan_order_score=0.10`（中慢轨未破）、`min_fm_gap_norm=-1.00`（上限固定为物理水下零界 `fm_gap_norm <= 0.0`，与 `Preset A` 的 `>= +0.05` **100% 物理互斥、同棒重叠 = 0**）、`max_f_slope_norm=0.15`（圆弧初拐低速）、`max_k_trigger_quality=0.80`（禁追巨幅大 K）。
   - **重要机制自锁排雷（改参试次 `1/3` 如实记账）**：首版试挂突破席位用的 `BC1_ACTIVE_COIL`（未破拧绳箱否决）与 `TYV(20,35,50)`（20 穿 35 破脊梁否决）出现典型一类同尺度自锁——浅蹲潜伏恰恰在均线收敛贴合、未拉破箱大 K 且 `(20,35,50)` 的 `MA20 <= MA35` 时入场，导致外盘 `27` 笔 `+0.661R/笔` 精华单被自身锁死（保留为 `SRS_F2` 消融对照：国内仅 `36` 笔 `+2.33R`）。主推版 `SRS_F1` 解除同尺度自锁（仅拦高潮离轨急冲）后双轨全面释放。
3. **`<= 2024-12-31` 双轨七项必报体检结果**（报告：[`preset_c_whitebox_report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_preset_c_river_squat_whitebox_audit/preset_c_whitebox_report.md)，JSON：[`preset_c_whitebox_result.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_preset_c_river_squat_whitebox_audit/preset_c_whitebox_result.json)，`0` 弹匣消耗）：
   - **国内十五品种 `60m+120m`（宽吊灯，12h + C-01 独立事件去重）**：
     - **`Preset C (SRS_F1)` 单跑**：`192` 笔，1 跳 **`+60.89R`（`+0.3171R/笔`）**，2 跳 **`+57.94R`（`+0.3018R/笔`）**；最大回撤 `17.20R`（**`MAR_R = 0.417`**，最长回撤 `908` 天）；**剔除前 5% 大单后仍净赚 `+6.14R`**（95% 缩尾 `+25.14R`）；真止损率 `55.2%`（均穿损 `0.058R / 0.075R`）；`60m`（`106` 笔 `+33.35R`）与 `120m`（`86` 笔 `+27.54R`）均衡，`10/15` 品种正，去前二品种 **`+28.13R`**（15 品种中位 `+1.66R`）；相对简单基准单笔增量 `+0.2336R`。
     - **`Preset A + Preset C` 正交组合**：同棒重叠 **`0` 笔**；合并去重后 `707` 笔，1 跳净 R 由 `+89.79R` 跃升至 **`+147.22R`**（2 跳 **`+138.61R`**），95% 缩尾由 `+0.85R` 跃升至 **`+20.72R`**，去前二品种由 `+41.86R` 翻倍至 **`+85.78R`**（`12/15` 品种正，中位 `+8.04R`），**`MAR_R` 由 `0.397` 提升 `+40%` 至 `0.556`**！
   - **外盘 `XAUUSD / OILUSD` `60m+240m`（2021–2024，12h + C-01 独立事件去重）**：
     - **`Preset C (SRS_F1)` 单跑**：`56` 笔，**半仓 2R + 半仓宽吊灯** 1 跳 **`+17.01R`（`+0.3038R/笔`）**、2 跳 **`+15.75R`**，最大回撤仅 **`4.27R`**（**`MAR_R = 1.071`**，最长回撤仅 `162` 天），**剔除前 5% 大单后仍赚 `+5.85R`**，金油 **`2/2` 全正**（中位 `+8.51R`）；纯宽吊灯更是达 **`+21.55R`（`MAR_R = 1.222`）**。
     - **关键风险发现（严禁外盘挂 `Preset A`）**：`Preset A`（张口追突破）在外盘 `60/240m` 12h 去重下 `174` 笔亏 **`-37.02R`**（对齐 `KF-09` 外盘追突破易挨假破扫损），故**外盘波段应单独由 `Preset C` 潜伏席位挑大梁，国内波段则采用 `Preset A + Preset C` 双正交席位并跑**。

---

### 5.7 口径修正与两段式实证：「前置 `MA35` 圆弧筑底 → 后置 `10-20-35` S弯 / `20-35` 双轨回踩」2024 年前双轨对照
- **纠正上轮快查口径偏差**：上轮 `seed_fast_query.py` 在测 `TRG-0088/0089` 时，默认把圆弧高亮窗末端当作直接开仓点（裸抄逆势圆弧），未反映 ZPJ 真实交易逻辑（`MA35` 圆弧只是第一阶段筑底前置背景，真正开仓须等第二阶段 `10-20-35` 走出 S 弯或 `20-35` 形成双轨回踩）。
- **报告与脚本**（`<= 2024-12-31` 真实主力合约 + 外盘双轨，`0` 弹匣消耗）：
  - 报告：[`post_arc35_report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_post_arc35_scurve_orbit_audit/post_arc35_report.md)（JSON：[`post_arc35_result.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_post_arc35_scurve_orbit_audit/post_arc35_result.json)，脚本：[`run_post_arc35_audit.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_post_arc35_scurve_orbit_audit/run_post_arc35_audit.py)）。
- **九年双轨定量结论**：
  1. **两段式确实显著好于“裸进圆弧”与“无圆弧 V 反双轨”**：
     - 逆大均线时**裸进圆弧**（未等 S 弯或双轨）：国内 `60+120m` `908` 笔亏 **`-0.0253R/笔`（1跳 `-23.0R`，2跳 `-31.4R`，肥尾率仅 `5.8%`，`11/15` 品种亏）**；`15+30m` `1764` 笔亏 **`-0.0269R/笔`（1跳 `-47.4R`，2跳 `-76.7R`）**。
     - 改为**前置 `MA35` 圆弧 → 后置 `10-20-35` S弯**（早段逆大河）：国内 `60+120m` `164` 笔翻正至 1跳 **`+0.0458R`（`+7.5R`）**、2跳 **`+0.0323R`（`+5.3R`）**，肥尾率翻倍至 `11.0%`；`15+30m` `395` 笔亦翻正至 1跳 **`+0.0392R`（`+15.5R`）**、2跳 `+0.0144R`（`+5.7R`），`9/15` 品种正。
     - 改为**前置 `MA35` 圆弧 → 后置 `20-35` 双轨回踩** vs **无 `MA35` 圆弧 V 反双轨回踩**：早段有 `MA35` 圆弧铺垫时，国内 `60+120m` 1跳 `+0.0073R`（`+2.0R`）、外盘 `60+240m` **`+0.0610R`（`+6.0R`，`2/2` 全正）**、外盘 `30~240m` **`+0.0698R`（`+12.2R`，`2/2` 全正）**；反之**无 `MA35` 圆弧的 V 反双轨回踩**在国内 `60+120m` 暴亏 **`-0.2746R/笔`**（速死率 `54.2%`），外盘 `30~240m` 暴亏 **`-0.4381R/笔`**，证实 `MA35` 圆弧确为双轨回踩防 V 反假底的必要前置底座。
  2. **厚利主仓归属拆解——`+82.0R` 中有 `+80.0R` 来自「顺大河段」，逆大河早段仅剩薄利鸡肋**：
     - 全阶段 `MA35` 圆弧 → `20-35` 双轨回踩在国内 `60+120m` 共 `542` 笔赚 **`+82.0R`（1跳 `+0.1512R/笔`，2跳 `+75.4R`，去前二品种 `+18.5R`，`10/15` 品种正）**；
     - 拆开看：**逆大河早段（`htf2 < 0.50`）** 占了一半笔数（`274` 笔），却只赚 **`+2.0R`**（2跳 `-1.4R`，95% 缩尾 `-39.5R`，去前二品种 `-32.5R`）；而**顺大河段（`htf2 >= 0.50`）** 另 `268` 笔独揽 **`+80.0R`（1跳 `+0.2985R/笔`，2跳 `+76.8R`，去前二品种 `+51.0R`）**！同理外盘早段做 `10-20-35` S 弯追涨仍亏 `-0.0527R ~ -0.1706R`。
  3. **架构收口决定（2026-12-08 ZPJ `1 ok` 确认锁死）**：
     - 样本规程层面：已将「前置慢线圆弧锚点纪律」正式固化入 [`docs/AGENT_SAMPLE_EVOLUTION_SOP.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/docs/AGENT_SAMPLE_EVOLUTION_SOP.md#L34-L35)——确认 `MA35` 圆弧是**阶段一前置背景（Setup）**而非直接开仓点，后续标注可交易圆弧样本时须将时间锚点落在阶段二右侧确认棒（`10-20-35` S弯或 `20-35` 双轨回踩触发棒），仅画弧度而无右侧触发锚点者统一标为 `morphology_shape_demo`（禁顶底混标）。
     - 席位层面：**不额外新开“逆大河早段圆弧后 S 弯/双轨”实盘/主组合席位**（早段逆大均线单笔仅 `+0.01R ~ +0.05R`、去前二为负，拓扑保留在 [`CANONICAL_10_CATALOG.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/CANONICAL_10_CATALOG.md) 第 5 类 `ma2035_orbit_v2` 与第 6 类 `seq_arc_cascade_v2` `SAC2_F2` 备查）；波段交易火力聚焦顺大均线的 **`Preset A`（顺大河突破，仅国内）+ `Preset C`（顺大河收口圆弧浅蹲，国内与外盘双通）**，直接吃下那 `+80.0R`（`+0.30R/笔`）主肉段。



