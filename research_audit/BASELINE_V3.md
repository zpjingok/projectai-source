# 2026-12-25 ｜ AUDIT-00 v3 全链留痕清账基线（57 节点 + 未登记施工目录硬门禁）

基于 `WO-2-S05-S1-20261225` 收工前 Step-0 留痕清账指令执行：
1. 工单与裁决原文落盘：`handoff/decisions/2026-12-24_GEMINI_FINAL_VERDICT_V3_AND_POT_ISOLATION.md`、`handoff/workorders/WO-1-S0PRE-S0-20261224.md`、`handoff/workorders/WO-2-S05-S1-20261225.md`（均含 `source / received_utc / baseline_commit / supersedes / raw_prompt_sha256` 头部锚点）。
2. `research_audit/audit.py` 门禁升级：`WORK_DOC_RE` 扩充 `[A-Z0-9_]+_REPORT\.md` 与 `SHA256_MANIFEST\.json`，`document()` 放行 `data-collection-route/tianqin/*.{py,md,json}`，并启用 **`check_work_dirs()` 未登记施工目录硬门禁**（除 `PRE_20261220_WORK_WHITELIST` 仅限 `2026-12-20` `BASELINE_V2` 时点及以前的 9 个历史目录外，`work/` 下凡有封板交付件却无审计节点引用或 `DELIVERY.json` 未关联工单，`audit.py check` 均返回退出码 `2`）。
3. 零造假全量补登（`38 -> 57` 节点）：启用硬门禁后实测检出 `19` 个 `2026-12-20` 后未登记封板目录——含 `12-23..25` 主线四节点（`TQ-SESSION-CONV-20261224` → `D13-MT1-EXT-V3-02` → `WO1-S0PRE-S0` → `WO2-S05-S1`，覆盖 `work/evo_d13_mt1_ext_v3_r2`、`work/wo1_s0pre_s0`、`work/evo_d13_mt1_ext_v3_u25`、`work/wo2_s05_s1`）以及 `2026-12-20 16:50` 至 `2026-12-22 19:25` 期间遗漏未登的 `15` 个 `D1.3` 子卡/沙盒目录。严禁把 `12-21/22` 目录塞入 `12-20` 前白名单，全部按真实历史提交与 SHA-256 证据逐节点补登。
4. 独立复验指令升级：`NEW_MODEL_REVIEW.md` 升至 `v3`（补入 `handoff/workorders/`、`handoff/decisions/` 与 `S0–S4` 完整策略组装地图，自检命令指向 `BASELINE_V3.sha256`）。

## 不可篡改保护声明

- 既有 `38` 条 `research_audit/records/*.json`（v1 `7` 条 + v2 `24` 条 + `12-22..23` `Step 3A / FSM-EXT-V2 / MT1-EXT-V3-01` `7` 条）及 `BASELINE.md`、`BASELINE.sha256`、`BASELINE_V2.md`、`BASELINE_V2.sha256`、`ADDENDUM_RESEARCH_AUDIT_V1.md`、`AGENTS_09.pending.patch`、`template.json`、`README.md`、`knowledge/RESEARCH_AUDIT.md` **100% 字节零改动**。
- 受保护区零触碰：`e08_backtest/core_v1/FROZEN.sha256`（11/11）、`runs/evolution_ledger.jsonl`（347 行 / 247,712 字节 `705bd062...`）、`market-data/`、`strategy-research-v2/`（严守仅 `main` 可编辑规矩）及一切历史封板 `work/*` 目录均 0 修改。

## 本次新增 19 条审计节点总表（按拓扑序）

| 序号 | 节点 ID | 提交/基线短码 | 对应目录 | 工程裁决 | 科学/阶段边界 |
|---:|---|---|---|---|---|
| 1 | `D13-G0-BASE30-01` | `793570ca` | `work/evo_d13_g0_base30_v1` | `ENGINEERING_PASS_PENDING_L3` | `D10x30m` G0 盲底座（0 读 Y） |
| 2 | `D13-L2-POOL30-01` | `62f38b71` | `work/evo_d13_l2_pool30_v1` | `ENGINEERING_PASS_PENDING_L3` | `PASS_CAPACITY_GREEN`（0 读 Y） |
| 3 | `D13-L2-CAL30-01` | `b680affc` | `work/evo_d13_l2_cal30_v1` | `ENGINEERING_PASS_PENDING_L3` | `CALIBRATION_FAIL`（`UNDERPOWERED`, `DESIGN_ERROR`） |
| 4 | `D13-L2-CAL30-02` | `dc19c278` | `work/evo_d13_l2_cal30_v2` | `ENGINEERING_PASS_PENDING_L3` | `CALIBRATION_FAIL`（`UNDERPOWERED`, `DESIGN_ERROR`） |
| 5 | `D13-L2-CAL30-02-CLOSEOUT` | `cfaf055d` | `work/evo_d13_l2_cal30_closeout_v1` | `CLOSEOUT_EVIDENCE_COMPLETE` | `HOLD_UNCONDITIONAL`（`UNDERPOWERED`） |
| 6 | `D13-L2-CAL30-03-SCOPE` | `47ca7025` | `work/evo_d13_l2_cal30_scope_v3` | `ENGINEERING_PASS_PENDING_L3` | `CALIBRATION_PASS_G1_SCOPE_ONLY` |
| 7 | `D13-FSM-INVENTORY-01` | `ed665c2b` | `work/evo_d13_fsm_inventory_v1` | `INVENTORY_VERIFIED_PASS` | 176 资产只读守恒盘点 |
| 8 | `D13-FSM-CORE-S-BLIND-01` | `fe436f6d` | `work/evo_d13_fsm_core_s_blind_v1` | `CORE_S_BLIND_VERIFIED_PASS` | `PRE20` 核心 7 模块盲底座（`09ca3a54`） |
| 9 | `D13-FSM-EXT-BLIND-01` | `8832f56d` | `work/evo_d13_fsm_ext_blind_v1` | `LOCAL_VERIFIED_PASS` | `PRE20` 5 扩展盲接口（`829b2b7d`） |
| 10 | `D13-L-LIFECYCLE-PRE20-01` | `caa05e50` | `work/evo_d13_l_lifecycle_pre20_v1` | `LOCAL_VERIFIED_PASS` | `PRE20` 探索沙盒（`INCONCLUSIVE`） |
| 11 | `D13-L-COMBO-MOVIE-SCAN-1617-01` | `554f9d6d` | `work/evo_d13_l_combo_movie_scan_1617_v1` | `LOCAL_VERIFIED_PASS` | `2016-2017` 描述真值表（`INCONCLUSIVE`） |
| 12 | `D13-L-FLARE-FUNNEL-1617-01` | `faf5b52e` | `work/evo_d13_l_flare_funnel_1617_v1` | `LOCAL_VERIFIED_PASS` | `2016-2017` 两级漏斗（`INCONCLUSIVE`） |
| 13 | `D13-NATURAL-WAVE-ATLAS-1617-01` | `f7a87896` | `work/evo_d13_natural_wave_atlas_1617_v1` | `LOCAL_VERIFIED_PASS` | `2016-2017` 自然波图谱（`INCONCLUSIVE`） |
| 14 | `D13-L-GPU-FLARE-MOVIE-1617-01` | `b1463328` | `work/evo_d13_l_gpu_flare_movie_1617_v1` | `LOCAL_VERIFIED_PASS` | `2016-2017` 64 帧序列基准（`INCONCLUSIVE`） |
| 15 | `D13-LOCAL-LEG-DISCOVERY-1617-01` | `e51b862c` | `work/evo_d13_local_leg_discovery_1617_v1` | `LOCAL_VERIFIED_PASS` | `2016-2017` 局部腿消融（`INCONCLUSIVE`） |
| 16 | `TQ-SESSION-CONV-20261224` | `2286385e` | `data-collection-route/tianqin/` | `VERIFIED_PASS` | 4 原子周期直订 + 6 周期 `session_bars` + 日终追加 |
| 17 | `D13-MT1-EXT-V3-02` | `8480e49d` | `work/evo_d13_mt1_ext_v3_r2` | `LOCAL_VERIFIED_PASS` | V2.3 Stage A+B 解耦 12 周期 + 动态跨周期桥 |
| 18 | `WO1-S0PRE-S0` | `81e45cfa` | `work/wo1_s0pre_s0` | `LOCAL_VERIFIED_PASS` | V2.3 独审 + 25 品种 × 42 策略 `PRE20` 普查分锅（`M=0`） |
| 19 | `WO2-S05-S1` | `81e45cfa` (base) | `work/evo_d13_mt1_ext_v3_u25` + `work/wo2_s05_s1` | `LOCAL_VERIFIED_PASS` | `U25` `1603` 万行 + `S1` 反渗流封池（`N_eff=903`）与 `197` 维特征（`M=0`，待 Muse 独验） |
