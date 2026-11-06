# 实时信号监控（`/live_monitor/`）与研究台实时复盘功能 · 施工设计蓝图

> **创建日期**：2026-11-02  
> **文档定位**：本文件为「阶段三：天勤每 5 分钟实时信号巡航 + 虚拟持仓跟踪 + 研究台可视化复盘与人工纠偏」的**完整施工规范（Implementation Blueprint）**。任何后续接手的 Agent 均可直接按本文档逐步施工，无需重新探索需求。  
> **关联策略规范**：[`STR-LIB-0002_e08_MA-K-SYN_扇形相位与深度自适应共振策略.md`](../shotcut/strategy-library/STR-LIB-0002_e08_MA-K-SYN_扇形相位与深度自适应共振策略.md)  
> **关联回测实现**：[`e08_backtest/engine.py`](../e08_backtest/engine.py)、[`e08_backtest/run_p_fixed_comparison.py`](../e08_backtest/run_p_fixed_comparison.py)

---

## 一、 已敲定的核心产品与架构共识

1. **目录位置**：
   - 在项目根目录下新建 [`/live_monitor/`](../live_monitor) 存放实时监控与虚拟持仓账本脚本及实时状态文件。
   - **Python 运行环境隔离**：
     - `/live_monitor/` 监控进程使用天勤采集环境：`runtime/venvs/collectors/bin/python`（已装 `tqsdk 3.10.2`）。
     - `/research-ui/` 网页端沿用研究台环境：`.venv/bin/python`（或 `runtime/venvs/research/bin/python`），通过读取 `/live_monitor/state/` 下的 JSON 文件实现零耦合通信。
2. **天勤连接与轮询机制**：
   - **方案 A（常驻单连接 + 每 5 分钟对齐唤醒）**：启动时通过 [`data-collection-route/tianqin/credentials.py`](../data-collection-route/tianqin/credentials.py)（或命令行交互/环境变量）登录一次 `TqApi(TqSim(), auth=TqAuth(...))` 并保持连接。
   - **对齐时钟**：每到 5 分钟整数倍时刻后的第 3~5 秒（如 `:00:04, :05:04, :10:04, :15:04...`）唤醒评估；非交易时段或已完成柱时间戳未更新时直接跳过（幂等去重）。
   - **严禁未来函数**：对 `api.get_kline_serial(symbol, duration_seconds, data_length=300)` 返回的序列，**永远剔除最后一根正在形成的 K 线（`iloc[:-1]`）**，仅以刚闭合的倒数第二根已完成柱 `t` 作为最新评估柱。
3. **监控标的池（9 个标的）与监控周期（3 个周期 = 27 个槽位）**：
   - **标的池（7 大实证高胜率品种：7 个加权指数 + 2 个在库主力合约）**：
     1. `KQ.i@DCE.p`（棕榈油加权指数）
     2. `DCE.p2701`（棕榈油 P2701 主力合约）
     3. `KQ.i@INE.sc`（原油加权指数）
     4. `KQ.i@SHFE.ru`（天然橡胶加权指数）
     5. `KQ.i@DCE.lh`（生猪加权指数）
     6. `KQ.i@SHFE.br`（丁二烯橡胶加权指数）
     7. `KQ.i@DCE.jm`（焦煤加权指数）
     8. `KQ.i@CZCE.OI`（菜籽油加权指数）
     9. `CZCE.OI701`（菜籽油 OI2701 主力合约）
   - **监控周期**：`5m`（300s）、`15m`（900s）、`30m`（1800s）。
4. **双层信号分级（Tier 1 正式建仓 + Tier 2 观察哨）**：
   - **Tier 1（`tier = "tier1_action"`，正式虚拟建仓信号）**：
     - 完整满足 `6_adaptive_depth_sync`（`E1-E5` 顺势骨干与有向扇宽塌缩回弹 + 浅回调用 `MA3+MA5` / 深下影线回调用 `MA5+MA10` 同步拐头 + 关键 K 线 `T1a/T1b/T2` + 未被 `chase_consec_veto` 拦截）。
     - **同品种同周期单笔持仓锁死**：若当前 `symbol + timeframe` 已有 `OPEN` 状态的虚拟持仓，不重复叠加开仓（可在日志记为持仓中跳过）。
   - **Tier 2（`tier = "tier2_watch"`，形态观察哨，仅展示与复盘，不建虚拟仓）**：
     - 情形 A（`watch_reason = "blocked_by_chase_veto"`）：环境与关键 K 均满足，但因连三阳/连三阴（`consec_bull >= 3`）被防追高规则拦截；
     - 情形 B（`watch_reason = "env_ready_awaiting_key_k"`）：`E1-E7`（含深度自适应均线同步拐头）全部到位，且当柱为顺势柱（$C'_t > O'_t$），但实体/突破幅度差一点未达 `T1a/T1b/T2`。
5. **虚拟持仓自动跟踪（Paper-Position Tracker）**：
   - 離场规则采用 **`default_plus_ma3x5`**：
     1. `MA3` 反向交叉 `MA5`（多头 $MA_3[t] < MA_5[t]$，空头 $MA_3[t] > MA_5[t]$）；
     2. 盘中/收盘触及 `-5%` 硬止损；
     3. 浮盈曾达 `+2%` 后，触发保本（`0%`）或最高浮盈回撤 `50%` 止盈。
6. **研究台「实时信号复盘」专属功能**：
   - 在研究台顶部导航栏新增「**实时监控复盘**」视图模式（或独立抽屉面板 + 图表联动）。
   - 展示实时信号列表（支持筛选 Tier 1 / Tier 2、持仓中 / 已平仓）。
   - **点击任意一条信号**：
     1. 自动加载该信号触发时保存的 **300 根冻结 K 线快照**（即使 `market-data/` 尚未跑日终采集也能 100% 完整出图、还原全部 9 条均线）；
     2. **图表自动高亮机器判据**：
        - 高亮顺势背景均线（`MA20 / MA35 / MA60` 在 `[\tau_p, t]` 区间的 `trend_context` 片段）；
        - 高亮本次同步拐头的 S 线/快线（浅回调高亮 `MA3 + MA5` 在 `[\tau_m - 2, t]` 的拐头段；深回调高亮 `MA5 + MA10` 的拐头段，角色为 `pullback_end_evidence`）；
        - 标出机器判定的**回调结束点 / 入场信号柱 `t`**（以及若已平仓的离场柱）；
     3. **支持人工直接修改与补画线保存**：
        - 用户若认为“真正的买点应该在前 2 根 K 线”或“应该画 `MA20`”，可直接在图上用画笔增删均线片段、重设回调结束点/入场点，并点击**「采纳/修正并存入入场样本库（`STR-V2-0012`）」**，实现从实时监控到样本沉淀的闭环！

---

## 二、 目录与文件结构设计

```text
项目根目录/
├─ live_monitor/
│  ├─ IMPLEMENTATION_PLAN.md        # 本施工设计文档
│  ├─ config.json                   # 监控标的池、周期、轮询间隔、策略参数配置
│  ├─ signal_detector.py            # 纯函数：基于 300 根已完成柱计算 Tier1/Tier2 信号与高亮几何坐标
│  ├─ paper_ledger.py               # 虚拟持仓账本管理（建仓、每5分钟盯市更新 MFE/MAE、触发离场结算）
│  ├─ monitor_daemon.py             # 常驻天勤监控主程序（对齐5m时钟、拉取K线、调用detector与ledger、写看板）
│  ├─ test_live_monitor.py          # 离线单元测试（用本地历史数据模拟 5m 步进，验证信号、快照与账本闭环）
│  └─ state/                        # 实时状态与快照落盘目录（供研究台直接读取）
│     ├─ heartbeat.json             # 监控进程心跳、最后巡检时间、27个槽位最新K线时间
│     ├─ signals_index.json         # Tier 1 + Tier 2 信号总索引列表（按时间倒序）
│     ├─ positions.json             # 当前 OPEN 虚拟持仓 + 历史 CLOSED 交易明细
│     ├─ 实时监控看板.md             # 自动刷新的 Markdown 人类可读看板
│     └─ snapshots/                 # 每个信号对应的 300 根 K 线冻结快照 JSON
│        └─ <signal_id>.json        # 格式与 research-ui data_adapter.bars() 完全兼容
```

---

## 三、 第一部分施工细则：后端实时监控（`/live_monitor/`）

### Step 1.1：`live_monitor/config.json` 标准配置

```json
{
  "schema": "e08_live_monitor_config/v1",
  "poll_align_seconds": 5,
  "kline_length": 300,
  "timeframes": ["5m", "15m", "30m"],
  "symbols": [
    {"symbol": "KQ.i@DCE.p",  "contract_id": "tianqin:KQ.i@DCE.p",  "name": "棕榈油加权指数"},
    {"symbol": "DCE.p2701",   "contract_id": "tianqin:DCE.p2701",   "name": "棕榈油 P2701"},
    {"symbol": "KQ.i@INE.sc", "contract_id": "tianqin:KQ.i@INE.sc", "name": "原油加权指数"},
    {"symbol": "KQ.i@SHFE.ru","contract_id": "tianqin:KQ.i@SHFE.ru","name": "天然橡胶加权指数"},
    {"symbol": "KQ.i@DCE.lh", "contract_id": "tianqin:KQ.i@DCE.lh", "name": "生猪加权指数"},
    {"symbol": "KQ.i@SHFE.br","contract_id": "tianqin:KQ.i@SHFE.br","name": "丁二烯橡胶加权指数"},
    {"symbol": "KQ.i@DCE.jm", "contract_id": "tianqin:KQ.i@DCE.jm", "name": "焦煤加权指数"},
    {"symbol": "KQ.i@CZCE.OI","contract_id": "tianqin:KQ.i@CZCE.OI","name": "菜籽油加权指数"},
    {"symbol": "CZCE.OI701",  "contract_id": "tianqin:CZCE.OI701",  "name": "菜籽油 OI2701"}
  ],
  "target_strategy_id_for_review": "STR-V2-0012"
}
```

### Step 1.2：`live_monitor/signal_detector.py` 信号与高亮坐标生成

直接复用 [`e08_backtest/engine.py`](../e08_backtest/engine.py) 的 `prepare_series` 与 [`e08_backtest/run_p_fixed_comparison.py`](../e08_backtest/run_p_fixed_comparison.py) 的 `6_adaptive_depth_sync` 逻辑，针对最新一根已完成柱 `t = n - 1`（或回扫最近未登记的柱）输出结构化信号对象。

**关键要求——自动生成机器高亮几何信息（`machine_highlights`）**：
当在索引 `t` 检测到信号（多头 `s = +1` 或空头 `s = -1`）时，除了记录指标数值外，必须把**机器看到的均线区间与关键 K 线**转化为研究台原生支持的标注格式：
1. **同步拐头均线段（对应研究台 `pullback_end_evidence` 红色/橙色高亮笔）**：
   - 若为浅回调分支（`branch == "shallow_ma3_ma5"`）：提取刚刚发生斜率由负转正（或同步向上）的 `MA3`、`MA5`（以及若同步拐头的 `MA10`），起点为 `bars[max(0, tau_m - 2)]["time"]`，终点为 `bars[t]["time"]`。
   - 若为深回调分支（`branch == "deep_ma5_ma10"`）：提取同步拐头的 `MA5`、`MA10`（及 `MA20`），起点为 `bars[max(0, tau_m - 2)]["time"]`，终点为 `bars[t]["time"]`。
2. **趋势背景均线段（对应研究台 `trend_context` 蓝色高亮笔）**：
   - 提取 `MA20`、`MA35`、`MA60` 从扇宽峰值柱 `bars[tau_p]["time"]` 到当前信号柱 `bars[t]["time"]` 的片段。
3. **预设草稿结构（`prefilled_sample_draft`）**：
   ```json
   {
     "purpose": "entry",
     "research_object": "ma",
     "contract_id": "tianqin:KQ.i@DCE.p",
     "symbol": "KQ.i@DCE.p",
     "timeframe": "15m",
     "direction": "long",
     "main_judgment_time": 1793284200,
     "entry_time": 1793284200,
     "ma_segments": [
       {
         "id": "live-sync-ma3",
         "period": 3,
         "start_time": 1793281500,
         "end_time": 1793284200,
         "annotation_role": "ma_attention",
         "semantic_role": "pullback_end_evidence",
         "note": "机器识别：浅回调 MA3 同步向上拐头"
       },
       {
         "id": "live-sync-ma5",
         "period": 5,
         "start_time": 1793281500,
         "end_time": 1793284200,
         "annotation_role": "ma_attention",
         "semantic_role": "pullback_end_evidence",
         "note": "机器识别：浅回调 MA5 同步向上拐头"
       },
       {
         "id": "live-bg-ma20",
         "period": 20,
         "start_time": 1793260000,
         "end_time": 1793284200,
         "annotation_role": "ma_attention",
         "semantic_role": "trend_context",
         "note": "机器识别：MA20>MA35>MA60 顺势骨干"
       }
     ],
     "note": "[实时监控信号] 6_adaptive_depth_sync | T2 回调突破 | 浅回调 MA3+MA5 共振 | E_t 塌缩比 0.38"
   }
   ```
   > **为什么这样设计？** 因为这个结构与研究台现有的 `state.draft` 和 `ma_annotations.py` **100% 同构**！前端加载这个信号时，只需把 `prefilled_sample_draft` 注入研究台当前草稿，图表就会**自动画出所有高亮均线段、标出回调结束点和入场点**，而且你直接用鼠标点快捷键 `1/2/3` 就能在上面改入场点、删改均线，然后直接按 `S` 保存为正式样本！

### Step 1.3：快照保存格式（`live_monitor/state/snapshots/<signal_id>.json`）

每当产生一条信号（或所关联虚拟持仓仍在更新直至平仓），将该 `symbol + timeframe` 的 300 根已完成 K 线按研究台 `data_adapter.bars()` 相同的格式写入 `live_monitor/state/snapshots/<signal_id>.json`：
- 每根 K 线包含：`time`（上海墙上时钟转 UTC epoch 秒，调用 `data_adapter._epoch_shanghai_wall_clock` 规则）、`source_time`（`YYYY-MM-DDTHH:MM:SS+08:00`）、`open`、`high`、`low`、`close`、`volume`、`open_interest`、`is_complete: true`、`gap_before: false`。
- 同时按 `MA_PERIODS = [3, 5, 10, 20, 35, 50, 60, 120, 168]` 预计算好 `ma` 字典，这样研究台前端加载该快照时零延迟直接渲染。
- 当持仓处于 `OPEN` 状态直至 `CLOSED` 后的 5 根 K 线内，每次轮询同步追加新走完的 K 线到该快照中，方便复盘时既能看到入场前，也能看到入场后的真实走势与平仓点。

### Step 1.4：`live_monitor/paper_ledger.py` 与 `实时监控看板.md`

- 维护 `live_monitor/state/positions.json`，包含 `open_positions` 与 `closed_positions`。
- 每 5 分钟对 `open_positions` 检查最新已完成柱 `b`：
  - 更新 `current_price`、`unrealized_return_pct`、`mfe_pct`（最大浮盈）、`mae_pct`（最大浮亏）、`hold_bars`、`breakeven_armed`（是否已触达 `+2%`）。
  - 检查是否触发 `-5%` 止损、`+2%` 保本 / `50%` 利润回撤、或收盘 `MA3` 反向交叉 `MA5`。若触发，标记 `status = "CLOSED"`，记录 `exit_time`、`exit_price`、`exit_reason`（并在对应信号对象的 `exit_marker` 中写入平仓柱时间戳，供研究台图表绘制离场标记）。
- 每次更新后重新生成 `live_monitor/state/实时监控看板.md`。

---

## 四、 第二部分施工细则：研究台「实时信号复盘」功能（`/research-ui/`）

### Step 2.1：遵守 `AGENTS.md` 依赖边界红线

- **严禁破坏**：不删除或改变 `server.py` 中的 `api/aesthetic` 转发、静态文件列表里的 `/aesthetic.html`、`/aesthetic.js` 以及 `aesthetic()` 方法；不改动 `strategy-research-v2/AES-审美复核/`。
- 修改后必须运行：`cd research-ui && ../.venv/bin/python -m unittest tests.test_aesthetic_features tests.test_aesthetic_loop`。

### Step 2.2：`research-ui/server.py` 新增只读/转存 API 接口

在 `research-ui/server.py` 中新增一套轻量接口 `/api/live-monitor/...`：

1. **`GET /api/live-monitor/summary`**：
   - 读取 `PROJECT / "live_monitor" / "state"` 下的 `heartbeat.json`、`signals_index.json`、`positions.json`。
   - 返回监控心跳状态、信号列表（含 Tier 1 / Tier 2 标签、当前持仓浮盈或已平仓结果、是否已被人工复盘保存过 `reviewed_sample_id`）。
2. **`GET /api/live-monitor/signals/<signal_id>`**：
   - 读取 `live_monitor/state/snapshots/<signal_id>.json` 的冻结 K 线与均线数据，以及该信号的 `prefilled_sample_draft`（含机器自动识别的 `ma_segments`、`main_judgment_time`、`entry_time`、`exit_marker`）。
   - 调用 `ma_annotations.enrich_ma_segments()` 为机器识别的 `ma_segments` 补齐精确坐标点，直接返回给前端渲染。
3. **`POST /api/live-monitor/signals/<signal_id>/save-reviewed-sample`**：
   - 接收用户在研究台图表上**确认或修改后**的标注数据（比如用户把入场点往前移了 2 根 K 线、或增删了某条 S 均线高亮、填写了复盘备注与好/坏评价）。
   - 将该信号连同其冻结快照 `dataset_snapshot` 保存为目标入场策略（默认 `STR-V2-0012_入场研究_S-Trend-Pullback-Resume`）下的一个正式样本，并在 `signals_index.json` 中将该信号标记为 `reviewed = true, saved_sample_id = "<新样本ID>"`。

### Step 2.3：前端界面改造（`research-ui/static/index.html`、`app.js`、`styles.css`）

1. **顶部/左侧入口**：
   - 在研究台顶部操作栏增加一个醒目按钮：**`📡 实时信号复盘 (N)`**（显示未复盘的实时信号数量）。
2. **实时信号清单面板**：
   - 点击开启后，在侧边栏（或顶部折叠抽屉）列出最近触发的实时信号卡片：
     - 显示：`[Tier 1 建仓 / Tier 2 观察]`、`合约名 + 周期`（如 `棕榈油 P2701 · 15m`）、`方向（做多/做空）`、`信号时间`、`分支类型（浅回调 MA3+MA5 / 深回调 MA5+MA10 + T2）`、`当前状态（持仓浮盈 +0.85% / 已平仓 +2.10% / 已人工复盘）`。
3. **一键跳转与高亮复现**：
   - 点击清单中的某条信号：
     1. 自动切换到入场均线研究画布，直接加载该信号的实时快照 K 线（无需等待正式库更新），并将视图精准居中定位到信号柱 `t` 附近（前 80 根 + 后 30 根）；
     2. **自动点亮机器高亮**：
        - 图表上直接用粗高亮线展示机器抓到的**拐头均线（如 `MA3 + MA5`）**与**顺势背景均线（`MA20 / MA35 / MA60`）**；
        - 在信号柱 `t` 上自动标出**机器回调结束点 & 入场点标记**（若已触发 `MA3×MA5` 离场，同时用虚线/图标标出机器离场柱）；
        - 右侧面板展示机器当时的诊断卡片（有向扇宽峰值 $P_t$、塌缩谷底 $\min E$、回弹幅度、关键 K 类型）。
4. **人工纠偏与补画线闭环**：
   - 用户看图后：
     - 如果完全认同机器买点 $\to$ 直接点**「✅ 认可机器买点并存入样本库」**；
     - 如果觉得买点不对或均线不对 $\to$ 直接用现有的快捷键 `1`（趋势笔）、`2`（S 拐头笔）、`3`（回调结束/入场判断点）在图上点选你认为真正更合适的那根 K 线或均线，写一句复盘批注（如*“机器等 T2 阳线进晚了 1 根，前一根下影线企稳处更好”*），然后点**「✏️ 保存人工修正样本」**。

---

## 五、 分步施工与验证清单（已全部完成并验收）

- [x] **阶段 A：搭建 `/live_monitor/` 核心模块与离线回放验证**
  - [x] A1. 创建 `live_monitor/config.json` 与 `live_monitor/signal_detector.py`（实现 Tier 1 / Tier 2 识别 + `machine_highlights` 均线段自动提取）。
  - [x] A2. 创建 `live_monitor/paper_ledger.py`（实现单笔锁仓、每 5 分钟盯市 MFE/MAE 更新、`default_plus_ma3x5` 自动平仓与 `实时监控看板.md` 生成）。
  - [x] A3. 创建 `live_monitor/monitor_daemon.py`（支持 `--once` 单次巡检、`--replay-local` 本地历史模拟生成测试信号、以及默认常驻每 5 分钟天勤巡检模式）。
  - [x] A4. 运行 `live_monitor/test_live_monitor.py`（通过），并用 `--replay-local --lookback-bars 600` 在 `live_monitor/state/` 下生成了最近 15 条真实信号（6 条 Tier 1 行动信号、9 条 Tier 2 形态观察）与 320 根居中快照，以及 5 笔完整虚拟平仓记录。
- [x] **阶段 B：打通 `/research-ui/` 实时信号复盘面板与高亮修正**
  - [x] B1. 创建 `research-ui/live_monitor_bridge.py` 并在 `research-ui/server.py` 中添加 `/api/live-monitor/summary`、`/api/live-monitor/signals/<id>`、`/api/live-monitor/signals/<id>/save-reviewed-sample`、`/api/live-monitor/signals/<id>/mark-reviewed` 接口。
  - [x] B2. 在 `research-ui/static/index.html`、`app.js`、`live-monitor.js`、`styles.css` 中添加顶部「📡 实时信号复盘」入口、信号筛选卡片面板、点击一键跳转冻结快照、自动高亮拐头均线段（`MA3+MA5` 或 `MA5+MA10`）与顺势均线段（`MA20/35/60`）及入场/虚拟离场锚点、支持人工画笔微调后一键存入 `STR-V2-0012` 样本库。
  - [x] B3. 运行研究台回归与桥接测试：`cd research-ui && ../.venv/bin/python -m unittest tests.test_live_monitor_bridge tests.test_aesthetic_features tests.test_aesthetic_loop`（30 项测试全部 OK），并重启 `127.0.0.1:8780` 现役服务，实测 `/`、`/aesthetic.html`、`/api/live-monitor/summary` 均返回 HTTP 200。
- [x] **阶段 C：启动脚本与使用说明**
  - [x] C1. 在 `live_monitor/` 下提供一键启动脚本 `live_monitor/start_live_monitor.sh`。
- [x] **阶段 D：多周期分形穿透演进（Top 5 黄金对撞周期对落地）**
  - [x] D1. 创建 `live_monitor/fractal_detector.py`，实现宏观顺势定势（60m/120m/1d）+ 微观遇阻拒止扣扳机（3m/15m/30m）+ 微观极值尖端结构止损（极值 ± 1 tick）。
  - [x] D2. 更新 `config.json`，配置排名前 5 的王牌组合：🥇 `60m -> 15m`（日内主力，PF 1.50）、🥈 `10m -> 3m`（敏捷起爆，PF 1.48）、🥉 `120m -> 30m`（隔夜波段，PF 1.47）、`1d -> 30m`（日线大波段，PF 1.46）、`120m -> 15m`（深度穿透，PF 1.44）。
  - [x] D3. 在 `paper_ledger.py` 中引入 `structural_stop` 真实止损撮合；在 `monitor_daemon.py` 中接入本地回放与天勤实时监控的跨周期评估。
  - [x] D4. 更新 `research-ui`（`live-monitor.js` 与 `live_monitor_bridge.py`），提供 `🔥 跨周期穿透` 筛选标签与专属微观图表联动；测试回归全部通过。
