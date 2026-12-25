# `D-88` · `LC5-EVO-D1.2` 纯 Antigravity 双隔离 Subagent 本地闭环与五大云端 Gemini 必审关口表

- **生效日期与基线**：`2026-12-17`（更新于 `2026-12-18`）｜ 基线合同锚点 `origin/codex/stop-r2p1-closure-archive @ ac93aefb6fe14dd1941b3144b2221b010fc1f209` ｜ **`CP-1 = ACCEPTED_BY_CLOUD_GEMINI @ df29943b`** ｜ **`CP-2 = ACCEPTED_BY_CLOUD_GEMINI @ 787ee7f8`** ｜ **`CP-3 = ACCEPTED_BY_CLOUD_GEMINI @ a136a195`** ｜ **`CP-4 = ACCEPTED_BY_CLOUD_GEMINI @ c264fe5a`** ｜ **`CP-5 = PENDING_CLOUD_GEMINI_FINAL_SIGNOFF`**（`NEXT_AUTHORITY = NEXT_NONE`；结案等级 `NO_CANDIDATE / RESEARCH_ONLY`）
- **运行机制**：全程 **0 Codex 额度依赖**；关口内部由 Antigravity `/swarm` 派生职责物理分离的 **`Subagent-Builder`**（独占目录施工）与 **`Subagent-RedTeam`**（零历史共享的全新空白上下文红队初审）完成本地闭环；**未到关口本地闭环流转，一到关口立即硬停机（`NEXT_NONE`）、推送 GitHub 并输出可复制给云端 Gemini 的独立终审提示词**。

---

## 一、永久锁定的「五大云端 Gemini 必审关口」

| 关口 ID | 覆盖工单范围 | 本地双隔离闭环要求 | 到站动作与放行权限 |
| :--- | :--- | :--- | :--- |
| **`CP-1`**（`ACCEPTED_BY_CLOUD_GEMINI @ df29943b`） | **包 `01` 收官（已闭环归档）**：`01a_rev2 / EV00` + `01b`（`CZCE.OI` `60m` `< 1704067200`）+ `01c`（`D10` 全 `10` 品种 `60m` `< 1704067200` 盲容量与纯 `S` 参数化 `MDE`） | 已完成本地双红队签收与云端双次空目录重放终审（`ACCEPT_EV01_PACKAGE_01_BLIND_G0`；`D10` 主干达门、`5` 个子支 `BLIND_STOP/HOLD`、`0` 修复项） | **已通过并归档只读**（包 `01` 预算关账，不跨包结转；已解锁 `CP-2`） |
| **`CP-2`**（`ACCEPTED_BY_CLOUD_GEMINI @ 787ee7f8`） | **包 `02` 收官（已闭环归档）**：`02a / EV02`（`work/evo_ev02_core_v2_isolation_v1/src/core_v2/` `17/17` 等价隔离与父子开文件审计）+ `02b / EV03`（`work/evo_ev03_fill_bridge_v1/` `FILL_BRIDGE_G0` 真实成交桥、`6,425` 笔 `50` 位 `Decimal` 零残差守恒、双口径 `0t/1t/2t` 严格单调与 Top-3 跳空穿仓手算核验） | 4 棒本地串行双红队与云端空白双目录离线重放、`7/7` 云端对抗反例（`CP2-GEM-CE-01..07`）全部通过（`0` 阻断；前置草案 `@ 9d260d72` 永久只读封存、沉没 `87.85 min / 0.5202 core-h` 透明入账；包 `02` 正式 `69.7339 min / 2.3245 core-h`，全口径 `157.5839 min / 2.8447 core-h`）；云端附 `2` 条非阻塞加固 `ADV-CP2-GEM-01..02` | **已通过并归档只读**（纯 `G0` 认证 `6` 项能力、`7` 项未认证动作保持 `BLOCKED`；包 `02` 关账；当前 `NEXT_NONE`，待云端 Gemini 签发 `CP-3` 工单） |
| **`CP-3`**（`ACCEPTED_BY_CLOUD_GEMINI @ a136a195`） | **最早科学答案段（已闭环归档）**：容器 `3A`（`U20` 母基准）+ 容器 `3B`（包 `03` `EV10 / EV11 / EV12 / §10.3`）+ 容器 `3C`（包 `04` `EV16` + `3` 张分解表） | 6 棒串行三红队与云端空白双目录离线重放、`49/49` Wilson 复算、`63/63` 内置篡改 + `4/4` 云端重签语义篡改全过（`0` 阻断；`m_U=6` `0/6` 拒绝；`runs/evolution_ledger.jsonl` 前 `319` 行不变并追加 `320..331` `trial_id 411..422`） | **已通过并归档只读**（`EV20 / EV32 / EV22` 依 `D1.2 §2.3` 裁定 `STOPPED_BY_UPSTREAM`；当前 `NEXT_NONE`，待云端 Gemini 签发 `CP-4` 工单） |
| **`CP-4`**（`ACCEPTED_BY_CLOUD_GEMINI @ c264fe5a`） | **跨周期与行动层段（已闭环归档）**：`4A` 包 `05`（`EV14_FAIL_CERTIFIED`、`EV13_DEFERRED`）+ `4B` 包 `07`（`EV30_6_OF_6_G0_CERTIFIED`）+ `4C` `X20`（`|D|=8` `0/8`、`X20_DIAGNOSTIC_CONTROL_ONLY_CERTIFIED`）+ `4D` 包 `06`（`EV21_P1_UNDERPOWERED_NO_UNBLIND_CERTIFIED`、`m_action=12` `0/12`）；`EV20 / EV32 / EV22` 保持 `STOPPED_BY_EV16_RISK_GATE` | 8 棒串行四红队与云端空白双目录离线重放、`66` 条 Wilson 复算、`10,802` 条访问轨迹审计、`4/4` 云端重签语义篡改全过（`0` 阻断；`runs/evolution_ledger.jsonl` 前 `319/331` 行不变并追加 `332..341` `trial_id 423..432`）；云端附 `2` 条非阻塞卫生提示 `ADV-CP4-GEM-01..02` | **已通过并归档只读**（包 `09–12` 依前件不足裁定停跑阻塞登记；当前 `NEXT_NONE`，待云端 Gemini 签发 `CP-5` 工单） |
| **`CP-5`**（`PENDING_CLOUD_GEMINI_FINAL_SIGNOFF`） | **总账与提前研究结案段**：容器 `5A`（`work/evo_pkg13_ev37_master_archive_v1/` `EV37` `29` 卡主总账、包 `09–12` 法定阻塞登记、`6` 类排除账、无环 `DAG` 与 `15` 官方沙盒实时哈希注册表）→ 容器 `5B`（`work/evo_p55_rc2p1_early_closure_v1/` `V40–V43` `0` 胜者门控、`S` 域纯标准库 `WRC/SPA` `S1..S4` 基准与 `P55` `NO_CANDIDATE / RESEARCH_ONLY` 提前研究结案证书；`0` 触碰 `A24 / T5 / OOT_2025 / Vault_2026`） | 4 棒串行闭环全部 `PASS_LOCAL_REDTEAM`（`0` 阻断、`0` 备忘；`real_market_parquet_opens = 0`、`outer_unblinded = 0`、`ADV-CP4-GEM-01/02` 全通过；`runs/evolution_ledger.jsonl` `L1..319/331/341/343` 四重前缀守恒并只追加 `L342..345` `trial_id 433..436` 共 `345` 行） | **已达终局硬停机（`NEXT_NONE`）** → `git push` → 交云端 Gemini `CP-5` 终局签收与 ZPJ 归档（`auto_unblind_2025 = False`、`shadow = False`、`prod = False`） |

---

## 二、Antigravity 内部双隔离 Subagent 硬规则（0 Codex 依赖）

1. **备案口径确认**：
   - `01b` 单品种由笔误 `RB` 更正为 `D10` 首品种 **`CZCE.OI`**、基线锚定 **`ac93aefb`** 已获 ZPJ 书面批准并在云端 Gemini 同步备案，不视为授权冲突。
   - `01a_rev2`（`@ 161900c5`）已获云端 Gemini `ACCEPT_INTERFACE_ONLY`（备忘 `ADV-EV30-01` 留待 `EV30+` 按品种释放 `held_symbols`）。
2. **`Subagent-Builder`（施工员）**：
   - 仅在对应独占新目录写码，运行前先落盘 `AUTHORIZATION.md / PROTOCOL.json / INPUT_MANIFEST.json` 并执行独立 `1%` 计时预估，完成双次确定性重放并封包轻量 `*_REVIEW.zip`。
   - 大二进制 `.npz / .parquet` 一律遵守 `.gitignore`，禁入 `.zip`、禁入 Git，单文件 `< 50 MB`。
   - 保持 `AGENTS.md`、`handoff/`、`work/evo_ev00_sandbox_v1/`、`work/evo_ev00_sandbox_v2/`、`work/e01_data_bridge_v1/` 等已完成目录及 `319` 行 `runs/evolution_ledger.jsonl`（`G0` 工程单不写科学试次）原字节只读不动。
3. **`Subagent-RedTeam`（全新空白上下文红队初审员）**：
   - 必须由 `/swarm` 派生**零历史共享（不传 `fork`）**的全新空白上下文 Subagent，严禁读取 Builder 会话转录或思考日志。
   - **先封存再开包**：在读取或解压目标 `*_REVIEW.zip` 之前，先只读 `EVOLUTION_ADDENDUM_D1_2.md` §3–§4 与 `BLUEPRINT_RC2_1.md` 落盘封存独立期望与 `>= 3` 个挑刺对抗反例（记 UTC 时间戳与 SHA-256 至 `REDTEAM_PRIOR_SEAL.json`）。
   - **隔离空目录离线重放**：将 `*_REVIEW.zip` 解压至独立空目录离线重放全部单测、守恒对账、防篡改变异与自编挑刺反例，逐项核对守恒账与零越界，落盘 `INDEPENDENT_REVIEW_LOCAL.md`。
4. **自动流转与熔断**：
   - RedTeam 查出真实契约/数学/越界缺陷则派 Builder 新建 `_v2` 目录修复（旧版保留只读，每步最多自动修 `2` 轮，`2` 轮不过立即停机汇报）。
   - `01b`（`CZCE.OI`）经 RedTeam 本地初审通过后，立即按第三节内置工单启动 `01c`（`D10` 扩量）。

---

## 三、`CP-1` 内置 `01c`（`LC5-EVO-D1.2 / 01c / EV01 扩量`）冻结施工单

- **独占新建与写入目录**：`work/evo_ev01_01c_d10_v1/`（保持 `work/evo_ev01_01b_pilot_v1/` 及全部上游目录只读不动）。
- **数据范围与硬禁区**：
  - 仅经只读 `E01` 隔离桥读取 `RC2.1 §1.3` 获批 **`D10` 十品种（`CZCE.OI, CZCE.SA, DCE.jm, DCE.lh, DCE.p, INE.sc, SHFE.ni, SHFE.ru, SHFE.sn, SHFE.sp`）、`60m` 周期（及仅用于同约已收父棒 `asof` 对拍的同品种同约 `240m`）、`< 1704067200`（`2016–2019` 起训折、`2020–2023` 四个年度外折）** 的因果前缀与隔离索引元数据；扩层时复用 `01b` 已验 `CZCE.OI` 映射并复核新增 `9` 个品种映射汇总为完整 `D10` 表；涉及 `DCE.p` 显式保留 `INC-E01-S2-01` 历史隔离脚注；已知 `E01/E02` `18` 个缺口原样保留；长均线或 `ATR240` 历史不足子域不得硬筛全池。
  - **绝对禁区（触碰即 `INVALID`）**：严禁读取 `>= 2024`、`T5`、非 `D10` 品种、`H20` 剔除池、`MT4`、手绘卡、`RUN_REGISTRY`；严禁计算或输出任何未来价格路径、`H32` 真实急逆率、四态比例、正负样本率、持仓盈亏、交易可拆手数或任何外折真实标签。
- **必交 4 项核心产物**：
  1. `evidence/coverage_by_fold.json`（`D10` `10` 品种 × `2016–2023` 逐年逐键互斥首拒全量守恒账、无重叠 `32` 棒块独立容量上界、换月 `±8` 棒可用时点占比、与 `E01` 全 `10` 品种 `107,685` 根 `U_60m` 评估棒 `100%` 整数对拍）。
  2. `evidence/clock_edges_audit.json`（本地 `d_only_local/clock_edges.parquet` 物理排除在 Git 与 `.zip` 外，在 `clock_edges_audit.json` 记精确 SHA-256、行数、列字典，并对新增 `9` 品种补齐换月切换、迟发/未收 `240m` 父棒、缺长历史回退对拍，含跨夜盘至 `01:00 / 02:30` 的 `INE.sc / SHFE.ni / SHFE.sn` 及无夜盘晚上市 `DCE.lh` 实物核对）。
  3. `evidence/detectable_effect.json`（严格使用纯 `S` 域预设覆盖、事件率、组内相关 `ICC` 与方差情景网格，禁从 `D` 偷算真实基率；给出 `D1.2 §8` 校正预算含 `Holm m` 下的 `MDE` 曲线——首个达标档、区间与不达标档；若任一子支确定的容量上界低于 `D1.2 §3.4` 必要门，如实标记 `BLIND_STOP` 与科学 `HOLD`）。
  4. `evidence/cost_envelope.json` + 标准 `RC2.1 §12.3` 全套治理证据、纯标准库离线重放与防篡改脚本、轻量 `EV01_01C_REVIEW.zip` 与 `EV01_01C_SUMMARY.md`。
- **预算硬顶**：`01b + 01c` 含各自 RedTeam 合计 `<= 180.00 min` 墙钟 / `<= 12.0000` 核时（包 `01` `M` 总额 `240.00 min / 16.0000 核时`，已扣 `01a` `32.52 min / <= 0.8350 核时`，为云端 Gemini `CP-1` 终审保留 `>= 27.48 min / >= 3.1650 核时`）。

---

## 四、`CP-3` 三大独立 `L` 档容器收官决算（`NEXT_NONE` · 待云端 Gemini 终审）

| 容器 | 独占目录 | Builder 墙钟 / 核时 | RedTeam 墙钟 / 核时 | 本地合计 / `L` 档上限 (`720 min / 72 core-h`) | 红队结论 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`3A` (`U20`)** | `work/evo_u20_mother_baseline_v1/` | `132.28 min / 5.803 core-h` | `~15.0 min / <0.30 core-h` | `147.28 min (20.5%) / 6.10 core-h (8.5%)` | **`PASS_LOCAL_REDTEAM`** (`0` 阻断) |
| **`3B` (包 `03`)** | `work/evo_pkg03_ev10_11_12_v1/` | `217.43 min / 12.558 core-h` | `8.2 min / <0.05 core-h` | `225.63 min (31.3%) / 12.61 core-h (17.5%)` | **`PASS_LOCAL_REDTEAM`** (`0` 阻断) |
| **`3C` (包 `04`)** | `work/evo_pkg04_ev16_shock_v1/` | `53.85 min / 2.658 core-h` | `~6.0 min / ~0.02 core-h` | `59.85 min (8.3%) / 2.68 core-h (3.7%)` | **`PASS_LOCAL_REDTEAM`** (`0` 阻断) |

- **`m_U = 6` 全族 Holm / Bonferroni (`1 - 0.05/6`) 裁决总表（`0/6` 拒绝）**：`EV16`（槽 4，`p = 0.445878`，`G2_SLOT_FAIL`）、`EV11`（槽 2，`p = 0.689016`，`G2_SLOT_FAIL`）、`EV10`（槽 1，`P1 CALIBRATION_FAIL 1,552/2,000`，`0` 外折揭盲，`p = 1.0`）、`EV13`（槽 5，`CP-4` 预留，`p = 1.0`）、`EV14`（槽 3，`CP-4` 预留，`p = 1.0`）、`SEC10_3`（槽 6，`DEFERRED_BUDGET`，`p = 1.0`）；非投票项 `U20`（`ΔAUC(U1-V1) = -0.000260`）、`EV12`（`KNOWLEDGE_ONLY`，`4/4` 折无稳定族退回连续描述）。
- **科学试验账本与保护边界**：`runs/evolution_ledger.jsonl` 共 `331` 行（`227,694` B，SHA-256 `8df1cd39aeedb36a6e0f4d4218dd4a5d2904cb50c8b7a1ce9273d4fde226360f`），前 `319` 行（`212,541` B）SHA-256 `3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a` 逐字节不变，追加 `L320..L331`（`trial_id = 411..422`）；`e08_backtest/core_v1/FROZEN.sha256` `11/11 OK`，`0` 二进制张量入 Git。

---

## 五、`CP-4` 四大独立容器收官决算（`NEXT_NONE` · 待云端 Gemini 终审）

| 容器 | 档位上限 | 独占目录 | Builder 墙钟 / 核时 | RedTeam 墙钟 / 核时 | 本地合计 / 上限 | 红队结论 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`4A` (包 `05`)** | `L` (`720/72`) | `work/evo_pkg05_ev14_ev13_v1/` | `105.73 min / 5.081 core-h` | `~6.5 min / <0.05 core-h` | `112.23 / 540 min` (`20.8%`) | **`PASS_LOCAL_REDTEAM`** (`0` 阻断) |
| **`4B` (`EV30`)** | `M` (`240/16`) | `work/evo_pkg07_ev30_capabilities_v1/` | `16.42 min / 0.006 core-h` | `~6.5 min / <0.02 core-h` | `22.92 / 180 min` (`12.7%`) | **`PASS_LOCAL_REDTEAM`** (`0` 阻断) |
| **`4C` (`X20`)** | `M` (`240/16`) | `work/evo_x20_handoff_bridge_v1/` | `14.74 min / <0.05 core-h` | `~9.0 min / <0.05 core-h` | `23.74 / 180 min` (`13.2%`) | **`PASS_LOCAL_REDTEAM`** (`0` 阻断) |
| **`4D` (`EV21`)** | `L` (`720/72`) | `work/evo_pkg06_ev21_exit_v1/` | `17.72 min / 0.012 core-h` | `~5.5 min / <0.02 core-h` | `23.22 / 540 min` (`4.3%`) | **`PASS_LOCAL_REDTEAM`** (`0` 阻断) |

- **全族终表与依赖停靠**：`EV20 / EV32 / EV22` 保持 `STOPPED_BY_EV16_RISK_GATE`（`0` 算力）；`m_U = 6` 最终 Holm `0/6` 拒绝（`EV14 0.068097`、`EV16 0.445878`、`EV11 0.689016`、`EV10 1.0`、`EV13 1.0 [DEFERRED_NO_UPSTREAM_U_POSITIVE]`、`SEC10_3 1.0 [DEFERRED_BUDGET]`）；跨路线并集 `|D| = 8` Holm `0/8` 拒绝，Track A `NONE_QUALIFIED_KNOWLEDGE_ONLY`；`EV30` `6/6` 能力印章独立过关（`LEGACY_COMPAT / INITIAL_SIZE / REOPEN_SAME_WAVE / ADD_PROTECTED / PARTIAL_AND_SPLIT_SLEEVE / PRIORITY`）；`X20` Track B（`582` 净空外折原段）与 `EV21` Suite 2 均因有限样本欠功效（`G3 MDE 0.49 vs 0.05 ATR60`；`G4 MDE 0.0976 vs 0.02 R_ref`）在 `P1` 触发硬门停靠（`0` 外折揭盲，`m_action = 12` `0/12` 拒绝，上限锁死 `DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN`）。
- **科学试验账本与保护边界**：`runs/evolution_ledger.jsonl` 共 `341` 行（`241,161` B，SHA-256 `a24e8d8de2aa13ceaf3f85e7b78c491f76aa853e9ad4fb431d89d75bcf8d48f3`），前 `319` 行（`3f95d236...`）与前 `331` 行（`8df1cd39...`）均逐字节不变，追加 `L332..L341`（`trial_id = 423..432`；`4B EV30` 纯 `G0` 未写科学账本）；`e08_backtest/core_v1/FROZEN.sha256` `11/11 OK`，`0` 二进制张量入 Git。

---

## 六、`CP-5` 终局归档与 `P55` 提前研究结案决算（`PENDING_CLOUD_GEMINI_FINAL_SIGNOFF` · `NEXT_NONE`）

| 容器 | 独占目录 | Builder 墙钟 / 核时 / 峰值 RSS | RedTeam 墙钟 / 核时 | 合计 / 硬上限 | 红队结论 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`5A` (`EV37`)** | `work/evo_pkg13_ev37_master_archive_v1/` | `11.52 min` / `0.000065 core-h` / `20.19 MiB` | `~3.8 min` / `<0.01 core-h` | `~15.32 / 20.0 min` / `<0.01 / 0.25 core-h` | **`PASS_LOCAL_REDTEAM`** (`0` 阻断) |
| **`5B` (`V40–43 / P55`)** | `work/evo_p55_rc2p1_early_closure_v1/` | `8.03 min` / `0.000734 core-h` / `22.27 MiB` | `4.5 min` / `~0.007 core-h` | `~12.53 / 25.0 min` / `~0.008 / 0.35 core-h` | **`PASS_LOCAL_REDTEAM`** (`0` 阻断) |

- **包 `09–12` 与终局结案状态**：`EV31`（`BLOCKED_MISSING_PREREQ_QUALIFIED_X20_AND_A33`）、`EV33`（`BLOCKED_MISSING_PREREQ_QUALIFIED_X20_AND_A30`）、`EV34_EV35`（`STOPPED_BY_EV21_P1_NO_UNBLIND_AND_MISSING_A33_A35`）、`EV36`（`DEFERRED_NO_PROMOTED_CANDIDATES_AND_ROUTE_D_PAUSED`）均以 `0` 外折消耗入账；`V40–V42` 与 `P50–P54` 锁定 `NOT_RUN`；`V43` `S` 域纯标准库 `WRC / Hansen SPA` 适配器 `S1..S4` 全通；`P55` 正式结案等级 **`NO_CANDIDATE / RESEARCH_ONLY`**；`W / H / R` 路线与 `A24 / T5 / OOT_2025 / Vault_2026` 全程 `0` 触碰、保持 `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER`。
- **终局账本与卫生核验**：`runs/evolution_ledger.jsonl` 共 `345` 行（`245,951` B，SHA-256 `00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91`），`L1..319 / L1..331 / L1..341 / L1..343` 四重前缀守恒，追加 `L342..345`（`trial_id = 433..436`）；`e08_backtest/core_v1/FROZEN.sha256` `11/11 OK`；`ADV-CP4-GEM-01` 全暂存文件 `0` 宿主机路径泄露；`ADV-CP4-GEM-02` 全部 64 位哈希由脚本断言生成。
