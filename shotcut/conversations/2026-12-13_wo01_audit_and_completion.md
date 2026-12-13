# WO-01 接手审计、缺口修补与交付核验报告（2026-12-13）

- **任务范围**：仅完成 WO-01（看图算分同源硬锁、双账本反馈桥接、研究路由四路解绑），未启动 WO-02/WO-04 或其他任务。
- **分支**：`codex/ticket-1-cloud-review`（仅提交并推送 16 个纯 WO-01 文件至远端 `origin/codex/ticket-1-cloud-review` 供云端复验；未合并 `main`，未动并发任务文件）。
- **工程判定**：**WO-01 代码、合成测试与安全 SOP 回归全绿，但整体仍不标 PASS**——原因：① 上一轮存在读取 2025/2026 样本缓存的越界记录（永久保留）；② 按用户要求暂不重启本地 8780 工作台，尚未完成真实浏览器人工交互验收。`NOW.md` 已协同压缩至 6,009 字节（`<= 6,144` 字节），全部并发任务记录完整保留。

---

## 一、实际完成的代码与本轮修补的 10 项风险缺口

### 1. 算分与看图同源硬锁（G0）及通用队列出口
- [`quant_lib/self_learner/phase3_atlas/seed_fast_query.py`](../../quant_lib/self_learner/phase3_atlas/seed_fast_query.py)
  - 修复 `run_stage1_align` 的 `scoring_span_bars` 少算 1 棒缺陷：`live_bar_window_scanner.py` 从 `bar_idx - w_bars` 取至 `bar_idx`（含两端共 `w_bars + 1` 棒），原代码写入 `w_bars` 导致在工作台打开时必抛 `AnchorTimestampNotFoundError`；现按 `bar_idx - max(0, bar_idx - w_bars) + 1` 如实写出。
  - 修复 MT4 合约前缀处理：`_wb_symbol` 同时剥离 `tianqin:` 与 `mt4:`，`_wb_cid` 保留 `mt4:` 前缀。
  - `build_stage1_alignment_queue_doc` 增加 git 不可用时的 `'UNVERIFIED'` 回退，不改写正式 `signals` 字典。
- [`quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py`](../../quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py)
  - 补齐另一通用队列出口（`generate_native_stage1_alignment_queue`）的 WO-01 身份字段：不再把真实单合约改写为 `KQ.i@` 指数，完整写入 `scoring_contract_id`、`candidate_uid`、`run_id`、`rank_index`、`scoring_window_start_ts`、`scoring_decision_ts`、`scoring_span_bars`、`active_ma_periods`、`role_assignment` 及 `#01` 排名格式，并保持 `test_ut_v21_13` 对国内标的名称的兼容。
- [`quant_lib/self_learner/phase3_atlas/hinged_tube_render.py`](../../quant_lib/self_learner/phase3_atlas/hinged_tube_render.py)
  - 修复诊断队列导出覆写正式产物漏洞：诊断导出改为写入 `hinged_tube_<seed>_diagnostic_overlay.png` 与 `hinged_tube_<seed>_diagnostic_review.json`，不再覆盖正式 PNG 与正式 `review.json`。
  - 修复 `git rev-parse HEAD` 在非仓库临时目录（如 pytest `tmp_path`）崩溃问题，改用源码所在仓库目录并带 `'UNVERIFIED'` 安全回退；修复 `mt4:` 合约二次拼接 `tianqin:` 前缀问题；补充 MT4 2025 北京时间截断（`1735660800`）；诊断信号逐条写入 `queue_tier=DIAGNOSTIC_UNQUALIFIED_NO_STAGE2`。
- [`research-ui/model_review.py`](../../research-ui/model_review.py)
  - 修复 `scoring_chart_rows` 对 `mt4:` / `tianqin:` 带前缀合约的处理：向 `complete_bars` 传纯裸代码 + 带前缀 `contract_id`，避免 MT4 查询 `WHERE symbol='mt4:XAUUSD'` 返回空数组误报缺锚点。
  - 严格校验 `scoring_window_start_ts`、`scoring_span_bars` 与 `tf_seconds`，缺失、乱序或跨度不符一律抛 `AnchorTimestampNotFoundError`，绝不退回尾棒；`event['symbol']` 同步为实际加载的算分合约代码。

### 2. 前端核图展示、官方接口替换与 `future_visible` 竞态防护
- [`research-ui/static/app.js`](../../research-ui/static/app.js)（仅微创修改 `loadModelReviewCard` 与 `exitModelReviewCard` 共 2 处）
  - 卡片携带 `active_ma_periods` 时，将 `state.activeMaConfig` 限定为对应均线周期、暂存并清空 `state.hiddenMa`、刷新图例，使界面实际仅计算和绘制 `active_ma_periods`；退出卡片或切回普通卡片时完整恢复 `MAS` 与原隐藏设置。
  - `loadModelReviewCard` 内原生按 `scoring_window_start_ts` 框定完整评分窗口，避免被原有 `jumpChartToTime` 截断左半窗口。
- [`research-ui/static/model-review.js`](../../research-ui/static/model-review.js)
  - 移除测试专用接口 `__ruleMatchTest.getState().chart`，全面改为工作台官方公开接口 `ResearchUI.mainChart()`。
  - 研究队列在 `visible()` 中按固定 `rank_index` 升序排列并在列表与横幅显示 `#01..#K` 排名编号，与 PNG 编号逐一对应。
  - 新增 `renderedFutureVisible`、`togglingFuture` 与单调序列号 `paintSeq`：切换后续 K 线期间锁定评价与保存按钮、保留未保存画笔（`keepDraft: true`）、仅在重载成功后更新 `renderedFutureVisible`、失败则回滚，保存时严格提交保存瞬间屏幕实际渲染状态 `renderedFutureVisible`。
  - 修复 `label='clear'` 撤销时把旧 `shape_label/entry_label/timing_label/diff_tags` 复制回去的缺陷；修复首次开卡触发 `AnchorTimestampNotFoundError` 时 `#modelReviewBanner` 因 `state.card == null` 被隐藏而看不到红字告警的缺陷。

### 3. 双账本桥接、保存失败防重复写入与 AES 归档隔离
- [`quant_lib/self_learner/feedback_bridge.py`](../../quant_lib/self_learner/feedback_bridge.py)（**159 行**，满足 `<= 160` 行硬约束）
  - 修复追加式账本状态回跳与撤销丢失缺陷：原全历史集合 `known` 去重会导致 `MATCH -> MISMATCH -> MATCH` 或 `UNLABELED -> MATCH -> clear` 因历史曾出现过同文本而被跳过，现改为按 `(bridge_source, queue_id, queue_version, metric_version, card_id)` 比对**最新有效记录**，既保持无变更重跑 0 字节幂等，又正确落盘所有撤销与改判。
  - 修复并发锁顺序：先对目标账本加 `fcntl.flock` 再读取与追加；修复 `manifest` 与 `queue` 同时缺少 `metric_version` 时 `None == None` 误匹配坐标问题；修复非 Git 目录调用 `_git` 崩溃问题；未评卡片 `entry_label` 明确写为 `UNLABELED` 而非 `UNSURE`；新增 `queue_id` 定向同步参数与 MT4 2025 边界拦截（`1735660800`）。
  - 新增 `is_preference_training_eligible(row_or_path)` 统一校验 `DATASET_METADATA`（`AES-审美复核/labels.jsonl` 归档声明）、`dataset_tier`、`include_in_preference_training`、`queue_tier` 与 `metric_version != 'UNVERIFIED'`。
- [`research-ui/model_review.py`](../../research-ui/model_review.py)
  - `judge_research_queue_card` 改为定向调用 `sync_workbench_judgments(self.project, queue_id=queue_id)`（不受其他队列异常牵连）；若日志追加成功后双账本同步抛错，不再返回 HTTP 500 诱发前端“保存失败”并引发用户重复点击写入，而是返回 `bridge_sync={"ok": False, "error": ...}` 由前端显式提示，后续重跑同步即可幂等补齐。
- [`quant_lib/self_learner/phase3_atlas/hinged_tube_memory.py`](../../quant_lib/self_learner/phase3_atlas/hinged_tube_memory.py)
  - 在 `memory()` 与 `weight_update_diagnostics()` 两处接入 `is_preference_training_eligible`，实际强制隔离归档 AES 数据、诊断队列与 `UNVERIFIED` 记录，并跳过空行防止解析异常。
  - 核查结论：当前 `quant_lib/self_learner/` 中没有任何训练器读取 `AES-审美复核/labels.jsonl`；`research-ui/aesthetic/` 及 `e08_backtest/dual_engine.py` 属历史审美工具，按 `research-ui/CLAUDE.md` 保留不破坏。

### 4. 路由四路解绑、诊断队列防绕过与扫描性能核查
- [`AGENTS.md`](../../AGENTS.md)（42 行，满足 `<= 55` 行）与 [`docs/AGENT_SAMPLE_EVOLUTION_SOP.md`](../../docs/AGENT_SAMPLE_EVOLUTION_SOP.md)：保留 Route-A/B/C/D 文档解绑与距离版本/诊断队列规则（不伪称已新建 Route-B/C 执行引擎）。
- [`quant_lib/self_learner/phase3_atlas/seed_fast_query.py`](../../quant_lib/self_learner/phase3_atlas/seed_fast_query.py)
  - 加固 Stage 2 诊断锁：`build_stage1_alignment_queue_doc` 检测到诊断标记时自动写入 `seed_anchor['queue_tier']` 参与 `alignment_session_hash` 加密绑定；`verify_stage2_approval_receipt` 检查队列顶层、`funnel`、`seed_anchor`、各 `signal`、回执本身及 `_diagnostic` 任务/队列后缀，且安全处理缺失队列路径。删去表面标记会导致哈希失配被拦，复用正式回执亦被拦。
- [`quant_lib/self_learner/phase3_atlas/hinged_tube_review.py`](../../quant_lib/self_learner/phase3_atlas/hinged_tube_review.py)
  - 诊断候选改为按 `(ei, t)` 去重且有界维护最多 15 条，消除同棒重复 `signal_id`、避免无界缓存 `profile` 与无效排序。
  - **合成性能实测（纯合成 1,200 棒，零真实行情）**：`pair_evaluations=3911`，耗时 `0.503s`（约 `128.6 ms / 1,000 pair_evals`）。按此线性外推，15 品种 30m 两年全量（约 300,000 `pair_evals`）预计约 `39s`，15m（约 600,000 `pair_evals`）预计约 `77s`；本单严守约束未跑真实全量扫描，真实全量性能仍待后续合规窗口实测。

---

## 二、真实双账本最新评价计数核对

双账本均以追加方式保留全部历史记录（未删除任何历史行）：
- [`strategy-research-v2/human_feedback_ledger.jsonl`](../../strategy-research-v2/human_feedback_ledger.jsonl)：181 行
- [`strategy-research-v2/visual_memory_ledger.jsonl`](../../strategy-research-v2/visual_memory_ledger.jsonl)：182 行（含 1 条历史非桥接 `tube_v3_1` `LIKE` 记录）

按最新有效记录统计（`bridge_source=workbench_v1`，双账本完全一致，二次同步 0 字节变更）：

| 队列种子 | MATCH | MISMATCH | UNSURE | UNLABELED | entry_label 分布 |
|---|---:|---:|---:|---:|---|
| S-0374 | 0 | 8 | 2 | 0 | UNSURE: 10 |
| S-0833 | 9 | 1 | 0 | 0 | UNSURE: 10 |
| S-0839 | 8 | 0 | 0 | 2 | UNSURE: 8, UNLABELED: 2 |

---

## 三、验证结果明细（通过 / 跳过 / 失败 / 未执行）

### 通过
1. `pytest -v tests/test_wo01_alignment_and_feedback_bridge.py`：**8 passed**
   - 含精确合约/MT4/缺锚点与跨度校验、通用出口（`run_stage1_align` + `generate_native_stage1_alignment_queue`）端到端同源验证、历史评价日志双账本幂等同步、状态回跳/撤销/并发/MT4 2025 边界、同步失败防重复重试、小样本权重冻结+AES 归档隔离+旧版本/过期回执拦截（已迁入 `<=2024` 合成夹具）、诊断队列防绕过全攻击面、诊断与正式产物物理隔离+合成 `true_ma24` 门控与分位数测试。
2. `node tests/test_wo01_frontend_controls.cjs`：**通过**（验证零 `__ruleMatchTest`、官方 `ResearchUI.mainChart()`、`active_ma_periods` 限定绘制与退出恢复、完整评分跨度、固定 `#01/#02` 排名、`future_visible` 竞态锁定与失败回滚、`bridge_sync` 告警、首卡报错红字展示）。
3. `node research-ui/tests/test_model_review_frontend.cjs`：**通过**。
4. `node --check research-ui/static/model-review.js` 与 `node --check research-ui/static/app.js`：**通过**。
5. `research-ui/tests/*.cjs` 全扫描（共 32 个文件）：**27 个通过**（含 `test_favorites.cjs`、`test_paper_ledger.cjs`、`test_ma_visible_range.cjs`、`test_ma_brush.cjs`、`test_research_frontend.cjs` 等）。
6. `git diff --check`：**通过**；`feedback_bridge.py` 行数 **159**（`<= 160`）；`AGENTS.md` 行数 **42**（`<= 55`）。
7. `pytest -q quant_lib/self_learner/phase3_atlas/tests/test_sop_v31_evolution.py`（核查仅读合成数据与 `history_end_date=2024-12-31` 的 `dev_2y` 缓存）：**56 passed**（含本轮修复后转绿的 `test_ut_v21_13`）。

### 跳过
- `test_sop_v31_evolution.py::test_four_named_visual_cards_wave_recall`：**1 skipped**（默认跳过 2026 视觉卡回放，符合约束）。

### 失败（仅存与本单无关的历史静态前端正则）
1. `research-ui/tests/*.cjs` 中 **5 个既有过时静态正则断言失败**（`test_model_review_switch.cjs`、`test_model_review_nicetrend.cjs`、`test_frontend.cjs`、`test_evolution_event.cjs`、`test_evolution_frontend.cjs`），均匹配未改动函数签名或已移除旧筛选项，未擅改范围外文件凑绿。
2. 此前失败的 `test_sop_v31_evolution.py::test_ut_v21_16` 已随 `NOW.md` 压回 6,009 字节转绿（合并回归 65 passed / 1 skipped / 0 failed）。

### 未执行（按硬约束故意不跑）
- 旧 `quant_lib/self_learner/phase3_atlas/tests/test_hinged_role_tube.py`：因 `setUpClass` 加载跨至 2026 年的真实样本缓存，本轮严禁重跑（其必要场景如旧内存/过期反馈、小样本阈值边界、合成 `true_ma24` 门控与导出绑定已迁入 `tests/test_wo01_alignment_and_feedback_bridge.py` 的 `<=2024` 合成夹具）。
- `research-ui/tests/test_model_review.py`：经检查其 `setUpClass` 读取 2026 实盘监控 `live_monitor/state/signals_index.json`，按约束未执行。
- Stage 2 盈亏评价、真实全量行情扫描与浏览器真实交互验收：未执行。

---

## 四、数据读取越界记录与后续独立性限制（永久保留，不得淡化）

1. **既成越界事实**：上一位 Codex 在扩大回归时运行了旧 `quant_lib/self_learner/phase3_atlas/tests/test_hinged_role_tube.py`，其 `setUpClass` 经真实 `MarketSeriesResolver` 读取了跨至 2026 年的样本缓存，违反了本单“零读取 2025/2026”硬约束；当时该类有 4 项失败（`test_dislike_all_and_mixed_feedback`、`test_export_source_span_and_review_binding`、`test_old_memory_ignored_and_stale_feedback_rejected`、`test_scan_end_to_end_true_ma24_gate`），因不再重跑，不能声称原类这 4 项通过。
2. **本轮接手边界**：本轮接手后严格仅使用合成数据、既有 2024-12-31 截点 `dev_2y` 缓存与既有历史评价日志；未运行 Stage 2 盈亏评价，未消耗 `OOT_2025` / `Vault_2026` 正式验证格。
3. **独立性限制**：整个 WO-01 轮次不可改写为“全程零读取 2025/2026”或“全程零消耗”；涉及该批样本的后续独立性评估须如实披露本次读取事实。

---

## 五、UI 实际验收状态

- **未重启 8780 工作台**（保护用户可能存在的未保存草稿）。
- **未完成真实浏览器人工交互验收**；前端改动（`research-ui/static/app.js`、`research-ui/static/model-review.js`）仅通过 Node 语法检查与 VM 模拟测试，后端 `research-ui/model_review.py` 改动需用户手动重启工作台后生效，静态文件刷新浏览器后由用户实点确认：
  1. 打开研究队列卡片是否仅显示 `active_ma_periods`、左端完整覆盖 `scoring_window_start_ts`、列表按 `#01..#K` 固定排序；
  2. 切换“后续K线 显示/隐藏”并点选形态/入场/时机/差异后，账本中 `future_visible` 与实际所见一致；
  3. 缺失锚点卡片界面是否直接显式标红报错而不回退尾棒。

---

## 六、Git 提交 / 合并 / 推送状态

- **当前分支**：`codex/ticket-1-cloud-review`（基线 `22d3ee3a` = `origin/main`）。
- **提交 / 合并 / 推送**：仅将下列 **16 个纯 WO-01 文件**独立提交并推送至 `origin/codex/ticket-1-cloud-review` 供云端 Gemini 复验；**未合并 `main`**、未触碰 `NOW.md`（本地保持 6,009 字节供本机回归，HEAD 原版 6,047 字节亦满足 `<= 6,144` 字节）及全部并发任务文件。
- **工作区保护**：未触碰、未回滚、未清理任何非本单文件（保留并发任务对 `NOW.md`、`handoff/`、`runs/kaggle_*`、`quant_lib/self_learner/kaggle_seq/`、`hinged_role_tube.py` 等的现有改动）。
- **本单独立提交范围（共 16 个纯 WO-01 文件，零混入他单产物）**：
  1. 规则与 SOP（2）：`AGENTS.md`、`docs/AGENT_SAMPLE_EVOLUTION_SOP.md`
  2. 核心 Python 模块（6）：`quant_lib/self_learner/feedback_bridge.py`、`quant_lib/self_learner/phase3_atlas/hinged_tube_memory.py`、`quant_lib/self_learner/phase3_atlas/hinged_tube_render.py`、`quant_lib/self_learner/phase3_atlas/hinged_tube_review.py`、`quant_lib/self_learner/phase3_atlas/seed_fast_query.py`、`quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py`
  3. 工作台前后端（3）：`research-ui/model_review.py`、`research-ui/static/app.js`、`research-ui/static/model-review.js`
  4. 追加式双账本（2）：`strategy-research-v2/human_feedback_ledger.jsonl`、`strategy-research-v2/visual_memory_ledger.jsonl`
  5. 本单合成测试与交接纪要（3）：`tests/test_wo01_alignment_and_feedback_bridge.py`、`tests/test_wo01_frontend_controls.cjs`、`shotcut/conversations/2026-12-13_wo01_audit_and_completion.md`
- **共享文件单列（不建议随 WO-01 混提）**：
  - `NOW.md`（当前 34 行 / 6,009 字节，已压回 6,144 字节上限内，含并发任务 `Ticket1 hygiene`、`Kaggle Batch 0 v3` 与 `底座 Foundation v1` 的未提交条目；建议保留在工作区，待各并发单收口后独立提交，避免把指向未跟踪目录的索引混入 WO-01 提交）。
- **明确排除的他单改动（不加入暂存区、不清理）**：
  - `quant_lib/self_learner/phase3_atlas/hinged_role_tube.py`、`quant_lib/self_learner/phase3_atlas/tests/test_hinged_role_tube.py`、`handoff/ticket1_20261212_v3_1_hygiene/`、`runs/hinged_tube_*`、`strategy-research-v2/MR-模型复盘/research_queues/hinged_tube_*_alignment_queue.json`、`shotcut/conversations/2026-12-12_ticket1_hygiene.md`
  - `handoff/README.md`、`handoff/kaggle_foundation_v1/`、`handoff/kaggle_foundation_v2/`、`quant_lib/self_learner/kaggle_seq/`、`runs/kaggle_*`、`runs/wo04_*`、`shotcut/conversations/2026-12-12_kaggle_foundation_v1.md`
  - `runs/evolution_ledger.jsonl`、`行情数据清单.md`
- **已清理的自产测试残余**：`tests/test_wo01_alignment_and_feedback_bridge.py` 已补传 `out_dir=tmp_path/'out1'`，并删除本单此前测试生成的 `runs/v60_phase3_sample_atlas/syn_align/`。
- **独立提交命令（待确认并发代理空闲后执行）**：
```bash
git add \
  AGENTS.md \
  docs/AGENT_SAMPLE_EVOLUTION_SOP.md \
  quant_lib/self_learner/feedback_bridge.py \
  quant_lib/self_learner/phase3_atlas/hinged_tube_memory.py \
  quant_lib/self_learner/phase3_atlas/hinged_tube_render.py \
  quant_lib/self_learner/phase3_atlas/hinged_tube_review.py \
  quant_lib/self_learner/phase3_atlas/seed_fast_query.py \
  quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py \
  research-ui/model_review.py \
  research-ui/static/app.js \
  research-ui/static/model-review.js \
  strategy-research-v2/human_feedback_ledger.jsonl \
  strategy-research-v2/visual_memory_ledger.jsonl \
  tests/test_wo01_alignment_and_feedback_bridge.py \
  tests/test_wo01_frontend_controls.cjs \
  shotcut/conversations/2026-12-13_wo01_audit_and_completion.md
git commit -m "WO-01: enforce scoring-chart fidelity, feedback ledger bridge, and 4-route decoupling"
```

---

## 七、云端 Gemini 复验补丁记录（2026-12-13 收口）

1. **P0（国内跨休市/小节截断 K 线定位）**：`research-ui/model_review.py` 的 `scoring_chart_rows()` 改为优先用 `anchor_t_star` / `signal_time` 定位开盘棒，再按 `bar_end`（+28800 天勤墙钟）→ 天勤 `clamp_session_close_ts` → 等距 `anchor + tf_sec` 严格校验 `scoring_decision_ts`，防跨午休（9000s）与早休截断（900s）误崩，且不放松篡改检测；`decision_time` 同步优先取 `scoring_decision_ts`。
2. **P1（账本脏行清理）**：删除 `strategy-research-v2/visual_memory_ledger.jsonl` 第 143 行残留 CLI 冒烟记录（`review_id=2a150019f2f9`，无 `wave_id` / `bridge_source`），双账本恢复严格 181 : 181 一一对应；`test_feedback_bridge_idempotent` 新增等行数与零孤立 `tube_v3_1` 断言。
3. **P2（导出返回值）**：`quant_lib/self_learner/phase3_atlas/hinged_tube_render.py` 的 `export()` 在附带诊断导出时改为 `formal_out if selected else diag_out`，避免 `0 < len(selected) < 10` 时返回诊断路径。
4. **补充单测与回归**：`tests/test_wo01_alignment_and_feedback_bridge.py` 补全跨午休/早休截断/原棒 `clamp_session_close_ts`、双账本 181:181 校验及 `selected` 非空/空双分支导出返回断言；本单 8/8 通过、前端 2 项测试通过；合并回归本机实测 64 passed / 1 skipped / 1 failed（唯一失败为并发代理再次追加 `NOW.md` 至 6,338 字节超 6,144 字节，分支 `HEAD:NOW.md` 仍为 6,047 字节未触碰）。
5. **收官边界**：仅追加推送至 `codex/ticket-1-cloud-review`，未自行重启 8780 工作台、未合入 `main`、未启动 WO-04/WO-02，上轮旧测试缓存读取越界披露永久保留。

---

## 八、终审签收与合入 `main` 记录（2026-12-13）

1. **云端复验与签收**：分支 `codex/ticket-1-cloud-review` 收口提交 `e22f740cd633ab00b5e49f40a5686b0d0a0fe140`（相对 `22d3ee3a` 纯 16 文件）经云端 Gemini 代码与双账本复验 **100% PASS**。
2. **8780 手工实点豁免**：经 ZPJ 授权豁免/后置 8780 浏览器手工实点并签收合入 `main`；前端交互验收以已通过的自动化脚本 `node tests/test_wo01_frontend_controls.cjs` 与 `node research-ui/tests/test_model_review_frontend.cjs` 为准。
3. **永久披露保留**：上轮旧 `test_hinged_role_tube.py` 加载跨至 2026 年样本缓存的数据读取越界事实继续永久保留，不改写为全程 0 读取或 0 消耗。
