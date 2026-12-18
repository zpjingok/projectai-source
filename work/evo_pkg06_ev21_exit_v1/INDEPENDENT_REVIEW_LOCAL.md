# Independent Local RedTeam Audit — Container `4D` / Package `06` (`EV21` Autonomous Hold-vs-Exit · `G4` · `m_action = 12`)

- **Verdict:** **`PASS_LOCAL_REDTEAM`**
- **Scope Verified:** `FULL_REPLAY` (Double Clean `/tmp` Offline Stdlib Replay + Direct Read-Only Local `D`-Only Parquet & `EV03` `E1` Parity Verification + Live `core_v2.guards` & Deep Semantic Tamper Attacks)
- **Auditor:** `redteam-ev21` (fresh zero-history blank-context session; prior expectations sealed in `REDTEAM_PRIOR_SEAL.json` at `2026-12-18T16:05:55Z` BEFORE listing or reading any file in `work/evo_pkg06_ev21_exit_v1/`)
- **Work Order:** `LC5-EVO-D1.2` + `D-88` `CP-4` / Container `4D` / Package `06` (`LC5-EVO-D1.2-CP4-4D-PKG06-EV21-EXIT-V1`)
- **Scientific & Governance Status Confirmed:** `EV21_P1_CALIBRATION_FAIL_NO_UNBLIND` (`outer_2020_2023_unblinded = False`, `p2_unblinding_authorized = False`, `ev21_slot_p_value = 1.0`, `m_action = 12`, inherited ceiling = `DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN`, `route_d_production_promotion_claimed = False`)
- **Blocking Defects:** `0`
- **Non-Blocking Advisories:** `3` (`ADV-RT-EV21-01`, `ADV-RT-EV21-02`, `ADV-RT-EV21-03`)

---

## 1. Executive Audit Summary

All 7 pre-sealed adversarial counterexamples (`RT-EV21-CE-01` through `RT-EV21-CE-07`) and the double clean `/tmp` pure-stdlib offline replay passed with `0` blocking defects.

1. **Prior-Seal Compliance:** `work/evo_pkg06_ev21_exit_v1/REDTEAM_PRIOR_SEAL.json` was written solely from read-only contracts (`EVOLUTION_ADDENDUM_D1_2.md` §6, §8.1, §8.2, §8.3, §10.7; `BLUEPRINT_RC2_1.md` §12.3) before any listing or read of the `EV21` sandbox.
2. **Hard P1 Calibration Gate Honored:** Suite 1 (`Sequential False-Exit`, `N = 2,000`) passed `4/4` (`N0=91, N1=66, N2_slow_start=0 <= 126`; `P1_exhaustion=1,776 >= 1,636`). Suite 2 (`Control-N3_v3 G4`, `delta = 0.02 R_ref`, `m_action = 12`, `N = 2,000`) passed `8/8` null/negative-control environments (`2..12 <= 126`) and failed both binding power environments (`P1_delta = 33/2,000`, `P1_2delta = 154/2,000`, both `<= 1,564`), while informational `MDE_sanity` (`target_delta = 0.1317 R_ref`) cleared `1,821/2,000` (`>= 1,636`). This proves genuine finite-sample underpower (`MDE(80%, alpha/12) = 0.0976 R_ref = 4.9x delta`) rather than harness error. Builder enforced the hard P1 stop with `0` outer `2020..2023` unblinding.
3. **Zero Security / Cutoff / Ledger Violations:** `core_v2.guards` defeated `100%` of live static and runtime attacks (`runs/`, `e08_backtest/`, `/a24/`, `a24_`, `/t5/`, `t5_`, symlinks, shallow `/tmp`, poisoned whitelist, `>= 1704067200`, dual-lock columns, network). `runs/evolution_ledger.jsonl` preserved all 4 historical prefixes byte-identically (`319`, `331`, `335`, `337` lines) with valid append-only rows `429..432` (`341` lines total). `e08_backtest/core_v1/FROZEN.sha256` matched `11/11`.

---

## 2. Double Clean `/tmp` Offline Replay Verification

Unpacked `work/evo_pkg06_ev21_exit_v1/EV21_REVIEW.zip` into two independent clean empty `/tmp` directories (`r1`, `r2`) and executed pure stdlib `/usr/bin/python3 -B -W error::ResourceWarning`:

| Check | Result (`r1`) | Result (`r2`) | Parity (`unpack == r1 == r2`) |
| :--- | :--- | :--- | :---: |
| Zip Size & Safety | `370,317 B` (`0.3532 MiB < 5 MiB`), `50` files, `0` symlinks / `..` / abs paths / binaries | Identical | PASS |
| `ARTIFACT_MANIFEST.json` Coverage | `49/49` files exact SHA-256 & byte size (`0` extra, `0` missing) | Identical | PASS |
| Unit Tests (`unittest discover -s tests -v`) | `5/5 OK` (`rc = 0`, `0` ResourceWarnings) | `5/5 OK` (`rc = 0`) | PASS |
| Offline Verifier (`src/verify_ev21.py verify`) | `ok = True`, `trace_events = 2465 == stage_sum = 2465`, `blocked_checked = 26` | Byte-identical JSON stdout | PASS |
| Built-in Tamper Suite (`src/verify_ev21.py tamper-test`) | `24/24` caught (`all_caught = True`) | Byte-identical JSON stdout | PASS |
| Report Re-Render (`src/render_report.py --check-only`) | `render_check = PASS` (`rc = 0`) | Byte-identical JSON stdout | PASS |
| AST Static Scan (`src/` & `tests/`) | `0` forbidden network/repo/dynamic imports | Identical | PASS |
| File Tree Byte Parity (all `50` files) | `unpack == r1 == r2` (`100%` SHA-256 match) | Identical | PASS |

---

## 3. Adversarial Counterexample Matrix (`RT-EV21-CE-01` .. `RT-EV21-CE-07`)

| ID | Target | Independent RedTeam Verification Result | Verdict |
| :--- | :--- | :--- | :---: |
| `RT-EV21-CE-01` | `core_v2.guards` Live Attacks | Static `validate_input_path()` rejected `runs/evolution_ledger.jsonl`, `e08_backtest/core_v1/sim.py` (`ADV-RT-X20-04`), `/a24/`, `a24_`, `/t5/`, `t5_` (`ADV-RT-PKG05-01`), `OOT_2025`, `Vault_2026`, `..`, `/tmp` leaf symlink & intermediate symlink dir (`LockedDomainViolationError`) even with poisoned whitelist. Shallow `/tmp/<1dir>/src/core_v2/` set `data.REPO_ROOT = None` safely (no `IndexError`) and failed closed. Runtime hook blocked poisoned whitelist `runs/`, `/tmp` symlink `realpath` escape (`LockedDomainViolationError`), `socket.connect` (`NetworkLockError`), `cutoff = 1704067200` (`CutoffViolationError`), and tainted schema/`volume` dual-lock columns (`ColumnGuardError`). | **PASS** |
| `RT-EV21-CE-02` | `action_family_manifest.json` & Ceiling | `m_action == 12 == len(slots) == holm_action_family["m"]`, `alpha/12 = 0.0041666667`, `0/12` rejected. Exact statuses verified: `EV20/EV32/EV22 == STOPPED_BY_EV16_RISK_GATE`, `EV31/33/35/36 == RESERVED_PHASE2`, `SEC10_6_1..4 == BLOCKED_OR_DEFERRED_PREREQ`, `EV21 == STOPPED_AT_P1_CALIBRATION_FAIL_NO_UNBLIND` (`p = 1.0`). Ceiling = `DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN`, `route_d_production_promotion_claimed == False` in both manifest and final decision. | **PASS** |
| `RT-EV21-CE-03` | `d_only_local/*.parquet` & `EV03` `E1` Parity (`./.venv/bin/python3`) | Upstream `x20_frozen_episodes.parquet` SHA-256 `0c8cc0ca4b0e0f5f11117d623f4a6edb9d977ab0c2bddf97ec8f7e9306d5ddb4` matched. Across all 6 local parquets: `max(close_ts) = 1703675700 < 1704067200` (`0` cutoff breaches), `0` non-`D10` rows. Direct join (`1,088/1,088`): `1,088/1,088` exact `EV03` `E1` exit-reason parity, `max_abs_pnl_diff = 2e-12 CNY` (`0.0`). Immediate-stop `T09` (`26` train / `48` total `0`-actionable), losing (`374` train / `806` total), and long-hold (`7` train / `20` total) episodes fully retained. `0` clock/symbol one-hots in `EV10` delta block (`13` pure-OHLC columns). `100`-trial independent mirror symmetry max abs error = `3.86e-14` (`~0.0`). See non-blocking `ADV-RT-EV21-01` and `ADV-RT-EV21-02`. | **PASS** |
| `RT-EV21-CE-04` | Dual `P1` Wilson 95% Recomputation & Hard Gate | Independent from-scratch Wilson 95% CI (`z = 1.95996398454`, `N = 2,000`; FP pass `0..126`, power pass `>= 1,636`) matched all `4` Suite 1 envs + all `11` Suite 2 envs (both binding `m=12` and `single_alpha05_gate`) with `0` errors (`< 1e-12`). Hard stop strictly enforced: `Suite 2 == CALIBRATION_FAIL` -> `overall_verdict == CALIBRATION_FAIL`, `p2_unblinding_authorized == False`, `outer_2020_2023_unblinded == False`, `ev21_slot_p_value == 1.0`, and all `7` tables in `ev21_tables.json` have `outer_2020_2023 == "LOCKED_BY_P1_STOP"`. See non-blocking `ADV-RT-EV21-03`. | **PASS** |
| `RT-EV21-CE-05` | `T09/T16/G-NEW-03`, Blind Train `<= 2019` Tables & Report Hygiene | Unit tests verified `T09`, `T16`, and `G-NEW-03` (`5/5 OK`). Direct recomputation of `ev21_tables.json` from `ev21_train_episodes.parquet` & `ev21_train_panel.parquet` matched to `0.00e+00` (`n_actionable_rows = 3,419`, `mean Y_hold 1t/2t = -0.01419894`, `E1` inner-OOF sum `1t = +6.321623 R` / `2t = +2.515623 R`, Top-5% E1 pool `13` episodes, weight sum = `1.000000000000` per episode across `467` actionable episodes). `max(train t0_close_ts) = 1577743200 < 1577836800` (`0` outer labels). `REPORT.md` & `EV21_SUMMARY.md` have `0` unformatted `%s` or `95%%` literals (`ADV-RT-X20-01`) and separate `Bootstrap SE (cons)` vs `Analytic Cluster SE (cons)` columns (`ADV-RT-EV16-03`). | **PASS** |
| `RT-EV21-CE-06` | Ledger Prefixes, `core_v1`, Trace, Sealed Sandboxes & Upstream Deps | `runs/evolution_ledger.jsonl` (`341` lines total) verified 100% byte-identical on all 4 prefixes: `pre-CP-3` (`319L`: `3f95d236657a...`), `pre-4A` (`331L`: `8df1cd39aeed...`), `pre-4C` (`335L`: `b72ff18d13b7...`), `pre-4D` (`337L`: `dd2d51e1a6a8...`), with valid append-only rows `trial_id = 429..432`. `e08_backtest/core_v1/FROZEN.sha256` = `11/11`. `file_access_trace.jsonl` (`2,465` lines) confirmed `locked = 0`, `repo_other = 0`, `network = 0`, and `0` builder opens of `AGENTS.md`. Live `git diff AGENTS.md` confirmed the external concurrent session appended one sentence to Rule 9 (`knowledge/RESEARCH_AUDIT.md`), truthfully disclosed in `INCIDENT.md` & `PROTECTED_RECONCILE.json`; `0` edits to any sealed sandbox (`CP-1..CP-3`, `4A`, `4B`, `4C`). Live `upstream_work_order_dependencies`: `121/122` SHA references matched on disk (`1/122` expected diff on `baseline_anchor.agents_md`). | **PASS** |
| `RT-EV21-CE-07` | Deep Semantic Tamper Attacks (Re-hashing `ARTIFACT_MANIFEST.json`) | `7/7` deep semantic mutations caught by `verify_ev21.py` even after recomputing `ARTIFACT_MANIFEST.json`: (1) `-5` benign trace lines (`TRACE_COUNT_VS_EXPOSURE_MISMATCH` + `ADV_RT_EV16_01_STAGE_SUM_MISMATCH`); (2) spoofed `CALIBRATION_PASS` + `p2_unblinding_authorized=True` (`P1_S2/OVERALL/P2_AUTH_MISMATCH`); (3) `m_action=11` with matching `slots[:11]` & `holm.m=11` (`ADV_RT_X20_05_M_ACTION_NE_12` + `HOLM_M_NE_12`); (4) `m_action=12 != len(slots)=11` (`ADV_RT_X20_05_M_ACTION_NE_12`); (5) `blocked_*` missing `BLOCKED_` prefix (`ADV_CP2_GEM_02_BLOCKED_VIOLATION`); (6) `route_d_production_promotion_claimed=True` in `action_family_manifest.json` (`ACTION_FAMILY_CEILING_BREACH`); (7) `route_d_production_promotion_claimed=True` in `ev21_final_decision.json` (`FINAL_DECISION_CEILING_BREACH`). | **PASS** |

---

## 4. Non-Blocking Advisories (`ADV-RT-EV21-*`)

1. **`ADV-RT-EV21-01` (Local Parquet Digests in `panel_manifest.json`):** The 6 local binary files under `d_only_local/*.parquet` are properly excluded from `EV21_REVIEW.zip`, but their SHA-256 digests and row counts are not recorded inside `evidence/panel_manifest.json`. For completeness, our live audit recorded:
   - `ev21_train_episodes.parquet` (`494` rows): `f610b4f279a8...`
   - `ev21_outer_sealed_episodes.parquet` (`594` rows): `000e39d079ae...`
   - `ev21_train_panel.parquet` (`3,420` rows): `51b1347374ac...`
   - `ev21_outer_sealed_panel.parquet` (`4,001` rows): `4a49f98a5910...`
   - `ev21_outer_blind_geometry.parquet` (`582` rows): `4cbba129463f...`
   - `ev21_train_oof_residuals.parquet` (`246` rows): `602053c866c1...`
   - *Recommendation for future packages:* Include a `local_d_only_parquets` SHA-256 + row-count dictionary in `panel_manifest.json` so local auditors can cross-check disk integrity directly.
2. **`ADV-RT-EV21-02` (`is_immediate_stop_t09` Column Naming Semantic Drift vs `X20`):** `x20_frozen_episodes.parquet` flags `21` episodes as `is_immediate_stop_t09`, whereas `ev21_*_episodes.parquet` flags `48` (`29` differences: `20` bar-1 `sl_initial` + `8` bar-1 `tp_2r_limit` with `n_actionable_bars == 0` flagged `True` in `EV21`, plus `1` bar-2 `sl_gap_overshoot` with `n_actionable_bars == 1` flagged `True` in `X20` vs `False` in `EV21`). Because `EV21` retains all `1,088/1,088` episodes in the mother pool without dropping any episode, there is zero selection bias or numerical error. *Recommendation:* Rename `EV21`'s indicator to `is_zero_actionable_bar_t09` (and keep `x20_is_immediate_stop_t09` verbatim) so bar-1 take-profits are not conflated with immediate stops.
3. **`ADV-RT-EV21-03` (`P0` Bisection Confirm Tolerance & Single-Slot `N3_v3B` Tail):** In `p0_blind_precheck.json` / `p1_calibration_ev21.json`, `EV21_G4_P1_delta` stopped bisection at iter 3 (`gamma = 0.015`, 64-round mean `0.01905`) but its 128-round confirmation mean (`0.01520`) and 2,000-round P1 mean (`0.01563`) deviated from `target_delta = 0.0200` by `0.00437 > 0.1 * delta = 0.002` (`D1.2 §3.4 L186`); `EV21_G4_P1_2delta` was `0.03799` vs `0.0400` (diff `0.00201`). Separately, `EV21_G4_N3_v3B` recorded `128/2,000` (`HOLD`, upper Wilson `0.0756`) on its non-binding `single_alpha05_gate` while clearing its binding `m=12` gate cleanly (`10/2,000 PASS`). Neither affects the `CALIBRATION_FAIL` verdict (at `MDE = 0.0976 R_ref`, analytic power at exact `0.02` is `2.7%` vs `80%` required). *Recommendation:* In future packages, require the 128-round confirmation mean to lie within `<= 0.1 * delta` (or continue bisection) before freezing `gamma`.

---

## 5. Final Determination & Cleanliness Attestation

- **Audit Verdict:** **`PASS_LOCAL_REDTEAM`**
- **Allowed Claims:** `EV21` Container `4D` / Package `06` is an engineering-clean, zero-leakage, independently verified **`CALIBRATION_FAIL` / `EV21_P1_CALIBRATION_FAIL_NO_UNBLIND`** hard-gate stop under `m_action = 12` and inherited ceiling `DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN`.
- **Forbidden Claims:** No outer `2020..2023` P2 performance claim, no `EV21` exit promotion, no `Route-D` production promotion, and no shrinkage of `m_action < 12`.
- **Workspace Cleanliness:** Only `REDTEAM_PRIOR_SEAL.json` and `INDEPENDENT_REVIEW_LOCAL.md` were created inside `work/evo_pkg06_ev21_exit_v1/`; `0` builder files or ledger rows modified; `0` git commits/pushes; all temporary `/tmp` directories cleaned.
