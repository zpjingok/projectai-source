# 4 笔点名信号与 4 强影子策略 2024 前离线蒸馏体检总报告

> **生成时间**：`2026-12-09 19:09:31+08:00`｜**数据截点**：历史验真严格 `<= 2024-12-31`（国内十五标准品种真实主力单合约次棒开盘 + 外盘金油双轨）｜**样本外弹匣消耗**：`0`（国内 `2025=1/3, 2026=0/1`；外盘 `2025=0/2, 2026=0/1`）
> **防窥探与口径**：所有 `>= 2025-01-01` 影子信号与 4 笔点名种子均已**物理剥离**一切盈亏/离场结局字段，仅保留因果 OHLC 入场锚点；18 维特征池维持冻结（`18 / 24` 维，`evolution_ledger.jsonl` 累计试次 `N_trials = 8`，本次未新增公式）。监控台进程与实盘配置全程零改动。

## 一、核心结论（直击要害）

1. **4 笔点名 `15m/30m` 空单不是可单独抽出来只做的圣杯**：4 笔合集虽在 18 维里高度凝聚（归属已有原型 `P0`），但在 11 大状态机中 **`4/4` 全部亮起「退窗枯竭否决」**（其中 `seed2` 同时亮起脊梁受损/拧绳箱体/外层解耦否决，`seed4` 亮起高龄多波鱼尾）。在 `2016–2024` 真实合约历史孪生里，这组形态在十五品种 60+120m 2跳亏 `-0.1187R`（速死率 `48.8%`）、全周期去前二品种翻负 `-1.41R`、外盘 `-0.0012R`——12 月走成大空单属肥尾好运，不能按这 4 张图手写硬阈值。
2. **4 个高收益影子策略竟 100% 指向同一个纯 2024 前核心原型 `P5`（无需保留 4 套叠仓老代码）**：`NR-P1_B3B_X1d`、`P-G10m`、`P-G10m_StepBE_W25`、`P-G10m_Char1v2_R2`、`S-B1_Intra` 全部高凝聚落入 **`P5`**，机器识别出的共同核心结构只有 4 条：**前方摆动空间墙极远 + 彩虹三线顺排张角高 + 快中线开口高 + 启动前低波蓄势压缩比高**。
3. **真正的提纯开关是“砍周期 + 分品种 + 配对离场”，不是加复杂入场补丁**：上述 `P5` 家族在 `2016–2024` 历史真实合约中呈现极端一致的周期分化——**混进 15m/30m 全品种普遍翻负**（`-0.0616R ~ -0.1998R`），但**一刀切到「低摩擦六品种 5m/10m 阶梯锁利」或「十五品种 60m+120m 宽吊灯」后全员爆发**，其中 `P-G10m_Char1v2_R2` 在低摩擦六品种 5m/10m 达 **`+0.5765R`（95%缩尾 `+35.89R`，6/6 品种全正，去前二 `+13.67R`）**，`P-G10m_StepBE_W25` 与 `P-G10m_Char1v2_R2` 双双获得 **`GOLDMINE_CANDIDATE_FOR_WHITEBOX`** 评级。

## 二、4 笔点名信号逐笔 11 状态机解剖与 2024 前孪生照妖镜

| 种子编号 | 品种周期与锚点（北京时间） | 收盘价 / 数据源 | 亮起风险否决子态 | 国内15品孪生2跳均值（缩尾 / 肥尾 / 速死） | 外盘孪生2跳均值 |
|---|---|---|---|---|---|
| `seed1_p_15m` | `DCE.p 15m` `2026-12-08 13:30` 空 | `8646.0` (`curated_tianqin_csv:KQ.i@DCE.p`) | 退窗枯竭否决 | `+0.0677R`（`n=394`, 缩尾 `-44.6R`, 肥尾 `19.0%`, 速死 `43.9%`） | `-0.1215R`（`n=160`） |
| `seed2_lh_30m_1203` | `DCE.lh 30m` `2026-12-03 09:30` 空 | `9380.0` (`contract_1m_session:DCE.lh2703`) | 趋势脊梁受损、退窗枯竭否决、拧绳盘整箱体、外层解耦护栏否决 | `-0.0137R`（`n=394`, 缩尾 `-72.3R`, 肥尾 `17.8%`, 速死 `44.2%`） | `+0.0826R`（`n=158`） |
| `seed3_lh_30m_1204` | `DCE.lh 30m` `2026-12-04 13:45` 空 | `9215.0` (`contract_1m_session:DCE.lh2703`) | 拧绳盘整箱体、外层解耦护栏否决 | `+0.0838R`（`n=396`, 缩尾 `-38.1R`, 肥尾 `19.4%`, 速死 `39.9%`） | `-0.2826R`（`n=158`） |
| `seed4_lh_30m_1209` | `DCE.lh 30m` `2026-12-09 09:30` 空 | `9808.0` (`curated_tianqin_csv:KQ.i@DCE.lh`) | 高龄多波鱼尾、退窗枯竭否决、同向勺子急回踩走廊 | `-0.0573R`（`n=391`, 缩尾 `-93.5R`, 肥尾 `21.2%`, 速死 `43.5%`） | `-0.2837R`（`n=158`） |

## 三、6 组纯几何种子 2024 前双轨历史孪生全景对比（Top-80 紧邻域 · 次棒开盘）

| 组别 | 样本(独立) | 纯2024原型(距离) | 15品全周期 15~120m (2跳 / 去前二) | 15品波段 60+120m (2跳 / 缩尾 / 去前二) | 低摩擦6品 5/10m 阶梯锁利 (2跳 / 缩尾 / 去前二 / 正品) | 外盘金油 (2跳 / 缩尾) | 撞硬否决率 | 综合裁定 |
|---|---:|---|---|---|---|---|---:|---|
| 4笔点名空单（棕榈油15m + 生猪30m×3） | `4` (`4`) | `P0` (`6.25`) | `+0.2334R` / `-1.4R` | `-0.1187R` / `-20.2R` / `-17.7R` | `+0.0214R` / `-8.4R` / `-10.3R` (`3/6`) | `-0.0012R` / `-12.2R` | `100%`(4/4亮退窗) | `ILLUSION_OR_NOISE_REJECT` |
| 青春活力短周期（NR-P1_B3B_X1d） | `40` (`23`) | `P5` (`6.95`) | `+0.2370R` / `+10.2R` | `+0.3139R` / `+10.8R` / `+2.8R` | `+0.1309R` / `+6.1R` / `-5.6R` (`3/6`) | `-0.2294R` / `-26.7R` | `36%` | `MIXED_SINGLE_MARKET_OR_WEAK` |
| 10分钟齿轮原版（P-G10m） | `40` (`24`) | `P5` (`6.08`) | `-0.0616R` / `-20.9R` | `+0.5815R` / `+32.2R` / `+3.7R` | `+0.4944R` / `+29.3R` / `+15.9R` (`6/6`) | `-0.1732R` / `-22.6R` | `47%` | `MIXED_SINGLE_MARKET_OR_WEAK` |
| 10分钟齿轮阶梯保本（P-G10m_StepBE_W25） | `40` (`32`) | `P5` (`4.76`) | `-0.1042R` / `-19.3R` | `+0.4085R` / `+18.3R` / `+7.7R` | `+0.4582R` / `+26.5R` / `+11.8R` (`5/6`) | `+0.0192R` / `-7.7R` | `38%` | `GOLDMINE_CANDIDATE_FOR_WHITEBOX` |
| 10分钟齿轮排窗夹紧（P-G10m_Char1v2_R2） | `40` (`34`) | `P5` (`4.34`) | `-0.1391R` / `-19.6R` | `+0.3376R` / `+12.7R` / `+2.6R` | `+0.5765R` / `+35.9R` / `+13.7R` (`6/6`) | `+0.0114R` / `-10.8R` | `43%` | `GOLDMINE_CANDIDATE_FOR_WHITEBOX` |
| 日内三周期（S-B1_Intra） | `40` (`32`) | `P5` (`6.60`) | `-0.1998R` / `-28.6R` | `+0.5483R` / `+29.5R` / `+11.2R` | `+0.3216R` / `+15.6R` / `+13.2R` (`6/6`) | `-0.1539R` / `-23.6R` | `55%` | `MIXED_SINGLE_MARKET_OR_WEAK` |

## 四、各组机器眼中 Top-5 几何特征画像（中文大白话）

- **4笔点名空单（棕榈油15m + 生猪30m×3）**（`COHESIVE_SINGLE_REGIME`，紧核心占比 `100.0%`）：彩虹三线顺排张角（`+0.79`）、启动前低波蓄势压缩比（`+0.70`）、快中线当前开口度（`+0.68`）、250棒波动率历史分位（`-0.67`）、触发K线几何质量（`+0.59`）
- **青春活力短周期（NR-P1_B3B_X1d）**（`COHESIVE_SINGLE_REGIME`，紧核心占比 `92.5%`）：前方摆动高低空间墙距离（`+3.10`）、快中线当前开口度（`+1.30`）、彩虹三线顺排张角（`+0.86`）、快线一阶速度（`+0.84`）、启动前低波蓄势压缩比（`+0.80`）
- **10分钟齿轮原版（P-G10m）**（`COHESIVE_SINGLE_REGIME`，紧核心占比 `97.5%`）：前方摆动高低空间墙距离（`+1.12`）、彩虹三线顺排张角（`+0.82`）、快中线当前开口度（`+0.80`）、累计推进透支幅度（`+0.63`）、启动前低波蓄势压缩比（`+0.50`）
- **10分钟齿轮阶梯保本（P-G10m_StepBE_W25）**（`COHESIVE_SINGLE_REGIME`，紧核心占比 `97.5%`）：前方摆动高低空间墙距离（`+1.20`）、快中线当前开口度（`+0.87`）、彩虹三线顺排张角（`+0.77`）、启动前低波蓄势压缩比（`+0.51`）、快线一阶速度（`+0.50`）
- **10分钟齿轮排窗夹紧（P-G10m_Char1v2_R2）**（`COHESIVE_SINGLE_REGIME`，紧核心占比 `95.0%`）：前方摆动高低空间墙距离（`+1.37`）、快中线当前开口度（`+1.05`）、彩虹三线顺排张角（`+0.74`）、快线一阶速度（`+0.62`）、启动前低波蓄势压缩比（`+0.52`）
- **日内三周期（S-B1_Intra）**（`COHESIVE_SINGLE_REGIME`，紧核心占比 `90.0%`）：前方摆动高低空间墙距离（`+1.20`）、彩虹三线顺排张角（`+0.91`）、快中线当前开口度（`+0.70`）、启动前低波蓄势压缩比（`+0.67`）、累计推进透支幅度（`+0.61`）

## 五、基于本次蒸馏的分批下架与白盒收编执行建议

1. **立刻执行第一批大瘦身（45 轨 → 4 席对照或全停切源）**：
   - **首批下架**：19 轨预备役 + 22 席冗余/亏损/克隆影子（包含已证实同属 `P5` 的 `P-G10m`、`P-G10m_Char1v2_R2`、`S-B1_Intra` 及其变体；完整快照封存后停跑，不再重复叠仓）。
   - **对照保留（最多 4 席，或直接全停等切 `protianqin` 后重挂）**：`Run48_Base`（唯一实盘基线）+ `NR-P1_B3B_X1d`（3~10m 青春活力冠军）+ `P-G10m_StepBE_W25`（`P5` 唯一代表，已获白盒真金候补）+ `ZP-5m10m_Skip510`（微谷对照）。
2. **白盒提纯收编路线（承接 `P5` 原型，彻底淘汰 15m/30m 毒区）**：
   - 在 `<= 2024-12-31` 全量真实合约上，把本次拿到 **`GOLDMINE_CANDIDATE_FOR_WHITEBOX`** 的 `P5` 核心结构（`前方空间墙远 + 彩虹顺排 + 快中线张口 + 启动前低波蓄势`，叠加 `FSM_05 排窗夹紧` 与 `FSM_09 破箱护栏`）固化为极简白盒规则：
     - **短线轨**：严限低摩擦 6 品种（`IM / lc / sc / br / ni / sn`）`5m / 10m`（止损 `>= 14` 跳且 1 跳成本比 `<= 18%`）+ 阶梯锁利，与现有 `Preset B` 合并去重；
     - **波段轨**：国内 15 品种 `60m + 120m` + 宽吊灯，检验其与现有 `Preset A (破箱)` + `Preset C (顺大河浅蹲)` 的组合增量。

## 六、子报告与产物索引

- 4笔点名空单（棕榈油15m + 生猪30m×3）：[`fast_query_report.md`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/fast_query_user_4_picks/fast_query_report.md) ｜ [`fast_query_result.json`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/fast_query_user_4_picks/fast_query_result.json)
- 青春活力短周期（NR-P1_B3B_X1d）：[`fast_query_report.md`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/fast_query_NR-P1_B3B_X1d/fast_query_report.md) ｜ [`fast_query_result.json`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/fast_query_NR-P1_B3B_X1d/fast_query_result.json)
- 10分钟齿轮原版（P-G10m）：[`fast_query_report.md`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/fast_query_P-G10m/fast_query_report.md) ｜ [`fast_query_result.json`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/fast_query_P-G10m/fast_query_result.json)
- 10分钟齿轮阶梯保本（P-G10m_StepBE_W25）：[`fast_query_report.md`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/fast_query_P-G10m_StepBE_W25/fast_query_report.md) ｜ [`fast_query_result.json`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/fast_query_P-G10m_StepBE_W25/fast_query_result.json)
- 10分钟齿轮排窗夹紧（P-G10m_Char1v2_R2）：[`fast_query_report.md`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/fast_query_P-G10m_Char1v2_R2/fast_query_report.md) ｜ [`fast_query_result.json`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/fast_query_P-G10m_Char1v2_R2/fast_query_result.json)
- 日内三周期（S-B1_Intra）：[`fast_query_report.md`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/fast_query_S-B1_Intra/fast_query_report.md) ｜ [`fast_query_result.json`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/fast_query_S-B1_Intra/fast_query_result.json)
- 逐笔解剖 `seed1_p_15m`：[`seed1_p_15m_fsm_dissection_report.md`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/seed1_p_15m/seed1_p_15m_fsm_dissection_report.md)
- 逐笔解剖 `seed2_lh_30m_1203`：[`seed2_lh_30m_1203_fsm_dissection_report.md`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/seed2_lh_30m_1203/seed2_lh_30m_1203_fsm_dissection_report.md)
- 逐笔解剖 `seed3_lh_30m_1204`：[`seed3_lh_30m_1204_fsm_dissection_report.md`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/seed3_lh_30m_1204/seed3_lh_30m_1204_fsm_dissection_report.md)
- 逐笔解剖 `seed4_lh_30m_1209`：[`seed4_lh_30m_1209_fsm_dissection_report.md`](runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_4seeds_and_4champions_distill/seed4_lh_30m_1209/seed4_lh_30m_1209_fsm_dissection_report.md)
