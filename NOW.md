# NOW — 项目作战面板（2026-12-03 宪法 v2 版 · 上限 60 行 / 6 KB）

> 开工必读三件套：`AGENTS.md` + `NOW.md` + `knowledge/KNOWN_FACTS.md`（合计 `<= 15 KB`）。旧流水账归档于 `shotcut/archive/NOW_archive_20261202.md`。

## 1. 当前阶段与下一步（Phase 0 · 全程严守 `Val_Look=0, MT4_Look=0` · 停开新策略）
- **Step 1（已完成 · ZPJ 2026-12-03 `A GO` 确认生效）**：备份 tag `pre-constitution-v2-20261203`；宪法 v2 三层瘦身迁移完成并提交 git；5 问冷启动验收 PASS。
- **Step 2（已完成 · [Run 281](quant_lib/backtests/2026-12-03_281_shadow_seat_dedup_audit_ag_explore/report.md)）**：26 席去重裁决 `FAIL`（`97.6%` 单子 6 小时内同向叠仓；独立事件 `1,515` 笔 `+68.99R`，t `0.79`）。前向太短，不停任何影子。
- **Step 3（已完成 · [Run 283](quant_lib/backtests/2026-12-08_283_11fsm_cross_tf_wave_dedup_audit_ag_explore/report.md)）**：`2016–2024` 15 品三周期真实合约 11 状态机去重体检：`Guard G` 真排雷（并集 `+233.6→+867.2 ATR`），`FSM_10/11` 硬禁误杀；`Preset A / FSM_01 / 07 / 09破箱 / 03 / 06` 为核心，`FSM_02` 独有拖累 `-0.147` 待删；查出妖镍 `ATR=0` 奇异值与 `fsm_distiller` 哑火待修（[`纪要`](shotcut/conversations/2026-12-08_run283_11fsm_wave_dedup_audit.md)）。
- **Step 4（进行中）**：[Run 282](quant_lib/backtests/2026-12-03_282_self_study_feature_lift_30m_ag_explore/report.md)（30m，30 特征单测）**FAIL**（2025 无信息，2026 动量类 ≤1.12 倍）；待 ZPJ 选路线（[`审查纪要`](shotcut/conversations/2026-12-03_self_study_engine_review.md)）。
- **Step 5（进展 · [Run 284](quant_lib/backtests/2026-12-08_284_orthogonal_core_portfolio_eval_ag_explore/report.md) → [Run 285](quant_lib/backtests/2026-12-08_285_dual_champion_sleeve_and_mt4_zeroshot_ag_explore/report.md)）**：① 国内九年 `60m/120m` 真实合约双强独立分仓（破箱+青春活力）最大回撤腰斩至 `4.7%`、`Calmar` 飙升至 **`1.62`**（2跳 `1.41`，碾压硬并单槽 `1.03`）；叠半两倍框（`25%×4`）九五缩尾翻正 **`+34.8R`**（2跳 `+22.7R`、`Calmar 1.29`）。② 外盘 MT4 金油零改参数验真：**双强 FAIL**（`-32.1R`/`-31.3R`，原油 60m 反杀追强 K 突破），证实属国内专用席位；**顺大河浅蹲（`Preset C`）是唯一国内（`+103.9R`, 连续 8 年正）与外盘（`60+240m +15.9R` 4/4 年、`60+120m +51.4R` 金油双正）通杀席位**，且与双强国内重叠 `<0.3%`（[`Run285纪要`](shotcut/conversations/2026-12-08_run285_dual_champion_sleeve_and_mt4_zeroshot.md)｜[`五大工具总图`](shotcut/conversations/2026-12-08_five_assets_master_workflow.md)）。

## 2. 现役实盘、正式影子与预备役实况（2026-12-09 ZPJ 签字全量停跑封存 · 零挂席位待切源）
- **停跑与不可变封存完成**：旧本地源 `monitor_daemon.py`（`cycle=2259`）已停跑；全部 26 席老影子与 19 轨预备役（23 个 `.py` 插件 + 25 份状态 `.json`）已无损归档至 `_archive/2026-12-09_pre_protianqin_cutover/`，56 份文件不可变快照及 `SHA256SUMS.json` 落盘于 [`2026-12-09_pre_protianqin_cutover`](live_monitor/state/_frozen_snapshots/2026-12-09_pre_protianqin_cutover/FROZEN_SNAPSHOT_MANIFEST.md)。
- **当前挂载与专业源切源完成**：`live_monitor/config.json` 已置为 `ACTIVE_PROTIANQIN_4SEAT_WHITEBOX` + `tq-pro-archive-unified/v1`（**仅挂载 4 席纯净白盒**：`wb_swing_box_breakout_60_120`、`wb_swing_youth_vigor_60_120`、`wb_swing_river_squat_60_120`、`wb_short_microvalley_5_10`，不跑 `Run48_Base` 与旧 26 席）；日终同步（[`pro_daily_sync.py`](data-collection-route/tianqin/pro_daily_sync.py)）、盘中实时采集（[`live_collector.py`](data-collection-route/tianqin/live_collector.py)，已停 `DCE.p2701` 改采 `DCE.p2705`）、Workbench 与 `live_monitor` 已全链路切至唯一数据源 `market-data/tq-pro-archive/`（[`切源纪要`](shotcut/conversations/2026-12-09_tq_pro_archive_unified_cutover.md)）。旧 `curated/tianqin` 暂留待验收后清理。
- **老策略蒸馏待复核**。[47 轨排行榜](shotcut/conversations/2026-12-09_all45_tracks_pre2025_leaderboard.md)与[白盒对决](shotcut/conversations/2026-12-09_p0_p5_whitebox_showdown.md)共用旧回踩事件池。`43/45` 归入 `P0/P5` 只描述抽取信号的归类。撤回“已确认老 45 轨无漏矿”；评估指定策略的入场与盈亏需回放其自身信号。
- **SOP 已瘦身为执行卡（2026-12-10）**：`stage1-align / stage2-dissect / distill-strategy / fast-triage` 四入口已落地（13 项单测通过），旧 `build-cache / query-triage / query-seeds` 已废弃（调用抛 `DeprecatedFastCacheError`）。`distill-strategy` 新增 `--anchor-seeds`（黄金样本必过锁）与 Core-4 状态机挂载。铁律：禁临时检索脚本；黄金样本 `<30` 禁自动学权重；禁临场造特征。见[执行卡](docs/AGENT_SAMPLE_EVOLUTION_SOP.md)（旧版全文归档 `knowledge/archive/AGENT_SAMPLE_EVOLUTION_SOP_v3.1_full_20261210.md`）。**下一步**：用 `S-0837 / S-0839 / 纸浆实盘卡`（`--fms 20-35-50`）对 `S-B1_StepBE_W25` 跑阶段 1，待 ZPJ 核图。
- **旧缓存已删除（2026-12-10 · ZPJ 授权）**：`pre2025_fast_cache.npz/.meta.json` 已删，`load_pre2025_fast_cache` 调用即抛错；`fsm_runner_stop_dissector.py`、`wide_ma20_anti_overheat_factor.py`、`run_cusum_3gate_audit.py` 标 DEPRECATED，其结论（Run 283 的 11 状态机体检、`20/60` 均线护栏、`CUSUM` 三门盲审）一律“待复核/不可复现”。`pre2025_fsm11_states_cache.npz` 未动。

## 3. 暂缓待办与记录索引
- **工作台行情默认范围**：天勤 Pro 的默认行情起点调整为 2025-07-01（含）。
- **工作台研究清单**：「视图」在队列来源上方提供清空按钮，确认后删除磁盘中的研究清单文件。
- **工作台影子标签**：图上右键复制时附上卡片策略名称，编号和名称用下划线分隔。
- **工作台信号队列**：视图、影子、预备统一按账本盈亏筛选，含持仓和已平仓。
- **工作台行情信号**：切换样本标签或合约时退出图上信号预览，清除选中状态及详情浮层。
- **工作台信号视图**：每次点击「视图」默认选择最近修改的研究清单。
- **工作台批量导出**：已存样本和收藏夹下载单个 JSON，内嵌冻结行情及选中信号数据。
- **工作台临时标注**：Esc、退出按钮、切换品种或周期时清空临时均线高亮和画框。
- **工作台待办**：预备役标签右键复制/收藏重开；样本入池后自动清临时高亮；天勤 1–15m 与 MT4 首屏先读最近 2,000 根。
- **`BACKLOG-20261202-01`（暂缓）**：修 `EVO3` 谷底止损并清 `ROUTED_v2` 4 项漏孔 → 固定入场对照成轨后提档 `MA20 下穿 MA35` 离场。
- **关键记录**：[`SOP 执行卡`](docs/AGENT_SAMPLE_EVOLUTION_SOP.md)｜[`triage_samples_pool.json`](quant_lib/diagnostics/triage_samples_pool.json)（129 条）｜`2016–2024` 白盒结论（`Preset C` 顺大河浅蹲、`20/60` 均线逆 `60` 撞墙护栏、11 状态机拆解器 v2.1、跨周期波段去重锁）详见 `shotcut/conversations/2026-12-08_*` 与 `2026-12-09_*` 纪要及 [`runs/v60_phase3_sample_atlas/`](runs/v60_phase3_sample_atlas/)，需要时 `grep` 查证。已废弃：`runs/v60_phase3_sample_atlas/run48_golden_anchor_stage1/_abandoned_20261210/` 4 个临时脚本。
