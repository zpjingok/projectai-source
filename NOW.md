# NOW

> [ME](handoff/lifecycle_to_batch5_20261216/MARKET_ELIGIBILITY_V1.md)(Gemini已审未签)｜≤60行/6144B [旧档](shotcut/archive/NOW_archive_20261202.md)·[12-13](shotcut/conversations/2026-12-13_now_md_hygiene_archive.md)

**2026-12-19 · [LC5 索引](handoff/README.md)** RC2.1、锚Rev1.1、D1.2、D-88、[D1.2.1](handoff/lifecycle_to_batch5_20261216/D1_2_1_CLOSE.md)。E00/E01/E02(HOLD)/E03(STOP_CONFIG禁X20)/EV00已签。

[CAL](work/evo_cal_rev1_v3/DELIVERY.json) `af9fe598` 红队+Gemini双目录 `ACCEPTED(CAL-REV1-R2)`(合成工具)。[V43](work/evo_v43_rev1_v1/DELIVERY.json) `fc367d82` `ACCEPTED(V43-REV1, SYNTHETIC_TOOL_ONLY)`，EV37 `K=null` `HOLD_MISSING_TRIAL_ARM_INVENTORY`。

W20 `eff341a2` 红队+Gemini勘误重验 `ACCEPTED(W20-REV1, G0_BLIND_CENSUS)`；2020–2023外折H32 310/381/356/372 `HOLD_CAPACITY`，W21冻结(原封存`UNVERIFIED`，复算/重放`REPLAYED`)。

**2026-12-20 · W23-G0 封板 `ae22e69d`**（[work/evo_w23_census_v1/](work/evo_w23_census_v1/DELIVERY.json)，`W23-G0_REVIEW.zip` `50596541...`）：本地零上下文红队 `REDTEAM_PASS`（`INDEPENDENT_REVIEW_LOCAL.md` `109c244d...`）+云端Gemini双空白目录重放、纯`Fraction`独立重写、12/12外部重刷清单攻击及5组反例通过。
- 裁决分离：工程 `ACCEPTED(W23-G0_G0_BLIND_CENSUS_ENGINEERING_V1)`；科学 `NOT_MEASURED`(0科学票，真实Y/胜率/功效/AUC/盈亏未测)；公开重放`REPLAYED`，D10 60m汇总守恒`ARTIFACT_ONLY`，本地原始parquet与`private_local/*.jsonl.gz`明文`UNVERIFIED`。
- 五主池容量(外折`N_fold>=500`)：`arc_observe`(2020_val=606)、`sprint_observe`(2020_val=689)->`P0_REVIEW_ONLY`；`s_bend_observe`(468)、`s_bend_confirm`(251)、`rail_switch_observe`(472)->`HOLD_CAPACITY`冻结(禁跨池拼凑/挑折)。`P0_REVIEW_ONLY`仅原始容量达标，未准揭盲读Y或开下游单。`NEXT_NONE`

## 1. 主线状态（`<=2024-12-31` 开发锁 · `OOT_2025/Vault_2026` 零消耗）
- 基线/作废：Run 282(FAIL)、Wave 1~3(`P-01~P-14`)、Run 284/285 见[快照](handoff/ticket1_20261212_v3_1/now_historical_baseline.md)；`pre2025_fast_cache.npz`/旧26席/`DEPRECATED`停用。
- 数据边界：`2024`(`A24`)纯盲零触碰；`>=2025`仅许`<=t`零盈亏几何锚与挖除记账(AGENTS#8/Rev1.1)，禁入`<=2023`。
- WO-01(`46adf37a` PASS)：同源算分/双账本桥接/四路解绑，免8780实点([纪要](shotcut/conversations/2026-12-13_wo01_audit_and_completion.md))。
- WO-04/Foundation r3(`311135bc` PASS)：B0对账/5折/8门禁/坏模型反例，GPU停([r3](handoff/kaggle_foundation_r3/README.md)｜[v2](handoff/kaggle_foundation_v2/README.md)｜[B0v3](handoff/kaggle_batch0_finish_v3/README.md))。
- WO-02(`6c87941d` PASS)：`S-B1`/`Evo2 v2`逐笔对拍、9年重放、`L1~L4`/`C0~C6`消融；留`RiverContext`/`X-CH3/StepBECh3`，汰`W25/C5/C6`/5m([纪要](shotcut/conversations/2026-12-13_wo02_legacy_parity_and_ablation.md))。
- WO-02B(`4c4fadad` PASS)：9年15品种纯入场+`L3` 4臂拆解；锁`E0/E1`，汰`Evo2_Tier_B/C_IT`([纪要](shotcut/conversations/2026-12-13_wo02b_entry_purity_and_exit_4arm.md))。
- WO-03(`10c1dbe1` PASS)：4池24原型全`REJECT`，`8780` 120卡0点击([纪要](shotcut/conversations/2026-12-13_wo03_winner_loser_trajectory_distill.md))：
  - 主波段：`A2_SB1_MainTF(30/60/240m)`0参(`E1 +512.8/+446.2R,MAR 8.58`)+`B2_Evo2A_MainTF(30/60/120/240m)`0参(`MAR 3.88`)与`P3(cost_1t_r<=0.0581,MAR 5.30)`(禁剔120m)。
  - 短波段：`A1_SB1_ShortTF(10/15m)` `P6`(`cost_1t_r<=0.0329,km_t<=1.9065,traj_k_fast_surge<=0.9148`;`E1 +356.8/+278.5R,MaxDD 56.6R,MAR 6.30`)待`Route-D`；永汰`B1_Evo2A_15m`。
- 路由：Route-D/WO-05/06/GPU停，Batch0–4禁自放。`CP-1..4`签收；[D-88](work/LC5_EVO_CHECKPOINT_GATE.md) `CP-5`([EV37](work/evo_pkg13_ev37_master_archive_v1/EV37_SUMMARY.md)+[P55](work/evo_p55_rc2p1_early_closure_v1/P55_CLOSURE_SUMMARY.md)双红队PASS，`NO_CANDIDATE/RESEARCH_ONLY`，终审已收，门禁待登记，`NEXT_NONE`)。

## 2. 现役监控与底座
- 专业源(2026-12-09)：唯一源`market-data/tq-pro-archive/`([切源](shotcut/conversations/2026-12-09_tq_pro_archive_unified_cutover.md))；旧26席封存([快照](live_monitor/state/_frozen_snapshots/2026-12-09_pre_protianqin_cutover/FROZEN_SNAPSHOT_MANIFEST.md))。
- 监控：`live_monitor/config.json`用`ACTIVE_ALL_SHADOWS_AND_INCUBATORS_PROTIANQIN`+`tq-pro-archive-unified/v1`；TG：`cand_scurve_evo2_full_routed_v2`、`cand_cascade_v3_p3_fs3_swing_60m_1d_v2`。
- SOP v3.3：四路入口(Route-A/B/C/D)、G1~G4锁、K-MA 84D、12状态机、WRC/SPA与诊断隔离([SOP](docs/AGENT_SAMPLE_EVOLUTION_SOP.md))。

## 3. 暂缓待办与索引
- [Ticket1](handoff/ticket1_20261212_v3_1_hygiene/README.md)：LIKE已记，几何复验过，待集成。
- 形态：[S-0374](shotcut/conversations/2026-12-10_s0374_phase_order.md)｜[8空头](shotcut/conversations/2026-12-10_eight_sample_ma_sequence.md)｜[自然波段四卡](shotcut/conversations/2026-12-12_natural_wave_segmentation.md)(PASS)；待核：[s2](shotcut/conversations/2026-12-10_audit_fix_kma84_s2.md)(20条`d_final<=0.38`)｜[R8](shotcut/conversations/2026-12-11_self_learner_round8.md)(PASS)。
- `BACKLOG-20261202-01`：`MA20/35`离场(并`WO-02B` `E3`)；`EVO3`暂缓。
- 工作台：天勤Pro `2025-07-01`；[审计](shotcut/conversations/2026-12-10_independent_audit_verification_and_fix_plan.md)｜[样本池](quant_lib/diagnostics/triage_samples_pool.json)｜[账本](runs/evolution_ledger.jsonl)(345行`00ce1ee7`：前341行`a24e8d8d`+`trial_id 433..436` CP-5)。

## Kaggle 封板与续接
- [快照](handoff/archive/20261216-0147_lifecycle_review/NOW.md)存Foundation/smoke/Batch 1–1.5r2与终审。旧A″废，W2-B v2净化过。[Stop-INC01](shotcut/conversations/2026-12-15_stop_inc01_final_adjudication_archive.md)永汰M3。
- [Stop-R2P1](shotcut/conversations/2026-12-16_stop_r2p1_final_adjudication_archive.md)工程PASS/统计PIPELINE_INVALID；路线2 HOLD禁蒸馏；路线3仅Stage 0设计有条件过；2024/5品种/2025–26锁。
