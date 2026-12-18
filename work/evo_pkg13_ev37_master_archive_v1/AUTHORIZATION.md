# Authorization Record — `LC5-EVO-D1.2 / D-88 CP-5 / Container 5A / Package 13 (EV37)`

- **Work Order:** `LC5-EVO-D1.2-CP5-CLOSURE-V1` + `D-88` / Container `5A` / Package `13` / `EV37` (Full-Trial Master Ledger, Exclusion & Negative Heritage Archive, Dependency DAG, and Snapshot Registry)
- **Protocol ID:** `LC5-EVO-D1.2-CP5-5A-PKG13-EV37-MASTER-ARCHIVE-V1`
- **Exclusive Write Directory:** `work/evo_pkg13_ev37_master_archive_v1/`
- **Assignment Started At (UTC):** `2026-12-18T17:26:38Z`
- **Pre-Registered At (UTC):** `2026-12-18T17:35:56Z`
- **Baseline Contract Anchor:** `ac93aefb6fe14dd1941b3144b2221b010fc1f209` | **CP-4 Sealed Head:** `c264fe5ab54d125020e3a882fc8731bb47465103`
- **Budget Cap (`5A`):** Wall `<= 20.0 min` (builder target `<= 12.0 min`, `redteam-ev37` reserve `>= 8.0 min`), CPU `<= 0.25 core-h`, Peak RSS `<= 1024 MB`, `real_market_parquet_opens == 0`, `outer_unblinded == 0`.
- **Strict Read-Only Boundaries:** `e08_backtest/core_v1/` (`FROZEN.sha256` `11/11`, never execute `test_core_v1.py`), `handoff/`, `knowledge/`, `AGENTS.md` (external parallel-session unstaged edit: `0` opens, `0` edits, `0` reverts), `quant_lib/`, `live_monitor/`, and all sealed historical sandboxes (`work/e01..03*`, `work/evo_ev00..03*`, `work/evo_u20_*`, `work/evo_pkg03..07*`, `work/evo_x20_*`).
- **Global Ledger (`runs/evolution_ledger.jsonl`):** Strictly append-only `trial_id = 433, 434` (`L342..L343` -> `343` total lines); triple prefix lock (`L1..319` `3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a`, `L1..331` `8df1cd39aeedb36a6e0f4d4218dd4a5d2904cb50c8b7a1ce9273d4fde226360f`, `L1..341` `a24e8d8de2aa13ceaf3f85e7b78c491f76aa853e9ad4fb431d89d75bcf8d48f3`) preserved byte-for-byte.
- **Next Authority:** `NEXT_NONE` (no `git commit`, no `git push`; await `redteam-ev37` blank-context audit).
