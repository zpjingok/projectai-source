# Run 157 Explore 方案：`ZC510_Curv_All + NonCR` 三类无根数魔数「防走老（趋势末端识别）」单变量消融回测

- **Run ID**：`157`（`_explore` 探索轮）
- **目录**：`e08_backtest/runs/2026-11-19_157_explore_ZC510防走老趋势末端三类无根数机制单变量消融回测_antigravity/`
- **数据截点（`D-61` 钉死）**：`DATA_CUTOFF = "2026-11-20T02:00:00+08:00"`
- **数据分段锁定**：
  - **仅评估 `Design_2025_2026`**（`entry_close_ts >= 2025-01-01T00:00:00+08:00` 至 `DATA_CUTOFF`，预热使用全历史数据）；
  - **严禁触碰、评估或报告 `Val_Pre2025` 与 `MT4`**（**`Val_Look_Count_Increment = 0`、`MT4_Look_Count_Increment = 0`**）。
- **市场与周期范围**：全 `15` 个国内期货连续合约 `KQ.i@*`（`core_v1.UNIVERSE_INSTRUMENTS`）× 全 `9` 周期 `TFS = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")`；默认多空镜像对称；沿用 Run 155 `bar_close_ts_strict`（拦截 `2d` 跨周末/长假伪闭合泄漏）。
- **绝对禁止规则**：严禁使用“涨跌超过 N 根”这类根数魔法数字；严禁修改任何旧 run（`01..156`、`MT4-001..005`）、`live_monitor/` 与 `knowledge/STRATEGY_ROSTER.md`；不执行 `git commit`。

---

## 一、固定基线与外壳（严格单变量控制）

- **基线入场**：`ZC510_Curv_All + NonCR`（直接调用 Run 154 `scan_zc510_variants` 零魔数触发，配 Run 123 `compute_river_state_ch` 大河三态剔除 `counter_river_headwind`）。
- **固定物理门控 `G_14t_W25`**：全周期 `stop_atr <= 2.5`；小周期（`5m, 10m, 15m, 30m`）要求 `stop_ticks >= 14.0`；大周期（`60m, 120m, 240m, 1d, 2d`）无 `14` tick 下限。
- **固定主离场 `StepBE`**：复用 `r147.sim_worktype_b_causal(..., exit_mode="StepBE")`（`+1.4R -> -0.35R`，`+2.0R -> +max(0.15R, 2t)`，`>=3.0R` 启用 `3.0 ATR` 吊灯，`48` 根 `< 2R` 超时平仓）。
- **固定入场离场敏感性对照 `Wait3R`**：复用 `r147.sim_worktype_b_causal(..., exit_mode="Wait3R")`（仅保留 `>=3.0R` `3.0 ATR` 吊灯与 `48` 根超时）；针对 `C3a / C3b` 的持仓收紧对照组直接检验其基于 `StepBE` 与 `Wait3R` 两套底座上的配对增量。

---

## 二、预登记 `12` 变体（全部复用现成代码，诚实标明残余常数）

| 变体 ID | 机制类别 | 具体条件与复用函数 | 残余常数透明清单 |
| :--- | :--- | :--- | :--- |
| `V01_Base_All_NonCR` | 必带裸基线 | `ZC510_Curv_All + NonCR + G_14t_W25 + StepBE`（Run 155 `03_All_NonCR` 精确复现） | `risk_floor=0.5ATR`; 大河 `MA120/168/300`, `3` 根/`±0.02ATR`; `14t/2.5ATR`; `StepBE` |
| `V01b_Ctrl_W1_NonCR` | 必带首波对照 | 同 `V01` 且仅留首波 `wave_ord == 1`（Run 155 `01b_W1_NonCR` 精确复现） | 同 `V01` |
| `V02_A1_Drop_Orbit2Plus` | 机制②（多轨逆剔） | 剔除本周期 `v4_engine` 平行轨道同向 `count >= 2`（留 `0` 轨与 `1` 轨；复用 Run 155 `compute_v4_orbit_series`） | 含 `v4` 既定 `ORBIT_PAIRS=((20,35),(35,50),(50,60))`、`min_run=5` 及 `v4` 平行度阈值 |
| `V03_A2_Drop_WithRiver_W2Plus` | 机制②（顺河波次） | 仅剔除 `river_state == "all_aligned_with_river" and wave_ord >= 2`（留全 `W1` 与河内纠缠 `W2+`） | 无新增常数，沿用 `NonCR` 大河参数 |
| `V04_A3_Drop_WithRiver_All` | 机制②（只做河内） | 仅保留 `river_state == "inside_river_tangle"`（剔除全部 `all_aligned_with_river`，对照 Run 130 河内盘整） | 无新增常数，沿用 `NonCR` 大河参数 |
| `V05_B1_Skip_Pool1_Aged` | 机制③（序数衰老） | 复用 Run 134 `compute_pool1_state_series(ch, side)` 得 `(hold_mask, youth_mask)`；当 `pool1_aged = hold_mask and not youth_mask` 时禁入（`hold_mask=False` 属起爆前段不拦） | `MA(5,20,35,50,60)`、回调序数 `dip20_ord <= 1`、`5` 根（与 `MA5` 同）扩口/加速比较，**零根数魔数** |
| `V06_B2_Aged_OnlyW1` | 机制③（衰老限首波） | 当 `pool1_aged and wave_ord >= 2` 时禁入（青春期与起爆前做全波，衰老期关 `wave >= 2`） | 同 `V05`，**零根数魔数** |
| `V07_C1_Skip_Char1_v3a` | 机制④（零阈值退窗） | 复用 Run 144 `compute_char1_suite` 之 `v3a_wave_med`（取 `(5,10)` 与 `(10,20)` 两载体 `j` 或 `j-1` 触发并集）时禁入 | 仅均线周期、`0` 阈值与 `< 3` 波次预热回退至下一对 `g_next`，**无价格经验阈值** |
| `V08_C2_Skip_Char1_v1` | 机制④（UI现役标签） | 复用 Run 138 `compute_pair_terminal_arrays` 之 `char1`（取 `(5,10)` 与 `(10,20)` 两载体 `j` 或 `j-1` 并集）时禁入 | **显式标注含 `0.05 ATR` 缓冲阈值、`1.20 ATR` 峰宽、`0.65` 回缩比、`0.15 ATR`、`max(25, 1.8*ps)`** |
| `V09_C3a_Exit_X1d_v3a` | 机制④（盲区护肥尾） | 入场不拦截；持仓 `1.5R <= MFE < 3.0R` 遇当根 `(5,10)|(10,20) v3a_wave_med` 收紧至前 `2` 根极值外 `1t`（Run 138 `X1d_Band15_to_30R_Tight2Bar` + `StepBE`） | 区间 `[1.5R, 3.0R)`、持仓 `>=3` 根、`2` 根极值 |
| `V10_C3b_Exit_X1d_v1` | 机制④（UI盲区护尾） | 同 `V09`，触发信号改用 `char1_v1`（`(5,10)|(10,20)` 当根并集） | 同 `V08 + V09` |
| `V11_D1_SmallOnly_Best` | 分层对比 | 仅在 `Small_5m_30m` 启用单机制组内表现最佳的单个防走老规则，`Big_60m_2d` 保留 `V01` 放行；JSON 与报告另附全部 `9` 项各自的 `SmallOnly` 对照 | 取决于选中规则，不跨入大周期 |

---

## 三、P0 校验、必报切片与失败标准

1. **P0 硬前置校验（全部 `0` 差方才算数）**：
   - 全 `15` 品种 `2d` 严格闭合时间戳稽核（`strict_close_ts_leaks == 0`, `non_mono == 0`, `missing_meta == 0`）；
   - `30` 点随机因果截断（`ZC510_Curv`、`river_state`、`v4_orbit`、`compute_pool1_state_series`、`Char1_v3a`、`Char1_v1` 全 `0` 差）；
   - 价格取反镜像对称（上述 `6` 项特征全 `0` 差；`StepBE`、`Wait3R`、`X1d_v3a`、`X1d_v1` 模拟器镜像最大差 `<= 1e-9`，且 `X1d(all_false) == r147 StepBE/Wait3R` 差 `== 0.0`）；
   - `core_v1` 单元测试 `17/17 OK`；
   - **Run 155 复现比对**：`V01_Base_All_NonCR`（`StepBE / Wait3R`）与 `V01b_Ctrl_W1_NonCR`（`StepBE`）对 `results_run155.json` 对应项 `raw_diff == 0`, `k1_diff == 0`, `net2t_sum_diff <= 0.01`, `d57_sum_diff <= 0.01`。
2. **强制分开报告四套空间切片**：
   - 全 `9` 周期合池（`All9TF: 5m..2d`）；
   - 小周期组（`Small_5m_30m: 5m, 10m, 15m, 30m`）；
   - 大周期组（`Big_60m_2d: 60m, 120m, 240m, 1d, 2d`）；
   - 逐周期明细表（`5m ~ 2d` 全部 `9` 周期），均匹配同门控同过滤 `20` 种子随机对照，并报 `Wait3R` 敏感性与全部 `9` 项 `SmallOnly` 全矩阵。
3. **预注册失败标准（分别在 `All9TF`、`Small_5m_30m`、`Big_60m_2d` 严格执行）**：
   - 对所有入场滤网（`A1..C2`, `D1`）：只要满足任一条即判定在该周期组 **FAIL（不成立）**——
     1. **被砍掉的交易集合自身在 `D-57` 或 `2t` 为正期望**（`dropped_d57_sum_r > 0` 或 `dropped_2t_sum_r > 0`，即“过滤掉了赚钱的交易”）；
     2. **`K1 Top-5%` 肥尾留存率 `< 80.0%`**（即误杀了大趋势肥尾）。
   - 仅当被砍集 `D-57 <= 0` 且 `2t <= 0`、且 `K1 Top-5% >= 80.0%`、且账户 `Eq15%DD` 高于基线 `V01` 并对同过滤随机 `ΔAvgR > 0`，方判为 **PASS**。
   - 对离场收紧（`C3a / C3b`）：无入场拦截（`dropped = 0`），若 `K1 Top-5% < 80.0%` 或 `Eq15%DD` 及配对均 `R` 同时逊于基线 `StepBE` 则判为 **FAIL**。
