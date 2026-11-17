# Run 121 跑前计划（PLAN.md）：S 趋势反色 K 与快线压制 Bug 修复及零自由度河道同载体随机验证（探索轮，`Val_Look_Count = 0`）

- **日期**：2026-11-16 · antigravity
- **性质**：探索轮（`Val_Look_Count = 0`；严格仅用 `close_ts >= 2025-01-01` 设计段，`Val_Pre2025` 与外部 MT4 数据零读取）。
- **前置依据**：
  1. Claude Run 119（[`F-53`](../../../knowledge/FINDINGS.md#L596-L603)）指出 Run 118 存在 12 样本漏掉小周期 `>= 12 tick` 过滤、`RS_env` 未对齐实际触发载体、应补充 `TrueUnseen6` 与 `R/100 bars`，并建议围绕日内 `3m~30m` 核心骨架压缩参数自由度。
  2. ZPJ 对 24 张 `TrueUnseen6` 盲审看图页（[`intraday_l3_unseen6_eye_labels.json`](../2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore/intraday_l3_unseen6_eye_labels.json)）抓出 `scan_pair_dynamic_swing` 的真实编码漏洞：慢载体无好 K 时因 `own_turn OR fast35_ok` 允许**阳线做空 / 阴线做多**且忽视 `MA3 / MA5` 逆势压制（`#01, #03, #10, #21, #23` 5 笔反色 K 模拟 5/5 全亏），以及慢档 `(50, 60)` 触发时上方 `MA20 / MA35` 缠绕倒挂（`#17`）。
  3. ZPJ 对 25 个从未参与设计的新正/负样本（`STR-V2-0012/S-0008 ~ S-0053`，24 正 + 1 负 `S-0026`）的剖析指出：① `R3` 死卡紧邻 `MA_next >= 0.75 ATR & >= 0.08` 误杀 `S-0053`（焦煤 5 线大扇形）等 6 笔真大单；② 强彩虹浅回踩时快档微穿 + 慢档缩口 `<25%` 会掉进两档缝隙漏检 `5` 笔好单；③ 不针对唯一失败单 `S-0026` 事后打补丁（趋势好形态偶尔失效属正常概率分布）。

---

## 1. 四个单变量递进测试层级（每层独立重切 `K=1` 槽位）

所有层级均在统一管线（`build_unified_masks` + `gate_unified("U2_AllSwing_S1")` + `check_r1_to_r5_at_bar` + **严格包含小周期 `stop_dist / tick >= 12.0`** + `H-29` 风险分母 `risk = max(stop_dist, 0.5 * ATR)`）下运行：

1. **`B0_L2_Baseline`**（基线 = Run 118 的 `L2_Plus_R2`）：
   - `U2_AllSwing_S1` + `R1`（`g_pk >= 1.00` 或 `m6_now == 1`）+ `R2`（`side * (C[j] - MA_f[j]) > 0`）+ 小周期 `>= 12 tick`。
2. **`B1_FixOppK_MA35`**（`+ 单变量 1`：修复盲审反色 K 与 `MA3/5` 逆压 Bug，**0 个拟合参数**）：
   - 在 `B0` 基础上要求入场 K 必须顺势收盘 **`side * (C[j] - O[j]) > 0`**（严禁阳线做空、阴线做多），且 **`side * (C[j] - MA5[j]) > 0`** 与 **`side * (MA3[j] - MA3[j-1]) > 0`**。
3. **`B2_ZeroParam_OuterRiver`**（`+ 单变量 2`：用“0 个魔法数字”的顺势河道排列替代 `R3+R4` 四个阈值，并修慢档缠绕 Bug）：
   - 在 `B1` 基础上：
     - 若载体为慢档 `s_p >= 50`（`(35,50)` 或 `(50,60)`），上方中线必须顺势不倒挂：**`side * (MA20[j] - MA35[j]) > 0`**；
     - 外层河道顺势托底（纯符号 `> 0`，0 个阈值）：`(side * (MA_s[j] - MA_next[j]) > 0 and side * (MA_next[j] - MA_next[j-3]) > 0)` **或** `(side * (MA20[j] - MA35[j]) > 0 and side * (MA35[j] - MA60[j]) > 0 and side * (MA60[j] - MA60[j-3]) > 0)`。
4. **`B3_Plus_GearGap`**（`+ 单变量 3`：修补 25 样本发现的“强彩虹两档缝隙浅回踩漏检”）：
   - 当 `B0` 未触发且当根 **`m6_now == True`** 时，若 `side*(MA10[j]-MA20[j]) >= 0.40*ATR`、`side*(MA20[j]-MA35[j]) > 0`、`side*(MA20[j]-MA20[j-3]) > 0`，最近 5 根 `[j-4 .. j]` 内最低价曾贴近 `MA10`（顺向距离 `<= 0.35 ATR`），且通过 **`B1 + B2`**，则归入载体 `(10, 20)` 触发 `1x` 入场（止损仍用 `compute_h25_cluster_stop(ch, 10, 20, ...)` + `>= 12t` 门控）。

---

## 2. 评价与防作弊硬规范（全量采纳 Claude Run 119 审查口径）

1. **样本双集同口径测试**：同时对 `12` 个旧正样本与 `25` 个新增老样本（`24 success + 1 failure`）执行含 `is_small and stop_dist / tick < 12.0` 过滤的完全相同管线检验。
2. **双离场对照 & 持仓效率指标**：对每个层级均独立测试 `DX_PureNoClock_XCH3` 与 `X0_Clock48_XCH3`，每行并列报告 **`每笔均 R (2t)`、`总净 R (2t)`、`每100根收益 (R/100 bars)`、`平均持仓根数`、`1t 均 R`、`同点反手 OPP_2t`**。
3. **双同分母配对随机对照（`K_RAND = 12`，`品种 × ISO 周` 聚类 SE）**：
   - `RS_base`：基础 `MA10 > MA20 & v20 > 0` 趋势池抽样（配每笔相同的 `fp, stop_atr, risk_atr, >=12t` 与离场）；
   - `RS_match`（Claude Run 119 口径）：匹配每笔实际触发载体 `fp` 的同环境条件池（`B0 / B1` 用 `base_pool & R2(fp)`；`B2 / B3` 用 `base_pool & R2(fp) & OuterRiver(fp) & AntiTangle(fp)`）。
4. **严格防样本内污染拆分**：
   - 全部分开报 `Intraday_3m_30m`（`3m~30m`）、`SmallTF_3m_15m`（`3m~15m`）、`Design_30m_4d`（`30m~4d`）、`Big_60m_2d`（`60m~2d`）与 11 个单周期明细；
   - 品种子集同时拆报 **`All15`**、**`Held12`**（`All15 - Explore3`）、**`TrueUnseen6`**（`OI, jm, ao, ru, sn, sp`，Run 118 未接触）与 **`StrictUnseen3`**（`OI, sn, sp`，在全部 `12 + 25 = 37` 个样本中均未出现过）。
5. **随机截断因果自检**：验证 `B0 ~ B3` 四个门控在截断 K 线上与全长序列 `0` 差异。

---

## 3. 跑前预测与什么结果算失败

- **预测 P1（盲审反色 K 修复有效性：`B1` vs `B0`）**：修复“阳线做空/阴线做多 + `MA3/5` 逆压”后，`B1` 在保持 `12` 旧正样本命中 `= 10/12`、砍掉 24 张盲审页中全部 5 笔反色 K 亏单的同时，在 `All15` 与 `TrueUnseen6` 的日内与大周期均 R 及 `R/100 bars` 上不低于 `B0`。
- **预测 P2（零参数河道托底：`B2` vs `B1` 及对比 Run 118 `L4`）**：`B2` 在 `24` 个新增正样本上命中率从 Run 118 `L4` 的 `10/24` 明显回升至 `>= 15/24`，且在 `TrueUnseen6` 与 `StrictUnseen3` 上比 `B1` 改善；**失败标准**：若 `B2` 在 `TrueUnseen6` 的 `Intraday_3m_30m` 与 `Big_60m_2d` 两个周期组上均差于 `B1`（或 `RS_match` $z_{\text{match}}$ 为负），则零参数河道加条件不成立。
- **预测 P3（缝隙补丁：`B3` vs `B2`）**：`B3` 挽回 `24` 新增正样本中的 `>= 3` 笔漏检，并评估其新增交易在 `All15 / TrueUnseen6` 上是否跑赢同载体 `RS_match`。
- **绝不越线原则**：仅当某版本在 **`TrueUnseen6` 且针对同载体 `RS_match`** 也取得跨周期组一致显著改善（且严格不依赖样本品种贡献）时，才考虑后续提议进影子账本；否则一律按实测数据如实判为探索诊断，绝不解锁 `Val_Pre2025`。
