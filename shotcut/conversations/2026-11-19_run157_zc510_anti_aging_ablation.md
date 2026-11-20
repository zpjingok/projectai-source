# 2026-11-19 Run 157 (explore)：ZC510_Curv_All + NonCR 三类无根数「防走老」机制消融记录

- **执行边界与红线**：已严格按确认保留不动实盘配置（`live_monitor/` 与 `knowledge/STRATEGY_ROSTER.md` 未改动）；Run 157 仅使用 `Design_2025_2026`（`2025-01-01` 至 `2026-11-20T02:00:00+08:00`，全 `15` 品种 × `9` 周期 `5m..2d` 共 `614,436` 根 K 线），`Val_Look_Count_Increment=0`、`MT4_Look_Count_Increment=0`。
- **关键文件**：
  - 方案：[`PLAN.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_157_explore_ZC510%E9%98%B2%E8%B5%B0%E8%80%81%E8%B6%8B%E5%8A%BF%E6%9C%AB%E7%AB%AF%E4%B8%89%E7%B1%BB%E6%97%A0%E6%A0%B9%E6%95%B0%E6%9C%BA%E5%88%B6%E5%8D%95%E5%8F%98%E9%87%8F%E6%B6%88%E8%9E%8D%E5%9B%9E%E6%B5%8B_antigravity/PLAN.md)
  - 脚本：[`run157_zc510_anti_aging_ablation_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_157_explore_ZC510%E9%98%B2%E8%B5%B0%E8%80%81%E8%B6%8B%E5%8A%BF%E6%9C%AB%E7%AB%AF%E4%B8%89%E7%B1%BB%E6%97%A0%E6%A0%B9%E6%95%B0%E6%9C%BA%E5%88%B6%E5%8D%95%E5%8F%98%E9%87%8F%E6%B6%88%E8%9E%8D%E5%9B%9E%E6%B5%8B_antigravity/run157_zc510_anti_aging_ablation_explore.py)（SHA12 `2123ab4c8393`）
  - 报告：[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_157_explore_ZC510%E9%98%B2%E8%B5%B0%E8%80%81%E8%B6%8B%E5%8A%BF%E6%9C%AB%E7%AB%AF%E4%B8%89%E7%B1%BB%E6%97%A0%E6%A0%B9%E6%95%B0%E6%9C%BA%E5%88%B6%E5%8D%95%E5%8F%98%E9%87%8F%E6%B6%88%E8%9E%8D%E5%9B%9E%E6%B5%8B_antigravity/report.md)（`verify_report_numbers_in_json ok=True missing=[]`）
  - 结果 JSON：[`results_run157.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-19_157_explore_ZC510%E9%98%B2%E8%B5%B0%E8%80%81%E8%B6%8B%E5%8A%BF%E6%9C%AB%E7%AB%AF%E4%B8%89%E7%B1%BB%E6%97%A0%E6%A0%B9%E6%95%B0%E6%9C%BA%E5%88%B6%E5%8D%95%E5%8F%98%E9%87%8F%E6%B6%88%E8%9E%8D%E5%9B%9E%E6%B5%8B_antigravity/results_run157.json)
- **已验证核心结论**：
  1. **小周期（`5m..30m`）唯一真实过线的入场防走老规则：`V06_B2_Aged_OnlyW1`**（`Pool1_Aged` 衰老段仅留 `W1`、关 `wave>=2`，零根数魔数）：
     - 小周期砍掉 `278` 笔（`4.2%`），被砍集自身净亏 `D-57 -20.64R` / `2t -25.30R`（主杀 `Chop 52` 笔 `-41.68R`），`K1 Top5%` 肥尾留存 `99.1%`，小周期 `K1` 从 `+527.61R (D-57 +599.33R, 2t Eq15 34.44%, D-57 Eq15 43.03%, DD 61.11%, z=+1.63)` 全升至 `+533.32R (D-57 +603.89R, 2t Eq15 38.40%, D-57 Eq15 48.25%, DD 55.41%, Δ+0.1064R, z=+2.26 [20/20])`。
     - 大周期（`60m..2d`）反而误杀 `127` 笔净赚 `+38.13R` 判 `FAIL`；合池仅小周期启用（`SO_V06_B2`）总 `K1` 升至 `+520.62R (Δ+0.1315R, z=+2.06 [20/20], ft=99.0%)`，但因单槽占坑时序微调致 `D-57 DD` 微升 `33.82%->35.27%` 使 `ΔD-57_Eq15=-2.37pp`。
  2. **机制④ 离场 `V10_C3b_Exit_X1d_v1` 属“形式 PASS、实质损期望”**：
     - 形式指标获 `PASS`（小周期 `ft=85.4%, DD 49.94%, D-57 Eq15 49.08%`，`V11_D1_SmallOnly_Best` 得 `D-57 Eq15 70.09%, DD 32.94%`），但同单配对拆解显露出净负期望：`All9TF -204.09R (paired_z=-2.71)`、`Small -83.35R (z=-1.40)`、`Big -120.74R (z=-2.62)` 并直接把 `60m` 干亏（`-13.53R [1/20]`），证伪大周期 `X1d` 泛化。仅在 `Wait3R` 下可作为小周期 `StepBE` 替代收紧（`+498.64R, Eq15 40.52%`）。
  3. **已证伪废弃方向（不再全周期重复测试）**：
     - `V02_A1_Drop_Orbit2Plus`：砍 `+348.45R`，`ft=78.8%`（删主升中继）；
     - `V04_A3_Drop_WithRiver_All`（砍 `+339.42R`，`ft=66.9%`）与 `V05_B1_Skip_Pool1_Aged`（砍 `+229.76R`，证明老趋势 `W1` 不能停）；
     - `V07_C1_Skip_Char1_v3a`（砍 `+184.21R`，且 `(10,20)` 全周期仅触发 `6` 笔）与 `V08_C2_Skip_Char1_v1`（砍 `+294.17R`，`ft=73.8%`）。
  4. **大周期独立线索**：`V03_A2_Drop_WithRiver_W2Plus` 在 `Big_60m_2d` 砍 `271` 笔 `2t` 微亏 `-3.32R`（`D-57 +1.82R`），使大周期 `K1` 从 `+77.12R` 跳至 `+120.28R`（`D-57 +138.80R, ft=98.2%`），而在小周期反误杀 `+45.62R`。
- **下一步**：待 ZPJ 指示——已记录 Run 158 可探索 `Swing8 + Wait3R` 独立线索与「小周期 `B2_Aged_OnlyW1` + 大周期 `A2_Drop_WithRiver_W2Plus`」按周期分治验证（均不提前动实盘与 `Val_Pre2025`）。
