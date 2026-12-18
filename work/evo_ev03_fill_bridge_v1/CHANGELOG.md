# Changelog — `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`

- `seq=0`: Pre-registered `AUTHORIZATION.md`, `PROTOCOL.json`, `INPUT_MANIFEST.json`, `PROTECTED_BEFORE.json`, `NOT_APPLICABLE.md`, and `ATTEMPT_LEDGER.jsonl` strictly before first market-data read.
- `seq=1`: Ran `1%` pilot sample timing extrapolation (`evidence/pilot_extrapolation.json`), confirming wall clock and CPU well inside formal `02b` and ultra-conservative Package `02` limits.
- `seq=2..3`: Executed dual full deterministic runs (`seq_final_1 == seq_final_2`) across all `331` `< 2024` `D10` main-contract segments & `28,963` frozen `A2_SB1_MainTF` signals, asserting 100% byte-identical hashes across all deterministic evidence artifacts.
- `seal`: Verified `PROTECTED_AFTER == PROTECTED_BEFORE` (`0` mutations), generated `BUDGET.json`, `EXPOSURE.json`, `FOLD_PROOF.json`, `REPORT.md`, `EV03_SUMMARY.md`, ran `16/16` tamper tests, and sealed `EV03_REVIEW.zip`.
