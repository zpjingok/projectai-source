# 2026-12-25 ｜ WO-2（S0.5 U25 + S1 分锅特征矩阵）收工与 AUDIT-00 v3 留痕清账归档

## 1. 由 `NOW.md` 归档的历史段落（2026-12-20 至 2026-12-23 D1.3 / W23 阶段明细）

- **D13-MT1-EXT-V3-01（V2.2）**（`work/evo_d13_mt1_ext_v3/DELIVERY.json`，`722c8567`，协议 `71a55bc5`，Cloud L3 `VERIFIED_PASS` / `FINAL_SEAL_FROZEN`）：全周期 `PRE20` 盲态齐次 + 跨周期因果桥地基（`10` 周期 `3,525,012` 双侧行，`max_close_ts=1577822400`，`161` 入模 + `44` 仅审计 + 55 对紧凑 8 态传导机，`404.73MB`；`new_real_y=0`/账本未动；纪要 `shotcut/conversations/2026-12-23_d13_mt1_ext_v3_closure_archive.md`）。后被 V2.3（`D13-MT1-EXT-V3-02`，`8480e49d`）Stage A+B 解耦 12 周期 + 零固定对动态跨周期桥升级替代。
- **D13-FSM-EXT-V2-01（V1.1）**（`work/evo_d13_fsm_ext_v2/DELIVERY.json`，`f5cc8747`，协议 `3908e0d6`，Cloud L3 `VERIFIED_PASS` / `FINAL_SEAL_FROZEN`）：`PRE20` `30m` 盲态地基（`182,048` 双侧行，`146` 列 + 55 对时钟 + 7-Slot 引擎）；上游含 `D13-FSM-INVENTORY-01`（`ed665c2b`）、`D13-FSM-CORE-S-BLIND-01`（`fe436f6d`，协议 `09ca3a54`）、`D13-FSM-EXT-BLIND-01`（`8832f56d`，协议 `829b2b7d`）。
- **D13-L2-STEP3A-ENTRY30-01（Step 3A）**（`work/evo_d13_l2_step3a_entry30_v1/DELIVERY.json`，`bd0db1f7`，ZIP `679c0ec7`，双审 `VERIFIED_PASS`）：科学终态 `G1_ENTRY_RANKING_NOT_ESTABLISHED`（`2020–2023` 外折 `3,776` 事件/`2,086` 波，基率 `48.12%`；`S1/S2 vs Unordered` `+0.000227`/`-0.002007`，`vs M0` `+0.018929`/`+0.016696`；`1` 票 `TKT01` 归档 `trial_id 437/438`，账本 `347` 行 `705bd062`）。上游链路：`33cc5e06`（D1.3 设计过）·`D13-G0-BASE30-01`（`793570ca`）·`D13-L2-POOL30-01`（`62f38b71`）·`D13-L2-CAL30-01/02`（`b680affc`/`dc19c278` `CALIBRATION_FAIL`）·`D13-L2-CAL30-02-CLOSEOUT`（`cfaf055d`）·`D13-L2-CAL30-03-SCOPE`（`47ca7025` `CALIBRATION_PASS`/限 G1）。
- **D13-L 2016–2017 探索沙盒链路（`GOV-D13-EXPLORATION-SANDBOX-01`）**：`D13-L-LIFECYCLE-PRE20-01`（`caa05e50`）→ `D13-L-COMBO-MOVIE-SCAN-1617-01`（`554f9d6d`）→ `D13-L-FLARE-FUNNEL-1617-01`（`faf5b52e`）→ `D13-NATURAL-WAVE-ATLAS-1617-01`（`f7a87896`）→ `D13-L-GPU-FLARE-MOVIE-1617-01`（`b1463328`）→ `D13-LOCAL-LEG-DISCOVERY-1617-01`（`e51b862c`），严格锁定 `< 1514764800` UTC（`2016–2017`），0 消耗外折与闭卷预算。
- **W23-P1**（`work/evo_w23_p1_calibration_v1/DELIVERY.json`，`82754fb3`）：工程 `ACCEPTED`，双池校准 `CALIBRATION_FAIL`（`W23_ARC_G1` 8P/0H/3F；`W23_SPRINT_G1` 8P/1H/2F），`W23-P2` 硬封锁。前置 LC5/D1.2.1（`E00..E03/EV00`、`CAL-REV1.v3` `af9fe598`、`V43-REV1` `fc367d82`、`W20-REV1` `eff341a2`、`W23-G0` `ae22e69d`、`W23-P0` `034b6f19`）与 `CP-5`（`EV37`+`P55`）详见 `shotcut/conversations/2026-12-20_now_md_hygiene_archive.md`。

---

## 2. 2026-12-24 至 2026-12-25 完整策略组装主线（S0 → S0.5 U25 → S1）留痕摘要

1. **终局裁决书落盘**：`handoff/decisions/2026-12-24_GEMINI_FINAL_VERDICT_V3_AND_POT_ISOLATION.md`（Gemini v3 终裁 + 分锅隔离增补令：停止单零件 G1 排序消耗，转向 S0–S4 完整策略组装；顺势推进 `Pot-1` 与逆势衰竭 `Pot-2` 物理隔离；S2/S3 预算 `M <= 6`，S0–S1 阶段 `M = 0`）。
2. **TQ-SESSION-CONV-20261224**（`2286385e2389a017454c04559ec157eb1544d679`）：`live_collector` 直订收敛至 `1m/3m/5m/1d` 4 档原子周期（`95 -> 76` 序列），补齐 `43` 品种 6 档 `session_bars`（含 `15m`）与 `archive_append.py` 每日 `15:30` 原子续写，夯实 `CZCE.OI605/609/701` `__2016` 跨代路由归档源。
3. **D13-MT1-EXT-V3-02（V2.3）**（`8480e49d7ef4bf6ab7722ee765a42937e322eba7`，`work/evo_d13_mt1_ext_v3_r2/`）：Stage A+B 解耦 `12` 周期 `PRE20` 双侧地基（`4,626,696` 行，`192` 列 = `149` 入模无量纲列 + `43` `V8_AUDIT_ONLY` 列）与零固定对 `eval_dynamic_htf_bridge`（`99` 私有分区，`htf_anchor_cache` `< 120MB`）。
4. **WO1-S0PRE-S0**（`81e45cfa8e2bbb3db29153074eabeb70e43ffa4e`，工单 `handoff/workorders/WO-1-S0PRE-S0-20261224.md`，目录 `work/wo1_s0pre_s0/`，`M=0`）：
   - `Gate S0-Pre` 独立只读验真 V2.3 四门全过（未来篡改 `0.0`，双侧镜像 `0.0`，跨休市因果桥 `0` 违例，对 `Core v1` 仅 `CZCE.OI701` 源路由已知项）。
   - `S0` `25` 准入品种（`17` 个 `3.5 万` 可交易子池）× `42` 冻结策略（`1` 影子 5 标签 + `41` 预备役）`PRE20` 真实主力合约逐棒重放 `149,544` 笔；确认顺势五席 `Pot-1_Core5` 与逆势单席 `Pot-2`（`CT-Exhaust-60m` `5,541` 笔独立挂起）。
5. **WO2-S05-S1**（工单 `handoff/workorders/WO-2-S05-S1-20261225.md`，目录 `work/evo_d13_mt1_ext_v3_u25/` + `work/wo2_s05_s1/`，`M=0, GPU=0h`）：
   - **Task A（`S0.5` `U25` 扩建）**：复用冻结 V2.3 算子核零改动扩建至 `25` 国内准入品种 × `8` 周期（`5m/10m/15m/30m/60m/120m/240m/1d`），共 `16,031,326` 双侧行（`max_close_ts = 1577804400 < 1577836800`，`T5 = 0` 行），`7` 份 `htf_anchor_cache.npz` 共 `173.9326 MB <= 260 MB`；与 `r2` `10` 非跨代品种交集 `3,811,598` 行 `max_abs_diff = 0.0`；`CZCE.OI605/609/701` `__2016` 恢复全周期 `4,557` 根 / 主力窗口 `2,812` 根 `30m` K 线。
   - **Task B（`S1-Pool` 封池）**：`W_max = 10` 交易日硬上限切簇阻断跨品种渗流，`Pot-1_Core5` `133,052` 原始笔（同席同品种同周期非重叠首发主表 `58,846` 笔，保留率 `44.23%`），`N_eff = 903`（`>= max_single_seat 900/902`），`is_near_miss == 0` 占比 `100.0%`；`D3` 近失辅助池 `5,924` 笔物理隔离且测试折 `0` 混入；高纯度对标池 `601` 笔；`5m` `WTA-Onset` `7,799` 原始 / `4,504` 非重叠笔（`25/25` 品种、`N_eff = 791`、净均值 `-0.0278R`）。
   - **Task C（`S1-Features` 特征与副车）**：构建 `197` 维纯无量纲因果镜像特征矩阵（`F1=163` + `F2=12` + `F3=16` + `F4=6`，`U25` 命中率 `100.0%`）、`s1_seq64_trajectories.npz`（`[139577, 64, 6]` `float32`，`0` NaN/Inf）与 `s1_s3_exit_paths.parquet`（`133,052 × 15`，`max_forward_close_ts < 1577836800`）。四道零信任门禁全过（`272` 笔未来篡改 `0.0`；`100` 序列镜像翻转 `0.0`；白名单 `0` 违例/`138` 核心无条件列 `100.0%` 完整；反渗流与分母隔离 `100%`）。

---

## 3. AUDIT-00 v3 硬门禁启用与全量历史补登说明（`38 -> 57` 节点）

- 升级 `research_audit/audit.py`：
  1. `WORK_DOC_RE` 扩充支持 `[A-Z0-9_]+_REPORT\.md` 与 `SHA256_MANIFEST\.json`；`document()` 新增放行 `data-collection-route/tianqin/*.{py,md,json}` 公开采集收敛证据。
  2. 新增 `check_work_dirs()` 未登记施工目录硬门禁：除 `2026-12-20` `BASELINE_V2` 时点及以前的冻结白名单（`PRE_20261220_WORK_WHITELIST` 仅含 `9` 个真实 `<= 2026-12-20 08:25` 目录）外，任何含封板交付件的 `work/<dir>` 若无审计节点引用或 `DELIVERY.json` 未关联工单（且若含 `workorder_path` 须物理存在），`audit.py check` 直接退出码 `2`。
- 实测硬门禁拦截发现：除 `12-23..25` 主线 `4` 节点外，`2026-12-20 16:50` 至 `2026-12-22 19:25` 期间已入 `main` 的 `15` 个 `D1.3` 子卡/沙盒封板目录此前未建独立审计节点。为严守“白名单仅限 `2026-12-20` 前”铁律、杜绝将 `12-21/22` 目录塞入白名单造假，本次按真实历史提交与 SHA-256 证据一并补登该 `15` 个 `D1.3` 节点 + 主线 `4` 节点（`TQ-SESSION-CONV-20261224` → `D13-MT1-EXT-V3-02` → `WO1-S0PRE-S0` → `WO2-S05-S1`），总节点由 `38` 升至 `57`，原 `38` 条记录与 `BASELINE.md/.sha256`、`BASELINE_V2.md/.sha256` 字节零改动，另签 `BASELINE_V3.md` 与 `BASELINE_V3.sha256`。
