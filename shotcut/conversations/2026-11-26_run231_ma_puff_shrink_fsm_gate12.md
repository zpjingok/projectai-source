# 会话纪要：烧碱多周期末端 `MA5-10` 呼吸囊缩口状态机研究与条件挂起（`Run 231` · `2026-11-26`）

## 1. 锁定结论与决策
- **归档状态**：[`ma_puff_shrink_fsm/v1.py`](../../quant_lib/regimes/ma_puff_shrink_fsm/v1.py)（`sha12=94bc5cd59cef`）经 [`Run 231`](../../quant_lib/backtests/2026-11-26_231_ma_puff_shrink_fsm_gate12_ag_explore/report.md)（`D-78` Gate 1+2 零回测体检）及 `5-10 × 10-20` 跨尺度交叉体检后，**由 ZPJ 拍板归入 [`D-77`](../../knowledge/DECISIONS.md#L29-L34) 条件挂起池（`D77_CONDITIONAL_SUSPEND`）——不进 Gate 3，不接入预备役或 `Gold_Core_A_IT` 主入场，不继续堆叠过滤补丁**。
- **合规边界**：`Design_2025_2026 ONLY`（`1735689600..1795140000`，`15×10` `758,049` 棒），**`Val_Look=0, MT4_Look=0`**，零交易回测、零改动冻结底座与 `live_monitor/`。

## 2. 起点案例与同源归因
1. **`inc:cand_scurve_evo2_gold_ait_5m_2d:KQ.i@CZCE.SH:10m:1795615200:long`**（`2026-11-25 14:00`, `10_20_35`, `Tier_C_IT`, `stop=20t`, `net_2t_r=-1.10R`）：
   - `MA5-MA10` 呼吸囊连续 3 浪缩口：`+8.70 (+1.504 ATR)` → `+5.80 (+1.002 ATR)` → `+4.20 (+0.576 ATR)`；`MA10-MA20` 同步缩（`2.092A → 1.125A → 0.714A`），伴随 `K0_CHOP_OVERLAP`（6 根）。
2. **`inc:cand_scurve_evo2_gold_ait_5m_2d:KQ.i@CZCE.SH:15m:1795605300:long`**（`2026-11-24 14:00 ~ 2026-11-25 11:15`, `5_10_20`, `Tier_C_IT`, `stop=19t`, `net_2t_r=-1.1053R`）：
   - 窗内 `MA5-MA10` 2 浪缩口：`+12.30 (+1.625 ATR)` → `+6.60 (+0.933 ATR)`（`11:15` 缩至 `+4.60 / +0.570 ATR`）。同波早期 `11-24 13:45` `Tier_B/V2` 赚 `+4.0584R / +3.7078R`。
- **样本资产已永久追记**：[`in_trend_s_fsm/samples_pool.json`](../../quant_lib/regimes/in_trend_s_fsm/samples_pool.json)、[`entries/s_curve/samples_pool.json`](../../quant_lib/entries/s_curve/samples_pool.json)、[`ma_puff_shrink_fsm/samples_pool.json`](../../quant_lib/regimes/ma_puff_shrink_fsm/samples_pool.json)。

## 3. 关键量化事实与数字（20 根裸价 `ret20_mean`）
- **对账基准（`reconcile_ok=True`, `report_num_verify=True`）**：`Gold_Core_A_IT N=1,797 (+0.5227)`、`Tier_A N=1,513 (+0.5127)`、`Tier_C_IT N=284 (+0.5755)`、`All_9TF (5m..2d) N=1,523 (+0.5851)`。
- **Gate 1（`5/5 PASS`）**：`SH 10m 14:00` → `PS4_MULTI_SHRINK / PB3_WEDGE_CHOP_EXHAUST`；`SH 15m 11:15` → `PS3_DEEP_SHRINK / PB3_WEDGE_CHOP_EXHAUST`；`JM 5m 22:55` & `SH 120m 14:00` → `PS1_EXPANDING / PB1_HEALTHY_EXPAND`。
- **Gate 2 裁决**：**`H_PS1=FAIL` · `H_PS2=FAIL` · `H_PS3=PASS (TIER_A_ONLY)` · `H_PS4=PASS` · `H_PS5=COMPARED`**：
  1. **`PB3_WEDGE_CHOP_EXHAUST`（价创新高 + 缩口 + `K0`）全市场反为强正期望**：`fixed 109t +1.0294R (19/20)`、`scale_matched 114t +1.0129R (20/20)`；在预备役 `All_9TF (5m..2d)` 上 `PA2_VetoPS34` 误拦 `106t +0.9798R`、`PB1_VetoPB34` 误拦 `132t +1.0642R`（`H_PS1` 负向几乎全来自不在预备役内的 `3m`：`PB1 Veto 25t -1.7174R`）。
  2. **`5-10 × 10-20` 交叉验证（`Tier_C_IT` vs `Tier_A` 分化）**：
     - **`Tier_C_IT` 上叠加 `10-20` 收窄全部正向**：`C1 17t +1.2260R`、`C4 36t +1.6779R`、`C7 34t +1.6844R`、`C10 32t +1.9910R`（双向收窄实质是趋势中继蓄力，不可拦）。
     - **留存窄线索 1（`PB4_STALL_NO_NEW_HIGH` 缩口且推不出新高）**：`scale_matched` 下 `All_10TF 34t -0.8785R (h1 -0.7504 / h2 -0.9924)`、`Tier_A 18t -0.9186R`、`Tier_C_IT 16t -0.8335R`；`5-10` 或 `10-20` 任一 `PB4 (C13)` 在 `Tier_C_IT` 为 `21t -0.8588R (h1 -0.8724 / h2 -0.8465)`。
     - **留存窄线索 2（`Tier_A` 上 `5-10` 缩口 + `10-20` 塌缩/减速）**：`C5 (g10_ret<0.45)` 拦 `39t -0.9564R (h1 -2.1047 / h2 -0.3133)`、`C8 (u20_ret<0.65)` 拦 `48t -0.2556R (h1 -0.1513 / h2 -0.3438)`；因合并后 `All_9TF` 覆盖率低、边际改善极微（`+0.5851 -> +0.59~+0.60`），不值得单开入场补丁。
  3. **减法对照 C 淘汰**：`PC1_VetoWave2 (322t +0.8187R)`、`PC2_VetoRun25 (84t +1.4360R)`、`PC3 (359t +0.8922R)` 均误杀高盈中继。

## 4. 校验与文件索引
- 单测与回归：`ma_puff_shrink_fsm/test_v1 5/5 OK`、`in_trend_s_fsm 5/5 OK`、`flow_fluency 7/7 OK`、`core_v1 17/17 OK`。
- 模块目录：[`quant_lib/regimes/ma_puff_shrink_fsm/`](../../quant_lib/regimes/ma_puff_shrink_fsm/FORMULA.md)
- 实验目录：[`quant_lib/backtests/2026-11-26_231_ma_puff_shrink_fsm_gate12_ag_explore/`](../../quant_lib/backtests/2026-11-26_231_ma_puff_shrink_fsm_gate12_ag_explore/report.md)
- 台账更新：[`RUN_REGISTRY.md`](../../e08_backtest/runs/RUN_REGISTRY.md)、[`quant_lib/INDEX.md`](../../quant_lib/INDEX.md)、[`FINDINGS.md`](../../knowledge/FINDINGS.md)（`F-176`）、[`NOW.md`](../../NOW.md)。
