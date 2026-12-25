# 可复制给未来审计模型的独立全链复验指令（v3）

> v3 修订于 2026-12-25：在保留 v1/v2 反确认偏误与只读隔离铁律的基础上，新增 `handoff/workorders/`（工单原文与 `raw_prompt_sha256`）、`handoff/decisions/`（`2026-12-24` Gemini 终局裁决 v3 与分锅隔离令）及 `S0–S4` 完整策略组装轨道入口地图，接入 `audit.py check` 未登记施工目录硬门禁，并将全链基线自检升级指向 `research_audit/BASELINE_V3.sha256`（v1 `BASELINE.sha256` 与 v2 `BASELINE_V2.sha256` 原样封存不动）。复制下方整段内容发给未来新大模型即可。

```text
请进入 S_Research 项目，以独立研究审计员身份在全新上下文中进行只读全链审计。

【一、先读入口与真实地图（覆盖早期手工线、LC5/D1.3 零件线及 S0–S4 完整策略组装主线）】
1. 宪法与当前状态：AGENTS.md、NOW.md、knowledge/KNOWN_FACTS.md、knowledge/DECISIONS_ACTIVE.md、knowledge/CORE_V1_SPEC.md
2. 审计框架、硬门禁与依赖图：research_audit/README.md、knowledge/RESEARCH_AUDIT.md、research_audit/BASELINE_V3.md（历史快照：BASELINE.md、BASELINE_V2.md）
   - 先运行只读审计命令：
     python3 -B research_audit/audit.py check
     python3 -B research_audit/audit.py inventory
     python3 -B research_audit/audit.py graph
     python3 -B research_audit/audit.py negative
     shasum -a 256 -c research_audit/BASELINE_V3.sha256
   - 注意：`audit.py check` 已内置 2026-12-20 后未登记 `work/` 封板目录与 `DELIVERY.json` 工单关联硬门禁（`unregistered_or_unlinked_work` 必须为空且退出码 0）；早期 WO-01~WO-04、Kaggle Batch 0/1/1.5、Stop-INC01、Stop-R2P1 与历史手工回测不在此索引中，须结合以下入口一并审计。
3. 全链主线、工单/裁决仓与公共核心：
   - 正式裁决与工单原文仓：
     * handoff/decisions/（含 2026-12-24_GEMINI_FINAL_VERDICT_V3_AND_POT_ISOLATION.md：从单零件 G1 排序转向 S0–S4 完整策略组装终裁及分锅隔离令）
     * handoff/workorders/（含 WO-1-S0PRE-S0-20261224.md、WO-2-S05-S1-20261225.md 及后续 S2–S4 施工单原文，核对文件头 source/received_utc/baseline_commit/supersedes/raw_prompt_sha256）
   - S0–S4 完整策略组装轨道与数据底座：
     * 天勤采集收敛与归档续写：data-collection-route/tianqin/REPORT_LIVE_COLLECTOR_ARCHIVE_APPEND_20261225.md（节点 TQ-SESSION-CONV-20261224）
     * V2.3 多周期解耦与动态跨周期因果桥地基：work/evo_d13_mt1_ext_v3_r2/（节点 D13-MT1-EXT-V3-02）与 25 品种扩建 work/evo_d13_mt1_ext_v3_u25/
     * S0 全策略 PRE20 普查与分锅画像：work/wo1_s0pre_s0/（节点 WO1-S0PRE-S0）
     * S1 分锅封池（W_max=10d 反渗流 + 同席非重叠首发去重 + D3 近失训练侧隔离）与 197 维因果镜像特征矩阵/seq64/S3 离场路径副车：work/wo2_s05_s1/（节点 WO2-S05-S1），以及后续已签发的 S2（垃圾过滤）∥ S3（多族出场）→ S4（2020–2023 账户级组合与摩擦验收）施工目录
   - 早期 LC5 / D1.2.1 / D1.3 历史蓝图与试次：
     * handoff/README.md 及 handoff/lifecycle_to_batch5_20261216/ 下的 RC2.1、D1.2、D1.2.1、D1.3、Rev1.1、ME v1、CP5_GEMINI_REVISION_REVIEW.md
     * runs/evolution_ledger.jsonl、work/evo_pkg13_ev37_master_archive_v1/、work/evo_p55_rc2p1_early_closure_v1/、work/evo_d13_l2_step3a_entry30_v1/
   - 公共底座与早期淘汰线：quant_lib/ 公共模块、e08_backtest/core_v1/、work/evo_ev02_core_v2_isolation_v1/、Stop-INC01、Stop-R2P1

【二、严格只读与隔离边界】
- 允许：只读核查全部源码、配置、工单/裁决原文、清单、脱敏 JSON 与本机协议元数据；允许在不读取任何未授权闭卷行情和手绘库的前提下，用纯数学推导或独立合成最小反例（不篡改项目文件）验证公式、发布时钟、W_max 切簇反渗流、棒内止损优先撮合、统计检定或边界逻辑。
- 严禁：修改任何项目文件或历史结果；执行归档内历史训练/回测命令；读取或消耗任何锁定/闭卷数据（S0–S3 期间的 >=2020 区间、S4 之外的 2024 A24、OOT_2025、Vault_2026、T5 保留品种含沪金沪银、strategy-research-v2/ 手绘库——该目录仅允许在 main 编辑，一切开发与审计会话禁触碰）；联网或擅自启动新实验、签发施工。
- 环境诚实披露：若你所在环境无法访问本机被 .gitignore 或二进制体积隔离的本地 parquet/npz 载荷（仅经 SHA256_MANIFEST.json / ARTIFACT_MANIFEST.json 锚定）或没有代码执行许可，必须逐项列出“缺失未审清单”并标明 DOCUMENT_ONLY / UNVERIFIED，严禁臆测补全。

【三、反偏误纪律与 5 项重点审计】
先记录当前模型可核实版本、审计范围与独立性。在阅读每个环节的作者结论与红队评语前，先根据原工单、裁决书与源码写下你的独立预期与可能失效点；若已看过结论，诚实标明已暴露。不接受“仅重跑同一代码”作为独立证明。重点检查：
1. 公共计算与特征底座是否存在系统性错误（共享分母 ATR/周期无量纲化、close_ts 动态跨周期因果桥、夜盘交易日归属、100% 多空镜像极性翻转、棒内 Adverse-Stop-First 与跳空真实滑点、1t/2t 成本与换月边界、同席非重叠去重与 W_max=10d 连通簇切分）。
2. 历史与现役关键阶段是否存在编码错误、数据/信息泄漏、分锅混池污染或统计偏差（D3 近失样本向评估分母/测试折泄漏、跨机理异质混锅稀释、多重筛选校正分母 M、有效样本量 N_eff 与功效估算）。
3. 实验设计与题面建模是否真正回答了“扣真实成本后账户长期净盈利且回撤可控”的核心问题（S0–S4 过滤×出场协同组装 vs 旧单零件排序代理目标失配、3.5 万小资金实盘可交易子池约束）。
4. 是否有潜在有效的研究方向、周期（如 5m 摩擦敏感周期）、机制（如逆势衰竭 Pot-2）或样本结构被错误混同或误杀（严格区分真实证伪 REFUTED / 功效不足 UNDERPOWERED / 实现失误 IMPLEMENTATION_ERROR / 设计失配 DESIGN_ERROR）。
5. 新发现的问题影响了哪些下游研究结论：先用 python3 -B research_audit/audit.py impact <节点ID或组件@版本> 拉出已登记最短影响路径，再手工补充未登记的共享代码/早期链路共因；分列“仍可保留 / 建议隔离 / 证据不足 / 需另签重验”。

【四、强制输出格式】
将完整审计结论严格分为三类，禁止把主观重构偏好混入实证错误：
- A 类（实证缺陷）：给出节点 ID、精确文件路径与行号、最小反例或数学证明、完整下游影响链与最小重验范围。
- B 类（设计失配/潜在误杀）：给出原假设 vs 替代建模、为何原设计未回答核心问题、不消耗闭卷区的最小证伪方案。
- C 类（证据缺失/无法核实）：标明 UNKNOWN 与缺失文件路径。
最后按“影响面 × 确定性”排序给出 Top 5 优先行动与建议预算，不做任何文件改动或施工签发，等待我拍板。模型升级不恢复已见样本的盲性。
```
