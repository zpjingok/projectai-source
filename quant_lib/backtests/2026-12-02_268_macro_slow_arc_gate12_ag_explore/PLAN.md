# Run 268 实验方案：`macro_slow_arc_v1` Gate 1+2 纯裸价独立验真（`explore`）

- **Run ID**：`268`
- **目录**：`quant_lib/backtests/2026-12-02_268_macro_slow_arc_gate12_ag_explore`
- **阶段与边界**：严格 `D-78` Gate 1 + Gate 2 纯裸价事件研究（**零止损、零止盈、零离场导入、零账户模拟**，`zero_exit_or_account_sim=True`）；数据严格锁定 `Design_2025_2026 ONLY`（`2025-01-01 ~ 2026-12-01`，15 标准品种无金银 × `3m..1d` 9 周期，`Val_Look=0, MT4_Look=0`）；零改任何冻结模块与 `live_monitor/`。

## 1. 被测模块与四组竞争刻画
- 模块：`quant_lib/regimes/macro_slow_arc_fsm/macro_slow_arc_v1.py`
  1. `MSA_F1_Arc120_168_Relay`：`MA120 -> MA168` 先后底/顶弧接力（`bsr120 >= bsr168 >= 0`, `bsr120 - bsr168 <= 168`, 双慢线同向，金叉或追赶加速，收盘站稳 `MA168`）。
  2. `MSA_F2_MA50_168_Stage1`：`MA50` 越过 `MA168` 后 50 棒内新圆弧起势（`g50_168 > 0`, `0 <= bsr50 <= 50`, `v_tilde50 > 0`, `u168 > 0 | bsr168 >= 0`, 收盘站稳 `MA50`）。
  3. `MSA_F3_Resonance_Both`：`F1 & F2` 共振。
  4. `MSA_F4_Union_Any`：`F1 | F2` 并集。

## 2. 预登记预测与失败标准
1. **`H_G1_ANCHOR`（Gate 1 样本认形）**：`S-0794`（`DCE.p 15m 12-02 13:30` 多）上 `F1 / F2 / F3` 多头命中、空头 `0` 误报；同步报告 `S-0792 / S-0793` 覆盖情况。
2. **`H_G1_CHOP`（Gate 1 横盘防误报）**：10 个 `STR-V2-0015` 标准横盘箱体（645 根）上，`is_onset` 初启误报率 `<= 2.0%`。
3. **`H_G2_RAW`（Gate 2 裸状态起爆）**：在 `Primary_No15m (5m/10m/30m/60m)` 或 `Swing (60m/120m/240m)` 上，`MSA` 去重 `is_onset` 的 20 棒扣 `2t` 裸收益 `ret20_2t > 0`、`H1 (2025) & H2 (2026)` 双半段正、且胜 20 种子同周期随机 `z_uc >= 1.5`。
4. **`H_G2_COUPLING`（Gate 2 薄挂载赋能与 `WQP_v2` 豁免验真）**：
   - 在裸 `EVO3_v2_F2`（全部 `S-curve + C2 + NoCoil` 候选）上，`MSA=True` 的 `ret20_2t` 与肥尾率（`MFE20 >= 2.0A`）显著高于 `MSA=False` 且 `H1/H2` 双半段正；
   - 在被 `WQP_v2` 拦截的 `EVO3_v2_F2 & WQP_veto` 子集（`S-0794` 所属精确桶）上，`MSA=True` 须满足 `ret20_2t > 0` 且 `H1/H2` 双半段正，才允许考虑薄挂载豁免；否则直接证伪豁免假说。
