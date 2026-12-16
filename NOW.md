# NOW

> 开工读三件套（硬上限 `<= 60` 行 / `<= 6,144` 字节）。旧归档 `shotcut/archive/NOW_archive_20261202.md` 与 [2026-12-13 瘦身归档](shotcut/conversations/2026-12-13_now_md_hygiene_archive.md)。

## 1. 当前阶段与主线状态（严守 `<= 2024-12-31` 开发锁 · `OOT_2025 / Vault_2026` 零消耗）
- **历史基线与已作废项**：Run 282（FAIL）、Wave 1~3（`P-01~P-14`）、Run 284/285 真实主力基线见 [NOW 快照](handoff/ticket1_20261212_v3_1/now_historical_baseline.md)；`pre2025_fast_cache.npz`、旧 26 席与 `DEPRECATED` 脚本已停用。
- **数据边界红线**：`>= 2025` 样本卡仅允许用于 Stage 1 零盈亏形态核对与个案复盘（须记账，见 AGENTS 第 8 条 / SOP §0.5），严禁进入 `<= 2024` Stage 2 与批量盈亏评价。
- **WO-01 已签收合入（`46adf37a` PASS）**：看图算分同源、双账本桥接与四路解绑落地；ZPJ 豁免 8780 手工实点，永久保留上轮旧测试缓存读取披露（[纪要](shotcut/conversations/2026-12-13_wo01_audit_and_completion.md)）。
- **WO-04 / Foundation r3 已合入（`311135bc` PASS）**：B0 对账、5 折嵌套协议、8 项审计门禁与坏模型反例已落地，GPU 暂停待独立排期（[r3](handoff/kaggle_foundation_r3/README.md)｜[v2](handoff/kaggle_foundation_v2/README.md)｜[Batch0 v3](handoff/kaggle_batch0_finish_v3/README.md)）。
- **WO-02 已封板合入（`6c87941d` PASS）**：`S-B1` 与 `Evo2 v2` 100% 逐笔对拍、9 年 `raw_candidates` 重放、`L1~L4` 物理四分家与 `C0~C6` 消融完成；保留 `RiverContext` 与 `X-CH3/StepBECh3` 主干，淘汰 `W25` / `C5` / `C6` / 国内 5m（[纪要](shotcut/conversations/2026-12-13_wo02_legacy_parity_and_ablation.md)）。
- **WO-02B 已封板合入（`4c4fadad` PASS）**：9 年 15 品种纯入场几何体检 + `L3` 4 臂零拟合离场拆解完成；彻底冻结离场微调（固定 `E0/E1` 标尺），正式淘汰 `Evo2_Tier_B` 与 `Evo2_Tier_C_IT`（[纪要](shotcut/conversations/2026-12-13_wo02b_entry_purity_and_exit_4arm.md)）。
- **WO-03 已封板合入（`10c1dbe1` PASS）**：4 池 24 原型全记 `REJECT` 保持原样，`8780` 120 张诊断卡人工 **0 点击**免看（[纪要](shotcut/conversations/2026-12-13_wo03_winner_loser_trajectory_distill.md)）：
  - **主波段双核锁定**：`A2_SB1_MainTF (30m+60m+240m)` 0 参基线（`E1 +512.8/+446.2 R, MAR 8.58`）+ `B2_Evo2A_MainTF (30m+60m+120m+240m)` 0 参基线（`MAR 3.88`）与 1 参摩擦锁 `P3 (cost_1t_r <= 0.0581, MAR 5.30)`（禁事后剔 `120m`）。
  - **短波段候选袖套锁定**：`A1_SB1_ShortTF (10m+15m)` `P6`（`cost_1t_r <= 0.0329`、`km_t <= 1.9065`、`traj_k_fast_surge <= 0.9148`，参数冻结；Full `E1 +356.8/+278.5 R, MaxDD 56.6 R, MAR 6.30`），保留台账 `REJECT`，留待后续 `Route-D` 等风险预算终审。
  - **永久淘汰**：`B1_Evo2A_15m` 归档淘汰。
- **当前路由调度**：已暂停 `Route-D` / `WO-05` / `WO-06`；当前主线优先由 Codex 推进本地 `Kaggle Batch 0–4` 至闭环解除 `PROTECTED_BEFORE.json` 并发锁，随后再恢复 `Route-D`（`{A2_0param, B2_0param/P3, A1_P6_Sleeve}` 等风险预算终审）与纯 `ATR14` 净推进标签的新一轮 `WO-05/06` 蒸馏。

## 2. 现役监控、专业源与蒸馏底座
- **专业源统一切换（2026-12-09）**：唯一源 `market-data/tq-pro-archive/`（[切源纪要](shotcut/conversations/2026-12-09_tq_pro_archive_unified_cutover.md)）；旧 26 席封存（[快照清单](live_monitor/state/_frozen_snapshots/2026-12-09_pre_protianqin_cutover/FROZEN_SNAPSHOT_MANIFEST.md)）。
- **监控现役**：`live_monitor/config.json` 用 `ACTIVE_ALL_SHADOWS_AND_INCUBATORS_PROTIANQIN` + `tq-pro-archive-unified/v1`；Telegram 推流 `cand_scurve_evo2_full_routed_v2`、`cand_cascade_v3_p3_fs3_swing_60m_1d_v2`。
- **SOP 执行卡 v3.3**：四路独立入口（Route-A/B/C/D）、G1~G4 硬锁、K-MA 84D、12 状态机、WRC/SPA 与诊断队列隔离（[执行卡](docs/AGENT_SAMPLE_EVOLUTION_SOP.md)）。

## 3. 暂缓待办与核心索引
- [Ticket1](handoff/ticket1_20261212_v3_1_hygiene/README.md)：LIKE 已记，几何复验通过，待并行集成。
- **样本形态与均线时序**：[S-0374 时序](shotcut/conversations/2026-12-10_s0374_phase_order.md)｜[8 空头均线时序](shotcut/conversations/2026-12-10_eight_sample_ma_sequence.md)｜[自然波段四卡](shotcut/conversations/2026-12-12_natural_wave_segmentation.md)（主干 PASS）。
- **Stage 1 待核图队列**：[s2 重扫](shotcut/conversations/2026-12-10_audit_fix_kma84_s2.md)（20 条 `d_final<=0.38`）｜[Round 8 交接](shotcut/conversations/2026-12-11_self_learner_round8.md)（PASS）。
- **`BACKLOG-20261202-01`**：固定入场验证 `MA20/MA35` 趋势结构离场（已并入 `WO-02B` `E3` 臂检验）；`EVO3` 谷底止损暂缓。
- **工作台与索引**：天勤 Pro 默认起点 `2025-07-01`；[审计修复](shotcut/conversations/2026-12-10_independent_audit_verification_and_fix_plan.md)｜[样本池](quant_lib/diagnostics/triage_samples_pool.json)｜[试验账本](runs/evolution_ledger.jsonl)（WO-03 时 254 条）。

## Kaggle 历史与续跑
- [Foundation r3闭环](handoff/kaggle_foundation_r3/README.md)：[独立复验CONDITIONAL PASS](runs/kaggle_foundation_r3_independent_review/REPORT.md)；保存OOF/20000/Holm主修复PASS，max-T实现PASS，经验FWER条件未满足但不阻塞Holm。49/49测试；唯一工程待办=候选训练前补测5457行门禁耗时。GPU继续暂停，未授权训练/上传。
- [Kaggle smoke 20261213](handoff/kaggle_smoke_20261213/README.md)：已获单次试点授权并完成；双T4、279NPZ指纹通过，5/33ch稳态0.102/0.584s每步，配额增91.394s。两臂原审计均FAIL（秩/种子），未改门禁；5457行90比较×20000门禁CPU耗时97.218s，r3工程待办补齐。正式M1–M4/89ch数据契约未验证，候选继续暂停，等Muse复验与ZPJ定预算；账本入口语义不兼容按工单例外披露，未伪造条目，未Git提交推送。
- [Batch 1](handoff/kaggle_batch1_20261213/README.md) 全量收官停靠（trial 358–371，[总报告](handoff/kaggle_batch1_20261213/BATCH1_CLOSE_REPORT.md)）：9 臂预训练全通（`6.1246h`）、18 微调全通、`Holm90` 裁定 **`证据不足停扩`**，待复验与 Batch 2 裁决。
- [Batch 1.5](handoff/kaggle_batch15_20261214/README.md) 零 GPU 停靠点 1 收官（分支 `codex/batch1-5-zero-gpu`，trial 372–386，GPU `0.0000h`，[总报告](handoff/kaggle_batch15_20261214/BATCH15_CLOSE_REPORT.md)｜[纪要](shotcut/conversations/2026-12-15_batch15_zero_gpu_stop1.md)）：D1/D2/D3/W1/W2 全通、11 工程硬门全过、云端重算 `PASS`；H1 未支持、H2 仅 `+1.02pp`、B′ 同队列净增 `≈0`、正对照 `S1=58.35% < 60%` 触发 **`BRANCH_0_TEST_REPAIR_NEEDED`**，停靠待 Muse 云端复验。
- [Batch 1.5r2](handoff/kaggle_batch15_r2_20261215/README.md) 零 GPU `Branch 0` 修复与净化已通过独立复验 **PASS**（分支 `codex/batch1-5-r2-branch0-repair`，`c174336b`/`d624b664`，trial 387–396，GPU `0.0000h`，[总报告](handoff/kaggle_batch15_r2_20261215/BATCH15_R2_CLOSE_REPORT.md)｜[裁决归档](shotcut/conversations/2026-12-15_stop1r_adjudication_archive.md)）：正式裁决 **`STOP_TEST_INVALID`**（废止 `A''` 余弦三元组考题，Stage 3 GPU 与开放聚类永久封存）；`W2-B v2` `122252/122252` `ohlc_w128_sha16` 100% 吻合且跨 2024 泄漏为 0，路线 2 数据卫生解冻并冻结原目录只读。
- [WO-INC-01](handoff/wo_inc01_20261215/README.md) 零 GPU 增量验收已通过独立终审 **PASS**（只读终点 `codex/wo-inc01-zero-gpu` @ `558d1b44` / `3e9ab764`，trial 397–403，GPU `0.0000h`，[总报告](handoff/wo_inc01_20261215/WO_INC01_CLOSE_REPORT.md)｜[终审归档](shotcut/conversations/2026-12-15_stop_inc01_final_adjudication_archive.md)）：独立复验豁免 `Control-N3` 折叠半正态笔误（FPR `3.5%/5.5%/5.5%` 全过、禁重跑），正式定性 **`STOP_CURRENT_ENCODER_PARAPHRASE_OR_NOISE`**（3 主队列门 1/2/3 为 `0/9`，1 换 1 置换净损/无增）。**永久退役封存当前 Batch 1 `M3` 编码器**（0 GPU 扩训、0 进路线 2/蒸馏）；路线 1/2 转纯 0 GPU 简约因果特征并治理 `A2` 高维稀释（`R 0.5395 -> T 0.5180`）；路线 3 法定保护不否决，0 GPU 挂起待相位不变+去捷径新架构重设计。
- [WO-R2-PARSIMONY-01](handoff/wo_r2_parsimony_20261215/README.md) 零 GPU 路线 2 稀释治理与路线 3 重设计收官（分支 `codex/wo-r2-parsimony-zero-gpu`，trial 404–408，GPU `0.0000h`，0 `torch`/0 `M3`，[总报告](handoff/wo_r2_parsimony_20261215/WO_R2_PARSIMONY_CLOSE_REPORT.md)｜[路线3草案](handoff/wo_r2_parsimony_20261215/ROUTE3_OPEN_DISCOVERY_REDESIGN_DRAFT.md)｜[纪要](shotcut/conversations/2026-12-16_wo_r2_parsimony_and_route3_redesign.md)）：`R_pure+TF` 去方向/去时段保 `0.5442`（层内 `+6.89pp`），`TrainOnly_Top5_Pure` 反转 624D 稀释至 `0.5719`（`+5.86pp`），但 `ATR60` 反例审计证实其塌陷至 `0.5284`（`Top-30% -0.025 ATR60`、`NoStall 0.5139 < R_pure 0.5301`），暴露 **`ATR14` 分母均值回归陷阱**；叠加 `Compact46` 置换中位 `+0.00365` 字面触门（FPR `5.0%/4.5%`），停靠 Stop-R2P1（`PIPELINE_INVALID` / `HOLD_PENDING_ATR60_TARGET_FIX`）待独立复验。
