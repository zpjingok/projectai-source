# NOT_APPLICABLE & RESERVED PLACEHOLDERS · LC5-EVO-D1.2 / 01a_rev2 / EV00

Per `BLUEPRINT_RC2_1.md` §12.3 and `EV00_ANTIGRAVITY.md` §3–§5, the following items are inapplicable or reserved in `01a_rev2`:

1. **Real-Market Tables (`real events / predictions / outcomes / pairs / fills / equity`)**:
   - `NOT_APPLICABLE` in `S` domain (`01a_rev2` is strictly zero-real-data synthetic interface verification).
   - Minimal synthetic 7-table physical rows (`opportunity, trace, path_truth, alert, episode, risk_book, comparison`) and field schemas are delivered in `evidence/min_tables.json` and `evidence/schema_map.json`.
2. **Formal Statistical Calibration (`N = 2,000` per environment) & Bootstrap (`B = 20,000`)**:
   - `CALIBRATION_NOT_RUN` (explicitly prohibited in `EV00_ANTIGRAVITY.md` §4: "禁止实际 N=200、2,000 批次或 20,000 重采").
   - Replaced per contract by `8 x 5 = 40` smoke wiring traces (`evidence/smoke_trace.jsonl`) and `12` manual-count Wilson boundary checks (`is_manual_count = true, counts_as_measured = false`).
3. **`INDEPENDENT_REVIEW.md` & `CLOSE.md`**:
   - `RESERVED_FOR_REVIEWER_AND_ZPJ` (`EV00_ANTIGRAVITY.md` §5: "独立复验与 CLOSE 只预留，禁止施工者代签"). Not self-signed by Antigravity.
