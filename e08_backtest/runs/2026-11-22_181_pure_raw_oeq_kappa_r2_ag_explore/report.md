# Run 181：纯原始峰无 `ATR` $O_{\text{eq}}$ + 全窗 $\kappa_{\text{ratio}}$ 口径修正与 `R180` 盲审三修（严格 `D-59` 零盈亏）

## 1. 核心修正与 `P0` 校验

- **执行口径**：严格 `D-59` 零盈亏（`Val_Look_Count_Increment=0`, `MT4_Look_Count_Increment=0`, 队列全 `R=None`），严禁复用封存的 `Run 178`、不改 `Run 180` 已哈希脚本。模块 [`pure_raw_scurve_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_181_pure_raw_oeq_kappa_r2_ag_explore/pure_raw_scurve_lego.py)（`sha12=2b2f8c6f65e5`），主脚本 [`run181_pure_raw_oeq_kappa_r2_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_181_pure_raw_oeq_kappa_r2_ag_explore/run181_pure_raw_oeq_kappa_r2_explore.py)（`sha12=3dca884cd2d4`，耗时 `84.83s`）。
- **`O_eq` 与 `kappa_ratio` 三项口径修正**：① 将 `tpk` 改由纯原始价差 `argmax(MA_f - MA_m)` 锁定，并用无量纲 $O_{\text{eq}}$ 替代上游 `pk_g_atr >= 0.98` 及共线 `rel_s1_mean / rel_vmax`（仅留 `pk_g_atr >= 0.45` 微米噪音底线）；② $\kappa_{\text{ratio}}$ 补全 `[t0..j]` 全窗速率以包含首根加速度 $a_{t_0+1}$；③ 放宽 `B4` 门槛至 `min_o_eq = 1.62, max_kappa = 0.78` 脱离 6 样本卡边。
- **`smooth_scurve_relvel_ma1020_r1` 盲审三项几何修复**：① 拦 `#12`：阶段 2 谷底前连续 2 根反弹至 `>= 0.30*v_max` 后再跌；② 拦 `#10` 保 `R177_ATOMIC_05`：阶段 1 长推（`s1 >= 7*(f/10)`）且前段未减速（`min_pre_pk_ratio >= 0.80`）时禁止死直棍（`r2_F > 0.9985`）；③ 拦 `#02` 保 `#17`：长负三角（`neg_s2 >= 6*(f/10)` 且占阶段 2 `>= 70%`）要求 `MA20` 在阶段 2 有真加速（`max(vm_s2/vm_s1, vm_s2_tail/vm_s2_head) >= 1.45`）。
- **`P0` 因果与仿射镜像**：`30` 个随机截断点差异 **`0`**；`5` 条国内外镜像序列（`B3=391`, `B4=99` 信号）多空差异 **`0`**。

## 2. 12 核心标杆样本 + 历史全量 `STR-V2-0012`（41 样）按尺度盘点

- **Core12 命中**：`Gold6 @0` `B4=6/6`, `B5=6/6`；`All12 @0` `B3=12/12`, `B4=8/12`。

| 样本全称 | 分组 | 合约 / 周期 / 方向 | 刻度 | `S1/S2/Tot` | `crown` / `r2_f` / `cv` | `vel_ratio` / `eta` | `O_eq` | `kappa` | `B3`/`B4`/`B5` | `B4` 备注 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `STR-V2-0012/S-0584` | `Gold6` | `tianqin:KQ.i@GFEX.lc` `s60m` `long` | `10-20` | `11/4/15` | `0.351` / `0.99181` / `0.313` | `-0.061` / `0.914` | `1.836` | `0.496` | `1`/`1`/`1` | `ok` |
| `STR-V2-0012/S-0622` | `Gold6` | `tianqin:SHFE.sp2701` `3m` `long` | `10-20` | `6/8/14` | `0.176` / `0.9537` / `0.449` | `-0.412` / `0.864` | `3.0` | `0.362` | `1`/`1`/`1` | `ok` |
| `STR-V2-0012/S-0060` | `Gold6` | `tianqin:CZCE.SA701` `1d` `short` | `10-20` | `5/5/10` | `0.718` / `0.99864` / `0.108` | `-0.056` / `0.689` | `2.56` | `0.533` | `1`/`1`/`1` | `ok` |
| `STR-V2-0012/S-0393` | `Gold6` | `tianqin:KQ.i@CFFEX.IM` `60m` `short` | `10-20` | `12/6/18` | `0.408` / `0.98809` / `0.333` | `-0.153` / `0.993` | `1.874` | `0.396` | `1`/`1`/`1` | `ok` |
| `STR-V2-0012/S-0654` | `Gold6` | `mt4:XAUUSD` `240m` `short` | `10-20` | `7/5/12` | `0.451` / `0.99327` / `0.235` | `-0.317` / `0.837` | `2.304` | `0.498` | `1`/`1`/`1` | `ok` |
| `STR-V2-0012/S-0494` | `Gold6` | `tianqin:KQ.i@CZCE.OI` `s60m` `short` | `10-20` | `7/5/12` | `0.471` / `0.98498` / `0.257` | `-0.194` / `0.853` | `2.14` | `0.443` | `1`/`1`/`1` | `ok` |
| `STR-V2-0012/S-0628` | `Extended6` | `mt4:OILUSD` `3m` `short` | `10-20` | `6/3/9` | `0.552` / `0.99508` / `0.192` | `0.065` / `1.0` | `2.376` | `0.388` | `1`/`0`/`0` | `onset_time_out(6,3,9)` |
| `STR-V2-0012/S-0623` | `Extended6` | `tianqin:KQ.i@CFFEX.IM` `120m` `short` | `10-20` | `8/5/13` | `0.509` / `0.99562` / `0.173` | `-0.116` / `0.981` | `1.875` | `0.479` | `1`/`0`/`0` | `smooth_f:weak_turn_at_j` |
| `STR-V2-0012/S-0476` | `Extended6` | `tianqin:CZCE.SH701` `2d` `short` | `10-20` | `5/7/12` | `0.012` / `0.9317` / `0.584` | `-0.13` / `0.973` | `3.173` | `0.535` | `1`/`0`/`0` | `steady_m:steady_len_out(9)` |
| `STR-V2-0012/S-0388` | `Extended6` | `tianqin:CZCE.OI701` `s60m` `short` | `10-20` | `7/6/13` | `0.361` / `0.97444` / `0.328` | `-0.277` / `0.928` | `2.129` | `0.47` | `1`/`1`/`1` | `ok` |
| `STR-V2-0012/S-0005` | `Extended6` | `tianqin:KQ.i@GFEX.lc` `240m` `long` | `5-10` | `5/3/8` | `0.611` / `0.99581` / `0.188` | `-0.043` / `0.955` | `1.764` | `0.323` | `1`/`1`/`1` | `ok` |
| `STR-V2-0012/S-0659` | `Extended6` | `tianqin:KQ.i@CZCE.OI` `30m` `short` | `10-20` | `11/10/21` | `0.633` / `0.99412` / `0.235` | `-0.519` / `0.858` | `1.997` | `0.508` | `1`/`0`/`0` | `onset_time_out(11,10,21)` |

### 历史全部 `STR-V2-0012`（41 份）按均线尺度命中统计

- **`A_MA10_20_Gold6`**（共 `6` 样）：`10-20 B3 @0 = 6`、`10-20 B3 ±1 = 6`；切换对应 `(5-10 / 10-20 / 20-35 / 35-60)` 刻度后 `B3 ±1 = 6`。
- **`A_MA10_20_Ext`**（共 `8` 样）：`10-20 B3 @0 = 7`、`10-20 B3 ±1 = 8`；切换对应 `(5-10 / 10-20 / 20-35 / 35-60)` 刻度后 `B3 ±1 = 8`。
- **`B_MA5_10`**（共 `9` 样）：`10-20 B3 @0 = 0`、`10-20 B3 ±1 = 0`；切换对应 `(5-10 / 10-20 / 20-35 / 35-60)` 刻度后 `B3 ±1 = 5`。
- **`C_Macro_or_Shallow`**（共 `18` 样）：`10-20 B3 @0 = 0`、`10-20 B3 ±1 = 0`；切换对应 `(5-10 / 10-20 / 20-35 / 35-60)` 刻度后 `B3 ±1 = 2`。

| 样本 | 组别 | 合约 / 周期 / 方向 | 标注均线 | `10-20 B3 ±1` | `10-20 B4 ±1` | 跨刻度命中 `±1` | `10-20 @0` 原因 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `STR-V2-0012/S-0584` | `A_MA10_20_Gold6` | `tianqin:KQ.i@GFEX.lc` `s60m` `long` | `[20, 35, 10]` | `[0, 1]` | `[0, 1]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0622` | `A_MA10_20_Gold6` | `tianqin:SHFE.sp2701` `3m` `long` | `[20, 10, 35]` | `[-1, 0, 1]` | `[0]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0060` | `A_MA10_20_Gold6` | `tianqin:CZCE.SA701` `1d` `short` | `[20, 10, 5, 3, 35]` | `[0, 1]` | `[0]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0393` | `A_MA10_20_Gold6` | `tianqin:KQ.i@CFFEX.IM` `60m` `short` | `[35, 10, 20]` | `[-1, 0, 1]` | `[0]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0654` | `A_MA10_20_Gold6` | `mt4:XAUUSD` `240m` `short` | `[5, 20, 35, 10]` | `[0]` | `[0]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0494` | `A_MA10_20_Gold6` | `tianqin:KQ.i@CZCE.OI` `s60m` `short` | `[20, 35, 50, 60, 10]` | `[-1, 0]` | `[-1, 0]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0628` | `A_MA10_20_Ext` | `mt4:OILUSD` `3m` `short` | `[20, 10, 35]` | `[0]` | `[]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0623` | `A_MA10_20_Ext` | `tianqin:KQ.i@CFFEX.IM` `120m` `short` | `[20, 10]` | `[0, 1]` | `[1]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0476` | `A_MA10_20_Ext` | `tianqin:CZCE.SH701` `2d` `short` | `[20, 10, 35]` | `[0]` | `[]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0388` | `A_MA10_20_Ext` | `tianqin:CZCE.OI701` `s60m` `short` | `[20, 10, 35]` | `[-1, 0]` | `[0]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0659` | `A_MA10_20_Ext` | `tianqin:KQ.i@CZCE.OI` `30m` `short` | `[35, 20, 10]` | `[0]` | `[]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0475` | `A_MA10_20_Ext` | `tianqin:KQ.i@CZCE.SH` `2d` `short` | `[20, 10]` | `[0]` | `[0]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0641` | `A_MA10_20_Ext` | `tianqin:CZCE.SA701` `1d` `short` | `[20, 10, 5, 3, 35]` | `[0, 1]` | `[0]` | `['10-20@0']` | `ok` |
| `STR-V2-0012/S-0479` | `A_MA10_20_Ext` | `mt4:OILUSD` `240m` `short` | `[20, 10, 5]` | `[1]` | `[]` | `['10-20@1']` | `B2:not_turning_at_j` |
| `STR-V2-0012/S-0005` | `B_MA5_10` | `tianqin:KQ.i@GFEX.lc` `240m` `long` | `[20, 35, 50, 60, 10, 5, 3]` | `[]` | `[]` | `['5-10@0']` | `B2:f_invalid_vel_ratio` |
| `STR-V2-0012/S-0607` | `B_MA5_10` | `tianqin:KQ.i@DCE.jm` `15m` `long` | `[10, 20, 5]` | `[]` | `[]` | `['5-10@0']` | `B2:f_invalid_vel_ratio` |
| `STR-V2-0012/S-0585` | `B_MA5_10` | `tianqin:KQ.i@GFEX.lc` `s120m` `long` | `[10, 20, 5]` | `[]` | `[]` | `['5-10@0']` | `B2:f_invalid_vel_ratio` |
| `STR-V2-0012/S-0613` | `B_MA5_10` | `mt4:OILUSD` `5m` `short` | `[10, 5, 20]` | `[]` | `[]` | `['5-10@0']` | `B1:not_steady_advancing` |
| `STR-V2-0012/S-0660` | `B_MA5_10` | `tianqin:KQ.i@CZCE.OI` `s60m` `short` | `[20, 5, 10]` | `[]` | `[]` | `['5-10@0']` | `B1:not_steady_advancing` |
| `STR-V2-0012/S-0609` | `B_MA5_10` | `tianqin:CZCE.SH701` `15m` `short` | `[10, 5]` | `[]` | `[]` | `[]` | `B1:not_steady_advancing` |
| `STR-V2-0012/S-0600` | `B_MA5_10` | `tianqin:SHFE.sp2701` `5m` `long` | `[10, 20, 5]` | `[]` | `[]` | `[]` | `B1:not_steady_advancing` |
| `STR-V2-0012/S-0606` | `B_MA5_10` | `tianqin:KQ.i@SHFE.sn` `s120m` `short` | `[10, 20, 3, 5]` | `[]` | `[]` | `[]` | `B2:f_invalid_vel_ratio` |
| `STR-V2-0012/S-0657` | `B_MA5_10` | `mt4:USDCNH` `15m` `long` | `[5, 10]` | `[]` | `[]` | `[]` | `B2:f_invalid_vel_ratio` |
| `STR-V2-0012/S-0086` | `C_Macro_or_Shallow` | `tianqin:CZCE.SA701` `120m` `long` | `[35, 20]` | `[]` | `[]` | `['20-35@1']` | `B1:not_steady_advancing` |
| `STR-V2-0012/S-0599` | `C_Macro_or_Shallow` | `tianqin:KQ.i@GFEX.lc` `s30m` `long` | `[35, 50, 60, 20]` | `[]` | `[]` | `[]` | `B1:not_steady_advancing` |
| `STR-V2-0012/S-0603` | `C_Macro_or_Shallow` | `tianqin:CZCE.SH701` `1d` `short` | `[35, 20]` | `[]` | `[]` | `[]` | `B1:not_steady_advancing` |
| `STR-V2-0012/S-0604` | `C_Macro_or_Shallow` | `tianqin:SSE.601798` `1d` `short` | `[168, 120, 300, 60]` | `[]` | `[]` | `[]` | `B1:ok` |
| `STR-V2-0012/S-0639` | `C_Macro_or_Shallow` | `tianqin:KQ.i@CZCE.SH` `s60m` `short` | `[35, 60, 50]` | `[]` | `[]` | `[]` | `B1:ok` |
| `STR-V2-0012/S-0661` | `C_Macro_or_Shallow` | `tianqin:KQ.i@CZCE.OI` `30m` `short` | `[50, 60, 35]` | `[]` | `[]` | `[]` | `B1:not_steady_advancing` |
| `STR-V2-0012/S-0624` | `C_Macro_or_Shallow` | `tianqin:KQ.i@CFFEX.IM` `2d` `short` | `[20, 10, 35]` | `[]` | `[]` | `[]` | `B1:stall_after_peak(keep=0.51)` |
| `STR-V2-0012/S-0625` | `C_Macro_or_Shallow` | `tianqin:KQ.i@CFFEX.IM` `120m` `short` | `[20, 10, 35]` | `[]` | `[]` | `[]` | `B2:f_invalid_vel_ratio` |
| `STR-V2-0012/S-0626` | `C_Macro_or_Shallow` | `tianqin:KQ.i@SHFE.sn` `30m` `long` | `[20, 10]` | `[]` | `[]` | `[]` | `B2:f_invalid_vel_ratio` |
| `STR-V2-0012/S-0638` | `C_Macro_or_Shallow` | `tianqin:KQ.i@GFEX.lc` `15m` `long` | `[20, 35, 10]` | `[]` | `[]` | `[]` | `B2:f_invalid_vel_ratio` |
| `STR-V2-0012/S-0648` | `C_Macro_or_Shallow` | `tianqin:SSE.601798` `8d` `short` | `[35, 20, 10]` | `[]` | `[]` | `[]` | `B1:warmup` |
| `STR-V2-0012/S-0649` | `C_Macro_or_Shallow` | `tianqin:CZCE.SA701` `s30m` `short` | `[50, 60, 20, 10, 5]` | `[]` | `[]` | `['5-10@0']` | `B1:not_steady_advancing` |
| `STR-V2-0012/S-0650` | `C_Macro_or_Shallow` | `mt4:OILUSD` `60m` `long` | `[20, 35, 10]` | `[]` | `[]` | `[]` | `B2:f_valley_too_old` |
| `STR-V2-0012/S-0651` | `C_Macro_or_Shallow` | `mt4:OILUSD` `60m` `long` | `[35, 20]` | `[]` | `[]` | `[]` | `B1:not_steady_advancing` |
| `STR-V2-0012/S-0652` | `C_Macro_or_Shallow` | `mt4:OILUSD` `120m` `short` | `[20, 35, 10]` | `[]` | `[]` | `[]` | `B1:stall_after_peak(keep=0.11)` |
| `STR-V2-0012/S-0653` | `C_Macro_or_Shallow` | `tianqin:CZCE.SH701` `5m` `short` | `[20, 35, 10]` | `[]` | `[]` | `[]` | `B1:stall_after_peak(keep=0.34)` |
| `STR-V2-0012/S-0655` | `C_Macro_or_Shallow` | `mt4:XAUUSD` `10m` `short` | `[35, 20, 10]` | `[]` | `[]` | `[]` | `B1:stall_after_peak(keep=0.25)` |
| `STR-V2-0012/S-0656` | `C_Macro_or_Shallow` | `mt4:USDCNH` `10m` `long` | `[20, 35, 60]` | `[]` | `[]` | `[]` | `B1:stall_after_peak(keep=0.17)` |

## 3. 八套盲审队列回归与单变量消融

| 队列 | 类别 | 总卡 | `B1: MA20` | `B2: +S弯10` | `B3: All12` | `B4: Main` | `B5: Clean` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `smooth_scurve_relvel_ma1020_r1` | `good` | `1` | `1` | `1` | `1` | `1` | `1` |
| `smooth_scurve_relvel_ma1020_r1` | `not_good` | `3` | `3` | `3` | `0` | `0` | `0` |
| `smooth_scurve_relvel_ma1020_r1` | `unjudged` | `16` | `16` | `16` | `16` | `16` | `15` |
| `pure_ma1020_foundation_r1` | `good` | `9` | `9` | `9` | `9` | `9` | `6` |
| `pure_ma1020_foundation_r1` | `not_good` | `9` | `9` | `7` | `0` | `0` | `0` |
| `pure_ma1020_foundation_r1` | `unjudged` | `2` | `2` | `2` | `2` | `2` | `1` |
| `lego_ma1020_pure_r1` | `good` | `13` | `13` | `13` | `13` | `10` | `7` |
| `lego_ma1020_pure_r1` | `not_good` | `7` | `0` | `0` | `0` | `0` | `0` |
| `atomic_single_and_pair_r1` | `good` | `2` | `2` | `2` | `2` | `0` | `0` |
| `atomic_single_and_pair_r1` | `unjudged` | `18` | `17` | `12` | `9` | `3` | `2` |
| `lego_ma1020_template_r2` | `unjudged` | `20` | `15` | `13` | `9` | `5` | `3` |
| `lego_ma102035_r1` | `good` | `5` | `4` | `3` | `2` | `1` | `1` |
| `lego_ma102035_r1` | `unjudged` | `15` | `7` | `4` | `2` | `2` | `1` |
| `d1_diff_breathing_r1` | `good` | `5` | `3` | `1` | `1` | `1` | `1` |
| `d1_diff_breathing_r1` | `not_good` | `5` | `2` | `1` | `0` | `0` | `0` |
| `d1_diff_breathing_r1` | `unjudged` | `20` | `6` | `2` | `1` | `1` | `1` |
| `duckhead_geo_v2_r1` | `good` | `5` | `1` | `1` | `1` | `1` | `0` |
| `duckhead_geo_v2_r1` | `not_good` | `3` | `0` | `0` | `0` | `0` | `0` |
| `duckhead_geo_v2_r1` | `unjudged` | `22` | `3` | `0` | `0` | `0` | `0` |

- **全市场 40 序列（`92710` K）波次去重漏斗**：`B1=2166 -> B2=749 -> B3=345 -> B4=145 -> B5=91`（未重候选 `45` 个）。
- **单变量消融（40 序列波次去重）**：`Pure_Oeq_NoRelVel (B3=345, B4=145)` vs `+RelVel (B3=334, B4=140)` vs `Legacy_ATR_Peak (B3=322, B4=116)`。
- **新盲审队列**：[`smooth_scurve_pure_oeq_ma1020_r2.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/smooth_scurve_pure_oeq_ma1020_r2.json) 已导出并经 `ModelReview` 校验 `20/20` 张（`R=None`，只亮 `MA10/20` `[t0, j]`）。

| 序号 | 信号 ID | 合约 / 周期 / 方向 | 触发 (UTC) | `S1/S2/Tot` | `crown` / `η` | `O_eq` / `kappa` | `vm_s2/s1` | `20-35` / `35-60` |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `01` | `R181_PUREOEQ1020_01_GFEX_lc_30m_1791968400_short` | `tianqin:KQ.i@GFEX.lc` `30m` `short` | `2026-10-14 09:00` | `12/7/19` | `0.767` / `0.732` | `1.925` / `0.375` | `1.236` | `MacroAligned` / `MacroAligned` |
| `02` | `R181_PUREOEQ1020_02_CZCE_SH_15m_1791841500_short` | `tianqin:KQ.i@CZCE.SH` `15m` `short` | `2026-10-12 21:45` | `8/5/13` | `0.25` / `0.778` | `1.751` / `0.426` | `1.633` | `MacroAligned` / `MacroAligned` |
| `03` | `R181_PUREOEQ1020_03_CZCE_SH_60m_1761055200_short` | `tianqin:KQ.i@CZCE.SH` `60m` `short` | `2025-10-21 14:00` | `8/7/15` | `0.304` / `0.931` | `2.044` / `0.264` | `1.088` | `MacroAligned` / `MacroAligned` |
| `04` | `R181_PUREOEQ1020_04_DCE_p_240m_1737576000_short` | `tianqin:KQ.i@DCE.p` `240m` `short` | `2025-01-22 20:00` | `7/5/12` | `0.201` / `0.949` | `2.672` / `0.636` | `2.897` | `MacroAligned` / `MacroAligned` |
| `05` | `R181_PUREOEQ1020_05_CZCE_OI_30m_1789637400_long` | `tianqin:KQ.i@CZCE.OI` `30m` `long` | `2026-09-17 09:30` | `6/5/11` | `0.539` / `0.955` | `2.372` / `0.54` | `2.532` | `MacroAligned` / `CounterMacroReversal` |
| `06` | `R181_PUREOEQ1020_06_CZCE_OI_120m_1762804800_long` | `tianqin:KQ.i@CZCE.OI` `120m` `long` | `2025-11-10 20:00` | `6/6/12` | `0.493` / `0.89` | `2.16` / `0.438` | `1.749` | `MacroAligned` / `CounterMacroReversal` |
| `07` | `R181_PUREOEQ1020_07_OILUSD_240m_1771848000_long` | `mt4:OILUSD` `240m` `long` | `2026-02-23 12:00` | `8/8/16` | `0.578` / `0.906` | `1.886` / `0.273` | `1.13` | `MacroAligned` / `MacroAligned` |
| `08` | `R181_PUREOEQ1020_08_USDCNH_15m_1794273300_short` | `mt4:USDCNH` `15m` `short` | `2026-11-10 01:15` | `8/8/16` | `0.453` / `0.802` | `2.005` / `0.397` | `1.249` | `MacroAligned` / `MacroAligned` |
| `09` | `R181_PUREOEQ1020_09_XAUUSD_15m_1792139400_long` | `mt4:XAUUSD` `15m` `long` | `2026-10-16 08:30` | `7/6/13` | `0.291` / `0.792` | `2.21` / `0.359` | `1.403` | `MacroAligned` / `MacroAligned` |
| `10` | `R181_PUREOEQ1020_10_CFFEX_IM_15m_1784715300_long` | `tianqin:KQ.i@CFFEX.IM` `15m` `long` | `2026-07-22 10:15` | `7/4/11` | `0.473` / `0.823` | `2.526` / `0.494` | `2.104` | `MacroTurning` / `CounterMacroReversal` |
| `11` | `R181_PUREOEQ1020_11_XAUUSD_60m_1784664000_long` | `mt4:XAUUSD` `60m` `long` | `2026-07-21 20:00` | `8/7/15` | `0.457` / `0.833` | `1.815` / `0.445` | `1.268` | `MacroAligned` / `MacroAligned` |
| `12` | `R181_PUREOEQ1020_12_USDCNH_10m_1794490800_short` | `mt4:USDCNH` `10m` `short` | `2026-11-12 13:40` | `7/4/11` | `0.431` / `0.97` | `2.685` / `0.764` | `1.639` | `MacroTurning` / `CounterMacroReversal` |
| `13` | `R181_PUREOEQ1020_13_CFFEX_IM_60m_1739278800_long` | `tianqin:KQ.i@CFFEX.IM` `60m` `long` | `2025-02-11 13:00` | `10/6/16` | `0.55` / `0.906` | `1.763` / `0.465` | `1.196` | `MacroAligned` / `MacroAligned` |
| `14` | `R181_PUREOEQ1020_14_CZCE_SA_120m_1782244800_short` | `tianqin:KQ.i@CZCE.SA` `120m` `short` | `2026-06-23 20:00` | `10/7/17` | `0.568` / `0.769` | `1.785` / `0.612` | `1.125` | `MacroAligned` / `MacroAligned` |
| `15` | `R181_PUREOEQ1020_15_DCE_p_60m_1780995600_short` | `tianqin:KQ.i@DCE.p` `60m` `short` | `2026-06-09 09:00` | `11/7/18` | `0.569` / `0.745` | `1.785` / `0.478` | `1.232` | `MacroAligned` / `MacroAligned` |
| `16` | `R181_PUREOEQ1020_16_SHFE_sn_15m_1786957200_long` | `tianqin:KQ.i@SHFE.sn` `15m` `long` | `2026-08-17 09:00` | `10/6/16` | `0.193` / `0.809` | `2.098` / `0.405` | `0.838` | `MacroAligned` / `MacroAligned` |
| `17` | `R181_PUREOEQ1020_17_OILUSD_60m_1794391200_long` | `mt4:OILUSD` `60m` `long` | `2026-11-11 10:00` | `6/7/13` | `0.41` / `0.777` | `2.851` / `0.457` | `4.698` | `MacroTurning` / `CounterMacroReversal` |
| `18` | `R181_PUREOEQ1020_18_CZCE_SA_1d_1780617600_short` | `tianqin:KQ.i@CZCE.SA` `1d` `short` | `2026-06-05 00:00` | `5/10/15` | `0.529` / `0.831` | `2.279` / `0.388` | `1.09` | `MacroAligned` / `MacroAligned` |
| `19` | `R181_PUREOEQ1020_19_SHFE_sn_240m_1749585600_long` | `tianqin:KQ.i@SHFE.sn` `240m` `long` | `2025-06-10 20:00` | `6/7/13` | `0.376` / `0.828` | `1.942` / `0.566` | `2.572` | `MacroAligned` / `CounterMacroReversal` |
| `20` | `R181_PUREOEQ1020_20_CZCE_SH_240m_1789992000_short` | `tianqin:KQ.i@CZCE.SH` `240m` `short` | `2026-09-21 12:00` | `6/8/14` | `0.43` / `0.905` | `2.043` / `0.606` | `1.684` | `MacroTurning` / `CounterMacroReversal` |
