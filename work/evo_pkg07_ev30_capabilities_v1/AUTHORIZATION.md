# Work Order Authorization (`LC5-EVO-D1.2 / D-88 CP-4 / Container 4B / Package 07 · EV30 Pure G0`)

- **Work Order:** `Container 4B` — Package `07` (`EV30` Account Action & Risk Capability Matrix · Pure `G0`)
- **Authority Source:** `LC5-EVO-D1.2` (`§7.1`, `EV30` L414–443, `§8.2`, `§9.3` L700/L704) + `D-88` `CP-4` Coordinator Brief (`#39`)
- **Exclusive Write Sandbox:** `work/evo_pkg07_ev30_capabilities_v1/`
- **Pure G0 Ledger Lock:** `runs/evolution_ledger.jsonl` is 100% read-only (`335` lines, `232,902` B, SHA-256 `b72ff18d13b7970c48743d97f97507e881ee46f8a21055a2119c2bc498ecaa31`); all EV30 attempts are recorded exclusively in `ATTEMPT_LEDGER.jsonl`.
- **Read-Only Protected Domains:** `e08_backtest/core_v1/**` (`11/11` `FROZEN.sha256`, `test_core_v1.py` NEVER run), `quant_lib/self_learner/portfolio_sim.py` (static read-only text audit ONLY, NEVER imported/opened at runtime), `knowledge/**`, `handoff/**`, `AGENTS.md`, `live_monitor/**`, and all sealed historical sandboxes (`work/e01..03*`, `work/evo_ev00..03*`, `work/evo_u20_*`, `work/evo_pkg03_*`, `work/evo_pkg04_*`, `work/evo_pkg05_*`).
- **Budget Cap:** `M` tier `240.00 min / 16.0000 core-h` total; local cap `180.00 min / 12.0000 core-h`; Builder target `<= 120.00 min / 8.0000 core-h`; Cloud Gemini reserve `>= 60.00 min / 4.0000 core-h`.
- **Ceiling & Stop Rule:** Pure `G0` capability certification only; `CALIBRATION_NOT_RUN`, `NO_STRATEGY_EVALUATION`, `NEXT_NONE`; NO `git commit` or `git push`.
