# 会话记录：2026-11-25 `Run 213`（无逆慢线禁止 · 纯 `S2_Guard` 与 `V2A` 单消融）

- **日期**：2026-11-25
- **实验与范围**：[`run213_s2_guard_ablation_explore.py`](../../quant_lib/backtests/2026-11-25_213_s2_guard_and_arc_s3_ablation_ag_explore/run213_s2_guard_ablation_explore.py) · `Design_2025_2026 ONLY`（`15×9`, `U_Gate2>=8t`, `Val_Look=0, MT4_Look=0`, `173.88s`），只读复用 [`fresh_slow_arc_first_wave/v2.py`](../../quant_lib/regimes/fresh_slow_arc_first_wave/v2.py)（`sha12=02eff11711bc`）。
- **校验**：`core_v1` `17/17 OK`、相对 `Run 212 Base & V2A_ArcOrS3` `max_diff=0.0`、`report_num_verify=True`。
- **关键结果**：
  - **`S2_RawBan` 与 `V2A_Plus_S2RawBan` 淘汰**：直接一刀切封杀 `slow_s2_stall` 会误拦 `200~266t (+113.77R ~ +121.16R)`，因双慢线（`MA35/60`）常有一线已进 `Arc/S3` 而另一线仍在减速区。
  - **`S2_Guard_ExemptArcS3`（`not (slow_s2_stall and not (fresh_arc | slow_s3))`）在 `Design` 全维度双增**：
    - `16` 卡复盘：保全 **`3/3 (+14.99R)`** 全部大赢家（`5/6` 合理保留）并拦 `4/10 (+3.09R)` 坏单。
    - `5/10/20 T1 Focus StepBE`：`957 -> 912t`（仅拦 `45t = 4.7%` 交易，双年净亏 `-33.85R` / `去最差1 -30.78R`, `H1 -9.51 / H2 -24.34`, **肥尾 `100.0%`**），`IndepTF` **`+375.53R -> +409.38R (DD 34.50 -> 28.36R)`**，**`SharedK1` `+268.96R -> +300.59R (+31.63R, DD 30.49 -> 26.20R)`**。
    - `5/10/20 T1 Focus StepBE + E3`：`IndepTF` **`+391.92R -> +421.83R (DD 25.31R)`**，**`SharedK1` `+290.35R -> +316.30R (+25.95R, DD 23.92R)`**。
    - `Macro 240m~2d`：仅拦 `1t (-1.02R)`；`All_9TF ShK1 +256.83R -> +289.45R (DD 27.30R)`；`10/20/35 T2` 亦拦 `4t (-4.72R)`（`Focus ShK1 +132.96 -> +137.67R`）。
- **决定与下一步**：未动 `Run 196 V2` 与 `live_monitor/`；下一步由 ZPJ 拍板是否将 **`S2_Guard_ExemptArcS3`** 送独立闭卷 `Val_Pre2025`（及 `MT4 H3+C1`）检验样本外泛化性。
