# Run 119 · Claude 独立复验 antigravity Run 118（Part 1 & Part 2）

> 只读导入 Run 118 原始模块（`run118_unified_same_denom.py` `f187ea525490`、`run118_part2_r1_r4_ablation.py` `c94cc808d8bf`），未改任何原文件。`Val_Pre2025` 严格锁死（沿用 Run 118 设计段分界，跳过 252,416 次 bar 检查，`Val_Look_Count = 0`）。
> 下文所有数字均来自 `results_run119_market.json`、`results_run119_samples.json`、`results_run119_trunc.json`、`results_run118.json`；脚本生成的 6 张完整数据表（`tables_run119.md`）附于文末。

## 结论（先说结果）

1. **代码可复现性与因果性 PASS**：Part 1 原脚本重跑除耗时外与原 JSON **逐字节一致（`True`）**；Part 2 独立复跑与原结果 **`72 / 72` 格完全一致**。截断测试显示 `gate_unified` + `gate_layer` **`0 / 44,280` 处差异**、`R1..R5` 标志 **`0 / 2,672` 处差异**，未发现未来函数偷看。
2. **Part 1 `DX_PureNoClock_XCH3` 跑赢 `X0_Clock48_XCH3` 成立，但存在资金占用/周转代价**：在固定同一批入场（`X0` 槽位）下，仅删除 48 根超时强平使全部 8 组对比均取得正差值（`+0.0123R ~ +0.0200R`, `z = +1.25 ~ +2.57`），剔除 `end_horizon` 截断单后仍成立（`+0.0133R ~ +0.0187R`, `z = +1.73 ~ +2.40`）。但它实际只改变了 `8.0%`（Design）/ `14.4%`（SmallTF）的超时单，却把平均持仓拉长了 **+37%**（Design `22.9 -> 31.3` 根）至 **+67%**（SmallTF `27.6 -> 46.2` 根）；**每 100 根持仓收益（`R/100 bars`）在 Design 段反降（`+0.3658 -> +0.3211`），在 `SmallTF Held12` 也从 `+0.1264` 降至 `+0.1112`**，导致 `K=1` 槽位再入场笔数减少（`U2` Design `8,575 -> 7,239`，SmallTF `16,064 -> 12,379`）。
3. **12 个正样本与实盘回测仍存在 1 项口径不一致（小周期 `>= 12 tick` 过滤）**：`verify_12_samples_unified` 与 `verify_12_samples_layers` 均漏掉了 15 品种回测强制执行的 `if is_small and stop_dist / tick < 12.0: continue`。补齐该过滤后：
   - **`U3_TightStop_PulseTrack` 从 `10/12` 跌至 `7/12`**，3 个小周期样本（`STR-V2-0012/S-0468` `3.7t`、`S-0467` `8.9t`、`S-0350` `6.7t`）全部被实盘规则过滤；F-52 所谓“`U3` 命中 10/12 且 10/10 全盈利”包含了 3 笔回测中根本不会成交的单。
   - **Part 2 `L1 ~ L4` 实盘命中 `10/12`（非 `11/12`），`L5` 命中 `9/12`（非 `10/12`）**，因 `STR-V2-0012/S-0366`（5m）在 `off=0` 仅 `4.3 tick`，顺延到 `off=+3`（`14.4t / 4.02 ATR`）时无 `M6` 好 K 且 `g_pk < 1.00`，被 `R1` 拒掉。
   - 另需纠正归因：`STR-V2-0012/S-0339`（`CZCE.SH 4d`）未命中是因为 `er15 = 0.106 < 0.16` 且 `5/10` 死叉，既非“63 根暖机不足”（原始有效 K 为 72 根、已填充至 102 根），也非“5 tick 窄止损”（5 tick 窄止损是 `S-0366` 的 `4.3 tick`）。
4. **Part 2 `trim1_2t_u` 转正与 `z >= 2.0` 在“真未接触 6 品种（`TrueUnseen6`）”及“同载体环境随机（`RS_match`）”下均不成立**：
   - `RS_base` 把大背景动量漂移算成了 S 弧择时优势；`RS_env` 硬编码 `MA20/MA35` 而忽略了实际触发载体 `fp` 和 `R2`。换用匹配实际载体的 `RS_match`（或看 `RS_env`）后，**`SmallTF` 与 `Design` 没有任何层级达到 `z >= 2.0`**（`SmallTF All15 DX_PureNoClock`：`L4` `z_base = +2.10`，但 `z_env = +1.42`、`z_match = +1.30`；`L5` `z_base = +2.14`，但 `z_env = +1.40`、`z_match = +1.23`）。
   - Run 118 的 `PureUnseen_9`（`All15 - SCRATCH_6`）仍混有 3 个样本所在品种（`SHFE.br, SHFE.ni, DCE.lh`）。剥离全部 9 个样本品种后，在 **真正未接触的 6 个品种（`TrueUnseen6` = `CZCE.OI, DCE.jm, SHFE.ao, SHFE.ru, SHFE.sn, SHFE.sp`）** 上：
     - **`Design_30m_4d` (`DX_PureNoClock`) 从 `L0` 到 `L5` 单调恶化（`+0.0712R -> +0.0389R -> +0.0201R -> -0.0095R -> +0.0090R -> -0.0013R`）**，Run 118 自己的 `PureUnseen_9` 同样单调下降（`+0.0754R -> +0.0165R`）。
     - **去最肥 1% 后均值（`trim1_2t_u`）在 `PureUnseen_9` 与 `TrueUnseen6` 的 `L0..L5` 全部 24 个格子里（`Design` 与 `SmallTF` 均）无一例外为负（`-0.0162R ~ -0.1197R`）**；`All15` 的 `trim1_2t_u > 0` 完全由 9 个样本品种（`SampleSym9`）贡献。
   - **按周期事后挑层存在明确过拟合**：`D-64` 第 5 条采纳“日内 `3m~30m` 用 `L4/L5`、大周期 `60m~2d` 用 `L1`”，实质是在 25 组候选规则 × 66 个 `周期×层` 格中事后挑选。在 `Big_60m_2d` 上把 `L0` 换成 `L1`，`Scratch6` 从 `+0.1296R` 跳到 `+0.2537R`，但 **`TrueUnseen6` 从 `+0.0823R` 跌至 `+0.0631R`（`z_base = -0.63`）**。
5. **推进建议**：可将 `DX_PureNoClock_XCH3` 纳入离场备选基准（但报告须同时列 `R/100 bars`）；**反对将 `D-64` 第 5 条（`3m~30m = L4/L5`、`60m~2d = L1/L2`）直接锁定进影子账本或解锁 `Val_Pre2025`**。`Intraday_3m_30m` 上 `L4` 相对 `L0` 在 `TrueUnseen6` 上有一定方向性改善（`+0.0119R -> +0.0617R`, `z_match = +1.42`），可保留为待继续压缩自由度的线索，待补齐真未接触品种样本与同载体随机验证过关后再谈入库。

---

## 一、Run 117 六项问题修复核实（Part 1）

1. **单管线、2.8 ATR 与 `sl_cluster` 死代码**：
   - `run118_unified_same_denom.py` 已删除 `stop_dist > 2.8 * ATR` 丢单分支与 `sl_cluster` 死代码，统一改用 `risk = max(stop_dist, 0.5 * atr_j)`（`gate_unified` 第 147–166 行）；撤除了 `Step2` 与 `rng_atr <= 2.0 / d10 <= 1.6` 截断；修正 `2d/4d` 收盘偏移为 `2 * 86400 / 4 * 86400`；将跳过计数改名为 `skipped_val_pre2025_bar_checks`（`252,416`）。
   - **未修彻底的一处**：`verify_12_samples_unified`（第 429–436 行）与 `verify_12_samples_layers`（Part 2 第 258–263 行）均未执行 `worker_symbol`（第 583 行）与 `worker_symbol_part2`（第 354 行）的 `if is_small and stop_dist / tick < 12.0: continue`。补齐后 4 个小周期样本中有 3 个受影响（见 `T1`、`T1b`）：
     - `STR-V2-0012/S-0468` (`CZCE.SH 3m`)：`U1/U2/L1..L5` 原先在 `+0` 根以 `9.3t (2.90 ATR)` 命中，12-tick 过滤后延后到 `+1` 根（`20.3t / 6.32 ATR`）；`U3`（`3.7t`）被完全淘汰。
     - `STR-V2-0012/S-0467` (`SHFE.br 5m`)：`U1/U2/L1..L5` 在 `+0` 根为 `22.8t` 保留，`U3`（`8.9t`）淘汰。
     - `STR-V2-0012/S-0350` (`CZCE.SH 5m`)：`U1/U2/L1..L5` 原先 `+0` 根 `9.6t`，延后到 `+2` 根（`16.5t / 3.35 ATR`）；`U3`（`6.7t`）淘汰。
     - `STR-V2-0012/S-0366` (`CZCE.SH 5m`)：`U2/L0` 原先 `+0` 根 `4.3t`，延后到 `+3` 根（`14.4t / 4.02 ATR`）仍能触发 `U2/L0`，但该延迟 K 无 `M6` 好 K 且 `g_pk < 1.00`，故 **`L1 ~ L5` 全部失去 `S-0366`**，实盘命中数分别降为 **`L1~L4 = 10/12`、`L5 = 9/12`、`U3 = 7/12`**。
2. **`DX_PureNoClock_XCH3` vs `X0_Clock48_XCH3` 逐笔配对（T2 & T2b）**：
   - `simulate_exits_v118` 中 `DX_PureNoClock_XCH3`（第 246–267 行）与 `X0_Clock48_XCH3`（第 220–244 行）代码除删去 `if mfe_x0 < 2.0 * risk and (i - j_entry) >= 48` 外完全一致。
   - 8 组固定 `X0` 入场配对结果与原报告完全一致（`+0.0123R ~ +0.0200R`, `z = +1.25 ~ +2.57`）。
   - 对 `L0 (=U2) @ X0` 槽位做拆解（`T2b`）：实际受 48 根强平影响的交易仅占 `8.1%`（Design All15）与 `14.4%`（SmallTF All15）；强平到数据末尾（`end_horizon`）的占比仅 `1.36%` / `0.59%`，剔除后正差仍在（Design `+0.0157R, z=+2.12`；SmallTF `+0.0187R, z=+2.40`）。但无时钟策略把持仓均值从 `22.9` 根拉长到 `31.3` 根（Design）、`27.6` 根拉长到 `46.2` 根（SmallTF），导致 `R/100 bars` 在 Design（`0.3658 -> 0.3211`）和 `SmallTF Held12`（`0.1264 -> 0.1112`）均有所下降。因此它更适合视作“单笔不误砍慢牛 vs 资金周转率”的权衡选项，而非无条件全胜。

---

## 二、Part 2 因果性与 `trim1_2t_u` 复核

1. **`R1 ~ R5` 严格因果性**：
   - 审查 `check_r1_to_r5_at_bar`（`run118_part2_r1_r4_ablation.py` 第 74–143 行）：`st_i` 与 `pk_i` 来自 `scans` 且严格满足 `st_i < pk_i < j`；`np.min(l[max(0, st_i - 2) : st_i + 2])`、`np.max(h[max(0, pk_i - 1) : min(len(h), pk_i + 2)])` 与 `l[pk_i : j + 1]` 在 `pk_i < j` 时全部落在 `[0, j]` 内；唯一边界情况是 `st_i + 1 <= j`（因 `st_i < pk_i < j` 自动成立）。
   - 独立截断测试（6 个代表品种×周期，随机各截 10 个点位回测最近 40 根）确认：**`gate_unified` + `gate_layer` 共 44,280 个判定点 `0` 处差异，`R1..R5` 标志位共 2,672 组 `0` 处差异**（`T0`）。
2. **去尾 1% 均值（`trim1_2t_u`）的真实结构（`T3`）**：
   - 在 `All15` 上确实复现了 `Design` 从 `-0.0439R` 升至 `+0.0189R`（`X0` `+0.0363R`）、`SmallTF` 从 `-0.0897R` 升至 `+0.0236R`（`L4`）。
   - 但按“是否参与 11 样本特征归纳”拆开后（`T3`）：**正的 `trim1_2t_u` 只出现在 `SampleSym9`（`Design L4 +0.1072R`、`SmallTF L4 +0.0583R`）；而在 `PureUnseen_9` 与 `TrueUnseen6` 上，`Design` 与 `SmallTF` 的全部 `L0..L5` 层的 `trim1_2t_u` 依然 100% 为负（`-0.0162R ~ -0.1197R`）**。说明去掉最肥 1% 尾部后，在未见过的新品种上策略仍未产生稳定的中低尾部正收益。

---

## 三、随机对照口径、样本外泛化与多重挑层严审

1. **`RS_base` vs `RS_env` vs 同载体环境随机 `RS_match`（`T3`）**：
   - `RS_base` 只要求 `MA10 > MA20 & v20 > 0`，而 `L3/L4/L5` 施加了 `MA_next` 扇形拉开与载体慢线双坡度过滤，这相当于把“过滤掉了差市场环境”的红利算作入场信号对 `RS_base` 的超额。
   - `RS_env`（`run118_part2_r1_r4_ablation.py` 第 306–317 行）把环境池硬编码死在 `MA20/MA35`，当实盘信号触发在 `(5,10)`、`(10,20)`、`(35,50)`、`(50,60)` 上时环境根本未对齐，且漏了 `R2`（收盘站上快线）。
   - Run 119 补充了 **`RS_match`**：对每笔交易使用与该笔相同载体对 `fp` 的 `R2 + R3 + R4(vs_j)` 环境池（再叠加同样的止损 ATR 倍数、风险下限及小周期 12-tick 过滤）。结果：**无论是 `RS_env` 还是 `RS_match`，`All15`、`Held12`、`PureUnseen_9`、`TrueUnseen6` 没有任何层级的 `z` 值达到 `2.0`**（`SmallTF DX_PureNoClock`：`L4` `z_base = +2.10`，但 `z_env = +1.42`、`z_match = +1.30`；`L5` `z_base = +2.14`，但 `z_env = +1.40`、`z_match = +1.23`）。
2. **`SampleSym9` vs `PureUnseen_9` vs `TrueUnseen6` 的样本外分裂（`T3`）**：
   - Run 118 的 `R1~R5` 阈值出自 `compare_11samples_vs_20k.py` 中 11 个正样本（覆盖 **9 个品种**：`CZCE.SH, SHFE.br, DCE.p, SHFE.ni, CZCE.SA, INE.sc, CFFEX.IM, GFEX.lc, DCE.lh`）的 min/max 包络，并与 6 品种（`SCRATCH_6 = SH, p, SA, IM, sc, lc`）的 2 万次触发对照后筛选出 5 条规则（该脚本共测试 **25 组候选过滤**）。
   - Run 118 报告把 `All15 - SCRATCH_6` 称作“完全未参与特征对比的 9 个品种（`PureUnseen_9`）”，忽略了其中仍有 3 个品种（`SHFE.br`, `SHFE.ni`, `DCE.lh`）提供了 11 个包络样本中的 3 个。
   - 在真正零接触的 **`TrueUnseen6`（`CZCE.OI, DCE.jm, SHFE.ao, SHFE.ru, SHFE.sn, SHFE.sp`）** 上：
     - **`Design_30m_4d` (`DX_PureNoClock`) 从 `L0 (+0.0712R)` 加过滤一路单调跌到 `L5 (-0.0013R)`**，越加外包络越差；
     - `SmallTF_3m_15m` (`DX_PureNoClock`) 从 `L0 (+0.0000R)` 升至 `L4 (+0.0657R)` / `L5 (+0.0752R)`，但 `z_match` 仅 `+1.33 / +1.40`，且前/后半程拆解（`T5`）显示 `TrueUnseen6` 在 `L4` 前半程 `+0.0898R (z_match=+1.77)`、后半程掉到 `+0.0435R (z_match=+0.17)`。
3. **按周期挑层的过拟合检验（`T4`）**：
   - Run 118 Part 2 横跨 `6 层 × 11 周期 = 66` 个格子（每离场），然后事后总结出“日内 `3m~30m` 用 `L4/L5`、大周期 `60m~2d` 用 `L1`”（写入 D-64 第 5 条）。
   - 数据驱动对照组 `BestOnScratch6`（在 `SCRATCH_6` 上每个周期挑均值最高的层）清晰复现了过拟合模式：在 `Big_60m_2d` 上 `Scratch6` 从 `L0` 的 `+0.1296R` 虚高至 `+0.3446R`，而 **`TrueUnseen6` 从 `+0.0823R` 崩到 `+0.0274R`（`z_base = -1.02`）**；即便是 Run 118 挑的 `L1`，在 `Big_60m_2d` 的 `TrueUnseen6` 上也比 `L0` 更差（`+0.0823R -> +0.0631R`, `z_base = -0.63`），在 `PureUnseen_9` 同样更差（`+0.0772R -> +0.0674R`, `z_base = -0.99`）。
   - `Intraday_3m_30m` 的 `L4` 是唯一跨子集一致改善的方向（`TrueUnseen6` `L0 +0.0119R -> L4 +0.0617R`, `z_match = +1.42`），但仍未达到 `z >= 2.0` 与“真样本外去尾为正”的入库门槛。

---

## 四、文件与哈希记录

- 审查目标（只读未改）：`run118_unified_same_denom.py` (`f187ea525490`)、`run118_part2_r1_r4_ablation.py` (`c94cc808d8bf`)、`results_run118.json` (`596e49028451`)、`results_run118_part2_r1_r5.json` (`22af466c2eeb`)、`PLAN.md` (`42e2562e436d`)、`report.md` (`89c17f8ebcce`)、`compare_11samples_vs_20k.py` (`91a169392319`)。
- 本 run 产出（均在本目录内）：`repro_part1_copy.py`、`repro_part2_copy.py`、`reverify_run118.py`、`analyze_run119.py`、`make_tables_run119.py`、`results_run118.json`（复跑件）、`results_run118_part2_r1_r5.json`（复跑件）、`results_run119_samples.json`、`results_run119_trunc.json`、`results_run119_market.json`、`trades_run119.pkl`、`tables_run119.md`、`REPORT_run119.md`。

# 附：tables_run119.md（脚本生成）
## T0 复现与因果截断测试汇总
| 检查项 | 结果 |
|---|---|
| Part 1 原脚本重跑 (`results_run118.json`, `skipped_val_pre2025_bar_checks`) | 除耗时外逐字节一致（`True`），跳过检验段 K 线检查计数 `252,416` |
| Part 2 独立复跑与原结果对比 (`results_run119_market.json['repro']`) | `72 / 72` 格完全一致 |
| `gate_unified` + `gate_layer` 因果截断测试 (`results_run119_trunc.json`) | `0 / 44,280` 处差异 |
| `check_r1_to_r5_at_bar` (`R1..R5` 标志) 因果截断测试 | `0 / 2,672` 处差异 |

## T1 12 个正样本（`STR-V2-0012/S-0468 .. S-0378`）：报告口径（`raw`，无 12-tick 过滤）vs 实盘回测口径（`with_12tick`）
| 门控 | 报告口径 (`raw`) | 实盘 12-tick 口径 (`with_12tick`) | 差异 |
|---|---:|---:|---:|
| `U1_Balanced_S1` | 10/12 | 10/12 | +0 |
| `U2_AllSwing_S1` | 11/12 | 11/12 | +0 |
| `U3_TightStop_PulseTrack` | 10/12 | 7/12 | -3 |
| `L0_Base_U2` | 11/12 | 11/12 | +0 |
| `L1_Plus_R1_M6OrBulge10` | 11/12 | 10/12 | -1 |
| `L2_Plus_R2_CloseAboveFastMA` | 11/12 | 10/12 | -1 |
| `L3_Plus_R3_NextSlowFan` | 11/12 | 10/12 | -1 |
| `L4_Plus_R4_SlowMAAdvancing` | 11/12 | 10/12 | -1 |
| `L5_Plus_R5_RetraceLe76` | 10/12 | 9/12 | -1 |

### T1b 4 个小周期样本在小周期 `>= 12 tick` 过滤下的逐样本变化
| 样本 | 品种/周期 | 门控 | `raw`（偏移/载体/止损tick/ATR） | `with_12tick`（偏移/载体/止损tick/ATR） |
|---|---|---|---|---|
| `STR-V2-0012/S-0468` | `CZCE.SH 3m` | `U1_Balanced_S1` | +0根 `10/20` 9.3t (2.9ATR) | +1根 `10/20` 20.3t (6.32ATR) |
| `STR-V2-0012/S-0468` | `CZCE.SH 3m` | `U2_AllSwing_S1` | +0根 `10/20` 9.3t (2.9ATR) | +1根 `10/20` 20.3t (6.32ATR) |
| `STR-V2-0012/S-0468` | `CZCE.SH 3m` | `U3_TightStop_PulseTrack` | +0根 `10/20` 3.7t (1.15ATR) | — |
| `STR-V2-0012/S-0468` | `CZCE.SH 3m` | `L1_Plus_R1_M6OrBulge10` | +0根 `10/20` 9.3t (2.9ATR) | +1根 `10/20` 20.3t (6.32ATR) |
| `STR-V2-0012/S-0468` | `CZCE.SH 3m` | `L4_Plus_R4_SlowMAAdvancing` | +0根 `10/20` 9.3t (2.9ATR) | +1根 `10/20` 20.3t (6.32ATR) |
| `STR-V2-0012/S-0467` | `SHFE.br 5m` | `U1_Balanced_S1` | +0根 `35/50` 22.8t (2.96ATR) | +0根 `35/50` 22.8t (2.96ATR) |
| `STR-V2-0012/S-0467` | `SHFE.br 5m` | `U2_AllSwing_S1` | +0根 `35/50` 22.8t (2.96ATR) | +0根 `35/50` 22.8t (2.96ATR) |
| `STR-V2-0012/S-0467` | `SHFE.br 5m` | `U3_TightStop_PulseTrack` | +0根 `35/50` 8.9t (1.15ATR) | — |
| `STR-V2-0012/S-0467` | `SHFE.br 5m` | `L1_Plus_R1_M6OrBulge10` | +0根 `35/50` 22.8t (2.96ATR) | +0根 `35/50` 22.8t (2.96ATR) |
| `STR-V2-0012/S-0467` | `SHFE.br 5m` | `L4_Plus_R4_SlowMAAdvancing` | +0根 `35/50` 22.8t (2.96ATR) | +0根 `35/50` 22.8t (2.96ATR) |
| `STR-V2-0012/S-0350` | `CZCE.SH 5m` | `U1_Balanced_S1` | +0根 `5/10` 9.6t (1.66ATR) | +2根 `5/10` 16.5t (3.35ATR) |
| `STR-V2-0012/S-0350` | `CZCE.SH 5m` | `U2_AllSwing_S1` | +0根 `5/10` 9.6t (1.66ATR) | +2根 `5/10` 16.5t (3.35ATR) |
| `STR-V2-0012/S-0350` | `CZCE.SH 5m` | `U3_TightStop_PulseTrack` | +0根 `5/10` 6.7t (1.15ATR) | — |
| `STR-V2-0012/S-0350` | `CZCE.SH 5m` | `L1_Plus_R1_M6OrBulge10` | +0根 `5/10` 9.6t (1.66ATR) | +2根 `5/10` 16.5t (3.35ATR) |
| `STR-V2-0012/S-0350` | `CZCE.SH 5m` | `L4_Plus_R4_SlowMAAdvancing` | +0根 `5/10` 9.6t (1.66ATR) | +2根 `5/10` 16.5t (3.35ATR) |
| `STR-V2-0012/S-0366` | `CZCE.SH 5m` | `U1_Balanced_S1` | — | — |
| `STR-V2-0012/S-0366` | `CZCE.SH 5m` | `U2_AllSwing_S1` | +0根 `5/10` 4.3t (1.32ATR) | +3根 `5/10` 14.4t (4.02ATR) |
| `STR-V2-0012/S-0366` | `CZCE.SH 5m` | `U3_TightStop_PulseTrack` | — | — |
| `STR-V2-0012/S-0366` | `CZCE.SH 5m` | `L1_Plus_R1_M6OrBulge10` | +0根 `5/10` 4.3t (1.32ATR) | — |
| `STR-V2-0012/S-0366` | `CZCE.SH 5m` | `L4_Plus_R4_SlowMAAdvancing` | +0根 `5/10` 4.3t (1.32ATR) | — |

## T2 Part 1 固定入场配对离场（`DX_PureNoClock_XCH3` vs `X0_Clock48_XCH3`）与持仓/尾部拆解
| 数据段 | 入场变体 | 品种范围 | 笔数 | `X0` 均R | `PureNoClock` 均R | `PureNoClock - X0` (`z`) | `SlowMACross - X0` (`z`) | `TruePulse18R - X0` (`z`) |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `Design_30m_4d` | `U1_Balanced_S1` | `All15` | 6953 | +0.1024 | +0.1183 | +0.0158 (+1.74) | -0.0104 (-1.04) | -0.0872 (-3.71) |
| `Design_30m_4d` | `U1_Balanced_S1` | `Held12` | 5630 | +0.1165 | +0.1288 | +0.0123 (+1.25) | -0.0153 (-1.35) | -0.0963 (-3.61) |
| `Design_30m_4d` | `U2_AllSwing_S1` | `All15` | 8575 | +0.0838 | +0.1006 | +0.0168 (+2.30) | -0.0163 (-1.85) | -0.0921 (-3.96) |
| `Design_30m_4d` | `U2_AllSwing_S1` | `Held12` | 6922 | +0.1065 | +0.1233 | +0.0168 (+2.08) | -0.0207 (-2.05) | -0.1046 (-3.94) |
| `SmallTF_3m_15m` | `U1_Balanced_S1` | `All15` | 13468 | +0.0245 | +0.0421 | +0.0176 (+1.84) | -0.0128 (-1.90) | -0.0763 (-5.10) |
| `SmallTF_3m_15m` | `U1_Balanced_S1` | `Held12` | 11622 | +0.0313 | +0.0452 | +0.0139 (+1.43) | -0.0131 (-1.83) | -0.0827 (-5.07) |
| `SmallTF_3m_15m` | `U2_AllSwing_S1` | `All15` | 16064 | +0.0237 | +0.0436 | +0.0200 (+2.57) | -0.0069 (-1.17) | -0.0755 (-5.23) |
| `SmallTF_3m_15m` | `U2_AllSwing_S1` | `Held12` | 13909 | +0.0338 | +0.0481 | +0.0143 (+1.87) | -0.0074 (-1.18) | -0.0846 (-5.35) |

### T2b `L0 (=U2) @ X0` 槽位持仓时长与 `end_horizon` 拆解
| 数据段/范围 | 笔数 | `X0` 均R | `NC` 均R | `diff` (`z`) | `X0` 超时占比 | 超时单 `diff` | `NC` `end_horizon` 占比 | 剔除 `end_horizon` `diff` (`z`) | 均持仓根 `X0 -> NC` | 每100根收益 `X0 -> NC` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Design_30m_4d|All15` | 8575 | +0.0838 | +0.1006 | +0.0168 (+2.30) | 8.1% | +0.2086 | 1.36% | +0.0157 (+2.12) | 22.9 -> 31.3 | +0.3658 -> +0.3211 |
| `Design_30m_4d|Held12` | 6922 | +0.1065 | +0.1233 | +0.0168 (+2.08) | 8.0% | +0.2090 | 1.31% | +0.0161 (+1.98) | 23.0 -> 31.4 | +0.4630 -> +0.3930 |
| `SmallTF_3m_15m|All15` | 16064 | +0.0237 | +0.0436 | +0.0200 (+2.57) | 14.4% | +0.1387 | 0.59% | +0.0187 (+2.40) | 27.6 -> 46.2 | +0.0857 -> +0.0946 |
| `SmallTF_3m_15m|Held12` | 13909 | +0.0338 | +0.0481 | +0.0143 (+1.87) | 13.1% | +0.1092 | 0.54% | +0.0133 (+1.73) | 26.7 -> 43.3 | +0.1264 -> +0.1112 |

## T3 Part 2 分层消融（`L0 -> L5`）跨 4 个品种集与 3 种随机对照（不加权 `1x` 扣 2t）
| 数据段 | 离场 | 层级 | 品种集 | 笔数 | 均R | 去尾1% | `RS_base` (`z`) | `RS_env` (`z`) | `RS_match` (`z`) |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `All15` | 7239 | +0.0920 | -0.0439 | +0.0927 (-0.02) | +0.0191 (+1.96) | +0.0927 (-0.02) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `SampleSym9` | 4120 | +0.1077 | -0.0177 | +0.1402 (-0.68) | +0.0841 (+0.49) | +0.1402 (-0.68) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `PureUnseen9_run118` | 4495 | +0.0754 | -0.0671 | +0.0506 (+0.53) | -0.0397 (+2.44) | +0.0506 (+0.53) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `TrueUnseen6` | 3119 | +0.0712 | -0.0784 | +0.0300 (+0.71) | -0.0668 (+2.34) | +0.0300 (+0.71) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `All15` | 4708 | +0.1271 | +0.0024 | +0.1084 (+0.41) | +0.0563 (+1.56) | +0.1084 (+0.41) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `SampleSym9` | 2798 | +0.1873 | +0.0615 | +0.1335 (+0.89) | +0.1203 (+1.13) | +0.1335 (+0.89) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `PureUnseen9_run118` | 2825 | +0.0600 | -0.0589 | +0.0876 (-0.49) | -0.0066 (+1.18) | +0.0876 (-0.49) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `TrueUnseen6` | 1910 | +0.0389 | -0.0832 | +0.0716 (-0.48) | -0.0374 (+1.08) | +0.0716 (-0.48) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `All15` | 4040 | +0.1166 | +0.0084 | +0.1131 (+0.07) | +0.0596 (+1.22) | +0.1039 (+0.27) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `SampleSym9` | 2382 | +0.1838 | +0.0760 | +0.1375 (+0.74) | +0.1329 (+0.83) | +0.1388 (+0.73) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `PureUnseen9_run118` | 2445 | +0.0446 | -0.0650 | +0.0921 (-0.80) | -0.0156 (+1.01) | +0.0545 (-0.17) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `TrueUnseen6` | 1658 | +0.0201 | -0.0906 | +0.0781 (-0.81) | -0.0458 (+0.91) | +0.0539 (-0.47) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L3_Plus_R3_NextSlowFan` | `All15` | 3357 | +0.1188 | +0.0066 | +0.1152 (+0.07) | +0.0721 (+0.88) | +0.0580 (+1.18) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L3_Plus_R3_NextSlowFan` | `SampleSym9` | 1984 | +0.2076 | +0.0992 | +0.1422 (+0.92) | +0.1499 (+0.82) | +0.1251 (+1.20) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L3_Plus_R3_NextSlowFan` | `PureUnseen9_run118` | 2027 | +0.0228 | -0.0895 | +0.0850 (-0.93) | -0.0148 (+0.57) | -0.0361 (+0.91) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L3_Plus_R3_NextSlowFan` | `TrueUnseen6` | 1373 | -0.0095 | -0.1197 | +0.0763 (-1.07) | -0.0404 (+0.38) | -0.0388 (+0.38) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `All15` | 3195 | +0.1298 | +0.0172 | +0.1071 (+0.42) | +0.0684 (+1.14) | +0.0534 (+1.43) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `SampleSym9` | 1864 | +0.2161 | +0.1072 | +0.1312 (+1.19) | +0.1402 (+1.06) | +0.1260 (+1.25) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `PureUnseen9_run118` | 1914 | +0.0253 | -0.0918 | +0.0742 (-0.71) | -0.0130 (+0.56) | -0.0333 (+0.88) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `TrueUnseen6` | 1331 | +0.0090 | -0.1047 | +0.0733 (-0.79) | -0.0321 (+0.51) | -0.0482 (+0.72) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `All15` | 3187 | +0.1321 | +0.0189 | +0.1077 (+0.45) | +0.0675 (+1.20) | +0.0506 (+1.53) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `SampleSym9` | 1864 | +0.2267 | +0.1178 | +0.1323 (+1.31) | +0.1426 (+1.17) | +0.1253 (+1.41) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `PureUnseen9_run118` | 1916 | +0.0165 | -0.1013 | +0.0728 (-0.83) | -0.0140 (+0.45) | -0.0355 (+0.79) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `TrueUnseen6` | 1323 | -0.0013 | -0.1158 | +0.0730 (-0.92) | -0.0382 (+0.45) | -0.0548 (+0.68) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L0_Base_U2` | `All15` | 8575 | +0.0838 | -0.0502 | +0.0822 (+0.05) | +0.0128 (+2.17) | +0.0822 (+0.05) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L0_Base_U2` | `SampleSym9` | 4863 | +0.0988 | -0.0228 | +0.1252 (-0.63) | +0.0719 (+0.64) | +0.1252 (-0.63) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L0_Base_U2` | `PureUnseen9_run118` | 5345 | +0.0678 | -0.0724 | +0.0413 (+0.64) | -0.0414 (+2.63) | +0.0413 (+0.64) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L0_Base_U2` | `TrueUnseen6` | 3712 | +0.0641 | -0.0859 | +0.0258 (+0.75) | -0.0647 (+2.48) | +0.0258 (+0.75) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `All15` | 5640 | +0.1256 | +0.0037 | +0.0923 (+0.85) | +0.0447 (+2.05) | +0.0923 (+0.85) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `SampleSym9` | 3263 | +0.1794 | +0.0563 | +0.1125 (+1.27) | +0.1100 (+1.33) | +0.1125 (+1.27) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `PureUnseen9_run118` | 3441 | +0.0632 | -0.0562 | +0.0677 (-0.09) | -0.0152 (+1.59) | +0.0677 (-0.09) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `TrueUnseen6` | 2377 | +0.0517 | -0.0717 | +0.0647 (-0.22) | -0.0449 (+1.59) | +0.0647 (-0.22) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `All15` | 4884 | +0.1210 | +0.0139 | +0.0930 (+0.69) | +0.0470 (+1.83) | +0.0892 (+0.79) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `SampleSym9` | 2815 | +0.1755 | +0.0736 | +0.1104 (+1.21) | +0.1196 (+1.04) | +0.1172 (+1.09) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `PureUnseen9_run118` | 2985 | +0.0601 | -0.0514 | +0.0714 (-0.22) | -0.0225 (+1.61) | +0.0482 (+0.24) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `TrueUnseen6` | 2069 | +0.0468 | -0.0670 | +0.0693 (-0.37) | -0.0517 (+1.60) | +0.0510 (-0.07) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L3_Plus_R3_NextSlowFan` | `All15` | 3920 | +0.1373 | +0.0293 | +0.1041 (+0.73) | +0.0621 (+1.66) | +0.0559 (+1.81) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L3_Plus_R3_NextSlowFan` | `SampleSym9` | 2297 | +0.2184 | +0.1128 | +0.1258 (+1.54) | +0.1318 (+1.45) | +0.1161 (+1.74) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L3_Plus_R3_NextSlowFan` | `PureUnseen9_run118` | 2372 | +0.0491 | -0.0632 | +0.0799 (-0.53) | -0.0083 (+1.00) | -0.0197 (+1.20) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L3_Plus_R3_NextSlowFan` | `TrueUnseen6` | 1623 | +0.0226 | -0.0827 | +0.0733 (-0.72) | -0.0366 (+0.85) | -0.0294 (+0.75) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `All15` | 3673 | +0.1449 | +0.0321 | +0.0971 (+1.00) | +0.0597 (+1.80) | +0.0592 (+1.82) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `SampleSym9` | 2148 | +0.2218 | +0.1163 | +0.1157 (+1.70) | +0.1224 (+1.60) | +0.1265 (+1.53) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `PureUnseen9_run118` | 2219 | +0.0514 | -0.0651 | +0.0752 (-0.39) | -0.0017 (+0.88) | -0.0081 (+0.99) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `TrueUnseen6` | 1525 | +0.0366 | -0.0762 | +0.0709 (-0.47) | -0.0286 (+0.89) | -0.0355 (+1.00) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `All15` | 3628 | +0.1483 | +0.0363 | +0.0993 (+1.01) | +0.0596 (+1.84) | +0.0589 (+1.88) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `SampleSym9` | 2124 | +0.2292 | +0.1227 | +0.1179 (+1.74) | +0.1238 (+1.66) | +0.1299 (+1.58) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `PureUnseen9_run118` | 2190 | +0.0463 | -0.0722 | +0.0772 (-0.50) | -0.0039 (+0.81) | -0.0096 (+0.93) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `TrueUnseen6` | 1504 | +0.0340 | -0.0804 | +0.0731 (-0.53) | -0.0312 (+0.88) | -0.0414 (+1.04) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `All15` | 12379 | +0.0338 | -0.0897 | +0.0465 (-0.49) | +0.0582 (-0.95) | +0.0465 (-0.49) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `SampleSym9` | 7729 | +0.0541 | -0.0787 | +0.0764 (-0.68) | +0.1043 (-1.54) | +0.0764 (-0.68) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `PureUnseen9_run118` | 7307 | +0.0135 | -0.1044 | +0.0261 (-0.38) | +0.0221 (-0.26) | +0.0261 (-0.38) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `TrueUnseen6` | 4650 | +0.0000 | -0.1051 | -0.0033 (+0.08) | -0.0184 (+0.45) | -0.0033 (+0.08) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `All15` | 8928 | +0.0628 | -0.0499 | +0.0558 (+0.25) | +0.0790 (-0.55) | +0.0558 (+0.25) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `SampleSym9` | 5643 | +0.0844 | -0.0368 | +0.0884 (-0.09) | +0.1280 (-1.16) | +0.0884 (-0.09) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `PureUnseen9_run118` | 5267 | +0.0191 | -0.0899 | +0.0439 (-0.71) | +0.0375 (-0.52) | +0.0439 (-0.71) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `TrueUnseen6` | 3285 | +0.0256 | -0.0714 | -0.0002 (+0.59) | -0.0052 (+0.69) | -0.0002 (+0.59) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `All15` | 7867 | +0.0718 | -0.0310 | +0.0560 (+0.54) | +0.0909 (-0.63) | +0.0446 (+0.91) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `SampleSym9` | 4926 | +0.0967 | -0.0131 | +0.0895 (+0.20) | +0.1444 (-1.25) | +0.0734 (+0.60) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `PureUnseen9_run118` | 4672 | +0.0305 | -0.0701 | +0.0425 (-0.33) | +0.0425 (-0.32) | +0.0239 (+0.19) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `TrueUnseen6` | 2941 | +0.0300 | -0.0571 | -0.0002 (+0.64) | +0.0012 (+0.60) | -0.0036 (+0.71) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L3_Plus_R3_NextSlowFan` | `All15` | 6441 | +0.1217 | +0.0153 | +0.0564 (+1.84) | +0.0917 (+0.85) | +0.0839 (+1.10) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L3_Plus_R3_NextSlowFan` | `SampleSym9` | 4057 | +0.1492 | +0.0356 | +0.0921 (+1.24) | +0.1438 (+0.12) | +0.1384 (+0.25) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L3_Plus_R3_NextSlowFan` | `PureUnseen9_run118` | 3809 | +0.0897 | -0.0174 | +0.0420 (+1.09) | +0.0522 (+0.87) | +0.0502 (+0.93) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L3_Plus_R3_NextSlowFan` | `TrueUnseen6` | 2384 | +0.0749 | -0.0213 | -0.0044 (+1.45) | +0.0031 (+1.30) | -0.0088 (+1.56) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `All15` | 6298 | +0.1330 | +0.0236 | +0.0570 (+2.10) | +0.0829 (+1.42) | +0.0870 (+1.30) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `SampleSym9` | 3979 | +0.1723 | +0.0583 | +0.0969 (+1.58) | +0.1377 (+0.75) | +0.1414 (+0.67) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `PureUnseen9_run118` | 3668 | +0.0960 | -0.0168 | +0.0363 (+1.31) | +0.0374 (+1.32) | +0.0532 (+0.96) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `TrueUnseen6` | 2319 | +0.0657 | -0.0353 | -0.0113 (+1.42) | -0.0111 (+1.42) | -0.0064 (+1.33) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `All15` | 6194 | +0.1325 | +0.0220 | +0.0541 (+2.14) | +0.0830 (+1.40) | +0.0886 (+1.23) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `SampleSym9` | 3899 | +0.1661 | +0.0524 | +0.0951 (+1.48) | +0.1357 (+0.66) | +0.1415 (+0.52) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `PureUnseen9_run118` | 3616 | +0.0971 | -0.0162 | +0.0324 (+1.40) | +0.0412 (+1.25) | +0.0598 (+0.83) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `TrueUnseen6` | 2295 | +0.0752 | -0.0294 | -0.0154 (+1.64) | -0.0065 (+1.50) | -0.0012 (+1.40) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L0_Base_U2` | `All15` | 16064 | +0.0237 | -0.0950 | +0.0251 (-0.06) | +0.0317 (-0.38) | +0.0251 (-0.06) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L0_Base_U2` | `SampleSym9` | 10053 | +0.0481 | -0.0780 | +0.0516 (-0.12) | +0.0574 (-0.34) | +0.0516 (-0.12) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L0_Base_U2` | `PureUnseen9_run118` | 9462 | -0.0116 | -0.1246 | +0.0038 (-0.55) | +0.0106 (-0.82) | +0.0038 (-0.55) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L0_Base_U2` | `TrueUnseen6` | 6011 | -0.0172 | -0.1218 | -0.0191 (+0.05) | -0.0112 (-0.18) | -0.0191 (+0.05) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `All15` | 11449 | +0.0440 | -0.0671 | +0.0333 (+0.44) | +0.0483 (-0.18) | +0.0333 (+0.44) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `SampleSym9` | 7176 | +0.0693 | -0.0484 | +0.0648 (+0.14) | +0.0797 (-0.32) | +0.0648 (+0.14) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `PureUnseen9_run118` | 6711 | -0.0004 | -0.1077 | +0.0130 (-0.44) | +0.0219 (-0.74) | +0.0130 (-0.44) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `TrueUnseen6` | 4273 | +0.0015 | -0.0991 | -0.0196 (+0.58) | -0.0044 (+0.17) | -0.0196 (+0.58) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `All15` | 10238 | +0.0395 | -0.0600 | +0.0262 (+0.55) | +0.0499 (-0.43) | +0.0213 (+0.74) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `SampleSym9` | 6354 | +0.0691 | -0.0364 | +0.0564 (+0.41) | +0.0806 (-0.37) | +0.0432 (+0.79) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `PureUnseen9_run118` | 6029 | -0.0032 | -0.1013 | +0.0073 (-0.35) | +0.0219 (-0.83) | +0.0063 (-0.31) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L2_Plus_R2_CloseAboveFastMA` | `TrueUnseen6` | 3884 | -0.0090 | -0.0997 | -0.0232 (+0.38) | -0.0002 (-0.22) | -0.0147 (+0.16) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L3_Plus_R3_NextSlowFan` | `All15` | 8117 | +0.0845 | -0.0179 | +0.0294 (+1.94) | +0.0533 (+1.10) | +0.0526 (+1.15) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L3_Plus_R3_NextSlowFan` | `SampleSym9` | 5139 | +0.1114 | +0.0028 | +0.0625 (+1.31) | +0.0839 (+0.73) | +0.0806 (+0.86) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L3_Plus_R3_NextSlowFan` | `PureUnseen9_run118` | 4711 | +0.0527 | -0.0475 | +0.0092 (+1.22) | +0.0245 (+0.81) | +0.0325 (+0.57) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L3_Plus_R3_NextSlowFan` | `TrueUnseen6` | 2978 | +0.0382 | -0.0521 | -0.0277 (+1.53) | +0.0005 (+0.89) | +0.0042 (+0.78) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `All15` | 7498 | +0.0954 | -0.0120 | +0.0337 (+1.98) | +0.0501 (+1.48) | +0.0511 (+1.45) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `SampleSym9` | 4757 | +0.1349 | +0.0214 | +0.0688 (+1.59) | +0.0835 (+1.26) | +0.0805 (+1.33) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `PureUnseen9_run118` | 4318 | +0.0534 | -0.0530 | +0.0088 (+1.14) | +0.0155 (+1.00) | +0.0322 (+0.55) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `TrueUnseen6` | 2741 | +0.0269 | -0.0692 | -0.0273 (+1.18) | -0.0077 (+0.77) | -0.0000 (+0.60) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `All15` | 7327 | +0.1002 | -0.0105 | +0.0350 (+2.05) | +0.0495 (+1.63) | +0.0543 (+1.47) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `SampleSym9` | 4642 | +0.1382 | +0.0223 | +0.0704 (+1.61) | +0.0830 (+1.35) | +0.0843 (+1.31) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `PureUnseen9_run118` | 4216 | +0.0567 | -0.0515 | +0.0101 (+1.17) | +0.0166 (+1.03) | +0.0359 (+0.53) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `TrueUnseen6` | 2685 | +0.0344 | -0.0659 | -0.0260 (+1.28) | -0.0084 (+0.93) | +0.0024 (+0.69) |

## T4 按周期挑层（`Intraday 3m~30m = L4` vs `Big 60m~2d = L1`）过拟合检验
| 离场 | 周期组 | 规则 | 品种集 | 笔数 | 均R | 去尾1% | `RS_base` (`z`) | `RS_env` (`z`) | `RS_match` (`z`) |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `AllL0` | `Scratch6` | 6116 | +0.0679 | -0.0611 | +0.0846 (-0.43) | +0.1088 (-1.05) | +0.0846 (-0.43) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `AllL0` | `PureUnseen9_run118` | 9117 | +0.0264 | -0.0983 | +0.0170 (+0.30) | +0.0088 (+0.57) | +0.0170 (+0.30) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `AllL0` | `TrueUnseen6` | 5899 | +0.0119 | -0.1072 | -0.0108 (+0.57) | -0.0355 (+1.20) | -0.0108 (+0.57) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `AllL0` | `All15` | 15233 | +0.0431 | -0.0836 | +0.0441 (-0.04) | +0.0489 (-0.23) | +0.0441 (-0.04) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `AllL1` | `Scratch6` | 4426 | +0.1367 | +0.0178 | +0.0802 (+1.20) | +0.1420 (-0.11) | +0.0802 (+1.20) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `AllL1` | `PureUnseen9_run118` | 6401 | +0.0263 | -0.0828 | +0.0394 (-0.38) | +0.0325 (-0.18) | +0.0394 (-0.38) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `AllL1` | `TrueUnseen6` | 4025 | +0.0220 | -0.0763 | -0.0016 (+0.55) | -0.0143 (+0.84) | -0.0016 (+0.55) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `AllL1` | `All15` | 10827 | +0.0714 | -0.0418 | +0.0561 (+0.56) | +0.0773 (-0.20) | +0.0561 (+0.56) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `AllL4` | `Scratch6` | 3148 | +0.2074 | +0.1012 | +0.0877 (+2.11) | +0.1536 (+0.97) | +0.1430 (+1.16) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `AllL4` | `PureUnseen9_run118` | 4438 | +0.0926 | -0.0198 | +0.0322 (+1.37) | +0.0304 (+1.45) | +0.0422 (+1.17) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `AllL4` | `TrueUnseen6` | 2876 | +0.0617 | -0.0431 | -0.0061 (+1.28) | -0.0162 (+1.48) | -0.0130 (+1.42) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `AllL4` | `All15` | 7586 | +0.1403 | +0.0293 | +0.0552 (+2.44) | +0.0815 (+1.72) | +0.0840 (+1.65) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `Run118_rule` | `Scratch6` | 3148 | +0.2074 | +0.1012 | +0.0877 (+2.11) | +0.1536 (+0.97) | +0.1430 (+1.16) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `Run118_rule` | `PureUnseen9_run118` | 4438 | +0.0926 | -0.0198 | +0.0322 (+1.37) | +0.0304 (+1.45) | +0.0422 (+1.17) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `Run118_rule` | `TrueUnseen6` | 2876 | +0.0617 | -0.0431 | -0.0061 (+1.28) | -0.0162 (+1.48) | -0.0130 (+1.42) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `Run118_rule` | `All15` | 7586 | +0.1403 | +0.0293 | +0.0552 (+2.44) | +0.0815 (+1.72) | +0.0840 (+1.65) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `BestOnScratch6` | `Scratch6` | 3350 | +0.2086 | +0.0935 | +0.0734 (+2.51) | +0.1501 (+1.10) | +0.1120 (+1.81) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `BestOnScratch6` | `PureUnseen9_run118` | 4870 | +0.0832 | -0.0319 | +0.0363 (+1.14) | +0.0308 (+1.30) | +0.0454 (+0.92) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `BestOnScratch6` | `TrueUnseen6` | 3119 | +0.0653 | -0.0384 | -0.0064 (+1.45) | -0.0176 (+1.65) | -0.0123 (+1.56) |
| `DX_PureNoClock_XCH3` | `Intraday_3m_30m` | `BestOnScratch6` | `All15` | 8220 | +0.1343 | +0.0199 | +0.0514 (+2.52) | +0.0794 (+1.70) | +0.0725 (+1.89) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `AllL0` | `Scratch6` | 1674 | +0.1296 | -0.0002 | +0.1892 (-0.79) | +0.1354 (-0.08) | +0.1892 (-0.79) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `AllL0` | `PureUnseen9_run118` | 2641 | +0.0772 | -0.0603 | +0.1037 (-0.45) | -0.0269 (+1.75) | +0.1037 (-0.45) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `AllL0` | `TrueUnseen6` | 1844 | +0.0823 | -0.0581 | +0.0764 (+0.08) | -0.0373 (+1.63) | +0.0764 (+0.08) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `AllL0` | `All15` | 4315 | +0.0975 | -0.0370 | +0.1369 (-0.85) | +0.0361 (+1.30) | +0.1369 (-0.85) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `AllL1` | `Scratch6` | 1098 | +0.2537 | +0.1125 | +0.1626 (+0.95) | +0.1586 (+1.00) | +0.1626 (+0.95) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `AllL1` | `PureUnseen9_run118` | 1662 | +0.0674 | -0.0625 | +0.1379 (-0.99) | -0.0099 (+1.07) | +0.1379 (-0.99) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `AllL1` | `TrueUnseen6` | 1153 | +0.0631 | -0.0760 | +0.1186 (-0.63) | -0.0207 (+0.92) | +0.1186 (-0.63) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `AllL1` | `All15` | 2760 | +0.1415 | +0.0066 | +0.1478 (-0.11) | +0.0571 (+1.46) | +0.1478 (-0.11) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `AllL4` | `Scratch6` | 749 | +0.2710 | +0.1755 | +0.2062 (+0.63) | +0.2028 (+0.65) | +0.1905 (+0.76) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `AllL4` | `PureUnseen9_run118` | 1130 | -0.0059 | -0.1223 | +0.1166 (-1.46) | -0.0153 (+0.11) | -0.0451 (+0.48) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `AllL4` | `TrueUnseen6` | 766 | -0.0148 | -0.1340 | +0.1114 (-1.24) | -0.0256 (+0.10) | -0.0537 (+0.39) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `AllL4` | `All15` | 1879 | +0.1045 | -0.0076 | +0.1523 (-0.73) | +0.0716 (+0.50) | +0.0488 (+0.86) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `Run118_rule` | `Scratch6` | 1098 | +0.2537 | +0.1125 | +0.1626 (+0.95) | +0.1586 (+1.00) | +0.1626 (+0.95) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `Run118_rule` | `PureUnseen9_run118` | 1662 | +0.0674 | -0.0625 | +0.1379 (-0.99) | -0.0099 (+1.07) | +0.1379 (-0.99) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `Run118_rule` | `TrueUnseen6` | 1153 | +0.0631 | -0.0760 | +0.1186 (-0.63) | -0.0207 (+0.92) | +0.1186 (-0.63) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `Run118_rule` | `All15` | 2760 | +0.1415 | +0.0066 | +0.1478 (-0.11) | +0.0571 (+1.46) | +0.1478 (-0.11) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `BestOnScratch6` | `Scratch6` | 888 | +0.3446 | +0.1873 | +0.2222 (+1.09) | +0.1914 (+1.41) | +0.2496 (+0.84) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `BestOnScratch6` | `PureUnseen9_run118` | 1348 | +0.0400 | -0.0907 | +0.1400 (-1.25) | +0.0168 (+0.29) | +0.0471 (-0.09) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `BestOnScratch6` | `TrueUnseen6` | 918 | +0.0274 | -0.1051 | +0.1273 (-1.02) | +0.0143 (+0.13) | +0.0259 (+0.02) |
| `DX_PureNoClock_XCH3` | `Big_60m_2d` | `BestOnScratch6` | `All15` | 2236 | +0.1610 | +0.0196 | +0.1727 (-0.18) | +0.0861 (+1.15) | +0.1275 (+0.51) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `AllL0` | `Scratch6` | 7885 | +0.0782 | -0.0463 | +0.0668 (+0.37) | +0.0642 (+0.45) | +0.0668 (+0.37) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `AllL0` | `PureUnseen9_run118` | 11660 | +0.0024 | -0.1164 | -0.0010 (+0.13) | +0.0011 (+0.05) | -0.0010 (+0.13) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `AllL0` | `TrueUnseen6` | 7527 | -0.0059 | -0.1205 | -0.0221 (+0.48) | -0.0274 (+0.67) | -0.0221 (+0.48) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `AllL0` | `All15` | 19545 | +0.0330 | -0.0880 | +0.0264 (+0.33) | +0.0265 (+0.32) | +0.0264 (+0.33) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `AllL1` | `Scratch6` | 5636 | +0.1196 | +0.0037 | +0.0706 (+1.24) | +0.0919 (+0.70) | +0.0706 (+1.24) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `AllL1` | `PureUnseen9_run118` | 8130 | +0.0096 | -0.0993 | +0.0112 (-0.05) | +0.0159 (-0.21) | +0.0112 (-0.05) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `AllL1` | `TrueUnseen6` | 5247 | +0.0075 | -0.0951 | -0.0184 (+0.73) | -0.0173 (+0.71) | -0.0184 (+0.73) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `AllL1` | `All15` | 13766 | +0.0547 | -0.0578 | +0.0355 (+0.80) | +0.0470 (+0.33) | +0.0355 (+0.80) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `AllL4` | `Scratch6` | 3764 | +0.1796 | +0.0702 | +0.0692 (+2.22) | +0.1014 (+1.59) | +0.0900 (+1.84) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `AllL4` | `PureUnseen9_run118` | 5237 | +0.0645 | -0.0429 | +0.0069 (+1.50) | +0.0126 (+1.39) | +0.0275 (+0.98) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `AllL4` | `TrueUnseen6` | 3375 | +0.0447 | -0.0553 | -0.0258 (+1.57) | -0.0171 (+1.40) | -0.0090 (+1.22) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `AllL4` | `All15` | 9001 | +0.1126 | +0.0042 | +0.0329 (+2.62) | +0.0497 (+2.10) | +0.0536 (+1.97) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `Run118_rule` | `Scratch6` | 3764 | +0.1796 | +0.0702 | +0.0692 (+2.22) | +0.1014 (+1.59) | +0.0900 (+1.84) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `Run118_rule` | `PureUnseen9_run118` | 5237 | +0.0645 | -0.0429 | +0.0069 (+1.50) | +0.0126 (+1.39) | +0.0275 (+0.98) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `Run118_rule` | `TrueUnseen6` | 3375 | +0.0447 | -0.0553 | -0.0258 (+1.57) | -0.0171 (+1.40) | -0.0090 (+1.22) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `Run118_rule` | `All15` | 9001 | +0.1126 | +0.0042 | +0.0329 (+2.62) | +0.0497 (+2.10) | +0.0536 (+1.97) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `BestOnScratch6` | `Scratch6` | 4478 | +0.1923 | +0.0678 | +0.0724 (+2.68) | +0.0894 (+2.29) | +0.0899 (+2.31) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `BestOnScratch6` | `PureUnseen9_run118` | 6263 | +0.0442 | -0.0619 | +0.0104 (+0.98) | +0.0232 (+0.64) | +0.0256 (+0.55) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `BestOnScratch6` | `TrueUnseen6` | 4026 | +0.0345 | -0.0637 | -0.0158 (+1.20) | +0.0000 (+0.86) | -0.0081 (+1.02) |
| `X0_Clock48_XCH3` | `Intraday_3m_30m` | `BestOnScratch6` | `All15` | 10741 | +0.1060 | -0.0084 | +0.0362 (+2.54) | +0.0508 (+2.05) | +0.0524 (+1.97) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `AllL0` | `Scratch6` | 1918 | +0.1131 | -0.0097 | +0.1730 (-0.89) | +0.1310 (-0.26) | +0.1730 (-0.89) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `AllL0` | `PureUnseen9_run118` | 3102 | +0.0745 | -0.0681 | +0.0893 (-0.28) | -0.0348 (+2.02) | +0.0893 (-0.28) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `AllL0` | `TrueUnseen6` | 2169 | +0.0827 | -0.0698 | +0.0672 (+0.24) | -0.0395 (+1.82) | +0.0672 (+0.24) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `AllL0` | `All15` | 5020 | +0.0892 | -0.0458 | +0.1213 (-0.77) | +0.0286 (+1.43) | +0.1213 (-0.77) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `AllL1` | `Scratch6` | 1281 | +0.2480 | +0.1125 | +0.1480 (+1.19) | +0.1586 (+1.06) | +0.1480 (+1.19) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `AllL1` | `PureUnseen9_run118` | 1993 | +0.0736 | -0.0531 | +0.1153 (-0.66) | -0.0112 (+1.31) | +0.1153 (-0.66) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `AllL1` | `TrueUnseen6` | 1386 | +0.0672 | -0.0643 | +0.1160 (-0.63) | -0.0199 (+1.09) | +0.1160 (-0.63) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `AllL1` | `All15` | 3274 | +0.1418 | +0.0115 | +0.1281 (+0.27) | +0.0552 (+1.69) | +0.1281 (+0.27) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `AllL4` | `Scratch6` | 856 | +0.2703 | +0.1642 | +0.1746 (+1.04) | +0.1828 (+0.97) | +0.1709 (+1.07) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `AllL4` | `PureUnseen9_run118` | 1286 | +0.0083 | -0.1143 | +0.1310 (-1.60) | +0.0022 (+0.08) | -0.0141 (+0.30) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `AllL4` | `TrueUnseen6` | 883 | -0.0220 | -0.1406 | +0.1323 (-1.67) | -0.0056 (-0.17) | -0.0263 (+0.05) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `AllL4` | `All15` | 2142 | +0.1130 | +0.0004 | +0.1484 (-0.60) | +0.0743 (+0.66) | +0.0599 (+0.92) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `Run118_rule` | `Scratch6` | 1281 | +0.2480 | +0.1125 | +0.1480 (+1.19) | +0.1586 (+1.06) | +0.1480 (+1.19) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `Run118_rule` | `PureUnseen9_run118` | 1993 | +0.0736 | -0.0531 | +0.1153 (-0.66) | -0.0112 (+1.31) | +0.1153 (-0.66) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `Run118_rule` | `TrueUnseen6` | 1386 | +0.0672 | -0.0643 | +0.1160 (-0.63) | -0.0199 (+1.09) | +0.1160 (-0.63) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `Run118_rule` | `All15` | 3274 | +0.1418 | +0.0115 | +0.1281 (+0.27) | +0.0552 (+1.69) | +0.1281 (+0.27) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `BestOnScratch6` | `Scratch6` | 986 | +0.3334 | +0.1795 | +0.1888 (+1.45) | +0.1654 (+1.76) | +0.2221 (+1.12) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `BestOnScratch6` | `PureUnseen9_run118` | 1541 | +0.0596 | -0.0707 | +0.1531 (-1.25) | +0.0306 (+0.38) | +0.0706 (-0.15) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `BestOnScratch6` | `TrueUnseen6` | 1065 | +0.0382 | -0.0965 | +0.1442 (-1.19) | +0.0364 (+0.02) | +0.0472 (-0.10) |
| `X0_Clock48_XCH3` | `Big_60m_2d` | `BestOnScratch6` | `All15` | 2527 | +0.1664 | +0.0268 | +0.1671 (-0.01) | +0.0832 (+1.40) | +0.1297 (+0.62) |

## T5 设计段前后半程（`early` vs `late`）时间稳定性检验
| 数据段 | 离场 | 层级 | 品种集 | 时段 | 笔数 | 均R | 去尾1% | `RS_base` (`z`) | `RS_match` (`z`) |
|---|---|---|---|---|---:|---:|---:|---:|---:|
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `All15` | `early` | 3545 | +0.1222 | -0.0186 | +0.0790 (+0.81) | +0.0790 (+0.81) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `All15` | `late` | 3694 | +0.0629 | -0.0682 | +0.1059 (-0.84) | +0.1059 (-0.84) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `TrueUnseen6` | `early` | 1473 | +0.1963 | +0.0240 | +0.0027 (+2.20) | +0.0027 (+2.20) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `TrueUnseen6` | `late` | 1646 | -0.0408 | -0.1656 | +0.0545 (-1.27) | +0.0545 (-1.27) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `All15` | `early` | 2295 | +0.1434 | +0.0242 | +0.1073 (+0.56) | +0.1073 (+0.56) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `All15` | `late` | 2413 | +0.1116 | -0.0182 | +0.1094 (+0.03) | +0.1094 (+0.03) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `TrueUnseen6` | `early` | 894 | +0.1283 | +0.0252 | +0.0638 (+0.66) | +0.0638 (+0.66) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `TrueUnseen6` | `late` | 1016 | -0.0398 | -0.1758 | +0.0785 (-1.24) | +0.0785 (-1.24) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `All15` | `early` | 1575 | +0.1076 | +0.0020 | +0.1047 (+0.04) | +0.0412 (+0.93) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `All15` | `late` | 1620 | +0.1514 | +0.0321 | +0.1095 (+0.53) | +0.0653 (+1.09) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `TrueUnseen6` | `early` | 652 | +0.0345 | -0.0774 | +0.0860 (-0.47) | -0.0559 (+0.84) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `TrueUnseen6` | `late` | 679 | -0.0155 | -0.1380 | +0.0611 (-0.63) | -0.0408 (+0.22) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `All15` | `early` | 1564 | +0.1098 | +0.0034 | +0.1015 (+0.11) | +0.0387 (+0.98) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `All15` | `late` | 1623 | +0.1536 | +0.0341 | +0.1137 (+0.50) | +0.0620 (+1.17) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `TrueUnseen6` | `early` | 649 | +0.0329 | -0.0664 | +0.0788 (-0.42) | -0.0560 (+0.82) |
| `Design_30m_4d` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `TrueUnseen6` | `late` | 674 | -0.0343 | -0.1589 | +0.0673 (-0.85) | -0.0536 (+0.17) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L0_Base_U2` | `All15` | `early` | 4324 | +0.1118 | -0.0296 | +0.0806 (+0.67) | +0.0806 (+0.67) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L0_Base_U2` | `All15` | `late` | 4251 | +0.0553 | -0.0711 | +0.0837 (-0.63) | +0.0837 (-0.63) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L0_Base_U2` | `TrueUnseen6` | `early` | 1829 | +0.1760 | +0.0022 | +0.0178 (+2.03) | +0.0178 (+2.03) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L0_Base_U2` | `TrueUnseen6` | `late` | 1883 | -0.0446 | -0.1664 | +0.0337 (-1.20) | +0.0337 (-1.20) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `All15` | `early` | 2870 | +0.1461 | +0.0246 | +0.0969 (+0.90) | +0.0969 (+0.90) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `All15` | `late` | 2770 | +0.1043 | -0.0210 | +0.0876 (+0.30) | +0.0876 (+0.30) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `TrueUnseen6` | `early` | 1179 | +0.1379 | +0.0239 | +0.0648 (+0.87) | +0.0648 (+0.87) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `TrueUnseen6` | `late` | 1198 | -0.0331 | -0.1607 | +0.0645 (-1.20) | +0.0645 (-1.20) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `All15` | `early` | 1874 | +0.1349 | +0.0286 | +0.0950 (+0.62) | +0.0406 (+1.48) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `All15` | `late` | 1799 | +0.1553 | +0.0359 | +0.0992 (+0.79) | +0.0786 (+1.10) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `TrueUnseen6` | `early` | 779 | +0.0840 | -0.0263 | +0.0921 (-0.08) | -0.0414 (+1.26) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `TrueUnseen6` | `late` | 746 | -0.0128 | -0.1249 | +0.0488 (-0.57) | -0.0294 (+0.16) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `All15` | `early` | 1851 | +0.1348 | +0.0267 | +0.0947 (+0.62) | +0.0411 (+1.45) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `All15` | `late` | 1777 | +0.1624 | +0.0415 | +0.1041 (+0.81) | +0.0774 (+1.21) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `TrueUnseen6` | `early` | 772 | +0.0814 | -0.0298 | +0.0891 (-0.08) | -0.0457 (+1.26) |
| `Design_30m_4d` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `TrueUnseen6` | `late` | 732 | -0.0160 | -0.1308 | +0.0562 (-0.66) | -0.0369 (+0.20) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `All15` | `early` | 6307 | +0.0311 | -0.0962 | +0.0305 (+0.02) | +0.0305 (+0.02) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `All15` | `late` | 6072 | +0.0366 | -0.0826 | +0.0631 (-0.70) | +0.0631 (-0.70) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `TrueUnseen6` | `early` | 2279 | -0.0034 | -0.1156 | -0.0317 (+0.52) | -0.0317 (+0.52) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L0_Base_U2` | `TrueUnseen6` | `late` | 2371 | +0.0033 | -0.0970 | +0.0240 (-0.34) | +0.0240 (-0.34) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `All15` | `early` | 4510 | +0.0783 | -0.0390 | +0.0381 (+0.97) | +0.0381 (+0.97) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `All15` | `late` | 4418 | +0.0470 | -0.0609 | +0.0738 (-0.67) | +0.0738 (-0.67) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `TrueUnseen6` | `early` | 1606 | +0.0359 | -0.0628 | -0.0279 (+0.96) | -0.0279 (+0.96) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L1_Plus_R1_M6OrBulge10` | `TrueUnseen6` | `late` | 1679 | +0.0158 | -0.0780 | +0.0263 (-0.18) | +0.0263 (-0.18) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `All15` | `early` | 3178 | +0.1273 | +0.0124 | +0.0543 (+1.48) | +0.0726 (+1.13) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `All15` | `late` | 3120 | +0.1389 | +0.0353 | +0.0598 (+1.50) | +0.1016 (+0.72) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `TrueUnseen6` | `early` | 1113 | +0.0898 | -0.0158 | -0.0510 (+1.84) | -0.0461 (+1.77) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `TrueUnseen6` | `late` | 1206 | +0.0435 | -0.0533 | +0.0254 (+0.24) | +0.0302 (+0.17) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `All15` | `early` | 3117 | +0.1422 | +0.0253 | +0.0511 (+1.80) | +0.0746 (+1.37) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `All15` | `late` | 3077 | +0.1226 | +0.0187 | +0.0572 (+1.24) | +0.1028 (+0.38) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `TrueUnseen6` | `early` | 1107 | +0.1021 | -0.0094 | -0.0587 (+2.03) | -0.0350 (+1.74) |
| `SmallTF_3m_15m` | `DX_PureNoClock_XCH3` | `L5_Plus_R5_RetraceLe76` | `TrueUnseen6` | `late` | 1188 | +0.0502 | -0.0480 | +0.0249 (+0.33) | +0.0302 (+0.26) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L0_Base_U2` | `All15` | `early` | 8024 | +0.0053 | -0.1149 | +0.0145 (-0.31) | +0.0145 (-0.31) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L0_Base_U2` | `All15` | `late` | 8040 | +0.0419 | -0.0740 | +0.0357 (+0.20) | +0.0357 (+0.20) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L0_Base_U2` | `TrueUnseen6` | `early` | 2857 | -0.0412 | -0.1499 | -0.0477 (+0.14) | -0.0477 (+0.14) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L0_Base_U2` | `TrueUnseen6` | `late` | 3154 | +0.0046 | -0.0977 | +0.0069 (-0.04) | +0.0069 (-0.04) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `All15` | `early` | 5664 | +0.0535 | -0.0639 | +0.0270 (+0.74) | +0.0270 (+0.74) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `All15` | `late` | 5785 | +0.0347 | -0.0715 | +0.0395 (-0.15) | +0.0395 (-0.15) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `TrueUnseen6` | `early` | 1997 | -0.0002 | -0.1039 | -0.0352 (+0.64) | -0.0352 (+0.64) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L1_Plus_R1_M6OrBulge10` | `TrueUnseen6` | `late` | 2276 | +0.0030 | -0.0937 | -0.0060 (+0.18) | -0.0060 (+0.18) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `All15` | `early` | 3742 | +0.1125 | +0.0015 | +0.0284 (+1.95) | +0.0397 (+1.70) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `All15` | `late` | 3756 | +0.0785 | -0.0253 | +0.0390 (+0.88) | +0.0624 (+0.36) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `TrueUnseen6` | `early` | 1297 | +0.0606 | -0.0408 | -0.0656 (+1.91) | -0.0332 (+1.43) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L4_Plus_R4_SlowMAAdvancing` | `TrueUnseen6` | `late` | 1444 | -0.0033 | -0.0947 | +0.0072 (-0.17) | +0.0298 (-0.53) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `All15` | `early` | 3652 | +0.1214 | +0.0038 | +0.0304 (+2.05) | +0.0427 (+1.79) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `All15` | `late` | 3675 | +0.0790 | -0.0265 | +0.0396 (+0.86) | +0.0657 (+0.30) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `TrueUnseen6` | `early` | 1271 | +0.0690 | -0.0393 | -0.0650 (+1.94) | -0.0316 (+1.47) |
| `SmallTF_3m_15m` | `X0_Clock48_XCH3` | `L5_Plus_R5_RetraceLe76` | `TrueUnseen6` | `late` | 1414 | +0.0033 | -0.0899 | +0.0091 (-0.09) | +0.0329 (-0.47) |
