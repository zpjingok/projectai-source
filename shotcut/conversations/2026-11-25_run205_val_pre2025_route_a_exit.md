# 2026-11-25 · Run 205（正式闭卷 `Val_Pre2025`）`Run 196 V2` 与 Route A 分流离场闭卷验证

- **结论与治理计数**：
  - **正式解封**：**`Val_Look_Count_Increment = 1`（`0 -> 1`）**，**`MT4_Look = 0`**；冻结 [`v2_dual_track_engine.py`](../../quant_lib/entries/s_curve/v2_dual_track_engine.py)（`ab137549843c`）与 [`scurve_traj_river/v1.py`](../../quant_lib/exits/scurve_traj_river/v1.py)（`76aefdd6065b`）零改动；物理截止 `_strict_close_ts <= 1735660799`（`2024-12-31 23:59:59+08:00`），全库最高平仓时间戳 `1735657200`，`core_v1 17/17 OK`，独立 `self` 子代理复验 **`PASS`**。
  - **覆盖拆分（实盘历史结构限制）**：`5m = 0 K`、`10m = 0 K`、`Sparse_15m (3/15, >=2024-07-15) = 4,696 K`、**`Core6TF (30m~2d, 15/15, 2016-01~2024-12) = 252,043 K`**（其中 `Intraday_30m_120m = 161,593 K`、`Macro_240m_2d = 90,450 K`，注 `120m=61852, 240m=59838` 为严格闭合截断后）。
  - **三候选闭卷裁定（均未改动 `live_monitor/` 与 `Run 196`）**：
    1. **`E3_PeakRejectTight (5/10/20 Track1_B4)` → `PARTIAL_PASS_INTRADAY`（限 `5m~120m`，禁止上 `240m~2d`）**。
    2. **`E4b_CR_SmallTF_CloseTP (5/10/20 Track2_b5)` → `PARTIAL_NO_5M_10M`（`60m~2d CR` `0/2712` 改动；缺 `5m/10m`，已有 `30m/15m` 偏负，待前向）**。
    3. **`E2_StallKill (10/20/35 Track1_B4)` → `FAIL`（样本外淘汰）**。

- **关键实测数字（`Val_Pre2025`, 扣 `2 tick`, `U_Gate2 >= 8t`）**：
  - **`Run 196 V2 Base`（`Core6TF_All IndepTF`）**：
    - **`10/20/35 Track2_b5`（最稳强）**：`Wait3R 384t +161.50R`（`DD 44.69R, Avg +0.4206R, Δ vs RS +0.2860R, Pre23 +14.85 / 23-24 +146.65R`）；`StepBE 395t +120.01R`（`Δ vs RS +0.1968R`）；`SharedK1 Wait3R 328t +128.77R`。
    - **`5/10/20 Track1_B4`**：`StepBE 527t +96.74R`（`DD 23.61R, Δ vs RS +0.1088R, Pre23 +3.85 / 23-24 +92.89R, SharedK1 +83.70R`）；`Wait3R 516t +70.30R`（`DD 36.80R, Δ vs RS +0.0583R`）。
    - **`5/10/20 Track2_b5` / `10/20/35 Track1_B4`**：`5/10/20 T2` `Wait3R +24.72R / StepBE -6.37R`；`10/20/35 T1` `Wait3R +5.34R / StepBE +25.43R`（`Pre23` 分别 `-37.58R / -26.54R`）。
  - **`5/10/20 Track1_B4 · E3_PeakRejectTight`**：
    - `Core6TF_All`：`Wait3R 75t +9.60R (drop1 +7.62R, Top5% 97.6%, ddRS +0.0287R)`；`StepBE 51t +2.66R (drop1 +0.67R, Top5% 97.5%)`。
    - `Intraday_30m_120m`：`Wait3R +9.35R (drop1 +8.49R, Pre23 +0.06 / 23-24 +9.28, Top5% 100.0%, SharedK1 +47.00->+53.87R)`；`StepBE +6.86R (drop1 +6.00R, Top5% 100.0%, SharedK1 +64.18->+70.39R)`。
    - `Macro_240m_2d`：`StepBE -4.20R (SharedK1 +28.56->+22.30R)`，确定大周期不能挂 `E3`。
  - **`5/10/20 Track2_b5 · E4b_CR_SmallTF_CloseTP`**：`60m~2d CR` 全组 `0/2712 (+0.00R)`；`Only_30m` 仅改 `6` 笔 `Wait3R -0.35R / StepBE -2.15R`；`Sparse_15m` 改 `2` 笔 `-4.59R`。
  - **`10/20/35 Track1_B4 · E2_StallKill`**：`Core6TF_All` 仅改 `26` 笔（`<30`）；`Wait3R +3.14R` 但 `SharedK1 -10.64 -> -12.12R`；`StepBE +0.73R` 且 `drop1 = -0.43R`、`SharedK1 +10.57 -> +5.33R`。
  - **`Combo_Routed`**：`5/10/20 Wait3R Core6TF +85.18 -> +91.73R`（`SharedK1 +26.84 -> +30.91R`），但 `StepBE SharedK1 +23.96 -> +23.72R`；`10/20/35 StepBE +143.88 -> +141.69R`。

- **产物与下一步**：
  - 报告与脚本：[`quant_lib/backtests/2026-11-25_205_scurve_traj_river_exit_val_pre2025_ag/report.md`](../../quant_lib/backtests/2026-11-25_205_scurve_traj_river_exit_val_pre2025_ag/report.md)
  - 待 ZPJ 定夺：是否在 `live_monitor/incubator/` 单独加挂一条 `cand_scurve_v2_t1_5_10_20_e3`（或 `E3 5m~120m` 仅日内版本）与原 `cand_scurve_v2_t1_5_10_20` 在前向实时行情对照观察（`D-73` 观察轨，不动正式 26 席与实盘），而 `E4b (5/10/20 T2 5m~30m)` 先记指标观察、`E2` 放弃。
