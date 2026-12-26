# D13-MT1-EXT-V3-02 (V2.3) 架构解绑规范补充条款（基于 V2.2 冻结内核）

- **工单与版本**：`D13-MT1-EXT-V3-02`（`V2.3`，继承并保持 `V2.2` 提交 `722c856747fe53b97c83f1e96c9849c0a70c9872` 核心数学公式 `100%` 不变）
- **不可变治理声明**：原 `work/evo_d13_mt1_ext_v3/` 与 `f029cb34` 审计记录保持 `0` 改动，确保 `research_audit/audit.py check` 全程 `0` 漂移。

## 1. 升级 1：唯一规范时段流逝一步聚合与 8+4 单周期全谱
1. **国内 8 周期全谱**：`5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d`；外盘 `OILUSD` `<2020` 4 周期：`H4, D1, 2d, W1`，共 `12` 个单周期分区。
2. **唯一测量母源**：日内仅使用同合约 `1m/3m/5m` 原子棒 + 官方 `1d`；`10m/15m/30m/60m/120m/240m` 全部由同合约 `5m` 一步到位按交易日流逝分钟满额聚合（禁逐级派生，禁借用指数层，原 `raw_tq` 墙钟 `30m/60m/240m` 标为 `reference_only_wallclock_deprecated`）。
3. **纯 OHLC 去顺延平棒**：严禁读取 `volume`，子棒满足 `O==H==L==C==prev_close_int` 时在含非顺延子棒的桶内剔除；全桶顺延平棒（一字涨跌停）保留 1 根平棒不断流。

## 2. 升级 2：禁写死跨周期配对表 + 零冗余锚点缓存 + 动态金字塔桥
1. **硬禁令**：锁定 `forbid_fixed_tf_pair_materialization: true` 与 `forbid_55_pair_parquet_materialization: true`，彻底剥离原 15 列固定配对跨周期字段；物理 Parquet 仅落盘 `192` 列纯单周期原子表（`149` 列纯无量纲入模特征 + `43` 列 `V8_AUDIT_ONLY`，含 `direction`、`*_obs_idx`、`bar_minutes` 与 `bar_fill_ratio`）。
2. **零冗余锚点缓存（`G-B2`）**：对 `10m..1d` 与 `H4..W1` 共 `11` 个可作大周期的分区，按单侧观测棒落盘压缩 `htf_anchor_cache.npz`（仅含 `close_ts, contract_vocab, contract_code, obs_block_id, streak_valid, close_int, safe_atr60_int, sma11_int`，严禁存冗余 `[N, 11]` `c_roll11` 矩阵，待滚出价直接由一维 `close_int[u_last - p + 1]` `O(1)` 索引），`11` 份缓存总磁盘体积硬上限 `<= 120.0 MB`。
3. **任意多级动态因果桥（`G-B3`）**：`eval_dynamic_htf_bridge(ltf, htf_anchors_list, periods=...)` 支持任意同合约低周期动态挂载任意单级或多级高周期金字塔（如 `10m -> (30m, 120m, 1d)`、`5m -> (15m, 60m, 240m)`），严格保持纯 `close_ts` 同刻幂等、零未来泄漏与 `0.0` 双侧镜像误差。
4. **7 项内存篡改探针（`G-B4`）**：`verify.py --local --tamper-test` 在 V2.2 `6` 探针基础上新增第 7 探针，实时拦截任何试图向 Schema 或特征表写入固定 `LTF->HTF` 配对列的行为。
