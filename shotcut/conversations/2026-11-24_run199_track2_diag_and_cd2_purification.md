# 2026-11-24 · Run 199 `Track1/Track2` `W1<=0` 机制诊断与 `#62b CD2/LogScale` 分阶提纯（`L0 -> L4`）

> 只记锁定结论、真实数字、文件路径与下一步；作废路径明确标明。

## 1. 边界状态与产出处路径
- **底座边界**：按 ZPJ 指示，[`scurve_dual_track_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py)（`sha12=ab137549843c`）**继续保持暂不确认底座**；Run 191..198 / `MT4-*` / `live_monitor/` / `Val_Pre2025` 全只读（`Val_Look=0, MT4_Look=0`）。
- **Run 199 产出**：
  - 独立算子模块：[`cd2_purified_scurve.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_199_track2_diag_and_cd2_purification_ag_explore/cd2_purified_scurve.py)（`sha12=134e403c116c`, `346` 行, `stdlib+numpy`）
  - 实验脚本与报告：[`run199_track2_diag_and_cd2_purification_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_199_track2_diag_and_cd2_purification_ag_explore/run199_track2_diag_and_cd2_purification_explore.py)（`sha12=64e51e37f3ef`, `197.8s`）、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_199_track2_diag_and_cd2_purification_ag_explore/report.md)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_199_track2_diag_and_cd2_purification_ag_explore/results.json)、[`samples_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_199_track2_diag_and_cd2_purification_ag_explore/samples_manifest.json)
- **P0 与对账全过**：无 `max_gap`/日历参数；`L0` 扫描 vs Run 197 diff `0`；`V2 Base` 扫描 vs Run 196 diff `0`；`24` 截断 `0/2623`；`4` 镜像 `0/1579`；`core_v1 17/17 OK`；Run 196 `60/60 dN=0/dR=0.0000`；Run 197 `L0 30/30 dN=0/dR=0.0000`；`report_num_verify=True`。

## 2. Part A 结论：`2x2` 机制成立，但 `w1_or_accel` 属于单笔离群假象（作废不采纳）
1. **机制解释（`Track1` vs `Track2` 为何分化）**：
   - `Track1_B4` 因 `s2_over_s1 >= 1.06` 硬锁，`Acc-`（`mean(vm_s2) < mean(vm_s1)`）恒为 **`0` 笔**，即便 `W1-`（`253t`）亦靠均线加速架净赚 `+9.11R (+0.0360R/t)`。
   - `5/10/20 Track2_b5` 在 **`W1+ & Acc+` (`653t +294.05R / +0.4503R`)** 与单维失守区（`W1+&Acc- 183t +20.14R / +0.1101R`、`W1-&Acc+ 171t -1.36R / -0.0080R`）之间呈明确胜率/期望阶梯。
2. **作废路线 · `w1_or_accel` (`OR`)**：
   - 虽然机械触发 `ADMIT_PART_A`（全保 `Gold6 6/6, All12 12/12, 14Q 48/7`，`Track2 Focus +23.93R / Combo +21.57R / SharedK1 +24.11R`），但核查全库仅拦 **`6` 笔 `W1- & Acc-`**，其中 `KQ.i@GFEX.lc 5m j=1515`（`2026-02-26 09:00` 隔夜 `+17,815` 点缺口）一笔爆亏 **`-30.78R`**，其余 **`5` 笔合计赚 `+4.12R`**（入 `K=1` 亦完全由该单驱动）。**已明确覆写否决，不入引擎。**

## 3. Part B 结论：`#62b` 用 `SMA` 紧致规则提纯 `CD2` 失败（`0/15` 准入，停止该方向）
- **`L0 -> L1`**：`Fast` 仅微抬（`+0.0813 -> +0.0856R`），但 **`MidSlow` 由 `+491.13R` 暴跌至 `-50.18R`**（`Unique` 由 `+380.63R` 跌至 `-157.75R`）——`CD2` 平滑滤波下强波浅回撤常不满足 `retr>=0.25 + 单调谷底`。
- **`L2`（宏观前段加速）**：`Fast +380.48R`，`MidSlow -137.29R`。
- **`L3`（`std(dv_m) <= 0.5*std(dv_f)`）与 `L4`（`min(v_f_s2) <= 0`）**：因 `CD2` 本身无 `SMA` 退窗锯齿白噪声、`std(dv_f)` 极小，强套 `0.5` 比例阈值砍死 `90%` 正常慢波（`14Q good 14 -> 1`, `Gold6 2 -> 0`, `L3_fast -60.71R`, `L3_unified -27.53R`），彻底证实不可跨滤波器照搬 `SMA` 几何紧致度。

## 4. 下一步建议（待 ZPJ 定夺）
1. 决定是否先确认 **`D-75` 连续棒序底座归属**（Run 196 `scurve_dual_track_engine_v2.py` 在 Run 196/198/199 已三次独立零误差交叉核验，`5/10/20 Track1_B4` `Focus +417.75R/+0.4402R`、`10/20/35 Combo +276.07R`；若暂时仍只维持 Run 191 原版亦可，但后续科研需统一直面“连续棒序 vs 切段”口径）。
2. 若继续在纯 OHLC 上寻找新结构，**两条路二选一**（均先轻定量诊断不盲加规则）：① 在现役 `5/10/20` 下检查为何 `Track2_b5_5` 的 `W1+ & Acc+`（`653t +0.4503R`）与 `Track1_B4_5` 可否做**结构减冗**（去掉重复高魔数字典、用纯低维条件复现其核心收益）；② 或者在 `CD2 L0_midslow`（`All_9TF +689.97R`）上探索原生不靠导数比的新特征（例如基于 `240m/1d/2d` 无退窗宏观波段与极简 `StepBE` 配合），而放弃 `SMA`-style 局部卡口。
