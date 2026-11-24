# Run 192 · 共享稳进块 B1 固定决策 K `atr[j]` 修复单变量消融实验方案

- **状态**: Pre-registered before execution
- **只读与数据锁边界**:
  - 严禁修改 [`scurve_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore/scurve_dual_track_engine.py)（Run 191）、Run 171..191 任何已有脚本、`ma_v4_7_rounded_turn_branch_package/` 或 `live_monitor/`。
  - **数据范围与数据锁**：标尺 3（盈亏）严格限定 **`Design_2025_2026 ONLY`**（`2025-01-01T00:00:00+08:00` 至 `2026-11-20T02:00:00+08:00`，分段 `H1_2025 < 2026-01-01` vs `H2_2026 >= 2026-01-01`），**`Val_Look = 0`, `MT4_Look = 0`**。

---

## 1. 待测单变量三版本定义（零门槛改动）

所有版本均作用于 Run 191 `_eval_single_ma_steady_pure(ctx, j, side, p, window_t0, window_tpk, tier)`，**不改动任何阈值数字**：

1. **`Base`（Run 191 原版）**：B1 内全部速度项与 `keep_ratio` / `v3_after` 均使用逐根动态 `atr[x]`（即 `_vel_at(ma, atr, side, x)`）。
2. **`A`（`B1_keep_fixed_atrj`）**：仅将 `_eval_single_ma_steady_pure` 内 `keep_ratio` 相关局部段（`v_all`、`v_s1`、`v3_after`）的分母从逐根动态 `atr[x]` 改为决策 K 固定 `atr_j = max(float(atr[j]), 1e-9)`；其余项（`steady_len`、`v_rec`、`v_last4`、`v_now`、`vm_s1`、`vm_s2`）保留原 `atr[x]`。严格因果、纯比率与无 ATR 归一化 `dMA` 严格等价。
3. **`B`（`B1_all_fixed_atrj`）**：将整个 `_eval_single_ma_steady_pure` 内全部速度项（`steady_len`、`v_rec`、`v_last4`、`v_now`、`v_all`、`v_s1`、`v3_after`、`vm_s1`、`vm_s2`）统一改用决策 K 固定 `atr_j`。

- **`20/35/50` 路由说明**：`Track1_B4(20, 35)` 通过共享 `_eval_single_ma_steady_mode(p=35)` 在 `Base / A / B` 上受控消融；`Track2_b5(20, 35, 50)` 按 Run 185b `f>=20` 路由（`_eval_large_scale_fm_tier_v2` 不调用 `_eval_single_ma_steady_pure`），故 `Track2_b5_20` 在三组下保持一致，`Track1_B4_20` 与 `Combo_20` 体现 `20/35` B1 修复净增量。

---

## 2. 四项验收标尺与准入准则

1. **样本核验**：
   - 验证 `STR-V2-0012/S-0599`（`GFEX.lc 120m 10/20/35 j=2173, t=1761127200`）在 `A / B` 下 `rm` 过线 `keep = 0.608`（`Base=0.572`）且整条 `Track1_B4` 救回通过。
   - 统计 `Gold6 (6)`、`All12 (12)`、`NAMED_RESCUE_11 (11)` 与指定 `8` 个 `STR-V2-0012` 样本（`S-0175, S-0527, S-0528, S-0566, S-0599, S-0620, S-0687, S-0716`）在原周期 `20/35/50` 与高一周期 `10/20/35`、`5/10/20` 上的命中变化。
2. **坏卡回流尺**：
   - 核查 `.backup_research_queues/` 14 队列（`65 good / 47 not_good`，忽略未标卡）及反例集在 `(5/10/20, 10/20/35)` 与 `(20/35/50)` 下是否出现新增回流误报，并逐条列出所有变化卡号。
3. **盈亏与配对归因尺（`Design_2025_2026`, 固定离场与统一止损 `U_Gate2`）**：
   - 按 `5/10/20`、`10/20/35`、`20/35/50` 严分账报告 `Track1_B4`、`Track2_b5` 与同事件去重并集 `Combo_Base` 的 `Focus_5m_120m`、`Macro_240m_2d` 及 **`9` 个单周期（`5m..2d`）** 笔数、扣 `1t / 2t` 净 `R` 与回撤 `DD`（主离场 `Wait3R_No48`，辅 `StepBE_No48`）。
   - 将 `A vs Base`、`B vs Base` 相对变化**拆为纯粹“新增交易（Added）”与“消失交易（Dropped）”**两桶（同时在原始 `U_Gate2` 信号集与 `IndepTF K=1` 组合实盘流两口径验证 `Sum(Var) - Sum(Base) == Sum(Added) - Sum(Dropped)`），检查 `1t/2t` 净 `R`、`avg_r`、`WR` 及 `H1_2025 / H2_2026` 稳定性。
4. **选型判定**：必须同时满足 ① 救回 `S-0599 @120m (j=2173)` 且保 `Gold6=6/6`；② 历史坏卡回流可控（不因大面积放松坏单获利）；③ `Design_2025_2026` 综合净新增盈利 `Added - Dropped > 0` 且不恶化主轨道风险收益比与跨年双正。否则按实证选出 `KEEP_BASE`、`ADOPT_A` 或 `ADOPT_B`。
