# 会话纪要：IM 15m 拖沓+细3浪危险K+MA20失速离场（Run 238）与 `ea12ae9f` 对账（2026-11-26）

## 1. 对话 `ea12ae9f-faa5-4570-9f96-f334cbd20d4a` 与当前 `v2` 上线对比结论
- **一致部分（100% 同源同数）**：`ea12ae9f` 执行了 `Run 233 / 234`（`Design_2025_2026 ONLY`, `Val_Look=0`）。其 `M1_GoldOnly_G8`（仅对 `Gold_Core_A_IT` 挂载 `G8_OppTB2_HTF_MA_W2`，`Tier_B` 零拦截）与本会话刚上线的 **`V1_Gold_HTF_OppTB2MA`**（`cand_scurve_evo2_*_v2`）规则完全一致：在 `Design_2025_2026` 同拦 `84` 笔（`WR 22.62%`, `-9.50R`, `H1 -6.29 / H2 -3.21`），`SplitBook_ShK1_Cap8` 同从 `+328.18R` 升至 `+361.34R (+33.16R)`。
- **两项核心差异**：
  1. `ea12ae9f` 的 `M5 / M7` 方案额外叠加了 `G4_S1_P2_VetoChopPB`（依赖 `60m MA100/175/300` 的 `big_ma_background/v2`），而本会话因 ZPJ 明确否决非样本推导的 `100/175/300`，彻底剥离 `G4`，仅保留纯 K 线几何 `V1`。
  2. `ea12ae9f` 停在样本内；本会话进一步完成了 `Run 237`（`2016..2024 Val_Pre2025` 闭卷 `PASS`，`SplitBook +103.52R -> +118.20R`，独立复验 `0.00R` 差），并将两套 `v2` 配方正式挂入预备役看板与 `v1` 并行前向对照。

## 2. `IM 15m` 实盘样本解剖（[`samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_tier_routed_exit/samples_pool.json)）
- **样本**：`live_KQ_i_CFFEX_IM_15m_1795689900_short`（`S-B1` / `S-B1_StepBE_W25`, `2026-11-26 10:45`, `Entry=5420.6, SL=5526.78, 1R=106.18`）；已追记入 `scurve_tier_routed_exit/samples_pool.json` `blocked_misses`。
- **关键节点**：① 进场后前 4 根反抽至 `5486.9`（`bh=4, 13:15, MAE=0.6244R, ut10` 转负）；② `13:15~14:15` 在 `5m` 走细 3 浪下探至 `5279.9`（`bh=8, MFE=+1.3251R < 1.40R` 未触保本），同步触发 `PDK(-1)`、`UF_S4(-1)`、`TB2_SweepReclaim(+1)`；③ `14:30 (bh=9)` 收阳 `5369.5` 令 `MA20` 斜率 `ut20` 由 `+0.9707 -> +0.6443 -> +0.3838` 急挫。原规则扛至 `11-27 10:30 (bh=15)` 打止损 **`-1.0038R`**；`X1c_Close`（`14:30` 收盘平）与 `X1r_Ratchet2B`（紧收 2 根高外 2t 于 `14:45` 出）分别救至 **`+0.4775R` / `+0.4737R`**（邻近 `V3_C8 1795691700` 亦由 `-1.0031R -> +0.1638R`）。

## 3. Run 238 全市场检验结果与裁决（[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_238_drag_dangerk_ma20_stall_exit_ag_explore/report.md)）
- **脚本与校验**：[`run238_drag_dangerk_ma20_stall_exit.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-26_238_drag_dangerk_ma20_stall_exit_ag_explore/run238_drag_dangerk_ma20_stall_exit.py)（`sha12=91af541a3b48`, `Design_2025_2026 ONLY`, `15×8`, `611,001b`, `Val_Look=0, MT4_Look=0`），P0 全过（`7/7` 冻结哈希、`core_v1 17/17`, `tbk 5/5`, `causal_diff=0`, `none_diff=0.0`, `mirror_diff_max=0.0` [1e9], `report_num_verify=True`, `169.17s`）。
- **核心数值（冻结 `cand_scurve_evo2_full_routed_v2` 底座）**：
  - `X0_Base`：Step 3A `+711.71R`，`Gold_Cap8 +268.42R`，`SplitBook_ShK1_Cap8 +349.32R (MaxDD 18.02%, Eq15 +77.17%)`。
  - `X1c_All` / `X1r_All`：Step 3A 分别净亏 **`-86.79R` (`Top5% 88.84%`) / `-62.14R` (`Top5% 93.81%`)**，`SplitBook_ShK1_Cap8` 跌至 **`+307.08R (-42.24R)` / `+310.32R (-39.00R)`**；`X2..X5` 消融进一步恶化（配对 `-103.74R ~ -193.76R`，`SplitBook_ShK1_Cap8 -51.68R ~ -149.22R`）。
  - **早退重接率（`X1c_All`）**：被提早切短的 `270` 笔（`Shared_K1`）中，仅 **`13/270 (4.8%, -2.13R)`** 在 `20` 根内触发 `Evo2` 同向再入场，`Shared_K1` 释槽仅补回 `78t (+18.74R)`，无法弥补早退切走大单的损失。
  - **分核分化**：`Gold_Core` 严禁挂载（`X1c_GoldOnly -98.23R` / `X1r_GoldOnly -73.77R`）；唯一局部正线索在 `Tier_B`（`X1r_TierBOnly` 配对 **`+11.63R`**, `H1 +5.51 / H2 +6.13, Top5% 100.00%`；`X1c_TierBOnly +11.44R`），但尚未单独运行 `SplitBook Cap8`。
- **裁决**：`Verdict_ExitFSM=FAIL`，`scurve_tier_routed_exit/v1.py` 维持冻结不改；关联档案：[`RUN_REGISTRY.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/RUN_REGISTRY.md)、[`FINDINGS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md) (`F-183`)、[`NOW.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)。
