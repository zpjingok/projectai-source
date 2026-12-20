# 项目研究留痕现状核查与未来新模型审计提示词评估

- 核查日期：2026-12-20
- 核查基准提交：`b35dcf2d`（分支 `codex/stop-r2p1-closure-archive`，另含当前工作区未提交改动）
- 核查方式：只读检查 `AGENTS.md`、`knowledge/RESEARCH_AUDIT.md`、`research_audit/`、`NOW.md`、`handoff/README.md`、`work/` 全部 29 个施工目录、`.gitignore`、`runs/evolution_ledger.jsonl` 与 Git 历史（0 修改历史结果，0 读取闭卷行情，0 启动实验）

---

## 一、核心结论

1. **各环节施工是否都有留痕**：**局部有，全局断层。**
   - **单环节内部留痕完整度高**：2026-12-16 至今 `work/` 下 29 个正式施工目录几乎都自包含源码、报告、清单、复跑命令、红队审查或压缩交付包，最新 8 个 D1.2.1 施工包另有 `DELIVERY.json` 与 `SCOPE.json`。
   - **统一审计台账（`research_audit/`）已停摆在 2026-12-17**：`AGENTS.md` 第 9 条虽已在 `2026-12-18`（提交 `59d6080a`）写入“按 `knowledge/RESEARCH_AUDIT.md` 留存版本依赖、复跑依据、失败原因与独验结论”，但 `research_audit/records/` 至今仅停留在最初的 **7 条旧记录**（覆盖前 6 个目录至 `EV00.rev2`），之后新增的 **23 个施工目录登记数为 0**；且这 7 条记录的 `replay` 11 项字段中，每条有 **10 项全为 `UNKNOWN`**。
2. **未来新大模型能否重新审计各个环节**：
   - **本机完整工作区**：**能审，但无法一键自动串联**。新模型必须人工拼装 `quant_lib/` 源码、`work/` 29 个目录、`EV37` 主档案、`runs/evolution_ledger.jsonl`、`handoff/` 与 `shotcut/conversations/`；`research_audit/audit.py impact` 无法给出 2026-12-17 之后的下游影响链。
   - **仅给 GitHub 远端仓库（云端新模型）**：**只能做半盲审计**。除原始行情和私有特征外，`.gitignore` 第 82–148 行将 `CAL-REV1`、`V43-REV1`、`W20`、`W23-G0`、`W23-P0` 的 11 类核心本地协议/暴露/预算/尝试账本文件全部排除在 Git 外，`work/evo_w20_first_pinch_v1/` 全目录 50 个文件亦未入库。
3. **你拟定的那段提示词是否有用**：**方向正确、护栏合格，但直接照搬发送会踩 5 个硬坑**（最大硬坑：会把新模型锁死在只有 7 条旧记录且禁用源码/计算反例核验的旁路索引里）。建议按本文第四节的**修订版提示词 v2** 发送。

---

## 二、实证盘点：5 处具体留痕断层与风险

### 1. 宪法条文与旁路工具状态脱节
- `AGENTS.md` 第 9 条已在 `2026-12-18`（提交 `59d6080a`）应用了 `research_audit/AGENTS_09.pending.patch`。
- 但同一次提交落地的 `knowledge/RESEARCH_AUDIT.md` 第 3 行与 `research_audit/ADDENDUM_RESEARCH_AUDIT_V1.md` 第 3、9 行仍写明“运行合同未切换 / 补丁未应用 / 待独立验收和在途保护解除”，此后无任何提交更新 `research_audit/`。
- 全仓搜索 `RESEARCH_AUDIT` / `research_audit`，除 `AGENTS.md` 第 16 行外，`NOW.md`、`handoff/` 与 `work/LC5_EVO_CHECKPOINT_GATE.md` 均未引用，未接入后续工单流程。

### 2. `research_audit/` 实测覆盖率与字段空洞
实测只读命令结果（2026-12-20）：
- `python3 -B research_audit/audit.py check`：退出码 `0`，`records = 7`，`drift_or_missing = {}`。
- `shasum -a 256 -c research_audit/BASELINE.sha256`：16/16 `OK`。
- `python3 -B research_audit/audit.py inventory`：
  - 已登记仅 7 条：`E00`、`E01`、`E01.s2.v1`、`E02`、`E03`、`EV00.v1`、`EV00.rev2`。
  - **7 条记录的 `replay` 11 栏中，10 栏全为 `UNKNOWN`**（`alternatives`、`authorization`、`commands`、`data_cutoff`、`data_version`、`dependencies_lock`、`environment`、`model_versions`、`parameters`、`seeds`），仅 `code_version` 填了归档提交号且明注“未验证源码可重建”。
- **未登记盲区**：
  - 2026-12-17 10:10 后的 **23 个 `work/evo_*` 正式施工目录**（`EV01`、`EV02`、`EV03`、`U20`、`EV10–EV37`、`P55`、`CAL-REV1`、`V43-REV1`、`W20`、`W23-G0`、`W23-P0`）：**0 条登记**。
  - 2026-12-16 之前的旧主线（`WO-01`–`WO-04`、Kaggle `Batch 0/1/1.5`、`Stop-INC01`、`Stop-R2P1`、`quant_lib/backtests/` 283 个历史实验）：**0 条登记**。
- **工具白名单与现行交付格式不兼容**：`research_audit/audit.py` 第 49 行硬编码白名单仅放行旧命名（`PROTOCOL*.json`、`ARTIFACT_MANIFEST*.json`、`REPORT.md` 等），**拒绝登记** D1.2.1 新交付核心文件（`DELIVERY.json`、`SCOPE.json`、`REDTEAM_PRIOR_SEAL.json`、`evidence/summary.json`、`EV37_SUMMARY.md`、`P55_CLOSURE_SUMMARY.md`）及 `quant_lib/` 公共计算源码。

### 3. 四套并行台账彼此脱节
| 台账/归档系统 | 路径 | 覆盖时间止点 | 实际问题 |
|---|---|---|---|
| 旧手工策略台账 | `e08_backtest/runs/RUN_REGISTRY.md` | 2026-12-03 | 停更，仅覆盖旧手工策略 |
| Kaggle 序列台账 | `quant_lib/self_learner/kaggle_seq/RUN_REGISTRY.jsonl` | 2026-12-12 | 停更，仅覆盖早期序列跑批 |
| 演变试次账本 | `runs/evolution_ledger.jsonl`（345 行） | 2026-12-18（`trial_id=436` `P55`） | 仅记正式科学/归档试次，不含 D1.2.1 工程/预注册卡 |
| EV37 主档案 DAG | `work/evo_pkg13_ev37_master_archive_v1/evidence/dependency_dag.json` | 2026-12-18（31 节点 82 边） | 与 `research_audit/` 脱节，不含 `CAL/V43/W20/W23` |
| 旁路研究审计索引 | `research_audit/records/`（7 条） | 2026-12-17（`EV00.rev2`） | 覆盖极窄、replay 10/11 为 `UNKNOWN` |

### 4. `work/` 下 29 个主线施工目录留痕与 Git 追踪矩阵
（排除 `claude-code-install`、`hsl_synthetic_demo`、`dual_route_review` 3 个非主线目录；列含义：`all`=总文件数，`git`=已入 Git 数，`D`=含 `DELIVERY.json`，`M`=含 `ARTIFACT_MANIFEST*`，`R`=含 `REPORT/SUMMARY/CLOSE`，`V`=含 `INDEPENDENT_REVIEW*`，`C`=含 `commands*`，`audit`=已入 `research_audit/records/`）

| 施工目录 | all | git | D/M/R/V/C | audit | 仅本地未入 Git 的主要内容 |
|---|---:|---:|---|---|---|
| `dual_route_sandbox_v1` | 45 | 45 | 0/1/1/0/1 | 是 (`E00`) | 无 |
| `e01_data_bridge_v1` | 141 | 128 | 0/1/1/0/1 | 是 (`E01`, `E01.s2.v1`) | `d_only_cache/*.npz` |
| `e02_atr60_denom_v1` | 110 | 91 | 0/1/1*/0/1* | 是 (`E02`) | `d_only_local`, 部分缓存/测试产物 |
| `e03_world_first_passage_v1` | 87 | 68 | 0/1/1*/0/1* | 是 (`E03`) | `d_only_local`, 部分缓存/测试产物 |
| `evo_ev00_sandbox_v1` | 162 | 162 | 0/0/1/0/1 | 是 (`EV00.v1`) | 无 |
| `evo_ev00_sandbox_v2` | 71 | 71 | 0/0/1/0/1 | 是 (`EV00.rev2`) | 无 |
| `evo_ev01_01b_pilot_v1` | 36 | 35 | 0/1/1/1/1 | 否 | `d_only_local` |
| `evo_ev01_01c_d10_v1` | 36 | 35 | 0/1/1/1/1 | 否 | `d_only_local` |
| `evo_ev02_02a_core_v2_v1` | 43 | 43 | 0/1/1/1/1 | 否 | 无 |
| `evo_ev02_core_v2_isolation_v1` | 47 | 47 | 0/1/1/1/1 | 否 | 无 |
| `evo_ev03_02b_fill_bridge_v1` | 40 | 39 | 0/1/1/1/1 | 否 | `d_only_local` |
| `evo_ev03_fill_bridge_v1` | 46 | 45 | 0/1/1/1/1 | 否 | `d_only_local` |
| `evo_u20_mother_baseline_v1` | 61 | 55 | 0/1/1/1/1 | 否 | `d_only_local`, 部分 `src` 缓存 |
| `evo_pkg03_ev10_11_12_v1` | 74 | 71 | 0/1/1/1/1 | 否 | `d_only_local` |
| `evo_pkg04_ev16_shock_v1` | 63 | 60 | 0/1/1/1/1 | 否 | `d_only_local` |
| `evo_pkg05_ev14_ev13_v1` | 67 | 64 | 0/1/1/1/1 | 否 | `d_only_local` |
| `evo_pkg06_ev21_exit_v1` | 63 | 57 | 0/1/1/1/1 | 否 | `d_only_local` |
| `evo_pkg07_ev30_capabilities_v1` | 51 | 51 | 0/1/1/1/1 | 否 | 无 |
| `evo_x20_handoff_bridge_v1` | 61 | 58 | 0/1/1/1/1 | 否 | `d_only_local` |
| `evo_pkg13_ev37_master_archive_v1` | 50 | 50 | 0/1/1/1/1 | 否 | 无 |
| `evo_p55_rc2p1_early_closure_v1` | 50 | 50 | 0/1/1/1/1 | 否 | 无 |
| `evo_cal_rev1_v1` | 83 | 21 | 1/1/1/1/1 | 否 | `.gitignore` 11 类协议/账本 + `private_local` |
| `evo_cal_rev1_v2` | 134 | 22 | 1/1/1/1/1 | 否 | `.gitignore` 11 类协议/账本 + `private_local` |
| `evo_cal_rev1_v3` | 141 | 22 | 1/1/1/1/1 | 否 | `.gitignore` 11 类协议/账本 + `private_local` |
| `evo_v43_rev1_v1` | 37 | 21 | 1/1/1/1/1 | 否 | `.gitignore` 11 类协议/账本 + `private_local` |
| `evo_w20_first_pinch_v1` | 50 | 0 | 1/1/1/1/1 | 否 | **整目录未进 Git** |
| `evo_w20_first_pinch_v2` | 56 | 23 | 1/1/1/1/1 | 否 | `.gitignore` 11 类协议/账本 + `private_local` |
| `evo_w23_census_v1` | 46 | 31 | 1/1/1/1/1 | 否 | `.gitignore` 11 类协议/账本 + `private_local` |
| `evo_w23_p0_pregate_v1` | 46 | 30 | 1/1/1/1/1 | 否 | `.gitignore` 11 类协议/账本 + `private_local` |

> 注：`e02` / `e03` 目录内报告与命令按 `REPORT_STEP3.md` / `PROTOCOL_STEP3.json` 等分段命名。

### 5. 本地孤岛与未提交漂移风险
- `.gitignore` 第 82–148 行屏蔽了 `evo_cal_rev1_*`、`evo_v43_rev1_*`、`evo_w20_*`、`evo_h20_*`、`evo_w23_*`、`evo_ev10r_*` 下的 11 个关键文件：`ATTEMPT_LEDGER.jsonl`、`AUTHORIZATION.md`、`PROTOCOL.json`、`INPUT_MANIFEST.json`、`PROTECTED_BEFORE.json`、`PROTECTED_AFTER.json`、`PROTECTED_RECONCILE.json`、`BUDGET.json`、`EXPOSURE.json`、`FOLD_PROOF.json`、`INCIDENT.md`。这些文件在本机有留存，但不在 Git 远端。
- 当前工作区另有未提交目录与设计文档：`work/evo_w20_first_pinch_v1/`、`handoff/lifecycle_to_batch5_20261216/LIFECYCLE_DISCOVERY_L.md` 等。

---

## 三、对你拟定提示词的逐项评估

### 有效之处
1. 5 条检查主线直击量化研究审计要害：公共计算系统性错误、编码/泄漏/统计偏差、实验设计与研究问题失配、潜在有效方向误杀、下游传导影响。
2. 明确了只读审计边界：禁改历史结果、禁消耗闭卷数据、禁启动新实验。

### 直接使用会踩的 5 个硬伤
1. **入口过窄，会漏掉 2026-12-17 后的全部新主线与旧主线**：仅指定读 `research_audit/README.md`、`knowledge/RESEARCH_AUDIT.md`、`research_audit/NEW_MODEL_REVIEW.md`，而该旁路只有 7 条旧记录，不含 `EV01`–`W23-P0`、`WO-01`–`WO-04`、Kaggle 线、`quant_lib/` 公共底座与 `handoff/` 蓝图。
2. **与 `NEW_MODEL_REVIEW.md` 存在权限冲突**：`NEW_MODEL_REVIEW.md` 规定“无代码执行许可时只核可见文本（`DOCUMENT_ONLY`），不执行归档内命令”；`RESEARCH_AUDIT.md` 禁止“导入项目代码或执行被记录的命令”。若你的提示词不显式授权“允许阅读 `quant_lib/` 和 `work/*/src/` 源码，并允许在不接触真实行情/闭卷数据的前提下，在独立临时脚本中用纯数学/合成小反例验证公式与统计代码”，新模型会被旧规范绑手绑脚，无法真正完成你的第 1、2 项检查。
3. **未明示本机 vs 云端（Git）可见边界与数据禁区**：未告知新模型 `market-data/` 中 `2024`（`A24`）、`OOT_2025`、`Vault_2026` 和 `strategy-research-v2/` 的禁读边界，也未说明本机 `.gitignore` 里的 `PROTOCOL.json`/`EXPOSURE.json` 等文件可只读核查。
4. **未给出分阶段地图，容易在几百个旧回测文件里耗光上下文**：未区分“公共核心代码 + 最新 LC5/D1.2/D1.2.1 主线 + 关键负结果/淘汰节点”与早期归档实验的优先级。
5. **缺少“先盲推反例、再看结论”与“实证 Bug vs 设计偏好分离”的交付标准**：未要求新模型把“已证实代码/数学/统计错误”与“只是替代设计建议”严格分开，否则新模型容易凭主观重构冲动把整个项目全盘否定。

---

## 四、可直接复制给未来新大模型的升级版提示词（v2）

```text
请进入 S_Research 项目，以独立研究审计员身份进行只读全链审计。

【一、先读入口与真实地图（不要只看 research_audit/）】
1. 宪法与状态：AGENTS.md、NOW.md、knowledge/KNOWN_FACTS.md、knowledge/DECISIONS_ACTIVE.md、knowledge/CORE_V1_SPEC.md
2. 审计框架：research_audit/README.md、knowledge/RESEARCH_AUDIT.md、research_audit/NEW_MODEL_REVIEW.md
   （注意：research_audit/records/ 仅登记至 2026-12-17 的 7 条旧单，不能代表全项目。）
3. 实际全链主线：
   - 蓝图与裁决：handoff/README.md 与 handoff/lifecycle_to_batch5_20261216/ 下的 RC2.1、D1.2、D1.2.1、Rev1.1、ME v1
   - 历史试次与依赖图：runs/evolution_ledger.jsonl、work/evo_pkg13_ev37_master_archive_v1/（31 节点 DAG）与 work/evo_p55_rc2p1_early_closure_v1/
   - 最新工程与预注册链：work/ 下的 evo_ev01* 到 evo_w23_p0_pregate_v1/（含 DELIVERY.json、SCOPE.json、src/、REPORT.md、INDEPENDENT_REVIEW_LOCAL.md，以及本机存在但被 .gitignore 排除的 PROTOCOL/EXPOSURE/FOLD_PROOF/INPUT_MANIFEST/ATTEMPT_LEDGER 等元数据）
   - 公共底座与早期淘汰线：quant_lib/ 公共模块、WO-01~WO-04、Stop-INC01、Stop-R2P1

【二、严格只读与隔离边界】
- 允许：只读核查全部源码、配置、文档、清单、结果 JSON 和本机协议元数据；允许在不读取任何真实行情和手绘库的前提下，用纯数学推导或独立合成最小反例（不导入/不篡改项目文件）验证公式、时钟、统计检定或边界逻辑。
- 严禁：修改任何项目文件或历史结果；执行归档内历史训练/回测脚本；读取或消耗任何锁定/闭卷数据（2024 A24、OOT_2025、Vault_2026、未授权真实行情 parquet/npz、strategy-research-v2/ 手绘库）；启动新实验或签发施工。
- 若你所在环境看不到本机被 .gitignore 忽略的文件，必须逐项列出“缺失未审清单”，严禁臆测补全。

【三、反偏误纪律与 5 项重点审计】
在阅读每个环节的作者结论和红队评语前，先根据原方案和源码写下你的独立预期与可能失效点；若已读过结论，诚实标明已暴露。重点审查：
1. 公共计算与底座是否存在系统性错误（前视/发布时钟对齐、ATR 与无量纲化分母、成本/滑点、换月与休市跳空、成交顺序、折隔离与样本权重、独立事件去重）。
2. 历史关键实验（含早期 WO/Kaggle 线与 LC5/D1.2/D1.2.1 各环节）是否存在编码错误、数据/信息泄漏、样本污染或统计口径偏差（筛选校正、有效样本量、功效估算）。
3. 当初的实验设计与题面建模是否真正回答了“扣真实成本后账户长期净盈利”的核心研究问题，还是存在代理目标失配、局部最优陷阱或过度约束。
4. 是否有潜在有效的研究方向、周期、机制或样本结构被错误淘汰（严格区分：真实证伪 REFUTED / 功效不足 UNDERPOWERED / 工程或实现失误 / 设计失配，无证据时不得把旧失败简单归因于旧模型能力）。
5. 若发现上游错误或设计失配，手工追踪其完整下游影响链（不限于 research_audit 已登记的 7 个节点），标明哪些结论仍有效、哪些须隔离、哪些值得另立新版重验。

【四、强制输出格式】
将完整审计报告输出为结构化清单，并严格把结论分成三类（禁止混写）：
- A 类（实证缺陷）：给出精确文件路径/行号、最小反例或数学证明、影响链与最小复验范围。
- B 类（设计失配/潜在误杀）：给出原假设 vs 替代建模、为何原设计未回答核心问题、最小低成本证伪方案（不得消耗闭卷区）。
- C 类（证据缺失/无法核实）：标明 UNKNOWN 与缺失文件路径。
最后按“影响面 × 确定性”排序给出 Top 5 优先行动建议，不做任何修改动作，等待我拍板。
```

---

## 五、后续修补建议（未执行，待拍板）

1. **是否打通 `research_audit/` 与现行 `D1.2.1` 交付包**：扩展 `audit.py` 白名单支持 `DELIVERY.json`/`SCOPE.json`/`evidence/summary.json`/`EV37_SUMMARY.md`，并把 `EV01`–`W23-P0` 的 23 个目录批量补登进 `research_audit/records/`，补齐 `replay` 环境与依赖锁，使 `impact` 命令真正覆盖全链。
2. **是否治理本地孤岛备份**：决定对 `.gitignore` 排除的 11 类 D1.2.1 协议/暴露文件和未追踪的 `work/evo_w20_first_pinch_v1/` 做离线加密归档或白名单入库（不碰隐私明文与行情）。
3. **是否消除规则冲突**：明确 `AGENTS.md` 第 9 条与 `research_audit/ADDENDUM_RESEARCH_AUDIT_V1.md` 之间“条文已合入但合同未切换”的矛盾状态。

---

## 六、选项 1 执行结果闭环（2026-12-20 已落地，待 `W23-P1` 封板后提交推送）

1. **工具与单测升级**：
   - `research_audit/audit.py`：扩展 `document()` 白名单支持 D1.2.1 交付清单（`DELIVERY.json`、`SCOPE.json`、`REDTEAM_PRIOR_SEAL.json`、`*_SUMMARY.md`、`evidence/*.json`）及公共核心源码（`quant_lib/` 非 `backtests/` 与 `e08_backtest/core_v1/`）；硬拦截 `private_local`/`d_only_local`/`d_only_cache`/`tmp`、原始行情与二进制后缀、手绘库和 `runs/`；`register` 支持带 `.` 的记录 ID 文件名。
   - `research_audit/test_audit.py`：新增 `test_v2_whitelist` 与扩充禁区拦截用例，6/6 通过。
2. **23 个主线目录补登与复跑元数据补全**：
   - 经官方 `audit.py register` 拓扑补登 `EV01.01b` 至 `W23-P0` 共 23 条（总计 30 条）；全部证据 100% 为 `git ls-files` 已追踪公开白名单文件；`W20.v1`（`LOCAL_ONLY / REVISE_LOCAL` 未入库）通过 `W20-REV1` 公开交付记录锚定并诚实披露本机哈希。
   - 原 v1 7 条记录（`E00`–`EV00.rev2`）与 `BASELINE.sha256` 字节零改动。
   - `inventory` 统计：总计 30 条；新增 23 条中 8 条 `0` 个 `UNKNOWN`、15 条仅 `dependencies_lock` 诚实标 `UNKNOWN`（当年未存独立 `pip freeze` 锁文件，拒绝拿当前环境冒充）；原 v1 7 条维持原样不动。
3. **影响链实测可用性**：
   - `impact E01` -> 追踪 `26` 个节点；`impact d10_clock_bridge@df29943b` -> `22` 个节点；`impact core_v2@2.0.0` -> `19` 个节点；`impact cal_v2_tool@af9fe598` -> `5` 个节点；`negative` -> `19` 条负结果/替代/容量受限记录。
4. **文档与基线封存**：
   - 升级 `research_audit/NEW_MODEL_REVIEW.md` 为全链指令 v2；同步 `research_audit/README.md` 与 `knowledge/RESEARCH_AUDIT.md`；新建 `research_audit/BASELINE_V2.md` 与 `research_audit/BASELINE_V2.sha256`（41/41 `OK`）。
5. **在途并发保护（重要）**：
   - 校验末尾检测到工作区出现未入库的 `work/evo_w23_p1_calibration_v1/`（在途施工中）。为避免提前 `git commit / git push` 引起 `W23-P1` 父提交锚点 `b35dcf2d` 漂移（`HEAD drift` 阻断），本批改动暂保留在本地工作区，**未执行提交推送**；待 `W23-P1` 封板后再单独提交本批文件（并顺带补登 `W23-P1`）。

6. **后续防断更固化（2026-12-20 选项 1 追补）**：
   - `research_audit/NEW_MODEL_REVIEW.md` 已将固定节点数“30 条 / W23-P0”改为动态自检口径（以 `audit.py inventory`、`NOW.md` 与 `work/` 实际目录为准），模板本身长期免维护。
   - `AGENTS.md` 第 37 行收工条款已追加“正式单卡封板归档同步登记 `research_audit/` 并跑 `audit.py check`”（总行数维持 43 行，远低于 55 行上限），且核验在途 `W23-P1` 的 `PROTECTED_BEFORE.json` 未锁定 `AGENTS.md` 或 `research_audit/`，无冲突；`BASELINE_V2.sha256` 已同步刷新并通过校验。

7. **`W23-P1` 补登与统一提交推送（2026-12-20）**：
   - `W23-P1`（交付 `82754fb3`，治理签收 `b3b9f8e0`）已封板，随即补登 `research_audit/records/W23-P1.json`（全链总计 31 条：原 v1 7 条字节不变 + v2 新增 24 条），刷新 `research_audit/BASELINE_V2.sha256`（42/42 `OK`）并通过全套校验后单独提交推送至 `origin/codex/stop-r2p1-closure-archive`。
