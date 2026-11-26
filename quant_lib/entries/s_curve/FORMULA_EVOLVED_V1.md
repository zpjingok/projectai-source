# Unified Evolved S-Curve Entry Engine (`scurve_evolved_v1.py` · 进化 1 + 进化 2)

> **定位（零离场、零止损、纯连续 OHLC 棒序 `D-75 / D-78`）**：在不修改任何冻结模块的前提下，将两条最优互补脉络——**Run 196 `V2` 双轨引擎**（[`v2_dual_track_engine.py`](v2_dual_track_engine.py), `sha12=ab137549843c`）与**局部点火精筛状态机 `FSM v5`**（[`v5_ignition_refined.py`](../../regimes/multi_ma_s_fsm/v5_ignition_refined.py)）——整合为单一因果 S 弯入场家族。

---

## 1. 进化 1 (`Evo-1`)：`V2` 四轨去伪提纯与结构分档

1. **底座扫描**：按优先级 `("10_20_35", T1) > ("10_20_35", T2) > ("5_10_20", T1) > ("5_10_20", T2)` 执行因果 `cooldown = 3` 棒去重。
2. **双变量精准排雷 (`VETOED_V2`)**：
   - 调用 `score_event_stack_v4` 计算全 8 根均线方向数 `n_ma_pos`（`5..168`）及 9 项软瑕疵 `D1..D9` 掩码。
   - **Track-2 深 S 专属归一化**：因 `track2_b5` 设计允许深踩至 `MA20`，同时触发 `D4_counter_line_pb (bit 3)` 与 `D9_pierced_mid (bit 8)` 计为同源深回调特征，令 `eff_defects = n_defects - 1`（保住 `STR-V2-0012/S-0659` 标杆），若仍叠加其他环境/载体瑕疵（`D1/D2/D3/D5/D6/D7/D8`）则拒单。
   - **早熟嵌套 `5_10_20` 拦截**：`scale == "5_10_20"` 时调用 `eval_premature_5_10_20_guard`（`not a2l10 and v10_atr > 0 and v10_atr >= 1.50*max(v20_atr, 0) and g10_20[j] > g10_20[j-3]`），剔除 `JM 3m 09:30 / 14:21` 类大波未完提前抢跑单。
   - 触发任一：`is_premature_5_10_20` 或 `eff_defects >= 2` $\implies$ 归入 **`VETOED_V2`（踢除）**。
3. **干净信号结构分档**：
   - **`Tier_A_V2_ALIGNED`（全栈共振主核）**：`n_ma_pos >= 7` 且未被否决（同时标记 `[j-3..j]` 内是否获 `FSM T1+T2` 双引擎共识 `has_fsm_consensus`）。
   - **`Tier_B_V2_EARLY_REV`（干净首浪深反转）**：`n_ma_pos <= 6` 且未被否决（专抓外围均线尚未翻顺前的第 1 浪大级别反转）。

---

## 2. 进化 2 (`Evo-2`)：`V2` 点火基因提纯 `FSM v4 + InTrend` 互补路线 (`Tier_C`)

- **三选一刻画对比**：
  - **`M1`（选定主方案）**：在 `v4 (MS3 W1)` $\cup$ `in_trend (IT3)` 的 `T1_CORE / T2_GOOD` 触发棒上要求同时满足：
    $$\Delta_3\tilde{u}_m \ge -0.02,\quad \text{role\_drop} \le 0.55,\quad \Delta_{\text{turn}}\tilde{u}_f \ge 0.25,\quad r_{\text{turn}} \ge 0.16,\quad \tilde{u}_3 \ge 0.15$$
    命中全组 `15/15` 真实 `tianqin FSM+IT` 标杆并将 `hard_negatives` 漏放降为 `0`（截下 `WB_br_10m_1450` 中线失速与 `WB_ni_3m_1354` 微震颤假拐）。
  - **`M2`（未选 · `MA_m` 二次凸性 $R^2 \ge 0.96 \land c_2/M(1) \ge 0$）**：成熟巡航通道（如 `JM 5m 22:55`）二次曲率接近 0，直接照搬 `V2` 凸性会抹杀状态机独有的顺畅中继优势。
  - **`M3`（未选 · 触发 K 实体 $\ge 0.45\,\text{ATR}$）**：无法识别中线失速陷阱且会放大止损宽度。
- **严格因果补漏去重**：扫描 `10_20_35`（优先）与 `5_10_20`，剔除 `[j-3..j]` 内已被任何 `V2` 原生 4 轨命中的棒，经 3 棒因果冷却去重后输出 **`Tier_C_FSM_REFINED`**。

---

## 3. 双组装口径与适用边界

- **`mode="aligned_ac"`（全栈共振趋势口径）**：`Tier_A` + `Tier_C`（高同向共振趋势延续与中继，剔除逆外围首浪与废单）。
- **`mode="full_abc"`（全召回进化 S 弯）**：`Tier_A` + `Tier_C` + `Tier_B`（因果优先级 `Tier_A > Tier_C > Tier_B`）。
- **失效边界**：本模块仅负责纯价格 S 弯结构识别与分档（Gate 1+2 体检对象）；`Tier_B` 早段反转常见 `10K` 后减速（`r20-10` 偏平），进入 Gate-3 交易测试时应针对 `Tier A/C` 与 `Tier B` 配对不同节奏的离散出场。

---

## 4. `v2` 选项 A 解耦版（[`scurve_evolved_v2.py`](scurve_evolved_v2.py) · 剔除 `Tier_C_v4` + 可选 `G1` 温和初弯）

保持 `scurve_evolved_v1.py` 冻结不动，将 `Tier_C_IT`（`InTrend IT3 ∩ M1`）与 `Tier_C_v4` 完全拆离，并接入 `gentle_v4_probe.py` 的 `G1` 温和缓起筛选（`Tier_D_V4_G1`）：
- `"gold_a_it"`：`Tier_A + Tier_C_IT`（纯粹高纯度顺势共振核）。
- `"full_ab_it"`：`Tier_A + Tier_C_IT + Tier_B`（顺势核 + 趋势中继 + 干净首浪反转）。
- `"aligned_a_it_g1"` / `"full_ab_it_g1"`：在上述两档基础上额外加入 `v4 MS3 W1 T1+T2 ∩ G1`（优先级 `Tier_A > Tier_C_IT > Tier_D_V4_G1 > Tier_B`，统一 `±3` 棒因果去重）。

