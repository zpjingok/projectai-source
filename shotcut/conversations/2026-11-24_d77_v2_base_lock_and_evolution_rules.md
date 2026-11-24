# 会话记录 · 2026-11-24 `D-77` 锁定 S 弯 `v2.0` 研究底座、协作流转型与宪法修订

## 1. 最终锁定决策（ZPJ `ok` 拍板）
1. **锁定 1 号研究底座**：正式将 [`Run 196` `scurve_dual_track_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py)（`sha12=ab137549843c`, `D-75` 连续棒序）设为只读锁定的 **S 弯 1 号研究底座**；`live_monitor/` 实盘配置保持不动。
2. **协作流切换（停用默认 20 卡 HTML 盲审挑刺循环）**：ZPJ 随手提交好样本 (`STR-V2-xxxx/S-xxxx`) → AI 先在现有全部策略里做适配体检（`D-74` 合理结构窗，不拧 `j=0`）→ 已覆盖则零改代码；未覆盖则归簇后新开独立编码子策略，以扣费真走势净 R 与回撤为裁判。
3. **外挂背景开关 + 均线/K 线双轮驱动 + 禁单轮判死刑**：不往 `V2` 内部硬塞补丁，改在底座旁外挂独立开关子策略与动态演变离场（如 `MA35` 筑底圆弧+依序穿线、跨周期 K 线五拍蓄势突破、`MFE`+走缓换离场）；单轮无条件未过只做条件挂起，不永久封杀机制。
4. **面向未来大模型的永久样本资产制（兼容 [`a9837cb1`](conversation://a9837cb1-7a3f-4f3a-a302-1d68859a0ef1) `quant_lib/` 目录规划）**：每个研究分支常驻分尺度累计 `samples_pool.json`，即使纯讨论未开 Run，对话中提及的任何新样本号或原始 `品种+周期+时间窗` 必须当轮追记入池。

## 2. 本轮实证数据与样本核对纪要（供 `quant_lib/` 后续研究使用）
- **碳酸锂 `120m` 漏单与早晚进场对比（`Run 196 V2`）**：
  - `STR-V2-0012/S-0584` (`s60m 10/20/35`) 与 `S-0585` (`s120m 5/10/20`) 均于 `dj=0` 命中；`S-0374` (`30m`) 与 `S-0599` (`s30m`) 于 `20/35/50(60)` 命中。
  - `STR-V2-0012/S-0376` (`GFEX.lc 120m`, `bar 2173 = 2025-10-22 10:00 UTC`): 卡死于死数字边界——`bar 2173` `keep=0.57 < 0.60`，`bar 2174` `steady_len=23 > 22`。
  - `STR-V2-0012/S-0497` (`GFEX.lc 120m`): `Track2 10/20/35` 于 `2025-11-13 08:00 UTC` (`bar 2236`, 阶段 `8:5`) 提前进场，最大浮亏 `-0.46R` 扛过回调后峰值赚 `+5.86R`；用户倾向的对称点 `2025-11-17 08:00 UTC` (`bar 2244`, 阶段 `10:11`) 因 `tot=21>20` 与 `keep=0.55<0.60` 漏认，且大阳线收完使止损宽翻倍（`2547 -> 4895`），峰值缩水为 `+2.29R`（提示应在 `11-14 14:00` 调整末端或下钻子周期找起爆点）。
- **新发现可外挂开关/子识别器簇**：
  1. **簇 A · `arc_ma35_seq_cross`**：`MA35` 减速筑底圆弧翻正 + `MA5→10→20` 依次穿 `MA35`，兼容弯 `MA10` 与强趋势直 `MA10`——代表样本：`STR-V2-0012/S-0728` (`DCE.p2701 5m`), `S-0497` (`GFEX.lc 120m`), `S-0607` (`DCE.jm 15m` 逆大线需快走)。
  2. **簇 B · `kline_5beat_impulse_shakeout_breakout`**（相差 576 倍周期同构 5 拍结构）：① `KQ.i@DCE.p 5m` `2026-11-24 14:00~14:40 UTC`（`10745..10753`）；② `KQ.i@GFEX.lc 2d` `2025-11-14 ~ 2025-12-10`（`280..289`）：大阳立桩 (`+1.52 / +2.04 ATR`) → 单根急阴不破底 (`-1.14 / -1.70 ATR`) → 阳反抽稳住 (`+0.83 / +0.94 ATR`) → 缩幅长上影试盘星 (`+0.08/+0.10 ATR`, 上影 `62%/66%`) → 光脚实体爆发阳 (`+1.35~+1.93 / +1.02 ATR`)。
  3. **MT4 `10-20-35` 动态演变离场动机**（`MT4-007` `XAU_OIL` 原数据）：`Combo_Base_10_Stop8t_Wait3R` `359` 笔 `-54.83R` 中，`266` 笔亏单里 `144` 笔曾浮盈 `>=0.5R`、`78` 笔曾 `>=1.0R`、`23` 笔曾 `>=2.0R` 后坐过山车变 `-1R`；`Track1_B4_10` 逆大河 `40` 笔亏 `-21.50R`，河内缠绕 `70` 笔反而赚 `+9.76R`。

## 3. 修改与新增文件清单
- [`AGENTS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/AGENTS.md)（严格维持 `60` 行上限）
- [`knowledge/DECISIONS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/DECISIONS.md)（新增 `D-77`）
- [`knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md)（同步第 1 阶与铁律 3）
- [`knowledge/STRATEGY_ROSTER.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_ROSTER.md)（`Run 196 V2` 升为只读锁定 S 弯 1 号研究底座）
- [`NOW.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)
- 首份累计样本母本库：[`strategy-research-v2/MR-模型复盘/scurve_samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-%E6%A8%A1%E5%9E%8B%E5%A4%8D%E7%9B%98/scurve_samples_pool.json)（`52` 唯一正例去重归集分 `3` 尺度 + `47` 硬反例 + `14` 历史盲审队列 + `3` 新研究簇含今日原始时间窗）

## 4. `quant_lib/entries/s_curve/` 归位与 `🧪 预备役看板` 接入（2026-11-24）
- **底座迁移与适配器**：
  - 将 `Run 196` 冻结引擎原样复制至 [`quant_lib/entries/s_curve/v2_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/v2_dual_track_engine.py)（SHA256 `ab137549843c635e3069aa67242e0c79d3fe55b86934db2a852d45ba11800f04` 零字节差）。
  - 新建因果适配器 [`v2_core.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/v2_core.py)（`min_j=0`、`shift_p0=True` 计算形态、止损与入场价严格基于未平移原价、`pb_ext ± 1t`、`min_stop_ticks >= 8.0`），更新 [`__init__.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/__init__.py) 与 [`quant_lib/INDEX.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/INDEX.md)。
  - 将母本库样本（`24` covered / `29` missed / `47` hard negatives + `3` 个新研究簇）只增同步至 [`quant_lib/entries/s_curve/samples_pool.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/entries/s_curve/samples_pool.json)。
- **4 条独立预备役插件上线**（`START_DATE="2026-11-24"`, 全 9 周期 `5m..2d`, 薄壳经 [`_scurve_v2_core.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/strategies/_scurve_v2_core.py) 调用，实盘与 `26` 席正式影子未动）：
  1. [`cand_scurve_v2_t1_5_10_20.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/strategies/cand_scurve_v2_t1_5_10_20.py) (`S弯v2·轨1稳加速5-10-20` · `X-CH3_StepBE`): `--once` `229` 信号（`fwd_closed=4 / fwd_open=3`, `fwd_net_r=-4.05`, `fwd_net_2t_r=-4.47`）
  2. [`cand_scurve_v2_t2_5_10_20.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/strategies/cand_scurve_v2_t2_5_10_20.py) (`S弯v2·轨2载体5-10-20` · `X-CH3_Wait3R`): `--once` `237` 信号（`fwd_closed=5 / fwd_open=5`, `fwd_net_r=-5.06`, `fwd_net_2t_r=-5.51`）
  3. [`cand_scurve_v2_t1_10_20_35.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/strategies/cand_scurve_v2_t1_10_20_35.py) (`S弯v2·轨1稳加速10-20-35` · `X-CH3_Wait3R`): `--once` `112` 信号（`fwd_closed=0 / fwd_open=1`, `fwd_net_r=0`, `fwd_net_2t_r=0`）
  4. [`cand_scurve_v2_t2_10_20_35.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/strategies/cand_scurve_v2_t2_10_20_35.py) (`S弯v2·轨2载体10-20-35` · `X-CH3_Wait3R`): `--once` `168` 信号（`fwd_closed=1 / fwd_open=1`, `fwd_net_r=-1.0`, `fwd_net_2t_r=-1.17`）
  - 汇总写入 [`signals_index.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/state/incubator/signals_index.json)（`active_strategies=15, total_signals=21,098`，`0` 警告/报错）。
- **连带修复与验证**：补齐 sibling 重构 [`exit_ts_ma5_exhaust_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/incubator/strategies/exit_ts_ma5_exhaust_v1.py) 缺失的 `_safe_tick_size` 重导出；验证 [`test_cand_scurve_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/test_cand_scurve_v2.py)（`4/4`）、[`test_incubator.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/test_incubator.py)（`6/6`）、[`test_cand_goodk.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/test_cand_goodk.py)（`3/3`）、`core_v1`（`17/17`）及 [`test_incubator_board.cjs`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/tests/test_incubator_board.cjs) 全通过。
