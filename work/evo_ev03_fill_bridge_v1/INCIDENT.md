# Incident & Historical Footnote Ledger — `LC5-EVO-D1.2 / CP-2 / 02b / EV03`

- **New `EV03` Post-2023 / Locked-Domain Incidents**: `0` (`locked_domain_open_count = 0`, `repo_other_allowed = 0`, `post_2023_rows_materialized = 0`, `non_d10_rows_materialized = 0`).
- **Retained Historical Footnote (`INC-E01-S2-01`, `DCE.p`)**: Classification `CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`; `ev03_new_post_2023_exposure = 0`.
- **Retained Legacy Suite Status**: `e08_backtest/core_v1/tests/test_core_v1.py` remains permanently `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` (`executed = false`).
- **Known `5m` Sub-Bar Coverage Gap (`CZCE.OI701`)**: Explicitly handled via dual-touch conservative primary (SL-first) + optimistic upper bound (TP-first) whenever `5m` sub-bars are unavailable.
- **Provisional `3RD` Fee Symbols**: `CZCE.SA`, `DCE.jm`, `DCE.lh`, `DCE.p` explicitly tagged `fee_src = 3RD` (`1.2x` safety buffer applied; `DCE.lh` intraday `49.536 > 33.024 CNY` handled conservatively in pre-trade sizing per `ADV-02B-RT-02`).
