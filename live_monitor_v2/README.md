# 独立双引擎监控 V2

V2 仅用于研究、冻结信号和虚拟成交，不执行真实订单。现有研究台的监控面板负责切换 V1 / V2；V2 后端独立绑定 `127.0.0.1:8781`，不会重启研究台 `8780`。


当前策略版本为 `role_split_ma20_order_v1`。本机于 UTC `2026-11-03 04:48:19` 切换；首轮真实行情巡检完成 90/90 槽，UTC 04:50:27 心跳为 `ok`。独立 400 根回放为 2145 信号（108 行动、2037 观察），不计入新实时账本。切换时的新实时信号及仓位均为 0，属于正常结果。

本轮证据位于 [`runtime/tests/v2-role-revision-20261103T042819Z/`](../runtime/tests/v2-role-revision-20261103T042819Z/)：`replay-verification.json` 记录 2145 份冻结证据检查，`live-verification.json` 记录实际行情/API/版本/资源/保护检查，`legacy-state-before/` 为安全停机后的旧状态克隆。回退入口已准备并通过静态审查，未做真实回退演练；不把它写成已演练恢复。

当前分工规则：

- 5m / 10m / 15m / 30m 只允许 B 触发行动；A 同柱同向同时触发时标记 double，A 单独触发为观察。
- 60m 及以上受支持研究周期只允许 A 触发行动，B 单独触发为观察。1m / 3m 不允许本分工策略行动。
- 5m / 10m 对齐最近已闭 60m；15m / 30m 对齐最近已闭 240m。大周期需连续 60 根合法无缺口柱，MA20 三柱变化同向，且 MA20 / MA35 / MA60 严格同向排列；不要求近期审美高分，也不额外要求收盘价位于 MA20 一侧。中大周期不叠加更高周期。
- 生产仍为 15 来源 × 原六周期 = 90 槽；10m、1m / 3m、日线及以上仅用于独立研究扩展。
- 同柱两个方向均通过主引擎角色和大周期条件时，两边均为观察；只有非主引擎反向观察信号不否决主引擎。
- 正式 CLI 不调用旧 `scorer_v5_adapter.py` 通用接口；该接口仅保留历史兼容。
- 模型与 81 份 K 模板完整冻结于 `runtime/policies/role_split_ma20_order_v1/frozen_resources.json`；配置和账本清单绑定其指纹，缺失或变化直接停止，不回退到最新模型。心跳及快照来源保留完整资源身份。
- 新信号身份、冻结快照、虚拟仓位和心跳包含策略版本。API 启动时校验活动指针、账本和代码版本一致，写入复盘或导出前再次核对活动版本。旧 API 不得在切换后继续写旧版本。

从项目根目录运行：

```sh
live_monitor_v2/start_live_monitor_v2.sh
```

后端读取活动版本指针，不向实时账本自动填入历史回放。随后打开现有研究台 `http://127.0.0.1:8780`，在监控面板切换 V2。

其他操作使用独立模式：

```sh
# 本地历史回放；固定写入独立 runtime/replay-role_split_ma20_order_v1，禁止写实时账本
live_monitor_v2/start_live_monitor_v2.sh --replay
# 已配置天勤凭据时，只读采集一轮
live_monitor_v2/start_live_monitor_v2.sh --once
# 已配置天勤凭据时，启用项目内后台托管，按5分钟边界持续轮询
live_monitor_v2/start_live_monitor_v2.sh --live
# 全部核心/HTTP/隔离导出测试
.venv/bin/python -B -m unittest live_monitor_v2.test_live_monitor_v2 -v
```

凭据通过现有天勤解析器读取：优先复用完整 `TQ_AUTH_USERNAME` / `TQ_AUTH_PASSWORD`；其次使用 `TQ_CREDENTIALS_FILE` 指定的既有本机文件，未指定时采用已授权的 `data-collection-route/新建文本文档.txt`。不复制凭据。缺少凭据时报告错误，不弹出交互输入，不把账号和密码写入 V2 状态。轮询使用 `TqSim` 与行情接口，不调用订单接口。2026-11-02 已通过现役本机凭据完成真实 SDK 单轮接收，90/90 槽就绪，证据见 `state/sdk-verification-existing-route/verification-result.json`。这不代表连续后台运行、断线恢复或长期行情稳定性已验证。最初使用错误默认入口导致的安全失败记录保留在 `state/sdk-verification/`。

原始 A/B 触发只读调用 `e08_backtest/dual_engine.py`；当前行动分工和大周期门槛由 `strategy_policy_v3.py` 统一提供给监控与独立回测。配置为实际目录中的 15 个指数来源、6 个周期；其中包含 14 个期货加权指数与 `SSE.000852`。若天勤账号不支持某来源，心跳会显示对应槽位不可用，不能视作完整巡检。

信号柱收盘是研究样本的入场参考，虚拟成交使用信号确认后的下一个可执行开盘。尚无后续柱时保持待成交，绝不以尾柱收盘补成交。回撤止损只用此前完成柱的峰值；收盘触发的回撤或均线反交叉，等待可执行开盘。

缺口前尚未成交的订单取消。在仓遇到缺口或非法行情时，冻结为待复核，不跨缺口补造退出。纸账状态会保留这一事实，不能将待复核仓位当作已完成交易。逐笔价格收益不含成本，也不等于账户收益。

每个信号冻结当时最多 300 根已完成柱，不续写未来行情；9 条均线从完整前缀计算后裁切。重复回放不会重写快照、复盘备注或重复建仓。账本使用跨进程锁和可恢复事务日志，在索引与持仓写入中断后，读入前先恢复同一笔事务。所有状态、测试夹具和证据均位于此目录。


## 实时采集的安全管理

用户于 2026-11-02 明确要求启用 V2 每五分钟实时更新。本机采用项目内独立 Supervisor 与唯一 Worker，退出当前聊天或终端后仍由本机进程继续运行。没有安装开机启动项，没有修改全局配置。Supervisor 仅负责自己的 Worker；异常退出后按 5 秒至 300 秒的退避重试，并把状态写入本目录。没有宣称已经验证每种断线恢复场景。

```sh
live_monitor_v2/start_live_monitor_v2.sh --live    # 启动；已运行时返回原实例
live_monitor_v2/start_live_monitor_v2.sh --status  # 核对Supervisor、Worker和心跳
live_monitor_v2/start_live_monitor_v2.sh --stop    # 请求安全停止V2采集，等待退出
live_monitor_v2/start_live_monitor_v2.sh --restart # 先安全停止，再加载当前代码启动
```

启动回执中的“存活”表示进程已经启动。首轮登录、订阅与检测仍需时间；以 `heartbeat.json` 的 `mode=live_tianqin_5m_daemon`、完整 90 槽、`status=ok` 判断首轮行情接收。后续检查 `cycle`、`poll_started_at`、`poll_elapsed_seconds` 与 `next_poll_due_utc`。正常休市即使没有新增闭柱，也持续更新心跳；已处理的槽位跳过检测适配、均线重算和账本事务。

当前正式状态由 `state/active_strategy.json` 指向 `state/versions/role_split_ma20_order_v1/`；根 `state/` 的旧信号、持仓、已阅和导出引用原样保留，仅根目录管理元数据和日志继续由管理器更新。新实时账本只接纳 `signal_close_time > live_start_utc` 的信号。400 根历史回放独立保存在 `runtime/replay-role_split_ma20_order_v1/`，不迁入实时仓位。

正式状态只允许一个行情写入者。运行期间，直接执行正式 `--replay-local` 或 `--once` 会被拒绝；隔离测试可显式指定项目内其他 `--state-dir`。正式活动状态即使已经停止采集，也拒绝历史回放。不要手动删锁、改PID或并行启动另一个采集进程。

`state/daemon_supervisor.json`、`daemon_worker.json` 与 `daemon_supervision.json` 保存本机身份和监督状态；`state/daemon-live.log` 与 `daemon-supervisor.log` 为运行日志。安全停止先向自己的 Worker 发送退出请求。若需要强制收尾，账本在下一次读取前用事务日志恢复，避免信号与持仓只写入一半。所有这些文件均被本目录 `.gitignore` 排除。

历史 400 根回放在启用实时之前已冻结独立收据，入口为 `runtime/tests/dual-engine-v2-20261102/replay-400/verification-summary.json`（相对项目根目录）。正式状态此后会随真实行情更新，当前面板数量与该历史时刻不必相同。
