# `D-88` · `LC5-EVO-D1.2` 纯 Antigravity 双隔离 Subagent 本地闭环与五大云端 Gemini 必审关口表

- **生效日期与基线**：`2026-12-17` ｜ 基线合同锚点 `origin/codex/stop-r2p1-closure-archive @ ac93aefb6fe14dd1941b3144b2221b010fc1f209`（`01b` 单品种已封包于 `5fd654fc80e99e40b8a78670613e6efed08e4142`）
- **运行机制**：全程 **0 Codex 额度依赖**；关口内部由 Antigravity `/swarm` 派生职责物理分离的 **`Subagent-Builder`**（独占目录施工）与 **`Subagent-RedTeam`**（零历史共享的全新空白上下文红队初审）完成本地闭环；**未到关口本地闭环流转，一到关口立即硬停机（`NEXT_NONE`）、推送 GitHub 并输出可复制给云端 Gemini 的独立终审提示词**。

---

## 一、永久锁定的「五大云端 Gemini 必审关口」

| 关口 ID | 覆盖工单范围 | 本地双隔离闭环要求 | 到站动作与放行权限 |
| :--- | :--- | :--- | :--- |
| **`CP-1`**（当前执行段） | **包 `01` 收官**：`01b`（`CZCE.OI` `60m` `< 1704067200` 前缀盲检，基线锚定 `ac93aefb`，子预算 `60.00 min / 2.0000 核时`）→ `01c`（扩 `RC2.1 §1.3` 获批 `D10` 全 `10` 品种 `60m` `< 1704067200` 盲容量上界与纯 `S` 情景参数化 `MDE` 曲线，`01b+01c` 含各自 RedTeam 合计 `<= 180 min / <= 12.0 核时`） | ① `01b` 经全新空白上下文 `Subagent-RedTeam` 本地初审落盘 `INDEPENDENT_REVIEW_LOCAL.md`；② 通过后由 `Subagent-Builder` 在独占目录 `work/evo_ev01_01c_d10_v1/` 完成 `01c` 施工封包；③ `01c` 经全新空白上下文 `Subagent-RedTeam` 本地初审落盘 `INDEPENDENT_REVIEW_LOCAL.md` | **到站硬停机（`NEXT_NONE`）** → 核对无 `> 50 MB` / `.parquet` / `.npz` 后 `git push` → 输出 `CP-1` 云端 Gemini 终审提示词（由 Gemini 终审并直接签发 `CP-2` 工单） |
| **`CP-2`** | **包 `02` 收官**：`EV02`（公共核心 `17` 项等价隔离修复与开文件审计）+ `EV03`（`FILL_BRIDGE_G0` 真实成交桥逐笔对账） | 各步独占目录 `Builder -> 空白上下文 RedTeam` 初审通过（未过最多新建 `_v2/_v3` 修 `2` 轮，超限熔断停机） | **到站硬停机（`NEXT_NONE`）** → `git push` → 交云端 Gemini 终审并签发 `CP-3` |
| **`CP-3`** | **最早科学答案段**：`U20` 同池全棒母基准 + 包 `03`（`EV10 / EV11 / EV12`）+ 包 `04`（`EV16` 急逆分解与预警） | 严守 `P0 -> P1(Control-N3_v3 2,000 轮校准) -> P2(一次外折评分)` 与双隔离 `Builder -> RedTeam` 本地核验 | **到站硬停机（`NEXT_NONE`）** → `git push` → 交云端 Gemini 终审并按存活项签发 `CP-4` |
| **`CP-4`** | **跨周期与行动层段**：按 `CP-3` 存活项执行包 `05`（`EV14 / EV13`）+ `X20` 只读桥 + 包 `06 / 07 / 08`（`EV21 / EV30 / EV32`，注意落实 `ADV-EV30-01` 按品种释放 `held_symbols`） | 仅在 `CP-2` 成交桥与对应前件签收后运行真实动作层；每单双隔离 `Builder -> RedTeam` 本地核验 | **到站硬停机（`NEXT_NONE`）** → `git push` → 交云端 Gemini 终审并按存活项签发 `CP-5` |
| **`CP-5`** | **二期存活项与终审前总账段**：二期存活项（包 `09–12`）+ `V40–V43`（含 `EV37` 全试次总账，**严禁触碰 `OOT_2025 / Vault_2026`**） | 汇总全试次账本与 `WRC/SPA` 终审前置证据，空白上下文 `RedTeam` 全链对账 | **闭卷开盒前硬停机（`NEXT_NONE`）** → `git push` → 交云端 Gemini 终审与 ZPJ 本人裁决 |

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
