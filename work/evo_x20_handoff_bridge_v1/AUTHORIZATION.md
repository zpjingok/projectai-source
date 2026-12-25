# Authorization Record — `LC5-EVO-D1.2 / D-88 CP-4 / Container 4C (X20)`

- **Work Order:** `LC5-EVO-D1.2 / D-88 CP-4 / Container 4C / X20 (Dual-Track Read-Only Handoff Bridge · G3)`
- **Protocol ID:** `LC5-EVO-D1.2-CP4-4C-X20-HANDOFF-BRIDGE-V1`
- **Exclusive Write Directory:** `work/evo_x20_handoff_bridge_v1/`
- **Pre-Registered At (UTC):** `2026-12-18T15:30:24Z`
- **Assignment Started At (UTC):** `2026-12-18T15:21:14Z`
- **Baseline Contract Anchor:** `ac93aefb6fe14dd1941b3144b2221b010fc1f209` | **CP-3 Sealed Head:** `a136a19501688d7c1077cdb1c3eba55c84519e1f`
- **Budget Cap (`M` Tier):** Container `240.00 min / 16.0000 core-h` | Local `180.00 min / 12.0000 core-h` | Builder Target `<= 120.00 min / 8.0000 core-h` (`<= 4` workers, `OMP_NUM_THREADS=1`, RAM `< 4 GB`) | Cloud Gemini Reserve `>= 60.00 min / 4.0000 core-h`
- **Data Lock:** Strictly `D10` (`< 1704067200` Shanghai, `2016..2019` train / `2020..2023` outer). Zero `OOT_2025`, `Vault_2026`, `A24`, `T5`, `MT4`, `H20`, `core_v1` test execution, or network.
- **Historical Footnote:** `DCE.p` retains `INC-E01-S2-01` (`x20_new_post_2023_exposure = 0`).
- **Read-Only Protected Scope:** `e08_backtest/core_v1/**` (`11/11 FROZEN.sha256`), `knowledge/**`, `handoff/**`, `AGENTS.md`, `quant_lib/**`, `live_monitor/**`, all sealed historical sandboxes (`work/e01..03*`, `work/evo_ev00..03*`, `work/evo_u20_*`, `work/evo_pkg03_*`, `work/evo_pkg04_*`, `work/evo_pkg05_*`, `work/evo_pkg07_*`).
- **Global Ledger (`runs/evolution_ledger.jsonl`):** Strictly append-only (`trial_id = 427` `X20_PRE_REGISTERED`, `trial_id = 428` `X20_FINAL_RESULT`); pre-4C `335` lines / `232,902` B / SHA-256 `b72ff18d13b7970c48743d97f97507e881ee46f8a21055a2119c2bc498ecaa31` 100% byte-identical.
- **Next Authority:** `NEXT_NONE` (no `git commit`, no `git push`, no automatic unlock of `4D / EV21` until RedTeam & coordinator handoff).
