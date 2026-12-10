# NOW — 项目作战面板（2026-12-10 审计加固版 · 上限 60 行 / 6 KB）

> 开工必读三件套：`AGENTS.md` + `NOW.md` + `knowledge/KNOWN_FACTS.md`（合计 `<= 15 KB`）。旧流水账归档于 `shotcut/archive/NOW_archive_20261202.md`。

## 1. 当前阶段与下一步（Phase 0 · 全程严守 `Val_Look=0, MT4_Look=0` · 停开新策略）
- **基线迁移（2026-12-03）**：备份 tag `pre-constitution-v2-20261203`，宪法 v2 三层瘦身完成；[Run 282](quant_lib/backtests/2026-12-03_282_self_study_feature_lift_30m_ag_explore/report.md)（30m，30 特征单测）**FAIL**（2025 无信息，2026 动量类 `<=1.12` 倍）。
- **独立审计止血完成（2026-12-10 · Wave 1~3 全收口）**：基于 `f6a4561c` 查实的 `P-01~P-14`、工作区合约断链与 3 份规约纠偏已全部落地并通过对抗单测（`UT-V21-01~16` + `test_seed_fast_query` 全绿；`runs/evolution_ledger.jsonl` 累计试次补记至 `25` 条，详见[`审计修复报告`](shotcut/conversations/2026-12-10_independent_audit_verification_and_fix_plan.md)）。
- **已作废/待复核历史产出**：`pre2025_fast_cache.npz/.meta.json` 已删，`load_pre2025_fast_cache` 与旧 `build-cache / query-triage / query-seeds` 调用即抛 `DeprecatedFastCacheError`；`fsm_runner_stop_dissector.py`、`wide_ma20_anti_overheat_factor.py`、`run_cusum_3gate_audit.py` 已标 `DEPRECATED`，对应 `Run 283`（11 状态机体检）、`20/60` 均线护栏与 `CUSUM` 三门盲审结论一律标“待复核/不可复现”。旧 26 席 `Run 281` 审计因老席位已于 2026-12-09 封存而失效。
- **真实主力合约基线（[Run 284](quant_lib/backtests/2026-12-08_284_orthogonal_core_portfolio_eval_ag_explore/report.md) → [Run 285](quant_lib/backtests/2026-12-08_285_dual_champion_sleeve_and_mt4_zeroshot_ag_explore/report.md)）**：国内 9 年 `60m/120m` 真实主力合约独立分仓（破箱+青春活力）最大回撤 `4.7%`、`Calmar 1.62`（2 跳 `1.41`），外盘 MT4 金油零改参数双强 **FAIL**；顺大河浅蹲（`Preset C`）国内（`+103.9R`，连续 8 年正）与外盘（`60+240m +15.9R`、`60+120m +51.4R`）双向为正（[`Run285纪要`](shotcut/conversations/2026-12-08_run285_dual_champion_sleeve_and_mt4_zeroshot.md)）。
- **下一步**：① 审核并决定是否提交 Wave 1~3 修复至 git；② 用干净底座按 SOP v3.2 对 `S-B1_StepBE_W25`（`--fms 20-35-50`）重跑阶段 1 看图（`>=2025` 纸浆实盘卡仅限阶段 1 视觉对齐，进阶段 2 仅用 `<=2024` 锚点 `S-0837 / S-0839`）。

## 2. 现役监控、专业源与蒸馏底座实况
- **封存与专业源统一切换（2026-12-09）**：旧本地源停跑，2026-12-09 切源前 56 份不可变快照及 `SHA256SUMS.json` 落盘于 [`2026-12-09_pre_protianqin_cutover`](live_monitor/state/_frozen_snapshots/2026-12-09_pre_protianqin_cutover/FROZEN_SNAPSHOT_MANIFEST.md)；日终同步（[`pro_daily_sync.py`](data-collection-route/tianqin/pro_daily_sync.py)）、盘中采集（[`live_collector.py`](data-collection-route/tianqin/live_collector.py)）、Workbench 与 `live_monitor` 全链路切至唯一数据源 `market-data/tq-pro-archive/`（[`切源纪要`](shotcut/conversations/2026-12-09_tq_pro_archive_unified_cutover.md)）。
- **监控现役实况**：`live_monitor/config.json` 当前状态为 `ACTIVE_ALL_SHADOWS_AND_INCUBATORS_PROTIANQIN` + `tq-pro-archive-unified/v1`；此前 4 席白盒 `wb_*.py`（`wb_swing_box_breakout_60_120` 等）已下线迁入 `live_monitor/incubator/strategies/_archive/2026-12-09_wb_decommissioned/`，活跃预备役目录挂载常规 `cand_* / exit_* / regime_*` 插件（Telegram 推流预备役：`cand_scurve_evo2_full_routed_v2`、`cand_cascade_v3_p3_fs3_swing_60m_1d_v2`）。
- **老策略蒸馏待复核**：[47 轨排行榜](shotcut/conversations/2026-12-09_all45_tracks_pre2025_leaderboard.md)与[白盒对决](shotcut/conversations/2026-12-09_p0_p5_whitebox_showdown.md)共用旧回踩事件池，撤回“老 45 轨无漏矿”结论；评估任何老策略必须通过 `distill-strategy` 回放其原生信号与原生离场。
- **SOP 执行卡（v3.2 审计加固版）**：`stage1-align / stage2-dissect / distill-strategy / fast-triage` 四入口已接通 WRC/SPA 硬锁、2016–2022 零泄露盲测、无量纲摩擦分层、AST 状态机挂载、L0 原生离场+持仓去重与必报 7 项、`fast-triage --confirm-mode-b-explicit` 防误触与全字符串零盈亏守门。见[执行卡](docs/AGENT_SAMPLE_EVOLUTION_SOP.md)（旧版归档 `knowledge/archive/AGENT_SAMPLE_EVOLUTION_SOP_v3.1_full_20261210.md`）。

## 3. 暂缓待办与记录索引
- **工作台现状**：天勤 Pro 默认起点 `2025-07-01`（含）；「视图」支持清空磁盘研究清单且默认选最近修改清单；影子标签右键复制附策略名；视图/影子/预备统一按账本盈亏筛选；切样本/合约自动退出信号预览；收藏夹/样本批量导出单 JSON 内嵌冻结行情；Esc/退出/切品种清空临时标注。
- **工作台待办**：预备役标签右键复制/收藏重开；样本入池后自动清临时高亮；天勤 1–15m 与 MT4 首屏先读最近 2,000 根。
- **`BACKLOG-20261202-01`（暂缓）**：修 `EVO3` 谷底止损并清 `ROUTED_v2` 4 项漏孔 → 固定入场对照成轨后提档 `MA20 下穿 MA35` 离场。
- **关键记录**：[`SOP 执行卡`](docs/AGENT_SAMPLE_EVOLUTION_SOP.md)｜[`审计修复报告`](shotcut/conversations/2026-12-10_independent_audit_verification_and_fix_plan.md)｜[`triage_samples_pool.json`](quant_lib/diagnostics/triage_samples_pool.json)（129 条）｜[`runs/evolution_ledger.jsonl`](runs/evolution_ledger.jsonl)（25 次试验）｜已废弃：`runs/v60_phase3_sample_atlas/run48_golden_anchor_stage1/_abandoned_20261210/` 4 个违规临时脚本（15 个临场特征已补记入账本）。
