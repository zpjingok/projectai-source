# Container 4C (`X20`: Dual-Track Read-Only Handoff Bridge · `G3`) — Formal Verification Report

- **Work Order:** `LC5-EVO-D1.2 / D-88 CP-4 / Container 4C / X20 (Dual-Track Read-Only Handoff Bridge · G3)` | **Protocol ID:** `LC5-EVO-D1.2-CP4-4C-X20-HANDOFF-BRIDGE-V1`
- **Exclusive Directory:** `work/evo_x20_handoff_bridge_v1/` | **Gate:** `G3` | **Data Lock:** `D10` (`< 1704067200` Shanghai)
- **Track A (Pure `U` Discovery -> `X20`):** **`NONE_QUALIFIED_KNOWLEDGE_ONLY`** (`0/8` cross-route union `|D|` Holm rejected; `0/6` `m_U` slots passed; `0` forced `G3` on failed `U` models)
- **Track B (Frozen Baseline Control `A2_SB1_MainTF` `60m`):** **`P1_CALIBRATION_FAIL_NO_UNBLIND`** -> **`promotion_eligibility = DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION`** (`P1 = CALIBRATION_FAIL`, `p2_unblinding_authorized = False`, `0` outer `2020..2023` `G3` unblinding)
- **One-Way Read-Only Handoff to `4D / EV21` (`D1.2 §6 L368`):** `permitted = True` | **Ceiling:** **`DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN`** | **Next Authority:** `NEXT_NONE`
- **Historical Footnote:** `DCE.p` retains `INC-E01-S2-01` (`x20_new_post_2023_exposure = 0`).

---

## 1. Cross-Route Discovery Union Ledger (`|D| = 8`, Holm FWER <= 0.05)

| Source | Route | Checkpoint | Gate | Voting Slots | Status | Union `p` | Holm Threshold | Holm Reject | Source SHA12 |
| :--- | :--- | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- |
| `E02` | `Legacy_R2_Denominator` | Pre-CP1 (Accepted @ 04f6061d) | `G1` | `1` | `HOLD_UNDERPOWERED` | `1.000000` | `0.012500` | `False` | `7a77d7187d6a` |
| `E03` | `Legacy_R2_World_FirstPassage` | Pre-CP1 (Accepted @ 271e8a54) | `G1` | `1` | `STOP_CONFIG` | `0.869807` | `0.010000` | `False` | `8714b56f276b` |
| `U20` | `Pure_U_Mother_Anchor` | CP-3 / 3A | `ANCHOR_ONLY` | `0` | `MOTHER_ANCHOR` | `N/A (0 slots)` | `N/A` | `NON_VOTING` | `5a3d51892765` |
| `EV10` | `Pure_U_Evolution` | CP-3 / 3B (Pkg 03) | `G1` | `1` | `P1_CALIBRATION_FAIL_NO_UNBLIND` | `1.000000` | `0.016667` | `False` | `9a62bf6e8a1b` |
| `EV11` | `Pure_U_Evolution` | CP-3 / 3B (Pkg 03) | `G2` | `1` | `G2_SLOT_FAIL` | `0.689016` | `0.008333` | `False` | `f8929cfce5e4` |
| `EV12` | `Pure_U_Evolution` | CP-3 / 3B (Pkg 03) | `KNOWLEDGE_ONLY` | `0` | `KNOWLEDGE_ONLY` | `N/A (0 slots)` | `N/A` | `NON_VOTING` | `6e1131d10d00` |
| `EV16` | `Pure_U_Evolution` | CP-3 / 3C (Pkg 04) | `G2` | `1` | `G2_SLOT_FAIL` | `0.445878` | `0.007143` | `False` | `96a6d812c04c` |
| `SEC10_3` | `Pure_U_Evolution` | CP-3 / 3B (Pkg 03) | `G1` | `1` | `DEFERRED_BUDGET` | `1.000000` | `0.050000` | `False` | `8e909efe7ff3` |
| `EV14` | `Pure_U_Evolution` | CP-4 / 4A (Pkg 05) | `G2` | `1` | `G2_SLOT_FAIL` | `0.068097` | `0.006250` | `False` | `448740332e37` |
| `EV13` | `Pure_U_Evolution` | CP-4 / 4A (Pkg 05) | `G2` | `1` | `DEFERRED_NO_UPSTREAM_U_POSITIVE` | `1.000000` | `0.025000` | `False` | `28cd0d1a80b0` |

- **Authoritative Union Verdict:** `0 / 8` rejected (`Bonferroni first-slot alpha = 0.006250`; smallest `p` is `EV14 = 0.068097 > 0.006250`). Superseded CP-3 / 4A partial snapshots are segregated under `discovery_union_D.json -> historical_partial_snapshots` (`ADV-RT-EV16-02`).

---

## 2. Track B Frozen Episode Substrate & Blind Capacity Audit (`A2_SB1_MainTF` `60m`)

- **EV03 Reconciliation:** `60m` signals = `9065` -> fillable = `9022` -> accepted = `1792` (`100%` exact join to `U20` mother pool & `EV03` ledger; `max |O1_u20 - entry_px_raw| = 0.000000`).
- **Non-Overlapping `32`-Bar Cooled Episodes (`2016..2023`):** `1088` total cooled episodes (`1073` `H32+4` purged complete); `.gitignore`-excluded local file `work/evo_x20_handoff_bridge_v1/d_only_local/x20_frozen_episodes.parquet` (`234715` bytes, SHA-256 `0c8cc0ca4b0e0f5f11117d623f4a6edb9d977ab0c2bddf97ec8f7e9306d5ddb4`, NOT in Git or zip).
- **Episode Retention Hygiene (Train `<= 2019` Audited):** `494` total cooled (`7` immediate-stop `T09`, `374` losing trades, `7` long-hold `time_48_bars / rollover` retained; ZERO survivorship filtering).
- **Outer `2020..2023` Blind Capacity (`D1.2 §3.4`):** `2020=130`, `2021=156`, `2022=132`, `2023=164` -> total purged = `582` (`min_year = 130 >= 100 >= 30`, `total >= 200`, `G4 = True`, `G3 = True`); clusters = `582` episodes / `347` `sym x 30d` / `50` `sync_30d`.

---

## 3. `P0` Blind Precheck & `P1` `Control-N3_v3` `G3` Calibration (`N = 2000` Rounds)

- **`P0` Precheck (`<= 2019` Only):** `verdict = P0_BLIND_PRECHECK_PASS`, `sigma_tot = 4.0997 ATR60`, `DEFF_sync30d = 1.3496`, projected `SE_sync30d = 0.1974 ATR60`, projected `MDE(80%) = 0.4909 ATR60` (`9.82x` target `delta = +0.05 ATR60`). `1%` pilot (`20` rounds x `1.25`) projected `1.74 s` wall (`within_budget = True`). Bisection used `64` rounds/iter + `128`-round confirm (`ADV-RT-PKG03-03`).

| Environment | Binding | Target `delta` | Calibrated `gamma` | Mean `Delta r_H` | Empirical SD | Mean Analytic `SE_cons` | Nominal `k / 2000` | Wilson 95%% CI | Full-Gate `k` | Verdict |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `X20_G3_N0` | `True` | `+0.0000` | `+0.0000` | `-0.0092` | `0.1687` | `0.1773` | `65` | `[0.0256, 0.0412]` | `57` | **`PASS`** |
| `X20_G3_N1` | `True` | `+0.0000` | `+0.0000` | `+0.0017` | `0.1719` | `0.1777` | `73` | `[0.0291, 0.0456]` | `59` | **`PASS`** |
| `X20_G3_N2` | `True` | `+0.0000` | `+0.0000` | `-0.0042` | `0.2019` | `0.1997` | `108` | `[0.0449, 0.0648]` | `96` | **`PASS`** |
| `X20_G3_N2_step` | `True` | `+0.0000` | `+0.0000` | `-0.0029` | `0.2191` | `0.2152` | `98` | `[0.0404, 0.0594]` | `81` | **`PASS`** |
| `X20_G3_N3_v3A` | `True` | `+0.0000` | `+0.0000` | `+0.0021` | `0.2721` | `0.2654` | `108` | `[0.0449, 0.0648]` | `106` | **`PASS`** |
| `X20_G3_N3_v3B` | `True` | `+0.0000` | `+0.0000` | `-0.0256` | `0.2685` | `0.2662` | `73` | `[0.0291, 0.0456]` | `69` | **`PASS`** |
| `X20_G3_N4_drift` | `True` | `+0.0000` | `+0.0000` | `+0.0019` | `0.2030` | `0.2005` | `90` | `[0.0368, 0.0550]` | `66` | **`PASS`** |
| `X20_G3_P1_2delta` | `True` | `+0.1000` | `+0.1000` | `+0.1024` | `0.2006` | `0.1997` | `239` | `[0.1060, 0.1345]` | `212` | **`FAIL`** |
| `X20_G3_P1_delta` | `True` | `+0.0500` | `+0.0499` | `+0.0472` | `0.2009` | `0.1994` | `152` | `[0.0652, 0.0884]` | `127` | **`FAIL`** |
| `X20_G3_P1_mde_sanity` | `False` | `+0.5500` | `+0.5400` | `+0.5408` | `0.2023` | `0.2000` | `1703` | `[0.8352, 0.8664]` | `1651` | **`PASS`** |
| `X20_G3_P2_neg` | `True` | `-0.0500` | `-0.0500` | `-0.0478` | `0.1991` | `0.1998` | `53` | `[0.0203, 0.0345]` | `43` | **`PASS`** |

- **`P1` Overall Verdict:** **`CALIBRATION_FAIL`** (`8` binding PASS, `0` HOLD, `2` FAIL: `X20_G3_P1_delta, X20_G3_P1_2delta`; `p2_unblinding_authorized = False`). All `8/8` null & negative-control environments cleared FP `<= 126 / 2,000`, and informational `X20_G3_P1_mde_sanity` cleared `1703 / 2,000 >= 1,636`, proving the harness is accurately calibrated and underpowering at `delta = +0.05` / `2delta = +0.10 ATR60` is genuine statistical physics.

---

## 4. Train `<= 2019` Blind Diagnostics (`Bootstrap SE` vs `Analytic Cluster SE` · `ADV-RT-EV16-03`)

### SE Methodology Distinction (`ADV-RT-EV16-03`)
- **Bootstrap SE (`B = 20,000` paired block resampling):** Stratified by year with replacement over clusters inside `train <= 2019` (`episode`, `sym_x_30d`, `sync_30d`).
- **Analytic Cluster SE (finite-cluster `G/(G-1)` sandwich):** Closed-form cluster sum-of-squares variance of the 4-year equal-weighted mean inside `train <= 2019`.
- **Outer `2020..2023` `G3` Evaluation:** **`BLOCKED_P1_CALIBRATION_FAIL_NO_UNBLIND`** (`0` outer outcomes unblinded).

| Metric (Train `<= 2019` Only) | Cluster Level | Clusters | Point `Delta r_H` | Bootstrap SE (`B=20,000`) | Analytic Cluster SE | Bootstrap 1-Sided 95%% LB | Bootstrap `p` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Next-Open Net `2t` vs `1,000` Matched Random | `episode` | `491` | `-0.0647` | `0.1841` | `0.1840` | `-0.3634` | `0.6419` |
| Next-Open Net `2t` vs `1,000` Matched Random | `sym_x_30d` | `280` | `-0.0647` | `0.1739` | `0.1769` | `-0.3526` | `0.6482` |
| Next-Open Net `2t` vs `1,000` Matched Random | `sync_30d` | `52` | `-0.0647` | `0.2003` | `0.2078` | `-0.3945` | `0.6211` |
| Zero-Cost `WORLD_CLOSE` vs `1,000` Matched Random | `episode` | `491` | `-0.0584` | `0.1832` | `0.1839` | `-0.3552` | `0.6237` |
| Zero-Cost `WORLD_CLOSE` vs `1,000` Matched Random | `sym_x_30d` | `280` | `-0.0584` | `0.1752` | `0.1761` | `-0.3479` | `0.6389` |
| Zero-Cost `WORLD_CLOSE` vs `1,000` Matched Random | `sync_30d` | `52` | `-0.0584` | `0.2015` | `0.2056` | `-0.3887` | `0.6112` |

- **Train `<= 2019` `1,000` Matched Random Streams (`seed_root = 20261216`):** Track B 4-yr mean net `2t` = `+0.0418 ATR60`, random mean = `+0.1064 ATR60` (stream SD `0.1533`), `Delta = -0.0647 ATR60`, Monte Carlo perm `p = 0.6394`.
- **Train `2018..2019` Inner-OOF Frozen `V1` Matched-Rate Control (`n = 246`):** Track B 2-yr mean net `2t` = `+0.0065`, `V1` matched-rate = `-0.0611`, `Delta(Track B - V1) = +0.0677 ATR60`.
- **`D-85` Compatibility Table (Diagnostic Only · Train `<= 2019`, Pure `ATR14` Minus `2t`, Zero `stop_dist R` Mixing):** `n = 494` mapped train episodes, mean = `+3.2384 ATR14`, median = `+2.3995 ATR14`; outer `2020..2023` status = `BLOCKED_P1_CALIBRATION_FAIL_NO_UNBLIND`.

---

## 5. Isolation, Ledger Integrity, Protection & Budget Audit

- **Upstream Bindings:** `fill_bridge_g0_sha = 46b51ca49d0d79b9209d38f0827232f1e327f962c9274602d952433f1ce145c2` | `ev30_capability_sha = 31c7788cf6bf6899d8f76cf9eb70253e077b29109c27bd475530a05e61a57bd7`.
- **Isolation & Trace (`ADV-RT-PKG03-02` & `ADV-RT-EV16-01`):** `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, `trace_total_events = 2019`, `stage_sum = 2019` (`delta = 0`), `max_close_ts_shanghai = 1703675700 < 1704067200`.
- **Fold Purge Hygiene:** `outer_fold_unblinded = False`, `purge_buffer_bars = 4`, `h32_complete_and_purged_outer = 582`.
- **Append-Only Ledger (`runs/evolution_ledger.jsonl`):** Appended `2` rows (`trial_id = 427:X20_PRE_REGISTERED, 428:X20_FINAL_RESULT`); pre-4C `335` lines / `232,902` B prefix `100%` byte-identical (`verified = True`).
- **Budget (`M` Tier `240.00 min / 16.0000 core-h`):** Builder wall = `14.7353 / 120.00 min` (measured script execution `0.2687 min`), CPU = `0.004478 / 8.00 core-h`, peak RSS = `186.42 MiB`, `within_all_caps = True`.
