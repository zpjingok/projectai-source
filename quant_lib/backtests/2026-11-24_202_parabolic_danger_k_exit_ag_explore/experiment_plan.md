# Run 202 实验方案 · 极拉危险 K 离场几何公式与解耦动态离场回测（`exit`）

## 1. 研究目标与样本底座
- **问题来源**：ZPJ 提出 `47` 份 `STR-V2-0013`（`groups=['K>3']`）危险 K 样本（去重对应 `41` 个独立物理市场事件，覆盖 `3m..8d`，含国内期货、`SSE.000852` 与 `mt4:OILUSD`），直觉为“一波极拉之后因 MA 离太远感觉危险应出场，但出场后有时又损失后续趋势利润”。
- **既有策略库适配体检（D-77）**：`TS_MA5_Exhaust`（`quant_lib/exits/ma5_exhaust/v1.py`）仅覆盖 `11/47`、`MA_Spoon_v1_1`（`quant_lib/exits/ma_spoon/v1_1.py`）仅覆盖 `7/47`、`Unified_Exhaust_FSM`（Run 188）覆盖 `0/47`；因此新开独立分支 [`quant_lib/exits/parabolic_danger_k/`](../../exits/parabolic_danger_k/v1.py) 专门研究“单波极拉 + 层流破裂首 K”。

## 2. 数据范围、时间切分与硬锁（D-61 / D-72 / D-75）
- **数据区间**：仅限国内 `Design_2025_2026`（`2025-01-01 00:00` 至 `2026-11-20 02:00`，分段 `2026-01-01 00:00`），天勤 `15` 主连品种 × `9` 标准周期（`5m..2d` 共 `614,406` 根 K 线）。
- **硬锁**：**`Val_Look_Count_Increment = 0`**（`Val_Pre2025` 全程锁死），**`MT4_Look_Count_Increment = 0`**（P1 仅读取用户指定 `S-0692` 单一样本片段，不做外盘全市场扫描），**严禁修改 `live_monitor/` 与 `Run 196` 原文件**。
- **计算口径**：严格按连续 K 线棒序计算（`D-75`，仅留 `dt <= 0` 异常保护，禁用自然时间 `max_gap`），`p0 = float(c[0])` 原点平移确保仿射镜像严格对称。

## 3. 待检验的三种传感器刻画与五种解耦离场执行策略
- **三种传感器刻画（固定 `cooldown=4`）**：
  1. **`F1_ElasticSnapback`（主方案）**：双尺度橡胶带超伸（绝对 ATR 超伸 $d_{\text{ext},5}^* \ge 1.20 \land d_{\text{ext},10}^* \ge 1.80 \land I_5 \ge 2.80$ 或载体比无量纲超伸 $\Lambda_{10/20}^* \ge 2.00 \land d_{\text{ext},5}^* \ge 1.00 \land d_{\text{ext},10}^* \ge 1.20 \land I_5 \ge 2.40$）+ 高位层流破裂首 K（`k_break`）+ $C - M_5$ 回缩 $\ge 0.25\,\text{ATR}$。
  2. **`F2_KinematicLead`（速度领先对照）**：4 根价格爆发速度相对 `MA10` 速度领先比 $\ge 2.20$ + $v_P^{(4)} \ge 0.55$ + 回缩。
  3. **`F3_DetachedRunBreach`（连离破线对照）**：连续多根收盘脱离 `MA5` + $d_{\text{ext},10}^* \ge 1.60$ + `MA3` 保斜率临界价失守（$P_C(t) < P_C(t-3)$，D-71）。
- **锁定入场底座**：Run 196 `scurve_dual_track_engine_v2.py`（`5/10/20` 与 `10/20/35` × `Track1_B4` / `Track2_b5` / `Combo_Base` × `U_Gate2 >= 14 tick`），锁死入场单，在 `Wait3R_No48` 与 `StepBE_No48` 两把公用基准离场尺上做 `D-72` 两步配对：
  - `Base`（基线） vs `P1_DumpAll`（见危险 K 当根平全仓） vs `P2_BarRatchet`（抬损至危险 K 反向极值外 2t） vs `P3_Chandelier18_Disarm`（收紧至 `1.8 ATR` 吊灯 + 收盘创新高解除） vs `P4_ContextRouted_H1`（非顺大河快紧损 vs `WithRiver` 保 `MA10` 走廊底线） vs `P5_ContFailHalf_H3`（预警后二次延续失败破 `MA5` 平半仓）。

## 4. 事前预测与失败标准（跑前锁定）
- **预测 1（样本解剖）**：`F1_ElasticSnapback` 在 47 样本（`box + [-2,+2]`）覆盖率显著高于现有库（预期 $\ge 85\%$ vs 现有 $<25\%$），且不追求 `j=0` 调参（`D-74`）。
- **预测 2（直觉验证）**：`P1_DumpAll` 虽可能提高部分孤波兑现或胜率，但必然导致 `Top 5%` 肥尾留存率跌破 `95%`，实证解释“一见危险 K 就平仓会损失后续趋势利润”。
- **预测 3（晋级 vs 条件挂起）**：任一新离场执行策略只有在 `Design_2025_2026` 满足以下全部条件时才算胜出候选项：① `Top 5%` 肥尾留存率 $\ge 95\%$；② Step 3A 配对净 `2t R` 与策略减同离场随机 $\Delta\Delta R$ 呈正向改善（或按 `D-18` 同等回撤下收益提升）；③ Step 3B 流式 `IndepTF` 与 `SharedK1` 均无腾槽震荡恶化。若未全满足，按 `D-77` 如实归入**条件挂起池**并给出精确分背景诊断，绝不硬凑参数或改动实盘。

## 5. P0 硬审计清单
1. `quant_lib/exits/parabolic_danger_k/v1.py` AST 纯净审计（零跨 Run 导入、零 `max_gap`/日历时间过滤）；
2. 连续 `SMA`/`ATR14` 误差 `< 1e-9`；
3. `24` 切点右截断（含 2026 春节跳空）`0` 差；
4. `4` 序列仿射镜像 $P' = K - P$ 传感器与离场模拟器全 `0` 差；
5. `Base` 相对 Run 196 `results.json` 跨全部 `48` 个对比单元 `0` 笔 / `0.0000R` 误差；
6. `core_v1` 单元测试全部通过 & `verify_report_numbers_in_json` 100% 校验通过。
