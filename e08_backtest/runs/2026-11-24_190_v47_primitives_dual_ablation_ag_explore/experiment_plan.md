# Run 190 · V4.7 形态新原语双标尺独立消融实验方案（Step A）

- **状态**: Pre-registered before execution
- **数据区间**:
  - 标尺 1（零盈亏纯形态审计）：`ALL_14_QUEUES`（显式 `good` vs `47 not_good`，严格忽略 `r5` 中 8 张未标注卡）、`Gold6 (6)`、`All12 (12)`、`NAMED_RESCUE_11 (11)`。不计任何收益指标。
  - 标尺 2（实盘成本后分位数与二元门控消融）：`Design_2025_2026 ONLY`（`2025-01-01T00:00:00+08:00` 至 `DATA_CUTOFF = 2026-11-20T02:00:00+08:00`），分段切片 `H1_2025`（`< 2026-01-01`）与 `H2_2026`（`>= 2026-01-01`）。
- **数据锁声明**: **`Val_Look = 0`, `MT4_Look = 0`**（盲审队列中的 `mt4:*` 标尺 1 仅做 `D-59` 零盈亏形态判别，严禁跑 `MT4` 与 `Val_Pre2025` 盈亏回测）。
- **前置来源**:
  - 待提炼源文件：[`s_relay_post_scorer.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/ma_v4_7_rounded_turn_branch_package/s_relay_post_scorer.py) 与 [`STR_V2_0012_全量几何公式盘点与过拟合审计清单.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/ma_v4_7_rounded_turn_branch_package/STR_V2_0012_全量几何公式盘点与过拟合审计清单.md)（只读不改）。
  - 既有三支线基线对照：Run 183 (`R183_B3 / R183_B4`)、Run 185b (`R185b_b5`)、Run 187 (`R187_B4 / AP1`)、Run 173 (`F4v2_Clean`)、Run 189 统一模拟器（`pb_ext ± 1 tick` + `U_Gate2 >= 8 ticks` + `Wait3R_No48 / StepBE_No48`, `IndepTF K=1`）。

---

## 1. 待检验的 4 个 V4.7 新形态原语（严格因果 · 消融修复 `U==F` bug）

所有特征均在因果原点平移坐标 `c_s = closes - closes[0]` 下计算（100% 消除大数值均线相减浮点漂移，保证仿射镜像 `K - P` 误差 `<= 1e-12`），`w_m = max(2, round(m / 7))`（`10/20 -> 3`, `5/10 -> 2`），`p_u = max(3, f // 2)`（修复 `s_relay_post_scorer.py` 对 `5/10/20` 误设 `max(5, round(0.5*5)) == 5 == p_f` 导致的 `U-F==0` 退化缺陷：`10/20 -> 5`, `5/10 -> 3`）。

1. **P1 · 平盘扣抵速率与二阶虚拟延拓弯弧凹度**
   - 连续特征：`hat_vF_1_atr = side * (closes[j] - closes[j - f + 1]) / (f * atr14[j])`；`sag2_area_norm = sum(chord2 - F_ext) / G_fm(t_pk)`（其中 `F_ext` 由 `F[t_pk..j]` 接因果假设平盘两棒 `F[j] + hat_vF_1`, `F[j] + hat_vF_1 + hat_vF_2` 构成）。
   - 布尔门：`p1_deduct_pos = (hat_vF_1 > 0)`；`p1_pass = (hat_vF_1 > 0 and sag2_area_norm > 0)`。
2. **P2 · 因果弦中线递进 (`w_m = 3` / `2`)**
   - 连续特征：`chord_mid_accel = mean(vM_chord[tp..j]) / mean(vM_chord[t0..tp])`（`mean_vm_s1 <= 0` 记 `0.0`）；`chord_s2_keep = vM_chord[j] / mean(vM_chord[tp..j-1])`。
   - 布尔门（零魔数纯序关系）：`p2_pass = (G_fm[tp] > 0 and min(vM_chord[tp..j]) > 0 and mean(vM_chord[t0..tp]) > 0 and mean(vM_chord[tp..j]) > mean(vM_chord[t0..tp]) and vM_chord[j] >= mean(vM_chord[tp..j-1]))`。
3. **P3 · 无魔法双阶段时长均衡（修复 `U==F` 后）**
   - 连续特征：`glide_ratio = L_glide / max(1, L_p11)`，其中 `k_imp` 为从 `min(t0, tp)` 回溯至 `U <= F` 的冲击起点，`p_pk = argmax(c_dir[k_imp..tp])`，`L_p11 = p_pk - k_imp + 1`，`L_glide = count(vF[p_pk+1..j-1] > 0)`，`neg_vf = count(vF[tp+1..j-1] <= 0)`。
   - 布尔门：`p3_pass = (neg_vf > 0 or L_glide <= L_p11)`。
4. **P4 · 双反向弯弧曲率比**
   - 连续特征：`arc_kappa_ratio = k2_1s / k1_raw`（若 `k1_raw <= 0` 记 `0.0`），其中 `k1_raw = (vF[i_pk] - vF[i_w]) / max(1, i_w - i_pk)`，`k2_1s = (max(vF[j], hat_vF_1) - vF[i_w]) / max(1, (j + 1) - i_w)`。
   - 布尔门：`p4_pass = (0.20 <= arc_kappa_ratio <= 2.80)`；`p4_pos = (arc_kappa_ratio > 0.0)`。
- 组合对照：`P1+P3`（`p1_pass and p3_pass`）、`P1+P2+P3`（`p1_pass and p2_pass and p3_pass`）。

---

## 2. 7 独立刻度池与评测设计（绝不跨刻度混池）

- **`10/20/35` 组**（3 池）：`R183_B4_10`、`R185b_b5_10`、`F4v2_Clean_10`
- **`5/10/20` 组**（4 池）：`R183_B4_5`、`R183_B3_5`、`R185b_b5_5`、`F4v2_Clean_5`
- 主评估周期群：`Focus_5m_120m`（`5m/10m/15m/30m/60m/120m`），大周期诊断群：`Macro_240m_2d`（`240m/1d/2d`），均按 Run 189 的 `IndepTF K=1`（先按门控过滤信号流，再做单周期独立持仓 `K=1` 撮合，保证被拦信号不会提前占坑抢走后续真实赢家）。

---

## 3. 事前预测与准入 / 淘汰标准

### 事前预测
1. **`R183_B4`（本身已含 Run 183 严苛几何）** 被叠加 V4.7 门控后可能无显著 `avg_2t_r` 增益甚至微幅缩量；**较宽松底座（`R183_B3_5`、`R185b_b5`、`F4v2_Clean`）** 更可能从 `P1`（踢掉高扣抵破弧）或 `P3`（踢掉无负斜率长滑行）获得拦截劣质单的增量。
2. `P4` 的区间魔数 `(0.20..2.80)` 在 `F4v2` 与 `R185b` 上可能误杀高盈亏比爆发单（即 `Q5` 未必优于 `Q1`）。
3. `P2` 若仅因 `w_m` 拉长而放宽短周期突发失速，未必能像 `Run 183` 原生 `s2_keep` 那样有效。

### 准入（Step B 是否吸收）与淘汰硬杠
- **零假阳退化硬杠（标尺 1）**：任何打算作为通用门槛写入 Step B 的原语，必须保留 **`Gold6 = 6/6`**；且对 `R183_B3` / `R185b_b5` 至少应实证拦截部分 `not_good` 卡而不大量误杀 `All12` / `NAMED_RESCUE_11`。
- **连续分位数单调性（标尺 2）**：在同池同刻度（`Focus_5m_120m` + `U_Gate2` + `Wait3R_No48` `2t`）下，某连续特征只有同时满足 **Spearman `rho > 0`**（或按理论方向单调，其中 `glide_ratio` 理论方向为负，越小越好）且 **`H1_2025` 与 `H2_2026` 两年 `Q5 - Q1` 同号**（对 `glide_ratio` 兼容显式 `L_glide == 0` vs `> 0` 分桶），才视为跨年有效连续因子。
- **二元过滤准入（标尺 2）**：某门控在对应池只有同时满足：
  1. `Pass` 组 `avg_2t_r > Reject` 组 `avg_2t_r` 且 `Pass` 组 `avg_2t_r > Base` 组 `avg_2t_r`（`Wait3R_No48` 与 `StepBE_No48` 至少主离场 `Wait3R_No48` 成立且 `StepBE_No48` 不同向崩坏）；
  2. `H1_2025` 与 `H2_2026` 均提升 `avg_2t_r`（非单年过拟合）；
  3. 总交易数保留合理覆盖（`>= 60%`）或能实质压低 `max_dd_2t_r` 从而提高 `eq15_2t_pct` 且不损失过量净 `R`（`sum_2t_r >= 70% Base`）；
  未同时达标的原语明确标**淘汰（不进 Step B）**。

---

## 4. P0 自检要求
1. 因果右截断：`DCE.p 60m`、`DCE.jm 15m`（`10/20` & `5/10`）各 6 截点（共 24 次序列对比）新输出原语结果与未截断全量序列严格 `0` 差。
2. 仿射镜像对称：`P' = 2 * median - P` 测 `DCE.p 60m/15m/1d` 与 `CFFEX.IM 60m`（`10/20` & `5/10`），全部连续特征相对误差 `<= 1e-11`（绝对差 `<= 1e-9`）、布尔特征 `0` 差。
3. 公共核心：`e08_backtest/core_v1` `17/17 OK`；报告数值核对 `verify_report_numbers_in_json(report_md, results) == (True, [])`。
