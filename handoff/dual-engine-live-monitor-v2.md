# 双引擎联立回测与 Live Monitor V2：当前交接

## 2026-11-03 UTC 周期分工修订：已完成并启用

用户已明确要求按周期分工修改并延续已授权的五分钟轮询。`role_split_ma20_order_v1` **已经实现、新全宇宙回测与独立审查通过，并已切换正式 V2**。当前规则为小周期仅 B、中大周期仅 A，HTF 使用完成柱 MA20 三柱斜率与 MA20/35/60 严格顺序。根规范顶部为本次唯一业务标准；修订前本文与规范已完整存入 [`archive/20261103-0428-周期分工策略修订前/`](archive/20261103-0428-周期分工策略修订前/)。下方 11 月 2 日原文继续作为上一轮旧策略记录，不能覆盖本节当前状态。

当前报告入口：[新全宇宙回测报告](../e08_backtest/runs/2026-11-02_06_双引擎全宇宙/runs/full-universe-v2/REPORT_职责分工与MA顺序跑道.md)；完整机器结果：[results.json](../e08_backtest/runs/2026-11-02_06_双引擎全宇宙/runs/full-universe-v2/results.json)；独立签发收据：[astra-independent-acceptance.json](../runtime/tests/v2-role-revision-20261103T042819Z/astra-independent-acceptance.json)。没有提交或推送 GitHub。

### 当前结果与可支持的判断

所有对照固定相同行情、完整模型与 81 个模板，未重训、调参或按收益改阈值。覆盖 378 份源，369 份准入；OI701 日线及派生 9 份、1,067 根继续拒绝且性能为 null。角色策略在 1m/3m 不适用；主比较使用生产六周期及共同 16 周期，不能把减少 1m/3m 的范围变化算成策略改善。

15 指数生产六周期、因果化 e08 离场：

| 规则 | 已平笔数 | 毛 PF | 往返 5bps PF | 往返 10bps PF |
|---|---:|---:|---:|---:|
| 旧 V2：A 或 B + 旧 HTF | 2,334 | 1.1451 | 1.0348 | 0.9370 |
| 小 B、大 A，不加 HTF | 1,524 | 1.2958 | 1.1819 | 1.0795 |
| 小 B、大 A + 新 MA 顺序 HTF（当前主规则） | 1,338 | 1.2880 | 1.1826 | 1.0871 |

同冻结输入的旧“无 HTF A 或 B”生产六周期为 3,338 笔、毛 PF 1.1673，与新“无 HTF 小 B、大 A”对比，支持**周期分工在当前样本有贡献**。在已分工基础上增加新 HTF 后，毛 PF 略降，5/10bps 后 PF 略升，不能称新门全面胜过无 HTF。指数共同 16 周期主规则为 1,761 笔、毛 PF 1.3949；具体合约共同 16 周期为 137 笔、毛 PF 1.8089，两个宇宙不合并。

指数映射四周期共有 398 个 B 事件：旧新均通过 137、旧过新拒 38、旧拒新过 25、均拒 198；新门通过 162，旧门通过 175。新门不是旧门的放宽超集。仅共振独立策略生产六周期只有 11 笔，扩展至共同 16 周期为 14 笔、毛 PF 0.8008；不把少量高 PF 子样本当作稳定优势。

### 独立终验与实际部署

- 新全量执行耗时 509.98 秒。Astra 独立读取 378 唯一分片与 42,546 条跨模式逐笔记录；22,291 条旧 A/B/旧 V2 对照交易的信号索引、方向、入场、离场和收益逐元组完全一致。2,670 组范围/周期/品种/模式/成本汇总独立重算一致，48 个不适用汇总保持 null。
- 202 条真实新 MA HTF 成交从 41 份源数据重算最近完成柱、MA20/35/60、MA20 三柱前值及多空顺序，全部通过；所有因果成交的入场不早于信号完成。378 份源的内容、大小、mtime 与 15 份计算源码身份通过冻结核对，旧 v1 run 原样保留。
- 独立 400 根回放完成 90/90 槽：2,145 条信号 = 108 行动 + 2,037 观察；99 已平、1 开放、0 pending。Astra 全扫 2,145 份冻结快照，每份 300 完成柱和 9MA，读取 5,791,500 个 MA 点并独立重算每份末端 9 点（共 19,305 点）；SID、policy、行情摘要、闭柱顺序与行动职责通过，和旧 SID 无重叠。这些历史仓位未迁入新实时账本。[回放收据](../runtime/tests/v2-role-revision-20261103T042819Z/replay-verification.json)。
- 2026-11-03T04:48:19Z 正式切换至 `live_monitor_v2/state/versions/role_split_ma20_order_v1/`。旧 state 已在停止旧 Worker/API 后完整 APFS 克隆并校验；Astra 又独立核对旧信号索引、持仓及快照共 2,211 项均保持内容、大小和 mtime。新空账本从 cutover 时刻开始，不导入历史信号或仓位。[切换回执](../runtime/tests/v2-role-revision-20261103T042819Z/deployment-started.json)。
- 新真实 SDK 首轮于 04:50:27Z 完成，90 个唯一槽全部 ok，耗时 101.023 秒；Worker、账本、heartbeat、API 的 policy 与完整冻结资源身份一致。该检查时刻新实时为 **0 信号、0 持仓**，这是 cutover 后实际结果，不代表回放不存在行动，也不是测试失败。后续按五分钟边界轮询。
- Astra 独立请求 8780 页面、V1 summary、8781 V2 summary 均返回 200。主代理在实际 8780 页面验证 V2 新首轮 90/90 和空实时账本，切 V1 显示既有 10 条，再切 V2 正确；[现场截图](../runtime/tests/v2-role-revision-20261103T042819Z/workbench-new-policy.png)。观察到 V1 既有卡片有 NaN% 展示，本轮未改 V1/研究台，也不声称 V1 每个展示字段都已通过验证。
- 本轮 424 项保护对象（e08 35、V1 30、研究台 359）内容、大小和 mtime 全部不变。代码、数据、结果与浏览器验收分别记录，不以“另一模型同意”代替证据。

当前仍从 `http://127.0.0.1:8780` 原监控面板进入，V1/V2 切换方式不变。现有 `--status / --live / --stop / --restart` 启动器接口保持；默认 `--web` 不再自动回放，`--replay` 仅写隔离测试目录。活动指针为 `live_monitor_v2/state/active_strategy.json`，新版本心跳/信号/持仓在指针选中的子目录，根 state 保留管理文件与旧历史证据。

回退入口为 [`rollback-version.py`](../runtime/tests/v2-role-revision-20261103T042819Z/rollback-version.py)：停止新 Worker/API、保留新状态、恢复本轮施工前 V2 代码和旧活动选择；旧 cursor/gap 时序继续适用。脚本已静态审查，**未在正式新 live 中人为触发真实故障回退**。本轮观察到一个新版本完整真实周期；不以此宣称长期稳定性已验证。

研究限制仍然成立：当前模型与模板是事后冻结资源，不是严格时间样本外；历史完整前缀没有重建 SDK 有限窗口、网络/轮询延迟与 cursor 故障。指数不可直接成交，逐笔收益相加不是账户资金曲线；成本为统一后扣假设，尚无真实滑点、合约乘数、保证金和容量验证。通过工程与回测验收不等于策略有效或可稳定盈利。

### 方案过程与历史事实纠正

本次分工：Astra 负责口径与独立终验；独立回测代理负责 `dual_engine_universe_backtest/` 新 run；监控修订代理负责 `live_monitor_v2/` 共享策略和版本状态切换。没有为复刻某个漂亮历史数字修改主定义。A/B 底层检测及 e08 出场只读调用；本轮 e08、V1、研究台、AES 和行情源禁止写入。

已核实的历史事实与引用边界：

- 原规范明确要求 15 指数 × 8 周期，第一轮完成 120/120、813,594 根；这不是隐藏截断。后续用户要求全宇宙，已另建 18 周期 run：378 份源、369 份准入、9 份质量拒绝；本次修订前的完整研究入口为 [`full-universe-v1`](../e08_backtest/runs/2026-11-02_06_双引擎全宇宙/runs/full-universe-v1/REPORT_双引擎全宇宙回测.md)，现行结果见本节顶部的 `full-universe-v2`。旧八周期用于同范围可复现对照，不再冒充完整宇宙。
- 直接读取旧 `execution_buckets`：小周期 B 为 396 笔、逐笔收益相加 +42.6633%；中大周期纯 A 为 1,398 笔、+231.7126%，两组相加为 **1,794 笔、+274.3759%**。被引用的 **1,993 笔、+291.3402%** 则来自小 B 加中大周期 **A 或 B**（1,597 笔、+248.6769%）。两者是不同策略，不用后者替代用户现在要求的“小 B、大 A”。这些相加值均非组合资金曲线或账户复利。
- 旧 HTF 源码是近期高分分支 **或** 趋势结构分支，不强制每次都有近期高分。新规则是固定 MA20/35/60 顺序加 MA20 三柱斜率；集合宽窄与收益变化须新回测验证。
- 本轮规划时实读旧 `signals_index.json` 为 **2,209 条 = 178 行动 + 2,031 观察**。上一轮 2,184 是历史累计条数，也含 178 行动；不能据此称“累计全是 watch”或“没有行动”。旧账本中历史回放与后来实时新增须按各自证据区分。
- 上一轮面板接线确实修改过用户授权的两个 JS；本轮不再写研究台。研究台另有并行施工，不能宣称整棵树历史始终未变。

最初的验证计划包含共享规则、多空镜像、冻结新批、旧 V2 对照、独立 400 根回放、版本隔离、cutover 后新正式账本及首轮真实 90/90 SDK。实际完成与明确限制已收口至本节顶部；旧未平仓保留历史记录且不自动结算，未将回放仓位迁入新实时策略。

阶段审查：Astra 已只读复核共享 `strategy_policy_v3.py`，使用实际 `.venv/bin/python -B` 运行 21 项独立内存边界检查全部通过（角色、精确闭柱、未来后缀、空头镜像、59/60 连续根、等值/平坡/非有限/准入、主腿冲突）。版本切换补丁已复核：正式 API 启动要求 pointer/manifest/代码同版本；三个写入口拒绝过期活动选择；snapshot/信号/账本版本一致；Worker 在写入前拒绝活动回放与缺失 cutover；首次 SDK 加载收集全部 cutover 后完成柱，避免只取末柱漏信号。施工策略阶段日志为 10 项通过、0.052 秒，证据见 [`policy-tests-final.log`](../runtime/tests/v2-role-revision-20261103T042819Z/policy-tests-final.log)；后续完整产物与实际轮询已按顶部记录独立完成终验。

保护基线时点：独立核对本轮 [`protected-before.json`](../runtime/tests/v2-role-revision-20261103T042819Z/protected-before.json) 的 424 项内容、大小、mtime 均无变化。旧全宇宙批次更早的 e08 基线与当前相比，已有 `__pycache__/dual_engine.cpython-312.pyc` 新增及其父目录 mtime 变化；新增文件时间为 **2026-11-02T18:57:16.699387Z**，早于本轮 **2026-11-03T04:28:19Z** 保护快照。不能将这项轮间已有变化归于本轮，也不能宣称跨两轮始终未变。本轮不删除、恢复或重写该字节码；新 run 应使用独立的本轮保护基线，并保留旧基线和差异说明。

资源一致性：Astra 独立调用当前只读资源入口，确认模型对象、模型路径及文件身份与 `full-universe-v1/frozen_resources.json` 相同；完整 `k_bundle` 逐对象相同，模板版本为 `aesthetic-k-evidence/v3:4266e3370bc8cdaa959a`，均为 81 个。该完整资源已复制至 `live_monitor_v2/runtime/policies/role_split_ma20_order_v1/frozen_resources.json`，Astra 实际读取并核对字节完全相同。`load_policy_resources(config)` 验证固定文件身份、模型兼容性与目录边界，无 latest 回退；Worker 在写账本前绑定相同 `resource_identity`，正式 live/replay 入口已使用该加载器。资源策略日志 11 项通过、0.054 秒，见 [`resource-tests.log`](../runtime/tests/v2-role-revision-20261103T042819Z/resource-tests.log)。隔离回放已加载同一对象，不为绑定路径更换重复长回放；正式切换后的心跳、manifest、活动指针与 API 资源身份已独立核对一致。

---

更新日期：2026-11-02（America/Los_Angeles）。运行回执统一使用 UTC；研究图保留上海墙钟坐标。主规范为[根施工规范](../CODEX_TASK_双引擎联立回测与LiveMonitor_V2施工规范.md)，其顶部补充记录本轮用户后续变更。

## 当前结果与入口

本轮工程已经实现、测试并在本机启用。进入原研究台 `http://127.0.0.1:8780` 的实时监控面板，切换 V1 / V2。V2 后端独立运行在 `127.0.0.1:8781`，实时采集已按用户明确要求启用，每五分钟检查完成柱。没有提交或推送 GitHub。

Astra 末次独立审查签发范围：回测实现、冻结证据、既有面板切换与离线回退、重复导出安全、每五分钟行情轮询通过。固定 400 根窗口没有双引擎共振，第五节要求整个受保护目录 Git 输出为空也不满足；这两项保留事实，不改写成通过。研究有效性、严格时间样本外与真实交易盈利不在签发范围。

本次按用户指定分工，由 Astra 负责方案及独立审查、6.1 Sol 负责施工。账号中“latest”版本和精确运行档位未在本交接另行核实；模型分工不代替数据与测试证据。

## 用户变更、范围与隔离

- 原任务书要求独立新网页。用户后续明确改为复用既有 8780 监控面板，只保留 8781 独立 API；随后明确要求立即启用每五分钟实时轮询。根规范顶部保留原文并记录了覆盖关系。
- 本轮新代码位于 `e08_backtest/` 和 `live_monitor_v2/`；既有面板接入只获准修改 `research-ui/static/app.js`、`research-ui/static/live-monitor.js` 两个静态接点。V1 保持原默认入口、原 API、原账本、原导出路径。
- V2 全部运行状态、个人复盘备注和冻结快照位于 `live_monitor_v2/state/`。目录自己的 `.gitignore` 排除 `state/`、`runtime/` 和 Python 缓存；没有改全局忽略配置。测试导出使用隔离 Store，没有向正式 STR-V2-0012 新增测试样本。
- [受保护目录前后比较](../runtime/tests/dual-engine-v2-20261102/protected-comparison.json)证实 V1 26/26 文件、AES 834/834 文件前后相同。整个 `research-ui/` 存在并行新增和修改，包含与本轮无关的 Python、样式和演变研究内容，不能将这些变化归于本轮，也不能声称整个目录零改动。
- [Git 前状态](../runtime/tests/dual-engine-v2-20261102/protected-before.porcelain)、[Git 后状态](../runtime/tests/dual-engine-v2-20261102/protected-after.porcelain)完整保留。原第五节“Git 输出必须为空”按字面未通过；用户授权的两个静态接点单独说明，其他并行变化不覆盖、不清理。

## 实现口径与关键文件

| 责任 | 当前文件 |
|---|---|
| V5 甜区包装器、硬 logit 惩罚和护栏 | [`scorer_v5.py`](../e08_backtest/scorer_v5.py) |
| 回测与实时共用的检测、来源合并、质量准入和 UTC 闭柱对齐 | [`dual_engine.py`](../e08_backtest/dual_engine.py) |
| 下一可执行开盘、风险常量、缺口及未决仓位 | [`dual_simulation.py`](../e08_backtest/dual_simulation.py) |
| 五模式全量实验与输出审计 | [`run_dual_engine_mtf_backtest.py`](../e08_backtest/runs/2026-11-02_05_双引擎多周期/run_dual_engine_mtf_backtest.py)、[`audit_dual_engine_mtf_results.py`](../e08_backtest/runs/2026-11-02_05_双引擎多周期/audit_dual_engine_mtf_results.py) |
| V2 适配、动态 S 线草稿与冻结 9MA | [`dual_signal_detector.py`](../live_monitor_v2/dual_signal_detector.py)、[`scorer_v5_adapter.py`](../live_monitor_v2/scorer_v5_adapter.py) |
| V2 事务账本与恢复 | [`paper_ledger_v2.py`](../live_monitor_v2/paper_ledger_v2.py) |
| 本地回放、真实 SDK 与五分钟闭柱轮询 | [`monitor_daemon_v2.py`](../live_monitor_v2/monitor_daemon_v2.py) |
| API、复盘与安全导出 | [`web_server_v2.py`](../live_monitor_v2/web_server_v2.py) |
| 项目内后台托管、安全停止和状态 | [`manage_live_monitor_v2.py`](../live_monitor_v2/manage_live_monitor_v2.py)、[`启动器`](../live_monitor_v2/start_live_monitor_v2.sh)、[`运行说明`](../live_monitor_v2/README.md) |

引擎 B 原样调用真实 `6_adaptive_depth_sync`，保留 episode latch。旧六号深分支验证原五线转向数量增加与 MA20 守线，不额外发明“MA5 和 MA10 必须同时拐头”。没有 A 候选的深分支草稿只标真实已验证的 MA20 守线，并说明其他线未被验证为同步证据。

行情特征只读取当时及之前完成柱。小周期仅匹配 `HTF bar_close_time <= small bar_close_time` 的最近完成大周期；绘图伪 epoch 与真实 UTC 闭柱时钟分开。原生分钟周期采用起点加周期的保守闭柱时钟，240m 可能因休市被延迟；显式供应商结束时间优先。SDK 恒剔除形成中的 serial 尾行。

信号柱收盘是样本的研究入场参考，不是虚拟成交。纸账等待已确认时间之后可执行的下一开盘，无后续柱时保持 pending。止损使用此前完成柱的最高浮盈，收盘触发的利润回撤或 MA3 反穿 MA5 等待后续可执行开盘。达到恰好 2% 时按本轮继承的原引擎保留 1% 浮盈，不把旧口径改写成另一种保本解释。

等待入场遇到缺口则取消；已在仓遇到缺口则冻结为未决，不跨过缺口补成交。SDK 窗口不能覆盖旧 cursor 时，缺口同时传入账本使用的 `prep.resets`，不能只改图表 rows。跨窗口的 pending/open 故障测试均通过。

账本用跨进程锁和持久事务日志统一提交信号与持仓，读入前恢复中断事务。无新闭柱的槽位只更新心跳，跳过检测适配、9MA 和账本事务；只有 cursor 变化但信号未变时，不重写信号索引。源码缓存优化经过真实快照、前缀及未来后缀扰动等价核对。

## 全量回测：已完成的探索实验

15 个实际目录指数来源（14 个期货加权指数及 SSE.000852）× 8 周期，120/120 数据集，共 813,594 根 K 线。最早源时间 2016-01-04，最新源时间 2026-11-02；不同周期的覆盖区间不同，精确时间、版本与路径以结果 JSON 的 `coverage` 为准。

| 模式 | 已平笔数 | 毛 PF |
|---|---:|---:|
| Baseline A：V5 甜区 | 3,573 | 1.155 |
| Baseline B：e08 自适应 | 620 | 1.274 |
| 同周期并集 | 4,117 | 1.178 |
| MTF 顺势过滤并集 | 2,853 | 1.161 |
| MTF 分工 | 2,438 | 1.165 |

本轮没有证实 MTF 比 B 或简单并集更好。小周期分表的 MTF 并集/分工毛 PF 为约 0.92/0.83。往返 10bps 假设下，除 B 约 1.006 外其余四模式均小于 1。该成本敏感性属于归一价格收益假设，不是合约或账户盈亏。

- [完整结果 JSON](../e08_backtest/runs/2026-11-02_05_双引擎多周期/dual_engine_mtf_results.json)
- [报告、分品种/分周期/成本表与研究限制](../e08_backtest/runs/2026-11-02_05_双引擎多周期/README_回测报告_双引擎与多周期联立.md)
- [全量运行日志](../e08_backtest/runs/2026-11-02_05_双引擎多周期/dual_engine_mtf_run.log)
- 输出独立数值审计：13,601 笔已平交易、2,097 笔 MTF 交易、120 数据集的时钟、汇总与成本检查通过；回执在 JSON 的 `independent_output_audit`。

行情计算和 MTF 的因果性已检查，但模型训练时间为 2026-11-02T16:24:49 UTC，历史交易使用了这份事后冻结模型及当前 K 模板。这不是历史当时已经可得的模型回放，也不是严格时间样本外。源历史交易时段继续 `review_required`。日线供应商午夜标签不能当作真实夜盘可执行时钟。加权指数和现货指数不可直接成交；本轮没有账户资金、保证金、合约乘数或真实滑点验证。

## 固定 400 根历史回放与真实共振案例

正式历史回放在实时启用之前冻结，90/90 槽全部完成。每个信号恰好 300 根已完成柱、9 条 MA；没有把后续行情写进信号冻结快照。2145 条信号中 A 1845、B 300、double 0；行动 178、观察 1967。该历史时刻有 157 笔已平、1 笔尾端开放/未决、0 笔待成交。

- [回放最终收据](../runtime/tests/dual-engine-v2-20261102/replay-400/verification-summary.json)、[仪表盘快照](../runtime/tests/dual-engine-v2-20261102/replay-400/LIVE_DASHBOARD_V2.md)
- [逐份快照指纹](../runtime/tests/dual-engine-v2-20261102/replay-400/snapshot-fingerprints.json)、[冻结信号索引](../runtime/tests/dual-engine-v2-20261102/replay-400/signals_index.json)、[冻结持仓](../runtime/tests/dual-engine-v2-20261102/replay-400/positions.json)
- 重复注册全部 2145 条后的信号、持仓内容和快照字节均保持一致。第一阶段 372 份真实快照与 MA/prep 缓存优化后的核心负载逐份完全相同，证据见 [`cache-equivalence-verification.json`](../live_monitor_v2/state/cache-equivalence-verification.json)；多空纸账与回测对照见 [`paper-backtest-parity.json`](../live_monitor_v2/state/paper-backtest-parity.json)。
- 最终核对发现 14 条未复核、未导出的 watch 草稿，真实 S 线起点早于 300 根冻结窗。保留 `source_start_time` 和原始片段，只裁图上可见起点并注明截断；没有修改冻结行情、交易结果、已复核或已导出样本。[原检查](../runtime/tests/dual-engine-v2-20261102/replay-400/verification-summary-before-draft-repair.json)及[修订明细](../runtime/tests/dual-engine-v2-20261102/replay-400/draft-window-repair.json)保留。

没有为凑满三类而加入模拟或窗口外信号。全历史共有 25 次 A/B 同柱同向事件，统计发生在 MTF 及持仓过滤之前；不能说成正式 400 根窗口内的信号或 25 笔有效交易。真实沪镍 5m 2026-10-14 13:40（上海时间）案例在隔离目录完成正式检测、300 根冻结、真实 HTTP summary/detail；因为 HTF 不严格同向，最终为 `double_resonance / tier2_watch`。[独立案例与复现说明](../runtime/tests/dual-engine-v2-20261102/historical-double/README.md)未混入正式账本，未导出正式策略。

## 真实 SDK、后台启用与连续边界验收

初次 `--once` 因采用错误的默认凭据目录安全退出。核实既有天勤交接后，复用用户已经授权的现役文件；优先完整既有环境变量，其次 `TQ_CREDENTIALS_FILE`，未指定时显式选择 `data-collection-route/新建文本文档.txt`。只检查路径存在性、使用既有安全解析器，不复制、不打印凭据。

随后隔离真实 SDK 单轮完成：156.223 秒，90/90 槽 `ok`，实际接收 161,785 根已完成柱，每槽 1585–1800 根。使用真实 TqSdk 与 `TqSim`，只订阅行情，不调用订单接口。[单轮安全收据](../live_monitor_v2/state/sdk-verification-existing-route/verification-result.json)与[心跳](../live_monitor_v2/state/sdk-verification-existing-route/heartbeat.json)保留；错误默认入口的旧失败记录仍在 `live_monitor_v2/state/sdk-verification/`。

用户明确要求启用后，于 2026-11-02T18:11:42 UTC 启动正式项目内托管：Supervisor PID 57581、Worker PID 57583，首轮初始化后持续运行。两次计划轮询开始于 UTC 18:15:05、18:20:05，间隔恰好 300 秒；分别于 18:15:22、18:20:13 完成，均 90/90 `ok`、HTTP 200，同一 Supervisor/Worker，重启次数 0。第三轮 89 槽没有新闭柱，继续更新完整心跳。

- [连续边界收据](../runtime/tests/dual-engine-v2-20261102/live-daemon/verification-summary.json)、[逐轮观察](../runtime/tests/dual-engine-v2-20261102/live-daemon/boundary-observations.json)
- 末次观察时正式 V2 为 2184 条（A1877/B307/double0，行动178/观察2006）。此为实时观察时刻；以后随行情变化，不要求与历史回放数字相同。
- 主代理在全新 8780 浏览器中末次实际看到「天勤实时 · 每5分钟 · 第3轮 · 90/90槽 · 本轮已完成 · 更新 2026-11-03 02:20:13（北京时间）」，V2 离线回退 V1 也实测通过。[第3轮实时面板截图](../runtime/tests/dual-engine-v2-20261102/workbench-live-cycle3.jpg)为末次验收证据。[早先截图](../runtime/tests/dual-engine-v2-20261102/workbench-v2.jpg)保留为历史初始化截图，不能代替实时验收。V1 当时仍为原 10 条记录。
- 8781 最终后端已独立脱离终端驻留，验收时 PID58706、PPID1，真实 HTTP 200，日志 `live_monitor_v2/state/api-service.log`，入口 `live_monitor_v2/start_live_monitor_v2.sh --web`。PID 是验收时刻，不是永久编号。

## 运行、停止与恢复

从项目根目录运行：

```sh
live_monitor_v2/start_live_monitor_v2.sh --status
live_monitor_v2/start_live_monitor_v2.sh --live
live_monitor_v2/start_live_monitor_v2.sh --stop
live_monitor_v2/start_live_monitor_v2.sh --restart
```

`--live` 返回既有实例或启动项目内 Supervisor；`--stop` 请求自己的 Worker 安全退出并等待；`--restart` 先停止再加载当前代码。没有安装开机启动项，没有修改全局配置。Supervisor 对自己的 Worker 异常退出采用 5–300 秒退避；长期断网、全部重连和重启恢复场景尚未完整实测，不能以两轮通过代表长期稳定性。

正式状态只允许一个采集写入者。后续 Worker 持 `.monitor-writer.lock`；本轮未为加锁重启现役采集，精确 Worker PID 与 OS 启动身份同时阻止旧进程过渡期的旁路。真实再次启动正式 `--replay-local` 在 0.065 秒被拒；再次 `--live` 返回原 PID。[重复写入拒绝证据](../runtime/tests/dual-engine-v2-20261102/live-duplicate-writer-verification.json)保留。不要手动删锁或改 PID。运行正式回放前先停止实时采集；隔离测试使用项目内其他 `--state-dir`。

当前状态入口：`live_monitor_v2/state/heartbeat.json`、`daemon_supervisor.json`、`daemon_worker.json`、`daemon_supervision.json`。运行日志为同目录 `daemon-live.log`、`daemon-supervisor.log`。这几个入口均只保留在本机；关闭当前聊天不会代替安全停止命令。

## 接口与测试

V2 独立接口前缀 `/api/live-monitor-v2/*`：summary、signals详情、mark-reviewed、export-to-strategy。详情返回冻结行情与 9MA、两引擎诊断、MTF 和 enriched draft。导出使用实际 `store.Store`，锁下 `add_sample(idempotent=True, source_match=...)`；缺少目标策略直接报错，不静默改投其他策略。默认 pending，不根据回放盈亏代填成功。客户端不能提交伪造行情、源字段或任意样本；Host/Origin、JSON 与随机安全令牌校验保护写入。没有真实点击导出，就不向正式策略库写测试样本。

55 项合并 Python 检查全部通过，用时 20.092 秒，覆盖共享因果时钟、V5、真实 HTTP 与隔离 Store、并发导出、冻结不变、事务中断恢复、缓存前缀/未来扰动、SDK窗口缺口与无新增闭柱路径。[完整测试日志](../runtime/tests/dual-engine-v2-20261102/final-python-tests.log)。

```sh
.venv/bin/python -B -m unittest live_monitor_v2.test_live_monitor_v2 e08_backtest.test_dual_engine_mtf -v
```

运行统一禁止 Python 字节码写入受保护生产目录。原任务书将 vendor 写为 `research-ui/vendor/`、将 Store 写为 `StrategyStore`，实际只读路径为 `research-ui/static/vendor/lightweight-charts.js`、实际类为 `store.Store`，均按现役接口适配，没有为符合文案去修改生产模块。

## 未完成项与同步状态

- 固定 400 根正式窗口没有 double；真实历史案例与全历史 25 次统计单列，不能冒充该窗口验收。
- 第五节全目录 Git 空输出不满足；受保护 V1/AES 前后不变与两个获准静态接点分别记录，其他并行变化未擅自归因。
- 训练与模板的历史可得性未消除，严格时间样本外、统计显著性、稳健性、真实交易与账户收益未验证。MTF 未显示总表或小周期优势。
- 真实 SDK 单轮及两次连续计划轮通过；长期网络故障、全部自动重连与生产停止重启场景未完整实测。本轮保持已启用进程运行，没有为补测去中断现役采集。
- 本次没有 commit、push 或发布。源码/文档在本地工作区；状态、快照、个人复盘备注及运行日志均本机保留。以后同步继续遵守根需求中的已有范围和排除规则。
