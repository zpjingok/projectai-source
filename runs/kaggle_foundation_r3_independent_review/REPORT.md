# Foundation r3 amendment 独立复验报告

结论：**CONDITIONAL PASS**

三件事分开判：
1. **保存 OOF 唯一主参照 + 20000 共享抽样 + Holm 主门禁修复：PASS。** v2 复验的 P2 条件已满足。
2. **max-T 实现：PASS**（独立实现逐值复现、冻结模拟精确复现）。
3. **max-T 经验 FWER<=5% 条件：未满足（CONDITION_NOT_MET 声明属实）。** 12/200=6% 是真实结果；但统计上与真实 FWER=5% 完全相容（见第 4 节），无实现缺陷证据。max-T 只作诊断、Holm 仍是唯一晋升判定，因此该未满足项不阻塞主门禁；它只阻塞"将来把 max-T 升为判定门禁"这件事，届时需新 amendment + 更大预注册模拟。

复验方法：只读核对 + 自有实现独立重算（review_r3.py），未运行任何 freeze/benchmark/p4/verify/report/finalize 写入入口，未 B0 复拟合、未训练、未读 2025/2026、未 Git、未连接 Kaggle。唯一写入本目录。

## 1. B0 唯一主参照：PASS

- references/ 18 个文件（3 模型 × pooled+2020–2024）实际 SHA256 与冻结 PROTOCOL.b0_reference 逐一一致；与旧 v2 B0_OOF.parquet 按 model/fold 筛选后，event_index/event_id/wave_id/fold/label/probability 逐列逐行完全一致（顺序含在内），行数 pooled 5457、逐折 983/1104/1093/1156/1121。
- 主参照 pooled AUC 独立重算 0.513990036，与声明一致。
- assert_primary_reference 接受钉死参照、拒绝概率改动 0.01 的替代参照（报错信息明确"no refitted replacement"）；gate.evaluate_family 内部只 load_reference() 钉死参照，无外部参照入参。复拟合备查规格（原布局、tol1e-4、0.002 工程容差、不得替换）在协议 b0_refit_audit_only 中，未执行复拟合。

## 2. 协议 diff：PASS

- r3 PROTOCOL.json SHA256 e97138d6…、MD 400dfa9b… 与 FREEZE.json、handoff 副本一致；父哈希 4ae46b66… 与 r2 实际文件一致；r1 哈希 396d9e8e… 未回改。
- 相对 r2 的递归逐字段 diff 只有 8 个顶层路径：/version、/revision_from_v1、/amendment、/b0_reference、/b0_refit_audit_only、/bootstrap/draws（2000→20000）、/diagnostic_maxT、/P4_contract。全部在允许清单内。
- 主指标、minimum_increment 0.02、CI 下界>0、Holm alpha 0.05、family_size 90、primary_family 90 项逐项不变、bootstrap seed 20261213/分层 wave 单位/中心化 p 定义不变、2024_status 已查看不变、样本门槛与既有超参未出现在 diff 中。
- 证据边界：冻结时间为本地记录，无外部时间戳；哈希链（r1→r2→r3 父哈希）内部一致。

## 3. 统计实现与耗时：PASS

- 向量化加权 AUC 与 sklearn sample_weight 在重 ties、随机整数权重下最大差 1.1e-16。
- 1000 合成事件 benchmark 按原构造独立复现：抽样矩阵哈希与 BENCHMARK.json 一致，observed/Holm/max-T 与交付值差均为 0；实测矩阵生成 0.44s、共享引擎 9.43s（交付 0.44/9.62s，同量级）。口径为 1000 合成事件、61 预测、90 比较、20000 抽样，**不是 5457 真实行预算**，交付已如实标注。
- p 下限 1/20001=4.9998e-05，Holm90 下限 90/20001=0.0044998，算术正确；1 次超额时 Holm 最小值 0.0090，分辨率地板问题已消除。
- 家族固定 90、缺失比较 p=1、晋升只由 Holm（summarize 的 promotable 只用 Holm p；gate 覆盖缺失项 p=1 且 promotable=False）。小注：缺失比较在 max-T 计算中以零效应占位（centered T*=0），对低排名假设的 remaining-max 有保守方向影响；max-T 仅诊断，不影响判定，记录备查。

## 4. max-T FWER 判断：实现无缺陷，条件字面未满足，证据不足以断言超标

独立复现（同冻结构造、同种子，属复现验证而非追加模拟）：
- 抽样矩阵哈希与 MAXT_VALIDATION.json 一致；Holm 0/200、max-T 12/200，与交付精确相同。
- 自有 Romano-Wolf stepdown 实现（固定 bootstrap-SD 学生化、Tobs 降序、remaining centered max、单调化）与交付实现在随机矩阵上差为 0，在 200 次冻结模拟上拒绝计数同为 12。实现与选定定义一致，无实现缺陷证据。

统计判断：
- 若真实 FWER 恰为 5%，200 次中出现 >=12 次拒绝的概率为 0.300；Wilson 95% 区间 [3.47%,10.19%] 包含 5%。6% 与受控完全相容，也与轻度超标（如 7–8%）相容——200 次模拟的分辨力就到这里。交付标 CONDITION_NOT_MET 是诚实的字面判定（经验值 >5%），不能反读为"已证明超标"，也不能读为"已证明受控"。
- 方法近似边界真实存在：固定 SD 学生化（非双层 bootstrap 重学生化）是一阶近似；构造中 n=200、50 个 wave 组、每折 10 组，小样本下 bootstrap-t 近似偏反保守是已知现象。真实候选场景 n=5457、wave 组数大得多，近似质量不同，不能把本构造的 6% 外推为真实 FWER，也不能外推为安全。
- Holm 0/200 不构成对照基准：90 假设实为 3 种 score pair 各重复 30 次，Holm 按 90 校正而有效独立检验约 3 个，极端保守（真实 FWER=5% 时 0/200 概率仅 3.5e-05）。两门禁在本构造下的差距主要来自重复结构，不是 max-T 失控的证据。

处置建议（只提出，不实施）：max-T 维持诊断定位即可，不阻塞候选训练与 Holm 判定。若将来要升为判定门禁，需新 amendment 预注册更大规模全零模拟（分辨 5% vs 6.5% 约需 2000+ 次）且构造应贴近真实 n/wave 规模，并只对新一批候选生效。不得换种子/追加模拟追逐 <=5%。

## 5. P4 与保全：PASS

- paired_delta_auc 对顺序错位、标签不一致、单类均明确 ValueError；aggregate_seeds 拒绝同 event 跨 fold；price/ATR 约 2e9 被 numerical_domain 拒绝；event_library_features 中 end==262 事件为 0（总行 10969），264 历史界修正不影响既有计数/指标。事件 TR0 与冻结特征库 TR0 在 EVENT_SCHEMA/协议中分别声明。
- 测试重跑：原 29 + 新增 20 = 49/49 通过（tests_rerun.log）。49 项是实现/拒绝路径测试，不替代第 4 节统计判断。
- 账本：本地 338–345 连续唯一、与全局 213 条逐条镜像且为全局尾部。注：验收时为 338–344，345 为验收后另一授权事项（WO-04 审计门禁修复的保护快照刷新，账本内有授权记录），非本轮交付回改。
- 保全：PROTECTED_BEFORE 当前 170 文件（验收时 169，345 号刷新后口径）独立重算哈希 0 变化；复验前后对交付/历史/源码/全局账本共 172 文件哈希快照，复验期间 0 变化。

## 未执行项与残余风险

- 未执行：B0 复拟合、候选训练、GPU/Kaggle、2025/2026 读取、迁移检验、5457 真实行规模的门禁耗时实测（候选训练前建议补测一次真实规模耗时，纯工程预算问题）。
- 残余风险：wave 分组仍是依赖保守代理非独立性证明；resolved-only 条件 AUC 需报覆盖率；max-T 在真实规模下的 FWER 未知（诊断定位下可接受）；协议冻结时间无外部时间戳；缺失比较零效应占位对 max-T 诊断值的保守影响（见第 3 节小注）。
- 本复验通过不构成 GPU 训练或上传批准。是否进入 Kaggle smoke/候选训练由用户另行决定。
