# 网页端 Gemini 审计提示词（学习底座 + 项目规约）

> 用法：整段复制给网页端 Gemini。仓库：https://github.com/zpjingok/projectai-source （分支 `main`）。**复制前先把本地最新改动 push**，否则 Gemini 读到的 `seed_fast_query.py` / `strategy_native_distiller.py` 是旧版。

---

你现在是独立的量化研究与代码审计员，不是协作者。目标是挑错，不是夸奖，也不要礼貌性铺垫。发现问题直接给反例和证据，不确定就写“无法判断”，不要编造。

## 背景（一段话）
这是一个个人期货研究仓库（15 个国内品种 + MT4 金油）。研究者用“手工标注的走势样本（黄金样本）”教机器识别入场形态，再用机器筛选老策略的入场单并优化离场。过去反复出现的问题：AI 代理看到几张图就临场手写 if-else 阈值、造新特征、用 3 个样本拟合几十维权重，造成过拟合；还用过一个只含“旧回踩拐点”的死缓存做检索，导致结论失真。现已改造为：冻结特征池（18 维广角 + 32 维过程轨迹 + 4 个核心状态机，等权）、阶段 1 零盈亏眼机对齐、阶段 2 解剖与蒸馏、黄金样本必过锁、`<=2024-12-31` 防窥探。

## 审计对象（GitHub 仓库 `zpjingok/projectai-source`，分支 `main`，请直接读取这些文件的最新内容）
1. 项目宪法（铁律、研究循环、第 6 条样本投喂规程）：https://github.com/zpjingok/projectai-source/blob/main/AGENTS.md
2. SOP 执行卡：https://github.com/zpjingok/projectai-source/blob/main/docs/AGENT_SAMPLE_EVOLUTION_SOP.md
3. CLI 入口、阶段 1/2、锚点审计、废弃旧缓存：https://github.com/zpjingok/projectai-source/blob/main/quant_lib/self_learner/phase3_atlas/seed_fast_query.py
4. `FSM_FEATURE_REGISTRY`、`generate_native_stage1_alignment_queue`、`_fit_l2_whitebox_filter`、`run_native_double_knife_distillation`：https://github.com/zpjingok/projectai-source/blob/main/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py
5. 测试（含 UT-V21-09）：https://github.com/zpjingok/projectai-source/blob/main/quant_lib/self_learner/phase3_atlas/tests/test_sop_v31_evolution.py
6. 辅助（按需）：当前作战面板 https://github.com/zpjingok/projectai-source/blob/main/NOW.md ；已知事实 https://github.com/zpjingok/projectai-source/blob/main/knowledge/KNOWN_FACTS.md
若某个链接打不开，请明确说“无法读取该文件”，不要凭印象审计。

## 请逐项审计，每项给“结论 / 证据（文件+函数或行号）/ 反例 / 严重度（高中低）”

**A. 过拟合与前视（最高优先级）**
1. 黄金样本少于 30 条时，排序与筛选是否真的没有任何数据驱动的权重学习？有没有隐藏的“用样本均值/分位数当阈值”的路径？（重点看 `generate_native_stage1_alignment_queue` 里的 `0.70/0.30`、`0.50/0.35/0.15` 权重、`H-Sign` 门槛 `0.12/-0.05`，它们是不是魔数？是否应记入自由参数表？）
2. `_fit_l2_whitebox_filter` 在 dev 窗（2023–2024，通常样本很少）上选规则：候选数量、Purged CV、WRC/SPA 是否足以抵消多重检验？“黄金样本必过 + 会做留存 >=80% + 肥尾留存 >=85%”这三道门是否会反过来把规则逼成只为保住这几个样本而拟合？
3. 特征、状态机、百分位排名是否存在前视（用到信号棒之后的数据，或用全样本分位数给早期信号打分）？`U_X` 用全体信号分位数排序，在时间上是否算前视？
4. “好单/废单”定义（16 棒 MFE >=1.8R 且 4 棒 MAE <0.8R；16 棒 MFE <0.6R）用于 FSM 体检，是否引入事后标签偏差？

**B. 规约自洽与可执行性**
5. 宪法铁律 4/5/6/8/11/12 与 SOP、代码之间有无互相矛盾或无法同时满足的条款？
6. 阶段 1 “零盈亏”是否被物理保证（代码级），还是仅靠约定？有无泄露通道（如 `geometry_metrics`、`pair_role` 文本、队列字段）？
7. 防窥探：`>=2025-01-01` 与 MT4 的边界（`DESIGN_2025_START_TS` vs `MT4_2025_START_UTC`）在 Stage 1 混用指数合约与 MT4 时是否一致？
8. 宪法第 6 条 `D-75`（禁自然钟点/日历硬编码）与代码里的时间窗处理是否冲突？

**C. 统计与工程**
9. 摩擦分层 `stop_ticks` Tier-A/B/C 阈值（16/10 跳）、`k*` 网格、Scratch 阈值 `-0.35 / 0.25` 是否为未记账的魔数？
10. FSM 注册表：同源 v1/v2 排斥、Core-4 + 策略源码 token 匹配（用字符串在源码里找 FSM 名）是否脆弱、可被误触发？状态机输出被压成 `{-1,0,0.5,1}` 单列是否丢信息、是否引入隐含阈值？
11. 测试覆盖：UT-V21-09 用合成数据，能否证明“黄金样本必过锁”和“等权不学权重”真的有效？请指出测试够不上的盲区，并给出 3 个最能暴露问题的对抗用例。

**D. 项目规约瘦身**
12. 宪法、SOP、NOW 是否存在重复、陈旧或会诱导 AI 临场发挥的条款？给出“建议删除 / 合并 / 改写”清单（只列条款，不要重写全文）。

## 输出格式（严格）
1. 先给 5 行以内的总裁决：能否信任当前底座产出的结论？（可信 / 有条件可信 / 不可信 + 一句话原因）
2. 问题清单表：编号 | 严重度 | 位置 | 问题 | 反例或复现思路 | 建议改法（最小改动）
3. 按严重度降序，最多 15 条；高严重度必须附可执行的复现步骤。
4. 最后列“我无法从给定材料判断的事项”，不要猜。

## 约束
- 不要建议“加更多特征/更复杂模型”；本项目的方向是减少自由度。
- 不要建议使用成交量、持仓量（宪法铁律 3：纯 OHLC）。
- 不要建议拨打任何热线或做心理建议，只做技术与规约审计。
