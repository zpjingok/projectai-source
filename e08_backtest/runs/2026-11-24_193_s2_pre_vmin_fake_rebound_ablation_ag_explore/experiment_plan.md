# Run 193 · S2 谷底前滑窗假反冲（`rebound_pre_vmin >= thr & not broke_s1_close_reb`）单变量消融实验方案

- **状态**: Pre-registered before execution
- **只读与数据锁边界**:
  - 严禁修改 [`scurve_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore/scurve_dual_track_engine.py)（Run 191）、Run 171..192 任何已有脚本或 `live_monitor/`。
  - **数据范围与数据锁**：仅国内 **`Design_2025_2026 ONLY`**（`2025-01-01T00:00:00+08:00` 至 `2026-11-20T02:00:00+08:00`，分段 `H1_2025 < 2026-01-01` vs `H2_2026 >= 2026-01-01`），**`Val_Look = 0`, `MT4_Look = 0`**。

---

## 1. 研究假说与预测
- **假说来源**：`MT4-007 (H3+C1)` 只读诊断显示，S2 谷底前 `MA_f` 先降后升反冲（`rebound_pre_vmin = max(vf[b] - min(vf[:b])) / v_max`，含 `S2` 首根 `a=0`）中，**仅当反冲期间价格未破 `S1` 最高收盘（高位横盘滑窗假抬头，`not broke_s1_close_reb`）** 时，在 `5/10/20 Track1_B4_5`（`reb>=0.10`: `14` 笔 `-10.65R`）与 `10/20/35 Track1_B4_10`（`reb>=0.10`: `30` 笔 `-3.37R`）一致呈现负期望；而真突破 `S1` 最高收盘（`broke_s1_close_reb=True`）在 `10/20/35` 为正期望赢家（`+5.36R/+0.488R`）。
- **实验前预测**：
  1. 若该机制在国内通用，则在 `Design_2025_2026` 上，被 `F1_FakeReb_10` 拦截的交易桶应表现为负期望（`avg_2t_r < 0`）或显著低于保留组，且优于不加 `not broke_s1_close_reb` 的裸对照 `F2_RawReb_10`；
  2. 需同时监控**“真实因果流式顺延效应”**：即当某波段在第 1 个触发 K 线 `j` 被拦掉后，后续 K 线是否再通过触发并进场（`Added` vs `Dropped`），以 `IndepTF K=1` 全盘净 `Δ2t_R`、`DD`、`Eq15%` 与 `H1/H2` 双正裁决是否值得采纳。

---

## 2. 六组单变量对照（固定离场 `Wait3R_No48` / `StepBE_No48` + `U_Gate2`）
所有变体在 Run 191 原版之上仅于 `(t0, t_pk, j)` 内叠加严格因果特征：
- `base`: Run 191 原版（零额外过滤）；
- `f1_fake_08`: 拦截 `rebound_pre_vmin >= 0.08 and (broke_s1_close_reb is False)`；
- `f1_fake_10`: 拦截 `rebound_pre_vmin >= 0.10 and (broke_s1_close_reb is False)`（**主候选**）；
- `f1_fake_12`: 拦截 `rebound_pre_vmin >= 0.12 and (broke_s1_close_reb is False)`；
- `f2_raw_10`: 拦截 `rebound_pre_vmin >= 0.10`（不含价格未破 `S1` 收盘限制的对照）；
- `f3_fake_any`: 拦截 `rebound_pre_vmin > 1e-9 and (broke_s1_close_reb is False)`（零容忍严格对照）。

---

## 3. 验收与选型标准
1. **P0**：与 Run 191 `Base` 扫描及 `Focus/Macro`（`5/10/20`, `10/20/35`, `IndepTF & SharedK1`）绝对 `0` 笔 / `0.0000R` 差；`24` 切点截断 `0` 差、`4` 序列仿射镜像 `0` 差、`core_v1 17/17 OK`。
2. **标尺 1（零盈亏）**：`Gold6` 必须严格保持 `6/6`、`All12` 与 `14` 队列 `65 good / 47 not_good` 不发生核心好样误杀。
3. **标尺 2（`Design_2025_2026` 15×9）**：
   - 分 `Track1_B4`、`Track2_b5`、`Combo_Base`（含 `Combo_T1Only` 仅滤轨 1 对照）在 `5/10/20` 与 `10/20/35` 报告 `Focus_5m_120m`、`Macro_240m_2d`、`All_9TF` 及全 `9` 单周期表现；
   - 既报 `Base` 现成流的 `Blocked vs Kept` 单变量分桶（对照 `reb>=0.10` 破 vs 未破 `S1` 收盘），更以**真正内联流式扫描**的 `Added vs Dropped` 净增益与 `H1/H2` 双正、回撤、`Eq15%` 综合决定：`ADOPT_F1_10_BOTH` / `ADOPT_F1_10_T1_ONLY` / `ADOPT_F1_10_5M_ONLY` / `KEEP_BASE`。
