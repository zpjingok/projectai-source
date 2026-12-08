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
- **关键记录**：[`样本SOP与快查落地`](shotcut/conversations/2026-12-08_sop_evolution_and_triage_workflow_audit.md)（[`SOP`](docs/AGENT_SAMPLE_EVOLUTION_SOP.md) + [`seed_fast_query.py`](quant_lib/self_learner/phase3_atlas/seed_fast_query.py) + `<=2024` 59MB离线缓存 `0.13s` 查表 + [`evolution_ledger.jsonl`](runs/evolution_ledger.jsonl)；厂形/鼓包衰减实证“短周期与外盘失血、中大周期盈利禁硬拦”）｜[`跨周期波段去重锁`](shotcut/conversations/2026-12-08_v61_relay_spec_necessity_review.md)（[`scale_isomorphic_dedup.py`](quant_lib/self_learner/scale_isomorphic_dedup.py) 并入 [`portfolio_sim.py`](quant_lib/self_learner/portfolio_sim.py) 锁同波段 `<=1u`）｜[`45轨封存与切源方案`](shotcut/conversations/2026-12-08_45tracks_archival_and_11fsm_absorption_plan.md)（零停跑待签字；拟缩至 4~6 正交席）｜[`白盒五态解剖`](shotcut/conversations/2026-12-08_whitebox_fsm_params_and_substates_deepdive.md)（[`distilled_presets_v1.py`](quant_lib/regimes/distilled_c0_microvalley_fsm/distilled_presets_v1.py) 挂 [`总目录1.2`](quant_lib/regimes/CANONICAL_10_CATALOG.md#L26-L33)）｜[`v6.0.3 蒸馏`](shotcut/conversations/2026-12-08_v603_hardened_atlas_and_11fsm_distillation.md)（[`报告`](runs/v60_phase3_sample_atlas/sample_atlas_report.md)）｜[`自学习审阅`](shotcut/conversations/2026-12-08_self_learner_first_principles_architecture_review.md)｜[`v5.9.3 终局`](shotcut/conversations/2026-12-08_v593_phase2_last_call_verdict.md)｜[`triage_samples_pool.json`](quant_lib/diagnostics/triage_samples_pool.json)（129 条）。
