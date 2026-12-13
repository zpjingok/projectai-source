# Foundation v1 — 本地底座交接，待独立复验

当前目标是底座验真与协议落地。四项实际结果见 [ACCEPTANCE.md](ACCEPTANCE.md)；研究规格见 [PROTOCOL.md](PROTOCOL.md)。Kaggle GPU 暂停：本轮没有上传、提交/推送 GitHub、云端操作或神经网络训练，只做本地逻辑回归和特征/门控前向及梯度冒烟。WO-04 的112D+16D编码器和审计源码未改、未重复实现；core_v1 旧路由17/17只引用既有证据，不重跑。

## 两个 cohort 必须分开

1. B0方向对照：严格复现 WO-04 `representation_audit.downstream` 的行筛选。原事件表2901行，因需要至少16根后续行情而去掉2023年末3行；保留训练1041、2022为930、2023为927。方向标签仍为原12棒位移标签，不改变。训练只用<=2021，填充/标准化/正则逻辑回归仅拟合训练行。
2. 新事件库：MA10/20的共同交叉触发，保留全触发风险集，固定MA35上下文，产生六类未来结果。它不是WO-04原all-bar cohort，不能把此事件库的指标直接与旧B0数字比较。下一批若在这个事件库做下游评价，必须另建同cohort B0。

已知AUC的差异原因已定位：2022复现0.50794577；完整原cohort的2023复现0.49955428（显示0.4996），同WO-04筛选后为0.49916363。所有三组特征模型在完整原cohort上的预测与旧存储值差为0。`B0.json`保存精确值、两套cohort结果及3个剔除事件的时间标识；没有凑数改WO-04代码。

## 当前本地产物

全部路径以下均相对于 `runs/kaggle_foundation_v1/`：

- `B0.json`、`b0_same_cohort.parquet`、`b0_*.npz`：18D、84D、102D正则逻辑回归，模型/预处理与预测。
- `EVENT_SCHEMA.json`、`event_library.parquet`、`EVENTS.json`：完整风险集和类别计数。
- `ABLATION_DESIGN.json`、`ABLATION_SMOKE.json`：M0–M4通道、开关、历史依赖和同终点形状检查。
- `PROTOCOL.json`、`NESTED_SPLITS.json`：五个外层折、内层时间折、训练内选择边界、样本门槛；只计算分割诊断，没生成外折性能。
- `ATTEMPT_LEDGER.jsonl`、`LEDGER_SUMMARY.json`：全部候选、冒烟、重复工程运行和修订计数。每条同时追加到全局 `runs/evolution_ledger.jsonl`，不覆盖旧条目。
- `TESTS.json`、`tests.log`、`REPORT.md`：本轮验收证据。

源码全部新增于 `quant_lib/self_learner/kaggle_seq/foundation_v1/`。旧包、旧事件表、WO-04、现役入口和公共核心均未写入。

## 事件与时间语义

必需字段全部实现：event_id/wave_id/trigger_ts/decision_ts/available_at/side/active_ma_set/outcome_type/outcome_end_ts/censor_reason。available_at仅指触发特征可用时间，不能当成未来结果可用时间；后者是outcome_end_ts。这里仅处理原六条15m/60m序列，不沿用旧日线clamp作为多日可用时点。

结果阈值是预注册工程定义：+1.8ATR成功、-1ATR失败、最长16棒；成功<=4棒为快速成功；失败前已有至少0.5ATR推进为推进后失败，否则归“快速失败”（这里意为未建立显著推进的直接失败，并非再加一个时间截止）。同棒双触碰为未决，完整期无屏障为未决，尾部不足期且无解为右删失；未决/删失label为空，绝不强制变成0。

wave_id是同品种、方向内、跨周期的结果支持区间连通分量；这是用于清洗/分组重抽样的保守依赖代理，不是经过证明的独立物理波段，可能过合并，反向与跨品种关联也未消除。wave_id与结果类别绝不能进入因果特征。清洗按实际outcome_end_ts，并剔除训练/测试共享wave_id。

事件库在已授权<=2024开发段建立，包含2024结果注释和分割计数；2024没有进入B0评价、没有生成外折效果。本轮不能据此声称2024从未被查看。2025/2026市场数据未读。

## 消融与GPU前门槛

M0–M4当前只完成通道表达、切换、形状、因果/尺度/镜像测试，以及未训练top2门控的前向/梯度。没有重建WO-04编码器、没有训练门控。层级累计维度为5/38/68/83/89。

M2/M3/M4包含混合奇偶通道，不能直接套原33通道的WO-04镜像映射或遮盖跨度表；训练前必须在独立工单实现/复验相应适配器，不能以本次冒烟通过视为已可直接训练。M4权重只表示未训练分配，不能解释为因果重要性。

## 复现入口与写入边界

使用项目 `.venv/bin/python`，设置 `PYTHONDONTWRITEBYTECODE=1`。模块前缀为 `quant_lib.self_learner.kaggle_seq.foundation_v1`。

- `baseline`：只读现有cohort及本地<=2023序列，输出当前B0。
- `events`：只读旧包内<=2024六条序列，输出当前事件库。
- `smoke`：只取<=2021本地小子集，无优化器步。
- `protocol` / `finalize`：协议与账本；finalize拒绝覆盖已有账本，且会追加全局尝试账本，禁止误重跑。
- `verify`：合成行为/边界测试与当前产物核对；测试一次性scratch只在当前run内创建并清理。

当前已形成验收版本，后续修复必须新编号，勿重跑覆盖本目录。完成后停止等独立复验，不能自行启动GPU训练。旧WO-04文档中的队列/定时监控描述是历史状态；本轮未连接Kaggle核验或取消既有远端任务，不声称已改变其服务端状态。
