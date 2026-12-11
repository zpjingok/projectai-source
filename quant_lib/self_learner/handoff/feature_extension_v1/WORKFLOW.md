# 复现与验收

从 `S_Research` 根目录运行。只读源为 `market-data/tq-pro-archive/session_bars/futures_index`。物理读取按收盘时间谓词和 OHLC 列投影截断，在特征和标签入口复检墙上时间戳。使用给定目录的 UTC timestamps，并转项目使用的北京时间墙上时间戳。起点为 2016 年 1 月 1 日，上市较晚的品种从实际首棒开始。

```sh
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  .venv/bin/python -B -m quant_lib.self_learner.phase3_atlas.feature_extension_audit \
  --archive market-data/tq-pro-archive \
  --output quant_lib/self_learner/handoff/feature_extension_recheck_v1 \
  --blocks B C A E D

PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m unittest \
  quant_lib.self_learner.phase3_atlas.tests.test_context_extensions -v
```

为复验指定尚无结果的目录。候选 scaler 单独冻结并带内容标识。输入指纹与当轮数据覆盖见 `panel_v1.json`。GMM、屏障拟合和预测均在同一组显式有限值行上比较。E 仅在角色空间独立对照旧 18D。训练和验证都排除标签在该折边界以后才到期的样本，验证区间只覆盖开发历史。GMM 的聚类指标用于描述样本框。屏障标签用于观察价格路径概率，本轮使用指数行情，未评估可交易合约的实际收益。

复验直接使用现有命令时，先读取其数据源、时间设置和输出路径。公共核心原回归夹具含 2025–2026 行情，见事件记录。在本轮数据锁下，仅可运行已审核的合成或 2024 年及以前夹具。

Stage 1 已实际尝试 S-0161 的 G1–G3 入口，锚点阶段要求确认。ZPJ 随后明确本轮不核该样本，保留生产找图距离。没有产出候选 Top-20、好图率或 Stage 2 审批凭据。
