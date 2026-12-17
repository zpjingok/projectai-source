# E01 Step 1 Engineering Changelog

## 2026-12-16 · v1.0-step1-protocol-lock
- Locked `PROTOCOL.json`, `AUTHORIZATION.md`, `INPUT_MANIFEST.json`, `EXPOSURE.json`, `PROTECTED_BEFORE.json`, and `ATTEMPT_LEDGER.jsonl` strictly for `E01 Step 1` (`[x] Step 1 / [ ] Step 2 / [ ] Step 3`).
- Incorporated Gemini's 2 non-blocking Step 1 reminders verbatim:
  1. Dual-column right-open maturity cutoff check on outcome tables (`signal_close_ts < 1704067200` AND `outcome_end_ts / h_end_ts_H* / e1_exit_ts < 1704067200`) to exclude late-Dec-2023 entries maturing into 2024.
  2. Per-source physical timestamp encoding registry (Shanghai wall-clock sec `< 1704067200`, UTC nanosec `< 1704038400_000_000_000`, UTC sec `< 1704038400`, and `trading_day` night-session boundary check for `2023-12-29` Friday night session).
- Built zero-third-party-dep pure-Python `e01_contracts.py` (`OBS-01` rational audit, `OBS-02` cross-arch tolerance comparator, 5-sentinel pre-load guards, ZIP/NPY header-only verifier) and `e01_verify.py` so cloud Gemini can run full code/synthetic replay (`CODE_AND_SYNTHETIC_FULL_REPLAY`) cleanly on any Python 3.9+ environment.
