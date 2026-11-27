# 2026-11-26 会话纪要：`ma2035_wedge_pullback` v2 状态机进化（19 样本）与 S-Curve 协同 / 独立入场实证（`Run 235`）

## 核心决定与工作规则
- **数据纪律**：仅使用 `Design_2025_2026`（`2025-01-01T00:00:00+08:00 .. 2026-11-20T02:00:00+08:00`），`Val_Look=0, MT4_Look=0`。`MT4`（`S-0665`, `S-0751`）与截点后样本仅作第 1 阶机制核查，不混入回测。
- **冻结保护**：零改动 `quant_lib/entries/ma2035_wedge_pullback/v1.py`（`620b82b54510`）、`Run 196 V2`、`scurve_evolved_v2.py`（`9ce5cabe2cfb`）、`scurve_tier_routed_exit/v1.py`（`08d62ae63ccb`）与 `live_monitor/`。
- **工程避坑（macOS 多进程 & 报告校验）**：
  - `Run 235` 修复了先 `run_p0_checks()` + `spawn` vs `fork` 死锁问题：含 Accelerate/vecLib 的 worker 必须用 `mp.get_context("spawn").Pool(...)` 并设单线程 BLAS 环境变量。
  - 并发会话已占用 `Run 234` / `F-179`，本研究顺延定号为 `Run 235` / `F-180`。

## 交付文件与校验（`p0_all_pass=True`, `report_num_verify=True`）
- 模块源码：[`quant_lib/entries/ma2035_wedge_pullback/v2.py`](../../quant_lib/entries/ma2035_wedge_pullback/v2.py)（`sha12=a4eb556be7f7`）
- 模块单测：[`quant_lib/entries/ma2035_wedge_pullback/test_v2.py`](../../quant_lib/entries/ma2035_wedge_pullback/test_v2.py)（`test_v2 4/4 OK`、`test_v1 4/4 OK`、`core_v1 17/17 OK`）
- 公式文档 & 样本池：[`FORMULA.md`](../../quant_lib/entries/ma2035_wedge_pullback/FORMULA.md)、[`samples_pool.json`](../../quant_lib/entries/ma2035_wedge_pullback/samples_pool.json)（收录全 19 例 `STR-V2-0012` 样本）
- 回测脚本 & 报告：[`run235_ma2035_wedge_v2_scurve_synergy.py`](../../quant_lib/backtests/2026-11-26_235_ma2035_wedge_v2_scurve_synergy_ag_explore/run235_ma2035_wedge_v2_scurve_synergy.py)、[`report.md`](../../quant_lib/backtests/2026-11-26_235_ma2035_wedge_v2_scurve_synergy_ag_explore/report.md)、[`results.json`](../../quant_lib/backtests/2026-11-26_235_ma2035_wedge_v2_scurve_synergy_ag_explore/results.json)、[`samples_manifest.json`](../../quant_lib/backtests/2026-11-26_235_ma2035_wedge_v2_scurve_synergy_ag_explore/samples_manifest.json)
- 台账更新：[`FINDINGS.md`](../../knowledge/FINDINGS.md)（`F-180`）、[`RUN_REGISTRY.md`](../../e08_backtest/runs/RUN_REGISTRY.md)（`Run 235`）、[`STRATEGY_ROSTER.md`](../../knowledge/STRATEGY_ROSTER.md)、[`quant_lib/INDEX.md`](../../quant_lib/INDEX.md)、[`NOW.md`](../../NOW.md)

## 关键数值结果与裁决（`H1=FAIL · H2=PASS · H3=FAIL`）
1. **19 样本覆盖**：`v1_W2=16/19` → `V2A_ImpulseRearm_DualJaw=17/19`（新增救回 `STR-V2-0012/S-0494`、`STR-V2-0012/S-0604`）、`V2B_Rearm_DirCandleHold=15/19`（精准 `dj=0` 锁定 `STR-V2-0012/S-0744`，但略过 `STR-V2-0012/S-0731`/`STR-V2-0012/S-0735`）、`V2C_Rearm_SmoothPinch=18/19`。
2. **Track I（独立入场 & 状态机进化，`H1=FAIL`）**：
   - `All_9TF` 上 `V2A`/`V2B` 因 `Wave>=2` 重上膛（`V2A Wave>=2 1722t -21.29R`）及 `2026 H2` 下跌，不敌 `v1_AllowRepeat StepBE`（`+233.61R, H1 +173.69 / H2 +59.92, ΔRS=+0.0389, 18/20`）；`V2C` 过宽（`All_9TF StepBE ΔRS=-0.0296`）确认作废/弃用。
   - 分周期：`5m` 裸跑全线负期望（`-90.58R ~ -138.71R`）；`Swing_60m_1d V2B StepBE +211.41R (+0.1947R/t, PF 1.31)`（非 `Evo2` 独立 `1056t +178.12R`）、`Macro_240m_2d V2B Wait3R_No48 +104.64R (+0.3764R/t, ΔRS=+0.2058, 20/20)` / `Wait3R_SD2 ShK1 +103.35R (Eq15 +58.12%)`、`3m diag V2B Wait3R_SD2 +190.32R (ΔRS=+0.1666)` 显著为正。
3. **Track II（特定行情背景 × `S-Curve` 协同，`H2=PASS`）**：
   - `5m..60m` 过滤降损：`M1_S1_NoChopPB` 拦截 `925t -77.46R`（`V2B All_9TF StepBE +305.27R`, 回撤 `223.81->124.14R`）；`M4c_SFSM35_Impulse` 在 `5m..60m` `V2A Wait3R_SD2` 拦 `1627t -196.00R`；`M5_Combo_S1_SCStack` 将 `V2B All_9TF StepBE Eq15%` 由 `+8.10%` 推至 `+41.51%`（流式 `+39.86%`）。`M4b_PostSCurveRelay`（`Evo2` 后接 `Wedge`）证伪（`-5.59R / -20.12R`）。
   - `M4a_CoTrigger_Evo2` 共振增强：`V2B Swing_60m_1d` 同点 `2` 棒共振 `37~38` 笔 **`WR 50.0~51.4% / +1.06~+1.12R/t / PF 3.14~3.42`**（`V2A Wait3R_SD2` `41t WR 48.8% / +1.1979R/t`）；对 `Evo2` 仅 `Tier_B` 胜率升 `40.5%->50.0%`（`46t +0.2577R/t`）。
4. **Track III（并入 `Evo2 Cap_FreeBE=8`，`H3=FAIL`）**：
   - 第 3 账本抢占坑位导致 `Evo2_G4` 从 `+343.08R (Eq15 +83.66%)` 暴跌至 `+139.26R ~ +238.71R`。仅 `P1b_G4_ResonanceBoost_Both` 微增 `+9.58R (+352.66R, Eq15 +82.77%)`。

## 下一步可选项（待 ZPJ 决策）
1. 保持 `v1/v2` 在库内冻结暂存，继续累积 `STR-V2-0012` 新样本（重点看 `5m~15m` 为什么在 `S1` 震荡段失效）或把 **`60m..1d`（`M2` 或原版 `StepBE`）+ `3m` 诊断轨** 独立组装入 `D-73` 孵化器前向观察；
2. 仅用 `M4a` 共振为 `Evo2` 做事件增强标签（`P1b` 共振升仓思路）待入闭卷验证。
