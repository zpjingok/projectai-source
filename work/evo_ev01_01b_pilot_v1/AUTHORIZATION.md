# 单步书面授权登记 · `LC5-EVO-D1.2 / 01b / EV01 小样`（`CZCE.OI 60m < 1704067200` 前缀可用性盲检 · `G0`）

- **预登记时间（早于任何行情读取与 1% 计时）**：`2026-12-17T17:37:19Z`
- **基线分支与干净提交**：`origin/codex/stop-r2p1-closure-archive @ ac93aefb6fe14dd1941b3144b2221b010fc1f209`
- **关联上游已签收前件**：
  - `E00`：`ACCEPT_E00_ENGINEERING`（`fa375034`）
  - `E01`：`ACCEPT_E01_DATA_BRIDGE`（`127101bd`，`ARTIFACT_MANIFEST_STEP3.json` SHA-256 `a26b5477827a3cfab17f84b99f556951142edbc9743cadc950e0fb73e45c706b`）
  - `01a_rev2 / EV00`：`ACCEPT_INTERFACE_ONLY`（`161900c5dbdd7d720db636d33b6de5c28fc71814`，`EV00_01A_REV2_REVIEW.zip` SHA-256 `5f011649bb72d362c7d1ec9c13bc9312bd86e7b414039072ad71d00c4c688f5e`）
- **开工前白名单冲突拦截与 ZPJ 书面更正记录**：
  1. 原来单第 2 条第 1 款误写“取 `E01` 冻结 `D10` 列表中的首个基准品种 `RB`”，与第 2 条第 2 款“严禁触碰剔除/非 `D10` 品种”冲突（`BLUEPRINT_RC2_1.md` §1.3 L95 与 `e01_contracts.py` L22–34 冻结 `DOMESTIC_ALLOWED_10[0] = "CZCE.OI"`，`RB` 不在 `D10`）。
  2. 本机按 `EVOLUTION_ADDENDUM_D1_2.md` §3 L139 与 `BLUEPRINT_RC2_1.md` §12.3 L763 在创建目录与读取行情前立即执行零接触 `PRE_RUN_HOLD`（`0` 创建沙盒、`0` 读取行情、`0.00 min` 消耗预算）。
  3. ZPJ 本人于 `2026-12-17T09:31:34-08:00`（`2026-12-17T17:31:34Z`）直接回复拍板选项 `1`：确认将 `01b` 单品种由笔误 `RB` 更正为 `E01` 冻结 `D10` 首个基准品种 **`CZCE.OI`**，基线锚定 `ac93aefb6fe14dd1941b3144b2221b010fc1f209`，其余全部边界与 `60.00 min / 2.0000 核时` 子预算不变，立即执行。
- **授权边界**：
  - 唯一新建与写入目录：`work/evo_ev01_01b_pilot_v1/`；
  - 唯一允许品种与截点：`CZCE.OI`（`60m` 主检 + 同约 `240m` 已收父棒发布核对），上海墙钟右开 `< 1704067200`（`< 2024-01-01 00:00:00`，UTC `< 1704038400`）；
  - 严格零结局 / 零标签红线：`0` 未来价格路径读取、`0` 真实 `D8` 急逆率、`0` 四态比例、`0` `r_H32`、`0` 旧模型分数、`0` 持仓盈亏、`0` 交易可拆手数；
  - 全局账本：`runs/evolution_ledger.jsonl` 保持 `319` 行只读不动；
  - 预算上限：`01b` 总计 `<= 60.00 min / <= 2.0000 核时`（施工含双次校验与封包 `<= 48.00 min / <= 1.6000 核时`，云端独立复验留额 `>= 12.00 min / >= 0.4000 核时`）；
  - 最高允许自报结论：`BLIND_PILOT_PASS_PENDING_REVIEW / CALIBRATION_NOT_RUN / LABELS_UNTOUCHED / NEXT_NONE`。封包推送即停机。
