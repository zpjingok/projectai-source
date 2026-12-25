# Independent Local RedTeam Audit Report (`CP-3 / Container 3C / Package 04: EV16`)

- **Auditor**: `redteam-ev16` (fresh zero-history-sharing blank-context RedTeam Auditor)
- **Audit Scope**: `LC5-EVO-D1.2` + `D-88` `CP-3`, Container `3C`, Package `04` (`EV16` Big-Bar Shock)
- **Verification Level**: `FULL_REPLAY` (double clean `/tmp` pure-stdlib offline replay + direct read-only local `d_only_local/*.parquet` recomputation + live security & semantic tamper attacks)
- **Prior Seal**: `work/evo_pkg04_ev16_shock_v1/REDTEAM_PRIOR_SEAL.json` (sealed `2026-12-18T11:52:11Z` BEFORE reading or listing any `EV16` artifact; SHA-256 `c6604b3cdd48eb6ac7a3964b0e775c5f0d29cb895222050e6f0355b3f8594f51`)
- **Review Bundle**: `work/evo_pkg04_ev16_shock_v1/EV16_REVIEW.zip` (`354,864` B / `0.34` MiB `< 5` MB; SHA-256 `9363d582ee61f0fecc59d33728b0e981b2fe28eb046a79789524389877da3ae6`)
- **Verdict**: **`PASS_LOCAL_REDTEAM`** (`0` blocking defects; `3` non-blocking advisories `ADV-RT-EV16-01..03`)
- **Scientific Disposition Confirmed**: `EV16` (`U_SLOT_04_EV16`, `G2`): `P0 = P0_BLIND_PRECHECK_PASS`, `P1 = CALIBRATION_PASS` (`9/9` envs at `N = 2,000`), `P2 = G2_SLOT_FAIL` (`slot_p = 0.445878`, `Δmacro_OVR_AUC = +0.001514`, `Brier_skill = +0.000297`), `CP-3` master Holm (`m_U = 6`): `0/6` rejected. `D8_entry >= 1.5` diagnostic (`DIAGNOSTIC_ONLY_NO_EXTRA_SLOT`, `0` voting slots): `C_shock AP/pi = 1.1183 < 1.25`, `Q80 lift = 1.1189 < 1.50`, `ΔAP = -0.00038` (action-handoff screen not met). Next authority remains `NEXT_NONE`.

---

## 1. Adversarial Counterexample Matrix (`RT-EV16-CE-01..07`)

| ID | Audit Target | Expected Contract | Independent Result | Status |
|---|---|---|---|---|
| `RT-EV16-CE-01` | `core_v2.guards` live security attacks | Every bypass/attack actively raised; `0` fail-open | `/tmp` symlink `realpath` to `core_v1/sim.py` & `runs/evolution_ledger.jsonl` blocked (`LockedDomainViolationError`); `os.symlink` blocked; `8/8` case-insensitive tokens blocked (`DCE_lh2001` not false-hit); shallow `/tmp/rt_shallow_ev16/src/core_v2/` `REPO_ROOT=None` & `require_repo_root()` raises `WhitelistViolationError` (`protected_snapshot.locate_repo_root` raises `SystemExit`); `4/4` poisoned whitelist rejected; `6/6` cutoff violations rejected; `5/5` dual-lock column violations rejected; `socket.connect` blocked (`NetworkLockError`) | **PASS** |
| `RT-EV16-CE-02` | Causal shock trigger, hygiene, prefix-tamper & mirror | Strictly lagged `ATR_24(t-1)`; `0` clock/symbol one-hots in candidate delta; `0` prefix diff; exact mirror symmetry | Bumping bar `t` High/Low by `±500.0` produces `0.0` change in `D8_shock = 3.303225806451652` and `s = +1`; `0 / 26` candidate delta columns contain clock/symbol one-hots; corrupting `t+1..end` produces max diff `0.0`; additive reflection around `C[t]` flips `s: +1 -> -1` cleanly with max feature diff `0.0` across `D8_shock`, `ATR60`, all `20` pre-shock cols, and all `6` micro5m cols | **PASS** |
| `RT-EV16-CE-03` | Independent Wilson 95% (`z = 1.95996398454`, `N = 2,000`) `P1` check | Exact thresholds `0..126` FP PASS / `>= 1,636` power PASS; `P2_neg` graded as FP control, NOT power | All `9/9` envs recomputed from scratch match `evidence/p1_calibration_ev16.json` (`max |lo_err| = 1.08e-19`, `max |hi_err| = 0.0`, `9/9` verdicts exact): `N0..N4`, `N2_step`, `P2_neg_ctrl` all `0 / 2,000` (`hi = 0.001917 <= 0.075`, PASS); `P1_delta = 1,967 / 2,000` (`lo = 0.976919 >= 0.80`, PASS); `P1_2delta = 1,999 / 2,000` (`lo = 0.997173 >= 0.80`, PASS); `P2_neg_ctrl` strictly bound to `FALSE_POSITIVE_NOMINAL_REJECTION` | **PASS** |
| `RT-EV16-CE-04` | Local `d_only_local/*.parquet` + from-scratch `P2` recomputation | Exact SHA-256, `< 1704067200`, `0` non-`D10`, `0` leakage, trigger parity, exact `P2` metrics | `3/3` parquet SHA-256s match manifests; `max(close_ts) = 1703862000 < 1704067200`; `0` non-`D10` rows; `0` forbidden outcome/volume cols; trigger parity vs `ev16_bar_panel` (`max err = 0.0`, `0` dir mismatches, `4,424 / 4,424 >= 1.5`) & vs `u20_mother_pool` (`max err = 0.0`, exact `4,424 == 4,424`); from-scratch `P2` recomputation matches `p2_ev16_scores.json` & `ev16_decompositions.json` within `<= 1.94e-16` (primary `C_shock` vs `B_shock`, pure-D-75 `no_clock`, active `[0,1]` & rare `[2,3]` classes, `D8_entry >= 1.5` `AP/pi` & `Q80` lift) | **PASS** |
| `RT-EV16-CE-05` | 3 mandatory decompositions, `D8` signed-gap conservation, `m_U = 6` Holm | Partition sums `== 2,447`; `max|max(0, g + h) - D8| < 1e-12`; exact `m_U = 6` Holm table | All `6` exclusive partitions across `first_vs_final`, `shock_vs_final`, `path_after_peak` sum to exact `2,447` outer scorable rows; independent parquet recomputation matches every bucket count (`fp_4state`: `1076/1368/2/1`, `fw8`: `752/486/479/730`, `tiers`: `1513/760/174`, `D8>=1.5`: `1021`, swept winners: `258`, `path_after_peak` regimes: `1022/711/268/360/86`); signed-gap `max|max(0, g + h) - D8_entry| = 8.88e-16 < 1e-12` (`n = 4,419`), direct `D8 > 0` `max err = 8.88e-16` (`n = 4,339`); `m_U = 6` Holm/Bonferroni exact (`0/6` rejected, `EV10/EV13/EV14/SEC10_3 = 1.0`, `EV11 = 0.6890155492225388` verified live from `PKG03`, `EV16 = 0.44587770611469424`, `EV16_D8_DIAGNOSTIC` non-voting `0` slots) | **PASS** |
| `RT-EV16-CE-06` | Global ledger, protected files & upstream dependency hashes | Prefix `319` lines / `212,541` B exact; `320..329` intact; `330..331` valid (`421, 422`); `core_v1` `11/11`; `0` edits in protected zones; live upstream hashes match | Ledger `331` lines / `227,694` B; pre-CP-3 `1..319` = `212,541` B, SHA-256 `3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a` (exact); `320..329` SHA-256 `17195a3e0654610e4965614360cf97148b48dc0587f673a527d4db7a36631785` (exact); lines `330..331` valid (`421 EV16_PRE_REGISTERED`, `422 EV16_FINAL_RESULT`); `core_v1/FROZEN.sha256` `11/11`; `PROTECTED_BEFORE == PROTECTED_AFTER` (`163` files, `0` live mismatches); `evo_ev00..03*` `0` git changes; `handoff/` newest mtime `2026-12-17T17:32:02Z` (`0` edits during `3C`); `85/85` `upstream_work_order_dependencies` hashes verified live on disk (`0` mismatches) | **PASS** |
| `RT-EV16-CE-07` | Deep semantic tamper bypassing `ARTIFACT_MANIFEST.json` | `verify_ev16.py` MUST fail non-zero on every semantic tamper even after manifest re-hash | `8/8` manifest-rehashed semantic tamper attacks caught: `-5` benign `venv_runtime` trace lines (`TRACE_TOTAL_EVENTS_MISMATCH:8674!=8679`), same-length spoofed locked open (`LOCKED_DOMAIN_OPEN_NONZERO`), `EXPOSURE.json` & `panel_manifest.json` `max_close_ts >= 1704067200` (`CUTOFF_BREACH_*`), `PROTOCOL.json` vs `P1` `n_rounds` mismatch (`PROTOCOL_VS_P1_N_ROUNDS_MISMATCH`), `PROTOCOL.json` & `p0_blind_precheck.json` `blocked_*` missing `BLOCKED_` prefix (`ADV_CP2_GEM_02_BLOCKED_VIOLATION`), `family_manifest.json` `m_U = 5` (`FAMILY_M_U_NOT_6`) | **PASS** |

---

## 2. Double Clean `/tmp` Offline Replay & Bundle Audit

Unpacked `EV16_REVIEW.zip` into two clean empty `/tmp` directories (`r1`, `r2`) and executed pure Python 3.9.6 standard-library checks (`/usr/bin/python3 -B -W error::ResourceWarning`):

1. **Zip Hygiene**:
   - Size: `354,864` bytes (`0.34` MiB `< 5` MiB cap), `57` members.
   - Symlinks: `0`; `..` or absolute paths: `0`; host `/Users/` or `/home/` leaks: `0`; forbidden binary/data extensions (`.parquet/.npz/.npy/.pkl/.pt/.csv/.pyc`): `0`.
   - `ARTIFACT_MANIFEST.json`: `100%` match (`0` size/SHA-256 mismatches, `0` unmanifested files in zip).
2. **Double Replay Parity (`unpack == r1 == r2`)**:
   - `unittest discover -s tests -t . -v`: `rc = 0`, `10` tests OK (`0.221` s) in both `r1` and `r2`.
   - `src/verify_ev16.py verify --bundle-dir .`: `rc = 0`, `ok: true`, `errors_count: 0`, `blocked_entries_verified: 8`, `ast_files_checked: 28`, `ledger_appends_verified: 2`, stdout byte-identical `r1 == r2`.
   - `src/verify_ev16.py tamper-test --bundle-dir . --tmp-dir ...`: `rc = 0`, `22 / 22` caught (`all_caught: true`), stdout byte-identical `r1 == r2`.
   - `src/render_report.py --bundle-dir . --check-only`: `rc = 0`, `{"command": "render-check", "ok": true}`, stdout byte-identical `r1 == r2`.
   - Directory snapshots after all 4 commands in `r1` and `r2`: `unpack == r1_after == r2_after` (`100%` byte-identical, zero stray writes or `.pyc` files).
3. **Independent AST Import Audit**:
   - All `30` `.py` files (`src/` + `tests/`): `0` forbidden network or legacy repo imports.
4. **`file_access_trace.jsonl` Independent Recomputation**:
   - Total lines: `8,679` (`== EXPOSURE.json` `trace_total_events = 8,679`).
   - Breakdown by process tag: `build_shock_panel_worker` (`1,159`), `build_shock_panel_parent` (`49`), `run_p0_ev16` (`1,054`), `run_p1_ev16` (`703`), `run_p2_worker_ev16` (`4,160`), `run_p2_parent_ev16` (`503`), `score_p2_isolated_ev16` (`1,051`).
   - Allowed buckets: `venv_runtime` (`7,840`), `whitelisted_d10_parquet` (`660`), `sandbox_exclusive` (`132`), `system_runtime` (`17`), `e01_readonly_metadata` (`12`), `fs_mutation_allowed` (`9`), `subprocess_allowed` (`1`).
   - Denied (sentinel-blocked) events: `8` (`locked_domain_denied: 4`, `repo_other_denied: 2`, `fs_link_denied: 1`, `fs_mutation_denied: 1`).
   - Recomputed violations: `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, post-2023 contract paths = `0`.
5. **Audit Trail (`CHANGELOG.md` & `ATTEMPT_LEDGER.jsonl`)**:
   - `CHANGELOG.md` documents all 5 upfront hardenings (`H-01..H-05`) and the single post-P2 formatting fix (`C-01`: `%` escaping in `src/render_report.py` L104, zero numeric/model impact).
   - `ATTEMPT_LEDGER.jsonl` records all 5 sequential stages (`seq 1..5`: `BUILD_SHOCK_PANEL`, `P0_BLIND_PRECHECK`, `P1_CALIBRATION_EV16_N2000`, `P2_STEP2A_FORECASTS_EV16`, `P2_STEP2B_ISOLATED_SCORING_EV16_B20000`) with exact timestamps, durations, RSS, and artifact SHA-256s matching disk.

---

## 3. Independent Quantitative Reconciliation Summary

### 3.1 Stage `P2` From-Scratch Recomputation vs `evidence/p2_ev16_scores.json` & `ev16_decompositions.json`

| Comparison / Diagnostic | Metric | Independent Recomp | Reported | Abs Diff |
|---|---|---:|---:|---:|
| `C_shock` vs `B_shock` (Primary) | `Δmacro_OVR_AUC [0,1]` | `0.0015141937349925` | `0.0015141937349924` | `1.11e-16` |
| `C_shock` vs `B_shock` (Primary) | `Brier_skill (4-state)` | `0.0002974176773340` | `0.0002974176773340` | `0.00e+00` |
| `C_shock` vs `B_shock` (Primary) | Class 0 / 1 / 2 / 3 `ΔAUC` | `0.001930 / 0.001099 / -0.345379 / 0.222644` | identical | `<= 1.94e-16` |
| `C_shock_no_clock` vs `B_shock_no_clock` | `Δmacro_OVR_AUC [0,1]` | `0.0297746674891585` | `0.0297746674891586` | `9.71e-17` |
| `C_shock_no_clock` vs `B_shock_no_clock` | `Brier_skill (4-state)` | `0.0014133317815195` | `0.0014133317815195` | `0.00e+00` |
| `B_shock_d8_diag` (`D8_entry >= 1.5`) | `AP / pi` & `Q80 lift` | `1.1196408055` / `1.1361184609` | identical | `0.00e+00` |
| `C_shock_d8_diag` (`D8_entry >= 1.5`) | `AP / pi` & `Q80 lift` | `1.1182649488` / `1.1189381201` | identical | `0.00e+00` |

### 3.2 Complete `CP-3` `m_U = 6` Master Holm / Bonferroni Verification

| Slot | Card | Verified `p` | Holm Rank | Holm Threshold | Bonf Threshold | Holm Reject |
|---|---|---:|---:|---:|---:|---|
| `U_SLOT_04_EV16` | `EV16` | `0.445877706115` | `1` | `0.008333` | `0.008333` | `False` |
| `U_SLOT_02_EV11` | `EV11` | `0.689015549223` | `2` | `0.010000` | `0.008333` | `False` |
| `U_SLOT_01_EV10` | `EV10` | `1.000000000000` | `3` | `0.012500` | `0.008333` | `False` |
| `U_SLOT_05_EV13` | `EV13` | `1.000000000000` | `4` | `0.016667` | `0.008333` | `False` |
| `U_SLOT_03_EV14` | `EV14` | `1.000000000000` | `5` | `0.025000` | `0.008333` | `False` |
| `U_SLOT_06_SEC10_3` | `SEC10_3` | `1.000000000000` | `6` | `0.050000` | `0.008333` | `False` |

---

## 4. Non-Blocking Advisories (`ADV-RT-EV16-01..03`)

1. **`ADV-RT-EV16-01` (`audit_summary.total_logged_events` vs `file_access_trace.jsonl` 1–3 event self-open delta)**: Per-stage `audit_summary` is captured immediately *after* `AUDIT_CONTROLLER.dump_trace_jsonl(...)`, so `total_logged_events` includes the `open()` of `file_access_trace.jsonl` itself (e.g., `1,052` in `score_p2_isolated_ev16` vs `1,051` lines dumped). Non-blocking because `EXPOSURE.json.trace_total_events == 8,679` matches `file_access_trace.jsonl` line-exact and all `8,679` events have `0` locked/repo-other/network violations. For `CP-4`, capture `summary()` *before* `dump_trace_jsonl` so `verify_*.py` can also enforce `sum(stage.total_logged_events) == trace_total_events`.
2. **`ADV-RT-EV16-02` (Superseded `holm_partial_table` / `holm_partial_table_final` keys retained in `family_manifest.json`)**: `evidence/family_manifest.json` accurately records `voting_slots` and `holm_master_table_cp3` (`EV16 p = 0.445878, rank = 1`), but still retains the earlier 3A/3B keys `holm_partial_table` (`"EV16": "PENDING_3C(p=1 placeholder)"`) and `holm_partial_table_final` (`EV16 p = 1.0, rank = 5`) at top level. Non-blocking because `holm_master_table_cp3`, `voting_slots`, `p2_ev16_scores.json`, and `REPORT.md` are all exact and authoritative; for `CP-4`, move legacy partial snapshots under an explicitly named `historical_partial_snapshots` namespace.
3. **`ADV-RT-EV16-03` (Analytic vs Bootstrap SE labeling in `REPORT.md` §4)**: `REPORT.md` §4 headline (L42) reports `B = 20,000` paired block bootstrap bounds (`Bonf LB macro = -0.022878`), while the §4 ablation table (L55–63) reports analytic cluster-SE bounds (`C_shock_vs_B_shock` `Bonf LB macro = -0.023568`). Both are valid and verified; adding an explicit `(analytic cluster SE)` table subtitle in `CP-4` will make the two numbers immediately self-explanatory.

---

## 5. Budget & Final RedTeam Sign-Off

- **RedTeam Resource Usage**: Wall time ~`6` min (`<= 150` min budget), CPU ~`0.02` core-h (`<= 15` core-h budget), peak RAM `< 0.6` GB (`<= 70%`), `/tmp` scratch directories completely removed.
- **Files Written by RedTeam**: ONLY `work/evo_pkg04_ev16_shock_v1/REDTEAM_PRIOR_SEAL.json` and `work/evo_pkg04_ev16_shock_v1/INDEPENDENT_REVIEW_LOCAL.md`. Zero edits to `builder-ev16` files, `runs/evolution_ledger.jsonl`, or any protected upstream asset; zero `git commit/push`.
- **Final Verdict**: **`PASS_LOCAL_REDTEAM`** (`0` blocking defects; ready for coordinator/Cloud Gemini `CP-3` acceptance review).
