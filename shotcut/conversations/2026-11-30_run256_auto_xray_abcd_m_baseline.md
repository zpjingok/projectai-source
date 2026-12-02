# 会话纪要 — `ABCD+M` 自动体检讨论定案与 `Run 256` 15 品种首轮基线裁决（2026-11-30）

## 1. 本轮锁定的关键决定（Decisions Locked In & Why）
1. **全局彻底剔除沪金（`SHFE.au`）、沪银（`SHFE.ag`）**：
   - 决定：后续回测、预备役、正式影子与实盘范围统一彻底剔除 `au / ag`（废止旧 `D-79` 共享槽位），主池直接固定为剩余 **15 个标准品种**，从根源杜绝贵金属单边牛市贝塔掩盖普通商品上的真实盈亏。
2. **确立“两层只读 `ABCD+M` 体检”替代“18 特征自动穷举 X 光”**：
   - 原因：18 特征 `Q1..Q5 × Depth<=2` 在 1.5 年设计段或几十笔前向上自由度过高易过拟合噪声，拿 `Incubator` 筛规则还会污染前向样本外，且外部通用特征扫不出状态机内部衔接 Bug。
   - 定案架构（已落地于 [`auto_xray_abcd_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/auto_xray_abcd_v1.py)）：
     - **L1 通用成交账本层**：`A 瞬死 / B 大回吐 / C 慢磨占槽僵尸 / D 真肥尾 / N 常规` 互斥完备五桶（`0.00R` 闭合对账）、`Incubator` `START_DATE` 前滚窗与真前向物理隔离、`Cap_FreeBE=8` 满槽拒单影子净 R（`Blocked-Signal Shadow R`）、`MAR_R`、去 Top 2 品种净 R（`ExTop2`）与品种中位数、以及严格收盘存活因果截面 `T_CLOSE25` vs `T_WICK25_REJ`。
     - **L2 冻结状态机交叉层**：零阈值搜索，只读挂载 `ma_cascade_v2`、`twin_ma_floor(50,60)`、`forefront_ma_sync`、`turtle_soup_v4`、`ma_puff_shrink`、`ATR14/tick` 输出固定交叉表。
     - **外挂 `Bucket_M`**：静态审计 `samples_pool.json` 15 品种覆盖率与 `I 类机制缺陷` vs `II 类阶段门控` 分类。
3. **验证结果证实工具高价值，并提前拦住一项重大负向改动**：
   - **`11-28 统筹蓝图` 第 3 步 `orbit_rail_exit_v3`（`MFE >= 2.0R & dC35 >= 3.4 ATR & 失速 K -> 2-Bar 棘轮`）正式标为【已证伪废弃 / ABANDONED】**：全量 15 品种实测 `2.0R <= MFE < 3.0R` 本身显著赚钱（`FS3 +138.75R / P3 +99.58R`），下调门槛至 `2.0R` 后温和 `2-Bar` 棘轮在 `FS3_Core` 亏 `-133.36R`（`Top 5%` 肥尾留存跌至 `61.99%` << `95%`），在 `P3_Swing` 亏 `-97.07R`（肥尾留存 `58.48%`）。橡胶 `30m` 与棕榈油 `1d` 仅为 `N=2` 个案，**保持 `orbit_rail_exit_v2` 原版 `3.0R` 门槛不动**。

---

## 2. 核心实证数字与文件路径（Keepers）
- **新增代码与报告**：
  - 诊断模块：[`auto_xray_abcd_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/auto_xray_abcd_v1.py)（`sha12=34e33cb19fa1`）、[`FORMULA.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/FORMULA.md)、[`test_auto_xray_abcd_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/diagnostics/test_auto_xray_abcd_v1.py)（`5/5 OK`）。
  - 回测报告：[`Run 256 report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-30_256_auto_xray_abcd_m_baseline_ag_explore/report.md)、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-30_256_auto_xray_abcd_m_baseline_ag_explore/results.json)（`31/31` 冻结模块零改动，`core_v1 17/17 OK`，`report_num_verify=True`）。
- **15 品种（无金银）干净基准（`Design_2025_2026` · 扣 2 tick）**：
  - `Evo2_v2 (5m..1d)`：`Indep 2,234t +708.97R` | `SplitBook Cap8 1,560t +361.34R`（`DD 36.04R [18.02%]`, `MAR_R 5.322`, `13/15` 品种正, `ExTop2 +235.08R`, 中位数 `+21.41R`, 满槽拒单 `-3.28R`）。
  - `FS3_Core (15m..1d)`：`Indep 2,928t +591.48R` | `Shared Cap8 1,361t +270.15R`（`DD 66.40R`, `MAR_R 2.160`, `ExTop2 +120.50R`, 中位数 `+19.83R`, 满槽拒单 `-4.01R`；预备役 `900b` 滚窗去金银后 `+307.89R`）。
  - `P3_FS3_Swing (60m..1d)`：`Indep 1,356t +409.49R` | `Shared Cap8 762t +257.88R`（`DD 57.99R`, `MAR_R 2.361`, `ExTop2 +91.17R`, 中位数 `+12.36R`, 满槽拒单 `-7.45R`）。
  - `100W 双袖珍 (Evo2 Cap8 + P3 Cap3)`：`0.35R` 达 **`+426.48R`**（`DD 35.35R`, `MAR_R 6.403`）；`0.50R` 达 **`+454.39R`**（`DD 35.39R`, `MAR_R 6.816`）。
- **真正值得修的入场病灶（`L2` 交叉定位）**：
  - `FS3_Core` 残留漏入 `UNBROKEN_BOX_COIL` 箱体内 `126` 笔净亏 `-40.88R`（桶 A `40.48%`）；
  - `P3_Swing` 入场 `FF4_HARD_DESYNC`（`MA5-MA10` 硬失步）`140` 笔净亏 `-5.38R`（vs `FF1_FULL_SYNC +401.90R`）。
- **前向观察轨现状**：
  - `Incubator` 现存 `17` 条完整交易轨（超拟议 `<=8` 限额 `9` 条，旧 `cand_duckhead_*` 5 轨与重复 `v1` 可归档）+ `10` 条原子探针轨；
  - 正式影子 `26` 席 15 品种真前向 `2,460` 笔 `+316.61R`（尾部 `M-Chan_Turn -25.26R`、`P-G120_Tiered -24.06R`、`NR-P3_Big_120m2d -20.21R`）。

---

## 3. 下一步具体行动（Next Concrete Step — 待 ZPJ 拍板）
1. **制度与清理（`D-81`）**：将“15 品种全局清退 `au/ag` + 两层 `ABCD+M` 协议 + 预备役交易轨 `<=8` 限额”写入 `DECISIONS.md (D-81)` 与 `SOP §0.2`，并经授权归档超额旧预备役轨（`cand_duckhead_*` 及旧 `v1`）与同步 `live_monitor` 15 品种配置。
2. **策略研发聚焦第 2 步（砍掉已证伪的第 3 步 `orbit_rail_exit_v3`）**：只推进 `11-28 统筹蓝图` 中有数据支撑的 **I 类机制修复与入场提纯**（`ma_cascade_v3` `ATR` 闪退迟滞/破 `MA60` 释放旧冲突 + `FS3` 剥离箱体残留 + `goodk_seq / rail_touch_goodk_v2` 修 `m=2` 截断与 `FF4_HARD_DESYNC` 前锋失步）。


---

## 4. `A GO` 第二阶段执行结果（`D-81` 落盘 + 15 品种监控切换 + `Run 257` 正交消融 · 2026-12-01）

1. **制度与监控清理已完成**：
   - [`AGENTS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/AGENTS.md) 原位更新（`60/60` 行）、[`DECISIONS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/DECISIONS.md) 登记 `D-81`（取代 `D-79`）、[`MODULAR_RESEARCH_AND_BACKTEST_SOP.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md) 升级 `§0.2`；[`11-28 蓝图`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-11-28_pre_build_synthesis_multirail_goodk_exit_blueprint.md) 模块 3（`orbit_rail_exit_v3` `2.0R` 棘轮）正式标为 **【已证伪废弃 / ABANDONED】**。
   - [`live_monitor/config.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/config.json) 已剔除 `SHFE.au / SHFE.ag`（锁定 15 标准品种）；`cand_scurve_v3_c8_non_v2` 与已退役 `duckhead` 状态快照已归档至 `_archive/`（预备役完整交易轨压至 `6 <= 8` 条），`runner.py --once` 已刷新 15 品种快照（`20` 轨 `33,487` 信号）。
2. **`Run 257`（[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-30_257_cascade_v3_goodk_v2_ablation_ag_explore/report.md)）核心裁决**：
   - **【胜出保留】`A1_CascV3_F1 × RTG_v1`**（[`ma_cascade_v3.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v3.py) `F1_ConflictRelease_CoilClean`：全阶段清零未破箱体 + 越 `MA60` 释放旧 `120/168` 假冲突，零迟滞，保留 `RTG_v1` 2 棒紧止损）：波段 `Swing_60m_1d` 箱内漏单 `94->0`，横盘假阳 `2.64%->1.55%`，`Indep +409.49->+442.05R (+32.56R, 桶D 99.80%)`，`Cap8 +257.88->+286.07R (+28.19R, DD 57.99->49.10R, MAR 2.361->3.093, ExTop2 +127.87R, 中位数 +16.27R)`，全过 `D-81` 硬锁。
   - **【淘汰废弃】**：① `[0.08, 0.15]` 迟滞 `F2`（全市场不及更简 `F1`）；② `Early_T1` 早导放行贴轨好 K `F3`（`Core -105.36R`）；③ `rail_touch_goodk_v2` 直接替换 `RTG_v1`（3~5 棒母线止损扩大 `27%` 触发单风险分母 `R0`，使桶 D 肥尾留存跌至 `81.68%~85.99% < 95%`）及独立 `Option B`（`ExTop2 -8.82R`）。
3. **下一轮拍板**：是否将波段袖珍轨升级为 `cascade_v3_p3_fs3_swing_60m_1d_v2`（挂载胜出的 `CascV3_F1` + 原 `RTG_v1` + `ORX6`）接入预备役观察轨（当前交易轨 `6/8`，尚余 `2` 槽）。


---

## 6. 2026-12-01 追加落地：`cand_cascade_v3_p3_fs3_swing_60m_1d_v2` 挂载 + Workbench 预备役全英文 ID
- **预备役新轨上线（`7/8` 完整交易轨，`START_DATE=2026-12-01`）**：
  - 配方：`quant_lib/strategies/cascade_v3_p3_fs3_swing_60m_1d_v2.py`（单测 `test_cascade_v3_p3_fs3_swing_v2.py` + `test_incubator*` `16/16 OK`）
  - 挂载壳：`live_monitor/incubator/strategies/cand_cascade_v3_p3_fs3_swing_60m_1d_v2.py`（`ma_cascade_v3 F1 × RTG_v1 × ORX6`，`60m..1d`，15 品种池与 `v1` 同台前向对照）
- **Workbench 预备役策略名统一为英文 ID**：
  - 修改 `research-ui/static/{incubator-signals,incubator-board,paper-ledger,model-review,app}.js` 与 `research-ui/static/index.html`（`?v=20261201_inc_en1`），所有预备役筛选器、看板、账本与图上标签统一显示英文 `strategy_id`（保留中文 `label` 为 hover `title` 与搜索关键词；`test_incubator_signals.cjs`、`test_incubator_board.cjs`、`test_paper_ledger.cjs`、`test_model_review_frontend.cjs` 全过，刷新浏览器 `Cmd+R` 即生效，无需重启 `8780`）。
