# 2026-11-24 · Run 191 / 195 / MT4-008 全链路复验、`Run 196` 独立 `v2` 发布与 `Run 197` 3 种新一代纯 OHLC S 弯算子首轮盲测

> 仅记录已核实结论、锁定决定、关键数值、文件路径与下一步；作废或证伪路线明确标明。

## 1. 全链路独立复验结论（`PASS`）与发现的 3 处隐患
- **复验对象（均 `PASS`，数字由独立脚本 + `verify_report_numbers_in_json` 复算核实，MT4 硬锁停留在 `2024-12-31`，`H1/H2/C2~C5 Look_Count=0`）**：
  - `Run 191` [`scurve_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore/scurve_dual_track_engine.py) (`sha12=79686f491857`)
  - `Run 195` [`d75_continuous_bar_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore/d75_continuous_bar_engine.py) (`sha12=3cb1f196ba37`) + [`run195_d75_continuous_bar_ablation_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore/run195_d75_continuous_bar_ablation_explore.py) (`sha12=46a6ba3a4be8`)：`Base` vs Run 191 `48` 单元 `dN=0/dR=0.0000R`；国内 `92` 处 `max_gap` 切段与 `CZCE.OI / SHFE.ru / GFEX.lc` 差异单全部属实。
  - `MT4-008` [`mt4_008_d75_continuous_bar_ablation.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/mt4_runs/2026-11-24_MT4-008_d75_continuous_bar_no_maxgap_h3_c1_ag/mt4_008_d75_continuous_bar_ablation.py) (`sha12=9964cc840430`)：`Base` vs `MT4-007` `840` 单元 `dN=0/dR=0.0000R`；全 18 单元仅 `USDCNH 15m bar_idx=9037` (`12.7396d`) `1` 处切段，`[9037..9095]` 双方零原始信号故全 `21` 规格 `dN=0, dR=0.0000R`。
- **代码审计查出的 3 处隐患（均已在独立 `Run 196 v2` 封堵，Run 191 原目录只读未改）**：
  1. `B1 _eval_single_ma_steady_pure` 段边界 `j=g+13` 窗口撞入 `ma=NaN` 时 `argmax` 返回 `0`、`keep_ratio=nan` 绕过 `stall_after_peak`（合成测试验证 `passed=True`）。
  2. `Track2 _t2_eval_pair_*` 与 `_t2_eval_mid_slow_carrier` 均未强制锁定同连续段（`seg[j] - seg[lo] == j - lo`），可能跨 `dt<=0` 边界吞 `NaN`。
  3. Run 191 `_T1_CFG["gold6"]["max_vr"] = -0.012` 使 `AP1` `if vr > 0.0 and vfn < 0.55` 成不可达死代码；`_TIER_CFG` 等多组字典未读取。

## 2. `Run 196` 决定：发布独立 `v2` 连续棒序双轨引擎（`D-75` + 段边界加固）
- **产物目录**：[`e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/report.md)
  - 核心引擎：[`scurve_dual_track_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py)（`version=2.0.0-d75`, `sha12=ab137549843c`, 仅 `stdlib+numpy`）
  - 核验脚本：[`run196_scurve_dual_track_engine_v2_verify.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/run196_scurve_dual_track_engine_v2_verify.py)（`sha12=e0443043cbf3`）
- **关键核验结果（`Design_2025_2026 ONLY` `614,406` K，`Val_Look=0, MT4_Look=0`）**：
  - `P0`：AST 零跨目录引用 `True`；合成 `dt<=0 NaN` 测试已正确阻断（`passed=False, reason=stall_after_peak(keep=0.02)`）；`SMA` vs `data_adapter/core_v1` 差 `2.9e-11`（`0.000000` `< 0.000001`）、`ATR14` 差 `0.000000`；`36` 切点截断 `0/211`；`4` 镜像 `0/123`；`core_v1 17/17 OK`；`report_num_verify=True`。
  - 对账：标尺 1 与标尺 2 全 `60` 单元相对 `Run 195 Cont_NoMaxGap` 绝对 `0` 差（`dN=0`, `max_abs_r_diff=0.0000R`）。代表指标：`5/10/20 Track1_B4 Focus` `949t +417.75R/+0.4402R (Eq15 +91.11%)`、`Track2_b5 Macro` `71t +55.51R`、`10/20/35 Combo_Base Focus` `1008t +276.07R/+0.2739R (Eq15 +57.46%)`。

## 3. `Run 197` 第一性原理 3 种纯 OHLC 算子首轮盲测结论（`Design_2025_2026 ONLY`）
- **产物目录**：[`e08_backtest/runs/2026-11-24_197_pure_ohlc_3formulations_scurve_ag_explore/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_197_pure_ohlc_3formulations_scurve_ag_explore/report.md)
  - 算子模块：[`nextgen_scurve_formulations.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_197_pure_ohlc_3formulations_scurve_ag_explore/nextgen_scurve_formulations.py)（`sha12=1923aaec550c`, `version=1.0.0-nextgen`）
  - 基准脚本：[`run197_pure_ohlc_3formulations_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_197_pure_ohlc_3formulations_scurve_ag_explore/run197_pure_ohlc_3formulations_explore.py)（`sha12=5807474c594e`, `200.43s`）
  - `P0` 全过：`24` 截断（含春节断档）`0/3887`、`4` 镜像 `0/2334`、`core_v1 17/17 OK`、`report_num_verify=True`、`D-74` 首版未调参、`Val_Look=0, MT4_Look=0`。
- **裁决（明确区分废弃 vs 保留）**：
  1. **整包替代 `V2` -> 否定/不替代**：
     - `F1 (CD2-Spiral)` / `F2 (CS-Energy)` / `F3 (LogScale-Field)` 在 `Focus_5m_120m Wait3R` 虽均赚正总 `R` 且 `H1/H2` 双正（`F1_5 +529.12R`, `F2_5 +482.01R`, `F3_Fast +496.93R`, `F3_MidSlow +491.13R`, `F3_Unified +589.95R`, `F1_10 +169.53R`, `F2_10 +140.89R`），但放量至 `2,920~10,708` 笔导致单笔期望仅 `+0.0222~+0.0813R`（`V2` 为 `+0.2604~+0.4402R`）、`DD 118.7~438.4R`、`Eq15%` 跌至 `+4.72~+23.52%`（`V2` `+32.91~+91.11%`），`SharedK1` 明显劣化。
     - 与同尺度 `V2_Combo` 在 `±2` 根内仅 `3.7%~10.7%` 重合；**`F1_CD2_Spiral_10` 独立新增 `7,265` 笔净亏 `-36.54R (-0.0050R)` 证伪**。
  2. **`Omega`（`CD2` 相平面角效率）-> 证伪淘汰**：
     - `F1_5_Diag (12196t)` 与 `F1_10_Diag (8557t)` 上 Spearman `rho(R)` 为 `-0.0250` 与 `-0.0326`，`Q5-Q1` 为 `-0.0452R` 与 `-0.0173R`。淘汰 `Omega`。
  3. **`Pi = P1/P2`（一阶冲量/二阶耗散功率比）在 `V2` 快尺度 `5/10/20` -> 强正交有效线索（想法池 `#62a`）**：
     - **`V2_Combo_5` (`1598t`)**：`Q1 (Pi=0.0, 320t)` 胜率仅 `21.88%`、净亏 **`-32.11R (-0.1003R)`**，而 `Q5 (Pi >= 1.3294, 319t)` 净赚 **`+160.44R (+0.5029R)`**（`Q5-Q1 = +0.6032R`）。
     - **`V2_Track1_B4_5` (`949t`)**：`rho(R)=+0.0652, rho(WR)=+0.0909`，`Q1(Pi=0.0) +0.1439R` vs `Q5(Pi>=1.1818) +0.9168R (+173.28R, 36.5% WR)`（`Q5-Q1 = +0.7729R`；`All_9TF +0.8489R`）。
  4. **`F3_LogScale_MidSlow` & `F2_10 ∩ V2_10` -> 备用探索线索（想法池 `#62b`）**：`F2_10 ∩ V2_Combo_10`（`129t`）均值 `+0.9127R`（`All_9TF +1.0624R`）；`F3_MidSlow` 不靠 `SMA` 退窗在 `All_9TF` `V2` 外追加 `+559.88R (+0.0647R)`，可研究提纯结构而非宽放。

## 4. 下一步明确动作
1. 若 ZPJ 确认将 `Run 196` `scurve_dual_track_engine_v2.py` 冻结为新底座，再决定是否接入预备役或做后续测试（保持 Run 191 只读、不碰 `Val_Pre2025` / MT4 `C2~C5`）。
2. 下轮纯探索候选（待 ZPJ 点头开新 Run）：基于 `#62a` 在 `Design_2025_2026` 对 `V2 5/10/20` 做“剔除 `Pi==0`（一阶净收盘 `W1 <= 0`）”单变量消融（1 个布尔零小数开关）。
