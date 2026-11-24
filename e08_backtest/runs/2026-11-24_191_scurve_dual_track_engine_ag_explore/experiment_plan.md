# Run 191 · Step B · 独立零跨引用双轨 S 弯整合引擎验证与单消融实验方案

- **状态**: Pre-registered before execution
- **数据区间**:
  - 标尺 1（零盈亏纯形态）：`Gold6 (6)`、`All12 (12)`、`NAMED_RESCUE_11 (11)`、`ALL_14_QUEUES`（`.backup_research_queues/` 显式 `65 good / 47 not_good`，严格忽略未标卡）。
  - 标尺 2（实盘成本后消融与双轨组合）：`Design_2025_2026 ONLY`（`2025-01-01T00:00:00+08:00` 至 `DATA_CUTOFF = 2026-11-20T02:00:00+08:00`，`H1_2025 < 2026-01-01` vs `H2_2026 >= 2026-01-01`）。
- **数据锁声明**: **`Val_Look = 0`, `MT4_Look = 0`**（严禁读 `Val_Pre2025` 与 `MT4` 盈亏；不修改 `Run 171..190`、`ma_v4_7_rounded_turn_branch_package/` 与 `live_monitor/`）。

---

## 1. 架构收编原则（基于 Run 189 `F-132` & Run 190 `F-133`）
1. **单文件零跨运行目录导入**：构建 [`scurve_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore/scurve_dual_track_engine.py)，AST 校验**只允许标准库 + `numpy`**，彻底剥离 `R179 -> R180 -> R182 -> R184 -> R185b` 与 `R181 -> R183 -> R185a -> R186 -> R187` 多层跨目录链式导入。
2. **明确剔除项**：
   - 完全剔除 `V4.7` 整体分支、`R185b_b6` 及 Run 190 实证淘汰的 `V4.7` 新原语（`P1_Deduct`、`P1`、`P2`、`+P1+P3`、`+P1+P2+P3` 与 `P4` 通用硬门），不在新双轨引擎中夹带这些负增量逻辑。
3. **双轨构成与单变量消融**：
   - **轨 1 基线 `Track1_SteadyAccel_B4`（稳态加速核心 `B4`）**：精确复用 Run 183 `B4_Main_SteadyAccel_FM`。
   - **轨 1 单变量消融 `Track1_B4_AP1`**：严格仅在 `Track1_B4` 之上叠加 Run 187 `AP1` 的 `5` 条轻量化反平行规律（不掺杂 `R185_LCRES` / `R186` 救回补丁），验证其能否在 `5/10/20` 与 `10/20/35` 上单独拦掉弱噪独有亏损而不重伤核心盈利。
   - **轨 2 `Track2_FMS_Carrier_b5`（动态三线承托 `b5`）**：精确复用 Run 185b `b5_all12_fms_carrier` 严格因果上升首中去重扫描。
   - **双刻度严分账**：`10/20/35` 与 `5/10/20` 严格分池分账（不带 `20/35/60`），`DualTrack` 组合采用同尺度同方向 `[j-2, j]` 严格因果**同事件去重** + 等风险 `IndepTF K=1`（主口径）与 `SharedK1`（辅口径），挂统一止损 `pb_ext ± 1 tick + U_Gate2 >= 8 ticks` 与 `Wait3R_No48 / StepBE_No48`。

---

## 2. 验收硬杠
- **P0 硬审计**：AST 零跨 run 目录导入；`30` 点等价右截断（`24` 切点）`0` 差；`4` 序列仿射镜像 `0` 差；`core_v1` 单测 `17/17 OK`；`verify_report_numbers_in_json ok=True`。
- **P1 零误差回归对账（vs Run 189 `results.json`）**：`Track1_B4_10`、`Track1_B4_5`、`Track2_b5_10`、`Track2_b5_5` 在 `Focus_5m_120m` 与 `Macro_240m_2d` 上的 `IndepTF K=1` 笔数误差 **`= 0`**、净盈亏误差 **`<= 0.0001R`**。
- **P2 / P3 决策输出**：给清 `Track1_B4` vs `Track1_B4_AP1` 单变量净增量（含被拒桶盈亏与 `H1/H2`），以及 `Combo_Base`（`Track1_B4 + Track2_b5`）vs `Combo_AP1`（`Track1_B4_AP1 + Track2_b5`）在双刻度下的最终推荐定稿版本。
