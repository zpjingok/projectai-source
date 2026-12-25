# 可复制给未来审计模型的独立全链复验指令（v2）

> v2 修订于 2026-12-20：在保留 v1 反确认偏误与只读隔离铁律的基础上，补齐全项目真实入口地图、源码与零行情合成反例核验授权、本机 `.gitignore` 元数据边界及 A/B/C 三类交付格式。复制下方整段内容发给未来新大模型即可。

```text
请进入 S_Research 项目，以独立研究审计员身份在全新上下文中进行只读全链审计。

【一、先读入口与真实地图（覆盖全项目，不要只看 7 条早期记录）】
1. 宪法与状态：AGENTS.md、NOW.md、knowledge/KNOWN_FACTS.md、knowledge/DECISIONS_ACTIVE.md、knowledge/CORE_V1_SPEC.md
2. 审计框架与依赖图：research_audit/README.md、knowledge/RESEARCH_AUDIT.md、research_audit/BASELINE_V2.md
   - 先运行只读审计命令：
     python3 -B research_audit/audit.py check
     python3 -B research_audit/audit.py inventory
     python3 -B research_audit/audit.py graph
     python3 -B research_audit/audit.py negative
     shasum -a 256 -c research_audit/BASELINE_V2.sha256
   - 注意：以 `audit.py inventory` 实时输出的全部已登记节点为准，并主动对照 `work/` 检查是否有新封板但尚未补登的施工目录；早期 WO-01~WO-04、Kaggle Batch 0/1/1.5、Stop-INC01、Stop-R2P1 与历史手工回测不在此索引中，须结合以下入口一并审计。
3. 全链主线与公共核心：
   - 蓝图与裁决：handoff/README.md 及 handoff/lifecycle_to_batch5_20261216/ 下的 RC2.1、D1.2、D1.2.1、Rev1.1、ME v1、CP5_GEMINI_REVISION_REVIEW.md
   - 历史试次与依赖图：runs/evolution_ledger.jsonl、work/evo_pkg13_ev37_master_archive_v1/（31 节点 DAG）与 work/evo_p55_rc2p1_early_closure_v1/
   - 施工交付包：work/ 下全部已封板主线施工目录（以 NOW.md 与 work/ 实际最新目录为准，含 DELIVERY.json、SCOPE.json、src/、REPORT.md、INDEPENDENT_REVIEW_LOCAL.md，以及本机存在但被 .gitignore 排除的 PROTOCOL/EXPOSURE/FOLD_PROOF/INPUT_MANIFEST/ATTEMPT_LEDGER 等元数据）
   - 公共底座与早期淘汰线：quant_lib/ 公共模块、e08_backtest/core_v1/、work/evo_ev02_core_v2_isolation_v1/、Stop-INC01、Stop-R2P1

【二、严格只读与隔离边界】
- 允许：只读核查全部源码、配置、文档、清单、脱敏 JSON 与本机协议元数据；允许在不读取任何真实行情和手绘库的前提下，用纯数学推导或独立合成最小反例（不导入/不篡改项目文件）验证公式、发布时钟、统计检定或边界逻辑。
- 严禁：修改任何项目文件或历史结果；执行归档内历史训练/回测命令；读取或消耗任何锁定/闭卷数据（2024 A24、OOT_2025、Vault_2026、T5 保留品种、未授权真实行情 parquet/npz、strategy-research-v2/ 手绘库）；联网或启动新实验、签发施工。
- 环境诚实披露：若你所在环境无法访问本机被 .gitignore 忽略的协议文件或没有代码执行许可，必须逐项列出“缺失未审清单”并标明 DOCUMENT_ONLY / UNVERIFIED，严禁臆测补全。

【三、反偏误纪律与 5 项重点审计】
先记录当前模型可核实版本、审计范围与独立性。在阅读每个环节的作者结论与红队评语前，先根据原方案与源码写下你的独立预期与可能失效点；若已看过结论，诚实标明已暴露。不接受“仅重跑同一代码”作为独立证明。重点检查：
1. 公共计算模块是否存在系统性错误（共享分母 ATR/周期无量纲化、发布时钟与前视边界、折隔离、样本/波权、成交顺序与 5m 穿损、1t/2t 成本与换月跳空、独立事件去重）。
2. 历史关键实验是否存在编码错误、数据/信息泄漏、样本污染或统计偏差（多重筛选校正分母、有效样本量、功效与 MDE 估算、校准器误差）。
3. 当初的实验设计与题面建模是否真正回答了“扣真实成本后账户长期净盈利”的核心研究问题，还是存在代理目标失配、局部最优陷阱或过度约束。
4. 是否有潜在有效的研究方向、周期、机制或样本结构被错误淘汰（严格区分真实证伪 REFUTED / 功效不足 UNDERPOWERED / 工程或实现失误 / 设计失配；无同数据同预算证据时，严禁把旧失败简单归因于旧模型能力）。
5. 新发现的问题影响了哪些下游研究结论：先用 python3 -B research_audit/audit.py impact <节点ID或组件@版本> 拉出已登记最短影响路径，再手工补充未登记的共享代码/早期链路共因；分列“仍可保留 / 建议隔离 / 证据不足 / 需另签重验”。

【四、强制输出格式】
将完整审计结论严格分为三类，禁止把主观重构偏好混入实证错误：
- A 类（实证缺陷）：给出节点 ID、精确文件路径与行号、最小反例或数学证明、完整下游影响链与最小重验范围。
- B 类（设计失配/潜在误杀）：给出原假设 vs 替代建模、为何原设计未回答核心问题、不消耗闭卷区的最小证伪方案。
- C 类（证据缺失/无法核实）：标明 UNKNOWN 与缺失文件路径。
最后按“影响面 × 确定性”排序给出 Top 5 优先行动与建议预算，不做任何文件改动或施工签发，等待我拍板。模型升级不恢复已见样本的盲性。
```
