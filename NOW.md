# NOW — 项目作战面板（2026-12-03 宪法 v2 版 · 上限 60 行 / 6 KB）

> 开工必读三件套：`AGENTS.md` + `NOW.md` + `knowledge/KNOWN_FACTS.md`（合计 `<= 15 KB`）。旧流水账归档于 `shotcut/archive/NOW_archive_20261202.md`。

## 1. 当前阶段与下一步（Phase 0 · 全程严守 `Val_Look=0, MT4_Look=0` · 停开新策略）
- **Step 1（已完成 · ZPJ 2026-12-03 `A GO` 确认生效）**：备份 tag `pre-constitution-v2-20261203`；宪法 v2 三层瘦身迁移完成并提交 git；5 问冷启动验收 PASS。
- **Step 2（已完成 · [Run 281](quant_lib/backtests/2026-12-03_281_shadow_seat_dedup_audit_ag_explore/report.md)）**：26 席去重裁决 `FAIL`（骨干不足 3 条）。26 席实为同一赌注重复下注（`97.6%` 单子 6 小时内有他席同向；同品种同向叠仓最高 33 笔）；独立事件 `1,515` 笔 `+68.99R`（t `0.79`），利润只来自 W47 一周。前向太短，不据此停任何影子。止损穿损细拆已砍，留 Step 5。
- **Step 3（下一步，待 ZPJ 放行）**：跑 11 大核心概念主推状态机（文件名沿用 `quant_lib/regimes/CANONICAL_10_CATALOG.md`）重叠矩阵、`Lift_min` 真实边际增益、真冲突（打架）与 drop-one 体检（仅在 `Design_2025_2026` 扣摩擦无离场分布上评估）。
- **Step 4（进行中）**：[Run 282](quant_lib/backtests/2026-12-03_282_self_study_feature_lift_30m_ag_explore/report.md)（30m，V3 30 特征单测）**FAIL**：2025 无信息，2026 仅动量类弱增益（≤1.12 倍）；复验部分成立。待 ZPJ 选：趋势段内形态 / 回 Step 3 / 样本孪生（[`审查纪要`](shotcut/conversations/2026-12-03_self_study_engine_review.md)）。
- **Step 5**：汇总 Phase 0 证据，拟定趋势跟踪组合层方案（5 大板块同向并发上限、总在途风险封顶、休市跳空仓位折算/规避规则及最简均线基准对照），报 ZPJ 拍板后再开启唯一一次 `Val_Pre2025` 闭卷验收。

## 2. 现役实盘、正式影子与预备役实况（均冻结零改动，照常记前向）
- **唯一实盘**：`Run48_Base + X-0`（不动实盘配置）；主组合影子 `Run48_Base + P-G120 + P-H05` × `X-CH3`（对照 `X-0`，未保本封顶 7 笔）与 Run48 离场专账各满 100 笔前不切换实盘。
- **正式影子 `#1~#26`**（`knowledge/STRATEGY_ROSTER.md`）：2026-11-09 起 15 标准品种去金银，前向 `2,841` 笔 `+355.75R`（去重独立事件 `1,442` 笔 `+85.01R`，去掉 5.9% 肥尾余 `-489.6R`）。
- **预备役 `Incubator`**（19 个活跃插件：15 条交易轨 + 4 条预警/形态探针）：重点观察 3 条新轨（`2026-12-02` 起：`cand_highwr_evo3_ds4_3m_1d`、`cand_highwr_routed_v2_x0_3m_1d`、`cand_orbit2035_lead_reentry_x0_60m_1d`）；`cand_ma_spoon_v1_1` 已下线归档，仅作状态机保留。

## 3. 暂缓待办与记录索引
- **工作台预备役收藏**：图上标签右键复制编号并可收藏，从收藏夹按原品种、周期和时点重开。
- **工作台临时标注**：存入样本池成功后自动清除图上本次落档的临时均线高亮及画框。
- **工作台小周期首屏**：天勤 1–15 分钟与 MT4 普通打开优先读取最近 2,000 根。MT4 尾窗 SQLite 查询按周期别名走索引。
- **`BACKLOG-20261202-01`（暂缓）**：两步对照实验（修 `EVO3` 谷底止损并清 `ROUTED_v2` 4 项代码漏孔 → 固定入场对照成轨后提档 `MA20 下穿 MA35` 离场）。
- **关键记录**：[`第一性原理复盘`](shotcut/conversations/2026-12-03_first_principles_review_and_route.md)｜[`Step 1 宪法瘦身迁移记录`](shotcut/conversations/2026-12-03_constitution_v2_migration_step1.md)｜[`v5.8.6 统计校准与 Wave 2 总停靠站纪要`](shotcut/conversations/2026-12-07_v586_wave2_stop_gate_results.md)（[`总停靠站报告`](quant_lib/backtests/2026-12-07_v586_wave2_and_recal/report.md)：完成 `v5.8.6` 交易日切日+微日零丢单合并、学生化 WRC/Hansen SPA、折内同频 `MA60` 对齐与折外纯 OOF 主力合约审计，46+17 单测全过；跑完国内 `240/120/60/30/15m`+`120m` 7 板块真留一+`15m` 倒推五年及 MT4 `240/60/30/15/5m` 全周期；**唯有国内 `120m clean_15_075 hgb` 一颗种子全门过关**[`+0.1143σ/+0.0908σ`, 8 试次 WRC `p=0.0100`/SPA `p=0.0095`, 7/7 板块真留一全正 `+0.1598σ`, 纯 OOF 主力合约 `+0.0895σ`/留存 `78.3%` PASS]，其余 `240m/60m/30m/15m` 及 `120m sym_1_1` 均在真留一或纯 OOF 合约门失败，MT4 外盘 0/10 达标；全程严守 `Val_Look=0, MT4_Look=0`，金库 0 消耗，待 ZPJ/外脑签字放行独立复验后开第 1 发国内 `2025` 过桥考）｜[`Wave 1 纪要`](shotcut/conversations/2026-12-07_v585_domestic_wave1_results.md)｜[`Wave 0 与 MT4 阶段一纪要`](shotcut/conversations/2026-12-06_v585_wave0_and_mt4_stage1_warmup.md)｜[`v5.8.4 架构设计原档`](shotcut/conversations/2026-12-03_self_learning_machine_design.md)｜[`triage_samples_pool.json`](quant_lib/diagnostics/triage_samples_pool.json)（91 条）。
