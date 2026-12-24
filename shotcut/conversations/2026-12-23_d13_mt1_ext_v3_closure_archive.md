# D13-MT1-EXT-V3-01 (V2.2)｜Cloud L3 终审封板与治理归档纪要

- 工单与版本：`D13-MT1-EXT-V3-01`（`V2.2`，基线 `V2.1`）
- 适用分支：`codex/stop-r2p1-closure-archive`
- 审定提交（`HEAD` 成果锚点）：`722c856747fe53b97c83f1e96c9849c0a70c9872`
- 父提交链：`f5cc8747121fd81cf68d030b63ac6e36c3dbc897`（`EXT_V2` 封板）→ `94307c5cfcd6ac80a5231e2acb866a8e628f63aa`（`EXT_V2` L3 归档）→ `722c856747fe53b97c83f1e96c9849c0a70c9872`（`MT1-EXT-V3` 封板）
- 封板协议指纹（`card_protocol_hash`）：`71a55bc5a17363e38660298e9e676755163425b4e6e280e7638804c24f12f18c`
- 公开清单指纹（`artifact_manifest_sha256`）：`61a18939f7b69afce9ae7fb21f3513016a24fa697f5a90b0580cdb04d66f8f31`
- 终审裁决：Cloud L3 独立洁净室复验 `VERIFIED_PASS`｜正式封板冻结 `FINAL_SEAL_FROZEN`（`work/evo_d13_mt1_ext_v3/` 严禁后续修改）
- 红线与配额：`PRE20` 全周期盲态地基（`max_close_ts = 1577822400 < 1577836800`）；`new_real_y = 0`、`new_scientific_tickets = 0`、`gpu_hours = 0`、`mt4_look_consumed = 0`、`forbid_55_pair_parquet_materialization = true`；主账本 `runs/evolution_ledger.jsonl` 零改动（维持 `347` 行 / `247,712` 字节 / SHA-256 `705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429`）。

## 1. 冻结契约、源码与公开件间接证据锚点（共 30 份公开文件）

因 `research_audit/audit.py` 白名单未直接收录 `work/*/contract/*`、`src/*.py` 与 `verify.py`，本纪要作为经 `audit.py` 哈希锁定的公开间接证据锚点，完整转述 `722c856747fe53b97c83f1e96c9849c0a70c9872` 处冻结核心公开文件之相对路径、字节数、行数与实测 SHA-256（全卡 `30` 份公开文件 = `ARTIFACT_MANIFEST.json["public_files"]` `28` 项 + `ARTIFACT_MANIFEST.json` + `DELIVERY.json`，`0` 隐藏点文件、`0` 私有数据混入）：

| 相对路径 | 字节数 | 行数 | SHA-256 |
| --- | ---: | ---: | --- |
| `work/evo_d13_mt1_ext_v3/DELIVERY.json` | 4,258 | 60 | `8f57b51ecaf2f97528594cae165935a31d7e7e6af973818f7fe356a1292da91a` |
| `work/evo_d13_mt1_ext_v3/ARTIFACT_MANIFEST.json` | 18,954 | 466 | `61a18939f7b69afce9ae7fb21f3513016a24fa697f5a90b0580cdb04d66f8f31` |
| `work/evo_d13_mt1_ext_v3/REPORT.md` | 3,024 | 38 | `a9655da1e517b065b92f6559a5af331c61d90f8ece66b39ed4e89e2b020c86bb` |
| `work/evo_d13_mt1_ext_v3/SCOPE.json` | 2,326 | 70 | `bccbbf3f2fb02c5a24f1b371a95c44d98f27af3d2a4e1d6a5fd746f3d103f8cb` |
| `work/evo_d13_mt1_ext_v3/commands.txt` | 339 | 5 | `bb7531aae001faac7c9804051a714cd48c0cd7f0bd956c8d88ddd08eeae8a4b7` |
| `work/evo_d13_mt1_ext_v3/contract/MASTER_MATH_SPEC_V2_2_ADDENDUM.json` | 2,921 | 42 | `7c8e6c6233ed56a503f8b38b1be98b836e9b5903518ab0098b3c6d161600d3c0` |
| `work/evo_d13_mt1_ext_v3/contract/MASTER_MATH_SPEC_V2_2_ADDENDUM.md` | 3,091 | 25 | `5f2eee61fb92e3e46ed0987e9112e7033b13af0f1ef5497f8d445b98497293d6` |
| `work/evo_d13_mt1_ext_v3/contract/MT1_SOURCE_BINDING.json` | 28,014 | 837 | `9a7b461910a2c6aa49d2b977556d02b1d5cc2ccef02f094eb1f078a30ad671de` |
| `work/evo_d13_mt1_ext_v3/contract/EXT_V3_ARTIFACTS_SCHEMA.json` | 67,495 | 2,358 | `7b02d7338dc23481cea5a1cf0c6048afd3f4238dca345efe0a20648669bdfaa6` |
| `work/evo_d13_mt1_ext_v3/contract/DISCOVERY_INTERFACE_MT1_EXT_V3.json` | 41,215 | 1,479 | `e7b3f621e0c57c28a91a00fcd087b78b20eb6ea005fb4d3a754a9c3b1d9ca869` |
| `work/evo_d13_mt1_ext_v3/src/binding_mt1_v3.py` | 42,148 | 1,035 | `15536df95592b3492860e76f008a27c2c45ab364a97efa3c2276516f4ce344bb` |
| `work/evo_d13_mt1_ext_v3/src/mt1_stream_loader.py` | 30,325 | 772 | `570b2be2fdcc1fa181a0a12a94300f636d765f0ea93a2d05827803f2b75fae58` |
| `work/evo_d13_mt1_ext_v3/src/mt1_htf_bridge.py` | 23,881 | 527 | `2836e2d3dcd259b3fb0836378b825f6517207571ac2694edb4dcec77c072665f` |
| `work/evo_d13_mt1_ext_v3/src/ext_v3_ma11_kernel.py` | 20,412 | 468 | `86f7d781d3d5e1efc5fd8ac9fc60f835bb06a77919fbe9b05809705601d69a1b` |
| `work/evo_d13_mt1_ext_v3/src/ext_v3_conduction_rail_kernel.py` | 23,788 | 591 | `9e97ae59da06f8fef5525aa5666eb64241cd05659a6e1df722a798843fdadce8` |
| `work/evo_d13_mt1_ext_v3/src/contracts_mt1_v3.py` | 29,060 | 612 | `cc6d2d85f762de0f75d482d17485f4bf04625dd4c14f9c3862fb9325e40dd042` |
| `work/evo_d13_mt1_ext_v3/src/run_stage.py` | 92,916 | 2,022 | `ea2f6dfd257e8496edca917b79c6b5fe2287de7b4a103fe3364446353ba0af58` |
| `work/evo_d13_mt1_ext_v3/verify.py` | 29,594 | 634 | `b5e4bd234b8ace31853f2c2848f04cac516ecd8f23dcae6d9cacec8120a0687d` |

## 2. 上游 13 份只读基线绑定与 68 份本地私有产物锚定

- 上游协议与只读文件锚定（`13/13` 事前事后 SHA-256 双检无漂移）：
  - `D13-FSM-CORE-S-BLIND-01`（`CORE_V1`）：提交 `fe436f6d64bb4cd817c84c5d089afaa5862a76fe`，协议哈希 `09ca3a54cc908d6df54d51a1a5e260a9bc78751b73532467a4d4d8ff5c26128d`。
  - `D13-FSM-EXT-BLIND-01`（`EXT_V1`）：提交 `8832f56d8e8d04b091e568875c3ef9396a7ed4b3`，协议哈希 `829b2b7df54608ac7b6863c826964b4da92671638e1db41e25b0f95cd48b9c47`。
  - `D13-FSM-EXT-V2-01`（`EXT_V2`）：提交 `f5cc8747121fd81cf68d030b63ac6e36c3dbc897`，协议哈希 `3908e0d6788ffa44ee44864d0b47fd830963a0e47fd22a5cf8aacf1b13e04cde`。
  - 主账本 `runs/evolution_ledger.jsonl`：`347` 行 / `247,712` 字节 / SHA-256 `705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429`。
- `68` 份本地私有产物（仅留存 `work/evo_d13_mt1_ext_v3/private_local/mt1_v3_tables/`，不入 Git，含 `10` 张分周期 `ext_v3_features.parquet` 与 `58` 份分品种紧凑 `pair55_clocks_*.npz`，合计 `3,525,012` 双侧行，跨 `ARTIFACT_MANIFEST.json` 与 `EXT_V3_ARTIFACTS_SCHEMA.json` `68/68` 字节与 SHA-256 完全对齐）：

| 周期分区 | 跨周期桥目标 | 双侧行数 | 最大收盘戳 | Parquet 字节 | Parquet SHA-256 | 55 对 NPZ 数 / 总字节 |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| `5m` | `30m` | 2,114,142 | 1577804400 | 1,169,444,628 | `c7862b9e7d0665ba828c075a5d0dc5c1a24388a909473efa0a4fa78783f5f601` | 9 / 105,693,890 |
| `15m` | `60m` | 711,910 | 1577804400 | 407,724,191 | `791936a926e63d293113a0244ddb9ae0898d8cbf9c2e1edbdf19aaf1fae615f0` | 9 / 20,492,193 |
| `30m` | `240m` | 365,264 | 1577804400 | 195,665,787 | `35ac15d3bc4300ff277e7fe3fe57d96987edb0bd90ae6095ff7c28583512db9e` | 9 / 7,489,591 |
| `60m` | `1d` | 213,950 | 1577804400 | 96,105,745 | `721dea3db511befaeed61815645e172166a915025a30f58d6d82344e3f885501` | 9 / 3,180,479 |
| `240m` | `NONE` | 87,264 | 1577808000 | 20,552,956 | `68493cf5d63e07c2b96fbbed4e69d9091a1c253f8a0539f64ae91ee3616f369d` | 9 / 654,517 |
| `1d` | `NONE` | 26,322 | 1577804400 | 9,301,817 | `e86af30a3841646d88f424b9c66f8214936ee44f9fa0cb8859cd4e880fb3ec11` | 9 / 234,134 |
| `H4` | `D1` | 1,288 | 1577822400 | 423,297 | `31f089c7abf619d5fc33a1362875545a733f13ad7bf10fb12deedd197168da32` | 1 / 15,273 |
| `D1` | `W1` | 2,864 | 1577750400 | 1,449,888 | `5b25816fcaa5154d7081841baf794f2efbc051f1ff1bd68872770d6ea7e371fd` | 1 / 54,196 |
| `2d` | `NONE` | 1,432 | 1577577600 | 581,010 | `4f7d2a58b0383a790cf65be49da9af97eaf05f49426b98a285c010bf2d3f8018` | 1 / 24,034 |
| `W1` | `NONE` | 576 | 1577577600 | 248,091 | `7806a75261b55c90e901a7e5ea938ab83d98838719737ebd10c8177e4bdbdfac` | 1 / 10,574 |

## 3. Stage 0..4 核心实测结论、V2.2 修订（R1..R4）与 `.DS_Store` 过滤修正

- **Stage 0（流式加载、休市不断块与内核级防火墙）**：区分 `SCHEDULED_CLOSURE`（含 `2019-12-25` 国内期货交易所集体延迟夜盘开盘）与 `DATA_GAP_OR_ROLL`；合成 3 周 `OILUSD_15m` 跨 14 次休市在第 `601` 棒准时达成 `MA600` 就绪；与 `EXT_V2` 30m 对账 `105/106` 段（`89,325` 决策棒）原始 `ATR60` 误差 `0.0`（唯一差异段 `CZCE.OI701|2016-07-13|2016-11-25` 为 `MT1` 检出 `2` 处盘中缺棒切块）；65 棒平盘封板门控 `0` 误放行；`sys.addaudithook` 防火墙拦截 `18/18` 违规探针；峰值 RSS `225.52 MB`。
- **Stage 1（纯 `close_ts` 双轨跨周期因果桥）**：零 `trading_day` 与零 `htf_open_ts` 耦合；盘中 `Running_HTF` 严格滚出 $C^{\text{high}}_{D-p}$ 并沿用 $A^{\text{high}}_{D-1}$；`V2.2 R4` 同刻收盘防双推幂等门在实盘 `SHFE.ru2005` 覆盖 `1,768` 次同刻收盘 `100%` 零跳变，均线误差 `0.0`、斜率分解误差 `2.22e-16`、未来篡改差 `0.0`；峰值 RSS `116.53 MB`。
- **Stage 2（11 线闭式方差齐次内核与迟滞双时钟）**：`4` 个闭式随机游走方差纯函数经 Cloud L3 独立离散权重验算最大误差 `2.558e-13`（本地单测 `1.59e-12`）；`V2.2 R2` 双口径随机游走齐次门 `ATR60` 实测分母跨 `p=3..600` 标准差极值比 `1.031..1.043 <= 1.15`；同分母曲率在线性趋势上误差 `0.0`；`V2.2 R1` 迟滞锁存器仅于 `1 -> 0` 下降沿更新 `tau_weak_obs_idx`，实盘多周期双侧镜像误差 `0.0`；峰值 RSS `230.22 MB`。
- **Stage 3（`B_cruise` 优先 8 态传导机、闭式收口与 `R3` 轨道几何）**：`B_cruise` 置于 `RIGHT_CENSORED_B` 之前消除 `> 2*p_b` 长趋势死锁，内部 `STEADY_CRUISE_AB` / `PULLBACK_IN_CRUISE_AB` / `S_RELAY_AB` 连续互斥衔接；枚举 `192` 组相干均线元组，`w_coil_tilde` 短长簇随机游走均值比 `0.97643`；`V2.2 R3` 轨内深度 `rho_adv <= 1 - beta`（恒等误差 `4.44e-16`）+ 轨外近轨 `z_adv_a <= z_hover_max` + `+6 ATR` 孤岛拦截 + 零延迟 `rail_break`；实盘 `SHFE.ru2005` `5m..240m` 全覆盖 `0..7` 全部 `8` 态且镜像差 `0.0`；峰值 RSS `223.88 MB`。
- **Stage 4 与 `.DS_Store` 过滤修正**：全卡 `15` 个 `.py` 文件共 `8,888` 行（`src/*.py` `6,033` 行，`src/contracts_mt1_v3.py` `612` 行占比 `10.1442% <= 20%`）；流式落盘 `10` 分区 `3,525,012` 行 × `205` 列（允许入模 `161` 无量纲列，`V8_AUDIT_ONLY` 锁死 `44` 身份/方向/时钟下标列），峰值 RSS `404.73 MB <= 1,200 MB`。入库暂存核对捕获 macOS `.DS_Store` 被旧清单计入后，在 `src/contracts_mt1_v3.py`、`src/run_stage.py`、`verify.py` 补齐点文件过滤（Stage 0..3 冻结 `18` 文件 `0` 改动），重跑 `pytest`（`24/24`）→ `--stage S4` → `verify.py --local --tamper-test`（本地核验 + `6/6` 内存篡改探针全通过），`scripts/check_d121_public_whitelist.py` `30/30 PASS` 正常过 pre-commit 入库。

## 4. Cloud L3 终审裁决与后续衔接

- Cloud L3 独立洁净室复验于提交 `722c856747fe53b97c83f1e96c9849c0a70c9872` 裁定 **`VERIFIED_PASS` / `FINAL_SEAL_FROZEN`**（4 契约重算 `card_protocol_hash` 逐位吻合，公私三方 SHA-256 零误差闭合，AST 零 ML/网络导入，`6/6` 行为与元数据篡改探针全捕获）。
- `work/evo_d13_mt1_ext_v3/` 正式冻结不可变；后续进入 `H20` 人工样本形态探针 / 审计网络发现层实验须另行立项并保持对本冻结地基的只读消费。
