# 2026-11-25 `Run 224` 持仓后「爆冲离轨 `MA3` 快收 + 零锁再入」vs「`S→MA轨道` 死拿」完整纪要

## 1. 一句话结论
- 状态 **`CLIMAX_MA3_ROUTING_DIAGNOSTIC`**：[`climax_orbit_fsm/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/climax_orbit_fsm/v1.py) 与 [`climax_ma3_exit/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/climax_ma3_exit/v1.py) 在样本（`S-0744` 转正 `+1.00R/+1.28R`、`S-0584`/`S-0746`/`Orbit_Hold` 零扰动）及 `C8` 续势再入（`+106.36R~+118.55R`）上严格生效，**但全市场无条件切 `CX1..CX4` 总体显著亏钱（主要因 `10m/60m` 把盘整初破后的正常加速误判高潮并 100% 全平砍掉肥尾），暂不接入主干、`Run 196 V2` 或 `live_monitor/`**。

## 2. 本轮落盘资产与 Hash（`Design_2025_2026 ONLY` · `Val_Look=0, MT4_Look=0`）
| 模块 / 脚本 | 绝对路径 | `sha12` | 测试状态 |
|---|---|---|---|
| `climax_orbit_fsm/v1` | `/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/climax_orbit_fsm/v1.py` | `98a084946e26` | `5/5 OK` |
| `climax_ma3_exit/v1` | `/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/climax_ma3_exit/v1.py` | `b47dfe62d641` | `3/3 OK` |
| `scurve_climax_orbit_routed_v1` | `/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/strategies/scurve_climax_orbit_routed_v1.py` | `ed4a214ac979` | 薄组装配方 |
| `Run 224` 回测主脚本 | `/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_224_climax_orbit_exit_reentry_ag_explore/run224_climax_orbit_exit_reentry.py` | `819ee719c424` | `172.45s`, `report_num_verify=True` |
| 样本清单 & 报告 | `/Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/backtests/2026-11-25_224_climax_orbit_exit_reentry_ag_explore/{report.md,results.json,samples_manifest.json}` | — | `Ref222 0差` + `core_v1 17/17 OK` |

## 3. 工程审计与关键决策（已锁定 / 已排查）
1. **macOS `fork` 死锁修复**：`mp.get_context("fork").Pool` 在调用 `r171/data_adapter` 与 `subprocess` 后子进程锁死于 `0%` CPU；改用 `mp.get_context("spawn").Pool(8)` 并加 `rs_cache`，150 单元加 `20`-seed RS 总耗时 `167.5s`。
2. **`ATR14` 浮点边界差异透明对账（已查清并留档）**：`r123.prepare_chart_arrays` 用未平移价格 + `cumsum` 计算 `ATR14`，而 `climax_ma3_exit/v1` 用 `p0`-平移价格 + `sliding_window_view` 计算 `ATR14`（保证 `K=1e9` 严格镜像与缩放零差）。两者数值差最大仅 `1.3245e-11`（`max_atr_diff_x1e12=13.2445`），仅在全市场 `4 / 29,246` 笔交易（如 `INE.sc 10m j=1971 bar 2054`）因推损线贴死 bar 极值翻 `1` 棒；`Ref222` 对 `Run 222` 精确 `0.00R` 复现（`3096/+712.02R`、`3007/+802.44R`、`6179/+709.65R`、`5291/+779.15R`），`p0`-平移 `Base` 聚合最大差仅 `0.19R`，且所有 `CX1..CX4` 同组用同一 `ectx` 严格公平配对。
3. **双底座绝不混池（已严格遵守）**：`Run 196 V2_All_Union` 与 `V3 C8_MacroOrC2` 全程各自独立 `IndepTF` 与 `SharedK1`。

## 4. 关键数字速查（全来自 `Run 224 report.md`）
- **三样本 & `SH 120m`**：
  - `S-0744` (`OI 3m j=9753`)：`StepBE Base -0.42R (18b)` / `Wait3R Base -1.07R (19b)` → **`CX1 +1.00R (9757, 4b)`** / **`CX2 +1.28R (9756, 3b)`**。
  - `S-0584` (`lc 60m j=2714`)：`+10.80R (38b)` 全政策零改；`S-0746` (`IM 3m j=9348`)：`+5.80R (39b)` 全政策零改。
  - `SH 120m` (`C8 Wait3R`)：`j=4373` 空单缓轨持仓 `75b` 于 `2026-10-27 16:00` 触发 `climax_ma3_tp` 离场 **`+8.39R`**（`Base 91b +8.25R`）；`V2` 在此窗 `0` 单。
- **Step 3A 1 对 1 同单配对（`All_10TF` · `Orbit_Hold` 全部 `0.00R` 差）**：
  - `V2 StepBE (3096t / +712.02R)`：`CX1 -116.24R (545t Climax, z=-1.99, Top5% 83.94%, ΔΔRS=-0.0183)`；`CX3 -96.94R`；`CX4 -109.50R`；`CX2 -138.79R`。
  - `V2 Wait3R (3007t / +802.44R)`：`CX1 -117.42R (597t, z=-1.85, Top5% 82.72%, ΔΔRS=-0.0216)`；`CX3 -96.82R`；`CX4 -117.02R`；`CX2 -146.08R`。
  - `C8 StepBE (6179t / +709.46R)`：`CX1 -115.04R (1835t = 29.7%, z=-1.74, Top5% 76.29%, ΔΔRS=+0.0094)`；`CX4 -60.06R`；`CX3 -97.35R`。
  - `C8 Wait3R (5291t / +778.96R)`：`CX1 -197.71R (1688t = 31.9%, z=-2.73, Top5% 75.29%, ΔΔRS=-0.0126)`；`CX4 -157.84R`；`CX3 -170.66R`；`CX2 -242.24R (z=-3.15)`。
- **Step 3B 流式 `K=1` & 解锁再入归因（`All_10TF`）**：
  - `V2 StepBE`：`CX1 +591.58R (-120.44R)`, `re 16t/-4.20R`；`ShK1` `Base +182.12R -> CX4 +182.64R`；`V2 Wait3R`：`CX1 +684.55R (-117.89R)`, `re 50t/-1.61R`，`CX3 -92.45R (re 47t/+3.23R)`；但 **`V2 Wait3R ShK1`** 因释槽由 `+185.37R -> +244.56R` (`CX3`, `DD 60.87->53.44R, Eq15 +36.44%`, `Focus ShK1 +204.49->+257.03R, DD 35.03R`)。
  - `C8 StepBE`：`CX1 +625.80R (-83.66R, re 750t/+57.37R, drop 101t/+28.54R)`；`CX4 +666.63R (-42.83R, DD 98.38->89.13R, Eq15 +59.56%, ShK1 +132.81R)`。
  - `C8 Wait3R`：`CX1 +647.67R (-131.29R, re 1238t/+106.36R [+0.0859R/t, WR 37.6%], drop 171t/+72.97R, ShK1 +146.67->+64.27R)`；`CX3 +686.45R (-92.51R, re 1122t/+118.55R, ShK1 +125.67R [DD 42.70R, Eq15 +23.43%])`。
- **分周期真因**：
  - `10m` 占全集亏损 65%~70%+（`V2 StepBE -78.11R`, `V2 Wait3R -88.24R`, `C8 Wait3R -84.88R/-96.30R`）；`60m` 次之（`-24.61R/-25.85R`）。
  - 局部正向区域：`C8 3m CX4_RatchetBar`（`StepBE +1.01R`, `Wait3R +2.33R`, `MaxDD 55.57->36.74R, Eq15 +12.01%->+18.68%`）、`V2 30m Wait3R`（`+9.01~+16.88R`）、`V2 120m Wait3R`（`+10.35~+13.79R`）、`C8 240m`（`+22.86~+25.30R Wait3R`）与 `1d`（`+5.70R`）。

## 5. 作废路线与下一步具体动作
- **已证伪/作废路线**：全局无条件将所有持仓期 `>3.2 ATR` 离轨单切换 `MA3` 100% 全平（`CX1..CX3`）；保留状态机与离场模块代码只作诊断对照，**严禁直接合入主干或 `live_monitor/`**。
- **下一步可行方向（等 ZPJ 确认方向后再动代码）**：
  1. 将 `R3` 触发收紧为 **入场早段暴冲（如 `k <= 6`，对应 `S-0744` 入场即暴冲离轨风险）**，不碰成熟突破加速单（或要求非 `M3_SILKY_TREND` 且 `ext10` 与入场初波同区）；
  2. 或改 `100%` `MA3` 全平为 **`CX4_RatchetBar` 分段棘轮/半仓止盈**（先验证是否在不伤 `10m/60m` 肥尾的前提下释放部分收益并保住 `C8 3m` `DD` 降幅）。
