# Not Applicable / Explicitly Blocked Scope — `P55` Early Closure (Container `5B`)

- **Real Market Parquet Reads (`market-data/`, `*.parquet`):** `NOT_APPLICABLE` (`BLOCKED_CP5_ZERO_PARQUET_POLICY`; `real_market_parquet_opens == 0`).
- **`V40 (A24_2024_Anchor)`:** `NOT_RUN_LOCKED_ZERO_QUALIFIED_CANDIDATES` (`a24_2024_opens == 0`).
- **`V41 (Friction_Degradation)` & `V42 (Slippage_Stress)`:** `NOT_RUN_NO_CANDIDATE_G0_BRIDGE_READY_IN_EV03_EV30` (bridge infrastructure certified in `EV03`/`EV30`, `0` promoted candidates).
- **`P50..P54 (Paper_Risk_Contract / OOT_2025 / Shadow / Vault_2026)`:** `NOT_RUN_SEALED_BY_P55_EARLY_CLOSURE` (`oot_2025_opens == 0`, `vault_2026_opens == 0`, `auto_unblind_2025_permitted = False`, `shadow_deployment_permitted = False`, `production_config_change_permitted = False`).
- **Legacy `e08_backtest/core_v1/tests/test_core_v1.py`:** `NOT_APPLICABLE` (`BLOCKED_CORE_V2_ISOLATION_AND_TEST_CORE_V1_FORBIDDEN`; never executed).
- **Superseded Draft Sandboxes (`work/evo_ev00_sandbox_v1`, `work/evo_ev02_02a_core_v2_v1`, `work/evo_ev03_02b_fill_bridge_v1`):** `NOT_APPLICABLE` (`BLOCKED_SUPERSEDED_DRAFT_UNOPENED_ZERO_REUSE`).
