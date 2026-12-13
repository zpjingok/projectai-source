# Batch 0 finish v3 — 独立复验 PASS，待 ZPJ 单独审批上传

本轮只修 P1/P2，并收口 P3/P4/P5。结果见 [ACCEPTANCE.md](ACCEPTANCE.md)，变更清单见 [CHANGES.md](CHANGES.md)。未重做四项主体；相位分组只证明“工作台纯聚合函数、相同父日线输入下”一致，未证明实际 UI 的 archive+live 父源和默认日期过滤路径，本轮未扩展验证该路径。

## 当前复验状态

ZPJ 提供的 [v3 独立复验报告](../../runs/kaggle_batch0_finish_v3_independent_review/REPORT.md) 总结论为 **PASS，无阻塞项**。P1/P2 修复与 P3/P4/P5 收口经独立重算确认，既有 21 项与新增 15 项测试均通过。施工验收页保留为历史证据，不重写旧运行结果。

当前状态是“待 ZPJ 单独审批上传”，不是已获上传批准。若后续获批，只允许选择 `runs/kaggle_batch0_finish_v3/upload_candidate/`；禁止上传整个 v3 运行目录，敏感映射仍在候选目录之外。Kaggle 侧代码必须配套遮盖 v2 实现及依赖跨度表，不能仅凭 manifest 的版本字符串复现遮盖。

保留边界：实际 UI 父源未验证；固定 available_at 不是实际接收时间测量；形状/端点/特征仍有概率性可识别性；core_v1 存量 4 项失败未清。未启动上传或 Batch 1 正式训练。

## P1：当前唯一可用时点

v2 `available_at` 已作废，不得用于任何跨周期或已收盘对齐。部分父日线 close_ts 被夜盘 clamp 提前钳制，原先称其“保守”不成立。

v3 `available_at` = **末成员交易日次日 00:00，上海墙上时间 epoch**（不是 UTC 实时时刻）。该默认界晚于各成员夜盘与日盘结束，并为正常数据发布留出数小时；代价是日盘结束后延迟使用宏观棒。异常晚到数据仍需额外的实际接收时间门控；固定界不是对未知数据到达时间的实测证明。

新导出在 `runs/kaggle_batch0_finish_v3/aligned/`。除 available_at 外，close_ts、成员、OHLC 等全部原样保持。**保留下来的 close_ts 只供历史对账，不得替代修复后的 available_at 进行可用性对齐。** ≤2021 候选所用多日棒另验新 available_at 严格早于 2022 界，张量集合未变。

## P2：当前候选与敏感本地资料

当前候选目录仅为 `runs/kaggle_batch0_finish_v3/upload_candidate/`。文件名使用系统随机源生成不透明随机 ID；manifest 顺序另行独立打乱。没有基于源名称的无盐哈希，没有把随机种子或盐写入代码、文档或候选包；本实现不保存种子或盐。

新 ID 对源序列的映射只在新运行目录的 **Mac 本地敏感映射子目录 `private_local/`**。该目录权限 0700、映射文件 0600；绝不可上传或加入代码仓库。这里不展示映射内容。

Manifest 逐文件只保留 file 和 sha256（定位文件、验证完整性）；移除逐文件 timeframe、rows、channels、stride、endpoint_count、valid_windows_by_length、bytes。全局保留六档窗口计数、端点计数、时间边界、遮盖版本、相位定义和风险说明，用于校验，不再关联到某一随机 ID。NPZ 的实际形状和端点数组仍不可避免地暴露行数及端点特征。

**剩余可识别性披露：去直接标识和编号随机化后，仍可由周期、行数、端点数、特征分布等指纹做概率性识别；本次是降低可识别性，不提供形式化隐私保证。** 不将“去标识”解释为不能恢复身份。

## P4：模型与损失边界

当前读取接口：`quant_lib.self_learner.kaggle_seq.finish_v3.candidate_dataset.training_view`，内部复用已经复验通过的遮盖 v2，不改变数值语义。

- 训练只把 `input` 与 `visible` 传入模型。
- `target`、`target_mask` 只作损失；隐藏区原始 valid_bits 也不能成为模型旁路。
- target_mask 可随隐藏区有效性变化，不具备输入不变性。
- 可见输入扰动不变性按浮点容差理解；独立复验观察到约 2.9e-11 差异，并非逐位恒等，也不阻止统计预测。

旧 `kaggle_seq/train.py` 仅加 deprecated 标记及运行警告，历史行遮盖行为原样保留，不能作为 Batch 1 当前入口。本轮只用 --help 确认警告，没有启动该入口的训练。

## 复现与证据

代码在 `quant_lib/self_learner/kaggle_seq/finish_v3/`。所有命令使用 `.venv/bin/python` 和 `PYTHONDONTWRITEBYTECODE=1`。

- `build.py`：一次性修复入口，仅写 v3；已有运行痕迹时拒绝覆盖。后续变更必须新编号，不直接重跑覆盖。
- `verify.py`：仅调用检查过的只读/合成测试，测试日志写 v3，不调用旧 verify/report 写入器。
- `phase_reconciliation.json`：56 文件逐字段差异、提前可用计数、首尾桶与缺口。
- `candidate_reconciliation.json`、`content_multisets.json`：大小、内容集合、端点与六档计数、新多日源重算。
- `tests.json`、`tests.log`：既有 21 项与本轮 15 项结果。
- `preserved_before.json`、`preservation.json`：三个受保护旧运行目录逐文件哈希核验。B0 及原复验产物未改动。

本轮没有安装依赖、正式神经网络训练、B0 重新拟合、交易回测、core_v1 重跑、实际 UI 父源验证、2025+ 行情读取、Kaggle 上传、Git 提交或 GitHub 推送。2024 未进入 B0 评价。本地映射未进入候选包。

独立复验已 PASS，执行继续停在这里，等待 ZPJ 决定。已完成“待 ZPJ 单独审批上传”的技术准备，但不构成上传批准，也不自行进入 Batch 1 正式训练。core_v1 原 17 项中 4 项失败仍保留，未标通过。
