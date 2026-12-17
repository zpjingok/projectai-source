# `LC5-EVO-D1.2 / 01c / EV01 扩量` 独立红队本地初审裁决报告（`INDEPENDENT_REVIEW_LOCAL.md`）

```text
工单标识         = LC5-EVO-D1.2 / 01c / EV01 扩量 (CP-1 收官子单 · D10 全 10 品种 60m + 同约已收 240m 父棒 asof · < 1704067200 · G0)
审查角色         = Subagent-RedTeam (redteam-01c · D-88 零历史共享全新空白上下文)
本地初审裁决     = PASS_LOCAL_REDTEAM
工程有效范围     = ACCEPT_LOCAL_EV01_01C_D10_BLIND_G0 (待 CP-1 云端 Gemini 终审签收)
科学结论状态     = CALIBRATION_NOT_RUN / LABELS_UNTOUCHED / SUBBRANCH_BLIND_STOPS_AND_HOLDS_ENFORCED
下一步执行权限   = NEXT_NONE (到达 CP-1 必审关口，按 D-88 硬停机交云端 Gemini 终审)
先验封条路径     = work/evo_ev01_01c_d10_v1/REDTEAM_PRIOR_SEAL.json
先验封条 SHA-256 = cd9e5851fb647dcdf410c0e3545cc2da578c43d6154f0cfe1493a039515d9971 (13,462 B · sealed 2026-12-17T18:47:05Z / mtime 2026-12-17T18:47:52Z)
送审压缩包路径   = work/evo_ev01_01c_d10_v1/EV01_01C_REVIEW.zip
送审包外层指纹   = 23e51bd7222b240d11d9d2bf848079d16471695ca3f00caadba3c4d0633aad90 (261,680 B < 50 MiB · 31 entries)
包内清单指纹     = b8139fc0937a2362626ed55485a7351ce84a1c5c2c6576da5842fec12dfdffdb (ARTIFACT_MANIFEST.json · 30/30 files exact)
本地大表指纹     = b30c4220baa925cec72751a1a69ba038564e06128b2011e0b8221c95570c6153 (d_only_local/clock_edges.parquet · 11,866,079 B · 268,460 rows · gitignored)
```

---

## 1. 隔离边界与「先封存、后开包」程序合规声明

1. **零共享历史与先验物理封存**：`redteam-01c` 以零共享会话上下文启动。在读取消息板 `#4`（`builder-01c` 结单帖）及检查/解压 `work/evo_ev01_01c_d10_v1/` 内任何制品前，**仅只读** `handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md`（§3–§4 `EV01`, §8）、`handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md`（§1.3, §3, §12.3）与 `work/LC5_EVO_CHECKPOINT_GATE.md`（§I–§III），独立推导 `D10` 扩量数学不变量并设计 `7` 组挑刺对抗反例（`RT01C-CE-01..07`），落盘封存至 `work/evo_ev01_01c_d10_v1/REDTEAM_PRIOR_SEAL.json`（SHA-256 `cd9e5851fb647dcdf410c0e3545cc2da578c43d6154f0cfe1493a039515d9971`）。
2. **宿主禁区零触碰**：全程 `0` 次读取、`stat`、`ls`、`du`、`find` 或 `glob` 任何禁区路径（`market-data/`、`strategy-research-v2/`、`runs/` 含 `runs/evolution_ledger.jsonl`、`live_monitor/`、`quant_lib/`、`e08_backtest/`、`work/evo_ev00_sandbox_v1/`、`work/evo_ev00_sandbox_v2/`、`work/dual_route_sandbox_v1/` 及 `.gemini/antigravity/brain/` 日志）。
3. **只读保护与临时目录清理**：未修改或删除 `work/evo_ev01_01c_d10_v1/` 与 `work/evo_ev01_01b_pilot_v1/` 任何既有文件；仅在 `work/evo_ev01_01c_d10_v1/` 新增 `REDTEAM_PRIOR_SEAL.json` 与本报告 `INDEPENDENT_REVIEW_LOCAL.md`；隔离重放目录 `/tmp/ev01_01c_rt_replay` 已于完成核验后物理删除（`TMP_REPLAY_DELETED=True`）。

---

## 2. 验证证据层级三分表（`REPLAYED` vs `ARTIFACT_ONLY` vs `UNVERIFIED`）

| 证据分级 | 覆盖范围与独立核验手段 | 结论 |
| :--- | :--- | :--- |
| **`REPLAYED`**（本机纯标准库双次离线重放 + 独立求解器 + 全量 `268,460` 行 Parquet 直查） | ① `EV01_01C_REVIEW.zip` 安全审计（`261,680 B`、`31` 条目、`0` 软链、`0` `..` 穿越、`0` `/Users/` 或 `/home/` 个人路径、`0` `.parquet/.npz/.npy/.pt/.pkl/.csv`）与 `ARTIFACT_MANIFEST.json` `30/30` 文件 SHA-256/字节数核对；<br>② 全部 `7` 个 `.py` 文件 AST 静态导入审计（`0` `e08_backtest / quant_lib / data_adapter` 导入）；<br>③ 在 `/tmp/ev01_01c_rt_replay/{replay_1,replay_2}` 空环境（`PATH=/usr/bin:/bin`）使用 `/usr/bin/python3 -B` 双次执行 `commands.txt` 全部 `4` 条命令（`13/13` 单测、`verify_01c.py verify`、`16/16` 内置防篡改、`render_report.py` 与 `evidence/REPORT.md` 逐字节 `diff -u` 零差异），两次重放前后目录快照与标准输出 `100%` 一致；<br>④ 针对解压 `src/` 直接执行预封存的 `7` 组红队对抗反例 `RT01C-CE-01..07`（全部 `17` 个子变异攻击 `100%` 触发硬拦截）；<br>⑤ 直读本地 `d_only_local/clock_edges.parquet`（验证 `.gitignore:73` 物理排除、SHA-256 `b30c4220...`、`11,866,079 B`、`268,460` 行、`44` 列双名单零 `Y`/价格列），从逐行记录独立重算全部 `331` 段、`80` 个品种×年份格、`50` 个品种×折格、`3,350` 锚定 / `3,314` 纯折内 `32` 棒块（`36` 跨折块精确打标）、`321` 次换月 `±8` 棒窗口（`5,136 / 107,685`）及 `9` 新增品种 × `3` 类实物边缘样本（`45/45` 条逐键命中），验证夜盘跨午夜（`INE.sc` `02:30`、`SHFE.ni/sn` `01:00`）与晚上市纯日盘（`DCE.lh` `>=2021` `09:00–15:00`）；<br>⑥ 直读上游只读 `work/e01_data_bridge_v1/evidence/{capacity.json,coverage.json,cache_coverage_and_nan_inventory_step3.json}` 与 `work/evo_ev01_01b_pilot_v1/evidence/{coverage_by_fold.json,cost_envelope.json}` 完成 `100%` 整数与分位数对拍；<br>⑦ **不调用施工方任何函数**，用独立 `math.erfc` + 二分法逆正态从头编写 `MDE` 求解器，重算全部 `180` 条连续 `G3` + `240` 条二元 `G1` `MDE` 曲线及 `0.25δ..3.00δ` 阶梯（最大舍入差 `<= 5.00e-07`）与 `§3.4` 全部 `5` 项 `BLIND_STOP / HOLD`；核对 `10` 品种及合并池全年份全分位 `0 < 0t < 1t < 2t` 严格单调；<br>⑧ 核对 `ATTEMPT_LEDGER.jsonl` 预注册时序（`seq=0 < seq=1 < seq=2 < seq=3`）、`30` 份非禁区受保护文件磁盘实测哈希不变，以及 `01b + 01c` 预算与 `CP-1` 云端预留余量。 | **100% 通过** |
| **`ARTIFACT_ONLY`**（基于封存清单与前后快照审计，未直触宿主禁区路径） | ① `INPUT_MANIFEST.json` 与 `evidence/data_access_log.jsonl`（`362` 条只读下推记录：`331` 个主力合约 Parquet + `20` 个指数 `60m/240m` Parquet + `10` 份 `cont_quotes` 日历 + `1` 份静态 `cost_table.json`，全部 `post_2023_rows_materialized == 0`、`non_d10_rows_materialized == 0`、`outcome_columns_projected == []`）；<br>② 位于红队宿主禁区内的 `6` 份受保护文件（`runs/evolution_ledger.jsonl` `319` 行、`e08_backtest/.../cost_table.json`、`work/evo_ev00_sandbox_v1/*`、`work/evo_ev00_sandbox_v2/*`）通过 `PROTECTED_BEFORE.json["files"] == PROTECTED_AFTER.json["files"]` 校验零改动，红队自身严格不 `stat`/不读取该 `6` 份路径。 | **契约自洽，零越界** |
| **`UNVERIFIED`**（依硬隔离规则物理禁触或依 `G0` 盲检阶段定义留待下游） | ① 未重新打开 `market-data/tq-pro-archive/` 原始 `1m/5m` 商业行情重做日内聚合（由 `E01` 已验收 `107,685` 活跃棒 & `160/160` 指标覆盖率 + `01b` `CZCE.OI` 切片 `100%` 精确对拍锚定）；<br>② 真实 `D` 域标签基率 `π`、`H32` 四态比例与配对差组内相关 `ICC(Δ)`（`G0` 阶段制度性严禁读取真实 `Y`，留待下游科学单在 `<= 2019` 纯训练侧 `P0/P1` 预检）。 | **符合 `D-88` 与 `EV01` 边界** |

---

## 3. 核心数学对账与上游一致性核验摘要

### 3.1 `D10` 全量互斥首拒守恒与跨层可加性（`REPLAYED`）
- **分段源棒守恒（`331` 段，`< 1704067200`，实测 `max_close_ts = 1703862000`）**：
  `268,460 (segment_source_bars) == 107,092 (ELIGIBLE_U60_BASE) + 0 (REJ_01) + 138,761 (REJ_02 主力前自有预热) + 22,014 (REJ_03 换月后同约尾巴) + 0 (REJ_04) + 593 (REJ_05 首段<60棒自有预热) + 0 (REJ_06)`。
- **活跃主力时间轴与双向端点守恒**：
  `107,685 (active_main_source_bars) == 107,092 (eligible) + 593 (REJ_05)`；唯一 `(symbol, close_ts)` 活跃键 `= 107,685`（`0` 重复）；双向候选端点 `215,370 == 214,184 (eligible) + 1,186 (rejected)`。
- **三维分块与跨折零泄漏（`ADV-01B-RT-01`）**：
  - 按品种首棒锚定 `32` 棒无重叠块：**`3,350`** 块（五折依次 `1456 + 414 + 493 + 495 + 492 == 3,350`，跨折共享块 ID `= 0`）；剔除 `36` 个跨折边界块后纯折内块 **`3,314`**（`1447 + 405 + 485 + 485 + 492 == 3,314`）；`H32 + 4` 棒净空纯折内块 **`3,244`**。
  - `symbol × 30d` 日历块：**`809`**（五折 `331, 108, 130, 120, 120`，单折最小 `108 >= 100`）。
  - 跨品种同步 `30d` 日历块：**`98`**（五折 `49, 12, 13, 12, 12`，`4` 个验证年合计 `49`）。

### 3.2 与 `E01` 及 `01b` 只读权威基线 `100%` 对拍（`REPLAYED`）
- **`E01` 对拍**：`107,685 / 107,685` 活跃评估棒、`215,370 / 215,370` 双向端点、`80/80` 品种×年份格、`160/160`（`10` 品种 × `STRICT/LEGACY` × `8` 指标）有效计数与 `<60%` `HOLD` 标记 `100%` 精确相等；`E01/E02` 第 2 层 `18` 个 `HOLD` 槽位及哈希 `08cfe8334059840f7f3b9503932bdee7039dd2e5f0d6a9713fd1b0b41bb9b501` 原封不动保留（`u_pool_backfill_forbidden_enforced = True`）；`DCE.p` 显式保留 `INC-E01-S2-01` 历史隔离脚注且 `ev01_01c_new_post_2023_exposure == 0`。
- **`01b`（`CZCE.OI`）增量不变性对拍**：`coverage_by_fold.json` 中 `CZCE.OI` 全期（`12,375` 活跃 / `12,315` 合格 / `385` 锚定块 / `381` 纯折内块）、全部 `8` 年、全部 `5` 折共 `11` 组核心守恒字典与 `01b` `100%` 相等；`cost_envelope.json` 中 `CZCE.OI` 全期与全部 `8` 年分位数及 `7/7` 共有静态常数与 `01b` `100%` 相等（`01c` 仅在 `static_cost_constants` 新增派生说明字段 `fee_max_conservative_ticks = 0.4`）。

### 3.3 换月 `±8` 棒盲统计、父棒 `asof` 因果性与缺长历史回退（`REPLAYED`）
- 全 `268,460` 行 Parquet 逐行断言通过：凡 `has_closed_parent_240m == True` 均满足 `parent_240m_close_ts <= parent_240m_available_ts <= close_ts < 1704067200`（`0` 前视）；凡 `has_atr240_strict == False` 均满足 `log_atr60_over_atr240 is None`（`0` 伪零填补）；合格池内 `1,982` 根缺 `ATR240` 棒走 `V0_SHORT_WINDOW_FALLBACK`、`2` 根走 `FREQ_PRIOR_FALLBACK`，`0` 根被硬筛踢出 `U` 母池。
- 全池 `321` 次主力切换（`331 - 10`）窗口活跃棒 `5,136 / 107,685`（`4.7695%`），跨合约拼棒 `= 0`；新增 `9` 品种 × `3` 类实物脱敏边缘样本（共 `45` 条记录）均在 `clock_edges.parquet` 逐键核实命中。

### 3.4 独立 `MDE` 求解器、`§3.4` `BLIND_STOP / HOLD` 与静态成本包络（`REPLAYED`）
- **纯 `S` 域参数化 `MDE` 独立复算**：`real_y_used == False`、`formal_power_claimed == False`。红队独立求解器复算全部 `180` 条连续 `G3` 与 `240` 条二元 `G1` 曲线（最大浮点舍入差 `5.00e-07`）。在代表情景 `m=6, σ=1.0 ATR60, π=0.25, ICC=0.20` 下：
  - 按品种 `32` 棒块（`4` 外折 `1,894` 块，`N_eff = 8,418.6567`）：`G3` 拒零 `MDE = 0.03526416 ATR60`、达 `0.05` 实质门 `MDE = 0.05917266 ATR60`（首个达标档 `1.25δ`，最高未达档 `1.00δ`）；`G1 ΔAUC` 达 `0.01` 门 `MDE = 0.02350944`（首个达标档 `2.50δ`，最高未达档 `2.00δ`）。
  - 三口径最保守包络（受限于跨品种同步 `30d` 块，`4` 外折仅 `49` 块、均长 `1,238.06` 棒/块）：在 `ICC = 0.20` 假设下 `N_eff` 压缩至 `244.21`，`G3` 达门 `MDE = 0.20704863 ATR60`、`G1` 达门 `MDE = 0.13803242`（至 `3.00δ` 均未达 `80%` 检出率，已如实披露且未粉饰）。
- **主干放行与 `5` 项子支 `BLIND_STOP / HOLD` 核实**：
  - 合并 `D10` `U_60m` 主干满足 `>= 1,000` 总块（`3,350 / 3,314`）、单折 `>= 500` 事件（最小 `13,314`）、单折 `>= 100` 独立组（`32` 棒块最小 `414 / 405`，`symbol×30d` 最小 `108`），裁定可进入 `U20 / EV10–16` 工程与预检。
  - `5` 项容量/覆盖不足子支已全部显式标记 `BLIND_STOP / HOLD`：① 单年跨品种同步 `30d` 独立 `>=100` 组门（`12–13 < 100`）；② 不合并单品种独立晋升（单品种总块 `<=470 < 1,000`、单折 `<=75 < 100`，`CZCE.SA / DCE.lh` 早年 `<500` 棒）；③ 第 1 层 `60m MA600 / dMA600` 独立层（`50.93% < 60%`）；④ 第 2 层 `E01/E02` `18` 个 `HOLD` 旧槽位；⑤ 块级稀有事件 `π <= 0.05` 条件预检门（`20.7 < 100` 稀有块/折）。
- **静态因果成本包络**：`future_prices_used == False`；全 `10` 品种及 `D10` 合并池在全期与各活跃年份的全部 `9` 个分位/均值统计量上严格满足 `0 < cost_0t < cost_1t < cost_2t`（合并中位数：`0t/ATR60 = 0.00829530`、`1t/ATR60 = 0.03488090`、`2t/ATR60 = 0.05974876`）。

---

## 4. 预封存红队挑刺反例（`RT01C-CE-01..07`）实测结果

| 反例 ID | 攻击向量设计（封存于 `REDTEAM_PRIOR_SEAL.json`） | 实测拦截异常码 | 结果 |
| :--- | :--- | :--- | :--- |
| **`RT01C-CE-01`** | 注入锁定 `T5` 品种（`CFFEX.IM2403` / `GFEX.lc`）及右开边界越界时间戳 `close_ts == 1704067200`（`<=` 冒充 `<`） | `FORBIDDEN_TRANSFER_T5_SYMBOL`、`POST_2023_CUTOFF_BREACH` | **PASS（硬拦截）** |
| **`RT01C-CE-02`** | 抹除 `DCE.p` `INC-E01-S2-01` 历史隔离脚注；将 `E01/E02` `18` 个 `HOLD` 槽位篡改为 `17` 企图借 `U` 回补 | `MISSING_DCE_P_INC_E01_S2_01_FOOTNOTE`、`E01_18_HOLD_SLOTS_VIOLATION` | **PASS（硬拦截）** |
| **`RT01C-CE-03`** | 跨品种零和漂移（`CZCE.OI +1`、`CZCE.SA -1` 维持 `107,685` 总数不变）；单格重复计入首拒桶破坏互斥守恒 | `CZCE_OI_01B_PARITY_BROKEN`、`CONSERVATION_IDENTITY_BROKEN` | **PASS（硬拦截）** |
| **`RT01C-CE-04`** | 迟发 `240m` 父棒 `parent_available_ts > child_close_ts` 与未收父棒前视；跨合约拼接 `TR` / 异约父棒 / `<60` 自有棒伪造合格 | 迟发父棒回退上一已发布父棒 + `UNCLOSED_PARENT_LOOKAHEAD`、`CROSS_CONTRACT_PARENT_FORBIDDEN`、`CROSS_CONTRACT_SPLICE`、`REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60` | **PASS（硬拦截）** |
| **`RT01C-CE-05`** | 将缺 `ATR240/MA600` 的 `ATR60` 合格棒从 `U` 母池硬筛删除，或对缺 `ATR240` 棒填伪零 `0.0` | `SUBDOMAIN_MISSING_DROPPED_FROM_U_POOL`、`FAKE_ZERO_ON_MISSING_ATR240` | **PASS（硬拦截）** |
| **`RT01C-CE-06`** | 注入跨折共享 `32` 棒块 ID（`cross_fold_shared > 0`）或破坏五折 `32` 棒块可加性 | `CROSS_FOLD_BLOCK_OVERLAP`、`BLOCK_PARTITION_NOT_ADDITIVE` | **PASS（硬拦截）** |
| **`RT01C-CE-07`** | 篡改 `real_y_used = True`；把未校正 `m=1` 塞入 `m=6` `MDE` 槽位；抹除单品种 `BLIND_STOP/HOLD`；令 `SHFE.sp` `0t == 1t` 破坏摩擦单调性 | `MDE_CLAIMED_REAL_Y_OR_FORMAL_POWER`、`MDE_CONTINUOUS_CURVE_MISMATCH`、`SEC3_4_BLIND_STOP_GATE_VIOLATION`、`COST_NON_MONOTONIC` | **PASS（硬拦截）** |

---

## 5. 治理时序、预算审计与非阻断下游备忘（`ADV-01C-RT-01..04`）

1. **预注册时序与预算合规**：
   - `ATTEMPT_LEDGER.jsonl` 严格满足因果顺序：`seq=0` 预注册锁协议（`2026-12-17T18:17:53Z`，`0` 行情读取）`< seq=1` `1.21%`（`4/331` 段）独立计时外推（`18:35:45Z`，`0.2173 s`）`< seq=2` 主运行（`18:36:43Z`，`19.10 s`）`< seq=3` 二次重放 `10/10` 产物逐字节一致（`18:37:04Z`，`18.92 s`）。
   - 资源消耗：`01b + 01c` 两步 Builder 实测沙盒墙钟合计 `20.0349 + 25.0921 = 45.1270 min`、保守双核核时上限 `0.6678 + 0.8364 = 1.5042 核时`；即便按 `01b` 全额 `S` 子限（`60.00 min / 2.0000 核时`）加 `01c` Builder 与 `redteam-01c` 预留上限（`15.00 min / 0.5000 核时`）从严计入，合计亦仅为 `100.0921 min <= 180.00 min`、`3.3364 核时 <= 12.0000 核时`，扣除 `01a`（`32.52 min / 0.8350 核时`）后为 **`CP-1` 云端 Gemini 终审保留 `>= 107.39 min`（合同要求 `>= 27.48 min`）与 `>= 11.83 核时`（合同要求 `>= 3.1650 核时`）**。
2. **非阻断下游工程与统计备忘（零当前数据缺陷，供 `U20 / EV10–16` 吸收）**：
   - `ADV-01C-RT-01`：`core_contracts.resolve_asof_parent_240m` 与全量 `268,460` 行 `clock_edges.parquet` 均严格满足 `parent_240m_available_ts <= close_ts`，但离线脚本 `verify_01c.py` L255 仅检查了 `parent_240m_close_ts <= close_ts`；后续离线校验器建议同步断言 `parent_240m_available_ts <= close_ts`。
   - `ADV-01C-RT-02`：离线 `verify_01c.py` 对 `01b` `CZCE.OI` 与 `E01` `18` 个 `HOLD` 槽位仅锁了总计数而未内嵌上游哈希常量（在线 `run_d10_01c.py` 与本次红队已对上游原件完成 `100%` 全字段核验）。
   - `ADV-01C-RT-03`：本地 `d_only_local/clock_edges.parquet` 中 `fold` 为逐棒字段，`36` 个跨折边界 `32` 棒块已精确标记 `block_32_straddles_fold == True`；下游 `U20` 读取该表切分训练/验证折时，必须按锚定折整簇隔离 + `h32_fold_purged_plus4_ub` 净空剔除（`3,244` 块）或过滤 `block_32_straddles_fold == False`（`3,314` 块），严禁按逐棒 `fold` 拆开同一 `d10_block_32_uid`。
   - `ADV-01C-RT-04`：三口径重采样中跨品种同步 `30d` 块（`4` 外折 `49` 块、均长 `~1,238` 棒/块）在原始结局高相关（如 `ICC = 0.20`）下 `MDE` 显著放大；下游 `U20 / EV10–16` 在 `<= 2019` 纯训练侧 `P0/P1` 预检时须估计**配对差额 `C_i - B_i`**（而非原始结局）在同步 `30d` 块内的真实残余 `ICC`，并核查 `G3` `5%` 报警率下每年配对独立组数是否稳定 `>= 100`。

---

## 6. 最终本地红队裁决

- **裁决**：**`PASS_LOCAL_REDTEAM`**
- **关口动作**：`01b` 与 `01c` 本地双隔离闭环已全部完成。依 `D-88`（`work/LC5_EVO_CHECKPOINT_GATE.md` §I `CP-1`），立即执行 **`NEXT_NONE` 到站硬停机**，由 `@coordinator` 核对无大二进制文件后推送 GitHub 并移交云端 Gemini 进行 `CP-1` 独立终审。
