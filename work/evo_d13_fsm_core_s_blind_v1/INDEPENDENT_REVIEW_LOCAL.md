# D13-FSM-CORE-S-BLIND-01 (V1.0) 本地独立红队审计报告

**最终独立裁决**：`LOCAL_AUDIT_VERDICT = PASS (1x1)`
- 闭环摘要：第 `1` 轮审计确认 `16` 张私有 Parquet 底表、`PRE20` 截点、禁用列、`E09` 全量 `91024` 棒对账与公开卫生全部通过，但在重签篡改抽查 `AUDIT-T2` 检出 `verify.py` `_g06()` 计数守恒与跨文件对账漏洞并判 `FAIL`。经定点加固 `verify.py`（未改动任何底表、源码、契约、证据与 `REPORT.md`）后，第 `2` 轮闭环复验 `AUDIT-T1/T2/T3` 全部拦截（退出码 `1`），`verify.py` `3` 项模式全绿，裁决更新为 `PASS (1x1)`。

## 1. 审计边界与 2 轮先验封存
- 仅只读核查 `work/evo_d13_fsm_core_s_blind_v1/`，未读取仓库其他目录及行情库，未调用本卡 `src/` 执行底表审计，未衍生子代理；仅写入 `private_local/REDTEAM_PRIOR_SEAL.json` 与本报告。
- 先验封存文件：`private_local/REDTEAM_PRIOR_SEAL.json`（`10622` 字节，SHA-256 `f306c8a0c30c25e02b3c91efb131c2049a988f98be7e5cf07c95dd0a330dbcc1`，仅存相对路径）：
  - 第 `1` 轮封存保留（`2026-12-22T11:15:40Z`，原文件 SHA-256 `98d0969826362aaca878e92cc2c41dbead2f7c49255180b154bc2b77c4f93e76`）。
  - 第 `2` 轮封存追加（`2026-12-22T11:33:38Z`）：相对第 `1` 轮，`16` 张私有 Parquet、`18` 份 `evidence/*.json`、`2` 份 `contract/*`、`SCOPE.json`、`REPORT.md`、`commands.txt`、`src/*`、`tests/*` 漂移为 `0`；仅 `verify.py`（`6e8b2920bd512454008e17426afde65e36c22146cb895ae83725c8ec4c1474e9`）与 `3` 份打包文件（`ARTIFACT_MANIFEST.json`、`D13-FSM-CORE-S-BLIND-01_REVIEW.zip`、`DELIVERY.json`）更新。

## 2. 16 张私有 Parquet 独立审计与 E09 全量对账（第 1 轮核验，第 2 轮 0 漂移）
| 私有表相对路径（`private_local/` 下） | 行数 | 列数 | 最大时间戳 / 日期 | `>=2020` 行 | 禁用泄漏列 |
|---|---:|---:|---|---:|---:|
| `pre20_snapshot/contract_segments.parquet` | 106 | 11 | `dom_end_date=2019-12-31` | 0 | 0 |
| `pre20_snapshot/decision_base.parquet` | 91024 | 21 | `1577804400` (`year<=2019`) | 0 | 0 |
| `pre20_snapshot/expected_slots.parquet` | 91265 | 14 | `1577804400` (`2019-12-31`) | 0 | 0 |
| `pre20_snapshot/ma_availability.parquet` | 91024 | 78 | `1577804400` (`year<=2019`) | 0 | 0 |
| `pre20_snapshot/me_raw_metrics.parquet` | 91024 | 36 | `1577804400` (`year<=2019`) | 0 | 0 |
| `pre20_snapshot/me_state_evidence.parquet` | 91024 | 21 | `1577804400` (`year<=2019`) | 0 | 0 |
| `pre20_snapshot/observed_bars.parquet` | 173439 | 21 | `1577804400` | 0 | 0 |
| `pre20_snapshot/pre20_e09_compat_ref.parquet` | 91024 | 51 | `1577804400` | 0 | 0 |
| `pre20_snapshot/pre20_e09_pb_quiet_ref.parquet` | 27032 | 17 | `1577804400` | 0 | 0 |
| `pre20_snapshot/relay_events.parquet` | 150 | 16 | `1577752200` | 0 | 0 |
| `pre20_snapshot/time_block_skeleton.parquet` | 91024 | 23 | `1577804400` (`2019-12-31`) | 0 | 0 |
| `core_tables/bar_index.parquet` | 91024 | 25 | `1577804400` (`year<=2019`) | 0 | 0 |
| `core_tables/continuous_features.parquet` | 91024 | 195 | `1577804400` (`year<=2019`) | 0 | 0 |
| `core_tables/discrete_states.parquet` | 91024 | 99 | `1577804400` (`year<=2019`) | 0 | 0 |
| `core_tables/temporal_events.parquet` | 239498 | 17 | `1577804400` | 0 | 0 |
| `census_tables/opportunity_index.parquet` | 5450 | 31 | `1577804400` (`s0_year<=2019`) | 0 | 0 |

- 截点与禁用列（`16/16` PASS）：全部 `ts`/`_at`/`event_time` 数值列最大值 `<= 1577804400 < 1577836800`（`ge2020_rows = 0`）；小写列名均不含 `real_y`、`future_`、`first_passage`、`pnl`、`label`、`oot_`、`vault_`。
- 核心基数（PASS）：`decision_base = 91024`（`MATURE_8 = 90812`、`CZCE.SA = 212`、`DCE.lh = 0`）；`observed_bars = 173439`（`POST_MAIN = 0`）；`expected_slots = 91265`（含 `241` 个 `close_ts IS NULL` 休市槽，最晚空槽 `2019-12-19`）；`contract_segments = 106`（`9` 段夹紧至 `2019-12-31`）；`bar_index = 91024`；`temporal_events = 239498`；`opportunity_index = 5450`；`pre20_e09_pb_quiet_ref = 27032`（`max_close_ts = 1577804400`）。
- `E09` 独立全量对齐（`(symbol, contract_id, bar_idx_in_segment)` 精确匹配 `91024` 行，`close_ts` 差 `0`、空值掩码差 `0`）：
  - `velocity_pool30`（`11` 条 MA）最大绝对误差 `1.4210854715202004e-14`；`gap_atr`（`10` 组）`1.7763568394002505e-15`；`opening_velocity_atr`（`10` 组）`1.7763568394002505e-15`；`me_local/me_bg/atr14_safe/atr14_raw = 0.0`；`atr60_raw = 4.5474735088646412e-13`（均 `<= 1e-12`）。
  - ME 离散状态 `4` 列差异 `0/91024`（对比 `pre20_e09_compat_ref` 与 `me_state_evidence` 匹配率 `100%`）；`discrete_states` 与 `5` 份普查 JSON 及 `anti_collapse.json` 差异 `0`。

## 3. 独立重签语义篡改闭环审计（第 1 轮检出 -> 修复 -> 第 2 轮通过）
- 第 `1` 轮（`/tmp/d13_local_audit_tamper`，已清理）：`AUDIT-T1` 拦截（退出码 `1`）；`AUDIT-T2` 暴露 `verify.py` `_g06()` 未校验单均线计数守恒及与 `anti_collapse.json` 跨文件相等性（退出码 `0`，判 `FAIL`）。
- 定点修复核查（`verify.py` `L341-L405`、`L824-L955`、`L1297-L1333`、`L1520-L1563`）：新增 `_assert_state_dist_block()` 校验计数守恒、`valid_coverage_rate`、`dominant_state`、`degeneracy_rate_D`、`normalized_entropy_H_star` 与 `5` 份普查 JSON 对 `anti_collapse.json` 镜像相等；`--local` 补齐从 `discrete_states.parquet` 重算 `MATURE_8` 全量离散计数断言 `0` 差异；`--tamper-test` 增至 `26` 族。
- 第 `2` 轮独立重签抽查（`/tmp/d13_local_audit_tamper_r2`，全量重签 `ARTIFACT_MANIFEST.json`/`REVIEW.zip`/`DELIVERY.json` 后运行 `/usr/bin/python3 -I -B .../verify.py --public`，测毕清理 `exists = False`）：

| 抽查编号 | 篡改向量（重签后全部 SHA-256 吻合） | 第 1 轮 | 第 2 轮退出码 | 第 2 轮精确截获报错 | 判定 |
|---|---|---|---:|---|---|
| `AUDIT-T1` | `E08` bar650 `velocity_pool30["600"]` `+1e-6` | `1` PASS | `1` | `BAR650_FLOAT_MISMATCH:velocity_pool30:600` | PASS |
| `AUDIT-T2` | 单改 `ma_kinematics` `MA_600` `POS_ACCELERATING` `21884->21885` | `0` FAIL | `1` | `STATE_DIST_COUNT_SUM_MISMATCH:kin.mature_8.MA_600:90813!=90812` | PASS |
| `AUDIT-T3` | 双边同步改 `ma_kinematics`+`anti_collapse`（`+1/-1` 保持总和 `90812`） | 未测 | `1` | `STATE_DIST_DEGENERACY_RATE_MISMATCH:kin.mature_8.MA_600` | PASS |

## 4. 公开卫生、`verify.py` 3 模式复核与最终裁决
- 公开卫生：`53` 份公开文件与 `REVIEW.zip` `51` 成员全扫，宿主机路径命中 `0`、凭证特征命中 `0`、禁传数据扩展名命中 `0`；临时目录均已清理，仓库无临时文件残留。
- `verify.py` 全模式独立执行：`--public` 退出码 `0`（`7/7` 门 PASS）；`--tamper-test` 退出码 `0`（`26/26` 向量拦截 PASS）；`--local` 退出码 `0`（`16` 表核验、`91024` 棒流式误差 `1.4210854715202004e-14`、离散差 `0`、底表普查计数差 `0`）。
- 交付提示：本报告更新后，需由执行方补跑 `1` 次 `package_bundle.py` 以刷新 `ARTIFACT_MANIFEST.json` / `REVIEW.zip` / `DELIVERY.json` 中 `INDEPENDENT_REVIEW_LOCAL.md` 的 SHA-256。
- **最终独立裁决**：`LOCAL_AUDIT_VERDICT = PASS (1x1)`。
