# 2026-11-22 会话记录（Run 176）：`MA10×MA20` 核心 S 弯、四层可插拔积木（`Block 1..4`）与启动形态时间定律

## 1. 为什么前两轮（`D1_DiffBreathing` 与 `Run 175 G2`）走偏及已作废的弯路
- **[ABANDONED / 已作废]**：试图用单一宽泛三线公式同时迁就深弯、浅弯（`Shallow`）、小开口（`pk_g >= 0.50 ATR`）以及没有第一阶段时间上限的老波段/二波延续。
  - 在 `duckhead_geo_v2_r1` 30 张盲审卡中，ZPJ 仅评 `5 good / 3 not_good / 22 跳过`（很多不好看）。
  - 根因：5 张 `good` 卡 100% 是真弯谷 `Bent`、首波 `W1`、`pk_g >= 1.05 ATR` 且顺 `MA60`；而被跳过或判 `not_good` 的 25 张卡全部死在：① 第一阶段走得太长（如 `R175_#02` 一阶段走了 18 根，早变成平行滑行后才急跌）；② 中慢线在起点 `t0` 已经张得很开（属于二波/三波走老末端，不是启动形态）；③ 一阶段开口 `< 1.0 ATR` 或快线没弯的浅幅震荡。

## 2. ZPJ 拍板的新研究原则与核心定律（2026-11-22）
1. **核心抓住 `MA10`（快线）与 `MA20`（慢线）的动态关系**：
   - 快线走出一个干净的 **S 形态**（第一阶段加速拉开 → 达峰后圆头减速回弯［或如 `STR-V2-0012/S-0005` 头不圆但 `MA5` 回踩收口］ → 第三阶段重新拐起加速）；
   - 中慢线 `MA20` **全程稳步推进无波折**（二阶段回踩期间零掉头 `min_v20 >= 0`，速度波动远小于快线）。
2. **周期与均线参数成比例缩放（Scale Invariance）**：
   - 把 `10-20` 的动态关系研究透，由于 K 线周期放大/缩小时均线参数成比例缩放（例如碳酸锂 `STR-V2-0012/S-0584` `s60m` `10-20-35` 放大 4 倍就是 `STR-V2-0012/S-0005` `240m` `5-10-20`），同一套积木只需把 `(u, f, m, s) = (5, 10, 20, 35)` 按比例换成 `(3, 5, 10, 20)`、`(10, 20, 35, 60)` 或 `(20, 35, 60, 120)` 即可复用。
3. **启动形态的时间上限铁律（区分“启动策略”与“平行轨道/中继策略”）**：
   - 实测 11 个指定核心样本（`STR-V2-0012/S-0584, S-0622, S-0628, S-0623, S-0476, S-0388, S-0005, S-0060, S-0393, S-0654, S-0659`）：
     - `MA5` 先穿 `MA10` 领先 `MA10` 穿 `MA20`（`lead5`）：**`2 ~ 5` 根 K 线**；
     - 第一阶段拉开时长 `S1 = t_pk - t0`：**`5 ~ 11` 根 K 线**（即 `<= f + 2 = 12` 根，且一阶段平均速度 `mean_v10 >= 0.16 ATR/bar`）。**如果第一阶段走的时间太长，不是后续没有行情，而是不属于我们这个启动策略，属于另外的平行轨道/趋势中继策略**；
     - 第二阶段回调时长 `S2 = j - t_pk`：**`1 ~ 10` 根 K 线**（`<= f + 1 = 11` 根）；
     - 整个启动总时长 `Tot = j - t0`：**`6 ~ 21` 根 K 线**（`<= m + 2 = 22` 根，不超过 1 个中线 `MA20` 周期）。
4. **分步叠加的四层积木架构（不搞一锅粥，一步步叠加）**：
   - **`Block 1 (MA10 × MA20 S-Curve)`**：启动时间窗 `S1 ∈ [4,12], S2 ∈ [1,11], Tot ∈ [5,22]` + 一阶段真拉开 `pk_g10_20 >= 0.98 ATR, max_v10 >= 0.22 ATR/bar, mean_v10 >= 0.16 ATR/bar` + 二阶段快线真弯曲（`min_v10 <= 0.03`）或 `MA5` 紧旗回踩（`S-0005`）+ 中线 `MA20` 稳步推进（`min_v20 >= -0.005, v20(j) >= 0.08`）。
   - **`Block 2 (MA20 × MA35 Onset Carrier)`**：叠加中慢线关系。11/11 核心样本在 `t0` 时刻 `g_{20,35}(t0)` 全部 `<= 0.00 ATR`（`-1.69 ~ 0.00 ATR`），到 `j` 时刻全部翻正并扩大至 `+0.20 ~ +2.68 ATR` 且 `v35(j) >= +0.049 ATR/bar`。据此锁定真启动第一波：`g_{20,35}(t0) <= 0.35 ATR -> g_{20,35}(j) >= 0.18 ATR (Δ >= 0.22 ATR)` 且 `v35(j) >= 0.035 ATR/bar`。
   - **`Block 3 (MA5 × MA10 / MA35 Lead & 4-Line Resonance)`**：叠加超快线 `MA5` 先穿 `MA10` 拉起（`pk_g5_10 >= 0.55 ATR`）、二阶段 `MA5` 减速收口（`min_v5 <= 0.01`）且不深破 `MA35`，并在三阶段形成 `5-10-20-35` 四线同向重启（借鉴 `live_monitor/dynamic_blocks/v4_engine.py` 在 `KQ.i@CZCE.OI 30m` 上的四线重叠共振机制）。
   - **`Block 4 (MA35 × MA50 × MA60 Macro Corridor)`**：诊断外围大线背景，分层为 `TierA_MacroAligned_35_60`（`g_{35,60} > 0` 且 `MA60` 不逆向，如 `S-0584, S-0388, S-0005, S-0060, S-0393, S-0654`）与 `TierB_FreshReversal_10_20_35`（反转破冰初波，如 `S-0622, S-0628, S-0623, S-0659`）。

## 3. Run 176 实测验证结果（来源：[results.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_176_ma1020_lego_blocks_11samples_ag_explore/results.json)）
- **P0 校验全 0 差**：30 个随机截断点信号差异 `0`；5 组国内外序列仿射镜像（27 个四线积木信号）差异 `0`。
- **11 个指定核心标杆样本 100% 命中**：
  - `Block 1` 命中 **`11/11`** → `Block 1+2` 命中 **`11/11`** → `Block 1+2+3` 命中 **`11/11`（其中 `10/11` 当根 `J==0` 精确命中，仅 `S-0623` 在 `J+1` 确认拐起）**。
  - 另 `4/4` 跨尺度新正样本（`STR-V2-0012/S-0624`, `S-0653`, `S-0656`, `S-0657`）在成比例缩放的 `(u,f,m,s)` 下 **`4/4` 全中**。
- **前两轮坏卡与跳过丑卡 100% 清零**：
  - `d1_diff_breathing_r1` 的 5 张 `not_good` 坏卡：漏放 **`0/5`**；
  - `duckhead_geo_v2_r1`（Run 175）的 3 张 `not_good` 坏卡：漏放 **`0/3`**；22 张被跳过的丑卡：漏放 **`0/22`**；同时保留 **`3/5`** 张 `good` 好卡（`#20, #28, #30`）；
  - 历史 `10-20-35` 已审 24 张 `not_good` 坏卡仅漏 `2/24`。
- **全市场 13 品种最新 42,922 根 K 线逐层漏斗**：
  - `Block 1 (MA10×20 S弯)`：`285` 次 → `Block 1+2 (+MA20×35 启动承托)`：`202` 次 → `Block 1+2+3 (+MA5 四线共振)`：`185` 次（滤除 `35.1%` 伪形态）→ `Block 1+2+3+4 (TierA 顺 MA35-60)`：`114` 次。

## 4. 关键文件路径与下一步具体行动
- 积木算子模块：[lego_ma_blocks.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_176_ma1020_lego_blocks_11samples_ag_explore/lego_ma_blocks.py)（`sha12=b864401c5867`）
- 实验主脚本与报告：[run176_ma1020_lego_blocks_explore.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_176_ma1020_lego_blocks_11samples_ag_explore/run176_ma1020_lego_blocks_explore.py)（`sha12=cd4903936c51`）、[report.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_176_ma1020_lego_blocks_11samples_ag_explore/report.md)、[samples_manifest.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_176_ma1020_lego_blocks_11samples_ag_explore/samples_manifest.json)
- 工作台局部段高亮改造：[research-ui/model_review.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review.py)（支持透传 `machine_pens` 局部起止时间 `[t0, j]`）与 [research-ui/static/app.js](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/app.js)（当存在 `model-` 局部画笔时，全图均线自动淡化至 `0.18` 透明度，仅从形态起点 `t0` 到触发点 `j` 以 `5.5px` 粗线高亮该段 `MA10` 与 `MA20`）。
- **最新工作台看图队列（20 张只看 `MA10-20` 局部起点到终点的卡片）**：[lego_ma1020_pure_r1.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/lego_ma1020_pure_r1.json)（已通过 `ModelReview.research_queue_card` `20/20` 校验；在 `lego_ma102035_r1` 基础上保留全部 `4/4` 张 `good` 卡 `#10/#14/#18/#20`，并加严剔除 `9/16` 张被跳过的一阶段折返/二阶段双谷拖沓卡；旧队列 `lego_ma102035_r1` 标为已由 `lego_ma1020_pure_r1` 替代）。
- **下一步行动**：
  1. 请 ZPJ 在浏览器按 `Cmd+R` 刷新工作台，在模型复盘下拉框选择 **`lego_ma1020_pure_r1`**（《Run176 纯 MA10-20 局部段高亮 (仅从 t0 交叉起点高亮到 j 触发点) 20卡盲审》），直接审阅只高亮 `[t0, j]` 局部 `MA10-20` 线段的 20 张卡片；
  2. 待 `MA10-20` 局部形态视觉确认达标后，再叠加其他均线或按比例复制到其他尺度。
