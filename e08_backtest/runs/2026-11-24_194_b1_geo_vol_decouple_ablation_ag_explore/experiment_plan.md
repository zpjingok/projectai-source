# Run 194 · 想法池 `#61`：B1 纯几何斜率保持率与显式波动率门控解耦单消融方案

- **状态**: Pre-registered before execution
- **只读与数据锁边界**:
  - 严禁修改 [`scurve_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore/scurve_dual_track_engine.py)（Run 191）、Run `171..193` 任何脚本或 `live_monitor/`。
  - **数据范围与数据锁**：国内 **`Design_2025_2026 ONLY`**（`2025-01-01T00:00:00+08:00` 至 `2026-11-20T02:00:00+08:00`，分段 `H1_2025 < 2026-01-01` vs `H2_2026 >= 2026-01-01`），**`Val_Look = 0`, `MT4_Look = 0`**。

---

## 1. 解耦设计（修复 Run 192 的两个已知缺陷）

Run 192 证明直接用 `atr[j]` 替换 `_eval_single_ma_steady_pure` 会：① 在 `atr[j]` 升高时误拉低 `smooth_decel_ok` 绝对地板（误杀 `S-0659`）；② 抹掉暗含的“回调缩波蓄势”红利（丢 `118` 笔 `+50.63R`）并漏进“末端扩波追单”。本轮按想法池 `#61` **严格解耦**：

1. **纯几何保持率 `keep_geo`（零 `ATR`）**：
   - 在 `[t_start..j]` 上计算原始单步斜率 `dMA_raw[x] = side * (ma[x] - ma[x-1])`；
   - `keep_geo = min(dMA_raw[idx_pk_raw:]) / max(dMA_raw[idx_pk_raw], 1e-12)`；
   - 保留 `Base` 原有动态速度 `smooth_decel_ok`、`drop_after >= 0.075` 与 `dead_flat_s1_then_kink`（避免 `atr[j]` 扭曲绝对地板误杀 `S-0659`）。
2. **显式独立波动率门控（三组对照刻画）**：
   - `V1 (v1_atr_j_vs_pk)`: `atr[j] / atr[t_start + idx_pk_raw]`（决策 K 相对纯几何斜率峰值处的波动率扩张比，直接显式对应 `Base` 暗含项）；
   - `V2 (v2_s2_vs_s1_atr)`: `mean(atr[t_pk..j]) / mean(atr[t0..t_pk])`（波段级 `S2` 回调段相对 `S1` 脉冲段的均值波动率收缩比）；
   - `V3 (v3_j_vs_tpk_atr)`: `atr[j] / atr[t_pk]`（仅作 `5` 分位连续诊断参考）。

---

## 2. 十组消融变体定义（固定离场 `Wait3R_No48` / `StepBE_No48` + `U_Gate2`）

| 变体 ID | 保持率口径与门槛 | 显式波动率门控 | 设计意图 |
|---|---|---|---|
| `base` | `keep_dyn >= 0.58 / 0.575` | 无 | Run 191 原版零误差基准 |
| `g0_pure_geo` | `keep_geo >= 0.58 / 0.575` | 无 | 纯无 ATR 几何保持率（零绝对地板扭曲） |
| `g0_v1_115` | `keep_geo >= 0.58 / 0.575` | `V1 <= 1.15` | 纯几何 + 温和禁末端扩波（放行微扩 `S-0599` 类） |
| `g0_v1_105` | `keep_geo >= 0.58 / 0.575` | `V1 <= 1.05` | 纯几何 + 严格禁末端扩波 |
| `g0_v2_110` | `keep_geo >= 0.58 / 0.575` | `V2 <= 1.10` | 纯几何 + 波段级 `S2/S1` 波动收缩（救 `S-0599` 并拦末端扩波） |
| `g1_relax42` | `keep_geo >= 0.42` | 无 | 宽松纯几何门槛（源 Run 185 `raw_keep>=0.42`）+ 作 `5` 分位母池 |
| `g1_relax42_v1_105` | `keep_geo >= 0.42` | `V1 <= 1.05` | 用显式波动收缩替代高保持率门槛，检验缩波好单如 `R179` 是否回归 |
| `g1_relax42_v1_115` | `keep_geo >= 0.42` | `V1 <= 1.15` | 同上，较宽容忍 |
| `g1_relax42_v2_105` | `keep_geo >= 0.42` | `V2 <= 1.05` | 宽松纯几何 + 波段级 `S2/S1` 严格收缩 |
| `base_v2_110` | `keep_dyn >= 0.58 / 0.575` | `V2 <= 1.10` | 直接给 `Base` 叠加 `S2/S1` 波动收缩门，验证纯增量 |

---

## 3. 验收与选型准则
1. **样本核验**：`Gold6 = 6/6`、`All12 = 12/12`（检查 `g0_pure_geo` 是否修复 `S-0659` 且各变体对 `S-0599 @120m j=2173` 与 `14` 队列 `65 good / 47 not_good` 的影响）。
2. **`5` 分位单调性检验**：在 `g1_relax42`（宽松纯几何池）与 `base` 上分别检验 `keep_geo`、`V1`、`V2`、`V3` 五分位盈利分布，验证纯几何保持率与波动率收缩各自真实的单调性贡献。
3. **盈亏与配对归因裁决**：至少在主推组合（`5/10/20 Track1_B4_5` 与 `10/20/35 Combo_Base_10`）上相对 `Base` 实现净增盈利 `Added - Dropped > 0`、`H1/H2` 稳健且不恶化 `DD/Eq15%`，且具备跨参数档一致性方可建议替换 `Base`；否则保留 `Base`（`KEEP_BASE`）。
