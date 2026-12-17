# NOW

> 开工读三件套（硬上限 `<= 60` 行 / `<= 6,144` 字节）。旧归档 `shotcut/archive/NOW_archive_20261202.md` 与 [2026-12-13 瘦身归档](shotcut/conversations/2026-12-13_now_md_hygiene_archive.md)。

**2026-12-17 · [RC2.1](handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md) · [锚Rev1.1](handoff/lifecycle_to_batch5_20261216/ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md) · [演变D1.2](handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md)（[EV00已签收](handoff/lifecycle_to_batch5_20261216/EV00_CLOSE.md)，[01b草案待Gemini代决](handoff/lifecycle_to_batch5_20261216/EV01_01B_ANTIGRAVITY.md)）**　E00、[E01](shotcut/conversations/2026-12-16_e01_data_bridge_closure_archive.md)、[E02](shotcut/conversations/2026-12-16_e02_atr60_denom_closure_archive.md)(`HOLD`)、[E03](shotcut/conversations/2026-12-17_e03_world_first_passage_closure_archive.md)(`STOP_CONFIG`,禁X20)、[EV00/01a_rev2](shotcut/conversations/2026-12-17_ev00_01a_rev2_closure_archive.md)(`ACCEPT_INTERFACE_ONLY`,`161900c5`)签收；[D-86](knowledge/DECISIONS_ACTIVE.md)扩围委托Gemini代决D1.2(`<2024` S/D CPU)；成交桥未签禁A31–35/V41。

## 1. 当前阶段与主线状态（严守 `<= 2024-12-31` 开发锁 · `OOT_2025 / Vault_2026` 零消耗）
- **历史基线与已作废项**：Run 282（FAIL）、Wave 1~3（`P-01~P-14`）、Run 284/285 真实主力基线见 [NOW 快照](handoff/ticket1_20261212_v3_1/now_historical_baseline.md)；`pre2025_fast_cache.npz`、旧 26 席与 `DEPRECATED` 脚本已停用。
- **数据边界**：`2024`(`A24`)纯盲零触碰；`>=2025` 样本仅许 `<=t` 零盈亏几何锚与挖除记账(AGENTS#8/锚Rev1.1)，禁入 `<=2023` 评价。
- **WO-01 合入（`46adf37a` PASS）**：看图算分同源、双账本桥接与四路解绑；豁免 8780 实点，留旧缓存披露（[纪要](shotcut/conversations/2026-12-13_wo01_audit_and_completion.md)）。
- **WO-04 / Foundation r3 合入（`311135bc` PASS）**：B0 对账、5 折嵌套、8 门禁与坏模型反例落地，GPU 暂停（[r3](handoff/kaggle_foundation_r3/README.md)｜[v2](handoff/kaggle_foundation_v2/README.md)｜[Batch0 v3](handoff/kaggle_batch0_finish_v3/README.md)）。
- **WO-02 封板（`6c87941d` PASS）**：`S-B1`/`Evo2 v2` 100% 逐笔对拍、9 年 `raw_candidates` 重放、`L1~L4` 四分家与 `C0~C6` 消融；留 `RiverContext` 与 `X-CH3/StepBECh3`，汰 `W25/C5/C6`/国内 5m（[纪要](shotcut/conversations/2026-12-13_wo02_legacy_parity_and_ablation.md)）。
- **WO-02B 封板（`4c4fadad` PASS）**：9 年 15 品种纯入场体检 + `L3` 4 臂零拟合拆解；冻结离场（固定 `E0/E1`），汰 `Evo2_Tier_B` 与 `Evo2_Tier_C_IT`（[纪要](shotcut/conversations/2026-12-13_wo02b_entry_purity_and_exit_4arm.md)）。
- **WO-03 封板（`10c1dbe1` PASS）**：4 池 24 原型全记 `REJECT`，`8780` 120 卡 **0 点击**免看（[纪要](shotcut/conversations/2026-12-13_wo03_winner_loser_trajectory_distill.md)）：
  - **主波段双核**：`A2_SB1_MainTF (30m+60m+240m)` 0 参（`E1 +512.8/+446.2 R, MAR 8.58`）+ `B2_Evo2A_MainTF (30m+60m+120m+240m)` 0 参（`MAR 3.88`）与 `P3 (cost_1t_r <= 0.0581, MAR 5.30)`（禁剔 `120m`）。
  - **短波段袖套**：`A1_SB1_ShortTF (10m+15m)` `P6`（`cost_1t_r <= 0.0329`、`km_t <= 1.9065`、`traj_k_fast_surge <= 0.9148` 冻结；`E1 +356.8/+278.5 R, MaxDD 56.6 R, MAR 6.30`），留 `REJECT` 待 `Route-D` 终审。
  - **永久淘汰**：`B1_Evo2A_15m`。
- **路由调度**　Route-D/WO-05/06、GPU 停，Batch 0–4 禁自动释放。E03 终验 `STOP_CONFIG`(`271e8a54`,禁X20)；`E04` 搁置；`EV00/01a_rev2` 终验 `ACCEPT_INTERFACE_ONLY`(`161900c5`)，`ADV-EV30-01` 转入 `EV30+`；ZPJ 扩围 `D-86` 授权云端 Gemini 代决 `D1.2`（`<2024` S/D CPU），下一步待 Gemini 会审代决签发 `01b/EV01` 小样（`CZCE.OI 60m`）。

## 2. 现役监控、专业源与蒸馏底座
- **专业源统一切换（2026-12-09）**：唯一源 `market-data/tq-pro-archive/`（[切源纪要](shotcut/conversations/2026-12-09_tq_pro_archive_unified_cutover.md)）；旧 26 席封存（[快照清单](live_monitor/state/_frozen_snapshots/2026-12-09_pre_protianqin_cutover/FROZEN_SNAPSHOT_MANIFEST.md)）。
- **监控现役**：`live_monitor/config.json` 用 `ACTIVE_ALL_SHADOWS_AND_INCUBATORS_PROTIANQIN` + `tq-pro-archive-unified/v1`；Telegram 推流 `cand_scurve_evo2_full_routed_v2`、`cand_cascade_v3_p3_fs3_swing_60m_1d_v2`。
- **SOP 执行卡 v3.3**：四路独立入口（Route-A/B/C/D）、G1~G4 硬锁、K-MA 84D、12 状态机、WRC/SPA 与诊断队列隔离（[执行卡](docs/AGENT_SAMPLE_EVOLUTION_SOP.md)）。

## 3. 暂缓待办与核心索引
- [Ticket1](handoff/ticket1_20261212_v3_1_hygiene/README.md)：LIKE 已记，几何复验通过，待并行集成。
- **样本形态与均线时序**：[S-0374 时序](shotcut/conversations/2026-12-10_s0374_phase_order.md)｜[8 空头均线时序](shotcut/conversations/2026-12-10_eight_sample_ma_sequence.md)｜[自然波段四卡](shotcut/conversations/2026-12-12_natural_wave_segmentation.md)（主干 PASS）。
- **Stage 1 待核图队列**：[s2 重扫](shotcut/conversations/2026-12-10_audit_fix_kma84_s2.md)（20 条 `d_final<=0.38`）｜[Round 8 交接](shotcut/conversations/2026-12-11_self_learner_round8.md)（PASS）。
- **`BACKLOG-20261202-01`**：固定入场验证 `MA20/MA35` 趋势结构离场（已并入 `WO-02B` `E3` 臂检验）；`EVO3` 谷底止损暂缓。
- **工作台与索引**：天勤 Pro 默认起点 `2025-07-01`；[审计修复](shotcut/conversations/2026-12-10_independent_audit_verification_and_fix_plan.md)｜[样本池](quant_lib/diagnostics/triage_samples_pool.json)｜[试验账本](runs/evolution_ledger.jsonl)（319 行：前 318 行 `c979ba65` 守恒 + `trial_id=410` E03）。

## Kaggle 封板与续接
- [本轮前完整快照](handoff/archive/20261216-0147_lifecycle_review/NOW.md) 保留 Foundation、smoke、Batch 1 至 1.5r2 和各次终审入口。旧 A″ 作废，W2-B v2 净化通过。[Stop-INC01](shotcut/conversations/2026-12-15_stop_inc01_final_adjudication_archive.md) 永久退役当前 M3。
- [Stop-R2P1](shotcut/conversations/2026-12-16_stop_r2p1_final_adjudication_archive.md) 工程 PASS，统计 PIPELINE_INVALID。路线 2 HOLD，禁蒸馏。路线 3 仅 Stage 0 设计有条件通过。2024 不参与新开发，5 迁移品种与 2025/26 继续锁定。
