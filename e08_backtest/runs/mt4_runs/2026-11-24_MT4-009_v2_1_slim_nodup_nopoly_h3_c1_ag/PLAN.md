# `MT4-009` 事前冻结实验方案（先定版登记后跑 · `D-61 / D-69 / D-75`）

- **实验编号**：`MT4-009`（`e08_backtest/runs/mt4_runs/2026-11-24_MT4-009_v2_1_slim_nodup_nopoly_h3_c1_ag/`）
- **开启弹匣与硬锁（`D-69`）**：
  - 仅复用已开启 **`H3 + C1`**（`2023-01-01 ~ 2024-12-31`，`Look_Count: 8 -> 9`），通过 `mt4_001.load_mt4_bars_locked` 在 SQLite 查询层对 `<= 2024-12-31 23:59:59` 施加只读硬件日期锁（`< 2023-01-01` 仅留 `<= 600` 根作 MA 暖机、禁止发单）；
  - **`H1 / H2 / C2 / C3 / C4 / C5` `Look_Count` 严格保持 `0`**；国内 `Val_Pre2025`（`2016~2024`）**`Val_Look` 严格保持 `0`**。
- **冻结公式版本与零调参约束**：
  - 对照基准 `v2_base`：只读导入 `Run 196` [`scurve_dual_track_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py)（`sha12=ab137549843c`, `sha256=ab137549843c635e3069aa67242e0c79d3fe55b86934db2a852d45ba11800f04`）；
  - 待验瘦身版 `v2_1_slim`：只读导入 `Run 201` 冻结模块 [`scurve_dual_track_engine_v2_1_slim.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_201_v2_1_slim_nodup_nopoly_freeze_ag_explore/scurve_dual_track_engine_v2_1_slim.py)（`sha12=b78b1f56f587`, `sha256=b78b1f56f587a761ac7acdd3b6fa42220f425ad9f7ad24b5017b524cae198bcf`，仅应用无新参删减 `NoAll12Dup + NoMPolyPit`）；
  - 跑前已冻结上述两个 SHA256，本轮对两个版本一字不改、零调参直接跨市场运行；两版本均仍保持**未切换 `live_monitor/` / 未确认实盘底座**。
- **事前预测（基于 `Run 200 / Run 201` 国内实证）**：
  1. `v2_base` 须在全部 `20` 池组 × `21` 规格 × `IndepTF / SharedK1` 上与 `MT4-008 Cont_NoMaxGap` 达到 `dN = 0, max_abs_r_diff = 0.0000R` 零误差复现；
  2. `v2_1_slim` 在全部 `Track2_b5` 规格上须与 `v2_base` 保持绝对 `0` 笔 / `0.0000R` 差异；
  3. 删去抛物线 `polyfit(r2>=0.958)` 与 `v_pit` 循环及重复层后，`5/10/20` 主力跨金油规格 `Track1_B4_5_U2_StepBE` 在外盘持续波动环境下应保住甚至小幅改善净收益与回撤（`XAUUSD` 与 `OILUSD` `H3/C1` 双正），而 `10/20/35` 外盘预期仍维持偏弱或负期望。
- **事前锁定的客观裁决标准（`PASS_CROSS_MARKET_SLIM` vs `FAIL_OVERFIT_REVERT_TO_V2`）**：
  在主标尺 **`XAU_OIL|All6TF` `Track1_B4_5_U2_StepBE`**（`IndepTF` 与 `SharedK1` 双模式）上同时满足：
  1. `Net 2t R >= 0.95 * v2_base`（即 `IndepTF >= +32.76R`, `SharedK1 >= +34.98R`）且 `Harsh R >= +20.00R`；
  2. `H3` 与 `C1` 两段在双模式下均严格 `> 0R`；
  3. `XAUUSD` 与 `OILUSD` 在 `SharedK1` 下均严格 `> 0R`；
  4. `MaxDD_pct <= v2_base_DD + 2.50%`；
  5. 若总净 R 变化为正，最大单笔变动单正贡献占比 `<= 80%`（或若仅微幅负变化，扣除最大 1 笔不利变动单后不崩盘）。
