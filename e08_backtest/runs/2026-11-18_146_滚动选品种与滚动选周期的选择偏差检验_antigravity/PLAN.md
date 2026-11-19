# Run 146 Plan：滚动选品种与滚动选周期的选择偏差检验

> ZPJ 2026-11-18 授权。问题：`LowCost6` 品种名单、`P-G10m` 选 `10m`，都是看过全段回测后定的。若换成"当时只看过去数据"的固定规则去挑，还能不能挑出赚钱的组合？
> 只做诊断，不改任何现役 / 影子配置，不改策略公式与参数。

## 1. 数据与冻结
- 数据截点 `CUTOFF_STR = 2026-11-17 08:00:00`（同 Run 131~145）。
- 信号与离场原样复用冻结脚本：`r135.scan_pool_v2`（NR B3B Youth）、`r133.scan_zero_param_subvalley_resume`（ZP）、`ssl._scan_single_chart_gear`（齿轮）、`r128.sim_xch3_stepbe_causal`、`r138.sim_xch3_with_terminal_exit`、`r141.compute_patched_terminal_arrays`；交易生成逻辑与 Run 143 `process_symbol_worker` 同构。
- 撞车优先级沿用 Run 143（`30m > 15m > 10m > 5m > 3m`），事前固定。
- 复现核对：全历史 `NR_Base|3m10m|LC6`、`ZP_Base|5m10m|LC6`、`NR_Base|15m30m|LC6`、`ZP_Base|15m30m|LC6`、`PG_A2_Base|15m/30m` 笔数与 2t SumR 须与 Run 143 JSON 一致。
- 查看次数：`15m/30m Pre2025` 段此前已看 2 次（Run 143/144），本轮记为第 3 次。`3m~10m` 全部是设计段数据。

## 2. Part A：滚动选品种（NR / ZP）
- 品种池：全 15 品种，统一过事前物理门槛 `>=8t & cr_d57<=18%`；先在全池上按单品种 `K=1` 因果过滤（K=1 只按品种，选子集不改变保留的交易，脚本内自检）。
- 桶：`NR_Base|3m10m`、`ZP_Base|5m10m`（主测）；`NR_X1d|3m10m`、`ZP_Skip510|5m10m`（变体附带）；`NR_Base|15m30m`、`ZP_Base|15m30m`（补长历史）。
- 调仓：按北京时间自然季度初调仓；首个检验季 = 桶数据起点后满 182 天的下一个季初；最后一季截至 CUTOFF（不完整季照算）。
- 训练只用 `exit_close_ts < 调仓时刻` 的已平仓交易；检验季按 `entry_close_ts` 归属。
- 规则（事前定）：
  - **R1 `PastBest6_Expanding`（主规则）**：全部过去交易按品种求扣 2t 净 R 之和，取前 6。
  - R1b `PastBest6_Trailing6m`（敏感性）：只用过去 182 天。
  - R2 `LowestCost6`：按过去交易的平均 `cr_d57` 升序取前 6（只看成本，不看盈亏）。
  - 对照：`All15`（不挑）、`Fixed_LC6`（事后名单，仅作参照）、`Random6`（每季独立随机抽 6 个，重复 2000 次，种子 146）。
- 主指标：检验季拼接后扣 2t 净 R 之和（同为 6 品种，可直接比）；另报 D-57 年化、最大回撤、等15%DD、PF、每季明细、每季选中名单。
- **判读（事前定）**：
  - 通过（"挑品种可重复"）：R1 检验段 2t SumR > 0 且 ≥ Random6 第 80 百分位。
  - 失败：R1 ≤ Random6 中位数。
  - 其余为不确定。
  - `Fixed_LC6` 在 Random6 中的百分位只说明"事后名单有多极端"，不作证据。
- 预测：`3m~10m` 检验段只有约 3.4 季，预计 R1 判为不确定或失败；`15m+30m` 有约 14 季，结论更可信。

## 3. Part B：滚动选周期（P-G10m）
- 候选周期 `3m / 5m / 10m / 15m / 30m`，每个周期独立账户（品种内 K=1），全 15 品种。
- 版本：**`PG_A2`（主测，= 现行 `P-G10m_StepBE_W25` 配方：`inside_river_tangle + G1/G2 + W25 + >=14t + X-CH3_StepBE`）**；`PG_Orig`（附带，Run 69 当初选 10m 时的配方：三档全收、`>=14t`、`X-CH3` 用 `r128` 因果近似，与影子账本 `simulate_shadow_exit` 可能有小差）。
- 调仓同 Part A。某周期在调仓时刻已有 ≥182 天数据才可被选；至少 2 个可选周期的季度才计入检验段。
- 规则：
  - **P1 `PastBestTF_Trailing6m`（主规则）**：过去 182 天扣 2t 净 R 最高的周期。
  - P1b `PastBestTF_ExpandingAnn`（敏感性）：可选历史内扣 2t 净 R / 年数 最高者。
  - 对照：`EqualAll`（所有可选周期各 1/k 风险）、`RandomTF`（每季随机选 1 个，2000 次）、`Fixed_10m`（事后选择，仅作参照）、每个周期单独。
- **判读（事前定）**：通过 = P1 检验段 2t SumR > 0、≥ EqualAll、≥ RandomTF 第 80 百分位；失败 = P1 ≤ RandomTF 中位数；其余不确定。
- 局限：`3m` 数据从 2026-05 起，滚动中永远不可选；`5m` 2026-07 后才可选。当初 Run 69 是在 `3m~15m` 里选的 10m，本检验的候选集合随时间变化，只能近似重演。

## 4. 自检
- 复用 Run 143 截断（30 点）/ 多空镜像自检。
- 选择因果断言：所有训练交易 `exit_close_ts < T`，检验交易 `entry_close_ts ∈ [T, T_next)`。
- K=1 子集独立性：随机抽 5 个品种子集，`evaluate_standalone_account` 重跑笔数与预过滤子集一致。
