# H20_ADAPTER_REQUIREMENTS — H20 手绘几何接口源端前缀隔离审计与纯形态适配器契约（V1.0）

- **本单审计裁决**：
  - `CURRENT_DIRECT_ROUTE = NOT_APPROVED`
  - `SOURCE_PREFIX_ADAPTER = REQUIRED`
  - `H20_INTERFACE_VERDICT = H20_ADAPTER_REQUIRED`
- **零载荷读取证明**：本单全程仅对 Git 跟踪源码执行静态 AST 与行级审计，打开手绘样本 JSON / 图像 / 附件数为 **`0`**，打开 `triage_*` 业务文件数为 **`0`**。

## 1. 既有加载链路的 12 项已确证代码级风险（详见 `evidence/h20_prefix_safety.json`）
静态源码审计在 4 个历史入口（`sample_loader.py`, `seed_fast_query.py`, `wide_context_features.py`, `strategy-research-v2/MR-模型复盘/sample_intake.py`）中确证 **12 项**源端隔离与因果风险（`5 CRITICAL`、`6 HIGH`、`1 MEDIUM`）：

| 编号 | 级别 | 源码位置 | 已确证代码缺陷 |
|---|---|---|---|
| `H20-R01` | `CRITICAL` | `sample_loader.py#L787-L804` | `_load_domestic_archive` 切片 `idx_h + 200`，直接将锚点后 200 根未来 K 线载入内存与特征缓存。 |
| `H20-R02` | `CRITICAL` | `sample_loader.py#L946-L959` | `get_aux_caches` 对 1m 子周期切片 `idx_h + 200`，且对高周期与 5m 加载全量未截断序列。 |
| `H20-R03` | `CRITICAL` | `sample_loader.py#L1245-L1261` | `align_anchor_t_star` 扫描 `[t0 - 3, t0 + 2]`，向锚点之后前视最多 2 根未来 K 线。 |
| `H20-R04` | `CRITICAL` | `sample_loader.py#L2287-L2309` | `audit_sample_anchor` 自身同样扫描 `[t0 - 3, t0 + 2]`，审计函数存在 `+2` 棒未来前视。 |
| `H20-R05` | `HIGH` | `sample_loader.py#L984-L1057` | `resolve_for_sample` 先加载完整未截断数据集、CSV、SQLite 或档案序列，再于事后截取。 |
| `H20-R06` | `HIGH` | `sample_loader.py#L685-L736` | 硬编码日期窗 `("2020-01-01", "2026-12-31")` 并静默读取品种指数 `KQ.i@ / KQ.m@`，无 `<2020` 防火墙。 |
| `H20-R07` | `HIGH` | `sample_loader.py#L864-L901` | `_splice_archive_prefix` 按 5% 跳价容忍度启发式拼接不同来源前缀，破坏同约连续性。 |
| `H20-R08` | `HIGH` | `sample_loader.py#L1059-L1124` | `verify_ma_research_points` 与尺标推断消费包含锚点后右端点的手绘 `research_points`。 |
| `H20-R09` | `HIGH` | `sample_loader.py#L339-L408` | `load_shadow_signals` 在剥离前先读取原始 PnL/结果并写入 `outcome_side_table`。 |
| `H20-R10` | `HIGH` | `seed_fast_query.py#L565-L666` | 先读完整 `triage` JSON 与全部 K 线再切片 `bars[:e_idx+1]`，以 `median(diff)` 近似 `close_ts`，且调用 `audit_sample_anchor`。 |
| `H20-R11` | `MEDIUM` | `wide_context_features.py#L92-L117` | 使用旧 `MA250`（缺 `MA300/600`）、部分窗口平均预热 `np.mean(x[:i+1])` 与 `nanmedian` ATR14 回退。 |
| `H20-R12` | `CRITICAL` | `MR-模型复盘/sample_intake.py#L115-L160` | 直接读取未截断 `frozen_datasets / live_market_snapshots / exit_candles / post_entry_evolution`。 |

## 2. 纯形态源端前缀适配器契约（`H20_PURE_MORPHOLOGY_PREFIX_ADAPTER_V1`）
在另单获得书面授权前，**严禁开放任何样本载荷读取**；未来正式建设 H20 适配器时必须满足以下六项硬性要求：
1. **源端物理前缀截断**：在样本导出/适配边界即完成严格截断，仅落盘 `close_ts <= t_star_close` 的纯 OHLC 前缀序列；任何 `close_ts > t_star_close` 的 K 线、图像右半区或 `exit_candles / post_entry_evolution` 均不得进入研究进程内存。
2. **零前视锚点锁**：禁止任何 `cand > t0` 的向后偏移搜索；若允许局部微调，仅限严格因果 `cand <= t0`，且默认采用不可变预登记锚点 `t*`。
3. **零结果字段物理投影**：适配器输出 Schema 物理剔除 `pnl`, `net_r`, `outcome`, `win_flag`, `exit_time`, `exit_price`, `outcome_side_table` 等全部结果列，严禁“先读后剥”。
4. **时期与合约域显式防火墙**：每条样本强制标记时间域（`<2020` / `2020-2023` / `2024` / `>=2025`）与合约类型（`REAL_MAIN_CONTRACT` / `INDEX_CONTRACT`）；跨合约拼接与隐式日期窗硬编码一律禁止。
5. **精确交易所 `close_ts` 与 `CORE.*` 口径统一**：禁止 `open_ts + median(diff)` 伪造收盘时刻；形态特征计算统一接入新冻结 11 线（`3..600`）与 `ATR60_raw` 及显式 `UNKNOWN_*` 预热规则，不再沿用旧 `MA250` 或部分窗口平均。
6. **独立测试门禁**：适配器上线前必须通过“未来段随机扰动不变性测试”（篡改源文件中 `t > t*` 任意 K 线与结果字段后，适配器输出哈希 100% 比特不变）。
