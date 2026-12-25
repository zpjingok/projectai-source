# `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0` Construction Summary (`EV03_SUMMARY.md`)

```text
Work Order           = LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0
Exclusive Directory  = work/evo_ev03_fill_bridge_v1/
Highest Verdict      = FILL_BRIDGE_G0_PASS_PENDING_REVIEW / NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN / NEXT_NONE
Core Binding         = core_v2.0.0 (9/9 SHA-256 verified, EV02 PASS_LOCAL_REDTEAM)
Legacy core_v1       = BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED (executed = false)
Historical Footnote  = INC-E01-S2-01 (DCE.p retained, ev03_new_post_2023_exposure = 0)
Local Gitignored Big = work/evo_ev03_fill_bridge_v1/d_only_local/fills_diff.parquet (28963 rows, 998192 B, SHA-256: 8945c388b85a75bde351561689f1d3a1197d669b6548a745926b33a96b6a0fd6)
```

## 1. Key Engineering Verification Metrics (100% Derived from `evidence/*.json`)

- **Signal vs Account Reconciliation (`< 1704067200`, `D10`, `A2_SB1_MainTF`)**: `28963` signals -> `6425` account accepted / `22538` rejected (`coverage_pct = 100.000000%`, `unexplained_diff_count = 0`, `max_concurrent_held_symbols = 8`, `ADV-EV30-01` independent release enforced).
- **Exact `Decimal` Cash & Equity Conservation (`< 1e-9` CNY)**:
  - Real `< 2024` `D10` (`1t`, `6425` closed trades): `start = 1000000.00`, `end = 1112908.8120`, `realized_net = 112908.8120`, `decimal_residual = 0.0000 CNY`, `float64_kahan_residual = 0.000000000146 CNY` (`passed = True`).
  - Synthetic open-position fixture (`2` open positions, `end_unrealized = 10570.8 CNY != 0`): `decimal_residual = 0.00 CNY` (`passed = True`).
  - Sanitized ledger `evidence/account_ledger_sanitized.jsonl`: `1241596` bytes (`1.1841 MB < 1.5 MB`), SHA-256 `1f78559c24e5c8e44dc6813d1e16acd40cb658caa0646a790da86b6deb3af120`.
- **Dual-Mode `0t / 1t / 2t` Friction Monotonicity**:
  - Mode 1 (fixed path, `6425` trades): `PnL(0t) = 606738.8120 > PnL(1t) = 112908.8120 > PnL(2t) = -380921.1880` (`0` per-trade violations).
  - Mode 2 (full closed-loop): `n_trades(0t/1t/2t) = 6803 / 6425 / 5817`, `end_equity(0t/1t/2t) = 1662171.4132 / 1112908.8120 / 528979.9676`, `diverged_events(0t->1t / 1t->2t) = 5398 / 5304`, exact decomposition residual `= 0`.
- **Top-3 Worst Stop-Gap Overshoot & 7 Invariants**: `283` account gap-overshoot fills (worst extra loss `44800.0 CNY`, top 3 exported with full OHLC + `5m` slices + exact arithmetic); `12/12` synthetic twins passed; `6` legacy engine bugs cataloged statically (`0` copied); `7` uncertified actions explicitly locked.
- **Isolation, Trace, Determinism & Protection**: `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, raw audit events `1200` == logged trace lines `1198` + collapsed duplicates `2`; `seq_final_1 == seq_final_2` byte-identical `= True`; `PROTECTED_AFTER == PROTECTED_BEFORE` (`75` files, `0` mutations, `runs/evolution_ledger.jsonl = 319` lines).
- **Dual Budget Accounting (`ADV-RT-EV02-01` Aligned Denominators)**:
  - Formal `02b` Builder wall (conservative full assignment-to-seal): `18.8667 / 35.0000 min` (target `<= 25.00 min`; formal `02b` cap `<= 105.00 min`; prereg-to-seal `4.2000 min`); measured Python CPU: `0.010136 / 1.0000 core-h`; 2-core ceiling: `0.6289 / 7.0000 core-h`; peak RSS: `403.02 MiB`.
  - Formal Package `02` (`02a + 02b`): `61.0800 / 240.0000 min`, `2.0360 / 16.0000 core-h` (`118.9200 min` remaining after `60.00 min` Cloud Gemini reserve).
  - Ultra-Conservative Cumulative Package `02` (incl. `@9d260d72` sunk `87.85 min / 0.5202 core-h`): `148.9300 / 240.0000 min`, `2.5562 / 16.0000 core-h` (`31.0700 min` remaining before `60.00 min` Cloud Gemini reserve); `within_all_caps = True`.
