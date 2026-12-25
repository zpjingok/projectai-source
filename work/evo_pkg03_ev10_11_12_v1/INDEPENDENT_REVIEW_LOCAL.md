# Independent Local RedTeam Audit Report — Package 03 (`EV10 / EV11 / EV12 / §10.3`)

- **Auditor**: `redteam-pkg03` (fresh zero-history-sharing blank-context RedTeam Auditor)
- **Work Order / Scope**: `LC5-EVO-D1.2` + `D-88` `CP-3`, Container `3B` Package `03` (`EV10 / EV11 / EV12 / SEC10_3`)
- **Verification Level**: `FULL_LOCAL_REPLAY_AND_PARQUET_AUDIT` (Double Clean `/tmp` Pure-Stdlib Replay + Live `core_v2.guards` Attacks + Direct Read-Only `d_only_local/*.parquet` & From-Scratch `P2` Recomputation)
- **Prior Seal**: `work/evo_pkg03_ev10_11_12_v1/REDTEAM_PRIOR_SEAL.json` (sealed `2026-12-18T10:47:00Z` BEFORE reading or listing any `PKG03` artifact; SHA-256 `30bad13ab959a96301a21abc75a530368f9278f100856321c74b16f17dd001b7`)
- **Audited Review Bundle**: `work/evo_pkg03_ev10_11_12_v1/PKG03_REVIEW.zip` (`402,093` B, SHA-256 `8a0f66a7ae421e124097f09907a0961db96461d61694ffe4a8528e0a445609cf`)
- **Final Local RedTeam Verdict**: **`PASS_LOCAL_REDTEAM`** (`0` blocking defects; `3` non-blocking advisories `ADV-RT-PKG03-01..03` for Container `3C` / future retries; `NEXT_NONE` — awaits Cloud Gemini review / ZPJ authorization)

---

## 1. Executive Summary & Verdicts Confirmed

| Card | Gate / Role | Builder Verdict | Independent RedTeam Audit | Slot `p` | Family `m_U` |
|---|---|---|---|---:|---:|
| `EV10` | `G1` slot 1 | `P1 CALIBRATION_FAIL` / `P1_STOP_NO_UNBLIND` | **CONFIRMED** (`10 PASS / 0 HOLD / 1 FAIL`; `P1_delta = 1552/2000`; `0` G1 outer-fold Y unblinding; see `ADV-RT-PKG03-01` & `03`) | `1.000000` | `6` |
| `EV11` | `G2` slot 2 | `P1 CALIBRATION_PASS` / `G2_SLOT_FAIL` | **CONFIRMED** (`9/9 PASS` P1; from-scratch P2 recomputation matches to `< 1e-12`: `Δmacro = +0.00213146`, `Brier_skill = -0.00002566`) | `0.689016` | `6` |
| `EV12` | `KNOWLEDGE_ONLY` (`0` slots) | `NO_STABLE_FAMILY_FALLBACK_CONTINUOUS` (all 4 folds) | **CONFIRMED** (Pure-U, `0` H/W/W26 anchors, train-only clustering frozen before outcomes, max ARI `0.1445 < 0.60`, 4/4 outputs complete) | `n/a` (`0` slots) | `6` |
| `SEC10_3` | `G1` slot 6 | `DEFERRED_BUDGET` | **CONFIRMED** (D1.2 §8.3 pruning: `163.12 min` rem `< 170.5 min` est; `p = 1.0`, `m_U = 6` intact) | `1.000000` | `6` |

---

## 2. Double Clean `/tmp` Offline Replay & Bundle Hygiene

Unpacked `PKG03_REVIEW.zip` into three isolated empty `/tmp` directories (`unpack`, `r1`, `r2`) and executed pure-stdlib `/usr/bin/python3 -B -W error::ResourceWarning` (`Python 3.9.6`):

| Check | Result | Measured Value |
|---|---|---|
| Zip size `< 5 MB` | **PASS** | `402,093` B (`0.383` MiB), `68` entries |
| Zip safety (symlinks / `..` / `/Users/` or `/home/` / forbidden exts) | **PASS** | `0` symlinks, `0` `..`, `0` host paths (in filenames AND all file contents), `0` `.parquet/.npz/.npy/.pkl` |
| `ARTIFACT_MANIFEST.json` SHA-256 + size match | **PASS** | `67/67` exact match, `0` mismatches, `0` unlisted extras |
| Offline unit tests (`r1` & `r2`) | **PASS** | `10/10` OK (`0.311s` / `0.293s`), `0` `ResourceWarning` |
| `verify_pkg03.py verify` (`r1` & `r2`) | **PASS** | `ok = true`, `0` errors (`9` blocked entries verified, `8` ledger appends verified, `30` AST src files checked) |
| `verify_pkg03.py tamper-test` (`r1` & `r2`) | **PASS** | `23/23` built-in tamper cases caught (`all_caught = true`) |
| `render_report.py --check-only` (`r1` & `r2`) | **PASS** | `ok = true` (100% script-rendered `REPORT.md` & `PKG03_SUMMARY.md`) |
| Determinism (`unpack == r1 == r2`) | **PASS** | `100%` byte-identical across all `68` files |
| Independent AST import audit (all `32` `.py` files) | **PASS** | `0` forbidden imports (`quant_lib`, `e08_backtest`, `socket`, `urllib`, `requests`, `http`, etc.); third-party libs restricted to compute scripts |
| Independent `file_access_trace.jsonl` recomputation | **PASS** | `11,606` total events (exact match to `EXPOSURE.json`); `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`; `7` denied events = 100% expected `sentinel_expected_block = true` probes (`661` whitelisted D10 parquets, `16` readonly metadata, `179` sandbox, `10,710` venv, `24` sys, `8` sandbox fs mutations, `1` allowed subprocess) |
| `CHANGELOG.md` & `ATTEMPT_LEDGER.jsonl` completeness (`ADV-RT-U20-05`) | **PASS** | Logs `H-01..H-05` upfront hardening & `C-01..C-09` code edits; P0 run #1 preserved as `ERROR_SUPERSEDED` under `evidence/superseded/`; `ATTEMPT_LEDGER` sum (`190.1467 min`, `12.557936 core-h`) matches `BUDGET.json` exactly; `trace_parts/` empty |

---

## 3. Adversarial Counterexample Suite (`RT-PKG03-CE-01` .. `RT-PKG03-CE-07`)

### `RT-PKG03-CE-01`: `core_v2.guards` Live Security Attacks — **PASS**
- **`ADV-CP2-GEM-01` shallow `/tmp/rt_shallow_1dir/src/core_v2/`**: `data.REPO_ROOT is None` and `data.require_repo_root()` raised `WhitelistViolationError` (no fail-open to `/` or `/tmp`).
- **`ADV-RT-U20-03` case-insensitive forbidden tokens**: `14/14` obfuscated variants blocked (`Oot_2025`, `vAuLt_2026`, `mT4_live`, `OOT-2025`, `vault2026`, `x_H20/`, `cFfEx.Im`, `gFeX_Lc`, `sHfE_aO`, `SHFE_BR`, `CZCE_sH`, `Strategy-Research-V2`, `Quant_Lib`, `LIVE_MONITOR`); `3/3` legitimate D10 contracts (`DCE_lh2001`, `DCE_lh2109`, `SHFE_ru2305`) passed without false positives.
- **Poisoned whitelist (`OOT_2025`, `Vault_2026`, `mt4`, `CFFEX_IM`, `SHFE_ao`, `../`)**: `6/6` paths rejected with `LockedDomainViolationError` even when injected directly into `whitelist_rel_paths`; `7/7` forbidden symbols (`T5` + `SHFE.au/ag`) rejected by `validate_symbol_d10`.
- **Cutoff `>= 1704067200`**: `8/8` invalid cutoffs (`1704067200`, `1704067201`, `1735689600`, `None`, `True`, `0`, `-100`, `"2024-01-01 00:00:00"`) rejected with `CutoffViolationError`; `1704067199` allowed.
- **Dual-lock column guard**: `8/8` forbidden column projections and tainted schemas (`volume`, `open_interest`, `oi`, `turnover`, `fp_4state`, `y_clean_adv`, `fp_target`, `outcome_r32`) rejected with `ColumnGuardError`.
- **`ADV-RT-U20-02` live audit hook attacks (isolated subprocess)**:
  - `open()` via `/tmp` symlink pointing to `e08_backtest/core_v1/sim.py`: **BLOCKED** (`LockedDomainViolationError`).
  - `os.listdir()` via `/tmp` symlink pointing to `e08_backtest/core_v1`: **BLOCKED** (`LockedDomainViolationError`).
  - `os.symlink()` creation while hook active: **BLOCKED** (`LockedDomainViolationError`).
  - `os.remove()` on `AGENTS.md`: **BLOCKED** (`LockedDomainViolationError`).
  - `socket.socket()` network call: **BLOCKED** (`NetworkLockError`).

### `RT-PKG03-CE-02`: Feature Hygiene, Causality, Mirror Symmetry & `D1.2` `T01` — **PASS**
- **Hygiene**: `0` clock/hour/weekday/symbol one-hots or volume/OI/outcome columns across all `40` candidate delta columns (`EV10`, `EV11`, `EV12`).
- **Randomized 20-trial causal prefix-truncation & mirror symmetry stress test**:
  - Tampering bars `t+1..end` produced max abs error `0.000e+00` at bar `t` across `EV10` 32-bar segments, `EV12` 128-bar segments, `EV11` shape/pace, and NumPy `EV11` grammar symbols.
  - Additive price reflection (`2*C_t - P`, `H <-> L`, `s -> -s`) produced max abs error `0.000e+00` across `ATR60`, `EV10` `B1`/`B0`, `micro5m`, `EV11` shape/pace, and NumPy `EV11` grammar symbols.
- **Independent `D1.2 §8.2 T01` synthetic check**: Identical warmup + swapped first two 8-bar roundtrip segments (`100->103->100` vs `100->99->100`) + shared last 16 bars -> `ATR60 / ATR240 / ATR14` diffs `0.0`, `B0` exact invariant (`True`), `B1` changes (`True`).

### `RT-PKG03-CE-03`: Hard Gate Enforcement on `EV10` `P1` Outcome — **PASS (with Advisory `ADV-RT-PKG03-01`)**
- Independently recomputed all `11` `EV10` `P1` environments from raw counts at exact `z = 1.95996398454`, `N = 2,000`: all Wilson 95% intervals match `evidence/p1_calibration_ev10.json` to `< 1e-12`.
  - Null/control envs (`9/9 PASS`): `N0 = 67`, `N1 = 66`, `N2 = 38`, `N2_step = 102`, `N3 = 38`, `N4 = 46`, `P2_neg_ctrl = 45`, `v3A = 71` (`valid_weight_ratio = 1.0`, `|mean| = 0.000123 <= 0.003`, `|median| = 0.0 <= 0.003`), `v3B = 91` (all `<= 126`).
  - `EV10_G1_P1_2delta = 1972/2000` (`[0.979840, 0.990296]` -> `PASS`, `>= 1,636`).
  - `EV10_G1_P1_delta = 1552/2000` (`[0.757209, 0.793733]` -> `FAIL`, `<= 1,564`).
  - Overall `EV10` `P1`: `CALIBRATION_FAIL` (`p2_unblinding_authorized = false`).
- **Zero `EV10` `G1` unblinding verified**: `evidence/p2_ev10_scores.json`, `evidence/forecasts_manifest_ev10.json`, and `d_only_local/pkg03_ev10_outer_forecasts.parquet` do not exist; `family_manifest.json` keeps `U_SLOT_01_EV10` at `p_value = 1.0`, `status = P1_NOT_PASS_P_EQUALS_1`, `m_U = 6` intact; ledger `trial_id 414` records `EV10_P1_CALIBRATION_FAIL_NO_UNBLIND`.
- **H2H (`EV10` vs `EV11`) audit**: `run_p2_pkg03.py` refit `B1` and `B0` under 4-state `G2` (`y_fp_4state`) inside `EV11`'s authorized `P2` run (`CALIBRATION_PASS`) per pre-registered `PROTOCOL.json` L159 (`EV10_B1_g2_vs_EV10_B0_g2` descriptive H2H: `Δmacro = +0.002814`, `Brier_skill = +0.000021`, Bonf LB `< 0`). This stayed strictly inside `EV11`'s authorized `G2` evaluation, did NOT run `EV10` `G1` (`y_clean_adv`), and did NOT claim slot 1 (`p = 1.0`). See non-blocking advisory `ADV-RT-PKG03-01` regarding indirect `CLEAN_ADVANCE` (`y_fp_4state == 0`) exposure disclosure for any future `EV10` retry.

### `RT-PKG03-CE-04`: `EV11` `P1` Wilson + Local Parquet Audit + From-Scratch `P2` Recomputation — **PASS**
- **All `9` `EV11` `P1` environments independently verified** (`z = 1.95996398454`, `N = 2,000`, Wilson match `< 1e-12`):
  - Null/control (`7/7 PASS`): `N0 = 4`, `N1 = 2`, `N2 = 0`, `N2_step = 3`, `N3 = 0`, `N4 = 0`, `P2_neg_ctrl = 0` (all `<= 126`).
  - Power (`2/2 PASS`): `P1_delta = 1965/2000` (`[0.975760, 0.987390]`), `P1_2delta = 1984/2000` (`[0.987044, 0.995070]`), both `>= 1,636`.
  - Overall `EV11` `P1`: `CALIBRATION_PASS`.
- **Direct read-only audit of `d_only_local/*.parquet` (`./.venv/bin/python3`)**:
  - `pkg03_bar_panel.parquet`: `268,460` rows, SHA-256 `5be7a567b08b...` exact match, `max(close_ts) = 1703862000 < 1704067200`, `0` non-D10 rows, `0` forbidden columns.
  - `pkg03_rows.parquet`: `214,184` rows, SHA-256 `6f6d63d5cfd3...` exact match, `0` forbidden columns.
  - `pkg03_ev11_outer_forecasts.parquet`: `118,542` rows, SHA-256 `b89a7430e4a4...` exact match, `max(close_ts) = 1703598300 < 1704067200`, `0` non-D10 rows, `0` forbidden columns, all probability vectors sum to `1.0` (`< 1e-12`) within `[0, 1]`.
- **Independent from-scratch `P2` recomputation (zero builder scoring code imported)**:

| Comparison | Independent `Δmacro_OVR_AUC` | Abs Err vs JSON | Independent `Brier_skill` | Abs Err vs JSON | Class 0 `ΔAUC` | Class 1 `ΔAUC` |
|---|---:|---:|---:|---:|---:|---:|
| `challenger_vs_B_pace` | `+0.00213146` | `1.04e-16` | `-0.00002566` | `0.00e+00` | `+0.002170` | `+0.002093` |
| `challenger_vs_U20_V1` | `+0.00185672` | `7.42e-16` | `-0.00008914` | `0.00e+00` | `+0.001927` | `+0.001786` |
| `V1_no_clock_nc` | `+0.00084338` | `9.98e-15` | `-0.00001542` | `0.00e+00` | `+0.000839` | `+0.000847` |
| `H2H_EV10_B1_vs_B0_g2` | `+0.00281376` | `7.01e-16` | `+0.00002097` | `0.00e+00` | `+0.002815` | `+0.002812` |

### `RT-PKG03-CE-05`: `EV12` Pure-`U` & `SEC10_3` `DEFERRED_BUDGET` — **PASS**
- **`EV12`**: `role == "KNOWLEDGE_ONLY"`, `voting_slots == 0`, `pure_u_no_manual_rules_no_w26_anchor == true`, `0` H/W/W26 references in `run_ev12_pkg03.py`, train-only k-medoids solutions frozen (`frozen_solutions_sha256_before_outcomes`) before reading outcomes. All 4 outer folds had median block-resample ARI `< 0.60` (`2020: 0.0556/0.1185/0.0948`, `2021: 0.0221/0.0995/0.1445`, `2022: 0.0504/0.1094/0.1263`, `2023: 0.0850/0.1260/0.0855`), cleanly triggering `NO_STABLE_FAMILY_FALLBACK_CONTINUOUS` (`selected_k = None`). All 4 required outputs present (`family_cards = 24`, `reverse_census = 4` folds, `forward_probs = 4` folds + cross-fold + drift, `counterexamples = 4` folds); model-based descriptive G2 `NOT_RUN` transparently disclosed.
- **`SEC10_3`**: Cleanly marked `DEFERRED_BUDGET`, `p_value = 1.0`, `m_U = 6` intact (`m_U_never_shrunk = true`). Budget arithmetic matches `D1.2 §8.3`: Tier `L` container cap `720 min / 72 core-h`, builder target `380 min / 38 core-h`, elapsed `216.88 min (57.07%)`, remaining `163.12 min < 170.5 min` empirical ×1.25 estimate; `redteam_remaining_wall_minutes = 322.57 >= 150.0` (within all caps).

### `RT-PKG03-CE-06`: Ledger, Frozen `core_v1`, & Upstream Immutability — **PASS**
- `runs/evolution_ledger.jsonl`:
  - Pre-CP-3 prefix lines `1..319` (`212,541` B): exact SHA-256 `3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a`.
  - Container `3A` lines `320..321`: exact SHA-256 `431f3bb2a98f1c18f3726dde65d08f0240342264a86fb8340ad9fe20b1159271`.
  - Container `3B` appended lines `322..329`: `8` valid append-only JSON rows (`trial_id 413..420`: `EV10 / EV11 / EV12 / SEC10_3` `PRE_REGISTERED` & `FINAL_RESULT` pairs).
- `e08_backtest/core_v1/FROZEN.sha256`: `11/11` exact match on disk.
- Live verification of `upstream_work_order_dependencies` in `PROTOCOL.json`: `73/73` exact SHA-256 match on disk (`01a_rev2`, `01b`, `01c`, `02a`, `02b`, `3A_U20`, `E01`, `core_v1`, `AGENTS.md`).
- Live verification of `PROTECTED_BEFORE.json == PROTECTED_AFTER.json` against disk: `89/89` exact SHA-256 match (`0` byte edits to `work/evo_u20_mother_baseline_v1/`, `work/evo_ev00..03*`, or `handoff/`; pre-existing uncommitted `handoff/` edits have mtimes `2026-12-17T09:30..09:32-0800`, >13h prior to builder start).

### `RT-PKG03-CE-07`: Deep Semantic Tamper Attacks Bypassing `ARTIFACT_MANIFEST.json` — **PASS (with Advisory `ADV-RT-PKG03-02`)**
For each attack, the target artifact was mutated AND `ARTIFACT_MANIFEST.json` was re-signed (`sha256` & `size_bytes`) before running `src/verify_pkg03.py verify --bundle-dir .`:

| Attack | Mutated Target (with re-signed Manifest) | Caught? | Verifier Error Triggered |
|---|---|---|---|
| `A1_trace_count_truncation` | Truncate `file_access_trace.jsonl` to `10` lines | **CAUGHT (`rc=1`)** | `TRACE_TOO_FEW_EVENTS` |
| `A2_trace_count_subtle_minus5` | Delete `5` trailing benign lines (`11601` vs `EXPOSURE.trace_total_events = 11606`) | **NOT CAUGHT (`rc=0`)** | *Gap logged as `ADV-RT-PKG03-02`* |
| `A3_trace_spoofed_locked_domain` | Append locked open spoofed as `sandbox_exclusive` | **CAUGHT (`rc=1`)** | `LOCKED_DOMAIN_OPEN_NONZERO` |
| `B_max_close_ts_ge_1704067200` | Set `EXPOSURE.max_close_ts_shanghai = 1704067200` | **CAUGHT (`rc=1`)** | `CUTOFF_BREACH_EXPOSURE.max_close_ts` |
| `C_protocol_vs_evidence_mismatch` | Set `PROTOCOL` `p1_calibration_n_rounds = 1500` | **CAUGHT (`rc=1`)** | `PROTOCOL_VS_P1_N_ROUNDS_MISMATCH` |
| `D_blocked_missing_BLOCKED_prefix` | Change `blocked_*[0].status` to `DEFERRED_LATER` | **CAUGHT (`rc=1`)** | `ADV_CP2_GEM_02_BLOCKED_VIOLATION` |
| `E_m_U_not_6_synced` | Mutate `m_U = 5` in BOTH `family_manifest.json` & `PROTOCOL.json` | **CAUGHT (`rc=1`)** | `FAMILY_M_U_NOT_6`, `REPORT_MD_MISMATCH` |

Note: On the actual delivered bundle, `file_access_trace.jsonl` (`11,606` lines) matches `EXPOSURE.json["trace_total_events"]` (`11,606`) identically, and normal manifest verification catches any line deletion. `A2` is logged as non-blocking advisory `ADV-RT-PKG03-02` for Container `3C`.

---

## 4. Non-Blocking Advisories (`ADV-RT-PKG03-*`)

1. **`ADV-RT-PKG03-01` (Indirect `CLEAN_ADVANCE` exposure in `EV11` descriptive H2H)**: Inside `EV11`'s authorized `G2` `P2` run, `EV10_B1_g2_vs_EV10_B0_g2` evaluated `B1` vs `B0` on `y_fp_4state` whose class `0` is `CLEAN_ADVANCE` (`cls0 ΔAUC = +0.002815`, null). Although `EV10` `G1` was never unblinded and slot 1 remained `p = 1.0`, any future retry of `EV10` on `2020..2023` MUST explicitly disclose this partial exposure; in future containers, descriptive H2H arms belonging to a `P1`-stopped card should be skipped automatically.
2. **`ADV-RT-PKG03-02` (Exact trace-line count equality check in offline verifier)**: `verify_pkg03.py` L267 checks `tr["total_events"] < 50` but does not assert `tr["total_events"] == int(exp.get("trace_total_events", -1))`, allowing subtle deletion of a few benign lines if `ARTIFACT_MANIFEST.json` is also re-signed (`CE-07 A2`). Container `3C` (`verify_ev16.py`) should add exact equality check `TRACE_TOTAL_EVENTS_MISMATCH` and corresponding tamper test.
3. **`ADV-RT-PKG03-03` (`P0` bisection precision for `P1_delta` power calibration)**: `EV10` `P1_delta` stopped at `1552/2000` (`FAIL`, `<= 1564`) largely because 16-round `P0` bisection (`SE ~ 0.00136`) settled at `γ = 0.196094` yielding true `N=2000` mean `ΔAUC = +0.013664` (`-0.089*δ` below `0.015`). Future `P0` power-bisection calibrations (e.g. `EV16` or any re-authorized `EV10` retry) should use `>= 64` bisection rounds or verify `|mean - δ| <= 0.03*δ` before committing the `N=2,000` run.

---

## 5. RedTeam Budget & Workspace Cleanliness

- **RedTeam Elapsed Wall Time**: `8.2 min` (`2026-12-18T10:46:23Z` -> `2026-12-18T10:54:36Z`, `<= 150 min` cap)
- **RedTeam CPU / RAM**: `< 0.05 core-h` (`<= 15 core-h` cap), single-threaded (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`), well below `70%` CPU/RAM ceiling
- **Files Written (strictly limited to authorized deliverables)**:
  - `work/evo_pkg03_ev10_11_12_v1/REDTEAM_PRIOR_SEAL.json`
  - `work/evo_pkg03_ev10_11_12_v1/INDEPENDENT_REVIEW_LOCAL.md`
- **Zero mutations** to `builder-pkg03` files, `runs/evolution_ledger.jsonl`, `git` state, or protected upstream directories; `/tmp/rt_*` scratch cleaned up.
