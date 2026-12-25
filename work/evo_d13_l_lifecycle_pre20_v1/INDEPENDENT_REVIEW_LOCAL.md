# 独立本地红队审计报告（`INDEPENDENT_REVIEW_LOCAL.md`）

- **工单**：`D13-L-LIFECYCLE-PRE20-01` (`V1.0`) | **最终结论**：**`PASS`**
- **审计边界**：纯新上下文独立核验，严格限定于本卡目录，零修改既有公开文件与 5 张私域 Parquet，未读取上游目录或原始行情，零子代理派生，零图像输出。

## 1. 先验封存（Prior Seal）与零漂移复核
- 封存清单：`private_local/REDTEAM_PRIOR_SEAL.json`（`schema_version = D13_L_REDTEAM_PRIOR_SEAL_V1`），在审阅任何数据前写入。
- 封存文件数：`50`（45 个公开内容文件 + 5 张 `private_local/l_tables/*.parquet`；不含后续重打包生成的清单、交付单、压缩包与本审计报告）。
- 封存文件 SHA-256：`30593a177f90bf16b057484d7dbe1d75e7e6965a732458388d10c6341a99f96e`
- 全量复算结果：核对 `50 / 50` 文件，`0` 漂移、`0` 缺失；卡内 `0` 处 `__pycache__` 或 `.pyc` 残留，`private_local/tmp` 已清空。

## 2. 独立 5 表 Parquet 与公开证据交叉审计（零导入卡内 `src`）
- **5 表元数据与哈希**：5 张 Parquet 的行数、列数、字节数与物理 SHA-256 全部与 `evidence/summary.json` 精确一致（5/5）。
- **表 1 `natural_wave_index.parquet`**：`10584 × 23`，`wave_id` 100% 唯一且无空值；`max(end_close_ts) = 1577804400 < 1577836800`；`COMPLETE(10478) + RIGHT_CENSORED(106) = 10584`；`start_bar_idx <= end_bar_idx` 全成立，`0` 条跨合约/跨段波次。
- **表 2 `lifecycle_annotation.parquet`**：`91024 × 19`，主键 `(symbol, contract_id, bar_idx_in_segment)` 唯一零空；`max(close_ts) = 1577804400 < 1577836800`；100% 满足 `view = AUDIT_AND_POSTHOC_ONLY` 与 `prediction_input_allowed = False`；8 类普查标签之和精确等于 `91024`（`UNKNOWN = 526` 与空 `wave_id` 一一对应，非空 `wave_id` 集合与表 1 完全一致）。
- **表 3 `causal_state_snapshot.parquet`**：`91024 × 130`，主键唯一且与表 2 完全对齐；9 项强制因果元数据字段（`event_at, observed_at, confirmed_at, available_at, source_bar_id, segment_id, direction, definition_version, valid_mask`）全部存在且零空值；严格满足 `event_at <= observed_at <= confirmed_at <= available_at`，`max(confirmed_at) = max(available_at) = 1577804400 < 1577836800`；浮点列零 `Inf`，零事后列或 `P2` 禁用序时列泄露。
- **表 4 `matched_counterexamples.parquet`**：`88584 × 16`，主键唯一，三段净化时间切分严格无跨年重叠：
  - `TRAIN_2016_2017`（`39015` 行）：`max(maturity_ts_h16) = 1514559600 < 1514764800`
  - `DEV_OOS_2018`（`23115` 行）：`close_ts >= 1514885400`，`max(maturity_ts_h16) = 1546009200 < 1546300800`
  - `DEV_OOS_2019`（`26454` 行）：`close_ts >= 1546421400`，`max(maturity_ts_h16) = 1577804400 < 1577836800`
  - 正例 `19281` / 反例 `69303`，与 `evidence/matched_counterexamples.json` 精确一致。
- **表 5 `discovery_trial_results.parquet`**：精确 `240 × 24`，`trial_id` 唯一；7 族试次分布精确匹配 `F01:35 / F02:45 / F03:45 / F04:25 / F05:35 / F06:25 / F07:30`；全失败候选 100% 保留（`passed_main_gate = 0`，`FAIL_MAIN_GATE = 240`）；按 `p_value_raw` 全局 240 试次独立重算 Benjamini-Hochberg `q` 值，与表内 `bh_fdr_q` 最大绝对误差 `5.000e-09`（远低于 `1e-7` 阈值），`q <= 0.05` 共 `1` 条（`T225`, `q = 0.001222`）。
- **合规与代码预算复核**：全卡与 `REVIEW.zip` 均含 `0` 个图像/图表文件、`0` 条宿主机绝对路径泄露、`0` 个私域格式文件；`DISCOVERY_FINDINGS_REPORT.md` 精确含第 `1..8` 章；独立 AST+Tokenize 代码预算扫描与 `evidence/code_budget.json` 逐项零误差吻合（`19` 个 Python 文件，物理总行 `7917 <= 12000`，有效 SLOC `6905`，生产 SLOC `5834`，契约路由 SLOC `430`，占比 `0.073706 <= 0.25`）。

## 3. 独立重签语义篡改验证（Re-Sign Tamper Check）
- 在隔离临时目录 `private_local/tmp/_auditor_tamper_tmp` 复制公开卡件（未污染原卡）；原始副本运行 `/usr/bin/python3 -I -B <tmp>/verify.py --public --allow-pending-audit` 返回 `exit_code = 0`。
- 对副本执行真实语义篡改：将 `contract/UPSTREAM_BINDING.json` 中 R21 跨段计数 `58/37` 对调为 `57/38`，同步更新 `REPORT.md`，并独立重算重签 `ARTIFACT_MANIFEST.json`、`D13-L-LIFECYCLE-PRE20-01_REVIEW.zip` 与 `DELIVERY.json`。
- 重跑 `/usr/bin/python3 -I -B <tmp>/verify.py --public --allow-pending-audit`：**成功拦截**，`exit_code = 1`，所有哈希与报告一致性校验均已通过，仅精准报出预期语义错码：
  - `NB_L3_EXT01_FAIL:NB_EXT01_03_R21_MISMATCH:two_seg_day_night_split:57!=58`
  - `NB_L3_EXT01_FAIL:NB_EXT01_03_R21_MISMATCH:two_seg_night_split:38!=37`
- 验证结束后已彻底删除 `_auditor_tamper_tmp`。

## 4. 客观审计备注与方法论风险提示（非阻塞）
1. **`F07` 唯一显著试次 `T225` 的拒绝逻辑与口径注记**：`T225`（`F07_U2_PB_MA20_Q025_K10_M20_T32`）虽满足 `bh_fdr_q = 0.001222 <= 0.05`、2018/2019 同号及 8/8 成熟品种同号，但因延迟入场扣 2t 成本后踏空折算期望值仍为负（`e_r_2t_del_opp_adj = -0.079963 <= 0`），被主门正确拒绝；另提示在成交期望为负（`-0.120319`）时，乘以 `(1 - miss_rate) = 0.664590` 会因跳过亏损单机械带来 `+0.040356` 折算减亏（纯成交增量 `+0.063562`，总折算增量 `+0.103918`）。
2. **统计功效下限解释**：Stage B 功效表显示 `FDR240` 口径下对 `ΔAUC = 0.025` 的统计功效仅 `0.0022–0.0067`（真实 MDE 为 `0.0919–0.1324`），因此 240 试次主门 `0` 过线证明的是“未发现高于 MDE 的稳健强规律”，而非证明微小效应为零。
3. **代码注释与实现细微差异**：`src/stage_c_discovery.py` 注释提及对 `F02/F03/F05 P5` 检查双真序时门，但代码 `needs_temp` 仅绑定 `F02/F03`；因全部 `F05` 试次 `bh_fdr_q >= 0.4861` 均未过 FDR 门，该差异对本次 `0/240` 结论无影响，建议后续版本对齐。
4. **范围边界声明**：依隔离审计纪律，本报告未直接读取上游卡目录与主台账文件；上游 16+5 表及主台账零漂移依赖 `evidence/upstream_integrity.json` 与 `verify.py --local` 本地验真。
