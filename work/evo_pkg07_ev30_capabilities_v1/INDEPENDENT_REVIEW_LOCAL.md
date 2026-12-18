# Independent Local RedTeam Review — Container `4B` / Package `07` (`EV30` Account Action & Risk Capability Matrix · Pure `G0`)

- **Auditor:** `redteam-ev30` (fresh zero-history-sharing blank-context RedTeam Auditor)
- **Work Order:** `LC5-EVO-D1.2` + `D-88` `CP-4` / Container `4B` / Package `07` (`EV30` · Pure `G0`)
- **Review Timestamp (UTC):** `2026-12-18T15:18:00Z`
- **Verification Level:** `FULL_REPLAY` (Double clean `/tmp` pure-stdlib offline replay + live adversarial attacks into `core_v2.guards`, `ev30_adapter`, `verify_ev30.py`, and direct EV03 ledger recomputation)
- **Prior Seal:** [`work/evo_pkg07_ev30_capabilities_v1/REDTEAM_PRIOR_SEAL.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/work/evo_pkg07_ev30_capabilities_v1/REDTEAM_PRIOR_SEAL.json) (sealed at `2026-12-18T15:15:10Z` strictly BEFORE listing or reading any builder file)
- **Verdict:** **`PASS_LOCAL_REDTEAM`** (`4` non-blocking advisories `ADV-RT-EV30-01..04`; `CALIBRATION_NOT_RUN`; `NO_STRATEGY_EVALUATION`; `NEXT_NONE`)

---

## 1. Executive Decision Summary

Package `07` (`EV30`) passes local independent RedTeam auditing with zero blocking defects:
1. **Six Independent Capability Stamps (`6/6` PASS, Zero Cross-Unlock):** Every stamp (`LEGACY_COMPAT`, `INITIAL_SIZE`, `REOPEN_SAME_WAVE`, `ADD_PROTECTED`, `PARTIAL_AND_SPLIT_SLEEVE`, `PRIORITY`) was live-attacked under isolated single-stamp permissions. Enabling any one stamp never unlocks another; every disallowed action under `LEGACY_COMPAT` returns an explicit `BLOCKED_LEGACY_RESTRICTION_*` status (never silent zero effect).
2. **`LEGACY_COMPAT` Exact Reconciliation (`EV03` Ground Truth):** Direct independent recomputation on `work/evo_ev03_fill_bridge_v1/evidence/account_ledger_sanitized.jsonl` confirms `6,425` trades, `1,000,000.00 -> 1,112,908.8120` CNY, exact `Decimal` per-trade and cumulative residual `0` (`< 1e-9` CNY), and `311` `sl_gap_overshoot` trades cleanly split into `28` `sl_open_exact` + `283` strictly positive `sl_gap_overshoot` (`ADV-RT-EV03-01`).
3. **Pure `G0` Immutability & Upstream Integrity:** `runs/evolution_ledger.jsonl` is 100% byte-identical (`335` lines, `232,902` B, SHA-256 `b72ff18d13b7970c48743d97f97507e881ee46f8a21055a2119c2bc498ecaa31`), `e08_backtest/core_v1/FROZEN.sha256` is `11/11`, `quant_lib/self_learner/portfolio_sim.py` has `0` edits and `0` runtime imports/opens, all `1,902` protected files across sealed sandboxes (`CP-1..CP-3`, `4A`) match `PROTECTED_BEFORE == PROTECTED_AFTER`, and `113/113` upstream dependency hashes in `PROTOCOL.json` live-match on disk.
4. **Double Clean `/tmp` Offline Replay:** `EV30_REVIEW.zip` (`402,693` B `< 5 MiB`, SHA-256 `e988d5fb17635b8ee4066b7030110e0ccd7a3137f5fa827e6463580cc0212d43`) unpacked into `/tmp/rt_ev30_r1` and `/tmp/rt_ev30_r2` passed `unittest` (`8/8`), `verify_ev30.py verify` (`0` errors), `tamper-test` (`20/20` caught), and `render_report.py --check-only` (`ok=True`) under pure stdlib `/usr/bin/python3 -B -W error::ResourceWarning` with 100% byte-identical outputs (`unpack == r1 == r2`).

---

## 2. Prior-Sealed Adversarial Counterexamples (`RT-EV30-CE-01..07`)

| ID | Target & Attack Surface | Independent Live Result | Status |
|---|---|---|:---:|
| `RT-EV30-CE-01` | `core_v2.guards`: `ADV-RT-PKG05-01` (`/a24/`, `a24_`, `/t5/`, `t5_`), case-insensitive tokens, `DCE_lh2001` non-FP, poisoned whitelist (`4/4`), cutoff `>= 1704067200` (`7/7`), dual-lock columns (`6/6`), shallow `/tmp/<1dir>/src/core_v2/` fail-closed, `/tmp` symlink `realpath` bypass to `quant_lib` & `runs/evolution_ledger.jsonl`, live `socket` & `urllib.request.urlopen` network lock, AST `5/5` bypasses | Every attack raised its expected guard error (`LockedDomainViolationError`, `CutoffViolationError`, `ColumnGuardError`, `WhitelistViolationError`, `NetworkLockError`); `DCE_lh2001` allowed; `1704067199` allowed | **PASS** |
| `RT-EV30-CE-02` | `ev30_adapter`: zero cross-unlock across all 6 single-stamp configs + `LEGACY_COMPAT` explicit `BLOCKED_*` + live `ADV-EV30-01` multi-symbol `held_symbols` (`SHFE.ni` + `DCE.p`) | `0` cross-unlocks across all 6 isolated permission profiles; `LEGACY_COMPAT` returned `BLOCKED_LEGACY_RESTRICTION_*` on every new action; closing `SHFE.ni` preserved held `DCE.p` (`P_DUP -> REJ_SAME_SYMBOL_CONCURRENT_OPEN`, `NI_2 -> ACC_FILLED`) | **PASS** |
| `RT-EV30-CE-03` | `LEGACY_COMPAT` direct recomputation on `work/evo_ev03_fill_bridge_v1/evidence/account_ledger_sanitized.jsonl` | Exact `6,425` trades, `1,000,000.00 -> 1,112,908.8120` CNY, max per-trade & cumulative `Decimal` residual `0` (`< 1e-9` CNY); `311` `sl_gap_overshoot` trades verified matching `28` `sl_open_exact` + `283` strictly positive `sl_gap_overshoot` (`exact_28_plus_283_eq_311=True`) | **PASS** |
| `RT-EV30-CE-04` | `INITIAL_SIZE` & `REOPEN_SAME_WAVE`: `D1.2 §9.3 L704`, `0.25u` pre-floor gate, non-refundable rounding slack, wave-key spoof, duplicate signal, unauthorized successor, post-`1.0R` reopen | `L704` exact: `105/lot`, `9` full / `4` half lots, `stop@90` loss `-420.0` (`rem=500.00`, `9` lots, `+2235.0`), `gap@89` loss `-460.0` (`rem=500.00`, `9` lots, `+2195.0`), Full+trim-half reopen -> `REJ_WAVE_BUDGET_EXHAUSTED`; `0.24u -> REJ_INVALID_REQUEST_TIER`; `0.25u @ 0.08/lot -> 3` lots (`actual=0.24u`, `committed=0.25u`, `slack=0.01u`, `rem=0.75u`); duplicate/spoof/unauthorized all rejected | **PASS** |
| `RT-EV30-CE-05` | `ADD_PROTECTED`, `PARTIAL/SPLIT_SLEEVE`, `PRIORITY`: pending stop-modify, unprotected leg, dual-leg gap overshoot, 1-lot trim, `G-NEW-02` `7/12` vs `1/2`, `T14` unfilled exit & future order barrier | Pending stop -> `REJ_STOP_MODIFY_NOT_YET_IN_FORCE`; unprotected -> `REJ_LEG1_NOT_COST_PROTECTED`; active add + dual-leg gap overshoot exact `Decimal` residual `0`; 1-lot trim -> `RESTRICTED_1LOT` (`remaining=1`, `0` double fee/negative lots); `G-NEW-02` exact `Fraction(7, 12)` vs `1/2`; `T14` unfilled exit kept `unprot=4.0u` (`0` early release), `C_NOW_1` displaced `C_NOW_2`, future `arrival_ts=2001` unseen (`future_orders_unseen_count=1`) | **PASS** |
| `RT-EV30-CE-06` | Pure `G0` Immutability: `runs/evolution_ledger.jsonl`, `core_v1/FROZEN.sha256`, `portfolio_sim.py`, sealed sandboxes (`CP-1..CP-3`, `4A`), `upstream_work_order_dependencies` | Ledger exact `335` lines / `232,902` B / `b72ff18d13b7970c...` (`0` new lines); `core_v1` `11/11`; `portfolio_sim.py` SHA-256 `eb830f0e...` (`0` edits, `0` AST imports, `0` allowed trace opens); `PROTECTED_BEFORE.files == PROTECTED_AFTER.files` (`1,902` files); `113/113` upstream dependency hashes live-matched (`0` mismatches) | **PASS** |
| `RT-EV30-CE-07` | Deep semantic tampers WITH recomputed `ARTIFACT_MANIFEST.json`: `-5` benign trace lines, same-length spoofed locked open, missing `BLOCKED_` prefix, corrupted stamp count `5`, corrupted `Decimal` residual `1e-8`, corrupted `LEGACY_COMPAT` fills `6424`, plus bonus inner-stamp tamper + re-render | All `6/6` required manifest-bypassing semantic tampers caught by `verify_ev30.py` (`rc=1`); bonus inner-stamp tamper (`stamps[0].independent_gate_passed=False` + re-rendered `REPORT.md` + recomputed manifest) revealed non-blocking verifier gap logged as `ADV-RT-EV30-02` | **PASS** (with `ADV-RT-EV30-02`) |

---

## 3. Double Clean `/tmp` Offline Replay & Audit Checks

- **Archive Hygiene (`EV30_REVIEW.zip`):** `402,693` B (`< 5 MiB`), SHA-256 `e988d5fb17635b8ee4066b7030110e0ccd7a3137f5fa827e6463580cc0212d43`, `48` total entries (`47` tracked by `ARTIFACT_MANIFEST.json` + manifest itself), `0` symlinks, `0` `..` traversal paths, `0` binary files, `0` host-path leaks in filenames or file contents, `47/47` SHA-256 & byte-size match.
- **Deterministic Offline Replay (`r1` vs `r2`, `/usr/bin/python3 -B -W error::ResourceWarning`):**
  - `unittest discover -s tests -t . -v`: `8/8` tests OK in both `r1` and `r2`.
  - `src/verify_ev30.py verify --bundle-dir .`: `verified=true`, `errors_count=0`, `manifest_files_verified=47`, `blocked_entries_verified=15`, `stamps_certified=6`, `counterexamples_live_verified=10`, `trace_events_verified=1229`, `stage_sum_verified=1229`, `ast_files_checked=25`. Byte-identical `verify_r1 == verify_r2`.
  - `src/verify_ev30.py tamper-test`: `20/20` caught in both `r1` and `r2`, byte-identical `tamper_r1 == tamper_r2`.
  - `src/render_report.py --check-only`: `ok=true` in both `r1` and `r2`, byte-identical `render_r1 == render_r2`, and `diff -rq /tmp/rt_ev30_r1 /tmp/rt_ev30_r2` clean (`unpack == r1 == r2`).
- **AST & Trace Audit:**
  - AST scan across all `25` `.py` files: `0` `quant_lib`, `e08_backtest`, `live_monitor`, `data_adapter`, network, or dynamic-import violations (only `numpy` and `pyarrow.parquet` in isolated subprocess `src/ev30_worker.py` after `sys.addaudithook` installation).
  - Full independent recomputation of `evidence/file_access_trace.jsonl`: `1,229` events = `parent_seq_final_2` (`83`) + `worker_seq_final_2` (`1,146`, all `1,146/1,146` with `os_pid_distinct_from_parent=True`); `locked_domain_open_count=0`, `repo_other_allowed=0`, `network_allowed_count=0`, `stage_sum == trace_total_events == 1229` (`0` self-open delta); `max_close_ts_shanghai=1703862000 < 1704067200`; `DCE.p` `INC-E01-S2-01` footnote retained (`new_post_2023_exposure=0`).
  - Dual-run determinism in `ATTEMPT_LEDGER.jsonl`: `seq_final_1 == seq_final_2` byte-identical (`3` entries total).
  - Budget (`M` tier `240.0 min / 16.0 core-h`): builder `16.4167 / 120.0 min` (`0.3929 min` measured execution), `0.006183 / 8.0 core-h`, peak RSS `416.09 MiB`, `within_all_caps=True`.

---

## 4. Non-Blocking Advisories (`ADV-RT-EV30-01..04`)

1. **`ADV-RT-EV30-01` (`render_report.py` L43 Literal `%s` Template Bug):**
   - `src/render_report.py` line 43 formats `"- **Adapter Version:** `%s` | **Gate:** `G0` ..."` without `% proto["adapter_version"]`, leaving a literal `%s` in `REPORT.md` line 4.
   - Impact: Cosmetic only (`PROTOCOL.json` and `evidence/capability_matrix.json` correctly record `"ev30_adapter_g0_v1.0.0"`, and `render_report.py --check-only` is deterministic). Fix before copying renderer into Package 08+.
2. **`ADV-RT-EV30-02` (`verify_ev30.py` L321-325 Inner Capability-Stamp Consistency Check):**
   - `verify_ev30.py` validates top-level `total_stamps == 6`, `certified_stamps_count == 6`, and `all_6_stamps_certified is True`, plus `stamp_ids == proto["six_independent_capability_stamps"]`, but does not assert that every element `s` in `cap["stamps"]` has `s.get("independent_gate_passed") is True` and `s.get("status") == "CERTIFIED_G0_PENDING_REVIEW"`. In `RT-EV30-CE-07`, mutating `stamps[0]` to `False / FAIL` while re-rendering `REPORT.md` and recomputing `ARTIFACT_MANIFEST.json` passed `verify_ev30.py` (`rc=0`).
   - Verified on the shipped EV30 bundle: all `6/6` inner stamps are `independent_gate_passed=True` and `status="CERTIFIED_G0_PENDING_REVIEW"`. Add per-stamp inner assertion in downstream verifiers.
3. **`ADV-RT-EV30-03` (Frozen `enable_rolling_sector_throttle=True` Not Enforced in `EV30_UNIFIED` Replay):**
   - `FrozenPortfolioRiskConfig` freezes `enable_rolling_sector_throttle=True` (`20`-day window, `6.0u/9.0u` tiers, `22%/25%` share) in `src/ev30_adapter/config.py` and `evidence/risk_ledger.json`, while `run_ev30_unified_portfolio_replay` and `EV30CapabilityEngine._check_portfolio_cap_room` currently enforce pair (`1.0u`), sector (`2.0u`), unprotected (`5.0u`), gross (`8.0u`), and `0.25u` gates without applying the 20-day rolling sector throttle.
   - Non-blocking for EV30 G0 capability certification, but must be explicitly implemented or formally waived before `EV36` / `V44` / `P50` portfolio replay.
4. **`ADV-RT-EV30-04` (`add_protected_leg` Wave Residual Assignment & `equity_mtm_cny` Propagation):**
   - `src/ev30_adapter/capabilities.py` lines 1179–1180 overwrite `wb.open_residual_U = base.committed_u * w_res_1` (valid for single-leg base + add, but would clobber concurrent sleeves if ever combined with `SPLIT_SLEEVE` in the same wave; recompute across all open legs in the wave instead).
   - `equity_mtm_cny` (`ADV-RT-EV03-04` `min(cash_cny, equity_mtm)` free-cash basis) is supported in `open_initial` but not yet exposed as an argument in `reopen_same_wave`, `add_protected_leg`, or `open_split_sleeve`. Harden before `EV31/33/35` execution.

---

## 5. Permitted Conclusions & Hard Boundaries

- **Permitted (`G0` Only):** Package `07` (`EV30`) passes local RedTeam verification (`PASS_LOCAL_REDTEAM`) as a Pure `G0` isolated account-action & risk capability matrix adapter (`6/6` independent capability stamps certified pending Cloud Gemini review; `EV03` `LEGACY_COMPAT` 100% parity; exact `Decimal` `< 1e-9` CNY conservation; `10/10` mandatory counterexamples).
- **Forbidden:** No scientific strategy PnL claim, no `V41/V43/V44/P50/live_monitor` cutover, no automatic unlock of `EV31..EV36`, no `OOT_2025` / `Vault_2026` / `A24` / `T5` / `MT4` access, and `0` writes to `runs/evolution_ledger.jsonl` (`NEXT_NONE`).
