# Container 5A / Package 13 (`EV37`) Master Archive Report (`REPORT.md`)

- **Protocol ID:** `LC5-EVO-D1.2-CP5-5A-PKG13-EV37-MASTER-ARCHIVE-V1`
- **Work Order:** `LC5-EVO-D1.2-CP5-CLOSURE-V1 / Container 5A / Package 13 / EV37`
- **Exclusive Sandbox:** `work/evo_pkg13_ev37_master_archive_v1/`
- **Baseline Anchor:** `ac93aefb6fe14dd1941b3144b2221b010fc1f209` | **CP-4 Head:** `c264fe5ab54d125020e3a882fc8731bb47465103`
- **Promoted Winners for `V40..P50`:** `0` (ALL `29` registered cards have `promoted_for_v40_p50 = False`)
- **Data & Isolation Lock:** `real_market_parquet_opens = 0`, `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, `outer_2020_2023_unblinded = False`
- **Trace Reconciliation (`ADV-RT-EV16-01`):** `trace_total_events = 171` == `stage_audit_events_sum = 171` (`delta = 0`)

## 1. Global `runs/evolution_ledger.jsonl` Full Audit & Append-Only Reconciliation

| Segment | Line Range | Lines | Bytes | Verified SHA-256 |
| :--- | :--- | ---: | ---: | :--- |
| Legacy Pre-CP-3 | `L1..L319` | `319` | `212541` | `3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a` |
| Pre-CP-4 Closure | `L1..L331` | `331` | `227694` | `8df1cd39aeedb36a6e0f4d4218dd4a5d2904cb50c8b7a1ce9273d4fde226360f` |
| Pre-CP-5 Closure (`LC5-EVO` `L320..L341`) | `L1..L341` | `341` | `241161` | `a24e8d8de2aa13ceaf3f85e7b78c491f76aa853e9ad4fb431d89d75bcf8d48f3` |
| Post-5A (`+L342..L343`, `trial_id 433, 434`) | `L1..L343` | `343` | `243412` | `ba1f74b138713c7b535ff9ce1b4bd386674b9b9fc6ab7ab0ccdf37b33dfffd0b` |

- **Deleted or Modified Pre-Existing Rows:** `0` (`L1..L341` preserved byte-for-byte).

## 2. Complete `LC5-EVO` Master Card Registry (`29` Cards, `0` Winners)

| Card ID | Checkpoint | Gate | Family | P1 Verdict | Outer Unblinded | Slot p | Disposition Code | Promoted |
| :--- | :--- | :--- | :--- | :--- | :--- | ---: | :--- | :--- |
| `E01` | `PREDECESSOR_E01_E03` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_DATA_BRIDGE_READ_ONLY` | `False` |
| `E02` | `PREDECESSOR_E01_E03` | `G1` | `|D|=8` | `CALIBRATION_HOLD_OR_STOP` | `False` | `1.000000` | `NEGATIVE_G1_NO_PROMOTION_IN_UNION_D` | `False` |
| `E03` | `PREDECESSOR_E01_E03` | `G2` | `|D|=8` | `CALIBRATION_PASS` | `True` | `0.869807` | `G2_SLOT_FAIL_RETAINED_IN_UNION_D` | `False` |
| `EV00_01A_REV2` | `CP-1` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_SYNTHETIC_INTERFACE_ONLY` | `False` |
| `EV01_01B` | `CP-1` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_BLIND_PILOT_CZCE_OI` | `False` |
| `EV01_01C` | `CP-1` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_D10_BLIND_CAPACITY_MDE` | `False` |
| `EV02` | `CP-2` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_CORE_V2_ISOLATION_17_OF_17` | `False` |
| `EV03` | `CP-2` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_FILL_BRIDGE_6425_CONSERVED` | `False` |
| `U20` | `CP-3` | `ANCHOR_G1_G2` | `NON_VOTING` | `CALIBRATION_PASS` | `True` | `N/A` | `ACCEPTED_MOTHER_BASELINE_ANCHOR_NON_VOTING` | `False` |
| `EV10` | `CP-3` | `G1` | `m_U=6` | `CALIBRATION_FAIL` | `False` | `1.000000` | `STOPPED_AT_P1_CALIBRATION_FAIL_NO_UNBLIND` | `False` |
| `EV11` | `CP-3` | `G2` | `m_U=6` | `CALIBRATION_PASS` | `True` | `0.689016` | `G2_SLOT_FAIL_CERTIFIED` | `False` |
| `EV12` | `CP-3` | `KNOWLEDGE_ONLY` | `NON_VOTING` | `NOT_APPLICABLE_KNOWLEDGE_ONLY` | `False` | `N/A` | `KNOWLEDGE_ONLY_4_OF_4_NO_STABLE_FAMILY_FALLBACK_CONTINUOUS` | `False` |
| `SEC10_3` | `CP-3` | `G1` | `m_U=6` | `NOT_RUN_DEFERRED_BUDGET` | `False` | `1.000000` | `DEFERRED_BUDGET_D1_2_SEC8_3` | `False` |
| `EV16` | `CP-3` | `G2` | `m_U=6` | `CALIBRATION_PASS` | `True` | `0.445878` | `G2_SLOT_FAIL_CERTIFIED` | `False` |
| `EV14` | `CP-4` | `G2` | `m_U=6` | `CALIBRATION_PASS` | `True` | `0.068097` | `G2_SLOT_FAIL_CERTIFIED` | `False` |
| `EV13` | `CP-4` | `G2` | `m_U=6` | `NOT_RUN_NO_UPSTREAM_U_POSITIVE` | `False` | `1.000000` | `DEFERRED_NO_UPSTREAM_U_POSITIVE` | `False` |
| `EV30` | `CP-4` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_6_OF_6_CAPABILITY_STAMPS_CERTIFIED` | `False` |
| `X20` | `CP-4` | `G3_AND_UNION_D` | `|D|=8` | `CALIBRATION_FAIL` | `False` | `1.000000` | `X20_DIAGNOSTIC_CONTROL_ONLY_P1_UNDERPOWERED` | `False` |
| `EV21` | `CP-4` | `G4` | `m_action=12` | `CALIBRATION_FAIL` | `False` | `1.000000` | `EV21_P1_CALIBRATION_FAIL_NO_UNBLIND` | `False` |
| `SEC10_6_3_4` | `CP-4` | `G4` | `m_action=12` | `NOT_RUN_DEFERRED_PREREQ_AND_P1_STOP` | `False` | `1.000000` | `DEFERRED_PREREQ_AND_P1_STOP_D1_2_SEC8_3_L632` | `False` |
| `SEC10_6_1_2` | `CP-4_STATUTORY_BLOCKED` | `G4` | `m_action=12` | `NOT_RUN_BLOCKED_PREREQ` | `False` | `1.000000` | `BLOCKED_OR_DEFERRED_PREREQ_15M_AND_W22_W25` | `False` |
| `EV20` | `STATUTORY_STOPPED_CP3_CP4` | `G4` | `m_action=12` | `NOT_RUN_STOPPED_UPSTREAM` | `False` | `1.000000` | `STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER` | `False` |
| `EV32` | `STATUTORY_STOPPED_CP3_CP4` | `G4` | `m_action=12` | `NOT_RUN_STOPPED_UPSTREAM` | `False` | `1.000000` | `STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER` | `False` |
| `EV22` | `STATUTORY_STOPPED_CP3_CP4` | `G4` | `m_action=12` | `NOT_RUN_STOPPED_UPSTREAM` | `False` | `1.000000` | `STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER` | `False` |
| `EV31` | `STATUTORY_BLOCKED_PKG09` | `G4` | `m_action=12` | `NOT_RUN_BLOCKED_PREREQ` | `False` | `1.000000` | `BLOCKED_MISSING_PREREQ_QUALIFIED_X20_AND_A33` | `False` |
| `EV33` | `STATUTORY_BLOCKED_PKG10` | `G4` | `m_action=12` | `NOT_RUN_BLOCKED_PREREQ` | `False` | `1.000000` | `BLOCKED_MISSING_PREREQ_QUALIFIED_X20_AND_A30` | `False` |
| `EV34_EV35` | `STATUTORY_STOPPED_PKG11` | `G4` | `m_action=12` | `NOT_RUN_STOPPED_UPSTREAM` | `False` | `1.000000` | `STOPPED_BY_EV21_P1_NO_UNBLIND_AND_MISSING_A33_A35` | `False` |
| `EV36` | `STATUTORY_DEFERRED_PKG12` | `G4_G6` | `m_action=12` | `NOT_RUN_DEFERRED_UPSTREAM` | `False` | `1.000000` | `DEFERRED_NO_PROMOTED_CANDIDATES_AND_ROUTE_D_PAUSED` | `False` |
| `EV37` | `CP-5` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW` | `False` |

- **Reconciled Holm Multiplicity Families:** `m_U = 6` (`0/6` rejected), `|D| = 8` (`0/8` rejected), `m_action = 12` (`0/12` rejected).

## 3. Cross-Route Zero-Contamination Preservation Clause

| Preserved Route / Domain | Status | Outer Unblinded by LC5-EVO |
| :--- | :--- | :--- |
| `W_ROUTE (W20-W25 / D1.2 §10.4-10.5)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |
| `H_ROUTE (H20-H21 / EV17)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |
| `R_ROUTE (R20-R22)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |
| `A24 (2024 Holdout Domain)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |
| `T5 (5 Reserved Symbols)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |
| `OOT_2025 (2025 Out-of-Time Vault)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |
| `Vault_2026 (2026 Final Vault)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |

## 4. Statutory Exclusion Ledger (`6` Categories) & Quantitative Negative-Result Heritage

- **Invariants:** `zero_fake_zero_equity_filling = True`, `outer_evaluated_failed_cards_deleted_count = 0`.

| Category ID | Cards | Equity Policy |
| :--- | :--- | :--- |
| `EX_CAT_1_SIGNAL_SCORE_ONLY_NO_TRADE_EQUITY` | `E03, EV11, EV16, EV14` | `EXCLUDED_FROM_V43_EQUITY_MATRIX_NEVER_ZERO_FILLED` |
| `EX_CAT_2_P1_STOPPED_ZERO_UNBLINDED` | `E02, EV10, X20, EV21` | `EXCLUDED_FROM_V43_EQUITY_MATRIX_NEVER_ZERO_FILLED` |
| `EX_CAT_3_PURE_G0_INFRASTRUCTURE` | `E01, EV00_01A_REV2, EV01_01B, EV01_01C, EV02, EV03, EV30, EV37` | `NOT_A_TRADING_CANDIDATE_G0_INFRASTRUCTURE_ONLY` |
| `EX_CAT_4_UPSTREAM_PREREQ_BLOCKED_OR_STOPPED` | `EV20, EV32, EV22, EV31, EV33, EV34_EV35, SEC10_6_1_2` | `UNEXECUTED_STATUTORY_STOP_NEVER_ZERO_FILLED` |
| `EX_CAT_5_BUDGET_OR_UPSTREAM_DEFERRED` | `SEC10_3, EV13, SEC10_6_3_4, EV36` | `UNEXECUTED_DEFERRED_NEVER_ZERO_FILLED` |
| `EX_CAT_6_KNOWLEDGE_ONLY_OR_MOTHER_ANCHOR` | `U20, EV12` | `NON_VOTING_DESCRIPTIVE_REFERENCE_ONLY` |

### Quantitative Negative-Result Anchors (Extracted Live From Sealed JSONs)

- **`U20`:** `delta_auc_U1_vs_V1 = -0.000260`, `brier_skill = -0.000072`.
- **`EV10`:** `P1 CALIBRATION_FAIL` (`1552/2000` nominal, `732/2000` full promotion, `0` outer unblinding).
- **`EV11`:** `G2_SLOT_FAIL` (`p = 0.689016`, `118542` outer endpoints, `1857` 32-bar blocks).
- **`EV12`:** `KNOWLEDGE_ONLY` (`4/4` folds fell back to continuous representation).
- **`EV16`:** `G2_SLOT_FAIL` (`p = 0.445878`), `2447` outer big shock bars, `D8_entry >= 1.5` sweep rate `1021/2447 = 41.72` percent (`AP/pi = 1.1196`, `max_abs_err = 8.88e-16`).
- **`EV14`:** `G2_SLOT_FAIL` (`p = 0.068097`, `35688` outer H8 endpoints, `first_touch_child_median = 7.0` bars).
- **`X20`:** `582` purged outer episodes (`2020..2023`), `G3 MDE(80 percent, sync30d) = 0.4909 ATR60` (`target = 0.05 ATR60`), `|D| = 8` (`0/8` rejected), `0` outer unblinding.
- **`EV21`:** `m_action = 12` (`0/12` rejected), `Suite 1 = CALIBRATION_PASS` (`1776/2000`), `Suite 2 = CALIBRATION_FAIL` (`P1_delta = 33/2000`, `P1_2delta = 154/2000`, `MDE_sanity = 1821/2000`), `G4 MDE(80 percent, m=12, sync30d) = 0.0976 R_ref`, `0` outer unblinding.

## 5. Dependency DAG & Live Disk-Verified Snapshot Registry

- **Dependency DAG (`evidence/dependency_dag.json`):** `31` nodes, `82` edges, Kahn topological sort `is_acyclic = True` (`31/31` ordered); CLI query via `src/query_archive.py --lineage <CARD_ID>` / `--impact <CARD_ID>`.

| Snapshot ID | Checkpoint | Commit | Review Zip Size (B) | Review Zip SHA-256 | Manifest SHA-256 |
| :--- | :--- | :--- | ---: | :--- | :--- |
| `E01_DATA_BRIDGE` | `PREDECESSOR_E01_E03` | `786d7f87` | `202514` | `30070669e0eadc3c0caf5fd97f67b68877ecbf869fb14dcfd411a808eeed0111` | `6fe6d1684c419046fd73e03ffb235e91cf9b6208e6e5f53596c0167975a85950` |
| `E02_ATR60_DENOM` | `PREDECESSOR_E01_E03` | `786d7f87` | `207048` | `239e465392345be88e7bedacf8ffd331fa8155de9becf6b0163e7f4825206d23` | `33c557334caa3cc6fb472775c7fce4d42fc77d8d08cf77f56e018c42bacf5685` |
| `E03_WORLD_FIRST_PASSAGE` | `PREDECESSOR_E01_E03` | `786d7f87` | `208551` | `6461fc9e491eec91b90e38775f0054b5a11b8100d529d518d78210de462d6ab2` | `bf975e6bc2275cdd3d1c7f98f1d072c45258e713383115dae7b6390d76e6fb1b` |
| `CP1_01A_REV2_EV00` | `CP-1` | `161900c5` | `90917` | `5f011649bb72d362c7d1ec9c13bc9312bd86e7b414039072ad71d00c4c688f5e` | `4f5278276f3faf4d51b2a30a173228fd69d0311074f654fd7923333965a16afb` |
| `CP1_01B_EV01_PILOT` | `CP-1` | `5fd654fc` | `91075` | `04b1222a85c1cce7f0e53e6e1734baf07ff2a5dfbe9e3331b3f34d4b76c52f8c` | `14d8231e138dce337ddc4e881558fbfad7d41de0f416a58371f18bae9bfc0260` |
| `CP1_01C_EV01_D10` | `CP-1` | `df29943b` | `261680` | `23e51bd7222b240d11d9d2bf848079d16471695ca3f00caadba3c4d0633aad90` | `b8139fc0937a2362626ed55485a7351ce84a1c5c2c6576da5842fec12dfdffdb` |
| `CP2_02A_EV02_CORE_V2` | `CP-2` | `787ee7f8` | `180435` | `b1e60f2c0db42598e375af87b9dc609cade7f8b3b964c5141c9647ac2f522afd` | `86332783584257555ad32827b0a605651b7b7cb60f7303d3352a32b6a4212442` |
| `CP2_02B_EV03_FILL_BRIDGE` | `CP-2` | `787ee7f8` | `431023` | `fd4bde637cdf182ba842de5820be194abdf83ec50fb691684f7bc42ef1d69e41` | `6547e3485f1f69822c30759f65154b5c5d50f52d228857fc9c9632ee55ddf5f2` |
| `CP3_3A_U20_MOTHER_BASELINE` | `CP-3` | `a136a195` | `287303` | `fef2afab8df21e75f763ceca06938a93fefaee3af02099ac1cbaef46ea3f75f9` | `eb10d987bca7d953eda80b628295724fac8cb5f44549ee766623c751ac8e69bc` |
| `CP3_3B_PKG03_EV10_11_12` | `CP-3` | `a136a195` | `402093` | `8a0f66a7ae421e124097f09907a0961db96461d61694ffe4a8528e0a445609cf` | `7bfe4d40026d9318cd9d4ddc381a7169daf2151085ec74bd8d3bbeccc4c9a65c` |
| `CP3_3C_PKG04_EV16` | `CP-3` | `a136a195` | `354864` | `9363d582ee61f0fecc59d33728b0e981b2fe28eb046a79789524389877da3ae6` | `a1e6edc501d3da02aa5867db0351c98ed836146a3f30a996ce6097f7c52a12c2` |
| `CP4_4A_PKG05_EV14_EV13` | `CP-4` | `c264fe5a` | `431240` | `9a4762d8172fed31a1a1f3d4fb34fca3f9bb28b1c2fd01ab09e9aa7c426b8cb8` | `b443248b663c296f2d5c94d27e7189af55938beb157e4f567cbda93bbbb93b4d` |
| `CP4_4B_PKG07_EV30` | `CP-4` | `c264fe5a` | `402693` | `e988d5fb17635b8ee4066b7030110e0ccd7a3137f5fa827e6463580cc0212d43` | `88a61e7cd94c7c9d1a9ba9d793e549d92b636af446d1ac6af9d8a258024461d7` |
| `CP4_4C_X20_HANDOFF_BRIDGE` | `CP-4` | `c264fe5a` | `379265` | `e65d86a253232f08a51cc49eccb8666c658929a39683c03215bd110ed3caf711` | `599ad2c92308e8afda7530c91c0a4ca17a4757c30b6569c3169b905b02c98723` |
| `CP4_4D_PKG06_EV21` | `CP-4` | `c264fe5a` | `370317` | `973e83efeeac87250e56d1b6b6e79e428910c727756d86fd8ab013d7caa295ce` | `12a849d5ec23b5dd236ec98b6554c119ec6d0e3ea4e44023340761a259b13b9e` |

## 6. Governance, Protected Reconciliation & Budget

- **Protected Boundaries:** `core_v1` `FROZEN.sha256` `11/11`, `non_external_protected_files_identical = True`, `AGENTS.md` external parallel-session unstaged edit recorded with `0` builder opens/edits/reverts.
- **Budget (`5A`):** Builder wall `11.5197 / 20.0 min` (compute `0.0039 min`), CPU `0.000065 / 0.25 core-h`, Peak RSS `20.19 / 1024.0 MiB`, `within_all_caps = True`.
- **Relative Deliverable Links:** `AUTHORIZATION.md`, `PROTOCOL.json`, `INPUT_MANIFEST.json`, `EXPOSURE.json`, `FOLD_PROOF.json`, `BUDGET.json`, `PROTECTED_RECONCILE.json`, `INCIDENT.md`, `EV37_SUMMARY.md`, `ARTIFACT_MANIFEST.json`, `evidence/full_trial_master_ledger.json`, `evidence/exclusion_and_negative_heritage.json`, `evidence/dependency_dag.json`, `evidence/snapshot_registry.json`, `evidence/ledger_appends.json`.
