# Run 179：纯净两线基础积木（`SingleSteady(20) + SingleSCurve(10) + Pair(10, 20)`）与 12 标杆样本（含 `S-0494`）验证（严格 `D-59` 零盈亏）

## 1. 核心结论与两线解耦验证

- **执行口径**：严格执行 `D-59` 零盈亏纯认形（`Val_Look_Count_Increment=0`, `MT4_Look_Count_Increment=0`），纯 OHLC + 因果 SMA + ATR(14)，禁止复用 Run 178 模板匹配代码。模块 [`pure_ma1020_foundation.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_179_pure_ma1020_foundation_12samples_ag_explore/pure_ma1020_foundation.py)（`sha12=f8c2b54303b0`），主脚本 [`run179_pure_ma1020_foundation_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_179_pure_ma1020_foundation_12samples_ag_explore/run179_pure_ma1020_foundation_explore.py)（`sha12=504e43fa9ef6`，耗时 `52.51s`）。
- **解耦效果（撤掉 `MA5` 与 `20-35 <= 0.05A` 硬绑定）**：
  - **6 大经典 `MA10-20` 金标样本（`STR-V2-0012/S-0584, S-0622, S-0060, S-0393, S-0654, S-0494`）**：在严苛单峰圆头层 `B4_Gold6_Crown_FM`（`6/6`）与单调扩口层 `B5_Gold6_StrictMonotonicS1`（`6/6`）于 **`dj=0` 当根均 `6/6 (100%)` 命中**；其中 `STR-V2-0012/S-0494` 的 `20-35` 与 `35-60` 仅作背景标签记录（均 `MacroAligned`），不再因 `g20_35(t0) > 0.05A` 或 `MA5` 滞后 1 根而被误杀。
  - **全部 12 个核心标杆样本（`Gold6 + Ext6`，其中 `S-0005` 按等比刻度走 `5-10`）**：在基础兼容层 `B3_All12_Pure_FM` 于 **`dj=0` 当根 `12/12 (100%)` 命中**（`B4=8/12`, `B5=7/12`）。
  - **已审队列回归**：[`lego_ma1020_pure_r1`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/lego_ma1020_pure_r1.json) 在 `B3` 与 `B4` 均保持 **`good=13/13 (100%)`、`not_good=0/7 (0%)`**（`B5` `11/13 good, 0/7 not_good`）；`atomic_single_and_pair_r1` 在 `B3` 保留 **`good=2/2`**（`#05, #20`）并砍掉 `8/18` 未审卡，在 `B4` 滤除 **`18/20 (90%)`**（`unjudged=2/18, good=0/2`）；`d1_diff_breathing_r1` 坏卡 **`0/5`**、`duckhead_geo_v2_r1` 坏卡 **`0/3`** 且跳过卡 **`0/22`**。

## 2. P0 因果性与价格仿射镜像对称校验

- 因果截断不变性：`5` 条国内外序列 × `6` 个截断点 = `30` 次截断，`B3_All12_Pure_FM` 与 `B4_Gold6_Crown_FM` 截断前后信号差异 **`0`**。
- 价格仿射镜像对称性（$P' = K - P,\; \text{side}' = -\text{side}$）：`5` 条序列上 `B3`（`326` 信号）与 `B4`（`129` 信号）多空差异 **`0`**。

## 3. 12 个核心标杆样本逐样实测表（全部 `dj=0` 命中 `B3_All12_Pure_FM`）

| 样本全称 | 分组 | 品种 / 周期 / 方向 | 刻度 `(f-m)` | `MA_m` 稳态长 / 保持率 | `S1 / S2 / Tot` | `pk_g -> min_g` (回撤比) | `min_dg_s1` / `max_dg_s2_pre` | `vel_ratio_f` | `20-35` / `35-60` 背景标签 | `B3` / `B4` / `B5` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `STR-V2-0012/S-0584` | `Gold6` | `tianqin:KQ.i@GFEX.lc` `s60m` `long` | `10-20` | `21K` / `0.594` | `10 / 5 / 15` | `1.842 -> 0.986` (`46%`) | `+0.053` / `-0.098` | `-0.066` | `MacroAligned` / `MacroAligned` | `1` / `1` / `1` |
| `STR-V2-0012/S-0622` | `Gold6` | `tianqin:SHFE.sp2701` `3m` `long` | `10-20` | `18K` / `1.000` | `6 / 8 / 14` | `1.267 -> -0.181` (`114%`) | `+0.048` / `-0.074` | `-0.488` | `MacroAligned` / `CounterMacroReversal` | `1` / `1` / `1` |
| `STR-V2-0012/S-0060` | `Gold6` | `tianqin:CZCE.SA701` `1d` `short` | `10-20` | `15K` / `1.000` | `5 / 5 / 10` | `1.230 -> 0.840` (`32%`) | `+0.144` / `-0.048` | `-0.061` | `MacroAligned` / `MacroAligned` | `1` / `1` / `1` |
| `STR-V2-0012/S-0393` | `Gold6` | `tianqin:KQ.i@CFFEX.IM` `60m` `short` | `10-20` | `20K` / `0.692` | `9 / 9 / 18` | `2.512 -> 0.725` (`71%`) | `+0.059` / `+0.021` | `-0.123` | `MacroAligned` / `MacroAligned` | `1` / `1` / `1` |
| `STR-V2-0012/S-0654` | `Gold6` | `mt4:XAUUSD` `240m` `short` | `10-20` | `12K` / `1.000` | `7 / 5 / 12` | `1.001 -> 0.440` (`56%`) | `+0.046` / `-0.094` | `-0.337` | `MacroAligned` / `MacroAligned` | `1` / `1` / `1` |
| `STR-V2-0012/S-0494` | `Gold6` | `tianqin:KQ.i@CZCE.OI` `s60m` `short` | `10-20` | `18K` / `0.918` | `7 / 5 / 12` | `1.187 -> 0.549` (`54%`) | `-0.000` / `-0.075` | `-0.202` | `MacroAligned` / `MacroAligned` | `1` / `1` / `1` |
| `STR-V2-0012/S-0628` | `Ext6` | `mt4:OILUSD` `3m` `short` | `10-20` | `14K` / `0.518` | `6 / 3 / 9` | `1.157 -> 0.899` (`22%`) | `+0.107` / `-0.110` | `+0.062` | `MacroAligned` / `CounterMacroReversal` | `1` / `0` / `0` |
| `STR-V2-0012/S-0623` | `Ext6` | `tianqin:KQ.i@CFFEX.IM` `120m` `short` | `10-20` | `14K` / `1.000` | `8 / 5 / 13` | `2.435 -> 1.486` (`39%`) | `+0.005` / `-0.086` | `-0.108` | `MacroAligned` / `CounterMacroReversal` | `1` / `0` / `0` |
| `STR-V2-0012/S-0476` | `Ext6` | `tianqin:CZCE.SH701` `2d` `short` | `10-20` | `9K` / `0.759` | `6 / 6 / 12` | `1.096 -> 0.205` (`81%`) | `+0.018` / `-0.102` | `-0.168` | `MacroAligned` / `InsufficientHistory` | `1` / `0` / `0` |
| `STR-V2-0012/S-0388` | `Ext6` | `tianqin:CZCE.OI701` `s60m` `short` | `10-20` | `19K` / `1.000` | `7 / 6 / 13` | `1.082 -> 0.279` (`74%`) | `-0.011` / `-0.105` | `-0.326` | `MacroAligned` / `MacroAligned` | `1` / `1` / `0` |
| `STR-V2-0012/S-0005` | `Ext6` | `tianqin:KQ.i@GFEX.lc` `240m` `long` | `5-10` | `11K` / `0.885` | `5 / 3 / 8` | `1.351 -> 0.660` (`51%`) | `+0.097` / `-0.098` | `-0.048` | `MacroAligned` / `MacroAligned` | `1` / `1` / `1` |
| `STR-V2-0012/S-0659` | `Ext6` | `tianqin:KQ.i@CZCE.OI` `30m` `short` | `10-20` | `22K` / `0.201` | `11 / 10 / 21` | `1.820 -> -0.058` (`103%`) | `-0.023` / `-0.016` | `-0.432` | `MacroAligned` / `CounterMacroReversal` | `1` / `0` / `0` |

## 4. 六套研究队列逐层消融表（`B1..B5`）

| 队列名称 | 类别 | 总卡数 | `B1: MA20稳态` | `B2: +MA10 S弯` | `B3: All12兼容` | `B4: Gold6圆头` | `B5: Strict单调S1` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `lego_ma1020_pure_r1` | `good` | `13` | `13` | `13` | `13` | `13` | `11` |
| `lego_ma1020_pure_r1` | `not_good` | `7` | `0` | `0` | `0` | `0` | `0` |
| `atomic_single_and_pair_r1` | `good` | `2` | `2` | `2` | `2` | `0` | `0` |
| `atomic_single_and_pair_r1` | `unjudged` | `18` | `17` | `17` | `10` | `2` | `2` |
| `lego_ma1020_template_r2` | `unjudged` | `20` | `15` | `14` | `11` | `6` | `5` |
| `lego_ma102035_r1` | `good` | `4` | `4` | `4` | `3` | `1` | `1` |
| `lego_ma102035_r1` | `unjudged` | `16` | `7` | `5` | `3` | `2` | `2` |
| `d1_diff_breathing_r1` | `good` | `5` | `3` | `1` | `1` | `1` | `1` |
| `d1_diff_breathing_r1` | `not_good` | `5` | `2` | `1` | `0` | `0` | `0` |
| `d1_diff_breathing_r1` | `unjudged` | `20` | `6` | `2` | `1` | `1` | `1` |
| `duckhead_geo_v2_r1` | `good` | `5` | `1` | `1` | `1` | `0` | `0` |
| `duckhead_geo_v2_r1` | `not_good` | `3` | `0` | `0` | `0` | `0` | `0` |
| `duckhead_geo_v2_r1` | `unjudged` | `22` | `3` | `0` | `0` | `0` | `0` |

## 5. 全市场 `40` 序列（`70,709` 根闭合 K）漏斗与新一轮纯 `MA10-20` 队列

- **全市场波次去重漏斗（每序列末尾最多 `1800` 根，合计 `40` 序列 / `70709` K 线）**：
  `B1_Steady_M (1663)` -> `B2_Plus_SCurve_F (437)` -> `B3_All12_Pure_FM (209)` -> `B4_Gold6_Crown_FM (92)` -> `B5_Gold6_StrictMonotonicS1 (87)`（剔除历史队列重叠后余 `66` 个未见候选）。
- **大线背景统计（`B5` 阶段 `87` 次，仅作描述标签不设硬门槛）**：`20-35` `{'MacroAligned': 79, 'MacroTurning': 6, 'CounterMacroReversal': 2}`；`35-60` `{'MacroAligned': 41, 'CounterMacroReversal': 45, 'InsufficientHistory': 1}`。
- **导出并校验通过的新盲审队列**：[`pure_ma1020_foundation_r1.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/pure_ma1020_foundation_r1.json)（`20` 张卡经 `ModelReview.research_queue_card` 逐张校验 `20/20` 通过，`R=None`；`highlight_mas={"micro":[10,20]}`，仅用 `2` 条 `[t0, j]` `machine_pens` 高亮 `MA10` 与 `MA20`）。

| 序号 | 信号 ID | 合约 / 周期 / 方向 | 触发 (UTC) | `S1/S2/Tot` | `MA20` 稳 / 保 | `pk_g -> min_g` (回撤) | `vel_ratio_10` | `20-35` / `35-60` |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `01` | `R179_PURE1020_01_SHFE_sn_15m_1794992400_short` | `tianqin:KQ.i@SHFE.sn` `15m` `short` | `2026-11-18 09:00` | `9/6/15` | `17K / 95%` | `1.57 -> 0.66` (`58%`) | `-0.222` | `MacroAligned` / `MacroAligned` |
| `02` | `R179_PURE1020_02_CZCE_SH_60m_1765965600_long` | `tianqin:KQ.i@CZCE.SH` `60m` `long` | `2025-12-17 10:00` | `7/8/15` | `18K / 87%` | `1.55 -> 0.16` (`90%`) | `-0.356` | `MacroAligned` / `CounterMacroReversal` |
| `03` | `R179_PURE1020_03_CZCE_OI_120m_1783029600_short` | `tianqin:KQ.i@CZCE.OI` `120m` `short` | `2026-07-02 22:00` | `7/4/11` | `13K / 77%` | `1.28 -> 0.64` (`50%`) | `-0.245` | `MacroAligned` / `MacroAligned` |
| `04` | `R179_PURE1020_04_USDCNH_15m_1794512700_long` | `mt4:USDCNH` `15m` `long` | `2026-11-12 19:45` | `12/6/18` | `18K / 100%` | `1.76 -> 1.12` (`36%`) | `-0.079` | `MacroAligned` / `MacroAligned` |
| `05` | `R179_PURE1020_05_CFFEX_IM_15m_1781172900_short` | `tianqin:KQ.i@CFFEX.IM` `15m` `short` | `2026-06-11 10:15` | `5/8/13` | `17K / 100%` | `1.29 -> -0.10` (`108%`) | `-0.372` | `MacroAligned` / `MacroAligned` |
| `06` | `R179_PURE1020_06_DCE_p_240m_1720209600_long` | `tianqin:KQ.i@DCE.p` `240m` `long` | `2024-07-05 20:00` | `9/5/14` | `16K / 66%` | `2.11 -> 1.44` (`32%`) | `-0.078` | `MacroAligned` / `MacroAligned` |
| `07` | `R179_PURE1020_07_XAUUSD_240m_1767196800_short` | `mt4:XAUUSD` `240m` `short` | `2025-12-31 16:00` | `9/4/13` | `14K / 100%` | `1.48 -> 1.02` (`31%`) | `-0.101` | `MacroAligned` / `CounterMacroReversal` |
| `08` | `R179_PURE1020_08_CFFEX_IM_60m_1787562000_short` | `tianqin:KQ.i@CFFEX.IM` `60m` `short` | `2026-08-24 09:00` | `6/6/12` | `16K / 100%` | `1.70 -> 0.84` (`50%`) | `-0.117` | `MacroAligned` / `CounterMacroReversal` |
| `09` | `R179_PURE1020_09_OILUSD_60m_1789390800_long` | `mt4:OILUSD` `60m` `long` | `2026-09-14 13:00` | `7/4/11` | `11K / 74%` | `1.33 -> 0.72` (`46%`) | `-0.094` | `MacroTurning` / `MacroAligned` |
| `10` | `R179_PURE1020_10_USDCNH_10m_1793941800_long` | `mt4:USDCNH` `10m` `long` | `2026-11-06 05:10` | `8/8/16` | `19K / 100%` | `1.09 -> 0.02` (`98%`) | `-0.476` | `MacroAligned` / `MacroAligned` |
| `11` | `R179_PURE1020_11_XAUUSD_60m_1786942800_long` | `mt4:XAUUSD` `60m` `long` | `2026-08-17 05:00` | `7/6/13` | `15K / 74%` | `1.55 -> 0.50` (`68%`) | `-0.061` | `MacroAligned` / `CounterMacroReversal` |
| `12` | `R179_PURE1020_12_DCE_p_10m_1795181400_short` | `tianqin:KQ.i@DCE.p` `10m` `short` | `2026-11-20 13:30` | `6/5/11` | `15K / 100%` | `1.39 -> 0.63` (`55%`) | `-0.407` | `MacroTurning` / `MacroAligned` |
| `13` | `R179_PURE1020_13_CZCE_SA_120m_1778623200_short` | `tianqin:KQ.i@CZCE.SA` `120m` `short` | `2026-05-12 22:00` | `6/7/13` | `15K / 100%` | `1.94 -> 0.71` (`63%`) | `-0.185` | `MacroAligned` / `MacroAligned` |
| `14` | `R179_PURE1020_14_GFEX_lc_30m_1787826600_short` | `tianqin:KQ.i@GFEX.lc` `30m` `short` | `2026-08-27 10:30` | `8/7/15` | `17K / 65%` | `1.54 -> 0.14` (`91%`) | `-0.231` | `MacroAligned` / `CounterMacroReversal` |
| `15` | `R179_PURE1020_15_CZCE_OI_30m_1778670000_short` | `tianqin:KQ.i@CZCE.OI` `30m` `short` | `2026-05-13 11:00` | `8/5/13` | `15K / 60%` | `1.28 -> 0.69` (`46%`) | `-0.233` | `MacroAligned` / `MacroAligned` |
| `16` | `R179_PURE1020_16_CZCE_SA_1d_1791763200_short` | `tianqin:KQ.i@CZCE.SA` `1d` `short` | `2026-10-12 00:00` | `5/5/10` | `15K / 100%` | `1.16 -> 0.78` (`32%`) | `-0.130` | `MacroAligned` / `CounterMacroReversal` |
| `17` | `R179_PURE1020_17_CZCE_SH_240m_1759996800_short` | `tianqin:KQ.i@CZCE.SH` `240m` `short` | `2025-10-09 08:00` | `7/8/15` | `21K / 100%` | `1.27 -> 0.39` (`69%`) | `-0.057` | `MacroAligned` / `MacroAligned` |
| `18` | `R179_PURE1020_18_GFEX_lc_240m_1770724800_short` | `tianqin:KQ.i@GFEX.lc` `240m` `short` | `2026-02-10 12:00` | `7/6/13` | `17K / 100%` | `1.38 -> 0.93` (`33%`) | `-0.121` | `MacroAligned` / `CounterMacroReversal` |
| `19` | `R179_PURE1020_19_SHFE_sn_240m_1739260800_long` | `tianqin:KQ.i@SHFE.sn` `240m` `long` | `2025-02-11 08:00` | `7/7/14` | `19K / 92%` | `2.24 -> 1.20` (`46%`) | `-0.079` | `MacroAligned` / `MacroAligned` |
| `20` | `R179_PURE1020_20_OILUSD_15m_1795108500_long` | `mt4:OILUSD` `15m` `long` | `2026-11-19 17:15` | `8/5/13` | `19K / 100%` | `1.17 -> 0.55` (`53%`) | `-0.215` | `MacroAligned` / `MacroAligned` |
