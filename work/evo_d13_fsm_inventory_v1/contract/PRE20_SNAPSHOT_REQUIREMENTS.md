# PRE20_SNAPSHOT_REQUIREMENTS — R17 页脚元数据审计与 `<2020` 受控物理快照契约（V1.0）

- **本单审计裁决**：`PRE20_ISOLATION_VERDICT = PRE20_SNAPSHOT_REQUIRED`
- **零数据页读取证明**：`src/footer_metadata_audit.py` 通过 `FooterOnlySeekableReader` 物理字节围栏（仅放行 `[0, 4)` 魔数与 `[file_size - 8 - footer_len, file_size)` 页脚元数据区，中间数据页读取一律抛出 `RuntimeError("DATA_PAGE_ACCESS_FORBIDDEN")`，6/6 哨兵探针全部阻断），完成全部 **10/10** `BASE30` 私有表与 **331/331** 原始主力合约 Parquet 页脚核查：`market_data_rows_read == 0`，`total_data_page_bytes_read == 0`，累计跳过 `334,231,537` 字节数据页。

## 1. 实测页脚结构证据（详见 `evidence/pre20_isolation_feasibility.json`）
时间截点锁：上海墙钟 `2020-01-01 00:00:00`（exclusive），对应上海墙钟 epoch `1577836800` / UTC epoch `1577808000`（`1577808000000000000` 纳秒）。

1. **`BASE30` 10 张私有表（10/10 跨 2020 边界，0/10 可靠 Row-Group 裁剪隔离）**：
   - 全部 10 张私有表均仅含 **`1` 个 Row-Group**（共 `10` 个 Row-Group，元数据总行数 `2,010,758`），时间跨度全部覆盖 `2016-01-04 .. 2023-12-29`（`close_ts` `1451899800 .. 1703862000`）。
   - **关键 Schema 边界发现（`expected_slots.parquet`）**：总计 `213,444` 行中，`open_ts` 与 `close_ts` 存在 **`1,842` 个 `NULL`**（非观测的 `DATA_MISSING / NORMAL_CLOSURE` 槽位），而 `calendar_date` 的 `null_count == 0`（`2016-01-04 .. 2023-12-29`）。因此裁切 `expected_slots` 时**严禁仅按 `close_ts < 1577836800` 过滤**（会误丢 pre-2020 缺失槽位），必须按 `calendar_date < "2020-01-01"` 裁切。
   - **关键段表边界（`contract_segments.parquet`）**：须保留 `dom_start_date < "2020-01-01"` 的段，并将跨界段的 `dom_end_date` 截断夹紧至 `"2019-12-31"`，确保不向后续模块暴露 2020 年以后的合约结束信息。
2. **331 份 `BASE30` 锁定原始合约输入（`INPUT_MANIFEST.json` SHA-256 `4a0e95f707d1d52105ac8857ef38988bf5da81988a0c3ce27d2fcbf7cc3faaf2`）**：
   - 全部 `331/331` 份原始 Parquet 均为 `TRUE_UTC_NANOSECONDS_INT64` 且均仅含 **`1` 个 Row-Group**（总计 `331` 个 Row-Group，元数据总行数 `15,378,320`）。
   - 分类分布：`94` 份 `STRICTLY_PRE20`、**`19` 份 `STRADDLES_2020_BOUNDARY`**（对应 `19` 个跨 2020 Row-Group）、`218` 份 `STRICTLY_POST20_GE2020`、`0` 份 `UNKNOWN_NO_STATS`；其中 `13` 份原始文件页脚 `max` 延伸至 `>= 2024-01-01`。
   - **关键郑商所 10 年合约重号隐患发现（`CZCE.OI701`）**：`CZCE_OI701/15m.parquet` 在单个 Row-Group 中横跨 `1465828200`（2016-06）至 `1796827500`（2026-12），系郑商所 3 位年月编码每 10 年循环导致；裁切器**必须执行硬 UTC 截断 `datetime < 1577808000 * 10**9`**，绝不可仅凭合约编号后缀筛选。
   - **D10 品种 `<2020` 覆盖提示**：`DCE.lh`（生猪，2021 年上市）在 `<2020` 有 **`0`** 个文件；`CZCE.SA`（纯碱，2019-12 上市）仅有 **`1`** 个跨界文件 `CZCE.SA005`（0 个 strictly pre-2020）；其余 8 个 D10 品种具备多年期 `<2020` 覆盖。

## 2. 下一单 Stage A 受控物理快照生成契约（零改动 `BASE30`）
因 `10/10` `BASE30` 私有表与 `19/331` 原始输入均在单 Row-Group 内物理横跨 `2020-01-01`，单纯依赖 Parquet Row-Group 裁剪**无法**在物理层面隔绝 `2020–2023` 字节进入内存，必须实施受控物理快照：
1. **零改动 `BASE30` 原目录**：`work/evo_d13_g0_base30_v1/private_local/` 保持 100% 只读、零字节改动。
2. **Stage A 独立裁切器**：在下一单 `D13-FSM-CORE-S-BLIND-01` 的 Stage A 内，由专用单用途裁切脚本生成卡内私有不可变目录 `private_local/pre20_snapshot/`：
   - 仅保留严格 `< 2020-01-01 00:00:00`（上海墙钟 `close_ts < 1577836800` / 原始 UTC `datetime < 1577808000_000_000_000`）行；
   - `expected_slots` 按 `calendar_date < "2020-01-01"` 过滤；
   - `contract_segments` 按 `dom_start_date < "2020-01-01"` 过滤且 `dom_end_date = min(dom_end_date, "2019-12-31")`；
   - `maturity_index` 物理禁止进入 `CORE.*` 因果输入图，若用于盲态统计核查须针对 `<2020` 截点独立重算；
   - 严禁将 `2020–2023`、`2024`、`>=2025` 任何字节写入快照目录。
3. **Stage A 密码学封条与运行时防火墙**：
   - Stage A 完成后立即产出 `PRE20_SNAPSHOT_RECEIPT.json`（每张快照表 SHA-256、行数、页脚 `max_close_ts < 1577836800`、零 `>=2020` 断言、零 `BASE30` 改动哈希核验）；
   - Stage B（公共核心实现 + `E01..E09`）与 Stage C（`<2020` 11 线 S 盲态动力学盘点）**仅挂载 `private_local/pre20_snapshot/`**，并在运行时对 `work/evo_d13_g0_base30_v1/private_local/tables/` 与 `market-data/` 施加路径拦截防火墙。
