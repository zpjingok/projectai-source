# `self_learner v6.1`（`phase3_relay`）全量修复与 2024 年前零弹匣重跑审计报告

- **审计日期**：2026-12-09
- **承接前序初审**：[`2026-12-09_v61_phase3_relay_code_and_oof_review.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/shotcut/conversations/2026-12-09_v61_phase3_relay_code_and_oof_review.md)
- **数据边界与弹匣**：严格锁死 `<= 2024-12-31`，本次消耗 `0`（国内 `OOT_2025` 维持 `1/3`、`Vault_2026` 维持 `0/1`；MT4 `OOT_2025` 维持 `0/2`、`Vault_2026` 维持 `0/1`）
- **工程验收裁决**：**`PASS`**（15/15 项对抗与回归单测全绿；国内与外盘 OOF `subbar_incomplete == 0`；同品种最大净风险 `1.000u`；峰值内存 `1.334 GB < 2.1 GB`；跨市场迁移逐年零前视）
- **策略晋级裁决**：**`NO-GO`（六道硬门 `0/6` 通过，严禁申领 `OOT_2025` 第 2 发弹匣）**

---

## 一、P0 / P1 / P2 工程修复清单与落地验证

1. **消除外盘跨年前视泄露（P0-1）**：[run_v61_oof.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/run_v61_oof.py) 改为 `fold_artifacts_by_year` 按年严格对齐（外盘 `yr` 年仅消费国内 `<= yr-1` 经 7 天清洗后的训练折产物）。
2. **根治固定 `tp_guard_r=2.0` 双向因果错杀（P0-2）**：[scratch_timing_learner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/scratch_timing_learner.py) 废除全局硬编码 `2.0R` 截断，改为按各工况真实止盈 `is_alive_for_regime_tp(k, regime_tp_r)` 因果校验，并新增 `launch_psi_dict(2)` 防止首棒暴涨单被误降级。
3. **补齐跨年清洗与 15m/MT4 子线完整锁（P0-3 / P0-4）**：训练折全量校验所有臂、工况、平推与接力腿退出时刻 `< v_start`；国内 `15m` 接入 `1m` 子线；删除存活棒上冗余破坏性子线处死后，外盘 OOF `subbar_incomplete` 由 `236` 笔清零至 **`0`**，国内 OOF 保持 **`0`**。
4. **全线接通挂空挡核心模块（P1-1 / P1-2 / P1-4）**：
   - [entry_meta_learner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/entry_meta_learner.py) 修正 `Q1_CORE_GOLDMINE_ids`（`[0]`）与 `Q2_ILLUSION_OR_NOISE_BAN_ids`（`[1,2,3,4,5,6]`）真实键名并加载 7 质心；
   - [portfolio_sim_v61.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/portfolio_sim_v61.py) 引入 `breakeven_ts` 动态裸风险归零（放行合法工况 III 保本后接力单），分离接力腿与主波段簇选举；
   - [run_v61_oof.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/run_v61_oof.py) 实跑 `EntryMetaLearner`、`WaveRelayEngine`、`simulate_v61_portfolio`（`v5.9.3 G1+`）、`aggregate_wave_cluster_means` 与宪法 7 项必报拆表。
5. **修正空间墙分布错配与 1 手/分仓仿真缺陷（P1-3 / P1-6）**：[regime_exit_router.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/regime_exit_router.py) 改以宏观均线墙 `dist_to_macro_ma_wall_atr` 判定工况 I/III 门槛（国内现役 3 席工况 I 占比由畸形的 `86.6%` 修正至 `54.5%`，工况 II 升至 `44.7%`，工况 III 由 `4` 笔升至 `38` 笔）；补齐 1 手兼容轨独立 `hold_bars_1lot / exit_ts_1lot` 与分仓当根盘中打保本校验。
6. **堵死起跑学习器训练内数据窥探（P1-5）**：[scratch_timing_learner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/scratch_timing_learner.py) 改用 70%/30% 折内时序切分、接入 `MonotonicScratchAdvantageModel` 物理一致性蒸馏、强制 `γ=0.0` 与 `γ=0.5` 双口径严格为正，并统一训练/验证 `k_launch = 2`。
7. **对抗与回归单测（Stage A）**：[test_v61_relay.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/tests/test_v61_relay.py) 扩充至 `15` 项（强化 `UT-61-08`、`UT-61-12` 真实 15 品种流式压测，新增 `UT-61-14`、`UT-61-15`），运行结果 **`15/15 PASS`（0.752 秒）**。

---

## 二、全量 2024 年前零弹匣 OOF 真实数据（2020–2024 国内 / 2021–2024 外盘）

数据来源：[regime_relay_comparison.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v61_phase3_relay_oof/regime_relay_comparison.json)、[audit_manifest.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v61_phase3_relay_oof/audit_manifest.json)、[scratch_laws_report.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v61_phase3_relay_oof/scratch_laws_report.md)

### 2.1 国内现役 3 席（15 品种 × `15m/30m/60m/120m` 真实主力合约，2020–2024 OOF，2 跳成本）

| 策略臂 | 笔数 | 1 跳 / 2 跳净 R | 95% 缩尾净 R | 剔除前 5% 大单 | 月正占比 | 均持仓棒数 | 最大回撤 R / % | 卡玛 | 剔除前 2 品种 / 15 品中位数 | 真止损率 / 均穿损 | 正年 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 宽吊灯基准 (`arm_trail3p`) | 3,199 | `+176.7 / +116.9R` | `-10.2R` | `-749.1R` | `58.3%` | `60.8` | `91.9R / 62.5%` | `+0.23` | `+33.1R / +6.9R` | `61.0% / 0.086R` | `4/5` |
| 固定 2R 框 (`arm_fixed2r`) | 4,578 | `+129.8 / +44.5R` | `+43.1R` | `-409.5R` | `60.0%` | `40.2` | `86.3R / 62.1%` | `+0.00` | `-6.5R / +2.4R` | `57.0% / 0.081R` | `3/5` |
| 无底仓全平接力 (`arm_flat_relay`) | 5,011 | `+135.3 / +41.0R` | `+36.6R` | `-504.1R` | `58.3%` | `34.7` | `123.0R / 74.6%` | `-0.01` | `-80.6R / -1.3R` | `54.9% / 0.079R` | `3/5` |
| 仅工况分流 (`arm_regime_only_2lot`) | 4,955 | `+79.1 / -12.2R` | `-25.1R` | `-558.9R` | `55.0%` | `35.5` | `136.6R / 77.8%` | `-0.13` | `-125.3R / -3.0R` | `55.1% / 0.078R` | `3/5` |
| v6.1 全量 2 手 (`arm_v61_full_2lot`) | 4,976 | `+128.8 / +35.3R` | `+23.3R` | `-512.9R` | `56.7%` | `34.9` | `131.6R / 76.7%` | `-0.02` | `-87.2R / -4.6R` | `54.9% / 0.079R` | `3/5` |
| v6.1 全量 1 手 (`arm_v61_full_1lot`) | 4,981 | `+129.2 / +35.7R` | `+22.6R` | `-516.2R` | `58.3%` | `35.0` | `133.3R / 77.1%` | `-0.02` | `-85.3R / -4.2R` | `55.0% / 0.079R` | `4/5` |
| v6.1 + G1+ 组合风控 (`portfolio_g1plus`) | 2,236 | `+54.3 / +13.9R` | `+11.8R` | — | `53.3%` | — | `48.0R / 22.4%` | `+0.02` | — | — | `3/5` |

- **国内按周期拆解（2 跳）**：
  - `arm_v61_full_2lot`：`120m +25.1R`（274 笔，均 `+0.091R`）｜`60m +14.5R`（497 笔，均 `+0.029R`）｜`15m +20.1R`（3,055 笔，均 `+0.0066R`）｜`30m -24.3R`（1,150 笔，均 `-0.021R`）。
  - `arm_trail3p`：`120m +40.7R`（160 笔，均 `+0.254R`）｜`60m +50.1R`（324 笔，均 `+0.155R`）｜`30m +21.5R`（714 笔，均 `+0.030R`）｜`15m +4.6R`（2,001 笔，均 `+0.0023R`）。
- **国内按自然年拆解（`arm_v61_full_2lot` 2 跳）**：`2020: +20.7R`｜`2021: -6.5R`｜`2022: +61.9R`｜`2023: +39.5R`｜`2024: -80.3R`（挂载 `G1+` 后 2024 亏损由 `-80.3R` 压窄至 `-18.4R`）。

### 2.2 外盘 MT4 现役 3 席（`XAUUSD/OILUSD` × `30m/60m/240m`，国内逐年无前视迁移 2021–2024，2 跳成本）

| 策略臂 | 笔数 | 1 跳 / 2 跳净 R | 95% 缩尾净 R | 月正占比 | 均持仓棒数 | 最大回撤 % | 正年 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 宽吊灯基准 (`arm_trail3p`) | 1,042 | `+42.7 / +20.6R` | `-60.3R` | `41.7%` | `51.1` | `42.0%` | `2/4` |
| 固定 2R 框 (`arm_fixed2r`) | 1,535 | `-49.2 / -82.2R` | `-82.9R` | `39.6%` | `31.8` | `64.0%` | `0/4` |
| 仅工况分流 (`arm_regime_only_2lot`) | 1,612 | `-9.5 / -43.8R` | `-46.0R` | `45.8%` | `29.9` | `54.4%` | `1/4` |
| v6.1 全量 2 手 (`arm_v61_full_2lot`) | 1,624 | `+6.4 / -29.3R` | `-31.7R` | `43.8%` | `29.7` | `53.2%` | `1/4` |
| v6.1 + G1+ 组合风控 (`portfolio_g1plus`) | 1,618 | `+6.6 / -29.0R` | `-31.4R` | `43.8%` | — | `30.8%` | `1/4` |

### 2.3 六道晋级硬门裁决表（主轨 `primary_active3`）

| 硬门 | 门槛 | 修复后实测值 | 状态 |
| :--- | :--- | :--- | :--- |
| Gate 1：缩尾双正 | 国内与外盘 `w95 > 0` | 国内 **`+23.27R`** / 外盘 `-31.70R` | **FAIL**（外盘负） |
| Gate 2：月度稳健与逐年全正 | 月正 `>= 65%` 且逐年全正 | 月正 `56.7%`、正年 `3/5`（2021/2024 负） | **FAIL** |
| Gate 3：起跑 Scratch 真增益 | 相对仅工况分流 `delta > 0, p < 0.05` | `delta = 0.00000R, p = 1.0`（国内全 `NO_OP`） | **FAIL** |
| Gate 4：资金效率与回撤 | `MaxDD <= 15%`、`Calmar >= 1.35`、效率 `+35%` | 效率 **`+357.7%`**（通过），但 `MaxDD 76.7%`（G1+ `22.4%`）、`Calmar -0.02` | **FAIL** |
| Gate 5：抗基差与零缺子线 | 合约/指数保持率 `>= 75%` 且双轨 `subbar_inc == 0` | 双轨 `subbar_inc = 0/0`（通过），但保持率 `60.46%`（被 `15m` 拖低） | **FAIL** |
| Gate 6：跨市场双正 | 国内与外盘笔均 `> 0` | 国内 **`+0.0071R`** / 外盘 `-0.0180R` | **FAIL**（外盘负） |

---

## 三、核心实证结论（什么有效、什么被证伪）

1. **证真有效**：
   - **波段接力（Wave-Relay）**：在双市场均产出正向增量——国内 178 条接力腿将净 R 由 `-12.2R` 拉升 `+47.5R` 至 `+35.3R`（缩尾由 `-25.1R` 翻正至 `+23.3R`）；外盘 43 条接力腿将净 R 由 `-43.8R` 拉升 `+14.5R` 至 `-29.3R`。
   - **动态工况 + 接力相对宽吊灯的缩尾优势统计显著**：国内配对缩尾增量 `+0.0318R/笔`（`p = 0.0095`），外盘 `+0.0705R/笔`（`p = 0.0010`），周转效率提升 `+357.7%`。
2. **客观证伪 / 未达标**：
   - **起跑主动平推（Scratch）在纯 OHLC 现役 3 席上无效**：堵住训练内 396 组窥探后，国内三档与外盘独立 OOF 全部诚实输出 `NO_OP`（国内验证段工况 II/III 触发反亏 `-0.072R / -0.196R`），与 `KF-16` 结论一致。
   - **15m/30m 混入大周期池拖垮整体质量**：国内 `15m` 占 61.4% 交易笔数但 2 跳笔均仅 `+0.0066R`、`30m` 净亏 `-24.3R`，导致 2024 年单年大亏 `-80.3R` 且把合约保持率拉低至 `60.5%`；而大周期 `60m/120m` 上宽吊灯依然以 `+50.1R / +40.7R`（剔除前 2 品种仍正 `+33.1R`）全面领先。
   - **外盘不能硬绑国内双强席位**：`F01/F09` 在外盘持续拖累，仅 `Preset C` 顺大河浅蹲具备跨市场通杀能力。
