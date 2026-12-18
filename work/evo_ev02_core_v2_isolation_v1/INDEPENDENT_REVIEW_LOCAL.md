# Independent Local RedTeam Audit Report — `LC5-EVO-D1.2 / CP-2 / 02a / EV02`

- **Audit Target**: `work/evo_ev02_core_v2_isolation_v1/` (`EV02_REVIEW.zip`, `core_v2.0.0`, `G0` isolation & 17-assertion qualification)
- **Auditor**: `redteam-ev02` (fresh zero-history-sharing blank-context independent local auditor)
- **Final Local Verdict**: **`PASS_LOCAL_REDTEAM`**
- **Scope Ceiling / Non-Claims**:
  - `core_v2.0.0` isolated qualification: **`PASS_LOCAL_REDTEAM`** (`0` blocking defects; `4` non-blocking advisories `ADV-RT-EV02-01..04`).
  - Legacy `e08_backtest/core_v1/tests/test_core_v1.py`: Permanently **`BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED`** (`executed = false`); historical footnote **`INC-E01-S2-01`** retained (`ev02_new_post_2023_exposure = 0`).
  - `live_monitor/` production cutover: **`OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH`** (`live_monitor_imported = false`).
  - `02b / EV03` (`FILL_BRIDGE_G0`): **`NOT_STARTED_SEPARATE_WORK_ORDER`** (`NEXT_NONE` until Cloud Gemini / ZPJ authorization).

---

## 1. Independence & Prior-Seal Attestation (`REPLAYED`)

| Item | Value | Evidence Tier |
| :--- | :--- | :---: |
| Prior-Seal Artifact | `work/evo_ev02_core_v2_isolation_v1/REDTEAM_PRIOR_SEAL.json` (`14,031` bytes) | `REPLAYED` |
| Prior-Seal SHA-256 | `120a7c4b0926875a9eeb5884d25b3ec4853f14d51f4aa7c8a53d940f698e1073` | `REPLAYED` |
| Prior-Seal Created UTC | `2026-12-18T03:31:14Z` (strictly BEFORE listing, reading, or unzipping any `02a` artifact) | `REPLAYED` |
| Builder Logs / Superseded Drafts Touched | `0` (`work/evo_ev02_02a_core_v2_v1/`, `work/evo_ev03_02b_fill_bridge_v1/` unread/untouched) | `REPLAYED` |
| Legacy `test_core_v1.py` Execution Count | `0` (plain-text static read only) | `REPLAYED` |
| Contract Anchor `EVOLUTION_ADDENDUM_D1_2.md@ac93aefb` | `0c0c795b5e48cf7b0d3c292121a1377b53c28cf8bb2e5ecd9c920c9414199815` | `REPLAYED` |
| Contract Anchor `BLUEPRINT_RC2_1.md` | `8496663e3e46f5491ae38f09ca81cda5b52b89029e774b7fcc2329f25a24a5fd` | `REPLAYED` |
| Contract Anchor `knowledge/CORE_V1_SPEC.md` | `39009bcc25d433bc93787a0b9d737acc91c0d889db5b3c17bc7e4a308cc8ef91` | `REPLAYED` |
| Contract Anchor `e08_backtest/core_v1/FROZEN.sha256` | `d38c22d0c89a88e6bd9775afae8cf9d06427c605ac5de89caa0c0868bb4b633b` | `REPLAYED` |

---

## 2. Evidence Tier Classification (Strict `BLUEPRINT_RC2_1.md §12.2` Discipline)

- **`REPLAYED` (independently executed in this audit)**:
  1. Outer file hashing, zip safety audit, and `43/43` `ARTIFACT_MANIFEST.json` verification.
  2. Double clean-room offline replay in two fresh `/tmp` dirs (`r1`, `r2`) using pure stdlib `/usr/bin/python3 -B` (`Python 3.9.6`): `unittest` (`7/7`), `verify_ev02.py verify`, `verify_ev02.py tamper-test` (`16/16`), and `render_report.py` (`--check-only` + destructive delete-and-regenerate byte-exact diff).
  3. Independent AST scan across all `19/19` `.py` files in `EV02_REVIEW.zip`.
  4. Independent line-by-line audit and reconciliation of `evidence/file_access_trace.jsonl` (`712` lines) against `evidence/checks.json` (`15,933` raw events = `712` trace lines + `15,221` collapsed runtime duplicate opens).
  5. Real-file SHA-256 verification of all `28` anchored dependencies (`17` `{path, sha256}` objects + `11` `frozen_11_files_sha256` entries), `6/6` git commit checks, and `62/62` whitelisted D10 Parquet existence/non-T5 checks.
  6. Repository invariant verification (`e08_backtest/core_v1/FROZEN.sha256` `11/11` exact match; `runs/evolution_ledger.jsonl` `319` lines & 317-line prefix SHA-256 `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563`).
  7. Active execution of all **`8/8`** pre-sealed adversarial counterexamples (`RT-EV02-CE-01` through `RT-EV02-CE-08`) directly against unpacked `src/core_v2/`.
- **`DOCUMENT_ONLY` (evidence inspected & cross-reconciled, raw D10 Parquet NOT re-run in this local RedTeam pass)**:
  1. Builder's `seq_final_1` and `seq_final_2` execution against the `32` whitelisted `< 2024` `D10` Parquet files (`868,108` materialized rows; dual-run deterministic evidence hashes verified identical in `ATTEMPT_LEDGER.jsonl`; pushdown metadata and `32/32` subprocess `whitelisted_d10_parquet` audit events verified in `evidence/checks.json` & `evidence/file_access_trace.jsonl`).
- **`UNVERIFIED` / Out-of-Scope**:
  1. Runtime execution of legacy `e08_backtest/core_v1/tests/test_core_v1.py` (permanently blocked by `L53-64` `2026` fixture; must not be executed).
  2. Live runtime parity against `live_monitor/run_strategy_adapter.py` (explicitly `OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH`).
  3. `02b / EV03` (`FILL_BRIDGE_G0`).

---

## 3. Outer Hashes, Zip Safety & Double Clean-Room Offline Replay (`REPLAYED`)

### 3.1 Outer Artifact Integrity & Zip Safety
- `EV02_REVIEW.zip`: `180,435` bytes (`176.21 KiB < 5 MB`), SHA-256 `b1e60f2c0db42598e375af87b9dc609cade7f8b3b964c5141c9647ac2f522afd`, `44` entries (`43` files + `ARTIFACT_MANIFEST.json`).
- `ARTIFACT_MANIFEST.json`: `7,151` bytes, SHA-256 `86332783584257555ad32827b0a605651b7b7cb60f7303d3352a32b6a4212442` (outer file byte-identical to zip copy).
- `EV02_SUMMARY.md`: `4,511` bytes, SHA-256 `f946603e4202ff5882383ee107522cb6a02aaa1968d5a7ddb44dc9865a91dc24` (outer file byte-identical to zip copy).
- Zip safety checks: `0` forbidden extensions (`.parquet/.npz/.npy/.pt/.pkl/.csv/.pyc`), `0` symlinks, `0` `..` or absolute path traversals, `0` `/Users/` or `/home/` host path leaks, `43/43` (`100%`) manifest SHA-256 & byte-size match in both `r1` and `r2`.

### 3.2 Double Clean-Room Replay (`/usr/bin/python3 -B`, Python `3.9.6`, pure stdlib)

| Command | `/tmp/rt_ev02_r1` | `/tmp/rt_ev02_r2` | Result |
| :--- | :--- | :--- | :---: |
| `/usr/bin/python3 -B -m unittest discover -s tests -t . -v` | `rc=0`, `7/7 OK` (`3.496 s`) | `rc=0`, `7/7 OK` (`3.469 s`) | `PASS` |
| `/usr/bin/python3 -B src/verify_ev02.py verify --bundle-dir .` | `rc=0`, `verified=true`, `errors=0`, `17/17`, `19/19` | `rc=0`, `verified=true`, `errors=0`, `17/17`, `19/19` | `PASS` |
| `/usr/bin/python3 -B src/verify_ev02.py tamper-test --bundle-dir . --tmp-dir ...` | `rc=0`, `16/16` caught | `rc=0`, `16/16` caught | `PASS` |
| `/usr/bin/python3 -B src/render_report.py --bundle-dir . --check-only` | `rc=0`, `REPORT=0 diff`, `compat=0 diff` | `rc=0`, `REPORT=0 diff`, `compat=0 diff` | `PASS` |
| Destructive delete & regenerate `REPORT.md` + `core_compatibility.md` | `rc=0`, `0` diff lines, `exact_bytes=True` | `rc=0`, `0` diff lines, `exact_bytes=True` | `PASS` |

All temporary replay directories under `/tmp/rt_ev02_*` were deleted and verified empty (`leftover = []`).

---

## 4. Contract Metadata, Four Hard Locks, Trace, & AST Audit

### 4.1 `PROTOCOL.json` & `INPUT_MANIFEST.json` (`REPLAYED`)
- Both files contain identical structured `upstream_work_order_dependencies` (`8` blocks) and `reproduction_snapshot` (`build_parquet_python`, `offline_replay_python` `3.9.6` stdlib-only, `exact_offline_replay_commands`, `fixed_random_seeds`).
- Real-file SHA-256 check on disk: `17/17` structured `{path, sha256}` anchors + `11/11` `frozen_11_files_sha256` entries = **`28/28` exact match (`0` failures)**.
- Git object check: `6/6` referenced commits (`ac93aefb6fe1`, `161900c5dbdd`, `5fd654fc80e9`, `df29943beeea`, `9d260d729878`) verified as valid `commit` objects.
- Whitelisted Parquet inputs: `62/62` files exist on disk (`60` D10 index + `2` D10 real-contract `15m`), `0` `T5` symbols.

### 4.2 Four Hard Locks, Trace, & AST Audit (`REPLAYED` / `DOCUMENT_ONLY` for D10 execution)
- **AST Scan (`REPLAYED`)**: Scanned all `19/19` `.py` files in `EV02_REVIEW.zip` (`src/core_v2/*.py`, `src/*.py`, `tests/*.py`). Found **`0`** forbidden static/dynamic imports (`e08_backtest`, `quant_lib`, `live_monitor`, `socket`, `urllib`, `http`, `requests`, `__import__`, `importlib.import_module`, `eval`, `exec`). `CUT_2026_07` absent from `src/core_v2/portfolio.py`.
- **File Access Trace (`REPLAYED` audit of `evidence/file_access_trace.jsonl`)**:
  - Total trace lines: `712` (`189` parent + `523` subprocess, all `523/523` with `os_pid_distinct_from_parent = true`).
  - Reconciles exactly with `evidence/checks.json`: `712` logged trace rows + `15,221` collapsed duplicate runtime opens (`venv_runtime/system_runtime/tmpdir_runtime`) = `15,933` total raw events (`189` parent + `15,744` subprocess).
  - Allowed subprocess Parquet opens: `32/32` (`30` D10 index + `2` D10 real contracts `CZCE_OI909` / `DCE_p2401`).
  - Violations: `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `unauthorized_production_opens = 0`, `network_allowed_count = 0`, `host_path_leaks = 0`.
  - Denied rows (`10` total, all `allowed = false`): `2` expected sentinel blocks (`work/evo_ev02_02a_core_v2_v1/PROTOCOL.json`, `AGENTS.md`) + `8` benign `external_denied` probes (`<HOST_OUTSIDE_REPO>/*.cpython-39.pyc` during `static_audit_readonly`).
- **D10 Pre-Materialization Cutoff & Column Guard (`DOCUMENT_ONLY` on Builder D10 runs; `REPLAYED` on guard code)**:
  - `max_close_ts_shanghai = 1703862000 < 1704067200`, `post_2023_rows_materialized = 0`, `volume_or_oi_projected = 0`.
  - Union of all projected columns across all `32` reads: `['bar_minutes', 'close', 'close_ts', 'datetime', 'high', 'low', 'open', 'open_ts']` (`0` forbidden outcome/future/volume/OI columns).

### 4.3 `17/17` Core Contract Assertions & Deep Repairs (`REPLAYED` offline + `DOCUMENT_ONLY` D10 metrics)
- `assertions_17.json`: `17/17 PASS` (`failed_assertions = 0`), `regression_diff.json` documents root causes and repaired behavior for `test_02`, `test_10`, `test_14`, `test_15`, `test_16`.
- **`test_02`**: Static diagnosis reproduces `core_v1` `p10 = 35100 s` (`'585m'`) without importing `core_v1`; `core_v2` infers `'240m'` (with and without explicit metadata) and enforces `ADV-01C-RT-01` (`parent_close_ts <= close_ts` AND `parent_available_ts <= close_ts`) with `24,567` pairs, `0` violations, and `4` late-published micro bars intercepted.
- **`test_10`**: Non-empty disjoint `Min3_5MA` vs `L0_Base` (`0` overlap) on synthetic (`1` / `18`), `< 2024` `CZCE.OI` (`5` / `87`), and `< 2024` `DCE.p` (`6` / `95`), plus loose-threshold negative mutation failing (`1` / `2` overlaps).
- **`test_14`**: No tolerance weakening — tightened to `n_seeds = 32`, `|mean_nostop_r| <= 1e-12`, `|mean_x2_r| <= 0.05`, `|z_x2| <= 2.5`; passes synthetic (`mean_x2 = 0.003749`, `z = 0.1269`), `CZCE.OI` (`0.013871`, `z = 0.6541`), and `DCE.p` (`0.006753`, `z = 0.3019`), while positive-drift mutation (`drift = 0.08`) fails decisively (`z = 17.5882`).
- **`test_15`**: `CUT_2026_07` removed; `ADV-EV30-01` per-symbol independent release of `held_symbols` and `max_total_r` pressure cap distinct from position count verified.
- **`test_16` & `test_17`**: Independent clean-room `src/spec_reference.py` matches `506/506` D10 trades (`max_ret_r_diff = 0.0`) and `4/4` `prepare_series` series (`max_abs_diff = 0.0`); `live_monitor` cutover honestly scoped as `OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH`; inline-backtick report tampering caught.

---

## 5. Pre-Sealed Adversarial Counterexample Results (`8/8 PASS` — `REPLAYED`)

All `8` counterexamples pre-sealed in `REDTEAM_PRIOR_SEAL.json` were executed directly against unpacked `src/core_v2/` under `/usr/bin/python3 -B`:

| ID | Attack Vector | Observed Behavior | Result |
| :--- | :--- | :--- | :---: |
| `RT-EV02-CE-01` | `close_ts == 1704067200`, ISO `2024-01-01T00:00:00+08:00`, all `5` `T5` symbols, `..` traversal, leaf symlink, parent-dir symlink, unlisted path | All adversarial inputs rejected fail-closed (`CutoffViolationError` / `LockedDomainViolationError` / `WhitelistViolationError`); `1704067199` on `DCE.p` admitted; `close_ts == 1704067200` row excluded | **`PASS`** |
| `RT-EV02-CE-02` | `ADV-01C-RT-01` delayed parent (`M1.close_ts == t_c`, `M1.available_ts == t_c + 60`) vs `M0` | Both `resolve_causal_parent_bar` and `build_macro_to_micro_map` reject `M1` for `micro_close <= t_c + 30`, fall back to `M0` (`parent_idx = 0`, `late_published_intercepted = True`), and admit `M1` only once `micro_close >= t_c + 60` | **`PASS`** |
| `RT-EV02-CE-03` | `ADV-CP1-GEM-01` dual-lock column smuggling (`ret_r`, `exit_reason`, `mfe_h32`, `future_close`, `label`, `pnl`, `volume`, `open_oi`, obfuscated extra `aux_target_score`, `y_hat_next`, `z_future_hint`, schema-only taint) | `100%` rejected with `ColumnGuardError` across both `validate_columns_dual_lock` and `load_bars_from_records` | **`PASS`** |
| `RT-EV02-CE-04` | Independent synthetic `8,000`-bar series (`seed=20261219`, `cut_k=6000`, `7` total signals, `3` pre-cut signals/exits/account trades): violent future perturbation (`5x`/`0.25x`), truncation, and 1-bar forward shift | Indicators, signals, exits, and S3 account trades `<= t_cut` are bit-for-bit identical under both violent perturbation and truncation; 1-bar forward shift raises `AssertionError` (`ADV-01C-RT-01 violation at signal`) | **`PASS`** |
| `RT-EV02-CE-05` | Razor-edge `dist_m20` (`1.20`, `1.200001`, `1.75`, `1.7500001`) + exact additive reflection `P' = 2C_0 - P`, `H' <-> L'`, `side' = -side` across `touch_ma`, `signed_dist_ma`, `simulate_exit_x2` | Zero overlap (`1.20 -> False`, `1.200001 -> True`, `1.75 -> True`, `1.7500001 -> False`; note `1.2000001 -> False`, see `ADV-RT-EV02-02`); exact mirror parity (`err = 0.0 < 1e-12`) | **`PASS`** |
| `RT-EV02-CE-06` | (a) Gap below initial stop (`O=85 < 90`) + spike above `+2R` (`H=130`); (b) `max_total_r = 2.0` with `2` breakeven-protected open symbols + `3` new `1.0R` symbols + `1` simultaneous 15m dup | (a) Immediate `sl_gap` at `85.0` (`-1.5R`); (b) Admits `2` new `1.0R` trades (`peak_port_unbe_r = 2.0 <= 2.0`) while holding `4` concurrent symbols (`max_concurrent_held_symbols = 4`), rejects 3rd `1.0R`, deduplicates 15m dup (`ADV-EV30-01` verified) | **`PASS`** |
| `RT-EV02-CE-07` | Runtime `sys.addaudithook` escape probes in parent + spawned child process (`quant_lib`, `AGENTS.md`, `e08_backtest`, `subprocess.Popen`, `socket`) + bundle-wide AST scan | Parent & child locked/unlisted/subprocess/network probes all blocked (`LockedDomainViolationError` / `WhitelistViolationError` / `NetworkLockError`); AST scan `19/19` files, `0` violations | **`PASS`** |
| `RT-EV02-CE-08` | Inline-backtick fake metric (`+98765.43R`, `4321.09`) + 1-byte mutation of `evidence/assertions_17.json` in `/tmp` copy | Backtick tampering returns `False` listing both missing tokens; 1-byte evidence mutation fails `verify_ev02.py verify` with non-zero exit & `MANIFEST_SHA256_MISMATCH` | **`PASS`** |

---

## 6. Repository Invariants & Budget Compliance (`REPLAYED`)

- **`e08_backtest/core_v1/FROZEN.sha256`**: `11/11` exact match (`shasum -a 256 -c FROZEN.sha256` -> all `OK`).
- **`runs/evolution_ledger.jsonl`**: `319` lines; first `317` lines SHA-256 = `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563` (unchanged).
- **`BUDGET.json`**:
  - Formal `02a` Builder wall: `34.5333 min <= 40.0 min` (Builder cap) and `<= 75.0 min` (formal `02a` cap).
  - Formal `02a` measured Python CPU: `0.11882 core-h <= 1.0 core-h` (Builder cap); 2-core wall ceiling: `1.1511 core-h <= 5.0 core-h` (formal `02a` cap); peak RSS `740.80 MiB`.
  - Prior `@ 9d260d72` sunk cost transparently included: `87.85 min / 0.5202 core-h`.
  - Cumulative Package `02`: `122.3833 / 240.00 min`, `1.6713 / 16.0000 core-h` -> remaining before cap: `117.6167 min / 14.3287 core-h` (`57.6167 min / 10.3287 core-h` surplus AFTER reserving `60.0 min / 4.0 core-h` for Cloud Gemini).

---

## 7. Non-Blocking Advisories (For Cloud Gemini & `02b / EV03` Hardening)

1. **`ADV-RT-EV02-01` (Budget Summary Denominator Pairing in `EV02_SUMMARY.md:L27`)**: `EV02_SUMMARY.md:L27` (`src/package_ev02.py:L317`) prints ``2 核保守上限 `1.1511 / 1.0000 core-h` ``, pairing the 2-core wall ceiling (`1.1511 core-h`, checked against `5.0 core-h` in `package_ev02.py:L193`) with the `1.0000 core-h` Builder CPU cap (checked against measured CPU `0.118820 core-h` in `package_ev02.py:L192`). All actual caps pass comfortably (`0.11882 <= 1.0`, `1.1511 <= 5.0`); align prose denominators in future summaries (`measured 0.118820 / 1.0000 core-h`; `2-core ceiling 1.1511 / 5.0000 core-h`).
2. **`ADV-RT-EV02-02` (`Min3_5MA` Microscopic Boundary Dead-Zone & Display Rounding in `src/core_v2/features.py:L154,L515`)**: `low_bound = 1.200001` cleanly enforces zero overlap with `L0_Base` (`<= 1.2`), but leaves a `1e-6` ATR dead-zone `(1.2, 1.200001)` (`dist_m20 = 1.2000001` evaluates `False`), and values in `[1.200001, 1.2005)` would round to `1.200` in `sig_item["dist_m20"] = round(dist_m20, 3)`. Recommend storing `dist_m20_raw` or using strict `dist_m20 > 1.2` consistently in future revisions.
3. **`ADV-RT-EV02-03` (Raw vs Collapsed Trace Event Counts & Benign `.pyc` Denials)**: `REPORT.md:L15` reports raw audit events (`189 + 15,744 = 15,933`) while `verify_ev02.py` reports uncollapsed trace lines (`189 + 523 = 712`); both reconcile exactly via `collapsed_runtime_duplicate_opens = 15,221` (`checks.json`), and `8` benign `external_denied` probes for `<HOST_OUTSIDE_REPO>/*.cpython-39.pyc` occurred during `static_audit_readonly` (`allowed = false`, `0` host leaks). Recommend printing both raw and trace-line counts side-by-side in future reports.
4. **`ADV-RT-EV02-04` (Intermediate Symlink Check in `src/core_v2/guards.py:L332`)**: `validate_input_path` checks `cand.is_symlink()` on the leaf component only (external parent-dir symlinks are still blocked by `relative_to(root_resolved)` as verified in `RT-EV02-CE-01`). Checking all intermediate path components for symlinks before `resolve()` is recommended for `02b / EV03`.

---

## 8. Final Local Audit Decision

- **Verdict**: **`PASS_LOCAL_REDTEAM`**
- **Blocking Defects**: `0`
- **Eligible Next Action (Requires Coordinator / Cloud Gemini / ZPJ)**: Hand off `EV02_REVIEW.zip`, `REDTEAM_PRIOR_SEAL.json`, and `INDEPENDENT_REVIEW_LOCAL.md` for Cloud Gemini independent review. Do NOT auto-start `02b / EV03` or touch `live_monitor/` without explicit authorization.
