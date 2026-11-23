# Run 185：纯局部 `MA5/10 ∪ MA10/20` 形态救回探索（严格 `D-59` 零盈亏）

## 一、核心结论与 `P0` 校验（零魔数 / 零前视 / 零镜像差）

- **严格边界**：按 `ZPJ` 要求先不引入宏观大环境硬门控，纯粹在局部双线形态层（`MA5/10` 与 `MA10/20` 同波去重并集）救回目标样本；宏观 `4` 类背景仅作只读诊断打标，完全 `D-59` 零盈亏（`Val_Look_Count_Increment=0`, `MT4_Look_Count_Increment=0`, `signal_time >= 1735689600`, 全卡片 `R=None`）。
- **代码与耗时**：[`local_scurve_rescue_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_185_local_scurve_rescue_r4_ag_explore/local_scurve_rescue_lego.py)（`sha12=9c68df68f2de`）、[`run185_local_scurve_rescue_r4_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_185_local_scurve_rescue_r4_ag_explore/run185_local_scurve_rescue_r4_explore.py)（`sha12=c9ee240f54c4`，耗时 `1584.19s`）。
- **四项纯局部改进机制**：`1)` 修复动态 `ATR[x]` 拉伸导致的 `keep_ratio` 失真，建立 `HighSpeedCruiseMidline`（固定 `atr[j]` 尺度、`raw_keep >= 0.42/0.43`、`vt0 <= 0.060` 起点新鲜防高潮、`vm_end` 再加速）；`2)` 建立 `BreakoutSurgeMidline` 与 `ShallowHoldPlateauTurn` / `MildS1Dent` 放行浅底蓄势横停后二步拉起（禁 `XAU_60m` 坍塌）；`3)` 建立 `StrongImpulseShallowDip`（“力度足、回调浅”：`ret >= 0.045`、`pk_g_atr >= 1.04`、`0 <= vr <= 0.34`、`MA_m` 强加速且 `MA_f` 清除前高微弹再爆）与 `(5/10)` `max_st=13` 对齐；`4)` 对 `Run 183` 基础通路补充 `s2_over_s1_raw >= 0.90/0.96` 拦截 `MA20` 二阶段真减速（如 `R182_07`）。
- **`P0` 验证**：`30` 处随机截断差异 **`0`**；`5` 条仿射镜像（`B3=1069`, `B4=353` 信号）差异 **`0`**。

## 二、`P1` 全样本与点名救回集（`10/10` 全部救回 `B3 & B4`）

- **基线保持**：`Gold6 @0` `B3/B4/B5 = 6/6/6`（`6/6`）；`All12 @0 B3 = 12/12`；`MA10/20` `14` 标杆 `±1 = 14/14`。
- **点名救回集**：`10/10` 过 `B3`、**`10/10` 过 `B4`**（对照 `L3` 仅用 `MA10/20` 为 `6/10`）；只读大背景命中率 **`10/10`**。

| 样本全称 | 合约 / 周期 / 方向 | 命中尺度 (`dj`) | 局部救回通路 | `O_eq / κ` | `B3/B4/B5` | 只读大背景诊断 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `STR-V2-0012/S-0663` | `tianqin:KQ.i@DCE.p` `240m` `short` | `MA10/20` (`1`) | `HighSpeedCruise` | `1.869` / `0.466` | `1`/`1`/`1` | `Regime_River_Arc,Regime_StrongImpulse` |
| `STR-V2-0012/S-0670` | `tianqin:KQ.i@INE.sc` `1d` `short` | `MA10/20` (`0`) | `HighSpeedCruise` | `1.9` / `0.592` | `1`/`1`/`1` | `Regime_Squeeze,Regime_River_Arc,Regime_StrongImpulse` |
| `STR-V2-0012/S-0671` | `tianqin:KQ.i@INE.sc` `30m` `short` | `MA10/20` (`0`) | `HighSpeedCruise` | `1.903` / `0.474` | `1`/`1`/`1` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3` |
| `STR-V2-0012/S-0584` | `tianqin:KQ.i@GFEX.lc` `s60m` `long` | `MA10/20` (`0`) | `R183_Clean` | `1.836` / `0.496` | `1`/`1`/`1` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3,Regime_StrongImpulse` |
| `STR-V2-0012/S-0005` | `tianqin:KQ.i@GFEX.lc` `240m` `long` | `MA5/10` (`0`) | `R183_Clean` | `1.764` / `0.323` | `1`/`1`/`1` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3,Regime_StrongImpulse` |
| `STR-V2-0012/S-0585` | `tianqin:KQ.i@GFEX.lc` `s120m` `long` | `MA5/10` (`0`) | `R183_Clean` | `1.774` / `0.343` | `1`/`1`/`1` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3,Regime_StrongImpulse` |
| `STR-V2-0012/S-0638` | `tianqin:KQ.i@GFEX.lc` `15m` `long` | `MA10/20` (`0`) | `StrongImpulseShallowDip` | `1.991` / `0.31` | `1`/`1`/`0` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3,Regime_StrongImpulse` |
| `STR-V2-0012/S-0633` | `tianqin:KQ.i@GFEX.lc` `60m` `long` | `MA10/20` (`1`) | `StrongImpulseShallowDip` | `1.728` / `0.516` | `1`/`1`/`1` | `Regime_Squeeze,Regime_River_Arc,Regime_StrongImpulse` |
| `STR-V2-0012/S-0587` | `tianqin:KQ.i@GFEX.lc` `2d` `long` | `MA5/10` (`1`) | `StrongImpulseShallowDip` | `1.698` / `0.542` | `1`/`1`/`1` | `Regime_Squeeze,Regime_River_Arc,Regime_StrongImpulse` |
| `STR-V2-0012/S-0607` | `tianqin:KQ.i@DCE.jm` `15m` `long` | `MA5/10` (`1`) | `StrongImpulseShallowDip` | `1.638` / `0.235` | `1`/`1`/`1` | `Regime_StrongImpulse` |

## 三、`P2` 历史全队列回归（`0/31` 坏卡漏放 & `Run 183` `20/20` 保住）

- **前 `9` 队列全部 `not_good`（`31` 张）**：`L1` 正式方案 `B3=0/31`、`B4=0/31`（零漏放）；对照 **`L2` 朴素全局放宽** 在同批坏卡中漏放 **`B3=20/31`、`B4=19/31`**。
- **`Run 184` 新增 `not_good`（`SHFE.ru 120m`）**：在 `MA5/10 ∪ MA10/20` 上 `B3=0`；在 `MA20/35` `B4` 上 `B4=0`。
- **`Run 183` 刚审完的 `20` 张 `ok` 卡**：`B3=20/20`、`B4=20/20`、`B5=20/20` 全部保留；只读大背景分布 `{'any_macro': 19, 'Regime_Squeeze': 11, 'Regime_River_Arc': 18, 'Regime_Fractal_S3': 4, 'Regime_StrongImpulse': 10}`。

## 四、`P3` 全市场 `18×8` `Design_2025_2026` 扫描与新队列导出

- **`40` 序列消融对照（`92710` K）**：`L1 (5/10 ∪ 10/20)` 得 `B3=968, B4=446, B5=369`；`L3 (仅 10/20)` 得 `B3=413, B4=171`；`L1 B4` 只读大背景占位统计 `{'any_macro': 399, 'Regime_Squeeze': 254, 'Regime_River_Arc': 347, 'Regime_Fractal_S3': 94, 'Regime_StrongImpulse': 192}`。
- **全库 `144` 序列（`1417715` K）**：`B3=14517 -> B4=6271 -> B5=5088`；`B4` 通路分布 `{'R183_Clean': 3857, 'StrongImpulseShallowDip': 1416, 'HighSpeedCruise': 869, 'ShallowHoldOrDent': 129}`；`B4` 只读四类大背景占比 `{'any_macro': 5550, 'Regime_River_Arc': 4776, 'Regime_Squeeze': 3430, 'Regime_StrongImpulse': 2757, 'Regime_Fractal_S3': 1501}`。
- **导出队列**：[`local_scurve_rescue_5_10_20_r4.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/local_scurve_rescue_5_10_20_r4.json) 共 `20/20` 张通过 `ModelReview` 校验（每卡仅亮起触发的两根均线，全卡片 `R=None`，供检验纯局部救回后的图面质量与后续大环境对照）。

| 序号 | 信号 ID | 合约 / 周期 / 方向 | 触发 (UTC) | 尺度 / 通路 | `O_eq / κ` | 只读大背景标签 |
| :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| `1` | `R185_LCRES_5_10_01_OILUSD_30m_1749168000_short` | `mt4:OILUSD` `30m` `short` | `2025-06-06 00:00` | `MA5/10` / `HighSpeedCruise` | `2.006` / `0.663` | `None` |
| `2` | `R185_LCRES_5_10_02_CZCE_SH_15m_1777366800_short` | `tianqin:KQ.i@CZCE.SH` `15m` `short` | `2026-04-28 09:00` | `MA5/10` / `HighSpeedCruise` | `1.664` / `0.61` | `Regime_River_Arc` |
| `3` | `R185_LCRES_5_10_03_OILUSD_5m_1749729600_short` | `mt4:OILUSD` `5m` `short` | `2025-06-12 12:00` | `MA5/10` / `HighSpeedCruise` | `1.668` / `0.531` | `Regime_Squeeze,Regime_River_Arc,Regime_StrongImpulse` |
| `4` | `R185_LCRES_5_10_04_USDCNH_15m_1771836300_short` | `mt4:USDCNH` `15m` `short` | `2026-02-23 08:45` | `MA5/10` / `HighSpeedCruise` | `1.865` / `0.556` | `Regime_River_Arc,Regime_Fractal_S3` |
| `5` | `R185_LCRES_5_10_05_XAUUSD_5m_1763402400_long` | `mt4:XAUUSD` `5m` `long` | `2025-11-17 18:00` | `MA5/10` / `HighSpeedCruise` | `2.603` / `0.356` | `None` |
| `6` | `R185_LCRES_5_10_06_XAUUSD_10m_1740462000_short` | `mt4:XAUUSD` `10m` `short` | `2025-02-25 05:40` | `MA5/10` / `StrongImpulseShallowDip` | `1.742` / `0.553` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3,Regime_StrongImpulse` |
| `7` | `R185_LCRES_5_10_07_GFEX_lc_60m_1753452000_long` | `tianqin:KQ.i@GFEX.lc` `60m` `long` | `2025-07-25 14:00` | `MA5/10` / `StrongImpulseShallowDip` | `1.826` / `0.548` | `Regime_River_Arc,Regime_Fractal_S3,Regime_StrongImpulse` |
| `8` | `R185_LCRES_10_20_08_INE_sc_60m_1753822800_long` | `tianqin:KQ.i@INE.sc` `60m` `long` | `2025-07-29 21:00` | `MA10/20` / `StrongImpulseShallowDip` | `3.502` / `0.368` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3,Regime_StrongImpulse` |
| `9` | `R185_LCRES_5_10_09_INE_sc_15m_1766755800_short` | `tianqin:KQ.i@INE.sc` `15m` `short` | `2025-12-26 13:30` | `MA5/10` / `StrongImpulseShallowDip` | `1.719` / `0.316` | `Regime_Squeeze,Regime_River_Arc` |
| `10` | `R185_LCRES_5_10_10_CFFEX_IM_1d_1786924800_long` | `tianqin:KQ.i@CFFEX.IM` `1d` `long` | `2026-08-17 00:00` | `MA5/10` / `StrongImpulseShallowDip` | `1.684` / `0.703` | `Regime_Squeeze,Regime_StrongImpulse` |
| `11` | `R185_LCRES_5_10_11_CZCE_OI_120m_1746698400_long` | `tianqin:KQ.i@CZCE.OI` `120m` `long` | `2025-05-08 10:00` | `MA5/10` / `R183_Clean` | `2.275` / `0.381` | `None` |
| `12` | `R185_LCRES_5_10_12_DCE_p_10m_1781001600_short` | `tianqin:KQ.i@DCE.p` `10m` `short` | `2026-06-09 10:40` | `MA5/10` / `R183_Clean` | `1.964` / `0.321` | `Regime_Squeeze,Regime_River_Arc` |
| `13` | `R185_LCRES_5_10_13_USDCNH_30m_1793007000_short` | `mt4:USDCNH` `30m` `short` | `2026-10-26 09:30` | `MA5/10` / `R183_Clean` | `2.117` / `0.415` | `Regime_Squeeze,Regime_River_Arc` |
| `14` | `R185_LCRES_5_10_14_SHFE_ao_240m_1764662400_short` | `tianqin:KQ.i@SHFE.ao` `240m` `short` | `2025-12-02 08:00` | `MA5/10` / `R183_Clean` | `2.496` / `0.641` | `Regime_River_Arc,Regime_StrongImpulse` |
| `15` | `R185_LCRES_5_10_15_DCE_p_5m_1793887800_short` | `tianqin:KQ.i@DCE.p` `5m` `short` | `2026-11-05 14:10` | `MA5/10` / `R183_Clean` | `2.706` / `0.462` | `None` |
| `16` | `R185_LCRES_10_20_16_CFFEX_IM_15m_1758287700_short` | `tianqin:KQ.i@CFFEX.IM` `15m` `short` | `2025-09-19 13:15` | `MA10/20` / `R183_Clean` | `2.364` / `0.281` | `Regime_River_Arc,Regime_StrongImpulse` |
| `17` | `R185_LCRES_10_20_17_SHFE_sn_15m_1768383000_long` | `tianqin:KQ.i@SHFE.sn` `15m` `long` | `2026-01-14 09:30` | `MA10/20` / `ShallowHoldOrDent` | `1.642` / `0.421` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3,Regime_StrongImpulse` |
| `18` | `R185_LCRES_10_20_18_DCE_jm_5m_1792061100_long` | `tianqin:KQ.i@DCE.jm` `5m` `long` | `2026-10-15 10:45` | `MA10/20` / `ShallowHoldOrDent` | `1.952` / `0.351` | `Regime_River_Arc,Regime_StrongImpulse` |
| `19` | `R185_LCRES_10_20_19_SHFE_br_5m_1776954000_long` | `tianqin:KQ.i@SHFE.br` `5m` `long` | `2026-04-23 14:20` | `MA10/20` / `R183_Clean` | `2.468` / `0.418` | `Regime_Squeeze,Regime_River_Arc` |
| `20` | `R185_LCRES_10_20_20_DCE_jm_10m_1778683800_long` | `tianqin:KQ.i@DCE.jm` `10m` `long` | `2026-05-13 14:50` | `MA10/20` / `R183_Clean` | `2.042` / `0.513` | `Regime_River_Arc` |
