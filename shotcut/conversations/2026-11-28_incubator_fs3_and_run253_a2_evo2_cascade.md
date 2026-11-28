# 会话纪要：2026-11-28 `D-73` 四灯级联 `FS3` 双轨预备役上线 & `Run 253` (`A2` `Evo2 v2 × ma_cascade_v2` 实证沙盒)

## 1. 本轮指令与锁定边界
- **用户指令**：`a+b`（对应 [`Run 252`](../../quant_lib/backtests/2026-11-28_252_forward_stage_spec_and_sleeve_sizing_ag_explore/report.md) 结案拍板选项 `A` + `B`）。
  - **Part `A`（`D-73` 预备役看板双轨上线）**：在完全不触碰正式影子账本（`#1~#26`）、`live_monitor/config.json` 与 `25` 个冻结 `.py` 模块的前提下，将 `Run 252` 胜出的核心三档全阶段轨（`15m..1d` `FS3 × A1a`）与波段中后段袖珍轨（`60m..1d` `P3_FS3 + ORX6`）接入 `live_monitor/incubator/strategies/`，完成单测与 `--once` 全品种巡检同步。
  - **Part `B`（`Run 253` `A2` 沙盒回测）**：在 `Design_2025_2026 ONLY`（`1735689600 .. 1795140000`, `Val_Look = 0`, `MT4_Look = 0`）上检验把 `ma_cascade_v2` 四灯状态机与 `orbit_rail_exit_v2` 挂载到现役预备役主引擎 `M0_Evo2_V2_Base`（`cand_scurve_evo2_full_routed_v2`, `+361.34R`）后的解剖分布、单变量禁追门控（`G1..G4`）、级联离场替换（`EX1..EX3`）、`Tier_B` 级联加权（`W1`）、联合组（`J1/J2`）以及 `100万` 双袖珍仓（`A2 Cap=8 + P3_FS3 Cap=3`）账户表现。
- **硬边界校验（全部通过）**：
  - `25/25` 既有冻结 `.py` 文件 SHA12 零变动；
  - `live_monitor/config.json`、`live_monitor/shadow_strategy_ledger.py`、`live_monitor/shadow_exit_ledger.py` 零改动；
  - `core_v1` `17/17 OK`；`live_monitor/test_incubator.py` + `live_monitor/test_incubator_modular.py` **`14/14 OK`（`20.18s`）**；
  - 零 `big_ma_background`（`MA100/175/300`）导入、零固定跨周期对、零自然日历参数（`D-75`）；
  - `Run 253` 全基准 `0.00R` 精确对账：`M0 Indep = 708.97R (2,234t)`、`M0 SplitBook_ShK1_Cap8 = +361.34R (MaxDD 18.02%, Eq15 +79.83%)`、`Run 252 P3_FS3 Cap8 = +257.71R`、`M0 + P3_FS3 (Cap3, 0.35R) = +417.45R (MaxDD 17.68%)`，`report_num_verify = True`（耗时 `233.77s`）。

---

## 2. Part `A`：已上线 `D-73` 预备役双轨清单、SHA12 与滚窗实测

| 轨道 ID | 预备役插件 (`SHA12`) | 底层薄组装配方 (`SHA12`) | 周期与品种范围 | 阶段分工与离场路由 | `--once` (`900b` 滚窗) 实测统计 (`START_DATE=2026-11-28`) |
|---|---|---|---|---|---|
| `cand_cascade_v2_fs3_core_15m_1d` | [`cand_cascade_v2_fs3_core_15m_1d.py`](../../live_monitor/incubator/strategies/cand_cascade_v2_fs3_core_15m_1d.py) (`1d6f371c8e70`) | [`cascade_v2_fs3_core_15m_1d_v1.py`](../../quant_lib/strategies/cascade_v2_fs3_core_15m_1d_v1.py) (`4130ac73aae4`) | `15m..1d`（`17` 国内品种含 `au/ag`，`15m` 卡 `ATR>=15t`） | `T1 -> FastS + Wait3R_SD2`；`T2.5 -> RTG_F1(3b口袋) + ORX6`；`T3/CS6 -> RTG_F2(2b停顿) + ORX6` | `1,092` 笔（`closed=1,079, open=13`），滚窗净 `2t` **`+462.60R`**（`+0.4287R/t`, `WR 38.55%`） |
| `cand_cascade_v2_p3_fs3_swing_60m_1d` | [`cand_cascade_v2_p3_fs3_swing_60m_1d.py`](../../live_monitor/incubator/strategies/cand_cascade_v2_p3_fs3_swing_60m_1d.py) (`07ebe23e7e27`) | [`cascade_v2_p3_fs3_swing_60m_1d_v1.py`](../../quant_lib/strategies/cascade_v2_p3_fs3_swing_60m_1d_v1.py) (`28dcb4ec213b`) | `60m..1d`（`17` 国内品种含 `au/ag`） | 仅做已成桥中后段：`T2.5 -> RTG_F1`、`T3/CS6 -> RTG_F2`，统一配 `ORX6_OrbitHold_PuffV1_Baton` | `730` 笔（`closed=724, open=6`），滚窗净 `2t` **`+348.51R`**（`+0.4814R/t`, `WR 40.61%`） |

- **工程防坑关键修复（已写入单测防回归）**：
  1. `live_monitor/incubator/runner.py` 在构造 `stripped_tr` 传入 `EXIT_FN` 时只保留 `entry_idx/side/entry_price/stop_price/risk` 五个基础键；[`cascade_v2_fs3_core_15m_1d_v1.py`](../../quant_lib/strategies/cascade_v2_fs3_core_15m_1d_v1.py) 在 `REGIME_FN` 的 `bundle["st_ent_by_idx"]` 中因果缓存 `entry_idx -> st_ent`，确保 `A1a` 在实盘预备役与回测中逐笔路由 `100%` 一致。
  2. 短序列（`<190` 根暖机不足）调用 `simulate_cascade_fs3_exit_from_bundle` 时，先判 `entry_idx >= n_bars - 1` 再读 `regime_ctx["tick"]`，消除 `KeyError: 'tick'` 边界异常。
  3. 状态输出文件：[`cand_cascade_v2_fs3_core_15m_1d.json`](../../live_monitor/state/incubator/cand_cascade_v2_fs3_core_15m_1d.json)、[`cand_cascade_v2_p3_fs3_swing_60m_1d.json`](../../live_monitor/state/incubator/cand_cascade_v2_p3_fs3_swing_60m_1d.json)、总索引 [`signals_index.json`](../../live_monitor/state/incubator/signals_index.json)（当前共 `21` 个活跃预备役策略、`38,233` 条信号）。

---

## 3. Part `B`：`Run 253` (`A2` `Evo2 v2 × ma_cascade_v2`) 完整结果与量化审查结论
- **完整报告与数据**：
  - 报告：[`report.md`](../../quant_lib/backtests/2026-11-28_253_a2_cascade_v2_on_evo2_sandbox_ag_explore/report.md)
  - 结果 JSON：[`result.json`](../../quant_lib/backtests/2026-11-28_253_a2_cascade_v2_on_evo2_sandbox_ag_explore/result.json)
  - 脚本：[`run253_a2_cascade_v2_on_evo2_sandbox.py`](../../quant_lib/backtests/2026-11-28_253_a2_cascade_v2_on_evo2_sandbox_ag_explore/run253_a2_cascade_v2_on_evo2_sandbox.py)（`SHA12 = 36a0c454bdc1`）

### 3.1 解剖发现：`Evo2` 主引擎与 `ma_cascade_v2` 四灯级联属“跨阶段接力伙伴”而非“上下级漏斗”
- `M0_Evo2_V2_Base` 全部 `2,234` 笔独立信号（`+708.97R`：`Gold_Core = 1,154t +459.71R`、`Tier_B = 1,080t +249.26R`）按 `ma_cascade_v2` 拆解：
  - **`S0_Idle_Or_Chop`（尚未形成 `20-35` 轨道的早段反转/起爆）占 `45.6%`（`1,019t`, `+368.14R`, `+0.3613R/t`）**：含 `Gold_Core 275t (+155.11R, +0.5640R/t)` 与 `Tier_B 744t (+213.03R)`。因此若强行要求 `pure_golden_route` 才准开 `Gold_Core`（对照 `G4`），会直接砍掉 `-229.48R Indep`、`Cap8` 从 `+361.34R` 暴跌至 `+248.05R (-113.29R)`。
  - **灯 1 压缩箱体未破沿（`Flag_Unbroken_BoxCoil`）对 `Evo2` 是暴利弹簧而非陷阱**：`772` 笔录得 **`WR 39.25%, +0.5448R/t, +420.59R`**（`Gold_Core 315t +200.06R [+0.6351R/t]`、`Tier_B 457t +220.53R [+0.4826R/t]`）。原因：单均线 `FastS` 在压缩箱内会被来回打脸，但三均线 `Evo2` 在均线拧绳箱体末端触发的 S 弯恰是破箱前夜的蓄力弹簧（与 `Run 240` `S2_BoxCoil +1.07R` 完全一致）。故 `G1a/G1b`（禁箱内）大亏 `-94.29R / -144.55R`，**明确废弃**。

### 3.2 关键变体汇总与冷峻审查（锁定“保持 `M0_Evo2_V2_Base` 不改”）

| 变体 ID | 物理含义 | 受影响笔数 (`WR%`) | 1对1 配对 `ΔIndep 2t` (`H1 / H2`) | 单主账本 `Cap8` (`ΔM0`, `PF / DD% / Eq15%`) | 双袖珍仓 `+P3_FS3 Cap3` `0.35R / 0.50R` | 处置裁决 |
|---|---|---:|---:|---:|---:|---|
| `M0_Evo2_V2_Base` | 现役预备役冻结基准 | `0` | `0.00R` | **`+361.34R`** (`0.00R`, `1.44 / 18.02% / 79.83%`) | **`+417.45R` (`DD 17.68%`) / `+445.37R` (`DD 17.69%`)** | **保持冻结原样** |
| `G1a_Gold_NoBoxCoil` | `Gold_Core` 禁压缩箱内未破沿 | `315` (`37.8%`) | `-200.06R` (`-70.06 / -129.99`) | `+267.05R` (`-94.29R`, `1.36 / 18.32% / 58.02%`) | `+330.35R / +358.26R` | **证伪废弃**（误杀蓄势弹簧） |
| `G3a_TierB_NoOppGrandT3` | `Tier_B` 禁逆向 `T3` 大列车 | **`1`** (`0.0%`) | `+1.25R` (`+1.25 / 0.00`) | `+361.96R` (`+0.62R`, `1.44 / 18.02% / 79.96%`) | `+418.08R / +446.00R` | **否决不采纳**（仅 `N=1` 笔，统计无意义；`n_ma_pos` 已天然覆盖） |
| `G2a_Gold_NoLateExhaust` | `Gold_Core` 禁末浪通量倒挂衰竭 | `56` (`30.4%`) | `-6.13R` (`-8.96 / +2.83`) | **`+380.07R`** (`+18.73R`, `1.47 / 18.02% / 83.96%`) | **`+435.96R` (`Eq15 98.19%`) / `+463.88R` (`Eq15 104.38%`)** | **暂存 `D-77` 条件池**（`Cap8` 腾槽增 `+18.73R`，但 1对1 配对 `-6.13R` 且 `H1 -8.96R`、`au+ag -1.94R`，不贸然改主干） |
| `EX1a_GoldSwingMid_ORX6` | 波段 `Gold_Core` 中后段换 `ORX6` | `50` | `-19.13R` (`-4.72 / -14.41`) | `+327.20R` (`-34.14R`, `1.39 / 18.75% / 69.46%`) | `+385.11R / +413.03R` | **证伪废弃**（`Gold_Core` 在 `S6_T3_Grand` 用 `Wait3R_SD2` `+101.34R > ORX6 +72.44R`） |
| `EX1b_GoldAllMid_ORX6` | 全周期 `Gold_Core` 中后段换 `ORX6` | `193` | `-20.53R` (`-10.24 / -10.29`) | `+362.31R` (`+0.97R`, `1.43 / 17.24% / 83.65%`) | `+423.56R` (`DD 17.11%`) / `+451.47R` (`DD 16.97%`) | **不改主干**（配对 `-20.53R`；唯 `au+ag` 升 `+65.66R->+78.84R` 留备考） |
| `EX2b_TierB_PureCasc_ORX6` | 纯级联 `Tier_B` 升档换 `ORX6` | `44` | **`+6.98R`** (`+1.92 / +5.06`) | `+361.84R` (`+0.50R`, `1.44 / 17.95% / 80.24%`) | `+417.28R / +445.19R` | **留条件池**（配对双半正但对账户总量贡献仅 `+0.50R`） |
| `W1_TierB_PureCasc_Boost1R` | 纯级联 `Tier_B` 仓位 `0.5R->1.0R` | `0` | `0.00R` | `+379.88R` (`+18.54R`, `1.44 / 18.93% / 79.90%`) | `+434.49R / +462.41R` (`DD 18.60%`) | **不采纳**（回撤同步升至 `18.93%`，等回撤 `Eq15%` 无增益） |

---

## 4. 已锁定结论与下一步具体行动选项
- **已锁定架构定论**：
  1. `Evo2 v2`（专吃压缩箱内弹簧起爆与成轨前首浪反转/启动）与 `ma_cascade_v2 + FS3`（专吃成轨后 `T1 -> T2.5 -> T3/CS6` 中途持续推进）在交易生命周期上天然正交互补；**严禁在 `Evo2 v2` 上强叠四灯级联过滤，最佳组合方式就是维持 `cand_scurve_evo2_full_routed_v2` + `cand_cascade_v2_p3_fs3_swing_60m_1d`（及 `cand_cascade_v2_fs3_core_15m_1d`）独立记账、分槽并行**。
  2. 四条预备役核心轨（`Evo2 v1/v2` + `Cascade v2 FS3 Core / Swing P3_FS3`）已在 `live_monitor/state/incubator/` 同台前向运行。
- **下一步拍板选项**：
  - **选项 A（推荐 · 稳健守纪律）**：保持现役预备役组合（`Evo2 v2` 原版 + 新上线的 `FS3 Core 15m~1d` & `P3_FS3 Swing 60m~1d`）零改动静默积累真前向信号，不消耗 `Val_Pre2025` 闭卷次数；期间可转入下一个新行情现象或独立课题研究。
  - **选项 B（解锁国内 `Val_Pre2025` 正式闭卷验证 + 独立子代理复验）**：冻结当前双腿方案（`Core FS3 × A1a` 与 `M0 + Swing P3_FS3 Cap=3 @ 0.35R/0.50R`），在未动过的 `Val_Pre2025`（主要覆盖 `15m..1d`）上执行一次性闭卷跨期检验并启动全新上下文 subagent 复验。
  - **选项 C（探索小周期 `3m~10m` 专属独立快轨 `FS2_T1W1Lock`）**：针对 `Run 252` 暴露出的 `3m~10m` 第一波浅停顿规律（灯 3 `Wave1` 锁赋能 `RTG_F2`），单独在 `3m~10m`（卡 `ATR>=15t` 高信噪比）做独立小周期子账本探索，绝不混入 `15m..1d` 池。
