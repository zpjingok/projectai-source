# Run 130 Plan（探索轮 · `D-61` / `D-65` / `D-66` 预登记）

- **实验编号与名称**：Run 130 · `P-G10m` 河内盘整（`inside_river_tangle`）与前两档（`Gear in (1,2)`）正交消融及全库帕累托前沿刷新
- **数据截点（写死）**：`2026-11-17 08:00:00`（全天勤 `15` 主连品种 `10m` 周期，多空镜像）
- **分段口径（跑前锁定）**：`Full`（约 `1.45y`）、`Sub_2025`（`< 2026-01-01`）、`Sub_2026`（`>= 2026-01-01`）、`Forward >= 2026-11-09`
- **账户与成本口径（D-65 标准）**：初始资金 `1,000,000` RMB，基准 `1R = 0.5% = 5,000` RMB，同流同品种 `K=1`；统一按单利年化 `ann_ret_pct` 对比，同时报告复利 `cagr_pct`、`D-57` 实测费滑与 `2 tick`、最大回撤 %、`等15%DD` 年化、胜率/盈亏比与 `PF`。

## 研究问题与预测
1. **Track A — `P-G10m` `43.7%` 回撤根因归因与方向 A 8 变体消融（含 `W25` 与 `Slot D` 离场正交）**：
   - `Base`：`AllRiv + Gear(1,2,3) + W25 + D2_StepBE`（Run 129 基线：`D-57 +112.55%/y, DD 43.7%`）
   - `A1`：`TangleOnly + Gear(1,2,3) + W25 + D2_StepBE`（剔除 `all_aligned_with_river` 大级别末端追多/追空）
   - `A2`：**`TangleOnly + Gear(1,2) + W25 + D2_StepBE`（主升级方案 `P-G10m_StepBE_W25`）**
   - `A3`：`TangleOnly + Gear(1,2) + NoW25 + D2_StepBE`
   - `A4`：`TangleOnly + Gear(1,2) + W25 + D1_Wait3R`
   - `A5`：`TangleOnly + Gear(1,2) + W25 + D0_X0`
   - `A6`：`TangleOnly + Gear==1 + W25 + D2_StepBE`
   - `A7`：`TangleOnly + Gear==2 + W25 + D2_StepBE`
   - 另列归因诊断行：`Diag_AllAlign`（`all_aligned_with_river + Gear(1,2,3) + W25 + D2_StepBE`）与 `Diag_Gear3`（`AllRiv + Gear==3 + W25 + D2_StepBE`），量化负贡献根因。
   - 预测：`A2` 剔除负期望追高段（`all_aligned_with_river`）及低效末端（`Gear 3`）后，能在大幅压低全期回撤（`< 20%`）的同时提升 `D-57` 绝对年化与 `等15%DD` 年化，且在 `Sub_2025`、`Sub_2026` 与 `Forward >= 11-09` 全段稳定盈利。
2. **Track B — 刷新全库帕累托前沿与导出 `standalone_strategies_d65["P-G10m_StepBE_W25"]`**：
   - 保留原版 `P-G10m`（Run 69/123）脚本与席位 `100%` 不动；将 `A2` 导出至 `results_run130.json["standalone_strategies_d65"]["P-G10m_StepBE_W25"]`，联动更新影子账本与研究台。

## 失败 / 否决判准
- 因果截断 `50` 点自检或对称性自检 `diffs != 0`；
- `Base` 与 Run 129 `P-G10m | C1_W25 | D2_StepBE`（`n=1997, D-57 +112.55%/y, DD 43.7%`）出现任何数值不一致；
- `A2` 在 `Sub_2025` 或 `Sub_2026` 任一子段显著退化或 `Forward >= 11-09` 大幅转负。
