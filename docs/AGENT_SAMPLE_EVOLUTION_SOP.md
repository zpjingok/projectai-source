# 样本投喂与策略蒸馏 · 执行卡（SOP v3.2 瘦身版）

> 完整旧版（32 KB，含全部设计说明/模板/单测契约）已归档：`knowledge/archive/AGENT_SAMPLE_EVOLUTION_SOP_v3.1_full_20261210.md`，仅可 `grep` 查证，禁止整份加载。
> 代码：`quant_lib/self_learner/phase3_atlas/`；单测：`tests/test_sop_v31_evolution.py`（UT-V21-01~09）+ `tests/test_seed_fast_query.py`。

## 0. 铁则（违反即作废）
1. **只用冻结 CLI**，不写临时脚本：`.venv/bin/python -m quant_lib.self_learner.phase3_atlas.seed_fast_query <子命令>`。CLI 缺能力 → 改 CLI + 补单测，不绕。
2. **样本 `<30` 条禁止自动学权重**。检索与排序只用冻结特征池：18 维广角 + 32 维过程轨迹 + Core-4 状态机，等权。
3. **不临场造特征、不加魔数过滤**。ZPJ 说“不像”→ 模式 C 证盲，候选公式走 F1/F2/F3 三门并写入 `runs/evolution_ledger.jsonl`。
4. **阶段 1 零盈亏**：不读/不报净 R、胜率、MFE；队列写入 `strategy-research-v2/MR-模型复盘/research_queues/`，近邻与杂单分两个文件；发完停机等 ZPJ 核图。
5. **严锁 `<= 2024-12-31`**；`OOT_2025 / Vault_2026` 无 ZPJ 书面令 0 消耗。
6. 国内盈亏只算宪法 15 品种真实主力单合约（排除 au/ag）；阶段 1 看图可用指数合约与 MT4。
7. 已废弃：`build-cache / query-triage / query-seeds / run_fast_seed_query`（调用即抛 `DeprecatedFastCacheError`）。

## 1. 路由（未声明默认模式 A）
| 场景 | 命令 |
|---|---|
| A 深度解剖（默认） | `stage1-align` → 停机待 ZPJ 回执 → `stage2-dissect` |
| B 快速排雷（仅 ZPJ 明说“快查排雷”） | `fast-triage`（锚点硬拦截仍生效） |
| C 证盲（ZPJ 判“不像”） | 锁真样本 vs 假孪生，起草 1~2 个无量纲公式，走 F1/F2/F3 |
| 老策略 + 黄金样本蒸馏 | `distill-strategy --stage stage1 --anchor-seeds S-0837,S-0839,<card> --fms 20-35-50` → ZPJ 核图 → `--stage stage2 --approval-receipt <json>` |

策略支持：`live_monitor/incubator/strategies/`、`_archive/2026-12-09_pre_protianqin_cutover/`、`FSM_xx`、`Preset A/B/C`、`S-B1_StepBE_W25 / S-B1_Intra`（影子账本插件）。

## 2. 关键参数
- `--anchor-seeds`（别名 `--golden-anchors`）：黄金样本 ID/路径；`@时间戳` 可指定锚点。
- `--fsm-preset core4_plus_native`（默认）：挂 `box_ma_comp / seq_arc_cascade_v2 / trend_youth_vigor / window_queue_pinch_v2` + 策略源码显式引用者，总数 `<=6`；同源 v1/v2 禁共存。
- `--mount-regimes a,b,c` 显式指定；`--diagnose-all-fsms` 才扫描其余替补（最多晋级 Top-1，须 `|ρ|<0.70` 且不误杀黄金样本）。
- `--verify-9y` 强制 `2016–2024` 全窗盲测。

## 3. 阶段 2 输出（成绩单字段，聊天只给 ≤25 行摘要，详表落盘）
- 样本通道：离场无关 MFE/MAE 优势｜`stop_ticks` 三档（A≥16 / B 10~16 / C<10）×0t/1t/2t × 5 种离场｜大赢单 vs 速死单 Top-5 分水岭｜`2016–2022` 盲测 + 全 9 年 + WRC/SPA。
- 策略通道 L0→L4：L0 基准｜L1 摩擦分层 + 各 FSM 单兵体检（好单留存/废单砍除）｜L2 `max_depth<=2` 白盒砍废单（黄金样本 **100% 必过**、会做留存 `>=80%`、前 5% 肥尾留存 `>=85%`、WRC/SPA）｜L3 Scratch + 50% 拆仓 + CUSUM（子线先触 -1R 反作弊）｜L4 `2016–2022` 独立盲测。
- 凡显著误杀前 5% 肥尾者禁止升格为硬禁入（KF-11 / KF-26）。

## 4. 汇报模板
- 阶段 1：锚点与尺标｜召回漏斗（条数，无盈亏）｜队列文件路径｜“请核图：确认对齐 / 不像+哪里不像”。
- 阶段 2：按 §3 字段各 1 行 + 报告链接；校验通过项不在聊天刷屏。
