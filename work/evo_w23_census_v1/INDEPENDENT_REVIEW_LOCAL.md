# LC5-EVO-D1.2.1 · `W23-G0` Independent Local Red-Team Review Report (Round 1 -> Round 2 Closure)

**Final Verdict: `PASS` (`REDTEAM_PASS` · Engineering Local Verification Passed; Capacity Per-Pool Split Preserved) · `NEXT_NONE`**

- **Audit trail**: Round 1 (`2026-12-20T08:16Z–08:30Z`) issued `REVISE_LOCAL` on 2 blocking defects (`BLOCKER-W23G0-01`, `BLOCKER-W23G0-02`) + 2 non-blocking advisories (`ADV-W23G0-01..02`); Round 2 (`2026-12-20T08:42Z–08:46Z`) independently verified closure of all 4 items with `0` residual blockers (`PASS`).
- **Final reviewed package (Round 2)**: `work/evo_w23_census_v1/` (`W23-G0_REVIEW.zip` SHA-256 `505965411892ae318cc65c5c12b6c6602011803096156c8eab0d2db73941fdaa`, `160,049` bytes; `ARTIFACT_MANIFEST.json` SHA-256 `9aa320a7424a889f60c799b553be8f48034fc6ccc7cb64a565e181df40245abf`, `2,988` bytes; `evidence/summary.json` canonical SHA-256 `73e6902921977d81f8a947b0f4508606acc0ba95d91346c3b790dd4f7f50ffff`; `REPORT.md` SHA-256 `67b8872d8803a83990b982bbfc4420099409f15f4ddff6e6d88d3f4c960e305a`).
- **Round 1 historical reviewed package**: `W23-G0_REVIEW.zip` SHA-256 `4f3e5896b2a6746be63330d8a378a40b75774d5c03fd8dd0f553bce8f9b6ee38` (`153,772` bytes), `ARTIFACT_MANIFEST.json` SHA-256 `aff2bb3cfc0b0878e26c8206dc2259cfac0c829f4ec2fdbfd31173638f2e625e` (`2,988` bytes).
- **Reviewer role**: `reviewer-redteam-w23g0` (zero-context independent reviewer; zero participation in implementation).
- **Blind-seal chronology (strictly prior to package contact)**:
  - `sealed_at_utc`: `2026-12-20T08:20:50.762106Z`
  - `first_opened_package_at_utc`: `2026-12-20T08:21:03.536950Z` (strictly `+12.77s` after prior seal)
  - `REDTEAM_PRIOR_SEAL.json` SHA-256: `537f64b6ae06c66f9b8a9dba8a3df3a0394b34e6a49d5659eb8c114cfc41a457` (`17,559` bytes, canonical `.12f` JSON, `19` prior counterexamples)
  - Independent exact-Fraction prior oracle script SHA-256: `6b8070457d4c5756df6967aafe23d68eb83d12ccdae67b2bcb6b01c7f148934b`
- **Frozen dual contracts independently verified**:
  - `handoff/lifecycle_to_batch5_20261216/D1_2_1_CLOSE.md`: `1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775` (`9,135` bytes, MATCH)
  - `handoff/lifecycle_to_batch5_20261216/D1_2_1_ANTIGRAVITY.md`: `7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7` (`29,083` bytes, MATCH)
  - Fixed parent commit `8d65cf6abfd56ed9935862685aeca8825870b1b9` checked via `git show` (`BLUEPRINT_RC2_1.md` §3.3, L476–500; `EVOLUTION_ADDENDUM_D1_2.md` §3.2, §10.4; `work/LC5_EVO_CHECKPOINT_GATE.md` still `PENDING_CLOUD_GEMINI_FINAL_SIGNOFF`); actual parent `8486a39f266e97a51c4f082a3b2fa168c64694a3` advancement log (`15` commits) verified; `CP5_GEMINI_REVISION_REVIEW.md` §D verbatim verdict slice (`L1812..L1860`) SHA-256 `3b6f24dff6ffb275d5ec2222e94fd620f849977af2e4c97f6ebf52eeddd781ca` independently matched.

---

## 1. Executive Verdict & Blocking Defects Summary

Core Stage-1 mathematical engineering, pure-OHLC exact integer arithmetic, 4-family causal two-row event generation (`30,794` events across all `10` D10 symbols / `331` segments), strictly-prior-year `ceil(0.9n)` thresholds (`2016` unbackfilled), private semantic commitments, protected-zone integrity, and public whitelist sanitization all passed 100% independent replay with zero mismatches.

However, independent code audit and adversarial manifest-resigned attacks uncovered **2 reproducible blocking defects** (`BLOCKER-W23G0-01` and `BLOCKER-W23G0-02`) that require local revision before cloud submission:

| ID | Severity | Component | Finding Summary | Required Fix |
|---|---|---|---|---|
| `BLOCKER-W23G0-01` | **BLOCKER** | `src/folds.py:244` | Training-fold 4-bar purge rule `elif (not has_h36) or (t_h36 >= bound_start)` treats missing same-contract bar `t+36` on already-expired historical contracts as `REJ_FOLD_TRAIN_PURGE_4BAR_BUFFER`, falsely rejecting `18` outer-train and `12` inner-train H32-mature events located `461..5,361` active 60m bars (`80..1,059.5` days) before `bound_start`. Violates `D1_2_1_ANTIGRAVITY.md` §3 ("do not treat H32+4 as a new prediction horizon"). | When `has_h32` and `t_h32 < bound_start`, check `t_h36 < bound_start` if `has_h36`, else check symbol-level active clock count in `(t_h32, bound_start) >= 4` (pure clock, zero prices). Add regression unit test; re-run Stage-2 clock join and re-seal. |
| `BLOCKER-W23G0-02` | **BLOCKER** | `src/checks.py` (`verify.py --public`) | Two manifest-resigned semantic tamper attacks bypassed `verify.py --public` with exit `0` (`all_passed=True`): (a) mutating `coverage.*.outer_folds.*.nonoverlap_t32.n_nonoverlap_t32` (`+10`, breaking sum of `by_symbol` and contradicting `capacity_scenarios.*.synthetic_base_rate_scenarios_nonoverlap_t32`) + re-rendering `REPORT.md`; (b) mutating `phase_counts.*.by_year_emitted` (`+5`, breaking sum vs `totals` and `families.*.by_year`). Also missing cross-checks on `coverage.*.n_fold` vs `n_fold_by_symbol`/`n_fold_by_side`/`sync_30d.total_events` and `fold_thresholds` 2017–2023 `k_index_1based == (9*n+9)//10` & `theta_v10_float`. | Close all 4 public cross-conservation checks in `src/checks.py::verify_public_package` with strict `int` checks, and add both stealth attacks (`atk6`, `atk7`) into `run_tamper_test_suite`. |

Non-blocking hygiene advisories (recommended to address in the same local revision):
- `ADV-W23G0-01`: `BUDGET.json` / `evidence/audit.json` (`1.0915 min / 0.016612 core-h`) is snapshotted in `src/run_w23_census.py` prior to running `run_tamper_test_suite` and final ZIP sealing, omitting the trailing `4.74s / 0.001037 core-h` recorded in `ATTEMPT_LEDGER.jsonl` `seq=15` (`1.1706 min / 0.017649 core-h`). Align final budget snapshot after tamper verification or label pre-final-seal vs total explicitly.
- `ADV-W23G0-02`: Document two verified protocol-edge observations for cloud reviewer clarity (no FSM change required): (i) `s_bend` has `232` triggers and `rail_switch` has `102` triggers where the prior bar had `h <= 0` and the trigger bar turned `h > 0` (consistent with literal contract wording and independent blind oracle); (ii) `SHFE.sn1701` has `2` missing trading-day gaps during early non-active pre-main bars (`347..387` bars prior to first active bar, zero impact on any active indicator or event).

---

## 2. Four-Tier Evidence Stratification Matrix

| Verification Item | Tier | Method & Independent Result |
|---|---|---|
| Dual frozen contract hashes & fixed parent commit §3.3 / §3.2 / §10.4 | `REPLAYED` | Independent SHA-256 & `git show 8d65cf6a` verified 100% match. |
| Protected zones (`evolution_ledger.jsonl`, `core_v1/FROZEN.sha256`, dirty worktree) | `REPLAYED` | Ledger `345` lines (`00ce1ee7...`), `core_v1` `11/11` OK, `PROTECTED_BEFORE == AFTER`, `0` unauthorized mutations. |
| 19 blind prior counterexamples vs `src/{exact_math,w23_fsm,canonical}.py` | `REPLAYED` | `17/17` direct oracle/FSM/canonical parity checks passed; `5/5` mandated manifest-resigned tamper vectors caught, **`2/3` stealth tamper vectors bypassed (`BLOCKER-W23G0-02`)**. |
| Full 10-symbol (`331` segments) D10 60m OHLC pure-`Fraction` independent re-run | `REPLAYED` | Independent PyArrow `< 1704038400` pushdown + pure-OHLC + `Fraction` indicators/thresholds/FSMs matched **`30,794 / 30,794`** events (`0` mismatched segments) and `8/8` annual thresholds in `21.61s`. |
| Private `.jsonl.gz` semantic SHA-256 & cell-by-cell `summary.json` reconciliation | `REPLAYED` | All 3 semantic SHA-256s matched (`events=30,794`, `clock_index=268,460`, `fold_mapping=297,941`); `0` mismatches between `private_local/` and `summary.json`; causal two-row append integrity `100%` (`18,387` observe + `12,407` update/confirm, `0` mutations, `0` price columns in `clock_index`). |
| Expanding fold purge/embargo (`H32 + 4` buffer) semantic audit | `REPLAYED` | **FAIL (`BLOCKER-W23G0-01`)**: `18` outer-train and `12` inner-train H32-mature events on expired contracts (`461..5,361` active bars before `bound_start`) falsely rejected as `REJ_FOLD_TRAIN_PURGE_4BAR_BUFFER`. |
| Dual blank offline directory replay (`/tmp/w23g0_rt_a_<pid>` & `/tmp/w23g0_rt_b_<pid>/nested`) | `REPLAYED` | `verify.py --public` deterministic double-run `100%` identical across both dirs (`rc=0`, `guard_repo_is_none=True`, `10/10` sentinels); `--tamper-test` `15/15` identical; `unittest` `15/15` OK; temp dirs removed immediately. |
| Whitelist sanitization, ZIP byte-parity & static privacy scan | `REPLAYED` | `27/27` ZIP entries byte-identical to disk; `scripts/check_d121_public_whitelist.py` rules `PASS`; `0` host paths, credentials, emails, symlinks, `__pycache__`, or `.pyc`; all public JSON files canonical `.12f`. |
| `EXPOSURE.json`, `INCIDENT.md`, `ATTEMPT_LEDGER.jsonl`, `FOLD_PROOF.json` | `ARTIFACT_ONLY` | Verified internally consistent, `0` locked-domain exposure, `DCE.p` `INC-E01-S2-01` retained; noted `ADV-W23G0-01` tail budget gap (`1.0915` vs `1.1706` min). |
| `AUTHORIZATION.md`, `SCOPE.json` CP-5 gate split disclosure | `DOCUMENT_ONLY` | Verified explicit separation of `CP5_GEMINI_REVISION_REVIEW.md#§D` vs `LC5_EVO_CHECKPOINT_GATE.md` `PENDING_CLOUD_GEMINI_FINAL_SIGNOFF`. |
| Real labels (`Y`), class counts, real G1 AUC/power, PnL, 2024+/T5/2025-26, GPU | `UNVERIFIED` | Out of scope (`NOT_MEASURED_BLIND_CENSUS_ONLY`, `0` science tickets). |

---

## 3. Detailed Audit Findings

### 3.1 Independent Prior Oracle & Full 10-Symbol Exact-Fraction Replay (PASS)
- All 4 families (`s_bend`, `arc`, `sprint_breath`, `rail_switch`) verified against blind prior `fractions.Fraction` state machines:
  - `s_bend`: non-recovering observe kept (`observe` only), rail break cancels pending confirm without stale attach, post-confirm lock held until rail break, causal two-row append never mutates observe row, dual pools (`s_bend_observe` & `s_bend_confirm`) independently preserved.
  - `arc`: canonical velocity sequence `-4,-3,-2,-1,0,+1` emits observe at point 4 and update at point 6 (`state_age=2`); only 2 positive accelerations emit nothing; pullback (`accel < 0`) cancels wait without stale attachment.
  - `sprint_breath`: exact integer `(9*n + 9)//10` order statistic verified against float `0.9*n` pitfalls; `2016` strictly `UNKNOWN_NO_PRIOR_YEAR` (`0` sprints, no backfill); validation mutation/truncation leaves training thresholds bit-identical; continuous acceleration keeps sprint with `0` breaths; breath separates `rail_held` vs `rail_broken` (plus `both_rails_held`); non-expanding `g` blocks sprint.
  - `rail_switch`: same-bar double cross rejected (`1,717` diagnostic count, `0` entries); unresolved wait keeps observe; `recover` (`1,461`), `outer_break` (`2,478`), and `conflict` (`88`) strictly mutually exclusive.
  - Cross-family & engineering: exact 72-bar OHLC MA10/20/35/TR/ATR60 parity, RC2.1 §3.3 positive-domain additive mirror symmetry (`+1 <-> -1`) and out-of-domain non-clamping check, multi-family coexistence with no W20 filter and no OR merge, contract roll/gap reset vs normal session closure preservation, canonical `.12f` binary64 JSON (`-0.0 -> 0.000000000000`, `bool != int`, rejects `NaN/±Inf/duplicate keys`), and `.jsonl.gz` repackaging semantic SHA-256 invariance all verified.
- Full 10-symbol independent re-run from whitelisted D10 60m parquets (`331` segments, `268,460` segment bars, `107,685` active bars, `107,092` ATR60-valid bars, `0` OHLC envelope anomalies, `0` active `sum_tr60==0`, `0` active missing trading-day/daytime gaps):
  - `8/8` annual `r10` 90th-percentile thresholds (`2016` unknown, `2017..2023` exact rationals) 100% matched.
  - `30,794 / 30,794` events matched across all `331` segments (`0` mismatched segments).

### 3.2 Blocking Defect `BLOCKER-W23G0-01`: False Training-Fold Purge on Expired Historical Contracts
- **Root cause**: `src/folds.py:244` evaluates `elif (not has_h36) or (t_h36 is not None and t_h36 >= bound_start):` for training rows.
- **Concrete counterexample (anonymized, no per-event dump)**: In `SHFE.ni` during early `2020`, a `rail_switch_observe` event matured cleanly at `H32` (`has_h32 = True`), leaving `1,538` active 60m bars (`329.5` days) before `outer_2021_train` validation start (`2021-01-01`), `3,453` active bars before `2022-01-01`, and `5,361` active bars (`1,059.5` days) before `2023-01-01`. Because that 2020 contract expired `1..3` bars after `t+32` (`has_h36 = False`), `src/folds.py:244` classified it as `REJ_FOLD_TRAIN_PURGE_4BAR_BUFFER` in all three expanding outer training folds.
- **Exact quantified impact across primary capacity pools**:
  - `s_bend_observe`: `outer_2021_train` `2184 -> 2185` (`-1`), `outer_2022_train` `2756 -> 2758` (`-2`), `outer_2023_train` `3323 -> 3325` (`-2`).
  - `arc_observe`: `outer_2021_train` `2684 -> 2685` (`-1`), `outer_2022_train` `3448 -> 3449` (`-1`), `outer_2023_train` `4175 -> 4176` (`-1`).
  - `sprint_observe`: `outer_2022_train` `3548 -> 3549` (`-1`), `outer_2023_train` `4442 -> 4444` (`-2`).
  - `rail_switch_observe`: `outer_2021_train` `2288 -> 2289` (`-1`), `outer_2022_train` `2903 -> 2904` (`-1`), `outer_2023_train` `3503 -> 3504` (`-1`).
  - Plus `5` outer-train update rows (`18` outer-train false purges total; `41` genuine outer-train 4-bar buffer purges) and `12` inner-train false purges (`136` genuine inner-train purges).
- **Capacity verdict stability note**: All `18` false purges occur on outer training folds (`N_fold` in `867..4,442`), so the binding folds (`outer_2020_val`) and per-pool `<500` capacity verdicts (`s_bend_observe`, `s_bend_confirm`, `rail_switch_observe` = `HOLD_CAPACITY`; `arc_observe`, `sprint_observe` = `P0_REVIEW_ONLY`) remain unchanged. Nonetheless, the exact fold tables, reject ledgers, and `REPORT.md` numbers are contaminated and contradict §3's rule against turning `H32+4` into a new prediction window.

### 3.3 Dual Blank Offline Replay & External Manifest-Refreshed Tamper Attacks (`BLOCKER-W23G0-02`)
- **Dual blank directories**: Extracted `W23-G0_REVIEW.zip` into single-level `/tmp/w23g0_rt_a_<pid>` and nested `/tmp/w23g0_rt_b_<pid>/nested` (cleaned immediately afterward).
  - `python3 -I -B verify.py --public` (x2 each): `rc=0`, `deterministic_double_run_ok=True`, `guard_repo_is_none=True`, `10/10` sentinels, `8/8` synthetic checks; outputs 100% byte-identical across runs and directories.
  - `python3 -I -B verify.py --tamper-test`: `rc=0`, `15/15` passed, outputs 100% identical across both directories.
  - `python3 -I -B -m unittest discover -s tests -v`: `rc=0`, `15/15` tests passed in both directories.
- **Third blank directory — 8 external tamper attacks with synchronized `ARTIFACT_MANIFEST.json` re-signing**:

| Attack ID | Tampered Target (+ Manifest Refresh) | `verify.py --public` Exit | Result & Codes |
|---|---|---:|---|
| `atk1_funnel` | `families.arc_observe.overall.endpoints.N_H32` (`-1`) | `1` | **CAUGHT** (`FUNNEL_CONSERVATION_MISMATCH`, `YEAR_SUM_MISMATCH`, `REPORT_RENDER_MISMATCH`) |
| `atk2_2016_thr` | Backfill `2016` sprint threshold | `1` | **CAUGHT** (`THRESHOLD_2016_BACKFILLED`, `REPORT_RENDER_MISMATCH`) |
| `atk3_bool_replaces_1` | Replace integer `1` with JSON boolean `true` in rejects | `1` | **CAUGHT** (`TYPE_NOT_STRICT_INT`) |
| `atk4_cap_flip` | Flip `arc_observe` verdict `P0_REVIEW_ONLY -> HOLD_CAPACITY` | `1` | **CAUGHT** (`CAPACITY_VERDICT_MISMATCH`, `REPORT_RENDER_MISMATCH`) |
| `atk5_report_num` | Edit `arc_observe` `N_opp` in `REPORT.md` (`4939 -> 4940`) | `1` | **CAUGHT** (`REPORT_RENDER_MISMATCH`) |
| `atk6_stealth_nonoverlap_rerender` | Inflate `coverage.arc_observe.outer_folds.outer_2020_val.nonoverlap_t32.n_nonoverlap_t32` (`+10`, breaking `sum(by_symbol)` and contradicting `capacity_scenarios`) + re-render `REPORT.md` | `0` | **BYPASSED (`BLOCKER-W23G0-02`)** |
| `atk7_stealth_phase_year` | Inflate `phase_counts.s_bend.by_year_emitted.2020.s_bend_observe` (`+5`, breaking sum vs `totals` and `families`) | `0` | **BYPASSED (`BLOCKER-W23G0-02`)** |
| `atk8_stealth_thr_2017` | Mutate `2017` `k_index_1based` (`+1`, without report re-render) | `1` | Caught only via `REPORT_RENDER_MISMATCH` (no direct formula check `k == (9*n+9)//10`) |

---

## 4. Protected-Zone, Access Audit, Sanitization & Budget Accounting

- **Protected zones**: `runs/evolution_ledger.jsonl` intact (`345` lines, SHA-256 `00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91`, `0` writes); `e08_backtest/core_v1/FROZEN.sha256` `11/11` OK; `8` pre-existing dirty worktree entries preserved unchanged.
- **Access & isolation audit**: `EXPOSURE.json`, `evidence/audit.json`, and `FOLD_PROOF.json` confirm `0` unauthorized reads across locked zones (`2024+`, `T5`, `2025-26`, volume/OI, U20 labels, handdrawn, future outcomes, network, unauthorized subprocesses), `10/10` expected sentinel denials in both Stage-1 (`local=True`) and Stage-2 isolated subprocess (`local=False`, `repo_is_none=True`, `market_data_opens=0`).
- **Sanitization & ZIP**: `W23-G0_REVIEW.zip` (`27` files) matches disk files byte-for-byte; passes all `scripts/check_d121_public_whitelist.py` checks; `0` host paths, credentials, emails, symlinks, `__pycache__`, or `.pyc`; all public JSON files strictly canonical `.12f`.
- **Resource budget (Round-1 RedTeam consumption)**: RedTeam wall clock `13.6 min` (cap `<= 35 min`), CPU `< 0.02 core-h` (cap `<= 1.9 core-h`), GPU `0`; combined builder + RedTeam well within `60 min / 2.0 core-h`.

---

## 5. Round-1 Interim Ruling (Historical Audit Trail)

- **Round-1 Interim Verdict**: `REVISE_LOCAL` (`REDTEAM_REVISE_LOCAL`) due to `BLOCKER-W23G0-01` and `BLOCKER-W23G0-02`.

---

## 6. Round-2 Independent Closure Verification (`2026-12-20T08:42Z–08:46Z`)

Following local revisions by `builder-w23g0`, `reviewer-redteam-w23g0` executed a full independent Round-2 closure audit without modifying `REDTEAM_PRIOR_SEAL.json` or any builder artifact:

### 6.1 Prior Seal & Stage-1 Zero-Drift Verification
- **`REDTEAM_PRIOR_SEAL.json` untouched**: SHA-256 verified identical to original blind seal (`537f64b6ae06c66f9b8a9dba8a3df3a0394b34e6a49d5659eb8c114cfc41a457`, `17,559` bytes).
- **Private semantic `.jsonl.gz` commitments independently recomputed**:
  - `events.jsonl.gz`: `30,794` rows, `1,886,499` bytes, canonical SHA-256 `27d7e68c3971a9a0e525a302bdacbe93fe05a9f91f73590605c3a345ae709961` (MATCH `audit.json` & `FOLD_PROOF.json`). Independently replacing `protocol_hash` back from `e3dc0914...` to Round-1 `bf66e56b...` reproduces the exact Round-1 canonical SHA-256 `6c28a2f0d35dbd91ba7dc1fdf31f2723e1b75a5ace942dfce5703804ad38d599` bit-for-bit, proving `0` drift across all `30,794` causal events.
  - `clock_index.jsonl.gz`: `268,460` rows, `3,086,510` bytes, canonical SHA-256 `e0bb0608ae3536f8c2ab54c6f12862c2fb4af8fbd8e677e8d45f10dea1bdcb1f` (unchanged vs Round 1, MATCH).
  - `fold_mapping.jsonl.gz`: `297,941` rows, `3,037,622` bytes, canonical SHA-256 `07fa36aa7d466caf77d6efd603c28b5ebfac6a2b916be06b960ecc8b72c4c6ad` (MATCH).

### 6.2 Closure Verification of All Round-1 Blockers & Advisories

| Item | Round-2 Independent Verification | Status |
|---|---|---|
| `BLOCKER-W23G0-01` (`src/folds.py`) | Independently recomputed status and `eligible_fold` for all `297,941` rows of `fold_mapping.jsonl.gz` using `has_h36 -> t_h36 < bound_start` and `not has_h36 ->` active symbol clock bars strictly in `(t_h32, bound_start) >= 4`: **`0` mismatches**. Genuine 4-bar purges preserved (`41` outer + `136` inner); all `18` outer-train and `12` inner-train false purges on expired contracts restored (`s_bend_observe` `2021..2023_tr = 2185/2758/3325`; `arc_observe = 2685/3449/4176`; `sprint_observe = 2617/3549/4444`; `rail_switch_observe = 2289/2904/3504`). Private-to-summary cell conservation: **`0` mismatches**. New regression unit test (`16/16` tests OK) verified. | **CLOSED** |
| `BLOCKER-W23G0-02` (`src/checks.py`) | Executed `10` independent external manifest-refreshed tamper attacks in a clean blank `/tmp` directory, including synchronized `REPORT.md` re-rendering on stealth vectors (`atk4`, `atk6`, `atk7`, `atk8`, `atk9`, `atk10`): **`10/10` caught (`rc=1`, `all_passed=False`)**. Specifically: `atk6_nonoverlap_rerender` -> `COVERAGE_NONOVERLAP_CONSERVATION_MISMATCH` + `COVERAGE_NONOVERLAP_CAPACITY_MISMATCH`; `atk7_phase_year_rerender` -> `PHASE_BY_YEAR_MISMATCH`; `atk8_thr2017_k_rerender` -> `THRESHOLD_MATH_INVARIANT_MISMATCH`; `atk9_overlap_rerender` -> `OVERLAP_PAIRWISE_BITMASK_MISMATCH`; `atk10_sync30d_rerender` -> `COVERAGE_SYNC30D_CONSERVATION_MISMATCH`. Built-in `--tamper-test` expanded to **`19/19` PASS**. | **CLOSED** |
| `ADV-W23G0-01` (Budget alignment) | `BUDGET.json == evidence/audit.json["budget"]` (`0.954839 min / 0.015357 core-h`), strictly matching `ATTEMPT_LEDGER.jsonl` `seq=22` (`budget_wall_minutes_sealed`, `budget_cpu_core_hours_sealed`), `attempts_logged = 22 == 22` lines. | **CLOSED** |
| `ADV-W23G0-02` (Boundary notes) | `protocol_boundary_notes` (`s_bend`/`rail_switch` literal bar-`t` `h(t)>0` wording and `SHFE.sn1701` early `pre_main` 2-gap zero-impact disclosure) recorded consistently across `PROTOCOL.json`, `evidence/audit.json`, and `REPORT.md`. | **CLOSED** |

### 6.3 Round-2 Dual Blank Offline Replay, Whitelist & Protected-Zone Re-Check
- **Dual blank directories**: Extracted revised `W23-G0_REVIEW.zip` (`160,049` B, SHA-256 `505965411892ae318cc65c5c12b6c6602011803096156c8eab0d2db73941fdaa`) into single-level `/tmp/w23g0_rt2_a_<pid>` and nested `/tmp/w23g0_rt2_b_<pid>/nested` (all `/tmp` dirs deleted immediately after run).
  - `python3 -I -B verify.py --public` (x2 each): `A1 == A2 == B1 == B2`, `rc=0`, `deterministic_double_run_ok=True`, `guard_repo_is_none=True`, `10/10` sentinels, `8/8` synthetic checks, `manifest_file_count=26`.
  - `python3 -I -B verify.py --tamper-test`: `A == B`, `rc=0`, `19/19` passed.
  - `python3 -I -B -m unittest discover -s tests -v`: `A == B`, `rc=0`, `16/16` tests OK.
- **ZIP & whitelist**: `27/27` ZIP entries byte-identical to disk; `scripts/check_d121_public_whitelist.py` `PASS`; `0` host paths, credentials, emails, symlinks, `__pycache__`, or `.pyc`; all public JSON files strictly canonical `.12f`.
- **Protected zones**: `runs/evolution_ledger.jsonl` unchanged (`345` lines, `00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91`); `e08_backtest/core_v1/FROZEN.sha256` `11/11` OK; `PROTECTED_RECONCILE.json` `all_protected_unchanged=True`; `0` `DELIVERY.json` or git write operations by reviewer.
- **Red-Team cumulative resource consumption**: Round-1 wall `13.6 min` + Round-2 wall `3.8 min` = **`17.4 min`** (cap `<= 35 min`), combined CPU **`< 0.03 core-h`** (cap `<= 1.9 core-h`), GPU `0`; total card wall & CPU strictly within `60 min / 2.0 core-h`.

---

## 7. Final Ruling & Split Verdicts

- **Local Red-Team Engineering Verdict**: **`PASS`** (`REDTEAM_PASS`, `0` open blockers, `0` open advisories).
- **Per-Pool Capacity Split (verified unchanged after Round-2 closure)**:
  - `s_bend_observe`: `HOLD_CAPACITY` (binding `outer_2020_val` `N_fold = 468 < 500`, non-overlap `261`)
  - `s_bend_confirm`: `HOLD_CAPACITY` (binding `outer_2020_val` `N_fold = 251 < 500`, non-overlap `190` / min outer `187`)
  - `arc_observe`: `P0_REVIEW_ONLY` (binding `outer_2020_val` `N_fold = 606 >= 500`, non-overlap `273`)
  - `sprint_observe`: `P0_REVIEW_ONLY` (binding `outer_2020_val` `N_fold = 689 >= 500`, non-overlap `261`)
  - `rail_switch_observe`: `HOLD_CAPACITY` (binding `outer_2020_val` `N_fold = 472 < 500`, non-overlap `259`)
- **Scientific Verdict**: `NOT_MEASURED_BLIND_CENSUS_ONLY` (`0` labels/AUC/power/PnL measured; `0` science tickets).
- **Deliverable Authority**: Cleared for local `DELIVERY.json` binding and authorized cloud Gemini verification handoff by coordinator/owner.

**`NEXT_NONE`**
