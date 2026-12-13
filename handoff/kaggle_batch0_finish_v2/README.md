> 勘误：v2 available_at 已作废，禁止用于对齐；候选编号存在可解码顺序。当前修复入口为 [v3](../kaggle_batch0_finish_v3/README.md)。本页其余内容为历史记录。

# Batch 0 收尾 v2 — 当前交接入口

四项收尾任务完成。当前验收见 [ACCEPTANCE.md](ACCEPTANCE.md)。旧 Batch 0 的独立相位与逐行遮盖保持原样，供追溯；当前训练候选使用本目录说明的 v2 结果。没有改现役系统、公共核心或用户收藏/样本。没有 Git 提交、GitHub 推送、Kaggle 上传或正式神经网络训练。

## 当前产物

- `runs/kaggle_batch0_finish_v2/aligned/`：56 条在工作台纯聚合函数、相同父日线输入下分组一致的 2d/4d 序列；成员日期、交易日编号、available_at 均保存。
- `phase.json`：全量逐棒一致性结果及焦煤、沪铜、菜油抽查。
- `mask_smoke_ab.json`：192 窗、相同随机种子和遮盖区间的行遮盖/依赖闭包配对冒烟。
- `b0_protocol.json`、`b0.json`、`b0_events.parquet`、`b0_model_*.npz`：固定工程任务、分年指标、事件表、模型与预处理参数。
- `upload_candidate/`：279 个去标识张量 NPZ 与 manifest.json。仅此目录是候选上传内容；训练边界 <=2021，没有未来标签或原始子线。
- `tensor_local_mapping.json`：仅限本地溯源，不得复制进候选包。
- `tests.json`：13 项新增与原 8 项测试均通过；`implementation.json` 保存本批代码哈希。

路径除代码外均相对于 `runs/kaggle_batch0_finish_v2/`。所有产物保留本地。

## 冻结口径

B0 与原冒烟使用相同六条品种/周期序列。训练决策端点取自原 provenance，剔除未来 12 棒区间重叠与跨训练截止标签。原冒烟本来没有下游事件标签，本次新增并明确冻结工程任务：以最近棒方向为定向，预测未来 12 棒收盘位移是否同向。B1/B2 必须引用同一事件表、方向、标签、分年和预处理边界，不能重新筛选后直接比较。

特征来源为现有 18D/84D 函数，fms=(10,20,35)。逻辑回归和训练均值常数作对照，无超参数搜索。2024 不进入本次下游验证；2022/2023 不进入上传候选的训练张量。

工作台焦煤 4d 锚点为 2026-11-04；仅日历和锚点配置元数据参与相位定位，没有读 2025+ 行情。旧 `available_at` 取最后一根父日线 close_ts；独立复验已证明该界对部分夜盘品种提前，原“保守”结论作废。只允许使用 v3 修复界。工作台实际 UI 的 archive+live 父源与默认日期过滤未验证。

## 复现

在项目根目录执行以下 `.venv/bin/python -m` 模块，设置 `PYTHONDONTWRITEBYTECODE=1`。脚本均在 `quant_lib/self_learner/kaggle_seq/finish_v2/`，原复验脚本没有原地修改。

1. `quant_lib.self_learner.kaggle_seq.finish_v2.phase`
2. `quant_lib.self_learner.kaggle_seq.finish_v2.baseline`
3. `quant_lib.self_learner.kaggle_seq.finish_v2.smoke_ab`
4. `quant_lib.self_learner.kaggle_seq.finish_v2.tensors`
5. `quant_lib.self_learner.kaggle_seq.finish_v2.verify`
6. `quant_lib.self_learner.kaggle_seq.finish_v2.report`

复现会写入同名运行目录。已复验版本保持不动；后续修复或改变研究口径必须用新版本目录/运行编号，不覆盖当前验收记录。

读取候选张量的接口为 `finish_v2.candidate_dataset.read_window` / `training_view`；后者按 `ohlc_dependency_closure_v2` 生成可见 mask 与重建目标。请勿继续使用旧 `train.py` 的行遮盖来表示 v2。

## 尚未授权或尚未验证

上传仍需 ZPJ 批准。本轮仅准备目录，没有任何网络上传操作。GPU/T4 时长和显存、精确子线价格屏障、完整嵌套外测和交易/账户评价均未执行。公共 core_v1 沿用原 4 项失败记录，本轮未重跑，未标通过。

候选包只消除直接标识，不提供形式化隐私保证；训练形状与周期保留。短历史序列缺失用 mask 标记，有一条 4d 序列在 <=2021 不足 64 棒，明确跳过。六档窗口不计为六倍独立样本。
