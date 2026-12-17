# KNOWN_FACTS — 确定知道的事（上限 50 条 / 8 KB）

> **状态：生效（2026-12-03 ZPJ 确认）**。仅收复验/闭卷/多轮一致/实测归档事实，禁单次探索。`F/D` 见 `knowledge/archive/`，`Run` 见 `RUN_REGISTRY.md`。各条 `|` 后反引号为证据路径。

## 一、数据、成本与执行硬底线
- **KF-01**：天勤15品种去金银，主线仍正(Evo2 +361.3R,13/15,D-81)|`quant_lib/backtests/2026-11-30_256_auto_xray_abcd_m_baseline_ag_explore/report.md`|2026-11-30|多轮一致
- **KF-02**：实盘加收+0.05元/边，主评D-57(实费+1t,IM 8.38t)；看成本÷ATR，损<8t必亏(D-82/F-23)|`e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.md`|2026-11-18|实测归档
- **KF-03**：core_v1三轮冻结防前视(17测过,4577笔及实盘75笔0差)；lc tick仍50偏保守(D-53)|`e08_backtest/core_v1/FROZEN.md`|2026-11-11|已复验
- **KF-04**：均线/ATR与入场守纯OHLC棒序(旧max_gap误切92处，去后MT4零差)；风控/离场/仓位层许通用休市断点(D-75)|`e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/report.md`|2026-12-03|已复验
- **KF-05**：跳空穿损重(瞬死-1.136R)；15m换节负(-31R)；闭卷仅覆30m~2d(Run126/276)|`e08_backtest/runs/RUN_REGISTRY.md`|2026-12-02|多轮一致

## 二、入场与形态实证
- **KF-06**：顺势+宽追踪占底盘(随机+X-CH3 +0.187R,z=5.14)；S-Trend未胜随机(Run122/F-01)|`e08_backtest/runs/RUN_REGISTRY.md`|2026-11-17|已复验
- **KF-07**：全史复验过线P-G120(+417.5R,z=3.59)与P-H05(+61.4R,z=2.33)；无均线强K亏(Run64/F-15)|`e08_backtest/runs/RUN_REGISTRY.md`|2026-11-10|已复验
- **KF-08**：闭卷唯一过关滤网V1反向TB2_MA假破：拦48笔(-15.5R)，Cap8升+118.2R(F-182)|`quant_lib/backtests/2026-11-26_237_evo2_v1_h3_h4_val_pre2025_ag/report.md`|2026-11-26|已复验
- **KF-09**：外盘普适弱：ZC510(-168.3R)/老鸭头/V2.1(跌13.7R)败；唯V2 T1金油双正(+36.8R)|`e08_backtest/runs/mt4_runs/2026-11-24_MT4-007_scurve_dual_track_h3_c1_ag/report.md`|2026-11-24|已复验
- **KF-10**：逆势均值回归(PDK全负,-183~-4497R)与海龟汤裸反转证伪，禁拦顺势(F-150)|`quant_lib/backtests/2026-11-25_208_elastic_snapback_meanrev_ag_explore/report.md`|2026-11-25|多轮一致
- **KF-11**：静态禁入滤网屡杀肥尾：F3慢弧、S2守卫(闭卷误拦+9.47R)、老龄与过热证伪|`quant_lib/backtests/2026-11-25_214_s2_guard_val_pre2025_ag/report.md`|2026-12-02|已复验
- **KF-12**：大河/箱体工种反向：硬卡顺河伤起爆(+94~+311R)，成轨中继禁拧绳箱(-32.5R,Run155/256)|`e08_backtest/runs/RUN_REGISTRY.md`|2026-12-02|多轮一致
- **KF-13**：形态尺度极化，超额集中大趋势段(段外输随机)；慢轨/二收仅60m~1d有效(MT4-002/F-84)|`e08_backtest/runs/mt4_runs/MT4_RUN_REGISTRY.md`|2026-12-02|多轮一致

## 三、离场与仓位风控实证
- **KF-14**：宽追踪杠杆最大：X-CH3胜X-0 +298.1R(z=3.31)；封顶G4胜G2 +374.3R,X-M20败(Run60/66)|`e08_backtest/runs/RUN_REGISTRY.md`|2026-11-10|已复验
- **KF-15**：固定止盈/早平半仓/危险K/下钻离场砍肥尾证伪(降1级-117~-219R,TP -54~-379R,Run68)|`e08_backtest/runs/RUN_REGISTRY.md`|2026-12-02|已复验
- **KF-16**：肥尾轨X0早段(<2R)保本/MA5减损证伪：2R棘轮-97~-133R，破MA5 6/6败(-135.3R)|`quant_lib/backtests/2026-12-02_278_x0_m1r_ma5_stall_exit_ablation_ag_explore/report.md`|2026-12-02|多轮一致
- **KF-17**：48根超时非利润源(z<0.5)；去时钟增+0.012~+0.02R/笔但持仓长37~67%(Run118/F-53)|`e08_backtest/runs/RUN_REGISTRY.md`|2026-11-19|已复验
- **KF-18**：早锁挑工种：X0真损55%，ROUTED禁，EVO3×DS4真损32.4%(WR54.8%)但2t仅7/15正(D-82)|`quant_lib/backtests/2026-12-02_270_highwr_frontier_evo3_cap8_exit_ag_explore/report.md`|2026-12-02|多轮一致
- **KF-19**：失速用零市价棘轮非全平；国内3m C8暴冲MA3外盘3m闭卷败(-7.81R)|`e08_backtest/runs/mt4_runs/2026-11-25_MT4-011_c8_3m_early_climax_h3_c1_ag/report.md`|2026-11-25|已复验
- **KF-20**：组合须独立分仓+未保本封顶，禁单槽硬并或跨速抢槽(跌-275~-303R,F-20)|`quant_lib/backtests/2026-12-01_265_highwr_split_exit_and_rtg4th_ag_explore/report.md`|2026-12-01|已复验

## 四、现役影子与预备役实况
- **KF-21**：影子26席前向2841笔+355.8R，去重1442笔仅+85R(+0.059R,t<=1.25)未显优势|`quant_lib/backtests/2026-12-02_276_shadow_forward_abcd_regime_distill_ag_explore/report.md`|2026-12-02|实测归档
- **KF-22**：影子利润全靠5.9%肥尾(85笔+574.6R)，余94.1%亏-489.6R(瞬死-572.6R)|`shotcut/conversations/2026-12-03_first_principles_review_and_route.md`|2026-12-03|实测归档
- **KF-23**：前向分化：短周期领跑(NR-P1 +100.8R,P-G10m +42.5~45.9R)，中大周期及主组合负(-32.5R)|`live_monitor/state/影子策略与组合账本看板.md`|2026-12-03|实测归档
- **KF-24**：Run48离场未满100笔(X-0 -3.86R,X-CH3 -11.04R)实盘不变；K=1已对齐(F-47)|`live_monitor/state/影子离场账本看板.md`|2026-12-03|实测归档
- **KF-25**：复杂预备役前向普弱：Evo2 -0.9~-16.7R、Cascade -4.5~-7.9R；ma_spoon -329.4R下线|`live_monitor/state/incubator/cand_ma_spoon_v1_1.json`|2026-12-03|实测归档

## 五、方法论与常见陷阱
- **KF-26**：短窗亏单倒推滤网失效：坏单理由0/7，前向3强滤网2年反赚+121~+338.8R(Run82/276)|`e08_backtest/runs/RUN_REGISTRY.md`|2026-12-02|多轮一致
- **KF-27**：正例归纳有盲区：旧盲判(N=39)符合10笔+0.216R低于不符29笔+0.390R，但N小不据此全盘否定盘感(F-29)|`knowledge/s_trend_eye_labels.jsonl`|2026-12-03|实测归档
- **KF-28**：宽追踪按总R寻优生彩票效应，设计段百轮调参仍过拟合(F3/S2/V2.1闭卷败)|`quant_lib/backtests/2026-11-25_210_fresh_slow_arc_val_pre2025_ag/report.md`|2026-12-02|已复验
- **KF-29**：滚动选品种按盈亏挑败(-7.1/-72.6R)，按成本÷ATR最低复现(+394.5/+156.3R,Run146)|`e08_backtest/runs/RUN_REGISTRY.md`|2026-11-18|多轮一致
- **KF-30**：禁跨分母/结局归类(修后亏单59.7%)/裸价代离场；144模块盲拼生5漏孔(D-81)|`shotcut/conversations/2026-12-02_research_methodology_reset_and_backlog.md`|2026-12-02|实测归档
- **KF-31**：Batch1冻结M3相对规则基线T无增量(WO-INC-01 0/9过,D1+0.0032/A2-0.0008/B2-0.0102,|ρ|<0.05)且A''32棒余弦缺相位不变(V5=58.38%<65%)，均退役|`shotcut/conversations/2026-12-15_stop_inc01_final_adjudication_archive.md`|2026-12-15|独立复验PASS
- **KF-32**：W2-B v2跨2024净化122252/122252零差零漏，但A2高维S/W/T稀释极简R(AUC 0.5395->0.5180)，路线2须守简约性|`handoff/wo_inc01_20261215/WO_INC01_CLOSE_REPORT.md`|2026-12-15|独立复验PASS
- **KF-33**：ATR14分母净推进存快波动均值回归陷阱：A2 Top5(0.5719)与R_vol(0.5845)靠低ATR14/ATR60获利，切ATR60即塌(Top5 0.5284/-0.025,NoStall 0.5139<0.5301)；不等长块丝带重切致95.87%跨月正偏|`shotcut/conversations/2026-12-16_stop_r2p1_final_adjudication_archive.md`|2026-12-16|独立复验PASS
- **KF-34**：E02路径1A(N=2000校准PASS,零插值去同源191形态列)：A2 30m(9750外折/1176波)切严格ATR60(Y60)后8旧分全塌-0.0083~-0.0441(Top5 0.5748->0.5306<纯波动0.5330)，重训V1+Sparse_Top5 ΔAUC=-0.00472(p=0.6866,[-0.0284,+0.0178],294波/年1δ记HOLD)，0/10块过Holm，A1+0.00571(p=0.101)，前10%大波右尾损-9.76/-12.72pp，禁送X20|`shotcut/conversations/2026-12-16_e02_atr60_denom_closure_archive.md`|2026-12-16|独立复验PASS
- **KF-35**：E03路径1A(N=2000校准PASS,191纯形态)：A2 30m(9750外折/1168波)WORLD_CLOSE首达(+1.5/-1.0 ATR60)判STOP_CONFIG(ΔAUC=-0.01423,1s UB +0.00988<+0.010,p=0.8698；q70早破+6.04pp/r_clip -0.2208A双恶化,禁送X20)；5阶桥证单边Y60(58.97%)->首达(30.94%)跌-28.03pp系先失守非摩擦(~1.1pp)；波首信号(42.38%/+0.01207)优末信号(15.50%/-0.02575)；0/10块过Holm；A1+0.01498(LB-0.00153)不挽救|`shotcut/conversations/2026-12-17_e03_world_first_passage_closure_archive.md`|2026-12-17|独立复验PASS
