# 轻量工单交付报告：`is_complete` 夜盘尾棒误标修复（`WO-LIGHT-IS-COMPLETE-20261225`）

- **工单编号**：`WO-LIGHT-IS-COMPLETE-20261225`（[工单落盘](../../handoff/workorders/WO-LIGHT-IS-COMPLETE-20261225.md)，原文 SHA-256：`eee0ff3f7b6f65064f9c92bb008f6284d4e310d14234840b5f6fdf12227afe81`）
- **开工实际基线**：`main = f61a242fe31cbd1e3bab7505fa9481f77318c335`（含采集收敛基线 `2286385e` / `a291ceaa`、`AGENTS.md` `b0f8f32f` 与 `WO-2.1` `f61a242f`）
- **代码修复提交 SHA**：`69d997485eda525e77e73e70959a682fb7f2f2a6`（短码 `69d99748`）
- **当前阶段状态**：**Stage-1 代码修复 + 全套离线回归 + 夜盘前守护进程平滑热更新完成**（新 `PID 56336` 于 `2026-12-25 19:37 CST` 就绪 `76 / 76` 序列）；待今晚周五完整夜盘（`2026-12-25 21:00` – `2026-12-26 02:30 CST`）抽查未完结态、周一 `2026-12-28 15:15 CST` 日终收盘后核验转 `True` 完成 Stage-2 实盘终验封口。

---

## 1. 根因定位与改动文件 / 行数清单

- **根因**：`live_collector.py` 在 `1m` 主合成分支（原 `1036` 行）与 `5m` 补前缀重合成分支（原 `988 / 1003` 行）将 `1m` 尾棒的完结态（`is_closed` / `live_1m_closed`）传入 `tail_day_closed_hint`，而 `session_bars_core.py`（原 `731–733` 行）对最终桶执行 `count == m or is_day_close_bar or bool(tail_day_closed_hint)`。当夜盘收市（`23:00 / 02:30`）或盘中休市（`10:15 / 11:30`）最后一根 `1m` 棒收完后，`17` 根跨夜未满额高周期尾棒（`8` 个 `23:00` 品种的 `240m` `120 < 240` + `3` 个 `02:30` 品种的 `60m/120m/240m` `30/90/90 < 60/120/240`）被提前误标为 `is_complete=True`。
- **修复策略（双层收口、不留旁路）**：
  1. `live_collector.py`：彻底删除 `splice_preloaded_and_live_session_bars` 及 `988 / 1003 / 1036` 行两处调用点的 `tail_day_closed_hint` 透传；直订范围（`1m, 3m, 5m, 1d` 共 `76` 序列）、归档 `append` 守卫与信号逻辑 `0` 改动。
  2. `session_bars_core.py`：在 `aggregate_live_1m_bars_to_session_bars`（`731–735` 行）中移除 `or bool(tail_day_closed_hint)` 提前置位旁路（仅保留关键字形参签名兼容外部调用方，即使外部传入 `tail_day_closed_hint=True` 亦物理禁止越过日终判定），强制未满额尾桶（`count < m`）**仅在交易日真正日终（`15:00 / 15:15 CST`）且最末 `1m` 成员棒已完结时置 `True`**。

| 文件路径 | 变更类型 | 改动行号范围 | 行数变动 | SHA-256 |
| --- | :---: | --- | :---: | --- |
| `handoff/workorders/WO-LIGHT-IS-COMPLETE-20261225.md` | 新增 | `1–54` | `+54 / -0` | `d354c5dc498940a25fefa3cdeee423aac2de147bad96512c2e67c7fa1b4241f1` |
| `data-collection-route/tianqin/live_collector.py` | 修改 | `352–373`, `986–1038` | `+2 / -5` | `81a8e9630efc76cf58132826b8a5d131f53c27116f3d1062dccdb54f0e218b13` |
| `data-collection-route/tianqin/session_bars_core.py` | 修改 | `727–735` | `+5 / -3` | `1c1fc5b9c2bdb7f2c0c1817877b944c9043ade261afab212e00f77b33ba7c24a` |
| `data-collection-route/tianqin/test_is_complete_night_tail.py` | 新增 | `1–535` | `+535 / -0` | `b1806a7948ade057074c54821eac3a3e291060fa8724f8ad35fc8fd32f0babf9` |

---

## 2. 单元与回归测试结果（实际通过数与口径）

- **现役采集 + 切读全量测试口径**：共 `17` 个现役测试文件、**`136 / 136` 项测试全部通过（`0` 失败）**：
  - **新增专项单测** `test_is_complete_night_tail.py`：**`5 / 5` 通过**（① 夜盘盘中在途与停顿未满额全周期 `False`；② `23:00 / 01:00 / 02:30` 三类夜盘收市跨夜/跨周末精确复现 `17` 根未满额尾棒全 `False` + 显式传 `tail_day_closed_hint=True` 零旁路测试；③ `10:15 / 11:30` 盘中休市与 `14:59:30` 收盘前最后一分钟在途全 `False` + `15:00` 商品/股指与 `15:15` 国债真日终全周期转 `True`；④ `run_live_collector` 主路径与 `5m` 前缀回填双路径跨夜 `False ->` 周一日终 `True` + `4` 原子直订周期不变量；⑤ `2026-12-24` 夜盘实盘快照离线回放对照 `17` 根尾棒纠偏且主策略信号/持仓 `0` 差异）。
  - **现役 `live_collector` + `C1 / D2` + 归档切读测试**：`test_live_collector_completion.py`（`8/8`）、`test_live_collector_session_close.py`（`4/4`）、`test_c1_collector_and_session_bars.py`（`4/4`）、`test_d2_live_preload_and_archive_append.py` 功能门禁 `D2-G1..G3`（`3/3`）、`research-ui/tests/test_tq_pro_archive_cutover.py`（`5/5`）及天勤采集公共支撑单测 `11` 文件（`107/107`）全部通过。
  - **口径排除项披露（零隐瞒）**：① `test_d2_g4_audit_zero_drift` 硬编码旧节点数 `records == 38`（`AUDIT-00 v3` 已扩至 `57` 节点且基线 `f61a242f` 存在 `WO2-S05-S1` 原地重封漂移），按铁律 9 不原地篡改已封板测试脚本；② 两个 `2026-10/11` 旧 `curated/tianqin` 退役管线测试文件（`test_index_pipeline.py`、`test_direct_minute_migration.py`，已在 `27d0bd2f` 退役解耦）不在现役 `tq-pro-archive` 采集管线口径内。

---

## 3. 实盘运行态、回放对账与夜盘 / 日终抽查时间表

1. **同夜历史实盘回放对账（`2026-12-24 21:00` – `2026-12-25 02:30 CST`）**：
   - 基于本地 `19` 标的 `1m.json` 截断至 `2026-12-25 02:30 CST` 实测：修复前 `17` 根跨夜未满额尾棒为 `True`，修复后 **`17 / 17` 全部转为 `False`**；调用 `sync_all_pairs_with_run_engine` 对 `15` 监控品种 × `5` 周期对回放，当晚信号（`FP_KQ_i_SHFE_sp_240m_60m_1798146000_short`）及在途持仓与修复前 **`0` 差异**。
2. **重启后日终基线核验（`2026-12-25 19:37 CST`）**：
   - 新守护进程 `PID 56336` 启动预载 `114 / 114` 归档序列（`5.5s`）、直订就绪 `76 / 76`（`53.6s`），`monitor_daemon.py`（`PID 17217`）连续运行无中断；抽查全部 `19` 启用标的 × `6` 合成周期 = **`114 / 114`** 份文件，周五 `15:00` 已收盘日终尾棒均为 `is_complete=True`。
3. **待执行实盘夜盘与周一日终抽查点（Stage-2 终验槽位）**：
   - **抽查点 A（周五夜盘盘中，拟 `2026-12-25 21:35 / 22:35 CST`）**：核验 `14` 夜盘品种在途尾棒 `is_complete == False`。
   - **抽查点 B（周五夜盘收市跨周末，拟 `2026-12-26 02:35 CST` 后）**：核验 `17` 根跨夜未满额尾棒（`8` 个 `23:00` 品种 `240m` + `3` 个 `02:30` 品种 `60m/120m/240m`）保持 `is_complete == False`；核对当晚 `live_monitor` 信号输出与离线回放 `0` 差异。
   - **抽查点 C（周一交易日日终收盘，拟 `2026-12-28 15:20 CST` 后）**：核验上述跨夜尾棒合并周一白盘分钟后在 `15:00 / 15:15` 日终全部转为 `is_complete == True`。

---

## 4. 留痕与 `audit.py` 校验披露

- 已登记：[WO-LIGHT-IS-COMPLETE-20261225.md](../../handoff/workorders/WO-LIGHT-IS-COMPLETE-20261225.md)、[DELIVERY_IS_COMPLETE_20261225.json](DELIVERY_IS_COMPLETE_20261225.json)、`NOW.md` 与 `research_audit/records/TQ-IS-COMPLETE-20261225.json`（显式依赖 `TQ-SESSION-CONV-20261224`，`unregistered_or_unlinked_work = {}`，新节点自身 `6 / 6` 证据哈希 `0` 漂移）。
- **受保护资产守恒**：`e08_backtest/core_v1/FROZEN.sha256` `11 / 11` 通过；`runs/evolution_ledger.jsonl` SHA-256 `705bd062...` `0` 改动；`research_audit/records/` 原有 `57` 份 JSON `100%` 字节守恒；`strategy-research-v2/` 未读取、未暂存、未触碰。
- **`audit.py check` 退出码说明**：`audit.py` 无历史源码覆写豁免机制（对历史节点 `evidence` 直接校验当前工作树文件哈希）。当前 `audit.py check` 报出 `2` 组既有/原地演进快照差异：① 开工前基线 `f61a242f`（`WO-2.1`）原地更新 `work/wo2_s05_s1/` 产生的 `WO2-S05-S1` 5 文件差异；② 本工单授权原地修复 `live_collector.py` 与 `session_bars_core.py` 相对上游 `TQ-SESSION-CONV-20261224` 快照的 2 文件演进（`impact` 图谱精确指向本修复节点 `TQ-IS-COMPLETE-20261225`，旧节点按不可篡改铁律保留原值不回写）。
