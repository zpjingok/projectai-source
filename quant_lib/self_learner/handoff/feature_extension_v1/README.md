# Self Learner 特征扩展 v1

本目录记录 B → C → A → E → D 的候选实现、统计验收和撤块决定。按 ZPJ 后续确认，S-0161 本轮不核图，五个块均不接入 Stage 1 距离。本轮为特征研究，旧 18D、旧 scaler、Atlas、原型库及策略的正式入口均沿用原口径。扩展代码和 scaler 用于复验，未启用的候选可在隔离实验中复现。

## 证据入口

- [验收口径和复现命令](WORKFLOW.md)
- [参数、阈值和边界行为](PARAMETERS.md)
- [输入面板指纹及覆盖范围](panel_v1.json)
- [S-0161 既有 Stage 1 预检结果](stage1_preflight_blocked.json)
- [本轮实验登记](RUN_REGISTRY.md)
- [网页端 Agent 提示词](REVIEW_PROMPT.md)

## 分块验收

- [块 B](b_acceptance.md) · 保留离线聚类候选，撤出概率模型和找图距离，正式 Atlas 未启用。
- [块 C](c_acceptance.md) · 撤块。
- [块 A](a_acceptance.md) · 撤块。
- [块 E](e_acceptance.md) · 保留角色取证和离线聚类候选，撤出概率模型和找图距离，正式 Atlas 未启用。
- [块 D](d_acceptance.md) · 撤块。

七项扩展单测及四项预先核查为合成夹具的旧 Atlas 单测通过。研究面板固定为国内指数 60 分钟与 10/20/35 尺标。跨周期、外盘及可成交主力合约结论待独立验证。

## 公共核心回归事件

本轮误运行了 `e08_backtest/core_v1/tests`。原夹具硬编码到 2026 年 11 月，并含 2025 年截点，违反本轮行情数据锁。共 17 测试，其中 UT-01、UT-02、UT-10、UT-14 失败。未再次执行这组测试。此次结果独立于本目录的特征计算、scaler、聚类和概率对照，后者均使用查询入口限定的 2016–2024 数据。公共核心文件无本轮改动，公共核心验收未签核。
