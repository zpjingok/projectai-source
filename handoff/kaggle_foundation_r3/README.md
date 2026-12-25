# Foundation r3 amendment — 底座正式闭环，Holm主门禁复验PASS

本轮只处理Foundation v2复验P2/P3/P4，不复拟合B0、不训练任何候选。当前冻结协议为本目录PROTOCOL.json/md，FREEZE.json保存实际哈希/时间和r2父哈希，DIFF.json逐字段列出允许变更。旧v1/v2及r1/r2原样保留。

## 当前状态：独立复验闭环

ZPJ确认底座正式闭环。[r3独立复验报告](../../runs/kaggle_foundation_r3_independent_review/REPORT.md)总结论CONDITIONAL PASS，三件事分别成立：

1. 保存OOF唯一主参照+20000共享抽样+Holm主修复：PASS，v2的P2条件满足。
2. max-T实现：PASS，无实现缺陷证据。
3. max-T经验FWER<=5%：仍未满足；不阻塞Holm主门禁，只限制未来把max-T升为判定门禁。max-T继续只记录。

200次模拟12次拒绝的6%与真实FWER=5%相容：在5%下出现至少12次的概率约0.30；现有模拟不能证明受控或超标，也不能外推到5457行规模。该判断依据独立复验，不把实现测试通过替代统计结论。下文保留交付时的事实与未满足标记。

候选训练前唯一剩余工程待办：在5457真实OOF行规模补测90比较×20000抽样的门禁耗时；不重拟合B0、不生成或使用真实候选结果，不改变门禁。本次状态同步未执行该benchmark。若执行，另建结果目录并按授权记录。

GPU继续暂停；独立复验不是GPU训练、Kaggle连接或上传批准。r1/r2/r3冻结协议、保存OOF和已有运行结果均不改。当前复验还确认345号记录属于另一授权的WO-04保护快照刷新，不是本r3施工回改；复验范围保护集170文件无变化。

## 当前结论先说清

B0保存OOF唯一参照、20000共享抽样、Holm主门禁、max-T诊断代码和P4拒绝路径均已实现。原29+新增20项实现测试通过。但冻结的全零效应试验里max-T为12/200=6%，高于工单要求的经验5%；95% Wilson区间约3.47%–10.19%包含5%。因此不能声称已验证其FWER<=5%，也不能仅凭该有限样本断言真实FWER超标。该条单列CONDITION_NOT_MET，不藏进“全部测试通过”。没有改种子、重选定义或更换门禁凑通过。

Holm在同一全零构造为0/200，仍是唯一晋升判定。max-T只记录，不影响本批候选晋升/淘汰；任何未来切换必须新amendment、只适用于新一批候选。当前无真实候选结果。

完整数字在 [ACCEPTANCE.md](ACCEPTANCE.md)，Muse复验提示词在 [MUSE_REVIEW_PROMPT.md](MUSE_REVIEW_PROMPT.md)。

## P2：唯一主参照

`runs/kaggle_foundation_r3/references/18D_84D_pooled.parquet` 以及同前缀2020–2024逐折文件是主参照；实际SHA256全部嵌入冻结PROTOCOL.b0_reference。18D、84D的六个文件/模型同样钉哈希，属于次级参照。概率从已有v2 B0_OOF.parquet按原值筛出，未重新预测、未拟合。r3 load_reference验证哈希，assert_primary_reference拒绝概率不同的替代参照。

未来复拟合只作工程核对：x0..x101原布局/列顺序、原event_index行顺序、各purge后训练行拟合median imputer/StandardScaler、C1、lbfgs、tol1e-4、max_iter1000。布局/默认tol已知约0.001 AUC漂移，事先定工程对账绝对容差0.002；不能事后放宽或用复拟合分数替换保存OOF。该容差不是候选ΔAUC容差，候选一律与保存概率逐事件比较。

## P3：共享20000矩阵和诊断max-T

统计入口在新foundation_r3/statistics.py；真实未来候选入口为gate.evaluate_family，内部只加载钉死主参照，要求事件/标签/顺序/fold一致，固定90家族，缺失比较p1，样本门槛不变。90个比较共享同一20000抽样矩阵，同时算percentile95%CI、中心化单尾p、Holm和诊断max-T。缓存共享预测计划、分批向量化整数权重AUC；与旧实现和sklearn在同一抽样上核对。

max-T定义已先于合成结果冻结：固定bootstrap-SD学生化；观察T降序，剩余centeredT*最大值的右尾概率，stepdown单调化；零方差按协议显式处理，不做双层bootstrap。它是Romano-Wolf stepdown的本轮选定定义，不是事后选到更有利的版本。

实测主benchmark为1000个合成事件、61个不同预测（60候选+1公共参照）、90比较、20000次。不是5457真实OOF行规模的实测，不能把该时间当成完整真实管线预算。全零模拟为预先冻结的200次、每次200事件、3种相关比较重复构成90假设，不能外推为任意相关结构的FWER证明。

## P4

- 新metadata与测试将18D完整历史界修正为264棒/min end263；原cohort无end262，计数和B0指标不变。84D129棒不变。
- paired_delta_auc接收含event_id/label/fold/probability的两个表，要求长度、事件身份、标签、顺序和fold一致；缺失/重复/单类/非有限值明确ValueError，不返回NaN。
- aggregate_seeds拒绝同event_id跨fold，即使各fold种子齐全也拒绝。
- 新特征入口显式检查abs(price)/ATR14<=1e5；超过、或暖机后ATR0报错。这个工程域不是普遍尺度误差上界证明，仍需新cohort单独检验；原真实六序列通过，review尺度差<=2.4e-7不受影响。首13棒暖机仍用mask。
- 事件TR0=max(H0-L0,abs(H0-C0),abs(L0-C0))、prevC0=C0；冻结18D/84D库TR0=max(0,H0-L0)。后续TR都取range/前收差的最大值，分别写入新schema，不改旧定义。

## 输出与复现注意

新结果全部在runs/kaggle_foundation_r3/。BENCHMARK.json、MAXT_VALIDATION.json、STATISTICAL_ACCEPTANCE.json区分耗时、统计试验和验收；TESTS.json记录实现测试，PROTECTED_BEFORE/PRESERVATION记录保全。新ATTEMPT_LEDGER逐条镜像全局，ID连续。

源码新增于quant_lib/self_learner/kaggle_seq/foundation_r3/。使用.venv/bin/python + PYTHONDONTWRITEBYTECODE=1；不要调用旧verify/report/finalize写入入口。冻结和benchmark入口拒绝覆盖结果。测试仅运行TestCase，新日志只写新目录。当前验收后任何修复新版本，不覆盖。

本轮没有Kaggle连接/上传、GPU/云端训练、B0复拟合、候选训练、Git提交/推送、读2025+、新依赖、交易回测或修改WO04/现役model/core。2024已查看身份不变；未迁移或读五个留出正式品种。独立复验已完成，Holm主修复闭环；维持max-T诊断定位，不自行扩大/换种子模拟或改门禁。
