# WO-04 执行报告（2026-12-12 PST，训练排队中）

## 任务1 core_v1 4 失败
根因定位（只读子任务）：冻结代码未被改（FROZEN.sha256 全 OK，冻结时 17/17 通过），
2026-12-09 提交 915381ed 后数据契约变化导致 4 测试失败。属冻结底座与新数据契约不一致，
不在独立范围内强行改策略语义凑绿；修复需用户决定：更新冻结基线或适配数据契约。
（完整逐项根因见子任务报告，待汇总确认。）

## 任务2 镜像解耦编码器 ✅
- 新增 quant_lib/self_learner/kaggle_seq/wo04/model_wo04.py（未覆盖 model.py）
- 112D 偶对称 + 16D 奇反对称，参数量与原 Encoder 相同，因果 TCN 不变
- test_wo04.py 7 项全过：镜像偶奇（33ch/5ch）、dir 非坍缩、未来扰动、感受野、参数量、有限性

## 任务3 Kaggle 实验（排队中）
- 数据集已上传不重复传；本地 2-batch 冒烟通过（B2-M/B2-P，986,803 端点）
- kernel 单文件 wo04_kernel.py，私有，internet off，T4x2，dataset_sources 挂载已验证
  （/kaggle/input/datasets/pjingz/pattern-tensors-2016-2021-v3，279 NPZ，双 Tesla T4）
- 首推 v1 暴露端点窗口 bug（短序列端点<窗口长），已修复并本地复烟，v2 已推送
- 配置：B1 随机初始化对照 + B2-P(5ch)/B2-M(33ch) 预训练，seeds 17/43/89，
  8 epoch × 600 step × batch256，端块重建+0.5 VICReg，依赖闭包遮盖 v2
- 状态：wo04-pretrain v2 QUEUED（GPU 队列），wo04-smoke 旧版亦 QUEUED；
  配额 GPU 30h 全满。监控 cron wo04-kaggle-monitor 每 30m 检查，
  完成后自动下载权重并跑审计后报告。

## 任务4 审计管线就绪
- representation_audit.py 已写并用冒烟权重全流程跑通（8 项检查+下游三任务管线）
- 冒烟权重（2 步）指标无研究意义：2022 AUC 0.487/2023 0.487，有效秩 9.6
- 正式权重回流后由监控任务执行审计并汇总均值±标准差

## 未完成
- GPU 训练完成与正式审计（排队中）
- core_v1 修复（需用户决策冻结基线/数据契约）
- Task3 手绘样本同族检索（待样本库导出，现为 kNN 代理指标）
