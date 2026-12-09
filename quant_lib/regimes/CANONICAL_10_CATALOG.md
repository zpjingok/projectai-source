# 量化积木三层精简总目录（`quant_lib/regimes/CANONICAL_10_CATALOG.md`）

> **编制目的（2026-12-02 仓库降噪与三层合表）**：截至 `2026-12-02`，`quant_lib/` 三大积木目录累计了 **`120` 个非测试 `.py` 文件**（`regimes/` 72 + `entries/` 31 + `exits/` 17），按 ZPJ 交易体系去重归并后，底层状态机仅 **11 类**、入场原型仅 **4 类**、离场/预警原型仅 **4 类**。
> **使用铁律**：今后所有研发与白盒策略编写，**只认下表每类对应的「唯一主推底座」**，严禁继续造重复版本；老旧历史文件暂保留不动以兼容旧账本，后续按 ZPJ 授权再归档。

---

## 一、状态机层 `regimes/`（72 文件 → 11 大核心概念）

| # | ZPJ 核心视觉概念 | 唯一主推底座（只用这 1 个） | 一句话大白话（看什么、输出什么） | 同族冗余/历史旧版/挂起文件（不再新增依赖） |
|---:|---|---|---|---|
| **1** | **鱼尾行情**（尽量不开仓） | [`trend_youth_vigor_v1.py`](trend_youth_vigor_fsm/trend_youth_vigor_v1.py) | 沿 20-35-50 与 35-50-60 脊梁数回踩次数与脊梁发散活力，区分「年轻初生波」与「高龄多波鱼尾」 | `fresh_slow_arc_first_wave/v1.py`, `v2.py`; `scurve_entry_gates/v1.py` |
| **2** | **圆弧**（单线圆弧与逐级圆弧级联） | [`ma_primitives/arc.py`](ma_primitives/arc.py) + [`seq_arc_cascade_v2.py`](seq_arc_cascade_fsm/seq_arc_cascade_v2.py) | 识别单均线拐头圆弧（`arc.py`），以及 20→35→50 依次圆弧级联或 35 拱顶压制下的 10-20-35 扇形 | `seq_arc_cascade_v1.py`; `early_arc_pre_cross_v1.py`（挂起）; `macro_slow_arc_v1.py`（仅波段参考） |
| **3** | **双轨**（20-35 / 35-50-60 平行推进轨道） | [`ma2035_orbit_v2.py`](ma2035_orbit_fsm/ma2035_orbit_v2.py) | 识别 20-35 平行不交织的稳态推进轨道与四层均线顺排堆叠 | `ma2035_orbit_v1.py`; `ma355060_orbit_fsm/v1.py`; `ma355060_conduction/v1.py`; `ma5060_dynamic_support/v1.py`; `ma60120_bridge_v1.py`; `orbit102035_ma3_pierce_v1.py`; `rail_deep_squat_arc_v1.py`; `ma102035_rel_5060_accel_v1.py`（证伪归档） |
| **4** | **细轨**（50/60、120/168 细轨托底/压顶） | [`twin_ma_floor_fsm/v1.py`](twin_ma_floor_fsm/v1.py)（薄汇总 [`macro_trend_bg_v1.py`](macro_trend_bg_fsm/macro_trend_bg_v1.py)） | 识别 50/60 与 120/168 紧密平行同向的细轨地板或压顶，输出大背景等级 | `big_ma_background/v1.py`, `v2.py`; `macro_context_fsm/v1.py`; `ma_cascade_v1.py`, `v2.py`, `v3.py`; `multi_ma_s_fsm/macro_tf_scanner.py` |
| **5** | **均线衰竭**（退窗枯竭 / 追尾失速） | [`window_queue_pinch_v2.py`](window_queue_pinch_fsm/window_queue_pinch_v2.py)（持仓端补 [`fast_ma_overtake_stall_v1.py`](fast_ma_overtake_stall_fsm/fast_ma_overtake_stall_v1.py)） | 检测 SMA 窗口即将吐出极值棒导致的假拐头枯竭（`v2` 防同尺度自锁）及快线追尾失速 | `window_queue_pinch_v1.py`; `ma_deduction_catchup_v1.py`（Gate 2 证伪挂起）; `wave1_deduction_v1.py`; `meso_wave_evolution/v1.py`; `forefront_ma_sync_fsm/v1.py` |
| **6** | **呼吸囊**（均线张口放气与多峰缩口） | [`ma_puff_shrink_fsm/v1.py`](ma_puff_shrink_fsm/v1.py) | 追踪快慢均线间距由扩张到多次缩口放气、动能背离衰竭的离散过程 | *(无冗余，仅 1 个文件)* |
| **7** | **S-curve**（单线/双线冲刺→减速→再拐） | [`single_ma_s_fsm/v1.py`](single_ma_s_fsm/v1.py)（基础直线原语 [`ma_primitives/line.py`](ma_primitives/line.py)） | 识别单条均线「直线冲刺 → 减速回踩 → 拐头再加速」的完整 S 弯状态 | `multi_ma_s_fsm/v1.py ~ v5_ignition_refined.py`（5 版冗余）; `in_trend_s_fsm/v1.py`; `pocket_drop_s_fsm/v1.py` |
| **8** | **好 K / 危险 K**（纯 OHLC K 线原语组） | [`kline_primitives/`](kline_primitives/primitives.py)（`single_k` / `two_bar_k` / `consec_k` / `fractal` / `trend_k`） | 中性识别单根实体好 K、双 K 吞没与假破反包、顶底连 K、分型与顺势延续 K | `kline_primitives/fractal_seq.py`, `pullback_goodk_seq_v1.py`; `flow_fluency/`（3 文件） |
| **9** | **盘整 / 均线压缩**（拧绳箱体禁入） | [`box_ma_comp_v1.py`](box_ma_compression_fsm/box_ma_comp_v1.py) | 识别多条均线横向拧绳缠绕的震荡箱体，未有效破箱前统一禁入 | `consolidation_breakout_fsm/v1.py`; `staircase_comb_v1.py` |
| **10** | **K 线与 MA 偏离度**（超伸追高 / 离轨高潮） | [`climax_orbit_fsm/v2.py`](climax_orbit_fsm/v2.py) | 度量收盘价偏离核心均线的 ATR 倍数，区分稳态贴轨与高位高潮离轨（防追高 / 持仓警戒） | `climax_orbit_fsm/v1.py` |
| **11** | **反转形态**（Turtle Soup 假突破 / 均线勺子） | [`turtle_soup_state/v4.py`](turtle_soup_state/v4.py)（单勺子通道）+ [`turtle_soup_state/v3.py`](turtle_soup_state/v3.py)（无 S 弯假破收回）+ [`exits/ma_spoon/v1_1.py`](../exits/ma_spoon/v1_1.py)（快线勺子预警） | 识别流动性假突破收回（Turtle Soup）与急拉/急跌后快线斜率骤降弯成平勺子的反转/见顶形态；**仅作状态机挂载调用（禁追高护栏或离场反转预警），不裸做逆势入场**（`cand_ma_spoon_v1_1` 已于 2026-12-02 移入预备役 `_archive/` 下线） | `turtle_soup_state/v1.py`, `v2.py` |

> **另注（非状态机的 8 个遗留探测脚本）**：`multi_ma_s_fsm/` 下有 7 个 `gate12_* / gate1_* / gate2_* / gentle_v4_probe.py`，`pocket_drop_s_fsm/` 下有 1 个 `gate12_funnel_and_slotc_audit.py`。这 8 个脚本仅是旧实验审计代码，不是状态机。

### 1.2 自学习 `v6.0.3` 纯 `<=2024` 蒸馏标准组合预设层（薄码聚合，零新增第 12 类底层状态机）

| 预设代号 | 唯一主推聚合模块 | 挂载的底层 11 大底座 | 适用场景与一句话大白话（入场严禁混账 `OR`） |
|---|---|---|---|
| **Guard G** | [`distilled_c0_microvalley_fsm/distilled_presets_v1.py`](distilled_c0_microvalley_fsm/distilled_presets_v1.py)（`BoxPinchGuard`） | `#9 box_ma_comp_v1` + `#5 window_queue_pinch_v2`（外层载体解耦） + `#10 climax_orbit_v2` | 统一拦截未破拧绳箱体与**外层载体**退窗枯竭（防 `(5,10)/(10,20)` 腰部自锁）；逆 `MA120` 大均线空间墙黑洞仅做仓位折半软警示 |
| **Preset A** | [`distilled_c0_microvalley_fsm/distilled_presets_v1.py`](distilled_c0_microvalley_fsm/distilled_presets_v1.py)（`SwingC0CompressedFanFSM`） | `#3 ma2035_orbit_v2` + `#6 ma_puff_shrink` + `#4 macro_trend_bg_v1` + `Guard G` | **一至两小时零号蓄势顺排强起跳**（国内 `All_15` `60m/120m` 与 MT4 `60m/240m` 跨市场双正真金区，锁非高潮蓄势展开 `fm_gap >= +0.05`，拒纯国内高乖离追高） |
| **Preset B** | [`distilled_c0_microvalley_fsm/distilled_presets_v1.py`](distilled_c0_microvalley_fsm/distilled_presets_v1.py)（`ShortMicroValleyFSM`） | `#1 trend_youth_vigor_v1` + `#7 single_ma_s_fsm` + `Guard G(5,10)` | **低摩擦六品种 `5m/10m` 强张角低速微谷**（`(10,20)` 强扇面 + `MA5` 止跌低速初拐 + 大河未过热；执行层硬锁 `LowCost6 + >=14t + 成本比<=18%` 并绑定阶梯锁利） |
| **Preset C** | [`distilled_c0_microvalley_fsm/distilled_presets_v1.py`](distilled_c0_microvalley_fsm/distilled_presets_v1.py)（`SwingRiverSquatArcFSM`） | `#4 macro_trend_bg_v1` + `#7 single_ma_s_fsm` + `#10 climax_orbit_v2`（`SRS_F1` 免拧绳箱自锁） | **顺大河收口圆弧浅蹲潜伏席位**（大河顺向托底 + 中慢线轨道未破 + 快线回踩贴合/微穿至中线水下 `-1.0 <= fm_gap <= 0.0` 低速圆弧初拐不追大 K；与 `Preset A` 同齿轮 **0% 重叠**正交互补） |

---

## 二、入场层 `entries/`（31 文件 → 4 大核心入场原型）

| # | 入场原型 | 主推底座（优先调用） | 一句话大白话（怎么触发、定什么止损） | 同族历史旧版 / 归档文件（不再新增依赖） |
|---:|---|---|---|---|
| **E1** | **S 弯主力入场**（5-10 / 10-20 / 20-35 / 35-50） | [`s_curve/scurve_evo3_v2.py`](../entries/s_curve/scurve_evo3_v2.py) | 顺排背景 + 均线走完「冲刺→减速→再拐」S 弯配好 K 触发，止损放在回调谷底外 1 跳（注：待修 `imax_f` 回溯过远缺陷，见 `BACKLOG-20261202-01`） | `s_curve/`: `scurve_evo3_v1.py`, `scurve_evolved_v1/v2.py`, `v2_dual_track_engine.py`, `v1_core.py`, `v2_core.py`, `v3_unified.py`, `c8_macro_or_c2.py`, `single_ma_scurve.py`, `v1_relay_scorer.py`, `v4_7_relay_v3.py`, `gemini_10-20/*` (4 文件); `ma_v4_5_*` / `ma_v4_7_*` (3 文件) |
| **E2** | **顺轨回踩 / 20-35 轨道领航** | [`midtrend_orbit_scurve/orbit2035_lead_reentry_v1.py`](../entries/midtrend_orbit_scurve/orbit2035_lead_reentry_v1.py)（波段 60m~1d）+ [`midtrend_orbit_scurve/rail_touch_goodk_v2.py`](../entries/midtrend_orbit_scurve/rail_touch_goodk_v2.py)（贴轨好 K） | 均线成轨后不强求深 S 弯，等价格回踩轨道/MA3 破 MA5 蓄力后顺势好 K 上车（`orbit2035` 严禁下放 `<=30m`） | `midtrend_orbit_scurve/rail_touch_goodk_v1.py`, `midtrend_fast_s_v1.py`; `ma2035_wedge_pullback/v1.py`, `v2.py` |
| **E3** | **走廊微顿 / 陡峭同拐补频** | [`inflight_curv_rainbow/inflight_curv_rainbow_v2.py`](../entries/inflight_curv_rainbow/inflight_curv_rainbow_v2.py) + [`steep_corridor_sync/steep_corridor_sync_v2.py`](../entries/steep_corridor_sync/steep_corridor_sync_v2.py) | 强单边不回踩深 S 弯时的快线曲率再加速 / 陡峭走廊三线同拐补频（**已知漏接箱体过滤与 120/168 压顶守卫，严禁与 E1 混账**） | `inflight_curv_rainbow_v1.py`; `steep_corridor_sync_v1.py` |
| **E4** | **纯好 K 薄壳 / 逆势均值回归** | [`goodk/v1_core.py`](../entries/goodk/v1_core.py)（仅作工具壳） | 纯 K 线触发兼容入口；`elastic_snapback` 逆势摸顶/抄底已由 `Run 208` 全线证伪淘汰 | `elastic_snapback/v1.py`（已证伪归档） |

---

## 三、离场层 `exits/`（17 文件 → 4 大核心离场/预警原型）

| # | 离场 / 预警原型 | 主推底座（优先调用） | 一句话大白话（怎么管仓位与平仓） | 同族历史旧版 / 归档文件（不再新增依赖） |
|---:|---|---|---|---|
| **X1** | **阶梯追踪与双速净赚锁利** | [`dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v3.py`](../exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v3.py) | 统一封装纯 1 手全进全出 `X0`（+2R 阶梯保本 + 3 ATR 追踪吃肥尾）与 `DS4 / DS5`（+0.65R / +0.85R 覆盖 2 跳成本净赚锁利保高胜率） | `dualspeed_rail_fast_exit_v1.py`, `v2.py`; `scurve_tier_routed_exit/v1.py`, `v2.py`; `scurve_traj_river/v1.py` |
| **X2** | **轨道豁免与呼吸囊接力** | [`orbit_rail_exit/orbit_rail_exit_v2.py`](../exits/orbit_rail_exit/orbit_rail_exit_v2.py) | 顺畅成轨后豁免固定价格吊灯，沿外轨与呼吸囊缩口接力离场（后续待测成轨提档 `MA20 下穿 MA35`，见 `BACKLOG-20261202-01`） | `orbit_rail_exit_v1.py` |
| **X3** | **离场侧衰竭 / 危险 K / 勺子预警器** | [`parabolic_danger_k/v1.py`](../exits/parabolic_danger_k/v1.py) + [`ma_spoon/v1_1.py`](../exits/ma_spoon/v1_1.py) + [`ma5_exhaust/v2_unified_fsm.py`](../exits/ma5_exhaust/v2_unified_fsm.py) | 极拉后首根层流破裂危险 K、快线勺子钝化与 MA5/10 退窗失速预警器；仅作收紧止损或禁追高信号挂载 | `ma5_exhaust/v1.py`; `wave2_decay_exit/v1.py` |
| **X4** | **快收与固定目标离场** | *(无现役主推)* | 早期测试的 MA3 快收与固定止盈目标，均因严重削平肥尾在全市场回测中证伪 | `climax_ma3_exit/v1.py`, `v2.py`; `fast_scalp_exit/v1.py`; `meanrev_target/v1.py` |

---

## 四、仓库 `1,201` 份 `.md` 文档真实分布（降噪参考）

- **历史回测与旧存档占 73%**：`e08_backtest/runs/`（209 份）+ `quant_lib/backtests/`（187 份）+ `shotcut/conversations/`（150 份）+ `checkpoints/`（113 份）+ `runtime/`（151 份）+ `handoff/archive/`（77 份）= **887 份**。
- **真正干扰 AI 每次开工的瓶颈只有 1 处**：原 [`NOW.md`](../../NOW.md) 膨胀至 `573` 行 / `204 KB`，超过单次读取上限导致截断。归档压缩回 `<= 60` 行后，AI 开工即能 100% 完整读清当前唯一主线、十大底座与固定考卷，不再受旧文件干扰。
