# `quant_lib/` 模块化公式索引

> 约定：新研究的**行情状态识别（`regimes/`）**、**入场子策略（`entries/`）**、**出场子策略（`exits/`）** 按分支目录 + 版本号存入本库；各分支目录内维护只增不减的 `samples_pool.json`（D-77）。回测（`e08_backtest/runs/`）与预备役（`live_monitor/incubator/strategies/`）统一从此导入。

## 1. 行情状态识别 (`quant_lib/regimes/`)

| 分支目录 | 模块 / 版本 | 一句话说明 | 来源 / 备注 | 样本池 |
|---|---|---|---|---|
| `macro_4regime` | 待迁移/新迭代 | 宏观 4 状态背景路由开关（BigTrend / Band / Chop 等） | Run 186 起步 | [`samples_pool.json`](regimes/macro_4regime/samples_pool.json) |
| `dynamic_ma_v4_ref` | `__init__.py`（转发 `live_monitor.dynamic_blocks.v4_engine`） | 冻结版动态均线耦合状态机、平行轨道、二段背离纯公式参考入口 | `live_monitor/dynamic_blocks/v4_engine.py` | [`samples_pool.json`](regimes/dynamic_ma_v4_ref/samples_pool.json) |

## 2. 入场子策略 (`quant_lib/entries/`)

| 分支目录 | 模块 / 版本 | 一句话说明 | 来源 / 预备役对接 | 样本池 |
|---|---|---|---|---|
| `s_curve` | `v1_core.py`, `v2_dual_track_engine.py`, `v2_core.py`, `v1_relay_scorer.py`, `v4_7_relay_v3.py` | S curve 入场家族（10-20-35 / 5-10-20 F3/F4 纯 SMA、Run 196 V2 双轨研究底座 `D-77` 与三线接力/评分；`v4_7_relay_v3` 仅旧对照） | Run 171~173, Run 189, Run 196 · `cand_duckhead_*`, `cand_scurve_v2_*` | [`samples_pool.json`](entries/s_curve/samples_pool.json) |
| `goodk` | `v1_core.py` (`scan_goodk_single_k1`, `fractal`, `consec`, `trend`) | 好K（单K / 分型 / 顶底连K v2 / 顺势K）+ MA 拐头/穿越 | `STR-V2-0010` · `cand_goodk_*` | [`samples_pool.json`](entries/goodk/samples_pool.json) |

## 3. 出场子策略 (`quant_lib/exits/`)

| 分支目录 | 模块 / 版本 | 一句话说明 | 来源 / 预备役对接 | 样本池 |
|---|---|---|---|---|
| `ma_spoon` | `v1_1.py` (`scan_ma_spoon_v1_1`, `detect_signals`) | 急跌/急涨快线勺子减速离场与 5K 防追单 | Run 168 · `cand_ma_spoon_v1_1` | [`samples_pool.json`](exits/ma_spoon/samples_pool.json) |
| `ma5_exhaust` | `v1.py` (`scan_ts_ma5_exhaust_causal`, `detect_signals`), `v2_unified_fsm.py` (`scan_unified_exhaust_fsm`, `extract_decay_zone_mask`) | `v1`：TS 极致斜率深回调 MA5 失速警示；`v2_unified_fsm`：双层 `S3` 禁顺追阶段 + `S4_TS_REJECT/S4_HARD` 离场切换传感器（Stage-1 24卡视觉通过） | Run 167 · `exit_ts_ma5_exhaust_v1`；Run 188（未挂预备役） | [`samples_pool.json`](exits/ma5_exhaust/samples_pool.json) |

## 4. 回测与实验记录 (`quant_lib/backtests/`)

- **新实验区**：[`quant_lib/backtests/`](backtests/README.md)（新回测/研究 Run 统一建在此处，继续按 `e08_backtest/runs/RUN_REGISTRY.md` 取最大号 + 1）。
- **归档区**：`quant_lib/backtests/archive/`（放已废弃/退役老 Run，已迁入原 `_claude_legacy/`）。
- **老影子树原位保留**：现役 26 席影子仍在引用的老 Run 暂留 `e08_backtest/runs/`，待裁判结束后再逐步迁入。

## 导入示例

```python
from quant_lib.entries.s_curve import v1_core as s_curve_v1
from quant_lib.exits.ma_spoon import v1_1 as spoon_exit
from quant_lib.regimes import dynamic_ma_v4_ref as reg_v4
```
