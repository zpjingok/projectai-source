# Antigravity · `01b / EV01` 单品种 `60m` 前缀可用性盲检小样施工令草案（`DRAFT / 01B_NOT_ISSUED / NO_EXECUTION_AUTHORITY`）

**给云端 Gemini 与 ZPJ（依 `D-86` `2026-12-17` 扩围常设代决授权）**　本文件为 `LC5-EVO-D1.2` 包 `01` 第二步 **`01b / EV01` 小样**（单品种 `CZCE.OI`、`60m`、`< 2024-01-01` 因果前缀可用性、互斥首拒守恒、换月 `±8` 棒可用占比与 `3` 条边界对拍盲检，`G0`）施工令草案，已严格对齐 [EVOLUTION_ADDENDUM_D1_2.md](EVOLUTION_ADDENDUM_D1_2.md) §3.1–3.2、§4 `EV01`（L210–225 分步停止表 `01b` 行）、§8.1–8.4、[BLUEPRINT_RC2_1.md](BLUEPRINT_RC2_1.md) §1.3（L99 白名单首品种试点规则）与 §12.3，并完整继承上游 `E00`（`fa375034`）、`E01`（`127101bd`，`ACCEPT_E01_DATA_BRIDGE`）及 `01a_rev2 / EV00`（`161900c5`，`ACCEPT_INTERFACE_ONLY`）的全部隔离护栏。依 ZPJ `2026-12-17` 扩围生效决定 **`D-86`**（[DECISIONS_ACTIVE.md](../../knowledge/DECISIONS_ACTIVE.md)），云端 Gemini 会审通过本草案与 [EV01_01B_GEMINI.md](EV01_01B_GEMINI.md) 后，**可直接代 ZPJ 在会审裁决书末尾输出勾选 `[x] 01b` 的正式单步开工令**；ZPJ 原样转发给本机施工会话即生效。未获云端 Gemini 勾选签发前，本草案无任何执行权限。

---

## 发给 Antigravity（签发模板 · 默认未勾选）

依据 ZPJ `D-86`（`2026-12-17` 扩围）常设委托授权，确认上游 `E00`（`ACCEPT_E00_ENGINEERING`，`fa375034`）、`E01`（`ACCEPT_E01_DATA_BRIDGE`，`127101bd`，`E01_REVIEW.zip` SHA-256 `30070669e0eadc3c0caf5fd97f67b68877ecbf869fb14dcfd411a808eeed0111`）及 `01a_rev2 / EV00`（`ACCEPT_INTERFACE_ONLY`，`161900c5dbdd7d720db636d33b6de5c28fc71814`，`EV00_01A_REV2_REVIEW.zip` SHA-256 `5f011649bb72d362c7d1ec9c13bc9312bd86e7b414039072ad71d00c4c688f5e`）均已正式签收封板。现授权本机 Antigravity 按 `LC5-EVO-D1.2` §4 `EV01` 执行本次勾选的单步阶段：
- `[ ] 01b / EV01 小样（仅限单品种 CZCE.OI · 60m 主检与同约 240m 已收父棒发布核对 · D 域 < 1704067200 零结局盲检 · G0）`
- 全局试验账本权限：`[ ] 保持 runs/evolution_ledger.jsonl 319 行只读不变（G0 盲容量检查不写科学试次），仅写沙盒内 ATTEMPT_LEDGER.jsonl`

单次有效，封包推送后即停机，并在结尾直接输出给云端 Gemini 的独立验收提示词。严禁越步执行 `01c`（10 品种扩量）、`EV02/03`、`U20`、`EV10–37` 或读取任何未来结局 `Y`。

---

## 1　范围、唯一可写沙盒、只读输入白名单与包 `01` 子预算切分

1. **唯一新建与写入目录**：`work/evo_ev01_01b_pilot_v1/`（独占新建，校验父路径无软链；所有源码、治理 JSON/MD、脱敏证据 `evidence/`、尝试记录 `runs/`、本地隔离表 `d_only_local/` 与脱敏复验包 `EV01_01B_REVIEW.zip` 均置于其内；`d_only_local/`、`*.parquet`、`*.npz` 与 `tmp/` 遵守根 `.gitignore` 物理排除在 Git 追踪与 `.zip` 之外）。
2. **只读保护边界（开工前落盘 `PROTECTED_BEFORE.json`、收工核对 `PROTECTED_AFTER.json`）**：
   - 严禁修改、删除或重跑 `work/dual_route_sandbox_v1/`、`work/e01_data_bridge_v1/`、`work/e02_atr60_denom_v1/`、`work/e03_world_first_passage_v1/`、`work/evo_ev00_sandbox_v1/`、`work/evo_ev00_sandbox_v2/`、`runs/evolution_ledger.jsonl`（`319` 行只读）、`quant_lib/`、`e08_backtest/`、`live_monitor/` 及 `handoff/` 下全部已封存合同。
3. **唯一允许的数据与参考白名单（严格通过 `E01` 预裁隔离机制只读接入 `< 1704067200`）**：
   - 设计与治理文本：`AGENTS.md`、`handoff/lifecycle_to_batch5_20261216/{EVOLUTION_ADDENDUM_D1_2.md,BLUEPRINT_RC2_1.md,EV00_CLOSE.md,EV01_01B_ANTIGRAVITY.md,EV01_01B_GEMINI.md}`；
   - 已签收上游只读代码与元数据：`work/evo_ev00_sandbox_v2/src/ev00/iface.py`（只读对齐时钟、父棒 `asof` 与锁域语义）、`work/e01_data_bridge_v1/{source_manifest.json,evidence/coverage.json,evidence/fold_proof.json,evidence/exclusions.json,src/step2_rev2_d_adapter.py}`；
   - 单品种受控前缀源（**仅限 `D10` 字典序首品种 `CZCE.OI`**，`BLUEPRINT_RC2_1.md` §1.3 L99）：仅允许沿用 `E01` 已验真的 Parquet 页脚行组预裁规则读取 `CZCE.OI` 在上海墙钟 **`close_ts < 1704067200`**（UTC `< 1704038400`）的 `60m`（及仅用于父子发布覆盖对拍的同约 `240m`）已完成棒 `t_open, close_at, contract, O, H, L, C`，硬断言 `post_2023_rows_materialized == 0`、`non_czce_oi_rows_materialized == 0`；
   - 静态费用参数：只读读取 `e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json` 中 `CZCE.OI` 的静态手续费与 `tick` 常量（仅用于配合截至 `t` 的因果 `ATR60(t)` 生成 `cost_envelope.json`，严禁导入 `e08_backtest` 或 `quant_lib` Python 模块）。
4. **硬红线（触碰任一条即判 `INVALID`）**：
   - **零结局 / 零未来价格路径**：严禁计算或统计任何 `t` 之后的未来价格变动、真实 `D8 >= 1.5` 急逆发生率、四态（`CLEAN_ADVANCE / EARLY_BREAKDOWN / AMBIGUOUS_SAME_BAR / UNRESOLVED_DRIFT`）真实类别比例、`r_H32` 收益、旧策略得分、持仓盈亏或交易可拆手数占比（`D1.2` §4 `EV01` L213 & L221）！可能成熟上界**只能**由隔离时间戳与同主力合约段剩余棒数索引（`bars_remaining_in_contract_segment_before_cutoff >= H`）判定！
   - **零扩域**：严禁读取 `CZCE.OI` 以外的其余 `9` 个 `D10` 品种（留待 `01c` 另签）、严禁碰 `>= 2024`（`A24 / 2025 / 2026`）、`T5`、`SHFE.au / SHFE.ag`、`MT4`、`strategy-research-v2/` 手绘卡或 `runs/wo_inc01_20261215/local_cache/` 混合 NPZ。
5. **包 `01` 子预算切分（`D1.2` §8.3）**：
   - 包 `01`（`M` 档总限 `240.00 min / 16.000 核时 / 4 核 / 8 GiB RAM / 1 GiB 留存`）已扣 `01a` 累计 `32.52 min / 0.835 核时`，当前包余量 `207.48 min / 15.165 核时`。
   - 本步 **`01b` 切分子预算**：封顶 **`60.00 min` 墙钟、`2.000` CPU 核时、`2` 核、`4 GiB` 内存、`2 GiB` 临时盘、`0.25 GiB` 留存**；其中施工含封包 **`<= 48.00 min`、`<= 1.600` 核时**，独立复验硬预留 **`>= 12.00 min`、`>= 0.400` 核时**（其余 `147.48 min / 13.165 核时` 留作 `01c` 余量，不得挪用）。先落盘登记与 `1%` 计时预估，再跑全量。

---

## 2　必交验收件与五项 `G0` 硬核对（`D1.2` §4 `EV01` + Gemini §5.3）

1. **逐年逐键互斥首拒守恒（`coverage_by_fold.json`）**：
   - 在 `CZCE.OI 60m`（`2016..2023` 各自然年及训练/外折划分 `2016–2019`、`2020`、`2021`、`2022`、`2023`）上，每个有效收盘生成双向（`side in {+1, -1}`）候选端点与按品种自首个合规收盘锚定的固定 `32` 棒非重叠决策段（`D1.2` §3.1 L153）。
   - 按预注册固定优先级（① 非活跃主力或越界截点；② 同合约自有棒 `ATR60` 预热不足 `< 61` 棒或 `ATR60 <= 0`；③ 合格进入 `U` 基础母池）逐年逐键严格满足 **`源记录总数 === 合格端点数 + 各互斥首拒原因计数之和`**（差 `1` 条即 `INVALID`）。
   - 在合格母池内分列 `STRICT_SINGLE_CONTRACT_OWN_BARS` 口径下 `ATR60`、`ATR240`、`MA300`、`MA600`、同合约已发布 `240m` 父棒覆盖率，以及仅凭同合约段剩余棒数索引与 `< 1704067200` 加上 `4` 棒跨折缓冲计算的 `H8 / H32` **无标签可能成熟上界**；`ATR240 / MA300 / MA600` 历史不足者仅记特征层可用掩码与回退标志，**严禁从 `U` 母池硬筛删除**（并与 `E01` `REPORT_STEP3.md` 既有覆盖率方向交叉核对，保留 `E01/E02` `18` 个既有缺口声明不篡改）。
2. **换月窗口 `±8` 棒盲占比审计（`roll_window_audit.json`）**：
   - 统计 `CZCE.OI` `< 1704067200` 全部主力切换点周围 `±8` 根 `60m` 棒内的原始棒占比、合格端点占比及因跨约截断导致的 `H8 / H32` 未满期右删失索引上界占比（严禁读取换月前后的未来 `D8` 价格涨跌结局）。
3. **三条强制边界确定性对拍（`three_edge_reconciliations.json`）**：
   - ① **新旧主力切换对拍**：抽取 `CZCE.OI` 一条真实主力切换边界（加合成镜像对照），核验同约 `STRICT` 自有棒预热不借旧约、跨约禁止拼接（`CROSS_CONTRACT_SPLICE`），且旧约末尾未满 `H32` 棒数在隔离成熟索引上准确标记右删失上界；
   - ② **迟发/未收 `240m` 父棒对拍**：核验 `60m` 子棒决策时刻 `t` 处于 `240m` 父棒盘中时，`asof_parent` 严格回退至上一根 `published_at <= t` 的同合约已收 `240m` 父棒，绝不偷看当根未完父棒；
   - ③ **缺长历史回退对拍**：抽取新主力合约前段满足 `ATR60`（`>= 61` 自有棒）但缺 `ATR240`（`< 241` 自有棒）的真实时点，核验端点仍留在 `opportunity` 母池（`availability_mask` 保留基础资格、长窗掩码显式标缺并触发简版回退，绝不伪装成 `0.0` 或删点）。
4. **时钟边缘、假定情景 `MDE` 与静态成本包络（`clock_edges_summary.json, detectable_effect.json, cost_envelope.json`）**：
   - 本地完整 `d_only_local/clock_edges.parquet` 仅存本地 `d_only_local/`（写入哈希与行数证明至 `clock_edges_summary.json` 随包提交，确保 `.zip` 与 Git 零 `.parquet` 出域）；
   - `detectable_effect.json`：仅用本次盲测所得的 `CZCE.OI` 非重叠 `32` 棒组数上界结合 `S` 域预设假定基率/组内相关保守网格（如 `pi in {0.10, 0.25, 0.40}`, `ICC in {0.0, 0.2, 0.4}`, `m_U = 6`），输出参数化 `MDE` 曲线并显式标注 `ASSUMED_SCENARIO_ONLY_NO_REAL_Y_READ`；
   - `cost_envelope.json`：基于冻结 `cost_table.json` 与截至 `t` 的因果 `ATR60(t)` 统计 `0t / 1t / 2t` 往返成本占 `ATR60(t)` 的分位数包络（含 `c/A >= 0.5` 与 `c/A >= 1.0` 占比），零未来价格参与。
5. **脱敏封包与离线复核（`EV01_01B_REVIEW.zip`）**：
   - 包含 `RC2.1 §12.3` 全套治理记录、脱敏汇总 JSON、三条真实边缘案例的极小脱敏结构摘录与合成自检重放脚本（支持云端在无本地 `market-data/` 环境下 `CODE_AND_EDGE_FIXTURE_REPLAY + REAL_PILOT_ARTIFACT_AUDIT` 双层复验），`0` `.parquet/.npz`、`0` 软链、`0` 宿主个人路径。最高自报 `EV01_01B_PILOT_PASS_PENDING_REVIEW / CALIBRATION_NOT_RUN / NO_Y_READ / NEXT_NONE`。
