# 2026-12-10 K-MA 84D 双尺度张量 + 相位包络 + 正向状态机 · 6 样本 Stage 1 重扫

## 结论
- 4 项改造全部落地；`phase3_atlas` 单测 75 条中 71 通过，4 条失败均在未改动文件（`test_fsm_runner_stop_dissector` 16/17/19、`test_v60_atlas` ut04，缺数据/已废缓存类），与本轮无关。
- 6 样本重扫状态 `INSUFFICIENT_TRUE_TWINS`：仅 8 个候选 `d_final <= 0.38`，未达 15 席稀缺门槛，**不凑数**。核图好图率未判定，待 ZPJ 看图。
- `d_rhythm` 仍 `0.59~0.69`（旧版 `0.508~0.701`），未显著下降；种子之间两两 `d_traj` 也达 `0.50~0.71`，说明 6 个种子在序时空间本身不聚类，包络/排序能锁住的上限有限。

## 漏斗（dev_2y，<= 2024-12-31）
- 同尺标扫描 1,343,738 → 过相位包络 31,721 → 因果去重 6,895 → 全量 84D 评估 6,895（`n_evaluated_for_traj == n_after_causal_non_overlap`，Top-500 已废除）→ 输出 8。
- 最近锚点分布：S-0837=3、S-0833=3、live_sp=1、live_IM=1、S-0839=0、S-0843=0（S-0833 不再霸榜 12/20，但 S-0839/S-0843 零席位，需观察）。

## 自适应相位包络（6 种子导出，种子 100% 通过）
- `kf_t >= +0.631`（种子 [+0.855, +1.497]）｜`km_t >= +0.703`（[+0.903, +1.421]）
- `pull_min_kf <= -0.686`（[-2.201, -1.079]）
- `min_wick_s >= -0.572`（[+0.113, +2.071]）｜`max_bar_tr <= 5.599`（[+2.525, +4.574]）
- 注意：`min_wick_s` 下界为负（种子 live_IM 仅 +0.113、S-0833 +0.236，容差 0.685 外扩），该条对刺穿慢线的票拦截力偏弱；这是“种子极值 + 外扩”规则的直接结果，未手改。

## 自动挂载正向状态机（12 个探测，pos_rate>=50%）
- 5 个达标：`ma2035_orbit_v2`(100%)、`slow_ma_spine`(100%)、`seq_arc_cascade_v2`(83%)、`kline_good_k`(83%)、`macro_trend_bg`(67%，但负向 17%)；Top-4 挂载前 4 个。
- 旧 Core-4 中 `trend_youth_vigor` 6/6 为 -1.0、`window_queue_pinch_v2` 负向 67%、`box_ma_comp` 全 0：已确认旧默认挂载是错配，现自动排除。

## Top-8 明细
| 排名 | 品种周期 | 方向 | d_final | d_traj | d_shape | d_rhythm | d_wide | d_fsm | 最近锚点 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | KQ.i@SHFE.ni 30m | long | 0.343 | 0.487 | 0.380 | 0.594 | 0.130 | 0.000 | S-0837 |
| 2 | KQ.i@DCE.jm 10m | long | 0.361 | 0.509 | 0.388 | 0.630 | 0.153 | 0.000 | S-0837 |
| 3 | KQ.i@CZCE.SA 10m | long | 0.367 | 0.515 | 0.416 | 0.615 | 0.158 | 0.000 | S-0833 |
| 4 | KQ.i@DCE.lh 15m | short | 0.375 | 0.520 | 0.416 | 0.624 | 0.185 | 0.000 | S-0837 |
| 5 | KQ.i@DCE.p 15m | short | 0.376 | 0.552 | 0.413 | 0.691 | 0.087 | 0.000 | S-0833 |
| 6 | KQ.i@GFEX.lc 30m | short | 0.376 | 0.534 | 0.421 | 0.646 | 0.147 | 0.000 | live_KQ_i_SHFE_sp_30m_179664 |
| 7 | KQ.i@SHFE.ru 10m | short | 0.377 | 0.536 | 0.429 | 0.644 | 0.143 | 0.000 | S-0833 |
| 8 | KQ.i@SHFE.sp 10m | long | 0.379 | 0.526 | 0.379 | 0.672 | 0.186 | 0.000 | live_KQ_i_CFFEX_IM_30m_17914 |

## 单测改动（`test_sop_v31_evolution.py`）
- 旧断言迁移：32D→84D、`_scan_single_fms` 返回 8 元组、权重模式字符串；`ut_v21_04` 的合成 XAUUSD 由 700 根增至 1300 根（84D 序时更严，700 根只够 11 个孪生，OILUSD 序列无有效通道）。
- 新增 4 条：`test_k_ma_84d_causality_mirror_and_scale_invariance`、`test_interval_wick_pierce_never_slips_between_sample_points`、`test_single_monster_spike_plus_flat_chop_penalized_vs_staircase_pullback`、`test_negative_fsm_values_do_not_pass_g3_or_hijack_anchor_quota`，全绿。

## 风险
- `git status` 显示 `strategy-research-v2/MR-模型复盘/research_queues/` 下 15 个旧队列文件为已删除状态，非本轮代码所为（本轮仅改 5 个源码文件），未做任何 git 操作，请自行确认是否误删。
- 序时距离量纲偏大（`d_shape` 常数 0.90、`d_rhythm` 常数 0.65 的饱和映射），0.38 稀缺阈值是旧口径遗留，是否放宽须 ZPJ 书面决定。

## 路径
- 队列：`{Q}`
- 体检卡与结果：`runs/v60_phase3_sample_atlas/wide_angle_6seeds_kma84_s1/`
