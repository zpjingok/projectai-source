# Run 204 Experiment Plan · Route B S 弯入场端过滤与 `ma_spoon` 协同消融

## 1. 研究目标与可检验预测（跑前锁定）
在严格锁死 `Run 196 V2`（`ab137549843c`）入场形态、`U_Gate2 >= 14t` 与固定 `Base` 离场（`Wait3R_No48` / `StepBE_No48`）的前提下，检验 [`quant_lib/regimes/scurve_entry_gates/v1.py`](../../regimes/scurve_entry_gates/v1.py) 的 3 组入场开关及其组合：
1. **预测 1（`Track2` 中线失速过滤 `G1a_MidDecel1` / `G1b_MidDecel2`）**：仅在 `Track2_b5`（`5/10/20` & `10/20/35`）上被拦桶 2t 净亏、且去最差 1 单仍为负；在 `Track1_B4` 上会误杀真起爆单（被拦桶可能打平或为正），不应挂在 `Track1`。
2. **预测 2（`C_{j+1}=C_j` 平走推演 `G2a_FHold1_Pos` / `G2b_MRet1_70`）**：
   - `G2a_FHold1_Pos` 仅在 `5/10/20 Track1_B4`（`f=5`）拦截假拐头（被拦桶净亏），而在 `10/20/35`（`f=10`）上反而命中深回踩早买点（被拦桶大赚，禁止跨尺度使用）。
   - `G2b_MRet1_70` 在 `10/20/35 Track1_B4` 拦截 `MA20` 横盘掉速 >30% 的弱单。
3. **预测 3（`ma_spoon v1.1` 同尺度禁追 vs 跨尺度对照 `G3a_SpoonSame5K` / `G3b_SpoonSame8K` / `G3x_Spoon5_10_8K_Ctrl`）**：
   - 同尺度 `G3a_SpoonSame5K` 在 `5/10/20 Track2_b5` 上拦掉刚冲顶衰竭的亏损接力单；
   - 跨尺度反对照 `G3x_Spoon5_10_8K_Ctrl` 在 `10/20/35` 上会大亏（拦掉健康浪 1 起爆 + 浪 2 回调，验证跨级助攻定律）。
4. **预测 4（防 `Track2` 替补逆转 · `Run 193` 教训）**：在双轨组合里必须同时做 **`Combo_PreDedup_Routed`**（先按轨分别过滤、再按同事件 `2` 根窗口去重组合）与流式 `IndepTF` / `SharedK1` 复跑，防止只滤单轨后另一轨立刻替补接亏损单。

## 2. 数据分段、锁定与防过拟合规则
- **数据区间**：国内 `Design_2025_2026 ONLY`（`2025-01-01 00:00` .. `2026-11-20 02:00`，分段 `H1_2025 < 2026-01-01 00:00 <= H2_2026`，`15 × 9 = 614,406` K）。
- **硬锁**：**`Val_Look = 0`、`MT4_Look = 0`**；不动 `live_monitor/`、`core_v1/`、`quant_lib/entries/s_curve/`、`ma_spoon/v1_1.py` 或任何旧 Run。
- **离场与门控**：固定 `Base` `Wait3R_No48` & `StepBE_No48`（不叠加 `Run 203` 离场）+ `U_Gate2 >= 14t`。
- **样本外 `ru` 病例体检（Section 0b）**：仅作单点核对，确认 3 笔 `2026-11-23` 天胶案例是否按预备役观察方向触发对应门控，与 `Design_2025_2026` 统计隔离。

## 3. P0 与入选验收标准
- **P0 硬审计**：AST 零跨 Run 导入、`D-75` 禁用 `max_gap`/`86400`、`SMA/ATR` vs `core_v1` `< 1e-9`、`18` 右截断 diff `= 0`、`4` 序列仿射镜像 `11` 档门控全 `0` 差、`core_v1 17/17 OK`、`Base` 与 `Run 196` `60/60` 单元 `dN=0 / dR=0.0000R`、`verify_report_numbers_in_json = (True, [])`。
- **候选入选门槛**：被拦桶 `N_blocked >= 30`；`Wait3R` 与 `StepBE` 下被拦桶 `2t Sum` 与 `DropWorst1` 均稳定为负；`H1 / H2` 方向一致；留存交易 `Top 5% >= 95%`；同门控随机对照 `ΔΔR > 0`；且 `Step 3B IndepTF` / `SharedK1`（含 `Combo_PreDedup_Routed`）真实抬升 `Eq15%` 或压低 `MaxDD` 且不大幅掉净 R。
