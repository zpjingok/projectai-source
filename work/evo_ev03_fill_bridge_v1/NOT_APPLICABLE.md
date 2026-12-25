# Not Applicable Items — `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`

- **`V41` statistical promotion / strategy tuning / hyperparameter search**: NOT APPLICABLE (pure `G0` engineering fill bridge & dual-layer accounting qualification; `NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN`).
- **`>= 2024` (`2024/2025/2026`), `T5`, `MT4`, `H20`, `OOT_2025`, `Vault_2026`, `strategy-research-v2/`**: STRICTLY LOCKED / NOT APPLICABLE (`0` reads, `0` opens).
- **GPU compute**: NOT APPLICABLE (`gpu_hours = 0.0`, CPU-only deterministic Python/PyArrow execution).
- **Legacy `e08_backtest/core_v1/tests/test_core_v1.py` runtime execution**: Permanently `BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED` (plain-text static read ONLY for legacy bug cataloging).
- **`live_monitor/` production cutover**: OUT OF SCOPE (requires separate ZPJ authorization).
- **`U20` / `CP-3` / `A31-A35` / `EV10-EV16` / uncertified actions (`REOPEN_SAME_WAVE`, `ADD_PROTECTED`, `SPLIT_SLEEVE`, `PARTIAL_SCALE_OUT`, `DYNAMIC_LEVERAGE_PYRAMIDING`)**: LOCKED / NOT APPLICABLE (explicitly listed in `blocked_uncertified_actions` inside `evidence/FILL_BRIDGE_G0.json`).
- **Git inclusion of `d_only_local/fills_diff.parquet`**: Excluded by `.gitignore` and excluded from `EV03_REVIEW.zip`; summarized via exact SHA-256 and breakdown in `evidence/fills_diff_audit.json`.
