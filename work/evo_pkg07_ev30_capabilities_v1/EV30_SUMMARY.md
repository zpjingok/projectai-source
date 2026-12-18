# `EV30` Summary — Container `4B` / Package `07` (`Pure G0`)

- **Verdict (Self-Report):** `EV30_CAPABILITY_MATRIX_G0_PENDING_REVIEW` (`6/6` independent capability stamps certified; `CALIBRATION_NOT_RUN`; `NO_STRATEGY_EVALUATION`; `NEXT_NONE`).
- **`LEGACY_COMPAT` Parity vs `EV03`:** `28963/28963` signals, `6425/6425` trades, `1906/1906` trading days, `9/9` reject reasons, end equity `1112908.8120 == 1112908.8120` CNY (`0` mismatches, `< 1e-9` CNY exact Decimal conservation).
- **Mandatory Counterexamples (`T10..T14`, `G-NEW-02`, `X05`, `L704`, advisories):** `10/10 PASS` (fingerprint `19c3f566572858b2`).
- **Isolation & Pure G0 Ledger:** `locked = 0`, `repo_other = 0`, `network = 0`, `stage_sum == trace_total_events = 1229`, `max_close_ts = 1703862000 < 1704067200`, `runs/evolution_ledger.jsonl` byte-identical (`335` lines, `232902` B, `b72ff18d13b7970c`).
- **Budget:** Builder wall `16.4167 / 120.0 min` (`0.006183 / 8.0 core-h`), peak RSS `416.09 MiB`, `within_all_caps = True`.
