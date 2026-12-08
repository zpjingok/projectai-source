# `self_learner v6.0.2` · Phase 3 双源样本广角图谱、九年双轨真金区与新几何公式缺口裁判纪要

> **日期**：2026-12-08｜**规约编号**：`SL-V6.0.2-P3-ATLAS-20261208`｜**代码包**：[`quant_lib/self_learner/phase3_atlas/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/)
> **状态**：**Stage A 12/12 绿灯冻结 + Stage B 单次全量完成**（零修改 `v5.8.6 / v5.9.x` 冻结包与 `strategy-research-v2/`）
> **弹匣消耗**：**`0` 消耗** — 国内 `OOT_2025` 维持 **`1/3`（剩 2 发）**、`Vault_2026` 维持 **`0/1`**；MT4 `OOT_2025` 维持 **`0/2`**、`Vault_2026` 维持 **`0/1`**。

---

## 一、核心裁决（防忘速览：留什么 / 砍什么 / 下一步）

1. **分支 A（是否开发新 `.py` 几何公式）→ 冻结 18 维核心，拒绝写新 `.py` 指标**：
   - 裁决：`BLIND_SPOT_DETECTED_NO_PROBE_PASSED_3GATES`（核准并入 `v6.1` 探针数 = **`0/4`**）。
   - 虽然 `C2`（`tear=0.4409`）与 `C3`（`tear=0.4593`）触发残差撕裂，但 4 维跨周期/500 棒纯 OHLC 探针（`P1 500棒颈线`、`P2 上级4x已封口K`、`P3 下级微观止损压缩`、`P4 上中下三级斜率共振`）虽全过不变性（门 F1）与正交性（门 F2，`|ρ| <= 0.6266, VIF <= 2.12`），在门 F3 增量检验**全军覆没**（OOF `ΔAUC` 仅 `-0.0004 ~ +0.0021`，且 `P1 / P3 / P4` 国内与 MT4 效应方向相反）。
   - **已证伪死胡同（直接封存，不再投入）**：继续往更长 500 棒箱体或上下周期硬写手工几何新公式无法打破单笔纯 OHLC 预测天花板。
2. **分支 B（入场与出场架构）→ 精准落入「情景 2」**：
   - **保留的唯一真金原型**：**`C0`（蓄势顺排强开型）** — 占 ZPJ 手工样本 `28.8%`（182 条）与影子信号 `22.5%`（794 条），**全图谱唯一一个在国内真实主力合约与 MT4 外盘双轨均显著盈利且高保持率的簇**：
     - 国内真实主力合约（扣 2t）：`3p 宽吊灯 = +0.0699R/笔`（4,051 笔累计 `+283.34R`；扣 1t `+0.0943R`），**合约/指数保持率 `93.8%`**（几乎零指数幻觉）；`48h = +0.1631R`、`96h = +0.3095R`。
     - MT4 外盘（扣 2t）：**双臂全正** — `2R 固定框 = +0.0428R/笔`、`3p 宽吊灯 = +0.1173R/笔`，`48h = +0.2250R`、`96h = +0.2612R`。
   - **明确排除 / 砍掉的黑洞与伪真金**：
     - **`C4`（顶大均线墙逆大河）与 `C6`（深回撤透支）**：国内真实合约 `3p 宽吊灯` 扣 2t 合计失血 **`-1,730.6R`**（`C4 -716.36R`、`C6 -1,014.24R`），MT4 全线为负；现役多个影子策略重仓落在 `C6` 黑洞（`ZC510_*` 占 44%、`P-G120*` 占 45~47%、`NR-P3` 占 59%、`Run48_*` 占 32%）。
     - **`C1` / `C2`（跨市场翻车）**：国内真实合约宽吊灯虽正（`+0.0706R / +0.0330R`），MT4 严重为负（`-0.0940R / -0.1887R`）。
     - **`C3`（伪象限 ① 警示）**：虽因裸持有期 `24h~96h` 为正被自动标进 `Q1`，但真实合约 `3p 宽吊灯` 保持率暴跌至 **`25.9%`**（指数 `+0.1368R` → 真实合约 `+0.0174R`），MT4 双臂全负（`-0.0150R / -0.1067R`），不可当作跨市场真金。
     - **短周期摩擦毒区**：国内真实合约按周期拆解，`15m` 宽吊灯 2t **`-0.0726R`**、`30m` **`-0.0225R`**，而 **`60m` `+0.0159R`**、**`120m` `+0.0428R`**（且 `120m` 连 `2R 固定框` 2t 也为正 `+0.0095R`）；MT4 上 `60m` 宽吊灯 2t `+0.0110R` 最强，`30m` `-0.0577R` 最差。
   - **广角 18D 价值与单笔天花板**：
     - 18 维三重视野明确胜过 6 维局部（聚类轮廓系数 `0.1400 -> 0.1937` [+0.0536]；Runner vs Stop 5 折 Purged OOF AUC 国内 `0.5395 -> 0.5525` [+0.0130]、MT4 `0.5410 -> 0.5756` [+0.0346]）。跨市场共性前排因子为：**低波动率历史分位（越低越出大波段，MT4 `d=-0.183` / 国内 `d=-0.091`）+ 顺大河（`htf2_trend_align`）+ 推浪快回调慢（`pullback_speed_asym`）+ 拒绝过陡斜率（`f_slope_norm` 负相关）**。
     - 但单笔预判 `Runner vs Fade` 仍受限（国内 `18D AUC = 0.5208, Δ=+0.0115`；MT4 `0.5206, Δ=+0.0263`），达不到情景 1 门槛（`ΔAUC >= +0.03`）；且 `C0` 单手宽吊灯 95% 缩尾仍为 `-434.8R`（再次验证 `v5.9.3` 单手下 `Calmar` 与 `95% 缩尾` 互斥）。
   - **下一步具体路线（`v6.1`）**：聚焦 **`C0` 原型 + `60m / 120m`（MT4 `60m / 240m`）**、用 18 维软权重踢掉 `C4/C6` 与过热高波/陡斜率噪声；出场层直接升级为**多手分批止盈（半仓 `2R` 锁 95% 缩尾基本盘 + 半仓 `3p` 宽吊灯抓肥尾）**并复用 `v5.9.3` `G1+` 组合风控层。

---

## 二、Stage A 工程冻结与 12 项对抗单测记录

- **新建独立子包**（零改旧代码）：
  - [`wide_context_features.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/wide_context_features.py)（18 维核心 + 4 维跨周期探针；`macro_vol_regime_pct` 改用原值 `ATR14` 250 棒秩分位保障精确仿射镜像对称；原点平移 `sliding_window_view` 消除长序列 `cumsum` 漂移）
  - [`sample_loader.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/sample_loader.py)（双源加载、递归物理剥离结果字段、单边赢单偏差检测、`research_points` MA 墙钟校验、三级锚点 `t*` 与 `(f,m,s)` 推导、按 `(contract_id, tf)` 分组防缓存抖动）
  - [`sample_atlas.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/sample_atlas.py)（Track 1：2016–2024 冻结鲁棒缩放器、Ward + 对角 GMM、`Novel_Seed` 检测、三方交叉表）
  - [`atlas_history_audit.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/atlas_history_audit.py)（Track 2：国内指数 + 真实主力合约双轨复用 `v5.9.3` 合成器 / `D-75` 5m 子线锁 / `C-01` 跨换月去重叠 / `C-05` 一字板拒单 + MT4 + `2R` vs `3p 宽吊灯` + 象限 III 后台发现 + Runner/Fade Purged OOF）
  - [`formula_gap_detector.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/formula_gap_detector.py)（Track 3：少样本历史孪生召回、近邻残差撕裂度裁判、`P1~P4` 三门准入器）
  - [`run_v60_atlas.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/run_v60_atlas.py)（一键 CLI 与脚本化报告渲染）
  - [`tests/test_v60_atlas.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/tests/test_v60_atlas.py)（`UT-1 ~ UT-12` 对抗单测）
- **Stage A 验收结果**：`12/12 OK`（耗时 `11.98s`）。单测阶段捕获并修复了 3 个真实工程缺陷：① `strip_forbidden_outcome_fields` 改为递归清除嵌套结果键；② `apply_causal_non_overlap_mask` 强制按 `normalize_underlying_symbol` 归并跨换月品种（`rb2405 == rb2410 -> SHFE.rb`）；③ `load_shadow_signals` 兼容 `bar_open_ts / signal_bar_ts` 并按 `(品种, 周期)` 分组加速 10x+。

---

## 三、Stage B 全量体检审计指标与交付物索引

### 3.1 防泄露与工程红线校验
- **运行耗时与内存**：`791.64s`（13.2 分钟），峰值 RSS **`1,105.75 MB < 1,800 MB`**。
- **数据规模**：国内连续指数 `449,722` 事件；国内真实主力合约 **`455,033` 事件（`1,227 / 1,227` 主力段合成，过滤 `stop_ticks<10` 共 16,512 笔，一字板拒单 159 笔）**；MT4 `26,418` 事件；手工入场样本对齐 **`632 / 752`（84.04%，`Novel_Seed` 23 条；未对齐 120 条含单合约日线不足 260 棒 98 条 + MA 校验未过 20 条 + 缺数据 2 条）**；影子全量信号对齐 **`3,526 / 3,880`（90.9%，赢 1,524 / 非正 2,356，`biased_subset_warning = false`）**。
- **零泄露与执行真实性锁**：
  - `domestic_strictly_pre_2025 = true`（`max_close_ts = 1735655400 < 1735689600`）
  - `mt4_strictly_pre_2025 = true`（`max_close_ts = 1735678800 < 1735689600`）
  - `scaler_2016_2024.json` SHA256 = `bec70ddbeba16aa043274b2473015e48d7386def0ed6a44d2d3693c1cfa871b3`
  - 国内真实主力合约 `subbar_incomplete = 0`、`same_symbol_open_violations = 0`（MT4 `XAUUSD 240m` 日收盘休市窗有 `1` 笔触发保守 SL-first 回退）。

### 3.2 7 簇双轨实测总表（2016–2024 扣 2t 口径）
| 簇 | 手工 / 影子 | 象限标签 | 合约 2R 2t (缩尾95%) | 合约 3p 宽吊灯 2t (缩尾95%) | 合约/指数保持率(1t) | MT4 2R / 宽吊灯 2t | 真实评定 |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| **C0** | 182 / 794 | `Q1` | -0.0050R (-57.7R) | **+0.0699R** (-434.8R) | **93.8%** | **+0.0428 / +0.1173** | **唯一跨市场真金** |
| **C1** | 139 / 665 | `Q2` | -0.0080R (-115.8R) | +0.0706R (-358.7R) | 80.3% | -0.0907 / -0.0940 | 仅国内有效，MT4 翻车 |
| **C2** | 86 / 637 | `Q2` | -0.0518R (-274.1R) | +0.0330R (-391.0R) | 69.5% | -0.1065 / -0.1887 | 跨市场翻车 + 撕裂 |
| **C3** | 76 / 244 | `Q1`(伪) | -0.0308R (-263.2R) | +0.0174R (-751.5R) | **25.9%** | -0.0150 / -0.1067 | 保持率坍塌 + MT4 全负 |
| **C4** | 75 / 232 | `Q2` | -0.0961R (-776.3R) | -0.1222R (-1653.2R) | — | -0.1586 / -0.0295 | 逆大河失血黑洞 |
| **C5** | 43 / 349 | `Q2` | -0.0500R (-517.3R) | -0.0177R (-1198.2R) | 10.2% | -0.0569 / +0.0674 | 国内全负 |
| **C6** | 31 / 605 | `Q2` | -0.0679R (-1348.5R) | -0.0760R (-3019.0R) | — | -0.1132 / -0.0194 | 影子重灾黑洞 |

- **象限 III 未画盲区探索（`BG_0 ~ BG_2`）**：`0` 个达标金矿（`BG_2` 国内宽吊灯 2t 仅 `+0.0105R`、MT4 `+0.0236R`，缩尾均负），说明 ZPJ 手工库并未漏掉隐藏在未标注区域的大型纯 OHLC 金矿。

### 3.3 全量交付物路径
1. 主报告：[`sample_atlas_report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/sample_atlas_report.md)
2. Track 2 三大象限与双轨汇总：[`three_quadrants_summary.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/three_quadrants_summary.json)
3. Track 2 Runner/Fade 诊断：[`runner_vs_fade_diagnostics.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/runner_vs_fade_diagnostics.json)
4. Track 3 新几何公式缺口裁判：[`formula_gap_verdict.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/formula_gap_verdict.json)
5. 审计清单：[`audit_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/audit_manifest.json)
6. 辅助落盘：[`scaler_2016_2024.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/scaler_2016_2024.json)｜[`track1_sample_atlas.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/track1_sample_atlas.json)｜[`unaligned_samples.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v60_phase3_sample_atlas/unaligned_samples.json)
