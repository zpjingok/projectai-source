# 2026-11-25 落地分尺度中观行情演变识别器 `meso_wave_evolution/v1.py`（`D-59`）

## 1. 锁定决策
- 依据 ZPJ 确认的“先做 `R1/R2` 分尺度中观状态识别器（区分良性行走区间 vs 过慢衰竭 vs 过快超伸），再接 `X1` 出场路由”，创建纯 `D-59` 零盈亏模块 [quant_lib/regimes/meso_wave_evolution/v1.py](../../quant_lib/regimes/meso_wave_evolution/v1.py)。
- 严格分尺度独立出态：`5_10_20` `(5,10,20)`、`10_20_35` `(10,20,35)`、`20_35_60` `(20,35,60)`，共用同一套基于 $1/\sqrt{N}$ 扩散噪声底（`vmin_m=0.35/sqrt(m)`, `vmin_s=0.35/sqrt(s)`, `vmax_f=1.40/sqrt(f)`）与线性滤波稳态滞后（`0.5*(m-f)`, `0.5*(s-m)`）的零魔数物理算子，绝不混成一个大 `OR`。
- 不对称风控设计：
  - `过慢 (S3_DECAY_OR_TS)`：封禁入场追单，并置位 `tighten_open_exit=True`（供后续 `X1` 触发在途止损收紧）；
  - `过快 (S5_OVERFAST_CLIMAX)`：仅置位 `ban_climax_chase=True` 禁追，绝不直接平仓已有肥尾持仓（规避 `Run 202 P1_DumpAll` 教训）。

## 2. 产物路径
- 模块本体：[quant_lib/regimes/meso_wave_evolution/v1.py](../../quant_lib/regimes/meso_wave_evolution/v1.py)（及 [`__init__.py`](../../quant_lib/regimes/meso_wave_evolution/__init__.py)）
- 单测与 P0 审计：[quant_lib/regimes/meso_wave_evolution/test_meso_wave_evolution.py](../../quant_lib/regimes/meso_wave_evolution/test_meso_wave_evolution.py)
- 样本母本池：[quant_lib/regimes/meso_wave_evolution/samples_pool.json](../../quant_lib/regimes/meso_wave_evolution/samples_pool.json)
- 索引同步：[quant_lib/INDEX.md](../../quant_lib/INDEX.md)、[NOW.md](../../NOW.md)

## 3. 下一步
- 等待 ZPJ 后续提供更多“漂亮整体走势 / 非良性演变”样本（`STR-V2-*` 或 `品种+周期+时间窗`）微调验证，或随时批准将 `tighten_open_exit` 接入 `X1` / Workbench 观察。

## 4. `SHFE.ru` `5m MA20` vs `10m MA10` `100` 分钟单均线 `2:1` 同构生命周期与三层架构蓝图
- **物理同构实证**（`KQ.i@SHFE.ru` `2026-11-23 13:35 ~ 2026-11-24 09:30`）：`5m × 20 = 100 分钟` 与 `10m × 10 = 100 分钟` 按严格 `2:1` 棒数展开五阶段：
  - 起弧底：`5m 11:15~13:30`（`18150.00`） vs `10m 11:10~11:20`（`18146.60`）
  - 一段零断档推进：`5m 13:35~21:10`（`20` 根 = `1.0p`, `20/20 v20>0`, `+184.00pt`, 峰 `+0.326A`） vs `10m 13:30~21:00`（`10` 根 = `1.0p`, `10/10 v10>0`, `+187.60pt`, 峰 `+0.434A`）
  - 浅凹 S 换挡：`5m 21:15~21:50`（`8` 根 = `0.4p`, `-36.75pt` = `20.0%` 回撤至 `18301.80`） vs `10m 21:10~21:40`（`4` 根 = `0.4p`, `-34.70pt` = `18.5%` 回撤至 `18308.50`）
  - 二段零断档推进：`5m 21:55` 拐起（`v20=+0.013A`）后连走 `21` 根（`1.05p`, `+235.25pt` 至 `09:35` `18537.05`） vs `10m 21:50` 拐起（`v10=+0.021A`）后连走 `11` 根（`1.10p`, `+231.30pt` 至 `09:30` `18539.80`）
  - 圆弧顶翻负：`09:40~09:50` `5m v20: +0.152A -> +0.037A -> +0.025A -> -0.001A (C=18456)` vs `10m v10: +0.199A -> +0.030A -> -0.003A (C=18472/18437)`
- **暴露三大盲区**：
  1. `10m 21:50` 命中 `inc:cand_scurve_v2_t1_10_20_35:KQ.i@SHFE.ru:10m:1795470600:long`（`entry=18353, sl=18189, stop=33t`），但 `5m 21:55` 因 `v2_dual_track_engine.py` 硬卡 `f<=10` 而漏报 `MA20`；
  2. `10m 1795470600` 最高冲至 `18708`（`+2.16R`），挂 `Wait3R` 最终回吐至 `-0.6098R (2t)`，而单均线圆顶 `09:40~09:50` 离场可锁定 `+0.51R ~ +0.73R` 毛利；
  3. 全程 `MA60` 向下（`18499 -> 18374`），验证单均线本身已能独立闭环。
- **三层模块化架构蓝图**：`第 0 层 single_ma_lifecycle(p)`（参数按 `p` 线性伸缩） → `第 1 层 ma_arc_turn`（`0->1` 平滑圆弧底/顶） → `第 2 层 meso_wave_evolution(f,m,s)`（三线走廊）。
- **追记样本池**：[quant_lib/regimes/meso_wave_evolution/samples_pool.json](../../quant_lib/regimes/meso_wave_evolution/samples_pool.json) 与 [quant_lib/entries/s_curve/samples_pool.json](../../quant_lib/entries/s_curve/samples_pool.json)。
