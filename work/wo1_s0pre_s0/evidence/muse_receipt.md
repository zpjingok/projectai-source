## WO-1-S0PRE-S0-20261224 本地独立复验回执（转交 Muse 零信任复算 & ZPJ/Gemini 分锅拍板）

### 1. 环境、算力与防火墙铁证
- **Git HEAD**：主干基线 `main = a291ceaa6746ab163bfd26ba077931ca54b9dafd`，当前分支 `codex/wo1-s0pre-s0` `HEAD = d239f447a26143c95b028a346190aa4d751ac825`（所有封板目录与策略源码 `protected_paths_modified = 0`，本工单未执行 `git commit`）
- **Python 与算力**：Python `3.12.10`（`.venv/bin/python`，纯 CPU，`M = 0`，`GPU = 0h`）｜总耗时 `4593.3s`（Task A `26.988s` + Task B `17.425s` + Task C `4548.89s`）｜峰值内存 RSS `495.83 MB`
- **全局实测最大 `close_ts`**：`1577822400`（严格 `< 1577836800`；Task A V2.3 `1577822400`，Task B `1577805300`，Task C `1577804400`；`5` 迁移锁品种零触碰，手绘样本零读取）
- **`runs/evolution_ledger.jsonl` 未改动证明**：SHA-256 = `705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429`（前后一致 `True`，`247712` 字节，`347` 行）
- **字段卫生审计**：`passed = True`（零 one-hot / `volume` / `open_interest` / `V8` 列，原始跳数统一记为 `risk_ticks_audit`）
- **只读源码兼容注记**：`quant_lib/strategies/orbit2035_lead_reentry_x0_60m_1d_v1.py:122` 原生 `cost_info` 缺少 `pure_2t_price` 键，已在重放脚本内存中无侵入补齐 `2.0 * tick`，仓库源码字节零改动。

### 2. Task A (`Gate S0-Pre`) 四项定量核验结果
1. **跨休盘与夜盘流逝桶**：`9` 品种 × `10m/15m/30m/60m`，早盘 `21,546` 桶 + 夜盘 `37,173` 桶，违规 = **`0`**；`CORE_V1` (`91,024` 棒) vs V2.3 `30m` 匹配 `88,207` 键（`open_ts`/`close_int` 差异均为 `0`），OHLC 差异 **`20/91,024` (`0.0220%`)**；**一句话根因**：全部 20 棒差异均源于 2016 年 5 个开盘时段的零成交平棒清洗差异（11 棒 `5m` 平棒被 V2.3 抑制 + 9 棒 `1m` `09:00` 零成交平棒仅滞留于 `CORE_V1`），20/20 棒 V2.3 与天勤官方 `raw 30m` 100% 吻合（另披露 `CZCE.OI605/609/701` 共 `2,817` 棒因归档 `__2016` 世代目录重命名缺席于 V2.3 `8480e49d`，Task B/C 已路由恢复且零混入 2026）。
2. **瑕疵清洗与零穿越**：12 分区 `4,626,696` 双侧行，全局 `max(close_ts) = 1577822400 < 1577836800`，`>= 1577836800` 行数 = **`0`**；`CZCE.OI`（含 `OI701`）零 2026 穿越，`SHFE.ni` 尾棒/平棒无穿越。
3. **`eval_dynamic_htf_bridge` 独立重算**：`12` 品种（`9` 夜盘 + `3` 纯日盘）× `5m/10m -> (60m,240m,1d)` 共 `64` 探针，`max_abs_future_tamper_diff` = **`0.0`**；夜盘 `21:00-23:59` 抽检 `52,632` 行 `1d` 锚点，违规 = **`0`**。
4. **149 列白名单纯净度**：`192 = 149 MODEL_149 + 43 AUDIT_43`，`12/12` 分区 schema 匹配，纯净度违规 = **`0`**。

### 3. Task B 品种准入名录
- **研究池 $S_{\text{research}}$**：**`25` 个品种**（零保证金筛；物理排除 5 迁移锁 `CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br`、4 金融期货及 9 交易日不足 450 天品种）：`CZCE.AP, CZCE.CF, CZCE.FG, CZCE.MA, CZCE.OI, CZCE.RM, CZCE.SM, CZCE.SR, CZCE.TA, DCE.c, DCE.i, DCE.jd, DCE.jm, DCE.m, DCE.p, DCE.v, SHFE.ag, SHFE.al, SHFE.au, SHFE.cu, SHFE.hc, SHFE.ni, SHFE.rb, SHFE.ru, SHFE.sn`
- **`3.5 万元` 实盘可交易子池**：**`17` 个品种**（12% 保证金 `<= 14,000` 元且 `15m` 典型止损 `<= 450` 元）：`CZCE.CF, CZCE.FG, CZCE.MA, CZCE.OI, CZCE.RM, CZCE.SM, CZCE.SR, CZCE.TA, DCE.c, DCE.jd, DCE.m, DCE.p, DCE.v, SHFE.ag, SHFE.al, SHFE.hc, SHFE.rb`

### 4. Task C 影子 + 预备役全策略核心简表（`ALL_5_60M`, `GE4_ALL`）

| Fam | Strategy Tag | `n_raw_ge4` | `n_eff_ge4` | `n_eff_ge8` | `WR_2t` | `mean_net_r_2t` | `y_garbage` | `y_fat_bar` | `y_fat_real` | `med_hold` |
| :---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| S | `Run48_D3_All` | 12,885 | 480 | 507 | 34.1% | -0.138 | 50.1% | 24.9% | 4.7% | 6.0 |
| S | `Run48_L0_Base` | 10,815 | 498 | 514 | 34.3% | -0.130 | 50.0% | 25.1% | 4.8% | 6.0 |
| S | `Run48_Min3_5MA` | 809 | 444 | 395 | 35.1% | -0.063 | 49.1% | 25.8% | 5.1% | 7.0 |
| S | `Run48_M35_Unlock` | 1,261 | 527 | 452 | 32.0% | -0.256 | 51.8% | 22.0% | 3.3% | 6.0 |
| S | `Run48_D6_ContFail` | 12,885 | 483 | 509 | 26.7% | -0.097 | 50.1% | 24.9% | 6.8% | 6.0 |
| S | `P-H05` | 437 | 300 | 283 | 28.6% | +0.148 | 46.9% | 22.7% | 10.1% | 12.0 |
| S | `P-DRL` | 5,659 | 412 | 404 | 24.0% | -0.105 | 51.2% | 22.2% | 9.1% | 7.0 |
| S | `P-G10m` | 32,698 | 222 | 372 | 23.9% | -0.215 | 50.6% | 22.1% | 8.2% | 8.0 |
| S | `P-G10m_StepBE_W25` | 4,595 | 700 | 700 | 30.5% | -0.160 | 51.8% | 21.0% | 6.3% | 9.0 |
| S | `P-G10m_Char1v2_R2` | 3,790 | 734 | 734 | 30.4% | -0.185 | 52.0% | 20.4% | 6.0% | 9.0 |
| S | `P-G10m_Char1v1_R2` | 3,985 | 723 | 723 | 30.7% | -0.171 | 51.6% | 20.9% | 6.3% | 9.0 |
| S | `S-E2_2L3L` | 164 | 126 | 118 | 33.5% | +0.300 | 44.5% | 23.8% | 13.4% | 20.5 |
| S | `S-B1_Intra` | 116,243 | 140 | 140 | 34.1% | -0.025 | 40.9% | 11.0% | 5.8% | 33.0 |
| S | `S-B1_StepBE_W25` | 38,154 | 378 | 378 | 32.9% | -0.042 | 48.2% | 18.2% | 7.0% | 15.0 |
| S | `F-SB1_StepBE` | 25,247 | 493 | 489 | 32.6% | -0.013 | 48.3% | 18.3% | 7.4% | 15.0 |
| S | `M-Fan_Onset` | 2,978 | 730 | 725 | 26.8% | -0.081 | 49.8% | 23.3% | 8.0% | 9.5 |
| S | `M-Chan_Turn` | 12,088 | 520 | 528 | 25.0% | -0.070 | 51.8% | 21.9% | 8.4% | 8.0 |
| S | `U3-Wave_Tiered` | 66,348 | 212 | 212 | 31.8% | -0.034 | 45.1% | 13.7% | 6.6% | 25.0 |
| S | `WTA-E0_ZC3T_Slope` | 22,570 | 524 | 524 | 31.1% | -0.067 | 49.9% | 20.9% | 7.1% | 10.0 |
| S | `WTA-Onset_ZC3T_Slope` | 26,364 | 515 | 515 | 31.3% | -0.057 | 49.6% | 20.8% | 7.3% | 10.0 |
| S | `ZC510_All_NonCR_Wait3R` | 28,774 | 275 | 278 | 27.3% | -0.029 | 49.4% | 21.3% | 8.8% | 12.0 |
| S | `ZC510_All_NonCR_BigA2_Wait3R` | 28,565 | 279 | 282 | 27.3% | -0.030 | 49.4% | 21.3% | 8.8% | 12.0 |
| S | `ZP-5m10m_LC6` | 4,920 | 67 | 67 | 30.5% | -0.055 | 51.2% | 23.8% | 7.1% | 8.0 |
| S | `ZP-5m10m_Skip510` | 3,270 | 96 | 96 | 30.4% | -0.068 | 51.8% | 23.5% | 7.2% | 8.0 |
| S | `NR-P1_B3B_LC6` | 5,285 | 39 | 39 | 31.3% | -0.051 | 50.1% | 21.4% | 6.6% | 9.0 |
| S | `NR-P1_B3B_X1d` | 5,285 | 39 | 39 | 33.6% | -0.054 | 50.1% | 21.4% | 5.5% | 8.0 |
| R | `cand_highwr_evo3_ds4_3m_1d` | 9,134 | 638 | 638 | 50.9% | -0.096 | 48.7% | 17.1% | 2.9% | 7.0 |
| R | `cand_highwr_routed_v2_x0_3m_1d` | 36,596 | 220 | 220 | 26.4% | -0.109 | 49.6% | 20.3% | 7.2% | 10.0 |
| R | `cand_orbit2035_lead_reentry_x0_60m_1d` | 6,823 | 544 | 544 | 30.6% | -0.018 | 49.5% | 18.7% | 7.7% | 12.0 |
| R | `cand_cascade_v2_fs3_core_15m_1d` | 8,370 | 627 | 627 | 31.0% | -0.036 | 51.3% | 21.3% | 7.5% | 8.0 |
| R | `cand_cascade_v2_p3_fs3_swing_60m_1d` | 2,208 | 499 | 499 | 32.8% | +0.041 | 51.6% | 21.9% | 6.8% | 7.0 |
| R | `cand_cascade_v3_p3_fs3_swing_60m_1d_v2` | 2,023 | 486 | 486 | 32.4% | +0.013 | 51.7% | 21.1% | 6.5% | 7.0 |
| R | `cand_scurve_evo2_full_routed` | 10,681 | 467 | 467 | 29.5% | -0.083 | 47.7% | 19.9% | 7.5% | 11.0 |
| R | `cand_scurve_evo2_full_routed_v2` | 10,309 | 490 | 490 | 29.5% | -0.096 | 47.9% | 19.7% | 7.2% | 11.0 |
| R | `cand_scurve_evo2_gold_ait_5m_2d` | 5,947 | 711 | 711 | 25.8% | -0.059 | 47.4% | 19.5% | 9.2% | 15.0 |
| R | `cand_scurve_evo2_gold_ait_5m_2d_v2` | 5,575 | 740 | 740 | 25.5% | -0.083 | 47.6% | 19.2% | 8.8% | 14.0 |
| R | `cand_scurve_v2_t1_10_20_35` | 2,476 | 912 | 912 | 27.3% | -0.091 | 46.6% | 19.8% | 8.2% | 15.0 |
| R | `cand_scurve_v2_t1_5_10_20_e3` | 4,193 | 814 | 814 | 24.5% | -0.132 | 49.7% | 21.6% | 7.1% | 8.0 |
| R | `cand_scurve_v2_t2_10_20_35` | 3,893 | 854 | 854 | 27.2% | -0.090 | 48.1% | 19.7% | 8.4% | 14.0 |
| R | `cand_scurve_v2_t2_5_10_20` | 4,447 | 812 | 812 | 26.0% | -0.083 | 47.9% | 21.8% | 8.8% | 11.0 |
| R | `strat_ma2035_wedge_pullback_v1` | 20,032 | 181 | 181 | 28.2% | -0.135 | 48.4% | 18.0% | 6.2% | 13.0 |
| R | `strat_ma_lego_arc60_line35_s20_v1` | 16,101 | 272 | 367 | 32.5% | -0.114 | 42.3% | 13.6% | 5.2% | 25.0 |

**跨家族高重合预备役配对 Top-8（`SHADOW` vs `RESERVE`, 棒级 `±1` 与波级）**：
- `M-Chan_Turn` vs `cand_orbit2035_lead_reentry_x0_60m_1d`：`J_bar_pm1=13.09%`, `Rec(B∈A)=32.1%`, `Rec(A∈B)=18.1%`, `J_wave=96.88%`, `WaveCont(B∈A)=96.9%`
- `ZC510_All_NonCR_Wait3R` vs `cand_highwr_routed_v2_x0_3m_1d`：`J_bar_pm1=10.59%`, `Rec(B∈A)=18.1%`, `Rec(A∈B)=21.8%`, `J_wave=91.18%`, `WaveCont(B∈A)=91.2%`
- `ZC510_All_NonCR_BigA2_Wait3R` vs `cand_highwr_routed_v2_x0_3m_1d`：`J_bar_pm1=10.55%`, `Rec(B∈A)=18.0%`, `Rec(A∈B)=21.8%`, `J_wave=91.18%`, `WaveCont(B∈A)=91.2%`
- `M-Chan_Turn` vs `cand_cascade_v2_fs3_core_15m_1d`：`J_bar_pm1=8.96%`, `Rec(B∈A)=20.1%`, `Rec(A∈B)=13.9%`, `J_wave=93.55%`, `WaveCont(B∈A)=100.0%`
- `WTA-Onset_ZC3T_Slope` vs `cand_highwr_routed_v2_x0_3m_1d`：`J_bar_pm1=8.47%`, `Rec(B∈A)=14.0%`, `Rec(A∈B)=19.9%`, `J_wave=82.35%`, `WaveCont(B∈A)=82.4%`
- `WTA-E0_ZC3T_Slope` vs `cand_highwr_routed_v2_x0_3m_1d`：`J_bar_pm1=8.20%`, `Rec(B∈A)=12.8%`, `Rec(A∈B)=20.6%`, `J_wave=82.35%`, `WaveCont(B∈A)=82.4%`
- `WTA-E0_ZC3T_Slope` vs `cand_cascade_v2_fs3_core_15m_1d`：`J_bar_pm1=7.22%`, `Rec(B∈A)=24.9%`, `Rec(A∈B)=9.7%`, `J_wave=90.00%`, `WaveCont(B∈A)=93.1%`
- `WTA-Onset_ZC3T_Slope` vs `cand_cascade_v2_fs3_core_15m_1d`：`J_bar_pm1=7.17%`, `Rec(B∈A)=27.8%`, `Rec(A∈B)=9.6%`, `J_wave=96.55%`, `WaveCont(B∈A)=96.6%`
- **`Run48_D3_All` Near-Miss（表 C4）**：原始 `5,938` 笔（`1:1` 封顶 `5,924` 笔），封顶池 `Y_garbage=50.3%` / `Net_2t=-0.179R` vs 过门池 `Y_garbage=50.1%` / `Net_2t=-0.138R`。

### 5. 第 3.4 节五条自动路由准绳触发状态
1. **路 B 样本功效门 (`N_eff≥4 >= 450` & `N_eff≥8 >= 350`)**：`Run48_D3_All` = **True** (`480` / `507`)｜`Shadow_Core_Trend_5Tags` = **False** (`106` / `122`)｜`All_Trend_Union_ExDS4` = **False** (`34` / `45`)
2. **单周期分位桶合并触发 (`N_eff,tf < 80`)**：`Run48_D3_All` = **True** (`{'5m': 0, '10m': 524, '15m': 653, '30m': 560, '60m': 538}`)｜`Shadow_Core_Trend_5Tags` = **False** (`{'5m': 481, '10m': 159, '15m': 504, '30m': 390, '60m': 361}`)｜`All_Trend_Union_ExDS4` = **True** (`{'5m': 108, '10m': 68, '15m': 159, '30m': 244, '60m': 318}`)
3. **饥饿停损警报 (`N_eff < 280`)**：`Run48_D3_All` = **False**｜`Shadow_Core_Trend_5Tags` = **True**｜`All_Trend_Union_ExDS4` = **True**
4. **发生器样本外坍塌警报 (`15m-60m & ≥8t` 全 `< -0.25R`)**：`Run48_D3_All` = **False** (`{'15m': {'n_raw': 2956, 'mean_net_r_2t': -0.130189}, '30m': {'n_raw': 1959, 'mean_net_r_2t': -0.112043}, '60m': {'n_raw': 2122, 'mean_net_r_2t': 0.01976}}`)｜`Shadow_Core_Trend_5Tags` = **False** (`{'15m': {'n_raw': 9085, 'mean_net_r_2t': -0.055211}, '30m': {'n_raw': 24332, 'mean_net_r_2t': -0.007633}, '60m': {'n_raw': 16438, 'mean_net_r_2t': -0.019673}}`)｜`All_Trend_Union_ExDS4` = **False**
5. **标签健康度三项**：`Run48_D3_All`: `RC48=0.99%` (`<=8%`: True), `Y_garb=50.1%` (`[25%,70%]`: True), 飞尾波(障壁/实得)=`283/147` (`GE_30_FULL/GE_30_FULL`)｜`Shadow_Core_Trend_5Tags`: `RC48=1.62%`, `Y_garb=47.7%`, 飞尾波=`96/79`
- **【关键审计警报：第 2.5 节单链连通分量渗流坍缩】**：严格按第 2.5 节原文执行无向图连通分量（与暴力 BFS 25/25 零误差），在低密 `Run48_D3_All` 上 `N_eff=480`（最大单簇跨度 `94` 交易日、中位 `4.0` 日，仍正常过门）；但在高密合池下因 `|Δd|<=3` + 持仓重叠传递链接引发巨型分量渗流：`Shadow_Core_Trend_5Tags`（`141,142` 笔）坍缩为 `N_eff=106`（最大簇 `21,677` 笔、横跨 `972` 交易日，制造假性 `<280` 饥饿警报），42 策略全并集（`624,882` 笔）坍缩为 `N_eff=34`（最大簇横跨 `974` 交易日，亦拉高 C3 全局 `J_wave`）。请 Muse/Gemini 在签发 `WO-2` 前审视此效应（C3 同源判别请以精确棒级 `J_bar_pm1` 与 `Rec(B∈A)` 为准）。

### 6. `SHA256_MANIFEST.json` 核心交付文件行数与 SHA-256 摘要

| 文件相对路径 | 字节数 | 行数 | SHA-256 |
| :--- | ---: | ---: | :--- |
| `work/wo1_s0pre_s0/S0_AUDIT_REPORT.md` | 29,464 | 204 | `4dc6e4639759b5aebd679644926a323979ed743e504fbcc71e091b147ad67081` |
| `work/wo1_s0pre_s0/tables/frozen_strategy_inventory.csv` | 15,796 | 43 | `9088b727351f4247f75f0959cc26576102c7116ed06429a78f86414d98edee77` |
| `work/wo1_s0pre_s0/tables/not_found_or_unfrozen_excluded.csv` | 5,849 | 23 | `148adfc77a0d6b87cbdc5eab067159066aa7c62123667320cefb38ae3a0138b4` |
| `work/wo1_s0pre_s0/tables/task_a_v23_column_audit.csv` | 12,671 | 193 | `6e5c5c4241d10fcdb8a11fdec4f9aa5af310e2b371550014c37620c0f78093a3` |
| `work/wo1_s0pre_s0/evidence/task_a_v23_verification.json` | 46,452 | 1522 | `b6c3d264a97a59570c8a67da65a888f42faa8e1294c996b7051a7689695923db` |
| `work/wo1_s0pre_s0/evidence/core_v1_vs_v23_30m_diff_rows.csv` | 5,682 | 21 | `ec4e9fbb7f071aba6de5f0fb780d963721582e82cbb0fb745cf195440954f0a4` |
| `work/wo1_s0pre_s0/tables/task_b_symbol_universe.csv` | 4,422 | 44 | `31e51539c2e519467580b8bed1163f24440e42657d3c12dfbfae22d166b0ffba` |
| `work/wo1_s0pre_s0/evidence/task_b_summary.json` | 3,782 | 178 | `d4f6d38951e4121a1646bdea6c8bd98a33611264c623fa361c2a0764d4bf6297` |
| `work/wo1_s0pre_s0/tables/task_c1_volume_neff_friction.csv` | 21,373 | 184 | `262cc590ac967450883ccf58cd02ff2bb77e85601e81dcdc3c6c9ab6c10b8df2` |
| `work/wo1_s0pre_s0/tables/task_c2_archetype_return_profile.csv` | 84,669 | 367 | `1d7da9a72b099728254f55298d3f7f69f1950b0c1a0585a5d2f30f1404097397` |
| `work/wo1_s0pre_s0/tables/task_c3_strategy_jaccard_overlap.csv` | 108,943 | 862 | `8f7c455c9555e609cf1fb4a5b2d5afca1087ba0609e0b46e9311fb78b57ad95d` |
| `work/wo1_s0pre_s0/tables/task_c4_nearmiss_inventory.csv` | 1,519 | 13 | `59d48e3042518ee45c34c92df70c65793354377f5c0cfaa1946f4045c1cbec2a` |
| `work/wo1_s0pre_s0/evidence/task_c_routing_gates.json` | 3,986 | 140 | `cdcfb7f5007b42a5435e247158d8704dabe5dec38f38f530a3ca2cd68abc7664` |
| `work/wo1_s0pre_s0/evidence/task_c_run_meta.json` | 183,694 | 6306 | `aa8882970a5ccf89dc0716e543db34beac5faa9e5d8b39b679821a2412d63210` |
| `work/wo1_s0pre_s0/SHA256_MANIFEST.json` | 16,882 | 463 | `d4be9e291ee3c11d42c61ce6777d0deadafc871f484ee40c7259e97cd9c13f9f` |

> **硬停机声明**：`WO-1-S0PRE-S0-20261224` 全部只读复验与普查产物已落盘校验完毕，未启动 `WO-2 (S1)`，未改动任何已封板目录、`runs/evolution_ledger.jsonl` 或跟踪文件，现停机待命。