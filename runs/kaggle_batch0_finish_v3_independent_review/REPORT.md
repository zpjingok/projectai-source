# Kaggle Batch 0 finish v3 独立复验报告（P1/P2 修复，含 P3/P4/P5 收口）

日期：2026-12-12（Mac 本地执行；本报告只含汇总数字、测试结果、代码位置与对账结论，不含原始行情、张量内容、映射条目、种子/盐）

## 1. 总结论：PASS

P1、P2 真实修复，P3/P4/P5 收口完成。施工方全部关键声明经独立重算属实（42,732 根、11,053 根/14 文件、352,013,828 bytes、986,803 端点、36 项测试、938 个旧文件不变）。无阻塞项。

新候选包已达到“可等待 ZPJ 单独审批上传”的技术准备状态。**本结论不构成上传批准**；上传仍须 ZPJ 单独批准，且只能上传 `runs/kaggle_batch0_finish_v3/upload_candidate/`，绝不能上传整个 v3 运行目录（其中含本地敏感映射子目录）。

保留的证据边界（不阻塞本轮结论，见第 6 节）：相位证据限“工作台纯聚合函数、相同父日线输入下”，实际 UI 父源未验证；固定可用界不是实际数据接收时间测量；去标识+编号随机化不提供形式化隐私保证；core_v1 存量 4 项失败未清。

## 2. P1：available_at 修复

方法：不调用施工方 `conservative_available_at` 作判据。从每根棒 member_days 末日用日期序数独立计算“末成员交易日 + 1 天 00:00 上海墙上 epoch”，对 v3 全部 56 文件逐棒验证；并与 v2 逐文件逐字段逐棒对账；另以父日线 open_ts + 交易日历独立重构成员桶。

- 56/56 文件、42,732 根；available_at 与新定义逐棒相等 42,732/42,732，不符 0；类型 int64，56 文件全部单调不减，全部 ≥ close_ts。
- 早于末成员日 15:00：修复前 11,053 根 → 修复后 0 根。新界（次日 00:00）晚于末成员日全部夜盘/日盘结束。
- 受影响 14 文件、7 品种：INE.sc、SHFE.ag、SHFE.al、SHFE.au、SHFE.cu、SHFE.ni、SHFE.sn，与声明一致。available_at 改变恰 11,053 根。
- 与 v2 全字段对账：列名、dtype 56/56 一致；open_ts、close_ts、OHLC、eval_mask、member_days、member_day_ids、phase_anchor、phase_group_id、symbol、timeframe 差异全部为 0；仅 available_at 改变 11,053 根。每文件每字段差异计数保存在本目录 `p1_per_file_diffs.json`。
- 抽查：沪铜 2d 1,092 根 / 4d 545 根全部原提前、修复后提前 0，其余字段零差异；焦煤 2d 1,092 / 4d 546、菜油 2d 1,092 / 4d 545，成员日与声明一致、其余字段零差异、available_at 未变（原界已不早于新界的品种不改，符合预期）。
- 桶与相位：独立重构成员桶与 v3 member_days 56/56 文件一致；首尾不全桶 87 整桶丢弃、内部缺失桶 0；锚点分布 55 条默认 2015-01-05 + 焦煤 4d 2026-11-04，焦煤锚点在日历中且与首根成员日索引差 mod 4 = 0，历史定位语义不变。日历 2,916 天（2015-01-05 至 2026-12-31，2026 仅元数据）。
- 语义说明：这是保守固定界，不是对实际数据接收时间的测量；异常晚到/缺失数据仍需 ingestion-time gate（README:9、ACCEPTANCE:5 已披露）。

## 3. P2：编号、manifest 与内容等价

### 3.1 编号与顺序
- 实现：`finish_v3/build.py:24-25` 用 `secrets.SystemRandom` 打乱源条目、`secrets.token_hex(16)` 生成不透明 ID；`:47` manifest 顺序再次独立打乱；无源文件名哈希命名（build.py 中 hashlib 仅用于内容/文件 sha256）。种子/盐不持久化（build.py:48 注释与实现一致），候选与交接文档中无 seed/salt。
- 实测关联（本地映射就地核验，只报汇总）：文件名排序与源排序秩相关 -0.023033，manifest 顺序与源排序秩相关 0.015832，与声明一致，顺序不再复制源排序。279 个文件名全部符合 `tensor_[0-9a-f]{32}.npz` 且唯一。
- 敏感映射在候选包之外的 `private_local/` 子目录，目录权限 0700、文件 0600（只查未改）；v3 运行目录 `.gitignore` 为 `*`，映射不会进代码仓库。操作风险提示：批准上传时必须只选 upload_candidate 目录。

### 3.2 Manifest 暴露面
- 逐文件条目恰 {file, sha256}（279 条，文件集合与目录一致，sha256 不符 0）；逐文件周期/行数/端点数/stride 等指纹字段已移除。
- Manifest 文本中品种字符串命中 0、源路径命中 0、旧编号命中 0、无 seed/salt/绝对路径。
- 全局字段保留：status=PREPARED_NOT_APPROVED_NOT_UPLOADED、格式、训练界（2016-01-01 至 2021-12-31 上海墙上、严格端界）、六档窗口与全局计数、端点定义（序列内汇总、非独立事件）、相位定义（含新 available_at 与 UI 父源未验证）、遮盖策略版本、模型/损失边界、剩余可识别性披露、跳过总数 1、排除项说明。披露明确 NPZ 形状/端点数组/特征分布仍可概率性识别、无形式化隐私保证（README:19-21、ACCEPTANCE:35）。
- 低观察：manifest 的 mask_policy 仅为版本字符串 `ohlc_dependency_closure_v2`，依赖跨度表在代码（finish_v2/masking.py）中；Kaggle 侧训练代码须与该版本配套引用，不要只凭 manifest 复现遮盖。

### 3.3 内容等价与计数
- 候选目录恰 280 文件 = 279 NPZ + manifest.json，无其他文件。
- 每 NPZ 恰四键 features(float16)/valid_bits(uint8)/feature_count(int16)/window_ends(int32)，279/279；object/string 数组 0；features 全有限、最大绝对值 13.546875；window_ends 严格递增、≥63、<rows，异常文件 0。
- 内容哈希多重集（键+dtype+形状+字节，保留重数）v2=v3；NPZ 字节哈希多重集 v2=v3；两边内容与字节哈希均 279 个唯一值。张量数值集合未变。
- 字节：NPZ 合计 351,968,601（与 v2 相同）+ manifest 45,227 = 352,013,828；v2 总 352,092,222，差额 -78,394 全部来自 manifest（123,621 → 45,227），与声明一致。
- 端点总数 986,803；六档计数 64:986,803 / 128:975,762 / 200:963,571 / 256:954,256 / 300:947,036 / 384:933,744，逐 NPZ 独立重算与 manifest 一致。“唯一端点”为序列内端点汇总，非跨周期/品种独立事件。
- ≤2021：映射聚合核验 last_close_ts ≥ 2022 界者 0；多日训练切片 close_ts/available_at ≥ 2022 界行数均为 0。
- 跳过序列：独立重构 280 条候选源（8 周期×28 + 2d/4d×56），pre2022 行数 <64 者恰 1 条：4d、59 棒（全程 240 棒），结论不变（本目录 skipped_check.py/json）。

### 3.4 多日新源与 loader
- 映射聚合：55 条多日源全部指向 v3 aligned，指向 v2 aligned 者 0；源文件 sha256 不符 0。
- 55 条从 v3 aligned（close_ts<2022 界切片）重算 channels/validity/window_ends，与候选张量 features/valid_bits/ends 逐位一致 55/55/55。
- Loader：`finish_v3.candidate_dataset.training_view` 在禁止 pandas.read_parquet 的条件下仅凭候选 NPZ 读出 384×33 的 input/visible/target/target_mask，input 在不可见处置零；只应把 input+visible 喂模型，target/target_mask 仅作损失（candidate_dataset.py:3-6）。

## 4. P3/P4/P5 收口

- P3 完成：v3 README:3、ACCEPTANCE:12 与 v2 handoff 勘误（v2 README:1,9,25；v2 ACCEPTANCE:1,9,25）始终限定“工作台纯聚合函数、相同父日线输入下”，明确实际 UI archive+live 父源与默认日期过滤未验证；v2 available_at 作废、不可对齐（v3 README:7、ACCEPTANCE:5、handoff/README.md:1）。
- P4 完成：finish_v3/candidate_dataset.py:3-6 与 v3 README:27-30 明确 input+visible 进模型、target/target_mask 仅损失、target_mask 可随隐藏区有效性变化、约 2.9e-11 浮点容差非逐位恒等；该模块仅转发 finish_v2 实现（:8），遮盖 v2 数值语义未改。
- P5 完成：旧 train.py:1-5 deprecated 文档、:17-20 FutureWarning 指向 finish_v3.candidate_dataset.training_view；历史 masked_view 计算保留（:42）。本轮仅运行 --help（退出 0，警告如期出现，日志 legacy_help.log），未启动训练。

## 5. 测试与独立重算

先查测试源码无写文件副作用（grep 无 open/write/save/mkdir 等写操作），再以 .venv + PYTHONDONTWRITEBYTECODE=1 重跑 TestCase，未执行任何 build/phase/tensors/verify/report 写入入口：

| 测试组 | 运行 | 通过 | 失败 | 错误 | 跳过 |
|---|---:|---:|---:|---:|---:|
| finish_v2.test_finish | 13 | 13 | 0 | 0 | 0 |
| test_batch0 | 8 | 8 | 0 | 0 | 0 |
| finish_v3.test_repair | 15 | 15 | 0 | 0 | 0 |

日志在本目录 tests_*.log。区分证据等级：部分测试是读自报产物的自洽检查（如 test_repair 对 phase/candidate reconciliation 的断言）；本结论主要依据第 2/3 节独立重算（56 文件逐字段对账、成员桶重构、279 NPZ 全量扫描与多重集、55 条多日重算、280 源跳过重构、顺序秩相关），测试通过为辅助证据。

core_v1：未重跑。既有日志 runs/kaggle_batch0_20261212/core-tests.log 为 17 项 4 失败，保持独立列示，未标通过。

## 6. 问题表

无阻塞问题。保留项与低观察：

| # | 严重程度 | 位置 | 内容 | 影响 | 建议 |
|---|---|---|---|---|---|
| R1 | 证据边界 | v3 README:3 | 相位仅证明纯聚合函数、相同父日线输入下一致；实际 UI 父源/默认过滤未验证 | UI 实际显示相位未被本链路证明 | 表述保持限定；如需强证明另行授权 |
| R2 | 证据边界 | v3 README:9 | available_at 为保守固定界，非实际接收时间测量 | 异常晚到数据仍可能被误用 | 生产/实盘对齐另加 ingestion-time gate |
| R3 | 残余风险 | v3 README:21 | 形状/端点/特征指纹仍可概率性识别 | 去标识≠匿名 | 上传审批时按此口径决策 |
| R4 | 低（操作） | runs/kaggle_batch0_finish_v3/private_local/ | 敏感映射与候选同在 v3 运行目录（包外、0700/0600、gitignored） | 误传整个运行目录即泄漏映射 | 上传只选 upload_candidate/；审批清单写死目录 |
| R5 | 低（文档） | manifest mask_policy | 仅版本字符串，跨度表在代码中 | 只凭 manifest 无法复现遮盖 | Kaggle 代码引用 masking v2 版本与跨度表 |
| R6 | 低（存量） | core-tests.log | core_v1 17 项 4 失败未清 | 公共核心单测未过，与本轮无直接耦合 | 独立排期，继续列示 |

## 7. 未执行项

core_v1 重跑、正式神经网络训练、B0 重新拟合、交易回测、实际 UI 父源验证、Kaggle 上传、Git 提交/推送、依赖安装、配对冒烟重跑、GPU 测速。2024 未进入 B0 下游评价；未读取 2025+ 行情（仅日历/锚点元数据至 2026）。

## 8. 保护性核验

- 复验前后对四个受保护目录（kaggle_batch0_20261212: 575、finish_v2: 357、finish_v2_independent_review: 6、finish_v3: 352，共 1,290 文件）做清单+sha256 快照：前后完全相等，变更/新增/删除均为 0（snapshot_before/after.json、preservation_check.json）。
- 三个旧目录 938 文件与 v3 施工前 preserved_before.json 逐哈希相等，证明 B0 协议/事件表/4 个模型/指标（8 个 b0 文件）及旧结果自 v3 施工以来未改动；本轮未重拟合 B0。
- finish_v3 implementation.json 所列 9 个源码文件哈希与当前源码一致。
- 本次仅写入新目录 runs/kaggle_batch0_finish_v3_independent_review/（review.py、skipped_check.py、summary.json、p1_per_file_diffs.json、skipped_check.json、快照与保留性 JSON、测试日志、legacy_help.log、本 REPORT.md）。

## 9. 上传准备状态

达到“待 ZPJ 单独审批上传”的技术准备状态：P1/P2 已修复并独立验证，候选包内容与 v2 等价、编号随机化、manifest 暴露面收紧、剩余可识别性如实披露。独立复验通过不等于上传批准；是否上传、何时上传由 ZPJ 单独决定。批准时须确认只上传 upload_candidate/（279 NPZ + manifest，352,013,828 bytes），不含 private_local 映射。

## 10. 边界声明

没有上传 Kaggle、没有提交/推送 GitHub、没有读取 2025+ 行情、没有回传本地映射/原始 OHLC/张量内容/种子盐；所有计算在 Mac 就地完成，回传仅汇总数字与结论。没有修改源码、现役系统、已有结果；不进入 Batch 1，完成后停止等待 ZPJ 决定。
