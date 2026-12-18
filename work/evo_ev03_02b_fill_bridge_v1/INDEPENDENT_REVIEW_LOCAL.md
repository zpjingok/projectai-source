# `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0` 独立红队初审报告（`INDEPENDENT_REVIEW_LOCAL.md`）

## 1. 裁决结论与基本元数据

- **最终裁决**：**`PASS_LOCAL_REDTEAM`**（`0` 项阻断缺陷；附 `4` 项非阻断工程备忘 `ADV-02B-RT-01..04` 供下游 `EV30+ / A31–A35 / P50` 与云端 Gemini `CP-2` 终审参考）。
- **审定适用边界**：仅认可 `ev03.0.0-fill-bridge-g0`（`FILL_BRIDGE_G0`）在 `< 1704067200`（上海 `2024-01-01 00:00:00+08:00` 右开）获批 `D10` 十品种范围内覆盖 `6` 项 `certified_actions` 的工程成交桥能力；`5` 项 `blocked_uncertified_actions`（多批加仓与实盘混合 FIFO、动态保证金与强平、`A31–A35 / V41` 策略晋升与校准、`4` 个 `3RD` 暂估费率品种实盘终审、`>= 2024 / T5 / MT4 / 7x24 / live_monitor`）保持硬锁定；本初审不构成启动 `U20` 或执行 `git commit / git push` 的授权（`NEXT_NONE`）。
- **审查身份与隔离声明**：全新空白上下文红队初审员 `redteam-02b`（零历史共享，未读取 `builder-02b` 思考过程或会话转录；严格遵守「先封存再开包」，在读取消息 `#12`、`EV03_02B_SUMMARY.md` 及 `work/evo_ev03_02b_fill_bridge_v1/` 任意施工产物前已落盘封存 `REDTEAM_PRIOR_SEAL.json`）。
- **时间与预算实耗**：
  - 领单时刻（UTC）：`2026-12-18T02:28:59Z`
  - 独立期望封存时刻（UTC）：`2026-12-18T02:30:35Z`
  - 初审完成时刻（UTC）：`2026-12-18T02:37:00Z`
  - RedTeam 实际墙钟：`~8.0 min`（上限 `<= 35.00 min`），CPU 核时 `< 0.0200 core-h`（上限 `<= 2.5000 core-h`），全项在限。
  - Builder 预算核验（`BUDGET.json`）：生命周期墙钟 `27.20 min <= 65.00 min`（计算墙钟 `2.8218 min`），实测累计核时 `0.0432 core-h`（`2` 核保守上限 `0.0941 core-h <= 4.0000 core-h`），峰值内存 `0.3587 GiB <= 8.0 GiB`，全项合规。

## 2. 关键工件与基线指纹核验

| 工件路径 | 实测 SHA-256 / 状态 | 核验结论 |
| :--- | :--- | :--- |
| `work/evo_ev03_02b_fill_bridge_v1/REDTEAM_PRIOR_SEAL.json` | `f11f1fe7610afbc82cc5eb88b9e43d54412d7fc72023cc0f2a1ed3a801d23b39` | 先于开包封存（`9` 组反例） |
| `work/evo_ev03_02b_fill_bridge_v1/EV03_02B_REVIEW.zip` | `d5442117712987cdd27eea5f964e51df0985ab967b14e5385c9118ce1d1dba3a` | 未改动，与摘要一致 |
| `work/evo_ev03_02b_fill_bridge_v1/ARTIFACT_MANIFEST.json` | `9cf58564bbadfa5d416edda1b87e96ed46eb3211887843bd632eec59ac46477d` | `34/34`（`100%`）逐文件命中 |
| `work/evo_ev03_02b_fill_bridge_v1/d_only_local/fills_diff.parquet` | `1a8e80476a0f80dbaa2c551359f8530e7e52db381747973772703c7968ecabaf` | 与 `FILL_BRIDGE_G0.json` 一致；`.gitignore:73` 命中 |
| `e08_backtest/core_v1/FROZEN.sha256` | `11/11 OK`（`shasum -a 256 -c FROZEN.sha256`） | 字节零改动 |
| `work/evo_ev02_02a_core_v2_v1/`（`core_v2` `9` 文件 + 全清单 `38` 文件） | `9/9` + `38/38` 磁盘 SHA-256 全命中（`0` 改动） | 上游只读区零改动 |
| `runs/evolution_ledger.jsonl` | `319` 行（`wc -l` 独立复核） | 行数与内容零改动 |
| `PROTECTED_BEFORE.json` vs `PROTECTED_AFTER.json` vs 磁盘 | `67/67` 全匹配（`mismatches = 0`） | 全部只读保护区零改动 |

## 3. 审包安全、双次隔离重放与独立 AST 审计

1. **审包卫生与完整性（`EV03_02B_REVIEW.zip`）**：
   - 大小：`447,904` 字节（`0.4272 MiB < 5.0 MiB` 上限）；共 `35` 项（`34` 文件 + `ARTIFACT_MANIFEST.json`）。
   - 安全扫描：`0` 软链接、`0` 路径穿越（`..` 或绝对路径）、`0` 宿主个人路径（`/Users/` 或 `/home/`）、`0` 禁用后缀（`.parquet / .npz / .npy / .pkl / .csv`）。
   - 清单校验：`ARTIFACT_MANIFEST.json` 与 `.zip` 内文件及工作区对应文件 `34/34`（`100%`）SHA-256 精确一致，`0` 多余文件、`0` 缺失文件。
2. **双次隔离空目录离线重放（`r1` vs `r2`）**：
   - 解压至全新空目录 `/tmp/ev03_02b_rt_replay/r1` 与 `r2`，使用纯 `/usr/bin/python3 -B`（`PYTHONHASHSEED=0`）完整执行 `commands.txt` 全部 `4` 条命令：
     - `unittest discover -s tests -v`：`17/17` 通过（`0.654s`）。
     - `src/verify_02b.py verify --bundle-dir .`：`verified = true`（`12` AST 文件、`repo_other_allowed = 0`、`11,440` 流水、`702` 审计事件、`153` 报告数字校验、`sys_modules_clean = true`）。
     - `src/verify_02b.py tamper-test --bundle-dir .`：`16/16` 防篡改用例全以精确错误码拒收。
     - `src/render_report.py --bundle-dir . --stdout`：与包内 `evidence/REPORT.md` `diff -u` 为空（`0` 字节差异）。
   - `r1` 与 `r2` 的 `verify`、`tamper`、`REPORT.md` 与 `evidence/` `diff` 全为空（`100%` 逐字节确定性一致）；完毕后已彻底删除 `/tmp/ev03_02b_rt_replay` 并确认目录不存在。
3. **红队独立静态 + 动态 AST 与 `sys.modules` 扫描**：
   - 红队自编扫描器全量扫描解包后 `src/` 与 `tests/` 共 `12` 份 `.py` 文件（覆盖 `Import / ImportFrom / importlib / __import__ / import_module / eval / exec / compile / getattr`）：禁用模块（`e08_backtest / quant_lib / data_adapter / live_monitor / research_ui / test_core_v1 / socket / urllib / http / requests`）静态违例 `= 0`，动态违例 `= 0`。
   - 纯 `/usr/bin/python3 -B` 子进程导入全部 `ev03` 模块后检查 `sys.modules`：禁用模块加载数 `= 0`。

## 4. 从零独立重算（不调用 Builder 汇总函数）

### 4.1 账户层逐笔人民币现金守恒与费用单调性重算（`evidence/account_ledger_sanitized.jsonl`）

直接读取 `e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json` 独立核对全部 `10` 个 `D10` 品种合约乘数、最小跳与基准平今/平昨费率后，逐行从零重算 `account_ledger_sanitized.jsonl` 全部 `11,440` 笔成交：

| 重算项目 | 红队从零重算值 | 包内 `cash_ledger_reconcile.json` 声明值 | 偏差 / 残差 |
| :--- | ---: | ---: | ---: |
| 成交笔数 / 单调性违规（`0 < 0t < 1t < 2t`） | `11,440` / `0` | `11,440` / `0` | `0` |
| 单笔最大误差（毛盈亏 / 开仓费 / 平仓费 / `1t` 净盈亏） | `1.819e-10` / `0.0` / `0.0` / `1.819e-10` | `<= 1.819e-10` | 精确吻合 |
| 毛盈亏合计（元） | `955,680.000000` | `955,680.0` | `0.0` |
| 逐腿手续费合计（开仓 / 平仓 / 合计，元） | `296,116.5356` / `257,757.1562` / `553,873.6918` | `296,116.5356` / `257,757.1562` / `553,873.6918` | `0.0` |
| 滑点合计（`0t / 1t / 2t`，元） | `0.0` / `1,735,530.0` / `3,471,060.0` | `0.0` / `1,735,530.0` / `3,471,060.0` | `0.0` |
| 期末现金（`0t / 1t / 2t`，元） | `1,401,806.3082` / `-333,723.6918` / `-2,069,253.6918` | `1,401,806.3082` / `-333,723.6918` / `-2,069,253.6918` | 最大漂移 `6.752e-09` 元 |
| 三档现金守恒残差（`0t / 1t / 2t`，硬门 `<= 1e-6` 元） | `1.164e-09` / `2.794e-09` / `4.889e-09` | 最大 `5.355e-09` | **全项 `<< 1e-6` 元** |

### 4.2 三笔最坏跳空穿损独立从零手算验证（`top_3_worst_penetration_fills`）

红队在全量 `11,440` 笔成交中独立排序确认 Top-3 编号确为 `T09217 / T03896 / T01320`，并逐笔核验 `5m` 切片与母棒 `exit_bar_ohlc`（开/高/低/收与起止时间戳）`100%` 吻合、整手定仓公式 `floor(5000 / (risk_px * mult + pretrade_1t_cost))` 吻合，以及穿损点数、穿损 `R`、穿损元与 `0t/1t/2t` 净盈亏完全一致：

| 排名 | `trade_id` | 合约 / 周期 / 方向 / 手数 | `5m` vs 母棒 OHLC | 有效止损 -> 开盘实成（风险点数） | 独立复算穿损（点 / `R` / 元） | 独立复算毛盈亏 / 手续费 / `0t, 1t, 2t` 净盈亏（元） |
| ---: | :--- | :--- | :--- | :--- | :--- | :--- |
| `1` | `T09217` | `DCE.p2301` `30m` 空 `-1` / `6` 手（`exp=6`） | `6` 根全匹配 | `7174.0 -> 7748.0`（`risk=72.0`） | `574.0` / `7.972222R` / `34,440.00` | `-38,760.00` / `30.00` / `-38,790.00, -38,910.00, -39,030.00` |
| `2` | `T03896` | `INE.sc1907` `60m` 空 `-1` / `1` 手（`exp=1`） | `12` 根全匹配 | `420.5 -> 434.7`（`risk=4.3`） | `14.2` / `3.302326R` / `14,200.00` | `-18,500.00` / `40.00` / `-18,540.00, -18,640.00, -18,740.00` |
| `3` | `T01320` | `SHFE.ni1709` `30m` 多 `+1` / `12` 手（`exp=12`） | `6` 根全匹配 | `86020.0 -> 84850.0`（`risk=380.0`） | `1170.0` / `3.078947R` / `14,040.00` | `-18,600.00` / `72.00` / `-18,672.00, -18,792.00, -18,912.00` |

### 4.3 本地 Parquet 全表扫描与证据文件审计

1. **`work/evo_ev03_02b_fill_bridge_v1/d_only_local/fills_diff.parquet` 全表扫描**：
   - SHA-256 `1a8e80476a0f80dbaa2c551359f8530e7e52db381747973772703c7968ecabaf`（`2,848,198` 字节）与 `FILL_BRIDGE_G0.json` 精确一致；`git check-ignore` 命中 `.gitignore:73`（`work/**/d_only_local/`）。
   - 行列：`28,963` 行 × `57` 列；`event_uid` 唯一数 `28,963`；仅含 `D10` 十品种；全 `4` 个时间戳列（`signal_open_ts / signal_close_ts / entry_open_ts / exit_close_ts`）最大值 `1703862000 < 1704067200`（`>= 1704067200` 行数 `= 0`）。
   - 全量汇总表一致性：成交 `28,851`、拒单 `112`，分品种、分周期、分年份、离场原因、拒单原因、同棒双触解序与平今/平昨笔数与 `fills_diff_summary.json` `100%` 精确吻合；全部 `28,851` 笔满足 `0 < cost_0t < cost_1t < cost_2t`（违规 `= 0`）。
   - 真实 `D10` 结算日边界抽核：周五夜盘开周一午/日盘平 `733` 笔（`100%` 判平今）、周五日盘开周一早盘平 `336` 笔（`100%` 判平昨）、周六凌晨夜盘平 `356` 笔、`be_gap` `872` 笔，结算日异常 `= 0`；未列止损原因（如 `sl_5m_resolved / be_5m_resolved`）实测超损笔数 `= 0`。
2. **`evidence/file_access_trace.jsonl`（全量 `702` 行审计）**：
   - 分布：`child_parquet_worker = 666`（`661` 次获批 `D10` `< 1704067200` 原始 Parquet + `2` 次 `E01` `D_only` 基准 + `3` 次沙盒内文件）、`parent = 33`（`1` 次 `cost_table.json` + `27` 次沙盒打开 + `4` 次沙盒目录列举 + `1` 次受控子进程派生）、哨兵拦截 `= 3`（`sentinel_child_open_unlisted` / `sentinel_child_listdir` / `sentinel_child_net` 均 `blocked=true`）。
   - **`repo_other_allowed == 0`**（全面落实 `ADV-02A-RT-01`），父+子生产进程越界打开 `= 0`，`/Users/` 或 `/home/` 个人路径泄漏 `= 0`。
3. **`evidence/reason_coverage.json` 与 `evidence/FILL_BRIDGE_G0.json`**：
   - `10/10` 必检机制维度与 `14/14` 合成夹具 `100%` 覆盖；旧引擎差异（`core_v1` 遗漏 `343,773.1496` 元手续费、`E01` 预置档系统差 `-37,918.3897` 元、`W2-B v2` 旧预热一字板差 `11` 笔、`E01` `2t` `OBS-01b` `1-ULP` 唯一 `1` 笔）全部诚实单列归因，零错误复制。
   - `FILL_BRIDGE_G0.json` 全部上游指纹核验通过：`02a core_v2` `9/9`、`E01` 基准 Parquet `2/2`、`cost_table.json`、`ev03` 源码 `5/5`、`INPUT_MANIFEST.json`、`PROTOCOL.json`、`tests/test_ev03_02b.py`；`certified_actions`（`6` 项）与 `blocked_uncertified_actions`（`5` 项）诚实分级；永久保留 `INC-E01-S2-01`（`DCE.p`，本单新增暴露 `= 0`）与 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`（`executed = false`）。

## 5. 预封存 `9` 组对抗反例实测结果（`RT02B-CE-01..09`）

全部反例均在开包前封存于 `REDTEAM_PRIOR_SEAL.json`，随后直接导入解包后的 `src/ev03/` 独立实测：

| 反例编号 | 攻击面 / 核验目标 | 独立实测结果 | 结论 |
| :--- | :--- | :--- | :--- |
| `RT02B-CE-01` | 结算日今昨边界（周五夜盘开周一午盘平=`平今`、周五日盘开周一早盘平=`平昨`、周六 `01:30`=`平今`、周四 `14:00 -> 21:30`=`平昨`、跨节假日桥）+ `INE.sc` 与 `DCE.lh` 混合今昨 FIFO 部分平仓 | 结算日全场景精确无误；`INE.sc` 拆 `2` 平昨（`40` 元）+ `1` 平今（`0` 元）净盈亏 `49,600.0` 元、`DCE.lh` 拆 `2` 平昨（`46.40` 元）+ `1` 平今（`46.40` 元，双倍费率）开仓费 `71.68` 元，均逐分吻合 | `PASS` |
| `RT02B-CE-02` | `0t/1t/2t` 逐腿成本与禁假 `0` / 禁重复收费 / 禁对半乱拆；覆盖反向平今费率方向（`INE.sc / SHFE.ru / SHFE.sp` 平今免收 vs `DCE.lh` 平今加倍） | `D10` 全部 `10` 品种平今/平昨均满足 `0 < cost_0t < cost_1t < cost_2t`、`cost_0t == fee_yuan > 0`、`slip_0t == 0`、相邻档精确差 `lots * tick_yuan` | `PASS` |
| `RT02B-CE-03` | `T12 / X05` 首腿保本后次日跨夜 `-3A` 跳空穿损（双腿按跳空开盘实亏）+ 多空镜像 | 多头 `2` 手于跳空开盘 `940.0` 实成（`exit_reason=be_gap`，`pen=3.0R`，毛亏 `-1,200` 元，`1t` 净亏 `-1,228` 元）；加法镜像空头（`+3A` 至 `1060.0`）盈亏与穿损误差 `0.0` | `PASS` |
| `RT02B-CE-04` | 母棒同棒双触：`5m` 下钻解序（先损 vs 先盈相反路径）vs `5m` 仍双触与缺 `5m` 输出保守主口径 + 乐观上界；另附 `SUBBAR_5M_OPEN_SL` 穿损探针 | 可解序双路径分别精准输出 `SUBBAR_5M_SL_FIRST`（`980`）与 `SUBBAR_5M_TP_FIRST`（`1030`）；仍双触与缺 `5m` 均输出保守 `980` + 乐观 `1030` + `dual_touch_ambiguous=True`（附非阻断备忘 `ADV-02B-RT-01`） | `PASS` |
| `RT02B-CE-05` | 盘中保本更新仅下一棒生效 + 涨跌停入场拒单与离场延迟 + 换月 `forced_roll` 禁跨约拼价 + `SINGLE_LOT_LIMITED` | 棒 `1` 达 `+1.2R` 后回撤不追溯止损、棒 `2` 生效 `be_stop`；涨停入场拒收 `REJECT_ENTRY_LIMIT_LOCK`、跌停离场延迟至首个打开棒 `910.0`（`sl_limit_deferred`）；换月于旧合约 `9020.0` 强平 `forced_roll` 且拒收换月后新单；`1` 手减半返回 `(0, 'SINGLE_LOT_LIMITED')` | `PASS` |
| `RT02B-CE-06` | `ADV-CP1-GEM-01 + ADV-02A-RT-01/02/05` 原始读取器入口注入 `cutoff=None / 1704067200 / 2024 / 2026`、非 `D10`、`5` 个 `T5`、真实合成 Parquet 含裸结局列 `label / target / outcome / d8 / fp_strict_r2_1t` 与 `volume`、动态 `__import__ / importlib` 及未登记仓库文件打开 | 全项 `100%` 精确拒收（含仅请求纯 OHLC 时 Schema 级拦截裸列 `label / target / outcome`；动态导入报 `FORBIDDEN_DYNAMIC_IMPORT_AST`；未登记仓库文件打开报 `UNLISTED_REPO_PATH_DENIED`） | `PASS` |
| `RT02B-CE-07` | `ADV-EV30-01` 按品种独立释放 `held_symbols` + 账户现金守恒与穿损公式核验 | `DCE.p` 持仓期间 `CZCE.OI` 平仓即独立释放并允许合法再入场，同时阻断 `DCE.p` 重复开仓（`REJECT_SYMBOL_SLOT_OCCUPIED`）；现金守恒残差 `0.0` 元；穿损 `120.0` 点精确匹配 | `PASS` |
| `RT02B-CE-08` | 加法反射 `P' = 200000 - P`（`SHFE.ni`）多空镜像对称性 | 离场原因、时间戳、毛盈亏、手续费、滑点、三档净盈亏与穿损点数多空差 `<= 1e-9` | `PASS` |
| `RT02B-CE-09` | 动作分级诚实边界与指纹完整性 | `certified_actions = 6`、`blocked_uncertified_actions = 5`、`strategy_evaluation_performed = false`、`calibration_run = false`、`INC-E01-S2-01` 与 `BLOCKED_ALL_17` 完整保留、`NEXT_NONE` | `PASS` |

## 6. 非阻断工程备忘（`ADV-02B-RT-01..04`，不阻断 `02b` 签收）

1. **`ADV-02B-RT-01`（`5m` 子线开盘跳空穿损 `SUBBAR_5M_OPEN_SL` 纳入 `penetration_px` 统计口）**：合成探针 `RT02B-CE-04` 显示当母棒未开盘穿损、但内部 `5m` 子线开盘跳空穿损（`SUBBAR_5M_OPEN_SL`）时，`simulate_tradable_fill` 已正确按 `5m` 实际开盘价成交（盈亏与现金守恒 `100%` 准确），但 `src/ev03/engine.py`（L740 / L1255 / L1331）的 `penetration_px` 过滤集合未列入 `"sl_5m_resolved" / "be_5m_resolved"`，致该合成用例穿损统计记为 `0.0`。全量扫描确认真实 `D10` 信号层 `28,851` 笔与账户层 `11,440` 笔中此类超损数为 **`0`**（对本单零影响）；建议下游 `EV30+ / A31–A35` 将二者补入穿损统计集合。
2. **`ADV-02B-RT-02`（`DCE.lh` 事前整手定仓改用 `max(平今, 平昨)` 保守单手费率）**：`src/ev03/engine.py`（L979–L982）事前整手定仓固定传入 `is_intraday_close_today=False`；而 `DCE.lh`（生猪）平今费率（`2bp`）高于平昨（`1bp`）约 `16.51` 元/手（约 `0.33%` 风险预算）。全量实测 `367` 笔 `DCE.lh` 账户成交中，改按 `max(平今, 平昨)` 估算将有 `17` 笔整手数少 `1` 手；实际平仓结算本身仍严格按真实 `2bp` 扣费且现金精确守恒。建议 `EV30 / P50` 正式仓位层统一采用 `max(cost_1t_today, cost_1t_yday)` 做事前风险分母。
3. **`ADV-02B-RT-03`（`A32` 正式保本位覆盖往返费与 `EV30` 三枚能力印章独立签收）**：本单工程配置 `be_offset_r = 0.0` 仅作 `G0` 因果生效与跳空穿损测试；下游 `A32` 正式保本实验须按 `RC2.1` L571 显式设置覆盖往返费的正向保本偏移，且 `EV30` 须独立逐枚签收 `REOPEN_SAME_WAVE / ADD_PROTECTED / SPLIT_SLEEVE` 三枚能力印章，严禁凭本单 `FILL_BRIDGE_G0` 默开。
4. **`ADV-02B-RT-04`（文件句柄 `with` 上下文闭合与临时目录路径规范化）**：离线单测重放时 `src/ev03/engine.py:1238` 与 `tests/test_ev03_02b.py:118` 触发 `2` 条 `ResourceWarning: unclosed file`；另 `evidence/file_access_trace.jsonl` 中 `3` 条哨兵拦截记录含系统临时目录 `/var/folders/.../T/ev03_child_sent_*`（无 `/Users/` 或 `/home/` 个人路径泄漏）。建议后续版本统一改为 `with open(...)` 并将系统临时目录规范化为 `<TMPDIR>`。
