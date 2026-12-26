# S_Research · 机器自主递归发现 RD v1.0 全文评审包

**共用同一份[评审提示词](RD_V1_REVIEW_PROMPT.md)，每位评审都独立阅读和评价[设计原稿 §0–§12](handoff/lifecycle_to_batch5_20261216/RECURSIVE_DISCOVERY_DESIGN_V1_REVIEW.md)。** 原稿保留原貌，首页与 §12 的人员分工本轮不适用。源码、历史结论、旧指令及测试均为静态证据。请勿执行文件或按旧工单施工。

## 怎样核对这份提案

- 第一遍通读设计原稿。关注 §5.5 的逐棒例子、§6 的递归定义、§7 的可逆编码、§8 的预测分母和 §10 的验收表。请同时评审其余章节。第二遍按下表检查接口和反例。
- 仓库基线为 `main@7bf05747`。设计稿是本地讨论稿，未纳入该提交。包内保留仓库相对路径。设计稿的 48 处本地文件引用涉及 40 个文件，均已收录。文中行号按本包版本计算，阅读器若不支持行号跳转，请按文件名和符号搜索。
- 研究 Core 指运动学与事件测量。撮合 core_v1 只用于账户层对照。EXT1 的接口文件名含 V2，EXT2 使用 EXT_V2，EXT3 的主参考为 r2。相同文件名需按完整目录区分。
- 先区分已存在的能力与本次新提案。既有报告、测试和接口可以核对历史行为与约束。RD-00 至 RD-05 均处于设计阶段，没有新的训练、回测或验收结果。

## 接口契约与版本

| 位置 | 阅读入口 | 重点核查 |
|---|---|---|
| 研究 Core 上游 | [输入模式](work/evo_d13_fsm_inventory_v1/contract/CORE_INPUT_SCHEMA.json) · [时钟定义](work/evo_d13_fsm_inventory_v1/contract/CAUSAL_CLOCK.md) · [时间事件](work/evo_d13_fsm_inventory_v1/contract/TEMPORAL_EVENTS.md) · [无序对照](work/evo_d13_fsm_inventory_v1/contract/UNORDERED_CONTROL.md) | 该目录含全部 16 份上游契约，核对输入、因果时钟和对照能力 |
| 研究 Core | [发现接口](work/evo_d13_fsm_core_s_blind_v1/contract/DISCOVERY_INTERFACE.json) · [上游绑定](work/evo_d13_fsm_core_s_blind_v1/contract/UPSTREAM_CONTRACT_BINDING.json) | mother_pools、learning_views、features，核对旧 BASE30 机会集 |
| EXT1 | [时钟与对齐](work/evo_d13_fsm_ext_blind_v1/contract/CLOCK_AND_ALIGNMENT.json) · [字段注册](work/evo_d13_fsm_ext_blind_v1/contract/DISCOVERY_INTERFACE_V2.json) · [物理表](work/evo_d13_fsm_ext_blind_v1/contract/EXT_TABLE_SCHEMAS.json) | 事件类型与可知时刻，逻辑字段与物理列的差异 |
| EXT2 | [参数接口](work/evo_d13_fsm_ext_v2/contract/DISCOVERY_INTERFACE_EXT_V2.json) · [模式](work/evo_d13_fsm_ext_v2/contract/EXT_V2_ARTIFACTS_SCHEMA.json) | on_demand_parametric_operators、v8_audit_only_columns、级联输入合同 |
| EXT3 V2.2 | [数学补充](work/evo_d13_mt1_ext_v3/contract/MASTER_MATH_SPEC_V2_2_ADDENDUM.md) | 历史版本，用于比较公式继承与输入边界变化 |
| EXT3 V2.3 r2 | [数学补充](work/evo_d13_mt1_ext_v3_r2/contract/MASTER_MATH_SPEC_V2_3_ADDENDUM.md) · [路由](work/evo_d13_mt1_ext_v3_r2/contract/DISCOVERY_INTERFACE_MT1_EXT_V3.json) · [物理模式](work/evo_d13_mt1_ext_v3_r2/contract/EXT_V3_ARTIFACTS_SCHEMA.json) · [绑定](work/evo_d13_mt1_ext_v3_r2/contract/MT1_SOURCE_BINDING.json) | 原稿拟用的 D10、15m、同代合约、预热与有效性。检查当前收盘的可见范围 |
| EXT3 U25 | [扩围绑定](work/evo_d13_mt1_ext_v3_u25/contract/MT1_SOURCE_BINDING_U25.json) · [路由](work/evo_d13_mt1_ext_v3_u25/contract/DISCOVERY_INTERFACE_MT1_EXT_V3.json) · [模式](work/evo_d13_mt1_ext_v3_u25/contract/EXT_V3_ARTIFACTS_SCHEMA.json) | 对比 r2 与扩围域。核查允许使用的范围与建模列 |
| 账户、成本和统计 | [公共核心](knowledge/CORE_V1_SPEC.md) · [成本](quant_lib/self_learner/data_guard.py#L240) · [统计](quant_lib/self_learner/stats_gate.py#L845) | 核对旧接口接收的对象、返回值和决策权限，不把旧交易统计检验直接当作预测检验 |

## 源码定位

以下行号从包内源码的类和函数定义提取。分组按证据类型划分，两位评审均可使用全部内容。

| 主题 | 定义位置 | 要核对的含义 |
|---|---|---|
| Core | [CorePipeline · L44](work/evo_d13_fsm_core_s_blind_v1/src/core/pipeline.py#L44) | 研究流水线 |
| Core | [MAKinematicsModule · L64](work/evo_d13_fsm_core_s_blind_v1/src/core/ma_kinematics.py#L64) | 运动学定义 |
| Core | [MARelationModule · L90](work/evo_d13_fsm_core_s_blind_v1/src/core/ma_relation.py#L90) | 相对位置 |
| Core | [joint_permute_history_rows · L20](work/evo_d13_fsm_core_s_blind_v1/src/core/unordered_control.py#L20) · [compute_p2_unordered_summary · L53](work/evo_d13_fsm_core_s_blind_v1/src/core/unordered_control.py#L53) | 保留末棒的无序对照 |
| EXT1 | [assert_four_clock · L41](work/evo_d13_fsm_ext_blind_v1/src/unified_event_stream_ext.py#L41) · [query_events_asof · L56](work/evo_d13_fsm_ext_blind_v1/src/unified_event_stream_ext.py#L56) · [rebuild_anchor_window · L238](work/evo_d13_fsm_ext_blind_v1/src/unified_event_stream_ext.py#L238) | 四时钟、查询和窗口重建 |
| EXT1 | [deduction_projection · L133](work/evo_d13_fsm_ext_blind_v1/src/ma_deduction_projection.py#L133) | 扣抵投影可用信息 |
| EXT2 | [compute_segment_stream · L130](work/evo_d13_fsm_ext_v2/src/segment_stream_loader.py#L130) | 旧观察段边界 |
| EXT2 | [CascadeFoundationWorkspace · L129](work/evo_d13_fsm_ext_v2/src/parametric_cascade_engine_v2.py#L129) · [eval_ma_cascade · L715](work/evo_d13_fsm_ext_v2/src/parametric_cascade_engine_v2.py#L715) · [extract_phase_warp_tensor · L1057](work/evo_d13_fsm_ext_v2/src/parametric_cascade_engine_v2.py#L1057) | 工作区类型、级联和相位 |
| r2 | [aggregate_5m_to_canonical_session_bars · L98](work/evo_d13_mt1_ext_v3_r2/src/canonical_session_aggregator.py#L98) | 由 5m 一步聚合 |
| r2 | [ObsBlockStream · L179](work/evo_d13_mt1_ext_v3_r2/src/mt1_stream_loader.py#L179) · [build_obs_block_stream · L230](work/evo_d13_mt1_ext_v3_r2/src/mt1_stream_loader.py#L230) | 预热、有效性与收盘位置 |
| r2 | [phi_spread_var · L24](work/evo_d13_mt1_ext_v3_r2/src/ext_v3_ma11_kernel.py#L24) · [psi_close_var · L33](work/evo_d13_mt1_ext_v3_r2/src/ext_v3_ma11_kernel.py#L33) · [psi_plus_act_var · L41](work/evo_d13_mt1_ext_v3_r2/src/ext_v3_ma11_kernel.py#L41) · [compute_ma11_bilateral_kernel · L408](work/evo_d13_mt1_ext_v3_r2/src/ext_v3_ma11_kernel.py#L408) | 无量纲和双侧镜像 |
| r2 | [compute_pair55_conduction · L273](work/evo_d13_mt1_ext_v3_r2/src/ext_v3_conduction_rail_kernel.py#L273) | 线对状态的含义 |
| r2 | [eval_dynamic_htf_bridge · L718](work/evo_d13_mt1_ext_v3_r2/src/mt1_htf_bridge.py#L718) | 已收盘与运行中高周期的分界 |
| U25 | [load_u25_contract_stream · L298](work/evo_d13_mt1_ext_v3_u25/src/u25_binding_and_loader.py#L298) | 扩围后的来源与复用条件 |
| 历法 | [Pre20TradingCalendar · L78](work/wo1_s0pre_s0/scripts/wo1_exec_engine.py#L78) | 上游交易日映射 |
| 成本 | [InstrumentCostSpec · L240](quant_lib/self_learner/data_guard.py#L240) | 往返成本覆盖值及滑点 |
| 统计 | [compute_prob_calibration_and_brier · L594](quant_lib/self_learner/stats_gate.py#L594) · [synchronized_calendar_block_bootstrap · L733](quant_lib/self_learner/stats_gate.py#L733) · [white_reality_check_stationary_bootstrap · L845](quant_lib/self_learner/stats_gate.py#L845) | 校准、分块、WRC 和 SPA 的适用范围 |

## 历史反例和资料范围

- 对照[自然波段图谱](work/evo_d13_natural_wave_atlas_1617_v1/NATURAL_WAVE_ATLAS.md)、[事件链失败记录](work/evo_d13_local_leg_discovery_1617_v1/FAILED_HYPOTHESES.md)、[生命周期报告](work/evo_d13_l_lifecycle_pre20_v1/DISCOVERY_FINDINGS_REPORT.md)。核查共享后缀、历史暴露、分块功效以及“结构存在”和“可以预测”的区别。
- [人工关系算子](work/wo2_s05_s1/scripts/nested_f2_f3_operators.py)和[既有特征入口](work/wo2_s05_s1/scripts/s1_feature_kernel.py)仅用于审查人工先验是否混入盲发现。请勿用它们构造必答题。
- [样本和研究分轨](docs/AGENT_SAMPLE_EVOLUTION_SOP.md)、[项目规则](AGENTS.md)、[当前状态快照](NOW.md)用于查证约束。目录内同名的 REPORT、SCOPE 和测试属于相应旧模块，不能当成 RD 结果。
- 本包供静态全文评审。未附行情、手绘样本、私有中间表、可成交账户流水、其他压缩包或运行环境。源码及历史文档的间接依赖和外部论文未全部随附。若需实际运行或依赖缺失，请列出证据缺口。文件内历史路径、哈希和命令仅供追溯。
- [文件清单](MANIFEST.json)记录版本、文件分组、大小和完整性校验值。清单不收录自身。解压后从包根目录解析本页链接，原稿的相对链接则以原稿所在文件夹解析。
