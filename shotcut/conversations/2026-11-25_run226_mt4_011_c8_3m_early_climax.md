# 会话结论记录：`Run 226` + `MT4-011` (`C8 3m` 仅限超短早段暴冲 `MA3` 离场) & 选项 2 放弃

- **日期**：`2026-11-25`
- **主线分支**：接续 `Run 225`（[`2026-11-25_run225_early_climax_ma3_exit.md`](2026-11-25_run225_early_climax_ma3_exit.md)），执行 ZPJ **`"1 ok 2 no"`** 决议。

## 1. 已锁定决议（不可含糊）
1. **`1 ok` — 严格路由至 `C8 3m` 并跨国内外交叉裁判**：将 `100% MA3` 早段暴冲离场（`EC4_Early6_Pre3R_MA3Cross` / `EC2_Early6_OppOrMA3`）严格限制在 `C8_MacroOrC2` `3m` 周期（`>=5m` 保持 `Base`），同时在**国内**（`Run 226` 深度稳健审计 + 截点后前向 + `10` 周期路由组合）与**外盘闭卷 `MT4 H3+C1`**（`MT4-011` `XAUUSD + OILUSD 3m`）实证裁判。
2. **`2 no` — 明确放弃 / 不再推进选项 2**：`10m~60m` 改测 `CX4_RatchetBar` 棘轮或 `50/50` 分批落袋方案**正式作废不追**（已同步记入 `FINDINGS.md F-165` 与 `STRATEGY_ROSTER.md`）。
3. **最终去留结论**：因国内 `3m` 虽全口径稳健正增且前向亦正，但**外盘 `MT4-011` 闭卷全线 `FAIL`**（且国内原始 `C8_MacroOrC2 3m` 对 `RS` 仍为负），**决定 `scurve_c8_3m_early_climax_v1` 不接入正式影子、预备役与 `live_monitor/`**，留在 `quant_lib/` 研究归档；全部既有冻结配置与实盘均零改动。

## 2. 资产路径与验证哈希（均保持冻结）
- **新增 / 复用核心模块**：
  - [`quant_lib/entries/s_curve/c8_macro_or_c2.py`](../../quant_lib/entries/s_curve/c8_macro_or_c2.py) (`sha12=bccec0658455`，纯 `stdlib + numpy + quant_lib`，零 `e08_backtest`/日历/`exits`；`test_c8_macro_or_c2.py` **`3/3 OK`**)
  - [`quant_lib/strategies/scurve_c8_3m_early_climax_v1.py`](../../quant_lib/strategies/scurve_c8_3m_early_climax_v1.py) (`sha12=1044bf70f3c0`，`3m -> EC4_Early6_Pre3R_MA3Cross`, `>=5m -> Base`)
  - 既有冻结底座零修改：`v3_unified.py` (`eaa55dc5a5ad`)、`single_ma_s_fsm/v1.py` (`eb60a34b80cd`)、`consolidation_breakout_fsm/v1.py` (`f22a3c27aa65`)、`climax_orbit_fsm/v1.py` (`98a084946e26`)、`climax_ma3_exit/v1.py` (`b47dfe62d641`)、`climax_ma3_exit/v2.py` (`a7a2ffbc4430`)
- **实验报告与 JSON**：
  - `Run 226`：[`report.md`](../../quant_lib/backtests/2026-11-25_226_c8_3m_routed_audit_and_fwd_ag_explore/report.md) · [`results.json`](../../quant_lib/backtests/2026-11-25_226_c8_3m_routed_audit_and_fwd_ag_explore/results.json)
  - `MT4-011`：[`report.md`](../../e08_backtest/runs/mt4_runs/2026-11-25_MT4-011_c8_3m_early_climax_h3_c1_ag/report.md) · [`results_mt4_011.json`](../../e08_backtest/runs/mt4_runs/2026-11-25_MT4-011_c8_3m_early_climax_h3_c1_ag/results_mt4_011.json)

## 3. 关键硬数据与必须记住的 Caveats
- **`Run 226`（国内 `15` 主连 · `Val_Look=0, MT4_Look=0` · `135.83s` · `report_num_verify=True` · `C8_3M_EC_ROBUST_POSITIVE`）**：
  - **设计段 `3m`（`2026-06/07 ~ 11-20`，中位切分 `2026-09-18 05:57`）**：
    - `C8_MacroOrC2 Wait3R_No48`：`Base 816t +83.85R (DD 55.57R, PF 1.13)` → **`EC4 818t +100.21R (+16.36R, DD 41.08R, Eq15 +19.42%, PF 1.16)`** / **`EC2 821t +105.05R (+21.20R, DD 39.78R, Eq15 +21.02%, PF 1.17)`**。`LowCost6 (+50.57->+54.04/+59.09R)`、`Other9 (+33.28->+46.16/+45.96R)`、`H1 (+83.69->+83.82/+85.17R)`、`H2 (+0.16->+16.39/+19.87R)`、`Drop1Sym (去 CFFEX.IM: +52.41->+69.49/+74.09R)` **全部正增**。`StepBE`：`Base +61.48R -> EC4 +69.94R (+8.46R)`、`EC2 +61.26R (-0.22R)`。
    - **重要限制**：`C8_MacroOrC2` 原始 `3m` 对 `20`-seed `RS` 依然为负（`z=-0.79..-1.76, 0~5/20`）；仅窄池 **`C8_3mC2Only`** 胜随机（`StepBE EC4 119t +48.10R, +0.4042R/t, z=+1.97, 20/20 RS`；`Wait3R EC4 112t +42.96R, z=+1.50, 16/20 RS`）。
  - **截点后零调参前向 `3m`（`2026-11-20 10:03 ~ 2026-11-26 10:27`, `7,209` 棒）**：`Wait3R Base 47t/+7.36R (DD 20.51R) -> EC4 50t/+12.72R (+5.36R, DD 13.20R)` / `EC2 +12.99R`；`StepBE Base 54t/+7.77R -> EC4 56t/+13.08R (+5.31R, DD 13.93R)` / `EC2 +15.70R`。
  - **`10` 周期路由组合**：`Excl_15m Wait3R` 从 `All_Base +739.26R (DD 77.20R, Eq15 +76.25%)` 升至 **`Routed_3mEC4 +755.62R (+16.36R)`** / **`Routed_3mEC2 +760.46R (+21.20R, Eq15 +78.43%, ShK1 +133.08R DD 40.03R)`**，而全周期均挂 `EC4` 反降至 `+722.00R (-17.26R)`。
- **`MT4-011`（外盘 `H3+C1 Look: 10->11`, `H1/H2/C2~C5=0` · `143.27s` · `report_num_verify=True` · `FAIL`）**：
  - 数据：`XAUUSD 3m 22,630` 棒（`2024-08-01~10-23`）、`OILUSD 3m 29,004` 棒（`2024-07-26~10-24`），`vault_violations=0, trunc_diffs=0, mirror_diffs=0`。
  - **主标尺 `XAU_OIL|3m|C8_MacroOrC2|U_Gate2_2t|Wait3R_No48`**：`Base 245t -14.87R / Harsh -28.84R (DD 39.23R)` → `EC4 252t -22.68R (-7.81R) / Harsh -37.00R (DD 39.96R, RS z=-1.02)`、`EC2 260t -23.61R (-8.74R) / Harsh -38.44R`。`Stop8t` 与 `StepBE` 全组合亦均劣于 `Base`（`-5.17R ~ -15.13R`）。
  - **品种拆解（`U_Gate2_2t Wait3R`）**：**`OILUSD Base +10.73R (Harsh +3.39R) -> EC4 +4.22R (-6.51R) / EC2 +3.86R (-6.87R)`**；`XAUUSD Base -25.60R -> EC4 -26.91R (-1.31R) / EC2 -27.47R (-1.87R)`。仅窄诊断池 `3mC2Only`（`51~58t`）微增 `+1.89R`。
  - **独立子代理闭卷复验（[`149acd33`](conversation://149acd33-295d-436c-9ca4-b78749a27b09)）**：`PASS` — 直读 SQLite 重算 `32` 个评价单元与 `results_mt4_011.json` 差 `0` 笔 / `0.00000000` R，`core_v1 17/17 OK`，`.tmp/` 已清空。

## 4. 下一步
- 本条 `C8 3m + 早段 MA3` 支线已闭环归档，选项 2 已放弃；若 ZPJ 后续需要继续在 `regimes/` 建立“爆拉/爆跌 vs 慢推 `S->MA轨道`”通用研判（如先做纯 `3mC2Only` 小仓原型或转向其他方向），等待 ZPJ 新指令再开新轮。
