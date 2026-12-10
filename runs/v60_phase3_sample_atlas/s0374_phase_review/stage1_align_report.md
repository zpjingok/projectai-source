[通道与阶段] 样本解剖 · 阶段 1（眼机对齐关 · 零盈亏禁区）
[1] 锚点与尺标锁定：
    - 对象 ID：s0374_phase_review | 品种周期：KQ.i@GFEX.lc 30m | 确认锚点 t*：1761129000 (tier1_main_judgment_time_inflection)
    - 锁定三线尺标：(10-20-35)（主池 0 跨尺标混入）| 过程轨迹窗口：锚点前 W = 84 根 K 线
    - 扫描源：dev_2y (<= 2024-12-31 compact OHLC base table) | 会话校验哈希：7f27a68ef348e556

[2] 召回漏斗与几何吻合度（<= 2024-12-31）：
    - 状态：OK | 同尺标扫描 794988 -> 过相位包络 794988 -> 因果去重 25639 -> 全量84D轨迹评估 25639 -> 输出 20
    - 种子 vs Top-10 几何均值核对：{"n_compared": 10, "seed_f_slope_norm": 0.165074, "top10_mean_f_slope_norm": 0.112378, "seed_f_curv_norm": 0.052092, "top10_mean_f_curv_norm": 0.01898, "seed_fm_gap_norm": 0.106152, "top10_mean_fm_gap_norm": 0.210805, "seed_fan_order_score": 0.958189, "top10_mean_fan_order_score": 0.996471, "top10_mean_d_traj": 0.470044, "top10_mean_d_shape": 0.35788, "top10_mean_d_rhythm": 0.582207, "top10_mean_d_wide_quantile": 0.163761, "top10_mean_d_fsm": 0.025, "top10_mean_d_final": 0.34203, "nearest_anchor_distribution": {"S-0374": 20}}
    - Top-K 最近锚点分布（nearest_anchor_id）：{"S-0374": 20}

=== 《种子广角三层与状态机体检卡》 (stage1_align | task=s0374_phase_review) ===
- 尺标锁定：--fms 10-20-35 (explicit=True) | 双尺度张量 84D(7x12) 远端 W=84 棒 / 近端 W_near=24 棒 | 扫描周期档：15m,30m,60m
- 挂载状态机（mode=auto_positive）：['seq_arc_cascade_v2', 'ma2035_orbit_v2', 'macro_trend_bg', 'box_ma_comp'] | 正向激活率(>0)：100.0% (单机最高 100.0% | 负向触发率 0.0%)
- 四锁状态：G1=PASS | G2=PASS | G3=PASS | G4=N/A

[1] 黄金种子 7 通道 K-MA 双尺度特征与手绘跨度核对（100% 因果 <= t*，零盈亏）：
| 种子ID | 品种周期 | 方向 | 手绘核心MA | 手绘跨度/W | t* K距快/中 | 回调K探快/中深 | 影线距慢垫 | 近端最大TR | 快线速(起/谷/现) | 快中距(起/谷/现) | 中慢廊(起/峰/现) | 慢线脊梁速(起/中/现/均) | 自召回距 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S-0374 | KQ.i@GFEX.lc 30m | long | 20,35,50,60 | 33/84 | +0.40/+0.51 | -1.04/-0.78 | +0.71 | 3.24 | +1.23/-0.92/+1.27 | -0.09/-0.85/+0.11 | +0.13/+2.42/+0.85 | -0.05/+3.89/+6.00/+3.63 | 0.000000 |

[1.5] 黄金样本簇相位包络锁：未启用（当前锚点数 M=1 < 3，仅按距离排序）。

[2] 全量冻结状态机（FSM_01~FSM_12）在黄金种子 t* 处正向/负向激活体检：
| 状态机ID | 编号 | 中文名 | 正向激活(>0) | 负向触发(<0) | 均值 | 推荐(>=50%) | 已挂载 | 逐种子取值 |
|---|---|---|---|---|---|---|---|---|
| trend_youth_vigor | FSM_01 | 趋势青春活力与鱼尾状态 | 0/1 (0%) | 1/1 (100%) | -1.00 | - | - | S-0374:-1.0 |
| seq_arc_cascade_v2 | FSM_02 | 多级圆弧拱顶接力状态(v2) | 1/1 (100%) | 0/1 (0%) | +1.00 | YES | MOUNT | S-0374:+1.0 |
| ma2035_orbit_v2 | FSM_03 | 20-35双轨平行巡航状态(v2) | 1/1 (100%) | 0/1 (0%) | +1.00 | YES | MOUNT | S-0374:+1.0 |
| macro_trend_bg | FSM_04 | 50-60细轨大背景托底状态 | 1/1 (100%) | 0/1 (0%) | +1.00 | YES | MOUNT | S-0374:+1.0 |
| window_queue_pinch_v2 | FSM_05 | 外层队列退窗枯竭护栏(v2) | 0/1 (0%) | 0/1 (0%) | +0.00 | - | - | S-0374:+0.0 |
| ma_puff_shrink | FSM_06 | 呼吸囊张口与干净缩口状态 | 0/1 (0%) | 0/1 (0%) | +0.00 | - | - | S-0374:+0.0 |
| single_ma_s | FSM_07 | 单均线S弯减速再拐状态 | 0/1 (0%) | 0/1 (0%) | +0.00 | - | - | S-0374:+0.0 |
| kline_good_k | FSM_08 | 顺势实体好K原语状态 | 0/1 (0%) | 0/1 (0%) | +0.00 | - | - | S-0374:+0.0 |
| box_ma_comp | FSM_09 | 箱体均线压缩与破箱状态 | 1/1 (100%) | 0/1 (0%) | +1.00 | YES | MOUNT | S-0374:+1.0 |
| climax_orbit_v2 | FSM_10 | 贴轨稳态与离轨高潮状态(v2) | 0/1 (0%) | 0/1 (0%) | +0.00 | - | - | S-0374:+0.0 |
| turtle_soup_v4 | FSM_11 | 海龟汤勺子锚点扫损护栏(v4) | 0/1 (0%) | 0/1 (0%) | +0.00 | - | - | S-0374:+0.0 |
| slow_ma_spine | FSM_12 | 慢线脊梁顺势直线或推进圆弧原语 | 1/1 (100%) | 0/1 (0%) | +1.00 | YES | - | S-0374:+1.0 |
- 正向高激活冻结状态机建议清单（pos_rate>=50%）：['seq_arc_cascade_v2', 'ma2035_orbit_v2', 'macro_trend_bg', 'box_ma_comp', 'slow_ma_spine']
    - 体检卡落盘：runs/v60_phase3_sample_atlas/s0374_phase_review/seed_preflight_diagnosis.json

[3] Workbench 已就绪看图队列：
    - 队列路径：/Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/s0374_phase_review_alignment_queue.json

[暂停待审] 请在 Workbench 核对图形是否与你眼中的形态/信号一致：
    - 回复「确认对齐」并签发 approved_for_stage2=true 回执 -> 解锁阶段 2 输出四维策略解剖 / L0-L4 双刀蒸馏面板；
    - 回复「不像 + 哪里不像」-> 转入模式 C 纯几何特征证盲。
