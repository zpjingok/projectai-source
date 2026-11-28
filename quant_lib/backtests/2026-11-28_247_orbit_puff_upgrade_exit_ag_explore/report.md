# Run 247 Report (`exit`): Same_TF Orbit_Upgrade Hold + Evolved `ma_puff_shrink_fsm` Baton Exit Gate 3 Sandbox (`Design_2025_2026 ONLY`)

## 1. Executive Verdicts & P0 Integrity
- **Data Window**: `2025-01-01T00:00:00+08:00 .. 2026-11-20T02:00:00+08:00` (`15` standard Tianqin index contracts + `2` precious `au/ag` `D_79` ledger, `total_bars_9tf = 754603`, `Val_Look = 0`, `MT4_Look = 0`, runtime `297.3s`).
- **Pre_Registered Verdicts**: **`H_EX1_Anchor_AntiShakeout = PASS`** · **`H_EX2_V2_Beats_StepBE_And_ORX4 = PASS`** (`2` configs) · **`H_EX3_SmallTF_HiSNR_Positive = PASS`** · **`H_EX4_Gold_OrbitUpgraded_Beats_Wait3R = FAIL`**.
- **P0 & Frozen SHA12**: `p0_all_pass = True`, `core_v1 = 17`, `exit_v1_v2 = 6`, `puff_fsm = 5`, `big_ma_modules_loaded = 0`.
  - `scurve_evolved_v2`: `9ce5cabe2cfb`
  - `scurve_tier_routed_exit_v1`: `08d62ae63ccb`
  - `two_bar_k`: `9b218bded52a`
  - `twin_ma_floor_fsm_v1`: `e13ee9b030d4`
  - `ma2035_orbit_v1`: `5c18a08749e4`
  - `ma2035_orbit_v2`: `05f141327a60`
  - `midtrend_fast_s_v1`: `4931fa2e463d`
  - `orbit_rail_exit_v1`: `46bd8a8ca167`
  - `ma_puff_shrink_fsm_v1`: `94bc5cd59cef`
  - `scurve_evo2_full_routed_5m_1d_v1`: `8ee37272c799`
  - `scurve_evo2_full_routed_5m_1d_v2`: `d74e0f7b076a`
  - `orbit_rail_exit_v2`: `f21eb492e5d7`
  - `run247_script`: `13163ba432a8`
- **Exact `0.00R` Frozen Baseline Reconciliation**: `M0_Evo2_V2_Base` `SplitBook_ShK1_Cap8 = 361.34R` (`D57 = 389.92R`, `H1 = 126.27R / H2 = 235.07R`, `MaxDD = 18.02%`, `IndepTF = 708.97R`, `2234t`).

## 2. Gate 1 Benchmark Exit Dissection (`5` ZPJ Evolution/Exhaustion Anchors + `13` `STR_V2` Samples)
| Anchor | Sym TF | `ORX0_StepBE` | `ORX4_V1_MA35` | `ORX5_OrbitHold` | `ORX6_PuffV1_Baton` | `ORX7_EvolvedPuff` | `ORX8_NoExemp` |
|---|---|---:|---:|---:|---:|---:|---:|
| `SN_P_1m_2232` | `SHFE.sn2612P350000 1m` | `8.98R` (17b) | `10.71R` (16b) | `50.1R` (84b) | **`50.1R`** (84b) | **`38.47R`** (62b) | `8.98R` (17b) |
| `SN_P_3m_2300` | `SHFE.sn2612P350000 3m` | `3.0R` (23b) | `3.39R` (23b) | `2.62R` (25b) | **`3.62R`** (23b) | **`3.62R`** (23b) | `3.62R` (23b) |
| `MO_C_1m_1109` | `CFFEX.MO2612_C_6000 1m` | `10.71R` (37b) | `12.48R` (36b) | `24.07R` (87b) | **`12.48R`** (36b) | **`12.48R`** (36b) | `12.48R` (36b) |
| `LC_15m_1016` | `KQ.i@GFEX.lc 15m` | `1.77R` (31b) | `2.0R` (14b) | `1.62R` (32b) | **`1.88R`** (25b) | **`1.88R`** (25b) | `1.88R` (25b) |
| `LC_s60m_1021` | `KQ.i@GFEX.lc s60m` | `10.03R` (31b) | `10.46R` (30b) | `9.04R` (32b) | **`12.75R`** (30b) | **`12.75R`** (30b) | `12.75R` (30b) |

### `STR_V2` Mid_Trend Sample Paired Exits (`1st` In_Window Entry)
| Sample | Sym TF | `ORX0_StepBE` | `ORX4_V1_MA35` | `ORX5_OrbitHold` | `ORX6_PuffV1_Baton` | `ORX7_EvolvedPuff` | `ORX8_NoExemp` |
|---|---|---:|---:|---:|---:|---:|---:|
| `S_0001` | `KQ.i@SHFE.sp 120m` | `5.76R` | `5.34R` | `5.34R` | **`3.1R`** | **`3.1R`** | `3.1R` |
| `S_0002` | `KQ.i@SHFE.sp 60m` | `4.18R` | `3.47R` | `3.77R` | **`3.77R`** | **`3.77R`** | `4.18R` |
| `S_0003` | `KQ.i@CZCE.SH 60m` | `10.47R` | `2.91R` | `10.15R` | **`2.12R`** | **`2.12R`** | `2.12R` |
| `S_0004` | `SHFE.sn2612P350000 1m` | `16.57R` | `11.23R` | `16.05R` | **`16.05R`** | **`16.05R`** | `17.28R` |
| `S_0010` | `KQ.i@DCE.lh 120m` | `3.91R` | `3.81R` | `3.81R` | **`4.97R`** | **`4.97R`** | `4.97R` |
| `S_0405` | `KQ.i@SHFE.br 10m` | `3.72R` | `3.72R` | `3.72R` | **`3.72R`** | **`3.72R`** | `3.72R` |
| `S_0506` | `KQ.i@SHFE.ni 3m` | `4.17R` | `3.31R` | `4.17R` | **`4.17R`** | **`4.17R`** | `4.17R` |
| `S_0694` | `KQ.i@CZCE.SH s120m` | `6.67R` | `7.69R` | `6.22R` | **`7.08R`** | **`7.08R`** | `7.08R` |
| `S_0698` | `KQ.i@DCE.p 15m` | `2.3R` | `3.79R` | `1.87R` | **`1.87R`** | **`1.87R`** | `2.3R` |
| `S_0709` | `KQ.i@DCE.jm s60m` | `9.84R` | `2.32R` | `14.54R` | **`9.32R`** | **`3.18R`** | `3.18R` |
| `S_0754` | `CFFEX.MO2612_C_6000 3m` | `8.5R` | `9.67R` | `27.31R` | **`19.0R`** | **`19.0R`** | `8.5R` |
| `S_0756` | `KQ.i@SHFE.sn 15m` | `2.38R` | `0.15R` | `2.02R` | **`2.05R`** | **`2.52R`** | `2.52R` |
| `S_0758` | `KQ.i@SHFE.sn 15m` | `3.77R` | `6.31R` | `6.31R` | **`6.31R`** | **`6.31R`** | `3.77R` |

## 3. Track I: Fixed Mid_Trend Entry × `8` Factorial Exit Policies (`1000000 RMB` `Cap_FreeBE=8`)
### Scope `All_8TF_5m_1d`
| Model | Exit Policy | Paired Raw `2t` (`N`) | `Indep` N (`WR%`) | `Indep` Sum `2t` (`ΔORX0` / `ΔORX4`) | `Indep` `H1 / H2` | `Cap8` N | `Cap8` Net `2t` (`ΔORX0` / `ΔORX4`) | `Cap8` `PF / MaxDD%` |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `MT3_T3_Union_FastS_GK` | `ORX0_StepBE_Base` | `8.88R` (1651) | 1357 (`31.1%`) | `3.18R` (`0.0R` / `-7.64R`) | `33.75R / -30.58R` | 847 | **`-4.63R`** (`0.0R` / `-44.92R`) | `0.99 / 27.66%` |
| `MT3_T3_Union_FastS_GK` | `ORX1_Wait3R_SD2_Ref` | `43.58R` (1651) | 1286 (`28.3%`) | `34.38R` (`31.2R` / `23.56R`) | `68.26R / -33.88R` | 736 | **`43.68R`** (`48.31R` / `3.39R`) | `1.07 / 21.61%` |
| `MT3_T3_Union_FastS_GK` | `ORX3_Post15R_RailBreak_Ratchet` | `30.04R` (1651) | 1377 (`36.38%`) | `6.97R` (`3.79R` / `-3.85R`) | `48.64R / -41.68R` | 876 | **`36.07R`** (`40.7R` / `-4.22R`) | `1.06 / 17.31%` |
| `MT3_T3_Union_FastS_GK` | `ORX4_OuterMA35_Ride` | `46.9R` (1651) | 1376 (`40.33%`) | `10.82R` (`7.64R` / `0.0R`) | `44.77R / -33.95R` | 870 | **`40.29R`** (`44.92R` / `0.0R`) | `1.07 / 19.41%` |
| `MT3_T3_Union_FastS_GK` | `ORX5_OrbitUpgrade_Hold` | `24.08R` (1651) | 1360 (`39.71%`) | `2.52R` (`-0.66R` / `-8.3R`) | `14.5R / -11.98R` | 847 | **`5.21R`** (`9.84R` / `-35.08R`) | `1.01 / 21.01%` |
| `MT3_T3_Union_FastS_GK` | `ORX6_OrbitHold_PuffV1_Baton` | `78.88R` (1651) | 1360 (`39.93%`) | `46.29R` (`43.11R` / `35.47R`) | `42.88R / 3.41R` | 847 | **`34.58R`** (`39.21R` / `-5.71R`) | `1.06 / 21.94%` |
| `MT3_T3_Union_FastS_GK` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | `90.43R` (1651) | 1360 (`40.0%`) | `56.28R` (`53.1R` / `45.46R`) | `50.42R / 5.86R` | 847 | **`36.89R`** (`41.52R` / `-3.4R`) | `1.06 / 20.19%` |
| `MT3_T3_Union_FastS_GK` | `ORX8_StepBE_EvolvedPuff_NoExemp` | `69.57R` (1651) | 1362 (`37.37%`) | `36.23R` (`33.05R` / `25.41R`) | `44.95R / -8.71R` | 858 | **`42.42R`** (`47.05R` / `2.13R`) | `1.08 / 18.66%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX0_StepBE_Base` | `145.43R` (3266) | 2677 (`31.64%`) | `71.98R` (`0.0R` / `50.68R`) | `25.42R / 46.56R` | 1502 | **`27.87R`** (`0.0R` / `29.3R`) | `1.03 / 38.9%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX1_Wait3R_SD2_Ref` | `214.06R` (3266) | 2541 (`27.9%`) | `101.71R` (`29.73R` / `80.41R`) | `45.92R / 55.79R` | 1153 | **`49.46R`** (`21.59R` / `50.89R`) | `1.05 / 26.65%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX3_Post15R_RailBreak_Ratchet` | `94.86R` (3266) | 2725 (`36.59%`) | `24.73R` (`-47.25R` / `3.43R`) | `14.5R / 10.24R` | 1566 | **`-22.42R`** (`-50.29R` / `-20.99R`) | `0.98 / 36.91%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX4_OuterMA35_Ride` | `109.31R` (3266) | 2723 (`40.07%`) | `21.3R` (`-50.68R` / `0.0R`) | `15.66R / 5.64R` | 1563 | **`-1.43R`** (`-29.3R` / `0.0R`) | `1.0 / 35.61%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX5_OrbitUpgrade_Hold` | `73.09R` (3266) | 2681 (`39.35%`) | `8.79R` (`-63.19R` / `-12.51R`) | `-6.22R / 15.01R` | 1518 | **`-0.19R`** (`-28.06R` / `1.24R`) | `1.0 / 43.78%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX6_OrbitHold_PuffV1_Baton` | `128.04R` (3266) | 2681 (`39.76%`) | `56.34R` (`-15.64R` / `35.04R`) | `19.11R / 37.23R` | 1518 | **`6.05R`** (`-21.82R` / `7.48R`) | `1.01 / 38.7%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | `141.26R` (3266) | 2681 (`39.8%`) | `61.83R` (`-10.15R` / `40.53R`) | `21.27R / 40.56R` | 1518 | **`15.32R`** (`-12.55R` / `16.75R`) | `1.01 / 37.8%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX8_StepBE_EvolvedPuff_NoExemp` | `139.33R` (3266) | 2686 (`37.38%`) | `54.58R` (`-17.4R` / `33.28R`) | `16.91R / 37.67R` | 1558 | **`29.05R`** (`1.18R` / `30.48R`) | `1.03 / 39.97%` |

### Scope `Core_15m_1d`
| Model | Exit Policy | Paired Raw `2t` (`N`) | `Indep` N (`WR%`) | `Indep` Sum `2t` (`ΔORX0` / `ΔORX4`) | `Indep` `H1 / H2` | `Cap8` N | `Cap8` Net `2t` (`ΔORX0` / `ΔORX4`) | `Cap8` `PF / MaxDD%` |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `MT3_T3_Union_FastS_GK` | `ORX0_StepBE_Base` | `46.29R` (916) | 759 (`32.15%`) | `47.56R` (`0.0R` / `-13.34R`) | `39.96R / 7.6R` | 490 | **`10.04R`** (`0.0R` / `-31.19R`) | `1.03 / 25.28%` |
| `MT3_T3_Union_FastS_GK` | `ORX1_Wait3R_SD2_Ref` | `65.61R` (916) | 713 (`29.31%`) | `65.57R` (`18.01R` / `4.67R`) | `76.95R / -11.38R` | 429 | **`14.89R`** (`4.85R` / `-26.34R`) | `1.04 / 25.78%` |
| `MT3_T3_Union_FastS_GK` | `ORX3_Post15R_RailBreak_Ratchet` | `60.83R` (916) | 769 (`37.32%`) | `55.78R` (`8.22R` / `-5.12R`) | `52.39R / 3.4R` | 504 | **`47.83R`** (`37.79R` / `6.6R`) | `1.15 / 19.29%` |
| `MT3_T3_Union_FastS_GK` | `ORX4_OuterMA35_Ride` | `82.98R` (916) | 769 (`41.87%`) | `60.9R` (`13.34R` / `0.0R`) | `55.13R / 5.76R` | 504 | **`41.23R`** (`31.19R` / `0.0R`) | `1.13 / 21.53%` |
| `MT3_T3_Union_FastS_GK` | `ORX5_OrbitUpgrade_Hold` | `63.87R` (916) | 760 (`40.92%`) | `45.64R` (`-1.92R` / `-15.26R`) | `24.54R / 21.1R` | 494 | **`17.49R`** (`7.45R` / `-23.74R`) | `1.05 / 19.59%` |
| `MT3_T3_Union_FastS_GK` | `ORX6_OrbitHold_PuffV1_Baton` | `106.43R` (916) | 760 (`41.05%`) | `86.65R` (`39.09R` / `25.75R`) | `45.59R / 41.06R` | 494 | **`45.26R`** (`35.22R` / `4.03R`) | `1.14 / 20.1%` |
| `MT3_T3_Union_FastS_GK` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | `109.34R` (916) | 760 (`41.18%`) | `91.47R` (`43.91R` / `30.57R`) | `54.84R / 36.63R` | 494 | **`38.69R`** (`28.65R` / `-2.54R`) | `1.12 / 19.12%` |
| `MT3_T3_Union_FastS_GK` | `ORX8_StepBE_EvolvedPuff_NoExemp` | `82.92R` (916) | 761 (`38.37%`) | `72.61R` (`25.05R` / `11.71R`) | `47.13R / 25.48R` | 495 | **`42.4R`** (`32.36R` / `1.17R`) | `1.14 / 19.43%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX0_StepBE_Base` | `64.52R` (1819) | 1512 (`31.81%`) | `24.97R` (`0.0R` / `-18.43R`) | `31.52R / -6.55R` | 906 | **`2.83R`** (`0.0R` / `-2.94R`) | `1.0 / 37.46%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX1_Wait3R_SD2_Ref` | `108.26R` (1819) | 1432 (`27.23%`) | `56.09R` (`31.12R` / `12.69R`) | `58.13R / -2.04R` | 736 | **`10.92R`** (`8.09R` / `5.15R`) | `1.02 / 32.82%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX3_Post15R_RailBreak_Ratchet` | `46.04R` (1819) | 1537 (`36.56%`) | `22.02R` (`-2.95R` / `-21.38R`) | `23.66R / -1.64R` | 944 | **`-26.29R`** (`-29.12R` / `-32.06R`) | `0.96 / 30.49%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX4_OuterMA35_Ride` | `82.61R` (1819) | 1535 (`40.33%`) | `43.4R` (`18.43R` / `0.0R`) | `32.21R / 11.19R` | 932 | **`5.77R`** (`2.94R` / `0.0R`) | `1.01 / 30.39%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX5_OrbitUpgrade_Hold` | `63.77R` (1819) | 1512 (`39.55%`) | `24.28R` (`-0.69R` / `-19.12R`) | `5.83R / 18.45R` | 908 | **`28.72R`** (`25.89R` / `22.95R`) | `1.05 / 37.9%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX6_OrbitHold_PuffV1_Baton` | `95.03R` (1819) | 1512 (`39.88%`) | `61.07R` (`36.1R` / `17.67R`) | `23.83R / 37.24R` | 908 | **`48.86R`** (`46.03R` / `43.09R`) | `1.08 / 35.78%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | `97.83R` (1819) | 1512 (`39.95%`) | `60.48R` (`35.51R` / `17.08R`) | `28.24R / 32.24R` | 908 | **`43.52R`** (`40.69R` / `37.75R`) | `1.07 / 36.15%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX8_StepBE_EvolvedPuff_NoExemp` | `62.97R` (1819) | 1514 (`37.25%`) | `35.67R` (`10.7R` / `-7.73R`) | `20.57R / 15.1R` | 926 | **`20.92R`** (`18.09R` / `15.15R`) | `1.03 / 36.75%` |

### Scope `Swing_60m_1d`
| Model | Exit Policy | Paired Raw `2t` (`N`) | `Indep` N (`WR%`) | `Indep` Sum `2t` (`ΔORX0` / `ΔORX4`) | `Indep` `H1 / H2` | `Cap8` N | `Cap8` Net `2t` (`ΔORX0` / `ΔORX4`) | `Cap8` `PF / MaxDD%` |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `MT3_T3_Union_FastS_GK` | `ORX0_StepBE_Base` | `88.77R` (352) | 287 (`36.59%`) | `80.33R` (`0.0R` / `14.82R`) | `51.29R / 29.05R` | 199 | **`70.85R`** (`0.0R` / `11.65R`) | `1.61 / 8.75%` |
| `MT3_T3_Union_FastS_GK` | `ORX1_Wait3R_SD2_Ref` | `101.45R` (352) | 268 (`33.58%`) | `88.04R` (`7.71R` / `22.53R`) | `58.72R / 29.33R` | 176 | **`70.61R`** (`-0.24R` / `11.41R`) | `1.58 / 8.88%` |
| `MT3_T3_Union_FastS_GK` | `ORX3_Post15R_RailBreak_Ratchet` | `63.98R` (352) | 290 (`40.0%`) | `55.93R` (`-24.4R` / `-9.58R`) | `42.8R / 13.12R` | 203 | **`60.35R`** (`-10.5R` / `1.15R`) | `1.53 / 7.89%` |
| `MT3_T3_Union_FastS_GK` | `ORX4_OuterMA35_Ride` | `81.86R` (352) | 290 (`44.48%`) | `65.51R` (`-14.82R` / `0.0R`) | `52.83R / 12.68R` | 204 | **`59.2R`** (`-11.65R` / `0.0R`) | `1.51 / 8.36%` |
| `MT3_T3_Union_FastS_GK` | `ORX5_OrbitUpgrade_Hold` | `74.58R` (352) | 288 (`43.75%`) | `64.87R` (`-15.46R` / `-0.64R`) | `40.91R / 23.96R` | 199 | **`63.37R`** (`-7.48R` / `4.17R`) | `1.55 / 9.89%` |
| `MT3_T3_Union_FastS_GK` | `ORX6_OrbitHold_PuffV1_Baton` | `103.71R` (352) | 288 (`43.75%`) | `92.29R` (`11.96R` / `26.78R`) | `47.95R / 44.34R` | 199 | **`80.8R`** (`9.95R` / `21.6R`) | `1.7 / 7.92%` |
| `MT3_T3_Union_FastS_GK` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | `100.11R` (352) | 288 (`43.75%`) | `87.15R` (`6.82R` / `21.64R`) | `51.25R / 35.9R` | 199 | **`73.09R`** (`2.24R` / `13.89R`) | `1.63 / 6.85%` |
| `MT3_T3_Union_FastS_GK` | `ORX8_StepBE_EvolvedPuff_NoExemp` | `85.6R` (352) | 288 (`40.97%`) | `76.7R` (`-3.63R` / `11.19R`) | `43.22R / 33.49R` | 200 | **`73.33R`** (`2.48R` / `14.13R`) | `1.67 / 6.65%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX0_StepBE_Base` | `142.65R` (709) | 587 (`35.09%`) | `101.77R` (`0.0R` / `27.9R`) | `64.56R / 37.21R` | 387 | **`71.01R`** (`0.0R` / `18.79R`) | `1.3 / 11.73%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX1_Wait3R_SD2_Ref` | `133.98R` (709) | 552 (`28.62%`) | `79.4R` (`-22.37R` / `5.53R`) | `55.84R / 23.57R` | 328 | **`47.01R`** (`-24.0R` / `-5.21R`) | `1.19 / 15.25%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX3_Post15R_RailBreak_Ratchet` | `98.98R` (709) | 594 (`38.72%`) | `69.05R` (`-32.72R` / `-4.82R`) | `49.7R / 19.36R` | 399 | **`39.43R`** (`-31.58R` / `-12.79R`) | `1.17 / 13.84%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX4_OuterMA35_Ride` | `109.56R` (709) | 592 (`42.06%`) | `73.87R` (`-27.9R` / `0.0R`) | `58.54R / 15.33R` | 396 | **`52.22R`** (`-18.79R` / `0.0R`) | `1.22 / 13.58%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX5_OrbitUpgrade_Hold` | `112.01R` (709) | 586 (`41.81%`) | `76.68R` (`-25.09R` / `2.81R`) | `52.2R / 24.48R` | 386 | **`70.43R`** (`-0.58R` / `18.21R`) | `1.3 / 11.61%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX6_OrbitHold_PuffV1_Baton` | `133.75R` (709) | 586 (`41.81%`) | `102.71R` (`0.94R` / `28.84R`) | `50.49R / 52.22R` | 386 | **`77.88R`** (`6.87R` / `25.66R`) | `1.33 / 11.08%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | `127.95R` (709) | 586 (`41.81%`) | `92.96R` (`-8.81R` / `19.09R`) | `50.91R / 42.05R` | 386 | **`68.44R`** (`-2.57R` / `16.22R`) | `1.29 / 10.48%` |
| `MT4_Stacked_T2T3_Union_FastS_GK` | `ORX8_StepBE_EvolvedPuff_NoExemp` | `112.69R` (709) | 588 (`38.95%`) | `77.38R` (`-24.39R` / `3.51R`) | `40.63R / 36.75R` | 391 | **`57.76R`** (`-13.25R` / `5.54R`) | `1.25 / 12.0%` |

## 4. Small_TF (`3m..15m`) High_SNR (`ATR >= 15t`) vs Low_SNR (`< 15t`) Exit Attribution (`MT4_Stacked`)
| Bucket | Exit Policy | `Indep` N | WR% | Avg `2t` | Sum `2t` (`D57`) | `H1 / H2` | `PF / MaxDD_R` |
|---|---|---:|---:|---:|---:|---:|---:|
| `HiSNR_ATR_ge_15t` | `ORX0_StepBE_Base` | 1049 | `32.41%` | `0.0573R` | `60.1R` (`64.63R`) | `8.4R / 51.7R` | `1.08 / 46.0R` |
| `HiSNR_ATR_ge_15t` | `ORX1_Wait3R_SD2_Ref` | 992 | `28.02%` | `0.0973R` | `96.56R` (`101.14R`) | `2.67R / 93.88R` | `1.12 / 39.1R` |
| `HiSNR_ATR_ge_15t` | `ORX3_Post15R_RailBreak_Ratchet` | 1067 | `37.11%` | `0.0504R` | `53.73R` (`57.98R`) | `-0.46R / 54.19R` | `1.08 / 48.06R` |
| `HiSNR_ATR_ge_15t` | `ORX4_OuterMA35_Ride` | 1066 | `40.99%` | `0.0547R` | `58.26R` (`62.64R`) | `-3.6R / 61.87R` | `1.08 / 48.01R` |
| `HiSNR_ATR_ge_15t` | `ORX5_OrbitUpgrade_Hold` | 1047 | `40.02%` | `0.0289R` | `30.28R` (`34.75R`) | `-2.67R / 32.95R` | `1.04 / 57.71R` |
| `HiSNR_ATR_ge_15t` | `ORX6_OrbitHold_PuffV1_Baton` | 1047 | `40.4%` | `0.0488R` | `51.08R` (`55.48R`) | `1.97R / 49.11R` | `1.07 / 48.13R` |
| `HiSNR_ATR_ge_15t` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 1047 | `40.4%` | `0.0591R` | `61.86R` (`66.27R`) | `1.43R / 60.44R` | `1.09 / 47.41R` |
| `HiSNR_ATR_ge_15t` | `ORX8_StepBE_EvolvedPuff_NoExemp` | 1051 | `37.68%` | `0.067R` | `70.46R` (`74.69R`) | `8.8R / 61.65R` | `1.1 / 37.61R` |
| `LoSNR_ATR_lt_15t` | `ORX0_StepBE_Base` | 1250 | `28.72%` | `-0.0513R` | `-64.09R` (`-2.6R`) | `-19.95R / -44.14R` | `0.93 / 110.46R` |
| `LoSNR_ATR_lt_15t` | `ORX1_Wait3R_SD2_Ref` | 1189 | `27.84%` | `-0.0481R` | `-57.24R` (`1.23R`) | `-1.05R / -56.18R` | `0.95 / 130.02R` |
| `LoSNR_ATR_lt_15t` | `ORX3_Post15R_RailBreak_Ratchet` | 1272 | `35.06%` | `-0.0724R` | `-92.05R` (`-29.3R`) | `-11.43R / -80.62R` | `0.9 / 132.04R` |
| `LoSNR_ATR_lt_15t` | `ORX4_OuterMA35_Ride` | 1272 | `38.29%` | `-0.0826R` | `-105.07R` (`-42.35R`) | `-12.9R / -92.17R` | `0.89 / 147.37R` |
| `LoSNR_ATR_lt_15t` | `ORX5_OrbitUpgrade_Hold` | 1255 | `37.77%` | `-0.0591R` | `-74.11R` (`-12.36R`) | `-15.61R / -58.5R` | `0.92 / 127.89R` |
| `LoSNR_ATR_lt_15t` | `ORX6_OrbitHold_PuffV1_Baton` | 1255 | `38.57%` | `-0.0545R` | `-68.46R` (`-6.77R`) | `-5.97R / -62.49R` | `0.93 / 123.79R` |
| `LoSNR_ATR_lt_15t` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 1255 | `38.8%` | `-0.0584R` | `-73.3R` (`-11.63R`) | `-8.85R / -64.45R` | `0.92 / 122.21R` |
| `LoSNR_ATR_lt_15t` | `ORX8_StepBE_EvolvedPuff_NoExemp` | 1256 | `36.94%` | `-0.0695R` | `-87.29R` (`-25.52R`) | `-9.91R / -77.38R` | `0.9 / 135.29R` |

## 5. Track II: Early_Trend `Evo2 Gold_Core` Upgrading into `20_35` Orbit — Paired Exit Diagnostic
| Subset | Exit Policy | Paired N | Paired Sum `2t` | `Indep` N (`WR%`) | `Indep` Sum `2t` | `Indep` `H1 / H2` | `PF / MaxDD_R` |
|---|---|---:|---:|---:|---:|---:|---:|
| `All_Gold_5m_1d` | `ORX1_Wait3R_SD2_Ref` | 1234 | **`499.04R`** | 1169 (`33.45%`) | `467.43R` | `164.68R / 302.75R` | `1.53 / 28.12R` |
| `All_Gold_5m_1d` | `ORX4_OuterMA35_Ride` | 1234 | **`420.85R`** | 1196 (`43.23%`) | `415.25R` | `158.29R / 256.96R` | `1.56 / 34.23R` |
| `All_Gold_5m_1d` | `ORX5_OrbitUpgrade_Hold` | 1234 | **`499.56R`** | 1195 (`43.35%`) | `480.29R` | `175.02R / 305.27R` | `1.64 / 24.55R` |
| `All_Gold_5m_1d` | `ORX6_OrbitHold_PuffV1_Baton` | 1234 | **`487.6R`** | 1195 (`44.1%`) | `467.92R` | `168.44R / 299.48R` | `1.62 / 22.39R` |
| `All_Gold_5m_1d` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 1234 | **`497.2R`** | 1195 (`44.1%`) | `475.07R` | `176.16R / 298.91R` | `1.63 / 22.38R` |
| `OrbitUpgraded_Gold_5m_1d` | `ORX1_Wait3R_SD2_Ref` | 1149 | **`589.8R`** | 1084 (`35.79%`) | `558.19R` | `194.37R / 363.82R` | `1.7 / 26.88R` |
| `OrbitUpgraded_Gold_5m_1d` | `ORX4_OuterMA35_Ride` | 1149 | **`513.21R`** | 1111 (`46.26%`) | `507.61R` | `188.48R / 319.13R` | `1.78 / 34.23R` |
| `OrbitUpgraded_Gold_5m_1d` | `ORX5_OrbitUpgrade_Hold` | 1149 | **`591.76R`** | 1110 (`46.4%`) | `572.49R` | `205.21R / 367.28R` | `1.87 / 20.59R` |
| `OrbitUpgraded_Gold_5m_1d` | `ORX6_OrbitHold_PuffV1_Baton` | 1149 | **`579.8R`** | 1110 (`47.21%`) | `560.12R` | `198.63R / 361.49R` | `1.85 / 18.82R` |
| `OrbitUpgraded_Gold_5m_1d` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 1149 | **`589.4R`** | 1110 (`47.21%`) | `567.27R` | `206.35R / 360.92R` | `1.86 / 22.38R` |

## 6. `D_72` Dedicated Sleeve (`M0 Cap=8` + `MidTrend Cap=3` at `0.5R`) & `D_79` `AU+AG` Shared `K=1`
| Key (`Scope|Model|Exit`) | Total N (`MT_N`) | Net `2t` (`D57`) | `ΔM0` `2t` | `H1 / H2` (`ΔH1 / ΔH2`) | `MaxDD%` (`Eq15%`) |
|---|---:|---:|---:|---:|---:|
| `Core_15m_1d|MT3_T3_Union_FastS_GK|ORX0_StepBE_Base` | 1945 (386) | **`358.77R`** (`391.24R`) | `-2.57R` | `135.12R / 223.64R` (`8.85R / -11.43R`) | `20.29%` (`70.38%`) |
| `Core_15m_1d|MT3_T3_Union_FastS_GK|ORX1_Wait3R_SD2_Ref` | 1836 (277) | **`356.84R`** (`388.14R`) | `-4.5R` | `141.73R / 215.11R` (`15.46R / -19.96R`) | `20.58%` (`69.04%`) |
| `Core_15m_1d|MT3_T3_Union_FastS_GK|ORX3_Post15R_RailBreak_Ratchet` | 1959 (400) | **`367.86R`** (`400.5R`) | `6.52R` | `139.68R / 228.18R` (`13.41R / -6.89R`) | `20.15%` (`72.69%`) |
| `Core_15m_1d|MT3_T3_Union_FastS_GK|ORX4_OuterMA35_Ride` | 1956 (397) | **`362.24R`** (`394.89R`) | `0.9R` | `136.82R / 225.42R` (`10.55R / -9.65R`) | `20.38%` (`70.77%`) |
| `Core_15m_1d|MT3_T3_Union_FastS_GK|ORX5_OrbitUpgrade_Hold` | 1949 (390) | **`359.22R`** (`391.76R`) | `-2.12R` | `130.26R / 228.96R` (`3.99R / -6.11R`) | `19.9%` (`71.88%`) |
| `Core_15m_1d|MT3_T3_Union_FastS_GK|ORX6_OrbitHold_PuffV1_Baton` | 1949 (390) | **`372.16R`** (`404.7R`) | `10.82R` | `135.85R / 236.31R` (`9.58R / 1.24R`) | `19.44%` (`76.23%`) |
| `Core_15m_1d|MT3_T3_Union_FastS_GK|ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 1949 (390) | **`367.64R`** (`400.17R`) | `6.3R` | `136.83R / 230.81R` (`10.56R / -4.26R`) | `19.75%` (`74.1%`) |
| `Core_15m_1d|MT3_T3_Union_FastS_GK|ORX8_StepBE_EvolvedPuff_NoExemp` | 1957 (398) | **`366.87R`** (`399.42R`) | `5.53R` | `140.7R / 226.17R` (`14.43R / -8.9R`) | `19.92%` (`73.32%`) |
| `Core_15m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX0_StepBE_Base` | 2067 (508) | **`339.35R`** (`373.34R`) | `-21.99R` | `117.6R / 221.75R` (`-8.67R / -13.32R`) | `24.65%` (`54.82%`) |
| `Core_15m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX1_Wait3R_SD2_Ref` | 1911 (352) | **`337.09R`** (`369.26R`) | `-24.25R` | `116.98R / 220.11R` (`-9.29R / -14.96R`) | `22.25%` (`60.31%`) |
| `Core_15m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX3_Post15R_RailBreak_Ratchet` | 2119 (560) | **`322.6R`** (`356.94R`) | `-38.74R` | `110.72R / 211.88R` (`-15.55R / -23.19R`) | `24.15%` (`53.17%`) |
| `Core_15m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX4_OuterMA35_Ride` | 2121 (562) | **`328.82R`** (`363.46R`) | `-32.52R` | `115.73R / 213.09R` (`-10.54R / -21.98R`) | `25.57%` (`51.2%`) |
| `Core_15m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX5_OrbitUpgrade_Hold` | 2094 (535) | **`350.92R`** (`385.34R`) | `-10.42R` | `118.73R / 232.2R` (`-7.54R / -2.87R`) | `23.08%` (`60.53%`) |
| `Core_15m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX6_OrbitHold_PuffV1_Baton` | 2094 (535) | **`361.55R`** (`395.97R`) | `0.21R` | `123.31R / 238.24R` (`-2.96R / 3.17R`) | `22.36%` (`64.37%`) |
| `Core_15m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 2094 (535) | **`358.94R`** (`393.36R`) | `-2.4R` | `123.66R / 235.28R` (`-2.61R / 0.21R`) | `22.67%` (`63.03%`) |
| `Core_15m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX8_StepBE_EvolvedPuff_NoExemp` | 2115 (556) | **`346.57R`** (`381.0R`) | `-14.77R` | `121.62R / 224.95R` (`-4.65R / -10.12R`) | `22.84%` (`60.41%`) |
| `Swing_60m_1d|MT3_T3_Union_FastS_GK|ORX0_StepBE_Base` | 1719 (160) | **`388.5R`** (`418.22R`) | `27.16R` | `148.91R / 239.58R` (`22.64R / 4.51R`) | `19.29%` (`80.17%`) |
| `Swing_60m_1d|MT3_T3_Union_FastS_GK|ORX1_Wait3R_SD2_Ref` | 1686 (127) | **`381.59R`** (`411.14R`) | `20.25R` | `148.18R / 233.42R` (`21.91R / -1.65R`) | `18.74%` (`81.07%`) |
| `Swing_60m_1d|MT3_T3_Union_FastS_GK|ORX3_Post15R_RailBreak_Ratchet` | 1726 (167) | **`378.6R`** (`408.38R`) | `17.26R` | `147.18R / 231.43R` (`20.91R / -3.64R`) | `19.29%` (`78.13%`) |
| `Swing_60m_1d|MT3_T3_Union_FastS_GK|ORX4_OuterMA35_Ride` | 1724 (165) | **`379.25R`** (`409.01R`) | `17.91R` | `146.2R / 233.05R` (`19.93R / -2.02R`) | `19.03%` (`79.36%`) |
| `Swing_60m_1d|MT3_T3_Union_FastS_GK|ORX5_OrbitUpgrade_Hold` | 1719 (160) | **`383.21R`** (`412.93R`) | `21.87R` | `145.84R / 237.36R` (`19.57R / 2.29R`) | `18.1%` (`84.3%`) |
| `Swing_60m_1d|MT3_T3_Union_FastS_GK|ORX6_OrbitHold_PuffV1_Baton` | 1719 (160) | **`392.1R`** (`421.82R`) | `30.76R` | `148.34R / 243.76R` (`22.07R / 8.69R`) | `17.69%` (`88.25%`) |
| `Swing_60m_1d|MT3_T3_Union_FastS_GK|ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 1719 (160) | **`387.99R`** (`417.72R`) | `26.65R` | `148.86R / 239.14R` (`22.59R / 4.07R`) | `18.25%` (`84.62%`) |
| `Swing_60m_1d|MT3_T3_Union_FastS_GK|ORX8_StepBE_EvolvedPuff_NoExemp` | 1721 (162) | **`388.4R`** (`418.13R`) | `27.06R` | `149.56R / 238.85R` (`23.29R / 3.78R`) | `18.63%` (`83.01%`) |
| `Swing_60m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX0_StepBE_Base` | 1811 (252) | **`370.34R`** (`400.78R`) | `9.0R` | `136.89R / 233.45R` (`10.62R / -1.62R`) | `17.94%` (`82.16%`) |
| `Swing_60m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX1_Wait3R_SD2_Ref` | 1740 (181) | **`363.65R`** (`393.56R`) | `2.31R` | `137.0R / 226.65R` (`10.73R / -8.42R`) | `19.0%` (`76.19%`) |
| `Swing_60m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX3_Post15R_RailBreak_Ratchet` | 1827 (268) | **`355.75R`** (`386.29R`) | `-5.59R` | `131.04R / 224.7R` (`4.77R / -10.37R`) | `19.3%` (`73.37%`) |
| `Swing_60m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX4_OuterMA35_Ride` | 1825 (266) | **`364.94R`** (`395.43R`) | `3.6R` | `136.72R / 228.22R` (`10.45R / -6.85R`) | `18.04%` (`80.52%`) |
| `Swing_60m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX5_OrbitUpgrade_Hold` | 1823 (264) | **`371.62R`** (`402.12R`) | `10.28R` | `138.37R / 233.25R` (`12.1R / -1.82R`) | `16.33%` (`90.57%`) |
| `Swing_60m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX6_OrbitHold_PuffV1_Baton` | 1823 (264) | **`375.17R`** (`405.68R`) | `13.83R` | `135.76R / 239.41R` (`9.49R / 4.34R`) | `16.86%` (`88.58%`) |
| `Swing_60m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 1823 (264) | **`369.5R`** (`400.0R`) | `8.16R` | `134.4R / 235.09R` (`8.13R / 0.02R`) | `17.43%` (`84.41%`) |
| `Swing_60m_1d|MT4_Stacked_T2T3_Union_FastS_GK|ORX8_StepBE_EvolvedPuff_NoExemp` | 1833 (274) | **`371.52R`** (`402.08R`) | `10.18R` | `138.46R / 233.06R` (`12.19R / -2.01R`) | `17.25%` (`85.77%`) |

### `D_79` Separate `AU+AG` Shared `K=1` (`MT4_Stacked`)
| Key | N | WR% | Avg `2t` | Sum `2t` (`D57`) | `PF / MaxDD_R` |
|---|---:|---:|---:|---:|---:|
| `Core_15m_1d|MT4|ORX0_StepBE_Base` | 125 | `40.8%` | `0.5984R` | `74.8R` (`75.36R`) | `2.08 / 8.34R` |
| `Core_15m_1d|MT4|ORX4_OuterMA35_Ride` | 126 | `45.24%` | `0.499R` | `62.87R` (`63.45R`) | `1.91 / 8.34R` |
| `Core_15m_1d|MT4|ORX5_OrbitUpgrade_Hold` | 126 | `44.44%` | `0.584R` | `73.59R` (`74.17R`) | `2.06 / 9.92R` |
| `Core_15m_1d|MT4|ORX6_OrbitHold_PuffV1_Baton` | 126 | `46.83%` | `0.6233R` | `78.54R` (`79.12R`) | `2.14 / 9.61R` |
| `Core_15m_1d|MT4|ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 126 | `46.83%` | `0.7231R` | `91.11R` (`91.69R`) | `2.32 / 8.6R` |
| `Swing_60m_1d|MT4|ORX0_StepBE_Base` | 53 | `39.62%` | `0.1398R` | `7.41R` (`7.63R`) | `1.22 / 8.58R` |
| `Swing_60m_1d|MT4|ORX4_OuterMA35_Ride` | 52 | `44.23%` | `0.2036R` | `10.59R` (`10.8R`) | `1.33 / 8.58R` |
| `Swing_60m_1d|MT4|ORX5_OrbitUpgrade_Hold` | 52 | `42.31%` | `0.1438R` | `7.48R` (`7.69R`) | `1.23 / 8.9R` |
| `Swing_60m_1d|MT4|ORX6_OrbitHold_PuffV1_Baton` | 52 | `42.31%` | `0.1364R` | `7.09R` (`7.3R`) | `1.22 / 8.85R` |
| `Swing_60m_1d|MT4|ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 52 | `42.31%` | `0.1524R` | `7.93R` (`8.14R`) | `1.24 / 8.85R` |
