# Step 1 迁移记录：宪法 v2 三层瘦身与文档重构（2026-12-03）

- **执行范围**：严格按 ZPJ 2026-12-03 批复完成 Step 1 宪法瘦身迁移；`Val_Look = 0, MT4_Look = 0`；未新建策略，未改动 `live_monitor/` 正式影子 `#1~#26` 与预备役配置；**完成后停手等 ZPJ 过目确认 `AGENTS.md` 与 `KNOWN_FACTS.md`，未启动 Step 2 代码**。
- **备份标签**：`pre-constitution-v2-20261203`（annotated tag，指向 commit `fa9d8a3d`）。

## 1. 文件变更总账

| 类别 | 文件路径 | 处理结果 |
|---|---|---|
| 新建/重写（铁律层） | `AGENTS.md` | 重写为 v2，合入 ZPJ 3 条防线（多空镜像与无量纲化+显式参数记账、入场禁混账 `OR`、必报扩充为 7 项）与 `D-75` 休市跳空分层边界 |
| 新建（事实层 · 待确认） | `knowledge/KNOWN_FACTS.md` | 由全新上下文独立 `research` subagent (`620fd6c8`) 提炼 30 条复验/多轮一致/实测归档硬事实（全部路径经 `os.path.exists` 实检） |
| 新建（有效决定） | `knowledge/DECISIONS_ACTIVE.md` | 收敛为 28 条仍有效决定（合入 2026-12-03 修订口径，去除已被取代/作废条目） |
| 新建（建议指南） | `knowledge/RESEARCH_GUIDE.md` | 合并压缩旧 SOP + Phase 0 数学红队 4 项修正 + 原宪法降级工程规范，显式标明“建议，不强制” |
| 拆分重写（现役一页表） | `knowledge/STRATEGY_ROSTER.md` | 精简为正式影子 `#1~#26` + 预备役 19 活跃插件 + 近期留案/下线的一页表（逐项对齐 `shadow_strategy_ledger.py` 与 `incubator/runner.py`） |
| 归档（冻结只读，零删除） | `knowledge/archive/AGENTS_v1_20261203.md` | 原 `AGENTS.md` 备份 |
| 归档（冻结只读，零删除） | `knowledge/archive/FINDINGS_archive_20261203.md` | 原 `knowledge/FINDINGS.md`（917 KB）归档，禁整份加载 |
| 归档（冻结只读，零删除） | `knowledge/archive/DECISIONS_archive_20261203.md` | 原 `knowledge/DECISIONS.md`（78 KB）归档 |
| 归档（冻结只读，零删除） | `knowledge/archive/MODULAR_RESEARCH_AND_BACKTEST_SOP_archive_20261203.md` | 原 `knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md` 归档，并移除原指向它的软链接 `quant_lib/MODULAR_RESEARCH_AND_BACKTEST_SOP.md` |
| 归档（冻结只读，零删除） | `knowledge/archive/STRATEGY_ROSTER_archive_20261203.md` | 原 `knowledge/STRATEGY_ROSTER.md`（80 KB）完整历史归档 |
| 清理与同步 | `CLAUDE.md` | 改为单行 `@AGENTS.md` |
| 清理与同步 | `.agents/rules/reply_format.md` | 压缩至 8 行（`<= 10` 行） |
| 清理与同步 | `NOW.md` | 更新为 Step 1 停手状态与重排后的 Phase 0 5 步路线 |
| 清理与同步 | `quant_lib/INDEX.md` | 顶行指引从已归档 SOP 改指 `../knowledge/RESEARCH_GUIDE.md` |

## 2. `KNOWN_FACTS.md` 提炼排除项（单次探索 / 未复验，严禁入主表）

独立 subagent (`620fd6c8`) 审计后剔除以下 8 项单次结果，留案备查：
1. `Orbit2035` 波段领航重入（`Run 271`）：仅 `Design_2025_2026` 单轮，未闭卷、前向 0 笔已平。
2. `CAS3_Excl_Swing_X0`（`Run 275`）：单轮设计段探索，未闭卷未前向。
3. `EVO3 × DS4` 叠 `CAS3` 提广度（`Run 274`）：单轮消融，增益集中在 `2026 H2` 槽位腾挪、`H1` 反跌。
4. `macro_slow_arc_v1` / `macro_trend_bg_v1`（`Run 268/269`）：单轮设计段探索，未闭卷。
5. `ma_cascade_v3 (F1)`（`Run 257`）：单轮设计段高分，对应预备役真前向 6 笔 `-6.58R`。
6. `C2_DownSemiVar`（`Run 258`）：单轮 X 光诊断，未跨策略复验。
7. `rail_deep_squat_arc_v1`（`Run 259`）与二次收复延迟入场（`Run 280`）：仅 Gate 2 裸价检验，未跑真离场。
8. 满槽拒单影子 R 为负假说（`Run 256`）：在 `Run 265`（`ROUTED_v2 Cap8` 拒单 `+101.36R`）与占槽黑洞中呈强正，非普适规律。

## 3. 体积、行数、单测与冷启动验收结果

| 文件 | 实测行数 | 实测字节 | 预算上限 | 结果 |
|---|---:|---:|---|---|
| `AGENTS.md` | `38` | `4,784 B (4.67 KiB)` | `<= 55 行 / 5 KiB` | PASS |
| `NOW.md` | `19` | `3,570 B (3.49 KiB)` | `<= 60 行 / 6 KiB` | PASS |
| `knowledge/KNOWN_FACTS.md` | `43`（`30` 条） | `6,695 B (6.54 KiB)` | `<= 50 条 / 8 KiB` | PASS（30/30 证据路径 `os.path.exists` 实检通过） |
| **开工必读三件套合计** | — | **`15,049 B (14.70 KiB)`** | **`<= 15 KiB (15,360 B)`** | **PASS** |
| `knowledge/DECISIONS_ACTIVE.md` | `39`（`28` 条） | `5,955 B (5.82 KiB)` | `<= 40 条 / 8 KiB` | PASS |
| `knowledge/RESEARCH_GUIDE.md` | `64` | `8,368 B (8.17 KiB)` | `<= 15 KiB` | PASS |
| `knowledge/STRATEGY_ROSTER.md` | `71` | `6,969 B (6.81 KiB)` | `<= 8 KiB` | PASS |
| `CLAUDE.md` | `1` | `11 B` | `1 行 @AGENTS.md` | PASS |
| `.agents/rules/reply_format.md` | `8` | `952 B` | `<= 10 行` | PASS |

- **公共核心单测**：`./.venv/bin/python -m unittest discover -s e08_backtest/core_v1/tests -t . -q` → `17/17 OK`（`49.89s`）。
- **5 问独立冷启动验收**（全新上下文 `research` subagent `2b253c38`，仅读 `AGENTS.md`、`NOW.md`、`knowledge/KNOWN_FACTS.md`）：**`COLD_START_5Q = PASS`**（现役策略、闭卷规则、成本与 7 项必报、下一步顺序、禁止事项与硬边界全部准确答出）。
- **冷启动检出并已顺手补齐的 3 处轻微表述**：① `KF-04` 补齐“风控/离场/仓位层”与 `AGENTS.md` 铁律 6 完全一致；② `NOW.md` 明确主组合影子与 `Run48` 离场专账各满 100 笔前不切换实盘；③ `NOW.md` 补注“桶 A［瞬死单］”与“11 大核心概念主推状态机（文件名沿用 `CANONICAL_10_CATALOG.md`）”。
- **暂未提交 git**：备份 tag `pre-constitution-v2-20261203` 已打在 `fa9d8a3d`；待 ZPJ 确认新 `AGENTS.md` 与 `KNOWN_FACTS.md` 定稿后再统一提交本批宪法 v2 改动（不混入工作区其他未提交的 `research-ui/` 与样本文件）。

