# 2026-11-22 Run 181：纯原始峰 $O_{\text{eq}}$ + 全窗 $\kappa_{\text{ratio}}$ 口径修正与 `R180` 盲审三修及 `41` 样本全盘点（零盈亏 `D-59`）

## 1. 核心决策与修改范围
- **严禁原地改写 Run 180 已哈希脚本**：[`smooth_scurve_relvel_lego.py`](../../e08_backtest/runs/2026-11-22_180_smooth_scurve_relvel_damping_ag_explore/smooth_scurve_relvel_lego.py)（`sha12=ed7f9d411e36`）与 [`run180_smooth_scurve_relvel_damping_explore.py`](../../e08_backtest/runs/2026-11-22_180_smooth_scurve_relvel_damping_ag_explore/run180_smooth_scurve_relvel_damping_explore.py)（`sha12=d8ecd7f7b369`）哈希未动，所有修复顺延至 **Run 181**（[`pure_raw_scurve_lego.py`](../../e08_backtest/runs/2026-11-22_181_pure_raw_oeq_kappa_r2_ag_explore/pure_raw_scurve_lego.py), `sha12=2b2f8c6f65e5`；[`run181_pure_raw_oeq_kappa_r2_explore.py`](../../e08_backtest/runs/2026-11-22_181_pure_raw_oeq_kappa_r2_ag_explore/run181_pure_raw_oeq_kappa_r2_explore.py), `sha12=3dca884cd2d4`）。
- **O_eq 与 κ_ratio 口径三修**：
  1. `tpk` 由纯原始价差 `argmax(MA_f - MA_m)` 锁峰，消除 `42.0%`（`225/536`）`ATR` 峰移位；去掉 `pk_g_atr >= 0.98` 及 `max_pk_g_atr_cap`（仅留 `>= 0.45` 微米噪底，避免 `S-0393` 在 `atr[j]` 收窄时 `3.062 > 3.00` 被误杀），`min_retrace` 切为纯价差口径 `0.08`（`B3`）/ `0.28`（`B4`）。
  2. 删去与 $O_{\text{eq}}$ 共线的 `rel_s1_mean / rel_vmax` 硬门槛，改以无 `ATR` 的 $O_{\text{eq}} \ge 1.55$（`B3`）/ $1.62$（`B4`）主导走廊张力，并保留 `use_rel_vel` 做单变量消融。
  3. 补齐 `[t0..j]` 全窗速率以包含交叉后首根加速度 $a_{t_0+1}$，将 `B4` 的 `max_kappa` 放宽回 `0.78`（脱离 `0.625` 紧卡边）及 `max_vr = 0.02`（同时救回 `R176_11` 与 `S-0475`、`S-0388`）。
- **`smooth_scurve_relvel_ma1020_r1`（`1 good / 3 not_good`）三项几何修补**：
  1. 拦 `#12`：`s2_mid_twobar_rerally`（阶段 2 谷底前连续 2 根反弹至 $\ge 0.30 v_{\max}$、涨幅 $\ge 0.10 v_{\max}$ 后再回落）。
  2. 拦 `#10` 保 `R177_05`：`s1_ruler_straight`（`s1 >= 7*(f/10)` 且前段未降速 `min_pre_pk_ratio >= 0.80` 并 `r2_F > 0.9985`）。
  3. 拦 `#02` 保 `#17`：`rigid_straight_ma20_triangle`（`neg_s2 >= 6*(f/10)` 且占阶段 2 $\ge 70\%$ 时，要求 `max(vm_s2/vm_s1, vm_s2_tail/vm_s2_head) >= 1.45`）。
  4. `tail_accel_s1 > 0` 门控限制在 `(crown_ratio > 0.62 or two_bar_reclimb)`，避免纯峰后移误杀 `R176_04/11/16/18`。

## 2. 关键实测数字
- **P0**：`30` 截断点 `0` 差；`5` 序列镜像（`B3=391, B4=99` 信号）`0` 差。
- **Core12**：`Gold6 @0` `B4/B5 = 6/6`，`All12 @0` `B3 = 12/12`（`B4 = 8/12`）。
- **全部 `41` 份 `STR-V2-0012` 样本盘点**：`MA10-20` 组 **`14/14 (100%)`**（`Gold6 6/6 @0` + `Ext8 7/8 @0, 8/8 ±1`）；`MA5-10` 组切至 `(5,10)` 命中 `5/9`；大刻度/极浅组切至 `(20,35)/(5,10)` 命中 `2/18`。
- **8 队列全零坏卡漏放（`0/27`）**：`R180` `1/1 good / 0/3 bad`；`R179` `9/9 good / 0/9 bad`；`R176` `13/13 good B3 / 10/13 B4 / 0/7 bad`；`R177` `2/2 good B3`；`D1 0/5`；`R175 0/3`。
- **`40` 序列（`92,710` K）单变量消融**：`PureOeq (B3=345, B4=145)` vs `+RelVel (334, 140)` vs `LegacyATRPeak (322, 116)`；漏斗 `2166 -> 749 -> 345 -> 145 -> 91`（未重历史候选 `45` 个）。
- **新盲审队列**：[`smooth_scurve_pure_oeq_ma1020_r2.json`](../../strategy-research-v2/MR-模型复盘/research_queues/smooth_scurve_pure_oeq_ma1020_r2.json)（`20/20` 校验通过，`R=None`）。

## 3. 已作废（`[ABANDONED]`）
- `[ABANDONED]` Run 180 的 `tpk_atr = argmax(G/ATR)`、`diff(vf_w)` 漏首棒 `a[t0+1]`、`B4` 过紧阈值 `max_kappa=0.625 / min_o_eq=1.75` 以及 `eval_pair_raw_corridor` 初稿中的 `max_pk_g_atr_cap=3.00`（误杀 `S-0393`）。

## 4. 下一步
- 请 ZPJ 在研究台复审新导出队列 [`smooth_scurve_pure_oeq_ma1020_r2.json`](../../strategy-research-v2/MR-模型复盘/research_queues/smooth_scurve_pure_oeq_ma1020_r2.json)（`20` 卡纯 `MA10-20`）；若两线底座通过盲审，下一轮叠加 `MA20-35` 成弧/首浪关系（`#52` `STATE_ARC_BUILD`）与 `MA5` 先导积木组装完整三线/四线启动策略。
