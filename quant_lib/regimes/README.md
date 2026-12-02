# 行情背景｜图上正在发生什么？


先看图上哪一段需要解释，再找对应行。MA 后面的数字是均线的棒数。以下用上涨举例的地方，空头按相反方向理解。背景模块可持续输出状态；什么时候允许开仓，由配方决定。


## 横盘、突破与趋势起步

| 模块文件夹（点击看说明或源码） | 图上看到什么 | 怎样识别 |
|---|---|---|
| [box_ma_compression_fsm](box_ma_compression_fsm/FORMULA.md) | 多条均线挤成一束，价格冲出箱边 | 同时看均线带是否变窄、价格有没有形成箱体，以及后面的 K 是否确认突破。 |
| [consolidation_breakout_fsm](consolidation_breakout_fsm/FORMULA.md) | 价格盘整后离开原区间 | 先标出盘整，再跟踪脱离。看价格从盘整到离开的过程用这项；特别关心均线束压缩时看上一项。 |
| [staircase_ma_combing_fsm](staircase_ma_combing_fsm/FORMULA.md) | 一浪比一浪高，均线逐渐排顺 | 同时追踪高点和低点是否一起抬高，以及均线是否随波段逐步理顺。 |
| [fresh_slow_arc_first_wave](fresh_slow_arc_first_wave/v1.py) | 慢线刚拐过来后的第一波 | 先找慢均线的圆弧转向，再区分第一次顺势波动和后续重复机会。 |
| [wave1_deduction_arm_fsm](wave1_deduction_arm_fsm/FORMULA.md) | 第一波走得顺，后面均线有没有条件接上 | 看第一波推进的效率，再用即将移出均线窗口的旧收盘价计算余量。 |
| [ma_cascade_progression_fsm](ma_cascade_progression_fsm/FORMULA.md) | 短线先走，中慢线陆续跟上 | 记录哪些结构先出现、哪些后来才接上，再判当前阶段。`v3` 相比 `v2` 新增三项修复：收盘与 MA20 越过 MA60 后释放旧 `120/168` 滞后假冲突、`T2.5` 非对称迟滞锁存 `[0.08, 0.15]` 防大好 K 撑大 ATR 闪退，以及全阶段统一屏蔽未破压缩箱体内部假信号。 |
| [seq_arc_cascade_fsm](seq_arc_cascade_fsm/FORMULA.md) | 底部或顶部大转折后，`MA20 -> MA35 -> MA50 [-> MA60]` 由快到慢依次画出圆弧底/顶，或 `MA35` 先构筑外包圆弧顶/底再带动 `10-20-35` 同向成弧扇形 | 复用单均线翻转圆弧计时器，检查各均线是否先后转弧、快线速度大于慢线呈扇形拉开且不在压缩箱体内，触发后输出 `SAC3_WAVE12_CASCADE` 一二浪主升背景许可。`v2` 相比 `v1` 增补 `MA35` 宽外包圆弧压顶/托底（`bsr35 > bsr20`）叠 `10-20-35` 同向反弧扇形与 `MA35 -> MA50` 接力分支。 |
| [early_arc_pre_cross_fsm](early_arc_pre_cross_fsm/early_arc_pre_cross_v1.py) | 快线 `5/10` 已先拐头、收盘越过 `MA20`，但 `MA20` 与 `MA35` 尚未完成交叉的早段圆弧初转（如 `S-0795`） | 零魔数纯序三档（`F1` 预交叉收敛 / `F2` 叠 `MA20` 拐头 / `F3` 叠脱箱）。`Run 272` Gate 1+2 实证：裸追负期望，`EVO3` 拦截池内绝对边际仅 `+0.08A` 且波段 `H2` 翻负，已按 ZPJ 拍板归档挂起不进 Gate 3。 |

## 趋势运行、回调与加速

| 模块文件夹（点击看说明或源码） | 图上看到什么 | 怎样识别 |
|---|---|---|
| [ma2035_orbit_fsm](ma2035_orbit_fsm/FORMULA.md) | MA20 和 MA35 像两条平行轨道 | 看两线方向、间距和走势是否稳定。v2 还组合其他尺度的轨道背景。 |
| [ma355060_orbit_fsm](ma355060_orbit_fsm/FORMULA.md) | MA35 沿着 MA50、MA60 推进 | 观察 MA35 与两根慢线怎样排列、向哪边倾斜，区分刚开始试走与轨道已成形。 |
| [ma355060_conduction](ma355060_conduction/v1.py) | 转向从 MA35 传到更慢的线 | 跟踪三条线的方向和相互位置怎样变化。关心转向过程看这里，关心轨道是否稳定看上一项。 |
| [ma5060_dynamic_support](ma5060_dynamic_support/v1.py) | 趋势下方的 MA50、MA60 仍在托底 | 检查两线的相对位置与方向，判断短线波动时这对慢线是否仍提供同向背景。 |
| [twin_ma_floor_fsm](twin_ma_floor_fsm/FORMULA.md) | 换一对均线，检查是否贴近并同向 | 按指定的两个周期检查窄带与倾斜方向，可另接一条均线观察走势。 |
| [ma60120_corridor_bridge_fsm](ma60120_corridor_bridge_fsm/FORMULA.md) | MA60 已经走出，MA120 正在接力 | 按两根慢线构成的扇形走廊识别过渡阶段。这里允许线间有宽度。 |
| [ma_puff_shrink_fsm](ma_puff_shrink_fsm/FORMULA.md) | 两根均线反复张开、收口 | 追踪有方向的线间距，记录收缩过程和已确认的波次。 |
| [meso_wave_evolution](meso_wave_evolution/v1.py) | 第一波过后，第二波还能不能顺着走 | 在不同快中慢三线组合上观察波次、推进通道和第二波的衰减。 |
| [climax_orbit_fsm](climax_orbit_fsm/FORMULA.md) | 价格突然甩开轨道，还是沿轨稳走 | 观察推进时价格与均线轨道的分离程度，供离场配方区分急冲与稳定趋势。 |
| [orbit102035_ma3_pierce_fsm](orbit102035_ma3_pierce_fsm/FORMULA.md) | 外轨完好，反弹后被一根大阴线压回去 | 空头例：MA10、20、35 仍向下，反弹拉动快线，随后 MA3 转下、MA5 上行减速。严格 F3 要求阴线实体穿过 MA3、5、10。 |
| [rail_deep_squat_arc_fsm](rail_deep_squat_arc_fsm/FORMULA.md) | 外轨未破，价格深蹲反抽画出顶部减速圆弧后重新顺势穿回 | 同一套因果五态机（`RDS0..RDS4`）覆盖两套尺度：`Scale B` 看 `50/60+120/168` 细轨下 `MA10` 跨 `MA20` 大 S + `MA10` 顶反弧 + `MA3` 重穿 `MA20` 好 K（波段 `60m..240m` 强正、横盘 `0.00%` 误报）；`Scale A` 看 `20-35` 深口袋 + `MA5` 顶反弧（不宜无大轨裸跑），并输出 `RDS1` 反抽否决态与 `RDS4` 破前极值末段态。 |
| [trend_youth_vigor_fsm](trend_youth_vigor_fsm/FORMULA.md) | 顺排轨道刚开始走第 0~1 波旺盛扩张，还是已经折腾多轮变成鱼尾 | 在 `35-50-60` 或 `20-35-50` 三线同向倾斜且快线未破脊梁的前提下，统计建立趋势以来跌破锚线的回调波次 `dip_ord` 并看 5 棒张口或斜率是否仍在扩大；年轻旺盛期输出 `TYV2_YOUTH_VIGOR` 放行，多次回踩后转入 `TYV3_MATURE_HOLD` 提示鱼尾减速。 |
| [window_queue_pinch_fsm](window_queue_pinch_fsm/FORMULA.md) | 涨跌一段后，未来 1~3 根即将滑出均线窗口的旧 K 线已经追上当前价位，快线马上要失速缩口 | 在 `(5,10) / (10,20) / (20,35)` 走廊内比较前一根收盘价与即将退窗的 3 根旧收盘价余量 `Q_pre`，一旦余量耗尽且张口从峰值明显收窄、快线减速，输出 `WQP3_PINCH_EXHAUSTED` 供入场拦假拐头或持仓提前锁利。`v2` 相比 `v1` 在初生第 0 波（`TYV dip_ord=0`）且 `10-20-35` 扇形展开、外层 `(10,20)` 队列健康时豁免内层 `(5,10)` 正常微缩口误否决。 |
| [ma_deduction_catchup_fsm](ma_deduction_catchup_fsm/ma_deduction_catchup_v1.py) | 价格急冲后横盘滞涨，均线纯靠旧窗扣抵直线追价并在追平后斜率塌方（`TRG-0032~0034`） | 将 `SMA_P` 增量精确拆为前端推进与旧窗扣抵两项，识别扣抵占比 `>=2/3` 追价与耗尽塌方（`F1/F2/F3`）。`Run 279` Gate 1+2 实证：认形全过且与 `WQP_v2` 正交，但全市场上多数实为强势牛旗蓄势（`EVO3 F1_P20 +0.285A`、`F2_S3 +0.238A`），证伪通用禁入假说，已停 Gate 2 挂起。 |
| [fast_ma_overtake_stall_fsm](fast_ma_overtake_stall_fsm/FORMULA.md) | 价格顺势拉升一段还没跌穿 MA5，但 MA3 已经踩刹车减速、MA5 顺势速度反超 MA3，且 MA10 推进斜率也从峰值掉速 | 纯 SMA 运动学四态机：对比 MA3 与 MA5 的一阶速度与二阶加速度识别“慢线追尾快线”（`FMS1` 仅作回调预警），再叠加 MA10 相对近 5 棒峰值斜率衰减至少 22%（`FMS2`）及收盘停滞/破扣抵价（`FMS3`），区分途中微调与短波衰竭，供持仓端做左侧收紧止损或锁利。 |
| [ma102035_rel_5060_accel_fsm](ma102035_rel_5060_accel_fsm/FORMULA.md) | `50/60` 慢轨托底时，中前层 `10-20-35` 是在减速靠回慢轨、匀速平行推进，还是突然甩开慢轨呈扇形加速起爆或过热超伸 | 纯 SMA 无奇点反正切角差（$\Delta\theta_p=\arctan(v_p)-\arctan(v_{5060})$）五态机（`ACC0..ACC4`），输出 `ACC1` 减速靠轨、`ACC2` 匀速平行、`ACC3` 起爆扇形与 `ACC4` 过热超伸。`Run 266` Gate 1+2 实证：`ACC3` 入场过滤在 `EVO3/SCS` 反向损效（贴轨蓄势 `ACC1` 反胜），仅作纯研究留档不进 Gate 3。 |

## S 弯、真假转向与过滤

| 模块文件夹（点击看说明或源码） | 图上看到什么 | 怎样识别 |
|---|---|---|
| [single_ma_s_fsm](single_ma_s_fsm/FORMULA.md) | 一条均线的 S 弯走到了哪一步 | 沿单线追踪斜率和弯曲方向的变化。要检查多根均线配合，转下一行。 |
| [multi_ma_s_fsm](multi_ma_s_fsm/README.md) | 多根均线先后弯转并接力 | 比较快、中、慢线的弯转、相对位置及重新启动的顺序。 |
| [in_trend_s_fsm](in_trend_s_fsm/FORMULA.md) | 趋势已经走了一段，中途又出现 S 弯 | 先识别成熟趋势背景，再检查里面的快线回调和再启动。 |
| [pocket_drop_s_fsm](pocket_drop_s_fsm/FORMULA.md) | 快线回落进其他均线的夹角 | 用快线相对中慢线的位置区分落入夹角的 S 弯。要找首次价格回踩后的入场点，另看入场导航。 |
| [forefront_ma_sync_fsm](forefront_ma_sync_fsm/FORMULA.md) | 好 K 出来了，前端均线跟上了吗 | 对照触发附近快线的同步程度和好 K 补偿条件，区分快线配合与单根价格脉冲。 |
| [scurve_entry_gates](scurve_entry_gates/v1.py) | 已有 S 弯候选，还要不要放行 | 对候选点应用背景过滤条件；排查有形态却没有入场的情况从这里查。 |
| [turtle_soup_state](turtle_soup_state/FORMULA.md) | 刺破前低后又收回，或刺破前高后跌回 | 先找过去的极值，再检查越过极值及收回的顺序。单独创新高或新低还缺收回这一步。 |

## 大背景与基础计算

| 模块文件夹（点击看说明或源码） | 图上看到什么 | 怎样识别 |
|---|---|---|
| [big_ma_background](big_ma_background/FORMULA.md) | 当前回调在较长均线的哪一侧 | 根据长均线方向和价格落点给背景分类。 |
| [macro_slow_arc_fsm](macro_slow_arc_fsm/FORMULA.md) | `MA120 -> MA168` 先后弯出圆弧底/顶，或 `MA50` 站上 `MA168` 后刚走出新一轮底/顶弧（即使 `50/60` 短期微死叉） | 复用冻结 `ma_primitives/arc.py` 检查 `120->168` 慢双线先后圆弧接力（`F1`）与 `MA50/168` 圆弧一阶段（`F2`），输出 `MSA0..MSA3` 供薄码聚合层挂载（入场豁免/分级或出场慢轨参考）。 |
| [macro_trend_bg_fsm](macro_trend_bg_fsm/FORMULA.md) | 慢层大趋势是还没起势、刚起初生大背景，还是双细轨已经稳态托底 | 零魔数薄码聚合层：共享同一份 `ma_primitives` 上下文，挂载 `macro_slow_arc_v1 (MSA_F3)`、`ma60120_bridge_v1` 与 `twin_ma_floor_fsm(50,60 / 120,168)`，统一输出 `tier ∈ {0,1,2}` 与分项 `flags` 供入场/出场消融使用。 |
| [macro_context_fsm](macro_context_fsm/FORMULA.md) | 眼前的弯发生在起步、中继还是逆势段 | 把观察窗口往前拉，先看此前一大段的方向和走势，再解释最近的短形态。 |
| [macro_4regime](macro_4regime/README.md) | 想查大趋势、波段、震荡和反转起步的研究入口 | 目录说明给出宏观分类用途和来源 Run，具体实现从来源继续查。 |
| [flow_fluency](flow_fluency/FORMULA.md) | 看似都在涨，哪一段更顺畅 | 分别衡量 K 线和均线的连续推进程度，区分顺滑推进与反复折返。 |
| [ma_primitives](ma_primitives/arc.py) | 只想知道某条均线在走直线还是转圆弧 | 用斜率、弯曲和持续性计算单线几何。直线与圆弧各有独立脚本。 |
| [kline_primitives](kline_primitives/FORMULA.md) | 只想判断单根或一组 K 长什么样 | 从实体、影线和相邻 K 的位置组合出单 K、双 K、连 K、分型等基础形状；`pullback_goodk_seq_v1` 新增前序回调实体衰减/末棒逆势放大序列态与不截断母线止损锚的 3~5 根三法中继盒。 |
| [dynamic_ma_v4_ref](dynamic_ma_v4_ref/README.md) | 想复用已有动态均线算法 | 这里转接冻结引擎中的走廊、平行轨道、减速和背离等函数。 |

[行情背景](../regimes/README.md) · [入场触发](../entries/README.md) · [持仓离场](../exits/README.md) · [组合配方](../strategies/README_NAVIGATION.md) · [技术总索引](../INDEX.md)
