# `self_learner` 自学习机器底座：第一性原理架构审阅与未来研究路线图（Carbon 独立复验版）

> **审阅日期**：2026-12-08｜**审阅视角**：用户终极目标（真实账户扣费后长期稳盈利、回撤与资金门槛受控、防遗忘人机协同）× 第一性原理
> **审阅范围**：[`quant_lib/self_learner/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/)（`v5.8.6 / v5.9.3` 主干）+ [`phase3_atlas/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/)（`v6.0.2` 图谱引擎）+ [`runs/v60_phase3_sample_atlas/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/) 实测产物
> **冻结保护状态**：`v5.8.6 / v5.9.3 / v6.0.2` 代码与落盘产物 **100% 原样未动**；全部金库弹匣 **0 消耗**（国内 `2025` 余 `2/3`、`2026` 余 `1/1`；MT4 `2025` 余 `2/2`、`2026` 余 `1/1`）。

---

## 一、站在终极目的看本质：这台机器做对了什么、核心瓶颈在哪里？

### 1.1 终极目的锚点（防跑偏标尺）
你的终极目的不是发表机器学习论文，也不是凑出一个复杂的几何特征库，而是解决两个非常具体的实战问题：
1. **账户级生存与复利**：在**你个人可承受的本金规模、最小整手约束、最大回撤深度与回撤持续期**内，构建扣真实双边成本（`1t` 主评 + `2t` 压力）后长期正期望的自动化交易组合。
2. **低认知负荷的人机闭环（适配防遗忘）**：你只负责输入**人类视觉直觉（画 `1~5` 张新样本）**和**实盘前向观察（正式影子 `#1~#26` + 预备役 `Incubator`）**；机器负责在九年真实历史里**快速证伪幻觉、召回孪生样本、定位老策略真失血区、并在不透支 `2025/2026` 闭卷弹匣的前提下孵化新策略或进化老策略**。

### 1.2 底座已真正过关、必须保留的三大硬核资产（KEEPERS）
1. **真实主力合约零拼接合成与微观子线仲裁底座**（[`archive_audit.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/archive_audit.py) + [`exit_learner.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/exit_learner.py)）：`1,227 / 1,227` 主力合约段由 `1m` 精确合成等长交易节 K 线，`D-75` 自校准 `5m` 子线锁实现国内真实合约 `subbar_incomplete == 0`、`C-01` 跨换月同品种零重叠、`C-05` 一字板拒单——彻底刺破了连续指数跨期贴水带来的虚假高收益幻觉（如 `v5.9.3` 指数 `Calmar 1.340` → 真实合约 `0.800`；`v6.0.2` `C3` 簇保持率跌至 `25.9%`）。
2. **零自由参数的机构级组合风控层 `G1+`**（[`portfolio_sim.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/portfolio_sim.py)）：分档残余风险权重（未保本 `1.00` / 保本 `0.50` / 锁 `1R` `0.35`）+ 9 组高相关产业链簇 `<= 1.0u` + 20 日滚动板块份额节流，在零调参下将真实合约回撤压至 `12.9% ~ 16.0%`、单板块风险占比锁死在 `<= 24.0%`。
3. **18 维纯 OHLC 三重视野坐标系与新公式三门否决器**（[`wide_context_features.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/wide_context_features.py) + [`formula_gap_detector.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/formula_gap_detector.py)）：严格满足因果、仿射多空镜像（`< 1e-10`）与正尺度不变性；更重要的是，Track 3 用 45.5 万笔真实合约数据给出了一个价值千金的**物理定论**——**纯 OHLC 单笔入场预测力已触及天花板**（国内真实合约 Runner vs Stop `AUC = 0.5525`、Runner vs Fade `AUC = 0.5208`，再往 500 棒大箱体和上下周期扩写 `P1~P4` 探针 `0/4` 过门，`ΔAUC <= +0.0021`）。这替你永久省下了“继续手写新几何指标 `.py`”的无底洞时间。

---

## 二、逐行审计查实的 5 大架构缺陷与代码级反例（推进下一步前必须先校准）

站在独立审查员视角逐行核对 `v6.0.2` 代码与落盘 JSON 后，查实当前底座在衔接“老策略进化”与“新策略实盘化”时存在 **5 处真实缺陷或结构断层**：

### 缺陷 1（严重 Bug · 直接扭曲老策略诊断）：影子信号硬编码 `(10, 20, 35)` 均线尺标 + 预备役结构未对齐
- **代码定位**：[`sample_loader.py` 第 1545–1550 行](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/sample_loader.py#L1545-L1550)、[`第 43–68 行`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/sample_loader.py#L43-L68)、[`第 1538 行`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/sample_loader.py#L1538)。
- **事实与反例**：
  1. `load_shadow_signals` 仅在输入记录显式含 `fms` 字段时才采用对应均线尺标，否则**一律强制回退为 `fms = (10, 20, 35)`**。实查 [`shadow_forward_archive.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/shadow_forward_archive.json) 全部 `3,880` 条记录，**100% 不含 `fms` 字段（`fms = None`）**！
  2. 这意味着原本运行在 `(5, 10, 20)` 尺标上的 `ZC510_*`、`ZP-5m10m_*`、运行在 `MA3/MA5` 微观拐头上的 `Run48_*`、以及含 `gear = 1/2/3` 三档不同齿轮的 `P-G120*` / `P-G10m*`，**全部被错拿 `(10, 20, 35)` 的尺子去量快中线开口度、鼓包收口比与趋势波次**！当 `MA5-MA10` 刚完成回调拐头时，`MA10-MA20` 往往还处于宽开口或深回撤相位，从而人为制造了“`ZC510` 44% 落入 `C6`、`P-G120` 47% 落入 `C6`”的尺标错位假象。
  3. 同时实查预备役 [`live_monitor/state/incubator/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/incubator/) JSON 结构发现：① 交易盈亏嵌在 `result: {"status", "R", "net_2t_r"}` 中，`FORBIDDEN_OUTCOME_FIELDS` 未包含 `"result"` 与 `"r"`，且 `_detect_unilateral_win_bias` 只扫顶层键会漏检嵌套盈亏；② 策略名字段为 `strategy_id`（现行代码只读 `strategy_tag / strategy`，会全部塌缩成 `shadow_unknown`）；③ 预备役目录混有 4 个 `EXIT_ALERT / PATTERN_BOX` 离场与形态探针，未过滤 `signal_kind == "entry"`。
- **硬约束结论**：在补齐「策略原生均线尺标映射器」前，**严禁依据 `v6.0.2` 表 1.2 的 `C6` 占比直接给任何老策略加过滤条件**。

### 缺陷 2（隐性跨期泄漏风险）：`C0..C6` 原型质心由 `98.1%` 的 `2025–2026` 人工样本拟合，不可直接带入 `2025/2026` 考场
- **代码与数据定位**：[`audit_manifest.json` 第 58–60 行](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/audit_manifest.json#L58-L60) + [`sample_atlas.py` 第 246–335 行](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/sample_atlas.py#L246-L335)。
- **事实与反例**：对齐的 `632` 条手工入场样本中，**`620` 条（`98.1%`）发生在 `>= 2025-01-01`（`<= 2024` 仅 `12` 条）**。尽管代码剥离了样本 JSON 中的事后盈亏标签（锁 B），且标准化缩放器仅在 `<= 2024` 拟合（锁 A），但**人类在 `2025–2026` 历史图上肉眼挑出某根 K 线标为“好 K / 顺势回踩恢复”这一抽样动作本身，天然携带了看过 `2025–2026` 右侧大行情的正例选择偏误**。
- **边界裁定**：拿 `2025–2026` 样本投射回 `2016–2024` 做历史回溯验真（反向查九年老账）完全合法；但**绝不能把这 `620` 条 `2025–2026` 样本拟合出的 `FittedAtlasModel.centroids[0]` 数值质心直接冻结进 `v6.1` 策略去考 `OOT_2025` 或 `Vault_2026`**。凡要进 `2025/2026` 闭卷考场的原型质心、软权重或阈值，必须 **100% 仅用 `<= 2024-12-31` 历史数据重新锚定拟合**（彻底切断 `>= 2025` 样本坐标的数值回流）。

### 缺陷 3（撮合真实性断层）：`v6.0.2` Track 2 以决策棒收盘价 `close[t*]` 计成交价，且尾随止损缺收盘侧夹紧
- **代码定位**：[`atlas_history_audit.py` 第 505 行](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/atlas_history_audit.py#L505) 与 [`第 666–670 行`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/atlas_history_audit.py#L666-L670)（对比 `v5.9.3` [`exit_learner.py` 第 233–246 行](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/exit_learner.py#L233-L246)）。
- **事实与反例**：
  1. `simulate_candidate_event_outcomes` 虽在外部检查了 `next_open` 一字板拒单并记录 `entry_ts = open_ts[t_idx + 1]`，但内部计算盈亏与止损距离时写死 `entry_px = float(series.close[t_idx])`！由于候选条件要求决策棒顺势收阳/收阴，实盘等收盘确认信号后只能成交在下一棒开盘价 `open[t_idx + 1]`，把隔夜/跨节跳空计入持仓收益会高估顺跳空单、且漏算了收盘封死涨跌停无法平仓的递延成本。
  2. `wide_trail_3p` 在第 `j` 棒收盘按盘中极值 `peak_r_causal - 1.8` 更新下一棒止损时，未做 `min(cand_sl, close[j] - tick)` 收盘侧夹紧——若某棒盘中冲高 `+4.2R` 后长上影暴跌收回 `+1.5R`，更新后的止损 `+2.4R` 会悬在收盘价上方，导致下一棒开盘按跳空穿损逻辑异常结算。

### 缺陷 4（品种池与宪法 `D-81` 脱节 + 同源商品暗漏）：`Core_28` 含沪金沪银原油，未拆 `All_15` 实盘池，且 `C3` 误标象限 ①
- **代码定位**：[`atlas_history_audit.py` 第 888 行](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/atlas_history_audit.py#L888)、[`第 1400–1401 行`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/atlas_history_audit.py#L1400-L1401) 对比 [`DECISIONS_ACTIVE.md` D-81](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/DECISIONS_ACTIVE.md#L12) 与 [`排期总案` 第 76–78 行](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/self_learner_master_data_schedule_and_constitution_v2.md#L76-L78)。
- **事实与反例**：
  1. 宪法 `D-81` 已锁定国内回测、影子、预备役与实盘全局固定 **15 标准品种（彻底剔除沪金 `SHFE.au`、沪银 `SHFE.ag`）**；而 `v6.0.2` 在 `Core_28`（含夜盘交易时长 2.9 倍于白盘品种的 `au / ag / sc`）上混算，既未输出 **`All_15` 去金银实盘池**表现，也未输出宪法必报的**「剔除 Top 2 品种后净 R 与 15 品种中位数」**。更关键的是，`au / ag / sc` 本质是国际金银油乘汇率，与 MT4 `XAUUSD / OILUSD` 底层同源——必须剥离验证 `C0` 在纯国内非金油 15 标准品种上的独立成色。
  2. 象限自动判定规则漏卡了“真实合约/连续指数保持率 `>= 75%`”且将外盘门槛放宽至 `>= -0.02R`，导致保持率坍塌至 `25.9%`、外盘双负（`-0.0150R / -0.1067R`）的 `C3` 被误打上 `Q1_CORE_GOLDMINE` 标签。

### 缺陷 5（账户资金与整手可分拆物理冲突 + 双特征栈分裂）：国内中大周期无法单笔平半仓
- **规则与现实冲突**：`v6.0.2` 纪要提出下一步用“单笔半仓 `2R` + 半仓 `3p` 宽吊灯”解决单手 `Calmar` 与 `95% 缩尾` 互斥。但在国内期货 **`60m / 120m`** 周期上，诸多主力品种 1 手 `ATR` 止损已达 `3,000 ~ 10,000+ RMB`。哪怕按 `100 万 RMB`（`1R = 5,000 RMB`）标准账户，遇到中等以上合约价值品种也只能开 **`1 手`**（若实盘起步资金更小，则绝大多数品种单笔上限就是 `1 手` 甚至需筛除高保证金大合约），**物理上根本拆不出 `0.5 手 + 0.5 手`**！（仅 MT4 外盘支持 `0.01` 手连续分拆）。
- **双特征栈负担**：`quant_lib/self_learner/` 内同时躺着 `v5.8.6` 的 40+ 维对数空间 `features.py` 与 `v6.0.2` 的 18 维 ATR 空间 `wide_context_features.py`。两套特征栈并存会增加心智负担与未来维护漏孔。

---

## 三、目标架构重构建议：「三层解耦、单向防漏、账户整手量化」统一底座

建议不推翻现有资产，只用极小外科手术将 `self_learner` 收口为**职责单一、零重复造轮子的三层流水线**：

```
[输入层] 人画 1~5 张新样本 / 26 席正式影子 / 15 轨预备役入场信号
   │  (StrategyScaleRouter 按策略原生均线齿轮对齐 + 递归剥离 result/R/outcome)
   ▼
[第一层：表征与检索层 (phase3_atlas · 冻结 18D 纯 OHLC 坐标系)]
   ├── 定位目标簇 / 黑洞簇 / 召回 <=2024 历史 80 近邻孪生图
   └── 【单向防漏墙 Pre2025Refit】：凡进入策略生成的质心/软权重，100% 仅在 <=2024 历史池重拟合冻结
   ▼
[第二层：条件增量与真实撮合层 (复用 v5.9.3 next_open + 1227 段真实合约 + D-75 5m 子线锁)]
   ├── 废止 close[t*] 简化回测拍板；强制 next_open 成交 + 涨跌停递延 + 收盘侧止损夹紧
   ├── 强制三池并报：宪法 All_15（去金银实盘池）｜ExGoldOil_25（跨市场脱敏池）｜Core_28
   └── 老策略进化专用【条件增量门】：仅当老策略自身触发下的黑洞子集显著亏损且软降权不伤 Top5% 肥尾才准入
   ▼
[第三层：账户本金与整手组合合成层 (v5.9.3 G1+ 风控 + AccountLotQuantizer)]
   ├── MT4 外盘轨（0.01 手连续可拆）：单笔分批止盈（50% 2R 固定框 + 50% 3p 宽吊灯）
   └── 国内期货轨（1 手物理不可拆）：【账户级双工种正交组合】（整 1 手 2R 锁利基本盘轨 + 整 1 手 C0 宽吊灯肥尾轨）
       + 输入真实账户本金模拟整手取整、单手超额拒单率、保证金峰值与宪法必报 7 项指标
```

### 关键架构决策细则
1. **特征栈正式合一**：新策略孵化与老策略诊断统一收口至 **18 维三重视野坐标系**（不再扩写第 19 维，也不再把新业务往 40+ 维旧 `features.py` 上叠；旧栈仅留作 `v5.8.6` 已归档一期包只读复现）。
2. **老策略进化的「条件期望铁律」（防重蹈 `KF-11 / KF-26` 滤网杀肥尾覆辙）**：
   - 全市场海选池里 `C4 / C6` 亏钱，**不代表**老策略触发条件下的 `C4 / C6` 也亏钱。
   - 进化老策略时，必须在 `2016–2024` `All_15` 真实合约上回放该老策略原版信号，计算条件期望 $E[R \mid \text{老策略触发}, C_k]$：只有当该子集扣 `1t/2t` 显著为负，且将硬拦截改为**软仓位降档（如黑洞簇 `0.5x`、真金簇 `1.25x`）或剔除极端逆大河子集**后，满足 **① 剔除 Top 5% 大单净 R 改善、② Top 5% 肥尾总贡献不衰减超过 5%、③ `MAR_R` 提升**，才判定进化成立。
3. **用「账户级双工种组合」破解国内 1 手不可分拆悖论**：
   - 既然国内 `60m/120m` 单笔只有 `1 手` 拆不开，就不要在同一笔单子上妥协（既想保胜率又想抓 `+5.5R`，最后像 `v5.9.3` `4~5p` 棘轮一样两头落空）。
   - 直接在账户组合层配两条**单笔均为 1 手、但生态位互补的独立子策略**：
     - **底盘轨（守缩尾与回撤持续期）**：高胜率、快周转、`+1.8R ~ +2.0R` 止盈（如经 `2016–2024` 真实合约验真的高胜率 S 弯锁利轨或 `120m` `C0` `2R` 框）；
     - **进攻轨（抓右尾趋势大单）**：`60m / 120m` `C0` 蓄势顺排强开 + `3p` 宽吊灯（`+5.5R` 上限 / 过 `2R` 回撤 `1.8R`）。
   - 在 `G1+` 组合风控桶下按整个账户合并评价，用组合代数和自然实现“半仓锁基本盘 + 半仓吃肥尾”。

---

## 四、未来研究方向与最短落地路径（按性价比排序）

### 4.1 立即画叉封存的 4 条低效死胡同（不再花 1 小时）
1. **不再手写新几何指标或更长周期/跨周期公式**（`P1~P4` 已定量证伪）。
2. **不再在国内 `<= 15m` 周期做全品种普适纯均线策略**（真实合约 `15m` 宽吊灯 `2t = -0.0726R`；短周期若保留，只许按 `KF-29` 在 `成本÷ATR` 最低的极少数低摩擦品种上单独核验）。
3. **不再在国内单手约束下调优复杂盘中动态止损棘轮**（`v5.9.3` 三轮已封卷）。
4. **不再凭近 1 个月前向亏单手工打硬布尔拦截补丁**（26 席影子 `97.6%` 同向叠仓，短窗噪声极大）。

### 4.2 四步递进路线图（前 3 步全程 `<= 2024`，**`0` 弹匣消耗**）

| 阶段 | 核心任务 | 为什么排在这个顺位（第一性原理依据） | 通过硬标准（不过即停） |
| :--- | :--- | :--- | :--- |
| **Phase 3.1（半天）底座外科校准 `v6.0.3`** | 新建独立校准脚本（不改 `v6.0.2` 冻结件）：① 补齐影子+预备役原生均线齿轮映射与嵌套 `result/strategy_id/entry` 清洗；② 切换 `next_open` 真实成交价与收盘侧止损夹紧；③ 拆分国内 **`All_15` 去金银实盘池** 与 `ExGoldOil_25` 重验 `C0`；④ 加入真实本金整手仿真器 `AccountLotQuantizer` 与 `<=2024` 纯历史质心重拟合锁 | 先把尺子校准到实盘 `next_open`、15 品种和真实本金整手口径，避免后续一切策略建立在 `close[t*]` 或金银权重假象上 | ① 影子/预备役原生齿轮对齐率 `> 95%`；② `C0` 在国内 `All_15`（`60m/120m`、`next_open`）扣 `1t/2t` 仍为正且剔除 Top 2 品种仍正 |
| **Phase 3.2（首选主攻）MT4 外盘 `C0` 分批止盈新策略** | 仅用 `<=2024`（国内 `ExGoldOil_25` 脱敏先验 + MT4 `2021–2024` 4 折滚动）在 `XAUUSD + OILUSD`（`60m / 240m`）构建基于 `C0` 软权重的分批止盈策略（`50% 2R + 50% 3p 宽吊灯`）+ 死鱼盘 `USDCNH` 沉默探针 | **离实盘盈利最近的一条路**：① MT4 支持 `0.01` 手连续分拆，小资金也能零变形执行半仓锁利+半仓肥尾；② `C0` 在 MT4 上 `2R` 与宽吊灯双臂已全正（`+0.0428R / +0.1173R`），无换月与涨跌停损耗；③ MT4 闭卷弹匣满血（`0/2`, `0/1`） | `2021–2024` 双品种均正、严苛点差组合为正、`95%` 缩尾净 R `> 0`、`USDCNH` 不失血 |
| **Phase 3.3（存量盘活）现役影子 + 预备役去重与条件进化** | 用校准后的原生尺标一次性扫描 **26 席正式影子 + 15 轨预备役**：① 合并 `97.6%` 同向叠仓克隆席位，筛出 2~3 条几何正交主干（如 `Run48`、`P-G120`、`highwr_evo3 / orbit2035`）；② 在 `2016–2024` 国内 `All_15` 真实合约 `next_open` 下做「软降权真黑洞 + `G1+` 风控」对照原版基线 A/B 检验（报齐宪法 7 项） | 不盲丢前向积累，也不盲加硬滤网；用 9 年真实合约把真正独立互补的 2~3 条老策略挑出来减亏提效 | 相对原版基线：`MAR_R` 与缩尾净 R 同步提升，且 Top 5% 大单净贡献不降 |
| **Phase 3.4（国内账户合成 & 常态化少样本孵化）** | ① 在你指定的**真实拟投本金**与 `1 手` 整手取整下，测试国内 `All_15`「`C0` `60m/120m` 宽吊灯进攻轨 + 优选高胜率基本盘轨 + `G1+` 风控」整个账户表现；② 固化日常命令：今后你每画 `1~5` 张新图，1 分钟自动跑完 `<=2024` 孪生召回与 `next_open` 合约验真；③ 唯一胜出冻结包经全新上下文子代理复验后，再开启 `OOT_2025` 过桥考 | 100% 回归宪法终极目标——**按整个真实账户评价收益、回撤与资金门槛**，把自学习机器变成你的长期策略流水线 | 真实整手账户 `Calmar`、最长回撤期、保证金峰值与缩尾净 R 全部落在你可接受范围内，再消耗 `1` 发 `2025` 弹匣 |
