# D13-MT1-EXT-V3-02 (V2.3) 封板交付报告

本报告由脚本严格从 `evidence/*.json` 与 `contract/*.json` 自动渲染生成，禁止手工修改数字。

## 1. 协议指纹、基线守恒与红线配额
- 工单与版本：`D13-MT1-EXT-V3-02`（`V2.3`，基线 `V2.2`，前代冻结卡 `D13-MT1-EXT-V3-01` @ `722c8567`）
- 协议指纹：`card_protocol_hash = 83dba00d13b93775ba50d31c5c023210234274209a21f8048738fb59f78cb0ba`
- 全谱流式产出：`12` 个纯单周期分区（国内 `8` 周期 + 外盘 `4` 周期），合计 `4626696` 双侧行，`max_close_ts = 1577822400 < 1577836800`
- 零冗余锚点缓存（`G-B2`）：`11` 份单侧 `htf_anchor_cache.npz`（`forbid_c_roll11_matrix = True`），总磁盘体积 `52.3582 MB`（`54901555` 字节 `<= 120.0 MB`）
- 动态多级金字塔桥（`G-B3`）：实盘 `SHFE.ru2005` `10m -> (30m, 120m, 1d)` 与 `5m -> (15m, 60m, 240m)` 滚出均线最大误差 `0.0`、斜率分解误差 `4.44e-16`、同刻幂等核验 `5514` 次、未来篡改差 `0.0`、双侧镜像差 `0.0`
- 基线守恒：`15` 份上游/V2.2 锚点只读双检 `True`｜Step A `7` 文件守恒 `True`｜主账本 `347` 行未改 `True`｜仓库 `audit.py check` `38` 条记录漂移 `0`
- 红线配额：`new_real_y = 0`｜`new_scientific_tickets = 0`｜`gpu_hours = 0`｜`mt4_look_consumed = 0`｜`forbid_55_pair_parquet_materialization = True`｜`forbid_fixed_tf_pair_materialization = True`

## 2. 分阶段验收汇总（Step A + Step B）
| 阶段 | 状态 | 核心实测证据 | 耗时 (s) | 峰值 RSS (MB) |
| --- | --- | --- | ---: | ---: |
| Step A | True | `G-A1` `32` 品种 `1514396` 棒时间错位 `0`；`G-A3` `103` 合约 `352244` 满额活跃桶 OHLC 误差 `0`；`G-A4` 防火墙 `18/18` | 52.8678 | 156.67 |
| Step B (`S4`) | True | `12` 单周期分区 `4626696` 行；`11` 份锚点缓存 `52.3582 MB <= 120.0 MB`；列路由 `149` 入模 + `43` 仅审计（0 固定配对列） | 324.7605 | 490.3 |

## 3. 12 个纯单周期私有分区产物汇总（`private_local/mt1_v3_tables/`）
| 周期分区 | 来源口径 | 双侧行数 | 最大收盘戳 | Parquet 字节 | 锚点缓存字节 | 55 对 NPZ 数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `5m` | `native_same_contract_5m` | 2114142 | 1577804400 | 1067432013 | EXCLUDED_ATOMIC_5M | 9 |
| `10m` | `canonical_session_elapsed_from_same_contract_5m` | 1069958 | 1577804400 | 563135984 | 23454174 | 9 |
| `15m` | `canonical_session_elapsed_from_same_contract_5m` | 704754 | 1577804400 | 371016065 | 15659035 | 9 |
| `30m` | `canonical_session_elapsed_from_same_contract_5m` | 365264 | 1577804400 | 187483371 | 8175484 | 9 |
| `60m` | `canonical_session_elapsed_from_same_contract_5m` | 188234 | 1577804400 | 90185822 | 4111071 | 9 |
| `120m` | `canonical_session_elapsed_from_same_contract_5m` | 98382 | 1577804400 | 42538438 | 2001287 | 9 |
| `240m` | `canonical_session_elapsed_from_same_contract_5m` | 53480 | 1577804400 | 20644260 | 975557 | 9 |
| `1d` | `native_same_contract_official_1d` | 26322 | 1577804400 | 9106192 | 393060 | 9 |
| `H4` | `native_mt4_oilusd_pre20` | 1288 | 1577822400 | 352002 | 21713 | 1 |
| `D1` | `native_mt4_oilusd_pre20` | 2864 | 1577750400 | 1327497 | 65584 | 1 |
| `2d` | `native_mt4_oilusd_pre20` | 1432 | 1577577600 | 577660 | 30972 | 1 |
| `W1` | `native_mt4_oilusd_pre20` | 576 | 1577577600 | 244742 | 13618 | 1 |

## 4. 列路由与治理锁
- 特征表总列数：`192`（`prediction_input_allowed = true`：`149` 列，100% 纯单周期无量纲几何特征；`V8_AUDIT_ONLY` 禁止入模：`43` 列，含全部主键、`direction`、`bar_minutes`、`bar_fill_ratio` 与全部 `*_obs_idx`）
- 固定配对禁令：`forbid_fixed_tf_pair_materialization = True`（物理 Parquet 含 `0` 列固定 `LTF->HTF` 配对字段；跨周期特征由 `eval_dynamic_htf_bridge` 实时计算）
- 独立复验命令：`.venv/bin/python work/evo_d13_mt1_ext_v3_r2/verify.py --local --tamper-test`（含 `7/7` 内存对抗篡改探针）
