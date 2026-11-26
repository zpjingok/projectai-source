# `MT4-011` 事前实验方案：跨市场闭卷验证 `C8_MacroOrC2` `3m` 早段暴冲 `MA3` 离场（`MT4 H3+C1`）

## 1. 账本锁仓与边界（`D-69`）
- **开启区间**：复用已开启 `H3+C1`（`2023-01-01 00:00:00 ~ 2024-12-31 23:59:59`，`Look_Count: 10 -> 11`），其中 `3m` 闭盘数据实际覆盖 `C1`（`XAUUSD 22,630` 根、`OILUSD 29,004` 根；`USDCNH 3m` 为 `0` 根）。
- **硬锁封存**：`H1` / `H2`（仅允许 `< 2023-01-01` 前 `<= 600` 根作均线暖机，禁止发单）与 **`C2~C5`（`>= 2025-01-01`）严格 `0` 接触**（SQLite 只读硬件锁 + `vault_violations == 0`）。
- **零调参冻结模块**：直引 [`c8_macro_or_c2.py`](../../../../quant_lib/entries/s_curve/c8_macro_or_c2.py)、[`climax_orbit_fsm/v1.py`](../../../../quant_lib/regimes/climax_orbit_fsm/v1.py)、[`climax_ma3_exit/v2.py`](../../../../quant_lib/exits/climax_ma3_exit/v2.py)（`Base`, `EC4_Early6_Pre3R_MA3Cross`, `EC2_Early6_OppOrMA3`, `EC1_Early6_MA3Cross`），绝不因 MT4 结果回头修改国内或模块阈值。

## 2. 成本、风控与事前验收标准
- **双成本**：`XAUUSD`（`tick=0.10`, `2t=0.20`, `Harsh=0.35`）；`OILUSD`（`tick=0.015`, `2t=0.030`, `Harsh=0.050`）。每笔 `1R = 0.5%` 账户净值。
- **双物理止损门控**：`Stop8t`（`risk >= 8 * tick`）与 `U_Gate2_2t`（`risk >= 8 * tick` 且 `cost_2t / risk <= 0.18`）。
- **主裁定口径（`PASS` / `FAIL`）**：在主标尺 **`XAU_OIL | 3m`**（`C8_MacroOrC2` · `Wait3R_No48`，若 `U_Gate2_2t` `N >= 30` 取 `U_Gate2_2t`，否则取 `Stop8t`）：
  - **`PASS`**：`EC4_Early6_Pre3R_MA3Cross` 或 `EC2_Early6_OppOrMA3` 相对 `Base` 必须同时满足 **`Δ2t_R > 0` 且 `ΔHarsh_R > 0`**、自身总 `2t 净R > 0` 且 `MaxDD` 不劣化；
  - 其余任意情况判 **`FAIL`**，如实落盘，严禁事后切口径改判。
- **独立闭卷复验**：结案后由全新上下文 `self` 子代理用 `.tmp/` 脚本独立核查 SQLite 锁、冻结 `sha12`、主标尺重算 `0` 差、`core_v1 17/17 OK` 与 `report_num_verify=True` 后删除 `.tmp/`。
