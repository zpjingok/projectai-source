# 会话结论记录：预备役看图清理（下线老鸭头 + `V2` 去重 + 上线 `C8` 补漏轨）

- **日期**：`2026-11-25`
- **背景与核心判断**：实测 [signals_index.json](../../live_monitor/state/incubator/signals_index.json) 看图窗口同品种同周期同向重合度后，确认 **`C8_MacroOrC2` 不能替代 `V2 S-Curve`**——`V2` 4 底轨去重 `642` 根信号中，`C8` 在 `±0/±2/±10` 棒内仅覆盖 `26.2% / 33.6% / 43.6%`，替代会直接漏掉 `56.4%~66.4%` 的高盈亏比主干（`V2 All_9TF +0.3196R/t` vs `C8 +0.1554R/t`）；图面重复感主要来自 `V2 t1_5_10_20` 与 `_e3` 同根叠标（`898-642=256`）及 `老鸭头 V1`（`1,041` 标、预备役前向 `59` 笔 `-40.86R`）。
- **为何保留 `15m`**：`Run 223` 中 `15m` 本身双年正收益（`StepBE +41.75R / Wait3R +39.88R`），`Excl_15m` 仅用于回测账户降回撤；看图阶段剔除 `15m` 会造成中短周期看图盲区，故最终确定保留 `15m`。

## 已执行改动（正式影子 `#1~#26`、`shadow_strategy_ledger.py` 与全部冻结引擎零改动）
1. **归档下线全部 `5` 条 `老鸭头 V1`**：将 `cand_duckhead_*.py` 全部移入 [`live_monitor/incubator/strategies/_archive/`](../../live_monitor/incubator/strategies/_archive/)，清除 `1,041` 个刷屏标。
2. **消除 `V2` 同根双标**：将 [`cand_scurve_v2_t1_5_10_20.py`](../../live_monitor/incubator/strategies/cand_scurve_v2_t1_5_10_20.py) `TIMEFRAMES` 收窄至 `("240m", "1d", "2d")`（`81` 标），与只跑 `5m..120m`（含 `15m`）的 `cand_scurve_v2_t1_5_10_20_e3`（`148` 标）实现 `0` 重复；`V2` 合计标签由 `898` 降至 `750`。
3. **上线 `C8` 因果补漏看图轨**：
   - 配方 [`quant_lib/strategies/scurve_v3_c8_non_v2_v1.py`](../../quant_lib/strategies/scurve_v3_c8_non_v2_v1.py)（`sha12=b28c45589cb5`）+ 预备役插件 [`cand_scurve_v3_c8_non_v2.py`](../../live_monitor/incubator/strategies/cand_scurve_v3_c8_non_v2.py)（`STRATEGY_ID=cand_scurve_v3_c8_non_v2`, `LABEL=S弯v3·C8新增补漏`, `EXIT_SCHEME=X-CH3_Wait3R`）。
   - `TIMEFRAMES = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")`：`3m` 跑 `C8_MacroOrC2_3mC2Only`，`5m..1d` 跑 `C8_MacroOrC2` 并仅检查同 `(sym, tf, side)` `[j-2, j]` 因果窗口（不看未来 `j_v2 > j`）剔除已被 `V2` 四轨命中的买点。

## 验证结果
- 因果右截断 & 仿射镜像不变性（`KQ.i@CZCE.OI` `3m 21t / 15m 111t / 60m 118t`）：`trunc_diffs=0`、`mir_diffs=0`。
- `runner.py --once` 重刷成功：`active_strategies=13`, `total_signals=29,941`；`cand_duckhead_*=0`；`V2 twin duplicates=0`；`V2 vs C8 same-bar overlaps=0`。
- `cand_scurve_v3_c8_non_v2` 分周期标签分布（共 `999`）：`3m=8, 5m=121, 10m=122, 15m=127, 30m=125, 60m=123, 120m=118, 240m=137, 1d=118`。
- 冻结模块哈希完整：`v3_unified.py=eaa55dc5a5ad`、`c8_macro_or_c2.py=bccec0658455`、`v2_dual_track_engine.py=ab137549843c`、`scurve_c8_3m_early_climax_v1.py=1044bf70f3c0`。
