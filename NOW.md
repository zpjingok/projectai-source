# NOW

> 开工读三件套。旧记录 `shotcut/archive/NOW_archive_20261202.md`。

## 1. 当前阶段与下一步（Phase 0 · 全程严守 `Val_Look=0, MT4_Look=0` · 停开新策略）
- **基线迁移（2026-12-03）**：备份 tag `pre-constitution-v2-20261203`，宪法 v2 三层瘦身完成；[Run 282](quant_lib/backtests/2026-12-03_282_self_study_feature_lift_30m_ag_explore/report.md)（30m，30 特征单测）**FAIL**（2025 无信息，2026 动量类 `<=1.12` 倍）。
- **审计止血 + 广角硬锁封口（2026-12-10）**：Wave 1~3（`P-01~P-14`）、广角窗口、`single_ma_s` 相位、`slow_ma_spine`（`FSM_12`）、多锚点轮询/同档隔离与 G1~G4 硬锁已落地并过全量对抗单测，账本试次 `25` 条。
- **已作废历史产出**：`pre2025_fast_cache.npz/.meta.json` 已删（旧入口抛 `DeprecatedFastCacheError`）；旧 26 席 `Run 281` 与 `DEPRECATED` 脚本停用不引用。
- **真实主力合约历史基线**：[Run 284](quant_lib/backtests/2026-12-08_284_orthogonal_core_portfolio_eval_ag_explore/report.md)｜[Run 285](quant_lib/backtests/2026-12-08_285_dual_champion_sleeve_and_mt4_zeroshot_ag_explore/report.md)。原数字及解释保存在 [NOW 快照](handoff/ticket1_20261212_v3_1/now_historical_baseline.md)，研究结论未变更。
- **数据边界红线**：`>=2025` 实盘样本卡（如纸浆/中证1000 实盘卡）**仅允许用于 Stage 1 零盈亏视觉形态检索**，严禁进入 `<=2024` Stage 2 的 L2 必过锁与 `fast-triage`。
- **下一步**：① 等 ZPJ 核图 [`wide_angle_6seeds_kma84_s1`](shotcut/conversations/2026-12-10_kma84_dual_scale_envelope_pos_fsm_stage1.md)（K-MA 84D 版，仅 8 席 `<=0.38`）；② 决定是否放宽 0.38 稀缺阈值；③ 审核后再提交 git（另：research_queues 15 个旧文件显示已删，待确认）。

## 2. 现役监控、专业源与蒸馏底座实况
- **专业源统一切换（2026-12-09）**：旧本地源与旧 26 席封存（56 份快照见 [清单](live_monitor/state/_frozen_snapshots/2026-12-09_pre_protianqin_cutover/FROZEN_SNAPSHOT_MANIFEST.md)）；日终/盘中/工作台与 `live_monitor` 切至唯一源 `market-data/tq-pro-archive/`（[切源纪要](shotcut/conversations/2026-12-09_tq_pro_archive_unified_cutover.md)）。
- **监控现役**：`live_monitor/config.json` 用 `ACTIVE_ALL_SHADOWS_AND_INCUBATORS_PROTIANQIN` + `tq-pro-archive-unified/v1`；4 席 `wb_*.py` 已归档，Telegram 推流 `cand_scurve_evo2_full_routed_v2`、`cand_cascade_v3_p3_fs3_swing_60m_1d_v2`。
- **老策略蒸馏待复核**：[47 轨榜](shotcut/conversations/2026-12-09_all45_tracks_pre2025_leaderboard.md)/[白盒对决](shotcut/conversations/2026-12-09_p0_p5_whitebox_showdown.md)共用旧回踩池，撤回无漏矿结论；现按 Route-B 免前置 70% 阻断。
- **SOP 执行卡 v3.3**：G1~G4 硬锁、体检卡、K-MA 84D 轨迹+相位包络、12 状态机、WRC/SPA、盲测与摩擦分层；投喂样本零权限私改源码。见[执行卡](docs/AGENT_SAMPLE_EVOLUTION_SOP.md)。

## 3. 暂缓待办与记录索引
- [Ticket1](handoff/ticket1_20261212_v3_1_hygiene/README.md)：LIKE 已记，几何复验通过，待并行集成。
- [S-0374 多头时序核对](shotcut/conversations/2026-12-10_s0374_phase_order.md)：价格首次回升领先 MA10，大阳确认稍晚；建议对照事件时间与判断棒对齐，尚未改动机器。
- [八张空头样本的均线时序与原图](shotcut/conversations/2026-12-10_eight_sample_ma_sequence.md)：MA10 首次回升时 MA20 可继续下行，后段可走平或微抬，MA35 局部维持下行。ZPJ 选择保留 S-0603、S-0829 区间。公式待验。
- **工作台现状与待办**：天勤 Pro 默认起点 `2025-07-01`（含）；视图支持清空清单并默认最近修改；收藏夹/样本批量导出内嵌冻结行情。
- **`BACKLOG-20261202-01`（暂缓）**：修 `EVO3` 谷底止损并清 `ROUTED_v2` 4 项漏孔 → 固定入场对照成轨后提档 `MA20 下穿 MA35` 离场。
- **索引**：[审计修复](shotcut/conversations/2026-12-10_independent_audit_verification_and_fix_plan.md)｜[广角硬锁验收](shotcut/conversations/2026-12-10_wide_angle_preflight_gates_and_6seeds_stage1.md)｜[样本池](quant_lib/diagnostics/triage_samples_pool.json)｜[试验账本](runs/evolution_ledger.jsonl)。
- [s2 重扫](shotcut/conversations/2026-12-10_audit_fix_kma84_s2.md)：20 条，d_final≤0.38，待核图；s1 作废。
- **Round 8**：523b498a 独立复验 PASS。待 s2/s3 重扫、核图、full_9y 测时。[交接](shotcut/conversations/2026-12-11_self_learner_round8.md)。
- [自然波段与四卡回放](shotcut/conversations/2026-12-12_natural_wave_segmentation.md)：主干独立复验 PASS。原棒 4/4，旧零距条款 3/4，修订待定。
- 2026-12-12 ZPJ 授权样本/信号单研究读相关 2025+ 行情，须记账。见 AGENTS 第 8 条、SOP §0.5。

- [Kaggle Batch 0 P1/P2 修复 v3](handoff/kaggle_batch0_finish_v3/README.md)：旧 available_at 作废，新界为末成员交易日次日 00:00；56 文件除该字段零差异。候选随机 ID/精简清单，张量集合不变；既有21+新增15通过。[独立复验 PASS](runs/kaggle_batch0_finish_v3_independent_review/REPORT.md)，无阻塞，待单独上传审批；仅候选子目录可上传，映射不得上传。未上传/推送/训练；core_v1 新路由4项不兼容；WO-04旧路由17/17（本轮不重跑）。

- [底座 Foundation v1](handoff/kaggle_foundation_v1/README.md)：B0同WO-04 cohort对账完成（2023尾部剔3行，AUC差异已解释）；统一事件库、六窗M0–M4特征冒烟、五折嵌套协议/尝试账本落地，24/24测试通过。GPU暂停本地施工，未上传/推送/训练，待独立复验。
- [WO-01 收口](shotcut/conversations/2026-12-13_wo01_audit_and_completion.md)：看图同源、双账本桥接与四路解绑代码及合成验证完成，待独立提交（保留上轮 2025/2026 样本缓存读取越界记录，未重启工作台）。

- [Foundation v2 条件项修复](handoff/kaggle_foundation_v2/README.md)：2024已查看外折；事件库barrier同cohort B0五折/pooled、90家族统计门禁、20内层审计、89ch适配器与真实warmup冒烟落地；协议r1/r2哈希冻结，29/29通过。GPU继续暂停，未连接/上传/推送，待独立复验。

- [Foundation r3 amendment](handoff/kaggle_foundation_r3/README.md)：保存OOF唯一参照、共享20000抽样/Holm与诊断max-T、P4拒绝路径已落地；原29+新20实现测试通过。max-T冻结全零试验12/200=6%，经验<=5%条件未满足，已披露；不改种子/门禁，待Muse独立复验，GPU继续暂停。

- [WO-04 审计门禁修复](quant_lib/self_learner/kaggle_seq/wo04/representation_audit.py)：8项硬门禁+坏模型反例（未来偷看/坍缩/镜像错误必挂），下游口径对齐B0（end+12 cohort、StandardScaler、BSS、next_open/ATR14屏障unresolved排除、Task3仅历史库）；14/14测试通过，冒烟权重如期GATE FAIL（秩9.6/种子1/截止未验证）。GPU继续暂停，待复验。
