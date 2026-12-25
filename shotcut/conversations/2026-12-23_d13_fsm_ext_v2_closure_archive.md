# D13-FSM-EXT-V2-01 (V1.1)｜Cloud L3 终审封板与治理归档纪要

- 工单与版本：`D13-FSM-EXT-V2-01`（`V1.1`）
- 适用分支：`codex/stop-r2p1-closure-archive`
- 审定提交（`HEAD` 成果锚点）：`f5cc8747121fd81cf68d030b63ac6e36c3dbc897`
- 父提交：`e51b862c6a35ce5c00615cbc3b729b7eae14fd10`
- 封板协议指纹（`card_protocol_hash`）：`3908e0d6788ffa44ee44864d0b47fd830963a0e47fd22a5cf8aacf1b13e04cde`
- 终审裁决：Cloud L3 独立洁净室复验 `VERIFIED_PASS`｜正式封板冻结 `FINAL_SEAL_FROZEN`（`work/evo_d13_fsm_ext_v2/` 严禁后续修改）
- 红线与配额：`PRE20` 纯盲态 30m 地基（`max_close_ts = 1577804400 < 1577836800`）；`new_real_y = 0`、`new_scientific_tickets = 0`、`gpu_hours = 0`；主账本 `runs/evolution_ledger.jsonl` 零改动（维持 `347` 行 / `247,712` 字节 / SHA-256 `705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429`）。

## 1. 冻结契约与公开件间接证据锚点

因 `research_audit/audit.py` 白名单未直接收录 `work/*/contract/*.json` 与 `verify.py`，本纪要作为经 `audit.py` 哈希锁定的公开间接证据锚点，完整转述 `f5cc8747121fd81cf68d030b63ac6e36c3dbc897` 处冻结文件之相对路径与实测 SHA-256：

| 相对路径 | 字节数 | 行数 | SHA-256 |
| --- | ---: | ---: | --- |
| `work/evo_d13_fsm_ext_v2/DELIVERY.json` | 3,630 | 51 | `45f23583833f7941e2fff039dec2730c684215bbd470e482f4175167b64d2209` |
| `work/evo_d13_fsm_ext_v2/ARTIFACT_MANIFEST.json` | 5,075 | 132 | `5f57928551cbeb86aebdf7133d5a6a848c7c7b26bc82409f3a6f948a9047835e` |
| `work/evo_d13_fsm_ext_v2/REPORT.md` | 2,484 | 32 | `650192eccd4c5565798c8a146b40c57498d461738c917be219d79fc530b60d0e` |
| `work/evo_d13_fsm_ext_v2/SCOPE.json` | 1,685 | 39 | `f1ba11c99e17bc316cda833abf31cffebcc9340823513506bafcee078155dab6` |
| `work/evo_d13_fsm_ext_v2/commands.txt` | 548 | 8 | `d0530a258bcbfca66992996252e0e41ff5175fa1e6ab70cf435ace0e9d542e6b` |
| `work/evo_d13_fsm_ext_v2/contract/UPSTREAM_BINDING_EXT_V2.json` | 4,308 | 88 | `e06f469e9385a3328eace2107726ec500755b0b73d50721fa13dbad1b35ab48e` |
| `work/evo_d13_fsm_ext_v2/contract/EXT_V2_ARTIFACTS_SCHEMA.json` | 23,122 | 1,054 | `5f49201d8bce1497609b88ec3fcec2b75b4148136d7bdf5b1d00c7384eb005d9` |
| `work/evo_d13_fsm_ext_v2/contract/DISCOVERY_INTERFACE_EXT_V2.json` | 55,336 | 1,506 | `eb9b80cd945c42e5587b5f1974291fafa345013d36d85811bfd3bbac8857d5a2` |
| `work/evo_d13_fsm_ext_v2/src/binding_v2.py` | 26,534 | 683 | `91ccd0bbfc9813f9a94d9b7bb700d121da1f475416fceb2099c6b08b72019a2d` |
| `work/evo_d13_fsm_ext_v2/verify.py` | 15,874 | 361 | `23273ba7d92cfdebcdb47b396ccedadbcb19e6b6d80dd20c6d460bcb1a73be00` |

## 2. 上游只读地基绑定与 4 份本地私有产物锚定

- 上游协议锚定（未登记于 `research_audit/records/`，以内容摘要与提交哈希绑定）：
  - `D13-FSM-CORE-S-BLIND-01`（`CORE_V1`）：提交 `fe436f6d64bb4cd817c84c5d089afaa5862a76fe`，协议哈希 `09ca3a54cc908d6df54d51a1a5e260a9bc78751b73532467a4d4d8ff5c26128d`。
  - `D13-FSM-EXT-BLIND-01`（`EXT_V1`）：提交 `8832f56d8e8d04b091e568875c3ef9396a7ed4b3`，协议哈希 `829b2b7df54608ac7b6863c826964b4da92671638e1db41e25b0f95cd48b9c47`。
  - 10 份上游只读文件（`CORE_V1` 4 表 + `EXT_V1` 4 表 + 2 份契约）经 Stage 0..4 全程事前事后 SHA-256 双检 10/10 零漂移。
- 4 份本机私有产物（仅留存 `private_local/ext_v2_tables/`，不入 Git，经 `EXT_V2_ARTIFACTS_SCHEMA.json` 与 `ARTIFACT_MANIFEST.json` 锁定）：
  - `private_local/ext_v2_tables/ma11_line_dynamics_v2.parquet`：Parquet `182,048 × 117`，`71,371,222` 字节，SHA-256 `005f7900515b631c9610737ca79964d58e4aa23820319d9acb0e11979e3fdf30`
  - `private_local/ext_v2_tables/adj10_pair_dynamics_v2.parquet`：Parquet `182,048 × 51`，`2,911,121` 字节，SHA-256 `e11490d7ca766d11e77d5f2cb9b57d54a33ff92a72c0726dad9233a1ad935bb1`
  - `private_local/ext_v2_tables/ma11_local_kinematics_cum_v2.npz`：NPZ `41` 数组，`346,919,346` 字节，SHA-256 `1cd53a381ae175c24c474116350c78e909d3a889391fb512a87bec006c2043bc`
  - `private_local/ext_v2_tables/pair55_clocks_v2.npz`：压缩 NPZ `6` 数组（`16.54 MB <= 25 MB`），`17,346,059` 字节，SHA-256 `5b4aa6297c54f32415a3626616228d3b96e7cc82d1c98a952aeb7d47ca821aa9`

## 3. Stage 0..4 核心实测结论与 Pre-Commit 修正记录

- **基数与时间边界**：`106` 合约段 / `173,439` 观测棒 / `91,024` 决策棒 / `182,048` 双侧展开行；`max_close_ts = 1577804400 < 1577836800`。
- **Stage 0**：10 文件 SHA-256 双检通过；防火墙 `16/16` 黑名单探针拦截；与上游 `EXT_V1` 11 线 `dist_close` 与 10 窗 `ER` 误差 `0.0`；`292` 零振幅棒安全分母兜底 `0` NaN/Inf。
- **Stage 1**：11 线主动-滚出恒等式在 `1,974,016` 就绪槽位最大误差 `8.88e-16`（0 违例）；12 段价格翻转双侧镜像误差 `0.0`；30 截点未来篡改差 `0.0`；未就绪槽位 Parquet 严格序列化为 `null`。
- **Stage 2**：55 对时钟压缩体积 `16.54 MB`；阶跃跳空 `SIMULTANEOUS_AB` 与对称 V 底 `ORDERED_AB` 群延迟比 `(1.200000, 1.000000, 0.933333)` 零误差；12 段 55 对时钟镜像差 `0`、25 对传导误差 `0.0`；30 截点差 `0.0`。
- **Stage 3**：几何枚举 `192` 组相干均线元组（`min_ratio = 1.20`）；可变 `K ∈ {2..11}` 引擎全样本均值耗时 `69.43 ms`（<= 80 ms），峰值 RSS `905.48 MB`（<= 950 MB）；快慢蓄势 7-Slot 相位对齐余弦 `0.971066`（均匀基线 `0.812276`）；Slot1/Slot6 标准差比 `0.764..1.322` 全落 `[0.50, 2.00]`；12 段镜像与 30 截点篡改差均为 `0.0`。
- **Stage 4 与反过度工程**：物理 Parquet `2` 张（`forbid_55_pair_parquet_materialization = true`）；物化非身份特征 `146 <= 160` 列（允许入模 `135` 列，`V8_AUDIT_ONLY` 禁入模 `22` 列含 `direction` 及 11 个 `*_obs_idx`）；全卡 `14` 个 `.py` 文件总计 `9,268 <= 9,800` 行，`src/contracts_v2.py` 占比 `9.6359% <= 20%`；`verify.py --local --tamper-test` 本地校验与 4/4 内存篡改攻击全数通过。
- **Pre-Commit 钩子误报修正（经 ZPJ 授权）**：初次提交时 `src/binding_v2.py` L197 内部私有正则变量名因命中 `scripts/check_d121_public_whitelist.py` 凭证正则被误判拦截；授权改名为 `_RE_LABEL_PAT`（L197/L325/L329，0 逻辑变化）后重跑 `pytest`（25/25）、`--stage S4` 重封与 `verify.py --local --tamper-test`，`card_protocol_hash` 与 4 份私有产物 100% 零漂移，通过标准 `pre-commit` 白名单扫描（27/27 PASS）入库。

## 4. Cloud L3 终审非阻塞备忘（供后续新卡沿用，不回改本冻结卡）

1. `NB-L3-EXTV2-01`：`verify.py` 顶层导入了 `pyarrow.parquet`，定位于本地全量校验；后续新卡如需支持无 `pyarrow` 云端纯公开模式的 `--public-only`，应在本地 Parquet 校验分支内延迟导入 `pyarrow`。
2. `NB-L3-EXTV2-02`：后续新卡的 `validate_bundle_in_memory` 应在函数内部直接从冻结契约指纹重算 `proto_seed -> card_protocol_hash` 并比对 `SCOPE.json` 与 `DELIVERY.json`（本次已由 Cloud L3 独立重算确认为 `3908e0d6788ffa44ee44864d0b47fd830963a0e47fd22a5cf8aacf1b13e04cde` 逐位一致）。
