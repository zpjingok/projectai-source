# 2026-12-20 ｜ AUDIT-00 v2 全链补登基线（31 节点）

基于已授权选项 1 执行：扩展 `research_audit/audit.py` 公开脱敏白名单与公共核心源码覆盖范围，按拓扑序补登 2026-12-17 至 2026-12-20 全部 `24` 个主线施工目录（`EV01.01b` 至 `W23-P1`），升级 `NEW_MODEL_REVIEW.md` 为全链动态指令 v2，并另行封存 `BASELINE_V2.sha256`。

## 不可篡改保护声明

- 原 v1 `7` 条记录（`E00`、`E01`、`E01.s2.v1`、`E02`、`E03`、`EV00.v1`、`EV00.rev2`）及 `BASELINE.md`、`BASELINE.sha256`、`ADDENDUM_RESEARCH_AUDIT_V1.md`、`AGENTS_09.pending.patch`、`template.json` **字节零改动**。
- 受保护区零触碰：`e08_backtest/core_v1/FROZEN.sha256`（11/11）、`runs/evolution_ledger.jsonl`（345 行 `00ce1ee7...`）、`market-data/`、`strategy-research-v2/`、`work/` 历史目录均 0 修改。
- 全部 `24` 条新增记录的 `evidence` 均经脚本校验 100% 属于 `git ls-files` 已追踪公开白名单文件，确保云端干净克隆后 `audit.py check` 退出码 `0`。

## 新增 24 条主线索引总表

| 序号 | 查询键 | 对应施工目录 | 工程/归档裁决 | 科学/负结果边界 |
|---:|---|---|---|---|
| 1 | `EV01.01b` | `work/evo_ev01_01b_pilot_v1` | `ACCEPTED_G0_BLIND_PILOT_CZCE_OI` | 纯 G0 盲试点，0 读 Y |
| 2 | `EV01.01c` | `work/evo_ev01_01c_d10_v1` | `ACCEPTED_G0_D10_BLIND_CAPACITY_MDE` | 纯 G0 D10 容量，0 读 Y |
| 3 | `EV02.02a.draft` | `work/evo_ev02_02a_core_v2_v1` | `SUPERSEDED` | 预签草案禁复用（`DESIGN_ERROR`） |
| 4 | `EV02` | `work/evo_ev02_core_v2_isolation_v1` | `ACCEPTED_G0_CORE_V2_ISOLATION_17_OF_17` | `core_v2.0.0` 隔离底座 |
| 5 | `EV03.02b.draft` | `work/evo_ev03_02b_fill_bridge_v1` | `SUPERSEDED` | 预签草案禁复用（`DESIGN_ERROR`） |
| 6 | `EV03` | `work/evo_ev03_fill_bridge_v1` | `ACCEPTED_G0_FILL_BRIDGE_6425_CONSERVED` | `FILL_BRIDGE_G0` 6425 笔守恒 |
| 7 | `U20` | `work/evo_u20_mother_baseline_v1` | `ACCEPTED_MOTHER_BASELINE_ANCHOR_NON_VOTING` | 非投票母基线锚，0 晋升票 |
| 8 | `PKG03.EV10_12` | `work/evo_pkg03_ev10_11_12_v1` | `ACCEPTED_CP3_PKG03_NO_PROMOTION` | `UNDERPOWERED` / `BUDGET_LIMITED` / `INCONCLUSIVE` |
| 9 | `PKG04.EV16` | `work/evo_pkg04_ev16_shock_v1` | `ACCEPTED_CP3_EV16_NO_PROMOTION` | `INCONCLUSIVE`（`p=0.44588`） |
| 10 | `PKG05.EV14_13` | `work/evo_pkg05_ev14_ev13_v1` | `ACCEPTED_CP4_PKG05_NO_PROMOTION` | `INCONCLUSIVE`（`EV14 p=0.06810` 边缘） |
| 11 | `PKG07.EV30` | `work/evo_pkg07_ev30_capabilities_v1` | `ACCEPTED_G0_6_OF_6_CAPABILITY_STAMPS_CERTIFIED` | 纯 G0 6/6 能力印章 |
| 12 | `X20` | `work/evo_x20_handoff_bridge_v1` | `ACCEPTED_CP4_X20_DIAGNOSTIC_CONTROL_ONLY` | `UNDERPOWERED`（Track B P1 失败未揭盲） |
| 13 | `PKG06.EV21` | `work/evo_pkg06_ev21_exit_v1` | `ACCEPTED_CP4_EV21_P1_STOP_NO_UNBLIND` | `UNDERPOWERED`（MDE 4.9x） |
| 14 | `EV37` | `work/evo_pkg13_ev37_master_archive_v1` | `ACCEPTED_CP5_5A_MASTER_ARCHIVE` | 29 卡 31 节点总档案（0 晋升） |
| 15 | `P55` | `work/evo_p55_rc2p1_early_closure_v1` | `ACCEPTED_CP5_5B_EARLY_CLOSURE` | `NO_CANDIDATE / RESEARCH_ONLY` |
| 16 | `CAL-REV1.v1` | `work/evo_cal_rev1_v1` | `SUPERSEDED` | `IMPLEMENTATION_ERROR`（4 阻断待修） |
| 17 | `CAL-REV1.v2` | `work/evo_cal_rev1_v2` | `SUPERSEDED` | `IMPLEMENTATION_ERROR`（receipt 哈希待规范） |
| 18 | `CAL-REV1.v3` | `work/evo_cal_rev1_v3` | `ACCEPTED(CAL-REV1-R2)` | 合成校准工具正式基线，0 科学票 |
| 19 | `V43-REV1` | `work/evo_v43_rev1_v1` | `ACCEPTED(V43-REV1, SYNTHETIC_TOOL_ONLY)` | `DATA_LIMITED`（`K=null` 缺完整试次臂清单） |
| 20 | `W20.v1` | `work/evo_w20_first_pinch_v1`（仅本机） | `REVISE_LOCAL / SUPERSEDED` | `IMPLEMENTATION_ERROR` + `DATA_LIMITED` |
| 21 | `W20-REV1` | `work/evo_w20_first_pinch_v2` | `ACCEPTED(W20-REV1, G0_BLIND_CENSUS)` | `DATA_LIMITED`（`HOLD_CAPACITY`，W21 冻结） |
| 22 | `W23-G0` | `work/evo_w23_census_v1` | `ACCEPTED(W23-G0_G0_BLIND_CENSUS_ENGINEERING_V1)` | `DATA_LIMITED`（3 池容量不足，2 池入 P0） |
| 23 | `W23-P0` | `work/evo_w23_p0_pregate_v1` | `ACCEPTED(W23-P0_REV1_1_FIVE_AXIS_BLIND_PREGATE_AND_PREREGISTRATION_V1)` | `DATA_LIMITED`（4 池冻结留 `m=15` 分母，0 读 Y） |
| 24 | `W23-P1` | `work/evo_w23_p1_calibration_v1` | `ACCEPTED(W23-P1_SYNTHETIC_CALIBRATION_ENGINEERING_V1)` | `UNDERPOWERED` + `DESIGN_ERROR`（双池 `CALIBRATION_FAIL`，硬封锁 `W23-P2`） |

## 诚实披露剩余缺口

1. **`.venv` 依赖锁**：部分使用 `.venv/bin/python3` 的历史施工包当年未另存独立 `pip freeze` 锁文件，已在对应记录 `replay.dependencies_lock` 如实标为 `UNKNOWN`（严禁以当前环境冒充当年环境）；纯标准库包已如实标 `NA`。
2. **早期非 LC5 轨道**：`WO-01`–`WO-04`、Kaggle `Batch 0/1/1.5`、`Stop-INC01`、`Stop-R2P1` 与 `quant_lib/backtests/` 历史回测不在本批 30 节点索引内，已在 `NEW_MODEL_REVIEW.md` v2 中显式列入独立审计入口。
3. **本机忽略文件**：D1.2.1 的 11 类本地协议/暴露文件与 `work/evo_w20_first_pinch_v1/` 受 `.gitignore` 或 `LOCAL_ONLY` 限制不在远端仓库中，公开证据通过已提交 `DELIVERY.json`/`SCOPE.json`/`ARTIFACT_MANIFEST.json` 间接锚定。
