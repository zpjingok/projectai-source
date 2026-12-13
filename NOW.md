# NOW

> 开工读三件套（硬上限 `<= 60` 行 / `<= 6,144` 字节）。旧归档 `shotcut/archive/NOW_archive_20261202.md` 与 [2026-12-13 瘦身归档](shotcut/conversations/2026-12-13_now_md_hygiene_archive.md)。

## 1. 当前阶段与主线状态（严守 `<= 2024-12-31` 开发锁 · `OOT_2025 / Vault_2026` 零消耗）
- **历史基线与已作废项**：Run 282（FAIL）、Wave 1~3（`P-01~P-14`）、Run 284/285 真实主力基线见 [NOW 快照](handoff/ticket1_20261212_v3_1/now_historical_baseline.md)；`pre2025_fast_cache.npz`、旧 26 席与 `DEPRECATED` 脚本已停用。
- **数据边界红线**：`>= 2025` 样本卡仅允许用于 Stage 1 零盈亏形态核对与个案复盘（须记账，见 AGENTS 第 8 条 / SOP §0.5），严禁进入 `<= 2024` Stage 2 与批量盈亏评价。
- **WO-01 已签收合入（`46adf37a` PASS）**：看图算分同源、双账本桥接与四路解绑落地；ZPJ 豁免 8780 手工实点，永久保留上轮旧测试缓存读取披露（[纪要](shotcut/conversations/2026-12-13_wo01_audit_and_completion.md)）。
- **WO-04 / Foundation r3 已合入（`311135bc` PASS）**：B0 对账、5 折嵌套协议、8 项审计门禁与坏模型反例已落地，GPU 暂停待独立排期（[r3](handoff/kaggle_foundation_r3/README.md)｜[v2](handoff/kaggle_foundation_v2/README.md)｜[Batch0 v3](handoff/kaggle_batch0_finish_v3/README.md)）。
- **WO-02 已封板合入（`6c87941d` PASS）**：`S-B1` 与 `Evo2 v2` 100% 逐笔对拍、9 年 `raw_candidates` 重放、`L1~L4` 物理四分家与 `C0~C6` 消融完成；保留 `RiverContext` 与 `X-CH3/StepBECh3` 主干，淘汰 `W25` / `C5` / `C6` / 国内 5m（[纪要](shotcut/conversations/2026-12-13_wo02_legacy_parity_and_ablation.md)）。
- **当前在途**：`WO-02B`（入场纯几何 MFE/MAE 体检 + 围绕 `L3` 浮盈回吐的 4 臂零拟合离场拆解）。

## 2. 现役监控、专业源与蒸馏底座
- **专业源统一切换（2026-12-09）**：唯一源 `market-data/tq-pro-archive/`（[切源纪要](shotcut/conversations/2026-12-09_tq_pro_archive_unified_cutover.md)）；旧 26 席封存（[快照清单](live_monitor/state/_frozen_snapshots/2026-12-09_pre_protianqin_cutover/FROZEN_SNAPSHOT_MANIFEST.md)）。
- **监控现役**：`live_monitor/config.json` 用 `ACTIVE_ALL_SHADOWS_AND_INCUBATORS_PROTIANQIN` + `tq-pro-archive-unified/v1`；Telegram 推流 `cand_scurve_evo2_full_routed_v2`、`cand_cascade_v3_p3_fs3_swing_60m_1d_v2`。
- **SOP 执行卡 v3.3**：四路独立入口（Route-A/B/C/D）、G1~G4 硬锁、K-MA 84D、12 状态机、WRC/SPA 与诊断队列隔离（[执行卡](docs/AGENT_SAMPLE_EVOLUTION_SOP.md)）。

## 3. 暂缓待办与核心索引
- [Ticket1](handoff/ticket1_20261212_v3_1_hygiene/README.md)：LIKE 已记，几何复验通过，待并行集成。
- **样本形态与均线时序**：[S-0374 时序](shotcut/conversations/2026-12-10_s0374_phase_order.md)｜[8 空头均线时序](shotcut/conversations/2026-12-10_eight_sample_ma_sequence.md)｜[自然波段四卡](shotcut/conversations/2026-12-12_natural_wave_segmentation.md)（主干 PASS）。
- **Stage 1 待核图队列**：[s2 重扫](shotcut/conversations/2026-12-10_audit_fix_kma84_s2.md)（20 条 `d_final<=0.38`）｜[Round 8 交接](shotcut/conversations/2026-12-11_self_learner_round8.md)（PASS）。
- **`BACKLOG-20261202-01`**：固定入场验证 `MA20/MA35` 趋势结构离场（已并入 `WO-02B` `E3` 臂检验）；`EVO3` 谷底止损暂缓。
- **工作台与索引**：天勤 Pro 默认起点 `2025-07-01`；[审计修复](shotcut/conversations/2026-12-10_independent_audit_verification_and_fix_plan.md)｜[样本池](quant_lib/diagnostics/triage_samples_pool.json)｜[试验账本](runs/evolution_ledger.jsonl)（220 条）。
