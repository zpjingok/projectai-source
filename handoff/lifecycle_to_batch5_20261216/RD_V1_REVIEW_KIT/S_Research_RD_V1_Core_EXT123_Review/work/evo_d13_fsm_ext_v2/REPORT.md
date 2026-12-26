# D13-FSM-EXT-V2-01 (V1.1) 封板交付报告

本报告由脚本严格从 `evidence/*.json` 与 `contract/*.json` 自动渲染生成。

## 1. 基线守恒与红线配额
- 决策棒：`91024`｜双侧行：`182048`｜观测棒：`173439`｜合约段：`106`
- 时间上界：`max_close_ts = 1577804400 < 1577836800`（`all_strictly_pre20 = True`）
- 上游 10 文件 SHA-256 双检：`True`｜主账本 `runs/evolution_ledger.jsonl`：`347` 行 / `247712` 字节 / 未改 `True`
- 红线配额：`new_real_y = 0`｜`new_scientific_tickets = 0`｜`gpu_hours = 0`

## 2. 分阶段验收汇总（Stage 0..4）
| 阶段 | 状态 | 核心实测证据 | 耗时 (s) | 峰值 RSS (MB) |
| --- | --- | --- | --- | --- |
| Stage 0 | True | 10 文件双检通过；防火墙 16/16；dist/ER 误差 `0.0` / `0.0` | 1.3284 | 350.42 |
| Stage 1 | True | 门 1 误差 `8.88e-16`（违例 `0`）；门 2 12 段镜像误差 `0.0`；门 3 就绪 NaN/Inf `0`；门 4 30 截点差 `0.0` | 5.4533 | 656.0 |
| Stage 2 | True | 门 1a `True` / 门 1b `True`；门 2 12 段 55 对时钟差 `0`、25 对传导误差 `0.0`；门 3 30 截点差 `0.0` | 12.0251 | 575.12 |
| Stage 3 | True | 枚举 `192` 元组；均值耗时 `69.43 ms`；门 2 余弦 `0.971066`（基线 `0.812276`）；门 3 方差均衡 `True`；门 4 镜像/篡改差 `0.0` / `0.0` | 9.5554 | 905.48 |
| Stage 4 | True | 3 契约 + 独立校验器；物理 Parquet `2` 张；物化特征 `146/160` 列；代码 `9268/9800` 行 | 0.8245 | 231.7 |

## 3. 物理产物清单（private_local/ext_v2_tables/）
| 文件名 | 形态 | 规模 | 字节数 | SHA-256（前 16 位） |
| --- | --- | --- | --- | --- |
| `ma11_line_dynamics_v2.parquet` | Parquet | 182048 × 117 | 71371222 | `005f7900515b631c` |
| `adj10_pair_dynamics_v2.parquet` | Parquet | 182048 × 51 | 2911121 | `e11490d7ca766d11` |
| `ma11_local_kinematics_cum_v2.npz` | NPZ | 41 数组 | 346919346 | `1cd53a381ae175c2` |
| `pair55_clocks_v2.npz` | NPZ（压缩） | 6 数组 | 17346059 | `5b4aa6297c54f324` |

## 4. 反过度工程与接口治理
- 物理 Parquet 表数：`2`（上限 `2`），`forbid_55_pair_parquet_materialization = True`
- 物化非身份特征列：`146`（`ma11 = 106` + `adj10 = 40`，上限 `160`）；其中允许入模 `135` 列、`V8_AUDIT_ONLY` 禁止入模 `22` 列（含 `direction` 与全部 `*_obs_idx`）
- 全卡 Python 物理行数：`9268`（上限 `9800`）；`src/contracts_v2.py` 占 `src/*.py` 比例：`0.0964`（上限 `0.2`）

