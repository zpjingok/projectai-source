# Run 133 Plan（次高谷底切分修复与零常数影子候选 `D-65` 立档）

## 1. 数据截点与目标
- **截点**：`2026-11-17 08:00:00`（与 Run 128 ~ Run 132 严格同口径）。
- **核心修复**：修复 Run 132 `scan_zero_param_valley_resume` 未按次高微回调谷底切分的缺陷，定义 `scan_zero_param_subvalley_resume`：当处于回撤期且价格曾站回 `MA5` 顺侧后再度跌入 `MA5` 逆侧形成次级微谷时，将止损与紧邻内峰实时切换至最新局部微谷 `[sub_peak -> sub_C]`。
- **事前预测**：
  1. `STR-V2-0015/S-0506`（`SHFE.ni 3m` `21:39` 与 `22:21`）两框在零参数子谷版下将从 `1/2` 变为 `2/2` 全命中；
  2. `5m LowCost6` 上释放被误杀的高位微谷单后，`ZP_SubValley_FirstResume` 与 `ZP_SubValley_InnerFractal` 的净 `R`、胜率与 `PF` 将较 Run 132 明显跃升。
  3. 生成 `standalone_strategies_d65`：
     - **`ZP-5m10m_LC6`**：`5m + 10m` `LowCost6` 零参数次谷恢复（同时对照单周期 `ZP-5m_LC6` 与 `ZP-10m_LC6`）× `X-CH3_StepBE`；
     - **`Run48_D6_ContFail`**：实盘 5 组周期对 × `Run48_D3` × 零常数 `D6_Split50_ContFail_PlusRoll`（同时对比 `Run48_X0` / `Run48_D2`）。
- **验收**：`trunc_diffs == 0`, `sym_diffs == 0`, `s0506_box1 == True`, `s0506_box2 == True`。
