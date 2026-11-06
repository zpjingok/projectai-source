# Codex 施工任务书：双引擎（审美打分器 + `e08` 自适应共振）联立回测与独立 `live_monitor_v2` 建设规范

## 2026-11-02 现行执行补充：沿用研究台入口并启用 V2 实时轮询

来源：用户在本轮施工中后续明确要求“在既有 8780 研究台监控面板切换 V1 与 V2”，随后明确要求“现在启用 V2 实时轮询，每 5 分钟更新”。本节保留原任务书全部原文，仅覆盖下方与最新指示冲突的入口和对应隔离检查。

- 现行用户入口是既有 `http://127.0.0.1:8780` 的监控面板，支持 V1 / V2 切换。原第四节“另建独立监控网页”不再作为现行交付要求；`8781` 保留为独立 V2 API 后端，接口前缀为 `/api/live-monitor-v2/*`。
- 为接入既有入口，用户授权最小修改两个现役静态接点：`research-ui/static/app.js` 和 `research-ui/static/live-monitor.js`。V1 保留默认入口、原 API、原状态和原导出路径；V2 使用独立 `live_monitor_v2/state/`。本补充不授权修改 V1 检测器、账本、采集守护、桥接或状态，也不授权修改研究台 Python 主服务、每日审美生产包或 AES 记录。
- 原第五节 `git status --porcelain live_monitor/ research-ui/`“必须为空”不能继续用作整个工作区的验收结论：上述两个静态接点属于本轮获准变化，工作区另有并行既有改动。现行检查应分别记录本轮具体改动和受保护对象的前后证据，不把其他并行变化归入本任务，也不宣称整个 `research-ui/` 零改动。
- V2 实时采集由项目内独立 Supervisor 与单一 Worker 托管，每五分钟按闭柱巡检；保留安全停止、状态核对与重启入口。不创建开机启动，不修改全局配置。正式状态禁止回放、单轮采集与实时采集并发写入；隔离状态可用于测试。启用前先冻结本地 400 根回放收据，再记录真实 SDK、连续轮询和现役页面的实际核验结果。
- 当前需求和实际结果的唯一交接入口为 [`handoff/dual-engine-live-monitor-v2.md`](handoff/dual-engine-live-monitor-v2.md)。历史回放、真实共振案例、真实实时采集与交易有效性分别记录，不互相冒充。未经用户指示，本轮不提交或推送 GitHub。

---


> **创建日期**：2026-11-02  
> **编写者**：Argon（供 Codex 直接按本规范施工，待后续 Argon 额度恢复后复核审查）  
> **关联前置报告**：
> - [`e08_backtest/README_回测报告_每日审美打分器入场.md`](./e08_backtest/README_回测报告_每日审美打分器入场.md)
> - [`e08_backtest/README_回测报告_天勤15品种全宇宙.md`](./e08_backtest/README_回测报告_天勤15品种全宇宙.md)
> - [`shotcut/strategy-library/STR-LIB-0001_影响力K线与均线动态共振策略.md`](./shotcut/strategy-library/STR-LIB-0001_影响力K线与均线动态共振策略.md)
> - [`shotcut/strategy-library/STR-LIB-0002_e08_MA-K-SYN_扇形相位与深度自适应共振策略.md`](./shotcut/strategy-library/STR-LIB-0002_e08_MA-K-SYN_扇形相位与深度自适应共振策略.md)

---

## ⛔ 零号铁律：绝对隔离与禁止修改清单（Codex 施工前必读！）

为了确保 Argon 之前完成的现役 `live_monitor`、研究台主服务（`8780` 端口）以及每日审美复核生产模块 **100% 不被破坏、随时可用**，Codex 在施工时**严禁修改或删除以下任何已有文件/目录**：

1. **严禁触碰现役 V1 监控目录与桥接文件**：
   - ❌ 禁止修改 `live_monitor/` 目录下的任何文件（`monitor_daemon.py`、`signal_detector.py`、`paper_ledger.py`、`config.json`、`start_live_monitor.sh`、`test_live_monitor.py`、`live_monitor/state/*`）。
   - ❌ 禁止修改 `research-ui/live_monitor_bridge.py`、`research-ui/static/live-monitor.js`、`research-ui/tests/test_live_monitor_bridge.py`。
2. **严禁触碰研究台主服务与每日审美复核生产包**：
   - ❌ 禁止修改 `research-ui/server.py`、`research-ui/index.html`、`research-ui/app.js`、`research-ui/styles.css`。
   - ❌ 禁止修改 `research-ui/aesthetic/` 下的任何现有文件（可通过 `sys.path` **只读 `import`** 调用 `aesthetic.features`、`aesthetic.candidates`、`aesthetic.k_evidence`、`aesthetic.scorer`）。
   - ❌ 禁止修改 `strategy-research-v2/AES-审美复核/` 下的任何模型或标注文件（只读读取最新模型 JSON）。
3. **所有新代码必须放在以下两个独立位置**：
   - ✅ **回测与打分器改进实验脚本**：放在 `e08_backtest/` 下（新增独立脚本，不破坏原有 `engine.py`）。
   - ✅ **新一代双引擎实时监控器 V2**：新建独立目录 **`live_monitor_v2/`**，使用**独立端口 `8781`**（`http://127.0.0.1:8781`）和**独立接口前缀 `/api/live-monitor-v2/*`**，拥有独立的 `live_monitor_v2/state/` 状态目录，与原 `live_monitor/`（`8780` 端口 `/api/live-monitor/*`）完全物理隔离、互不干扰！

---

## 一、 核心背景：为什么要把「审美打分器」与「`e08` 深度自适应共振」联立？

在 2026-10-30 与 2026-11-02 的两轮天勤全市场（15 个指数品种 × 18 周期 = 270 个数据集，120.2 万根 K 线）客观回测中，我们证明了这两套引擎具备**极强的正交互补性**：

| 维度 | 引擎 A：审美打分器甜区版 (`Aesthetic Sweet Scorer`) | 引擎 B：`e08` 深度自适应共振 (`STR-LIB-0002`) |
|---|---|---|
| **核心数学逻辑** | 39 维逻辑回归打分（`>= 0.85`）+ **贴线黄金甜区（`0 <= close_minus_slow_atr <= 0.8 ATR`）** + `s_present == 1` + **紧凑回调（`1 <= s_pullback_len <= 3`）** + `chase_consec_veto` + 顺势影响力 K 线（`body >= 0.30 ATR` & `占比 >= 0.45`） | `MA20>35>60` 强斜率骨干 + 有向短扇宽 $E_t = (M_5 - M_{20})/\text{ATR}$ 塌缩 $\ge 50\%$ 后回弹 + **浅回调用 `MA3+MA5` / 深下影线回调用 `MA5+MA10` 拐头** + `T1a/T1b/T2` 突破 + `chase_consec_veto` |
| **优势周期** | **`30m / 60m / 120m / 240m / 1d~1w` 中大周期**（`60m~240m` 1,384 笔 PF `1.27`；`1d+` 434 笔胜率 `59.7%`、PF `1.60`） | **`5m / 10m / 15m / 30m` 日内执行小周期**（301 笔累计 `+44.05%`，PF `1.70`，盈亏比 `2.12`） |
| **优势品种** | 在震荡洗盘较多的化工/有色品种（**纯碱 `SA` PF `1.48`、烧碱 `SH` PF `1.64`、沪镍 `ni` PF `1.32`、纸浆 `sp` PF `1.29`**）以及焦煤（`jm` PF `1.42`）、棕榈油（`p` PF `1.37`）上全部盈利（13/15 品种盈利） | 在趋势流畅品种（**原油 `sc` PF `2.81`、生猪 `lh` PF `5.66`、菜油 `OI` PF `4.91`、棕榈油 `p` PF `2.94`、丁二烯橡胶 `br` PF `2.13`**）上爆发力极强 |
| **交易生态位** | **左侧/贴线刚启动潜伏（离 S 线仅 `0 ~ 0.8 ATR`）**，止损小、胜率高，不怕假突破回头洗盘 | **右侧结构确认突破（打穿小平台高点或回调高点）**，一旦走出趋势盈亏比极高（`2.12 ~ 2.80`） |

---

## 二、 任务一：审美打分器 V5 甜区硬约束升级版 (`e08_backtest/scorer_v5.py`)

> **注意**：不修改 `research-ui/aesthetic/scorer.py`，而在 `e08_backtest/scorer_v5.py` 中封装一个包装函数 `score_v5(model, candidate, bar_context)`，供回测与 `live_monitor_v2` 共同调用。

### 1. 原版 V4 打分器的 3 个已知数学缺陷（在 V5 包装器中修正）
1. **缺陷 1（追高惩罚权重在训练中归零）**：
   - 原版 `all-38b9d9ea9ff4b5a9-9c49a1a51def.json` 中 `close_overextended_atr` 的权重为 `0.0`，且 `close_sweet_spot` 上限设在 `1.2 ATR`。实测 `0.8 ~ 1.5 ATR` 区间的交易在棕榈油上狂亏 `-62.02%`（PF `0.77`），`< 0 ATR`（收盘在 S 线下方）狂亏 `-22.59%`（PF `0.24`）。
   - **V5 修正公式**：
     设 $d_{\text{atr}} = \text{features}[\text{"close\_minus\_slow\_atr"}]$：
     - **硬性甜区门控（Sweet-Spot Gate）**：对于可行动信号（Actionable Tier），必须满足：
       $$0.0 \le d_{\text{atr}} \le 0.80 \quad \text{且} \quad \text{features}[\text{"s\_present"}] == 1.0$$
     - **连续打分修正（用于排序与观察级评分）**：
       - 将甜区峰值改在 $0.35\text{ ATR}$，范围 $[0.0, 0.80]$：
         $$\text{sweet\_v5} = \max\left(0.0,\; 1.0 - \frac{|d_{\text{atr}} - 0.35|}{0.45}\right) \quad (0.0 \le d_{\text{atr}} \le 0.80)$$
       - 对 $d_{\text{atr}} > 0.80$ 施加**不可被训练归零的硬性 logit 扣分**：
         $$\Delta z_{\text{overext}} = -1.80 \times \max(0.0,\; d_{\text{atr}} - 0.80)$$
       - 对 $d_{\text{atr}} < 0.0$（尚未站上 S 线）施加硬性 logit 扣分：
         $$\Delta z_{\text{below}} = -2.00 \times (1.0 + |d_{\text{atr}}|)$$

2. **缺陷 2（末期大均线排列底分给长回调抬轿）**：
   - 原版当 `s_pullback_len >= 4` 时，在棕榈油上亏 `-89.95%`。
   - **V5 修正公式**：
     设 $L_{\text{pb}} = \text{features}[\text{"s\_pullback\_len"}]$：
     - **紧凑回调门控（Crisp Pullback Gate）**：`tier1` 行动级信号要求 $1 \le L_{\text{pb}} \le 3$；
     - **连续打分修正**：当 $L_{\text{pb}} > 3$ 时，在 logit $z$ 上施加衰减惩罚：
       $$\Delta z_{\text{pb}} = -0.25 \times \min(10.0,\; L_{\text{pb}} - 3.0)$$

3. **缺陷 3（连三同色追高与微弱十字星伪好 K）**：
   - **连三同色否决（`chase_consec_veto`）**：当柱 $t$ 若同向阳线/阴线已连续 $\ge 3$ 根（`consec_same_color_bars >= 3`），禁止触发 `tier1` 行动信号（降级为 `tier2_watch` 并标注 `blocked_by_chase_veto`）。
   - **顺势影响力 K 线门槛（`impact_k_gate`）**：当柱 $t$ 必须满足：
     $$s \cdot (C_t - O_t) \ge 0.30 \cdot \text{ATR}_{14}(t) \quad \text{且} \quad \frac{s \cdot (C_t - O_t)}{H_t - L_t} \ge 0.45$$

---

## 三、 任务二：多周期（MTF）与双引擎联立回测脚本 (`e08_backtest/run_dual_engine_mtf_backtest.py`)

请 Codex 在 `e08_backtest/` 下编写 `run_dual_engine_mtf_backtest.py`，在**棕榈油加权指数 (`KQ.i@DCE.p`)** 与 **天勤 15 个指数品种**（聚焦 `5m / 10m / 15m / 30m / 60m / 120m / 240m / 1d` 共 8 个实战周期，彻底剔除 `1m / 3m` 噪音周期）上对比以下 **5 种联立模式**：

1. **`Baseline_A_SweetScorer`**：单跑引擎 A（审美打分器 V5 `7_sweet_crisp_impact_k`，`@ >= 0.85`）。
2. **`Baseline_B_e08_Adaptive`**：单跑引擎 B（`e08` 深度自适应共振 `6_adaptive_depth_sync`）。
3. **`Combo_1_Union_Priority`（同周期双引擎并集，共振优先）**：
   - 在 `5m ~ 1d` 每个周期上，若当柱同时触发引擎 A 和引擎 B，标记为 `🌟 double_resonance`；
   - 若仅触发引擎 B（`e08`）或仅触发引擎 A（`SweetScorer`），按各自信号入场（可通过参数测试：`5m~30m` 以 `e08` 为主 + `SweetScorer >= 0.90` 精选补充；`60m~1d` 以 `SweetScorer >= 0.85` 为主 + `e08` 补充）。
4. **`Combo_2_MTF_Highway_Filter`（大小周期顺势共振过滤 —— 严格零未来函数对齐！）**：
   - **大周期跑道（Highway Timeframe）**：对每个小周期（`5m / 10m / 15m / 30m`），映射其对应的大周期背景（例如 `5m/10m -> 60m`，`15m/30m -> 240m`）：
     - **严禁未来函数对齐法则**：在小周期柱 $t$（收盘时间戳 `ts_small`）评估时，**只能读取大周期上 `bar_close_time <= ts_small` 的最近一根已收盘大周期 K 线 $T_{\text{HTF}}$**！绝不能读取包含 `ts_small` 但尚未收盘的当根大周期 K 线！
   - **大周期多空跑道判定（满足其一即为大周期顺势 `HTF_dir == s`）**：
     - 条件 ①：大周期最近 $K=8$ 根已完成柱内，曾出现过同向 `Aesthetic Scorer >= 0.80` 信号，且当前大周期 `MA20` 斜率仍同向（$s \cdot (M_{20}[T] - M_{20}[T-3]) > 0$）；
     - 条件 ②：大周期当前柱处于顺势多头/空头结构（`trend_count >= 3` 且 `trend_order_ratio >= 0.80` 且收盘价在 `MA20` 顺势侧）。
   - **小周期入场触发**：仅当小周期信号方向 $s$ 与大周期跑道方向 `HTF_dir` 一致（或至少大周期不处于反向强趋势）时，才允许开仓！
5. **`Combo_3_MTF_Plus_DoubleEngine`（终极形态：大小周期过滤 + 小周期 `e08` 与大周期 `SweetScorer` 分工）**：
   - `5m / 10m / 15m / 30m`：在大周期跑道顺势前提下，触发 `e08 6_adaptive_depth_sync` **或** `SweetScorer >= 0.90`（高甜区紧凑回调）；
   - `60m / 120m / 240m / 1d`：直接触发 `SweetScorer >= 0.85`（`7_sweet_crisp_impact_k`）或 `e08 6_adaptive_depth_sync`。

**输出要求**：
- 生成 JSON 数据 `e08_backtest/dual_engine_mtf_results.json` 与 Markdown 报告 `e08_backtest/README_回测报告_双引擎与多周期联立.md`，详细列出棕榈油及 15 品种的交易笔数、胜率、单笔均益、累计收益、PF、盈亏比及分品种/分周期对比表。

---

## 四、 任务三：新建独立双引擎实时监控器 `live_monitor_v2/`（端口 `8781`）

### 1. 目录结构设计（完全新建，与 `live_monitor/` 平行）

```text
live_monitor_v2/
├─ config_v2.json             # V2 独立配置文件（含 15 个指数品种/主力合约，周期：5m, 15m, 30m, 60m, 120m, 240m）
├─ scorer_v5_adapter.py       # 封装审美打分器 V5 甜区计算与动态均线角色提取（只读调用 research-ui/aesthetic）
├─ dual_signal_detector.py    # 同时运行 Engine A (SweetScorer V5) + Engine B (e08 6_adaptive_depth_sync) + MTF 大周期跑道检查
├─ paper_ledger_v2.py         # V2 独立虚拟持仓与信号账本（写入 live_monitor_v2/state/）
├─ monitor_daemon_v2.py       # 支持 --replay-local、--once 与 5 分钟对齐常驻轮询守护进程
├─ web_server_v2.py           # 独立轻量 HTTP 服务（默认绑定 127.0.0.1:8781），提供 /api/live-monitor-v2/* 与独立监控前端页面
├─ static/
│  ├─ index.html              # V2 独立双引擎实时监控与复盘工作台（直接复用 /research-ui/vendor/ 的 LightweightCharts）
│  └─ app_v2.js               # V2 前端逻辑（信号分类筛选、双引擎得分与漏斗徽章、K线+9条均线渲染、一键导出样本至 STR-V2-0012）
├─ start_live_monitor_v2.sh   # V2 一键启动脚本（本地回放初始化 + 启动 8781 Web 面板 + 可选启动天勤轮询）
├─ test_live_monitor_v2.py    # 完整单元测试（因果性、零未来函数、双引擎触发、API 接口与隔离性校验）
└─ state/                     # V2 运行状态目录
   ├─ heartbeat.json
   ├─ signals_index.json
   ├─ positions.json
   ├─ LIVE_DASHBOARD_V2.md
   └─ snapshots/              # 每个信号独立的 300 根 K 线冻结快照 JSON
```

### 2. `dual_signal_detector.py` 信号分级与字段规范

每根已完成 K 线 $t$（严禁使用未收盘 `iloc[-1]`）评估后，生成的每条信号包含以下核心字段：

- **`engine_source`**（枚举）：
  - `"double_resonance"`：🔥🌟 **双引擎同柱共振**（同一根 K 线既满足 `e08 6_adaptive_depth_sync` 又满足 `SweetScorer V5 >= 0.85`）—— **最高优先级 S 级信号**！
  - `"e08_adaptive"`：⚡ **`e08` 深度自适应结构突破**（满足 `6_adaptive_depth_sync`：浅回踩 `MA3+MA5` 或深回踩守 `MA20` + `MA5+MA10` 拐头 + `T1a/T1b/T2` 突破）。
  - `"aesthetic_sweet"`：🏛️ **审美打分器甜区潜伏**（满足 `SweetScorer V5 >= 0.85`：`s_present=1` + 距 S 线 `0~0.8 ATR` 黄金甜区 + `1~3` 根紧凑回调 + 连三不追 + 顺势影响力 K 线）。
- **`tier`**（枚举）：
  - `"tier1_action"`：通过全部实战护栏（含无连三追高、满足甜区或 `e08` 结构、且大周期跑道不逆势）的**正式行动信号**；
  - `"tier2_watch"`：审美原版得分 `>= 0.85` 但被某道护栏拦截（如距离在 `0.8~1.5 ATR` 偏高、或回调 `> 3` 根、或被 `chase_consec_veto` 拦截、或 `e08` 环境通过但差关键 K 突破），明确在 `veto_reasons: list[str]` 中列出具体被哪道护栏拦截，供人工复盘对比！
- **`mtf_context`**（字典）：
  - 记录对应大周期（如 `60m` / `240m`）最近一根已完成柱的状态：`{"htf_timeframe": "60m", "htf_trend_dir": "long", "htf_aligned": True, "htf_aesthetic_score": 0.88}`。
- **`aesthetic_metrics`**（字典）：
  - `{"raw_score": 0.892, "v5_score": 0.915, "s_period": 10, "close_minus_slow_atr": 0.42, "s_pullback_len": 2, "support_similarity": 0.86}`。
- **`e08_metrics`**（字典）：
  - `{"depth_mode": "shallow_ma3_ma5", "k_type": "T2", "S_t": 2, "phi_t": 0.31, "E_t": 1.15}`。
- **`prefilled_sample_draft`**（字典）：
  - 与 `research-ui` 的 `STR-V2-0012` 样本格式 **100% 兼容**（自动填入 `direction`、`main_judgment_time`、`entry_time`、动态识别的 `pullback_end_evidence` S 线片段与 `trend_context` 趋势均线片段），支持在 `8781` 网页上一键保存为 `STR-V2-0012` 的标准样本！

### 3. `web_server_v2.py` 独立接口规范（默认端口 `8781`）

使用 Python 标准库 `http.server.ThreadingHTTPServer` 实现独立服务（不改动 `research-ui/server.py`）：
- `GET /` 或 `GET /index.html`：返回 `live_monitor_v2/static/index.html` 双引擎监控台页面；
- `GET /vendor/*`：直接只读映射 `research-ui/vendor/*`（复用本地 `lightweight-charts.standalone.production.js`）；
- `GET /api/live-monitor-v2/summary`：返回心跳状态、信号列表（含按 `double_resonance` / `e08_adaptive` / `aesthetic_sweet` / `tier1_action` / `tier2_watch` 分类计数）、当前虚拟持仓与历史平仓统计；
- `GET /api/live-monitor-v2/signals/<signal_id>`：返回该信号的完整 300 根 K 线快照、`ma` 数组（按白底标准 9 条均线颜色配置）、双引擎诊断详情及 `enriched_draft`；
- `POST /api/live-monitor-v2/signals/<signal_id>/mark-reviewed`：标记已阅与复盘备注；
- `POST /api/live-monitor-v2/signals/<signal_id>/export-to-strategy`：将该信号快照与标注草稿通过 `research-ui/store.py` 的 `StrategyStore(PROJECT_ROOT)` 安全写入 `STR-V2-0012`（或用户指定的策略库），写入前校验不覆盖已有样本。

---

## 五、 验收标准与自测命令清单（Codex 交付前必须跑通）

1. **零侵入性检查（最关键！）**：
   ```bash
   git status --porcelain live_monitor/ research-ui/
   ```
   **要求输出为空**（即 `live_monitor/` 与 `research-ui/` 下没有任何文件被修改或污染）。
2. **双引擎与多周期回测验证**：
   ```bash
   .venv/bin/python e08_backtest/run_dual_engine_mtf_backtest.py
   ```
   确认生成 `e08_backtest/dual_engine_mtf_results.json` 与 `e08_backtest/README_回测报告_双引擎与多周期联立.md`。
3. **V2 本地历史回放与单元测试验证**：
   ```bash
   .venv/bin/python -m unittest live_monitor_v2/test_live_monitor_v2.py -v
   .venv/bin/python live_monitor_v2/monitor_daemon_v2.py --replay-local --lookback-bars 400
   ```
   确认 `live_monitor_v2/state/LIVE_DASHBOARD_V2.md`、`signals_index.json`、`positions.json` 正常生成，且包含 `double_resonance`、`e08_adaptive`、`aesthetic_sweet` 三类信号及 `tier2_watch` 护栏拦截诊断。
4. **V2 独立 Web 服务端口测试**：
   启动 `web_server_v2.py --port 8781`，验证 `curl -s http://127.0.0.1:8781/api/live-monitor-v2/summary` 返回 200 JSON，且与 `8780` 端口的原研究台可同时运行、互不冲突。
