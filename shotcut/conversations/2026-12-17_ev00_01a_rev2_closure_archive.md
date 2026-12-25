# EV00（`LC5-EVO-D1.2 / 01a -> 01a_rev2` · 纯合成接口与防泄漏门禁检查）独立终验与封板归档

- **日期**：`2026-12-17`
- **工单 / 设计版本**：`LC5-EVO-D1.2` 包 `01` 首步 `01a_rev2 / EV00`（纯合成 `S` 域接口、三视图七表契约、`51` 个来源/边界反例、`40` 条 `Control-N3_v3` 冒烟接线与 `N=2000` Wilson 人工判界验证）· 依据 [EVOLUTION_ADDENDUM_D1_2.md](../../handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md)（SHA-256 `0c0c795b5e48cf7b0d3c292121a1377b53c28cf8bb2e5ecd9c920c9414199815`）、[BLUEPRINT_RC2_1.md](../../handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md)（SHA-256 `8496663e3e46f5491ae38f09ca81cda5b52b89029e774b7fcc2329f25a24a5fd`）、[EV00_ANTIGRAVITY.md](../../handoff/lifecycle_to_batch5_20261216/EV00_ANTIGRAVITY.md)（SHA-256 `08a867b39c48e9cfbc980d66677bfd7ad432660b8b2f6182110321f9604d8e2e`）与 [EV00_GEMINI.md](../../handoff/lifecycle_to_batch5_20261216/EV00_GEMINI.md)（SHA-256 `860854c4030284f0a18a0d9b2f1b1491751658808d7173e77f348e97f1f4e939`）
- **最终签收结论**：**`ACCEPT_INTERFACE_ONLY` / `CALIBRATION_NOT_RUN` / `MARKET_NOT_TESTED`**
- **签收链路**：
  1. `01a` v1（`work/evo_ev00_sandbox_v1/` @ `786d7f87`）：因封包后根目录 `du -sh .` 越界自报 `BOUNDARY-01` 及 `gap_split`、`gated_cols`、内联桩等 6 项问题判 `INVALID`，原样只读封存留痕；
  2. `01a_rev2`（`work/evo_ev00_sandbox_v2/` @ `161900c5dbdd7d720db636d33b6de5c28fc71814`）：ZPJ 单步授权独占新建沙盒重写，6 项问题全部闭环；
  3. 云端 Gemini 独立验收（先验封存期望 SHA-256 `a78e572f...` → 稀疏提取 `work/evo_ev00_sandbox_v2/` → 双次全新空目录重放 + `REV2-CE-01..07` 实测 → 签发 **`ACCEPT_INTERFACE_ONLY`**）；
  4. ZPJ 转发确认签收，并明文扩围常设委托决定 **`D-86`**（授权云端 Gemini 后续代表 ZPJ 在 `< 2024` `S/D` 域纯 CPU 范围内决定并签发 `LC5-EVO-D1.2` 后续分步工单）。

---

## 1. 提交链、封存产物与哈希对账

| 资产 | 核定值 | 状态说明 |
|---|---|---|
| `01a` v1 封存提交（含仓库 `.npz/.parquet` 清零） | `codex/stop-r2p1-closure-archive` @ `786d7f87ab8780163dba57a4d6f5d8ff109453f7` | `work/` 下 Git 追踪 `.npz/.parquet` 清零；`work/evo_ev00_sandbox_v1/` 永久只读封存 |
| **`01a_rev2` 终验提交** | **`codex/stop-r2p1-closure-archive` @ `161900c5dbdd7d720db636d33b6de5c28fc71814`** | `git diff 786d7f87..161900c5` 为 `70 A / 0 M / 0 D`，100% 位于 `work/evo_ev00_sandbox_v2/` |
| **终验压缩包 `EV00_01A_REV2_REVIEW.zip`** | **`35` 文件，`90,917` B，SHA-256 `5f011649bb72d362c7d1ec9c13bc9312bd86e7b414039072ad71d00c4c688f5e`** | 包内 `ARTIFACT_MANIFEST.json` SHA-256 `4f5278276f3faf4d51b2a30a173228fd69d0311074f654fd7923333965a16afb`（`34/34` 文件命中，`0` 软链、`0` 宿主路径、`0` 数据张量） |
| 包外摘要 `EV00_01A_REV2_SUMMARY.md` | `3,180` B，SHA-256 `1b7be905e60b40377d32191a79d316438ace3b666ef757a3f05bc216f049116c` | 数字 100% 由脚本从 JSON 渲染 |
| 全局试验账本 `runs/evolution_ledger.jsonl` | `319` 行（前 `318` 行 `c979ba65...` + 第 `319` 行 `trial_id = 410` `E03`） | **新增 `0` 行**（纯合成 `G0` 接口单不占科学试次） |

---

## 2. 云端独立重放（`REPLAYED`）核定要点

1. **双次空目录确定性重放**：云端 `cloud_r1`（`0.409s`）、`cloud_r2`（`0.397s`）与包内 `evidence/` 下全部 `8` 份确定性文件（`checks.json` `6e7f4dd0...`、`results.json` `53ab4869...`、`schema_map.json` `9483c49b...`、`fixture_truth.json` `2ae425e3...`、`mutation_diff.json` `af17b7c3...`、`smoke_trace.jsonl` `1b1928a1...`、`min_tables.json` `382e86d4...`、`REPORT.md` `bc33cc03...`）逐字节 `100%` 一致。
2. **`6` 项前轮缺陷全部核销**：
   - `FIX-01/02`：`v1` 零触碰且写入 `_FORBID`；先落盘授权/协议（`16:42:30Z`）→ `1%` 独立计时（`16:54:16Z`）→ 全量运行与零越界封包（`INCIDENT.md` `0` 违例）。
   - `FIX-03`：`iface.gap_split` 保持有符号 `g = s*(P - o1)/A`，不利/平开/有利反转/有利不破锚及空头镜像下均满足 `D8 == max(0, g+h)`。
   - `FIX-04`：`iface.gated_cols` 严格区分 `±Inf -> NONFINITE_INPUT` 与 `None/NaN`（严格模式 `MISSING_WINDOW_INPUT`、掩码模式 `(None, ...)` + `missing_mask`），`audit_gated_no_fake_zero` 阻断 `max(0, nan) -> 0.0`。
   - `FIX-05`：`iface.ev10_b0_b1` 完整实算 `4x8` 归一化三元组无序 `B0` vs 有序 `B1`；`wiring.py` 在保持 `20261216|EV00_SMOKE_D12|<ENV>|<RR>` 随机流 `100%` 守恒下，于 `26/40` 条轨迹（覆盖全部 `8` 个环境）触发 `pen=0.0 -> 0.05` 跨列翻转。
   - `FIX-06`：AST 审计确认 `8` 个 `.py` 文件 `0` 第三方依赖、`truth.py <-> iface.py` 双向零交叉导入、`cases.py` 内 `0` 个 `raise` 语句且 `51/51` 用例调用 `iface.*`（共 `265/265` 子项、`16/16` 三视图、`10/10` 接线变异、`12/12` `N=2000` Wilson 判界全过）。
3. **云端预封存 `7` 项新编对抗反例（`REV2-CE-01..07`）全部通过**。

---

## 3. 预算结算与带入下游的工程备忘

- **包 `01`（`M`：`240.00 min / 16.000 核时`）之 `01a`（`S` 子限 `60.00 min / 2.000 核时`）结算**：
  - `v1` 沉没 `14.59 min / 0.2431 核时` + `v2` 实耗 `17.73 min / 保守 0.2955–0.5909 核时`（实测 Python CPU `1.49s`）+ 云端复验 `< 0.20 min / < 0.001 核时` = **`32.52 min / <= 0.835 核时`**（严格满足 `S` 档及 `>= 12 min / 0.4 核时` 独验留额）。
  - 包 `01` 剩余可用预算：**`207.48 min` 墙钟 / `>= 15.165` CPU 核时**（供 `01b` 与 `01c` 分步切分）。
- **带入 `EV30+` 的非阻断加固备忘（`ADV-EV30-01`）**：`RiskBook.close` 当前以总敞口 `self.U <= 1e-12` 释放 `held_symbols`；进入 `EV30+` 多品种并发组合层时，须升级为按单品种独立在仓敞口 `open_by_symbol[symbol] <= 1e-12` 释放品种持仓锁。
- **永久继承边界**：维持 `FILL_BRIDGE_G0` 未签收（禁开 `A31–A35 / V41`），一切含 `DCE.p` 的后续 `D` 域文档继续携带 `INC-E01-S2-01` 历史脚注。

---

## 4. `D-86` 代决扩围与下一单 `01b / EV01` 草案入口（当前停机，待云端 Gemini 会审代决签发）

- **`D-86` 扩围备案**：依 ZPJ `2026-12-17` 指令更新 [DECISIONS_ACTIVE.md](../../knowledge/DECISIONS_ACTIVE.md) 第 `31` 条 `D-86`，云端 Gemini 可在 `< 2024-01-01` `S/D` 域纯 CPU 范围内代表 ZPJ 审核并直接签发 `LC5-EVO-D1.2` 分步工单（转发即生效）。
- **`01b / EV01` 单品种 `60m` 盲检小样草案（`DRAFT / 01B_NOT_ISSUED`）**：
  - 施工令草案：[EV01_01B_ANTIGRAVITY.md](../../handoff/lifecycle_to_batch5_20261216/EV01_01B_ANTIGRAVITY.md)
  - 独立验收单草案：[EV01_01B_GEMINI.md](../../handoff/lifecycle_to_batch5_20261216/EV01_01B_GEMINI.md)
- 当前状态：仅完成 `EV00` 封板归档、`D-86` 扩围登记与 `01b` 纯文本草案起草，**`0` 次读取 `D` 域行情载荷**，立即停机待云端 Gemini 会审并代决签发 `01b`。
