# Muse 与 Codex 分阶段对齐与执行投喂提示词（单主干 `main` 零冲突版）

以下提示词严格对齐 `NOW.md`（基线 `7bf05747`，`WO-2.1` `f61a242f`）单主干治理规范，分阶段投喂，严禁一次性混合执行。

## 阶段一：投喂给 Muse（对齐裁决书 + 复验 `WO-2.1` 并签发 `WO-3`）

```text
请审阅并归档《Gemini 终审对齐裁决书：多尺度递归学习的正确数学路径、对 Codex 报告的四项修正与三步路线》（`2026-12-26_GEMINI_ALIGNMENT_VERDICT_RECURSIVE_G1_AND_WO3_PRIORITY.md`）：

1. 路线锁死：完全采纳三步收敛主序——
   - 第一步（当下唯一主任务）：完成 `WO-2 / WO-2.1` (`f61a242f`) 独立复验并立即签发 `WO-3 [S2 ∥ S3]`，绝不在此刻分兵开 `HP-01..05` 五张平行工单；
   - 第二步（`WO-3` 收官后）：仅跑 1 个 20 分钟 `M = 0` 只读脚本 `G1-Coverage-Audit`，输出老策略 `±3` 棒覆盖遗漏表（表 2A）与 `A..F` 六组反例 `+4/-2 ATR` 纯价格首达表（表 2B）；
   - 第三步（条件激活）：仅当表 2A 漏检率 `>= 30%` 且表 2B 证实 `(A ∪ F)` 显著领先单层 `C` 与老巡航 `E` (`>= +3.0pp`, 整簇 `p <= 0.05`) 时，用 16 维跨对数周期权重共享连续图递归（`ScaleGraphRecursionV1`，`K = 1` 滚动单曲线）升级 `G1-RollingAuto`，彻底替代离散符号组合树枚举。
2. `WO-3` 待决参数拍板建议：
   - 训练权重列采用首单口径 `w_cand3_sqrt_dampened`；
   - `5m` 档因 `WTA-Onset` `N_eff_primary = 791 >> 80` 且覆盖 `25/25` 品种，采用 `5m` 独立分桶；
   - 在 `WO-3` 报告中附列 1 项 `F2+F3` 嵌套特征族在老策略池内的边际贡献对比。
请完成 `WO-2.1` 独验并签发 `WO-3` 自包含施工单。
```

## 阶段二（待 `WO-3` 收官封板后投喂给本地 Codex）：20 分钟只读 `G1-Coverage-Audit`

```text
请严格在 `main` 主干只读模式下执行对齐裁决书 `4.2` 节定义的第二步轻量判别门 `G1-Coverage-Audit`（`M = 0`, `GPU = 0h`）：

【硬性只读红线】
1. 严禁修改或暂存任何已封板目录（`runs/evolution_ledger.jsonl`、`work/evo_d13_*`、`work/wo1_*`、`work/wo2_*`、`work/wo3_*`）及 `strategy-research-v2/`。
2. 所有代码与输出仅写入新建隔离目录 `work/g1_coverage_audit_pre20/`，全局读取严格限制 `close_ts < 1577836800` 且物理屏蔽 `T5` 锁定品种。

【执行内容】
1. 放入对齐包中的 `src/scale_graph_recursion_v1.py` 与 `tests/test_scale_graph_recursion_zero_trust.py`，先跑通零信任单测（确认 `Future-Tamper == 0.0`、`Mirror-Symmetry <= 1e-13`、`11:30 vs 13:45` 区分与 `Group A..F` 判定无误）。
2. 基于 `scripts/run_g1_coverage_and_af_audit_template.py` 流式扫描 `U25` (`5m, 10m, 15m, 30m, 60m`) 全部 25 个研究品种（带 `W_max = 10` 交易日静态五大板块波簇标准误与 `B = 2000` 整簇 Bootstrap `p` 值），生成并输出：
   - `tables/table_2a_pot1_coverage_matrix.csv`（统计三层分形、双层嵌套、单层 S、破坏/老巡航四类结构被 `Pot-1_Core5` `±3` 棒覆盖的比例与未覆盖独立波簇 `N_eff_miss`）；
   - `tables/table_2b_af_counterfactual_first_passage.csv`（统计 `A..F` 六组在 `+4/-2 ATR60` `H=32` `Adverse-Stop-First` 纯价格尺子下的首达胜率、`A vs F` 顺序差异、`(A ∪ F) vs C` 与 `(A ∪ F) vs E` 差值及整簇 Bootstrap `p` 值）；
   - `G1_COVERAGE_AUDIT_REPORT.md` 与 `SHA256_MANIFEST.json`。
3. 依据 `miss_rate >= 30%` 且 `(A ∪ F) - max(C, E) >= +3.0pp (p <= 0.05)` 双门给出是否立项 `WO-G1-AUTO-01` 的客观数字结论，立即停机待命（`M = 0`）。
```
