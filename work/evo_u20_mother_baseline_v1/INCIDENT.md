# Incident & Historical Footnote Register — Container 3A (`U20`)

- **New Incidents in Container `3A` (`U20`)**: `0` (`locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, `post_2023_rows_materialized = 0`).
- **Retained Historical Footnote (`INC-E01-S2-01`, `DCE.p`)**:
  - Classification: `CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`
  - Origin: E01 Step 2 historical subprocess read; zero contamination of `D` (`< 1704067200`).
  - Container `3A` new post-2023 exposure: `0`.
- **Single-Contract Pre-2024 `5m` Fallback (`CZCE.OI701`)**:
  - Verified in `01c`: `CZCE.OI701` has empty pre-2024 `1m.parquet` and `5m.parquet`; reuses whitelisted `15m.parquet` for both `60m` session aggregation and causal intrabar tie-breaking (`8` ties across `CZCE.OI701`, documented transparently in `mother_pool_manifest.json`).
- **2022 Nickel Squeeze 14-Bar Limit-Lock `ATR14 == 0` Edge Case (`SHFE.ni2204`, bars `547..548`)**:
  - During the March 2022 SHFE Nickel limit-lock halt, `2` eligible `60m` bars (`4` bidirectional endpoints out of `214,184`) had `14` consecutive zero-TR bars (`ATR14 == 0`, `q = log(ATR14/ATR60) = NaN` while `ATR60 > 0`).
  - Initial `P2` Step 2a propagated `NaN` from those `4` `2022` endpoints into the `2023` training mean (`mu_q`) and failed before scoring (`0` outer scores read). Fixed `CausalDesignBuilder` with exact valid-`q` train-fold standardization fallback (`q_std = q_sq = b_q = 0` on invalid `q` without dropping rows or faking raw `0.0`), leaving `P0` and `P1` (`<= 2019`, `0` invalid `q`) 100% unchanged, and then completed single-pass `P2` Step 2a & Step 2b cleanly across all `4` outer years (`2020..2023`).
