# 会话纪要：广角过程视野升级 + CLI 四大防呆硬锁 + SOP 封口 + 6 样本 Stage 1 裸扫验收（2026-12-10）

## 1. 本轮锁定的核心改造与文件清单
全部改造严格遵守纯 OHLC、严格因果（`<= t*`）、多空仿射镜像与尺度不变（`< 1e-12`）、零自然钟点/日历硬编码（`D-75`）与 Stage 1 物理零盈亏铁律。

| 模块文件 | 关键变更 |
|---|---|
| `quant_lib/self_learner/phase3_atlas/wide_context_features.py` | ① `resolve_trajectory_window_bars(fms)` 升级为 `int(np.clip(round(2.4 * float(fms[2])), 48, 144))`（`5-10-20 -> 48`、`10-20-35 -> 84`、`20-35-50 -> 120`、`35-50-60 -> 144`）；② 32 维 `4x8` 轨迹 4 曲线正交化为 `fast_vel_scaled_atr` / `fm_gap_atr` / `ms_corridor_atr` / `slow_spine_vel_scaled_atr`，严格等权 `[0.25]*4`，统一用因果 `a_t = ATR14[t*]` 归一化；③ 同步更新 `TRAJECTORY_4_CURVE_NAMES` 与 `summarize_trajectory_derivatives` 行索引。 |
| `quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py` | ① 修复 `_eval_fsm_single_s`（`FSM_07`）：`S3/S4 -> +1.0`、`S2 -> -0.5`、`S0/S1/S5_POST_S_LINE -> 0.0`；② 注册通用慢线脊梁原语 `slow_ma_spine`（复用 `ma_primitives/line.py` + `arc.py`；因 `FSM_09` 已被 `box_ma_comp` 占用，注册为 `FSM_12`，别名 `("slow_ma_spine", "spine", "fsm_12")`）；③ 新增 `resolve_same_tier_timeframes`（`±1` 档周期隔离、日线独立）与 `select_per_anchor_quota_round_robin`；④ 将 G1~G4 启动硬锁与 `seed_preflight_diagnosis.json` 接入 `generate_native_stage1_alignment_queue`。 |
| `quant_lib/self_learner/phase3_atlas/live_bar_window_scanner.py` | ① 彻底移除 `H-Sign1/2` 异号硬杀门；② 统一为与 `strategy_native_distiller.py` 完全一致的等权 `18D(因果分位数) + 32D(广角轨迹) + 挂载 FSM` 多原型最近邻 `min_k D(x, a_k)`；③ 接入每锚点保底配额轮询（`min_quota = max(1, sample_size // (2 * len(anchors)))`）并记录 `nearest_anchor_id` 与 `d_fsm`；④ 将国内/MT4 2025 截点纳入 `compact_bars` 缓存签名防旧缓存复用。 |
| `quant_lib/self_learner/phase3_atlas/seed_fast_query.py` | ① 固化 4 把 `exit_code=2` 代码级硬锁：`ScaleMismatchError`（G1）、`SeedSelfRecallError`（G2）、`FsmZeroActivationError`（G3）、`StrategyPoolCoverageError`（G4）；② 自动生成并落盘《种子广角三层与状态机体检卡》（`seed_preflight_diagnosis.json` + 终端摘要，100% 因果 `<= t*` 且零盈亏）；③ `stage1-align` 全面打通多样本输入（`--sample-json` / `--anchor-seeds`）、显式 `--fms` 锁 / `--force-fms`、`--fsm-preset` / `--mount-regimes` / `--allow-zero-fsm`、`--all-timeframes`、fast-fail 预检；④ 移除 `run_stage1_align` 内误拷贝的 `>=2025` `LeakageGuardError`（保留于 `stage2` 与 `fast-triage`）；⑤ 为 Workbench 导出的 `live_*.json` 卡片标记 `exact_signal_anchor=True`（防止 `live_sp` 向右漂移 2 棒撞上 `S-0839`）。 |
| `quant_lib/self_learner/phase3_atlas/sample_loader.py` | ① `audit_sample_anchor` 计算右端跨度时，若存在 `>= 2` 条核心均线段（`< 120`），排除 `>= 120` 宏大背景线对右端跨度的拖尾干扰（修复 `S-0833` 因 `MA120/168` 触发 `span=19` 误阻断，核心 `10/20/35/50/60` 实际跨度为 `4 <= 4`）；② 支持 `exact_signal_anchor=True` 锁死 `live_*.json` 原始 `signal_time` 锚点。 |
| `AGENTS.md` / `docs/AGENT_SAMPLE_EVOLUTION_SOP.md` / `NOW.md` | 删除“CLI 缺能力改 CLI”开口条款，替换为新会话投喂样本零权限修改 `quant_lib/*.py` 与零权限新建临时脚本硬禁令；在 `SOP §1` 顶部固化 Step 1A（裸扫好图率 `>=70%`）→ Step 1B（老策略蒸馏过 G4）死顺序；`AGENTS.md` 41 行（`<=55`），`NOW.md` 22 行 / 5,440 字节（`<=60` 行 / `<=6144` 字节），明确 `>=2025` 实盘卡仅限 Stage 1 视觉查图。 |
| `quant_lib/self_learner/phase3_atlas/tests/test_sop_v31_evolution.py` | 更新 4 处已被新规约覆盖的旧断言（`UT-V21-01/03/09/13`），新增 5 项必补对抗单测：`test_preflight_g1_scale_mismatch_blocks`、`test_preflight_g2_unfinished_s_seed_never_self_killed`、`test_preflight_g3_zero_fsm_activation_blocks_and_s5_excluded`、`test_preflight_g4_low_strategy_seed_coverage_blocks`、`test_wide_angle_trajectory_causality_and_mirror_invariance`。 |

## 2. 冲突与环境实测披露（不隐瞒）
1. **`FSM_09` 编号冲突**：`FSM_FEATURE_REGISTRY` 中 `box_ma_comp` 已占用 `fsm_code="FSM_09"` 及别名 `"fsm_09"`。为避免覆盖现有冻结状态机，新增通用慢线脊梁 `slow_ma_spine` 注册为 **`FSM_12`**（别名 `slow_ma_spine / spine / fsm_12`，注册表共 `12` 个冻结状态机）。
2. **测试运行器**：工作区 `.venv/bin/python` 未安装 `pytest`，改用 `.venv/bin/python -m unittest quant_lib/self_learner/phase3_atlas/tests/test_seed_fast_query.py quant_lib/self_learner/phase3_atlas/tests/test_sop_v31_evolution.py -v` 全量执行，**25/25 通过（0 失败，0 错误，耗时 24.4 秒）**。

## 3. 真实 6 样本 Stage 1 裸扫验收结果（严格零盈亏，未跑 Stage 2）
- **执行命令**：
  ```bash
  .venv/bin/python -m quant_lib.self_learner.phase3_atlas.seed_fast_query stage1-align \
    --task-id wide_angle_6seeds_10_20_35_s1 \
    --sample-json S-0837,S-0839,S-0843,S-0833,live_KQ_i_SHFE_sp_30m_1796642100_short,live_KQ_i_CFFEX_IM_30m_1791451800_short \
    --fms 10-20-35 \
    --out-dir runs/v60_phase3_sample_atlas/wide_angle_6seeds_10_20_35_s1
  ```
- **产物路径**：
  - 体检卡 JSON：`runs/v60_phase3_sample_atlas/wide_angle_6seeds_10_20_35_s1/seed_preflight_diagnosis.json`
  - Workbench 看图队列：`strategy-research-v2/MR-模型复盘/research_queues/wide_angle_6seeds_10_20_35_s1_alignment_queue.json`
  - 会话哈希：`19729f9f6f925c6b`（`dev_2y`，严格 `<= 2024-12-31`，同档周期隔离 `10m,15m,30m,60m`）
- **召回漏斗（零盈亏）**：同尺标扫描 `1,343,738` → 过斜率/曲率门 `1,343,738`（0 硬杀）→ 非重叠去重 `8,630` → Top-500 精排 `500` → 输出 `20`。

### 《种子广角三层与状态机体检卡》（`--fms 10-20-35`，`W=84` 棒）
- 四锁：`G1=PASS | G2=PASS | G3=PASS | G4=N/A`
- 默认挂载状态机：`['box_ma_comp', 'seq_arc_cascade_v2', 'trend_youth_vigor', 'window_queue_pinch_v2']`（种子非零激活率 `62.5%`）

| 种子ID | 品种周期 | 方向 | 手绘核心MA | 手绘跨度/W | 快线速(起/谷/现) | 快中距(起/谷/现) | 中慢廊(起/峰/现) | 慢线脊梁速(起/中/现/均) | 自召回距 |
|---|---|---|---|---|---|---|---|---|---|
| `S-0837` | `KQ.i@CZCE.OI 30m` | short | `20,35,50` | `38/84` | `-0.79/-1.50/+0.36` | `-1.61/-1.61/-0.52` | `+0.72/+2.31/+1.34` | `-0.28/-0.59/+1.10/+0.07` | `0.000000` |
| `S-0839` | `KQ.i@SHFE.sp 30m` | short | `10,20,35,50,60` | `54/84` | `-0.13/-0.77/+0.48` | `+0.09/-0.75/-0.08` | `-1.91/+3.69/+2.13` | `-1.25/-0.30/+1.70/+0.41` | `0.000000` |
| `S-0843` | `CZCE.OI701 30m` | short | `20,35,50,60` | `39/84` | `-0.82/-0.96/+0.63` | `-2.25/-2.25/-0.16` | `+0.22/+2.57/+0.70` | `-0.70/-0.66/+1.21/+0.03` | `0.000000` |
| `S-0833` | `KQ.i@SHFE.ni 15m` | short | `10,20,35,50,60` | `71/84` | `-0.93/-0.93/+0.35` | `+0.45/-0.37/-0.04` | `-0.88/+2.09/+1.18` | `-1.71/+0.40/+1.02/+0.53` | `0.000000` |
| `live_KQ_i_SHFE_sp_30m_1796642100_short` | `KQ.i@SHFE.sp 30m` | short | 无手绘MA | `-/84` | `-0.52/-0.52/-0.02` | `+0.27/-1.05/+0.05` | `-2.31/+3.53/+2.50` | `-1.19/-0.25/+1.70/+0.42` | `0.000000` |
| `live_KQ_i_CFFEX_IM_30m_1791451800_short` | `KQ.i@CFFEX.IM 30m` | short | 无手绘MA | `-/84` | `-0.07/-0.72/+0.57` | `-0.77/-0.95/-0.21` | `+1.63/+3.28/+1.83` | `+0.78/-0.69/+1.58/+0.55` | `0.000000` |

### 全量 12 个冻结状态机（`FSM_01~FSM_12`）在 6 种子 `t*` 处激活体检
| 状态机ID | 编号 | 中文名 | 激活占比 | 推荐(`>=50%`) | 逐种子取值 |
|---|---|---|---|---|---|
| `trend_youth_vigor` | `FSM_01` | 趋势青春活力与鱼尾状态 | `6/6 (100%)` | YES | `6/6` 全为 `-1.0` |
| `seq_arc_cascade_v2` | `FSM_02` | 多级圆弧拱顶接力状态(v2) | `5/6 (83%)` | YES | `S-0833:0.0`，其余 `5/6` 全为 `+1.0` |
| `ma2035_orbit_v2` | `FSM_03` | 20-35双轨平行巡航状态(v2) | `6/6 (100%)` | YES | `6/6` 全为 `+1.0` |
| `macro_trend_bg` | `FSM_04` | 50-60细轨大背景托底状态 | `5/6 (83%)` | YES | `S-0837:0.0, S-0843:-1.0`，其余 `4/6` 为 `+1.0` |
| `window_queue_pinch_v2` | `FSM_05` | 外层队列退窗枯竭护栏(v2) | `4/6 (67%)` | YES | `S-0837/live_IM:0.0`，其余 `4/6` 为 `-1.0` |
| `ma_puff_shrink` | `FSM_06` | 呼吸囊张口与干净缩口状态 | `1/6 (17%)` | - | 仅 `S-0833:+1.0` |
| `single_ma_s` | `FSM_07` | 单均线S弯减速再拐状态 | `0/6 (0%)` | - | `6/6` 全为 `0.0`（修复 `S5` 后不再误报） |
| `kline_good_k` | `FSM_08` | 顺势实体好K原语状态 | `5/6 (83%)` | YES | `live_sp:0.0`，其余 `5/6` 全为 `+1.0` |
| `box_ma_comp` | `FSM_09` | 箱体均线压缩与破箱状态 | `0/6 (0%)` | - | `6/6` 全为 `0.0` |
| `climax_orbit_v2` | `FSM_10` | 贴轨稳态与离轨高潮状态(v2) | `1/6 (17%)` | - | 仅 `live_sp:+1.0` |
| `turtle_soup_v4` | `FSM_11` | 海龟汤勺子锚点扫损护栏(v4) | `1/6 (17%)` | - | 仅 `live_sp:+1.0` |
| `slow_ma_spine` | `FSM_12` | 慢线脊梁顺势直线或推进圆弧原语 | `6/6 (100%)` | YES | `6/6` 全为 `+1.0` |

### 裸扫 Top-20 队列明细与 `nearest_anchor_id` 分布
- **锚点分布**：`S-0833: 12`、`S-0837: 3`、`S-0843: 2`、`S-0839: 1`、`live_KQ_i_SHFE_sp_30m_1796642100_short: 1`、`live_KQ_i_CFFEX_IM_30m_1791451800_short: 1`（6 个锚点 100% 全部获得保底配额 `>= 1`）。
- **周期分布**：`10m: 7`、`15m: 6`、`30m: 5`、`60m: 2`（严格隔离于同档，0 跨档混入）。

| 排名 | 品种 | 周期 | 方向 | 最近锚点 | `d_final` | `d_traj` | `d_wide` | `d_fsm` |
|---|---|---|---|---|---|---|---|---|
| 1 | `KQ.i@SHFE.sn` | `10m` | long | `S-0837` | `0.16275` | `0.36371` | `0.12454` | `0.0` |
| 2 | `KQ.i@SHFE.ru` | `10m` | short | `S-0833` | `0.17047` | `0.40117` | `0.11023` | `0.0` |
| 3 | `KQ.i@CZCE.SA` | `15m` | short | `S-0843` | `0.17490` | `0.39426` | `0.13043` | `0.0` |
| 4 | `KQ.i@CZCE.OI` | `60m` | long | `S-0837` | `0.18660` | `0.41846` | `0.14133` | `0.0` |
| 5 | `KQ.i@CFFEX.IM` | `15m` | long | `S-0837` | `0.18847` | `0.44054` | `0.12487` | `0.0` |
| 6 | `KQ.i@DCE.jm` | `15m` | short | `S-0833` | `0.19367` | `0.45207` | `0.12894` | `0.0` |
| 7 | `KQ.i@DCE.lh` | `10m` | long | `S-0843` | `0.19407` | `0.44301` | `0.13919` | `0.0` |
| 8 | `KQ.i@DCE.p` | `30m` | long | `S-0833` | `0.19499` | `0.44023` | `0.14472` | `0.0` |
| 9 | `KQ.i@SHFE.ru` | `10m` | short | `S-0833` | `0.19549` | `0.47426` | `0.11222` | `0.0` |
| 10 | `KQ.i@SHFE.ru` | `30m` | long | `S-0833` | `0.19727` | `0.48536` | `0.10646` | `0.0` |
| 11 | `KQ.i@SHFE.ni` | `30m` | short | `S-0833` | `0.19918` | `0.46891` | `0.12865` | `0.0` |
| 12 | `KQ.i@SHFE.sp` | `10m` | short | `S-0833` | `0.20052` | `0.47455` | `0.12701` | `0.0` |
| 13 | `KQ.i@CZCE.SA` | `15m` | long | `S-0833` | `0.20064` | `0.48051` | `0.12140` | `0.0` |
| 14 | `KQ.i@SHFE.br` | `15m` | long | `S-0833` | `0.20165` | `0.47638` | `0.12856` | `0.0` |
| 15 | `KQ.i@CZCE.SA` | `60m` | short | `S-0833` | `0.20201` | `0.51993` | `0.08610` | `0.0` |
| 16 | `KQ.i@DCE.p` | `10m` | long | `S-0833` | `0.20205` | `0.46695` | `0.13919` | `0.0` |
| 17 | `KQ.i@SHFE.sp` | `15m` | short | `S-0833` | `0.20219` | `0.49958` | `0.10698` | `0.0` |
| 18 | `KQ.i@DCE.lh` | `10m` | short | `live_KQ_i_SHFE_sp_30m_1796642100_short` | `0.20792` | `0.49403` | `0.12973` | `0.0` |
| 19 | `XAUUSD` | `30m` | long | `S-0839` | `0.20920` | `0.48309` | `0.14450` | `0.0` |
| 20 | `XAUUSD` | `30m` | short | `live_KQ_i_CFFEX_IM_30m_1791451800_short` | `0.21648` | `0.51016` | `0.13927` | `0.0` |

## 4. 下一步唯一动作（暂停等待 ZPJ 核图）
1. 请 ZPJ 在 Workbench 打开 `wide_angle_6seeds_10_20_35_s1_alignment_queue.json` 核对 20 张裸扫图。
2. 若好图率 `>= 70%`，再按需决定：① 签发回执进 `<= 2024` Stage 2 解剖；② 进入 Step 1B 跑老策略 `distill-strategy`（过 G4 预检）；③ 若认为默认 Core-4 让 `S-0833`（`seq_arc_cascade_v2=0`）占 12/20 偏宽，可用体检卡暴露的高一致正向原语 `--mount-regimes slow_ma_spine,ma2035_orbit_v2,seq_arc_cascade_v2,kline_good_k` 零改代码重扫一次对照。
3. 未获 ZPJ 书面授权前，未执行任何 `git commit/push` 与 Stage 2 盈亏计算。
