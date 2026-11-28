# Run 250 Report: Modular 4_Lamp `ma_cascade_v2` Unpruned vs Pure Route × `ORX6` Gate 3 Account Sandbox (`Design_2025_2026 ONLY`)

## 1. Executive Verdicts & P0 Integrity
- **Data Window**: `2025-01-01T00:00:00+08:00 .. 2026-11-20T02:00:00+08:00` (`15` standard Tianqin index contracts + `2` precious `au/ag` `D_79` ledger, `total_bars_9tf = 754603`, `Val_Look = 0`, `MT4_Look = 0`, runtime `354.22s`).
- **Pre_Registered Verdicts**: **`H_G3_1_Pure_Beats_Unpruned = PASS`** (`3` scopes) · **`H_G3_2_CascadeV2_Beats_Static_And_V1 = PASS`** (`1` scopes) · **`H_G3_3_Positive_SameGate_And_Uncond_Random = FAIL`** (`0` scopes) · **`H_G3_4_Account_Portfolio_Increment = FAIL`** (`0` configs).
- **P0 & Frozen SHA12**: `p0_all_pass = True`, `frozen_count = 21`, `core_v1 = 17`, `module_and_strategy_tests = 14`, `big_ma_modules_loaded = 0`.
  - `scurve_evolved_v2`: `9ce5cabe2cfb`
  - `scurve_tier_routed_exit_v1`: `08d62ae63ccb`
  - `two_bar_k`: `9b218bded52a`
  - `ma355060_orbit_fsm_v1`: `708f2861224b`
  - `ma5060_dynamic_support_v1`: `6a3363af0b38`
  - `twin_ma_floor_fsm_v1`: `e13ee9b030d4`
  - `ma2035_orbit_v1`: `5c18a08749e4`
  - `ma2035_orbit_v2`: `05f141327a60`
  - `midtrend_fast_s_v1`: `4931fa2e463d`
  - `orbit_rail_exit_v1`: `46bd8a8ca167`
  - `orbit_rail_exit_v2`: `f21eb492e5d7`
  - `ma_puff_shrink_fsm_v1`: `94bc5cd59cef`
  - `scurve_evo2_full_routed_5m_1d_v1`: `8ee37272c799`
  - `scurve_evo2_full_routed_5m_1d_v2`: `d74e0f7b076a`
  - `midtrend_orbit_stack_s_v1`: `153562a91ad1`
  - `ma_cascade_v1`: `bffe6d3a7372`
  - `box_ma_comp_v1`: `e384237d99e4`
  - `staircase_comb_v1`: `c96902e11b93`
  - `wave1_deduction_v1`: `7d514911f451`
  - `ma60120_bridge_v1`: `b574812eef07`
  - `ma_cascade_v2`: `399916ce4957`
  - `midtrend_cascade_v2_orx6_v1`: `001ef52bffaf`
  - `run250_script`: `c023490feaa4`
- **Exact `0.00R` Frozen Baseline Reconciliation**: `M0_Evo2_V2_Base` `SplitBook_ShK1_Cap8 = 361.34R` (`D57 = 389.92R`, `H1 = 126.27R / H2 = 235.07R`, `MaxDD = 18.02%`, `IndepTF = 708.97R`, `2234t`).
- **Exact `0.00R` Run 247 Static `MT3_T3 + ORX6` Reconciliation**: `Swing Indep = 92.29R`, `Swing Cap8 = 80.8R`, `M0 + Cap3 (0.5R) = 392.1R` (`MaxDD = 17.69%`, `Eq15 = 88.25%`).

## 2. Sample End_to_End Benchmark Check (`7` Evolution/Genesis Anchors + `13` `STR_V2_0015` Orbit Samples)
- **`13` `STR_V2_0015` Positive Sample Coverage**: `v2_pure_hit_count = 13` / `13`.

| Anchor | Sym TF | `Static_MT3_T3` (`1st` `ORX6`) | `V2_Full_Unpruned` (`1st` `ORX6`) | `V2_Pure_GoldenRoute` (`1st` `ORX6`) |
|---|---|---:|---:|---:|
| `LC_15m_Wave1` | `KQ_i@GFEX_lc 15m` | `NONE` (`0.0R`) | `NONE` (`0.0R`) | **`NONE`** (**`0.0R`**) |
| `LC_s60m_Upgrade` | `KQ_i@GFEX_lc s60m` | `NONE` (`0.0R`) | `2025-10-27 09:00` (`-0.14R`) | **`2025-10-27 09:00`** (**`-0.14R`**) |
| `SN_P_3m_Wave1` | `SHFE_sn2612P350000 3m` | `NONE` (`0.0R`) | `2026-11-06 00:03` (`-1.0R`) | **`2026-11-06 00:03`** (**`-1.0R`**) |
| `SN_P_1m_Wave1` | `SHFE_sn2612P350000 1m` | `2026-11-05 23:19` (`3.86R`) | `2026-11-05 22:51` (`16.36R`) | **`2026-11-05 23:09`** (**`7.83R`**) |
| `MO_C_3m_Stair` | `CFFEX_MO2612_C_6000 3m` | `NONE` (`0.0R`) | `2026-11-27 11:00` (`19.0R`) | **`NONE`** (**`0.0R`**) |
| `MO_C_1m_Squat` | `CFFEX_MO2612_C_6000 1m` | `NONE` (`0.0R`) | `2026-11-27 11:09` (`12.07R`) | **`NONE`** (**`0.0R`**) |
| `SSE_1m_ArcFlip` | `SSE_000852 1m` | `2026-11-27 13:40` (`0.09R`) | `2026-11-27 10:06` (`3.48R`) | **`NONE`** (**`0.0R`**) |

## 3. Disjoint Per_State Real `ORX6` vs `ORX0_StepBE` Trade Attribution (Cross_Kernel Check)
### State Attribution `All_8TF_5m_1d` (`IndepTF K=1`)
| State Bucket | `ORX6` N (`WR%`) | `ORX6` Avg `2t` | `ORX6` Sum `2t` (`D57` / `1t`) | `ORX6` `H1 / H2` | `ORX6` `Big>=5R / Band / Loss` | `Opp_ORX6` `2t` | `ORX0_StepBE` Sum `2t` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `S_PreOrbit_CSV2_2` | 581 (`41.82%`) | `-0.0304R` | **`-17.68R`** (`-4.71R` / `2.2R`) | `-18.64R / 0.96R` | `68.37R / 279.76R / -365.81R` | `-64.08R` | `-11.35R` |
| `S_Early_T1_CSV2_3` | 957 (`42.42%`) | `0.1041R` | **`99.64R`** (`120.58R` / `132.15R`) | `-7.46R / 107.1R` | `165.73R / 529.8R / -595.88R` | `-158.18R` | `126.38R` |
| `S_Unbridged_T2_Only` | 349 (`39.54%`) | `0.1406R` | **`49.06R`** (`57.63R` / `62.04R`) | `-27.08R / 76.15R` | `82.22R / 191.54R / -224.69R` | `-29.54R` | `38.41R` |
| `S_Bridge_T25_60120` | 953 (`40.5%`) | `-0.0113R` | **`-10.76R`** (`12.53R` / `25.11R`) | `22.53R / -33.29R` | `132.62R / 494.22R / -637.59R` | `-111.99R` | `56.32R` |
| `S_Grand_T3_120168` | 1183 (`41.0%`) | `0.0607R` | **`71.83R`** (`99.71R` / `115.07R`) | `52.64R / 19.19R` | `203.36R / 660.52R / -792.05R` | `-210.57R` | `18.1R` |
| `S_Squat_CS6` | 377 (`38.46%`) | `-0.015R` | **`-5.66R`** (`4.03R` / `8.78R`) | `-7.67R / 2.01R` | `72.09R / 179.41R / -257.16R` | `-15.99R` | `-19.13R` |
| `S_Late_Exhaust_Vetoed` | 329 (`36.47%`) | `-0.0861R` | **`-28.33R`** (`-20.23R` / `-16.06R`) | `-19.03R / -9.3R` | `44.31R / 178.68R / -251.31R` | `-53.84R` | `-27.92R` |
| `S_Rejected_Raw_T1` | 487 (`39.63%`) | `-0.0056R` | **`-2.75R`** (`10.67R` / `17.57R`) | `26.05R / -28.8R` | `65.2R / 253.45R / -321.4R` | `-78.93R` | `-17.93R` |

### State Attribution `Core_15m_1d` (`IndepTF K=1`)
| State Bucket | `ORX6` N (`WR%`) | `ORX6` Avg `2t` | `ORX6` Sum `2t` (`D57` / `1t`) | `ORX6` `H1 / H2` | `ORX6` `Big>=5R / Band / Loss` | `Opp_ORX6` `2t` | `ORX0_StepBE` Sum `2t` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `S_PreOrbit_CSV2_2` | 328 (`43.9%`) | `0.0126R` | **`4.15R`** (`9.78R` / `12.71R`) | `-11.05R / 15.2R` | `26.99R / 173.63R / -196.47R` | `-45.89R` | `1.1R` |
| `S_Early_T1_CSV2_3` | 544 (`42.46%`) | `0.0501R` | **`27.28R`** (`37.39R` / `42.46R`) | `-4.19R / 31.47R` | `71.19R / 289.54R / -333.44R` | `-84.06R` | `46.9R` |
| `S_Unbridged_T2_Only` | 204 (`35.78%`) | `0.0217R` | **`4.43R`** (`8.8R` / `10.72R`) | `-25.66R / 30.1R` | `34.55R / 109.16R / -139.28R` | `3.52R` | `-2.82R` |
| `S_Bridge_T25_60120` | 526 (`40.3%`) | `-0.034R` | **`-17.89R`** (`-7.1R` / `-1.94R`) | `16.6R / -34.49R` | `57.84R / 265.16R / -340.88R` | `-63.7R` | `-1.42R` |
| `S_Grand_T3_120168` | 662 (`42.75%`) | `0.1583R` | **`104.76R`** (`116.9R` / `123.41R`) | `56.82R / 47.94R` | `145.5R / 377.4R / -418.14R` | `-141.6R` | `66.36R` |
| `S_Squat_CS6` | 218 (`36.24%`) | `-0.0446R` | **`-9.71R`** (`-4.78R` / `-2.39R`) | `-12.52R / 2.8R` | `41.13R / 100.12R / -150.96R` | `-7.63R` | `-23.09R` |
| `S_Late_Exhaust_Vetoed` | 188 (`34.57%`) | `-0.099R` | **`-18.61R`** (`-14.89R` / `-13.01R`) | `-18.82R / 0.21R` | `14.48R / 102.43R / -135.52R` | `-30.99R` | `-23.97R` |
| `S_Rejected_Raw_T1` | 273 (`40.66%`) | `0.1158R` | **`31.61R`** (`37.67R` / `40.62R`) | `32.12R / -0.51R` | `57.51R / 150.0R / -175.9R` | `-50.5R` | `19.33R` |

### State Attribution `Swing_60m_1d` (`IndepTF K=1`)
| State Bucket | `ORX6` N (`WR%`) | `ORX6` Avg `2t` | `ORX6` Sum `2t` (`D57` / `1t`) | `ORX6` `H1 / H2` | `ORX6` `Big>=5R / Band / Loss` | `Opp_ORX6` `2t` | `ORX0_StepBE` Sum `2t` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `S_PreOrbit_CSV2_2` | 116 (`42.24%`) | `-0.1184R` | **`-13.73R`** (`-12.35R` / `-11.78R`) | `-22.87R / 9.14R` | `13.08R / 42.91R / -69.72R` | `-12.23R` | `-14.08R` |
| `S_Early_T1_CSV2_3` | 202 (`41.58%`) | `0.0135R` | **`2.72R`** (`5.53R` / `6.68R`) | `-2.07R / 4.79R` | `21.41R / 103.08R / -121.76R` | `-18.39R` | `1.55R` |
| `S_Unbridged_T2_Only` | 90 (`32.22%`) | `-0.0855R` | **`-7.7R`** (`-6.26R` / `-5.65R`) | `-12.77R / 5.07R` | `14.75R / 40.89R / -63.34R` | `-1.09R` | `-12.94R` |
| `S_Bridge_T25_60120` | 194 (`42.78%`) | `0.0698R` | **`13.54R`** (`16.0R` / `17.23R`) | `12.84R / 0.71R` | `28.69R / 102.47R / -117.62R` | `-14.07R` | `35.26R` |
| `S_Grand_T3_120168` | 250 (`45.6%`) | `0.3773R` | **`94.34R`** (`97.4R` / `99.06R`) | `46.41R / 47.93R` | `87.51R / 147.99R / -141.17R` | `-70.94R` | `79.46R` |
| `S_Squat_CS6` | 69 (`39.13%`) | `0.2898R` | **`19.99R`** (`20.77R` / `21.19R`) | `19.04R / 0.95R` | `21.95R / 42.85R / -44.8R` | `0.15R` | `15.22R` |
| `S_Late_Exhaust_Vetoed` | 75 (`41.33%`) | `0.0717R` | **`5.38R`** (`6.34R` / `6.9R`) | `5.26R / 0.11R` | `5.36R / 46.05R / -46.04R` | `-6.19R` | `0.39R` |
| `S_Rejected_Raw_T1` | 94 (`44.68%`) | `0.2927R` | **`27.51R`** (`28.71R` / `29.23R`) | `27.88R / -0.37R` | `26.29R / 55.8R / -54.58R` | `-17.07R` | `22.85R` |

## 4. Option B Head_to_Head: `9` Models (`Unpruned` vs `Pure` vs `Static` vs `CascV1`) × Primary Exit `ORX6_OrbitHold_PuffV1_Baton`
### Scope `All_8TF_5m_1d` (`ORX6_OrbitHold_PuffV1_Baton`)
| Model | `Indep` N (`WR%`) | `Indep` Avg `2t` | `Indep` Sum `2t` (`ΔMT3` / `ΔUnp`) | `Indep` `H1 / H2` | `Opp` `2t` | `Cap8` N | `Cap8` Net `2t` (`ΔMT3` / `ΔUnp`) | `Cap8` `PF / MaxDD% / Eq15%` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `M_Ref1_Static_MT3_T3` | 1360 (`39.93%`) | `0.034R` | `46.29R` (`0.0R` / `-112.15R`) | `42.88R / 3.41R` | `-250.64R` | 847 | **`34.58R`** (`0.0R` / `46.39R`) | `1.06 / 21.94% / 6.28%` |
| `M_Ref2_Static_MT4_Stacked` | 2681 (`39.76%`) | `0.021R` | `56.34R` (`10.05R` / `-102.1R`) | `19.11R / 37.23R` | `-383.06R` | 1518 | **`6.05R`** (`-28.53R` / `17.86R`) | `1.01 / 38.7% / 0.62%` |
| `M_Ref3_CascV1_F2_Routed` | 3461 (`40.71%`) | `0.0474R` | `164.12R` (`117.83R` / `5.68R`) | `50.78R / 113.34R` | `-511.79R` | 1787 | **`57.75R`** (`23.17R` / `69.56R`) | `1.05 / 35.2% / 6.53%` |
| `M_B1_V2_Full_Unpruned` | 4029 (`40.95%`) | `0.0393R` | `158.44R` (`112.15R` / `0.0R`) | `7.84R / 150.61R` | `-571.61R` | 2017 | **`-11.81R`** (`-46.39R` / `0.0R`) | `0.99 / 48.22% / -0.98%` |
| `M_B2_V2_Routed_KeepPreAndT2` | 3772 (`41.2%`) | `0.0509R` | `191.94R` (`145.65R` / `33.5R`) | `34.19R / 157.75R` | `-556.46R` | 1920 | **`21.33R`** (`-13.25R` / `33.14R`) | `1.02 / 40.18% / 2.11%` |
| `M_Abl1_V2_NoPreOrbit_KeepT2` | 3296 (`40.9%`) | `0.0554R` | `182.48R` (`136.19R` / `24.04R`) | `45.02R / 137.47R` | `-495.03R` | 1746 | **`77.02R`** (`42.44R` / `88.83R`) | `1.07 / 34.66% / 8.85%` |
| `M_Pure1_V2_GoldenRoute` | 2999 (`41.28%`) | `0.0585R` | `175.35R` (`129.06R` / `16.91R`) | `81.43R / 93.92R` | `-489.8R` | 1664 | **`149.66R`** (`115.08R` / `161.47R`) | `1.14 / 30.63% / 19.45%` |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | 2025 (`41.68%`) | `0.0813R` | `164.68R` (`118.39R` / `6.24R`) | `66.72R / 97.95R` | `-318.8R` | 1181 | **`140.74R`** (`106.16R` / `152.55R`) | `1.19 / 18.37% / 30.5%` |
| `M_Pure3_V2_MidBridge_T25_T3_CS6` | 2157 (`40.89%`) | `0.0389R` | `83.85R` (`37.56R` / `-74.59R`) | `87.44R / -3.59R` | `-325.91R` | 1313 | **`89.32R`** (`54.74R` / `101.13R`) | `1.1 / 44.97% / 7.91%` |

### Scope `Core_15m_1d` (`ORX6_OrbitHold_PuffV1_Baton`)
| Model | `Indep` N (`WR%`) | `Indep` Avg `2t` | `Indep` Sum `2t` (`ΔMT3` / `ΔUnp`) | `Indep` `H1 / H2` | `Opp` `2t` | `Cap8` N | `Cap8` Net `2t` (`ΔMT3` / `ΔUnp`) | `Cap8` `PF / MaxDD% / Eq15%` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `M_Ref1_Static_MT3_T3` | 760 (`41.05%`) | `0.114R` | `86.65R` (`0.0R` / `-7.25R`) | `45.59R / 41.06R` | `-162.65R` | 494 | **`45.26R`** (`0.0R` / `35.59R`) | `1.14 / 20.1% / 8.97%` |
| `M_Ref2_Static_MT4_Stacked` | 1512 (`39.88%`) | `0.0404R` | `61.07R` (`-25.58R` / `-32.83R`) | `23.83R / 37.24R` | `-225.01R` | 908 | **`48.86R`** (`3.6R` / `39.19R`) | `1.08 / 35.78% / 5.44%` |
| `M_Ref3_CascV1_F2_Routed` | 1970 (`41.07%`) | `0.0643R` | `126.71R` (`40.06R` / `32.81R`) | `57.32R / 69.39R` | `-280.67R` | 1122 | **`13.61R`** (`-31.65R` / `3.94R`) | `1.02 / 32.0% / 1.69%` |
| `M_B1_V2_Full_Unpruned` | 2270 (`41.06%`) | `0.0414R` | `93.9R` (`7.25R` / `0.0R`) | `6.75R / 87.15R` | `-307.76R` | 1264 | **`9.67R`** (`-35.59R` / `0.0R`) | `1.01 / 44.09% / 0.87%` |
| `M_B2_V2_Routed_KeepPreAndT2` | 2150 (`41.53%`) | `0.0613R` | `131.85R` (`45.2R` / `37.95R`) | `36.48R / 95.37R` | `-306.4R` | 1195 | **`25.61R`** (`-19.65R` / `15.94R`) | `1.03 / 40.96% / 2.49%` |
| `M_Abl1_V2_NoPreOrbit_KeepT2` | 1879 (`41.09%`) | `0.0632R` | `118.84R` (`32.19R` / `24.94R`) | `45.06R / 73.77R` | `-265.57R` | 1078 | **`25.4R`** (`-19.86R` / `15.73R`) | `1.04 / 34.15% / 2.96%` |
| `M_Pure1_V2_GoldenRoute` | 1697 (`41.96%`) | `0.0823R` | `139.65R` (`53.0R` / `45.75R`) | `78.73R / 60.92R` | `-276.33R` | 1016 | **`66.64R`** (`21.38R` / `56.97R`) | `1.1 / 26.56% / 9.99%` |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | 1412 (`42.0%`) | `0.1012R` | `142.83R` (`56.18R` / `48.93R`) | `69.62R / 73.22R` | `-228.66R` | 853 | **`76.84R`** (`31.58R` / `67.17R`) | `1.14 / 21.39% / 14.3%` |
| `M_Pure3_V2_MidBridge_T25_T3_CS6` | 1224 (`41.75%`) | `0.0845R` | `103.39R` (`16.74R` / `9.49R`) | `85.69R / 17.69R` | `-203.72R` | 775 | **`60.68R`** (`15.42R` / `51.01R`) | `1.12 / 26.03% / 9.28%` |

### Scope `Swing_60m_1d` (`ORX6_OrbitHold_PuffV1_Baton`)
| Model | `Indep` N (`WR%`) | `Indep` Avg `2t` | `Indep` Sum `2t` (`ΔMT3` / `ΔUnp`) | `Indep` `H1 / H2` | `Opp` `2t` | `Cap8` N | `Cap8` Net `2t` (`ΔMT3` / `ΔUnp`) | `Cap8` `PF / MaxDD% / Eq15%` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `M_Ref1_Static_MT3_T3` | 288 (`43.75%`) | `0.3205R` | `92.29R` (`0.0R` / `3.95R`) | `47.95R / 44.34R` | `-79.13R` | 199 | **`80.8R`** (`0.0R` / `35.45R`) | `1.7 / 7.92% / 40.61%` |
| `M_Ref2_Static_MT4_Stacked` | 586 (`41.81%`) | `0.1753R` | `102.71R` (`10.42R` / `14.37R`) | `50.49R / 52.22R` | `-92.11R` | 386 | **`77.88R`** (`-2.92R` / `32.53R`) | `1.33 / 11.08% / 27.99%` |
| `M_Ref3_CascV1_F2_Routed` | 783 (`42.27%`) | `0.1521R` | `119.11R` (`26.82R` / `30.77R`) | `51.13R / 67.97R` | `-108.69R` | 496 | **`50.84R`** (`-29.96R` / `5.49R`) | `1.17 / 19.02% / 10.64%` |
| `M_B1_V2_Full_Unpruned` | 852 (`41.31%`) | `0.1037R` | `88.34R` (`-3.95R` / `0.0R`) | `23.17R / 65.17R` | `-103.93R` | 520 | **`45.35R`** (`-35.45R` / `0.0R`) | `1.14 / 19.26% / 9.37%` |
| `M_B2_V2_Routed_KeepPreAndT2` | 852 (`41.31%`) | `0.1037R` | `88.34R` (`-3.95R` / `0.0R`) | `23.17R / 65.17R` | `-103.93R` | 520 | **`45.35R`** (`-35.45R` / `0.0R`) | `1.14 / 19.26% / 9.37%` |
| `M_Abl1_V2_NoPreOrbit_KeepT2` | 756 (`41.27%`) | `0.1301R` | `98.39R` (`6.1R` / `10.05R`) | `41.43R / 56.96R` | `-96.85R` | 483 | **`54.9R`** (`-25.9R` / `9.55R`) | `1.18 / 21.76% / 10.04%` |
| `M_Pure1_V2_GoldenRoute` | 673 (`42.79%`) | `0.1747R` | `117.59R` (`25.3R` / `29.25R`) | `57.04R / 60.55R` | `-97.85R` | 446 | **`88.12R`** (`7.32R` / `42.77R`) | `1.33 / 13.16% / 26.66%` |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | 673 (`42.79%`) | `0.1747R` | `117.59R` (`25.3R` / `29.25R`) | `57.04R / 60.55R` | `-97.85R` | 446 | **`88.12R`** (`7.32R` / `42.77R`) | `1.33 / 13.16% / 26.66%` |
| `M_Pure3_V2_MidBridge_T25_T3_CS6` | 495 (`43.84%`) | `0.2395R` | `118.57R` (`26.28R` / `30.23R`) | `64.65R / 53.92R` | `-83.54R` | 331 | **`97.28R`** (`16.48R` / `51.93R`) | `1.5 / 8.43% / 45.94%` |

## 5. Cross_Exit Matrix (`ORX0_StepBE`, `ORX1_Wait3R`, `ORX4_MA35`, `ORX6_PuffV1`, `ORX7_LiveDiv`)
### Exit Comparison `Core_15m_1d`
| Model | Exit Policy | `Indep` N | `Indep` Sum `2t` (`D57`) | `Cap8` N | `Cap8` Net `2t` (`PF / MaxDD%`) |
|---|---|---:|---:|---:|---:|
| `M_Ref1_Static_MT3_T3` | `ORX0_StepBE_Base` | 759 | `47.56R` (`61.98R`) | 490 | **`10.04R`** (`1.03 / 25.28%`) |
| `M_Ref1_Static_MT3_T3` | `ORX1_Wait3R_SD2_Ref` | 713 | `65.57R` (`78.99R`) | 429 | **`14.89R`** (`1.04 / 25.78%`) |
| `M_Ref1_Static_MT3_T3` | `ORX4_OuterMA35_Ride` | 769 | `60.9R` (`75.43R`) | 504 | **`41.23R`** (`1.13 / 21.53%`) |
| `M_Ref1_Static_MT3_T3` | `ORX6_OrbitHold_PuffV1_Baton` | 760 | `86.65R` (`101.01R`) | 494 | **`45.26R`** (`1.14 / 20.1%`) |
| `M_Ref1_Static_MT3_T3` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 760 | `91.47R` (`105.84R`) | 494 | **`38.69R`** (`1.12 / 19.12%`) |
| `M_B1_V2_Full_Unpruned` | `ORX0_StepBE_Base` | 2261 | `75.94R` (`119.67R`) | 1187 | **`-5.03R`** (`0.99 / 40.93%`) |
| `M_B1_V2_Full_Unpruned` | `ORX1_Wait3R_SD2_Ref` | 2111 | `146.64R` (`187.18R`) | 833 | **`91.93R`** (`1.14 / 31.19%`) |
| `M_B1_V2_Full_Unpruned` | `ORX4_OuterMA35_Ride` | 2311 | `62.48R` (`107.14R`) | 1292 | **`12.56R`** (`1.02 / 47.04%`) |
| `M_B1_V2_Full_Unpruned` | `ORX6_OrbitHold_PuffV1_Baton` | 2270 | `93.9R` (`137.75R`) | 1264 | **`9.67R`** (`1.01 / 44.09%`) |
| `M_B1_V2_Full_Unpruned` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 2270 | `81.92R` (`125.77R`) | 1264 | **`10.29R`** (`1.01 / 47.27%`) |
| `M_Pure1_V2_GoldenRoute` | `ORX0_StepBE_Base` | 1693 | `116.17R` (`148.13R`) | 987 | **`59.84R`** (`1.09 / 41.46%`) |
| `M_Pure1_V2_GoldenRoute` | `ORX1_Wait3R_SD2_Ref` | 1602 | `196.89R` (`227.3R`) | 758 | **`134.67R`** (`1.23 / 25.81%`) |
| `M_Pure1_V2_GoldenRoute` | `ORX4_OuterMA35_Ride` | 1725 | `127.8R` (`160.4R`) | 1054 | **`61.25R`** (`1.09 / 29.07%`) |
| `M_Pure1_V2_GoldenRoute` | `ORX6_OrbitHold_PuffV1_Baton` | 1697 | `139.65R` (`171.63R`) | 1016 | **`66.64R`** (`1.1 / 26.56%`) |
| `M_Pure1_V2_GoldenRoute` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 1697 | `124.31R` (`156.29R`) | 1016 | **`63.51R`** (`1.1 / 27.49%`) |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | `ORX0_StepBE_Base` | 1409 | `137.36R` (`156.52R`) | 837 | **`67.93R`** (`1.13 / 28.97%`) |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | `ORX1_Wait3R_SD2_Ref` | 1333 | `216.75R` (`234.93R`) | 654 | **`86.05R`** (`1.17 / 23.02%`) |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | `ORX4_OuterMA35_Ride` | 1436 | `136.94R` (`156.51R`) | 879 | **`67.21R`** (`1.12 / 21.57%`) |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | `ORX6_OrbitHold_PuffV1_Baton` | 1412 | `142.83R` (`162.02R`) | 853 | **`76.84R`** (`1.14 / 21.39%`) |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 1412 | `131.57R` (`150.76R`) | 853 | **`78.66R`** (`1.14 / 21.96%`) |

### Exit Comparison `Swing_60m_1d`
| Model | Exit Policy | `Indep` N | `Indep` Sum `2t` (`D57`) | `Cap8` N | `Cap8` Net `2t` (`PF / MaxDD%`) |
|---|---|---:|---:|---:|---:|
| `M_Ref1_Static_MT3_T3` | `ORX0_StepBE_Base` | 287 | `80.33R` (`83.96R`) | 199 | **`70.85R`** (`1.61 / 8.75%`) |
| `M_Ref1_Static_MT3_T3` | `ORX1_Wait3R_SD2_Ref` | 268 | `88.04R` (`91.42R`) | 176 | **`70.61R`** (`1.58 / 8.88%`) |
| `M_Ref1_Static_MT3_T3` | `ORX4_OuterMA35_Ride` | 290 | `65.51R` (`69.22R`) | 204 | **`59.2R`** (`1.51 / 8.36%`) |
| `M_Ref1_Static_MT3_T3` | `ORX6_OrbitHold_PuffV1_Baton` | 288 | `92.29R` (`95.95R`) | 199 | **`80.8R`** (`1.7 / 7.92%`) |
| `M_Ref1_Static_MT3_T3` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 288 | `87.15R` (`90.81R`) | 199 | **`73.09R`** (`1.63 / 6.85%`) |
| `M_B1_V2_Full_Unpruned` | `ORX0_StepBE_Base` | 848 | `87.18R` (`98.26R`) | 518 | **`23.17R`** (`1.07 / 24.76%`) |
| `M_B1_V2_Full_Unpruned` | `ORX1_Wait3R_SD2_Ref` | 786 | `83.63R` (`93.67R`) | 384 | **`21.93R`** (`1.07 / 23.15%`) |
| `M_B1_V2_Full_Unpruned` | `ORX4_OuterMA35_Ride` | 868 | `41.97R` (`53.38R`) | 539 | **`20.86R`** (`1.06 / 22.35%`) |
| `M_B1_V2_Full_Unpruned` | `ORX6_OrbitHold_PuffV1_Baton` | 852 | `88.34R` (`99.48R`) | 520 | **`45.35R`** (`1.14 / 19.26%`) |
| `M_B1_V2_Full_Unpruned` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 852 | `78.7R` (`89.84R`) | 520 | **`42.31R`** (`1.13 / 20.06%`) |
| `M_Pure1_V2_GoldenRoute` | `ORX0_StepBE_Base` | 670 | `115.61R` (`124.25R`) | 442 | **`63.5R`** (`1.24 / 22.58%`) |
| `M_Pure1_V2_GoldenRoute` | `ORX1_Wait3R_SD2_Ref` | 624 | `110.7R` (`118.61R`) | 353 | **`63.47R`** (`1.24 / 21.29%`) |
| `M_Pure1_V2_GoldenRoute` | `ORX4_OuterMA35_Ride` | 685 | `87.01R` (`95.89R`) | 462 | **`67.11R`** (`1.25 / 16.09%`) |
| `M_Pure1_V2_GoldenRoute` | `ORX6_OrbitHold_PuffV1_Baton` | 673 | `117.59R` (`126.27R`) | 446 | **`88.12R`** (`1.33 / 13.16%`) |
| `M_Pure1_V2_GoldenRoute` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 673 | `102.32R` (`111.01R`) | 446 | **`81.99R`** (`1.31 / 14.16%`) |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | `ORX0_StepBE_Base` | 670 | `115.61R` (`124.25R`) | 442 | **`63.5R`** (`1.24 / 22.58%`) |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | `ORX1_Wait3R_SD2_Ref` | 624 | `110.7R` (`118.61R`) | 353 | **`63.47R`** (`1.24 / 21.29%`) |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | `ORX4_OuterMA35_Ride` | 685 | `87.01R` (`95.89R`) | 462 | **`67.11R`** (`1.25 / 16.09%`) |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | `ORX6_OrbitHold_PuffV1_Baton` | 673 | `117.59R` (`126.27R`) | 446 | **`88.12R`** (`1.33 / 13.16%`) |
| `M_Pure2_V2_GoldenRoute_HiSNR15` | `ORX7_OrbitHold_EvolvedPuff_LiveDiv` | 673 | `102.32R` (`111.01R`) | 446 | **`81.99R`** (`1.31 / 14.16%`) |

## 6. Per_Timeframe Breakdown (`3m..1d`) & Small_TF `ATR >= 15t` SNR Attribution (`ORX6`)
| TF | `Static_MT3_T3` (`N`, `2t`) | `V2_Full_Unpruned` (`N`, `2t`) | `V2_Pure1_Golden` (`N`, `2t`) | `V2_Pure2_HiSNR15` (`N`, `2t`, `WR%`, `PF`) |
|---|---:|---:|---:|---:|
| `3m` | 260 (`-4.11R`) | 837 (`-20.89R`) | 596 (`-35.41R`) | **245** (**`4.78R`**, `41.63%`, `1.03`) |
| `5m` | 323 (`-45.8R`) | 925 (`-20.23R`) | 680 (`-18.5R`) | **288** (**`-11.17R`**, `38.54%`, `0.94`) |
| `10m` | 277 (`5.44R`) | 834 (`84.77R`) | 622 (`54.21R`) | **325** (**`33.02R`**, `43.08%`, `1.16`) |
| `15m` | 284 (`-4.43R`) | 841 (`-6.84R`) | 614 (`13.32R`) | **329** (**`16.51R`**, `41.95%`, `1.08`) |
| `30m` | 188 (`-1.21R`) | 577 (`12.4R`) | 410 (`8.74R`) | **410** (**`8.74R`**, `40.73%`, `1.03`) |
| `60m` | 121 (`22.87R`) | 333 (`-3.22R`) | 263 (`12.07R`) | **263** (**`12.07R`**, `42.59%`, `1.08`) |
| `120m` | 109 (`48.45R`) | 295 (`48.71R`) | 238 (`56.19R`) | **238** (**`56.19R`**, `40.34%`, `1.38`) |
| `240m` | 48 (`18.21R`) | 178 (`27.88R`) | 135 (`29.57R`) | **135** (**`29.57R`**, `45.19%`, `1.39`) |
| `1d` | 10 (`2.77R`) | 46 (`14.98R`) | 37 (`19.76R`) | **37** (**`19.76R`**, `51.35%`, `2.1`) |

### `3m..15m` High_SNR (`ATR >= 15t`) vs Low_SNR (`< 15t`) (`ORX6 Indep`)
| Model | Bucket | N | WR% | Avg `2t` | Sum `2t` (`D57`) | `H1 / H2` | `PF / MaxDD_R` |
|---|---|---:|---:|---:|---:|---:|---:|
| `M_B1_V2_Full_Unpruned` | `HiSNR_ATR_ge_15t` | 1624 | `41.13%` | `0.0564R` | `91.53R` (`100.01R`) | `-0.89R / 92.42R` | `1.09 / 107.33R` |
| `M_B1_V2_Full_Unpruned` | `LoSNR_ATR_lt_15t` | 1861 | `39.82%` | `-0.0377R` | `-70.18R` (`20.3R`) | `-15.54R / -54.63R` | `0.95 / 159.06R` |
| `M_Pure1_V2_GoldenRoute` | `HiSNR_ATR_ge_15t` | 1187 | `41.36%` | `0.0363R` | `43.13R` (`48.67R`) | `-4.44R / 47.58R` | `1.06 / 55.57R` |
| `M_Pure1_V2_GoldenRoute` | `LoSNR_ATR_lt_15t` | 1361 | `40.41%` | `-0.0284R` | `-38.69R` (`27.22R`) | `12.75R / -51.44R` | `0.96 / 108.63R` |
| `M_Ref1_Static_MT3_T3` | `HiSNR_ATR_ge_15t` | 527 | `39.47%` | `0.0336R` | `17.73R` (`19.74R`) | `-6.32R / 24.05R` | `1.05 / 34.12R` |
| `M_Ref1_Static_MT3_T3` | `LoSNR_ATR_lt_15t` | 630 | `38.89%` | `-0.0981R` | `-61.79R` (`-31.14R`) | `9.97R / -71.76R` | `0.87 / 97.31R` |

## 7. `20`_Seed `K=1` Unconditional & Same_Gate Random Controls (`ORX6`)
| Scope | Model | N | `ΔUncond` Avg `2t` (`Beats/20`) | `SameGate` Rand Avg (`Sum`) | **`ΔSameGate` Avg `2t`** (`ΔSum`) | `SameGate` `Beats/20` | Pos `Sym×TF` Cells |
|---|---|---:|---:|---:|---:|---:|---:|
| `All_8TF_5m_1d` | `M_Ref1_Static_MT3_T3` | 1360 | `0.0176R` (`11/20`) | `0.0937R` (`127.39R`) | **`-0.0596R`** (`-81.11R`) | `2/20` | `42/112` |
| `All_8TF_5m_1d` | `M_B1_V2_Full_Unpruned` | 4029 | `0.0484R` (`18/20`) | `0.0644R` (`259.4R`) | **`-0.0251R`** (`-100.96R`) | `5/20` | `59/120` |
| `All_8TF_5m_1d` | `M_Pure1_V2_GoldenRoute` | 2999 | `0.0509R` (`18/20`) | `0.0929R` (`278.67R`) | **`-0.0345R`** (`-103.32R`) | `4/20` | `53/118` |
| `All_8TF_5m_1d` | `M_Pure2_V2_GoldenRoute_HiSNR15` | 2025 | `0.0317R` (`15/20`) | `0.1005R` (`203.46R`) | **`-0.0192R`** (`-38.79R`) | `6/20` | `48/106` |
| `Core_15m_1d` | `M_Ref1_Static_MT3_T3` | 760 | `0.056R` (`17/20`) | `0.1819R` (`138.26R`) | **`-0.0679R`** (`-51.62R`) | `3/20` | `30/82` |
| `Core_15m_1d` | `M_B1_V2_Full_Unpruned` | 2270 | `0.0294R` (`17/20`) | `0.1036R` (`235.28R`) | **`-0.0623R`** (`-141.38R`) | `0/20` | `39/90` |
| `Core_15m_1d` | `M_Pure1_V2_GoldenRoute` | 1697 | `0.0433R` (`15/20`) | `0.1393R` (`236.35R`) | **`-0.057R`** (`-96.71R`) | `1/20` | `38/88` |
| `Core_15m_1d` | `M_Pure2_V2_GoldenRoute_HiSNR15` | 1412 | `0.0612R` (`20/20`) | `0.1366R` (`192.87R`) | **`-0.0354R`** (`-50.04R`) | `6/20` | `37/86` |
| `Swing_60m_1d` | `M_Ref1_Static_MT3_T3` | 288 | `0.2151R` (`20/20`) | `0.3298R` (`94.97R`) | **`-0.0093R`** (`-2.68R`) | `6/20` | `18/52` |
| `Swing_60m_1d` | `M_B1_V2_Full_Unpruned` | 852 | `0.0287R` (`13/20`) | `0.2061R` (`175.62R`) | **`-0.1024R`** (`-87.28R`) | `1/20` | `23/60` |
| `Swing_60m_1d` | `M_Pure1_V2_GoldenRoute` | 673 | `0.0958R` (`19/20`) | `0.2771R` (`186.52R`) | **`-0.1024R`** (`-68.93R`) | `2/20` | `23/58` |
| `Swing_60m_1d` | `M_Pure2_V2_GoldenRoute_HiSNR15` | 673 | `0.0826R` (`18/20`) | `0.2558R` (`172.14R`) | **`-0.0811R`** (`-54.56R`) | `5/20` | `21/58` |

## 8. `D_72` Account Portfolio (`1000000 RMB`: `M0 Cap=8` + Dedicated Pocket Sleeve `0.5R`) & `D_79` `AU+AG`
| Key (`Scope|Model|Exit|Cap`) | Total N (`MT_N`) | Net `2t` (`D57`) | `ΔM0` `2t` | `ΔRun247_MT3` | `H1 / H2` (`ΔH1 / ΔH2`) | `MaxDD%` (`Eq15%`) |
|---|---:|---:|---:|---:|---:|---:|
| `All_8TF_5m_1d|M_Ref1_Static_MT3_T3|ORX0_StepBE_Base|Cap3` | 2171 (612) | **`352.0R`** (`388.01R`) | `-9.34R` | `-40.1R` | `130.28R / 221.72R` (`4.01R / -13.35R`) | `20.31%` (`69.0%`) |
| `All_8TF_5m_1d|M_Ref1_Static_MT3_T3|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2158 (599) | **`367.78R`** (`403.42R`) | `6.44R` | `-24.32R` | `133.74R / 234.04R` (`7.47R / -1.03R`) | `19.05%` (`76.86%`) |
| `All_8TF_5m_1d|M_Ref1_Static_MT3_T3|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2273 (714) | **`369.68R`** (`406.74R`) | `8.34R` | `-22.42R` | `137.38R / 232.3R` (`11.11R / -2.77R`) | `19.32%` (`76.16%`) |
| `All_8TF_5m_1d|M_Ref1_Static_MT3_T3|ORX7_OrbitHold_EvolvedPuff_LiveDiv|Cap3` | 2158 (599) | **`369.94R`** (`405.57R`) | `8.6R` | `-22.16R` | `135.34R / 234.59R` (`9.07R / -0.48R`) | `19.2%` (`76.71%`) |
| `All_8TF_5m_1d|M_Ref2_Static_MT4_Stacked|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2419 (860) | **`344.19R`** (`383.26R`) | `-17.15R` | `-47.91R` | `128.63R / 215.56R` (`2.36R / -19.51R`) | `23.24%` (`58.97%`) |
| `All_8TF_5m_1d|M_Ref2_Static_MT4_Stacked|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2632 (1073) | **`350.94R`** (`392.45R`) | `-10.4R` | `-41.16R` | `128.58R / 222.36R` (`2.31R / -12.71R`) | `23.51%` (`59.43%`) |
| `All_8TF_5m_1d|M_Ref3_CascV1_F2_Routed|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2343 (784) | **`345.59R`** (`384.15R`) | `-15.75R` | `-46.51R` | `121.89R / 223.69R` (`-4.38R / -11.38R`) | `21.41%` (`64.27%`) |
| `All_8TF_5m_1d|M_Ref3_CascV1_F2_Routed|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2609 (1050) | **`337.58R`** (`379.26R`) | `-23.76R` | `-54.52R` | `119.41R / 218.17R` (`-6.86R / -16.9R`) | `25.16%` (`53.42%`) |
| `All_8TF_5m_1d|M_B1_V2_Full_Unpruned|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2478 (919) | **`328.43R`** (`368.5R`) | `-32.91R` | `-63.67R` | `127.36R / 201.08R` (`1.09R / -33.99R`) | `22.06%` (`59.28%`) |
| `All_8TF_5m_1d|M_B1_V2_Full_Unpruned|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2738 (1179) | **`317.09R`** (`360.19R`) | `-44.25R` | `-75.01R` | `118.96R / 198.14R` (`-7.31R / -36.93R`) | `26.12%` (`48.33%`) |
| `All_8TF_5m_1d|M_B2_V2_Routed_KeepPreAndT2|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2416 (857) | **`337.03R`** (`376.0R`) | `-24.31R` | `-55.07R` | `147.76R / 189.27R` (`21.49R / -45.8R`) | `21.36%` (`62.81%`) |
| `All_8TF_5m_1d|M_B2_V2_Routed_KeepPreAndT2|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2677 (1118) | **`314.15R`** (`356.39R`) | `-47.19R` | `-77.95R` | `126.75R / 187.4R` (`0.48R / -47.67R`) | `25.11%` (`49.8%`) |
| `All_8TF_5m_1d|M_Abl1_V2_NoPreOrbit_KeepT2|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2330 (771) | **`349.82R`** (`387.55R`) | `-11.52R` | `-42.28R` | `129.38R / 220.44R` (`3.11R / -14.63R`) | `20.3%` (`68.59%`) |
| `All_8TF_5m_1d|M_Abl1_V2_NoPreOrbit_KeepT2|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2575 (1016) | **`343.27R`** (`384.23R`) | `-18.07R` | `-48.83R` | `120.48R / 222.79R` (`-5.79R / -12.28R`) | `23.54%` (`58.06%`) |
| `All_8TF_5m_1d|M_Pure1_V2_GoldenRoute|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2346 (787) | **`347.37R`** (`385.48R`) | `-13.97R` | `-44.73R` | `130.55R / 216.83R` (`4.28R / -18.24R`) | `22.72%` (`60.88%`) |
| `All_8TF_5m_1d|M_Pure1_V2_GoldenRoute|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2586 (1027) | **`352.05R`** (`392.73R`) | `-9.29R` | `-40.05R` | `135.17R / 216.88R` (`8.9R / -18.19R`) | `23.14%` (`60.57%`) |
| `All_8TF_5m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX0_StepBE_Base|Cap3` | 2125 (566) | **`364.79R`** (`397.07R`) | `3.45R` | `-27.31R` | `138.96R / 225.83R` (`12.69R / -9.24R`) | `24.36%` (`59.62%`) |
| `All_8TF_5m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2136 (577) | **`369.42R`** (`401.41R`) | `8.08R` | `-22.68R` | `148.39R / 221.03R` (`22.12R / -14.04R`) | `21.95%` (`67.02%`) |
| `All_8TF_5m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2321 (762) | **`379.7R`** (`413.0R`) | `18.36R` | `-12.4R` | `151.0R / 228.7R` (`24.73R / -6.37R`) | `22.76%` (`66.42%`) |
| `All_8TF_5m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX7_OrbitHold_EvolvedPuff_LiveDiv|Cap3` | 2136 (577) | **`369.62R`** (`401.62R`) | `8.28R` | `-22.48R` | `148.12R / 221.5R` (`21.85R / -13.57R`) | `22.1%` (`66.6%`) |
| `All_8TF_5m_1d|M_Pure3_V2_MidBridge_T25_T3_CS6|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2332 (773) | **`338.13R`** (`376.17R`) | `-23.21R` | `-53.97R` | `141.6R / 196.53R` (`15.33R / -38.54R`) | `22.07%` (`60.98%`) |
| `All_8TF_5m_1d|M_Pure3_V2_MidBridge_T25_T3_CS6|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2550 (991) | **`365.97R`** (`406.62R`) | `4.63R` | `-26.13R` | `150.24R / 215.73R` (`23.97R / -19.34R`) | `22.83%` (`63.82%`) |
| `Core_15m_1d|M_Ref1_Static_MT3_T3|ORX0_StepBE_Base|Cap3` | 1945 (386) | **`358.77R`** (`391.24R`) | `-2.57R` | `-33.33R` | `135.12R / 223.64R` (`8.85R / -11.43R`) | `20.29%` (`70.38%`) |
| `Core_15m_1d|M_Ref1_Static_MT3_T3|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 1949 (390) | **`372.16R`** (`404.7R`) | `10.82R` | `-19.94R` | `135.85R / 236.31R` (`9.58R / 1.24R`) | `19.44%` (`76.23%`) |
| `Core_15m_1d|M_Ref1_Static_MT3_T3|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 1997 (438) | **`374.45R`** (`407.54R`) | `13.11R` | `-17.65R` | `139.73R / 234.71R` (`13.46R / -0.36R`) | `19.71%` (`75.63%`) |
| `Core_15m_1d|M_Ref1_Static_MT3_T3|ORX7_OrbitHold_EvolvedPuff_LiveDiv|Cap3` | 1949 (390) | **`367.64R`** (`400.17R`) | `6.3R` | `-24.46R` | `136.83R / 230.81R` (`10.56R / -4.26R`) | `19.75%` (`74.1%`) |
| `Core_15m_1d|M_Ref2_Static_MT4_Stacked|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2094 (535) | **`361.55R`** (`395.97R`) | `0.21R` | `-30.55R` | `123.31R / 238.24R` (`-2.96R / 3.17R`) | `22.36%` (`64.37%`) |
| `Core_15m_1d|M_Ref2_Static_MT4_Stacked|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2218 (659) | **`352.62R`** (`388.22R`) | `-8.72R` | `-39.48R` | `122.28R / 230.34R` (`-3.99R / -4.73R`) | `22.1%` (`63.53%`) |
| `Core_15m_1d|M_Ref3_CascV1_F2_Routed|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2072 (513) | **`362.01R`** (`396.14R`) | `0.67R` | `-30.09R` | `132.77R / 229.24R` (`6.5R / -5.83R`) | `21.57%` (`66.82%`) |
| `Core_15m_1d|M_Ref3_CascV1_F2_Routed|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2231 (672) | **`359.36R`** (`394.97R`) | `-1.98R` | `-32.74R` | `131.7R / 227.66R` (`5.43R / -7.41R`) | `24.76%` (`57.78%`) |
| `Core_15m_1d|M_B1_V2_Full_Unpruned|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2117 (558) | **`356.3R`** (`390.87R`) | `-5.04R` | `-35.8R` | `132.15R / 224.15R` (`5.88R / -10.92R`) | `21.99%` (`64.51%`) |
| `Core_15m_1d|M_B1_V2_Full_Unpruned|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2278 (719) | **`348.09R`** (`384.07R`) | `-13.25R` | `-44.01R` | `125.61R / 222.48R` (`-0.66R / -12.59R`) | `25.22%` (`54.94%`) |
| `Core_15m_1d|M_B2_V2_Routed_KeepPreAndT2|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2107 (548) | **`369.98R`** (`404.26R`) | `8.64R` | `-22.12R` | `141.55R / 228.43R` (`15.28R / -6.64R`) | `21.42%` (`68.76%`) |
| `Core_15m_1d|M_B2_V2_Routed_KeepPreAndT2|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2252 (693) | **`358.69R`** (`394.18R`) | `-2.65R` | `-33.41R` | `128.83R / 229.86R` (`2.56R / -5.21R`) | `24.35%` (`58.65%`) |
| `Core_15m_1d|M_Abl1_V2_NoPreOrbit_KeepT2|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2051 (492) | **`351.04R`** (`384.62R`) | `-10.3R` | `-41.06R` | `133.08R / 217.96R` (`6.81R / -17.11R`) | `21.23%` (`65.83%`) |
| `Core_15m_1d|M_Abl1_V2_NoPreOrbit_KeepT2|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2224 (665) | **`351.34R`** (`386.75R`) | `-10.0R` | `-40.76R` | `125.59R / 225.76R` (`-0.68R / -9.31R`) | `24.19%` (`57.83%`) |
| `Core_15m_1d|M_Pure1_V2_GoldenRoute|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2071 (512) | **`344.84R`** (`378.63R`) | `-16.5R` | `-47.26R` | `140.54R / 204.3R` (`14.27R / -30.77R`) | `22.11%` (`62.1%`) |
| `Core_15m_1d|M_Pure1_V2_GoldenRoute|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2224 (665) | **`340.28R`** (`375.66R`) | `-21.06R` | `-51.82R` | `137.71R / 202.57R` (`11.44R / -32.5R`) | `23.79%` (`56.93%`) |
| `Core_15m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX0_StepBE_Base|Cap3` | 1994 (435) | **`354.36R`** (`386.22R`) | `-6.98R` | `-37.74R` | `145.82R / 208.55R` (`19.55R / -26.52R`) | `23.84%` (`59.19%`) |
| `Core_15m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2001 (442) | **`368.34R`** (`400.11R`) | `7.0R` | `-23.76R` | `136.3R / 232.04R` (`10.03R / -3.03R`) | `23.15%` (`63.36%`) |
| `Core_15m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2125 (566) | **`370.9R`** (`403.58R`) | `9.56R` | `-21.2R` | `140.57R / 230.32R` (`14.3R / -4.75R`) | `22.91%` (`64.46%`) |
| `Core_15m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX7_OrbitHold_EvolvedPuff_LiveDiv|Cap3` | 2001 (442) | **`371.54R`** (`403.3R`) | `10.2R` | `-20.56R` | `138.07R / 233.47R` (`11.8R / -1.6R`) | `23.3%` (`63.5%`) |
| `Core_15m_1d|M_Pure3_V2_MidBridge_T25_T3_CS6|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 2029 (470) | **`357.73R`** (`391.27R`) | `-3.61R` | `-34.37R` | `138.39R / 219.33R` (`12.12R / -15.74R`) | `21.21%` (`67.15%`) |
| `Core_15m_1d|M_Pure3_V2_MidBridge_T25_T3_CS6|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 2152 (593) | **`359.33R`** (`394.02R`) | `-2.01R` | `-32.77R` | `146.99R / 212.34R` (`20.72R / -22.73R`) | `21.98%` (`65.09%`) |
| `Swing_60m_1d|M_Ref1_Static_MT3_T3|ORX0_StepBE_Base|Cap3` | 1719 (160) | **`388.5R`** (`418.22R`) | `27.16R` | `-3.6R` | `148.91R / 239.58R` (`22.64R / 4.51R`) | `19.29%` (`80.17%`) |
| `Swing_60m_1d|M_Ref1_Static_MT3_T3|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 1719 (160) | **`392.1R`** (`421.82R`) | `30.76R` | `0.0R` | `148.34R / 243.76R` (`22.07R / 8.69R`) | `17.69%` (`88.25%`) |
| `Swing_60m_1d|M_Ref1_Static_MT3_T3|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 1739 (180) | **`395.88R`** (`425.75R`) | `34.54R` | `3.78R` | `153.14R / 242.74R` (`26.87R / 7.67R`) | `17.69%` (`89.1%`) |
| `Swing_60m_1d|M_Ref1_Static_MT3_T3|ORX7_OrbitHold_EvolvedPuff_LiveDiv|Cap3` | 1719 (160) | **`387.99R`** (`417.72R`) | `26.65R` | `-4.11R` | `148.86R / 239.14R` (`22.59R / 4.07R`) | `18.25%` (`84.62%`) |
| `Swing_60m_1d|M_Ref2_Static_MT4_Stacked|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 1823 (264) | **`375.17R`** (`405.68R`) | `13.83R` | `-16.93R` | `135.76R / 239.41R` (`9.49R / 4.34R`) | `16.86%` (`88.58%`) |
| `Swing_60m_1d|M_Ref2_Static_MT4_Stacked|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 1864 (305) | **`378.1R`** (`408.79R`) | `16.76R` | `-14.0R` | `139.5R / 238.6R` (`13.23R / 3.53R`) | `17.09%` (`88.05%`) |
| `Swing_60m_1d|M_Ref3_CascV1_F2_Routed|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 1838 (279) | **`373.62R`** (`404.24R`) | `12.28R` | `-18.48R` | `144.64R / 228.98R` (`18.37R / -6.09R`) | `18.4%` (`80.85%`) |
| `Swing_60m_1d|M_Ref3_CascV1_F2_Routed|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 1915 (356) | **`380.24R`** (`411.41R`) | `18.9R` | `-11.86R` | `148.27R / 231.97R` (`22.0R / -3.1R`) | `18.87%` (`80.24%`) |
| `Swing_60m_1d|M_B1_V2_Full_Unpruned|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 1841 (282) | **`379.97R`** (`410.54R`) | `18.63R` | `-12.13R` | `143.15R / 236.82R` (`16.88R / 1.75R`) | `19.71%` (`76.75%`) |
| `Swing_60m_1d|M_B1_V2_Full_Unpruned|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 1916 (357) | **`388.57R`** (`419.54R`) | `27.23R` | `-3.53R` | `145.24R / 243.33R` (`18.97R / 8.26R`) | `19.7%` (`78.54%`) |
| `Swing_60m_1d|M_B2_V2_Routed_KeepPreAndT2|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 1841 (282) | **`379.97R`** (`410.54R`) | `18.63R` | `-12.13R` | `143.15R / 236.82R` (`16.88R / 1.75R`) | `19.71%` (`76.75%`) |
| `Swing_60m_1d|M_B2_V2_Routed_KeepPreAndT2|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 1916 (357) | **`388.57R`** (`419.54R`) | `27.23R` | `-3.53R` | `145.24R / 243.33R` (`18.97R / 8.26R`) | `19.7%` (`78.54%`) |
| `Swing_60m_1d|M_Abl1_V2_NoPreOrbit_KeepT2|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 1839 (280) | **`369.96R`** (`400.51R`) | `8.62R` | `-22.14R` | `145.54R / 224.41R` (`19.27R / -10.66R`) | `18.4%` (`80.06%`) |
| `Swing_60m_1d|M_Abl1_V2_NoPreOrbit_KeepT2|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 1910 (351) | **`376.92R`** (`407.97R`) | `15.58R` | `-15.18R` | `146.08R / 230.84R` (`19.81R / -4.23R`) | `18.87%` (`79.54%`) |
| `Swing_60m_1d|M_Pure1_V2_GoldenRoute|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 1840 (281) | **`387.38R`** (`417.95R`) | `26.04R` | `-4.72R` | `158.14R / 229.24R` (`31.87R / -5.83R`) | `19.47%` (`79.23%`) |
| `Swing_60m_1d|M_Pure1_V2_GoldenRoute|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 1899 (340) | **`382.14R`** (`413.23R`) | `20.8R` | `-9.96R` | `150.28R / 231.86R` (`24.01R / -3.21R`) | `19.56%` (`77.79%`) |
| `Swing_60m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX0_StepBE_Base|Cap3` | 1828 (269) | **`365.98R`** (`396.44R`) | `4.64R` | `-26.12R` | `148.62R / 217.37R` (`22.35R / -17.7R`) | `20.93%` (`69.63%`) |
| `Swing_60m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 1840 (281) | **`387.38R`** (`417.95R`) | `26.04R` | `-4.72R` | `158.14R / 229.24R` (`31.87R / -5.83R`) | `19.47%` (`79.23%`) |
| `Swing_60m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 1899 (340) | **`382.14R`** (`413.23R`) | `20.8R` | `-9.96R` | `150.28R / 231.86R` (`24.01R / -3.21R`) | `19.56%` (`77.79%`) |
| `Swing_60m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX7_OrbitHold_EvolvedPuff_LiveDiv|Cap3` | 1840 (281) | **`385.07R`** (`415.64R`) | `23.73R` | `-7.03R` | `155.87R / 229.2R` (`29.6R / -5.87R`) | `20.03%` (`76.54%`) |
| `Swing_60m_1d|M_Pure3_V2_MidBridge_T25_T3_CS6|ORX6_OrbitHold_PuffV1_Baton|Cap3` | 1793 (234) | **`391.6R`** (`421.86R`) | `30.26R` | `-0.5R` | `161.47R / 230.13R` (`35.2R / -4.94R`) | `17.82%` (`87.51%`) |
| `Swing_60m_1d|M_Pure3_V2_MidBridge_T25_T3_CS6|ORX6_OrbitHold_PuffV1_Baton|Cap4` | 1826 (267) | **`387.33R`** (`417.76R`) | `25.99R` | `-4.77R` | `159.45R / 227.88R` (`33.18R / -7.19R`) | `17.78%` (`86.71%`) |

### `D_79` Separate `AU+AG` Shared `K=1` (`ORX6`)
| Key | N | WR% | Avg `2t` | Sum `2t` (`D57`) | `H1 / H2` | `PF / MaxDD_R` |
|---|---:|---:|---:|---:|---:|---:|
| `Core_15m_1d|M_Ref1_Static_MT3_T3|ORX6_OrbitHold_PuffV1_Baton` | 73 | `50.68%` | `0.4203R` | `30.68R` (`30.91R`) | `30.21R / 0.48R` | `1.86 / 6.79R` |
| `Core_15m_1d|M_B1_V2_Full_Unpruned|ORX6_OrbitHold_PuffV1_Baton` | 179 | `43.58%` | `0.5876R` | `105.18R` (`105.87R`) | `79.78R / 25.4R` | `2.01 / 10.34R` |
| `Core_15m_1d|M_Pure1_V2_GoldenRoute|ORX6_OrbitHold_PuffV1_Baton` | 147 | `46.94%` | `0.7672R` | `112.77R` (`113.38R`) | `73.97R / 38.8R` | `2.43 / 13.0R` |
| `Core_15m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX6_OrbitHold_PuffV1_Baton` | 147 | `46.94%` | `0.7672R` | `112.77R` (`113.38R`) | `73.97R / 38.8R` | `2.43 / 13.0R` |
| `Swing_60m_1d|M_Ref1_Static_MT3_T3|ORX6_OrbitHold_PuffV1_Baton` | 38 | `52.63%` | `0.3563R` | `13.54R` (`13.63R`) | `16.08R / -2.54R` | `1.76 / 5.19R` |
| `Swing_60m_1d|M_B1_V2_Full_Unpruned|ORX6_OrbitHold_PuffV1_Baton` | 84 | `38.1%` | `0.1619R` | `13.6R` (`13.9R`) | `18.82R / -5.22R` | `1.26 / 8.81R` |
| `Swing_60m_1d|M_Pure1_V2_GoldenRoute|ORX6_OrbitHold_PuffV1_Baton` | 74 | `39.19%` | `0.3023R` | `22.37R` (`22.64R`) | `24.7R / -2.33R` | `1.49 / 7.45R` |
| `Swing_60m_1d|M_Pure2_V2_GoldenRoute_HiSNR15|ORX6_OrbitHold_PuffV1_Baton` | 74 | `39.19%` | `0.3023R` | `22.37R` (`22.64R`) | `24.7R / -2.33R` | `1.49 / 7.45R` |
