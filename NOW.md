# NOW

> **主线（完整策略组装 S0–S4）**：[12-24 Gemini 终局裁决 v3 + 分锅隔离令](handoff/decisions/2026-12-24_GEMINI_FINAL_VERDICT_V3_AND_POT_ISOLATION.md) 生效｜`TQ-SESSION-CONV`(`2286385e`) → `V2.3`(`8480e49d`) → [WO-1](handoff/workorders/WO-1-S0PRE-S0-20261224.md)(`81e45cfa` S0-Pre+S0 普查) → **[WO-2](handoff/workorders/WO-2-S05-S1-20261225.md)（`S0.5 U25` + `S1` 封池/特征 `LOCAL_VERIFIED_PASS`，`M=0`，待 Muse 独验与 `WO-3` 签发）**
> 审计索引 `research_audit` `58` 节点（[BASELINE_V3](research_audit/BASELINE_V3.md) + `TQ-IS-COMPLETE-20261225`）｜账本 `347` 行 `705bd062` 未动｜≤60行/6144B [旧档](shotcut/archive/NOW_archive_20261202.md)·[12-20](shotcut/conversations/2026-12-20_now_md_hygiene_archive.md)·[12-22](shotcut/conversations/2026-12-22_lc5_d13_step3a_archive.md)·[12-23 V3](shotcut/conversations/2026-12-23_d13_mt1_ext_v3_closure_archive.md)·[12-25 WO2/v3](shotcut/conversations/2026-12-25_wo2_s05_s1_and_audit_v3_closeout.md)

## 0. 现役阶段与最新交付（S0 → S0.5 U25 → S1，科学预算 `M=0`、`GPU=0h`）
- **WO2-S05-S1（S0.5 U25 + S1 分锅封池与因果特征矩阵）**（[WO-2](handoff/workorders/WO-2-S05-S1-20261225.md)，[U25 DELIVERY](work/evo_d13_mt1_ext_v3_u25/DELIVERY.json) + [S1 DELIVERY](work/wo2_s05_s1/DELIVERY.json)，[S1 报告](work/wo2_s05_s1/S1_BUILD_REPORT.md)，`LOCAL_VERIFIED_PASS`，待云端 Muse 复验）：
  - **S0.5 `U25` 地基**：冻结 V2.3 算子核零改动扩至 `25` 国内准入品种 × `8` 周期（`5m..1d`），`16,031,326` 双侧行（`max_close_ts=1577804400 < 1577836800`，`T5=0`），`7` 份 `htf_anchor_cache.npz` `173.93MB <= 260MB`；对 `r2` 交集 `3,811,598` 行 `diff=0.0`；`CZCE.OI605/609/701` `__2016` 恢复主力窗口 `2,812` 根 `30m` K 线。
  - **S1 样本池与 `197` 维特征/副车**：`W_max=10d` 反渗流切簇 `Pot-1_Core5` `133,052` 原始笔 / `58,846` 非重叠首发笔（`44.23%`），`N_eff=903`，`is_near_miss==0` `100%`；`D3` 近失池 `5,924` 笔物理隔离（测试折 `0` 混入）；高纯度对标池 `601` 笔；`5m` `WTA-Onset` `7,799` 原始 / `4,504` 首发笔（`25/25` 品种，`N_eff=791`，净 `-0.0278R`）；`Pot-2`（`CT-Exhaust-60m` `5,541` 笔）挂起。`197` 维纯无量纲特征 + `seq64` `[139577,64,6]` + `S3` `48` 棒路径副车通过未来篡改 `0.0`、镜像翻转 `0.0`、白名单与分母隔离四门禁。**硬停机待 `WO-3` 锁定席位权重与 `5m` 分桶口径**。
- **WO1-S0PRE-S0**（[WO-1](handoff/workorders/WO-1-S0PRE-S0-20261224.md)，`81e45cfa`，[报告](work/wo1_s0pre_s0/S0_AUDIT_REPORT.md)）：`Gate S0-Pre` V2.3 四项独立验真全过；`25` 品种（`17` 个 `3.5万` 子池）× `42` 冻结策略 `PRE20` 重放 `149,544` 笔与分锅画像完成。
- **D13-MT1-EXT-V3-02（V2.3）& 天勤采集收敛**：[V2.3 DELIVERY](work/evo_d13_mt1_ext_v3_r2/DELIVERY.json)（`8480e49d`，Stage A+B 解耦 `12` 周期 `4,626,696` 行 `192` 列 + 动态跨周期桥）；`TQ-SESSION-CONV-20261224`（`2286385e`，[报告](data-collection-route/tianqin/REPORT_LIVE_COLLECTOR_ARCHIVE_APPEND_20261225.md)，直订收敛 `4` 原子周期 + `43` 品种 `6` 周期 `session_bars` + 每日 `15:30` `archive_append`）；`TQ-IS-COMPLETE-20261225`（`69d99748`，[工单](handoff/workorders/WO-LIGHT-IS-COMPLETE-20261225.md)·[报告](data-collection-route/tianqin/REPORT_IS_COMPLETE_NIGHT_TAIL_FIX_20261225.md)，收紧跨夜尾棒 `is_complete` 仅日终置 `True`、`136/136` 单测全绿并热更新 `PID 56336`，待今晚夜盘+周一 `15:15` 实盘终验）。
- **前置已封板链路**（详载 [12-25 归档](shotcut/conversations/2026-12-25_wo2_s05_s1_and_audit_v3_closeout.md)）：`D13-MT1-EXT-V3-01`(`722c8567` L3 PASS)·`D13-FSM-EXT-V2-01`(`f5cc8747` L3 PASS)·`Step 3A`(`bd0db1f7` `G1_ENTRY_RANKING_NOT_ESTABLISHED`，`trial_id 437/438`)·`D13-L 1617 沙盒`(`caa05e50..e51b862c`)·`W23-P1`(`82754fb3` `CALIBRATION_FAIL`)·`CP-5`(`EV37`+`P55`)。

## 1. 数据隔离、分支与收工铁律（开发 `<=2024-12-31`，`PRE20 < 1577836800`）
- 数据锁：`S0–S3` 严锁 `PRE20`（`<2020-01-01`）；`2020–2023` 留 `S4` 组合验收；`2024`(`A24`)、`T5` 保留品种（含沪金沪银）、`OOT_2025`、`Vault_2026` 零消耗；`strategy-research-v2/` **仅限 `main` 分支编辑提交，开发分支严禁触碰**。
- 两段式治理：工单先落盘 `handoff/workorders/`、裁决先落盘 `handoff/decisions/` 再施工；施工期禁改已封板目录，收工同步登记 `NOW.md` / `research_audit/` / `DELIVERY.json` 并过 `audit.py check` 硬门禁（见 [BASELINE_V3](research_audit/BASELINE_V3.md)）。

## 2. 现役监控与公共底座
- 唯一国内行情源 `market-data/tq-pro-archive/`（`live_collector` 4 原子周期 + 6 合成 `session_bars` + `15:30` `archive_append`）；监控 `live_monitor/config.json` 现役运行；公共核心 `e08_backtest/core_v1/FROZEN.sha256` 11/11 未动；SOP v3.3 见 [SOP](docs/AGENT_SAMPLE_EVOLUTION_SOP.md)。

## 3. 待办与核心索引
- **当前待决**：① 云端 Muse 独立复验 `WO-2` + `AUDIT-00 v3` 清账包；② Muse 依据 `S1` 诊断表锁定席位平衡权重、`5m` 是否独立分桶及 `S2 ∥ S3` 正式协议后签发 `WO-3`（总探索预算 `M <= 6`）；③ `Pot-2`（`CT-Exhaust-60m`）待 `Pot-1` 跑通后独立立项。
- 历史索引：[Ticket1](handoff/ticket1_20261212_v3_1_hygiene/README.md)｜`BACKLOG-20261202-01`｜[主账本](runs/evolution_ledger.jsonl)(`347` 行 `705bd062`)｜[Stop-INC01](shotcut/conversations/2026-12-15_stop_inc01_final_adjudication_archive.md)｜[Stop-R2P1](shotcut/conversations/2026-12-16_stop_r2p1_final_adjudication_archive.md)。
