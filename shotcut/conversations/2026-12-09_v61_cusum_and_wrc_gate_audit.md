# 全局多重检验闸门焊死与纯价格无量纲 `CUSUM` 变点双轨盲审报告

- **审计日期**：2026-12-09
- **数据边界与弹匣**：严格锁死 `<= 2024-12-31`，本次消耗 `0`（国内 `OOT_2025` 维持 `1/3`、`Vault_2026` 维持 `0/1`；外盘 `OOT_2025` 维持 `0/2`、`Vault_2026` 维持 `0/1`）
- **工程与安检机验收**：**`PASS`**（`17/17` 项对抗单测全绿；`wrc_ledger_gate.py` 已强制接通 `stats_gate.py` 学生化 WRC + 汉森 SPA 与 `runs/evolution_ledger.jsonl` 全局试次账本，累计试次由 `9` 增至 `10`，核心冻结特征维持 `18` 维）
- **统计与策略准入裁决**：**`REJECT`（双用途均未通过 18 维增量三门与 WRC/SPA 安检闸门，不并入冻结核心，保留为可选诊断插件）**

---

## 一、工程落地清单

1. **全局多重检验安检闸门（[wrc_ledger_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/wrc_ledger_gate.py)）**：
   - 将候选规则相对基准的逐笔/逐波段净收益差值严格按交易日同步聚合为 `(M_trials, T_days)` 日超额矩阵（对 `>= 2025-01-01` 时间戳硬抛 `LeakageGuardError`）；
   - 调用 [stats_gate.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/stats_gate.py) 的平稳块自举学生化白氏现实检验（Studentized WRC）与汉森优越预测能力检验（Hansen SPA），并叠加 `runs/evolution_ledger.jsonl` 历史累计试次折扣；
   - 已焊入 [scratch_timing_learner.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/scratch_timing_learner.py)（对网格内全部候选规则跑全族 WRC/SPA，未过直接判 `NO_OP`）及新探针记账函数 `record_rule_or_probe_trial_to_ledger`（WRC/SPA 不过强制覆写 `verdict = REJECT`）。
2. **纯价格无量纲 `CUSUM` 变点检测器（[cusum_changepoint.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/cusum_changepoint.py)）**：
   - **用途 1（入场前盘整破局变点强度 `cusum_breakout_surge`）**：以前序安静窗波动与快线斜率中位数为基准，计算单侧 Page `CUSUM` 无量纲破局突变统计量；
   - **用途 2（高浮盈 `>= +1.50R` 动能衰减锁利 `check_cusum_high_profit_decay_exit`）**：物理焊死早段平推禁令（传入 `< 1.50R` 直接抛 `ValueError`），仅在浮盈 `>= +1.50R` 时监测反向动能衰减 `CUSUM` 触发 `next_open` 锁利并移交 `WaveRelayEngine` 接力；已挂入 [regime_exit_router.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/regime_exit_router.py) 可选离场开关。
3. **单测验证（[test_v61_relay.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/self_learner/phase3_relay/tests/test_v61_relay.py)）**：新增 `UT-61-16`（`CUSUM` 零前视/多空镜像/尺度不变/早段 `<1.5R` 硬禁令）与 `UT-61-17`（40 组随机碰运气规则被 WRC/SPA 拦截并强制记 `REJECT`），全套 **`17/17 PASS`（0.788 秒）**。

---

## 二、用途 1：入场破局探针 `cusum_breakout_surge` 三门盲审 + WRC/SPA 结果

数据来源：[cusum_3gate_wrc_audit.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/v61_cusum_wrc_audit/cusum_3gate_wrc_audit.json)（国内 15 品种 `60m+120m` 真实主力合约 `34,452` 笔，`18` 维对齐误差 `0.0`；外盘 `60m+240m` `10,653` 笔）

| 关卡 | 准入标准 | 实测数据 | 裁决 |
| :--- | :--- | :--- | :--- |
| **F1 物理不变量** | 因果差 `== 0`、镜像与尺度差 `< 1e-10` | 因果差 `0.0`，镜像差 `3.15e-13`，尺度差 `3.17e-13` | **PASS** |
| **F2 去冗余门** | 与冻结 18 维 `max \|Spearman\| < 0.70` 且 `VIF < 4.0` | `max \|Spearman\| = 0.4882`（最高相关为 `f_slope_norm`），`VIF = 2.0648` | **PASS** |
| **F3 跨市场增量门** | 5 折 Purged OOF `Delta AUC >= +0.02` 且双市场同向 | 单变量方向高度一致（国内 `+0.1354`，外盘 `+0.1336`，**双市场同向正相关**）；但叠入 18 维线性组合后国内 `Delta AUC = -0.00011`（`0.53670 -> 0.53658`），外盘 `-0.00004` | **FAIL** |
| **WRC/SPA 仓位降权门** | 现役 3 席（`6,572` 独立波段，2020–2024 OOF）超额 > 0 且 `SPA p < 0.0317` | 原基准 `+905.05R`；砍低 `CUSUM`（`< Q25` 半仓）降为 `+790.23R`；砍高 `CUSUM`（`> Q75` 半仓）降为 `+758.11R`；`SPA p = 1.0000` | **FAIL** |

- **科学解读**：`cusum_breakout_surge` 本身是一个物理性质极佳、跨市场高度一致的正向趋势强度指标（国内外与 2 跳净收益的单变量秩相关均达 `+0.134 ~ +0.135`），但它的有效信息已经被冻结 18 维中的 `f_slope_norm`、`cum_excursion_atr`、`pre_break_comp_ratio` 联合张成（`R^2 = 0.5157`），因此在 18 维之上无额外样本外 `AUC` 增量；且在现役 3 席上无论砍低值还是砍高值都会误伤真趋势利润（印证 `KNOWN_FACTS KF-11`）。已如实作为第 `10` 次试次记入 [evolution_ledger.jsonl](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/evolution_ledger.jsonl)（`verdict: REJECT`，核心维持 `18` 维）。

---

## 三、用途 2：高浮盈（`>= +1.50R` / `+1.80R`）`CUSUM` 衰减锁利 + 波段接力双轨 OOF 对照

### 3.1 国内现役 3 席（15 品种 `60m + 120m` 真实主力合约，2020–2024 纯样本外，`1,440` 个独立非重叠物理波段，2 跳成本）

| 离场方案 | 总净 R（2 跳） | 95% 缩尾净 R | 月正收益占比 | 均持仓棒数 | 最大回撤 R / % | `MAR_R` | 触发接力腿 | WRC / SPA 检验（vs 宽吊灯） |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **宽吊灯基准 (`trail3p`)** | **`+202.56R`** | `+103.56R` | `55.0%` | `36.3` | **`31.9R` / `28.5%`** | **`+1.27`** | 0 | 基准 |
| 固定 2R 框 (`fixed2r`) | `+88.68R` | `+88.35R` | `60.0%` | `22.7` | `27.8R / 24.6%` | `+0.64` | 0 | — |
| **高浮盈 `>=1.5R` CUSUM 锁利 + 接力** | `+159.18R` | `+116.52R` | **`61.7%`** | `39.0` | `39.4R / 33.1%` | `+0.81` | 63 | 缩尾 `SPA p = 0.352`（未过） |
| **高浮盈 `>=1.8R` CUSUM 锁利 + 接力** | `+171.39R` | **`+121.90R`** | **`61.7%`** | `40.7` | `42.6R / 35.1%` | `+0.81` | 61 | 缩尾 `SPA p = 0.352` / 总 R `p = 1.0` |

### 3.2 外盘黄金原油 `PRESET_C`（`60m + 240m`，2021–2024，`145` 个独立非重叠物理波段，2 跳严苛成本）

| 离场方案 | 总净 R（2 跳） | 95% 缩尾净 R | 月正收益占比 | 最大回撤 R | WRC / SPA 检验 |
| :--- | ---: | ---: | ---: | ---: | :--- |
| 宽吊灯基准 (`trail3p`) | **`-1.82R`** | `-14.76R` | `42.5%` | **`16.6R`** | 基准（注：1 跳为正收益） |
| 固定 2R 框 (`fixed2r`) | `-9.63R` | `-9.71R` | `46.8%` | `17.9R` | — |
| 高浮盈 `>=1.5R` CUSUM 锁利 + 接力 | `-19.82R` | `-19.98R` | `42.5%` | `24.4R` | `SPA p = 1.0`（**FAIL**） |
| 高浮盈 `>=1.8R` CUSUM 锁利 + 接力 | `-22.92R` | `-23.20R` | `40.4%` | `24.7R` | `SPA p = 1.0`（**FAIL**） |

### 3.3 关键实证洞察
1. **高浮盈 `CUSUM` 锁利 + 接力确实能显著抬高日常缩尾收益与月胜率**：在国内 `60m/120m` 现役 3 席上，相对纯宽吊灯，高浮盈 `+1.8R` `CUSUM` 锁利 + 接力把 **95% 缩尾净收益从 `+103.56R` 推高到 `+121.90R`（`+18.34R`），月正收益占比从 `55.0%` 提升至 `61.7%`**，远优于固定 `2R` 框（`+88.68R`）。
2. **但安检闸门（WRC/SPA）发挥了真把关作用，阻止了过早替换宽吊灯**：
   - 在缩尾口径上，`+18.34R` 的提升经平稳块自举检验 `Hansen SPA p = 0.3523 > 0.0313`，统计显著性尚不足以证明非随机波动；
   - 在非缩尾总净 R 与风险收益比上，提前锁利仍漏掉了部分超级趋势肥尾（总净 R `+171.39R` 低于纯宽吊灯 `+202.56R`，`MAR_R` `0.81` 低于宽吊灯 `1.27`，且外盘 `PRESET_C` 上同样跑输宽吊灯）。
3. **顺带印证上一轮周期拆分发现**：一旦剔除 `15m/30m` 噪声周期、聚焦国内 `60m + 120m` 现役 3 席，哪怕在 2 跳严苛成本下，纯宽吊灯本身在 2020–2024 纯样本外的 **95% 缩尾净收益就已经高达 `+103.56R`（总净 R `+202.56R`，`MAR_R 1.27`）**！之前缩尾为负完全是被 `15m/30m` 短周期高频磨损拖垮的。
