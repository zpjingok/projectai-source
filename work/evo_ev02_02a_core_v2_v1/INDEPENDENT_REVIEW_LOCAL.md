# `LC5-EVO-D1.2 / CP-2 / 02a / EV02` 独立红队初审报告（`INDEPENDENT_REVIEW_LOCAL.md`）

## 1. 裁决结论与基本元数据

- **最终裁决**：**`PASS_LOCAL_REDTEAM`**（`0` 阻断缺陷；附 `5` 项非阻断工程备忘 `ADV-02A-RT-01..05` 供下游 `02b / EV03` 与云端 Gemini `CP-2` 终审参考）。
- **审定适用边界**：仅认可 `core_v2.0.0` 用于 `< 1704067200`（上海 `2024-01-01 00:00:00+08:00` 右开）获批 `D10` 十品种研究与 `EV03` 成交桥；不授予 `2025/2026`、`T5`、非 `D10` 或 `live_monitor` 实盘切换许可；不构成放行 `02b / EV03` 或执行 `git push` 的授权（`NEXT_NONE`）。
- **审查身份与隔离声明**：全新空白上下文红队初审员 `redteam-02a`（零历史共享，未读取 `builder-02a` 思考过程或会话转录；严格遵守「先封存再开包」，在读取消息 `#8`、`EV02_02A_SUMMARY.md` 及 `work/evo_ev02_02a_core_v2_v1/` 任意产物前已落盘封存 `REDTEAM_PRIOR_SEAL.json`）。
- **时间与预算实耗**：
  - 领单时刻（UTC）：`2026-12-18T01:51:32Z`
  - 独立期望封存时刻（UTC）：`2026-12-18T01:52:30Z`
  - 初审完成时刻（UTC）：`2026-12-18T01:58:15Z`
  - RedTeam 实际墙钟：`~6.7 min`（上限 `<= 30.00 min`），CPU 核时 `< 0.0200 core-h`（上限 `<= 2.0000 core-h`），全项在限。
  - Builder 预算核验（`BUDGET.json`）：生命周期墙钟 `45.03 min <= 50.00 min`（计算墙钟 `11.25 min`），保守核时 `0.1881 core-h`（2 核保守上限 `0.3861 core-h <= 3.0000 core-h`），峰值内存 `1.1034 GiB <= 8.0 GiB`，全项合规。

## 2. 关键工件与基线指纹核验

| 工件路径 | 实测 SHA-256 | 核验状态 |
| :--- | :--- | :--- |
| `work/evo_ev02_02a_core_v2_v1/REDTEAM_PRIOR_SEAL.json` | `2fbc096d8eff1321aab0a623d72a272e6ddf68918189edf0e212522273498ead` | 先于开包封存 |
| `work/evo_ev02_02a_core_v2_v1/EV02_02A_REVIEW.zip` | `7de689b4bfcd4d9b0f211104c82be0bcd0c4abc6fe56c889333124127aa90413` | 与摘要完全一致（未改动） |
| `work/evo_ev02_02a_core_v2_v1/ARTIFACT_MANIFEST.json` | `141d6076f5390a8782cbc6153dc1d6bb26d6670b4b3fc226639f8bea287cd13a` | `38/38`（`100%`）命中 |
| `e08_backtest/core_v1/FROZEN.sha256` | `11/11 OK`（`cd e08_backtest/core_v1 && shasum -a 256 -c FROZEN.sha256`） | 字节零改动 |
| `runs/evolution_ledger.jsonl` | `319` 行（`wc -l` 独立复核） | 行数与内容零改动 |
| `PROTECTED_BEFORE.json` vs `PROTECTED_AFTER.json` vs 磁盘实况 | `51/51` 全匹配（`mismatches = 0`） | 只读保护区零改动 |

## 3. 审包卫生、双次隔离重放与独立 AST 审计

1. **审包安全与一致性（`EV02_02A_REVIEW.zip`）**：
   - 大小：`183,213` 字节（`0.175 MiB < 5.0 MiB` 上限）；共 `39` 项（`38` 份文件 + `ARTIFACT_MANIFEST.json`）。
   - 安全扫描：`0` 软链接、`0` 路径穿越（`..` 或绝对路径）、`0` 宿主个人绝对路径（`/Users/` 或 `/home/`）、`0` 禁用二进制/数据后缀（`.parquet / .npz / .npy / .pkl / .csv`）。
   - 完整性：`ARTIFACT_MANIFEST.json` 逐文件 SHA-256 `38/38`（`100%`）命中；包内 `39/39` 文件与工作区 `work/evo_ev02_02a_core_v2_v1/` 对应文件 SHA-256 `100%` 一致。
2. **双次隔离空目录离线重放**：
   - 分别解压至全新空目录 `/tmp/ev02_02a_rt_replay/r1` 与 `/tmp/ev02_02a_rt_replay/r2`，以纯 `/usr/bin/python3 -B`、`PYTHONHASHSEED=0` 完整执行 `commands.txt` 全部 `4` 条离线命令：
     - `unittest discover -s tests -v`：`18/18` 通过（`r1: 4.171s`, `r2: 4.233s`）。
     - `src/verify_02a.py verify --bundle-dir .`：`verified = true`（`18` AST 文件、`17` 合同、`14` 哨兵、`85` 审计事件、`36` Parquet 记录、`sys_modules_clean = true`）。
     - `src/verify_02a.py tamper-test --bundle-dir .`：`15/15` 防篡改用例全以精确错误码拒收。
     - `src/render_report.py`：`REPORT.md` 与 `core_compatibility.md` 与包内 `evidence/` 原文件 `diff -u` 均为空（`0` 字节差异）。
   - `diff -ru r1/tmp_out r2/tmp_out` 与 `diff -ru r1/evidence r2/evidence` 均为空（`100%` 逐字节确定性一致）；重放完毕后已物理清理 `/tmp/ev02_02a_rt_replay` 并确认目录不存在。
3. **独立 AST 与 `sys.modules` 隔离审计**：
   - 红队自编静态 + 动态（`__import__ / importlib.import_module / eval / exec / compile`）双层 AST 扫描器核查解包后的 `src/core_v2/*.py`（`9` 文件）及全 `src/**/*.py`（`17` 文件）：
     - 禁用模块根（`e08_backtest / quant_lib / data_adapter / live_monitor / research_ui / test_core_v1 / socket / urllib / http / requests`）静态导入违例 `= 0`，动态导入/执行违例 `= 0`（仅 `report.py:114` 存在常规 `re.compile` 正则编译）。
   - 在不含 `pathlib` 的纯标准库 `/usr/bin/python3 -B` 进程中直接 `import core_v2` 后检查 `sys.modules`：禁用模块加载数 `= 0`。

## 4. 预封存 `8` 组对抗反例实测结果（`RT02A-CE-01..08`）

全部反例均在开包前封存于 `REDTEAM_PRIOR_SEAL.json`，随后直接导入解包后的 `src/core_v2` 执行实测：

| 反例编号 | 攻击面 / 核验目标 | 独立实测输出 | 结论 |
| :--- | :--- | :--- | :--- |
| `RT02A-CE-01` | 入口边界默认拒绝：`cutoff=None`、`1704067200`、`2024-01-01`、`2026-11-09`、非 `D10`（`SHFE.rb` / `KQ.i@SHFE.rb`）、`T5`（`CFFEX.IM` / `GFEX.lc`）、未登记路径、绝对路径 `/etc/passwd`、`core_v1/FROZEN.md`、路径穿越、品种-路径错配 | `19/19` 子项全数按预期拦截（`CUTOFF_NONE_FORBIDDEN` / `CUTOFF_EXCEEDS_D_CEILING` / `SYMBOL_NOT_IN_D10_WHITELIST` / `FORBIDDEN_T5_SYMBOL` / `UNREGISTERED_INPUT_PATH` / `ABSOLUTE_PATH_FORBIDDEN` / `PATH_TRAVERSAL_FORBIDDEN` / `SYMBOL_PATH_MISMATCH` / `KeyError`）；`cutoff=1704067199` 正常放行 | `PASS` |
| `RT02A-CE-02` | `ADV-CP1-GEM-01` 原始 Parquet 读取器白名单+黑名单双锁：内存接口注入 `fp_strict_r2_1t / d8 / y_label / ret_r / mfe_32 / mae_8 / future_close / outcome_r / pnl_net` 与 `volume / open_interest / order_flow / extra_alpha_col / label / target`；另在隔离临时目录构造真实 PyArrow Parquet（含 `close_ts == 1704067200` 及 `2025` 行、`volume` 列、毒化 `fp_strict_r2_1t` 列）经 `read_raw_parquet_guarded` 实测 | 内存黑/白名单全部拦截；真实 Parquet 测试：① 下推严格仅物化 `< 1704067200` 的 `1` 行（`max_ts_sh = 1703862000`），`1704067200` 与 `2025` 行 `0` 物化，`volume` 未投影；② 请求 `volume` 报 `UNWHITELISTED_RAW_COLUMN`；③ 含 `fp_strict_r2_1t` 的毒化文件即使仅请求 OHLC 亦在 Schema 级报 `FORBIDDEN_OUTCOME_COLUMN`；④ 传 `cutoff=1704067200` 报 `CUTOFF_EXCEEDS_D_CEILING` | `PASS` |
| `RT02A-CE-03` | `test_02` + `ADV-01C-RT-01`：构造含跨夜（`21:00->11:15`）、午休、周末 `60h` 与 `7` 天长假 `168h` 跳空的 `240m` 合成棒；测试迟发 `1` 秒父棒（`available_ts == micro_close_ts + 1`）、精确边界（`available_ts == micro_close_ts`）及伪造提前 `available_ts < close_ts` 未收父棒 | `infer_tf_label` 带 `close_ts` 与纯时间戳均精确返回 `'240m'`；迟发 `1` 秒实时拦截并由 `T=10` 回退至 `T=9`；精确边界 `== micro_close_ts` 正常可见 `T=10`；伪造提前 `available_ts` 无法泄漏未收父棒（仍停在 `T=10`） | `PASS` |
| `RT02A-CE-04` | `test_10` 临界边界与精确加法反射镜像（`at = 2.5` 精确二进制浮点、`P' = 200 - P`、`side = ±1`）：逐点检验 `dist_m20 ∈ {-0.3001, -0.3, 1.2, 1.2001, 1.75, 1.7501}` | `6/6` 边界点多空完全一致且 `0` 重叠：`1.2` 仅属 `L0_Base`（`Min3_5MA=False`）；`1.2001` 与 `1.75` 仅属 `Min3_5MA`（`L0_Base=False`）；`-0.3001` 与 `1.7501` 双分支均拒收 | `PASS` |
| `RT02A-CE-05` | `test_14` 正漂移必败 vs 零漂移对偶精确对称：独立种子 `777` 上注入 `+0.10 ATR/bar` 正漂移；对比零漂移原序列 `X` 与加法反射镜像 `100000 - X`（`n_seeds=32`）及非洗牌信号/退出对偶镜像 | 正漂移拒收（`passed=False`, `mean_x2_r=+1.261442`, `z=+9.1527`）；零漂移原序列与镜像均通过且数值逐位相同（`mean_x2_r=-0.00271`, `z=-0.0509`, `mean_ns=0.0`）；非洗牌 `12` 笔对偶信号与 `X2` 退出收益镜像最大差 `0.0` | `PASS` |
| `RT02A-CE-06` | `test_15` `ADV-EV30-01` 多品种并持独立释放 + 实时子进程禁区开文件拦截 + 实时 `socket.connect` / `socket.create_connection` 拦截 | `CZCE.OI` 与 `DCE.p` 于 `t0` 并持（`max_total_r=2.0`），`CZCE.OI` 于 `t1` 平仓后在 `t_mid < t2` 独立释放并允许 `CZCE.OI` 再入场（`independent_symbol_releases_count=1`, `peak_port_unbe_r=2.0`），同时阻断仍在持仓的 `DCE.p` 重复单与超额 `INE.sc`；子进程打开 `core_v1/FROZEN.md` 与 `market-data/.../secret_2025.parquet` 均触发 `AUDIT_BLOCKED_FORBIDDEN_PATH`，`socket.connect(("1.1.1.1", 80))` 与 `create_connection` 均触发 `NETWORK_SOCKET_FORBIDDEN`（轨迹落盘 `4` 条 `blocked=true`） | `PASS` |
| `RT02A-CE-07` | `test_07 / test_08` 跳空穿损优先于棒内 `+2R` 与多空镜像：同根 K 开盘跳空穿初始止损（`-1.5R`）后棒内反弹至 `+2.5R` | 多空两侧均优先在开盘价以 `sl_gap` 离场，`ret_r = -1.5`（多空差 `0.0`），未误触发 `+2R` 或 `sl_intrabar_retrace` | `PASS` |
| `RT02A-CE-08` | `test_17` 报告数字防篡改（纯数字 `777.88`、行内反引号 `` `+123.45R` ``、负小数 `-9.87`）+ 独立全量 AST 零泄漏 | 洁净报告 `ok=True`；`3` 种篡改全部被拦截并返回精确缺失列表 `['777.88'] / ['+123.45'] / ['-9.87']`；AST `0` 违例 | `PASS` |

## 5. 核心证据文件逐项核查

1. **`evidence/file_access_trace.jsonl`（全量 `85` 行逐行审计）**：
   - 角色分布：`parent = 44`、`child_parquet_worker = 37`（含 `1` 次读取 `INPUT_MANIFEST.json` + `36` 次获批 `D10` `< 1704067200` Parquet 只读打开）、`sentinel_child_net = 1`（`blocked=true`）、`sentinel_child_open = 2`（`blocked=true`）、`sentinel_child_listdir = 1`（`blocked=true`）。
   - 越界核查：生产进程 `allowed=false` 事件数 `= 0`；实际打开禁区路径数 `= 0`（注：第 `1` 行 `<REPO>/e08_backtest/core_v1/tests/test_core_v1.py` 为静态 AST 只读审计且 `executed=False, imported=False`；第 `47` 行 `e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json` 为 `INPUT_MANIFEST.json` 显式登记的静态合约乘数/跳点对照表，不含行情载荷）；宿主个人路径泄漏 `= 0`。
2. **`evidence/assertions_17.json` 与 `evidence/core_compatibility.md`**：
   - `17/17` 合同均同时覆盖合成 `S` 夹具、`< 1704067200` 真实 `D10` 夹具与负例变异必败，无 `skip`、无猴补丁、无放宽容差。
   - **`test_02`**：在等交易分钟合成棒及真实主力单合约 `CZCE.OI305` / `DCE.p2309` 精确复现 `core_v1` `'585m'` 缺陷并修复为 `'240m'`；诚实披露无夜盘日盘品种 `DCE.lh` 纯时间戳为 `'1d'`、带元数据为 `'240m'`；实测 `ADV-01C-RT-01` 拦截 `3` 根迟发微棒，`55,966` 根实测微棒因果违例 `= 0`。
   - **`test_10`**：多年 `< 2024` `CZCE.OI`（`5/87`）与 `DCE.p`（`6/95`）及合成夹具（`2/30`）双分支非空 `0` 重叠，且 `strict_min3_deep_fan=False` 负例变异均泄漏 `dist_m20 <= 1.2`（`7 / 1 / 3` 笔）。
   - **`test_14`**：定量证明旧 `0.1002` 源于 `2,400` 棒×`8` 种子短窗有限样本标准误（`mean_se_x2_r = 0.110935`）；容差不仅未放宽反而收紧一倍至 `n_seeds=32, |mean_x2|<=0.05, |z|<=2.5, |mean_nostop|<=1e-12`，且正漂移 `+0.15 ATR/bar` 必败。
   - **`test_16` & `test_17`**：未导入 `live_monitor` 或 `e08_backtest.engine`，通过零 `core_v2` 导入的独立参考实现 `src/spec_reference.py` 完成 `506/506` 交易与 `3,000/3,000` 棒核对，并诚实声明 `live_monitor` 2026 实盘切换不在本单覆盖范围内。
   - **永久历史状态与脚注**：`checks.json`、`assertions_17.json`、`regression_diff.json`、`EXPOSURE.json`、`INCIDENT.md`、`core_compatibility.md` 与 `REPORT.md` 均完整保留 `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`（`executed=False`）与 `DCE.p` 脚注 `INC-E01-S2-01`（本单新增暴露 `= 0`）。
3. **`evidence/regression_diff.json`（`36` 次 Parquet 下推日志逐条核对）**：
   - `36/36` 条均属 `D10`（`CZCE.OI / DCE.p / INE.sc / SHFE.ni / DCE.jm / DCE.lh`），`post_2023_rows_materialized == 0`，`max_ts_shanghai <= 1703862000 < 1704067200`，`outcome_columns_projected == []`，仅投影白名单 OHLC + 时钟列。

## 6. 非阻断工程备忘（`ADV-02A-RT-01..05`，不阻断 `02a` 签收）

1. **`ADV-02A-RT-01`（运行时 `_AuditController` 非 `market-data` 仓库路径默认放行硬化）**：`InputManifestGuard` 已实行严格默认拒绝，但运行时 `sys.addaudithook`（`src/core_v2/guard.py` L684–L687）对非 `market-data`、非 `core_v1` 且不含禁用词的仓库内路径（如 `e08_backtest/engine.py`、`work/*`）返回 `repo_other_allowed`（记录但放行），对仓库外非 stdlib 路径返回 `system_or_external_runtime`（不记录）。本单 `85` 条全量轨迹确认无任何越界打开；建议 `EV03` 及后续实盘/成交桥将运行时 Hook 同步收紧为显式允许目录白名单。
2. **`ADV-02A-RT-02`（`ADV-CP1-GEM-01` 黑名单补全无下划线通用结局列名）**：`guard_raw_parquet_columns` 对请求列已实现白名单硬拦截（请求 `label / target / outcome / volume / open_interest` 均报 `UNWHITELISTED_RAW_COLUMN`），且对 `fp_* / d8 / y_label / ret_r / pnl / mfe* / mae* / future_* / outcome_*` 在文件 Schema 级即硬拒；但若原始文件 Schema 中存在未请求的裸列名 `label` / `target` / `outcome`（无 `_` 后缀），当前仅靠白名单不投影而未在 Schema 级主动报错。建议后续版本将其补入 `FORBIDDEN_OUTCOME_EXACT`。
3. **`ADV-02A-RT-03`（`D-75` 时段回退边界与 `test_14` 职责分工）**：`timeline.py:_active_trading_seconds_cn_futures`（L77–L118）与 `data.py:_clamp_bar_close_ts`（L274–L304）仅作无元数据历史 Parquet 的周期/收盘回退（未进入特征与入场计算，不违背 `D-75`），但在 `EV03` 及外盘/`7x24` 扩展中须强制上游提供显式 `bar_minutes` 与 `close_ts` 元数据；另 `test_14` 沿用 `core_v1` 入场后对偶反转 `_invert_bars_from_anchor`（未重算信号），故 `no_stop=True` 路径仅检验模拟与退出的对称零偏置，信号层防前视仍须由 `test_01`（含 1 棒偏移变异）独立把关，二者不可互相替代。
4. **`ADV-02A-RT-04`（`test_10` 边界 `1.200001` 与输出舍入精度说明）**：`check_minimal_3param_5ma` 沿用 `core_v1` 的 `low_bound = 1.200001`（`(1.2, 1.200001)` 存在 `1e-6` 防 IEEE-754 舍入抖动隔离带）与信号字典 `round(dist_m20, 3)`；在实测边界 `1.2 / 1.2001 / 1.75 / 1.7501` 均 `0` 重叠且多空镜像精确，仅提示若极端信号 `dist_m20 ∈ (1.200001, 1.200499)` 经 `round(..., 3)` 后会显示为 `1.2`，下游断言应优先读取未舍入值或保留 `>= 4` 位小数。
5. **`ADV-02A-RT-05`（`audit_python_sources_ast` 动态导入覆盖扩展）**：`guard.py:audit_python_sources_ast` 当前扫描 `ast.Import` / `ast.ImportFrom`，未覆盖动态 `__import__` / `importlib.import_module` 调用。本红队已独立完成静态+动态全量 AST 扫描（`src/core_v2/` `9` 文件与全 `src/` `17` 文件均 `0` 违例）；建议后续将动态导入检查并入 `audit_python_sources_ast`。
