# Muse 独立复验任务：Foundation r3 amendment

你是独立复验 Agent Muse。请通过已有、已授权的 Mac 本地连接执行复验，项目根目录：
`/Users/zpjing/Downloads/ProjectAI/S_Research`

本轮只复验，不施工、不修改交付物。先读适用 AGENTS.md、`runs/kaggle_foundation_v2_independent_review/REPORT.md`、`handoff/kaggle_foundation_r3/README.md` 与 `ACCEPTANCE.md`，再核对 r3 PROTOCOL.json/md、FREEZE.json、DIFF.json。所有行情/概率运算留在 Mac，只回传汇总数字、哈希和结论，不把原始行情、OOF概率数组或张量复制到云端。

## 硬边界

不连接/上传 Kaggle，不 GPU/云端训练，不候选训练、不复拟合 B0、不交易回测、不读2025/2026行情、不装依赖、不 Git提交/推送，不改 WO04/现役 model.py/core_v1。2024已查看身份不变，不做阈值/超参选择。

复验新建 `runs/kaggle_foundation_r3_independent_review/` 为唯一写入目录；若已存在，停止报告命名冲突。交付与历史目录前后做清单+哈希保全。不要运行任何现有 freeze/benchmark/p4/acceptance_checks/verify/report/finalize 写入入口；需要运行测试时先审查副作用，直接调用 TestCase，日志只写你的新目录。使用项目 `.venv/bin/python` 和 `PYTHONDONTWRITEBYTECODE=1`。

## 独立核对重点

1. **P2：保存OOF为唯一参照。** 对 r3 `references/` 的18个文件逐一核对哈希；与旧v2 `B0_OOF.parquet`按model/fold筛选后的值、ID、label、fold、顺序完全一致。主参照只取18D+84D保存pooled/逐折OOF；18D/84D为次级。确认load_reference和真实gate入口拒绝替代参照；核对未来复拟合备查规格与0.002 AUC工程容差（默认lbfgs/tol1e-4已知约0.001漂移），不能替换保存OOF。
2. **协议合法diff。** 相对r2只允许版本/修订元数据、OOF哈希与复拟合备查、bootstrap20000、诊断max-T、P4对应规格变化。主指标、0.02/CI>0/Holm<=.05、样本门槛、90家族、既有拟合超参、2024身份不变。核对r3实际哈希、冻结时间与账本、r1/r2原样保留；承认本地时间记录没有外部时间戳，不夸大证据。
3. **20000共享矩阵与Holm。** 独立核对分外折wave配对抽样、固定seed20261213、20,000次、CI/raw p/Holm/max-T共用同一矩阵；向量化AUC与旧weighted_auc/sklearn在同一权重上的数值一致。核对90家族、缺失p1、严格样本门槛，晋升只由Holm决定。复核p下限1/20001、Holm90下限90/20001；读取/独立测90比较耗时，注明1000合成事件口径，不能当成5457真实行完整预算。
4. **max-T是诊断，且有未满足条件。** 实现选定单侧Romano-Wolf stepdown、固定bootstrap-SD学生化、Tobs降序、centeredT*剩余最大值、累计最大p；零方差处理要明确。强效应和同矩阵重复验证独立核对，不把该构造下max-T<=Holm外推为一般定理。
   - 冻结全零构造：200次实验、每次200事件/5fold/4row-wave，3种相关score pair重复成90假设；data seed68031、bootstrap seed20261213、每次20000。
   - 交付结果：Holm0/200，max-T12/200=6%，Wilson95%约[3.47%,10.19%]包含5%。**交付明确把经验FWER<=5%标成CONDITION_NOT_MET，不能把实现测试PASS当成该条件PASS，也不能仅凭6%断言真实FWER必然超标。** 请独立复核实现与模拟，判断是否为实现缺陷、有限模拟证据不足或方法近似边界；不得换种子/定义、追加模拟直到满意、挑门禁或改交付物。
5. **P4。** 独立验证18D完整历史264/min end263的跳空反例，cohort无end262，计数与既有指标不变；配对event/label/顺序/fold不一致或单类明确ValueError；同event跨fold种子聚合拒绝；极端price/ATR约2e9明确拒绝，工程域<=1e5，原六序列不受影响；事件TR首棒与冻结特征库TR首棒分别声明，不改旧定义。
6. **测试、账本、保全。** 原29项+新增20项实际重跑；新ID连续唯一、全局只追加、本地逐行精确镜像。保护集169文件哈希前后不变。区分自报产物一致性与独立重算证据，不用“测试全绿”替代统计结论。

## 关键路径

- 新代码：`quant_lib/self_learner/kaggle_seq/foundation_r3/`
- 新产物：`runs/kaggle_foundation_r3/`
- 对账：`PINNED_REFERENCE_AUDIT.json`、`PROTOCOL_DIFF.json`、`BENCHMARK.json`、`MAXT_VALIDATION.json`、`STATISTICAL_ACCEPTANCE.json`、`P4_AUDIT.json`、`TESTS.json`、`PRESERVATION.json`、`LEDGER_AUDIT.json`
- 测试模块：`quant_lib.self_learner.kaggle_seq.foundation_v2.test_repair` 和 `quant_lib.self_learner.kaggle_seq.foundation_r3.test_amendment`

## 交付

将独立报告写入新复验目录的 `REPORT.md`，给出PASS/CONDITIONAL PASS/FAIL及逐项依据；明确区分主Holm修复与max-T经验条件未满足。列出实测数字、复验方法、代码问题与残余风险、未执行事项和保全结果。需要新决策/新amendment时只提出，不擅自实施。完成即停，不进入训练。
