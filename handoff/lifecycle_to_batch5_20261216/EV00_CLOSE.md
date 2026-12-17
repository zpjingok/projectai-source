# EV00（`LC5-EVO-D1.2 / 01a_rev2` · 纯合成接口修订检查）独立终验封板卡片（`CLOSED / ACCEPT_INTERFACE_ONLY`）

- **工单标识**：`LC5-EVO-D1.2 / 01a_rev2 / EV00`（`supersedes: work/evo_ev00_sandbox_v1`）
- **终验日期**：`2026-12-17`
- **工程终验裁决**：**`ACCEPT_INTERFACE_ONLY`**（云端 Gemini `REPLAYED` 双次空目录离线重放 + `51` ID / `265` 子项 + 三视图 `7` 表 `16` 项 + `40` 接线 ID + `10` 项接线变异 + `12` 项 `N=2000` Wilson 边界 + AST 静态审计 + `7` 项云端预封存新编对抗反例 `REV2-CE-01..07` 全过）
- **科学结论**：`CALIBRATION_NOT_RUN / MARKET_NOT_TESTED`
- **提交链与只读封存包**：
  - `01a` v1（越界自报与缺陷留痕封存）：`codex/stop-r2p1-closure-archive` @ `786d7f87ab8780163dba57a4d6f5d8ff109453f7` · `work/evo_ev00_sandbox_v1/EV00_01A_REVIEW.zip`（`87,993 B` / SHA-256 `f704cc70423ad15872bf5e0118de692be93ba00dbdcaf44fd304031d3c9c444f`）→ `INVALID`
  - `01a_rev2` 终验封板：`codex/stop-r2p1-closure-archive` @ `161900c5dbdd7d720db636d33b6de5c28fc71814` · `work/evo_ev00_sandbox_v2/EV00_01A_REV2_REVIEW.zip`（`35` 文件 / `90,917 B` / SHA-256 `5f011649bb72d362c7d1ec9c13bc9312bd86e7b414039072ad71d00c4c688f5e`；包内 `ARTIFACT_MANIFEST.json` SHA-256 `4f5278276f3faf4d51b2a30a173228fd69d0311074f654fd7923333965a16afb`；包外摘要 `EV00_01A_REV2_SUMMARY.md` SHA-256 `1b7be905e60b40377d32191a79d316438ace3b666ef757a3f05bc216f049116c`）
- **台账、预算与继承项**：
  - 全局试验账本 `runs/evolution_ledger.jsonl`：保持 `319` 行（`trial_id = 410`）只读不变，新增 `0` 行（纯合成 `G0` 工程单不写科学试次）。
  - 包 `01`（`M`：`240.00 min / 16.000 核时`）下 `01a` `S` 子限总结算：`v1`（`14.59 min / 0.2431 核时`）+ `v2`（`17.73 min / 保守 0.2955–0.5909 核时`）+ 云端复验（`< 0.20 min / < 0.001 核时`）合计 `32.52 min / <= 0.835 核时`；包 `01` 剩余可用预算 **`207.48 min / >= 15.165 核时`**。
  - 转入 `EV30+` 固化的非阻断工程备忘：**`ADV-EV30-01`**（多品种并发持仓时 `RiskBook.close` 须按单品种独立敞口 `open_by_symbol[symbol] <= 1e-12` 释放 `held_symbols[symbol]`，而非总敞口 `self.U <= 1e-12`）。
  - 完整归档纪要：[2026-12-17_ev00_01a_rev2_closure_archive.md](../../shotcut/conversations/2026-12-17_ev00_01a_rev2_closure_archive.md)

## 下游路由与代决状态
- **ZPJ 常设代决扩围（`D-86` `2026-12-17` 修订）**：ZPJ 明确授权后续由云端 Gemini 在 `< 2024-01-01`（`< 1704067200`）`S / D` 域纯 CPU 范围内代表 ZPJ 审核并直接签发 `LC5-EVO-D1.2` 分步开工令（ZPJ 转发即生效；`>= 2024 / T5 / GPU / 实盘 / 新版公共核心正式立项 / 合入主干 / 删档` 仍留 ZPJ 本人确认）。
- **下一单草案（待云端 Gemini 会审并代决签发）**：`01b / EV01` 单品种（`CZCE.OI`）`60m` `< 2024` 前缀可用性盲检小样 —— [EV01_01B_ANTIGRAVITY.md](EV01_01B_ANTIGRAVITY.md) 与 [EV01_01B_GEMINI.md](EV01_01B_GEMINI.md)（当前 `DRAFT / NOT_ISSUED`）。
