# NOW — 项目作战面板（2026-12-03 宪法 v2 版 · 上限 60 行 / 6 KB）

> 开工必读三件套：`AGENTS.md` + `NOW.md` + `knowledge/KNOWN_FACTS.md`（合计 `<= 15 KB`）。旧流水账归档于 `shotcut/archive/NOW_archive_20261202.md`。

## 1. 当前阶段与下一步（Phase 0 · 全程严守 `Val_Look=0, MT4_Look=0` · 停开新策略）
- **Step 1（已完成 · ZPJ 2026-12-03 `A GO` 确认生效）**：备份 tag `pre-constitution-v2-20261203`；宪法 v2 三层瘦身迁移完成并提交 git；5 问冷启动验收 PASS。
- **Step 2（已完成 · [Run 281](quant_lib/backtests/2026-12-03_281_shadow_seat_dedup_audit_ag_explore/report.md)）**：26 席去重裁决 `FAIL`（`97.6%` 单子 6 小时内同向叠仓；独立事件 `1,515` 笔 `+68.99R`，t `0.79`）。前向太短，不停任何影子。
- **Step 3（待 ZPJ 放行）**：跑 11 大状态机（`quant_lib/regimes/CANONICAL_10_CATALOG.md`）重叠矩阵、`Lift_min`、打架与 drop-one 体检（仅 `Design_2025_2026` 扣摩擦无离场分布）。
- **Step 4（进行中）**：[Run 282](quant_lib/backtests/2026-12-03_282_self_study_feature_lift_30m_ag_explore/report.md)（30m，30 特征单测）**FAIL**（2025 无信息，2026 动量类 ≤1.12 倍）；待 ZPJ 选路线（[`审查纪要`](shotcut/conversations/2026-12-03_self_study_engine_review.md)）。
- **Step 5**：汇总 Phase 0 证据拟定趋势组合层方案，报 ZPJ 拍板后开启唯一一次 `Val_Pre2025` 闭卷验收。

## 2. 现役实盘、正式影子与预备役实况（均冻结零改动，照常记前向）
- **唯一实盘**：`Run48_Base + X-0`（不动实盘配置）；主组合影子（未保本封顶 7 笔）与 Run48 离场专账各满 100 笔前不切换实盘。
- **正式影子 `#1~#26`**（`knowledge/STRATEGY_ROSTER.md`）：2026-11-09 起 15 品种去金银，前向去重独立事件 `1,442` 笔 `+85.01R`（去 5.9% 肥尾余 `-489.6R`）。
- **预备役 `Incubator`**（19 个插件：15 条交易轨 + 4 条探针）：重点观察 3 条新轨（`cand_highwr_evo3_ds4_3m_1d`、`cand_highwr_routed_v2_x0_3m_1d`、`cand_orbit2035_lead_reentry_x0_60m_1d`）。

## 3. 暂缓待办与记录索引
- **工作台待办**：预备役标签右键复制/收藏重开；样本入池后自动清临时高亮；天勤 1–15m 与 MT4 首屏先读最近 2,000 根。
- **`BACKLOG-20261202-01`（暂缓）**：修 `EVO3` 谷底止损并清 `ROUTED_v2` 4 项漏孔 → 固定入场对照成轨后提档 `MA20 下穿 MA35` 离场。
- **关键记录**：[`自学习底座第一性原理审阅（Carbon）`](shotcut/conversations/2026-12-08_self_learner_first_principles_architecture_review.md)｜[`v6.0.2 Phase 3 样本图谱与缺口裁判纪要`](shotcut/conversations/2026-12-08_v602_phase3_sample_atlas.md)（[`全量报告`](runs/v60_phase3_sample_atlas/sample_atlas_report.md)：Stage A `12/12` 全绿 + Stage B `<=2024` 零弹匣完成［国内真实合约 `455,033` 事件、`1,227/1,227` 段 `subbar_inc=0`、MT4 `26,418` 事件、手工 `632` + 影子 `3,526`］；**分支 A 冻结 18 维核心**［`P1~P4` 探针 `0/4` 过三门，禁写新 `.py` 指标］；**分支 B 落情景 2**［唯一跨市场真金簇 **`C0`** 合约宽吊灯 2t `+0.0699R`/保持率 `93.8%`、MT4 `+0.1173R`；`C4/C6` 失血 `-1,730.6R` 且 `15m` 摩擦毒区 `-0.0726R`，下一步立项 `v6.1` 聚焦 `C0` + `60m/120m` + 多手分批止盈］）｜[`第一性原理复盘`](shotcut/conversations/2026-12-03_first_principles_review_and_route.md)｜[`Step 1 迁移`](shotcut/conversations/2026-12-03_constitution_v2_migration_step1.md)｜[`v5.9.3 终局证伪纪要`](shotcut/conversations/2026-12-08_v593_phase2_last_call_verdict.md)（[`v5.9.3 战报`](quant_lib/backtests/2026-12-08_v593_phase2_oof_g0_g1_g2/report.md)：Stage A `79/79` 全绿+子代理 `PASS`；Stage B `<=2024` 零弹匣决胜盲跑解除全部自锁，4 专池 4/4 折全激活、板块占比 `<=23.98%`、配对 `2t` `p=0.0107` 显著，但 `G1_wide_trail` 最高 `3/6` 过门［`Calmar 0.861`、缩尾 `-38.8R` 互斥］，触发**终局分支 B**：正式证伪封存国内 1 手动态棘轮假说［禁开 `v5.9.4`］，保留 `G1+` 组合风控底座，国内 `2025` 余 `2/3`、`2026=0/1`）｜[`v5.9.2 纪要`](shotcut/conversations/2026-12-08_v592_phase2_stage_a_b_closure.md)｜[`Wave 3 纪要`](shotcut/conversations/2026-12-08_v586_wave3_oot2025_cartridge1.md)｜[`triage_samples_pool.json`](quant_lib/diagnostics/triage_samples_pool.json)（91 条）。
