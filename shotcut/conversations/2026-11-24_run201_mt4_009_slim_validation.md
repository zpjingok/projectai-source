# 会话记录 · 2026-11-24 `Run 201` 冻结与 `MT4-009` 零调参跨市场验证（`V2.1 Slim`: `NoAll12Dup + NoMPolyPit`）

## 1. 最终裁决与Locked Decisions
- **执行路线**：执行用户拍板的 **Option A**（`NoAll12Dup + NoMPolyPit` + 死 `AP1` 清理，零新参数、零调参），严格按 `D-61 / D-69 / D-75` 先冻结引擎再送外盘 `H3 + C1` 验证。
- **最终结论**：**`FAIL_OVERFIT_REVERT_TO_V2`（未通过跨市场准入，不替换 `V2`）**。
  - 在国内 `Design_2025_2026` 看起来全面变好的 `NoMPolyPit`（删二次 `polyfit r2>=0.958`、`am_cv` 与 `v_pit` 循环），零调参跑外盘黄金+原油（`H3+C1`）时，在主推主力标尺 **`XAU_OIL|All6TF` `Track1_B4_5_U2_StepBE`** 上出现明显退化（事前 `5` 项准则仅过 `2/5`）。
  - **两版引擎均仍保持未确认底座状态**：`Run 196 V2` 与 `Run 201 V2.1 Slim` 均**未接入 `live_monitor/`**，线上现役维持 `Run 48` 不动。
  - **未触碰任何禁区**：国内 `Val_Pre2025`（`2016~2024`）**`Val_Look = 0`**；MT4 `H1/H2/C2~C5` **`Look_Count = 0`**；仅复用已开启 `H3 + C1`（`Look_Count: 8 -> 9`）。

## 2. 冻结产物、SHA256 与文件地图
- **Run 201（国内 `Design_2025_2026 ONLY`, `15×9 = 614,406` K）**：
  - 冻结引擎：[`scurve_dual_track_engine_v2_1_slim.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_201_v2_1_slim_nodup_nopoly_freeze_ag_explore/scurve_dual_track_engine_v2_1_slim.py)（`sha12=b78b1f56f587`, `sha256=b78b1f56f587a761ac7acdd3b6fa42220f425ad9f7ad24b5017b524cae198bcf`, `1436` 行较 `V2 1632` 行 `-12.0%`, Track 1 `695 -> 529` 行 `-23.9%`, 独参 `80 -> 63` `-21.3%`）。
  - 报告与结果：[`Run 201 report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_201_v2_1_slim_nodup_nopoly_freeze_ag_explore/report.md)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_201_v2_1_slim_nodup_nopoly_freeze_ag_explore/results.json)、[`samples_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_201_v2_1_slim_nodup_nopoly_freeze_ag_explore/samples_manifest.json)。
- **对照基准 `Run 196 V2`**：
  - [`scurve_dual_track_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py)（`sha12=ab137549843c`, `sha256=ab137549843ce26227f9d95628a2e6d11f4048a2ccfc45c5048238b3374128e1`, `1632` 行）。
- **MT4-009（`H3 + C1` 零调参跨市场对比）**：
  - 事前方案：[`PLAN.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/mt4_runs/2026-11-24_MT4-009_v2_1_slim_nodup_nopoly_h3_c1_ag/PLAN.md)
  - 验算脚本：[`mt4_009_v2_1_slim_validation.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/mt4_runs/2026-11-24_MT4-009_v2_1_slim_nodup_nopoly_h3_c1_ag/mt4_009_v2_1_slim_validation.py)（`sha12=af32d4671c0c`）
  - 报告与数据：[`MT4-009 report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/mt4_runs/2026-11-24_MT4-009_v2_1_slim_nodup_nopoly_h3_c1_ag/report.md)、[`results_mt4_009.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/mt4_runs/2026-11-24_MT4-009_v2_1_slim_nodup_nopoly_h3_c1_ag/results_mt4_009.json)、`trades_mt4_009.jsonl.gz`（`4315` 条）。

## 3. 核心实测数字
### 国内 `Design_2025_2026`（`Run 201`: `V2.1 Slim` vs `V2_Base`）
- `Track2_b5`：`135` 格 **绝对 `0` 差**。
- `5/10/20 Track1_B4`：`IndepTF Focus 949t +417.75R -> 1072t +422.58R (+4.83R)`（`DD 36.51->35.94R`, `Eq15 +91.11%->+93.61%`, `StepBE +375.53->+378.37R`, `All9 +431.50->+435.65R`）；`SharedK1 Focus 831t +296.68R -> 912t +310.48R (+13.80R, Eq15 +68.94%->+72.90%)`。
- `5/10/20 Combo_Base`：`IndepTF Focus 1598t +434.70R -> 1698t +447.77R (+13.06R)`；`SharedK1 Focus 1283t +297.57R -> 1343t +322.13R (+24.55R, DD 54.18->45.93R, Eq15 +43.73%->+55.85%)`（去单笔最大 `+12.23R` 后双模式仍净正）。
- `10/20/35`：`Track1_B4 Focus +121.62R -> +110.32R (-11.31R)`，`Combo Focus +276.07 -> +265.74 (-10.33R)`，`Combo SharedK1 +203.04 -> +203.98 (+0.93R)`。

### MT4 `H3 + C1`（`MT4-009`: `V2.1 Slim` vs `V2_Base`）
- `Track2_b5`：全 `18` 格 **绝对 `0` 差**；`v2_base` 与 `MT4-008 Cont_NoMaxGap` `2520` 段 **绝对 `0` 差**。
- **主标尺 `XAU_OIL|All6TF` `Track1_B4_5_U2_StepBE`（`5` 条准入过 `2` 条：`C2/C3 PASS`, `C1/C4/C5 FAIL`）**：
  - `IndepTF`：`220t +34.48R (Harsh +24.27R, DD 8.72%, H3 +20.8 / C1 +13.7)` -> `240t +22.51R (Harsh +11.52R, DD 13.02%, H3 +21.2 / C1 +1.3)`，**`-11.96R`**（`+21/-1` 笔）。
  - `SharedK1`：`207t +36.82R (Harsh +27.28R, DD 7.61%, H3 +19.2 / C1 +17.6)` -> `223t +23.10R (Harsh +12.91R, DD 12.16%, H3 +19.6 / C1 +3.5)`，**`-13.72R`**（`XAUUSD 151t +16.26R [-11.97R]`、`OILUSD 72t +6.84R [-1.76R]`）。
  - **原因**：`NoMPolyPit` 释放的 `21` 笔外盘高频单中 **`14` 笔止损 `-0.38R ~ -1.11R`**（主要集中于 `2024 H2` 的 `5m/15m/30m`），且 `SharedK1` 中新增 `XAUUSD 15m 2024-11-01 17:00 (+0.12R)` 占位挤掉 `240m 16:00 (+1.49R)`、新增 `XAUUSD 30m 2023-09-11 19:30 (+3.59R)` 挤掉 `2023-09-12 11:00 (+2.64R)`。
- **尺度/离场裂解副发现**：
  - `5/10/20 Stop8t_Wait3R` 反而改善：`Track1 +7.28R Indep / +7.73R SharedK1`，`Combo +10.35R Indep`（但 `StepBE` 全线退化：`Combo_Base_5_Stop8t_StepBE SharedK1 +24.86 -> +5.94R`）。
  - `10/20/35` 金油 `Track1_B4` 大反转：`Track1_B4_10_Stop8t_Wait3R` **`+36.49R`**（`Indep -21.53 -> +14.96R`, `SharedK1 -14.00 -> +22.49R [Harsh +13.37R, DD 7.15%]`）；但因 `Track2_b5_10` 仍大亏（`-29.25 ~ -49.81R`），`Combo_Base_10` 仍整体负收益。

## 4. 独立复验记录
- 由全新上下文 `self` 子代理完成只读复验，结论 **`PASS`**：
  - 核实 `live_monitor/` `0` 改动、`core_v1 FROZEN.sha256` `11/11 OK`、`core_v1` `17/17 OK`、`Run 191..200` 与 `MT4-001..008` 无改动、`H1/H2/C2~C5 Look_Count=0`、`Val_Look=0`、`4315` 条与 `7725` 条 diff 全在 `2023-01-01~2024-12-31`、`diff -u` 零隐蔽改动、`.tmp/` 独立重算全匹配、`verify_report_numbers_in_json` 两份报告均为 `(True, [])`、`.tmp/` 已清理。

## 5. 下一步可选动作（由 ZPJ 决定）
1. 保持现状：**拒用 `V2.1 Slim`（弃用全删 `NoMPolyPit`），保留 `NoAll12Dup` 极微无损清理或直接维持 `Run 196 V2`（两者均未接入实盘）**；
2. 若需进一步看更小粒度对照：**仅剥离 `NoAll12Dup` 而不删 `MPolyPit`**，或转回第一性原理新分支研究（如大周期 `Track1_10/20/35` 为何受 `MPolyPit` 误杀 vs `5/10/20 C1` 震荡期需高频过滤）。
