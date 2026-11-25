# 2026-11-25 · Run 204（Route B）S 弯入场端过滤与 `ma_spoon` 协同消融

- **结论与决策**：
  - 按 `D-72` / `D-75` 新建解耦入场门控模块 [`quant_lib/regimes/scurve_entry_gates/v1.py`](../../quant_lib/regimes/scurve_entry_gates/v1.py)（`version=1.0.0-seg`, `sha12=2e1aafa7f7ff`）并完成 [`Run 204`](../../quant_lib/backtests/2026-11-25_204_scurve_entry_filter_ru_ag_explore/report.md)（国内 `Design_2025_2026 ONLY` `15×9=614,406` K, **`Val_Look=0, MT4_Look=0`**；锁定 `Run 196 V2` `ab137549843c` + `U_Gate2>=14t` + 固定 `Base` 离场）。
  - **裁定 `KEEP_BASE_V2`（不改 `Run 196` 与 `live_monitor/`）**：在 2 年全样本 Step 3A 1 对 1 归因中，**`0/10` 组入场门控通过硬线**——预备役 3 天短窗口里看着很准的 `G2a_FHold1_Pos`（`C_{j+1}=C_j` 平走防假拐头）与全局 `ma_spoon` 禁追在全历史上均大幅误杀主升/起爆单。

- **关键实测数字（扣 `2 tick` 后，`Focus_5m_120m` 为主口径）**：
  - **P0 与对账全过**：`SMA/ATR 0.000000`、`18` 截断（全 `11` 门控）`0` 差、`4` 镜像（`176` 次掩码比对）`0` 差、`core_v1 17/17 OK`、`Base` vs `Run 196` `60/60` `dN=0/dR=0.0000R`、`report_num_verify=True`。
  - **样本外 `ru` 2026-11-23 三病例体检（与回测隔离）**：`t2_5_10_20 10m 14:50` 命中 `G1b_MidDecel2`（`vm +0.4339→+0.3700→+0.2947`）+ `G3a_SpoonSame5K`；`t1_10_20_35 10m 21:50` 正例零触发同尺度门控（仅触发跨级 `G3x_Spoon5_10_8K_Ctrl`）。
  - **`G2a_FHold1_Pos`（平走推演）全线证伪**：`5/10/20 Track1_B4` 被拦 `120` 笔实赚 **`+167.00R (Wait3R, +1.3917R/笔, Top5% 留存跌至 59.6%, ddRS=-0.1657R)`** 与 **`+141.14R (StepBE, Top5% 63.3%)`**；`5/10/20 Track2_b5` 被拦 `256` 笔赚 `+134.26R / +135.84R`；`10/20/35` 被拦亦赚 `+36.29R`（T1）/ `+91.69R`（T2）。`G2b_MRet1_70` 同样全线误杀（`5/10/20 T1 +145.18R/+119.08R`）。
  - **`ma_spoon v1.1` 禁追规律分化**：
    - 跨级禁追反噬严重：`G3x_Spoon5_10_8K_Ctrl` 拦 `10/20/35 Track2_b5` `325` 笔净赚 **`+131.24R (Wait3R, Top5% 45.7%, ddRS=-0.0919R)`** / **`+132.54R (StepBE, Top5% 40.3%)`**，`SharedK1` 从 `+132.96R` 崩至 `+29.27R`（`Eq15 +37.09%->+4.23%`）。
    - 同级 `G3a_SpoonSame5K` 在 `5/10/20 Track2_b5` 仅在超短 **`5m`（`59` 笔 `-11.71R`）与 `10m`（`51` 笔 `-37.73R`）** 命中真亏损区（合计 `-49.44R`），但 `15m (+46.27R)`、`60m (+59.42R)`、`120m (+16.99R)` 均为高盈利，致 Focus 整体误杀 `+79.79R / +72.07R`。
  - **`5/10/20 R_T2Only_Decel2`（先对 `Track2` 滤 `G1b` 再去重）**：
    - 流式组合表净增显著：`IndepTF Focus Wait3R +434.70R/DD 46.17R/Eq15 +74.97% -> +468.37R/DD 41.28R/Eq15 +90.34%`，`StepBE +404.97R/DD 42.16R/Eq15 +76.49% -> +450.30R/DD 29.42R/Eq15 +121.88%`（`H1/H2` 双正），`SharedK1 StepBE +302.20R -> +340.99R/DD 28.53R/Eq15 +95.17%`。
    - 但 1 对 1 `Step 3A` 揭穿其仅由单笔 `-30.78R` 极端跳空亏损拉动（**去最差 1 单后被拦 `88` 笔在两基准下仍净赚 `+34.71R / +21.77R`**，`Top5% 88.4%/91.4%`），增量主要来自 K=1 槽位让渡，故只作线索保留、不改动 V2 底座。

- **产物路径**：
  - 模块：[`quant_lib/regimes/scurve_entry_gates/`](../../quant_lib/regimes/scurve_entry_gates/__init__.py)（`v1.py`, `samples_pool.json`）
  - 实验：[`quant_lib/backtests/2026-11-25_204_scurve_entry_filter_ru_ag_explore/`](../../quant_lib/backtests/2026-11-25_204_scurve_entry_filter_ru_ag_explore/report.md)（`experiment_plan.md`, `run204_scurve_entry_filter_explore.py`, `results.json`, `report.md`, `samples_manifest.json`）
  - 索引：`quant_lib/INDEX.md` · `e08_backtest/runs/RUN_REGISTRY.md` · `knowledge/FINDINGS.md (F-148)` · `knowledge/STRATEGY_ROSTER.md` · `NOW.md`

- **下一步**：
  - Route A（[`Run 203`](../../quant_lib/backtests/2026-11-25_203_scurve_traj_river_exit_ag_explore/report.md) 分流离场）明显强于 Route B 入场过滤；待 ZPJ 定夺是否将 `5/10/20 (T1+E3, T2+E4b)` 或 `10/20/35 (T1+E2)` 推进闭卷 `Val_Pre2025` 验证，或验证 `5/10/20 Track2` 的 `5m/10m` 专属超短 `Spoon` 开关。
