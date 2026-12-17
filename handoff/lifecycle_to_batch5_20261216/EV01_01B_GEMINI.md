# Gemini · `01b / EV01` 单品种 `60m` 前缀可用性盲检小样独立验收单草案（`DRAFT / 01B_NOT_ISSUED`）

**适用对象**：`LC5-EVO-D1.2` 包 `01` 第二步 `01b / EV01` 小样（单品种 `CZCE.OI` · `60m` · `< 1704067200` 因果前缀盲检 · `G0`）
**关联施工草案**：[EV01_01B_ANTIGRAVITY.md](EV01_01B_ANTIGRAVITY.md) ｜ **上游封板**：[EV00_CLOSE.md](EV00_CLOSE.md)（`161900c5`）与 [E01 封板归档](../../shotcut/conversations/2026-12-16_e01_data_bridge_closure_archive.md)（`127101bd`）

---

## 1　会审与独立验收职责（依 `D-86` `2026-12-17` 扩围授权）

1. **开工前草案会审与代决签发**：
   - 核对 [EV01_01B_ANTIGRAVITY.md](EV01_01B_ANTIGRAVITY.md) 是否完全满足 [EVOLUTION_ADDENDUM_D1_2.md](EVOLUTION_ADDENDUM_D1_2.md) §3.1–3.2、§4 `EV01`（`01b` 停止线）、§8.3 包 `01` 子预算切分及 `01a_rev2` 终验裁决书 §5.3 的 4 项前置条件；
   - 若草案无越权或漏项，依 `D-86` 直接在会审回复末尾输出**已勾选 `[x] 01b` 且锁定本草案与本验收单 SHA-256 的正式单步开工令**（ZPJ 转发即生效）；若发现漏洞，直接给出修订条文并维持 `NEXT_NONE`。
2. **施工后独立复验（严分证据等级，商业原始行情零出域）**：
   - `REPLAYED`：在云端隔离空目录解压 `EV01_01B_REVIEW.zip`，重放全部时钟/首拒守恒/换月断层/父子 `asof`/缺长窗回退单测、对抗变异及 `MDE`/成本包络复算脚本，核对 `REPORT.md` 数字 `100%` 由 JSON 生成；
   - `ARTIFACT_ONLY`：核对 `CZCE.OI` `2016..2023` 逐年逐键守恒方程（`源记录 === 合格 + 互斥首拒和`）、`post_2023_rows_materialized == 0`、`non_czce_oi_rows_materialized == 0`、AST 与 `sys.modules` 零禁区模块导入、`0` 未来标签/结局字段读取证明、受保护文件 SHA-256 零变动与包 `01` 子预算实扣；
   - `UNVERIFIED`：明确标注本地未出域的 `market-data/tq-pro-archive/` 原始磁盘与 `d_only_local/clock_edges.parquet` 物理全表字节。

---

## 2　一票否决（`INVALID`）与停靠（`HOLD`）判据

- **直接判 `INVALID`**：
  1. 出现任何 `>= 1704067200`（`2024+`）、非 `CZCE.OI` 品种、`T5`、`MT4`、`strategy-research-v2/` 或混合 `local_cache` 读取；
  2. 读取或输出了任何 `t` 之后的未来价格结局（真实 `D8` 急逆率、四态比例、`r_H32`、策略盈亏或交易可拆手数）；
  3. 任一年份或汇总行违反 `源记录 === 合格 + 各互斥首拒计数之和`，或因缺 `ATR240 / MA300 / MA600` 将合格端点从 `U` 基础母池静默剔除、把缺失伪装为 `0.0`；
  4. 三条对拍（主力切换、迟发 `240m` 父棒、缺长历史回退）任一失守，或 `.zip` / Git 混入 `.parquet / .npz`、软链、宿主个人路径，或修改了任何已封存目录及 `runs/evolution_ledger.jsonl`（须保持 `319` 行不变）。
- **判 `HOLD`**：预算内未完成必交项，或 `CZCE.OI 60m` 基础合格前缀在 `2016–2023` 存在严重年份断档需先排查数据源。
- **通过与代决下一步**：工程与盲检护栏全过签 `ACCEPT_EV01_01B_PILOT`（科学结论保持 `CALIBRATION_NOT_RUN / NO_Y_READ`），并依 `D-86` 视包 `01` 剩余预算（预计 `> 147 min / > 13 核时`）决定是否直接勾选签发 `01c`（扩至全部 `D10` `10` 品种 `60m` 盲容量与 `MDE` 总表）。
