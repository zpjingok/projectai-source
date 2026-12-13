# WO-03 会话纪要：老策略粗筛池正负样本前置走势共性对比蒸馏（双战区 10m/15m 与 30m~240m）

- **日期与分支**：`2026-12-13` · 分支 `codex/wo03-winner-loser-trajectory-distill`（基于 `main@4c4fadad`，WO-02B 已快进合入 `main`）
- **定位**：按 ZPJ 与云端 Gemini 裁决，暂缓 `Route-D`，彻底冻结离场微调（仅以 `E0 原版 StepBECh3` 与 `E1 纯 3*ATR 宽吊灯` 作零参数标尺），正式淘汰 `Evo2_Tier_B` 与 `Evo2_Tier_C_IT`；将 `SB1_NoW25` 与 `Evo2_Tier_A` 视为高召回粗筛信号网，在宪法 15 品种 `2016–2024` 真实主力单合约上开展正负样本前置走势共性对比蒸馏。
- **核心产物**：
  - 核心模块：[trajectory_contrast_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research_wo02/quant_lib/self_learner/legacy_distill/trajectory_contrast_distiller.py)（另在 [parity_replicator.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research_wo02/quant_lib/self_learner/legacy_distill/parity_replicator.py) 为 `MainContractSegment` 补齐只读向后兼容字段 `n_index_warmup_prepended`，保证实盘单合约 `8780` 评分窗精确落在合约自身真实棒内）
  - 单元测试：[test_wo03_winner_loser_trajectory_distill.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research_wo02/tests/test_wo03_winner_loser_trajectory_distill.py)
  - 唯一结构化 JSON：[wo03_trajectory_distill_results.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research_wo02/runs/wo03_trajectory_distill_results.json)
  - 脚本逐字节渲染报告：[wo03_trajectory_distill_report.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research_wo02/runs/wo03_trajectory_distill_report.md)（`38,300` 字节，与 `render_wo03_report_md(results.json)` 逐字节 100% 一致）
  - 工作台 `8780` 抽检队列（严格 `<= 2024`、`DIAGNOSTIC_UNQUALIFIED_NO_STAGE2`，4 池共 `120` 张卡片经实盘 `model_review.scoring_chart_rows` 核验 `120/120` 通过、Stage 2 物理阻断）：
    - [wo03_a1_sb1_shorttf_inspection_diagnostic_alignment_queue.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research_wo02/runs/wo03_workbench_inspection_queues/wo03_a1_sb1_shorttf_inspection_diagnostic_alignment_queue.json)
    - [wo03_a2_sb1_maintf_inspection_diagnostic_alignment_queue.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research_wo02/runs/wo03_workbench_inspection_queues/wo03_a2_sb1_maintf_inspection_diagnostic_alignment_queue.json)
    - [wo03_b1_evo2a_15m_inspection_diagnostic_alignment_queue.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research_wo02/runs/wo03_workbench_inspection_queues/wo03_b1_evo2a_15m_inspection_diagnostic_alignment_queue.json)
    - [wo03_b2_evo2a_maintf_inspection_diagnostic_alignment_queue.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research_wo02/runs/wo03_workbench_inspection_queues/wo03_b2_evo2a_maintf_inspection_diagnostic_alignment_queue.json)
  - 台账：[evolution_ledger.jsonl](file:///Users/zpjing/Downloads/ProjectAI/S_Research_wo02/runs/evolution_ledger.jsonl)（前 `230` 行逐字节不变，末尾如实追加 `24` 条 WO-03 试次至 `254` 行，`core_feature_dim == 18`，全部 4 池 WRC 均统一基于事前基数 `N_hist=230` 计算）

---

## 一、硬约束与反污染核查结论

1. **零前视与零 post-2024 读取**：`results.json` 与 4 份抽检队列全量递归扫描确认 `>= 1735689600` 时间戳为 `0`、`2025/2026` 年份键为 `0`、`SHFE.au / SHFE.ag` 为 `0`；`OOT_2025 / Vault_2026` 0 读取、0 消耗。
2. **保护文件零交集**：本分支全部变更文件与 `runs/kaggle_foundation_{v2,r3}/PROTECTED_BEFORE.json` 交集均为 `0`。
3. **反污染与 `L3/L4` 物理隔离**：`fit_wo03_pool_strictly_on_dev` 函数签名物理不接收 `OOF (2016–2022)`；`L3` 浮盈回吐单（占亏单 `15.8% ~ 24.1%`）、`L4` 突发急杀单（`3.7% ~ 13.9%`）及灰区单全部物理排除出 `Y=+1 / Y=0` 对比拟合池，同时完整保留在组合回放中。

---

## 二、4 大矿池核心实验结果与“赢单共性 vs `L1+L2` 死法”解剖

### 1. 终裁汇总（严格按预注册 Dev 护栏 + 未污染 OOF 双成本 + OOF 联合 WRC/SPA 门禁）
- **严格门禁裁决**：4 池 × 6 组白盒原型 × 2 把固定离场尺（`24` 个入场原型）中，**`0` 组同时通过全部预注册硬门禁（全记 `REJECT`）**，绝不事后放宽门禁凑绿。
- **关键对比总表（主列 `E1 纯 3*ATR 宽吊灯`；括号内附 `E0 原版 StepBECh3`）**：

| 矿池 | 方案（参数数） | Dev 净1t/2t R | OOF 净1t/2t R | Full 9年 净1t/2t R / MaxDD / MAR | OOF/Full 15品种中位数 | OOF 联合 SPA p | 终裁与关键发现 |
|---|---|---:|---:|---:|---:|---:|---|
| **A1 短波段** `SB1 10m+15m` | 粗筛基线 (0) | +235.7 / +132.6 (+130.2 / +13.5) | +6.6 / -232.7 (-80.1 / -361.0) | +240.0 / -102.4 / 348.0 / 0.69 (+48.9 / -348.7 / 361.6 / 0.14) | +0.0 / +27.1 | BASELINE | 整池受高摩擦与追高废单拖累，OOF 2t 大亏 |
| **A1 短波段** `SB1 10m+15m` | `P6` 摩擦锁+防追高 (3) | +127.8 / +104.3 (+48.4 / +22.4) | **+229.0 / +174.3** (**+147.4 / +86.2**) | **+356.8 / +278.5 / 56.6 / 6.30** (+195.8 / +108.6 / 82.8 / 2.36) | **+8.7 / +11.8** | 0.2589 (E0: 0.2374) | **REJECT（最大诊断突破）**：OOF 1t/2t 双翻正且 MaxDD 降 84%、MAR 升 9.1 倍；因 Dev 笔数缩减导致总 R 低于基线且日差方差大未过 SPA |
| **A2 主波段** `SB1 30m/60m/240m` | 粗筛基线 (0) | +118.2 / +98.5 (+92.1 / +67.7) | **+396.0 / +349.1** (+366.3 / +309.8) | **+512.8 / +446.2 / 59.7 / 8.58** (+460.3 / +379.4 / 78.3 / 5.88) | **+14.8 / +25.9** | BASELINE | **0 附加滤网即最强**；全部 P1~P6 在 OOF 均丢 `-69~-202 R`（SPA p=1.0000） |
| **B1 短波段** `Evo2_Tier_A 15m` | 粗筛基线 (0) | +47.6 / +35.7 (+26.8 / +14.7) | +29.4 / +5.6 (-11.2 / -35.1) | +77.0 / +41.3 / 54.2 / 1.42 (+15.6 / -20.4 / 50.1 / 0.31) | +0.0 / +4.3 | BASELINE | E1 基线 Dev/OOF 均双成本为正；P2 在 Dev 过拟合（Dev p=0.0050 -> OOF p=1.0000） |
| **B2 合并波段** `Evo2_Tier_A 30m~240m` | 粗筛基线 (0) | +50.1 / +44.4 (+32.1 / +26.1) | +93.6 / +78.5 (+53.2 / +37.4) | +143.7 / +122.9 / 37.0 / 3.88 (+85.3 / +63.5 / 28.8 / 2.97) | +0.0 / +9.1 | BASELINE | 优质第二引擎：8/9 年为正，2t 留存 85.5% |
| **B2 合并波段** `Evo2_Tier_A 30m~240m` | `P3` 摩擦锁 (1) / `P5` 摩擦+大背景 (3) | +54.6 / +51.2 · +70.2 / +67.3 | +108.8 / +101.2 · +102.7 / +96.5 | +163.4 / +152.4 / 30.8 / **5.30** · **+173.0 / +163.8** / 43.2 / 4.00 | +2.0 / +9.1 · +0.0 / +9.7 | 0.4848 (E0: 0.4498) | **REJECT**：Dev/OOF 同向正增益且 Top5% 留存 92%、2t 留存 94.7%，仅因 522 笔小样本 OOF SPA 功效不足 |

### 2. 跨矿池前置走势共性解剖（事实与反例）
1. **短周期（`A1 10m+15m`）最核心的 `L1+L2` 死法 = 追高透支 + 高摩擦薄止损**：
   - 控制摩擦比后，纯几何效应最强的是“防追高”：`决策棒收盘距 MA20 (km_t)`（赢家 `1.698` vs 败家 `1.863 ATR`，控摩擦 `Cliff's delta = -0.171`）与 `轨迹 K 线末段脱离快线加速 (traj_k_fast_surge)`（`0.784` vs `0.889`，`delta = -0.138`），以及 `累计推进透支幅度 (cum_excursion_atr)`（`2.899` vs `3.452`）。
   - `P6`（`双边1跳摩擦占止损比 <= 0.0329` 且 `收盘距MA20 <= 1.9065 ATR` 且 `末段脱离快线加速 <= 0.9148`）在完全未看 OOF 的前提下，令 `10m`（`3,225` 笔 `+206.4 / +160.5 R`）与 `15m`（`2,221` 笔 `+150.4 / +118.1 R`）在全 9 年双成本全部大幅转正，`剔 Top2 品种` 仍 `+131.1 R`，`2019–2024` 连续 6 年盈利（仅 `2016 -23.0 R`、`2018 -22.6 R` 小亏）。
   - **方法论注记（R 分母选择效应）**：在 `Dev` `Y=+1 (E1 >= +1.5R)` 对比中，`cost_1t_r` 呈现正 `Cliff's delta (+0.143)`、`stop_atr_ratio` 呈现负 `delta (-0.175)`，原因是窄止损在相同价格涨幅下更容易跨过 `+1.5R` 门槛；但在真实组合净值上，限制 `cost_1t_r` 上限显著改善 `1t/2t` 净 R 与 `MAR`。
2. **中大周期 `S-B1`（`A2 30m+60m+240m`）无需外挂滤网**：
   - `A2` 原生基线在 `OOF` 上已达 `+396.0 / +349.1 R`（`MAR 8.58`），任何额外阈值都会错杀大趋势起点单；`P4` 虽能把 MaxDD 从 `59.7 R` 压到 `42.1 R`（`MAR 10.05`），但以损失 `-90.9 R` 样本外净利为代价。
3. **`Evo2_Tier_A` 波段（`B2 30m~240m`）的赢单共性 = 大 1 级顺势 + 50/60 细轨托底 + 慢线稳推**：
   - 控摩擦后效应量最高：`大 1 级均线顺逆度 (htf1_trend_align, delta=+0.431)`、`50-60 细轨大背景托底 (fsm_macro_trend_bg, +0.388)`、`轨迹近段慢线推进速度 (traj_slow_vel_mean, +0.343)`；死法为近窗暴涨巨棒（`max_bar_tr, -0.326`）。
   - `B2` 在 `30m (+56.8 R)`、`60m (+89.2 R)`、`240m (+30.0 R)` 盈利稳健，仅 `120m (-3.0 R)` 偏弱；且 `B2` 的 1 参摩擦锁 `P3` 与 3 参 `P5` 在 Dev 与 OOF 双向抬升（`P5` 全 9 年 `+173.0 / +163.8 R`，2 跳成本留存 `94.7%`）。

---

## 三、下一步可拍板方向（等待云端 Gemini 复验本分支后再合入 `main`）

1. **推荐**：先由云端 Gemini 复验 `codex/wo03-winner-loser-trajectory-distill` 分支并准予合入 `main`，同时 ZPJ 可直接用 `8780` 工作台打开 `runs/wo03_workbench_inspection_queues/` 下的 4 份抽检队列（共 120 张卡），肉眼复核 `A1`（防追高 vs 追高失速）与 `B2`（大背景顺势托底 vs 巨棒末端）的盘感一致性。
2. **进入 `Route-D` 真实离散整手终审的候选组合清单（待合入后立项）**：
   - 主力波段双引擎（0 新增入场参数）：`A2_SB1_MainTF (30m+60m+240m)` + `B2_Evo2A_MainTF (30m+60m+240m)` × 固定标尺 `E0 / E1`；
   - 短波段观察对照臂（须单列披露 WO-03 诊断出身，不得伪装已过 WRC）：`A1_SB1_ShortTF` 的 3 参数防追高摩擦锁原型 `P6`（`10m+15m`, Full `MAR 6.30`, MaxDD `56.6 R`）。
3. **不推荐继续做的方向**：停止在 `A2_SB1_MainTF` 上叠加硬拦截滤网，停止在 `B1_Evo2A_15m` 小样本上做几何参数搜索。
