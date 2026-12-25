# Authorization & Hard Scope Lock — `LC5-EVO-D1.2 / CP-3 / Container 3A (U20)`

- **Work Order**: `LC5-EVO-D1.2` + `D-88` `CP-3` Container `3A` (`U20` 同池全棒母基准)
- **Registered At (UTC)**: `2026-12-18T04:44:47Z` (BEFORE any market-data read or `P2` unblinding)
- **Git Base HEAD**: `787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c` (Baseline anchor: `ac93aefb6fe14dd1941b3144b2221b010fc1f209`)
- **Upstream Acceptance Chain**: `CP-1 @ df29943b` (`01a_rev2 / 01b / 01c`) + `CP-2 @ 787ee7f8` (`02a EV02` + `02b EV03 FILL_BRIDGE_G0`)
- **Protocol SHA-256**: `9e25e8c3bae876753787fbb31a810efd4d56164240a2ec0714f109cafe0d775a`
- **Input Manifest SHA-256**: `59866a3e37d5991b396717428ab97f1a68f618ac36609ab37b5686912a0491f5`
- **Pre-Frozen Family Manifest (`m_U = 6`) SHA-256**: `bd3a2abb0d368a7c4ce1573f6d6c5f8c1e82fb1215779c99c77eff16676cc96a`

## Authorized Write Scope
1. Exclusive sandbox directory: `work/evo_u20_mother_baseline_v1/`
2. Authorized append-only scientific trial rows to `runs/evolution_ledger.jsonl` ONLY:
   - Pre-CP-3 prefix locked at `319` lines, `212,541` bytes, SHA-256 `3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a` (0 bytes modified).
   - `trial_id = 411`: `U20` `PRE_REGISTERED` (appended BEFORE `P2` unblinding).
   - `trial_id = 412`: `U20` `FINAL_RESULT` (appended AFTER `P2` scoring or `P1` stop).

## Hard Read-Only & Locked Domains (0 Byte Edits / 0 Unauthorized Opens)
- `e08_backtest/core_v1/**` (`FROZEN.sha256` 11/11 verified; `test_core_v1.py` NEVER executed)
- `knowledge/**`, `handoff/**`, `AGENTS.md`, `quant_lib/**`, `live_monitor/**`
- `work/evo_ev00_*`, `work/evo_ev01_*`, `work/evo_ev02_*`, `work/evo_ev03_*`
- Locked data domains: `>= 1704067200` (`2024+`, `OOT_2025`, `Vault_2026`), `T5`, `MT4`, `H20` hand-drawn cards, `volume`/`open_interest`, `fp_*` outcome caches.
- Historical footnote retained: `DCE.p` `INC-E01-S2-01` (`CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`, new exposure `= 0`).

## Non-Voting Anchor Scope
- `U20` consumes `0` voting slots in `m_U = 6` (`MOTHER_BASELINE_ANCHOR` only).
- `P2` outer scoring (`2020..2023`) is strictly gated on `P1 == CALIBRATION_PASS` (`N = 2,000` Wilson 95% exact gates) and runs ONCE via physically isolated `src/score_p2_u20.py`.
- `git commit` and `git push` are NOT executed by `builder-u20`; stops cleanly at `NEXT_NONE` for local RedTeam and Cloud Gemini review.
