# 样本投喂与策略蒸馏 · 执行卡（SOP v3.3 广角硬锁封口版）

> 完整旧版（32 KB，含全部设计说明/模板/单测契约）已归档：`knowledge/archive/AGENT_SAMPLE_EVOLUTION_SOP_v3.1_full_20261210.md`，仅可 `grep` 查证，禁止整份加载。
> 代码：`quant_lib/self_learner/phase3_atlas/`；单测：`tests/test_sop_v31_evolution.py`（UT-V21-01~16 + 5 项广角/硬锁单测）+ `tests/test_seed_fast_query.py`。

## 0. 铁则（违反即作废）
1. **只用冻结 CLI，零权限私改源码**：只许调用 `.venv/bin/python -m quant_lib.self_learner.phase3_atlas.seed_fast_query <子命令>`。**新会话投喂样本时，Agent 零权限修改 `quant_lib/` 下任何 `.py` 源码、零权限新建临时脚本。任何底座代码改动必须先向 ZPJ 列出拟增自由度并获书面指令后方可实施。**
2. **样本 `<30` 条禁止自动学权重**。检索与排序只用冻结等权特征池：18 维因果分位数广角 + 84 维 K-MA 双尺度轨迹（7 个等权通道 × 12 个相位点，`W = clamp(round(2.4*s), 48, 144)`）+ 挂载冻结状态机（`FSM_01~FSM_12`，含通用慢线脊梁 `slow_ma_spine`）；多锚点在通过门禁的配对中取最近单锚点距离 `min_k D(x, a_k)`，无均值硬门与 `H-Sign1/2` 异号硬杀门，出队执行每锚点保底配额轮询（`min_quota = max(1, sample_size // (2 * len(anchors)))`）。
3. **不临场造特征、不加魔数过滤**。ZPJ 说“不像”→ 模式 C 证盲；候选公式须过 **F1/F2/F3 三门**（**F1** 纯 OHLC+因果+镜像/尺度误差 `<1e-10`；**F2** 与 18 维核 `max|Spearman ρ|<0.70` 且 `VIF<4.0`；**F3** 清洗 5 折 OOF `ΔAUC>=+0.02` 或 2t 提效 `p<0.05` 且国内主力与 MT4 同向），成败均写入 `runs/evolution_ledger.jsonl`。
4. **阶段 1 零盈亏 + 四把启动硬锁（`exit_code=2`）**：全 JSON 键值、字符串与正文严禁盈亏词及 `+x.xxR / -xR`；队列写入 `strategy-research-v2/MR-模型复盘/research_queues/`，近邻与杂单分两个文件；自动落盘并打印《种子广角三层与状态机体检卡》（`seed_preflight_diagnosis.json`）。默认仅扫种子所属周期及相邻 `±1` 档周期（日线独立，仅 `--all-timeframes` 跨全周期）。四锁：**G1** 手绘标注尺标对齐（漏配 `--fms` 或漏掉 `>=50%` 样本最快关注线即阻断，`--force-fms` 豁免）；**G2** 种子 100% 自召回硬断言（`d_final < 1e-9`）；**G3** 挂载状态机非零激活率 `<25%` 熔断并输出 `>=50%` 推荐清单（`--allow-zero-fsm` 豁免）；**G4** 老策略在黄金样本 `±3` 棒命中率 `<50%` 阻断（`--allow-low-seed-coverage` 豁免）。
5. **数据分离与个案研究例外**：自学习机开发池、正式阶段 2 与闭卷验收遵守 `<= 2024-12-31` 数据边界（国内外按实测 MT4 时区对齐北京时间），`OOT_2025 / Vault_2026` 正式评价须获 ZPJ 书面授权。**样本或信号单研究允许读取相关的 2025 年及以后行情**，用于原图核对、形态分析、信号时序、自召回复验及个案复盘，无需逐次申请。记录已查看时段、用途及由此产生的调整，后续独立性评价如实披露。现有 `stage2`（含 L2 必过锁）与 `fast-triage` 的 post-2024 拦截仍适用；个案研究可使用原图行情读取和诊断入口。
6. 国内盈亏只算宪法 15 品种真实主力单合约（排除 au/ag）；阶段 1 看图可用指数合约与 MT4（保留 `source_contract_id` 供阶段 2 桥接）。
7. 已废弃：`build-cache / query-triage / query-seeds / run_fast_seed_query`（调用即抛 `DeprecatedFastCacheError`）。

## 1. 四路独立入口（Route 与旧模式 A/B/C 不同）
四路共同底线：零前视、纯 OHLC、<=2024-12-31、真实主力合约 1t/2t 成本、`runs/evolution_ledger.jsonl` 全试次记账。本工单不适用 2025+ 个案例外。

| 路由 | 流程与独立门禁 |
|---|---|
| Route-A 手绘样本形态对齐 | 阶段 1 `stage1-align`，G1~G3 与核图 >=70% → 阶段 2 四维解剖；涉及旧策略样本匹配才用 G4 |
| Route-B 老影子/预备役原版复现与积木提炼 | 直接 `Legacy == Replica` 逐笔等价复现 → 模块消融；免前置手绘裸扫 >=70% 与黄金样本 ±3 棒覆盖率 >=50% 阻断，不强迫输入手绘锚点 |
| Route-C GPU 全量无约束发现 | 允许发现未知结构；免前置人工形态审核与既有状态机激活率 >=25% 阻断 |
| Route-D 统一真实账户终审 | 所有候选最终经过真实主力单合约、5m 子线、1t/2t 成本、峰值保证金约束与 `stats_gate.py` WRC/SPA |

G1~G4 是 Route-A 手绘对齐门禁，不能交叉阻断 Route-B/C；上文与后文中旧 Step 1A/1B、核图回执要求限手绘对齐流程。Route-B/C 不得借此豁免 Route-D 或数据锁。现有 CLI 的模式 A/B/C 是操作模式，不能当作新 Route 标识；没有对应执行入口时须明确说明，不伪称已经实现等价复现或 GPU 发现。

距离版本变更必须重算同子槽分位数分布并记录 metric_version，禁止跨版本照搬 0.38。正式阈值下召回 <10 张时，同时导出 Top-15 最近邻队列（不足 15 如实记录），标 `queue_tier=DIAGNOSTIC_UNQUALIFIED_NO_STAGE2`。诊断队列仅用于核图找分歧，即使有批准回执也禁止解锁 Stage 2。不得把诊断排名计入正式过线率。

反馈：形态 MATCH/PARTIAL/MISMATCH/UNSURE 与入场 TAKE/SKIP/UNSURE 分开；记录 timing_label、diff_tags、future_visible。旧 entry_rating 仅兼容映射，未评为 UNLABELED。独立已标注自然波段 <30 或正负任一类 <8 时，禁止自动写全局距离权重。AES labels.jsonl 为 `legacy_aesthetic_v1_archived`，默认排除当前偏好训练。

策略支持：`live_monitor/incubator/strategies/`、`_archive/2026-12-09_pre_protianqin_cutover/`、`FSM_xx`、`Preset A/B/C`、`S-B1_StepBE_W25 / S-B1_Intra`（影子账本插件）。

- **阶段 1 代表棒（B）**：同市场、品种、周期、方向共用去重后的收盘时钟。通过刚性轨迹、相位包络、因果分位和综合距离上限的棒可以开波、竞选代表。若仅综合距离超限且超出量不超过 0.03，允许缓冲一棒。下一棒恢复严格合格则续波，否则确认。硬掉出当棒确认。持续合格满 `max(36, 3 × 快线周期)` 棒时封顶；可见历史末尾尚未确认的波段继续等待。
- **卡片时间**：`wave_first_eligible_ts` 是首次合格收盘，`anchor_t_star_close` 是段内综合距离最小的代表收盘（同距按轨迹距离、收盘、合约和评估序号排序），`representative_confirmed_at` 是该代表可知的确认收盘。`wave_span_bars` 从首个至最后一个严格合格棒计数，包含中间缓冲。样本通道阶段 2 仍从确认后模拟成交。原生策略按自己的信号建账。裸扫可用 `--wave-mode fixed_window --non-overlap-bars 12` 复现固定窗口，用 `--non-overlap-bars 1` 做单棒诊断。
- **阶段 2 复用核图结果**：原生策略须匹配已核图的策略 ID、均线尺标、有序黄金锚点的 ID 与实际坐标（品种、合约、周期、方向、起止时间），以及核图时挂载的 FSM 列表。回执绑定的 2025 年及以后视觉锚点数须为零；旧原生队列缺少绑定字段时须重新生成并核图。样本通道的指数代表跨主力换月时，以段末确认收盘匹配主力生效区间内的真实合约，要求该合约有精确确认棒和下一根可成交棒。
- **阶段 2 核图绑定**：两个 CLI 入口均传 `--queue-json <本轮主队列> --approval-receipt <本轮回执>`。Python 入口传 `review_queue`。先检查队列版本，再从任务、通道、锚点和核图信号重算哈希。旧 s3 需要另开任务重扫和重新核图。
- **离群样本豁免**：多样本同投时，个别样本与主体规律明显不符，标“离群”剔出拟合与好图率分母（须在报告列出样本号与理由），不强求公式覆盖全部样本。

## 2. 关键参数
- `--sample-json` / `--anchor-seeds`（别名 `--golden-anchors`）：支持逗号分隔或多次传入多黄金样本 ID/路径；`@时间戳` 可指定锚点。
- `--fms f-m-s`：涉及手绘标注样本时 G1 强制显式传入（如 `10-20-35`、`20-35-50`）；`--force-fms` 显式豁免跨尺标。
- `--fsm-preset core4_plus_native`（默认）：挂 `box_ma_comp / seq_arc_cascade_v2 / trend_youth_vigor / window_queue_pinch_v2` + AST 显式导入者，总数 `<=6`；同源 v1/v2 禁共存；`slow_ma_spine`（`FSM_12`）与 `single_ma_s`（`FSM_07`，仅 `S3/S4` 输出 `+1.0`，`S5` 输出 `0.0`）可通过 `--mount-regimes` 显式挂载。
- `--all-timeframes` 跨全周期混扫（默认隔离在种子 `±1` 档周期）；`--allow-zero-fsm` / `--allow-low-seed-coverage` 分别豁免 G3/G4 硬锁。
- `--diagnose-all-fsms` 仅在 `2023–2024` 开发集扫描替补（最多晋级 Top-1，须 `|ρ|<0.70` 且不误杀黄金样本）；`--verify-9y` 强制 `2016–2024` 全窗盲测（`2016–2022` 严格零泄露盲测；开发集 `<8` 笔强退 `noop`）。

## 3. 阶段 2 输出（成绩单字段，聊天只给 ≤25 行摘要，详表落盘）
- 样本通道：同品种同周期随机时间锚超额 MFE/MAE｜无量纲摩擦三档（`cost_1t_r`：`A <=8%R / B 8%~15%R / C >15%R`）×0t/1t/2t × 5 种离场｜大赢单 vs 速死单 Top-5 分水岭｜`2016–2022` 盲测 + 全 9 年 + WRC/SPA。
- 策略通道 L0→L4：L0 原生离场+持仓期去重+宪法必报 7 项+自由参数账本｜L1 无量纲摩擦分层 + 开发集 FSM 单兵体检（触 `-1R` 止损即截断 MFE）｜L2 `max_depth<=1` 单调白盒（折内选特征 + 持仓结束时间清洗 + 黄金锚点 **100% 必过** + 会做留存 `>=80%` 且失配报错 + 开发集前 5% 肥尾 `>=85%` + WRC/SPA 未过强退 `noop`）｜L3 `k*` 实算入组合离场（Scratch + 50% 拆仓 + CUSUM）｜L4 `2016–2022` 独立盲测。
- 凡显著误杀前 5% 肥尾者禁止升格为硬禁入（KF-11 / KF-26）。

## 4. 汇报模板
- 阶段 1（Step 1A / Step 1B）：《种子广角三层与状态机体检卡》摘要（`--fms`、广角 `W`、三层轨迹、全 12 状态机激活值）｜召回漏斗与 `nearest_anchor_id` 配额分布（无盈亏）｜队列文件路径｜“请核图：确认对齐（好图率 `>=70%`） / 不像+哪里不像”。
- 阶段 2：按 §3 字段各 1 行 + 报告链接；校验通过项不在聊天刷屏。
