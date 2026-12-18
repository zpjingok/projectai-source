# `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0` Engineering Qualification Report

- **Work Order**: `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0` (`G0` Real-Contract Fill Bridge & Dual-Layer Cash/Equity Ledger)
- **Highest Allowed Self-Reported Conclusion**: `FILL_BRIDGE_G0_PASS_PENDING_REVIEW / NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN / NEXT_NONE`
- **Certified Upstream Binding**: `core_v2.0.0` (`9/9` verified, `EV02_REVIEW.zip` SHA-256 `b1e60f2c0db42598e375af87b9dc609cade7f8b3b964c5141c9647ac2f522afd`, RedTeam `PASS_LOCAL_REDTEAM (17/17, 0 locked-domain opens)`), `01c` `331` `< 2024` `D10` segments (`EV01_01C_REVIEW.zip` SHA-256 `23e51bd7222b240d11d9d2bf848079d16471695ca3f00caadba3c4d0633aad90`), `E01` `A2_SB1_MainTF` signal-identity index (`d0dd6723f28593730c1a97cbbd0773ca41ecdb3b28281e9f623626cdabcbc429`).
- **Legacy & Incident Boundary**: Legacy `test_core_v1.py` remains `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` (`executed = false`); `DCE.p` historical footnote `INC-E01-S2-01` retained (`new_post_2023_exposure = 0`).

---

## 1. Signal Layer vs Account Layer Dual-Layer Reconciliation (`< 1704067200`, `D10`, `A2_SB1_MainTF`)

- **Total Frozen Signals Evaluated**: `28963` (`signal_alignment_exact = 28963`, `signal_alignment_mismatches = 0`, `max_signal_close_ts = 1703862000 < 1704067200`)
- **Account Layer Accepted / Rejected**: `6425` accepted / `22538` rejected (`coverage_pct = 100.000000%`, `unexplained_diff_count = 0`, `max_concurrent_held_symbols = 8`)
- **Local Gitignored Row-Level Table (`d_only_local/fills_diff.parquet`)**: `28963` rows, `998192` bytes, SHA-256 `8945c388b85a75bde351561689f1d3a1197d669b6548a745926b33a96b6a0fd6` (excluded from Git & `EV03_REVIEW.zip`).

| Mutually Exclusive Reason Code | Count | Share (%) |
| :--- | ---: | ---: |
| `ACC_FILLED` | `6425` | `22.1835%` |
| `REJ_ENTRY_LIMIT_LOCK` | `43` | `0.1485%` |
| `REJ_INSUFFICIENT_CASH_MARGIN` | `0` | `0.0000%` |
| `REJ_MISSING_CAUSAL_ATR14` | `0` | `0.0000%` |
| `REJ_PORTFOLIO_MAX_CONCURRENT_POS` | `46` | `0.1588%` |
| `REJ_ROLL_OR_CUTOFF_NO_NEXT_BAR` | `68` | `0.2348%` |
| `REJ_SAME_SYMBOL_CONCURRENT_OPEN` | `18334` | `63.3015%` |
| `REJ_SESSION_TAIL_ROLLOVER_BOUNDARY` | `51` | `0.1761%` |
| `REJ_SIZE_LT_1_LOT` | `3996` | `13.7969%` |

---

## 2. Exact `Decimal` Cash & Equity Conservation (`< 1e-9` CNY Residual)

| Ledger Scope | Closed Trades | Open Pos | Start Equity (CNY) | Sum Realized Net (CNY) | End Unrealized (CNY) | End Equity (CNY) | Decimal Residual (CNY) | Float64 Kahan Residual (CNY) | Pass |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| Real `< 2024` `D10` Primary (`1t`) | `6425` | `0` | `1000000.00` | `112908.8120` | `0` | `1112908.8120` | `0.0000` | `0.000000000146` | `True` |
| Synthetic Open-Position Fixture (`unrealized != 0`) | `2` | `2` | `1000000.00` | `-2322.0` | `10570.8` | `1008248.80` | `0.00` | `0.000000000047` | `True` |

- **Sanitized Per-Trade Ledger**: `evidence/account_ledger_sanitized.jsonl` (`6425` trades, `1241596` bytes = `1.1841 MB < 1.5 MB`, SHA-256 `1f78559c24e5c8e44dc6813d1e16acd40cb658caa0646a790da86b6deb3af120`).
- **Per-Trade Max Residuals (Real `1t`)**: `max_trade_pnl_residual = 0 CNY`, `max_trade_cash_residual = 0 CNY`, `max_fee_buffer_residual = 0 CNY`.

---

## 3. Dual-Mode `0t / 1t / 2t` Friction Monotonicity & Path Divergence

### 3.1 Mode 1 — Fixed Order & Fill Path (`6425` identical trades, `0` per-trade violations)

| Friction Level | Gross PnL (CNY) | Fee `1.2x` (CNY) | Slippage (CNY) | Total Cost (CNY) | Net PnL (CNY) | End Equity (CNY) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `0t` | `784100.0` | `177361.1880` | `0.0` | `177361.1880` | `606738.8120` | `1606738.8120` |
| `1t` | `784100.0` | `177361.1880` | `493830.0` | `671191.1880` | `112908.8120` | `1112908.8120` |
| `2t` | `784100.0` | `177361.1880` | `987660.0` | `1165021.1880` | `-380921.1880` | `619078.8120` |

- Mode 1 strict monotonicity `PnL(0t) > PnL(1t) > PnL(2t)`: **`True`** (`per_trade_pnl_violations = 0`, `per_trade_cost_violations = 0`).

### 3.2 Mode 2 — Full Closed-Loop Dynamic Equity-Linked Replay (`0t / 1t / 2t`)

| Friction Level | Accepted Trades | `REJ_SIZE_LT_1_LOT` | Total Fee (CNY) | Total Slippage (CNY) | Realized Net PnL (CNY) | End Equity (CNY) | Conserved |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `0t` | `6803` | `2246` | `236448.5868` | `0.0` | `662171.4132` | `1662171.4132` | `True` |
| `1t` | `6425` | `3996` | `177361.1880` | `493830.0` | `112908.8120` | `1112908.8120` | `True` |
| `2t` | `5817` | `6699` | `120330.0324` | `650060.0` | `-471020.0324` | `528979.9676` | `True` |

- **Pairwise Delta Decomposition (`total_delta == direct_friction_delta_mode1 + path_divergence_delta`, residual `= 0`)**:
  - `0t -> 1t`: `total_delta = -549262.6012 CNY` = `direct_mode1 (-493830.0000)` + `path_divergence (-55432.6012)` | diverged events = `5398` (`lot_changed = 4306`, `only_0t = 735`, `only_1t = 357`, residual `0.0000`).
  - `1t -> 2t`: `total_delta = -583928.8444 CNY` = `direct_mode1 (-493830.0000)` + `path_divergence (-90098.8444)` | diverged events = `5304` (`lot_changed = 3884`, `only_1t = 1014`, `only_2t = 406`, residual `0.0000`).
  - Mode 2 `end_equity(0t) > end_equity(1t) > end_equity(2t)`: **`True`**; `path_divergence_observed`: **`True`**.

---

## 4. Top-3 Worst Stop-Gap Overshoot Fills (Hand-Verifiable Exact Arithmetic)

- Total account-layer `sl_gap_overshoot` fills: `283` (`all_filled_at_actual_gap_open_never_idealized_sl = True`).

| Rank | Trade ID | Contract (`TF`) | Side | Lots | Mult / Tick | Entry | Active SL | Gap Open Fill | Overshoot Ticks | Extra Loss vs Ideal SL (CNY) | Actual Net PnL (CNY) |
| ---: | :--- | :--- | ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `1` | `T006183` | `INE.sc2311` (`30m`) | `1` | `1` | `1000 / 0.1` | `718.9` | `713.3` | `668.5` | `448` | `44800.0` | `-50548.00` |
| `2` | `T005099` | `DCE.p2301` (`30m`) | `-1` | `4` | `10 / 2.0` | `7102.0` | `7204.0` | `7748.0` | `272` | `21760.0` | `-25944.00` |
| `3` | `T000802` | `SHFE.ni1709` (`30m`) | `1` | `7` | `1 / 10.0` | `86540.0` | `85990.0` | `84850.0` | `114` | `7980.0` | `-11950.40` |

---

## 5. All 7 Extreme & Friction Invariants (Real `< 2024` `D10` + `12/12` Synthetic Twins)

- **(a) Dual-Mode `0t/1t/2t` Monotonicity**: Mode 1 `passed = True` (`0` violations); Mode 2 `passed = True` (`path_divergence_observed = True`); Synthetic Twin `passed = True`.
- **(b) Close-Today (`平今`) vs Close-Overnight (`平昨`) & `1.2x` Buffer**: Account `CLOSE_TODAY = 2509`, `CLOSE_OVERNIGHT = 3916`, `3RD` provisional fee trades = `2051` (`CZCE.SA / DCE.jm / DCE.lh / DCE.p` tagged), `ADV-02B-RT-02` `max(fee_intraday, fee_overnight) * 1.2` sizing enforced (incl. `DCE.lh` `49.536 > 33.024 CNY`); Synthetic Twin `passed = True`.
- **(c) Stop Gap Overshoot**: Signal-layer `sl_gap_overshoot = 1467`, Account-layer `= 283`, worst extra loss `= 44800.0 CNY`; Synthetic Twin `passed = True`.
- **(d) Same-Bar Dual-Touch (`5m` Sub-Bar Walk + Conservative/Optimistic Bounds)**: Signal dual-touch `= 53`, Account dual-touch `= 12` (`ambig/missing_5m = 1`), Conservative Primary Net `= 112908.8120 CNY` vs Optimistic Upper Bound `= 118728.8120 CNY` (spread `= 5820.0000 CNY`); `5m` sub-bar segments `= 330/331` (missing: `CZCE.OI701|2016-07-13|2016-11-25`); Synthetic Twin `passed = True`.
- **(e) Intraday Protective Stop / Breakeven Ordering (`bar k -> bar k+1`)**: Signal BE armed `= 12660`, same-bar BE+stop tested with zero retroactive immunity `= 132`, Account protective BE exits `= 1424`; Synthetic Twin `passed = True`.
- **(f) 1-Lot Integer Boundary**: Account `REJ_SIZE_LT_1_LOT = 3996`, exact `1`-lot trades `= 1665`, margin-capped trades `= 0`, `zero_fractional_lots_verified = True`; Synthetic Twin `passed = True`.
- **(g) Late Fill / Limit-Lock / Tail-Bar & Forced Rollover Settlement**: `REJ_ENTRY_LIMIT_LOCK = 43`, `REJ_SESSION_TAIL_ROLLOVER_BOUNDARY = 51`, `REJ_ROLL_OR_CUTOFF_NO_NEXT_BAR = 68`, Account forced rollover on OLD contract `= 82`, `cross_contract_price_stitching_count = 0`; Synthetic Twin `passed = True`.

---

## 6. Action Certification Boundary & Legacy Engine Bugs Catalog (Static Only, Never Copied)

- **Certified `G0` Engineering Actions (`6`)**: `SINGLE_SLOT_REAL_CONTRACT_ENTRY_NEXT_OPEN`, `INTEGER_LOT_CONSERVATIVE_SIZING_FLOOR`, `EXACT_DECIMAL_CASH_EQUITY_LEDGER_WITH_CLOSE_TODAY_OVERNIGHT_FEES`, `STOP_GAP_OPEN_FILL_AND_5M_DUAL_TOUCH_CONSERVATIVE_OPTIMISTIC_BOUNDS`, `NEXT_BAR_PROTECTIVE_BREAKEVEN_STOP_UPDATE`, `HARD_FORCED_ROLLOVER_SETTLEMENT_OLD_CONTRACT`
- **Blocked / Uncertified Actions (`7`, remain LOCKED)**: `REOPEN_SAME_WAVE`, `ADD_PROTECTED`, `SPLIT_SLEEVE`, `PARTIAL_SCALE_OUT_MULTI_LEG`, `CROSS_CONTRACT_POSITION_CARRY_OR_PRICE_STITCHING`, `LIVE_MONITOR_PRODUCTION_CUTOVER`, `STRATEGY_PROMOTION_V41_OR_A31_A35_OR_U20_CP3`

| Bug ID | Legacy Source | Static Detection | Disposition in New `fill_bridge` |
| :--- | :--- | :---: | :--- |
| `BUG-LEG-01` | `e08_backtest/core_v1/sim.py` | `True` | NOT_COPIED — replaced by chronological 5m sub-bar walk with explicit conservative primary (SL-first) + optimistic upper bound (TP-first) and strict bar k->k+1 protective stop ordering. |
| `BUG-LEG-02` | `e08_backtest/core_v1/sim.py` | `True` | NOT_COPIED — replaced by exact Decimal CNY cash/equity ledger with exchange settlement-day close-today/overnight fees, 1.2x buffer, and < 1e-9 CNY conservation. |
| `BUG-LEG-03` | `e08_backtest/core_v1/portfolio.py` | `True` | NOT_COPIED — zero 2026 constants, `core_v2.0.0` `< 1704067200` hard lock, per-symbol independent `held_symbols` release, and conservative integer-lot sizing (`ADV-02B-RT-02`). |
| `BUG-LEG-04` | `e08_backtest/core_v1/tests/test_core_v1.py` | `True` | NOT_COPIED — legacy suite never executed; EV03 binds exclusively to certified `core_v2.0.0`. |
| `BUG-LEG-05` | `work/e01_data_bridge_v1/evidence/fill_bridge_g0_audit.json (legacy data_guard 1t preset)` | `True` | NOT_COPIED — exact decoupled Decimal fee + slippage legs verified strictly monotonic (`0 < cost(0t) < cost(1t) < cost(2t)`). |
| `BUG-LEG-06` | `quant_lib/self_learner/portfolio_sim.py (documented in D1.2 §4/§7, NOT opened at runtime)` | `True` | NOT_COPIED — strict integer-lot flooring, reject `< 1 lot`, zero fractional lots, and exact Decimal CNY ledger conservation. |

---

## 7. Hard Isolation, Audit Trace Reconciliation (`ADV-RT-EV02-03`), Determinism & Budget

- **Market Data & Clock Boundaries**: `segments_processed = 331`, `parquet_reads = 662`, `total_rows_materialized = 18221023`, `post_2023_rows = 0`, `non_d10_rows = 0`, `volume_or_oi_projected = False`, `max_close_ts_shanghai = 1703862000 < 1704067200`, `ADV-01C-RT-01 pairs checked = 26443` (`violations = 0`), `ADV-02A-RT-03 bars checked = 870233` (`missing = 0`).
- **Parent + Subprocess Audit Trace (`ADV-02A-RT-01` + `ADV-RT-EV02-03`)**: Raw audit events `= 1200` (`parent = 53`, `subprocess = 1147`) == logged trace lines `= 1198` (`parent = 52`, `subprocess = 1146`) + collapsed runtime duplicates `= 2`; `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `unauthorized_production_opens = 0`, `network_allowed_count = 0`, `all_subprocess_lines_distinct_pid = True`.
- **AST Static + Dynamic Isolation (`ADV-02A-RT-05`)**: `14` `.py` files checked, `violation_count = 0`, `passed = True`.
- **Dual-Run Determinism**: `seq_final_1 == seq_final_2` byte-identical across all deterministic evidence artifacts = **`True`**.
- **1% Pilot Extrapolation (`seq=1`)**: `4/331` segments (`1.21%`), measured `1.0288 s` -> extrapolated full wall `1.4189 min`, CPU `0.013206 core-h`, `within_budget_gate = True`.
- **Read-Only Protection (`PROTECTED_AFTER == PROTECTED_BEFORE`)**: `75` files byte-identical, `mutations_count = 0`, `core_v1_frozen_sha256_verified = 11/11`, `evolution_ledger_line_count = 319`, `superseded_drafts_content_read = False`.
- **Budget Compliance (Dual Accounting, `ADV-RT-EV02-01` Aligned Denominators)**: Formal `02b` Builder full assignment-to-seal wall `18.8667 / 35.0000 min` (target `<= 25.00 min`, formal `02b` cap `<= 105.00 min`, prereg-to-seal `4.2000 min`), measured Python CPU `0.010136 / 1.0000 core-h`, 2-core conservative ceiling `0.6289 / 7.0000 core-h`; Formal Package `02` (`02a+02b`) `61.0800 / 240.00 min` (`2.0360 / 16.0000 core-h`); Ultra-Conservative Cumulative Package `02` incl. `@9d260d72` sunk `148.9300 / 180.00 min` local cap (`31.0700 min` remaining before `60.00 min` Cloud Gemini reserve), `within_all_caps = True`.
