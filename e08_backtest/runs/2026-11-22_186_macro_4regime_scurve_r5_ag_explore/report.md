# Run 186：四类宏观大环境背景 + 非高潮慢线载体 + 最新盲审修复探索（严格 `D-59` 零盈亏）

## 一、核心结论与 `P0` 校验（零前视 / 零镜像差）

- **严格边界**：接续 `Run 185` 第 1 步（纯局部救回）与 `ZPJ` 审图完 [`local_scurve_rescue_5_10_20_r4.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/local_scurve_rescue_5_10_20_r4.json)、[`smooth_scurve_steady_accel_ma1020_r3.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/smooth_scurve_steady_accel_ma1020_r3.json)、[`stunning_fms_turn_confirm_showcase_r1.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/stunning_fms_turn_confirm_showcase_r1.json) 后的反馈，正式叠加 **四类宏观大背景 + 非高潮慢线载体 `MA_s`** 并补全 `STR-V2-0012/S-0668`（`8d`），全程 `D-59` 零盈亏（`Val_Look_Count_Increment=0`, `MT4_Look_Count_Increment=0`, `signal_time >= 1735689600`, 全卡片 `R=None`）。
- **代码与耗时**：[`macro_4regime_scurve_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore/macro_4regime_scurve_lego.py)（`sha12=f017d27bea2f`）、[`run186_macro_4regime_scurve_r5_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore/run186_macro_4regime_scurve_r5_explore.py)（`sha12=9fa1ef1353c3`，耗时 `1411.05s`）。
- **四项核心机制**：`1)` 非高潮即时慢线载体 `MA_s`（`20` 护 `5/10`、`35` 护 `10/20`、`60` 护 `20/35`）：要求主档 `vs_j >= 0.022`（`5/10` 需 `0.042`，拦 `OILUSD 30m` `vs=-0.028` 与 `SHFE.sp 120m` `vs=0.012`）且起涨点不过热 `gms(t0) <= 0.85 ATR`（拦 `R183_16 INE.sc 15m` 高潮波 `1.13->2.75`）；`2)` 固定 `atr[j]` 归一四类宏观背景并集（紧盘整爆发 `sq<=0.88->1.75x` / 大河成弧 / `MA35/60` 三段分形 /Fresh 首浪强冲）；`3)` 修复三批盲审全部局部缺陷（未收圆S1下阶段2前段反弹、`R183_11 IM 15m` 过早触发自 `1761313500` 顺延至 `1761316200` 拐头确认、`MA5/10` 禁高速巡航与直棍）；`4)` `Regime_River_Arc ∪ Regime_Squeeze` 背书下对慢周期放行无量纲稳加速度，精确救回 `STR-V2-0012/S-0668`（`DCE.p 8d` `j=262`）。
- **`P0` 验证**：`30` 处因果右截断差异 **`0`**；`5` 条仿射镜像（去重 `B3=32, B4=15, B5=11` 及逐棒无去重 `B3=52, B4=19`）差异均为 **`0`**。

## 二、`P1` 样本与点名救回集（`11/11` 全中 · `S-0668` 归队）

- **基线保持**：`Gold6 @0` `B3/B4/B5 = 6/6/6`（`6/6`）；`All12 @0 B3 = 12/12`；`MA10/20` `14` 标杆 `±1 = 14/14`。
- **点名 `11` 救回集**：`M1` 达 **`11/11 (B3)`、`11/11 (B4)`**（正式救回 `STR-V2-0012/S-0668` `8d`）；对照 **`M3_StrictRiverOnly`** 仅命中 **`6/11 (B4)`**（`M3` 误杀 `STR-V2-0012/S-0663`、`STR-V2-0012/S-0668`、`STR-V2-0012/S-0633`、`STR-V2-0012/S-0587`、`STR-V2-0012/S-0607` 等盘整起涨与超跌首浪反转）。
- **`R183_11 (CFFEX.IM 15m)` 顺延**：过早棒 `1761313500` 在 `B3=False, B4=False` 被精准拦下，顺延至 `ZPJ` 批注确认棒 `1761316200` 以 `B4=True, B5=True` 通过。

| 样本全称 | 合约 / 周期 / 方向 | 三线 (`dj`) | 通路 | `O_eq / κ` | `vs / gms` | `B3/B4/B5` | 严河(`M3`) | 大背景标签 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `STR-V2-0012/S-0663` | `tianqin:KQ.i@DCE.p` `240m` `short` | `MA10/20/35` (`1`) | `HighSpeedCruise` | `1.869` / `0.466` | `0.1` / `-1.502->1.019` | `1`/`1`/`1` | `0` | `Regime_River_Arc,Regime_OversoldImpulse` |
| `STR-V2-0012/S-0668` | `tianqin:KQ.i@DCE.p` `8d` `long` | `MA10/20/35` (`0`) | `Macro8dDimless` | `2.865` / `0.518` | `0.0264` / `0.159->0.241` | `1`/`1`/`1` | `0` | `Regime_River_Arc` |
| `STR-V2-0012/S-0670` | `tianqin:KQ.i@INE.sc` `1d` `short` | `MA10/20/35` (`0`) | `HighSpeedCruise` | `1.9` / `0.592` | `0.0709` / `-0.101->0.681` | `1`/`1`/`1` | `1` | `Regime_Squeeze,Regime_River_Arc` |
| `STR-V2-0012/S-0671` | `tianqin:KQ.i@INE.sc` `30m` `short` | `MA10/20/35` (`0`) | `HighSpeedCruise` | `1.903` / `0.474` | `0.1128` / `-0.172->1.461` | `1`/`1`/`1` | `1` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3` |
| `STR-V2-0012/S-0584` | `tianqin:KQ.i@GFEX.lc` `s60m` `long` | `MA10/20/35` (`0`) | `R183_Clean` | `1.836` / `0.496` | `0.1088` / `-0.173->1.235` | `1`/`1`/`1` | `1` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3` |
| `STR-V2-0012/S-0005` | `tianqin:KQ.i@GFEX.lc` `240m` `long` | `MA5/10/20` (`0`) | `R183_Clean` | `1.764` / `0.323` | `0.1717` / `-0.223->1.28` | `1`/`1`/`1` | `1` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3,Regime_OversoldImpulse` |
| `STR-V2-0012/S-0585` | `tianqin:KQ.i@GFEX.lc` `s120m` `long` | `MA5/10/20` (`0`) | `R183_Clean` | `1.774` / `0.343` | `0.1635` / `-0.231->1.259` | `1`/`1`/`1` | `1` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3` |
| `STR-V2-0012/S-0638` | `tianqin:KQ.i@GFEX.lc` `15m` `long` | `MA10/20/35` (`0`) | `StrongImpulseShallowDip` | `1.991` / `0.31` | `0.1293` / `0.216->0.756` | `1`/`1`/`0` | `1` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3,Regime_OversoldImpulse` |
| `STR-V2-0012/S-0633` | `tianqin:KQ.i@GFEX.lc` `60m` `long` | `MA10/20/35` (`1`) | `StrongImpulseShallowDip` | `1.728` / `0.516` | `0.1126` / `-0.827->0.935` | `1`/`1`/`1` | `0` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
| `STR-V2-0012/S-0587` | `tianqin:KQ.i@GFEX.lc` `2d` `long` | `MA5/10/20` (`1`) | `StrongImpulseShallowDip` | `1.698` / `0.542` | `0.1835` / `-0.795->1.182` | `1`/`1`/`1` | `0` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
| `STR-V2-0012/S-0607` | `tianqin:KQ.i@DCE.jm` `15m` `long` | `MA5/10/20` (`1`) | `StrongImpulseShallowDip` | `1.638` / `0.235` | `0.1866` / `-0.08->1.252` | `1`/`1`/`1` | `0` | `Regime_OversoldImpulse` |

## 三、`P2` 综合回归 `13` 套历史盲审队列（`0/41` 坏卡零漏放）

- **全量 `not_good` 审计（含 `Run 183` 新增 `3` 坏、`Run 185` 局部队列 `4` 坏、`Run 185` 精选 `2` 坏 + 前 `10` 队列 `32` 坏，合计 `41` 张）**：`M1` 在 `(10,20) ∪ (5,10)` 上实现 **`B3=0/41`、`B4=0/41` 绝对零漏放**（在 `(20,35)` 上对 `3` 张 `20/35/60` 坏卡亦 `B4=0/3`）；对照不设宏观/载体的 **`M2_LocalRefinedNoMacro` 仍漏放 `B3=1/41, B4=1/41`**（漏放 `R183_STDACC1020_16 INE.sc 15m` 高潮波，证明非高潮慢线载体门控不可或缺）。
- **已标 `good` 卡与 `Run 183` 保留率**：全部 `58` 张历次 `good` 卡中，`M1` 保留 **`29/58`**（含 `R183 3/3 good`、`R185_LCRES #11 good`，另保留 `R183` 未标 `ok` `11/14` 与 `R185_LCRES` 未标 `ok` `10/15`），对照 **`M3_StrictRiverOnly`** 仅保住 `15/58`（验证刚性严河漏杀过大）。

## 四、`P3` 三刻画 `40` 序列消融与全市场 `18×8` `Design_2025_2026` 新队列

- **`40` 序列三刻画横评（`92713` K）**：
  - **`M1_4RegimeMacroCarrier`（入选）**：`B3=573, B4=257, B5=219`；相比不加宏观/载体的 `M2` 净砍除 **`17.89%`** 无载体/无大背景或过热高潮触发；
  - **`M2_LocalRefinedNoMacro`（未入选对比）**：`B3=718, B4=313, B5=269`（仍含无宏观背景与负载体噪声如 `OILUSD 30m` 型触发）；
  - **`M3_StrictRiverOnly`（未入选对比）**：`B3=284, B4=127, B5=107`（较 `M1` 锐减 **`50.58%`** 信号，误杀全部盘整爆发与超跌首浪反转）。
- **全库 `144` 序列（`1418416` K）**：同波因果去重漏斗 `B3=8166 -> B4=3473 -> B5=2875`；三线尺度分布 `{'10/20/35': 1734, '5/10/20': 1739}`；四类大背景占位 `{'Regime_River_Arc': 3149, 'Regime_Squeeze': 2436, 'Regime_Fractal_S3': 1001, 'Regime_OversoldImpulse': 1662}`。
- **导出队列**：[`macro_4regime_scurve_5_10_20_r5.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/macro_4regime_scurve_5_10_20_r5.json) 共 `20/20` 张通过 `ModelReview` 校验（每卡按触发尺度高亮 `[f, m, s]` 三均线 `[t0, j]`、标注所属大背景类别，全卡片 `R=None`）。

| 序号 | 信号 ID | 合约 / 周期 / 方向 | 触发 (UTC) | 三线 / 通路 | `O_eq / κ / vs` | 四类大背景标签 |
| :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| `1` | `R186_MAC4R_10_20_01_DCE_jm_5m_1790688900_short` | `tianqin:KQ.i@DCE.jm` `5m` `short` | `2026-09-29 13:35` | `MA10/20/35` / `StrongImpulseShallowDip` | `2.193` / `0.379` / `0.092` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3,Regime_OversoldImpulse` |
| `2` | `R186_MAC4R_10_20_02_USDCNH_5m_1752462000_short` | `mt4:USDCNH` `5m` `short` | `2025-07-14 03:00` | `MA10/20/35` / `StrongImpulseShallowDip` | `1.772` / `0.624` / `0.0484` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
| `3` | `R186_MAC4R_10_20_03_OILUSD_10m_1762354800_short` | `mt4:OILUSD` `10m` `short` | `2025-11-05 15:00` | `MA10/20/35` / `StrongImpulseShallowDip` | `1.805` / `0.571` / `0.0617` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
| `4` | `R186_MAC4R_10_20_04_XAUUSD_10m_1789413600_long` | `mt4:XAUUSD` `10m` `long` | `2026-09-14 19:20` | `MA10/20/35` / `StrongImpulseShallowDip` | `2.041` / `0.411` / `0.0669` | `Regime_Squeeze` |
| `5` | `R186_MAC4R_10_20_05_USDCNH_10m_1760700600_long` | `mt4:USDCNH` `10m` `long` | `2025-10-17 11:30` | `MA10/20/35` / `R183_Clean` | `2.316` / `0.24` / `0.091` | `Regime_Squeeze,Regime_River_Arc` |
| `6` | `R186_MAC4R_10_20_06_DCE_jm_30m_1793197800_long` | `tianqin:KQ.i@DCE.jm` `30m` `long` | `2026-10-28 14:30` | `MA10/20/35` / `R183_Clean` | `2.586` / `0.478` / `0.048` | `Regime_Squeeze,Regime_River_Arc` |
| `7` | `R186_MAC4R_10_20_07_XAUUSD_5m_1738062300_long` | `mt4:XAUUSD` `5m` `long` | `2025-01-28 11:05` | `MA10/20/35` / `CrispPostTroughClimb` | `2.216` / `0.238` / `0.0702` | `Regime_Squeeze,Regime_River_Arc` |
| `8` | `R186_MAC4R_10_20_08_INE_sc_120m_1779141600_long` | `tianqin:KQ.i@INE.sc` `120m` `long` | `2026-05-18 22:00` | `MA10/20/35` / `StrongImpulseShallowDip` | `2.216` / `0.513` / `0.1022` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3` |
| `9` | `R186_MAC4R_10_20_09_OILUSD_5m_1778819100_long` | `mt4:OILUSD` `5m` `long` | `2026-05-15 04:25` | `MA10/20/35` / `HighSpeedCruise` | `1.794` / `0.424` / `0.0883` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3` |
| `10` | `R186_MAC4R_10_20_10_CZCE_OI_240m_1741953600_long` | `tianqin:KQ.i@CZCE.OI` `240m` `long` | `2025-03-14 12:00` | `MA10/20/35` / `CrispPostTroughClimb` | `2.324` / `0.394` / `0.0978` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3` |
| `11` | `R186_MAC4R_10_20_11_CFFEX_IM_5m_1770202200_short` | `tianqin:KQ.i@CFFEX.IM` `5m` `short` | `2026-02-04 10:50` | `MA10/20/35` / `R183_Clean` | `2.116` / `0.459` / `0.0391` | `Regime_River_Arc` |
| `12` | `R186_MAC4R_10_20_12_SHFE_ni_15m_1779926400_short` | `tianqin:KQ.i@SHFE.ni` `15m` `short` | `2026-05-28 00:00` | `MA10/20/35` / `R183_Clean` | `2.888` / `0.458` / `0.0494` | `Regime_River_Arc` |
| `13` | `R186_MAC4R_10_20_13_SHFE_ni_10m_1781600400_short` | `tianqin:KQ.i@SHFE.ni` `10m` `short` | `2026-06-16 09:00` | `MA10/20/35` / `R183_Clean` | `1.914` / `0.548` / `0.1782` | `Regime_River_Arc` |
| `14` | `R186_MAC4R_5_10_14_GFEX_lc_5m_1769594700_short` | `tianqin:KQ.i@GFEX.lc` `5m` `short` | `2026-01-28 10:05` | `MA5/10/20` / `StrongImpulseShallowDip` | `2.259` / `0.279` / `0.1342` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
| `15` | `R186_MAC4R_5_10_15_CZCE_SH_30m_1736947800_long` | `tianqin:KQ.i@CZCE.SH` `30m` `long` | `2025-01-15 13:30` | `MA5/10/20` / `R183_Clean` | `1.955` / `0.345` / `0.1029` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
| `16` | `R186_MAC4R_5_10_16_SHFE_ru_120m_1750276800_long` | `tianqin:KQ.i@SHFE.ru` `120m` `long` | `2025-06-18 20:00` | `MA5/10/20` / `R183_Clean` | `2.137` / `0.297` / `0.1295` | `Regime_Squeeze,Regime_River_Arc` |
| `17` | `R186_MAC4R_5_10_17_SHFE_br_15m_1775080800_short` | `tianqin:KQ.i@SHFE.br` `15m` `short` | `2026-04-01 22:00` | `MA5/10/20` / `R183_Clean` | `1.671` / `0.418` / `0.3041` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
| `18` | `R186_MAC4R_5_10_18_INE_sc_15m_1789382700_long` | `tianqin:KQ.i@INE.sc` `15m` `long` | `2026-09-14 10:45` | `MA5/10/20` / `R183_Clean` | `2.061` / `0.184` / `0.2489` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
| `19` | `R186_MAC4R_5_10_19_CFFEX_IM_10m_1765806600_short` | `tianqin:KQ.i@CFFEX.IM` `10m` `short` | `2025-12-15 13:50` | `MA5/10/20` / `R183_Clean` | `2.3` / `0.59` / `0.1528` | `Regime_Squeeze` |
| `20` | `R186_MAC4R_5_10_20_SHFE_ao_5m_1781084700_long` | `tianqin:KQ.i@SHFE.ao` `5m` `long` | `2026-06-10 09:45` | `MA5/10/20` / `R183_Clean` | `1.877` / `0.314` / `0.2287` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
