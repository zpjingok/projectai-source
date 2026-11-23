# Run 187：`S1 / S2` 反平行运动学过滤（`AP1`）+ 第五轮 `12` 已标盲审精修（严格 `D-59` 零盈亏）

## 一、核心结论与 `P0` 校验（零前视 / 零镜像差）

- **严格边界与评审口径**：针对 ZPJ 对 `Run 186` 第 5 轮队列 [`macro_4regime_scurve_5_10_20_r5.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/macro_4regime_scurve_5_10_20_r5.json) 的盲审结果（严格按 ZPJ 指示仅评测已标注的 `12` 张卡：`6` `good` / `6` `not_good`，完全忽略未标注的 `8` 张卡），提出五条固定 `atr[j]`、仿射镜像精确的 `S1 / S2` 反平行运动学规律（`AP1_KinematicAntiParallel`）。全程严格 `D-59` 零盈亏（`Val_Look_Count_Increment=0`, `MT4_Look_Count_Increment=0`, `signal_time >= 1735689600`, 全卡片 `R=None`）。
- **代码与耗时**：[`anti_parallel_scurve_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore/anti_parallel_scurve_lego.py)（`sha12=823f4381bcbd`）、[`run187_anti_parallel_s1_s2_r6_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore/run187_anti_parallel_s1_s2_r6_explore.py)（`sha12=55bc3823c02d`，耗时 `1203.63s`）。
- **`AP1` 五条反平行定律（全部只用 `_exact_ma_diff` 与固定 `atr[j]`）**：
  1. **`S1` 尾峰值延迟爬坡禁令**（拦 `r5` 第 `4` 卡）：`s1_len >= 8` 且 `s1_pk_pos >= 0.78` 在 `B3/B4` 双拦；
  2. **`S1` 低扩张速率平行禁令**（拦 `r5` 第 `9` 卡，保留 `STR-V2-0012/S-0659` 于 `B3` 与 `8d` `STR-V2-0012/S-0668`）：非 `macro_dimensionless_steady_accel` 且 `s1_len >= 8` 时，`B3` 要求 `mean_dg_s1 >= 0.12`，`B4` 再要求 `max_dg_s1 >= 0.20`；
  3. **正槽底尾速保底律**（拦 `r5` 第 `3` 卡，保留 `STR-V2-0012/S-0638`、`STR-V2-0012/S-0633`、`STR-V2-0012/S-0587`、`STR-V2-0012/S-0607` 及 `B3` 正例 `STR-V2-0012/S-0628`、`STR-V2-0012/S-0475`、`STR-V2-0012/S-0479`）：`vr > 0.10` 且 `vfn < 0.55` 在 `B3/B4` 双拦；`0.0 < vr <= 0.10` 且 `vfn < 0.55` 仅在 `B4` 拦；
  4. **`S2` 谷前平行高位滑行禁令**（拦 `r5` 第 `13` 卡）：`sum(vf_pre_s2 > 0.22 * vf_pk) >= 4` 在 `B3/B4` 双拦；
  5. **`MA(5, 10)` 超短 `S2`（`<= 2`）拐头加速度律**（拦 `r5` 第 `16` 与 `18` 卡，保第 `20` 卡）：`f == 5` 且 `s2_len <= 2` 时，要求 `vfn >= 0.20` 且 `vm_s2[-1] > vm_s2[0]`。
- **`P0` 验证**：`30` 处因果右截断差异 **`0`**；`5` 条仿射镜像（去重 `B3=29, B4=13, B5=11` 及逐棒无去重 `B3=45, B4=16`）差异 **`0`**；单/多模式扫描一致性差异 **`0`**。

## 二、`P1` 核心样本与点名救回集（`AP1` 对比 `AP2 / AP3`）

- **基线保持**：`Gold6 @0` `B3/B4/B5 = 6/6/6`（`6/6`）；`All12 @0 B3 = 12/12`；`MA10/20` `14` 标杆 `±1 = 14/14`；`R183` 第 `11` 卡 `1761313500` 保持拦截（`B3=False`）并顺延至 `1761316200`（`B5=True`）。
- **点名 `11` 救回集**：`AP1` 达 **`11/11 (B3)`、`11/11 (B4)`**；对照失败方案 **`AP2_GlobalGapVelocityRatio`** 仅 `1/11`（因 `widen_sum_ratio >= 0.56` 一刀切误杀 `STR-V2-0012/S-0584` `0.444`、`STR-V2-0012/S-0393` `0.434` 及多数救回样本），**`AP3_BanPositiveVrAndS2Eq2`** 仅 `7/11`（误杀全部 `4` 笔正槽强首浪样本）。

| 样本全称 | 合约 / 周期 | 三线 (`dj`) | `s1_pkp` | `mdg / xdg` | `widen` | `vr / vfn / nh` | `AP1` `B4/B5` | `AP2` / `AP3` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `STR-V2-0012/S-0663` | `tianqin:KQ.i@DCE.p` `240m` | `MA10/20/35` (`1`) | `0.600` | `0.123` / `0.204` | `0.444` | `-0.069` / `0.426` / `0` | `1` / `1` | `0` / `1` |
| `STR-V2-0012/S-0668` | `tianqin:KQ.i@DCE.p` `8d` | `MA10/20/35` (`0`) | `0.800` | `0.071` / `0.124` | `0.874` | `-0.491` / `0.927` / `2` | `1` / `1` | `1` / `1` |
| `STR-V2-0012/S-0670` | `tianqin:KQ.i@INE.sc` `1d` | `MA10/20/35` (`0`) | `0.625` | `0.126` / `0.207` | `0.506` | `-0.080` / `0.285` / `2` | `1` / `1` | `0` / `1` |
| `STR-V2-0012/S-0671` | `tianqin:KQ.i@INE.sc` `30m` | `MA10/20/35` (`0`) | `0.444` | `0.173` / `0.355` | `0.484` | `-0.286` / `0.395` / `1` | `1` / `1` | `0` / `1` |
| `STR-V2-0012/S-0584` | `tianqin:KQ.i@GFEX.lc` `s60m` | `MA10/20/35` (`0`) | `0.300` | `0.143` / `0.236` | `0.444` | `-0.061` / `0.035` / `1` | `1` / `1` | `0` / `1` |
| `STR-V2-0012/S-0005` | `tianqin:KQ.i@GFEX.lc` `240m` | `MA5/10/20` (`0`) | `0.250` | `0.250` / `0.371` | `0.459` | `-0.043` / `0.196` / `1` | `1` / `1` | `0` / `1` |
| `STR-V2-0012/S-0585` | `tianqin:KQ.i@GFEX.lc` `s120m` | `MA5/10/20` (`0`) | `0.250` | `0.248` / `0.368` | `0.457` | `-0.061` / `0.188` / `1` | `1` / `1` | `0` / `1` |
| `STR-V2-0012/S-0638` | `tianqin:KQ.i@GFEX.lc` `15m` | `MA10/20/35` (`0`) | `0.375` | `0.152` / `0.261` | `0.556` | `+0.313` / `0.638` / `1` | `1` / `0` | `0` / `0` |
| `STR-V2-0012/S-0633` | `tianqin:KQ.i@GFEX.lc` `60m` | `MA10/20/35` (`1`) | `0.556` | `0.128` / `0.239` | `0.493` | `+0.202` / `0.674` / `1` | `1` / `1` | `0` / `0` |
| `STR-V2-0012/S-0587` | `tianqin:KQ.i@GFEX.lc` `2d` | `MA5/10/20` (`1`) | `0.600` | `0.163` / `0.291` | `0.427` | `+0.247` / `0.594` / `2` | `1` / `1` | `0` / `0` |
| `STR-V2-0012/S-0607` | `tianqin:KQ.i@DCE.jm` `15m` | `MA5/10/20` (`1`) | `0.000` | `0.226` / `0.465` | `0.506` | `+0.077` / `0.624` / `1` | `1` / `1` | `0` / `0` |

## 三、`P2` 综合回归 `14` 套历史队列与 `r5` 已标 `12` 卡对照

- **第五轮 `12` 张已标卡（忽略 `8` 张未标卡）**：`AP1` 实现 **`good` 保留 `6/6`、`not_good` 漏放 `B3=0/6, B4=0/6`**；对照 `AP2`（`good=5/6, bad=1/6`，仍漏第 `13` 卡且误杀第 `20` 卡）与 `AP3`（`good=5/6, bad=2/6`）。
- **全部 `14` 套历史队列累计**：全部 `47` 张 `not_good`（含前 `13` 套 `41` 张 + 本轮 `6` 张）在 `AP1` 下达 **`B3=0/47`、`B4=0/47` 绝对零漏放**（`(20,35)` 上亦 `B4=0/3`）；全部 `65` 张历次 `good` 卡中，`AP1` 保留 **`35/65`**（较 `M1` 的 `36/65` 仅在早年 `Run 181` 队列损失 `1` 张 `s1_cnt=12, s1_pk_pos=0.818`；`Run 183 3/3`、`Run 185 #11 1/1`、`Run 186 6/6` 全保留）。

| `r5` 序号 | 信号 ID | 评级 | `s1 / s2` | `pkp` | `mdg / xdg` | `vr / vfn / nh` | `M1` | `AP1` `B3/B4` | 拦截 / 放行原因 |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `3` | `R186_MAC4R_10_20_03_OILUSD_10m_1762354800_short` | `not_good` | `8` / `4` | `0.000` | `0.180` / `0.341` | `+0.169` / `0.380` / `2` | `1` | `0` / `0` | `AP1:pos_vr_faded_tail(vr=+0.169,vfn=0.380)` |
| `4` | `R186_MAC4R_10_20_04_XAUUSD_10m_1789413600_long` | `not_good` | `11` / `2` | `0.900` | `0.159` / `0.271` | `+0.319` / `0.588` / `1` | `1` | `0` / `0` | `AP1:s1_late_crown(s1=11,pkp=0.900)` |
| `5` | `R186_MAC4R_10_20_05_USDCNH_10m_1760700600_long` | `good` | `8` / `7` | `0.143` | `0.271` / `0.365` | `-0.281` / `0.062` / `0` | `1` | `1` / `1` | `PASS` |
| `6` | `R186_MAC4R_10_20_06_DCE_jm_30m_1793197800_long` | `good` | `6` / `5` | `0.800` | `0.337` / `0.427` | `-0.051` / `0.067` / `0` | `1` | `1` / `1` | `PASS` |
| `9` | `R186_MAC4R_10_20_09_OILUSD_5m_1778819100_long` | `not_good` | `10` / `5` | `0.333` | `0.111` / `0.197` | `-0.176` / `0.330` / `1` | `1` | `0` / `0` | `AP1:s1_weak_mean_dg(mdg=0.111)` |
| `11` | `R186_MAC4R_10_20_11_CFFEX_IM_5m_1770202200_short` | `good` | `7` / `7` | `0.333` | `0.212` / `0.283` | `-0.235` / `0.231` / `1` | `1` | `1` / `1` | `PASS` |
| `12` | `R186_MAC4R_10_20_12_SHFE_ni_15m_1779926400_short` | `good` | `6` / `8` | `0.200` | `0.304` / `0.465` | `-0.385` / `0.112` / `0` | `1` | `1` / `1` | `PASS` |
| `13` | `R186_MAC4R_10_20_13_SHFE_ni_10m_1781600400_short` | `not_good` | `6` / `9` | `0.200` | `0.305` / `0.471` | `-0.059` / `0.326` / `5` | `1` | `0` / `0` | `AP1:s2_parallel_glide(nh=5)` |
| `15` | `R186_MAC4R_5_10_15_CZCE_SH_30m_1736947800_long` | `good` | `4` / `4` | `0.333` | `0.305` / `0.453` | `-0.238` / `0.107` / `0` | `1` | `1` / `1` | `PASS` |
| `16` | `R186_MAC4R_5_10_16_SHFE_ru_120m_1750276800_long` | `not_good` | `4` / `2` | `0.333` | `0.230` / `0.313` | `-0.190` / `0.078` / `0` | `1` | `0` / `0` | `AP1:f5_s2le2_weak(vfn=0.078,vm_up=True)` |
| `18` | `R186_MAC4R_5_10_18_INE_sc_15m_1789382700_long` | `not_good` | `4` / `2` | `0.667` | `0.479` / `0.599` | `-0.040` / `0.080` / `0` | `1` | `0` / `0` | `AP1:f5_s2le2_weak(vfn=0.080,vm_up=False)` |
| `20` | `R186_MAC4R_5_10_20_SHFE_ao_5m_1781084700_long` | `good` | `6` / `2` | `0.600` | `0.231` / `0.416` | `-0.179` / `0.357` / `0` | `1` | `1` / `1` | `PASS` |

## 四、`P3` 三刻画 `40` 序列消融与全市场 `18×8` `Design_2025_2026` 新队列

- **`40` 序列尾段同口径对比（`40` 序列、`92713` K）**：
  - **`M1`（`Run 186` 原版）**：`B3=573, B4=257, B5=219`；
  - **`AP1_KinematicAntiParallel`（入选）**：`B3=475, B4=197, B5=169`（相对 `M1` 在 `B3` 降噪 **`17.1%`**、`B4` 降噪 **`23.35%`**）；
  - **`AP2_GlobalGapVelocityRatio`（淘汰）**：`B3=318, B4=148, B5=134`（虽减产 `42.41%`，但误杀核心与 `10/11` 点名救回样本）；
  - **`AP3_BanPositiveVrAndS2Eq2`（淘汰）**：`B3=387, B4=188, B5=158`（减产 `26.85%`，误杀 `4/11` 点名样本）。
- **全市场 `144` 序列（`1418626` K）**：因果去重漏斗 `B3=6961 -> B4=2726 -> B5=2248`；尺度分布 `{'10/20/35': 1242, '5/10/20': 1484}`；四背景占位 `{'Regime_River_Arc': 2462, 'Regime_Squeeze': 1839, 'Regime_Fractal_S3': 768, 'Regime_OversoldImpulse': 1282}`。
- **导出第 6 轮队列**：[`anti_parallel_macro_scurve_r6.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/anti_parallel_macro_scurve_r6.json) 共 `20/20` 张通过 `ModelReview` 校验（严格剔除全 `14` 套历史队列及 `STR-V2-*` 样本 ±`2` K，全卡片 `R=None`，三线高亮 `[f, m, s]`）。

| 序号 | 信号 ID | 合约 / 周期 / 方向 | 触发 (UTC) | 三线 / 通路 | `mdg / vr / vfn` | 四类大背景标签 |
| :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| `1` | `R187_AP_10_20_01_SHFE_ru_30m_1753450200_long` | `tianqin:KQ.i@SHFE.ru` `30m` `long` | `2025-07-25 13:30` | `MA10/20/35` / `StrongImpulseShallowDip` | `0.151` / `+0.302` / `0.753` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
| `2` | `R187_AP_10_20_02_DCE_p_15m_1787925600_long` | `tianqin:KQ.i@DCE.p` `15m` `long` | `2026-08-28 14:00` | `MA10/20/35` / `StrongImpulseShallowDip` | `0.205` / `+0.328` / `0.584` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3,Regime_OversoldImpulse` |
| `3` | `R187_AP_10_20_03_DCE_lh_10m_1786368600_long` | `tianqin:KQ.i@DCE.lh` `10m` `long` | `2026-08-10 13:30` | `MA10/20/35` / `R183_Clean` | `0.427` / `-0.130` / `0.311` | `Regime_River_Arc,Regime_OversoldImpulse` |
| `4` | `R187_AP_10_20_04_USDCNH_5m_1792500900_short` | `mt4:USDCNH` `5m` `short` | `2026-10-20 12:55` | `MA10/20/35` / `R183_Clean` | `0.188` / `-0.111` / `0.019` | `Regime_Squeeze,Regime_River_Arc` |
| `5` | `R187_AP_10_20_05_OILUSD_30m_1750802400_short` | `mt4:OILUSD` `30m` `short` | `2025-06-24 22:00` | `MA10/20/35` / `ShallowHoldOrDent` | `0.135` / `-0.034` / `0.173` | `Regime_Squeeze,Regime_River_Arc` |
| `6` | `R187_AP_10_20_06_SHFE_ru_10m_1794994200_short` | `tianqin:KQ.i@SHFE.ru` `10m` `short` | `2026-11-18 09:30` | `MA10/20/35` / `R183_Clean` | `0.169` / `-0.338` / `0.222` | `Regime_Squeeze,Regime_River_Arc` |
| `7` | `R187_AP_10_20_07_XAUUSD_5m_1751334300_long` | `mt4:XAUUSD` `5m` `long` | `2025-07-01 01:45` | `MA10/20/35` / `R183_Clean` | `0.156` / `-0.150` / `0.031` | `Regime_Squeeze,Regime_River_Arc` |
| `8` | `R187_AP_10_20_08_OILUSD_10m_1736258400_long` | `mt4:OILUSD` `10m` `long` | `2025-01-07 14:00` | `MA10/20/35` / `R183_Clean` | `0.184` / `-0.058` / `0.023` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3` |
| `9` | `R187_AP_10_20_09_INE_sc_5m_1789380600_long` | `tianqin:KQ.i@INE.sc` `5m` `long` | `2026-09-14 10:10` | `MA10/20/35` / `R183_Clean` | `0.357` / `-0.086` / `0.028` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3` |
| `10` | `R187_AP_10_20_10_USDCNH_15m_1758123000_short` | `mt4:USDCNH` `15m` `short` | `2025-09-17 15:30` | `MA10/20/35` / `R183_Clean` | `0.285` / `-0.173` / `0.132` | `Regime_Squeeze,Regime_River_Arc,Regime_Fractal_S3` |
| `11` | `R187_AP_10_20_11_DCE_p_30m_1774618200_long` | `tianqin:KQ.i@DCE.p` `30m` `long` | `2026-03-27 13:30` | `MA10/20/35` / `CrispPostTroughClimb` | `0.119` / `-0.142` / `0.625` | `Regime_River_Arc` |
| `12` | `R187_AP_10_20_12_DCE_lh_30m_1753884000_short` | `tianqin:KQ.i@DCE.lh` `30m` `short` | `2025-07-30 14:00` | `MA10/20/35` / `CrispPostTroughClimb` | `0.238` / `-0.119` / `0.291` | `Regime_River_Arc` |
| `13` | `R187_AP_10_20_13_SHFE_ao_120m_1765929600_long` | `tianqin:KQ.i@SHFE.ao` `120m` `long` | `2025-12-17 00:00` | `MA10/20/35` / `R183_Clean` | `0.272` / `-0.333` / `0.150` | `Regime_River_Arc` |
| `14` | `R187_AP_5_10_14_DCE_jm_60m_1793221200_long` | `tianqin:KQ.i@DCE.jm` `60m` `long` | `2026-10-28 21:00` | `MA5/10/20` / `R183_Clean` | `0.431` / `-0.102` / `0.147` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
| `15` | `R187_AP_5_10_15_CZCE_SA_30m_1789160400_short` | `tianqin:KQ.i@CZCE.SA` `30m` `short` | `2026-09-11 21:00` | `MA5/10/20` / `R183_Clean` | `0.206` / `-0.059` / `0.529` | `Regime_River_Arc,Regime_OversoldImpulse` |
| `16` | `R187_AP_5_10_16_XAUUSD_10m_1788291000_short` | `mt4:XAUUSD` `10m` `short` | `2026-09-01 19:30` | `MA5/10/20` / `StrongImpulseShallowDip` | `0.259` / `+0.298` / `0.698` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
| `17` | `R187_AP_5_10_17_GFEX_lc_15m_1775741400_short` | `tianqin:KQ.i@GFEX.lc` `15m` `short` | `2026-04-09 13:30` | `MA5/10/20` / `R183_Clean` | `0.346` / `-0.408` / `0.612` | `Regime_Squeeze,Regime_River_Arc,Regime_OversoldImpulse` |
| `18` | `R187_AP_5_10_18_CZCE_SH_240m_1736884800_long` | `tianqin:KQ.i@CZCE.SH` `240m` `long` | `2025-01-14 20:00` | `MA5/10/20` / `R183_Clean` | `0.262` / `-0.258` / `0.238` | `Regime_River_Arc,Regime_Fractal_S3` |
| `19` | `R187_AP_5_10_19_DCE_jm_15m_1776805200_long` | `tianqin:KQ.i@DCE.jm` `15m` `long` | `2026-04-21 21:00` | `MA5/10/20` / `R183_Clean` | `0.195` / `-0.135` / `0.697` | `Regime_River_Arc,Regime_Fractal_S3` |
| `20` | `R187_AP_5_10_20_SHFE_ni_30m_1756512000_long` | `tianqin:KQ.i@SHFE.ni` `30m` `long` | `2025-08-30 00:00` | `MA5/10/20` / `R183_Clean` | `0.248` / `-0.075` / `0.310` | `Regime_Squeeze` |
