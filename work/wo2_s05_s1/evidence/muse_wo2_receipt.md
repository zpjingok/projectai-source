# WO-2 (`WO-2-S05-S1-20261225`) 完工零信任复验回执（交 Muse 独立复算 & WO-3 签发前核准）

## 1. Step 0 — `WO-1` 终态净场封板提交与单主干 `main` 路径隔离回执
- `WO1_SEALED_COMMIT_SHA`: `81e45cfa8e2bbb3db29153074eabeb70e43ffa4e`
- `MAIN_MERGE_BASELINE_SHA`: `c7f3b8997b21ad6b5ea92acaf37a214fa2b5c385`
- 分支与远端状态: 单主干 `main` -> `origin/main` (`PUSHED_OK`, `kernel_mode = v2_nested_exact`)
- `work/wo1_s0pre_s0/SHA256_MANIFEST.json` SHA-256: `d4be9e291ee3c11d42c61ce6777d0deadafc871f484ee40c7259e97cd9c13f9f` (`MATCH == True`)
- 暂存路径程序化断言: `100%` 暂存路径均以 `work/wo1_s0pre_s0/` 开头（共 `12` 项审计文本/脚本/表格文件）；`strategy-research-v2/` **零读取、零暂存、零提交、零触碰**。
- 科学预算与硬件锁: `M = 0`（零模型训练 / 零 S2 分类器 / 零 S3 出场择优），`GPU = 0h`（纯 CPU 流式执行）。

## 2. Task A (`S0.5`: `work/evo_d13_mt1_ext_v3_u25/`) 25 品种 V2.3 地基回执
- 准入品种与合约: `25` 个国内商品品种（`T5` 锁定品种行数 `= 0`），`5m..240m` 构建 `389` 合约、`1d` 构建 `393` 合约（郑商所 `__2016` 世代路由恢复 `24` 个早期合约目录）。
- 8 单周期分区总行数: **`16,031,326` 双侧行**（单侧 `8,015,663` 棒），`global_max_close_ts = 1577804400 < 1577836800`。
- 7 个 `htf_anchor_cache.npz` 总体积: **`173.9326 MB`**（`182,381,559` 字节 `<= 260.0 MB`，禁用 `c_roll11` 冗余矩阵）。
- 峰值 RSS: 构建期 `458.1 MB` / 复验期 `899.14 MB`（`<= 1,100 MB`）。
- 门 A2（`r2` 6 交集品种逐位守恒 + `CZCE.OI` `__2016` 恢复）: 比对 **`3,811,598` 双侧行**，`149` 列 `max_float_abs_diff = 0.0`，`int/bool` 差 `= 0`；`CZCE.OI605/609/701` 恢复全合约生命周期 `30m` 单侧 **`4,557` 棒**（主力期窗口内 V2.3 `suppress_carry_flat` 后 **`2,812` 棒** = `CORE_V1` `2,817` 棒 - `5` 根平棒，`<= dom_end` `4,152` 棒）。
- 门 A3（新扩品种动态桥未来篡改与夜盘 `1d`）: `36` 探针 `max_abs_future_tamper_diff = 0.0`，夜盘 `21:00-23:59` `49,650` 棒违规 `= 0`。

## 3. Task B (`S1-Pool`) 去连发对照、`5m` 支撑归属与三套候选权重

### 3.1 主锅 5 席、近邻层与高纯度标尺去连发前后总表（`ALL_5_60M`）
| 样本池 / 席位 | `n_raw_all` | `n_primary` | 保留率 | `N_eff` (全量) | `N_eff` (首单) | 首单胜率(2t) | 首单净R(2t) | 首单垃圾率 | 首单飞尾率(Barrier/Realized) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Run48_D3_All` | 12,885 | 11,039 | 85.67% | 770 | 768 | 34.00% | -0.1461R | 50.11% | 24.68% / 4.51% |
| `WTA-Onset_ZC3T_Slope` | 26,364 | 15,121 | 57.35% | 875 | 884 | 31.12% | -0.0692R | 49.66% | 20.26% / 7.15% |
| `F-SB1_StepBE` | 25,247 | 11,327 | 44.86% | 818 | 820 | 32.29% | -0.0308R | 48.19% | 18.45% / 7.36% |
| `U3-Wave_Tiered` | 66,348 | 19,934 | 30.04% | 900 | 902 | 30.88% | -0.0527R | 45.95% | 14.25% / 6.83% |
| `cand_cascade_v2_p3_fs3_swing_60m_1d` | 2,208 | 1,425 | 64.54% | 561 | 578 | 31.58% | +0.0064R | 52.77% | 20.70% / 6.39% |
| `POT1_CORE5_UNION_PASS_ONLY` | 133,052 | 58,846 | 44.23% | 903 | 903 | 31.81% | -0.0688R | 48.28% | 18.71% / 6.57% |
| `Run48_D3_All_NearMiss_1to1` | 5,924 | 5,527 | 93.30% | 735 | 744 | 33.31% | -0.1872R | 50.44% | 23.59% / 4.16% |
| `P-H05` | 437 | 429 | 98.17% | 303 | 303 | 28.90% | +0.1666R | 47.09% | 22.84% / 10.26% |
| `S-E2_2L3L` | 164 | 146 | 89.02% | 126 | 126 | 32.19% | +0.1933R | 44.52% | 23.97% / 12.33% |
| `HIGH_PURITY_BENCHMARK_UNION` | 601 | 575 | 95.67% | 382 | 382 | 29.74% | +0.1734R | 46.43% | 23.13% / 10.78% |

### 3.2 主锅 `5m` 档由 `WTA-Onset_ZC3T_Slope` 100% 支撑专表（供拍板 `5m` 单列 vs `5m+10m` 合桶）
- 其余 4 席在 `5m` 样本数均为 `0`；`WTA-Onset_ZC3T_Slope` 在 `5m` 覆盖 `25/25` 研究品种、`17/17` 个 `3.5 万` 子池品种：

| 切片 / Top 品种 | 板块 | `3.5万`池 | `n_raw_all` | `n_primary` | 保留率 | `N_eff`(首单) | 首单净R(2t) | 首单垃圾率 | 中位止损(t) | 中位摩擦(2t) |
| :--- | :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`WTA-Onset_5m_ALL25`** | `ALL` | `-1` | 7,799 | 4,504 | 57.75% | 791 | -0.0278R | 48.09% | 20.0 | 0.1000R |
| **`WTA-Onset_5m_35K17`** | `ALL` | `1` | 3,290 | 2,049 | 62.28% | 526 | -0.0537R | 47.19% | 18.0 | 0.1111R |
| **`WTA-Onset_10m_ALL25`** | `ALL` | `-1` | 6,614 | 3,752 | 56.73% | 828 | -0.0618R | 49.12% | 22.0 | 0.0909R |
| **`Pot1_Core5_10m_ALL25`** | `ALL` | `-1` | 55,481 | 22,390 | 40.36% | 908 | -0.0743R | 46.74% | 20.9 | 0.0957R |
| `SHFE.ni` (`5m`) | `NONFERROUS` | `0` | 1,704 | 842 | 49.41% | 205 | +0.0892R | 50.12% | 27.0 | 0.0741R |
| `SHFE.sn` (`5m`) | `NONFERROUS` | `0` | 1,434 | 786 | 54.81% | 225 | -0.1343R | 52.54% | 25.0 | 0.0800R |
| `CZCE.OI` (`5m`) | `AGRI` | `1` | 644 | 394 | 61.18% | 170 | -0.1334R | 50.76% | 17.0 | 0.1176R |
| `SHFE.hc` (`5m`) | `BLACK` | `1` | 498 | 291 | 58.43% | 142 | +0.0782R | 41.24% | 19.0 | 0.1053R |
| `DCE.jm` (`5m`) | `BLACK` | `0` | 453 | 270 | 59.60% | 124 | -0.2578R | 51.85% | 18.5 | 0.1082R |
| `SHFE.rb` (`5m`) | `BLACK` | `1` | 435 | 265 | 60.92% | 145 | +0.0001R | 46.42% | 18.0 | 0.1111R |
| `SHFE.ru` (`5m`) | `ENERGY_CHEM` | `0` | 396 | 224 | 56.57% | 118 | +0.0877R | 40.62% | 17.0 | 0.1176R |
| `CZCE.SM` (`5m`) | `BLACK` | `1` | 405 | 221 | 54.57% | 125 | +0.2060R | 45.25% | 18.0 | 0.1111R |
| `CZCE.SR` (`5m`) | `AGRI` | `1` | 235 | 158 | 67.23% | 107 | -0.2294R | 53.80% | 17.0 | 0.1176R |
| `CZCE.MA` (`5m`) | `ENERGY_CHEM` | `1` | 231 | 145 | 62.77% | 84 | -0.0919R | 48.97% | 17.0 | 0.1176R |

### 3.3 三套无标签候选权重分布摘要（零标签读取）
| 候选权重列 | 口径 | 有效样本数 | 均值 | 中位数 | P95 | 最大值 | 各席位总权重份额 (%) |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `w_cand1_cluster_inv` | 首单 | 64,373 | 1.0000 | 0.6639 | 2.3985 | 74.3542 | F-SB1_StepBE_PASS:15.6%, Run48_D3_All_NEARMISS:4.2%, Run48_D3_All_PASS:15.3%, U3-Wave_Tiered_PASS:40.8%, WTA-Onset_ZC3T_Slope_PASS:22.2%, cand_cascade_v2_p3_fs3_swing_60m_1d_PASS:1.9% |
| `w_cand2_tag_equal_cluster_inv` | 首单 | 64,373 | 1.0000 | 0.5539 | 2.6655 | 23.6665 | F-SB1_StepBE_PASS:20.0%, Run48_D3_All_NEARMISS:4.2%, Run48_D3_All_PASS:15.8%, U3-Wave_Tiered_PASS:20.0%, WTA-Onset_ZC3T_Slope_PASS:20.0%, cand_cascade_v2_p3_fs3_swing_60m_1d_PASS:20.0% |
| `w_cand2_core5_only_primary` | 首单 | 58,846 | 1.0000 | 0.5467 | 2.9240 | 21.7144 | F-SB1_StepBE_PASS:20.0%, Run48_D3_All_PASS:20.0%, U3-Wave_Tiered_PASS:20.0%, WTA-Onset_ZC3T_Slope_PASS:20.0%, cand_cascade_v2_p3_fs3_swing_60m_1d_PASS:20.0% |
| `w_cand3_sqrt_dampened` | 首单 | 64,373 | 1.0000 | 0.6656 | 2.6976 | 21.9644 | F-SB1_StepBE_PASS:20.2%, Run48_D3_All_NEARMISS:4.7%, Run48_D3_All_PASS:17.6%, U3-Wave_Tiered_PASS:26.9%, WTA-Onset_ZC3T_Slope_PASS:23.4%, cand_cascade_v2_p3_fs3_swing_60m_1d_PASS:7.2% |

## 4. Task C (`S1-Features`) 维度清单、双主门切分与四大零信任自检门
- 特征总维度: `sample_hash_id` (`1` 主键) + **`197` 纯无量纲特征列** (`F1=163` [`MODEL_149` + `2` 摩擦止损 + `12` 通用余量] + `F2=12` [`pair55` 平反与动态嵌套] + `F3=16` [双层动态桥] + `F4=6` [预备役因果几何])；`U25 MODEL_149` 匹配率 `100.0%`。
- Gate 1 (`Future-Tamper`): `272` 笔分层抽样 `max_abs_future_tamper_diff = 0.0`，`seq64 max_diff = 0.0` (`PASS = True`)。
- Gate 2 (`Mirror-Symmetry`): `100` 段序列整链价格反射 `max_abs_mirror_diff = 0.000e+00 <= 1e-11`，`int/bool` 差 `= 0` (`PASS = True`)。
- Gate 3 (`Whitelist & Completeness`): 白名单违规列 `= 0`，`Inf` 总数 `= 0`，`138` 无条件核心特征列最低有效率 `100.0% >= 99.5%`（新增 `48` 列 `100.0%`；V2.3 条件列 `pair_*_ratio / rail_10_20_rho_adv` 与 `MA300/600` 合约预热缺失率已逐列披露于 `s1_feature_missingness_audit.csv`）(`PASS = True`)。
- Gate 4 (`Anti-Percolation & Isolation`): `pot1_core5_eval_pass_only` 中 `is_near_miss == 0` 占比 `100.0%`；波簇最大跨度 `10 <= 10` 交易日；`N_eff` 合池单调性 全量 `903 > 900`、首单 `903 > 902` (`PASS = True`)。

### 4.1 预冻结双主门各折样本计数
| 切分折 | `Core5` 训练(全量/首单) | `Core5` Purge 剔除 | `Core5` 测试(全量/首单) | `NearMiss` 训练(全量/首单) | `NearMiss` 测试数 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `Fold_WF_2017` | 35,287 / 15,357 | 214 | 35,212 / 15,551 | 1,445 / 1,337 | 0 |
| `Fold_WF_2018` | 70,504 / 30,937 | 209 | 31,878 / 14,341 | 2,965 / 2,763 | 0 |
| `Fold_WF_2019` | 102,346 / 45,256 | 245 | 30,461 / 13,493 | 4,434 / 4,149 | 0 |
| `Fold_CV4_2016` | 95,365 / 42,416 | 1,199 | 36,488 / 15,875 | 4,379 / 4,094 | 0 |
| `Fold_CV4_2017` | 93,334 / 41,306 | 4,997 | 34,721 / 15,389 | 4,197 / 3,913 | 0 |
| `Fold_CV4_2018` | 97,357 / 42,862 | 3,753 | 31,942 / 14,317 | 4,257 / 3,960 | 0 |
| `Fold_CV4_2019` | 100,562 / 44,376 | 2,589 | 29,901 / 13,265 | 4,327 / 4,049 | 0 |

## 5. 核心交付物行数与 SHA-256 清单（含只读账本未变动证明）
| 文件路径 | 行数 / 规模 | 字节数 | SHA-256 |
| :--- | ---: | ---: | :--- |
| `runs/evolution_ledger.jsonl` (只读未动) | `347` lines | `247,712` | `705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429` |
| `work/evo_d13_mt1_ext_v3_r2/DELIVERY.json` (只读未动) | `r2` baseline | `3,916` | `7c272246fa9f1c33854bfeab99b1ab79bc93fb8e30459aff8d6554e125316383` |
| `work/evo_d13_mt1_ext_v3_u25/DELIVERY.json` | `16,031,326` rows | `2,018` | `a58ab91b40b6207cfb4924fa475bf9b6810bf851da4c00c5c090c13239a269ba` |
| `work/evo_d13_mt1_ext_v3_u25/ARTIFACT_MANIFEST.json` | `8` TFs + `7` NPZ | `46,702` | `896809e76e64988621763b52779fcc2d35398a3b6c954df137c83f83029bd520` |
| `work/wo2_s05_s1/SHA256_MANIFEST.json` | `30` files | `6,522` | `4b83d9d7342493526e99e599735a99c470953de02459e439898b88ddc1b2a928` |
| `work/wo2_s05_s1/pools/pot1_core5_eval_pass_only.parquet` | `133,052` rows × `67` cols | `8,790,854` | `ba254742d108fefaddbbc5845866d1aaa57af0709159407c8878aff4273b1ce5` |
| `work/wo2_s05_s1/pools/pot1_d3_nearmiss_train_only.parquet` | `5,924` rows × `67` cols | `542,026` | `5497355230ab20310e5e1f2d26453cacce6e09f84357e924ff1a1d4023cb909e` |
| `work/wo2_s05_s1/pools/pot1_high_purity_benchmark.parquet` | `601` rows × `67` cols | `105,746` | `1f6a8952e77ffda4c8e1684498c6e8d06f12c159aea37a6c1d54fee485231092` |
| `work/wo2_s05_s1/features/X_pot1_core5_eval_pass_only.parquet` | `133,052` rows × `198` cols | `80,454,488` | `3a043eaa1dbadcd6748af29043770300168cb15b750cd1335899d5e8bbed57e0` |
| `work/wo2_s05_s1/features/X_pot1_d3_nearmiss_train_only.parquet` | `5,924` rows × `198` cols | `4,227,990` | `f8d9bb0f30179957865b90058130b0d932a215d6c08bfc564846b672f932cce4` |
| `work/wo2_s05_s1/features/X_pot1_high_purity_benchmark.parquet` | `601` rows × `198` cols | `534,180` | `5ca26e054adca89562c6d7f15bc179194f60f1fb6179e33cac6c4acb3a721a7b` |
| `work/wo2_s05_s1/features/META_pot1_core5_eval_pass_only.parquet` | `133,052` rows × `67` cols | `8,790,854` | `ba254742d108fefaddbbc5845866d1aaa57af0709159407c8878aff4273b1ce5` |
| `work/wo2_s05_s1/features/META_pot1_d3_nearmiss_train_only.parquet` | `5,924` rows × `67` cols | `542,026` | `5497355230ab20310e5e1f2d26453cacce6e09f84357e924ff1a1d4023cb909e` |
| `work/wo2_s05_s1/features/META_pot1_high_purity_benchmark.parquet` | `601` rows × `67` cols | `105,746` | `1f6a8952e77ffda4c8e1684498c6e8d06f12c159aea37a6c1d54fee485231092` |
| `work/wo2_s05_s1/features/s1_seq64_trajectories.npz` | `[139577, 64, 6]` float32 | `126,386,442` | `85a56f05582f286a1e9384eb6f279ceab4a0c2a06c851d30712abeb6ce264e89` |
| `work/wo2_s05_s1/features/s1_s3_exit_paths.parquet` | `133,052` rows × `15` cols | `59,528,394` | `11c273ff1911bb1cc5a762f1225c0963fc8d09ff7b3bf1619784e1c6ee517b1b` |
| `work/wo2_s05_s1/tables/s1_despam_and_tf_support.csv` | `55` rows | `9,495` | `759745f403dae23819ad67c703be2c936131d5b249c7024e4b204bbac9be7467` |
| `work/wo2_s05_s1/tables/s1_5m_wta_onset_symbol_breakdown.csv` | `29` rows | `3,575` | `dbbb4c5fe48a6dcec6d5a85c0c95a5ff297cdee0ed4a8029003de3d7ef361587` |
| `work/wo2_s05_s1/tables/pot2_deferred_registry.csv` | `1` rows | `447` | `3f44473a7b8d1ef4c30cfbde739bc2b89cffd191e7fd64b30d0b531f3243b3dc` |
| `work/wo2_s05_s1/tables/s1_feature_missingness_audit.csv` | `197` rows | `14,270` | `2dbc56de7336852ebd30c8d2483946f4acdec33f5e58d4324dfa55a920e9340f` |
| `work/wo2_s05_s1/evidence/wo2_verification_receipt.json` | audit doc/json | `3,605` | `033f5362ec82ef4eee24f6d0eec3f2c3a0860860240122296aa38a74ca13f97f` |
| `work/wo2_s05_s1/S1_BUILD_REPORT.md` | audit doc/json | `12,310` | `8b42aea0c61d60088d924607aa340c8302a7f01b200c403328a1be09510ace63` |
