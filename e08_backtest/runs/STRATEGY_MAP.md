# runs 策略地图

> 核对日期 2026-11-20（America/Los_Angeles）。国内登记至 Run 158，外盘登记至 MT4-005。本文是该时点快照。

## 先看全貌

当前有 **26个独立策略账本ID**。沿用当前名册的役别，Run48为现役主干，Run48/P-G120/P-H05组成现役影子主组合，其余23个为预备役独立影子。研究候选另列。役别没有在本次整理中重新评选。

```mermaid
flowchart TD
 A[策略地图] --> B[现役主干 Run48]
 A --> C[现役影子主组合]
 C --> C1[Run48 + P-G120 + P-H05]
 C1 --> C2[X-CH3 / X-0对照 + 未保本封顶7]
 A --> D[预备役]
 D --> D1[已接独立影子 23个版本]
 D --> D2[研究室候选 尚无独立席位]
 A --> E[退役与已结案失败分支]
 B --> F[大周期背景 × 小周期触发 × 风控 × 离场]
 D1 --> F
```

**阅读顺序**：第1节查策略ID和完整runs目录链接，第2节看子策略判断及配合，第3节查未接账本候选，第4节查退役，第5节逐文件夹反查。一个run可能同时测试成功候选、失败分支及随机对照，目录本身不授予役别。

“已接影子”在本文指同时查到代码登记和当前生成看板中的该ID。是否有成交另由看板显示，零成交也可能已经接入。本文不据文件判断守护进程当时是否正常工作。

## 1. 现役与已接影子的预备役

做多以下面白话为例，做空镜像。ATR是近期波动尺子，R是一笔初始风险。表中runs含形成、修复、对照及复验，不表示这些目录中的所有版本都上线。所有目录链接显示完整文件夹名。

| 席位 / 策略ID | 役别 / 家族 | 白话入场与版本差别 | 主离场 | 影子 | Run 编号 | 对应runs |
| --- | --- | --- | --- | --- | --- | --- |
| 1 · `Run48_Base` | 现役主干及影子组合 / 双周期 | 大周期先确定顺势且不横盘，小周期回踩后快线重新抬头。MA20/MA35 托底是背景，L0/Min3 是触发。 | 主干 X-0；组合 X-CH3 | 已接 | run48、run54 | [2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity](2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/)<br>[2026-11-09_54_run48_reverify_claude](2026-11-09_54_run48_reverify_claude/) |
| 2 · `P-G120` | 现役影子组合 / 三档齿轮 | 120 分钟单图上，慢线托底，回调的快线收拢后同步抬头，或浅踩后重新启动。 | X-CH3 | 已接 | run56、run57、run64、run65、run66、run67 | [2026-11-09_56_单图10均线三档齿轮全周期消融与下钻联动验证_antigravity](2026-11-09_56_单图10均线三档齿轮全周期消融与下钻联动验证_antigravity/)、[2026-11-09_56_env_exit_decomposition_claude](2026-11-09_56_env_exit_decomposition_claude/)<br>[2026-11-09_57_run56_gears_reverify_claude](2026-11-09_57_run56_gears_reverify_claude/)<br>[2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity](2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity/)<br>[2026-11-10_65_run64_portfolio_batch3_reverify_claude](2026-11-10_65_run64_portfolio_batch3_reverify_claude/)<br>[2026-11-10_66_最终组合检验_三策略分仓配三离场及7笔总风险封顶_antigravity](2026-11-10_66_最终组合检验_三策略分仓配三离场及7笔总风险封顶_antigravity/)<br>[2026-11-10_67_run66_final_combo_reverify_claude](2026-11-10_67_run66_final_combo_reverify_claude/) |
| 3 · `P-H05` | 现役影子组合 / 深扇区 | 沿用 Run48 的强势浅回调结构，将价格离 MA20 的范围扩到 1.75～2.50 ATR，独立占策略槽。 | X-CH3 | 已接 | run62、run63、run64、run65 | [2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity](2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/)<br>[2026-11-10_63_run62_entry_batch2_reverify_claude](2026-11-10_63_run62_entry_batch2_reverify_claude/)<br>[2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity](2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity/)<br>[2026-11-10_65_run64_portfolio_batch3_reverify_claude](2026-11-10_65_run64_portfolio_batch3_reverify_claude/) |
| 4 · `P-DRL` | 预备役 / 日线下钻 | 日线或2日线齿轮启动后，限定5根大K内，到15/30/60分钟寻找同向齿轮。 | X-CH3 | 已接 | run56、run57、run64、run65 | [2026-11-09_56_单图10均线三档齿轮全周期消融与下钻联动验证_antigravity](2026-11-09_56_单图10均线三档齿轮全周期消融与下钻联动验证_antigravity/)、[2026-11-09_56_env_exit_decomposition_claude](2026-11-09_56_env_exit_decomposition_claude/)<br>[2026-11-09_57_run56_gears_reverify_claude](2026-11-09_57_run56_gears_reverify_claude/)<br>[2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity](2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity/)<br>[2026-11-10_65_run64_portfolio_batch3_reverify_claude](2026-11-10_65_run64_portfolio_batch3_reverify_claude/) |
| 5 · `P-G10m` | 预备役 / 三档齿轮 | 把同一套三档齿轮用于10分钟，小周期结构止损至少14 tick。 | X-CH3 | 已接 | run69、run71 | [2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity](2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity/)<br>[2026-11-11_71_run69_small_tf_entry_reverify_claude](2026-11-11_71_run69_small_tf_entry_reverify_claude/) |
| 6 · `S-E2_2L3L` | 预备役 / 严格S弧 | 均线先拉开、回调收口后再启动，只收背景评分至少2层且无尾部警告的机会；2/3层为单图背景。 | X-CH3 | 已接 | run93、run115、run120、run122、run123 | [2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity](2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/)<br>[2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity](2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/)<br>[2026-11-16_120_run115_d61_engine_v2_reverify_claude](2026-11-16_120_run115_d61_engine_v2_reverify_claude/)<br>[2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity](2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity/)<br>[2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity](2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity/) |
| 7 · `S-B1_Intra` | 预备役 / 动态S | 找均线回调再启动，修掉顺向实体、收盘位置和快线方向不合理的入场，运行10/15/30分钟。 | X-CH3 | 已接 | run116、run117、run118、run119、run121、run123 | [2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore](2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore/)<br>[2026-11-16_117_run116_dynamic_strend_reverify_claude](2026-11-16_117_run116_dynamic_strend_reverify_claude/)<br>[2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore](2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore/)<br>[2026-11-16_119_run118_unified_envelope_reverify_claude](2026-11-16_119_run118_unified_envelope_reverify_claude/)<br>[2026-11-16_121_S趋势反色K与快线压制Bug修复及零自由度河道同载体随机验证_antigravity_explore](2026-11-16_121_S趋势反色K与快线压制Bug修复及零自由度河道同载体随机验证_antigravity_explore/)<br>[2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity](2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity/) |
| 8 · `M-Fan_Onset` | 预备役 / 多线展开 | MA5/10/20/35排好并顺向推动，10-20及20-35间距同时刚扩大，合格顺向K才进。 | X-CH3 | 已接 | run123 | [2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity](2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity/) |
| 9 · `M-Chan_Turn` | 预备役 / 轨道回踩 | MA20/35/60形成方向稳定的轨道，回踩到快线附近但守住MA35，MA3重新抬头、顺向K站回MA5。 | X-CH3 | 已接 | run123 | [2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity](2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity/) |
| 10 · `F-SB1_StepBE` | 预备役 / 双周期S | 沿用Run48五对周期的背景，把小周期触发换为S-B1，过滤宽于2.5ATR的止损。 | StepBE | 已接 | run127、run128 | [2026-11-17_127_XCH3阶梯提损保本与宽止损过滤及账户并发封顶专项进化_antigravity_explore](2026-11-17_127_XCH3阶梯提损保本与宽止损过滤及账户并发封顶专项进化_antigravity_explore/)<br>[2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore](2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore/) |
| 11 · `S-B1_StepBE_W25` | 预备役 / 动态S升级 | 单图S-B1加宽止损过滤，并用阶梯提损控制回吐；与S-B1原版独立记账。 | StepBE | 已接 | run127、run128 | [2026-11-17_127_XCH3阶梯提损保本与宽止损过滤及账户并发封顶专项进化_antigravity_explore](2026-11-17_127_XCH3阶梯提损保本与宽止损过滤及账户并发封顶专项进化_antigravity_explore/)<br>[2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore](2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore/) |
| 12 · `U3-Wave_Tiered` | 预备役 / 自适应S | 根据波段长度找匹配的均线脊线与回调结构，背景越强风险权重越高，运行10/30/60分钟。 | X-CH3；分层0.5/0.8/1.1/1.4R | 已接 | run125、run126、run127、run128 | [2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore](2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore/)<br>[2026-11-17_126_U3波长共振分级河道进化与C1b拐头成本占比门槛及15m亏损归因_antigravity_explore](2026-11-17_126_U3波长共振分级河道进化与C1b拐头成本占比门槛及15m亏损归因_antigravity_explore/)<br>[2026-11-17_127_XCH3阶梯提损保本与宽止损过滤及账户并发封顶专项进化_antigravity_explore](2026-11-17_127_XCH3阶梯提损保本与宽止损过滤及账户并发封顶专项进化_antigravity_explore/)<br>[2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore](2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore/) |
| 13 · `P-G10m_StepBE_W25` | 预备役 / 齿轮升级 | 10分钟只取河内盘整的G1/G2，过滤宽止损，改用阶梯提损。 | StepBE | 已接 | run129、run130 | [2026-11-17_129_存量老策略换装新积木正交回测与全库帕累托前沿总榜_antigravity_explore](2026-11-17_129_存量老策略换装新积木正交回测与全库帕累托前沿总榜_antigravity_explore/)<br>[2026-11-17_130_P-G10m河内盘整与前两档过滤消融及帕累托前沿刷新_antigravity_explore](2026-11-17_130_P-G10m河内盘整与前两档过滤消融及帕累托前沿刷新_antigravity_explore/) |
| 14 · `P-G120_Tiered` | 预备役 / 齿轮分层 | 120分钟齿轮加宽止损过滤，按背景强弱调整风险权重。 | X-CH3；分层仓位 | 已接 | run129 | [2026-11-17_129_存量老策略换装新积木正交回测与全库帕累托前沿总榜_antigravity_explore](2026-11-17_129_存量老策略换装新积木正交回测与全库帕累托前沿总榜_antigravity_explore/) |
| 15 · `ZP-5m10m_LC6` | 预备役 / 自然谷 | 5/10分钟找一段自然回调或更高的次谷，恢复时进；限LowCost6和成本占比，允许至少8tick。 | StepBE | 已接 | run131、run132、run133 | [2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore](2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore/)<br>[2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore](2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore/)<br>[2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore](2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore/) |
| 16 · `Run48_D6_ContFail` | 预备役 / 双周期分仓 | 入场沿用Run48。盈利后若第二次冲高不能延续，减半；底仓继续，恢复突破后机动半仓可接回。 | D6分仓滚动 | 已接 | run131、run132、run133 | [2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore](2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore/)<br>[2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore](2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore/)<br>[2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore](2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore/) |
| 17 · `NR-P1_B3B_LC6` | 预备役 / 趋势池 | Pool1的MA35/50/60支撑仍顺向，取B3B强彩虹内的小停顿恢复，并限制趋势回调次数及LowCost6。 | StepBE | 已接 | run134、run135、run137 | [2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore](2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore/)<br>[2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore](2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore/)<br>[2026-11-18_137_Pool1v3跳空穿透与B3A次谷解锁修复及S0526至S0528消融回测_antigravity_explore](2026-11-18_137_Pool1v3跳空穿透与B3A次谷解锁修复及S0526至S0528消融回测_antigravity_explore/) |
| 18 · `NR-P3_Big_120m2d` | 预备役 / 趋势池 | 把相似的深回调、浅回调和再启动逻辑搬到更快的Pool3均线骨架，在120分钟～2日线运行。 | StepBE | 已接 | run135、run137 | [2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore](2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore/)<br>[2026-11-18_137_Pool1v3跳空穿透与B3A次谷解锁修复及S0526至S0528消融回测_antigravity_explore](2026-11-18_137_Pool1v3跳空穿透与B3A次谷解锁修复及S0526至S0528消融回测_antigravity_explore/) |
| 19 · `P-G10m_Char1v2_R2` | 预备役 / 齿轮末端过滤 | 10分钟A2齿轮加Char1 v2，拦住快线靠退窗而失稳的末端，等待慢线恢复再用R2接回。v2含PatchA。 | StepBE | 已接 | run139、run140、run141 | [2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore](2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore/)<br>[2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore](2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore/)<br>[2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore](2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore/) |
| 20 · `NR-P1_B3B_X1d` | 预备役 / 趋势池离场升级 | 与Pool1 B3B原版同类入场，在浮盈1.5～3R、吊灯尚未保护的区间识别末端失稳，按前两根极值收紧止损。 | StepBE+Char1X1d | 已接 | run138、run140 | [2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore](2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore/)<br>[2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore](2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore/) |
| 21 · `ZP-5m10m_Skip510` | 预备役 / 自然谷末端过滤 | 自然次谷原版加MA5/10末端失稳禁入，底层仍是LowCost6自然谷恢复。 | StepBE | 已接 | run138、run140 | [2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore](2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore/)<br>[2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore](2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore/) |
| 22 · `P-G10m_Char1v1_R2` | 预备役 / 齿轮末端对照 | 与v2同样采用A2和R2，但末端识别用Char1 v1，保留为判断PatchA有没有帮助的独立对照。 | StepBE | 已接 | run139、run141、run142 | [2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore](2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore/)<br>[2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore](2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore/)<br>[2026-11-18_142_样本到几何公式复审与公平富集基线诊断_antigravity](2026-11-18_142_样本到几何公式复审与公平富集基线诊断_antigravity/) |
| 23 · `WTA-E0_ZC3T_Slope` | 预备役 / 大趋势合池 | 先过成本和活跃度门槛，再只做WT_A大趋势；自然谷或Pool1青年段任一触发可入，再排除三档骨架损坏。 | StepBE | 已接 | run147、run149、run150、run151、run152 | [2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore](2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore/)<br>[2026-11-18_149_全15品种全8周期统一物理活跃度门槛与长拿短拿分流普适性回测_antigravity_explore](2026-11-18_149_全15品种全8周期统一物理活跃度门槛与长拿短拿分流普适性回测_antigravity_explore/)<br>[2026-11-18_150_D68零常数河道稳定扩张三刻画与自适应走廊K线配合消融及魔法数字清查_antigravity_explore](2026-11-18_150_D68零常数河道稳定扩张三刻画与自适应走廊K线配合消融及魔法数字清查_antigravity_explore/)<br>[2026-11-18_151_十样本起爆与动能衰减解剖及去魔法数字推保本与多账户独立K1回测_antigravity_explore](2026-11-18_151_十样本起爆与动能衰减解剖及去魔法数字推保本与多账户独立K1回测_antigravity_explore/)<br>[2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore](2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore/) |
| 24 · `WTA-Onset_ZC3T_Slope` | 预备役 / 大趋势起爆扩招 | 与上一版共用背景、过滤和离场，把自然谷入口扩为Onset起爆恢复，再与Pool1青年段合并。 | StepBE | 已接 | run151、run152 | [2026-11-18_151_十样本起爆与动能衰减解剖及去魔法数字推保本与多账户独立K1回测_antigravity_explore](2026-11-18_151_十样本起爆与动能衰减解剖及去魔法数字推保本与多账户独立K1回测_antigravity_explore/)<br>[2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore](2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore/) |
| 25 · `ZC510_All_NonCR_Wait3R` | 预备役 / MA5/10曲率 | MA5/10/20顺排且中慢线推进，5/10先收口再重新弯起；保留所有波次，剔除逆大河，使用回调结构止损。 | Wait3R | 已接 | run154、run155、run156、run158 | [2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore](2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore/)<br>[2026-11-19_155_ZC510叠加大河与v4平行轨道跨周期过滤单变量交互消融回测_antigravity_explore](2026-11-19_155_ZC510叠加大河与v4平行轨道跨周期过滤单变量交互消融回测_antigravity_explore/)<br>[2026-11-19_156_ZC510_All_NonCR冻结闭卷Val_Pre2025跨期验证与止损波次时钟对照_antigravity](2026-11-19_156_ZC510_All_NonCR冻结闭卷Val_Pre2025跨期验证与止损波次时钟对照_antigravity/)<br>[2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity](2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity/) |
| 26 · `ZC510_All_NonCR_BigA2_Wait3R` | 预备役 / 曲率防走老对照 | 与上一版同底座；仅在60分钟～2日线已经顺大河时，关闭第二波及以后机会，减少末端追入。 | Wait3R | 已接 | run157、run158 | [2026-11-19_157_explore_ZC510防走老趋势末端三类无根数机制单变量消融回测_antigravity](2026-11-19_157_explore_ZC510防走老趋势末端三类无根数机制单变量消融回测_antigravity/)<br>[2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity](2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity/) |

### 影子组合怎样配合

| 组合ID | 成员和关系 | 影子接入 | 依据 |
| --- | --- | --- | --- |
| PORT_Core3_XCH3_Cap7 | Run48、P-G120、P-H05各占独立策略槽，共用X-CH3，同时未保本仓最多7笔 | 已接，主组合 | Run64/65/66/67 |
| PORT_Core3_X0_Cap7 | 同成员、同封顶，离场换X-0 | 已接，对照组合 | Run66/67 |
| PORT_Core3_XCH3_Uncapped / PORT_Core3_X0_Uncapped | 同三成员，取消总笔数封顶，看封顶少做了哪些机会 | 已接，参照组合 | 当前账本portfolio_configs |
| PORT_R48_G120_XCH3_Cap7 / PORT_R48_G120_X0_Cap7 | 只取Run48和P-G120，比较去掉深扇区后的组合 | 已接，参照组合 | 当前账本portfolio_configs |

同策略同品种K=1表示多个周期信号会竞争同一持仓位置；不同独立席位是并列模拟。所有席位同时观察不等于将26个席位的仓位直接相加。

### 目前正在并列比较的版本

- 10分钟齿轮A2、Char1 v1+R2、Char1 v2+R2保留原版与补丁对照。名册约定各满30笔指定冻结后新平仓再裁判。
- WTA E0与Onset共用背景、过滤和离场，主要比较入场扩招，各满50笔冻结后新平仓再裁判。
- ZC510 #25与#26共用离场和底座，主要比较BigA2过滤，各满50笔冻结后新平仓再裁判。#26尚无该补丁的Val_Pre2025闭卷证据。
- ZC510在国内有跨期验证，MT4-005外盘结果失败，名册限定国内使用。低摩擦6品种的选择含历史表现因素，其结果适用范围见当前名册。

## 2. 子策略如何判断、怎样配合

四种关系要区分：**AND**表示全部满足才进；**OR**表示任一触发可以进；**先后接力**表示先发生A再等B；**分仓组合**表示分别进场记账。

| 家族 | 子策略或零件 | 大白话判断 | 配合方式 |
| --- | --- | --- | --- |
| Run48 | MA20承载 / MA35承载 | 大周期由哪条中线稳稳托住，方向不能明显坏掉 | 背景通道选择，再AND小周期触发 |
| Run48 | L0_Base | 小周期快线靠拢后一起抬头，顺向K站回快线上 | 入场触发 |
| Run48 | Min3_5MA | 强势中只浅踩一下，快线碰过中线后重新抬头 | 与普通触发择一；深扇扩展另立P-H05 |
| Run48 | M35_Unlock标签 | 表示走了MA35承载通道；现有branch优先写此标签 | 与触发层交叉，不能仅凭branch区分实际L0/Min3贡献 |
| 齿轮 | G1 / G2 / G3 | 回调所涉及的线由快到慢，下面分别靠10/20/35、20/35/60、35/60/120托住 | 各档择机，受K=1约束 |
| 齿轮 | Sync / Min3 | Sync等回调线收拢后共同抬头；Min3等一次浅踩后快线重新上抬和顺向K确认 | 每档二选一，合计6个触发标签 |
| S趋势 | 拉开、收口、再启动 | 快慢线先离开，再回调靠近，慢线承载仍在，快线重新启动 | 必须按顺序发生 |
| S趋势 | 严格E2 / 动态B1 / U3 | E2规则严格；B1修不合理触发；U3寻找适配波段长度的均线尺度 | 不同检测器版本，并列验证 |
| S趋势 | 背景2/3层、1～4档仓位 | 更多层托底可筛机会或提高风险权重，具体按版本 | 与入场AND，仓位另外决定 |
| NR趋势池 | Pool1 / Pool2 / Pool3 | 同一张图分别在35/50/60、20/35、10/20一带找承载骨架，各自用更快的线找回调恢复 | 三组均线尺度。多池叠加与跨周期接力是另测的组合 |
| NR趋势池 | B1 | 深回调期间承载中线仍坚挺，快线收复它，慢骨架未破 | 深回调分支 |
| NR趋势池 | B2A | 中间承载线也曾弯下，随后快线收复、收盘站回承载线 | 第一段修复触发 |
| NR趋势池 | B2B | B2A后再小回调，守住骨架，再恢复一次 | B2A后接力 |
| NR趋势池 | B3A | 大支撑上方的浅走廊回调，恢复即触发 | 浅回调分支 |
| NR趋势池 | B3B / Youth | 更强的多线彩虹排列里出现微停顿再启动，Youth再约束这一轮回踩次数及脊线状态 | B3B AND青年段；LC6是另加的品种范围 |
| 自然谷ZP | 主谷 / 次谷恢复 | 回调形成局部低点后恢复；高位连续微调要识别较新的次谷 | 时序状态机，具体版本见132/133 |
| 末端识别 | Char1 v1/v2、PatchA | 检查快线还能否靠新价格推动，或只是旧价格滚出窗口造成摇摆 | 可禁入或收紧离场，v2附补丁，不等同所有策略通用 |
| 二次入场 | R1 / R2 | R1等慢线形成新S；R2等缓冲恢复并重新突破 | 拒入/退出后再等条件，当前PG席位用R2 |
| WTA | WT_A + E0/Onset + ZC3T | 先确认较大趋势；自然谷与Pool1触发合池；再在三档均线骨架中剔除深长回调损坏 | 背景AND（入口A OR入口B）AND排除损坏 |
| ZC510 | Curv / W1 / All | 只盯5/10回调曲率重新转顺，10/20继续推进；W1只取首波，All容许后续波次 | W1/All是版本选择 |
| ZC510 | NonCR / BigA2 / SmallB2 | NonCR拦逆大河；BigA2在大周期顺河时关第二波以后；SmallB2在小周期老化段限制后续波 | #25仅NonCR，#26加BigA2。SmallB2为研究分支 |
| 风控 | W25 / 14t / U_Gate2 | 分别防过宽止损、过窄止损与成本占风险过高；具体版本门槛不同 | 与入场AND，不能当作独立完整策略 |

### 离场零件

| 离场 | 白话逻辑 | 与谁配合 |
| --- | --- | --- |
| X-0 | 达到2R先兑现一半，余仓按原均线及保护规则跟踪；48根未达到2R退出 | Run48主干，各影子对照 |
| X-CH3 | 不先平半，3R后启用3ATR吊灯，保护价只向盈利方向移动；48根未达2R退出 | 原三策略组合及表中标注的候选 |
| StepBE | 1.4R后先缩小最大亏损，2R后抬保护位，再接3R吊灯。当前保护位至少max(0.15R,2tick) | 多数日内/超短候选；保护价仍有跳空成交风险 |
| Wait3R | 保留结构止损，达到3R才让3ATR吊灯接管，保留48根未达2R超时 | #25/#26有专用严格因果实现，不能只凭名字假定等同所有X-CH3历史版本 |
| D6 | 先保留正常回调，第二次延续失败才减半，恢复再接回机动半仓 | Run48_D6_ContFail |
| Char1X1d | 在1.5～3R盲区出现末端失稳时收紧至近期两根极值 | NR-P1_B3B_X1d |
| X-M20 | 达到过2R后，大周期收盘反穿MA20离场，保留滞涨检查 | 预备役离场专账，已接shadow_exit_ledger，未进三策略主组合 |

## 3. 没有独立影子席位的预备役与研究分支

“无”表示26个独立ID及离场专账中未找到对应独立版本；部分零件已并入其他版本。

| 研究线 / 候选 | 白话逻辑与子分支 | 独立影子 | Run 编号 | 对应runs |
| --- | --- | --- | --- | --- |
| 早期改进与风险预算 | 逆大河、周期对优先级、小止损过滤部分已并入Run48；分板块/账户风险预算、3R锁利等仍有复验方案。 | 部分并入，完整方案无 | run49、run50、run51 | Run 49（原目录已移除，见登记表）<br>Run 50（原目录已移除，见登记表）<br>Run 51（原目录已移除，见登记表） |
| H-08微观反排 | 小周期20/35坚决逆向时拦入场。 | 无 | run62、run63 | [2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity](2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/)<br>[2026-11-10_63_run62_entry_batch2_reverify_claude](2026-11-10_63_run62_entry_batch2_reverify_claude/) |
| S形识别及好K | S弧几何、软评分、好K/危险K、载体扩充和接力加仓。严格E2/B1部分衍生席位已在第1节。 | 完整研究变体无 | run76、run87、run88、run107、run89、run93、run97、run98、run99、run100、run101、run102、run104、run106、run108、run114、run115、run122 | [2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity](2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity/)<br>[2026-11-12_87_S趋势第一阶段拉开几何_antigravity](2026-11-12_87_S趋势第一阶段拉开几何_antigravity/)<br>[2026-11-12_88_S趋势第一阶段分层检验_antigravity](2026-11-12_88_S趋势第一阶段分层检验_antigravity/)、[2026-11-15_107_run87_88_stage1_geometry_reverify_claude](2026-11-15_107_run87_88_stage1_geometry_reverify_claude/)<br>[2026-11-12_89_S趋势统一两阶段鼓包结构核对_antigravity](2026-11-12_89_S趋势统一两阶段鼓包结构核对_antigravity/)<br>[2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity](2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/)<br>[2026-11-15_97_H22至H24三独立K线识别器与样本覆盖率及千根触发率自检_antigravity](2026-11-15_97_H22至H24三独立K线识别器与样本覆盖率及千根触发率自检_antigravity/)<br>[2026-11-15_98_run97_kbar_recognizers_reverify_claude](2026-11-15_98_run97_kbar_recognizers_reverify_claude/)<br>[2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity](2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity/)<br>[2026-11-15_100_sample_0015_s0405_anatomy_claude](2026-11-15_100_sample_0015_s0405_anatomy_claude/)<br>[2026-11-15_101_s_trend_pair_ladder_recognition_claude](2026-11-15_101_s_trend_pair_ladder_recognition_claude/)<br>[2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity](2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity/)<br>[2026-11-15_104_run102_h25_ladder_reverify_claude](2026-11-15_104_run102_h25_ladder_reverify_claude/)<br>[2026-11-15_106_run99_kbar_v22_reverify_claude](2026-11-15_106_run99_kbar_v22_reverify_claude/)<br>[2026-11-15_108_kbar_v22_step_ablation_claude](2026-11-15_108_kbar_v22_step_ablation_claude/)<br>[2026-11-16_114_D61正式回测引擎设计段调通与冻结_antigravity](2026-11-16_114_D61正式回测引擎设计段调通与冻结_antigravity/)<br>[2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity](2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/)<br>[2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity](2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity/) |
| C1/C2/C3与U1/U2 | C1看20直线+35弧线；C2看速度；C3放宽打分。U1用固定三线组，U2用隐含中线。U3衍生版已接。 | 这些独立版本无 | run124、run125、run126 | [2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore](2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore/)<br>[2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore](2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore/)<br>[2026-11-17_126_U3波长共振分级河道进化与C1b拐头成本占比门槛及15m亏损归因_antigravity_explore](2026-11-17_126_U3波长共振分级河道进化与C1b拐头成本占比门槛及15m亏损归因_antigravity_explore/) |
| 固定小目标/快离场 | 预设小目标或危险K就走，Run122短线网格暂放。 | 无 | run80、run81、run122 | [2026-11-11_80_short_segment_parts_claude](2026-11-11_80_short_segment_parts_claude/)<br>[2026-11-11_81_bulge_impulse_entry_claude](2026-11-11_81_bulge_impulse_entry_claude/)<br>[2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity](2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity/) |
| NR多池及跨周期接力 | 同图多个支撑池共振，或高一周期先在池中，再看本周期。Pool2/多池合成版本尚无独立ID。 | 部分单池版已接，其余无 | run134、run135、run137 | [2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore](2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore/)<br>[2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore](2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore/)<br>[2026-11-18_137_Pool1v3跳空穿透与B3A次谷解锁修复及S0526至S0528消融回测_antigravity_explore](2026-11-18_137_Pool1v3跳空穿透与B3A次谷解锁修复及S0526至S0528消融回测_antigravity_explore/) |
| Char1 v3/动态选品种周期 | 按退窗余量替换经验阈值；滚动选品种或周期。属于新方案和偏误诊断。 | 无 | run143、run144、run145、run146 | [2026-11-18_143_冻结策略15m30m跨期Pre2025准样本外与去LowCost6品种名单检验_antigravity](2026-11-18_143_冻结策略15m30m跨期Pre2025准样本外与去LowCost6品种名单检验_antigravity/)<br>[2026-11-18_144_零常数前瞻退窗余量Char1v3十档单调性与补丁准入四条消融_antigravity_explore](2026-11-18_144_零常数前瞻退窗余量Char1v3十档单调性与补丁准入四条消融_antigravity_explore/)<br>[2026-11-18_145_Run143与144跨期15m30m独立分表对齐及涨跌停ATR极值保底与中位数复核_antigravity](2026-11-18_145_Run143与144跨期15m30m独立分表对齐及涨跌停ATR极值保底与中位数复核_antigravity/)<br>[2026-11-18_146_滚动选品种与滚动选周期的选择偏差检验_antigravity](2026-11-18_146_滚动选品种与滚动选周期的选择偏差检验_antigravity/) |
| 工种A/B与动态晋升 | 大趋势长拿，非大趋势用更严入口短拿，走强后晋升长拿；测试双工种组合。WTA两席后来只选其中固定配方。 | 其他配方无 | run147、run148、run149、run150、run151、run152 | [2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore](2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore/)<br>[2026-11-18_148_NR_P1_Fix1B1Reset分支评估与LC6工种B去F2二次延续失败及超短组合增量回测_antigravity_explore](2026-11-18_148_NR_P1_Fix1B1Reset分支评估与LC6工种B去F2二次延续失败及超短组合增量回测_antigravity_explore/)<br>[2026-11-18_149_全15品种全8周期统一物理活跃度门槛与长拿短拿分流普适性回测_antigravity_explore](2026-11-18_149_全15品种全8周期统一物理活跃度门槛与长拿短拿分流普适性回测_antigravity_explore/)<br>[2026-11-18_150_D68零常数河道稳定扩张三刻画与自适应走廊K线配合消融及魔法数字清查_antigravity_explore](2026-11-18_150_D68零常数河道稳定扩张三刻画与自适应走廊K线配合消融及魔法数字清查_antigravity_explore/)<br>[2026-11-18_151_十样本起爆与动能衰减解剖及去魔法数字推保本与多账户独立K1回测_antigravity_explore](2026-11-18_151_十样本起爆与动能衰减解剖及去魔法数字推保本与多账户独立K1回测_antigravity_explore/)<br>[2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore](2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore/) |
| 首回10/20走廊 | 较深回调修复后，第一次回到10/20走廊，站稳或突破前峰才进。ZC510是后来另立的曲率入口。 | C1独立版无 | run153、run154 | [2026-11-19_153_首回10_20走廊型零魔数识别器与第1轮看图认形_antigravity_explore](2026-11-19_153_首回10_20走廊型零魔数识别器与第1轮看图认形_antigravity_explore/)<br>[2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore](2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore/) |
| ZC510其他入口/止损/组合 | GapTurn看间距拐点、TouchHalf看回踩位置；Swing8换止损，TP2R/No48换离场，Split5050将小大周期各分一半风险。#25/#26采用已固定配方。 | 其他版本无 | run154、run155、run156、run157、run158 | [2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore](2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore/)<br>[2026-11-19_155_ZC510叠加大河与v4平行轨道跨周期过滤单变量交互消融回测_antigravity_explore](2026-11-19_155_ZC510叠加大河与v4平行轨道跨周期过滤单变量交互消融回测_antigravity_explore/)<br>[2026-11-19_156_ZC510_All_NonCR冻结闭卷Val_Pre2025跨期验证与止损波次时钟对照_antigravity](2026-11-19_156_ZC510_All_NonCR冻结闭卷Val_Pre2025跨期验证与止损波次时钟对照_antigravity/)<br>[2026-11-19_157_explore_ZC510防走老趋势末端三类无根数机制单变量消融回测_antigravity](2026-11-19_157_explore_ZC510防走老趋势末端三类无根数机制单变量消融回测_antigravity/)<br>[2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity](2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity/) |

## 4. 退役与已结案失败版本

沿用名册明确退役项，并另列新实验已否定的具体分支。某分支失败不会自动撤销其同家族已接影子版本。尚在代码和看板的23个预备役均保留原状态。

| 策略或失败分支 | 原判断逻辑 | 结案/役别及影子情况 | Run 编号 | 对应runs或归档 |
| --- | --- | --- | --- | --- |
| 旧P指数/审美打分/双引擎/多周期穿透 | 用扇形回弹、审美分数或多周期共振触发。 | 旧引擎由48替代，部分原目录已移除；本账本无这些旧引擎ID | run1、run2、run3、run4、run5、run6、run21、run22、run32、run33、run35、run36、run37、run38、run39、run40、run41、run42、run43、run46 | Run 1（原目录已移除，见登记表）<br>Run 2（原目录已移除，见登记表）<br>Run 3（原目录已移除，见登记表）<br>Run 4（原目录已移除，见登记表）<br>Run 5（原目录已移除，见登记表）<br>Run 6（原目录已移除，见登记表）<br>Run 21（原目录已移除，见登记表）<br>Run 22（原目录已移除，见登记表）<br>Run 32（原目录已移除，见登记表）<br>Run 33（原目录已移除，见登记表）<br>Run 35（原目录已移除，见登记表）<br>Run 36（原目录已移除，见登记表）<br>[2026-11-06_37_sample_process_types_claude](2026-11-06_37_sample_process_types_claude/)<br>[2026-11-06_38_b_type_dynamics_claude](2026-11-06_38_b_type_dynamics_claude/)<br>[2026-11-06_39_aesthetic_dynamics_claude](2026-11-06_39_aesthetic_dynamics_claude/)<br>Run 40（原目录已移除，见登记表）<br>Run 41（原目录已移除，见登记表）<br>[2026-11-06_42_六大Bug修复与单变量消融基准_antigravity](2026-11-06_42_六大Bug修复与单变量消融基准_antigravity/)<br>[2026-11-06_43_横盘过滤与MFE离场解剖_antigravity](2026-11-06_43_横盘过滤与MFE离场解剖_antigravity/)<br>[2026-11-08_46_回测引擎Bug清洗与跨级别叠单及全历史形态事件研究_antigravity](2026-11-08_46_回测引擎Bug清洗与跨级别叠单及全历史形态事件研究_antigravity/) |
| H01/H03/H04/H07/H10 | MA20减速拦截或早退；止损后再进；余仓缩口或反穿早退；过热离场。 | 历史名册退役，无独立席位 | run60、run61、run62、run63 | [2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity](2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity/)<br>[2026-11-10_61_run60_exit_batch1_reverify_claude](2026-11-10_61_run60_exit_batch1_reverify_claude/)<br>[2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity](2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/)<br>[2026-11-10_63_run62_entry_batch2_reverify_claude](2026-11-10_63_run62_entry_batch2_reverify_claude/) |
| H06/H11/H12 | 用开口过大等条件拦机会。 | 历史名册退役，无独立席位 | run62、run63 | [2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity](2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/)<br>[2026-11-10_63_run62_entry_batch2_reverify_claude](2026-11-10_63_run62_entry_batch2_reverify_claude/) |
| H13下钻离场 | 持大周期单时去更小周期找退出。 | 当批未通过，无独立席位 | run68、run70 | [2026-11-11_68_小周期测试A批_跨k级下钻离场18格全矩阵与环境稳健性检验_antigravity](2026-11-11_68_小周期测试A批_跨k级下钻离场18格全矩阵与环境稳健性检验_antigravity/)<br>[2026-11-11_70_run68_small_tf_exit_reverify_claude](2026-11-11_70_run68_small_tf_exit_reverify_claude/) |
| H15/H16打分 | 把S形态质量压成分数或几个变量筛单。 | 历史名册退役，无独立席位 | run73、run74 | [2026-11-11_73_H15两版预登记与四连续变量五分位单调性及拦截消融检验_antigravity](2026-11-11_73_H15两版预登记与四连续变量五分位单调性及拦截消融检验_antigravity/)<br>[2026-11-11_74_H16单周期均线形态5变量对STR_V2_0012样本眼光识别AUC与分层检验_antigravity](2026-11-11_74_H16单周期均线形态5变量对STR_V2_0012样本眼光识别AUC与分层检验_antigravity/) |
| 缩口离场/鼓包影响K/七条不做理由 | 均线收口就退，或鼓包+强K才进，再加主观看图过滤。 | 历史名册退役；部分未独立复验，见登记表 | run55、run80、run81、run82 | [2026-11-09_55_均线缩口离场与鼓包非鼓包全品种消融_antigravity](2026-11-09_55_均线缩口离场与鼓包非鼓包全品种消融_antigravity/)<br>[2026-11-11_80_short_segment_parts_claude](2026-11-11_80_short_segment_parts_claude/)<br>[2026-11-11_81_bulge_impulse_entry_claude](2026-11-11_81_bulge_impulse_entry_claude/)<br>[2026-11-11_82_zpj_reasons_on_run81_claude](2026-11-11_82_zpj_reasons_on_run81_claude/) |
| S软/松门槛及部分加仓早退 | S规则放宽或好K叠加、动态加仓与快速离场。 | Run122按冻结标准部分FAIL、部分证据不足；严格E2及后续B1仍单列，不整体退役 | run116、run117、run118、run119、run121、run122 | [2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore](2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore/)<br>[2026-11-16_117_run116_dynamic_strend_reverify_claude](2026-11-16_117_run116_dynamic_strend_reverify_claude/)<br>[2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore](2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore/)<br>[2026-11-16_119_run118_unified_envelope_reverify_claude](2026-11-16_119_run118_unified_envelope_reverify_claude/)<br>[2026-11-16_121_S趋势反色K与快线压制Bug修复及零自由度河道同载体随机验证_antigravity_explore](2026-11-16_121_S趋势反色K与快线压制Bug修复及零自由度河道同载体随机验证_antigravity_explore/)<br>[2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity](2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity/) |
| ZC510严格顺河/平行轨道过滤 | 只留大河全部顺排，或要求另一套平行轨道再确认。 | Run155否定该批过滤；剔逆河NonCR的基线保留 | run155 | [2026-11-19_155_ZC510叠加大河与v4平行轨道跨周期过滤单变量交互消融回测_antigravity_explore](2026-11-19_155_ZC510叠加大河与v4平行轨道跨周期过滤单变量交互消融回测_antigravity_explore/) |
| ZC510 Swing8+Wait3R及X1d迁移 | 更换为8根极值止损配宽离场，或从其他家族搬来提前收紧。 | Run157/158对应迁移版本未被采纳；其他家族的X1d影子仍保留 | run157、run158 | [2026-11-19_157_explore_ZC510防走老趋势末端三类无根数机制单变量消融回测_antigravity](2026-11-19_157_explore_ZC510防走老趋势末端三类无根数机制单变量消融回测_antigravity/)<br>[2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity](2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity/) |

旧引擎已移出的文件见 [OLD_ENGINES_ARCHIVE.md](../../knowledge/OLD_ENGINES_ARCHIVE.md) 和 [国内登记表](RUN_REGISTRY.md)。已移除目录不能提供虚构路径。

## 5. 每个现存runs文件夹反查

以下按实际磁盘目录列举。名称保留agent后缀以区分撞号。角色说明是检索路标，精确策略役别请回第1～4节按版本查。单纯复验、样本解剖、核心验收和成本诊断不额外计作策略。

| 文件夹（可点击） | 在地图中的用途 |
| --- | --- |
| [2026-11-04_20_学生归纳入场离场_claude](2026-11-04_20_学生归纳入场离场_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-05_23_整合裁判_棕榈油试跑_claude](2026-11-05_23_整合裁判_棕榈油试跑_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-05_24_入场解剖演示_claude](2026-11-05_24_入场解剖演示_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-05_25_entry_gates_ma20_exit_claude](2026-11-05_25_entry_gates_ma20_exit_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-05_28_good_k_score_claude](2026-11-05_28_good_k_score_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-05_29_k_geometry_claude](2026-11-05_29_k_geometry_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-06_34_ma_fan_vs_background_claude](2026-11-06_34_ma_fan_vs_background_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-06_37_sample_process_types_claude](2026-11-06_37_sample_process_types_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-06_38_b_type_dynamics_claude](2026-11-06_38_b_type_dynamics_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-06_39_aesthetic_dynamics_claude](2026-11-06_39_aesthetic_dynamics_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-06_42_六大Bug修复与单变量消融基准_antigravity](2026-11-06_42_六大Bug修复与单变量消融基准_antigravity/) | 旧引擎或早期样本/工具支持，退役与支持混存 |
| [2026-11-06_43_横盘过滤与MFE离场解剖_antigravity](2026-11-06_43_横盘过滤与MFE离场解剖_antigravity/) | 旧引擎或早期样本/工具支持，退役与支持混存 |
| [2026-11-08_46_回测引擎Bug清洗与跨级别叠单及全历史形态事件研究_antigravity](2026-11-08_46_回测引擎Bug清洗与跨级别叠单及全历史形态事件研究_antigravity/) | 旧引擎或早期样本/工具支持，退役与支持混存 |
| [2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity](2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/) | 关联 `Run48_Base` |
| [2026-11-09_52_用户Trend样本与Run48信号比对及漏识别门控归因_antigravity](2026-11-09_52_用户Trend样本与Run48信号比对及漏识别门控归因_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-09_53_Trend样本漏识别三假设全历史单变量消融_antigravity](2026-11-09_53_Trend样本漏识别三假设全历史单变量消融_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-09_54_run48_reverify_claude](2026-11-09_54_run48_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-09_55_均线缩口离场与鼓包非鼓包全品种消融_antigravity](2026-11-09_55_均线缩口离场与鼓包非鼓包全品种消融_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-09_56_env_exit_decomposition_claude](2026-11-09_56_env_exit_decomposition_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-09_56_单图10均线三档齿轮全周期消融与下钻联动验证_antigravity](2026-11-09_56_单图10均线三档齿轮全周期消融与下钻联动验证_antigravity/) | 关联 `P-G120`、`P-DRL` |
| [2026-11-09_57_run56_gears_reverify_claude](2026-11-09_57_run56_gears_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-09_58_core_v1与Run48逐笔对齐及17项测试验收_antigravity](2026-11-09_58_core_v1与Run48逐笔对齐及17项测试验收_antigravity/) | 公共核心验收 |
| [2026-11-10_59_core_v1_acceptance_claude](2026-11-10_59_core_v1_acceptance_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity](2026-11-10_60_第一批8条离场全历史逐笔配对与肥尾损耗检验_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-10_61_run60_exit_batch1_reverify_claude](2026-11-10_61_run60_exit_batch1_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity](2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/) | 关联 `P-H05` |
| [2026-11-10_63_run62_entry_batch2_reverify_claude](2026-11-10_63_run62_entry_batch2_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity](2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity/) | 关联 `P-G120`、`P-H05`、`P-DRL` |
| [2026-11-10_65_run64_portfolio_batch3_reverify_claude](2026-11-10_65_run64_portfolio_batch3_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-10_66_最终组合检验_三策略分仓配三离场及7笔总风险封顶_antigravity](2026-11-10_66_最终组合检验_三策略分仓配三离场及7笔总风险封顶_antigravity/) | 关联 `P-G120` |
| [2026-11-10_67_run66_final_combo_reverify_claude](2026-11-10_67_run66_final_combo_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_68_小周期测试A批_跨k级下钻离场18格全矩阵与环境稳健性检验_antigravity](2026-11-11_68_小周期测试A批_跨k级下钻离场18格全矩阵与环境稳健性检验_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity](2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity/) | 关联 `P-G10m` |
| [2026-11-11_70_run68_small_tf_exit_reverify_claude](2026-11-11_70_run68_small_tf_exit_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_71_run69_small_tf_entry_reverify_claude](2026-11-11_71_run69_small_tf_entry_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_72_sample_s0364_small_tf_review_claude](2026-11-11_72_sample_s0364_small_tf_review_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_73_H15两版预登记与四连续变量五分位单调性及拦截消融检验_antigravity](2026-11-11_73_H15两版预登记与四连续变量五分位单调性及拦截消融检验_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-11_74_H16单周期均线形态5变量对STR_V2_0012样本眼光识别AUC与分层检验_antigravity](2026-11-11_74_H16单周期均线形态5变量对STR_V2_0012样本眼光识别AUC与分层检验_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-11_75_sample_lh_speed_inversion_review_claude](2026-11-11_75_sample_lh_speed_inversion_review_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity](2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-11_77_cost_table_claude](2026-11-11_77_cost_table_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_78_bar_aggregation_check_claude](2026-11-11_78_bar_aggregation_check_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_79_sample_s0386_s60m_dynamics_claude](2026-11-11_79_sample_s0386_s60m_dynamics_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_80_short_segment_parts_claude](2026-11-11_80_short_segment_parts_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_81_bulge_impulse_entry_claude](2026-11-11_81_bulge_impulse_entry_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_82_zpj_reasons_on_run81_claude](2026-11-11_82_zpj_reasons_on_run81_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_83_s_trend_eye_round1_claude](2026-11-11_83_s_trend_eye_round1_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_84_s_trend_eye_round2_claude](2026-11-11_84_s_trend_eye_round2_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_85_s_trend_eye_round3_claude](2026-11-11_85_s_trend_eye_round3_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-11_86_s_trend_fold_marks_claude](2026-11-11_86_s_trend_fold_marks_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-12_87_S趋势第一阶段拉开几何_antigravity](2026-11-12_87_S趋势第一阶段拉开几何_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-12_88_S趋势第一阶段分层检验_antigravity](2026-11-12_88_S趋势第一阶段分层检验_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-12_89_S趋势统一两阶段鼓包结构核对_antigravity](2026-11-12_89_S趋势统一两阶段鼓包结构核对_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-12_90_S趋势统一两阶段近3月100图看盘_antigravity](2026-11-12_90_S趋势统一两阶段近3月100图看盘_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-12_91_S趋势S0388快慢线动态接力4条件近3月看盘_antigravity](2026-11-12_91_S趋势S0388快慢线动态接力4条件近3月看盘_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-12_92_S趋势S0388与S0391零锯齿单峰真收敛近3月看盘_antigravity](2026-11-12_92_S趋势S0388与S0391零锯齿单峰真收敛近3月看盘_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity](2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/) | 关联 `S-E2_2L3L` |
| [2026-11-12_94_S趋势Run93最近1年p与sh看图_antigravity](2026-11-12_94_S趋势Run93最近1年p与sh看图_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-12_95_goodk_sample_anatomy_claude](2026-11-12_95_goodk_sample_anatomy_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_100_sample_0015_s0405_anatomy_claude](2026-11-15_100_sample_0015_s0405_anatomy_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_101_s_trend_pair_ladder_recognition_claude](2026-11-15_101_s_trend_pair_ladder_recognition_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity](2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-15_103_forward_ledger_audit_claude](2026-11-15_103_forward_ledger_audit_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_104_run102_h25_ladder_reverify_claude](2026-11-15_104_run102_h25_ladder_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_105_run89_two_stage_bulge_reverify_claude](2026-11-15_105_run89_two_stage_bulge_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_106_run99_kbar_v22_reverify_claude](2026-11-15_106_run99_kbar_v22_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_107_run87_88_stage1_geometry_reverify_claude](2026-11-15_107_run87_88_stage1_geometry_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_108_kbar_v22_step_ablation_claude](2026-11-15_108_kbar_v22_step_ablation_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_109_live_monitor_k1_archive_fix_reverify_claude](2026-11-15_109_live_monitor_k1_archive_fix_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_110_live_monitor_archive_freeze_reverify_claude](2026-11-15_110_live_monitor_archive_freeze_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_96_k_tag_routes_claude](2026-11-15_96_k_tag_routes_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_97_H22至H24三独立K线识别器与样本覆盖率及千根触发率自检_antigravity](2026-11-15_97_H22至H24三独立K线识别器与样本覆盖率及千根触发率自检_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-15_98_run97_kbar_recognizers_reverify_claude](2026-11-15_98_run97_kbar_recognizers_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity](2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-16_111_D61零盈亏触发笔数与独立事件空跑自检_antigravity](2026-11-16_111_D61零盈亏触发笔数与独立事件空跑自检_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-16_112_D61零盈亏触发笔数与独立事件空跑v2修正_antigravity](2026-11-16_112_D61零盈亏触发笔数与独立事件空跑v2修正_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-16_113_run112_dryrun_v2_reverify_claude](2026-11-16_113_run112_dryrun_v2_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-16_114_D61正式回测引擎设计段调通与冻结_antigravity](2026-11-16_114_D61正式回测引擎设计段调通与冻结_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity](2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity/) | 关联 `S-E2_2L3L` |
| [2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore](2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore/) | 关联 `S-B1_Intra` |
| [2026-11-16_117_run116_dynamic_strend_reverify_claude](2026-11-16_117_run116_dynamic_strend_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore](2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore/) | 关联 `S-B1_Intra` |
| [2026-11-16_119_run118_unified_envelope_reverify_claude](2026-11-16_119_run118_unified_envelope_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-16_120_run115_d61_engine_v2_reverify_claude](2026-11-16_120_run115_d61_engine_v2_reverify_claude/) | 审查/复验/样本或成本诊断；以登记表说明为准 |
| [2026-11-16_121_S趋势反色K与快线压制Bug修复及零自由度河道同载体随机验证_antigravity_explore](2026-11-16_121_S趋势反色K与快线压制Bug修复及零自由度河道同载体随机验证_antigravity_explore/) | 关联 `S-B1_Intra` |
| [2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity](2026-11-17_122_D61检验段Val_Pre2025一次性解锁回测结案_antigravity/) | 关联 `S-E2_2L3L` |
| [2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity](2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity/) | 关联 `S-E2_2L3L`、`S-B1_Intra`、`M-Fan_Onset`、`M-Chan_Turn` |
| [2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore](2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore](2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore/) | 关联 `U3-Wave_Tiered` |
| [2026-11-17_126_U3波长共振分级河道进化与C1b拐头成本占比门槛及15m亏损归因_antigravity_explore](2026-11-17_126_U3波长共振分级河道进化与C1b拐头成本占比门槛及15m亏损归因_antigravity_explore/) | 关联 `U3-Wave_Tiered` |
| [2026-11-17_127_XCH3阶梯提损保本与宽止损过滤及账户并发封顶专项进化_antigravity_explore](2026-11-17_127_XCH3阶梯提损保本与宽止损过滤及账户并发封顶专项进化_antigravity_explore/) | 关联 `F-SB1_StepBE`、`S-B1_StepBE_W25`、`U3-Wave_Tiered` |
| [2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore](2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore/) | 关联 `F-SB1_StepBE`、`S-B1_StepBE_W25`、`U3-Wave_Tiered` |
| [2026-11-17_129_存量老策略换装新积木正交回测与全库帕累托前沿总榜_antigravity_explore](2026-11-17_129_存量老策略换装新积木正交回测与全库帕累托前沿总榜_antigravity_explore/) | 关联 `P-G10m_StepBE_W25`、`P-G120_Tiered` |
| [2026-11-17_130_P-G10m河内盘整与前两档过滤消融及帕累托前沿刷新_antigravity_explore](2026-11-17_130_P-G10m河内盘整与前两档过滤消融及帕累托前沿刷新_antigravity_explore/) | 关联 `P-G10m_StepBE_W25` |
| [2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore](2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore/) | 关联 `ZP-5m10m_LC6`、`Run48_D6_ContFail` |
| [2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore](2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore/) | 关联 `ZP-5m10m_LC6`、`Run48_D6_ContFail` |
| [2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore](2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore/) | 关联 `ZP-5m10m_LC6`、`Run48_D6_ContFail` |
| [2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore](2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore/) | 关联 `NR-P1_B3B_LC6` |
| [2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore](2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore/) | 关联 `NR-P1_B3B_LC6`、`NR-P3_Big_120m2d` |
| [2026-11-18_136_CFMMC实盘交割单手续费保证金反推与10至50万整数手保证金仿真_antigravity](2026-11-18_136_CFMMC实盘交割单手续费保证金反推与10至50万整数手保证金仿真_antigravity/) | 真实费用、保证金和整数手诊断 |
| [2026-11-18_137_Pool1v3跳空穿透与B3A次谷解锁修复及S0526至S0528消融回测_antigravity_explore](2026-11-18_137_Pool1v3跳空穿透与B3A次谷解锁修复及S0526至S0528消融回测_antigravity_explore/) | 关联 `NR-P1_B3B_LC6`、`NR-P3_Big_120m2d` |
| [2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore](2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore/) | 关联 `NR-P1_B3B_X1d`、`ZP-5m10m_Skip510` |
| [2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore](2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore/) | 关联 `P-G10m_Char1v2_R2`、`P-G10m_Char1v1_R2` |
| [2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore](2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore/) | 关联 `P-G10m_Char1v2_R2`、`NR-P1_B3B_X1d`、`ZP-5m10m_Skip510` |
| [2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore](2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore/) | 关联 `P-G10m_Char1v2_R2`、`P-G10m_Char1v1_R2` |
| [2026-11-18_142_样本到几何公式复审与公平富集基线诊断_antigravity](2026-11-18_142_样本到几何公式复审与公平富集基线诊断_antigravity/) | 关联 `P-G10m_Char1v1_R2` |
| [2026-11-18_143_冻结策略15m30m跨期Pre2025准样本外与去LowCost6品种名单检验_antigravity](2026-11-18_143_冻结策略15m30m跨期Pre2025准样本外与去LowCost6品种名单检验_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-18_144_零常数前瞻退窗余量Char1v3十档单调性与补丁准入四条消融_antigravity_explore](2026-11-18_144_零常数前瞻退窗余量Char1v3十档单调性与补丁准入四条消融_antigravity_explore/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-18_145_Run143与144跨期15m30m独立分表对齐及涨跌停ATR极值保底与中位数复核_antigravity](2026-11-18_145_Run143与144跨期15m30m独立分表对齐及涨跌停ATR极值保底与中位数复核_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-18_146_滚动选品种与滚动选周期的选择偏差检验_antigravity](2026-11-18_146_滚动选品种与滚动选周期的选择偏差检验_antigravity/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore](2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore/) | 关联 `WTA-E0_ZC3T_Slope` |
| [2026-11-18_148_NR_P1_Fix1B1Reset分支评估与LC6工种B去F2二次延续失败及超短组合增量回测_antigravity_explore](2026-11-18_148_NR_P1_Fix1B1Reset分支评估与LC6工种B去F2二次延续失败及超短组合增量回测_antigravity_explore/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-18_149_全15品种全8周期统一物理活跃度门槛与长拿短拿分流普适性回测_antigravity_explore](2026-11-18_149_全15品种全8周期统一物理活跃度门槛与长拿短拿分流普适性回测_antigravity_explore/) | 关联 `WTA-E0_ZC3T_Slope` |
| [2026-11-18_150_D68零常数河道稳定扩张三刻画与自适应走廊K线配合消融及魔法数字清查_antigravity_explore](2026-11-18_150_D68零常数河道稳定扩张三刻画与自适应走廊K线配合消融及魔法数字清查_antigravity_explore/) | 关联 `WTA-E0_ZC3T_Slope` |
| [2026-11-18_151_十样本起爆与动能衰减解剖及去魔法数字推保本与多账户独立K1回测_antigravity_explore](2026-11-18_151_十样本起爆与动能衰减解剖及去魔法数字推保本与多账户独立K1回测_antigravity_explore/) | 关联 `WTA-E0_ZC3T_Slope`、`WTA-Onset_ZC3T_Slope` |
| [2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore](2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore/) | 关联 `WTA-E0_ZC3T_Slope`、`WTA-Onset_ZC3T_Slope` |
| [2026-11-19_153_首回10_20走廊型零魔数识别器与第1轮看图认形_antigravity_explore](2026-11-19_153_首回10_20走廊型零魔数识别器与第1轮看图认形_antigravity_explore/) | 研究/对照/诊断，未查到该run对应的新增独立影子ID；见第3、4节及登记表 |
| [2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore](2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore/) | 关联 `ZC510_All_NonCR_Wait3R` |
| [2026-11-19_155_ZC510叠加大河与v4平行轨道跨周期过滤单变量交互消融回测_antigravity_explore](2026-11-19_155_ZC510叠加大河与v4平行轨道跨周期过滤单变量交互消融回测_antigravity_explore/) | 关联 `ZC510_All_NonCR_Wait3R` |
| [2026-11-19_156_ZC510_All_NonCR冻结闭卷Val_Pre2025跨期验证与止损波次时钟对照_antigravity](2026-11-19_156_ZC510_All_NonCR冻结闭卷Val_Pre2025跨期验证与止损波次时钟对照_antigravity/) | 关联 `ZC510_All_NonCR_Wait3R` |
| [2026-11-19_157_explore_ZC510防走老趋势末端三类无根数机制单变量消融回测_antigravity](2026-11-19_157_explore_ZC510防走老趋势末端三类无根数机制单变量消融回测_antigravity/) | 关联 `ZC510_All_NonCR_BigA2_Wait3R` |
| [2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity](2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity/) | 关联 `ZC510_All_NonCR_Wait3R`、`ZC510_All_NonCR_BigA2_Wait3R` |

## 6. MT4外盘子目录

外盘与国内策略的验证结论分别记录。目前26个独立影子ID属于上述国内账本，在这些外盘run中未发现另立的外盘影子ID。

| 外盘目录 | 测了什么 / 结案意义 | 影子 |
| --- | --- | --- |
| [2026-11-18_MT4-001_single_tf_2023_2024_validation_antigravity](mt4_runs/2026-11-18_MT4-001_single_tf_2023_2024_validation_antigravity/) | 冻结单周期家族跨市场验证，局部周期有候选，其他组合有负面结果。 | 未另接外盘席位 |
| [2026-11-18_MT4-002_trend_decomposition_and_multitf_portfolio_antigravity](mt4_runs/2026-11-18_MT4-002_trend_decomposition_and_multitf_portfolio_antigravity/) | 趋势归因及多周期组合复核；看report_v2，v1部分归因已作废。 | 未另接外盘席位 |
| [2026-11-18_MT4-003_wta_seat23_24_validation_and_regime_attribution_antigravity](mt4_runs/2026-11-18_MT4-003_wta_seat23_24_validation_and_regime_attribution_antigravity/) | WTA #23/#24 跨市场验证，结果边界见报告。 | 未另接外盘席位 |
| [2026-11-19_MT4-004_three_tier_matched_ma_validation_and_tier_decomposition_antigravity](mt4_runs/2026-11-19_MT4-004_three_tier_matched_ma_validation_and_tier_decomposition_antigravity/) | 快中慢三套均线真正同构对位，快中档新增单拖累，慢档局部保留。 | 未另接外盘席位 |
| [2026-11-19_MT4-005_zc510_curv_all_noncr_validation_xau_oil_antigravity](mt4_runs/2026-11-19_MT4-005_zc510_curv_all_noncr_validation_xau_oil_antigravity/) | ZC510 NonCR外盘验证失败，当前国内#25/#26不据此向外盘迁移。 | 未另接外盘席位 |

## 7. 来源、维护和核对

- 役别及配方来源为[当前策略名册](../../knowledge/STRATEGY_ROSTER.md)、[主干索引](MAINLINE_INDEX.md)、[积木矩阵](../../knowledge/STRATEGY_LEGO_MATRIX.md)、各run报告及代码。
- 影子核对来源为 [shadow_strategy_ledger.py](../../live_monitor/shadow_strategy_ledger.py) 的STANDALONE_STRATEGIES_ORDER、SHADOW_PLUGIN_SPECS与[当前看板](../../live_monitor/state/影子策略与组合账本看板.md)。离场专账另见[shadow_exit_ledger.py](../../live_monitor/shadow_exit_ledger.py)。
- 当前名册继续作为版本登记依据。新增策略、改变公式或役别、增加或移除影子席位时，同轮更新名册并同步本地图涉及的条目和目录索引。历史审查文档保留原日期。
- 本次只整理文件和关系，未重新验证各run的盈亏、全部阈值或运行中进程。白话说明用于理解，精确执行仍以对应冻结代码与参数为准。
- 图表中的“零常数”等为项目已有名称，实际版本仍包含周期、成本和风控门槛，不能据名称推断无参数。
