# 数据契约调查报告（只调查，不设计不施工）

日期：2026-12-13。脚本 `investigate.py`，原始汇总 `summary.json`（同目录）。未改任何既有文件，未训练/上传/Git，未读 2025/2026。

## 1. 已上传张量 schema

本地 `runs/kaggle_batch0_finish_v3/upload_candidate/`（与已上传私有数据集同内容，smoke 已核指纹）：

- 279 NPZ + manifest；每 NPZ 四键：`features` float16、`valid_bits` uint8（bitpack）、`feature_count` int16=33、`window_ends` int32。
- features 形状 (rows, 33)，全序列逐棒存储（非窗口展开）；总行数 5,942,912，单序列行数 min 118 / 中位 5,474 / max 155,442；window_ends 合计 986,803。
- NPZ 总字节 351,968,601；原始 fp16 字节 rows×33×2=392,232,192，压缩比 0.897。
- 33 通道定义（`dataset.py:channels()`，打包 `finish_v2/tensors.py`）：前 5 为 M0 价格通道 `(c-prev)/atr, (c-o)/atr, (h-max(o,c))/atr, (min(o,c)-l)/atr, (h-l)/atr`；其后每条 MA（pool=3,5,10,20,35,50,60,120,168,300,600）两通道 `distance=(c-ma)/atr`、`slope=p·Δma/atr`，且 p∈(5,10,20,35,60,120) 额外一通道 `curvature_uploaded=Δslope`（注意：是 slope 序列的一阶差分，不是 bank 的曲率定义）。5+22+6=33。
- 归一化：全部通道除以 ATR14（TR 14 棒均值，min_periods=14）后 `arcsinh`，无效值填 0 并由 valid_bits 单独标记，存 fp16。无 clip。行范围截断 `close_ts<1640995200`（2022-01-01 上海墙钟），含 eval 前 warmup 行。

## 2. 89 通道适配器输入需求

`foundation_v1/ablation.py:bank()` + `foundation_v2/adapter.py:features89()`（r3 仅加数值域守卫）：输入是原始 OHLC frame，内部重算 ATR14 与 11 条 MA。逐层：

- M0（5）：与上传张量前 5 通道同定义。
- M1（33）：每 MA 三通道 distance/slope 同上，curvature=`p²·Δ²ma/atr`（与上传的 Δslope 定义不同，且 11 条全有，上传只有 6 条的 Δslope）。
- M2（30）：相邻 MA 对 10 组：`gap=(ma_a-ma_b)/atr`、`velocity=√(ab)·Δgap_raw/atr`、`opening=|gap|/atr`。
- M3（15）：leader/carrier/spine 三角色，每角色取被选 MA 的 (distance,slope,curvature) asinh 状态 + period_ratio + role_transition。角色打分只用 raw distance/slope（leader=max|slope|，carrier=min|distance|，spine=max period_ratio·|slope|/(1+|distance|)），并列取最小序号（atol=rtol=1e-9）。
- M4（6）：SparseGate top2 对 11 条 MA 状态 (distance,slope,curvature) 加权池化 + 熵/max/count；门控权重是模型参数，不在数据里。
- 历史跨度：M1/M2 602 棒（MA600 曲率需 ma 的 t-2），M3 603（transition 读前一棒角色），M4 602。依赖 horizon 与镜像奇偶表在 `foundation_v2/adapter.py:contract()`。

## 3. 可导出性：逐通道判定 + 往返实证

样本：6 条真实序列（5m/60m/240m/1d/2d/4d 各取最长一条，≤2021），共 151,692 行，其中 89 通道全 valid 行 148,191。方法：原始 OHLC 直算 89 通道 vs 由 33 通道导出；分 fp32（量化前，测公式可导出性）与 fp16（实际上传精度）两档。偏差在 asinh 空间统计。

关键代数事实：ATR 比值 r=atr_{t-1}/atr_t 可由上传通道精确恢复——`w=u_{t-1}/atr_t=3·distance3_raw-2·return_raw`，`r=w/return_{t-1}`（u=收盘差分）。有了 r，curvature=`p·(slope_t-r·slope_{t-1})`、velocity=`√(ab)·(gap_t-r·gap_{t-1})` 在精确算术下恒等。u_{t-1}=0 的棒上 r 不可辨识（单方程退化）。

| 通道组 | fp32 导出偏差 p99 / >0.01 占比 | fp16 导出偏差 p50 / p99 / >0.01 占比 | 判定 |
|---|---|---|---|
| M0（5） | 0 / 0 | 4.5e-5 / 4.4e-4 / 0 | 精确（仅 fp16 量化） |
| M1 distance/slope（22） | 0 / 0 | ~2e-4 / ~1e-3 / 0 | 精确（仅 fp16 量化） |
| M1 curvature（11） | 4.3e-4 / 0.76% | 0.0037 / 0.86 / 33% | 公式可导出；fp16 下 sinh 放大+p 倍乘使偏差显著 |
| M2 gap/opening（20） | 8.9e-7 / 0 | 3.2e-4 / 0.0074 / 0.36% | 精确（gap=distance_b-distance_a 恒等；fp16 sinh 放大） |
| M2 velocity（10） | 0.0016 / 0.80% | 0.018 / 3.54 / 59% | 公式可导出；fp16 下偏差大 |
| M3 状态（9） | 1.1e-4 / 0.26% | 4.8e-4 / 0.81 / 18% | 角色选择基本精确（fp16 下 189/148,191 行选错，0.13%）；状态含 curvature 故偏差随之 |
| M3 period/transition（6） | p99=0 | p99=0，>0.01 占 0.06% | 精确（除角色选错行） |
| M4（6） | 1.4e-4 / 0.54% | 0.0014 / 0.70 / 22% | 依赖 M1 状态，偏差随 curvature |

- fp32 档残余偏差（curvature/velocity 约 0.8% 行 >0.01、max 很大）来自 u_{t-1}≈0 时 r 估计退化，属单方程估计器的病态棒；多方程/平滑估计可改善，但 fp16 档的主要误差源是量化放大，估计器改善不能消除。
- 镜像奇偶：导出公式保持 contract 的 permutation/parity 结构；数值偏差与上表同源（fp16 镜像偏差 p50 3.6e-4、p99 0.69）。遮盖 horizon 不变（导出只用 t 与 t-1 通道，依赖跨度与 contract 一致）。
- valid mask：导出通道有效性可由上传 valid_bits + 行号推得，与 bank 定义仅在 ATR warmup 边界棒可能差一棒；本调查未逐棒核 mask。
- 附带事实：89 通道全 valid 需 ≥602 棒历史；样本中 4d 最长序列仅 364 行，全 valid 行数为 0（逐通道 partial valid 仍可用，mask 机制处理）。

结论：89 通道在公式上全部可由 33 通道导出（无需原始 OHLC），但以实际上传的 fp16 精度导出，curvature/velocity 及下游 M3 状态/M4 与本地直算存在不可忽略的数值偏差（p99 达 0.7–3.5 asinh 单位）。是否可接受属设计决策，本报告不下结论。

## 4. 方案 B 体积估算

假设：全序列逐棒存储（同现包组织），279 文件，压缩比沿用现包 0.897，总行数 5,942,912。

| 方案 | 原始字节 | 估算压缩后 |
|---|---|---|
| 全 89ch fp16 | 1,057,838,336 | ~949 MB |
| 全 89ch fp32 | 2,115,676,672 | ~1.90 GB |
| 差量 21ch（curvature 11 + velocity 10）fp16 | 249,602,304 | ~224 MB |
| 差量 56ch（33 以外全部新通道）fp16 | 665,606,144 | ~597 MB |
| 参考：窗口展开 W128 89ch fp16 | 22,483,319,552 | —（现组织不采用） |

差量方案需与现包按随机 ID 对齐文件，manifest/指纹需新版本管理。

## 5. 云端现算成本估算

本地 Apple M1 CPU 实测：151,692 行 bank89 直算 0.70s、33→89 导出 0.63s（含每序列 torch gate 开销）。按总行数 5,942,912 线性外推，全量导出约 25 秒 CPU 量级。若在 kernel 加载时一次性预计算（而非每 epoch/每 batch 重算），相对单次训练约 46.71 min（33ch 口径）可忽略；Kaggle CPU 与 M1 有差异，量级判断不变。GPU 上导出为逐元素运算，成本更低。内存：89ch fp32 全量约 2.1 GB，fp16 约 1.06 GB。

## 6. 外折训练包现状

- `wo04/train_kernel.py` 默认：seeds 17,43,89；epochs 8；steps/epoch 600；batch 256；lr 1e-3 Adam + cosine；臂 B1（随机初始化不预训练）/B2-P（5ch）/B2-M（33ch）；`train_cutoff_epoch_exclusive=1640995200` 写死在 metrics；数据只吃脱敏张量包（features/valid_bits/window_ends），端点 end≥63、按窗口长度筛 eligible，窗口长度每步随机抽（见 train_one）。
- 现 kernel 是单次训练口径：全量 ≤2021 张量预训练一次，无外折划分概念；下游评价在本地审计侧。
- 协议原文：r3 `PROTOCOL.json:53` inner_folds 规定"all learned preprocessing/selection inside outer training"；v1 `protocol.py:6` training_only_operations 含 'pretraining'（及 clustering/gate fitting 等）。即冻结协议把预训练列为只能在外层训练内部做的操作；单次全量预训练与五外折逐折预训练的证据等级差异，协议未直接给 Batch 1 试点口径下定义（调查事实，待设计决策）。

## 7. 60 候选与 90 比较构成

- 账本 `runs/kaggle_foundation_v1/ATTEMPT_LEDGER.jsonl`：60 条 PLANNED_NOT_RUN，trial_id 105–223（奇数间隔，中间为配对条目），构成 B1/B2 × M0–M4 × 窗口 (64,128,200,256,300,384) 全组合各 1。注：v1 账本条目内 hypothesis/main_metric 仍是旧 direction-task 措辞，现行主指标以 r3 协议为准（事件库 barrier ΔAUC 相对保存 OOF）。
- 全局账本 `runs/evolution_ledger.jsonl` 213 条，max trial_id 345。
- 90 比较（r3 PROTOCOL.json family_scope）：60 候选 pooled-vs-B0 + 30 pooled B2-vs-B1（同层同窗配对），逐折/逐种子仅描述，缺失 p=1，家族不缩小。种子 17/43/89 每事件平均概率（PROTOCOL.json:82）。
