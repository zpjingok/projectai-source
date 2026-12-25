# 单步书面授权登记 · `LC5-EVO-D1.2 / 01c / EV01 扩量`（`D10` 全 10 品种 `60m < 1704067200` 盲容量上界、参数化 `MDE` 与成本包络 · `G0`）

- **预登记时间（早于任何行情 Parquet 读取与 1% 计时）**：`2026-12-17T18:17:53Z`
- **基线合同锚点与父提交**：`origin/codex/stop-r2p1-closure-archive @ ac93aefb6fe14dd1941b3144b2221b010fc1f209`（`01b` 单品种已封包于 `5fd654fc80e99e40b8a78670613e6efed08e4142`，并经本地全新空白上下文 `redteam-01b` 初审裁决 `PASS_LOCAL_REDTEAM`）
- **关联上游已签收前件与依据**：
  - `D-88` 关口流转合同：`work/LC5_EVO_CHECKPOINT_GATE.md` §I `CP-1`、§II.2 & §III 内置 `01c` 冻结施工单
  - `E00`：`ACCEPT_E00_ENGINEERING`（`fa375034`）
  - `E01`：`ACCEPT_E01_DATA_BRIDGE`（`127101bd`，`ARTIFACT_MANIFEST_STEP3.json` SHA-256 `a26b5477827a3cfab17f84b99f556951142edbc9743cadc950e0fb73e45c706b`）
  - `01a_rev2 / EV00`：`ACCEPT_INTERFACE_ONLY`（`161900c5dbdd7d720db636d33b6de5c28fc71814`）
  - `01b / EV01 小样`（`CZCE.OI`）：`PASS_LOCAL_REDTEAM` / `ACCEPT_EV01_01B_PILOT`（`EV01_01B_REVIEW.zip` SHA-256 `04b1222a85c1cce7f0e53e6e1734baf07ff2a5dfbe9e3331b3f34d4b76c52f8c`，纳入非阻断下游备忘 `ADV-01B-RT-01` 与 `ADV-01B-RT-02`）
- **授权边界**：
  - 唯一新建与写入目录：`work/evo_ev01_01c_d10_v1/`（仓内其余全部目录与文件保持 `100%` 只读不动）；
  - 唯一允许品种与截点：`RC2.1 §1.3` 获批 `D10` 十品种（`CZCE.OI, CZCE.SA, DCE.jm, DCE.lh, DCE.p, INE.sc, SHFE.ni, SHFE.ru, SHFE.sn, SHFE.sp`），`60m` 主检 + 同品种同约已收 `240m` 父棒发布 `asof` 核对，上海墙钟右开 `< 1704067200`（`< 2024-01-01 00:00:00`，UTC `< 1704038400`）；
  - 零目录枚举与零越界：严禁对 `market-data/` 或仓库根执行 `ls / du / find / glob`；仅按 `work/e01_data_bridge_v1/data_access_log_step3.jsonl` 预锁定的 `331` 个真实主力合约 Parquet、`20` 个指数 `60m/240m` Parquet（仅用于 `LEGACY` 预热对拍）与 `10` 份 `cont_quotes` 日历清单（读取器强制过滤 `2016-01-01 <= date <= 2023-12-31`）做 PyArrow 谓词下推只读；涉及 `DCE.p` 显式保留 `INC-E01-S2-01` 历史隔离脚注；
  - 严格零结局 / 零标签红线：`0` 未来价格路径（`> t`）、`0` `H32` 真实急逆率、`0` 四态比例、`0` 正负样本率、`0` 持仓盈亏、`0` 交易可拆手数、`0` 外折真实标签；`MDE` 严格使用纯 `S` 域参数化情景网格（`real_y_used = False`）；
  - 全局账本：`runs/evolution_ledger.jsonl` 保持 `319` 行原字节只读不动；
  - 预算上限：`01c` Builder 子预算 `<= 30.00 min` 墙钟 / `<= 1.5000` 核时（确保 `01b + 01c` 含各自 RedTeam 合计 `<= 180.00 min / <= 12.0000 核时`，为云端 Gemini `CP-1` 终审保留 `>= 27.48 min / >= 3.1650 核时`）；
  - 最高允许自报结论：`BLIND_D10_EXPANSION_PASS_PENDING_REVIEW / CALIBRATION_NOT_RUN / LABELS_UNTOUCHED / NEXT_NONE`。封包后交 `redteam-01c` 空白上下文初审，禁止执行 `git commit / push`。
