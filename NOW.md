# NOW

> [D1.3](handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md) 设计复核通过（`33cc5e06`）· `Step 1A` 已签收（`793570ca`）· `1B/Step 2` 未签（`NEXT_NONE`）
> [ME](handoff/lifecycle_to_batch5_20261216/MARKET_ELIGIBILITY_V1.md)(已审未签)｜≤60行/6144B [旧档](shotcut/archive/NOW_archive_20261202.md)·[12-13](shotcut/conversations/2026-12-13_now_md_hygiene_archive.md)·[12-20](shotcut/conversations/2026-12-20_now_md_hygiene_archive.md)

## 0. 现役阶段与最新签收（`real_y=0`，0科学票，账本345行 `00ce1ee7`）
- **D13-G0-BASE30-01**（[work/evo_d13_g0_base30_v1/DELIVERY.json](work/evo_d13_g0_base30_v1/DELIVERY.json)，commit `793570ca`，ZIP `e69b6208`，本地红队先验 `9f2c98a1` + 云端 L3 `VERIFIED_PASS` 先验 `27b9b6f9`：`H1..H8` 8/8 通过、`216` 内置 + `16` 云端重渲重签攻击全阻断）：证据分级——公开核验与 `01c` 守恒桥 `REPLAYED` / 10 张私有表汇总承诺 `ARTIFACT_ONLY` / 本地复核纪要 `DOCUMENT_ONLY` / `private_local/*.parquet` 离线明文 `UNVERIFIED`；核心盲态锚点——`D10×30m` `331` 段、`decision_base=211,602` 回聚 `60m=107,685` 零差、`11` 线全交集 `95.88%` 零 `HOLD`、`ME_pullback_quiet=UNKNOWN_DEFERRED_TO_STEP_1B`、`real_y=0`、0 科学票、`Step 1B/2 NOT_ISSUED`、`NEXT_NONE`。
- **W23-P1**（[work/evo_w23_p1_calibration_v1/DELIVERY.json](work/evo_w23_p1_calibration_v1/DELIVERY.json)，`82754fb3`，ZIP `8c2db11c`，红队 `REDTEAM_PASS` `ea4a79d6` + 云端双空白重放/22/22收据/74720种子/22/22重渲重签）：工程 `ACCEPTED`（公开 `REPLAYED` / 22槽 `ARTIFACT_ONLY` / 红队 `DOCUMENT_ONLY` / `private_local/` 及44000轮与上游明文 `UNVERIFIED`）；双池校准均 **`CALIBRATION_FAIL`**（`W23_ARC_G1` 8P/0H/3F：`v3A`/`P1_delta` 1275/`P1_2delta` 1364；`W23_SPRINT_G1` 8P/1H/2F：`v3A`/`P1_delta` 1483 FAIL/`P1_2delta` 1615 HOLD；6混淆零控 16/16 PASS；败因系 `v3A` 詹森负偏移与单 `60m` 50 `sync_30d` 簇 `SE(0.0040~0.0045)>SE_max(0.002813)`）。**`W23-P2` 硬封锁（禁启动），`NEXT_NONE`**。
- **前置已签收索引**（明细见 [12-20 归档](shotcut/conversations/2026-12-20_now_md_hygiene_archive.md)）：[LC5](handoff/README.md)/[D1.2.1](handoff/lifecycle_to_batch5_20261216/D1_2_1_CLOSE.md) `E00..E03/EV00`、`CAL`(`af9fe598`)、`V43`(`fc367d82`)、`W20`(`eff341a2`)/`W21`、[W23-G0](work/evo_w23_census_v1/DELIVERY.json)(`ae22e69d`, ZIP `50596541`)、[W23-P0](work/evo_w23_p0_pregate_v1/DELIVERY.json)(`034b6f19`, ZIP `ab9db4cb`, `m=15`, 3冻结池维持 `HOLD_CAPACITY_FROZEN`)。

## 1. 主线与边界（开发≤2024-12-31，OOT_2025/Vault_2026 零消耗）
- 数据边界：`2024`(`A24`) 纯盲零触碰；`>=2025` 仅许 `<=t` 零盈亏几何锚+挖除记账(AGENTS#8/Rev1.1)，禁入 `<=2023`；`pre2025_fast_cache.npz`/旧26席/`DEPRECATED`停用([基线快照](handoff/ticket1_20261212_v3_1/now_historical_baseline.md))。
- 早期工单与门禁：`WO-01..04`(`46adf37a`/`6c87941d`/`4c4fadad`/`10c1dbe1`/`311135bc`) 全 `PASS` 详数见 [12-20 归档](shotcut/conversations/2026-12-20_now_md_hygiene_archive.md) 与 [r3](handoff/kaggle_foundation_r3/README.md)；Route-D/WO-05/06/GPU停；`CP-1..4` 签收；[D-88](work/LC5_EVO_CHECKPOINT_GATE.md) `CP-5`([EV37](work/evo_pkg13_ev37_master_archive_v1/EV37_SUMMARY.md)+[P55](work/evo_p55_rc2p1_early_closure_v1/P55_CLOSURE_SUMMARY.md) 双红队 PASS，`NO_CANDIDATE/RESEARCH_ONLY`，`NEXT_NONE`)。

## 2. 现役监控与底座
- 专业源(2026-12-09)：唯一源`market-data/tq-pro-archive/`，旧26席封存；监控`live_monitor/config.json`用`ACTIVE_ALL_SHADOWS_AND_INCUBATORS_PROTIANQIN`+`tq-pro-archive-unified/v1`；TG：`cand_scurve_evo2_full_routed_v2`、`cand_cascade_v3_p3_fs3_swing_60m_1d_v2`。
- SOP v3.3：四路入口(Route-A/B/C/D)、G1~G4锁、K-MA 84D、12状态机、WRC/SPA与诊断隔离([SOP](docs/AGENT_SAMPLE_EVOLUTION_SOP.md))。

## 3. 待办、索引与 Kaggle 封板
- [Ticket1](handoff/ticket1_20261212_v3_1_hygiene/README.md)（LIKE/几何待集成）、`BACKLOG-20261202-01`（`MA20/35` 离场/`EVO3` 暂缓）、工作台天勤 Pro `2025-07-01`｜[样本池](quant_lib/diagnostics/triage_samples_pool.json)｜[账本](runs/evolution_ledger.jsonl)(345行 `00ce1ee7`：前341行 `a24e8d8d`+`trial_id 433..436` CP-5)。
- [Kaggle快照](handoff/archive/20261216-0147_lifecycle_review/NOW.md)；[Stop-INC01](shotcut/conversations/2026-12-15_stop_inc01_final_adjudication_archive.md) 永汰 M3；[Stop-R2P1](shotcut/conversations/2026-12-16_stop_r2p1_final_adjudication_archive.md) 工程 PASS/统计 `PIPELINE_INVALID`，路线2 HOLD 禁蒸馏，路线3 仅 Stage0 有条件过，2024/5品种/2025–26 锁。
