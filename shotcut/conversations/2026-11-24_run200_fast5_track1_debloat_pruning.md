# 会话记录 · Run 200：替你拍板选方向 (A) —— 拆解 `5/10/20 Track1_B4`（谁在真赚钱 vs 谁是过拟合废补丁）

- **日期**：2026-11-24
- **涉及脚本与报告**：
  - 引擎：[`debloat_track1_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_200_fast5_track1_b4_debloat_pruning_ag_explore/debloat_track1_engine.py) (`sha12=1110c7f80f3e`)
  - 评测：[`run200_fast5_track1_b4_debloat_pruning_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_200_fast5_track1_b4_debloat_pruning_ag_explore/run200_fast5_track1_b4_debloat_pruning_explore.py) (`sha12=e8050b8103c7`, `241.21s`)
  - 报告：[`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_200_fast5_track1_b4_debloat_pruning_ag_explore/report.md) · [`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_200_fast5_track1_b4_debloat_pruning_ag_explore/results.json) · [`samples_manifest.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_200_fast5_track1_b4_debloat_pruning_ag_explore/samples_manifest.json)
- **关键边界（防忘备忘）**：
  - **暂不确认正式底座**：`Run 196` [`scurve_dual_track_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py) (`sha12=ab137549843c`) 仅只读导入对比，未确认正式底座、未动 `live_monitor/`、`Run 191..199` 全保持只读。
  - **数据锁**：仅限国内 `Design_2025_2026`（`15 品种 × 9 周期 = 614,406` K，`pb_ext ± 1t`，`U_Gate2 >= 8t`），**`Val_Look=0`、`MT4_Look=0`**。

---

## 1. 为什么替你选方向 (A) 而不是方向 (B)
- **选 (A)**：做 **`5/10/20 Track1_B4` 的结构减冗**。因为它是目前全库**唯一同时在国内期货（`+417.75R / Eq15 +91.11%`）和外盘 MT4 黄金原油（`+34.48R~+36.82R`）双正赚钱的主力策略**，但代码里堆了 `651 行、79 个独立常数`，不知道哪些是真承重墙、哪些是历史迎合样本硬凑的累赘。
- **暂缓 (B)**（已标记搁置）：`CD2` 大周期（`240m/1d/2d`）两年样本极少，且 `CD2` 连单笔收益率都不及 `V2` 一半，不急着主攻。

---

## 2. X 光拆解结论（大白话：5 块老模块谁有用、谁白写、谁倒扣分）

基准线 **`B0_Full_V2`（`5/10/20 Track1 Focus Wait3R 2t`）**：`949` 笔，**`+417.75R`**（每笔 `+0.4402R`），最大回撤 `36.51R`，等15%年化 **`+91.11%`**，`StepBE +375.53R`，全9周期 `+431.50R`，`Combo Focus +434.70R`，`Combo SharedK1 +297.57R`。

每次只拆掉其中 `1` 块，看真实影响：
1. **【纯废话 · 零影响】双层 `all12` 重复安检 (`LOBO_NoAll12Dup`)**：
   - 删掉之后全市场 `61` 万根 K 线在 `5/10/20` 上几乎零变化（仅多 `2` 笔，`-0.52R`；跨周期 `SharedK1 Combo` 还反多 `+0.54R`），看图 `14` 队列与金标完全不变。纯属重复计算。
2. **【帮倒忙的复杂累赘】中线二次抛物线拟合 `polyfit r2>=0.958` + 凹坑循环 (`LOBO_NoMPolyPit`)**：
   - 全代码里最晦涩的数学拟合（强制中线走抛物线 `R² >= 0.958`、限制加速度方差、双重循环查坑），**在主力 `5/10/20` 上删掉后，7 项核心收益/风控指标竟然全部变好**：
     - 净收益：`+417.75R -> +423.10R`（`+5.35R`）
     - 最大回撤：`36.51R -> 35.94R`（**更稳了**）
     - 等15%年化：`+91.11% -> +93.73%`
     - `StepBE`：`+375.53R -> +378.89R`
     - 全9周期：`+431.50R -> +436.17R`
     - 合成 `Combo`：`+434.70R -> +448.29R (+13.59R)`
     - 跨周期抢坑 `Combo SharedK1`：**`+297.57R -> +321.59R (+24.02R)`**
   - 仅在冷门 `10/20/35` 多放 `32` 笔亏 `-9.10R`、多放 `1` 张外盘油图坏卡（`OILUSD 240m`）。
3. **【真有效防线 · 保留】`t0` 前中线不能刚掉速/平走 (`LOBO_NoUnwinM`)**：
   - 只拦截了 `15` 笔，但这 `15` 笔 **胜率只有 `13.3%`、净亏 `-14.04R`（平均每笔亏 `-0.936R`）**，删了总收益直接掉 `-10.72R`（`10/20/35` 也亏 `-7.82R`）。
4. **【真有效防线 · 轻度承重】快慢线分工锁 (`LOBO_NoOeqKappa`)**：
   - 检查快线脉冲幅度、别和中线同频乱抖。删掉后虽多放 `53` 笔自己打平，但和轨 2 合成时冲突撞车，让 `Combo Focus` 大跌 **`-28.74R`**（`SharedK1 -23.04R`），`Eq15%` 掉 `6.5pp`。
5. **【核心承重，但只需 2 条直线逻辑就能顶替 7 个补丁】快线 `MA_f` 7 个局部补丁 (`LOBO_NoFPatches` vs `Core_4LawsCouplTurn`)**：
   - 全删 7 补丁会放进来 `867` 笔亏 `-54.48R` 的乱七八糟波形，回撤翻倍到 `71.07R`、`Eq15%` 腰斩到 `+40.50%`。
   - **但把繁琐的 `7` 补丁砍到只剩 `2` 条极简规则**（`Core_4LawsCouplTurn`）：
     1. 一段加速结束时快线斜率别刚好尖刺见顶（峰顶稍微收圆 `<= 0.80`）；
     2. 回调谷底起来第一脚向上拐头就进，别拖到反复弹跳再上车（`post_vmin <= 0.05`）。
   - 结果源码从 `651 行 / 79 独参` 瘦身到 **`177 行 (-72.8%) / 32 独参 (-59.5%)`**，在 `5/10/20` 上：
     - `Focus Wait3R`: `1360` 笔 **`+442.88R (+25.13R)`**（扣掉最赢 1 单仍 `+425.62R` > Base!）
     - `StepBE`: **`+419.55R (+44.02R)`**
     - `Macro 240m~2d`: **`+48.47R (+34.72R)`**（`2d` 从 `-2.07R` 变 `+24.65R`）
     - 全9周期：`+491.34R (+59.84R)` | `Combo SharedK1`：**`+354.66R (+57.09R)`**
     - `DD`: `40.38R` | `Eq15%`: `+87.33%` | `Gold6 6/6, All12 8/12, 14Q +25/+33`（`0` 好卡丢失）。

---

## 3. 为什么今天 `3` 个极简核心全标 `DIAGNOSTIC_ONLY (0/3)`（守规矩不放水）
1. `Core_4LawsCouplTurn` **6 项事前硬门槛过了 5 项**，唯独第 `3` 项 **`Avg2t >= +0.4000R` 没过**（`+0.3256R`，因为单量从 `949` 放大到 `1360` 笔，多放出的 `433` 笔原生几乎打平 `-1.82R`，靠大周期和空位接力才多赚）。
2. **重要跨尺度规律**：`5/10/20` 和 `10/20/35` 不能用一套快线微锁硬拧！`crown<=0.80 + 首拐` 在 `5/10/20` 救了 `Eq15%`（`40% -> 87%`），在更平滑的 `10/20/35` 上反而误杀了 `+112.82R` 的直刺强势波（`Core_4Laws` 在 `10/20/35` 赚 `+243.89R`，远高于 `Base +121.62R` 和 `Core_4LawsCouplTurn +83.51R`）。
3. **作废方向**：
   - `Core_4Laws` / `Core_4LawsCoupl` 直接裸上 `5/10/20` 作废（回撤 `78~79R`, `Eq15` 只有 `41%`）。
   - 未经单笔质量筛选盲目放大笔数（`+433t = -1.82R`）也达不到 `0.40R+` 精选效率。

---

## 4. 锁定结果与下一步可选动作
- **当前无任何实盘或底座改动**（`Run 196` 保持未确认底座，`live_monitor/` 保持原封不动，`Val_Look=0, MT4_Look=0`）。
- **已验证可直接拿来走的洁净精简路径（需 ZPJ 点头才开下一轮）**：
  1. **路线 1（零风险瘦身：去 `all12` 重复 + 去 `polyfit` 抛物线）**：在保留 `Base` 其余全部承重防线（含 `rm_single` + 快线规则）的前提下，仅删掉 Run 200 实证纯冗余的 `NoAll12Dup` 与帮倒忙的 `NoMPolyPit`，观察 `5/10/20` 是否继续维持 `~+423R / DD 35.9R / Eq15 94% / ~0.40R` 且到 **MT4 金油** 或 **国内 `Val_Pre2025`（`2016~2024`）** 上表现是否更稳（外盘/盲测前必须先拿到 ZPJ 明确授权！）；
  2. **路线 2（大刀瘦身至 `177` 行）**：若愿意接受单量增 40%（`949->1360` 笔、单笔均 R `+0.33R` 换更高总收益 `+442.88R / StepBE +419.55R`），可把 `rm_single (NoUnwinM 守住的那 15 笔 -14R 烂单)` 加回 `Core_4LawsCouplTurn` 后去验证。
