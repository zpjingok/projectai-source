# NOW — 项目作战面板（2026-12-03 宪法 v2 版 · 上限 60 行 / 6 KB）

> 开工必读三件套：`AGENTS.md` + `NOW.md` + `knowledge/KNOWN_FACTS.md`（合计 `<= 15 KB`）。旧流水账归档于 `shotcut/archive/NOW_archive_20261202.md`。

## 1. 当前阶段与下一步（Phase 0 · 全程严守 `Val_Look=0, MT4_Look=0` · 停开新策略）
- **Step 1（已完成 · ZPJ 2026-12-03 `A GO` 确认生效）**：备份 tag `pre-constitution-v2-20261203`；宪法 v2 三层瘦身迁移完成并提交 git；5 问冷启动验收 PASS。
- **Step 2（已完成 · [Run 281](quant_lib/backtests/2026-12-03_281_shadow_seat_dedup_audit_ag_explore/report.md)）**：26 席去重裁决 `FAIL`（骨干不足 3 条）。26 席实为同一赌注重复下注（`97.6%` 单子 6 小时内有他席同向；同品种同向叠仓最高 33 笔）；独立事件 `1,515` 笔 `+68.99R`（t `0.79`），利润只来自 W47 一周。前向太短，不据此停任何影子。止损穿损细拆已砍，留 Step 5。
- **Step 3（下一步，待 ZPJ 放行）**：跑 11 大核心概念主推状态机（文件名沿用 `quant_lib/regimes/CANONICAL_10_CATALOG.md`）重叠矩阵、`Lift_min` 真实边际增益、真冲突（打架）与 drop-one 体检（仅在 `Design_2025_2026` 扣摩擦无离场分布上评估）。
- **Step 4（进行中）**：[Run 282](quant_lib/backtests/2026-12-03_282_self_study_feature_lift_30m_ag_explore/report.md)（30m，V3 30 特征单测）**FAIL**：2025 无信息，2026 仅动量类弱增益（≤1.12 倍）；复验部分成立。待 ZPJ 选：趋势段内形态 / 回 Step 3 / 样本孪生（[`审查纪要`](shotcut/conversations/2026-12-03_self_study_engine_review.md)）。
- **Step 5**：汇总 Phase 0 证据，拟定趋势跟踪组合层方案（5 大板块同向并发上限、总在途风险封顶、休市跳空仓位折算/规避规则及最简均线基准对照），报 ZPJ 拍板后再开启唯一一次 `Val_Pre2025` 闭卷验收。

## 2. 现役实盘、正式影子与预备役实况（均冻结零改动，照常记前向）
- **唯一实盘**：`Run48_Base + X-0`（不动实盘配置）；主组合影子 `Run48_Base + P-G120 + P-H05` × `X-CH3`（对照 `X-0`，未保本封顶 7 笔）与 Run48 离场专账各满 100 笔前不切换实盘。
- **正式影子 `#1~#26`**（`knowledge/STRATEGY_ROSTER.md`）：2026-11-09 起 15 标准品种去金银，前向 `2,841` 笔 `+355.75R`（去重独立事件 `1,442` 笔 `+85.01R`，去掉 5.9% 肥尾余 `-489.6R`）。
- **预备役 `Incubator`**（19 个活跃插件：15 条交易轨 + 4 条预警/形态探针）：重点观察 3 条新轨（`2026-12-02` 起：`cand_highwr_evo3_ds4_3m_1d`、`cand_highwr_routed_v2_x0_3m_1d`、`cand_orbit2035_lead_reentry_x0_60m_1d`）；`cand_ma_spoon_v1_1` 已下线归档，仅作状态机保留。

## 3. 暂缓待办与记录索引
- **工作台临时标注**：存入样本池成功后自动清除图上本次落档的临时均线高亮及画框。
- **工作台小周期首屏**：天勤 1–15 分钟与 MT4 普通打开优先读取最近 2,000 根。MT4 尾窗 SQLite 查询按周期别名走索引。
- **`BACKLOG-20261202-01`（暂缓）**：两步对照实验（修 `EVO3` 谷底止损并清 `ROUTED_v2` 4 项代码漏孔 → 固定入场对照成轨后提档 `MA20 下穿 MA35` 离场）。
- **关键记录**：[`第一性原理复盘`](shotcut/conversations/2026-12-03_first_principles_review_and_route.md)｜[`Step 1 宪法瘦身迁移记录`](shotcut/conversations/2026-12-03_constitution_v2_migration_step1.md)｜[`自学习引擎 v5.8.4（7 项外科补丁收口与簇等权主表验收）`](shotcut/conversations/2026-12-03_self_learning_machine_design.md)（v5.8.4 已完成次开单边封板训练幸存者偏差根治、各期限成熟状态解耦与盯市压力口径、独立事件簇等权主口径 `cluster_equal_weighted` 及分年/分品种/去前 5% 大单落盘、跨年 `240m` 收盘锁与 `+08:00` 墙上时钟及合约去月份归一化、白盒规则树并列门控与跨市场扣费、品种内 Brier 基准/生存矩阵去共线性/`F1` 中度回踩保序、以及孵化器 `forward_xray` 契约对齐；38 项合成单测与 17 项核心单测全绿，零碰真实行情，按 ZPJ 指令先不跑数据学习）｜日常散样本暂存 [`triage_samples_pool.json`](quant_lib/diagnostics/triage_samples_pool.json)（91 条；时间戳口径混乱、字段两套混用，v2 改造待拍板见 [`池审查`](shotcut/conversations/2026-12-03_triage_pool_schema_review.md)）；工作台历史行情定位使用有界窗口，MT4 从 SQLite 定向读取。
