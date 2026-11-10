# 2026-11-09 · 换个视角看项目 + 规则整理（只讨论 + 出草稿，没跑回测，现有规则文件没改）

## ZPJ 的问题
- "总感觉在一个怪圈里转，研究了半天效果也不好。"想让 Claude 跳出 AGENTS.md / CLAUDE.md，用全新的视角提建议。

## Claude 的诊断（ZPJ 基本认同）
- 数据一直在说同一件事：利润主要来自**顺势**，入场形态每层只多 0.07~0.10R（1~2 SE）；**离场才是大杠杆**（同一批信号"只止损拿 48 根"比现役多 +756R，z 3.85）。数字见 `knowledge/FINDINGS.md` 草稿 F-01~F-05。
- ZPJ 的纠正，都已接受：
  - 形态的作用是**找入场点**：少做几笔、止损更小。它是过滤器，不是发动机。
  - "拿 48 根"写死了不合适：它只是参照尺，真正的离场要动态。
  - "+2R 平一半 + 保本"是早期不知道怎么离场时的临时办法。
  - 利润集中没关系，有行情就做，以后扩品种。
  - 他亏钱主要是情绪和凭感觉，不是眼睛完全没用。
  - "测一次就删"不对 → 改成：每改一个版本记一次数；先查编码，再看盈亏；连续 2~3 版都不行再搁置。
- 只学赢家样本的替代办法：(a) 赢亏对照（Claude 最推荐）；(b) 机器先找、ZPJ 审；(c) 只标"我会在这里进"的那根 K。
- ZPJ 同意：从现在起每个结果都扣 1~2 tick；前向纸面账本不碰，攒满 100 笔再看。扩品种、只换离场"有点道理"。

## 锁定的决定
- **分工：antigravity 主跑，Claude 审查。**
- **规则改三层**：根目录 `AGENTS.md` = 两边共用的宪法（≤60 行，只放防作弊和 ZPJ 的长期偏好），`CLAUDE.md` 用 `@AGENTS.md` 引用它；旧铁律里的代码细节 → 测试（core_v1），结论 → `knowledge/`。
- **研究方法写进宪法**（ZPJ 追加）：大胆发散（数学、几何、概率、统计、量化编程，不被旧经验锁死）+ 严格科学验证（先写预测和失败标准，一次只改一个变量，更复杂要多出信息），外加每 5 轮左右 1 轮探索轮。
- 研究台 10 月的"规则扫描 + 双轴复核"流程归档：2026-10-12 后没有新的扫描，ZPJ 也不记得这套流程。
- **进主干的门槛**（ZPJ："看不懂，你决定"→ Claude 定，已写进宪法）：只比改动影响到的交易（新增 / 被拦掉 / 离场变了），扣 2 tick，至少 30 笔；同时满足 ① 逐笔比多赚的部分 ≥ 噪声的 2 倍（z ≥ 2）② 没参与设计的品种上也改善 ③ 盯市回撤不比现役差 20% 以上。只管进主干和改实盘，研究不受限。理由：旧的 1 SE 线纯靠运气也有约 16% 的机会过，试 20 个变体平均有 3 个是假的；z ≥ 2 时约 2.5%。
- **记录方式**（ZPJ："你决定"）：两边都只留要点，但要全（决定和原因、规矩、路径、数字、下一步，作废的标明）。旧的"完整归档聊天"作废，已有记录不改写。
- **Obsidian 知识库那段**：ZPJ 不要 → 作废。

## 发现的问题（整理规则时）
- 6 份规则文件约 96KB，互相矛盾 8 处（样本外、成本、代码自包含 vs 共享、叠单、大小周期、默认离场、记录方式、通过线）。
- run 编号历史上撞了 10 次：20、32、35、36、37、38、39、40、43、56。
- 过期内容：旧 `CLAUDE.md` 说实盘跑 runs/43（实际是 Run 48）；`MAINLINE_INDEX.md` 链接的 `run_v48_frozen.py` 已不存在；`e08_backtest/README.md` 的索引过期（46 名字不符，47、49 不在了）。

## 已替换（11-09，ZPJ 回"ok"）
- 旧文件原样备份 + 新旧对照表：`handoff/archive/20261109-rules-before-cleanup/`（先看 `MIGRATION_MAP.md`）。备份的有 `AGENTS.md`、`CLAUDE.md`、`strategy-research-v2_AGENTS.md`、`e08_backtest_README.md`、`research-ui_CLAUDE.md`，都用 cmp 核对过和原文件一致。
- 改动 / 新增的文件：
  - 换成新版：`AGENTS.md`（宪法 57 行）、`CLAUDE.md`、`strategy-research-v2/AGENTS.md`
  - 新增：`NOW.md`、`knowledge/DECISIONS.md`、`knowledge/FINDINGS.md`、`knowledge/CORE_V1_SPEC.md`、`e08_backtest/runs/RUN_REGISTRY.md`
  - 小改：`e08_backtest/README.md`（82 → 44 行：大表换成指向登记表；"实盘跑 runs/43"改正为 Run 48，Run 48 仍 import `e08_backtest/engine.py` 的 `prepare_series`）；`research-ui/CLAUDE.md`（两个 agent 都按它 + 文档规矩一条 + 指向 MA_COLORS）
  - 移出：`research-ui/MA_COLORS.md`（均线颜色表）、`shotcut/strategy-library/README.md`（策略库条目模板），都是从旧 `AGENTS.md` 原样拷出来的
- 草稿文件夹 `rules_draft/` 已删（内容都已放到目标位置）。
- 测试：`live_monitor` 10/10 OK；`research-ui` 的 `test_release_sync` 10 个都被跳过（需要 PowerShell，跟这次改动无关）。

## core_v1 开工（11-09，ZPJ："go"）
- 分工：antigravity 施工，Claude 验收。规格补全在 `knowledge/CORE_V1_SPEC.md`，新加了"范围与交付物 / 对齐规则 / 不许动 / 冻结与实盘 / 验收"几节。
- 这一版只收 Run 48 现役路径（`S3_K1_Stop14t_NoCRAll`）加 baselines 和 report。对齐目标：同一数据截点上，与当前 Run 48 `run.py`（sha 前 12 位 `79a4c708786d`）逐笔一致，信号层和账户层各比一次。差异逐笔列原因；Run 48 自己的 bug 不照抄，单独报告。
- 不许动 Run 48 文件夹、`live_monitor/`、顶层 `.py`。实盘和前向检验继续跑 Run 48；切到 core_v1 要另外经 ZPJ 同意，并先证明逐笔一致。
- 记进了 DECISIONS D-53 和 NOW.md。发给 antigravity 的开工通知在 Claude 当天的回复里。

## 草稿（当时放在 `rules_draft/`，现已替换，见上一节）
- 9 个文件：`AGENTS.md`（57 行）、`CLAUDE.md`、`NOW.md`、`knowledge/DECISIONS.md`、`knowledge/FINDINGS.md`、`knowledge/CORE_V1_SPEC.md`、`RUN_REGISTRY.md`（下一个号 57）、`strategy-research-v2_AGENTS.md`、`README.md`（旧内容去向对照表、需要重点看的 8 处、替换步骤、发给 antigravity 的话）。
- 编号登记表由 `$TMPDIR` 里的临时脚本 `build_registry.py` 从磁盘上的文件夹 + 已删轮次生成。

## 下一步
1. ~~等 ZPJ 说"替换"~~ → 已完成（见"已替换"一节）。
2. ZPJ 把 `handoff/archive/20261109-rules-before-cleanup/MIGRATION_MAP.md` 最后一节"发给 antigravity 的话"转给 antigravity（Claude 在聊天里也贴了原文）。
3. antigravity 施工 core_v1 → ZPJ 说"验收"时，Claude 按 `knowledge/CORE_V1_SPEC.md` 的"验收"一节独立核对。另外还欠一件：复验 antigravity 的 Run 56。
