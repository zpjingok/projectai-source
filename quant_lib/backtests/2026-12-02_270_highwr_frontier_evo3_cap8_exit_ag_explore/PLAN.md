# Run 270 实验方案 (`PLAN.md`): 胜率体感拆解、去 `3m/5m` 高胜率离场前沿与 `EVO3_Solo` 全账户 `Cap8` 实证 (`explore` · `exit`)

## 1. 研究目标与宪法锁
- **背景**：ZPJ 在 `Run 265` 结案后指出 `A0_Base_X0` (`ROUTED_v2 × X0_StepBE_Base`) 账面 `WR_2t = 31.42%` 体感偏低，并拍板 **`A+B`**：
  - **Axis A（体感拆解 + 高胜率离场前沿）**：
    1. 对锁定的 `ROUTED_v2` 与 `EVO3_Solo` 在 `All 8TF (3m..1d 去 15m)` 与 `MidBig 6TF (10m..1d 去 3m/5m/15m)` 两个周期域上，逐笔拆解真实盈亏体感四档：
       - **真赢单**：`net_2t_r > +0.05R`
       - **保本/微亏平推单**：`-0.25R <= net_2t_r <= +0.05R`（打保本但被滑点吞掉或微盈微亏）
       - **中途减损小亏单**：`-0.80R < net_2t_r < -0.25R`
       - **真打满止损单**：`net_2t_r <= -0.80R`
       并统计**非实质止损率（`net_2t_r >= -0.25R`）**、**真止损率（`<= -0.80R`）**、**最大连续账面亏（`<=0`）**、**最大连续真止损（`<=-0.80R`）**及**盈亏比（AvgWin / |AvgLoss|）**。
    2. 在零修改任何冻结入场/状态/离场模块的前提下，仅在本次回测脚本沙盒内检验 8 档纯 1 手全进全出离场前沿（同批入场单、同 `risk_denom`、同 `1t / D57 / 2t` 成本）：
       - `X0_StepBE_Base`：现役肥尾基准（冻结）
       - `DS1_DualSpeed_RunnerHold_BurstHarvest`：现役双速平衡基准（冻结）
       - `DS3_UltraWR_BE065_FastLock`：现役早锁快收（`+0.65R` 锁 `be_net = entry + max(0.10R, 2t)`，冻结）
       - `DS4_ProfitLock_065_NetPos`（纯 2t-覆盖保本对照）：与 `DS3` 完全同逻辑，**仅将保护位由 `max(0.10R, 2t)` 升级为 `pure_2t_price + max(0.12R, 1t)`**（确保一旦打到保护位，扣完双边 `2t` 成本后仍为严格正收益，检验 `DS3` 扣 2t 胜率掉 14% 是否纯因保护位过贴成本）
       - `DS5_ProfitLock_085_NetPos`：触发线放宽至 `+0.85R`，保护位锁 `pure_2t_price + max(0.15R, 1t)`，给行情更大呼吸空间再锁净赚，兼顾肥尾与高胜率
       - `TP_10R_BE065`（固定 `+1.0R` 限价止盈 + `+0.65R` 锁净赚保护位）：纯 1:1 高胜率短线对照
       - `TP_15R_BE065`（固定 `+1.5R` 限价止盈 + `+0.65R` 锁净赚保护位）：1.5:1 平衡短线对照
       - `TP_20R_BE080`（固定 `+2.0R` 限价止盈 + `+0.80R` 锁净赚保护位）：2:1 波段止盈对照
  - **Axis B（`EVO3_Solo` 与 `ROUTED_v2` 全账户 `Cap8` 实证）**：
    - 在 `All 8TF` 与 `MidBig 6TF (10m..1d)` 两大域上，对 `EVO3_Solo` 与 `ROUTED_v2` × 全部 8 档离场，输出 `Per-TF K=1`、`Global K=1`、`100W Cap8` 三口径完整 `D-81` 指标（`N / 年均笔数 / WR_1t / WR_2t / 真止损率 / 最大连亏 / Net_1t / Net_D57 / Net_2t / MaxDD / MAR / ExTop2 / 品种中位R / 正品种数 / Blocked-Signal Shadow R / H1 & H2`）及 **20 种子同离场随机对照 `z`**。
- **数据锁**：`Design_2025_2026 ONLY`（`_strict_close_ts ∈ [1735689600, 1796169600]`，`SPLIT_2026_TS = 1767225600`），`15` 标准品种（彻底剔除 `SHFE.au / SHFE.ag`），活跃 `8` 周期（`3m, 5m, 10m, 30m, 60m, 120m, 240m, 1d` 跳过 `15m`）；**`Val_Look=0, MT4_Look=0`**。
- **冻结模块锁**：全部 `12` 个冻结 `.py` 模块零改动（脚本内执行 SHA12 自动核验）；与 `Run 263 / Run 265` 基线（`ROUTED_v2 × X0_StepBE` `Per-TF +632.85R / Global K=1 +263.98R / Cap8 +502.88R`、`EVO3_Solo × DS3 Per-TF +355.73R`）执行 `0.00R` 对账。

## 2. 预登记假说与失败标准
1. **`H_WR1_X0_BE_Illusion`**：在 `ROUTED_v2 × X0_StepBE`（`All 8TF`）账面 `68.58%` 输单中，真正打满止损（`net_2t_r <= -0.80R`）的比例低于 `45%`（即至少 `20%+` 属于保本平推或半损微亏，说明低账面胜率主要来自保本回吐而非入场瞎猜）。
2. **`H_WR2_ProfitLock_50Pct_Positive`**：在去 `3m/5m` 的 `MidBig 6TF (10m..1d)` 上，至少有 1 个高胜率离场方案（`DS3 / DS4 / DS5 / TP_*`）在 `EVO3_Solo` 或 `ROUTED_v2` 的 **`100W Cap8`** 口径下同时满足：**`WR_2t >= 50.0%`**、**`Net_2t_R >= +150.0R`**、**`H1_2t_R > 0` 且 `H2_2t_R > 0`**、**`MAR_R >= 3.0`**、**`ExTop2_R > 0`**、**`pos_syms >= 10/15`**。
3. **`H_WR3_EVO3_DS3_Cap8_Viable`**：在 `100W Cap8` 账户下，`EVO3_Solo × DS3`（或 `DS4/DS5`）在 `All 8TF` 或 `MidBig 6TF` 上实现 `WR_2t >= 48.0%`、`Net_2t_R >= +200.0R`、`MAR_R >= 3.0`、`ExTop2_R >= +80.0R`，且相对 20 种子同离场随机 `z >= +2.0`。
4. **`H_WR4_FixedTP_Vs_ProfitLock`**：验证“纯固定止盈 `TP_10R/15R/20R`”与“早锁净赚+保留肥尾 `DS4/DS5`”的优劣——若固定止盈净利显著弱于 `DS4/DS5`（落后 `> 20%`），则证伪纯固定止盈，确认“早锁正收益 + 留尾”才是期货高胜率正解。

## 3. 验收与后续动作
- 本轮为 `explore` 探索轮，不修改 `live_monitor/` 与 `knowledge/STRATEGY_ROSTER.md`，不触碰 `Val_Pre2025`。
- 结案后由脚本生成 `result.json` 与 `report.md`，通过 `verify_report_numbers_in_json`、`12/12` 冻结 SHA12 校验、`Run 265/263` `0.00R` 对账与 `core_v1` `17/17` 单测，再交 ZPJ 拍板进入闭卷验证或模块升级。
