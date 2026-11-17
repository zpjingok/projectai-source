# 2026-11-17 Session Log · antigravity（Run 122 · D-61 `Val_Pre2025` 一次性解锁结案）

- **状态**：已完成（`Val_Look_Count: 0 -> 1`，`MT4_Look_Count = 0`，D-61 正式结案）。
- **核心执行与校对**：
  1. 对未改动的冻结脚本 [run115_d61_backtest_engine_v2.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/run115_d61_backtest_engine_v2.py)（`0d94ec7c81cd`）传入 `--unlock-val-token 0d94ec7c81cd` 完成一次性全量解锁运行（耗时 `1193.25s`，评估 `Val_Pre2025` `22,824` 笔交易），逐字节拷贝 JSON 至 [results_val_unlocked.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity/results_val_unlocked.json)（`adb0cce393ea`）。
  2. 新建 [build_report_run122_val_unlocked.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity/build_report_run122_val_unlocked.py) 并输出 [report.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity/report.md)（`c3b8c5a131ee`）：Run 115 原 5 文件 `5/5` 哈希未改、`20` 项依赖 `20/20` 通过、设计段 `Design_2025_2026_30m_1d` `9` 变体复现 `0` 差、篡改 `0/200`、截断 `0` 差，并完整呈现 Claude Run 120 提出的 5 项非阻塞展示细节。
- **关键结果（`Val_Pre2025 30m~1d`）**：
  1. `Gated_Random_XCH3_Baseline`（`3,395` 笔 × `200` seeds）：均值 **`+0.1871R`**（P50 `+0.1864R`, `z_vs_zero = +5.14`）。
  2. $m=3$ Holm 主判准：
     - `E2_V2_Main`：`93` 笔 / `89` 事件，扣 2t **`+0.4561R`**（`+42.42R`, 回撤 `16.38R`, `OPP -0.1502R`）vs `+0.1893R`, `z = +0.758` → **`INSUFFICIENT_POWER`**（其中 `L2_BgOnly_2L3L` `55` 笔 `+44.90R`, 回撤仅 `9.97R`, `EqDD=+73.78R`）；
     - `E1_SoftScore`：`2,083` 事件 `+0.1445R` vs `+0.1350R`, `z = +0.163` → **`FAIL`**；
     - `E5b_H25_WithM6`：`1,951` 事件 `+0.1740R` vs `+0.1864R`, `z = -0.218` → **`FAIL`**（`E5a`、`E5c`、`E0` 同 `FAIL`；`E6 +M6` 检验段 `z=-0.16` 亦 `FAIL`）。
  3. 组 B/C：`B1`（`H-29` `S2` 同分母 `z=+1.32 < 2.0`，且小周期 `S1=-0.0055R` 远劣 `S0>=14t +0.0554R`）**`FAIL`**；`B2` `L3_SafePyramid` 加仓在 `E5b`（`EqDD=+662.23<+711.26`）与 `E2`（`ΔR=-0.8933, z=-1.09`）**`FAIL`**；组 C 所有 `6` 个早退/`X0` 均劣于因果 `XCH3`（仅 `XS_FastAbort_Idea20_ArcNoResp` `15` 笔 `+0.4522R, z=+1.92` 记 `INSUFFICIENT_N`）。
  4. §1.2 短段固定离场 56 触发格：**`0 / 56`** 触发（全部“先放着”，最高 `E2 Mid_Val Hit_T2.0_S1.0` `58` 事件 `E_2t=+0.2989 ATR, z=+1.77`），不立 `H-30`。
- **更新记录**：已更新 [RUN_REGISTRY.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/RUN_REGISTRY.md) 第 122 行、[hypotheses.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/hypotheses.json)（`H-25` 与 `H-29` 标为 `falsified` 并记 `Val_Look_Count=1`）、[FINDINGS.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md) `F-56`、[NOW.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)。
- **下一步**：呈交 `E2_V2_Main`（全量 / 仅 `2L+3L`）与 Run 121 日内 `3m~30m`（`B1/B3`）对比清单，请 ZPJ 决定是否接入独立前向影子纸面账本（不动 `Run 48` 实盘与 `Cap-7`）。
