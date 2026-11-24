# 2026-11-24 · Run 198 想法池 `#62a`（`V2 5/10/20` 剔除一阶空波 `Pi==0 / W1<=0`）单变量消融

> 只记录真实结论、锁定规则、关键数字、文件路径与下一步；作废路线明确标明。

## 1. 锁定状态与试验设定
- **底座边界（ZPJ 2026-11-24 明确要求先不确认底座）**：[`scurve_dual_track_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py)（`sha12=ab137549843c`）**暂不确认为正式主干底座**；Run 198 仅只读导入其 `D-75` 连续棒序函数作为实验输入，Run 191 / 195 / 196 / 197 / `live_monitor/` / `Val_Pre2025` / MT4 `C2~C5` 均未触碰（`Val_Look=0, MT4_Look=0`）。
- **实验产出**：
  - 消融模块：[`w1_pi0_ablation_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_198_v2_fast5_w1_pi0_ablation_ag_explore/w1_pi0_ablation_engine.py)（`sha12=1839f59ddaf4`）
  - 核验脚本与报告：[`run198_v2_fast5_w1_pi0_ablation_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_198_v2_fast5_w1_pi0_ablation_ag_explore/run198_v2_fast5_w1_pi0_ablation_explore.py)（`sha12=1841d51c04ca`）、[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_198_v2_fast5_w1_pi0_ablation_ag_explore/report.md)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_198_v2_fast5_w1_pi0_ablation_ag_explore/results.json)、[`samples_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_198_v2_fast5_w1_pi0_ablation_ag_explore/samples_manifest.json)
- **P0 与零误差对账**：无 `max_gap`/日历参数；`Base` 扫描 vs `Run 196` diff `0`；`24` 截断 `0/653`；`4` 镜像 `0/370`；`core_v1 17/17 OK`；`Base` 全 `60` 单元回测与 `Run 196` `dN=0, dR=0.0000R`；`report_num_verify=True`。

## 2. 四项变体实测结果与作废判据（预登记总判 **`KEEP_BASE 0/20`**）
1. **作废路线 A · `W1_HighLow_InScan`（高低极值推进）-> 彻底否决**：
   - 因 `t0` 针尖影线经常高于后续 `S1` 高低点，误杀 `Track1_B4_5` `238` 笔均 **`+0.8071R`** 赢家，致 `Track1_B4_5` 暴跌 **`-193.15R`**、`Track2_b5_5 -101.14R`、`Combo_Both -169.42R`。
2. **作废路线 B · `Pi_Ge1_InScan`（整数 `P1 >= P2`）-> 过严淘汰**：
   - 在 `Base` 上砍掉 `70%` 以上样本，击穿标尺 1（`Gold6 6->2`, `All12 12->5`, `14Q good 48->9`），`Track1_B4_5 -234.40R`、`Combo_Both -167.39R`、`10/20/35 Combo_Both -221.22R`。
3. **作废路线 C · `W1_Close` 用于全轨或 `Track1_B4` 或 `10/20/35` -> 否决**：
   - **标尺 1 击穿**：在 `10/20/35` 丢掉 `Gold6` 核心 **`S-0622`**（`6->5`）与 **`S-0476`**（`12->10`），`14Q good 48->44`（多误杀 `R185_STUN_5_10_20_01` 等 `4` 张）、`bad 7->5`。（注：`5/10/20` 核心 **`S-0005`** 为 `w1_close=2115.0, pi_val=5.3544` 通过）。
   - **`Track1_B4_5` 净亏**：被拦 `253` 笔（`26.7%`）仍净赚 `+20.48R (1t) / +9.11R (2t)`（`H1_2025 +32.80R`, `30m` 单周期净丢 `-34.95R`），致 `Track1_B4_5` `Focus -9.11R`、`StepBE -29.24R`、`All_9TF -5.62R`、`SharedK1 -58.12R`（`+296.68 -> +238.56R`），仅靠删减将 `Eq15%` 推至 `+133.19%`。
   - **`10/20/35` 全线负增**：`Track1 -10.72R`、`Track2 -6.09R`、`Combo_Both -18.77R`、`Combo_T2Only -5.97R`。
   - **`W1_Close_InScan` == `W1_Close_WavePost`**：所有数字全同（`WaveRetrigger = 0`），说明假一阶波在同起点不延迟重发。
4. **仅存局部正交观察线索（未达全域准入）：`5/10/20 Track2_b5`（`W1_Close` & `Combo_T2Only`）**：
   - `Track2_b5_5` 被 `W1_Close` 拦掉的 `177` 笔（`17.5%`）在 `H1/H2` 双年净亏 **`-22.56R (1t) / -30.34R (2t, -0.1714R/t)`**；剔除后 `Track2_b5_5` `Focus +29.30R`（`+283.86 -> +313.16R`, `DD 38.73 -> 34.42R`, `Eq15 +58.35 -> +72.44%`, `H1 +8.70 / H2 +20.60`, `SharedK1 +28.79R`），且 **`Combo_T2Only` `Focus +27.08R`**（`StepBE +33.12R`, `DD 46.17 -> 43.87R`, `Eq15 +74.97 -> +83.81%`, `SharedK1 +34.85R`）。
   - **副作用/短板**：`Track2_b5_5` 在 `240m` 单个大周期被误砍 `-22.08R`（致 `All_9TF` 仅 `+9.41R` / `Combo_T2Only +9.44R`），且仍受 `10/20/35` `S-0622/S-0476` 击穿限制——若未来仅针对 `5/10/20 Focus Track2` 做局部规则须防过度特例化（宪法禁止缝合怪补丁）。

## 3. 下一步明确选项（待 ZPJ 拍板）
1. `#62a` 作为全引擎规则已证伪归档（不修改任何引擎）；
2. 若想找下一条通用物理/几何线索，推荐先定“为什么 `Track2_b5_5` 会放进一阶无推进空波而 `Track1_B4_5` 却能在无收盘推进时靠均线加速度赢钱”，或转向 `Run 197` `#62b`（无退窗 `CD2 / F3_LogScale_MidSlow` 结构提纯），或先确认 Run 196 `D-75` 连续棒序底座的工程路线。
