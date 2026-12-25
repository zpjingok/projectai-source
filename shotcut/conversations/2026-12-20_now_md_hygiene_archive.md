# NOW.md 卫生瘦身归档（2026-12-20｜GOV-D13-POST-BASE30-01）

本文件保存父提交 `793570cac9fa92edc8080dc7888913a70034a4e0` 上、执行 `GOV-D13-POST-BASE30-01` 瘦身前的 `NOW.md` 完整原样快照，供追溯查询，不进入开工必读三件套。

- **工单**：`GOV-D13-POST-BASE30-01`（纯文档治理单，`real_y = 0`，`scientific_tickets = 0`，`evolution_ledger_lines = 345`）
- **原父提交**：`793570cac9fa92edc8080dc7888913a70034a4e0`
- **归档前 `NOW.md`**：`34` 行、`6,130` 字节（距 `6,144` B 硬上限仅余 `14` B）
- **归档前 `NOW.md` SHA-256**：`8d82b599ba2bef546769d877805d100c3862c73cb693ac73592aa5018c9907fd`

---

## 归档前 `NOW.md` 完整原文（34 行逐字原样）

```markdown
# NOW

> [D1.3](handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_3.md) 设计复核通过·1A/1B未签·30日簇主因待证
> [ME](handoff/lifecycle_to_batch5_20261216/MARKET_ELIGIBILITY_V1.md)(已审未签)｜≤60行/6144B [旧档](shotcut/archive/NOW_archive_20261202.md)·[12-13](shotcut/conversations/2026-12-13_now_md_hygiene_archive.md)

**2026-12-19 · [LC5](handoff/README.md)** RC2.1/Rev1.1/D1.2/D-88/[D1.2.1](handoff/lifecycle_to_batch5_20261216/D1_2_1_CLOSE.md)。E00/E01/E02(HOLD)/E03(STOP_CONFIG禁X20)/EV00已签。
[CAL](work/evo_cal_rev1_v3/DELIVERY.json) `af9fe598` `ACCEPTED(CAL-REV1-R2)`(合成工具)；[V43](work/evo_v43_rev1_v1/DELIVERY.json) `fc367d82` `ACCEPTED(V43-REV1, SYNTHETIC_TOOL_ONLY)`，EV37 `K=null` `HOLD_MISSING_TRIAL_ARM_INVENTORY`；W20 `eff341a2` `ACCEPTED(W20-REV1, G0_BLIND_CENSUS)`，2020–2023外折H32 310/381/356/372 `HOLD_CAPACITY`，W21冻结(原封存`UNVERIFIED`，勘误复算/重放`REPLAYED`)。

**2026-12-20 · W23-G0 `ae22e69d` / P0 `034b6f19` / P1 `82754fb3`**（0 `.parquet`/0手绘/0真实Y(`NOT_MEASURED`)/0科学票，账本345行`00ce1ee7`）：
- **[W23-G0](work/evo_w23_census_v1/DELIVERY.json)**(ZIP `50596541`, 红队`REDTEAM_PASS` `109c244d`+Gemini 12/12)：`ACCEPTED(W23-G0_G0_BLIND_CENSUS_ENGINEERING_V1)`(`REPLAYED`/汇总`ARTIFACT_ONLY`/私文`UNVERIFIED`)；外折`>=500`：`arc_observe`(606)/`sprint_observe`(689)->`P0_REVIEW_ONLY`，`s_bend_observe`(468)/`s_bend_confirm`(251)/`rail_switch_observe`(472)->`HOLD_CAPACITY`。
- **[W23-P0](work/evo_w23_p0_pregate_v1/DELIVERY.json)**(ZIP `ab9db4cb`, 红队`REDTEAM_PASS` `3f4a4115`+Gemini 5440格/316800种子/15/15)：`ACCEPTED(W23-P0_REV1_1_FIVE_AXIS_BLIND_PREGATE_AND_PREREGISTRATION_V1)`(`REPLAYED`/拒识弧4.49%–7.76%、冲4.07%–8.85%、原/诱24/24 `ARTIFACT_ONLY`/私文`UNVERIFIED`)；锁`arc_observe`(`W_SLOT_06`,4939,`45217529`)/`sprint_observe`(`W_SLOT_07`,5391,`8dd7385a`)独立(禁`OR`)、`blind_tunable_geometry_slots=0`、`M0=13/M1_unord=44/M1=71`、`m_preregistered=15`(`SE_max=0.002813`,`delta=0.010`)、`ADVISORY-W23P0-01`(`g_norm/h_norm`)，3冻结池+`D1.2 §10.4`(`W_SLOT_11`)维持`HOLD_CAPACITY_FROZEN`(留`m=15`)。
- **W23-P1**([work/evo_w23_p1_calibration_v1/](work/evo_w23_p1_calibration_v1/DELIVERY.json), ZIP `8c2db11c`, 红队`REDTEAM_PASS` `ea4a79d6`+Gemini双空白重放/22/22收据锁键/74720种子0碰撞/22/22重渲重签)：工程`ACCEPTED(W23-P1_SYNTHETIC_CALIBRATION_ENGINEERING_V1)`(公开`REPLAYED`/22槽`ARTIFACT_ONLY`/红队`DOCUMENT_ONLY`/`private_local/`锁及44000轮与上游明文`UNVERIFIED`)；校准均**`CALIBRATION_FAIL`**——`W23_ARC_G1`(`W_SLOT_06`) 8 PASS/0 HOLD/3 FAIL(`v3A`、`P1_delta` 1275/2000、`P1_2delta` 1364/2000 FAIL)，`W23_SPRINT_G1`(`W_SLOT_07`) 8 PASS/1 HOLD/2 FAIL(`v3A`、`P1_delta` 1483/2000 FAIL、`P1_2delta` 1615/2000 HOLD)；6混淆零控16/16 PASS(无序防线生效)，败因系交并`min` `v3A`詹森负偏移(单臂`<=0.00022`)及单`60m` 4年50 `sync_30d`簇`SE(0.0040~0.0045)>SE_max(0.002813)`。**`W23-P2`硬封锁(禁启动)，`NEXT_NONE`**。

## 1. 主线（开发≤2024-12-31，OOT_2025/Vault_2026零消耗）
- 基线/作废：Run282(FAIL)/Wave1~3(`P-01~P-14`)/Run284/285见[快照](handoff/ticket1_20261212_v3_1/now_historical_baseline.md)；`pre2025_fast_cache.npz`/旧26席/`DEPRECATED`停用。
- 数据边界：`2024`(`A24`)纯盲零触碰；`>=2025`仅许`<=t`零盈亏几何锚+挖除记账(AGENTS#8/Rev1.1)，禁入`<=2023`。
- WO-01(`46adf37a` PASS)：同源算分/双账本/四路解绑，免8780实点；WO-04/Foundation r3(`311135bc` PASS)：B0/5折/8门禁/坏模型反例，GPU停([r3](handoff/kaggle_foundation_r3/README.md))。
- WO-02(`6c87941d` PASS)：`S-B1`/`Evo2 v2`逐笔对拍/9年/`L1~L4`/`C0~C6`消融，留`RiverContext`/`X-CH3/StepBECh3`，汰`W25/C5/C6`/5m；WO-02B(`4c4fadad` PASS)：9年15品种+`L3`4臂，锁`E0/E1`，汰`Evo2_Tier_B/C_IT`。
- WO-03(`10c1dbe1` PASS)：4池24原型全`REJECT`，`8780`120卡0点击：
  - 主波段：`A2_SB1_MainTF(30/60/240m)`0参(`E1 +512.8/+446.2R,MAR 8.58`)+`B2_Evo2A_MainTF(30/60/120/240m)`0参(`MAR 3.88`)+`P3(cost_1t_r<=0.0581,MAR 5.30)`(禁剔120m)。
  - 短波段：`A1_SB1_ShortTF(10/15m)` `P6`(`cost_1t_r<=0.0329,km_t<=1.9065,traj_k_fast_surge<=0.9148`;`E1 +356.8/+278.5R,MaxDD 56.6R,MAR 6.30`)待`Route-D`；永汰`B1_Evo2A_15m`。
- 路由：Route-D/WO-05/06/GPU停，Batch0–4禁自放。`CP-1..4`签收；[D-88](work/LC5_EVO_CHECKPOINT_GATE.md) `CP-5`([EV37](work/evo_pkg13_ev37_master_archive_v1/EV37_SUMMARY.md)+[P55](work/evo_p55_rc2p1_early_closure_v1/P55_CLOSURE_SUMMARY.md)双红队PASS，`NO_CANDIDATE/RESEARCH_ONLY`，终审已收，门禁待登记，`NEXT_NONE`)。

## 2. 现役监控与底座
- 专业源(2026-12-09)：唯一源`market-data/tq-pro-archive/`，旧26席封存；监控`live_monitor/config.json`用`ACTIVE_ALL_SHADOWS_AND_INCUBATORS_PROTIANQIN`+`tq-pro-archive-unified/v1`；TG：`cand_scurve_evo2_full_routed_v2`、`cand_cascade_v3_p3_fs3_swing_60m_1d_v2`。
- SOP v3.3：四路入口(Route-A/B/C/D)、G1~G4锁、K-MA 84D、12状态机、WRC/SPA与诊断隔离([SOP](docs/AGENT_SAMPLE_EVOLUTION_SOP.md))。

## 3. 待办与索引
- [Ticket1](handoff/ticket1_20261212_v3_1_hygiene/README.md)：LIKE已记/几何过/待集成；`BACKLOG-20261202-01`：`MA20/35`离场(并`WO-02B` `E3`)、`EVO3`暂缓；形态/核图(S-0374/8空头/自然波段PASS、s2重扫20条`<=0.38`/R8 PASS)见`shotcut/conversations/`。
- 工作台：天勤Pro `2025-07-01`；[样本池](quant_lib/diagnostics/triage_samples_pool.json)｜[账本](runs/evolution_ledger.jsonl)(345行`00ce1ee7`：前341行`a24e8d8d`+`trial_id 433..436` CP-5)。

## Kaggle 封板与续接
- [快照](handoff/archive/20261216-0147_lifecycle_review/NOW.md)存Foundation/smoke/Batch1–1.5r2与终审；旧A″废，W2-B v2过；[Stop-INC01](shotcut/conversations/2026-12-15_stop_inc01_final_adjudication_archive.md)永汰M3。
- [Stop-R2P1](shotcut/conversations/2026-12-16_stop_r2p1_final_adjudication_archive.md)工程PASS/统计PIPELINE_INVALID；路线2 HOLD禁蒸馏；路线3仅Stage0有条件过；2024/5品种/2025–26锁。
```
