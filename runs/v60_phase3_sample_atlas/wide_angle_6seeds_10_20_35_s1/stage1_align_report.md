[通道与阶段] 样本解剖 · 阶段 1（眼机对齐关 · 零盈亏禁区）
[1] 锚点与尺标锁定：
    - 对象 ID：wide_angle_6seeds_10_20_35_s1 | 品种周期：KQ.i@CZCE.OI,KQ.i@SHFE.sp,CZCE.OI701,KQ.i@SHFE.ni,KQ.i@CFFEX.IM 30m,15m | 确认锚点 t*：1796682600 (tier1_main_judgment_time_inflection)
    - 锁定三线尺标：(10-20-35)（主池 0 跨尺标混入）| 过程轨迹窗口：锚点前 W = 84 根 K 线
    - 扫描源：dev_2y (<= 2024-12-31 compact OHLC base table) | 会话校验哈希：19729f9f6f925c6b

[2] 召回漏斗与几何吻合度（<= 2024-12-31）：
    - 状态：OK | 同尺标扫描 1343738 -> 过斜率门 1343738 -> 过曲率门 1343738 -> 去重 8630 -> Top-500 精排 500 -> 输出 20
    - 种子 vs Top-10 几何均值核对：{"n_compared": 10, "seed_f_slope_norm": 0.113215, "top10_mean_f_slope_norm": 0.094515, "seed_f_curv_norm": 0.008284, "top10_mean_f_curv_norm": 0.038399, "seed_fm_gap_norm": -0.519132, "top10_mean_fm_gap_norm": -0.185194, "seed_fan_order_score": 1.42426, "top10_mean_fan_order_score": 1.234169, "top10_mean_d_traj": 0.431308, "top10_mean_d_shape": 0.298934, "top10_mean_d_rhythm": 0.593099, "top10_mean_d_wide_quantile": 0.126293, "top10_mean_d_fsm": 0.0, "top10_mean_d_final": 0.185867, "nearest_anchor_distribution": {"S-0837": 3, "S-0839": 1, "S-0843": 2, "S-0833": 12, "live_KQ_i_SHFE_sp_30m_1796642100_short": 1, "live_KQ_i_CFFEX_IM_30m_1791451800_short": 1}}
    - Top-K 最近锚点分布（nearest_anchor_id）：{"S-0837": 3, "S-0839": 1, "S-0843": 2, "S-0833": 12, "live_KQ_i_SHFE_sp_30m_1796642100_short": 1, "live_KQ_i_CFFEX_IM_30m_1791451800_short": 1}

=== 《种子广角三层与状态机体检卡》 (stage1_align | task=wide_angle_6seeds_10_20_35_s1) ===
- 尺标锁定：--fms 10-20-35 (explicit=True) | 广角窗口 W=84 棒 | 扫描周期档：10m,15m,30m,60m
- 挂载状态机：['box_ma_comp', 'seq_arc_cascade_v2', 'trend_youth_vigor', 'window_queue_pinch_v2'] | 种子非零激活率：62.5%
- 四锁状态：G1=PASS | G2=PASS | G3=PASS | G4=N/A

[1] 黄金种子广角三层特征与手绘跨度核对（100% 因果 <= t*，零盈亏）：
| 种子ID | 品种周期 | 方向 | 手绘核心MA | 手绘跨度/W | 快线速(起/谷/现) | 快中距(起/谷/现) | 中慢廊(起/峰/现) | 慢线脊梁速(起/中/现/均) | 自召回距 |
|---|---|---|---|---|---|---|---|---|---|
| S-0837 | KQ.i@CZCE.OI 30m | short | 20,35,50 | 38/84 | -0.79/-1.50/+0.36 | -1.61/-1.61/-0.52 | +0.72/+2.31/+1.34 | -0.28/-0.59/+1.10/+0.07 | 0.000000 |
| S-0839 | KQ.i@SHFE.sp 30m | short | 10,20,35,50,60 | 54/84 | -0.13/-0.77/+0.48 | +0.09/-0.75/-0.08 | -1.91/+3.69/+2.13 | -1.25/-0.30/+1.70/+0.41 | 0.000000 |
| S-0843 | CZCE.OI701 30m | short | 20,35,50,60 | 39/84 | -0.82/-0.96/+0.63 | -2.25/-2.25/-0.16 | +0.22/+2.57/+0.70 | -0.70/-0.66/+1.21/+0.03 | 0.000000 |
| S-0833 | KQ.i@SHFE.ni 15m | short | 10,20,35,50,60 | 71/84 | -0.93/-0.93/+0.35 | +0.45/-0.37/-0.04 | -0.88/+2.09/+1.18 | -1.71/+0.40/+1.02/+0.53 | 0.000000 |
| live_KQ_i_SHFE_sp_30m_1796642100_short | KQ.i@SHFE.sp 30m | short | 无手绘MA | -/84 | -0.52/-0.52/-0.02 | +0.27/-1.05/+0.05 | -2.31/+3.53/+2.50 | -1.19/-0.25/+1.70/+0.42 | 0.000000 |
| live_KQ_i_CFFEX_IM_30m_1791451800_short | KQ.i@CFFEX.IM 30m | short | 无手绘MA | -/84 | -0.07/-0.72/+0.57 | -0.77/-0.95/-0.21 | +1.63/+3.28/+1.83 | +0.78/-0.69/+1.58/+0.55 | 0.000000 |

[2] 全量冻结状态机（FSM_01~FSM_12）在黄金种子 t* 处纯形态激活体检：
| 状态机ID | 编号 | 中文名 | 激活占比 | 推荐(>=50%) | 逐种子取值 |
|---|---|---|---|---|---|
| trend_youth_vigor | FSM_01 | 趋势青春活力与鱼尾状态 | 6/6 (100%) | YES | S-0837:-1.0, S-0839:-1.0, S-0843:-1.0, S-0833:-1.0, live_KQ_i_SHFE_sp_30m_1796642100_short:-1.0, live_KQ_i_CFFEX_IM_30m_1791451800_short:-1.0 |
| seq_arc_cascade_v2 | FSM_02 | 多级圆弧拱顶接力状态(v2) | 5/6 (83%) | YES | S-0837:+1.0, S-0839:+1.0, S-0843:+1.0, S-0833:+0.0, live_KQ_i_SHFE_sp_30m_1796642100_short:+1.0, live_KQ_i_CFFEX_IM_30m_1791451800_short:+1.0 |
| ma2035_orbit_v2 | FSM_03 | 20-35双轨平行巡航状态(v2) | 6/6 (100%) | YES | S-0837:+1.0, S-0839:+1.0, S-0843:+1.0, S-0833:+1.0, live_KQ_i_SHFE_sp_30m_1796642100_short:+1.0, live_KQ_i_CFFEX_IM_30m_1791451800_short:+1.0 |
| macro_trend_bg | FSM_04 | 50-60细轨大背景托底状态 | 5/6 (83%) | YES | S-0837:+0.0, S-0839:+1.0, S-0843:-1.0, S-0833:+1.0, live_KQ_i_SHFE_sp_30m_1796642100_short:+1.0, live_KQ_i_CFFEX_IM_30m_1791451800_short:+1.0 |
| window_queue_pinch_v2 | FSM_05 | 外层队列退窗枯竭护栏(v2) | 4/6 (67%) | YES | S-0837:+0.0, S-0839:-1.0, S-0843:-1.0, S-0833:-1.0, live_KQ_i_SHFE_sp_30m_1796642100_short:-1.0, live_KQ_i_CFFEX_IM_30m_1791451800_short:+0.0 |
| ma_puff_shrink | FSM_06 | 呼吸囊张口与干净缩口状态 | 1/6 (17%) | - | S-0837:+0.0, S-0839:+0.0, S-0843:+0.0, S-0833:+1.0, live_KQ_i_SHFE_sp_30m_1796642100_short:+0.0, live_KQ_i_CFFEX_IM_30m_1791451800_short:+0.0 |
| single_ma_s | FSM_07 | 单均线S弯减速再拐状态 | 0/6 (0%) | - | S-0837:+0.0, S-0839:+0.0, S-0843:+0.0, S-0833:+0.0, live_KQ_i_SHFE_sp_30m_1796642100_short:+0.0, live_KQ_i_CFFEX_IM_30m_1791451800_short:+0.0 |
| kline_good_k | FSM_08 | 顺势实体好K原语状态 | 5/6 (83%) | YES | S-0837:+1.0, S-0839:+1.0, S-0843:+1.0, S-0833:+1.0, live_KQ_i_SHFE_sp_30m_1796642100_short:+0.0, live_KQ_i_CFFEX_IM_30m_1791451800_short:+1.0 |
| box_ma_comp | FSM_09 | 箱体均线压缩与破箱状态 | 0/6 (0%) | - | S-0837:+0.0, S-0839:+0.0, S-0843:+0.0, S-0833:+0.0, live_KQ_i_SHFE_sp_30m_1796642100_short:+0.0, live_KQ_i_CFFEX_IM_30m_1791451800_short:+0.0 |
| climax_orbit_v2 | FSM_10 | 贴轨稳态与离轨高潮状态(v2) | 1/6 (17%) | - | S-0837:+0.0, S-0839:+0.0, S-0843:+0.0, S-0833:+0.0, live_KQ_i_SHFE_sp_30m_1796642100_short:+1.0, live_KQ_i_CFFEX_IM_30m_1791451800_short:+0.0 |
| turtle_soup_v4 | FSM_11 | 海龟汤勺子锚点扫损护栏(v4) | 1/6 (17%) | - | S-0837:+0.0, S-0839:+0.0, S-0843:+0.0, S-0833:+0.0, live_KQ_i_SHFE_sp_30m_1796642100_short:+1.0, live_KQ_i_CFFEX_IM_30m_1791451800_short:+0.0 |
| slow_ma_spine | FSM_12 | 慢线脊梁顺势直线或推进圆弧原语 | 6/6 (100%) | YES | S-0837:+1.0, S-0839:+1.0, S-0843:+1.0, S-0833:+1.0, live_KQ_i_SHFE_sp_30m_1796642100_short:+1.0, live_KQ_i_CFFEX_IM_30m_1791451800_short:+1.0 |
- 高激活冻结状态机建议清单（>=50%）：['trend_youth_vigor', 'ma2035_orbit_v2', 'slow_ma_spine', 'seq_arc_cascade_v2', 'macro_trend_bg', 'kline_good_k', 'window_queue_pinch_v2']
    - 体检卡落盘：runs/v60_phase3_sample_atlas/wide_angle_6seeds_10_20_35_s1/seed_preflight_diagnosis.json

[3] Workbench 已就绪看图队列：
    - 队列路径：/Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/wide_angle_6seeds_10_20_35_s1_alignment_queue.json

[暂停待审] 请在 Workbench 核对图形是否与你眼中的形态/信号一致：
    - 回复「确认对齐」并签发 approved_for_stage2=true 回执 -> 解锁阶段 2 输出四维策略解剖 / L0-L4 双刀蒸馏面板；
    - 回复「不像 + 哪里不像」-> 转入模式 C 纯几何特征证盲。
