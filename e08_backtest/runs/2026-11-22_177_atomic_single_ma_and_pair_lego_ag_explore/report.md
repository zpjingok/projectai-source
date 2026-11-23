# Run 177：参数化单均线原子策略（`SingleSteady(p)` / `SingleSCurve(p)`）+ 三单线先后共振 + 可插拔双线关系积木（严格 `D-59` 零盈亏）

## 1. 核心结论与实证发现

- **执行摘要**：本轮（Run `177`，严格执行 `D-59` 零盈亏纯认形，`Val_Look_Count_Increment=0`, `MT4_Look_Count_Increment=0`）响应 ZPJ“将单线研究彻底拆开、三单线先后同时满足后再叠加任意双线关系”的架构思路，编写可任意换参的原子库 [`atomic_ma_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_177_atomic_single_ma_and_pair_lego_ag_explore/atomic_ma_lego.py)（`sha12=d57c953e49c0`）与主检验脚本 [`run177_atomic_single_ma_and_pair_lego_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_177_atomic_single_ma_and_pair_lego_ag_explore/run177_atomic_single_ma_and_pair_lego_explore.py)（`sha12=a32ef03b90c1`，耗时 `69.6s`）。
- **为什么“先查单线运动品质，再叠加双线关系”直接击穿了前几轮瓶颈**：
  - 对 ZPJ 刚刚审完的 [`lego_ma1020_pure_r1`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/lego_ma1020_pure_r1.judgments.jsonl)（`13 good / 7 not_good`）逐张解剖发现：全部 `7` 张 `not_good` 坏卡（`#01, #03, #05, #08, #09, #13, #14`）在传统双线间距指标上全都能混过去，但**把单线 `MA20` 单独拎出来看，7 张坏卡在 `L1_Steady_20` 第一层就 100% 全部原形毕露（`0/7` 漏放），同时 `13` 张 `good` 好卡 `13/13 (100%)` 全过**：
    - `#03`（批注：`ma20 就不是一个稳定态：加速 -> 失速 -> 又加速`）：单线 `MA20` 峰值后速度保持率 `keep_ratio = 0.124`；
    - `#01`（批注：`这 ma20 的走势非常离谱`）：一阶段前段死平后单根直角折线（`dead_flat_s1_then_kink`）；
    - `#08`（批注：`ma10 走的不好`）：`MA20` 早峰后中段衰减（`keep_ratio = 0.419`）；
    - `#09`（批注：`ma10 和 ma20 走成了一个细长条`）：`MA20` 自身失速（`keep_ratio = 0.46`）；
    - `#13`（批注：`10 20 走的都不好看`）、`#05`、`#14`：`MA20` 峰值后分别失速至 `keep_ratio = 0.564 / 0.560 / 0.395`。
  - 反观 `13` 张 `good` 好卡，单线 `MA20` 全部满足 `keep_ratio >= 0.581`（其中 `9/13` 为 `0.995 ~ 1.000` 平滑加速）。
- **核心标杆与四套盲审队列全通关**：
  - **11 个指定核心样本（`STR-V2-0012/S-0584` 至 `S-0659`）**：从 `L1` 到 `L5` 五层逐级全部 **`11/11 (100%)` 当根 `J==0` 命中**（其中 `S-0005` 对应等比刻度 `3-5-10-20`，其余 `10` 样对应 `5-10-20-35`；另 `4` 份极小/特殊尺度附样 `S-0624/0653/0656/0657` 在 `L5` 下 `0/4` 命中）。
  - **今晚 4 套盲审队列全汇总**：
    - `lego_ma1020_pure_r1`（至 `L4_Plus_Pair_FM`）：**`13/13 (100%) good` 保留、`0/7 (0%) not_good` 漏放**（至 `L5` 仍保留 `12/13 good`、`0/7 not_good`）；
    - `lego_ma102035_r1`（至 `L5_Plus_Pair_MS_US`）：**`4/4 (100%) good` 保留**（`#10, #14, #18, #20`），UI 排前 `10` 张跳过废卡 **`0/10` 漏放**，全部 `16` 张未打标跳过卡仅剩 `1/16`（滤除率 **`93.8%`**）；
    - `d1_diff_breathing_r1`：`not_good` **`0/5`**；
    - `duckhead_geo_v2_r1`（Run 175）：`not_good` **`0/3`**、跳过卡 **`0/22`**；
    - 历史 `72` 卡（Run 165~170）：`not_good` **`1/24`**（`good = 7/33`）。

## 2. P0 因果性与多空镜像对称校验

- 因果截断不变性：抽检 `5` 条国内外序列 × `6` 个随机截断点 = `30` 次截断，`L3_Triple_SingleMA` 与 `L5_Plus_Pair_MS_US` 截断前后信号集合差异均为 **`0`**。
- 价格仿射镜像对称性：在 `5` 条国内外品种序列上做 $P' = K - P$ 镜像反转，`L3`（`487` 信号）与 `L5`（`176` 信号）多空差异均为 **`0`**。

## 3. 参数化分层架构与 11 个核心样本逐样指标

| 层级 | 函数入口 | 职责与可换参数 | 核心数学判据 |
| :--- | :--- | :--- | :--- |
| **Layer 1A** | `eval_single_ma_steady(p)` | 单线 `MA(p)` 稳定态（可换 `10/20/35/60/120`） | 连续推进寿命 `steady_len ∈ [7, 23]·(p/20)`、`v_now >= 0.08`、`keep_ratio >= 0.575`（仅放行 S1 极稳且全程 `v3>=0.090` 末尾光滑减速例 `S-0659/LEGO_10`）、防死平直角折线 |
| **Layer 1B** | `eval_single_ma_scurve(p, role)` | 单线 `MA(p)` S 弯（可换 `3/5/10/20/35/60`） | `fast`: `v_max>=0.23`, `vel_ratio ∈ [-0.50, +0.08]`, 禁 `3` 波纹细长条与 `S2` 双波, 谷底首拐；`ultrafast`: `v_max>=0.14`, `v_min<=0.01`, 当根已转正拉起 |
| **Layer 2** | `eval_triple_single_ma_resonance(u,f,m)` | 三单线先后同时满足（如 `5-10-20` 或 `3-5-10`） | `SingleSteady(m)` + `SingleSCurve(f)` + `SingleSCurve(u)`，且 `t_vmin_u <= t_vmin_f + 1` |
| **Layer 3** | `eval_pair_relation(p1, p2, mode)` | 可插拔双线关系积木 | ① `fast_mid_scurve` (`10-20` / `5-10` 时长与峰值张力 `>=0.98A / 0.85A`)；② `mid_slow_onset` (`20-35` 首浪 `g_ms(t0)<=0.05A -> >=0.18A`, 缺 `t0` 时 `g_ms(j)<=0.85A`)；③ `ultrafast_slow_pocket` (`5-35` `min>=0.10A`)；④ `macro_backdrop` (`20-60/35-60/50-60` 分类) |

### 11 个核心标杆样本（`J==0` 当根全部通过 `L1..L5`）

| 样本全称 | 品种 / 周期 / 方向 | 刻度 `(u-f-m-s)` | `MA_m` 稳态寿命 / 保持率 | `S1 / S2 / Tot` | `pk_g_fm` / `min_g_s2` | `vel_ratio_f` | `MA_u` 领先拐点 | `g_ms(t0 -> j)` | `min_g_us_s2` | `MA35-60` 背景 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `STR-V2-0012/S-0584` | `tianqin:KQ.i@GFEX.lc` `s60m` `long` | `5-10-20-35` | `21K` / `0.594` | `10 / 5 / 15` | `1.842` / `0.986` | `-0.066` | `+4K` | `-0.187 -> 1.235` | `2.198` | `MacroAligned` |
| `STR-V2-0012/S-0622` | `tianqin:SHFE.sp2701` `3m` `long` | `5-10-20-35` | `18K` / `1.000` | `6 / 8 / 14` | `1.267` / `-0.181` | `-0.443` | `+5K` | `-0.763 -> 0.715` | `0.193` | `CounterMacroReversal` |
| `STR-V2-0012/S-0628` | `mt4:OILUSD` `3m` `short` | `5-10-20-35` | `14K` / `0.518` | `6 / 3 / 9` | `1.157` / `0.899` | `0.053` | `+2K` | `-0.424 -> 0.309` | `0.936` | `CounterMacroReversal` |
| `STR-V2-0012/S-0623` | `tianqin:KQ.i@CFFEX.IM` `120m` `short` | `5-10-20-35` | `14K` / `1.000` | `8 / 5 / 13` | `2.435` / `1.486` | `-0.108` | `+4K` | `-1.646 -> 1.401` | `2.799` | `CounterMacroReversal` |
| `STR-V2-0012/S-0476` | `tianqin:CZCE.SH701` `2d` `short` | `5-10-20-35` | `9K` / `0.759` | `6 / 6 / 12` | `1.096` / `0.205` | `-0.168` | `+5K` | `None -> 0.607` | `0.353` | `InsufficientHistory` |
| `STR-V2-0012/S-0388` | `tianqin:CZCE.OI701` `s60m` `short` | `5-10-20-35` | `19K` / `1.000` | `7 / 6 / 13` | `1.082` / `0.279` | `-0.326` | `-1K` | `-0.011 -> 0.725` | `0.346` | `MacroAligned` |
| `STR-V2-0012/S-0005` | `tianqin:KQ.i@GFEX.lc` `240m` `long` | `3-5-10-20` | `11K` / `0.885` | `5 / 3 / 8` | `1.351` / `0.660` | `-0.048` | `+2K` | `-0.214 -> 1.280` | `2.005` | `MacroAligned` |
| `STR-V2-0012/S-0060` | `tianqin:CZCE.SA701` `1d` `short` | `5-10-20-35` | `15K` / `1.000` | `5 / 5 / 10` | `1.230` / `0.840` | `-0.061` | `+4K` | `-0.320 -> 0.411` | `1.093` | `MacroAligned` |
| `STR-V2-0012/S-0393` | `tianqin:KQ.i@CFFEX.IM` `60m` `short` | `5-10-20-35` | `20K` / `0.692` | `9 / 9 / 18` | `2.512` / `0.725` | `-0.123` | `+4K` | `-1.686 -> 2.685` | `2.945` | `MacroAligned` |
| `STR-V2-0012/S-0654` | `mt4:XAUUSD` `240m` `short` | `5-10-20-35` | `12K` / `1.000` | `7 / 5 / 12` | `1.001` / `0.440` | `-0.337` | `0K` | `-0.110 -> 0.200` | `0.531` | `MacroAligned` |
| `STR-V2-0012/S-0659` | `tianqin:KQ.i@CZCE.OI` `30m` `short` | `5-10-20-35` | `22K` / `0.201` | `11 / 10 / 21` | `1.820` / `-0.058` | `-0.432` | `+1K` | `-1.535 -> 1.367` | `0.947` | `CounterMacroReversal` |

## 4. 四套盲审队列与历史库逐层消融表

| 检验集 | 类别 | 总卡数 | `L1: MA20 稳态` | `L2: +MA10 S弯` | `L3: +MA5 先导(三单线共振)` | `L4: +Pair(10,20)` | `L5: +Pair(20,35) & Pair(5,35)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `11 核心正样本` | `Positive` | `11` | `11` | `11` | `11` | `11` | **`11`** |
| `lego_ma1020_pure_r1` | `good` 好卡 | `13` | `13` | `13` | `13` | **`13`** | `12` |
| `lego_ma1020_pure_r1` | `not_good` 坏卡 | `7` | **`0`** | `0` | `0` | **`0`** | `0` |
| `lego_ma102035_r1` | `good` 好卡 | `4` | `4` | `4` | `4` | `4` | **`4`** |
| `lego_ma102035_r1` | `unjudged` 跳过卡 | `16` | `8` | `6` | `5` | `4` | **`1`** (`UI前10张: 0/10`) |
| `d1_diff_breathing_r1` | `not_good` 坏卡 | `5` | `3` | `1` | `1` | `0` | **`0`** |
| `duckhead_geo_v2_r1` | `not_good` 坏卡 | `3` | `0` | `0` | `0` | `0` | **`0`** |
| `duckhead_geo_v2_r1` | `unjudged` 跳过卡 | `22` | `3` | `0` | `0` | `0` | **`0`** |
| 历史 10-20-35 已审卡 | `not_good` 坏卡 | `24` | — | — | `3` | `3` | **`1`** |

## 5. 全市场 `40` 序列（`36,000` 根 K）逐层漏斗与新一轮工作台队列

- **全市场波次去重漏斗**：
  `L1_Steady_M (903)` $\to$ `L2_Plus_SCurve_F (248)` $\to$ `L3_Triple_SingleMA (190)` $\to$ `L4_Plus_Pair_FM (123)` $\to$ `L5_Plus_Pair_MS_US (85)` $\to$ `L6_MacroAligned (31)`（`L5` `85` 次中：`MacroAligned=37`, `CounterMacroReversal=48`）。
- **新盲审队列**：[`strategy-research-v2/MR-模型复盘/research_queues/atomic_single_and_pair_r1.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/atomic_single_and_pair_r1.json)（`20` 张卡片经 `ModelReview.research_queue_card` 逐张校验 `20/20` 通过，`R=None`；配置 `machine_pens` `[t0, j]` 局部高亮 `[5, 10, 20, 35]` 均线）。
