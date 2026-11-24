2026-11-20：[策略地图](../e08_backtest/runs/STRATEGY_MAP.md)已按Run158、MT4-005及26个独立影子ID整理，含白话判断、子策略关系、未接候选与目录反查。

# 策略名册（当前登记至 Run 158，共 26 个独立账本 ID）

资金候选默认至少 30 笔已平仓并报告扣 2 tick 压力结果；按账户净收益、风险、资金占用、样本外表现及组合增量评估。随机 z 用于归因。资金风险限额与进组合由 ZPJ 确认；冻结实验按原标准结案。见 [项目宪法](../AGENTS.md)。

## 当前账本版本

下表按策略 ID 登记。主组合为前三行 × X-CH3 × 未保本最多 7 笔，对照组合为同成员 × X-0 × 同上限。各策略还有 X-0 对照。冻结日按账本代码原值抄录，实际可计入前向的时点应核对版本冻结记录。各版本独立账户采用单品种 K=1。除明列分层风险的版本外按基准 1R 记账。并列版本保留原席位；深扇区继承 Run 48 周期对。W25 表示跳过初始止损宽于 2.5 ATR 的信号。

| 策略 ID | 役别 | 入场、周期及版本差别 | 主离场 | 登记冻结日 | 版本依据 |
|---|---|---|---|---|---|
| `Run48_Base` | 现役主干及组合 | 现役双周期主干基线 (5 周期对) | X-0 主干 / X-CH3 组合 | `2026-11-09` | [Run 48](../e08_backtest/runs/2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity) |
| `P-G120` | 现役影子主组合 | 主候选影子账 (120m 单图三档均线齿轮) | X-CH3 | `2026-11-09` | [Run 64](../e08_backtest/runs/2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity) |
| `P-H05` | 现役影子主组合 | 深扇区独立子策略影子账 (1.75<d<=2.50) | X-CH3 | `2026-11-09` | [Run 64](../e08_backtest/runs/2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity) |
| `P-DRL` | 预备役·独立影子 | 日线/2日线触发->15m~60m 下钻影子账 | X-CH3 | `2026-11-09` | [Run 64](../e08_backtest/runs/2026-11-10_64_第三批新策略与分仓组合层及深扇区独立子策略检验_antigravity) |
| `P-G10m` | 预备役·独立影子 | 小周期 B 批过线影子账 (10m 单图三档齿轮 · Stop>=14t · Run 69) | X-CH3 | `2026-11-11` | [Run 69](../e08_backtest/runs/2026-11-11_69_小周期测试B批_3m至15m单图三档齿轮与新周期对及止损Tick分档检验_antigravity) |
| `S-E2_2L3L` | 预备役·独立影子 | 严格 S 弧入场，只留背景 2/3 层，30m～1d | X-CH3 | `2026-11-17` | [Run 123](../e08_backtest/runs/2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity) |
| `S-B1_Intra` | 预备役·独立影子 | S-Trend Run 121 日内 B1 (`10m~30m` · Stop>=14t · 修反色K Bug) | X-CH3 | `2026-11-17` | [Run 123](../e08_backtest/runs/2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity) |
| `M-Fan_Onset` | 预备役·独立影子 | 多均线展开首根顺势 K (`30m~1d` · M1 确定性落地 · 零随机) | X-CH3 | `2026-11-17` | [Run 123](../e08_backtest/runs/2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity) |
| `M-Chan_Turn` | 预备役·独立影子 | 多均线轨道回踩拐头首根 K (`30m~1d` · M2 确定性落地 · 零随机) | X-CH3 | `2026-11-17` | [Run 123](../e08_backtest/runs/2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity) |
| `F-SB1_StepBE` | 预备役·独立影子 | 积木插件：周期对 5对 × B2_SB1 × W25 × `X-CH3_StepBE` (主推轨为阶梯保本) | StepBE | `2026-11-17` | [Run 128](../e08_backtest/runs/2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore) |
| `S-B1_StepBE_W25` | 预备役·独立影子 | 积木插件：单图 `10/15/30m` × B2_SB1+River × W25 × `X-CH3_StepBE` (主推轨为阶梯保本) | StepBE | `2026-11-17` | [Run 128](../e08_backtest/runs/2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore) |
| `U3-Wave_Tiered` | 预备役·独立影子 | 积木插件：单图 `10/30/60m` × B3_U3+River × C2分层(0.5~1.4x) × `X-CH3` | X-CH3 | `2026-11-17` | [Run 128](../e08_backtest/runs/2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore) |
| `P-G10m_StepBE_W25` | 预备役·独立影子 | 换装升级：10m 齿轮河内盘整(Tangle)+G1/G2前两档 × W25 × `X-CH3_StepBE` (Run 130 A2 · 原版 `P-G10m` 保留不动) | StepBE | `2026-11-17` | [Run 130](../e08_backtest/runs/2026-11-17_130_P-G10m河内盘整与前两档过滤消融及帕累托前沿刷新_antigravity_explore) |
| `P-G120_Tiered` | 预备役·独立影子 | 换装升级：120m 齿轮 × W25 × C2分层(0.5~1.4x) × `X-CH3` (原版 `P-G120` 保留不动并列对照) | X-CH3 | `2026-11-17` | [Run 129](../e08_backtest/runs/2026-11-17_129_存量老策略换装新积木正交回测与全库帕累托前沿总榜_antigravity_explore) |
| `ZP-5m10m_LC6` | 预备役·独立影子 | 零常数超短：自然微谷首恢复 × 低摩擦6品种 (`5m+10m · >=8t & cr<=18% · StepBE · D-68`) | StepBE (`max(0.15R, 2t)`) | `2026-11-18` | [Run 133](../e08_backtest/runs/2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore) |
| `Run48_D6_ContFail` | 预备役·独立影子 | 零常数分仓：实盘 5 周期对 × `Run48_D3` × `X-ContFail_D6` 二次延续失败平半保本+滚动 (`D-68`) | D6 (`max(0.15R, 2t)`) | `2026-11-18` | [Run 133](../e08_backtest/runs/2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore) |
| `NR-P1_B3B_LC6` | 预备役·独立影子 | `Pool 1 v2 (35-50-60)` × `B3B 青少年旺盛期` × 低摩擦6品种 (`3m+5m+10m · >=8t & cr<=18%`) | StepBE (`max(0.15R, 2t)`) | `2026-11-18` | [Run 135](../e08_backtest/runs/2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore) |
| `NR-P3_Big_120m2d` | 预备役·独立影子 | `Pool 3 (10-20-35)` 中大周期趋势池 (`120m~2d` · 全15品种) | StepBE (`max(0.15R, 2t)`) | `2026-11-18` | [Run 135](../e08_backtest/runs/2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore) |
| `P-G10m_Char1v2_R2` | 预备役·独立影子 | `10m` 齿轮 `A2 (Tangle+G1/G2+W25)` × `Char1_v2 (PatchA)` 末端禁入 + `R2` 慢线S重接 (全15品种 · 原版 `P-G10m_StepBE_W25` 保留对照) | StepBE (`max(0.15R, 2t)`) | `2026-11-18` | [Run 141](../e08_backtest/runs/2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore) |
| `NR-P1_B3B_X1d` | 预备役·独立影子 | `NR-P1_B3B_LC6` 叠 `H-31` `1.5R~3.0R` 盲区 `Char1_v1(5/10 or 10/20)` 收紧 2-bar 极值 (LowCost6 · 原版 `NR-P1_B3B_LC6` 保留对照) | `X-CH3_StepBE_Char1X1d` | `2026-11-18` | [Run 140](../e08_backtest/runs/2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore) |
| `ZP-5m10m_Skip510` | 预备役·独立影子 | `ZP-5m10m_LC6` 叠 `SkipChar1_v1(5/10)` 末端禁入 (LowCost6 · 原版 `ZP-5m10m_LC6` 保留对照) | StepBE (`max(0.15R, 2t)`) | `2026-11-18` | [Run 140](../e08_backtest/runs/2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore) |
| `P-G10m_Char1v1_R2` | 预备役·独立影子 | `10m` 齿轮 `A2 (Tangle+G1/G2+W25)` × `Char1_v1` 末端禁入 + `R2` 慢线S重接 (全15品种 · 零 `PatchA` 补丁 · 与 `P-G10m_Char1v2_R2` / `P-G10m_StepBE_W25` 并列前向对照) | StepBE (`max(0.15R, 2t)`) | `2026-11-18` | [Run 139](../e08_backtest/runs/2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore) · [Run 142](./2026-11-18_sample_to_formula_review.md) |
| `WTA-E0_ZC3T_Slope` | 预备役·独立影子（主推基线 #23） | 全 `15` 品种 × `8` 周期 (`240m..3m` 大周期优先) × 零白名单 `U_Gate2` × `WT_A` × `E0_Base[ZP_V0 ∪ NR_P1_Youth]` × `~ZC_3Tier_Slope` × `K=1` | StepBE (`max(0.15R, 2t)`) | `2026-11-18` | [Run 152](../e08_backtest/runs/2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore/report.md) |
| `WTA-Onset_ZC3T_Slope` | 预备役·独立影子（A/B对照 #24） | 全 `15` 品种 × `8` 周期 (`240m..3m` 大周期优先) × 零白名单 `U_Gate2` × `WT_A` × `Onset[ZP_OnsetUp ∪ NR_P1_Youth]` × `~ZC_3Tier_Slope` × `K=1`（与 #23 同底座 A/B 赛马） | StepBE (`max(0.15R, 2t)`) | `2026-11-18` | [Run 152](../e08_backtest/runs/2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore/report.md) |
| `ZC510_All_NonCR_Wait3R` | 预备役·独立影子（A/B基线 #25） | 全 `15` 国内品种 × `9` 周期 (`2d..5m` 大周期优先) × 零常数 `ZC510_Curv_All` × `NonCR` × `G_14t_W25` (`pb` 止损) × 共享 `K=1` | `X-CH3_Wait3R` (不锁StepBE · `>=3R` 3ATR吊灯 · 48根超时) | `2026-11-20` | [Run 156](../e08_backtest/runs/2026-11-19_156_ZC510_All_NonCR冻结闭卷Val_Pre2025跨期验证与止损波次时钟对照_antigravity/report.md) · [Run 158](../e08_backtest/runs/2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity/report.md) |
| `ZC510_All_NonCR_BigA2_Wait3R` | 预备役·独立影子（A/B对照 #26） | 全 `15` 国内品种 × `9` 周期 (`2d..5m` 大周期优先) × `ZC510_Curv_All` × `NonCR` × **`BigA2`** (`60m..2d` 顺大河 `WithRiver` 时关 `W2+`) × `G_14t_W25` × 共享 `K=1` | `X-CH3_Wait3R` (同 #25，纯入场A/B赛马) | `2026-11-20` | [Run 158 M03](../e08_backtest/runs/2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity/report.md) |

**同 ID 的配方变更与账本口径补正**：
- `P-G10m_StepBE_W25`：Run 129 换装版与 Run 130 的 A2 版沿用同一账本 ID；A2 新增“河内盘整 + G1/G2”限制，原版 `P-G10m` 仍独立。两版切换前存档中历史交易的配方归属待核，合并结果不能当作 A2 的纯前向证据。
- **`StepBE` 净保本保护下限（采纳 Codex §2.3 & §3.4）**：`live_monitor/shadow_exit_ledger.py` 中 `X-CH3_StepBE` 与 `X-ContFail_D6` 在触发 `+2.0R` 阶梯提损时采用 `be_offset = max(0.15 * risk, 2.0 * tick_size)`；所有 `>= 14t` 策略（`2/14 = 0.1428R <= 0.15R`）零变化，`8~13t` 超短单（`ZP-5m10m_LC6`、`NR-P1_B3B_LC6`）保证触发保本后打损仍覆盖 `2 tick` 净成本（不再净亏 `-0.10R`）。
- **`river_state` 归因修复（采纳 Codex §2.4）**：`live_monitor/shadow_strategy_ledger.py` 中 `_scan_sb1_intra_live` 与 `_scan_se2_2l3l_live` 取消硬编码 `"all_aligned_with_river"`，改为实时因果计算 `_compute_single_chart_river_state`（同时保持 `skip_counter_river="none"` 对齐 Run 121 / Run 123 原入场集）。
- **`LowCost6` 品种选择偏误与 Run 143 / 145 实测底线及外推约束**：`LowCost6`（`SHFE.ni, INE.sc, GFEX.lc, SHFE.sn, CFFEX.IM, SHFE.br`）最早出现于 Run 131 PLAN，兼具「物理低摩擦（能过 `>=8t & cr_d57<=18%`）」与「历史回测表现印象（Run 69/71 `sc/lc/IM` 利润集中 + `S-0506 ni`）」双重来源，含样本内品种选择偏误。**Run 143 Part 2（`3m~10m` 全 15 品种仅卡 `>=8t & cr_d57<=18%`）触发失败标准**：剔除 `LowCost6` 后的 `Other9_PhysGateOnly` 亏损——`NR_Base/X1d`（`1423/1452` 笔）**`D-57 -16.85% / -17.59%, 2t -120.0R / -123.7R, PF 0.95`**, 前向 `-3.91R / -10.43R`；`ZP_Base/Skip510` 扣 `2t` 为 **`-29.9R / -16.7R`**。**两条资金与预期底线**：① 超短 `3m~10m` 资金与风险评估以 **`All15` 口径作参考底线**（如 `NR_Base` `PF 1.20 / 等15%DD +56.64%`，不用 `LC6` 的 `1.44 / +107.01%` 作无偏预期）；② **`10m` 及以下年化（如 `P-G A2 10m +122.8%/y`、`NR LC6 +151.8%/y`）只视作小周期上限，绝不外推至 `15m/30m`**（同期 `30m` `P-G A2` 为 `+7.3%~+19.6%/y, PF 1.05~1.11`，`NR 15m+30m LC6 Des +17.9%/y`）。另 Run 145 拆分 `15m` / `30m` 独立分表并对齐撞车优先级后，`30m` 独立 `Pre2025`（`Look_Count=2`）上 `PG_A2_v3a +68.5R` / `patchA +64.1R` / `v1 +46.0R` / `Base +36.9R`，`NR 15m+30m LC6 Pre25 +47.4R (PF 1.46)`、`ZP_Skip510 LC6 Pre25 +60.6R (PF 1.73, DD 4.6%)`；`v1` 的 `±20%` 敏感度区间（`120.9%~167.9%`）只作稳健验证，不据此改用 `loose20`。
- **`P-G10m` 三席并行事前裁判节点（2026-11-18 锁定）**：`P-G10m_StepBE_W25`（#13）、`P-G10m_Char1v2_R2`（#19）与 `P-G10m_Char1v1_R2`（#22）三席**各自攒满 `>= 30` 笔 `2026-11-18` 起新平仓交易后再做对比裁判，期间严禁改动入场/离场公式与阈值**。
- **`#23 WTA-E0_ZC3T_Slope` 与 `#24 WTA-Onset_ZC3T_Slope` 双挂 A/B 事前裁判节点与如实披露（2026-11-18 锁定）**：`#23 WTA-E0_ZC3T_Slope`（主推基线）与 `#24 WTA-Onset_ZC3T_Slope`（起爆扩招 A/B 对照）登记 `strategy_freeze_date = "2026-11-18"`，自 `2026-11-18` 起**各自攒满 `>= 50` 笔新平仓交易后做配对裁判**（比较扣 2t 净 R、最大回撤与边际差异单盈亏），胜出者保留，落败者退役，期间严禁改公式。须如实写明三条边界：① **`Pre2025` 覆盖 `15m~240m`（`3m~10m` 为 `2025-26` 设计段）**；② **`STR-V2-0012/S-0585 (120m)` 因未达 `WT_A` 在本席位被第 1 层过滤（仅命中 `STR-V2-0012/S-0584` 与 `STR-V2-0012/S-0599`）**；③ **实盘转化须加总保证金/未保本封顶**。四阶段完整生命周期量化对位总表见 [`STRATEGY_LEGO_MATRIX.md` §0.2](STRATEGY_LEGO_MATRIX.md#L18-L27)。
- **`#25 ZC510_All_NonCR_Wait3R` 与 `#26 ZC510_All_NonCR_BigA2_Wait3R` 双挂 A/B 事前裁判节点与如实披露（2026-11-20 锁定）**：ZPJ 拍板选 A 后，`#25`（裸基线）与 `#26`（大周期顺大河关 `W2+` 补丁）于 `live_monitor/shadow_strategy_ledger.py` 同日上线并固定 `strategy_freeze_date = "2026-11-20"`（上线时刻截点 `2026-11-20T15:30+08:00`；此前回测/设计段截点 `2026-11-20T02:00+08:00`），配套严格因果 `X-CH3_Wait3R`（保留显式 `pb` 止损与 `ch["atr_eff"]`，严格 `2d` 收盘对齐，零前视、零 StepBE 提保本）。**裁判规则**：各自攒满 `>= 50` 笔 `2026-11-20` 冻结后新平仓交易（重点配对 `BigA2` 差异交易与共享 `K=1` 槽位净损益），比较扣 2t 净 R、最大回撤及差异边际，胜者保留或降参简化，期间严禁改动公式与阈值。**四条硬边界如实披露**：① **`5m..15m` 属 `2025-2026` 设计段（`Run 156 Val_Pre2025` 主窗覆盖 `30m..2d`，`15m` 仅稀疏验证）**；② **`#26 BigA2` 未在 `Val_Pre2025`（`Look_Count=1`）闭卷测试过，本影子席为其首次零污染严格前向样本外检验**；③ **`BigA2` 在全 9 周期仅改动 `2.9%`（`271/9,319`）原始信号，Wait3R 下被砍单自身微赚 `+3.26R (2t) / +8.40R (D-57)`，回测 `+53.30R` 增益来自大周期末期不占坑释放 `SharedK1` 槽位**；④ **`ZC510` 在外盘 `MT4-005`（`XAUUSD/OILUSD`）实证大亏 `-168.27R` 证伪，只准用于国内 `15` 品种 `KQ.i@*` 且实盘化须叠加组合总封顶**。

## 其他候选及结案去向

| 策略／零件 | 役别与版本依据 |
|---|---|
| X-M20 | 预备役，离场专账，Run 60/66/67。 |
| S 弧 E1/E5、E2、H-22～27 | Run 122 按冻结标准结案：E1/E5b 未过，E2 证据不足；E2 严选背景版后来单独入账。好 K 和危险 K 属触发／离场零件。 |
| 动态 S、C1/C2/C3、U1/U2/U3 | Run 116～121、124～127 研究版本；B1 与分层 U3 的已接入版本见上表，C1b 成本比及其他分支保留作研究对照。 |
| 固定小目标／危险 K 短段账户 | Run 122 短线网格暂放。当时未立项的短线方案与 Run 134 后来使用 H-30 编号的新方向分开追踪。 |
| D3r/D4、D5/D6、自然谷与次高谷 | Run 131～133 研究离场与入场变体；实际接入的两版以表中 Run 133 为准。 |
| H-30 Pool 1~3 & 跨池接力 | Run 134 探索 `Pool 1`；Run 135 修复 `Pool 1 v2`（`14/14 + S-0520` 拒绝）并扩至 `Pool 1~3`（`83.0%` 并集召回），已将 `NR-P1_B3B_LC6` 与 `NR-P3_Big_120m2d` 接入上表独立影子；融合候选项 `NR-P123_BigMid_StackOrHTF` 暂留研究对比。 |
| `PG10m_A2_Char1v2_R1` / **`P-G10m_Char1v2_R2`** / **`P-G10m_Char1v1_R2`** | `P-G10m_Char1v2_R2`（第 19 席）在 `10m` 设计段上对比基准为正（`+143.33% vs +125.82%`），但±20%三档均低于 `v1+R2`（`120.9/151.1/167.9` vs `118.5/143.3/150.2`）；而在 `30m` 独立 `Pre2025`（无撞车，`Look_Count=2`）上 `v2_R2`（`+64.1R, PF 1.23`）优于 `v1_R2`（`+46.0R, PF 1.17`）。现与第 22 席 **`P-G10m_Char1v1_R2`** 及第 13 席 `P-G10m_StepBE_W25` **三席各自满 30 笔 `11-18` 起新平仓后再裁判，期间不改公式**。 |
| **`NR-P1_B3B_X1d`** (`NR-P1_B3B_LC6_X1d`) | 第 20 席独立影子（Run 140 在 `NR-P1_B3B_LC6` 上加 `1.5R~3.0R` 盲区 `Char1` 收紧 2-bar 极值：`3m~10m LC6` `+164.93%/y, 2t +454.4R, 等15%DD +113.13%/y, PF 1.49`）；**属 `3m~10m` `LowCost6` 品种集中型**（Run 143 `Other9 -123.7R`），与原版 `NR-P1_B3B_LC6` 并列前向观察（`11-09` 前向目前因提早收紧略落后原版）。 |
| **`ZP-5m10m_Skip510`** (`ZP-5m10m_LC6_Skip510`) | 第 21 席独立影子（Run 140 在 `ZP-5m10m_LC6` 上仅滤 `(5,10) Char1`：`DD 26.4%->17.0%`, `PF 1.32->1.36`, `等15%DD +60.11%/y`）；**属 `5m~10m` `LowCost6` 品种集中型**（Run 143 `Other9 2t -16.7R`），但在 `15m+30m LC6 Pre2025` 仍获 `+60.6R / DD 4.6% / PF 1.73`，与原版 `ZP-5m10m_LC6` 并列前向观察。 |
| **`WTA-E0_ZC3T_Slope`** / **`WTA-Onset_ZC3T_Slope`** | 第 23 席（主推：`4,468` 笔 `+46.72%/y (+918.6R), DD 23.5%, 等15% +29.77%, PF 1.34, Pre25 +30.2% [z=+3.20]`）与第 24 席（起爆 A/B：`4,789` 笔 `+50.74%/y (+1,000.2R), DD 28.9%, 等15% +26.34%, PF 1.35, Pre25 +30.8%`），见 [Run 152](../e08_backtest/runs/2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore/report.md)。双席共用零经验常数 `ZC_3Tier_Slope` 替换 `11` 常数原型 `OldMagicDL`（所拦 `671` 笔扣 2t `-0.0115R`）；同期证伪 `CharA1b`（`+38.69%`）、误拦健康 `MA3` 深蹲（丢 `268` 笔 `+0.2078R`）与 `Spring3T`（`DD 40.1%`）。自 `2026-11-18` 起各攒满 `>= 50` 笔新平仓配对裁判（Pre25 覆盖 `15m~240m`，`S-0585` 被第 1 层 `WT_A` 过滤，实盘须加总保证金/未保本封顶）。 |
| **`ZC510_All_NonCR_Wait3R`** / **`ZC510_All_NonCR_BigA2_Wait3R`** | 第 25 席（基线：`Run 156 Val Core6 8.91y` `+348.0R (+0.1689R), DD 26.38%, PF 1.23` [`PASS_ACCOUNT_ONLY`]；`Run 158 Des All9TF 1.88y` `2,341` 笔 `D-57 +144.99%/y (+545.13R)`, `2t +133.42%/y (+501.64R)`, `DD 31.11%, Eq15 64.32%/73.53%, PF 1.28, Δ+0.1266R`）与第 26 席（加 `BigA2`：`Run 158 Des All9TF 1.88y` `2,360` 笔 `D-57 +159.44%/y (+599.47R)`, `2t +147.60%/y (+554.94R)`, `DD 33.85%, Eq15 65.41%/74.43%, PF 1.31, z=+2.38 [20/20], 9/9` 周期胜随机, 肥尾留存 `99.3%`），见 [Run 156](../e08_backtest/runs/2026-11-19_156_ZC510_All_NonCR冻结闭卷Val_Pre2025跨期验证与止损波次时钟对照_antigravity/report.md) 与 [Run 158](../e08_backtest/runs/2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity/report.md)。双席共用零常数 `(5,10)` 曲率状态机与严格因果 `X-CH3_Wait3R`（自 `2026-11-20` 起各满 `>= 50` 笔新平仓配对裁判；`BigA2` 尚未经 `Val_Pre2025` 验证、`MT4-005` 已证伪禁用于外盘）。 |

入场细分、风险与离场配方见[积木矩阵](STRATEGY_LEGO_MATRIX.md)。研究变体逐项见各 run 报告。H-08、风险预算、轨迹识别等早期候选及退役清单保留在下方。

## 历史快照（11 月 12 日，以下状态与门槛仅作当时记录）

### 历史策略名册：现役 / 预备役 / 退役（Claude 2026-11-12 整理，ZPJ 提的三分法）

> 只读整理，没跑任何东西。来源：`RUN_REGISTRY.md`、`strategy-research-v2/MR-模型复盘/hypotheses.json`、`knowledge/DECISIONS.md`（D-56、D-58、D-60）、`knowledge/FINDINGS.md`、`live_monitor/`。
> 每个策略拆成哪些零件见 `knowledge/STRATEGY_COMPONENTS.md`。
> 升降级规则：**预备役 → 现役** 要过 AGENTS 的进组合门槛（扣 2 tick、≥ 30 笔、明显好过同环境随机 z ≥ 2，加进组合后收益 / 回撤变好）；最终裁判是前向影子账本。**现役 → 退役**：前向账本攒够笔数后明显变差，或被更简单的版本取代。

## 一、现役（在实盘前向或主组合影子账本里记账）

| 名字 | 是什么 | 来源 / 证据 |
|---|---|---|
| **Run 48** | 两周期：大周期背景 + 小周期回踩入场，5 对周期；实盘前向，11-09 起攒 100 笔 | Run 48 → 复验 54；`MAINLINE_INDEX.md` |
| **P-G120** | 120m 单周期三档齿轮 | H-09；Run 56 → 复验 57 → 组合 64/65 → 66/67 |
| **P-H05** | 深扇区子策略（Run 48 Min3 放宽到 1.75 < d ≤ 2.50） | H-05；Run 62/64 → 65 |
| **组合层** | 主 = 以上三个 × X-CH3 离场 × 未保本封顶 7；对照 = 同三个 × X-0 | D-56；Run 66 → 复验 67 |
| 共用零件 | 逆大河剔除、小周期止损 ≥ 14 tick、K = 1 | H-02、Run 49~51（已并入 48） |

## 二、预备役

### 2A. 已在影子账本观察（单独记账，不进组合）
| 名字 | 是什么 | 为什么还没进 |
|---|---|---|
| **P-DRL** | 1d / 2d 齿轮触发 → 5 根内到 60 / 30 / 15m 找齿轮 | 1335 笔 +161.7R，但同一窗口里随机入场中位数已有 +100.4R，小周期触发只比随机好 z 1.81（< 2）；盲测 3 品种 −0.78R（F 里 `STEP1_WEAK`） |
| **P-G10m** | 10m 单周期齿轮，止损 ≥ 14 tick | H-14 部分支持；Run 69 → 复验 71：同宽度随机 z 2.81，但 sc / lc / IM 三个品种占利润 106%，lh / ao / br 合计 −27R |
| **X-M20** 离场 | MA20 离场 | 在封顶组合里不过（D-56 踢出组合），单独账照旧跑 |

### 2B. 有过正面结果、还没进影子账本
| 名字 | 是什么 | 现状 |
|---|---|---|
| **三层风险预算 / +3R 锁利**（Run 51 的 S2d、S7） | 单品种 ≤ 1R / 同板块 ≤ 2R / 全账户 ≤ 5R；小周期 0.35R 探路、大周期 0.65R；+3R 后锁 +1.2R | 已写进 Run 48 的 `--recheck`，等 1 / 3 / 6 个月后和现役对比 |
| **H-08 微观 MA20/35 反排拦截**（Run 62 E-H08） | 小周期 MA20/35 反向排列且两线坚决逆行时不进场 | 方向全正（账户 +27.1R、回撤 45.1→42.2R，样本外两段也正），但受影响 95 笔逐笔配对 z 1.22，没过 2；台账留作提示标签观察 |
| **宽止损离场**（Run 60 第一批 8 条离场之一） | 止损放宽的离场版本（细节见 Run 60 report / Run 61） | Run 61 复验：收益是真的，只差回撤那一条 |

### 2C. 研究中（还没到能测钱的阶段，D-59 期间不回测）
| 名字 | 是什么 | 现状 |
|---|---|---|
| **S trend 形状识别器 Run 93**（H-18 一系） | 一对均线：拉开 → 快线回调收口 → 慢线上弯 → 入场 | 看图第 7 轮形态符合 65.6%；认得偏少（p 11 / sh 10 对 ZPJ 画的 53 / 22）；Run 87~93 待复验。D-60 里它是入场层候选 |
| **S trend 结构 L4**（Run 89） | 统一两阶段：间距先扩后收、慢线顺势 | 正例 78.9% 对齿轮 75.4%、随机 44.8%；待复验 |
| **托底 / 扇形背景 + 接力加仓**（D-60） | 背景打分定仓位，扇形一档档传下去就加仓 | 刚定方向；ZPJ 让 antigravity 研究 fans |
| **短段账户**（D-58） | 单周期 S + 快离场 | Run 80：3m~15m 整体为负，只有锡 / 碳酸锂 / 原油为正、且靠少数大单；等 S 形状认准再测 |
| **整段轨迹相似度 H-17**（Run 76） | | 识别没过关；"趋势背景下后续更好"这一条待复验 |
| **好 K 形状 H-19 / H-20 / H-21**（Run 95 等） | 顺势背景里的单根 / 多根好 K | 描述性诊断，未测钱 |
| **好 K / 危险 K 识别器 H-22 / H-23 / H-24**（Run 97~99） | 单根入场 K、多根入场 K 组、加速段首根逆向危险 K | 看图 2 轮已冻结 `v2.2`（`d35d7df6fd17`），无未来数据，未测钱 |
| **慢档载体对 S-trend 与两阶段状态机 H-25 / H-26 / H-27**（Run 100~102） | `(5,10)~(50,60)` 载体梯子 + 载体簇下沿止损 + 趋势内第 $k$ 次回踩降档快进快出 | 识别与计数自检中，未测钱 |
| **`F3_DuckHead_v3_5_10_20_35`（Run 170 · `MA5-10-20-35` 老鸭头四段式纯 SMA 零魔数算子，取代 `Run 169 F3_PureSMA_v2`）** | 全周期通用 100% 纯 `SMA` 零魔数（仅自然小数 `{0.0,1.0,2.0,3.0}`）老鸭头四段式算子 `M1_DuckHead4Stage_SMA`（在 `Run 169` 基础上新增：① 阶段 `1-1/1-2` 未满 `1.0 ATR` 微涟漪回调贴线重拐重置 `t0`、`1.0<=pk_g_atr<=3.0` [`f<=35`]；② 阶段 `2` 老鸭头鼻孔定律 `min(g_{u2,f})<=0` 剥离非常浅回调另研；③ 多 MA 顺势背景与反圆弧底 `if g_ms(t_pk)<=0 and not is_bent_s: continue` 且 `2*neg_gms_s2<=s2_len`；④ 中线全波稳速且阶段 `2->3` 微加速 `vm(j)>min_vm_pull` + 快线/超快线 `vf(j)<=0 => 2*vu2(j)>=vm(j)` + 慢线同步加速；止损极值外 `1t`） | 冻结时间待定（来源 `Run 170` `sha12=516dec31bb8d`，`D-59` 零盈亏第 1 阶认形，主跑全 P0 `0` 差）；`9/9` 核心老鸭头（含 `S-0060/S-0641` 与新增 `S-0393`）+ `5/5` 跨刻度/跨周期同源（`(5,10,20) 2/2`、`(35,50,60) S-0639`、`1d (60,120,168) S-0604`、`8d (10,20,35) S-0648`）共 `14/14` 全中；Run 169 `20` 卡保留 `5/5` 老鸭头 `good` / **`0/13 not_good`**，Run 166 `20` 卡保留 `5/5` 老鸭头 `good` / **`0/11 not_good`**（两轮 `24` 张坏卡 `0` 误放）；样本外盲审纯度 `90.9%`；`Design` `1,668` 次（`0.1357%/side`）；第 3 轮 `20` 卡队列 [`run170_f3_duckhead_ma102035_r3.json`](../strategy-research-v2/MR-模型复盘/research_queues/run170_f3_duckhead_ma102035_r3.json) 待 ZPJ 审阅 |
| **`M1_Spoon_v1.1` / `cand_ma_spoon_v1_1`（`Run 168` 进化版 · `H-32` 急跌/急涨快线勺子减速离场 & 防追单“一体两用”）** | **役别：预备役日常监控观察轨（`D-73` Incubator，`START_DATE=2026-11-21`，`EXIT_SCHEME=X-CH3_StepBE`）** · 周期 `5m~2d`（`15` 品种）· 源码 [`cand_ma_spoon_v1_1.py`](../live_monitor/incubator/strategies/cand_ma_spoon_v1_1.py)（`code_sha12=223444d7a888`）。在 `Run 168 v1.0` 基础上吸收第 1 轮复审两项定律升级（替代原 `Run 168 v1.0` 候选）：① `ΔM_5` 自交叉点净位移 $\ge 3.0\,\text{ATR}$；② 连续 2 根双线张口收拢 $S_j<S_{j-1}<S_{j-2}$。观察轨采用**反向验真锚定**（空头勺底发 `side=+1` 止损于前低外 `1t`，多头勺顶发 `side=-1` 止损于前高外 `1t`）用于追踪事后反抽/续跌真走势 | 观察中（来源 `Run 168` + `11-21` 复审 `19/23 = 82.6% good`、`#10/#15/#20` `0/3 not_good`；单测 `10/10 OK`；`--once` 产出 `2,196` 条信号 [`signals_index.json`](../live_monitor/state/incubator/signals_index.json)，含 `1` 笔前向 `open`），待积累前向并结合三桶复盘后再进 `D-72` 第 3 阶配对回测 |
| **`cand_duckhead_f3_v4_10_20_35`（`F3_Clean` 首波老鸭头主力轨 · `Run 171 / Run 173`）** | **役别：预备役入场轨（`D-73` Incubator，`START_DATE=2026-11-22`，`EXIT_SCHEME=X-CH3_Wait3R`）** · 周期 `5m~2d`（`15` 品种）· 源码 [`cand_duckhead_f3_v4_10_20_35.py`](../live_monitor/incubator/strategies/cand_duckhead_f3_v4_10_20_35.py)（共享 [`_duckhead_core.py`](../live_monitor/incubator/strategies/_duckhead_core.py)）。`F3_DuckHead_v4` + 反走老律 `g_ms < pk_g`，统一回调极值外 `1t` 止损（`>=8t`），零 EMA / 零魔数 / 严格因果 | 观察中（来源 `Run 171 / 173`：`17/17` 金标、`0/37` 坏卡；`Focus Wait3R` `974` 笔 `2t +117.99R/+0.1211R, DD 36.30R, z=+1.98`, 2025/2026 双正；`--once` 产出 `182` 条信号） |
| **`cand_duckhead_f4_trend_10_20_35`（`F4v2_Clean` 二波趋势中继轨 · `Run 173`）** | **役别：预备役入场轨（`D-73` Incubator，`START_DATE=2026-11-22`，`EXIT_SCHEME=X-CH3_StepBE`）** · 周期 `5m~2d`（`15` 品种）· 源码 [`cand_duckhead_f4_trend_10_20_35.py`](../live_monitor/incubator/strategies/cand_duckhead_f4_trend_10_20_35.py)。`F4_v2` 因果同 `t_pk` 首根去重 + `min_hist=n_s+2` + 去过严 `mean(vS_s2)` + 三物理律（`g_ms<pk_g`、`min_vf<=0`、`MA5<=MA10`），止损回调极值外 `1t`（`>=8t`） | 观察中（来源 `Run 173`：坏卡漏放从 `8/37` 压降至 `2/37 (5.4%)`；`Focus StepBE` `2927` 笔 `2t +414.67R/+0.1417R, DD 56.47R, 20/20`, 2025/2026 双强正；`--once` 产出 `559` 条信号） |
| **`cand_duckhead_f4_shl_10_20_35`（`F4v2_Shl` 高架浅回调独立轨 · `Run 172 / Run 173`）** | **役别：预备役入场轨（`D-73` Incubator，`START_DATE=2026-11-22`，`EXIT_SCHEME=X-CH3_StepBE`）** · 周期 `5m~2d`（`15` 品种）· 源码 [`cand_duckhead_f4_shl_10_20_35.py`](../live_monitor/incubator/strategies/cand_duckhead_f4_shl_10_20_35.py)。`F4_v2` 高架浅回调分支（`0 < retrace < 1/3`，严格互斥标准支）+ 因果同 `t_pk` 首根去重 + `min_hist=n_s+2` | 观察中（来源 `Run 172 / 173`：`0/37` 坏卡；`Focus StepBE` `257` 笔 `2t +66.79R/+0.2599R, DD 14.81R, z=+2.14, 20/20`, 2025/2026 双强正；`--once` 产出 `55` 条信号） |
| **`cand_duckhead_e1_consensus_10_20_35`（`E1` 因果强共振精选轨 · `Run 172 / Run 173`）** | **役别：预备役入场轨（`D-73` Incubator，`START_DATE=2026-11-22`，`EXIT_SCHEME=X-CH3_Wait3R`）** · 周期 `5m~2d`（`15` 品种）· 源码 [`cand_duckhead_e1_consensus_10_20_35.py`](../live_monitor/incubator/strategies/cand_duckhead_e1_consensus_10_20_35.py)。`F3_Clean` 触发根在 `[-2..0]` 获 `F4_v2` 强慢线确认（保留 `mean(vS_s2) > mean(vS_s1)`） | 观察中（来源 `Run 172 / 173`：`0/37` 坏卡；Run 172 因果共振 `Wait3R` `337` 笔 `2t +92.39R/+0.2741R, DD 20.71R, z=+2.08`；`--once` 产出 `69` 条信号） |
| **`cand_duckhead_f3_5_10_20_macro`（`F3_Clean` 微刻度大周期轨 · `Run 173`）** | **役别：预备役入场轨（`D-73` Incubator，`START_DATE=2026-11-22`，`EXIT_SCHEME=X-CH3_StepBE`）** · 周期仅限 **`240m / 1d / 2d`**（避开 `5m~120m` 负期望区）· 源码 [`cand_duckhead_f3_5_10_20_macro.py`](../live_monitor/incubator/strategies/cand_duckhead_f3_5_10_20_macro.py)。`F3_Clean` 切换 `triad=(5,10,20)` | 观察中（来源 `Run 173`：`S-0607/S-0585/S-0613/S-0005` `4/4 J==0`；`Macro StepBE` `48` 笔 `2t +24.41R/+0.5085R, DD 12.26R`, 2025/2026 双正；`--once` 产出 `51` 条信号） |
| **`cand_goodk_single_k1_v1` / `cand_goodk_fractal_v1` / `cand_goodk_consec_v2` / `cand_goodk_trend_v1`（`STR-V2-0010` 好 K 四轨日常行情识别器 · Codex 审查修复版）** | **役别：预备役日常行情识别观察轨（`D-73` Incubator，`START_DATE=2026-11-22`，`EXIT_SCHEME=PATTERN_BOX`，图上以 K 线形态框呈现，不画贯穿虚线，暂不作为实盘开平仓依据）** · 周期 `5m~2d`（`15` 品种）· 共享核心 [`_goodk_core.py`](../live_monitor/incubator/strategies/_goodk_core.py) 及 4 个插件（[`cand_goodk_single_k1_v1.py`](../live_monitor/incubator/strategies/cand_goodk_single_k1_v1.py)、[`cand_goodk_fractal_v1.py`](../live_monitor/incubator/strategies/cand_goodk_fractal_v1.py)、[`cand_goodk_consec_v2.py`](../live_monitor/incubator/strategies/cand_goodk_consec_v2.py)、[`cand_goodk_trend_v1.py`](../live_monitor/incubator/strategies/cand_goodk_trend_v1.py)）。吸收 Codex 三大算子（箱体收盘锁定率 $P_{\text{dir}}$、`let_ma_拐头` 零延迟充要条件 $d(C_{t-1}-C_{t-1-N})\le 0 \land d(C_t-C_{t-N})>0$、`S-0341` 逆势大 K 滞后否决），修复 `gap_before="0"` 字符串转布尔致 `ATR/MA` 全 `NaN` 漏洞，并将 `顶底连K` 重构为“逆势探极值+顺势强反包/连拔（v2）”叠加 `MA(3,5,10,20,35,60)` 穿越/拐头交互门控 | 观察中（`200` 例 `STR-V2-0010` 有效样本 4 轨并集 `J==0` 召回 **`182/200 (91.0%)`**、`±1` **`193/200 (96.5%)`**，其中 `顶底连k` 从原版 `0/21` 提升至 **`20/21 (95.2%)`**；P0 因果截断与多空镜像全 `0` 差） |
| **`AP1_KinematicAntiParallel`（`Run 187` · `MA(5/10/20 ∪ 10/20/35)` 反平行 `S1/S2`+四类大背景+非高潮载体流畅 S 弯，升级并替代 `Run 186 M1`）** | **役别：研究中（`D-59` 零盈亏纯认形，尚未测钱 / 无仓位 / `R=None`）** · 周期 `5m~8d`（全 15 国内 + 3 MT4，重点 `5m~1d`）· 源码 [`anti_parallel_scurve_lego.py`](../e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore/anti_parallel_scurve_lego.py)（`sha12=823f4381bcbd`，调用 [`macro_4regime_scurve_lego.py`](../e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore/macro_4regime_scurve_lego.py) `M1`）。在 `M1` 上仅用 `_exact_ma_diff` 与固定 `atr[j]` 叠加 `5` 条反平行规律：① `S1>=8 ∧ s1_pk_pos>=0.78` 禁尾峰爬坡；② 非 `Macro8d` 且 `S1>=8` 要求 `mean_dg_s1>=0.120`（`B4` 再要求 `max_dg_s1>=0.200`）；③ 正槽 `vr>0.10` 双拦 / `vr>0.0` `B4` 拦且 `vfn<0.55`；④ 谷前滑行 `sum(vf_pre_s2>0.22*vf_pk)<4`；⑤ `MA(5,10)` 且 `s2<=2` 须 `vfn>=0.20 ∧ vm_s2[-1]>vm_s2[0]` | 冻结时间待定（来源 [`Run 187`](../e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore/report.md)，P0 截断/镜像/多模式一致全 `0` 差、`core_v1 17/17 OK`）；`Gold6 @0 6/6`、`All12 @0 12/12`、`MA10/20 14/14`、点名 `11` 救回集 **`11/11`**（含 `STR-V2-0012/S-0668` `8d`）；`r5` `12` 已标卡 `good=6/6, bad=0/6`（忽略 `8` 未标）；`14` 队列 `47` 坏卡 **`0/47`** 零漏放（vs `AP2 1/11` 点名误杀、`AP3 7/11` 点名误杀），`good` 保 `35/65`；`40` 序列 `B4` 较 `M1` 降噪 `23.35%`（`257 -> 197`），全库 `144` 序列降噪至 `B4=2,726 / B5=2,248`；第 6 轮 20 卡队列 [`anti_parallel_macro_scurve_r6.json`](../strategy-research-v2/MR-模型复盘/research_queues/anti_parallel_macro_scurve_r6.json) 待 ZPJ 复核 |
| **`M1_4RegimeMacroCarrier`（`Run 186`，已由 `Run 187 AP1` 替代）** | 仅留作 `Run 187` 对比基线（第 5 轮 12 已标 `6 good / 6 not_good` 后于 `Run 187` 升级修复 6 张 `not_good`）；源码 [`macro_4regime_scurve_lego.py`](../e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore/macro_4regime_scurve_lego.py)（`sha12=f017d27bea2f`） | 已被 `AP1_KinematicAntiParallel` 替代 |
| **双轨 S 弯引擎 `v2`（`Run 196`, [`scurve_dual_track_engine_v2.py`](../e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py)）** | **役别：S 弯 1 号研究底座（`D-77` 只读锁定）+ `D-73` 预备役看板观察轨（`START_DATE=2026-11-24`, `min_stop_ticks=8.0` · 不改实盘及 26 席正式影子）** · 模块入口 [`v2_dual_track_engine.py`](../quant_lib/entries/s_curve/v2_dual_track_engine.py) + [`v2_core.py`](../quant_lib/entries/s_curve/v2_core.py) + 样本池 [`quant_lib/.../samples_pool.json`](../quant_lib/entries/s_curve/samples_pool.json)（母本 [`scurve_samples_pool.json`](../strategy-research-v2/MR-模型复盘/scurve_samples_pool.json)）· 4 条独立预备役插件：`cand_scurve_v2_t1_5_10_20`（`StepBE`, `--once` `229` 信号）、`cand_scurve_v2_t2_5_10_20`（`Wait3R`, `237` 信号）、`cand_scurve_v2_t1_10_20_35`（`Wait3R`, `112` 信号）、`cand_scurve_v2_t2_10_20_35`（`Wait3R`, `168` 信号） | `Val_Look=0`；P0 与 `Run 195 Cont_NoMaxGap` 全 `60` 单元 `0` 差；国内 `5/10/20 Track1 +417.75R / 10/20/35 Combo +276.07R`；外盘 `MT4 H3+C1` 金油 `5/10/20 SharedK1 +36.82R`（`10/20/35` 外盘未通过，`MT4-009` 裁定不替为 `V2.1 Slim`）；`test_cand_scurve_v2` `4/4` 过，已并入 `signals_index.json`（`15` 策略 `21,098` 信号） |
| **`CD2-Spiral / CS-Energy / LogScale-Field` v1（`Run 197`, [`nextgen_scurve_formulations.py`](../e08_backtest/runs/2026-11-24_197_pure_ohlc_3formulations_scurve_ag_explore/nextgen_scurve_formulations.py)）** | **役别：研究中（整体不替代 `V2`；`Omega` 淘汰、`Pi` 与 `LogScale` 留作正交线索）** · `Design_2025_2026`（`5/10/20`, `10/20/35`, `3..89` 多尺度）· 第一性原理纯 OHLC 算子首版（零自然时间参数、未调参） | `Val_Look=0`；P0 全过；单笔均值 `+0.02~+0.08R` 不及 `V2`；`Omega` 单调性证伪（`rho<0`）；`Pi` 引出 `Run 198` |
| **`V2 5/10/20` 剔除一阶空波 `W1<=0` 消融（`Run 198`, [`w1_pi0_ablation_engine.py`](../e08_backtest/runs/2026-11-24_198_v2_fast5_w1_pi0_ablation_ag_explore/w1_pi0_ablation_engine.py)）** | **役别：已否决全局引入（`KEEP_BASE 0/20`, `#62a` 归档；仅留 `5/10/20 Track2_b5` 局部观察线索）** · `Design_2025_2026` `5/10/20` 主 + `10/20/35` 对照 · 检验 `W1_Close>0` / `W1_HighLow>0` / `Pi>=1` | `Val_Look=0`；`W1_Close` 击穿 `Gold6`（丢 `S-0622`）/`All12`（丢 `S-0476`），在 `Track1_B4_5` 净亏 `-9.11R`（`SharedK1 -58.12R`）、`10/20/35` 全负；仅 `Track2_b5_5 Focus` 滤掉 `-30.34R` 净增 `+29.30R`（`Combo_T2Only +27.08R`, `240m -18.65R`） |
| **`Track2` `w1_or_accel` 与 `CD2/LogScale` 分阶提纯 `L0->L4`（`Run 199`, [`cd2_purified_scurve.py`](../e08_backtest/runs/2026-11-24_199_track2_diag_and_cd2_purification_ag_explore/cd2_purified_scurve.py)）** | **役别：均未准入（Part A 离群假象驳回、Part B `0/15` 停研 `SMA` 式移植）** · `Design_2025_2026` `15×9`（`Run 196` 保持未确认底座） | `Val_Look=0`；P0/`Run 196`/`Run 197 L0` 全 `0` 差；`w1_or_accel` 仅砍 `6` 笔且 `+23.93R` 全由 `GFEX.lc 5m j=1515` 单笔 `-30.78R` 隔夜跳空贡献（余 `5` 笔 `+4.12R`）；`CD2 L1/L3` 把 `MidSlow` 由 `+491.13R` 击伤至 `-50.18R` / `L3_fast -60.71R` |
| **`5/10/20 Track1_B4` 结构减冗消融（`Run 200`, [`debloat_track1_engine.py`](../e08_backtest/runs/2026-11-24_200_fast5_track1_b4_debloat_pruning_ag_explore/debloat_track1_engine.py)）** | **役别：诊断解剖 (`DIAGNOSTIC_ONLY 0/3` · `Run 196` 仍保持暂不确认底座)** · `Design_2025_2026` `15×9` (`5/10/20` 主 + `10/20/35` 对照) · 5 组 `LOBO` 剥离 + 3 档 `MinCore`（`651->155~177 LOC`, `79->26~32` 独参） | `Val_Look=0, MT4_Look=0`；P0 与 `Run 196 60/60` `0` 差；查明 `NoAll12Dup` 纯冗余（`-0.52R`）、`NoMPolyPit`（删二次 `polyfit` 与 `v_pit` 循环）反超 `Base`（`+423.10R, DD 35.94R, Eq15 +93.73%, Combo ShK1 +24.02R`）、`NoUnwinM (-14.04R)` 与 `OeqKappa (Combo -28.74R)` 为真承重；极简核 `Core_4LawsCouplTurn`（`-72.8% LOC / -59.5% 独参`）`5/10/20` 达 `+442.88R / StepBE +419.55R / All9 +491.34R / SharedK1 +354.66R`（仅 `Avg2t +0.3256 < 0.4000R` 未过 `C3` 且 `10/20/35` 机制反向） |
| **双轨 S 弯 `v2.1 Slim`（`Run 201` 冻结 / `MT4-009` 证伪回退 `V2`, [`scurve_dual_track_engine_v2_1_slim.py`](../e08_backtest/runs/2026-11-24_201_v2_1_slim_nodup_nopoly_freeze_ag_explore/scurve_dual_track_engine_v2_1_slim.py)）** | **役别：已跨市场证伪淘汰（`FAIL_OVERFIT_REVERT_TO_V2` · 禁用 `NoMPolyPit` 替代 `V2`；两版均仍未接 `live_monitor/`）** · 国内 `Design_2025_2026` + MT4 `H3+C1` (`Look_Count=9`, `H1/H2/C2~C5=0`) · 从 `Run 196 V2` 仅删 `NoAll12Dup + NoMPolyPit` + 死 `AP1`（`1632->1436` 行，独参 `80->63`），零改参 | `Val_Look=0`；P0 与 `Track2_b5` 全 `0` 差、独立 `self` 子代理复验 `PASS`；国内 `5/10/20 Track1 +4.83R / SharedK1 +13.80R / Combo +24.55R`，但在 MT4 `H3+C1` 主标尺 `Track1_B4_5_U2_StepBE` 跌至 **`+22.51R Indep (-11.96R) / +23.10R SharedK1 (-13.72R)`**（`DD 7.61%->12.16%`，新增 `21` 笔中 `14` 笔止损于 `2024 H2`，过 `2/5` 准入，仅副产物 `10/20/35 Wait3R` 在金油升 `+36.49R`） |
| **账户状态风险缩放（J Law 参考）** | 组合层：基准 `1R = 账户净值 0.3%`（上限 `0.5%`）；近期胜率低 / 净值回撤超阈值时单笔风险减半至 `0.15%` | 只登记未测；按宪法属择时缩放，测时必须先打败“固定 1R 不缩放” |

## 三、退役（测过不过，或被取代；代码和结论留着当证据）

| 名字 | 结论 |
|---|---|
| Run 01~46 的老引擎（P 指数、双引擎、审美打分器、多周期穿透等） | core_v1 之前，被 Run 48 取代 |
| H-01 MA20 减速过滤 / 早退 | 不过 |
| H-03 止损后 12 根内二次入场 | 不过 |
| H-04、H-07 二仓缩口 / 反穿提前离场 | 不过 |
| H-06 大开口透支拦截、H-11、H-12（Run 62 第二批） | 都不过（Run 63 复验成立） |
| H-10 降一级高潮乖离止盈 | 不过 |
| H-13 小周期 A 批（离场往下钻） | 全部不过（Run 70 复验） |
| H-15、H-16 打分识别 S | 不过 |
| Run 55 缩口离场 | 不过（未复验） |
| Run 81 鼓包 + 影响力 K 入场 | 不比齿轮好，也不比顺势随机好 |
| Run 82 ZPJ 看图的 7 条"不会做"理由 | 分不出好坏 |
| 快离场 MA3 反穿 MA5（挂在大趋势单上） | 每个周期都不如吊灯（Run 80 / 81） |
| `F3_Onset_10_20_35`（Run 165 · `EMA` 速度/加速度混合版） | 第 1 轮盲审 12 卡仅 `5/12 good`（单根大 K 代数必触发 `EMA` 二阶递推正序造成 7 张假阳），已被 `Run 166` 100% 纯 `SMA` 零魔数版本 `F3_PureSMA_10_20_35` 取代 |

## 台账对齐（2026-11-12，ZPJ："你改"）
- `hypotheses.json` 已改：H-02 → `merged`（逆大河硬剔除 11-09 起就在实盘配置里）；H-05、H-09 → `validated`（过了门槛、在主组合影子账本里，没进实盘配置）。每条加了 `status_notes` 写明原因，原 `conclusion` 没动。
- H-08 没改：它不是"判不过"，是方向为正但 z 1.22 没到 2，台账本来就写着"留作提示标签观察"，放在预备役 2B。
- H-17、H-18 的 `tested_pending_review` 不在研究台允许的四种状态里，`research-ui/tests/test_model_review.py` 因此有 1 个老失败（不是这次改出来的）。
