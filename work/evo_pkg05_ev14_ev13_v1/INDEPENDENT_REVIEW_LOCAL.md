# Independent Local RedTeam Audit — Package 05 (`EV14` + Conditional `EV13`)

**Work Order:** `LC5-EVO-D1.2` / `D-88 CP-4` / Container `4A` Package `05`  
**Auditor:** `redteam-pkg05` (fresh zero-history-sharing blank-context RedTeam Auditor)  
**Verification Level:** `FULL_REPLAY` (double clean `/tmp` offline stdlib replay + direct read-only `.venv` audit of local gitignored `d_only_local/*.parquet` + live repo immutability verification)  
**Prior Seal:** `work/evo_pkg05_ev14_ev13_v1/REDTEAM_PRIOR_SEAL.json` (sealed `2026-12-18T14:50:00Z` prior to listing or reading any file in `work/evo_pkg05_ev14_ev13_v1/`)  
**Verdict:** **`PASS_LOCAL_REDTEAM`** (with 3 non-blocking advisories: `ADV-RT-PKG05-01..03`)

---

## 1. Executive Verdict Summary

| Audit Axis | Scope | Independent Result | Status |
|---|---|---|---|
| Prior Seal Discipline | Zero-history blank context | `REDTEAM_PRIOR_SEAL.json` written at `2026-12-18T14:50:00Z` before listing/reading sandbox | **PASS** |
| Zip Safety & Manifest | `PKG05_REVIEW.zip` (`431,240` B = `0.4113 MiB`) | `61` entries (`60` manifest files + `ARTIFACT_MANIFEST.json`); `0` symlinks, `0` `..`, `0` host paths, `0` binaries, `0` hash/size mismatches | **PASS** |
| Double Clean `/tmp` Replay | `r1` & `r2` via `/usr/bin/python3 -B -W error::ResourceWarning` | `unittest` `8/8`, `verify` `0` errors, `tamper-test` `24/24`, `render --check-only` OK; `unpack == r1 == r2` 100% byte-identical | **PASS** |
| `RT-PKG05-CE-01` | Live `core_v2.guards` & TF lock attacks | `/tmp` symlink realpath, shallow `REPO_ROOT`, cutoff `>= 1704067200`, dual-lock cols, network lock, case-insensitive `OOT_2025/Vault_2026/MT4/T5-symbols` all BLOCKED (`ADV-RT-PKG05-01` on generic `A24`/`T5` dir tokens) | **PASS** (1 adv) |
| `RT-PKG05-CE-02` | `D1.2 §8.2 T02/X01`, `D-75`, fallback | Parent `(100,103,99,102)` & multiset bit-identical, ordered changed; unclosed parent & cross-contract rejected; `0` clock/symbol dummies in primary delta; fallback `max\|C_240 - B_240\| = 0.0` | **PASS** |
| `RT-PKG05-CE-03` | Independent Wilson 95% (`z=1.95996398454`, `N=2,000`) | All `9/9` P1 environments match to `<= 1.73e-18`; `P2_neg_ctrl` (`21/2000`) strictly graded under FP control (`0..126`) | **PASS** |
| `RT-PKG05-CE-04` | Direct `d_only_local/*.parquet` + from-scratch P2 | All 4 parquet SHA-256 match; `max(close_ts)=1703862000 < 1704067200`; `0` non-`D10` rows; `0/31006` parents missing in `01c` `clock_edges.parquet`; `0` H8 purge leaks; from-scratch `Δmacro` & `Brier_skill` match to `<= 3.82e-15` (`ADV-RT-PKG05-02` on non-voting H32 diagnostic purge) | **PASS** (1 adv) |
| `RT-PKG05-CE-05` | `EV13` conditional gate, `m_U=6` Holm, dedicated tables | `EV14` = `G2_SLOT_FAIL` (`p=0.068097`); `EV13` = `DEFERRED_NO_UPSTREAM_U_POSITIVE` (`p=1.0`, NOT run); `m_U=6` Holm `0/6` rejected; `historical_partial_snapshots` compliant; `lead_lag` no-backfill verified | **PASS** |
| `RT-PKG05-CE-06` | Ledger, `core_v1`, upstream sandboxes & deps | Ledger pre-CP-3 (`319` lines, `212,541` B, `3f95d236...`) & pre-4A (`331` lines, `227,694` B, `8df1cd39...`) exact; `4` valid rows (`trial_id 423..426`); `core_v1/FROZEN.sha256` `11/11`; `PROTECTED` `1,309/1,309`; `upstream_deps` `98/98`; `0` sealed upstream sandbox edits | **PASS** |
| `RT-PKG05-CE-07` | Deep semantic tamper attacks with re-signed manifest | `12/12` resigned semantic attacks caught by `verify_pkg05.py` (`ADV-RT-PKG03-02`, `ADV-RT-EV16-01/02`, `ADV-CP2-GEM-02`, cutoff, `PROTOCOL` cross-checks, `m_U != 6`) | **PASS** |

**Allowable Conclusion Scope:**
- Engineering / G0 isolation, `EV14` P0 blind precheck, `EV14` P1 `Control-N3_v3` calibration (`CALIBRATION_PASS`, `9/9`), `EV14` P2 isolated scoring (`G2_SLOT_FAIL`, `p = 0.068097`), `EV13` hard conditional deferral (`DEFERRED_NO_UPSTREAM_U_POSITIVE`, `p = 1.0`), and the complete `CP-4` `m_U = 6` Holm table (`0/6` rejected) are all independently verified and locally acceptable (`PASS_LOCAL_REDTEAM`).
- Next authority remains `NEXT_NONE` (no promotion to `X20`/`G3`/action layer, no `OOT_2025`/`Vault_2026`/`A24`/`T5` access, no `EV13` execution).

---

## 2. Double Clean `/tmp` Offline Replay & Zip Integrity

- **Archive:** `work/evo_pkg05_ev14_ev13_v1/PKG05_REVIEW.zip`
  - Size: `431,240` bytes (`0.4113 MiB`, strictly `< 5 MiB`)
  - SHA-256: `9a4762d8172fed31a1a1f3d4fb34fca3f9bb28b1c2fd01ab09e9aa7c426b8cb8`
  - Entries: `61` files (`60` manifest entries + `ARTIFACT_MANIFEST.json`), `0` symlinks, `0` parent-traversal (`..`) or absolute paths, `0` binary/null-byte/forbidden-extension files, `0` host-path (`/Users/`, `/home/`) leaks, `0` unlisted/missing/mismatched files against `ARTIFACT_MANIFEST.json`.
- **Clean Extraction & Determinism (`r1` = `/tmp/rt_pkg05_r1`, `r2` = `/tmp/rt_pkg05_r2`):**
  - Interpreter: `/usr/bin/python3 -B -W error::ResourceWarning` (pure stdlib `3.9.6`)
  - `unittest discover -s tests -t . -v`: `r1` rc=0 (`8/8` OK, `0.071s`), `r2` rc=0 (`8/8` OK)
  - `src/verify_pkg05.py verify --bundle-dir .`: `r1` rc=0, `r2` rc=0 (`ok: true`, `errors: []`, `ast_files_checked: 27`, `blocked_entries_verified: 14`, `stage_audit_events_sum: 5089 == trace_audit.total_events: 5089`, `locked=0`, `repo_other=0`, `network=0`)
  - `src/verify_pkg05.py tamper-test --bundle-dir . --tmp-dir /tmp/rt_pkg05_tamper_{r1,r2}`: `r1` rc=0 (`24/24` caught), `r2` rc=0 (`24/24` caught)
  - `src/render_report.py --bundle-dir . --check-only`: `r1` rc=0 (`{"command": "render-check", "ok": true}`), `r2` rc=0
  - Byte-exact invariance: `unpack == r1_after == r2_after` (`True`), and `verify`, `tamper-test`, and `render-check` stdouts are 100% byte-identical across `r1` and `r2`.
- **Independent AST Scan & Trace Recomputation:**
  - Independent AST scan across all `27` `.py` files in `src/`: `0` forbidden network or repo imports.
  - Independent parse of `evidence/file_access_trace.jsonl`: `5,089` total events (`venv_runtime: 4304`, `whitelisted_d10_parquet: 662`, `sandbox_exclusive: 89`, `e01_readonly_metadata: 12`, `system_runtime: 9`, `subprocess_allowed: 1`, `locked_domain_denied: 8` [blocked], `repo_other_denied: 2` [blocked], `fs_link_denied: 1` [blocked], `fs_mutation_denied: 1` [blocked]). Exact stage sum: `51 (panel_parent) + 1174 (panel_worker) + 1052 (p0) + 703 (p1) + 1061 (p2_forecasts) + 1048 (p2_scorer) = 5089` (`0` self-open delta per `ADV-RT-EV16-01`).
- **`REPORT.md` SE Subtitle Clarity (`ADV-RT-EV16-03`):**
  - Section 4.1 explicitly labels `Bootstrap SE / bounds — ADV-RT-EV16-03` and `(Boot)` on all bootstrap CI/p columns.
  - Section 4.2 explicitly labels `analytic cluster SE bounds — ADV-RT-EV16-03, non-voting` and `(analytic SE)` on all analytic CI columns.
  - Section 5 explicitly labels `(analytic SE)` on landmark delta columns.
- **Cleanup:** Both `/tmp/rt_pkg05_r1` and `/tmp/rt_pkg05_r2` (and tamper temp dirs) removed (`tmp_cleaned: true`).

---

## 3. Adversarial Counterexample Results (`RT-PKG05-CE-01..07`)

### `RT-PKG05-CE-01`: `core_v2.guards` Live Hostile Attacks & Timeframe Lock
- Shallow `REPO_ROOT` (`/tmp/x/src/core_v2`): `locate_repo_root_fail_closed` returned `None` (fail-closed verified).
- `/tmp` symlink pointing to `e08_backtest/core_v1/sim.py` opened under active `RuntimeAuditController`: **BLOCKED** (`LockedDomainViolationError`).
- Live `socket.socket().connect(("1.1.1.1", 80))` under active `RuntimeAuditController`: **BLOCKED** (`NetworkLockError`).
- Cutoff `None`, `1704067200`, `1704067201`: **BLOCKED** (`CutoffViolationError`); `1704067199`: **ALLOWED**.
- Dual-lock columns (`volume`, `open_interest`, requested `fp_h8`, schema `fp_state`): all **BLOCKED** (`ColumnGuardError`).
- Case-insensitive forbidden tokens & poisoned whitelist: `OOT_2025`, `oot_2025`, `Vault_2026`, `vault_2026`, `MT4`, `mt4_x`, `CFFEX_IM`, `GFEX.lc` all **BLOCKED** (`LockedDomainViolationError`).
- Timeframe expansion check on `INPUT_MANIFEST.json`: `1m = 330`, `5m = 330`, `15m = 1` (solely `CZCE_OI701/15m.parquet`, the documented E01 historical fallback where `1m`/`5m` does not exist in `tq-pro-archive`), `30m = 0`, `120m = 0`, `1d = 0`. Zero forbidden timeframe expansion.
- **Finding (`ADV-RT-PKG05-01`, non-blocking):** Generic directory tokens `A24` and `T5` (e.g., `market-data/A24/c.parquet`, `market-data/T5/d.parquet`) are not listed in `FORBIDDEN_PATH_TOKENS`, so a synthetic poisoned whitelist containing literal `A24`/`T5` directory names is not rejected by `validate_input_path` alone (actual T5 symbols `CFFEX_IM`/`CZCE_SH`/`GFEX_lc`/`SHFE_ao`/`SHFE_br` and `>= 1704067200` cutoff are blocked, and zero A24/T5 paths appear in `INPUT_MANIFEST.json` or `file_access_trace.jsonl`).

### `RT-PKG05-CE-02`: `D1.2 §8.2 T02 & X01`, `D-75` Purity, and Missing-Child Fallback
- Exact `T02` child bars `(100/103/100/100, 100/100/99/100, 100/101/100/101, 101/102/101/102)` vs swapped first 2:
  - Aggregated parent OHLC: `{"open": 100.0, "high": 103.0, "low": 99.0, "close": 102.0}` for both A and B (bit-identical).
  - Unordered child multiset block: bit-identical (`True`).
  - Ordered child block: strictly different (`True`).
- `X01` rejections verified: unclosed parent lookahead (`UNCLOSED_PARENT_LOOKAHEAD`), cross-contract splice (`CROSS_CONTRACT_SPLICE`), direct ordered/multiset call on `< 4` children (`MISSING_CHILD_NO_ORDERED_BLOCK` / `MISSING_CHILD_NO_MULTISET_BLOCK`), and fallback routing (`PURE_PARENT_BASELINE_BOTH_ARMS`).
- `D-75` purity check: `0` clock or symbol dummy columns in `BASE_FEATURES` (23 cols), `ORDERED_COLS` (12 cols), or `MULTISET_COLS` (12 cols).

### `RT-PKG05-CE-03`: Independent From-Scratch Wilson 95% (`z = 1.95996398454`, `N = 2,000`) Audit of `EV14` P1
| Environment | Gate Kind | Count `k / 2000` | Recomputed Verdict | Reported Verdict | Max CI Bound Abs Diff |
|---|---|---:|---|---|---:|
| `EV14_G2_N0` | FP (`0..126` PASS) | 20 | PASS | PASS | `0.0` |
| `EV14_G2_N1` | FP (`0..126` PASS) | 18 | PASS | PASS | `0.0` |
| `EV14_G2_N2` | FP (`0..126` PASS) | 17 | PASS | PASS | `1.73e-18` |
| `EV14_G2_N2_step` | FP (`0..126` PASS) | 19 | PASS | PASS | `0.0` |
| `EV14_G2_N3` | FP (`0..126` PASS) | 18 | PASS | PASS | `0.0` |
| `EV14_G2_N4` | FP (`0..126` PASS) | 24 | PASS | PASS | `0.0` |
| `EV14_G2_P2_neg_ctrl` | FP (`0..126` PASS, strict FP control) | 21 | PASS | PASS | `8.67e-19` |
| `EV14_G2_P1_delta` | Power (`>= 1,636` PASS, nom reject) | 2000 | PASS | PASS | `0.0` |
| `EV14_G2_P1_2delta` | Power (`>= 1,636` PASS, full promo) | 2000 | PASS | PASS | `0.0` |

- `EV14_G2_P2_neg_ctrl` is confirmed graded strictly under `FALSE_POSITIVE_MAX_126_PASS_127_173_HOLD_GE174_FAIL`, never as a positive power control.

### `RT-PKG05-CE-04`: Direct Read-Only Audit of `d_only_local/*.parquet` & From-Scratch `EV14` P2 Recomputation
- **SHA-256 & Domain Integrity (via `./.venv/bin/python3`):**
  - `pkg05_240m_pool.parquet` (`62,012` rows): SHA-256 matches `panel_manifest.json`; `max(close_ts) = 1703862000 < 1704067200`; `0` non-`D10` rows.
  - `pkg05_240m_blind_train_y.parquet` (`62,012` rows): SHA-256 matches `panel_manifest.json`; 100% of outer (`close_ts >= 1577836800`) integer `Y` cols == `-999`; all future diagnostic columns (`r_h8`, `resolved_by_h32`, `ll_*`) absent.
  - `ev14_outer_forecasts.parquet` (`35,788` rows, years `2020..2023`): SHA-256 matches both `forecasts_manifest_ev14.json` and `p2_ev14_scores.json`; `max(close_ts) = 1703771100 < 1704067200`; `0` non-`D10` rows.
- **`01c` `clock_edges.parquet` Alignment:** All `31,006` unique `(symbol, contract_id, close_ts)` eligible `240m` parents in `pkg05_240m_pool.parquet` are present in `work/evo_ev01_01c_d10_v1/d_only_local/clock_edges.parquet` (`0` missing).
- **Primary `H8` Purge Verification:** Across all 4 outer walk-forward folds (`2020..2023`), `0` training rows have `maturity_close_ts_h8 >= v_ts` (`25480 / 33082 / 42316 / 51646` train rows checked, `0` leaks).
- **Missing-Child Fallback Bit-Identity (`12,144` incomplete-child outer H8 rows):**
  - `max|C_240 - B_240| = 0.0`, `max|C_240 - B0_parent| = 0.0`, `max|C_240_u20 - B_240_u20| = 0.0`, `max|C_240_u20 - B0_parent_u20| = 0.0`.
- **From-Scratch P2 Metric Recomputation vs `evidence/p2_ev14_scores.json`:**

| Comparison | Recomputed `Δmacro_OVR_AUC[0,1]` | Abs Diff vs Evidence | Recomputed `Brier_skill` | Abs Diff vs Evidence |
|---|---:|---:|---:|---:|
| `primary_full_C_240_vs_B_240` | `+0.0022797442` | `2.53e-15` | `+0.0003932050` | `0.0` |
| `complete4_subset_C_240_vs_B_240` | `+0.0033767025` | `1.25e-16` | `+0.0006007530` | `0.0` |
| `u20_aligned_full_C_240_vs_B_240` | `+0.0023052118` | `3.82e-15` | `-0.0003029489` | `0.0` |
| `multiset_value_full_B_240_vs_B0_parent` | `+0.0008278802` | `3.79e-15` | `-0.0001116240` | `0.0` |

- **Finding (`ADV-RT-PKG05-02`, non-blocking):** In `src/ev14_models.py` L218, `wf_fit_predict_ev14` reuses `purge_end_ts_h8_plus4` for the non-voting `H32_parallel_diagnostic` (`horizon=32`) rather than a horizon-specific `H32 + 4` purge timestamp. Consequently, `156 / 202 / 284 / 190` (`0.67% / 0.68% / 0.76% / 0.42%`) of H32 diagnostic training rows in folds `2020..2023` mature at or after `v_ts`. Primary `H8` is completely unaffected (`0` purge overlaps), `H32_parallel_diagnostic` is strictly non-voting (`DIAGNOSTIC_ONLY_NEVER_REPLACES_H8`), and even with that boundary overlap H32 remains clearly non-significant (Bonferroni LB `-0.003957` macro / `-0.000285` Brier).

### `RT-PKG05-CE-05`: `EV13` Conditional Gate, Complete `m_U = 6` Holm Table, & Dedicated EV14 Tables
- `EV14` failed G2 (`G2_SLOT_FAIL`: `Δmacro = +0.002280 < 0.020`, `Brier_skill = +0.000393 < 0.020`, Bonferroni `m=6` LBs negative `-0.001392` / `-0.000261`, `p_slot = 0.068097`).
- Verified upstream U positives among `{EV10, EV11, EV14}` = `0` (`EV10` P1 fail `p=1.0`; `EV11` G2 fail `p=0.689016`; `EV14` G2 fail `p=0.068097`).
- `EV13` (`U_SLOT_05_EV13`) strictly NOT executed: `ev13_unlocked = false`, `final_status = DEFERRED_NO_UPSTREAM_U_POSITIVE`, `p = 1.0`, slot 5 preserved (`m_U = 6` never shrunk).
- Independent Holm recomputation for `m_U = 6` matches `evidence/family_manifest.json:holm_master_table_cp4` identically (`0/6` rejected):
  1. `EV14`: `p = 0.068097` vs `0.05/6 = 0.008333` (`False`)
  2. `EV16`: `p = 0.445878` vs `0.05/5 = 0.010000` (`False`)
  3. `EV11`: `p = 0.689016` vs `0.05/4 = 0.012500` (`False`)
  4. `EV10`: `p = 1.000000` vs `0.05/3 = 0.016667` (`False`)
  5. `EV13`: `p = 1.000000` vs `0.05/2 = 0.025000` (`False`)
  6. `SEC10_3`: `p = 1.000000` vs `0.05/1 = 0.050000` (`False`)
- `ADV-RT-EV16-02` verified: superseded snapshots (`holm_partial_table`, `holm_partial_table_final`, `holm_master_table_cp3`) live strictly under `historical_partial_snapshots`; `0` legacy top-level keys remain.
- Dedicated EV14 tables (`parent_child_map.json`, `intrabar_order.json`, `lead_lag.json`) verified against `pkg05_240m_pool.parquet`: `lead_lag` uses strictly closed `60m` children after parent close `t` (`hit_within_h8_rows = 31914`, `median_first_touch = 7.0`, `0` hit rows misclassified as unresolved at landmarks `k ∈ {1,2,4,8,16}`, zero backfill to parent open).

### `RT-PKG05-CE-06`: Ledger Immutability, `core_v1`, Sealed Upstream Sandboxes, & Upstream Dependencies
- `runs/evolution_ledger.jsonl` (`335` lines, `232,902` B):
  - Pre-CP-3 prefix (`319` lines, `212,541` B): SHA-256 `3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a` — **EXACT MATCH**.
  - Pre-4A prefix (`331` lines, `227,694` B): SHA-256 `8df1cd39aeedb36a6e0f4d4218dd4a5d2904cb50c8b7a1ce9273d4fde226360f` — **EXACT MATCH**.
  - Lines `320..331`: SHA-256 `f24eb377a986b492eb15862432c1197bac2365a955062a99db4bd1a068f5ca2c` — **EXACT MATCH**.
  - Append-only 4A rows (`lines 332..335`): valid JSON, sequential `trial_id = 423` (`EV14_PRE_REGISTERED`), `424` (`EV14_FINAL_RESULT`), `425` (`EV13_CONDITIONAL_GATE_EVALUATED`), `426` (`EV13_FINAL_RESULT`).
- `e08_backtest/core_v1/FROZEN.sha256`: `11/11` files verified OK via `shasum -a 256 -c FROZEN.sha256`.
- `PROTECTED_BEFORE.json == PROTECTED_AFTER.json` (`1,309` files, `0` live mismatches on disk).
- Sealed upstream sandboxes (`CP-1..CP-3`): `0` byte edits (`git status --porcelain` confirms zero modified/untracked files under `e08_backtest/core_v1`, `work/e01_*..e03_*`, `work/evo_ev00*..evo_ev03*`, `work/evo_u20_*`, `work/evo_pkg03_*`, `work/evo_pkg04_*`).
- Live verification of `PROTOCOL.json:upstream_work_order_dependencies`: `98/98` file paths, SHA-256 hashes, and byte sizes verified on disk with `0` mismatches.

### `RT-PKG05-CE-07`: Deep Semantic Tamper Attacks Bypassing `ARTIFACT_MANIFEST.json`
Every attack below mutated target files AND re-signed `ARTIFACT_MANIFEST.json` (both `size_bytes` and `sha256`), then ran `verify_pkg05.verify_bundle(cd, check_manifest=True)`. All `12/12` were caught:
1. Delete 5 benign lines from `file_access_trace.jsonl` -> `TRACE_TOTAL_EVENTS_MISMATCH:5084!=5089`, `ADV_RT_EV16_01_STAGE_SUM_MISMATCH:stage=5089!=trace=5084`.
2. Delete 5 benign trace lines + forge `EXPOSURE.trace_total_events = 5084` -> `ADV_RT_EV16_01_STAGE_SUM_MISMATCH:stage=5089!=trace=5084`, `REPORT_MD_MISMATCH`.
3. Inject spoofed locked open (`e08_backtest/core_v1/sim.py` as `sandbox_exclusive`) -> `LOCKED_DOMAIN_OPEN_NONZERO`, `TRACE_TOTAL_EVENTS_MISMATCH`.
4. `EXPOSURE.max_close_ts_shanghai = 1704067200` -> `CUTOFF_BREACH_EXPOSURE.max_close_ts`.
5. `parent_child_map.max_close_ts_shanghai = 1704067200` -> `CUTOFF_BREACH_parent_child_map.max_close_ts`.
6. `PROTOCOL.p1_calibration_n_rounds = 1500` vs P1 `2000` -> `PROTOCOL_VS_P1_N_ROUNDS_MISMATCH`.
7. `PROTOCOL.family_manifest_ref.m_U = 5` vs `family_manifest.m_U = 6` -> `PROTOCOL_FAMILY_M_U_MISMATCH`.
8. `PROTOCOL.blocked_out_of_scope_and_locked_domains[0].status = "EXEMPTED"` -> `ADV_CP2_GEM_02_BLOCKED_VIOLATION`.
9. `p0_blind_precheck.blocked_outer_y_in_p0[0].status = "MASKED"` -> `ADV_CP2_GEM_02_BLOCKED_VIOLATION`.
10. `family_manifest.m_U = 5` -> `FAMILY_M_U_NOT_6`.
11. Coordinated `family_manifest.m_U = 5` AND `PROTOCOL.family_manifest_ref.m_U = 5` -> `FAMILY_M_U_NOT_6`.
12. Legacy top-level key `holm_master_table_cp3` in `family_manifest.json` -> `ADV_RT_EV16_02_LEGACY_TOPLEVEL_KEY`.

---

## 4. Non-Blocking Advisories (`ADV-RT-PKG05-*`)

1. **`ADV-RT-PKG05-01` (Defense-in-depth on `FORBIDDEN_PATH_TOKENS`):** Add left-boundary-matched generic domain directory tokens (`"/a24/"`, `"a24_"`, `"/t5/"`, `"t5_"`) to `core_v2/guards.py:FORBIDDEN_PATH_TOKENS` so a poisoned whitelist referencing literal `A24/` or `T5/` directories fails closed at `validate_input_path` even before symbol/cutoff checks. *(Zero exposure in PKG05; all 5 T5 symbols, `OOT_2025`, `Vault_2026`, `MT4`, `H20`, and `>= 1704067200` already blocked.)*
2. **`ADV-RT-PKG05-02` (Horizon-specific purge for non-voting `H32_parallel_diagnostic`):** In `src/ev14_models.py` L218, `wf_fit_predict_ev14` reuses `purge_end_ts_h8_plus4` when fitting the non-voting `H32_parallel_diagnostic`, leaving `156 / 202 / 284 / 190` (`0.42%–0.76%`) of H32 diagnostic training rows across `2020..2023` maturing across the outer fold boundary. Primary `H8` has `0` purge overlaps, and H32 is non-voting and fails regardless; future multi-horizon scripts should compute horizon-specific `purge_end_ts_h{H}_plus4`.
3. **`ADV-RT-PKG05-03` (Cosmetic table sort order in `REPORT.md` Section 5):** `src/render_report.py` L210 iterates `ll["landmarks"].items()` in JSON sorted-key order, placing `k_16_60m_bars` above `k_1_60m_bars`. Future renderers should sort landmarks numerically by `landmark_60m_children`.
