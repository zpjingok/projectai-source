# AUDIT-00 ｜ 历史研究复验入口（v2 · 2026-12-20）

本地元数据审计工具 v2。单一来源为 `records/` 中每个版本的 JSON（现有 `31` 条：v1 原始 `7` 条 `E00`–`EV00.rev2` 字节零改动保留 + v2 补登 `24` 条 `EV01.01b`–`W23-P1`）。依赖图、负结果和复跑缺口均实时计算，无后台任务、Git 钩子、联网、外部依赖或自动复跑。

[规范](../knowledge/RESEARCH_AUDIT.md) · [蓝图增补](ADDENDUM_RESEARCH_AUDIT_V1.md) · [新模型复验指令 v2](NEW_MODEL_REVIEW.md) · [记录模板](template.json) · [v1 历史基线](BASELINE.md) · [v2 全链基线](BASELINE_V2.md)

在 `S_Research` 根目录用 Python 3.9+ 执行。下列命令均只读，`check` 校验全部已登记的 Git 公开脱敏白名单文档：

~~~sh
python3 -B research_audit/audit.py inventory
python3 -B research_audit/audit.py check
python3 -B research_audit/audit.py graph
python3 -B research_audit/audit.py impact E01
python3 -B research_audit/audit.py impact core_v2@2.0.0
python3 -B research_audit/audit.py impact cal_v2_tool@af9fe598
python3 -B research_audit/audit.py negative
shasum -a 256 -c research_audit/BASELINE_V2.sha256
~~~

`impact` 支持节点 ID、共享组件 `name@version` 及 `sha256:<摘要>`，输出包含起点在内的候选复查集和各自一条最短路径；`graph` 保留所有边及依赖理由；未知起点报错，空结果不能证明无影响。`check` 对内容漂移或失踪返回 `2`，格式、循环、悬空引用等错误非零退出。`inventory` 列出各条 `replay` 中以 `UNKNOWN` 开头的缺口栏位，不给科学通过票。

## v2 白名单与隔离边界

`audit.py` 的 `document()` 函数放行下列公开脱敏路径与公共核心源码，并硬拦截私有本地目录（`private_local`、`d_only_local`、`d_only_cache`、`tmp`）、原始行情/二进制后缀（`.parquet`、`.npz`、`.pkl`、`.zip`、`.gz`、`.csv` 等）、手绘库（`strategy-research-v2/`）及主账本（`runs/`）：

- `work/`：规范治理与交付文档（含 `DELIVERY.json`、`SCOPE.json`、`REDTEAM_PRIOR_SEAL.json`、`PROTOCOL/INPUT_MANIFEST/ARTIFACT_MANIFEST/EXPOSURE/FOLD_PROOF/BUDGET/PROTECTED_*.json`、`*_SUMMARY.md`、`REPORT*.md`、`INDEPENDENT_REVIEW*.md`、`commands*.txt`）及 `work/<dir>/evidence/*.json` 脱敏摘要。
- `handoff/`、`shotcut/conversations/`、`knowledge/`：授权蓝图、会审、收口与纪要 `.md`。
- `quant_lib/`（排除 `backtests/`）与 `e08_backtest/core_v1/`：公共核心源码（`.py`/`.md`/`.json` 及 `FROZEN.sha256`）。
- 登记硬约束：新增记录的 `evidence` 仅允许纳入 Git 已追踪公开白名单文件，确保云端干净克隆后 `audit.py check` 100% 通过；被 `.gitignore` 排除的本机协议元数据与未发布草稿仅在 `replay`/`rationale`/`review` 中标注定位与摘要。

## 仅获新增索引授权时

复制 `template.json` 至本目录新的 `ID.json`（支持字母、数字、`_`、`-`、`.`），按规范填写全部字段并确保 `evidence` 全为已追踪白名单文件，单写者串行登记后删除临时输入文件：

~~~sh
python3 -B research_audit/audit.py register research_audit/ID.json
python3 -B research_audit/audit.py check
~~~

`register` 只新建 `records/ID.json`，不可覆盖已有 ID，未登记上游不能引用。测试命令为 `python3 -B research_audit/test_audit.py -v`（仅用目录内短暂合成夹具，不触碰真实记录）。原 v1 基线指纹 `BASELINE.sha256` 原样封存不回写，v2 全量指纹另存于 `BASELINE_V2.sha256`。
