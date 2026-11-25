# 2026-11-25 · Run 203（`exit`）S 弯入场后轨迹失效与小周期逆大河见好就收解耦实验

- **结论与决策**：
  - 按 `D-72` / `D-75` 新建解耦出场模块 [`quant_lib/exits/scurve_traj_river/v1.py`](../../quant_lib/exits/scurve_traj_river/v1.py)（`version=1.0.0-str`, `sha12=76aefdd6065b`）并完成 [`Run 203`](../../quant_lib/backtests/2026-11-25_203_scurve_traj_river_exit_ag_explore/report.md)（国内 `Design_2025_2026 ONLY` `15×9=614,406` K, **`Val_Look=0, MT4_Look=0`**；严格不改 `live_monitor/` 与 `Run 196`）。
  - **`E1_MidBreak`（保本前中线速度 `v_m<=0` 早平）与大一统 `C1/C2/C3` 全面证伪**：所有轨 1 对 1 净 R 均负（`-5.92R ~ -160.13R`），严禁全局或混合启用。
  - **仅保留 3 条「尺度 × 轨道」分流候选（不跨轨混用）**：
    1. `5/10/20 Track1_B4` → **`E3_PeakRejectTight`**（脉冲冲高后回吐收紧止损）。
    2. `5/10/20 Track2_b5`（及 `Combo_Base`） → **`E4b_CR_SmallTF_CloseTP`**（仅在 `5m~30m` 逆大河小波见好就收，`60m~2d CR` 零变动；`E4a` 次之）。
    3. `10/20/35 Track1_B4` → **`E2_StallKill`**（入场后 `k=5` 根不脱离 `< +0.2R` 平仓停滞单；**禁用于 `Track2_b5` 与 `5/10/20`**）。

- **关键实测数字（扣 `2 tick` 后，`U_Gate2>=14t`）**：
  - **P0 与对账**：`cr_diffs=0/12836`、`18` 截断 `0`、`4` 镜像 `2880` 笔 `max_dr=0.000000R`、`core_v1 17/17 OK`、`Base` vs `Run 196` `60/60` 零差、`All_9TF 60m~2d CR` `12/12` `0` 笔改写、`report_num_verify=True`。
  - **`5/10/20 Track1_B4 · E3_PeakRejectTight`**：1 对 1 `Wait3R +18.18R (drop1 +15.48R, z=+1.15, Top5% 98.7%, ddRS +0.0229R, H1 -13.00 / H2 +31.18R)`；`StepBE +17.72R (drop1 +15.13R, z=+1.59, Top5% 98.7%)`。`IndepTF Focus Wait3R`：`+417.75R / DD 36.51R / Eq15 +91.11% -> +433.29R / DD 29.07R / Eq15 +118.68%`（`All_9TF +431.50R / DD 41.86R -> +450.67R / DD 34.49R / Eq15 +104.04%`）。
  - **`5/10/20 Track2_b5 · E4b_CR_SmallTF_CloseTP`**：1 对 1 `Wait3R +45.85R (drop1 +42.40R, H1 +9.84 / H2 +36.01, z=+2.17, Top5% 94.6%, ddRS +0.0483R)`；`StepBE +38.42R (drop1 +35.92R, H1 +11.01 / H2 +27.41, z=+2.21, Top5% 95.9%)`。`Combo_Base SharedK1`：`Wait3R +297.57R / DD 54.18R / Eq15 +43.73% -> +328.12R / DD 36.78R / Eq15 +71.03%`；`StepBE +302.20R / DD 39.33R / Eq15 +61.18% -> +343.41R / DD 36.78R / Eq15 +74.34%`。
  - **`10/20/35 Track1_B4 · E2_StallKill`**：1 对 1 `Wait3R +22.26R (drop1 +19.34R, z=+1.76, Top5% 96.7%, ddRS +0.0584R)`；`StepBE +23.69R (drop1 +20.78R, z=+2.32, Top5% 100.0%, ddRS +0.0659R)`。`IndepTF Focus StepBE`：`+100.50R / DD 29.85R / Eq15 +26.81% -> +124.19R / DD 18.66R / Eq15 +52.99%`（`Wait3R +121.62R / DD 29.43R / +32.91% -> +143.88R / DD 21.95R / +52.19%`）。

- **产物路径**：
  - 模块：[`quant_lib/exits/scurve_traj_river/`](../../quant_lib/exits/scurve_traj_river/__init__.py)（`v1.py`, `samples_pool.json`）
  - 实验：[`quant_lib/backtests/2026-11-25_203_scurve_traj_river_exit_ag_explore/`](../../quant_lib/backtests/2026-11-25_203_scurve_traj_river_exit_ag_explore/report.md)（`experiment_plan.md`, `run203_scurve_traj_river_exit_explore.py`, `results.json`, `report.md`, `samples_manifest.json`）
  - 索引：`quant_lib/INDEX.md` · `e08_backtest/runs/RUN_REGISTRY.md` · `knowledge/FINDINGS.md (F-147)` · `knowledge/STRATEGY_ROSTER.md` · `NOW.md`

- **下一步**：
  - 待 ZPJ 选择：① 将 `5/10/20 Track2 + E4b`（及/或 `5/10/20 Track1 + E3`、`10/20/35 Track1 + E2`）送闭卷 `Val_Pre2025` / 预备役观察；或 ② 启动 **Route B**，测 `Track2` 入场端中线失速过滤与同尺度 `ma_spoon` 关联。
