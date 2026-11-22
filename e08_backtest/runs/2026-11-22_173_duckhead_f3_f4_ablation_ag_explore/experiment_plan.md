# Run 173 事前实验方案：`F3_v4` 与 `F4_v2` 跨年硬物理律洁净消融、三刻度基线及 D-73 预备役准入验证

- **实验目录**：`e08_backtest/runs/2026-11-22_173_duckhead_f3_f4_ablation_ag_explore/`
- **执行人**：antigravity
- **日期**：2026-11-22
- **状态**：探索轮（`ag_explore`），受 `AGENTS.md` 项目宪法约束

## 1. 数据分段与硬边界锁死
- **设计段**：`Design_2025_2026`（`DESIGN_START = 2025-01-01T00:00:00+08:00`，`DATA_CUTOFF = 2026-11-20T02:00:00+08:00`，沿用 Run 171 / Run 172 截点以便逐项洁净对照）。
- **闭卷硬锁**：`Val_Pre2025` 与 `MT4` 全程严禁读取（`Val_Look_Count_Increment = 0`、`MT4_Look_Count_Increment = 0`）。
- **成本口径**：真实成本（`D57`）与扣 `1 / 2 tick` 压力测试（主报 `2t` 与 `D57`）。
- **品种与周期**：`market-data/curated/tianqin/` 全部 `15` 品种 × `9` 周期（重点 `Focus_5m_120m U_Gate2` `stop_ticks >= 8`，并附 `NonCR` 与 `Macro_240m_2d`）。
- **公理约束**：100% 纯 OHLC + 纯 SMA，零 EMA，零成交量/持仓量，零新魔数，坚持 `h = 1` 单根差分。

## 2. 消融实验矩阵与事前预测

### P1：`F3_v4`（首波老鸭头主力）堵 2 出血点消融（`10-20-35`）
1. `F3_Base`：原版 `M1_DuckHeadSens_SMA`（来自 `Run 171`）
2. `F3_NoOld`：`F3_Base` + `g_ms / pk_g < 1.0`（反走老律）
3. `F3_NoCounterPin`：`F3_Base` + 禁止逆色实体 `T3_PinBar`（仅靠 `T3_PinBar` 触发且 `d * (C[j] - O[j]) < 0` 时拒入；若同根已有 `T1/T2` 触发则不受影响）
4. `F3_Clean`：`F3_Base` + 同时加 `F3_NoOld` 与 `F3_NoCounterPin`
- **事前预测 P1**：
  - `F3_NoOld` 切掉极少量末端老波段，保住绝大部分金标与 `0/37` 坏卡，并抬高 `Wait3R` 均 R、降低最大回撤；
  - `F3_NoCounterPin` 清除逆色假止跌针，在 `Focus_5m_120m` 上跨年稳定提升 `Wait3R` 均 R。

### P2：`F4_v2`（含二波中继 & 高架浅回调）工程修复 + 三物理律消融（`10-20-35`）
从 `f4_duckhead_pure_sma_v2_bundle.zip` 提取最新 `F4_v2`，固定三项基础修复（消除 Run 172 与 `S-0086` 审计出的程序/过严缺陷）：
- 修复 `min_hist = triad.n_s + 2`（消除误杀 `S-0476` 等短历史合约）；
- 严格因果同 `t_pk` 首根去重（消除 `49.2%` 连发）；
- 去掉误杀 `S-0388 / S-0604 / S-0086` 三份金标的过严条件 `mean(vS_s2) > mean(vS_s1)`（保留 `vS[t] > mean(vS_s1)` 与 `g_ms[t] > g_ms[t_pk]`，并另留原始 `F4v2_RawVS` 仅作金标/坏卡对照）。
在此基础上做消融：
1. `F4v2_Base`：修复版 `F4_v2` 标准支（去重 + `min_hist` + 去 `mean(vS_s2)>mean(vS_s1)`）
2. `F4v2_NoOld`：`F4v2_Base` + `g_ms / pk_g < 1.0`
3. `F4v2_Bent`：`F4v2_Base` + `min(vF in [t_pk+1 .. t]) <= 0`（阶段 2 快线真弯谷）
4. `F4v2_Nostril`：`F4v2_Base` + `min(d * (U - F) in [t_pk .. t]) <= 0`（阶段 2 鼻孔深 `MA5 <= MA10`）
5. `F4v2_Clean`：`F4v2_Base` + 同时加以上三条
6. 独立浅回调：`F4v2_Shl`（修复 `min_hist` + 因果同 `t_pk` 首根去重）
7. 零前视因果共振：`E1_Orig`（`F3_Base` 触发根在 `[-2..0]` 获 `F4v2_Base` 确认）与 `E1_Clean`（`F3_Clean × F4v2_Clean` `[-2..0]`）
- **事前预测 P2**：
  - 去掉 `mean(vS_s2) > mean(vS_s1)` 后立即收复 `S-0388`、`S-0604`、`S-0086` 三份金标；
  - `F4v2_Clean` 将 `37` 张 `not_good` 漏放压低至 `<= 15%`，且在 `Focus_5m_120m U_Gate2 StepBE / Wait3R` 上每笔期望显著抬升、回撤收窄，并在 `H1_2025` 与 `H2_2026` 均维持正收益；
  - `E1_Clean` 维持 `>= +0.25R` 高单笔期望与低回撤。

### P3：`F3_v4` 三刻度平行分桶基线（`5-10-20` / `10-20-35` / `20-35-60`，`h = 1` 零改动）
- 测试 `F3_5_10_20_Base`、`F3_5_10_20_Clean`、`F3_20_35_60_Base`、`F3_20_35_60_Clean`，与 `10-20-35` 形成三刻度平行对照；
- 检验 `17/17` 金标全集（含 `S-0607 / S-0585 / S-0613 / S-0005` `4/4` 与 `S-0086` `1/1`），并在 `Design_2025_2026` 全市场对比 `H3_WithSL / X-0 / Wait3R / StepBE`（及 `No48`）离场尺，顺带检验微刻度 `5-10-20` 是否更适合快进快出还是同样靠肥尾驱动。

## 3. P0 自检与报告生成规则
- P0 必过：① 因果截断 30 点 `0` 差；② `M - price` 仿射镜像入场与离场 `0` 差；③ `2d` 闭合对齐 `0` 泄漏；④ `core_v1` 全测试通过。
- `report.md` 由 `build_report_run173.py` 严格从 `results.json` 自动生成，所有数值零手工填报。

## 4. D-73 预备役插件准入标准
1. **首波主力轨** `cand_duckhead_f3_v4_10_20_35`（`X-CH3_Wait3R`）：根据 P1 选用 `F3_Clean` 或 `F3_Base`。
2. **因果共振轨** `cand_duckhead_e1_consensus_10_20_35`（`X-CH3_Wait3R`）：选用 `E1_Clean` 或 `E1_Orig`。
3. **高架浅回调轨** `cand_duckhead_f4_shl_10_20_35`（`X-CH3_StepBE`）：使用去重修复后的 `F4v2_Shl`。
4. **二波趋势中继轨** `cand_duckhead_f4_trend_10_20_35`（`X-CH3_StepBE`）：若 `F4v2_Clean` 坏卡漏放压低且 `StepBE` 跨年正期望、优于 `Base` 则挂入。
5. **微/大刻度平行轨** `cand_duckhead_f3_5_10_20` / `cand_duckhead_f3_20_35_60`：若三桶基线全市场为正且无异常风险，按 ZPJ 确认的三桶架构独立挂入工作台。
