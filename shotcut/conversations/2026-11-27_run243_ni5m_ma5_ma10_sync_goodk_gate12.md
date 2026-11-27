# 会话纪要：沪镍 `5m` 前锋 `MA5-MA10` 退窗失配、圆顶下压与入场好 K 补偿 `D-78` Gate 1+2 体检（Run 243）

- **日期**：`2026-11-27`
- **关联 Run 与结论编号**：`Run 243`（[`report.md`](../../quant_lib/backtests/2026-11-27_243_ma5_ma10_sync_goodk_gate12_ag_explore/report.md) · [`result.json`](../../quant_lib/backtests/2026-11-27_243_ma5_ma10_sync_goodk_gate12_ag_explore/result.json) · [`F-188`](../../knowledge/FINDINGS.md)）
- **闭卷计数与冻结状态**：`Design_2025_2026 ONLY`（`1735689600..1795140000`）· **`Val_Pre2025_Look_Increment = 0`（累计仍为 `4`）** · **`MT4_Look_Increment = 0`（`Evo2` 仍为 `0`）**；现役 4 条 `Evo2 v1/v2` 预备役与全部冻结源码 **零改动**。

---

## 1. 起因与实盘个例精确解剖

- **触发信号**：`inc:cand_scurve_evo2_full_routed:KQ.i@SHFE.ni:5m:1795775700:long`（沪镍 `KQ.i@SHFE.ni 5m`，`2026-11-27 10:35` 开多，`entry=119870.0, stop0=119633.0, risk=237.0 [24t]`, `TIER_A_V2_ALIGNED`, `10_20_35 Track1_B4`）。
- **为什么现役 `Evo2 v1` 与 `v2` 都放行了这笔亏单**：
  1. `09:20 ~ 10:10`：`MA5` 先极速上冲（`ut5 = +2.35`），随后走出弱二波圆顶（`+0.58`），`MA5-MA10` 间距 `g_{5,10}` 连续 `9` 根收缩（`+1.77 -> +0.06 ATR`）；
  2. `10:05 ~ 10:35`：`10-20-35` 三线慢中结构尚好，但 `10:35` 当根 `MA10` 的向上拐头（`ut10: -0.04 -> +0.2343`）100% 来自 **10 根前旧低收盘滑出均线窗的算术回声**（$C_t = 119870 > C_{t-10} = 119671$，$\text{echo}_{5\to 10} = +0.1091\,\text{ATR/bar}$），而反映近 5 根真实动量的 `MA5` 与 `MA3` 仍在持续下压（$C_t < C_{t-5} = 119964$，`ut5 = -0.1565 <= 0`、`ut3 = -0.1526 <= 0`、连续下压 `press_streak_5 = 3`）；由于 `MA10..MA168` 共 7 条均线斜率为正，仍满足 `n_ma_pos = 7/8 >= 7` 放行入 `Tier_A`；且大周期 `30m 09:30` 实体比 `0.177 < 0.30` 未触发 `V1_Gold_HTF_OppTB2MA`；
  3. **入场 K 线与事后真走势**：`10:35` 入场棒仅为小振幅纺锤线（`range_atr = 0.5324 < 0.75`, `body_atr = +0.1676`, 上影占比 `w_fwd_ratio = 0.3497`, 下影占比 `0.3357`）；次根 `10:40` `MA5` 即死叉 `MA10`，`13:30` 反抽最高 `+1.72R (<3R)` 即被砸回，**`13:35` (`bh=12`) 最低 `119551` 打穿 `stop0=119633` 实亏 `-1.0844R`（扣 `2t`）**，随后一路跌至 `119068`。

---

## 2. 新增独立状态模块与过程排错记录

- **新建模块（只增不改冻结库）**：
  - [`quant_lib/regimes/forefront_ma_sync_fsm/v1.py`](../../quant_lib/regimes/forefront_ma_sync_fsm/v1.py)（`SHA12 = 26f7b033349f`）
  - [`quant_lib/regimes/forefront_ma_sync_fsm/FORMULA.md`](../../quant_lib/regimes/forefront_ma_sync_fsm/FORMULA.md)
  - [`quant_lib/regimes/forefront_ma_sync_fsm/test_v1.py`](../../quant_lib/regimes/forefront_ma_sync_fsm/test_v1.py)（`5/5 OK`：AST 零日历/零 `entries`/`exits`、10 切点因果截断 `0` 差、`K=1e9` 仿射镜像 `0` 差、`3.7x` 正缩放 `0` 差、沪镍 `5m` + `S-0584` 实盘真值核验）
  - [`quant_lib/backtests/2026-11-27_243_ma5_ma10_sync_goodk_gate12_ag_explore/run243_ma5_ma10_sync_goodk_gate12.py`](../../quant_lib/backtests/2026-11-27_243_ma5_ma10_sync_goodk_gate12_ag_explore/run243_ma5_ma10_sync_goodk_gate12.py)（`SHA12 = 306e266e2aec`, 运行耗时 `197.07s`）
- **首轮试跑抓出并已根治的 3 个代码 Bug（已废弃首稿并重跑落盘）**：
  1. **【已修复】`v1.py` 活跃域误卡 `utf > 0` 漏分 `209/1265` 笔 `Track2_b5` 弯谷早拐信号**：`Track2_b5` 允许 `dv10 > 0` 而 `ut10 <= 0`（如 `S-0393`/`S-0623` 当根 `ut10 = -0.06` 但 `ut5 = +0.19/+0.44` 已提前领涨）；移除 `utf > _EPS` 限制后，`All_SC_8TF = 2,913` 笔达到 **`zero_inactive_events_8TF = True`（100% 入态）**；同步修正 `ku["v"]` 重复除 `atr` 的单位问题（`echo_5_to_10` 恢复精确 `+0.1091 ATR/bar`）。
  2. **【已修复】Gate 1 标杆方向与时间戳读取**：改为直接从 `strategy-research-v2/STR-V2-0012*/系统记录/samples/S-xxxx.json` 读取 `contract_id / timeframe / direction / main_judgment_time`，`9/9` 标杆全过 `S1_SYNC_OK`，`S-0730` 命中 `DESYNC_GOODK_RESCUE`，`S-0494` 空单重协同落入 `J±1`。
  3. **【已修复】P0 AST 自指字符串检查**：改用 `ast.Import / ast.ImportFrom` 检查导入模块名，`p0_all_pass = True`（7 项冻结模块 SHA12 全零变：`scurve_evolved_v2=9ce5cabe2cfb`, `scurve_tier_routed_exit/v1=08d62ae63ccb`, `two_bar_k=9b218bded52a`, `evo2_full_v1=8ee37272c799`, `evo2_full_v2=d74e0f7b076a`, `evo2_gold_v1=6a6def6a84a3`, `evo2_gold_v2=75daa22b8fd9`）。

---

## 3. 核心实证结果与硬裁决（`Design_2025_2026 ONLY` · 扣 `2t` 净 `ret20/ATR`）

- **预登记假设裁决**：
  - `Gate 1 (认形核验)`：**`PASS`**
  - `H_FM1 (全周期 10-20-35 上 MA5-MA10 失配显著劣化期望)`：**`FAIL`**
  - `H_FM2 (前序 MA5 圆顶缩口 F2_S4 比单纯无圆顶下压 F2_S2 更凶险)`：**`FAIL`**
  - `H_FM3 (失配内宽泛好 K 救回正期望 vs 弱 K 双半负期望)`：**`FAIL`**
  - `H_FM4 (弱 K 失配单等待 [j+1..j+5] 重协同整体优于 j 入场)`：**`FAIL`**

- **必须记住的 4 条关键实证规律（供后续决策，避免以后重复踩坑）**：
  1. **为什么不能在全市场一刀切封杀 `MA5<=0`**：
     - **`Tier_B`（首浪反转核，`N=596`）完全相反**：`F1 Desync (ut5<=0)` `253` 笔赚 **`+0.5992R`（`h1 +0.3793 / h2 +0.8674`）**，远高于 `S1_SyncOK` 的 `341` 笔 **`+0.0011R`**——首浪抄底本来就在 `MA5` 翻正前拐头，禁 `MA5<=0` 会把 `Tier_B` 精华全砍光。
     - **`Gold_Core`（顺势主核，`SC10_Gold_V2Kept N=624`）呈周期分化**：整体上 `F1 S1_SyncOK` (`539t +0.4804R, WR 54.92%`) 优于 `F1 S4_HardDesync` (`62t +0.1972R, ret3=-0.5232R, WR 46.77%, h1 +0.7363 / h2 -0.2765`)，但 **`5m (+1.4404R, 21t)` 与 `10m (+1.1050R, 12t)` 仍然大赚**，真正亏钱集中在 **`15m (-0.7581R, 13t)`、`30m (-0.4823R, 8t)`、`60m (-3.7697R, 2t)`**。
  2. **为什么“前序 `MA5` 大幅冲高后圆顶缩口 (`F2_S4`)”在全市场反而赚钱**：
     - 在 `SC10_Gold` 上，满足前波大张口 $g_{\max}\ge 1.0, \tilde{u}_{5,\max}\ge 1.0$ 后缩口下压的 `F2_S4`（`39t`）实得 **`+0.9826R`（`h1 +1.3634 / h2 +0.5383`）**，本质是强一浪后的深洗蓄势（与 `Run 231` `ma_puff_shrink` 结论完全印证）；
     - 反而是**没有强前浪铺垫、直接急挫下压的 `F2_S2`（`44t`）录得负收益 `-0.1865R`（`h2 -0.8536R, WR 43.18%`）**。
  3. **ZPJ 第 3 点直觉被精准验证——但必须严格区分“长下影短上影阳 K (`K3`)”与“光脚大阳硬顶 (`K2_BigBody_Only`)”**：
     - 在前锋下压（`F1 Desync`）内部：
       - **`K3_LongWick_Pin`（`B>0 & R>=0.75 ATR & 上影<=25% & 下影>=33.3% & 下影>=1.5*上影`）** 全子集大幅正收益：`SC10_All` `25t` **`+0.5863R`**、`SC10_Gold` `6t` **`+1.4006R`**、`SC5_Gold` `9t` **`+1.5012R`**、**现役全尺度主核 `AllSC_Gold_V2Kept` `13t` 高达 `+1.8209R`（`WR 61.54%, h1 +0.4027 / h2 +3.4754`）**！物理原因：长下影先向下把浮筹止损洗干净再收高，真正完成了底部承接。
       - **`K2_BigBody_Only`（无长下影的光脚大阳实体直接往上顶）** 全线亏损：`SC10_All` `59t` **`-0.0962R`**、**`SC10_Gold` `13t` `-1.1969R`（`V2Kept 12t -1.3309R`）**、**`AllSC_Gold_V2Kept` `36t` `-0.2779R`（`h2 -1.8267R`）**！物理原因：在 `MA5` 往下压时从低开直接拉光脚大阳硬撞上方 `MA5` 阻力盖，当根买力耗尽后极易被反杀。
  4. **等待 `[j+1..j+u]` `MA5` 重协同确认的利弊**：
     - `SC10_Gold` 弱 K 失配 `64` 笔中有 **`39` 笔 (`60.9%`) 未重协同即破位作废**（若在 `j` 硬进仅 `+0.0085R, h2 -0.3568R`；`SC5_Gold` `64/102` 作废单 `-0.2856R, h2 -1.0000R`），确实能过滤掉六成假拐头；但那 `39%` 真走出来的单子因晚进 `1~5` 根，入场成本恶化约 `0.77 ATR`（`+1.4776R -> +0.7103R`）。

---

## 4. 已落盘样本池与下一步可选动作

- **已追记样本池（`D-77`）**：
  1. [`quant_lib/entries/s_curve/samples_pool.json`](../../quant_lib/entries/s_curve/samples_pool.json)（新增 `evo2_ni5m_ma5_ma10_desync_goodk_audit_20261127`，`hard_negatives_count: 48 -> 49`）
  2. [`quant_lib/regimes/kline_primitives/samples_pool.json`](../../quant_lib/regimes/kline_primitives/samples_pool.json)（新增 `NI 5m 10:35` 弱纺锤阳 K 硬反例）
  3. [`quant_lib/regimes/forefront_ma_sync_fsm/samples_pool.json`](../../quant_lib/regimes/forefront_ma_sync_fsm/samples_pool.json)（正例标杆 + 好 K 救回 + 硬反例台账）
- **下一步拍板选项（当前已严格停在 `D-78` Gate 2）**：
  - **选项 A（推荐）**：维持现役 `Evo2 v1/v2` 四条预备役冻结不动，将 `forefront_ma_sync_fsm/v1` 归入 `D-77` 条件挂起池，继续积累预备役前向真走势样本（不因单笔 `5m` 个例破坏 `5m/10m` 高盈底座與 `Tier_B` 首浪能力）。
  - **选项 B**：若想验证真实止损+肥尾离场（`Wait3R+SD2`）下是否有净增量，仅针对本次检出的窄负向格（如 **`Gold_Core` 上拦“前锋下压且光脚大阳硬顶 `K2_BigBody_Only` / 无圆顶急挫 `F2_S2` / `15m..60m` 下压非 `K3`”**，`Tier_B` 零触碰）开一轮 `Design_2025_2026` Gate 3 配对沙盒对照。
  - **选项 C**：把前次 `Run 242` 已在 Gate 3 确认纯负期望的 3 个跨核窄格（`Gold×HTF_F2_L4` + `Tier_B×SameF2/v3S4`）与本轮窄线索合并整理后统一评估。
