# 会话纪要：WO-01 签收合入 `main` 与 WO-02 老影子逐笔对拍、L1~L4 剥离及 C0~C6 积木消融

- **日期**：`2026-12-13`
- **工作分支**：`codex/wo02-legacy-parity-ablation`（基于已合入 WO-01 的 `origin/main` `46adf37a`，在独立 git worktree `/Users/zpjing/Downloads/ProjectAI/S_Research_wo02` 施工，全程零触碰并发 `WO-04` 主工作区与 `kaggle_seq` / `NOW.md`）
- **数据边界与铁律**：`Route-B` 独立路由；全程物理锁死 `<= 2024-12-31`（国内 `< 1735689600`），`OOT_2025 / Vault_2026` **0 读取、0 消耗**，零运行跨 2025/2026 旧测试夹具；品种严格限定 `Constitutional All_15`（不含 `SHFE.au / SHFE.ag`）。

## 一、WO-01 签收合入记录

- 依 ZPJ + 云端 Gemini 联合拍板，在 `shotcut/conversations/2026-12-13_wo01_audit_and_completion.md` 补录“经 ZPJ 授权豁免 8780 手工浏览器实点（以 `test_wo01_frontend_controls.cjs` 自动化验证为准）”，同时永久保留上轮旧测试缓存读取披露。
- 签收提交 `46adf37a` 已推送至 `origin/main` 与本地 `main`（相对 `22d3ee3a` 严格仅含 WO-01 纯净 16 文件，零混入并发改动）。

## 二、WO-02 工程修复与新增模块清单

| 路径 | 改动性质 | 核心职责 |
|---|---|---|
| `quant_lib/exits/step_be_ch3.py` | 新增 | 无损抽离 `X-CH3_StepBE`（`1.4R -> -0.35R`、`2.0R -> max(+0.15R, 2t)`、`3.0R -> 3*ATR`、48 棒滞涨）精确逐棒因果版 + Tier-3 实盘执行版（`next_open`、`C-05` 涨跌停、`D-75` 5m 子线、双边 1t/2t 成本、`v6.1 Scratch` 钩子） |
| `quant_lib/regimes/river_context.py` | 新增 | 纯 OHLC 零遗产依赖 `MA120/168/300` 河道状态与 Tier 1~4 分层，严格因果与多空镜像对称 |
| `quant_lib/entries/sb1_trend_pullback.py` | 新增 | `STrendSetup + B1Trigger + W25RiskGate + RiverContext` 模块化入口，强制 Warmup 零信号硬锁与原始未去重候选流 `raw_candidates` 输出 |
| `quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py` | 修复 | 撤销将 `S-B1_StepBE_W25` 强行映射为通用 `step_lock` 的失真，改为 `X-CH3_StepBE` (`x_ch3_stepbe`)；补齐 `Evo2 v2` 多周期 `REGIME_FN -> ENTRY_FN -> REGIME_GATE_FN` 完整管线与防 post-2024 磁盘回填硬锁；Stage 1/2 强制 Warmup 零信号硬锁 |
| `quant_lib/self_learner/phase3_atlas/seed_fast_query.py` | 修复 | `_simulate_single_event_all_exits` 新增 `x_ch3_stepbe` 独立分支，与通用 `step_lock` 严格分轨 |
| `quant_lib/self_learner/phase3_atlas/live_bar_window_scanner.py` | 修复 | `_scan_single_fms` 强制截断 `dominant_start_ts / dominant_end_excl` 之外的预热棒与换月尾棒 |
| `quant_lib/self_learner/legacy_distill/parity_replicator.py` | 新增 | `S-B1_StepBE_W25` 与 `Evo2 v2` 三层（`Legacy / Replica / Tradable`）对拍引擎、`<= 80%` 等比例风险保证金组合重放器与宪法 7 项指标计算器 |
| `quant_lib/self_learner/legacy_distill/ablation_distiller.py` | 新增 | 2016–2024 真实主力单合约全量 `raw_candidates` 提取、物理 `L1~L4` 亏单剥离、`C0~C6` 单变量正交消融、试次台账记账与脚本化报告生成 |
| `tests/test_wo02_legacy_parity_and_ablation.py` | 新增 | 9 项合成 `<= 2024` 单元测试（StepBE 逐棒轨迹/因果/镜像/原版对拍、RiverContext、适配器防失真与多周期门控、Warmup 硬锁、raw 全量重放防伪增、80% 保证金上限、L1~L4 隔离 + C6 5m -1R 防作弊、零 post-2024 硬锁、真止损口径与比例仓位缩扩） |
| `runs/wo02_parity_diff.json` | 产物 | 逐笔对拍明细审计 JSON |
| `runs/wo02_sb1_parity_and_ablation_results.json` | 产物 | WO-02 全量结构化指标 JSON（铁律 7 唯一数字源） |
| `runs/wo02_sb1_parity_and_ablation_report.md` | 产物 | 完整审计与消融报告（含宪法 7 项必报、分年/分周期/分 15 品种拆表） |
| `runs/evolution_ledger.jsonl` | 追加 | 如实追加 6 条 WO-02 消融试次（总计 39 行） |

## 三、核心实证结果与决策锁定

1. **硬对拍门禁 100% PASS**：
   - `S-B1_StepBE_W25`（2023–2024 指数 15 品种）：原始 `16,227` 笔时间/方向一致率 `100.00%`、初损误差 `0.00`、逐棒止损 `99.97%`（仅 `INE.sc` 2 笔 `1e-13` 浮点边界差异）、离场原因 `99.99%`；`K=1` 组合 `4,775` 笔逐棒止损 `100.00%`（`102,497/102,497` 棒，0 差异）。
   - `Evo2 v2`（2023–2024 指数 15 品种 5m–1d）：修复后精准拦截 `180` 笔大级双 K 假破单，全部 `4,066` 笔时间/方向/初损/逐棒止损（`90,308/90,308` 棒）/离场原因一致率 **`100.00%`**（0 差异）。
2. **指数理想口径 -> 真实主力可成交口径落差（2023–2024）**：
   - `S-B1_StepBE_W25`：`+794.01 R (1t) / +636.30 R (2t), MaxDD 74.51R, MAR 10.66` -> 真实主力 `+198.50 R (1t) / +76.35 R (2t), MaxDD 131.12R, MAR 1.51`（峰值保证金 `80.00%`），净收益落差 `-75.0%` 但仍保持双口径正期望。
   - `Evo2 v2`：`+264.84 R (1t) / +151.45 R (2t), MAR 3.17` -> 真实主力 `+79.83 R (1t) / -22.91 R (2t), MaxDD 130.87R, MAR 0.61`（2t 压力翻负）。
3. **2016–2024 真实主力单合约 9 年全量重放与 `L1~L4` / `C0~C6` 归因结论**：
   - 原始未去重候选 `135,071` 笔；`C0` 基线 `13,650` 笔，Full 9 年净 `1t` `+246.02 R`（`MAR 0.62`，`MaxDD 396.72R`），净 `2t` `-172.74 R`（结构性分化：`30m +173.17R / +115.48R(2t)` 强韧，而 `15m -62.29R / -181.51R(2t)` 与 `10m +135.15R / -106.71R(2t)` 摩擦侵蚀严重）。
   - `L1~L4` 物理四分家（Full 9 年 `9,095` 笔亏单）：`L1` 结构性真废单 `27.0%`、`L2` 1~4 棒失速 `50.1%`、`L3` 浮盈 >= 1.4R 回吐 `15.2%`、`L4` 1~2 棒急杀概率税 `7.7%`。
   - **可复用真积木判别**：
     - **保留推广**：`RiverContext`（移除 `C1` 后 Full 9 年掉 **`-157.27 R`**）与 `StepBECh3Exit` / `X-CH3`（换固定 `+2R` 掉 **`-486.94 R`**，换 3p 宽吊灯掉 **`-271.58 R`**）。
     - **证伪/否决**：`B1Trigger` 9 年跨牛熊入场 Alpha 为负（同频随机顺势入场 `C3` 均值 `+343.39 R` 反超 `C0 +246.02 R` 达 `+97.38 R`，仅 Dev 2023–2024 `C0` 领先）；`W25RiskGate` 移除后（`C4`）9 年净 `1t` 反升 `+75.62 R` 且 `MaxDD` 降至 `296.19 R`；`C5`（L1 浅层白盒护栏，全部候选未过硬留存+WRC，回退 `NO_OP`）与 `C6`（v6.1 Scratch，Full `-9.59 R`，Dev `-18.08 R`, `p=1.0`）均未通过检验。

## 四、下一步明确行动

- 推送 `codex/wo02-legacy-parity-ablation` 供云端 Gemini 复验签收（不自动合入 `main`，不启动 `WO-03`）。
- 复验通过并合入 `main` 后，按 `WO-04`（Route-D 终审裁判底座）与后续工单把 `RiverContext` 与 `StepBECh3Exit` 作为冻结核心积木，仅围绕正期望结构（如 `30m+` 低摩擦载体）做后续研究，不再对 `10m/15m B1Trigger` 打浅层滤网补丁。
