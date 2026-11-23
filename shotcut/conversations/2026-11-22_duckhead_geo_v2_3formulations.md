# 2026-11-22 会话记录（Run 175 -> 已由 Run 176 替代）：老鸭头三刻度纯几何三刻画对比（`duckhead_geo_v2_r1` 盲审未过，已转入四层积木架构）

> **[ABANDONED / 已由 Run 176 替代]**：本轮 `G2_CurvatureContrast` 在 `duckhead_geo_v2_r1` 30 卡盲审中仅获 `5 good / 3 not_good / 22 跳过`（因放宽 `pk_g` 至 `0.50 ATR`、混入 `Shallow` 与一阶段超长/二波走老形态）。ZPJ 随后指示彻底换脑，拆解为四层独立可插拔积木（`Block 1: MA10×20 S弯 + 启动时间窗` → `Block 2: MA20×35 真启动承托` → `Block 3: MA5 先穿牵引与四线共振` → `Block 4: MA35-60 宏观走廊分层`），详见最新会话记录 [2026-11-22_run176_ma1020_lego_blocks_and_onset_time_law.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-11-22_run176_ma1020_lego_blocks_and_onset_time_law.md)。

## 1. 核心决定与验证状态
- **阶段边界**：严格执行 `D-59` 纯几何形态识别（零盈亏、零回测、`Val_Look=0`、`MT4_Look=0`），覆盖 `5-10-20`、`10-20-35`、`20-35-60` 三档刻度，纯 OHLC + 纯 SMA（零 EMA、零成交量/持仓量）。
- **选定主力方案**：**`G2_CurvatureContrast`**（[duckhead_geo_v2.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_175_duckhead_geo_3formulations_ag_explore/duckhead_geo_v2.py)，`sha12=c53b78a9f478`）——在 `d1_diff_breathing_r1` 5 张 `not_good` 坏卡实现 **`0/5`** 清零（`D1` 为 `5/5`）、`STR-V2-0012/S-0655` 平行对照组 **`0/1`** 拒绝、72 历史评审卡 `not_good` **`0/37 (J==0)` / `6/37 (±2)`**；保住 11 个经典片段 **`10/11 (±4)`**（`7/11 J==0` / `9/11 ±2`）、今日新正例 **`2/3`**（`S-0653[-2]`, `S-0656[2]`）及 D1 好卡 **`3/5`**。
- **P0 自检全 `0` 差**：`G1` AST 净度检查通过（仅 `{0.0, 1.0}`，`0` EMA）；30 截断点 10,664 信号差异 `0`；5 组国内+MT4 镜像 581 信号差异 `0`。

## 2. `D1` 5 张坏卡定量病灶（与经典/好卡的核心差距）
1. **快线未弯平行轨道（`#18` `KQ.i@CZCE.SA 30m 20-35-60`）**：`min_vF = +0.053A` 从未弯平、`g_ms[t_pk] = -0.111A <= 0`（峰顶河道尚未展开）、回撤仅 `20%`、角度对比 `dth_F/dth_M = 0.9x`。
2. **均线角色错位（`#26` `KQ.i@CZCE.OI 15m 5-10-20`）**：中线 `MA10` 剧烈拱弯（弦凸 `ch_abv = +0.525A`，经典均 `<= 0.045A`）、`dth_M = 0.40`，触发时 `vM` 处于阶段 2 最低点且仍在下行（`vm_is_s2_min_and_falling = True`、`dg_ms = -0.105A < 0`）。
3. **中线波折与碎波（`#14` `SA 10m 5-10-20`、`#08` `XAUUSD 240m 5-10-20`、`#13` `lc 60m 10-20-35`）**：`#14` 与 `#08` 触发时均出现 `vm_is_s2_min_and_falling = True`（且 `#14` `dg_ms = -0.013A < 0`、`min_vF = +0.106A`）；`#13` 存在 `g_ms[t_pk] = -1.02A`、Stage 1 中线未推进与 `raw_neg_runs = 3` 碎谷。

## 3. 三种数学刻画对照数字（来源：[results.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_175_duckhead_geo_3formulations_ag_explore/results.json)）
- `D1_DiffBreathing`（旧基线）：经典 `11/11 (±4)`、新样 `3/3`、D1 好 `5/5`、**D1 坏 `5/5`**、`S-0655` `1/1`、历史坏卡 `5/37 (J==0) / 15/37 (±2)`、全市场 `4,377`。
- `G1_KinematicLife`（零魔数符号动力学）：经典 `8/11 (±4)`、新样 `1/3`、D1 好 `3/5`、**D1 坏 `0/5`**、`S-0655` `0/1`、历史坏卡 `0/37 (J==0) / 5/37 (±2)`、全市场 `1,154`。
- **`G2_CurvatureContrast`**（双模弯谷+受护弧形浅弯+中线弦凸与角色锁，本轮主推）：经典 **`10/11 (±4)`**（缺 `S-0628` 极微减速）、新样 **`2/3`**（缺 `S-0657`）、D1 好 `3/5`、**D1 坏 `0/5`**、`S-0655` `0/1`、历史坏卡 `0/37 (J==0) / 6/37 (±2)`、全市场 `992`（`5-10-20: 470 / 10-20-35: 348 / 20-35-60: 174`）。
- `G3_PhaseAngle`（相空间转角比）：经典 `7/11 (±4)`、新样 `0/3`、D1 好 `2/5`、**D1 坏 `0/5`**、`S-0655` `0/1`、历史坏卡 `0/37 (J==0) / 4/37 (±2)`、全市场 `727`。

## 4. 关键产物路径与下一步
- 队列文件（已通过 `ModelReview.research_queue_card` `30/30` 校验）：[duckhead_geo_v2_r1.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/duckhead_geo_v2_r1.json)（30 卡，`5-10-20` / `10-20-35` / `20-35-60` 各 10 卡，`Bent 24 / Shallow 6`，`R=None 30/30`）。
- 报告与清单：[report.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_175_duckhead_geo_3formulations_ag_explore/report.md)、[samples_manifest.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_175_duckhead_geo_3formulations_ag_explore/samples_manifest.json)。
- **下一步**：ZPJ 在工作台审阅 `duckhead_geo_v2_r1` 30 张三刻度盲审卡并打标，检验 `G2_CurvatureContrast` 在全市场样本外纯度及 `Shallow` 支表现（以及决定是否单独补充 `S-0628`/`S-0657` 类极微停顿或高斜率紧接力）。
