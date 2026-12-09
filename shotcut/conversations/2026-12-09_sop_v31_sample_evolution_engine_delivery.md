# `AGENT_SAMPLE_EVOLUTION_SOP.md`（`v3.1`）样本进化与老策略双刀蒸馏新底座竣工验收报告

- **竣工日期**：2026-12-09
- **规程版本**：[`docs/AGENT_SAMPLE_EVOLUTION_SOP.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/docs/AGENT_SAMPLE_EVOLUTION_SOP.md)（`SL-SOP-EVOLUTION-V3.1-20261209`）
- **集群分工与模型配置**：
  - `architect`（Gemini 4 Carbon High）：零碰撞接口契约、核图回执与 `research_queues/` 数据结构对齐；
  - `scanner`（Gemini 4 Neon High）：`sample_loader.py` + `wide_context_features.py` + `live_bar_window_scanner.py`；
  - `distiller`（Gemini 4 Neon High）：`strategy_native_distiller.py` + `seed_fast_query.py` 四入口物理隔离与 `CUSUM` / `WRC-SPA` 安检融合；
  - `verifier`（Gemini 4 Neon High）：`tests/test_sop_v31_evolution.py` 独立对抗验收与既有套件全量回归。
- **数据边界与弹匣消耗**：严格锁死 `<= 2024-12-31`，`>= 2025-01-01` K 线进入底表或蒸馏器硬抛 `LeakageGuardError`，`>= 2025` 样本事后字段物理剥离，本次 `OOT_2025 / Vault_2026` 消耗 **`0`**。
- **验收总裁决**：**`56 / 56 PASS`（新增 `UT-V21-01 ~ UT-V21-08` `8/8 OK` + 既有 `phase3_atlas` 与 `phase3_relay` 回归套件 `48/48 OK`）**。

---

## 一、五大核心工程模块落地清单

1. **锚点完整性硬审计与事后剥离（[sample_loader.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/sample_loader.py)）**：
   - 新增 `AnchorConfirmationRequiredError(exit_code=2)`、`AnchorAuditResult` / `AnchorAuditCheck`、`AnchorCandidate`、`classify_triage_role`、`audit_sample_anchor`；
   - 未提供 `--anchor-override` 时，命中缺显式入场时间、`ma_segments` 末端跨度超 `max(4, round(0.25 * f))` 或自动拐点偏移 `> 3` 棒立即阻断并按「快/中线末端首选 → 公共交叠次选 → 慢线拖尾警告末选」输出候选锚点表；
   - 物理剥离 `>= 2025-01-01` 样本全部事后盈亏结局字段（禁止落入 `outcome_side_table`），完整支持四角色 + `morphology_shape_demo`。
2. **实时 `32` 维严格因果过程轨迹与复合形/节奏距离（[wide_context_features.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/wide_context_features.py)）**：
   - 新增 `compute_process_trajectory_32d`、`summarize_trajectory_derivatives`、`process_trajectory_distance`；
   - 自适应窗口（`5-10-20 -> 32`、`10-20-35 -> 40`、`20-35-50 -> 48`、`35-50-60 -> 56`），前疏后密 `8` 个因果采样点 × `4` 条无量纲演化轨（价格相对慢线、快中收敛张开、中慢扇形厚度、中线圆弧坡度）；
   - 实测未来 `t*+1` 极端价格篡改影响 `0.0`，多空镜像误差 `1.36e-12`，正尺度缩放误差 `1.69e-14`，平滑贴线 vs 暴拉急砸假撞点 `D_traj: 0.018 vs 0.604`。
3. **无预筛偏见纯 OHLC 紧凑 K 线底表与全 4 档尺标实扫器（[live_bar_window_scanner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/live_bar_window_scanner.py)）**：
   - 彻底废除以旧回踩死买点池 `pre2025_fast_cache.npz` 代跑新形态检索的做法；支持国内宪法 `15` 标准品种（`futures_index` + `futures_contracts`，物理排除 `SHFE.au / SHFE.ag`）`3m ~ 120m` 与外盘 `XAUUSD / OILUSD` `3m ~ 240m` 紧凑底表构建与读取；
   - 默认锁死同三线尺标 `same_fms`（含 `35-50-60`，主池 `0` 跨尺标混入，`cross_scale_appendix` 独立隔离）→ `2` 条方向符号硬门 + 同尺标经验分位数软惩罚 + 同品种非重叠去重逐关打印漏斗留存数取 Top-500 → 实时 `32` 维过程轨迹精排 → 第 `15` 名 `D_final > 0.38` 或不足 `15` 条触发 `INSUFFICIENT_TRUE_TWINS` 硬拒门；阶段 1 返回对象物理零盈亏字段。
4. **老策略原生账本 `L0 → L4` 双刀蒸馏引擎（[strategy_native_distiller.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/strategy_native_distiller.py)）**：
   - 兼容加载现役 `live_monitor/incubator/strategies/`、全部 `_archive/*/` 归档子目录（含 `2026-12-09_pre_protianqin_cutover/` 与 `2026-12-09_wb_decommissioned/`，`verifier` 独立抓出子目录映射漏洞并由 `distiller` 修复复测通过）、`Preset A/B/C`、`FSM_01..11` 及 Python 回调接口；
   - 阶段 1 时间序确定性零盈亏抽样推 `research_queues/`；阶段 2 凭核图回执跑通 `L0` 原始基准 → `L1` `stop_ticks` 摩擦分层（`Tier-A/B/C` × `0-cost/1t/2t`）→ `L2` Purged CV 浅层白盒第一刀（融合 `18` 维 + `32` 维轨迹衍生 + `cusum_breakout_surge`，硬锁「会做」留存 `>= 80%` 报分子/分母 + 前 `5%` 肥尾留存 `>= 85%` + `wrc_ledger_gate` 安检写账本）→ `L3` `5m/1m` 子线先触 `-1R` 反作弊锁 + `k*` 起跑 `Scratch` + `50%` 拆半仓接力 + `>= 1.5R` `CUSUM` 高浮盈锁利 → `L4` `2016–2022` 独立段与 `2016–2024` 全 `9` 年零改参数盲测。
5. **四大物理权限隔离入口与四维解剖面板（[seed_fast_query.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/seed_fast_query.py)）**：
   - 100% 保留原有辅助符号向后兼容；
   - 新增 `stage1-align`（锚点未过退出码 `2`；递归扫描确保 `0` 收益字段、`0` 定性否决词；队列直写 `strategy-research-v2/MR-模型复盘/research_queues/<task_id>_alignment_queue.json`）、`stage2-dissect`（强制验核图回执与 `alignment_session_hash`，无回执或 `approved_for_stage2=False` 退出码 `3` 阻断并引导模式 C 证盲；解锁后输出完整 4 维解剖面板，含 `cusum_breakout_surge` 分水岭、`negative_avoid` `0x vs 0.5x` 肥尾防误杀表、5 种离场与 `wrc_ledger_gate`）、`distill-strategy`、`fast-triage`。

---

## 二、对抗单测与回归验收成绩单（[test_sop_v31_evolution.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_atlas/tests/test_sop_v31_evolution.py)）

| 单测编号 | 核验红线与对抗场景 | 实测结果 |
| :--- | :--- | :---: |
| `UT-V21-01` | 缺显式锚点且均线段末端错位硬抛 `AnchorConfirmationRequiredError(exit_code=2)`；首选落快/中线末端而非慢线拖尾；`--anchor-override` 放行 | **PASS** |
| `UT-V21-02` | `stage1-align` 直连 `research_queues/`，递归断言 `0` 收益键与 `0` 定性否决词；无核图回执调 `stage2-dissect` 物理阻断（退出码 `3`） | **PASS** |
| `UT-V21-03` | 全 4 档尺标（含 `35-50-60`）与 `3m~120m` 主池 `0` 跨尺标混入；无真同类准确触发 `INSUFFICIENT_TRUE_TWINS` | **PASS** |
| `UT-V21-04` | 外盘 `20-35-50` 在 `2` 条方向硬门 + 分位软惩罚下留存健康并逐关输出漏斗计数 | **PASS** |
| `UT-V21-05` | 实时 `32` 维过程轨迹未来篡改差 `0.0`、镜像与缩放误差 `< 1e-10`、有效区分平滑贴线与暴拉急砸假撞点 | **PASS** |
| `UT-V21-06` | 阶段 2 国内盈亏池严格排除 `SHFE.au/ag`；`Tier-A/B/C` × `0-cost/1t/2t` × 5 离场齐全；`5m` 子线盘中先触 `-1R` 严禁被棒末 `Scratch` 改判 | **PASS** |
| `UT-V21-07` | 现役与归档子目录原生状态机加载、`L2`「会做」留存 `>= 80%` 与前 `5%` 肥尾护栏、`L4` `2016–2022` 跨期盲测、`>= 2025` 抛 `LeakageGuardError` | **PASS** |
| `UT-V21-08` | 旧符号回归兼容 + 阶段 2 分水岭含 `CUSUM` 变点 + 双刀蒸馏强制经 `wrc_ledger_gate` 校验写账本 + 既有 `48` 项单测联跑全绿 | **PASS** |

---

## 三、立即可用的标准 CLI 命令速查

```bash
# 1. 样本通道 · 阶段 1 零盈亏眼机对齐（输出至 strategy-research-v2/MR-模型复盘/research_queues/）
.venv/bin/python -m quant_lib.self_learner.phase3_atlas.seed_fast_query stage1-align \
  --sample-file <样本JSON路径> --window dev_2y

# 2. 样本通道 · 阶段 2 四维解剖面板（凭核图放行回执解锁）
.venv/bin/python -m quant_lib.self_learner.phase3_atlas.seed_fast_query stage2-dissect \
  --queue-file <阶段1队列JSON> --approval-receipt <核图放行回执JSON>

# 3. 策略通道 · 原生账本选图与 L0->L4 双刀蒸馏
.venv/bin/python -m quant_lib.self_learner.phase3_atlas.seed_fast_query distill-strategy \
  --strategy-id "Preset A" --mode stage1
```
