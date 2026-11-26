# 会话记录：2026-11-25 `S2_Guard_ExemptArcS3` 双市场闭卷验收（`Run 214 Val_Pre2025` + `MT4-010 H3+C1`）

- **日期**：2026-11-25
- **冻结基准与独立复验**：
  - `Run 196 V2`（`ab137549843c`）+ `scurve_traj_river/v1`（`76aefdd6065b`）+ `fresh_slow_arc_first_wave/v2`（`02eff11711bc`）。
  - 独立 `self` 子代理（`48b68d4a-d61c-423e-a9e5-1deba532eaa0`）核验 **`PASS`**：两轮核心数据独立重算全 `0` 差、`core_v1 17/17 OK`、`report_num_verify=True`、`.tmp/` 已清空。
- **双市场闭卷结果（均为 `FAIL`）**：
  1. **国内 `Val_Pre2025`（[`Run 214`](../../quant_lib/backtests/2026-11-25_214_s2_guard_val_pre2025_ag/report.md), `Val_Look: 2->3`, `max_exit_ts=1735657200`）**：
     - `5/10/20 T1 Core6TF (StepBE)`：`S2_Guard_ExemptArcS3` 拦 `18` 笔（`3.4%`）实赚 **`+9.47R`**（`DropW1 +10.89R`, `Pre23 -5.88 / 23-24 +15.36R`），`Indep +96.74 -> +87.27R`、`SharedK1 +83.70 -> +76.78R`；`Intraday_30m_120m` 亦拦 `10t +3.87R`（`+E3 +1.26R`）、`Macro` 拦 `8t +5.60R`；`V2A_ArcOrS3` 拦 `62t +11.46R`。
  2. **外盘 `MT4 H3+C1`（[`MT4-010`](../../e08_backtest/runs/mt4_runs/2026-11-25_MT4-010_s2_guard_h3_c1_ag/report.md), `MT4_H3C1_Look: 9->10`, `vault_violations=0`）**：
     - `XAU_OIL|All6TF Track1_B4_5_U2_StepBE`：被拦 `11t`（`-1.00R`，含 `XAUUSD 15m +3.00R/+3.90R`），`Indep +34.48 -> +35.48R`，但 **`SharedK1 +36.82 -> +36.73R` 且 `DD 7.61% -> 9.04%`**；`Stop8t` 被拦 `17t +3.45R`；`V2A_ArcOrS3` 跌至 `Indep +23.03R / ShK1 +24.04R`。
- **最终决定**：**正式终止并归档 `fresh_slow_arc` 支线，不动 `Run 196 V2` 与现役 `17` 条预备役看板配置**（专注保持 `cand_scurve_v2_t1_5_10_20` 与 `cand_scurve_v2_t1_5_10_20_e3` 日内轨继续攒真实前向）。
